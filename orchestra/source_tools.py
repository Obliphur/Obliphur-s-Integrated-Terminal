"""授权范围内的只读源码工具。搜索与节选都不刷新全文写入基线。"""
import codecs
from collections import deque
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time


_FILTERS = 'glob?,extensions?,exclude_dirs?,case_sensitive?,offset?,limit?'
SIGNATURES = {
    'search_files': 'folder?,path?,query?,' + _FILTERS,
    'search_code': 'folder?,path?,query,regex?,context?,encoding?,' + _FILTERS,
    'read_file': 'folder?,path,start_line?,end_line?,ranges?,head?,tail?,encoding?,fresh?',
}
DESCRIPTIONS = {
    'search_files': '递归查文件名，path 为目录，query 为片段或通配符，glob 如 *.py，extensions 如 py,js。默认忽略大小写，offset 从 0 开始',
    'search_code': '在目录或文件按行查 query，默认字面量、忽略大小写。regex=true 用正则，context 指前后行数（limit≤8 默认各 2，其余 0），offset 按命中行分页；glob 如 *.py，extensions 如 py,js',
    'read_file': '读取文本（默认 UTF-8），行号从 1 开始含两端。可选 start_line/end_line、ranges 如 [[1,3],[8,9]] 或 head/tail 行数。同版本只补读缺失行；嵌入的长编码默认折叠，强制复查或取未折叠原文用 fresh=true。大文件、折叠和节选不刷新全文写入版本',
}
PARAM_SPECS = {
    ('read_file', 'fresh'): dict(type='boolean', description='强制复查、不复用历史结果且不折叠长编码，仍受节选上限限制'),
    ('read_file', 'ranges'): dict(type='array', minItems=1, maxItems=16, items=dict(
        type='array', minItems=2, maxItems=2, items=dict(type='integer', minimum=1))),
    ('search_code', 'regex'): dict(type='boolean'),
    ('search_code', 'context'): dict(type='integer', minimum=0, maximum=10),
}
for _name in ('search_files', 'search_code'):
    PARAM_SPECS[_name, 'case_sensitive'] = dict(type='boolean')
    PARAM_SPECS[_name, 'offset'] = dict(type='integer', minimum=0, maximum=100000)
    PARAM_SPECS[_name, 'limit'] = dict(type='integer', minimum=1, maximum=200)
    PARAM_SPECS[_name, 'exclude_dirs'] = dict(type='string', description='额外跳过的目录名，逗号分隔')
for _key in ('head', 'tail'):
    PARAM_SPECS['read_file', _key] = dict(type='integer', minimum=1, maximum=10000)


_SMALL = 160000
_MAX_FILE = 32 << 20
_MAX_TEXT = 24000
_MAX_ENTRIES = 16000
_MAX_LINE = 65536
_IGNORE = frozenset('node_modules __pycache__ venv env site-packages dist build target out coverage vendor bower_components'.split())
_ENCODINGS = {'utf8': 'utf-8-sig', 'utf8sig': 'utf-8-sig', 'utf16': 'utf-16', 'utf16le': 'utf-16-le',
              'utf16be': 'utf-16-be', 'gbk': 'gbk', 'gb2312': 'gb2312', 'gb18030': 'gb18030',
              'big5': 'big5', 'ascii': 'ascii', 'latin1': 'latin-1', 'auto': 'auto'}


class ReadResult(str):
    """version 为同一字节流的 SHA-256；complete 专指可刷新全文基线的读取。"""

    def __new__(cls, text, version, ranges, total_lines, complete=False, truncated=False, *, framed=False, folded=False):
        value = super().__new__(cls, text)
        value.version, value.ranges, value.total_lines = version, ranges, total_lines
        value.complete, value.truncated, value.framed = complete, truncated, framed
        value.folded = folded
        return value


def _string(value, key, maximum=256):
    if not isinstance(value, str) or len(value) > maximum or '\0' in value:
        raise ValueError(f'{key} 必须是不超过 {maximum} 字的字符串')
    return value


def _number(value, key, low=1, high=1000000000):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{key} 须为 {low} 到 {high} 的整数')
    return value


def _encoding(args):
    name = _string(args.get('encoding', 'utf-8'), 'encoding', 24).lower().replace('_', '').replace('-', '')
    if name not in _ENCODINGS:
        raise ValueError('不支持的 encoding，请用 UTF-8、UTF-16、GBK、GB18030、Big5、ASCII、Latin-1 或 auto')
    return _ENCODINGS[name]


# 仅识别带标识的长编码或高混杂度的长串；普通标识符、连续占位字符和短常量保留。
_BLOB = re.compile(r'[A-Za-z0-9+/]{512,}={0,2}')
_BLOB_CONTINUATION = re.compile(r'[A-Za-z0-9+/]*={0,2}')
_FOLDED = '【长编码已折叠，原文用 fresh=true】'


def fold_resources(text):
    """只替换编码本身，保留 URI 类型、引号、同行后续代码、换行及原始行号。"""
    if len(text) < 512:
        return text

    def replace(match):
        blob = match[0]
        if (text[max(0, match.start() - 7):match.start()].lower() == 'base64,'
                or len(blob) >= 2048 and len(set(blob[:2048])) >= 48):
            return _FOLDED
        return blob

    return _BLOB.sub(replace, text)


def _lines(path, encoding, budget, digest=None, *, fold=False):
    """单次顺序读取；块间保留解码、换行和未结束行的状态，超长行只存前缀。"""
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError('仅允许读取普通、非硬链接文件')
    if before.st_size > _MAX_FILE:
        raise ValueError('文件超过 32 MiB 读取上限')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(before, opened) or opened.st_nlink != 1:
            raise ValueError('打开时文件发生变化，请重试')
        decoder, remaining, line, clipped = None, before.st_size, '', False
        folded = continuation = False
        while True:
            budget.check()
            size = min(65536, remaining)
            budget.consume(size)
            block = stream.read(size)
            if len(block) != size:
                raise ValueError('读取时文件发生变化，请重试')
            remaining -= size
            if digest is not None:
                digest.update(block)
            if decoder is None:
                if encoding == 'auto':
                    encoding = 'utf-16' if block.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else 'utf-8-sig'
                decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder(encoding)(), True)
            text = decoder.decode(block, final=not remaining)
            if '\0' in text:
                raise ValueError('文件含 NUL，请确认编码或改用文本文件')
            parts = text.split('\n')
            for i, part in enumerate(parts):
                if i:
                    yield line, clipped, folded
                    line, clipped, folded, continuation = '', False, False, False
                if fold and not clipped:
                    # 在截取长行之前流式消化跨块资源，避免精灵表吞掉同行接口和后续行。
                    if continuation:
                        part = part[_BLOB_CONTINUATION.match(part).end():]
                        if not part:
                            continue
                    combined = line + part
                    if len(combined) >= 512:
                        part = fold_resources(combined)
                        line = ''
                        continuation = len(part) < len(combined) and part.endswith(_FOLDED)
                        folded |= len(part) < len(combined)
                    else:
                        continuation = False
                space = _MAX_LINE - len(line)
                line += part[:space]
                clipped |= len(part) > space
            if not remaining:
                break
        after = os.fstat(stream.fileno())
        if after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns or after.st_nlink != 1:
            raise ValueError('读取时文件发生变化，请重试')
        if line:
            yield line, clipped, folded


class _StopScan(Exception):
    """搜索达到资源边界，仅返回已经完成的结果。"""


class _Budget:
    def __init__(self):
        self.deadline = time.monotonic() + 10
        self.bytes_left = 64 << 20
        self.entries_left = _MAX_ENTRIES
        self.skipped = self.clipped = 0

    def check(self):
        if time.monotonic() >= self.deadline:
            raise _StopScan('时间上限')

    def consume(self, size):
        self.bytes_left -= size
        if self.bytes_left < 0:
            raise _StopScan('搜索字节上限')


def _selection(args):
    legacy = 'start_line' in args or 'end_line' in args
    if legacy + ('ranges' in args) + ('head' in args or 'tail' in args) > 1:
        raise ValueError('start_line/end_line、ranges、head/tail 三种方式不可混用')
    if legacy:
        pairs = [[args.get('start_line', 1), args.get('end_line', 1000000000)]]
    elif 'ranges' in args:
        pairs = args['ranges']
        if not isinstance(pairs, list) or not 1 <= len(pairs) <= 16:
            raise ValueError('ranges 需要 1 至 16 个 [起始行,结束行]')
    else:
        pairs = [[1, _number(args['head'], 'head', high=10000)]] if 'head' in args else []
    ranges = []
    for pair in pairs:
        if isinstance(pair, dict):
            pair = [pair.get('start_line', pair.get('start')), pair.get('end_line', pair.get('end'))]
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError('区间应为 [起始行,结束行]')
        first = _number(pair[0], 'start_line')
        ranges.append((first, _number(pair[1], 'end_line', first)))
    tail = _number(args['tail'], 'tail', high=10000) if 'tail' in args else 0
    return legacy, sorted(ranges), tail


class _Excerpt:
    """仅保留预算内的连续行前缀或后缀，不让极长单行挤占无界内存。"""

    def __init__(self, limit, tail=0):
        self.rows = deque()
        self.limit, self.tail, self.used = limit, tail, 0
        self.truncated = False

    def add(self, number, line, clipped, folded):
        if self.tail:
            if len(self.rows) == self.tail:
                self.used -= len(self.rows.popleft()[1]) + 1
            while self.rows and self.used + len(line) + 1 > self.limit:
                self.used -= len(self.rows.popleft()[1]) + 1
        space = self.limit - self.used - 1
        if space < 0 or (not self.tail and self.truncated):
            self.truncated = True
            return
        if clipped or len(line) > space:
            line = line[:space] + '…'
            clipped = self.truncated = True
        self.rows.append((number, line, clipped, folded))
        self.used += len(line) + 1


def _read(path, args, file_versions):
    legacy, ranges, tail = _selection(args)
    encoding = _encoding(args)
    digest, budget = hashlib.sha256(), _Budget()
    small = path.is_file() and path.stat().st_size <= _SMALL
    # 唯一兼容分支：保留旧接口的换行、末尾空行和无标题的原文返回。
    fold = not args.get('fresh')
    if small and (legacy or not (ranges or tail)):
        return _small_read(path, encoding, ranges, file_versions, fold=fold)
    if not ranges and not tail:
        ranges = [(1, 1000000000)]
    limit = _MAX_TEXT // 2 if ranges and tail else _MAX_TEXT
    front, back = _Excerpt(limit), _Excerpt(limit, tail)
    total = index = 0
    for total, (line, clipped, folded) in enumerate(_lines(path, encoding, budget, digest, fold=fold), 1):
        while index < len(ranges) and total > ranges[index][1]:
            index += 1
        if index < len(ranges) and total >= ranges[index][0]:
            front.add(total, line, clipped, folded)
        if tail:
            back.add(total, line, clipped, folded)
    if ranges and ranges[-1][0] > total and (total or ranges[-1][0] != 1):
        raise ValueError(f'起始行超出文件范围，文件共 {total} 行')
    rows = {i: (line, clipped, folded) for i, line, clipped, folded in front.rows}
    rows.update((i, (line, clipped, folded)) for i, line, clipped, folded in back.rows)
    actual, chunks, covered = [], [], []
    has_fold = False
    for number, (line, clipped, folded) in sorted(rows.items()):
        has_fold |= folded
        if not (clipped or folded):
            _cover(covered, number)
        if not actual or number != actual[-1][1] + 1:
            actual.append([number, number])
            chunks.append([])
        actual[-1][1] = number
        chunks[-1].append(line)
    truncated = front.truncated or back.truncated or len(back.rows) < min(total, tail)
    spans = ', '.join(f'{first}-{last}' for first, last in actual) or '无'
    status = '截断，请缩小范围分段补读' if truncated else '节选'
    if has_fold:
        status += '，长编码已折叠（fresh=true 可取未折叠节选）'
    version = digest.hexdigest()
    output = [f'【{status}；实际行 {spans}，共 {total} 行；version={version}】']
    for (first, last), lines in zip(actual, chunks):
        if len(actual) > 1:
            output.append(f'【第 {first}-{last} 行】')
        output.append('\n'.join(lines))
    return ReadResult('\n'.join(output), version, covered, total, truncated=truncated or has_fold,
                      framed=True, folded=has_fold)


def _cover(spans, number):
    if spans and spans[-1][1] + 1 == number:
        spans[-1][1] = number
    else:
        spans.append([number, number])


def _small_read(path, encoding, ranges, file_versions, *, fold=True):
    from . import workspace
    with path.open('rb') as stream:
        data = stream.read(_SMALL + 1)
    if len(data) > _SMALL:
        raise ValueError('文件大小发生变化，请重读')
    if encoding == 'auto':
        encoding = 'utf-16' if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else 'utf-8-sig'
    text = data.decode(encoding).replace('\r\n', '\n').replace('\r', '\n')
    if '\0' in text:
        raise ValueError('文件含 NUL，请确认编码或改用文本文件')
    version = hashlib.sha256(data).hexdigest()
    total = text.count('\n') + int(bool(text) and not text.endswith('\n'))
    result = _slice_text(text, version, total, *ranges[0]) if ranges else text
    if fold and len(result) >= 512:
        shown = fold_resources(result)
        if shown != result:
            covered = []
            start = ranges[0][0] if ranges else 1
            for i, (a, b) in enumerate(zip(result.split('\n'), shown.split('\n')), start):
                if i <= total and a == b:
                    _cover(covered, i)
            return ReadResult(shown, version, covered, total, truncated=True, folded=True)
    if ranges:
        return result
    if file_versions is not None:
        key = workspace.version_key(path)
        file_versions[key] = version
        file_versions.pop('reread:' + key, None)
    return ReadResult(text, version, [[1, total]] if total else [], total, complete=True)


def _slice_text(text, version, total, first, last):
    """小文件原文与经核验的全文缓存使用同一行号和末尾空行约定。"""
    lines = text.split('\n')
    if first > len(lines):
        raise ValueError(f'起始行超出文件范围，文件共 {total} 行')
    actual = [[first, min(total, last)]] if first <= total else []
    return ReadResult('\n'.join(lines[first - 1:last]), version, actual, total)


def _names(args, key):
    value = args.get(key, [])
    if isinstance(value, str):
        value = _string(value, key, 512).split(',')
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError(f'{key} 请用逗号分隔，最多 32 项')
    return {_string(item, key, 100).strip().casefold() for item in value}


def _files(room, base, args, query, budget):
    """排序后逐层检查；不递归进入链接或重解析点，包括有跨区权限的 L5。"""
    from . import workspace
    folder = args.get('folder', '')
    start = Path(args.get('path') or '.')
    ignore = _IGNORE | _names(args, 'exclude_dirs')
    extensions = {item.lstrip('*.') for item in _names(args, 'extensions') if item}
    normalize = str if args.get('case_sensitive') else str.casefold
    glob = normalize(_string(args.get('glob', '*'), 'glob')).replace('\\', '/')
    query = normalize(query)
    wildcard = any(c in query for c in '*?[')

    def matches(ref):
        name = normalize(ref.name)
        if extensions and ref.suffix[1:].casefold() not in extensions:
            return False
        if wildcard and not fnmatch.fnmatchcase(name, query) or not wildcard and query not in name:
            return False
        if '/' not in glob:
            return fnmatch.fnmatchcase(name, glob)
        rel = normalize(ref.relative_to(start).as_posix())
        return fnmatch.fnmatchcase(rel, glob) or (glob.startswith('**/') and fnmatch.fnmatchcase(rel, glob[3:]))

    if base.is_file():
        if matches(start):
            yield start.as_posix(), base
        return
    if not base.is_dir():
        raise ValueError('搜索目录或文件不存在')
    stack, visited = [(start, base, 0)], set()
    while stack:
        ref, directory, depth = stack.pop()
        budget.check()
        try:
            if workspace.resolve(room, str(ref), folder) != directory or directory in visited:
                continue
            visited.add(directory)
            names = []
            with os.scandir(directory) as entries:
                for entry in entries:
                    budget.entries_left -= 1
                    if budget.entries_left < 0:
                        raise _StopScan('目录条目上限')
                    if not entry.name.startswith('.'):
                        names.append(entry.name)
        except (OSError, ValueError, RuntimeError):
            budget.skipped += 1
            continue
        subdirs = []
        for name in sorted(names, key=lambda item: (item.casefold(), item)):
            budget.check()
            child = ref / name
            try:
                path = workspace.resolve(room, str(child), folder)
                if path != directory / name:
                    continue
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & (
                        stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_HIDDEN):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if name.casefold() not in ignore:
                        if depth < 32:
                            subdirs.append((child, path, depth + 1))
                        else:
                            budget.skipped += 1
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and matches(child):
                    yield child.as_posix(), path
            except (ValueError, OSError, RuntimeError):
                budget.skipped += 1
        stack.extend(reversed(subdirs))


# re 没有超时接口，不能在服务线程里执行不受信任的正则。隔离解释器仅接收文本数据。
_REGEX = '''import json, re, sys
query, sensitive, lines = json.load(sys.stdin.buffer)
pattern = re.compile(query, 0 if sensitive else re.I)
print(json.dumps([m.start() if (m := pattern.search(line)) else -1 for line in lines]))'''


def _positions(query, sensitive, lines, budget):
    budget.check()
    try:
        result = subprocess.run([sys.executable, '-I', '-S', '-c', _REGEX],
                                input=json.dumps([query, sensitive, lines], ensure_ascii=False).encode(),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                                timeout=min(1.5, max(.01, budget.deadline - time.monotonic())))
    except subprocess.TimeoutExpired:
        raise _StopScan('正则匹配超时') from None
    if result.returncode:
        raise _StopScan('正则匹配失败，请简化表达式')
    return json.loads(result.stdout)


def _code_rows(files, args, query, budget):
    encoding = _encoding(args)
    regex, sensitive = args.get('regex', False), args.get('case_sensitive', False)
    if regex:
        try:
            re.compile(query, 0 if sensitive else re.I)
        except (re.error, OverflowError, RecursionError) as exc:
            raise ValueError(f'正则表达式无效：{exc}') from None
    elif not sensitive:
        query = query.casefold()
    batch, size = [], 0
    for ref, path in files:
        try:
            for number, (line, clipped, _) in enumerate(_lines(path, encoding, budget), 1):
                budget.clipped += int(clipped)
                if not regex:
                    yield ref, number, line, (line if sensitive else line.casefold()).find(query)
                    continue
                batch.append((ref, number, line))
                size += len(line)
                if size >= 512000 or len(batch) >= 20000:
                    positions = _positions(query, sensitive, [row[2] for row in batch], budget)
                    for row, pos in zip(batch, positions):
                        yield (*row, pos)
                    batch, size = [], 0
        except (ValueError, OSError, UnicodeError):
            budget.skipped += 1
    if batch:
        positions = _positions(query, sensitive, [row[2] for row in batch], budget)
        for row, pos in zip(batch, positions):
            yield (*row, pos)


def _hits(files, args, query, budget):
    # 小批定位顺带返回定义附近的行，避免专为判断命中是否相关再读一次。批量搜索仍保持紧凑。
    nearby_default = 2 if args.get('limit', 50) <= 8 else 0
    context = _number(args.get('context', nearby_default), 'context', 0, 10)
    previous, pending, current = deque(maxlen=context), deque(), None
    for ref, number, line, pos in _code_rows(files, args, query, budget):
        if current != ref:
            while pending:
                yield '\n'.join(pending.popleft()[1])
            previous.clear()
            current = ref
        start = max(0, pos - 120)
        excerpt = ('…' if start else '') + line[start:start + 400] + ('…' if len(line) > start + 400 else '')
        if len(line) > 400:
            budget.clipped += 1
        nearby = f'  {number}- {excerpt}'
        for _, output in pending:
            output.append(nearby)
        if pos >= 0:
            pending.append((number + context, [*previous, f'{ref}:{number}: {excerpt}']))
        previous.append(nearby)
        if pending and number == pending[0][0]:
            yield '\n'.join(pending.popleft()[1])
    while pending:
        yield '\n'.join(pending.popleft()[1])


def _search(room, name, args, base):
    budget = _Budget()
    offset = _number(args.get('offset', 0), 'offset', 0, 100000)
    limit = _number(args.get('limit', 50), 'limit', 1, 200)
    query = _string(args.get('query', ''), 'query')
    code = name == 'search_code'
    if code and not query:
        raise ValueError('search_code 需要非空 query')
    files = _files(room, base, args, '' if code else query, budget)
    matches = _hits(files, args, query, budget) if code else (ref for ref, path in files)
    output, size, notes = [], 0, []
    try:
        for i, row in enumerate(matches):
            if i < offset:
                continue
            if len(output) >= limit or size + len(row) > _MAX_TEXT:
                notes.append(f'已截断，下页 offset={offset + len(output)}')
                break
            output.append(row)
            size += len(row) + 1
    except _StopScan as exc:
        notes.append(f'已截断：{exc}，请缩小范围')
    if budget.skipped:
        notes.append(f'跳过 {budget.skipped} 项（权限、编码、大小或深度限制）')
    if budget.clipped:
        notes.append('长行已截断')
    info = [f'本页 {len(output)} 个命中，offset={offset}', *notes]
    return '\n'.join(['【' + '；'.join(info) + '】', *output])


def execute(room, name, args, file_versions=None) -> str:
    from . import workspace
    if not isinstance(name, str) or name not in SIGNATURES or 'read_file' not in workspace.tools(room, False):
        raise ValueError('该员工未获此操作权限')
    allowed = {key.rstrip('?') for key in SIGNATURES[name].split(',')}
    if not isinstance(args, dict) or not args.keys() <= allowed:
        raise ValueError('无效参数，请按以下格式传入：' + SIGNATURES[name])
    for key in ('case_sensitive', 'regex', 'fresh'):
        if key in args and type(args[key]) is not bool:
            raise ValueError(f'{key} 须为布尔值')
    folder = _string(args.get('folder', ''), 'folder', 16)
    ref = _string(args.get('path', ''), 'path', 2048)
    if len(Path(ref).parts) > 64 or ref.startswith(('\\', '//')):
        raise ValueError('路径过深或不是本机路径')
    try:
        path = workspace.resolve(room, ref, folder)
        if name == 'read_file':
            if not ref or not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError('文件不存在或非普通文件')
            return _read(path, args, file_versions)
        return _search(room, name, args, path)
    except UnicodeError:
        raise ValueError('文本解码失败，请指定正确的 encoding') from None
    except _StopScan as exc:
        raise ValueError(f'读取已截断：{exc}') from None
    except (RuntimeError, OSError):
        raise ValueError('路径不可访问或文件读取失败') from None
