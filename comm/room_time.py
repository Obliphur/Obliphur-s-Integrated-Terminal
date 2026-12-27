"""房间光照和描述共用本地时钟，旧存档按现有陈设补齐时段。"""
import datetime
import re


def phase_at(hour=None):
    h = datetime.datetime.now().hour if hour is None else int(hour)
    if 5 <= h < 8:
        return "dawn"
    if 8 <= h < 17:
        return "day"
    if 17 <= h < 19:
        return "dusk"
    return "night"


_TIMES = {
    "dawn": "清晨|晨光|黎明|朝霞|拂晓|初晨|晨曦|朝阳",
    "day": "正午|午后|白昼|烈日|白天|上午|中午|午间",
    "dusk": "黄昏|夕阳|落日|晚霞|傍晚|暮色|日落|余晖",
    "night": "夜色|深夜|夜幕|月光|夜空|夜晚|入夜|夜里|月色|星光|夜深|午夜",
}


def ambience_set(raw, layout):
    items = layout.get("items") or []
    kinds = {it.get("kind") for it in items}
    if "sofa" in kinds:
        texts = ["晨光渐亮，沙发上的织纹也渐渐清晰。", "白天，沙发前的地毯显得格外柔软。",
                 "暮色渐浓，沙发和地毯的颜色也深了些。", "夜深了，沙发前的地毯吸去了脚步声。"]
    elif "desk" in kinds and "window" in kinds:
        texts = ["清晨的微光透过窗户，沿着书桌边缘铺开。", "日光透过窗户，落在整洁的书桌上。",
                 "窗外天色渐暗，书桌上的光也一点点褪去。", "窗外已是夜色，书桌旁静了下来。"]
    else:
        name = next((it.get("label") for it in items if it.get("label") and
                     it.get("kind") not in ("wall","door","window")), "")
        place = name+"旁" if name else "屋里"
        texts = [f"天刚亮，{place}还很安静。", f"白天，{place}的光线柔和而均匀。",
                 f"临近傍晚，{place}的影子渐渐模糊。", f"入夜了，{place}一片安静。"]
    result = dict(zip(_TIMES, texts))
    supplied = raw.get("ambience_by_phase")
    supplied = supplied if isinstance(supplied, dict) else {}
    legacy = str(raw.get("ambience") or "").strip()
    legacy_phase = next((key for key,pattern in _TIMES.items() if re.search(pattern, legacy)), "day")
    for key in result:
        value = supplied.get(key) or (legacy if key == legacy_phase else "")
        if value in ("清晨描写","白天描写","黄昏描写","夜晚描写"):
            continue
        if not isinstance(value, str) or not value.strip():
            continue
        if any(re.search(pattern,value) for other,pattern in _TIMES.items() if other != key):
            continue
        if key == "night" and re.search("阳光|日光|晴空|太阳|灯光|灯火|灯亮|台灯暖|灯下|开着灯|关了灯", value):
            continue
        result[key] = " ".join(value.split())[:120]
    return result


def room_ambience(room, phase=None):
    phase = phase or phase_at()
    texts = room.get("ambience_by_phase") or {}
    return texts.get(phase) or ambience_set(room, room.get("layout") or {})[phase]
