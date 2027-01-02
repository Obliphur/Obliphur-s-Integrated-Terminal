"""工具批次接入层。快照只保留在途参数，已完成项只存短回执；不另开任务。"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from . import capabilities, communications, devkit, dialog_history, downloads, tool_queue, tool_registry, tool_recovery
from .board import require


# 并行工作线程只执行无审批、无对话切换的工作区读取。其余操作沿用 Job 的授权和单步回执。
PARALLEL = frozenset(('list_files', 'read_file', 'search_code', 'search_files'))
LOCAL = PARALLEL | devkit.READ | devkit.EDIT | devkit.PROGRAM | {
    'write_file', 'create_artifact', 'run_test', 'run_program', 'update_plan'}
TERMINAL = frozenset(('success', 'failed', 'skipped'))


class ReadWriteConflict(ValueError):
    """只用于入队前纠偏，不能将本次读取视作同批写入的基线。"""


def _verification(call):
    # 仅用于只读尾段和恢复判断，不能加入 PARALLEL 绕开 Job 的逐项授权及主管审核。
    return capabilities.effect(call['tool'], call['args']) == 'R1'


def prepare(calls, room, readonly, tools, node, *, project_downloads=False, asynchronous=False):
    require(isinstance(calls, list) and 1 <= len(calls) <= 16
            and len(json.dumps(calls, ensure_ascii=False)) <= 1_000_000,
            '请减小批次大小，至少 1 项、最多 16 项。')
    names = [c['tool'] for c in calls]
    for i, name in enumerate(names, 1):
        require(name in tools, f'第 {i} 项 {name[:64]} 未授权，请按当前工具清单调整。')
    # 发现入口仅在本轮可见时由调用方加入；串行按序执行，不作为员工权限持久化。
    if 'discover_tools' in tools:
        readonly = readonly | {'discover_tools'}
    if 'read_file' in names:
        for i, call in enumerate(calls, 1):
            if call['tool'] in devkit.EDIT | {'write_file'} and not devkit.is_stat(call):
                raise ReadWriteConflict(f"第 {i} 项 {call['tool']} 与 read_file 冲突。请先单独提交读取，核对回执后另轮写入。")
    if len(calls) == 1 and not calls[0].get('depends_on') and names[0] not in LOCAL | readonly:
        return calls[0]

    # 先验证整批依赖，再确定自动执行边界。不能截掉含非法引用的尾段后执行前缀。
    queue = tool_queue.build(calls, room, readonly)
    items = queue['items']
    # 项目依赖允许集中列出同批站点、查询和文件类别；每一项仍受宿主下载解析器与执行前校验约束。
    if len(items) > 1 and all(name == 'run_program' for name in names):
        requests = [downloads.parse(room, c['args']) for c in calls]
        project = (project_downloads and not any(c.get('depends_on') for c in calls)
                   and all(r and r.group in ('查询', '依赖包', '校验文件') for r in requests))
        if (project or all(r and r.path and r.scope() == requests[0].scope() for r in requests)) and (
                len({r.path or (r.url, r.head) for r in requests}) == len(items)):
            queue['downloads_only'] = True
            return queue
    if asynchronous and set(names) & {'request_task', 'dispatch_plan', 'dispatch_parallel'}:
        # 仅放行与派工无依赖的读搜、计划和末尾显式等待。队列原序落账，原生调用 ID 不合并。
        safe_group = {'request_task', 'dispatch_plan', 'dispatch_parallel', 'update_plan'} | readonly
        if (all(name in safe_group or (name == 'wait_subtasks' and i == len(names)-1)
                for i, name in enumerate(names)) and not any(c.get('depends_on') for c in calls)):
            return queue
    safe = {'create_artifact', 'update_plan', 'write_file', 'edit_file', 'apply_patch'}
    boundary = next((i for i, row in enumerate(items) if not row['readonly'] and names[i] not in safe), None)
    if boundary is None:
        return queue
    program = names[boundary] in ('run_program', 'run_test', 'project_test', 'git', 'browser_test')
    stop = boundary + 1
    if program:
        while stop < len(items) and _verification(calls[stop]):
            stop += 1
    if stop < len(items):
        # 不能让同轮预生成的第二个程序/写入越过真实执行结果。保留编号和原因，
        # 明确只执行安全前缀；即便下一轮重试，也不能自动激活这些项目。
        require(boundary or stop > 1 or all(k == 'run_program' for k in names),
                f'请先单独提交首项 {names[0]}，核对回执后再继续；后续交互、写入或外部操作不能连跑。')
        if names[boundary] == 'run_program':
            fp = hashlib.sha256(json.dumps(calls[boundary]['args'], sort_keys=True).encode()).hexdigest()
            require(node.get('split_program') != fp, '已请求过同一程序，请先检查回执。')
            queue['split_program'] = fp
        for row in items[stop:]:
            row.update(state='skipped', outcome=dict(status='skipped', code='decision', error='需核对回执后重新决策'))
        queue['decision_from'] = stop
    if names[boundary] not in LOCAL | readonly:
        # 对话控制流在队列结算后交还原有 Job；不接受互相依赖的会话切换。
        require(not any(c.get('depends_on') for c in calls), '请单独提交交互或委派。')
        if not boundary:
            return calls[0]
        queue['continuation'] = calls[boundary]
        queue['items'] = items[:boundary]
        queue['order'] = [i for i in queue['order'] if i < boundary]
        queue['deferred'] = items[stop:]
    elif program:
        # 程序前所有项目都必须成功（包括程序是末项的情况）；程序后的核查还须真实零退出码。
        queue['verify_after'] = boundary
        items[boundary]['deps'] = list(range(boundary))
        for row in items[boundary+1:stop]:
            row['deps'] = sorted(set(row['deps']) | {boundary})
    return queue


def stamp(room, tools, node, grants):
    return capabilities.stamp(dict(room, grants=grants, mcp_bindings=node.get('mcp_bindings',{})), tools)


def counts(tree):
    total = dict.fromkeys(('pending','running','success','failed','skipped'), 0)
    for n in tree['nodes']:
        for key, value in n.get('tool_totals', {}).items():
            if key in total:
                total[key] += value
        queue = n.get('tool_queue', {})
        for row in queue.get('items', ()):
            total[row['state']] += 1
        total['skipped'] += len(queue.get('deferred', ()))
        if queue.get('continuation'):
            total['pending'] += 1
    return total


def batch_status(tree, node):
    """只读投影最近批次的原序状态；不向诊断接口泄露参数、授权或输出。"""
    queue = node.get('tool_queue')
    if not queue:
        return (node.get('last_batch') or {}).get('items', [])
    result = []
    rows = queue['items']
    for i, row in enumerate(rows):
        status = row['state']
        receipt = row.get('outcome', {})
        if status == 'success' and receipt.get('reused'):
            status = 'reused'
        elif status == 'pending' and any(rows[j]['state'] not in TERMINAL for j in row['deps'] + row['after']):
            status = 'waiting'
        elif status == 'running' and i == node.get('tool_active'):
            if tree.get('effect_node') == node['id'] and tree.get('status') not in ('执行中', '排队中'):
                status = 'uncertain'
            elif node.get('state') == '等待授权':
                status = 'approval'
        result.append(dict(index=i, tool=row['call']['tool'], status=status))
    if queue.get('continuation'):
        result.append(dict(index=len(rows), tool=queue['continuation']['tool'], status='waiting'))
        for row in queue.get('deferred', ()):
            result.append(dict(index=len(result), tool=row['call']['tool'], status='skipped', reason='decision'))
    return result


def _archive(node, reason=''):
    """保留最后一批原序短回执（包括未执行项），不把跳过项记为真实调用。"""
    queue = node.pop('tool_queue')
    stats = node.setdefault('tool_totals', {})
    rows = list(queue['items'])
    if queue.get('continuation'):
        blocked = reason or queue.get('blocked_continuation') or any(r['state'] != 'success' for r in rows)
        rows.append(dict(call=queue['continuation'], state='skipped' if blocked else 'handoff'))
        rows.extend(queue.get('deferred', ()))
    summary = []
    for index, row in enumerate(rows):
        key = row['state'] if row['state'] in TERMINAL or row['state'] == 'handoff' else 'skipped'
        if key != 'handoff':
            stats[key] = stats.get(key, 0) + 1
        result = row.get('outcome', {})
        item = dict(index=index, tool=row['call']['tool'], status='reused' if key == 'success' and result.get('reused') else key)
        if key == 'skipped':
            item['reason'] = result.get('code') or (('cancelled' if '取消' in reason else 'invalidated') if reason else 'dependency')
        if 'returncode' in result:
            item['returncode'] = result['returncode']
        summary.append(item)
    node['last_batch'] = dict(turn=node.get('calls', 0), items=summary)
    node.pop('tool_active', None)
    return queue


def abandon(node, reason):
    """撤回尚未开始的批次；已启动的外部效果由上层单独拦截。"""
    if node.get('tool_queue'):
        _archive(node, reason)
    if node.pop('pending', None) or reason:
        node['steps'].append(reason)
    node.pop('pending_stamp', None)


def settle(node, call, output=None, *, error='', index=None, reused=False, step=False):
    """在与原始工具输出、证据和 effect 清除相同的保存边界提交。"""
    result = tool_registry.outcome(call['tool'], output, error=error, reused=reused)
    # 普通文件的第一行也可能是“未授权”等字样，不能按正文猜测执行状态。
    command = (call['tool'] in ('run_test', 'run_program', 'browser_test', 'git') or
               call['tool'] == 'project_test' and not _verification(call))
    missing = command and result.get('returncode') is None and not reused
    if missing:
        result['status'] = 'failed'
        result.setdefault('error', '缺少程序退出码，未确认成功')
    queue = node.get('tool_queue')
    if index is None:
        index = node.pop('tool_active', None)
        node.pop('pending_stamp', None)
    if queue and index is not None:
        tool_queue.finish(queue, index, result)
        if call['tool'] == 'read_file' and result['status'] == 'success' and getattr(output, 'version', ''):
            queue['items'][index]['input_version'] = output.version
        if queue.get('verify_after') == index and queue.get('split_program') and not error:
            node['split_program'] = queue['split_program']
        if ((queue.get('verify_after') == index or command and not _verification(call)) and
                (result.get('reused') or result.get('returncode') is None)):
            # 防重命中、人工核实与命令发现均不等于本批已实际运行，不能凭它们自动续跑。
            if queue.get('continuation'):
                queue['blocked_continuation'] = True
            for row in queue['items'][index+1:]:
                if row['state'] == 'pending':
                    row.update(state='skipped', outcome=dict(status='skipped', code='missing_receipt',
                                                              error='缺少本次程序成功回执'))
    elif not queue:
        stats = node.setdefault('tool_totals', {})
        key = result['status']
        stats[key] = stats.get(key, 0) + 1
    # 普通回执引用即将落盘的步骤；计划、纠错等没有 JSON 步骤的操作只绑定短结果。
    dialog_history.link(node, call, index, None if step else str(error or output or ''), failed=result['status'] == 'failed')
    log = node.setdefault('tool_receipts', [])
    log.append(dict(tool=call['tool'], result=result, turn=node.get('calls',0), index=index))
    del log[:-64]
    return result


def check_inputs(node, room):
    """在程序真正启动前（含授权返回）按原版核对本批前置读取，不刷新编辑基线。"""
    queue = node.get('tool_queue')
    index = node.get('tool_active')
    if not queue or index is None or index != queue.get('verify_after'):
        return
    from . import source_tools, work_state, workspace
    checked = set()
    for row in queue['items'][:index]:
        if not row.get('input_version'):
            continue
        args = row['call']['args']
        try:
            path, folder = args['path'], args.get('folder', '')
            key = (path, folder, row['input_version'])
            if key in checked:
                continue
            stamp = work_state._stamp(workspace.resolve(room, path, folder))
            current = dict(path=path, folder=folder, stamp=stamp, version=row['input_version'])
            valid = stamp[0] <= source_tools._MAX_FILE and work_state._current(room, current, verify=True)
        except (ValueError, KeyError, TypeError, RuntimeError, OSError):
            valid = False
        require(valid, '批次前置读取已过期或不可访问，程序未执行，请重新核对。')
        checked.add(key)


def _parallel(job, n, room, target, grants, indices):
    queue = n['tool_queue']
    # 不能让线程共享可变写入基线。每项只回传自己的增删，主线程按原请求顺序合并。
    base = dict(n.get('file_versions', {}))
    def run(i):
        if job.t.get('user_paused'):
            job.check()
        item = queue['items'][i]['call']
        job.local.node_id = n['id']
        versions = dict(base)
        try:
            result, _ = job._run_tool_single(item['tool'], item['args'], n, room, target, grants,
                                              versions=versions, defer=True)
            return result, versions, None
        except (KeyError, ValueError, OSError) as exc:
            return None, {}, exc
    with job.tree_lock:
        for i in indices:
            tool_queue.start(queue, i)
        job.save()
    with ThreadPoolExecutor(max_workers=len(indices), thread_name_prefix='Orchestra-read') as pool:
        for i, (output, versions, error) in zip(indices, pool.map(run, indices)):
            job.check()
            call = queue['items'][i]['call']
            with job.tree_lock:
                if error is not None:
                    detail = tool_recovery.classify(error)
                    msg = str(error)[:240] + ' · ' + detail['hint'][:200]
                    settle(n, call, error=msg, index=i)
                    n['steps'].append(f"第 {i+1} 项 {call['tool']} 失败：{msg}")
                else:
                    current = n.setdefault('file_versions', {})
                    for key in base.keys() - versions.keys():
                        current.pop(key, None)
                    current.update({k:v for k,v in versions.items() if base.get(k) != v})
                    job._observe_tool(n, room, call['tool'], call['args'], output, 0)
                    job.record(n, call, output, index=i)
                job.save()


def advance(job, n, room, target, grants, tools):
    """选取下一项；读并发、写串行，遇到审批和等待由 Job 退出并保存同一节点。"""
    queue = n['tool_queue']
    if queue['stamp'] != stamp(room,tools,n,grants) or communications.pending(job.t, n['id']):
        with job.tree_lock:
            abandon(n, '指示或工具权限变化，原批次剩余项未执行。请根据已有回执重新评估。')
            job.grant = None
            job.save()
        return
    with job.tree_lock:
        if job.t.get('user_paused'):
            job.check()
        indices = tool_queue.ready(queue, limit=min(4, job.graph.get('max_concurrency', 2)))
        if not indices:
            require(all(row['state'] in TERMINAL for row in queue['items']), '队列仍有待核实的操作')
            _archive(n)
            failed = [i+1 for i,r in enumerate(queue['items']) if r['state']=='failed']
            skipped = [i+1 for i,r in enumerate(queue['items']) if r['state']=='skipped']
            if failed or skipped or queue.get('blocked_continuation'):
                note = ('批次失败项：' + str(failed) + '；未执行项：' + str(skipped) + '。不要重做成功项。')
                if queue.get('continuation'):
                    note += '后续交互未执行。'
                n['steps'].append(note)
            elif queue.get('continuation'):
                n.update(pending=queue['continuation'], pending_stamp=queue['stamp'])
            if 'decision_from' in queue:
                remaining = n['last_batch']['items'][queue['decision_from']:]
                labels = '、'.join(f"{row['index']+1}:{row['tool'][:64]}" for row in remaining)
                n['steps'].append(f'已拆分请求：余下 {len(remaining)} 项未执行（{labels}）。请核对已有回执，仅重排仍需的操作。')
            job.save()
            return
        if len(indices) == 1 or any(queue['items'][i]['call']['tool'] not in PARALLEL for i in indices):
            i = indices[0]
            tool_queue.start(queue, i)
            n.update(pending=queue['items'][i]['call'], tool_active=i, pending_stamp=queue['stamp'])
            job.save()
            return
    _parallel(job, n, room, target, grants, indices)


def recover(tree):
    """恢复时不猜测不确定的写入；只在已知的只读边界允许自动续办。"""
    for n in tree['nodes']:
        queue = n.get('tool_queue')
        if not queue or tree.get('effect_node') == n['id'] or n.get('pending_wait'):
            continue
        if 'tool_active' in n:
            row = queue['items'][n['tool_active']]
            if not row['readonly'] or not _verification(row['call']):
                # 保留原 pending，续办必须走 Job 的授权检查。
                continue
            n.pop('pending', None)
            n.pop('tool_active')
            n.pop('pending_stamp', None)
        tool_queue.recover(queue)


def read_checkpoint(tree):
    queue = next((n.get('tool_queue') for n in tree['nodes'] if n['id']==tree['current']), None)
    if (not queue or queue.get('continuation') or tree.get('effect') or tree.get('effect_node')
            or any((n.get('batch') and not n.get('finished_at')) or n.get('pending_wait') for n in tree['nodes'])):
        return False
    # 已落账的程序或写入绝不重放；若只剩安全核查，可以从它们之后恢复。
    return all((row['state'] in TERMINAL and row.get('outcome', {}).get('status') == row['state'])
               or (row['readonly'] and _verification(row['call'])) for row in queue['items'])
