"""小屋图片请求的参考分级。相机与接触关系先于历史样片，图像按内容去重。"""
import hashlib
import struct
import zlib

from ai_assist import image_mime
from .room_perspective import _chunk, _raster


def _choose(groups, limit):
    seen, result = set(), []
    for group in groups:
        for raw, note in group:
            if not raw or not image_mime(raw):
                continue
            key = hashlib.sha256(raw).digest()
            if key not in seen:
                seen.add(key)
                result.append((raw,note))
                if len(result) >= limit:
                    return result
    return result


def perspective_depth(view):
    """与第一人称简模同一相机的灰度深度图。近亮远暗，天空和空白为黑色。"""
    camera, parts = view
    h = round(432/max(1,camera.aspect))
    w = round(432*min(1,camera.aspect))
    pixels, inverse = _raster(camera, parts, w,h, with_depth=True)
    rows = bytearray()
    for n, code in enumerate(pixels):
        if n%w == 0:
            rows.append(0)
        d = inverse[n]
        rows.append(0 if code<0 or parts[code//6].material=='sky' else round(255*d/(d+.7)))
    header = struct.pack('>IIBBBBB',w,h,8,0,0,0,0)
    return (b'\x89PNG\r\n\x1a\n'+_chunk(b'IHDR',header)+_chunk(b'IDAT',zlib.compress(rows,4))
            +_chunk(b'IEND',b''))


def scene_references(plan, guide, library, previous=None):
    """仅限镜头内的人设；不向第一人称发送俯视图、平面图或名称标签。"""
    geometry, history, finishes = [], [], []
    people = {name:[] for name in plan['names']}
    if guide:
        geometry.append((guide,'PRIMARY first-person geometry. Preserve camera, crop, scale and overlaps.'))
        if plan.get('depth_needed'):
            try:
                depth = perspective_depth(plan['perspective'])
            except (ArithmeticError,ValueError,IndexError):
                depth = None
            if depth:
                geometry.append((depth,'DEPTH ONLY: same camera, near is bright. Preserve occlusion, never copy grayscale.'))
    for raw, label in library:
        if label.startswith('Background / Room environment'):
            finishes.append((raw,label+'. Finish and palette only. Never copy people, furniture, camera or layout.'))
            continue
        for name in sorted(people,key=len,reverse=True):
            prefix = 'Character: '+name
            if label==prefix or label.startswith(prefix+' ('):
                people[name].append((raw,prefix+'; identity only. Keep the specified crop.'))
                break
    if previous:
        history.append((previous,'Same camera. Current guide overrides earlier colors, materials and lighting.'))
    # 先保证每位入镜角色有一张身份图，再考虑重复人设的第二张样片。
    primary = [imgs[0] for imgs in people.values() if imgs]
    extras = [imgs[1] for imgs in people.values() if len(imgs)>1]
    return _choose((geometry,primary,history,extras,finishes[:2]),8)


def standee_references(spec, guide, selected, library, previous, spatial):
    """单人材质、手选图/首张头发参考、局部接触图、补充身份、历史图。"""
    from .room_standee import references
    refs = references(spec,guide,selected,library,None)
    first = 2 if guide else 1
    history = references(spec,None,None,[],previous) if previous and not selected else []
    contact = spatial if guide and spec['pose']!='stand' else []
    return _choose((refs[:first],contact,refs[first:],history),6)
