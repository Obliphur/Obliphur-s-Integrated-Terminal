"""办公室只读取小屋的配装与像素素材；不实例化会修复并回写存档的 RoomStore。"""
import base64
import json
from pathlib import Path

from comm.comm_room import ROOM_FILE
from comm.comm_wardrobe import default_items, default_outfit, preset_outfits
from comm.room_appearance import appearance
from pages import room_outfit_art as art


def stamp(root):
    # 主窗口轮询只查看时间戳，不重复解析小屋存档或传输整身图集。
    result = []
    for path in (root / ROOM_FILE, root / 'room_visuals' / 'outfits'):
        try:
            stat = path.stat()
            result.append(f'{stat.st_mtime_ns}:{stat.st_size}')
        except OSError:
            result.append('-')
    return '/'.join(result)


def _entries(root):
    try:
        data = json.loads((root / ROOM_FILE).read_bytes())
    except FileNotFoundError:
        data = {}
    current = (data.get('outfits') or {}).get('user')
    if current is None:
        current = default_outfit('user', {it['id']: it for it in default_items('user')})
    rows = [dict(id='', name='跟随 OIT 穿着', outfit=current, room='')]
    rooms = data.get('rooms') or {}
    for rid, room in rooms.items():
        wardrobe = room.get('wardrobe') or {}
        if wardrobe.get('enabled') is False:
            continue
        saved = (wardrobe.get('outfits') or {}).get('user') or []
        for entry in saved[:10]:
            if entry.get('id') and isinstance(entry.get('outfit'), dict):
                rows.append(dict(entry, id=rid + ':' + entry['id'], room=room.get('name') or rid))
    # 小屋未初始化时使用本体预设。已手动删除的预设不重新出现。
    if 'my_home' not in rooms or not data.get('seeded_presets'):
        seeded = {entry['id'] for entry in rows}
        for entry in preset_outfits('user'):
            key = 'my_home:' + entry['id']
            if key not in seeded:
                rows.append(dict(entry, id=key, room='我的房间'))
    return rows


def wardrobe(root, selected, *, apply=False, bodies=False, previews=False):
    version = stamp(root)
    try:
        entries = _entries(root)
        index = art.art_index(root)
        rows = []
        for entry in entries:
            outfit = entry['outfit']
            key = art.outfit_key('user', outfit)
            look = appearance('user', outfit)
            looks = {}
            for pose in ('stand', 'sit'):
                match = art.match_art('user', outfit, key, entries[1:], index, pose)
                looks[pose] = dict(look, match=match, artKey=key)
            rows.append(dict(id=entry['id'], name=entry['name'], room=entry['room'], looks=looks))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError('无法读取 OIT 衣柜，请稍后重试') from exc
    active = next((row for row in rows if row['id'] == selected), None)
    if not active and apply:
        raise ValueError('配装已变更，请重新打开衣柜')
    active = active or rows[0]
    tiles = {}
    for row in rows:
        for pose, look in row['looks'].items():
            if row is not active and not (previews and pose == 'stand'):
                continue
            pick = look['match']
            if not pick or pick['layers'] is not None:
                continue
            k = pick['key']
            if k + pose not in tiles:
                tiles[k + pose] = art._cache(root, k, pose, {'op': 'load'})['tiles']
    result = dict(rows=rows, selected=active['id'], tiles=tiles, stamp=version)
    if bodies:
        path = Path(art.__file__).with_name('room_user.png')
        if path.is_file():
            result['bodies'] = base64.b64encode(path.read_bytes()).decode('ascii')
    return result
