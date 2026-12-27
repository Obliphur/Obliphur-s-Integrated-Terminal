"""按透明轮廓配准立牌和本地骨架。低置信度退回原视觉/默认定位。"""
from .room_standee import render_guide
from .comm_visuals import _decode_png_rgba


def _extent(mask):
    import numpy as np
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    if len(rows)<12 or len(cols)<8:
        return None
    return (int(cols[0]),int(rows[0]),int(cols[-1])+1,int(rows[-1])+1)


def _sample(mask, bounds, n=96):
    import numpy as np
    x,y,r,b = bounds
    f = (np.arange(n)+.5)/n
    return mask[np.ix_((y+f*(b-y)).astype(int),(x+f*(r-x)).astype(int))]


def register(spec, rgba):
    """用左右两种候选匹配裁切后的轮廓，再用局部行宽拟合关节。"""
    import numpy as np
    if rgba is None:
        return None
    h,w = rgba.shape[:2]
    mask = rgba[:,:,3] >= 100
    box = _extent(mask)
    if not box or mask.mean()>.97:
        return None
    layers = {}
    render_guide(spec, aspect=(1,1), long_side=320, layers=layers)
    depth = layers['depth']
    model = np.isfinite(depth)
    bounds = _extent(model)
    if not bounds:
        return None
    x0,y0,x1,y1 = box
    l,t,r,b = bounds
    slope = ((x1-x0)/(y1-y0))/((r-l)/(b-t))
    if not .48 <= slope <= 2.05:
        return None
    template = _sample(model,bounds)
    image = _sample(mask,box)
    def score(test):
        return float((test & template).sum()/(test | template).sum())
    normal, mirrored = score(image), score(image[:,::-1])
    flip = mirrored > normal+.055
    confidence = mirrored if flip else normal
    if confidence < .47:
        return None
    if flip:
        image = image[:,::-1]
    def keypoint(point):
        # 小范围匹配这一行左右外缘，衣服宽度或脚的前后关系不会移动整个锚点。
        u, v = (point[0]-l)/(r-l), (point[1]-t)/(b-t)
        row = min(95,max(0,round(96*v)))
        def span(a):
            cols = np.flatnonzero(a[max(0,row-2):row+3].any(axis=0))
            return (cols[0]+cols[-1]+1)/192 if len(cols) else None
        a, m = span(image), span(template)
        if a is not None and m is not None:
            u += max(-.045,min(.045,a-m))
        if flip:
            u = 1-u
        return (float((x0+u*(x1-x0))/w),float((y0+v*(y1-y0))/h))
    points = {k:keypoint(p) for k,p in layers['points'].items()}
    return dict(points=points, box=box, bounds=bounds, flip=flip, confidence=confidence, layers=layers)


def align_offset(spec, png, fallback):
    """反解 SVG xMidYMax meet，以脚底、座面或背部为原点；不依赖图底留白。"""
    image = _decode_png_rgba(png)
    match = register(spec,image)
    if not match:
        return fallback
    h,w = image.shape[:2]
    u,v = match['points']['contact']
    if not (-.05 <= u <= 1.05 and -.05 <= v <= 1.05):
        return fallback
    flip = match['flip']
    if match['confidence'] < .62 and fallback.get('reason')=='支撑面视觉定位':
        return fallback
    x0,y0,x1,y1 = match['box']
    l,t,r,b = match['bounds']
    # 由姿态图中实际身高决定站、坐和躺的比例，避免坐下后头部也跟着缩小。
    natural = (b-t)/match['layers']['scale']*59
    fit = min(96/h,76/w)
    scale = min(1.45,max(.65,natural/((y1-y0)*fit)))
    return dict(fallback,scale=round(float(scale),5), flip_x=bool(flip),
                offset_x=round((.5-u)*w*fit*scale*(-1 if flip else 1),4),
                offset_y=round((1-v)*h*fit*scale-6,4), z_bias=0.,
                anchor=spec['support'], reason='本地骨架配准 %.0f%%' % (match['confidence']*100),
                depth_v1=depth_field(image,match,scale))


def depth_field(image, match, scale):
    """把骨架前表面映射到 SVG 76×96 框内，按屏幕方向存储，不破坏原始透明图。

    字节 0 为轮廓外，128 为支撑点的水平深度；一个单位对应 (x+y)*320 的一像素。
    不保存相机/房间坐标，换座时可以在新位置重新遮挡。
    """
    from base64 import b64encode
    import numpy as np
    h,w = image.shape[:2]
    fit = min(96/h,76/w)
    x0,y0,x1,y1 = match['box']
    l,t,r,b = match['bounds']
    sx,sy = np.meshgrid((np.arange(114)+.5)/1.5-38,(np.arange(144)+.5)/1.5-96)
    flip = match['flip']
    ix = w/2 + (-sx if flip else sx)/fit
    iy = h+sy/fit
    mask = (ix>=0)&(ix<w)&(iy>=0)&(iy<h)
    mask &= image[iy.astype(int).clip(0,h-1),ix.astype(int).clip(0,w-1),3]>40
    u,v = (ix-x0)/(x1-x0),(iy-y0)/(y1-y0)
    if flip:
        u = 1-u
    layers = match['layers']
    z = layers['depth']
    ref_x = (l+u*(r-l)).astype(int).clip(l,r-1)
    ref_y = (t+v*(b-t)).astype(int).clip(t,b-1)
    front = z[ref_y,ref_x]
    # 衣摆、蓬松头发超出简模时，优先沿用同一行最近的身体深度。
    for row in np.flatnonzero((mask & ~np.isfinite(front)).any(axis=1)):
        missing = mask[row] & ~np.isfinite(front[row])
        line = z[ref_y[row,0]]
        valid = np.flatnonzero(np.isfinite(line))
        if valid.size:
            front[row,missing] = np.interp(ref_x[row,missing], valid, line[valid])
    front[~np.isfinite(front)] = 0
    # 摄像机的竖直投影和朝向投影反变换为沿地面的距离。
    dy = ((iy/h)-match['points']['contact'][1])*h*fit*scale
    pixels_per_metre = (y1-y0)*fit*scale*layers['scale']/(b-t)
    sin = 168/320
    delta = sin*dy+(1-sin**2)**.5*front*pixels_per_metre
    # 轻微扩张轮廓，避免亚像素边缘透出座面。透明区仍由原始 alpha 决定。
    field = np.where(mask,np.clip(np.rint(delta)+128,1,255),0).astype('uint8')
    edge = np.pad(field,1)
    outer = np.maximum.reduce([edge[1:-1,:-2],edge[1:-1,2:],edge[2:,1:-1],edge[:-2,1:-1]])
    field[~mask] = outer[~mask]
    return b64encode(field.tobytes()).decode('ascii')


def review_composite(offset, reply):
    """只接受合成图的相对误差，禁止覆盖骨架姿态、镜像和支撑面。"""
    import json
    import math
    from .comm_visuals import StandeePoseMismatch
    text = str(reply or '')
    try:
        data = json.loads(text[text.index('{'):text.rindex('}')+1])
    except ValueError:
        return offset
    if not isinstance(data,dict):
        return offset
    if any(data.get(k) is False for k in ('pose_ok','visible','occlusion_ok')):
        raise StandeePoseMismatch('合成验收未通过：姿势或遮挡不符，已保留原立牌。')
    if not all(data.get(k) is True for k in ('pose_ok','visible','occlusion_ok')):
        return offset
    dx,dy = data.get('dx'), data.get('dy')
    if not all(type(d) in (int,float) and -10000 <= d <= 10000 and math.isfinite(d) for d in (dx,dy)):
        return offset
    if math.hypot(dx,dy) > 4:
        raise StandeePoseMismatch('合成偏差超过 4 个地图单位，已保留原立牌。')
    # 次像素误差不动，防止多次验收累积抖动。此处不回写世界坐标。
    if math.hypot(dx,dy) < .75:
        return dict(offset,reason='合成验收通过')
    return dict(offset,offset_x=round(offset['offset_x']+dx,3),
                offset_y=round(offset['offset_y']+dy,3),reason='合成验收微调')


def composite_actors(occupants, actor, png, offset):
    """只在离线验收页注入本次的 PNG，其他角色使用匿名标记。"""
    from base64 import b64encode
    url = 'data:image/png;base64,' + b64encode(png).decode('ascii')
    result = []
    for i, occ in enumerate(occupants):
        target = occ['id'] == actor
        row = dict(id=str(i), name='目标' if target else '在场', position=occ['position'],
                   anchor=occ['anchor'], fixed_seat=occ['fixed_seat'],is_me=target)
        if target:
            row.update(standee_url=url, standee_offset=offset, standee_cutout=True)
        result.append(row)
    return result
