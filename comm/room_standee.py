"""立牌专用参考。局部坐标为角色的左向、前向、上向；不把房间缩略图当作人物样片。"""
import math

from .room_body import _tone, book_panels
from .room_rig import frame, joints, spine_angle
from .comm_wardrobe import visible_items


def guide_spec(store, actor, item, pose, *, point=None, items=()):
    """在界面线程冻结参考所需数据。同一白塑料基底，用户无脸无发，人设保留造型。"""
    is_user = actor == 'user'
    layers = visible_items(store.outfit_of(actor))

    def swatch(part, fallback):
        items = [x for x in layers.get(part, []) if not any(
            w in x['name'] for w in ('领带', '领结', '胸针', '工牌', '挂饰', '脚部覆盖'))]
        return _tone(items[-1]['name'], fallback) if items else fallback

    base = item or {}
    point = point or (base.get('x', .5), base.get('y', .5), base.get('kind', 'center'))
    from .room_space import room_side
    location = getattr(store, 'occupants', {}).get(actor)
    layout = getattr(store, 'rooms', {}).get(location, {}).get('layout')
    rig = frame(item, pose, point, items, room_m=room_side(layout))
    books, props = {}, []
    for obj in store.objects.values():
        loc = obj['location']
        if loc.get('state') != 'in_hand' or loc.get('holder') != actor:
            continue
        hands = tuple(side for side in ('left','right') if side in loc.get('hands',()))
        if not hands:
            continue
        kind = obj.get('template')
        if kind == 'book':
            books[hands[0]] = bool(loc.get('open'))
        else:
            if kind == 'consumable' and any(word in obj.get('name','') for word in ('茶','杯','咖啡','水')):
                kind = 'cup'
            props.append((hands,kind))
    return dict(is_user=is_user, **rig, books=books, props=props,
                colors=(swatch('body', 0x54687A), swatch('lower_body', 0x424953), swatch('feet', 0x463632)),
                piano=rig.get('work', {}).get('kind') == 'piano' or bool(item and item.get('kind') == 'piano'),
                occupied=[side for side in ('left', 'right') if store.hand_state(actor, side) == 'in_hand'])


def render_guide(spec, aspect=(3, 4), long_side=768, *, furniture=(), layers=None):
    """等距正交投影。共用同一套带漫反射光照的塑料简模。"""
    import numpy as np
    from .comm_visuals import _encode_png_rgba
    is_user = spec['is_user']
    pose = spec['pose']
    bones = {key: np.array(p) for key,p in joints(spec).items()}
    tilt = spine_angle(pose)
    sin, cos = math.sin(tilt), math.cos(tilt)
    fx, fy = spec['facing']
    # 与 RoomScene 等距图同一相机：东南向西北俯视。
    azimuth = math.atan2(fx - fy, fx + fy)
    a, b = math.sin(azimuth), math.cos(azimuth)
    elevation = math.asin(168 / 320)
    c, d = math.cos(elevation), math.sin(elevation)
    camera = np.array([[b, a, 0], [-a*d, b*d, -c], [-a*c, b*c, d]])
    shapes, panels = [], []
    white = 0xF7F8FB
    shirt, pants, shoes = spec['colors']
    v = lambda *p: np.array(p, dtype=float)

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
        oval((start+end)/2, (width, depth or width, np.linalg.norm(axis)/2 + width*.52), color, axis)

    trunk = v(0,-sin,cos)
    oval(bones['pelvis'], (.178,.128,.132), pants, trunk)
    oval(bones['chest'], (.208,.144,.335), shirt, trunk)
    oval(bones['collar'], (.231,.13,.119), shirt, trunk)
    oval(bones['neck'], (.079,.079,.104), white, trunk)
    oval(bones['head'], (.153,.157,.188), white, trunk)
    if not is_user:
        hair = 0x73675E
        oval(bones['crown'], (.164,.165,.126), hair, trunk)
        oval(bones['hair'], (.161,.124,.173), hair, trunk)
        for side in ('right', 'left'):
            oval(bones[side+'_ear'], (.029,.060,.082), hair, trunk)
    for side in ('right', 'left'):
        root, knee, ankle, toe, shoulder, elbow, wrist, palm = (
            bones[side+'_'+k] for k in ('root','knee','ankle','toe','shoulder','elbow','wrist','palm'))
        limb(root, knee, .102, pants)
        limb(knee, ankle, .081, pants)
        limb(ankle+v(0,-.05,0), toe, .071, shoes, .062)
        limb(shoulder, elbow, .077, shirt)
        limb(elbow, wrist, .065, shirt)
        limb(wrist, palm, .053, white, .038)
        if side in spec.get('books', {}):
            for color, corners in book_panels(spec['books'][side]):
                points = [palm + v(u, d*cos-h*sin, d*sin+h*cos) + .027*trunk for u,d,h in corners]
                panels.append((np.array(points) @ camera.T, color))
    # 双手提同一物品时在两掌间只画一份，不以左右手重复枚举。
    for hands,kind in spec.get('props', ()):
        palms = [bones[side+'_palm'] for side in hands]
        center = np.mean(palms,axis=0)
        if kind == 'cup':
            oval(center+v(0,.044,.025), (.054,.054,.072), 0xE4EAF2)
            oval(center+v(0,.044,.092), (.048,.048,.012), 0xFBF7EF)
            oval(center+v(0,.044,.099), (.040,.040,.009), 0x8D562A)
            continue
        both = len(hands)==2
        width = abs(palms[1][0]-palms[0][0])/2 if both else .056
        depth = .097 if both else .045
        height = .18 if both or kind=='bag' else .105
        low = -.055 if both else .016
        color = {'bag':0x49586B,'box':0xAE7C50,'consumable':0xC6A061}.get(kind,0x447B94)
        corners = [center+v(u,d*cos-h*sin,d*sin+h*cos) for h in (low,low+height)
                   for d in (-depth,depth) for u in (-width,width)]
        panels.append((np.array(corners) @ camera.T,color))
    if furniture:
        from .room_guides import projected_parts
        panels.extend(projected_parts(spec, furniture, camera))
    # 边界按投影椭圆计算，避免躺姿被画布裁脚。按前表面深度解遮挡。
    width, height = [round(long_side*x/max(aspect)) for x in aspect]
    lo = np.min([p[:2]-np.sqrt(np.diag(m)[:2]) for p,m,_ in shapes],axis=0)
    hi = np.max([p[:2]+np.sqrt(np.diag(m)[:2]) for p,m,_ in shapes],axis=0)
    for points, _ in panels:
        lo = np.minimum(lo, points[:,:2].min(axis=0))
        hi = np.maximum(hi, points[:,:2].max(axis=0))
    scale = .83 * min(width/(hi[0]-lo[0]), height/(hi[1]-lo[1]))
    origin = (np.array([width,height])-scale*(lo+hi))/2
    pixels = np.empty((height,width,4),dtype=np.uint8)
    pixels[:] = (112,120,128,255)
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
        nx,ny,nz = [row[0]*x+row[1]*y+row[2]*z for row in q]
        norm = np.sqrt(nx**2+ny**2+nz**2)+1e-8
        diffuse = np.maximum(0,(-.42*nx-.65*ny+.63*nz)/norm)
        shade = .68+.34*diffuse+.055*(1-nz/norm)**2
        rgb = np.clip(rgb*shade[hit,None],0,255)
        pixels[y0:y1,x0:x1,:3][hit] = rgb
    # 书的六个平面和手臂共用深度缓冲，背视时不会透过身体。
    for points, color in panels:
        for i, j, k, shade in ((0,2,4,.75),(1,3,5,.85),(0,1,4,.8),(2,3,6,.9),(0,1,2,.78),(4,5,6,1.)):
            start = points[i]
            axes = np.stack((points[j]-start, points[k]-start), axis=1)
            if abs(np.linalg.det(axes[:2])) < 1e-9:
                continue
            xy = np.array([start, points[j], points[k], start+axes.sum(axis=1)])[:,:2]*scale + origin
            x0, y0 = np.floor(xy.min(axis=0)).astype(int)
            x1, y1 = np.ceil(xy.max(axis=0)).astype(int)
            y, x = np.mgrid[y0:y1, x0:x1]
            local = (np.stack((x,y), axis=-1) - xy[0]) / scale @ np.linalg.inv(axes[:2]).T
            z = start[2] + local @ axes[2]
            tile = depth[y0:y1,x0:x1]
            # 共面时由较晚绘制的上层面覆盖下层（例如床单/床垫的床尾）。
            hit = ((local >= 0) & (local <= 1)).all(axis=-1) & (z >= tile-1e-8)
            tile[hit] = z[hit]
            pixels[y0:y1,x0:x1,:3][hit] = np.array([color>>16, color>>8 & 255, color & 255])*shade
    if layers is not None:
        layers.update(depth=depth, origin=origin, scale=scale, camera=camera,
                      points={k: (camera @ p)[:2]*scale+origin for k,p in bones.items()})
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
    if spec['is_user']:
        if guide:
            refs.append((guide, 'POSE + WHITE PLASTIC MATERIAL: match this featureless head, hands, camera and pose. '
                         'Replace simplified clothing with the listed outfit. No visible ball joints.'))
        if selected:
            refs.append((selected, 'USER STYLE SAMPLE: white plastic finish and clothing details only. '
                         'Never transfer a face, hair, skin color, scenery or pose.'))
    else:
        if guide:
            refs.append((guide, 'POSE + WHITE MATTE PLASTIC: match the body finish, scale, camera and pose. '
                         'Keep the face completely blank. Sample hair and clothing are placeholders.'))
        identity = ('HAIR ONLY: use the hairstyle and hair color for molded plastic hair. '
                    'Never copy facial features. Keep the white face completely blank. '
                    'Ignore skin texture, pose, outfit, lighting and background.')
        if selected:
            refs.append((selected, identity))
        else:
            for raw, _ in library:
                if raw and image_mime(raw) and all(raw != r[0] for r in refs):
                    refs.append((raw, identity))
    if previous and not selected and image_mime(previous):
        refs.append((previous, 'LIGHTING HISTORY: same target only. Current material, pose and wardrobe take priority.'))
    return refs
