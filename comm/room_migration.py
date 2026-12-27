"""房间存档 v2：在独立副本核对索引。预检和读档均不触发奖励。"""
import copy
import json
import os
from collections import defaultdict
from pathlib import Path
import uuid

SCHEMA = 2


def _keys(outfit):
    return {part: [x.get('id') if isinstance(x, dict) else x for x in entries]
            for part, entries in outfit.items() if entries}


def identity(data):
    """签名只比较稳定引用与顺序，不比较房间的装饰或显示名称。"""
    locations = {k: {f: v.get(f) for f in ('state', 'room_id', 'owner', 'position', 'furniture_id', 'slot_id')}
                 for k, v in data['clothing_locations'].items()}
    worn = {a: _keys(o) for a, o in data.get('outfits', {}).items()}
    presets, furniture = {}, set()
    for rid, room in data.get('rooms', {}).items():
        for actor, entries in (room.get('wardrobe') or {}).get('outfits', {}).items():
            for entry in entries:
                presets[rid, actor, entry.get('id')] = _keys(entry.get('outfit', {}))
        for row in (room.get('layout') or {}).get('items', []):
            if row.get('id'):
                furniture.add((rid, row['id']))
    return locations, worn, presets, furniture


def migrate(source):
    """返回升级候选及冲突清单；无唯一来源时绝不自动选择物品的去向。"""
    data = copy.deepcopy(source)
    rooms = data.get('rooms', {})
    locations = data.setdefault('clothing_locations', {})
    found, pairs = defaultdict(list), defaultdict(list)
    conflicts, furniture = {}, set()
    references = 0
    if int(data.get('schema_version', 1)) > SCHEMA:
        conflicts['schema_version'] = '存档来自更新版本'
    for actor, outfit in data.get('outfits', {}).items():
        for entries in outfit.values():
            for item in entries:
                if isinstance(item, dict) and item.get('id'):
                    found[item['id']].append(dict(state='worn', owner=actor, item=item))
    for rid, room in rooms.items():
        wardrobe = room.get('wardrobe') or {}
        for item in wardrobe.get('items', []):
            if isinstance(item, dict) and item.get('id'):
                found[item['id']].append(dict(state='wardrobe', room_id=rid, item=item))
        for presets in wardrobe.get('outfits', {}).values():
            for entry in presets:
                references += sum(map(len, _keys(entry.get('outfit', {})).values()))
        for row in (room.get('layout') or {}).get('items', []):
            if fid := row.get('id'):
                if (rid, fid) in furniture:
                    conflicts[f'{rid}/{fid}'] = '家具实例编号重复'
                furniture.add((rid, fid))
    if 'placed_items' not in data:
        data['placed_items'] = {}
        for rid, items in data.get('dropped_clothing', {}).items():
            for raw in items:
                item = dict(raw)
                position = item.pop('position', '') or '房间中央'
                data['placed_items'].setdefault(rid, []).append(dict(
                    item_type='clothing', item_id=item['id'], item=item, position=position))
    for rid, records in data['placed_items'].items():
        for row in records:
            if row.get('item_type', 'clothing') == 'clothing':
                item = row.get('item', row)
                found[item['id']].append(dict(state='dropped', room_id=rid,
                                              position=row.get('position') or '房间中央', item=item))
    for key in sorted(set(found) | set(locations)):
        entries = found[key]
        if key not in locations and len(entries) == 1:
            locations[key] = copy.deepcopy(entries[0])
        loc = locations.get(key) or {}
        state = loc.get('state')
        if len(entries) > 1:
            conflicts[key] = '存在多个位置索引'
        elif state in ('wardrobe', 'dropped') and loc.get('room_id') not in rooms:
            conflicts[key] = '房间不存在'
        elif state in ('worn', 'carried') and not loc.get('owner'):
            conflicts[key] = '缺少穿着者或携带者'
        elif state == 'hung':
            from .room_objects import operations
            fixtures = rooms.get(loc.get('room_id'), {}).get('layout', {}).get('items', [])
            if entries or not loc.get('owner') or not any(
                    it.get('id') == loc.get('furniture_id') and slot.get('type') == 'hang'
                    and slot.get('id') == loc.get('slot_id') for it in fixtures
                    for slot in operations(it).get('slots', [])):
                conflicts[key] = '挂钩不存在或挂放位置冲突'
        elif state not in ('worn', 'carried', 'wardrobe', 'dropped'):
            conflicts[key] = '位置类型无效'
        elif entries and any(loc.get(f) != v for f, v in entries[0].items() if f != 'item'):
            conflicts[key] = '位置与索引不一致'
        elif not entries and state != 'carried':
            conflicts[key] = '缺少位置索引'
        if entries and not loc.get('item'):
            loc['item'] = copy.deepcopy(entries[0]['item'])
        item = loc.get('item') or {}
        if item.get('id') != key:
            conflicts[key] = '实物编号与位置编号不符'
        if pair := item.get('pair'):
            pairs[pair].append(key)
    for keys in pairs.values():
        parts = {locations[k]['item'].get('part') for k in keys}
        places = {tuple(locations[k].get(f) for f in ('state', 'owner', 'room_id', 'position', 'furniture_id', 'slot_id')) for k in keys}
        if len(parts) != len(keys) or len(parts) < 2 or len(places) != 1 or any(k in conflicts for k in keys):
            for key in keys:
                conflicts.setdefault(key, '连体衣残缺或位置不一致')
    report = dict(instances=len(locations), pairs=len(pairs), positions=len(found),
                  references=references, furniture=len(furniture), conflicts=conflicts)
    if not conflicts:
        data['schema_version'] = SCHEMA
    return data, report


def _write_exclusive(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if path.read_bytes() != raw:
        raise OSError('存档副本校验失败')


FURNITURE_REQUEST = 'comm_rooms.furniture-v1.pending'


def apply_furniture_request(path):
    """仅在启动时处理明确登记的补点请求。以当时最新原档为基准，不回写预检副本。"""
    from .room_objects import upgrade_furniture
    path = Path(path)
    marker = path.with_name(FURNITURE_REQUEST)
    if not marker.is_file() or not path.is_file():
        return 0
    if marker.read_bytes() != b'add-missing-furniture-slots-v1\n':
        return 0
    raw = path.read_bytes()
    data = json.loads(raw)
    if data.get('schema_version') != SCHEMA or migrate(data)[1]['conflicts']:
        raise ValueError('原档须先解决迁移冲突')
    changed = upgrade_furniture(data)
    if not changed:
        marker.unlink(missing_ok=True)
        return 0
    data['action_revision'] = int(data.get('action_revision') or 0) + 1
    output = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    if json.loads(output) != data or migrate(data)[1]['conflicts']:
        raise ValueError('家具补点校验未通过')
    backup = path.with_name(path.name + '.before-furniture-v1.bak')
    if backup.exists() and backup.read_bytes() != raw:
        backup = path.with_name(path.name + '.' + uuid.uuid4().hex + '.before-furniture-v1.bak')
    if not backup.exists():
        _write_exclusive(backup, raw)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        _write_exclusive(tmp, output)
        if path.read_bytes() != raw or backup.read_bytes() != raw:
            raise OSError('小屋数据已变化，暂缓补点')
        os.replace(tmp, path)
        if path.read_bytes() != output:
            raise OSError('小屋更新后校验失败')
        marker.unlink(missing_ok=True)
        return len(changed)
    finally:
        tmp.unlink(missing_ok=True)


def backup_before_upgrade(path, original):
    path = Path(path)
    if path.read_bytes() != original:
        raise OSError('旧档已改变，须重新读取后再迁移')
    backup = path.with_name(path.name + '.pre-v2.bak')
    if backup.exists():
        if backup.read_bytes() == original:
            return backup
        backup = path.with_name(path.name + '.' + uuid.uuid4().hex + '.pre-v2.bak')
    _write_exclusive(backup, original)
    return backup


def restore_backup(path, backup):
    """仅供停机回退。原样导出当前档，再恢复旧版本；不合并恢复点之后的操作。"""
    path, backup = Path(path), Path(backup)
    raw = backup.read_bytes()
    old = json.loads(raw)
    if not old.get('rooms') or old.get('schema_version', 1) >= SCHEMA:
        raise ValueError('需要匹配的旧版小屋存档')
    export = path.with_name(path.name + '.' + uuid.uuid4().hex + '.export')
    current = path.read_bytes()
    _write_exclusive(export, current)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        _write_exclusive(tmp, raw)
        if path.read_bytes() != current:
            raise OSError('存档正被使用，已取消回退')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return export


def backup_before_motion(path):
    """首次写入精确位置前，留一份原样备份，不覆盖已有恢复点。"""
    path = Path(path)
    backup = path.with_name(path.name + '.pre-motion.bak')
    if not backup.exists():
        original = path.read_bytes()
        if not json.loads(original).get('actor_poses'):
            _write_exclusive(backup, original)
    return backup


def discard_motion(source):
    """回退到位置标签，保留迁移之后发生的物品和房间变更。"""
    data = copy.deepcopy(source)
    data.pop('actor_poses', None)
    return data
