"""房间固有色和表面属性。材质随布局保存，光照在投影后单独处理。"""
import re

COLORS = {"wood": "#91694B", "fabric": "#637993", "metal": "#929AA0", "stone": "#ACABA3",
          "glass": "#A6C7D5", "leather": "#754F3D", "paint": "#DAD6CE", "rug": "#627590",
          "lacquer": "#302D33"}
MATERIALS = {
    "wood": "opaque satin wood with fine directional grain, subdued highlights",
    "fabric": "opaque matte woven upholstery, visible fibers, soft compression and sewn cushion seams",
    "leather": "opaque pebbled leather, stitched edges and soft grazing highlights",
    "metal": "opaque brushed metal with directional sheen and narrow highlights",
    "stone": "opaque honed stone, fine mineral flecks and diffuse reflections",
    "glass": "transparent glass with clear edges and subtle specular reflections",
    "paint": "opaque matte painted plaster, subtle stipple, diffuse light",
    "rug": "opaque matte low-pile woven textile with a stitched border, no reflections",
    "lacquer": "opaque polished piano lacquer, restrained highlights",
}
FLOORS = {"wood": ("wood", "#654B3A"), "stone": ("stone", "#B8B3AD"),
          "slate": ("stone", "#687581"), "linen": ("fabric", "#CCBC9E")}
PROTOCOL = """
layout.colors 可指定固有色，字段 floor、wall、rug、sofa、wood 均为 #RRGGBB，沿用原布局，勿随光照改变。
自定义家具的 space.material 可选 wood、fabric、stone、metal、leather、glass，space.color 为 #RRGGBB。
地毯贴地，不要把它改成新增的桌子。除非要求更换材质或配色，装修和复核时保留已有设置。"""


def valid_color(value, fallback):
    return value.upper() if isinstance(value, str) and re.fullmatch("#[a-fA-F0-9]{6}", value) else fallback


def palette(layout):
    lounge = layout.get("style") == "lounge"
    floor = FLOORS.get(layout.get("floor_tone"), FLOORS["wood"])[1]
    defaults = dict(floor=floor if lounge or layout.get("floor_tone","wood") != "wood" else "#A47752",
                    wall="#394557" if lounge else COLORS["paint"], rug=COLORS["rug"],
                    sofa=COLORS["fabric"], wood=COLORS["wood"])
    raw = layout.get("colors")
    if isinstance(raw, dict):
        return {k:valid_color(raw.get(k), v) for k,v in defaults.items()}
    return defaults


def finish(item, colors):
    spec = item.get("space")
    if spec:
        mat = spec.get("material","wood")
        return mat, valid_color(spec.get("color"), COLORS[mat])
    kind = item.get("kind")
    if kind == "sofa":
        return "fabric", colors["sofa"]
    if kind == "bed":
        return "fabric", "#7390A7"
    if kind == "piano":
        return "lacquer", COLORS["lacquer"]
    if kind == "window":
        return "glass", COLORS["glass"]
    return "wood", colors["wood"]


def material_notes(layout, items, visible):
    colors = palette(layout)
    lines = []
    if "rug" in visible:
        lines.append(f"Rug {colors['rug']}: {MATERIALS['rug']}. The outlined rectangle is a flat rug "
                     "only 1 cm thick, flush with the floor. No raised rim, legs, glass or tabletop here.")
    if "floor" in visible:
        mat = FLOORS.get(layout.get("floor_tone"), FLOORS["wood"])[0]
        detail = {"wood":"plank flooring with staggered joints", "fabric":"woven linen floor covering",
                  "stone":"stone tile flooring"}[mat]
        lines.append(f"Floor {colors['floor']}: {detail}, " + (MATERIALS[mat] if mat != "fabric" else "matte and opaque"))
    if "wall" in visible:
        lines.append(f"Walls {colors['wall']}: {MATERIALS['paint']}.")
    for i,it in enumerate(items):
        if f"i{i}" not in visible:
            continue
        mat, color = finish(it, colors)
        name = it.get("label") or it.get("token")
        lines.append(f"{name} main finish {color}: {MATERIALS[mat]}.")
    return lines
