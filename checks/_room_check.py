# -*- coding: utf-8 -*-
"""情景房间系统自检：房间导航、分人设房间、互动、AI 建房、NPC 行为与 RoomPage 渲染。"""

import json
import os
import random
import sys
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import comm as comm_mod
from comm.comm_room import (
    ATTENTION_ENTER,
    ATTENTION_HALF_MIN,
    ATTENTION_LEAVE,
    ATTENTION_WAKE,
    RoomStore,
    auto_step_plan,
    build_actor_turn_prompt,
    display_width,
    execute_room_tool,
    normalize_room,
    parse_actor_reply,
    parse_generated_room,
    part_allowed,
    persona_room_id,
    phone_room_status_note,
    position_interactions_for,
    render_room_map,
    summon_targets,
)
from comm.comm_wardrobe import normalize_items, visible_items
from comm.comm_clothing_design import design_relationship_clothing
from pages.room_page import RoomPage
from app.app_window import WindowMixin


def check_room_navigation():
    from types import SimpleNamespace
    for current_page, in_room in (("timer", False), ("room", True)):
        shown = []
        app = SimpleNamespace(
            current_page=current_page,
            _comm_in_room=in_room,
            root=None,
            sync=SimpleNamespace(my_id="test"),
            contract=SimpleNamespace(fog_switch=lambda *_args: None, fog=lambda: None),
            _show_page=shown.append,
        )
        WindowMixin.show_page(app, "comm")
        assert shown == ["comm"], "沟通入口应尊重用户选择，不强制切入小屋"


def check_dressing_transactions():
    """仅在临时目录验证场景换装，管理操作仍可跨房间。"""
    from copy import deepcopy
    from pathlib import Path
    from concurrent.futures import ThreadPoolExecutor
    home, me, other = 'my_home', 'user', 'Claudia.txt'
    coat, daily = 'user_knight_coat', 'preset_knight_daily'

    def setup(tmp):
        s = RoomStore(tmp)
        s.sync_personas([(other, 'Claudia')])
        s.occupants[other] = home
        s.positions[other] = s.position_of(me)
        return s

    def state(s):
        return deepcopy({k: v for k, v in vars(s).items() if isinstance(v, (dict, list, int))})

    with tempfile.TemporaryDirectory() as tmp:
        s = setup(tmp)
        # T01：取出、交给对方保管、换装失败、归还后重试、重载。
        assert not s.change_clothing(home, me, me, coat, 'take')
        assert not s.change_clothing(home, me, other, coat, 'give')
        s.reset_turn_hands(me)
        before = state(s)
        assert s.change_clothing(home, me, me, coat, 'wear')
        assert s.apply_wardrobe_outfit(home, me, daily), 'T01: 配装抢走别人保管的衣物'
        assert state(s) == before
        assert not s.change_clothing(home, other, me, coat, 'give')
        assert not s.apply_wardrobe_outfit(home, me, daily)
        again = RoomStore(tmp)
        assert set(again.clothing_locations) == set(s.clothing_locations)
        assert again.clothing_location(coat) == {'state': 'worn', 'owner': me}
        assert sum(x['id'] == coat for x in again.outfit_of(me)['body']) == 1

    with tempfile.TemporaryDirectory() as tmp:
        s = setup(tmp)
        # T03：精确三件互换，先释放空间再放入旧衣。
        swap = dict(zip(('user_forest_cardigan', 'user_forest_shirt', 'user_forest_shoes'),
                        (coat, 'user_knight_shirt', 'user_brown_leather_shoes')))
        catalog = s.clothing_catalog()
        desired = {p: [catalog[swap.get(x['id'], x['id'])] for x in entries]
                   for p, entries in s.outfit_of(me).items()}
        wardrobe = s.rooms[home]['wardrobe']
        wardrobe['outfits'][me].append({'id': 'three', 'name': '交换', 'outfit': desired})
        wardrobe['capacity'] = len({x.get('pair') or x['id'] for x in wardrobe['items']})
        assert not s.apply_wardrobe_outfit(home, me, 'three')
        assert all(s.clothing_locations[k]['state'] == 'wardrobe' for k in swap), 'T03: 未归柜'
        assert not s.dropped_clothes_at(home)
        # T04：主动放下才有摆放记录。
        s.reset_turn_hands(me)
        assert not s.change_clothing(home, me, me, coat, 'remove')
        assert s.clothing_location(coat) == {'state': 'carried', 'owner': me}
        assert s.clothing_action(home, me, dict(action='place', item_id=coat))['code'] == 'HANDS_BUSY'
        assert s.clothing_action(home, me, dict(action='place', item_id=coat), new_turn=True)['ok']
        assert [x['id'] for x in s.dropped_clothes_at(home)] == [coat]

    with tempfile.TemporaryDirectory() as tmp:
        s = setup(tmp)
        # T05：主动牵手和待发动作均不可抢占。
        s.hold_hand(me, 'left', other)
        assert s.holding_of(me, 'left') == other
        s.pending[me] = [{'hand': 'right'}]
        before = state(s)
        assert s.apply_wardrobe_outfit(home, me, daily), 'T05: 手部占用时仍能换装'
        assert s.change_clothing(home, me, me, coat, 'wear', 'left')
        assert state(s) == before

    with tempfile.TemporaryDirectory() as tmp:
        s = setup(tmp)
        # T06：柜容量差一件，以及写盘失败，原档与内存均保持原样。
        w = s.rooms[home]['wardrobe']
        w['capacity'] = len({x.get('pair') or x['id'] for x in w['items']})
        before = state(s)
        assert s.change_at_wardrobe(home, me, me, 'user_forest_cardigan'), 'T06: 满柜未拒绝'
        assert state(s) == before
        w.pop('capacity')
        s.save()
        before, disk = state(s), Path(s.path).read_bytes()
        add = RoomStore._add_items_to_wardrobe
        with patch.object(RoomStore, '_add_items_to_wardrobe', lambda draft, rid, items: add(draft, rid, items[:-1])):
            result = s.clothing_action(home, me, dict(action='apply_outfit', preset_id=daily))
            assert result['code'] == 'NO_DESTINATION'
        assert state(s) == before and Path(s.path).read_bytes() == disk
        with patch('comm.comm_room.os.replace', side_effect=OSError('模拟写入失败')):
            assert s.apply_wardrobe_outfit(home, me, daily)
        assert state(s) == before and Path(s.path).read_bytes() == disk


    with tempfile.TemporaryDirectory() as tmp:
        # T02：同一件衣物，管理可跨房间，场景不可跨房间。
        s = setup(tmp)
        closet = persona_room_id(other)
        s.rooms[closet]['keys'] = [me]
        assert not s.change_clothing(home, me, me, coat, 'take')
        assert not s.change_clothing(home, me, me, coat, 'store', wardrobe_room_id=closet)
        s.reset_turn_hands(me)
        assert s.apply_wardrobe_outfit(home, me, daily)
        assert s.change_clothing(home, me, me, coat, 'wear')
        take = dict(action='take', wardrobe_room_id=closet, item_id=coat, management=True)
        assert not s.clothing_action(home, me, take)['ok']
        for field in ('clothing', 'wardrobe'):
            outcome = execute_room_tool(s, me, '我', {field: take}, {me: '我', other: 'Claudia'})
            assert any('失败' in msg for msg in outcome['results']), outcome
            assert s.clothing_locations[coat]['room_id'] == closet
        s.rooms[closet]['keys'] = []
        assert not s.clothing_action(home, me, take, management=True)['ok']
        s.rooms[closet]['keys'] = [me]
        assert s.clothing_action(home, me, take, management=True)['ok']

    with tempfile.TemporaryDirectory() as tmp:
        # T10：重放、重载、过期和竞争。
        s = setup(tmp)
        req = dict(action='apply_outfit', preset_id=daily, request_id='test', expected_revision=s.action_revision)
        before = state(s)
        assert s.clothing_action(home, me, req, preview=True)['ok'] and state(s) == before
        first = s.clothing_action(home, me, req)
        assert first['ok'] and s.clothing_action(home, me, req) == first
        assert RoomStore(tmp).clothing_action(home, me, req) == first
        assert s.clothing_action(home, me, dict(req, request_id='new'))['code'] == 'STALE_STATE'
        s.reset_turn_hands(me)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda a: s.clothing_action(home, a, dict(action='take', item_id='user_nav_watch')), (me, other)))
        assert sum(r['ok'] for r in results) == 1
        s.reset_turn_hands(me)
        s.reset_turn_hands(other)
        stale = RoomStore(tmp)
        req = dict(action='take', item_id='user_nav_glasses')
        assert s.clothing_action(home, me, req)['ok']
        assert stale.clothing_action(home, other, req)['code'] == 'STALE_STATE'
        assert RoomStore(tmp).clothing_location('user_nav_glasses')['owner'] == me

    with tempfile.TemporaryDirectory() as tmp:
        # T11：拒绝、缺少授权、确认期间离开。
        s = setup(tmp)
        req = dict(action='wear', target_id=other, item_id=coat, consent=True)
        before = state(s)
        assert s.clothing_action(home, me, req)['code'] == 'CONSENT_REQUIRED'
        assert s.clothing_action(home, me, req, confirm=lambda *_: False)['code'] == 'CONSENT_DECLINED'
        assert state(s) == before

        def leave(*_):
            s.positions[other] = '门口'
            return True

        assert not s.clothing_action(home, me, req, confirm=leave)['ok']
        before['positions'][other] = '门口'
        assert state(s) == before


def check_dressing_layers():
    from comm.comm_wardrobe import visible_item_ids, outfit_coverage_error
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        s.sync_personas([])
        me, home = 'user', 'my_home'
        coat, shirt = 'user_knight_coat', 'user_nav_shirt'

        def act(action, key, **kwargs):
            return s.clothing_action(home, me, dict(action=action, item_id=key, **kwargs), new_turn=True)

        # T12：重复点击不占手、不改日志和版本。缺件须提示，不能用归一化补发。
        version = s.action_revision
        assert not s.apply_wardrobe_outfit(home, me, 'preset_default')
        assert version == s.action_revision
        preset = s.rooms[home]['wardrobe']['outfits'][me][0]
        preset['outfit']['body'].append({'id': 'missing_test'})
        assert '缺少' in s.apply_wardrobe_outfit(home, me, preset['id'])
        preset['outfit']['body'].pop()
        assert s.action_revision == version
        # T07：敞开外套仍挡住袖子，换衬衫需要两只手，不能挤掉外套。
        assert act('wear', coat)['ok']
        assert act('open', coat)['ok']
        s.set_hand_bound(me, 'left', True)
        assert act('wear', shirt)['code'] == 'HANDS_BUSY'
        s.set_hand_bound(me, 'left', False)
        result = act('wear', shirt)
        assert result['ok'], result
        body = s.outfit_of(me)['body']
        assert body[-1]['id'] == coat and body[-1]['closure'] == 'open'
        assert [x['id'] for x in body].index(shirt) < len(body) - 1
        assert s.clothing_location('user_forest_shirt')['state'] == 'carried'
        # T08：附着在衬衫上的胸针不是恒定可见，开合与基础遮盖无关。
        pin = dict(id='test_pin', name='胸针', part='body', coverage='N', pair='',
                   wear_spec=dict(slot='pin', layer=11, host=shirt, regions=['torso']))
        s.clothing_locations['test_pin'] = dict(state='carried', owner=me, item=pin)
        assert act('wear', 'test_pin')['ok']
        assert act('close', coat)['ok']
        assert not {shirt, 'test_pin'} & visible_item_ids(s.outfit_of(me))
        assert not outfit_coverage_error(s.outfit_of(me))
        assert act('open', coat)['ok']
        s = RoomStore(tmp)
        assert {shirt, 'test_pin'} <= visible_item_ids(s.outfit_of(me))
        assert any(x.get('partial') and x['id'] == shirt for x in visible_items(s.outfit_of(me))['body'])
        assert not outfit_coverage_error(s.outfit_of(me))
        # T09：鞋袜分槽；残缺连体组不可操作。
        assert act('wear', 'user_white_socks')['ok']
        feet = [x['id'] for x in s.outfit_of(me)['feet']]
        assert feet.index('user_white_socks') < feet.index('user_forest_shoes')
        assert 'user_forest_socks' not in feet
        broken = dict(id='broken_item', name='连体上部', part='body', coverage='N', pair='broken')
        s.clothing_locations['broken_item'] = dict(state='carried', owner=me, item=broken)
        version = s.action_revision
        assert act('wear', 'broken_item')['code'] == 'PAIR_INCOMPLETE'
        assert version == s.action_revision
        cycle = dict(pin, id='cycle', wear_spec=dict(slot='cycle', layer=15, regions=['torso'], host='cycle'))
        s.clothing_locations['cycle'] = dict(state='carried', owner=me, item=cycle)
        assert act('wear', 'cycle')['code'] == 'LAYER_BLOCKED'
        hands_before = json.dumps(s.hands, sort_keys=True)
        assert not act('modifier', 'missing', operation='add', modifier='袖口微皱')['ok']
        assert not act('coverage', shirt, coverage='bad')['ok']
        assert json.dumps(s.hands, sort_keys=True) == hands_before and s.action_revision == version


def check_room_migration():
    """T13：从无版本、仅有旧掉落索引的副本升级，不能动原档或发新奖励。"""
    from pathlib import Path
    from copy import deepcopy
    from comm.room_migration import migrate, SCHEMA, restore_backup
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        s.sync_personas([('Claudia.txt', 'Claudia')])
        key = 'user_forest_cardigan'
        assert not s.change_clothing('my_home', 'user', 'user', key, 'remove')
        assert not s.change_clothing('my_home', 'user', 'user', key, 'place')
        path = Path(s.path)
        old = json.loads(path.read_bytes())
        old.pop('schema_version', None)
        old.pop('placed_items')
        old['clothing_locations'].pop(key)
        room = old['rooms']['my_home']
        for n in (1, 2):
            token = f'[桌{n}]'
            room['ascii_map'].append(token)
            room['facilities'].append(dict(token=token, label='同名桌', action='position'))
            room['layout']['items'].append(dict(id=f'desk{n}', token=token, label='同名桌', kind='table'))
        original = json.dumps(old, ensure_ascii=False).encode('utf8')
        path.write_bytes(original)
        candidate, report = migrate(old)
        assert not report['conflicts'], report
        assert report['instances'] == len(s.clothing_locations) and report['pairs'] > 0
        assert candidate == migrate(candidate)[0] and 'schema_version' not in old
        assert path.read_bytes() == original
        loaded = RoomStore(tmp)
        assert path.read_bytes() == original
        assert loaded.clothing_location(key) == s.clothing_location(key)
        assert loaded.clothing_events == s.clothing_events
        intent = dict(action='pickup', item_id=key)
        path.write_bytes(original + b' ')
        assert loaded.clothing_action('my_home', 'user', intent)['code'] == 'SAVE_FAILED'
        assert path.read_bytes() == original + b' '
        path.write_bytes(original)
        with patch('comm.comm_room.os.replace', side_effect=OSError('模拟首次升级失败')):
            assert loaded.clothing_action('my_home', 'user', intent)['code'] == 'SAVE_FAILED'
        assert path.read_bytes() == original and loaded.clothing_location(key)['state'] == 'dropped'
        loaded.save()
        first = json.loads(path.read_bytes())
        assert first['schema_version'] == SCHEMA
        backup = Path(str(path) + '.pre-v2.bak')
        assert backup.read_bytes() == original
        again = RoomStore(tmp)
        again.save()
        second = json.loads(path.read_bytes())
        for field in ('clothing_locations', 'outfits', 'clothing_events', 'placed_items'):
            assert first[field] == second[field], field
        assert second['rooms']['my_home']['wardrobe']['outfits'] == room['wardrobe']['outfits']
        assert {'desk1', 'desk2'} <= {x['id'] for x in again.rooms['my_home']['layout']['items']}
        assert backup.read_bytes() == original
        saved = path.read_bytes()
        exported = restore_backup(path, backup)
        assert path.read_bytes() == original and exported.read_bytes() == saved
        short = deepcopy(old)
        daily = short['rooms']['my_home']['wardrobe']['outfits']['user'][0]
        daily['outfit'] = {p: [x['id'] for x in layer] for p, layer in daily['outfit'].items()}
        path.write_text(json.dumps(short), encoding='utf8')
        compact = RoomStore(tmp)
        assert not compact.migration_report['conflicts']
        assert compact.wardrobe_outfits('my_home', 'user')[0]['usable']
        bad = deepcopy(old)
        bad['clothing_locations']['user_knight_coat']['room_id'] = 'missing_room'
        bad['outfits']['user']['body'].append(deepcopy(bad['outfits']['user']['body'][0]))
        bad['clothing_locations']['user_nav_pants']['item']['pair'] = 'incomplete'
        path.write_text(json.dumps(bad), encoding='utf8')
        before = path.read_bytes()
        blocked = RoomStore(tmp)
        assert not blocked.sync_personas([('New.txt', '新角色')])
        page = object.__new__(RoomPage)
        page.store, page.comm = blocked, MagicMock()
        page._web_server = None
        page.refresh = page._sync_portrait_sidebar = MagicMock()
        page._schedule_auto_tick = MagicMock()
        with patch('pages.room_page.toast.warn'):
            page.show()
        assert not page._schedule_auto_tick.called
        assert {'user_knight_coat', 'user_nav_pants', 'user_underwear_top'} <= set(blocked.migration_report['conflicts'])
        assert not blocked.clothing_action('my_home', 'user', dict(action='wear', item_id='user_knight_coat'))['ok']
        assert path.read_bytes() == before


def check_room_objects():
    """T14–T16：家具操作点、物品、座位与递交，全部使用临时房间。"""
    from copy import deepcopy
    from comm.room_objects import point, seat_point
    with tempfile.TemporaryDirectory() as tmp:
        store = RoomStore(tmp)
        me, other, third = 'user', 'Claudia.txt', 'Gemina.txt'
        store.sync_personas([(other, 'Claudia'), (third, 'Gemina')])
        desk = dict(id='vanity', kind='custom', token='[梳妆台]', x=.3, y=.4, w=.25, h=.15,
                    space=dict(geometry='table'), capabilities=['support', 'contain', 'switch', 'unknown'],
                    slots=[dict(id='top', type='support', anchor=[.2, .4], capacity=1),
                           dict(id='drawer', type='contain', capacity=1), dict(id='lamp', type='switch')])
        sofa = dict(id='sofa', kind='custom', token='[沙发]', x=.7, y=.7, w=.3, h=.2,
                    space=dict(geometry='seat', capacity=2), capabilities=['seat'])
        room = store.add_room(dict(id='objects_test', name='物品测试', ascii_map=['[梳妆台]  [沙发]  [门]'],
                                   facilities=[dict(token=x['token'], label=x['token'][1:-1], action='position')
                                               for x in (desk, sofa)], layout=dict(items=[desk, sofa])))
        rid = room['id']
        for a in (me, other, third):
            assert not store.enter_room(a, rid, force=True)
            store.move_position(a, '梳妆台')

        def act(action, key='', actor=me, **fields):
            return store.object_action(rid, actor, dict(action=action, item_id=key, **fields))

        def furniture(fid):
            return next(x for x in store.rooms[rid]['layout']['items'] if x['id'] == fid)

        assert 'unknown' not in furniture('vanity')['capabilities']
        from comm.comm_room import normalize_layout
        from comm.room_standee import guide_spec
        from comm.comm_visuals import standee_pose
        revised = normalize_layout(dict(items=[dict(token='[沙发]', rot=90, wall='')]), store.rooms[rid])
        rotated = next(x for x in revised['items'] if x['id'] == 'sofa')
        assert rotated['slots'] == furniture('sofa')['slots']
        assert standee_pose(rotated, 'sofa') == 'sit'
        for wall, direction in (('', (-1, 0)), ('west', (1, 0))):
            model = dict(rotated, wall=wall, w=.38, h=.12)
            assert guide_spec(store, me, model, 'sit')['facing'] == direction
            for slot in model['slots']:
                x, y = point(model, slot['id'])
                assert abs(x-model['x']) <= .19 and abs(y-model['y']) <= .06
        for key in ('book1', 'book2', 'box', 'crate'):
            obj = dict(id=key, template='book', name='同名书', owner=me, location=dict(state='carried', holder=me))
            if key in ('box', 'crate'):
                obj.update(template='box', name='箱子', capacity=3, hands=2)
            store.objects[key] = obj
        top = dict(furniture_id='vanity', slot_id='top')
        assert act('put', 'book1', **top)['ok']
        assert act('put', 'book2', **top)['code'] == 'NO_DESTINATION'
        assert act('put', 'book2', furniture_id='vanity', slot_id='drawer')['ok']
        assert act('switch', furniture_id='vanity', slot_id='lamp')['ok']
        previous = point(furniture('vanity'), 'top')
        moved = deepcopy(store.rooms[rid])
        moved['layout_supplied'] = True
        next(x for x in moved['layout']['items'] if x['id'] == 'vanity').update(x=.6, rot=90)
        assert store.renovate_room(rid, moved)
        store = RoomStore(tmp)
        assert point(furniture('vanity'), 'top') != previous
        assert store.objects['book1']['location'] == dict(state='supported', room_id=rid, **top)
        assert store.objects['book2']['location']['slot_id'] == 'drawer'
        assert store.switches[rid]['vanity']['lamp'] is True
        plain = dict(store.rooms[rid], layout_supplied=False)
        assert store.renovate_room(rid, plain)
        assert point(furniture('vanity'), 'top') is not None
        assert not store.delete_room(rid)
        assert store.renovate_room(rid, dict(name='空房', ascii_map=['[门]'], layout_supplied=True)) is None
        for a in (me, other, third):
            store.move_position(a, '沙发')
        assert act('sit', furniture_id='sofa')['ok']
        assert act('sit', actor=other, furniture_id='sofa')['ok']
        assert seat_point(store, me) != seat_point(store, other)
        from comm.comm_snapshot import visual_room, build_snapshot_plan, build_standee_prompt
        from comm.comm_visuals import actor_positions, placed_geometry
        snapshot = visual_room(store, store.rooms[rid])
        points = actor_positions(snapshot, {a: '沙发' for a in (me, other, third)})
        for actor in (me, other):
            assert points[actor][:2] == seat_point(store, actor)
        assert points[third][2] == 'standing'
        from comm.room_guides import spatial_refs
        from comm.room_standee import render_guide
        from comm.room_alignment import align_offset
        from comm.comm_visuals import remove_standee_background
        local_views = []
        for who in (me,other,third):
            spec = guide_spec(store,who,furniture('sofa'),standee_pose(furniture('sofa'),points[who][2]),
                              point=points[who],items=snapshot['layout']['items'])
            assert spec['anchor'][:2] == points[who][:2]
            local = spatial_refs(spec,snapshot['layout'],'沙发',long_side=192)
            if who==third:
                assert not local and spec['support']=='feet'
            else:
                local_views.append(local[1][0])
            image, cut = remove_standee_background(render_guide(spec,long_side=256),pose=spec['pose'])
            assert cut and align_offset(spec,image,{})['depth_v1']
        assert len(set(local_views))==2
        assert '_visual' not in store.rooms[rid]
        placed = placed_geometry(snapshot, [])
        assert [x['id'] for x in placed] == ['book1']
        assert placed[0]['xy'] == point(furniture('vanity'), 'top')
        assert snapshot['_visual']['switches'][0]['slot'] == 'lamp'
        assert act('sit', actor=third, furniture_id='sofa')['code'] == 'FULL'
        assert not act('take', 'book1')['ok']
        store.move_position(me, '梳妆台')
        assert act('sit', actor=third, furniture_id='sofa')['ok']
        store.move_position(other, '梳妆台')
        assert act('take', 'book1')['ok']
        assert store.hand_state(me, 'right') == 'in_hand'
        assert store.hold_hand(me, 'right', other)
        assert not act('take', 'box')['ok']
        transfer = dict(action='give', item_id='book1', target_id=other)
        assert store.object_action(rid, me, transfer, confirm=lambda *_: False)['code'] == 'CONSENT_DECLINED'
        assert store.objects['book1']['location']['holder'] == me
        assert store.object_action(rid, me, transfer, confirm=lambda *_: True)['ok']
        store = RoomStore(tmp)
        assert store.hand_state(other, 'right') == 'in_hand'
        assert store.objects['book1']['owner'] == me and store.objects['book1']['location']['holder'] == other
        assert act('put', 'box', container_id='box')['code'] == 'CYCLE'
        assert act('put', 'box', container_id='crate')['ok']
        assert act('put', 'crate', container_id='box')['code'] == 'CYCLE'
        assert act('take', 'crate')['ok']
        assert not store.available_hands(me)
        view = build_snapshot_plan(store, {}, light_phase='day', view_mode='down')
        assert view['prompt'].count('双手拿着箱子') + view['prompt'].count('both hands carry 箱子') <= 1
        assert '双手拿着箱子' in build_standee_prompt(store, {}, me)[0]
        holding = guide_spec(store,me,None,'stand')
        assert holding['props']==[(('left','right'),'box')] and not holding['books']
        assert render_guide(holding,long_side=192)!=render_guide(dict(holding,props=[]),long_side=192)
        recipient = guide_spec(store,other,None,'stand')
        assert recipient['books']=={'right':False} and not recipient['props']
        assert act('carry', 'crate')['ok'] and len(store.available_hands(me)) == 2
        assert not store.enter_room(third, 'lounge', force=True)
        assert third not in store.seats and seat_point(store, third) is None
        assert not RoomStore(tmp).seats


def check_room_p4():
    """P4：仅在临时档验证确认、取消、重载；同名物品不共享进度。"""
    from comm.room_objects import menu, seat_point
    from comm.room_actor_actions import options, object_intent
    from comm.comm_snapshot import visual_room
    from copy import deepcopy
    with tempfile.TemporaryDirectory() as tmp:
        me, other, rid = 'user', 'Claudia.txt', 'my_home'
        s = RoomStore(tmp)
        s.sync_personas([(other, 'Claudia')])
        s.enter_room(other, rid, force=True)
        s.move_position(me, '书架')
        s.move_position(other, '书架')

        def act(action, key='', actor=me, *, preview=False, confirm=None, **fields):
            return s.object_action(rid, actor, dict(action=action, item_id=key, **fields), management=actor == me,
                                   preview=preview, confirm=confirm)

        def create(kind, name, **fields):
            return act('create', template=kind, name=name, **fields)['changes']['item_id']

        def view(actor=me):
            return menu(s, actor, rid, {me:'我', other:'Claudia'})

        def item(key, actor=me):
            return next(x for x in view(actor)['items'] if x['id'] == key)

        def reload():
            nonlocal s
            s = RoomStore(tmp)

        def snapshot():
            return deepcopy((s.objects, s.gift_records, s.reading_plans, s.seats, s.logs, s.action_revision))

        # 取消、拒绝和失效的赠送不产生记录；普通递交仍只是借用。
        book = create('book', '月亮', pages=42)
        twin = create('book', '月亮')
        from pages.room_page import _scene_objects
        from comm.room_world import snapshot as scene_snapshot
        def scene_items():
            rows = _scene_objects(s, rid, scene_snapshot(s, s.current_room()))
            assert all(set(row) <= {'id','kind','actor','hands','fixture','slot'} for row in rows)
            return {row['id']:row for row in rows}
        assert not scene_items()[twin]['hands']
        assert act('take', book)['ok']
        assert scene_items()[book]['hands'] and not scene_items()[twin]['hands']
        before = snapshot()
        assert act('gift', book, target_id=other)['code'] == 'CONSENT_REQUIRED'
        assert act('gift', book, target_id=other, confirm=lambda *_: False)['code'] == 'CONSENT_DECLINED'
        assert act('gift', book, target_id=other, expected_revision=-1)['code'] == 'STALE_STATE'
        reload()
        assert snapshot() == before
        assert act('give', book, target_id=other, confirm=lambda *_: True)['ok']
        assert scene_items()[book]['actor'] == other and scene_items()[twin]['actor'] == me
        assert s.objects[book]['owner'] == me and not s.gift_records
        assert act('gift', book, other, target_id=me, confirm=lambda *_: True)['code'] == 'NOT_OWNER'
        assert act('give', book, other, target_id=me, confirm=lambda *_: True)['ok']
        before = snapshot()
        assert act('read', book, page=12, preview=True)['changes']['page'] == 12
        reload()
        assert snapshot() == before
        for invalid in (0, -2, True, 2.5, '1.1', 43):
            assert act('read', book, page=invalid)['code'] == 'INVALID_NUMBER'
        assert act('read', book, page='12')['ok']
        reload()
        assert item(book)['page'] == 12 and item(twin)['page'] == 0
        def send():
            return act('gift', book, target_id=other, request_id='gift-1', confirm=lambda *_: True)
        receipt = send()
        reload()
        assert receipt['ok'] and send() == receipt and len(s.gift_records) == 1
        assert view()['gifts'][0]['item_id'] == book and s.objects[book]['owner'] == other
        assert item(book, other)['page'] == 0
        assert act('read', book, other, page=4)['ok']
        reload()
        assert s.objects[book]['bookmarks'] == {me:12, other:4}
        assert act('read', book, page=3)['code'] == 'ITEM_UNREACHABLE'
        candidates = json.loads(options(s, other, rid, {}))['actions']
        read = next(x for x in candidates if x['action'] == 'read')
        assert object_intent(read)['page'] == '5'
        assert act('carry', book, other)['ok']

        # 已取书后跨回合继续；取消、座位被抢以及失败回滚都不丢书、不瞬移。
        seat, slot = next((f, x) for f in view()['furniture'] for x in f['slots']
                          if x['type'] == 'seat' and f['label'] != '书架')
        dest = dict(furniture_id=seat['id'], slot_id=slot['id'])
        assert act('drop', twin)['ok']
        assert act('take_seat', twin, **dest)['ok']
        reload()
        assert view()['plan']['item_id'] == twin and s.objects[twin]['location']['state'] == 'in_hand'
        assert act('cancel_seat', twin, other)['code'] == 'NO_PLAN'
        assert act('cancel_seat', twin)['ok']
        reload()
        assert not view()['plan'] and not seat_point(s, me) and item(twin)['state'] == 'in_hand'
        assert act('take_seat', twin, **dest)['ok']
        s.move_position(other, seat['label'])
        assert act('sit', actor=other, **dest)['ok']
        assert act('finish_seat', twin)['code'] == 'FULL'
        reload()
        assert s.position_of(me) == '书架' and not view()['plan']['available']
        assert act('stand', actor=other)['ok'] and view()['plan']['available']
        assert act('finish_seat', twin)['ok']
        reload()
        assert seat_point(s, me) and not view()['plan'] and item(twin)['state'] == 'in_hand'
        assert act('carry', twin)['ok']
        box = create('box', '木盒')
        assert act('put', twin, container_id=box)['ok']
        assert not item(box)['giftable']
        assert act('gift', box, target_id=other, confirm=lambda *_: True)['code'] == 'NOT_EMPTY'
        assert act('take', twin)['ok'] and act('carry', twin)['ok']

        # 消耗仅限本人所有；预览不扣次数，末份释放手，重放不多扣。
        assert act('create', template='consumable', name='茶', uses=0)['code'] == 'INVALID_NUMBER'
        tea = create('consumable', '茶', uses=2)
        assert act('take', tea)['ok']
        assert act('consume', twin)['code'] == 'INVALID_ITEM'
        assert act('give', tea, target_id=other, confirm=lambda *_: True)['ok']
        assert act('consume', tea, other)['code'] == 'NOT_OWNER'
        assert act('give', tea, other, target_id=me, confirm=lambda *_: True)['ok']
        before = snapshot()
        assert act('consume', tea, preview=True)['changes']['remaining'] == 1
        with patch.object(RoomStore, 'save', side_effect=OSError('写入失败')):
            assert act('consume', tea)['code'] == 'SAVE_FAILED'
        reload()
        assert snapshot() == before
        first = act('consume', tea, request_id='sip')
        reload()
        assert first['ok'] and act('consume', tea, request_id='sip') == first and item(tea)['remaining'] == 1
        last = act('consume', tea, request_id='last')
        reload()
        assert last['ok'] and act('consume', tea, request_id='last') == last
        assert tea not in s.objects and len(s.available_hands(me)) == 2
        assert me not in visual_room(s, s.rooms[rid])['_visual']['held']
        assert act('consume', tea)['code'] == 'ITEM_UNREACHABLE'


def check_room_interactions():
    """从取书到赠送、换装和起身，地图、第一人称与立牌使用同一状态。"""
    from copy import deepcopy
    from comm.room_objects import menu, seat_point
    from comm.comm_snapshot import visual_room, visual_actor_key, build_snapshot_plan, build_standee_prompt
    from comm.comm_visuals import actor_positions, room_layout_digest, room_poses, compute_viewer_pov
    from comm.room_standee import guide_spec, render_guide
    from comm.room_actor_actions import execute, object_intent
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        me, npc, rid = 'user', 'Claudia.txt', 'my_home'
        names = {me: '我', npc: 'Claudia'}
        s.sync_personas([(npc, 'Claudia')])
        s.enter_room(npc, rid, force=True)
        s.move_position(me, '书架')
        s.move_position(npc, '椅子')
        chair = next(f for f in menu(s, me, rid, names)['furniture'] if f['label'] == '椅子')
        seat = dict(furniture_id=chair['id'], slot_id=chair['slots'][0]['id'])
        book = s.object_action(rid, me, dict(action='create', template='book', name='旅行札记', pages=50),
                               management=True)['changes']['item_id']

        def act(action, **fields):
            return s.object_action(rid, me, dict(action=action, item_id=book, **fields), new_turn=True)

        def npc_act(action, **fields):
            return execute(s, rid, npc, 'object_action', object_intent(dict(action=action, item_id=book, **fields)))

        def room():
            return visual_room(s, s.current_room())

        def frame():
            plan = build_snapshot_plan(s, names, light_phase='day', view_mode='sit:down', aspect_ratio='4:3')
            return (visual_actor_key(room(), me, s.visible_outfit(me)), plan['signature'],
                    render_guide(guide_spec(s, me, chair, 'sit'), long_side=192))

        def dress():
            return s.clothing_action(rid, me, dict(action='apply_outfit', preset_id='preset_knight_daily'),
                                     management=True, new_turn=True)

        assert act('take_seat', **seat)['ok'] and act('finish_seat')['ok']
        assert seat_point(s, me) and not room_poses(room(), '椅子', actor=npc)
        closed = frame()
        assert act('read', page=12)['ok']
        opened = frame()
        from comm.room_references import scene_references, standee_references
        from comm.comm_visuals import _decode_png_rgba
        from comm.room_perspective import render_perspective
        from comm.room_guides import spatial_refs
        plan = build_snapshot_plan(s,names,light_phase='day',view_mode='sit:down',aspect_ratio='4:3')
        assert plan['depth_needed'] and any(p.key.endswith('Object') for p in plan['perspective'][1])
        image = render_perspective(plan['perspective'],'day','off')
        refs = scene_references(plan,image,[(opened[2],'Character: 画外'),(image,'Background / Room environment')])
        assert len(refs)==2 and refs[0][0]==image and 'DEPTH ONLY' in refs[1][1]
        depth = _decode_png_rgba(refs[1][0])
        assert depth.shape==(324,432,4) and depth[:,:,0].max()>depth[:,:,0].min()
        spec = guide_spec(s,me,chair,'sit',items=room()['layout']['items'])
        local = spatial_refs(spec,room()['layout'],'椅子',long_side=192)
        assert len(local)==2 and True in spec['books'].values()
        assert [raw for raw,_ in standee_references(spec,opened[2],None,[(image,'Character: test')],
                opened[2],local)] == [opened[2],local[0][0],local[1][0]]
        assert all(a != b for a, b in zip(closed, opened))
        assert act('read', page=13)['ok'] and frame() == opened
        assert '翻开' in build_standee_prompt(s, names, me)[0]
        assert act('close_book')['ok'] and frame() == closed
        s = RoomStore(tmp)
        row = next(x for x in menu(s, me, rid, names)['items'] if x['id'] == book)
        assert row['page'] == 13 and not row['opened']
        assert act('read', page=row['page'])['ok'] and frame() == opened
        assert dress()['code'] == 'HANDS_BUSY' and frame() == opened
        s = RoomStore(tmp)
        assert frame() == opened
        assert s.object_action(rid, me, dict(action='gift', item_id=book, target_id=npc),
                               confirm=lambda *_: True)['ok']
        assert '旅行札记' not in build_standee_prompt(s, names, me)[0]
        assert '翻开' not in build_standee_prompt(s, names, npc)[0]
        assert npc_act('read', page=6)['ok'] and '翻开' in build_standee_prompt(s, names, npc)[0]
        old = s.visible_outfit(me)
        assert dress()['ok'] and s.visible_outfit(me) != old and seat_point(s, me)
        assert act('stand')['ok']
        assert npc_act('sit', **seat)['ok'] and npc_act('stand')['ok']
        s = RoomStore(tmp)
        r = room()
        points = actor_positions(r, {aid:s.position_of(aid) for aid in names})
        assert not room_poses(r, '椅子') and all(p[2] == 'standing' for p in points.values())
        assert compute_viewer_pov(r, '椅子', view_mode='sit:down')['pose'] == 'stand'
        for aid in names:
            assert 'MANDATORY SEATED' not in build_standee_prompt(s, names, aid)[0]
        assert s.objects[book]['bookmarks'] == {me:13, npc:6}
        assert npc_act('close_book')['ok']
        from comm.room_actor_actions import options
        choice = next(a for a in json.loads(options(s, npc, rid, names))['actions'] if a['action'] == 'read')
        assert choice['page'] == 6
        assert npc_act('carry')['ok'] and not room()['_visual']['held']
        assert act('sit', **seat)['ok'] and room_poses(room(), '椅子') == ('sit',)
        assert act('stand')['ok']
        s.move_position(me, '书架')
        s.move_position(me, '椅子')
        assert room_poses(room(), '椅子') == ('sit',)
        changed = deepcopy(room())
        obj = next(x for x in changed['layout']['items'] if x['id'] == chair['id'])
        obj['slots'] = [dict(id='seat', type='seat', anchor=[.3,.5])]
        assert room_layout_digest(room()) != room_layout_digest(changed)


def check_furniture_extensions():
    """旧家具补点、走近、挂放、调节、归架和取茶入座，全程隔离存档。"""
    from copy import deepcopy
    from pathlib import Path
    from comm.room_actor_actions import options, execute, object_intent
    from comm.room_objects import menu, compatible, upgrade_furniture, seat_point
    from comm.room_migration import migrate
    from comm.comm_snapshot import visual_room
    from comm.comm_visuals import room_layout_digest
    from pages.room_web import _ROOM_HTML
    assert 'x.token === (hs.token || hs.id)' in _ROOM_HTML and '打开衣柜' in _ROOM_HTML
    with tempfile.TemporaryDirectory() as tmp:
        me, npc, rid = 'user', 'Claudia.txt', 'my_home'
        s = RoomStore(tmp)
        s.sync_personas([(npc, 'Claudia')])
        s.enter_room(npc, rid, force=True)
        s.save()
        file = Path(s.path)
        data = json.loads(file.read_text('utf8'))
        original = deepcopy(data)
        assert upgrade_furniture(data) and not upgrade_furniture(data)
        assert data['clothing_locations'] == original['clothing_locations']
        from comm.room_migration import apply_furniture_request, FURNITURE_REQUEST
        marker = file.with_name(FURNITURE_REQUEST)
        assert not apply_furniture_request(file)
        marker.write_bytes(b'add-missing-furniture-slots-v1\n')
        s.move_position(me, '衣柜')
        current = file.read_bytes()
        with patch('comm.room_migration.os.replace', side_effect=OSError('模拟失败')):
            try:
                apply_furniture_request(file)
            except OSError:
                pass
            assert file.read_bytes() == current and marker.exists()
        assert apply_furniture_request(file) and not marker.exists()
        assert not apply_furniture_request(file)
        assert file.with_name(file.name+'.before-furniture-v1.bak').read_bytes() == current
        s = RoomStore(tmp)
        assert s.position_of(me) == '衣柜'

        def view():
            return menu(s, me, rid, {})

        def args(kind, typ):
            return next(dict(furniture_id=f['id'], slot_id=x['id']) for f in view()['furniture']
                        for x in f['slots'] if f['kind'] == kind and x['type'] == typ)

        def act(action, key='', **fields):
            return s.object_action(rid, me, dict(action=action, item_id=key, **fields), new_turn=True, management=True)

        def add(kind):
            return act('create', name='测试'+kind, template=kind)['changes']['item_id']

        def move(kind):
            s.move_position(me, next(f['label'] for f in view()['furniture'] if f['kind'] == kind))

        hook = args('wardrobe', 'hang')
        move('wardrobe')
        assert not s.apply_wardrobe_outfit(rid, me, 'preset_knight_daily')
        coat = 'user_knight_coat'
        def wear(action, **kw):
            return s.clothing_action(rid, me, dict(action=action, item_id=coat, **hook), new_turn=True, **kw)
        assert wear('hang', preview=True)['ok'] and s.clothing_locations[coat]['state'] == 'worn'
        assert wear('hang')['ok']
        s = RoomStore(tmp)
        assert s.clothing_locations[coat]['state'] == 'hung' and not compatible(s, rid, None)
        assert coat in {x['id'] for x in view()['clothes'] if x['state'] == 'hung'}
        assert coat not in migrate(json.loads(file.read_text('utf8')))[1]['conflicts']
        bag = add('bag')
        assert act('hang_bag', bag, **hook)['ok']
        assert act('hang_bag', add('bag'), **hook)['code'] == 'NO_DESTINATION'
        s = RoomStore(tmp)
        assert len([x for x in visual_room(s, s.current_room())['_visual']['placed'] if x.get('hung')]) == 2
        move('desk')
        assert not wear('unhang')['ok']
        assert not act('take', bag)['ok']
        drawer = args('desk', 'contain')
        book = add('book')
        assert act('put', book, **drawer)['ok']
        from pages.room_page import _scene_objects
        from comm.room_world import snapshot as scene_snapshot
        def shown():
            return {x['id'] for x in _scene_objects(s,rid,scene_snapshot(s,s.current_room()))}
        assert book in shown()
        assert act('close_slot', **drawer)['ok'] and book not in shown()
        s = RoomStore(tmp)
        assert act('take', book)['code'] == 'CLOSED' and book not in str(view()['items'])
        assert act('open_slot', **drawer)['ok'] and act('take', book)['ok']
        lamp = args('desk', 'switch')
        assert act('brightness', level=3, **lamp)['code'] == 'LIGHT_OFF'
        assert act('switch', **lamp)['ok']
        assert act('brightness', level=4, **lamp)['code'] == 'INVALID_NUMBER'
        assert act('brightness', level=3, **lamp)['ok']
        s = RoomStore(tmp)
        assert visual_room(s, s.current_room())['_visual']['switches'][0]['level'] == 3
        shelf = args('bookshelf', 'contain')
        assert act('return_book', book, **shelf)['ok']
        assert s.position_of(me) == '书架' and s.objects[book]['location']['state'] == 'contained'
        assert act('close_slot', **shelf)['ok']
        second = add('book')
        move('wardrobe')
        assert act('return_book', second, **shelf)['code'] == 'CLOSED' and s.position_of(me) == '衣柜'
        assert wear('unhang')['ok'] and s.clothing_locations[coat]['state'] == 'carried'
        assert act('take', bag)['ok'] and act('carry', bag)['ok']
        drink = act('create', name='红茶', template='consumable')['changes']['item_id']
        assert act('take_seat', drink, **args('chair', 'seat'))['ok']
        s = RoomStore(tmp)
        assert act('finish_seat', drink)['ok'] and seat_point(s, me)
        from comm.room_standee import guide_spec,render_guide
        from comm.room_alignment import align_offset
        from comm.comm_visuals import remove_standee_background
        items = s.current_room()['layout']['items']
        chair = next(x for x in items if x['kind']=='chair')
        tea = guide_spec(s,me,chair,'sit',point=(*seat_point(s,me),'chair'),items=items)
        assert len(tea['props'])==1 and tea['props'][0][1]=='cup'
        png,cut = remove_standee_background(render_guide(tea,long_side=320),pose='sit')
        assert cut and align_offset(tea,png,{})['anchor']=='pelvis'
        assert act('consume', drink)['ok']
        assert not guide_spec(s,me,chair,'sit')['props']
        turn = args('chair', 'turn')
        signature = room_layout_digest(s.current_room())
        assert act('turn', **turn)['ok']
        s = RoomStore(tmp)
        assert signature != room_layout_digest(s.current_room()) and seat_point(s, me)
        s.move_position(npc, '椅子')
        assert s.object_action(rid, npc, dict(action='turn', **turn))['code'] == 'OCCUPIED'
        s.move_position(npc, '书桌')
        offered = json.loads(options(s, npc, rid, {}))['actions']
        cmd = next(x for x in offered if x['action'] == 'brightness')
        assert execute(s, rid, npc, 'object_action', object_intent(cmd))['ok']
        s.move_position(npc, '衣柜')
        offered = json.loads(options(s, npc, rid, {}))
        assert any(x['action'] == 'hang' for x in offered['actions'])
        assert all(c['id'] != coat for c in offered['clothes'])


def check_furniture_art():
    """真实合图解码与缓存，付费边界用本地替身验证，绝不调用在线服务。"""
    from copy import deepcopy
    from make_icon import png
    from comm.room_renovation import add_furniture
    from pages import room_furniture as fx
    pixels = b''.join(bytes((33,119,99,255)) if 24<x%128<48+(x//128)*12 and 32<y%128<96
                      else bytes((255,0,255,255)) for y in range(512) for x in range(512))
    image = (png(512,pixels), 'image/png')
    assert not fx._strip(bytes(256*64*4),0)
    with tempfile.TemporaryDirectory() as root, patch('ai_assist.generate_image',return_value=image) as call,             patch('toast.warn') as warn, patch('toast.info'), patch('pages.room_furniture.threading.Thread') as worker:
        page = RoomPage(None,None,root)
        page._build_web_state = lambda: {}
        page._schedule_ui = lambda fn: fn()
        page.refresh = MagicMock()
        ai = SimpleNamespace(task_assign={}, task_profile=lambda _: dict(config_id='img',protocol='openai',
                             base_url='http://localhost',model='mock'))
        jobs = []
        worker.side_effect = lambda target,**kw: SimpleNamespace(start=lambda: jobs.append(target))
        def inspect():
            return page._handle_web_action(dict(type='furniture_art',op='inspect'))
        def submit(info,op='fill',**kw):
            body = dict(info,type='furniture_art',op=op,confirmed=True)
            body.update(kw)
            return page._handle_web_action(body)['ok']
        try:
            room = deepcopy(page.store.current_room())
            page._finish_generate_room(dict(room,id='without_fx'),False,'')
            old = deepcopy(page.store.current_room())
            candidate = add_furniture(old,'加一个琴凳')
            assert fx.state(page,candidate,old)['count']==1
            for action in ('discard_renovation','apply_renovation'):
                page._renovation = old,candidate,dict(id='test',sheets=1)
                assert page._handle_web_action(dict(type=action,id='test',animate=action=='discard_renovation'))['ok']
                assert not page._handle_web_action(dict(type=action,id='test',animate=True))['ok']
            assert not jobs and not call.called
            page.store.rooms['lounge']['layout']['items'].append(dict(kind='table',id='tea'))
            info=inspect()
            assert info['count']==4 and not info['saved']
            assert not submit(info,confirmed=False) and not submit(info,count=0) and not submit(info,ticket='expired')
            page.comm=SimpleNamespace(ai=ai)
            assert not submit(info) and not jobs
            ai.task_assign['image']='img'
            assert submit(info) and inspect()['busy'] and not submit(info) and not submit(info,'clear')
            call.side_effect=[image,(b'bad','image/png')]
            jobs.pop()()
            assert call.call_count==2 and inspect()['saved']==4 and warn.called and not inspect()['busy']
            assert not submit(info)
            call.side_effect=None
            assert submit(inspect())
            jobs.pop()()
            assert call.call_count==5 and inspect()['count']==0 and inspect()['saved']==13
            assert not fx.start(page,room) and not jobs
            path=next(fx._folder(page).glob('*.png'))
            path.write_bytes(path.read_bytes()[:-2])
            assert inspect()['count']==1 and submit(inspect(),'clear') and inspect()['saved']==0
            # 同款移动/旋转不重生；确认装修只处理新增项。
            assert not fx.start(page,room,room) and not jobs
            page.comm=None
            page._finish_generate_room(dict(room,id='another'),False,'')
            base=deepcopy(page.store.current_room())
            changed=add_furniture(base,'加一个琴凳')
            page._renovation=base,changed,dict(id='confirmed',sheets=1)
            page.comm=SimpleNamespace(ai=ai)
            assert page._handle_web_action(dict(type='apply_renovation',id='confirmed',animate=True))['ok']
            jobs.pop()()
            assert call.call_count==6 and inspect()['saved']==1
            assert set(fx.state(page,candidate,old)['ready'])=={candidate['layout']['items'][-1]['id']}
            with patch.object(page,'_actor_name',return_value='我'):
                page._finish_generate_room(dict(room,id='with_fx'),False,'',animate=True)
            jobs.pop()()
            assert call.call_count==9 and fx.state(page,room)['count']==0
        finally:
            page.comm=None
            page.destroy()


def check_room_renovation():
    """增量装修不得重排原设施；视觉复检无权越过预览、空间及占用检查。"""
    from copy import deepcopy
    from comm.room_renovation import add_furniture, apply_preview, changes
    from comm.room_objects import seat_point, menu
    from comm.room_space import map_layout
    from comm.comm_snapshot import visual_room
    from comm.comm_visuals import actor_positions, compute_viewer_pov, map_anchor
    from comm.room_perspective import furniture_direction
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        rid = s.current_room_id()
        old = deepcopy(s.current_room())
        # 整屋只换材质时，桌椅的合法小间隙与北墙床头不应被自动排布挪动。
        from comm.comm_room import normalize_layout, build_room_review_prompt
        layout = dict(floor_tone='linen', colors={'wall': '#B7CDB9'},
                      items=[dict(token=i['token']) for i in old['layout']['items']])
        raw = dict(ascii_map=old['ascii_map'], facilities=old['facilities'], layout=layout)
        changed = parse_generated_room(json.dumps(raw), room_id=rid, previous=old)
        assert changed['layout']['items'] == old['layout']['items']
        assert normalize_layout(layout, changed)['items'] == old['layout']['items']
        assert changed['layout']['colors']['wall'] == '#B7CDB9'
        assert 'ambience_by_phase' in build_room_review_prompt('阅读室', '换色', changed)[1]
        # 同墙重叠要沿墙分开，且深家具半宽须参与边界计算。
        from comm.comm_room import _relax_floor_items
        pair = [dict(kind='bed', wall='north', x=.5, y=.16, w=.26, h=.371) for _ in range(2)]
        _relax_floor_items(pair, explicit=True)
        assert abs(pair[0]['x'] - pair[1]['x']) >= .26 and min(i['y'] for i in pair) >= .1855
        p = next(x for x in old['layout']['items'] if x['kind']=='piano')
        page = object.__new__(RoomPage)
        page.store, page.comm = s, MagicMock()
        page.comm.main_profile.return_value = dict(protocol='openai', model='mock')
        page.comm.chat_fn.return_value = json.dumps(dict(ok=False, score=2, issues=['错误地建议搬床'],
            layout=dict(items=[dict(token='[床]', x=.3, y=.4)])))
        page._destroyed = page._generating_map = False
        page._schedule_ui = lambda fn: fn()
        page._update_busy_label = page.refresh = MagicMock()
        page._persona_names = page._build_web_state = lambda: {}
        with patch('pages.room_page.ai_assist.check_profile'), patch('pages.room_page.threading.Thread') as worker, \
                patch('pages.room_page.capture_room_preview', return_value=b'png') as shots, \
                patch('pages.room_page.ai_assist.image_content', side_effect=lambda *a: ['png',a[-1]]):
            worker.side_effect = lambda target, **_: SimpleNamespace(start=target)
            page._finish_renovate_room(changed, old, '')
            assert page._renovation[2]['changes']['装饰'] == ['地面材质', '配色']
            page._renovate_room_async(rid, '加一个琴凳')
            assert shots.call_count == 2 and page.comm.chat_fn.call_count == 1
            assert page.comm.chat_fn.call_args.args[2][0]['content'][:2] == ['png','png']
            assert old == s.current_room()
            before, candidate, view = page._renovation
            assert '未通过' in view['note'] and view['local']
            assert changes(before, candidate) == {'新增':['琴凳'],'修改':[],'移除':[]}
            assert candidate['layout']['items'][:-1] == old['layout']['items']
            assert candidate['wardrobe'] == old['wardrobe']
            assert page._handle_web_action(dict(type='discard_renovation', id=view['id']))['ok']
            assert old == s.current_room() and not page._renovation
            page._renovate_room_async(rid, '加一个琴凳')
            assert not page._handle_web_action(dict(type='apply_renovation', id=view['id']))['ok']
            assert page._handle_web_action(dict(type='apply_renovation', id=page._renovation[2]['id']))['ok']
        assert apply_preview(s, before, candidate)['code'] == 'STALE_STATE'
        s = RoomStore(tmp)
        assert s.current_room()['layout'] == candidate['layout']
        bench = s.current_room()['layout']['items'][-1]
        assert furniture_direction(bench) == tuple(-v for v in furniture_direction(p))
        assert bench['y'] == p['y'] and bench['h'] > bench['w']
        blocks = map_layout(candidate['layout'])['items'][-1]['blocks']
        assert all(b[5] <= blocks[-1][4] for b in blocks[:-1]) and blocks[-1][5] == .49
        for room, prompt, reply in [(candidate, '加一个琴凳', ''), (old, '添加花架', '{}'),
                                    (old, '添加花架', '{"add":[{"label":"花架","x":0,"y":0,"w":0.2,"h":0.2}]}')]:
            try:
                add_furniture(room, prompt, reply)
            except ValueError:
                continue
            raise AssertionError('未拒绝重复、无效或越界的装修方案')
        for label in ('椅子','琴凳'):
            f = next(x for x in menu(s,'user',rid,{})['furniture'] if x['label']==label)
            sid = next(x['id'] for x in f['slots'] if x['type']=='seat')
            a = dict(action='walk_sit', furniture_id=f['id'], slot_id=sid)
            assert s.move_position('user', label, beside=f['id'])
            assert actor_positions(visual_room(s,s.current_room()), {'user':label})['user'][2]=='standing'
            assert s.object_action(rid, 'user', a, management=True)['ok']
            s = RoomStore(tmp)
            room = visual_room(s, s.current_room())
            pt = actor_positions(room, {'user':label})['user']
            assert pt[:2] == seat_point(s,'user') == compute_viewer_pov(room, label)['eye'][:2]
            assert map_anchor(pt, bench if label=='琴凳' else None)['z'] == (24.5 if label=='琴凳' else 22)
            assert s.object_action(rid, 'user', dict(action='stand'))['ok']
        assert not next(f for f in menu(s,'user',rid,{})['furniture'] if f['kind']=='piano')['slots']


def check_object_page():
    """离线走页面入口；发送方不能代接收方同意。"""
    from comm.room_objects import menu
    with tempfile.TemporaryDirectory() as tmp:
        store = RoomStore(tmp)
        me, other, rid = 'user', 'Claudia.txt', 'my_home'
        store.sync_personas([(other, 'Claudia')])
        store.occupants[other] = rid
        store.positions[other] = store.position_of(me)
        page = object.__new__(RoomPage)
        page.store = store
        page.comm = MagicMock()
        page.comm.profile.return_value = {'kind': 'test'}
        page.comm.persona_system_for.return_value = '测试'
        page._room_log_generation = 0
        page._destroyed = False
        page._notify_room_action_change = MagicMock()
        page.refresh = MagicMock()
        page._build_web_state = lambda: {'objects': menu(store, me, rid, {})}
        scheduled = []
        page._schedule_ui = scheduled.append

        def send(action, **fields):
            return page._handle_web_action(dict(type='object_action', action=action, **fields))

        assert send('create', template='book', name='秋日', request_id='book1')['ok']
        assert send('create', template='book', name='秋日', request_id='book1')['ok']
        assert len(store.objects) == 1
        key = next(iter(store.objects))
        assert send('take', item_id=key)['state']['objects']['items'][0]['state'] == 'in_hand'
        assert send('read', item_id=key, page='17')['state']['objects']['items'][0]['page'] == 17
        assert send('drop', item_id=key, expected_revision=-1)['code'] == 'STALE_STATE'
        with patch('pages.room_page.ai_assist.check_profile'), patch('pages.room_page.toast.warn'), \
                patch('pages.room_page.threading.Thread') as worker:
            worker.side_effect = lambda target, **_: SimpleNamespace(start=target)
            page.comm.chat_fn.return_value = '{"accept":true}'
            assert send('gift', item_id=key, target_id=other)['code'] == 'CONSENT_REQUIRED'
            gift_id = page._pending_offer['gift_id']
            assert not page._handle_web_action(dict(type='cancel_gift', gift_id='unrelated'))['ok']
            assert page._handle_web_action(dict(type='cancel_gift', gift_id=gift_id))['ok']
            scheduled.pop()()
            assert store.objects[key]['owner'] == me and not RoomStore(tmp).gift_records
            for accept, stale in ((False, False), (True, True), (True, False)):
                page.comm.chat_fn.return_value = json.dumps({'accept': accept})
                result = send('give', item_id=key, target_id=other, confirm=True, actor_id=other)
                assert result['code'] == 'CONSENT_REQUIRED'
                assert store.objects[key]['location']['holder'] == me
                if stale:
                    store.save()
                scheduled.pop()()
                expected = other if accept and not stale else me
                assert store.objects[key]['location']['holder'] == expected
            assert send('create', template='consumable', name='薄荷糖', uses='3')['ok']
            sweet = next(k for k in store.objects if k != key)
            assert send('consume', item_id=sweet)['state']['objects']['items'][0]['remaining'] == 2
            assert send('gift', item_id=sweet, target_id=other)['code'] == 'CONSENT_REQUIRED'
            scheduled.pop()()
        assert not page._build_web_state()['objects']['items']
        restored = RoomStore(tmp)
        assert restored.objects[key]['location']['holder'] == other and restored.objects[key]['owner'] == me
        assert restored.objects[sweet]['owner'] == other and len(restored.gift_records) == 1
        assert menu(restored, 'unrelated', rid, {})['gifts'] == []


def check_actor_receipt():
    """T17：失败的取物提案不能将预写的成功叙述、动作或印象带进小屋。"""
    from comm.comm_snapshot import build_snapshot_plan
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        actor = 'Claudia.txt'
        s.sync_personas([(actor, 'Claudia')])
        rid = 'my_home'
        s.occupants[actor] = rid
        s.positions[actor] = '墙边'
        names = {'user': '我', actor: 'Claudia'}
        s.objects['remote'] = dict(id='remote', name='隔壁的蓝皮书', template='book', owner='user',
                                   location=dict(state='dropped', room_id='lounge', position='墙边'))
        s.objects['here'] = dict(id='here', name='同位置的红皮书', template='book', owner='user',
                                 location=dict(state='dropped', room_id=rid, position='墙边'))
        system, msgs = build_actor_turn_prompt('你是 Claudia', s, s.rooms[rid], actor, 'Claudia', names, [],
                                               extra_note='检查衣柜')
        assert '隔壁的蓝皮书' not in str(msgs) and '同位置的红皮书' in str(msgs)
        assert 'claudia_black_bodice' not in str(msgs)
        assert 'object_action' in system and '从任意衣柜' not in system
        page = object.__new__(RoomPage)
        page.store = s
        page._destroyed = False
        page._actor_request_generation = {}
        page._busy_actors = set()
        page._persona_names = lambda: names
        page._start_next_actor_reply = MagicMock()
        page.refresh = MagicMock()
        page.comm = None
        before = build_snapshot_plan(s, names, light_phase='day')

        def propose(key):
            raw = dict(object_action=dict(action='take', item_id=key, actor_id='user', management=True),
                       speech='我已经拿到书了', action='翻开蓝皮书', position='书架',
                       impressions={'Gemina.txt': '已经拿到书了'})
            parsed = parse_actor_reply(json.dumps(raw), set(names))
            return page._finish_actor_reply(rid, actor, parsed, '', chain_depth=page._MAX_CHAIN_DEPTH)

        receipt = propose('remote')
        assert not receipt['ok'] and receipt['code'] == 'ITEM_UNREACHABLE'
        assert '未执行' in s.logs[-1]['text'] and s.logs[-1]['targets'] == [actor]
        assert '已经拿到' not in str(s.logs) and '翻开蓝皮书' not in str(s.logs)
        assert s.position_of(actor) == '墙边' and s.objects['remote']['location']['state'] == 'dropped'
        after = build_snapshot_plan(s, names, light_phase='day')
        assert before['signature'] == after['signature'] and '隔壁的蓝皮书' not in after['prompt']
        assert propose('here')['ok']
        assert s.objects['here']['location']['holder'] == actor
        assert '同位置的红皮书' in s.logs[-1]['text'] and '已经拿到' not in str(s.logs)
        assert RoomStore(tmp).hand_state(actor, 'right') == 'in_hand'
        s.positions['user'] = '墙边'
        page._visible = True
        page.winfo_toplevel = lambda: None
        transfer = dict(object_action=dict(action='give', item_id='here', target_id='user'))
        with patch('pages.room_page.win32_dialogs.msg_confirm', return_value=False):
            assert page._finish_actor_reply(rid, actor, transfer, '')['code'] == 'CONSENT_DECLINED'
        with patch('pages.room_page.win32_dialogs.msg_confirm', side_effect=lambda *a, **kw: s.save() or True):
            assert page._finish_actor_reply(rid, actor, transfer, '')['code'] == 'STALE_STATE'
        assert s.objects['here']['location']['holder'] == actor
        with patch('pages.room_page.win32_dialogs.msg_confirm', return_value=True):
            assert page._finish_actor_reply(rid, actor, transfer, '')['ok']
        assert s.objects['here']['location']['holder'] == 'user'


def check_standee_alignment():
    """给立牌加非对称留白和镜像；按浏览器的 meet 变换复算误差。"""
    import numpy as np
    from comm.room_rig import frame
    from comm.room_standee import render_guide
    from comm.comm_visuals import _decode_png_rgba,_encode_png_rgba
    from comm.room_alignment import align_offset
    for pose in ['stand','sit','lean','lie','recline']:
        for rot in (0,90,180,270):
            item=dict(kind='bed' if pose in ('lie','recline') else 'chair',rot=rot)
            spec=dict(frame(item,pose,(.4,.5,item['kind'])),colors=(0x557799,0x554466,0x652310),is_user=True,occupied=[],piano=False)
            layers = {}
            png = render_guide(spec,aspect=(1,1),long_side=320,layers=layers)
            im = _decode_png_rgba(png)
            im[:,:,3]=np.isfinite(layers['depth'])*255
            for flip in (False,True):
                sample=np.pad(im[:,::-1] if flip else im,((40,2),(4,26),(0,0)))
                a=align_offset(spec,_encode_png_rgba(sample),{})
                assert a, pose
                import base64
                depth = np.frombuffer(base64.b64decode(a['depth_v1']),np.uint8).reshape(144,114)
                assert np.count_nonzero(depth)>100 and depth.max()>128 and depth.min()==0
                h,w=sample.shape[:2]
                fit = min(96/h,76/w)*a['scale']
                px = 4+(319 if flip else 0)
                py = 40
                xx=a['offset_x']+(px-w/2+layers['origin'][0]*(-1 if flip else 1))*fit*(-1 if a['flip_x'] else 1)
                yy=a['offset_y']+6+(py+layers['origin'][1]-h)*fit
                assert abs(xx)<1 and abs(yy)<1 and a['flip_x']==flip, (pose,rot,flip,a)
    assert align_offset(spec,b'not png',{'fallback':True})=={'fallback':True}
    from comm.comm_visuals import RoomVisualStore
    with tempfile.TemporaryDirectory() as tmp:
        cache = RoomVisualStore(tmp)
        args = ('room','user','床','lie','clothes','day')
        cache.save_standee(*args, png, offset=a, cutout=True)
        key = ('room','user','lie','clothes','day')
        assert RoomVisualStore(tmp).match_standee(*key,position='床')['offset']['depth_v1']==a['depth_v1']
        cache.save_standee(*args, png, offset={'depth_v1':'bad'})
        assert 'depth_v1' not in RoomVisualStore(tmp).match_standee(*key,position='床')['offset']


def check_contact_rig():
    """四种朝向下，世界坐标与姿态简模使用同一个支撑点。"""
    from comm.room_rig import frame, joints, world
    from comm.room_perspective import ROOM_M, furniture_direction
    from comm.room_standee import render_guide
    for rot in (0,90,180,270):
        bench = dict(kind='custom', label='琴凳', rot=rot, x=.42, y=.43, w=.1, h=.1,
                     space=dict(geometry='seat', surface=.49))
        fx,fy = furniture_direction(bench)
        piano = dict(kind='piano', x=.42+fx*.14, y=.43+fy*.14, w=.14 if fx else .32,
                     h=.14 if fy else .32, rot=(rot+180)%360)
        pos = (.42+fy*.01,.43-fx*.01,'chair')
        rig = frame(bench,'sit',pos,[piano,bench])
        assert rig['support']=='pelvis' and rig['anchor']==(*pos[:2],.49)
        assert rig['work']['kind']=='piano' and rig['facing']==(fx,fy)
        body = joints(rig)
        assert world(rig,body['contact'])==rig['anchor']
        for side in ('left','right'):
            x,y,z = world(rig,body[side+'_palm'])
            assert .79<z<.84 and abs(x-piano['x'])<piano['w']/2 and abs(y-piano['y'])<piano['h']/2
            assert abs(world(rig,body[side+'_ankle'])[2]-.098)<1e-6
        holding = joints(dict(rig,occupied=['left']))
        assert holding['left_palm']!=body['left_palm'] and holding['right_palm']==body['right_palm']
        stand = frame(bench,'stand',(*pos[:2],'standing'),[piano])
        assert 'work' not in stand and stand['support']=='feet' and stand['anchor'][2]==0
        assert abs(world(stand,joints(stand)['right_ankle'])[2]-.098)<1e-6
        from comm.room_guides import support_items, spatial_refs
        layout = dict(items=[bench,piano,dict(kind='wardrobe',label='衣柜')])
        local = support_items(rig,layout,'琴凳')
        assert [x['kind'] for x in local]==['chair','piano']
        assert spatial_refs(stand,layout,'琴凳') == []
        spec = dict(rig,is_user=True,colors=(1,2,3),occupied=[],piano=True)
        refs = spatial_refs(spec,layout,'琴凳',long_side=160)
        assert refs == spatial_refs(spec,dict(items=[bench,piano]),'琴凳',long_side=160)
        assert len(refs)==2 and refs[0][0]!=refs[1][0]
        bed = dict(kind='bed',rot=rot)
        flat = frame(bed,'lie',(*pos[:2],'bed'))
        assert flat['support']=='back' and flat['anchor'][2]==.55
        head = world(flat,joints(flat)['head'])
        assert abs(((head[0]-pos[0])*fx+(head[1]-pos[1])*fy)*ROOM_M+.814)<1e-6
        for pose in ('stand','sit','lean','recline','lie'):
            spec = dict(rig,pose=pose,is_user=True,colors=(1,2,3),occupied=[],piano=True)
            assert render_guide(spec,long_side=96).startswith(b'\x89PNG')


def check_standee_references():
    """检查实际生图参数，既不调用外部接口也不使用本机头像。"""
    import base64
    import numpy as np
    from comm.room_standee import guide_spec, render_guide, references
    from comm.comm_visuals import RoomVisualStore, _encode_png_rgba, _decode_png_rgba
    from pages.room_web import _ROOM_HTML
    assert '...occs.filter(o => o.is_me)' in _ROOM_HTML and 'standeeReference(file)' in _ROOM_HTML
    with tempfile.TemporaryDirectory() as tmp:
        actor = 'Claudia.txt'
        store = RoomStore(tmp)
        store.sync_personas([(actor, 'Claudia')])
        assert not store.enter_room(actor, 'my_home', force=True)
        store.positions.update({'user': '椅子', actor: '床'})
        page = object.__new__(RoomPage)
        page.store, page.comm = store, MagicMock()
        page._persona_names = lambda: {'user': '我', actor: 'Claudia'}
        page._schedule_status_map = page._build_web_state = lambda: {}
        page._standee_busy = page._destroyed = False
        page._call_on_ui = lambda fn: fn()
        page.refresh = MagicMock()
        page.comm.visual_store = cache = RoomVisualStore(tmp)
        page.comm.ai.task_profile.return_value = {'protocol':'openai', 'model':'gpt-image-1'}
        def color(value):
            return _encode_png_rgba(np.full((30, 20, 4), [value, 20, 20, 255], dtype=np.uint8))
        photo, manual, room = color(160), color(210), color(40)
        from comm.room_references import scene_references
        library = [(photo,'Character: A'),(color(151),'Character: A (second)'),(manual,'Character: B'),
                   (photo,'Background / Room environment'),(color(75),'Character: C')]
        assert [img for img,_ in scene_references(dict(names=['A','B']),room,library,room)] == [room,photo,manual,color(151)]
        assert not scene_references(dict(names=[]),None,library[:3])
        url = 'data:image/png;base64,' + base64.b64encode(manual).decode()
        library = page.comm.snapshot_refs.match_references
        library.return_value = [(photo, 'Claudia')]
        spec = guide_spec(store, 'user', {'kind':'sofa'}, 'sit')
        guides = [render_guide(dict(spec, pose=p), long_side=192) for p in ('stand','sit','lean','recline','lie')]
        assert len(set(guides)) == 5
        for pose, blank in zip(('stand','sit','lean','recline','lie'), guides):
            character = render_guide(dict(spec, pose=pose, is_user=False), long_side=192)
            assert character != blank and tuple(_decode_png_rgba(character)[0,0,:3]) == (112,120,128)
        assert '人设 · 白色哑光塑料小人，无五官' in _ROOM_HTML
        assert not any(raw == photo for raw, _ in references(spec, guides[0], None, library.return_value, None))
        with patch('pages.room_page.threading.Thread') as thread, patch('pages.room_page.toast.success'), \
                patch('pages.room_page.toast.warn'), patch('pages.room_page.capture_room_preview', return_value=room) as capture, \
                patch('ai_assist.generate_image', return_value=(color(77), 'image/png')) as gen:
            def request(aid, ref=''):
                gen.reset_mock()
                assert page._start_generate_standee(aid, reference_png=ref)['ok']
                thread.call_args.kwargs['target']()
                assert gen.call_count == 1 and not page._standee_busy
                refs = gen.call_args.kwargs['reference_images']
                assert all(raw != room for raw, _ in refs)
                return gen.call_args.args[1], refs

            prompt, refs = request('user')
            assert len(refs) == 3 and 'WHITE PLASTIC' in refs[0][1] and not library.called
            assert 'CONTACT ONLY' in refs[-2][1] and 'GEOMETRY ONLY' in refs[-1][1]
            assert _decode_png_rgba(refs[-2][0]).shape == (640,640,4)
            assert _decode_png_rgba(refs[-1][0]).shape == (448,448,4)
            assert 'blank' in prompt.lower() and '#707880' in prompt
            assert tuple(_decode_png_rgba(refs[0][0])[0,0,:3]) == (112,120,128)
            assert cache.standees[-1]['material'] == 'plastic-v1'
            prompt, refs = request(actor)
            assert 'WHITE MATTE PLASTIC' in prompt and 'No eyes, eyebrows, nose, mouth' in prompt and '#707880' in prompt
            assert 'REALISTIC HUMAN TEXTURE' not in prompt and 'VISIBLE CLOTHING ONLY:' in prompt
            assert 'POSE + WHITE MATTE PLASTIC' in refs[0][1] and len(refs) == 4
            assert tuple(_decode_png_rgba(refs[0][0])[0,0,:3]) == (112,120,128)
            assert refs[1][0] == photo and 'HAIR ONLY' in refs[1][1]
            assert all('blank' in label for _, label in refs)
            assert cache.standees[-1]['material'] == 'character-plastic-v2'
            assert [raw for raw, _ in request(actor, url)[1]] == [refs[0][0], manual, refs[2][0], refs[3][0]]
            assert request('user', url)[1][1][0] == manual and library.call_count == 1
            assert not page._start_generate_standee(actor, reference_png='bad')['ok']
            page.comm.ai.task_profile.return_value = {'protocol':'openai', 'model':'offline'}
            assert not page._start_generate_standee(actor, reference_png=url)['ok']
            text_only, refs = request(actor)
            assert not refs and 'WHITE MATTE PLASTIC' in text_only and 'blank white face' in text_only
            assert not request('user')[1]
            # 模拟生图返回灰底立牌，沿真实截图接口检查合成验收、微调、拒绝和离线回退。
            from comm.room_alignment import review_composite
            sample = guide_spec(store,'user',next(i for i in store.current_room()['layout']['items']
                if i['label']=='椅子'),'sit',items=store.current_room()['layout']['items'])
            gen.return_value = (render_guide(sample,long_side=320),'image/png')
            page.comm.chat_fn.reset_mock()
            feedback = dict(pose_ok=True,visible=True,occlusion_ok=True,dx=1.25,dy=-1)
            page.comm.chat_fn.return_value=json.dumps(feedback)
            request('user')
            assert page.comm.chat_fn.call_count==1
            actors=capture.call_args.kwargs['occupants']
            assert len(actors)==2 and sum('standee_url' in a for a in actors)==1
            target=next(a for a in actors if a['name']=='目标')
            assert target['standee_url'].startswith('data:image/png;base64,')
            offset=target['standee_offset']
            saved=cache.standees[-1]['offset']
            assert saved['depth_v1']==offset['depth_v1'] and saved['reason']=='合成验收微调'
            assert saved['offset_x']==round(offset['offset_x']+1.25,3)
            assert saved['offset_y']==round(offset['offset_y']-1,3)
            assert review_composite(offset,'bad')==offset
            assert review_composite(offset,json.dumps(dict(feedback,dx=True)))==offset
            count=len(cache.standees)
            for bad in (dict(dx=100),dict(visible=False),dict(pose_ok=False),dict(occlusion_ok=False)):
                page.comm.chat_fn.return_value=json.dumps(dict(feedback,**bad))
                request('user')
                assert len(cache.standees)==count
            capture.return_value=None
            page.comm.chat_fn.reset_mock()
            request('user')
            assert len(cache.standees)==count+1 and not page.comm.chat_fn.called
            assert cache.standees[-1]['offset']['reason'].startswith('本地骨架配准')


def check_async_render():
    """T18：两套穿着倒序返回。旧图不得先入缓存再靠界面过滤。"""
    from comm.comm_visuals import RoomVisualStore, _encode_png_rgba
    from comm.comm_snapshot import build_snapshot_plan
    import numpy as np
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        s.sync_personas([])
        s.positions['user'] = '椅子'
        page = object.__new__(RoomPage)
        page.store = s
        page.comm = MagicMock()
        page.comm.cfg = {'snapshot_aspect': '9:16'}
        profile = {'protocol': 'openai', 'model': 'offline'}
        page.comm.ai.task_profile.return_value = profile
        page.comm.visual_store = vs = RoomVisualStore(tmp)
        page._snapshot_busy = page._standee_busy = page._destroyed = False
        page._schedule_status_map = lambda: {}
        page._persona_names = lambda: {'user': '我'}
        page._build_web_state = lambda: {}
        page._notify_room_action_change = MagicMock()
        page.refresh = MagicMock()
        page._call_on_ui = lambda fn: fn()
        red = _encode_png_rgba(np.full((16, 12, 4), [220, 20, 10, 255], dtype=np.uint8))
        blue = _encode_png_rgba(np.full((16, 12, 4), [10, 40, 230, 255], dtype=np.uint8))
        with patch('pages.room_page.threading.Thread') as thread, patch('pages.room_page.toast.success'), \
                patch('pages.room_page.toast.warn'), patch('comm.comm_visuals.infer_room_light', return_value='day'), \
                patch('pages.room_page.capture_room_preview', return_value=b''), \
                patch('ai_assist.image_reference_capable', return_value=False), \
                patch('ai_assist.generate_image', return_value=(red, 'image/png')) as gen:
            def start(tag):
                assert page._start_room_snapshot(view_mode='sit:down', draft_id=tag)['ok']
                scene = thread.call_args.kwargs['target']
                assert page._start_generate_standee('user')['ok']
                return scene, thread.call_args.kwargs['target']

            assert not s.apply_wardrobe_outfit('my_home', 'user', 'preset_knight_daily')
            first = start('first')
            assert not page._start_room_snapshot(view_mode='sit:down')['ok']
            assert not page._start_generate_standee('user')['ok']
            assert not s.apply_wardrobe_outfit('my_home', 'user', 'preset_navigator_daily')
            second = start('second')
            for callback in second:
                callback()
            assert page._snapshot_result['draft_id'] == 'second'
            gen.return_value = blue, 'image/png'
            for callback in first:
                callback()
            assert page._snapshot_result['draft_id'] == 'second'
            assert not page._snapshot_busy and not page._standee_busy
            assert len(vs.scenes) == len(vs.standees) == 1
            assert not page._notify_room_action_change.called
            stale = start('third')
            assert not s.apply_wardrobe_outfit('my_home', 'user', 'preset_default')
            for callback in stale:
                callback()
            assert len(vs.scenes) == len(vs.standees) == 1 and page._snapshot_result['draft_id'] == 'second'
            assert not s.apply_wardrobe_outfit('my_home', 'user', 'preset_navigator_daily')
            restored = RoomStore(tmp)
            cache = RoomVisualStore(tmp)
            plan = build_snapshot_plan(restored, page._persona_names(), light_phase='day', profile=profile,
                                       view_mode='sit:down')
            hit = cache.match_scene('my_home', 'day', plan['signature'], plan['states'])
            assert hit and hit['file'] == page._snapshot_result['file']
            with open(cache.file_path('scene', hit['file']), 'rb') as f:
                assert f.read() == red


def check_room_sizes():
    """房间尺寸在 AI 生成、存档、装修及人物移动之间一致。"""
    import math
    from comm.comm_room import build_map_generation_prompt
    from comm.room_space import ROOM_SIDES, room_side, metres, normalized
    from comm.room_world import snapshot, walkable
    from comm.room_navigation import motion
    from comm.room_perspective import build_parts
    from comm.comm_visuals import room_layout_digest
    geometry = set()
    assert room_side({}) == room_side({'room_m': -2}) == 5.2
    with tempfile.TemporaryDirectory() as tmp:
        store = RoomStore(tmp)
        reply = json.dumps(dict(name='茶室', ascii_map=['[书桌]', '      ', '[门]'],
            layout=dict(room_m=999,items=[dict(token='[书桌]',kind='desk',x=.2,y=.2,w=.15,h=.1),
                                         dict(token='[门]',kind='door',x=0,y=.8,wall='west')])))
        for side in ROOM_SIDES:
            system,_ = build_map_generation_prompt('茶室','',room_m=side)
            assert f'{side:g} × {side:g} 米' in system
            room = parse_generated_room(reply,room_m=side)
            layout = room['layout']
            assert room_side(layout) == side
            assert room_side(parse_generated_room(reply, previous=room)['layout']) == side
            geometry.add(room_layout_digest(room))
            assert math.isclose(build_parts([],[],layout,False,{})[0].bounds[1],side)
            assert math.isclose(normalized(*metres(.22,.78,room_m=side),room_m=side)[0],.22)
            saved = store.add_room(room)
            rid = saved['id']
            store.enter_room('user',rid,'用户')
            state = snapshot(store, store.current_room())
            assert state['room_id']==rid and state['room_m']==side and not state['issues'], state
            assert walkable({},.03,.5,room_m=side) == (side > 7)
            x,y = state['actors']['user']['anchor'][:2]
            step = 1.5/side/60
            cmd = dict(room_id=rid, version=1, start=[x,y], facing=[1,0], path=[[x+step*2,y]],stop=True)
            assert not motion(store,cmd)['ok']
            cmd['path']=[[x+step,y]]
            assert motion(store,cmd)['ok']
            store.save()
            store = RoomStore(tmp)
            assert room_side(store.current_room()['layout'])==side
    assert len(geometry)==len(ROOM_SIDES)


def check_room_world():
    from copy import deepcopy
    from pathlib import Path
    import math
    from comm.room_space import metres, normalized, blocks_floor, ISO
    from pages.room_scene import SCENE_JS
    assert json.dumps(ISO) in SCENE_JS and '__ROOM_PROJECTION__' not in SCENE_JS
    from comm.room_world import preflight, snapshot, project, unproject, walkable, valid_intent
    from comm.comm_visuals import actor_positions, map_anchor
    from comm.comm_snapshot import visual_room
    from comm.room_rig import frame
    from comm.room_objects import operations, point

    for xyz in ((0, 1, 0), (.312, .472, .495), (1, 0, 1.8)):
        assert math.dist(normalized(*metres(*xyz)), xyz) < 1e-9
        assert math.dist(unproject(*project(*xyz), xyz[2]), xyz) < 1e-9
    assert not any(blocks_floor(dict(kind=k)) for k in ('rug', 'window', 'board', 'door'))
    assert not blocks_floor(dict(kind='custom', space={'collision': False}))
    with tempfile.TemporaryDirectory() as tmp:
        store = RoomStore(tmp)
        store.save()
        raw = Path(store.path).read_bytes()
        room = store.current_room()
        rid = room['id']
        old = deepcopy(store.rooms)
        initial = preflight(store)[rid]
        assert not initial['issues'] and store.rooms == old
        assert json.loads(json.dumps(initial))['revision'] == snapshot(store, room)['revision']
        assert Path(store.path).read_bytes() == raw
        items = room['layout']['items']
        chair = next(i for i in items if i['kind'] == 'chair')
        fid = chair['id']
        for item in items:
            label = store.positions['user'] = item['label']
            scene = snapshot(store, room)
            actor = scene['actors']['user']
            legacy = actor_positions(visual_room(store, room), {'user': label})['user']
            assert actor['map_anchor'] == map_anchor(legacy, item)
            assert actor['anchor'] == frame(item, actor['posture'], legacy, items)['anchor']
            assert not scene['issues'], (label, scene['issues'])
        assert not walkable(scene['furniture'], chair['x'], chair['y'])
        assert not walkable(scene['furniture'], -.1, .5)
        cmd = dict(version=1, room_id=rid, actor_id='user', revision=scene['revision'], seq=2,
                   action='approach', furniture_id=fid, slot_id='seat')
        assert valid_intent(scene, cmd, 'user', 1)
        x, y, _ = initial['actors']['user']['anchor']
        assert valid_intent(scene, dict(cmd, action='move', x=x, y=y), 'user', 1)
        assert not valid_intent(scene, dict(cmd, action='move', x=chair['x'], y=chair['y']), 'user', 1)
        assert not valid_intent(scene, cmd, 'user', 2)
        for change in (dict(room_id='other'), dict(actor_id='other'), dict(slot_id='missing'),
                       dict(revision='old'), dict(action='give'), dict(seq=True),
                       dict(action='move', x=float('nan'), y=.5)):
            assert not valid_intent(scene, dict(cmd, **change), 'user', 1)
        store.positions['user'] = chair['label']
        store.seats['user'] = dict(room_id=rid, furniture_id=fid, slot_id='seat')
        before = snapshot(store, room)
        chair['x'] += .03
        after = snapshot(store, room)
        actor = after['actors']['user']
        assert before['revision'] != after['revision']
        assert actor['location'] == dict(kind='support', furniture_id=fid, slot_id='seat')
        assert actor['anchor'][:2] == point(operations(chair), 'seat')
        store.seats['user']['slot_id'] = 'missing'
        assert snapshot(store, room)['issues'][0]['code'] == 'unresolved_support'
        store.seats.clear()
        store.positions['user'] = '已移除的家具'
        assert snapshot(store, room)['issues'][-1]['code'] == 'unknown_label'
        items.append(deepcopy(chair))
        assert preflight(store)[rid]['issues'][0]['code'] == 'invalid_furniture_id'
        assert Path(store.path).read_bytes() == raw
        restored = RoomStore(tmp)
        assert preflight(restored)[rid]['revision'] == initial['revision']


def check_pixel_frames():
    import shutil
    import subprocess
    from pages.room_pixel import PIXEL_JS
    from pages.room_scene import SCENE_JS
    from pages.room_web import _ROOM_HTML
    if not shutil.which("node"):
        return
    for script in (SCENE_JS, _ROOM_HTML.split("<script>")[-1].split("</script>")[0]):
        subprocess.run(["node", "--check"], input=script.encode(), check=True)
    scale = PIXEL_JS[PIXEL_JS.index('  const proportions='):PIXEL_JS.index('  function quilt')]
    subprocess.run(['node'],check=True,input=(scale + r"""
const assert=require('node:assert/strict');
for(const [pose,expected] of Object.entries({lean:60,keys:60,recline:54,lie:104})){
 for(let row=0;row<6;row++)for(let col=0;col<4;col++){
   const [k,lower]=artScale({sx:col*192,sy:(row+(pose==='lean'?6:0))*192},pose);
   assert(k>.6&&k<1);assert.equal(Math.round(k*proportions[pose][row][col]),expected);
   if(pose==='lean'&&col<2)assert.equal(Math.round(lower*proportions.feet[row][col]),28);
 }
}
""").encode())
    depth = SCENE_JS[SCENE_JS.index("  function furnitureDepth"):SCENE_JS.index("  function standeeMask")]
    from comm.room_space import ISO
    subprocess.run(["node"], check=True, input=(PIXEL_JS + depth + "const ISO="+json.dumps(ISO)+";" + r"""
function iso(x,y,z){return [ISO.ox+(x-y)*ISO.hw,ISO.oy+(x+y)*ISO.hh-z]}
const assert=require("node:assert/strict");
global.document={createElement:()=>{
  const pixels=new Uint32Array(96*128);
  return {getContext:()=>({fillRect(x,y,w,h){
    assert(x>=0&&x+w<=96&&y>=0&&y+h<=128);
    for(let j=y;j<y+h;j++)pixels.fill(parseInt(this.fillStyle.slice(1),16),96*j+x,96*j+x+w);
  },drawImage(head,x,y){pixels[y*96+x]=head.marker},save(){},restore(){},translate(){},beginPath(){},moveTo(){},lineTo(){},closePath(){},clip(){},fill(){}}),toDataURL:()=>pixels.join(',')};
}};
assert.deepEqual(RoomPixel.directions,['e','se','s','sw','w','nw','n','ne']);
for(const d of RoomPixel.directions){
  const poses=new Set();
  for(let i=0;i<8;i++){
    const f=RoomPixel.frame(d,"walk",i);
    assert.equal(RoomPixel.direction(f.facing),d);
    assert.deepEqual(f.root,[48,111]);
    for(const m of ['user','claudia','charlotte','gemina']){
      const mixed=RoomPixel.frame(d,'idle',0,m,{layers:['shirt','shoes']});
      assert.equal(Math.max(...mixed.feet.map(p=>p[1])),110);
    }
    if(d==='e')assert.equal(f.flower,null);
    else assert.equal(f.flower[0]>48,!d.startsWith('n'));
    const [x,y]=f.facing;
    assert.equal(RoomPixel.direction([-y,x]),RoomPixel.directions[(RoomPixel.directions.indexOf(d)+2)%8]);
    assert(f.palms.left && f.palms.right && f.feet.length===2);
    poses.add(f.url);
  }
  assert(poses.size>=5);
  assert.equal(RoomPixel.frame(d),RoomPixel.frame(d));
  assert.notEqual(RoomPixel.frame(d,'idle',0,'user').url,RoomPixel.frame(d).url);
}
const sample=(model,layers,expression='neutral')=>RoomPixel.frame('sw','idle',0,model,{layers,expression});
const patterned={layers:['shirt','shoes'],visuals:[{v:1,slot:'top_style',color:'#123456',design:{front:[['#ef3340',0,0,20,0,20,16,0,16]],back:[['#ef3340',0,0,20,0,20,16,0,16]]}}]};
assert.notEqual(RoomPixel.frame('s','idle',0,'user',patterned).url,RoomPixel.frame('s','idle',0,'user',{layers:['shirt','shoes']}).url);
for(const m of ['claudia','charlotte','gemina']){
  assert.equal(new Set(RoomPixel.directions.map(d=>RoomPixel.frame(d,'idle',0,m).url)).size,8);
  for(const d of RoomPixel.directions){
    for(let k=0;k<8;k++){
      const f=RoomPixel.frame(d,'walk',k,m);
      assert.deepEqual(f.root,[48,111]);
      assert(f.palms.left.every(Number.isFinite)&&f.palms.right.every(Number.isFinite));
    }
  }
  const keys=['shirt','cardigan','shoes','skirt','hairpin'];
  const f=sample(m,keys);
  for(const layer of ['closed','bag',m==='gemina'?'headphones':m==='charlotte'?'glasses':'bow']){
    assert.notEqual(sample(m,[...keys,layer]).url,f.url);
  }
  for(const face of ['focus','frown','smile','sleep'])assert.notEqual(sample(m,keys,face).url,f.url);
  assert.equal(sample(m,keys),f);
  assert.equal(sample(m,[]).flower,null);
}
assert.equal(new Set(['claudia','charlotte','gemina'].map(m=>sample(m,[]).url)).size,3);
for(const m of ['claudia','charlotte','gemina']){
  const hem=f=>f.url.split(',').slice(96*80+32,96*80+64).map(Number).filter(Boolean).length;
  assert(hem(sample(m,['skirt']))>hem(sample(m,[])));
}
for(const layer of ['forest_watch','forest_bag','nav_clip','nav_glasses','knight_tie','knight_vest',
                    'forest_pants','nav_pants','knight_pants','white_socks','forest_shoes','nav_shoes']){
  assert.notEqual(sample('user',[layer]).url,sample('user',[]).url,layer);
}
// 分件帧直接按关节绘制，衣服不能改变头部的像素和锚点。
const item=(slot,template,color='#135779')=>({v:1,id:'same',slot,template,color});
const part=(...visuals)=>RoomPixel.frame('s','idle',0,'user',{layers:[],visuals});
for(const [slot,a,b] of [['top_style','tee','shirt'],['outer_style','coat','long_coat'],
  ['bottom_style','shorts','pants'],['bottom_style','pants','skirt'],['shoe_style','boots','sneakers'],
  ['headwear','hat','headphones'],['wristwear','watch','bracelet'],['accessory','earrings','glasses']]){
 const first=part(item(slot,a)),second=part(item(slot,b));
 assert.notEqual(first.url,second.url,slot);assert.deepEqual(first.joints,second.joints);
}
for(const m of ['claudia','user','charlotte','gemina']){
 const face=visuals=>RoomPixel.frame('s','idle',0,m,{layers:[],visuals}).url.split(',').slice(0,96*48);
 assert.deepEqual(face([]),face([item('top_style','shirt'),item('outer_style','coat'),item('bag','bag')]));
 for(const expression of ['focus','frown','smile','sleep'])assert.notEqual(sample(m,[],expression).url,sample(m,[]).url);
}
const coat=item('outer_style','coat');
for(const change of [{length:.94},{material:'leather'},{pattern:'stripes'},{trim_color:'#77ff99'},{closure:'open'}])
 assert.notEqual(part(coat).url,part({...coat,...change}).url,JSON.stringify(change));
assert.notEqual(part(item('sleeve_style','short')).url,part(item('sleeve_style','long')).url);
const normal=RoomPixel.frame('s','idle',0,'gemina');
assert.notEqual(RoomPixel.frame('s','idle',3,'gemina').url,normal.url);
assert(!RoomPixel.install&&!RoomPixel.resetHeads);
// 旧图集只取底行的四张书本道具，不读人物图块。
const create=document.createElement, source={naturalWidth:416,naturalHeight:139};
let cells=[];
function loadSheet(input){
 document.createElement=()=>{
   const c={getContext:()=>({drawImage(_,x,y,w,h){cells.push([x,y,w,h]);c.marker=1000+x+y;},
     getImageData(){const data=new Uint8ClampedArray(c.width*c.height*4);data.fill(255,0,data.length/2);return {data}}})};
   return c;
 };
 try{RoomPixel.loadArt(input)}finally{document.createElement=create}
}
assert.throws(()=>loadSheet({...source,naturalHeight:123}));
loadSheet(source);
assert.deepEqual(cells,[0,1,2,3].map(i=>[i*22,123,22,16]));
assert.equal(RoomPixel.frame('s','idle',0,'gemina').url,normal.url);
// 常服保留精确匹配的整身原画，衣层变化切回关节绘制。
const full={naturalWidth:768,naturalHeight:672};
assert.throws(()=>RoomPixel.loadBodies({...full,naturalHeight:0}));
RoomPixel.loadBodies(full);
const originalCreate=document.createElement;
let strips=0;
document.createElement=()=>{
 const c=originalCreate(),ctx=c.getContext('2d'),draw=ctx.drawImage;
 ctx.drawImage=(src,...args)=>{if(src!==full)return draw(src,...args);
   assert.equal(args.length,8);assert(args.every(Number.isFinite));strips++};
 c.getContext=()=>ctx;return c;
};
const dailyLook={layers:'bag bow cardigan earrings hairpin shirt shoes skirt tights watch'.split(' ')};
const hasArt=(appearance,posture='stand')=>RoomPixel.hasArtwork({pixelDir:'se',pixelModel:'claudia',
 pixelPose:{posture,appearance,contacts:{props:[],points:{}}}});
const mixLook={layers:dailyLook.layers.slice(1),artKey:'mixed'};
assert(hasArt(dailyLook)&&!hasArt(mixLook)&&!hasArt(mixLook,'sit'));
RoomPixel.outfit('mixed','stand',Array(8).fill({width:96,height:112}));
assert(hasArt(mixLook)&&!hasArt(mixLook,'sit')&&!hasArt({...mixLook,artKey:'other'}));
const exact={...mixLook,match:{key:'mixed',pose:'stand',revision:'one'}};
assert(!hasArt(exact));
RoomPixel.outfit('mixed','stand',Array(8).fill({width:96,height:112}),'one');
assert(hasArt(exact));
for(const change of [{key:'old'},{pose:'sit'},{revision:'two'}]){
  assert(!hasArt({...exact,match:{...exact.match,...change}}));
}
assert(!hasArt({...exact,match:null}));
assert(!hasArt({...dailyLook,builtin:false}));
RoomPixel.outfit('mixed','stand',null);assert(!hasArt(mixLook));
for(const dir of RoomPixel.directions){
 const last=strips;
 const f=RoomPixel.frame(dir,'idle',0,'claudia',dailyLook);
 assert.equal(strips-last,108);assert.deepEqual(f.root,[48,111]);
 for(let i=0;i<8;i++){
   const step=RoomPixel.frame(dir,'walk',i,'claudia',dailyLook);
   assert(step.palms.left.every(Number.isFinite));assert.deepEqual(step.root,[48,111]);
   assert(step.feet.flat().every(Number.isFinite));
   if(i===0||i===4)assert.equal(step.feet[i===0?0:1][1],111);
 }
 const before=JSON.stringify(f.palms);
 const box={kind:'box',hands:['left','right']};
 assert(RoomPixel.gripPoint(f,box).every(Number.isFinite));
 assert(RoomPixel.withProps(f,[box],'claudia',dailyLook));
 const props=[{kind:'bag',hands:['left']},{kind:'consumable',hands:['right']}];
 const seat={pixelDir:dir,pixelModel:'claudia',pixelPose:{posture:'sit',anchor:[.2,.3,.45],
   appearance:{...dailyLook,artKey:'custom-mix',visuals:[{v:1,slot:'shoe_style',color:'#ab2233'}]},
   contacts:{props,points:{pelvis:[.2,.3,.5]}}}};
 const hands={left_palm:[.22,.28,.62],right_palm:[.24,.27,.6]};
 const held={...seat,pixelPose:{...seat.pixelPose,contacts:{props,points:{...seat.pixelPose.contacts.points,...hands}}}};
 const ends=RoomPixel.seatedGrip(held,iso,ISO,props[0],true);
 assert(ends instanceof Map);assert.equal(ends.size,2);
 for(const prop of props){
   const [x,y,z]=hands[prop.hands[0]+'_palm'],origin=iso(.2,.3,0),target=iso(x,y,z*ISO.pixelsPerMetre);
   assert.deepEqual(ends.get(prop),[48+Math.round(target[0]-origin[0]),111+Math.round(target[1]-origin[1])]);
 }
 assert(RoomPixel.bend(dir,'claudia',seat.pixelPose.appearance,props,1,ends));
 const [l,r]=props.map(prop=>RoomPixel.seatedGrip(seat,iso,ISO,prop));
 assert(l&&r,'混搭坐姿在没有专属坐姿图时仍须提供接触点握持位置');
 assert.equal(Math.abs(l[0]-r[0]),14);
 assert.equal(l[1],108+Math.round(-.05*ISO.pixelsPerMetre));
 assert(RoomPixel.seatedGrip(seat,iso,ISO,props[0],true)[1]<l[1]);
 for(const t of [0,.15,.37,.64,.88,1]){
   assert(RoomPixel.bend(dir,'claudia',dailyLook,[],t));
 }
 assert.equal(JSON.stringify(f.palms),before);
}
const count=strips;
for(const removed of ['bag','hairpin','cardigan','skirt','tights','watch'])
 RoomPixel.frame('s','idle',0,'claudia',{layers:dailyLook.layers.filter(k=>k!==removed)});
RoomPixel.frame('s','idle',0,'claudia',{...dailyLook,missing:true});
RoomPixel.frame('s','idle',0,'claudia',{layers:[...dailyLook.layers,'closed']});
assert.equal(strips,count);
RoomPixel.loadBodies(full);
RoomPixel.frame('s','idle',0,'claudia',dailyLook);assert(strips>count);
RoomPixel.loadBodies(full,true);
const beforeMix=strips,userMix=RoomPixel.frame('s','idle',0,'user',mixLook);
assert(userMix.joints);assert.equal(strips,beforeMix);
document.createElement=originalCreate;
const clock={now:()=>time};let time=0,delay=0;
Object.defineProperty(global,'performance',{value:clock});
global.matchMedia=()=>({matches:false});global.setTimeout=(_,ms)=>{delay=ms};
const sprite={tagName:'image',setAttribute(k,v){this.url=v}};
RoomPixel.play(sprite,'sw',true,'user')();time=260;
RoomPixel.play(sprite,'e',true,'user')();
assert.equal(sprite.url,RoomPixel.frame('e','walk',2,'user').url);
assert.equal(delay,40);
RoomPixel.play(sprite,'e',false,'user')();time=390;
RoomPixel.play(sprite,'w',true,'user')();
assert.equal(sprite.url,RoomPixel.frame('w','walk',0,'user').url);
// 场景内移动按行程计算，重复位置不踩空，转向沿用步相，停步收脚。
const walker={...sprite,isConnected:true};
const advance=(x,d='e')=>RoomPixel.travel(walker,d,'user',[],{},x,.4);
advance(.2);advance(.233);assert.equal(walker.url,RoomPixel.frame('e','walk',2,'user').url);
time+=2000;advance(.233,'w');assert.equal(walker.url,RoomPixel.frame('w','walk',2,'user').url);
RoomPixel.play(walker,'w',false,'user')();assert.equal(delay,60);
assert.equal(walker.url,RoomPixel.frame('w','walk',3,'user').url);
advance(.2);advance(.21);advance(.22);advance(.233);
assert.equal(walker.url,RoomPixel.frame('e','walk',2,'user').url);
advance(.6);assert.equal(walker.url,RoomPixel.frame('e','walk',0,'user').url);
global.matchMedia=()=>({matches:true});RoomPixel.play(walker,'e',false,'user')();
advance(.2);advance(.233);assert.equal(walker.url,RoomPixel.frame('e','idle',0,'user').url);
global.matchMedia=()=>({matches:false});
const tone=RoomPixel.lighting;
assert.equal(new Set(['dawn','day','dusk','night'].map(t=>tone(t,'off',[],0,0))).size,4);
const lights=[{x:.3,y:.3,level:2}];
assert.notEqual(tone('night','lamp',lights,.3,.3),tone('night','lamp',lights,.9,.9));
assert.notEqual(tone('night','off',[],0,0),tone('night','ceiling',[],0,0));
// 用逐点深度图校验分列裁切，覆盖四个方向的遮挡与高出头顶的发饰。
const parts=[[.15,.26,.32,.52,0,44],[.56,.68,.22,.42,13,96],[.48,.82,.48,.53,12,32]];
for(let i=0;i<180;i++){
 const x=.43+.28*Math.sin(i*.11),y=.48+.32*Math.cos(i*.17),s=pixelClip(parts,x,y);
 const mask=new Uint8Array(88*114);
 if(s===clearClip)mask.fill(1);
 else for(const m of s.matchAll(/M(-?\d+) (-?\d+)h1v(\d+)h-1Z/g)){
   const first=(+m[1]+44)*114+(+m[2]+108);
   mask.fill(1,first,first+Number(m[3]));
 }
 const depth=furnitureDepth(parts,(x-y)*ISO.hw-44,(x+y)*ISO.hh-108,88,114,1);
 for(let col=0;col<88;col++)for(let row=0;row<114;row++){
   const z=depth[row*88+col],limit=(x+y)*ISO.hw+1.5;
   if(Math.abs(z-limit)>1e-4)assert.equal(mask[col*114+row],Number(z<=limit));
 }
}
const clear=pixelClip([], .5,.5);
assert.equal(pixelClip([[.3,.45,.3,.45,0,60]],.5,.5),clear);
assert.notEqual(pixelClip([[.53,.59,.53,.59,0,60]],.5,.5),clear);
""").encode())

def check_floor_motion():
    import math
    import shutil
    import subprocess
    from comm.room_navigation import STEP, motion
    from comm.room_world import snapshot
    from pages.room_controls import CONTROLS_JS
    with tempfile.TemporaryDirectory() as tmp:
        store = RoomStore(tmp)
        room = store.current_room()
        world = snapshot(store, room)
        x, y, _ = world['actors']['user']['anchor']
        path = [[x+STEP*i, y] for i in range(1, 5)]
        cmd = dict(version=1, room_id=room['id'], start=[x,y], path=path, facing=[1,0])
        assert not motion(store, dict(cmd, path=[[.99,.99]]))['ok']
        assert not motion(store, dict(cmd, room_id='wrong'))['ok']
        assert motion(store, cmd)['ok']
        assert not motion(store, cmd)['ok']
        after = snapshot(store, room)['actors']['user']
        assert math.dist(after['anchor'][:2], path[-1])<1e-8 and after['facing']==(1,0)
        store.move_position('user', '门边')
        assert not store.actor_poses
        if shutil.which("node"):
            js = CONTROLS_JS.split('const roomControls=')[0] + 'const w='+json.dumps(world)+';'
            js += r"""
const assert=require("node:assert/strict");
const p=w.actors.user.anchor;
for(const key of [[1,0],[0,1],[-1,0],[0,-1],[1,1]]){
  const q=floorStep(w,p,key);
  assert(Math.abs(Math.hypot(q[0]-p[0],q[1]-p[1])-1.5/w.room_m/60)<1e-7);
}
assert(!floorFree(w,-.1,.5));
for(const obj of Object.values(w.furniture)){
  const [l,r,t,b]=obj.bounds;
  if(obj.collision)assert(!floorFree(w,(l+r)/2,(t+b)/2));
}
"""
            subprocess.run(['node'],input=js.encode(),check=True)

def check_floor_routes():
    import math
    from pathlib import Path
    from comm.room_navigation import STEP, plan, route, segment, motion, saved_poses
    from comm.room_migration import discard_motion
    from comm.room_world import snapshot
    with tempfile.TemporaryDirectory() as tmp:
        s = RoomStore(tmp)
        s.save()
        raw = Path(s.path).read_bytes()
        room = s.current_room()
        scene = snapshot(s,room)
        start = scene['actors']['user']['anchor'][:2]
        base = dict(version=1, room_id=room['id'])
        assert not plan(s,dict(base,goal=[.84,.2]))['ok']
        assert not plan(s,dict(base,furniture_id='missing'))['ok']
        for fid in scene['furniture']:
            result = plan(s,dict(base,furniture_id=fid))
            assert result['ok'], (fid,result)
            prev = start
            for p in result['path']:
                assert segment(scene,prev,p)
                prev = p
        test = dict(scene,furniture={'block':dict(bounds=(.4,.6,.2,.7),collision=True)})
        path = route(test,(.2,.4),(.8,.4))
        assert len(path)>=3 and all(segment(test,a,b) for a,b in zip([(.2,.4)]+path,path))
        test['furniture']['block']['bounds'] = (.4,.6,0,1)
        assert not route(test,(.2,.4),(.8,.4))
        chair = next(k for k,o in scene['furniture'].items() if o['kind']=='chair')
        trip = plan(s,dict(base,furniture_id=chair))
        pts = []
        prev = start
        for p in trip['path']:
            n = max(1,math.ceil(math.dist(prev,p)/STEP))
            pts.extend([[a+(b-a)*i/n for a,b in zip(prev,p)] for i in range(1,n+1)])
            prev = p
        while pts:
            batch,pts = pts[:8],pts[8:]
            cmd = dict(base,start=start,path=batch,facing=[1,0],stop=not pts,arrived=None if pts else chair)
            assert motion(s,cmd)['ok']
            start = batch[-1]
        assert s.position_of('user')==scene['furniture'][chair]['label'] and 'user' not in s.seats
        assert Path(s.path+'.pre-motion.bak').read_bytes()==raw
        loaded = RoomStore(tmp)
        after = snapshot(loaded,loaded.current_room())['actors']['user']
        assert math.dist(after['anchor'][:2],start)<1e-7 and after['posture']=='stand'
        assert loaded.actor_poses==s.actor_poses
        assert not saved_poses(s,{'user':dict(s.actor_poses['user'],xy=[.84,.2])})
        data = json.loads(Path(s.path).read_bytes())
        assert 'actor_poses' not in discard_motion(data) and 'actor_poses' in data
        loaded.save()
        old = s.actor_poses.copy()
        assert not motion(s,dict(base,start=start,path=[],facing=[1,0],stop=True))['ok']
        assert s.actor_poses==old and Path(s.path+'.pre-motion.bak').read_bytes()==raw

def check_floor_input():
    """回放剖面控制器，使用虚拟时钟与本地动作回执。"""
    import shutil
    import subprocess
    from pages.room_controls import CONTROLS_JS
    if not shutil.which('node'):
        return
    from pages.room_scene import VIEW_JS
    harness = r"""
const assert=require('node:assert/strict');
const events={}, calls=[], frames=new Map(), draws=[];
let id=0, time=0, viewMode='iso', menu=false, view;
const listen=(name,fn,options)=>{if(options!==true)events[name]=fn};
const root={querySelector:()=>null,setAttribute:(k,v)=>view=v,
  insertBefore:()=>{},getScreenCTM:()=>({a:1,inverse:()=>null})};
const stage={addEventListener:listen,focus(){document.activeElement=stage},dataset:{},
  querySelector:()=>root,setAttribute:()=>{},setPointerCapture:()=>{}};
const window={addEventListener:listen}, document={activeElement:stage,getElementById:()=>stage,
  querySelector:()=>menu,addEventListener:listen,createElementNS:()=>({setAttribute(){},style:{},append(){}})};
class DOMPoint{constructor(x,y){this.x=x;this.y=y} matrixTransform(){return this}}
const RoomScene={move:(s,x,y,f,m)=>draws.push([x,y,m]),iso:(x,y)=>[410+320*(x-y),164+168*(x+y)],
 floorPoint:(u,v)=>[(u-410)/640+(v-164)/336,(v-164)/336-(u-410)/640]};
function requestAnimationFrame(fn){frames.set(++id,fn);return id}
function cancelAnimationFrame(id){frames.delete(id)}
const fetchState=()=>{}, showToast=()=>{};
const STATE={room:{id:'a'},objects:{furniture:[{id:'desk',near:true}]}};
let position=[.5,.5], stand, rises=0;
const plans=[];
async function doAction(p){
  if(p.type==='object_action'){
    assert.equal(p.action,'stand');rises++;
    await roomControls.settle();
    return stand();
  }
  if(p.type==='plan_floor'){
    plans.push(p);
    return {ok:true,start:position,path:[p.goal||[.7,.5]],furniture_id:p.furniture_id};
  }
  assert.deepEqual(p.start,position);
  calls.push(p);position=p.path.at(-1)||position;return {ok:true,seq:p.seq};
}
async function advance(n){
  for(let k=0;k<n;k++){
    time+=17;
    for(const [i,f] of [...frames]){frames.delete(i);f(time)}
    await Promise.resolve();
  }
}
const key=(code,extra={})=>events.keydown({code,target:stage,preventDefault(){},...extra});
"""
    playback = r"""
(async()=>{
 let opened=0;
 const st={room:{id:'a'},world:{room_m:5.2,version:1,issues:[],furniture:{desk:{label:'desk'}},
   actors:{user:{posture:'stand',anchor:[.5,.5,0],facing:[0,1],radius_m:.208}}}};
 roomControls.sync(st);
 key('KeyW',{isComposing:true});key('KeyW',{ctrlKey:true});key('KeyA',{target:{}});
 menu=true;key('ArrowUp');menu=false;await advance(3);assert(!draws.length);
 key('KeyW');await advance(10);events.blur();await roomControls.settle();
 assert(calls.at(-1).stop);assert(position[0]<.5&&position[1]<.5);
 assert.equal(frames.size,0);
 const before=view;
 const touch=(pointerId,x)=>({pointerId,pointerType:'touch',clientX:x,clientY:270,button:0});
 events.pointerdown(touch(1,300));events.pointerdown(touch(2,400));
 events.lostpointercapture({...touch(1,300),target:root});
 events.pointermove(touch(2,500));assert.equal(+view.split(' ')[2],342);
 events.pointerup(touch(1,300));events.pointercancel(touch(2,500));
 key('Home');assert.equal(view,before);
 for(let q=0;q<4;q++){
   const p=floorStep(st.world,[.5,.5],[0,-1],q);
   const [x,y]=RoomView.turn(q,p);
   assert(x<.5&&y<.5&&Math.abs(x-y)<1e-8);
 }
 events.wheel({deltaY:-100,clientX:410,clientY:270,preventDefault(){}});
 assert.notEqual(view,before);key('Home');assert.equal(view,before);
 await roomControls.approach('desk',null,()=>opened++);await advance(4);key('KeyA');await advance(3);
 events.keyup({code:'KeyA'});await roomControls.settle();
 assert(!calls.some(c=>c.arrived));
 assert.equal(opened,0);
 await roomControls.approach('desk',null,()=>opened++);await advance(4);
 roomControls.rotate();stage.dataset.quarter='1';roomControls.sync(st);await advance(96);
 assert.equal(opened,1);await roomControls.settle();
 key("Tab");await roomControls.approach("desk",()=>assert.fail("legacy teleport"));key("Tab");
 assert.deepEqual(position,[.7,.5]);assert.equal(calls.at(-1).arrived,'desk');
 // 椅子、床上的锚点不是脚点。起身完成后只能从回执提供的出口走起。
 const me=st.world.actors.user;
 function rest(posture){
   Object.assign(me,{posture,location:{kind:'support'},anchor:[.84,.2,.55]});
   roomControls.sync(st);
 }
 stand=()=>{
   position=[.5,.5];
   Object.assign(me,{posture:'stand',location:{kind:'floor'},anchor:[...position,0]});
   roomControls.sync(st);return {ok:true};
 };
 stage.dataset.quarter='0';
 rest('lie');
 events.click({clientX:442,clientY:348.8,button:0,target:{closest:()=>null}});
 await advance(80);
 assert.equal(rises,1);assert(Math.hypot(position[0]-.6,position[1]-.5)<1e-8);
 rest('lean');await roomControls.approach('desk',null,()=>opened++);await advance(80);
 assert.equal(opened,2);assert.equal(calls.at(-1).arrived,'desk');
 rest('sit');key('KeyW');events.keyup({code:'KeyW'});await advance(20);
 assert(position[0]<.5&&position[1]<.5);assert.equal(frames.size,0);
 rest('recline');key('KeyW');key('KeyD');events.keyup({code:'KeyW'});await advance(20);
 events.keyup({code:'KeyD'});await roomControls.settle();
 assert(position[0]>.5&&position[1]<.5);assert.equal(rises,4);
 rest('lie');const count=plans.length;
 await Promise.all([roomControls.near('npc'),roomControls.sit('chair','seat','sit')]);
 assert.equal(rises,5);assert.equal(plans.length,count+1);
 assert.equal(plans.at(-1).slot_id,'seat');assert.equal(plans.at(-1).furniture_id,'chair');
 await roomControls.settle();
 rest('sit');const cancelled=roomControls.near('npc');key('Escape');await cancelled;
 assert.equal(plans.length,count+1);assert.equal(frames.size,0);
 rest('lie');stand=()=>({ok:false});await roomControls.near('npc');
 assert.equal(plans.length,count+1);assert.equal(me.posture,'lie');
 STATE.occupants=[{id:'npc',anchor:{x:.3,y:.4,z:4}}];
 st.world.actors.npc={posture:'stand',anchor:[.3,.4,0],map_anchor:{x:.3,y:.4,z:4}};
 const move=seq=>roomControls.motion({seq,room_id:'a',moves:{npc:{xy:[.34,.41],facing:[1,0]}}});
 move(2);await advance(6);move(1);
 assert.deepEqual(STATE.occupants[0].anchor,{x:.34,y:.41,z:4});
 assert.deepEqual(st.world.actors.npc.map_anchor,STATE.occupants[0].anchor);
 roomControls.rotate();roomControls.sync(st);assert.equal(frames.size,0);
 assert(calls.every((c,i)=>c.path.length<=32&&(!i||c.seq>calls[i-1].seq)));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    subprocess.run(['node'],input=(harness+VIEW_JS+CONTROLS_JS+playback).encode(),check=True)

def check_support_actions():
    import math
    import shutil
    import subprocess
    from comm.room_navigation import plan, motion, STEP
    from comm.room_world import snapshot
    from comm.room_support import complete, reserve, release, active
    with tempfile.TemporaryDirectory() as tmp:
        s=RoomStore(tmp)
        s.save()
        r=s.current_room()
        rid=r['id']
        base=dict(version=1,room_id=rid)
        def act(action, **kw):
            return s.object_action(rid,'user',dict(action=action,**kw),management=True,new_turn=True)
        def go(kind,posture):
            item=next(x for x in s.current_room()['layout']['items'] if x['kind']==kind)
            p=plan(s,dict(base,furniture_id=item['id'],slot_id='seat',posture=posture))
            assert p['ok'],p
            start=prev=p['start']
            steps=[]
            for end in p['path']:
                n=max(1,math.ceil(math.dist(prev,end)/STEP))
                steps.extend([[a+(b-a)*j/n for a,b in zip(prev,end)] for j in range(1,n+1)])
                prev=end
            while steps:
                batch, steps=steps[:8],steps[8:]
                result=motion(s,dict(base,start=start,path=batch,facing=[1,0],stop=not steps,
                                     arrived=None if steps else item['id']))
                assert result['ok'],result
                start=batch[-1]
            assert not s.seats
            assert complete(s,'user',p['claim'])['ok']
            assert not complete(s,'user',p['claim'])['ok']
            return snapshot(s,s.current_room())['actors']['user']
        piano=next(i for i in r['layout']['items'] if i['kind']=='piano')
        token=reserve(s,'user',rid,piano['id'],'seat')
        release(s,'user',token)
        assert not complete(s,'user',token)['ok']
        token=reserve(s,'user',rid,piano['id'],'seat')
        s._seat_claims['user']['expires']=0
        assert not active(s)
        token=reserve(s,'user',rid,piano['id'],'seat')
        piano['x']+=.01
        assert not complete(s,'user',token)['ok']
        piano['x']-=.01
        player=go('piano','sit')
        assert player['work']['kind']=='piano' and len(player['contacts']['working'])==2
        book=act('create',name='试读',template='book')['changes']['item_id']
        assert act('take',item_id=book,hand='left')['ok']
        held=snapshot(s,s.current_room())['actors']['user']
        assert held['contacts']['working']==['right']
        assert held['contacts']['points']['left_palm']!=player['contacts']['points']['left_palm']
        assert act('stand')['ok'] and not s.seats and s.actor_poses
        assert act('carry',item_id=book)['ok']
        bed=go('bed','lie')
        assert bed['contact']=='back' and act('posture',posture='recline')['ok']
        assert not act('posture',posture='fly')['ok']
        s=RoomStore(tmp)
        assert snapshot(s,s.current_room())['actors']['user']['posture']=='recline'
        with patch('comm.room_navigation.approaches',return_value=[]):
            assert act('stand')['code']=='NO_EXIT' and s.seats['user']['posture']=='recline'
        assert act('stand')['ok']
        # 旧位置存档只含家具标签，没有显式座位。起身后不能重新推断为坐卧。
        for kind in ('chair','bed','piano'):
            label=next(it['label'] for it in s.current_room()['layout']['items'] if it['kind']==kind)
            s.move_position('user',label)
            assert not s.seats and snapshot(s,s.current_room())['actors']['user']['location']['kind']=='support'
            assert act('stand')['ok']
            s=RoomStore(tmp)
            trip=plan(s,dict(base,goal=[.5,.56]))
            assert trip['ok'] and list(trip['start'])==s.actor_poses['user']['xy']
        if shutil.which('node'):
            from pages.room_pixel import PIXEL_JS
            from pages.room_scene import SCENE_JS
            from comm.room_space import ISO
            js=PIXEL_JS+SCENE_JS[SCENE_JS.index("  function furnitureDepth"):SCENE_JS.index("  function pixelClip")]
            js+='const ISO='+json.dumps(ISO)+',cases='+json.dumps([player,held,bed])+';'
            js+=r"""
const assert=require("node:assert/strict");
let count=0;
global.document={createElement:()=>({getContext:()=>({fillRect(...a){
  assert(a.every(Number.isFinite));count++;
},drawImage(...a){assert(a[0]&&a.slice(1).every(Number.isFinite));},
 save(){},restore(){},beginPath(){},rect(...a){assert(a.every(Number.isFinite))},clip(){clips++}}),toDataURL:()=>"ok"})};
let clips=0;
for(const pose of cases)for(const pixelModel of ['user','claudia','charlotte','gemina']){
 const sprite={pixelDir:RoomPixel.direction(pose.facing),pixelPose:pose,pixelModel};
 const iso=(x,y,z)=>[410+(x-y)*320,164+(x+y)*168-z];
 assert.equal(RoomPixel.supported(sprite,[],iso,ISO,furnitureDepth),"ok");
 const start=clips;
 assert.equal(RoomPixel.supported(sprite,[[.14,.2,.22,.48,0,96]],iso,ISO,furnitureDepth),"ok");
 assert.equal(clips-start,1+pose.contacts.props.length);
}
assert(count>100);
// 卧姿与床朝向一同转动；仅完整且未被个人资源覆盖的常服可使用整身卧姿。
const rest={naturalWidth:768,naturalHeight:1152};
const layers='bag bow cardigan earrings hairpin shirt shoes skirt tights watch'.split(' ');
const asleep={pixelModel:'claudia',pixelDir:'se',pixelPose:{...cases[2],appearance:{layers,artKey:'look'}}};
const pose=asleep.pixelPose;
assert(!RoomPixel.resting(asleep));
assert.throws(()=>RoomPixel.loadRest({...rest,naturalHeight:672}));
RoomPixel.loadRest(rest);
const before=JSON.stringify(asleep);
for(const [col,dir] of ['se','sw','ne','nw'].entries()){
 const art=RoomPixel.resting({...asleep,pixelDir:dir});
 assert.equal(art.image,rest);assert.equal(art.sx,col*192);assert.equal(art.sy,0);
}
for(const extra of [{pixelDir:'s'},{bound:true},{hand_links:[{side:'left'}]}])assert(!RoomPixel.resting({...asleep,...extra}));
for(const change of [{posture:'recline'},{appearance:{layers,missing:true}},{appearance:{layers:layers.slice(1)}},
 {contacts:{...pose.contacts,props:[{kind:'book',hands:['left']}]}}]){
 assert(!RoomPixel.resting({...asleep,pixelPose:{...pose,...change}}));
}
for(const kind of ['stand','sit']){
 RoomPixel.outfit('look',kind,Array(8).fill({width:96,height:112}));
 assert(!RoomPixel.resting(asleep));RoomPixel.clearOutfits();
}
const project=(x,y,z)=>[410+(x-y)*320,164+(x+y)*168-z];
const relax={naturalWidth:768,naturalHeight:2304};
assert.throws(()=>RoomPixel.loadRelax(rest));RoomPixel.loadRelax(relax);
for(const [posture,offset] of [['lean',6],['recline',0]]){
 const a={...asleep,pixelPose:{...pose,posture}};
 for(const [j,dir] of ['se','sw','ne','nw'].entries()){
  const tile=RoomPixel.resting({...a,pixelDir:dir});
  assert.equal(tile.image,relax);assert.equal(tile.sx,j*192);assert.equal(tile.sy,offset*192);
 }
 assert(!RoomPixel.resting({...a,bound:true}));
 assert(!RoomPixel.resting({...a,pixelPose:{...a.pixelPose,contacts:{...pose.contacts,props:[{kind:'book',hands:['left']}]}}}));
 RoomPixel.outfit('look','sit',Array(8).fill({width:96,height:112}));
 assert(!RoomPixel.resting(a));RoomPixel.clearOutfits();
}
// 深度计算调用次数区分重新绘制和缓存命中；换姿态、被面、遮挡和图集均应重绘。
let renders=0;
const renderDepth=(...args)=>{renders++;return furnitureDepth(...args)};
const still=(delta={},boxes=[])=>RoomPixel.stillFrame({...asleep,pixelPose:{...pose,...delta}},boxes,project,ISO,renderDepth);
still();still();assert.equal(renders,1);
still({appearance:{layers,covered:true}});still({posture:'recline'});
still({appearance:{layers:layers.slice(1)}});still({},[[0,1,0,1,0,24]]);
assert.equal(renders,5);
RoomPixel.loadRest(rest);still();assert.equal(renders,6);
RoomPixel.clearOutfits();still();assert.equal(renders,7);
// 混搭的坐姿与整身图以同一坐骨为原点。投影修正不回写关节或工作中的手。
const mixedCreate=document.createElement;
for(const posture of ['sit','lean','recline','lie']){
 const mixed={...asleep,pixelPose:{...pose,posture,appearance:{layers:layers.slice(1)}}};
 const actor={...mixed,anchor:{x:.5,y:.5}};
 assert(RoomPixel.canRender(actor));
 assert(!RoomPixel.canRender({...actor,pixelPose:{...actor.pixelPose,contacts:{points:{},props:[]}}}));
 const raw=JSON.stringify(mixed),pixels=[];
 document.createElement=()=>{const c=mixedCreate(),g=c.getContext(),fill=g.fillRect;
  g.drawImage=()=>assert.fail('混搭坐卧不得裁切站姿或拼接头像');
  g.fillRect=function(...args){fill(...args);if(this.fillStyle==='#402334')pixels.push(args)};
  c.getContext=()=>g;return c};
 RoomPixel.supported(mixed,[],project,ISO,furnitureDepth);
 assert.equal(JSON.stringify(mixed),raw);assert(pixels.length>30);
 const [px,py,pz]=pose.contacts.points.pelvis,base=project(...pose.anchor.slice(0,2),pose.anchor[2]*ISO.pixelsPerMetre);
 const [u,v]=project(px,py,pz*ISO.pixelsPerMetre);
 const x=Math.min(...pixels.map(p=>p[0])),y=Math.min(...pixels.map(p=>p[1]));
 if(posture==='lie')assert(Math.abs(Math.round(96+u-base[0])-x-52)<=1);
 else assert.equal(Math.round(96+v-base[1])-y,posture==='recline'?54:60);
 const first=pixels.splice(0);
 RoomPixel.supported({...mixed,pixelPose:{...mixed.pixelPose,appearance:{...mixed.pixelPose.appearance,
   visuals:[{slot:'headwear',v:1,template:'hat',color:'#6688aa'}]}}},[],project,ISO,furnitureDepth);
 assert.deepEqual(pixels.slice(0,first.length),first,'戴帽不能移动头颈');
}
document.createElement=mixedCreate;
const prevClips=clips,prevCount=count;
for(const lift of ['','inhale'])assert.equal(RoomPixel.supported(asleep,[[0,1,0,1,0,24]],project,ISO,furnitureDepth,0,lift),'ok');
assert.equal(clips-prevClips,2);assert.equal(count,prevCount);assert.equal(JSON.stringify(asleep),before);
// 被面只参与平躺的视觉层，不修改衣物、手部、承重锚点和原始姿势。
for(const dir of ['se','sw','ne','nw']){
 const a={...asleep,pixelDir:dir,pixelPose:{...pose,appearance:{layers,covered:true}}};
 const original=JSON.stringify(a),n=count;
 RoomPixel.supported(a,[],project,ISO,furnitureDepth);
 assert(count>n+500);assert.equal(JSON.stringify(a),original);
 const after=count;
 RoomPixel.supported({...a,pixelPose:{...a.pixelPose,posture:'recline'}},[],project,ISO,furnitureDepth);
 assert.equal(count,after);
}
// 演奏图按配装和方向取格。抬腕不重解码，不接管已占用的手。
assert.throws(()=>RoomPixel.loadKeys(relax));RoomPixel.loadKeys(rest);
const make=document.createElement,reads=[],outputs=[];
document.createElement=()=>{
 const c=make(),ctx=c.getContext();
 ctx.getImageData=()=>({data:new Uint8ClampedArray(192*192*4)});
 ctx.createImageData=ctx.getImageData;ctx.putImageData=()=>outputs.push(1);
 ctx.drawImage=(im,...a)=>{if(im===rest)reads.push(a.slice(0,2))};
 c.getContext=()=>ctx;return c;
};
const pianist={pixelDir:'nw',pixelModel:'claudia',pixelPose:{...cases[0],appearance:{layers,playing:true}}};
const savedPose=JSON.stringify(pianist);
for(const side of ['','left','right'])RoomPixel.supported(pianist,[],project,ISO,furnitureDepth,0,side);
assert.deepEqual(reads,[[576,0]]);assert.equal(outputs.length,3);assert.equal(JSON.stringify(pianist),savedPose);
RoomPixel.supported({...pianist,pixelPose:{...pianist.pixelPose,contacts:cases[1].contacts}},[],project,ISO,furnitureDepth);
assert.equal(outputs.length,3);document.createElement=make;
global.matchMedia=()=>({matches:true});
const node={tagName:'image',setAttribute(){}};
const props=[{kind:'book',opened:false,hands:['right']}];
const paint=()=>RoomPixel.play(node,'sw',false,'gemina',props);
paint();
const first=count;
paint();
assert.equal(count,first);
props[0].hands=['left'];
paint();
assert(count>first);
const second=count;
props[0].opened=true;
paint();
assert(count>second);
"""
            subprocess.run(['node'],input=js.encode(),check=True)

def check_local_plans():
    from comm.room_plans import LocalPlans, reading_choices, Rejected
    from comm.room_navigation import motion, STEP, plan
    from comm.room_world import snapshot
    from comm.room_objects import menu
    from comm.room_support import active, reserve
    from comm.room_actor_actions import options
    import math
    with tempfile.TemporaryDirectory() as tmp:
        s=RoomStore(tmp)
        a,b='Claudia.txt','Gemina.txt'
        s.sync_personas([(a,'Claudia'),(b,'Gemina')])
        rid='my_home'
        s.occupants[a]=s.occupants[b]=rid
        s.positions[a]='门边'
        s.positions[b]='墙边'
        ids={i['kind']:i['id'] for i in s.current_room()['layout']['items']}
        loc=dict(state='contained',room_id=rid,furniture_id=ids['bookshelf'],slot_id='contain')
        s.objects['text']=dict(template='book',owner='user',name='试读',id='text',
                               location=loc.copy(),bookmarks={a:8})
        s.save()
        tasks=LocalPlans(s)
        goal=next(reading_choices(s,rid,menu(s,a,rid,{})['furniture']))
        assert goal in json.loads(options(s,a,rid,{}))['actions']
        tasks.begin(a,goal)
        assert active(s)[a]['slot_id']==goal['slot_id']
        try:
            reserve(s,'user',rid,goal['furniture_id'],goal['slot_id'])
            raise AssertionError('允许重复预占')
        except Rejected as e:
            assert e.code=='FULL'
        assert not plan(s,dict(version=1,room_id=rid,furniture_id=ids['chair'],slot_id='seat'))['ok']
        tasks.cancel(a)
        assert not active(s) and not s.seats and s.objects['text']['location']==loc
        tasks.begin(a,goal)
        s.objects['text']['location']=dict(state='carried',holder='user')
        for _ in range(120):
            result=tasks.tick()
            if not tasks.tasks:
                break
        assert a in result['errors'] and not active(s)
        assert s.objects['text']['location']==dict(state='carried',holder='user')
        s.objects['text']['location']=loc.copy()
        s.move_position(a,'门边')
        tasks.begin(a,goal)
        tasks.begin(b,dict(action='walk',furniture_id=ids['bed']))
        # 第三人走向床边时，用户走到钢琴，阅读者从书架走到书桌椅。
        from comm.room_support import complete
        base=dict(version=1,room_id=rid)
        bench=plan(s,dict(base,furniture_id=ids['piano'],slot_id='seat'))
        assert bench['ok']
        steps=[]
        prev=start=bench['start']
        for end in bench['path']:
            n=max(1,math.ceil(math.dist(prev,end)/STEP))
            steps.extend([[u+(v-u)*j/n for u,v in zip(prev,end)] for j in range(1,n+1)])
            prev=end
        for _ in range(160):
            if steps:
                batch,steps=steps[:5],steps[5:]
                assert motion(s,dict(base,facing=[-1,0],path=batch,start=start,stop=not steps,
                                     arrived=ids['piano'] if not steps else None))['ok']
                start=batch[-1]
                if not steps:
                    assert complete(s,'user',bench['claim'])['ok']
            result=tasks.tick()
            assert not result['errors'], result
            if not tasks.tasks:
                break
        assert not tasks.tasks and not active(s)
        assert s.seats[a]['furniture_id']==ids['chair'] and s.position_of(b)=='床'
        loaded=RoomStore(tmp)
        obj=loaded.objects['text']
        assert obj['location']['holder']==a and obj['location']['open'] and obj['bookmarks'][a]==8
        assert loaded.seats[a]['slot_id']=='seat'
        assert loaded.seats['user']['furniture_id']==ids['piano']
        assert len(snapshot(loaded,loaded.current_room())['actors']['user']['contacts']['working'])==2
        assert loaded.object_action(rid,'user',dict(action='stand'))['ok']
        assert not loaded._seat_claims
        assert loaded.object_action(rid,a,dict(action='stand'))['ok']
        tasks=LocalPlans(loaded)
        tasks.begin(a,dict(action='seat_at',furniture_id=ids['chair'],slot_id='seat'))
        loaded.current_room()['layout']['items'][0]['x']+=.01
        assert a in tasks.tick()['errors'] and not active(loaded) and not loaded.seats
        assert loaded.objects['text']['location']['holder']==a

    with tempfile.TemporaryDirectory() as tmp:
        s=RoomStore(tmp)
        s.sync_personas([(a,'Claudia')])
        s.occupants[a]=rid
        for actor,x in (('user',.42),(a,.55)):
            s.positions[actor]='房间中央'
            s.actor_poses[actor]=dict(room_id=rid,label='房间中央',xy=[x,.54],facing=[0,1])
        assert not s.hold_hand('user','left',a)
        scene=snapshot(s,s.current_room())
        assert abs(scene['companions'][a][0]-.13)<1e-6
        first=scene['actors']['user']['anchor'][:2]
        cmd=dict(version=1,room_id=rid,start=first,path=[[first[0]+STEP,first[1]]],facing=[1,0],stop=True)
        assert motion(s,cmd)['ok']
        assert abs(s.actor_poses[a]['xy'][0]-.55-STEP)<1e-7
        # 同行者先撞到床，双方都必须停止。
        s.actor_poses[a]['xy']=[.669,.32]
        s.actor_poses['user']['xy']=[.539,.32]
        cmd.update(start=[.539,.32],path=[[.539+STEP,.32]])
        assert not motion(s,cmd)['ok'] and s.actor_poses['user']['xy']==[.539,.32]
        assert s.holding_of('user','left')==a
        s.release_hand('user','left')
        s.objects['prop']=dict(id='prop',template='item',owner='user',name='试验',
                               location=dict(state='in_hand',holder='user',hands=['right']))
        give=dict(action='give',target_id=a,item_id='prop')
        assert s.object_action(rid,'user',give,confirm=lambda *_:False)['code']=='CONSENT_DECLINED'
        assert s.objects['prop']['location']['holder']=='user'
        s.actor_poses[a]['xy']=[.22,.6]
        assert s.object_action(rid,'user',give,confirm=lambda *_:True)['code']=='ITEM_UNREACHABLE'
        assert plan(s,dict(room_id=rid,version=1,near_actor=a))['ok']

def check_room_calls():
    import math
    from itertools import combinations
    from comm.room_conversation import addressed
    from comm.room_plans import LocalPlans, Task, geometry, Rejected
    from comm.room_support import within_reach
    from comm.room_world import snapshot
    a,b,c = people = ('Claudia.txt','Gemina.txt','Charlotte.txt')
    names = {a:'Claudia（克劳迪娅）',b:'Gemina',c:'Charlotte'}
    rid = 'my_home'

    def advance(stop):
        for _ in range(170):
            clock[0]+=.08
            result = plans.tick()
            assert not result['errors'],result
            scene = snapshot(s,s.current_room())
            assert not scene['issues']
            for x,y in combinations(scene['actors'].values(),2):
                assert math.dist(x['anchor'][:2],y['anchor'][:2])>=.08-1e-7
            if stop():
                return
        raise AssertionError('人物未完成交谈站位')

    for posture in ('lie','recline',None):
        with tempfile.TemporaryDirectory() as tmp:
            s=RoomStore(tmp)
            s.sync_personas([(a,names[a])])
            s.occupants[a],s.positions[a]=rid,'床'
            if posture:
                bed=next(i for i in s.current_room()['layout']['items'] if i['kind']=='bed')
                assert s.object_action(rid,a,dict(action='sit',furniture_id=bed['id'],slot_id='seat',posture=posture))['ok']
            clock=[0.]
            plans=LocalPlans(s,lambda:clock[0])
            plans.call_user(a,True)
            advance(lambda:plans.tasks[a].phase=='chat')
            assert a not in s.seats and within_reach(s,a,'user')

    # 夹在书架与书桌之间的衣柜：后来者若先到会封住另一人的唯一转角。
    with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='day'):
        s=RoomStore(tmp)
        s.sync_personas(list(names.items()))
        for aid,label in zip((a,c,b),('门边','墙边','书架')):
            s.occupants[aid],s.positions[aid]=rid,label
        clock=[0.]
        plans=LocalPlans(s,lambda:clock[0])
        for aid,schedule in zip((a,c,b),('idle','idle','rest')):
            assert plans.begin_idle(aid,schedule)
        advance(lambda:all(t.phase=='pastime' for t in plans.tasks.values()))
        s.move_position('user','衣柜')
        s.actor_poses['user']=dict(room_id=rid,label='衣柜',xy=[.2022,.172],facing=[0,-1])
        for aid in (a,c,b):
            plans.call_user(aid,True)
        advance(lambda:all(t.phase=='chat' for t in plans.tasks.values()))
        assert len(plans.tasks)==3 and all(within_reach(s,aid,'user') for aid in people)
        assert RoomStore(tmp).actor_poses==s.actor_poses

    for case in ('center','door','cross','opposite','move','same'):
        with tempfile.TemporaryDirectory() as tmp:
            s = RoomStore(tmp)
            s.sync_personas(list(names.items()))
            for aid,label in zip(people,('门边','墙边','书架')):
                s.occupants[aid],s.positions[aid] = rid,label
            clock = [0.]
            plans = LocalPlans(s,lambda:clock[0])
            s.save()
            if case in ('opposite','cross'):
                # 两条已下发路径随后相交：后发者必须等候或移到侧边。
                ids = {i['kind']:i['id'] for i in s.current_room()['layout']['items']}
                endpoints = [((.24,.72),(.76,.72)),((.76,.72),(.24,.72)) if case=='opposite'
                             else ((.50,.94),(.50,.46))]
                for who,(start,end) in zip((a,b),endpoints):
                    s.positions[who]='房间中央'
                    s.actor_poses[who]=dict(xy=list(start),facing=[1,0],label='房间中央',room_id=rid)
                    plans.tasks[who]=Task(who,rid,geometry(s.current_room()),ids['desk'],path=[end],last=start)
                if case=='cross':
                    s.actor_poses['user']=dict(xy=[.73,.54],facing=[1,0],label='房间中央',room_id=rid)
                later=plans.tasks[b]
                advance(lambda:all(t.phase=='contact' for t in plans.tasks.values()))
                assert later.yields and all(math.dist(s.actor_poses[who]['xy'],p[1])<1e-6
                                            for who,p in zip((a,b),endpoints))
                continue
            if case=='same':
                fid=next(i['id'] for i in s.current_room()['layout']['items'] if i['kind']=='bed')
                for who in (a,b):
                    plans.begin(who,dict(action='walk',furniture_id=fid))
                assert math.dist(plans.tasks[a].path[-1],plans.tasks[b].path[-1])>=.085
                advance(lambda:not plans.tasks)
                assert s.position_of(a)==s.position_of(b)=='床'
                continue
            if case=='door':
                s.move_position('user','门边')
                s.move_position(a,'房间中央')
            page = object.__new__(RoomPage)
            page.store,page._plans,page._visible = s,plans,True
            page._actor_reply_queue,page._chain_cooldown = [],{}
            page._actor_name,page._persona_names = lambda *_:'你',lambda:names
            page.refresh,page._wake_plans,page._queue_actor_replies = MagicMock(),MagicMock(),MagicMock()
            page._build_web_state = lambda:{}
            page._var_volume = SimpleNamespace(get=lambda:'normal')
            page.comm = MagicMock()
            page._schedule_status_map = lambda *_:{a:'focus'}
            call = dict(type='call_near',actor_id=a,room_id=rid,expected_revision=s.action_revision)
            assert not page._handle_web_action(call)['ok'] and not plans.tasks
            page._schedule_status_map = lambda *_:{}
            assert not page._handle_web_action(dict(call,room_id='old'))['ok']
            assert not page._handle_web_action(dict(call,expected_revision=-1))['ok']
            assert addressed('克劳迪娅，过来一下！',[a],people,names)==([a],True)
            assert addressed('Claudia 和 Gemina 过来',[a,b],people,names)==([a,b],True)
            assert addressed('过来一下',[],[b],names)==([b],True)
            for msg in ('过来一下','Claudia不要过来','她说Claudia过来一下','如果 Claudia 过来呢'):
                assert not addressed(msg,summon_targets(s,msg,names),people,names)[0]
            page._send_text('Claudia！')
            assert list(plans.tasks)==[a] and plans.tasks[a].phase=='listen'
            if case=='move':
                page._send_text('过来一下')
                assert list(plans.tasks)==[a] and plans.tasks[a].phase=='answer'
                assert page._handle_web_action(dict(call,expected_revision=s.action_revision))['ok']
                advance(lambda:plans.tasks[a].phase=='walk')
                s.move_position('user','书架')
            else:
                page._send_text('大家都过来一下')
                assert len(plans.tasks)==3
            advance(lambda:all(t.phase=='chat' for t in plans.tasks.values()))
            scene=snapshot(s,s.current_room())
            user=scene['actors']['user']
            for aid in plans.tasks:
                p=scene['actors'][aid]
                assert within_reach(s,aid,'user')
                assert math.dist(p['anchor'][:2],user['anchor'][:2])>=.092
                assert sum((v-u)*f for u,v,f in zip(p['anchor'],user['anchor'],p['facing']))>.09
            assert RoomStore(tmp).actor_poses==s.actor_poses
            clock[0]+=9
            plans.tick(talking={a})
            assert list(plans.tasks)==[a]
            clock[0]+=9
            assert plans.tick()['refresh'] and not plans.tasks


def check_room_life():
    from comm.room_plans import LocalPlans
    from comm.room_support import active, reserve
    from comm.room_renovation import add_furniture
    from comm.room_life import DURATION
    a,b,c = people = ('Claudia.txt','Gemina.txt','Charlotte.txt')
    rid = 'my_home'

    def setup(tmp):
        s = RoomStore(tmp)
        s.sync_personas([(i,i[:-4]) for i in people])
        for aid,label in zip(people,('门边','墙边','书架')):
            s.occupants[aid],s.positions[aid] = rid,label
        ids = {it['kind']:it['id'] for it in s.current_room()['layout']['items']}
        s.save()
        clock = [0.]
        return s,ids,LocalPlans(s,lambda:clock[0]),clock

    def advance(stop):
        for _ in range(180):
            clock[0]+=.08
            result=plans.tick()
            assert not result['errors'],result
            if stop():
                return
        raise AssertionError('自主活动没有按计划到达')

    for bench in (False,True):
        with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='day'):
            s,ids,plans,clock = setup(tmp)
            if bench:
                s.rooms[rid]=add_furniture(s.current_room(),'加一个琴凳')
                s.save()
            page=object.__new__(RoomPage)
            page.store,page._plans,page.comm,page.data_dir=s,plans,None,tmp
            page._persona_names=lambda:{i:i.split('.')[0] for i in s.occupants}
            page._var_volume=SimpleNamespace(get=lambda:'normal')
            page._room_action_status=lambda names:''
            page._standee_busy=page._generating_map=page._snapshot_busy=False
            page._renovation=page._snapshot_result=page._snapshot_view=None
            page._room_ids=[]
            def actors():
                return page._build_web_state()['world']['actors']
            assert not plans.begin_idle('user','idle') and not plans.begin_idle(a,'focus')
            assert not plans.begin_idle(a,'sleep') and plans.begin_idle(a,'idle')
            assert actors()[a]['activity']=='走向钢琴' and a not in s.seats
            assert plans.tasks[a].life.kind=='piano' and a in active(s)
            assert plans.begin_idle(b,'idle') and plans.tasks[b].life.kind=='window'
            assert plans.begin_idle(c,'rest') and plans.tasks[c].life.kind=='rest'
            advance(lambda:all(t.phase=='pastime' for t in plans.tasks.values()))
            people_now=actors()
            assert not active(s) and s.position_of(a)==('琴凳' if bench else '钢琴')
            assert people_now[a]['work']['kind']=='piano' and len(people_now[a]['contacts']['working'])==2
            assert people_now[a]['appearance']['playing'] and people_now[b]['activity']=='看窗外'
            assert people_now[c]['appearance']['expression']=='sleep' and c in s.seats
            rev=s.action_revision
            clock[0]+=DURATION['window']+1
            with patch('comm.room_plans.snapshot',side_effect=AssertionError('静坐时不需要重算寻路')):
                assert plans.tick()['refresh'] and s.action_revision==rev
            assert b not in plans.tasks and not plans.begin_idle(b,'idle')
            clock[0]+=46
            assert plans.begin_idle(b,'idle') and plans.tasks[b].life.kind=='listen'
            assert actors()[b]['activity']=='听琴中'
            p=plans.tasks[a].life
            remain=p.due-clock[0]
            plans.call_user(a,False)
            plans.tick()
            assert b not in plans.tasks and p.left==remain and a in s.seats
            assert actors()[a]['activity']=='抬头倾听' and 'playing' not in actors()[a]['appearance']
            clock[0]+=12
            assert plans.tick()['refresh'] and p.due==clock[0]+remain
            assert actors()[a]['appearance']['playing']
            clock[0]+=remain+.2
            assert plans.tick()['refresh'] and not s.seats and not plans.tasks
            assert not RoomStore(tmp).seats

    with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='day'):
        s,ids,plans,clock = setup(tmp)
        assert plans.begin_idle(a,'rest')
        advance(lambda:plans.tasks[a].phase=='pastime')
        plans.cancel(a)
        assert a in s.seats and not plans.begin_idle(a,'idle')
        clock[0]+=50
        assert not plans.begin_idle(a,'idle') and a not in s.seats
        # 人工选择的座位不能被后来的系统步进接管。
        assert s.object_action(rid,a,dict(action='sit',furniture_id=ids['chair'],slot_id='seat'))['ok']
        clock[0]+=100
        assert not plans.begin_idle(a,'idle') and a in s.seats

    for case in ('night','listen','hidden','follow','hand','unreachable'):
        with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='day') as phase:
            s,ids,plans,clock = setup(tmp)
            if case=='unreachable':
                with patch('comm.room_plans.route',return_value=[]):
                    assert not plans.begin_idle(a,'idle') and not active(s) and not plans.tasks
                continue
            assert plans.begin_idle(a,'idle')
            if case=='night':
                phase.return_value='night'
                assert plans.tick()['refresh'] and not active(s) and not plans.tasks and not s.seats
                continue
            advance(lambda:plans.tasks[a].phase=='pastime')
            if case=='listen':
                assert plans.begin_idle(b,'idle') and plans.tasks[b].life.kind=='listen'
                s.move_position(b,'门边')
                assert plans.tick()['refresh'] and b not in plans.tasks and a in plans.tasks
                continue
            clock[0]+=13
            left=plans.tasks[a].life.due-clock[0]
            plans.suspend(a)
            assert not plans.tasks and a in s.seats and not active(s)
            clock[0]+=100
            assert not plans.resume(a,'focus')
            if case=='follow':
                s.following[a]='user'
            if case=='hand':
                s.objects['held']=dict(id='held',owner=a,template='item',name='手持',
                                       location=dict(state='in_hand',holder=a,hands=['left']))
            assert plans.resume(a,'idle')==(case=='hidden')
            if case=='hidden':
                assert plans.tasks[a].life.due==clock[0]+left
                assert not plans.tick()['refresh'] and a in s.seats
            else:
                assert a in s.seats and not plans.tasks

    for case in ('complete','stolen','full','closed','other','stop'):
        with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='day'):
            s,ids,plans,clock = setup(tmp)
            origin=dict(state='supported',room_id=rid,furniture_id=ids['desk'],slot_id='support')
            dest=dict(state='contained',room_id=rid,furniture_id=ids['bookshelf'],slot_id='contain')
            s.objects['note']=dict(id='note',name='笔记',template='book',owner=b if case=='other' else a,
                                   location=origin.copy(),bookmarks={a:4})
            s.save()
            assert plans.begin_idle(a,'idle')
            if case=='other':
                assert plans.tasks[a].life.kind!='tidy' and s.objects['note']['location']==origin
                continue
            assert plans.tasks[a].life.kind=='tidy'
            if case=='stolen':
                s.objects['note']['location']=dict(state='carried',holder=b)
                advance(lambda:not plans.tasks)
                assert s.objects['note']['location']['holder']==b
                continue
            advance(lambda:s.objects['note']['location'].get('holder')==a)
            assert s.position_of(a)=='书桌'
            if case=='closed':
                s.fixture_states[rid]={ids['bookshelf']:{'contain':{'open':False}}}
            elif case=='full':
                for i in range(12):
                    k=str(i)
                    s.objects[k]=dict(id=k,name=k,template='item',owner=b,location=dest.copy())
            elif case=='stop':
                plans.cancel(a)
            advance(lambda:not plans.tasks)
            saved=RoomStore(tmp).objects['note']
            assert saved['owner']==a and saved['bookmarks']=={a:4}
            if case=='complete':
                assert saved['location']==dest and s.position_of(a)=='书架'
            else:
                assert saved['location']['state']=='in_hand' and saved['location']['holder']==a
                clock[0]+=500
                assert not plans.begin_idle(a,'idle')

    with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='night'):
        s,ids,plans,clock = setup(tmp)
        reserve(s,'user',rid,ids['chair'],'seat')
        assert plans.begin_idle(a,'idle') and plans.tasks[a].life.kind=='rest'
        assert plans.tasks[a].fid==ids['bed'] and not plans.begin_idle(b,'idle')
        plans.call_user(a,True)
        assert set(active(s))=={'user'}
        advance(lambda:plans.tasks[a].phase=='chat')
        assert not s.seats and 'user' in active(s)


def check_idle_reading():
    from comm.room_plans import LocalPlans, Rejected
    from comm.room_support import active, reserve, release
    from comm.room_world import snapshot
    a,b,rid = 'Claudia.txt','Gemina.txt','my_home'

    def setup(tmp):
        s = RoomStore(tmp)
        s.sync_personas([(a,'Claudia'),(b,'Gemina')])
        s.occupants[a] = s.occupants[b] = rid
        s.positions[a],s.positions[b] = '门边','墙边'
        s.current_room()['lamp_mode'] = 'lamp'
        ids = {i['kind']:i['id'] for i in s.current_room()['layout']['items']}
        loc = dict(state='contained',room_id=rid,furniture_id=ids['bookshelf'],slot_id='contain')
        s.objects['text'] = dict(template='book',owner='user',name='试读',id='text',
                                 location=loc.copy(),bookmarks={a:8,b:2},pages=10)
        s.save()
        clock = [0.]
        return s,LocalPlans(s,lambda:clock[0]),clock,ids,loc

    def advance(stop):
        for _ in range(160):
            res = plans.tick()
            assert not res['errors'],res
            if stop():
                return
        raise AssertionError('未到达指定阅读阶段')

    with tempfile.TemporaryDirectory() as tmp, patch('comm.room_plans.phase_at',return_value='night'):
        s,plans,clock,ids,loc = setup(tmp)
        assert not plans.begin_idle_read(a,'sleep') and not plans.begin_idle_read(a,'focus')
        s.current_room()['lamp_mode'] = 'off'
        assert not plans.begin_idle_read(a,'idle')
        s.switches[rid] = {ids['desk']:{'台灯':True}}
        reserve(s,'user',rid,ids['chair'],'seat')
        assert not plans.begin_idle_read(a,'idle')
        release(s,'user')
        assert plans.begin_idle_read(a,'rest')
        assert not plans.begin_idle_read(b,'idle')
        try:
            plans.begin(b,dict(action='read_at',furniture_id=ids['chair'],slot_id='seat',item_id='text'))
            raise AssertionError('不应重复领同一本书')
        except Rejected as exc:
            assert exc.code=='BUSY'
        plans.cancel(a)
        assert not active(s) and s.objects['text']['location']==loc
        assert plans.begin_idle_read(a,'idle')
        advance(lambda: plans.tasks[a].reading.page==8)
        prop = snapshot(s,s.current_room())['actors'][a]['contacts']['props'][0]
        assert prop['kind']=='book' and prop['opened'] and prop['hands']
        before = s.action_revision
        clock[0] = 44
        with patch('comm.room_plans.snapshot',side_effect=AssertionError('静坐期间不需重建场景')):
            assert not plans.tick()['refresh'] and s.action_revision==before
        clock[0] += 3600
        plans.tick()
        assert s.objects['text']['bookmarks'][a]==9 and not plans.tick()['refresh']
        clock[0] += 45
        plans.tick()
        assert s.objects['text']['bookmarks'][a]==10
        clock[0] += 45
        advance(lambda:not plans.tasks)
        assert not s.seats and not active(s) and s.position_of(a)=='书架'
        assert not plans.begin_idle_read(a,'idle')
        saved = RoomStore(tmp).objects['text']
        assert saved['location']==loc and saved['bookmarks']=={a:10,b:2} and saved['owner']=='user'

    # 页面隐藏时释放预占，原处重新规划；已落座时保留本页剩余时间。变更优先于恢复。
    for case in ('walk','stolen','pause','page','dark','expired','manual'):
        with tempfile.TemporaryDirectory() as tmp,patch('comm.room_plans.phase_at',return_value='night'):
            s,plans,clock,ids,loc = setup(tmp)
            assert plans.begin_idle_read(a,'idle')
            if case in ('walk','stolen'):
                advance(lambda:s.objects['text']['location'].get('holder')==a)
            else:
                advance(lambda:plans.tasks[a].reading.page==8)
            clock[0]+=11
            plans.suspend(a)
            assert not plans.tasks and not active(s)
            if case=='stolen':
                reserve(s,'user',rid,ids['chair'],'seat')
            elif case=='page':
                assert s.object_action(rid,a,dict(action='read',item_id='text',page=4))['ok']
            elif case=='dark':
                s.current_room()['lamp_mode']='off'
            elif case=='manual':
                plans.cancel(a)
            rev = s.action_revision
            clock[0]+=901 if case=='expired' else 80
            assert plans.resume(a,'idle')==(case in ('walk','pause'))
            assert s.action_revision==rev and not plans.paused
            if case=='walk':
                assert a in active(s)
                advance(lambda:plans.tasks[a].reading.page==8)
            elif case=='pause':
                assert plans.tasks[a].reading.due==clock[0]+34
                assert not plans.tick()['refresh']
            else:
                assert not plans.tasks and s.objects['text']['location']['holder']==a
                assert s.objects['text']['bookmarks'][a]==(4 if case=='page' else 8)

    from pages.room_page import _listen_turn
    for x,y in ((1,0),(0,1),(-1,0),(0,-1)):
        who = dict(anchor=[0,0,0],facing=[x,y])
        assert _listen_turn(who,dict(anchor=[x,y]))==0
        assert _listen_turn(who,dict(anchor=[-y,x]))==1
        assert _listen_turn(who,dict(anchor=[y,-x]))==-1
    for case in ('talk','closed','full','hide','focus','lights','resume','cancel','replace','changed',
                 'called','occupied','stop_call','no_path','lost_page'):
        with tempfile.TemporaryDirectory() as tmp, patch('comm.room_plans.phase_at',return_value='night'):
            s,plans,clock,ids,loc = setup(tmp)
            page = object.__new__(RoomPage)
            page.store,page._plans,page._web_server = s,plans,None
            page._visible,page._destroyed = True,False
            page._plan_job,page._plan_schedule_at,page._auto_job = None,0.,None
            page._active_actor_id,page._actor_reply_queue = None,[]
            page._busy_actors,page._queued_actor_ids = set(),set()
            page.comm = SimpleNamespace(cfg={'room_npc_chat':True},room_viewing=True)
            page._sync_persona_rooms = page._sync_portrait_sidebar = page.refresh = lambda:None
            page._schedule_status_map = lambda *_:{a:'rest'}
            page.after,page.after_cancel = MagicMock(return_value='job'),MagicMock()
            with patch('pages.room_page.auto_step_plan',return_value=('system',a,rid)):
                page._on_auto_tick()
            assert page._plan_job and plans.tasks[a].reading.pages_left==3
            advance(lambda:s.objects['text']['location'].get('holder')==a)
            if case=='talk':
                s.note_phone_contact(a)
                advance(lambda:not plans.tasks)
            elif case=='hide':
                page.hide()
                assert not page.comm.room_viewing
            elif case=='focus':
                page._schedule_status_map = lambda *_:{a:'focus'}
                page._advance_plans()
            else:
                advance(lambda:plans.tasks[a].reading.page==8)
                page._advance_plans()
                assert page.after.call_args.args[0]==1000
                if case in ('called','occupied','stop_call','no_path','lost_page'):
                    clock[0] = 12
                    original = plans.tasks[a]
                    plans.call_user(a,False)
                    assert original.reading.remaining==33 and a in s.seats
                    if case=='no_path':
                        with patch('comm.room_plans.conversation_path',side_effect=Rejected('NO_PATH','不可达')):
                            assert page._call_near(a,True,{})=='不可达'
                        assert plans.tasks[a] is original and s.objects['text']['location']['open'] and a in s.seats
                        continue
                    plans.call_user(a,True)
                    assert plans.tasks[a].phase=='answer' and a in s.seats
                    advance(lambda:plans.tasks[a].phase=='stand_up')
                    assert a in s.seats and not s.objects['text']['location'].get('open')
                    advance(lambda:plans.tasks[a].phase=='chat')
                    assert not s.seats and not active(s)
                    if case=='stop_call':
                        plans.cancel(a)
                    elif case=='occupied':
                        reserve(s,'user',rid,ids['chair'],'seat')
                    clock[0]+=10
                    result=plans.tick()
                    if case in ('occupied','stop_call'):
                        assert not plans.tasks and not s.seats and not result['errors']
                        assert not s.objects['text']['location'].get('open')
                        assert s.objects['text']['location']['holder']==a
                        assert ('user' in active(s))==(case=='occupied')
                        continue
                    assert plans.tasks[a] is original and a in active(s)
                    if case=='lost_page':
                        assert s.object_action(rid,a,dict(action='read',item_id='text',page=5))['ok']
                        advance(lambda:not plans.tasks)
                        assert not active(s) and not s.seats and s.objects['text']['bookmarks'][a]==5
                        continue
                    advance(lambda:original.phase=='read' and not original.reading.reopening)
                    assert original.reading.due==clock[0]+33 and s.seats[a]['furniture_id']==ids['chair']
                    assert s.objects['text']['location']['open'] and s.objects['text']['bookmarks'][a]==8
                    clock[0]+=33
                    assert plans.tick()['refresh'] and s.objects['text']['bookmarks'][a]==9
                    continue
                if case in ('resume','cancel','replace','changed'):
                    rev = s.action_revision
                    clock[0] = 15
                    page._queued_actor_ids.add(a)
                    page._advance_plans()
                    reading = plans.tasks[a].reading
                    assert reading.remaining==30 and reading.resume_at==23
                    clock[0] = 100
                    page._queued_actor_ids.clear()
                    page._busy_actors.add(a)
                    page._advance_plans()
                    assert reading.resume_at==108 and s.action_revision==rev
                    page._busy_actors.clear()
                    if case=='resume':
                        clock[0] = 107
                        s.note_phone_contact(a)
                        page._advance_plans()
                        assert reading.resume_at==115
                        clock[0] = 115
                        page._advance_plans()
                        assert not reading.resume_at and reading.due==145 and s.action_revision==rev
                        clock[0] = 144
                        assert not plans.tick()['refresh']
                        clock[0] = 145
                        assert plans.tick()['refresh'] and s.objects['text']['bookmarks'][a]==9
                        clock[0] += 45
                        plans.tick()
                        clock[0] += 45
                        advance(lambda:not plans.tasks)
                        assert s.objects['text']['location']==loc and not s.seats
                    elif case=='replace':
                        intent = dict(action='walk',furniture_id=ids['bed'])
                        assert not page._begin_plan(a,dict(intent,expected_revision=rev-1))['ok']
                        assert not page._begin_plan(a,dict(intent,furniture_id='missing'))['ok']
                        assert plans.tasks[a].reading is reading
                        assert page._begin_plan(a,intent)['ok']
                        advance(lambda:not plans.tasks)
                        assert s.position_of(a)=='床' and s.objects['text']['location']['holder']==a
                    else:
                        if case=='changed':
                            assert s.object_action(rid,a,dict(action='read',item_id='text',page=4))['ok']
                        else:
                            plans.cancel(a)
                        clock[0] += 600
                        result = plans.tick()
                        assert (a in result['errors'])==(case=='changed') and not plans.tasks
                        assert s.objects['text']['bookmarks'][a]==(4 if case=='changed' else 8)
                        assert s.objects['text']['location']['open'] and a in s.seats
                    continue
                s.current_room()['lamp_mode'] = 'off'
                advance(lambda:plans.tasks[a].reading.returning)
                if case=='lights':
                    advance(lambda:not plans.tasks)
                    assert s.objects['text']['location']==loc and s.objects['text']['bookmarks'][a]==8
                    continue
                if case=='closed':
                    s.fixture_states[rid] = {ids['bookshelf']:{'contain':{'open':False}}}
                else:
                    for i in range(12):
                        key = '占位'+str(i)
                        s.objects[key] = dict(id=key,name=key,template='item',owner='user',location=loc.copy())
                for _ in range(120):
                    result = plans.tick()
                    if not plans.tasks:
                        break
                assert a in result['errors'],result
            assert not active(s) and not plans.tasks
            assert not s.perform_idle_system_step(a,'Claudia')
            assert s.objects['text']['location']['holder']==a and s.objects['text']['bookmarks'][a]==8
            assert RoomStore(tmp).objects['text']['location']['holder']==a


def check_daily_appearance():
    from comm.comm_room import RoomStore
    from comm.room_appearance import appearance
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        store = RoomStore(root)
        names = ('Charlotte', 'Gemina', 'Claudia')
        store.sync_personas([(n+'.txt', n) for n in names])
        for name, feature in zip(names, ('glasses', 'headphones', 'bow')):
            actor = name+'.txt'
            store.ensure_outfit(actor)
            before = store.outfit_of(actor)
            look = appearance(actor, before, '阅读')
            assert not look['missing'] and look['expression'] == 'focus'
            assert feature in look['layers'] and 'bag' in look['layers']
            assert not {'closed', 'book', 'pen', 'tablet_milk'}.intersection(look['layers'])
            assert before == store.outfit_of(actor)
            for action in ('close', 'open'):
                result = store.clothing_action(store.occupants[actor], actor,
                    dict(action=action, item_id=name.lower()+'_daily_cardigan'))
                assert result['ok'], result
                after = appearance(actor, store.outfit_of(actor))
                assert ('closed' in after['layers']) == (action == 'close')
            stripped = {part: [x for x in items if not x['id'].endswith('_bag')]
                        for part, items in before.items()}
            assert 'bag' not in appearance(actor, stripped)['layers']
            assert appearance(actor, {}, '睡觉')['missing']
            assert appearance(actor, {}, '睡觉')['expression'] == 'sleep'
        from comm.comm_wardrobe import preset_outfits
        forest, knight, nav = (p['outfit'] for p in preset_outfits('user'))
        for suit, feature in [(forest, 'forest_bag'), (knight, 'knight_coat'), (nav, 'nav_glasses')]:
            look = appearance('user', suit)
            assert look['model'] == 'user' and not look['missing'] and feature in look['layers']
            assert not {'forest_score_folder', 'nav_thermos', 'white_socks'}.intersection(look['layers'])
        assert 'knight_tie' not in appearance('user', knight)['layers']
        for outfit, key in ((knight, 'knight_tie'), (nav, 'nav_shirt')):
            assert 'closed' in appearance('user', outfit)['layers']
            next(x for x in outfit['body'] if x['id'].endswith(('_coat', '_jacket')))['closure'] = 'open'
            layers = appearance('user', outfit)['layers']
            assert 'closed' not in layers and key in layers
        forest['feet'] = forest['feet'][:1]
        assert 'forest_socks' in appearance('user', forest)['layers']
        assert appearance('user', {})['missing'] and appearance('user', {})['layers'] == []
        assert appearance('custom.txt', before) is None


def check_iso_cutaway(layout):
    """直接重放 SVG；统计同件家具内部和相邻家具间较近面被覆盖的采样点。"""
    import subprocess
    from pages.room_scene import SCENE_JS
    # 仅在测试副本中暴露深度查询和交接端点，不使用真实房间文件。
    script = SCENE_JS.replace('iso, viewport,', 'iso, viewport, furnitureDepth, animateExchange, seatChange, ISO,')
    script = script.replace('    const prop=b.prop||a.prop;', '    return [a,b];')
    start = script.index('    function labelY(')
    script += script[start:script.index('\n    if (mode !== "plan")',start)]
    js = 'global.window={};const layout='+json.dumps(layout)+';'+script+r"""
const assert=require('node:assert/strict');
const {iso,floorPoint,furnitureDepth}=window.RoomScene;
// 上移后遇到第二个标签继续寻找空间，不能挤出视图上边缘。
assert(labelY(100,100,40,[[98,98,150,118],[95,72,140,92]])<=50);
assert(labelY(100,22,40,[[100,15,150,50]])>=52);
assert.equal(labelY(100,100,40,[[160,98,200,118]]),100);
function node(ns,tag){
  return {tag:tag||ns,attrs:{},children:[],dataset:{},style:{},events:{},
    classList:{add(){},remove(){}},querySelector(){return null},querySelectorAll(){return []},
    appendChild(n){this.children.push(n);this.lastChild=n},append(...args){args.forEach(n=>this.appendChild(n))},
    getAttribute(k){return this.attrs[k]},setAttribute(k,v){assert(!/NaN|Infinity/.test(v));this.attrs[k]=v},
    addEventListener(k,f){this.events[k]=f}};
}
global.document={createElement:node,createElementNS:node};
function points(n){return n.attrs.points.split(' ').map(p=>p.split(',').map(Number))}
function depthErrors(boxes){
  const w=684,h=516,front=new Float32Array(w*h).fill(-Infinity),last=front.slice();
  for(const box of boxes){
    const depth=furnitureDepth([box],68-410,12-164,w,h,1);
    for(let i=0;i<depth.length;i++)if(Number.isFinite(depth[i])){
      front[i]=Math.max(front[i],depth[i]);last[i]=depth[i];
    }
  }
  let wrong=0;
  for(let i=0;i<front.length;i++)if(front[i]-last[i]>1)wrong++;
  return wrong;
}
// 两个不相交但投影重叠的实体：反序绘制必须能被检测出来。
const far=[.21,.35,.21,.35,0,92],near=[.36,.5,.36,.5,0,75];
assert.equal(depthErrors([far,near]),0);assert(depthErrors([near,far])>100);
const state={room:{id:'fixture'},layout,occupants:[],doors:[{locked:true,listening:true}]};
const before=JSON.stringify(state),samples=[];
for(let q=0;q<4;q++){
  const stage=node(),view=RoomView.scene(state,q);
  let clicked;
  window.RoomScene.render(stage,state,{mode:'iso',quarter:q,onClickFacility:hs=>clicked=hs.id});
  const layers=stage.children[0].children,layer=key=>layers.find(n=>n.attrs.class===key);
  const groups=[...layer('rs-wall-openings').children,...layer('rs-furniture').children,...layer('rs-cut-openings').children];
  const item=kind=>view.layout.items.find(it=>it.kind===kind);
  const group=kind=>groups.find(n=>n.attrs['data-token']===item(kind).token);
  for(const kind of ['window','door','board','bed','piano','chair','desk','wardrobe','bookshelf']){
    assert.equal(typeof group(kind)?.events.click,'function',kind+' missing at '+q);
  }
  const boxes=group('bed')._depthBoxes;
  assert(boxes.length>12);
  const tones=new Set();
  for(const [light,lamp_mode] of [['dawn','off'],['dusk','off'],['night','lamp'],['night','off'],['night','ceiling']]){
    const host=node();
    window.RoomScene.render(host,{...state,lamp_mode},{mode:'iso',quarter:q,light});
    const wash=host.children[0].children.find(n=>n.attrs.class==='rs-lighting-wash');
    assert.equal(wash.attrs['pointer-events'],'none');
    const tint=wash.children.find(n=>n.attrs.class==='rs-ambience');
    assert.equal(points(tint).length,6);tones.add(tint.attrs.fill);
    if(lamp_mode==='lamp')assert(wash.children.some(n=>n.attrs['clip-path']));
  }
  assert.equal(tones.size,5);
  for(const part of ['rs-keys','rs-score']){
    assert.equal(group('piano').children.some(n=>n.attrs.class===part),q<2,part+' at '+q);
  }
  const door=item('door');
  assert.equal(door.wall,['west','north','east','south'][q]);
  const doorGroup=group('door');
  const sill=doorGroup.children.find(n=>n.attrs.class==='rs-threshold');
  const [a,b]=points(sill),width=Math.abs(b[0]-a[0])/320;
  const center=floorPoint((a[0]+b[0])/2,(a[1]+b[1])/2+1);
  assert(Math.hypot(center[0]-door.x,center[1]-door.y)<.001);
  assert(doorGroup.children.some(n=>n.attrs.class==='rs-lock'));
  assert(doorGroup.children.some(n=>n.attrs.class==='rs-wave'));
  doorGroup.events.click({stopPropagation(){}});
  assert.equal(clicked,door.token);
  if(q>=2){
    assert(doorGroup.children.some(n=>n.attrs.class==='rs-door-ghost'));
    assert(layer('rs-cut-openings').children.includes(doorGroup));
    assert(doorGroup._depthBoxes.some(box=>box[5]===7));
  }
  if(['east','south'].includes(item('window').wall)){
    assert(group('window').children.some(n=>n.attrs.class==='rs-sill'));
    assert(group('board').children.some(n=>n.tag==='polygon'));
  }
  const rug=layer('rs-shell').children.find(n=>n.attrs.opacity==='0.92');
  const [r,,s]=points(rug),[x,y]=floorPoint((r[0]+s[0])/2,(r[1]+s[1])/2+.5);
  const [u,v]=RoomView.turn(q,[.45,.58]);
  samples.push([depthErrors(boxes),Number(width.toFixed(3)),Math.hypot(x-u,y-v)<.001]);
}
assert.equal(JSON.stringify(state),before);
samples.forEach(([errors,width,aligned])=>{
  assert.equal(errors,0,JSON.stringify(samples));
  assert.equal(width,.16,JSON.stringify(samples));
  assert(aligned,JSON.stringify(samples));
});
// 镜像布局、南墙钢琴、沙发和自定义琴凳：相机方向与家具朝向分开测试。
const mirrored=layout.items.map(it=>({...it,x:1-it.x,wall:it.wall==='west'?'east':it.wall}));
const mixed=[{kind:'sofa',token:'sofa',x:.48,y:.55,w:.34,h:.15,rot:180},
  {kind:'piano',token:'piano',wall:'south',x:.38,y:.92,w:.24,h:.14},
  {kind:'custom',token:'bench',x:.38,y:.758,w:.135,h:.075,rot:180,tint:'#302927',
    space:{height:.49},blocks:[[0,1,0,1,.40,.49],[0,.08,0,.08,0,.40],[.92,1,.92,1,0,.40]]}];
for(const items of [mirrored,mixed])for(let q=0;q<4;q++){
  const stage=node();
  window.RoomScene.render(stage,{...state,layout:{...layout,items}},{mode:'iso',quarter:q});
  const groups=stage.children[0].children.find(n=>n.attrs.class==='rs-furniture').children;
  const boxes=groups[0]._depthBoxes;
  const piano=groups.find(n=>n.attrs['data-token']===items.find(it=>it.kind==='piano').token);
  const visible=items===mixed?q===1||q===2:q>=2;
  assert.equal(piano.children.some(n=>n.attrs.class==='rs-keys'),visible);
  assert.equal(depthErrors(boxes),0,'mirrored or mixed layout at '+q);
}
// 三人靠近后再移动：标签保持避让、脚圈不盖家具、旧立牌始终保留。
for(let q=0;q<4;q++){
  const stage=node(), occupants=['Claudia','Charlotte','Gemina'].map((name,i)=>({
    id:name,name,is_me:i===0,anchor:{x:.32+.11*i,y:.55,z:4},standee_url:'sample.png'}));
  window.RoomScene.render(stage,{...state,occupants},{mode:'iso',quarter:q});
  const layers=stage.children[0].children,idx=key=>layers.findIndex(n=>n.attrs.class===key);
  assert(idx('rs-footprints')>=0&&idx('rs-footprints')<idx('rs-furniture'));
  const actors=layers[idx('rs-actors')].children;
  assert(actors.every(n=>n.foot&&n.foot!==n));
  for(const n of actors)assert(n.children.some(g=>g.children.some(i=>i.attrs.href==='sample.png')));
  const labels=layers[idx('rs-actor-labels')].children;
  actors[0].positionLabel(410,310);actors[1].positionLabel(420,315);actors[2].positionLabel(435,320);
  const rects=labels.map(label=>{
    const {x,y,width,height}=label.children[0].attrs;
    const [u,v]=label.attrs.transform.slice(10,-1).split(' ').map(Number);
    return [+x+u,+y+v,+x+u+Number(width),+y+v+Number(height)];
  });
  for(const [i,r] of rects.entries())for(const t of rects.slice(i+1))
    assert(r[2]<=t[0]||t[2]<=r[0]||r[3]<=t[1]||t[3]<=r[1],JSON.stringify(rects));
}
// 只替代画布输出，重放真实场景分支、换装签名和交接起止点。
global.matchMedia=()=>({matches:true});
RoomPixel.play=()=>()=>{};RoomPixel.stillFrame=()=>'seat';
const {animateExchange,ISO}=window.RoomScene;
const look={layers:['shirt'],artKey:'mix',visuals:[{v:1,slot:'shoe_style',color:'#234567'}],
  match:{key:'mix',pose:'sit',revision:'one'}};
const standing={id:'ok',pixelModel:'claudia',pixelDir:'se',anchor:{x:.2,y:.3},
  pixelPose:{anchor:[.2,.3,0],posture:'stand',facing:[1,0],appearance:{layers:[]},contacts:null}};
const joints={pelvis:[.5,.5,.5],chest:[.5,.5,.8],head:[.5,.5,1],hair:[.5,.5,1.1]};
for(const side of ['left','right'])for(const joint of ['shoulder','palm','knee','ankle','toe'])
  joints[side+'_'+joint]=[.53,side==='left'?.47:.53,.64];
const seated={...standing,id:'seat',anchor:{x:.5,y:.5},standee_url:'old.png',avatar_url:'pin.png',
  pixelPose:{anchor:[.5,.5,.45],posture:'sit',facing:[1,0],location:{furniture_id:'chair'},
    appearance:look,contacts:{points:joints,props:[]}}};
function draw(occupants,quarter=0){
  const stage=node();
  window.RoomScene.render(stage,{...state,occupants},{mode:'iso',quarter});
  return stage.children[0].children.find(n=>n.attrs.class==='rs-actors').children;
}
for(let q=0;q<4;q++){
  const bad=[{anchor:[.5,.3]},{anchor:[.5,NaN,.5]},{facing:{}},{contacts:null},
    ...[null,{},[.2,.5],[.2,.5,Infinity]].map(left_palm=>({contacts:{points:{...joints,left_palm},props:[]}}))]
    .map(change=>({...seated,pixelPose:{...seated.pixelPose,...change}}));
  bad.push({...seated,pixelPose:null},{...seated,anchor:{x:'?',y:.5}},{...seated,anchor:{x:.5,y:.5,z:Infinity}});
  const occupants=[standing,seated,...bad.map((a,i)=>({...a,id:'bad'+i}))],raw=structuredClone(occupants);
  const [ok,sit,...pins]=RoomView.scene({...state,occupants},q).occupants;
  assert(ok.pixelDir&&sit.pixelDir&&!ok.pixelPose.contacts);
  const unladen={...standing,pixelPose:{...standing.pixelPose,contacts:{points:{},props:[]}}};
  assert(RoomView.scene({...state,occupants:[unladen]},q).occupants[0].pixelDir);
  assert(pins.every(a=>!a.pixelDir&&!a.pixelPose&&!a.standee_url&&a.avatar_url==='pin.png'));
  assert(pins[0].anchor&&!pins.at(-2).anchor&&!pins.at(-1).anchor);
  const actors=draw(occupants,q);
  assert.deepEqual(actors.filter(n=>n.poseState).map(n=>n.poseState.posture).sort(),['sit','stand']);
  assert.equal(actors.filter(n=>n.children.some(c=>c.attrs.href==='pin.png')).length,bad.length);
  assert.deepEqual(occupants,raw);
}
const seatNode=(props,appearance=look,pts=joints)=>draw([{...seated,pixelPose:{...seated.pixelPose,
  appearance,contacts:{points:pts,props}}}])[0];
const empty=seatNode([],look,{...joints,left_palm:[.47,.55,.6],right_palm:[.48,.55,.6]});
const changed=seatNode([],{...look,visuals:[{...look.visuals[0],color:'#654321'}]});
for(const key of ['identity','costume'])assert.notEqual(empty.poseState[key],changed.poseState[key]);
const revised=seatNode([],{...look,match:{...look.match,revision:'two'}});
assert.notEqual(empty.poseState.costume,revised.poseState.costume);
// 站坐快照的图集版本和道具引用均不同，两个方向都应能用坐姿帧道具找到地面握点。
const carried=seatNode([{kind:'book',hands:['left']}]);
const upright=draw([{...standing,anchor:seated.anchor,pixelPose:{...standing.pixelPose,anchor:[.5,.5,0],
  contacts:{points:joints,props:structuredClone(carried.poseState.props)},
  appearance:{...look,match:{...look.match,pose:'stand',revision:'three'}}}}])[0];
assert.equal(carried.poseState.identity,upright.poseState.identity);
let bends=0;
global.matchMedia=()=>({matches:false});global.requestAnimationFrame=()=>1;
RoomPixel.bend=(dir,model,look,props,level,grip)=>{
  assert(grip.get(props[0]).every(Number.isFinite));bends++;return 'bend';
};
for(const [old,current] of [[upright,carried],[carried,upright]]){
  current.isConnected=true;current.querySelector=()=>node();
  window.RoomScene.seatChange(current,{pose:old.poseState});
}
assert.equal(bends,2);
global.matchMedia=()=>({matches:true});
for(const hands of [['left'],['left','right']]){
  const hand={actor:'seat',kind:'book',hands},bag={...hand,hands:[]};
  const held=seatNode([{kind:'book',hands}]);
  assert.equal(held.poseState.costume,empty.poseState.costume);
  assert.notEqual(held.poseState.identity,empty.poseState.identity);
  const ends=(old,current,from,to)=>animateExchange({querySelectorAll:()=>[current]},state,
    new Map([['seat',{pose:old.poseState}]]),from,to);
  const [source]=ends(held,empty,hand,bag),[,dest]=ends(empty,held,bag,hand);
  const [x,y]=iso(.53,hands.length===1?.47:.5,.64*ISO.pixelsPerMetre);
  for(const end of [source,dest])assert(Math.hypot(end.x-x,end.y-y)<1e-6);
}
if(process.env.OIT_ISO_REPORT)console.log('iso [depth conflicts, door width, rug aligned]',samples);
"""
    subprocess.run(['node'],input=js.encode(),check=True)


def check_room_camera():
    import queue
    from concurrent.futures import ThreadPoolExecutor
    from pages.room_page import RoomPage
    from pages.webview2_host import call_on_ui
    # 模拟宿主即时投递和过期回调，不启动轮询或真实窗口。
    callbacks = queue.Queue()
    page = SimpleNamespace(_destroyed=False, _use_webview=True, after_idle=callbacks.put)
    with ThreadPoolExecutor(max_workers=1) as worker:
        task = worker.submit(RoomPage._call_on_ui, page, lambda: 'ok')
        callbacks.get(timeout=2)()
        assert task.result(timeout=2) == 'ok'
        task = worker.submit(call_on_ui, page, page, lambda: callbacks.put('late'), timeout=.02, post=callbacks.put)
        assert task.result(timeout=2)['error'] == 'timeout'
        callbacks.get(timeout=2)()
        assert callbacks.empty()
    import json
    import shutil
    import subprocess
    import tempfile
    from comm.comm_room import RoomStore
    from comm.room_space import map_layout
    from comm.comm_snapshot import build_snapshot_plan
    from comm.room_perspective import render_perspective
    from pages.room_scene import SCENE_JS
    from pages.room_web import _ROOM_HTML
    with tempfile.TemporaryDirectory() as root:
        store = RoomStore(root)
        room = store.current_room()
        layout = map_layout(room['layout'])
        for direction in ([1,0], [0,1], [-1,0], [0,-1]):
            store.actor_poses['user'] = dict(room_id=room['id'], label=store.position_of('user'),
                                             xy=[.5,.5], facing=direction)
            plan = build_snapshot_plan(store, {}, aspect_ratio='16:9')
            camera = plan['perspective'][0]
            assert list(camera.forward) == direction and camera.eye[:2] == (.5,.5)
        assert render_perspective(plan['perspective'], plan['phase'], plan['lamp']).startswith(b'\x89PNG')
    if not shutil.which('node'):
        return
    check_iso_cutaway(layout)
    exchange = SCENE_JS[SCENE_JS.index('  function itemSnapshot'):SCENE_JS.index('  function animateExchange')]
    subprocess.run(['node'], check=True, input=(exchange + r'''
const assert=require('node:assert/strict');
const hand={id:'a',actor:'u',hands:['left'],kind:'book'},other={...hand,actor:'n'};
const bag={...hand,hands:[]},table={id:'a',object_type:'book',anchor:{x:.5,y:.5,z:20}};
const snap=(scene_objects,revision=1,dropped_clothing=[],layout={})=>
 itemSnapshot({scene_objects,wardrobe:{revision},layout,dropped_clothing});
const start=snap([hand]);
for(const dest of [snap([other],2),snap([bag],2),snap([],2,[table])]){
 assert.equal(exchanges(start,dest).length,1);
 assert.equal(exchanges(dest,start).length,0);
}
for(const dest of [snap([other]),snap([other],2,[],{changed:true}),snap([{...other,id:'twin'}],2),
                   snap([{...other,kind:'bag'}],2),snap([hand],3)])assert.deepEqual(exchanges(start,dest),[]);
assert.deepEqual(exchanges(snap([bag,{...bag,id:'b'}]),snap([hand,{...hand,id:'b',hands:['right']}],2)),[]);
''').encode())
    script = _ROOM_HTML.split('<script>')[1].split('</script>')[0]
    subprocess.run(['node','--check'], input=(SCENE_JS+'\n'+script).encode(), check=True)
    meter = script[script.index("const roomMeter="):script.index("function drawRoomScene(")]
    quality = script[script.index("function motionQuality()"):script.index("function create(stage,onFailure")]
    playback = r"""
const assert=require('node:assert/strict');
const events={},button={},stage={clientWidth:900,clientHeight:660,dataset:{},
 addEventListener:(k,f)=>events[k]=f,querySelectorAll:()=>[1],focus(){},replaceChildren(){}};
let now=0,callback=null,report,viewMode="iso",cameraQuarter=0,pixelTrial=true,recoveringScene=false;
const performance={now:()=>now},devicePixelRatio=2,STATE={room:{id:'r'},occupants:[{}]};
const document={getElementById:id=>id==="sceneStage"?stage:button,addEventListener(){},createElement:()=>({style:{}})};
const window={RoomScene:{}},RoomPixel={stats:()=>({hits:now/100,misses:1,size:8})};
const requestAnimationFrame=f=>{callback=f;return 1},cancelAnimationFrame=()=>callback=null;
const openModal=(title,body)=>report=body.textContent,closeRoomMenus=()=>{},closeModal=()=>{},showToast=()=>{};
const syncViewModeBtn=()=>{};
let timer=null;
const setTimeout=fn=>{timer=fn;return 2},clearTimeout=()=>{timer=null};
const liveView={renderer:()=>true};
function drawRoomScene(){if(viewMode==="iso")throw Error("simulated failure");}
"""
    playback += quality + meter + r"""
button.onclick();callback(0);
now=10;events.keydown({});roomMeter.walk({saved:true});
for(now=20;now<=60000;now+=20)callback(now);
assert.equal(callback,null);
button.onclick();assert(report.includes("50.0 FPS")&&report.includes("10.00 ms")&&report.includes("20.00 ms"));
assert(report.includes("位置保存 1"));
report=null;
const restart=document.getElementById("perfStatus");
assert.equal(restart.textContent,"查看采样结果");
console.warn=()=>{};renderScene(STATE);
assert.equal(viewMode,"plan");assert(!pixelTrial&&!recoveringScene);
// 三维采样只用倒计时，不能把静止的 60 秒当作 3600 个画面帧。
viewMode="pov";button.onclick();assert.equal(callback,null);
now+=60000;timer();assert(!timer&&!report);
button.onclick();assert(timer&&!callback);
roomMeter.frame(now,20,900,660);
events.pointermove({type:'pointermove',buttons:1});
now+=20;roomMeter.frame(now,20,900,660);
now+=4000;roomMeter.frame(now,0,900,660);
now+=40;roomMeter.frame(now,40,900,660);
roomMeter.walk({saved:true});now+=56000;timer();assert(!timer);
button.onclick();assert(report.includes('33.3 FPS')&&report.includes('50.00%')&&report.includes('40.00 ms'));
assert(report.includes('输入至绘制 P95  20.00 ms')&&report.includes('位置保存 1')&&!report.includes('像素人物'));
report=null;roomMeter.cancel();button.onclick();roomMeter.pause();assert(!timer&&!callback&&!report);
const q=motionQuality();
const sample=(n,ms)=>{while(n--)q.sample(ms);return q.sample(0)};
assert.equal(q.sample(120),1);assert.equal(sample(59,16.7),1);
assert.equal(sample(60,38),.85);assert.equal(sample(120,39),.7);
assert.equal(sample(239,16),.7);assert.equal(q.sample(16),.85);
q.reset();assert.equal(q.sample(0),1);
"""
    subprocess.run(['node'],input=playback.encode(),check=True)
    js = 'global.window={};const layout='+json.dumps(layout)+';'+SCENE_JS+r"""
const assert=require('node:assert/strict');
let marks=[];
function element(){
 return {dataset:{},style:{},classList:{add(){},remove(){}},querySelector(){return null},
 querySelectorAll(){return []},appendChild(n){this.lastChild=n},append(...args){this.lastChild=args.at(-1)},
 setAttribute(k,v){assert(!/NaN|Infinity/.test(v));if(k==='points')marks.push(v)},addEventListener(){}};
}
global.document={createElement:element,createElementNS:element};
const p={anchor:[.25,.5,.3],facing:[1,0],posture:'stand',appearance:{layers:[]},
  contacts:{props:[],points:{left_palm:[.2,.4,.7]}}};
const a={id:'user',anchor:{x:.25,y:.5},pixelModel:'user',pixelDir:'se',pixelPose:p,standee_url:'sample.png'};
const state={room:{id:'a'},layout,occupants:[a],local_lights:[{x:.1,y:.2,z:.6}]};
const original=JSON.stringify(state),views=new Set();
for(let q=0;q<4;q++){
 const row=RoomView.scene(state,q).occupants[0];
 assert.equal(row.standee_url,'sample.png');
 assert.deepEqual(RoomView.turn(-q,row.pixelPose.anchor),p.anchor);
 assert.deepEqual(RoomView.turn(-q,row.pixelPose.facing,true),p.facing);
 assert.equal(row.pixelPose.contacts.points.left_palm[2],.7);
 marks=[];
 window.RoomScene.render(element(),{...state,occupants:[]},{mode:'iso',quarter:q});
 assert(marks.length>10);views.add(JSON.stringify(marks));
 const xy=RoomView.turn(q,[.31,.74]);
 const pt=window.RoomScene.iso(...xy,0);
 const [x,y]=RoomView.turn(-q,window.RoomScene.floorPoint(...pt));
 assert(Math.hypot(x-.31,y-.74)<1e-8);
}
assert.equal(views.size,4);assert.equal(JSON.stringify(state),original);
for (const m of [4,5.2,7.8,10.4]) {
 const host=element(), proj=window.RoomScene.forSize(m);
 window.RoomScene.render(host,{...state,occupants:[],layout:{...layout,room_m:m}},{mode:'iso'});
 assert.equal(Number(host.dataset.roomM),m);
 const pt=proj.iso(.2,.8,0);
 const [x,y]=proj.floorPoint(...pt);
 assert(Math.hypot(x-.2,y-.8)<1e-8);
 assert(Math.abs(proj.viewport[2]-(640*m/5.2+44))<1e-6);
 assert.deepEqual(window.RoomScene.iso(.5,.5),[410,332]);
}
"""
    subprocess.run(['node'],input=js.encode(),check=True)


def check_room_feedback():
    """转椅不改脚点，衣柜按位置取用；模拟四宫格和六宫格，不发起计费请求。"""
    import io
    import json
    import math
    import shutil
    import subprocess
    import tempfile
    from unittest.mock import MagicMock, patch
    from comm.comm_room import RoomStore
    from comm.room_objects import menu
    from comm.room_navigation import motion, plan, STEP
    from comm.room_world import snapshot
    from pages.room_page import RoomPage
    from pages.room_web import RoomWebServer
    from pages.room_closet import CLOSET_JS
    with tempfile.TemporaryDirectory() as root:
        s = RoomStore(root)
        rid = s.current_room_id()
        page = object.__new__(RoomPage)
        page.store, page.comm = s, MagicMock()
        page.comm.ai.task_profile.return_value = dict(model='offline')
        args = dict(version=1, room_id=rid)
        def walk(kind):
            f = next(f for f in menu(s,'user',rid,{})['furniture'] if f['kind']==kind)
            route = plan(s,dict(args,furniture_id=f['id']))
            start = route['start']
            for index, end in enumerate(route['path']):
                count = max(1,math.ceil(math.dist(start,end)/STEP))
                points = [[a+(b-a)*i/count for a,b in zip(start,end)] for i in range(1,count+1)]
                while points:
                    batch,points = points[:8],points[8:]
                    done = not points and index == len(route['path'])-1
                    reply = motion(s, dict(args,start=start,path=batch,facing=[1,0],
                                           stop=done,arrived=f['id'] if done else None))
                    assert reply['ok'], reply
                    start = batch[-1]
            return f
        request = dict(type='wardrobe_sheet', room_id=rid, ids=['user_forest_shirt'])
        assert not page._at_wardrobe() and not page._handle_web_action(request)['ok']
        chair = walk('chair')
        old = snapshot(s,s.current_room())['actors']['user']['anchor']
        for _ in range(4):
            turn = next(v['id'] for v in chair['slots'] if v['type']=='turn')
            assert s.object_action(rid,'user',dict(action='turn',furniture_id=chair['id'],slot_id=turn),
                                   management=True,new_turn=True)['ok']
            s = page.store = RoomStore(root)
            assert math.dist(old,snapshot(s,s.current_room())['actors']['user']['anchor'])<1e-7
            again = plan(s, dict(args, furniture_id=chair['id']))
            assert len(again['path']) == 1 and math.dist(again['path'][0], old[:2]) < 1e-7
        walk('wardrobe')
        assert page._at_wardrobe()
        assert not page._handle_web_action(dict(request,ids=['unknown']))['ok']
        clothes = s.clothing_items_at(rid,'user',s.position_of('user'))
        ids = [v['id'] for v in clothes[:7]]
        assert len(ids) == 7
        for invalid in ([],ids,[ids[0]]*6,ids[:5]+['unknown']):
            assert not page._handle_web_action(dict(request,ids=invalid))['ok']
        before = s.action_revision
        server = RoomWebServer(lambda:{},page._handle_web_action)
        server.start()
        try:
            handler = object.__new__(server._server.RequestHandlerClass)
            handler.path = '/api/action?token='+server.token
            from ai_assist import image_dimensions
            for n in range(1,7):
                raw = json.dumps(dict(request,ids=ids[:n])).encode()
                handler.headers = {'Content-Length':str(len(raw))}
                handler.rfile = io.BytesIO(raw)
                result = []
                handler._send_json = lambda code,data:result.append(data)
                with patch('ai_assist.generate_image',return_value=(b'preview','image/png')) as generate:
                    handler.do_POST()
                    generate.assert_called_once()
                ratio = generate.call_args.kwargs['aspect_ratio']
                assert ratio == ('1:1' if n<=4 else '3:2')
                cols = 2 if n<=4 else 3
                for model in ('gpt-image-2.6-flare','offline'):
                    assert image_dimensions(dict(model=model),ratio,'1K') == (512*cols,1024)
                grid = json.loads(generate.call_args.args[1].split('排列：',1)[1])
                assert [len(row) for row in grid] == [cols,cols]
                assert grid[0]+grid[1] == [v['name'][:120] for v in clothes[:n]]+['空白']*(2*cols-n)
                assert result[0]['image'].startswith('data:image/png;') and '_sheet' not in result[0]
            from pathlib import Path
            refs = page.comm.snapshot_refs
            refs.dir = root
            refs.list_refs.return_value = [dict(id='sample',tag='Claudia',outfit_preset='preset_default'),
                                           dict(id='other',tag='Charlotte',outfit_preset='preset_default')]
            original = b'\x89PNG\r\n\x1a\nmock'
            (Path(root)/'sample.png').write_bytes(original)
            refs.ref_path.side_effect = lambda k: str(Path(root)/(k+'.png'))
            page.comm.ai.task_profile.return_value = dict(model='gpt-image-2.6-flare',protocol='openai')
            from ai_assist import ai_http
            from ai_assist.ai_common import AIError
            # 包括断连在内，服务端可能已收到的付费请求不能盲重发。
            with patch('ai_assist.usage_log.record_entry'):
                for protocol, attachments in [('openai', []), ('openai', [(original, '常服')]), ('gemini', [])]:
                    opening = MagicMock(side_effect=OSError('UNEXPECTED_EOF_WHILE_READING'))
                    try:
                        ai_http.generate_image(dict(protocol=protocol, model='gpt-image-2.6-flare',
                            base_url='https://example.invalid/v1', api_key='mock'), '测试',
                            reference_images=attachments, opener=opening)
                    except AIError as exc:
                        assert exc.kind == 'network'
                    else:
                        raise AssertionError('断连不应成功')
                    opening.assert_called_once()
            # 旧页面请求不应加载个人图块、触发生图或写入缓存。
            with patch('ai_assist.generate_image') as generate:
                for old in ('pixel_head_sheet','pixel_atlas'):
                    assert not page._handle_web_action(dict(type=old,room_id=rid,model='claudia',group='axes',op='load'))['ok']
                generate.assert_not_called()
            import base64
            page.data_dir = root
            from pages.room_outfit_art import outfit_key,ORDER
            from comm.comm_wardrobe import preset_outfits
            outfits = preset_outfits('user')
            keys = [outfit_key('user',p['outfit']) for p in outfits]
            assert len(set(keys))==3
            key = outfit_key('user',s.outfit_of('user'))
            art = dict(type='outfit_art',op='load',room_id=rid,actor_id='user',key=key,pose='stand')
            handle = page._handle_web_action
            assert handle(art)['tiles'] is None
            assert not handle(dict(art,op='generate',confirmed=True))['ok']
            page.comm.ai.task_profile.return_value = dict(protocol='openai',model='gpt-image-2.6-flare',
                                                          base_url='https://chuanapi.com/v1')
            for invalid in (dict(key='bad'),dict(pose='other'),dict(actor_id='bad'),dict(confirmed=False),
                            dict(preset_id='unknown'),dict(room_id='old')):
                assert not handle(dict(dict(art,op='generate',confirmed=True),**invalid))['ok']
            with patch.object(page,'_at_wardrobe',return_value=False):
                assert not handle(dict(art,op='generate',confirmed=True))['ok']
                assert handle(art)['ok']
            raw = json.dumps(dict(art,op='generate',confirmed=True)).encode()
            handler.headers = {'Content-Length':str(len(raw))}
            handler.rfile = io.BytesIO(raw)
            with patch('ai_assist.generate_image',return_value=(original,'image/png')) as generate:
                handler.do_POST()
                generate.assert_called_once()
                assert generate.call_args.kwargs['aspect_ratio']=='3:2'
                assert '四列两行' in generate.call_args.args[1]
                assert len(generate.call_args.kwargs['reference_images'])==1
                assert result[-1]['image'].startswith('data:image/png;') and '_outfit_sheet' not in result[-1]
            rgba = base64.b64encode(bytes(384)+(bytes(96)+bytes([255])*192+bytes(96))*110+bytes(384)).decode()
            write = dict(art,op='save',tiles=[rgba]*8,revision='',confirmed=True,directions=ORDER)
            for bad in (dict(tiles=[rgba]*7),dict(directions=ORDER[::-1]),dict(confirmed=False),dict(key='../x')):
                assert not handle(dict(write,**bad))['ok']
            saved = handle(write)
            assert saved['ok'] and not handle(write)['ok'] and handle(art)['tiles']==[rgba]*8
            assert not handle(dict(art,pose='sit'))['tiles']
            from pages.room_outfit_art import match_art, builtin_keys
            from copy import deepcopy
            from comm.comm_wardrobe import formal_preset
            # 必须同人、同姿势、同一组可见层；不允许用共用打底或高重合率替代。
            assert match_art('user', key, root, 'stand') == dict(key=key, pose='stand', revision=saved['revision'])
            assert match_art('user', key, root, 'sit') is None
            assert match_art('Gemina.txt', key, root, 'stand') is None
            assert handle(dict(art,matched=key))['tiles'] == [rgba]*8
            assert not handle(dict(art,matched=keys[1]))['ok']
            assert set(keys) == builtin_keys('user')
            for actor in ('Claudia.txt', 'Charlotte.txt', 'Gemina.txt'):
                daily, fantasy = preset_outfits(actor)
                assert builtin_keys(actor) == {outfit_key(actor, daily['outfit'])}
                for suit in (fantasy, formal_preset(actor)):
                    candidate = outfit_key(actor, suit['outfit'])
                    assert candidate not in builtin_keys(actor) and match_art(actor, candidate, root, 'stand') is None
            # 保留旧版无 owner、无 items 的确切图集；摘眼镜、换鞋或敞开外套立即分件。
            atlas = Path(root)/'room_visuals'/'outfits'/(keys[2]+'-stand.atlas')
            old = dict(format=1, key=keys[2], pose='stand', revision='old', tiles=[rgba]*8)
            atlas.write_text(json.dumps(old))
            assert match_art('user', keys[2], root, 'stand')['revision']=='old'
            for change in ('remove','swap','open','add','dye'):
                suit = deepcopy(outfits[2 if change not in ('add','open') else 1]['outfit'])
                if change=='remove': suit['face']=[]
                if change=='swap': suit['feet'][-1]=outfits[0]['outfit']['feet'][-1]
                if change=='open': suit['body'][-1]['closure']='open'
                if change=='add': suit['face']=outfits[2]['outfit']['face']
                if change=='dye': suit['feet'][-1]['visual_spec']=dict(slot='shoe_style',color='#654321')
                changed=outfit_key('user',suit)
                assert changed not in builtin_keys('user') and match_art('user',changed,root,'stand') is None
            atlas.write_text('[]')
            assert match_art('user',keys[2],root,'stand') is None
            assert handle(dict(art,op='reset',confirmed=True,revision=saved['revision']))['ok']
            assert match_art('user',key,root,'stand') is None
            assert handle(art)['tiles'] is None and not handle(write)['ok']
            assert before == s.action_revision
        finally:
            server.stop()
    if shutil.which('node'):
        from pages.room_atlas import ATLAS_JS
        js = CLOSET_JS + ATLAS_JS + r"""
const assert=require('node:assert/strict');
assert.equal(RoomSheet.limit,6);
assert.deepEqual(Object.keys(RoomAtlas),['enter']);
for(const count of [0,7,1.5])assert.equal(RoomSheet.grid(count),null);
(async()=>{
for(const cols of [2,3]){
  const w=cols*128,h=256,data=new Uint8ClampedArray(w*h*4).fill(255);
  const check=n=>ClosetPreview.validate(data,w,h,n);
  const cuts=[];
  global.Image=class {naturalWidth=w;naturalHeight=h;async decode(){}};
  global.document={createElement:()=>({getContext:()=>({
    getImageData:()=>({data}),clearRect(){},drawImage(img,...args){if(args.length===8)cuts.push(args.slice(0,4))}
  }),toDataURL:()=>String(cuts.length)})};
  const expected=[];
  for(let i=0;i<cols*2;i++){
    const x=128*(i%cols),y=128*Math.floor(i/cols);
    assert(!check(i+1));
    for(let a=30;a<95;a++)for(let b=30;b<95;b++)data[4*((y+a)*w+x+b)]=32;
    expected.push([x,y,128,128]);
    if(cols===3&&i<4)continue;
    assert(check(i+1));
    cuts.length=0;
    const urls=await ClosetPreview.split('mock',Array.from({length:i+1},(_,j)=>j));
    assert.deepEqual(urls,expected.map((_,k)=>String(k+1)));
    assert.deepEqual(cuts,expected);
  }
  assert(!check(cols*2-1));assert(!check(7));
  for(const [x,y] of [[64,128],[128,64],[128*(cols-1),64],[0,30]]){
    const p=4*(y*w+x);data[p]=10;assert(!check(cols*2));data[p]=255;
  }
  assert(!ClosetPreview.validate(data,h,w,cols===2?6:5));
}
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(['node'],input=js.encode(),check=True)


def main():
    check_room_feedback()
    check_room_camera()
    check_daily_appearance()
    check_local_plans()
    check_room_calls()
    check_room_life()
    check_idle_reading()
    check_support_actions()
    check_floor_input()
    check_floor_routes()
    check_floor_motion()
    check_pixel_frames()
    check_room_sizes()
    check_room_world()
    check_room_navigation()
    check_contact_rig()
    check_standee_alignment()
    check_standee_references()
    check_async_render()
    check_actor_receipt()
    check_object_page()
    check_room_p4()
    check_room_interactions()
    check_furniture_extensions()
    check_room_renovation()
    check_furniture_art()
    check_room_objects()
    check_room_migration()
    check_dressing_layers()
    check_dressing_transactions()
    with tempfile.TemporaryDirectory() as tmp:
        # 1. 默认房间、分人设专属房间与默认出生点（不在我的房间）
        store = RoomStore(tmp)
        assert store.react_to_move is False, "移动反应默认应关闭"
        assert {"my_home", "lounge"} <= set(store.rooms)
        assert "partner_home" not in store.rooms, "不应再存在模糊的通用 partner_home"
        assert store.current_room_id() == "my_home"
        assert store.rooms["my_home"]["wardrobe"]["enabled"]
        daily_store = RoomStore(os.path.join(tmp, "daily_outfit"))
        assert daily_store.append_daily_outfit_hint("user", "my_home", "user")
        assert daily_store.logs[-1]["kind"] == "sys" and daily_store.logs[-1]["text"]
        assert not daily_store.append_daily_outfit_hint("user", "my_home", "user")
        assert RoomStore(os.path.join(tmp, "daily_outfit")).daily_outfit_hints["user"] == daily_store.daily_outfit_hints["user"]
        journal = RoomStore(os.path.join(tmp, "personal_journal"))
        journal.enter_room("Claudia.txt", "lounge", "Claudia", force=True)
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["all"], "say", "用户不在场时的对话")
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["user"], "say", "用户不在场时的定向记录")
        assert all("用户不在场时的对话" not in entry["text"]
                   for entry in journal.user_display_logs("my_home", {}))
        journal.append_log("my_home", "user", "你", ["all"], "say", "我的房间日记")
        journal.enter_room("user", "lounge", "你", force=True)
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["all"], "say", "亲历的客厅对话")
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["all"], "say", "直接互动的延迟回复",
                           observers=["user"])
        journal.enter_room("user", "my_home", "你", force=True)
        # 未选择偷听哪个门时，即使刚进门站在门边也不会自动偷听相连房间
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["all"], "say", "离开后发生的对话")
        assert journal.set_listening_door("user", "lounge", "你") == ""
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["all"], "say", "选门偷听到的客厅对话")
        journal.move_position("user", "房间中央", "你")
        journal.append_log("lounge", "Claudia.txt", "Claudia", ["all"], "say", "走开后的客厅对话")
        journal_entries = journal.user_display_logs("my_home", {})
        journal_texts = [entry["text"] for entry in journal_entries]
        assert "我的房间日记" in journal_texts and "亲历的客厅对话" in journal_texts
        assert "直接互动的延迟回复" in journal_texts
        door_entry = next(entry for entry in journal_entries if entry["text"] == "选门偷听到的客厅对话")
        assert door_entry.get("from_room") == "公共客厅" and door_entry.get("heard_at_door") is True
        assert "用户不在场时的对话" not in journal_texts
        assert "用户不在场时的定向记录" not in journal_texts and "离开后发生的对话" not in journal_texts
        assert "走开后的客厅对话" not in journal_texts
        assert any(entry.get("room_name") for entry in journal_entries)
        reloaded_journal = RoomStore(os.path.join(tmp, "personal_journal"))
        assert "亲历的客厅对话" in [entry["text"] for entry in reloaded_journal.user_display_logs("my_home", {})]
        user_wardrobe = {item["id"]: item for item in store.rooms["my_home"]["wardrobe"]["items"]}
        assert "user_forest_pants" not in user_wardrobe
        assert "user_forest_pants_feet" not in user_wardrobe
        assert "user_tan_long_pants" not in user_wardrobe
        assert user_wardrobe["user_brown_leather_shoes"] == {
            "id": "user_brown_leather_shoes", "name": "棕色皮鞋", "part": "feet",
            "coverage": "N", "pair": "",
        }
        assert store.outfit_of("user")["body"]
        assert [item["id"] for item in store.outfit_of("user")["body"]] == [
            "user_underwear_top", "user_forest_tee", "user_forest_shirt", "user_forest_cardigan",
        ]
        assert [item["id"] for item in store.outfit_of("user")["lower_body"]] == [
            "user_underwear_bottom", "user_forest_pants",
        ]
        assert [item["id"] for item in store.outfit_of("user")["feet"]] == [
            "user_forest_socks", "user_forest_pants_feet", "user_forest_shoes",
        ]
        user_visible = {item["id"] for item in visible_items(store.outfit_of("user"))["body"]}
        assert {"user_forest_shirt", "user_forest_cardigan"} <= user_visible
        assert "user_underwear_top" not in user_visible
        migrated_glasses = normalize_items([{
            "id": "user_round_glasses", "name": "圆形双片眼睛", "part": "face",
        }], owner_id="user")
        assert migrated_glasses[0]["name"] == "圆形双片眼镜"
        legacy_room = dict(store.rooms["my_home"])
        legacy_room["wardrobe"] = {
            "enabled": True,
            "items": [item for item in user_wardrobe.values()
                      if item["id"] not in ("user_forest_pants", "user_forest_pants_feet")],
        }
        legacy_room.pop("renovated", None)
        migrated_room = normalize_room(legacy_room)
        assert any(item["id"] == "user_forest_pants" for item in migrated_room["wardrobe"]["items"])

        store.sync_personas([("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina")])
        c_rid = persona_room_id("Claudia.txt")
        g_rid = persona_room_id("Gemina.txt")
        assert c_rid in store.rooms and g_rid in store.rooms
        assert store.occupants["Claudia.txt"] == c_rid, "人设默认应在自己房间，而非我的房间"
        assert store.occupants["Gemina.txt"] == g_rid
        assert store.occupants["user"] == "my_home"
        assert store.rooms[c_rid]["wardrobe"]["enabled"]
        assert any(item.get("pair") == "claudia_dress"
                   for item in store.rooms[c_rid]["wardrobe"]["items"])
        assert any(item["id"] == "claudia_orange_sash"
                   for item in store.rooms[c_rid]["wardrobe"]["items"])
        assert any(item["id"] == "claudia_daily_cardigan" for item in store.outfit_of("Claudia.txt")["body"])
        assert any(item["id"] == "claudia_daily_book" for item in store.outfit_of("Claudia.txt")["external"])
        assert any(item["id"] == "gemina_cat_ears" and item["part"] == "external"
                   for item in store.rooms[g_rid]["wardrobe"]["items"])
        assert not any(item["id"] in ("gemina_cat_ears", "gemina_cat_tail")
                       for item in store.outfit_of("Gemina.txt")["external"])

        # 新建人设自动建房
        store.sync_personas([("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina"), ("NewOne.txt", "NewOne")])
        n_rid = persona_room_id("NewOne.txt")
        assert n_rid in store.rooms and store.occupants["NewOne.txt"] == n_rid
        styled = RoomStore(os.path.join(tmp, "styled_wardrobe"))
        generated = {"NewOne.txt": {
            "items": [
                {"id": "style_top", "name": "墨绿立领衫", "part": "body", "coverage": "C"},
                {"id": "style_skirt", "name": "格纹长裙", "part": "lower_body", "coverage": "C"},
                {"id": "style_pin", "name": "银叶发夹", "part": "head", "coverage": "N"},
            ],
            "outfit": {"body": ["style_top"], "lower_body": ["style_skirt"], "head": ["style_pin"]},
        }}
        styled.sync_personas([("NewOne.txt", "NewOne")], generated)
        assert not any(item["id"] == "style_pin" for item in styled.rooms[persona_room_id("NewOne.txt")]["wardrobe"]["items"])
        assert styled.outfit_of("NewOne.txt")["head"][0]["id"] == "style_pin"

        # 自动补的胸罩 ID 必须按 owner 唯一：中文名也不能都折叠成同一下划线串，否则全局衣物归属会互相覆盖
        from comm import comm_author as _ca
        from comm.comm_persona import pid_of as _pid_of
        _ward_items = [
            {"id": "style_top", "name": "上衣", "part": "body", "coverage": "N"},
            {"id": "style_skirt", "name": "裙子", "part": "lower_body", "coverage": "C"},
        ] + [{"id": "pin%d" % i, "name": "发夹%d" % i, "part": "head", "coverage": "N"} for i in range(6)]
        _reply_wardrobe = json.dumps({
            "persona": "你是测试", "templates": {"blocks": {}}, "profile": "简介",
            "wardrobe": json.dumps({"items": _ward_items, "outfit": {"body": ["style_top"], "lower_body": ["style_skirt"]}}, ensure_ascii=False),
        }, ensure_ascii=False)
        _model = {"base_url": "https://example.com", "model": "test", "api_key": "k"}
        _wears = []
        for _title in ("甲", "乙"):
            _draft = _ca.generate(_model, _title, "测试", "", chat=lambda *a, **k: _reply_wardrobe)
            _w = json.loads(_draft.wardrobe)
            _bra = next(x for x in _w["items"] if x["id"].endswith("_bra"))
            assert _bra["id"] == _pid_of(_title + ".txt") + "_bra", _bra
            assert _bra["id"] in [x["id"] for x in _w["outfit"]["body"]]
            _wears.append(_bra["id"])
        assert len(set(_wears)) == 2, _wears
        from comm.comm_wardrobe import default_items as _di
        _ba = {x["id"] for x in _di("小夏.txt") if x["id"].endswith("_bra")}
        _bb = {x["id"] for x in _di("小秋.txt") if x["id"].endswith("_bra")}
        assert _ba and _bb and _ba.isdisjoint(_bb), (_ba, _bb)

        # 2. 钥匙分发、公共空间与从内部反锁（有钥匙也打不开）
        assert store.has_key("user", "my_home") and not store.has_key("user", c_rid)
        assert store.has_key("Claudia.txt", c_rid)
        assert store.enter_room("user", c_rid, "我") != "", "无钥匙不能直接进 Claudia 的房间"
        assert store.enter_room("user", "lounge", "我") == "", "公共客厅无需钥匙谁都能进"

        # Claudia 把钥匙分给用户后，用户可进入；若 Claudia 从内部反锁，有钥匙也打不开
        assert store.grant_key(c_rid, "Claudia.txt", "user", "Claudia", "我") == ""
        assert store.has_key("user", c_rid)
        assert store.set_room_lock(c_rid, "Claudia.txt", True, "Claudia") == ""
        assert store.rooms[c_rid]["locked_inside"] is True
        assert store.rooms["lounge"]["locked_inside"] is False, "卧室反锁不能把客厅显示成反锁"
        assert store.enter_room("user", c_rid, "我") != "", "门从内部反锁后，即使有钥匙也不能进入"
        assert store.set_room_lock(c_rid, "Claudia.txt", False, "Claudia") == ""
        assert store.rooms["lounge"]["locked_inside"] is False
        assert store.enter_room("user", c_rid, "我") == "", "解除反锁后凭钥匙可以进入"
        store.positions["user"] = store.position_of("Claudia.txt")
        assert store.apply_wardrobe_outfit(c_rid, "Claudia.txt", "preset_fantasy") == ""
        assert store.clothing_action(c_rid, "user", dict(action="toggle", target_id="Claudia.txt",
                                     item_id="claudia_dress_body"), confirm=lambda who, _: who == "Claudia.txt")["ok"]
        assert not any(item.get("pair") == "claudia_dress"
                       for part in ("body", "lower_body", "feet") for item in store.outfit_of("Claudia.txt")[part])
        assert store.change_at_wardrobe(c_rid, "Claudia.txt", "Claudia.txt", "claudia_dress_body") == ""
        assert any(item["id"] == "claudia_dress_feet" for item in store.outfit_of("Claudia.txt")["feet"])
        assert store.change_at_wardrobe(c_rid, "user", "user", "claudia_black_bodice") != ""
        assert store.change_at_wardrobe(c_rid, "user", "Gemina.txt", "user_forest_cardigan")

        store.reset_turn_hands("user")
        assert store.change_at_wardrobe(c_rid, "user", "user", "user_forest_shirt") == ""
        assert store.change_at_wardrobe(c_rid, "user", "user", "user_forest_tee") == ""
        store.reset_turn_hands("user")
        assert "至少需要一件遮盖性衣物" in store.change_at_wardrobe(
            c_rid, "user", "user", "user_underwear_top")
        store.reset_turn_hands("user")
        store.reset_turn_hands("Claudia.txt")
        assert store.change_clothing(c_rid, "Claudia.txt", "Claudia.txt",
                                     "claudia_white_blouse", "remove") == ""
        assert store.change_clothing(c_rid, "Claudia.txt", "user", "claudia_white_blouse", "give") == ""
        assert store.change_at_wardrobe(c_rid, "user", "user", "claudia_white_blouse") == ""
        assert store.change_at_wardrobe(c_rid, "user", "user", "user_underwear_top") == ""
        store.reset_turn_hands("user")
        assert "等待对方确认" in store.change_clothing_coverage(
            c_rid, "user", "Claudia.txt", "claudia_dress_body", "N")
        for coverage in ("N", "C"):
            assert store.clothing_action(c_rid, "user", dict(action="coverage", target_id="Claudia.txt",
                                         item_id="claudia_dress_body", coverage=coverage),
                                         confirm=lambda who, _: who == "Claudia.txt")["ok"]
        store.reset_turn_hands("user")
        assert "只能调整其他角色当前能看到的衣物" in store.change_clothing_coverage(
            c_rid, "user", "Claudia.txt", "claudia_bra", "N")
        store.reset_turn_hands("user")
        store.pending["user"] = [{"hand": "right", "part": "肩膀"}]
        assert store._clothing_hand("user") == "left"
        store.pending["user"] = []
        assert store.change_clothing_modifier(c_rid, "user", "user", "claudia_white_blouse", "add", "袖口微皱", "left") == ""
        assert "袖口微皱" in next(item for item in store.outfit_of("user")["body"]
                                  if item["id"] == "claudia_white_blouse")["modifiers"]
        assert store.change_clothing_modifier(c_rid, "user", "user", "claudia_white_blouse", "add", "袖口微皱", "left") != ""
        assert store.change_clothing_modifier(c_rid, "user", "user", "claudia_white_blouse", "add", "袖口微皱", "right") == ""
        assert next(item for item in store.outfit_of("user")["body"]
                    if item["id"] == "claudia_white_blouse")["modifiers"].count("袖口微皱") == 1
        store._set_hand("user", "left", "free")
        assert store.change_clothing_modifier(c_rid, "user", "user", "claudia_white_blouse", "remove", "袖口微皱", "left") == ""
        assert "袖口微皱" not in next(item for item in store.outfit_of("user")["body"]
                                       if item["id"] == "claudia_white_blouse")["modifiers"]

        # 通用摆放接口按类型区分物品，并在重启后保留位置
        generic_store = RoomStore(os.path.join(tmp, "generic_room_items"))
        generic_item = {"id": "room_item_test", "name": "测试道具", "payload": {"kind": "fixture"}}
        assert generic_store.place_room_item("my_home", "书桌旁", "fixture", generic_item) == ""
        assert generic_store.place_room_item(
            "my_home", "窗边", "other-fixture", generic_item) == ""
        assert generic_store.placed_items_at("my_home", "书桌旁", "FIXTURE") == [
            {**generic_item, "item_type": "fixture", "position": "书桌旁"}
        ]
        generic_store.save()
        restored_generic_store = RoomStore(os.path.join(tmp, "generic_room_items"))
        assert restored_generic_store.pickup_room_item(
            "my_home", "书桌旁", "fixture", "room_item_test") == generic_item
        assert restored_generic_store.placed_items_at("my_home", "书桌旁", "fixture") == []
        assert restored_generic_store.placed_items_at("my_home", "窗边", "other-fixture")

        # 衣物只有一个位置：脱下留在原处、同位置拾取、跨衣柜取放与全体人设可见
        clothing_store = RoomStore(os.path.join(tmp, "clothing_state"))
        clothing_store.sync_personas([("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina")])
        clothing_cid = persona_room_id("Claudia.txt")
        clothing_gid = persona_room_id("Gemina.txt")
        assert clothing_store.enter_room("user", clothing_cid, "我", force=True) == ""
        clothing_store.occupants["Gemina.txt"] = clothing_cid
        clothing_store.positions["user"] = "房间中央"
        clothing_store.positions["Claudia.txt"] = "房间中央"
        clothing_store.positions["Gemina.txt"] = "墙边"
        assert clothing_store.change_clothing(
            clothing_cid, "user", "user", "user_forest_cardigan", "remove") == ""
        assert clothing_store.hand_state("user", "right") == "used"
        assert clothing_store.clothing_location("user_forest_cardigan") == {"state": "carried", "owner": "user"}
        assert not clothing_store.change_clothing(clothing_cid, "user", "user", "user_forest_cardigan", "place")
        assert clothing_store.clothing_location("user_forest_cardigan") == {
            "state": "dropped", "room_id": clothing_cid, "position": "房间中央"
        }
        assert not any(item["id"] == "user_forest_cardigan"
                       for entries in clothing_store.outfit_of("user").values() for item in entries)
        assert "user_forest_cardigan" in {item["id"] for item in clothing_store.dropped_clothes_at(clothing_cid)}
        far_prompt, far_msgs = build_actor_turn_prompt(
            "你是 Gemina。", clothing_store, clothing_store.rooms[clothing_cid], "Gemina.txt", "Gemina",
            {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"}, [])
        assert "user_forest_cardigan" in far_msgs[0]["content"] and "user_forest_cardigan" not in far_prompt
        far_note = phone_room_status_note(
            clothing_store, "Gemina.txt", "Gemina",
            {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        if clothing_store.occupants.get("Gemina.txt") == clothing_store.current_room_id():
            assert "user_forest_cardigan" in far_note
        else:
            assert far_note == ""
            clothing_store.enter_room("Gemina.txt", clothing_cid, "Gemina", force=True)
            same_note = phone_room_status_note(
                clothing_store, "Gemina.txt", "Gemina",
                {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
            assert "user_forest_cardigan" in same_note
        assert clothing_store.change_clothing(
            clothing_cid, "Gemina.txt", "Gemina.txt", "user_forest_cardigan", "pickup", hand="left") != ""
        clothing_store.positions["Gemina.txt"] = "房间中央"
        assert clothing_store.change_clothing(
            clothing_cid, "Gemina.txt", "Gemina.txt", "user_forest_cardigan", "pickup", hand="left") == ""
        clothing_store.reset_turn_hands("Gemina.txt")
        assert clothing_store.change_clothing(
            clothing_cid, "Gemina.txt", "Gemina.txt", "user_forest_cardigan", "store", hand="right",
            wardrobe_room_id=clothing_gid) == ""
        assert clothing_store.clothing_location("user_forest_cardigan") == {
            "state": "wardrobe", "room_id": clothing_gid
        }
        assert sum(item["id"] == "user_forest_cardigan"
                   for item in clothing_store.rooms[clothing_gid]["wardrobe"]["items"]) == 1
        clothing_store.reset_turn_hands("Gemina.txt")
        assert clothing_store.change_clothing(
            clothing_cid, "Gemina.txt", "Gemina.txt", "user_forest_cardigan", "take", hand="left",
            wardrobe_room_id=clothing_gid) == ""
        assert clothing_store.clothing_location("user_forest_cardigan") == {
            "state": "carried", "owner": "Gemina.txt"
        }
        for item_id, location in clothing_store.clothing_locations.items():
            assert location.get("state") in {"worn", "carried", "wardrobe", "dropped"}, item_id
        parsed_clothing = parse_actor_reply(
            '{"clothing":{"item_id":"user_forest_cardigan","action":"store",'
            '"wardrobe_room_id":"home_Gemina_txt","hand":"left"}}',
            {"Gemina.txt", "user"}, {clothing_cid}, default_target="Gemina.txt")
        assert parsed_clothing["clothing"]["target_id"] == "Gemina.txt"
        assert parsed_clothing["clothing"]["wardrobe_room_id"] == "home_Gemina_txt"

        relationship_design = {
            "name": "星夜誓约",
            "items": [
                {"id": "gift_shirt", "name": "象牙白礼服衬衫", "part": "body", "coverage": "C"},
                {"id": "gift_cravat", "name": "深蓝丝质领巾", "part": "body", "coverage": "N"},
                {"id": "gift_vest", "name": "银线暗纹马甲", "part": "body", "coverage": "N"},
                {"id": "gift_coat", "name": "午夜蓝礼服长外套", "part": "body", "coverage": "N"},
                {"id": "gift_gloves", "name": "白色礼仪手套", "part": "hands", "coverage": "N"},
                {"id": "gift_trousers", "name": "午夜蓝长裤", "part": "lower_body", "coverage": "C", "pair": "gift_trousers"},
                {"id": "gift_trouser_feet", "name": "长裤脚部覆盖", "part": "feet", "coverage": "C", "pair": "gift_trousers"},
                {"id": "gift_shoes", "name": "银扣礼鞋", "part": "feet", "coverage": "N"},
                {"id": "gift_hat", "name": "星纹礼帽", "part": "head", "coverage": "N"},
                {"id": "gift_pin", "name": "蓝宝石胸针", "part": "body", "coverage": "N"},
            ],
            "outfit": {
                "head": ["gift_hat"],
                "body": ["gift_shirt", "gift_cravat", "gift_vest", "gift_coat", "gift_pin"],
                "hands": ["gift_gloves"],
                "lower_body": ["gift_trousers"],
                "feet": ["gift_trouser_feet", "gift_shoes"],
            },
        }
        def fake_clothing_chat(_profile, system, messages, **_kwargs):
            design_request = json.loads(messages[0]["content"])
            assert design_request["persona_style_reference"] == "优雅克制，偏爱星空与银蓝色。"
            assert "固定模板" in system
            return json.dumps(relationship_design, ensure_ascii=False)

        designed_clothing = design_relationship_clothing(
            fake_clothing_chat, {}, "Custom.txt", "Custom", "优雅克制，偏爱星空与银蓝色。")
        assert designed_clothing["name"] == "星夜誓约"
        assert len(designed_clothing["payload"]["items"]) == 10
        assert all(item["id"].startswith(f"gift_{comm_mod.pid_of('Custom.txt')}_")
                   for item in designed_clothing["payload"]["items"])
        custom_package_store = RoomStore(os.path.join(tmp, "custom_relationship_clothing"))
        custom_package_store.sync_personas([("Custom.txt", "Custom")])
        assert custom_package_store.grant_relationship_clothing(
            "Custom.txt", designed_clothing["payload"], designed_clothing["name"])
        custom_event_id = custom_package_store.relationship_clothing_event_id("Custom.txt")
        custom_package = custom_package_store.clothing_packages[f"event_{custom_event_id}"]
        assert custom_package["event_id"] == custom_event_id
        assert custom_package["name"] == "星夜誓约"
        assert custom_package_store.packages_for("Custom.txt") == [custom_package]
        assert not custom_package_store.packages_for("user")
        assert not custom_package_store.grant_relationship_clothing(
            "Custom.txt", designed_clothing["payload"], designed_clothing["name"])
        fallback_package_store = RoomStore(os.path.join(tmp, "fallback_relationship_clothing"))
        fallback_package_store.sync_personas([("Fallback.txt", "Fallback")])
        assert fallback_package_store.grant_relationship_clothing("Fallback.txt")
        fallback_event_id = fallback_package_store.relationship_clothing_event_id("Fallback.txt")
        fallback_package = fallback_package_store.clothing_packages[f"event_{fallback_event_id}"]
        assert all(item["id"].startswith(f"gift_{comm_mod.pid_of('Fallback.txt')}_")
                   for item in fallback_package["items"])

        package_store = RoomStore(os.path.join(tmp, "clothing_packages"))
        package_store.sync_personas([("Claudia.txt", "Claudia")])
        package_closet = persona_room_id("Claudia.txt")
        preset_names = [p["name"] for p in package_store.wardrobe_outfits(package_closet, "Claudia.txt")]
        assert preset_names == ["秋日序言", "晨曦序曲"], preset_names
        assert all(p["usable"] for p in package_store.wardrobe_outfits(package_closet, "Claudia.txt"))
        assert not package_store.packages_for("Claudia.txt")
        assert not any(i["id"] == "claudia_formal_mantle"
                       for i in package_store.rooms[package_closet]["wardrobe"]["items"])
        user_preset_names = [p["name"] for p in package_store.wardrobe_outfits("my_home", "user")]
        assert user_preset_names == ["林间行板", "页间来信", "地面信标"], user_preset_names
        assert all(p["usable"] for p in package_store.wardrobe_outfits("my_home", "user"))
        assert package_store.apply_wardrobe_outfit("my_home", "user", "preset_knight_daily") == ""
        assert any(i["id"] == "user_knight_coat" for i in package_store.outfit_of("user")["body"])
        assert package_store.apply_wardrobe_outfit("my_home", "user", "preset_navigator_daily") == ""
        assert any(i["id"] == "user_nav_jacket" for i in package_store.outfit_of("user")["body"])
        assert any(i["id"] == "user_nav_thermos" for i in package_store.outfit_of("user")["external"])
        assert package_store.apply_wardrobe_outfit("my_home", "user", "preset_default") == ""
        assert any(i["id"] == "user_forest_cardigan" for i in package_store.outfit_of("user")["body"])
        # 未确立亲密关系前无礼服预设；首次穿上印象装后自动在衣柜发放伴侣印象装包裹「晨间行板」
        assert package_store.apply_wardrobe_outfit(package_closet, "Claudia.txt", "preset_formal") != ""
        assert package_store.apply_wardrobe_outfit(package_closet, "Claudia.txt", "preset_fantasy") == ""
        assert any(i["id"] == "claudia_capelet" for i in package_store.outfit_of("Claudia.txt")["body"])
        assert [pkg["id"] for pkg in package_store.packages_for("Claudia.txt")] == ["event_claudia_morning_andante"]
        assert package_store.apply_wardrobe_outfit(package_closet, "Claudia.txt", "preset_default") == ""
        assert any(i["id"] == "claudia_daily_cardigan" for i in package_store.outfit_of("Claudia.txt")["body"])
        # 删掉已有预设后重载不会重新冒出
        assert package_store.delete_wardrobe_outfit(package_closet, "Claudia.txt", "preset_fantasy") == ""
        package_store.sync_personas([("Claudia.txt", "Claudia")])
        reloaded_presets = RoomStore(os.path.join(tmp, "clothing_packages"))
        reloaded_presets.sync_personas([("Claudia.txt", "Claudia")])
        assert [p["name"] for p in reloaded_presets.wardrobe_outfits(package_closet, "Claudia.txt")] == ["秋日序言"]
        assert [p["name"] for p in package_store.wardrobe_outfits(package_closet, "Claudia.txt")] == ["秋日序言"]

        # Charlotte：初始仅有常服「午后书简」与印象装「霜月龙裔」；首次穿印象装发放「银誓守卫」；确立关系后发放「月下手稿」与「银墨回函」
        charlotte_store = RoomStore(os.path.join(tmp, "charlotte_wardrobe"))
        charlotte_store.sync_personas([("Charlotte.txt", "Charlotte")])
        charlotte_closet = persona_room_id("Charlotte.txt")
        charlotte_presets = charlotte_store.wardrobe_outfits(charlotte_closet, "Charlotte.txt")
        assert [p["name"] for p in charlotte_presets] == ["午后书简", "霜月龙裔"]
        assert all(p["usable"] for p in charlotte_presets)
        assert not charlotte_store.packages_for("Charlotte.txt")
        assert any(i["id"] == "charlotte_daily_cardigan" for i in charlotte_store.outfit_of("Charlotte.txt")["body"])
        assert any(i["id"] == "charlotte_daily_pen" for i in charlotte_store.outfit_of("Charlotte.txt")["external"])
        assert charlotte_store.apply_wardrobe_outfit(charlotte_closet, "Charlotte.txt", "preset_fantasy") == ""
        fantasy_outfit = charlotte_store.outfit_of("Charlotte.txt")
        fantasy_ids = {item["id"] for layers in fantasy_outfit.values() for item in layers}
        assert "charlotte_gauze_robe" not in fantasy_ids and "charlotte_silver_tights" not in fantasy_ids
        assert {"charlotte_dragon_horns", "charlotte_dragon_tail", "charlotte_dragon_wings"} <= fantasy_ids
        assert any(i["name"] == "白银五瓣盘结发饰" for i in fantasy_outfit["head"])
        assert any(i["name"] == "双侧银白盘结与菱形宝石流苏腰链" for i in fantasy_outfit["body"])
        assert [pkg["id"] for pkg in charlotte_store.packages_for("Charlotte.txt")] == ["event_charlotte_silver_oath"]
        assert charlotte_store.apply_wardrobe_outfit(charlotte_closet, "Charlotte.txt", "preset_formal") != ""
        assert charlotte_store.grant_relationship_clothing("Charlotte.txt")
        assert not charlotte_store.grant_relationship_clothing("Charlotte.txt")
        assert [p["name"] for p in charlotte_store.wardrobe_outfits(charlotte_closet, "Charlotte.txt")] == [
            "午后书简", "霜月龙裔", "月下手稿"
        ]
        assert charlotte_store.apply_wardrobe_outfit(charlotte_closet, "Charlotte.txt", "preset_formal") == ""
        assert any(i["id"] == "charlotte_formal_folio" for i in charlotte_store.outfit_of("Charlotte.txt")["external"])
        assert charlotte_store.apply_wardrobe_outfit(charlotte_closet, "Charlotte.txt", "preset_default") == ""
        user_default_ids = {item["id"] for item in charlotte_store.rooms["my_home"]["wardrobe"]["items"]}
        assert {"user_knight_shirt", "user_knight_vest", "user_knight_coat", "user_knight_pants"} <= user_default_ids
        assert "knight_ink_coat" not in user_default_ids and "knight_oath_armor" not in user_default_ids
        charlotte_pkgs = {pkg["id"]: pkg for pkg in charlotte_store.packages_for("Charlotte.txt")}
        assert set(charlotte_pkgs) == {"event_charlotte_silver_ink", "event_charlotte_silver_oath"}
        assert charlotte_pkgs["event_charlotte_silver_ink"]["name"] == "银墨回函"
        assert charlotte_pkgs["event_charlotte_silver_oath"]["name"] == "银誓守卫"
        assert not charlotte_store.packages_for("user")
        assert charlotte_store.enter_room("user", charlotte_closet, "我", force=True) == ""
        charlotte_store.positions["user"] = charlotte_store.position_of("Charlotte.txt")
        for pkg_id, pkg_name, check_id in (
            ("event_charlotte_silver_ink", "银墨回函", "knight_ink_coat"),
            ("event_charlotte_silver_oath", "银誓守卫", "knight_oath_armor"),
        ):
            charlotte_store.reset_turn_hands("Charlotte.txt")
            assert charlotte_store.change_package(charlotte_closet, "Charlotte.txt", {
                "action": "take", "package_id": pkg_id, "wardrobe_room_id": charlotte_closet,
            }) == ""
            charlotte_store.reset_turn_hands("Charlotte.txt")
            assert charlotte_store.change_package(charlotte_closet, "Charlotte.txt", {
                "action": "give", "package_id": pkg_id, "target_id": "user",
            }) == ""
            assert charlotte_store.change_package(charlotte_closet, "user", {
                "action": "store", "package_id": pkg_id, "wardrobe_room_id": "my_home",
            }) == ""
            assert charlotte_store.change_package(charlotte_closet, "user", {
                "action": "open", "package_id": pkg_id, "wardrobe_room_id": "my_home",
            }) == ""
            assert any(item["id"] == check_id for item in charlotte_store.rooms["my_home"]["wardrobe"]["items"])
            gift_preset = next(p for p in charlotte_store.wardrobe_outfits("my_home", "user") if p["name"] == pkg_name)
            assert gift_preset["usable"]
            assert not charlotte_store.enter_room("user", "my_home", force=True)
            assert charlotte_store.apply_wardrobe_outfit("my_home", "user", gift_preset["id"]) == ""
            assert not charlotte_store.enter_room("user", charlotte_closet, force=True)
            charlotte_store.positions["user"] = charlotte_store.position_of("Charlotte.txt")

        # Gemina：初始仅有常服「星蓝草图」与印象装「霓星漫游」；首次穿印象装发放「深空领航」；确立关系后发放「双子星冕」与「恒星坐标」
        gemina_store = RoomStore(os.path.join(tmp, "gemina_wardrobe"))
        gemina_store.sync_personas([("Gemina.txt", "Gemina")])
        gemina_closet = persona_room_id("Gemina.txt")
        gemina_presets = gemina_store.wardrobe_outfits(gemina_closet, "Gemina.txt")
        assert [p["name"] for p in gemina_presets] == ["星蓝草图", "霓星漫游"]
        assert all(p["usable"] for p in gemina_presets)
        assert not gemina_store.packages_for("Gemina.txt")
        assert any(i["id"] == "gemina_daily_cardigan" for i in gemina_store.outfit_of("Gemina.txt")["body"])
        assert any(i["id"] == "gemina_daily_tablet_milk" for i in gemina_store.outfit_of("Gemina.txt")["external"])
        assert gemina_store.apply_wardrobe_outfit(gemina_closet, "Gemina.txt", "preset_fantasy") == ""
        gemina_fantasy_ids = {item["id"] for layers in gemina_store.outfit_of("Gemina.txt").values() for item in layers}
        assert {"gemina_star_top", "gemina_cat_ears", "gemina_cat_tail"} <= gemina_fantasy_ids
        assert [pkg["id"] for pkg in gemina_store.packages_for("Gemina.txt")] == ["event_gemina_deep_space_nav"]
        assert gemina_store.apply_wardrobe_outfit(gemina_closet, "Gemina.txt", "preset_formal") != ""
        assert gemina_store.grant_relationship_clothing("Gemina.txt")
        assert not gemina_store.grant_relationship_clothing("Gemina.txt")
        assert [p["name"] for p in gemina_store.wardrobe_outfits(gemina_closet, "Gemina.txt")] == [
            "星蓝草图", "霓星漫游", "双子星冕"
        ]
        assert gemina_store.apply_wardrobe_outfit(gemina_closet, "Gemina.txt", "preset_formal") == ""
        assert any(i["id"] == "gemina_formal_clutch" for i in gemina_store.outfit_of("Gemina.txt")["external"])
        assert gemina_store.apply_wardrobe_outfit(gemina_closet, "Gemina.txt", "preset_default") == ""
        nav_default_ids = {item["id"] for item in gemina_store.rooms["my_home"]["wardrobe"]["items"]}
        assert {"user_nav_tee", "user_nav_shirt", "user_nav_jacket", "user_nav_pants"} <= nav_default_ids
        assert "nav_coord_coat" not in nav_default_ids and "nav_space_cloak" not in nav_default_ids
        gemina_pkgs = {pkg["id"]: pkg for pkg in gemina_store.packages_for("Gemina.txt")}
        assert set(gemina_pkgs) == {"event_gemina_stellar_coord", "event_gemina_deep_space_nav"}
        assert gemina_pkgs["event_gemina_stellar_coord"]["name"] == "恒星坐标"
        assert gemina_pkgs["event_gemina_deep_space_nav"]["name"] == "深空领航"
        assert not gemina_store.packages_for("user")
        assert gemina_store.enter_room("user", gemina_closet, "我", force=True) == ""
        gemina_store.positions["user"] = gemina_store.position_of("Gemina.txt")
        for pkg_id, pkg_name, check_id in (
            ("event_gemina_stellar_coord", "恒星坐标", "nav_coord_coat"),
            ("event_gemina_deep_space_nav", "深空领航", "nav_space_cloak"),
        ):
            gemina_store.reset_turn_hands("Gemina.txt")
            assert gemina_store.change_package(gemina_closet, "Gemina.txt", {
                "action": "take", "package_id": pkg_id, "wardrobe_room_id": gemina_closet,
            }) == ""
            gemina_store.reset_turn_hands("Gemina.txt")
            assert gemina_store.change_package(gemina_closet, "Gemina.txt", {
                "action": "give", "package_id": pkg_id, "target_id": "user",
            }) == ""
            assert gemina_store.change_package(gemina_closet, "user", {
                "action": "store", "package_id": pkg_id, "wardrobe_room_id": "my_home",
            }) == ""
            assert gemina_store.change_package(gemina_closet, "user", {
                "action": "open", "package_id": pkg_id, "wardrobe_room_id": "my_home",
            }) == ""
            assert any(item["id"] == check_id for item in gemina_store.rooms["my_home"]["wardrobe"]["items"])
            gift_preset = next(p for p in gemina_store.wardrobe_outfits("my_home", "user") if p["name"] == pkg_name)
            assert gift_preset["usable"]
            assert not gemina_store.enter_room("user", "my_home", force=True)
            assert gemina_store.apply_wardrobe_outfit("my_home", "user", gift_preset["id"]) == ""
            assert not gemina_store.enter_room("user", gemina_closet, force=True)
            gemina_store.positions["user"] = gemina_store.position_of("Gemina.txt")

        # 保留已有存档中的自定义配装与穿着状态
        assert charlotte_store.save_wardrobe_outfit(charlotte_closet, "Charlotte.txt", "自定义晚间配装") == ""
        assert charlotte_store.apply_wardrobe_outfit(charlotte_closet, "Charlotte.txt", "preset_formal") == ""
        reloaded_charlotte = RoomStore(os.path.join(tmp, "charlotte_wardrobe"))
        reloaded_charlotte.sync_personas([("Charlotte.txt", "Charlotte")])
        assert any(p["name"] == "自定义晚间配装"
                   for p in reloaded_charlotte.wardrobe_outfits(charlotte_closet, "Charlotte.txt"))
        assert any(i["id"] == "charlotte_formal_folio"
                   for i in reloaded_charlotte.outfit_of("Charlotte.txt")["external"])
        assert package_store.grant_relationship_clothing("Claudia.txt")
        assert not package_store.grant_relationship_clothing("Claudia.txt")
        assert any(p["name"] == "暮色礼装" and p["usable"]
                   for p in package_store.wardrobe_outfits(package_closet, "Claudia.txt"))
        assert package_store.apply_wardrobe_outfit(package_closet, "Claudia.txt", "preset_formal") == ""
        assert any(i["id"] == "claudia_formal_mantle" for i in package_store.outfit_of("Claudia.txt")["body"])
        assert package_store.apply_wardrobe_outfit(package_closet, "Claudia.txt", "preset_default") == ""
        event_package = package_store.clothing_packages["event_claudia_relationship"]
        restored_package_store = RoomStore(os.path.join(tmp, "clothing_packages"))
        assert restored_package_store.clothing_packages["event_claudia_relationship"]["name"] == "晨昏律动"
        assert restored_package_store.clothing_events["claudia_relationship"]
        assert event_package["name"] == "晨昏律动" and len(event_package["items"]) == 13
        assert event_package["event_id"] == "claudia_relationship"
        claudia_pkgs = {pkg["id"]: pkg for pkg in package_store.packages_for("Claudia.txt")}
        assert set(claudia_pkgs) == {"event_claudia_morning_andante", "event_claudia_relationship"}
        assert claudia_pkgs["event_claudia_morning_andante"]["name"] == "晨间行板"
        assert claudia_pkgs["event_claudia_relationship"] == event_package
        assert not package_store.packages_for("user")
        grant_log = next(log for log in reversed(package_store.logs) if "晨昏律动" in log["text"])
        assert package_store.can_hear(grant_log, "Claudia.txt")
        assert not package_store.can_hear(grant_log, "user")
        assert event_package["outfit"]["feet"][-2:] == ["user_formal_trousers_feet", "user_formal_oxford_shoes"]
        event_log = grant_log["text"]
        assert "晨昏律动" in event_log
        assert all(item["name"] in event_log for item in event_package["items"])
        assert not any(item["id"] == "user_formal_wing_shirt"
                       for item in package_store.rooms[package_closet]["wardrobe"]["items"])
        assert package_store.enter_room("user", package_closet, "我", force=True) == ""
        package_store.positions["user"] = package_store.position_of("Claudia.txt")
        package_store.reset_turn_hands("user")
        event_package_id = event_package["id"]
        assert package_store.change_package(package_closet, "user", {
            "action": "take", "package_id": event_package_id, "wardrobe_room_id": package_closet,
        }) == "这个事件包裹由收件人自行管理"
        assert package_store.change_package(package_closet, "Claudia.txt", {
            "action": "take", "package_id": event_package_id, "wardrobe_room_id": package_closet,
        }) == ""
        package_store.reset_turn_hands("Claudia.txt")
        assert package_store.change_package(package_closet, "Claudia.txt", {
            "action": "give", "package_id": event_package_id, "target_id": "user",
        }) == ""
        assert package_store.clothing_packages[event_package_id]["owner"] == "user"
        package_store.reset_turn_hands("user")
        package_store.set_hand_bound("user", "both", True, "包裹测试")
        assert package_store.change_package(package_closet, "user", {
            "action": "store", "package_id": event_package_id, "wardrobe_room_id": "my_home",
        }) == ""
        assert package_store.hand_state("user", "left") == "bound"
        assert package_store.hand_state("user", "right") == "bound"
        assert package_store.change_package(package_closet, "user", {
            "action": "open", "package_id": event_package_id, "wardrobe_room_id": "my_home",
        }) == ""
        assert package_store.hand_state("user", "left") == "bound"
        assert package_store.hand_state("user", "right") == "bound"
        assert package_store.clothing_packages[event_package_id]["state"] == "opened"
        assert {item["id"] for item in package_store.rooms["my_home"]["wardrobe"]["items"]} >= {
            "user_formal_wing_shirt", "user_formal_trousers", "user_formal_trousers_feet",
        }
        saved_outfit = next(item for item in package_store.wardrobe_outfits("my_home", "user")
                            if item["name"] == "晨昏律动")
        assert saved_outfit["usable"]
        package_store.set_hand_bound("user", "both", False)
        package_store.positions["Claudia.txt"] = package_store.position_of("user")
        package_store.reset_turn_hands("user")
        assert package_store.change_clothing(
            package_closet, "user", "user", "user_formal_oxford_shoes", "take",
            wardrobe_room_id="my_home") == ""
        package_store.set_hand_bound("user", "both", True, "衣物存放测试")
        assert package_store.change_clothing(
            package_closet, "user", "user", "user_formal_oxford_shoes", "store",
            wardrobe_room_id=package_closet) == ""
        assert package_store.clothing_location("user_formal_oxford_shoes") == {
            "state": "wardrobe", "room_id": package_closet
        }
        assert package_store.hand_state("user", "left") == "bound"
        assert package_store.hand_state("user", "right") == "bound"
        package_store.set_hand_bound("user", "both", False)
        assert package_store.change_clothing(
            package_closet, "user", "user", "user_formal_oxford_shoes", "take",
            wardrobe_room_id=package_closet) == ""
        package_store.reset_turn_hands("user")
        assert package_store.change_clothing(
            package_closet, "user", "Claudia.txt", "user_formal_oxford_shoes", "give") == ""
        assert package_store.clothing_location("user_formal_oxford_shoes") == {
            "state": "carried", "owner": "Claudia.txt"
        }

        parsed_package = parse_actor_reply(
            '{"package":{"action":"give","package_id":"event_claudia_relationship",'
            '"target_id":"user"}}', {"Claudia.txt", "user"}, {package_closet})
        assert parsed_package["package"]["action"] == "give"

        closet_store = RoomStore(os.path.join(tmp, "wardrobe_renovation"))
        closet_store.sync_personas([("Claudia.txt", "Claudia")])
        closet_id = persona_room_id("Claudia.txt")
        closet_before = closet_store.rooms[closet_id]["wardrobe"]
        changed_wardrobe = {"enabled": True, "items": [{
            "id": "renovated_hat", "name": "装修后的帽子", "part": "head", "coverage": "N",
        }]}
        closet_store.renovate_room(closet_id, {
            "wardrobe": changed_wardrobe, "wardrobe_supplied": True,
            "ascii_map": closet_store.rooms[closet_id]["ascii_map"],
        })
        assert closet_store.rooms[closet_id]["wardrobe"] == closet_before
        closet_store.renovate_room(closet_id, {
            "wardrobe": changed_wardrobe, "wardrobe_supplied": True,
            "ascii_map": closet_store.rooms[closet_id]["ascii_map"],
        }, allow_wardrobe_changes=True)
        assert {item["id"] for item in closet_store.rooms[closet_id]["wardrobe"]["items"]} >= {"renovated_hat"}

        # 角色自主移动到公共客厅
        assert store.enter_room("Gemina.txt", "lounge", "Gemina") == ""
        assert store.occupants["Gemina.txt"] == "lounge"

        # 用户创建私有场景默认由用户持有钥匙
        custom = store.add_room({
            "name": "秘密天文台",
            "theme": "观星",
            "ascii_map": ["┌────[望远镜]────┐", "│               │", "└──────[门]─────┘"],
        }, creator_id="user", is_public=False)
        assert store.has_key("user", custom["id"]) and not store.has_key("Claudia.txt", custom["id"])

        # 3. 热点解析与字符画严格等宽对齐 + 椅子/墙边位置互动
        text, hotspots = render_room_map(
            store.rooms[c_rid],
            [("user", "Madam Chen"), ("Claudia.txt", "Claudia")],
        )
        widths = {display_width(line) for line in text.splitlines()}
        assert len(widths) == 1, f"字符画各行显示宽度必须完全一致，实际: {widths}"
        assert "[钢琴]" in text and "[书架]" in text and "[椅子]" in text and "[墙边]" in text
        assert "[@Claudia]" not in text and "在场:" not in text
        assert not any(h["kind"] == "actor" for h in hotspots), "人物列表应只显示在地图下方"
        assert {"piano", "bookshelf", "desk", "door", "position", "wardrobe"} <= {h["action"] for h in hotspots if h["kind"] == "facility"}

        legacy_closet = normalize_room({
            "id": "legacy_closet",
            "ascii_map": ["┌──────┐", "│[衣柜]│", "└──[门]┘"],
            "facilities": [{"token": "[衣柜]", "label": "衣柜", "action": "custom"}],
            "wardrobe": {"enabled": True, "items": []},
        })
        _, legacy_hotspots = render_room_map(legacy_closet, [])
        assert next(h for h in legacy_hotspots if h["label"] == "衣柜")["action"] == "wardrobe"

        assert store.move_position("user", "墙边", "Madam Chen") is True
        wall_labels = [lbl for _id, lbl, _req in position_interactions_for(store.position_of("user"), "房间中央")]
        assert "按在墙上 / 抵在墙边" in wall_labels
        assert store.move_position("user", "椅子", "Madam Chen") is True
        chair_labels = [lbl for _id, lbl, _req in position_interactions_for(store.position_of("user"), "房间中央")]
        assert "按在椅子上" in chair_labels and "坐到身旁 / 腿上" in chair_labels

        # 牵手带人出去（需同位置 + 100 条消息）& 言语跟随 & 被对方带出去
        assert store.hold_hand("user", "left", "Claudia.txt", "Madam Chen", "Claudia", msg_count=100) != "", "不在同一位置时不应允许牵手"
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "肩膀", "隔空拍肩", msg_count=100) != "", "不在同一位置时不应允许手部动作"
        assert store.move_position("user", store.position_of("Claudia.txt"), "Madam Chen") is True
        store._set_hand("user", "left", "free")
        assert store.hold_hand("user", "left", "Claudia.txt", "Madam Chen", "Claudia", msg_count=99) != "", "不足 100 条消息不应允许牵手带走"
        assert store.hold_hand("user", "left", "Claudia.txt", "Madam Chen", "Claudia", msg_count=100) == ""
        assert store.hand_state("user", "left") == "holding" and "握住" in store.hand_label("user", "left")
        assert store.hand_state("Claudia.txt", "left") == "held", "被牵的那只手也要更新成被握住"
        assert "被" in store.hand_label("Claudia.txt", "left")
        assert store.enter_room("user", "lounge", "Madam Chen") == ""
        assert store.occupants["Claudia.txt"] == "lounge", "牵手切换房间应把 Claudia 一起带出来"
        assert store.hold_hand("Gemina.txt", "left", "user", "Gemina", "Madam Chen", msg_count=100) != "", "同一只手不能被两个人同时牵"
        assert store.queue_hand_action("Claudia.txt", "left", "Gemina.txt", "Gemina", "肩膀", "被牵着还想抬手", msg_count=100) != "", "被牵着的手不能做新动作"
        store.release_hand("user", "left", {"user": "Madam Chen", "Claudia.txt": "Claudia"})
        assert store.hand_state("user", "left") == "free" and "自由" in store.hand_label("user", "left")
        assert store.hand_state("Claudia.txt", "left") == "free", "松手要两边一起恢复"
        store.set_following("Claudia.txt", "user", "Claudia", "Madam Chen")
        assert store.enter_room("user", "my_home", "Madam Chen") == ""
        assert store.occupants["Claudia.txt"] == "my_home", "跟随状态下切换房间应一起跟着走"
        store.set_following("Claudia.txt", None, "Claudia")
        assert store.enter_room("Claudia.txt", "lounge", "Claudia", bring_ids=["user"]) == ""
        assert store.occupants["user"] == "lounge", "对方 bring_user 移动时应把用户一起带出去"
        assert store.enter_room("user", c_rid, "Madam Chen") == ""
        assert store.enter_room("Claudia.txt", c_rid, "Claudia") == ""

        # 4. 按条数解锁部位 + 双手槽位与束缚规则（用户与角色是平等实体）
        assert part_allowed("肩膀", 0) == (True, 0)
        assert part_allowed("手掌 / 指尖", 49) == (False, 50)
        assert part_allowed("手掌 / 指尖", 50) == (True, 50)
        assert part_allowed("对方的左手", 49) == (False, 50)
        assert part_allowed("对方的右手", 50) == (True, 50)
        assert part_allowed("脸颊", 119) == (False, 120)
        assert part_allowed("脸颊", 120) == (True, 120)
        assert part_allowed("拥抱 / 拉近", 199) == (False, 200)
        assert part_allowed("拥抱 / 拉近", 200) == (True, 200)
        assert part_allowed("自定义部位", 199) == (False, 200)

        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "脸颊", "轻碰", msg_count=30) != ""
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "肩膀", "轻轻拍了拍", msg_count=30) == ""
        assert store.queue_hand_action("user", "right", "Claudia.txt", "Claudia", "衣袖 / 衣角", "拉一下", msg_count=30) != ""
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "目光注视", "", msg_count=0) == "", "动作互动内容允许留空"
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "目光注视", "安静地看着她", msg_count=0) == ""
        assert [a["hand"] for a in store.pending_of("user")] == ["left", "gaze"], "左手、右手、目光注视应各自独立并可同时共存"
        assert [a["text"] for a in store.pending_of("user")] == ["轻轻拍了拍", "安静地看着她"], "各动作应独立保存附加发言"
        assert store.queue_hand_action("user", "both", "Claudia.txt", "Claudia", "肩膀", "双手", msg_count=30) != "", "已移除双手选项"

        # 握住状态的手仍可脱离当前动作作出新动作
        assert store.hold_hand("user", "left", "Claudia.txt", "Madam Chen", "Claudia", msg_count=100) == ""
        assert "left" in store.available_hands("user")
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "肩膀", "松开手拍了拍肩", msg_count=100) == ""
        assert store.hand_state("user", "left") == "free" and store.hand_state("Claudia.txt", "left") == "free"

        # 双手都被束缚时，独立目光仍可用
        store.set_hand_bound("user", "both", True, note="丝带")
        assert store.available_hands("user") == []
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "肩膀", "尝试抬手", msg_count=100) != ""
        assert store.queue_hand_action("user", "gaze", "Claudia.txt", "Claudia", "目光注视", "直视对方", msg_count=0) == ""
        store.set_hand_bound("user", "right", False)
        store.reset_turn_hands("user")
        assert store.hand_state("user", "left") == "bound" and store.hand_state("user", "right") == "free"
        store.set_hand_bound("user", "both", False)

        # 4.1 角色也能对用户做同样的动作，并且会改动用户的手部状态
        assert store.queue_hand_action("Claudia.txt", "left", "user", "Madam Chen", "对方的左手", "牵起你的手", msg_count=100) == ""
        acts_room = store.take_pending("Claudia.txt", "Claudia")
        assert [a["hand"] for a in acts_room] == ["left"]
        assert store.hand_state("Claudia.txt", "left") == "used"
        assert store.hand_state("user", "left") == "used", "角色碰到用户的手时，用户那只手也要更新"

        # 4.2 角色与角色之间同样可以动手（不需要经过用户）
        store.reset_turn_hands("Claudia.txt")
        assert store.enter_room("Gemina.txt", c_rid, "Gemina", force=True) == ""
        store.move_position("Gemina.txt", store.position_of("Claudia.txt"), "Gemina")
        assert store.queue_hand_action("Claudia.txt", "right", "Gemina.txt", "Gemina", "肩膀", "拍了拍她的肩", msg_count=100) == ""
        assert [a["target_id"] for a in store.take_pending("Claudia.txt", "Claudia")] == ["Gemina.txt"]
        assert store.hand_state("Claudia.txt", "right") == "used"
        assert store.hold_hand("Claudia.txt", "left", "Gemina.txt", "Claudia", "Gemina", msg_count=100) == "", "角色之间也能牵手"
        assert store.hand_state("Gemina.txt", "left") == "held" and store.holding_of("Claudia.txt", "left") == "Gemina.txt"
        store.release_hand("Gemina.txt", "left", {"Gemina.txt": "Gemina", "Claudia.txt": "Claudia"})
        assert store.hand_state("Gemina.txt", "left") == "free" and store.holding_of("Claudia.txt", "left") == "", "被牵的一方抽手也要断开配对"

        # 5. 按音量与位置决定谁能听到（轻语仅同位置可听，正常音量全屋可听）
        store.enter_room("Gemina.txt", c_rid, "Gemina", force=True)
        store.move_position("user", "墙边", "Madam Chen")
        store.move_position("Claudia.txt", "墙边", "Claudia")
        store.move_position("Gemina.txt", "椅子", "Gemina")

        before_cnt = store.room_msg_count("Claudia.txt")
        whisper_targets = store.listeners_for_volume(c_rid, "user", "whisper")
        assert set(whisper_targets) == {"user", "Claudia.txt"}, f"轻语应仅同位置的人能听见: {whisper_targets}"
        store.append_log(c_rid, "user", "我", whisper_targets, "say", "只在墙边轻语的秘密", volume="whisper", pos="墙边")
        assert store.room_msg_count("Claudia.txt") == before_cnt + 1
        assert store.room_msg_count("Gemina.txt") == 0
        c_seen = [e["text"] for e in store.visible_logs_for("Claudia.txt", c_rid)]
        g_seen = [e["text"] for e in store.visible_logs_for("Gemina.txt", c_rid)]
        assert "只在墙边轻语的秘密" in c_seen and "只在墙边轻语的秘密" not in g_seen

        # 正常音量全屋都能听到
        normal_targets = store.listeners_for_volume(c_rid, "user", "normal")
        assert normal_targets == ["all"]
        store.append_log(c_rid, "user", "我", normal_targets, "say", "大家都能听见", volume="normal", pos="墙边")
        assert "大家都能听见" in [e["text"] for e in store.visible_logs_for("Gemina.txt", c_rid)]

        # 小屋 ↔ 手机沟通双向上下文互通（遵守听觉隔离，不泄密）
        c_phone_note = phone_room_status_note(store, "Claudia.txt", "Claudia", {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        g_phone_note = phone_room_status_note(store, "Gemina.txt", "Gemina", {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        assert "只在墙边轻语的秘密" in c_phone_note and "大家都能听见" in c_phone_note
        assert "只在墙边轻语的秘密" not in g_phone_note and "大家都能听见" in g_phone_note
        assert "你当前可见角色穿着" in c_phone_note and "衣柜库存" in c_phone_note
        assert "优先留意角色穿着与平时的不同" in c_phone_note
        store.enter_room("Gemina.txt", g_rid, "Gemina", force=True)
        g_far_phone_note = phone_room_status_note(
            store, "Gemina.txt", "Gemina", {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        assert g_far_phone_note == "", "不同房间时不注入小屋状态或服装上下文"
        store.enter_room("Gemina.txt", c_rid, "Gemina", force=True)
        store.move_position("Gemina.txt", "椅子", "Gemina")
        sys_p, turn_msgs = build_actor_turn_prompt(
            "你是 Claudia。", store, store.rooms[c_rid], "Claudia.txt", "Claudia",
            {"user": "我", "Claudia.txt": "Claudia"}, store.visible_logs_for("Claudia.txt", c_rid),
            memory_block="\n\n长期记忆：用户喜欢冰镇香蕉牛奶",
            phone_history="- [22:50] 用户: 刚刚在手机上聊过天",
        )
        assert "冰镇香蕉牛奶" in turn_msgs[0]["content"] and "冰镇香蕉牛奶" not in sys_p
        assert "刚刚在手机上聊过天" in turn_msgs[0]["content"]
        assert "优先留意角色穿着与平时的不同" in sys_p
        sys_p2, turn_msgs2 = build_actor_turn_prompt(
            "你是 Claudia。", store, store.rooms[c_rid], "Claudia.txt", "Claudia",
            {"user": "我", "Claudia.txt": "Claudia"}, store.visible_logs_for("Claudia.txt", c_rid),
            memory_block="\n\n长期记忆：又新增了一条不同记忆",
            awareness="位置变动提示",
        )
        assert sys_p == sys_p2, "房间静态 system 必须在不同动态状态下逐字节一致"
        assert "又新增了一条不同记忆" in turn_msgs2[0]["content"] and "位置变动提示" in turn_msgs2[0]["content"]

        # 两个 NPC 在另一个位置轻语，用户听不清
        store.move_position("Claudia.txt", "椅子", "Claudia")
        npc_whisper = store.listeners_for_volume(c_rid, "Claudia.txt", "whisper")
        assert set(npc_whisper) == {"Claudia.txt", "Gemina.txt"}
        store.append_log(c_rid, "Claudia.txt", "Claudia", npc_whisper, "say", "椅子旁的小声密谋", volume="whisper", pos="椅子")
        user_view = store.user_display_logs(c_rid, {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        assert all("椅子旁的小声密谋" not in e["text"] for e in user_view)
        assert any(e.get("redacted") for e in user_view)

        # 公开小动作同房全员可见；隐秘身体接触仅双方可见
        store.move_position("user", "椅子", "Madam Chen")
        assert store.queue_hand_action("user", "left", "Claudia.txt", "Claudia", "肩膀", "公开拍拍肩", msg_count=200, secret=False) == ""
        assert store.queue_hand_action("user", "right", "Claudia.txt", "Claudia", "手掌 / 指尖", "桌下偷偷勾手指", msg_count=200, secret=True) == ""
        acts_mix = store.take_pending("user", "我")
        store.append_log(c_rid, "user", "我", ["user", "Claudia.txt"], "action", "", actions=acts_mix, volume="whisper", pos="墙边")
        store.reset_turn_hands("user")
        c_acts = [a["text"] for e in store.visible_logs_for("Claudia.txt", c_rid) for a in e.get("actions") or []]
        g_acts = [a["text"] for e in store.visible_logs_for("Gemina.txt", c_rid) for a in e.get("actions") or []]
        assert "公开拍拍肩" in c_acts and "桌下偷偷勾手指" in c_acts
        assert "公开拍拍肩" in g_acts and "桌下偷偷勾手指" not in g_acts, "公开动作应全房可见，隐秘接触旁人不可见"

        # 动作产生 V / T 数值（设施不产生，隐秘接触张力更高）
        from comm.comm_room import room_action_vt
        assert room_action_vt("设施") == ("", 0, 0)
        c_gaze, v_gaze, t_gaze = room_action_vt("目光注视")
        c_ear, v_ear, t_ear = room_action_vt("耳畔", secret=False)
        _, _, t_ear_sec = room_action_vt("耳畔", secret=True)
        assert c_gaze and v_gaze > 0 and t_gaze > 0
        assert t_ear > t_gaze and t_ear_sec > t_ear

        # 5b. 回归：apply_room_action_vt 不应双重计算冷却惩罚
        import config as _cfg
        now = datetime(2026, 12, 20, 14)
        for label, expected_t in (("日常", int(t_ear * _cfg.COMM_TENSION_DAILY_RATE)), ("特殊空闲", t_ear)):
            with tempfile.TemporaryDirectory(dir=tmp) as vt_tmp:
                vt_p = os.path.join(vt_tmp, "personas")
                os.makedirs(vt_p)
                c_vt = comm_mod.Comm(vt_tmp, vt_p, now=lambda: now)
                try:
                    c_vt.set_persona("Claudia.txt")
                    c_vt.snapshot = lambda: {"state": "break"}
                    status = {"kind": "idle", "label": label, "begin": now - timedelta(minutes=1),
                              "end": now + timedelta(minutes=10)}
                    with patch.object(c_vt, "other_status", return_value=status):
                        _, dt = c_vt.apply_room_action_vt("Claudia.txt", [{"part": "耳畔", "secret": False}])
                    assert dt == expected_t, f"{label}首次小屋动作张力应为 {expected_t}，实际 {dt}"
                    cd = c_vt._interaction_prepare(comm_mod.pid_of("Claudia.txt"))["gain_cooldowns"][c_ear]
                    assert cd - c_vt._ms() == _cfg.COMM_TENSION_GAIN_COOLDOWN_SECONDS * 1000, "首次只应计一次冷却"
                finally:
                    c_vt.flush()
                    c_vt.voice.close()

        # 6. AI 建房与自主行动 / silent 回复解析
        gen = parse_generated_room('{"name":"旧书店","ascii_map":["┌──[书架]──┐","└──[门]──┘"]}', "书店")
        assert gen is not None and gen["name"] == "旧书店"
        parsed = parse_actor_reply(
            '{"silent":false,"volume":"whisper","action":"起身","speech":"我去客厅等你","move_to":"lounge","lock_door":false,"give_key":{"room_id":"'
            + c_rid + '","to":"user"}}',
            {"user", "Claudia.txt"}, set(store.rooms.keys()),
        )
        assert parsed["silent"] is False and parsed["volume"] == "whisper" and parsed["move_to"] == "lounge"
        wardrobe_parsed = parse_actor_reply('{"wardrobe_item_id":"claudia_orange_cuffs"}', {"Claudia.txt"})
        assert wardrobe_parsed["wardrobe_item_id"] == "claudia_orange_cuffs"
        hold_parsed = parse_actor_reply('{"hold_hand":"right"}', {"user", "Claudia.txt"})
        assert hold_parsed["hold_hand"] == "right", "模型牵手意图应保留左右手选择"
        assert parse_actor_reply('{"hold_hand":"invalid"}', {"user"})["hold_hand"] is None
        silent_parsed = parse_actor_reply('{"silent":true,"speech":"不应说出口"}', {"user", "Claudia.txt"})
        assert silent_parsed["silent"] is True and silent_parsed["speech"] == ""
        act_parsed = parse_actor_reply(
            '{"speech":"","actions":[{"hand":"left","target":"user","part":"手掌 / 指尖","text":"牵住你的手"},'
            '{"hand":"gaze","part":"目光注视","text":"看着你"},'
            '{"hand":"left","target":"不存在的人","part":"肩膀"},'
            '{"hand":"both","part":"肩膀"}]}',
            {"user", "Claudia.txt"},
        )
        assert [a["hand"] for a in act_parsed["actions"]] == ["left", "gaze"], "无效手部与越界目标应被丢掉"
        assert act_parsed["actions"][1]["part"] == "目光注视"
        assert parse_actor_reply('{"actions":[]}', {"user"})["actions"] == []
        impression_reply = parse_actor_reply(
            '{"impressions":{"Gemina.txt":"起初谨慎，如今愿意主动分享想法。","user":"错误目标",'
            '"Claudia.txt":"自我印象不应保存","unknown":"越界"}}',
            {"user", "Claudia.txt", "Gemina.txt"},
        )
        assert set(impression_reply["impressions"]) == {"Gemina.txt", "Claudia.txt"}
        assert store.update_impressions("Claudia.txt", impression_reply["impressions"],
                                        {"Claudia.txt", "Gemina.txt", "user"}) == 1
        assert store.impressions["Claudia.txt"] == {"Gemina.txt": "起初谨慎，如今愿意主动分享想法。"}
        assert store.update_impressions("Claudia.txt", {"user": "不得记录", "unknown": "越界"},
                                        {"Claudia.txt", "Gemina.txt", "user"}) == 0
        reloaded = RoomStore(tmp)
        assert reloaded.impressions["Claudia.txt"]["Gemina.txt"] == "起初谨慎，如今愿意主动分享想法。"
        assert any(item["id"] == "claudia_white_blouse"
                   for item in reloaded.outfit_of("user")["body"])
        tool_store = RoomStore(os.path.join(tmp, "impression_tool"))
        tool_store.sync_personas([("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina")])
        assert tool_store.enter_room("user", persona_room_id("Claudia.txt"), "我", force=True) == ""
        tool_store.positions["user"] = tool_store.position_of("Claudia.txt")
        wardrobe_result = execute_room_tool(
            tool_store, "Claudia.txt", "Claudia",
            {"wardrobe": {"target_id": "user", "item_id": "claudia_black_bodice"}},
            {"Claudia.txt": "Claudia", "Gemina.txt": "Gemina", "user": "我"},
        )
        assert any("等待对方确认" in result for result in wardrobe_result["results"]), wardrobe_result
        assert not any(item["id"] == "claudia_black_bodice"
                   for item in tool_store.outfit_of("user")["body"])
        for aid, title in (("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina")):
            assert tool_store.enter_room(aid, "lounge", title, force=True) == ""
        tool_result = execute_room_tool(
            tool_store, "Claudia.txt", "Claudia",
            {"impressions": {"Gemina.txt": "她会认真听完不同意见。", "user": "禁止"}},
            {"Claudia.txt": "Claudia", "Gemina.txt": "Gemina", "user": "我"},
        )
        assert "已更新对 1 位角色的印象" in tool_result["results"]
        assert tool_store.impressions["Claudia.txt"] == {"Gemina.txt": "她会认真听完不同意见。"}
        reloaded.clear_logs()
        assert RoomStore(tmp).impressions["Claudia.txt"]["Gemina.txt"] == "起初谨慎，如今愿意主动分享想法。"

        # 移动反应开关：关闭时移动不改变注意力，开启后恢复原有行为
        movement_store = RoomStore(os.path.join(tmp, "movement_reaction"))
        movement_store.sync_personas([("Gemina.txt", "Gemina")])
        assert movement_store.enter_room("Gemina.txt", "my_home", "Gemina", force=True) == ""
        assert movement_store.attention_of("Gemina.txt") == 0
        movement_store.raise_attention("Gemina.txt", 1.0)
        assert movement_store.enter_room("user", "lounge", "我", force=True) == ""
        assert movement_store.attention_of("Gemina.txt") >= 0.99, "关闭时用户移动不应扣注意力"
        movement_store.react_to_move = True
        assert movement_store.enter_room("user", "my_home", "我", force=True) == ""
        assert movement_store.enter_room("user", "lounge", "我", force=True) == ""
        assert abs(movement_store.attention_of("Gemina.txt") - (1.0 - ATTENTION_LEAVE)) < 0.02, \
            "开启后用户移动应恢复注意力变化"

        # 7. 专注/睡眠自动反锁自己的房间、空闲系统随机活动（不发言）与注意力调度
        store.react_to_move = True
        assert store.enter_room("user", "lounge", "我") == ""
        store.sync_schedule_locks({"Claudia.txt": "focus", "Gemina.txt": "idle"},
                                  {"Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        assert store.occupants["Claudia.txt"] == c_rid
        assert store.rooms[c_rid]["locked_inside"] is True and store.rooms[c_rid]["locked_reason"] == "focus"
        assert store.enter_room("user", c_rid, "我") != "", "专注反锁期间即使有钥匙也进不去"
        store.sync_schedule_locks({"Claudia.txt": "idle", "Gemina.txt": "idle"},
                                  {"Claudia.txt": "Claudia", "Gemina.txt": "Gemina"})
        assert store.rooms[c_rid]["locked_inside"] is False, "结束专注后自动解除反锁"

        # 注意力在阈值以下 -> 系统随机移动或活动，不发言
        import time as _time
        now_ms = int(_time.time() * 1000) + 20 * 60 * 1000
        assert not store.awake("Gemina.txt", now_ms=now_ms)
        logs_before = len(store.logs)
        res = store.perform_idle_system_step("Gemina.txt", "Gemina", now_ms=now_ms, rng=random.Random(3))
        assert res.startswith(("activity:", "move:")), f"应执行本地随机活动或移动: {res}"
        new_logs = store.logs[logs_before:]
        assert new_logs and all(e["kind"] in ("sys", "move") for e in new_logs), "空闲随机活动不应发言"
        if res.startswith("activity:"):
            assert store.activity_label("Gemina.txt", now_ms=now_ms) != ""
            assert store.perform_idle_system_step("Gemina.txt", "Gemina", now_ms=now_ms + 60_000, rng=random.Random(3)) == ""

        # 注意力的半衰期、阈值与抬升
        base = int(_time.time() * 1000)
        store.raise_attention("Gemina.txt", 1.0, now_ms=base)
        assert store.awake("Gemina.txt", now_ms=base)
        half = max(1, int(store.attn_half_min or ATTENTION_HALF_MIN)) * 60_000
        assert abs(store.attention_of("Gemina.txt", now_ms=base + half) - 0.5) < 0.01, "一个半衰期应衰减到一半"
        assert store.attention_of("Gemina.txt", now_ms=base) >= ATTENTION_WAKE
        assert not store.awake("Gemina.txt", now_ms=base + 3 * half), "三个半衰期后应低于阈值"

        # 离开房间扣注意力；走进用户所在的房间加回来（用户走开对留下的人也成立）
        assert store.enter_room("Gemina.txt", store.current_room_id(), "Gemina", force=True) == ""
        t_attn = int(_time.time() * 1000)
        store.raise_attention("Gemina.txt", 1.0, now_ms=t_attn)
        assert store.attention_of("Gemina.txt", now_ms=t_attn) >= 1.0
        assert store.enter_room("Gemina.txt", g_rid, "Gemina", force=True) == ""
        assert abs(store.attention_of("Gemina.txt") - (1.0 - ATTENTION_LEAVE)) < 0.02, "离开房间应扣注意力"
        assert store.enter_room("Gemina.txt", store.current_room_id(), "Gemina", force=True) == ""
        assert abs(store.attention_of("Gemina.txt") - ATTENTION_ENTER) < 0.02, \
            "走进用户所在的房间应把人叫回神来（至少到注意阈值之上）"
        store.raise_attention("Gemina.txt", 1.0)
        assert store.enter_room("user", "my_home", "我") == ""
        assert store.attention_of("Gemina.txt") < 1.0, "用户走开后，留在房间里的人注意力也要掉"

        # 被叫到名字：不依赖「对话窗口」，跨房间也认得出；答不上的先记下来
        nm = {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"}
        assert summon_targets(store, "Claudia，你在吗？", nm) == ["Claudia.txt"]
        assert summon_targets(store, "有人吗", nm) == []
        assert summon_targets(store, "叫一下 Claudia 和 Gemina", nm) == ["Claudia.txt", "Gemina.txt"], \
            "多人点名应按出现顺序"
        assert summon_targets(store, "小克，过来一下", {"Claudia.txt": "Claudia (小克)"}) == ["Claudia.txt"], \
            "标题里的别名也要认"
        assert store.add_heard("Claudia.txt", "Claudia，你在吗", "lounge", "我")
        assert store.awake("Claudia.txt"), "叫名字应把人叫醒"
        heard = store.take_heard("Claudia.txt")
        assert len(heard) == 1 and heard[0]["text"].startswith("Claudia") and heard[0]["room"] == "lounge"
        assert store.take_heard("Claudia.txt") == []

        # 自动触发：注意力 + 每小时额度决定走模型还是系统；睡觉 / 专注的人跳过
        rng = random.Random(7)
        assert auto_step_plan(store, c_rid, set(), False, 100, rng=rng, include_other_rooms=True) is None
        blocked_ids = {"Claudia.txt"}
        store.auto_turns.pop("Gemina.txt", None)
        store.raise_attention("Gemina.txt", 1.0)
        plan = auto_step_plan(store, c_rid, set(), True, 100, rng=random.Random(1),
                              include_other_rooms=True, blocked_ids=blocked_ids)
        assert plan is not None and plan[0] == "model" and plan[1] == "Gemina.txt", plan
        store.auto_turns["Gemina.txt"] = [int(_time.time() * 1000)] * 8
        assert store.auto_budget_left("Gemina.txt") == 0, "自主开口额度用完后应转系统"
        plan = auto_step_plan(store, c_rid, set(), True, 100, rng=random.Random(1),
                              include_other_rooms=True, blocked_ids=blocked_ids)
        assert plan is not None and plan[0] == "system", plan
        store.auto_turns.pop("Gemina.txt", None)
        store.drop_attention("Gemina.txt", 1.0)
        plan = auto_step_plan(store, c_rid, set(), True, 100, rng=random.Random(1),
                              include_other_rooms=True, blocked_ids=blocked_ids)
        assert plan is not None and plan[0] == "system", "注意力低于阈值时由系统接管"
        plan = auto_step_plan(store, c_rid, set(), True, 100, rng=random.Random(1),
                              include_other_rooms=True, blocked_ids=blocked_ids, always_model=True)
        assert plan is not None and plan[0] == "model", "开启每次调用 API 后应跳过注意力与额度转系统"

        # 7.5 房间连接、门的内外侧、音量传播与断开房间的自动清理
        s2 = RoomStore(os.path.join(tmp, "rooms2"))
        s2.sync_personas([("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina")])
        assert "lounge" in s2.neighbors(c_rid) and c_rid in s2.neighbors("lounge"), "每间卧室都要连着公共客厅"
        assert s2.neighbors(c_rid) == ["lounge"], "卧室默认只通向客厅"
        assert s2.enter_room("user", c_rid, "我") != "", "没有门连着的地方走不过去"
        assert s2.path_between("my_home", c_rid) == ["my_home", "lounge", c_rid], "隔着客厅的房间要经过客厅"
        map_updates = []
        s2.on_map_changed = lambda text: map_updates.append(text)
        custom_room = s2.add_room({"name": "可装修房", "theme": "旧主题", "ascii_map": ["┌─[门]─┐", "└─────┘"]})
        renovated = s2.renovate_room(custom_room["id"], {
            "name": "新主题房", "theme": "新主题", "map_note": "门后有一条短廊。",
            "ascii_map": ["┌─[门]─┐", "│ [钢琴]│", "└─────┘"],
            "facilities": [{"token": "[钢琴]", "label": "钢琴", "action": "piano"}],
        })
        assert renovated and renovated["doors"] == custom_room["doors"] and map_updates
        assert "门后有一条短廊" in s2.map_description()
        s2.link_rooms("my_home", c_rid)
        assert c_rid in s2.neighbors("my_home") and "my_home" in s2.neighbors(c_rid), "连接一定是双向的"
        s2.unlink_rooms("my_home", c_rid)
        assert c_rid not in s2.neighbors("my_home")

        # 门只有站在里侧能锁；锁上之后外面的人过不去，里侧的人自己开门才能出去
        assert s2.set_room_lock(c_rid, "user", True, "我") != "", "不在房间里面不能锁门"
        assert s2.grant_key(c_rid, "Claudia.txt", "user", "Claudia", "我") == ""
        assert s2.enter_room("user", "lounge", "我") == ""
        assert s2.enter_room("user", c_rid, "我") == "", "先走到客厅，再进 Claudia 的房间"
        assert s2.set_room_lock(c_rid, "user", True, "我") == ""
        assert s2.door_between(c_rid, "lounge")["locked"] and s2.door_between("lounge", c_rid)["locked"], \
            "一扇门两边都要记成锁上"
        assert s2.rooms[c_rid]["locked_inside"] is True and s2.rooms["lounge"]["locked_inside"] is False
        assert s2.enter_room("user", "lounge", "我") == "", "里侧的人自己开门能出去"
        assert not s2.door_between(c_rid, "lounge")["locked"], "自己出门时把锁打开了"
        s2.enter_room("user", c_rid, "我")
        s2.set_room_lock(c_rid, "user", True, "我")
        s2.enter_room("Gemina.txt", "lounge", "Gemina", force=True)
        assert s2.enter_room("Gemina.txt", c_rid, "Gemina") != "", "反锁的门挡得住外面的人"
        s2.set_room_lock(c_rid, "user", False, "我")

        # 走不到客厅的房间自动删除，里面的人回到客厅
        orphan = s2.add_room({"name": "断开的储藏室", "ascii_map": ["┌──[门]──┐", "└────────┘"]},
                             creator_id="user", attach_to="lounge")
        assert orphan["id"] in s2.neighbors("lounge")
        s2.enter_room("Gemina.txt", orphan["id"], "Gemina", force=True)
        s2.unlink_rooms("lounge", orphan["id"])
        dropped = s2.prune_orphans()
        assert orphan["id"] in dropped and orphan["id"] not in s2.rooms
        assert s2.occupants["Gemina.txt"] == "lounge", "被删房间里的人回到公共客厅"

        # 手动删除房间：门一起断掉；内置房间不能删
        spare = s2.add_room({"name": "临时标本室", "ascii_map": ["┌──[门]──┐", "└────────┘"]},
                            creator_id="user", attach_to="lounge")
        assert spare["id"] in s2.neighbors("lounge")
        assert s2.delete_room(spare["id"]) and spare["id"] not in s2.rooms
        assert spare["id"] not in s2.neighbors("lounge") and not s2.delete_room("lounge")

        # 大声呼喊：隔壁听得见并标明来处，再远就听不见；正看书的人会被吵到
        user_room = s2.current_room_id()
        s2.enter_room("Claudia.txt", user_room, "Claudia", force=True)
        s2.activities["Claudia.txt"] = {"label": "看书", "until": int(_time.time() * 1000) + 600_000,
                                        "room_id": user_room}
        shout = s2.append_log(user_room, "user", "我", ["all"], "say", "喂——有人吗", volume="shout")
        assert set(shout.get("spill") or []) == set(s2.neighbors(user_room))
        assert s2.mood_of("Claudia.txt").get("label") == "被吵到", "大声喊会吵到正在看书的人"
        assert any(e.get("from_room") for e in s2.visible_logs_for("Gemina.txt", "lounge")), \
            "隔壁房间要听得见，并标明是从哪传来的"
        assert all("喂——有人吗" not in e.get("text", "") for e in s2.visible_logs_for("Gemina.txt", "my_home")), \
            "隔了两间房就听不见了"
        assert s2.moods and s2.activity_label("Claudia.txt").endswith("被吵到")
        brief = s2.awareness_brief("Gemina.txt")
        assert "【听觉与空间】" in brief and "隔壁房间" in brief and "大声呼喊" in brief
        assert "轻语" in brief and "正常音量" in brief

        # 门边选门偷听、敲门、对着门正常音量说话与反锁门 60% 随机屏蔽机制
        from comm.comm_room import (
            LOCKED_DOOR_MASK_CHAR, is_door_position, mask_locked_door_text, volume_at_least,
        )
        assert is_door_position("门边") and is_door_position("门口") and is_door_position("房门")
        assert not is_door_position("房间中央") and not is_door_position("储物柜")
        assert not volume_at_least("whisper", "normal")
        assert volume_at_least("normal", "normal") and volume_at_least("shout", "normal")
        masked_sample = mask_locked_door_text("一二三四五六七八九十", 0.6)
        assert len(masked_sample) == 10 and masked_sample.count(LOCKED_DOOR_MASK_CHAR) == 6, \
            f"10 字文本应随机屏蔽 6 个字符: {masked_sample!r}"
        masked_space = mask_locked_door_text("一二三四五 六七八九十", 0.6)
        assert masked_space[5] == " " and masked_space.count(LOCKED_DOOR_MASK_CHAR) == 6

        s2.enter_room("user", "my_home", "我", force=True)
        s2.move_position("user", "书桌", "我")
        s2.enter_room("Claudia.txt", "lounge", "Claudia", force=True)
        s2.enter_room("Gemina.txt", c_rid, "Gemina", force=True)
        s2.move_position("Gemina.txt", "椅子", "Gemina")

        # 1) 必须选择偷听哪扇门：Claudia 虽站在客厅门边，未选门时两边的正常发言都听不到
        s2.append_log("my_home", "user", "我", ["all"], "say", "未选门时不该被偷听", volume="normal", pos="书桌")
        assert all(e.get("text") != "未选门时不该被偷听" for e in s2.visible_logs_for("Claudia.txt", "lounge"))

        # 选择偷听 my_home 的门：只听见 my_home（且看不见动作），听不见另一扇相连门 c_rid
        assert s2.set_listening_door("Claudia.txt", "my_home", "Claudia") == ""
        assert s2.listening_door_of("Claudia.txt") == "my_home"
        s2.append_log(
            "my_home", "user", "我", ["all"], "say", "在自己房间正常说话",
            actions=[{"hand": "left", "target_id": "user", "target_name": "我", "part": "设施", "text": "敲了敲桌角", "secret": False}],
            volume="normal", pos="书桌",
        )
        s2.append_log(c_rid, "Gemina.txt", "Gemina", ["all"], "say", "另一扇门里的正常说话", volume="normal", pos="椅子")
        c_lounge_logs = s2.visible_logs_for("Claudia.txt", "lounge")
        c_overheard = [e for e in c_lounge_logs if e.get("text") == "在自己房间正常说话"]
        assert len(c_overheard) == 1, "选择偷听该门后应听见相连房间的正常音量语言"
        assert c_overheard[0].get("from_room") == "我的房间" and c_overheard[0].get("heard_at_door") is True
        assert c_overheard[0].get("actions") == [], "偷听不应看见对方房间的动作"
        assert all(e.get("text") != "另一扇门里的正常说话" for e in c_lounge_logs), \
            "未选择偷听的其他门信息不应被听到"
        assert "在自己房间正常说话" in s2.awareness_brief("Claudia.txt")
        assert "另一扇门里的正常说话" not in s2.awareness_brief("Claudia.txt")

        # 轻语（volume < normal）与纯静默动作（kind="action"）：即使选了该门也听不见
        s2.append_log("my_home", "user", "我", ["user"], "say", "门外不该听见的轻语", volume="whisper", pos="门边")
        s2.append_log(
            "my_home", "user", "我", ["all"], "action", "（轻轻叹了口气）",
            actions=[{"hand": "gaze", "target_id": "user", "target_name": "我", "part": "目光注视", "text": "望向窗外", "secret": False}],
            volume="normal", pos="门边",
        )
        c_lounge_texts = [e.get("text") for e in s2.visible_logs_for("Claudia.txt", "lounge")]
        assert "门外不该听见的轻语" not in c_lounge_texts, "轻语音量低于正常，门边不应听见"
        assert "（轻轻叹了口气）" not in c_lounge_texts, "非语言静默动作，门边不应听见"

        # 2) 反锁房门：偷听门内内容随机屏蔽 60% 字符且落盘稳定；房内的人仍看得到原文
        s2.enter_room("user", "lounge", "我", force=True)
        s2.enter_room("Claudia.txt", c_rid, "Claudia", force=True)
        s2.move_position("Claudia.txt", "书桌", "Claudia")
        assert s2.set_room_lock(c_rid, "Claudia.txt", True, "Claudia") == ""
        assert s2.set_listening_door("user", c_rid, "我") == ""
        locked_secret = "一二三四五六七八九十"
        s2.append_log(c_rid, "Claudia.txt", "Claudia", ["all"], "say", locked_secret, volume="normal", pos="书桌")
        u_logs_1 = s2.user_display_logs("lounge", {})
        u_logs_2 = s2.user_display_logs("lounge", {})
        muffled_1 = [e for e in u_logs_1 if e.get("from_room") == s2.rooms[c_rid]["name"] and e.get("muffled_by_lock")]
        muffled_2 = [e for e in u_logs_2 if e.get("from_room") == s2.rooms[c_rid]["name"] and e.get("muffled_by_lock")]
        assert len(muffled_1) == 1 and muffled_1[0].get("heard_at_door") is True
        assert len(muffled_1[0]["text"]) == 10 and muffled_1[0]["text"].count(LOCKED_DOOR_MASK_CHAR) == 6, \
            f"反锁门内内容应随机屏蔽 60% 字符: {muffled_1[0]['text']!r}"
        assert muffled_1[0]["text"] == muffled_2[0]["text"], "同一条被屏蔽记录多次读取结果必须稳定"
        assert any(e.get("text") == locked_secret for e in s2.visible_logs_for("Claudia.txt", c_rid)), \
            "房间内部人员应看到完整原文"

        # 3) 敲门并对着该门以正常音量说话：门内所有人清晰听见，其他门听不见
        err_knock, inside_knock = s2.knock_door("user", c_rid, "我")
        assert err_knock == "" and "Claudia.txt" in inside_knock
        assert s2.speaking_door_of("user") == c_rid
        assert any("门外传来敲门声" in e.get("text", "") for e in s2.visible_logs_for("Claudia.txt", c_rid))
        s2.enter_room("Gemina.txt", "my_home", "Gemina", force=True)
        s2.move_position("Gemina.txt", "书桌", "Gemina")
        s2.append_log("lounge", "user", "我", ["all"], "say", "你在里面吗，开门聊聊", volume="normal", pos="门边")
        c_door_heard = [e for e in s2.visible_logs_for("Claudia.txt", c_rid) if e.get("text") == "你在里面吗，开门聊聊"]
        assert len(c_door_heard) == 1 and c_door_heard[0].get("from_door_outside") is True
        assert not c_door_heard[0].get("muffled_by_lock"), "门外对着门说给门内听不应被反锁屏蔽"
        assert all(e.get("text") != "你在里面吗，开门聊聊" for e in s2.visible_logs_for("Gemina.txt", "my_home")), \
            "对着 Claudia 门说的话不应传到未瞄准的另一扇门"

        # 持久化恢复 listening_doors / speaking_doors，且离开门边后自动清除
        reloaded_s2 = RoomStore(os.path.join(tmp, "rooms2"))
        assert reloaded_s2.listening_door_of("user") == c_rid and reloaded_s2.speaking_door_of("user") == c_rid
        s2.move_position("user", "沙发", "我")
        assert s2.listening_door_of("user") == "" and s2.speaking_door_of("user") == ""
        assert s2.set_room_lock(c_rid, "Claudia.txt", False, "Claudia") == ""

        # overhear / knock / door_speech 提示词渲染与静态 system 规则
        sys_ov, msgs_ov = build_actor_turn_prompt(
            "你是 Claudia。", s2, s2.rooms[c_rid], "Claudia.txt", "Claudia",
            {"user": "我", "Claudia.txt": "Claudia", "Gemina.txt": "Gemina"},
            s2.visible_logs_for("Claudia.txt", c_rid),
            trigger_reason="door_speech",
            awareness=s2.awareness_brief("Claudia.txt"),
        )
        assert "listen_door" in sys_ov and "knock_door" in sys_ov and "60%" in sys_ov
        assert "门外「公共客厅」对着门传来[正常音量]" in msgs_ov[0]["content"]
        assert "门外有人正对着你的房门说话" in msgs_ov[0]["content"]

        # 清空小屋聊天记录重置互动计数，但保留空间与实体状态。
        s2.room_counts["Claudia.txt"] = 4
        s2.last_user_interact["Claudia.txt"] = 123
        s2.set_following("Claudia.txt", "user", "Claudia", "我")
        s2.hands["user"] = {"left": {"state": "bound", "note": "测试", "link": "", "ts": 1}}
        before_room_ids = set(s2.rooms)
        before_occupants = dict(s2.occupants)
        removed = s2.clear_logs()
        assert removed > 0 and not s2.logs and not s2.room_counts and not s2.last_user_interact
        assert set(s2.rooms) == before_room_ids and s2.occupants == before_occupants
        assert s2.hand_state("user", "left") == "bound" and s2.following.get("Claudia.txt") == "user"
        assert not RoomStore(os.path.join(tmp, "rooms2")).logs, "清空结果必须落盘"

        personas_dir = os.path.join(tmp, "personas")
        os.makedirs(personas_dir, exist_ok=True)
        c = comm_mod.Comm(tmp, personas_dir)
        from comm.comm_persona import pid_of
        custom_persona = "RelationshipGift.txt"
        with open(os.path.join(personas_dir, custom_persona), "w", encoding="utf-8") as stream:
            stream.write("偏爱星空与银蓝色。")
        relationship_comm = comm_mod.Comm(os.path.join(tmp, "relationship_comm"), personas_dir)
        relationship_comm.set_cfg(persona=custom_persona)
        relationship_comm._love_set(rel=1, by="user")
        queued_gifts = []
        relationship_comm._queue_relationship_clothing = lambda actor_id: queued_gifts.append(actor_id) or True
        relationship_comm._room_sync()
        assert custom_persona in queued_gifts
        assert c.cfg.get("room_react_to_move") is False
        c.set_cfg(room_react_to_move=True)
        assert c.room_store.react_to_move is True
        c.set_cfg(room_react_to_move=False)
        assert c.room_store.react_to_move is False
        assert c.sync_doc().get("room_react_to_move") is False
        c.apply_doc({"room_react_to_move": True})
        assert c.room_store.react_to_move is True
        c.apply_doc({"room_react_to_move": False})
        assert c.room_store.react_to_move is False
        memory_before = c._state_of(c.pid).get("mem_live", "")
        c.room_store.add_room({"name": "记忆测试房", "theme": "测试", "ascii_map": ["┌─[门]─┐", "└─────┘"]})
        memory_after = c._state_of(c.pid).get("mem_live", "")
        assert "【房间地图】" in memory_after and memory_after != memory_before
        clothing_memory_pid = pid_of("Claudia.txt")
        clothing_package = {
            "name": "晨昏律动",
            "items": [{"id": "shirt", "name": "衬衫"}, {"id": "shoes", "name": "鞋子"}],
            "given_item_ids": [],
        }
        c._room_clothing_event("grant", "Claudia.txt", "test_clothing", clothing_package)
        clothing_memory = c._state_of(clothing_memory_pid)["mem_live"]
        assert "[系统赠衣:test_clothing]" in clothing_memory and "衬衫、鞋子" in clothing_memory
        clothing_package["given_item_ids"] = ["shirt"]
        c._room_clothing_event("update", "Claudia.txt", "test_clothing", clothing_package)
        clothing_memory = c._state_of(clothing_memory_pid)["mem_live"]
        assert "鞋子" in clothing_memory and "衬衫" not in clothing_memory
        c._room_clothing_event("give", "Claudia.txt", "test_clothing", clothing_package)
        assert "[系统赠衣:test_clothing]" not in c._state_of(clothing_memory_pid)["mem_live"]
        gift_store = RoomStore(os.path.join(tmp, "gift_memory"))
        gift_store.sync_personas([("Claudia.txt", "Claudia")])
        gift_store.on_clothing_event = c._room_clothing_event
        assert gift_store.grant_relationship_clothing("Claudia.txt")
        gifted = gift_store.clothing_packages["event_claudia_relationship"]
        clothing_memory = c._state_of(clothing_memory_pid)["mem_live"]
        assert "[系统赠衣:claudia_relationship]" in clothing_memory and "晨昏律动" in clothing_memory
        gift_store._note_event_clothing_given("Claudia.txt", [gifted["items"][0]["id"]])
        assert "[系统赠衣:claudia_relationship]" in c._state_of(clothing_memory_pid)["mem_live"]
        remaining_gift_ids = [item["id"] for item in gifted["items"][1:]]
        gift_store._note_event_clothing_given("Claudia.txt", remaining_gift_ids)
        assert gifted["event_sent"]
        assert "[系统赠衣:claudia_relationship]" not in c._state_of(clothing_memory_pid)["mem_live"]
        assert c.msg_total_for("Claudia.txt") >= 0
        assert int(c.cfg.get("room_npc_idle_min")) == 15
        # 不同房间时不向人设发送小屋动作相关内容、不提供 oit_room_action 工具声明并拒绝执行
        import ai_assist.ai_tools as _ai_tools
        assert not any(t["function"]["name"] == "oit_room_action" for t in _ai_tools.declarations("openai", room_action=False))
        assert any(t["function"]["name"] == "oit_room_action" for t in _ai_tools.declarations("openai", room_action=True))
        c.persona_status_kind = lambda _pid: "idle"      # 避开当前时段专注自动回房，专心测动作链路
        assert c.room_store.enter_room("user", "lounge", "我") == ""
        cur = c.persona_name()
        assert c.room_status_note() == ""
        assert "oit_room_action" not in c.interaction_note()
        # 切到同房间后恢复小屋状态与动作权限
        assert c.room_store.enter_room(cur, "lounge", cur) == ""
        note = c.room_status_note()
        assert "[OIT 小屋状态（手机聊天联动）]" in note and "oit_room_action" in note
        assert "oit_room_action" in c.interaction_note()
        assert c.room_store.enter_room("user", "my_home", "我") == ""
        res_act = c.execute_phone_room_action({
            "move_to": "lounge",
            "position": "椅子",
            "give_key_room": persona_room_id(c.persona_name()),
        })
        assert res_act["ok"] and res_act["current_room_id"] == "lounge" and res_act["position"] == "椅子"
        assert c.room_store.has_key("user", persona_room_id(c.persona_name())), "手机聊天中分钥匙应同步到共享 RoomStore"
        assert "hands" in res_act and "user_hands" in res_act, "手机工具结果应带回双方手部状态"

        # 手机聊天里也能对用户做与界面相同的手部动作 / 牵手（同房间同位置 + 熟络度达标）
        assert c.room_store.enter_room("user", "lounge", "我") == ""
        c.room_store.move_position("user", "椅子", "我")
        c.room_store.room_counts[cur] = 200
        res_hand = c.execute_phone_room_action({
            "move_to": "lounge",
            "position": "椅子",
            "hold_hand": "left",
            "actions": [{"hand": "right", "target": "user", "part": "肩膀", "text": "拍拍你的肩"}],
        })
        assert res_hand["ok"], res_hand
        assert c.room_store.hand_state(cur, "left") == "holding", res_hand
        assert c.room_store.hand_state("user", "left") == "held"
        assert c.room_store.hand_state(cur, "right") == "used"
        rel = c.execute_phone_room_action({"hold_hand": "release"})
        assert rel["ok"] and "松开" in "".join(rel["results"]), rel
        assert c.room_store.hand_state("user", "left") == "free"

        root = None
        try:
            called = []
            page = RoomPage(
                root, c, tmp,
                on_music=lambda: called.append("music"),
                on_coread=lambda: called.append("coread"),
            )
            assert not hasattr(page, "btn_lock"), "反锁房门已移入 [门] 菜单，不应占顶栏按钮"
            assert page._use_webview
            from pages.room_web import _ROOM_HTML
            assert 'name="vol" value="normal" checked disabled' in _ROOM_HTML
            assert 'name="vol" value="whisper" disabled' in _ROOM_HTML
            assert 'name="vol" value="shout" disabled' in _ROOM_HTML
            assert "rad.disabled = !hasDraftSpeech;" in _ROOM_HTML, "网页音量选项应跟随发言内容启用"
            assert 'document.getElementById("entry").addEventListener("input", updateVolumeAvailability);' in _ROOM_HTML
            assert "text: actionTextFields.gaze.input.value.trim()" in _ROOM_HTML
            assert "text: actionTextFields.left.input.value.trim()" in _ROOM_HTML
            assert "text: actionTextFields.right.input.value.trim()" in _ROOM_HTML
            assert "text: actionTextFields[side].input.value.trim()" in _ROOM_HTML
            assert "openSelfClothingModal" in _ROOM_HTML
            assert 'type: "wardrobe_modifier"' in _ROOM_HTML
            unchanged_volume = page._handle_web_action({
                "type": "set_volume", "volume": "shout", "draft_text": "  "
            })
            assert unchanged_volume["state"]["volume"] == "normal", "没有发言内容时服务端应忽略音量变更"
            st_web = page._build_web_state()
            assert set(st_web["hands"]) == {"left", "right"} and "label" in st_web["hands"]["left"]
            assert all(o["anchor"] == st_web["world"]["actors"][o["id"]]["map_anchor"]
                       for o in st_web["occupants"])
            assert "偷听" in st_web["vol_hint"]
            assert isinstance(st_web.get("doors"), list)
            assert st_web["clear_logs_label"] and st_web["clear_logs_confirm"]
            if page._use_webview:
                assert "populateMenuContainer" in _ROOM_HTML and "openSubmenus" in _ROOM_HTML
                assert 'type: "knock_door"' in _ROOM_HTML and 'type: "set_listening_door"' in _ROOM_HTML
                assert 'type: "set_speaking_door"' in _ROOM_HTML and "门锁与房间管理" in _ROOM_HTML
            # RoomPage 选门偷听、敲门、对着门说话与反锁屏蔽触发校验
            queued_overhear = []
            orig_queue = page._queue_actor_replies
            page._queue_actor_replies = lambda reqs: queued_overhear.extend(reqs)
            try:
                page.store.enter_room("user", "my_home", "我", force=True)
                page.store.move_position("user", "书桌", "我")
                page.store.enter_room("Claudia.txt", "lounge", "Claudia", force=True)
                page.store.enter_room("Gemina.txt", "lounge", "Gemina", force=True)
                page.store.move_position("Gemina.txt", "门边", "Gemina")
                # 仅 Claudia 选定偷听 my_home；Gemina 虽在门边但未选门，不触发 overhear
                assert page.store.set_listening_door("Claudia.txt", "my_home", "Claudia") == ""
                assert page.store.set_room_lock("my_home", "user", True, "我") == ""
                page._var_volume.set("normal")
                page._send_text("一二三四五六七八九十")
                c_ov = [item for item in queued_overhear if item[1] == "Claudia.txt" and item[2] == "overhear"]
                assert len(c_ov) == 1, f"选定偷听该门的 NPC 应触发 overhear: {queued_overhear}"
                assert c_ov[0][3].count("□") == 6, f"反锁门内传给偷听 NPC 的提示词也必须屏蔽 60%: {c_ov[0][3]!r}"
                assert all(item[1] != "Gemina.txt" for item in queued_overhear), \
                    "未选定偷听该门的 NPC 不应触发 overhear"
                assert page.store.set_room_lock("my_home", "user", False, "我") == ""
                queued_overhear.clear()
                page._var_volume.set("whisper")
                page._send_text("轻声嘀咕一句")
                assert not queued_overhear, f"轻语不应触发相连房间门边的 overhear: {queued_overhear}"
                # 网页敲门与对着门正常音量说话
                page._var_volume.set("normal")
                knock_res = page._handle_web_action({"type": "knock_door", "target_room_id": "lounge"})
                assert knock_res["ok"] and knock_res["state"]["speaking_door"]["room_id"] == "lounge"
                assert any(item[2] == "knock" for item in queued_overhear), f"敲门应触发门内 NPC: {queued_overhear}"
                queued_overhear.clear()
                page._send_text("我敲门了，能听见吗")
                assert any(item[2] == "door_speech" for item in queued_overhear), \
                    f"敲门后正常音量说话应触发门内 NPC: {queued_overhear}"
                ls_res = page._handle_web_action({"type": "set_listening_door", "target_room_id": "lounge"})
                assert ls_res["ok"] and ls_res["state"]["listening_door"]["room_id"] == "lounge"
                assert page._handle_web_action({"type": "set_listening_door", "target_room_id": ""})["state"]["listening_door"] is None
                assert page._handle_web_action({"type": "set_speaking_door", "target_room_id": ""})["state"]["speaking_door"] is None
            finally:
                page._queue_actor_replies = orig_queue
            assert st_web["wardrobe"]["labels"]["modifier_title"]
            modifier_result = page._handle_web_action({
                "type": "wardrobe_modifier", "target_id": "user",
                "item_id": "claudia_white_blouse", "operation": "add", "modifier": "领口微皱", "hand": "right",
            })
            assert modifier_result["ok"]
            assert "领口微皱" in next(item for item in page.store.outfit_of("user")["body"]
                                      if item["id"] == "claudia_white_blouse")["modifiers"]
            page._handle_web_action({
                "type": "wardrobe_modifier", "target_id": "user",
                "item_id": "claudia_white_blouse", "operation": "clear", "hand": "right",
            })

            assert 'class="occ-bar room-occupants"' in _ROOM_HTML
            assert "openSelfClothingModal" in _ROOM_HTML

            turn_ids = [aid for aid in page.store.occupants if aid != "user"][:2]
            test_turn_ids = []
            while len(turn_ids) < 2:
                test_id = f"TurnQueueTest{len(test_turn_ids) + 1}.txt"
                test_turn_ids.append(test_id)
                turn_ids.append(test_id)
                page.store.occupants[test_id] = page.store.current_room_id()
            started = []
            original_start = page._start_actor_reply
            original_shuffle = random.shuffle

            def fake_start(room_id, actor_id, trigger_reason="user", heard=""):
                assert page._active_actor_id is None, "同一时刻只能有一个角色开始行动"
                page._active_actor_id = actor_id
                page._active_actor_generation = page._room_log_generation
                page._busy_actors.add(actor_id)
                page._actor_request_generation[actor_id] = page._active_actor_generation
                started.append(actor_id)
                return True

            try:
                page._start_actor_reply = fake_start
                random.shuffle = lambda items: items.reverse()
                current_room = page.store.current_room_id()
                requests = [(current_room, aid, "user", "") for aid in turn_ids]
                requests.append((current_room, turn_ids[0], "observe", ""))
                page._queue_actor_replies(requests)
                assert started == [turn_ids[1]] and len(page._actor_reply_queue) == 1
                assert page.comm.room_action_busy
                first_actor = page._active_actor_id
                first_generation = page._active_actor_generation
                page._finish_actor_reply(current_room, first_actor, None, "test",
                                         generation=first_generation)
                assert started == [turn_ids[1], turn_ids[0]], "等待角色应按队列顺序接续行动"
                second_actor = page._active_actor_id
                second_generation = page._active_actor_generation
                page._finish_actor_reply(current_room, second_actor, None, "test",
                                         generation=second_generation)
                assert page._active_actor_id is None and not page._actor_reply_queue
                assert not page.comm.room_action_busy
            finally:
                page._start_actor_reply = original_start
                random.shuffle = original_shuffle
                for test_id in test_turn_ids:
                    page.store.occupants.pop(test_id, None)

            page._room_log_generation = 1
            page._busy_actors.add("Claudia.txt")
            page._actor_request_generation["Claudia.txt"] = 1
            page._finish_actor_reply(page.store.occupants["Claudia.txt"], "Claudia.txt", {}, "",
                                     generation=0)
            assert "Claudia.txt" in page._busy_actors, "过期回复不能解除新一轮的忙碌状态"
            page._busy_actors.clear()
            page._actor_request_generation.clear()
            assert isinstance(st_web["pending_actions"], list)
            assert all("hands" in o for o in st_web["occupants"]), "网页状态里每个在场实体都要带双手状态"
            piano_hs = next(h for h in page._hotspots if h["action"] == "piano")
            book_hs = next(h for h in page._hotspots if h["action"] == "bookshelf")
            assert piano_hs and book_hs
            assert page._handle_web_action({"type": "open_music"})["ok"]
            deadline = _time.monotonic() + 1.0
            while len(called) < 1 and _time.monotonic() < deadline:
                _time.sleep(0.01)
            assert page._handle_web_action({"type": "open_coread"})["ok"]
            deadline = _time.monotonic() + 1.0
            while len(called) < 2 and _time.monotonic() < deadline:
                _time.sleep(0.01)
            assert called == ["music", "coread"], called

            # 9. WebView2 本地服务状态接口与动作闭环验证（含 token 鉴权）
            if page._use_webview and page._web_server is not None:
                import urllib.error
                import urllib.request

                url = page._web_server.start()
                base = url.split("?")[0]
                tok = page._web_server.token
                # 无 token 应 403
                try:
                    urllib.request.urlopen(base + "api/state", timeout=3)
                    raise AssertionError("缺少 token 应拒绝访问")
                except urllib.error.HTTPError as e:
                    assert e.code == 403

                # 后台线程请求 /api/state 和 /api/action，同时主线程泵 Tk 事件循环
                import threading
                res_box = {}

                def client_work():
                    try:
                        with urllib.request.urlopen(f"{base}api/state?token={tok}", timeout=3) as r:
                            res_box["state"] = json.loads(r.read().decode("utf-8"))
                        req = urllib.request.Request(
                            f"{base}api/action?token={tok}",
                            data=json.dumps({
                                "type": "set_volume", "volume": "whisper", "draft_text": "我想轻声说"
                            }).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(req, timeout=3) as r:
                            res_box["action"] = json.loads(r.read().decode("utf-8"))
                    except Exception as exc:
                        res_box["err"] = exc

                t = threading.Thread(target=client_work, daemon=True)
                t.start()
                for _ in range(100):
                    if not t.is_alive():
                        break
                    _time.sleep(0.02)
                t.join(timeout=2)
                assert "err" not in res_box, f"WebView2 服务请求失败: {res_box.get('err')}"
                assert res_box["state"]["ok"] and res_box["state"]["state"]["map_text"]
                assert res_box["action"]["ok"] and res_box["action"]["state"]["volume"] == "whisper"

                page.store.append_log(page.store.current_room_id(), "user", "我", ["all"], "say", "待清空")
                cleared = page._handle_web_action({"type": "clear_room_logs"})
                assert cleared["ok"] and not page.store.logs and cleared["state"]["logs"] == []
        finally:
            page.destroy()

        # 10. normalize_room 不可被衣柜配装预设名覆盖，且已损坏的内置房间名在加载/同步时自愈
        import copy
        with tempfile.TemporaryDirectory() as heal_dir:
            heal_store = RoomStore(heal_dir)
            heal_store.sync_personas([("Claudia.txt", "Claudia")])
            claudia_rid = persona_room_id("Claudia.txt")
            claudia_room = copy.deepcopy(heal_store.rooms[claudia_rid])
            assert claudia_room["name"] == "Claudia 的房间", f"期望 Claudia 房间名保持不变，实际为 {claudia_room['name']!r}"
            outfits_map = (claudia_room.get("wardrobe") or {}).get("outfits") or {}
            assert any(e.get("name") == "晨曦序曲" for e in outfits_map.get("Claudia.txt", []))
            normalized = normalize_room(claudia_room)
            assert normalized["name"] == "Claudia 的房间", f"normalize_room 被配装预设名覆盖: {normalized['name']!r}"

            heal_store.save()
            reloaded = RoomStore(heal_dir)
            assert reloaded.rooms[claudia_rid]["name"] == "Claudia 的房间"

            # 模拟旧版已被污染的存档：home_Claudia_txt 和 my_home 的 name 被写成了各自衣柜里的配装名
            with open(reloaded.path, "r", encoding="utf-8") as f:
                corrupted = json.load(f)
            corrupted["rooms"][claudia_rid]["name"] = "晨曦序曲"
            corrupted["rooms"]["my_home"].setdefault("wardrobe", {})["outfits"] = {
                "user": [{"id": "user_preset", "name": "深夜居家", "outfit": {}}]
            }
            corrupted["rooms"]["my_home"]["name"] = "深夜居家"
            with open(reloaded.path, "w", encoding="utf-8") as f:
                json.dump(corrupted, f, ensure_ascii=False, indent=2)

            healed = RoomStore(heal_dir)
            assert healed.rooms["my_home"]["name"] == "我的房间", (
                f"my_home 未自愈: {healed.rooms['my_home']['name']!r}"
            )
            healed.sync_personas([("Claudia.txt", "Claudia")])
            assert healed.rooms[claudia_rid]["name"] == "Claudia 的房间", (
                f"home_Claudia_txt 未自愈: {healed.rooms[claudia_rid]['name']!r}"
            )
            with open(healed.path, "r", encoding="utf-8") as f:
                persisted = json.load(f)
            assert persisted["rooms"]["my_home"]["name"] == "我的房间"
            assert persisted["rooms"][claudia_rid]["name"] == "Claudia 的房间"

        # 11. 高优先级修复回归验证
        with tempfile.TemporaryDirectory() as fix_dir:
            s = RoomStore(fix_dir)
            s.sync_personas([("Claudia.txt", "Claudia"), ("Gemina.txt", "Gemina")])
            c_rid = persona_room_id("Claudia.txt")
            g_rid = persona_room_id("Gemina.txt")

            # 11a. 多门房间部分上锁时调用 set_room_lock(locked=False) 必须真正解锁
            assert s.enter_room("user", "lounge") == ""
            assert s.set_room_lock("lounge", "user", True, door_to="my_home") == ""
            assert s.door_between("lounge", "my_home")["locked"] is True
            assert s.door_between("lounge", c_rid)["locked"] is False
            assert s.set_room_lock("lounge", "user", False) == ""
            assert s.door_between("lounge", "my_home")["locked"] is False

            # 11b. 最后一个住户离开（enter_room / leave_room）时，自动解开该房所有由里侧反锁的门
            assert s.set_room_lock("lounge", "user", True) == ""
            assert s.door_between("lounge", "my_home")["locked"] is True
            assert s.door_between("lounge", c_rid)["locked"] is True
            assert s.enter_room("user", "my_home") == ""
            assert not s.occupants_in("lounge")
            assert s.door_between("lounge", "my_home")["locked"] is False
            assert s.door_between("lounge", c_rid)["locked"] is False

            assert s.enter_room("Claudia.txt", "lounge", force=True) == ""
            assert s.set_room_lock("lounge", "Claudia.txt", True) == ""
            assert s.leave_room("Claudia.txt") is True
            assert s.door_between("lounge", "my_home")["locked"] is False
            assert s.door_between("lounge", c_rid)["locked"] is False

            # 11c. walk_to 正常跨房移动时必须携带 bring_ids
            assert s.enter_room("Claudia.txt", "my_home", force=True) == ""
            assert s.grant_key(g_rid, "Gemina.txt", "user") == ""
            assert s.grant_key(g_rid, "Gemina.txt", "Claudia.txt") == ""
            s.set_following("Claudia.txt", "user")
            assert s.walk_to("user", g_rid, bring_ids=["Claudia.txt"]) == ""
            assert s.occupants.get("user") == g_rid
            assert s.occupants.get("Claudia.txt") == g_rid

            # 11d. sync_personas 删除人设房间时不得把 user 从 occupants 中删掉
            assert s.sync_personas([("Claudia.txt", "Claudia")]) is True
            assert g_rid not in s.rooms
            assert s.occupants.get("user") in s.rooms
            assert s.occupants.get("Claudia.txt") in s.rooms

            # 11e. 多线程并发 save() 不撞 .tmp 文件
            save_errs = []
            def _save_worker():
                try:
                    for _ in range(10):
                        s.save()
                except Exception as exc:
                    save_errs.append(exc)
            threads = [threading.Thread(target=_save_worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            assert not save_errs, f"并发 save 失败: {save_errs}"

        # 11f. room_page / room_web 静态回归检查
        import pages.room_page as rp_mod
        import pages.room_web as rw_mod
        assert hasattr(rp_mod, "time"), "room_page 缺少 import time"
        rp_src = open(rp_mod.__file__, "r", encoding="utf-8").read()
        assert "toast.ok(" not in rp_src, "room_page 仍调用不存在的 toast.ok"
        assert "persona_system(self.comm.personas, actor_id, False, related=" not in rp_src
        rw_src = open(rw_mod.__file__, "r", encoding="utf-8").read()
        assert 'openModal("三层储物柜", root,' not in rw_src
        assert 'openModal("书桌上的物件", root,' not in rw_src
        assert "summaryEl.innerHTML =" not in rw_src
        # 像素字体路由: 缺 import os 或不支持 cache= 都会被 except 吞掉变成永远 404
        import config as _cfg
        import urllib.parse as _urlp
        import urllib.request as _urlr
        font = _cfg.unifont_path()
        if font and os.path.isfile(font):
            _srv = rw_mod.RoomWebServer(lambda: {"ok": True, "room": {}}, lambda _body: {"ok": True})
            try:
                _url = _srv.start()
                _base = _url.split("/?", 1)[0]
                _font_url = f"{_base}/fonts/unifont.ttf?token={_urlp.quote(_srv.token)}"
                with _urlr.urlopen(_font_url, timeout=10) as _r:
                    assert _r.status == 200 and _r.headers.get("Cache-Control") == "public, max-age=86400", _r.headers
                    assert _r.read(4), "字体内容为空"
            finally:
                _srv.stop()

        # 12. 中低优先级修复回归验证
        with tempfile.TemporaryDirectory() as ml_dir:
            ms = RoomStore(ml_dir)
            ms.sync_personas([("Claudia.txt", "Claudia")])
            c_rid = persona_room_id("Claudia.txt")

            # 12a. renovate_room 保留 cabinet、desk_items 与 wardrobe outfits
            ms.place_desk_item("my_home", title="梦境便签", content="别忘了看星星", sender="Claudia")
            ms.cabinet_add_item("my_home", "top", title="旧信", content="保留测试", sender="Claudia")
            ms.rooms["my_home"].setdefault("wardrobe", {})["outfits"] = {
                "user": [{"id": "p1", "name": "保留配装", "outfit": {}}]
            }
            ms.renovate_room("my_home", {
                "name": "我的房间", "theme": "翻修测试", "ambience": "新氛围",
                "ascii_map": ms.rooms["my_home"]["ascii_map"],
                "facilities": ms.rooms["my_home"]["facilities"],
                "wardrobe_supplied": True,
                "wardrobe": {"enabled": True, "items": list(ms.rooms["my_home"]["wardrobe"]["items"])},
            }, allow_wardrobe_changes=True)
            assert any(d.get("title") == "梦境便签" for d in ms.rooms["my_home"].get("desk_items", []))
            assert any(c.get("title") == "旧信" for c in ms.rooms["my_home"]["cabinet"]["layers"]["top"])
            assert ms.rooms["my_home"]["wardrobe"]["outfits"]["user"][0]["name"] == "保留配装"

            # 12b. remove 校验失败时不得原地修改 outfits
            before_lower = [x["id"] for x in ms.outfit_of("user")["lower_body"]]
            # 把下半身仅剩一件遮盖衣物时尝试脱下
            for item_id in list(before_lower):
                if len(ms.outfit_of("user")["lower_body"]) > 1:
                    ms.reset_turn_hands("user", save=False)
                    ms.change_clothing("my_home", "user", "user", item_id, "remove", "right")
            snap_lower = [x["id"] for x in ms.outfit_of("user")["lower_body"]]
            assert len(snap_lower) == 1
            ms.reset_turn_hands("user", save=False)
            err = ms.change_clothing("my_home", "user", "user", snap_lower[0], "remove", "right")
            assert err, "脱去最后一件下半身遮盖衣物应报错"
            assert [x["id"] for x in ms.outfit_of("user")["lower_body"]] == snap_lower

            # 12c. user_display_logs 不泄露他人的 private_sys 为假轻语
            ms.enter_room("Claudia.txt", "my_home", force=True)
            ms.append_log("my_home", "sys", "系统", ["Claudia.txt"], "private_sys", "仅 Claudia 可见的私密系统消息")
            disp = ms.user_display_logs("my_home", {"user": "我", "Claudia.txt": "Claudia"}, limit=50)
            assert not any(d.get("kind") == "private_hint" and d.get("sender") == "sys" for d in disp)

            # 12d. _annoy_quiet_ones 日志应排在触发它的喊话之后
            ms.activities["Claudia.txt"] = {"label": "看书", "until": int(_time.time() * 1000) + 600_000, "room_id": "my_home"}
            ms.append_log("my_home", "user", "我", ["all"], "say", "大喊测试！", volume="shout")
            shout_idx = next(i for i, e in enumerate(ms.logs) if e.get("text") == "大喊测试！")
            annoy_idx = next((i for i, e in enumerate(ms.logs) if "皱起眉" in (e.get("text") or "")), -1)
            assert annoy_idx > shout_idx, f"被打扰日志不应排在喊话前: shout={shout_idx}, annoy={annoy_idx}"

            # 12e. delete_room 清理 placed_items 并剪除孤岛房间
            r1 = ms.add_room({"id": "custom_a", "name": "房间A", "theme": "A", "ascii_map": ["+----+", "|    |", "+----+"], "facilities": []},
                             creator_id="user", is_public=True, attach_to="lounge")
            r2 = ms.add_room({"id": "custom_b", "name": "房间B", "theme": "B", "ascii_map": ["+----+", "|    |", "+----+"], "facilities": []},
                             creator_id="user", is_public=True, attach_to=r1["id"])
            ms.place_room_item(r1["id"], "房间中央", "note", {"id": "n1", "name": "纸条"})
            assert ms.delete_room(r1["id"], "user") is True
            assert r1["id"] not in ms.placed_items
            assert r2["id"] not in ms.rooms

            # 12f. 自定义人设默认配装包含胸罩 + 上衣（不止 1 件）
            from comm.comm_wardrobe import default_items as _def_items, default_outfit as _def_outfit
            custom_cat = {it["id"]: it for it in _def_items("CustomHero.txt")}
            custom_out = _def_outfit("CustomHero.txt", custom_cat)
            assert len(custom_out["body"]) >= 2, f"自定义人设默认上装不应只有胸罩: {custom_out['body']}"

            # 12g. _map_corner_hints 宽字符边框右上/右下不退化为边界空位
            from comm.comm_room import _map_corner_hints
            hints = _map_corner_hints("┌──────────┐\n│          │\n└──────────┘")
            assert "边界空位" not in hints, f"角落提示异常: {hints}"

            # 12h. 禁止发送主动消息不会导致人设和其卧室在小屋中消失（Assistant 仍被排除）
            from comm import Comm as _Comm
            from comm.comm_persona import room_personas as _room_personas, pid_of as _pid_of
            with tempfile.TemporaryDirectory() as mp_dir:
                for fn in ("Claudia.txt", "Gemina.txt", "Assistant.txt"):
                    with open(os.path.join(mp_dir, fn), "w", encoding="utf-8") as f:
                        f.write(fn)
                muted_list = [_pid_of("Claudia.txt")]
                rp = _room_personas(mp_dir, muted_list)
                assert "Claudia.txt" in rp and "Gemina.txt" in rp, f"禁止主动消息不应排除小屋人设: {rp}"
                assert "Assistant.txt" not in rp, f"Assistant 仍应被排除: {rp}"
                comm_mp = _Comm(mp_dir, mp_dir)
                comm_mp.set_muted(True, _pid_of("Claudia.txt"))
                comm_mp._room_sync()
                assert "Claudia.txt" in comm_mp.room_store.occupants, "禁止主动消息后人设仍应在小屋中"
                assert persona_room_id("Claudia.txt") in comm_mp.room_store.rooms, "禁止主动消息后卧室仍应在小屋中"

            # 12i. 小屋群聊优化 1-5：点名不截断与分层排序、插话清队列、NPC 接茬、Prompt 按需裁剪与防复读、跨房不空烧 API
            with tempfile.TemporaryDirectory() as g_dir:
                gs = RoomStore(g_dir)
                gs.sync_personas([("A.txt", "Alpha"), ("B.txt", "Beta"), ("C.txt", "Gamma")])
                lounge = "lounge"
                gs.enter_room("user", lounge, "我", force=True)
                for aid in ("A.txt", "B.txt", "C.txt"):
                    gs.enter_room(aid, lounge, aid, force=True)
                # Prompt 裁剪 + 防复读 + chain 分支
                sys_grp, msgs_trim = build_actor_turn_prompt(
                    "你是 Alpha。", gs, gs.rooms[lounge], "A.txt", "Alpha",
                    {"user": "我", "A.txt": "Alpha", "B.txt": "Beta", "C.txt": "Gamma"},
                    [{"sender": "user", "sender_name": "我", "kind": "say", "volume": "normal", "text": "今天天气真好"}],
                    trigger_reason="chain",
                )
                assert "不要复读" in sys_grp, "群聊 static guide 应包含防复读提示"
                assert "另一位成员刚才提到了你" in msgs_trim[0]["content"], "chain 触发分支应生效"
                assert "查看明细" in msgs_trim[0]["content"] or "无可用衣柜" in msgs_trim[0]["content"], "非换装场景应裁剪衣柜明细"
                _, msgs_full = build_actor_turn_prompt(
                    "你是 Alpha。", gs, gs.rooms[lounge], "A.txt", "Alpha",
                    {"user": "我", "A.txt": "Alpha", "B.txt": "Beta", "C.txt": "Gamma"},
                    [{"sender": "user", "sender_name": "我", "kind": "say", "volume": "normal", "text": "去衣柜看看换装"}],
                )
                assert "查看明细" not in msgs_full[0]["content"], "换装语境应展开衣柜明细"
                # 跨房不空烧 API
                g_room = persona_room_id("B.txt")
                gs.enter_room("B.txt", g_room, "Beta", force=True)
                gs.enter_room("A.txt", g_room, "Alpha", force=True)
                gs.enter_room("C.txt", g_room, "Gamma", force=True)
                gs.raise_attention("B.txt", 1.0)
                far_plan = auto_step_plan(
                    gs, lounge, set(), True, 100, rng=random.Random(1),
                    include_other_rooms=True, always_model=True, other_room_model=False,
                )
                assert far_plan is not None and far_plan[0] == "system", f"他房角色在 other_room_model=False 时应走 system: {far_plan}"
                gs.enter_room("B.txt", lounge, "Beta", force=True)
                gs.raise_attention("B.txt", 1.0)
                near_plan = auto_step_plan(
                    gs, lounge, set(), True, 100, rng=random.Random(1),
                    include_other_rooms=True, always_model=True, other_room_model=False,
                )
                assert near_plan is not None and near_plan == ("model", "B.txt", lounge), f"当前房间角色应走 model: {near_plan}"

            # 测试 RoomPage 点名优先不截断、插话清队列、NPC 接茬深度限制
            gpage = page
            orig_queue_fn = gpage._queue_actor_replies
            orig_start_fn = gpage._start_actor_reply
            orig_shuffle_fn = random.shuffle
            try:
                gpage.store.enter_room("user", gpage.store.current_room_id(), "我", force=True)
                cur_r = gpage.store.current_room_id()
                for extra_id in ("Extra1.txt", "Extra2.txt", "Extra3.txt"):
                    gpage.store.occupants[extra_id] = cur_r
                    gpage.store.positions[extra_id] = gpage.store.position_of("user")
                gpage.store.name_map.update({"Extra1.txt": "ExtraOne", "Extra2.txt": "ExtraTwo", "Extra3.txt": "ExtraThree"})
                orig_pnames = gpage._persona_names
                gpage._persona_names = lambda: {
                    **orig_pnames(), "Extra1.txt": "ExtraOne", "Extra2.txt": "ExtraTwo", "Extra3.txt": "ExtraThree"
                }
                captured_reqs = []
                gpage._queue_actor_replies = lambda reqs: captured_reqs.extend(reqs)
                gpage._actor_reply_queue = [(cur_r, "Extra1.txt", "auto", "")]
                gpage._queued_actor_ids = {"Extra1.txt"}
                gpage._send_text("叫一下 ExtraOne ExtraTwo ExtraThree")
                assert not gpage._actor_reply_queue, "用户插话应清空未开始的旧排队项"
                direct_ids = [r[1] for r in captured_reqs if r[2] == "direct"]
                assert set(direct_ids) == {"Extra1.txt", "Extra2.txt", "Extra3.txt"}, f"被点名目标绝不能被截断: {captured_reqs}"

                # 分层排序：direct 必须排在 user / observe 之前
                gpage._queue_actor_replies = orig_queue_fn
                gpage._start_actor_reply = lambda *a, **kw: False
                gpage._active_actor_id = None
                gpage._busy_actors.clear()
                gpage._queued_actor_ids.clear()
                gpage._actor_reply_queue.clear()
                queued_order = []
                def rec_start(rid, aid, reason="user", heard=""):
                    queued_order.append((aid, reason))
                    gpage._active_actor_id = aid
                    return True
                gpage._start_actor_reply = rec_start
                random.shuffle = lambda items: items.reverse()
                gpage._queue_actor_replies([
                    (cur_r, "Extra1.txt", "observe", ""),
                    (cur_r, "Extra2.txt", "user", ""),
                    (cur_r, "Extra3.txt", "direct", ""),
                ])
                assert queued_order == [("Extra3.txt", "direct")], f"direct 应最先开始: {queued_order}"
                assert [x[2] for x in gpage._actor_reply_queue] == ["user", "observe"], gpage._actor_reply_queue

                # NPC 接茬：depth=0 触发 Extra2 chain，depth=_MAX_CHAIN_DEPTH 不再继续触发
                orig_destroyed = gpage._destroyed
                orig_refresh = gpage.refresh
                gpage._destroyed = False
                gpage.refresh = lambda: None
                gpage._active_actor_id = None
                gpage._busy_actors.clear()
                gpage._queued_actor_ids.clear()
                gpage._actor_reply_queue.clear()
                gpage._chain_cooldown.clear()
                queued_chain = []
                gpage._queue_actor_replies = lambda reqs: queued_chain.extend(reqs)
                gpage._start_actor_reply = lambda *a, **kw: False
                gpage._finish_actor_reply(
                    cur_r, "Extra1.txt",
                    {"silent": False, "volume": "normal", "speech": "ExtraTwo 你觉得呢", "action": "", "actions": []},
                    "", generation=gpage._room_log_generation, chain_depth=0,
                )
                assert any(r[1] == "Extra2.txt" and r[2] == "chain" for r in queued_chain), f"同房点名应触发 chain 接茬: {queued_chain}"
                queued_chain.clear()
                gpage._chain_cooldown.clear()
                gpage._finish_actor_reply(
                    cur_r, "Extra1.txt",
                    {"silent": False, "volume": "normal", "speech": "ExtraThree 你觉得呢", "action": "", "actions": []},
                    "", generation=gpage._room_log_generation, chain_depth=gpage._MAX_CHAIN_DEPTH,
                )
                assert not queued_chain, f"达到最大接力深度后不应再触发 chain: {queued_chain}"
            finally:
                gpage._destroyed = orig_destroyed
                gpage.refresh = orig_refresh
                gpage._queue_actor_replies = orig_queue_fn
                gpage._start_actor_reply = orig_start_fn
                random.shuffle = orig_shuffle_fn
                gpage._persona_names = orig_pnames
                for extra_id in ("Extra1.txt", "Extra2.txt", "Extra3.txt"):
                    gpage.store.occupants.pop(extra_id, None)
                    gpage.store.positions.pop(extra_id, None)
                    gpage.store.name_map.pop(extra_id, None)
                gpage._active_actor_id = None
                gpage._busy_actors.clear()
                gpage._queued_actor_ids.clear()
                gpage._actor_reply_queue.clear()

        # 13. 空间布局契约、派生回退、AI layout 校验与纯矢量场景路由
        with tempfile.TemporaryDirectory() as sp_dir:
            from comm.comm_room import derive_room_layout, normalize_layout
            sp_store = RoomStore(sp_dir)
            sp_store.sync_personas([("Gemina.txt", "Gemina")])
            for check_rid in ("my_home", "lounge", persona_room_id("Gemina.txt")):
                rm = sp_store.rooms[check_rid]
                lay = rm.get("layout")
                assert isinstance(lay, dict) and lay.get("version") == 1 and lay.get("items"), f"{check_rid} 缺少 layout"
                toks = {f["token"] for f in rm["facilities"]}
                lay_toks = {it["token"] for it in lay["items"]}
                assert toks <= lay_toks, f"{check_rid} 布局漏掉设施: {toks - lay_toks}"
                for it in lay["items"]:
                    assert 0.0 <= it["x"] <= 1.0 and 0.0 <= it["y"] <= 1.0, f"坐标越界: {it}"
                    assert 0.04 <= it["w"] <= 0.55 and 0.04 <= it["h"] <= 0.48, f"尺寸越界: {it}"

            # 自定义 AI 房间：无 layout 自动派生；非法 layout 回退；合法 layout 透传
            gen_plain = parse_generated_room(
                '{"name":"星象台","ascii_map":["┌───[天窗]───┐","│ [望远镜] [书桌] │","└────[门]────┘"]}',
                "天文",
            )
            assert gen_plain and gen_plain.get("layout_supplied") is False
            assert len(gen_plain["layout"]["items"]) >= 4

            gen_bad = parse_generated_room(
                '{"name":"乱码房","ascii_map":["┌──[书桌]──┐","└──[门]──┘"],"layout":{"items":[{"token":"[不存在]","x":99,"y":-5}]}}',
                "测试",
            )
            assert gen_bad and gen_bad["layout"]["items"]
            assert all(0.0 <= it["x"] <= 1.0 and 0.0 <= it["y"] <= 1.0 for it in gen_bad["layout"]["items"])

            gen_good = parse_generated_room(
                json.dumps({
                    "name": "琴房",
                    "ascii_map": ["┌──[窗户]──┐", "│ [钢琴] [椅子] │", "└──[门]──┘"],
                    "layout": {
                        "floor_tone": "slate",
                        "items": [
                            {"token": "[窗户]", "kind": "window", "x": 0.5, "y": 0.0, "w": 0.3, "h": 0.06, "wall": "north"},
                            {"token": "[钢琴]", "kind": "piano", "x": 0.68, "y": 0.42, "w": 0.24, "h": 0.14, "wall": ""},
                            {"token": "[椅子]", "kind": "chair", "x": 0.68, "y": 0.62, "w": 0.11, "h": 0.10, "wall": ""},
                            {"token": "[门]", "kind": "door", "x": 0.0, "y": 0.80, "w": 0.06, "h": 0.18, "wall": "west"},
                        ],
                    },
                }, ensure_ascii=False),
                "音乐",
            )
            assert gen_good and gen_good.get("layout_supplied") is True
            assert gen_good["layout"]["floor_tone"] == "slate"
            piano_it = next(it for it in gen_good["layout"]["items"] if it["token"] == "[钢琴]")
            assert piano_it["kind"] == "piano" and abs(piano_it["x"] - 0.68) < 0.05

            # renovate_room 未提供 layout 时按新 ascii_map 重算，不残留旧坐标
            added = sp_store.add_room(gen_good, creator_id="user", is_public=True)
            sp_store.cabinet_add_item(added["id"], "top", title="乐谱", content="保留") if added["cabinet"]["enabled"] else None
            renov = sp_store.renovate_room(added["id"], {
                "name": "琴房新",
                "ascii_map": ["┌──────────┐", "│ [钢琴]     │", "│     [书架] │", "└───[门]───┘"],
                "layout_supplied": False,
            })
            assert any(it["token"] == "[书架]" for it in renov["layout"]["items"])
            new_piano = next(it for it in renov["layout"]["items"] if it["token"] == "[钢琴]")
            assert new_piano["x"] < 0.45, f"未提供 layout 装修时应按新地图重算位置，实际: {new_piano}"

            # 静态前端契约 + RoomWebServer 资源路由鉴权与离线无外链
            import pages.room_scene as rs_mod
            import pages.room_web as rw_mod
            import urllib.error as _urle
            import urllib.parse as _urlp2
            import urllib.request as _urlr2
            js_no_ns = rs_mod.SCENE_JS.replace("http://www.w3.org/2000/svg", "")
            assert "http://" not in js_no_ns and "https://" not in js_no_ns
            assert "http://" not in rs_mod.SCENE_CSS and "https://" not in rs_mod.SCENE_CSS
            assert "sceneStage" in rw_mod._ROOM_HTML and "btnViewMode" in rw_mod._ROOM_HTML
            assert 'id="mapBox"' not in rw_mod._ROOM_HTML and "查看字符拓扑" not in rw_mod._ROOM_HTML
            _rsrv = rw_mod.RoomWebServer(lambda: {"ok": True, "room": {}}, lambda _b: {"ok": True})
            try:
                _rurl = _rsrv.start()
                _rbase = _rurl.split("/?", 1)[0]
                for apath, ctype in (("/assets/room_scene.css", "text/css"), ("/assets/room_scene.js", "application/javascript"),
                                     ("/assets/room_art.png", "image/png"), ("/assets/room_bodies.png", "image/png"),
                                     ("/assets/room_user.png", "image/png"), ("/assets/room_rest.png", "image/png"),
                                     ("/assets/room_relax.png", "image/png"), ("/assets/room_keys.png", "image/png")):
                    with _urlr2.urlopen(f"{_rbase}{apath}?token={_urlp2.quote(_rsrv.token)}", timeout=10) as resp:
                        assert resp.status == 200 and ctype in (resp.headers.get("Content-Type") or "")
                        resource = resp.read()
                        assert len(resource) > 500
                        if ctype=='image/png':
                            import struct
                            assert resource.startswith(b'\x89PNG\r\n\x1a\n')
                            size = {'/assets/room_art.png':(416,139),'/assets/room_rest.png':(768,1152),
                                    '/assets/room_relax.png':(768,2304),'/assets/room_keys.png':(768,1152)}.get(apath,(768,672))
                            assert struct.unpack('>II',resource[16:24])==size
                    try:
                        _urlr2.urlopen(f"{_rbase}{apath}", timeout=5)
                        assert False, f"{apath} 缺少 token 时应返回 403"
                    except _urle.HTTPError as he:
                        assert he.code == 403
            finally:
                _rsrv.stop()

        # 14. AI 双视图截图自检：提示词、解析器、预览 HTML 与多轮修正/降级闭环
        from comm.comm_room import build_room_review_prompt, parse_room_review
        from pages.room_preview import build_preview_html, infer_preview_light
        rev_room = parse_generated_room(
            json.dumps({
                "name": "观星角",
                "theme": "深夜天文台",
                "ambience": "深夜清澈，月光落在星图桌上。",
                "ascii_map": ["┌──[天窗]──┐", "│ [书桌] [椅子] │", "└──[门]──┘"],
            }, ensure_ascii=False),
            "天文",
        )
        assert infer_preview_light(rev_room["ambience"]) == "night"
        pv_html = build_preview_html(rev_room, colors={"name": "serene_dark", "bg": "#15181F", "bg_card": "#20242C", "border": "#303642", "text": "#E5E9F0", "text_dim": "#9BA6B8", "accent": "#91ACE3"})
        assert "is-preview" in pv_html and '"iso"' in pv_html and '"plan"' in pv_html
        pv_no_ns = pv_html.replace("http://www.w3.org/2000/svg", "")
        assert "http://" not in pv_no_ns and "https://" not in pv_no_ns
        r_sys, r_usr = build_room_review_prompt("天文", "书桌靠窗", rev_room, is_renovate=True, prev_notes="上次挡住门")
        assert "室内设计师监理" in r_sys and "上次挡住门" in r_usr and "观星角" in r_usr
        parsed_ok = parse_room_review('{"ok": true, "score": 9, "summary": "布置匀称", "issues": []}')
        assert parsed_ok and parsed_ok["ok"] is True and parsed_ok["score"] == 9
        parsed_fix = parse_room_review(json.dumps({
            "ok": False, "score": 5, "summary": "书桌离门太近",
            "issues": ["书桌靠近门"],
            "layout": {"floor_tone": "slate", "items": [
                {"token": "[天窗]", "kind": "window", "x": 0.5, "y": 0.0, "w": 0.3, "h": 0.06, "wall": "north"},
                {"token": "[书桌]", "kind": "desk", "x": 0.5, "y": 0.22, "w": 0.24, "h": 0.13, "wall": ""},
                {"token": "[椅子]", "kind": "chair", "x": 0.5, "y": 0.40, "w": 0.11, "h": 0.10, "wall": ""},
                {"token": "[门]", "kind": "door", "x": 0.0, "y": 0.80, "w": 0.06, "h": 0.18, "wall": "west"},
            ]},
        }, ensure_ascii=False))
        assert parsed_fix and parsed_fix["ok"] is False and parsed_fix["layout"] is not None
        assert parse_room_review("not json at all") is None

        # 离线验证 RoomPage._review_and_refine_room 两轮复检、无浏览器降级、视觉拒绝降级
        fake_png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 64)
        replies = [
            json.dumps({
                "ok": False, "score": 6, "summary": "书桌靠窗更佳",
                "issues": ["书桌偏远"],
                "layout": {"floor_tone": "slate", "items": [
                    {"token": "[天窗]", "kind": "window", "x": 0.5, "y": 0.0, "w": 0.3, "h": 0.06, "wall": "north"},
                    {"token": "[书桌]", "kind": "desk", "x": 0.52, "y": 0.21, "w": 0.24, "h": 0.13, "wall": ""},
                    {"token": "[椅子]", "kind": "chair", "x": 0.52, "y": 0.39, "w": 0.11, "h": 0.10, "wall": ""},
                    {"token": "[门]", "kind": "door", "x": 0.0, "y": 0.80, "w": 0.06, "h": 0.18, "wall": "west"},
                ]},
            }, ensure_ascii=False),
            '{"ok": true, "score": 9, "summary": "修正后通透舒适", "issues": []}',
        ]
        call_log = []
        def _fake_chat(_prof, _sys, _msgs, **_kw):
            call_log.append(1)
            return replies[len(call_log) - 1]
        dummy_page = SimpleNamespace(
            _destroyed=False,
            comm=SimpleNamespace(chat_fn=_fake_chat, remote_chat=None, ai=None),
            _pick_room_review_profile=lambda p: p if p.get("supports_vision") is not False else None,
            _set_map_status=lambda _t: None,
        )
        refined, note = RoomPage._review_and_refine_room(
            dummy_page, dict(rev_room), {"protocol": "openai", "model": "mock"}, "天文", "书桌靠窗",
            capture_fn=lambda _rm, colors=None: fake_png,
        )
        assert len(call_log) == 2 and refined["layout"]["floor_tone"] == "slate" and refined["layout_supplied"] is True
        assert "通过" in note, note

        # 无浏览器（capture_fn 返回 None）不调用 AI
        no_browser_calls = []
        dummy_page.comm.chat_fn = lambda *a, **kw: (no_browser_calls.append(1), "")[1]
        _, nb_note = RoomPage._review_and_refine_room(
            dummy_page, dict(rev_room), {"protocol": "openai", "model": "mock"}, "天文", "书桌靠窗",
            capture_fn=lambda _rm, colors=None: None,
        )
        assert not no_browser_calls and nb_note == ""

        # 模型拒绝图片时优雅跳过
        def _reject_img(*_a, **_kw):
            raise RuntimeError("image_url is not supported for this model")
        dummy_page.comm.chat_fn = _reject_img
        _, rej_note = RoomPage._review_and_refine_room(
            dummy_page, dict(rev_room), {"protocol": "openai", "model": "mock"}, "天文", "书桌靠窗",
            capture_fn=lambda _rm, colors=None: fake_png,
        )
        assert "不支持" in rej_note, rej_note

        # supports_vision=False 且无兜底配置时跳过
        _, nv_note = RoomPage._review_and_refine_room(
            dummy_page, dict(rev_room), {"protocol": "openai", "model": "text-only", "supports_vision": False}, "天文", "书桌靠窗",
            capture_fn=lambda _rm, colors=None: fake_png,
        )
        assert "跳过" in nv_note, nv_note

    # 15. 立绘/立牌/灯光/服装套装对应度与参考图库新功能
    with tempfile.TemporaryDirectory() as vtmp:
        from comm.comm_visuals import (
            RoomVisualStore, _decode_png_rgba, _encode_png_rgba, effective_lamp_mode,
            parse_standee_offset, pose_bucket, remove_standee_background,
            resolve_light_key, sibling_light_key,
        )
        from comm.comm_wardrobe import match_outfit_preset, preset_outfits, formal_preset, default_items, formal_items
        from comm.comm_snapshot import SnapshotRefStore, build_snapshot_prompt, build_standee_prompt
        from pages.room_scene import SCENE_JS
        from pages.room_web import _ROOM_HTML
        import numpy as np

        # 灯光档位：白天/黄昏强制关灯，仅夜晚区分 off/lamp/ceiling
        assert effective_lamp_mode("day", "lamp") == "off"
        assert effective_lamp_mode("dusk", "lamp") == "off"
        assert effective_lamp_mode("night", "lamp") == "lamp"
        assert effective_lamp_mode("night", "ceiling") == "ceiling"
        assert resolve_light_key("dusk", "lamp") == "dusk"
        assert resolve_light_key("night", "lamp") == "night_lamp"
        assert sibling_light_key("night_lamp") == "night_ceiling"
        assert sibling_light_key("night_ceiling") == "night_lamp"
        assert "isLightNight: isLampOn" in SCENE_JS and 'light === "night" || light === "dusk"' not in SCENE_JS

        # 统一服装套装对应度：精确匹配、缺件/多件/修饰词按覆盖率选主体套装
        c_presets = {p["id"]: p["outfit"] for p in preset_outfits("Claudia.txt")}
        c_formal = formal_preset("Claudia.txt")["outfit"]
        m_exact = match_outfit_preset("Claudia.txt", c_presets["preset_default"])
        assert m_exact and m_exact["preset_id"] == "preset_default" and m_exact["exact"] is True
        m_formal = match_outfit_preset("Claudia.txt", c_formal)
        assert m_formal and m_formal["preset_id"] == "preset_formal" and m_formal["exact"] is True

        # 少一件 + 多一件常服配饰 + 添加修饰词：主体仍为礼服（覆盖率最高）
        partial = json.loads(json.dumps(c_formal))
        partial["external"] = []
        partial["body"][0]["modifiers"] = ["微皱"]
        m_part = match_outfit_preset("Claudia.txt", partial)
        assert m_part and m_part["preset_id"] == "preset_formal" and m_part["exact"] is False
        assert m_part["coverage"] > 0.8 and m_part["missing"], m_part

        # 参考图库：按 matched preset_id 命中对应三视图，不混入 portrait_day
        rstore = SnapshotRefStore(vtmp)
        arr = np.full((64, 64, 4), 255, dtype=np.uint8)
        arr[16:48, 22:42] = [220, 120, 80, 255]  # 人物剪影
        arr[26:38, 28:36] = [255, 255, 255, 255]  # 内部白衬衫（抠图应保留不透明！）
        sample_png = _encode_png_rgba(arr)
        p_def = os.path.join(vtmp, "c_def.png")
        p_frm = os.path.join(vtmp, "c_frm.png")
        p_day = os.path.join(vtmp, "c_day.png")
        for path in (p_def, p_frm, p_day):
            with open(path, "wb") as f:
                f.write(sample_png)
        e_def = rstore.add_image(p_def, "Claudia", "常服", outfit_preset="preset_default")
        e_frm = rstore.add_image(p_frm, "Claudia", "礼服", outfit_preset="preset_formal")
        e_day = rstore.add_image(p_day, "Claudia", "白天立绘", outfit_preset="portrait_day")
        assert e_def and e_frm and e_day
        assert rstore.portrait_fallback_file("Claudia")["file"] == e_day["file"]
        picked = rstore.match_references(["Claudia"], persona_presets={"Claudia": m_formal})
        assert len(picked) == 1 and "礼服" in picked[0][1], picked
        assert rstore.update_ref(e_def["id"], outfit_preset="preset_fantasy") is True

        # numpy 边缘泛洪抠图：外围白底变透明，内部白衬衫保持不透明
        cut, ok_cut = remove_standee_background(sample_png)
        assert ok_cut is True
        dec = _decode_png_rgba(cut)
        assert dec is not None and int(dec[0, 0, 3]) == 0
        # 紧裁后的中心仍是白色衬衫区域，应为不透明
        ch, cw, _ = dec.shape
        assert int(dec[ch // 2, cw // 2, 3]) == 255

        # 同亮度的浅棕帆布包不能随灰底一起抠除；坐姿双腿之间的封闭底色应去掉。
        test_bg = np.full((400, 256, 4), [106, 113, 120, 255], dtype=np.uint8)
        test_bg[25:380, 60:175, :3] = [43, 36, 38]
        test_bg[155:230, 160:210, :3] = [132, 121, 103]
        test_bg[236:350, 95:115, :3] = [106, 113, 120]
        matte, ok = remove_standee_background(_encode_png_rgba(test_bg), pose='sit')
        decoded = _decode_png_rgba(matte)
        assert ok and decoded[170, 134, 3] == 255 and decoded[270, 50, 3] == 0

        # AI 偏移量解析与边界钳制
        off = parse_standee_offset('{"offset_x": 999, "offset_y": -14, "scale": 1.15, "z_bias": 0.4, "flip_x": true, "reason": "贴合座面"}')
        assert off["offset_x"] == 90.0 and off["offset_y"] == -14.0 and off["scale"] == 1.15 and off["flip_x"] is True
        assert parse_standee_offset("无效文本")["scale"] == 1.0

        # 房间灯光持久化、严格/大致相同场景复用、装修失效与提示词完整度
        from comm.comm_visuals import room_layout_digest
        vs = RoomVisualStore(vtmp)
        vroom = RoomStore(os.path.join(vtmp, "vroom"))
        vroom.sync_personas([("Claudia.txt", "Claudia")])
        vroom.enter_room("Claudia.txt", "my_home", "Claudia", force=True)
        lsig = room_layout_digest(vroom.rooms["my_home"])
        states_a = {
            "user": {"pos": "椅子", "outfit": "u1"},
            "Claudia.txt": {"pos": "书架", "outfit": "c1"},
        }
        s_lamp = vs.save_scene(
            "my_home", "椅子", "night_lamp", sample_png, "image/png",
            caption="台灯视角", layout_sig=lsig, actor_states=states_a,
        )
        # 完全一致 -> 命中复用
        assert vs.match_scene("my_home", "night_lamp", lsig, states_a)["id"] == s_lamp["id"]
        # 灯光模式不同 -> 不复用
        assert vs.match_scene("my_home", "night_ceiling", lsig, states_a) is None
        # 时间段不同 -> 不复用
        assert vs.match_scene("my_home", "day", lsig, states_a) is None
        # 多了或少了人 -> 不复用
        assert vs.match_scene("my_home", "night_lamp", lsig, {"user": states_a["user"]}) is None
        # 有人换了位置 -> 不复用
        states_moved = {"user": states_a["user"], "Claudia.txt": {"pos": "钢琴", "outfit": "c1"}}
        assert vs.match_scene("my_home", "night_lamp", lsig, states_moved) is None
        # 有人换了服装 -> 不复用
        states_dress = {"user": states_a["user"], "Claudia.txt": {"pos": "书架", "outfit": "c2"}}
        assert vs.match_scene("my_home", "night_lamp", lsig, states_dress) is None
        # 房间重新装修（layout_sig 变更）-> 不复用
        assert vs.match_scene("my_home", "night_lamp", "different_sig", states_a) is None

        deriv, dmode = vs.find_scene_for_derivation("my_home", "椅子", "night_ceiling", layout_sig=lsig)
        assert deriv and deriv["id"] == s_lamp["id"] and dmode == "light_sibling"
        hist, hmode = vs.find_scene_for_derivation("my_home", "椅子", "day", layout_sig=lsig)
        assert hist and hist["id"] == s_lamp["id"] and hmode == "position_history"
        assert vs.find_scene_for_derivation("my_home", "椅子", "day", layout_sig="other")[0] is None
        assert vs.latest_scene("my_home", layout_sig="other") is None
        assert vs.latest_scene("my_home", layout_sig=lsig)["id"] == s_lamp["id"]

        # 立牌同样受 layout_sig + 光影 + 服装约束
        vs.save_standee("my_home", "Claudia.txt", "书架", "standing", "c1", "night_lamp", sample_png, "image/png", layout_sig=lsig)
        assert vs.match_standee("my_home", "Claudia.txt", "standing", "c1", "night_lamp", layout_sig=lsig) is not None
        assert vs.match_standee("my_home", "Claudia.txt", "standing", "c1", "night_ceiling", layout_sig=lsig) is None
        assert vs.match_standee("my_home", "Claudia.txt", "standing", "c1", "night_lamp", layout_sig="other") is None

        # 同一角色同位置下，旧真人、带五官和无标记记录既不显示也不作为灯光参考；不删除文件。
        with tempfile.TemporaryDirectory() as legacy:
            old = RoomVisualStore(legacy)
            args = ("my_home", "Claudia.txt", "书架", "standing", "c1", "night_lamp", sample_png, "image/png")
            old.save_standee(*args, material="photo-v1")
            old.save_standee(*args, material="character-plastic-v1")
            old.save_standee(*args).pop("material")
            old.save()
            old = RoomVisualStore(legacy)
            key = ("my_home", "Claudia.txt", "standing", "c1")
            assert len(old.standees) == 3 and old.match_standee(*key, "night_lamp") is None
            assert old.find_standee_for_derivation(*key, "night_ceiling") == (None, "")
            new_id = old.save_standee(*args)["id"]
            old.save_standee(*args, material="photo-v1")
            assert old.match_standee(*key, "night_lamp")["id"] == new_id
            assert old.find_standee_for_derivation(*key, "night_ceiling")[0]["id"] == new_id

        assert vroom.set_lamp_mode("my_home", "lamp") == "lamp"
        assert RoomStore(os.path.join(vtmp, "vroom")).rooms["my_home"]["lamp_mode"] == "lamp"
        vroom.activities["Claudia.txt"] = {"label": "翻阅乐谱", "until": int(_time.time() * 1000) + 12 * 60_000, "room_id": "my_home"}
        vroom.rooms["my_home"]["desk_items"] = [{"id": "d1", "title": "旧信封", "kind": "letter"}]
        vroom.positions["user"] = "房间中央"
        vroom.positions["Claudia.txt"] = "椅子"
        snap_p, inv, _cap = build_snapshot_prompt(
            vroom, {"user": "你", "Claudia.txt": "Claudia"},
            light_phase="night", lamp_mode="lamp", has_room_screenshot=True, history_mode="position_history",
            aspect_ratio="9:16",
        )
        assert "Claudia" in inv and "翻阅乐谱" in snap_p and "旧信封" in snap_p
        assert "dim blue shadows" in snap_p
        assert "relative_to_viewer" in snap_p and "cutaway" not in snap_p
        std_p, std_meta = build_standee_prompt(
            vroom, {"user": "你", "Claudia.txt": "Claudia"}, "Claudia.txt",
            light_phase="night", lamp_mode="lamp", has_room_screenshot=True,
        )
        assert "#707880" in std_p and "WHITE MATTE PLASTIC" in std_p and std_meta["target_name"] == "Claudia"
        # 用户立牌为穿戴当前可见衣物的白色塑料小人（灰底防抠穿白身）
        u_std_p, u_std_meta = build_standee_prompt(
            vroom, {"user": "你", "Claudia.txt": "Claudia"}, "user",
            light_phase="night", lamp_mode="lamp", has_room_screenshot=True,
        )
        assert "WHITE" in u_std_p and "PLASTIC" in u_std_p.upper() and "#707880" in u_std_p
        assert "VISIBLE CLOTHING ONLY:" in u_std_p and bool(u_std_meta["outfit_vis"]) and u_std_meta.get("is_user_mannequin") is True
        assert "Do not show the observer" in snap_p and "帆布单肩包" not in snap_p and "活页琴谱夹" not in snap_p
        # 第一人称视角罗盘：坐在椅子上是近距特写（不再塞入远端家具/全屋 wall_order，避免生图模型拉远多画一张假书桌）
        from comm.comm_visuals import compute_viewer_pov
        pov = compute_viewer_pov(vroom.rooms["my_home"], "椅子")
        assert pov.get("view_mode") == "close", pov
        assert "窗户" in pov["front"] and "书桌" not in pov["front"], pov
        assert "CLOSE-UP" in pov["eye_level"] and "书桌" in pov["foreground"], pov
        assert not pov.get("wall_order") and not pov.get("behind"), pov
        vroom.positions["user"] = "椅子"
        from comm.comm_visuals import StandeePoseMismatch, standee_pose_key, build_offset_prompt
        seated_p, seated_meta = build_standee_prompt(vroom, {"user": "你"}, "user")
        assert "MANDATORY SEATED POSE" in seated_p and "椅子" in seated_p
        assert "standing calmly" not in seated_meta["activity"]
        assert "MANDATORY SEATED POSE" in std_p
        other_p, _ = build_standee_prompt(vroom, {}, "Claudia.txt")
        assert "standing beside" in other_p and "MANDATORY SEATED" not in other_p
        assert standee_pose_key("chair", "椅子", "", "sit") != pose_bucket("椅子", "")
        assert standee_pose_key("standing", "椅子", "", "stand") == "standing"
        assert "contact_x" in build_offset_prompt(vroom.current_room(), "你", "椅子", "", seated_meta["angle_hint"])
        hip = parse_standee_offset('{"pose_ok":true,"contact_x":0.25,"contact_y":0.6,"scale":0.75,"flip_x":true}', pose="sit")
        assert hip["offset_x"] == -13.5 and abs(hip["offset_y"] - 22.8) < .001
        assert parse_standee_offset("", pose="sit")["offset_y"] > 0
        try:
            parse_standee_offset('{"pose_ok":false}', pose="sit")
        except StandeePoseMismatch:
            pass
        else:
            raise AssertionError("站姿不能用于座面校准")
        snap_p_chair, _, _ = build_snapshot_prompt(
            vroom, {"user": "你", "Claudia.txt": "Claudia"},
            light_phase="night", lamp_mode="lamp", has_room_screenshot=True, aspect_ratio="9:16",
        )
        assert "do NOT zoom out" in snap_p_chair and "across the room" not in snap_p_chair and "view of the empty room" not in snap_p_chair, snap_p_chair
        assert "LOWER 32%" not in snap_p_chair and "pen cups" not in snap_p_chair
        assert "阳光" not in snap_p_chair and "wall_order" not in snap_p_chair
        assert "centered behind 「书桌」" in snap_p_chair and "sill just above desktop" in snap_p_chair
        assert "one open notebook" in snap_p_chair and "FOV=38.7°" in snap_p_chair
        vroom.positions["Claudia.txt"] = "床"
        no_ref, unseen, _ = build_snapshot_prompt(vroom, {"Claudia.txt": "Claudia"}, aspect_ratio="9:16")
        assert "cutaway" not in no_ref and "footprint=0.260x0.120" in no_ref and not unseen
        turned, seen, _ = build_snapshot_prompt(
            vroom, {"Claudia.txt": "Claudia"}, gaze_action={"target_id": "Claudia.txt", "target_name": "Claudia"},
            history_mode="light_sibling", aspect_ratio="9:16")
        assert seen == ["Claudia"] and "relative_to_viewer=center" in turned
        assert "SEATED CLOSE-UP" not in turned and "旧信封" not in turned and "PRESERVE" not in turned, turned
        # 南向镜头左右翻转，第二扇窗不能沿用第一扇窗的朝向。
        south = {"layout": {"items": [
            {"label": "北窗", "kind": "window", "wall": "north", "x": .5, "y": 0},
            {"label": "南窗", "kind": "window", "wall": "south", "x": .5, "y": 1},
            {"label": "东画", "kind": "board", "x": .54, "y": 1},
            {"label": "西画", "kind": "board", "x": .46, "y": 1},
        ]}}
        view = compute_viewer_pov(south, "南窗")
        assert view["left"] == ["东画"] and view["right"] == ["西画"] and view["front"] == ["南窗"], view
        assert "北窗" not in str(view["projection"]) and "desk" not in str(view["projection"])
        # 宽景同样禁止泄露画外清单或等距蓝图。
        vroom.positions["user"] = "床"
        pov_wide = compute_viewer_pov(vroom.rooms["my_home"], "床")
        assert pov_wide.get("view_mode") == "wide" and not pov_wide.get("wall_order"), pov_wide
        snap_p_wide, _, _ = build_snapshot_prompt(
            vroom, {"user": "你", "Claudia.txt": "Claudia"},
            light_phase="night", lamp_mode="off", has_room_screenshot=True, aspect_ratio="9:16",
        )
        assert all(word not in snap_p_wide for word in ("cutaway", "WALL-BY-WALL", "衣柜", "旧信封", "BEHIND"))
        assert "阳光" not in snap_p_wide
        vroom.positions["user"] = "椅子"
        from comm.comm_snapshot import build_snapshot_plan
        from unittest.mock import patch as room_patch
        from ai_assist.ai_http import image_dimensions, image_reference_capable
        def plan(**opts):
            return build_snapshot_plan(vroom, {"Claudia.txt": "Claudia"}, **opts)
        base = plan()
        with room_patch.object(vroom, "visible_logs_for", side_effect=AssertionError("不应读取日志")), \
             room_patch.object(vroom, "dropped_clothes_at", return_value=[{"position":"床", "name":"画外外套"}]):
            hidden = plan()
        assert hidden["signature"] == base["signature"]
        assert not hidden["names"] and not any(x in hidden["prompt"] for x in ("Claudia", "床", "画外外套", "钢琴", "翻阅乐谱"))
        assert "small lamp" not in hidden["prompt"] and "旧信封" in hidden["prompt"]
        assert plan(gaze_action={"target_id":"Claudia.txt"})["signature"] != base["signature"]
        assert plan(aspect_ratio="16:9")["signature"] != base["signature"]
        assert plan(image_size="2K")["signature"] != base["signature"]
        assert plan(gaze_action={"target_id":"missing", "target_name":"画外对象"})["prompt"] == base["prompt"]
        vroom.positions["Claudia.txt"] = "钢琴"
        assert plan()["signature"] == base["signature"]
        vroom.rooms["my_home"]["desk_items"] = []
        assert plan()["signature"] != base["signature"]
        assert vs.match_standee("my_home", "Claudia.txt", "standing", "c1", "night_lamp",
                                layout_sig=lsig, position="衣柜") is None
        assert vs.find_standee_for_derivation("my_home", "Claudia.txt", "standing", "c1", "night_ceiling",
                                              layout_sig=lsig, position="衣柜")[0] is None
        for label in ("书桌", "窗户"):
            eye_x, eye_y, z = compute_viewer_pov(vroom.rooms["my_home"], label)["eye"]
            assert z == 1.6
            for item in vroom.rooms["my_home"]["layout"]["items"]:
                assert abs(item["x"]-eye_x) >= item["w"]/2 or abs(item["y"]-eye_y) >= item["h"]/2
        blocked = {"layout": {"items": [
            {"label":"高柜", "kind":"wardrobe", "x":.5, "y":.35, "w":.35, "h":.1},
            {"label":"遮挡窗", "kind":"window", "x":.5, "y":0, "w":.25, "h":.04, "wall":"north"},
        ]}}
        occluded = compute_viewer_pov(blocked, "房间中央", [{"id":"a", "position":"遮挡窗"}])
        assert "遮挡窗" not in str(occluded["projection"]) and occluded["actor_dirs"]["a"] == "out of frame"
        gpt = {"protocol":"openai", "model":"gpt-image-1"}
        generic = {"protocol":"openai", "model":"other"}
        # 镜头与地图共用门边别名、旋转家具和多人站位。
        from comm.comm_visuals import actor_positions, map_anchor
        from comm.comm_snapshot import snapshot_formats
        trial = {"layout": {"items": [
            {"label": "门", "kind": "door", "x": 0., "y": .8, "w": .06, "h": .16, "wall": "west"},
            {"label": "书桌", "kind": "desk", "x": .8, "y": .5, "w": .2, "h": .1, "rot": 180},
        ]}}
        door = compute_viewer_pov(trial, "门边")
        assert door["camera"] == compute_viewer_pov(trial, "门")["camera"]
        assert door["eye"] != compute_viewer_pov(trial, "房间中央")["eye"]
        desk_point = actor_positions(trial, {"user": "书桌"})["user"]
        assert desk_point[1] < .45 and compute_viewer_pov(trial, "书桌")["eye"][:2] == desk_point[:2]
        same = {"b": "房间中央", "user": "房间中央", "a": "房间中央"}
        points = actor_positions(trial, same)
        assert points == actor_positions(trial, dict(reversed(list(same.items()))))
        assert len({pt[:2] for pt in points.values()}) == 3
        assert map_anchor(points["a"])["y"] < points["user"][1]
        shared = compute_viewer_pov(trial, "房间中央", [{"id": aid, "position": pos} for aid, pos in same.items()])
        assert shared["actor_dirs"]["a"] == "center"
        assert shared["actor_dirs"]["b"] != "out of frame"
        for ratio, alias in (("9:16", "3:4"), ("16:9", "4:3")):
            assert plan(profile=gpt, aspect_ratio=ratio)["signature"] == plan(profile=gpt, aspect_ratio=alias)["signature"]
            assert plan(profile=generic, aspect_ratio=ratio)["signature"] != plan(profile=generic, aspect_ratio=alias)["signature"]
        formats, selected = snapshot_formats(gpt, "2K", "3:4")
        assert [f["label"] for f in formats] == ["2:3", "1:1", "3:2"] and selected == "9:16"
        assert len(snapshot_formats({"protocol": "gemini"}, "1K", "3:4")[0]) == 5
        assert image_reference_capable(gpt) and not image_reference_capable(generic)
        assert image_reference_capable(dict(generic, base_url="https://example.invalid/v1/images/edits"))
        assert image_dimensions(gpt, "9:16", "1K") == (1024, 1536)
        assert image_dimensions(generic, "9:16", "2K") == (1152, 2048)
        assert "FOV=45.2°" in plan(profile=gpt)["prompt"]
        # 拦截最终请求，确认附件与实际画布一致，不访问网络。
        from ai_assist import ai_http, usage_log
        import base64 as image_b64
        from io import BytesIO
        encoded = image_b64.b64encode(sample_png).decode()
        result = {"data": [{"b64_json": encoded}]}
        refs = [(sample_png, "visible")]
        opts = {"base_url": "https://example.invalid/v1", "api_key": "mock"}
        with room_patch.object(usage_log, "record_entry") as usage, room_patch.object(
                ai_http, "_send", return_value=result) as send, room_patch.object(ai_http, "_open_url") as opening:
            ai_http.generate_image(dict(generic, **opts), "frame", reference_images=refs,
                                   aspect_ratio="9:16", image_size="2K")
            assert send.call_args.args[1]["size"] == "1152x2048" and usage.call_args.kwargs["images"] == 0
            assert not opening.called
            opening.return_value = BytesIO(b'{"data":[{"b64_json":"AQ=="}]}')
            ai_http.generate_image(dict(gpt, **opts), "frame", reference_images=refs, aspect_ratio="9:16")
            req = opening.call_args.args[0]
            assert req.full_url.endswith("/images/edits") and b"1024x1536" in req.data
            assert b"ref_1.png" in req.data and usage.call_args.kwargs["images"] == 1
            send.return_value = {"candidates": [{"content": {"parts": [{"inlineData": {"data": encoded}}]}}]}
            ai_http.generate_image(dict(opts, protocol="gemini", model="gemini-image"), "frame", reference_images=refs)
            assert "inlineData" in send.call_args.args[1]["contents"][0]["parts"][1]
        # 端到端验证场景工作线程：不截全屋图，旧版缓存和画外人物均不进入请求。
        from unittest.mock import Mock as RoomMock
        import ai_assist as room_ai
        # 更换、移除小屋专用头像必须保留聊天头像及其原图。
        from comm.comm_chat import ChatMixin
        from pages.settings_page.web_comm_ops import CommWebOps
        chat = ChatMixin()
        chat.dir = vtmp
        chat.persona_name = lambda: "Claudia.txt"
        chat.avatars_changed = RoomMock()
        ops = CommWebOps()
        ops.comm, ops.owner = chat, RoomMock()
        avatar_page = RoomMock(data_dir=vtmp, comm=chat)
        actor = chat.persona_name()
        original = chat.avatar_dest("ai")
        full = original[:-4] + ".full.png"
        custom = ops._room_avatar_dest(actor)
        os.makedirs(os.path.dirname(original), exist_ok=True)
        def avatar_file():
            return RoomPage._avatar_filename_for(avatar_page, actor)
        for path in (original, full):
            with open(path, "wb") as out:
                out.write(sample_png)
        assert not ops._room_avatar_path(actor) and avatar_file() == os.path.basename(original)
        with open(custom, "wb") as out:
            out.write(sample_png)
        assert avatar_file() == os.path.basename(custom)
        rev = RoomPage._avatar_revision(avatar_page, avatar_file())
        stamp = os.stat(custom).st_mtime_ns + 2_000_000_000
        os.utime(custom, ns=(stamp, stamp))
        assert rev and rev != RoomPage._avatar_revision(avatar_page, avatar_file())
        ops._comm_remove_room_avatar(actor)
        assert not os.path.exists(custom) and avatar_file() == os.path.basename(original)
        for path in (original, full):
            with open(path, "rb") as src:
                assert src.read() == sample_png
        from pages.room_page import _snapshot_quality_mode
        assert _snapshot_quality_mode(gpt) and not _snapshot_quality_mode(generic)
        assert _snapshot_quality_mode(dict(generic, base_url="https://example.org/v1/images/edits"))
        assert not _snapshot_quality_mode({"protocol": "gemini"})
        scene_page = RoomMock()
        scene_page.store = vroom
        scene_page._snapshot_busy = False
        scene_page.comm.cfg = {"snapshot_aspect": "9:16"}
        scene_page.comm.ai.task_profile.return_value = gpt
        scene_page.comm.visual_store = vs
        assert rstore.add_image(p_day, "背景", "浅木纹")
        scene_page.comm.snapshot_refs = rstore
        scene_page._persona_names.return_value = {"Claudia.txt": "Claudia"}
        scene_page._schedule_status_map.return_value = {}
        scene_page._build_web_state.return_value = {}
        with room_patch("pages.room_page.threading.Thread") as thread, room_patch.object(
                room_ai, "generate_image", return_value=(sample_png, "image/png")) as generate:
            assert RoomPage._start_room_snapshot(scene_page, draft_id="draft-1")["ok"]
            vroom.positions["user"] = "床"
            thread.call_args.kwargs["target"]()
            attached = generate.call_args.kwargs["reference_images"]
            assert len(attached) == 2 and "PRIMARY" in attached[0][1]
            assert attached[1][0] == sample_png and "浅木纹" in attached[1][1]
            assert "never copy layout" in attached[1][1] and "identity only" not in attached[1][1]
            assert "Image 1" in generate.call_args.args[1]
            assert _decode_png_rgba(attached[0][0]).shape == (864, 576, 4)
            assert "Claudia" not in generate.call_args.args[1] and "床" not in generate.call_args.args[1]
            # 移到床后，旧镜头即使已返回也不得落盘；回椅子后重新生成。
            count_before = len(vs.scenes)
            scene_page._call_on_ui.call_args.args[0]()
            assert len(vs.scenes) == count_before and not scene_page._snapshot_busy
            vroom.positions["user"] = "椅子"
            assert RoomPage._start_room_snapshot(scene_page, draft_id="draft-1")["ok"]
            thread.call_args.kwargs["target"]()
            with room_patch("pages.room_page.toast.success"):
                scene_page._call_on_ui.call_args.args[0]()
            assert vs.scenes[-1]["position"] == "椅子" and vs.scenes[-1]["layout_sig"].startswith("pov5-")
            assert set(vs.scenes[-1]["actor_states"]) == {"user"}
            assert scene_page._snapshot_result == {"draft_id": "draft-1", "file": vs.scenes[-1]["file"], "path": "/api/visual/scene/"}
            assert not scene_page._snapshot_busy
            vroom.positions["user"] = "椅子"
        # 提交成功但生成失败时，不得用失败请求的标识清除草稿。
        with room_patch("pages.room_page.threading.Thread") as thread, room_patch.object(
                room_ai, "generate_image", side_effect=RuntimeError("离线失败")), room_patch(
                "comm.room_perspective.render_perspective", return_value=sample_png), room_patch(
                "pages.room_page.toast.warn"):
            assert RoomPage._start_room_snapshot(scene_page, draft_id="draft-2")["ok"]
            thread.call_args.kwargs["target"]()
            scene_page._call_on_ui.call_args.args[0]()
            assert not scene_page._snapshot_busy and scene_page._snapshot_result["draft_id"] == "draft-1"
        # 同视角重绘保持几何；画外移动不影响参考图，灯光、转头、站坐及画幅应有区别。
        from comm.room_perspective import render_perspective
        def guide_for(pos, other="床", gaze="", ratio="9:16", phase="day", lamp="off", lying=False):
            pov = compute_viewer_pov(vroom.rooms["my_home"], pos,
                                     [{"id":"actor", "position":other, "lying":lying}], gaze, ratio)
            return render_perspective(pov["perspective"], phase, lamp)
        chair = guide_for("椅子")
        assert chair == guide_for("椅子", "钢琴")
        assert _decode_png_rgba(chair).shape == (864, 486, 4)
        standing = guide_for("书桌")
        assert chair != standing and standing != guide_for("书桌", phase="night")
        assert guide_for("书桌", phase="night", lamp="lamp") != guide_for("书桌", phase="night")
        assert guide_for("椅子", gaze="actor") != guide_for("椅子", gaze="actor", lying=True)
        wide = _decode_png_rgba(guide_for("床", "钢琴", ratio="16:9"))
        assert wide.shape == (486, 864, 4) and wide[:,:,0].max() > wide[:,:,0].min()
        # 无附件能力 / 简模失败时不引用不存在的图片，且原有纯文字路径仍可用。
        for model in (generic, gpt):
            scene_page._snapshot_busy = False
            scene_page.comm.ai.task_profile.return_value = model
            with room_patch("pages.room_page.threading.Thread") as thread, room_patch.object(
                    room_ai, "generate_image", return_value=(sample_png, "image/png")) as generate, room_patch(
                    "comm.room_perspective.render_perspective", side_effect=ValueError("模拟简模失败")) as render:
                assert RoomPage._start_room_snapshot(scene_page, ignore_history=True)["ok"]
                thread.call_args.kwargs["target"]()
                assert render.called == (model == gpt)
                sent = generate.call_args.kwargs["reference_images"]
                assert len(sent) == (1 if model == gpt else 0)
                assert not sent or "浅木纹" in sent[0][1]
                assert "Image 1" not in generate.call_args.args[1]
        # 床不能随观察者所在家具一起剔除。携带身体简模时仍须有足够床面入镜。
        from comm.room_perspective import _raster
        from comm.comm_wardrobe import default_items, default_outfit
        worn = default_outfit("user", {it["id"]: it for it in default_items("user")})
        # 公共客厅长沙发：参考图中同时保留穿着、坐垫与室内远景，横竖画幅都要检测实际像素。
        lounge = vroom.rooms["lounge"]
        sofa_idx = next(i for i,it in enumerate(lounge["layout"]["items"]) if it["kind"] == "sofa")
        # 顶栏、角色氛围和实时光照使用同一个时段；旧描述中的时间词不锁定灯光。
        from comm.room_time import phase_at, room_ambience, ambience_set
        from comm.comm_visuals import infer_room_light as clock_light
        from comm.room_materials import palette as room_colors
        from comm.room_perspective import _tile
        for hour, phase in ((4,"night"),(5,"dawn"),(8,"day"),(17,"dusk"),(19,"night"),(0,"night")):
            assert phase_at(hour) == clock_light("夜色与午后",hour) == phase
        legacy = ambience_set({"ambience":"阳光透过窗户洒在整洁的书桌上。"},vroom.rooms["my_home"]["layout"])
        assert "阳光" in legacy["day"] and "阳光" not in legacy["night"]
        assert "夜" in legacy["night"] and len(set(legacy.values())) == 4
        from comm.comm_room import build_map_generation_prompt as generation_prompt
        assert "ambience_by_phase" in generation_prompt("客厅","")[0]
        assert "refreshRoomTime" in _ROOM_HTML and "STATE?.room?.phase" in _ROOM_HTML
        assert len(set(_tile("rug"))) > 8 and _tile("rug") != _tile("plank")
        assert room_colors(lounge["layout"])["sofa"] == "#637993"
        sofa_view = compute_viewer_pov(lounge, "长沙发", aspect_ratio="2:3",viewer={"outfit":worn,"hands":{}})
        locks = " ".join(sofa_view["materials"])
        assert all(x in locks for x in ("1 cm","no reflections","plank flooring","woven upholstery","painted plaster"))
        assert {"rug","plank","fabric","paint"} <= {p.material for p in sofa_view["perspective"][1]}
        changed = dict(lounge,layout=dict(lounge["layout"],colors={"rug":"#887766"}))
        assert room_layout_digest(changed) != room_layout_digest(lounge)
        assert room_colors(dict(lounge["layout"],colors={"rug":"bad"}))["rug"] == "#627590"
        for ratio in ("9:16", "2:3", "1:1", "16:9"):
            for mode in ("auto", "down"):
                seated = compute_viewer_pov(lounge, "长沙发", aspect_ratio=ratio,
                                            viewer={"outfit": worn, "hands": {}}, view_mode=mode)
                cam, parts = seated["perspective"]
                pixels = _raster(cam, parts, 144, round(144/cam.aspect))
                keys = [parts[n//6].key for n in pixels if n >= 0]
                assert keys.count(f"i{sofa_idx}") > len(pixels)*.01
                assert sum(k.startswith("self/") for k in keys) > len(pixels)*.08
                assert "sofa cushion" in seated["foreground"] and "trouser leg" in str(seated["viewer_parts"])
                if mode == "auto":
                    assert sum(k in ("shell","floor","wall","rug") for k in keys) > len(pixels)*.25
        for rot, axis in ((0, (0,1)), (90, (-1,0)), (180, (0,-1)), (270, (1,0))):
            seat = {"kind":"chair", "label":"椅子", "x":.5, "y":.5, "w":.095, "h":.095, "rot":rot}
            seated = compute_viewer_pov({"layout":{"items":[seat]}}, "椅子", aspect_ratio="9:16",
                                        viewer={"outfit":worn, "hands":{}})
            assert seated["forward"] == axis and "chair seat" in seated["foreground"]
            assert "trouser leg" in str(seated["viewer_parts"])
        for wall, axis in (("north",(0,1)), ("south",(0,-1)), ("west",(1,0)), ("east",(-1,0))):
            bed = {"kind":"bed", "label":"床", "x":.5, "y":.5, "wall":wall,
                   "w":.37 if axis[0] else .26, "h":.26 if axis[0] else .37}
            for ratio in ("9:16", "16:9"):
                pov = compute_viewer_pov({"layout":{"items":[bed]}}, "床", aspect_ratio=ratio,
                                         viewer={"outfit":worn, "hands":{}})
                assert pov["forward"] == axis and pov["reclining"] and "床" in pov["front"]
                cam, parts = pov["perspective"]
                assert sum((u-.5)*a for u,a in zip(cam.eye,axis)) < -.1
                pixels = _raster(cam, parts, 96, round(96/cam.aspect))
                assert sum(c >= 0 and parts[c//6].key == "i0" for c in pixels) > len(pixels)*.05
        with room_patch.dict(vroom.positions, {"user":"床"}), room_patch.object(vroom, "outfit_of", return_value=worn):
            lying = plan()
            assert "RECLINING" in lying["prompt"] and "near bedding" in lying["prompt"]
            assert "left hand" in lying["prompt"] and "trouser leg" in lying["prompt"]
            assert len({lying["signature"], plan(view_mode="sit")["signature"], plan(view_mode="down")["signature"]}) == 3
            vroom.positions["user"] = "椅子"
            chair = plan()["prompt"]
            assert "forearm sleeve" in chair and "trouser leg" not in chair
        # 姿态、视线、物品支撑和动作缓存的组合回归。
        from comm.comm_room import build_map_generation_prompt
        from comm.room_space import PROTOCOL, map_layout, normalize_space
        from comm.comm_visuals import placed_geometry, room_poses
        assert PROTOCOL in build_map_generation_prompt("客厅", "躺椅")[0]
        assert PROTOCOL in build_room_review_prompt("客厅", "躺椅", lounge)[0]
        viewer = {"outfit": worn, "hands": {}}
        bedroom = vroom.rooms["my_home"]
        sit = compute_viewer_pov(bedroom, "床", view_mode="sit")
        down = compute_viewer_pov(bedroom, "床", [{"id":"a","position":"钢琴"}], "a", view_mode="sit:down")
        assert sit["eye"] == down["eye"] and down["pitch"] == 68 and not down["reclining"]
        for location, room, z in (("床",bedroom,.55), ("长沙发",lounge,.47), ("门边",lounge,0)):
            drops = [{"position":location,"id":"coat"}]
            entry = placed_geometry(room,drops)[0]
            assert entry["base"] == z
            shot = compute_viewer_pov(room,location,viewer=viewer,aspect_ratio="9:16",
                                      dropped=drops,view_mode="auto:drop/coat")
            assert shot["drops"], location
        for pos in ("房间中央","门边","窗户"):
            signatures = set()
            with room_patch.dict(vroom.positions, {"user":pos}):
                for state in ("free","reaching","holding"):
                    with room_patch.object(vroom,"hand_state",return_value=state):
                        scene = plan(gaze_action={})
                        signatures.add(scene["signature"])
                        if state != "free":
                            assert "right hand ("+state in scene["prompt"], pos
            assert len(signatures) == 3
        rng = random.Random(166)
        fixture = {"id":"new", "facilities":[{"token":"[月牙舱]","label":"月牙舱","action":"position"}],
                   "ascii_map":["[月牙舱]"]}
        for n in range(48):
            role = ("seat","bed","table","block")[n%4]
            spec = {"geometry":role, "surface":rng.uniform(.35,.65), "capacity":2,
                    "material":"fabric", "poses":["sit","lean","recline","lie"]}
            it = dict(token="[月牙舱]", kind="custom", x=.5,y=.5, w=.36,h=.32,
                      rot=rng.choice([0,90,180,270]), space=spec)
            layout = normalize_layout({"items":[it]},fixture)
            room = dict(fixture, layout=layout)
            assert normalize_layout(layout,room)["items"][0]["space"] == layout["items"][0]["space"]
            assert map_layout(layout)["items"][0]["blocks"]
            options = room_poses(room,"月牙舱")
            assert bool(options) == (role in ("seat","bed"))
            mode = rng.choice(options or ["auto"])+":"+rng.choice(["auto","down","left","up","right"])
            pov = compute_viewer_pov(room,"月牙舱",[{"id":"a","position":"月牙舱"}],
                                     aspect_ratio=rng.choice(["9:16","16:9","1:1"]), viewer=viewer,view_mode=mode)
            from comm.comm_visuals import standee_pose, standee_hint, actor_positions
            obj = layout["items"][0]
            point = actor_positions(room, {"user": "月牙舱"})["user"]
            actual = standee_pose(obj, point[2], mode)
            assert actual == pov["pose"]
            assert standee_pose(obj, point[2], "auto") == (options[0] if options else "stand")
            assert standee_pose(obj, "standing", mode) == "stand"
            assert standee_hint(obj, actual, "")
            prompt = build_offset_prompt(room, "你", "月牙舱", "", "", anchor=point, pose=actual)
            assert ("contact_x" in prompt) == bool(options)
            if options:
                assert len({standee_pose_key(point[2], "月牙舱", "", p) for p in options}) == len(options)
            assert pov["pose"] == (mode.split(":")[0] if options else "stand")
            assert pov["perspective"][1]
        from comm.comm_room import parse_generated_room as parse_space_room
        import json as space_json
        raw = dict(fixture, layout={"items":[dict(it,space={"geometry":"seat","capacity":2,"surface":.62})]})
        raw["ambience_by_phase"] = dict(dawn="清晨微凉。",day="白天明亮。",dusk="晚霞映照。",night="夜里很静。")
        raw["layout"]["colors"] = {"wall":"#112233"}
        raw["layout"]["items"][0]["space"].update(material="leather",color="#ABCDEF")
        initial = parse_space_room(space_json.dumps(raw,ensure_ascii=False))
        assert room_ambience(initial,"night") == "夜里很静。"
        del raw["layout"]["colors"]
        del raw["layout"]["items"][0]["space"]
        renovated = parse_space_room(space_json.dumps(raw,ensure_ascii=False),previous=initial)
        assert renovated["layout"]["items"][0]["space"]["surface"] == .62
        assert renovated["layout"]["colors"]["wall"] == "#112233"
        assert renovated["layout"]["items"][0]["space"]["color"] == "#ABCDEF"
        points = actor_positions(renovated,{"user":"月牙舱","a":"月牙舱","b":"月牙舱"})
        assert points["a"][2] == "sofa" and points["b"][2] == "standing"
        assert len(set(points.values())) == 3
        invalid = normalize_space({"label":"秋千"}, {"poses":[{}],"surface":"NaN","capacity":-1})
        assert invalid["surface"] == .47 and invalid["capacity"] == 1 and invalid["poses"] == ["sit"]
        assert 'id="snapPose"' in _ROOM_HTML and "drop/" in _ROOM_HTML
        assert 'id="snapView"' in _ROOM_HTML
        assert "openFreshRedrawModal" in _ROOM_HTML
        assert 'typeof b.onClick === "function" ? b.onClick : closeModal' in _ROOM_HTML
        assert _ROOM_HTML.count("async function captureRoomDiagramPng(") == 1
        assert 'renderSvgToImg("plan")' not in _ROOM_HTML
        assert "isoImg.width * scale" in _ROOM_HTML and "isoImg.height * scale" in _ROOM_HTML
        assert "STATE.room.id !== cleanState.room.id" in _ROOM_HTML
        # room_preview 不得再调用 tempstore.mkdtemp()（Python 3.13 Windows 0o700 ACL 会阻断降权 Edge）
        import inspect
        from pages import room_preview as _rp
        assert "tempstore.mkdtemp(" not in inspect.getsource(_rp.capture_room_preview)
        assert "capture_room_preview" not in inspect.getsource(RoomPage._start_room_snapshot)
        assert "max_bg=0" in inspect.getsource(RoomPage._start_generate_standee)
        assert _ROOM_HTML.count("await captureRoomDiagramPng()") == 1
        assert 'view="iso"' in inspect.getsource(RoomPage._start_generate_standee)
        # 角色落在椅子/床/沙发上时直接坐/躺在座面或床面上（不再被 hit.wall 踢到地板外）
        assert 'if (hit.kind === "chair") return { x: hit.x, y: hit.y, z: 22 };' in SCENE_JS
        assert 'if (hit.kind === "bed") return { x: hit.x, y: hit.y + 0.03, z: 30 };' in SCENE_JS
        # 日志方法必须为 self.comm.log（而非不存在的 _log）
        assert "self.comm._log(" not in inspect.getsource(RoomPage._start_room_snapshot)
        assert "self.comm.log(" in inspect.getsource(RoomPage._start_room_snapshot)
        assert "self.comm._log(" not in inspect.getsource(RoomPage._start_generate_standee)
        assert "self.comm.log(" in inspect.getsource(RoomPage._start_generate_standee)
        # 生成场景成功后不再写入日志列表
        assert '"snapshot", caption' not in inspect.getsource(RoomPage._start_room_snapshot)
        # 忽略历史图时必须跳过全部历史参考（含 light_sibling）
        assert 'mode == "light_sibling" or not ignore_history' not in inspect.getsource(RoomPage._start_room_snapshot)
        assert 'if vstore and not ignore_history:' in inspect.getsource(RoomPage._start_room_snapshot)
        # 前端不再依赖 WebView2 会静默拦掉的 window.confirm / window.prompt，且瞬时导出双视图 PNG 直传生图模型
        assert "window.confirm(" not in _ROOM_HTML and "window.prompt(" not in _ROOM_HTML
        assert "captureRoomDiagramPng" in _ROOM_HTML and "room_layout_png" in _ROOM_HTML

        # 前端关键结构断言
        assert 'id="btnPortraitToggle"' in _ROOM_HTML and 'id="portraitResizer"' in _ROOM_HTML
        assert 'id="btnGenStandee"' in _ROOM_HTML and "生成场景" in _ROOM_HTML
        assert "save_snapshot_opts" not in _ROOM_HTML and "fillSnapshotFormats" in _ROOM_HTML
        assert 'id="btnSnapshotResult"' in _ROOM_HTML and "showSnapshotImage" in _ROOM_HTML
        assert "a.anchor ||" in SCENE_JS
        assert "onClickLamp" in _ROOM_HTML and "onClickLamp" in SCENE_JS
        assert pose_bucket("椅子", "看书") == "reading"

    print("room check OK")


if __name__ == "__main__":
    main()
