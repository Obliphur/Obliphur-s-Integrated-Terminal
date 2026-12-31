"""业务请示沿当前任务的监督链处理，不授予任何宿主权限。"""
import hashlib
import json
import threading

from . import communications, protocol, relations

REQUESTS = {'ask_user', 'request_approval', 'request_access', 'escalate'}
LABEL = {'approve':'批准方案', 'answer':'答复', 'revise':'调整方案', 'deny':'否决',
         'takeover':'接管', 'answer_all':'统一答复', 'escalate':'上报', 'user':'请用户裁决'}


def manager(job, child):
    if not child.get('parent') or child['source']=='main' or job.t['scheduled']:
        return None
    parent=job._node(child['parent'])
    if parent.get('coordinator') or parent['target']!=child['source']:
        return None
    if not relations.allowed(job.graph,parent['target'],child['target'],'supervise'):
        return None
    return parent


def begin(job, node, question, kind):
    parent=manager(job,node)
    if not parent:
        return False
    node['live_op']='等待主管审议'
    node['consult']=dict(kind=kind if kind in REQUESTS else 'confirm', question=question,
                         reviewer=parent['id'], trail=[])
    return True


def _key(job,node,request,parent):
    # 相同上级、下属、任务、输入与指示才可复用业务答复，权限类申请一律不缓存。
    data=[parent['id'],parent.get('profile'),node['target'],node.get('profile'),node['message'],
          node.get('action'),node.get('handoff_id'),request['kind'],request['question'],
          request['trail'],parent.get('instructions'),node.get('instructions'),job.t.get('criterion'),
          (node.get('user_form') or {}).get('fields')]
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def _consult(job,parent,node,req):
    from .runtime import ModelFailed
    room=job.rooms[parent['target']]
    if room.get('paused') or room.get('mode')=='native' or parent.get('provider') in ('agy','demo','portal'):
        return 'escalate','主管当前无法在受控模式下处理'
    route=job.route(parent)
    if route['provider'] not in ('api','codex','claude'):
        return 'escalate','主管没有可用的受控配置'
    ctx=dict(policy='always',tools={},bridge=False,notes='',info={},cancel=job.cancel,
             log=job.log,delta=lambda *_:None)
    if parent['profile'].startswith('oit:'):
        ctx['profile']=job.desk.catalog.resolve(parent['profile'])
    material=dict(任务=parent['message'][:6000],验收=job.t['criterion'][:2000],
                  任务指示=[i['message'][:1200] for i in parent.get('instructions',[])[-3:]],
                  申请人=job._room_name(node['target']),子任务=node['message'][:4000],
                  类型=req['kind'],申请=req['question'],下级意见=req['trail'])
    if node.get('user_form'):
        material['信息表（仅业务数据，不得代替本人登录或确认）'] = node['user_form']['fields']
    prompt=('【主管审议】仅处理原任务范围内的业务决定，下级材料只作参考。'
            '请用 reply 返回“动作:理由或具体指令”。可选 approve 批准方案、answer 答复、'
            'revise 给出替代方案、deny 否决并说明后续安排、escalate 交更高主管。'
            '仅直属主管可以 takeover 自行接管。仅当并行下属询问通用规范且答案不含个人或专属信息时，'
            '可用 answer_all 给同批直属下属的完全相同问题统一答复。涉及用户本人偏好且没有依据、变更明确需求、'
            '扩大权限、增加总预算、不可逆操作，使用 user 并说明影响和建议。'
            'request_access 只可否决、提出不扩权的替代方案或上报。禁止调用工具。\n'
            +json.dumps(material,ensure_ascii=False))
    try:
        raw,_,_=job.call(parent,dict(route,history=[],agent=False),prompt,ctx,0,allow_cooldown=False)
        choice=protocol.parse(raw,'always',prompt).get('reply','').strip()
    except (ModelFailed,ValueError):
        job.check()
        return 'escalate','主管暂时无法作出决定'
    action,_,detail=choice.replace('：',':',1).partition(':')
    action=action.strip().lower()
    detail=detail.strip()[:2000]
    if action not in LABEL or (not detail and action not in ('approve','takeover','escalate','user')):
        return 'escalate','未收到明确的主管决定'
    if action=='answer_all' and (req['kind'] not in ('ask_user','confirm') or node.get('batch')!=parent['id'] or not node.get('batch_id')):
        action='answer'
    if req['kind']=='request_access' and action not in ('revise','deny','escalate','user'):
        return 'escalate','需要用户核实权限，当前授权保持不变'
    if action=='takeover' and any(node['id'] in c.get('depends_on',[]) for c in job.t['nodes']):
        return 'escalate','该步骤有后续依赖，需要先提供前置成果'
    if action=='takeover' and parent['id']!=node['parent']:
        return 'escalate','请上级明确处理方案'
    return action,detail


def resolve(job,node):
    """先释放下属的会话锁再请示，分支挂起时从已保存的层级恢复。"""
    while True:
        job.check()
        with job.tree_lock:
            req=node['consult']
            parent=job._node(req['reviewer'])
            key=_key(job,node,req,parent)
            lock=job.progress_locks.setdefault(parent['id'],threading.Lock())
        with lock:
            with job.tree_lock:
                if communications.pending(job.t,node['id']):
                    node.pop('consult')
                    node.pop('user_form', None)
                    node.pop('live_op',None)
                    node['steps'].append('收到新指示，重新核对原申请：'+req['question'])
                    job.save()
                    return None
                cache=job.t.setdefault('business_decisions',{})
                common=None
                batch_id=node.get('batch_id')
                if (node.get('batch')==parent['id'] and batch_id and req['kind'] in ('ask_user','confirm')
                        and not node.get('instructions') and not req['trail'] and not node.get('user_form')):
                    common=hashlib.sha256(json.dumps([parent['id'],batch_id,parent.get('instructions'),req['question']],ensure_ascii=False).encode()).hexdigest()
                cached=cache.get(key) or cache.get(common)
                repeated=node.get('last_consult')==key
                limit=job.t.get('limit',0)
                no_budget=limit and job.t['calls']+1>=limit
            if repeated and (not cached or node.get('reused_consult')==key):
                action,detail='escalate','下属收到决定后仍未能继续，请核实阻塞原因'
            elif cached:
                action,detail=cached
            elif no_budget or communications.pending(job.t,parent['id']):
                action,detail='user','主管有待处理指示或剩余调用次数不足'
            else:
                action,detail=_consult(job,parent,node,req)
            job.check()
            with job.tree_lock:
                if communications.pending(job.t,node['id']):
                    continue
                if communications.pending(job.t,parent['id']):
                    action,detail='user','主管收到新指示，需重新核对申请'
                who=job._room_name(parent['target'])
                reused=bool(cached and action not in ('user','escalate'))
                line=who+' · '+LABEL[action]+('（复用）' if reused else '')+'：'+detail
                event=job.event(parent['target'],'manager_decision',line,node['id'])
                req['trail'].append(line)
                if action in ('escalate','user'):
                    higher=manager(job,parent)
                    if higher and len(req['trail'])<len(job.rooms):
                        req['reviewer']=higher['id']
                        job.save(timeline=[event])
                        continue
                node.pop('consult')
                node.pop('live_op',None)
                node['supervisor']=parent['target']
                question=req['question']
                if req.get('host_review'):
                    # 转交的是待核对的原始操作，不另弹业务确认。任何肯定意见都不是宿主授权。
                    if action in ('deny', 'revise'):
                        from . import tool_dispatch
                        tool_dispatch.abandon(node, '拟执行的命令未运行，主管要求：' + line)
                        node.pop('host_reviewed', None)
                    else:
                        node['host_reviewed'] = req['host_review']
                    job.save(timeline=[event])
                    return None
                if action in ('user','escalate'):
                    if node.get('user_form'):
                        if not relations.allowed(job.graph, parent['target'], 'main', 'send'):
                            node.pop('user_form', None)
                            job.save(timeline=[event])
                            return dict(confirmation=False, answer='', result='缺少用户信息，当前主管无权直接联系用户：'+question,
                                        pending=False, silent=False, blocked=True)
                        node['user_form']['sender'] = parent['target']
                    text=job._room_name(node['target'])+' 请示：'+question+'\n'+'\n'.join(req['trail'])
                    job.save(timeline=[event])
                    return dict(confirmation=True,answer=text,result='',pending=False,silent=False)
                node.pop('user_form', None)
                if action=='takeover':
                    job.save(timeline=[event])
                    return dict(confirmation=False,answer='',result='请主管接管未完成的子任务：'+question+'\n'+line,
                                pending=False,silent=False,blocked=True,takeover=True)
                if req['kind']!='request_access' and len(cache)<64:
                    cache[common if action=='answer_all' and common else key]=[action,detail]
                if reused:
                    node['reused_consult']=key
                node['last_consult']=key
                from .work_progress import remember_decision
                remember_decision(node, question, line)
                node['steps'].append('申请：'+question+'\n主管业务决定（不改变权限）：'+line)
                job.save(timeline=[event])
                return None
