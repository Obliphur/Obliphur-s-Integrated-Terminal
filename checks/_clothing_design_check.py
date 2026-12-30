"""共享裁片协议、旧衣物与礼物配装往返；使用内存样本和临时房间，不读写用户存档。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import clothing_design as protocol
from clothing_design import clean_visual_spec
from comm.comm_clothing_design import parse_relationship_clothing
from comm.comm_wardrobe import (default_items, formal_items, formal_preset, normalize_items,
                                normalize_outfit, preset_outfits)
from comm.room_appearance import appearance
from comm.room_layers import visible
from orchestra import office_design, rehearsal


def check_designs():
    for symbol in ("DESIGN_COLORS", "DESIGN_RANGES", "DESIGN_CUTS", "clean_design"):
        assert getattr(rehearsal, symbol) is getattr(protocol, symbol)
    for slot, raw in office_design.SAMPLES.items():
        design = protocol.clean_design(raw, slot)
        assert design == (raw if slot == "top_style" else dict(raw, slot=slot))
        spec = dict(v=1, slot=slot, color=raw["color"], design=design)
        assert clean_visual_spec(design) == spec
        assert clean_visual_spec(spec) == spec
        assert clean_visual_spec(dict(spec, design=raw)) == spec
        assert clean_visual_spec(dict(spec, slot="bag")) is None
    top = office_design.SAMPLE_TOP
    for invalid in (dict(waist=True), dict(name="a" * 25), dict(name="<svg>"), dict(name="https://a"),
                    dict(front=[["#000000", 0, 0, 2, 2, 3, 3]]), dict(back=[]), dict(back=top["back"] * 7),
                    dict(front=[["#000000", 0, 0, 20, 0, 0, 17]]), dict(front=[["#000000", 0, 0, 21, 0, 0, 16]])):
        assert clean_visual_spec(dict(top, **invalid)) is None
    safe = clean_visual_spec(dict(top, onload="ignored"))
    assert safe["design"] == top and safe["design"]["front"][0] is not top["front"][0]
    assert clean_visual_spec(dict(safe, design=dict(top, slot="outer_style", opening=2, waist=10))) is None


def check_visuals():
    base = dict(slot="outer_style", color="#AAEF09", template="long_coat", trim_color="#AABBCC",
                material="wool", pattern="double_breasted", length=0.85)
    assert clean_visual_spec(dict(base, url="ignored")) == dict(base, v=1, color="#aaef09", trim_color="#aabbcc")
    for slot in protocol.VISUAL_SLOTS:
        for length in (0, 1):
            assert clean_visual_spec(dict(slot=slot, color="#111111", length=length, template="a" * 32))
    for actor in ("user", "Claudia.txt", "Charlotte.txt", "Gemina.txt"):
        old = default_items(actor) + formal_items(actor)
        assert normalize_items(old) == old
    for source in (ROOT / "defaults/clothing_events").glob("*.json"):
        items = json.loads(source.read_text("utf-8"))["items"]
        assert normalize_items(items) == items
    old = default_items("user")
    invalid = [None, [], {}, {"slot": "top_style"}, {"color": "#123456"}]
    invalid.extend(dict(base, **patch) for patch in (
        dict(v=True), dict(v=1.0), dict(v=2), dict(slot=[]), dict(slot="hair_style"),
        dict(color="url(test)"), dict(color="#fff"), dict(trim_color=None), dict(template="a" * 33),
        dict(material="a/b"), dict(pattern="url(x)"), dict(length=False), dict(length=-0.1),
        dict(length=1.1), dict(length=float("nan")), dict(length=float("inf")), dict(design={})
    ))
    for bad in invalid:
        assert clean_visual_spec(bad) is None
        assert normalize_items([dict(old[0], visual_spec=bad)]) == old[:1]


def check_gift():
    payload = json.loads((ROOT / "defaults/clothing_events/silver_oath.json").read_text("utf-8"))
    payload["items"][0]["visual_spec"] = office_design.SAMPLE_TOP
    payload["items"][1]["visual_spec"] = dict(slot="outer_style", color="#aaccFF")
    old = default_items("user")
    gift = parse_relationship_clothing(json.dumps(dict(payload, name="银誓")), "Charlotte.txt", old)["payload"]
    saved = json.loads(json.dumps(gift))
    items = normalize_items(saved["items"])
    assert items == gift["items"] and len(items) == len(payload["items"])
    assert items[0]["id"].startswith("gift_") and items[0]["visual_spec"]["design"] == office_design.SAMPLE_TOP
    assert items[1]["visual_spec"] == dict(v=1, slot="outer_style", color="#aaccff")
    catalog = {item["id"]: item for item in old + items}
    outfit = normalize_outfit(saved["outfit"], catalog)
    assert outfit["body"][1:3] == items[:2]
    assert normalize_outfit(outfit, {}) == outfit
    assert normalize_outfit(outfit, catalog) == outfit


def check_legacy_wardrobe():

    # 常服按原生部件分层；把同件实物换成礼物 ID 后才按名称推断。
    for actor in ("user", "Claudia.txt", "Charlotte.txt", "Gemina.txt"):
        suits = preset_outfits(actor)
        for suit in suits if actor == "user" else suits[:1]:
            outfit = suit["outfit"]
            look = appearance(actor, outfit)
            assert not look["missing"] and "visuals" not in look
            assert look["layers"] and appearance(actor, outfit) == look

    daily = preset_outfits("Gemina.txt")[0]["outfit"]
    copied = {part: [dict(i, id="gift_" + i["id"]) for i in items] for part, items in daily.items()}
    look = appearance("user", copied)
    assert look["missing"] and not look["layers"]
    assert [v["template"] for v in look["visuals"]] == [
        "hairpin", "tee", "cardigan", "headphones", "bag", "bracelet", "skirt", "socks", "sneakers"]

    expected = {
        "morning_andante": ["hat", "glasses", "shirt", "tie", "coat", "bag", "pants"],
        "silver_oath": ["shirt", "coat", "long_coat", "bow", "pants", "boots"],
        "dawn_dusk": ["glasses", "shirt", "tie", "vest", "long_coat", "gloves", "pants", "shoes"],
        "silver_ink": ["shirt", "tie", "vest", "long_coat", "gloves", "pants", "boots"],
        "deep_space_nav": ["glasses", "shirt", "vest", "long_coat", "sleeves", "gloves", "pants", "boots"],
        "stellar_coord": ["glasses", "shirt", "tie", "vest", "long_coat", "gloves", "pants", "shoes"],
    }
    for event, templates in expected.items():
        data = json.loads((ROOT / "defaults/clothing_events" / (event + ".json")).read_text("utf-8"))
        catalog = {i["id"]: i for i in default_items("user") + data["items"]}
        outfit = normalize_outfit(data["outfit"], catalog)
        look = appearance("user", outfit)
        assert look["missing"] and all(v["fallback"] for v in look["visuals"])
        assert [v["template"] for v in look["visuals"]] == templates, event
        if event == "morning_andante":
            shorts = appearance("user", dict(lower_body=[catalog["user_tan_shorts"]]))
            assert shorts["visuals"][0]["template"] == "shorts"


def check_layer_order():
    # 两件同槽外衣：敞开时同时可见，外套扣好后连内搭裁片也不能泄露。
    regions = ["torso", "arm"]
    shirt = dict(id="shirt", name="短袖衬衫", coverage="C", wear_spec=dict(layer=5, regions=regions))
    knit = dict(id="knit", name="开衫", coverage="N", closure="open",
                visual_spec=dict(slot="outer_style", template="cardigan", color="#aaffcc"),
                wear_spec=dict(layer=10, regions=regions, closure=["open", "closed"], occludes={"open": ["arm"]}))
    coat = dict(id="coat", name="灰色大衣（黑色内衬）", coverage="N",
                wear_spec=dict(layer=20, regions=regions, closure=["open", "closed"], default_closure="open",
                               occludes={"open": ["arm"], "closed": regions}))
    outfit = dict(body=[shirt, knit, coat])
    before = json.dumps(outfit)
    rows = appearance("user", outfit)["visuals"]
    assert [v["id"] for v in rows] == [i["id"] for i in visible(outfit)["body"]] == ["shirt", "knit", "coat"]
    assert [(v["template"], v.get("closure"), v.get("partial")) for v in rows] == [
        ("shirt", None, True), ("cardigan", "open", True), ("long_coat", "open", None)]
    assert rows[2]["color"] == "#90959e" and "fallback" not in rows[1]
    assert json.dumps(outfit) == before
    knit["closure"] = "closed"
    middle, outer = appearance("user", outfit)["visuals"]
    assert middle == dict(rows[1], closure="closed") and outer == rows[2]
    coat["closure"] = "closed"
    outer, = appearance("user", outfit)["visuals"]
    assert outer == dict(rows[2], closure="closed")

    # 误带裁片的配对占位和手持物不能冒充新衣层或使完整常服缺件。
    suit = preset_outfits("user")[0]["outfit"]
    before = appearance("user", suit)
    for part, iid in (("feet", "user_forest_pants_feet"), ("external", "user_forest_score_folder")):
        next(i for i in suit[part] if i["id"] == iid)["visual_spec"] = office_design.SAMPLE_TOP
    suit["external"].append(dict(id="prop", name="手持蓝色书包", coverage="N"))
    assert appearance("user", suit) == before


def check_room_projection():
    from tempfile import TemporaryDirectory
    from comm.comm_room import RoomStore
    from pages.room_page import RoomPage

    for actor in ("Claudia.txt", "Charlotte.txt", "Gemina.txt"):
        for suit in (preset_outfits(actor)[1], formal_preset(actor)):
            items = appearance(actor, suit["outfit"])["visuals"]
            assert all(i["fallback"] for i in items)
            assert {"top_style", "bottom_style", "shoe_style"} <= {i["slot"] for i in items}
            assert not any(i["part"] == "external" for i in items)
            assert not any(i["id"].endswith(("_feet", "_train", "_gloves_arms")) for i in items)
    with TemporaryDirectory() as root:
        page = RoomPage(None, None, root)
        try:
            s = page.store
            s.sync_personas([])
            rid = s.current_room_id()
            assert not s.apply_wardrobe_outfit(rid, "user", "preset_knight_daily")

            def look():
                return page._build_web_state()["world"]["actors"]["user"]["appearance"]

            closed = look()
            assert not {"builtin", "match", "artKey"}.intersection(closed) and "closed" in closed["layers"]
            item = s.clothing_locations["user_knight_shirt"]["item"]
            item["visual_spec"] = dict(slot="top_style", color="#ABCDEF", design=office_design.SAMPLE_TOP)
            assert look() == closed  # 隐藏单品不出现在快照，也不影响外观。
            assert s.clothing_action(rid, "user", dict(action="open", item_id="user_knight_coat"), new_turn=True)["ok"]
            opened = look()
            assert "closed" not in opened["layers"]
            assert {"knight_shirt", "knight_vest", "knight_tie"} <= set(opened["layers"])
            visual, = opened["visuals"]
            assert visual["color"] == "#abcdef" and visual["partial"] and visual["design"] == office_design.SAMPLE_TOP
            item = s.clothing_locations["user_knight_shirt"]["item"]
            item["visual_spec"]["color"] = "#001122"
            assert look()["visuals"] != opened["visuals"]
            item["visual_spec"]["color"] = "#abcdef"
            s.save()
        finally:
            page.destroy()
        outfit = RoomStore(root).outfit_of("user")
        assert appearance("user", outfit)["visuals"] == opened["visuals"]


def check_room_design():
    """真实存档事务、试穿和读档，文本模型使用固定返回，任何生图调用都是错误。"""
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from comm.comm_room import RoomStore
    from pages.room_page import RoomPage

    with TemporaryDirectory() as root, patch('ai_assist.generate_image') as image:
        page = RoomPage(None, None, root)
        page._call_on_ui = lambda fn: fn()
        s = page.store
        s.sync_personas([])
        rid = s.current_room_id()
        chat = MagicMock()
        mock = SimpleNamespace(main_profile=lambda: dict(base_url='http://localhost', model='mock'), chat_fn=chat)

        def request(op, **params):
            result = page._handle_web_action(dict(type='garment', op=op, room_id=rid, **params))
            if '_garment_job' in result:
                return result['_garment_job']()
            return result

        def design(slots):
            with patch.object(page, 'comm', mock):
                return request('preview', slots=slots, prompt='暮色主题')

        try:
            slots = list(protocol.SAMPLES)
            assert len(slots) == 6 and not design(slots)['ok']
            s.positions['user'] = '衣柜'
            for invalid in ([], ['wrong'], ['top_style'] * 2, [{}]):
                assert not design(invalid)['ok']
            chat.assert_not_called()
            old = s.action_revision
            chat.return_value = '{}'
            assert not design(slots)['ok']
            chat.return_value = json.dumps(protocol.SAMPLE_TOP)
            cancel = design(['top_style'])['ticket']
            assert request('discard', ticket=cancel)['ok'] and not request('save', ticket=cancel)['ok']
            chat.return_value = json.dumps(dict(garments=[dict(slot=k, design=v) for k, v in protocol.SAMPLES.items()]))
            preview = design(slots)
            assert preview['ok'] and preview['look']['visuals'] and chat.call_count == 3
            assert s.action_revision == old and len(preview['items']) == 6
            keys = [item['id'] for item in preview['items']]
            assert not set(keys).intersection(s.clothing_locations)
            ticket = preview['ticket']
            s.positions['user'] = '房间中央'
            assert not request('save', ticket=ticket)['ok']
            s.positions['user'] = '衣柜'
            assert request('save', ticket=ticket, items=[])['ok']
            assert not request('save', ticket=ticket)['ok'] and s.action_revision == old + 1
            page.store = s = RoomStore(root)
            for item in preview['items']:
                loc = s.clothing_locations[item['id']]
                assert loc['state'] == 'wardrobe' and loc['item']['origin'] == 'room_garment'
                assert loc['item']['visual_spec'] == item['visual_spec']
            assert not request('delete', id='user_forest_shirt')['ok']
            hat = next(x['id'] for x in preview['items'] if x['part'] == 'head')
            for op in ('wear', 'remove'):
                result = s.clothing_action(rid, 'user', dict(action=op, item_id=hat, return_to='wardrobe'), new_turn=True)
                assert result['ok'], result
                if op == 'wear':
                    assert any(x['id'] == hat for x in appearance('user', s.outfit_of('user'))['visuals'])
                    assert not s.save_wardrobe_outfit(rid, 'user', '原创帽子')
                assert not request('delete', id=hat)['ok']
            assert not s.delete_wardrobe_outfit(rid, 'user', s.wardrobe_outfits(rid, 'user')[-1]['id'])
            assert request('delete', id=hat)['ok']
            assert hat not in RoomStore(root).clothing_locations
            image.assert_not_called()
        finally:
            page.destroy()


if __name__ == "__main__":
    check_designs()
    check_visuals()
    check_gift()
    check_legacy_wardrobe()
    check_layer_order()
    check_room_projection()
    check_room_design()
    print("clothing design OK")
