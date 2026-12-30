"""第一人称房间简模。裁剪、深度测试和 PNG 输出只用标准库。"""

from dataclasses import dataclass
from functools import lru_cache
import math
import struct
import zlib
from .room_materials import palette as room_palette, FLOORS
from .room_space import ROOM_M, room_side


HALF_FOV = 32
NEAR = .08


@dataclass(frozen=True)
class Camera:
    eye: tuple
    forward: tuple
    pitch: float
    aspect: float
    half_fov: float = HALF_FOV
    room_m: float = ROOM_M


@dataclass(frozen=True)
class Part:
    key: str
    bounds: tuple
    color: int
    material: str = ""
    vertices: tuple = ()
    faces: tuple = ()


def _clip(points):
    """在透视除法之前裁剪穿过近面的多边形。"""
    out = []
    a = points[-1]
    for b in points:
        if (a[2] >= NEAR) != (b[2] >= NEAR):
            t = (NEAR-a[2]) / (b[2]-a[2])
            out.append((a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1]), NEAR))
        if b[2] >= NEAR:
            out.append(b)
        a = b
    return out


def _raster(camera, parts, width, height, *, with_depth=False, skip_glass=False):
    """逐面扫描填充，插值逆深度。像素记录部件及面向，供可见性和着色共用。"""
    ux, uy, ez = camera.eye
    ex, ey = ux*camera.room_m, uy*camera.room_m
    fx, fy = camera.forward
    pitch = math.radians(camera.pitch)
    c, s = math.cos(pitch), math.sin(pitch)
    focal = height/(2*math.tan(math.radians(camera.half_fov)))
    depth = [0.] * (width*height)
    pixels = [-1] * (width*height)
    for index, part in enumerate(parts):
        if skip_glass and part.material == "glass":
            continue
        x0, x1, y0, y1, z0, z1 = part.bounds
        corners = []
        vertices = part.vertices or ((x,y,z) for z in (z0,z1) for y in (y0,y1) for x in (x0,x1))
        for x,y,z in vertices:
            x,y,z = x-ex, y-ey, z-ez
            along = fx*x + fy*y
            corners.append((-fy*x+fx*y, s*along+c*z, c*along-s*z))
        if max(pt[2] for pt in corners) < NEAR:
            continue
        faces = ((0,2,6,4), (1,3,7,5), (0,1,5,4), (2,3,7,6), (0,1,3,2), (4,5,7,6))
        enabled = (ex<x0, ex>x1, ey<y0, ey>y1, ez<z0, ez>z1)
        surfaces = part.faces or ((i, faces[i]) for i, ok in enumerate(enabled) if ok)
        for face, indices in surfaces:
            poly = _clip([corners[i] for i in indices])
            if len(poly) < 3:
                continue
            screen = [(width/2+focal*x/d, height/2-focal*y/d, 1/d) for x,y,d in poly]
            if max(p[0] for p in screen) <= 0 or min(p[0] for p in screen) >= width:
                continue
            top = max(0, math.ceil(min(p[1] for p in screen)-.5))
            bot = min(height, math.ceil(max(p[1] for p in screen)-.5))
            edges = []
            for a, b in zip(screen, screen[1:] + screen[:1]):
                if a[1] > b[1]:
                    a, b = b, a
                if b[1] > a[1]:
                    edges.append((a, b[1], (b[0]-a[0])/(b[1]-a[1]), (b[2]-a[2])/(b[1]-a[1])))
            code = index*6 + face
            for row in range(top, bot):
                v = row+.5
                hits = [(p[0]+dx*(v-p[1]), p[2]+dz*(v-p[1]))
                        for p, end, dx, dz in edges if p[1] <= v < end]
                if len(hits) != 2:
                    continue
                (left, dl), (right, dr) = sorted(hits)
                start = max(0, math.ceil(left-.5))
                stop = min(width, math.ceil(right-.5))
                if stop <= start:
                    continue
                step = (dr-dl)/(right-left)
                inv = dl + step*(start+.5-left)
                for n in range(row*width+start, row*width+stop):
                    if inv > depth[n]:
                        depth[n], pixels[n] = inv, code
                    inv += step
    return (pixels, depth) if with_depth else pixels


@lru_cache(maxsize=24)
def visible_columns(camera, parts):
    """低分辨率预检只输出各物件实际入镜的横向范围，沿用 0～80 的刻度。"""
    width = max(81, round(128*camera.aspect))
    height = round(width/camera.aspect)
    pixels = _raster(camera, parts, width, height)
    if any(p.material == "glass" for p in parts):
        pixels.extend(_raster(camera, parts, width, height, skip_glass=True))
    spans = {}
    for n, code in enumerate(pixels):
        if code < 0:
            continue
        key = parts[code//6].key
        x = n % width
        if key not in spans:
            spans[key] = [x, x]
        elif x < spans[key][0]:
            spans[key][0] = x
        elif x > spans[key][1]:
            spans[key][1] = x
    return {k: (round(l*80/(width-1)), round(r*80/(width-1))) for k,(l,r) in spans.items()}


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))


def texture_scale(material):
    """每米的纹样采样数；零表示该表面只使用光照颜色。"""
    if material in ("", "viewer", "light", "sky"):
        return 0
    return {"rug":185, "fabric":245, "wood":130, "plank":90}.get(material, 110)


@lru_cache(maxsize=12)
def _tile(material):
    """按物理尺寸重复的明暗纹样，避免重绘或改变灯光时纹理跳动。"""
    data = bytearray()
    for y in range(128):
        for x in range(128):
            noise = ((x*7919 ^ y*3571 ^ x*y*31) % 9)-4
            if material in ("wood","plank"):
                v = 4*math.sin(y*1.47+2*math.sin(x*.049)+.9*math.sin(x*.098+y*.15))+noise*.6
                if material == "plank":
                    v += (y//16*7)%11-5
                    if y%16 == 0 or (x+39*(y//16))%128 == 0:
                        v -= 20
            elif material in ("fabric","rug"):
                v = (7 if ((x//2)^(y//2))&1 else -7) + noise*1.8
            elif material in ("metal","glass","lacquer"):
                v = max(0,math.cos((x+y)*math.pi/64))**18 * 39 + (noise if material=="metal" else 0)
            else:
                v = noise*(1.6 if material == "stone" else .75)
            data.append(max(0,min(80,round(v)+32)))
    return bytes(data)


def _texture_rows(camera, parts, pixels, depth, colors, width, height):
    """利用逆深度还原世界坐标；纹理固定在表面上，不随屏幕移动。"""
    fx, fy = camera.forward
    ex, ey, ez = camera.eye
    ex *= camera.room_m
    ey *= camera.room_m
    pitch = math.radians(camera.pitch)
    c, s = math.cos(pitch), math.sin(pitch)
    focal = height/(2*math.tan(math.radians(camera.half_fov)))
    horizontal = [(x+.5-width/2)/focal for x in range(width)]
    styles = {}
    for code in set(pixels):
        if code < 0:
            continue
        part = parts[code//6]
        mat = part.material
        scale = texture_scale(mat)
        if not scale:
            continue
        shades = [bytes(min(255,round(ch*(.68+i*.01))) for ch in colors[code]) for i in range(81)]
        styles[code] = (_tile(mat),scale,shades,code%6//2)
    behind = (_raster(camera, parts, width, height, skip_glass=True)
              if any(p.material == "glass" for p in parts) else None)
    rows = []
    for y in range(height):
        vertical = (height/2-y-.5)/focal
        along, dz = c+s*vertical, c*vertical-s
        row = [b"\0"]
        for x in range(width):
            n = y*width+x
            code = pixels[n]
            style = styles.get(code)
            if not style:
                row.append(colors[code])
                continue
            tile, scale, shades, axis = style
            d = 1/depth[n]
            a = horizontal[x]
            u = ey+(fy*along+fx*a)*d if axis == 0 else ex+(fx*along-fy*a)*d
            v = ey+(fy*along+fx*a)*d if axis == 2 else ez+dz*d
            level = tile[((int(v*scale)&127)<<7)+(int(u*scale)&127)]
            pixel = shades[level]
            if behind and parts[code//6].material == "glass":
                background = colors[behind[n]]
                pixel = bytes((a*3+b*7)//10 for a,b in zip(pixel,background))
            row.append(pixel)
        rows.append(b"".join(row))
    return b"".join(rows)


def part_colors(parts, phase, lamp):
    """按部件依次给出六个面的 RGB 字节，静态简图和实时视图共用相同的光照。"""
    sky = {"day": 0xBDE3FA, "dawn": 0xFFD6AE, "dusk": 0xEA9C83}.get(phase, 0x273F68)
    tint = {"day": (1., 1., 1.), "dawn": (1., .9, .81), "dusk": (.97, .77, .69)}.get(
        phase, (1., .91, .8) if lamp == "ceiling" else (.39, .47, .64))
    bulbs = [(p.bounds[0], p.bounds[2], int(p.key.partition(':')[2] or 2)/2 if p.material == "local_light" else 1.)
             for p in parts if p.material == "local_light"
             or (p.material == "light" and lamp == "lamp")]
    if lamp == "lamp" and not bulbs:
        # 画外光源只贡献环境光，不能为展示灯具而改变取景。
        tint = (.63, .55, .54)
    for part in parts:
        x0,x1,y0,y1,_,_ = part.bounds
        color = sky if part.material == "sky" else part.color
        light = tint
        if part.material == "sky":
            light = (1., 1., 1.)
        elif bulbs:
            power = max(level/(1+2*((.5*(x0+x1)-x)**2+(.5*(y0+y1)-y)**2)) for x,y,level in bulbs)
            glow = (.88 if phase == "night" else .24)*power
            light = (tint[0]+glow, tint[1]+glow*.6, tint[2]+glow*.16)
            if part.material == "local_light" or (part.material == "light" and lamp == "lamp"):
                color, light = 0xFFE4A4, (1.2, 1.2, 1.2)
        yield tuple(bytes(min(255, round(((color >> shift) & 255)*scale*factor))
                          for shift, scale in zip((16,8,0), light))
                    for factor in (.78, .88, .81, .95, .64, 1.05))


def render_perspective(view, phase, lamp):
    """在生图工作线程内生成无标记、无额外元数据的 RGB 布局图。"""
    camera, parts = view
    height = round(864/max(1, camera.aspect))
    width = round(864*min(1, camera.aspect))
    pixels, depth = _raster(camera, parts, width, height, with_depth=True)
    palette = [rgb for faces in part_colors(parts, phase, lamp) for rgb in faces]
    palette.append(b"\x80\x80\x80")
    scanlines = _texture_rows(camera, parts, pixels, depth, palette, width, height)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(scanlines, 4)) + _chunk(b"IEND", b""))

def _rotation(item):
    return {"north": 0, "south": 180, "east": 90, "west": 270}.get(
        item.get("wall"), int(item.get("rot") or 0) % 360)


def furniture_direction(item):
    """由靠墙方向或旋转角得到家具正面方向（床对应床尾）。"""
    rot = _rotation(item)
    return {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}.get(rot, (0, 1))


def build_parts(boxes, items, layout, desk_items, actor_seats, *, dropped=(), include_shell=True):
    """将可交互物件拆成简模部件。坐标换算后统一使用米。"""
    parts = []
    colors = room_palette(layout)
    wood, edge, dark = int(colors["wood"][1:],16), 0x795543, 0x423535
    ivory, cloth, brass = 0xF3ECDD, 0x7390A7, 0xDBB474
    floor_mat = FLOORS.get(layout.get("floor_tone"),FLOORS["wood"])[0]
    m = room_side(layout)

    def add(bounds, color, material=""):
        parts.append(Part(key, bounds, color, material))

    if include_shell:
        key = "floor"
        add((0,m,0,m,-.04,0), int(colors["floor"][1:],16), "plank" if floor_mat == "wood" else floor_mat)
        key = "shell"
        add((0,m,0,m,2.75,2.8), 0xF9F6F0)
        wall = int(colors["wall"][1:],16)
        for a,b in ((-.05,0), (m,m+.05)):
            key = "wall"
            add((a,b,0,m,0,2.75), wall, "paint")
            add((0,m,a,b,0,2.75), wall, "paint")
            inner = 0 if a < 0 else m-.018
            key = "shell"
            add((inner,inner+.018,0,m,0,.095), edge, "wood")
            add((0,m,inner,inner+.018,0,.095), edge, "wood")
        key = "rug"
        rug = (.24,.72,.45,.81) if layout.get("style") == "lounge" else (.23,.67,.39,.77)
        pile = int(colors["rug"][1:],16)
        for inset, z, color in ((0,.009,pile), (.024,.010,0x93A1B3), (.030,.011,pile)):
            x0,x1,y0,y1 = rug
            add(((x0+inset)*m,(x1-inset)*m,(y0+inset)*m,(y1-inset)*m,0,z), color, "rug")
    for key, bounds, base, top in boxes:
        l,r,t,b = (v*m for v in bounds)
        it = items[int(key[1:])] if key.startswith("i") else {}
        kind = it.get("kind")
        # 家具正面沿局部 v 轴，墙面与旋转仅确定朝向，不再交换平面占地。
        rot = _rotation(it)

        def box(u0, u1, v0, v1, z0, z1, color, material=""):
            if rot == 180:
                u0,u1,v0,v1 = 1-u1,1-u0,1-v1,1-v0
            elif rot == 90:
                u0,u1,v0,v1 = 1-v1,1-v0,u0,u1
            elif rot == 270:
                u0,u1,v0,v1 = v0,v1,1-u1,1-u0
            if not material and not key.startswith("a"):
                material = {wood:"wood", edge:"wood", brass:"metal", cloth:"fabric",
                            0x302D33:"lacquer",0x211F24:"lacquer"}.get(color,"")
            add((l+(r-l)*u0,l+(r-l)*u1,t+(b-t)*v0,t+(b-t)*v1,z0,z1), color, material)

        if it.get("space"):
            from .room_space import blocks
            for block in blocks(it["space"]):
                box(*block, int(it["space"]["color"][1:],16), it["space"]["material"])
        elif key.startswith("book"):
            box(0,1,0,1,.761,.77,edge)
            for u in (.012,.508):
                box(u,u+.48,.015,.985,.77,.788,ivory)
                for j in range(7):
                    v = .16+j*.096
                    box(u+.05,u+.4,v,v+.007,.788,.789,0xC4C6CD)
            if desk_items:
                box(.52,.98,.44,.92,.79,.796,0xE5C492)
                box(.56,.94,.5,.85,.796,.798,ivory)
        elif key.startswith("lamp"):
            box(.05,.95,.05,.95,.76,.79,dark)
            box(.44,.56,.44,.56,.79,1.21,brass)
            box(0,1,0,1,1.1,1.21,ivory,"light")
            box(.12,.88,.12,.88,1.21,1.28,ivory,"light")
        elif key.startswith("bulb"):
            box(.1,.9,.1,.9,base,base+.025,dark)
            box(.45,.55,.45,.55,base+.025,top-.05,brass)
            box(.05,.95,.05,.95,top-.11,top-.035,ivory,"local_light")
            box(.2,.8,.2,.8,top-.035,top,ivory,"local_light")
        elif key.startswith("d"):
            item_type = dropped[int(key[1:])].get('object_type') if dropped else None
            if dropped and dropped[int(key[1:])].get('hung'):
                box(.42,.58,.42,.58,top-.04,top+.07,brass)
                box(.06,.94,.05,.95,base,top-.035,0x995737 if item_type == 'bag' else cloth, 'fabric')
            elif item_type == 'book':
                box(.1,.9,.02,.98,base,base+.005,0x395679)
                box(.12,.88,.045,.955,base+.005,base+.035,ivory)
                box(.1,.9,.02,.98,base+.035,base+.04,0x395679)
                box(.1,.14,.02,.98,base,base+.04,0x274368)
            elif item_type == 'box':
                box(.04,.96,.04,.96,base,top,0xAA754A,"wood")
            else:
                box(.03,.9,.02,.85,base,base+.052,cloth)
                box(.28,.96,.14,.74,base+.052,top,0x52677B)
        elif key.startswith("a"):
            # 单色人物占位，头肩、躯干及腿部分层，不嵌入头像、姓名或界面标记。
            marker = 0x88ABB2
            seat, lying = actor_seats[key]
            seat_kind = seat.get("kind")
            rot = int(seat.get("rot") or 0) % 360
            if seat_kind in ("bed", "sofa"):
                rot = _rotation(seat)
            if seat_kind == "bed" and lying:
                # 躺姿沿床的长轴延展，并让枕头与头部位置对齐。
                w, h = seat["w"]*m, seat["h"]*m
                l,r = seat["x"]*m-w/2,seat["x"]*m+w/2
                t,b = seat["y"]*m-h/2,seat["y"]*m+h/2
                lift = seat.get("space", {}).get("surface", .55)-.55
                box(.42,.58,.09,.22,.62+lift,.82+lift,marker)
                box(.34,.66,.22,.56,.56+lift,.75+lift,marker)
                for x in (.365,.51):
                    box(x,x+.125,.56,.94,.55+lift,.68+lift,marker)
                continue
            hip = {"bed": .565, "chair": .49, "sofa": .47, "piano": .48}.get(seat_kind, .89)
            if seat_kind == "bed":
                top = 1.32
            seated = hip < .7
            if seated and seat.get("space"):
                top += seat["space"]["surface"]-hip
                hip = seat["space"]["surface"]
            box(.17,.83,.22,.78,hip,top-.27,marker)
            box(.02,.98,.26,.74,top-.42,top-.26,marker)
            box(.4,.6,.4,.6,top-.26,top-.18,marker)
            for j in range(10):
                radius = .26*math.sqrt(1-((j-4.5)/5)**2)
                box(.5-radius,.5+radius,.5-radius,.5+radius,top-.22+j*.022,top-.22+(j+1)*.022,marker)
            for x in (.03,.8):
                box(x,x+.17,.32,.68,hip,top-.34,marker)
            for x in (.2,.53):
                if seat_kind == "bed":
                    box(x,x+.27,.38,2.22,hip,hip+.13,marker)
                elif seated:
                    box(x,x+.27,.32,1.52,hip,hip+.13,marker)
                    box(x,x+.27,1.25,1.52,0,hip,marker)
                else:
                    box(x,x+.27,.3,.7,0,hip,marker)
        elif kind == "window":
            box(0,1,0,.25,base,top,0xABC8DC,"sky")
            for u in (0,.487,.974):
                box(u,u+.026,.25,.53,base,top,ivory)
            for z in (base,(base+top)/2,top-.04):
                box(0,1,.25,.55,z,z+.04,ivory)
            box(-.012,1.012,.1,.8,base-.035,base,ivory)
        elif kind == "door":
            box(0,1,0,.45,0,top,edge)
            box(.055,.945,.45,.51,.015,top-.065,wood)
            for z in (.16,1.05):
                box(.13,.87,.51,.55,z,z+.78,0xAB7855)
            box(.81,.91,.55,.99,.94,1.01,brass)
        elif kind == "board":
            box(0,1,0,.6,base,top,edge)
            box(.04,.96,.6,.7,base+.03,top-.03,0xBD9167)
            for u in (.2,.57):
                box(u,u+.23,.7,.74,base+.21,top-.09,ivory)
        elif kind in ("desk", "table", "chair"):
            z = .46 if kind == "chair" else top
            for u in (.04,.88):
                for v in (.04,.87):
                    box(u,u+.08,v,v+.09,0,z-.05,edge)
            box(0,1,0,1,z-.065,z,wood)
            box(0,1,.98,1,z-.062,z-.044,edge)
            if kind == "chair":
                box(.06,.94,.01,.1,z,top,edge)
                box(.1,.9,.1,.16,z+.095,top-.04,cloth)
                box(.04,.96,.14,.97,z,z+.035,cloth)
        elif kind in ("cabinet","wardrobe","bookshelf"):
            box(0,1,0,.94,0,top-.04,edge)
            box(-.01,1.01,0,1,top-.04,top,wood)
            if kind == "bookshelf":
                for row in range(5):
                    z = .075+row*.35
                    box(0,1,.93,1,z-.03,z,wood)
                    for j in range(8):
                        u = .05+j*.113
                        color = (0x627C89,0xAD7659,0xBAA488,0x475970,0x998680)[(j+row*3)%5]
                        box(u,u+.098,.94,.99,z,z+.205+.025*((j+row)%4),color)
            elif kind == "wardrobe":
                for u in (.022,.51):
                    box(u,u+.468,.94,1,.08,top-.06,wood)
                for u in (.43,.55):
                    box(u,u+.02,1,1.04,.87,1.08,brass)
            else:
                for z in (.065,.305,.545):
                    box(.025,.975,.94,1,z,z+.22,wood)
                    box(.42,.58,1,1.04,z+.09,z+.125,brass)
        elif kind == "piano":
            box(0,1,0,.54,0,top,0x302D33)
            box(0,1,.54,1,.69,.76,0x211F24)
            box(.035,.965,.54,.98,.76,.79,ivory)
            for j in range(1,36):
                u = .035+j*.93/36
                box(u-.001,u+.001,.54,.98,.79,.792,dark)
                if j%7 not in (0,3):
                    box(u-.007,u+.007,.54,.8,.792,.823,0x242329)
            for u in (0,.94):
                box(u,u+.06,.54,1,0,.69,0x302D33)
        elif kind == "bed":
            box(0,1,0,1,.08,.31,edge)
            box(0,1,0,.045,.31,.96,wood)
            box(.015,.985,.05,1,.31,.51,ivory)
            box(0,1,.29,1,.36,.55,cloth)
            box(0,1,.29,.39,.55,.59,0xA6B8CC)
            box(.12,.88,.075,.255,.51,.62,ivory)
        elif kind == "sofa":
            upholstery = int(colors["sofa"][1:],16)
            box(0,1,0,1,.08,.36,upholstery,"fabric")
            for u in (.08,.505):
                box(u,u+.415,.22,1,.36,.47,upholstery,"fabric")
                box(u+.01,u+.405,.975,.986,.47,.472,0x495D70,"fabric")
                box(u,u+.415,0,.23,.36,top,upholstery,"fabric")
            for u in (0,.92):
                box(u,u+.08,0,1,.36,.66,upholstery,"fabric")
        else:
            box(0,1,0,1,base,top,wood)
    return tuple(parts)
