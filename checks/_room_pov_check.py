"""三维视图：真实小屋服务与浏览器环顾、行走和寻路，使用独立存档，不调用生图。"""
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
from comm.comm_visuals import compute_viewer_pov, live_room_scene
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
                 switches=[dict(x=.2, y=.5, z=.7, level=3)])
    lit = live_room_scene(dict(view, _visual=extra), user, [], 'night', 'off')
    assert {'d0', 'bulb0:3'} <= {p['key'] for p in lit['parts']}
    day = live_room_scene(view, user, [], 'day', 'off')
    assert 'guest' not in json.dumps(lit) and lit['parts'][0]['colors'] != day['parts'][0]['colors']
    # 用真实座位动作验证：生图草稿选择躺姿不应把实际坐姿改成躺姿。
    bed = next(item for item in room['layout']['items'] if item['kind'] == 'bed')
    assert store.object_action(rid, 'user', dict(action='walk_sit', furniture_id=bed['id'],
                               slot_id='seat', posture='sit'), management=True, new_turn=True)['ok']
    page._snapshot_view = (rid, store.position_of('user'), 'lie:down')
    seated = page._handle_web_action(request)['scene']
    assert math.isclose(seated['eye'][2], 1.17)
    with patch('comm.comm_visuals._scene_parts', side_effect=AssertionError('状态同步不应重建环境')):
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
        page = RoomPage(None, None, os.path.join(root, 'web'))
        shell = UnifiedWebShellServer(nav_modes={'room': 'wide'})
        try:
            # 房间中央向右的直线路径上放一名同室者：画面看不到人，脚点和寻路仍必须绕开。
            store = page.store
            guest = 'guest.txt'
            store.sync_personas([(guest, '临时同伴')])
            store.occupants[guest] = store.current_room_id()
            store.positions[guest] = '房间中央'
            store.actor_poses[guest] = dict(xy=[.67, .56], facing=[1, 0], label='房间中央',
                                           room_id=store.current_room_id())
            url = page._web_server.start()
            shell.register_page('room', '小屋', url=url)
            subprocess.run(['node', str(Path(__file__).with_suffix('.js')), url, shell.start()],
                           cwd=ROOT, env=env, timeout=90, check=True)
            assert shell.get_state()['nav_modes'] == {'room': 'wide'}
        finally:
            shell.stop()
            page.destroy()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('小屋三维视图：完整无人简模、真实眼点、环顾与回退 OK')


if __name__ == '__main__':
    run()
