"""排练楼和小屋共用的服装裁片与视觉参数协议，不依赖宿主或存档。"""
import re


# 旧版原创上装没有 slot 字段。版型只允许在对应身体部位的安全范围内变化。
DESIGN_COLORS = {"top_style": "top_color", "outer_style": "outer_color", "bottom_style": "bottom_color",
                 "headwear": "headwear_color", "neckwear": "neckwear_color", "accessory": "accessory_color"}
DESIGN_RANGES = {
    "top_style": (("waist", 8, 11), ("hem", 9, 12), ("length", 15, 19)),
    "outer_style": (("waist", 9, 12), ("hem", 10, 13), ("length", 16, 21), ("opening", 2, 5)),
    "bottom_style": (("hem", 6, 11), ("length", 7, 11)),
    "accessory": (("radius", 1, 4), ("rim", 1, 2)),
}
DESIGN_CUTS = {"bottom_style": ("pants", "skirt"), "headwear": ("hat", "clip"),
               "neckwear": ("pin", "collar")}


def clean_design(raw, slot=None):
    """20×16 网格上的闭合色块，禁止模型提供 SVG、样式或链接。"""
    if not isinstance(raw, dict):
        return None
    if slot is None:
        slot = raw.get("slot", "top_style")
    if not isinstance(slot, str) or slot not in DESIGN_COLORS or raw.get("slot", slot) != slot:
        return None
    name, color = raw.get("name"), raw.get("color")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 24:
        return None
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        return None
    design = dict(name=name.strip(), color=color.lower())
    if slot != "top_style":
        design["slot"] = slot
    if slot in DESIGN_CUTS:
        if raw.get("cut") not in DESIGN_CUTS[slot]:
            return None
        design["cut"] = raw["cut"]
    for key, lo, hi in DESIGN_RANGES.get(slot, ()):
        value = raw.get(key)
        if type(value) is not int or not lo <= value <= hi:
            return None
        design[key] = value
    for side in (("front",) if slot in ("neckwear", "accessory") else ("front", "back")):
        layers = raw.get(side)
        if not isinstance(layers, list) or not 1 <= len(layers) <= 12:
            return None
        design[side] = []
        for layer in layers:
            if not isinstance(layer, list) or not 7 <= len(layer) <= 33 or len(layer) % 2 != 1:
                return None
            ink, *points = layer
            if not isinstance(ink, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", ink):
                return None
            if any(type(v) is not int or not 0 <= v <= (16 if i % 2 else 20)
                   for i, v in enumerate(points)):
                return None
            pairs = list(zip(points[::2], points[1::2]))
            if not sum(x*b-y*a for (x,y),(a,b) in zip(pairs, pairs[1:]+pairs[:1])):
                return None
            design[side].append([ink.lower(), *points])
        if slot in ("headwear", "neckwear") and design[side][0][0] != design["color"]:
            return None
    return design


VISUAL_SLOTS = frozenset(DESIGN_COLORS) | {"sleeve_style", "shoe_style", "socks", "wristwear", "gloves", "bag"}


def clean_visual_spec(raw) -> dict | None:
    """仅保留 v1 可绘制数据；非法外观不影响衣物本身或其穿脱规则。"""
    if not isinstance(raw, dict):
        return None
    version = raw.get("v", 1)
    if type(version) is not int or version != 1:
        return None
    # 排练楼的原始裁片用整数格表示衣长，不能按小屋的比例衣长解读。
    direct = "front" in raw or "back" in raw
    slot = raw.get("slot", "top_style" if direct else None)
    if not isinstance(slot, str) or slot not in VISUAL_SLOTS:
        return None
    spec = dict(v=1, slot=slot)
    if direct or "design" in raw:
        if direct and "design" in raw:
            return None
        design = clean_design(raw if direct else raw["design"], slot)
        # 款名只作展示，不接受标记、URL 或代码片段。
        if not design or not re.fullmatch(r"[\w ·，。、（）「」『』《》—–-]+", design["name"]):
            return None
        spec["design"] = design
    for key in ("color", "trim_color"):
        if key == "trim_color" and key not in raw:
            continue
        value = raw.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            return None
        spec[key] = value.lower()
    for key in ("template", "material", "pattern"):
        if key in raw:
            value = raw[key]
            if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", value):
                return None
            spec[key] = value
    if not direct and "length" in raw:
        length = raw["length"]
        if type(length) not in (int, float) or not 0 <= length <= 1:
            return None
        spec["length"] = length
    return spec
