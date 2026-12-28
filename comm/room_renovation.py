"""局部添置只合并新增项。原家具、库存与房间元数据不经模型回写。"""
import copy
import json
import re

from .comm_room import (_extract_json, _layout_item_id, align_room_map, display_width,
                        normalize_room, _infer_action)
from .room_objects import operations
from .room_perspective import furniture_direction
from .room_space import PROTOCOL, normalize_space


def adding(desc):
    return bool(re.search(r'添加|新增|添置|添上|加上|增设|加装|摆上|放上|放置|加|[放摆添](?:一|个|张|把|台|盏)|\badd\b', desc, re.I))


def addition_prompt(old, desc):
    from .room_space import size_hint
    return ('你只负责在已有房间内新增用户点名的家具，禁止重新设计原房间。只输出 JSON，'
            '例如 {"add":[{"label":"脚凳","kind":"custom","x":0.45,"y":0.54,"w":0.11,"h":0.08,"rot":0,"desc":"低矮脚凳"}]}。'
            '只返回新增项，名称不要加形容词。不移动任何原有物品。归一化中心坐标 x 向东、y 向南，w/h 为世界轴占地，'
            '避开所有家具占地及门前通道，空间不足返回空数组。' + PROTOCOL + size_hint(old['layout'].get('room_m')),
            [{'role':'user', 'content':desc + '\n锁定布局：' + json.dumps(old['layout'], ensure_ascii=False)}])


def _clear(item, items):
    x, y, w, h = (item[k] for k in ('x', 'y', 'w', 'h'))
    if not (.04 <= w <= .55 and .04 <= h <= .48 and w/2 <= x <= 1-w/2 and h/2 <= y <= 1-h/2):
        return False
    for other in items:
        if other['kind'] in ('window', 'wall', 'board'):
            continue
        gap = .12 if other['kind'] == 'door' else .01
        if (abs(other['x']-x) < (w+other['w'])/2+gap and abs(other['y']-y) < (h+other['h'])/2+gap):
            return False
    return True


def _bench(items):
    pianos = [i for i in items if i['kind'] == 'piano']
    if len(pianos) != 1:
        raise ValueError('需要恰好一架钢琴才能自动摆放琴凳')
    p = pianos[0]
    fx, fy = furniture_direction(p)
    w, h = (.075, .135) if fx else (.135, .075)
    depth = (p['w']+w if fx else p['h']+h)/2
    for gap in (.042, .032, .052, .022, .062):
        item = dict(label='琴凳', kind='custom', wall='', w=w, h=h,
                    x=round(p['x']+fx*(depth+gap), 3), y=round(p['y']+fy*(depth+gap), 3),
                    rot={(1,0):90, (-1,0):270, (0,1):180, (0,-1):0}[fx, fy],
                    desc='面向琴键的单人皮面琴凳', space=dict(geometry='seat', surface=.49, height=.49,
                        poses=['sit'], capacity=1, material='leather', color='#372F30'))
        if _clear(item, items):
            return item
    raise ValueError('琴键正前方空间不够，已保留原布局')


def _insert(lines, item, items):
    token = item['token']
    piano = next((i['token'] for i in items if i['kind'] == 'piano'), '') if item['label']=='琴凳' else ''
    rows = [i for i, line in enumerate(lines) if line.startswith('│')]
    if not rows:
        raise ValueError('房间缺少可用地图行')
    idx = next((i for i in rows if piano and piano in lines[i]), rows[round(item['y']*(len(rows)-1))])
    line = lines[idx][1:-1]
    start = line.index(piano)+len(piano) if piano and piano in line else 0
    gap = re.search(' {'+str(display_width(token)+2)+',}', line[start:])
    if gap:
        offset = start+gap.start()+1
        line = line[:offset]+token+line[offset+display_width(token):]
    else:
        line = line.rstrip()+'  '+token
    lines[idx] = '│'+line+'│'
    return align_room_map(lines)


def add_furniture(old, desc, reply=''):
    bench = '琴凳' in desc and adding(desc)
    if re.search('不要加|不加|移除|删除|去掉|拆掉|移走|取消', desc):
        raise ValueError('非添置要求，请使用整屋装修')
    rows = [{'label':'琴凳'}] if bench else (_extract_json(reply) or {}).get('add')
    if not isinstance(rows, list) or not rows or len(rows)>8:
        raise ValueError('未获得可用的新增家具清单，未改变原房间')
    result = copy.deepcopy(old)
    items = result['layout']['items']
    for row in rows:
        label = str(row.get('label') or '').strip() if isinstance(row, dict) else ''
        if not re.fullmatch(r'[\w一-龥· -]{1,20}', label) or label not in desc:
            raise ValueError('新增清单含未点名的家具，请分开添置')
        token = '['+label+']'
        fid = _layout_item_id(token)
        if any(x['id']==fid or x['label']==label or x['token']==token for x in items):
            raise ValueError('已经有「'+label+'」了，未重复添加')
        if len(items)>=40:
            raise ValueError('家具数量达到上限')
        if bench:
            item = _bench(items)
        else:
            if not all(type(row.get(k)) in (float,int) for k in ('x','y','w','h')):
                raise ValueError('缺少家具坐标或尺寸')
            item = {k:round(row[k],3) for k in ('x','y','w','h')}
            kind = row.get('kind')
            if kind not in ('custom','desk','chair','table','sofa','bed','bookshelf','piano'):
                kind = 'custom'
            item.update(label=label, kind=kind, wall='', rot=row.get('rot') if row.get('rot') in (90,180,270) else 0,
                        desc=str(row.get('desc') or label)[:120], space=row.get('space'))
        if not _clear(item, items):
            raise ValueError(label+'越界、重叠或挡门，未改变原房间')
        action = _infer_action(label)
        if action in ('cabinet', 'wardrobe', 'door'):
            raise ValueError('特殊设施请使用整屋装修')
        item.update(token=token, id=fid, action='position' if action=='custom' or bench else action)
        if item['kind'] == 'custom':
            item['space'] = normalize_space(item, item.get('space'))
        else:
            item.pop('space', None)
        result['ascii_map'] = _insert(result['ascii_map'], item, items)
        result['facilities'].append({k:item[k] for k in ('token','label','action','desc')})
        items.append(operations(item))
    result.update(renovated=True, layout_supplied=True)
    normalized = normalize_room(result, persisted=True)
    for key in ('layout', 'ascii_map', 'facilities'):
        if normalized[key] != result[key]:
            raise ValueError('布局无法无损保存，已保留原房间')
    return result


def changes(old, new):
    before, after = ({x['id']:x for x in r['layout']['items']} for r in (old, new))
    return {'新增':[x['label'] for k,x in after.items() if k not in before],
            '移除':[x['label'] for k,x in before.items() if k not in after],
            '修改':[x['label'] for k,x in before.items() if k in after and x!=after[k]]}


def apply_preview(store, old, candidate):
    """提交时只信任后台留存的方案，并复核占用和原房间内容。"""
    from .room_actions import Rejected, run
    from .room_objects import compatible

    def commit(draft, actor, rid, _req, _management):
        if draft.current_room_id() != rid or draft.rooms.get(rid) != old:
            raise Rejected('STALE_STATE', '原房间已变化，请重新预览')
        if not compatible(draft, rid, candidate):
            raise Rejected('OCCUPIED', '家具上仍有人或物品，未应用装修')
        draft.rooms[rid] = copy.deepcopy(candidate)
        draft._normalize_clothing_locations()
        return dict(room_id=rid)

    result = run(store, 'user', old['id'], {}, commit)
    if result['ok']:
        store._map_changed()
    return result
