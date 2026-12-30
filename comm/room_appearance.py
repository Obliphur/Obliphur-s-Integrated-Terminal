"""只读外观投影。常服按实物 ID 匹配，手持物单独由接触点提供。"""
from clothing_design import clean_visual_spec
from .room_body import _tone
from .room_layers import visible

# 保留每件的配色归属，允许跨套装混搭；手中物品不参与服装合成。
_USER = set('forest_tee forest_shirt forest_cardigan forest_watch forest_pants forest_socks '
            'forest_shoes forest_bag knight_shirt knight_tie knight_vest knight_coat knight_pants '
            'nav_glasses nav_tee nav_shirt nav_jacket nav_clip nav_watch nav_pants nav_socks '
            'nav_shoes white_socks brown_leather_shoes'.split())
_USER_SKIP = {'underwear_top', 'underwear_bottom', 'forest_score_folder', 'nav_thermos',
              'forest_pants_feet', 'nav_pants_feet', 'knight_pants_feet'}

_MODELS = {name + '.txt': name.lower() for name in ('Claudia', 'Charlotte', 'Gemina')}
_LAYERS = set('hairpin earrings glasses shirt tee bow tie cardigan watch bracelet skirt '
              'tights socks shoes sneakers bag headphones'.split())


# 旧衣物没有裁片时只取能确认的版型和主色，不推断穿脱、覆盖、所有权或手中物品。
# 身体与下装的普通配饰不应把整件外衣或裤子染色。
_LEGACY = {
    'body': (('挎包|背包', 'bag', 'bag'), ('领带|领巾', 'neckwear', 'tie'),
             ('领结|胸针|胸章', 'neckwear', 'bow'),
             ('外套|大衣|开衫|外披|披风|披肩|斗篷|披衣|轻甲|长礼服', 'outer_style', 'coat'),
             ('衬衫|上衣|马甲|背心|长衣|礼服|连衣裙|长裙|短袖|毛衣|卫衣|T恤|T 恤', 'top_style', 'shirt')),
    'lower_body': (('裤', 'bottom_style', 'pants'), ('裙', 'bottom_style', 'skirt')),
    'face': (('眼镜', 'accessory', 'glasses'), ('耳坠|耳环|耳钉', 'accessory', 'earrings')),
    'head': (('发饰|发卡|发夹|发带|细冠', 'headwear', 'hairpin'),),
    'feet': (('鞋|靴', 'shoe_style', 'shoes'), ('连裤袜', 'socks', 'tights'), ('袜', 'socks', 'socks')),
    'arms': (('表|手绳|手链|手镯', 'wristwear', 'watch'),),
    'hands': (('手套', 'gloves', 'gloves'),),
    'external': (('挎包|背包|书包|单肩包', 'bag', 'bag'),),
}


def _legacy_visual(item, part):
    name = item.get('name', '')
    if part == 'feet' and item.get('pair'):
        return None  # 连体下摆的脚部占位不等于又穿了一双鞋。
    for words, slot, template in _LEGACY.get(part, ()):
        if any(word in name for word in words.split('|')):
            color = _tone(name, 0x526887 if part == 'body' else 0x485266)
            return dict(v=1, slot=slot, color=f'#{color:06x}', template=template, fallback=True)
    return None


def appearance(actor, outfit, activity='', mood=''):
    user = actor == 'user'
    model = 'user' if user else _MODELS.get(actor)
    if not model:
        return None
    prefix = 'user_' if user else model + '_daily_'
    known = _USER if user else _LAYERS
    skip = _USER_SKIP if user else {'book', 'pen', 'tablet_milk'}
    layers, visuals = set(), []
    missing = False
    for part, items in visible(outfit).items():
        for item in items:
            iid = item['id']
            key = iid.removeprefix(prefix)
            native = iid.startswith(prefix) and key in known
            if native:
                layers.add(key)
                if key in ('cardigan', 'knight_coat', 'nav_jacket') and item.get('closure') == 'closed':
                    layers.add('closed')
            elif (iid.startswith(prefix) and key in skip) or iid.endswith(('_underwear_top', '_underwear_bottom', '_bra')):
                continue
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
    look = dict(model=model, layers=sorted(layers), expression=expression, missing=missing)
    if visuals:
        look['visuals'] = visuals
    return look
