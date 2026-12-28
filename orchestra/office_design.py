"""AI 装修只生成受限的空间操作；预览在内存中，确认时只接受预览凭证。"""
from copy import deepcopy
import json
import math
import re
import secrets
import time

from . import board, engine, office_spaces as spaces, office_state as state, scheduler
from .board import require
from .profiles import CLI


PROMPT = '''你是办公室室内设计师。按用户需求只返回 JSON，不要代码、链接或说明文字：
{"tint":"#e2dbcb","floor":"#bfa37d","actions":[{"action":"add","kind":"plant","x":0.3,"y":0.6,"rot":0},{"action":"move","id":"已有可移动家具的编号","x":0.6,"y":0.6,"rot":90}]}
tint 为墙面，floor 为地板，只能用六位十六进制色。没有要求修改的项可以省略，最多 12 步。
坐标为家具中心，左后角是原点，x 向右，y 向前，1 坐标单位等于 10 米。只可新增目录内的家具、移动 movable 为真的已有家具或改色。
旋转只能为 0、90、180、270。不要占用人员、门或通道，工位连同座椅保持原位。添置时在周围留出步行空间。'''


def _protected(st, room, employees):
    actors = [p for p in employees if p['room'] == room]
    if st['current'] == room:
        actors.append(st['actor'])
    locked = {a['facility'] for a in st['assignments'].values() if a['room'] == room}
    for p in actors:
        locked.update((p.get('seat_id'), p.get('facility'), p.get('leisure')))
    locked.discard(None)
    locked.discard('')
    movable = {i['id'] for i in st['spaces'][room]['layout']['items']
               if i['kind'] in spaces.catalog() and not (i.get('work') or i.get('paired') or i.get('seat'))
               and i['id'] not in locked}
    return movable, [p['xy'] for p in actors if p.get('posture') != 'sit']


def _suggest(profile, ref, graph, stop, folder, description, layout, movable, points):
    provider = CLI.get(profile.get('preset'), 'api')
    require(provider != 'agy', '此客户端无法隔离宿主工具，请使用 API、Codex、Claude 或离线演示')
    items = [{k: item[k] for k in ('id', 'kind', 'x', 'y', 'w', 'h', 'rot')} | {'movable': item['id'] in movable}
             for item in layout['items']]
    data = dict(description=description, size=state.extent(layout), items=items, people=points,
                catalog=spaces.catalog(), tint=layout.get('tint'), floor=layout.get('floor'))
    model = profile.get('model', '')
    chat = dict(provider=provider, model='' if model == '订阅模型' else model, agent=False, history=[], memory=PROMPT)
    ctx = dict(bridge=False, tools={}, profile=profile, timeout=120)
    with scheduler.acquire(scheduler.identity(ref, provider, profile), scheduler.limit(graph, ref), stop, 120):
        try:
            raw, _, _ = engine.turn(chat, json.dumps(data, ensure_ascii=False), folder / 'empty', ctx)
        except Exception as exc:
            # 不展示上游返回的请求正文、鉴权信息和本机路径。
            raise ValueError('装修模型调用失败，请在模型配置中测试连接') from exc
    require(isinstance(raw, str) and 0 < len(raw) <= 16000, '装修模型回复为空或过长')
    try:
        return json.loads(re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip(), flags=re.I))
    except (ValueError, RecursionError) as exc:
        raise ValueError('未获得有效装修方案，请重新生成') from exc


def _demo(description, layout):
    cool = re.search('蓝|冷|简约|科技', description)
    plan = dict(tint='#ABC7D8' if cool else '#DFD1B5', floor='#93A8B3' if cool else '#B99875', actions=[])
    kinds = [('绿植|盆栽|植物','plant'), ('沙发|休息','office_sofa'), ('茶几','glass_table'), ('咖啡|茶水','coffee_bar'),
             ('饮水','water_dispenser'), ('地毯','rug'), ('书架','shelf_rack'), ('电脑|工位','workstation'), ('灯','floor_lamp')]
    wanted = [k for pattern,k in kinds if re.search(pattern, description) and k in spaces.catalog()]
    if not wanted and not re.search('只改|只调|配色|墙|地板', description):
        wanted = ['plant' if 'plant' in spaces.catalog() else 'floor_lamp']
    w, d = state.extent(layout)
    for n, kind in enumerate(wanted):
        x, y = (.42,.55) if kind == 'workstation' else (.86 if n%2==0 else .16, max(.12,.82-.12*n))
        plan['actions'].append(dict(action='add', kind=kind, x=w*x, y=d*y))
    return plan


def _place(st, room, action, points):
    """模型拟定的中心被占时，从邻近网格寻找可落位的点；失败不保留半套桌椅。"""
    layout = st['spaces'][room]['layout']
    w, d = state.extent(layout)
    x, y = action['x'], action['y']
    require(all(type(v) in (int, float) and 0 <= v <= limit for v, limit in ((x,w),(y,d))), '装修坐标超出房间')
    grid = ((a/100,b/100) for a in range(5,int(w*100),6) for b in range(5,int(d*100),6))
    nearby = sorted(grid, key=lambda p: math.dist((x,y), p))
    for px,py in [(x,y)] + nearby[:90]:
        trial = deepcopy(layout)
        draft = dict(st, spaces={room: dict(layout=trial)}, layout=trial)
        try:
            spaces.decorate(draft, room, dict(action, x=px, y=py))
        except ValueError:
            continue
        if all(state.walkable(trial, *p) for p in points):
            st['spaces'][room]['layout'] = trial
            return
    raise ValueError('装修位置不足或会挡住通道，请减少家具数量或调整要求')


def _compile(st, room, plan, movable, points):
    require(isinstance(plan, dict) and set(plan) <= {'actions', 'floor', 'tint'}, '装修方案中包含不支持的字段')
    layout = st['spaces'][room]['layout']
    summary = []
    for key, label in (('tint', '墙面'), ('floor', '地板')):
        if key in plan:
            color = plan[key]
            require(isinstance(color,str) and re.fullmatch(r'#[a-fA-F0-9]{6}', color), '装修配色无效')
            layout[key] = color
            summary.append(f'{label} {color}')
    actions = plan.get('actions', [])
    require(isinstance(actions, list) and len(actions) <= 12, '每次最多调整 12 件家具')
    for op in actions:
        require(isinstance(op, dict) and op.get('action') in ('add','move'), '只允许新增或移动家具')
        add = op['action'] == 'add'
        field = 'kind' if add else 'id'
        require({'action', field, 'x', 'y'} <= set(op) <= {'action', field, 'x', 'y', 'rot'}
                and isinstance(op[field], str), '家具调整参数不完整或包含多余字段')
        require(type(op.get('rot',0)) is int and op.get('rot',0) in (0,90,180,270), '家具旋转角度无效')
        if add:
            require(op['kind'] in spaces.catalog(), '不能添加目录之外的家具')
            summary.append('添置' + spaces.catalog()[op['kind']])
        else:
            require(op['id'] in movable, '不能移动工位、使用中的家具或固定建筑')
            summary.append('移动' + spaces.fixture(layout, op['id'])['label'])
        _place(st, room, op, points)
    require(summary, '未生成装修内容，请具体描述想要的改动')
    result = state._clean_layout(st['spaces'][room]['layout'], None)
    if actions:
        start = spaces.doorway(result)
        for item in result['items']:
            if item.get('work') or item.get('poses'):
                require(any(state.route(result, start, p) for p in state.approaches(result, item)),
                        '装修后无法从门口到达「' + item['label'] + '」，请调整要求')
    return result, '；'.join(summary)


def _check(st, room, revision):
    require(isinstance(room, str) and room in st['spaces'], '装修房间不存在')
    require(type(revision) is int and revision == st['edit_revision'], '房间已更新，请重新生成装修方案')
    # 初始模板尚未存档，第一次保存人物位置会补全默认动作字段；统一后再比较。
    row = st['spaces'][room]
    row['layout'] = state._clean_layout(row['layout'], None)


def preview(hub, req):
    key, room, revision = req.get('canvas','default'), req.get('room'), req.get('edit_revision')
    text, ref = req.get('description'), req.get('profile')
    require(isinstance(text, str) and 0 < len(text.strip()) <= 1500, '请填写不超过 1500 字的装修需求')
    require(isinstance(ref,str) and (ref == 'demo' or ref.startswith('oit:')), '请选择装修模型')
    with hub.lock:
        desk = hub.desk(key)
        st = state.load(desk.folder)
        _check(st, room, revision)
        graph = board.load(desk.folder)
        employees = spaces.place(st, hub._employees(desk, graph))
        profile = None if ref == 'demo' else dict(hub.main.catalog.resolve(ref))
    original = st['spaces'][room]['layout']
    movable, points = _protected(st, room, employees)
    # 生成期间不得持有工作台锁，也不与员工会话共享历史、工具或记忆。
    plan = (_demo(text, original) if profile is None else
            _suggest(profile, ref, graph, hub.stop, desk.folder, text.strip(), original, movable, points))
    layout, summary = _compile(deepcopy(st), room, plan, movable, points)
    changed = {op['id'] for op in plan.get('actions', []) if op['action'] == 'move'}
    token = secrets.token_urlsafe(24)
    with hub.lock:
        latest = state.load(hub.desk(key).folder)
        _check(latest, room, revision)
        require(latest['spaces'][room]['layout'] == original, '房间已更新，请重新生成装修方案')
        cache = hub.office_previews
        while len(cache) >= 16:
            cache.pop(next(iter(cache)))
        cache[token] = (key, room, revision, time.monotonic()+600, original, layout, changed)
    return dict(layout=deepcopy(layout), summary=summary, token=token)


def apply(hub, req):
    key, room, revision = req.get('canvas','default'), req.get('room'), req.get('edit_revision')
    token = req.get('token')
    with hub.lock:
        entry = hub.office_previews.get(token) if isinstance(token, str) else None
        require(entry and entry[:3] == (key,room,revision) and entry[3] > time.monotonic(), '方案无效或已过期，请重新生成')
        original, layout, changed = entry[4:]
        desk = hub.desk(key)
        st = state.load(desk.folder)
        _check(st, room, revision)
        require(st['spaces'][room]['layout'] == original, '布局已改变，请重新生成')
        employees = spaces.place(st, hub._employees(desk, board.load(desk.folder)))
        movable, points = _protected(st, room, employees)
        require(changed <= movable and all(state.walkable(layout, *p) for p in points), '有人正在使用装修区域，请稍后重试')
        st['spaces'][room]['layout'] = layout
        st['edit_revision'] += 1
        state.save(desk.folder, st)
        del hub.office_previews[token]
        return hub._office_payload(key)
