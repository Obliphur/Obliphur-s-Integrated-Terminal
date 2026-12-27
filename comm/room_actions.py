"""小屋动作事务：只在独立副本规划，持久化成功后再发布。"""
import copy
import json
import logging
import os
import time


class Rejected(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _draft(store, events):
    draft = copy.copy(store)
    for key, value in vars(store).items():
        if isinstance(value, (list, dict, set)):
            setattr(draft, key, copy.deepcopy(value))
    # 老的日志与奖励入口会调用 save；副本不产生任何对外副作用。
    draft._planning = True
    draft.on_clothing_event = lambda *args: events.append(copy.deepcopy(args))
    draft.on_map_changed = None
    return draft


def run(store, actor, room, intent, planner, *, preview=False, confirm=None,
        management=False, new_turn=False):
    """权限、操作者与确认函数仅由调用层提供，不接受意图里的身份声明。"""
    events = []
    request = str(intent.get('request_id') or '')
    key = json.dumps([actor, request], ensure_ascii=False)
    signature = json.dumps([room, management, intent], sort_keys=True, ensure_ascii=False)

    def result(code, message='', changes=None):
        return dict(ok=code == 'OK', code=code, message=message,
                    changes=changes or {}, revision=store.action_revision)

    def plan():
        draft = _draft(store, events)
        if new_turn:
            for side in ('right', 'left'):
                if draft._hand_used_for_clothing(actor, side):
                    draft._set_hand(actor, side, 'free', '')
        return draft, planner(draft, actor, room, intent, management)

    with store._lock:
        if store.migration_report['conflicts']:
            return result('SAVE_CONFLICT', '小屋存档存在冲突，已暂停写入')
        cached = store.action_results.get(key) if request else None
        if cached:
            if cached['signature'] != signature:
                return result('REQUEST_CONFLICT', '请求编号已使用')
            return copy.deepcopy(cached['result'])
        rev = store.action_revision
        if os.path.isfile(store.path) and store._legacy_bytes is None:
            try:
                with open(store.path, encoding='utf-8') as stream:
                    disk = json.load(stream)
                if disk.get('action_revision', 0) != rev:
                    return result('STALE_STATE', '其他窗口已更新小屋，请重新读取存档')
            except (OSError, ValueError, AttributeError):
                return result('SAVE_FAILED', '无法核对存档版本，未更改小屋状态')
        if intent.get('expected_revision', rev) != rev:
            return result('STALE_STATE', '物品位置已变化，请刷新后重试')
        try:
            draft, changes = plan()
            if not changes:
                return result('OK')
            target = changes.get('confirm_by')
            if target:
                if preview or not confirm:
                    return result('CONSENT_REQUIRED', '等待对方确认', changes)
                deadline = time.monotonic() + 60
                if confirm(target, copy.deepcopy(changes)) is not True:
                    return result('CONSENT_DECLINED', '对方未同意本次操作')
                if store.action_revision != rev or time.monotonic() > deadline:
                    return result('STALE_STATE', '本次确认已失效')
                events.clear()
                draft, checked = plan()
                if checked != changes:
                    return result('STALE_STATE', '操作内容已变化，请重新确认')
            if preview:
                return result('OK', changes=changes)
        except Rejected as error:
            return result(error.code, str(error))
        except OSError:
            return result('SAVE_FAILED', '物品处理失败，未更改小屋状态')
        if store.action_revision != rev:
            return result('STALE_STATE', '物品位置已变化，请刷新后重试')
        answer = result('OK', changes=changes)
        answer['revision'] = rev + 1
        if request:
            draft.action_results[key] = dict(signature=signature, result=copy.deepcopy(answer))
            while len(draft.action_results) > 256:
                del draft.action_results[next(iter(draft.action_results))]
        draft._planning = False
        try:
            draft.save()
        except (OSError, ValueError, TypeError):
            return result('SAVE_FAILED', '保存失败，未更改小屋状态')
        store._legacy_bytes = draft._legacy_bytes
        store.__dict__.update({k: v for k, v in vars(draft).items()
                               if (isinstance(v, (dict, list, set, int)) and k != '_planning'
                                   and v != getattr(store, k, None))})
    if callable(store.on_clothing_event):
        for args in events:
            try:
                store.on_clothing_event(*args)
            except Exception:
                logging.exception('换装已保存，通知失败')
    return answer
