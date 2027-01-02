"""一轮模型调用的 JSON 队列。宿主持久化状态、执行工具并核实中断的写入。"""
from contextlib import contextmanager
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
import json
import os
from pathlib import Path
import threading

from . import capabilities, devkit, project_tools, workspace
from .board import require


# 只有这些工具能界定文件影响范围。新工具、命令、MCP 和流程操作默认独占。
_READ = {'read_file', 'list_files', 'search_files', 'search_code', 'file_diff'}
_WRITE = {'write_file', 'edit_file', 'apply_patch', 'file_manage'}
_DONE = {'success', 'failed', 'skipped'}
_MAX_CALLS = 64
_MAX_BYTES = 48 * 1024 * 1024


def _paths(room, call, *, planning=False):
    """目标只用于当次比较，不把解析得到的本机目录存进任务。None 表示范围未知。"""
    name, args = call['tool'], call['args']
    if name not in _READ | _WRITE:
        return None
    folder = args.get('folder', '')

    def resolve(path, alias):
        if not path and name not in ('list_files', 'search_files', 'search_code'):
            raise ValueError('缺少路径')
        try:
            return workspace.resolve(room, path, alias)
        except (ValueError, OSError, RuntimeError):
            if not planning:
                raise
            # 即使挂载暂时失效，仍识别相同声明。此回退仅供 DAG 比较，绝不用于取锁或访问。
            return Path(alias or 'D1') / path

    try:
        if name in ('apply_patch', 'file_diff') and 'files' in args:
            entries = args['files']
            if not isinstance(entries, list) or not 1 <= len(entries) <= 16:
                return None
            return tuple(resolve(f['path'], f.get('folder', folder)) for f in entries)
        path = args.get('path', '')
        paths = [resolve(path, folder)]
        if name == 'file_diff' and 'other_path' in args:
            paths.append(resolve(args['other_path'], args.get('other_folder', folder)))
        if name == 'file_manage' and args.get('action') in ('copy', 'move', 'rename'):
            dest = args['destination']
            if args['action'] == 'rename':
                dest = Path(path).with_name(dest)
            paths.append(resolve(dest, args.get('destination_folder', folder)))
        return tuple(paths)
    except (KeyError, AttributeError, TypeError, ValueError, OSError, RuntimeError):
        # 工具自身仍须在执行时做授权及参数校验；解析失败不能让整组独立操作丢失。
        return None


def _overlap(left, right):
    # 目录搜索、列目录和创建子项也会冲突。按路径分段判断，不能用字符串前缀。
    return any(a.is_relative_to(b) or b.is_relative_to(a) for a in left for b in right)


def pending_writers(room, call, children, rooms):
    """交接前不写下属声明的目标；真实执行仍走原文件锁、授权及版本核对。"""
    if call['tool'] not in _WRITE | {'generate_image'} or devkit.is_stat(call):
        return []
    if call['tool'] == 'generate_image':
        call = dict(call, tool='write_file')
    paths = _paths(room, call, planning=True)
    if not paths:
        return []
    owners = []
    for child in children:
        if child.get('finished_at') or child['state'] == '已改派':
            continue
        mounts = [Path(root).resolve() for root in rooms.get(child['target'], {}).get('mounts', ())]
        declared = []
        for name in child.get('write_paths', ()):
            rel = Path(name)
            if rel.is_absolute():
                declared.append(rel)
            else:
                for i, root in enumerate(mounts, 1):
                    if rel.parts and rel.parts[0].upper() == f'D{i}':
                        declared.append(Path(root).joinpath(*rel.parts[1:]))
                    declared.append(Path(root) / rel)
        if _overlap(paths, [Path(os.path.normpath(p)) for p in declared]):
            owners.append(child['id'])
    return owners


def _validate(calls):
    require(isinstance(calls, list) and 1 <= len(calls) <= _MAX_CALLS, f'工具队列须有 1 至 {_MAX_CALLS} 项')
    ids = {}
    for i, call in enumerate(calls):
        require(isinstance(call, dict) and isinstance(call.get('tool'), str) and call['tool'].strip()
                and isinstance(call.get('args'), dict), f'第 {i+1} 项须有工具名和参数对象')
        if 'id' in call:
            key = call['id']
            require(isinstance(key, str) and key.strip() and len(key) <= 128 and key not in ids,
                    f'第 {i+1} 项工具 id 无效或重复')
            ids[key] = i
    for i, call in enumerate(calls):
        deps = call.get('depends_on', [])
        require(isinstance(deps, list) and len(deps) <= len(calls)
                and all(isinstance(d, str) and d in ids and ids[d] != i for d in deps)
                and len(set(deps)) == len(deps), f'第 {i+1} 项的 depends_on 须为其他工具的有效 id 数组')
    # 每个补丁可含多份 2 MiB 的原文，不能套用步骤回执或单个文本文件的限长。
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    size = 0
    try:
        for part in encoder.iterencode(calls):
            size += len(part.encode('utf-8'))
            if size > _MAX_BYTES:
                break
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError('工具队列须可保存为 JSON') from None
    require(size <= _MAX_BYTES, '工具队列参数过大，请拆分批次')
    return ids


def build(calls, room, readonly):
    """deps 要求成功；after 只要求结束。后者只管顺序，不传播无关失败。"""
    ids = _validate(calls)
    items, paths = [], []
    graph = TopologicalSorter()
    for i, call in enumerate(deepcopy(calls)):
        name = call['tool']
        effect = capabilities.effect(name, call['args'])
        read = (effect in ('R0', 'R1') and (name in readonly or devkit.is_stat(call)
                or project_tools.read_query(name, call['args'])))
        local = name in _READ | _WRITE
        targets = _paths(room, call, planning=True)
        deps = {ids[d] for d in call.get('depends_on', [])}
        after = []
        for j, prev in enumerate(items):
            # 流程工具是前后屏障；所有写操作按模型给出的顺序逐项执行。
            # 同目标的读取、补丁和后续写入都不能假定失败的修改已生效。
            # 明确放在首项的计划校验失败时，不按未获确认的计划继续同轮操作。
            if j == 0 and prev['call']['tool'] == 'update_plan':
                deps.add(j)
            elif not read and prev['readonly'] and prev['call']['tool'] in ('git', 'project_test'):
                # 项目查询失败时不能假定版本、分支或运行器符合后续修改的前提。
                deps.add(j)
            elif not prev['readonly'] and targets and paths[j] and _overlap(paths[j], targets):
                deps.add(j)
            elif not local or not prev['local'] or (not read and not prev['readonly']):
                after.append(j)
        graph.add(i, *deps, *after)
        # 同批同文件的范围查询不在同一并行波次发出；先落账，再由 P62 按版本补缺。
        # 只记工作区内部的分组编号，不保存绝对路径，也不改变模型声明的依赖方向。
        row = dict(call=call, state='pending', readonly=read, local=local, effect=effect,
                   deps=sorted(deps), after=after)
        if name == 'read_file' and targets and room.get('level'):
            row['source_group'] = next((items[j]['source_group'] for j in range(i)
                                        if 'source_group' in items[j] and paths[j] == targets), i)
        items.append(row)
        paths.append(targets)
    try:
        order = list(graph.static_order())
    except CycleError:
        raise ValueError('工具依赖存在循环或与操作顺序冲突') from None
    return dict(items=items, order=order)


def _parallel(item):
    return item['local'] and item['readonly']


def _unblocked(items, item):
    return (all(items[j]['state'] == 'success' for j in item['deps'])
            and all(items[j]['state'] in _DONE for j in item['after']))


def ready(queue, limit=4):
    """按原始下标给出下一组，调用方选定后再 start。前向引用也能一次传播跳过。"""
    items = queue['items']
    for i in queue['order']:
        item = items[i]
        if item['state'] == 'pending':
            for j in item['deps']:
                if items[j]['state'] in ('failed', 'skipped'):
                    item.update(state='skipped', outcome=dict(status='skipped', error=f'依赖的第 {j+1} 项未成功'))
                    break
    running = [item for item in items if item['state'] == 'running']
    if any(not _parallel(item) for item in running):
        return []
    group = []
    sources = {row['source_group'] for row in running if 'source_group' in row}
    for i, item in enumerate(items):
        if len(group) + len(running) >= limit:
            break
        if item['state'] != 'pending' or not _unblocked(items, item):
            continue
        if not _parallel(item):
            return group if group or running else [i]
        if 'source_group' in item:
            if item['source_group'] in sources:
                continue
            sources.add(item['source_group'])
        group.append(i)
    return group


def start(queue, i):
    """宿主须先持久化 running 再触发效果，不允许重启未核实的写。"""
    items = queue['items']
    require(type(i) is int and 0 <= i < len(items), '无效工具序号')
    item = items[i]
    require(item['state'] == 'pending' and _unblocked(items, item), '工具未就绪或已开始')
    require(all(_parallel(item) and _parallel(other)
                and ('source_group' not in item or item['source_group'] != other.get('source_group'))
                for other in items if other['state'] == 'running'),
            '工具不能并行执行')
    item['state'] = 'running'


def finish(queue, i, outcome):
    items = queue['items']
    require(type(i) is int and 0 <= i < len(items) and items[i]['state'] == 'running', '工具不在执行中')
    require(isinstance(outcome, dict) and outcome.get('status') in ('success', 'failed'), '无效工具执行状态')
    items[i].update(state=outcome['status'], outcome=dict(outcome))


def recover(queue):
    """仅在恢复持久化快照时调用。写保留 running，返回须由宿主核实的原始下标。"""
    blocked = []
    for i, item in enumerate(queue['items']):
        if item['state'] == 'running':
            call = item['call']
            if item['readonly'] and capabilities.effect(call['tool'], call['args']) in ('R0', 'R1'):
                item['state'] = 'pending'
            else:
                blocked.append(i)
    return blocked


# 每个请求一次性登记全部目标，按冲突顺序放行，避免多文件反向取锁和写饥饿。
_condition = threading.Condition()
_requests = {}


def _available(token):
    read, paths = _requests[token]
    for key, (other_read, other_paths) in _requests.items():
        if key == token:
            return True
        if read and other_read:
            continue
        if paths is None or other_paths is None or _overlap(paths, other_paths):
            return False


@contextmanager
def hold(room, call, check):
    """同进程任务共享。仅包围一次实际工具执行，不跨审批、子任务或下一轮排队。"""
    token = threading.get_ident()
    read = call['tool'] in _READ or devkit.is_stat(call) or project_tools.read_query(call['tool'], call['args'])
    with _condition:
        require(token not in _requests, '不能在工具锁内再次排队')
    try:
        while True:
            # check 可能暂停、取任务锁或抛出取消；路径解析也不能占着调度锁。
            check()
            paths = _paths(room, call)
            with _condition:
                if token not in _requests or _requests[token][1] != paths:
                    # 等待期间链接或工作区变化时以新目标重新排队。
                    _requests.pop(token, None)
                    _requests[token] = read, paths
                if _available(token):
                    break
                _condition.wait(.1)
        yield
    finally:
        with _condition:
            if _requests.pop(token, None) is not None:
                _condition.notify_all()
