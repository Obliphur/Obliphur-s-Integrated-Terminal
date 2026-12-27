"""立牌专用参考。局部坐标为角色的右向、前向、上向；不把房间缩略图当作人物样片。"""
import math

from .room_body import _tone
from .room_perspective import furniture_direction
from .comm_wardrobe import visible_items


def guide_spec(store, actor, item, pose):
    """在界面线程冻结参考所需数据。仅 user 使用白塑料材质。"""
    is_user = actor == 'user'
    layers = visible_items(store.outfit_of(actor))

    def swatch(part, fallback):
        items = [x for x in layers.get(part, []) if not any(
            w in x['name'] for w in ('领带', '领结', '胸针', '工牌', '挂饰', '脚部覆盖'))]
        return _tone(items[-1]['name'], fallback) if items else fallback

    facing = furniture_direction(item) if item else (0, 1)
    if item and item.get('kind') == 'piano':
        facing = tuple(-v for v in facing)
    if pose == 'stand':
        facing = (0, 1) if not item else tuple(-v for v in furniture_direction(item))
    return dict(plastic=is_user, pose=pose, facing=facing,
                colors=(swatch('body', 0x54687A), swatch('lower_body', 0x424953), swatch('feet', 0x463632)),
                piano=bool(item and item.get('kind') == 'piano'),
                occupied=[side for side in ('left', 'right') if store.hand_state(actor, side) == 'in_hand'])


def render_guide(spec, aspect=(3, 4), long_side=768):
    """等距正交投影。用户用带光照的椭球简模，人设只给关节点图，不提供假人皮肤。"""
    import numpy as np
    from .comm_visuals import _encode_png_rgba
    plastic = spec['plastic']
    pose = spec['pose']
    stand = pose == 'stand'
    flat = pose == 'lie'
    extended = flat or pose == 'recline'
    tilt = math.radians({'lean': 20, 'recline': 53, 'lie': 90}.get(pose, 0))
    sin, cos = math.sin(tilt), math.cos(tilt)
    fx, fy = spec['facing']
    # 与 RoomScene 等距图同一相机：东南向西北俯视。
    azimuth = math.atan2(fx - fy, fx + fy)
    a, b = math.sin(azimuth), math.cos(azimuth)
    elevation = math.asin(168 / 320)
    c, d = math.cos(elevation), math.sin(elevation)
    camera = np.array([[b, a, 0], [-a*d, b*d, -c], [-a*c, b*c, d]])
    shapes = []
    white = 0xF7F8FB
    shirt, pants, shoes = spec['colors']
    v = lambda *p: np.array(p, dtype=float)
    hip = .94 if stand else .5

    def spine(h, side=0., forward=0.):
        return v(side, forward*cos-h*sin, hip+h*cos+forward*sin)

    def oval(center, radii, color, axis=None):
        basis = np.eye(3)
        if axis is not None:
            along = axis / np.linalg.norm(axis)
            ref = v(1,0,0) if abs(along[0]) < .9 else v(0,1,0)
            across = np.cross(along, ref)
            across /= np.linalg.norm(across)
            basis = np.column_stack((np.cross(across, along), across, along))
        m = (camera @ basis) * radii
        shapes.append((camera @ center, m @ m.T, color))

    def limb(start, end, width, color, depth=None):
        axis = end - start
        if not plastic:
            width, depth = .014, .014
        oval((start+end)/2, (width, depth or width, np.linalg.norm(axis)/2 + width*.52), color, axis)

    # 真人姿态图仅编码骨骼方向；右、左肢分别用冷暖两色。
    def joint(p, color):
        if not plastic:
            oval(p, (.025,)*3, color)

    trunk = v(0,-sin,cos)
    if plastic:
        oval(spine(.035), (.178,.128,.132), pants, trunk)
        oval(spine(.30), (.208,.144,.335), shirt, trunk)
        oval(spine(.505), (.231,.13,.119), shirt, trunk)
        oval(spine(.617), (.079,.079,.104), white, trunk)
        oval(spine(.814), (.153,.157,.188), white, trunk)
    else:
        limb(spine(0), spine(.65), .015, 0xDFAC53)
        limb(spine(.51,-.20), spine(.51,.20), .015, 0xDFAC53)
        limb(spine(0,-.10), spine(0,.10), .015, 0xDFAC53)
        oval(spine(.754), (.09,.092,.118), 0xEBB961, trunk)
        oval(spine(.744,forward=.095), (.022,)*3, 0xD76357)
    for sign, side in ((-1, 'right'), (1, 'left')):
        color = 0x4FC0E7 if sign < 0 else 0xEF7763
        thigh = pants if plastic else color
        sleeve = shirt if plastic else color
        foot = shoes if plastic else color
        root = spine(0, sign*.098)
        knee = v(sign*.11, .03 if stand else .413, hip-.44 if stand else hip+.012)
        ankle = v(sign*.112, .015 if stand else (.85 if extended else .395), hip if extended else .098)
        toe = ankle + (v(0,.06,.18) if extended else v(0,.155,-.038))
        limb(root, knee, .102, thigh)
        limb(knee, ankle, .081, thigh)
        limb(ankle+v(0,-.05,0), toe, .071, foot, .062)
        shoulder = spine(.51, sign*.206)
        elbow = spine(.222, sign*.238, .034)
        wrist = spine(-.04, sign*.227, .14) if stand else spine(.115,sign*.155,.305)
        if flat:
            wrist = spine(-.061,sign*.227,.088)
        if spec['piano'] or side in spec['occupied']:
            elbow = spine(.244,sign*.24,.085)
            wrist = spine(.315,sign*.153,.36)
        palm = wrist + .09*(wrist-elbow)/np.linalg.norm(wrist-elbow)
        limb(shoulder, elbow, .077, sleeve)
        limb(elbow, wrist, .065, sleeve)
        limb(wrist, palm, .053, white if plastic else color, .038)
        for p in (root,knee,ankle,shoulder,elbow,wrist):
            joint(p, color)
    # 边界按投影椭圆计算，避免躺姿被画布裁脚。按前表面深度解遮挡。
    width, height = [round(long_side*x/max(aspect)) for x in aspect]
    lo = np.min([p[:2]-np.sqrt(np.diag(m)[:2]) for p,m,_ in shapes],axis=0)
    hi = np.max([p[:2]+np.sqrt(np.diag(m)[:2]) for p,m,_ in shapes],axis=0)
    scale = .83 * min(width/(hi[0]-lo[0]), height/(hi[1]-lo[1]))
    origin = (np.array([width,height])-scale*(lo+hi))/2
    pixels = np.empty((height,width,4),dtype=np.uint8)
    pixels[:] = (112,120,128,255) if plastic else (20,25,35,255)
    depth = np.full((height,width), -np.inf)
    for center, matrix, color in shapes:
        cx, cy = center[:2]*scale+origin
        rx, ry = np.sqrt(np.diag(matrix)[:2])*scale+1
        x0,x1 = max(0,int(cx-rx)),min(width,int(cx+rx)+1)
        y0,y1 = max(0,int(cy-ry)),min(height,int(cy+ry)+1)
        y,x = np.ogrid[y0:y1,x0:x1]
        x,y = (x-cx)/scale,(y-cy)/scale
        q = np.linalg.inv(matrix)
        mid = -(q[2,0]*x+q[2,1]*y)/q[2,2]
        disc = mid**2+(1-q[0,0]*x*x-2*q[0,1]*x*y-q[1,1]*y*y)/q[2,2]
        z = mid+np.sqrt(np.maximum(disc,0))
        tile = depth[y0:y1,x0:x1]
        hit = (disc >= 0) & (z+center[2] > tile)
        tile[hit] = (z+center[2])[hit]
        rgb = np.array([color>>16, color>>8 & 255, color & 255])
        if plastic:
            nx,ny,nz = [row[0]*x+row[1]*y+row[2]*z for row in q]
            norm = np.sqrt(nx**2+ny**2+nz**2)+1e-8
            diffuse = np.maximum(0,(-.42*nx-.65*ny+.63*nz)/norm)
            shade = .68+.34*diffuse+.055*(1-nz/norm)**2
            rgb = np.clip(rgb*shade[hit,None],0,255)
        pixels[y0:y1,x0:x1,:3][hit] = rgb
    return _encode_png_rgba(pixels)


def decode_reference(data_url):
    """只接收本次生成的画布导出结果，不读取客户端文件路径。"""
    import base64
    import struct
    if not data_url:
        return None
    prefix = 'data:image/png;base64,'
    if not data_url.startswith(prefix) or len(data_url) > 4500000:
        raise ValueError('请选择较小的 PNG、JPEG 或 WebP 图片')
    try:
        data = base64.b64decode(data_url[len(prefix):], validate=True)
    except ValueError:
        raise ValueError('参考图读取失败，请重新选择') from None
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data) < 33 or data[12:16] != b'IHDR':
        raise ValueError('参考图格式无效')
    if not all(1 <= n <= 1024 for n in struct.unpack_from('>II', data, 16)):
        raise ValueError('参考图尺寸无效')
    return data


def references(spec, guide, selected, library, previous):
    """手选图优先于图库；姿态、材质和身份由不同来源控制。"""
    from ai_assist import image_mime
    refs = []
    if spec['plastic']:
        if guide:
            refs.append((guide, 'POSE + WHITE PLASTIC MATERIAL: match this featureless head, hands, camera and pose. '
                         'Replace simplified clothing with the listed outfit. No visible ball joints.'))
        if selected:
            refs.append((selected, 'USER STYLE SAMPLE: white plastic finish and clothing details only. '
                         'Never transfer a face, hair, skin color, scenery or pose.'))
    else:
        if selected:
            refs.append((selected, 'PRIMARY IDENTITY: match face, hair and proportions. Render a real photographed person.'))
        else:
            for raw, label in library:
                if raw and image_mime(raw) and all(raw != r[0] for r in refs):
                    refs.append((raw, 'IDENTITY: ' + label + '. Match likeness, not pose, backdrop or illustration style.'))
        if guide:
            refs.append((guide, 'POSE ONLY: cyan is the subject’s right, coral the left. Use joint locations and '
                         'viewing angle. Never render the colored lines, markers or diagram. '
                         'Preserve natural human anatomy and realistic skin.'))
    if previous and not selected and image_mime(previous):
        refs.append((previous, 'LIGHTING HISTORY: same target only. Current material, pose and wardrobe take priority.'))
    return refs
