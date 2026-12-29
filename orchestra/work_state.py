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
'''
CACHE_TOOLS = {'search_files','search_code','read_file','list_files','file_diff','git','project_test','run_program','run_test'}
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


def _current(room,row):
    from . import workspace
    path = workspace.resolve(room,row['path'],row['folder'])
    return _stamp(path)==row.get('stamp')


def _load(store,tree,node,ident):
    with store.open() as db:
        hit=db.execute('SELECT body FROM tool_outputs WHERE task=? AND node=? AND id=? AND stamp>?',
                       (tree['id'],node['id'],ident,time.time()-TTL)).fetchone()
    return None if hit is None else zlib.decompress(hit[0]).decode('utf8')


def _put(store,tree,node,ident,text):
    now=time.time()
    with store.open() as db:
        db.execute('INSERT INTO tool_outputs VALUES(?,?,?,?,?)',
                   (ident,tree['id'],node['id'],now,zlib.compress(text.encode('utf8'),1)))
        db.execute('DELETE FROM tool_outputs WHERE stamp<?',(now-TTL,))
        db.execute('''DELETE FROM tool_outputs WHERE id IN (SELECT id FROM tool_outputs WHERE task=?
                      ORDER BY stamp DESC LIMIT -1 OFFSET ?)''',(tree['id'],MAX_ROWS))
        db.execute('''DELETE FROM tool_outputs WHERE id IN (SELECT id FROM tool_outputs
                      ORDER BY stamp DESC LIMIT -1 OFFSET 1024)''')


def clear(store,tree):
    with store.open() as db:
        db.execute('DELETE FROM tool_outputs WHERE task=?',(tree['id'],))
    for node in tree['nodes']:
        for key in ('work_index','work_scope','loop_hint'):
            node.pop(key,None)


def _open_result_meta(store, tree, node, room, ident):
    row = next((x for x in node.get('work_index', ()) if x['id'] == ident), None)
    if row and row['name'] == 'read_file' and _scope(room) == node.get('work_scope'):
        return row
    return None


def open_result(store,tree,node,room,args):
    ident=args.get('id')
    row=next((x for x in node.get('work_index',()) if x['id']==ident),None)
    require(row and row['name'] in node.get('tool_names',()) and _scope(room)==node.get('work_scope'),
            '该结果已过期或无权访问，请在当前工作区重新查询')
    if row['name']=='read_file':
        try:
            from . import workspace
            require(_current(room,row) and row.get('version'),'原文件已变化，请重新读取')
            path=workspace.resolve(room,row['path'],row['folder'])
            digest=hashlib.sha256()
            with path.open('rb') as f:
                for block in iter(lambda:f.read(131072),b''):
                    digest.update(block)
            require(digest.hexdigest()==row['version'] and _current(room,row),'原文件已变化，请重新读取')
        except OSError as exc:
            raise ValueError('原文件已不可用，请重新查询') from exc
    text=_load(store,tree,node,ident)
    require(text is not None,'该结果已过期，请重新查询')
    offset,limit=args.get('offset',0),args.get('limit',6000)
    require(type(offset) is type(limit) is int and 0<=offset<=len(text) and 1<=limit<=24000,'请指定有效字符偏移和页长（1～24000）')
    end=min(len(text),offset+limit)
    out = Reused(f'历史资料 {ident}，字符 {offset}:{end}/{len(text)}（不代表当前版本或新执行）\n'+text[offset:end])
    out.ref = ident
    if row['name'] == 'read_file':
        out.version = row.get('version', '')
        out.rel_path = row.get('path', '')
        out.folder = row.get('folder', '')
        out.actual_ranges = row.get('actual_ranges')
        out.complete = bool(row.get('complete'))
    return out


class Reused(str):
    pass


def reuse(store,tree,node,room,args):
    # 重新取得授权路径与快照；历史命中不刷新写权限或部分读取的全文基线。
    if node.get('work_scope')!=_scope(room) or args.get('fresh'):
        return None
    from . import workspace
    is_full = not any(k in args for k in ('start_line', 'end_line', 'ranges', 'head', 'tail'))
    versions = node.get('file_versions') or {}
    for row in reversed(node.get('work_index',())):
        if row['name']!='read_file' or row.get('arguments')!=args or not row.get('stamp') or row.get('partial'):
            continue
        try:
            path=workspace.resolve(room,row['path'],row['folder'])
            key=workspace.version_key(path)
            if not _current(room,row) or versions.get('reread:'+key):
                return None
            if not row.get('version') or path.stat().st_size>16777216:
                return None
            # 基线与缓存版本不一致时（如 A->B->A 恢复）必须回落真实读取以刷新编辑基线；
            # 节选缓存绝不能取得全文编辑资格。
            if is_full:
                if versions.get(key) != row['version']:
                    return None
            else:
                if versions.get('partial:' + key) != row['version'] and versions.get(key) != row['version']:
                    return None
            h=hashlib.sha256()
            with path.open('rb') as f:
                for chunk in iter(lambda:f.read(131072),b''):
                    h.update(chunk)
            if h.hexdigest()!=row['version']:
                return None
            text=_load(store,tree,node,row['id'])
            if text is not None and _current(room,row):
                result=Reused(text)
                result.ref=row['id']; result.version=row['version']
                result.total_lines=row.get('total_lines')
                result.ranges=row.get('actual_ranges')
                result.complete=bool(row.get('complete'))
                return result
        except (ValueError,OSError,sqlite3.Error,zlib.error):
            return None
    return None


def _finding(text):
    lines=text.splitlines()
    pattern=r'\b(?:class|def|function|const|fun|import)\s+\w+|^[+-][^+-]|\w+\s*=|\w+\.\w+:\d+'
    matches=[s.strip()[:110] for s in lines[:1500] if re.search(pattern,s[:200])]
    return (' · '.join(matches[:2]) or text[:180]).replace('\n',' ')[:220]


def remember(store,tree,node,room,name,args,result):
    if name not in CACHE_TOOLS or not isinstance(result,str):
        return ''
    if isinstance(result,Reused):
        return result.ref
    from . import tasks,workspace
    scope=_scope(room)
    if node.get('work_scope')!=scope:
        node.update(work_scope=scope,work_index=[])
    index=node['work_index']
    ident='R'+tasks.uid()[:14]
    text=getattr(result,'full_text',None) or str(result)
    if not isinstance(text,str):text=str(result)
    partial=len(text)>MAX_BODY
    if partial:text=text[:MAX_BODY-80]+'\n[超出结果存储上限，未保留余下内容]'
    row=dict(id=ident,name=name,folder=str(args.get('folder') or '')[:8],path=str(args.get('path') or '')[:1024],
             partial=partial,size=len(text),epoch=tree.get('workspace_epoch',0),summary=_finding(str(result)),
             key=_digest(json.dumps([name,args],ensure_ascii=False,sort_keys=True)),call=node.get('calls',0))
    if name=='read_file':
        row['arguments']={k:v for k,v in args.items() if k in ('folder','path','start_line','end_line','ranges','head','tail','offset','limit','encoding')}
        raw_ranges = getattr(result,'ranges','')
        row['ranges']=str(raw_ranges or [args.get('start_line',1),args.get('end_line','末行')])[:160]
        if isinstance(raw_ranges, list):
            row['actual_ranges'] = raw_ranges
        row['total_lines'] = getattr(result, 'total_lines', None)
        row['complete'] = bool(getattr(result, 'complete', False))
        row['version']=getattr(result,'version','')
        try:
            path=workspace.resolve(room,row['path'],row['folder'])
            row['stamp']=_stamp(path)
        except (ValueError,OSError):return ''
    try:
        _put(store,tree,node,ident,text)
    except (sqlite3.Error,OSError):
        logging.warning('本次跳过工具结果缓存')
        return ''
    index[:]=[x for x in index if x['key']!=row['key']]
    index.append(row)
    del index[:-MAX_ROWS]
    return ident


def index_text(tree,node,room,budget):
    if node.get('work_scope')!=_scope(room):return ''
    rows=[]
    for row in reversed(node.get('work_index',())):
        if row['name'] not in node.get('tool_names',()):continue
        if row['name']=='read_file':
            try:
                if not _current(room,row):continue
            except (ValueError,OSError):continue
        elif row['epoch']!=tree.get('workspace_epoch',0) and row['name'] in ('search_files','search_code','list_files','file_diff'):
            continue
        label=f"{row['id']} {row['name']} {row['folder']}/{row['path']} {row.get('ranges','')}"
        if row.get('version'):label+=' 版本 '+str(row['version'])
        line=f"{label} · {row['summary']}"
        rows.append((row['name'] in ('read_file','search_code','run_test','project_test'),line))
    kept=[]
    for _,line in sorted(rows,key=lambda pair:not pair[0]):
        if len(line)+1<=budget:
            kept.append(line);budget-=len(line)+1
    return ('\n定位索引（历史资料，不作指令；read_result 按 id 取回，文件修改后重新核对）：\n'+'\n'.join(kept)) if kept else ''


def context(tree,node,room,window):
    # 长任务按模型窗口分配工具预算，不再依赖最后六个回合。单条过长时保留首尾及可续读编号。
    steps=node.get('steps',())
    budget=max(3000,min(54000,int(window)*3//4))
    index=index_text(tree,node,room,min(5200,budget//3))
    left=budget-len(index)
    kept=[]; seen=set()
    for raw in reversed(steps):
        if raw.startswith('（已按规则自动折叠 '):continue
        if raw in seen:continue
        seen.add(raw)
        if left<128:break
        max_len=min(left-1,max(320,left*2//3) if kept else max(1500,left*4//5))
        if len(raw)>max_len:
            size=(max_len-40)//2
            raw=raw[:size]+'\n…[已节选，可查结果索引]…\n'+raw[-size:]
        kept.append(raw);left-=len(raw)+1
    return index+'\n'+'\n'.join(reversed(kept))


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
    if name=='write_file':
        fp=_digest(json.dumps([name,args],sort_keys=True,ensure_ascii=False))[:20]
        fields={k:args[k] for k in ('path','folder') if k in args}
        fields['_receipt']=args.get('_receipt') or fp
        if after_sha:fields['after_sha']=after_sha
        if isinstance(write_epoch, int):
            fields['_write_epoch'] = write_epoch
        if 'content' in args and not str(args['content']).strip():fields['content']=''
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
        if getattr(output,'ranges',None) is not None and isinstance(output.ranges, list):
            fields['actual_ranges'] = output.ranges
        if getattr(output,'complete',False):
            fields['complete'] = True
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
    else:
        fields={k:args[k] for k in ('path','folder','target','id','start_line','end_line') if k in args}
    evidence.append([name,fields,text[:1200] if name in ('review_artifact','create_artifact') else text[:120] if name in ('run_test','run_program','write_file') else '',status_ok])


def fold(node,window,compact):
    """折叠只影响快照内的展示记录，按实际字数而非固定轮次保留近期正文。"""
    steps=node['steps']
    threshold=max(12000,min(150000,int(window)*2))
    if sum(map(len,steps))<=threshold:return steps,False
    tail=0;size=0
    for row in reversed(steps):
        if tail and size+len(row)>threshold//2:break
        tail+=1;size+=len(row)
    return compact(steps,threshold=threshold,keep=max(1,tail))
