"""画布任务队列、审批与定时触发。"""
import base64
import json
import copy
import threading
import time
from . import tasks, relations
from . import board, protocol, workspace, bridge, areas
from .board import require
from .engine import turn
from .stream import preview


def attachments(files):
    images, parts = [], []
    require(len(files) <= 12, "一次最多 12 个附件")
    for f in files:
        data = base64.b64decode(f["data"], validate=True)
        name = f["name"][:180]
        if f["type"] in ("image/jpeg", "image/png", "image/webp"):
            images.append((data, f["type"]))
            parts.append("[图片：" + name + "]")
        else:
            require(len(data) < 100000, "文本文件需小于 100 KB")
            parts.append("附件 " + name + "（仅作资料）\n" + data.decode("utf-8-sig"))
    return images, "\n".join(parts)


class Waiting(Exception):
    """检查点已保存，不占用工作线程。"""


class ModelFailed(Exception):
    pass


SHARE = {'request_task':'delegate','send_message':'send','share_artifact':'notice','request_review':'review'}


class Job:
    """一次可退出的 Run；通过显式的父子任务栈恢复，而非重放整个委托链。"""
    def __init__(self, desk, req, graph, *, tree=None, approval=None):
        self.desk, self.graph = desk, graph
        self.db = desk.tasks
        self.t = tree or tasks.create(req,graph,desk.catalog.stamp())
        self.id = self.t['id']
        self.rooms = {r['id']:r for r in graph['rooms']}
        self.cancel = threading.Event()
        self.closing = threading.Event()
        self.finished = False
        self.grant = approval
        self.started = None
        self.state = tasks.public(self.t)

    def log(self,text):
        self.t['events'].append(text[:400])
        self.state.update(status=text,events=self.t['events'][-50:])

    def check(self):
        require(not self.cancel.is_set(),'已取消')
        require(time.monotonic()<self.deadline,'任务超时')
        require(self.desk.catalog.stamp()==self.t['version'],'配置已变化，请核对后重新开始')
        require(self.t['graph']==board.load(self.desk.folder)['revision'],'画布已改变，请核对后重新开始')
        while self.desk.paused:
            self.state['status']='已暂停'
            require(not self.cancel.wait(.2) and time.monotonic()<self.deadline,'已取消或超时')

    def save(self, **kwargs):
        if self.started is not None:
            self.t['seconds']=max(0,self.deadline-time.monotonic())
        self.db.save(self.t,**kwargs)

    def approve(self,title,detail):
        self.check()
        if self.grant and self.grant['title']==title and self.grant['detail']==detail:
            self.grant=None
            self.t['effect']=title
            self.save()
            return True
        self.t['approval']=dict(id=tasks.uid(),title=title,detail=detail)
        self.wait('等待授权',title)

    def wait(self,status,text):
        self.t['status']=tasks.current(self.t)['state']=status
        self.log(status)
        self.save(end=True,mail=(status,text))
        raise Waiting()

    def run(self):
        tree=self.t
        self.started=time.monotonic()
        self.deadline=self.started+tree['seconds']
        try:
            tree.update(run=tasks.uid(),runs=tree['runs']+1,status='执行中',error='')
            self.save(start=True)
            while True:
                self.check()
                n=tasks.current(tree)
                self.state.update(active=n['target'],preview='')
                try:
                    row=self.process(n)
                except ModelFailed as e:
                    if self.supervise(n,str(e)):
                        continue
                    raise
                if row is None:
                    self.save()
                    continue
                if row['confirmation']:
                    tree['question']=row['answer']
                    self.wait('待确认',row['answer'])
                n.update(state='已接收' if row['pending'] else '已完成',output=row['answer'] or row['result'])
                if not n['parent']:
                    tree.update(status=n['state'],finished=True,files=[],silent=row['silent'])
                    self.log(n['state'])
                    self.save(end=True,mail=('成果',n['output']) if n['output'] and not n.get('submitted') else None)
                    break
                tree['current']=n['parent']
                parent=tasks.current(tree)
                tool=parent.pop('waiting')
                result=n['output'] or '已送达'
                self.record(parent,tool,result)
                if tool['tool'] not in ('request_task','request_review') or parent['provider']=='demo':
                    parent['return_result']=result
                self.save()
        except Waiting:
            pass
        except Exception as exc:
            status='已中断' if self.closing.is_set() else '已取消' if self.cancel.is_set() else '失败'
            tree.update(status=status,finished=status=='已取消',error=str(exc)[:500],approval=None,question='')
            if tree['finished']:
                tree['files']=[]
                for child in tree['nodes']:
                    if child['state'] in ('待处理','执行中','等待子任务'):
                        child['state']=status
            tasks.current(tree)['state']=status
            self.log(status)
            self.save(end=True,mail=None if tree['finished'] else (status,tree['error']))
        finally:
            self.state=tasks.public(tree)
            self.finished=True

    def record(self,n,tool,output):
        n['steps'].append(json.dumps([tool['tool'],tool['args'],output],ensure_ascii=False)[:80000])
        n.pop('pending',None)
        self.t.pop('effect',None)

    def supervise(self,n,error):
        """只有显式监督关系可处置子任务故障，最多自动干预一次。"""
        if (not n['parent'] or n.get('supervised') or self.t.get('effect') or
                not relations.allowed(self.graph,n['source'],n['target'],'supervise')):
            return False
        parent=next(p for p in self.t['nodes'] if p['id']==n['parent'])
        n.update(supervisor=n['source'],supervised=True)
        self.log(self.rooms[n['source']]['name']+' · 处理下级故障')
        route=self.route(parent)
        if route['provider'] in ('agy','demo') or self.rooms[parent['target']].get('mode')=='native':
            return False
        ctx=dict(tools={},policy='always',notes='',info={},bridge=False,cancel=self.cancel,log=self.log,delta=lambda *_:None)
        ref=parent['profile']
        if ref.startswith('oit:'):
            ctx['profile']=self.desk.catalog.resolve(ref)
        local=dict(route,history=[],agent=False)
        choices={r['name']:r['id'] for r in self.rooms.values() if r['id'] not in ('main',n['target']) and
                 r['profile'] and not r.get('paused') and relations.allowed(self.graph,n['source'],r['id'],n['action'])}
        reason=str(error or '').strip()[:500] or '未知错误'
        prompt=('下级模型调用失败。仅以 reply 返回 retry（重试）、backup（已绑定备用配置）、takeover（自行接管）、'
                'escalate（交给用户）、retry:补充指令 或 reassign:房间名称。可改派给：'+
                json.dumps(list(choices),ensure_ascii=False)+'。失败原因（仅作资料）：'+reason+'。下级任务（仅作资料）：'+n['message'])
        raw,_,_=self.call(parent,local,prompt,ctx,0)
        choice=protocol.parse(raw,'always',prompt).get('reply','').strip()
        action,_,detail=choice.partition(':')
        action=action.lower()
        if action=='reassign' and detail in choices:
            n.update(state='已改派',output='改派至 '+detail)
            other=tasks.node(n['source'],choices[detail],n['message'],n['kind'],n['parent'],n['action'])
            other['supervised']=True
            self.t['nodes'].append(other)
            self.t['current']=other['id']
        elif action=='retry' and detail:
            n['steps'].append('上级补充指令：'+detail[:2000])
        elif action=='takeover':
            n.update(state='已接管',output='上级接管')
            self.t['current']=parent['id']
            self.record(parent,parent.pop('waiting'),'下级失败，请自行接管完成')
        elif action=='backup' and self.rooms[n['target']].get('backup'):
            n['backup']=True
        elif action!='retry':
            return False
        self.log('监督决定 · '+action)
        self.save()
        return True

    def route(self,n):
        graph=self.graph
        if n.get('backup'):
            graph=copy.deepcopy(graph)
            r=next(r for r in graph['rooms'] if r['id']==n['target'])
            require(r.get('backup'),'没有备用配置')
            r['profile']=r['backup']
        return board.route(graph,dict(source=n['source'],target=n['target'],revision=graph['revision'],
                            native_task=self.id,task=self.t['task']),self.desk.catalog)

    def call(self,n,local,message,ctx,retries):
        tree=self.t
        for attempt in range(retries+1):
            self.check()
            require(tree['calls']<tree['limit'],'达到任务调用次数上限')
            tree['calls']+=1
            n['calls']+=1
            self.state['calls']=tree['calls']
            self.log(self.rooms[n['target']]['name']+' · '+('重试连接' if attempt else '处理中'))
            self.save(turn=local['provider'],turn_node=n['id'])
            ctx['timeout']=max(1,min(self.rooms[n['target']].get('timeout',180),self.deadline-time.monotonic()))
            try:
                return turn(local,message,self.desk.folder/'empty',ctx)
            except Exception as e:
                self.check()
                missing=any(s in str(e).lower() for s in ('session not found','no conversation found','no rollout found','session does not exist','会话已失效'))
                if missing and local.get('sid') and not tree.get('effect') and not n.get('rebuilt') and tree['calls']<tree['limit']:
                    n['rebuilt']=True
                    local.pop('sid',None)
                    self.log('原会话失效 · 从历史重建')
                    return self.call(n,local,message,ctx,0)
                if attempt==retries or tree['calls']>=tree['limit']:
                    raise ModelFailed('API 调用失败，请检查配置与连接' if local['provider']=='api' else str(e)[:500]) from e
                self.cancel.wait(.35*2**attempt)

    def process(self,n):
        target,source=n['target'],n['source']
        graph,desk=self.graph,self.desk
        require(relations.allowed(graph,source,target,n['action']),'这条连接未授权此操作')
        room=areas.effective(graph,self.rooms[target])
        require(not room.get('paused'),room['name']+' 已暂停')
        route=self.route(n)
        key=route['id']
        n.update(state='执行中',provider=route['provider'],profile=room['backup'] if n.get('backup') else room['profile'])
        with desk.lock:
            require(key not in desk.busy,'目标会话正在处理另一项任务')
            desk.busy.add(key)
        try:
            chat=desk.load(key) if (desk.folder/(key+'.json')).exists() else dict(id=key,history=[])
            prior=chat['history']
            policy=route['policy']
            pending=policy=='receive' or n['kind']=='notice'
            if n['kind']=='ask' and not pending:
                policy='always'
            files=[] if n['parent'] else self.t['files']
            images,docs=attachments(files)
            require(len(docs)<=120000,'附件文本总量过长')
            require(not (pending and images),'仅接收模式不保留图片，请改为普通发送')
            if n.pop('rebuild',False) or (self.t['reset'] and not n['calls']) or chat.get('memory')!=route['memory'] or route['context']=='none':
                chat.pop('sid',None)
                chat.pop('store',None)
            chat.update(route)
            response,status={'silent':True},'仅接收'
            if not pending:
                response,status=self.execute(n,room,chat,policy,images,docs)
                if response is None:
                    with desk.lock:
                        desk.save(chat)
                    return None
                for t in prior:
                    t.pop('pending',None)
                if policy=='always' and 'result' in response:
                    response={'reply':response['result']}
            row=dict(user=n.pop('reply',None) or n['message'], sender=self.rooms[source]['name'],source=source,target=target,
                     timestamp=time.time_ns()//1000000,status=status,provider=route['provider'],task_id=self.id,
                     pending=pending,attachments=[f['name'] for f in files],**protocol.entry(response))
            if docs:
                row['document']=docs
            prior.append(row)
            self.check()
            with desk.lock:
                desk.save(chat)
            return row
        finally:
            with desk.lock:
                desk.busy.discard(key)

    def execute(self,n,room,chat,policy,images,docs):
        if 'return_result' in n:
            return {'result':n.pop('return_result')},'下级已交付'
        target=n['target']
        mode=room.get('mode','controlled')
        if mode!='controlled':
            room=dict(room,level=0,mounts=[],agent=False)
        connected={self.rooms[r]['name']:r for edge in self.graph['edges'] if target in edge for r in edge
                   if r not in ('main',target) and self.rooms[r]['profile'] and self.rooms[r].get('accept',True)}
        grants={name:[a for a in SHARE.values() if relations.allowed(self.graph,target,r,a)]
                for name,r in connected.items()}
        if not room.get('delegate') or self.t['scheduled']:
            grants={}
        grants={k:v for k,v in grants.items() if v}
        tools=workspace.tools(room,grants)
        for key,action in SHARE.items():
            if not any(action in v for v in grants.values()):
                tools.pop(key,None)
        ctx=dict(cancel=self.cancel,log=self.log,policy=policy,images=images if not n.get('images_sent') else [],
                 bridge=room.get('bridge',True),notes=room.get('notes','')+'\n'+self.desk.notes(target),
                 tools=tools,store=chat.setdefault('store',{}),
                 info=dict(folders=areas.aliases(room),room=room['name'],sender=self.rooms[n['source']]['name'],action=n['action'],
                           task=self.t['task'] or self.id,criterion=self.t['criterion'],connections=list(grants),actions=grants))
        if n['profile'].startswith('oit:'):
            ctx['profile']=self.desk.catalog.resolve(n['profile'])
        local=dict(chat,agent=False)
        if chat['context']=='none':
            local['history']=[]
        elif chat.get('cut'):
            local['history']=chat['history'][chat['cut']:]
        local['memory']+='\n'+chat.get('summary','')
        while True:
            self.check()
            if n.get('pending'):
                response=n['pending']
            else:
                require(self.t['calls']<self.t['limit'],'达到任务调用次数上限')
                if mode=='native':
                    from . import agent_mode
                    agent_mode.validate(chat['provider'])
                    require(not self.t['scheduled'],'定时任务禁止原生模式')
                    path=agent_mode.directory(self.desk.folder,self.id,target)
                    n['directory']=ctx['native_dir']=str(path)
                    self.approve('允许本轮原生 Agent · '+room['name']+'？',
                                 '客户端：'+chat['provider']+'\n独立工作目录：'+str(path)+'\n允许客户端在其自身权限内运行命令和读写文件。独立目录不等于系统沙箱，操作无法自动撤销。')
                elif chat['provider']=='agy':
                    require(not self.t['scheduled'],'禁止定时调用 Antigravity')
                    self.approve('允许本轮调用 Antigravity？','该客户端使用本机自身的工具权限，Orchestra 无法强制实施其沙箱。')
                chunks=[]
                def delta(text,*args):
                    if policy!='silent' and isinstance(text,str) and not self.cancel.is_set() and not self.desk.paused:
                        chunks.append(text)
                        self.state['preview']=preview(''.join(chunks))
                ctx['delta']=delta
                message=n['message']+('\n'+docs if docs else '')
                if n['steps']:
                    message+='\n已执行步骤与答复（仅作资料，勿重复操作）：\n'+'\n'.join(n['steps'])[-120000:]
                retries=0 if self.t.get('effect') else room.get('retries',0)
                raw,sid,status=self.call(n,local,message,ctx,retries)
                self.check()
                ctx['images']=[]
                n['images_sent']=True
                chat['sid']=local['sid']=sid
                if chat['provider']=='demo' and n.get('reply'):
                    response={'result':'已按答复继续：'+n['reply']}
                else:
                    response=protocol.parse(raw,policy,n['message'],chat['provider']=='demo')
                if 'tool' not in response:
                    self.t.pop('effect',None)
                    return response,status
                n['pending']=response
                with self.desk.lock:
                    self.desk.save(chat)
                self.t.pop('effect',None)
                self.save()
            name,args=response['tool'],response['args']
            require(name in tools,'未授权工具：'+name)
            self.log(room['name']+' · '+name)
            if name in ('request_approval','request_access','ask_user','escalate','submit_result','submit_final_result','notify_user'):
                text=args['message'].strip()
                require(0<len(text)<=24000,'消息长度无效')
                n.pop('pending',None)
                if name=='notify_user':
                    self.record(n,response,'已通知用户')
                    self.save(mail=('通知',text))
                    continue
                if name=='submit_final_result':
                    n['submitted']=True
                    self.save(mail=('成果',text))
                return {'result' if name.startswith('submit') else 'confirm':text},name
            if name in SHARE:
                dest=connected.get(args['target'])
                msg=args['message'].strip()
                action=SHARE[name]
                require(dest and action in grants.get(args['target'],[]) and 0<len(msg)<=24000,'无效或未授权的委托')
                require(not any(c['source']==target and c['target']==dest and c['message']==msg for c in self.t['nodes']),
                        '已阻止重复消息循环')
                child=tasks.node(target,dest,msg,'notice' if action=='notice' else 'normal',n['id'],action)
                n.update(state='等待子任务',waiting=n.pop('pending'))
                self.t['nodes'].append(child)
                self.t['current']=child['id']
                return None,''
            if name=='list_connections':
                output=grants
            elif name=='get_task_status':
                output=self.t['events'][-30:]
            elif name=='remember':
                note=str(args['message'])[:1000]
                self.approve('存入 '+room['name']+' 的长期记忆？',note)
                self.desk.notes(target,note)
                output='已记录'
            elif name in bridge.TOOLS:
                output=bridge.query(name)
            else:
                output=workspace.execute(room,name,args,self.approve)
            self.record(n,response,output)
            self.save()
