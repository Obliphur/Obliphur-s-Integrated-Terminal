"""小屋原创裁片：HTTP 工作线程请求文本模型，试穿票据仅在当前页面有效。"""
import copy
import json
import logging
import secrets
import threading
import time

import ai_assist
from clothing_design import original_designs, parse_design_reply, valid_design_slots
from comm.comm_wardrobe import ROOM_GARMENT_ID, normalize_items
from comm.room_actions import Rejected, run
from comm.room_dressing import ids
from comm.room_inventory import return_items
from comm.room_layers import spec


_TTL = 600
# 互斥槽位、遮挡和操作规则来自本地衣层，绝不取用模型提供的穿脱参数。
_PARTS = {
    'top_style': ('body', 'C', 'user_forest_shirt'),
    'outer_style': ('body', 'N', 'user_knight_coat'),
    'bottom_style': ('lower_body', 'C', 'user_forest_pants'),
    'neckwear': ('body', 'N', 'user_nav_clip'),
    'headwear': ('head', 'N', None),
    'accessory': ('face', 'N', None),
}


def _item(slot, design):
    part, coverage, template = _PARTS[slot]
    wear = (copy.deepcopy(spec({'id': template})) if template else
            dict(layer=10, slot=slot, regions=[slot]))
    item = dict(id='garment_' + secrets.token_hex(16), name=design['name'], part=part,
                coverage=coverage, wear_spec=wear, visual_spec=design, origin='room_garment')
    if slot == 'outer_style':
        item['closure'] = 'open'
    clean, = normalize_items([item])
    if clean.get('origin') != 'room_garment':
        raise ValueError('款名或裁片无效，请重新设计')
    return clean


def _error(text):
    return dict(ok=False, toast=text, warn=True)


def _at(page, rid):
    store = page.store
    return (not getattr(page, '_destroyed', False) and not store.migration_report['conflicts']
            and store.occupants.get('user') == rid == store.current_room_id()
            and store.rooms[rid]['wardrobe'].get('enabled') and page._at_wardrobe())


def _tickets(page):
    if not hasattr(page, '_garment_tickets'):
        page._garment_tickets = {}
    tickets = page._garment_tickets
    now = time.monotonic()
    for key, (expires, _, _, _) in list(tickets.items()):
        if expires <= now:
            del tickets[key]
    return tickets


def preview_items(page, ticket):
    """供衣柜试搭使用，调用方不能修改待确认的原件。"""
    with page.store._lock:
        row = _tickets(page).get(ticket) if isinstance(ticket, str) else None
        if not row:
            return []
        _, rid, actor, items = row
        if not _at(page, rid) or actor not in page.store.occupants_in(rid):
            return []
        return copy.deepcopy(items)


def _preview(page, rid, text, slots, actor):
    if actor not in page.store.occupants_in(rid):
        return _error('试穿角色已离开房间')
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 600:
        return _error('请填写 1～600 字的设计需求')
    if not valid_design_slots(slots):
        return _error('请选择 1～6 个不同的原创部位')
    slots = list(slots)
    try:
        comm = page.comm
        profile = comm.main_profile() if hasattr(comm, 'main_profile') else comm.profile('')
        remote = profile.get('kind') == 'device'
        chat = comm.remote_chat if remote else comm.chat_fn
        if not callable(chat):
            return _error('默认文本模型不可用')
    except Exception:
        return _error('请先配置默认文本模型')
    if not hasattr(page, '_garment_lock'):
        page._garment_lock = threading.Lock()

    def generate(prompt, data, kind, limit):
        try:
            if not remote:
                ai_assist.check_profile(profile)
            messages = [dict(role='user', content=json.dumps(data, ensure_ascii=False))]
            raw = chat(profile, prompt, messages, max_tokens=min(16384, 4096 * len(slots)),
                       temperature=.7, timeout=120.)
        except Exception as exc:
            raise ValueError('服装设计失败，请检查默认文本模型配置或稍后重试') from exc
        return parse_design_reply(raw, kind, limit)

    def issue(items):
        from .room_closet import try_on
        with page.store._lock:
            if not _at(page, rid) or actor not in page.store.occupants_in(rid):
                return _error('已离开原衣柜，请重新设计')
            look = try_on(actor, page._menu_outfit(actor), items, hair=page.store.hair.get(actor))
            tickets = _tickets(page)
            if len(tickets) >= 8:
                del tickets[next(iter(tickets))]
            ticket = secrets.token_urlsafe(24)
            tickets[ticket] = (time.monotonic() + _TTL, rid, actor, items)
            return dict(ok=True, ticket=ticket, items=copy.deepcopy(items), look=look)

    def work():
        if not page._garment_lock.acquire(blocking=False):
            return _error('已有衣物正在设计，请稍后再试')
        try:
            designs = original_designs(slots, text.strip(), generate, batch=len(slots) > 1)
            items = [_item(slot, design) for slot, design in designs.items()]
            return page._call_on_ui(lambda: issue(items))
        except ValueError as exc:
            return _error(str(exc))
        finally:
            page._garment_lock.release()

    return {'_garment_job': work}


def _delete(store, rid, key):
    loc = store.clothing_locations.get(key, {})
    item = loc.get('item') or {}
    inventory = store.rooms[rid]['wardrobe']['items']
    if (loc.get('state') != 'wardrobe' or loc.get('room_id') != rid or item.get('id') != key
            or item.get('origin') != 'room_garment' or item.get('pair') or item not in inventory
            or any(key in ids(outfit) for outfit in store.outfits.values())):
        raise Rejected('ITEM_UNREACHABLE', '只能删除当前衣柜中未穿戴的原创单品')
    for room in store.rooms.values():
        for presets in room['wardrobe'].get('outfits', {}).values():
            if any(key in ids(preset['outfit']) for preset in presets):
                raise Rejected('IN_USE', '已有配装使用这件衣物，请先修改配装')
    inventory.remove(item)
    del store.clothing_locations[key]


def garment_action(page, body):
    """仅确认入柜和删除走存档事务；从不接受客户端回传的衣物或模型配置。"""
    op, ticket, key = body.get('op'), body.get('ticket'), body.get('id')
    store = page.store
    with store._lock:
        if op == 'discard':
            if not isinstance(ticket, str) or not _tickets(page).pop(ticket, None):
                return _error('预览已失效')
            return dict(ok=True)
        rid = store.current_room_id()
        if (not _at(page, rid) or body.get('room_id', rid) != rid
                or body.get('wardrobe_room_id', rid) != rid):
            return _error('请先走到对应衣柜旁')
        if op == 'preview':
            return _preview(page, rid, body.get('prompt'), body.get('slots'), body.get('actor_id', 'user'))
        if op == 'save':
            items = preview_items(page, ticket)
            if not items:
                return _error('预览已失效或不属于当前衣柜，请重新设计')
        elif op != 'delete' or not isinstance(key, str) or not ROOM_GARMENT_ID.fullmatch(key):
            return _error('无效的衣物操作')

        def plan(draft, actor, room, intent, management):
            if op == 'delete':
                _delete(draft, room, key)
                return dict(deleted=key)
            # 与读档的 normalize_items 上限一致；不能让最后一件在下次启动时被截掉。
            if len(draft.rooms[room]['wardrobe']['items']) + len(items) > 300:
                raise Rejected('NO_DESTINATION', '衣柜空间不足')
            if any(item['id'] in draft.clothing_locations for item in items):
                raise Rejected('ITEM_EXISTS', '这件衣物已入柜')
            return_items(draft, actor, actor, room, items, 'wardrobe')
            return dict(saved=[item['id'] for item in items])

        result = run(store, 'user', rid, {'op': op}, plan)
        if not result['ok']:
            return _error(result['message'])
        if op == 'save':
            del page._garment_tickets[ticket]
    result['toast'] = '已放入衣柜' if op == 'save' else '已删除衣物'
    # 已持久化的事务不能因页面关闭或快照异常而被前端误判为失败。
    try:
        if getattr(page, '_web_server', None):
            page._web_server.notify_update('refresh')
        if hasattr(page, '_build_web_state'):
            result['state'] = page._build_web_state()
    except Exception:
        logging.exception('衣柜已更新，刷新页面失败')
    return result
