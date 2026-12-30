"""三维视图：真实小屋服务与浏览器环顾、行走和寻路，使用独立存档，不调用生图。"""
import copy
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tempstore
from comm.comm_snapshot import visual_room
from comm.comm_visuals import compute_viewer_pov, live_room_camera, live_room_scene
from comm.room_perspective import build_parts
from comm.room_space import ROOM_SIDES
from comm.room_world import snapshot
from pages.room_page import RoomPage
from pages.unified_shell import UnifiedWebShellServer


def check_environment(page):
    store = page.store
    room = store.current_room()
    rid = room['id']
    request = dict(type='live_pov', room_id=rid)
    assert not page._handle_web_action(dict(request, room_id='other'))['ok']
    assert 'parts' not in page._build_web_state()['world']
    state = snapshot(store, room)
    assert state['version'] == 1 and not state['issues']
    revision = store.action_revision
    with patch('comm.comm_snapshot.build_snapshot_plan', side_effect=AssertionError('实时视图不应生成快照')), \
            patch('comm.room_perspective._raster', side_effect=AssertionError('不应在服务端逐帧光栅化')):
        data = page._handle_web_action(request)
    assert data['ok'] and data['room_id'] == rid
    assert store.action_revision == revision and snapshot(store, room) == state
    scene = data['scene']
    assert scene['near'] == .08 and scene['eye'][2] == 1.6
    keys = {p['key'] for p in scene['parts']}
    assert {'floor', 'wall', 'shell', 'rug'} <= keys
    assert all(f'i{i}' in keys for i, item in enumerate(room['layout']['items']) if item['kind'] != 'wall')
    assert not any(k.startswith(('a', 'self/')) for k in keys)
    for i, item in enumerate(room['layout']['items']):
        if item['kind'] != 'wall':
            assert scene['targets'][f'i{i}'] == dict(kind='furniture', id=item['id'])
        if item['kind'] == 'desk':
            assert scene['targets'][f'lamp{i}'] == dict(kind='lamp', id=item['id'])
    assert not {'floor', 'shell', 'wall', 'rug'} & scene['targets'].keys()
    for p in scene['parts']:
        assert len(p['colors']) == len(p['bounds']) == 6
        assert all(0 <= c <= 0xffffff for c in p['colors'])
    view = visual_room(store, room)
    user = state['actors']['user']
    # 初到房间中央看窗边书桌，站在门边朝屋内；走过后尊重行走方向。
    assert scene['forward'] == compute_viewer_pov(view, user['position'])['forward'] == (0., -1.)
    for side in ROOM_SIDES:
        layout = dict(room['layout'], room_m=side)
        model = dict(view, layout=layout)
        a = live_room_scene(model, dict(user, map_kind='standing', facing=[0, 1]), [], 'day', 'off')
        b = live_room_scene(model, dict(user, map_kind='standing', facing=[0, -1]), [], 'day', 'off')
        assert a['room_m'] == side and a['parts'][0]['bounds'] == build_parts([], [], layout, False, {})[0].bounds
        assert a['forward'] != b['forward'] and a['parts'] == b['parts']
    # 同室人物和手持物不写进无人部件，已放回的物件及独立灯源则可见。
    extra = dict(view['_visual'], held={'user': ['手持书'], 'guest': ['杯子']},
                 placed=[dict(id='test', xy=(.5, .5), elevation=.76, object_type='book')],
                 switches=[dict(x=.2, y=.5, z=.7, level=3, id='desk', slot='lamp')])
    lit = live_room_scene(dict(view, _visual=extra), user, [], 'night', 'off')
    assert {'d0', 'bulb0:3'} <= {p['key'] for p in lit['parts']}
    assert lit['targets']['d0']['id'] == 'test'
    assert lit['targets']['bulb0:3'] == dict(kind='switch', id='desk', slot_id='lamp')
    day = live_room_scene(view, user, [], 'day', 'off')
    assert 'guest' not in json.dumps(lit) and lit['parts'][0]['colors'] != day['parts'][0]['colors']
    cache = {}
    full = live_room_scene(view, user, [], 'day', 'off', cache=cache)
    with patch('comm.comm_visuals.furniture_boxes', side_effect=AssertionError('动态更新不应重建家具')):
        delta = live_room_scene(dict(view, _visual=extra), user, [], 'night', 'off', cache=cache, known=full['stamps'])
        n = delta['fixed_count']
        assert delta['reuse'] and delta['parts'] == lit['parts'][n:]
        assert delta['relight'] == [p['colors'] for p in lit['parts'][:n]]
        updated = dict(view, _visual=dict(extra, placed=[]))
        removed = live_room_scene(updated, user, [], 'night', 'off', cache=cache, known=delta['stamps'])
        assert removed['reuse'] and not removed['relight'] and 'd0' not in removed['targets']
        assert removed['parts'] == [p for p in delta['parts'] if p['key'] != 'd0']
    shifted = copy.deepcopy(view)
    shifted['layout']['items'][0]['x'] += .00001
    assert not live_room_scene(shifted, user, [], 'day', 'off', cache=cache, known=full['stamps'])['reuse']
    # 自定义支撑面只补一次高度差；旋转床的横向席位不可被枕侧纵向偏移覆盖。
    for role, capacity, pose, height in [('seat', 1, 'sit', 1.30), ('seat', 2, 'lean', 1.135),
                                         ('bed', 2, 'recline', 1.085), ('bed', 2, 'lie', 1.065)]:
        item = dict(kind='custom', id='f', label='定制家具', x=.5, y=.5, w=.4, h=.25, rot=90,
                    space=dict(geometry=role, poses=[pose], capacity=capacity, surface=.645))
        actor = dict(posture=pose, location=dict(kind='support', furniture_id='f', slot_id='s'), anchor=(.5, .56, .645))
        cam = live_room_camera(dict(layout=dict(items=[item])), actor)
        assert math.isclose(cam['eye'][2], height) and cam['eye'][1] == .56
        if role == 'bed':
            assert cam['forward'] == (-1, 0) and cam['eye'][0] > .5
    # 用真实座位动作验证：生图草稿选择躺姿不应把实际坐姿改成躺姿。
    bed = next(item for item in room['layout']['items'] if item['kind'] == 'bed')
    assert store.object_action(rid, 'user', dict(action='walk_sit', furniture_id=bed['id'],
                               slot_id='seat', posture='sit'), management=True, new_turn=True)['ok']
    page._snapshot_view = (rid, store.position_of('user'), 'lie:down')
    seated = page._handle_web_action(request)['scene']
    assert math.isclose(seated['eye'][2], 1.17)
    with patch('comm.comm_visuals.build_parts', side_effect=AssertionError('状态同步不应重建环境')):
        camera = page._build_web_state()['live_camera']
    assert camera['eye'] == seated['eye'] and camera['support'][0] == 'sit'
    assert store.object_action(rid, 'user', dict(action='posture', posture='lie'), management=True, new_turn=True)['ok']
    lying = page._handle_web_action(request)['scene']
    assert math.isclose(lying['eye'][2], .97) and lying['eye'][:2] != seated['eye'][:2]
    assert page._build_web_state()['live_camera']['eye'] == lying['eye']
    assert [p['bounds'] for p in lying['parts']] == [p['bounds'] for p in seated['parts']]
    assert store.object_action(rid, 'user', dict(action='stand'), management=True, new_turn=True)['ok']
    assert not store.enter_room('user', 'lounge', '我')
    assert not page._handle_web_action(request)['ok']
    entrance = page._handle_web_action(dict(request, room_id='lounge'))['scene']
    assert entrance['forward'] == compute_viewer_pov(store.current_room(), '门边')['forward']
    assert sum((.5 - pos) * axis for pos, axis in zip(entrance['eye'], entrance['forward'])) > 0
    assert page._live_cache['room'] == 'lounge' and entrance['stamps']['geometry'] != scene['stamps']['geometry']


def interaction_room(page, clock):
    """独立双床位、可切换时钟的真实房间；故障注入不进入产品服务。"""
    store = page.store
    room = store.current_room()
    bed = next(it for it in room['layout']['items'] if it['kind'] == 'bed')
    bed.update(capabilities=['seat'], slots=[dict(type='seat', id=s, anchor=[x, .5], capacity=1)
                                           for s, x in [('左', .28), ('右', .72)]])
    store.save()
    server = page._web_server
    handle = server._handle_action

    def scenario(body):
        if body['type'] == 'test_phase':
            clock.return_value = body['phase']
            server.notify_update('clock')
            return dict(ok=True)
        if body['type'] == 'test_renovate':
            old = copy.deepcopy(store.current_room())
            new = copy.deepcopy(old)
            new['layout'].setdefault('colors', {})['wall'] = '#92A5CE'
            new['layout']['items'].reverse()
            page._renovation = old, new, dict(id='test')
            return handle(dict(type='apply_renovation', id='test'))
        if body['type'] == 'seat_contact' and body.get('expire'):
            store._seat_claims['user']['expires'] = 0
        return handle(body)

    server._handle_action = scenario
    return server.start()


def check_browser(env, *args):
    from pages.room_pixel import PIXEL_JS
    from comm.comm_wardrobe import default_items, default_outfit
    from comm.room_appearance import appearance
    looks = []
    for actor in ('user', 'Claudia.txt', 'Charlotte.txt', 'Gemina.txt'):
        items = {item['id']: item for item in default_items(actor)}
        looks.append(appearance(actor, default_outfit(actor, items)))
    subprocess.run(['node', str(Path(__file__).with_suffix('.js')), *args],
                   cwd=ROOT, env=env, timeout=120, check=True,
                   input=json.dumps(dict(script=PIXEL_JS, looks=looks)).encode())


def run():
    root = tempstore.mkdtemp('misc', prefix='room-pov-')
    try:
        page = RoomPage(None, None, os.path.join(root, 'model'))
        try:
            check_environment(page)
        finally:
            page.destroy()
        env = dict(os.environ, TMP=root, TEMP=root, TMPDIR=root)
        modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
        if modules.is_dir():
            env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
        if sys.argv[1:] == ['--frames-only']:
            check_browser(env, '--frames-only')
            return
        page = RoomPage(None, None, os.path.join(root, 'web'))
        shell = UnifiedWebShellServer(nav_modes={'room': 'wide'})
        interaction = RoomPage(None, None, os.path.join(root, 'interactions'))
        closet = RoomPage(None, None, os.path.join(root, 'closet'))
        try:
            # 房间中央向右的直线路径上放一名同室者：画面看不到人，脚点和寻路仍必须绕开。
            store = page.store
            guest = 'guest.txt'
            store.sync_personas([(guest, '临时同伴')])
            store.occupants[guest] = store.current_room_id()
            store.positions[guest] = '房间中央'
            store.actor_poses[guest] = dict(xy=[.67, .56], facing=[1, 0], label='房间中央',
                                           room_id=store.current_room_id())
            # 牵手不能独自入座；被其他人占用时也不能预占或先降低眼高。
            chair = next(it for it in store.current_room()['layout']['items'] if it['kind'] == 'chair')
            plan = dict(type='plan_floor', version=1, room_id=store.current_room_id(),
                        furniture_id=chair['id'], slot_id='seat', posture='sit')
            assert not store.hold_hand('user', 'left', guest)
            assert not page._handle_web_action(plan)['ok']
            store.release_hand('user', 'left', {}, '我')
            from comm.room_support import reserve, release
            token = reserve(store, guest, plan['room_id'], chair['id'], 'seat')
            assert not page._handle_web_action(plan)['ok'] and page._build_web_state()['live_camera']['eye'][2] == 1.6
            release(store, guest, token)
            # 安装一条测试帧带，浏览器检查本地素材路由和裁切，不调用生图服务。
            from pages import room_furniture as fx
            _, key, _ = next(x for x in fx._effects(store.current_room()) if x[0] == chair['id'])
            strip = fx._path(page, key)
            strip.parent.mkdir(parents=True, exist_ok=True)
            rgba = b''.join(bytes((68,153,204,255)) if 14<x%64<26+(x//64)*6 and 16<y<45 else bytes(4)
                            for y in range(64) for x in range(256))
            strip.write_bytes(fx._strip(rgba, 0))
            # 单独的临时衣柜：模型只返回本地裁片样本，不影响移动用例的站位。
            from types import SimpleNamespace
            from clothing_design import SAMPLE_TOP
            closet.store.sync_personas([])
            closet.store.positions['user'] = '衣柜'
            assert closet._at_wardrobe()
            actual = closet._web_server._handle_action
            def handle(body):
                if body.get('type') == 'garment' and body.get('op') == 'preview':
                    with patch.object(closet, 'comm', SimpleNamespace(
                            main_profile=lambda: dict(base_url='http://localhost', model='mock'),
                            chat_fn=lambda *_a, **_k: json.dumps(SAMPLE_TOP))):
                        return actual(body)
                return actual(body)
            closet._web_server._handle_action = handle
            url = page._web_server.start()
            shell.register_page('room', '小屋', url=url)
            with patch('comm.comm_visuals.infer_room_light', return_value='day') as clock:
                second = interaction_room(interaction, clock)
                check_browser(env, url, shell.start(), second, closet._web_server.start())
            assert shell.get_state()['nav_modes'] == {'room': 'wide'}
        finally:
            closet.destroy()
            shell.stop()
            interaction.destroy()
            page.destroy()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('小屋三维视图：完整无人简模、真实眼点、环顾与回退 OK')


if __name__ == '__main__':
    run()
