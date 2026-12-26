"""双端课时和复习资料的合并规则，与安卓 CourseSync 保持一致。"""
import copy
import re
import time
import uuid


def stamp(row, key='sync_rev'):
    """毫秒相同时沿用本条记录的逻辑时钟，并用随机后缀裁决离线并发。"""
    old = str(row.get(key, '')).partition('-')[0]
    tick = max(time.time_ns() // 1_000_000, int(old) + 1 if old.isascii() and old.isdigit() and len(old) <= 13 else 0)
    row[key] = f'{tick:013d}-{uuid.uuid4().hex}'


def merge_lesson(local, remote):
    # 每次主动重置开启一轮新进度。同一轮仍保留较高的完成状态。
    rank = {'todo': 0, 'in_progress': 1, 'done': 2}
    reset = str(remote.get('reset_rev') or '')
    previous = str(local.get('reset_rev') or '')
    status = remote.get('status') or 'todo'
    fresh = reset > previous
    changed = False
    if status in rank and (fresh or (reset == previous and rank[status] > rank.get(local.get('status'), 0))):
        local.update(status=status, reset_rev=reset,
                     completed_at=str(remote.get('completed_at') or '') if status == 'done' else '',
                     passed_by=str(remote.get('passed_by') or '') if status == 'done' else '')
        changed = True
    reviews = int(remote.get('review_count') or 0)
    if reviews > int(local.get('review_count') or 0):
        local['review_count'] = reviews
        changed = True
    newer = str(remote.get('updated_at') or '') > str(local.get('updated_at') or '')
    rev = str(remote.get('note_rev') or '')
    note = str(remote.get('note') or '')[:2000]
    prior = str(local.get('note_rev') or '')
    if rev > prior or (not rev and not prior and note.strip() and (newer or not local.get('note'))):
        local.update(note=note, note_rev=rev)
        changed = True
    if newer:
        local['updated_at'] = remote['updated_at']
    return changed or newer, fresh or (newer and reset == previous)


# 资料有永久唯一编号，删除和毕业仅保留编号，防止旧快照复活记录。
def forget(state, item_id):
    state['learning_removed'] = sorted(set(state.get('learning_removed', [])) | {item_id})


def _buckets(state):
    yield 'triggers', state, 'triggers', 120
    courses = state['courses']
    yield 'expression_bank', courses['english'], 'expression_bank', 80
    for cid in ('music', 'literature', 'english'):
        yield 'weak:' + cid, courses[cid], 'weak_items', 60


def learning_doc(state):
    doc = {name: copy.deepcopy(owner[key]) for name, owner, key, _ in _buckets(state) if owner.get(key)}
    if state.get('learning_removed'):
        doc['removed'] = list(state['learning_removed'])
    return doc


def _order(row):
    return (str(row.get('sync_rev') or ''), str(row.get('updated_at') or row.get('last_ts')
                                               or row.get('created_at') or ''), row['id'])


def merge_learning(state, doc):
    removed = set(state.get('learning_removed', []))
    if isinstance(doc.get('removed'), list):
        removed.update(k for k in doc['removed'] if isinstance(k, str) and 0 < len(k) <= 80)
    changed = sorted(removed) != state.get('learning_removed', [])
    if changed:
        state['learning_removed'] = sorted(removed)
    for name, owner, key, limit in _buckets(state):
        old = owner.get(key) or []
        incoming = doc.get(name)
        items = {}
        for row in old + (incoming if isinstance(incoming, list) else []):
            if not isinstance(row, dict):
                continue
            rid = row.get('id')
            if not isinstance(rid, str) or not 0 < len(rid) <= 80 or rid in removed:
                continue
            if rid not in items or _order(row) > _order(items[rid]):
                items[rid] = row
        if key == 'weak_items':
            rows = sorted(items.values(), key=lambda r: (int(r.get('wrong_count') or 0), _order(r)))[-limit:]
        else:
            field = 'added_at' if key == 'expression_bank' else 'created_at'
            rows = sorted(items.values(), key=lambda r: (str(r.get(field) or ''), _order(r)), reverse=True)[:limit]
        if rows != old:
            owner[key] = copy.deepcopy(rows)
            changed = True
    return changed


def _merge_span_lists(a, b):
    clean = []
    for src in (a or [], b or []):
        if not isinstance(src, list):
            continue
        for sp in src:
            if isinstance(sp, (list, tuple)) and len(sp) >= 2:
                try:
                    s, e = int(sp[0]), int(sp[1])
                except (TypeError, ValueError):
                    continue
                if e > s and s > 0:
                    clean.append([s, e])
    if not clean:
        return []
    clean.sort(key=lambda x: (x[0], x[1]))
    merged = [clean[0]]
    for s, e in clean[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def merge_competency_framework(local_fw, remote_fw):
    """按 highest version 合并单科能力框架，返回 (merged_fw, changed)。"""
    if not isinstance(remote_fw, dict) or not remote_fw.get('dimensions'):
        return local_fw, False
    if not isinstance(local_fw, dict) or not local_fw.get('dimensions'):
        return copy.deepcopy(remote_fw), True
    l_ver = int(local_fw.get('version') or 0)
    r_ver = int(remote_fw.get('version') or 0)
    if r_ver > l_ver:
        return copy.deepcopy(remote_fw), True
    if r_ver == l_ver and int(remote_fw.get('generated_at') or 0) > int(local_fw.get('generated_at') or 0):
        return copy.deepcopy(remote_fw), True
    return local_fw, False


def recheck_reports_stale(reports_map, evidence_map):
    """按证据当前修订号与作废状态统一重算引用报告的 stale_by_regrade 标记（只增不减）。"""
    if not isinstance(reports_map, dict) or not isinstance(evidence_map, dict):
        return False
    changed = False
    for rep in reports_map.values():
        if not isinstance(rep, dict) or rep.get('stale_by_regrade'):
            continue
        cited = rep.get('cited_evidence_ids') or []
        revs_map = rep.get('cited_evidence_revs') if isinstance(rep.get('cited_evidence_revs'), dict) else {}
        for eid in cited:
            ev = evidence_map.get(str(eid))
            if not isinstance(ev, dict):
                continue
            cited_rev = int(revs_map.get(str(eid)) or 1)
            cur_rev = int(ev.get('rev') or 1)
            if cur_rev > cited_rev or bool(ev.get('voided')):
                rep['stale_by_regrade'] = True
                changed = True
                break
    return changed


def merge_competency_evidence_map(local_map, remote_map, reports_map=None):
    """按 id 去重合并能力证据，高 rev 胜出并保留首次判定，必要时标记引用报告过期。"""
    if not isinstance(remote_map, dict):
        return False
    changed = False
    for raw_id, r_ev in remote_map.items():
        if not isinstance(r_ev, dict):
            continue
        eid = str(r_ev.get('id') or raw_id or '').strip()
        if not eid:
            continue
        l_ev = local_map.get(eid)
        r_rev = max(1, int(r_ev.get('rev') or 1))
        if not isinstance(l_ev, dict):
            row = copy.deepcopy(r_ev)
            row['id'] = eid
            row['rev'] = r_rev
            local_map[eid] = row
            changed = True
            continue
        l_rev = max(1, int(l_ev.get('rev') or 1))
        if r_rev > l_rev:
            merged = copy.deepcopy(r_ev)
            merged['id'] = eid
            merged['rev'] = r_rev
            if l_ev.get('original_passed') is not None:
                merged['original_passed'] = l_ev.get('original_passed')
                merged['original_cause'] = l_ev.get('original_cause', '')
                merged['original_evidence_text'] = l_ev.get('original_evidence_text', '')
            elif merged.get('original_passed') is None:
                merged['original_passed'] = bool(l_ev.get('passed', False))
                merged['original_cause'] = str(l_ev.get('cause') or '')
                merged['original_evidence_text'] = str(l_ev.get('evidence_text') or '')
            local_map[eid] = merged
            changed = True
    if reports_map is not None:
        changed |= recheck_reports_stale(reports_map, local_map)
    return changed


def merge_competency_sessions_map(local_map, remote_map):
    """按 id 合并训练会话：latest updated_at 胜出，active_spans 与 question_ids 取并集。"""
    if not isinstance(remote_map, dict):
        return False
    changed = False
    for raw_id, r_ses in remote_map.items():
        if not isinstance(r_ses, dict):
            continue
        sid = str(r_ses.get('id') or raw_id or '').strip()
        if not sid:
            continue
        l_ses = local_map.get(sid)
        if not isinstance(l_ses, dict):
            row = copy.deepcopy(r_ses)
            row['id'] = sid
            row['active_spans'] = _merge_span_lists(row.get('active_spans'), [])
            local_map[sid] = row
            changed = True
            continue
        l_upd = int(l_ses.get('updated_at') or 0)
        r_upd = int(r_ses.get('updated_at') or 0)
        merged_spans = _merge_span_lists(l_ses.get('active_spans'), r_ses.get('active_spans'))
        l_qids = [str(q) for q in (l_ses.get('question_ids') or []) if q]
        r_qids = [str(q) for q in (r_ses.get('question_ids') or []) if q]
        merged_qids = list(dict.fromkeys(l_qids + r_qids))
        l_conv = [str(q) for q in (l_ses.get('converted_question_ids') or []) if q]
        r_conv = [str(q) for q in (r_ses.get('converted_question_ids') or []) if q]
        merged_conv = list(dict.fromkeys(l_conv + r_conv))

        if r_upd > l_upd:
            new_ses = copy.deepcopy(r_ses)
            new_ses['id'] = sid
            new_ses['active_spans'] = merged_spans
            new_ses['question_ids'] = merged_qids
            if merged_conv:
                new_ses['converted_question_ids'] = merged_conv
            new_ses['ended_at'] = max(int(l_ses.get('ended_at') or 0), int(r_ses.get('ended_at') or 0))
            local_map[sid] = new_ses
            changed = True
        else:
            if merged_spans != (l_ses.get('active_spans') or []):
                l_ses['active_spans'] = merged_spans
                changed = True
            if merged_qids != l_qids:
                l_ses['question_ids'] = merged_qids
                changed = True
            if merged_conv and merged_conv != l_conv:
                l_ses['converted_question_ids'] = merged_conv
                changed = True
            r_end = int(r_ses.get('ended_at') or 0)
            if r_end > int(l_ses.get('ended_at') or 0):
                l_ses['ended_at'] = r_end
                changed = True
        # 教学过程核心字段不可变；同过程 ID 的 question_ids 独立取并集以保留后续关联的独立检验。
        combined = {}
        for source in (l_ses, r_ses):
            episodes = source.get("teaching_episodes")
            if not isinstance(episodes, dict):
                continue
            for eid, ep in episodes.items():
                if not isinstance(ep, dict):
                    continue
                prev = combined.get(eid)
                if not isinstance(prev, dict):
                    combined[eid] = copy.deepcopy(ep)
                else:
                    q_union = sorted({
                        *(str(q).strip() for q in (prev.get("question_ids") or []) if str(q).strip()),
                        *(str(q).strip() for q in (ep.get("question_ids") or []) if str(q).strip()),
                    })
                    prev["question_ids"] = q_union
        if combined and combined != local_map[sid].get("teaching_episodes"):
            local_map[sid]["teaching_episodes"] = copy.deepcopy(combined)
            changed = True
    return changed


def merge_competency_reports_map(local_map, remote_map, evidence_map=None):
    """按 id 合并学习报告：stale_by_regrade 取逻辑或，同 id 取较新 created_at。"""
    if not isinstance(remote_map, dict):
        return False
    changed = False
    for raw_id, r_rep in remote_map.items():
        if not isinstance(r_rep, dict):
            continue
        rid = str(r_rep.get('id') or raw_id or '').strip()
        if not rid:
            continue
        l_rep = local_map.get(rid)
        if not isinstance(l_rep, dict):
            row = copy.deepcopy(r_rep)
            row['id'] = rid
            local_map[rid] = row
            changed = True
            continue
        stale = bool(l_rep.get('stale_by_regrade')) or bool(r_rep.get('stale_by_regrade'))
        l_ts = int(l_rep.get('created_at') or 0)
        r_ts = int(r_rep.get('created_at') or 0)
        if r_ts > l_ts:
            row = copy.deepcopy(r_rep)
            row['id'] = rid
            row['stale_by_regrade'] = stale
            local_map[rid] = row
            changed = True
        elif stale and not bool(l_rep.get('stale_by_regrade')):
            l_rep['stale_by_regrade'] = True
            changed = True
    if evidence_map is not None:
        changed |= recheck_reports_stale(local_map, evidence_map)
    return changed


def touch_setting_mt(owner, key, ts_ms=None):
    """为高考设置项写入单调递增毫秒时间戳，避免默认值设备覆盖新设置。"""
    mts = owner.setdefault('settings_mt', {})
    if not isinstance(mts, dict):
        mts = {}
        owner['settings_mt'] = mts
    old = int(mts.get(key) or 0) if str(mts.get(key) or '').isdigit() or isinstance(mts.get(key), (int, float)) else 0
    now = int(ts_ms) if ts_ms is not None else (time.time_ns() // 1_000_000)
    tick = max(now, old + 1)
    mts[str(key)] = tick
    return tick


def _wrong_ts(row):
    return str(row.get('updated_at') or row.get('last_reviewed_at') or row.get('last_wrong_at') or '')


def _merge_image_refs(local_refs, remote_refs):
    """按 sha256 保序合并图片引用数组，防止旧版本覆盖丢图。"""
    out = []
    seen = set()
    for src in (local_refs or [], remote_refs or []):
        if not isinstance(src, list):
            continue
        for ref in src:
            if isinstance(ref, str):
                sha = ref.strip().lower()
                if not re.fullmatch(r"[0-9a-f]{64}", sha):
                    continue
                row = {"sha256": sha, "id": sha}
            elif isinstance(ref, dict):
                sha = str(ref.get("sha256") or ref.get("id") or ref.get("hash") or "").strip().lower()
                if not sha:
                    continue
                row = copy.deepcopy(ref)
                row["sha256"] = sha
            else:
                continue
            if sha in seen:
                continue
            seen.add(sha)
            out.append(row)
    return out


def _merge_string_list(a, b, limit: int) -> list:
    """保序去重合并字符串数组，与安卓 CourseSync.mergeStringArray 保持一致。"""
    out = []
    seen = set()
    for src in (a, b):
        if not isinstance(src, (list, tuple)):
            continue
        for raw in src:
            value = str(raw or "").strip()
            if value and value not in seen:
                seen.add(value)
                out.append(value)
                if len(out) >= limit:
                    return out
    return out


def merge_wrong_book(local_list, remote_list, limit=240):
    """按 id/exercise_id 合并高考错题本（保留 SRS 进度与更晚时间戳），返回 (merged_list, changed)。"""
    if not isinstance(remote_list, list):
        return copy.deepcopy(local_list) if isinstance(local_list, list) else [], False
    by_id = {}
    order = []
    local_orig = {}
    for raw in (local_list if isinstance(local_list, list) else []):
        if not isinstance(raw, dict):
            continue
        eid = str(raw.get('id') or raw.get('exercise_id') or '').strip()
        if not eid:
            continue
        item = copy.deepcopy(raw)
        item['id'] = eid
        item['exercise_id'] = eid
        by_id[eid] = item
        local_orig[eid] = item
        order.append(eid)

    changed = False
    for raw in remote_list:
        if not isinstance(raw, dict):
            continue
        eid = str(raw.get('id') or raw.get('exercise_id') or '').strip()
        if not eid:
            continue
        rem = copy.deepcopy(raw)
        rem['id'] = eid
        rem['exercise_id'] = eid
        loc = by_id.get(eid)
        if loc is None:
            by_id[eid] = rem
            order.append(eid)
            changed = True
            continue
        l_ts = _wrong_ts(loc)
        r_ts = _wrong_ts(rem)
        l_wc = int(loc.get('wrong_count') or 1)
        r_wc = int(rem.get('wrong_count') or 1)
        if r_ts > l_ts:
            merged = copy.deepcopy(rem)
            merged['wrong_count'] = max(l_wc, r_wc)
            # 若远端没有新补充的题干/解析/图片引用，保留本地已有内容
            for k in ('stem', 'expected_answer', 'solution', 'diagram_svg', 'module_id',
                      'origin_img_ref', 'corrected_img_ref', 'submission_mode', 'recognized_answer',
                      'annotation_overlay', 'first_error_summary', 'image_count', 'transcription'):
                if not merged.get(k) and loc.get(k):
                    merged[k] = loc[k]
            # 标签与图片哈希必须并集保留，不能只让较新一侧覆盖掉旧侧
            for k, lim in (('sub_tags', 16), ('image_hashes', 64)):
                comb = _merge_string_list(merged.get(k), loc.get(k), lim)
                if comb:
                    merged[k] = comb
            for rk in ('user_image_refs', 'first_image_refs', 'question_image_refs'):
                comb = _merge_image_refs(loc.get(rk), merged.get(rk))
                if comb:
                    merged[rk] = comb
            if loc.get('correction_verified') and not merged.get('correction_verified'):
                merged['correction_verified'] = True
            if merged != loc:
                by_id[eid] = merged
                changed = True
        else:
            # 本地更新或同戳：仅合并更大 wrong_count 与同戳 mastered=True
            row_changed = False
            if r_wc > l_wc:
                loc['wrong_count'] = r_wc
                row_changed = True
            if r_ts == l_ts and bool(rem.get('mastered')) and not bool(loc.get('mastered')):
                loc['mastered'] = True
                loc['srs_level'] = max(int(loc.get('srs_level') or 0), int(rem.get('srs_level') or 0))
                row_changed = True
            for rk in ('user_image_refs', 'first_image_refs', 'question_image_refs'):
                comb = _merge_image_refs(loc.get(rk), rem.get(rk))
                if comb and comb != (loc.get(rk) or []):
                    loc[rk] = comb
                    row_changed = True
            for k in ('origin_img_ref', 'corrected_img_ref', 'submission_mode',
                      'annotation_overlay', 'first_error_summary', 'recognized_answer'):
                if not loc.get(k) and rem.get(k):
                    loc[k] = copy.deepcopy(rem[k])
                    row_changed = True
            for k, lim in (('sub_tags', 16), ('image_hashes', 64)):
                comb = _merge_string_list(loc.get(k), rem.get(k), lim)
                if comb and comb != (loc.get(k) if isinstance(loc.get(k), list) else []):
                    loc[k] = comb
                    row_changed = True
            if row_changed:
                changed = True

    merged_list = [by_id[eid] for eid in order]
    merged_list.sort(key=lambda x: _wrong_ts(x))
    if len(merged_list) > limit:
        merged_list = merged_list[-limit:]
    return merged_list, changed
