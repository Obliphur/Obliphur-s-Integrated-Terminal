"""只读外观投影。常服按实物 ID 匹配，手持物单独由接触点提供。"""
from .room_layers import visible

_MODELS = {name + '.txt': name.lower() for name in ('Claudia', 'Charlotte', 'Gemina')}
_LAYERS = set('hairpin earrings glasses shirt tee bow tie cardigan watch bracelet skirt '
              'tights socks shoes sneakers bag headphones'.split())


def appearance(actor, outfit, activity='', mood=''):
    if actor == 'user':
        return dict(model='user', layers=[], expression='neutral', missing=False)
    model = _MODELS.get(actor)
    if not model:
        return None
    prefix = model + '_daily_'
    layers = set()
    missing = False
    for items in visible(outfit).values():
        for item in items:
            key = item['id'].removeprefix(prefix)
            if item['id'].startswith(prefix) and key in _LAYERS:
                layers.add(key)
                if key == 'cardigan' and item.get('closure') == 'closed':
                    layers.add('closed')
            elif key not in ('book', 'pen', 'tablet_milk'):
                missing = True
    if not layers.intersection(('cardigan', 'shirt', 'tee')) or 'skirt' not in layers:
        missing = True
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
