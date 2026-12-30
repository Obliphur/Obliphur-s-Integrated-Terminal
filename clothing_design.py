"""排练楼和小屋共用的服装裁片与视觉参数协议，不依赖宿主或存档。"""
import json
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


def valid_design_slots(slots):
    return (isinstance(slots, list) and 1 <= len(slots) <= len(DESIGN_BRIEFS)
            and all(isinstance(slot, str) and slot in DESIGN_BRIEFS for slot in slots)
            and len(slots) == len(set(slots)))


def parse_design_reply(raw, kind, max_reply):
    if not isinstance(raw, str) or not 0 < len(raw) <= max_reply:
        raise ValueError(f"{kind}模型回复为空或过长")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    try:
        return json.loads(cleaned)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"未获得有效{kind}方案，请重新生成") from exc


def original_designs(slots, text, generate, *, batch):
    """由宿主提供一次模型调用；单件传原始裁片，套装按所选顺序整体校验。"""
    first = slots[0]
    rules = []
    examples = []
    for slot in slots:
        label, brief = DESIGN_BRIEFS[slot]
        ranges = '、'.join(f'{key} {lo}~{hi}' for key, lo, hi in DESIGN_RANGES.get(slot, ()))
        rules.append(f'{slot}（{label}）：{brief}' + (f'版型参数取整数：{ranges}。' if ranges else ''))
        examples.append(dict(slot=slot, design=SAMPLES[slot]))
    prompt = ('为固定比例的都市小人原创服装，仅输出与 example 结构相同的 JSON。'
              '每件 name 为 1 至 24 字款名，color 为可染底色，所有颜色使用 #RRGGBB。'
              'front 正面，示例有 back 时必须绘制背面。每面画 1~12 层非零面积多边形，'
              '每层为 [颜色,x1,y1,x2,y2,...]，3~16 个顶点，左上角原点，整数 x 0~20、y 0~16。'
              '用大色块表现细节。不要照抄示例，不要生成 SVG、链接、人物或场景。' + '\n'.join(rules))
    data = dict(description=text, example=SAMPLES[first])
    if batch:
        prompt += '统一整套配色和纹样，garments 中每个 requested_slots 部位给出一件，不得遗漏或重复。'
        data.update(requested_slots=slots, example=dict(garments=examples))
    kind = '多部位原创服装' if batch else '原创' + DESIGN_BRIEFS[first][0]
    raw = generate(prompt, data, kind, min(64000, 16000 * len(slots)))
    results = {first: raw}
    if batch:
        rows = raw.get('garments') if isinstance(raw, dict) else None
        if not isinstance(rows, list) or len(rows) != len(slots):
            raise ValueError('多部位设计不完整，请重新生成')
        results = {}
        for row in rows:
            if not isinstance(row, dict) or row.get('slot') not in slots or row['slot'] in results:
                raise ValueError('多部位结果含重复或额外的服装类别')
            results[row['slot']] = row.get('design')
    designs = {}
    for slot in slots:
        design = clean_design(results[slot], slot)
        if not design:
            raise ValueError(f'{DESIGN_BRIEFS[slot][0]}的版型、颜色或图案坐标无效，请重新生成')
        designs[slot] = design
    return designs
