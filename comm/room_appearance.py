"""只读外观投影。常服按实物 ID 匹配，手持物单独由接触点提供。"""
import re

from clothing_design import clean_visual_spec
from .room_body import _tone
from .room_layers import visible

# 保留每件的配色归属，允许跨套装混搭；手中物品不参与服装合成。
_USER = set('forest_tee forest_shirt forest_cardigan forest_watch forest_pants forest_socks '
            'forest_shoes forest_bag knight_shirt knight_tie knight_vest knight_coat knight_pants '
            'nav_glasses nav_tee nav_shirt nav_jacket nav_clip nav_watch nav_pants nav_socks '
            'nav_shoes white_socks brown_leather_shoes'.split())
_HELD = {'user_forest_score_folder', 'user_nav_thermos', 'claudia_daily_book', 'charlotte_daily_pen',
         'gemina_daily_tablet_milk', 'claudia_formal_fan', 'charlotte_formal_folio', 'gemina_formal_clutch',
         'user_formal_invitation', 'nav_space_terminal', 'knight_ink_letter', 'nav_coord_folio'}

_MODELS = {name + '.txt': name.lower() for name in ('Claudia', 'Charlotte', 'Gemina')}
_LAYERS = set('hairpin earrings glasses shirt tee bow tie cardigan watch bracelet skirt '
              'tights socks shoes sneakers bag headphones'.split())


# 旧衣物没有裁片时只取能确认的版型和主色，不推断穿脱、覆盖、所有权或手中物品。
# 身体与下装的普通配饰不应把整件外衣或裤子染色。
_BAG = ('挎包|背包|书包|单肩包|斜挎托特包|剑桥包', 'bag', 'bag')
_HEADPHONES = ('耳机|耳麦', 'headwear', 'headphones')
_GLASSES = ('眼镜|目镜', 'accessory', 'glasses')
_BRACELET = ('手绳|手链|手镯|手环|腕带|腕链', 'wristwear', 'bracelet')
_WATCH = ('腕表|手表|电子表|机械表', 'wristwear', 'watch')
_LEGACY = {
    'body': (_BAG, _HEADPHONES, ('领带|领巾', 'neckwear', 'tie'), ('领结|胸针|胸章', 'neckwear', 'bow'),
             ('马甲|背心', 'top_style', 'vest'), ('开衫', 'outer_style', 'cardigan'),
             ('大衣|长外套|长款外套|长礼服|长外披|长披风|曳地披风|长风衣|长款风衣', 'outer_style', 'long_coat'),
             ('外套|夹克|风衣|外披|披风|披肩|斗篷|披衣|轻甲', 'outer_style', 'coat'),
             ('衬衫|衬衣', 'top_style', 'shirt'), ('T恤|打底衫|短袖', 'top_style', 'tee'),
             ('上衣|长衣|礼服|礼裙|连衣裙|长裙|毛衣|卫衣', 'top_style', 'shirt')),
    'lower_body': (('短裤|热裤', 'bottom_style', 'shorts'), ('裙', 'bottom_style', 'skirt'),
                   ('裤', 'bottom_style', 'pants')),
    'face': (_HEADPHONES, _GLASSES, ('耳坠|耳环|耳钉', 'accessory', 'earrings')),
    'head': (_HEADPHONES, _GLASSES, ('帽', 'headwear', 'hat'),
             ('发饰|发卡|发夹|发带|发梳|发簪|细冠|蝴蝶结', 'headwear', 'hairpin')),
    'feet': (('靴', 'shoe_style', 'boots'), ('运动鞋|跑鞋|球鞋|帆布鞋|板鞋|德训鞋', 'shoe_style', 'sneakers'),
             ('鞋', 'shoe_style', 'shoes'), ('连裤袜', 'socks', 'tights'), ('袜', 'socks', 'socks')),
    'arms': (_WATCH, _BRACELET, ('护袖|袖套|束袖|垂袖', 'sleeve_style', 'sleeves')),
    'hands': (('手套', 'gloves', 'gloves'), _WATCH, _BRACELET),
    'external': (_BAG,),
}


def _legacy_visual(item, part):
    if part == 'feet' and item.get('pair'):
        return None  # 没有明确裁片时，不把连体下摆猜成鞋袜。
    # 名称括号中常写内衬或别针等细节，不能覆盖主体版型、颜色。
    name = (item.get('name') or '').split('（', 1)[0].split('(', 1)[0]
    name = ''.join(name.split()).upper()
    if name.endswith(('披风扣', '裤链', '裤带', '裙链')) or '内裤' in name or '内衣' in name:
        return None
    for words, slot, template in _LEGACY.get(part, ()):
        if any(word in name for word in words.split('|')):
            default = 0x526887 if part == 'body' else 0x485266
            color = _tone(name, 0xCFAC86 if '驼色' in name else default)
            return dict(v=1, slot=slot, color=f'#{color:06x}', template=template, fallback=True)
    return None


def clean_hair(style, color):
    """写入和读档共用；None 表示非法，空字典表示恢复默认。"""
    if not isinstance(style, str) or style not in ('', 'short', 'bob', 'long', 'pony', 'twin'):
        return None
    if not isinstance(color, str) or (color and not re.fullmatch(r'#[0-9a-fA-F]{6}', color)):
        return None
    return dict(hair_style=style, hair_color=color.lower()) if style or color else {}


def appearance(actor, outfit, activity='', mood='', *, hair=None, preview=False):
    # 自定义角色只在试穿或指定发型发色时借用通用像素骨架，默认场景仍使用原头像。
    model = _MODELS.get(actor, 'user')
    user = model == 'user'
    if user and actor != 'user' and not (preview or hair):
        return None
    prefix = 'user_' if user else model + '_daily_'
    known = _USER if user else _LAYERS
    layers, visuals = set(), []
    missing = False
    # 保留 visible 的部位内顺序（由内到外）；同槽可以有多件，开合与部分可见只属于对应行。
    for part, items in visible(outfit).items():
        for item in items:
            iid = item['id']
            name = item.get('name') or ''
            # 连体裙裤的脚部和长手套的臂部只是占位，不能重复套用主体裁片。
            if (iid in _HELD or iid.endswith(('_underwear_top', '_underwear_bottom', '_bra'))
                    or '手持' in name or '手拿' in name
                    or (part == 'feet' and ('脚部覆盖' in name or iid.endswith('_pants_feet')))
                    or (part == 'arms' and item.get('pair') and '手套' in name)):
                continue
            key = iid.removeprefix(prefix)
            native = iid.startswith(prefix) and key in known
            if native:
                layers.add(key)
                if key in ('cardigan', 'knight_coat', 'nav_jacket') and item.get('closure') == 'closed':
                    layers.add('closed')
            visual = clean_visual_spec(item.get('visual_spec'))
            if not visual and not native:
                visual = _legacy_visual(item, part)
                missing = True
            if visual:
                row = dict(visual, id=iid, part=part)
                if item.get('closure') in ('open', 'closed'):
                    row['closure'] = item['closure']
                if item.get('partial'):
                    row['partial'] = True
                visuals.append(row)
    slots = {v['slot'] for v in visuals}
    if user:
        upper = any(k.endswith(('_shirt', '_tee', '_cardigan', '_vest', '_coat', '_jacket')) for k in layers)
        lower = any(k.endswith('_pants') for k in layers)
    else:
        upper = layers.intersection(('cardigan', 'shirt', 'tee'))
        lower = 'skirt' in layers
    missing |= not (upper or slots.intersection(('top_style', 'outer_style')))
    missing |= not (lower or 'bottom_style' in slots)
    expression = 'neutral'
    if '睡' in activity:
        expression = 'sleep'
    elif mood == '被吵到':
        expression = 'frown'
    elif any(k in activity for k in ('读', '看书', '学习', '弹琴', '写')):
        expression = 'focus'
    elif any(k in activity for k in ('聊天', '交谈', '微笑')):
        expression = 'smile'
    hair = hair or {}
    look = dict(model=model, layers=sorted(layers), expression=expression, missing=missing,
                hair_style=hair.get('hair_style', ''), hair_color=hair.get('hair_color', ''))
    if visuals:
        look['visuals'] = visuals
    return look
