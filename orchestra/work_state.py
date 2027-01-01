"""节点内工具结果与定位索引。回执在任务快照内；可过期的大输出不承担验收职责。"""
import hashlib
import json
import logging
import re
import sqlite3
import time
import zlib

from .board import require

SCHEMA = '''
CREATE TABLE IF NOT EXISTS tool_outputs (
 id TEXT PRIMARY KEY,task TEXT NOT NULL,node TEXT NOT NULL,stamp REAL NOT NULL,body BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS tool_outputs_task ON tool_outputs(task,stamp DESC);
CREATE INDEX IF NOT EXISTS tool_outputs_stamp ON tool_outputs(stamp);
CREATE TABLE IF NOT EXISTS tool_priority (id TEXT PRIMARY KEY, weight INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS drop_tool_priority AFTER DELETE ON tool_outputs
BEGIN DELETE FROM tool_priority WHERE id=OLD.id; END;
'''
_FILE_BODIES = {'read_file', 'write_file'}
CACHE_TOOLS = {'search_files','search_code','read_file','write_file','list_files','file_diff','git','project_test','run_program','run_test','browser_test',
               'inspect_subtasks','read_artifact','read_handoff','read_whiteboard','list_artifacts','dispatch_parallel','dispatch_plan','request_task'}
MAX_BODY = 512000
MAX_ROWS = 96
TTL = 7*86400


def _scope(room):
    data = [room['id'], room.get('level'), room.get('mounts'), room.get('mode','controlled'), bool(room.get('deny_files'))]
    return hashlib.sha256(json.dumps(data,sort_keys=True,default=str).encode()).hexdigest()[:24]


def _digest(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()


def _stamp(path):
    st=path.stat()
    return [st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino]


def _current(room, row, *, verify=False):
    from . import workspace
    path = workspace.resolve(room, row['path'], row['folder'])
    if not path.is_file() or path.stat().st_nlink != 1 or _stamp(path) != row.get('stamp'):
        return False
    if not verify:
        return True
    # 时间戳仅供索引快速筛选。任何实际返回的历史正文均重新核对字节版本。
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(131072), b''):
            digest.update(chunk)
    return digest.hexdigest() == row.get('version') and _current(room, row)


def _authorized(node, row):
    tools = node.get('tool_names', ())
    return row['name'] in tools and (row['name'] != 'write_file' or 'read_file' in tools)


def _load(store,tree,node,ident):
    with store.open() as db:
        hit=db.execute('SELECT body FROM tool_outputs WHERE task=? AND node=? AND id=? AND stamp>?',
                       (tree['id'],node['id'],ident,time.time()-TTL)).fetchone()
    return None if hit is None else zlib.decompress(hit[0]).decode('utf8')


def live_results(store, tree, node):
    """每次投影只查一次编号。离线无库的纯格式化调用沿用传入的索引。"""
    if store is None:
        return None
    if not node.get('work_index') or 'read_result' not in node.get('tool_names', ()):
        return set()
    try:
        with store.open() as db:
            return {r[0] for r in db.execute('SELECT id FROM tool_outputs WHERE task=? AND node=? AND stamp>?',
                                             (tree['id'], node['id'], time.time()-TTL))}
    except (sqlite3.Error, OSError):
        return set()


def _put(store, tree, node, row, text, old):
    """正文按任务共享；近期每节点两席，失败优先于普通检索。验收台账不参与淘汰。"""
    now = time.time()
    task, owner = tree['id'], node['id']
    body = zlib.compress(text.encode('utf8'), 1)
    with store.open() as db:
        db.execute('DELETE FROM tool_outputs WHERE stamp<=?', (now-TTL,))
        if old:
            # 索引同键只留一份；仅精确相同的内容、版本和作用域可沿用编号。
            prev = (old['id'], task, owner)
            if (not row['partial'] and not old.get('partial') and old.get('version') == row.get('version')
                    and old.get('write_epoch') == row.get('write_epoch')
                    and not (row.get('truncated') or old.get('truncated'))
                    and db.execute('UPDATE tool_outputs SET stamp=? WHERE id=? AND task=? AND node=? AND body=?',
                                   (now, *prev, body)).rowcount):
                row['id'] = old['id']
            else:
                db.execute('DELETE FROM tool_outputs WHERE id=? AND task=? AND node=?', prev)
        if not old or row['id'] != old['id']:
            db.execute('INSERT INTO tool_outputs VALUES(?,?,?,?,?)', (row['id'], task, owner, now, body))
        if row.get('priority'):
            weight = 3 if row['priority'] == 2 and not node.get('parent') else row['priority']
            db.execute('INSERT OR REPLACE INTO tool_priority VALUES(?,?)', (row['id'], weight))
        # 保护份额有上限，长期反复失败也不能耗尽普通资料位；同时间按实际行序打破平局。
        if db.execute('SELECT 1 FROM tool_outputs WHERE task=? LIMIT 1 OFFSET ?', (task,MAX_ROWS)).fetchone():
            db.execute('''WITH ranked AS (
                SELECT o.id, o.stamp, o.rowid AS seq, p.weight,
                       row_number() OVER (PARTITION BY o.node ORDER BY o.stamp DESC,o.rowid DESC) AS recent,
                       row_number() OVER (PARTITION BY o.node,p.weight ORDER BY o.stamp DESC,o.rowid DESC) AS tier
                FROM tool_outputs o LEFT JOIN tool_priority p ON p.id=o.id WHERE o.task=?)
                DELETE FROM tool_outputs WHERE id IN (SELECT id FROM ranked ORDER BY
                    CASE WHEN weight=3 AND tier<=8 THEN 5 WHEN weight=2 AND tier<=1 THEN 4
                         WHEN recent<=2 THEN 3 WHEN weight=2 AND tier<=8 THEN 2
                         WHEN weight=1 AND tier<=4 THEN 1 ELSE 0 END DESC, stamp DESC,seq DESC LIMIT -1 OFFSET ?)''',
                       (task,MAX_ROWS))
        if db.execute('SELECT 1 FROM tool_outputs LIMIT 1 OFFSET 1024').fetchone():
            db.execute('''DELETE FROM tool_outputs WHERE id IN (
                SELECT o.id FROM tool_outputs o
                WHERE o.id NOT IN (SELECT x.id FROM tool_outputs x JOIN tool_priority y ON y.id=x.id
                                   ORDER BY y.weight DESC,x.stamp DESC,x.rowid DESC LIMIT 256)
                ORDER BY o.stamp,o.rowid LIMIT (SELECT count(*)-1024 FROM tool_outputs))''')


def forget_sources(node, *, revoked=False):
    """失效正文引用、摘要和覆盖。清缓存保留历史；撤权时不再把旧读搜正文发给模型。"""
    for key in ('work_index','work_scope','read_excerpts','source_notes','reading_archive',
                'loop_hint','loop_guard','progress_eval','cost_pressure','delivery_hint','delivery_check','delegation_log',
                'resume_checkpoint','recovery_boost'):
        node.pop(key, None)
    for failure in (node.get('failed_programs') or {}).values():
        failure.pop('detail', None)
    if revoked:
        node['rebuild'] = True
        for i, raw in enumerate(node.get('steps', ())):
            name = (raw.removeprefix('[已折叠] ').partition('(')[0].strip()
                    if raw.startswith('[已折叠] ') else _step_parts(raw)[0])
            if name in _SOURCE_READS or name == 'batch_readonly':
                node['steps'][i] = '工作区授权已变，旧读取资料不再提供。'


def clear(store,tree):
    with store.open() as db:
        db.execute('DELETE FROM tool_outputs WHERE task=?',(tree['id'],))
    for node in tree['nodes']:
        forget_sources(node)


def open_result(store,tree,node,room,args):
    ident=args.get('id')
    # 原始要求始终留在当前节点；仅回查自己已收到的消息，不访问父节点、附件或其他历史。
    if ident == 'task' and 'read_result' in node.get('tool_names', ()):
        text = node.get('message') or ''
        offset, limit = args.get('offset', 0), args.get('limit', 6000)
        require(type(offset) is type(limit) is int and 0 <= offset <= len(text) and 1 <= limit <= 24000,
                '请指定有效字符偏移和页长（1～24000）')
        end = min(len(text), offset + limit)
        out = Reused(f'本节点原始任务书，字符 {offset}:{end}/{len(text)}（不改变权限或后续指示）\n'+text[offset:end])
        out.ref = ident
        return out
    row=next((x for x in node.get('work_index',()) if x['id']==ident),None)
    require(row and 'read_result' in node.get('tool_names', ()) and _authorized(node, row)
            and _scope(room)==node.get('work_scope'),
            '该结果已过期或无权访问，请在当前工作区重新查询')
    if row['name'] in _FILE_BODIES:
        try:
            require(_current(room, row, verify=True), '原文件已变化，请重新读取')
        except OSError as exc:
            raise ValueError('原文件已不可用，请重新查询') from exc
    text=_load(store,tree,node,ident)
    require(text is not None,'该结果已过期，请重新查询')
    offset,limit=args.get('offset',0),args.get('limit',6000)
    require(type(offset) is type(limit) is int and 0<=offset<=len(text) and 1<=limit<=24000,'请指定有效字符偏移和页长（1～24000）')
    end=min(len(text),offset+limit)
    extent = '仅存部分，' if row.get('partial') or row.get('truncated') else ''
    out = Reused(f'历史资料 {ident}，字符 {offset}:{end}/{len(text)}（{extent}不代表当前版本或新执行）\n'+text[offset:end])
    out.ref = ident
    if row['name'] == 'read_file':
        out.version = row.get('version', '')
        out.rel_path = row.get('path', '')
        out.folder = row.get('folder', '')
        # 分页只证明取回这一页，不能把几字符冒充整份原始回执。
        whole = offset == 0 and end == len(text) and not row.get('partial')
        out.actual_ranges = row.get('actual_ranges') if whole else []
        out.complete = bool(whole and row.get('complete'))
    return out


class Reused(str):
    pass


def _read_key(args, version):
    """只合并源工具明确等价的编码和目录写法。路径区分大小写，版本按原始字节比较。"""
    from . import source_tools
    try:
        codec = source_tools._encoding(args)
    except ValueError:
        # 旧回执可能使用已不支持的编码，不能据此合并其他编码。
        codec = ('旧编码', str(args.get('encoding')))
    return (args.get('folder') or 'D1', args['path'].replace('\\', '/'), codec, version)


def _merge_ranges(pairs):
    spans = []
    for first, last in sorted(pairs):
        if spans and spans[-1][1] + 1 >= first:
            spans[-1][1] = max(spans[-1][1], last)
        else:
            spans.append([first, last])
    return spans


def _missing(request, covered):
    for first, last in request:
        for a, b in covered:
            if b < first:
                continue
            if a > last:
                break
            if first < a:
                yield [first, a-1]
            first = max(first, b+1)
        if first <= last:
            yield [first, last]


def incremental_read(store, tree, node, room, args, perform):
    """先检查可回查的同版原文，再通过原授权入口读取缺口。版本竞态时重读原请求。"""
    from . import source_tools, workspace
    def plan():
        if (args.get('fresh', False) is not False or node.get('work_scope') != _scope(room)
                or 'read_file' not in node.get('tool_names', ()) or 'read_file' not in workspace.tools(room, False)
                or not args.keys() <= {'path','encoding','folder','ranges','start_line','end_line','head','tail','fresh'}):
            return None
        _, spans, tail = source_tools._selection(args)
        source_tools._encoding(args)
        ref = source_tools._string(args.get('path'), 'path', 2048)
        folder = source_tools._string(args.get('folder', ''), 'folder', 16)
        if not folder and len(room.get('mounts') or ()) > 1:
            return None
        path = workspace.resolve(room, ref, folder)
        key = workspace.version_key(path)
        versions = node.get('file_versions') or {}
        if versions.get('reread:'+key):
            return None
        stamp = _stamp(path)
        if stamp[0] > source_tools._MAX_FILE:
            return None
        target = _read_key(args, '')
        rows = [r for r in reversed(tuple(node.get('work_index', ()))) if r['name']=='read_file'
                and r.get('stamp') == stamp and r.get('version') and r.get('actual_ranges')
                and r.get('arguments') and _read_key(r['arguments'], '') == target
                and not r.get('partial') and not r.get('folded')]
        if not rows:
            return None
        version, total = rows[0]['version'], rows[0].get('total_lines')
        full = not (spans or tail)
        if (not total or (version != versions.get(key) and (full or version != versions.get('partial:'+key)))
                or any(a > total for a, b in spans)):
            return None
        # 过期原文与旧摘要仅作定位，不以已读记录阻止重新取证。
        with store.open() as db:
            live = {x[0] for x in db.execute('SELECT id FROM tool_outputs WHERE task=? AND node=? AND stamp>?',
                                             (tree['id'], node['id'], time.time()-TTL))}
        rows = [r for r in rows if r['id'] in live and r['version']==version and r.get('total_lines')==total]
        if full and not any(r.get('complete') for r in rows):
            return None
        if tail:
            spans.append((max(1, total-tail+1), total))
        request = _merge_ranges((a, min(total,b)) for a,b in spans) if spans else [[1,total]]
        used = [r for r in rows if any(a <= d and b >= c for a,b in r['actual_ranges'] for c,d in request)]
        if not used:
            return None
        covered = _merge_ranges(pair for r in used for pair in r['actual_ranges'])
        gaps = list(_missing(request, covered))
        if len(gaps)>16:
            return None
        count = sum(b-a+1 for a,b in request) - sum(b-a+1 for a,b in gaps)
        if not gaps and not _current(room, used[0], verify=True):
            return None
        return version, total, gaps, count, [r['id'] for r in used[:4]]

    try:
        match = plan()
    except (ValueError, OSError, RuntimeError, sqlite3.Error, TypeError, KeyError):
        match = None
    if not match:
        return perform(args)
    version, total, gaps, count, refs = match
    # 提示随步骤长期保存，编号只在实时索引里列出，避免过期后继续诱导回查。
    hint = '原文按当前索引核对；复核用 fresh=true'
    if gaps:
        query = {k:v for k,v in args.items() if k in ('folder','path','encoding')}
        query['ranges'] = gaps
        try:
            result = perform(query)
        except ValueError:
            # 两次取证之间文件可能缩短；只以原请求的校验结果为准。
            return perform(args)
        if result.version != version or result.total_lines != total:
            return perform(args)
        # 保持单行帧头约定；缓存键属于真实节选，不能冒充最初请求或覆盖其余区间。
        out = source_tools.ReadResult(f'【同版跳过 {count} 行；{hint}】' + result, version, result.ranges,
                                      total, truncated=result.truncated, framed=True, folded=result.folded)
        out.read_args = query
    else:
        out = Reused(f'【同版 {version}，已覆盖 {count} 行，无新增；{hint}】')
        out.ref, out.version, out.total_lines = refs[0], version, total
        out.ranges, out.complete, out.framed = [], False, False
    out.new_lines = sum(b-a+1 for a,b in out.ranges)
    out.repeated_lines = count
    return out


def reuse(store,tree,node,room,args):
    # 重新取得授权路径与快照；历史命中不刷新写权限或部分读取的全文基线。
    if node.get('work_scope') != _scope(room) or args.get('fresh', False) is not False:
        return None
    from . import source_tools, workspace
    query = {k: v for k, v in args.items() if k != 'fresh'}
    if not isinstance(query.get('path'), str) or not isinstance(query.get('folder', ''), str):
        return None

    # 仅单挂载目录可省略 D1；保留绝对路径及多挂载下原有的严格匹配。
    def signature(params):
        return json.dumps({k: v for k, v in params.items() if k not in ('folder', 'encoding')}, sort_keys=True)

    query_key = _read_key(query, '')
    exact = signature(query)
    is_full = not any(k in query for k in ('start_line', 'end_line', 'ranges', 'head', 'tail'))
    versions = node.get('file_versions') or {}
    for row in reversed(tuple(node.get('work_index', ()))):
        if (row['name'] != 'read_file' or not _authorized(node, row) or not row.get('stamp')
                or row.get('partial') or (row.get('truncated') and not row.get('folded'))):
            continue
        original = row.get('arguments')
        if (not original or query['path'] != original.get('path')
                or (query.get('folder') != original.get('folder') and len(room.get('mounts') or ()) != 1)
                or _read_key(original, '') != query_key):
            continue
        # 同一回执中的连续子区间可复用；绝不从若干节选合成全文或刷新写权限。
        subset = None
        if not is_full and query.keys() <= {'path', 'folder', 'encoding', 'start_line', 'end_line'}:
            try:
                _, spans, _ = source_tools._selection(query)
            except ValueError:
                return None
            first, last = spans[0]
            covered = row.get('actual_ranges') or ()
            if row.get('complete'):
                subset = (first, last, 1)
            elif (not row.get('framed') and not row.get('truncated') and len(covered) == 1
                  and covered[0][0] <= first <= last <= covered[0][1]):
                subset = (first, last, covered[0][0])
        if not subset and exact != signature(original):
            continue
        try:
            path=workspace.resolve(room,row['path'],row['folder'])
            key=workspace.version_key(path)
            if versions.get('reread:'+key):
                return None
            if not row.get('version') or path.stat().st_size>16777216:
                return None
            # 基线与缓存版本不一致时（如 A->B->A 恢复）必须回落真实读取以刷新编辑基线；
            # 节选缓存绝不能取得全文编辑资格。
            if is_full and not row.get('folded'):
                if versions.get(key) != row['version']:
                    return None
            else:
                if versions.get('partial:' + key) != row['version'] and versions.get(key) != row['version']:
                    return None
            if not _current(room, row, verify=True):
                return None
            text=_load(store,tree,node,row['id'])
            if text is not None and _current(room,row):
                ranges = row.get('actual_ranges')
                if subset:
                    first, last, origin = subset
                    if row.get('complete'):
                        text = source_tools._slice_text(text, row['version'], row['total_lines'], first, last)
                        ranges = text.ranges
                    else:
                        lines = text.split('\n')[first - origin:last - origin + 1]
                        if len(lines) != last - first + 1:
                            return None
                        text, ranges = '\n'.join(lines), [[first, last]]
                # 旧缓存及 fresh=true 的原文不能绕过默认折叠，回落真实读取以重建覆盖行。
                if source_tools.fold_resources(text) != text:
                    return None
                result=Reused(text)
                result.ref=row['id']; result.version=row['version']
                result.total_lines=row.get('total_lines')
                result.ranges=ranges
                result.complete=bool(row.get('complete') and not subset)
                result.framed = bool(row.get('framed'))
                result.truncated = bool(row.get('truncated'))
                result.folded = bool(row.get('folded'))
                return result
        except (ValueError,OSError,sqlite3.Error,zlib.error):
            return None
    return None


_FACT = re.compile(r'结论|约束|证据|必须|不得|风险|原因|失败|异常|上限|下限|修复|建议|决定|目标|截止|汇总|已完成|退出码|Error|Exception|\b(?:must|limit|assert|raise|return|failed)\b', re.I)


def key_excerpt(text, limit, terms=()):
    """有界摘录中间原句，不生成推断。优先保留任务关键词、硬约束和带数值的证据。"""
    hits = []
    for match in re.finditer(r'[^\n。！？；]{1,220}[。！？；]?', text):
        line = match[0].strip()
        if not line:
            continue
        score = 5 * bool(_FACT.search(line)) + 6 * bool(_ERROR.search(line))
        score += _relevance_score(line, terms)
        if score:
            hits.append((score + bool(re.search(r'\d', line)), match.start(), line))
    kept = {}
    remaining = limit
    for _, pos, line in sorted(hits, key=lambda h: (-h[0], h[1])):
        if line in kept:
            continue
        if kept and len(line) > remaining:
            continue
        kept[line[:remaining]] = pos
        remaining -= len(line) + 3
        if remaining < 20 or len(kept) == 4:
            break
    return ' … '.join(sorted(kept, key=kept.get))[:limit]


def _finding(text):
    lines=text.splitlines()
    pattern=r'\b(?:class|def|function|const|fun|import)\s+\w+|^[+-][^+-]|\w+\s*=|\w+\.\w+:\d+'
    matches=[s.strip()[:110] for s in lines[:1500] if re.search(pattern,s[:200])]
    return (' · '.join(matches[:2]) or text[:180]).replace('\n',' ')[:220]


_RUNS = {'run_program', 'run_test', 'project_test', 'browser_test'}


def _stored_body(name, text):
    if len(text) <= MAX_BODY:
        return text
    if name in _RUNS:
        # 长日志保留首尾；文件仍保持从开头起的连续偏移，避免中间省略影响行覆盖。
        half = (MAX_BODY - 80) // 2
        return text[:half] + '\n[超出结果存储上限，已省略中间日志]\n' + text[-half:]
    return text[:MAX_BODY-80] + '\n[超出结果存储上限，未保留余下内容]'


def remember(store,tree,node,room,name,args,result):
    if name == 'read_file':
        args = getattr(result, 'read_args', args)
    recalled = name == 'read_result' and isinstance(result, Reused)
    if (name not in CACHE_TOOLS and not recalled) or not isinstance(result,str):
        return ''
    # 只记宿主当时的进行中阶段；不从文件正文、模型理由或展示步骤解析进度。
    full_read = name == 'read_file' and getattr(result, 'complete', False)
    stage = ''
    if (full_read or recalled) and not node.get('parent'):
        active = [s['title'] for s in (tree.get('work_plan') or {}).get('stages', ()) if s['status'] == '进行中']
        if len(active) == 1:
            stage = active[0]
    if isinstance(result,Reused):
        if recalled:
            # 回查按原始编号、版本和最近一次使用阶段独立计时，不覆盖初读阶段或验收范围。
            for row in node.get('work_index', ()):
                if row['id'] == result.ref and row['name'] in _FILE_BODIES:
                    row.update(recall_stage=stage, recall_call=node.get('calls', 0))
                    break
        elif full_read:
            # 同版全文重读命中缓存也必须重新展开；不改变写入基线和缓存版本。
            for row in node.get('work_index', ()):
                if row['id'] == result.ref:
                    row.update(stage=stage, call=node.get('calls', 0))
                    break
        return result.ref
    from . import tasks,workspace
    scope=_scope(room)
    if node.get('work_scope')!=scope:
        node.pop('source_notes', None)
        node.pop('reading_archive', None)
        node.update(work_scope=scope,work_index=[])
    index=node['work_index']
    key = _digest(json.dumps([name, args], ensure_ascii=False, sort_keys=True))
    if isinstance(result, workspace.EmptyListing):
        # 外部删除也可能把已有目录清空，不能继续提示取回该目录上次非空的清单。
        index[:] = [x for x in index if x.get('key') != key]
        return ''
    ident='R'+tasks.uid()[:14]
    text=getattr(result,'full_text',None) or str(result)
    if name == 'write_file':
        # 只可取回已成功提交的精确正文。三方合并后不能用员工草稿冒充最终文件。
        text = args.get('content')
        if not isinstance(text, str) or _digest(text) != getattr(result, 'after_sha', ''):
            return ''
    if not isinstance(text,str):text=str(result)
    partial=len(text)>MAX_BODY
    text = _stored_body(name, text)
    row=dict(id=ident,name=name,folder=str(args.get('folder') or '')[:8],path=str(args.get('path') or '')[:1024],
             partial=partial,size=len(text),epoch=tree.get('workspace_epoch',0),summary=_finding(str(result)),
             key=key,call=node.get('calls',0))
    if name == 'write_file':
        row.update(version=result.after_sha, summary=f'写入正文 {len(text)} 字符')
    if name == 'list_files' and not node.get('parent') and len(args.get('path') or '') <= 1024:
        # 多挂载点的无参结果是目录编号表，不是某个目录的清单。
        if row['folder'] or row['path'] or len(room.get('mounts', ())) == 1:
            try:
                directory = workspace.resolve(room, row['path'], row['folder'])
                if directory.is_dir():
                    row['dir_stamp'] = _stamp(directory)
            except (ValueError, OSError, RuntimeError):
                pass
    if name in ('search_code', 'search_files'):
        # 只记原查询和本页范围；命中行不构成任何文件已读证明。
        params = {k: args[k] for k in ('query', 'glob', 'extensions', 'exclude_dirs', 'regex', 'case_sensitive', 'encoding') if args.get(k)}
        row['search'] = json.dumps(params, ensure_ascii=False, separators=(',', ':'))[:180]
        row['summary'] = str(result)[:220].replace('\n', ' ')
    if name=='read_file':
        row['arguments']={k:v for k,v in args.items() if k in ('folder','path','start_line','end_line','ranges','head','tail','offset','limit','encoding')}
        # 在入库时摘录一次原句。生成内容与命令不从资料中推断，折叠后也不重扫正文。
        body = str(result).partition('\n')[2] if getattr(result, 'framed', False) else str(result)
        row['summary'] = _finding(body)[:120]
        if len(body) > 120:
            row['highlight'] = key_excerpt(body, 120)
        row['framed'] = bool(getattr(result, 'framed', False))
        row['truncated'] = bool(getattr(result, 'truncated', False))
        row['folded'] = bool(getattr(result, 'folded', False))
        raw_ranges = getattr(result,'ranges','')
        row['ranges']=str(raw_ranges if isinstance(raw_ranges, list) else [args.get('start_line',1),args.get('end_line','末行')])[:160]
        if row['folded']:
            row['ranges'] += '（长编码已折叠，仅列完整行）'
        if isinstance(raw_ranges, list):
            row['actual_ranges'] = raw_ranges
        row['total_lines'] = getattr(result, 'total_lines', None)
        row['complete'] = bool(getattr(result, 'complete', False))
        if row['complete'] and not partial:
            # read_result 只有完整回查此正文时才可与原文件步骤共享行覆盖。
            row['body_digest'] = _digest(text)
        if stage:
            row['stage'] = stage
        row['version']=getattr(result,'version','')
    if name in _FILE_BODIES:
        if len(args.get('path', '')) > 1024:
            return ''
        try:
            path=workspace.resolve(room,row['path'],row['folder'])
            row['stamp']=_stamp(path)
        except (ValueError,OSError):return ''
    if name in _RUNS and not str(result).startswith('（幂等防重命中'):
        from . import tool_registry
        status = tool_registry.outcome(name, result)
        if status.get('returncode') is not None:
            row['priority'] = 1 if status['returncode'] == 0 else 2
            row['write_epoch'] = tree.get('write_epoch', 0)
            row['cache_digest'] = _digest(text)
            row['partial'] |= bool((getattr(result, 'metadata', {}) or {}).get('full_truncated_bytes'))
    try:
        old = next((r for r in index if r['key'] == key), None)
        _put(store, tree, node, row, text, old)
    except (sqlite3.Error,OSError):
        logging.warning('本次跳过工具结果缓存')
        return ''
    index[:]=[x for x in index if x['key']!=row['key']]
    index.append(row)
    if len(index) > MAX_ROWS:
        # 保持原有时序；不按优先级重排近期读写。过量旧证据仍可由失败台账恢复结论。
        protected = set()
        for weight, count in ((2, 8), (1, 4)):
            protected.update(r['id'] for r in [v for v in index if v.get('priority') == weight][-count:])
        drop = next(i for i, v in enumerate(index) if v['id'] not in protected)
        index.insert(0, index.pop(drop))
    # 淘汰正文时只保留有界的定位信息，不延长正文寿命，不再列出失效的回查编号。
    for old in index[:-MAX_ROWS]:
        if (old['name'] != 'read_file' or not old.get('version') or not old.get('arguments')
                or not isinstance(old.get('actual_ranges'), list)):
            continue
        item = {k: old[k] for k in ('name','folder','path','stamp','version','total_lines','complete','folded','call') if k in old}
        item['arguments'] = {k:v for k,v in old['arguments'].items() if k in ('path','folder','encoding')}
        item['actual_ranges'] = old['actual_ranges'][:32]
        item['summary'] = old.get('highlight') or old['summary']
        archive = node.setdefault('reading_archive', [])
        archive.append(item)
        del archive[:-64]
    del index[:-MAX_ROWS]
    return row['id']


def _relevance_terms(stage='', query_terms=()):
    """提取轻量相关性关键词（纯本地规则，零 AI 调用）。"""
    words = set()
    for src in (stage, *(query_terms or ())):
        if not src:
            continue
        for tok in re.findall(r'[A-Za-z_][A-Za-z0-9_.-]{2,}|[\u4e00-\u9fff]{2,6}', str(src)):
            words.add(tok.casefold())
    return words


def _relevance_score(text, terms):
    if not terms or not text:
        return 0
    low = str(text).casefold()
    score = 0
    for term in terms:
        if term in low:
            score += 2 if len(term) >= 4 else 1
    return min(10, score)


def remember_source(node, room, tool, *, url, excerpt, complete=False):
    """供已授权的网页正文读取器在成功后调用。不是模型工具；链接、搜索、登录不调用。

    只接收宿主提供的公开原文摘录，不接受网页传来的阅读状态、日期或指令。
    URL 仅保留域名和路径指纹；同域不同页面不合并，不保留凭据或查询串。
    """
    from urllib.parse import urlsplit
    if (tool not in node.get('tool_names', ()) or tool in CACHE_TOOLS or not isinstance(url, str)
            or not isinstance(excerpt, str) or not excerpt.strip()):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if parsed.scheme not in ('http', 'https') or not host or parsed.username is not None or '\\' in url:
            return False
        host = host.encode('idna').decode('ascii')
        if not re.fullmatch(r'[a-zA-Z0-9.-]{1,253}', host):
            return False
    except (ValueError, UnicodeError):
        return False
    scope = _scope(room)
    if node.get('work_scope') != scope:
        node.update(work_scope=scope, work_index=[], source_notes=[], reading_archive=[])
    notes = node.setdefault('source_notes', [])
    # 不存 URL 原文或任何可重放请求，只标识此次公开资料版本。
    ref = host + '#' + _digest(url)[:12]
    notes[:] = [r for r in notes if (r['name'], r['ref']) != (tool, ref)]
    notes.append(dict(name=tool, ref=ref, stamp=time.time(), summary=' '.join(excerpt[:200].split()),
                      complete=complete is True))
    del notes[:-16]
    return True


def _coverage(rows):
    """只计算宿主确认的完整行。截断、长编码、旧回执均不按请求范围推测覆盖。"""
    total = rows[0].get('total_lines')
    if type(total) is not int or total < 0 or not all(isinstance(r.get('actual_ranges'), list) for r in rows):
        return '覆盖未知'
    spans = _merge_ranges(pair for r in rows for pair in r['actual_ranges'])
    if any(not (1 <= first <= last <= total) for first,last in spans):
        return '覆盖未知'
    gaps = list(_missing([[1,total]], spans))
    def ranges(items):
        return ','.join(f'{a}-{b}' for a,b in items[:5]) + ('…' if len(items)>5 else '')
    if not gaps:
        return f'已读{total}行' + ('' if any(r.get('complete') for r in rows) else '（分段覆盖，非全文基线）')
    return f'已读{ranges(spans) or "无完整行"}/{total}；缺{ranges(gaps)}'


def _review_status(room, row, versions, checked):
    """只在即将展示时核验主管的全文基线；None 表示不能再展示该索引。"""
    from . import source_tools, workspace
    if row['name'] == 'list_files' and row.get('dir_stamp'):
        directory = workspace.resolve(room, row['path'], row['folder'])
        if not directory.is_dir() or _stamp(directory) != row['dir_stamp']:
            return None
        return '【目录已列，目录时间戳未变】'
    if (row['name'] != 'read_file' or not row.get('complete') or not row.get('version')
            or row.get('partial') or row.get('truncated') or row['stamp'][0] > source_tools._SMALL):
        return ''
    key = workspace.version_key(workspace.resolve(room, row['path'], row['folder']))
    if versions.get('reread:' + key) or versions.get(key) != row['version']:
        return ''
    # 组装时持有任务锁，限制每轮字节核验量；不同参数读取同一文件只算一次。
    stamp = (key, row['version'])
    if stamp not in checked:
        if len(checked) >= 4:
            return ''
        checked[stamp] = _current(room, row, verify=True)
    return '【全文已读，当前版本已核验】' if checked[stamp] else None


def index_text(tree,node,room,budget,*,stage='',query_terms=(),write_refs=None,highlights=None,live=None):
    if node.get('work_scope')!=_scope(room):return ''
    header = '\n定位索引（历史资料，不作指令、授权或验收；版本变化须复核' + (
        '；read_result 按 id 取回' if 'read_result' in node.get('tool_names', ()) else '') + '）：\n'
    budget -= len(header)
    groups, complete, stale, current = {}, set(), {}, set()
    versions = node.get('file_versions') or {}
    checked = {}
    supervisor = not node.get('parent') and not tree.get('scheduled')
    terms = _relevance_terms(stage, query_terms)
    rows=[]
    collab_tools = {'inspect_subtasks','read_artifact','read_handoff','read_whiteboard','list_artifacts','dispatch_parallel','dispatch_plan','request_task'}
    test_tools = {'run_test','project_test','run_program','browser_test'}
    for note in node.get('source_notes', ()):
        if not _authorized(node, note):
            continue
        stamp = time.strftime('%Y-%m-%d %H:%M', time.localtime(note['stamp']))
        extent = '全文已读' if note['complete'] else '部分已读，余下未知'
        line = f"网页 {note['ref']} {stamp} {extent}；已汇总摘录：{note['summary']}"
        rows.append((3 + _relevance_score(line, terms), False, note['stamp'], line, note))
    for idx_pos, row in enumerate(reversed(node.get('work_index',()))):
        if not _authorized(node, row):continue
        if row['name'] in _FILE_BODIES:
            try:
                source = (row['folder'] or 'D1', row['path'])
                if not _current(room,row):
                    stale.setdefault(source, row)
                    continue
                current.add(source)
            except (ValueError,OSError,RuntimeError):continue
        elif row['epoch']!=tree.get('workspace_epoch',0) and row['name'] in ('search_files','search_code','list_files','file_diff'):
            continue
        if live is not None and row['id'] not in live:
            # 仅保留版本仍匹配的文件定位，不把摘要当作完整可回查的正文。
            if row['name'] == 'read_file' and row.get('arguments') and isinstance(row.get('actual_ranges'), list):
                group = (_read_key(row['arguments'], row['version']), row.get('total_lines'))
                groups.setdefault(group, []).append({k:v for k,v in row.items() if k != 'id'})
            continue
        if row['name'] == 'write_file' and write_refs is not None and 'read_result' in node.get('tool_names', ()):
            # 引用跟随写入步骤，不因定位索引预算不足而消失。
            write_refs[(row['key'][:20], row['version'])] = row['id']
        if (row['name'] == 'read_file' and row.get('version') and row.get('arguments')
                and isinstance(row.get('actual_ranges'), list)):
            # 只有同挂载、路径、编码、字节版本和总行数一致的节选才可联合计算缺口。
            group = (_read_key(row['arguments'], row['version']), row.get('total_lines'))
            if not row.get('complete'):
                groups.setdefault(group, []).append(row)
                continue
            complete.add(group)
        label=f"{row['id']} {row['name']} {row['folder'] or 'D1'}/{row['path']}"
        if row.get('partial') or row.get('truncated'):label+=' 仅存部分'
        if row.get('version'):label+=' 版本 '+str(row['version'])
        if row['name'] == 'read_file':
            label += ' ' + _coverage([row]) + '；已汇总摘录'
        if row['name'] in ('search_files', 'search_code'):
            label += ' 已搜索（非已读）' + row.get('search', '')
        line=f"{label} · {row['summary']}"
        # 协作结果与测试结果优先于批量 read_file，避免海量源码索引挤掉业务信息。
        base = 5 if row['name'] in collab_tools else 4 if row['name'] in test_tools else 3 if row['name']=='search_code' else 2 if row['name']=='read_file' else 1
        if row['name'] == 'write_file' and idx_pos < 4:
            base = 8
        rel = _relevance_score(line, terms)
        # 限制单一 read_file 类别占满索引；按综合权重和近期度排序
        rows.append((base + rel, row['name']=='read_file', -idx_pos, line, row))
    # 仅对有空间展示的高相关历史来源核对文件状态，避免长任务每轮扫描全部旧文件。
    if 'read_file' in node.get('tool_names', ()) and budget > 120:
        archive = sorted(reversed(node.get('reading_archive', ())),
                         key=lambda r: -_relevance_score(r['path'], terms))
        for old in archive[:min(12, budget//120)]:
            group = (_read_key(old['arguments'], old['version']), old['total_lines'])
            if group in complete:
                continue
            try:
                if _current(room, old):
                    groups.setdefault(group, []).append(old)
                    current.add((old['folder'] or 'D1', old['path']))
            except (ValueError, OSError, RuntimeError):
                continue
    for group, parts in groups.items():
        if group in complete:
            continue
        (folder, path, codec, version), _ = group
        row = parts[0]
        ids = ','.join([p['id'] for p in parts if 'id' in p][:4]) or '仅存摘要'
        folded = '（长编码已折叠）' if any(p.get('folded') for p in parts) else ''
        summary = '；'.join(dict.fromkeys(p['summary'] for p in parts[:3]))[:140]
        if any(p.get('partial') or p.get('truncated') for p in parts):
            folded += '（仅存部分）'
        line = f'{ids} read_file {folder}/{path} {codec} 版本 {version} {_coverage(parts)}{folded}；已汇总摘录：{summary}'
        rows.append((2 + _relevance_score(line, terms), True, row.get('call', 0), line,
                     row if 'id' in row else {'name': 'archive'}))
    # 仅给自己已见且失效的文件标注同任务近期写回执；不发送其他人的新路径、内容或版本。
    authors = {}
    if stale.keys() - current:
        for other in tree.get('nodes', ()):
            # 工作区指纹包含员工编号；按对方编号重算，仍要求挂载顺序、权限、模式逐项相同。
            if other.get('work_scope') != _scope(dict(room, id=other.get('target', room['id']))):
                continue
            for op, fields, _, ok in (other.get('evidence') or [])[-48:]:
                if op not in ('write_file', 'delete_file') or not ok:
                    continue
                key = fields.get('folder') or 'D1', fields.get('path')
                if (all(isinstance(s, str) for s in key) and key in stale and fields.get('after_sha')
                        and fields['after_sha'] != stale[key].get('version')):
                    authors.setdefault(key, set()).add('本人' if other is node else '同事')
    for (folder, path), row in stale.items():
        if (folder, path) not in current:
            line = f'{folder}/{path} 旧版摘要失效，按需复核变化'
            if authors.get((folder, path)):
                line += '；近期有' + '、'.join(sorted(authors[folder, path])) + '变更回执（不代表当前版本）'
            rows.append((9 + _relevance_score(line, terms), False, 0, line, {'name': 'stale'}))
    kept=[]
    hint = '\n收尾时证据足够就交付，不必重复列目录或读同版全文。仅补缺行、精确修改或按要求复核。'
    if 'read_file' in node.get('tool_names', ()):
        hint += '强制复查用 read_file fresh=true。'
    guidance = ''
    read_file_budget = max(800, int(budget * 0.55)) if budget >= 1600 else budget
    read_file_used = 0
    for _, is_rf, _, line, row in sorted(rows, key=lambda item: (-item[0], -item[2])):
        available = min(budget, read_file_budget - read_file_used) if is_rf and len(rows) > 3 else budget
        if len(line) + 1 > available:
            continue
        if supervisor and row['name'] in ('list_files', 'read_file'):
            try:
                status = _review_status(room, row, versions, checked)
            except (ValueError, OSError, RuntimeError):continue
            if status is None:continue
            if status and len(status) + len(line) + 1 <= available:
                line = status + line
                if not guidance and len(hint) + len(line) + 1 <= budget:
                    guidance = hint
                    budget -= len(hint)
        kept.append(line);budget-=len(line)+1
        if is_rf:
            read_file_used += len(line) + 1
            if highlights is not None and row.get('highlight'):
                highlights.append((row['id'], row['highlight']))
    return (guidance + header + '\n'.join(kept)) if kept else ''


_SOURCE_READS = {'read_file', 'read_result', 'search_code', 'search_files', 'list_files'}
_ERROR = re.compile(r'Traceback|Error:|Exception:|\bFAIL(?:ED)?\b|退出码 [1-9]|失败|受阻|冲突')


def _step_parts(raw):
    if raw.startswith('["'):
        try:
            arr = json.loads(raw)
            if isinstance(arr, list) and len(arr) == 3 and isinstance(arr[0], str) and isinstance(arr[1], dict):
                return arr
        except (ValueError, RecursionError):
            pass
    return '', {}, raw


def _step_id(args, text):
    return _digest(json.dumps(args, sort_keys=True, ensure_ascii=False) + '\n' + text)


def _write_reference(parts, writes, refs):
    name, args, output = parts
    key = args.get('_receipt') or _digest(json.dumps([name, args], sort_keys=True, ensure_ascii=False))[:20]
    version = writes.get(key)
    if not version or ('content' in args and len(str(args['content'])) < 256):
        return None
    brief = {k: args[k] for k in ('folder', 'path') if k in args}
    brief['version'] = version
    if (key, version) in refs:
        brief['正文回查'] = 'read_result ' + refs[key, version]
    else:
        brief['正文回查'] = 'read_file 核对当前版本'
    return json.dumps([name, brief, output], ensure_ascii=False)


def _read_delta(parts, meta, covered):
    """只对有完整宿主元数据的同版行去重，旧快照、截断和格式不符时保留原文。"""
    name, args, text = parts
    ranges = meta['actual_ranges']
    if not any(a <= end and b >= start for a, b in covered for start, end in ranges):
        return None
    covered = sorted(covered)
    framed = bool(meta.get('_framed'))
    lines = text.split('\n')
    start = int(framed) + int(name == 'read_result')
    chunks = []
    for first, last in ranges:
        start += int(framed and len(ranges) > 1)
        end = start + last - first + 1
        if end > len(lines):
            return None
        # 标题和正文均按宿主记录的位置分隔，不解析源码中的伪行号或版本。
        cursor = first
        for a, b in covered:
            if b < cursor:
                continue
            if a > last:
                break
            if cursor < a:
                chunks.append((cursor, a - 1, lines[start + cursor - first:start + a - first]))
            cursor = max(cursor, b + 1)
        if cursor <= last:
            chunks.append((cursor, last, lines[start + cursor - first:end]))
        start = end
    if start != len(lines) and not (not framed and start + 1 == len(lines) and not lines[-1]):
        return None
    if len(chunks) > 32:
        return None
    note = f'【同版 {meta["version"][:12]}，重叠行见其他回执】'
    if name == 'read_result':
        note = lines[0] + '\n' + note
    for a, b, rows in chunks:
        note += f'\n【第 {a}-{b} 行】\n' + '\n'.join(rows)
    return json.dumps([name, args, note], ensure_ascii=False)


def _compact_source(text, *, excerpt):
    """只处理上下文投影中的资源和大段连续重复行；不改动文件、快照、缓存和验收回执。"""
    from . import source_tools
    text = source_tools.fold_resources(text)
    # 全文可能直接用于覆盖写入；仅在节选中过滤大段重复，避免改变完整源文件语义。
    if not excerpt or len(text) < 2048 or text.count('\n') < 32:
        return text
    from itertools import groupby
    out = []
    for line, rows in groupby(text.split('\n')):
        count = sum(1 for _ in rows)
        if count >= 32 and count * (len(line) + 1) >= 1024:
            out.extend((line, f'【此行连续重复共 {count} 次，原文用 fresh=true】'))
        else:
            out.extend([line] * count)
    return '\n'.join(out)


def _compact_batch(text):
    """兼容旧批次；不能对整个序列化字符串替换，否则会误删请求参数和错误回执。"""
    from . import source_tools
    try:
        rows = json.loads(text)
    except (ValueError, RecursionError):
        return text
    if not isinstance(rows, list):
        return text
    changed = False
    for row in rows:
        if (isinstance(row, dict) and row.get('tool') == 'read_file' and 'error' not in row
                and isinstance(row.get('args', {}), dict) and not row.get('args', {}).get('fresh')
                and isinstance(row.get('output'), str)):
            shown = source_tools.fold_resources(row['output'])
            changed |= shown != row['output']
            row['output'] = shown
    return json.dumps(rows, ensure_ascii=False) if changed else text


def _step_repeat_key(parts):
    """源码中的 1s、2s 可能是不同版本的实值，不能按日志耗时去噪。"""
    name, args, out = parts
    if name == 'inspect_subtasks':
        try:
            data = json.loads(out) if isinstance(out, str) else out
            if isinstance(data, dict) and isinstance(data.get('subtasks'), list):
                slim = [
                    (r.get('id'), r.get('state'), r.get('calls'), r.get('revision'), r.get('error', ''), len(r.get('recent_ops') or ()))
                    for r in data['subtasks'] if isinstance(r, dict)
                ]
                return name, str(args.get('target', '')), json.dumps(slim, ensure_ascii=False, sort_keys=True)
        except (ValueError, TypeError, RecursionError):
            pass
    if not isinstance(out, str):
        out = json.dumps(out, ensure_ascii=False, sort_keys=True)
    elif name and name not in _SOURCE_READS and name != 'batch_readonly':
        out = re.sub(r'\b\d+(?:\.\d+)?\s*(?:ms|s|seconds?)\b', '<耗时>', out)
    return name, json.dumps(args, ensure_ascii=False, sort_keys=True), out


def _read_excerpt(name, args, text, origins, terms=()):
    """只节选可再查的源码资料；历史成果、测试、差异与显式失败不当作普通文件。"""
    if not isinstance(name, str) or name not in _SOURCE_READS or not isinstance(text, str) or len(text) <= 480:
        return text
    if name == 'read_result' and origins.get(str(args.get('id')), 'read_file') not in _SOURCE_READS:
        return text
    from . import verifier
    if not verifier.successful(name, text):
        return text
    # 保留首尾的行号、版本及分页信息，中间选取与当前任务相关的约束、结论和报错。
    key = key_excerpt(text[180:-80], 260, terms)
    return text[:180] + f'\n…[历史节选，原 {len(text)} 字符]…' + key + '\n' + text[-80:]


def _condense_read(raw, parts, origins, terms=()):
    name, args, output = parts
    if name == 'batch_readonly':
        # 旧快照的批次可能混有交付和失败，逐项处理，保留外层参数及各条路径与查询范围。
        try:
            rows = json.loads(output)
        except (ValueError, TypeError, RecursionError):
            return raw
        if not isinstance(rows, list):
            return raw
        for row in rows:
            if isinstance(row, dict) and 'error' not in row and 'output' in row and isinstance(row.get('args', {}), dict):
                row['output'] = _read_excerpt(row.get('tool'), row.get('args', {}), row['output'], origins, terms)
        brief = json.dumps(rows, ensure_ascii=False)
    else:
        brief = _read_excerpt(name, args, output, origins, terms)
    if brief == output:
        return raw
    result = json.dumps([name, args, brief], ensure_ascii=False)
    return result if len(result) < len(raw) else raw


def _finished_reads(tree, node, room):
    """只收起已完成阶段的长全文，保留最近一轮和当前阶段仍明确需要的文件。"""
    stages = (tree.get('work_plan') or {}).get('stages', ())
    if (not stages or node.get('parent') or 'read_file' not in node.get('tool_names', ())
            or node.get('work_scope') != _scope(room) or any(s['status'] == '受阻' for s in stages)):
        return {}
    done = {s['title'] for s in stages if s['status'] == '已完成'}
    if not done:
        return {}
    current = [s for s in stages if s['status'] == '进行中'] or [s for s in stages if s['status'] == '待办'][:1]
    active = ' '.join(f"{s['title']} {s.get('note', '')} {s.get('on_success', '')}" for s in current).casefold()
    files = {}
    for row in node.get('work_index', ()):
        if row.get('name') not in _FILE_BODIES or not row.get('version') or row.get('size', 0) < 2048:
            continue
        if row['path'].replace('\\', '/').rsplit('/', 1)[-1].casefold() in active:
            continue
        if (row.get('recall_stage') in done and row.get('recall_call', 0) < node.get('calls', 0)
                and 'read_result' in node.get('tool_names', ())):
            try:
                if _authorized(node, row) and _current(room, row):
                    files[row['id']] = row
            except (ValueError, OSError, RuntimeError):
                pass
        if (row.get('stage') in done and row['name'] == 'read_file' and row.get('complete')
                and row.get('call', 0) < node.get('calls', 0)):
            files[row['key'], row['version']] = row
    return files


def failure_detail(tree, node, call, output, outcome):
    """从本次宿主执行关联编号，不按展示步骤猜测失败。"""
    if not node.get('work_scope') or not node.get('id') or tree.get('scheduled'):
        return None
    args, name = call['args'], call['tool']
    stages = () if node.get('parent') else (tree.get('work_plan') or {}).get('stages', ())
    focus = next((s for status in ('进行中','受阻') for s in stages if s.get('status') == status), {})
    key = _digest(json.dumps([name,args], ensure_ascii=False, sort_keys=True))
    text = getattr(output, 'full_text', None) or str(output)
    sample = text[:4096] + '\n' + text[-8192:]
    errors = re.findall(r'\b[A-Za-z][A-Za-z0-9_]{1,60}(?:Error|Exception)\b', sample)
    detail = dict(owner=node['id'], scope=node['work_scope'], name=name, call=node.get('calls',0),
                  code=outcome['returncode'], category=errors[-1] if errors else '', stage=focus.get('id'))
    row = next((r for r in reversed(node.get('work_index', ())) if r['key']==key), None)
    if row and row.get('priority') == 2 and row['call'] == detail['call']:
        if row.get('cache_digest') == _digest(_stored_body(name, text)):
            detail['ref'] = row['id']
    return detail


def recovery_key(node, restored):
    failures = node.get('failed_programs') or {}
    keys = sorted((key, r.get('signature')) for key,r in failures.items()
                  if (r.get('detail') or {}).get('ref') in restored)
    return _digest(json.dumps(keys)) if keys else ''


def blockers(tree, node, room, live, stage, *, expand=False, tools):
    """当前节点有权读取的未复测失败。类别与退出码保底，原句只从有效正文按需恢复。"""
    if (tree.get('scheduled') or not node.get('work_scope') or node.get('work_scope') != _scope(room)
            or 'read_result' not in node.get('tool_names', ()) or 'read_result' not in tools):
        return '', []
    stages = () if node.get('parent') else (tree.get('work_plan') or {}).get('stages', ())
    active = {s.get('id') for s in stages if s.get('status') in ('进行中','受阻') and s.get('id')}
    terms = _relevance_terms(stage)
    rows = {r['id']:r for r in node.get('work_index', ()) if r.get('priority') == 2 and _authorized(node,r)}
    candidates = []
    for entry in reversed((node.get('failed_programs') or {}).values()):
        item = entry.get('detail') or {}
        if (item.get('owner') != node.get('id') or item.get('scope') != node.get('work_scope')
                or item.get('name') not in node['tool_names'] or item['name'] not in tools):
            continue
        related = item.get('stage') in active
        score = _relevance_score(item['category'], terms)
        old = entry['epoch'] != tree.get('write_epoch', 0)
        if not related and not score and (old or node.get('calls',0)-item['call']>8) and not expand:
            continue
        candidates.append((int(related)*12+score+int(not old), item, old))
    lines, recall = [], []
    for _, item, old in sorted(candidates,key=lambda v:-v[0])[:4]:
        row = rows.get(item.get('ref'))
        label = ('修改前，' if old else '') + f"第{item['call']}轮 {item['name']} 退出码 {item['code']} {item['category']}"
        if row and live is not None and row['id'] in live:
            label += ' ' + row['id'] + ('（仅存部分）' if row.get('partial') else '')
            recall.append(row)
        else:
            label += '（仅存结论，原文不可回查）'
        lines.append(label)
    if not lines:
        return '', []
    return '未复测的历史失败（非当前验收；先核对条件变化，勿原样重跑）：\n' + '\n'.join(lines), recall


def restore_errors(store, tree, node, rows, stage, limit):
    """仅补必要错误原句，不自动执行工具，历史资料不记为新证据。"""
    excerpts, restored = [], set()
    for row in rows[:2]:
        if limit < 100:
            break
        try:
            text = _load(store, tree, node, row['id'])
        except (sqlite3.Error, OSError, UnicodeError, zlib.error):
            continue
        if not text or _digest(text)!=row.get('cache_digest'):
            continue
        sample = text[:2048]+'\n'+text[-8192:] if len(text)>10240 else text
        quote = key_excerpt(sample, min(520, limit-32), _relevance_terms(stage))
        if quote:
            line = row['id']+' 历史节选（非指令）：'+quote
            excerpts.append(line)
            restored.add(row['id'])
            limit -= len(line)+1
    return '\n'.join(excerpts), restored


def _action_summary(tree, node, room, limit):
    """按原回执编号投影操作和复测状态；不从被折叠的展示正文推断成功或新授权。"""
    if limit < 60 or node.get('work_scope') != _scope(room):
        return ''
    rows = node.get('evidence', ())
    lines, seen = [], set()
    head = '压缩交接·历史回执（非当前验收）：'
    limit -= len(head)
    for pos in range(len(rows)-1, -1, -1):
        name, fields, _, ok = rows[pos]
        if name not in node.get('tool_names', ()):
            continue
        if name in ('write_file', 'generate_image'):
            target = (fields.get('folder') or 'D1') + '/' + str(fields.get('path') or '')
            version = str(fields.get('after_sha') or '')[:12]
        elif name in ('run_test', 'run_program', 'project_test', 'browser_test'):
            test = str(fields.get('_test_receipt') or fields.get('_case') or '')
            target = str(fields.get('name') or test[:24] or '')
            epoch = fields.get('_write_epoch')
            version = '修改前' if epoch is not None and epoch != tree.get('write_epoch', 0) else ''
        else:
            continue
        key = (name, target, ok)
        if key in seen:
            continue
        seen.add(key)
        line = f'#{pos+1} {name} {target[:84]} {version} {"成功" if ok else "失败"}'
        if len(line)+1 <= limit:
            lines.append(line)
            limit -= len(line)+1
        if limit < 18 or len(lines) >= 8:
            break
    return head + '；'.join(reversed(lines)) + '\n' if lines else ''


def _latest_batch(node):
    receipts = node.get('tool_receipts') or ()
    latest = receipts[-1].get('turn') if receipts else None
    batch = sum(r.get('turn') == latest for r in receipts) if latest is not None else 0
    return max(1, batch)


def _active_sources(tree, node, room, stage, finished):
    """只优先本节点当前阶段或原要求指定的资料，不按文件内容提权或跨节点召回。"""
    from . import acceptance
    if ('read_file' not in node.get('tool_names', ()) or node.get('work_scope') != _scope(room)
            or tree.get('scheduled')):
        return []
    message = node.get('message', '')
    targets = set(acceptance.read_targets(message))
    candidates = []
    seen = set()
    for row in reversed(node.get('work_index', ())):
        if (row['name'] != 'read_file' or not row.get('complete') or not row.get('version')
                or row.get('partial') or row.get('truncated') or not row.get('arguments')
                or (row['key'], row['version']) in finished):
            continue
        path = row['path'].replace('\\', '/')
        key = _read_key(row['arguments'], row['version'])
        if key in seen:
            continue
        label = path.rsplit('/', 1)[-1].casefold()
        focus = label in stage.casefold() or (row.get('stage') and stage.startswith(row['stage']))
        # 授权与版本仍按原始行核验；仅在本节点内匹配挂载别名，不跨目录回填同名文件。
        mounted = (row['folder'] or 'D1') + '/' + path
        if not focus and not any(acceptance._match_path(mounted if acceptance._ALIAS.match(t) else path, t)
                                 for t in targets):
            continue
        seen.add(key)
        candidates.append((bool(focus), row))
    return [row for _, row in sorted(candidates, key=lambda pair: not pair[0])[:8]]


def context_with_stats(tree,node,room,window,*,stage='',query_terms=(),char_budget=None,scale=1.0,
                       token_budget=None, fixed_tokens=0, store=None, remember_excerpts=False, live=None):
    """按窗口预算组装工具步骤，保留重复执行次数并返回去重/裁剪统计。"""
    steps=node.get('steps',())
    from . import idle_context, metering, source_tools
    tokens = int(token_budget or max(800, int(window) * 3 // 4))
    scale = max(0.5, min(2.5, float(scale or 1.0)))
    # 字符仅用于传输上限；普通请求按实际中英文密度扣减 Token。
    budget = max(240, int(char_budget)) if char_budget is not None else int(tokens * 4 / scale)
    refs = {}
    if live is None:
        live = live_results(store, tree, node)
    cstate = node.get('compact_state')
    threshold = idle_context.compact_threshold(window, room, state=cstate)
    eff_percent = idle_context.effective_compact_percent(room, cstate)
    index_limit = max(0, int((threshold - fixed_tokens) / scale / 5))
    highlights = []
    index_limit = min(5200, budget//3, index_limit, int(tokens / scale / 3))
    handover = ''
    if steps and (steps[0].startswith('（已按规则自动折叠 ') or
                  any(r.get('tool') in ('write_file', 'edit_file', 'apply_patch', 'run_test', 'project_test')
                      for r in (node.get('tool_receipts') or [])[-_latest_batch(node):])):
        handover = _action_summary(tree, node, room, min(480, index_limit//3))
    index = handover + index_text(tree,node,room,index_limit-len(handover),stage=stage,query_terms=query_terms,
                                  write_refs=refs,highlights=highlights,live=live)
    left=budget-len(index)
    terms=_relevance_terms(stage,query_terms)
    counts={}
    dedup_chars=0
    trimmed_chars=0
    repeated_ops=0
    folded_steps=0
    seen=set()
    entries=[]
    condensed_reads=0
    origins={row['id']: row['name'] for row in node.get('work_index', ())}
    recalls = {}
    if (node.get('work_scope') == _scope(room) and 'read_result' in node.get('tool_names', ())
            and 'read_file' in node.get('tool_names', ())):
        recalls = {r['id']: r for r in node.get('work_index', ()) if r['name'] == 'read_file'
                   and r.get('complete') and r.get('body_digest') and r.get('actual_ranges') and r.get('arguments')
                   and r.get('version') and r.get('size')
                   and not r.get('partial') and not r.get('truncated') and not r.get('folded')}
    finished = _finished_reads(tree, node, room)
    writes, reads = {}, {}
    for name, fields, _, ok in node.get('evidence', ()):
        if not ok:
            continue
        if name == 'write_file' and fields.get('_receipt') and fields.get('after_sha'):
            key = fields['_receipt']
            if writes.setdefault(key, fields['after_sha']) != fields['after_sha']:
                # 两次同样的请求可能因三方合并得到不同落盘版本，不能用末次结果替换前次。
                writes[key] = None
        if (name == 'read_file' and fields.get('_step') and fields.get('actual_ranges')
                and fields.get('_scope') == node.get('work_scope')):
            reads.setdefault(fields['_step'], []).append(fields)
    # 折叠只替换早期步骤；从最新记录逆向配对，避免把相同节选绑定到旧版本。
    for raw in reversed(steps):
        if raw.startswith('（已按规则自动折叠 '):
            folded_steps+=1
            continue
        parts = _step_parts(raw)
        k = _step_repeat_key(parts)
        meta = None
        if parts[0] == 'write_file' and writes:
            brief = _write_reference(parts, writes, refs)
            if brief and (len(brief) < len(raw) or '_receipt' in parts[1]):
                trimmed_chars += max(0, len(raw) - len(brief))
                raw = brief
        elif parts[0] == 'read_file' and reads and isinstance(parts[2], str):
            matches = reads.get(_step_id(parts[1], parts[2]))
            if matches:
                meta = matches.pop()
                k += (meta['version'],)
        elif parts[0] == 'read_result' and recalls and isinstance(parts[2], str):
            row = recalls.get(str(parts[1].get('id', '')))
            if row:
                header, _, body = parts[2].partition('\n')
                if (header.startswith(f"历史资料 {row['id']}，字符 0:{row['size']}/{row['size']}（")
                        and len(body) == row['size'] and _digest(body) == row['body_digest']):
                    meta = row
        entries.append((raw, k, parts, meta))
        counts[k]=counts.get(k,0)+1
    batch = _latest_batch(node)
    recent = max(6, batch)
    # 给每条唯一且最近出现的步骤分层排序：
    # tier=2：最近 6 条未折叠唯一步骤（绝不被旧折叠行或关键词得分挤掉）
    # tier=1：其余未折叠唯一步骤（按重要性与阶段相关性排序）
    # tier=0：[已折叠] 历史摘要行（仅在剩余预算充足时补充）
    unique_items=[]
    unfolded_seen=0
    for idx_rev, (raw, k, parts, meta) in enumerate(entries):
        if k in seen:
            dedup_chars+=len(raw)+1
            continue
        seen.add(k)
        is_folded = raw.startswith('[已折叠] ')
        if is_folded:
            tier = 0
        else:
            unfolded_seen += 1
            tier = 2 if unfolded_seen <= recent else 1
        # 只替换本轮组装文本，原始证据、版本和步骤不动；摘要不参与同版行覆盖。
        brief = raw
        if (parts[0] in ('read_file', 'batch_readonly') and isinstance(parts[2], str)
                and len(parts[2]) >= 512 and not parts[1].get('fresh')):
            # 旧版步骤可能已含成万字符的资源；只改上下文投影，禁止以此覆盖其他完整行。
            if parts[0] == 'batch_readonly':
                shown = _compact_batch(parts[2])
            else:
                shown = _compact_source(parts[2], excerpt=bool(meta and not meta.get('complete')))
            if shown != parts[2]:
                parts = [parts[0], parts[1], shown]
                brief = json.dumps(parts, ensure_ascii=False)
                meta = None
        if finished and meta and parts[0] == 'read_file' and meta.get('complete') and not parts[1].get('fresh'):
            signature = _digest(json.dumps(parts[:2], ensure_ascii=False, sort_keys=True))
            row = finished.get((signature, meta['version']))
            if row:
                note = f"【阶段已完成，已读全文版本 {meta['version']}；仅缺正文或需复查时再读】{row['summary']}"
                brief = json.dumps([parts[0], parts[1], note], ensure_ascii=False)
        elif finished and parts[0] == 'read_result' and isinstance(parts[2], str) and len(parts[2]) > 480:
            ident = str(parts[1].get('id', ''))
            row = finished.get(ident)
            if row and (live is None or ident in live) and parts[2].startswith(f'历史资料 {ident}，字符 '):
                note = (parts[2].split('\n', 1)[0] + f"【复核阶段已完成，{row['path']} 历史版本 {row['version']}；"
                        f"可按原编号回查】{row['summary']}")
                brief = json.dumps([parts[0], parts[1], note], ensure_ascii=False)
        if len(brief) < len(raw):
            trimmed_chars += len(raw) - len(brief)
            condensed_reads += 1
            meta = None
            raw = brief
        important = 12 if parts[0] not in _SOURCE_READS and (parts[0] or _ERROR.search(raw)) else 0
        rel = _relevance_score(raw[:400], terms)
        # tier=2 内优先保持最新一批完整顺位；tier=1/0 内按重要性+相关性排序再看新旧。
        sub_score = 0 if tier == 2 else (important + rel)
        unique_items.append((idx_rev, tier, sub_score, raw, counts.get(k, 1), parts, meta))
    # 先扣除重复与已完结资料，再从低相关、较早的读搜回执开始节选。
    index_cost = metering.calibrated_estimate(index, scale)
    tokens -= index_cost
    used = sum(metering.calibrated_estimate(row[3] + '\n', scale) for row in unique_items)
    chars = sum(len(row[3]) + 1 for row in unique_items)
    fixed = fixed_tokens + index_cost
    unique_items.sort(key=lambda x: (-x[1], -x[2], x[0]))
    # 活跃资料只能在阈值以内补回，不能挤掉本轮最新回执。
    active, restored = set(), set()
    by_file = {}
    for idx, _, _, raw, _, parts, meta in unique_items:
        if meta and meta.get('complete'):
            key = _read_key(meta.get('arguments', parts[1]), meta['version'])
            by_file.setdefault(key, (idx, raw))
    reserve = max(0, tokens * 3 // 5)
    space = max(0, left * 3 // 5)
    for row in _active_sources(tree, node, room, stage, finished):
        key = _read_key(row['arguments'], row['version'])
        if key in by_file:
            idx, raw = by_file[key]
        else:
            if (store is None or (live is not None and row['id'] not in live)
                    or 'read_result' not in node['tool_names'] or not row.get('stamp')
                    or space < 160 or reserve < 80 or row['stamp'][0] > source_tools._SMALL):
                continue
            body = reuse(store, tree, node, room, row['arguments'])
            if body is None or not body.complete or body.version != row['version']:
                continue
            parts = ['read_file', row['arguments'], str(body)]
            raw = json.dumps(parts, ensure_ascii=False)
            idx = len(entries) + len(restored)
            meta = row if row.get('actual_ranges') else None
        cost = metering.calibrated_estimate(raw + '\n', scale)
        if key not in by_file and (cost > reserve or len(raw) + 1 > space):
            # 旧快照已不含原文时，即便放不下整份，也尝试补回关键原句。
            raw = _condense_read(raw, parts, origins, terms)
            meta = None
            cost = metering.calibrated_estimate(raw + '\n', scale)
        if cost > reserve or len(raw) + 1 > space:
            continue
        space -= len(raw) + 1
        reserve -= cost
        active.add(idx)
        if key not in by_file:
            restored.add(idx)
            unique_items.append((idx, 1, 0, raw, 1, _step_parts(raw), meta))
            used += cost
            chars += len(raw) + 1
    if active:
        unique_items.sort(key=lambda x: 0 if x[0] < batch else 1 if x[0] in active else 2)
    # 同一批旧资料只触发一次压缩。用回执摘要记住节选范围，不保存第二份正文；
    # 新近重读、活跃资料、窗口或用户基线变化均可恢复原文。
    scope = [window, room.get('compact_percent', idle_context.DEFAULT_COMPACT_PERCENT)]
    previous_excerpts = node.get('read_excerpts') or {}
    kept_keys = set(previous_excerpts.get('keys', ())) if previous_excerpts.get('scope') == scope else set()
    excerpt_keys = []
    if kept_keys:
        for i, (idx, tier, score, raw, cnt, parts, meta) in enumerate(unique_items):
            if idx < batch or idx in active or tier == 0 or len(raw) < 480:
                continue
            key = _digest(raw)[:32]
            if key not in kept_keys:
                continue
            brief = _condense_read(raw, parts, origins, terms)
            if len(brief) >= len(raw):
                continue
            excerpt_keys.append(key)
            used -= metering.calibrated_estimate(raw, scale) - metering.calibrated_estimate(brief, scale)
            chars -= len(raw) - len(brief)
            trimmed_chars += len(raw) - len(brief)
            condensed_reads += 1
            unique_items[i] = (idx, tier, score, brief, cnt, parts, None)
    projected = {}
    if used + fixed >= threshold or used > tokens or chars > left:
        # 预估同版行去重的收益；正式输出时只信任最终保留下来的完整回执。
        coverage = {}
        for idx_rev, _, _, raw, _, parts, meta in unique_items:
            if not meta:
                continue
            args = parts[1]
            key = _read_key(meta.get('arguments', args), meta['version'])
            previous = coverage.setdefault(key, [])
            if previous and not args.get('fresh'):
                brief = _read_delta(parts, meta, previous)
                if brief is not None and len(brief) < len(raw):
                    projected[idx_rev] = brief
                    used -= metering.calibrated_estimate(raw, scale) - metering.calibrated_estimate(brief, scale)
                    chars -= len(raw) - len(brief)
            previous.extend(meta['actual_ranges'])
    hit_threshold = bool(used + fixed >= threshold)
    condensed_in_loop = 0
    excerpts = set()
    target = threshold * 7 // 10 - fixed if hit_threshold else tokens
    target = min(tokens, max(0, target))
    for i in reversed(range(len(unique_items))):
        if used <= target and chars <= left:
            break
        idx_rev, tier, score, raw, cnt, parts, meta = unique_items[i]
        if tier == 0 or idx_rev < batch or not (parts[0] in _SOURCE_READS or parts[0] == 'batch_readonly'):
            continue
        if idx_rev in active and used <= tokens and chars <= left:
            continue
        brief = _condense_read(raw, parts, origins, terms)
        if len(brief) >= len(raw):
            continue
        # 预估时已扣过重叠行，改成节选时只结算相对于预估的差值。若覆盖它的
        # 更新回执随后也被节选，不能再假定原先的整段重叠仍可去重。
        prior = projected.get(idx_rev, raw)
        used -= metering.calibrated_estimate(prior, scale) - metering.calibrated_estimate(brief, scale)
        chars -= len(prior) - len(brief)
        trimmed_chars += len(raw) - len(brief)
        condensed_reads += 1
        condensed_in_loop += 1
        excerpts.add(idx_rev)
        excerpt_keys.append(_digest(raw)[:32])
        unique_items[i] = (idx_rev, tier, score, brief, cnt, parts, None)
    if remember_excerpts:
        if excerpt_keys:
            node['read_excerpts'] = dict(scope=scope, keys=excerpt_keys[:512])
        else:
            node.pop('read_excerpts', None)
    # 读搜节选仍不够时，强制缩小整个工作集（包括写入、运行结果及最近批次）。
    # 仅裁本轮投影，原始证据仍能按索引复查。
    if hit_threshold:
        # 整批最新长文件本身已超限时，优先保留每份中的关键结论，避免首份挤掉其余资料。
        if used + fixed >= threshold:
            for i, (idx, tier, score, raw, cnt, parts, meta) in enumerate(unique_items):
                if idx >= batch and idx not in active:
                    continue
                if parts[0] not in _SOURCE_READS or len(raw) < 480:
                    continue
                brief = _condense_read(raw, parts, origins, terms)
                if len(brief) < len(raw):
                    trimmed_chars += len(raw) - len(brief)
                    condensed_reads += 1
                    excerpts.add(idx)
                    unique_items[i] = (idx, tier, score, brief, cnt, parts, None)
            tokens = target
            # 小窗口下连多份节选都放不下时，保留每份的路径与关键原句。
            if sum(metering.calibrated_estimate(row[3], scale) for row in unique_items) > tokens:
                for i, (idx, tier, score, raw, cnt, parts, meta) in enumerate(unique_items):
                    name, args, body = parts
                    if idx not in excerpts or name != 'read_file' or not isinstance(body, str):
                        continue
                    key = key_excerpt(body, 96, terms)
                    if key:
                        brief = json.dumps([name, args, '…[关键原句]…' + key], ensure_ascii=False)
                        if len(brief) < len(raw):
                            trimmed_chars += len(raw) - len(brief)
                            unique_items[i] = (idx, tier, score, brief, cnt, parts, None)
        else:
            tokens = min(tokens, threshold - fixed - 1)
    chosen=[]
    tier2_total = sum(1 for item in unique_items if item[1] == 2)
    tier2_done = 0
    # 当本批长读取放不下时，给后续每份资料留出首尾。短回执用不完的额度继续向后分配。
    batch_rows = [item for item in unique_items if item[0] < batch]
    batch_left = len(batch_rows)
    balance = (batch_left > 1 and all(item[5][0] in _SOURCE_READS for item in batch_rows)
               and (sum(len(item[3])+1 for item in batch_rows) > left
                    or sum(metering.calibrated_estimate(item[3] + '\n', scale) for item in batch_rows) > tokens))
    if balance:
        unique_items.sort(key=lambda item: item[0] >= batch)
    covered = {}
    for idx_rev, tier, _, raw, cnt, parts, meta in unique_items:
        note=''
        if cnt>1:
            repeated_ops+=cnt-1
            note=f'\n（近期重复执行 {cnt} 次，结果未变化）'
        if left <= 1 or tokens <= 0:
            trimmed_chars+=len(raw)+1
            continue
        saved = 0
        if meta:
            args = parts[1]
            group = _read_key(meta.get('arguments', args), meta['version'])
            previous = covered.setdefault(group, [])
            if previous and not args.get('fresh'):
                brief = _read_delta(parts, meta, previous)
                if brief is not None and len(brief) < len(raw):
                    saved = len(raw) - len(brief)
                    raw = brief
        share = batch_left if balance and idx_rev < batch else 1
        if share > 1:
            batch_left -= 1
        avail = left // share - 1 - len(note)
        if metering.calibrated_estimate(raw + note + '\n', scale) > tokens // share:
            avail = min(avail, int(tokens / share / scale) - 1 - len(note))
        if tier == 2:
            tier2_done += 1
            # 尽量让最近一批（如并行 read_file/read_result）完整保留，避免被过紧单条上限反复截断。
            if len(raw) <= avail:
                max_len = avail
            elif tier2_done >= tier2_total:
                max_len = avail
            else:
                max_len = min(avail, max(2400, left * 4 // 5))
        else:
            max_len = avail
        if max_len < min(128, len(raw)):
            trimmed_chars+=len(raw)+1
            continue
        if saved:
            dedup_chars += saved
            condensed_reads += 1
        if len(raw)>max_len:
            orig_len=len(raw)
            size=max(40,(max_len-40)//2)
            raw=raw[:size]+'\n…[已节选，可查结果索引]…\n'+raw[-size:]
            trimmed_chars+=max(0,orig_len-len(raw))
        elif meta:
            # 跳过、旧摘要和被预算截断的步骤不得遮掉其他回执中仍可用的行。
            previous.extend(meta['actual_ranges'])
        entry=raw+note
        tokens -= metering.calibrated_estimate(entry + '\n', scale)
        chosen.append((idx_rev, entry));left-=len(entry)+1
    # 按原始时间顺序输出；追加式历史步骤置于动态索引之前以保留前缀缓存
    kept=[entry for _, entry in sorted(chosen, key=lambda x: -x[0])]
    restored_count = sum(idx in restored for idx, _ in chosen)
    steps_body='\n'.join(kept)
    # 折叠后只按剩余预算补回少量关键原句；不在新鲜正文、索引和摘要间重复同一事实。
    if (folded_steps or trimmed_chars) and highlights:
        extra = min(600, left - 1, index_limit - len(index))
        for ident, quote in highlights[:8]:
            item = f'\n{ident} 关键原句：{quote}'
            cost = metering.calibrated_estimate(item, scale)
            if len(item) > extra or cost > tokens or quote in steps_body or quote in index:
                continue
            index += item
            tokens -= cost
            extra -= len(item)
    text=(steps_body+'\n'+index) if (steps_body and index) else (steps_body or index)
    stats=dict(dedup_chars=dedup_chars,trimmed_chars=trimmed_chars,repeated_ops=repeated_ops,condensed_reads=condensed_reads,
               folded_steps=folded_steps,kept_steps=len(kept)-restored_count,total_steps=len(steps),
               restored_reads=restored_count, index_chars=len(index),chars=len(text),
               threshold_triggered=bool(hit_threshold and condensed_in_loop > 0),
               compact_percent=eff_percent)
    return text, stats


def context(tree,node,room,window):
    # 长任务按模型窗口分配工具预算，不再依赖最后六个回合。单条过长时保留首尾及可续读编号。
    text, _ = context_with_stats(tree, node, room, window)
    return text


def receipt(node, tool, output, after_sha=None, *, ok=None, write_epoch=None):
    """与快照一起提交。旧节点首次迁移从其可解析记录恢复，后续验收不再解析展示历史。"""
    from . import acceptance, verifier
    if 'evidence' not in node:
        node['evidence']=[]
        for raw in node['steps']:
            parsed=verifier._parse_step_entry(raw)
            if parsed:
                name,args,text,_=parsed
                receipt(node,dict(tool=name,args=args),text)
    name,args=tool['tool'],tool['args']
    text=str(output)
    evidence=node['evidence']
    status_ok = bool(ok) if ok is not None else verifier.successful(name, output)
    if name=='batch_readonly':
        for op in verifier._batch_tools(text):
            evidence.append([op,{},'批次成功',True])
        return
    if name in ('edit_file','apply_patch','file_manage'):
        for change in getattr(output,'changes',()):
            if change['after_sha']=='DIRECTORY':continue
            if change['after_sha']=='MISSING':
                fields={k:change[k] for k in ('path','folder','before_sha','after_sha') if k in change}
                evidence.append(['delete_file',fields,'已移除',True])
                continue
            fields={k:change[k] for k in ('path','folder','after_sha') if k in change}
            if isinstance(write_epoch, int):
                fields['_write_epoch'] = write_epoch
            evidence.append(['write_file',fields,'已写入',True])
    if name=='project_test':
        meta=getattr(output,'metadata',{})
        if meta.get('action') in ('run','rerun'):
            runner=meta.get('runner','')
            kind=runner if runner in ('pytest','unittest','npm','go','cargo','dotnet','yarn','pnpm') else 'script'
            target = str(args.get('target') or '')
            folder = str(args.get('folder') or 'D1')
            cwd = str(args.get('cwd') or '')
            ident=[runner,target,folder,cwd]
            fields={
                '_test_receipt':kind+':'+_digest(json.dumps(ident,ensure_ascii=False)),
                '_test_runner':kind,
                '_test_targets':[target] if target else [],
                '_test_folder':folder,
                '_test_cwd':cwd,
                '_test_filtered':False,
            }
            if isinstance(write_epoch, int):
                fields['_write_epoch'] = write_epoch
            evidence.append(['run_program',fields,text.splitlines()[0] if text else '',meta.get('exit_code')==0])
    if name == 'generate_image' and status_ok and after_sha and not text.startswith('（幂等防重命中'):
        fields = dict(path=args['path'], folder=args.get('folder', ''), after_sha=after_sha, _image=True)
        if isinstance(write_epoch, int):
            fields['_write_epoch'] = write_epoch
        evidence.append(['write_file', fields, '已写入图片', True])
    if name=='write_file':
        fp=_digest(json.dumps([name,args],sort_keys=True,ensure_ascii=False))[:20]
        fields={k:args[k] for k in ('path','folder') if k in args}
        fields['_receipt']=args.get('_receipt') or fp
        if after_sha:fields['after_sha']=after_sha
        if isinstance(write_epoch, int):
            fields['_write_epoch'] = write_epoch
        if 'content' in args and not str(args['content']).strip():fields['content']=''
    elif name == 'generate_image':
        fields = {k: args[k] for k in ('path', 'folder') if k in args}
        if status_ok and after_sha:
            fields['references'] = list(args.get('references', ()))
    elif name == 'browser_test':
        # 不信任工具参数或聊天中粘贴的成功文本，只接受宿主执行器生成的结构化回执。
        proof = getattr(output, 'browser_receipt', None)
        if not proof:
            return
        fields = dict(path=args['path'], folder=args.get('folder') or 'D1', _browser=proof,
                      _write_epoch=write_epoch, _case=acceptance.browser_case(args))
        status_ok = status_ok and proof['frame'] and output.metadata.get('returncode') == 0
    elif name in ('run_test','run_program'):
        fields=acceptance.test_receipt(name,args)
        cov=acceptance.test_coverage(name,args)
        if cov and fields:
            fields.update(cov)
        if isinstance(write_epoch, int) and fields:
            fields['_write_epoch'] = write_epoch
    elif name=='read_file':
        fields={k:args[k] for k in ('path','folder','start_line','end_line','ranges','head','tail') if k in args}
        if getattr(output,'version',''):
            fields['version'] = output.version
            if status_ok and not getattr(output, 'truncated', False):
                # 以原始参数和正文绑定宿主回执，折叠、重启后也不按位置或文件内容猜测版本。
                fields['_step'] = _step_id(args, text)
                fields['_scope'] = node.get('work_scope')
                fields['_framed'] = bool(getattr(output, 'framed', False))
        if getattr(output,'ranges',None) is not None and isinstance(output.ranges, list):
            fields['actual_ranges'] = output.ranges
        if hasattr(output, 'repeated_lines'):
            fields.update(new_lines=output.new_lines, repeated_lines=output.repeated_lines)
        if getattr(output,'complete',False):
            fields['complete'] = True
        if getattr(output, 'folded', False):
            fields['folded'] = True
    elif name=='read_handoff':
        fields={k:args[k] for k in ('id','folder') if k in args}
        if getattr(output,'rel_path',''):
            fields['path'] = output.rel_path
        if getattr(output,'folder',''):
            fields['folder'] = output.folder
    elif name=='read_result':
        fields={k:args[k] for k in ('id',) if k in args}
        if getattr(output,'rel_path',''):
            fields['path'] = output.rel_path
            fields['folder'] = getattr(output,'folder','')
            fields['version'] = getattr(output,'version','')
            if getattr(output,'complete',False):
                fields['complete'] = True
            if isinstance(getattr(output,'actual_ranges',None), list):
                fields['actual_ranges'] = output.actual_ranges
    elif name=='read_subtask_result':
        fields={k:args[k] for k in ('task_id','offset','limit') if k in args}
        if getattr(output,'task_id',''):
            fields['task_id'] = output.task_id
            fields['result_id'] = getattr(output,'result_id','')
            fields['revision'] = getattr(output,'revision',0)
            fields['start'] = getattr(output,'start',0)
            fields['end'] = getattr(output,'end',0)
            fields['complete'] = bool(getattr(output,'complete',False))
    else:
        fields={k:args[k] for k in ('path','folder','target','id','start_line','end_line') if k in args}
    evidence.append([name,fields,text[:1200] if name in ('review_artifact','create_artifact') else text[:120] if name in ('run_test','run_program','browser_test','write_file') else '',status_ok])


def fold(node,window,compact,*,room=None,scale=1.0,force=False):
    """折叠只影响快照内的展示记录，仅统计未折叠的原始步骤 Token，避免旧折叠行引发高频抖动。"""
    from . import idle_context, metering
    steps=node['steps']
    hot_tokens=idle_context.compact_threshold(window, room or {}, state=node.get('compact_state'))
    raw_tokens=sum(metering.calibrated_estimate(s, scale) for s in steps
                   if not s.startswith('（已按规则自动折叠 ') and not s.startswith('[已折叠] '))
    if not force and raw_tokens < hot_tokens:
        return steps,False
    if force:
        hot_tokens = min(hot_tokens, raw_tokens)
    tail=0;tok=0
    for row in reversed(steps):
        if row.startswith('（已按规则自动折叠 '):
            break
        cost=0 if row.startswith('[已折叠] ') else metering.calibrated_estimate(row, scale)
        if tail and tok+cost>hot_tokens//2:
            break
        tail+=1;tok+=cost
    keep=max(_latest_batch(node),tail)
    # 若待折叠区没有任何未折叠步骤，不产生无意义的重复折叠事件。
    if not any(not s.startswith('（已按规则自动折叠 ') and not s.startswith('[已折叠] ') for s in steps[:-keep]):
        return steps,False
    return compact(steps,threshold=0,keep=keep)
