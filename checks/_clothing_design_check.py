"""共享裁片协议、旧衣物与礼物配装往返；使用内存样本和临时房间，不读写用户存档。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import clothing_design as protocol
from clothing_design import clean_visual_spec
from comm.comm_clothing_design import parse_relationship_clothing
from comm.comm_wardrobe import default_items, formal_items, normalize_items, normalize_outfit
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


def check_room_projection():
    from tempfile import TemporaryDirectory
    from comm.comm_room import RoomStore
    from comm.comm_wardrobe import formal_preset, preset_outfits
    from comm.room_appearance import appearance
    from pages.room_page import RoomPage
    from pages.room_outfit_art import outfit_key

    for actor in ("Claudia.txt", "Charlotte.txt", "Gemina.txt"):
        for suit in (preset_outfits(actor)[1], formal_preset(actor)):
            items = appearance(actor, suit["outfit"])["visuals"]
            assert all(i["fallback"] for i in items)
            assert {"bottom_style", "shoe_style"} <= {i["slot"] for i in items}
            assert not any(i["part"] == "external" for i in items)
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
            assert closed["builtin"] and closed["match"] is None and "closed" in closed["layers"]
            item = s.clothing_locations["user_knight_shirt"]["item"]
            item["visual_spec"] = dict(slot="top_style", color="#ABCDEF", design=office_design.SAMPLE_TOP)
            assert look() == closed  # 隐藏单品不出现在快照，也不影响美术键。
            assert s.clothing_action(rid, "user", dict(action="open", item_id="user_knight_coat"), new_turn=True)["ok"]
            opened = look()
            assert not opened["builtin"] and opened["match"] is None and "closed" not in opened["layers"]
            assert {"knight_shirt", "knight_vest", "knight_tie"} <= set(opened["layers"])
            visual, = opened["visuals"]
            assert visual["color"] == "#abcdef" and visual["partial"] and visual["design"] == office_design.SAMPLE_TOP
            item = s.clothing_locations["user_knight_shirt"]["item"]
            item["visual_spec"]["color"] = "#001122"
            assert look()["artKey"] != opened["artKey"]
            item["visual_spec"]["color"] = "#abcdef"
            s.save()
        finally:
            page.destroy()
        outfit = RoomStore(root).outfit_of("user")
        assert outfit_key("user", outfit) == opened["artKey"]
        assert appearance("user", outfit)["visuals"] == opened["visuals"]


if __name__ == "__main__":
    check_designs()
    check_visuals()
    check_gift()
    check_room_projection()
    print("clothing design OK")
