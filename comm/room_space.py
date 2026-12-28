"""房间空间约定。平面坐标按房间归一化，高度与尺寸偏移用米。"""
import math
from .room_materials import COLORS, valid_color, palette, PROTOCOL as COLOR_PROTOCOL

ROOM_M = 5.2
ROOM_SIDES = (4., ROOM_M, 7.8, 10.4)


def room_side(layout):
    """方形地面边长（米）；旧布局与未识别的尺寸沿用标准间。"""
    m = layout.get('room_m') if isinstance(layout, dict) else None
    return float(m) if m in ROOM_SIDES else ROOM_M


def size_hint(room_m):
    m = room_side({'room_m': room_m})
    return (f'\n房间实际为 {m:g} × {m:g} 米，边长固定。x/y/w/h 均按边长归一化，'
            f'例如一米宽的家具 w={1/m:.3f}；门口与常用通道至少留 {0.72/m:.3f} 的宽度。')

ISO = dict(ox=410, oy=164, hw=320, hh=168, pixelsPerMetre=50)


def metres(x, y, z=0., *, room_m=ROOM_M):
    """平面按房间归一化，高度始终以米计。"""
    return x * room_m, y * room_m, z


def normalized(x, y, z=0., *, room_m=ROOM_M):
    return x / room_m, y / room_m, z


def blocks_floor(item):
    return (item.get('kind') not in ('wall', 'door', 'window', 'board', 'rug', 'carpet', 'marking')
            and item.get('space', {}).get('collision', True) is not False)

HEIGHTS = {"wardrobe": 2.1, "bookshelf": 1.85, "cabinet": .82, "piano": 1.25,
           "desk": .76, "table": .48, "chair": .88, "bed": .55, "sofa": .86,
           "door": 2.15, "window": 2.12, "board": 1.72}
SURFACES = {"chair": .495, "sofa": .47, "bed": .55, "desk": .76, "table": .48,
            "cabinet": .82, "piano": 1.25}
POSES = {"bed": ("lie", "sit", "recline"), "sofa": ("sit", "lean"),
         "chair": ("sit",), "piano": ("sit",)}
MATERIALS = ("wood", "fabric", "metal", "stone", "glass", "leather")
PROTOCOL = """
每件设施可含 rot（正面朝南为0，朝西90，朝北180，朝东270）。新型家具使用 kind=custom，并在该 layout.items 元素内加
"space":{"geometry":"seat","height":1.05,"surface":0.46,"poses":["sit","lean","recline"],"capacity":1,"material":"fabric","collision":true,"anchor":[0.5,0.5]}。
geometry 选 seat、bed、table、block。height 为总高，surface 为水平支撑面离地高度，单位米。
poses 依用途选 sit 坐、lean 倚靠、recline 半躺、lie 平躺，首项为默认；仅长床面可平躺，桌面和普通物件用空列表。
anchor 是占地内横纵比例的交互点。保留已有设施的 space 参数。""" + COLOR_PROTOCOL


def number(value, default, low, high):
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return round(max(low, min(n, high)), 3) if math.isfinite(n) else default


def normalize_space(item, raw=None):
    raw = raw if isinstance(raw, dict) else {}
    name = str(item.get("label") or "")
    role = str(raw.get("geometry") or "")
    if role not in ("seat", "bed", "table", "block"):
        role = ("bed" if any(k in name for k in ("床", "卧榻")) else
                "seat" if any(k in name for k in ("椅", "凳", "沙发", "秋千", "座", "坐垫")) else
                "table" if any(k in name for k in ("桌", "台", "几")) else "block")
    seat = role in ("bed", "seat")
    z = number(raw.get("surface"), {"bed": .55, "seat": .47, "table": .76, "block": .9}[role],
               .15, .85 if seat else 2.3)
    height = number(raw.get("height"), max(z, 1.) if seat and '凳' not in name else z, z, 2.6)
    if not seat:
        z = height
    choices = raw.get("poses")
    allowed = ["sit", "lean", "recline"]
    if role == "bed" and max(item.get("w", 0), item.get("h", 0)) >= .3:
        allowed.append("lie")
    poses = list(dict.fromkeys(p for p in choices[:8] if p in allowed)) if isinstance(choices, list) else []
    anchor = raw.get("anchor")
    if not isinstance(anchor, list) or len(anchor) != 2:
        anchor = [.5, .5]
    material = str(raw.get("material") or "")
    if material not in MATERIALS:
        material = "fabric" if seat else "wood"
    return dict(geometry=role, height=height, surface=z, poses=(poses or [allowed[-1] if "lie" in allowed else "sit"]) if seat else [],
                capacity=int(number(raw.get("capacity"), 1, 1, 6)), collision=raw.get("collision") is not False,
                material=material, color=valid_color(raw.get("color"), COLORS[material]),
                anchor=[number(v, .5, .25, .75) for v in anchor])


def spatial_item(item):
    """为旧布局和新家具提供同一套投影语义，原始设施及其点击动作保持不变。"""
    k = item.get("kind")
    if k != "custom":
        return item
    spec = normalize_space(item, item.get("space"))
    role = spec["geometry"]
    kind = {"bed": "bed", "seat": "sofa" if spec["capacity"] > 1 else "chair",
            "table": "table", "block": "custom"}[role]
    return dict(item, kind=kind, space=spec)


def surface(item):
    return item.get("space", {}).get("surface", SURFACES.get(item.get("kind"), 0.))


def height(item):
    return item.get("space", {}).get("height", HEIGHTS.get(item.get("kind"), 1.))


def poses(item):
    return item.get("space", {}).get("poses", POSES.get(item.get("kind"), ()))


def blocks(spec):
    """局部盒体，前四项为平面边界，后两项为离地高度。"""
    role, z, top = spec["geometry"], spec["surface"], spec["height"]
    if role == "block":
        return [[0, 1, 0, 1, 0, top]]
    boxes = [[0, 1, 0, 1, max(0, z-.09), z]]
    if role == "bed":
        boxes.append([.04,.96,.04,.96,0,z-.09])
    else:
        boxes.extend([u,u+.08,v,v+.08,0,z-.09] for u in (.04,.88) for v in (.04,.88))
    if top > z:
        boxes.append([0,1,0,.1,z,top])
    return boxes


def choice(item, mode):
    options = poses(item)
    pose, _, look = str(mode or "auto").partition(":")
    if pose in ("down", "up", "left", "right"):
        look, pose = pose, "auto"
    if pose not in options:
        pose = options[0] if options else "stand"
    return pose, look or "auto"


def map_layout(layout):
    """等距图复用与第一人称相同的局部几何。"""
    result = []
    for it in layout.get("items", []):
        if it.get("kind") == "custom":
            spec = normalize_space(it, it.get("space"))
            # SVG 按绘制次序覆盖，必须先画腿/床架，再画座面/桌面，最后是靠背。
            layers = sorted(blocks(spec), key=lambda box: (box[4], box[5]))
            it = dict(it, space=spec, blocks=layers, tint=spec["color"])
        result.append(it)
    return dict(layout, items=result, colors=palette(layout))
