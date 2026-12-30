"""公共衣柜：本地生成可重放的团队试穿方案，不改动员工记忆或办公室。"""
import re
from zlib import crc32

from . import rehearsal
from .board import require


# 每组的首款为制服，其他版型供同风格搭配选择。配色顺序与衣片一致。
STYLES = {
    "business": (("shirt", "vest", "blazer"), ("jacket", "trench"), ("straight", "wide"),
                 ("loafers", "boots"), ("#e1e9f1", "#354960", "#293748", "#222934")),
    "creative": (("sweater", "vest", "shirt"), ("cardigan", "none", "trench"), ("wide", "pleated", "straight"),
                 ("boots", "sneakers"), ("#edddc5", "#815b76", "#514252", "#684138")),
    "casual": (("hoodie", "sweater", "shirt"), ("none", "cardigan", "jacket"), ("straight", "wide"),
               ("sneakers", "loafers"), ("#4a807c", "#b3c5bf", "#314255", "#e4e6ed")),
}
PARTS = ("top_style", "outer_style", "bottom_style", "shoe_style")
COLORS = ("top_color", "outer_color", "bottom_color", "shoe_color")


def _uniform(style):
    *pieces, palette = STYLES[style]
    return dict(zip(PARTS, (p[0] for p in pieces)), **dict(zip(COLORS, palette)),
                neckwear="tie" if style == "business" else "none", neckwear_color="#944b57",
                accessory="none", headwear="none")


def _mix(base, accent, weight):
    return "#" + "".join(f"{round(int(base[i:i+2],16)*(1-weight) + int(accent[i:i+2],16)*weight):02x}"
                         for i in (1, 3, 5))


def _style(person, personality, supervisor, room):
    job = person["name"] + " " + person.get("memory", "")
    if supervisor or re.search("主管|经理|总监|法务|财务|商务|审计", job):
        return "business"
    if re.search("设计|美术|画师|创意|文案|音乐|策划", job):
        return "creative"
    if re.search("工程|开发|技术|程序|运维|测试", job):
        return "casual"
    if re.search("严谨|沉稳|冷静|正式", personality):
        return "business"
    if re.search("活泼|浪漫|艺术|优雅", personality):
        return "creative"
    if re.search("随和|休闲|运动|轻松", personality):
        return "casual"
    return {"warm": "creative", "cool": "casual", "dim": "business"}.get(room.get("lighting"), "casual")


def _coordinate(wardrobe, person, style, variant, room=None, personality=""):
    eid = person["id"]
    prefs = wardrobe["people"].get(eid, {})
    hidden, stars = set(prefs.get("hidden", [])), prefs.get("stars", [])
    smart = room is not None
    seed = crc32((eid + ":" + person["color"]).encode())
    *pieces, palette = STYLES[style]
    accent = (room or {}).get("accent", palette[0])
    if re.search("沉稳|冷静|内敛|低调", personality):
        accent = _mix(accent, "#23324a", .52)
    elif re.search("活泼|开朗|热情|明快", personality):
        accent = _mix(accent, "#ffce87", .48)
    outfit = {}
    for i, (part, color, choices) in enumerate(zip(PARTS, COLORS, pieces)):
        preferred = [key.split(":", 1)[1] for key in stars if key.startswith(part + ":") and key not in hidden]
        if not smart:
            preferred = [value for value in preferred if value in choices]
        available = [v for v in choices if f"{part}:{v}" not in hidden]
        pool = preferred or available or [v for v in rehearsal.OUTFIT_OPTIONS[part] if f"{part}:{v}" not in hidden]
        if not pool:
            continue  # 整类都被归档，原样保留。
        value = pool[((seed >> (5*i)) + variant) % len(pool)]
        outfit[part] = value
        base = wardrobe["designs"].get(value, {}).get("color", palette[i])
        tint = accent if smart else ("#f0ece1" if seed & 1 else "#182b42")
        amount = (.32 if i < 2 else .12) if smart else .06 + (seed % 5) * .025
        outfit[color] = _mix(base, tint, amount)
    if smart:
        for part in ("headwear", "neckwear", "accessory"):
            favored = [k.split(":", 1)[1] for k in stars if k.startswith(part + ":") and k not in hidden]
            if not favored:
                continue
            item = favored[(seed+variant) % len(favored)]
            outfit[part] = item
            if item in wardrobe["designs"]:
                outfit[rehearsal.DESIGN_COLORS[part]] = wardrobe["designs"][item]["color"]
    return outfit


def preview(desk, graph, building, req):
    """按常驻房间限定范围。只返回衣物差量，不向界面或外部模型传送人设文本。"""
    require(type(req.get("edit_revision")) is int and req["edit_revision"] == building["edit_revision"]
            and type(req.get("board_revision")) is int and req["board_revision"] == graph.get("revision", 0),
            "办公室或员工已变化，请重新打开衣柜")
    scope, mode, theme = req.get("scope"), req.get("mode"), req.get("theme")
    variant = req.get("variant", 0)
    rooms = {r["id"]: r["style"] for _, r in rehearsal.all_rooms(building)}
    require(isinstance(scope, str) and (scope in ("*", "") or scope in rooms), "请选择有效部门")
    require(mode in ("uniform", "coordinate", "smart") and type(variant) is int and 0 <= variant <= 9999,
            "搭配方式无效")
    wardrobe = building["wardrobe"]
    uniform = None
    if mode == "uniform" and isinstance(theme, str) and re.fullmatch(r"suit:\d{1,2}", theme):
        index = int(theme[5:])
        require(index < len(wardrobe["suits"]), "公共套装已变化")
        uniform = wardrobe["suits"][index]["clothes"]
    elif mode != "smart":
        require(isinstance(theme, str) and theme in STYLES, "请选择搭配风格")
        if mode == "uniform":
            uniform = _uniform(theme)
    members = {p["id"]: p for p in graph["rooms"] if not p.get("portal")
               and scope in ("*", building["assignments"].get(p["id"], {}).get("room", ""))}
    if mode == "smart":
        supervisors = {r["source"] for r in graph.get("relations", []) if "supervise" in r.get("actions", [])}
        try:
            memories = desk.persona_snapshot(members)
        except (OSError, ValueError):
            memories = {}  # 记忆暂不可读时仍可参考职责、人设标识和办公室。
    result = {}
    for eid, person in members.items():
        if mode == "smart":
            rid = building["assignments"].get(eid, {}).get("room", "")
            personality = person.get("persona", "") + " " + memories.get(eid, "")
            supervisor = eid == "main" or person.get("delegate") or eid in supervisors
            room = rooms.get(rid, {})
            style = _style(person, personality, supervisor, room)
            clothes = _coordinate(wardrobe, person, style, variant, room, personality)
        else:
            clothes = uniform or _coordinate(wardrobe, person, theme, variant)
        if clothes:
            result[eid] = clothes
    return result
