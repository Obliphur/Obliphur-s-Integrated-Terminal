"""第一人称衣着与肢体简模。按身体自身朝向摆放，再由相机裁剪。"""

import math

from .comm_wardrobe import visible_items, _is_base_underwear
from .room_perspective import Part


def _tone(name, fallback):
    colors = (("深栗", 0x654036), ("炭灰棕", 0x554B48), ("深棕", 0x553A2B),
              ("深咖", 0x50392E), ("炭灰", 0x43474F), ("深灰", 0x505561),
              ("米白", 0xEFE5D3), ("灰蓝", 0x9DAFC7), ("藏青", 0x243858),
              ("棕", 0x805743), ("黑", 0x252731), ("灰", 0x90959E),
              ("白", 0xF4F1E8), ("蓝", 0x426B9F), ("绿", 0x537667),
              ("红", 0xA63B43), ("紫", 0x806498), ("黄", 0xDFBD61))
    return next((value for word, value in colors if word in name), fallback)


def book_panels(opened):
    """共用书本局部几何：手心为支点，书页朝向读者，打开时书脊稍低。"""
    for side in ((-1, 1) if opened else (0,)):
        center = .064*side
        for width, depth, low, high, color in ((.064,.099,0,.005,0x365778),
                                                (.060,.094,.005,.019,0xF1E6C9),
                                                (.064,.099,.019,.023,0x365778)):
            if opened and low > .01:
                continue
            corners = tuple((x, d, z + .45*d + side*.20*x) for z in (low, high)
                            for d in (-depth, depth) for x in (center-width, center+width))
            yield color, corners


def viewer_parts(camera, axis, kind, reclining, viewer):
    """每个可独立入镜的部位单独编号，未入镜的饰物不参与提示词或缓存。"""
    layers = visible_items(viewer["outfit"])

    def clothing(slot, skip=()):
        choices = []
        for it in layers.get(slot, []):
            name = it.get("name", "")
            if not name or _is_base_underwear(it.get("id", ""), name) or any(s in name for s in skip):
                continue
            mods = "、".join(it.get("modifiers") or [])
            choices.append((it.get("coverage") == "N", name + (f"（{mods}）" if mods else "")))
        return max(reversed(choices), key=lambda pair: pair[0], default=(False, ""))[1]

    jacket = clothing("body", ("领带", "领结", "工牌", "胸针", "围巾", "项链"))
    sleeve = clothing("body", ("领带", "领结", "工牌", "胸针", "围巾", "项链", "背心", "马甲", "无袖"))
    wrist = clothing("arms")
    glove = clothing("hands")
    pants = clothing("lower_body")
    shoes = clothing("feet", ("脚部覆盖",))
    skin = 0xD7A384
    parts, labels = [], {}
    ux, uy, eye = camera.eye
    fx, fy = axis

    def world(x, d, z):
        return ux*camera.room_m + fx*d - fy*x, uy*camera.room_m + fy*d + fx*x, z

    def limb(key, text, color, rings):
        # 截面椭圆沿肢体轴连接，局部坐标为横向、前向、高度和两条半径。
        key = "self/" + key
        labels[key] = text
        vertices, faces = [], []
        n = 10
        dz = rings[-1][2] - rings[0][2]
        dd = rings[-1][1] - rings[0][1]
        length = math.hypot(dd, dz) or 1
        for row, (x, d, z, radius, thick) in enumerate(rings):
            for i in range(n):
                a = 2*math.pi*i/n
                offset = math.sin(a)*thick/length
                vertices.append(world(x+radius*math.cos(a), d-dz*offset, z+dd*offset))
                if row:
                    j = (row-1)*n+i
                    k = (row-1)*n+(i+1)%n
                    shade = (3,5,5,3,1,0,2,4,4,2)[i]
                    faces.append((shade, (j,k,k+n,j+n)))
        faces.extend(((1, tuple(range(n))), (3, tuple(range(len(vertices)-n,len(vertices))))))
        bounds = tuple(v for coords in zip(*vertices) for v in (min(coords),max(coords)))
        parts.append(Part(key, bounds, color, "viewer", tuple(vertices), tuple(faces)))

    seated = kind in ("chair","bed","sofa","piano")
    hip = .57 if kind == "bed" else .50 if seated else .91
    lift = viewer.get("lift", 0.)
    hip += lift
    lean = {"lean": .09, "recline": .18}.get(viewer.get("pose"), 0.)
    if jacket:
        torso = [(0,.04,.625,.17,.083),(0,.32,.63,.18,.085),(0,.56,.622,.16,.074)] if reclining else [
            (0,-.105,hip,.17,.13),(0,-.119,eye-.29,.18,.132),(0,-.115,eye-.18,.19,.11)]
        if reclining:
            torso = [(x,d,z+lift,r,h) for x,d,z,r,h in torso]
        elif lean:
            torso = [(x,d+lean*(2-i),z,r,h) for i,(x,d,z,r,h) in enumerate(torso)]
        limb("top", "own clothed torso: "+jacket, _tone(jacket,0x586577), torso)

    for side, sign in (("left",-1),("right",1)):
        if pants:
            if reclining:
                leg = [(.084,.48,.625,.082,.072),(.103,.93,.643,.075,.08),
                       (.11,1.07,.625,.067,.063),(.125,1.38,.608,.051,.052)]
                foot_d, foot_z = 1.41, .635
            elif seated:
                leg = [(.087,.015,hip+.055,.085,.077),(.117,.365,hip+.045,.071,.07),
                       (.12,.425,hip+.02,.063,.058)]
                foot_d, foot_z = .43,.065
            else:
                leg = [(.092,-.023,.97,.092,.09),(.112,.063,.51,.072,.072),(.12,.045,.105,.056,.065)]
                foot_d, foot_z = .08,.065
            if reclining:
                leg = [(x,d,z+lift,r,h) for x,d,z,r,h in leg]
                foot_z += lift
            elif lean:
                leg = [(x,d+lean,z,r,h) for x,d,z,r,h in leg]
                foot_d += lean
            limb(side+"Leg", side+" trouser leg: "+pants, _tone(pants,0x464958),
                 [(sign*x,d,z,r,h) for x,d,z,r,h in leg])
            if seated and not reclining:
                limb(side+"Shin", side+" lower leg: "+pants, _tone(pants,0x464958),
                     [(sign*.12,.415+lean,hip+.04,.068,.066),(sign*.12,.385+lean,.115,.053,.055)])
            if shoes:
                limb(side+"Foot", side+" foot: "+shoes, _tone(shoes,0x533B34),
                     [(sign*.12,foot_d-.095,foot_z,.055,.057),
                      (sign*.12,foot_d+.08,foot_z,.065,.06),
                      (sign*.12,foot_d+.16,foot_z,.05,.035)])

        state = viewer["hands"].get(side, "free")
        if reclining:
            elbow, wrist_pos, tip = (.21,.32,.637),(.162,.564,.704),(.096,.726,.704)
        elif kind == "piano":
            elbow, wrist_pos, tip = (.21,.086,.81),(.132,.352,.835),(.103,.525,.798)
        elif kind == "chair" and viewer["at_desk"]:
            elbow, wrist_pos, tip = (.215,.094,.813),(.147,.36,.81),(.113,.52,.797)
        elif seated:
            elbow, wrist_pos, tip = (.21,.06,hip+.19),(.134,.315,hip+.154),(.104,.48,hip+.125)
        elif kind == "desk":
            elbow, wrist_pos, tip = (.21,.103,1.07),(.15,.342,.978),(.103,.49,.921)
        else:
            elbow, wrist_pos, tip = (.225,0,1.067),(.221,.047,.802),(.2,.067,.628)
        if reclining:
            elbow, wrist_pos, tip = [(x,d,z+lift) for x,d,z in (elbow,wrist_pos,tip)]
        if state in ("holding","held","reaching","carrying"):
            lateral = viewer.get("offsets", {}).get(side, 0.)
            reach = .62 if state == "reaching" else .54
            x = .095 + sign*.13*lateral
            z = eye - (.18 if reclining else .27 if state == "reaching" else .32)
            elbow = (.21,.22,eye-.40 if not reclining else eye-.24)
            wrist_pos = (x+.035,reach-.16,z-.045)
            tip = (x,reach,z)
            if state == "carrying":
                name = viewer.get("objects", {}).get(side,"item")
                two = viewer.get("two_handed")
                if not two or side == 'right':
                    center = 0 if two else sign*x
                    width = .15 if two else .092
                    desc = ("both hands carry " if two else side+" hand carries ") + name
                    if side in viewer.get('books', {}):
                        opened = viewer['books'][side]
                        key = 'self/' + side + 'Object'
                        labels[key] = desc + (' (open book)' if opened else ' (closed book)')
                        faces = ((0,(0,2,6,4)), (1,(1,3,7,5)), (2,(0,1,5,4)),
                                 (3,(2,3,7,6)), (4,(0,1,3,2)), (5,(4,5,7,6)))
                        for color, corners in book_panels(opened):
                            vertices = tuple(world(center+u, reach-.04+d, z+.022+h) for u,d,h in corners)
                            bounds = tuple(v for axis_values in zip(*vertices) for v in (min(axis_values),max(axis_values)))
                            parts.append(Part(key, bounds, color, 'viewer', vertices, faces))
                    else:
                        limb(side+"Object", desc, 0x395679,
                             [(center,reach-.12,z-.074,width,.044),(center,reach+.08,z-.04,width,.022)])

        def interp(a, b, t, radius, thick):
            x,d,z = (v+(w-v)*t for v,w in zip(a,b))
            return sign*x,d,z,radius,thick

        short = not sleeve or any(word in sleeve for word in ("短袖","卷起","挽起","卷袖"))
        arm_color = skin if short else _tone(sleeve,0x536579)
        arm_label = side+" forearm" + ("" if short else " sleeve: "+sleeve)
        limb(side+"Arm", arm_label, arm_color,
             [interp(elbow,wrist_pos,t,r,r*.91) for t,r in ((0,.063),(.68,.051),(.88,.046),(.99,.037))])
        if not short:
            limb(side+"Cuff", side+" cuff: "+sleeve, arm_color,
                 [interp(elbow,wrist_pos,t,.048,.043) for t in (.79,.91)])
        if wrist and (("右" in wrist and sign == 1) or ("右" not in wrist and sign == -1) or "双" in wrist):
            limb(side+"Wrist", side+" wrist: "+wrist, _tone(wrist,0x514038),
                 [interp(elbow,wrist_pos,t,.043,.039) for t in (.91,1.)])
            if "表" in wrist:
                x,d,z,_,_ = interp(elbow,wrist_pos,.95,0,0)
                limb(side+"Wrist", side+" wrist: "+wrist, 0xC8C8C2,
                     [(x,d-.02,z+.038,.014,.006),(x,d,z+.038,.021,.006),(x,d+.02,z+.038,.014,.006)])
        hand = side+" hand ("+state+")" + (": "+glove if glove else "")
        hand_color = _tone(glove,0x524942) if "手套" in glove else skin
        limb(side+"Hand", hand, hand_color,
             [interp(wrist_pos,tip,t,r,h) for t,r,h in ((-.075,.031,.025),(.27,.045,.026),(.57,.044,.021))])
        for j, end in enumerate((.93,1.,.95,.83)):
            finger = []
            for t,r in ((.50,.011),(.7,.010),(end,.007)):
                x,d,z,_,_ = interp(wrist_pos,tip,t,0,0)
                finger.append((x+sign*(j-1.5)*(.019+.005*t),d,z-.009*(t-.5),r,r))
            limb(side+"Hand",hand,hand_color,finger)
        limb(side+"Hand",hand,hand_color,
             [(x-sign*offset,d,z-.009,r,r) for t,offset,r in ((.12,.023,.017),(.36,.05,.014),(.61,.061,.01))
              for x,d,z,_,_ in [interp(wrist_pos,tip,t,0,0)]])
    return tuple(parts), labels
