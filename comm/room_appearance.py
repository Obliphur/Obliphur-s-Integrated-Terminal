"""只读外观投影。常服按实物 ID 匹配，手持物单独由接触点提供。"""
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


def appearance(actor, outfit, activity='', mood=''):
    user = actor == 'user'
    model = 'user' if user else _MODELS.get(actor)
    if not model:
        return None
    prefix = 'user_' if user else model + '_daily_'
    known = _USER if user else _LAYERS
    skip = _USER_SKIP if user else {'book', 'pen', 'tablet_milk'}
    layers = set()
    missing = False
    for items in visible(outfit).values():
        for item in items:
            key = item['id'].removeprefix(prefix)
            if not item['id'].startswith(prefix) or key not in known:
                missing |= key not in skip
                continue
            layers.add(key)
            if key in ('cardigan', 'knight_coat', 'nav_jacket') and item.get('closure') == 'closed':
                layers.add('closed')
    if user:
        missing |= not any(k.endswith(('_shirt', '_tee', '_cardigan', '_vest', '_coat', '_jacket')) for k in layers)
        missing |= not any(k.endswith('_pants') for k in layers)
    else:
        missing |= not layers.intersection(('cardigan', 'shirt', 'tee')) or 'skirt' not in layers
    expression = 'neutral'
    if '睡' in activity:
        expression = 'sleep'
    elif mood == '被吵到':
        expression = 'frown'
    elif any(k in activity for k in ('读', '看书', '学习', '弹琴', '写')):
        expression = 'focus'
    elif any(k in activity for k in ('聊天', '交谈', '微笑')):
        expression = 'smile'
    return dict(model=model, layers=sorted(layers), expression=expression, missing=missing)
