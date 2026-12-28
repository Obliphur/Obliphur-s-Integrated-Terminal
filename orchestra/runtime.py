"""画布任务队列、审批、并行 Fan-out/Join、独立成果与定时触发。"""
import base64
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import threading
import time
from . import artifacts, areas, board, bridge, protocol, relations, tasks, workspace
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


class BranchWait(Exception):
    """并行子分支挂起信号：只挂起当前分支，让兄弟线程完成落库。"""
    def __init__(self, status, question="", approval=None):
        super().__init__(status)
        self.status = status
        self.question = question
        self.approval = approval


class ModelFailed(Exception):
    pass


SHARE = {'request_task':'delegate','send_message':'send','share_artifact':'notice','request_review':'review'}


class Job:
    """一次可退出的 Run；支持单链委托栈与跨房间并行批次汇总。"""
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
        self.tree_lock = threading.RLock()
        self.local = threading.local()
        self.state = tasks.public(self.t)

    def _in_branch(self):
        return bool(getattr(self.local, 'in_branch', False))

    def _node(self, ident):
        return next(n for n in self.t['nodes'] if n['id']==ident)

    def _room_name(self, rid):
        return self.rooms.get(rid, {}).get('name', rid)

    def event(self, room_id, kind, summary, ref='', actor=''):
        return (room_id, actor or self._room_name(room_id), kind, str(summary)[:500], str(ref)[:100])

    def log(self,text):
        with self.tree_lock:
            self.t['events'].append(text[:400])
            self.state.update(status=text,events=self.t['events'][-50:])

    def check(self):
        require(not self.cancel.is_set(),'已取消')
        require(time.monotonic()<self.deadline,'任务超时')
        require(self.desk.catalog.stamp()==self.t['version'],'配置已变化，请核对后重新开始')
        require(self.t['graph']==board.load(self.desk.folder)['revision'],'画布已改变，请核对后重新开始')
        while self.desk.paused:
            with self.tree_lock:
                self.state['status']='已暂停'
            require(not self.cancel.wait(.2) and time.monotonic()<self.deadline,'已取消或超时')

    def save(self, *, timeline=None, **kwargs):
        with self.tree_lock:
            if self.started is not None:
                self.t['seconds']=max(0,self.deadline-time.monotonic())
            self.db.save(self.t, timeline=timeline, **kwargs)

    def approve(self,title,detail):
        self.check()
        with self.tree_lock:
            if self.grant and self.grant['title']==title and self.grant['detail']==detail:
                self.grant=None
                self.t['effect']=title
                self.save()
                return True
        approval=dict(id=tasks.uid(),title=title,detail=detail)
        if self._in_branch():
            raise BranchWait('等待授权', approval=approval)
        with self.tree_lock:
            self.t['approval']=approval
        self.wait('等待授权',title)

    def wait(self,status,text):
        if self._in_branch():
            raise BranchWait(status, question=text if status=='待确认' else '')
        with self.tree_lock:
            cur=tasks.current(self.t)
            self.t['status']=cur['state']=status
            self.log(status)
            self.save(end=True,mail=(status,text),
                      timeline=[self.event(cur['target'],'waiting',f"{status}：{text[:120]}",cur['id'])])
        raise Waiting()

    def _finish_node_to_parent(self, n, row):
        n.update(state='已接收' if row['pending'] else '已完成',output=row['answer'] or row['result'])
        n.pop('pending_wait',None)
        if not n['parent']:
            self.t.update(status=n['state'],finished=True,files=[],silent=row['silent'])
            self.log(n['state'])
            ev=self.event(n['target'],'completed',f"任务{n['state']}：{n['output'][:120]}",self.id)
            self.save(end=True,mail=('成果',n['output']) if n['output'] and not n.get('submitted') else None,
                      timeline=[ev])
            return True
        parent=self._node(n['parent'])
        if parent.get('waiting_batch') and n['id'] in parent['waiting_batch']:
            if not self._in_branch():
                self.t['current']=parent['id']
            self.save(timeline=[self.event(n['target'],'branch_done',f"并行子任务完成：{n['output'][:100]}",n['id'])])
            return False
        if not self._in_branch():
            self.t['current']=parent['id']
        tool=parent.pop('waiting')
        result=n['output'] or '已送达'
        self.record(parent,tool,result)
        if tool['tool'] not in ('request_task','request_review') or parent.get('provider')=='demo':
            parent['return_result']=result
        self.save(timeline=[self.event(n['target'],'subtask_done',f"子任务交付：{result[:100]}",n['id'])])
        return False

    def run_batch(self, parent):
        batch_ids = list(parent.get('waiting_batch') or [])
        with self.tree_lock:
            nodes = [self._node(cid) for cid in batch_ids]
            # 若已有节点处于挂起态，优先恢复呈现其待办，避免重复派发其他分支
            waiting_node = next((c for c in nodes if c.get('pending_wait') or c['state'] in ('待确认','等待授权')), None)
            if waiting_node:
                pw = waiting_node.get('pending_wait') or {}
                status = pw.get('status') or waiting_node['state']
                self.t['current'] = waiting_node['id']
                if pw.get('approval'):
                    self.t['approval'] = pw['approval']
                    self.wait(status, pw['approval']['title'])
                else:
                    q = pw.get('question') or self.t.get('question') or '请确认下一步'
                    self.t['question'] = q
                    self.wait(status, q)
            pending = [c for c in nodes if c['state'] not in ('已完成','已接收','已取消')]
        if pending:
            # 按目标房间分组：同房间串行防撞 desk.busy，跨房间真正并发
            groups = {}
            for c in pending:
                groups.setdefault(c['target'], []).append(c['id'])
            def run_group(ids):
                for cid in ids:
                    self.drive_branch(cid)
            with ThreadPoolExecutor(max_workers=min(4, len(groups)), thread_name_prefix='OrchBatch') as pool:
                futs = [pool.submit(run_group, ids) for ids in groups.values()]
                for fut in futs:
                    fut.result()
        with self.tree_lock:
            nodes = [self._node(cid) for cid in parent.get('waiting_batch') or []]
            suspended = next((c for c in nodes if c.get('pending_wait') or c['state'] in ('待确认','等待授权')), None)
            if suspended:
                pw = suspended.get('pending_wait') or {}
                status = pw.get('status') or suspended['state']
                self.t['current'] = suspended['id']
                if pw.get('approval'):
                    self.t['approval'] = pw['approval']
                    text = pw['approval']['title']
                else:
                    self.t['question'] = pw.get('question') or '请确认下一步'
                    text = self.t['question']
                self.wait(status, text)
            failed = next((c for c in nodes if c['state'] in ('失败','已中断')), None)
            if failed:
                self.t['current'] = failed['id']
                raise RuntimeError(failed.get('error') or '并行子任务执行失败')
            # 所有子节点均已终结，按原派发顺序汇总回父节点
            summary = json.dumps([
                dict(target=c['target'], room=self._room_name(c['target']), action=c['action'],
                     state=c['state'], output=c['output'])
                for c in nodes
            ], ensure_ascii=False)
            tool = parent.pop('waiting')
            parent.pop('waiting_batch', None)
            parent['state'] = '执行中'
            self.record(parent, tool, summary)
            self.t['current'] = parent['id']
            self.save(timeline=[self.event(parent['target'],'parallel_joined',
                                           f"已汇总 {len(nodes)} 个并行子任务成果", parent['id'])])

    def drive_branch(self, root_child_id):
        """在独立线程中推进单个并行子分支；挂起或失败只落在该节点，不打断兄弟线程。"""
        self.local.in_branch = True
        self.local.next_child = None
        cur_id = root_child_id
        try:
            while True:
                self.check()
                with self.tree_lock:
                    n = self._node(cur_id)
                    if n['state'] in ('已完成','已接收','已取消'):
                        if cur_id == root_child_id:
                            return
                        cur_id = n['parent']
                        continue
                if n.get('waiting_batch'):
                    self.run_batch(n)
                    continue
                try:
                    row = self.process(n)
                except ModelFailed as e:
                    reassigned = self.supervise(n, str(e))
                    if reassigned:
                        if isinstance(reassigned, str):
                            if cur_id == root_child_id:
                                root_child_id = reassigned
                            cur_id = reassigned
                        continue
                    raise
                if row is None:
                    nxt = getattr(self.local, 'next_child', None)
                    self.local.next_child = None
                    if nxt:
                        cur_id = nxt
                    else:
                        self.save()
                    continue
                if row['confirmation']:
                    raise BranchWait('待确认', question=row['answer'])
                with self.tree_lock:
                    self._finish_node_to_parent(n, row)
                    if cur_id == root_child_id:
                        return
                    cur_id = n['parent']
        except BranchWait as bw:
            with self.tree_lock:
                n = self._node(cur_id)
                n['state'] = bw.status
                n['pending_wait'] = dict(status=bw.status, question=bw.question, approval=bw.approval)
                self.save(timeline=[self.event(n['target'],'waiting',
                                               f"并行子任务{bw.status}：{(bw.approval or {}).get('title') or bw.question[:100]}",
                                               cur_id)])
        except Exception as exc:
            status = '已中断' if self.closing.is_set() else '已取消' if self.cancel.is_set() else '失败'
            with self.tree_lock:
                n = self._node(cur_id)
                n['state'] = status
                n['error'] = str(exc)[:500]
                self.save(timeline=[self.event(n['target'],'failed',f"并行子任务{status}：{n['error'][:120]}",cur_id)])
        finally:
            self.local.in_branch = False
            self.local.next_child = None

    def run(self):
        tree=self.t
        self.started=time.monotonic()
        self.deadline=self.started+tree['seconds']
        try:
            with self.tree_lock:
                tree.update(run=tasks.uid(),runs=tree['runs']+1,status='执行中',error='')
                cur=tasks.current(tree)
                self.save(start=True,timeline=[self.event(cur['target'],'run_started',f"第 {tree['runs']} 次运行开始",tree['id'])])
            while True:
                self.check()
                with self.tree_lock:
                    n=tasks.current(tree)
                    self.state.update(active=n['target'],preview='')
                if n.get('waiting_batch'):
                    self.run_batch(n)
                    continue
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
                    with self.tree_lock:
                        tree['question']=row['answer']
                    self.wait('待确认',row['answer'])
                with self.tree_lock:
                    finished = self._finish_node_to_parent(n, row)
                if finished:
                    break
        except Waiting:
            pass
        except Exception as exc:
            with self.tree_lock:
                status='已中断' if self.closing.is_set() else '已取消' if self.cancel.is_set() else '失败'
                tree.update(status=status,finished=status=='已取消',error=str(exc)[:500],approval=None,question='')
                if tree['finished']:
                    tree['files']=[]
                    for child in tree['nodes']:
                        if child['state'] in ('待处理','执行中','等待子任务','等待并行子任务'):
                            child['state']=status
                cur=tasks.current(tree)
                cur['state']=status
                self.log(status)
                self.save(end=True,mail=None if tree['finished'] else (status,tree['error']),
                          timeline=[self.event(cur['target'],'failed',f"{status}：{tree['error'][:120]}",cur['id'])])
        finally:
            with self.tree_lock:
                self.state=tasks.public(tree)
                self.finished=True

    def record(self,n,tool,output):
        with self.tree_lock:
            n['steps'].append(json.dumps([tool['tool'],tool['args'],output],ensure_ascii=False)[:80000])
            n.pop('pending',None)
            self.t.pop('effect',None)

    def supervise(self,n,error):
        """只有显式监督关系可处置子任务故障，最多自动干预一次。"""
        with self.tree_lock:
            if (not n['parent'] or n.get('supervised') or self.t.get('effect') or
                    not relations.allowed(self.graph,n['source'],n['target'],'supervise')):
                return False
            parent=self._node(n['parent'])
            n.update(supervisor=n['source'],supervised=True)
            sup_name=self._room_name(n['source'])
            self.log(sup_name+' · 处理下级故障')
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
        result=True
        with self.tree_lock:
            in_batch=bool(parent.get('waiting_batch') and n['id'] in parent['waiting_batch'])
            if action=='reassign' and detail in choices:
                n.update(state='已改派',output='改派至 '+detail)
                other=tasks.node(n['source'],choices[detail],n['message'],n['kind'],n['parent'],n['action'])
                other['supervised']=True
                self.t['nodes'].append(other)
                if in_batch:
                    other['batch']=parent['id']
                    idx=parent['waiting_batch'].index(n['id'])
                    parent['waiting_batch'][idx]=other['id']
                    result=other['id']
                else:
                    self.t['current']=other['id']
            elif action=='retry' and detail:
                n['steps'].append('上级补充指令：'+detail[:2000])
            elif action=='takeover':
                if in_batch:
                    n.update(state='已完成',output='下级失败，由上级接管处理')
                else:
                    n.update(state='已接管',output='上级接管')
                    self.t['current']=parent['id']
                    self.record(parent,parent.pop('waiting'),'下级失败，请自行接管完成')
            elif action=='backup' and self.rooms[n['target']].get('backup'):
                n['backup']=True
            elif action!='retry':
                return False
            self.log('监督决定 · '+action)
            self.save(timeline=[self.event(n['source'],'supervised',f"监督决定：{action}"+(f"（{detail[:60]}）" if detail else ''),n['id'])])
        return result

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
            with self.tree_lock:
                require(tree['calls']<tree['limit'],'达到任务调用次数上限')
                tree['calls']+=1
                n['calls']+=1
                self.state['calls']=tree['calls']
                self.log(self._room_name(n['target'])+' · '+('重试连接' if attempt else '处理中'))
                self.save(turn=local['provider'],turn_node=n['id'])
                ctx['timeout']=max(1,min(self.rooms[n['target']].get('timeout',180),self.deadline-time.monotonic()))
            try:
                return turn(local,message,self.desk.folder/'empty',ctx)
            except Exception as e:
                self.check()
                missing=any(s in str(e).lower() for s in ('session not found','no conversation found','no rollout found','session does not exist','会话已失效'))
                if missing and local.get('sid') and not tree.get('effect') and not n.get('rebuilt') and tree['calls']<tree['limit']:
                    with self.tree_lock:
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
        with self.tree_lock:
            n.update(state='执行中',provider=route['provider'],profile=room['backup'] if n.get('backup') else room['profile'])
            n.pop('pending_wait',None)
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
            row=dict(user=n.pop('reply',None) or n['message'], sender=self._room_name(source),source=source,target=target,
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
        tools=workspace.tools(room,grants,action=n.get('action',''))
        for key,action in SHARE.items():
            if not any(action in v for v in grants.values()):
                tools.pop(key,None)
        if not grants:
            tools.pop('dispatch_parallel',None)
        ctx=dict(cancel=self.cancel,log=self.log,policy=policy,images=images if not n.get('images_sent') else [],
                 bridge=room.get('bridge',True),notes=room.get('notes','')+'\n'+self.desk.notes(target),
                 tools=tools,store=chat.setdefault('store',{}),
                 info=dict(folders=areas.aliases(room),room=room['name'],sender=self._room_name(n['source']),action=n['action'],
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
                with self.tree_lock:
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
                    if policy!='silent' and isinstance(text,str) and not self.cancel.is_set() and not self.desk.paused and not self._in_branch():
                        chunks.append(text)
                        with self.tree_lock:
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
                    with self.tree_lock:
                        self.t.pop('effect',None)
                    return response,status
                with self.tree_lock:
                    n['pending']=response
                    with self.desk.lock:
                        self.desk.save(chat)
                    self.t.pop('effect',None)
                    self.save()
            name,args=response['tool'],response['args']
            require(name in tools,'未授权工具：'+name)
            self.log(room['name']+' · '+name)
            if name in ('request_approval','request_access','ask_user','escalate','submit_result','submit_final_result','notify_user'):
                text=str(args['message']).strip()
                require(0<len(text)<=24000,'消息长度无效')
                with self.tree_lock:
                    n.pop('pending',None)
                if name=='notify_user':
                    self.record(n,response,'已通知用户')
                    self.save(mail=('通知',text),timeline=[self.event(target,'notified',text[:120],n['id'])])
                    continue
                if name=='submit_final_result':
                    aid=str(args.get('artifact_id','') or '').strip()
                    tl=[]
                    if aid:
                        art=artifacts.mark_status(self.db,aid,self.id,'已交付')
                        tl.append(self.event(target,'artifact_delivered',f"交付成果：{art['name']} v{art['version']}",aid))
                    with self.tree_lock:
                        n['submitted']=True
                    self.save(mail=('成果',text),timeline=tl or None)
                return {'result' if name.startswith('submit') else 'confirm':text},name
            if name=='dispatch_parallel':
                raw_items=args.get('items')
                items=json.loads(raw_items) if isinstance(raw_items,str) else raw_items
                require(isinstance(items,list) and 2<=len(items)<=6,'并行派发须包含 2 至 6 个子任务')
                children=[]
                seen_pairs=set()
                with self.tree_lock:
                    for item in items:
                        require(isinstance(item,dict),'并行子任务项格式无效')
                        tname=str(item.get('target','')).strip()
                        msg=str(item.get('message','')).strip()
                        action=str(item.get('action','delegate') or 'delegate').strip()
                        require(action in SHARE.values(),'并行子任务动作无效')
                        dest=connected.get(tname)
                        require(dest and action in grants.get(tname,[]) and 0<len(msg)<=24000,'无效或未授权的并行委托：'+tname)
                        require((dest,msg) not in seen_pairs,'并行批次内存在重复子任务')
                        require(not any(c['source']==target and c['target']==dest and c['message']==msg for c in self.t['nodes']),
                                '已阻止重复消息循环')
                        seen_pairs.add((dest,msg))
                        child=tasks.node(target,dest,msg,'notice' if action=='notice' else 'normal',n['id'],action)
                        child['batch']=n['id']
                        children.append(child)
                    self.t['nodes'].extend(children)
                    n.update(state='等待并行子任务',waiting=n.pop('pending'),waiting_batch=[c['id'] for c in children])
                    self.save(timeline=[self.event(target,'parallel_dispatch',
                                                   f"并行派发 {len(children)} 个子任务："+'、'.join(self._room_name(c['target']) for c in children),
                                                   n['id'])])
                return None,''
            if name in SHARE:
                dest=connected.get(args['target'])
                msg=str(args['message']).strip()
                action=SHARE[name]
                require(dest and action in grants.get(args['target'],[]) and 0<len(msg)<=24000,'无效或未授权的委托')
                tl=[]
                if name=='request_review':
                    aid=str(args.get('artifact_id','') or '').strip()
                    if aid:
                        art=artifacts.mark_status(self.db,aid,self.id,'待审')
                        msg+=f"\n关联成果：[{art['id']}] {art['name']} v{art['version']}（{art['kind']}，请用 read_artifact 读取并用 review_artifact 提交审核结论）"
                        tl.append(self.event(target,'review_requested',f"提审成果：{art['name']} v{art['version']} → {args['target']}",aid))
                with self.tree_lock:
                    require(not any(c['source']==target and c['target']==dest and c['message']==msg for c in self.t['nodes']),
                            '已阻止重复消息循环')
                    child=tasks.node(target,dest,msg,'notice' if action=='notice' else 'normal',n['id'],action)
                    n.update(state='等待子任务',waiting=n.pop('pending'))
                    self.t['nodes'].append(child)
                    if self._in_branch():
                        self.local.next_child=child['id']
                    else:
                        self.t['current']=child['id']
                    tl.append(self.event(target,'delegated',f"{action} → {args['target']}：{msg[:80]}",child['id']))
                    self.save(timeline=tl)
                return None,''
            tl=None
            if name=='create_artifact':
                art=artifacts.create(self.db,task_id=self.id,node_id=n['id'],room_id=target,
                                     name=args['name'],content=args['content'],
                                     kind=args.get('kind','text'),parent=args.get('parent',''))
                output=json.dumps({k:art[k] for k in ('id','name','version','status','kind')},ensure_ascii=False)
                tl=[self.event(target,'artifact_created',f"创建成果：{art['name']} v{art['version']}",art['id'])]
            elif name=='list_artifacts':
                output=json.dumps(artifacts.list_for_task(self.db,self.id,include_content=False),ensure_ascii=False)
            elif name=='read_artifact':
                output=json.dumps(artifacts.get(self.db,args['id'],task_id=self.id),ensure_ascii=False)
            elif name=='review_artifact':
                require(n.get('action')=='review','仅审查节点可提交成果审核结论')
                art=artifacts.review(self.db,artifact_id=args['id'],task_id=self.id,
                                     reviewer_room=target,verdict=args['verdict'],notes=args.get('notes',''))
                output=json.dumps({k:art[k] for k in ('id','name','version','status','review_notes')},ensure_ascii=False)
                tl=[self.event(target,'artifact_reviewed',f"审核{art['status']}：{art['name']} v{art['version']}",art['id'])]
            elif name=='list_connections':
                output=grants
            elif name=='get_task_status':
                with self.tree_lock:
                    output=list(self.t['events'][-30:])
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
            self.save(timeline=tl)
