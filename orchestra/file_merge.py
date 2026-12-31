"""只在历史连续、行位置唯一且两侧都是原位替换时合并。"""


def _lines(data):
    # read_file 会去 BOM、统一换行；不可把归一化误判为一侧的修改。
    if not data or len(data) > 160000 or data.startswith(b'\xef\xbb\xbf'):
        return None
    try:
        text = data.decode('utf8')
    except UnicodeError:
        return None
    if any(c not in '\n\t' and not c.isprintable() for c in text):
        return None
    rows = text.removesuffix('\n').split('\n')
    return rows if len(set(rows)) == len(rows) else None


def combine(base, current, proposed):
    old, live, new = map(_lines, (base, current, proposed))
    if not old or not live or not new or len(old) != len(live) or len(old) != len(new):
        return None
    if len({data.endswith(b'\n') for data in (base, current, proposed)}) != 1:
        return None
    # 不靠模糊对齐：原文中出现过的行只能出现在原位。两边都改同一行也拒绝。
    original = set(old)
    result = []
    for a, b, c in zip(old, live, new):
        if (b != a and b in original) or (c != a and c in original) or (b != a and c != a):
            return None
        result.append(c if c != a else b)
    if new == old or len(set(result)) != len(result):
        return None
    merged = '\n'.join(result) + ('\n' if base.endswith(b'\n') else '')
    data = merged.encode()
    return data if len(merged) <= 60000 and len(data) <= 160000 else None


def from_history(store, folder, rel, expected, current, proposed):
    """只取同一工作流库、同一目录和路径的连续历史，不从模型参数接收基线。"""
    from .files_flow import version
    if not expected or expected == 'MISSING' or current is None:
        return None
    head = current
    for row in store.file_lineage(str(folder or ''), rel):
        if row['after_sha'] != version(head) or row['before_sha'] == 'MISSING':
            return None
        if not all(isinstance(row[k], str) for k in ('before_content', 'after_content')):
            return None
        if row['after_content'].encode() != head:
            return None
        head = row['before_content'].encode()
        if version(head) != row['before_sha']:
            return None
        if row['before_sha'] == expected:
            return combine(head, current, proposed)
    return None
