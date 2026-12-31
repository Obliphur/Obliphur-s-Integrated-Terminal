"""排练楼办公室初版回归检查：后端拓扑/AI 装修/实时状态 + 前端 Playwright 交互验收。"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from orchestra import artifacts, board, meetings, office_design, rehearsal, tasks
from orchestra.__main__ import Desk
from orchestra.hub import Hub


def expect_error(fn, substr):
    try:
        fn()
    except ValueError as exc:
        assert substr in str(exc), f"期望错误包含「{substr}」，实际为：{exc}"
        return
    raise AssertionError(f"期望抛出包含「{substr}」的 ValueError")


def check_team_wardrobe(tmp: Path):
    desk = Desk(tmp / 'TeamWardrobe')
    hub = Hub(desk)
    try:
        building = rehearsal.default_building()
        director = building['floors'][0]['rooms'][0]
        closet = next(i for i in director['items'] if i['kind'] == 'wardrobe')
        assert closet['lane'] == 'back' and not closet['work']
        director['items'].remove(closet)
        building['version'] = 1
        rehearsal.save(desk.folder, building)
        migrated = rehearsal.load(desk.folder)
        assert migrated['floors'][0]['rooms'][0]['items'][-1] == closet
        expect_error(lambda: hub.request(dict(op='office_edit', action='update_item', room_id='director',
                                              item_id=closet['id'], edit_revision=0, work=True)), '工位')
        rehearsal.save(desk.folder, dict(building, version=2))
        assert rehearsal.load(desk.folder)['floors'][0]['rooms'][0]['items'] == director['items']
        assert office_design._demo('摆一座衣柜', director)['actions'][0]['kind'] == 'wardrobe'
        graph = board.initial()
        graph['rooms'][1]['memory'] = '开发工程师'
        hub.request(dict(op='save_board', board=graph))
        desk.save_memories('two', persona='性格活泼，喜欢艺术')
        old = dict(build='slim', hair_style='ponytail', hair_color='#874b62', skin_tone='#efd0b1',
                   eye_style='gentle', headwear='star_clip', accessory='square_glasses')
        migrated['appearances']['one'] = old
        migrated['assignments'] = {key:dict(room='director', facility='') for key in ('one', 'two')}
        key = 'art_' + 'a'*16
        wardrobe = migrated['wardrobe']
        wardrobe['designs'][key] = rehearsal.clean_design(office_design.SAMPLES['outer_style'], 'outer_style')
        wardrobe['suits'] = [dict(name='银扣制服', clothes=dict(outer_style=key, outer_color='#accdda'))]
        wardrobe['people']['one'] = dict(hidden=['top_style:hoodie'], stars=['outer_style:'+key, 'top_style:hoodie'])
        rehearsal.save(desk.folder, migrated)
        base = hub.request(dict(op='office_building'))
        spec = dict(scope='director', board_revision=base['live']['board_revision'], edit_revision=0,
                    mode='uniform', theme='suit:0')
        def preview(**fields):
            return hub.request(dict(spec, op='office_outfits', **fields))
        uniform = preview()
        assert uniform == {i:wardrobe['suits'][0]['clothes'] for i in ('one', 'two')}
        assert set(preview(scope='')) == {'main'} and len(preview(scope='*')) == 3
        assert preview(theme='business')['one'] == preview(theme='business')['two']
        styled = preview(mode='coordinate', theme='casual')
        assert styled['one'] != styled['two'] and styled['one']['top_style'] != 'hoodie'
        assert not styled['one'].keys() & old.keys()
        assert styled != preview(mode='coordinate', theme='casual', variant=1)
        with patch.object(desk, 'persona_snapshot', wraps=desk.persona_snapshot) as read:
            smart = preview(mode='smart')
            assert set(read.call_args.args[0]) == {'one', 'two'} and read.call_count == 1
        with patch.object(desk, '_read_memory_map', side_effect=OSError('忙')):
            assert set(preview(mode='smart')) == {'one', 'two'}
        assert smart == preview(mode='smart') and smart['one']['outer_style'] == key
        assert smart['one']['top_style'] != 'hoodie' and '性格' not in str(smart)
        assert smart['one']['top_color'] != smart['two']['top_color']
        desk.save_memories('two', persona='沉稳，严谨')
        assert preview(mode='smart')['two']['top_color'] != smart['two']['top_color']
        assert rehearsal.load(desk.folder)['appearances'] == {'one':old}
        change = dict(spec, op='office_edit', action='set_outfits', draft=True, outfits=uniform)
        for bad in (dict(one=uniform['one'], main=uniform['two']), dict(one=uniform['one'], two=dict(build='broad')),
                    dict(one=dict(top_style=key)), {}, smart):
            expect_error(lambda: hub.request(dict(change, outfits=bad)), '试穿方案')
        expect_error(lambda: hub.request(dict(change, draft=False)), '草稿')
        expect_error(lambda: hub.request(dict(change, board_revision=-1)), '变化')
        expect_error(lambda: hub.request(dict(change, mode='smart', outfits=smart)), '试穿方案')
        assert not hub.office_drafts
        draft = hub.request(change)
        assert draft['building']['appearances']['one'] == {**old, **uniform['one']}
        assert set(draft['building']['appearances']) == {'one', 'two'}
        def finish(action, view):
            return hub.request(dict(op='office_draft', action=action, draft_id=view['draft_id'],
                                    edit_revision=view['building']['edit_revision']))
        undone = finish('undo', draft)
        assert undone['building']['appearances'] == {'one':old}
        redone = finish('redo', undone)
        assert redone['building']['appearances'] == draft['building']['appearances']
        assert finish('cancel', redone)['building']['appearances'] == {'one':old}
        selected = hub.request(dict(change, outfits={'one':uniform['one']}))
        finish('commit', selected)
        restored = rehearsal.load(desk.folder)
        assert restored['appearances'] == {'one':{**old, **uniform['one']}}
        assert restored['wardrobe'] == wardrobe
        expect_error(lambda: hub.request(change), '变化')
        print('OFFICE TEAM WARDROBE OK')
    finally:
        hub.close()


def check_daily_outfits(tmp: Path):
    desk = Desk(tmp / 'DailyWardrobe')
    hub = Hub(desk)
    try:
        b = rehearsal.default_building()
        b['assignments'] = {eid: dict(room='director', facility='') for eid in ('one', 'two')}
        manual = dict(hair_style='bob', top_style='shirt', build='slim')
        b['appearances']['one'] = manual
        suits = [dict(name=name, clothes=dict(top_style=part)) for name, part in
                 [('蓝', 'hoodie'), ('白', 'sweater'), ('正装', 'blazer'), ('值班', 'vest')]]
        b['wardrobe']['suits'] = suits
        rehearsal.save(desk.folder, b)
        rotation = dict(daily=['蓝', '白'], night=['白', '蓝'], meeting=['正装'], work=['值班'])
        def live():
            return {e['id']: e for e in hub.request(dict(op='office_live'))['employees']}
        assert not any(e.get('outfit') for e in live().values())
        def edit(eid, revision, choices, rows=suits, **kwargs):
            return hub.request(dict(op='office_edit', action='set_appearance', draft=True, employee_id=eid,
                                    edit_revision=revision, appearance=manual if eid=='one' else None,
                                    wardrobe=dict(suits=rows, prefs=dict(rotation=choices)), **kwargs))
        def step(view, action):
            return hub.request(dict(op='office_draft', draft_id=view['draft_id'], action=action,
                                    edit_revision=view['building']['edit_revision']))
        for bad in (dict(daily=['不存在']), dict(daily=['蓝', '蓝']), dict(other=['白']), dict(night=[{}])):
            expect_error(lambda: edit('one', 0, bad), '授权')
        ready = edit('one', 0, rotation)
        assert not live()['one'].get('outfit')
        ready = step(ready, 'undo')
        assert ready['building']['wardrobe']['people'] == {}
        step(step(ready, 'redo'), 'commit')
        building = rehearsal.load(desk.folder)
        assert building['wardrobe']['people']['one']['rotation'] == rotation
        assert building['appearances'] == {'one': manual}
        assert 'outfit' not in live()['two']
        saved = rehearsal._path(desk.folder).read_bytes()
        def at(when, participants=(), **fields):
            emp = dict({'id':'one', 'room_id':'director'}, **fields)
            tick = time.mktime(time.strptime(when, '%Y-%m-%d %H:%M'))
            rehearsal._daily_outfits(building, [emp], participants, tick)
            return emp.get('outfit')
        day, tomorrow = '2026-12-31 19:59', '2027-01-01 06:00'
        assert at(day) == at(day) and at(day)['scene'] == at(tomorrow)['scene'] == 'daily'
        assert {at(day)['suit'], at(tomorrow)['suit']} == {0, 1}
        assert at('2026-12-31 20:00') == at('2027-01-01 05:59')
        assert at('2026-12-31 23:59')['scene'] == 'night'
        assert at(day, busy=True) == at(day, task_id='t') == dict(scene='work', suit=3)
        assert at(day, {'one'}, busy=True) == dict(scene='meeting', suit=2)
        for blocked in (dict(paused=True), dict(attention_kind='reply'), dict(needs_attention=True), dict(room_id='')):
            assert not at(day, **blocked)
        person = building['wardrobe']['people']['one']
        person['hidden'] = ['top_style:hoodie']
        assert at(day)['suit'] == at(tomorrow)['suit'] == 1
        person['hidden'].append('top_style:sweater')
        assert not at(day)
        person['hidden'] = []
        room = building['floors'][0]['rooms'][0]
        room['items'] = [i for i in room['items'] if i['kind'] != 'wardrobe']
        assert not at(day)
        # 没有会议桌也要按真实参会人切换；会议结束恢复日常，不写入存档。
        normal = live()['one']['outfit']
        record = meetings.create_record(desk.tasks, topic='换装', task_id='', artifact_id='', host_id='one',
                                        participants=[dict(id='one', name='甲')], rounds=1)
        assert live()['one']['outfit'] == dict(scene='meeting', suit=2)
        meetings.update_record(desk.tasks, record['id'], status='已结束')
        assert live()['one']['outfit'] == normal
        desk.paused = True
        assert not live()['one'].get('outfit')
        desk.paused = False
        assert rehearsal._path(desk.folder).read_bytes() == saved
        # 公共套装重排不影响授权，替换或移除时不能让别人的授权串到新衣服上。
        shifted = edit('two', 1, {}, suits[::-1])
        choice = next(e['outfit'] for e in shifted['live']['employees'] if e['id']=='one')
        assert suits[::-1][choice['suit']] == suits[normal['suit']]
        step(shifted, 'cancel')
        replaced = edit('two', 1, {}, [dict(name='蓝', clothes=dict(top_style='shirt'))])
        assert 'rotation' not in replaced['building']['wardrobe']['people']['one']
        step(replaced, 'cancel')
        spec = dict(mode='uniform', scope='director', theme='suit:2', edit_revision=1,
                    board_revision=hub.request(dict(op='office_live'))['board_revision'])
        batch = hub.request(dict(spec, op='office_edit', action='set_outfits', draft=True,
                                 outfits={'one': suits[2]['clothes']}))
        assert batch['building']['wardrobe']['people']['one']['rotation_paused']
        assert not any(e.get('outfit') for e in batch['live']['employees'])
        step(batch, 'cancel')
        assert live()['one']['outfit'] == normal
        step(edit('one', 1, {}), 'commit')
        assert 'rotation' not in rehearsal.load(desk.folder)['wardrobe']['people']['one']
        print('OFFICE DAILY OUTFITS OK')
    finally:
        hub.close()


def check_design_batch(tmp: Path):
    hub = Hub(Desk(tmp / 'DesignBatch'))
    try:
        slots = list(office_design.SAMPLES)
        rows = [dict(slot=k, design=office_design.SAMPLES[k]) for k in slots]
        ref = dict(mime='image/png', data='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        spec = dict(op='office_outfit', profile='oit:vision', slots=slots, images=[ref, ref])
        baseline = hub.request(dict(op='office_building'))['building']
        with patch.object(hub.main.catalog, 'resolve', return_value={'model':'mock'}) as resolve, \
                patch.object(office_design.engine, 'turn') as turn:
            turn.return_value = (json.dumps(dict(garments=rows[::-1])), None, None)
            result = hub.request(spec)
            turn.assert_called_once()
            chat, prompt, _, ctx = turn.call_args.args
            assert not chat['agent'] and not ctx['tools'] and ctx['profile']['_strict_vision']
            assert ctx['images'] == [(base64.b64decode(ref['data']), 'image/png')]*2
            assert ref['data'] not in prompt and json.loads(prompt)['requested_slots'] == slots
            batch = result['garments']
            assert [r['slot'] for r in batch] == slots
            designs = {r['clothes'][r['slot']]:r['design'] for r in batch}
            assert len(designs) == len(slots) == 6
            for row in batch:
                color = rehearsal.DESIGN_COLORS[row['slot']]
                assert set(row['clothes']) == {row['slot'], color} and row['clothes'][color] == row['design']['color']
            # 单件与现有搭配使用相同的图像通道，不能将图片内容混进请求文字。
            single = dict(op='office_outfit', profile='oit:vision', images=[ref], description='参考图')
            turn.return_value = (json.dumps(office_design.SAMPLE_TOP), None, None)
            assert hub.request(dict(single, original=True))['design'] == office_design.SAMPLE_TOP
            assert len(turn.call_args.args[3]['images']) == 1
            turn.return_value = ('{"top_style":"shirt","hair_style":"bob"}', None, None)
            assert hub.request(single)['clothes'] == dict(top_style='shirt')
            assert len(turn.call_args.args[3]['images']) == 1
            for broken, label in [(rows[:-1], '不完整'), (rows[:-1]+[rows[0]], '重复'),
                                  (rows[:-1]+[dict(slot='hair_style')], '额外'),
                                  (rows[:-1]+[dict(rows[-1], design=dict(rows[-1]['design'], rim=8))], '图案坐标')]:
                turn.return_value = (json.dumps(dict(garments=broken)), None, None)
                expect_error(lambda: hub.request(spec), label)
            turn.reset_mock()
            for invalid in ([], ['hair_style'], ['top_style']*2, [{}], 'top_style'):
                expect_error(lambda: hub.request(dict(spec, slots=invalid)), '原创部位')
            for images in ([ref]*4, [dict(ref, data='!!')], [dict(ref, mime='image/jpeg')], [dict(ref, data='YQ==')]):
                expect_error(lambda: hub.request(dict(spec, images=images)), '参考图')
            expect_error(lambda: hub.request(dict(spec, profile='demo')), '离线')
            for config in ({'preset':'claude_code'}, {'supports_vision':False}):
                resolve.return_value = config
                expect_error(lambda: hub.request(spec), '不支持参考图')
            turn.assert_not_called()
        assert hub.request(dict(op='office_building'))['building'] == baseline
        patch_all = {k:v for row in batch for k,v in row['clothes'].items()}
        draft = hub.request(dict(op='office_edit', draft=True, action='set_appearance', employee_id='one',
                                 edit_revision=baseline['edit_revision'], appearance=patch_all,
                                 wardrobe=dict(suits=[], prefs={}, designs=designs)))
        assert draft['building']['wardrobe']['designs'] == designs
        assert ref['data'] not in json.dumps(draft)
        undone = hub.request(dict(op='office_draft', action='undo', draft_id=draft['draft_id'],
                                  edit_revision=draft['building']['edit_revision']))
        assert not undone['building']['wardrobe']['designs']
        assert not undone['building']['appearances']
        print('OFFICE DESIGN BATCH OK')
    finally:
        hub.close()


def check_backend(tmp: Path):
    hub = Hub(Desk(tmp / "Orchestra"))
    try:
        # 1. 默认建筑仅 1 层 1 间「主管办公室」，无自动建房、无自动排人
        data = hub.request({"op": "office_building"})
        b = data["building"]
        assert len(b["floors"]) == 1 and len(b["floors"][0]["rooms"]) == 1
        director = b["floors"][0]["rooms"][0]
        assert director["id"] == "director" and director["name"] == "主管办公室" and director["locked"] is True
        assert b["assignments"] == {}
        unassigned = set(data["live"]["unassigned_ids"])
        assert {"main", "one", "two"}.issubset(unassigned), f"初始成员应均未入驻：{unassigned}"

        # 2. 手动加楼层、加房间、调整顺序、拆除保护
        rev = b["edit_revision"]
        data = hub.request({"op": "office_edit", "action": "add_floor", "position": "top", "edit_revision": rev})
        b = data["building"]
        assert len(b["floors"]) == 2 and b["floors"][0]["label"] == "2F" and b["floors"][1]["label"] == "1F"
        top_fid = b["floors"][0]["id"]

        data = hub.request({
            "op": "office_edit", "action": "add_room", "floor_id": top_fid,
            "name": "开发部门", "template": "office", "slots": 10, "edit_revision": b["edit_revision"],
        })
        b = data["building"]
        dev_room = b["floors"][0]["rooms"][0]
        assert dev_room["name"] == "开发部门" and dev_room["slots"] == 10

        # 乐观锁校验
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "add_floor", "edit_revision": rev}),
            "布局已更新",
        )
        # 主管室不可拆
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "demolish_room", "room_id": "director", "edit_revision": b["edit_revision"]}),
            "不可拆除",
        )

        # 3. 工位绑定与保护、双轨重叠拦截
        work_item = next(it for it in dev_room["items"] if it["work"])
        data = hub.request({
            "op": "office_edit", "action": "assign_employee",
            "employee_id": "one", "room_id": dev_room["id"], "facility": work_item["id"],
            "edit_revision": b["edit_revision"],
        })
        b = data["building"]
        assert "one" not in data["live"]["unassigned_ids"]
        assert b["assignments"]["one"] == {"room": dev_room["id"], "facility": work_item["id"]}

        # 已绑定工位不可删除、不可取消 work 属性
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "remove_item", "room_id": dev_room["id"], "item_id": work_item["id"], "edit_revision": b["edit_revision"]}),
            "已绑定",
        )
        # 同轨重叠拦截
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "add_item", "room_id": dev_room["id"], "kind": "plant", "slot": work_item["slot"], "edit_revision": b["edit_revision"]}),
            "重叠",
        )
        # 未传 force_unassign 不可拆除有常驻员工的房间
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "demolish_room", "room_id": dev_room["id"], "edit_revision": b["edit_revision"]}),
            "常驻员工",
        )

        outfit = dict(outer_style="trench", outer_color="#abcdef", shoe_style="boots",
                      shoe_color="#121314", bottom_style="pleated", accessory="round_glasses",
                      headwear="headphones", neckwear="badge")
        assert rehearsal._clean_appearance(dict(outfit, hair_color="url(x)", top_style="bad")) == outfit
        assert rehearsal._clean_appearance({"skin_tone": "#FFFFFF", "top_color": "#fff"}) is None

        assert rehearsal.clean_outfit(dict(outfit, build="broad", hair_style="short")) == outfit
        assert not rehearsal.clean_outfit({"accessory": "badge", "top_color": "url(x)"})
        demo = hub.request(dict(op="office_outfit", profile="demo", description="休闲裙装"))
        assert demo["clothes"]["bottom_style"] == "pleated"
        expect_error(lambda: hub.request(dict(op="office_outfit", profile="demo", description=" ")), "服装需求")

        with patch.object(hub.main.catalog, "resolve", return_value={"model": "mock"}), patch.object(
                office_design.engine, "turn", return_value=('{"top_color":"#ABCDEF","build":"slim"}', None, None)) as turn:
            plan = hub.request(dict(op="office_outfit", profile="oit:test", description="换上装颜色",
                                    current=dict(build="regular", top_style="shirt")))
            assert plan == {"clothes": {"top_color": "#abcdef"}}
            assert json.loads(turn.call_args.args[1])["current"] == {"top_style": "shirt"}

            spec = dict(op="office_outfit", profile="oit:test", original=True, description="飞鸟上装")
            for bad in (dict(color="url(x)"), dict(waist=True), dict(back=[]),
                        dict(front=[["#112233", 0, 1, 2, 2, 21, 7]]),
                        dict(front=[["#112233", 0, 0, 1, 1, 2, 2]])):
                turn.return_value = (json.dumps(dict(office_design.SAMPLE_TOP, **bad)), None, None)
                expect_error(lambda: hub.request(spec), "图案坐标")
            turn.return_value = (json.dumps(office_design.SAMPLE_TOP), None, None)
            generated = hub.request(spec)
            key = generated["clothes"]["top_style"]
            assert generated["design"] == office_design.SAMPLE_TOP
            originals = {"top_style": generated}
            for slot, sample in office_design.SAMPLES.items():
                if slot == "top_style":
                    continue
                turn.return_value = (json.dumps(sample), None, None)
                trial = hub.request(dict(spec, slot=slot))
                assert trial["design"] == dict(sample, slot=slot)
                assert trial["clothes"][rehearsal.DESIGN_COLORS[slot]] == sample["color"]
                assert set(trial["clothes"]) == {slot, rehearsal.DESIGN_COLORS[slot]}
                assert json.loads(turn.call_args.args[1])["example"] == sample
                originals[slot] = trial
            for slot, bad in [("outer_style", dict(opening=0)), ("outer_style", dict(slot="top_style")),
                              ("bottom_style", dict(cut="coat")), ("bottom_style", dict(length=20)),
                              ("accessory", dict(rim=True)), ("headwear", dict(back=[])),
                              ("neckwear", dict(color="#112233")), ("neckwear", dict(front=[["url(x)",0,0,1,1,2,0]]))]:
                turn.return_value = (json.dumps(dict(office_design.SAMPLES[slot], **bad)), None, None)
                expect_error(lambda: hub.request(dict(spec, slot=slot)), "图案坐标")
            turn.reset_mock()
            expect_error(lambda: hub.request(dict(spec, slot="hair_style")), "类别")
            turn.assert_not_called()
            assert not rehearsal.load(hub.desk("default").folder)["wardrobe"]["designs"]

        # 4. 分件外观白名单校验与持久化
        data = hub.request({
            "op": "office_edit", "action": "set_appearance",
            "employee_id": "one",
            "wardrobe": dict(suits=[dict(name="通勤", clothes=dict(outfit, build="slim"))],
                             prefs=dict(hidden=["outer_style:jacket", "fake"], stars=["shoe_style:boots"])),
            "appearance": {"hair_style": "ponytail", "hair_color": "#3a4f7a", "accessory": "star_clip", "invalid_key": "x"},
            "edit_revision": b["edit_revision"],
        })
        b = data["building"]
        assert b["appearances"]["one"] == {"hair_style": "ponytail", "hair_color": "#3a4f7a", "accessory": "star_clip"}

        stored = rehearsal.load(hub.desk("default").folder)["wardrobe"]
        assert stored["suits"] == [dict(name="通勤", clothes=outfit)]
        assert stored["people"] == {"one": dict(hidden=["outer_style:jacket"], stars=["shoe_style:boots"])}

        custom = generated["clothes"]
        prefs = dict(stars=["top_style:" + key], hidden=[])
        saved = dict(designs={key: generated["design"]}, suits=[dict(name="飞鸟", clothes=custom)], prefs=prefs)
        b = hub.request(dict(op="office_edit", action="set_appearance", employee_id="one",
                             appearance=custom, wardrobe=saved, edit_revision=b["edit_revision"]))["building"]
        restored = rehearsal.load(hub.desk("default").folder)
        assert restored["appearances"]["one"] == custom
        assert restored["wardrobe"]["people"]["one"] == prefs
        assert restored["wardrobe"]["designs"] == saved["designs"]
        assert restored["wardrobe"]["suits"] == saved["suits"]

        # 无 slot 的旧上装与新裁片混搭，颜色、跨员工共享和个人收藏分别持久化。
        designs = {row["clothes"][slot]: row["design"] for slot, row in originals.items()}
        full = {k: v for row in originals.values() for k, v in row["clothes"].items()}
        full.update(neckwear_color="#ccbbaa", headwear_color="#eeddcc", accessory_color="#ddeeff")
        assert not rehearsal.clean_outfit({"outer_style": key, "accessory": full["headwear"],
                                           "top_style": full["outer_style"]}, designs)
        public = [dict(name="夜航", clothes=full)]
        fav = sorted(slot+":"+full[slot] for slot in originals)
        change = dict(op="office_edit", action="set_appearance", employee_id="two", appearance=full,
                      edit_revision=b["edit_revision"])
        broken = dict(designs={full["accessory"]: dict(originals["accessory"]["design"], radius=999)},
                      suits=[], prefs={})
        expect_error(lambda: hub.request(dict(change, wardrobe=broken)), "未通过校验")
        edit = dict(designs=designs, suits=public, prefs=dict(hidden=["outer_style:"+key], stars=fav))
        b = hub.request(dict(change, wardrobe=edit))["building"]
        restored = rehearsal.load(hub.desk("default").folder)
        assert restored["appearances"]["two"] == full and restored["appearances"]["one"] == custom
        assert restored["wardrobe"] == dict(designs=designs, suits=public,
                                             people=dict(one=prefs, two=dict(hidden=[], stars=fav)))

        # 移除是在同一事务中释放名额，不能破坏他人穿着、收藏或公共套装。
        remove = dict(op="office_edit", action="set_appearance", employee_id="one", appearance=custom,
                      edit_revision=b["edit_revision"], wardrobe=dict(removed=[full["accessory"]], suits=[], prefs=prefs))
        expect_error(lambda: hub.request(remove), "穿着")
        remove.update(employee_id="two", appearance=None)
        remove["wardrobe"]["suits"] = public
        expect_error(lambda: hub.request(remove), "公共套装")
        remove["wardrobe"].update(suits=[], prefs=dict(stars=fav))
        expect_error(lambda: hub.request(remove), "收藏")
        remove["wardrobe"]["prefs"] = dict(hidden=fav)
        draft = hub.request(dict(remove, draft=True))
        assert full["accessory"] not in draft["building"]["wardrobe"]["designs"]
        assert "accessory:"+full["accessory"] not in draft["building"]["wardrobe"]["people"]["two"]["hidden"]
        hub.request(dict(op="office_draft", action="cancel", draft_id=draft["draft_id"],
                         edit_revision=draft["building"]["edit_revision"]))
        assert rehearsal.load(hub.desk("default").folder)["wardrobe"]["designs"] == designs

        # 5. 实时状态细分 + 未入驻员工异常穿透
        desk = hub.desk("default")
        desk.states["t_approval"] = {
            "id": "t_approval", "target": "two", "active": "two",
            "status": "等待授权", "title": "写入配置", "finished": False,
            "approval": {"id": "ap_1", "title": "写入", "detail": "x"},
            "room_states": {"two": {"kind": "waiting_user", "op": "等待授权"}},
        }
        desk.states["t_err"] = {
            "id": "t_err", "target": "one", "active": "one",
            "status": "失败", "title": "构建报错", "finished": False,
            "room_states": {"one": {"kind": "error", "op": "失败"}},
        }
        live = hub.request({"op": "office_live"})
        emp_map = {e["id"]: e for e in live["employees"]}
        assert emp_map["two"]["attention_kind"] == "approval" and emp_map["two"]["room_id"] == ""
        assert not emp_map['one']['needs_attention'] and not emp_map['one']['task_id']
        assert not any(a['task_id']=='t_err' for a in live['attention_items'])
        desk.states['t_err']['uncertain'] = True
        assert next(e for e in hub.request({'op':'office_live'})['employees'] if e['id']=='one')['attention_kind']=='error'
        assert any(a["employee_id"] == "two" and a["kind"] == "approval" for a in live["attention_items"]), "未入驻员工的异常必须穿透到全局待处理"

        desk.states["t_approval"].update(finished=True, status="已完成")
        done = next(e for e in hub.request({"op": "office_live"})["employees"] if e["id"] == "two")
        assert not done["approval_id"] and not done["task_id"] and done["completed_task"]["id"] == "t_approval"
        desk.states["t_approval"]["status"] = "已取消"
        assert not next(e for e in hub.request({"op": "office_live"})["employees"] if e["id"] == "two")["completed_task"]

        # 等待只关联真实子节点，不能把同一员工的其他任务当作阻塞项。
        nodes = [
            dict(id="p", source="main", target="one", message="汇总", state="等待并行子任务",
                 waiting_batch=["a", "b"], waiting_since=time.time() - 40,
                 stall_state=dict(level=2, repeats=2, reason="重复查询已完成子任务")),
            dict(id="a", target="main", parent="p", state="已完成"),
            dict(id="b", target="two", parent="p", state="执行中", live_op="读取 · 提纲", recent_ops=["搜索代码"]),
        ]
        signals, _ = tasks.compute_room_states(dict(id="j", nodes=nodes, status="执行中"))
        desk.states.clear()
        desk.states["j"] = dict(id="j", target="one", active="two", status="执行中", title="汇总",
                                created=time.time() - 200, room_states=signals)
        employees = {e["id"]: e for e in hub.request({"op": "office_live"})["employees"]}
        boss = employees["one"]
        assert boss["waiting_on"] == ["two"] and boss["waiting_targets"][0]["settled"]
        assert 39 <= boss["wait_seconds"] < 60 and boss["stall_count"] == 3
        assert employees["two"]["activity"] == "read" and employees["two"]["recent_ops"] == ["搜索代码"]
        signals["one"]["waiting_targets"][1]["state"] = "已完成"
        fresh = next(e for e in hub.request({"op": "office_live"})["employees"] if e["id"] == "one")
        assert fresh["waiting_on"] == [] and fresh["wait_seconds"] is None
        assert fresh["work_label"] == "等待汇总"
        desk.states.clear()
        for rid in ("one", "two"):
            artifacts.create(desk.tasks, task_id="j", node_id=rid, room_id=rid, name="成果" + rid, content="正文")
        res = hub.request(dict(op="office_artifacts", room_id=dev_room["id"]))
        assert [r["room"] for r in res["rows"]] == ["one"] and "content" not in res["rows"][0]
        assert len(hub.request(dict(op="office_artifacts", room_id="director"))["rows"]) == 2
        expect_error(lambda: hub.request(dict(op="office_artifacts", room_id="missing")), "房间不存在")

        # 6. AI 装修离线演示：预览不落盘 → 应用落盘且保护已绑定工位
        before_room = copy_room = next(r for r in b["floors"][0]["rooms"] if r["id"] == dev_room["id"])
        pv = hub.request({
            "op": "office_design", "room_id": dev_room["id"],
            "edit_revision": b["edit_revision"], "profile": "demo",
            "description": "暖木咖啡风，添置一盆绿植和沙发",
        })
        assert pv["token"] and pv["summary"]
        assert any(it["id"] == work_item["id"] for it in pv["room"]["items"])
        # 未 apply 前磁盘数据不变
        loaded_before = rehearsal.load(desk.folder)
        _, disk_room = rehearsal.find_room(loaded_before, dev_room["id"])
        assert disk_room["items"] == before_room["items"]

        applied = hub.request({
            "op": "office_apply_design", "room_id": dev_room["id"],
            "edit_revision": b["edit_revision"], "token": pv["token"],
        })
        assert applied["building"]["edit_revision"] == b["edit_revision"] + 1
        _, after_room = rehearsal.find_room(applied["building"], dev_room["id"])
        assert after_room["style"]["lighting"] == "warm"
        # 一次性 token 不可重复使用
        expect_error(
            lambda: hub.request({"op": "office_apply_design", "room_id": dev_room["id"], "edit_revision": b["edit_revision"], "token": pv["token"]}),
            "无效或已过期",
        )

        # 7. force_unassign 拆除房间，员工退回未入驻
        res = hub.request({
            "op": "office_edit", "action": "demolish_room",
            "room_id": dev_room["id"], "force_unassign": True,
            "edit_revision": applied["building"]["edit_revision"],
        })
        assert "one" in res["live"]["unassigned_ids"]

        # 7b. 双向新增房间、相邻复制、非空楼层删除保护与 force_demolish
        b2 = res["building"]
        top_fid = b2["floors"][0]["id"]
        r_right = hub.request({
            "op": "office_edit", "action": "add_room", "floor_id": top_fid,
            "name": "右侧房", "template": "empty", "position": "right", "edit_revision": b2["edit_revision"],
        })["building"]
        r_left = hub.request({
            "op": "office_edit", "action": "add_room", "floor_id": top_fid,
            "name": "左侧房", "template": "empty", "position": "left", "edit_revision": r_right["edit_revision"],
        })["building"]
        assert [r["name"] for r in r_left["floors"][0]["rooms"]] == ["左侧房", "右侧房"]
        left_id = r_left["floors"][0]["rooms"][0]["id"]
        r_adj = hub.request({
            "op": "office_edit", "action": "copy_room", "floor_id": top_fid,
            "room_id": left_id, "position": "adjacent", "name": "相邻副本", "edit_revision": r_left["edit_revision"],
        })["building"]
        assert [r["name"] for r in r_adj["floors"][0]["rooms"]] == ["左侧房", "相邻副本", "右侧房"]
        r_emp = hub.request({
            "op": "office_edit", "action": "assign_employee",
            "employee_id": "one", "room_id": left_id, "edit_revision": r_adj["edit_revision"],
        })["building"]
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "remove_floor", "floor_id": top_fid, "edit_revision": r_emp["edit_revision"]}),
            "所有房间",
        )
        director_fid = next(f["id"] for f in r_emp["floors"] if any(r.get("locked") for r in f["rooms"]))
        expect_error(
            lambda: hub.request({"op": "office_edit", "action": "remove_floor", "floor_id": director_fid, "force_demolish": True, "edit_revision": r_emp["edit_revision"]}),
            "主管办公室",
        )
        res = hub.request({
            "op": "office_edit", "action": "remove_floor", "floor_id": top_fid,
            "force_demolish": True, "edit_revision": r_emp["edit_revision"],
        })
        assert len(res["building"]["floors"]) == 1 and "one" in res["live"]["unassigned_ids"]
        # 重建空 2F 供后续草稿测试保持预期结构
        res = hub.request({"op": "office_edit", "action": "add_floor", "position": "top", "edit_revision": res["building"]["edit_revision"]})
        # 两个窗口并发编辑，落后草稿不得覆盖新版本。
        rev = res["building"]["edit_revision"]
        def stage(action, previous=None, **fields):
            return hub.request(dict(op="office_edit", action=action, draft=True,
                                    draft_id=previous["draft_id"] if previous else "",
                                    edit_revision=previous["building"]["edit_revision"] if previous else rev, **fields))

        def finish(view, action):
            return hub.request(dict(op="office_draft", draft_id=view["draft_id"], action=action,
                                    edit_revision=view["building"]["edit_revision"]))

        other = stage("add_floor")
        draft = stage("save_template", room_id="director", name="主管样板")
        draft = stage("use_template", draft, floor_id="f1", template="主管样板", name="新办公室")
        clone = draft["building"]["floors"][-1]["rooms"][-1]
        assert not clone["locked"] and clone["name"] == "新办公室"
        item = clone["items"][0]
        draft = stage("update_item", draft, room_id=clone["id"], item_id=item["id"], fixed=True)
        expect_error(lambda: stage("remove_item", draft, room_id=clone["id"], item_id=item["id"]), "解锁")
        assert hub.request(dict(op="office_building"))["building"]["edit_revision"] == rev
        finish(draft, "commit")
        expect_error(lambda: finish(other, "commit"), "其他窗口")
        saved = finish(other, "cancel")["building"]
        assert "主管样板" in saved["saved_rooms"]
        assert rehearsal.find_room(saved, clone["id"])[1]["items"][0]["fixed"]
        people = res["live"]["employees"]
        saved["assignments"] = {e["id"]:dict(room="director", facility="") for e in people}
        rehearsal._place_in_building(saved, people)
        used = [e["active_facility"] for e in people if e["active_facility"]]
        assert len(used) == len(set(used))
        assert len({e["slot_x"] for e in people}) == len(people)
        for tpl in ("engineering", "library", "design", "archive"):
            layout = rehearsal._template_room(tpl, "sample", tpl)
            for it in layout["items"]:
                rehearsal.check_item_fit(layout, it, exclude_id=it["id"])
        # 休闲动作取决于当前家具，开始工作后不能继续使用休闲点。
        visitor = dict(people[0], busy=False, work_state="idle", activity="", task_id="",
                       needs_attention=False, attention_kind="")
        for kind, pose in (("coffee_bar", "stand_coffee"), ("water_cooler", "stand_water"),
                           ("bookshelf", "stand_read"), ("whiteboard", "stand_write"),
                           ("window", "back"), ("sofa", "sit_idle")):
            point = dict(kind=kind, id="spot", slot=1, span=2, flip=True, work=False)
            room = dict(id="director", items=[point], slots=6)
            layout = dict(floors=[dict(rooms=[room])], assignments=saved["assignments"])
            rehearsal._place_in_building(layout, [visitor])
            assert visitor["pose"] == pose and visitor["active_facility"] == "spot" and visitor["flip"]
            working = dict(visitor, busy=True, work_state="working")
            rehearsal._place_in_building(layout, [working])
            assert not working["active_facility"] and working["pose"] == "stand_think"
        # 专属工位可短暂离开，任务、暂停和参会优先。固定时间便于跨客户端复现。
        worker = dict(visitor, id="one", paused=False)
        seat = dict(id="desk", kind="workstation", work=True, span=2, slot=0, flip=False)
        water = dict(id="tap", kind="water_cooler", work=False, span=1, slot=4, flip=False)
        office = dict(id="director", slots=6, items=[seat, water])
        hall = rehearsal._template_room("meeting", "hall", "会议室")
        layout = dict(floors=[dict(rooms=[office, hall])],
                      assignments={"one": dict(room="director", facility="desk")})
        original = json.dumps(layout)
        seed = int.from_bytes(b"one", "little") % 65521
        start = (-seed * 73) % (240 + seed % 121)
        rehearsal._place_in_building(layout, [worker], now=start)
        assert worker["break_label"] == "取水" and worker["active_facility"] == "tap"
        assert worker["facility_id"] == "desk"
        for kwargs in (dict(now=start+30), dict(now=start, paused=True), dict(now=start, participants={"one"})):
            rehearsal._place_in_building(layout, [worker], **kwargs)
            assert worker["active_facility"] == "desk" and "break_label" not in worker
        worker.update(busy=True, work_state="working")
        rehearsal._place_in_building(layout, [worker], now=start)
        assert worker["active_facility"] == "desk" and worker["pose"] == "sit_type"
        worker.update(busy=False, work_state="idle")
        guests = [worker] + [dict(worker, id=f"guest{i}") for i in range(5)]
        attendees = [g["id"] for g in guests]
        group = dict(participants=attendees)
        rehearsal._seat_meetings(layout, guests, [group])
        positions = [g["visit"]["slot_x"] for g in guests if "visit" in g]
        assert len(positions) == len(set(positions)) == 4 and group["room_id"] == "hall"
        assert worker["room_id"] == "director" and worker["visit"]["room_id"] == "hall"
        rehearsal._seat_meetings(dict(floors=[dict(rooms=[dict(hall,id="other")])]), guests, [group])
        assert worker["visit"]["room_id"] == "hall"
        assert json.dumps(layout) == original
        rehearsal._place_in_building(layout, [worker], now=start+31)
        assert "visit" not in worker and worker["active_facility"] == "desk"
        record = meetings.create_record(desk.tasks, topic="位置验收", task_id="", artifact_id="",
                                        host_id="one", participants=[dict(id="one", name="甲")], rounds=1)
        assert any(m["id"] == record["id"] for m in rehearsal._collaboration(desk)["meetings"])
        meetings.update_record(desk.tasks, record["id"], status="已结束")
        assert not any(m["id"] == record["id"] for m in rehearsal._collaboration(desk)["meetings"])
        # 无家具、只有一个休闲点和有专属工位的员工都要能换位，主管办公室不接待闲逛。
        empty = dict(id="empty", slots=6, items=[])
        wander = dict(floors=[dict(rooms=[office, hall, empty])])
        for home in ("empty", "hall"):
            walker = dict(worker, room_id=home, slot_x=2.5)
            locations = set()
            for tick in range(160):
                rehearsal._daily_walks(wander, [walker], set(), tick)
                pos = walker.get("outing", walker)
                locations.add((pos["room_id"], pos["slot_x"]))
            assert {rid for rid, x in locations} == {"hall", "empty"} and len(locations) >= 4
            for overrides in (dict(busy=True), dict(paused=True), dict(task_id="new"), dict(needs_attention=True)):
                member = dict(walker, **overrides)
                for tick in range(0, 100, 5):
                    rehearsal._daily_walks(wander, [member], set(), tick)
                    assert "outing" not in member
        # 相同节点号在不同任务中的送达记录不能串线。
        with desk.tasks.open() as db:
            for task, room, sender, kind in (("alpha", "one", "main", "delivered"),
                                             ("beta", "two", "three", "delivered"),
                                             ("alpha", "main", "主管", "progress_report"),
                                             ("alpha", "one", "员工", "subtask_done")):
                db.execute("INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)",
                           (task+kind, task, room, sender, kind, "", "shared", time.time()))
        progress, delivery = rehearsal._collaboration(desk)["events"][-2:]
        assert (progress["sender"], progress["target"]) == ("one", "main")
        assert delivery["target"] == "main"
        # 高密度站位和离职残留分配不得修改原始布局。
        crowd = [dict(people[0], id=f"test{i}", busy=True) for i in range(100)]
        saved["assignments"].update({e["id"]: dict(room="director", facility="") for e in crowd})
        original = json.dumps(saved)
        summary, missing = rehearsal._place_in_building(saved, crowd)
        assert summary["director"]["count"] == 100 and not missing
        positions = [e["slot_x"] for e in crowd]
        rehearsal._place_in_building(saved, crowd)
        assert positions == [e["slot_x"] for e in crowd] and json.dumps(saved) == original
        print("OFFICE BACKEND OK")
    finally:
        hub.close()


def check_frontend(tmp: Path):
    node = shutil.which("node")
    if not node:
        print("OFFICE FRONTEND SKIP (no node)")
        return
    env = dict(os.environ, TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp))
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = os.pathsep.join(filter(None, [env.get("NODE_PATH"), str(modules)]))
    pw = subprocess.run([node, "-e", "require('playwright')"], cwd=ROOT, env=env, capture_output=True)
    if pw.returncode != 0:
        raise AssertionError("未找到 playwright 模块")

    hub = Hub(Desk(tmp / "OrchestraUI"))
    try:
        graph = board.initial()
        for employee in graph["rooms"][1:]:
            employee.update(profile="demo", policy="always")
        hub.request(dict(op="save_board", board=graph))
        # 时间线夹具不启动工作线程，派发和交付必须沿相反方向。
        desk = hub.desk("default")
        snapshot = json.dumps(dict(nodes=[dict(id="child", source="main", target="one")]))
        with desk.tasks.open() as db:
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?)", ("office-demo",1,1,100,snapshot))
            for i,(room,actor,kind) in enumerate([("one","main","delivered"),("one","员工 01","subtask_done")]):
                db.execute("INSERT INTO timeline VALUES(?,?,?,?,?,?,?,?)",
                           (str(i),"office-demo",room,actor,kind,"测试事件"+str(i),"child",100+i*30))
        signals = rehearsal._collaboration(desk)["events"]
        assert signals[-1]["target"] == "main" and signals[-1]["room"] == "one"
        events = hub.request(dict(op="office_replay",task="office-demo"))
        assert [(e["room"],e["target"]) for e in events] == [("main","one"),("one","main")]
        with subprocess.Popen(
            ["node", str(Path(__file__).with_suffix(".js"))],
            cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8",
        ) as proc:
            cycles = int(env.get("OFFICE_CYCLES") or 0)
            soak = int(env.get("OFFICE_SOAK_SECONDS") or 0) if cycles else 0
            timer = threading.Timer(90 + soak + cycles // 100, proc.kill)
            timer.start()
            try:
                for line in proc.stdout:
                    seq, req = json.loads(line)
                    try:
                        out = {"id": seq, "data": hub.request(req)}
                    except Exception as exc:
                        out = {"id": seq, "error": str(exc)}
                    proc.stdin.write(json.dumps(out) + "\n")
                    proc.stdin.flush()
                if proc.wait():
                    raise RuntimeError("排练楼前端验收失败")
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        print("OFFICE FRONTEND OK")
    finally:
        hub.close()


def main():
    with tempfile.TemporaryDirectory(prefix="rh_check_") as td:
        tmp = Path(td)
        check_team_wardrobe(tmp)
        check_daily_outfits(tmp)
        check_design_batch(tmp)
        check_backend(tmp)
        check_frontend(tmp)
    print("ORCHESTRA OFFICE OK")


if __name__ == "__main__":
    main()
