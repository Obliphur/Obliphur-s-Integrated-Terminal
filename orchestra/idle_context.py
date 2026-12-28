"""只收缩下次模型输入，不删聊天原文、任务步骤或长期记忆。"""
import json
from . import metering


def _tokens(row):
    # 与 engine.turn 重建时传入的历史字段一致，不计 UI 元数据和已折叠部分。
    fields = [row.get('sender', ''), row.get('user', ''), row.get('document', ''),
              row.get('answer') or row.get('result', '')]
    return metering.estimate(json.dumps(fields, ensure_ascii=False))


def _excerpt(value, limit):
    text = str(value or '').strip().replace('\n', ' ')
    return text if len(text) <= limit else text[:limit*2//3] + '…' + text[-limit//3:]


def compress(chat, room, graph):
    if (not room.get('auto_compact', True) or room.get('portal') or room['id'] == 'main'
            or chat.get('context') == 'none' or chat.get('target') != room['id']):
        return False
    history = chat['history']
    cut = max(0, int(chat.get('cut') or 0))
    visible = history[cut:]
    if not visible:
        return False
    ref = chat.get('context_profile') or room.get('profile')
    window = graph.get('profile_limits', {}).get(ref, {}).get('context_window_tokens', 32000)
    threshold = window * room.get('compact_percent', 25) // 100
    fixed = metering.estimate(chat.get('memory', ''))
    prev = chat.get('summary', '')
    costs = [_tokens(row) for row in visible]
    if fixed + metering.estimate(prev) + sum(costs) < threshold:
        return False
    # 压缩到阈值以下并留出余量。尚未交付的消息必须保留原文，不能推进到其后。
    budget = max(32, (threshold - fixed) * 3 // 4)
    keep = 0
    remaining = budget * 2 // 3
    for cost in reversed(costs):
        if cost > remaining:
            break
        remaining -= cost
        keep += 1
    fold = min(len(visible) - keep, next((i for i, row in enumerate(visible) if row.get('pending')), len(visible)))
    if not fold:
        return False
    # 也处理只有一轮的长附件、超长回复。摘要长度受限，不调用外部模型。
    cap = min(8000, max(32, budget - sum(costs[fold:])))
    lines = [prev]
    for row in visible[:fold]:
        user = _excerpt(row.get('user'), min(160, cap//3))
        result = _excerpt(row.get('answer') or row.get('result'), min(240, cap//3))
        doc = _excerpt(row.get('document'), min(128, cap//5))
        lines.append(f"- {row.get('sender') or 'main'}：{user} {doc} → {result}")
    chat['summary'] = '\n'.join(lines).strip()[-cap:]
    chat['cut'] = cut + fold
    # 旧客户端续接标识仍然指向完整上下文，必须让下一轮从本地摘要重建。
    chat.pop('sid', None)
    chat.pop('store', None)
    return True


def rescan(desk):
    with desk.lock:
        desk.context_dirty.update(p.stem for p in desk.folder.glob('*.json')
                                  if len(p.stem) == 24 and all(c in '0123456789abcdef' for c in p.stem))


def drain(desk, graph, rooms, busy):
    # 每个脏会话只检查一次，工作中或暂时无法写入的会话留待下次检查。
    with desk.lock:
        for key in tuple(desk.context_dirty):
            if key in desk.busy:
                continue
            try:
                chat = desk.load(key)
                room = rooms.get(chat.get('target'))
                if room and (room.get('paused') or busy(room['id'])):
                    continue
                if room and chat.get('id') == key and compress(chat, room, graph):
                    desk.save(chat)
            except FileNotFoundError:
                pass
            except OSError:
                continue
            except (ValueError, KeyError, TypeError, AttributeError):
                # 损坏的旧会话不影响其他员工，也不覆盖原文件。
                pass
            desk.context_dirty.discard(key)
