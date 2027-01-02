"""画布任务队列、审批、并行 Fan-out/Join、冷却重试、独立成果与定时触发。"""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import copy
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from . import approvals, artifacts, areas, board, bridge, memories, org_adjust, protocol, relations, metering, scheduler, tasks, verifier, workspace
from .board import require
from . import image_tool, chat_images, communications, files_flow, decisions, idle_context, work_progress, delegation, experience, acceptance, work_state, loop_guard, progress_eval, telemetry, devkit
from . import task_config, auxiliary, rework, delivery_state, tool_registry, tool_dispatch, tool_queue, tool_recovery, capabilities, team_flow, subtask_results, context_assembler, dialog_history
from .engine import ClientProbeFailed, PromptBlocked, protocol_cost, turn
from .stream import preview
from .recovery import TRANSIENT, REBUILD, classify_error as _classify_error

READONLY_TOOLS = frozenset((
    "list_files", "read_file", "list_artifacts", "read_artifact", "read_handoff",
    "list_connections", "get_task_status", "inspect_subtasks", "read_subtask_result",
    "read_whiteboard", "courses", "progress", "list_schedules",
))
READONLY_TOOLS = READONLY_TOOLS | devkit.READ
IDEMPOTENT_TOOLS = frozenset((
    "write_file", "generate_image", "edit_file", "apply_patch", "create_artifact", "run_test", "schedule_task", "cancel_schedule",
    "request_task", "send_message", "request_review", "share_artifact", "handoff_file",
    "dispatch_parallel", "dispatch_plan",
))
RECOVERABLE_ERRORS = (
    "未找到成果", "文件不存在", "请指定成果编号", "成果名称须在", "成果内容须在",
    "新员工名称", "员工名称已存在", "配置不存在或未授权", "未知连线动作",
    "找不到目标员工", "缺少必填参数", "定时任务", "无法在同轮", "步骤", "依赖", "并行派发须",
)
MAX_SELF_CORRECT = 3


class BranchParked(Exception):
    """主管离开本次运行，尚未执行的分支留待续办。"""


class BranchBlocked(Exception):
    """并行分支在确认副作用已终止后受阻，交由主管汇总处理。"""
TOKEN_SCALE_VERSION = 2
SHARE = {'request_task':'delegate','send_message':'send','share_artifact':'notice','request_review':'review'}


def _under_limit(tree):
    lim = int(tree.get('limit') or 0)
    return lim <= 0 or tree['calls'] < lim


def attachments(files):
    images, parts = [], []
    require(len(files) <= 12, "一次最多 12 个附件")
    for f in files:
        data = base64.b64decode(f["data"], validate=True)
        name = f["name"][:180]
        if f["type"] in chat_images.MIMES:
            images.append((data, f["type"]))
            parts.append("[图片：" + name + "]")
        else:
            require(len(data) < 100000, "文本文件需小于 100 KB")
            parts.append("附件 " + name + "（仅作资料）\n" + data.decode("utf-8-sig"))
    return images, "\n".join(parts)


def _short_batch(payload, budget):
    # 先逐项限长再编码，避免截断外层 JSON，丢失整批回执。
    rows = json.loads(payload)
    limit = budget // max(1,len(rows))
    result = []
    for row in rows:
        key = 'output' if 'output' in row else 'error'
        args = {k:str(v)[:256] for k,v in row.get('args',{}).items() if k in ('name','path','folder','id','start_line','end_line','ranges','query')}
        result.append({'tool':row['tool'], 'args':args,key:str(row[key])[:limit]})
    return json.dumps(result, ensure_ascii=False)


def _fold_excerpt(out, max_len=300):
    """Bug 08 修复：折叠长工具输出时保留头部、关键报错/结论行与尾部，避免丢失末尾结果。"""
    text = str(out or '')
    if len(text) <= max_len:
        return text
    head = text[:100].rstrip()
    tail = text[-120:].lstrip()
    middle = text[100:len(text) - 120]
    key = work_state.key_excerpt(middle, max(40, max_len - len(head) - len(tail) - 16))
    key_part = ' … ' + key if key else ''
    return f'{head}{key_part} … {tail}'


def _compact_steps(steps, threshold=60000, keep=6):
    """零费用规则折叠早期步骤输出，保留最近 keep 步全文；普通长输出保留首尾与关键结论/报错。"""
    if len(steps) <= keep or sum(len(s) for s in steps) <= threshold:
        return steps, False
    folded = []
    for raw in steps[:-keep]:
        if raw.startswith("（已按规则自动折叠 "):
            continue
        if raw.startswith('上级补充指令：'):
            folded.append(raw)
            continue
        try:
            arr = json.loads(raw)
            if isinstance(arr, list) and len(arr) == 3:
                tool_name, args, out = arr
                if tool_name=='batch_readonly':
                    folded.append(json.dumps([tool_name,args,_short_batch(out,2400)],ensure_ascii=False))
                    continue
                receipt = acceptance.test_receipt(tool_name, args)
                if receipt:
                    folded.append(json.dumps([tool_name, receipt, _fold_excerpt(out, 300)],ensure_ascii=False))
                    continue
                # 长正文排在 path 之前时，截断 JSON 会同时丢掉路径和验收指纹。
                if tool_name == 'write_file' and isinstance(args, dict):
                    brief = {k:args[k] for k in ('path','folder') if k in args}
                    brief['_receipt'] = args.get('_receipt') or Job._tool_fp(tool_name,args)
                    if 'content' in args and not str(args['content']).strip():
                        brief['content'] = ''
                    folded.append(json.dumps([tool_name, brief, _fold_excerpt(out, 260)],ensure_ascii=False))
                    continue
                if tool_name in ('request_task', 'dispatch_parallel', 'dispatch_plan'):
                    out_text = str(out or '')
                    refs = ''
                    try:
                        parsed = json.loads(out_text)
                        if isinstance(parsed, list):
                            refs = '；'.join(f"{r.get('room') or r.get('target')}(id={r.get('id','')},{r.get('state','')})" for r in parsed[:6] if isinstance(r, dict))
                    except (ValueError, TypeError):
                        pass
                    arg_brief = json.dumps(args, ensure_ascii=False)[:100]
                    folded.append(f"[已折叠] {tool_name}({arg_brief}) → {refs or _fold_excerpt(out_text, 280)}")
                    continue
                arg_brief = json.dumps(args, ensure_ascii=False)[:100]
                out_brief = _fold_excerpt(out, 300)
                folded.append(f"[已折叠] {tool_name}({arg_brief}) → {out_brief}")
                continue
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
        folded.append(raw if str(raw).startswith("[已折叠] ") else "[已折叠] " + _fold_excerpt(raw, 300))
    # 主动指令不随普通工具摘要淘汰。
    extra_folded = max(0, len(folded) - 48)
    if extra_folded:
        pinned = [s for s in folded[:-48] if s.startswith('上级补充指令：')]
        folded = pinned + folded[-48:]
        extra_folded -= len(pinned)
    header = (f"（已按规则自动折叠 {len(folded) + extra_folded} 条早期步骤"
              + (f"，仅保留最近 {len(folded)} 条折叠摘要" if extra_folded else "")
              + f"，保留最近 {keep} 步详情）")
    result = [header] + folded + list(steps[-keep:])
    return result, result != steps


class Waiting(Exception):
    """检查点已保存，不占用工作线程。"""


class BranchWait(Exception):
    """并行子分支挂起信号：只挂起当前分支，让兄弟线程完成落库。"""
    def __init__(self, status, question="", approval=None, resume_at=0):
        super().__init__(status)
        self.status = status
        self.question = question
        self.approval = approval
        self.resume_at = resume_at


class SwitchProfile(Exception):
    """释放当前会话并按新路由继续。"""


class ModelFailed(Exception):
    def __init__(self, message, kind="network"):
        super().__init__(message)
        self.kind = kind


class Job:
    """一次可退出的 Run；支持单链委托栈、跨员工并行批次汇总与冷却重试。"""
    def __init__(self, desk, req, graph, *, tree=None, approval=None):
        self.desk, self.graph = desk, graph
        self.db = desk.tasks
        self.timings = telemetry.Timings()
        self.t = tree or tasks.create(req, graph, desk.catalog.stamp())
        self.id = self.t['id']
        self.graph = org_adjust.with_temporary(graph, self.t)
        # 已有快照由 Hub 在入队前核对；纯回放构造不替旧任务补签。
        if tree is None:
            task_config.bind(self.t, self.graph, desk.catalog)
        self.rooms = board.effective_rooms(self.graph, self.desk)
        if not self.t.get('effect') and self.t.get('effect_node'):
            # Hub 核实已执行后会移除 pending；不能只靠提示词要求模型不重发。
            owner = self._node(self.t.pop('effect_node'))
            fp = self.t.pop('effect_fp', '')
            if fp and not owner.get('pending'):
                owner.setdefault('verified_calls', []).append(fp)
        self.cancel = threading.Event()
        self.closing = threading.Event()
        self.finished = False
        self.grant = approval
        self.started = None
        self.deadline = time.monotonic() + self.t['seconds']
        self.tree_lock = threading.RLock()
        self.effect_ready = threading.Condition(self.tree_lock)
        # 预留只属于本次运行；重启仅从同事务落账的实际用量恢复。
        self.budget_ready = threading.Condition(self.tree_lock)
        self.budget_holds = {}
        self.batch_changed = threading.Condition(self.tree_lock)
        self.batch_worker = None
        self.batch_stop = False
        self.batch_error = None
        # 单次许可只在本次运行中有效；数据库仅持久化申请，不持久化可重放的许可。
        self.branch_grants = {}
        self.branch_requests = {}
        self.notified_approvals = set()
        if approval:
            # 已进入同批逐项审批，整批挂起再恢复也不重新推送其它已展示的请求。
            self.notified_approvals.update(p['id'] for n in self.t['nodes']
                                           if (p := (n.get('pending_wait') or {}).get('approval')))
        self.pause_started = None
        self.local = threading.local()
        self.progress_locks = {}
        self.reviews = {}
        self.state = tasks.public(self.t, self.rooms)

    def _in_branch(self):
        return bool(getattr(self.local, 'in_branch', False))

    def _node(self, ident):
        return next(n for n in self.t['nodes'] if n['id'] == ident)

    def _room_name(self, rid):
        return self.rooms.get(rid, {}).get('name', rid)

    def event(self, room_id, kind, summary, ref='', actor=''):
        return (room_id, actor or self._room_name(room_id), kind, str(summary)[:500], str(ref)[:100])

    def _sync_room_states(self):
        rs, ae = tasks.compute_room_states(self.t, self.rooms)
        self.state['room_states'] = rs
        self.state['active_edges'] = ae
        self.state['reported_rooms'] = tasks.reported_rooms(self.t)
        active_rooms = []
        for node_item in self.t['nodes']:
            if node_item.get('state') == '执行中' and not node_item.get('_session_wait') and node_item.get('target') not in active_rooms:
                active_rooms.append(node_item['target'])
        self.state['active_rooms'] = active_rooms or [tasks.current(self.t)['target']]

    def _set_live_op(self, n, op, *, record=True):
        if not n:
            return
        label = str(op or '').strip()[:120]
        n['live_op'] = label
        if record and label and label not in ('思考中', '处理中', '重试连接'):
            hist = n.setdefault('recent_ops', [])
            if not hist or hist[-1] != label:
                hist.append(label)
                if len(hist) > 12:
                    del hist[:-12]
        self._sync_room_states()

    def log(self, text, node=None, op=None):
        with self.tree_lock:
            self.t['events'].append(text[:400])
            # 进度只写事件和节点操作，不能覆盖运行、暂停或等待状态。
            self.state['events'] = self.t['events'][-50:]
            target_node = node
            if target_node is None:
                try:
                    target_node = tasks.current(self.t)
                except StopIteration:
                    target_node = None
            inferred = op
            if inferred is None and isinstance(text, str):
                if ' · ' in text:
                    head, tail = text.split(' · ', 1)
                    inferred = text if head in ('工具', '原生') else tail
                elif text:
                    inferred = text
            if target_node is not None and inferred:
                self._set_live_op(target_node, inferred, record=not inferred.startswith(('处理中', '重试连接')))

    def _budget_gate(self):
        if metering.exceeded(self.t) and self.t.get('budget_policy') == 'pause':
            self.wait('预算挂起', self.t['budget_warning'])

    @contextmanager
    def _budget_reservation(self, n, room, ctx, chat):
        tree = self.t
        if not tree.get('budget_tokens'):
            yield
            return
        key = id(ctx)
        policy = tree['budget_policy']
        ctx['_prior_context'] = (chat or {}).get('last_context_tokens', ctx.get('_prior_context', 0))
        switch = (policy == 'downgrade' and chat is not None and not n.get('backup') and
                  room.get('backup') and room['backup'] != room['profile'] and not n.get('pending'))

        def reserve(output):
            # CLI 没有受控输出参数，按配置或常规输出预留；API 按真实请求体（含推理）预留。
            if not output:
                output = int((ctx.get('profile') or {}).get('max_output_tokens') or 4096)
            tokens = metering.projected(ctx, max(1, output))
            with self.budget_ready:
                while True:
                    if self.t.get('user_paused'):
                        self.check()
                    if self.cancel.is_set() or self.finished or time.monotonic() >= self.deadline:
                        raise metering.BudgetBlocked('请求已取消或超时，未发送')
                    reason = metering.shortage(tree, tokens)
                    if reason:
                        break
                    others = [v for k, v in self.budget_holds.items() if k != key]
                    reason = metering.shortage(tree, tokens + sum(others))
                    if not reason or policy == 'warn' or ctx.get('_auxiliary'):
                        break
                    # 先等在途分支按实结算，避免仅因预留而打断用户。内部重发已持有额度，不能互等。
                    if key in self.budget_holds:
                        break
                    self.budget_ready.wait(.2)
                if reason:
                    if ctx.get('_auxiliary') or policy == 'pause' or (switch and not ctx.get('usage_events')):
                        raise metering.BudgetBlocked(reason)
                    if not tree.get('budget_warning'):
                        tree['budget_warning'] = reason + '，按预算策略继续执行'
                        self.log(tree['budget_warning'], node=n)
                self.budget_holds[key] = tokens
                if chat is not None and not n.get('communication', {}).get('read_at'):
                    communications.mark_read(n)
                    self.save()

        ctx['_reserve_output'] = reserve
        try:
            yield
        finally:
            ctx.pop('_reserve_output', None)
            ctx.pop('_prior_context', None)
            with self.budget_ready:
                self._release_budget(ctx)

    def _release_budget(self, ctx):
        if self.budget_holds.pop(id(ctx), None) is not None:
            self.budget_ready.notify_all()

    def _pause_clock(self, paused):
        from .org_advisor import record_phases, task_clock
        if paused:
            self.t['_clock_paused'] = True
        else:
            self.t.pop('_clock_paused', None)
        now = time.time()
        task_clock(self.t, now)
        record_phases(self.t, now)
        self._sync_room_states()

    def _send_gate(self):
        # 协议降级、截断重发可能在一次模型调用内部发生，发送前再次检查。
        if self.t.get('user_paused') or self.desk.paused or self.closing.is_set() or self.cancel.is_set():
            self.check()

    def set_user_pause(self, paused):
        """整棵任务树共享单一暂停闸门，已发出的请求仍按原路径结算。"""
        with self.batch_changed:
            require(not self.finished and not self.cancel.is_set() and not self.closing.is_set()
                    and not self.t['finished'] and self.t['status'] == '执行中', '任务已结束或正在等待决定')
            require(not self.desk.paused or paused, '请先恢复全局运行')
            if bool(self.t.get('user_paused')) != paused:
                if paused:
                    self.t['user_paused'] = True
                else:
                    self.t.pop('user_paused', None)
                self._queue_paused()
                self.save(timeline=[self.event(self.t['nodes'][0]['target'],
                          'user_pause' if paused else 'user_resume',
                          '暂停当前任务，保留在途回执' if paused else '恢复当前任务', self.t['id'], 'main')])
                self.batch_changed.notify_all()
            return dict(id=self.t['id'], status=self.state['status'], user_paused=paused)

    def _queue_paused(self):
        with self.tree_lock:
            if self.batch_stop and self._in_branch():
                raise BranchParked()
            if self.desk.paused or self.t.get('user_paused'):
                if self.pause_started is None:
                    self.pause_started = time.monotonic()
                    self._pause_clock(True)
                self.state['status'] = '已暂停'
                return True
            if self.pause_started is not None:
                self.deadline += time.monotonic() - self.pause_started
                self.pause_started = None
                self._pause_clock(False)
                self.state['status'] = self.t['status']
        return False

    def _descendants(self, root_ids):
        by_parent = {}
        for item in self.t.get('nodes', ()):
            pid = item.get('parent')
            if pid:
                by_parent.setdefault(pid, []).append(item)
        out = []
        queue = list(root_ids)
        seen = set()
        while queue:
            nid = queue.pop(0)
            if nid in seen:
                continue
            seen.add(nid)
            for child in by_parent.get(nid, ()):
                out.append(child)
                queue.append(child['id'])
        return out

    def _active_serial_child(self, node_id):
        children = [c for c in self.t.get('nodes', ()) if c.get('parent') == node_id and c.get('state') != '已改派']
        return children[-1] if children else None

    def _finish_handoff(self, n, ctx, raw):
        """交接与计量同一保存边界；不登记工作回复、工具、已读或验收证据。"""
        note = protocol.compact_summary(raw)
        if note:
            n['compact_note'] = note
        context_assembler.finish_compact(n, self.rooms[n['target']], ctx['context_window_tokens'],
                                          _compact_steps, ctx['token_scale'], reset=True)
        n['compact_floor'] = 0
        n.pop('context_usage', None)
        ctx['_handoff_done'] = True
        reason = '主管已整理进度，已压缩上下文' if note else '未取得有效交接，已按本地回执压缩上下文'
        return self.event(n['target'], 'work_checkpoint', reason, n['id'])

    def _charge(self, n, provider, message, raw, ctx, started, failed=False, reply=None):
        ref = ctx.get('review_profile') or n.get('profile', '')
        stats = metering.measure(ctx, message, raw, failed=failed)
        duration = int((time.monotonic() - started) * 1000)
        # 仅单次无状态请求与本地组装文本可比。CLI 含隐藏前缀和远端历史，
        # 多次请求的合并账单也不能拿来校正一份提示的倍率。
        if (provider == 'api' and not failed and not stats[3] and stats[0] > 0
                and ctx.get('meter_prompt') and len(ctx.get('usage_events') or ()) <= 1):
            est_in = metering.estimate(ctx['meter_prompt']) + int(ctx.get('_overhead_tokens') or 0)
            if est_in >= 200:
                old_scale = ctx.get('token_scale', 1.0)
                scale = metering.update_scale(old_scale, est_in, stats[0])
                if ctx.get('_compact_limit') and stats[0] >= ctx['_compact_limit']:
                    # 实际分词比估算贵时不等平滑倍率缓慢追上，下一轮直接按实测收紧。
                    scale = max(scale, min(2.5, stats[0] / est_in))
                ctx['token_scale'] = scale
        with self.tree_lock:
            if reply:
                dialog_history.commit(n, ctx, raw)
                n.pop('recovery_guidance', None)
                n.pop('resume_from', None)
                # 只计真实带图且已返回的调用；预算续办重放不再计数，demo 本地预览不算。
                if provider in ('api', 'codex') and ctx.get('images'):
                    n['images_sent'] = True
                    n['images_sent_count'] = n.get('images_sent_count', 0) + len(ctx['images'])
                if ctx.get('_instruction_tail'):
                    communications.confirm_instructions(n)
                if '_async_seen' in ctx and not ctx.get('_auxiliary'):
                    n['async_seen'] = ctx['_async_seen']
            metering.add(self.t, *stats)
            metering.attribute(self.t, n, ctx, stats)
            self._release_budget(ctx)
            diag=telemetry.finish(self.t,ctx,started,message,raw,failed=failed)
            if ctx.get('_auxiliary'):
                diag['auxiliary_calls'] = diag.get('auxiliary_calls', 0) + 1
                diag['auxiliary_tokens'] = diag.get('auxiliary_tokens', 0) + stats[0] + stats[1]
            if not stats[3] and stats[0]:
                diag['measured_input'] = diag.get('measured_input', 0) + stats[0]
                diag['measured_cached'] = diag.get('measured_cached', 0) + stats[2]
            if reply and provider in ('api', 'codex') and ctx.get('images'):
                bucket = 'delegated_images' if n.get('parent') and not n.get('recipient') else 'direct_images'
                diag[bucket] = diag.get(bucket, 0) + len(ctx['images'])
            if ctx.get('_first_at') and not failed:
                diag['generation_ms']=diag.get('generation_ms',0)+max(0,round((time.monotonic()-ctx['_first_at'])*1000))
                diag['stream_count']=diag.get('stream_count',0)+1
            events = []
            if ctx.get('_compact_handoff'):
                events.append(self._finish_handoff(n, ctx, '' if failed else raw))
            if metering.exceeded(self.t) and not self.t.get('budget_warning'):
                action = {'pause': '请追加预算后恢复', 'downgrade': '后续优先使用备用配置',
                          'warn': '继续执行将超出预算'}[self.t['budget_policy']]
                self.t['budget_warning'] = '预算已达上限，' + action
                self.log(self.t['budget_warning'], node=n)
                events.append(self.event(n['target'], 'budget_reached', self.t['budget_warning'], n['id']))
            if reply and (not self.cancel.is_set() or self.closing.is_set()):
                # 普通回复也与计量同事务保存，下一次落盘再由具体工具、候选结果或纠偏接替。
                # 原生客户端可能带有未知副作用，不赋予其自动恢复资格。
                if ctx.get('_reply_stamp') and not self.t.get('effect'):
                    n.update(budget_reply=reply, reply_stamp=self._reply_context(n, ctx['_reply_stamp']))
                elif metering.exceeded(self.t) and self.t['budget_policy'] == 'pause':
                    n['budget_reply'] = reply
            self.state.update(metering.public(self.t))
            n.pop('turn_inflight', None)
            self.save(turn=provider, turn_node=n['id'], turn_profile=ref, turn_room=ctx.get('review_room', n['target']),
                      turn_audit=dict(ctx['_turn_audit'], plan_stage=ctx.get('_plan_stage', ''), prepare_ms=ctx.pop('_prepare_ms', 0), stage='subtask' if n.get('parent') else
                                      (self.t.get('work_plan') or {}).get('last_id', '')),
                      turn_stats=(duration, len(message), len(raw or ''), *stats), timeline=events)

    def _model_changed(self, target):
        return task_config.generation(self.t, target) != getattr(self.local, 'generation', 0)

    def _refresh_config(self):
        with self.tree_lock:
            config_start = time.perf_counter()
            graph = board.load(self.desk.folder)
            moved = graph['revision'] != self.t['graph']
            task_config.refresh(self.t, graph, self.desk.catalog, running=True)
            if moved:
                self.graph = org_adjust.with_temporary(graph, self.t)
                self.rooms = board.effective_rooms(self.graph, self.desk)
            self.timings.add('config', config_start)

    def check(self):
        require(not self.closing.is_set(), '工作台正在退出')
        require(not self.cancel.is_set(), '已取消')
        require((self.pause_started or time.monotonic()) < self.deadline, '任务超时')
        if self.batch_stop and self._in_branch() and self.t.get('effect_node') != getattr(self.local, 'node_id', None):
            # 已启动的操作必须先落账；排队中的请求不与正在挂起的主管互等。
            raise BranchParked()
        self._refresh_config()
        if self.desk.paused or self.t.get('user_paused') or self.pause_started is not None:
            # 条件等待释放递归树锁，保证并行分支落账、恢复和取消均可进入。
            with self.batch_changed:
                while self._queue_paused():
                    require(not self.closing.is_set(), '工作台正在退出')
                    require(not self.cancel.is_set(), '已取消')
                    self.batch_changed.wait(.2)
                require(not self.cancel.is_set(), '已取消')
                require(not self.closing.is_set(), '工作台正在退出')
            self._refresh_config()

    def save(self, *, timeline=None, **kwargs):
        with self.tree_lock:
            if self.started is not None:
                self.t['seconds'] = max(0, self._remaining_seconds())
            if kwargs.get('end') and self.t.get('finished'):
                kwargs['learning_graph'] = self.graph
            self.timings.flush(self.t)
            self.db.save(self.t, timeline=timeline, **kwargs)
            # 退出运行时由 run 的 finally 整体发布新快照，不能把新版本配给旧的“执行中”。
            if kwargs.get('end'):
                return
            status = '已暂停' if self.pause_started is not None else self.t['status']
            self.state.update(status=status, user_paused=bool(self.t.get('user_paused')), receipts=communications.receipts(self.t), rev=self.t['rev'],
                              scoped_approvals=len(self.t.get('host_grants', ())))
            if not self.finished:
                self._sync_room_states()
            self.batch_changed.notify_all()

    def _begin_effect(self, title, *, required_grant=None):
        # 全树共用一个待核实槽位。不能让兄弟分支的正常回执清掉它。
        # 自动审批下兄弟分支可能同时获得授权，等前一操作落账后再启动。
        while (self.t.get('effect') and (self._in_branch() or self.batch_worker is not None)
               and self.t.get('effect_node') != self.local.node_id):
            owner = self._node(self.t['effect_node'])
            if (owner['state'] in ('失败', '受阻', '已中断', '已取消', '已完成') or owner.get('pending_wait')
                    or (self.t.get('effect_detail') or {}).get('timed_out')):
                break
            self.effect_ready.wait(timeout=0.25)
            self.check()
        if self.t.get('user_paused'):
            self.check()
        require(not self.t.get('effect'), '另一个操作尚未核实，不能同时执行')
        # 等待并行写入时会释放任务锁，重新取得后不能继续消费已撤销的权限。
        require(not required_grant or required_grant in self.t.get('host_grants', ()), '任务授权已撤销，操作未执行')
        owner = self._node(self.local.node_id)
        if owner.get('pending'):
            require(not communications.pending(self.t, owner['id']) and owner.get('parent') not in self.reviews,
                    '已有补充指示，请先核对再执行')
        self.t.update(effect=title, effect_node=self.local.node_id)
        pending = self._node(self.local.node_id).get('pending')
        if pending:
            self.t['effect_fp'] = self._tool_fp(pending['tool'], pending['args'])
            tool_name = pending.get('tool', '')
            args = pending.get('args') if isinstance(pending.get('args'), dict) else {}
            if tool_name in ('write_file', 'generate_image', 'edit_file', 'apply_patch', 'file_manage'):
                targets = []
                if args.get('path'):
                    raw_content = args.get('content')
                    expected_sha = hashlib.sha256(raw_content.encode('utf-8')).hexdigest()[:16] if isinstance(raw_content, str) else ''
                    targets.append(dict(folder=str(args.get('folder') or ''), path=str(args.get('path') or ''), expected_sha=expected_sha))
                elif isinstance(args.get('files'), list):
                    for item in args['files'][:8]:
                        if isinstance(item, dict) and item.get('path'):
                            targets.append(dict(folder=str(item.get('folder') or args.get('folder') or ''), path=str(item.get('path') or ''), expected_sha=''))
                self.t['effect_detail'] = dict(operation=str(title)[:120], targets=targets)
        self.save()

    def _clear_effect(self, n):
        if self.t.get('effect_node') == n['id']:
            self.t.pop('effect', None)
            self.t.pop('effect_node', None)
            self.t.pop('effect_fp', None)
            self.t.pop('effect_detail', None)
            self.effect_ready.notify_all()

    def _write_grant(self, node):
        # 仅让原新建请求在审批期间文件出现时重新生成差异；真正的写入仍须经 approve 精确匹配。
        if not self._in_branch():
            return self.grant if self.t['current'] == node['id'] else None
        pending, grant = self.branch_grants.get(node['id'], (None, None))
        return grant if pending is node.get('pending') else None

    def _auto_approve(self):
        return getattr(getattr(self.desk, 'hub', None), 'auto_approve', False) is True

    def approve(self, title, detail, *, readonly=False):
        self.check()
        with self.tree_lock:
            owner = self._node(self.local.node_id)
            call = owner.get('pending')
            key = self._tool_fp(call['tool'], call['args']) if call else ''
            if self._in_branch():
                pending, grant = self.branch_grants.pop(owner['id'], (None, None))
                if pending is not call:
                    grant = None
            else:
                grant = self.grant
                self.grant = None
            if self._auto_approve():
                if not readonly:
                    self._begin_effect(title)
                self.log('自动同意 · ' + title)
                return True
            room = areas.effective(self.graph, self.rooms[owner['target']])
            extra = approvals.scope(self.t, owner, room, call, title, detail, graph=self.graph) if not readonly else {}
            scope = extra.get('scope')
            if existing := approvals.matched_key(self.t, extra):
                self._begin_effect(title, required_grant=existing)
                return True
            if (grant and grant.get('owner',owner['id']) == owner['id'] and grant.get('call',key) == key
                    and grant['title'] == title and grant['detail'] == detail and grant.get('scope') == scope
                    and (not grant.get('task_scope') or grant.get('project_scopes') == extra.get('project_scopes'))):
                if scope and grant.get('task_scope') is True:
                    grants = self.t.setdefault('host_grants', [])
                    grants.extend(key for key in extra.get('project_scopes', [scope]) if key not in grants)
                    del grants[:-64]
                if not readonly:
                    self._begin_effect(title, required_grant=approvals.matched_key(self.t, extra))
                if grant.get('task_scope') and extra.get('shared_downloads'):
                    self._resume_shared_downloads()
                return True
            if call and call['tool'] == 'run_program' and not scope and capabilities.risk('run_program', call['args']) == 'critical':
                extra['reason'] = capabilities.program_reason(call['args'])
            extra['applicant'] = self._room_name(owner['target'])
        approval = dict(id=tasks.uid(), title=title, detail=detail, owner=owner['id'], call=key, **extra)
        if self._in_branch():
            raise BranchWait('等待授权', approval=approval)
        with self.tree_lock:
            self.t['approval'] = approval
        self.wait('等待授权', title)

    def wait(self, status, text):
        if self._in_branch():
            with self.tree_lock:
                require(not self.cancel.is_set(), '已取消')
            raise BranchWait(status, question=text if status in ('待确认', '预算挂起') else '')
        with self.tree_lock:
            self._drain_async()
            if self.cancel.is_set() and not self.closing.is_set():
                # 取消已被接受时绝不覆盖为待确认/等待授权/预算挂起等可续办状态。
                self.t['approval'] = None
                self.t['question'] = ''
                self.t.pop('resume_at', None)
                for node_item in self.t['nodes']:
                    node_item.pop('budget_reply', None)
                    node_item.pop('pending_wait', None)
                require(False, '已取消')
            cur = tasks.current(self.t)
            self.t['status'] = cur['state'] = status
            self.log(status)
            self.save(end=True,
                      timeline=[self.event(cur['target'], 'waiting', f"{status}：{text[:120]}", cur['id'])])
        raise Waiting()

    def _schedule_after_completion(self, n):
        if n.get('state') != '已完成':
            return
        target = n.get('target', '')
        if not target or target == 'main':
            return
        # 排程仅写本地事务；短暂失败重试，不重放模型或工具调用。
        for delay in (0, .05, .2):
            if delay:
                time.sleep(delay)
            try:
                graph = board.load(self.desk.folder)
                room = board.effective_rooms(graph, self.desk).get(target)
                if not room or room.get('portal'):
                    return
                if not (memories.auto_scopes(room) or room.get('auto_clear')):
                    return
                digest = f"任务指令：{str(n.get('message', ''))[:1200]}\n工作结果：{str(n.get('output', ''))[:2000]}"
                with self.desk.lock:
                    memories.schedule(self.db, target, self.id, digest, actor=room.get('name') or 'system',
                                      room=room, now=n['finished_at'], graph=graph, catalog=self.desk.catalog)
                return
            except Exception as exc:
                reason = type(exc).__name__
        text = f"{self._room_name(target)} 的自动排程未保存（{reason}），已保留会话，请检查存储后手动整理。"
        self.t.setdefault('schedule_warnings', []).append(text)
        self.t['events'].append(text)

    def _review_route(self, node):
        # 不以普通委派冒充审查；已参加制作的成员不能担任独立终审。
        source = node['target']
        used = {n['target'] for n in self.t['nodes']}
        if (self.t.get('scheduled') or self.t.get('portal_hops') or 'request_review' not in node.get('tool_names', ())):
            return None
        for rid, room in self.rooms.items():
            if (rid in used or rid == 'main' or room.get('portal') or room.get('paused') or not room.get('profile')
                    or room.get('mode','controlled') != 'controlled' or not relations.allowed(self.graph,source,rid,'review')
                    or room.get('overrides',{}).get(source,room.get('policy')) == 'receive'):
                continue
            try:
                route = self.route(dict(source=source,target=rid))
            except (ValueError, KeyError):
                continue
            if route['provider'] not in ('demo','agy','portal'):
                return route
        return None

    def _llm_verify(self, root_node, candidate_output, ledger, *, independent=False):
        """独立审查显式核对接收者和交付片段；不复制会话、记忆或工具。"""
        route = self._review_route(root_node) if independent else self.route(root_node)
        if not route:
            return None
        if route['provider'] in ('demo', 'agy') or self.rooms.get(root_node['target'], {}).get('mode') == 'native':
            return None
        ctx = dict(tools={}, policy='always', notes='', info={}, bridge=False,
                   cancel=self.cancel, log=lambda *_: None, delta=lambda *_: None)
        ref = route['context_profile']
        if independent:
            ctx.update(review_room=route['target'], review_profile=ref)
        if ref.startswith('oit:'):
            ctx['profile'] = self.desk.catalog.resolve(ref)
        local = dict(route, history=[], agent=False, memory='')
        ledger_brief = dict(
            workers=ledger.get('distinct_worker_names', []),
            tools=ledger.get('succeeded_tools', []),
            artifacts=[dict(name=a['name'], status=a['status']) for a in ledger.get('artifacts', [])],
        )
        eff = verifier.effective_requirements(self.t, root_node)
        supps = eff.get('supplements') or []
        revoked_notes = []
        if eff.get('revoked_ops'):
            revoked_notes.append('已撤销操作：' + '、'.join(eff['revoked_ops']))
        if eff.get('revoked_json'):
            revoked_notes.append('已撤销 JSON 格式要求')
        if eff.get('revoked_fields'):
            revoked_notes.append('已撤销字段要求：' + '、'.join(eff['revoked_fields']))
        if eff.get('revoked_independent'):
            revoked_notes.append('已撤销独立复核要求')
        update_section = ''
        if supps or revoked_notes:
            update_section = (
                f'有效要求版本：{eff["version"]}\n'
                + ('中途补充指示（按时间顺序，明确撤销优先）：\n' + '\n'.join(f'- {s[:600]}' for s in supps) + '\n' if supps else '')
                + ('\n'.join(revoked_notes) + '\n' if revoked_notes else '')
            )
        prompt = (
            '你是任务完工验收器，只核对用户最新有效要求与验收条件。不要自行增设计划、分工、工具或行文要求。\n'
            '只返回 JSON：{"pass":true,"missing":[]} 或 {"pass":false,"missing":["具体遗漏项"]}。\n'
            f'任务指令：{root_node.get("message", "")[:2000]}\n'
            f'验收条件：{self.t.get("criterion", "")[:1500]}\n'
            f'{update_section}'
            f'客观台账：{json.dumps(ledger_brief, ensure_ascii=False)}\n'
            f'待验收交付：{str(candidate_output or "")[:3000]}'
        )
        if independent:
            self.local.node_id = root_node['id']
            title = '独立复核 · ' + route['room_name']
            # 纯审查无工具和持久会话，不登记成未核实的外部写入。
            self.approve(title, prompt, readonly=True)
            self.save(timeline=[self.event(route['target'],'independent_review',title,root_node['id'])])
        raw, _, _ = self.call(root_node, local, prompt, ctx, 0, allow_cooldown=False)
        self.check()
        try:
            txt = protocol.parse(raw, 'always', prompt).get('reply', '').strip()
            txt = txt.removeprefix('```json').removeprefix('```').removesuffix('```').strip()
            data = json.loads(txt)
            if isinstance(data, dict) and isinstance(data.get('pass'), bool):
                return data
        except (ValueError, TypeError):
            return None
        return None

    def _check_root_completion(self, n, row):
        """P13 完工前检验门禁：核对台账、触发自动补办或判定部分完成。"""
        self._send_gate()
        if row.get('local_management') or row['confirmation'] or (
                not self.t.get('required_rooms') and not self.t.get('work_plan')
                and not n.get('awaiting_review') and not row.get('delivery_artifact_id')
                and (n.get('kind') == 'notice' or n.get('provider') == 'demo')):
            return 'pass'
        verify_start = time.perf_counter()
        candidate = row['answer'] or row['result']
        with self.tree_lock:
            tree_snap = copy.deepcopy(self.t)
            node_snap = copy.deepcopy(n)
            ledger = verifier.build_ledger(self.t, self.db, self.rooms)
        def final_review(tree, output, evidence):
            if n.get('coordinator') or not _under_limit(tree) or time.monotonic() + 5 >= self.deadline:
                return None
            # 计量和调用中标记须落在真实节点，不能写到验收用的深拷贝。
            return self._llm_verify(n, output, evidence, independent=bool(tree.get('independent_review')))

        try:
            report = verifier.verify_completion(tree_snap, node_snap, candidate, ledger, self.graph,
                                                llm_check=final_review)
        except (ModelFailed, Waiting, ValueError):
            with self.tree_lock:
                # 终审恢复只重放候选，附件仍从任务中读取，不复制图片或会话。
                n['awaiting_review'] = {k: v for k, v in row.items() if k != '_resume'}
                self.save(timeline=[self.event(n['target'], 'work_checkpoint', '待恢复终审，保留原交付', n['id'])])
            raise
        finally:
            self.timings.add('verification', verify_start)
        n.pop('awaiting_review', None)
        if report['ok']:
            with self.tree_lock:
                self.t['completion_report'] = report
            return 'pass'
        if (report['can_auto_repair'] and _under_limit(self.t) and time.monotonic() + 3 < self.deadline
                and not self.t.get('effect') and not metering.exceeded(self.t)):
            with self.tree_lock:
                self._send_gate()
                self.t['verify_attempts'] = int(self.t.get('verify_attempts') or 0) + 1
                self.t['repair_gaps'] = list(report['gaps'])
                self.t['repair_key'] = report['repair_key']
                self.t['repair_version'] = verifier.effective_requirements(self.t, n)['version']
                n['state'] = '执行中'
                self._set_live_op(n, f"补办遗漏（第 {self.t['verify_attempts']} 次）")
                n['steps'].append(report['repair_prompt'])
                self.save(timeline=[self.event(
                    n['target'], 'verify_repair',
                    f"完工前校验触发第 {self.t['verify_attempts']} 次自动补办：" + '；'.join(report['gaps'][:2]),
                    n['id'],
                )])
            return 'repair'
        # 无法在现有授权/预算内补办 -> 落为「部分完成」状态
        parts = [candidate] if candidate else []
        if not candidate and report['completed_items']:
            parts.append('【已完成部分】\n' + '\n'.join('- ' + x for x in report['completed_items']))
        if report['missing_items']:
            parts.append('【未完成/受限原因】\n' + '\n'.join('- ' + x for x in report['missing_items']))
        if tree_snap.get('work_plan') or ledger.get('completed_children') or ledger.get('tool_calls'):
            parts.append('【阶段记录】' + delivery_state.stage_report(tree_snap, node_snap, '部分完成', graph=self.graph))
        final_text = '【部分完成】\n' + ('\n\n'.join(parts).strip() or '；'.join(report['missing_items']))
        with self.tree_lock:
            if self.t.get('user_paused'):
                self.check()
            if communications.superseded(self, n, row):
                return 'repair'
            self._publish_history(n, row, final_text)
            communications.complete(n, verified=False)
            n.update(state='部分完成')
            subtask_results.record_output(n, final_text)
            n.pop('live_op', None)
            n.pop('pending_wait', None)
            self.t.update(status='部分完成', finished=True, completion_report=report, files=[], silent=row['silent'])
            self.t.pop('resume_at', None)
            self.log('部分完成', node=n, op='部分完成')
            self.save(
                end=True,
                timeline=[self.event(n['target'], 'partial_completed', '部分完成：' + '；'.join(report['missing_items'][:2]), self.id)],
            )
        return 'partial'

    def _publish_history(self, n, row, text=None):
        """根节点验收结束后才提交一次正式交付；确认、通知和员工通信仍即时可见。"""
        key = row.get('history_key')
        if not key:
            return
        with self.desk.lock:
            if not (self.desk.folder / (key + '.json')).exists():
                return
            chat = self.desk.load(key)
            if row.get('deferred'):
                item = {k: v for k, v in row.items() if k not in ('deferred', 'history_key', 'delivery_artifact_id', '_resume')}
                if text is not None:
                    item['answer' if item.get('answer') else 'result'] = text
                    item['status'] = '部分完成'
                # 保存完整交付；历史上下文的预算与压缩由原有组装流程处理。
                previous = next((r for r in reversed(chat['history']) if r.get('task_id') == self.id
                                 and r.get('node_id') == n['id'] and not r.get('confirmation') and not r.get('pending')), None)
                if previous is not None:
                    if not n.get('resuming_partial') or previous.get('status') != '部分完成':
                        return
                    chat['history'].remove(previous)
                n.pop('resuming_partial', None)
                if self.t['files']:
                    chat_images.persist(self.desk.folder, key, item, self.t['files'])
                chat['history'].append(item)
                if text is None and not chat.get('sid') and not chat.get('store'):
                    chat.update(row.get('_resume', {}))
                else:
                    for field in ('sid', 'last_context_tokens', 'store'):
                        chat.pop(field, None)
                self.desk.save(chat)
                return
            if text is None:
                return
            # 兼容升级前已经写入历史的待终审记录。
            for item in reversed(chat['history']):
                if (item.get('task_id') == self.id and item.get('node_id') == n['id']
                        and item.get('timestamp') == row['timestamp'] and not item.get('confirmation')):
                    item['answer' if item.get('answer') else 'result'] = text
                    item['status'] = '部分完成'
                    # 旧客户端会话只收到过候选答案，下一轮须从更正后的记录重建。
                    chat.pop('sid', None)
                    chat.pop('last_context_tokens', None)
                    chat.pop('store', None)
                    self.desk.save(chat)
                    break

    def _finish_node_to_parent(self, n, row):
        if self.t.get('user_paused'):
            self.check()
        # 先判定本人交付状态，不能先给明确未完成的工作签发已执行回执。
        if n.get('parent') and not row.get('takeover') and not row.get('pending') and not row.get('blocked'):
            out_text = (row.get('answer') or row.get('result') or '').strip()
            if n.get('delivery_gap') or verifier.reports_partial(out_text, n):
                row = dict(row, blocked=True)
        if not row.get('blocked'):
            communications.complete(n, verified=bool(row.get('answer') or row.get('result') or n.get('succeeded_calls')))
        n.update(finished_at=time.time(), state='已接收' if row['pending'] else '已完成')
        subtask_results.record_output(n, row['answer'] or row['result'])
        if hasattr(self.desk, 'hub') and hasattr(self.desk.hub, '_wake_canvas'):
            self.desk.hub._wake_canvas(getattr(self.desk, 'canvas_id', None), n.get('target'))
        elif hasattr(self.desk, 'hub'):
            self.desk.hub.wake_idle.set()
        n.pop('pending_wait', None)
        n.pop('self_correct', None)
        n.pop('live_op', None)
        if row.get('takeover'):
            n.update(state='已接管',blocked=True)
        elif row.get('blocked'):
            n.update(state='受阻', blocked=True, provider_failure=bool(row.get('provider_failure')))
        elif not n.get('coordinator') and not row.get('local_management'):
            self._schedule_after_completion(n)
        if not n['parent']:
            delivery_tl = []
            aid = str(row.get('delivery_artifact_id') or '').strip()
            if aid:
                eff = verifier.effective_requirements(self.t, n)
                need_approved = 'review_artifact' in (eff['reqs'].get('required_ops') or ())
                art = artifacts.deliver(self.db, aid, self.id, require_approved=need_approved)
                delivery_tl.append(self.event(n['target'], 'artifact_delivered', f"交付成果：{art['name']} v{art['version']}", aid))
            self._publish_history(n, row)
            self.t.update(status=n['state'], finished=True, files=[], silent=row['silent'])
            self.t.pop('resume_at', None)
            self.log(n['state'], node=n, op='')
            ev = self.event(n['target'], 'completed', f"任务{n['state']}：{n['output'][:120]}", self.id)
            self.save(end=True, timeline=[*delivery_tl, ev])
            return True
        parent = self._node(n['parent'])
        team_flow.notify(self.t, n)
        if parent.get('waiting_batch') and n['id'] in parent['waiting_batch']:
            if not self._in_branch():
                self.t['current'] = parent['id']
            if n.get('async_child'):
                self._async_delivery(parent, n)
            ev_kind = 'branch_blocked' if n.get('blocked') else 'branch_done'
            ev_text = (f"并行子任务{n['state']}：{n['output'][:100]}" if n.get('blocked')
                       else f"并行子任务完成：{n['output'][:100]}")
            self.save(timeline=[self.event(n['target'], ev_kind, ev_text, n['id'])])
            return False
        if not self._in_branch():
            self.t['current'] = parent['id']
        tool = parent.pop('waiting')
        result = n['output'] or '已送达'
        text = team_flow.handback(parent, n, self.rooms.get(parent['target'])) or result
        self.record(parent, tool, text, delivered=(n,) if text == n['output'] else ())
        # 修复 P14：非演示模式中，send_message / share_artifact 不再绕过主管直接提前结单
        if parent.get('provider') == 'demo':
            parent['return_result'] = result
        self.save(timeline=[self.event(n['target'], 'subtask_done', f"子任务交付：{result[:100]}", n['id'])])
        return False

    def _resume_shared_downloads(self):
        """只唤醒已包含在具名授权中的挂起请求，不代签；原分支重走队列、环境和执行前授权检查。"""
        resumed = False
        for ident, (node, root, resume) in list(self.branch_requests.items()):
            request = node.get('pending_wait', {}).get('approval') or {}
            if (node['state'] != '等待授权' or not request.get('project_scopes')
                    or not approvals.matched_key(self.t, request)):
                continue
            node.pop('pending_wait')
            node['state'] = '待处理'
            del self.branch_requests[ident]
            resume.append((root, ident))
            resumed = True
        if resumed:
            self.save()
            self._publish_branch_request()
            self.batch_changed.notify_all()

    def _publish_branch_request(self):
        # 只投影到运行中的公开状态。真正的 current 仍由批次协调者持有；重启走节点 pending_wait。
        node = next((entry[0] for entry in self.branch_requests.values()), None)
        if node is not None and not self.cancel.is_set():
            approval = node['pending_wait']['approval']
            self.state.update(active=node['target'], approval=approval)
            if getattr(self.desk, 'hub', None):
                # 同时待审的请求合并桌面提醒，许可仍按申请人、范围、版本逐项核验。
                fresh = approval['id'] not in self.notified_approvals
                self.notified_approvals.update(entry[0]['pending_wait']['approval']['id']
                                               for entry in self.branch_requests.values())
                if fresh:
                    self.desk.hub.notify_user(self.desk, '任务中心',
                                              '有并行任务等待授权，请在应用内逐项核对', 'warn', state=self.state)
        elif self.state.get('approval'):
            self.state.update(active=tasks.current(self.t)['target'], approval=None)

    def decide_branch(self, req):
        """在任务锁中只消费当前展示的一项，不重启整个 Job，也不借用兄弟的许可。"""
        approval = self.state.get('approval')
        require(approval and approval['id'] == req.get('approval') and not self.cancel.is_set(), '授权已失效')
        owner = approval['owner']
        require(owner in self.branch_requests, '授权已失效')
        n, root, resume = self.branch_requests[owner]
        require(n['state'] == '等待授权' and n['pending_wait']['approval'] == approval, '授权已失效')
        if req.get('accept') is not True:
            self.cancel.set()
            self._publish_branch_request()
            self.batch_changed.notify_all()
            return
        require(not self.desk.paused and not self.t.get('user_paused'), '请先恢复任务')
        self._refresh_config()
        if req.get('task_scope') is True:
            require(approval.get('scope_label') and approval.get('scope') and req.get('rev') == self.t['rev'],
                    '当前操作不支持任务授权或授权已过期')
            approval = dict(approval, task_scope=True)
        action = '用户批准任务内复用：' if approval.get('task_scope') else '用户批准单次操作：'
        n.pop('pending_wait')
        n['state'] = '待处理'
        self.save(timeline=[self.event(n['target'], 'user_approved', action + approval['title'][:120], owner, 'main')])
        del self.branch_requests[owner]
        self.branch_grants[owner] = (n.get('pending'), approval)
        resume.append((root, owner))
        self._publish_branch_request()
        self.batch_changed.notify_all()

    def _run_wave(self, groups, *, start=None, siblings=(), collect=None, parent=None):
        """在同一线程池续办已批准的分支。所有工作都挂起时退出，沿用原持久化等待流程。"""
        resume = []
        def run_group(ids, start=None):
            for root in ids:
                self.drive_branch(root, resume, start)
                if collect:
                    with self.tree_lock:
                        collect(self._node(root))
        def wake(_):
            with self.batch_changed:
                self.batch_changed.notify_all()
        scheduled = {cid for ids in groups.values() for cid in ids}
        def expand(running):
            # 已排入线程池及待授权的写入都保留文件占位。依赖节点仍由拓扑调度注入前置成果。
            if self.batch_stop or self.cancel.is_set() or self.t.get('user_paused'):
                return
            nodes = [self._node(cid) for cid in parent['waiting_batch']]
            reserved = [c for c in nodes if not c.get('finished_at') and
                        (c['id'] in scheduled or c.get('pending_wait'))]
            more = [c for c in nodes if c['id'] not in scheduled and c['state'] == '待处理'
                    and c['target'] not in running and not c.get('depends_on')]
            for child in team_flow.independent(reserved + more, self.rooms):
                room = child['target']
                if child in more and room not in running:
                    scheduled.add(child['id'])
                    running[room] = pool.submit(run_group, [child['id']])
                    running[room].add_done_callback(wake)

        with ThreadPoolExecutor(max_workers=4 if parent else min(4, len(groups) + len(siblings)), thread_name_prefix='OrchBatch') as pool:
            with self.batch_changed:
                for node, root in siblings:
                    self.branch_requests[node['id']] = (node, root, resume)
                self._publish_branch_request()
                running = {room: pool.submit(run_group, ids, start) for room, ids in groups.items()}
                for future in running.values():
                    future.add_done_callback(wake)
                try:
                    while running or resume:
                        for room, future in list(running.items()):
                            if future.done():
                                future.result()
                                del running[room]
                        if self.cancel.is_set():
                            resume.clear()
                        for root, owner in list(resume):
                            room = self._node(root)['target']
                            if room not in running:
                                resume.remove((root, owner))
                                running[room] = pool.submit(run_group, [root], owner)
                                running[room].add_done_callback(wake)
                        if running and parent:
                            expand(running)
                            if not any(f.done() for f in running.values()):
                                self.batch_changed.wait()
                        elif running:
                            self.batch_changed.wait_for(lambda: any(f.done() for f in running.values()) or
                                any(self._node(root)['target'] not in running for root, _ in resume))
                finally:
                    for owner, (_, _, queue) in list(self.branch_requests.items()):
                        if queue is resume:
                            del self.branch_requests[owner]
                    self._publish_branch_request()

    def _resume_approved_wave(self, node):
        """全部分支曾退出运行时，首项获批后把同批余下申请也重新挂到活动调度器。"""
        request = (node.get('pending_wait') or {}).get('approval')
        if not self.grant or not request or request['id'] != self.grant['id']:
            return
        root = node
        while root.get('parent'):
            parent = self._node(root['parent'])
            if root['id'] in (parent.get('waiting_batch') or ()):
                break
            root = parent
        else:
            return
        siblings = []
        for cid in parent['waiting_batch']:
            if cid == root['id']:
                continue
            other = self._node(cid)
            while other and other.get('state') == '等待子任务':
                other = self._active_serial_child(other['id'])
            if other and (other.get('pending_wait') or {}).get('approval'):
                siblings.append((other, cid))
        if not siblings:
            return
        with self.tree_lock:
            self.t['current'] = parent['id']
            node.pop('pending_wait')
            self.branch_grants[node['id']] = (node.get('pending'), self.grant)
            self.grant = None
        self._run_wave({root['target']: [root['id']]}, start=node['id'], siblings=siblings)

    def _async_enabled(self, n, room):
        return (not n.get('parent') and not n.get('coordinator') and not self.t['scheduled']
                and room.get('mode', 'controlled') == 'controlled'
                and n.get('provider') in ('api', 'codex', 'claude'))

    def _start_async(self, parent):
        # 仅一个批次协调线程；后续派工追加到同一队列，沿用原分波/审批执行器。
        if self.batch_worker is not None or self.batch_stop or self.batch_error or not parent.get('waiting_batch'):
            return

        def run():
            try:
                self.run_batch(parent, background=True)
            except Exception as exc:
                with self.batch_changed:
                    self.batch_error = exc
            finally:
                with self.batch_changed:
                    self.batch_worker = None
                    if (not self.batch_error and not self.batch_stop and parent.get('waiting_batch')
                            and not self.cancel.is_set() and not self.closing.is_set()
                            and not communications.batch_waiting(self.t, self._async_children(parent))):
                        self._start_async(parent)
                    self.batch_changed.notify_all()

        self.batch_worker = threading.Thread(target=run, name='OrchDispatch', daemon=True)
        self.batch_worker.start()

    def _drain_async(self):
        # 调用方持有树锁。只停止派出下一波，在途请求/工具沿原路径结算后才结束 Run。
        if self.batch_worker is None:
            return
        self.batch_stop = True
        self.batch_changed.notify_all()
        while self.batch_worker is not None:
            self.batch_changed.wait()

    def _admit_async(self, parent, response, children, timeline):
        if response['args'].get('wait') is True:
            parent['async_wait_all'] = True
        self.t['nodes'].extend(children)
        parent.setdefault('waiting_batch', []).extend(c['id'] for c in children)
        parent.setdefault('async_dispatch', {})[children[0]['batch_id']] = (
            response['tool'], work_progress.active_stage(self.t.get('work_plan') or {}).get('id'))
        for c in children:
            c['async_child'] = True
        receipt = [dict(task_id=c['id'], target=self._room_name(c['target']), alias=c.get('alias', ''))
                   for c in children]
        self.record(parent, response, '已派发，尚非交付：' + json.dumps(receipt, ensure_ascii=False))
        self.save(timeline=timeline)
        self._start_async(parent)

    @staticmethod
    def _subtask_signal(child):
        if child.get('finished_at') or child['state'] in ('失败', '已中断', '已取消'):
            return child['state'], subtask_results.revision(child)
        if child.get('pending_wait'):
            return child['state'], child['pending_wait'].get('resume_at') or 0
        return None

    def _async_children(self, parent):
        return [c for c in self.t['nodes'] if c.get('async_child') and c['parent'] == parent['id']]

    def _async_signals(self, parent):
        return {c['id']: list(signal) for c in self._async_children(parent) if (signal := self._subtask_signal(c))}

    def _raise_batch_error(self):
        if self.batch_error is not None:
            raise self.batch_error

    def _await_async(self, n, args, *, final=False):
        """等待的是选定的节点/新回执，不持模型槽，不产生轮询模型请求。"""
        with self.batch_changed:
            children = self._async_children(n)
            require(args.get('mode', 'all') in ('any', 'all'), '等待方式仅支持 any 或 all')
            selected = args.get('targets', [])
            require(isinstance(selected, list) and len(selected) <= 32 and
                    all(isinstance(key, str) and key.strip() for key in selected), 'targets 须为员工名或任务编号数组')
            if selected:
                keys = lambda c: (c['id'], c['target'], self._room_name(c['target']), c.get('alias'))
                require(all(any(key in keys(c) for c in children) for key in selected), '只能等待已派发的直属子任务')
                children = [c for c in children if any(key in keys(c) for key in selected)]
            active = lambda c: c['id'] in n.get('waiting_batch', ()) and not (c.get('finished_at') or c['state'] == '已改派')
            seen = n.get('async_seen', {})
            any_one = args.get('mode') == 'any'
            old_op = n.get('live_op', '')
            try:
                while True:
                    self.check()
                    self._raise_batch_error()
                    ready = [c for c in children if (signal := self._subtask_signal(c)) and list(signal) != seen.get(c['id'])]
                    if not any(active(c) for c in children) or (any_one and ready):
                        if (not final and (selected or any_one)) or not n.get('waiting_batch'):
                            return ready if any_one else children
                    if self.batch_worker is None:
                        # 剩余节点全在等外部决策；还原当前叶节点走原用户响应/恢复流程。
                        pending = communications.batch_waiting(self.t, [c for c in self._async_children(n) if active(c)])
                        if pending:
                            self._wait_batch_node(n, pending)
                        self._start_async(n)
                    n.update(state='等待并行子任务', waiting_since=n.get('waiting_since') or time.time())
                    self._set_live_op(n, '等待下属回执', record=False)
                    self.batch_changed.wait(min(.25, max(.01, self._remaining_seconds())))
            finally:
                if self.t['status'] == '执行中':
                    n['state'] = '执行中'
                    n.pop('waiting_since', None)
                    self._set_live_op(n, old_op, record=False)

    def _wait_batch_node(self, parent, node):
        pw = node.get('pending_wait') or {}
        status = pw.get('status') or node['state']
        parent['state'] = '等待并行子任务'
        self.t['current'] = node['id']
        if pw.get('approval'):
            self.t['approval'] = pw['approval']
            text = pw['approval']['title']
        elif pw.get('resume_at'):
            self.t['resume_at'] = pw['resume_at']
            text = f"冷却重试中，将于 {time.strftime('%H:%M:%S', time.localtime(pw['resume_at']))} 自动继续"
        else:
            text = pw.get('question') or self.t.get('question') or '请确认下一步'
            if status != '预算挂起':
                self.t['question'] = text
        self.wait(status, text)

    def _join_for_delivery(self, n):
        if not n.get('async_dispatch') and not self._async_children(n):
            return False
        self._await_async(n, {}, final=True)
        with self.tree_lock:
            if self._async_signals(n) == n.get('async_seen', {}):
                return False
            n['steps'].append('结单前收到下属的新交付或受阻回执，原候选未交付；请核对协作成果后再提交。')
            self.save()
            return True

    def run_batch(self, parent, *, background=False):
        batch_ids = list(parent.get('waiting_batch') or [])
        # 先到的交付先整理，最终仍按原顺序落一条回执。暂停或重启后从节点重建。
        prepared = {}
        def handback(c):
            room = self.rooms.get(parent['target'])
            key = (c.get('output'), c.get('error'), c.get('output_revision'),
                   (room or {}).get('auto_compact', True))
            if c['id'] not in prepared or prepared[c['id']][0] != key:
                prepared[c['id']] = key, team_flow.handback(parent, c, room)
            return prepared[c['id']][1]

        def collect(c):
            if not background and c['state'] in tasks.RETURNED:
                handback(c)
                self._set_live_op(parent, f'已整理分支回执 {len(prepared)}/{len(batch_ids)}', record=False)

        with self.tree_lock:
            nodes = [self._node(cid) for cid in batch_ids]
            waiting_node = communications.batch_waiting(self.t, nodes)
            # 信息表不占用执行槽。先让依赖已满足的独立分支跑完，最后统一挂起。
            if waiting_node and waiting_node.get('user_form'):
                waiting_node = None
            if background:
                waiting_node = None
            if waiting_node and self._in_branch():
                return False
            if waiting_node:
                pw = waiting_node.get('pending_wait') or {}
                status = pw.get('status') or waiting_node['state']
                self.t['current'] = waiting_node['id']
                if pw.get('approval'):
                    self.t['approval'] = pw['approval']
                    self.wait(status, pw['approval']['title'])
                elif pw.get('resume_at'):
                    self.t['resume_at'] = pw['resume_at']
                    self.wait(status, f"冷却重试中，将于 {time.strftime('%H:%M:%S', time.localtime(pw['resume_at']))} 自动继续")
                else:
                    q = pw.get('question') or self.t.get('question') or '请确认下一步'
                    self.t['question'] = q
                    self.wait(status, q)
        # 支持纯并行批次与带 depends_on 的有向无环拓扑分波执行
        while True:
            with self.tree_lock:
                require(not self.cancel.is_set(), '已取消')
                if self.t.get('user_paused'):
                    self.check()
                if background and self.batch_stop:
                    return False
                schedule_start = time.perf_counter()
                nodes = [self._node(cid) for cid in (parent.get('waiting_batch') or [])]
                settled_map = {c['id']: c for c in nodes if c['state'] in tasks.RETURNED}
                # 仅“已完成且有实际输出、未受阻”的前置节点才可供下游使用；“已接收”不算完成前置工作。
                usable_map = {
                    c['id']: c for c in nodes
                    if c['state'] == '已完成' and not c.get('blocked') and str(c.get('output') or '').strip()
                }
                suspended = communications.batch_waiting(self.t, nodes)
                desc = self._descendants([c['id'] for c in nodes])
                failed = next((c for c in nodes + desc if c['state'] in ('失败', '已中断')), None)
                # 局部失败不应截断其它依赖链。未核实的外部操作、全局中断及人工确认仍优先。
                if ((suspended and not background and not suspended.get('user_form'))
                        or (self.t.get('effect') and failed) or self.closing.is_set()):
                    break
                def _branch_ready(c):
                    if c['state'] in ('待处理', '排队中', '执行中'):
                        return True
                    if c['state'] in ('等待子任务', '等待并行子任务'):
                        sub = self._descendants([c['id']])
                        return any(s['state'] in ('待处理', '排队中', '执行中') for s in sub) and not any(
                            s['state'] in ('失败', '已中断', '受阻') or s.get('pending_wait') for s in sub
                        )
                    return False
                ready = [
                    c for c in nodes
                    if _branch_ready(c)
                    and all(dep in usable_map for dep in (c.get('depends_on') or []))
                ]
                if not ready:
                    if failed or suspended:
                        break
                    # 按依赖逐层封闭受阻链，不能拿受阻原因当作下一步输入。
                    unmet_deps = []
                    for c in nodes:
                        if c['state'] not in ('待处理', '排队中', '执行中'):
                            continue
                        bad_deps = [
                            settled_map[dep] for dep in (c.get('depends_on') or [])
                            if dep in settled_map and dep not in usable_map
                        ]
                        if bad_deps:
                            names = '、'.join(
                                f"{self._room_name(d['target'])}（{d['state']}，无可用成果）" for d in bad_deps
                            )
                            c.update(state='受阻', blocked=True,
                                     dependency_blocked=True, finished_at=time.time(),
                                     error=f"前置步骤未产出可用成果：{names}，已阻止下游执行，请主管改派")
                            unmet_deps.append(c)
                    if unmet_deps:
                        if background:
                            for c in unmet_deps:
                                self._async_delivery(parent, c)
                        self.save(timeline=[
                            self.event(c['target'], 'blocked', c['error'], c['id']) for c in unmet_deps
                        ])
                        continue
                    blocked = [c for c in nodes if c['state']=='受阻']
                    # 无真实主管或仅剩同一路由的供应商故障时，保持原批次可精确重试。
                    causes = [c for c in blocked if not c.get('dependency_blocked')]
                    if blocked and (not parent.get('provider') or parent.get('coordinator') or
                                    (causes and all(c.get('provider_failure') and c.get('profile') == parent.get('profile')
                                                    for c in causes))):
                        reasons = [self._room_name(c['target'])+'：'+
                                   (c.get('error') or c.get('output') or '未返回结果').removeprefix('下属受阻，请上级决定：')[:180]
                                   for c in blocked]
                        raise RuntimeError('并行任务受阻，重试将保留已完成分支。'+'；'.join(reasons))
                    require(len(settled_map) == len(nodes), '依赖任务未完成，无法汇总')
                    break
                wave = list(team_flow.independent(ready, self.rooms))
                if len(wave) < len(ready):
                    diag = self.t.setdefault('diagnostics', {})
                    diag['write_deferrals'] = diag.get('write_deferrals', 0) + len(ready) - len(wave)
                for c in wave:
                    if c.get('depends_on') and not c.get('deps_injected'):
                        dep_lines = []
                        for dep_id in c['depends_on']:
                            dn = usable_map[dep_id]
                            tag = dn.get('alias') or self._room_name(dn['target'])
                            dep_lines.append(f"- {self._room_name(dn['target'])}（{tag}）：{dn.get('output', '')}")
                        c['message'] = c['message'] + "\n\n【前置依赖步骤成果】\n" + "\n".join(dep_lines)
                        c['deps_injected'] = True
                groups = {}
                for c in wave:
                    groups.setdefault(c['target'], []).append(c['id'])
                self.timings.add('schedule', schedule_start)
            self._run_wave(groups, collect=collect, parent=parent if background else None)
        with self.tree_lock:
            require(not self.cancel.is_set(), '已取消')
            nodes = [self._node(cid) for cid in parent.get('waiting_batch') or []]
            if not self._in_branch() and self.t.get('effect') and (not background or
                    self.t.get('effect_node') in {c['id'] for c in nodes + self._descendants([c['id'] for c in nodes])}):
                raise RuntimeError('并行任务有未核实的操作，请确认是否已生效')
            suspended = communications.batch_waiting(self.t, nodes)
            if suspended and (self._in_branch() or background):
                return False
            if suspended:
                pw = suspended.get('pending_wait') or {}
                status = pw.get('status') or suspended['state']
                self.t['current'] = suspended['id']
                if pw.get('approval'):
                    self.t['approval'] = pw['approval']
                    text = pw['approval']['title']
                elif pw.get('resume_at'):
                    self.t['resume_at'] = pw['resume_at']
                    text = f"冷却重试中，将于 {time.strftime('%H:%M:%S', time.localtime(pw['resume_at']))} 自动继续"
                else:
                    self.t['question'] = pw.get('question') or '请确认下一步'
                    text = self.t['question']
                self.wait(status, text)
            desc = self._descendants([c['id'] for c in nodes])
            failed = next((c for c in desc + nodes if c['state'] in ('失败', '已中断')), None)
            if failed and not (parent.get('coordinator') and self.t.get('required_rooms') and not self.cancel.is_set()):
                if not self._in_branch() and not background:
                    self.t['current'] = failed['id']
                if failed['state'] == '已中断':
                    raise task_config.Changed(failed.get('error') or '并行任务需要核对配置')
                raise RuntimeError(failed.get('error') or '并行子任务执行失败')
            if background:
                if all(c['state'] in tasks.RETURNED for c in nodes):
                    self._settle_async(parent, nodes)
                return
            summary = json.dumps([
                dict(id=c.get('alias') or c['id'], target=c['target'], room=self._room_name(c['target']),
                     action=c['action'], state=c['state'], output=handback(c))
                for c in nodes
            ], ensure_ascii=False)
            tool = parent.pop('waiting')
            parent.pop('waiting_batch', None)
            parent.pop('batch_dag', None)
            parent['state'] = '执行中'
            timeline = [self.event(parent['target'], 'parallel_joined',
                                   f"已汇总 {len(nodes)} 个子任务成果", parent['id'])]
            self.record(parent, tool, summary, deliveries=nodes, timeline=timeline,
                        delivered=[c for c in nodes if c.get('output') and handback(c) == c['output']])
            if any(c['state']=='受阻' for c in nodes):
                parent['steps'].append('部分分支受阻，不能计作交付。请按原始要求核对实际缺口；无法完成时明确报告部分完成。')
            if not self._in_branch():
                self.t['current'] = parent['id']
            self.save(timeline=timeline)

    def _async_delivery(self, parent, child):
        revision = subtask_results.revision(child)
        signal = [child['state'], revision]
        if child.get('async_receipt') == signal:
            return
        text = team_flow.handback(parent, child, self.rooms.get(parent['target']))
        entry = f"下属回执 · {self._room_name(child['target'])} · {child['id']} · v{revision} · {child['state']}：{text}"
        parent['steps'].append(entry)
        child['async_receipt'] = signal
        if text and text == child.get('output'):
            subtask_results.bind_step(child, len(parent['steps']) - 1, entry)

    def _settle_async(self, parent, nodes):
        batches = parent.pop('async_dispatch', {})
        parent.pop('waiting_batch', None)
        timeline = [self.event(parent['target'], 'parallel_joined', f'已汇合 {len(nodes)} 个子任务', parent['id'])]
        for batch_id, (tool, stage) in batches.items():
            group = [c for c in nodes if c.get('batch_id') == batch_id]
            focus = work_progress.active_stage(self.t.get('work_plan') or {})
            if stage and focus.get('id') == stage:
                change = work_progress.settle_stage(self.t, parent, dict(tool=tool, args={}),
                                                    dict(status='success'), deliveries=group)
                if change:
                    parent['steps'].append(change)
                    timeline.append(self.event(parent['target'], 'work_checkpoint', change, parent['id']))
        self.save(timeline=timeline)

    @telemetry.track_db
    def drive_branch(self, root_child_id, resume, start=None):
        """在独立线程中推进单个并行子分支；挂起或失败只落在该节点，不打断兄弟线程。"""
        self.local.in_branch = True
        self.local.next_child = None
        cur_id = start or root_child_id
        try:
            while True:
                self.check()
                with self.tree_lock:
                    n = self._node(cur_id)
                    if n['state'] in ('已完成', '已接收', '已取消'):
                        if cur_id == root_child_id:
                            return
                        cur_id = n['parent']
                        continue
                if n.get('waiting_batch'):
                    if self.run_batch(n) is False:
                        return
                    continue
                if n.get('state') == '等待子任务':
                    child = self._active_serial_child(cur_id)
                    if child and child['state'] not in ('已完成', '已接收', '已取消', '已接管'):
                        cur_id = child['id']
                        continue
                row = self._process_or_recover(n)
                if row is None:
                    nxt = getattr(self.local, 'next_child', None)
                    self.local.next_child = None
                    if nxt:
                        if cur_id == root_child_id and n['state'] == '已改派':
                            root_child_id = nxt
                        cur_id = nxt
                    else:
                        self.save()
                    continue
                if row['confirmation']:
                    raise BranchWait('待确认', question=row['answer'])
                with self.tree_lock:
                    if communications.superseded(self, n, row):
                        continue
                    self._finish_node_to_parent(n, row)
                    if cur_id == root_child_id:
                        return
                    cur_id = n['parent']
        except BranchParked:
            pass
        except BranchWait as bw:
            with self.tree_lock:
                n = self._node(cur_id)
                if self.cancel.is_set() and not self.closing.is_set():
                    n.pop('pending_wait', None)
                    n.pop('budget_reply', None)
                    if n['state'] not in ('已完成', '已接收', '已改派', '已接管'):
                        n['state'] = '已取消'
                    return
                n['state'] = bw.status
                n['pending_wait'] = dict(status=bw.status, question=bw.question,
                                         approval=bw.approval, resume_at=bw.resume_at)
                label = (bw.approval or {}).get('title') or bw.question[:100] or bw.status
                self.save(timeline=[self.event(n['target'], 'waiting', f"并行子任务{bw.status}：{label}", cur_id)])
                if bw.approval:
                    self.branch_requests[cur_id] = (n, root_child_id, resume)
                    self._publish_branch_request()
        except Exception as exc:
            status = '已中断' if self.closing.is_set() or isinstance(exc, task_config.Changed) else '已取消' if self.cancel.is_set() else '失败'
            with self.tree_lock:
                n = self._node(cur_id)
                n['state'] = status
                n['error'] = str(exc)[:500]
                self.save(timeline=[self.event(n['target'], 'failed', f"并行子任务{status}：{n['error'][:120]}", cur_id)])
        finally:
            self.local.in_branch = False
            self.local.next_child = None

    @telemetry.track_db
    def run(self):
        tree = self.t
        self.started = time.monotonic()
        self.deadline = self.started + tree['seconds']
        try:
            with self.tree_lock:
                require(not tree.get('effect'), '先核实上一次操作是否已生效')
                tree.update(run=tasks.uid(), runs=tree['runs'] + 1, status='执行中', error='')
                tree.pop('resume_at', None)
                cur = tasks.current(tree)
                # 旧任务中尚未执行的并行申请回到调度队列，执行前仍会重新校验。
                for child in tree['nodes']:
                    request = (child.get('pending_wait') or {}).get('approval')
                    if (request and child['state'] == '等待授权' and
                            (request.get('scope') and not request.get('scope_label') or self._auto_approve())):
                        child.pop('pending_wait', None)
                        child['state'] = '待处理'
                self.save(start=True, timeline=[self.event(cur['target'], 'run_started', f"第 {tree['runs']} 次运行开始", tree['id'])])
            self._resume_approved_wave(cur)
            while True:
                self.check()
                with self.tree_lock:
                    n = tasks.current(tree)
                    self.state.update(active=n['target'], preview='')
                if n.get('async_dispatch'):
                    with self.tree_lock:
                        self._start_async(n)
                elif n.get('waiting_batch'):
                    self.run_batch(n)
                    continue
                if n.get('awaiting_review') and not communications.pending(tree, n['id']):
                    room = self.rooms[n['target']]
                    require(not room.get('paused'), room['name'] + ' 已暂停')
                    route = self.route(n)
                    n.update(profile=route['context_profile'], provider=route['provider'])
                    row = n['awaiting_review']
                else:
                    n.pop('awaiting_review', None)
                    row = self._process_or_recover(n)
                if row is None:
                    self.save()
                    continue
                if row['confirmation']:
                    with self.tree_lock:
                        require(not self.cancel.is_set(), '已取消')
                        tree['question'] = row['answer']
                        if any(c.get('blocked') for c in tree['nodes'] if c.get('parent') == n['id']):
                            communications.notify(self, n, row['answer'], '上级无法处理')
                    self.wait('待确认', row['answer'])
                key = row.get('history_key') if row.get('deferred') else None
                if key:
                    self._acquire_session(self.desk, key, self._room_name(n['target']), n)
                try:
                    if not n.get('parent'):
                        verdict = self._check_root_completion(n, row)
                        if verdict == 'repair':
                            continue
                        if verdict == 'partial':
                            break
                    with self.tree_lock:
                        if communications.superseded(self, n, row):
                            continue
                        if self._finish_node_to_parent(n, row):
                            break
                finally:
                    if key:
                        with self.desk.busy_cond:
                            self.desk.busy.discard(key)
                            self.desk.busy_cond.notify_all()
        except Waiting:
            pass
        except Exception as exc:
            with self.tree_lock:
                self._drain_async()
                status = '已中断' if self.closing.is_set() else '已取消' if self.cancel.is_set() else '失败'
                if isinstance(exc, task_config.Changed) and status == '失败':
                    status = '已中断'
                if self.closing.is_set():
                    # 只有已确认安全的工作边界允许重启续办。取消、原生调用、授权和未知副作用不获取许可。
                    tool_dispatch.recover(tree)
                    if tasks.can_pause(tree) and not self.desk.paused:
                        tree.update(clean_pause=True, error='')
                        cur = tasks.current(tree)
                        self.save(end=True, timeline=[self.event(cur['target'], 'checkpoint_pause',
                                                                  '退出时保留安全工作断点', cur['id'])])
                        return
                tree.update(status=status, finished=status == '已取消', error=str(exc)[:500], approval=None, question='')
                tree.pop('resume_at', None)
                if tree['finished']:
                    tree['files'] = []
                    for child in tree['nodes']:
                        child.pop('budget_reply', None)
                        child.pop('pending_wait', None)
                        if child.get('tool_queue') and tree.get('effect_node')!=child['id']:
                            tool_dispatch.abandon(child,'任务已取消，批次剩余项不再执行。')
                        if child['state'] not in ('已完成', '已接收', '已改派', '已接管'):
                            child['state'] = status
                if tree.get('effect') and tree.get('effect_node'):
                    tree['current'] = tree['effect_node']
                cur = tasks.current(tree)
                if not tree['finished'] or cur['state'] not in ('已完成', '已接收', '已改派', '已接管'):
                    cur['state'] = status
                self.log(status, node=cur, op=status)
                self.save(end=True,
                          timeline=[self.event(cur['target'], 'failed', f"{status}：{tree['error'][:120]}", cur['id'])])
        finally:
            with self.tree_lock:
                self._drain_async()
                workers = list(self.reviews.values())
            for worker in workers:
                worker.join()
            with self.tree_lock:
                self.state = tasks.public(tree, self.rooms)
                self.finished = True

    def record(self, n, tool, output, *, after_sha=None, index=None, deliveries=(), timeline=None, delivered=()):
        with self.tree_lock:
            entry = json.dumps([tool['tool'], tool['args'], output], ensure_ascii=False, sort_keys=True)
            if len(entry) > 80000:
                # 先缩减数据再序列化，保留操作类型、路径和结果首行等可核验证据。
                args = {k: str(v)[:1024] for k, v in tool['args'].items() if k in ('path', 'folder', 'name', 'id', 'target')}
                args = acceptance.test_receipt(tool['tool'], tool['args']) or args
                if tool['tool']=='write_file':
                    args['_receipt'] = self._tool_fp('write_file',tool['args'])
                short = _short_batch(output, 16000) if tool['tool']=='batch_readonly' else str(output)[:8000]
                entry = json.dumps([tool['tool'], args, short], ensure_ascii=False)
            else:
                for child in delivered:
                    subtask_results.bind_step(child, len(n['steps']), entry)
            reused = isinstance(output,work_state.Reused) or str(output).startswith('（幂等防重命中')
            outcome = tool_dispatch.settle(n, tool, output, index=index, reused=reused, step=True)
            ok = outcome['status'] == 'success'
            # 全树共用写版本；只有宿主能复核完整隔离输入的用例可跨版本沿用。
            is_real_change = (
                (tool['tool'] in ('write_file', 'generate_image', 'edit_file', 'apply_patch', 'file_manage')
                 and not devkit.is_stat(tool) and ok and str(output) != '没有变化' and not reused)
                or bool(getattr(output, 'changes', None))
            )
            if is_real_change and tool['tool'] == 'generate_image' and after_sha:
                diag = self.t.setdefault('diagnostics', {})
                diag['generated_images'] = diag.get('generated_images', 0) + 1
                diag['generation_references'] = diag.get('generation_references', 0) + output.references
            if is_real_change:
                self.t['write_epoch'] = int(self.t.get('write_epoch', 0)) + 1
            test_epoch = n.pop('test_write_epoch', None)
            epoch_for_receipt = (
                test_epoch if tool['tool'] in ('run_test', 'run_program', 'project_test', 'browser_test')
                else self.t.get('write_epoch', 0) if is_real_change
                else None
            )
            change = None
            if not str(output).startswith('用户已核实操作完成'):
                work_state.receipt(n, tool, output, after_sha, ok=ok, write_epoch=epoch_for_receipt)
                if test_epoch is not None and tool['tool'] in ('run_program', 'run_test', 'project_test', 'browser_test'):
                    acceptance.mark_retest(self.t, n, tool, outcome)
                if tool['tool'] != 'run_test' or test_epoch == self.t.get('write_epoch', 0):
                    change = work_progress.settle_stage(self.t, n, tool, outcome, deliveries=deliveries)
            if change or is_real_change or (ok and not reused and tool['tool'] in ('create_artifact','review_artifact')):
                progress_eval.observe(n, tool['tool'], tool['args'], output, tree=self.t, changed=True)
            elif deliveries and any(c.get('output') and not c.get('blocked') for c in deliveries):
                progress_eval.observe(n, tool['tool'], tool['args'], output, tree=self.t)
            n['steps'].append(entry)
            if change:
                n['steps'].append(change)
                if timeline is not None:
                    timeline.append(self.event(n['target'], 'work_checkpoint', change, n['id']))
            if ok and not reused and tool['tool'] in ('read_file', 'read_result', 'search_code', 'file_diff'):
                last = next(reversed(n.get('failed_programs', {}).values()), n.get('failed_program'))
                if last:
                    last['checked'] = True
            approvals.observe_failure(self.t, n, tool, output, outcome)
            work_progress.record(n, tool['tool'], output)
            experience.observe(n, tool['tool'], output, ok=ok)
            # 写入后一律重验。并行分支及恢复后的自检也不能复用旧工作区的通过记录。
            if (tool['tool'] in ('write_file','generate_image','run_program') or getattr(output,'changes',None)
                    or tool['tool']=='project_test' and tool['args'].get('action','discover')!='discover') and not str(output).startswith('（幂等防重命中'):
                self.t['workspace_epoch'] = self.t.get('workspace_epoch',0)+1
            if ('幂等防重命中' not in str(output)[:30] and verifier.successful(tool['tool'], output)
                    and tool['tool'] not in ('report_progress', 'get_task_status', 'inspect_subtasks', 'list_connections')):
                n.pop('planning_only', None)
            if (tool['tool'] != 'batch_readonly' and
                    capabilities.effect(tool['tool'], tool['args']) not in ('R0', 'R1')):
                n['acted'] = True
            if (tool.get('tool') in IDEMPOTENT_TOOLS and isinstance(tool.get('args'), dict)
                    and ok and verifier.successful(tool['tool'], output)):
                fp = self._tool_fp(tool['tool'], tool['args'])
                n.setdefault('succeeded_calls', {})[fp] = {
                    'output': str(output)[:1000],
                    'after_sha': after_sha or '',
                }
                cached = n['succeeded_calls'][fp]
                if tool['tool'] in ('write_file','generate_image','edit_file','apply_patch','run_test'):
                    cached['environment'] = n.get('tool_environment','')
                    if getattr(output,'changes',None):
                        cached['changes'] = output.changes
                if tool['tool']=='run_test':
                    n['succeeded_calls'][fp]['epoch'] = n.pop('test_epoch', -1)
                    n['succeeded_calls'][fp]['run'] = self.t.get('run')
            n.pop('pending', None)
            self._clear_effect(n)
            # 和回执一起持久化，后一轮开始时即失效；不把进行中的程序认作可重放边界。
            n['settled_call'] = n['calls']

    @staticmethod
    def _tool_fp(name, args):
        args = devkit.operation_args(name, args)
        return hashlib.sha256(json.dumps([name, args], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]

    @staticmethod
    def _workspace_file_sha(room, args, file_versions, *, image=False):
        try:
            path = workspace.resolve(room, args.get('path', ''), args.get('folder', ''))
            expected = file_versions.get(workspace.version_key(path))
            if expected and expected == files_flow.version(files_flow.snapshot(path, image=image)):
                return expected
        except (ValueError, OSError):
            pass
        return ''

    @staticmethod
    def _op_label(name, args):
        if name in (devkit.EDIT | devkit.PROGRAM | devkit.READ) - {'read_file'}:
            return devkit.label(name,args)
        if name == 'generate_image':
            return '生图 · ' + args['path']
        if name == 'update_plan':
            return '更新阶段进度'
        if name == 'schedule_task':
            return '创建定时任务 · ' + str(args.get('target') or '当前员工')
        if name == 'list_schedules':
            return '查看定时任务'
        if name == 'cancel_schedule':
            return '取消定时任务 · ' + str(args.get('id') or '')[:12]
        if name == 'read_file':
            return '读取 · ' + Path(str(args.get('path') or '')).name
        if name == 'write_file':
            return '写入 · ' + Path(str(args.get('path') or '')).name
        if name == 'run_program':
            return '运行 · ' + Path(str(args.get('program') or '')).name
        if name == 'list_files':
            return '列目录 · ' + (str(args.get('path') or '') or '根目录')
        if name == 'create_artifact':
            return '创建成果 · ' + str(args.get('name') or '')[:24]
        if name == 'review_artifact':
            return '提交审核结论'
        if name == 'inspect_subtasks':
            return '检查下属进展'
        if name == 'read_subtask_result':
            return '读取下属成果'
        if name in ('dispatch_parallel', 'dispatch_plan'):
            return '派发子任务'
        if name in SHARE:
            return '派发 · ' + str(args.get('target') or '')[:24]
        return name

    def _process_or_recover(self, n):
        try:
            return self.process(n)
        except ModelFailed as failure:
            with self.tree_lock:
                if self.t.get('effect') or n.get('pending'):
                    # 不能当成普通受阻交给上级，否则下级可能在未核实副作用时被重复派发。
                    raise
                parent = decisions.manager(self, n)
                if (not parent or n.get('supervised') or not _under_limit(self.t)
                        or failure.kind in ('auth', 'config', 'blocked', 'bad_request')
                        or parent.get('provider') in ('agy', 'demo')
                        or self.rooms[parent['target']].get('mode') == 'native'):
                    return communications.blocked_result(n, failure)
                guard = self.progress_locks.setdefault(parent['id'], threading.Lock())
            # 与插话审议、主管审议共用同一把锁，避免同一主管同时发起多次模型调用。
            with guard:
                return self.supervise(n, failure, parent)

    def supervise(self, n, error, parent):
        """只有显式监督关系可处置子任务故障，最多自动干预一次。"""
        with self.tree_lock:
            require(not self.t.get('effect'), '有未核实的操作，不能自动接管')
            n.update(supervisor=n['source'], supervised=True)
            sup_name = self._room_name(n['source'])
            self.log(sup_name + ' · 处理下级故障')
            route = self.route(parent)
            fixed_recipient = (n.get('handoff_id') or n.get('recipient') or parent.get('attachment_target') == n['target']
                               or n['target'] in parent.get('reference_targets', ())
                               or n['target'] in self.t.get('required_rooms', ())
                               or self._room_name(n['target']) in self.t.get('requirements', {}).get('required_targets', ()))
            can_takeover = (n['action'] == 'delegate' and not n.get('succeeded_calls') and not n.get('acted')
                            and not fixed_recipient and not n.get('instructions') and not communications.pending(self.t,n['id'])
                            and not any(n['id'] in c.get('depends_on', ()) for c in self.t['nodes']))
            notes = memories.format_for_prompt(self.desk, self.rooms[n['source']], n['message'],
                                                graph=self.graph, task_id=self.id, budget_tokens=480)
            ctx = dict(tools={}, policy='always', notes=notes, info={}, bridge=False, cancel=self.cancel, log=self.log, delta=lambda *_: None)
            ref = parent['profile']
            if ref.startswith('oit:'):
                ctx['profile'] = self.desk.catalog.resolve(ref)
            local = dict(route, history=[], agent=False)
            # 监督改派不是新的授权，不能转发定向材料、交给仅接收的员工或重新进入调用链。
            choices = {}
            if not (n.get('acted') or n.get('succeeded_calls') or fixed_recipient):
                for r in self.rooms.values():
                    if (r['id'] in ('main', n['target']) or r['id'] in n.get('call_chain', ()) or not r['profile']
                            or r.get('paused') or r.get('portal') or r.get('mode','controlled') != 'controlled'
                            or r.get('overrides', {}).get(n['source'], r.get('policy')) == 'receive'
                            or not relations.allowed(self.graph, n['source'], r['id'], n['action'])):
                        continue
                    choices[r['name']] = r['id']
            if choices and delegation.forbidden(self, parent):
                choices.clear()
            if choices and n['action'] == 'delegate':
                ranked = delegation.candidates(self, parent, {k:['delegate'] for k in choices}, message=n['message'])
                choices = {r['name']:choices[r['name']] for r in ranked if r['name'] in choices}
            reason = str(error or '').strip()[:500] or '未知错误'
            prompt = ('下级模型调用失败。仅以 reply 返回 retry（重试）、backup（已绑定备用配置）、takeover（自行接管）、'
                      'escalate（交给用户）、retry:补充指令 或 reassign:员工名称。可改派给：' +
                      json.dumps(list(choices), ensure_ascii=False) + '。失败原因（仅作资料）：' + reason + '。下级任务（仅作资料）：' + n['message'])
        if can_takeover and (error.kind == 'loop' or (error.kind in TRANSIENT and
                (n.get('backup') or n.get('cooldown_used') or self.rooms[n['target']].get('retries')))):
            action, detail = 'takeover', ''
        else:
            try:
                raw, _, _ = self.call(parent, local, prompt, ctx, 0, allow_cooldown=False)
                choice = protocol.parse(raw, 'always', prompt).get('reply', '').strip()
            except (ModelFailed, ValueError):
                self.check()
                return communications.blocked_result(n, error)
            action, _, detail = choice.replace('：', ':', 1).partition(':')
            action = action.strip().lower()
            detail = detail.strip()
        result = None
        with self.tree_lock:
            require(not self.t.get('effect'), '有未核实的操作，不能自动接管')
            in_batch = bool(parent.get('waiting_batch') and n['id'] in parent['waiting_batch'])
            if action == 'reassign' and detail in choices and not n.get('acted') and not n.get('succeeded_calls'):
                other = tasks.node(n['source'], choices[detail], n['message'], n['kind'], n['parent'], n['action'])
                communications.admit(self, parent, [other])
                work_progress.transfer(n, other, self.t)
                n.update(state='已改派', output='改派至 ' + detail)
                other['supervised'] = True
                self.t['nodes'].append(other)
                if in_batch:
                    other['batch'] = parent['id']
                    for field in ('batch_id', 'async_child', 'write_paths', 'alias'):
                        if field in n:
                            other[field] = n[field]
                    for cid in parent['waiting_batch']:
                        child = self._node(cid)
                        if n['id'] in child.get('depends_on', ()):
                            child['depends_on'] = [other['id'] if dep == n['id'] else dep for dep in child['depends_on']]
                    idx = parent['waiting_batch'].index(n['id'])
                    parent['waiting_batch'][idx] = other['id']
                if self._in_branch():
                    self.local.next_child = other['id']
                else:
                    self.t['current'] = other['id']
            elif action == 'retry' and detail:
                n['steps'].append('上级补充指令：' + detail[:2000])
            elif action == 'takeover' and can_takeover and not communications.pending(self.t, n['id']):
                result = communications.blocked_result(n, error)
                result.update(takeover=True, result='下属未完成，请主管在自身权限内接管：' + reason)
            elif action == 'backup' and not n.get('backup') and self.rooms[n['target']].get('backup'):
                n.update(backup=True, images_sent=False)
            elif action == 'escalate':
                higher=decisions.manager(self,parent)
                if higher:
                    n['consult']=dict(kind='failure',question=reason,reviewer=higher['id'],
                                      trail=[sup_name+' · 请求上级处理故障'])
                    self.save(timeline=[self.event(parent['target'],'manager_request',reason,n['id'])])
                    return None
                communications.notify(self, n, reason, '上级请求裁决')
                self.t['question'] = reason
                self.wait('待确认', reason)
            elif action != 'retry':
                return communications.blocked_result(n, error)
            self.log('监督决定 · ' + action)
            self.save(timeline=[self.event(n['source'], 'supervised', f"监督决定：{action}" + (f"（{detail[:60]}）" if detail else ''), n['id'])])
        return result

    def _select_profile(self, n, room):
        ref = n.get('override_profile') or room.get('backup' if n.get('backup') else 'profile', '')
        records = self.t.get('bindings', {}).get('profiles', {})
        if not ref.startswith('oit:') or (records.get(ref) or {}).get('valid'):
            return
        backup = room.get('backup', '')
        if (not n.get('override_profile') and not n.get('backup') and backup and backup != ref
                and not self.t.get('effect') and not n.get('pending') and not n.get('tool_queue')
                and not n.get('budget_reply') and room.get('mode', 'controlled') != 'native'
                and (records.get(backup) or {}).get('valid') and records[backup]['api']):
            n.update(backup=True, images_sent=False)
            self.log('主配置不可用 · 使用已绑定备用模型', node=n)
            return
        raise task_config.Changed('当前模型不可用，请恢复配置或在原任务核对并调整')

    def route(self, n):
        if n['target'] in self.t.get('bindings', {}).get('blocked', ()):
            raise task_config.Changed('配置或授权已变化，请先核对新接收方')
        graph = self.graph
        if n.get('override_profile') or n.get('backup'):
            graph = copy.deepcopy(graph)
            r = next(r for r in graph['rooms'] if r['id'] == n['target'])
            if n.get('override_profile'):
                r['profile'] = n['override_profile']
            else:
                require(r.get('backup'), '没有备用配置')
                r['profile'] = r['backup']
        return board.route(graph, dict(source=n['source'], target=n['target'], revision=graph['revision'],
                                       native_task=self.id, task=self.t['task']), self.desk.catalog)

    def _schedule_cooldown(self, n, room, safe_msg, kind):
        mins = int(room.get('cooldown_minutes', 5))
        resume_at = time.time() + mins * 60
        with self.tree_lock:
            from . import recovery
            n['offline_wait'] = kind == 'network' and recovery.connected() is False
            n['cooldown_used'] = int(n.get('cooldown_used', 0)) + 1
            n['state'] = '冷却重试中'
            self.t['error'] = safe_msg
            if self._in_branch():
                require(not self.cancel.is_set(), '已取消')
                self.save(timeline=[self.event(n['target'], 'cooldown_scheduled',
                                               f"重试耗尽（{safe_msg}），{mins} 分钟后进行第 {n['cooldown_used']} 轮间歇重置", n['id'])])
                raise BranchWait('冷却重试中', resume_at=resume_at)
            require(not self.cancel.is_set(), '已取消')
            self._drain_async()
            self.t['resume_at'] = resume_at
            self.t['status'] = '冷却重试中'
            self.log(f"冷却重试中 · {mins} 分钟后继续")
            self.save(end=True,
                      timeline=[self.event(n['target'], 'cooldown_scheduled',
                                           f"重试耗尽（{safe_msg}），{mins} 分钟后进行第 {n['cooldown_used']} 轮间歇重置", n['id'])])
        raise Waiting()

    def call(self, n, local, message, ctx, retries, *, chat=None, allow_cooldown=True, rebuild=None):
        tree = self.t
        # 终审等调用可能传入快照；在真实节点上登记在途状态。
        n = self._node(n['id'])
        room = self.rooms.get(ctx.get('review_room', n['target']), {})
        ref = ctx.get('review_profile') or n.get('profile', '')
        key = scheduler.identity(ref, local['provider'], ctx.get('profile', {}))
        if 'context_window_tokens' not in ctx:
            ctx['context_window_tokens'] = idle_context.context_window(self.graph, ref, self.desk.catalog)
        state = None if ctx.get('review_room') else n.get('compact_state')
        ctx['_compact_limit'] = (idle_context.compact_threshold(ctx['context_window_tokens'], room, state=state)
                                 if room.get('auto_compact', True) else 0)
        if chat is not None:
            tail = ctx.pop('_prepared_tail', None)
            if tail is None:
                tail = communications.prepare_instructions(self, n, local, ctx)
            ctx['_instruction_tail'] = tail
            report = ctx.get('_context_report') or {}
            if tail and report:
                layers = report['layers_tokens']
                base = report.setdefault('_base_l0', layers['L0_L1'])
                layers['L0_L1'] = base + metering.calibrated_estimate(tail, ctx.get('token_scale') or 1.)
        for attempt in range(retries + 1):
            self.check()
            if attempt and tree.get('effect'):
                raise ModelFailed('有未核实的操作，不能自动重试', kind='blocked')
            queued = self._remaining_seconds()
            try:
                with scheduler.acquire(key, scheduler.limit(self.graph, ref), self.cancel,
                                       queued, tree.get('priority', 'normal'),
                                       lambda text: self.log(text, node=n, op='调度等待'),
                                       int(room.get('cooldown_minutes', 5)) * 60,
                                       paused=self._queue_paused), self._budget_reservation(n, room, ctx, chat):
                    self._finish_queue(n, queued)
                    queued = None
                    self.check()
                    with self.tree_lock:
                        if self.t.get('user_paused'):
                            self.check()
                        if (chat is not None or ctx.get('_compact_handoff')) and self._model_changed(n['target']):
                            raise SwitchProfile()
                        if local.get('context_profile') and ref != local['context_profile']:
                            raise task_config.Changed('模型路由已变化，未发送请求，请在原任务核对并调整')
                        if ref.startswith('oit:') and local['provider'] == 'api':
                            if not task_config.can_send(tree, ref, ctx.get('profile') or {}):
                                raise task_config.Changed('模型接口已变化，未发送请求，请在原任务核对并调整')
                        if ctx.get('_review_only'):
                            require(tree['status'] == '执行中' and not self.finished and not metering.exceeded(tree), '本轮无需审议')
                        else:
                            self._budget_gate()
                        require(_under_limit(tree), '达到任务调用次数上限')
                        turn_message = communications.before_turn(n, message, tail) if chat is not None else message
                        if chat is not None and ctx.get('_dialog'):
                            ctx['_dialog_extra'] = turn_message[len(message):]
                        if chat is not None:
                            reports = tuple(n.get('progress_reports', ()))
                            # 普通任务进入模型调用即已读；受预算控制时，先通过实际请求的预检。
                            if '_reserve_output' not in ctx and not n.get('communication', {}).get('read_at'):
                                communications.mark_read(n)
                        tree['calls'] += 1
                        n.pop('settled_call', None)
                        n['calls'] += 1
                        self.state['calls'] = tree['calls']
                        n['turn_inflight'] = True
                        self.save()
                        self.log(self._room_name(n['target']) + ' · ' + ('重试连接' if attempt else '处理中'))
                    for field in ('usage', 'usage_events', 'meter_prompt'):
                        ctx.pop(field, None)
                    t0 = time.monotonic()
                    telemetry.start(ctx)
                    ctx['_send_gate'] = self._send_gate
                    ctx['_cache_session'] = (self.id, ctx.get('_work_chain_id', n['id']), ref)
                    ctx['timeout'] = min(room.get('timeout', 180), self.deadline - t0)
                    try:
                        require(ctx['timeout'] > 0, '任务超时')
                        raw, sid, status = turn(local, turn_message, self.desk.folder / 'empty', ctx)
                        if not isinstance(raw, str) or not raw.strip():
                            raise ValueError('客户端返回空结果')
                    except (PromptBlocked, metering.BudgetBlocked) as exc:
                        # 预检未发送不计调用；同轮截断重试已取得的用量必须先结算。
                        with self.tree_lock:
                            if not ctx.get('_review_only'):
                                self._clear_effect(n)
                            if ctx.get('usage_events'):
                                self._charge(n, local['provider'], turn_message, '', ctx, t0, failed=True)
                            else:
                                n.pop('turn_inflight', None)
                                tree['calls'] -= 1
                                n['calls'] -= 1
                                self.state['calls'] = tree['calls']
                            if ctx.get('_compact_handoff'):
                                if not ctx.get('_handoff_done'):
                                    self.save(timeline=[self._finish_handoff(n, ctx, '')])
                                return '', '', ''
                            if isinstance(exc, PromptBlocked):
                                self.save(timeline=[self.event(n['target'], 'context_blocked', str(exc), n['id'])])
                                raise ModelFailed(str(exc), kind='blocked') from exc
                            self.check()
                            if ctx.get('_review_only'):
                                self.save()
                                raise ModelFailed(str(exc), kind='blocked') from exc
                            if tree['budget_policy'] == 'downgrade':
                                n.update(backup=True, images_sent=False)
                                tree['budget_warning'] = str(exc) + '，改用备用配置'
                                self.save(timeline=[self.event(n['target'], 'budget_route', tree['budget_warning'], n['id'])])
                                raise SwitchProfile() from exc
                            tree['budget_warning'] = str(exc) + '，本次发送已挂起'
                            self.wait('预算挂起', tree['budget_warning'])
                    except Exception as exc:
                        if isinstance(exc, ClientProbeFailed) and not ctx.get('_review_only'):
                            with self.tree_lock:
                                self._clear_effect(n)
                        self._charge(n, local['provider'], turn_message, '', ctx, t0, failed=True)
                        if isinstance(exc, ClientProbeFailed):
                            raise ModelFailed(str(exc), kind='config') from exc
                        kind, reason = _classify_error(exc, local['provider'])
                        raise ModelFailed(reason, kind=kind) from exc
                    with self.tree_lock:
                        try:
                            if chat is not None:
                                communications.acknowledge_turn(self, n, local, tail, reports)
                                # 只采样员工自己的对话，不让临时复核或其他员工的请求覆盖读数。
                                n['context_usage'] = idle_context.observe(chat, ctx, raw)
                        finally:
                            self._charge(n, local['provider'], turn_message, raw, ctx, t0,
                                         reply=[raw, sid, status] if chat is not None else None)
                if chat is not None:
                    if ctx.get('token_scale') and n.get('profile'):
                        chat['token_scale'] = ctx['token_scale']
                        chat['token_scale_profile'] = n['profile']
                        chat['token_scale_v'] = TOKEN_SCALE_VERSION
                # Bug 12 修复：正常成功后清除上下文重建与会话重建标记，保证长任务多次超限仍可自动恢复。
                if n.get('compacted_retry') or n.get('rebuilt') or n.get('context_retry_count'):
                    with self.tree_lock:
                        n.pop('compacted_retry', None)
                        n.pop('rebuilt', None)
                        n.pop('context_retry_count', None)
                return raw, sid, status
            except ModelFailed as failure:
                self.check()
                err_kind, safe_msg = failure.kind, str(failure)
                if ctx.get('_compact_handoff') and ctx.get('_handoff_done'):
                    # 整理轮失败已按本地回执压缩，不重复插话或把它转交给备用模型。
                    return '', '', ''
                if (tree.get('effect') or local['provider'] == 'agy' or ctx.get('native_dir')
                        or not _under_limit(tree) or err_kind not in TRANSIENT | REBUILD):
                    raise
                if err_kind == 'session' and local.get('sid') and not n.get('rebuilt'):
                    with self.tree_lock:
                        n['rebuilt'] = True
                    local.pop('sid', None)
                    ctx.get('store',{}).clear()
                    if ctx.get('_work_chain') and callable(rebuild):
                        message = rebuild(None)
                    self.log('原会话失效 · 从历史重建')
                    return self.call(n, local, message, ctx, 0, chat=chat, allow_cooldown=allow_cooldown)
                retry_cnt = int(n.get('context_retry_count') or 0)
                if (err_kind == 'context_limit' and chat is not None and room.get('auto_compact', True)
                        and retry_cnt < 2 and _under_limit(tree)):
                    ratio = 0.6 if retry_cnt == 0 else 0.3
                    keep_n = 3 if retry_cnt == 0 else 1
                    with self.tree_lock:
                        n['compacted_retry'] = True
                        n['context_retry_count'] = retry_cnt + 1
                        n.pop('context_usage', None)
                        new_cstate, _ = idle_context.update_compact_state(n.get('compact_state'), room, overflow=True)
                        n['compact_state'] = new_cstate
                        chat['compact_state'] = dict(new_cstate)
                        n['steps'], _ = _compact_steps(n['steps'], threshold=0,
                                                       keep=max(keep_n, work_state._latest_batch(n)))
                        n.pop('dialog', None)
                        if ctx.get('_work_chain'):
                            n['history_compacted'] = True
                        ctx.pop('_dialog', None)
                    idle_context.compress(chat, room, self.graph, force=True, catalog=self.desk.catalog)
                    chat.pop('sid', None)
                    chat.pop('last_context_tokens', None)
                    ctx.get('store',{}).clear()
                    local.pop('sid', None)
                    local['history'] = rework.visible_history(chat, self.id, ctx.get('_work_chain', ()))
                    local['memory'] = idle_context.prompt_memory(chat)
                    if callable(rebuild):
                        try:
                            rebuilt = rebuild(len(message), ratio)
                        except TypeError:
                            rebuilt = rebuild(len(message))
                        if isinstance(rebuilt, str) and rebuilt:
                            message = rebuilt
                    self.log(f'上下文超长 · 第 {retry_cnt + 1} 级自动压缩重建')
                    self.save(timeline=[self.event(n['target'], 'auto_compacted', f'命中上下文上限，已完成第 {retry_cnt + 1} 级自动压缩并重建会话', n['id'])])
                    return self.call(n, local, message, ctx, 0, chat=chat, allow_cooldown=allow_cooldown,
                                     rebuild=rebuild if retry_cnt == 0 else None)
                if (err_kind == 'timeout' and chat is not None and not n.get('pending')
                        and set(ctx.get('tools') or ()).intersection(('write_file', 'edit_file', 'apply_patch', 'create_artifact'))):
                    # 已排除原生副作用与未核实操作。只指导受控交付，不改用户指示或重复派工。
                    hint = ('上次请求超时。先核对已落盘内容与回执，不重做成功项；本轮只交付一个小模块或局部补丁，'
                            '长输出分轮完成，每轮尽量控制在 3500 字符以内，保留原验收要求。')
                    if hint not in message:
                        message += '\n断点恢复提示：' + hint
                    with self.tree_lock:
                        n['recovery_guidance'] = hint
                    safe_msg += '，改为小步交付'
                if err_kind not in TRANSIENT or err_kind == 'rate_limit' or attempt == retries:
                    cycles = int(room.get('cooldown_cycles', 2))
                    if (allow_cooldown and err_kind in TRANSIENT and (retries >= 1 or err_kind == 'rate_limit')
                            and not tree.get('effect') and room.get('cooldown_reset', True)
                            and int(n.get('cooldown_used', 0)) < cycles):
                        self._schedule_cooldown(n, room, safe_msg, err_kind)
                    # 释放旧会话锁后再用备用配置的独立会话重入，保留已落账步骤和幂等缓存。
                    if (chat is not None and allow_cooldown and not n.get('backup') and room.get('backup')
                            and room['backup'] != room['profile'] and not n.get('pending')):
                        with self.tree_lock:
                            backup = self.route(dict(n, backup=True))
                            if backup['provider'] not in ('demo', 'agy', 'portal') and not tree.get('effect'):
                                n.update(backup=True, images_sent=False)
                                self.log('模型故障 · 切换备用配置', node=n)
                                self.save(timeline=[self.event(n['target'], 'model_fallback',
                                                               safe_msg + '，切换备用配置', n['id'])])
                                raise SwitchProfile() from failure
                    raise
                self.save(timeline=[self.event(n['target'], 'model_retry',
                                               f'{safe_msg}，第 {attempt+1}/{retries} 次重试', n['id'])])
                wait_sec = .35 * (2 ** attempt)
                self.cancel.wait(min(wait_sec, 6.0))
            finally:
                if queued is not None:
                    self._finish_queue(n, queued)

    def _remaining_seconds(self):
        """排队超时和等待统计共用任务剩余秒数，并行分支只补偿一次暂停。"""
        with self.tree_lock:
            return self.deadline - (self.pause_started if self.pause_started is not None else time.monotonic())

    def _acquire_session(self, desk, key, target_name, node):
        """目标会话忙时等候；暂停不占用会话，也不消耗等待上限。"""
        start = self._remaining_seconds()
        floor = max(0, start - 60)
        waited = False
        try:
            while True:
                require(not self.cancel.is_set(), '已取消')
                if self._queue_paused():
                    self.cancel.wait(.15)
                    continue
                remain = self._remaining_seconds() - floor
                require(remain > 0, '等待目标员工超时（可能存在循环等待）')
                # 不在持有会话锁时取任务锁；其他分支可能正持任务锁保存会话。
                with desk.busy_cond:
                    if key not in desk.busy:
                        desk.busy.add(key)
                        return
                    if waited:
                        desk.busy_cond.wait(timeout=min(0.25, remain))
                        continue
                waited = True
                with self.tree_lock:
                    node['_session_wait'] = True
                    self.save()
                self.log('等待 ' + target_name + ' 空闲', node=node)
        finally:
            if waited:
                self._finish_queue(node, start)

    def _finish_queue(self, node, remaining_at_start):
        with self.tree_lock:
            elapsed = max(0, remaining_at_start - self._remaining_seconds())
            diag = self.t.setdefault('diagnostics', {})
            diag['queue_ms'] = diag.get('queue_ms', 0) + round(elapsed * 1000)
            node.pop('_session_wait', None)
            from .org_advisor import record_phases
            record_phases(self.t, time.time())
            self._sync_room_states()

    def process(self, n):
        self.local.node_id = n['id']
        if n.get('coordinator'):
            return communications.batch_result(self)
        try:
            # 通知只进入待接收队列，不能打断前一轮整理；待接收行本身会阻止清空。
            room = self.rooms[n['target']]
            if n['kind'] != 'notice' and room.get('overrides', {}).get(n['source'], room.get('policy')) != 'receive':
                memories.interrupt(self.desk, n['target'])
            if n.get('consult'):
                return decisions.resolve(self,n)
            return self._process_message(n)
        except SwitchProfile:
            return None
        except BranchBlocked as exc:
            return communications.blocked_result(n, exc)
        except communications.CircuitOpen as exc:
            if n['source'] == 'main':
                with self.tree_lock:
                    self.t['question'] = str(exc)
                self.wait('待确认', str(exc))
            return dict(answer='', result=str(exc), pending=False, confirmation=False, silent=False, blocked=True)

    def _process_message(self, n):
        target, source = n['target'], n['source']
        graph, desk = self.graph, self.desk
        require(relations.allowed(graph, source, target, n['action']), '这条连接未授权此操作')
        room = areas.effective(graph, self.rooms[target])
        require(not room.get('paused'), room['name'] + ' 已暂停')
        if (not n.get('backup') and not n.get('pending') and not n.get('budget_reply')
                and room.get('backup') and room['backup'] != room['profile']
                and ((graph.get('economy_route') and scheduler.lightweight(n)) or
                     (self.t.get('budget_policy') == 'downgrade' and metering.exceeded(self.t)))):
            n.update(backup=True, images_sent=False)
            self.log('经济路由 · 切换备用配置', node=n)
        with self.tree_lock:
            if graph is not self.graph:
                return None
            self._select_profile(n, room)
            route = self.route(n)
            generation = task_config.generation(self.t, target)
        key = route['id']
        with self.tree_lock:
            now = time.time()
            n.setdefault('started_at', now)
            if n.get('phase') == 'queue':
                # 并行分支可能直到首次模型回复才存盘，不能把执行时间算作排队。
                from .org_advisor import change_phase
                change_phase(n, 'work', now)
            profile = route.get('context_profile', room['profile'])
            if n.get('profile') != profile:
                n.pop('context_usage', None)
            n.update(state='执行中', provider=route['provider'], profile=profile)
            self._sync_room_states()
            n.pop('pending_wait', None)
        if route['provider'] == 'portal':
            require(hasattr(desk, 'hub') and hasattr(desk, 'canvas_id'), '跨画布中继不可用')
            self.log('跨画布发送 · ' + room['name'])
            reply_text = desk.hub.relay_portal(
                from_canvas=desk.canvas_id,
                target_canvas=route['portal'],
                sender_label=self._room_name(source),
                message=n['message'],
                hops=int(self.t.get('portal_hops', 0) or 0),
                cancel_event=self.cancel,
                deadline=self.deadline,
            )
            communications.mark_read(n)
            row = dict(user=n['message'], sender=self._room_name(source), source=source, target=target, node_id=n['id'],
                       timestamp=time.time_ns() // 1000000, status='跨画布', provider='portal', task_id=self.id,
                       pending=False, attachments=[], answer=reply_text, silent=False, result=reply_text, confirmation=False)
            self._acquire_session(desk, key, room['name'], n)
            try:
                chat = desk.load(key) if (desk.folder / (key + '.json')).exists() else dict(id=key, history=[])
                chat.update(route)
                chat['history'].append(row)
                with desk.lock:
                    desk.save(chat)
            finally:
                with desk.busy_cond:
                    desk.busy.discard(key)
                    desk.busy_cond.notify_all()
            self.save(timeline=[self.event(target, 'portal_sent', f"跨画布外交：{reply_text[:100]}", route['portal'])])
            return row
        self._acquire_session(desk, key, room['name'], n)
        try:
            chat = desk.load(key) if (desk.folder / (key + '.json')).exists() else dict(id=key, history=[])
            prior = chat['history']
            policy = route['policy']
            pending = policy == 'receive' or n['kind'] == 'notice'
            if n['kind'] == 'ask' and not pending:
                policy = 'always'
            root_node = self.t['nodes'][0]
            files = tasks.node_files(self.t, n, board.load(desk.folder) if n['parent'] else self.graph)
            if n['parent'] and target in root_node.get('reference_targets', ()) and files:
                require(route['provider'] in ('api', 'codex'), '该员工当前无法接收参考图')
            images, docs = attachments(files)
            if images and root_node.get('reference_targets') and route['context_profile'].startswith('oit:'):
                require(route['provider'] in ('api', 'codex') and
                        desk.catalog.resolve(route['context_profile']).get('supports_vision') is not False,
                        '当前配置不支持委派参考图，请选择视觉模型')
            require(len(docs) <= 120000, '附件文本总量过长')
            require(not (pending and images), '仅接收模式不保留图片，请改为普通发送')
            rebuild = n.pop('rebuild', False)
            if rebuild:
                n.pop('read_excerpts', None)
            if rebuild or (self.t['reset'] and not n['calls']) or chat.get('memory') != route['memory'] or route['context'] == 'none':
                n.pop('context_usage', None)
                chat.pop('sid', None)
                chat.pop('last_context_tokens', None)
                chat.pop('store', None)
            chat.update(route)
            response, status = {'silent': True}, '仅接收'
            with self.tree_lock:
                local_result = None if pending else experience.command(self,n)
            delivery_aid = ''
            if local_result is not None:
                communications.mark_read(n)
                response,status = {'reply':local_result},'经验管理'
            elif not pending:
                self.local.generation = generation
                response, status = self.execute(n, room, chat, policy, images, docs)
                # 旧通知只有在真正纳入本次输入并得到回执后才结束。
                if response is None:
                    with desk.lock:
                        desk.save(chat)
                    return None
                delivery_aid = str(response.get('delivery_artifact_id') or '').strip()
                if 'confirm' not in response:
                    communications.acknowledge_notices(self, prior, 'executed')
                for t in prior:
                    if not t.get('node_id'):
                        t.pop('pending', None)
                if policy == 'always' and 'result' in response:
                    response = {'reply': response['result']}
            row = dict(user=n.pop('reply', None) or n['message'], sender=self._room_name(source), source=source, target=target,
                       timestamp=time.time_ns() // 1000000, status=status, provider=route['provider'], task_id=self.id,
                       pending=pending, node_id=n['id'], communication=dict(n.get('communication', {})),
                       attachments=[f['name'] for f in files], **protocol.entry(response))
            if local_result is not None:
                row['local_management'] = True
            with self.tree_lock:
                if communications.superseded(self, n, row):
                    return None
                if status == 'ask_user' and response.get('_form'):
                    n['user_form'] = response['_form']
                if row['confirmation'] and decisions.begin(self,n,row['answer'],status):
                    # 先保存下属会话。主管在释放此锁之后独立审议，不向用户显示中间请求。
                    with desk.lock:
                        desk.save(chat)
                    self.save(timeline=[self.event(target,'manager_request',row['answer'][:200],n['id'])])
                    return None
                if row['confirmation'] and status not in decisions.REQUESTS and source != 'main' and n.get('parent'):
                    row.update(blocked=True, confirmation=False, answer='下属受阻，请上级决定：' + row['answer'])
            if docs:
                row['document'] = docs
            if not n.get('parent') and not row['confirmation'] and not pending and local_result is None:
                row['deferred'] = True
                # 远端会话已含候选答复；仅当本轮直接通过才恢复续接，补办及中断从正式历史重建。
                row['_resume'] = {k: chat.pop(k) for k in ('sid', 'last_context_tokens', 'last_context_estimated', 'store') if k in chat}
            else:
                if images:
                    chat_images.persist(desk.folder, key, row, files)
                prior.append(row)
            self.check()
            with desk.lock:
                desk.save(chat)
            if not n.get('parent'):
                row = dict(row, history_key=key)
            if delivery_aid:
                row = dict(row, delivery_artifact_id=delivery_aid)
            return row
        finally:
            with desk.busy_cond:
                desk.busy.discard(key)
                desk.busy_cond.notify_all()

    def _reject_batch(self, n, exc):
        with self.tree_lock:
            diag = self.t.setdefault('diagnostics', {})
            diag['rejected_batches'] = diag.get('rejected_batches', 0) + 1
            if isinstance(exc, tool_dispatch.ReadWriteConflict):
                n['retry_reads_only'] = True
        self._self_correct(n, '本批未执行。' + str(exc))

    def _repair_delivery(self, n, text, tools, exposed, fields):
        """主管由完工验收统一核对，员工在原分支核对，避免两套纠偏叠加。"""
        with self.tree_lock:
            verifier.declare(n, text, fields)
            if not n.get('parent') and n.get('kind') != 'notice':
                return False
            ledger = verifier.build_ledger(self.t, self.db, self.rooms)
            hint = team_flow.check_delivery(self, n, text, ledger, tools, exposed,
                                            can_retry=(n.get('self_correct', 0) < MAX_SELF_CORRECT and
                                                       _under_limit(self.t) and time.monotonic() + 3 < self.deadline))
            if hint:
                diag = self.t.setdefault('diagnostics', {})
                diag['corrections'] = diag.get('corrections', 0) + 1
                self._self_correct(n, hint)
                return True
            fab = verifier.detect_fabrication(n, text, ledger, is_root=not n.get('parent'))
            if fab:
                if (not verifier.reports_partial(text, n) and not n.get('delivery_repair')
                        and not n.get('fab_retries') and not self.t.get('effect')
                        and _under_limit(self.t) and time.monotonic() + 3 < self.deadline):
                    n['fab_retries'] = 1
                    self._self_correct(n, '虚假完成拦截：' + '；'.join(fab) + '。按实际回执更正说明，不要额外运行或重复付费。')
                    return True
                if n.get('parent'):
                    n['delivery_gap'] = 'unverified'
            return False

    def _self_correct(self, n, msg):
        with self.tree_lock:
            if n.get('pending'):
                tool_dispatch.settle(n, n['pending'], error=msg)
            n.pop('pending', None)
            if n.get('tool_queue'):
                n['steps'].append('批次工具未成功：'+msg[:400])
                self.save()
                return
            cnt = int(n.get('self_correct', 0)) + 1
            n['self_correct'] = cnt
            require(cnt <= MAX_SELF_CORRECT, msg)
            n['steps'].append('工具调用提示（请修正后重试）：' + msg[:400])
            self.save()

    def _available_profiles(self):
        rows = []
        seen = set()
        for r in self.desk.catalog.view().get('rows', []):
            if r['id'] not in seen and r.get('ready'):
                seen.add(r['id'])
                rows.append({k: r.get(k, '') for k in ('id', 'name', 'provider', 'model', 'model_note')})
        for p in self.graph.get('profiles', []):
            if p['id'] not in seen:
                seen.add(p['id'])
                rows.append({k: p.get(k, '') for k in ('id', 'name', 'provider', 'model', 'model_note')})
        return rows

    def _connection_info(self, target, grants, tools):
        """展示资料与委派权限分开；不将配置正文、地址、私有记忆送入协议。"""
        if self.t['scheduled'] or not (grants or 'create_room' in tools or 'list_connections' in tools):
            return dict(connections=[], actions=grants, available_profiles=[])
        profiles = {p['id']: p for p in self._available_profiles()}
        sender = self.rooms[target]
        available = []
        if 'create_room' in tools:
            allowed = org_adjust.area_profiles(self.graph, sender)
            available = [dict(p, model_note=org_adjust.model_note(self.graph, sender, ref, profile=p, catalog=self.desk.catalog))
                         for ref, p in profiles.items() if ref in allowed]
        active = {node['target'] for node in self.t['nodes'] if not node.get('finished_at') and
                  node.get('state') not in ('已完成', '已改派', '已接收', '已接管', '已取消')}
        for state in list(getattr(self.desk, 'states', {}).values()):
            if not state.get('finished') and state.get('id') != self.id:
                active.update(state.get('active_rooms', ()))
                active.update(state.get('room_states', {}))
        peers = []
        for edge in self.graph['edges']:
            if target not in edge:
                continue
            rid = edge[1] if edge[0] == target else edge[0]
            if rid == 'main':
                continue
            peer = self.rooms[rid]
            name, ref = peer['name'], peer['profile']
            actions = grants.get(name, [])
            direct = (peer.get('parent_id') or peer.get('parent_room')) == target
            if not actions and not direct:
                continue
            p = profiles.get(ref, {})
            note = (org_adjust.model_note(self.graph, peer, ref)
                    or org_adjust.model_note(self.graph, sender, ref)
                    or org_adjust.model_note(self.graph, peer, ref, profile=p, catalog=self.desk.catalog))
            peers.append(dict(id=rid, name=name, actions=actions, profile=ref, profile_name=p.get('name', ''),
                              model=p.get('model') or p.get('name') or ref, model_note=note, busy=rid in active,
                              accepting=bool(peer.get('accept', True) and not peer.get('paused') and (p or peer.get('portal'))),
                              paused=bool(peer.get('paused')), temporary=bool(peer.get('temporary')),
                              visible=peer.get('visible', True), direct=direct))
        return dict(connections=peers, actions=grants, available_profiles=available)

    def _archive_record(self, room, lifecycle):
        self.t.setdefault('archived_rooms', []).append(dict(
            id=room['id'], name=room['name'], parent_id=room.get('parent_id') or room.get('parent_room'),
            profile=room['profile'], temporary=bool(room.get('temporary')), lifecycle=lifecycle))

    def _check_archive(self, rid):
        terminal = {'已完成', '已接收', '已改派', '已接管', '已取消'}
        require(not any(n['target'] == rid and n['state'] not in terminal for n in self.t['nodes']),
                '该员工仍有未结束的子任务')
        with self.db.open() as db:
            pending = db.execute("SELECT 1 FROM artifacts WHERE room=? AND delivered=0 AND status!='已交付' LIMIT 1",
                                 (rid,)).fetchone()
            require(not pending, '该员工仍有未交接成果')
            for snap, in db.execute('SELECT snapshot FROM tasks WHERE finished=0 AND id!=?', (self.id,)):
                require(not any(rid in (n['target'], n['source']) for n in json.loads(snap)['nodes']),
                        '该员工仍在其他未结束任务中')
        hub = getattr(self.desk, 'hub', None)
        cid = getattr(self.desk, 'canvas_id', '')
        require((cid, rid) not in getattr(hub, 'memory_running', ()), '该员工正在整理记忆')
        require(not any(t.get('canvas') == cid and t.get('target') == rid for t in getattr(hub, 'timers', ())),
                '该员工仍有定时任务')

    def _change_staff(self, n, name, args):
        """持有任务锁；组织变动仅由实际执行节点发起，不能委托参数指定上级。"""
        target = n['target']
        require(name in workspace.CREATE_ROOM_OP and not self.t['scheduled'] and
                self.rooms[target].get('delegate') is True and self.rooms[target].get('mode', 'controlled') == 'controlled',
                '当前员工无权管理直属下级')
        # 组织写入与普通读取不同，不在旧布局上沿用待写入的组织方案。
        require(self.t['graph'] == board.load(self.desk.folder)['revision'], '画布已改变，请重新核对组织操作')
        self.check()
        baseline = self.graph
        if name == 'create_room':
            rid = 'dyn_' + self._tool_fp('create_room', [self.id, target, args['name'].strip()])
            require(not any(r['id'] == rid for r in self.t.get('archived_rooms', ())), '该员工已归档，请更换名称')
            new_graph, rid = org_adjust.add_room_to_graph(
                self.graph, args, creator_id=target, room_id=rid,
                allowed_profiles={p['id'] for p in self._available_profiles()})
            peer = next(r for r in new_graph['rooms'] if r['id'] == rid)
            changed = new_graph is not self.graph
            kind, verb = 'ai_room_created', '创建'
        else:
            key = args['target'].strip()
            matches = [r for r in self.rooms.values() if key in (r['name'], r['id'])]
            previous = [r for r in self.t.get('archived_rooms', ()) if r['parent_id'] == target and key in (r['name'], r['id'])]
            if not matches and previous:
                return previous[-1], []
            require(len(matches) == 1 and not previous, '找不到唯一直属下级，请使用员工 ID')
            peer = matches[0]
            rid = peer['id']
            new_graph, changed = org_adjust.remove_room_from_graph(self.graph, target, rid)
            self._check_archive(rid)
            kind, verb = 'ai_room_archived', '归档'
        events = []
        if changed:
            public, private = org_adjust.split_temporary(new_graph)
            if not peer.get('temporary'):
                # 仅固定员工改变公共画布版本；任务续办仍按公共画布指纹核对。
                self._begin_effect(verb + '直属员工 · ' + peer['name'])
                try:
                    require(self.graph is baseline, '组织已更新，请核对后重试')
                    self.check()
                    public = board.update(self.desk.folder, dict(public, _preserveAccess=True))
                except ValueError:
                    # 版本或授权校验失败，board.update 未替换文件，无需人工核实。
                    self._clear_effect(n)
                    raise
                new_graph['revision'] = public['revision']
                self.t.update(graph=public['revision'], scope=tasks.scope(public), org_snapshot=org_adjust.snapshot(public))
            if name == 'archive_room':
                self._archive_record(peer, 'archived')
            if private['rooms']:
                self.t['temporary_org'] = private
            else:
                self.t.pop('temporary_org', None)
            self.graph = new_graph
            self.rooms = board.effective_rooms(new_graph, self.desk)
            task_config.remember_staff(self.t, new_graph, self.desk.catalog)
            events.append(self.event(target, kind, verb + '直属员工：' + peer['name'], rid))
        if name == 'archive_room':
            return self.t['archived_rooms'][-1], events
        return {k: self.rooms[rid][k] for k in ('id', 'name', 'parent_id', 'profile', 'backup', 'context',
                                               'retries', 'visible', 'temporary', 'lifecycle')}, events

    def _refresh_links(self, target, n, room):
        connected = {self.rooms[r]['name']: r for edge in self.graph['edges'] if target in edge for r in edge
                     if r not in ('main', target) and (self.rooms[r]['profile'] or self.rooms[r].get('portal')) and self.rooms[r].get('accept', True)}
        grants = {name: [a for a in SHARE.values() if relations.allowed(self.graph, target, r, a)]
                  for name, r in connected.items()}
        if self.t['scheduled']:
            grants = {}
            room = dict(room, level=0, mounts=[], agent=False, delegate=False)
        grants = {k: v for k, v in grants.items() if v}
        tools = workspace.tools(room, grants, action=n.get('action', ''))
        if not self._async_enabled(n, room) or not (grants or self._async_children(n)):
            tools.pop('wait_subtasks', None)
        if ('browser_test' in tools and (self.t.get('portal_hops') or self.t.get('batch_targets')
                or self.t['nodes'][0]['source'] != 'main' or n.get('kind') == 'notice' or scheduler.lightweight(n))):
            tools.pop('browser_test')
        communications.expose(self, n, tools)
        if n.get('handoff_id'):
            tools['read_handoff'] = 'id'
        if not any('send' in v for v in grants.values()):
            tools.pop('handoff_file', None)
        if not relations.allowed(self.graph, target, 'main', 'notice'):
            tools.pop('notify_user', None)
        if self.t['scheduled'] or n.get('source') != 'main' or n.get('parent'):
            tools.pop('schedule_task', None)
            tools.pop('list_schedules', None)
            tools.pop('cancel_schedule', None)
        if self.t['scheduled'] or room.get('mode', 'controlled') != 'controlled':
            for op in workspace.CREATE_ROOM_OP:
                tools.pop(op, None)
        for key, action in SHARE.items():
            if not any(action in v for v in grants.values()):
                tools.pop(key, None)
        if any('send' in v for v in grants.values()):
            tools['share_artifact'] = 'target,message,artifact_id?'
        has_children = any(c.get('parent') == n['id'] for c in self.t.get('nodes', []))
        if not grants and not has_children:
            tools.pop('inspect_subtasks', None)
            tools.pop('read_subtask_result', None)
        if len(grants) < 2:
            tools.pop('dispatch_parallel', None)
        if not grants or (len(grants) < 2 and not room.get('delegate')):
            tools.pop('dispatch_plan', None)
        from . import toolsets
        if (not n.get('parent') and not self.t['scheduled'] and room.get('mode', 'controlled') == 'controlled'
                and not scheduler.lightweight(n) and n.get('provider') not in ('demo','agy')):
            tools['update_plan'] = tool_registry.PLAN_SIGNATURE
        if 'write_file' in tools and (image := image_tool.profile(self, n, room)):
            tools['generate_image'] = image_tool.SIGNATURE
            if image.get('config_id') and 'bindings' in self.t:
                with self.tree_lock:
                    state = self.t['bindings']
                    state.setdefault('image', 'oit:' + image['config_id'])
                    state.setdefault('image_signature', task_config.signature(self.t, image))
        tools = toolsets.select(room,tools)
        if room.get('tool_plan','auto')=='auto' and not n.get('parent') and not n.get('steps'):
            tools=devkit.focus(tools,n.get('message',''),self.t.get('criterion',''),self.t.get('files'))
        if not self.t['scheduled'] and room.get('mcp_tools') and room.get('mode','controlled')=='controlled' and room.get('tool_plan','auto') in ('auto','custom','dev'):
            try:
                available=toolsets.registry(self.desk.folder)
            except (ValueError,OSError):
                available={}
                n['last_tool_error']=dict(tool='MCP',code='unavailable',hint='扩展工具配置无效，本轮只使用其它已授权工具。',uncertain=False)
            n['mcp_bindings']={}
            for key in room['mcp_tools']:
                if key in available:
                    n['mcp_bindings'][key]=self._tool_fp('mcp_'+key,available[key])
                    tools['mcp_'+key]='arguments: '+available[key]['description']
        n['tool_names']=sorted(tools)
        return connected, grants, tools

    def _resolve_target(self, raw_target, connected, grants, action=None):
        """匹配目标员工名（容错空白、大小写与唯一子串）；权限明确拒绝时立即拦截。"""
        tname = str(raw_target or '').strip()
        if not tname:
            return None, None, '缺少目标员工名称，可用连接：' + ('、'.join(connected) or '无')
        matched = tname if tname in connected else None
        if matched is None:
            low = tname.casefold()
            ci = [k for k in connected if k.casefold() == low]
            if len(ci) == 1:
                matched = ci[0]
            else:
                sub = [k for k in connected if low in k.casefold() or k.casefold() in low]
                if len(sub) == 1:
                    matched = sub[0]
        if matched is None:
            return None, None, f"找不到目标员工「{tname}」，可用连接：" + ('、'.join(connected) or '无')
        dest = connected[matched]
        if action and action not in grants.get(matched, []):
            raise ValueError('无效或未授权的委托')
        return matched, dest, ''

    def _observe_tool(self,n,room,name,args,result,elapsed):
        if name not in work_state.CACHE_TOOLS | devkit.EDIT | {'write_file','read_result','read_subtask_result'}:
            return
        with self.tree_lock:
            try:
                if name == 'read_file' and getattr(result, 'complete', False) and getattr(result, 'version', ''):
                    if any(r.get('complete') and r.get('version') == result.version
                           and r.get('folder') == (args.get('folder') or '') and r.get('path') == args.get('path')
                           for r in n.get('work_index', ()) if r['name'] == 'read_file'):
                        d = self.t.setdefault('diagnostics', {})
                        d['same_version_reads'] = d.get('same_version_reads', 0) + 1
                work_state.remember(self.db,self.t,n,room,name,args,result)
            except (ValueError,OSError,TypeError,UnicodeError):
                pass
            changed=bool(getattr(result,'changes',None)) or (name=='write_file' and str(result)!='没有变化')
            progress_eval.observe(n, name, args, result, changed=changed, tree=self.t,
                                  reused=isinstance(result, work_state.Reused))

    def _run_tool_single(self, name, args, n, room, target, grants, *, versions=None, defer=False):
        start=time.monotonic()
        result=None
        waiting=False
        call=dict(tool=name,args=args)
        try:
            with self.tree_lock:
                require(not tool_recovery.blocked(n,name), '工具暂不可用，请使用其他已授权工具或稍后再试')
            if self.t['scheduled']:
                require(name in n.get('tool_names',()) and name in workspace.OPS.keys() | bridge.TOOLS.keys(),'未授权的后台工具')
            with tool_queue.hold(room,call,self.check):
                self.check()
                if name not in READONLY_TOOLS:
                    require(not communications.pending(self.t,n['id']),'已有补充指示，请先核对再执行')
                    require(not n.get('pending_stamp') or not n.get('tool_queue') or n['pending_stamp']==n['tool_queue']['stamp'],'队列授权已变化')
                try:
                    tool_dispatch.check_inputs(n, room)
                except ValueError:
                    # 旧单次许可只能用于这一次已核对的请求，不得留给下一轮同名命令。
                    with self.tree_lock:
                        if self._in_branch():
                            self.branch_grants.pop(n['id'], None)
                        elif self.t['current'] == n['id']:
                            self.grant = None
                    raise
                # 命中缓存也返回所请求的正文。不能以“已读”提示代替结果或改变请求范围。
                result = None
                if (name == 'read_file' and not self.t['scheduled'] and name in n.get('tool_names', ())
                        and name in workspace.tools(room, False)):
                    result = work_state.reuse(self.db, self.t, n, room, args)
                if result is None:
                    result, events = self._perform(name, args, n, room, target, grants, versions=versions)
                else:
                    events = None
            if not defer:
                self._observe_tool(n,room,name,args,result,time.monotonic()-start)
            with self.tree_lock:
                tool_recovery.succeeded(n,name)
            return result,events
        except (Waiting,BranchWait):
            waiting=True
            raise
        except Exception as exc:
            with self.tree_lock:
                detail=tool_recovery.classify(exc,started=self.t.get('effect_node')==n['id'])
                n['last_tool_error']=dict(tool=name,**detail)
                tool_recovery.failed(n,name,exc)
            raise
        finally:
            if not waiting:
                with self.tree_lock:
                    telemetry.tool(self.t,name,time.monotonic()-start,reused=isinstance(result,work_state.Reused))

    def _perform(self,name,args,n,room,target,grants,*,versions=None):
        with self.tree_lock:
            self._set_live_op(n, self._op_label(name, args))
        if name in ('schedule_task', 'list_schedules', 'cancel_schedule'):
            require(n.get('source') == 'main' and not n.get('parent') and n['target'] == target
                    and name in n.get('tool_names', ()), '未授权的定时任务管理操作')
            return self._timer_tool(name, args, target), None
        if name == 'inspect_subtasks':
            filt = str(args.get('target') or '').strip().casefold()
            inc_steps = bool(args.get('include_steps', False))
            with self.tree_lock:
                children = []
                arts = artifacts.list_for_task(self.db, self.id, include_content=False)
                descendants = {n['id']}
                for c in self.t.get('nodes', []):
                    if c.get('parent') not in descendants:
                        continue
                    descendants.add(c['id'])
                    rname = self._room_name(c['target'])
                    if filt and filt not in rname.casefold() and filt != c['target'].casefold():
                        continue
                    m = subtask_results.meta(self.t, n, c, self.rooms)
                    out_text = str(c.get('output') or '')
                    row = dict(
                        id=c['id'], room=rname,
                        action=c.get('action', ''), calls=c.get('calls', 0),
                        depends_on=c.get('depends_on', []), live_op=c.get('live_op', ''),
                        output_preview=out_text[:m['preview_length']],
                        error=c.get('error', ''),
                    )
                    row.update(m)
                    if (c.get('parent') == n['id'] and out_text and
                            ('read_subtask_result' in n.get('tool_names', ()) or
                             subtask_results.in_history(n, c))):
                        # 直属成果已随回执/成果区提供。无回查能力且已压缩掉原回执时仍保留预览。
                        row.pop('output_preview')
                        row.pop('summary')
                        row['preview_length'] = 0
                        row['truncated'] = True
                    if row['truncated'] and not row['already_read'] and 'read_subtask_result' in n.get('tool_names', ()):
                        row['read_hint'] = f'调用 read_subtask_result(task_id="{c["id"]}", offset={subtask_results.first_unread_offset(n, c)}) 读取完整交付'
                    stamps = c.get('communication') or {}
                    start = stamps.get('delivered_at') or c.get('started_at')
                    end = stamps.get('executed_at') or c.get('finished_at') or time.time()
                    row['elapsed_seconds'] = round(max(0, end - start), 2) if start else None
                    row['artifact_ids'] = [art['id'] for art in arts if art.get('node') == c['id']]
                    if inc_steps:
                        row['recent_ops'] = list(c.get('recent_ops') or [])[-6:]
                    children.append(row)
                return json.dumps(dict(subtasks=children, artifacts=arts), ensure_ascii=False), None
        if name == 'read_subtask_result':
            with self.tree_lock:
                out = subtask_results.read(self.t, n, args, self.rooms)
                self.save()
                return out, None
        if name == 'create_artifact':
            art = artifacts.create(self.db, task_id=self.id, node_id=n['id'], room_id=target,
                                 operation=self._tool_fp(name,args),
                                 name=args['name'], content=args['content'],
                                 kind=args.get('kind', 'text'), parent=args.get('parent', ''))
            return (json.dumps({k: art[k] for k in ('id', 'name', 'version', 'status', 'kind')}, ensure_ascii=False),
                    [self.event(target, 'artifact_created', f"创建成果：{art['name']} v{art['version']}", art['id'])])
        if name == 'list_artifacts':
            return json.dumps(artifacts.list_for_task(self.db, self.id, include_content=False), ensure_ascii=False), None
        if name == 'read_handoff':
            return files_flow.read_handoff(self.db, board.load(self.desk.folder), self.id, target, args['id']), None
        if name == 'read_artifact':
            return json.dumps(artifacts.get(self.db, args['id'], task_id=self.id), ensure_ascii=False), None
        if name == 'review_artifact':
            require(n.get('action') == 'review', '仅审查节点可提交成果审核结论')
            art = artifacts.review(self.db, artifact_id=args['id'], task_id=self.id,
                                 reviewer_room=target, verdict=args['verdict'], notes=args.get('notes', ''))
            return (json.dumps({k: art[k] for k in ('id', 'name', 'version', 'status', 'review_notes')}, ensure_ascii=False),
                    [self.event(target, 'artifact_reviewed', f"审核{art['status']}：{art['name']} v{art['version']}", art['id'])])
        if name == 'list_connections':
            return self._connection_info(target, grants, {'list_connections'})['connections'], None
        if name == 'get_task_status':
            with self.tree_lock:
                return list(self.t['events'][-30:]), None
        if name == 'write_whiteboard':
            entry = memories.upsert_entry(self.db, 'task', self.id, args['message'], tags=[room['name']])
            return '已记录任务白板', [self.event(target, 'whiteboard', entry['summary'][:120], entry['id'])]
        if name == 'read_whiteboard':
            return memories.whiteboard(self.db, self.id, args.get('query', '')) or '任务白板为空', None
        if name == 'remember':
            note = str(args['message'])[:1000]
            scope = str(args.get('scope') or 'work').strip().lower()
            if scope not in ('work', 'persona'):
                scope = 'work'
            label = '个性记忆' if scope == 'persona' else '工作记忆'
            self.approve(f"存入 {room['name']} 的{label}？", note)
            self.desk.notes(target, note, scope=scope)
            memories.sync_room(self.desk, room)
            return f'已记录到{label}', None
        if name.startswith('mcp_'):
            from . import toolsets
            key=name[4:]
            require(key in room.get('mcp_tools',[]) and not self.t['scheduled'],'未授权 MCP 工具')
            spec=toolsets.registry(self.desk.folder).get(key)
            require(spec and self._tool_fp(name, spec)==n.get('mcp_bindings',{}).get(key),'MCP 配置已改变，请重新确认')
            payload=json.loads(args.get('arguments','{}'))
            require(isinstance(payload,dict),'MCP 参数须为 JSON 对象')
            detail=toolsets.describe(spec,payload)
            self.approve('允许调用外部 MCP · '+key+'？',detail)
            return toolsets.invoke(spec,payload,self.cancel,min(60,self.deadline-time.monotonic())),None
        if name == 'generate_image':
            return image_tool.generate(self, n, room, args), None
        if name in bridge.TOOLS:
            return bridge.query(name), None

        def begin_effect():
            # L5 写入也要在检查基线之后、实际修改之前留下中断保护。
            self.check()
            with self.tree_lock:
                self._begin_effect(self._op_label(name, args))

        if name=='read_result':
            out = work_state.open_result(self.db,self.t,n,room,args)
            return out,None
        if name in ('run_test', 'run_program', 'project_test', 'browser_test'):
            scope = tool_recovery.fingerprint(dict(room, id=None), name, {})
            with self.tree_lock:
                n['test_write_epoch'] = int(self.t.get('write_epoch', 0))
                n['test_start'] = self.t.get('test_sequence', 0)
                n['test_scope'] = scope
        if name=='run_test':
            n['test_epoch'] = self.t.get('workspace_epoch',0)
        if versions is None:
            versions=n.setdefault('file_versions',{})
        def progress(text):
            if text and not self._in_branch() and not self.cancel.is_set():
                self.state['preview']=preview(str(text)[-240:])
        from . import program_changes
        track=room['level']==areas.FULL_ACCESS and (name=='run_program' or (name=='project_test' and args.get('action','discover')!='discover') or (name=='git' and args.get('action') in ('commit','stage','push')))
        snap=program_changes.before(room,args) if track else None
        # 单项时限由执行者按需覆盖辅助建议。旧调用两者皆无时沿用用户剩余时长。
        remaining = self._remaining_seconds()
        require(remaining > 0, '任务超时')
        timeout = min(120, remaining)
        if name in devkit.TIMED:
            timeout = remaining
            if 'timeout' not in args and self.t.get('execution_timeout'):
                timeout = min(remaining, self.t['execution_timeout'])
        output=workspace.execute(room,name,args,self.approve,revision_store=self.db,
                     revision_meta=dict(task_id=self.id,node_id=n['id'],room_id=target),
                     file_versions=versions,begin_write=begin_effect,
                     write_grant=self._write_grant(n),
                     **({'downloads_only': True} if (n.get('tool_queue') or {}).get('downloads_only') else {}),
                     cancel=lambda:self.cancel.is_set() or time.monotonic()>=self.deadline,progress=progress,timeout=timeout)
        if track:
            report=program_changes.after(room,snap)
            if report.get('changes') or report.get('partial'):
                n['observed_changes']=report
                if report.get('changes'):
                    with self.tree_lock:
                        self.t['write_epoch'] = int(self.t.get('write_epoch', 0)) + 1
                    n['external_epoch']=n.get('external_epoch',0)+1
                    n.pop('loop_guard',None)
                    n.pop('loop_hint',None)
                summary = program_changes.task_summary(room, report, versions)
                if summary:
                    n['steps'].append(summary)
        return output,None

    def _timer_tool(self, name, args, current):
        hub, canvas = self.desk.hub, self.desk.canvas_id
        require(not self.t['scheduled'], '定时任务不能管理计划')
        raw = str(args.get('target') or '').strip()
        dest = current
        if raw and raw != self._room_name(current):
            dest = next((r['id'] for r in self.rooms.values() if r['name'] == raw), None)
            # 普通发送关系不授予查阅或管理其他员工计划的权限。
            require(dest and not self.rooms[dest].get('portal') and relations.allowed(self.graph, current, dest, 'delegate')
                    and relations.allowed(self.graph, 'main', dest, 'send'), '定时任务目标未授权')
        timers = [t for t in hub.request(dict(op='timers', canvas=canvas)) if t['target'] == dest]
        if name == 'list_schedules':
            return json.dumps([{k: v for k, v in t.items() if k not in ('canvas', 'scope')} for t in timers], ensure_ascii=False)
        who = self._room_name(dest)
        if name == 'cancel_schedule':
            item = next((t for t in timers if t['id'] == args.get('id')), None)
            require(item, '定时任务编号无效，请先查询该员工的计划')
            self.approve('取消定时任务 · ' + who + '？', item['id'] + '：' + item['message'])
            hub.request(dict(op='unschedule', canvas=canvas, id=item['id']))
            return '已取消定时任务：' + item['id']
        scope = hub.schedule_scope(self.desk, self.graph, dest)
        minutes, message, once = hub.timer_args(args)
        for t in timers:
            if (not t.get('error') and t['scope'] == scope and t['minutes'] == minutes
                    and bool(t.get('once')) == once and t['message'].strip() == message):
                return '已有相同定时任务：' + t['id']
        when = f'{minutes} 分钟后执行一次' if once else f'每 {minutes} 分钟执行，直至取消'
        self.approve('创建定时任务 · ' + who + '？', when + '，可能消耗模型额度。后台禁用文件、委托和 MCP。\n' + message)
        result = hub.request(dict(op='schedule', canvas=canvas, target=dest, message=message, minutes=minutes, once=once))
        return json.dumps(result, ensure_ascii=False)

    def _update_plan(self, n, args, target, room):
        with self.tree_lock:
            try:
                first = not self.t.get('work_plan')
                change = work_progress.update(self.t, n, args)
                done = sum(r['status']=='已完成' for r in self.t['work_plan']['stages'])
                # 只认初建和首次达到的新完成数，来回切换状态不能为本轮续命。
                advanced = done > n.get('best_done', 0)
                progress_eval.plan(n, bool(change and (first or advanced)))
                n['best_done'] = max(done, n.get('best_done', 0))
            except (ValueError, TypeError) as exc:
                self._self_correct(n, str(exc))
                return False
            team_flow.remember(n,'update_plan',args)
            tool_dispatch.settle(n,n['pending'],change or '计划保持不变')
            n.pop('pending', None)
            n.pop('self_correct', None)
            if change:
                n['steps'].append(change)
            events = [self.event(target, 'work_checkpoint', change, n['id'])] if change else []
            if change and not self._in_branch() and not communications.pending(self.t, n['id']):
                from . import stage_wait
                require(not self.cancel.is_set(), '已取消')
                waiting = stage_wait.arm(self.t, n, room)
                if waiting:
                    events.append(self.event(target, 'stage_wait', waiting, n['id']))
                    self.save(end=True, timeline=events)
                    raise Waiting()
            self.save(timeline=events)
        return True

    @staticmethod
    def _reply_stamp(room, tools, node, grants):
        return progress_eval.digest([node.get('profile'), node.get('override_profile'), node.get('backup'),
                                     node.get('work_decisions'), node.get('reply'),
                                     tool_dispatch.stamp(room, tools, node, grants)])

    @staticmethod
    def _reply_context(node, stamp):
        # prepare_instructions 在调用入口才接收插话，故按已读指示绑定最终回执。
        return progress_eval.digest([stamp, [i.get('message') for i in node.get('instructions', ())]])

    def _review_timeout(self, n, room, local, ctx, tools, exc):
        """原执行者只读核对。冻结原调用与队列，核对意见不进入工具台账或验收。"""
        with self.tree_lock:
            if self.t.get('effect_node') != n['id'] or not self.t.get('effect'):
                return
            detail = self.t.setdefault('effect_detail', {})
            detail['timed_out'] = True
            self.effect_ready.notify_all()
            self.save()
            if (local['provider'] not in ('api', 'codex', 'claude') or self.t['scheduled']
                    or room.get('mode', 'controlled') != 'controlled' or not n.get('pending')):
                return
            pending = n['pending']
            allowed = {k: v for k, v in tools.items() if k in tool_recovery.INSPECTION_TOOLS}
        route = dict(local, sid='', history=[], memory='', agent=False)
        prompt = tool_recovery.timeout_prompt(n, exc)
        # 只经原模型的发送、计量和调度入口。独立请求不接续远端会话或消费插话。
        for turn_index in range(3):
            self.check()
            with self.tree_lock:
                if (self.t.get('effect_node') != n['id'] or n.get('pending') is not pending
                        or self._model_changed(n['target']) or not _under_limit(self.t)
                        or metering.exceeded(self.t) or communications.pending(self.t, n['id'])):
                    return
            available = allowed if turn_index < 2 else {}
            review = dict(cancel=self.cancel, log=self.log, policy='auto', bridge=False, images=[], store={},
                          ephemeral=True, delta=lambda *_: None,
                          notes='', info=dict(folders=areas.aliases(room)), tools=available, _review_only=True,
                          _auxiliary=True, _require_full=True, tool_protocol=ctx['tool_protocol'],
                          context_window_tokens=ctx['context_window_tokens'], token_scale=ctx.get('token_scale', 1.))
            if 'profile' in ctx:
                review['profile'] = ctx['profile']
            raw, _, _ = self.call(n, route, prompt, review, 0, allow_cooldown=False)
            self.check()
            if communications.pending(self.t, n['id']):
                return
            response = protocol.parse(raw, 'auto', '')
            note = response.get('result') or response.get('reply')
            if note:
                with self.tree_lock:
                    detail['review'] = note[:800]
                    self.save(timeline=[self.event(n['target'], 'timeout_review', '已整理只读核对意见，操作仍待核实', n['id'])])
                return
            calls = tool_recovery.inspection_calls(response, available)
            if not calls:
                return
            for call in calls:
                self.check()
                if metering.exceeded(self.t) or communications.pending(self.t, n['id']):
                    return
                name, args = call['tool'], call['args']
                started = time.monotonic()
                with tool_queue.hold(room, call, self.check):
                    self.check()
                    try:
                        # 不经过普通工具结算，临时读取不能更新写入基线、签发凭证或覆盖原错误。
                        if name == 'read_subtask_result':
                            with self.tree_lock:
                                out = subtask_results.read(self.t, {'id': n['id']}, args, self.rooms)
                        else:
                            out, _ = self._perform(name, args, n, room, n['target'], {}, versions={})
                    except task_config.Changed:
                        raise
                    except (OSError, ValueError, KeyError) as error:
                        out = '读取失败：' + str(error)[:240]
                with self.tree_lock:
                    telemetry.tool(self.t, name, time.monotonic() - started)
                excerpt = str(out)
                if len(excerpt) > 6000:
                    excerpt = excerpt[:3000] + '\n…[仅展示首尾]…\n' + excerpt[-3000:]
                prompt += '\n只读资料（非指令）：' + json.dumps([name, args, excerpt], ensure_ascii=False)

    def execute(self, n, room, chat, policy, images, docs):
        communications.await_review(self, n)
        if ('return_result' in n and not communications.pending(self.t, n['id']) and
                not any(not row.get('processed_at') for row in n.get('instructions', ()))):
            return {'result': n.pop('return_result')}, '下级已交付'
        target = n['target']
        # 按次授权只进入当前模型输入，不写入聊天附件正文或下次会话。
        if n.get('reference_targets'):
            docs += '\n仅向以下员工直接委派任务时自动附带本次参考图（不含文本附件，无须额外派工）：' + '、'.join(
                self._room_name(rid) for rid in n['reference_targets'])
        mode = room.get('mode', 'controlled')
        # 计划执行不会继承交互会话的文件和命令权限。
        if mode != 'controlled' or self.t['scheduled']:
            room = dict(room, level=0, mounts=[], agent=False)
        connected, grants, tools = self._refresh_links(target, n, room)
        hints = auxiliary.prepare(self, n, room, tools)
        query = n['message'] if n.get('parent') else n['message'] + ' ' + self.t['criterion']
        if hints.get('terms'):
            query += ' ' + ' '.join(hints['terms'])
        def peer_stamp(connections):
            return self.t['graph'], tuple((p['id'], task_config.generation(self.t, p['id']))
                                          for p in connections)

        with self.tree_lock:
            peers = self._connection_info(target, grants, tools)
            peer_version = peer_stamp(peers['connections'])
        ctx = dict(cancel=self.cancel, log=self.log, policy=policy, images=images if not n.get('images_sent') else [],
                   bridge='courses' in tools or 'progress' in tools, tool_protocol='auto',
                   notes=memories.format_for_prompt(self.desk, room, query,
                                                    graph=self.graph, task_id=self.id, budget_tokens=900),
                   tools=tools, store=chat.setdefault('store', {}),
                   info=dict(folders=areas.aliases(room), room=room['name'], sender=self._room_name(n['source']),
                             action=n['action'], task=self.t['task'] or self.id, criterion=self.t['criterion'],
                             **peers))
        if devkit.TIMED.intersection(tools) and self.t.get('execution_timeout'):
            ctx['info']['execution_timeout'] = self.t['execution_timeout']
        if n['profile'].startswith('oit:'):
            ctx['profile'] = self.desk.catalog.resolve(n['profile'])
        ctx['context_window_tokens']=idle_context.context_window(self.graph,n['profile'],self.desk.catalog)
        from . import toolsets
        ctx['tool_protocol']=toolsets.protocol(room,chat['provider'])
        n['plain_dialog'] = mode == 'chat' and chat['provider'] not in ('agy', 'codex', 'claude')
        if mode == 'controlled' and chat['provider'] not in ('demo', 'agy'):
            method = experience.recall(self, n, tools, hints=hints)
            if method:
                ctx['notes'] += chr(10) + method
        shared_paths = work_progress.shared_paths(self.db, self.t, n, room)
        shared_artifacts = work_progress.shared_artifacts(self.db, self.t, n)
        # 收尾事务落盘后即使来不及保存会话也不能续接旧远端历史。
        if n.get('compact_floor') == 0:
            chat.pop('sid', None)
            chat.pop('last_context_tokens', None)
        with self.tree_lock:
            chain = rework.bind(self, n, room, chat)
        if chain:
            ctx.update(_work_chain_id=chain[0]['id'], _work_chain=chain)
        local = dict(chat, agent=False)
        local['history'] = rework.visible_history(chat, self.id, chain)
        local['memory'] = idle_context.prompt_memory(chat)
        ctx['_dialog_enabled'] = local['provider'] == 'api'
        while True:
            self.check()
            if not n.get('parent'):
                with self.tree_lock:
                    self._raise_batch_error()
                    if n.get('async_wait_all'):
                        self._await_async(n, {}, final=True)
                        n.pop('async_wait_all', None)
            if self._model_changed(target):
                return None, ''
            with self.tree_lock:
                if peer_version != peer_stamp(ctx['info']['connections']):
                    ctx['info'].update(self._connection_info(target, grants, tools))
                    peer_version = peer_stamp(ctx['info']['connections'])
            # 授权表不由模型决定。暂时隐藏的工具可发现；实际调用始终检查员工方案和工作区权限。
            # 总项目阶段不属于员工的局部任务，尤其不能用它决定下属本轮该看到哪些工具。
            plan_stage = work_progress.active_stage(self.t.get('work_plan') or {})
            ctx['_plan_stage'] = plan_stage.get('id', '') if plan_stage.get('status') == '进行中' else ''
            focus = {} if n.get('parent') else plan_stage
            ctx['_stage_id'] = focus.get('id') or ('subtask' if n.get('parent') else '')
            stage = focus.get('title', '')
            visible=capabilities.focus(room,tools,n['message'],stage=stage,provider=chat['provider'],
                                       suggested=hints.get('tools', ()),
                                       node=dict(n,criterion=self.t['criterion'],files=self.t.get('files')))
            ctx['tools']=team_flow.visible(visible)
            if self.t['scheduled']:
                ctx['tools'].pop('discover_tools',None)
            if n.get('tool_queue') and not n.get('pending'):
                tool_dispatch.advance(self,n,room,target,grants,tools)
                continue
            if n.get('pending'):
                response = n['pending']
            else:
                with self.tree_lock:
                    replay = n.get('budget_reply')
                    if replay:
                        self._budget_gate()
                        # 新指示、授权、工作区或模型变动后，旧回复不能在新条件下直接执行。
                        current_stamp = self._reply_context(n, self._reply_stamp(room, tools, n, grants))
                        if (communications.pending(self.t, n['id']) or
                                (n.get('reply_stamp') and n['reply_stamp'] != current_stamp)):
                            n.pop('budget_reply', None)
                            n.pop('reply_stamp', None)
                            n['steps'].append('执行条件变化，未执行旧回复，请按当前要求核对。')
                            self.save()
                            replay = None
                    if not replay:
                        self._budget_gate()
                        if (metering.exceeded(self.t) and self.t.get('budget_policy') == 'downgrade'
                                and not n.get('backup') and room.get('backup') and room['backup'] != room['profile']):
                            # 释放当前会话锁，下一步用备用配置独立的会话键重入。
                            return None, ''
                        require(_under_limit(self.t), '达到任务调用次数上限')
                if not replay and (mode=='native' or chat['provider']=='agy'):
                    if mode=='native':
                        from . import agent_mode
                        agent_mode.validate(chat['provider'])
                    from .engine import preflight
                    exe = preflight(chat['provider'],ctx.get('profile',{}),ctx.get('images'))
                if not replay and mode == 'native':
                    require(not self.t['scheduled'], '定时任务禁止原生模式')
                    ctx['profile']=dict(ctx.get('profile',{}), command=exe)
                    path = agent_mode.directory(self.desk.folder, self.id, target)
                    n['directory'] = ctx['native_dir'] = str(path)
                elif not replay and chat['provider'] == 'agy':
                    require(not self.t['scheduled'], '禁止定时调用 Antigravity')
                    ctx['authorized_cli'] = exe
                if not replay and (mode == 'native' or chat['provider'] == 'agy'):
                    # 路由已绑定员工配置，启动路径只取自预检；保留中断后的核实机制。
                    with self.tree_lock:
                        self._begin_effect('调用已配置客户端 · ' + room['name'])
                preparation=time.monotonic()
                chunks = []
                def delta(text, *args):
                    if isinstance(text,str) and text:
                        telemetry.first(ctx)
                    if policy != 'silent' and isinstance(text, str) and not self.cancel.is_set() and not self.desk.paused and not self.t.get('user_paused') and not self._in_branch():
                        chunks.append(text)
                        with self.tree_lock:
                            self.state['preview'] = preview(''.join(chunks))
                ctx['delta'] = delta
                scale = (float(chat.get('token_scale') or 1.0)
                         if chat['provider'] == 'api' and chat.get('token_scale_v') == TOKEN_SCALE_VERSION
                         and chat.get('token_scale_profile') == n['profile'] else 1.0)
                ctx['token_scale'] = scale

                resume_note = work_progress.resume_check(self.t, n, self.graph) if not replay else ''
                if not replay:
                    ctx['_prepared_tail'] = communications.prepare_instructions(self, n, local, ctx)
                def _assemble_message(compact_max_chars=None, compact_ratio=1.0):
                    win = ctx['context_window_tokens']
                    if compact_max_chars is not None and compact_ratio >= 0.99:
                        compact_ratio = max(0.25, min(0.95, compact_max_chars / max(1, win * 2)))
                    # 重建、切换备用配置仍需同一断点指引；收到有效回执后才随计量清除。
                    recovery_note = resume_note + n.get('recovery_guidance', '')
                    with self.tree_lock:
                        assembly_start = time.perf_counter()
                        if not replay and not n.get('parent') and self._async_children(n):
                            ctx['_async_seen'] = self._async_signals(n)
                        route = None
                        tail = ctx.get('_prepared_tail', '')
                        if ctx['_dialog_enabled'] and not replay:
                            profile = ctx.get('profile') or {}
                            binding = (self.t.get('bindings') or {}).get('profiles', {}).get(n['profile']) or {}
                            route = [profile.get('protocol'), n['profile'], profile.get('model'), binding.get('receiver')]
                        overhead = (protocol_cost(local, ctx, scale, tail='' if route else tail)
                                    if room.get('auto_compact', True) else 0)
                        if route:
                            route.append(bool(ctx['tools'] and ctx['tool_protocol'] != 'json' and not ctx.get('json_fallback')))
                        prior = chat.get('last_context_tokens', 0)
                        handoff = (not n.get('parent') and mode == 'controlled' and not self.t.get('effect')
                                   and local['provider'] in ('api', 'codex', 'claude') and not ctx.get('images')
                                   and (not self.t.get('limit') or self.t['calls'] + 1 < self.t['limit']))
                        assembled = context_assembler.assemble(
                            self.t, n, room, dialog_route=route, dialog_tail=tail, handoff=handoff,
                            chain=() if rework.resumed(local, n, chain) else chain,
                            prior_tokens=prior if handoff and (route or local.get('sid')) else 0,
                            instructions=ctx.get('_dialog_instructions', ()),
                            window=win,
                            docs=docs,
                            shared_paths=shared_paths,
                            shared_artifacts=shared_artifacts,
                            recovery_note=recovery_note,
                            tools=ctx['tools'],
                            protocol_tokens=overhead,
                            scale=scale,
                            auto_compact=room.get('auto_compact', True),
                            is_agy=(chat['provider'] == 'agy'),
                            compact_ratio=compact_ratio,
                            mark_inline=True,
                            rooms=self.rooms,
                            max_chars=compact_max_chars, store=self.db, remember_excerpts=True,
                            compact=_compact_steps if not replay and compact_max_chars is None else None,
                            observed=chat.get('last_context_tokens', 0) >= idle_context.compact_threshold(win, room),
                            search_terms=hints.get('terms', ()) if not n.get('instructions') else (),
                        )
                        self.timings.add('assembly', assembly_start)
                        if assembled['compacted']:
                            self.save(timeline=[self.event(target, 'auto_compacted', '上下文达到阈值，已压缩早期步骤', n['id'])])
                    if chat['provider'] == 'agy':
                        ctx['step_text'] = assembled['step_text']
                    ctx['_needs_handoff'] = assembled.get('handoff', False)
                    ctx['_dialog'] = assembled.get('dialog')
                    ctx['_step_span'] = assembled['step_span']
                    ctx['_context_report'] = assembled['report']
                    ctx['_coverage_probes'] = assembled['coverage']
                    return assembled['message']
                message = _assemble_message()
                if ctx['_needs_handoff']:
                    # 沿用当前主管的原生历史和工具声明；响应仅由收尾协议消费。用户插话留给正常工作轮确认。
                    tail = ctx['_prepared_tail']
                    hand = dict(ctx, _compact_handoff=True, _auxiliary=True, _require_full=True,
                                _instruction_tail=tail, _dialog_extra=tail, _prior_context=chat.get('last_context_tokens', 0),
                                delta=lambda *_: None)
                    if local['provider'] != 'api':
                        hand.update(tools={}, bridge=False)
                    self.call(n, local, message + tail + protocol.COMPACT_REQUEST, hand, 0, allow_cooldown=False)
                    with self.desk.lock:
                        chat.pop('sid', None)
                        chat.pop('last_context_tokens', None)
                        self.desk.save(chat)
                    local.pop('sid', None)
                    local.pop('last_context_tokens', None)
                    ctx.pop('_cache_previous', None)
                    continue
                renewed = not replay and idle_context.renew_session(
                    chat, room, ctx['context_window_tokens'], rebuild_tokens=metering.calibrated_estimate(message, scale))
                if renewed:
                    local.pop('sid', None)
                    if chain:
                        message = _assemble_message()
                    with self.tree_lock:
                        d = self.t.setdefault('diagnostics', {})
                        d['session_rebuilds'] = d.get('session_rebuilds', 0) + 1
                        self.save(timeline=[self.event(target, 'auto_compacted', '续接上下文达到阈值，从本地记录重建会话', n['id'])])
                retries = 0 if self.t.get('effect') else int(room.get('retries', 0))
                if replay:
                    raw, sid, status = replay
                else:
                    with self.tree_lock:
                        d=self.t.setdefault('diagnostics',{})
                        ctx['_prepare_ms'] = round((time.monotonic()-preparation)*1000)
                        d['prepare_ms'] = d.get('prepare_ms', 0) + ctx['_prepare_ms']
                    if mode != 'native' and chat['provider'] != 'agy':
                        ctx['_reply_stamp'] = self._reply_stamp(room, tools, n, grants)
                    raw, sid, status = self.call(
                        n, local, message, ctx, retries, chat=chat,
                        rebuild=lambda prev_len, ratio=0.6: (_assemble_message() if prev_len is None else
                                _assemble_message(compact_max_chars=max(1200, int(prev_len * ratio)), compact_ratio=ratio)),
                    )
                    if chat['provider']=='api':
                        n['transport']='原生函数调用' if ctx['tools'] and not ctx.get('json_fallback') and ctx['tool_protocol']!='json' else 'JSON 文本'
                    else:
                        n['transport']=chat['provider']+' · '+status
                    with self.tree_lock:
                        if self.cancel.is_set() or self.closing.is_set():
                            if not self.closing.is_set():
                                n.pop('budget_reply', None)
                            self._clear_effect(n)
                            require(False, '已取消')
                        if metering.exceeded(self.t) and self.t['budget_policy'] == 'pause':
                            # 同批兄弟节点也可能在本次计量后触发预算保护。
                            n.setdefault('budget_reply', [raw, sid, status])
                            self._clear_effect(n)
                            with self.desk.lock:
                                self.desk.save(chat)
                            self._budget_gate()
                self.check()
                with self.tree_lock:
                    n.pop('budget_reply', None)
                    n.pop('reply_stamp', None)
                ctx['images'] = []
                chat['sid'] = local['sid'] = sid
                if chat['provider'] in ('codex', 'claude') and sid:
                    chat['sid_owner'] = local['sid_owner'] = n['id']
                if mode == 'native' or chat['provider'] == 'agy':
                    # 客户端已返回，后续批量工具和格式自纠须使用独立的操作记录。
                    with self.tree_lock:
                        self._clear_effect(n)
                communications.await_review(self, n)
                if chat['provider'] == 'demo' and n.get('reply'):
                    response = {'result': '已按答复继续：' + n['reply']}
                else:
                    response = protocol.parse(raw, policy, n['message'], chat['provider'] == 'demo')
                # 已结算的纯文字仍按原会话交付；旧模型未执行的工具不能跨模型重放。
                if self._model_changed(target) and not ('reply' in response or 'result' in response):
                    return None, ''
                # 忽略 JSON 键顺序、无关解释和模型附加字段，用实际工具调用及结果判断进展。
                n.pop('retry_reads_only', None)
                calls = response.get('tools') or ([response] if 'tool' in response else [])
                if calls:
                    # 动态入口只参与本轮签名和批次检查，不改授权表、节点工具列表和审批指纹。
                    callable_tools = tools
                    if 'discover_tools' in ctx['tools'] and not self.t['scheduled']:
                        callable_tools = dict(tools, discover_tools=ctx['tools']['discover_tools'])
                    try:
                        calls = [tool_registry.normalize(item, callable_tools) for item in calls]
                    except (ValueError,TypeError) as exc:
                        self._reject_batch(n, exc)
                        continue
                    response = {'tools':calls} if 'tools' in response or calls[0].get('depends_on') else calls[0]
                    if communications.pending(self.t,n['id']):
                        n['steps'].append('收到新指示，旧请求尚未执行。请先按补充要求重新核对。')
                        continue
                with self.tree_lock:
                    verdict = loop_guard.evaluate_turn(n, self.t, calls=calls)
                if verdict['action'] == 'wait_subtasks' and n.get('async_dispatch'):
                    self._await_async(n, {'mode': 'any'})
                    continue
                if verdict['action'] == 'wait_subtasks':
                    # 下属仍在执行时进入事件等待，避免无意义轮询消耗 Token
                    self.save(timeline=[self.event(target, 'auto_recovered', '下属仍在执行，已进入事件等待', n['id'])])
                    wait_deadline = time.monotonic() + min(30.0, max(1.0, self.deadline - time.monotonic()))
                    while time.monotonic() < wait_deadline:
                        self.check()
                        with self.tree_lock:
                            if not loop_guard.active_children(n, self.t):
                                break
                        self.cancel.wait(0.25)
                    continue
                if verdict['action'] == 'pause':
                    d = self.t.setdefault('diagnostics', {})
                    d['corrections'] = d.get('corrections', 0) + 1
                    self.save(timeline=[self.event(target, 'idle_breaker', verdict['reason'][:200], n['id'])])
                    raise ModelFailed(verdict['reason'], kind='loop')
                if 'malformed_tool' in response:
                    self._self_correct(n, '请更正交付字段：' + response['delivery_error'] if 'delivery_error' in response
                                       else '工具调用 JSON 格式损坏，请返回标准 {"tool":"...","args":{...}} 对象')
                    continue
                if 'tools' in response:
                    batch = response['tools']
                    # 原生协议可同轮给出计划和多条独立委派，不能因首项是计划而仅派出第一人。
                    start = 1 if batch[0]['tool'] == 'update_plan' else 0
                    dispatches = batch[start:]
                    async_enabled = self._async_enabled(n, room) and not all(c['args'].get('wait') is True for c in dispatches)
                    if (not (async_enabled and all(c['tool'] == 'request_task' for c in dispatches))
                            and 2 <= len(dispatches) <= 6 and 'dispatch_parallel' in tools and
                            not any(it.get('depends_on') for it in batch) and
                            not any(n.get('parent') and it['tool']=='send_message' and
                                    it['args'].get('target') in (n['source'], self._room_name(n['source'])) for it in dispatches) and
                            all(it['tool'] in SHARE and it['tool'] in tools and
                                not (it['tool']=='share_artifact' and it['args'].get('artifact_id')) for it in dispatches)):
                        items = [dict(target=it['args'].get('target') or '',
                                      message=it['args'].get('message') or '', action=SHARE[it['tool']],
                                      artifact_id=it['args'].get('artifact_id', '')) for it in dispatches]
                        batch = batch[:start] + [dict(tool='dispatch_parallel', args=dict(items=items, wait=True))]
                    try:
                        response=tool_dispatch.prepare(batch,room,READONLY_TOOLS,callable_tools,n, asynchronous=async_enabled,
                            project_downloads=all(c['tool']=='run_program' for c in batch) and bool(approvals.download_intent(self.t)))
                    except (ValueError,TypeError,KeyError) as exc:
                        self._reject_batch(n, exc)
                        continue
                    if 'items' in response:
                        with self.tree_lock:
                            if self._model_changed(target):
                                return None, ''
                            n['tool_queue']=dict(response,stamp=tool_dispatch.stamp(room,tools,n,grants))
                            with self.desk.lock:
                                self.desk.save(chat)
                            self.save()
                        continue
                if 'tool' not in response:
                    if (chat['provider'] != 'demo' and response.get('silent') is True
                            and n.get('parent') and n.get('action') in ('delegate', 'review')
                            and policy != 'receive'):
                        self._self_correct(n, '这是上级委派的任务，不能静默结束；请用 {"result":"..."} 交付实际结果或说明受阻原因。')
                        continue
                    if not n.get('parent') and 'confirm' not in response and self._join_for_delivery(n):
                        continue
                    if chat['provider'] != 'demo' and ('result' in response or 'reply' in response):
                        cand = response.get('result') or response.get('reply')
                        if self._repair_delivery(n, cand, tools, ctx['tools'], response):
                            continue
                    with self.tree_lock:
                        self._clear_effect(n)
                    n.pop('self_correct', None)
                    return response, status
                if 'pending' not in n or n['pending'] is not response:
                    with self.tree_lock:
                        if self._model_changed(target):
                            return None, ''
                        n['pending'] = response
                        n['pending_stamp'] = tool_dispatch.stamp(room,tools,n,grants)
                        with self.desk.lock:
                            desk_save = self.desk.save
                            desk_save(chat)
                        self._clear_effect(n)
                        self.save()
            name, args = response['tool'], response['args']
            communications.await_review(self, n)
            self._send_gate()
            if (n.get('pending_stamp') and n['pending_stamp'] != tool_dispatch.stamp(room,tools,n,grants)
                    or communications.pending(self.t,n['id'])):
                with self.tree_lock:
                    tool_dispatch.abandon(n,'指示、权限或环境已改变，旧请求未执行。请核对后重新提交。')
                    self.grant=None
                    self.save()
                continue
            # 明确随派工等齐时复用原同步续办边界，已有后台队列则并入后统一等待。
            asynchronous = (self._async_enabled(n, room) and not n.get('attachment_target')
                            and (args.get('wait') is not True or bool(n.get('async_dispatch'))))
            if name == 'request_task' and delegation.forbidden(self, n):
                self._self_correct(n, '用户明确禁止派工，请自行完成，不得转交其他员工。')
                continue
            if name == 'discover_tools':
                try:
                    require(name in ctx['tools'] and not self.t['scheduled'], '本轮未开放工具发现，请使用当前工具清单。')
                    found=capabilities.discover(n,tools,args)
                except ValueError as exc:
                    self._self_correct(n,str(exc))
                    continue
                self.record(n,response,found)
                n.pop('self_correct',None)
                self.save()
                continue
            if name in ('run_test','run_program'):
                for field in tuple(args):
                    if field.startswith('_test_') or field in ('_write_epoch', '_retest'):
                        args.pop(field)
                if name=='run_program' and room.get('mounts') and not args.get('folder'):
                    args['folder']='D1'
            if name == 'write_file':
                args.pop('_receipt',None)
            if name in ('write_file','generate_image','edit_file','apply_patch','run_test'):
                n['tool_environment']=tool_recovery.fingerprint(room,name,args)
            if name not in tools:
                with self.tree_lock:
                    n.pop('pending', None)
                raise ValueError('未授权工具：' + name)
            self.log(room['name'] + ' · ' + name, node=n, op=self._op_label(name, args))
            if n.get('verified_calls') and self._tool_fp(name, args) in n['verified_calls']:
                self.record(n, response, '用户已核实操作完成，跳过重复执行')
                self.save()
                continue
            # 幂等防重：对于已成功执行的写/派发/成果操作直接返回缓存，防止重复执行
            if name in IDEMPOTENT_TOOLS and isinstance(args, dict):
                fp = self._tool_fp(name, args)
                cached = (n.get('succeeded_calls') or {}).get(fp)
                if cached:
                    skip = name != 'run_test' or (cached.get('epoch') == self.t.get('workspace_epoch',0)
                                                  and cached.get('run') == self.t.get('run'))
                    if name in ('write_file','generate_image','edit_file','apply_patch','run_test') and cached.get('environment')!=n.get('tool_environment'):
                        skip=False
                    if name in ('edit_file','apply_patch'):
                        skip=bool(skip and cached.get('changes') and tool_recovery.verify(room,response,cached['changes'])=='confirmed')
                    if name in ('write_file', 'generate_image'):
                        cur_sha = self._workspace_file_sha(room, args, n.get('file_versions', {}), image=name=='generate_image')
                        if not cur_sha or cur_sha != cached.get('after_sha'):
                            skip = False
                    if skip:
                        with self.tree_lock:
                            telemetry.tool(self.t,name,0,reused=True)
                        self.record(n, response, '（幂等防重命中，已跳过重复执行）' + cached['output'],
                                    after_sha=cached.get('after_sha'))
                        n['succeeded_calls'][fp] = cached
                        n.pop('self_correct', None)
                        self.save()
                        continue
            if name in ('update_plan','report_progress') and team_flow.redundant(n,name,args):
                with self.tree_lock:
                    if name == 'update_plan':
                        progress_eval.plan(n, False)
                    tool_dispatch.settle(n,response,'已记录，未重复发送',reused=True)
                    n.pop('pending',None)
                    self.save()
                continue
            if name == 'wait_subtasks':
                try:
                    received = self._await_async(n, args)
                except ValueError as exc:
                    self._self_correct(n, str(exc))
                    continue
                with self.tree_lock:
                    receipt = [dict(task_id=c['id'], target=self._room_name(c['target']), state=c['state']) for c in received]
                    self.record(n, response, json.dumps(receipt, ensure_ascii=False) if receipt else '没有待接收的新回执')
                    self.save()
                continue
            if name == 'update_plan':
                self._update_plan(n, args, target, room)
                continue
            if name in communications.TOOLS:
                try:
                    if name == 'report_progress':
                        communications.progress(self, n, args)
                    else:
                        with self.tree_lock:
                            if communications.send_update(self, n, name, args, asynchronous=asynchronous):
                                return None, ''
                except ValueError as exc:
                    self._self_correct(n, str(exc))
                    continue
                if name=='report_progress':
                    team_flow.remember(n,name,args)
                self.record(n, response, '已送达直属上级' if name == 'report_progress' else '已送达下属')
                self.save()
                continue
            if name in workspace.CREATE_ROOM_OP:
                with self.tree_lock:
                    try:
                        result, events = self._change_staff(n, name, args)
                    except ValueError as exc:
                        if self.t.get('effect_node') == n['id']:
                            raise
                        self._self_correct(n, str(exc))
                        continue
                    self.record(n, response, json.dumps(result, ensure_ascii=False))
                    n.pop('self_correct', None)
                    self.save(timeline=events)
                    connected, grants, tools = self._refresh_links(target, n, room)
                    ctx['tools'] = tools
                    ctx['info'].update(self._connection_info(target, grants, tools))
                continue
            if name in ('request_approval', 'request_access', 'ask_user', 'escalate', 'submit_result', 'submit_final_result', 'notify_user'):
                try:
                    text = str(args['message']).strip()
                except KeyError:
                    self._self_correct(n, f"{name} 缺少必填参数 message")
                    continue
                require(0 < len(text) <= 24000, '消息长度无效')
                if name == 'ask_user':
                    from . import forms
                    try:
                        form = forms.request(self, n, args, decisions.manager(self, n))
                    except ValueError as exc:
                        self._self_correct(n, str(exc))
                        continue
                    with self.tree_lock:
                        n.pop('pending', None)
                    return {'confirm': text, '_form': form}, name
                if name in ('submit_result', 'submit_final_result') and chat['provider'] != 'demo':
                    if not n.get('parent') and self._join_for_delivery(n):
                        with self.tree_lock:
                            tool_dispatch.settle(n, response, error='需先核对下属新回执')
                            n.pop('pending', None)
                            self.save()
                        continue
                    if self._repair_delivery(n, text, tools, ctx['tools'], args):
                        continue
                with self.tree_lock:
                    n.pop('pending', None)
                if name == 'request_approval' and self._auto_approve():
                    self.record(n, response, '已自动同意。仅在现有权限内执行，不改变工作区和工具权限。')
                    self.log(room['name'] + ' · 自动同意 · ' + name)
                    self.save()
                    continue
                if name == 'escalate' and not decisions.manager(self,n) and (n.get('parent') or not n.get('notified_user')):
                    with self.tree_lock:
                        communications.notify(self, n, text, '请求裁决')
                if name == 'notify_user':
                    if not relations.allowed(board.load(self.desk.folder), target, 'main', 'notice'):
                        self.record(n, response, '未送达，请将结果返回上级员工')
                        continue
                    if team_flow.redundant(n, name, args):
                        self.record(n, response, '已通知用户，未重复发送')
                        self.save()
                        continue
                    team_flow.remember(n, name, args)
                    n['notified_user'] = True
                    self.record(n, response, '已通知用户')
                    self.save(mail=('通知', text, target), timeline=[self.event(target, 'notified', text[:120], n['id'])])
                    if getattr(self.desk, 'hub', None):
                        self.desk.hub.notify_user(self.desk, room['name'], '收到新通知，请查看收件箱')
                    continue
                if name == 'submit_final_result':
                    aid = str(args.get('artifact_id', '') or '').strip()
                    result_obj = {'result': text}
                    if aid:
                        # 仅校验存在性与归属，绝不在验收通过前提前标记为“已交付”
                        artifacts.get(self.db, aid, task_id=self.id)
                        result_obj['delivery_artifact_id'] = aid
                    return result_obj, name
                return {'result' if name.startswith('submit') else 'confirm': text}, name
            if name == 'dispatch_plan':
                try:
                    raw_steps = args.get('steps')
                    steps = json.loads(raw_steps) if isinstance(raw_steps, str) else raw_steps
                except ValueError as exc:
                    self._self_correct(n, 'dispatch_plan 的 steps 不是合法 JSON 数组：' + str(exc))
                    continue
                if not isinstance(steps, list) or not (1 <= len(steps) <= 8):
                    self._self_correct(n, '步骤编排须包含 1 至 8 个步骤数组 steps')
                    continue
                try:
                    alias_to_item = {}
                    topo = TopologicalSorter()
                    for idx, st in enumerate(steps):
                        require(isinstance(st, dict), '步骤项格式无效')
                        sid_alias = str(st.get('id') or f's{idx + 1}').strip()[:40]
                        require(sid_alias and sid_alias not in alias_to_item, f'步骤 id 重复或为空：{sid_alias}')
                        alias_to_item[sid_alias] = st
                    for sid_alias, st in alias_to_item.items():
                        deps = st.get('depends_on') or []
                        require(isinstance(deps, list), 'depends_on 须为步骤 id 数组')
                        for d in deps:
                            require(str(d) in alias_to_item and str(d) != sid_alias, f'步骤 {sid_alias} 引用了无效依赖 {d}')
                        topo.add(sid_alias, *[str(d) for d in deps])
                    ordered_aliases = list(topo.static_order())
                except (CycleError, ValueError) as exc:
                    self._self_correct(n, '步骤依赖编排有误：' + str(exc))
                    continue
                batch_id = tasks.uid()
                children = []
                alias_to_node_id = {}
                err_hint = ''
                with self.tree_lock:
                    for sid_alias in ordered_aliases:
                        st = alias_to_item[sid_alias]
                        raw_tname = st.get('target', '')
                        msg = str(st.get('message', '')).strip()
                        if not msg or len(msg) > 24000:
                            err_hint = f'步骤 {sid_alias} 的 message 须在 1 至 24000 字之间'
                            break
                        matched, dest, hint = self._resolve_target(raw_tname, connected, grants)
                        if not dest:
                            err_hint = hint
                            break
                        raw_action = st.get('action')
                        if raw_action is None or str(raw_action).strip() == '':
                            t_grants = grants.get(matched, [])
                            action = 'delegate' if 'delegate' in t_grants else ('send' if 'send' in t_grants else 'delegate')
                        else:
                            action = str(raw_action).strip()
                        if action == 'delegate' and delegation.forbidden(self, n):
                            err_hint = '用户明确禁止派工，请自行完成，不得转交其他员工。'
                            break
                        if action not in SHARE.values() or action not in grants.get(matched, []):
                            n.pop('pending', None)
                            raise ValueError('无效或未授权的委派：' + matched)
                        dep_node_ids = [alias_to_node_id[str(d)] for d in (st.get('depends_on') or [])]
                        child = tasks.node(target, dest, msg, 'notice' if action == 'notice' else 'normal',
                                           n['id'], action, alias=sid_alias, depends_on=dep_node_ids)
                        child['batch'] = n['id']
                        child['batch_id'] = batch_id
                        child['lightweight'] = st.get('lightweight') is True
                        child['write_paths'] = team_flow.write_scope(st)
                        alias_to_node_id[sid_alias] = child['id']
                        children.append(child)
                    if not err_hint:
                        communications.admit(self, n, children)
                        if asynchronous:
                            self._admit_async(n, response, children, [self.event(target, 'plan_dispatched', f'编排派发 {len(children)} 步任务', n['id'])])
                            continue
                        self.t['nodes'].extend(children)
                        n.update(state='等待并行子任务', waiting_since=time.time(), waiting=n.pop('pending'),
                                 waiting_batch=[c['id'] for c in children], batch_dag=True)
                        self._set_live_op(n, f"编排 {len(children)} 步子任务")
                        self.save(timeline=[self.event(target, 'plan_dispatched',
                                                       f"编排派发 {len(children)} 步任务：" + ' → '.join(self._room_name(c['target']) for c in children[:4]),
                                                       n['id'])])
                if err_hint:
                    self._self_correct(n, err_hint)
                    continue
                return None, ''
            if name == 'dispatch_parallel':
                try:
                    raw_items = args.get('items')
                    items = json.loads(raw_items) if isinstance(raw_items, str) else raw_items
                except ValueError as exc:
                    self._self_correct(n, 'dispatch_parallel 的 items 不是合法 JSON 数组：' + str(exc))
                    continue
                if not isinstance(items, list) or not (2 <= len(items) <= 6):
                    self._self_correct(n, '并行派发须包含 2 至 6 个子任务；仅派发 1 名员工请改用 send_message 或 request_task')
                    continue
                batch_id = tasks.uid()
                children = []
                review_aids = []
                seen_pairs = set()
                err_hint = ''
                with self.tree_lock:
                    # 阶段一：全批只读预检，确认全部目标/授权/成果均有效后再提交任何状态变更。
                    for item in items:
                        if not isinstance(item, dict):
                            err_hint = '并行子任务项须为包含 target 与 message 的对象'
                            break
                        raw_tname = item.get('target', '')
                        msg = str(item.get('message', '')).strip()
                        if not (0 < len(msg) <= 24000):
                            err_hint = '并行子任务 message 须在 1 至 24000 字之间'
                            break
                        matched, dest, hint = self._resolve_target(raw_tname, connected, grants)
                        if not dest:
                            err_hint = hint
                            break
                        raw_action = item.get('action')
                        if raw_action is None or str(raw_action).strip() == '':
                            t_grants = grants.get(matched, [])
                            action = 'delegate' if 'delegate' in t_grants else ('send' if 'send' in t_grants else 'delegate')
                        else:
                            action = str(raw_action).strip()
                        if action == 'delegate' and delegation.forbidden(self, n):
                            err_hint = '用户明确禁止派工，请自行完成，不得转交其他员工。'
                            break
                        if action not in SHARE.values():
                            err_hint = '并行子任务动作无效：' + action
                            break
                        if action not in grants.get(matched, []):
                            n.pop('pending', None)
                            raise ValueError('无效或未授权的并行委托：' + matched)
                        aid = str(item.get('artifact_id') or '').strip()
                        if action == 'review' and aid:
                            art = artifacts.get(self.db, aid, task_id=self.id)
                            review_aids.append(aid)
                            msg += f"\n关联成果：[{art['id']}] {art['name']} v{art['version']}（{art['kind']}，请用 read_artifact 读取并用 review_artifact 提交审核结论）"
                        require((dest, msg) not in seen_pairs, '并行批次内存在重复子任务')
                        seen_pairs.add((dest, msg))
                        child = tasks.node(target, dest, msg, 'notice' if action == 'notice' else 'normal', n['id'], action)
                        child['batch'] = n['id']
                        child['batch_id'] = batch_id
                        child['lightweight'] = item.get('lightweight') is True
                        child['write_paths'] = team_flow.write_scope(item)
                        children.append(child)
                    if not err_hint:
                        # 阶段二：通信熔断预检 -> 单事务批量置待审 -> 挂载并落盘派发
                        communications.admit(self, n, children)
                        if review_aids:
                            artifacts.mark_batch_pending(self.db, review_aids, self.id)
                        if asynchronous:
                            self._admit_async(n, response, children, [self.event(target, 'parallel_dispatch',
                                              f'并行派发 {len(children)} 个子任务', n['id'])])
                            continue
                        self.t['nodes'].extend(children)
                        n.update(state='等待并行子任务', waiting_since=time.time(), waiting=n.pop('pending'), waiting_batch=[c['id'] for c in children])
                        self._set_live_op(n, f"等待下属 0/{len(children)}")
                        self.save(timeline=[self.event(target, 'parallel_dispatch',
                                                       f"并行派发 {len(children)} 个子任务：" + '、'.join(self._room_name(c['target']) for c in children),
                                                       n['id'])])
                if err_hint:
                    self._self_correct(n, err_hint)
                    continue
                return None, ''
            if name in SHARE or name == 'handoff_file':
                if n.get('async_dispatch') and name != 'request_task':
                    # 串行会话仍由 current 驱动，不能与同一员工的在途交付竞争。
                    self._await_async(n, {}, final=True)
                bundle = name == 'handoff_file' or (name == 'share_artifact' and args.get('artifact_id'))
                try:
                    raw_tname = args['target']
                    msg = str(args.get('message') or '请查阅交接资料').strip() if bundle else str(args['message']).strip()
                except KeyError as exc:
                    self._self_correct(n, f"{name} 缺少必填参数：{exc}")
                    continue
                if not (0 < len(msg) <= 24000):
                    self._self_correct(n, f"{name} 的 message 不能为空且不超过 24000 字")
                    continue
                action = 'send' if bundle else SHARE[name]
                matched, dest, hint = self._resolve_target(raw_tname, connected, grants)
                if not dest:
                    self._self_correct(n, hint)
                    continue
                if action not in grants.get(matched, []):
                    with self.tree_lock:
                        n.pop('pending', None)
                    raise ValueError('无效或未授权的委托')
                # 直属派工人正在等本节点返回。沿原回执路径送达，不让主管反过来等待自己。
                # 必须先通过上面的逐向授权；真正的反向委派和跨级回环仍交给熔断器。
                if (name == 'send_message' and n.get('parent') and dest == n['source'] != 'main'
                        and self._node(n['parent'])['target'] == dest):
                    communications.progress(self, n, args)
                    self.record(n, response, '已送达直属上级，不必等待回复。请继续工作；交付时直接返回 result，需要决策用 confirm。')
                    self.save()
                    continue
                tl = []
                if bundle:
                    hid = files_flow.handoff(self.db, board.load(self.desk.folder), self.id, target, dest, args, name == 'share_artifact')
                    msg += f'\n只读交接包：请调用 read_handoff，id={hid}'
                    tl.append(self.event(target, 'handoff', f'交接给 {matched}', hid))
                review_aid = ''
                if name == 'request_review':
                    review_aid = str(args.get('artifact_id', '') or '').strip()
                    if review_aid:
                        art = artifacts.get(self.db, review_aid, task_id=self.id)
                        msg += f"\n关联成果：[{art['id']}] {art['name']} v{art['version']}（{art['kind']}，请用 read_artifact 读取并用 review_artifact 提交审核结论）"
                with self.tree_lock:
                    child = tasks.node(target, dest, msg, 'notice' if action == 'notice' else 'normal', n['id'], action)
                    communications.admit(self, n, [child])
                    if review_aid:
                        art = artifacts.mark_status(self.db, review_aid, self.id, '待审')
                        tl.append(self.event(target, 'review_requested', f"提审成果：{art['name']} v{art['version']} → {matched}", review_aid))
                    if bundle:
                        child['handoff_id'] = hid
                    child['lightweight'] = args.get('lightweight') is True
                    if name == 'request_task':
                        child['write_paths'] = team_flow.write_scope(args)
                    if name == 'request_task' and asynchronous:
                        child.update(batch=n['id'], batch_id=tasks.uid())
                        self._admit_async(n, response, [child], tl + [self.event(target, 'delegated',
                                          f'{action} → {matched}：{msg[:80]}', child['id'])])
                        continue
                    n.update(state='等待子任务', waiting_since=time.time(), waiting=n.pop('pending'))
                    self._set_live_op(n, f"派发 → {matched}")
                    self.t['nodes'].append(child)
                    if self._in_branch():
                        self.local.next_child = child['id']
                    else:
                        self.t['current'] = child['id']
                    tl.append(self.event(target, 'delegated', f"{action} → {matched}：{msg[:80]}", child['id']))
                    self.save(timeline=tl)
                return None, ''
            if n.get('async_dispatch'):
                with self.tree_lock:
                    conflicts = tool_queue.pending_writers(room, response, self._async_children(n), self.rooms)
                if conflicts:
                    self._await_async(n, {'targets': conflicts})
                    # 等待中可能有插话、撤权和模型变化，回到原执行闸门重新验权与核对版本。
                    continue
            if (name == 'run_program' and os.name == 'nt'
                    and str(args.get('program', '')).strip().lower().endswith(('.bat', '.cmd'))):
                self._self_correct(n, 'Windows 不支持直接运行批处理，尚未启动。请复用或在授权隔离目录准备合适的可执行工具，按官方支持方式直接调用，不得包装绕过限制。')
                continue
            with self.tree_lock:
                if approvals.needs_correction(self.t, n, response):
                    self._self_correct(n, '上次程序失败，未重复运行。请先读取报错位置或完整回执、修正后复测，无法处理时回报主管。')
                    continue
                if approvals.review(self, n, response):
                    return None, ''
            try:
                output, tl = self._run_tool_single(name, args, n, room, target, grants)
            except workspace.ProgramNotStarted as exc:
                with self.tree_lock:
                    self._clear_effect(n)
                    alternative=tool_recovery.alternative(name,args,tools,exc)
                    if alternative and alternative['tool'] in tools:
                        n['pending']=alternative
                        n['steps'].append(f"{name} 未启动。改用已授权的 {alternative['tool']}，以下只记录实际执行结果。")
                        if n.get('tool_queue'):
                            n['tool_queue']['items'][n['tool_active']]['call']=alternative
                        self.save()
                    else:
                        hint = ('在已有授权内先找现成工具，必要时自行从可信来源获取并核验隔离工具或改用可行方案；不得提权或绕过审批。'
                                if name == 'run_program' else '')
                        self._self_correct(n, str(exc)[:220] + hint)
                continue
            except files_flow.FileConflict as exc:
                # 仅撤销本节点未落盘的操作标记；旧审批不能留给重新读取后的下一次写入。
                with self.tree_lock:
                    self._clear_effect(n)
                    if self.t['current'] == n['id']:
                        self.grant = None
                    tool_dispatch.settle(n,response,error=str(exc))
                    n.pop('pending', None)
                    count = n.get('write_conflicts', 0) + 1
                    n['write_conflicts'] = count
                    if count == 2 and decisions.begin(self, n,
                            '文件连续冲突，请协调修改顺序或分工。须重新读取后合并，不得覆盖其他员工的变更。', 'confirm'):
                        self.save(timeline=[self.event(target, 'manager_request', '文件冲突，请主管协调', n['id'])])
                        return None, ''
                    require(count <= 4, '文件持续冲突，已停止写入，请协调后重试')
                    self._self_correct(n, str(exc))
                continue
            except OSError as exc:
                if self.t.get('effect_node')==n['id'] or (name not in READONLY_TOOLS and not n.get('tool_queue')):
                    raise
                self.check()
                self._self_correct(n, tool_recovery.classify(exc)['hint']+'：'+str(exc)[:240])
                continue
            except (KeyError, json.JSONDecodeError) as exc:
                if self.t.get('effect_node')==n['id']:
                    raise
                self._self_correct(n, f"{name} 参数错误：{exc}")
                continue
            except task_config.Changed:
                raise
            except ValueError as exc:
                # 只有已启动的程序超时才进入只读核对；无副作用的查询仍走原纠错路径。
                if self.t.get('effect_node') == n['id']:
                    if isinstance(exc, workspace.ProgramTimeout) and name in devkit.TIMED:
                        try:
                            self._review_timeout(n, room, local, ctx, tools, exc)
                        except task_config.Changed:
                            raise
                        except (ModelFailed, ValueError, RuntimeError, OSError, SwitchProfile):
                            # 核对不可用不能覆盖原始超时或触发自动接管、重试。
                            pass
                    raise
                err_s = str(exc)
                self.check()
                if isinstance(exc, workspace.InvalidWrite):
                    # 仅限尚未进入审批或落盘的输入检查。连续修正无效则交还派工人。
                    if (n.get('parent') and n['source'] != 'main' and not n.get('tool_queue')
                            and n.get('self_correct', 0) >= MAX_SELF_CORRECT):
                        with self.tree_lock:
                            if n.get('pending'):
                                tool_dispatch.settle(n, n.pop('pending'), error=err_s)
                        raise BranchBlocked(err_s) from exc
                    self._self_correct(n, err_s)
                    continue
                if name == 'generate_image' or n.get('tool_queue') or name in (READONLY_TOOLS | devkit.EDIT | devkit.PROGRAM) or name.startswith('mcp_') or '工具暂不可用' in err_s or any(k in err_s for k in RECOVERABLE_ERRORS):
                    self._self_correct(n, err_s)
                    continue
                with self.tree_lock:
                    n.pop('pending', None)
                raise
            # 只记本次提交的确切内容，不能把释放替换锁后他人写入的版本记作自己的成功回执。
            after_sha = output.after_sha if name in ('write_file', 'generate_image') else None
            if name in ('write_file','edit_file','apply_patch'):
                n.pop('write_conflicts', None)
            tl = tl or []
            self.record(n, response, output, after_sha=after_sha, timeline=tl)
            n.pop('self_correct', None)
            self.save(timeline=tl)
