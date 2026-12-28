"""共享小屋：实体空间、装修和实时占位独立于工作流节点、权限和会话。"""
import copy
import math
import re
import secrets

from . import office_state as os
from .board import require


def setup(item):
    if item['kind'] == 'workstation':
        item.setdefault('work', True)
        if not any(a['action'] == 'monitor' for a in item['interactions']):
            item['interactions'].append(dict(label='房间监控', action='monitor', pose='stand', default=False))
    if item['kind'] == 'glass_door':
        for a in item['interactions']:
            if a['action'] == 'select_office':
                a['label'] = os.ACTION_REGISTRY['select_office']['label']
    return item


def desk(key, label, x, y):
    table, chair = [copy.deepcopy(next(i for i in os.DEFAULT_MAIN_OFFICE_ITEMS if i['kind'] == k))
                    for k in ('workstation', 'office_chair')]
    chair.update(id=key + '_seat', x=x, y=round(y+.085, 4), paired=key, label=label + ' · 椅')
    table.update(id=key, x=x, y=y, w=.22, h=.09, seat=chair['id'], label=label)
    return [table, chair]


def new_layout(preset):
    layout = os.default_layout()
    if preset == 'urban_main':
        return layout
    layout.update(preset=preset, items=[i for i in layout['items'] if i['kind'] in ('curtain_window', 'glass_door')])
    if preset == 'shared':
        for row in range(3):
            for col in range(3):
                num = row*3 + col + 1
                layout['items'].extend(desk(f'pc{num}', f'电脑工位 {num:02}', round(.18+.32*col, 3), round(.055+.265*row, 3)))
    elif preset == 'lounge':
        layout['items'].extend(copy.deepcopy(i) for i in os.DEFAULT_MAIN_OFFICE_ITEMS
                               if i['kind'] in ('office_sofa', 'glass_table', 'floor_lamp', 'coffee_bar', 'shelf_rack'))
    return layout


def initial():
    return {'director': dict(name='主管办公室', parent='', layout=os.default_layout()),
            'public': dict(name='公共办公室', parent='director', layout=new_layout('shared'))}


def restore(base, raw):
    spaces = base['spaces']
    stored = raw.get('spaces') or {'director': {'layout': raw.get('layout')}}
    for key, row in stored.items():
        if not isinstance(row, dict) or not re.fullmatch(r'[a-z0-9_]{1,48}', key):
            continue
        old = spaces.get(key) or dict(name='新房间', parent='public', layout=new_layout('empty'))
        spaces[key] = dict(name=str(row.get('name') or old['name'])[:30],
                           parent=old['parent'] if key in spaces else row.get('parent', 'public'),
                           layout=os._clean_layout(row.get('layout'), old['layout']))
    for key, row in spaces.items():
        if row['parent'] not in spaces and key != 'director':
            row['parent'] = 'public'
    current = raw.get('current') if raw.get('current') in spaces else 'director'
    base.update(current=current, layout=spaces[current]['layout'], edit_revision=int(raw.get('edit_revision', 0)))
    base['visits'] = {k:v for k,v in raw.get('visits', {}).items() if v in spaces}
    for emp, a in raw.get('assignments', {}).items():
        if isinstance(a, dict) and a.get('room') in spaces:
            fid = a.get('facility', '')
            if fid and not any(i.get('work') and i['id'] == fid for i in spaces[a['room']]['layout']['items']):
                fid = ''
            base['assignments'][emp] = dict(room=a['room'], facility=fid)
    base['actor']['xy'] = free_spot(base['layout'], os.SPAWN_POINT if current == 'director' else (.06, .69))


def free_spot(layout, near, occupied=()):
    def clear(p):
        return all(math.dist(p, q) >= .074 for q in occupied) and os.walkable(layout, *p)
    if clear(near):
        return list(near)
    grid = ((x/100, y/100) for x in range(5, 97, 8) for y in range(5, 77, 8))
    return list(next((p for p in sorted(grid, key=lambda p: math.dist(near, p)) if clear(p)), (.06, .69)))


# 仅从已注册模板复制动作，不从装修请求接受脚本、资源或交互定义。
CATALOG = ('workstation', 'meeting_table', 'meeting_chair', 'office_sofa', 'glass_table', 'coffee_bar',
           'e_whiteboard', 'shelf_rack', 'server_rack', 'file_cabinet', 'floor_lamp', 'printer')


def catalog():
    return {i['kind']: ('电脑工位' if i['kind'] == 'workstation' else i['label'])
            for i in os._ORIGINAL_OFFICE_ITEMS if i['kind'] in CATALOG}


def fixture(layout, key):
    item = next((i for i in layout['items'] if i['id'] == key), None)
    require(item, '家具不存在')
    return item


def slot(item):
    return item.get('seat') or item['id']


def check_position(layout, item):
    x, y, w, h = (item[k] for k in ('x', 'y', 'w', 'h'))
    require(w/2 <= x <= 1-w/2 and h/2 <= y <= .8-h/2, '家具超出房间')
    x0, x1, y0, y1 = os.item_bounds(item)
    require(x0 >= .12 or y1 <= .60, '请给门口留出通道')
    for other in layout['items']:
        if item is other or not other.get('collision', True):
            continue
        l, r, t, b = os.item_bounds(other)
        require(min(x1,r)-max(x0,l) < .001 or min(y1,b)-max(y0,t) < .001, f"与「{other['label']}」重叠")


def decorate(st, room, req):
    layout = st['spaces'][room]['layout']
    action = req['action']
    items = layout['items']
    if action == 'add':
        kind = req['kind']
        require(kind in CATALOG and len(items) <= 62, '家具类型无效或房间已满')
        key = 'f' + secrets.token_hex(5)
        if kind == 'workstation':
            group = desk(key, '电脑工位', .5, .4)
        else:
            template = next(i for i in os._ORIGINAL_OFFICE_ITEMS if i['kind'] == kind)
            group = [dict(copy.deepcopy(template), id=key, wall='', rot=0)]
        items.extend(group)
    item = fixture(layout, key if action == 'add' else req['id'])
    require(not item.get('paired') and item['kind'] in CATALOG + ('lounge_chair',), '请选择独立家具或工位主桌')
    bound = [a for a in st['assignments'].values() if a['room'] == room and a['facility'] == item['id']]
    if action == 'remove':
        require(not bound, '请先解除固定工位')
        require(not item['id'].startswith('main_') or room != 'director', '主管办公室内置家具不可拆除')
        items[:] = [i for i in items if i['id'] != item['id'] and i.get('paired') != item['id']]
        return
    if 'work' in req:
        require(not bound or req['work'] is True, '请先解除固定工位')
        item['work'] = req['work'] is True
        require(not item['work'] or os.approaches(layout,item), '请为工作设施留出使用空间')
    if 'label' in req:
        item['label'] = str(req['label']).strip()[:30] or item['label']
    if action == 'properties':
        return
    require(item['id'] != 'main_workstation', '主管桌与副台固定相连')
    rot = int(req.get('rot') if req.get('rot') is not None else item['rot'])
    require(rot in (0, 90, 180, 270), '无效旋转角度')
    if (rot-item['rot']) % 180:
        item['w'], item['h'] = item['h'], item['w']
    item.update(x=round(float(req['x']), 4), y=round(float(req['y']), 4), rot=rot, wall='')
    if item.get('seat'):
        chair = fixture(layout, item['seat'])
        dx, dy = os.item_facing(item)
        chair.update(x=round(item['x']+.085*dx,4), y=round(item['y']+.085*dy,4), rot=(rot+180)%360)
        check_position(layout, chair)
    check_position(layout, item)
    for i in items:
        if i.get('work') or i.get('poses'):
            require(os.approaches(layout, i), f"请为「{i['label']}」留出使用空间")


def change(folder, req, staff):
    st = os.load(folder)
    spaces, current = st['spaces'], st['current']
    require(req.get('edit_revision', st['edit_revision']) == st['edit_revision'], '布局已更新，请重新打开监控')
    room = req.get('room', current)
    require(room in spaces, '房间不存在')
    row = spaces[room]
    action = req['action']
    people = {p['id'] for p in staff}
    for field in ('visits','assignments'):
        st[field] = {k:v for k,v in st[field].items() if k in people}
    if action == 'enter':
        require(row['parent'] == current or spaces[current]['parent'] == room, '请从相邻的门进入')
        st.update(current=room, actor=dict(xy=[.06,.69]))
    elif action in ('build','style'):
        name = str(req.get('name') or '').strip()
        require(0 < len(name) <= 30 and all(name != v['name'] for k,v in spaces.items() if k != room or action == 'build'), '房间名无效或重复')
        if action == 'build':
            template = req['preset']
            require(template in ('shared','empty','lounge') and len(spaces) < 32, '房型无效或房间已满')
            spaces['r'+secrets.token_hex(5)] = dict(name=name, parent=room, layout=new_layout(template))
        else:
            row['name'] = name
            for key in ('tint','floor'):
                if key in req:
                    require(re.fullmatch(r'#[0-9a-fA-F]{6}', req[key]), '颜色无效')
                    row['layout'][key] = req[key]
    elif action == 'demolish':
        require(room not in ('director','public',current) and not any(r['parent']==room for r in spaces.values()), '只能拆除无人停留的末端自建房间')
        require(not any(v['room']==room for v in st['assignments'].values()) and room not in st['visits'].values(), '请先转移员工和工位')
        del spaces[room]
    elif action in ('add','move','properties','remove'):
        decorate(st, room, req)
    elif action in ('assign','release','invite','dismiss'):
        emp = req['employee']
        require(emp in people, '员工不存在')
        st['visits'].pop(emp, None)
        if action == 'invite':
            st['visits'][emp] = room
        elif action == 'release':
            st['assignments'].pop(emp, None)
        elif action == 'assign':
            fid = req.get('facility','')
            if fid:
                item = fixture(row['layout'], fid)
                require(item.get('work'), '所选家具不是工作设施')
                for k,a in st['assignments'].items():
                    if k != emp and a['room']==room and a['facility']:
                        require(slot(fixture(row['layout'], a['facility'])) != slot(item), '该工位已分配')
                require(room != current or st['actor']['seat_id'] != slot(item), '请先从工位起身')
            st['assignments'][emp] = dict(room=room, facility=fid)
    else:
        raise ValueError('未知空间操作')
    st['edit_revision'] += 1
    return os.save(folder, st)


def place(st, staff):
    """实时从运行状态派生占位，不向存档写入临时任务状态。先预留固定工位，再分配共享座位。"""
    assignments = st['assignments']
    for p in staff:
        a = assignments.get(p['id'], {})
        home = a.get('room','public')
        p.update(room=home if p['busy'] else st['visits'].get(p['id'], home), home=home, fixed=a.get('facility',''))
    for key, row in st['spaces'].items():
        layout = row['layout']
        work = {i['id']:i for i in layout['items'] if i.get('work')}
        reserved = {slot(work[p['fixed']]):p['id'] for p in staff if p['home']==key and p['fixed'] in work}
        occupied = [st['actor']['xy']] if key == st['current'] else []
        taken = {st['actor']['seat_id']} if occupied else set()
        people = [p for p in staff if p['room']==key]
        for p in sorted(people, key=lambda x: (not x['busy'], not x['fixed'])):
            p.update(posture='stand', pose_mode='idle', seat_id='', facility='', facing=[1,0])
            if p['busy']:
                choices = [work[p['fixed']]] if p['fixed'] in work else work.values()
                for item in choices:
                    seat = slot(item)
                    if seat in taken or reserved.get(seat, p['id']) != p['id']:
                        continue
                    chair = fixture(layout, seat)
                    if chair.get('poses'):
                        p.update(xy=[chair['x'],chair['y']], facing=os.item_facing(chair), posture='sit', seat_id=seat, pose_mode='computer')
                    else:
                        pt = next((v for v in os.approaches(layout,item) if all(math.dist(v,q)>.074 for q in occupied)),None)
                        if not pt:
                            continue
                        dx, dy = item['x']-pt[0], item['y']-pt[1]
                        d = math.hypot(dx,dy) or 1
                        p.update(xy=list(pt), facing=[dx/d,dy/d], pose_mode='computer')
                    taken.add(seat)
                    p['facility'] = item['id']
                    break
            if not p['facility']:
                near = (.47, .39) if p['id'] not in st['visits'] else (.35, .5)
                p['xy'] = free_spot(layout, near, occupied)
                p['facing'] = [1 if p['xy'][0]<near[0] else -1, .25]
            occupied.append(p['xy'])
    return staff
