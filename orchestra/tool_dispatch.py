"""工具批次接入层。快照只保留在途参数，已完成项只存短回执；不另开任务。"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from . import capabilities, communications, devkit, tool_queue, tool_registry, tool_recovery
from .board import require


# 并行工作线程只执行无审批、无对话切换的工作区读取。其余操作沿用 Job 的授权和单步回执。
PARALLEL = frozenset(('list_files', 'read_file', 'search_code', 'search_files'))
LOCAL = PARALLEL | devkit.READ | devkit.EDIT | devkit.PROGRAM | {
    'write_file', 'create_artifact', 'run_test', 'run_program', 'update_plan'}
TERMINAL = frozenset(('success', 'failed', 'skipped'))


class ReadWriteConflict(ValueError):
    """只用于入队前纠偏，不能将本次读取视作同批写入的基线。"""


def prepare(calls, room, readonly, tools, node):
    names = [c['tool'] for c in calls]
    for i, name in enumerate(names, 1):
        require(name in tools, f'第 {i} 项 {name[:64]} 未授权，请按当前工具清单调整。')
    # 发现入口仅在本轮可见时由调用方加入；串行按序执行，不作为员工权限持久化。
    if 'discover_tools' in tools:
        readonly = readonly | {'discover_tools'}
    require(len(calls) <= 16 and len(json.dumps(calls, ensure_ascii=False)) <= 1_000_000,
            '请减小批次大小，最多 16 项。')
    if 'read_file' in names:
        for i, call in enumerate(calls, 1):
            if call['tool'] in devkit.EDIT | {'write_file'} and not devkit.is_stat(call):
                raise ReadWriteConflict(f"第 {i} 项 {call['tool']} 与 read_file 冲突。请先单独提交读取，核对回执后另轮写入。")
    if len(calls) == 1 and not calls[0].get('depends_on') and names[0] not in LOCAL | readonly:
        return calls[0]
    safe = readonly | {'create_artifact', 'update_plan', 'write_file', 'edit_file', 'apply_patch'}
    # 任意程序、对话/组织切换、不可预测的外部效果均为批次边界，不串行盲跑第二项。
    boundary = next((i for i, name in enumerate(names) if name not in safe and not devkit.is_stat(calls[i])), None)
    if boundary is not None:
        if boundary + 1 < len(calls):
            # 仅允许一次程序边界之后的本地只读核对。前置失败不运行程序，
            # 无真实成功回执不读后续项。沿用队列恢复、授权戳、工作区锁和副作用核实。
            if (names[boundary] in ('run_program', 'run_test', 'project_test', 'git', 'browser_test')
                    and all(k in PARALLEL for k in names[boundary+1:])):
                queue = tool_queue.build(calls, room, readonly)
                # build 已将程序前后顺序作为 after 校验过，只把已有顺序提升为成功依赖。
                queue['verify_after'] = boundary
                for i, row in enumerate(queue['items']):
                    if i == boundary:
                        row['deps'] = sorted(set(row['deps']).union(range(i)))
                    elif i > boundary and boundary not in row['deps']:
                        row['deps'].append(boundary)
                return queue
            require(not any(c.get('depends_on') for c in calls), '外部操作后请先核对回执，再提交依赖项。')
            require(boundary or all(k == 'run_program' for k in names),
                    f'请先单独提交首项 {names[0]}，核对回执后再继续；后续交互、写入或外部操作不能连跑。')
            if names[boundary] == 'run_program':
                fp = hashlib.sha256(json.dumps(calls[boundary]['args'], sort_keys=True).encode()).hexdigest()
                require(node.get('split_program') != fp, '已请求过同一程序，请先检查回执。')
                node['split_program'] = fp
            node['steps'].append(f'已拆分请求：仅尝试前 {boundary+1} 项，余下 {len(calls)-boundary-1} 项未执行。请逐项继续。')
            calls = calls[:boundary+1]
        # 有对话控制流的最后一项，仅在全部前置步骤成功后交还原有 Job 处理。
        if names[boundary] not in LOCAL | readonly:
            require(not any(c.get('depends_on') for c in calls), '请单独提交交互或委派。')
            if not boundary:
                return calls[0]
            queue = tool_queue.build(calls[:-1], room, readonly)
            queue['continuation'] = calls[-1]
            return queue
    return tool_queue.build(calls, room, readonly)


def stamp(room, tools, node, grants):
    return capabilities.stamp(dict(room, grants=grants, mcp_bindings=node.get('mcp_bindings',{})), tools)


def counts(tree):
    total = dict.fromkeys(('pending','running','success','failed','skipped'), 0)
    for n in tree['nodes']:
        for key, value in n.get('tool_totals', {}).items():
            if key in total:
                total[key] += value
        for row in n.get('tool_queue', {}).get('items', ()):
            total[row['state']] += 1
    return total


def _archive(node):
    queue = node.pop('tool_queue')
    stats = node.setdefault('tool_totals', {})
    for row in queue['items']:
        key = row['state'] if row['state'] in TERMINAL else 'skipped'
        stats[key] = stats.get(key, 0) + 1
    node.pop('tool_active', None)
    return queue


def abandon(node, reason):
    """撤回尚未开始的批次；已启动的外部效果由上层单独拦截。"""
    if node.get('tool_queue'):
        _archive(node)
    if node.pop('pending', None) or reason:
        node['steps'].append(reason)
    node.pop('pending_stamp', None)


def settle(node, call, output=None, *, error='', index=None, reused=False):
    """在与原始工具输出、证据和 effect 清除相同的保存边界提交。"""
    result = tool_registry.outcome(call['tool'], output, error=error, reused=reused)
    # 普通文件的第一行也可能是“未授权”等字样，不能按正文猜测执行状态。
    if call['tool'] in ('run_test','run_program','browser_test') and result.get('returncode') is None and not reused:
        result['status'] = 'failed'
    queue = node.get('tool_queue')
    if index is None:
        index = node.pop('tool_active', None)
        node.pop('pending_stamp', None)
    if queue and index is not None:
        tool_queue.finish(queue, index, result)
        if (queue.get('verify_after') == index and result['status'] == 'success'
                and (result.get('reused') or result.get('returncode') != 0)):
            # 防重命中、人工核实与命令发现均不等于本批已实际运行，不能凭它们自动续跑。
            for row in queue['items'][index+1:]:
                if row['state'] == 'pending':
                    row.update(state='skipped', outcome=dict(status='skipped', error='缺少本次程序成功回执'))
    elif not queue:
        stats = node.setdefault('tool_totals', {})
        key = result['status']
        stats[key] = stats.get(key, 0) + 1
    log = node.setdefault('tool_receipts', [])
    log.append(dict(tool=call['tool'], result=result, turn=node.get('calls',0), index=index))
    del log[:-64]
    return result


def _parallel(job, n, room, target, grants, indices):
    queue = n['tool_queue']
    # 不能让线程共享可变写入基线。每项只回传自己的增删，主线程按原请求顺序合并。
    base = dict(n.get('file_versions', {}))
    def run(i):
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
        indices = tool_queue.ready(queue, limit=min(4, job.graph.get('max_concurrency', 2)))
        if not indices:
            require(all(row['state'] in TERMINAL for row in queue['items']), '队列仍有待核实的操作')
            _archive(n)
            failed = [i+1 for i,r in enumerate(queue['items']) if r['state']=='failed']
            skipped = [i+1 for i,r in enumerate(queue['items']) if r['state']=='skipped']
            if failed or skipped:
                note = ('批次失败项：' + str(failed) + '；依赖未执行项：' + str(skipped) + '。不要重做成功项。')
                if queue.get('continuation'):
                    note += '后续交互未执行。'
                n['steps'].append(note)
            elif queue.get('continuation'):
                n.update(pending=queue['continuation'], pending_stamp=queue['stamp'])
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
            if row['call']['tool'] not in PARALLEL:
                # 保留原 pending，续办必须走 Job 的授权检查。
                continue
            n.pop('pending', None)
            n.pop('tool_active')
        tool_queue.recover(queue)


def read_checkpoint(tree):
    queue = next((n.get('tool_queue') for n in tree['nodes'] if n['id']==tree['current']), None)
    return bool(queue and not queue.get('continuation') and not any(n.get('batch') for n in tree['nodes'])
                and all(i['call']['tool'] in PARALLEL for i in queue['items']))
