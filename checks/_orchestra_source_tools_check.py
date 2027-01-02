"""P37：真实临时目录检查搜索、编码、节选、大文件与全文基线隔离。"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import source_tools as source, tasks, tool_registry, work_state, workspace


def denied(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError((args, kwargs))


def check_cache(root):
    folder = root / 'cache-case'
    folder.mkdir()
    room = dict(id='one', mounts=[str(folder)], level=2)
    tools = workspace.tools(room, False)
    store = tasks.Store(root)
    node = dict(id='one', file_versions={}, steps=[], tool_names=list(tools))
    tree = dict(id='cache', nodes=[node])

    def index():
        return work_state.index_text(tree, node, room, 2400)

    item = folder / 'old.txt'
    item.write_text('old', 'utf8')
    listing = workspace.execute(room, 'list_files', {}, None)
    old_id = work_state.remember(store, tree, node, room, 'list_files', {}, listing)
    assert old_id and '目录已列' in index() and '不必重复列目录' not in index()
    tree['workspace_epoch'] = 1
    assert old_id not in index()
    tree['workspace_epoch'] = 0
    item.unlink()
    assert old_id not in index()
    empty = workspace.execute(room, 'list_files', {}, None)
    assert '可见 0 项' in empty and not work_state.remember(store, tree, node, room, 'list_files', {}, empty)
    assert not node.get('work_index')
    denied(work_state.open_result, store, tree, node, room, dict(id=old_id))
    spec = next(t for t in tool_registry.schemas(tools) if t['name'] == 'read_file')
    assert spec['inputSchema']['properties']['fresh']['type'] == 'boolean'
    path = folder / 'file.txt'
    path.write_bytes(b'first\nsecond\nthird\n')
    args = dict(path=path.name)
    key = workspace.version_key(path.resolve())

    def read(**kwargs):
        call = dict(args, **kwargs)
        out = workspace.execute(room, 'read_file', call, None, file_versions=node['file_versions'])
        ident = work_state.remember(store, tree, node, room, 'read_file', call, out)
        return out, ident

    def hit(**kwargs):
        return work_state.reuse(store, tree, node, room, dict(args, **kwargs))

    part, _ = read(start_line=2, end_line=2)
    assert '全文已读' not in index()
    assert hit() is None and key not in node['file_versions']
    whole, ident = read()
    assert '全文已读，当前版本已核验' in index() and 'fresh=true' not in index()
    node['parent'] = 'boss'
    assert '当前版本已核验' not in index()
    node.pop('parent')
    assert hit() == whole and hit(fresh=True) is None and hit(encoding='gbk') is None
    assert hit(folder='D1', encoding='UTF8').ref == ident and hit(folder='D2') is None
    assert hit(folder='D1', encoding='utf_8_sig', start_line=2, end_line=2) == 'second'
    assert hit(folder='D1', encoding='auto') is None and hit(start_line=1.0) is None
    sub = hit(start_line=2, end_line=3)
    assert sub == 'second\nthird' and sub.ranges == [[2, 3]] and not sub.complete
    assert sub.ref == ident and sub.version == part.version and hit(start_line=True) is None
    assert hit(start_line=2) == 'second\nthird\n'
    assert not work_state.open_result(store, tree, node, room, dict(id=ident, limit=1)).complete
    assert work_state.open_result(store, tree, node, room, dict(id=ident)).complete
    node['file_versions']['reread:' + key] = True
    assert '当前版本已核验' not in index()
    assert hit() is None and hit(start_line=3) is None
    read(fresh=True)
    assert 'reread:' + key not in node['file_versions']
    with patch.object(work_state, '_current', wraps=work_state._current) as current:
        assert not work_state.index_text(tree, node, room, 10)
        assert not any(c.kwargs.get('verify') for c in current.call_args_list)
        assert index().count('当前版本已核验') == 2
        assert sum(bool(c.kwargs.get('verify')) for c in current.call_args_list) == 1
    node['tool_names'].remove('read_file')
    assert hit() is None and '当前版本已核验' not in index()
    node['tool_names'].append('read_file')
    path.write_bytes(b'other\nsecond\nthird\n')
    for row in node['work_index']:
        row['stamp'] = work_state._stamp(path)
    assert '当前版本已核验' not in index() and ident not in index()
    assert hit() is None and hit(start_line=2, end_line=2) is None
    denied(work_state.open_result, store, tree, node, room, dict(id=ident))
    denied(read, fresh='yes')
    print('P37.4 空目录无虚假分页、区间复用、强制复查、基线隔离与同时间戳外改失效 OK')


def check_resources(root):
    folder = root / 'assets'
    folder.mkdir()
    room = dict(id='one', mounts=[str(folder)], level=2)
    node = dict(id='assets', steps=[], file_versions={}, tool_names=list(workspace.tools(room, False)))
    tree = dict(id='assets', nodes=[node])
    store = tasks.Store(root)
    path = folder / 'sprites.js'
    key = workspace.version_key(path.resolve())
    args = dict(path=path.name)
    blob = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/' * 70
    src = 'init();\nconst a="data:image/png;base64,' + blob + '";load(a);\ndraw();\n'
    path.write_bytes(src.encode())

    def read(**kwargs):
        call = dict(args, **kwargs)
        out = workspace.execute(room, 'read_file', call, None, file_versions=node['file_versions'])
        work_state.remember(store, tree, node, room, 'read_file', call, out)
        work_state.receipt(node, dict(tool='read_file', args=call), out)
        node['steps'].append(json.dumps(['read_file', call, out], ensure_ascii=False))
        return out

    shown = read()
    assert shown.folded and shown.truncated and not shown.complete and key not in node['file_versions']
    assert 'fresh=true' in shown and 'load(a);\ndraw();' in shown and blob not in shown
    assert shown.ranges == [[1, 1], [3, 3]] and shown.total_lines == 3
    assert node['evidence'][-1][1]['actual_ranges'] == shown.ranges
    assert read(start_line=2, end_line=2).ranges == []
    assert read(start_line=3, end_line=3) == 'draw();'
    cached = work_state.reuse(store, tree, node, room, args)
    assert cached == shown and cached.folded and cached.truncated and not cached.complete
    assert work_state.reuse(store, tree, node, room, dict(args, fresh=True)) is None
    raw = read(fresh=True)
    assert raw == src and raw.complete and node['file_versions'][key] == shown.version
    assert work_state.reuse(store, tree, node, room, args) is None  # 不能复用未折叠正文
    assert source.fold_resources('x' * 10000) == 'x' * 10000
    assert source.fold_resources(blob) != blob
    # 旧任务内的截断正文只在上下文折叠，重复计数仍保留，fresh 复查不能被其他回执覆盖。
    old = json.dumps(['read_file', args, src[:3000]])
    node['steps'] = [old, old]
    text, stats = work_state.context_with_stats(tree, node, room, 1000000)
    assert '长编码已折叠' in text and blob[:600] not in text and stats['repeated_ops'] == 1
    assert node['steps'] == [old, old] and stats['trimmed_chars'] > 2000
    node['steps'].append(json.dumps(['read_file', dict(args, fresh=True), src]))
    assert blob in work_state.context_with_stats(tree, node, room, 1000000)[0]
    batch = [dict(tool='read_file', output=src), dict(tool='read_file', error='不可读')]
    node['steps'] = [json.dumps(['batch_readonly', {}, json.dumps(batch)])]
    text = work_state.context_with_stats(tree, node, room, 1000000)[0]
    assert '不可读' in text and blob not in text and 'load(a);' in text
    # 与实跑相同的单行精灵表，跨多个解码块；保留末尾接口，不能声明完整读过资源行。
    data = ('init();\r\nconst sprites=[' + ','.join('"data:image/png;base64,' + blob * 9 + '"' for _ in range(17))
            + '].map(load);\r\nfunction drawSprite(){}').encode()
    path.write_bytes(data)
    assert work_state.reuse(store, tree, node, room, args) is None
    with patch.object(Path, 'read_bytes', side_effect=AssertionError('大文件不得整读')):
        result = read(head=65)
        assert len(result) < 2000 and result.count('data:image/png;base64,') == 17 and blob[:100] not in result
        assert '].map(load);\nfunction drawSprite(){}' in result
        assert result.version == hashlib.sha256(data).hexdigest() and result.ranges == [[1, 1], [3, 3]]
        assert result.folded and result.truncated and not result.complete and result.total_lines == 3
        assert '长编码' not in read(tail=1)
        unfiltered = read(head=65, fresh=True)
        assert blob in unfiltered and unfiltered.truncated and not unfiltered.folded and unfiltered.ranges == [[1, 1]]
    print('P37.5 跨块资源折叠、同行代码、覆盖区间、缓存、旧历史和强制读取 OK')


def check_context_reuse(root):
    folder = root / 'context'
    folder.mkdir()
    room = dict(id='one', mounts=[str(folder)], level=2)
    node = tasks.node('main', 'one', '请读取 D1/index.html')
    node.update(tool_names=['read_file', 'read_result'], file_versions={})
    tree = dict(id='context', nodes=[node])
    store = tasks.Store(root)
    path = folder / 'index.html'
    lines = [f'<div>ROW_{i:03d}__' + 'x' * 90 + '</div>' for i in range(1, 91)]
    path.write_bytes(('\r\n'.join(lines) + '\r\n').encode())

    def record(name='read_file', **args):
        if name == 'read_file':
            args.update(path=path.name)
            out = workspace.execute(room, name, args, None, file_versions=node['file_versions'])
        else:
            out = work_state.open_result(store, tree, node, room, args)
        ident = work_state.remember(store, tree, node, room, name, args, out)
        work_state.receipt(node, dict(tool=name, args=args), out, ok=True)
        node['steps'].append(json.dumps([name, args, out], ensure_ascii=False))
        return ident

    def build():
        saved = json.dumps(node)
        text, stats = work_state.context_with_stats(tree, node, room, 200000, store=store)
        assert saved == json.dumps(node)
        # 这里只计步骤正文，定位索引另含历史首行摘要。
        return text[:len(text) - stats['index_chars']], stats

    record()
    ident = record(folder='D1')
    record(encoding='UTF8', head=60)
    record('read_result', id=ident, limit=24000)
    full, section, recall = node['steps'][-3:]
    raw_size = len('\n'.join(node['steps']))
    text, stats = build()
    assert all(text.count(line) == 1 for line in lines) and recall in text
    assert stats['restored_reads'] == 0 and stats['dedup_chars'] > 24000
    print(f'P37.6 同版全文、别名、节选与完整回查：原步骤 {raw_size}，含定位索引 {stats["chars"]} 字符 OK')
    # 旧步骤淘汰，优先保留最新请求原文；缓存回填只能补足缺失行，不能重复或修改原证据。
    node['steps'] = [section, recall]
    text, stats = build()
    assert all(text.count(line) == 1 for line in lines) and not stats['restored_reads'] and recall in text
    node['steps'] = [section]
    text, stats = build()
    assert all(text.count(line) == 1 for line in lines) and stats['restored_reads'] == 1
    assert section in text and '第 61-90 行' in text
    node['steps'] = [recall]
    record(start_line=22, end_line=59, fresh=True)
    text, stats = build()
    assert all(text.count(line) == 1 for line in lines) and node['steps'][-1] in text
    assert '第 1-21 行' in text and '第 60-90 行' in text and f'历史资料 {ident}' in text
    # 分页、历史内容不符及旧索引无正文摘要均不能据此收起原文件。
    node['steps'] = [full]
    record('read_result', id=ident, limit=750)
    assert full in build()[0] and node['steps'][-1] in build()[0]
    node['steps'] = [full, recall.replace('ROW_030', 'ALT_030')]
    assert full in build()[0]
    node['steps'] = [full, recall]
    row = next(r for r in node['work_index'] if r['id'] == ident)
    digest = row.pop('body_digest')
    assert full in build()[0]
    row['body_digest'] = digest
    node['steps'] = [section]
    node['tool_names'].remove('read_result')
    assert lines[-1] not in build()[0]
    node['tool_names'].append('read_result')
    path.write_bytes(path.read_bytes().replace(b'ROW_089', b'NEW_089'))
    assert lines[-1] not in build()[0] and not build()[1]['restored_reads']
    print('P37.6 回填仅补缺行、保留强制复查、分页与旧快照隔离、撤权外改失效 OK')


def check(root):
    folder = root / 'work'
    folder.mkdir()
    room = dict(mounts=[str(folder)], level=2)
    versions = {}

    def run(tool='read_file', **args):
        return source.execute(room, tool, args, versions)

    (root / 'outside.txt').write_bytes(b'PRIVATE')
    for path in ('.env', 'config_local.py', 'credentials.json', 'private.key'):
        (folder / path).write_bytes(b'PRIVATE')
        denied(run, path=path)
    for sub in ['node_modules', '.git', '__pycache__', 'build', 'src', 'cache']:
        (folder / sub).mkdir()
        if sub != 'src':
            (folder / sub / 'skip.py').write_bytes(b'PRIVATE')
    try:
        os.link(root / 'outside.txt', folder / 'hard.txt')
        denied(run, path='hard.txt')
    except OSError:
        pass
    try:
        (folder / 'src' / 'loop').symlink_to(folder, target_is_directory=True)
        (folder / 'linked.txt').symlink_to(root / 'outside.txt')
        denied(run, path='linked.txt')
    except OSError:
        pass
    for name in source.SIGNATURES:
        denied(run, name, path='../outside.txt')
        denied(run, name, path=str(root / 'outside.txt'))
        denied(source.execute, dict(room, level=0), name, dict(path='src'))
    assert 'PRIVATE' not in run('search_code', query='PRIVATE', exclude_dirs='cache')
    assert 'skip.py' not in run('search_files', exclude_dirs=['cache'])

    first = folder / 'src' / 'first.py'
    raw = 'before\r\nfind(12)\rAFTER\nFind(34)\n'.encode('utf-8-sig')
    first.write_bytes(raw)
    (folder / 'src' / 'second.py').write_bytes(b'find(56)\n')
    (folder / 'src' / 'other.js').write_bytes(b'find(78)\n')
    page = run('search_files', path='src', query='*.PY', limit=1)
    assert 'src/first.py' in page and 'offset=1' in page and 'second.py' not in page
    assert 'src/second.py' in run('search_files', path='src', extensions=['.py'], offset=1)
    assert 'other.js' in run('search_files', query='OTH', glob='**/*.js')
    assert 'other.js' not in run('search_files', query='OTH', case_sensitive=True)
    assert 'src/first.py:2:' in run('search_code', query='find(12)', glob='*.py')
    snippet = run('search_code', path='src', query=r'find\(\d+\)', regex=True, context=1,
                  extensions='py', limit=1)
    assert 'src/first.py:2:' in snippet and 'before' in snippet and 'AFTER' in snippet, snippet
    assert 'offset=1' in snippet and 'Find(34)' not in snippet
    assert 'src/first.py:4:' in run('search_code', path='src', query='find', offset=1, limit=1)
    assert 'before' in run('search_code', path='src/first.py', query='find(12)', limit=1)
    assert 'before' not in run('search_code', path='src/first.py', query='find(12)', limit=1, context=0)
    assert not versions
    denied(run, 'search_code', query='[', regex=True)
    denied(run, 'search_code', query='x', regex='true')
    denied(run, 'search_files', limit=True)
    denied(run, 'search_files', offset=-1)
    denied(run, 'search_files', extensions=[42])
    print('P37.1-2 路径验证、目录跳过、文件名/通配符、分页、代码查询与上下文 OK')

    key = workspace.version_key(first.resolve())
    versions.update({key: 'old', 'reread:' + key: True})
    partial = run(path='src/first.py', start_line=2, end_line=3)
    assert partial == 'find(12)\nAFTER' and not partial.complete and partial.ranges == [[2, 3]]
    assert partial.version == hashlib.sha256(raw).hexdigest() and partial.total_lines == 4
    selected = run(path='src/first.py', ranges=[[1, 1], [3, 3]])
    assert selected.ranges == [[1, 1], [3, 3]] and 'find(12)' not in selected and '共 4 行' in selected
    assert run(path='src/first.py', tail=1).endswith('Find(34)')
    assert versions[key] == 'old' and versions['reread:' + key]
    full = run(path='src/first.py')
    assert full == 'before\nfind(12)\nAFTER\nFind(34)\n' and full.complete
    assert versions[key] == full.version and 'reread:' + key not in versions
    for bad in [dict(tail=-1), dict(head=True), dict(start_line=0), dict(start_line=9),
                dict(ranges=[]), dict(ranges=[[3, 1]]), dict(head=1, start_line=1), dict(encoding='base64')]:
        denied(run, path='src/first.py', **bad)
    (folder / 'other.txt').write_bytes('自测\r\n中文'.encode('gbk'))
    assert run(path='other.txt', encoding='GBK') == '自测\n中文'
    assert 'other.txt:2:' in run('search_code', path='other.txt', query='中文', encoding='gbk')
    (folder / 'binary.dat').write_bytes(b'x\x00y')
    denied(run, path='binary.dat')

    big = folder / 'big.txt'
    with big.open('wb') as f:
        for i in range(1, 60001):
            f.write(f'行号 {i:05d} 大文件测试\r\n'.encode())
    assert big.stat().st_size > 1024 * 1024
    big_key = workspace.version_key(big.resolve())
    sha = hashlib.sha256(big.read_bytes()).hexdigest()
    with patch.object(Path, 'read_bytes', side_effect=AssertionError('大文件不得整读')):
        result = run(path='big.txt', head=2, tail=2)
        assert result.ranges == [[1, 2], [59999, 60000]] and result.version == sha
        assert '行号 60000' in result and '共 60000 行' in result and not result.complete
        result = run(path='big.txt', ranges=[[2, 2], [56789, 56790]])
        assert '行号 56789' in result and '行号 00003' not in result
        result = run(path='big.txt')
        assert result.truncated and '截断' in result and len(result) < 25000
        assert 'big.txt:59999:' in run('search_code', path='big.txt', query='行号 59999')
    assert big_key not in versions
    big.write_bytes(b'a' * 1100000 + b'!\r\nend')
    assert run(path='big.txt', tail=1).endswith('end')
    assert run(path='big.txt', head=1).truncated
    big.write_bytes(b'a' * 100 + b'!')
    assert '超时' in run('search_code', path='big.txt', query='(a+)+$', regex=True)
    print('P37.3 原文、版本隔离、编码、>1 MiB 流式读取、超长行和正则超时 OK')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=tempstore.path('misc'), prefix='p37-source-') as temp:
        check(Path(temp))
        check_cache(Path(temp))
        check_resources(Path(temp))
        check_context_reuse(Path(temp))
