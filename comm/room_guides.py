"""无头像、文字和私人物品的局部空间参考。只接收姿态和家具布局。"""
from .room_perspective import build_parts, ROOM_M
from .room_rig import joints, world
from .room_space import metres, spatial_item


def support_items(spec, layout, label):
    if spec['pose'] == 'stand':
        return []
    x, y, _ = spec['anchor']
    fx, fy = spec['facing']
    work = spec.get('work') or {}
    side = spec.get('room_m', ROOM_M)
    result = []
    for obj in layout.get('items', []):
        if obj.get('label') == label:
            result.append(spatial_item(obj))
        elif work and obj.get('kind') == work['kind']:
            # 与确立手部约束的是同一张桌子或同一台钢琴。
            px = x + fx*work['reach']/side
            py = y + fy*work['reach']/side
            if abs(px-obj['x']) <= obj['w']/2 and abs(py-obj['y']) <= obj['h']/2:
                result.append(obj)
    return result


def model_parts(layout, items):
    from .comm_visuals import furniture_boxes
    parts = build_parts(furniture_boxes(items), items, layout, False, {})
    return tuple(p for p in parts if p.key.startswith(('i','book','lamp')))


def projected_parts(spec, parts, camera):
    """世界米转骨架局部米，再与人体共用相机和逐像素深度。"""
    import numpy as np
    x, y, z = spec['anchor']
    fx, fy = spec['facing']
    base = np.array(metres(x, y, z, room_m=spec.get('room_m', ROOM_M)))
    axes = np.array([[fy,-fx,0],[fx,fy,0],[0,0,1]])
    for part in parts:
        l,r,t,b,lo,hi = part.bounds
        vertices = np.array([(u,v,h) for h in (lo,hi) for v in (t,b) for u in (l,r)])
        yield (vertices-base) @ (camera @ axes).T, part.color


def local_plan(spec, parts, size=448):
    """北上、东右。青色为身体朝向，橙色为承重中心，金色为双手。"""
    import numpy as np
    from .comm_visuals import _encode_png_rgba
    side = spec.get('room_m', ROOM_M)
    center = np.array(spec['anchor'][:2])*side
    pts = {k: np.array(world(spec,v)[:2])*side for k,v in joints(spec).items()}
    lo, hi = center-.65, center+.65
    for part in parts:
        l,r,t,b,_,_ = part.bounds
        lo, hi = np.minimum(lo, (l,t)), np.maximum(hi, (r,b))
    for point in pts.values():
        lo, hi = np.minimum(lo, point), np.maximum(hi, point)
    scale = size*.82/max(hi-lo)
    origin = size/2-(lo+hi)*scale/2
    buf = np.full((size,size,4), (246,245,239,255),np.uint8)
    for part in sorted(parts,key=lambda p:p.bounds[5]):
        l,r,t,b,_,_ = part.bounds
        x0,y0 = np.rint(origin+scale*np.array([l,t])).astype(int)
        x1,y1 = np.rint(origin+scale*np.array([r,b])).astype(int)
        color = part.color
        buf[y0:y1,x0:x1,:3] = [color>>16,color>>8 & 255,color & 255]
    ink = (14,144,157)
    def line(a,b,width,color):
        a,b = origin+scale*a,origin+scale*b
        x0,y0 = np.maximum(0,np.floor(np.minimum(a,b)-width-1)).astype(int)
        x1,y1 = np.minimum(size,np.ceil(np.maximum(a,b)+width+1)).astype(int)
        y,x = np.ogrid[y0:y1,x0:x1]
        dx,dy = b-a
        f = np.clip(((x-a[0])*dx+(y-a[1])*dy)/max(1e-8,dx*dx+dy*dy),0,1)
        hit = (x-a[0]-f*dx)**2+(y-a[1]-f*dy)**2 <= width**2
        buf[y0:y1,x0:x1,:3][hit] = color
    def mark(point,radius,color):
        line(point,point,radius+2,(255,255,255))
        line(point,point,radius,color)
    front = np.array(spec['facing'])
    side_axis = np.array([front[1],-front[0]])
    for side in ('left_', 'right_'):
        for a,b in [('root','knee'),('knee','ankle'),('shoulder','elbow'),('elbow','palm')]:
            line(pts[side+a],pts[side+b],size*.009,(106,168,183))
        mark(pts[side+'palm'],size*.014,(248,189,61))
    tip = center+front*.49
    for width,color in ((size*.014,(255,255,255)),(size*.009,ink)):
        line(center,tip,width,color)
        for sign in (-1,1):
            line(tip,tip-front*.105+sign*.082*side_axis,width,color)
    mark(center,size*.022,(228,87,44))
    return _encode_png_rgba(buf)


def spatial_refs(spec, layout, label, *, long_side=640):
    from .room_standee import render_guide
    items = support_items(spec,layout,label)
    if not items:
        return []
    parts = model_parts(layout,items)
    if not parts:
        return []
    return [
        (render_guide(spec,(1,1),long_side,furniture=parts),
         'CONTACT ONLY: copy how the blank mannequin touches its support, NOT the furniture or placeholder clothing.'),
        (local_plan(spec,parts,min(448,long_side)),
         'GEOMETRY ONLY: top view, north up. Orange support, teal forward, gold hands. Keep the face blank. '
         'Do NOT copy this viewpoint, furniture, colors, lines or markers.')]
