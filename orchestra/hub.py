"""多画布入口。每个画布单独排队，统一限制同时运行的任务。"""
import json
import logging
import re
import shutil
import hashlib
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from . import artifacts, board, areas, tasks, relations, planner, meetings, metrics, org_adjust, org_advisor, memories
from . import rehearsal, office_design, office_outfits
from . import communications, files_flow, task_config
from .board import require
from .runtime import Job
from . import metering, scheduler, idle_context, delivery, verifier, progress_eval, work_progress


class Hub:
    def __init__(self, desk):
        self.main = desk
        self.folder = desk.folder / "canvas"
        self.folder.mkdir(exist_ok=True)
        # 旧版布尔值只授权常规申请，不能在升级时静默扩大范围。
        self.auto_approve = self.read("auto_approve", False) == "all"
        self.system_defaults = self.read('system_defaults', {})
        board.validate_defaults(self.system_defaults, system=True)
        desk.hub = self
        desk.canvas_id = "default"
        self.desks = {"default":desk}
        self.lock = threading.RLock()
        self.worker_limit = 8
        self.pool = ThreadPoolExecutor(max_workers=self.worker_limit, thread_name_prefix="Orchestra")
        self.meeting_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="OrchMeet")
        self.jobs = {}
        self.waiting_jobs = []
        self.active_lanes = set()
        self.index = self.read("index", {"default":"主画布"})
        self.timers = self.read("timers", [])
        self.pending_dispatches = self.read("timer_dispatches", [])
        desk.paused = self.read('paused', False) is True
        self.meeting_cancels = {}
        self.memory_running = set()
        # 仅在切换画布时为同一工作流窗口中转一次，不进入视图配置、任务库或模型上下文。
        self.chat_drafts = {}
        self.workflow_open = False
        self.on_notification = self.on_delivery = None
        self.deliveries = delivery.Deliveries()
        self.on_pending = None
        self.pending_routes = []
        self.office_previews = {}
        self.office_drafts = {}
        self.stop = threading.Event()
        self.wake_idle = threading.Event()
        self.idle_ready = set()
        self.idle_faults = {}
        self.idle_until = {}
        self.clear_blocked = {}

    def active_canvas(self, requested=""):
        req_id = str(requested or "").strip()
        if req_id in self.index:
            return req_id, False
        saved = str(self.read("office_global", {}).get("canvas") or "default")
        resolved = saved if saved in self.index else "default"
        return resolved, bool(req_id and req_id != resolved)

    def _job_state(self, desk, ident):
        # 模型调用未返回时，工作线程还没走到下一个暂停检查点。
        job = self.jobs.get(ident)
        state = job.state if job and job.desk is desk else desk.states.get(ident)
        if desk.paused and state and state.get('status') == '执行中':
            return dict(state, status='已暂停')
        return state

    def read(self, name, default):
        path = self.folder / (name+".json")
        return json.loads(path.read_text("utf8")) if path.exists() else default

    def store(self, name, data):
        tmp = self.folder / (name+".new")
        tmp.write_text(json.dumps(data,ensure_ascii=False), "utf8")
        tmp.replace(tmp.with_suffix(".json"))

    def desk(self, key):
        require(key in self.index, "画布不存在")
        if key not in self.desks:
            desk = type(self.main)(self.folder / key)
            desk.catalog = self.main.catalog
            desk.paused = self.main.paused
            desk.hub = self
            desk.canvas_id = key
            self.desks[key] = desk
        return self.desks[key]

    def start(self, desk, req, tree=None, grant=None, timeline=None):
        graph = board.load(desk.folder)
        require(not self.stop.is_set() and not desk.paused, '已暂停全部任务')
        require(sum(not j.finished for j in self.jobs.values())<60, '队列已满')
        if tree is None:
            size = len(req['message'].strip())
            require(0 < size <= tasks.MAX_MESSAGE, f'请填写 1 至 {tasks.MAX_MESSAGE} 字的消息')
            if size > 24000:
                require(req.get('source')=='main' and not req.get('batch_targets') and not req.get('scheduled')
                        and req.get('kind','normal')=='normal' and not req.get('attachment_target')
                        and not any(r.get('portal') and r['id']==req['target'] for r in graph['rooms']),
                        '超长任务书请单发给本画布的主管')
            if 'batch_targets' in req:
                require(req.get('source') == 'main', '批次只能由主管发起')
                tree = tasks.create_batch(req, graph, desk.catalog.stamp())
                for child in tree['nodes'][1:]:
                    target = child['target']
                    task_config.available_route(graph, dict(req, target=target), desk.catalog)
                    require(relations.allowed(graph,'main',target,child['action']), '该方向不允许发送消息')
                    require(not next(r for r in graph['rooms'] if r['id']==target).get('paused'), '批次员工已暂停')
            else:
                task_config.available_route(graph,req,desk.catalog)
                require(relations.allowed(graph,req['source'],req['target'],'notice' if req.get('kind')=='notice' else 'send'),
                        '该方向不允许发送消息')
        else:
            task_config.refresh(tree, graph, desk.catalog)
            require(not tree.get('effect'),'请先在原任务中核实上次操作是否已生效')
            # 统一在授权核验后、排队落盘前迁移。只读详情和已终结历史不走此路径。
            root = next(n for n in reversed(tree['nodes']) if not n.get('parent'))
            verifier.sync_requirements(tree, root, org_adjust.with_temporary(graph, tree))
            if tree.get('work_plan'):
                work_progress.migrate(tree['work_plan'])
            active=tasks.current(tree)
            if tree.pop('restart_pending', None):
                active['resume_from'] = '安全断点'
            elif tree['status'] in ('失败','已中断','冷却重试中','预算挂起'):
                active['resume_from'] = tree['status']
            tree.pop('clean_pause', None)
            tree.pop('user_paused', None)
            tree.pop('_clock_paused', None)
            # 手动续办不继承旧的自动等待许可。
            tree.pop('file_wait', None)
            if active['state'] in ('失败','已中断','等待授权','待确认','冷却重试中'):
                active.update(state='待处理', live_op='排队中')
                active.pop('error',None)
            tree.update(status='排队中',error='',question='',graph=graph['revision'],scope=tasks.scope(graph))
            tree.pop('approval',None)
        if tree is not None:
            task_config.bind(tree, org_adjust.with_temporary(graph, tree), desk.catalog)
        job=Job(desk,req,graph,tree=tree,approval=grant)
        job.db.save(job.t,clear=True,timeline=timeline)
        job.state=tasks.public(job.t)
        desk.states[job.id]=job.state
        self.jobs[job.id]=job
        lane=(desk,tasks.current(job.t)['target'])
        self.waiting_jobs.append((lane, job))
        self._dispatch_jobs()
        return {'id':job.id}

    def _dispatch_jobs(self):
        # 持有 Hub 锁；同一员工的任务串行，但排队中的任务按优先级、入队先后选取。
        while not self.main.paused and not self.stop.is_set() and len(self.active_lanes) < self.worker_limit:
            ready = [pair for pair in self.waiting_jobs if pair[0] not in self.active_lanes]
            if not ready:
                break
            lane, job = min(ready, key=lambda pair: scheduler.RANK[pair[1].t.get('priority', 'normal')])
            self.waiting_jobs.remove((lane, job))
            self.active_lanes.add(lane)
            self.pool.submit(self._run_job, lane, job)

    @staticmethod
    def _put_finished_state(desk, ident, state, limit=80):
        # 保持按最新终结顺序裁剪内存缓存；SQLite 持久历史不受影响。
        desk.states.pop(ident, None)
        desk.states[ident] = state
        old = [k for k, v in desk.states.items() if v['finished']]
        for k in old[:-limit]:
            desk.states.pop(k, None)

    def _wake_canvas(self, cid=None, room_id=None):
        if cid is None:
            self.clear_blocked.clear()
            self.idle_until.clear()
        else:
            if room_id is None:
                for key in [k for k in self.clear_blocked if k[0] == cid]:
                    self.clear_blocked.pop(key, None)
            else:
                self.clear_blocked.pop((cid, room_id), None)
            self.idle_until.pop(cid, None)
        self.wake_idle.set()

    def _refresh_pending(self):
        routes = self.deliveries.refresh(self)
        if routes != self.pending_routes:
            if self.on_pending:
                self.on_pending(routes)
            self.pending_routes = routes

    def notify_user(self, desk, sender, message, kind='info', *, state=None):
        # 并行分支可能持有任务锁，此处仅登记事件，不反向获取 Hub 锁。
        desktop = self.on_delivery
        callback = desktop or self.on_notification
        if not callback or self.stop.is_set():
            return
        cid = desk.canvas_id
        key = (cid, '', 'inbox', tasks.uid()) if state is None else delivery.identity(cid, state)
        if not self.deliveries.begin(key):
            return
        try:
            canvas = self.index.get(cid, '')
            title = ' · '.join(filter(None, (canvas, sender)))
            if desktop:
                desktop(title, message, kind, key)
            else:
                callback(title, message, kind)
        except Exception:
            self.deliveries.mark(key, 'failed')
            logging.exception('Orchestra 桌面提醒失败')
        self.wake_idle.set()

    def _notify_job(self, job):
        state = job.state
        status = state['status']
        if not state['done'] or status in ('已取消', '已接收', '冷却重试中'):
            return
        # 业务请示留在主管链内；只有已到用户的答复、授权与核实才可跨层提醒。
        active = state.get('active') or state.get('target')
        direct = relations.allowed(job.graph, 'main', active, 'send')
        sender = job._room_name(active) if direct else '任务中心'
        kind = 'warn'
        if state.get('approval'):
            if state['approval']['id'] in job.notified_approvals:
                return
            text = '等待授权，请在应用内核对请求'
        elif state.get('uncertain'):
            text = '操作结果待核实，请查看任务详情'
        elif status == '预算挂起':
            if not direct:
                return
            text = '预算不足，请核对用量'
        elif state.get('question') or status == '待确认':
            text = '等待答复，请查看任务详情'
        elif status in ('失败', '已中断', '超时', '部分完成'):
            if not direct:
                return
            text = f'任务{status}，请查看任务详情'
        elif (status == '已完成' and state.get('source') == 'main' and state.get('result')
              and not job.t.get('silent') and not any(n.get('notified_user') for n in job.t['nodes'])):
            text, kind = '收到新回复', 'info'
        else:
            return
        self.notify_user(job.desk, sender, text, kind, state=state)

    def _run_job(self, lane, job):
        desk = job.desk
        try:
            job.run()
        finally:
            with self.lock:
                if self.jobs.get(job.id) is job:
                    if job.id in desk.states:
                        self._put_finished_state(desk, job.id, job.state)
                        if self.on_delivery or self.on_notification:
                            try:
                                self._notify_job(job)
                            except Exception:
                                # 提醒失败不得占住调度槽位。
                                logging.exception('Orchestra 任务提醒失败')
                    del self.jobs[job.id]
                self.active_lanes.discard(lane)
                if not self.stop.is_set():
                    self._dispatch_jobs()
                    self._wake_canvas(desk.canvas_id)

    def _continue_message(self, desk, req):
        """仅把单发的明确续办指令关联到同一画布、收件人和话题，绝不从正文猜测授权。"""
        text = req.get('message', '').strip()
        if (not text or len(text)>24000 or req.get('kind','normal') != 'normal' or
                any(req.get(k) for k in ('reset','files','batch_targets','scheduled','criterion','reference_targets',
                                         'attachment_target','budget_tokens','budget_policy'))):
            return
        pause = communications.pause_command(text)
        if pause is not None and req.get('source') == 'main':
            active = [job for job in self.jobs.values() if job.desk is desk and not job.finished
                      and job.t['status'] == '执行中' and job.state.get('target') == req.get('target')
                      and (job.state.get('task') or '') == (req.get('task') or '')]
            if active and (pause or any(job.t.get('user_paused') for job in active)):
                require(len(active) == 1, '有多个运行任务，请在任务中心选择具体任务')
                return active[0].set_user_pause(pause)
        ids = re.findall(r'(?<![a-zA-Z0-9])[0-9a-f]{24}(?![a-zA-Z0-9])', text)
        command = re.match(r'^(?:请)?(?:继续|接续|续办|重试|恢复)(?:执行|办理|处理|推进)?'
                           r'(?:刚才的?|上次的?|之前的?|原来?的?|上一[条个项])?(?:任务|工作|开发|计划)?(?:[，,：:。！!；;\s]|$)', text)
        if ids:
            # 编号也可能只是日志或引用，否定、询问和纯报告均不能触发重放。
            if not command and not re.search(r'(?:^|[，,。；;：:\s])请(?:[^，,。？！；;\n]{0,32}判断能否|自行)?(?:接续|续办|继续|重试|恢复)', text):
                return
            require(len(set(ids)) == 1, '请只指定一个要续办的任务编号')
        elif not command:
            return
        matches = [s for s in desk.states.values() if s.get('source')=='main' and s.get('target')==req['target']
                   and (s.get('task') or '') == (req.get('task') or '') and not s.get('batch_targets')
                   and (not ids or s['id']==ids[0])]
        if not matches and not ids:
            return
        require(matches, '未找到当前对话中的原任务，请检查任务编号')
        candidates = [s for s in matches if not s['finished'] or s['status']=='部分完成']
        if not ids and not candidates:
            return
        require(len(candidates)==1, '请在原任务中继续，或在消息里指定要续办的任务编号')
        state = candidates[0]
        require(ids or state['id']==matches[-1]['id'], '最近一条任务已结束，请指定要续办的原任务编号')
        graph = board.load(desk.folder)
        task_config.available_route(graph, req, desk.catalog)
        require(relations.allowed(graph, 'main', req['target'], 'send'), '该方向不允许发送消息')
        require(state['status'] in ('失败','已中断','部分完成') and not state.get('approval') and not state.get('uncertain'),
                '请在原任务中处理当前状态，未新建任务')
        require(not state.get('needs_renew'), '原任务时长或调用额度已用尽，请在任务详情核对后延长')
        return self.control(desk, dict(op='retry', id=state['id'], rev=state['rev'], message=text), from_chat=True)

    def control(self, desk, req, *, from_chat=False):
        ident,op=req['id'],req['op']
        job=self.jobs.get(ident)
        if job and not job.state['done']:
            require(not self.stop.is_set(), '工作台正在退出')
            require(job.desk is desk and op in ('cancel', 'approve'), '任务正在运行')
            pending = next((pair for pair in self.waiting_jobs if pair[1] is job), None)
            require(not pending or op == 'cancel', '任务仍在排队')
            if pending is None:
                with job.tree_lock:
                    require(not job.finished and not job.t['finished'] and job.t['status'] in ('执行中', '排队中'), '运行已结束，请刷新')
                    if 'rev' in req:
                        require(job.t['rev']==req['rev'], '任务已更新，请刷新')
                    if op == 'approve':
                        require(not self.stop.is_set(), '工作台正在退出')
                        job.decide_branch(req)
                        return {'id': ident}
                    job.cancel.set()
                return {}
        t=desk.tasks.load(ident)
        if from_chat:
            root = t['nodes'][0]
            require(not t.get('scheduled') and not t.get('portal_hops') and not t.get('effect')
                    and not t.get('approval') and root['kind']=='normal' and root.get('provider')!='portal'
                    and not any(c.get('pending_wait') for c in t['nodes']), '请先在原任务核对待办事项')
            if t['status']=='部分完成':
                require(not t.get('had_attachments') and not t.get('archived_rooms') and root is tasks.current(t),
                        '原任务附件或临时员工已释放，不能直接续办')
                work_progress.checkpoint_partial(t, root)
                root.update(state='待处理', output='', resuming_partial=True)
                root.pop('finished_at', None)
                t.update(status='已中断', finished=False, completion_report=None, verify_attempts=0)
        require(not t['finished'],'任务已结束')
        if 'rev' in req:
            require(t['rev']==req['rev'],'任务已更新，请刷新')
        n=tasks.current(t)
        grant=None
        if op=='resume_budget':
            require(t.get('status') == '预算挂起', '任务当前未因预算挂起')
            require(req.get('rev') == t['rev'], '任务已更新，请刷新')
            limits = metering.settings(req, t)
            bt = limits['budget_tokens']
            require(bt == 0 or bt > int(t.get('in_tokens', 0)) + int(t.get('out_tokens', 0)), '追加后的 Token 预算仍低于已用量')
            t.update(budget_tokens=bt, budget_warning='')
            t['events'].append('用户追加预算并恢复任务')
            for item in t['nodes']:
                if item['state'] == '预算挂起':
                    item.pop('pending_wait', None)
                    item['state'] = '待处理'
            return self.start(desk, {}, t, timeline=[(n['target'], 'main', 'budget_resumed',
                                                       '用户追加预算并恢复任务', n['id'])])
        if op=='approve':
            grant=t.get('approval')
            require(grant and grant['id']==req.get('approval'),'授权已失效')
            if req.get('task_scope') is True:
                require(grant.get('scope_label') and grant.get('scope') and req.get('rev') == t['rev'],
                        '当前操作不支持任务授权或授权已过期')
                grant=dict(grant,task_scope=True)
            if req.get('accept') is not True:
                op='cancel'
        if op=='cancel':
            from . import tool_dispatch
            for c in t['nodes']:
                c.pop('budget_reply', None)
                c.pop('pending_wait', None)
                if c.get('tool_queue') and t.get('effect_node')!=c['id']:
                    tool_dispatch.abandon(c,'已取消，后续操作不再执行。')
                if c['state'] not in ('已完成','已接收','已改派','已接管'):
                    c['state']='已取消'
            t.update(status='已取消',finished=True,approval=None,question='',files=[])
            t.pop('resume_at', None)
            t.pop('file_wait', None)
            desk.tasks.save(t,clear=True,end=True)
            if job:
                self.waiting_jobs[:] = [pair for pair in self.waiting_jobs if pair[1] is not job]
                self.jobs.pop(ident, None)
            self._put_finished_state(desk, ident, tasks.public(t))
            self._wake_canvas(desk.canvas_id)
            return {}
        if op=='respond':
            require(req.get('rev')==t['rev'],'答复版本失效，请刷新')
            require(t['status']=='待确认','没有待答复问题')
            t.pop('business_decisions',None)
            if n.get('user_form') or 'form_id' in req:
                from . import forms
                reply_event = forms.respond(t, board.load(desk.folder), req)
            else:
                text=str(req.get('message') or '').strip()
                require(0<len(text)<=24000,'答复无效')
                n.pop('last_consult',None)
                n.pop('reused_consult',None)
                from .work_progress import remember_decision
                remember_decision(n, t['question'], text)
                n['reply']=text
                n['steps'].append('主管对「'+t['question']+'」的答复：'+text)
                reply_event = '用户答复：'+text[:120]
        if op=='retry':
            prev_stall = n.get('stall_report')
            n.pop('recent_turns', None)
            n.pop('loop_guard', None)
            n.pop('loop_hint', None)
            n.pop('stall_state', None)
            progress_eval.resume(n, t)
            n.pop('cost_pressure', None)
            n.pop('suppressed_tools', None)
            n.pop('planning_only', None)
            n.pop('write_conflicts', None)
            n.pop('self_correct', None)
            if isinstance(prev_stall, dict) and prev_stall.get('reason'):
                n['recovery_guidance'] = f"上次中断原因：{prev_stall['reason']}。请勿重复同一无效操作（{prev_stall.get('tool', '')}），优先读取已有成果或换一种有效方案推进。"
            require(t['status'] in ('失败','已中断','冷却重试中'),'当前无需重试')
            t.pop('resume_at',None)
            from . import tool_dispatch, tool_recovery
            if t.get('effect'):
                require(req.get('verified') is True and type(req.get('applied')) is bool,'先核实上一次操作是否已生效')
                require(t.get('effect_node',n['id'])==n['id'],'请在原操作的节点核实')
                if req.get('applied'):
                    if n.get('pending'):
                        tool_dispatch.settle(n,n['pending'],'用户已核实操作完成',reused=True)
                    n.pop('pending',None)
                    n['steps'].append('用户已核实操作完成，禁止重复：'+t['effect'])
                elif n.get('pending') and t.get('scope')==tasks.scope(board.load(desk.folder)):
                    graph=org_adjust.with_temporary(board.load(desk.folder), t)
                    scope=areas.effective(graph,board.effective_rooms(graph, desk)[n['target']])
                    require(tool_recovery.verify(scope,n['pending'])!='confirmed',
                            '当前文件已符合目标，不能直接重复写入。请核对后选择已生效。')
                t.pop('effect')
                t.pop('effect_detail',None)
                if (n.get('last_tool_error') or {}).get('uncertain'):
                    n.pop('last_tool_error', None)
                if not req.get('applied'):
                    t.pop('effect_node',None)
                    t.pop('effect_fp',None)
            tool_dispatch.recover(t)
            note=req.get('message','')
            if from_chat and re.fullmatch(r'(?:请)?(?:继续|接续|续办|重试|恢复)(?:执行|办理|处理|推进)?(?:刚才的?|上次的?|之前的?|原来?的?|上一[条个项])?(?:任务|工作|开发|计划)?[。！!\s]*', note):
                # 单纯的继续不是改口，不撤销已生成的安全队列、付费回复或业务决定。
                note = ''
            if note:
                require(isinstance(note,str) and req.get('rev')==t['rev'] and not n.get('coordinator')
                        and n.get('provider')!='portal' and n.get('kind')!='notice','无法为当前节点补充指示')
                # 聊天中的续办指令只交给收件主管，不把原文泄露给失败的叶节点。
                recipient = t['nodes'][0] if from_chat else n
                communications.enqueue(t,recipient['id'],note)
                if n.get('pending') or n.get('tool_queue'):
                    tool_dispatch.abandon(n,'用户补充指示，旧请求剩余项不再执行。')
                n.pop('budget_reply',None)
                n.pop('reply_stamp',None)
                n.pop('return_result',None)
                t.pop('business_decisions',None)
            # 沿 waiting_batch 和串行 parent 恢复真正中断的叶节点，保留已完成兄弟分支。
            by_id = {item['id']: item for item in t['nodes']}
            children_of = {}
            for item in t['nodes']:
                if item.get('parent'):
                    children_of.setdefault(item['parent'], []).append(item['id'])
            queue = list(n.get('waiting_batch', []))
            # 若当前节点本身处于嵌套串行/并行分支中，也检查其后代。
            if n['state'] in ('受阻', '失败', '已中断', '等待子任务', '等待并行子任务'):
                queue.extend(children_of.get(n['id'], []))
            visited = set()
            while queue:
                cid = queue.pop(0)
                if cid in visited or cid not in by_id:
                    continue
                visited.add(cid)
                child = by_id[cid]
                if child.get('state') in ('已完成', '已接收', '已取消', '已改派', '已接管'):
                    continue
                queue.extend(child.get('waiting_batch', []))
                queue.extend(children_of.get(cid, []))
                if child['state'] in ('受阻', '失败', '已中断'):
                    # 旧版回传熔断后交主管处理，不能把已做过的工作从头再派一次。
                    if (from_chat and child['state']=='受阻' and child['id'] in n.get('waiting_batch', ())
                            and child.get('output','').startswith('通信循环熔断')):
                        continue
                    progress_eval.resume(child, t)
                    child.update(state='待处理', output='')
                    for field in ('blocked','error','finished_at','recent_turns','pending_wait','planning_only','write_conflicts','self_correct',
                                  'dependency_blocked','provider_failure'):
                        child.pop(field, None)
                    if req.get('rebuild'):
                        child.update(rebuild=True, images_sent=False)
            # 若当前节点在某个并行/串行父分支内且已中断，让运行回到最近的等待批节点统一推进。
            if n.get('parent') and any(p.get('waiting_batch') and p.get('state') in ('等待并行子任务', '等待子任务')
                                       for p in t['nodes']):
                anc = by_id.get(n['parent'])
                batch_root = None
                while anc is not None:
                    if anc.get('waiting_batch') and not anc.get('parent'):
                        batch_root = anc
                        break
                    if anc.get('waiting_batch'):
                        batch_root = anc
                    anc = by_id.get(anc.get('parent'))
                if batch_root is not None:
                    if n['state'] in ('受阻', '失败', '已中断'):
                        n.update(state='待处理', output='')
                        for field in ('blocked','error','finished_at','recent_turns','pending_wait','planning_only','write_conflicts','self_correct'):
                            n.pop(field, None)
                    # 把嵌套等待路径上的父节点保持在等待态，由 run_batch/drive_branch 逐级恢复到叶节点。
                    cur_up = by_id.get(n.get('parent'))
                    while cur_up is not None:
                        if cur_up.get('waiting_batch'):
                            cur_up['state'] = '等待并行子任务'
                        elif cur_up['state'] in ('失败', '已中断', '受阻'):
                            cur_up['state'] = '等待子任务'
                        if cur_up['id'] == batch_root['id']:
                            break
                        cur_up = by_id.get(cur_up.get('parent'))
                    t['current'] = batch_root['id']
                    n = batch_root
            if req.get('backup'):
                require(not n.get('pending'),'请先处理未完成的工具操作')
                graph = org_adjust.with_temporary(board.load(desk.folder), t)
                room=next(r for r in graph['rooms'] if r['id']==n['target'])
                require(room.get('backup') and room['backup']!=room['profile'],'无可用备用配置')
                n.update(backup=True,images_sent=False)
            if req.get('profile'):
                require(not n.get('pending'),'请先处理未完成的工具操作')
                pid=str(req['profile']).strip()
                g=board.load(desk.folder)
                valid={p['id'] for p in g.get('profiles',[])} | {r['id'] for r in desk.catalog.view().get('rows',[]) if r.get('ready')}
                require(pid in valid,'指定的模型配置不存在或不可用')
                n.update(override_profile=pid,images_sent=False,rebuild=True)
                n.pop('backup',None)
            if req.get('rebuild'):
                n.update(rebuild=True,images_sent=False)
            if req.get('renew') is True:
                g=board.load(desk.folder)
                if t.get('limit'):
                    t['limit']=t['calls']+g.get('rounds',8)
                t['seconds']=g.get('seconds',600)
                t['events'].append('用户已延长任务时长')
            require((not t.get('limit') or t['calls']<t['limit'] or tasks.paid_checkpoint(t)) and t['seconds']>0,'剩余时长不足')
        tl=None
        if op=='respond':
            tl=[(n['target'],'main','user_responded',reply_event,n['id'])]
        elif op=='approve':
            action = '用户批准任务内复用：' if grant.get('task_scope') else '用户批准单次操作：'
            tl=[(n['target'],'main','user_approved',action+grant['title'][:120],n['id'])]
        elif op=='retry':
            tl=[(n['target'],'main','user_retried','用户发起重试'+('（切换备用）' if req.get('backup') else ''),n['id'])]
        return self.start(desk,{},t,grant,timeline=tl)

    def _portal_id(self, peer_id):
        return 'portal_' + peer_id

    def _ensure_portal(self, desk, peer_id, peer_name, peer_theme):
        g = board.load(desk.folder)
        rid = self._portal_id(peer_id)
        label = ('外交 · ' + peer_name)[:40]
        existing = next((r for r in g['rooms'] if r.get('portal') == peer_id), None)
        require(existing is not None or all(r['id'] != rid for r in g['rooms']), '外交官编号已被占用')
        other_names = {r['name'].strip().casefold() for r in g['rooms'] if r is not existing}
        if label.casefold() in other_names:
            label = (label[:33] + '-' + peer_id[:5])[:40]
        if existing is not None:
            existing.update(name=label, color=peer_theme if peer_theme in board.THEMES else 'jade', portal=peer_id)
        else:
            main_room = next(r for r in g['rooms'] if r['id'] == 'main')
            x, y = org_adjust._find_safe_pos(g, main_room)
            g['rooms'].append(dict(
                id=rid, name=label, x=x, y=y, profile='', backup='',
                mode='controlled', agent=False, level=0, deny_files=True,
                policy='always', context='separate', accept=True, delegate=True,
                bridge=False, paused=False, memory='跨画布外交官：连接画布「'+peer_name+'」',
                color=peer_theme if peer_theme in board.THEMES else 'jade',
                notes='', workspace='', group='', portal=peer_id,
            ))
            if not any({'main', rid} == set(e) for e in g['edges']):
                g['edges'].append(['main', rid])
        return board.update(desk.folder, dict(g, _preserveAccess=True), change_portals=True)

    def _remove_portal(self, desk, peer_id):
        g = board.load(desk.folder)
        if not board.detach_portals(g, peer_id):
            return g
        return board.update(desk.folder, dict(g, _preserveAccess=True), change_portals=True)

    def _sync_peer_portals(self, canvas_id, name, theme):
        for cid in list(self.index):
            if cid == canvas_id:
                continue
            peer = self.desk(cid)
            if peer.busy or any(j.desk is peer and not j.finished for j in self.jobs.values()):
                continue
            pg = board.load(peer.folder)
            if any(r.get('portal') == canvas_id for r in pg['rooms']):
                self._ensure_portal(peer, canvas_id, name, theme)

    def _canvas_meta_list(self):
        rows = []
        for cid, cname in self.index.items():
            g = board.load(self.desk(cid).folder)
            linked = [r['portal'] for r in g['rooms'] if r.get('portal') and r['portal'] in self.index]
            rows.append(dict(id=cid, name=cname, theme=g.get('theme', 'jade'), bg=g.get('bg', ''), linked=linked))
        return rows

    def relay_portal(self, *, from_canvas, target_canvas, sender_label, message, hops, cancel_event, deadline):
        require(hops < 3, '跨画布通信跳数超限，已阻止循环')
        with self.lock:
            require(target_canvas in self.index, '目标画布不存在')
            peer_desk = self.desk(target_canvas)
            peer_name = self.index[target_canvas]
            from_name = self.index.get(from_canvas, from_canvas)
            pg = board.load(peer_desk.folder)
            portal = next((r for r in pg['rooms'] if r.get('portal') == from_canvas), None)
            require(portal is not None, f'画布「{peer_name}」尚未拼接本画布')
            portal_id = portal['id']
            rooms_by_id = {r['id']: r for r in pg['rooms']}
            candidates = []
            for e in pg['edges']:
                if portal_id not in e:
                    continue
                other_id = e[1] if e[0] == portal_id else e[0]
                rm = rooms_by_id.get(other_id)
                if not rm or other_id == 'main' or rm.get('portal') or not rm.get('profile') or rm.get('paused'):
                    continue
                if relations.allowed(pg, portal_id, other_id, 'send') or relations.allowed(pg, portal_id, other_id, 'delegate'):
                    candidates.append(rm)
            if not candidates:
                require(relations.allowed(pg, portal_id, 'main', 'send'), '对端外交官无权向主管投递消息')
                # 收件箱的来源标签不是用户正文，不占用已校验的消息额度。
                require(len(message) <= 24000, '跨画布消息不能超过 24000 字')
                text = f'[来自画布「{from_name}」· {sender_label}]\n{message}'
                now = time.time()
                with peer_desk.tasks.open() as db:
                    db.execute('INSERT INTO inbox VALUES(?,?,?,?,?,?,0)',
                               (tasks.uid(), '', portal_id, '跨画布来信', text, now))
                    db.execute('INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)',
                               (tasks.uid(), '', portal_id, from_name, 'portal_received', f'收到跨画布来信：{message[:100]}', from_canvas, now))
                self.notify_user(peer_desk, from_name, '收到跨画布来信，请查看收件箱')
                return f'已送达画布「{peer_name}」主管收件箱。'
            candidates.sort(key=lambda r: (0 if r.get('delegate') else 1, r['name']))
            dest = candidates[0]
            kind = 'normal'
            forwarded = f'[来自画布「{from_name}」· {sender_label}]\n{message}'
            res = self.start(peer_desk, dict(source=portal_id, target=dest['id'], message=forwarded,
                                             kind=kind, revision=pg['revision'], portal_hops=hops + 1))
            child_id = res['id']
        # 锁外等待对端画布任务完成
        while True:
            require(not cancel_event.is_set(), '已取消')
            require(time.monotonic() < deadline, '等待对端画布超时')
            with self.lock:
                st = peer_desk.states.get(child_id)
                if st and st.get('done'):
                    if st['status'] in ('已完成', '已接收'):
                        return st.get('result') or f'画布「{peer_name}」已处理完成。'
                    return f'画布「{peer_name}」当前状态：{st["status"]}（请前往该画布处理）'
            cancel_event.wait(0.08)
    def _clear_canvas_history(self, desk, key, req):
        """只处理当前画布的会话文件，包括旧路由、员工间消息和仅含摘要的会话。"""
        with desk.lock:
            allow_stopped = req['op']=='clear_canvas_context'
            require(not desk.busy and not any(not state.get("finished") and not
                    (allow_stopped and state.get('status') in ('失败','已中断'))
                    for state in desk.states.values()),
                    "当前画布还有未结束的任务，请先完成或取消")
            require(not any(cid == key for cid, _ in self.memory_running), "正在整理员工记忆，请稍后重试")
            return self._clear_sessions(desk, key, req)

    def _clear_sessions(self, desk, key, req, *, room_id=None):
        """持有 desk.lock。仅内部员工定时清空可跳过手动二次确认。"""
        digest = hashlib.sha256((key+'|delete-history|'+req['op']).encode())
        sessions = {}
        count = skipped = 0
        for path in sorted(desk.folder.glob("*.json")):
            ident = path.stem
            if len(ident) != 24 or not all(ch in "0123456789abcdef" for ch in ident):
                continue
            data = path.read_bytes()
            try:
                chat = json.loads(data)
            except (ValueError, UnicodeError):
                skipped += 1
                continue
            if not isinstance(chat, dict) or chat.get("id") != ident or not isinstance(chat.get("history"), list):
                skipped += 1
                continue
            if room_id is not None:
                if chat.get('target') != room_id:
                    continue
                if ident in desk.busy or any(t.get('pending') for t in chat['history']):
                    return None
            count += len(chat["history"])
            digest.update(ident.encode())
            digest.update(hashlib.sha256(data).digest())
            sessions[path] = data if room_id is not None or "stamp" in req else None
        info = dict(canvas=self.index[key], sessions=len(sessions), count=count,
                    skipped=skipped, stamp=digest.hexdigest())
        if room_id is None:
            if "stamp" not in req:
                return info
            require(req["stamp"] == info["stamp"], "会话内容已更新，请重新确认")
        # 会话文件同时保存摘要、待接收消息和客户端续接信息。保留任务库与长期记忆。
        removed = []
        try:
            for path in sessions:
                path.unlink()
                removed.append(path)
        except OSError:
            for path in removed:
                with path.open("xb") as restore:
                    restore.write(sessions[path])
            raise
        from . import chat_images
        for path in removed:
            desk.context_samples.pop(path.stem, None)
            chat_images.clear(desk.folder, path.stem)
        if room_id is None:
            memories.history_cleared(desk)
        desk.history_epoch = getattr(desk, 'history_epoch', 0) + 1
        desk.auto_cleared = room_id is not None
        info['history_epoch'] = desk.history_epoch
        return info

    def _park_draft(self, key, req):
        client, draft = req.get('client'), req.get('draft')
        require(isinstance(client, str) and 0 < len(client) <= 64, '请在原工作流窗口暂存草稿')
        require(isinstance(draft, dict) and draft.get('canvas') == key and draft.get('source') == 'main',
                '草稿所属会话不匹配')
        targets, files, budget = (draft.get(k) for k in ('targets', 'files', 'budget'))
        require(isinstance(targets, list) and len(targets) <= 150 and all(isinstance(t, str) for t in targets)
                and len(set(targets)) == len(targets) and draft.get('kind') in ('normal', 'notice', 'ask')
                and all(type(draft.get(k)) is bool for k in ('reset', 'hidden', 'required'))
                and all(isinstance(draft.get(k), str) for k in ('task', 'criterion', 'text'))
                and isinstance(files, list) and len(files) <= 12 and all(isinstance(f, dict) for f in files)
                and isinstance(budget, dict) and budget.keys() <= metering.DEFAULTS.keys() | {'lightweight'},
                '草稿格式异常，已保留在原窗口')
        metering.settings(budget, {})
        # 以序列化字节数限制总量，不静默淘汰其他画布的草稿。
        data = json.dumps(draft, ensure_ascii=False, separators=(',', ':')).encode('utf8')
        address = (client, key)
        used = sum(len(v) for k, v in self.chat_drafts.items() if k != address)
        require(len(data) <= 17_000_000 and used + len(data) <= 64_000_000,
                '未切换画布，请先移除较大的草稿附件或清空不用的草稿')
        self.chat_drafts[address] = data
        return {}

    def _form_open(self, req):
        """只打开当前待办内登记的目标；不接受客户端传入的网址或路径。"""
        from . import forms
        with self.lock:
            desk = self.desk(req.get('canvas', 'default'))
            state = self._job_state(desk, req.get('id')) or {}
            require(state.get('status') == '待确认' and state.get('form') and state.get('rev') == req.get('rev'),
                    '信息表已更新，请刷新')
            tree = desk.tasks.load(req['id'])
            require(tree['rev'] == req['rev'], '信息表已更新，请刷新')
            form = forms.authorize(tree, board.load(desk.folder), req.get('form_id'))
            field = next((f for f in form['fields'] if f['id'] == req.get('field')), {})
            kind = field.get('type')
            require(kind in ('file', 'directory', 'link', 'login'), '请选择有效的信息项')
        if kind in ('link', 'login'):
            import webbrowser
            url = forms.safe_url(field.get('url'))
            require(webbrowser.open(url, new=2), '未能打开系统浏览器')
            return {'value': ''}
        from win32_dialogs import pick_directory, open_file
        from pages.webview2_host import call_on_ui, WebHostBase
        window = getattr(self, 'window', None)
        require(window, '请在原生窗口中选取，或直接填写路径')
        pick, title = (open_file, '选择文件') if kind == 'file' else (pick_directory, '选择目录')
        path = call_on_ui(WebHostBase(window), window, lambda: pick(title=title, parent=window), timeout=300)
        return {'value': path if isinstance(path, str) else ''}

    def request(self, req):
        if req['op'] == 'form_open':
            return self._form_open(req)
        if req["op"] == "pick_directory":
            from win32_dialogs import pick_directory
            from pages.webview2_host import call_on_ui, WebHostBase
            window = getattr(self, "window", None)
            require(window, "请在原生窗口中选取目录，或直接填写路径")
            path = call_on_ui(WebHostBase(window), window, lambda: pick_directory(title="选择共享目录", parent=window), timeout=300)
            return {"path":path if isinstance(path,str) else ""}
        if req["op"] in ("probe", "models"):
            # 只在锁内快照表单及密钥，实际请求不阻塞工作台。
            with self.lock:
                self.desk(req.get("canvas", "default"))
                catalog = self.main.catalog
                profile = catalog.probe_profile(req)
            return catalog.probe(req, profile)
        if req["op"] == "office_outfit":
            return office_design.outfit(self, req)
        if req["op"] == "office_design":
            return office_design.preview(self, req)
        if req["op"] == "office_apply_design":
            return office_design.apply(self, req)
        if req["op"] == "plan_workflow":
            with self.lock:
                key = req.get("canvas","default")
                desk = self.desk(key)
                catalog = self.main.catalog
                catalog_view = catalog.view()
                graph = board.load(desk.folder)
                local_profiles = graph["profiles"]
                ref = str(req.get("planner", "demo") or "demo").strip()
                planner_profile = catalog.resolve(ref) if ref.startswith("oit:") else None
                require(ref == "demo" or planner_profile is not None, "规划师配置须为离线演示或 OIT 共享配置")
                folder = desk.folder
            if planner_profile is None:
                return planner.generate(req, catalog_view, local_profiles, planner_profile, folder)
            from .profiles import CLI
            provider = CLI.get(planner_profile.get('preset'), 'api')
            account = scheduler.identity(ref, provider, planner_profile)
            with scheduler.acquire(account, scheduler.limit(graph, ref), self.stop, 120):
                return planner.generate(req, catalog_view, local_profiles, planner_profile, folder)
        if req["op"] == "update_memory_now":
            with self.lock:
                cid = req.get("canvas", "default")
                desk = self.desk(cid)
                catalog = self.main.catalog
                graph = board.load(desk.folder)
                room = next((r for r in graph["rooms"] if r["id"] == req.get("target")), None)
                require(room is not None, "员工不存在")
                require(req.get('expected_profile', room['profile']) == room['profile'], '员工绑定已变化，请重新打开员工属性')
                run_key = (cid, room["id"])
                require(run_key not in self.memory_running, "该员工正在整理记忆，请稍候")
                self.memory_running.add(run_key)
            try:
                return memories.run_update(desk, desk.tasks, graph, catalog, room["id"],
                                           force_scopes=req.get("scopes"), manual=True)
            except memories.MemoryUnavailable as exc:
                # 旧前端或弹窗打开后绑定失效：返回当前状态，不触发失败重试或清空记忆。
                with desk.lock:
                    return dict(updated=False, **memories.effective(desk, room),
                                **memories.status_view(desk, graph, room, str(exc)))
            finally:
                with self.lock:
                    self.memory_running.discard(run_key)
                    self.idle_until.pop(cid, None)
                    self.wake_idle.set()
        with self.lock:
            op = req["op"]
            if op == "office_building":
                key = req.get("canvas", "default")
                return rehearsal.building_payload(self, key)
            if op == "office_replay":
                return rehearsal.office_replay(self.desk(req.get("canvas", "default")), req.get("task"))
            if op == "office_artifacts":
                return rehearsal.office_artifacts(self.desk(req.get("canvas", "default")),
                                                  req.get("room_id"), req.get("offset", 0))
            if op == "office_draft":
                return rehearsal.draft_action(self, req.get("canvas", "default"), req)
            if op == "office_live":
                key = req.get("canvas", "default")
                return rehearsal.live_snapshot(self, key, rehearsal.draft_view(self, key, req))
            if op == "office_outfits":
                key = req.get("canvas", "default")
                desk = self.desk(key)
                view = rehearsal.draft_view(self, key, req)
                return office_outfits.preview(desk, board.load(desk.folder), view, req)
            key = req.get("canvas","default")
            desk = self.desk(key)
            catalog = self.main.catalog
            if op == 'park_draft':
                return self._park_draft(key, req)
            if op == 'system_defaults':
                values = req.get('values')
                if values is not None:
                    board.validate_defaults(values, system=True)
                    require(req.get('previous') == self.system_defaults, '全局策略已更新，请重新打开设置')
                    require(not self.memory_running and not any(not j.finished for j in self.jobs.values())
                            and not any(d.busy for d in self.desks.values()), '请在任务结束后修改全局策略')
                    self.store('system_defaults', values)
                    self.system_defaults = values.copy()
                    self.idle_ready.clear()
                    self.idle_until.clear()
                    self.wake_idle.set()
                return self.system_defaults.copy()
            if op == "auto_approve":
                if "enabled" in req:
                    require(type(req["enabled"]) is bool, "审批设置无效")
                    self.store("auto_approve", "all" if req["enabled"] else False)
                    self.auto_approve = req["enabled"]
                return {"enabled": self.auto_approve}
            if op=='tool_catalog':
                from . import toolsets
                options=toolsets.registry(desk.folder)
                return dict(builtin=toolsets.catalog(),mcp={k:v['description'] for k,v in options.items()},
                            path=str(desk.folder/'mcp_tools.json'))
            if op=="canvases":
                return self.index.copy()
            if op=='canvas_meta':
                return self._canvas_meta_list()
            if op=='update_canvas':
                name = str(req.get('name', self.index[key]) or '').strip()
                require(0 < len(name) <= 40, '画布名称须在 1 至 40 字之间')
                require(all(cid == key or cname != name for cid, cname in self.index.items()), '画布名称重复')
                theme = str(req.get('theme', '') or 'jade').strip()
                bg = str(req.get('bg', '') or '').strip()
                g = board.load(desk.folder)
                if 'revision' in req:
                    require(g['revision'] == req['revision'], '画布已更新，请重新打开属性')
                if 'seconds' in req and req['seconds'] != g.get('seconds', 600):
                    require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()),
                            '任务期间请勿更改时长')
                    g['seconds'] = req['seconds']
                if 'auxiliary_profile' in req and req['auxiliary_profile'] != g.get('auxiliary_profile', ''):
                    from .profiles import auxiliary_api
                    # 已入队任务固定辅助配置；新选择只对后续新任务生效。
                    if req['auxiliary_profile'] != '':
                        auxiliary_api(catalog, req['auxiliary_profile'])
                    g['auxiliary_profile'] = req['auxiliary_profile']
                auto_changed = req.get('auto_defaults', g.get('auto_defaults', {})) != g.get('auto_defaults', {})
                limits_changed = req.get('profile_limits', g.get('profile_limits', {})) != g.get('profile_limits', {})
                if auto_changed:
                    require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()),
                            '任务期间请勿更改自动策略')
                for field in ('budget_tokens', 'budget_policy', 'priority', 'max_concurrency',
                              'economy_route', 'profile_limits', 'auto_defaults'):
                    if field in req:
                        g[field] = req[field]
                g['theme'] = theme
                g['bg'] = bg
                with desk.lock:
                    updated = board.update(desk.folder, g)
                    if auto_changed or limits_changed:
                        self._refresh_idle(key, desk, updated)
                self.index[key] = name
                self.store('index', self.index)
                self._sync_peer_portals(key, name, theme)
                return {'id': key, 'name': name, 'board': updated, 'meta': self._canvas_meta_list()}
            if op=='delete_canvas':
                require(key != 'default', '主画布不能删除')
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()), '当前画布有运行中任务，不能删除')
                require(not any(c == key for c, _ in self.memory_running), '当前画布正在整理记忆，请稍后再删除')
                peers_with_portal = []
                for cid in list(self.index):
                    if cid == key:
                        continue
                    pd = self.desk(cid)
                    pg = board.load(pd.folder)
                    if any(r.get('portal') == key for r in pg['rooms']):
                        require(not pd.busy and not any(j.desk is pd and not j.finished for j in self.jobs.values()),
                                f'对端画布「{self.index[cid]}」有运行中任务，请稍后再删除')
                        peers_with_portal.append(pd)
                for pd in peers_with_portal:
                    self._remove_portal(pd, key)
                self.timers = [s for s in self.timers if s['canvas'] != key]
                self.store('timers', self.timers)
                self.idle_ready.discard(key)
                self.idle_until.pop(key, None)
                del self.index[key]
                self.store('index', self.index)
                saved_global = self.read("office_global", {})
                if saved_global.get("canvas") == key:
                    self.store("office_global", {"canvas": "default"})
                self.desks.pop(key, None)
                for address in list(self.chat_drafts):
                    if address[1] == key:
                        del self.chat_drafts[address]
                target_dir = self.folder / key
                if target_dir.exists():
                    shutil.rmtree(target_dir, ignore_errors=True)
                return {'fallback': 'default', 'meta': self._canvas_meta_list()}
            if op=='link_canvas':
                peer_id = str(req.get('peer', '') or '').strip()
                require(peer_id in self.index and peer_id != key, '请选择其他有效画布')
                peer_desk = self.desk(peer_id)
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()), '当前画布有运行中任务，请稍后再拼接')
                require(not peer_desk.busy and not any(j.desk is peer_desk and not j.finished for j in self.jobs.values()), '目标画布有运行中任务，请稍后再拼接')
                cur_g = board.load(desk.folder)
                peer_g = board.load(peer_desk.folder)
                updated = self._ensure_portal(desk, peer_id, self.index[peer_id], peer_g.get('theme', 'jade'))
                try:
                    self._ensure_portal(peer_desk, key, self.index[key], cur_g.get('theme', 'jade'))
                except Exception:
                    board.update(desk.folder, dict(cur_g, revision=updated['revision']), change_portals=True)
                    raise
                return {'board': updated, 'meta': self._canvas_meta_list()}
            if op=='unlink_canvas':
                peer_id = str(req.get('peer', '') or '').strip()
                require(peer_id in self.index and peer_id != key, '目标画布无效')
                peer_desk = self.desk(peer_id)
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()), '当前画布有运行中任务，请稍后再断开')
                require(not peer_desk.busy and not any(j.desk is peer_desk and not j.finished for j in self.jobs.values()), '目标画布有运行中任务，请稍后再断开')
                original = board.load(desk.folder)
                updated = self._remove_portal(desk, peer_id)
                try:
                    self._remove_portal(peer_desk, key)
                except Exception:
                    board.update(desk.folder, dict(original, revision=updated['revision']), change_portals=True)
                    raise
                return {'board': updated, 'meta': self._canvas_meta_list()}
            if op=="apply_plan":
                g = req.get("graph")
                require(isinstance(g, dict), "方案画布数据无效")
                for area in g.get('areas', []):
                    require(areas.valid_level(area.get('level', 1)) and area.get('level', 1) <= 1,
                            'AI 方案不能授予高于 L1 的工作区权限')
                for r in g.get("rooms", []):
                    require(r.get("mode", "controlled") != "native" and r.get("level", 0) <= 1,
                            "AI 方案不能直接启用原生模式或高于 L1 的写入权限")
                g = dict(g, auxiliary_profile='')
                target_mode = req.get("target", "new_canvas")
                if target_mode == "new_canvas":
                    name = str(req.get("name", "")).strip()
                    require(0<len(name)<=40 and name not in self.index.values(), "画布名称为空或重复")
                    uid = secrets.token_hex(8)
                    g = dict(g, revision=0)
                    board.detach_portals(g)
                    board.validate(g)
                    self.index[uid] = name
                    board.update(self.desk(uid).folder, g)
                    self.store("index", self.index)
                    return {"id": uid}
                require(target_mode == "replace_current", "不支持的应用目标")
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()),
                        "任务仍在运行，请先等待完成或取消")
                current = board.load(desk.folder)
                require(req.get("revision") == current["revision"], "画布已更新，请刷新后重试")
                g = dict(g, revision=current["revision"], auxiliary_profile=current.get('auxiliary_profile', ''))
                updated = board.update(desk.folder, g)
                return {"id": key, "board": updated}
            if op=="new_canvas":
                name = req["name"].strip()
                require(0<len(name)<=40 and name not in self.index.values(), "画布名称为空或重复")
                uid = secrets.token_hex(8)
                # 新画布不继承对额外模型的外发选择，包括复制、导入。
                g = dict(req["graph"], auxiliary_profile='')
                board.detach_portals(g)
                g["revision"] = 0
                if req.get("imported"):
                    # 导入模板不得自动获得本地授权或凭据。
                    for area in g.get("areas",[]):
                        area.update(folders=[], level=1)
                    for r in g["rooms"]:
                        r.update(profile="",backup="",mode="controlled",agent=False,level=0,workspace="",delegate=False,bridge=False,deny_files=True)
                board.validate(g)
                self.index[uid] = name
                board.update(self.desk(uid).folder,g)
                self.store("index",self.index)
                return {"id":uid}
            if op=="catalog":
                if req.get("force"):
                    avail = self.main.refresh_available()
                    for d in self.desks.values():
                        d.available = list(avail)
                    updated = catalog.sync()
                    self._refresh_memory_profiles()
                    return dict(updated, available=avail, auto_approve=self.auto_approve, system_defaults=self.system_defaults.copy())
                if req.get("version")==catalog.stamp():
                    return {"unchanged":True}
                updated = catalog.view()
                self._refresh_memory_profiles()
                return updated
            if op=="config_save":
                bound = set()
                for cid in self.index:
                    graph = board.load(self.desk(cid).folder)
                    bound.add(graph.get('auxiliary_profile'))
                    bound.update(r.get(k) for r in graph['rooms'] for k in ('profile', 'backup'))
                updated = catalog.modify(req,bound)
                self._refresh_memory_profiles()
                for existing in self.desks.values():
                    idle_context.rescan(existing)
                self.wake_idle.set()
                return updated
            if op=="queue":
                require(req.get("source")=="main","只能从主管发起消息，其他员工仅可查看对话")
                return self._continue_message(desk, req) or self.start(desk,req)
            if op == 'task_pause':
                job = self.jobs.get(req.get('id'))
                require(job and job.desk is desk and req.get('source', 'main') == 'main'
                        and type(req.get('value')) is bool, '请选择当前画布的运行任务')
                return job.set_user_pause(req['value'])
            if op=="interject":
                job = self.jobs.get(req.get('id'))
                require(job and job.desk is desk, '当前画布没有该运行任务')
                require(not desk.paused and job.state['status'] in ('执行中', '已暂停'), '任务当前不能插话')
                return communications.interject(job, req)
            if op in ('workspace_tree','workspace_preview','file_revisions','file_revision','file_rollback',
                      'task_file_preview','task_file_rollback'):
                return files_flow.request(desk.tasks, board.load(desk.folder), req)
            if op == 'archived_tasks':
                return desk.tasks.archived(req.get('query',''),req.get('offset',0))
            if op == 'restore_task':
                ident = req['id']
                with desk.tasks.open() as db:
                    require(db.execute('DELETE FROM task_archive WHERE id=?',(ident,)).rowcount, '归档记录已变更')
                    db.execute('UPDATE tasks SET updated=? WHERE id=?',(time.time(),ident))
                self._put_finished_state(desk, ident, tasks.public(desk.tasks.load(ident)))
                return {}
            if op == 'archive_tasks':
                before = min(float(req['before']),time.time())
                ids = desk.tasks.archive_finished(before)
                for ident in ids:
                    desk.states.pop(ident,None)
                return {}
            if op in ('cancel_active','discard_failed'):
                require(req.get('confirmed') is True,'请确认批量操作')
                changed = []
                for ident, rev in req['versions'].items():
                    # Hub 锁只保护队列；运行线程可以同时写快照。复核版本和发出取消须在同一把任务锁内。
                    job = self.jobs.get(ident)
                    if job and job.desk is not desk:
                        continue
                    with job.tree_lock if job else nullcontext():
                        state = self._job_state(desk, ident)
                        if not state or state['finished'] or state['rev']!=rev:
                            continue
                        if op=='discard_failed':
                            if state['status'] not in ('失败','已中断') or state.get('uncertain'):
                                continue
                        elif not tasks.can_cancel_active(state) or (job and (job.cancel.is_set() or job.finished or job.t['finished'] or job.t['rev']!=rev or job.t['status'] not in ('执行中','排队中'))):
                            continue
                        self.control(desk,dict(op='cancel',id=ident,rev=rev))
                        changed.append(ident)
                if op=='discard_failed':
                    with desk.tasks.open() as db:
                        db.executemany('INSERT OR IGNORE INTO task_archive SELECT id,? FROM tasks WHERE id=? AND finished=1',
                                       [(time.time(),i) for i in changed])
                    for ident in changed:
                        desk.states.pop(ident,None)
                return dict(count=len(changed))
            if op=='notice_seen':
                state = self._job_state(desk, req['id'])
                if state and (state.get('rev') == req.get('rev') and
                        (state.get('approval') or {}).get('id') == req.get('approval')):
                    self.deliveries.mark(delivery.identity(key, state), 'seen')
                return {}
            if op=="jobs":
                rows = [dict(self._job_state(desk, k)) for k in desk.states]
                if req.get('view')=='summary':
                    return dict(jobs=[tasks.brief(j) for j in rows], before=time.time(), paused=self.main.paused)
                if req.get('view')=='updates':
                    known = req.get('known',{})
                    ids = [j['id'] for j in rows]
                    rows = tasks.poll_updates(rows, known, req.get('known_messages'))
                    graph = board.load(desk.folder)
                    # 未读数复用同一张画布快照；只在前端轮到检查共享配置时比较版本。
                    extra = dict(unread=desk.tasks.unread(graph))
                    if self.on_pending:
                        extra['other_pending'] = [route for route in self.pending_routes if route['canvas'] != key]
                    if 'catalog_version' in req:
                        try:
                            extra['catalog_changed'] = catalog.stamp() != req['catalog_version']
                        except Exception:
                            # 配置读取错误交由独立同步处理，不能阻断审批与任务进度。
                            extra['catalog_changed'] = True
                    return dict(ids=ids,jobs=rows,**extra,system_defaults=self.system_defaults.copy(),history_epoch=getattr(desk,'history_epoch',0),paused=self.main.paused,before=time.time(),
                                auto_cleared=getattr(desk,'auto_cleared',False),
                                board=graph if graph['revision']!=req.get('revision') else None)
                if "revision" not in req:
                    return rows
                graph = board.load(desk.folder)
                return dict(jobs=rows, paused=self.main.paused,
                            board=graph if graph["revision"] != req["revision"] else None)
            if op=="pause":
                paused = bool(req['value'])
                self.store('paused', paused)
                for d in self.desks.values():
                    d.paused = paused
                # 在途请求可能很久才返回，切换时立即结算，不等下一次模型调用。
                for job in list(self.jobs.values()):
                    with job.batch_changed:
                        if job.finished or job.t['status'] != '执行中' or job.t.get('finished'):
                            continue
                        was_paused = job.pause_started is not None
                        if job._queue_paused() != was_paused:
                            job.save()
                            job.batch_changed.notify_all()
                if not paused:
                    self._dispatch_jobs()
                    scheduler.wake()
                    self._wake_canvas()
                return {}
            if op in ('cancel','approve','respond','retry','resume_budget'):
                return self.control(desk,req)
            if op in ('revoke_approvals', 'review_delivery'):
                ident = req['id']
                job = self.jobs.get(ident)
                require(not job or job.desk is desk, '任务不属于该画布')
                with job.tree_lock if job else nullcontext():
                    tree = job.t if job else desk.tasks.load(ident)
                    if op == 'review_delivery':
                        events = tasks.review_delivery(tree, req)
                    else:
                        require(not tree['finished'] and tree['rev'] == req.get('rev'), '任务已更新，请刷新')
                        require(tree.pop('host_grants', None), '没有可撤销的任务授权')
                        events = [(tasks.current(tree)['target'], 'main', 'grants_revoked', '用户已撤销本任务的后续授权', ident)]
                    if job:
                        job.save(timeline=events)
                    else:
                        desk.tasks.save(tree, timeline=events)
                        desk.states[ident] = tasks.public(tree)
                    return {}
            if op=='clear_tool_results':
                from . import work_state
                ident=req['id']
                require(ident not in self.jobs and req.get('confirmed') is True,'请先等待当前运行结束并确认清理')
                t=desk.tasks.load(ident)
                require(t['rev']==req.get('rev'),'任务已更新，请刷新')
                work_state.clear(desk.tasks,t)
                desk.tasks.save(t)
                if ident in desk.states:
                    desk.states[ident]=tasks.public(t)
                return {}
            if op=='task_detail':
                g = board.load(desk.folder)
                detail = desk.tasks.details(req['id'], graph=g)
                detail['delivery'] = self.deliveries.for_task(key, req['id'])
                live = dict(self._job_state(desk, req['id']) or {})
                state = detail['state']
                if live and not state['done']:
                    if live.get('status') == '已暂停':
                        state['status'] = '已暂停'
                    for key in ('active', 'active_rooms', 'room_states', 'active_edges'):
                        if key in live and live.get(key) is not None:
                            state[key] = live[key]
                    # 并行分支只在运行状态投影审批。不得为旧快照绑定新版本的操作。
                    if not live['done'] and live['rev'] == state['rev'] and live.get('approval'):
                        state.update(active=live['active'], approval=live['approval'])
                return detail
            if op=='timeline':
                return desk.tasks.timeline(task_id=req.get('task'),room_id=req.get('target'),limit=req.get('limit',200))
            if op=='artifact_diff':
                return artifacts.diff(desk.tasks,req['left'],req['right'],req['task'],right_task_id=req.get('right_task'))
            if op in ('branch_task', 'org_rerun'):
                src=desk.tasks.load(req['id'])
                g=board.load(desk.folder)
                if op == 'org_rerun' or req.get('org_rerun') is True:
                    new_tree = org_advisor.rerun(src, g, catalog.stamp(), req)
                else:
                    new_tree=tasks.branch(src,g,catalog.stamp(),node_id=req.get('node',''),message=req.get('message',''),
                                          target=req.get('target',''),backup=bool(req.get('backup')),label=req.get('label',''))
                dest=new_tree['nodes'][0]['target']
                tl=[(dest,'main','branched','自任务 '+src['id'][:8]+' 创建分支'+(('：'+new_tree['branch_label']) if new_tree['branch_label'] else ''),src['id'])]
                self.start(desk,{},new_tree,timeline=tl)
                return {'id':new_tree['id'],'branch_of':src['id']}
            if op=='start_meeting':
                g=board.load(desk.folder)
                spec=meetings.prepare(req,g,catalog,desk.tasks)
                rec=meetings.create_record(desk.tasks,topic=spec['topic'],task_id=spec['task_id'],
                                           artifact_id=spec['artifact_id'],host_id=spec['host_id'],
                                           participants=spec['participants'],rounds=spec['rounds'])
                mid=rec['id']
                ev=threading.Event()
                self.meeting_cancels[mid]=ev
                def runner():
                    try:
                        meetings.run(desk,desk.tasks,mid,spec,ev,self.stop)
                    finally:
                        with self.lock:
                            self.meeting_cancels.pop(mid,None)
                self.meeting_pool.submit(runner)
                return {'id':mid}
            if op=='meetings':
                return meetings.list_recent(desk.tasks,req.get('limit',50))
            if op=='meeting_detail':
                return meetings.get(desk.tasks,req['id'])
            if op=='cancel_meeting':
                mid=req['id']
                ev=self.meeting_cancels.get(mid)
                if ev:
                    ev.set()
                else:
                    rec=meetings.get(desk.tasks,mid)
                    if rec['status']=='执行中':
                        meetings.update_record(desk.tasks,mid,status='已取消')
                return {}
            if op=='metrics':
                return metrics.summarize(desk.tasks,board.load(desk.folder),catalog.view())
            if op in ('org_advisor', 'org_proposal'):
                report = org_advisor.report(desk, req.get('limit', 20))
                return report if op == 'org_advisor' else report['proposal']
            if op == 'org_versions':
                return org_advisor.versions(desk.tasks, req.get('limit', 20))
            if op == 'org_apply':
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values())
                        and not any(c == key for c, _ in self.memory_running), '任务或记忆整理仍在运行')
                return org_advisor.apply(desk, req, {s['target'] for s in self.timers if s['canvas'] == key})
            if op == 'org_compare':
                return metrics.compare_tasks(desk.tasks, req.get('before'), req.get('after'))
            if op=='org_diff':
                t=desk.tasks.load(req['id'])
                g=board.load(desk.folder)
                try:
                    task_config.refresh(t, g, catalog)
                except task_config.Changed as exc:
                    d = org_adjust.diff_scope(t, g, catalog.stamp())
                    d['changed'] = True
                    d['summary'].append(str(exc))
                else:
                    d = org_adjust.diff_scope(t, g, t['version'])
                d['reassign_candidates']=org_adjust.reassign_candidates(t,org_adjust.with_temporary(g,t))
                d['rev']=t['rev']
                d['uncertain']=bool(t.get('effect'))
                return d
            if op=='rebind_task':
                require(req.get('confirm') is True,'请先核对组织变更并勾选确认')
                t=desk.tasks.load(req['id'])
                require(req.get('rev')==t['rev'],'任务已更新，请刷新')
                g=board.load(desk.folder)
                reassign_to=str(req.get('reassign_to','') or '').strip()
                t,diff_info,tl=org_adjust.rebind(t,g,catalog.stamp(),reassign_to=reassign_to,reason=str(req.get('reason','') or ''))
                task_config.bind(t, org_adjust.with_temporary(g, t), catalog)
                if diff_info['changed'] or reassign_to:
                    for node in t['nodes']:
                        if node.pop('user_form', None) and node['state'] == '待确认':
                            node.pop('pending_wait', None)
                            node['state'] = '待处理'
                            node['steps'].append('组织或权限已变化，原信息表失效，请重新判断。')
                            if node['id'] == t['current']:
                                t.update(status='已中断', question='', error='信息表已失效，请根据新范围继续。')
                resume=req.get('resume') is True
                require(not resume or not tasks.current(t).get('user_form'), '请通过原任务信息表提交答复')
                if resume:
                    if t['status']=='待确认' and not reassign_to:
                        msg=str(req.get('message','') or '').strip()
                        require(0<len(msg)<=24000,'待确认任务续办请填写答复内容')
                        n=tasks.current(t)
                        from .work_progress import remember_decision
                        remember_decision(n, t['question'], msg)
                        n['reply']=msg
                        n['steps'].append('主管对「'+t['question']+'」的答复：'+msg)
                    self.start(desk,{},t,timeline=tl)
                else:
                    desk.tasks.save(t,clear=True,timeline=tl)
                    desk.states[t['id']]=tasks.public(t)
                return {'id':t['id'],'rev':t['rev'],'state':tasks.public(t),'diff':diff_info}
            if op=='adjust_org':
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()),
                        '任务仍在运行，请先等待完成或取消')
                g=board.load(desk.folder)
                next_g,rid=org_adjust.add_room_to_graph(g,req)
                updated=board.update(desk.folder,dict(next_g,_preserveAccess=True))
                task_info=None
                if req.get('task_id') and req.get('rebind',True):
                    t=desk.tasks.load(req['task_id'])
                    if 'rev' in req:
                        require(req['rev']==t['rev'],'任务已更新，请刷新')
                    reassign_to=rid if req.get('reassign_to_new') else str(req.get('reassign_to','') or '').strip()
                    t,_,tl=org_adjust.rebind(t,updated,catalog.stamp(),reassign_to=reassign_to,reason='动态增派员工：'+str(req.get('name','')))
                    if req.get('resume') is True:
                        self.start(desk,{},t,timeline=tl)
                    else:
                        desk.tasks.save(t,clear=True,timeline=tl)
                        desk.states[t['id']]=tasks.public(t)
                    task_info=tasks.public(t)
                return {'board':updated,'room_id':rid,'task':task_info}
            if op in ('unread', 'inbox', 'inbox_view', 'clear_inbox'):
                g = board.load(desk.folder)
                if op == 'unread':
                    return desk.tasks.unread(g)
                if op == 'clear_inbox':
                    return desk.tasks.inbox(g, clear=True, before=req.get('before'))
                if op == 'inbox_view':
                    return dict(before=time.time(), rows=desk.tasks.inbox(g))
                return desk.tasks.inbox(g, req.get('mark'))
            if op=="room_dialog":
                g = board.load(desk.folder)
                room_map = {r["id"]: r["name"] for r in g["rooms"]}
                view_id = str(req.get("room") or "")
                require(view_id in room_map, "员工不存在")
                raw_peers = req.get("peers")
                if isinstance(raw_peers, list) and raw_peers:
                    peers_set = {str(x) for x in raw_peers if str(x) in room_map and str(x) != view_id}
                else:
                    peers_set = {b if a == view_id else a for a, b in g["edges"] if view_id in (a, b)}
                if not peers_set:
                    return {"rows": []}
                rows = []
                seen_keys = set()
                with desk.lock:
                    for path in desk.folder.glob("*.json"):
                        stem = path.stem
                        if len(stem) != 24 or not all(c in "0123456789abcdef" for c in stem):
                            continue
                        try:
                            c = desk.load(stem)
                            hist = c.get("history")
                            if not isinstance(hist, list):
                                continue
                        except Exception:
                            continue
                        for t in hist:
                            src = t.get("source") or c.get("source") or ""
                            dst = t.get("target") or c.get("target") or ""
                            if {src, dst} == {view_id, next((q for q in (src, dst) if q != view_id), "")} and (
                                    (src == view_id and dst in peers_set) or (dst == view_id and src in peers_set)):
                                item = dict(t)
                                communications.restore_chat_text(desk.tasks, item)
                                item["source"] = src
                                item["target"] = dst
                                item["sender"] = t.get("sender") or room_map.get(src, src)
                                item["name"] = room_map.get(dst, c.get("room_name", dst))
                                rows.append(item)
                                tid = str(t.get("task_id") or "")
                                if tid:
                                    seen_keys.add((tid, src, dst, str(item.get("user") or "").strip()))
                # 补充尚未落盘的活跃/待处理/失败任务节点
                trees = []
                seen_tids = set()
                for j in self.jobs.values():
                    if j.desk is desk and not j.finished:
                        with j.tree_lock:
                            trees.append(json.loads(json.dumps(j.t, ensure_ascii=False)))
                        seen_tids.add(j.id)
                for tid, st in desk.states.items():
                    if tid in seen_tids:
                        continue
                    try:
                        if not st.get("finished"):
                            trees.append(desk.tasks.load(tid))
                    except Exception:
                        continue
                for tr in trees:
                    tid = tr.get("id", "")
                    base_ts = float(tr.get("created") or time.time()) * 1000
                    for idx, nd in enumerate(tr.get("nodes", [])):
                        src = nd.get("source", "")
                        dst = nd.get("target", "")
                        if not ((src == view_id and dst in peers_set) or (dst == view_id and src in peers_set)):
                            continue
                        if nd.get('coordinator'):
                            continue
                        msg = str(nd.get("message") or "").strip()
                        if not msg or (tid, src, dst, msg) in seen_keys:
                            continue
                        seen_keys.add((tid, src, dst, msg))
                        state = nd.get("state", "")
                        is_cur = tr.get("current") == nd.get("id")
                        done_out = nd.get("output", "") if state in ("已完成", "已接收") else ""
                        ans = tr.get("question", "") if (is_cur and tr.get("question")) else ""
                        appr = (tr.get("approval") or {}).get("title", "") if (is_cur and tr.get("approval")) else ""
                        err = tr.get("error", "") if (is_cur and state in ("失败", "已中断", "超时")) else nd.get("error", "")
                        rows.append(dict(
                            task_id=tid, source=src, target=dst, node_id=nd['id'], communication=nd.get('communication'),
                            sender=room_map.get(src, src), name=room_map.get(dst, dst),
                            user=msg, answer=ans, approval=appr, error=err,
                            result=done_out, status=state,
                            confirmation=bool(ans),
                            inFlight=state in ("待处理", "排队中", "执行中"),
                            timestamp=base_ts + idx,
                        ))
                rows.sort(key=lambda r: float(r.get("timestamp") or 0))
                return {"rows": communications.decorate(desk.tasks, rows[-200:])}
            if op=="activity":
                require(any(r["id"]==req["target"] for r in board.load(desk.folder)["rooms"]), "员工不存在")
                logs=[]
                with desk.lock:
                    for path in desk.folder.glob("*.json"):
                        stem = path.stem
                        if len(stem) != 24 or not all(ch in "0123456789abcdef" for ch in stem):
                            continue
                        try:
                            c = desk.load(stem)
                            hist = c.get("history")
                            if not isinstance(hist, list):
                                continue
                        except Exception:
                            continue
                        for t in hist:
                            if req["target"] in (t.get("source", c.get("source")), t.get("target", c.get("target"))):
                                logs.append(dict(t,name=c.get("room_name","")))
                return sorted(logs,key=lambda t:t.get("timestamp",0))[-150:]
            if op in ("clear_canvas_history","clear_canvas_context"):
                return self._clear_canvas_history(desk, key, req)
            if op == "clear_history":
                require(req.get("source") == "main", "只允许清空主管的会话")
                route = board.route(board.load(desk.folder), req, catalog)
                ident = route["id"]
                with desk.lock:
                    require(ident not in desk.busy, "会话正在运行，请稍后再清空")
                    require(not self._context_in_use(desk, route['target']), '该员工还有未结束的任务，请先完成或取消')
                    path = desk.folder / (ident + ".json")
                    if not path.exists():
                        return dict(count=0)
                    chat = desk.load(ident)
                    count = len(chat["history"])
                    stamp = hashlib.sha256(path.read_bytes()).hexdigest()
                    if "stamp" not in req:
                        return dict(count=count, stamp=stamp, context=route["context"])
                    require(req["stamp"] == stamp, "会话内容已更新，请重新确认")
                    path.unlink()
                    from . import chat_images
                    desk.context_samples.pop(ident, None)
                    chat_images.clear(desk.folder, ident)
                    memories.history_cleared(desk, route['target'])
                    return dict(count=count)
            if op=="context":
                graph = board.load(desk.folder)
                route = board.route(graph,req,catalog)
                summary = str(req.get("summary") or "")[:8000]
                with desk.lock:
                    require(route["id"] not in desk.busy,"正在运行")
                    path = desk.folder / (route["id"] + ".json")
                    if req.get('read') is True or req.get('compact') is True:
                        c = desk.load(route['id']) if path.exists() else {}
                        changed = False
                        if c and req.get('compact') is True:
                            room = board.effective_rooms(graph, desk)[route['target']]
                            changed = idle_context.compress(c, room, graph, force=True, catalog=desk.catalog)
                            if changed:
                                desk.save(c)
                        return dict(changed=changed, summary=c.get('summary', ''))
                    if path.exists():
                        c = desk.load(route["id"])
                        c.pop("sid",None)
                        c.pop("store",None)
                        c.pop("last_context_tokens", None)
                        c["cut"] = len(c["history"])
                        c["summary"] = summary
                        desk.save(c)
                    elif summary.strip():
                        c = dict(id=route["id"], history=[], cut=0, summary=summary)
                        c.update(route)
                        desk.save(c)
                return {}
            if op=="timers":
                return [dict(s) for s in self.timers if s["canvas"]==key]
            if op=="schedule":
                target = req['target']
                graph = board.load(desk.folder)
                scope = self.schedule_scope(desk, graph, target)
                minutes, message, once = self.timer_args(req)
                for timer in self.timers:
                    if (timer['canvas'] == key and timer['target'] == target and timer['minutes'] == minutes
                            and timer['message'].strip() == message and bool(timer.get('once')) == once
                            and timer.get('scope') == scope and not timer.get('error')):
                        return dict(id=timer['id'], duplicate=True)
                item = dict(canvas=key, target=target, id=secrets.token_hex(8), minutes=minutes,
                            message=message, once=once, next=time.time()+minutes*60, scope=scope)
                self._save_timers([*self.timers, item])
                return dict(id=item['id'], duplicate=False)
            if op=="unschedule":
                self._save_timers([s for s in self.timers if s['id'] != req['id'] or s['canvas'] != key])
                return {}
            if op == 'history_epoch':
                return getattr(desk, 'history_epoch', 0)
            if op in ('board','list'):
                data=desk.request(req)
                data['history_epoch']=getattr(desk,'history_epoch',0)
                if op=='list':
                    return data
                result = dict(data, catalog=catalog.view(), paused=desk.paused, system_defaults=self.system_defaults.copy())
                client = req.get('resume_draft')
                if isinstance(client, str) and client:
                    parked = self.chat_drafts.pop((client, key), None)
                    if parked:
                        result['draft'] = json.loads(parked)
                return result
            if op == 'office_edit':
                g = board.load(desk.folder)
                valid_ids = {r['id'] for r in g['rooms'] if not r.get('portal')}
                if req.get("draft") or req.get("draft_id"):
                    view = rehearsal.draft_view(self, key, req)
                    if req.get('action') == 'set_outfits':
                        expected = office_outfits.preview(desk, g, view, req)
                        selected = req.get('outfits')
                        require(isinstance(selected, dict) and selected and selected.keys() <= expected.keys()
                                and all(expected[k] == v for k, v in selected.items()), '试穿方案已变化，请重新预览')
                    rehearsal.apply_edit(desk.folder, req, valid_ids, view)
                    return rehearsal.stage(self, key, req, view)
                rehearsal.apply_edit(desk.folder, req, valid_ids)
                return rehearsal.building_payload(self, key)
            if op=="copy_room":
                graph = board.load(desk.folder)
                require(req["revision"]==graph["revision"],"请刷新画布")
                source = next(r for r in graph["rooms"] if r["id"]==req["target"] and r["id"]!="main")
                require(not desk.busy and not any(j.desk is desk and not j.finished for j in self.jobs.values()),"任务仍在运行")
                require(not source.get("portal"), "不能复制外交官")
                uid=secrets.token_hex(10)
                new=dict(source,id=uid,name=req["name"].strip(),x=source["x"]+44,y=source["y"]+110,deny_files=True,mode="controlled")
                # 复制员工不复制管理权；直属关系必须通过新的直接授权重新建立。
                new.pop("parent_id", None)
                new.pop("parent_room", None)
                graph["rooms"].append(new)
                incoming = [a if b==source["id"] else b for a,b in graph["edges"] if source["id"] in (a,b)]
                copies={}
                if req.get("history"):
                    for a in incoming:
                        graph["edges"].append([a,uid])
                        def channel(target):
                            return board.route(graph,dict(source=a,target=target,revision=graph["revision"],
                                                          task=req.get("task","")),catalog)["id"]
                        if not source["profile"]:
                            continue
                        old=channel(source["id"])
                        if not (desk.folder/(old+".json")).exists():
                            continue
                        new_id=channel(uid)
                        if new_id in copies:
                            continue
                        c=desk.load(old)
                        from . import chat_images
                        chat_images.duplicate(desk.folder, old, new_id, c)
                        c.update(id=new_id,room_name=new["name"],target=uid)
                        for t in c["history"]:
                            t["target"]=uid
                        for k in ("sid","store","last_context_tokens"):
                            c.pop(k,None)
                        copies[new_id]=c
                relations.copy_links(graph,source['id'],uid)
                graph=board.update(desk.folder,graph)
                for c in copies.values():
                    desk.save(c)
                return graph
            if op=="save_board":
                active = any(j.desk is desk and not j.finished for j in self.jobs.values())
                with desk.lock:
                    previous = board.load(desk.folder)
                    # 只有画布属性可变更辅助配置；布局撤销、旧客户端保存都沿用当前值。
                    req = dict(req, board=dict(req['board'], auxiliary_profile=previous.get('auxiliary_profile', '')))
                    if active:
                        board.validate(req['board'])
                        require(task_config.layout_only(previous, req['board']), '任务期间不能更改组织、执行策略或授权')
                        graph = board.update(desk.folder, req['board'])
                    else:
                        graph = desk.request(req)
                    if key not in self.idle_ready or self._idle_settings(previous) != self._idle_settings(graph):
                        self._refresh_idle(key, desk, graph)
                return graph
            if op=="knowledge":
                return memories.manage(desk, board.load(desk.folder), req)
            if op=="notes":
                graph = board.load(desk.folder)
                room = next((r for r in graph["rooms"] if r["id"]==req["target"]), None)
                require(room is not None, "员工不存在")
                target = room["id"]
                with desk.lock:
                    if req.get("cancel_job") is True:
                        memories.cancel_job(desk.tasks, target)
                    elif req.get("clear") is True:
                        scope = str(req.get("scope") or "all").strip().lower()
                        require(scope in ('work', 'persona', 'all'), '请选择记忆类型')
                        if 'expected' in req:
                            expected = req['expected']
                            current = memories.effective(desk, room)
                            require(isinstance(expected, dict) and all(expected.get(k) == current[k]
                                    for k in current if scope in (k, 'all')), '记忆已更新，请重新确认清空')
                        desk.notes(target, clear=True, scope=scope)
                        memories.memory_cleared(desk, target)
                    elif req.get("set") is True:
                        kwargs = {}
                        if 'expected' in req:
                            expected = req['expected']
                            require(isinstance(expected, dict), '记忆版本无效')
                            current = memories.effective(desk, room)
                            for field, label in [('work', '工作'), ('persona', '个性')]:
                                if field in req:
                                    require(current[field] in (expected.get(field), req[field]),
                                            f'{label}记忆已更新，请重新打开员工属性后再编辑')
                        if "work" in req:
                            w = req.get("work", "")
                            require(isinstance(w, str) and len(w) <= 8000, "工作记忆长度不能超过 8000 字")
                            kwargs.update(work=w, migrated=True)
                        if "persona" in req:
                            pm = req.get("persona", "")
                            require(isinstance(pm, str) and len(pm) <= 8000, "个性记忆长度不能超过 8000 字")
                            kwargs["persona"] = pm
                        desk.save_memories(target, **kwargs)
                    eff = memories.sync_room(desk, room)
                    return {"text": desk.notes(target), "work": eff["work"], "persona": eff["persona"],
                            **memories.status_view(desk, graph, room)}
        require(op in ("history","get","list","delete","chat_image"),"未知操作")
        data = desk.request(req)
        if op in ('history', 'get'):
            for row in data if op == 'history' else data.get('history', []):
                communications.restore_chat_text(desk.tasks, row)
        return communications.decorate(desk.tasks, data) if op == 'history' else data

    def _save_timers(self, timers):
        self.store('timers', timers)
        self.timers = timers

    def _save_pending_dispatches(self, entries):
        self.store('timer_dispatches', entries)
        self.pending_dispatches = entries

    def _remove_pending_dispatch(self, trigger_id):
        if any(item.get('trigger_id') == trigger_id for item in self.pending_dispatches):
            self._save_pending_dispatches([item for item in self.pending_dispatches if item.get('trigger_id') != trigger_id])

    def _dispatch_pending_timer(self, entry):
        trigger_id = entry['trigger_id']
        desk = self.desk(entry['canvas'])
        existing = desk.tasks.dispatched_task(trigger_id)
        if existing:
            self._remove_pending_dispatch(trigger_id)
            return existing
        if self.main.paused or desk.paused:
            return None
        graph = board.load(desk.folder)
        scope = self.schedule_scope(desk, graph, entry['target'])
        if entry.get('scope') and entry.get('scope') != scope:
            require(entry.get('scope') == self.schedule_scope(desk, graph, entry['target'], legacy=True),
                    '接收配置已变更，请重新创建计划')
        if any(r.get('paused') and r['id'] == entry['target'] for r in graph['rooms']):
            return None
        try:
            res = self.start(desk, dict(
                source='main', target=entry['target'], message=entry['message'],
                scheduled=True, revision=graph['revision'],
                trigger_id=trigger_id, timer_id=entry.get('timer_id', ''),
            ))
        except tasks.DuplicateTrigger as dup:
            self._remove_pending_dispatch(trigger_id)
            return dup.task_id
        self._remove_pending_dispatch(trigger_id)
        return res.get('id')

    def _reconcile_timer_dispatches(self):
        for entry in list(self.pending_dispatches):
            try:
                if entry.get('once') and entry.get('timer_id'):
                    remaining = [item for item in self.timers if item.get('id') != entry['timer_id']]
                    if len(remaining) != len(self.timers):
                        self._save_timers(remaining)
                self._dispatch_pending_timer(entry)
            except Exception as exc:
                entry['error'] = str(exc)[:300]
                if '已变更' in entry['error'] or '不存在' in entry['error']:
                    self._remove_pending_dispatch(entry['trigger_id'])
                    if entry.get('timer_id'):
                        timer = next((t for t in self.timers if t.get('id') == entry['timer_id']), None)
                        if timer:
                            timer['error'] = entry['error']
                            self.store('timers', self.timers)
                else:
                    logging.getLogger(__name__).warning('定时派发对账待重试：%s', type(exc).__name__)

    @staticmethod
    def timer_args(req):
        raw, message, once = req.get('minutes'), req.get('message'), req.get('once', False)
        require(type(once) is bool and str(raw).isdecimal() and len(str(raw)) <= 6
                and (1 if once else 5) <= int(raw) <= 525600,
                '定时任务须为整数分钟，单次至少 1 分钟，周期至少 5 分钟，最长 525600 分钟')
        require(isinstance(message, str) and 0 < len(message.strip()) <= 12000, '定时任务内容须为 1 至 12000 字')
        return int(raw), message.strip(), once

    @staticmethod
    def schedule_scope(desk, g, target, *, legacy=False):
        room=next((r for r in g["rooms"] if r["id"]==target),None)
        require(room and not room.get('portal') and room.get('mode') != 'native', '定时任务只支持本画布非原生员工')
        route=board.route(g,dict(source="main",target=target,revision=g["revision"]),desk.catalog)
        require(route["provider"]!="agy","此客户端不支持定时任务")
        route.pop("context_profile", None)  # 元数据不改变旧计划的授权指纹
        settings={k:v for k,v in room.items() if k not in ("x","y","color","group","paused")}
        if not legacy:
            for field in board.AUTO_DEFAULTS:
                settings.pop(field, None)
        payload=[settings,route,desk.catalog.stamp() if room["profile"].startswith("oit:") else None]
        return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()

    def _guard(self, cid, stage, callback, *args):
        # 按画布和阶段隔离短暂的文件、数据库及配置错误。连续异常只在首次与定期记录。
        key = (cid, stage)
        try:
            result = callback(*args)
        except Exception as exc:
            count = self.idle_faults.get(key, 0) + 1
            self.idle_faults[key] = count
            if count == 1 or count % 60 == 0:
                logging.getLogger(__name__).warning('画布 %s 的%s异常，将重试：%s', cid, stage, type(exc).__name__)
            return None
        self.idle_faults.pop(key, None)
        return result

    def tick(self, background=False):
        with self.lock:
            if self.on_pending:
                # 即使全局暂停，仍须在重启后恢复所有画布的待办标记。
                for cid in list(self.index):
                    if cid not in self.desks:
                        self._guard(cid, '恢复待办', self.desk, cid)
                self._guard('hub', '待办标记', self._refresh_pending)
            if self.main.paused:
                return
            self._guard('timer', 'reconcile', self._reconcile_timer_dispatches)
            for i, timer in enumerate(list(self.timers)):
                self._guard('timer', i, self._tick_timer, timer)
            for cid in list(self.index):
                desk = self._guard(cid, '打开画布', self.desk, cid)
                if desk is None or desk.paused:
                    continue
                online = self._guard(cid, '网络恢复', self._network_ready, desk)
                if background and not online and not desk.context_dirty and self.idle_until.get(cid, 0) > time.time():
                    continue
                graph = self._guard(cid, '读取配置', board.load, desk.folder)
                if graph is None:
                    continue
                self._guard(cid, '冷却续办', self._tick_cooldowns, desk, graph, online)
                if cid not in self.idle_ready:
                    self._guard(cid, '初始化', self._refresh_idle, cid, desk, graph)
                    if cid not in self.idle_ready:
                        continue  # 未协调旧排程前禁止自动清空
                rooms = self._guard(cid, '读取策略', board.effective_rooms, graph, desk)
                if rooms is None:
                    continue
                if desk.context_dirty or getattr(desk, 'context_held', None):
                    self._guard(cid, '压缩', idle_context.drain, desk, graph, rooms,
                                lambda rid: self._context_in_use(desk, rid))
                self._guard(cid, '整理记忆', self._tick_memories, cid, desk, rooms)
                self._guard(cid, '清空', self._tick_clear, cid, desk)
                if background:
                    failed = any(key == cid and stage != '下次检查' for key, stage in self.idle_faults)
                    self.idle_until[cid] = 0 if failed else self._guard(cid, '下次检查', self._next_idle, desk) or 0

    def _next_idle(self, desk):
        # 空画布仅每分钟兜底一次。定时任务仍独立检查，会话写入与完工事件不等兜底。
        now = time.time()
        due = [now + 60]
        due.extend(st['resume_at'] for st in desk.states.values() if not st.get('finished') and st.get('resume_at'))
        with desk.tasks.open() as db:
            memory = db.execute("SELECT min(run_at) FROM memory_jobs WHERE status='等待中'").fetchone()[0]
            clears = db.execute("SELECT room,run_at FROM clear_jobs WHERE pending=''").fetchall()
        if memory is not None:
            due.append(memory)
        # 长期受阻不能让已到期的旧清理不断唤醒画布。完工、取消、状态变化时主动唤醒。
        cid = getattr(desk, 'canvas_id', '')
        due.extend(at for rid, at in clears if at > now or (
            (cid, rid) not in self.clear_blocked and not self._context_in_use(desk, rid)
            and (cid, rid) not in self.memory_running))
        return max(now + 1, min(due))

    def _tick_timer(self, s):
        if s.get('error') or s['next'] > time.time() or self.main.paused:
            return
        if s.get('once') and any(item.get('timer_id') == s.get('id') for item in self.pending_dispatches):
            return
        desk = self.desk(s['canvas'])
        graph = board.load(desk.folder)  # 配置文件暂时不可读时保留未执行的定时任务。
        entry = None
        committed = False
        try:
            scope = self.schedule_scope(desk, graph, s['target'])
            if s.get('scope') != scope:
                require(s.get('scope') == self.schedule_scope(desk, graph, s['target'], legacy=True),
                        '接收配置已变更，请重新创建计划')
                s['scope'] = scope
            if any(r.get("paused") and r["id"]==s["target"] for r in graph["rooms"]):
                return
            trigger_id = f"{s.get('id', 'timer')}:{s['next']:.6f}:{secrets.token_hex(6)}"
            entry = dict(
                trigger_id=trigger_id,
                timer_id=s.get('id', ''),
                canvas=s['canvas'],
                target=s['target'],
                message=s['message'],
                once=bool(s.get('once')),
                scope=scope,
                created=time.time(),
            )
            # 先持久化待派发记录，再更新或删除计划，最后按 trigger_id 幂等建任务。
            self._save_pending_dispatches([*self.pending_dispatches, entry])
            if s.get('once'):
                self._save_timers([item for item in self.timers if item is not s])
            else:
                s["next"]=time.time()+60*s["minutes"]
                self.store("timers",self.timers)
            committed = True
            self._dispatch_pending_timer(entry)
        except Exception as exc:
            if not committed:
                if entry is not None:
                    self._remove_pending_dispatch(entry['trigger_id'])
                s["error"]=str(exc)
                if s not in self.timers:
                    self.timers.append(s)
                self.store("timers",self.timers)
            else:
                # 计划已删除/推进，保留 pending_dispatches 供重启对账幂等补派。
                logging.getLogger(__name__).warning('定时任务已进入待派发队列，等待对账重试：%s', type(exc).__name__)

    @staticmethod
    def _network_ready(desk):
        from . import recovery
        return any(s.get('offline_wait') for s in desk.states.values()) and recovery.connected() is True

    def _tick_cooldowns(self, desk, g, online=False):
        for tree in desk.tasks.due_cooldowns(float('inf') if online else None):
            cur = tasks.current(tree)
            earlier = tree['resume_at'] > time.time()
            if earlier and not (online and cur.get('offline_wait')):
                continue
            if tree['id'] in self.jobs or len(self.jobs) >= 60 or desk.paused:
                continue
            try:
                paused = {r['id'] for r in g['rooms'] if r.get('paused')}
                if any(n['target'] in paused and not n.get('finished_at') for n in tree['nodes']):
                    continue
                if tree.get('file_wait'):
                    # 未变化只更新内存检查时刻，避免反复重写整棵任务快照和使撤销按钮的版本过期。
                    state = desk.states.get(tree['id'])
                    if state and state['rev'] == tree['rev'] and state.get('resume_at', 0) > time.time():
                        continue
                    from . import stage_wait
                    task_config.refresh(tree, g, desk.catalog)
                    room = areas.effective(g, board.effective_rooms(g, desk)[cur['target']])
                    text = stage_wait.poll(tree, cur, room)
                    if not text:
                        desk.states[tree['id']] = tasks.public(tree)
                        continue
                    kind = 'stage_resumed'
                elif earlier:
                    kind, text = 'network_resumed', '网络已连接，从中断处继续'
                elif tree.get('restart_pending'):
                    kind, text = 'restart_resumed', '从上次安全检查点继续'
                else:
                    tree['seconds'] = g.get('seconds', 600)
                    kind, text = 'cooldown_resumed', '冷却期结束，自动开始下一轮重试'
                tree.pop('resume_at', None)
                cur.pop('offline_wait', None)
                self.start(desk, {}, tree, timeline=[(cur['target'], 'system', kind, text, tree['id'])])
            except Exception as exc:
                tree.pop('resume_at', None)
                if tree.pop('file_wait', None):
                    cur['state'] = '已中断'
                    tree.update(status='已中断', error='已停止等待：'+str(exc)[:300])
                elif isinstance(exc, task_config.Changed):
                    cur['state'] = '已中断'
                    tree.update(status='已中断', error=str(exc))
                else:
                    tree.update(status='失败', error='冷却恢复失败：'+str(exc)[:300])
                desk.tasks.save(tree, end=True)
                desk.states[tree['id']] = tasks.public(tree)

    def _context_in_use(self, desk, rid):
        # 一轮执行退出不代表工作结束。暂停、失败和等待时也要保护父节点与并行分支。
        for ident, state in desk.states.items():
            job = self.jobs.get(ident)
            if job and job.desk is desk and any(n['target'] == rid for n in job.t['nodes']):
                return True
            if not state.get('finished') and (rid in state.get('context_rooms', ()) or
                    rid in (state.get('target'), state.get('active'), *state.get('active_rooms', ()))):
                return True
        return False

    def _room_busy(self, desk, room_id):
        for j in self.jobs.values():
            if j.desk is desk and not j.finished:
                if any(n.get("target") == room_id and not n.get("finished_at") for n in j.t.get("nodes", [])):
                    return True
        return False

    def _run_memory_job(self, cid, desk, room_id):
        try:
            graph = board.load(desk.folder)
            memories.run_update(desk, desk.tasks, graph, desk.catalog, room_id, manual=False, claimed=True)
        except Exception as exc:
            # 领取后、调用前失败也要释放排程；线程池不会主动上报 Future 异常。
            logging.getLogger(__name__).warning('记忆后台处理异常：%s', type(exc).__name__)
            with desk.lock:
                job = memories.get_job(desk.tasks, room_id)
                if job and job['status'] == '更新中':
                    memories._set_job_status(desk.tasks, room_id, '失败', '暂时无法读取画布或记忆', job=job)
        finally:
            with self.lock:
                self.memory_running.discard((cid, room_id))
                self._wake_canvas(cid, room_id)

    @staticmethod
    def _idle_settings(graph):
        # 拖动画布、修改配色不应重排记忆或重新扫描会话。
        keys = (*board.AUTO_DEFAULTS, 'profile', 'backup', 'paused', 'portal', 'context', 'memory', 'name')
        return (graph.get('profile_limits'), graph['profiles'],
                {rid: tuple(room.get(k) for k in keys) for rid, room in board.effective_rooms(graph).items()})

    def _refresh_idle(self, cid, desk, graph):
        self.idle_ready.discard(cid)
        for k in [key for key in self.clear_blocked if key[0] == cid]:
            self.clear_blocked.pop(k, None)
        self.idle_until.pop(cid, None)
        memories.reconcile(desk, graph)
        idle_context.rescan(desk)
        self.idle_ready.add(cid)
        self.wake_idle.set()

    def _refresh_memory_profiles(self):
        # OIT 共享配置可原地更换模型而不改变画布版本；仅在配置同步时重审已有排程。
        for cid, desk in self.desks.items():
            if cid not in self.idle_ready:
                continue
            self._guard(cid, '记忆配置', lambda: memories.reconcile(desk, board.load(desk.folder)))
            if (cid, '记忆配置') in self.idle_faults:
                self.idle_ready.discard(cid)
            self._wake_canvas(cid)

    def _tick_memories(self, cid, desk, rooms):
        for job in memories.due_jobs(desk.tasks):
            rid = job["room"]
            key = (cid, rid)
            if key in self.memory_running or self._room_busy(desk, rid) or rooms.get(rid, {}).get("paused"):
                continue
            if not memories.claim_job(desk.tasks, rid, expected=job["updated"]):
                continue
            self.memory_running.add(key)
            self.meeting_pool.submit(self._run_memory_job, cid, desk, rid)

    def _tick_clear(self, cid, desk):
        with desk.lock, desk.tasks.open() as db:
            due = db.execute("SELECT room,task FROM clear_jobs WHERE pending='' AND run_at<=?", (time.time(),)).fetchall()
            if not due:
                return
            epoch = getattr(desk, 'history_epoch', 0)
            candidates = []
            for rid, task in due:
                blocked = self.clear_blocked.get((cid, rid))
                if blocked and blocked[1] == epoch:
                    # 已知受阻且会话状态未变化时不再重复扫描目录；状态变更时由 _wake_canvas 唤醒。
                    if blocked[0] in ('paused', 'pending'):
                        continue
                    if blocked[0] == 'memory' and (cid, rid) in self.memory_running:
                        continue
                    if blocked[0] == 'busy' and self._context_in_use(desk, rid):
                        continue
                candidates.append((rid, task))
            if not candidates:
                return
            rooms = board.effective_rooms(board.load(desk.folder), desk)
            for rid, task in candidates:
                room = rooms.get(rid, {})
                if not room.get('auto_clear') or room.get('portal') or rid == 'main':
                    self.clear_blocked.pop((cid, rid), None)
                    db.execute('DELETE FROM clear_jobs WHERE room=?', (rid,))
                    continue
                if room.get('paused'):
                    self.clear_blocked[(cid, rid)] = ('paused', epoch)
                    continue
                if (cid, rid) in self.memory_running:
                    self.clear_blocked[(cid, rid)] = ('memory', epoch)
                    continue
                if self._context_in_use(desk, rid):
                    self.clear_blocked[(cid, rid)] = ('busy', epoch)
                    continue
                try:
                    info = self._clear_sessions(desk, cid, {'op': 'auto_clear'}, room_id=rid)
                except OSError:
                    continue  # 删除失败时保留排程，稍后重试。
                if info is None:
                    self.clear_blocked[(cid, rid)] = ('pending', epoch)
                    continue
                self.clear_blocked.pop((cid, rid), None)
                db.execute('DELETE FROM clear_jobs WHERE room=?', (rid,))
                memories._add_timeline(db, task, rid, 'system', 'auto_clear',
                                       f"已自动清空 {info['sessions']} 个会话的上下文与聊天记录", rid, time.time())

    def loop(self):
        while not self.stop.is_set():
            self.wake_idle.clear()
            self._guard('hub', '后台调度', self.tick, True)
            self.wake_idle.wait(2)

    def close(self, timeout=8):
        """先停发新请求，给已在途的回执短暂落盘机会，再通知可取消的执行器退出。"""
        deadline = time.monotonic() + timeout
        self.stop.set()
        self.wake_idle.set()
        with self.lock:
            self.chat_drafts.clear()
            for ev in list(self.meeting_cancels.values()):
                ev.set()
            running = list(self.jobs.values())
            for job in running:
                # 已接受的取消不能被随后退出改写为可恢复的中断。
                if not job.cancel.is_set():
                    job.closing.set()
            # 新任务已在 start 落盘，保留未出队状态；已有进展的续办任务需核对。
            for lane, job in self.waiting_jobs:
                if not tasks.restartable(job.t):
                    self.pool.submit(self._run_job, lane, job)
            self.waiting_jobs.clear()
        drained = threading.Event()
        def drain():
            self.pool.shutdown(wait=True)
            self.meeting_pool.shutdown(wait=True)
            drained.set()
        threading.Thread(target=drain, daemon=True, name='OrchestraDrain').start()
        if not drained.wait(min(1., max(0., timeout / 3))):
            for job in running:
                job.cancel.set()
        return drained.wait(max(0., deadline - time.monotonic()))
