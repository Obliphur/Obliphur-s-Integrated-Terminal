"""排练楼 AI 装修：仅生成受限的横版双轨家具与风格操作。

预览保存在内存中，应用时校验 edit_revision、房间快照未变及已绑定工位保护。
"""
import copy
import json
import re
import secrets
import time

from . import board, engine, rehearsal, scheduler
from .board import require
from .profiles import CLI

PROMPT = """你是横版建筑剖面办公室室内设计师。按用户需求只返回 JSON，不要代码块标记、链接或说明文字：
{"wall":"#232b38","floor":"#463c34","accent":"#6ea8fe","lighting":"warm","actions":[{"action":"add","kind":"whiteboard","lane":"back","slot":4,"flip":false},{"action":"move","id":"已有可移动家具id","slot":1,"flip":true},{"action":"remove","id":"已有可移动家具id"}]}
规则：
- wall/floor/accent 只能是 6 位十六进制颜色，可省略。
- lighting 只能是 warm、cool 或 dim，可省略。
- actions 最多 14 步；只能 add（目录内家具）、move（movable 为真的已有家具）或 remove（movable 为真的已有家具）。
- 同一房间分为两条轨道：back（后墙装饰轨）和 main（主活动轨）。
- 每件家具占用 [slot, slot + span)，同轨不得重叠且必须在 [0, slots] 范围内。
- 不要移除或修改 movable 为假的已绑定工位。"""


def _protected_items(building, room):
    locked_ids = {
        a.get("facility")
        for a in building["assignments"].values()
        if a["room"] == room["id"] and a.get("facility")
    }
    return locked_ids | {it["id"] for it in room["items"] if it.get("fixed")}


def _suggest(profile, ref, graph, stop, folder, description, room, locked_ids):
    provider = CLI.get(profile.get("preset"), "api")
    require(provider != "agy", "此客户端无法隔离宿主工具，请使用 API、Codex、Claude 或离线演示")
    items = [
        {
            "id": it["id"], "kind": it["kind"], "label": it["label"],
            "lane": it["lane"], "slot": it["slot"], "span": it["span"],
            "flip": it["flip"], "work": it["work"],
            "movable": it["id"] not in locked_ids,
        }
        for it in room["items"]
    ]
    catalog = {
        k: {"label": v["label"], "lane": v["lane"], "span": v["span"], "work": v["work"]}
        for k, v in rehearsal.CATALOG.items()
    }
    data = {
        "description": description,
        "room_name": room["name"],
        "slots": room["slots"],
        "style": room["style"],
        "items": items,
        "catalog": catalog,
    }
    return _generate(profile, ref, graph, stop, folder, provider, PROMPT, data, "装修")


def _generate(profile, ref, graph, stop, folder, provider, prompt, data, kind):
    model = profile.get("model", "")
    chat = {"provider": provider, "model": "" if model == "订阅模型" else model,
            "agent": False, "history": [], "memory": prompt}
    ctx = {"bridge": False, "tools": {}, "profile": profile, "timeout": 120}
    with scheduler.acquire(scheduler.identity(ref, provider, profile), scheduler.limit(graph, ref), stop, 120):
        try:
            raw, _, _ = engine.turn(chat, json.dumps(data, ensure_ascii=False), folder / "empty", ctx)
        except Exception as exc:
            raise ValueError(f"{kind}模型调用失败，请在模型配置中测试连接") from exc
    require(isinstance(raw, str) and 0 < len(raw) <= 16000, f"{kind}模型回复为空或过长")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    try:
        return json.loads(cleaned)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"未获得有效{kind}方案，请重新生成") from exc


SAMPLE_TOP = {
    "name": "暮蓝飞鸟", "color": "#243855", "waist": 8, "hem": 11, "length": 17,
    "front": [["#508595", 0, 0, 20, 0, 20, 3, 10, 10, 0, 3],
              ["#ffe1a1", 0, 3, 10, 9, 20, 3, 20, 4, 10, 11, 0, 4],
              ["#faf3de", 5, 4, 10, 6, 15, 4, 10, 9],
              ["#508595", 0, 14, 20, 14, 20, 16, 0, 16]],
    "back": [["#508595", 0, 0, 20, 0, 20, 5, 0, 5],
             ["#ffe1a1", 2, 5, 10, 8, 18, 5, 13, 10, 10, 13, 7, 10]],
}


# 仅传递数值、色块与版型；开襟、裤腿、镜片等需要留空的区域由渲染层保证。
SAMPLES = {
    "top_style": SAMPLE_TOP,
    "outer_style": {
        "name": "银扣夜航", "color": "#374152", "waist": 10, "hem": 12, "length": 19, "opening": 3,
        "front": [["#65728a", 2, 0, 8, 0, 7, 10, 4, 5, 6, 4],
                  ["#65728a", 18, 0, 12, 0, 13, 10, 16, 5, 14, 4],
                  *[["#ede8d7", x, y, x+2, y, x+2, y+1, x, y+1] for x in (4, 14) for y in (9, 12)]],
        "back": [["#526079", 0, 0, 20, 0, 20, 4, 10, 6, 0, 4],
                 ["#a1aec4", 1, 10, 19, 10, 19, 11, 1, 11]],
    },
    "bottom_style": {
        "name": "落日格裙", "color": "#8c4755", "cut": "skirt", "hem": 11, "length": 8,
        "front": [["#572f48", 0, 0, 20, 0, 20, 5, 0, 5],
                  ["#d58b7b", 4, 0, 6, 0, 6, 16, 4, 16], ["#eaca9b", 0, 11, 20, 11, 20, 13, 0, 13]],
        "back": [["#572f48", 9, 0, 11, 0, 11, 16, 9, 16], ["#eaca9b", 0, 11, 20, 11, 20, 13, 0, 13]],
    },
    "headwear": {
        "name": "海盐贝雷帽", "color": "#567e91", "cut": "hat",
        "front": [["#567e91", 0, 9, 2, 5, 13, 0, 18, 3, 20, 9, 17, 15, 3, 15],
                  ["#294663", 2, 12, 18, 12, 17, 16, 3, 16], ["#ffe1a1", 13, 6, 15, 9, 13, 12, 11, 9]],
        "back": [["#567e91", 0, 9, 2, 4, 9, 0, 17, 3, 20, 9, 17, 15, 3, 15],
                 ["#294663", 2, 12, 18, 12, 17, 16, 3, 16]],
    },
    "neckwear": {
        "name": "金羽胸针", "color": "#edbd65", "cut": "pin",
        "front": [["#edbd65", 1, 16, 4, 6, 10, 2, 19, 0, 16, 6, 10, 8, 14, 8, 9, 12, 4, 13],
                  ["#fff4cd", 1, 16, 6, 8, 16, 3, 7, 10]],
    },
    "accessory": {
        "name": "琥珀眉框", "color": "#73402c", "radius": 3, "rim": 1,
        "front": [["#edaf54", 0, 0, 20, 0, 20, 5, 13, 3, 7, 3, 0, 5]],
    },
}
SAMPLE_PANTS = {
    "name": "极夜侧线裤", "color": "#273957", "cut": "pants", "hem": 8, "length": 11,
    "front": [["#69b2bc", 1, 0, 5, 0, 5, 16, 1, 16], ["#e1e9db", 0, 12, 20, 12, 20, 14, 0, 14]],
    "back": [["#69b2bc", 1, 0, 5, 0, 5, 16, 1, 16]],
}
DESIGN_BRIEFS = {
    "top_style": ("上装", "waist 为腰半宽，hem 为下摆半宽，length 为衣长。"),
    "outer_style": ("外套", "waist 为腰半宽，hem 为下摆半宽，length 为衣长，opening 为开襟半宽。"
                    "前片中央 x=10 左右各 opening 格露出内搭，翻领、纽扣安排在两侧。"),
    "bottom_style": ("下装", "cut 选 pants 裤装或 skirt 半裙，hem 为总半宽，length 为长度。"
                     "裤装按单条裤腿设计，x=0 在外侧，另一腿镜像；裙装为整片。下半部更显眼。"),
    "headwear": ("头饰", "cut 选 hat 帽子或 clip 发饰。首层多边形勾勒整个轮廓，填色必须与 color 一致。"),
    "neckwear": ("胸饰", "cut 选 pin 胸针或 collar 领饰。首层多边形勾勒整个轮廓，填色必须与 color 一致。"),
    "accessory": ("眼镜", "radius 为圆角，rim 为框宽。front 只画单个镜框的装饰，自动镜像、镂空镜片。"),
}


def _original(hub, ref, profile, graph, folder, slot, text):
    require(isinstance(slot, str) and slot in DESIGN_BRIEFS, "不支持的原创单品类别")
    label, brief = DESIGN_BRIEFS[slot]
    example = SAMPLES[slot]
    if ref == "demo":
        result = SAMPLE_PANTS if slot == "bottom_style" and "裤" in text else example
    else:
        provider = CLI.get(profile.get("preset"), "api")
        require(provider in ("api", "codex", "claude"), "请选择支持的设计模型")
        ranges = "、".join(f"{field} {lo}~{hi}" for field, lo, hi in rehearsal.DESIGN_RANGES.get(slot, ()))
        sides = "front 和 back 分别为正反面" if "back" in example else "只画正面 front"
        prompt = (f"为都市小人原创一件{label}，仅输出与示例结构相同的 JSON。name 为 1 至 24 字款名，"
                  f"color 是可染底色，所有颜色必须为 #RRGGBB。{brief}"
                  + (f"版型参数取整数：{ranges}。" if ranges else "")
                  + f"{sides}，每面设计 1~12 层非零面积多边形，每层为 [颜色,x1,y1,x2,y2,...]，"
                  "3~16 个顶点，左上角原点，整数 x 0~20、y 0~16。用高对比大色块表现设计。不要照抄示例。")
        result = _generate(profile, ref, graph, hub.stop, folder, provider, prompt,
                           dict(description=text, example=example), "原创" + label)
    design = rehearsal.clean_design(result, slot)
    require(design, f"{label}的版型、颜色或图案坐标无效，请重新生成")
    key = "art_" + secrets.token_hex(8)
    return dict(design=design, clothes={slot: key, rehearsal.DESIGN_COLORS[slot]: design["color"]})


def outfit(hub, req):
    """仅返回试穿参数，不修改办公室或员工。"""
    text, ref = req.get("description"), req.get("profile")
    require(isinstance(text, str) and 0 < len(text.strip()) <= 600, "请填写不超过 600 字的服装需求")
    require(isinstance(ref, str) and (ref == "demo" or ref.startswith("oit:")), "请选择服装设计模型")
    profile = graph = None
    with hub.lock:
        folder = hub.desk(req.get("canvas", "default")).folder
        if ref != "demo":
            profile = dict(hub.main.catalog.resolve(ref))
            graph = board.load(folder)
    if req.get("original") is True:
        return _original(hub, ref, profile, graph, folder, req.get("slot", "top_style"), text.strip())
    if ref == "demo":
        result = dict(top_style="shirt", top_color="#edeff4", outer_style="trench",
                      outer_color="#455469", bottom_style="straight", shoe_style="boots", neckwear="tie")
        if "休闲" in text or "运动" in text:
            result.update(top_style="hoodie", outer_style="none", shoe_style="sneakers", neckwear="none")
        if "裙" in text:
            result["bottom_style"] = "pleated"
    else:
        provider = CLI.get(profile.get("preset"), "api")
        require(provider in ("api", "codex", "claude"), "请选择支持的设计模型")
        prompt = ("你是都市服装搭配师。只返回单层 JSON 对象，例如 "
                  '{"outer_style":"trench","outer_color":"#35465d"}。只使用 options 中的字段和枚举，'
                  "颜色可用任意 #RRGGBB。单件需求只改指定部位，整套需求协调配色和配饰。")
        data = dict(description=text.strip(), current=rehearsal.clean_outfit(req.get("current")),
                    options=rehearsal.OUTFIT_OPTIONS)
        result = _generate(profile, ref, graph, hub.stop, folder, provider, prompt, data, "服装")
    clothes = rehearsal.clean_outfit(result)
    require(clothes, "没有可试穿的服装参数，请重新生成")
    return {"clothes": clothes}


def _demo(description, room):
    """离线演示模式：按关键词匹配冷暖灯光与常见家具，不调用外部模型。"""
    cool = bool(re.search("蓝|冷|科技|简洁|清爽", description))
    dim = bool(re.search("暗|柔|夜|安静|沉静", description))
    warm = bool(re.search("暖|木|咖啡|放松|温馨|复古", description))
    if cool:
        plan = {"wall": "#1d2a3a", "floor": "#353c47", "accent": "#4a9eff", "lighting": "cool"}
    elif warm:
        plan = {"wall": "#2d2623", "floor": "#544133", "accent": "#d99b38", "lighting": "warm"}
    else:
        plan = {"wall": "#242c3b", "floor": "#453b35", "accent": "#7c6ae6", "lighting": "dim" if dim else "warm"}
    if dim:
        plan["lighting"] = "dim"
    actions = []
    pairs = [
        ("绿植|盆栽|植物", "plant"),
        ("沙发|休息", "sofa"),
        ("咖啡|茶水|吧台", "coffee_bar"),
        ("饮水", "water_cooler"),
        ("白板|黑板", "whiteboard"),
        ("书架|资料", "bookshelf"),
        ("文件柜|档案", "file_cabinet"),
        ("衣柜|衣橱|更衣柜", "wardrobe"),
        ("窗|采光", "window"),
        ("机柜|服务器", "server_rack"),
        ("画|装饰", "art_frame"),
        ("灯", "floor_lamp"),
        ("会议桌|开会", "meeting_table"),
        ("工位|电脑", "workstation"),
    ]
    matched = [kind for pat, kind in pairs if re.search(pat, description)]
    if not matched and not re.search("只改|只调|配色|墙|地板|灯光", description):
        matched = ["plant", "art_frame"]
    existing_kinds = {it["kind"] for it in room["items"]}
    for kind in matched:
        if kind in existing_kinds and kind not in ("plant", "workstation", "art_frame"):
            continue
        spec = rehearsal.CATALOG[kind]
        actions.append({"action": "add", "kind": kind, "lane": spec["lane"], "slot": 0, "flip": False})
    if actions:
        plan["actions"] = actions
    return plan


def _compile(room, plan, locked_ids):
    require(isinstance(plan, dict) and set(plan) <= {"wall", "floor", "accent", "lighting", "actions"},
            "装修方案包含不支持的字段")
    next_room = copy.deepcopy(room)
    summary = []
    for key, label in (("wall", "墙面"), ("floor", "地板"), ("accent", "门牌色条")):
        if key in plan:
            color = plan[key]
            require(isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color), f"{label}颜色无效")
            next_room["style"][key] = color.lower()
            summary.append(f"{label} {color.lower()}")
    if "lighting" in plan:
        require(plan["lighting"] in rehearsal.LIGHTINGS, "灯光模式无效")
        next_room["style"]["lighting"] = plan["lighting"]
        summary.append("灯光 " + {"warm": "暖光", "cool": "冷光", "dim": "柔暗"}[plan["lighting"]])

    actions = plan.get("actions", [])
    require(isinstance(actions, list) and len(actions) <= 14, "每次最多调整 14 件家具")
    for op in actions:
        require(isinstance(op, dict) and op.get("action") in ("add", "move", "remove"), "仅支持新增、移动或移除家具")
        act = op["action"]
        if act == "remove":
            iid = op.get("id")
            it = next((i for i in next_room["items"] if i["id"] == iid), None)
            if not it or iid in locked_ids:
                continue
            next_room["items"].remove(it)
            summary.append("移除" + it["label"])
        elif act == "move":
            iid = op.get("id")
            it = next((i for i in next_room["items"] if i["id"] == iid), None)
            if not it or iid in locked_ids:
                continue
            prefer = int(op.get("slot", it["slot"])) if isinstance(op.get("slot"), (int, float)) else it["slot"]
            slot = rehearsal.find_free_slot(next_room["items"], it["lane"], it["span"], next_room["slots"], prefer, exclude_id=iid)
            if slot is None:
                continue
            it["slot"] = slot
            if "flip" in op:
                it["flip"] = bool(op["flip"])
            summary.append("移动" + it["label"])
        else:
            kind = op.get("kind")
            if kind not in rehearsal.CATALOG or len(next_room["items"]) >= rehearsal.MAX_ITEMS_PER_ROOM:
                continue
            spec = rehearsal.CATALOG[kind]
            prefer = int(op.get("slot", 0)) if isinstance(op.get("slot"), (int, float)) else 0
            slot = rehearsal.find_free_slot(next_room["items"], spec["lane"], spec["span"], next_room["slots"], prefer)
            if slot is None:
                continue
            next_room["items"].append(rehearsal._make_item(kind, slot, flip=bool(op.get("flip", False))))
            summary.append("添置" + spec["label"])

    require(summary, "未生成可执行的装修改动，请换一种描述或扩大房间宽度")
    return next_room, "；".join(summary)


def preview(hub, req):
    key = req.get("canvas", "default")
    room_id = req.get("room_id") or req.get("room")
    revision = req.get("edit_revision")
    text = req.get("description")
    ref = req.get("profile")
    require(isinstance(text, str) and 0 < len(text.strip()) <= 1500, "请填写不超过 1500 字的装修需求")
    require(isinstance(ref, str) and (ref == "demo" or ref.startswith("oit:")), "请选择装修模型")
    with hub.lock:
        desk = hub.desk(key)
        building = rehearsal.draft_view(hub, key, req)
        require(type(revision) is int and revision == building["edit_revision"], "排练楼已更新，请重新生成方案")
        _, room = rehearsal.find_room(building, room_id)
        require(room is not None, "装修房间不存在")
        graph = board.load(desk.folder)
        profile = None if ref == "demo" else dict(hub.main.catalog.resolve(ref))
        original = copy.deepcopy(room)
        locked_ids = _protected_items(building, room)
        folder = desk.folder

    plan = (_demo(text, original) if profile is None else
            _suggest(profile, ref, graph, hub.stop, folder, text.strip(), original, locked_ids))
    next_room, summary = _compile(original, plan, locked_ids)
    token = secrets.token_urlsafe(24)
    with hub.lock:
        latest = rehearsal.draft_view(hub, key, req)
        require(latest["edit_revision"] == revision, "排练楼已更新，请重新生成方案")
        _, latest_room = rehearsal.find_room(latest, room_id)
        require(latest_room == original, "房间已更新，请重新生成方案")
        cache = hub.office_previews
        while len(cache) >= 16:
            cache.pop(next(iter(cache)))
        cache[token] = (key, room_id, revision, time.monotonic() + 600, original, next_room, req.get("draft_id"))
    return {"room": next_room, "summary": summary, "token": token}


def apply(hub, req):
    key = req.get("canvas", "default")
    room_id = req.get("room_id") or req.get("room")
    revision = req.get("edit_revision")
    token = req.get("token")
    with hub.lock:
        entry = hub.office_previews.get(token) if isinstance(token, str) else None
        require(entry and entry[6] == req.get("draft_id") and entry[:3] == (key, room_id, revision) and entry[3] > time.monotonic(),
                "装修预览无效或已过期，请重新生成")
        original, next_room = entry[4], entry[5]
        desk = hub.desk(key)
        building = rehearsal.draft_view(hub, key, req)
        require(building["edit_revision"] == revision, "排练楼已更新，请重新生成方案")
        _, cur_room = rehearsal.find_room(building, room_id)
        require(cur_room == original, "房间布局已变更，请重新生成方案")
        locked_ids = _protected_items(building, cur_room)
        cur_ids = {it["id"] for it in next_room["items"] if it.get("work") or it.get("fixed")}
        require(locked_ids <= cur_ids, "已绑定的工位受到保护，无法应用此方案")
        cur_room["style"] = next_room["style"]
        cur_room["items"] = next_room["items"]
        building["edit_revision"] += 1
        if req.get("draft") or req.get("draft_id"):
            data = rehearsal.stage(hub, key, req, building)
            del hub.office_previews[token]
            return data
        rehearsal.save(desk.folder, building)
        del hub.office_previews[token]
        return rehearsal.building_payload(hub, key)
