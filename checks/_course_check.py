# -*- coding: utf-8 -*-
"""长期课程（音乐素养 Stage 0）自检：存储、课程包、评分器、硬门槛、CoursePage 生命周期与侧边栏顺序。"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config
from app.app_sidebar import DEFAULT_ORDER, normalize_order
from course import (
    ALL_UNITS,
    CourseStore,
    ENG_EXAMS,
    ENG_STAGES,
    ENG_UNITS,
    LIT_EXAMS,
    LIT_GENRES,
    LIT_STAGES,
    LIT_UNITS,
    MUSIC_STAGES,
    PLACEMENT_QUESTIONS,
    STAGE0_EXAM,
    STAGE0_UNITS,
    STAGE_EXAMS,
    STAGE_REPERTOIRE,
    check_english_hard_anchors,
    check_hard_anchors,
    detect_chinglish,
    format_english_inspection_prompt,
    format_inspection_prompt,
    format_literature_inspection_prompt,
    generate_dynamic_theory_session,
    generate_english_drill_session,
    generate_english_exemplar_local,
    generate_english_exemplar_with_ai,
    generate_english_writing_session,
    generate_exemplar_local,
    generate_exemplar_with_ai,
    generate_literature_session,
    generate_music_performance_session,
    generate_music_theory_session,
    generate_performance_session,
    generate_placement_test,
    generate_sight_reading,
    generate_stage0_exam,
    generate_stage_exam,
    generate_theory_session,
    grade_dictation_sentence,
    grade_english_drill_session,
    grade_english_writing_local,
    grade_english_writing_with_ai,
    grade_literature_local,
    grade_literature_with_ai,
    grade_melody_playback,
    grade_performance_take,
    grade_placement_test,
    grade_rhythm_tap,
    grade_theory_session,
    list_stage_repertoire,
    load_repertoire_exercise,
    recommend_books_local,
    recommend_books_with_ai,
)
from pages.course_page import CoursePage
from pages.course_web import _COURSE_HTML


def _synth_events(notes, bpm: float = 60.0, pause_after: set[int] | None = None, drop: set[int] | None = None):
    beat_ms = 60000.0 / bpm
    events = []
    extra_offset = 0.0
    for idx, n in enumerate(notes):
        if drop and idx in drop:
            continue
        if pause_after and idx in pause_after:
            extra_offset += beat_ms * 2.5
        t_on = float(n["beat"]) * beat_ms + extra_offset
        t_off = t_on + float(n["dur"]) * beat_ms * 0.85
        events.append({"type": "on", "midi": int(n["midi"]), "ts_ms": t_on})
        events.append({"type": "off", "midi": int(n["midi"]), "ts_ms": t_off})
    return events


def _check_performance_review(page):
    import json
    from unittest.mock import patch
    from course.music_review import review_data

    notes = [{"beat": i, "midi": 60 + i, "dur": 1} for i in range(6)]
    exercise = {"notes": notes, "time_sig": "6/8", "start_measure": 9, "target_bpm": 100, "practice_bpm": 60}
    events = _synth_events(notes)
    for event in events:
        event["ts_ms"] += 7000
        if event["midi"] == 64:
            event["midi"] = 80
    with patch.object(page, "_oit_ai_config") as cfg, patch("ai_assist.subagent_invoke", return_value="第10小节有漏音。") as model:
        cfg.return_value.task_profile.return_value = {"model": "offline"}
        body = {"type": "ai_performance_review", "exercise": exercise, "events": events}
        assert not page._dispatch_web_action(dict(body, events=[]))["ok"]
        grade = page._handle_web_action(dict(body, type="grade_performance_take"))
        assert grade["ok"] and grade["result"]["red_measures"] == [10]
        model.assert_not_called()
        result = page._dispatch_web_action(body)
        assert result == {"ok": True, "review": "第10小节有漏音。"}, result
        model.assert_called_once()
        profile, role, task = model.call_args.args
        assert profile == {"model": "offline"} and role == "music_review" and "ts_ms" not in task
        data = json.loads(task.splitlines()[-1])
        assert data["位置明细"] == [[9, 3, [], 0, -150], [10, 3, [64], 0, -150]]
        assert data["extra_pitch_counts"] == {"80": 1}
        assert data["summary"]["tempo_ratio_percent"] == 100
        model.return_value = ""
        assert not page._dispatch_web_action(body)["ok"]
    rhythm = review_data({"notes": notes[:2], "review_mode": "rhythm"},
                         [{"type": "on", "ts_ms": t, "midi": 80} for t in (5000, 6200)])
    assert rhythm["位置明细"][1][3] == 200 and "missing_pitch_counts" not in rhythm
    excerpt = review_data({"notes": [dict(notes[0], measure=12)]}, events[:1])
    assert excerpt["位置明细"] == [[12, 1, [], None, None]]


def _check_classical():
    """用两个独立的课程存储模拟选篇、查文和跨端同步，不访问外网。"""
    import json
    from unittest.mock import patch
    from unittest import TestCase
    from course import GaokaoChineseStore, CourseStore, classical_reading

    check = TestCase()
    profile = {"base_url": "https://api.openai.com/v1", "model": "test", "protocol": "openai"}
    first = {"title": "陋室铭", "author": "刘禹锡", "source": "全唐文"}
    second = {"title": "师说", "author": "韩愈", "source": "昌黎先生集"}
    article = dict(first, found=True, source_url="https://example.org/loushiming", paragraphs=[
        "山不在高，有仙则名。水不在深，有龙则灵。斯是陋室，惟吾德馨。",
        "苔痕上阶绿，草色入帘青。谈笑有鸿儒，往来无白丁。"],
        notes={"名": "出名", "灵": "灵验", "馨": "芳香", "鸿儒": "博学之士", "白丁": "平民", "不存在": "忽略"})
    other = dict(second, found=True, source_url="https://example.org/shishuo", paragraphs=[
        "古之学者必有师。师者，所以传道受业解惑也。人非生而知之者，孰能无惑？惑而不从师，其为惑也，终不解矣。"],
        notes={"学者": "求学的人", "受业": "传授学业", "解惑": "解释疑难", "生而知之者": "天生懂得道理的人", "从师": "跟从老师学习"})

    def reply(data, urls):
        return {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(data),
                "annotations": [{"type": "url_citation", "url": url} for url in urls]}]}]}

    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2, \
            patch("ai_assist.ai_http.check_profile"), patch("ai_assist.ai_http._send") as send:
        store, peer = CourseStore(tmp), CourseStore(tmp2)
        gc = GaokaoChineseStore(tmp, course_store=store)
        remote = GaokaoChineseStore(tmp2, course_store=peer)
        assert not gc.snapshot()["classical_list"] and not gc.snapshot()["current_classical"]
        entries = {"items": [first, first, {}, second]}
        with patch.object(classical_reading, "call_model_text", return_value=json.dumps(entries)):
            listing = gc.generate_classical_list(profile=profile)
        a, b = listing["classical_list"]
        assert b["id"] == "9a5bed00bac7b51f" and not a["loaded"] and not listing["current_classical"]
        old = store.sync_doc()["gaokao:chinese"]
        assert peer.apply_sync_doc({"gaokao:chinese": old})
        send.return_value = reply(article, [article["source_url"]])
        snap = gc.set_classical(a["id"], profile=profile)
        assert send.call_args.args[1]["tools"] == [{"type": "web_search"}]
        assert len(snap["current_classical"]["notes"]) == 5
        assert gc.set_classical(a["id"])["current_classical"] == snap["current_classical"]
        assert send.call_count == 1
        for bad in ({"found": False}, dict(article, source_url="https://example.org/other"),
                    dict(article, author="其他"), dict(article, paragraphs=["略"]),
                    dict(article, notes={"无此词": "释义"}), dict(article, source="")):
            send.return_value = reply(bad, [article["source_url"]])
            with check.assertRaises(RuntimeError):
                gc.set_classical(a["id"], profile=profile, reload=True)
        send.return_value = reply(article, [])
        with check.assertRaises(RuntimeError):
            gc.set_classical(a["id"], profile=profile, reload=True)
        with patch.object(classical_reading, "call_model_text", return_value="{}"), check.assertRaises(RuntimeError):
            gc.generate_classical_list(profile=profile)
        assert gc.snapshot()["current_classical"] == snap["current_classical"]
        assert GaokaoChineseStore(tmp, course_store=CourseStore(tmp)).snapshot()["current_classical"] == snap["current_classical"]
        results = "1. 师说\n   https://example.org/shishuo\n   韩愈《师说》原文"
        with patch("ai_assist.web_search", return_value=results) as search, \
                patch("ai_assist.chat_messages", return_value=json.dumps(other)) as ask:
            remote.set_classical(b["id"], profile={"model": "test"})
            assert search.called and results in ask.call_args.args[2][0]["content"]
        # 同一批次两台设备分别阅读不同文章；即使时间戳相同，也保留两个缓存。
        left = store.sync_doc()["gaokao:chinese"]["classical"]
        right = peer.sync_doc()["gaokao:chinese"]["classical"]
        right["updated_ms"] = left["updated_ms"]
        assert classical_reading.merge(left, right) == classical_reading.merge(right, left)
        assert store.apply_sync_doc({"gaokao:chinese": {"classical": right}})
        store.apply_sync_doc({"gaokao:chinese": old})
        broken = dict(left, updated_ms=left["updated_ms"] + 1, selected=b["id"])
        store.apply_sync_doc({"gaokao:chinese": {"classical": broken}})
        assert all(item["loaded"] for item in gc.snapshot()["classical_list"])
        assert gc.set_classical(b["id"])["current_classical"]["source_url"] == other["source_url"]


def _check_practice_history(subjects):
    """从磁盘重新加载六科，检查实际发送的出题提示、队列与计分。"""
    import json
    from unittest.mock import patch
    from course.gaokao_rubric import difficulty_band, format_dedup_hint, question_metadata, restore_practice_state, update_module_targets

    assert question_metadata({"question_type": "choice", "options": ["x", "y"]}) == {
        "question_type": "choice", "options": [{"label": "A", "text": "x"}, {"label": "B", "text": "y"}],
    }
    assert question_metadata({"question_type": "fill_blank"}) == {"question_type": "fill_blank"}
    assert question_metadata({}) == {"question_type": "open_ended"}
    try:
        question_metadata({"question_type": "choice", "options": ["only one"]})
        assert False, "选择题至少需要两个选项"
    except ValueError:
        pass

    legacy = {"exercises": {"M01": {"stem": "旧题", "id": "one"}},
              "recent_stems": {"M01": ["更早的题", "旧题"]},
              "exercise_queue": {"M01": [{"stem": "排队题", "id": "two"}]}}
    migrated = {"exercises": legacy["exercises"]}
    restore_practice_state(migrated, legacy)
    staged_state = {}
    restore_practice_state(staged_state, {"staged_questions": {"M01": [{"id": "stage1", "stem": "暂存题"}]}})
    assert staged_state["staged_questions"]["M01"][0]["id"] == "stage1"
    assert [e["stem"] for e in migrated["recent_questions"]["M01"]] == ["更早的题", "旧题", "排队题"]
    assert "末尾设问" in format_dedup_hint(["材料" * 500 + "末尾设问"])
    assert not format_dedup_hint([])
    for limit, result in ((0, False), (100, True)):
        state = {}
        update_module_targets(state, "M01", difficulty=limit, novelty=limit)
        assert update_module_targets(state, "M01", is_correct=result) == (limit, limit)

    for module, cls, mid, other in subjects:
        prompts = []

        def generate(_profile, _system, messages, **kwargs):
            prompts.append(messages[-1]["content"])
            return json.dumps({"stem": f"Q{len(prompts):03d}!", "question_type": "fill_blank", "answer": 0, "solution": "私有解析"})

        with tempfile.TemporaryDirectory() as folder, patch.object(module, "call_model_text", generate):
            def reload_store():
                return cls(folder, course_store=CourseStore(folder))

            def ask(topic, keep=False, note=""):
                args = (None, topic) if hasattr(st, "submit_attempt") else (topic,)
                return st.generate_exercise(*args, profile={"model": "mock"}, keep_current=keep, question_prompt=note)

            st = reload_store()
            if hasattr(st, "set_active_module"):
                st.set_active_module(mid)
            else:
                st.set_module(mid)
            assert st.set_targets(difficulty=51)["module_targets"][mid]["difficulty_target"] == 51
            assert difficulty_band(21) != difficulty_band(31)
            assert difficulty_band(91) == difficulty_band(100)
            assert difficulty_band(100)[0].endswith("90–100）")
            for i in range(32):
                ex = ask(mid, i >= 30, "  侧重推理  " if i == 30 else "")
                if i == 30:
                    assert ex["question_prompt"] == "侧重推理"
                    assert ex["question_type"] == "fill_blank"
                    assert "【本次出题提示词】侧重推理" in prompts[-1]
                assert ex["expected_answer"] == "0"
            assert "防重复约束" not in prompts[0]
            st = reload_store()
            snap = st.snapshot()
            assert snap["current_exercise"]["stem"] == "Q030!"
            assert [q["stem"] for q in snap["exercise_queue"]] == ["Q031!", "Q032!"]
            assert snap["exercise_queue"][0]["question_prompt"] == "侧重推理"
            assert st.next_exercise(mid)["stem"] == "Q031!"
            ask(mid, True)
            prompt = prompts[-1]
            assert "【原出题提示词】侧重推理 Q031!" in prompt and "【本次出题提示词】" not in prompt
            assert all(prompt.count(f"Q{i:03d}!") == 1 for i in range(28, 33)), mid
            assert "Q027!" not in prompt and "Q001!" not in prompt and "Q002!" not in prompt and "私有解析" not in prompt
            assert prompt.index("Q032!") < prompt.index("Q031!") < prompt.index("Q028!")
            assert len(st._state["recent_questions"][mid]) == 30
            ask(other)
            assert "防重复约束" not in prompts[-1]
            assert st.confirm_exercise(mid, "wrong") is None
            ex = st.snapshot()["current_exercise"]
            if hasattr(st, "submit_attempt"):
                assert st.submit_attempt(None, mid, ex["id"], "10")["status"] == "evaluated"
                history_after_first = len(st._state.get("history", []))
                assert st.submit_attempt(None, mid, ex["id"], "10")["status"] == "evaluated"
                assert len(st._state.get("history", [])) == history_after_first
                target = st.snapshot()["difficulty_target"]
                # 首交已锁定 status=evaluated；普通重提不覆盖首判结果（is_retry 才重判）
                assert st.submit_attempt(None, mid, ex["id"], "0")["status"] == "evaluated"
            else:
                assert not st.submit_exercise(mid, answer="10")["is_correct"]
                target = st.snapshot()["difficulty_target"]
                # 首交已锁定 is_correct=False；普通重提不覆盖首判结果（is_retry 才重判）
                assert not st.submit_exercise(mid, answer="0")["is_correct"]
                assert st.snapshot()["stats"]["module_attempts"] == 1
            st.confirm_exercise(mid, ex["id"])
            assert st.snapshot()["difficulty_target"] == target == 47
            if hasattr(st, "submit_exercise"):
                with patch.object(module, "call_model_text", side_effect=lambda *a, **kw: st.next_exercise(mid) and "点评"):
                    try:
                        st.submit_exercise(mid, answer="0", process="推导", evaluator_profile={"model": "mock"})
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("迟到的批改不应覆盖下一题")
                ex = st.snapshot()["current_exercise"]
                assert ex["stem"] == "Q032!" and not ex["submitted"]
            with patch.object(module, "call_model_text", return_value='{"stem":"题干","solution":"缺少答案"}'):
                try:
                    ask(mid)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("不应保存没有答案的题目")
            assert st.snapshot()["current_exercise"]["id"] == ex["id"]

            if hasattr(st, "submit_attempt"):
                for reply in ('[{"title":"考点一"},{"title":"考点二"}]', '{"items":[{"title":"考点一"},{"title":"考点二"}]}'):
                    with patch.object(module, "call_model_text", return_value=reply):
                        idx = st.generate_index(None, mid, profile={"model": "mock"})
                    assert idx["model"] == "mock" and idx["items"][-1]["title"] == "考点二"
                with patch.object(module, "call_model_text", return_value="{}"):
                    cached = st.generate_index(None, mid, profile={"model": "mock"})
                assert cached["model"] == "cached" and cached["items"] == idx["items"]


def _check_course_resume():
    from course.gaokao_physics import GaokaoPhysicsStore
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        local, peer = CourseStore(a), CourseStore(b)
        GaokaoPhysicsStore(a, course_store=local)
        row = dict(ts=1234, kind='practice', module_id='P03', id='q3', stem='题干', draft='半段答案', number=3)
        assert local.save_resume('physics', row)
        reloaded = CourseStore(a)
        GaokaoPhysicsStore(a, course_store=reloaded)
        assert reloaded.resumes()['physics']['draft'] == '半段答案'
        assert peer.apply_sync_doc(reloaded.sync_doc())
        assert peer.resumes()['physics']['number'] == 3
        assert not peer.save_resume('physics', dict(ts=2000), clear_id='别的题')
        assert peer.save_resume('physics', dict(ts=2000), clear_id='q3')
        peer.apply_sync_doc(reloaded.sync_doc())
        assert 'physics' not in peer.resumes()
        local.apply_sync_doc(peer.sync_doc())
        assert 'physics' not in local.resumes()


def _check_review_lifecycle():
    import json
    from course.lesson_mastery import advance, normalize_mastery
    from course.lesson_profile import lesson_profile
    from unittest.mock import patch
    lesson = dict(title='导数', goal='', summary='', status='done', mastery={})
    with patch('course.lesson_mastery._ask', side_effect=[{'stem':'争议综合题','point1':'求导','point2':'单调性','point3':'参数','difficulty':'40','innovation':'20'},
            {'part1':'通过','part2':'通过','part3':'条件遗漏','feedback':'逐项反馈','detail':'漏临界点'}]):
        m = advance(lesson, '数学', 'start', 'test3', {})
        m = advance({**lesson, 'mastery': m}, '数学', 'submit', '答卷', {})
    sid = m['history'][0]['session']
    m = normalize_mastery(json.loads(json.dumps(m)))
    frozen = advance({**lesson, 'mastery': m}, '数学', 'dispute', f'{sid}:3', {})
    assert all(r['review_state'] == '争议中' for r in [frozen['history'][2]])
    assert lesson_profile({**lesson, 'mastery': frozen}, '2026-12-18')['points'].get('参数', [0, 0]) == [0, 0]
    corrected = advance({**lesson, 'mastery': frozen}, '数学', 'review_pass', f'{sid}:3', {})
    stats = lesson_profile({**lesson, 'mastery': corrected}, '2026-12-18')
    assert corrected['level'] == 4 and stats['points']['参数'] == [1, 1]
    frozen = advance({**lesson, 'mastery': corrected}, '数学', 'dispute', f'{sid}:3', {})
    voided = advance({**lesson, 'mastery': frozen}, '数学', 'void_question', f'{sid}:3', {})
    assert voided['history'][2]['excluded'] == '题目作废'
    assert lesson_profile({**lesson, 'mastery': voided}, '2026-12-18')['points'].get('参数', [0, 0]) == [0, 0]
    # 同一同步文档换设备载入后，复核标记、版本、原答证据均保持一致。
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        from course import CourseStore
        left, right = CourseStore(a), CourseStore(b)
        left._state['courses']['physics'] = {'lesson_progress': {'H01': {'lessons': {'L1': {'mastery': voided}}}}}
        assert right.apply_sync_doc(left.sync_doc())
        synced = right._state['courses']['physics']['lesson_progress']['H01']['lessons']['L1']['mastery']
        assert normalize_mastery(synced) == voided


def _check_shared_evidence():
    import json
    from unittest.mock import patch
    from course.lesson_mastery import advance, normalize_mastery, _evidence
    from course.lesson_profile import lesson_profile

    lesson = dict(title='检验', goal='', summary='', status='done', mastery={})
    answer = '同一份原始答案' * 40
    marks = dict(feedback='讲评', detail='', **{f'part{i}': '通过' for i in range(1, 6)})
    with patch('course.lesson_mastery._ask') as ask:
        for n in range(14):
            ask.return_value = dict(stem=f'综合题{n}')
            lesson['mastery'] = advance(lesson, '物理', 'start', 'test5', {})
            ask.return_value = marks
            with patch('course.lesson_mastery._rebuild_archive', side_effect=AssertionError):
                lesson['mastery'] = advance(lesson, '物理', 'submit', answer, {})
    m = lesson['mastery']
    raw = json.dumps(m, ensure_ascii=False)
    assert raw.count(answer) == 14 and m['archive']['independent'] == 20
    profile = lesson_profile(lesson, '2026-12-30')
    assert profile['passed'] == 70 and 'records' not in profile and 'legacy' not in profile
    old = json.loads(raw)
    old['archive'].pop('compact')
    for rows in (old['history'], old['archive']['records']):
        _evidence(rows, expand=True)
        assert all(row['answer'] == answer for row in rows)
    assert normalize_mastery(old) == m
    for row in (m['history'][0], m['archive']['records'][0]):
        key = row['session'] + ':5'
        lesson['mastery'] = advance(lesson, '物理', 'dispute', key, {})
        lesson['mastery'] = advance(lesson, '物理', 'review_fail', key, {})
        assert lesson['mastery']['source'] == row['stem']
        assert json.dumps(lesson['mastery'], ensure_ascii=False).count(answer) == 14
        assert lesson_profile(lesson, '2026-12-30')['passed'] == 69
        lesson['mastery'] = m


def _check_expression_sync():
    from unittest.mock import patch

    def snapshot(store):
        return {'prog:learning': store.sync_doc()['prog:learning']}

    def exchange(left, right):
        a, b = snapshot(left), snapshot(right)
        left.apply_sync_doc(b)
        right.apply_sync_doc(a)
        assert snapshot(left) == snapshot(right)

    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        left, right = CourseStore(a), CourseStore(b)
        # 固定时钟，分别覆盖备注较新和复习较新的交叉更新。
        with patch('course.course_sync.time.time_ns', return_value=1800000000000000000) as clock:
            eid = left.add_expression('Take care', note='原注')['id']
            right.apply_sync_doc(snapshot(left))
            left.mark_expression_reviewed([eid], day='2026-12-31')
            clock.return_value += 10000000
            right.add_expression('take care', note='备注')
            exchange(left, right)
            left, right = CourseStore(a), CourseStore(b)
            for store in (left, right):
                assert not store.due_expressions(day='2026-12-31')
                row, = store.due_expressions(day='2027-01-01')
                assert (row['note'], row['review_count'], row['srs_level'], row['next_review_day']) == (
                    '备注', 1, 1, '2027-01-01')
            old = snapshot(left)
            left.add_expression('TAKE CARE', note='新注')
            clock.return_value += 10000000
            right.mark_expression_reviewed([eid], hit=False, day='2027-01-01')
            exchange(left, right)
            for store in (left, right):
                store.apply_sync_doc(old)
                row, = store.due_expressions(day='2027-01-02')
                assert (row['note'], row['review_count'], row['srs_level'], row['next_review_day']) == (
                    '新注', 2, 0, '2027-01-02')

    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        left, right = CourseStore(a), CourseStore(b)
        ids = sorted([left.add_expression('Take care', note='保重')['id'],
                      right.add_expression(' take　 CARE ', before='例句')['id']])
        originals = [snapshot(left), snapshot(right)]
        exchange(left, right)
        left, right = CourseStore(a), CourseStore(b)
        row, = left.due_expressions(day='2099-01-01')
        assert (row['id'], row['note'], row['before']) == (ids[0], '保重', '例句')
        assert left.mark_expression_reviewed([ids[1]], day='2026-12-31') == 1
        assert right.remove_expression(ids[1])
        originals.append(snapshot(left))
        exchange(left, right)
        for store in (CourseStore(a), CourseStore(b)):
            for old in originals:
                store.apply_sync_doc(old)
            assert not store.due_expressions(day='2099-01-01')
            assert snapshot(store)['prog:learning']['removed'] == ids
        fresh = left.add_expression('take care')['id']
        right.apply_sync_doc(snapshot(left))
        right.apply_sync_doc(originals[-1])
        row, = CourseStore(b).due_expressions(day='2099-01-01')
        assert row['id'] == fresh and not row['note'] and row['review_count'] == 0

    # 旧档无字段版本，旧端也可能只按原始 ID 删除一条。
    with tempfile.TemporaryDirectory() as path:
        store = CourseStore(path)
        legacy = {'prog:learning': {'expression_bank': [
            dict(id='ex_a', phrase='Take care', sync_rev='1', review_count=2, srs_level=2,
                 next_review_day='2027-01-04'),
            dict(id='ex_b', phrase='take care', sync_rev='2', note='旧注', review_count=0, srs_level=0),
        ]}}
        store.apply_sync_doc(legacy)
        store = CourseStore(path)
        row, = store.due_expressions(day='2027-01-04')
        assert row['note'] == '旧注' and row['review_count'] == 2 and row['srs_level'] == 2
        store.apply_sync_doc({'prog:learning': {'removed': ['ex_b']}})
        store.apply_sync_doc(legacy)
        assert snapshot(CourseStore(path)) == {'prog:learning': {'removed': ['ex_a', 'ex_b']}}


def _check_learning_sync():
    from course import CourseStore, GaokaoChemistryStore

    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        left, right = CourseStore(a), CourseStore(b)
        chem = GaokaoChemistryStore(a, course_store=left)
        chem._state['index_items']['H06'] = [dict(id='L', kind='knowledge', title='速率', summary='甲', goal='乙')]
        chem.complete_lesson('H06', 'L', passed_by='teacher', note='初始')
        phrase = left.add_expression('break the ice')
        trigger = left.add_trigger(course='english', cue='过去时间', strategy='核对时态')
        weak = left.record_weak_item('theory', '0.1', 'pitch', '音名', 'C')
        old = left.sync_doc()
        assert right.apply_sync_doc(old)
        other = GaokaoChemistryStore(b, course_store=right)
        other.save_lesson_note('H06', 'L', '异端修改')
        chem.reset_lesson('H06', 'L')
        left.apply_sync_doc(right.sync_doc())
        right.apply_sync_doc(left.sync_doc())
        def lesson(store):
            return store.sync_doc()['gaokao:chemistry']['lesson_progress']['H06']['lessons']['L']
        assert lesson(left)['status'] == 'todo' and lesson(right)['note'] == '异端修改'
        assert lesson(left)['note'] == '异端修改' and not lesson(right)['passed_by']
        other.save_lesson_note('H06', 'L', '')
        assert right.mark_expression_reviewed([phrase['id']], day='2026-12-31') == 1
        assert right.remove_trigger(trigger['id'])
        for _ in range(3):
            assert right.mark_weak_item_reviewed(weak['id'])
        left.add_trigger(course='music', cue='拍号', strategy='找强拍')
        left.apply_sync_doc(right.sync_doc())
        right.apply_sync_doc(left.sync_doc())
        for path in (a, b):
            store = CourseStore(path)
            GaokaoChemistryStore(path, course_store=store)
            store.apply_sync_doc(old)
            row = lesson(store)
            assert row['status'] == 'todo' and not row['completed_at'] and not row['note']
            assert not store.due_weak_items('theory', day='2099-01-01')
            assert [r['cue'] for r in store.list_triggers()] == ['拍号']
            assert not store.due_expressions(day='2026-12-31')
            assert store.due_expressions(day='2027-01-01')[0]['review_count'] == 1
            assert store.remove_expression(phrase['id'])
            store.apply_sync_doc(old)
            assert not store.due_expressions(day='2099-01-01')
        left = CourseStore(a)
        chem = GaokaoChemistryStore(a, course_store=left)
        chem.complete_lesson('H06', 'L', note='新笔记')
        left.apply_sync_doc(right.sync_doc())
        assert lesson(left)['status'] == 'done' and lesson(left)['note'] == '新笔记'


def _check_mastery_replay():
    from datetime import date
    from unittest.mock import patch
    from course.lesson_mastery import advance, normalize_mastery
    from course.lesson_profile import lesson_profile

    day = date(2026, 12, 30)
    lesson = dict(title='检验', goal='', summary='', status='done', mastery={})

    def act(action, value):
        lesson['mastery'] = advance(lesson, '物理', action, value, {}, today=day)
        return lesson['mastery']

    def grade(mode, stem, **result):
        with patch('course.lesson_mastery._ask', side_effect=[dict(stem=stem), dict(feedback='讲评', **result)]):
            act('start', mode)
            return act('submit', '我的答案')

    m = grade('test3', '综合题', part1='通过', part2='通过', part3='条件遗漏', detail='漏条件')
    assert (m['level'], m['due']) == (0, '')
    key = m['history'][2]['session'] + ':3'
    act('dispute', key)
    m = act('review_pass', key)
    assert (m['level'], m['due']) == (4, '2027-01-02')
    assert not m['source'] and not m['cause']
    assert lesson_profile(lesson, day.isoformat())['last_independent'] == day.isoformat()
    act('dispute', key)
    m = act('review_fail', key + '|待确认')
    assert m['level'] == 0 and not m['due'] and m['source'] == '综合题'
    act('dispute', key)
    act('review_pass', key)
    day = date(2027, 1, 2)
    m = grade('review', '复验', passed=False, cause='条件遗漏', detail='漏条件')
    assert (m['level'], m['due']) == (0, '')
    assert lesson_profile(lesson, day.isoformat())['action'] == 'variant'
    m = grade('variant', '变式', passed=True)
    assert (m['level'], m['due']) == (4, '2027-01-05')

    lesson['mastery'] = {}
    m = grade('test', '首题', passed=False, cause='条件遗漏', detail='漏条件')
    key = m['history'][0]['session'] + ':1'
    act('dispute', key)
    for i in range(10):
        grade('test5', str(i), **{f'part{j}': '通过' for j in range(1, 6)})
    lesson['mastery'] = normalize_mastery(lesson['mastery'])
    assert len(lesson['mastery']['history']) == 51
    assert lesson_profile(lesson, day.isoformat())['independent'] == 50
    m = act('uphold', key)
    assert m['level'] == 4 and len(m['history']) == 50
    assert lesson_profile(lesson, day.isoformat())['independent'] == 51


def _check_training_chapter_switch():
    from course.competency_framework import build_pilot_framework
    from course.oep_math import OEPMathStore
    from pages.course_page.page import CoursePage

    with tempfile.TemporaryDirectory() as td:
        page = object.__new__(CoursePage)
        page.store = CourseStore(td)
        fw = build_pilot_framework('oep')
        page.store.save_competency_framework('oep', fw)
        oep = OEPMathStore(td, course_store=page.store)
        page.oep_math = oep
        page.gaokao_chemistry = page.gaokao_biology = page.gaokao_english = None
        page.gaokao_physics = page.gaokao_chinese = None
        oep.set_module('M01')
        def question(mid, qid):
            return dict(id=qid, module_id=mid, stem=qid, status='open', effective_mode='test')
        oep._state['exercises']['M01'] = question('M01', 'old')
        oep._state['exercise_queue'] = {'M01': [question('M01', 'old-next')],
                                         'M02': [question('M02', q) for q in ('a', 'b', 'c')]}
        # 从报告跨章节接续，只移动目标章节的队首，后续暂存、下一题仍使用该章节。
        r = page._handle_report_action('training_session_start', {'course_id':'oep', 'chapter_id':'M02'})
        assert r['ok'] and r['practice']['selected_module'] == 'M02', r
        assert r['session']['current_question']['question_id'] == 'a'
        assert [q['id'] for q in r['practice']['exercise_queue']] == ['b', 'c']
        args = dict(subject='oep', module_id='M02', exercise_id='a')
        r = page._handle_gaokao_action('practice_stage_exercise', args)
        assert r['ok'] and r['exercise']['id'] == 'b', r
        oep.confirm_exercise('M02', exercise_id='b')
        r = page._handle_gaokao_action('practice_next_exercise', dict(args, exercise_id='b', next_id='c'))
        assert r['ok'] and r['exercise']['id'] == 'c', r
        original = oep.set_module('M01')
        assert original['current_exercise']['id'] == 'old' and original['exercise_queue'][0]['id'] == 'old-next'
        # 能力训练没有显式选章时，决策也能指定练习仓库的目标章节。
        aid = next(a['id'] for d in fw['dimensions'] for a in d['sub_abilities'] if a.get('chapter_ids', [''])[0] == 'M02')
        r = page._handle_report_action('training_session_start', dict(course_id='oep', scope='ability', scope_ids=[aid]))
        assert r['decision']['chapter_id'] == r['practice']['selected_module'] == 'M02'
        assert not page._handle_report_action('training_session_start', dict(course_id='oep', chapter_id='M999'))['ok']


def _check_session_evidence():
    import json
    from unittest.mock import patch
    from course.lesson_mastery import advance, normalize_mastery
    from course.lesson_profile import lesson_profile

    for subject, title in [('数学', '导数'), ('物理', '圆周运动')]:
        old = dict(mode='test', hint=0, passed=True, day='2026-12-01', cause='')
        lesson = dict(title=title, goal='', summary='', status='done',
                      mastery=dict(rev=1, level=5, due='2027-01-01', history=[old]))
        question = dict(stem='综合', difficulty='50', innovation='30')
        marks = dict(feedback='点评', detail='遗漏边界')
        for i in range(1, 6):
            question[f'point{i}'] = f'{subject}/{title}{i}'
            marks[f'part{i}'] = '条件遗漏' if i == 4 else '通过'
        with patch('course.lesson_mastery._ask', side_effect=[question, marks]):
            lesson['mastery'] = advance(lesson, subject, 'start', 'test5', {})
            active = lesson['mastery']['active']
            result = advance(lesson, subject, 'submit', '解答', {})
        assert result['level'] == 5 and result['due'] == '2027-01-01'
        assert '1 场、5 项、4 项通过' in result['feedback']
        result['history'] += result['history'][1:]
        lesson['mastery'] = normalize_mastery(json.loads(json.dumps(result)))
        stats = lesson_profile(lesson, '2026-12-18')
        assert stats['sessions'] == 1 and stats['recent'] == [True, False]
        assert stats['passed'] == 5 and stats['independent'] == 6
        assert len(stats['points']) == 5 and stats['points'][question['point4']] == [1, 0]
        assert question['point4'] in stats['reason'] and question['point5'] not in stats['reason']
        assert stats['answer_ms'] >= 0 and stats['wait_ms'] >= 0
        lesson['mastery']['active'] = active
        marks.update(part2='前问影响', part3='关键提示')
        with patch('course.lesson_mastery._ask', return_value=marks):
            lesson['mastery'] = advance(lesson, subject, 'submit', '解答', {})
        stats = lesson_profile(lesson, '2026-12-18')
        assert stats['sessions'] == 1 and stats['independent'] == 4 and stats['assisted'] == 1
        for i in range(10):
            with patch('course.lesson_mastery._ask', side_effect=[dict(question, stem=str(i)), marks]):
                lesson['mastery'] = advance(lesson, subject, 'start', 'test5', {})
                lesson['mastery'] = advance(lesson, subject, 'submit', '解答', {})
        stats = lesson_profile(lesson, '2026-12-18')
        assert stats['sessions'] == 11 and stats['points'][question['point4']] == [11, 0]
        assert len(lesson['mastery']['history']) == 50 and len(stats['recent']) == 5


def _check_practice_layout(node_bin):
    """仅在本机有 Edge、Playwright 时离线测量真实题卡和拖动边界。"""
    import json
    from pathlib import Path
    import subprocess
    from pages.course_web import JS_BOOTSTRAP, build_course_html

    edge = Path(os.getenv('ProgramFiles(x86)', '')) / 'Microsoft/Edge/Application/msedge.exe'
    if not edge.is_file():
        return
    modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    env = dict(os.environ, NODE_PATH=os.pathsep.join(filter(None, [os.getenv('NODE_PATH'), str(modules)])))
    if subprocess.run([node_bin, '-e', "require('playwright')"], env=env, capture_output=True).returncode:
        return
    html = build_course_html().replace('__TOKEN__', 'null').replace(JS_BOOTSTRAP, '</script></body></html>')
    js = 'const html=' + json.dumps(html, ensure_ascii=False) + '; const edge=' + json.dumps(str(edge)) + r"""
const assert = require('node:assert/strict');
(async () => {
  const browser = await require('playwright').chromium.launch({executablePath:edge});
  try {
    const p = await browser.newPage({offline:true});
    await p.setContent(html);
    const drag = async (selector, dx, dy) => {
      const r = await p.locator(selector).boundingBox();
      const x = r.x+r.width/2, y = r.y+r.height/2;
      await p.mouse.move(x,y); await p.mouse.down(); await p.mouse.move(x+dx,y+dy); await p.mouse.up();
    };
    for (const [width,height] of [[1280,720],[1024,600],[800,560]]) for (const theme of ['default','serene']) {
      await p.setViewportSize({width,height});
      await p.evaluate(theme => {
        document.documentElement.dataset.themeName = theme;
        state = {oep:{}};
        const ex = {id:'long',stem:'题干内容和公式 $x^2$\n'.repeat(48),question_type:'choice',
          options:[{label:'A',text:'最后选项'}],diagram_svg:'<svg width="320" height="220"></svg>'};
        immersiveMode = {kind:'practice',subject:'oep',moduleId:'M01',currentExercise:ex,title:'阅读测试',
          messages:Array.from({length:25},()=>({role:'ai',text:'教师消息'}))};
        renderImmersiveOverlay();
        $('imOptions').open=false;
        document.querySelector('.im-question').scrollTop=200;
        $('imMessagesBox').scrollTop=75;
        $('chkImCtrlEnter').click();
      }, theme);
      const card = p.locator('.im-question');
      assert.equal(await card.evaluate(c=>c.scrollTop),200);
      assert.equal(await p.locator('#imMessagesBox').evaluate(c=>c.scrollTop),75);
      assert((await p.locator('.q-diagram').boundingBox()).height>=220);
      const axis = width>=980 ? 'width':'height';
      const initial = (await card.boundingBox())[axis];
      await drag('#imQuestionResizer',-50,-50);
      assert((await card.boundingBox())[axis] < initial-30);
      await p.locator('#imQuestionResizer').dblclick();
      assert(Math.abs((await card.boundingBox())[axis]-initial)<2);
      await drag('#imQuestionResizer',width,height);
      await drag('#imInputResizer',0,-height);
      await p.evaluate(()=>{ $('imOptions').open=true; immersiveMode.cameraOpen=true; renderImmersiveOverlay(); });
      const bounds = await p.evaluate(()=>{
        const card = document.querySelector('.im-question');
        card.scrollTop = card.scrollHeight;
        return {msg:$('imMessagesBox').clientHeight, input:$('imChatInput').getBoundingClientRect().bottom,
          send:$('btnImSend').getBoundingClientRect().bottom, cardBottom:card.getBoundingClientRect().bottom,
          optionBottom:card.querySelector('.im-choices').getBoundingClientRect().bottom};
      });
      assert(bounds.msg>=60 && bounds.input<=height && bounds.send<=height && bounds.optionBottom<=bounds.cardBottom+1,
             JSON.stringify({width,height,theme,bounds}));
    }
    await p.evaluate(()=>{
      const img = document.createElement('canvas'); img.width=1100; img.height=560;
      immersiveMode.currentExercise = {id:'new',stem:'看图作答',question_image_refs:[{
        id:'test',width:1100,height:560,orig_url:img.toDataURL()}]};
      immersiveMode.detached = true;
      renderImmersiveOverlay();
    });
    const picture = p.locator('.im-question [data-ac-zoom]');
    await picture.evaluate(img=>img.decode());
    const dims = await picture.boundingBox();
    assert(dims.width>300 && Math.abs(dims.width/dims.height-1100/560)<0.05);
    assert.equal(await p.locator('.im-question').evaluate(c=>c.scrollTop),0);
    await picture.click();
    assert.equal(await p.locator('#imImgLightbox').count(),1);
    assert.equal(await p.locator('#imEdClearCrop,#imEdApply,#imEdCanvas').count(),0);
    const full = p.locator('#imViewImage');
    await full.evaluate(img=>img.decode());
    assert((await full.boundingBox()).width < 800);
    await full.click();
    assert.equal((await full.boundingBox()).width,1100);
    assert(await p.locator('.im-viewer-stage').evaluate(s=>s.scrollWidth>s.clientWidth && s.scrollHeight>s.clientHeight));
    await full.dispatchEvent('wheel',{ctrlKey:true,deltaY:-100});
    assert((await full.boundingBox()).width > 1100);
    await p.keyboard.press('Escape');
    assert.equal(await p.locator('#imImgLightbox').count(),0);
    console.log('PRACTICE_LAYOUT_OK');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    result = subprocess.run([node_bin, '-'], input=js, env=env, capture_output=True, text=True, encoding='utf-8', timeout=45)
    assert result.returncode == 0 and 'PRACTICE_LAYOUT_OK' in result.stdout, result.stderr
    print(result.stdout.strip())


def main():
    import config
    prev_trial_only = bool(getattr(config, "COURSE_STAGE0_TRIAL_ONLY", True))
    # _course_check.py 覆盖 Stage 0–4 完整素养课程回归；试用门禁由 _stage0_trial_check.py 专门校验。
    config.COURSE_STAGE0_TRIAL_ONLY = False
    try:
        _run_main_checks()
    finally:
        config.COURSE_STAGE0_TRIAL_ONLY = prev_trial_only


def _run_main_checks():
    _check_review_lifecycle()
    _check_mastery_replay()
    _check_learning_sync()
    _check_expression_sync()
    _check_shared_evidence()
    _check_session_evidence()
    _check_training_chapter_switch()
    _check_course_resume()
    with tempfile.TemporaryDirectory() as tmp:
        # 1. CourseStore 持久化、解锁、短板与日报闭环
        store = CourseStore(tmp)
        assert store.snapshot()["tracks"]["theory"]["unlocked_units"] == ["0.1"]
        assert not store.can_take_stage0_exam()
        outline = store.outline_snapshot(day="2026-12-04")
        assert outline["course"] == "music" and outline["stage"] == 0
        assert outline["chapters"][0]["unit"] == "0.1" and outline["chapters"][0]["outline"]
        assert outline["today"] == "2026-12-04" and not outline["today_report_submitted"]

        wk = store.record_weak_item("theory", "0.1", "note_name_to_key", "请按 F4", {"midis": [65]})
        assert wk["wrong_count"] == 1
        wk2 = store.record_weak_item("theory", "0.1", "note_name_to_key", "请按 F4", {"midis": [65]})
        assert wk2["wrong_count"] == 2
        assert len(store.due_weak_items("theory")) == 1

        for uid in ("0.1", "0.2", "0.3", "0.4"):
            store.record_session("theory", uid, 82.0, "pass", day="2026-12-03")
            store.record_session("performance", uid, 92.0, "excellent", day="2026-12-03")
        assert store.can_take_stage0_exam()
        assert "0.4" in store.snapshot()["tracks"]["theory"]["unlocked_units"]

        rep = store.submit_daily_report(day="2026-12-03", persona="Claudia")
        assert rep is not None and rep["overall_grade"] == "pass"
        report_count = len(store.snapshot(day="2026-12-03")["reports"])
        rep_again = store.submit_daily_report(day="2026-12-03", persona="Claudia")
        assert rep_again and rep_again["id"] == rep["id"]
        assert len(store.snapshot(day="2026-12-03")["reports"]) == report_count
        assert "音乐素养" in format_inspection_prompt(rep)
        assert store.attach_inspection_reply(rep["id"], "节奏稳，继续保持。", persona="Claudia")

        reloaded = CourseStore(tmp)
        snap = reloaded.snapshot(day="2026-12-03")
        assert snap["latest_inspected"]["inspection_reply"] == "节奏稳，继续保持。"

        # 2. 课程包生成（Stage 0–4 全阶段 20 单元 + 5 场大考）
        assert len(STAGE0_UNITS) == 4 and STAGE0_EXAM["id"] == "0.exam"
        assert len(MUSIC_STAGES) == 5 and len(ALL_UNITS) == 20 and len(STAGE_EXAMS) == 5
        for u in ALL_UNITS:
            ts_u = generate_music_theory_session(u["id"], seed=1)
            ps_u = generate_music_performance_session(u["id"], seed=1)
            assert ts_u["drills"] and ts_u["quiz"] and len(ps_u["exercises"]) >= 3
        for st_idx in range(5):
            ex_st = generate_stage_exam(st_idx, seed=1)
            assert ex_st["theory_drills"] and len(ex_st["exercises"]) == 3

        # 2b. 多阶段晋级：通过 0.exam 解锁 Stage 1 (1.1)，通过 1.exam 解锁 Stage 2 (2.1)
        store.record_session("performance", "0.exam", 85.0, "pass", mode="exam", day="2026-12-03")
        snap1 = store.snapshot(day="2026-12-03")
        assert snap1["stage"] == 1 and "1.1" in snap1["tracks"]["theory"]["unlocked_units"]
        assert "1.1" in snap1["tracks"]["performance"]["unlocked_units"]
        for uid in ("1.1", "1.2", "1.3", "1.4"):
            store.record_session("theory", uid, 80.0, "pass", day="2026-12-03")
            store.record_session("performance", uid, 80.0, "pass", day="2026-12-03")
        assert store.can_take_stage_exam(1)
        store.record_session("performance", "1.exam", 88.0, "pass", mode="exam", day="2026-12-03")
        assert store.snapshot()["stage"] == 2 and "2.1" in store.snapshot()["tracks"]["theory"]["unlocked_units"]

        # 2c. 程序化无限视奏 & 动态乐理题库验证
        sr_a = generate_sight_reading("1.2", seed=101)
        sr_b = generate_sight_reading("1.2", seed=101)
        sr_c = generate_sight_reading("1.2", seed=202)
        assert sr_a == sr_b and sr_a["notes"] != sr_c["notes"]
        for stage in range(1, 5):
            for unit in range(1, 5):
                sr = generate_sight_reading(f"{stage}.{unit}", seed=42)
                melody = [note for note in sr["notes"] if note["hand"] == "R"]
                assert len(melody) > 1
                take = _synth_events(sr["notes"], bpm=sr["target_bpm"])
                result = grade_performance_take(sr["notes"], take, target_bpm=sr["target_bpm"], kind="sight_reading")
                assert result["grade"] == "excellent", (stage, unit, result)
                assert all(abs(a["beat"] + a["dur"] - b["beat"]) < 1e-6 for a, b in zip(melody, melody[1:]))
        dt_a = generate_dynamic_theory_session("2.2", seed=101)
        dt_b = generate_dynamic_theory_session("2.2", seed=202)
        assert dt_a["drills"] != dt_b["drills"]

        # 2d. 真实名曲 .mscx 解析与 Stage 0–4 娱乐曲目验证
        all_rep = list_stage_repertoire()
        assert len(all_rep) >= 18
        for st_idx in range(5):
            st_reps = list_stage_repertoire(st_idx)
            assert len(st_reps) >= 3
        for pid in ("brahms-wiegenlied", "mozart-k545-1", "schumann-kinderszenen-07", "debussy-bergamasque-03", "mozart-k331-3"):
            ex_fun = load_repertoire_exercise(pid, start_measure=1, num_measures=8)
            assert ex_fun is not None and len(ex_fun["notes"]) > 0
        ex_seg2 = load_repertoire_exercise("mozart-k545-1", start_measure=9, num_measures=8)
        assert ex_seg2 is not None and ex_seg2["start_measure"] == 9 and len(ex_seg2["notes"]) > 0

        # 2e. 娱乐模式存档不影响正式成绩与解锁
        before_best = store.snapshot()["tracks"]["performance"]["unit_best_scores"].get("0.1")
        store.record_session("performance", "brahms-wiegenlied", 55.0, "fail", mode="fun", day="2026-12-03")
        after_best = store.snapshot()["tracks"]["performance"]["unit_best_scores"].get("0.1")
        assert before_best == after_best

        ts1 = generate_theory_session("0.1", weak_items=store.due_weak_items("theory"), seed=1)
        ts2 = generate_theory_session("0.1", weak_items=store.due_weak_items("theory"), seed=1)
        assert ts1 == ts2 and ts1["drills"][0]["id"].startswith("d_wk_")
        ps = generate_performance_session("0.4", seed=1)
        assert len(ps["exercises"]) == 3
        exam = generate_stage0_exam(seed=1)
        assert len(exam["theory_drills"]) == 28 and len(exam["exercises"]) == 3

        # 3. 乐理评分与硬门槛
        ok_res = [
            {"id": f"q{i}", "kind": "staff_to_key", "prompt": "p", "target": {"midis": [60]},
             "is_core_staff": True, "correct": True, "response_ms": 1800, "replays": 0}
            for i in range(6)
        ]
        g_exc = grade_theory_session(ok_res, "0.2")
        assert g_exc["grade"] == "excellent" and g_exc["score"] >= 90

        gate_res = list(ok_res)
        gate_res[0] = {**ok_res[0], "correct": False}
        gate_res[1] = {**ok_res[1], "correct": False}  # 2/6 = 33% > 25%
        g_gate = grade_theory_session(gate_res, "0.2")
        assert g_gate["grade"] == "fail" and g_gate["hard_gate_failed"]

        # 4. 演奏评分、视奏停顿硬门槛与速度门槛
        sr_ex = generate_performance_session("0.1")["exercises"][1]  # sight_reading @ 60
        ev_exc = _synth_events(sr_ex["notes"], bpm=60.0)
        r_exc = grade_performance_take(sr_ex["notes"], ev_exc, target_bpm=60.0, kind="sight_reading")
        assert r_exc["grade"] == "excellent" and r_exc["score"] >= 90

        ev_pass = _synth_events(sr_ex["notes"], bpm=54.0)  # 90% speed
        r_pass = grade_performance_take(sr_ex["notes"], ev_pass, target_bpm=60.0, kind="sight_reading")
        assert r_pass["grade"] == "pass"

        ev_slow = _synth_events(sr_ex["notes"], bpm=42.0)  # 70% speed < 75%
        r_slow = grade_performance_take(sr_ex["notes"], ev_slow, target_bpm=60.0, kind="repertoire")
        assert r_slow["grade"] == "fail" and r_slow["hard_gate_failed"]

        ev_pause = _synth_events(sr_ex["notes"], bpm=60.0, pause_after={2, 5})
        r_pause = grade_performance_take(sr_ex["notes"], ev_pause, target_bpm=60.0, kind="sight_reading")
        assert r_pause["grade"] == "fail" and r_pause["long_pauses"] >= 2

        rt = grade_rhythm_tap([0.0, 1.0, 2.0, 3.0], [1000.0, 2000.0, 3000.0, 4000.0], bpm=60.0)
        assert rt["passed"] and rt["score"] >= 90
        mp = grade_melody_playback([60, 62, 64], [60, 62, 64])
        assert mp["passed"] and mp["score"] == 100.0

        # 5. 侧边栏归一化含 course + 录制延时 & 自动翻页选项存在
        assert "course" in DEFAULT_ORDER
        assert "course" in normalize_order(["timer", "comm"])
        assert "recDelaySelect" in _COURSE_HTML and "oit_course_rec_delay" in _COURSE_HTML
        for token in ("createScoreFollower", "oit_course_auto_turn", "btnAutoTurn", "scrollStaffToBeat", "updatePerfLiveUI"):
            assert token in _COURSE_HTML, f"missing {token} in _COURSE_HTML"

        # 6. CoursePage 生命周期与 Action 调度（离屏 Tk）
        class _FakeComm:
            def __init__(self):
                self.messages = []
                self.sent = []
                self.reading_contexts = []

            def persona_name(self):
                return "Claudia"

            def send(self, text, reading_context=""):
                self.sent.append(text)
                self.reading_contexts.append(reading_context)
                reply = "原文细节抓得不错，继续保持。" if reading_context else "合格，下节课重点看左手换指。"
                self.messages.append({"role": "ai", "text": reply})
                return ""

        root = None
        try:
            comm = _FakeComm()
            page = CoursePage(root, tmp, comm=comm)
            page._use_webview = False
            _check_performance_review(page)
            page.show()
            st = page._build_web_state()
            assert st["snapshot"]["stage"] == 2 and len(st["stages"]) == 5 and len(st["units"]) == 20

            res_t = page._handle_web_action({"type": "start_theory", "unit_id": "0.1"})
            assert res_t["ok"] and len(res_t["session"]["drills"]) > 0

            res_fin = page._handle_web_action({
                "type": "finish_theory_session",
                "unit_id": "0.1",
                "results": ok_res,
            })
            assert res_fin["ok"] and res_fin["result"]["grade"] == "excellent"

            res_p = page._handle_web_action({"type": "start_performance", "unit_id": "2.3"})
            assert res_p["ok"] and len(res_p["session"]["exercises"]) == 3
            res_ex = page._handle_web_action({"type": "start_performance", "unit_id": "3.exam", "mode": "exam"})
            assert res_ex["ok"] and res_ex["session"]["unit_id"] == "3.exam"
            res_sr = page._handle_web_action({"type": "new_sight_reading", "unit_id": "1.1"})
            assert res_sr["ok"] and len(res_sr["exercise"]["notes"]) > 0
            res_fun = page._handle_web_action({"type": "start_fun_piece", "piece_id": "brahms-wiegenlied", "start_measure": 1})
            assert res_fun["ok"] and len(res_fun["session"]["exercises"][0]["notes"]) > 0

            res_sub = page._handle_web_action({"type": "submit_daily_report"})
            assert res_sub["ok"] and len(comm.sent) == 1
            page._sync_inspection_from_comm()
            assert page.store.snapshot()["latest_inspected"]["inspection_reply"] == "合格，下节课重点看左手换指。"

            # 7. 文学素养（自由选材、书目推荐、硬锚点+四维评定、Stage 0–4 晋级与临时原文参考上下文）
            assert len(LIT_GENRES) >= 7 and len(LIT_STAGES) == 5 and len(LIT_UNITS) == 20 and len(LIT_EXAMS) == 5
            assert "文学素养" in _COURSE_HTML and "lit_recommend_books" in _COURSE_HTML
            assert "lit_submit_session" in _COURSE_HTML and "handinEphemeralBox" in _COURSE_HTML

            # 7a. 书架 CRUD 与学科切换
            res_sw = page._handle_web_action({"type": "set_active_course", "course": "literature"})
            assert res_sw["ok"] and res_sw["active_course"] == "literature"
            bk_res = page._handle_web_action({
                "type": "lit_add_book",
                "title": "江城",
                "author": "彼得·海斯勒",
                "genre": "documentary",
                "current_chapter": "第一章",
            })
            assert bk_res["ok"] and bk_res["book"]["title"] == "江城"
            bk_id = bk_res["book"]["id"]

            # 不同体裁生成不同切口问题
            s_doc = generate_literature_session("0.1", book={"title": "江城", "genre": "documentary"})
            s_fan = generate_literature_session("0.1", book={"title": "地海巫师", "genre": "fantasy"})
            assert s_doc["questions"][0]["prompt"] != s_fan["questions"][0]["prompt"]

            # 7b. 书目推荐（本地 + AI mock + 畸形 JSON 降级 + Stage 3 跨体裁对照）
            recs_loc = recommend_books_local([bk_res["book"]], stage=3, preferred_genre="documentary", limit=4)
            assert len(recs_loc) == 4 and all(r["title"] != "江城" for r in recs_loc)
            assert any(r["is_contrast"] for r in recs_loc)

            def _mock_rec_ai(_prof, _sys, _msgs, **_kw):
                return '[{"title":"寻路中国","author":"彼得·海斯勒","genre":"documentary","reason":"三线纪实","why_fit":"延续江城视角","lens_tip":"看细节","is_contrast":false},{"title":"地海巫师","author":"厄休拉·勒奎恩","genre":"fantasy","reason":"奇幻经典","why_fit":"跨体裁对照","lens_tip":"看世界观","is_contrast":true}]'

            recs_ai, rec_src = recommend_books_with_ai({"api_key": "k"}, [bk_res["book"]], stage=3, chat_fn=_mock_rec_ai)
            assert rec_src == "ai" and len(recs_ai) == 2

            recs_fb, fb_src = recommend_books_with_ai({"api_key": "k"}, [bk_res["book"]], stage=1, chat_fn=lambda *a, **k: "not-json")
            assert fb_src == "local" and len(recs_fb) >= 2

            # 7c. 硬锚点校验 & 本地/AI 四维评定
            bad_lit = grade_literature_local({
                "unit_id": "0.1",
                "excerpt": "太短了",
                "quotes": ["不在原文里的话"],
                "answers": [{"prompt": "Q1", "answer": "嗯"}],
                "review": "不错",
                "min_review_chars": 80,
            })
            assert bad_lit["grade"] == "fail" and len(bad_lit["hard_gate_failed"]) >= 3

            sample_excerpt = (
                "长江边的清晨总是先被轮渡的汽笛唤醒。码头的石阶被江水舔得发亮，"
                "挑着扁担的菜农蹲在石墩旁抽烟，并不急着吆喝。他只是抬头望了一眼雾气里的对岸，"
                "把竹筐往肩上挪了半寸，仿佛这一天的重量早就称量过了。"
            )
            good_payload = {
                "unit_id": "0.1",
                "lens": "文本抓准",
                "genre": "documentary",
                "min_review_chars": 80,
                "book": bk_res["book"],
                "chapter": "第一章",
                "excerpt": sample_excerpt,
                "quotes": ["他只是抬头望了一眼雾气里的对岸，把竹筐往肩上挪了半寸"],
                "answers": [
                    {"prompt": "Q1", "answer": "这段通过码头清晨的汽笛、石阶和菜农抽烟等白描细节，写出了江边小城克制而沉稳的日常节奏。"},
                    {"prompt": "Q2", "answer": "原文里「把竹筐往肩上挪了半寸」这个动作细节没有煽情，却让人感到人物对生活重量的默认与承接。"},
                ],
                "review": (
                    "我喜欢作者在这里保持的克制叙述距离。文中没有用大段议论去同情菜农，"
                    "而是借「望了一眼雾气里的对岸」和「挪了半寸」的白描动作让细节自己说话。"
                    "这种留白反而比直接抒情更有力量，也让我思考纪实写作中观察与克制的边界。"
                ),
            }
            good_loc = grade_literature_local(good_payload)
            assert good_loc["grade"] in ("pass", "excellent") and good_loc["score"] >= 75.0

            def _mock_grade_ai(_prof, _sys, _msgs, **_kw):
                return '{"breakdown":{"comprehension":23,"evidence":22,"craft":22,"reflection":24},"hard_gate_failed":[],"highlights":["细节锚定准"],"weaknesses":[],"feedback":"扎实细读。"}'

            good_ai = grade_literature_with_ai({"api_key": "k"}, good_payload, chat_fn=_mock_grade_ai)
            assert good_ai["evaluator"] == "ai" and good_ai["grade"] == "excellent" and good_ai["score"] == 91.0

            # AI 即使给高分，硬门槛缺失仍一票否决
            ai_veto = grade_literature_with_ai({"api_key": "k"}, {**good_payload, "excerpt": "太短"}, chat_fn=_mock_grade_ai)
            assert ai_veto["grade"] == "fail" and len(ai_veto["hard_gate_failed"]) >= 1

            # 7d. 示范范例、修正重交与防照抄硬门槛
            assert "stage_exemplar" in s_doc and s_doc["stage_exemplar"]["strong_review"]
            assert "lit_generate_exemplar" in _COURSE_HTML and "btnLitRevise" in _COURSE_HTML and "btnLitExemplar" in _COURSE_HTML

            ex_loc = generate_exemplar_local(good_payload, good_loc)
            assert ex_loc["source"] == "local" and ex_loc["exemplar_review"] and len(ex_loc["revision_steps"]) >= 2

            ex_ai, ex_src = generate_exemplar_with_ai(
                {"api_key": "k"},
                good_payload,
                good_loc,
                chat_fn=lambda *a, **k: '{"diagnosis":"缺少反问","revision_steps":["补一句追问"],"exemplar_quote":"把竹筐往肩上挪了半寸","exemplar_review":"作者借挪了半寸的动作写尽承重感。","why_it_works":["锚点准"]}',
            )
            assert ex_src == "ai" and ex_ai["exemplar_quote"] == "把竹筐往肩上挪了半寸"

            ex_fb, ex_fb_src = generate_exemplar_with_ai({"api_key": "k"}, good_payload, good_loc, chat_fn=lambda *a, **k: "broken")
            assert ex_fb_src == "local" and ex_fb["exemplar_review"]

            copied_grade = grade_literature_local({
                **good_payload,
                "review": ex_loc["exemplar_review"],
                "reference_exemplar": ex_loc["exemplar_review"],
            })
            assert copied_grade["grade"] == "fail" and any("重合度过高" in g for g in copied_grade["hard_gate_failed"])

            # 7e. CoursePage 文学提交、示范生成、修正重交与临时原文参考上下文透传
            res_ls = page._handle_web_action({"type": "lit_start_session", "unit_id": "0.1", "book_id": bk_id})
            assert res_ls["ok"] and res_ls["session"]["book"]["title"] == "江城" and res_ls["session"]["objective"]

            res_lsub = page._handle_web_action({"type": "lit_submit_session", "payload": good_payload, "use_ai": False})
            assert res_lsub["ok"] and res_lsub["status"] == "done" and res_lsub["result"]["grade"] in ("pass", "excellent")

            res_ex_gen = page._handle_web_action({
                "type": "lit_generate_exemplar",
                "payload": good_payload,
                "grade_result": res_lsub["result"],
                "use_ai": False,
            })
            assert res_ex_gen["ok"] and res_ex_gen["status"] == "done" and res_ex_gen["exemplar"]["exemplar_review"]

            rev_payload = {
                **good_payload,
                "revision_count": 1,
                "initial_score": res_lsub["result"]["score"],
                "prev_score": res_lsub["result"]["score"],
            }
            res_lrev = page._handle_web_action({"type": "lit_submit_session", "payload": rev_payload, "use_ai": False})
            assert res_lrev["ok"] and res_lrev["session"]["meta"]["revision_count"] == 1

            res_lprev = page._handle_web_action({"type": "lit_preview_daily_report"})
            assert res_lprev["ok"] and "[课程原文参考]" in res_lprev["ephemeral_context"]
            assert "轮渡的汽笛唤醒" in res_lprev["ephemeral_context"]
            assert "修正打磨：" in res_lprev["prompt"]

            res_lhandin = page._handle_web_action({"type": "lit_submit_daily_report"})
            assert res_lhandin["ok"]
            assert "[课程原文参考]" in comm.reading_contexts[-1]
            assert "轮渡的汽笛唤醒" in comm.reading_contexts[-1]
            assert "轮渡的汽笛唤醒" not in comm.sent[-1]
            page._sync_inspection_from_comm()
            assert page.store.literature_snapshot()["latest_inspected"]["inspection_reply"] == "原文细节抓得不错，继续保持。"

            # 8. 英语素养 Stage 0–4（摸底 + 听写 diff + 轨 A/B + 硬锚点/Chinglish + 修正重交 + 表达库）
            assert len(ENG_STAGES) == 5 and len(ENG_UNITS) == 20 and len(ENG_EXAMS) == 5
            assert len(PLACEMENT_QUESTIONS) == 10
            pl_test = generate_placement_test()
            assert len(pl_test["questions"]) == 10 and "answer" not in pl_test["questions"][0]

            # 8a. 摸底分级测试：低分→Stage 0，全对→Stage 4，中等→Stage 2
            pl_low = grade_placement_test({})
            assert pl_low["recommended_stage"] == 0 and pl_low["score"] == 0.0
            all_right = {q["id"]: q["answer"] for q in PLACEMENT_QUESTIONS}
            pl_high = grade_placement_test(all_right)
            assert pl_high["recommended_stage"] == 4 and pl_high["score"] == 100.0
            mid_ans = {q["id"]: q["answer"] for q in PLACEMENT_QUESTIONS if q["stage"] <= 2}
            pl_mid = grade_placement_test(mid_ans)
            assert pl_mid["recommended_stage"] == 2

            # 8b. 听写逐词对齐与轨 A 评分
            d_ok = grade_dictation_sentence("Don't forget to turn off the lights.", "Do not forget to turn off the lights")
            assert d_ok["passed"] and d_ok["score"] == 100.0
            d_miss = grade_dictation_sentence("Despite the tight schedule we finished", "Despite the schedule")
            assert not d_miss["passed"] and any(w["status"] == "missing" for w in d_miss["word_diff"])
            # 多写的每一个词都要扣分，第一个 extra 不能免费
            d_extra1 = grade_dictation_sentence("the quick brown fox jumps over the lazy dog", "the quick brown fox banana jumps over the lazy dog")
            d_extra2 = grade_dictation_sentence("the quick brown fox jumps over the lazy dog", "the quick brown fox banana jumps over the lazy dog apple")
            assert d_extra1["score"] < 100.0 and d_extra2["score"] < d_extra1["score"]
            assert sum(1 for w in d_extra1["word_diff"] if w["status"] == "extra") == 1
            assert sum(1 for w in d_extra2["word_diff"] if w["status"] == "extra") == 2

            drill_s = generate_english_drill_session("1.1", mode="lesson")
            assert len(drill_s["questions"]) == 6
            drill_ans = {}
            for q in drill_s["questions"]:
                drill_ans[q["id"]] = q["sentence"] if q["qtype"] == "dictation" else q["answer"]
            drill_res = grade_english_drill_session(drill_s, drill_ans)
            assert drill_res["grade"] == "excellent" and drill_res["score"] == 100.0

            # 8c. 轨 B 写作硬锚点（字数不足、非英文、照抄范例）+ Chinglish 检出 + AI 评分/降级
            w_sess = generate_english_writing_session("2.1")
            assert w_sess["stage"] == 2 and w_sess["min_words"] == 80 and w_sess["stage_exemplar"]
            bad_short = check_english_hard_anchors({"unit": "2.1", "draft": "Hi Rachel, delay to Thursday."})
            assert "insufficient_words" in bad_short["hard_gate_failed"]
            bad_zh = check_english_hard_anchors({"unit": "2.1", "draft": "你好这是中文回复不是英文" * 4})
            assert "non_english_response" in bad_zh["hard_gate_failed"]
            bad_copy = grade_english_writing_local({
                "unit": "2.1",
                "task": w_sess["task"],
                "draft": w_sess["task"]["natural_exemplar"],
            })
            assert bad_copy["grade"] == "fail" and "copied_exemplar" in bad_copy["hard_gate_failed"]

            ch_notes = detect_chinglish("I very like this plan, and there have many reasons to discuss about it.")
            assert len(ch_notes) >= 3

            good_eng_draft = (
                "Hi Rachel, I wanted to give you a quick heads-up regarding tomorrow's draft. "
                "Given that the upstream dataset arrived two days late, I need a bit more time to run final checks "
                "so we do not ship incomplete figures. Would pushing the deadline to Thursday afternoon work on your end? "
                "Meanwhile, I can send over the outline today if that helps you review the structure in advance. "
                "Please let me know if you prefer another time slot. Thanks so much for your flexibility and understanding."
            )
            good_eng_payload = {
                "unit": "2.1",
                "stage": 2,
                "min_words": 80,
                "scenario_zh": w_sess["task"]["scenario_zh"],
                "source_excerpt": w_sess["task"]["source_excerpt"],
                "prompt_en": w_sess["task"]["prompt_en"],
                "target_expressions": w_sess["task"]["target_expressions"],
                "keywords": w_sess["task"]["keywords"],
                "task": w_sess["task"],
                "draft": good_eng_draft,
            }
            eng_loc = grade_english_writing_local(good_eng_payload)
            assert eng_loc["grade"] in ("pass", "excellent") and eng_loc["score"] >= 75

            eng_ai_ok = grade_english_writing_with_ai(
                {"api_key": "k"},
                good_eng_payload,
                chat_fn=lambda *a, **k: (
                    '{"breakdown":{"accuracy":23,"naturalness":23,"precision":22,"coherence":23},'
                    '"chinglish_notes":[],"highlights":["语域得体"],"weaknesses":[],"feedback":"结构清晰自然。"}',
                    {},
                ),
            )
            assert eng_ai_ok["evaluator"] == "ai" and eng_ai_ok["grade"] == "excellent"

            eng_ai_veto = grade_english_writing_with_ai(
                {"api_key": "k"},
                {**good_eng_payload, "draft": "too short"},
                chat_fn=lambda *a, **k: ('{"breakdown":{"accuracy":25,"naturalness":25,"precision":25,"coherence":25}}', {}),
            )
            assert eng_ai_veto["grade"] == "fail" and "insufficient_words" in eng_ai_veto["hard_gate_failed"]

            eng_ai_fb = grade_english_writing_with_ai({"api_key": "k"}, good_eng_payload, chat_fn=lambda *a, **k: ("broken", {}))
            assert eng_ai_fb["evaluator"] == "local" and eng_ai_fb.get("fallback_reason")

            captured_grade_kw = {}
            def _mock_dims_ai(*a, **k):
                captured_grade_kw.update(k)
                return ('{"dimensions":[22,21,23,22],"comment":"句式衔接自然。"}', {})
            eng_ai_dims = grade_english_writing_with_ai({"api_key": "k"}, good_eng_payload, chat_fn=_mock_dims_ai)
            assert eng_ai_dims["evaluator"] == "ai" and eng_ai_dims["score"] == 88.0 and eng_ai_dims["feedback"] == "句式衔接自然。"
            assert captured_grade_kw.get("max_tokens", 0) >= 4096 and captured_grade_kw.get("timeout", 0) >= 120

            eng_ex_loc = generate_english_exemplar_local(good_eng_payload, eng_loc)
            assert eng_ex_loc["natural"] and eng_ex_loc["advanced"]
            eng_ex_ai, eng_ex_src = generate_english_exemplar_with_ai(
                {"api_key": "k"},
                good_eng_payload,
                eng_loc,
                chat_fn=lambda *a, **k: ('{"natural":"Natural ver.","advanced":"Advanced ver.","key_upgrades":["动词升级"],"rewrite_tips":["精简"]}', {}),
            )
            assert eng_ex_src == "ai" and eng_ex_ai["advanced"] == "Advanced ver."

            # 8d. CoursePage 英语全链路联调 + 切换至英语自动关闭 MIDI
            assert page._handle_web_action({"type": "set_active_course", "course": "english"})["active_course"] == "english"
            assert page._midi_input is None
            res_epl = page._handle_web_action({"type": "eng_submit_placement", "answers": mid_ans})
            assert res_epl["ok"] and res_epl["placement"]["stage"] == 2
            assert "2.1" in page.store.english_snapshot()["tracks"]["drill"]["unlocked_units"]

            res_ed = page._handle_web_action({"type": "eng_start_drill", "unit_id": "2.1"})
            assert res_ed["ok"] and len(res_ed["session"]["questions"]) == 6
            res_ed_sub = page._handle_web_action({
                "type": "eng_submit_drill",
                "session": res_ed["session"],
                "answers": {q["id"]: (q["sentence"] if q["qtype"] == "dictation" else q["answer"]) for q in res_ed["session"]["questions"]},
            })
            assert res_ed_sub["ok"] and res_ed_sub["result"]["grade"] == "excellent"

            res_ew_sub = page._handle_web_action({"type": "eng_submit_writing", "payload": good_eng_payload, "use_ai": False})
            assert res_ew_sub["ok"] and res_ew_sub["status"] == "done" and res_ew_sub["result"]["grade"] in ("pass", "excellent")

            res_ew_rev = page._handle_web_action({
                "type": "eng_submit_writing",
                "payload": {
                    **good_eng_payload,
                    "revision_count": 1,
                    "initial_score": res_ew_sub["result"]["score"],
                    "prev_score": res_ew_sub["result"]["score"],
                },
                "use_ai": False,
            })
            assert res_ew_rev["ok"] and res_ew_rev["session"]["meta"]["revision_count"] == 1

            # 8e. 英语已做题标记 + 题库耗尽后 AI 出题参数与降级 + 跨设备同步
            from course import generate_english_drill_with_ai, generate_english_writing_with_ai
            from course.english_stages import ENG_DRILL_BANK, ENG_WRITING_TASKS

            done_drill_ids = page.store.get_english_done_ids("drill")
            assert len(done_drill_ids) == 6
            done_write_ids = page.store.get_english_done_ids("writing")
            assert w_sess["task"]["task_id"] in done_write_ids

            # 再抽一轮 2.1（内置 8 选 + 4 听写，已做 4 选 + 2 听写），未做题恰好足够，不应标记耗尽
            res_ed2 = page._handle_web_action({"type": "eng_start_drill", "unit_id": "2.1", "use_ai": False})
            assert res_ed2["ok"] and not res_ed2["session"]["bank_exhausted"]
            assert not (set(q["id"] for q in res_ed2["session"]["questions"]) & set(done_drill_ids))

            # 标记 Stage 2 全部内置题已做，触发 AI 生成并核验传入参数
            all_s2_ids = [c["id"] for c in ENG_DRILL_BANK[2]["choices"]] + [d["id"] for d in ENG_DRILL_BANK[2]["dictations"]]
            captured_drill_prompt = {}

            def _mock_drill_ai(prof, sys_p, msgs, **kw):
                captured_drill_prompt["sys"] = sys_p
                captured_drill_prompt["user"] = msgs[0]["content"]
                captured_drill_prompt["task"] = prof.get("_task") if isinstance(prof, dict) else None
                return (
                    '{"choices":['
                    '{"kind":"语域","prompt":"AI题1","options":["A1","B1","C1","D1"],"answer":1,"explanation":"解析1","expression":{"phrase":"keep in mind","note":"记住"}},'
                    '{"kind":"搭配","prompt":"AI题2","options":["A2","B2","C2","D2"],"answer":0,"explanation":"解析2"},'
                    '{"kind":"Chinglish","prompt":"AI题3","options":["A3","B3","C3","D3"],"answer":2,"explanation":"解析3"},'
                    '{"kind":"辨析","prompt":"AI题4","options":["A4","B4","C4","D4"],"answer":3,"explanation":"解析4"}'
                    '],"dictations":['
                    '{"sentence":"Could we push the review meeting to Friday morning?","hint_zh":"我们能把评审会推到周五上午吗？","focus_words":["review","meeting"]},'
                    '{"sentence":"I appreciate you flagging this issue before launch.","hint_zh":"感谢你在上线前指出这个问题。","focus_words":["flagging","launch"]}'
                    ']}',
                    {},
                )

            ai_drill = generate_english_drill_with_ai(
                {"api_key": "k"},
                "2.1",
                mode="lesson",
                weak_items=[{"kind": "语域", "prompt": "测试薄弱题"}],
                done_ids=all_s2_ids,
                recent_weaknesses=["语域衔接偏生硬"],
                expressions=[{"phrase": "wrap up"}],
                chat_fn=_mock_drill_ai,
            )
            assert ai_drill["source"] == "ai" and ai_drill["bank_exhausted"] and len(ai_drill["questions"]) == 6
            assert all(q["id"].startswith("ai_d2_") and q["source"] == "ai" and not q["already_done"] for q in ai_drill["questions"])
            assert "CEFR B2" in captured_drill_prompt["user"] and "2.1" in captured_drill_prompt["user"]
            assert "测试薄弱题" in captured_drill_prompt["user"] and "语域衔接偏生硬" in captured_drill_prompt["user"]
            assert "wrap up" in captured_drill_prompt["user"] and captured_drill_prompt["task"] == "英语出题"
            assert grade_english_drill_session(
                ai_drill,
                {q["id"]: (q["sentence"] if q["qtype"] == "dictation" else q["answer"]) for q in ai_drill["questions"]},
            )["grade"] == "excellent"

            # AI 异常时优雅降级回本地题库
            fb_drill = generate_english_drill_with_ai({"api_key": "k"}, "2.1", done_ids=all_s2_ids, chat_fn=lambda *a, **k: ("not json", {}))
            assert fb_drill["source"] == "local" and fb_drill["bank_exhausted"] and len(fb_drill["questions"]) == 6
            assert all(q["already_done"] for q in fb_drill["questions"])

            # 写作题已做过触发 AI 生成新场景，并核验传入参数
            captured_write_prompt = {}

            def _mock_write_ai(prof, sys_p, msgs, **kw):
                captured_write_prompt["user"] = msgs[0]["content"]
                return (
                    '{"task":{"title":"给合作方写一封延期致歉信","scenario_zh":"由于测试环境故障，需要向外部合作方委婉延期交付。",'
                    '"source_excerpt":"Context: Partner expects the demo pack on Tuesday.","prompt_en":"Write a polite reschedule email.",'
                    '"required_points":["解释原因","提出替代时间","表达感谢"],'
                    '"target_expressions":["push back","keep you posted","appreciate your patience"],'
                    '"natural_exemplar":"Hi Alex, thanks for your patience while we finalize the demo pack. Due to an unexpected issue in our test environment, we will need to push back the delivery to Thursday morning. I will keep you posted on our progress tomorrow afternoon.",'
                    '"advanced_exemplar":"Hi Alex, thank you for bearing with us as we wrap up final checks. An unexpected hiccup in our staging environment means we need to push back delivery until Thursday morning. I will keep you posted once the build passes verification.",'
                    '"keywords":["patience","test","environment","thursday","delivery"]}}',
                    {},
                )

            ai_write = generate_english_writing_with_ai(
                {"api_key": "k"},
                "2.1",
                done_ids=[ENG_WRITING_TASKS["2.1"]["task_id"]],
                due_expressions=[{"phrase": "touch base"}],
                recent_titles=["旧标题记录"],
                recent_weaknesses=["语气偏生硬"],
                rubric_avg={"accuracy": 22.0, "naturalness": 18.0, "precision": 20.0, "coherence": 21.0},
                chinglish_examples=["very like"],
                chat_fn=_mock_write_ai,
            )
            assert ai_write["source"] == "ai" and ai_write["bank_exhausted"] and not ai_write["already_done"]
            assert ai_write["task"]["task_id"].startswith("ai_ew_2_1_")
            assert "touch base" in ai_write["task"]["target_expressions"]
            assert "CEFR B2" in captured_write_prompt["user"] and "旧标题记录" in captured_write_prompt["user"]
            assert "语气偏生硬" in captured_write_prompt["user"] and "very like" in captured_write_prompt["user"]
            assert "touch base" in captured_write_prompt["user"] and "18.0/25" in captured_write_prompt["user"]

            # 跨设备同步 done_drill_ids / done_writing_ids
            page.store.mark_english_items_done("drill", all_s2_ids)
            sdoc = page.store.sync_doc()
            assert set(all_s2_ids).issubset(set(sdoc["prog:english"]["done_drill_ids"]))
            assert ENG_WRITING_TASKS["2.1"]["task_id"] in sdoc["prog:english"]["done_writing_ids"]
            store2 = CourseStore(os.path.join(tmp, "sync_peer"))
            assert store2.apply_sync_doc({"prog:english": sdoc["prog:english"]})
            assert set(all_s2_ids).issubset(set(store2.get_english_done_ids("drill")))
            assert ENG_WRITING_TASKS["2.1"]["task_id"] in store2.get_english_done_ids("writing")

            # 表达库增删与去重
            ex1 = page._handle_web_action({"type": "eng_add_expression", "phrase": "bear the brunt", "note": "首当其冲"})
            ex2 = page._handle_web_action({"type": "eng_add_expression", "phrase": "Bear The Brunt", "note": "首当其冲承受"})
            assert ex1["ok"] and ex2["ok"] and ex1["expression"]["id"] == ex2["expression"]["id"]
            assert len(page.store.english_snapshot()["expression_bank"]) == 1
            assert page._handle_web_action({"type": "eng_remove_expression", "id": ex1["expression"]["id"]})["ok"]

            # 英语日报预览与提交 + [课程原文参考] 临时上下文透传
            res_eprev = page._handle_web_action({"type": "eng_preview_daily_report"})
            assert res_eprev["ok"] and "[课程原文参考]" in res_eprev["ephemeral_context"]
            assert "Rachel" in res_eprev["ephemeral_context"] and "修正进步：" in res_eprev["prompt"]
            res_ehandin = page._handle_web_action({"type": "eng_submit_daily_report"})
            assert res_ehandin["ok"]
            assert "[课程原文参考]" in comm.reading_contexts[-1] and "Rachel" in comm.reading_contexts[-1]
            assert "Rachel" not in comm.sent[-1]
            page._sync_inspection_from_comm()
            assert page.store.english_snapshot()["latest_inspected"]["inspection_reply"] == "原文细节抓得不错，继续保持。"

            assert "eng_submit_writing" in _COURSE_HTML and "speakEnglish" in _COURSE_HTML

            # 切回音乐素养确保不影响状态
            page._handle_web_action({"type": "set_active_course", "course": "music"})
            assert page.store.snapshot()["active_course"] == "music"

            # 9. Claudia 亲密关系条件：所有长期课程均全部通过（courses:all）
            from comm.comm_builtin import BUILTIN_PERSONAS, DEFAULT_ROUTINE
            from comm.comm_rules import condition_rules
            from comm.comm_templates import template_rules
            from comm import Comm

            cl_tmpl = template_rules(BUILTIN_PERSONAS[DEFAULT_ROUTINE])
            cond_norm = condition_rules(cl_tmpl, strict=False)
            cond_strict = condition_rules(cl_tmpl, strict=True)
            assert cond_norm and "courses" in cond_norm[1]
            assert cond_strict and "courses" in cond_strict[1]
            assert condition_rules("[condition]\ncourses:music\n[/condition]") is None

            with tempfile.TemporaryDirectory() as ctd:
                pdir = os.path.join(ctd, "personas")
                ddir = os.path.join(ctd, "data")
                os.makedirs(pdir, exist_ok=True)
                os.makedirs(ddir, exist_ok=True)
                from course import get_course_store
                cs = get_course_store(ddir)
                assert cs.all_courses_completed()["passed"] is False
                assert cs.all_courses_completed()["passed_count"] == 0

                # 仅通过音乐单轨（theory 过 4.exam，performance 未过）不算通过
                cs.record_session("theory", "4.exam", 90.0, "excellent", mode="exam", course="music")
                assert cs.all_courses_completed()["passed"] is False

                # 通过音乐双轨 + 文学，但英语未过，仍不算全部通过
                cs.record_session("performance", "4.exam", 88.0, "pass", mode="exam", course="music")
                cs.record_session("reading", "4.exam", 85.0, "pass", mode="exam", course="literature")
                assert cs.all_courses_completed()["passed_count"] == 2
                assert cs.all_courses_completed()["passed"] is False

                c_comm = Comm(ddir, pdir)
                rows_before = {r[0]: r for r in c_comm.condition_state()}
                assert "X" in rows_before and not rows_before["X"][4]
                assert "音乐素养已通过" in rows_before["X"][2] and "英语素养未通过" in rows_before["X"][2]

                # 补齐英语双轨 4.exam 后，全部通过
                cs.record_session("drill", "4.exam", 92.0, "excellent", mode="exam", course="english")
                cs.record_session("writing", "4.exam", 86.0, "pass", mode="exam", course="english")
                assert cs.all_courses_completed()["passed_count"] == 3
                assert cs.all_courses_completed()["passed"] is True
                rows_after = {r[0]: r for r in c_comm.condition_state()}
                assert rows_after["X"][4] is True and "已通过 3/3 门" in rows_after["X"][2]

            # 英语 SAPI TTS、真钢琴采样状态、自动生成标记与前端乐理/循环/自动播放检查
            import base64
            import io
            import wave
            from course.english_tts import _cache_path, _offline_wav, synthesize_english_wav
            from unittest.mock import patch
            from course import english_tts_models
            speech_file = _cache_path("Practice makes perfect.", "en-US", 1.0)
            assert not os.path.isdir(speech_file)
            wav_data = synthesize_english_wav("Practice makes perfect.", "en-US", 1.0)
            assert wav_data[:4] == b"RIFF" and len(wav_data) > 1000, "英语 TTS 必须生成有效 WAV 音频"
            assert os.path.isfile(speech_file) or os.path.isfile(speech_file + ".offline.wav")
            assert synthesize_english_wav("Practice makes perfect.", "en-US", 1.0) == wav_data
            spoken = page._dispatch_web_action({"type": "eng_speak", "text": "Practice makes perfect.", "engine": "sapi"})
            assert spoken["ok"] and base64.b64decode(spoken["audio_b64"]) == wav_data, spoken.get("error")
            spoken_auto = page._dispatch_web_action({"type": "eng_speak", "text": "Practice makes perfect."})
            assert spoken_auto["ok"] and len(base64.b64decode(spoken_auto["audio_b64"])) > 256, spoken_auto.get("error")
            assert spoken_auto["mime"] in ("audio/wav", "audio/mpeg")
            with tempfile.TemporaryDirectory() as tts_tmp:
                tm = english_tts_models.EnglishTtsModelManager(tts_tmp)
                assert "kokoro" not in tm.available_engines() and "piper" not in tm.available_engines()
                kdir = tm.model_dir("kokoro")
                os.makedirs(kdir, exist_ok=True)
                for _, local_name, _ in english_tts_models.MODEL_SPECS["kokoro"]["files"]:
                    with open(os.path.join(kdir, local_name), "wb") as fh:
                        fh.write(b"ok")
                with patch.object(english_tts_models, 'runtime_installed', return_value=True):
                    assert tm.is_installed("kokoro") and "kokoro" in tm.available_engines()
                    assert tm.set_engine("kokoro") == "kokoro" and tm.selected_engine() == "kokoro"
                tm.uninstall("kokoro")
                assert "kokoro" not in tm.available_engines() and tm.selected_engine() == "auto"
            durations = []
            for speed in (0.8, 1.2):
                with wave.open(io.BytesIO(_offline_wav("Practice makes perfect.", speed)), "rb") as audio:
                    assert any(audio.readframes(audio.getnframes()))
                    durations.append(audio.getnframes() / audio.getframerate())
            assert durations[0] > durations[1] > 0.5

            import music_piano_samples
            ps_st = music_piano_samples.piano_samples_status()
            assert ps_st["total"] == len(music_piano_samples.SAMPLE_NOTES) and ps_st["total"] >= 20

            th_dyn = generate_music_theory_session("0.1")
            assert set(th_dyn.get("auto_generated_phases") or []) == {"drills", "quiz"}
            perf_dyn = generate_music_performance_session("0.1")
            assert any(ex.get("kind") == "sight_reading" and ex.get("auto_generated") for ex in perf_dyn["exercises"])
            eng_dyn = generate_english_drill_session("0.1")
            assert eng_dyn.get("auto_generated") is True

            for marker in (
                "itemMissed", "scheduleTheoryAutoPlay", "reroll_theory_phase",
                "btnToggleTheoryLoop", "btnTogglePerfLoop", "btnEngDrillLoop",
                "pianoNoteOn", "pianoNoteOff", "eng_speak",
                "workspace-shell", "renderTeacherView", "renderModelsView",
                "renderStyleView", "renderModulesView", "renderScienceModuleView",
                "renderImmersiveOverlay", "_prettyTex",
                "function esc(", "askTeacherWithContext", "renderSimpleMd",
                "PC_PIANO_MAP", "pausedWorkspace", "oep_generate_exercise",
                "renderOverviewView", "btnTeacherAddImg", "teacherScrollBottomBtn",
                'data-tab="staged"', "export_course_archive",
                "btnEngGoHandin", "展开作答与批改详情", "fallback_reason",
            ):
                assert marker in _COURSE_HTML, f"缺少前端功能标记: {marker}"
            teacher_view = _COURSE_HTML.split("function renderTeacherView(", 1)[1].split("function renderStyleView(", 1)[0]
            for marker in ("immersive-overlay", "im-messages", "teacherPromptInput", "ai_teacher_ask",
                           "btnManualCompress", "btnAddLiveMem", "btnSearchExchanges", "btnResumePausedWs"):
                assert marker in teacher_view, marker
            for marker in ("im-question", "data-im-sym", "data-im-quick", "im-review"):
                assert marker not in teacher_view, marker
            for removed in ("navViewOverview", "navViewStaged", "navViewExternal", "navViewTeacher", "renderExternalView"):
                assert removed not in _COURSE_HTML, f"已删除入口仍残留: {removed}"

            # OEP 原生模块、课程注册表与统一 AI 配置 / 上下文检查
            from course import CourseAIStore, CourseDescriptor, CourseRegistry, GaokaoPhysicsStore, OEPMathStore
            reg = CourseRegistry()
            assert reg.has("music") and reg.has("oep") and reg.has("physics")
            reg.register(CourseDescriptor(id="chem", name="高考化学", short_label="CHM", category="custom"))
            assert reg.has("chem") and reg.unregister("chem")

            ai_st = CourseAIStore(tmp)
            cfg = ai_st.save_profile(
                label="TestProf",
                protocol="openai",
                base_url="https://api.openai.com/v1",
                model="gpt-4o-mini",
                api_key="sk-test-123",
            )
            assert len(cfg["profiles"]) == 1 and cfg["main"] == cfg["profiles"][0]["id"]
            assert "api_key" not in cfg["profiles"][0] and cfg["profiles"][0]["has_key"] is True
            cfg2 = ai_st.assign_role("teacher", cfg["main"])
            assert cfg2["roles"]["teacher"] == cfg["main"]
            st_style = ai_st.save_teacher_style("简洁克制，优先给轻提示。")
            assert st_style["custom"] == "简洁克制，优先给轻提示。"
            phys_style = ai_st.save_teacher_style("先画受力图再列方程。", course="physics")
            assert phys_style["custom"] == "先画受力图再列方程。"
            assert ai_st.get_teacher_style("music")["effective"] == "简洁克制，优先给轻提示。"
            assert ai_st.get_teacher_style("physics")["effective"] == "先画受力图再列方程。"
            assert "const expAns =" not in _COURSE_HTML
            assert "const solRef =" not in _COURSE_HTML

            # 教师图片按所选模型协议编码，且旧历史中的自动参考答案 / 解析不再随对话发送。
            import ai_assist
            from course import CourseAIStore

            teacher_store = CourseAIStore(os.path.join(tmp, "teacher-image"))
            teacher_store._state["context"]["exchanges"].append({
                "id": 1,
                "course": "oep",
                "prompt": (
                    "【当前题目】题目原文\n"
                    "【参考答案（仅供教师核对，学生未索要时不要直接剧透）】历史标准答案\n"
                    "【参考解析（仅供教师核对）】历史标准解析\n\n"
                    "【学生提问/作答】请看我的步骤"
                ),
                "reply": "继续说明你的思路。",
            })
            png_data_url = (
                "data:image/png;base64,"
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/P7sAAAAASUVORK5CYII="
            )
            captured_teacher_messages = []
            original_chat_messages = ai_assist.chat_messages

            def _capture_teacher_chat(_profile, _system, messages, **_kwargs):
                captured_teacher_messages.append(messages)
                return "已看图"

            ai_assist.chat_messages = _capture_teacher_chat
            try:
                for protocol, expected_image_type in (
                    ("openai", "image_url"),
                    ("anthropic", "anthropic_image"),
                    ("gemini", "inlineData"),
                ):
                    profile = {
                        "config_id": "teacher-test",
                        "provider": "custom",
                        "protocol": protocol,
                        "base_url": "https://example.com",
                        "model": "vision-test",
                        "api_key": "test-key",
                    }
                    teacher_store.ask_teacher(
                        course="oep",
                        course_label="数学",
                        prompt="请看我的作答。",
                        image_data=[png_data_url, png_data_url],
                        fallback_profile=profile,
                    )
                    sent_messages = captured_teacher_messages[-1]
                    assert "历史标准答案" not in str(sent_messages)
                    assert "历史标准解析" not in str(sent_messages)
                    image_content = sent_messages[-1]["content"]
                    # 新版 _build_image_user_content 会在每张图片前插入页码/角色标签
                    assert len(image_content) == 5 and image_content[1] == image_content[3] and "text" in image_content[4]
                    assert "第 1/2 页" in str(image_content[0].get("text") or "") and "第 2/2 页" in str(image_content[2].get("text") or "")
                    if expected_image_type == "anthropic_image":
                        assert any(
                            isinstance(part, dict) and part.get("type") == "image"
                            for part in image_content
                        ), (protocol, image_content)
                    else:
                        assert any(
                            isinstance(part, dict) and expected_image_type in part
                            for part in image_content
                        ), (protocol, image_content)
            finally:
                ai_assist.chat_messages = original_chat_messages
            mems = ai_st.upsert_live_memory("导数切线斜率容易忘检查定义域")
            assert len(mems) == 1
            ctx_cfg = ai_st.save_context_settings(auto_compress=True, compress_ratio_pct=75)
            assert ctx_cfg["auto_compress"] is True and ctx_cfg["compress_ratio_pct"] == 75

            # 6 个高考科目均不再本地生成内容：无模型时报错，mock AI 时正常生成且带防重复提示
            import course.oep_math as _om_mod
            import course.gaokao_physics as _gp_mod
            import course.gaokao_chinese as _gc_mod
            import course.gaokao_chemistry as _gch_mod
            import course.gaokao_biology as _gbio_mod
            import course.gaokao_english as _gke_mod
            from course import GaokaoChineseStore, GaokaoChemistryStore, GaokaoBiologyStore, GaokaoEnglishStore

            _check_practice_history((
                (_om_mod, OEPMathStore, "M02", "M01"),
                (_gp_mod, GaokaoPhysicsStore, "P02", "P01"),
                (_gc_mod, GaokaoChineseStore, "C02", "C01"),
                (_gch_mod, GaokaoChemistryStore, "H02", "H01"),
                (_gbio_mod, GaokaoBiologyStore, "B02", "B01"),
                (_gke_mod, GaokaoEnglishStore, "E02", "E01"),
            ))
            _mock_prof = {"protocol": "openai", "base_url": "https://example.com", "api_key": "k", "model": "mock-gen"}
            _orig_calls = (
                _om_mod.call_model_text, _gp_mod.call_model_text, _gc_mod.call_model_text,
                _gch_mod.call_model_text, _gbio_mod.call_model_text, _gke_mod.call_model_text,
            )

            def _mock_gen_call(_prof, _sys, msgs, *, json_output=False):
                if "PASS" in _sys or "阅卷" in _sys:
                    return "PASS\n解答正确。"
                if "entries" in _sys:
                    return '{"entries":[{"id":"K1","kind":"knowledge","name":"核心概念1"},{"id":"T1","kind":"technique","name":"核心技巧1"},{"id":"M1","kind":"memory","name":"必背结论1"}]}'
                if "items 数组" in _sys:
                    return '[{"kind":"knowledge","title":"要点1","summary":"摘要1","pitfall":"易错1"}]'
                return '{"stem":"AI生成测试题干（含 $x^2+1$）","question_type":"fill_blank","answer":"42","solution":"完整解析步骤"}'

            try:
                om = OEPMathStore(tmp)
                assert om.is_enabled() is False
                assert om.set_enabled(True)["enabled"] is True
                try:
                    om.generate_exercise("M09", profile=None)
                    assert False, "无模型时不应本地生成题目"
                except RuntimeError:
                    pass

                for m in (_om_mod, _gp_mod, _gc_mod, _gch_mod, _gbio_mod, _gke_mod):
                    m.call_model_text = _mock_gen_call

                idx = om.generate_index("M09", profile=_mock_prof)
                assert idx["source"] == "ai" and len(idx["entries"]) >= 2
                ex_math = om.generate_exercise("M09", profile=_mock_prof, difficulty=60, novelty=50)
                assert ex_math["source"] == "ai" and ex_math["stem"]
                assert ex_math["question_type"] == "fill_blank"
                sub_math = om.submit_exercise("M09", answer=ex_math["expected_answer"])
                assert sub_math["is_correct"] is True
                assert om.dispute_exercise("M09")["disputed"] is True

                gp = GaokaoPhysicsStore(tmp)
                psnap = gp.snapshot()
                assert len(psnap["modules"]) == 16 and psnap["current_index"]["entries"] == []
                pidx = gp.generate_index("P03", profile=_mock_prof)
                assert pidx["source"] == "ai" and len(pidx["entries"]) >= 2
                # 同 ID 的新课时内容必须清除旧完成状态；未变课时则保留进度。
                old_index = {"entries": [
                    {"id": "K1", "kind": "knowledge", "name": "旧主题", "goal": "旧目标", "pitfall": "旧易错"},
                    {"id": "T1", "kind": "technique", "name": "稳定主题", "goal": "稳定目标", "pitfall": "稳定易错"},
                ]}
                gp._state["indexes"]["P03"] = old_index
                gp.start_lesson("P03", "K1")
                gp.complete_lesson("P03", "K1")
                gp.start_lesson("P03", "T1")
                gp.complete_lesson("P03", "T1")
                gp._reset_progress_for_changed_lessons_unlocked("P03", old_index["entries"], [
                    {"id": "K1", "kind": "knowledge", "name": "新主题", "goal": "新目标", "pitfall": "新易错"},
                    old_index["entries"][1],
                ])
                lesson_states = {row["id"]: row["status"] for row in gp.course_track_snapshot("P03")["lessons"]}
                assert lesson_states["K1"] == "todo" and lesson_states["T1"] == "done"

                # 注入有效的 kind="memory" 必背条目，并验证非必背条目会被拒绝。
                gp._state["indexes"]["P03"]["entries"].append({
                    "id": "M1", "kind": "memory", "name": "必背结论1",
                    "goal": "掌握必背二级结论", "pitfall": "注意适用条件",
                })
                try:
                    gp.toggle_memorized("K1")
                    raise AssertionError("非必背条目不应允许加入必背清单")
                except ValueError:
                    pass
                assert "M1" in gp.toggle_memorized("M1")["memorized_ids"]
                assert "M1" not in gp.toggle_memorized("M1")["memorized_ids"]
                assert "M1" in gp.toggle_memorized("M1")["memorized_ids"]
                # 校验 get_module / guard_submission 的失效模块回退目标与 store.default_module_id 一致
                assert gp.get_module("P99")["id"] == gp.default_module_id == "P03"
                assert GaokaoChineseStore(tmp).get_module("C99")["id"] == GaokaoChineseStore.default_module_id == "C03"
                pex = gp.generate_exercise("P01", profile=_mock_prof, difficulty=60, novelty=40)
                assert pex["source"] == "ai" and gp.submit_exercise("P01", answer=pex["expected_answer"])["is_correct"] is True

                # 跨学科 Trigger 档案 + 英语表达库 SRS 回流 + 文学分体裁脚手架检查
                trg = store.add_trigger(course="music", cue="看到降号调号", strategy="先确认主音再定位半音阶")
                assert trg["cue"] == "看到降号调号" and len(store.list_triggers("music")) == 1
                assert store.remove_trigger(trg["id"]) is True

                ex_item = store.add_expression("keep me hooked", note="让我着迷")
                due_ex = store.due_expressions(limit=3)
                assert any(e["id"] == ex_item["id"] for e in due_ex)
                assert store.mark_expression_reviewed([ex_item["id"]], hit=True) == 1
                eng_ws = generate_english_writing_session("0.1", due_expressions=due_ex)
                assert eng_ws.get("rewrite_warmup") and eng_ws.get("srs_review_expressions")

                lit_s3 = generate_literature_session("3.1", book={"title": "测试", "genre": "poetry"})
                assert lit_s3.get("genre_scaffold") and lit_s3.get("contrast_prompt")

                gc = GaokaoChineseStore(tmp)
                csnap = gc.snapshot()
                assert len(csnap["modules"]) == 6
                _check_classical()
                cex = gc.generate_exercise("C03", profile=_mock_prof)
                assert cex["source"] == "ai" and gc.submit_exercise("C03", answer=cex["expected_answer"])["is_correct"] is True

                gch = GaokaoChemistryStore(tmp)
                assert len(gch.snapshot()["modules"]) == 12
                ex_bal = gch.generate_exercise(ai_st, "H06", difficulty="standard", profile=_mock_prof)
                assert ex_bal["source"] == "ai"
                ex_bal_q = gch.generate_exercise(ai_st, "H06", difficulty="standard", profile=_mock_prof, keep_current=True)
                snap_ch = gch.snapshot()
                assert snap_ch["selected_module"] == "H06"
                assert snap_ch["current_exercise"]["id"] == ex_bal["id"]
                assert len(snap_ch["exercise_queue"]) == 1 and snap_ch["exercise_queue"][0]["id"] == ex_bal_q["id"]
                assert gch.confirm_exercise("H06", ex_bal["id"])["teacher_confirmed"] is True
                assert gch.next_exercise("H06")["id"] == ex_bal_q["id"]
                assert gch.dispute_exercise("H06")["disputed"] is True
                sub_bal = gch.submit_attempt(ai_st, "H06", ex_bal["id"], ex_bal["answer"])
                assert sub_bal["status"] in ("passed", "evaluated")

                gbio = GaokaoBiologyStore(tmp)
                assert len(gbio.snapshot()["modules"]) == 8
                ex_bio = gbio.generate_exercise(ai_st, "B04", difficulty="standard", profile=_mock_prof)
                assert ex_bio["source"] == "ai"
                ex_bio_q = gbio.generate_exercise(ai_st, "B04", difficulty="standard", profile=_mock_prof, keep_current=True)
                assert len(gbio.snapshot()["exercise_queue"]) == 1
                assert gbio.confirm_exercise("B04", ex_bio["id"])["teacher_confirmed"] is True
                assert gbio.next_exercise("B04")["id"] == ex_bio_q["id"]
                assert gbio.dispute_exercise("B04")["disputed"] is True
                sub_bio = gbio.submit_attempt(ai_st, "B04", ex_bio["id"], ex_bio["answer"])
                assert sub_bio["status"] in ("passed", "evaluated")

                gke = GaokaoEnglishStore(tmp)
                assert len(gke.snapshot()["modules"]) == 6
                # 列表式生成目录复用 ID 时也只重置内容变化的微课状态。
                for _store, _mid, _entry in (
                    (gch, "H06", {"id": "idx_H06_k1", "kind": "knowledge", "title": "旧化学"}),
                    (gbio, "B04", {"id": "bidx_B04_1", "kind": "knowledge", "title": "旧生物"}),
                    (gke, "E01", {"id": "eidx_E01_k1", "kind": "knowledge", "title": "旧英语"}),
                ):
                    _store._state.setdefault("index_items", {})[_mid] = [_entry]
                    _store.start_lesson(_mid, _entry["id"])
                    _store.complete_lesson(_mid, _entry["id"])
                    _store._reset_progress_for_changed_lessons_unlocked(
                        _mid, [_entry], [{**_entry, "title": "新内容"}],
                    )
                    assert _store.course_track_snapshot(_mid)["lessons"][0]["status"] == "todo"
                ex_gke = gke.generate_exercise(ai_st, "E03", difficulty="standard", profile=_mock_prof)
                assert ex_gke["source"] == "ai"
                ex_gke_q = gke.generate_exercise(ai_st, "E03", difficulty="standard", profile=_mock_prof, keep_current=True)
                assert len(gke.snapshot()["exercise_queue"]) == 1
                assert gke.confirm_exercise("E03", ex_gke["id"])["teacher_confirmed"] is True
                assert gke.next_exercise("E03")["id"] == ex_gke_q["id"]
                assert gke.dispute_exercise("E03")["disputed"] is True
                sub_gke = gke.submit_attempt(ai_st, "E03", ex_gke["id"], ex_gke["answer"])
                assert sub_gke["status"] in ("passed", "evaluated")

                # 前端模板：验证教师对话退出按钮与六科沉浸刷题入口均已就位
                for _tok in (
                    "btnExitTeacherToCourse",
                    "openImmersivePractice",
                    "btnEnterPractice",
                    "btnPhysEnterPractice",
                    "btnChnEnterPractice", "chn_generate_classical_list", "chn_select_classical",
                    "btnChemEnterPractice",
                    "btnBioEnterPractice",
                    "btnGkeEnterPractice",
                ):
                    assert _tok in _COURSE_HTML, f"missing UI token: {_tok}"

                # 六科手动调整难度与创新度目标（分模块独立落盘）
                for st_obj, mid in ((om, "M09"), (gp, "P01"), (gc, "C03"), (gch, "H06"), (gbio, "B04"), (gke, "E03")):
                    snap_t = st_obj.set_targets(difficulty=75, novelty=65, module_id=mid)
                    mt_entry = snap_t["module_targets"][mid]
                    assert mt_entry["difficulty_target"] == 75 and mt_entry["novelty_target"] == 65, (mid, mt_entry)
            finally:
                (
                    _om_mod.call_model_text, _gp_mod.call_model_text, _gc_mod.call_model_text,
                    _gch_mod.call_model_text, _gbio_mod.call_model_text, _gke_mod.call_model_text,
                ) = _orig_calls

            # 通用结构化绘图引擎（基础图表 + 精确理科图）
            from course.diagram_renderer import render_diagram
            svg_xy = render_diagram({"type": "xy_plot", "title": "v-t", "x_label": "t", "y_label": "v", "series": [{"name": "A", "points": [[0, 10], [5, 0]]}]})
            svg_fl = render_diagram({"type": "flow_scheme", "title": "合成", "steps": [{"label": "A", "next_top": "Cl2"}, {"label": "B"}]})
            svg_ph = render_diagram({"type": "physics_scene", "title": "斜面磁场", "elements": [{"type": "ground", "y": 170}, {"type": "field_region", "x": 180, "y": 40, "w": 120, "h": 100, "dir": "in", "label": "B"}]})
            svg_bar = render_diagram({"type": "bar_chart", "title": "对照", "bars": [{"label": "对照", "value": 10}, {"label": "处理", "value": 4}]})
            svg_gel = render_diagram({"type": "gel_electrophoresis", "title": "PCR", "band_labels": ["A", "a"], "lanes": [{"name": "1", "bands": [0, 1]}]})
            svg_ped = render_diagram({"type": "pedigree", "title": "系谱", "generations": [[{"id": "I-1", "sex": "M", "affected": False}, {"id": "I-2", "sex": "F", "affected": True}]]})
            assert all("<svg" in s for s in (svg_xy, svg_fl, svg_ph, svg_bar, svg_gel, svg_ped))

            # 精确立体几何：三维坐标投影、自动隐藏线、直角/尺寸标注
            svg_solid = render_diagram({
                "type": "solid_geometry", "title": "长方体 ABCD-A₁B₁C₁D₁",
                "vertices": {"A": [0, 0, 0], "B": [4, 0, 0], "C": [4, 3, 0], "D": [0, 3, 0],
                             "A1": [0, 0, 2], "B1": [4, 0, 2], "C1": [4, 3, 2], "D1": [0, 3, 2]},
                "faces": [["A", "B", "C", "D"], ["A1", "B1", "C1", "D1"],
                          ["A", "B", "B1", "A1"], ["B", "C", "C1", "B1"],
                          ["C", "D", "D1", "C1"], ["D", "A", "A1", "D1"]],
                "right_angles": [["A", "B", "B1"]], "dimensions": [["A", "B", "4"]],
            })
            assert "<svg" in svg_solid and "stroke-dasharray" in svg_solid and "polygon" in svg_solid

            # 化学结构式：自动苯环布局、双键与杂原子
            svg_chem = render_diagram({
                "type": "chemical_structure", "title": "苯甲酸",
                "atoms": [{"id": f"C{i}"} for i in range(1, 7)] + [
                    {"id": "C7", "element": "C"}, {"id": "O1", "element": "O"}, {"id": "O2", "element": "O"}],
                "bonds": ([{"from": f"C{i}", "to": f"C{i % 6 + 1}", "order": 1.5} for i in range(1, 7)] +
                          [{"from": "C1", "to": "C7", "order": 1}, {"from": "C7", "to": "O1", "order": 2},
                           {"from": "C7", "to": "O2", "order": 1}]),
            })
            assert "<svg" in svg_chem and svg_chem.count("<line") >= 8 and "O" in svg_chem

            # 化学实验装置：参数化烧瓶/导管/冷凝管
            svg_lab = render_diagram({
                "type": "lab_apparatus", "title": "蒸馏装置",
                "elements": [{"type": "flask", "x": 125, "y": 52, "kind": "round_bottom", "liquid": 0.4},
                             {"type": "condenser", "x1": 175, "y1": 100, "x2": 370, "y2": 100},
                             {"type": "delivery_tube", "points": [[370, 100], [430, 100], [430, 190]]}],
            })
            assert "<svg" in svg_lab and "flask" not in svg_lab and "condenser" not in svg_lab

            # 物理电路与光学：标准符号、透镜公式、折射角/全反射
            svg_circuit = render_diagram({
                "type": "physics_circuit", "components": [
                    {"id": "E", "type": "battery", "label": "E"},
                    {"id": "R", "type": "resistor", "label": "R"},
                    {"id": "A", "type": "ammeter", "label": "A"},
                    {"id": "S", "type": "switch", "open": True, "label": "S"},
                ],
            })
            svg_lens = render_diagram({"type": "thin_lens", "f": 80, "u": 160, "h": 40, "show_data": True})
            svg_refr = render_diagram({"type": "optics_refraction", "from": [-80, 90], "hit": [0, 0], "n1": 1.5, "n2": 1.0})
            assert all("<svg" in s for s in (svg_circuit, svg_lens, svg_refr))
            assert "<circle" in svg_circuit and "m=" in svg_lens and "n₁" in svg_refr

            # 验证重启后（重新实例化 CourseStore）课程管理启用列表、当前选中课程与后台 triggers 不被重置
            store.set_course_enabled("chemistry", True)
            store.set_active_course("chemistry")
            trg_persist = store.add_trigger(course="chemistry", cue="看到Kp", strategy="先写分压表达式")
            store_reloaded = CourseStore(tmp)
            assert "chemistry" in store_reloaded.enabled_courses()
            assert store_reloaded.snapshot()["active_course"] == "chemistry"
            assert any(t["id"] == trg_persist["id"] for t in store_reloaded.list_triggers("chemistry"))
            store.remove_trigger(trg_persist["id"])
            store.set_course_enabled("chemistry", False)

            # 双轴标尺与基础模式轮转覆盖检查
            from course.gaokao_rubric import format_axis_rubric, format_dedup_hint, pick_next_basic_item
            rubric_txt = format_axis_rubric(75, 65)
            assert "选填压轴" in rubric_txt and "新情境迁移" in rubric_txt
            assert "防重复约束" in format_dedup_hint(["题干A", "题干B"])
            tid1, _, c1, tot1 = pick_next_basic_item([{"id": "a", "title": "A"}, {"id": "b", "title": "B"}], {"a": 1})
            assert tid1 == "b" and c1 == 1 and tot1 == 2

            # 外部题目、对话检索与档案导出（脱敏）检查
            ep = ai_st.add_external_problem(title="导数压轴", content="已知 f(x)=e^x-ax")
            assert ep["title"] == "导数压轴" and len(ai_st.list_external_problems()) == 1
            assert ai_st.remove_external_problem(ep["id"]) is True
            arch = ai_st.export_archive_data(store)
            assert "courses" in arch and "sk-test-123" not in str(arch)

            # 回归检查：LaTeX JSON 修复、基础模式 name 轮转、物理判分、负值柱状图与 SVG 安全过滤、前端 sendAction
            from course.gaokao_rubric import exercise_answer, extract_json_object
            from course.gaokao_physics import _norm_phys_answer
            from course.diagram_renderer import sanitize_svg
            parsed_tex = extract_json_object('{"stem":"求 \\frac{1}{2} + \\theta","expected_answer":"1","solution":"ok"}')
            assert parsed_tex is not None and "frac" in parsed_tex["stem"]
            wrapped_json = (
                'intro {not-json} ```json\n{"stem":"first line'
                + chr(10)
                + 'second line","answer":"42","solution":"ok"}\n``` trailing text'
            )
            parsed_wrapped = extract_json_object(wrapped_json)
            assert parsed_wrapped and parsed_wrapped["stem"] == "first line\nsecond line"
            assert exercise_answer(parsed_wrapped) == "42"
            assert exercise_answer({"expected_answer": "legacy"}) == "legacy"
            tid_n, txt_n, _, _ = pick_next_basic_item([{"id": "k1", "name": "函数单调性"}], {})
            assert tid_n == "k1" and txt_n == "函数单调性"
            assert _norm_phys_answer("A") == "a" and _norm_phys_answer("ma") == "ma" and _norm_phys_answer("10m/s") == "10"
            neg_svg = render_diagram({"type": "bar_chart", "title": "净光合", "bars": [{"label": "暗", "value": -2}, {"label": "光", "value": 5}]})
            assert "<svg" in neg_svg and 'height="-' not in neg_svg
            assert "<animate" not in sanitize_svg('<svg><animate onbegin="alert(1)"/></svg>').lower()
            assert "function sendAction(" in _COURSE_HTML
            assert "btnOepGenExLocal" not in _COURSE_HTML and "btnOepGenIdxLocal" not in _COURSE_HTML
            assert "exercise_id" in _COURSE_HTML and "!ex.teacher_confirmed" in _COURSE_HTML and "isPendingPractice(current)" in _COURSE_HTML
            store.set_active_course("oep")
            out_oep = store.outline_snapshot()
            assert out_oep["course"] == "oep" and len(out_oep["chapters"]) == 1 and out_oep["chapters"][0]["track"] == "study"

            # 回归检查：keep_current=True 不覆盖当前题，待练队列持久化且仅在 practice_next_exercise 时推进
            import course.oep_math as oep_mod
            orig_oep_call = oep_mod.call_model_text
            seq = iter([
                '{"stem":"第一题","expected_answer":"1","solution":"s1"}',
                '{"stem":"第二题","expected_answer":"2","solution":"s2"}',
                '{"stem":"第三题","expected_answer":"3","solution":"s3"}',
            ])
            oep_mod.call_model_text = lambda *_a, **_kw: next(seq)
            try:
                fake_prof = {"api_key": "sk-mock", "model": "mock"}
                ex1 = page.oep_math.generate_exercise("M01", profile=fake_prof, keep_current=True)
                ex2 = page.oep_math.generate_exercise("M01", profile=fake_prof, keep_current=True)
                ex3 = page.oep_math.generate_exercise("M01", profile=fake_prof, keep_current=True)
                snap_q = page.oep_math.snapshot("oep")
                assert snap_q["current_exercise"]["id"] == ex1["id"]
                assert [q["id"] for q in snap_q["exercise_queue"]] == [ex2["id"], ex3["id"]]
                nxt_res = page._handle_web_action({"type": "practice_next_exercise", "subject": "oep", "module_id": "M01"})
                assert nxt_res["ok"] and nxt_res["exercise"]["id"] == ex2["id"]
                snap_q2 = page.oep_math.snapshot("oep")
                assert snap_q2["current_exercise"]["id"] == ex2["id"]
                assert [q["id"] for q in snap_q2["exercise_queue"]] == [ex3["id"]]
                assert snap_q2["current_exercise"].get("teacher_confirmed") is False

                # 验证模型修订排队题时必须覆盖原摘要，不应挤掉另一题或重复计数。
                from course.gaokao_rubric import practice_hint
                with patch.object(page, "_ai_profile", return_value=fake_prof), patch(
                    "course.course_ai.call_model_text",
                    return_value='{"valid":false,"stem":"修订题干","answer":0,"solution":"新解析"}',
                ):
                    fixed = page._verify_exercise(ex3, "oep")
                assert fixed["expected_answer"] == "0" and fixed["stem"] == "修订题干"
                hint = practice_hint(page.oep_math._state, "M01")
                assert "第三题" not in hint and "修订题干" in hint and "新解析" not in hint
                assert page.oep_math.snapshot()["exercise_queue"][0]["stem"] == "修订题干"
                stale = page._handle_web_action({"type": "practice_next_exercise", "subject": "oep",
                                                 "module_id": "M01", "exercise_id": ex1["id"]})
                assert not stale["ok"] and page.oep_math.snapshot()["current_exercise"]["id"] == ex2["id"]

                # 回归检查：教师回复含 [NEXT_READY] 时后端持久化 teacher_confirmed，且不误确认不匹配的 exercise_id
                import time
                orig_ask_teacher = page.ai_store.ask_teacher
                try:
                    page.ai_store.ask_teacher = lambda **_kw: {
                        "exchange": {"id": 999, "reply": "做得对！[NEXT_READY]"},
                        "context": {},
                    }
                    # 不匹配的 exercise_id 不会误确认 ex2
                    ask_mismatch = page._handle_web_action({
                        "type": "ai_teacher_ask",
                        "course": "oep",
                        "unit": "M01",
                        "prompt": "交卷",
                        "exercise_id": "wrong_id",
                    })
                    assert ask_mismatch["ok"] and ask_mismatch.get("job_id")
                    for _ in range(50):
                        st = page._handle_web_action({"type": "ai_teacher_job_status", "job_id": ask_mismatch["job_id"]})
                        if st.get("status") != "running":
                            break
                        time.sleep(0.02)
                    assert st.get("status") == "done" and st.get("teacher_confirmed") is False
                    assert page.oep_math.snapshot("oep")["current_exercise"].get("teacher_confirmed") is False

                    # 匹配 exercise_id 时持久化确认，切到下一题后新题重置为 False
                    ask_ok = page._handle_web_action({
                        "type": "ai_teacher_ask",
                        "course": "oep",
                        "unit": "M01",
                        "prompt": "交卷",
                        "exercise_id": ex2["id"],
                    })
                    assert ask_ok["ok"] and ask_ok.get("job_id")
                    for _ in range(50):
                        st2 = page._handle_web_action({"type": "ai_teacher_job_status", "job_id": ask_ok["job_id"]})
                        if st2.get("status") != "running":
                            break
                        time.sleep(0.02)
                    assert st2.get("status") == "done" and st2.get("teacher_confirmed") is True
                    assert page.oep_math.snapshot("oep")["current_exercise"].get("teacher_confirmed") is True

                    # 旧版本可能暂存已完成题，恢复后不得占用队首或被再次练习。
                    page.oep_math._state["exercise_queue"]["M01"].insert(0, page.oep_math.snapshot()["current_exercise"])
                    assert [q["id"] for q in page.oep_math.snapshot()["exercise_queue"]] == [ex3["id"]]
                    advance = {"type": "practice_next_exercise", "subject": "oep", "module_id": "M01", "exercise_id": ex2["id"]}
                    assert not page._handle_web_action({**advance, "next_id": ex1["id"]})["ok"]
                    nxt_res2 = page._handle_web_action({**advance, "next_id": ex3["id"]})
                    assert nxt_res2["ok"] and nxt_res2["exercise"]["id"] == ex3["id"]
                    assert page.oep_math.snapshot("oep")["current_exercise"].get("teacher_confirmed") is False
                finally:
                    page.ai_store.ask_teacher = orig_ask_teacher
            finally:
                oep_mod.call_model_text = orig_oep_call

            page.hide()
            page.destroy()
        finally:
            pass

    # KaTeX / LaTeX 渲染回归检查（用 Node 执行前端 esc / _prettyTex / renderSimpleMd）
    import shutil
    import subprocess
    node_bin = shutil.which("node")
    if node_bin:
        start_idx = _COURSE_HTML.index("function esc(s)")
        end_idx = _COURSE_HTML.index("function askTeacherWithContext(")
        js_snippet = _COURSE_HTML[start_idx:end_idx]
        # 去掉中间的 let teacherAttachedContext / pausedWorkspace / immersiveMode 也没问题，直接一起执行
        test_js = js_snippet + r"""
const assert = (cond, msg) => { if (!cond) throw new Error('FAIL: ' + msg); };

// 1. 嵌套花括号 \frac & \sqrt（原正则会漏渲染）
let r1 = renderSimpleMd('$\\frac{x^{2}+1}{a_{n}}$ 和 $\\sqrt{x^{2}+y^{2}}$ 以及 $e^{-\\frac{(x-\\mu)^2}{2\\sigma^2}}$');
assert(!r1.includes('\\frac') && !r1.includes('\\sqrt'), 'nested frac/sqrt leaked: ' + r1);
assert(r1.includes('math-frac') && r1.includes('math-sqrt'), 'nested frac/sqrt missing html: ' + r1);

// 2. 无花括号简写
let r2 = renderSimpleMd('$\\frac12 + \\sqrt2 + \\frac\\pi2$');
assert(!r2.includes('\\frac') && !r2.includes('\\sqrt') && r2.includes('π'), 'braceless frac/sqrt failed: ' + r2);

// 3. 公式内含 < > & ' % 等 HTML 特殊字符
let r3 = renderSimpleMd("$a < b \\le c$ 且 $f'(x) > 0$，占比 $50\\%$");
assert(r3.includes('&lt;') && r3.includes('&gt;') && r3.includes('′') && r3.includes('50%'), 'html chars in math failed: ' + r3);

// 4. LaTeX 环境：cases / aligned / pmatrix（含裸环境）
let r4 = renderSimpleMd('$$\\begin{cases} x^2, & x \\ge 0 \\\\ -x, & x < 0 \\end{cases}$$');
assert(r4.includes('math-cases') && r4.includes('math-brace') && !r4.includes('\\begin{cases}'), 'cases env failed: ' + r4);
let r4b = renderSimpleMd('\\begin{aligned} a &= b + c \\\\ &= d \\end{aligned}');
assert(r4b.includes('math-aligned') && !r4b.includes('\\begin{aligned}'), 'bare aligned env failed: ' + r4b);
let r4c = renderSimpleMd('\\[\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\\]');
assert(r4c.includes('math-matrix') && r4c.includes('(') && !r4c.includes('\\begin{pmatrix}'), 'pmatrix env failed: ' + r4c);

// 5. 转义 \$ 与行内代码里的 $ 不劫持公式
let r5 = renderSimpleMd('价格 \\$50，代码 `$not_math$`，公式 $x + 1 = 2$');
assert(r5.includes('$50') && r5.includes('<code') && r5.includes('$not_math$</code>') && r5.includes('math-inline') && !r5.includes('DOLLAR'), 'escaped dollar/code failed: ' + r5);

// 6. 公式首尾空格与跨单行换行
let r6 = renderSimpleMd('$ x = 1 $ 与 \\( a +\nb = c \\)');
assert(r6.includes('math-inline') && !r6.includes('$ x = 1 $') && !r6.includes('\\('), 'spaces/multiline inline math failed: ' + r6);

// 7. 同时上下标
let r7 = renderSimpleMd('$\\sum_{i=1}^{n} a_i^2 + \\int_0^{+\\infty} e^{-x}\\,dx$');
assert(r7.includes('math-subsup') && r7.includes('∑') && r7.includes('∫') && r7.includes('∞'), 'subsup failed: ' + r7);

// 8. 常用 KaTeX 命令
let r8 = renderSimpleMd('$\\boxed{x=1}, \\displaystyle \\lim_{x \\to 0} \\frac{\\sin x}{x} = 1, \\overrightarrow{AB}, \\ce{H2O}, \\because, \\therefore, \\mathbb{R}$');
assert(r8.includes('math-boxed') && r8.includes('lim') && r8.includes('sin') && r8.includes('H<sub>2</sub>O') && r8.includes('∵') && r8.includes('∴') && r8.includes('ℝ'), 'common katex cmds failed: ' + r8);

// 9. XSS 安全：正文与公式内的 <script> 必须被转义
let r9 = renderSimpleMd('<script>alert(1)</script> $\\text{<script>x</script>}$');
assert(!r9.includes('<script>'), 'XSS not escaped: ' + r9);
console.log('JS_MATH_OK');
"""
        proc = subprocess.run([node_bin, "-e", test_js], capture_output=True, text=True, encoding="utf-8", timeout=15)
        assert proc.returncode == 0 and "JS_MATH_OK" in proc.stdout, f"前端公式渲染自检失败: {proc.stdout}\n{proc.stderr}"

        # 失败及重复点击都不能越过待练队列，教师忙碌时不能清空草稿。
        from pages.course_web import JS_CORE, JS_RESUME, JS_IMMERSIVE, JS_LESSON_TRACK, JS_GAOKAO, JS_APP_SHELL
        practice_js = JS_CORE.replace("<script>", "").replace("__TOKEN__", "null") + JS_RESUME + JS_IMMERSIVE + JS_LESSON_TRACK + JS_GAOKAO
        from pages.course_web import JS_LESSON_CHECK
        practice_js += JS_LESSON_CHECK
        practice_js += JS_APP_SHELL[JS_APP_SHELL.index("const _actionInFlight = new Map()"):JS_APP_SHELL.index("function sendAction(")]
        practice_js += r"""
const assert = require('node:assert/strict');
const el = {};
el.imOptions = {open:false};
const focusEvents = [];
const parent = { postMessage(message) { focusEvents.push(message); } };
const window = {innerHeight: 900, addEventListener(){}, removeEventListener(){}};
const document = {
  getElementById: id => el[id] ??= {style:{}, dataset:{}, value:'', querySelector:sel=>sel==='#imOptions'?el.imOptions:null, querySelectorAll:()=>[], addEventListener(){}},
  querySelector:()=>null,
  querySelectorAll:()=>[],
};
async function run() {
  const one = {id:'one', stem:'1', teacher_confirmed:true}, two = {id:'two', stem:'2'};
  state = {oep: {selected_module:'M01', current_exercise:one, exercise_queue:[two]}};
  const area = document.getElementById('mainArea');
  questionPrompts.set('M01', '侧重推理');
  let sent;
  global.fetch = async (_, options) => {
    sent = JSON.parse(options.body);
    return { json: async () => ({ok:true}) };
  };
  await postAction({type:'oep_generate_exercise', module_id:'M01'});
  assert.equal(sent.question_prompt, '侧重推理');
  assert(!questionPrompts.has('M01'));
  one.question_prompt = '<test>';
  assert(promptBadge(one).includes('&lt;test&gt;'));
  assert(questionContext(one).includes('<test>'));
  assert.equal(promptBadge(two), '');
  currentTab = 'classical';
  renderChineseModuleView(area);
  currentTab = 'practice';
  chnMode = 'module';
  state.chinese = {current_exercise:one};
  renderChineseModuleView(area);
  assert(area.innerHTML.includes('id="btnChnSubmitEx" disabled'));
  state.chinese.current_exercise = two;
  renderChineseModuleView(area);
  el.chnAnsInput.value = 'draft';
  el.chnAnsInput.oninput();
  el.chnAnsInput.value = '';
  renderChineseModuleView(area);
  assert.equal(el.chnAnsInput.value, 'draft');
  for (const t of ['today', 'outline', 'archive', 'practice']) {
    currentTab = t;
    renderScienceModuleView(area, 'oep');
    renderPhysicsModuleView(area);
    renderChineseModuleView(area);
    renderChemistryModuleView(area);
    renderBiologyModuleView(area);
    renderGaokaoEnglishModuleView(area);
  }
  currentTab = 'practice';
  // 校验物理提交按钮的 in-flight 锁在 renderMain() 重绘后仍阻止重复提交，并在失败时释放
  {
    const prevState = state.physics;
    const prevPost = postAction;
    const prevFetch = global.fetchState;
    const prevRender = global.renderMain;
    const physEx = { id: 'phys_lock_ex', stem: '受力分析', difficulty: 40, novelty: 30, submitted: false, user_answer: '10', user_process: '' };
    state.physics = { selected_module: 'P03', modules: [{ id: 'P03', name: '牛顿定律', scope: '' }], current_exercise: physEx, stats: {} };
    let physCalls = 0;
    let resolvePhys;
    postAction = payload => {
      if (payload && payload.type === 'phys_submit_exercise') {
        physCalls++;
        return new Promise(res => { resolvePhys = res; });
      }
      return Promise.resolve({ ok: true });
    };
    global.fetchState = async () => {};
    global.renderMain = () => renderPhysicsModuleView(area);
    renderPhysicsModuleView(area);
    el.physAnsInput.value = '10';
    const submitHandler = el.btnPhysSubmitEx.onclick;
    const p1 = submitHandler();
    assert(area.innerHTML.includes('id="btnPhysSubmitEx" disabled'), '物理提交请求在途中重绘后必须保持 disabled');
    await submitHandler();
    assert.equal(physCalls, 1, '物理提交 in-flight 期间不应重复发请求');
    resolvePhys({ ok: false, error: 'mock error' });
    await p1;
    assert(!area.innerHTML.includes('id="btnPhysSubmitEx" disabled'), '物理提交失败后必须释放锁并恢复按钮');
    assert.equal(physStatusMsg, 'mock error');
    state.physics = prevState;
    postAction = prevPost;
    if (prevFetch === undefined) delete global.fetchState; else global.fetchState = prevFetch;
    if (prevRender === undefined) delete global.renderMain; else global.renderMain = prevRender;
    physStatusMsg = '';
  }
  currentTab = 'today';
  renderChemistryModuleView(area);
  renderBiologyModuleView(area);
  renderGaokaoEnglishModuleView(area);
  state.active_course = 'oep';
  currentTab = 'practice';
  global.renderMain = () => renderScienceModuleView(area, 'oep');
  state.oep.exercise_queue = [];
  for (const flag of [one, {submitted:true}, {evaluated_at:'now'}, {status:'passed'}, {status:'evaluated'}, {disputed:true}]) {
    state.oep.current_exercise = {id:'one', stem:'旧题', ...flag};
    renderMain();
    assert(!area.innerHTML.includes('当前待练题目'));
    assert(!area.innerHTML.includes('继续作答'));
    assert(stalePracticeResume(state.oep, {kind:'practice',id:'one'}));
  }
  state.oep.current_exercise = one;
  postAction = async p => { sent = p; return {ok:false,error:'offline'}; };
  await openImmersivePractice('oep','M01',null,true);
  assert.equal(sent.type,'oep_generate_exercise');
  assert.equal(immersiveMode.currentExercise,null);
  assert(!immersiveMode.teacherConfirmed);
  immersiveMode = null;
  state.oep.exercise_queue = [two];
  renderMain();
  assert(area.innerHTML.includes('当前待练题目') && pendingPracticeHead(state.oep) === two);
  await openImmersivePractice('oep','M01',null,true);
  assert.equal(sent.type,'practice_next_exercise');
  assert.equal(sent.next_id,'two');
  assert.equal(immersiveMode,null);
  postAction = async p => p.type === 'practice_next_exercise'
    ? {ok:true, exercise:two, oep:{selected_module:'M01',current_exercise:two, exercise_queue:[]}} : {ok:true};
  await openImmersivePractice('oep','M01',null,true);
  assert.equal(immersiveMode.currentExercise.id,'two');
  immersiveMode = null;
  // 报告页返回已接续的队首，前端不能再取一次或额外出题。
  currentView = 'report';
  state.oep = {selected_module:'M01', current_exercise:one, exercise_queue:[two]};
  const calls = [];
  postAction = async p => {
    calls.push(p.type);
    return {ok:true,session:{id:'session',current_question:{question_id:'two',chapter_id:'M01'}},
      practice:{selected_module:'M01',current_exercise:two,exercise_queue:[]}};
  };
  await openUnifiedTraining({course_id:'oep'});
  assert.equal(immersiveMode.currentExercise.id,'two');
  assert.equal(immersiveMode.trainingSession.id,'session');
  assert.deepEqual(calls,['training_session_start','practice_resume_save']);
  // 转练被拒或断线时保留待确认提示；仅在确认成功后发送一次，不污染后续出题参数。
  {
    const session = immersiveMode, send = _sendImmersiveMessage;
    let sentHints = 0;
    _sendImmersiveMessage = text => { assert.equal(text,'给个提示'); sentHints++; };
    session.trainingDecision = {effective_mode:'test',display_mode_label:'独立检验'};
    assert(_checkUnifiedHintConvert(session,'给个提示',[]));
    for (const failed of [async()=>({ok:false,error:'未记录'}),async()=>{throw Error('offline')}]) {
      postAction = failed;
      await el.btnImConfirmConvert.onclick();
      assert(session.error && session.pendingHintConvert && !session.currentConvertedToPractice);
      assert.equal(sentHints,0);
    }
    postAction = async p => {
      assert.equal(p.type,'training_session_convert_practice');
      assert.equal(p.question_id,'two');
      return {ok:true};
    };
    const confirm = el.btnImConfirmConvert.onclick;
    await Promise.all([confirm(),confirm()]);
    assert.equal(sentHints,1);
    assert(session.currentConvertedToPractice && !session.pendingHintConvert);
    assert.equal(_buildTrainingGenPayload(session).effective_mode,'test');
    _sendImmersiveMessage = send;
    const next = {id:'three',stem:'3',effective_mode:'test'};
    let nextId;
    postAction = async p => {
      if (p.type === 'practice_stage_exercise') return {ok:true,exercise:next,oep:{selected_module:'M01',current_exercise:next,exercise_queue:[]}};
      if (p.type === 'training_session_next') nextId = p.question_id;
      return {ok:true};
    };
    await el.btnImSkipQuestion.onclick();
    assert.equal(nextId,'three');
    assert.equal(session.currentExercise.id,'three');
    assert(!session.currentConvertedToPractice && !session.pendingHintConvert);
    assert(_checkUnifiedHintConvert(session,'给个提示',[]));
    assert.equal(_currentModeBadgeMeta(session).label,'独立检验');
  }
  immersiveMode = null;
  postAction = async p => {
    assert.equal(p.chapter_id,'M02');
    return {ok:true,session:{id:'cross'},practice:{selected_module:'M02'},decision:{chapter_id:'M01'}};
  };
  await openUnifiedTraining({course_id:'oep',scope:'chapter',scope_ids:['M02']});
  assert.equal(immersiveMode.moduleId,'M02');
  immersiveMode = null;
  currentView = 'course';
  // 异议成立后，优先进入队列；无队列时生成的新题直接成为当前题。
  for (const queued of [true,false]) {
    const cur = {id:'a', stem:'A'};
    state.oep = {selected_module:'M01', current_exercise:cur, exercise_queue:queued ? [two] : []};
    let change;
    postAction = async p => {
      if (p.type === 'practice_resume_save') return {ok:true};
      if (p.type === 'oep_dispute_exercise') return {ok:true,oep:{...state.oep,current_exercise:{...cur,disputed:true}}};
      change = p;
      return {ok:true,exercise:two,oep:{selected_module:'M01',current_exercise:two,exercise_queue:[]}};
    };
    await openImmersivePractice('oep','M01',null,true);
    el.btnImDispute.disabled = false;
    await el.btnImDispute.onclick();
    assert.equal(el.immersiveOverlayRoot.innerHTML.includes('btnImNextQuestion'),queued);
    assert(el.immersiveOverlayRoot.innerHTML.includes('id="imOptions"'));
    assert(focusEvents.some(e => e.type === 'course_focus' && e.active));
    el.imChatInput.value = 'old';
    await (queued ? el.btnImNextQuestion : el.btnImNextAI).onclick();
    if (queued) assert.equal(change.next_id,'two');
    else assert.equal(change.keep_current,false);
    assert.equal(immersiveMode.currentExercise.id,'two');
    assert.equal(immersiveMode.draftText,'');
    immersiveMode = null;
  }
  // 正在作答时教师刚确认，仍可在工作台内点击下一题。
  state.oep = {selected_module:'M01',current_exercise:{...one,teacher_confirmed:false},exercise_queue:[two]};
  await openImmersivePractice('oep','M01',null,true);
  const m = immersiveMode;
  m.teacherConfirmed = m.currentExercise.teacher_confirmed = true;
  renderImmersiveOverlay();
  let count=0;
  postAction=async payload=>{
    count++;
    assert.equal(payload.exercise_id, 'one');
    throw Error('offline');
  };
  const click=el.btnImNextQuestion.onclick;
  await Promise.all([click(), click()]);
  assert.equal(count,1);
  assert.equal(m.currentExercise.id,'one');
  assert.equal(m.queue.length,1);
  assert.equal(m.error,'offline');
  postAction=async()=>({ok:true, exercise:two, oep:{current_exercise:two,exercise_queue:[]}});
  await el.btnImNextQuestion.onclick();
  assert.equal(m.currentExercise.id,'two');
  assert.equal(m.queue.length,0);
  assert(!m.teacherConfirmed);
  assert.equal(m.error,'');
  m.busy=true;
  el.imChatInput.value='draft';
  el.btnImSend.onclick();
  assert.equal(el.imChatInput.value,'draft');
  m.busy = false;
  let draftRequest;
  postAction = async payload => { draftRequest = payload; return {ok:true}; };
  el.imChatInput.oninput();
  await flushResume();
  assert.equal(draftRequest.type,'practice_resume_save');
  assert.equal(draftRequest.resume.id,'two');
  assert.equal(draftRequest.resume.number,2);
  assert.equal(draftRequest.resume.draft,'draft');
  global.FileReader = class {
    readAsDataURL(file) { this.result = file.src; queueMicrotask(() => this.onloadend()); }
  };
  const file = src => ({src, type:'image/png', size:20});
  el.imImgFile.files = [file('A'), file('B')];
  el.imImgFile.onchange();
  await new Promise(resolve => setImmediate(resolve));
  el.imChatInput.onpaste({clipboardData:{items:['C','D'].map(src => ({
    type:'image/png', getAsFile:()=>file(src)
  }))}, preventDefault(){}});
  await new Promise(resolve => setImmediate(resolve));
  for (const image of ['E','F']) {
    postAction = async()=>({ok:true,image});
    await el.btnImCamShot.onclick();
    await el.btnImCamUse.onclick();
  }
  assert.deepEqual(m.pendingImages,['A','B','C','D','E','F']);
  postAction = async payload => { sent = payload; return {ok:false,error:'重试'}; };
  el.imChatInput.value = '';
  el.btnImSend.onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(sent.image,['A','B','C','D','E','F']);
  assert.deepEqual(m.pendingImages,sent.image);
  // 题目与作答完整性：普通入口的生成设置、选择题上下文、混合图片及发送失败恢复。
  m.trainingMode = 'practice';
  m.trainingQuestionType = 'extended';
  assert.equal(_buildTrainingGenPayload(m).effective_mode, 'practice');
  assert.equal(_buildTrainingGenPayload(m).question_type, 'extended');
  m.currentExercise = {...two, effective_mode:'test', solution:'隐藏解析', question_type:'choice',
    options:[{label:'A',text:'选项甲'},{label:'B',text:'选项乙'}]};
  renderImmersiveOverlay();
  assert(!el.immersiveOverlayRoot.innerHTML.includes('隐藏解析'));
  assert(el.immersiveOverlayRoot.innerHTML.includes('id="imQuestionResizer"'));
  const ref = {sha256:'原图一'}, raw = 'data:image/png;base64,AAAA';
  m.pendingImages = ['/media/thumb',raw];
  m.pendingImageRefs = [ref,null];
  postAction = async p => {
    if (p.type !== 'ai_teacher_ask') return {ok:true};
    sent = p;
    return {ok:false,error:'模拟发送失败'};
  };
  el.imChatInput.value = '答案A';
  el.btnImSend.onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(sent.image, []);
  assert.deepEqual(sent.image_refs, [ref,{data_url:raw}]);
  assert(sent.prompt.includes('A. 选项甲\nB. 选项乙') && !sent.prompt.includes('隐藏解析'));
  assert.deepEqual(m.pendingImageRefs, [ref,null]);
  assert.equal(el.imChatInput.value, '答案A');
  m.trainingSession = {id:'newSession'};
  m.pendingImages = []; m.pendingImageRefs = [];
  el.imChatInput.value = '请问下一步？';
  el.btnImSend.onclick();
  assert(m.pendingHintConvert);
  el.btnImCancelConvert.onclick();
  assert.equal(el.imChatInput.value, '请问下一步？');
  m._spanStartMs = Date.now();
  const before = m.messages.length;
  el.imChatInput.value = '纯文本作答';
  el.btnImSend.onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(el.imChatInput.value, '纯文本作答');
  assert(m._spanStartMs && m.messages.length === before);
  await flushResume();
  m.currentExercise = null; sent = null;
  renderImmersiveOverlay();
  el.btnImSend.onclick();
  _sendImmersiveMessage('无题作答', []);
  assert.equal(sent, null);
  immersiveMode = null;
  document.querySelector = () => area;
  el.immersiveOverlayRoot.setAttribute = () => {};
  el.imChatInput.focus = () => {};
  el.imChatInput.value = '';
  state.oep.current_exercise = {stem:'普通练习',solution:'泄漏解析'};
  openLessonCheck('oep','M01',{id:'x',title:'课时',mastery:{rev:2,feedback:'历史反馈',
    history:[{mode:'test'}],active:{mode:'test',stem:'检验题干',hints:[]}}});
  const html = el.immersiveOverlayRoot.innerHTML;
  assert(html.includes('immersive-stack') && html.includes('检验题干') && html.includes('提交作答'));
  assert(!/泄漏解析|历史反馈|普通练习|data-im-quick|btnImNextAI|data-check="hint"/.test(html));
  postAction = async payload => { sent = payload; return {ok:false,error:'重试'}; };
  immersiveMode.pendingImages = ['G','H'];
  el.imChatInput.value = '作答';
  el.btnImSend.onclick();
  await Promise.resolve();
  assert.equal(sent.type,'lesson_check');
  assert.equal(sent.action,'submit');
  assert.equal(sent.rev,2);
  assert.deepEqual(sent.image_data_url,['G','H']);
  assert.equal(el.imChatInput.value,'作答');
  console.log('PRACTICE_UI_OK');
}
run().catch(e=>{console.error(e);process.exitCode=1});
"""
        proc = subprocess.run([node_bin, "-"], input=practice_js, capture_output=True, text=True, encoding="utf-8", timeout=15)
        assert proc.returncode == 0 and "PRACTICE_UI_OK" in proc.stdout, proc.stderr
        _check_practice_layout(node_bin)

        # 循环换谱仍评上一遍，模型失败可重试；切换练习后旧回包不写入当前界面。
        from pages.course_web import JS_MUSIC_PERF
        review_js = JS_CORE.replace("<script>", "").replace("__TOKEN__", "null") + JS_MUSIC_PERF + r"""
const assert = require('node:assert/strict');
const ex = {notes:[{midi:60,beat:0,dur:1}], auto_generated:true};
const events = [{type:'on',midi:60,ts_ms:123}];
workspace = {recording:true, exercises:[ex], exIdx:0, recordedEvents:events, recordingBpm:48,
             takeResults:{}, loopPractice:true};
function renderMain() {}
initPerfFollower = () => {};
let calls = 0, resolve;
async function postAction(body) {
  if (body.type === 'grade_performance_take') return {ok:true,result:{score:80}};
  if (body.type === 'new_sight_reading') return {ok:true,exercise:{notes:[]}};
  assert.equal(body.type, 'ai_performance_review');
  assert.equal(body.exercise.notes, ex.notes);
  assert.equal(body.exercise.practice_bpm, 48);
  calls++;
  return new Promise(r => resolve = r);
}
(async () => {
  assert.equal(reviewTake(ex, []), null);
  await stopAndGradePerf();
  assert.notEqual(currentPerfEx(),ex);
  const take = performanceReviews.get(workspace.lastResult);
  assert(!JSON.stringify(workspace.takeResults).includes('ts_ms'));
  const button = {}, box = {querySelector:()=>button}, area = {querySelector:()=>box};
  bindPerformanceReview(area, take);
  assert.equal(calls, 0);
  const click = button.onclick, first = click();
  await click(); assert.equal(calls, 1);
  resolve({ok:false,error:'失败'}); await first;
  assert(box.innerHTML.includes('失败'));
  const second = button.onclick();
  area.querySelector = () => null;
  resolve({ok:true,review:'<test>'}); await second;
  assert(!box.innerHTML.includes('test'));
  bindPerformanceReview({querySelector:()=>box}, take);
  assert(box.innerHTML.includes('&lt;test&gt;'));
  assert.equal(calls, 2);
  console.log('REVIEW_UI_OK');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        proc = subprocess.run([node_bin, "-"], input=review_js, capture_output=True, text=True, encoding="utf-8", timeout=15)
        assert proc.returncode == 0 and "REVIEW_UI_OK" in proc.stdout, proc.stderr

        # 完整 <script> JS 语法检查
        # 图表控件和课程主脚本分开加载，检查时仅拼接脚本正文。
        scripts = _COURSE_HTML.split("<script>")[1:]
        assert scripts and all("</script>" in script for script in scripts)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
            tf.write("\n".join(script.split("</script>", 1)[0] for script in scripts))
            js_tmp = tf.name
        try:
            chk_js = subprocess.run([node_bin, "--check", js_tmp], capture_output=True, text=True, encoding="utf-8", timeout=15)
            assert chk_js.returncode == 0, f"course_web JS 语法错误: {chk_js.stderr}"
        finally:
            os.remove(js_tmp)

    # 10. 架构与规则回归：Chinglish 误报/漏报、文学局部对齐锚点、评分线解耦、统一持久化与策略注册、前端拆包
    # 10a. Chinglish 误报抑制与漏报补齐
    for benign in (
        "There have been many changes over the past decade.",
        "There has to be a better way to handle this.",
        "Because it rained heavily, we got so wet on the way home.",
        "Since 2020, so many people have worked remotely.",
        "She is married with two children and lives nearby.",
        "Although she had nothing but a notebook, she kept writing.",
        "Please keep in contact with me during the trip.",
        "Click the logo to go to home page.",
    ):
        assert detect_chinglish(benign) == [], f"Chinglish 误报: {benign} -> {detect_chinglish(benign)}"

    for bad_sent in (
        "He suggested me to take the train.",
        "This book is belong to our library.",
        "We gathered many informations yesterday.",
        "This draft is more better than the old one.",
        "Please pay attention on the details.",
        "Could you repeat again what you said?",
        "Remember to eat medicine after dinner.",
        "Do not play computer all night.",
        "Let us go to home before dark.",
        "We bought fruits such as apples, pears, etc.",
        "According to his opinion, the plan works.",
    ):
        assert len(detect_chinglish(bad_sent)) >= 1, f"Chinglish 漏报: {bad_sent}"

    # 10b. 文学锚点校验：错别字容错 / 省略号分段 / 拒绝拼接与改写
    anch_excerpt = (
        "长江边的清晨总是先被轮渡的汽笛唤醒。码头的石阶被江水舔得发亮，"
        "挑着扁担的菜农蹲在石墩旁抽烟，并不急着吆喝。他只是抬头望了一眼雾气里的对岸，"
        "把竹筐往肩上挪了半寸，仿佛这一天的重量早就称量过了。"
    )
    typo_quote = "他抬头望了眼雾气里的队岸"  # 含漏字与错别字（原 bigram 重合度 < 0.55，局部编辑距离应通过）
    res_typo = check_hard_anchors(anch_excerpt, [typo_quote], [{"prompt": "Q", "answer": "这段白描细节非常克制。"}], "克制的白描比抒情更有力量，也让人思考日常承重。" * 2)
    assert res_typo["anchored_count"] == 1 and res_typo["quote_diagnostics"][0]["status"] == "typo_tolerant", res_typo

    ellip_quote = "轮渡的汽笛唤醒……雾气里的对岸"
    res_ellip = check_hard_anchors(anch_excerpt, [ellip_quote], [{"prompt": "Q", "answer": "这段白描细节非常克制。"}], "克制的白描比抒情更有力量，也让人思考日常承重。" * 2)
    assert res_ellip["anchored_count"] == 1, res_ellip

    splice_quote = "轮渡的汽笛唤醒了雾气里的对岸"  # 无省略号跨句拼接
    res_splice = check_hard_anchors(anch_excerpt, [splice_quote], [{"prompt": "Q", "answer": "这段白描细节非常克制。"}], "克制的白描比抒情更有力量，也让人思考日常承重。" * 2)
    assert res_splice["anchored_count"] == 0, res_splice

    para_quote = "他抬头看了眼雾中的对岸，将竹筐在肩上移了一点"  # 改写式引用
    res_para = check_hard_anchors(anch_excerpt, [para_quote], [{"prompt": "Q", "answer": "这段白描细节非常克制。"}], "克制的白描比抒情更有力量，也让人思考日常承重。" * 2)
    assert res_para["anchored_count"] == 0 and res_para["quote_diagnostics"][0]["status"] == "paraphrase_suspected", res_para

    # 10c. 评分线常量解耦与分学科阈值
    import inspect
    import course.english_grader as _eg_mod
    assert "music_grader" not in inspect.getsource(_eg_mod), "english_grader 不应再依赖 music_grader"

    from course import CourseDescriptor, classify_grade, get_course_registry, get_grade_thresholds
    reg_thr = get_course_registry()
    reg_thr.register(
        CourseDescriptor(
            id="custom_thresh",
            name="自定义阈值测试",
            short_label="CST",
            category="custom",
            pass_line=60.0,
            excellence_line=85.0,
        )
    )
    try:
        assert get_grade_thresholds("custom_thresh") == (60.0, 85.0)
        assert classify_grade(65.0, course="custom_thresh") == "pass"
        assert classify_grade(86.0, course="custom_thresh") == "excellent"
        assert classify_grade(59.0, course="custom_thresh") == "fail"
    finally:
        reg_thr.unregister("custom_thresh")

    # 10d. 统一持久化与旧版独立 JSON 迁移
    import json as _json
    from course import (
        GaokaoBiologyStore,
        GaokaoChemistryStore,
        GaokaoChineseStore,
        GaokaoEnglishStore,
        GaokaoPhysicsStore,
        OEPMathStore,
    )
    with tempfile.TemporaryDirectory() as mig_tmp:
        cdir = os.path.join(mig_tmp, "course")
        os.makedirs(cdir, exist_ok=True)
        with open(os.path.join(cdir, "gaokao_physics_state.json"), "w", encoding="utf-8") as fh:
            _json.dump({"selected_module": "P05", "memorized_ids": ["LEGACY_1"]}, fh, ensure_ascii=False)

        fresh_store = CourseStore(mig_tmp)
        gp_mig = GaokaoPhysicsStore(mig_tmp, course_store=fresh_store)
        assert gp_mig.snapshot()["selected_module"] == "P05"
        assert "LEGACY_1" in gp_mig.snapshot()["memorized_ids"]

        om_u = OEPMathStore(mig_tmp, course_store=fresh_store)
        om_u.set_enabled(True)
        gc_u = GaokaoChineseStore(mig_tmp, course_store=fresh_store)
        gc_u.set_module("C02")
        gch_u = GaokaoChemistryStore(mig_tmp, course_store=fresh_store)
        gch_u.set_active_module("H02")
        gbio_u = GaokaoBiologyStore(mig_tmp, course_store=fresh_store)
        gbio_u.set_active_module("B02")
        gke_u = GaokaoEnglishStore(mig_tmp, course_store=fresh_store)
        gke_u.set_active_module("E02")

        for legacy_name in (
            "oep_math_state.json",
            "gaokao_chinese_state.json",
            "gaokao_chemistry_state.json",
            "gaokao_biology_state.json",
            "gaokao_english_state.json",
        ):
            assert not os.path.exists(os.path.join(cdir, legacy_name)), f"不应再创建独立状态文件: {legacy_name}"

        reloaded_unified = CourseStore(mig_tmp)
        gp_re = GaokaoPhysicsStore(mig_tmp, course_store=reloaded_unified)
        assert gp_re.snapshot()["selected_module"] == "P05"
        assert "LEGACY_1" in gp_re.snapshot()["memorized_ids"]
        assert OEPMathStore(mig_tmp, course_store=reloaded_unified).is_enabled() is True
        assert GaokaoChineseStore(mig_tmp, course_store=reloaded_unified).snapshot()["selected_module"] == "C02"

    # 10e. 可扩展 record_session 策略注册
    from course import CourseSessionSpec, register_course_session_spec
    from course.course_store import _COURSE_SESSION_SPECS
    hook_calls = []
    register_course_session_spec(
        CourseSessionSpec(
            course_id="custom_spec_test",
            valid_tracks=("lab",),
            default_track="lab",
            strict_track=True,
            meta_sanitizer=lambda m, _s: {"topic": str(m.get("topic") or "").upper()},
            after_record=lambda _cobj, ses, _ts: hook_calls.append(ses["meta"]["topic"]),
            track_labels={"lab": "实验训练"},
        ),
        overwrite=True,
    )
    reg_thr.register(
        CourseDescriptor(
            id="custom_spec_test",
            name="实验测试课",
            short_label="LAB",
            category="custom",
            supports_tracks=("lab",),
        ),
        overwrite=True,
    )
    try:
        with tempfile.TemporaryDirectory() as spec_tmp:
            st_spec = CourseStore(spec_tmp)
            ses_sp = st_spec.record_session("lab", "0.1", 88.0, "pass", course="custom_spec_test", meta={"topic": "titration"})
            assert ses_sp["meta"]["topic"] == "TITRATION" and hook_calls == ["TITRATION"]
            rep_sp = st_spec.build_daily_report(course="custom_spec_test")
            assert rep_sp is not None and "实验训练(0.1)" in rep_sp["summary_text"]
    finally:
        _COURSE_SESSION_SPECS.pop("custom_spec_test", None)
        reg_thr.unregister("custom_spec_test")

    # 10f. pages/course_web 包拆分检查
    import pages.course_web as _cw_pkg
    pkg_dir = os.path.dirname(_cw_pkg.__file__)
    assert os.path.isdir(pkg_dir)
    for fn in os.listdir(pkg_dir):
        if fn.endswith(".py"):
            with open(os.path.join(pkg_dir, fn), encoding="utf-8") as fh:
                assert len(fh.readlines()) < 2200, f"子模块过大: {fn}"

    # 10g. P0 修复回归验证（英语 AI 签名、JSON 叠加修复、物理单位与主观题 verdict、SVG 白名单与系谱连线、音乐弱起/拍号/LCS/视奏、文学体裁、英语双轨晋级、CourseAIStore 单例与别名）
    from course.course_ai import get_course_ai_store
    from course.diagram_renderer import render_diagram as _rd_p0, sanitize_svg as _san_p0
    from course.gaokao_physics import _norm_phys_answer as _npa_p0
    from course.gaokao_rubric import extract_json_object as _ejo_p0, parse_eval_verdict as _pev_p0
    from course.music_grader import _beats_per_measure as _bpm_p0

    # 1) 英语写作 AI 批改与范文兼容 ai_assist.chat_messages(profile, system, messages, ...) -> str
    def _mock_ai_assist_chat(prof, system, messages, **_kw):
        assert isinstance(system, str) and isinstance(messages, list)
        if "breakdown" in system:
            return '{"breakdown":{"accuracy":22,"naturalness":22,"precision":22,"coherence":22},"chinglish_notes":[],"highlights":["ok"],"weaknesses":[],"feedback":"good"}'
        return '{"natural":"Clear natural version.","advanced":"Polished advanced version.","key_upgrades":["u1"],"rewrite_tips":["t1"]}'

    _eng_p0_payload = {
        "unit": "0.1",
        "stage": 0,
        "scenario_zh": "日常邮件",
        "prompt_en": "Write a short reply.",
        "min_words": 20,
        "required_points": ["confirm time"],
        "draft": "Thank you for the invitation. I would be happy to join the meeting tomorrow afternoon at three and share my draft notes with everyone.",
    }
    _eng_p0_res = grade_english_writing_with_ai({"provider": "test"}, _eng_p0_payload, chat_fn=_mock_ai_assist_chat)
    assert _eng_p0_res["evaluator"] == "ai" and _eng_p0_res["score"] >= 80
    _eng_p0_ex, _eng_p0_src = generate_english_exemplar_with_ai({"provider": "test"}, _eng_p0_payload, _eng_p0_res, chat_fn=_mock_ai_assist_chat)
    assert _eng_p0_src == "ai" and _eng_p0_ex["natural"] == "Clear natural version."

    # 2) extract_json_object 叠加修复 LaTeX 反斜杠 + 字符串裸换行 + 嵌套 options 控制字符
    _both_json = '{"stem":"求 \\Delta H 与 \\frac{1}{2}","options":[{"label":"A","text":"\\frac{1}{3}"}],"answer":"A","solution":"第一行\n第二行 \\theta"}'
    _parsed_both = _ejo_p0(_both_json)
    assert _parsed_both and "\\frac{1}{2}" in _parsed_both["stem"] and "\n" in _parsed_both["solution"]
    assert _parsed_both["options"][0]["text"] == "\\frac{1}{3}"

    # 3) parse_eval_verdict & 物理单位清洗
    assert _pev_p0("**结论：** PASS\n分析清晰。")[0] is True
    assert _pev_p0("【结论】NEEDS_WORK\n缺少边界讨论。")[0] is False
    assert _pev_p0("**PASS**\n解答正确。")[0] is True
    assert _pev_p0("**NEEDS_WORK**\n缺少边界讨论。")[0] is False
    assert _pev_p0("`PASS`\n无误。")[0] is True
    assert _pev_p0('{"passed": true, "feedback": "完全等价"}') == (True, "完全等价")
    assert _npa_p0("10m/s²") == "10" and _npa_p0("5cm") == "5" and _npa_p0("10km") == "10" and _npa_p0("50Hz") == "50"

    # 4) SVG XML 白名单阻断 XSS 绕过 & 系谱图含婚配/亲子连线
    assert "onload" not in _san_p0('<svg/onload="alert(1)"><rect width="10" height="10"/></svg>').lower()
    assert "<script" not in _san_p0('<svg><scr<script></script>ipt>alert(1)</script></svg>').lower()
    assert "<style" not in _san_p0('<svg><style>@import url(http://evil.test)</style><rect width="10" height="10"/></svg>').lower()
    assert "<image" not in _san_p0('<svg><image href="http://evil.test/x.png"/></svg>').lower()
    _ped_svg = _rd_p0({
        "type": "pedigree",
        "title": "系谱",
        "generations": [
            [{"id": "I-1", "sex": "M", "affected": False}, {"id": "I-2", "sex": "F", "affected": False}],
            [{"id": "II-1", "sex": "F", "affected": True, "parents": ["I-1", "I-2"]}],
        ],
    })
    assert "<line" in _ped_svg

    # 5) 音乐弱起小节、复拍子小节拍数、旋律 LCS、视奏 80% 速度
    _br_ex = load_repertoire_exercise("brahms-wiegenlied", start_measure=1, num_measures=4)
    assert _br_ex is not None and len(_br_ex["notes"]) >= 3
    assert _br_ex["notes"][0]["beat"] == 5.5  # 首小节 len="1/8" 弱起（0.5 拍），不再误按整小节 3 拍累加
    assert _bpm_p0("6/8") == 3.0 and _bpm_p0("2/2") == 4.0
    assert grade_melody_playback([60, 62, 64, 65], [62, 64, 65])["matched"] == 3
    _sr_80_notes = [{"midi": 60 + i, "beat": float(i), "dur": 1.0} for i in range(6)]
    _sr_80_ev = _synth_events(_sr_80_notes, bpm=48.0)  # 80% of 60 BPM
    assert grade_performance_take(_sr_80_notes, _sr_80_ev, target_bpm=60.0, kind="sight_reading")["grade"] == "pass"

    # 6) 文学体裁脚手架对齐 & 英语双轨考核不可单轨跳级
    _lit_doc = generate_literature_session("0.1", book={"title": "城记", "genre": "documentary"})
    _lit_free = generate_literature_session("0.1", book={"title": "随笔", "genre": "free"})
    assert _lit_doc["genre_scaffold"] != _lit_free["genre_scaffold"]
    with tempfile.TemporaryDirectory() as _p0_tmp:
        _st_p0 = CourseStore(_p0_tmp)
        _st_p0.record_session("drill", "0.exam", 88.0, "pass", mode="exam", course="english")
        assert _st_p0.english_snapshot()["stage"] == 0
        _st_p0.record_session("writing", "0.exam", 86.0, "pass", mode="exam", course="english")
        assert _st_p0.english_snapshot()["stage"] == 1

        # 7) CourseAIStore 单例与 math -> oep 别名映射
        _ai1 = get_course_ai_store(_p0_tmp)
        _ai2 = get_course_ai_store(_p0_tmp)
        assert _ai1 is _ai2
        _ai1.save_teacher_style("", preset="family_tutor")
        _ai2.add_teacher_notes([{"course": "math", "message": "圆锥曲线联立先算判别式。", "visibility": "shareable"}])
        assert any("圆锥曲线" in n["message"] for n in _ai1.get_teacher_notes(course="oep"))
        # 旧版别名键（math）中的学科风格/摘要/对话也要能被规范学科 id 查到。
        with _ai1._lock:
            _ai1._state["teacher_style"].setdefault("by_course", {})["math"] = "别名风格：先列式再化简。"
            _ai1._state["context"].setdefault("by_course", {})["math"] = {
                "summary": "旧别名摘要", "summary_through_id": 7, "summary_updated_at": "",
            }
            _ai1._state["context"]["exchanges"].append({
                "id": 9001, "course": "math", "unit": "M01",
                "prompt": "别名对话 prompting", "reply": "别名回复 math-only",
            })
        assert "别名风格" in _ai1.get_teacher_style("oep")["effective"]
        assert _ai1.context_snapshot("oep")["summary"] == "旧别名摘要"
        assert _ai1.search_exchanges(course="oep", query="prompting")

    # 10h. 2/3/4 包回归验证（防损 .bak 恢复、DPAPI 密钥与外图落盘、跨天日报/硬门槛修订、devsync 同步、安卓资源漂移、高考错题本/画像、乐理和弦/弱项、/api/meta 与前端标记）
    from course.export_android_resources import verify_android_resources
    from course.music_stage0 import _weak_to_drill as _wtd
    from course.storage import atomic_write_json as _awj, read_json as _rj
    from datetime import datetime as _dt, timedelta as _td

    # 1) 损坏主 JSON 隔离并从 .bak 自动恢复
    with tempfile.TemporaryDirectory() as _bak_tmp:
        _jp = os.path.join(_bak_tmp, "state.json")
        _awj(_jp, {"v": 1})
        _awj(_jp, {"v": 2})  # 生成 state.json.bak = {"v": 1}
        with open(_jp, "w", encoding="utf-8") as _fh:
            _fh.write("{corrupt")
        _rec = _rj(_jp)
        assert _rec == {"v": 1}
        assert any(fn.startswith("state.json.corrupt.") for fn in os.listdir(_bak_tmp))

    # 2) CourseAIStore DPAPI 加密本地 Key + 外部题图片拆到 ext_images/
    with tempfile.TemporaryDirectory() as _sec_tmp:
        _ais = CourseAIStore(_sec_tmp)
        _ais.save_profile(label="T", protocol="openai", base_url="https://api.example.com/v1", model="m1", api_key="sk-secret-xyz-999")
        _png1x1 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        _ep = _ais.add_external_problem(title="图题", content="求值", image=_png1x1)
        _raw_disk = open(_ais.path, encoding="utf-8").read()
        if sys.platform == "win32":
            assert "sk-secret-xyz-999" not in _raw_disk
        assert "iVBORw0KGgo" not in _raw_disk
        assert os.path.isdir(os.path.join(_sec_tmp, "course", "ext_images"))
        _ais_re = CourseAIStore(_sec_tmp)
        assert _ais_re.resolve_role_profile("teacher")["api_key"] == "sk-secret-xyz-999"
        _ep_re = _ais_re.get_external_problem(_ep["id"])
        assert _ep_re and _ep_re["image"].startswith("data:image/png;base64,")

    # 3) 跨零点昨日未提交兜底 + 同单元重做通过解除硬门槛连坐 + 归档瘦身
    with tempfile.TemporaryDirectory() as _rep_tmp:
        _rs = CourseStore(_rep_tmp)
        _yday = (_dt.now() - _td(days=1)).strftime("%Y-%m-%d")
        _rs.record_session("theory", "0.1", 50.0, "fail", hard_gate_failed=["核心错题过多"], day=_yday)
        _rs.record_session("theory", "0.1", 92.0, "excellent", day=_yday)
        _rep_y = _rs.build_daily_report()
        assert _rep_y is not None and _rep_y["date"] == _yday and _rep_y["hard_gate_failed"] == []
        _sub_y = _rs.submit_daily_report(persona="Claudia")
        assert _sub_y is not None

    # 3b) 硬门槛豁免必须按时间顺序：先过后败不能豁免，先败后过才豁免
    with tempfile.TemporaryDirectory() as _rep_tmp2:
        _rs2 = CourseStore(_rep_tmp2)
        _d = "2026-12-04"
        _rs2.record_session("theory", "0.1", 95.0, "excellent", day=_d)
        _rs2.record_session("theory", "0.1", 40.0, "fail", hard_gate_failed=["红线"], day=_d)
        _rep2 = _rs2.build_daily_report(day=_d)
        assert _rep2 is not None and "红线" in _rep2["hard_gate_failed"] and _rep2["overall_grade"] != "pass"
    with tempfile.TemporaryDirectory() as _rep_tmp3:
        _rs3 = CourseStore(_rep_tmp3)
        _rs3.record_session("theory", "0.1", 40.0, "fail", hard_gate_failed=["红线"], day=_d)
        _rs3.record_session("theory", "0.1", 95.0, "excellent", day=_d)
        _rep3 = _rs3.build_daily_report(day=_d)
        assert _rep3 is not None and _rep3["hard_gate_failed"] == []

    # 4) 双端 devsync "course" 文档单调合并
    with tempfile.TemporaryDirectory() as _sync_a, tempfile.TemporaryDirectory() as _sync_b:
        _sa = CourseStore(_sync_a)
        _sb = CourseStore(_sync_b)
        _sa.record_session("theory", "0.1", 88.0, "pass", day="2026-12-03")
        _sa.record_session("performance", "0.exam", 90.0, "excellent", mode="exam", day="2026-12-03")
        _sa.set_course_enabled("chemistry", True)
        _doc_a = _sa.sync_doc()
        assert _sb.apply_sync_doc(_doc_a) is True
        assert _sb.snapshot()["stage"] == 1 and "1.1" in _sb.snapshot()["tracks"]["theory"]["unlocked_units"]
        assert "chemistry" in _sb.enabled_courses()

    # 4b) 错题本合并：sub_tags / image_hashes 必须保序并集，新旧两侧都不能被覆盖丢掉
    from course.course_sync import merge_wrong_book as _mwb
    for _later in ("local", "remote"):
        _old = "2026-01-01T00:00:00Z"
        _new = "2026-01-03T00:00:00Z"
        if _later == "local":
            _loc = [{"id": "w1", "exercise_id": "w1", "updated_at": _new, "sub_tags": ["A", "B"], "image_hashes": ["h1", "h2"]}]
            _rem = [{"id": "w1", "exercise_id": "w1", "updated_at": _old, "sub_tags": ["B", "C"], "image_hashes": ["h2", "h3"]}]
            _want_tags, _want_hashes = ["A", "B", "C"], ["h1", "h2", "h3"]
        else:
            _loc = [{"id": "w1", "exercise_id": "w1", "updated_at": _old, "sub_tags": ["A", "C"], "image_hashes": ["h2", "h1"]}]
            _rem = [{"id": "w1", "exercise_id": "w1", "updated_at": _new, "sub_tags": ["A", "B"], "image_hashes": ["h1", "h3"]}]
            _want_tags, _want_hashes = ["A", "B", "C"], ["h1", "h3", "h2"]
        _mw, _ch = _mwb(_loc, _rem)
        assert _ch and _mw[0]["sub_tags"] == _want_tags, _mw[0]
        assert _mw[0]["image_hashes"] == _want_hashes, _mw[0]
    _mw2, _ = _mwb(
        [{"id": "w2", "sub_tags": ["t%d" % i for i in range(16)], "image_hashes": ["h%d" % i for i in range(64)]}],
        [{"id": "w2", "updated_at": "2026-01-02T00:00:00Z", "sub_tags": ["newtag"], "image_hashes": ["newhash"]}],
    )
    assert len(_mw2[0]["sub_tags"]) == 16 and "newtag" in _mw2[0]["sub_tags"]
    assert len(_mw2[0]["image_hashes"]) == 64 and "newhash" in _mw2[0]["image_hashes"]

    # 5) 安卓课程资源零漂移自检
    _drift = verify_android_resources()
    assert not _drift, f"Android 课程资源漂移: {_drift}"

    # 6) 高考错题本 SRS + learner_summary_text + 弱项 3 次答对自动毕业 + 音乐弱项多题型支持
    with tempfile.TemporaryDirectory() as _gk_tmp:
        _cs_gk = CourseStore(_gk_tmp)
        _bio = GaokaoBiologyStore(_gk_tmp, course_store=_cs_gk)
        _bio._state["exercises"]["B04"] = [{
            "id": "bio_ex1", "module_id": "B04", "stem": "遗传系谱判断", "answer": "A", "expected_answer": "A",
            "solution": "解析", "status": "pending", "question_type": "fill_blank",
        }]
        _bio.submit_attempt(None, "B04", "bio_ex1", "B")
        _bsnap = _bio.snapshot()
        assert _bsnap["stats"]["wrong_book_count"] == 1 and _bsnap["modules"][3]["done_count"] == 0
        assert _bsnap["wrong_book"][0]["exercise_id"] == "bio_ex1"
        assert _bio.resolve_wrong_item("bio_ex1") is True
        assert _bio.snapshot()["stats"]["wrong_book_count"] == 0
        assert "B04" in _bio.learner_summary_text()
        _wk = _cs_gk.record_weak_item("theory", "0.1", "rhythm_tap", "打拍子", {"beats": [0.0, 1.0], "bpm": 60})
        assert _wtd(_wk, 0) is not None
        for _ in range(3):
            _cs_gk.mark_weak_item_reviewed(_wk["id"], hit=True, course="music")
        assert not any(x["id"] == _wk["id"] for x in _cs_gk.snapshot()["weak_items"])

    # 7) pages/course_page 包拆分 + /api/meta 与轻量 /api/state + 前端总览/主题标记
    import json as _json_p
    assert "ensureStaticMeta" in _COURSE_HTML and "data-enable-course" in _COURSE_HTML
    with tempfile.TemporaryDirectory() as _pg_tmp:
        _root_pg = None
        try:
            _pg = CoursePage(_root_pg, _pg_tmp)
            _full_sz = len(_json_p.dumps(_pg._build_web_state(), ensure_ascii=False))
            _live_sz = len(_json_p.dumps(_pg._build_live_web_state(), ensure_ascii=False))
            assert _live_sz < _full_sz and "lit_meta" not in _pg._build_live_web_state()
            _code_m, _bytes_m, _ = _pg._serve_extra_get("/api/meta")
            assert _code_m == 200 and b"lit_meta" in _bytes_m
            assert "P03" in _pg._build_learner_summary("physics")
        finally:
            _pg.destroy()

    # 8) 连续微课流（6 科课表编译、必背 3-5 条打包同步、顺序续学/跳节/手动兜底、教师 [LESSON_PASS]+[LESSON_NOTE]、基础模式联动与跨端同步）
    from course.gaokao_rubric import parse_lesson_markers, pick_next_basic_item as _pick_basic
    _cleaned, _passed, _lnote = parse_lesson_markers(
        "讲解很清楚！\n[LESSON_NOTE]- 结论一：临界条件\n- 结论二：适用边界[/LESSON_NOTE]\n[LESSON_PASS]"
    )
    assert _passed is True and "结论一" in _lnote and "[LESSON_PASS]" not in _cleaned and "[LESSON_NOTE]" not in _cleaned

    with tempfile.TemporaryDirectory() as _lc_a, tempfile.TemporaryDirectory() as _lc_b:
        _cs_a = CourseStore(_lc_a)
        _chem_a = GaokaoChemistryStore(_lc_a, course_store=_cs_a)
        # 注入 2 条概念 + 1 条模型 + 7 条必背 -> 应编译为 2+1+2=5 节（必背打包成 4+3）
        _chem_a._state["index_items"]["H06"] = [
            {"id": "idx_H06_1", "kind": "knowledge", "title": "反应速率本质", "summary": "有效碰撞与活化能", "goal": "理解速率决定因素"},
            {"id": "idx_H06_2", "kind": "technique", "title": "三段式与Kp计算", "summary": "分压平衡常数计算模型", "pitfall": "注意总压恒定与恒容区别"},
        ] + [
            {"id": f"mem_H06_{i}", "kind": "memory", "title": f"必背规律 {i}", "summary": f"规律条目 {i}", "builtin": True}
            for i in range(1, 8)
        ]
        _chem_a._save()
        _trk = _chem_a.snapshot()["course_track"]
        assert _trk["total"] == 4 and _trk["completed"] == 0 and _trk["next_lesson_id"] == "idx_H06_1"
        _mem_lsns = [x for x in _trk["lessons"] if x["kind"] == "memory"]
        assert len(_mem_lsns) == 2 and [len(x["items"]) for x in _mem_lsns] == [4, 3]

        # 自由跳节学习 + 教师过关自动沉淀笔记 + 推进断点
        _chem_a.start_lesson("H06", "idx_H06_1")
        assert _chem_a.snapshot()["course_track"]["lessons"][0]["status"] == "in_progress"
        _cres = _chem_a.complete_lesson("H06", "idx_H06_1", passed_by="teacher", note="速率只看活化分子浓度")
        assert _cres["next_lesson"]["id"] == "idx_H06_2"
        assert _chem_a.snapshot()["course_track"]["lessons"][0]["note"] == "速率只看活化分子浓度"

        # 基础模式优先巩固刚学完课时的条目
        _pref = _chem_a.completed_lesson_item_ids("H06")
        assert "idx_H06_1" in _pref
        _bid, _, _, _ = _pick_basic(_chem_a._state["index_items"]["H06"], {}, preferred_ids=_pref)
        assert _bid == "idx_H06_1"

        # 完成必背打包课时自动同步勾选 memorized_ids
        _mem_l1 = _mem_lsns[0]["id"]
        _chem_a.complete_lesson("H06", _mem_l1, passed_by="manual")
        _mems_now = set(_chem_a.snapshot()["memorized_ids"])
        assert all(f"mem_H06_{i}" in _mems_now for i in range(1, 5))

        # 取消完成重置回未开始但保留笔记
        _chem_a.reset_lesson("H06", "idx_H06_1")
        _after_reset = _chem_a.snapshot()["course_track"]["lessons"][0]
        assert _after_reset["status"] == "todo" and _after_reset["note"] == "速率只看活化分子浓度"
        _chem_a.complete_lesson("H06", "idx_H06_1", passed_by="teacher", note="速率只看活化分子浓度")

        # 记录微检验错题进入错题本
        _wres = _chem_a.record_lesson_wrong("H06", "idx_H06_2", detail="Kp 分压换算漏乘物质的量分数")
        assert _wres["id"].startswith("lsn_wrong_H06_") and _chem_a.snapshot()["stats"]["wrong_book_count"] >= 1

        # 物理模块即使未生成 AI 索引也会把内置必背打包成连续课时
        _phy_a = GaokaoPhysicsStore(_lc_a, course_store=_cs_a)
        _ptrk = _phy_a.snapshot()["course_track"]
        assert _ptrk["total"] >= 1 and _ptrk["lessons"][0]["kind"] == "memory"

        # 跨端 sync_doc / apply_sync_doc 同步 lesson_progress 与 lesson_catalog
        _cs_b = CourseStore(_lc_b)
        _doc_lc = _cs_a.sync_doc()
        assert "lesson_progress" in _doc_lc["gaokao:chemistry"] and "H06" in _doc_lc["gaokao:chemistry"]["lesson_catalog"]
        assert _cs_b.apply_sync_doc(_doc_lc) is True
        _chem_b = GaokaoChemistryStore(_lc_b, course_store=_cs_b)
        _b_lp = (_chem_b._state.get("lesson_progress") or {}).get("H06", {}).get("lessons", {})
        assert _b_lp.get("idx_H06_1", {}).get("status") == "done"
        assert _b_lp.get("idx_H06_1", {}).get("note") == "速率只看活化分子浓度"

        # 旧版课时检验已停用（禁止新开，仅允许已有 active 收尾；底层历史引擎保留兼容）。
        from unittest.mock import patch as _patch
        from unittest import TestCase as _Case
        from datetime import date as _Date, timedelta as _Delta
        from course.lesson_mastery import advance as _advance, normalize_mastery as _norm
        from course.lesson_profile import lesson_profile as _profile
        _assert_error = _Case().assertRaises

        assert not _after_reset['mastery'] and not _b_lp['idx_H06_1']['mastery']
        _pass = '{"passed":true,"feedback":"正确"}'
        # 1) store.lesson_check 禁止新开与无在途检验的操作
        _assert_error(ValueError, _chem_a.lesson_check, 'H06', 'idx_H06_1', 'start', 'test', 0, {'mock': True})
        _assert_error(ValueError, _chem_a.lesson_check, 'H06', 'idx_H06_1', 'submit', '答', 0, {'mock': True})
        # 2) course_track 不再下发旧画像/待复验/推荐检验入口
        _trk_now = _chem_a.course_track_snapshot('H06')
        assert 'profile' not in _trk_now and 'reviews_due' not in _trk_now and 'recommended_id' not in _trk_now
        assert 'profile' not in _trk_now['lessons'][0]
        assert _trk_now['lessons'][0]['has_active_legacy_check'] is False
        # 3) 已有在途旧检验可以通过 store.lesson_check 收尾（不触发新开）
        _lesson_seed = _chem_a.course_track_snapshot('H06')['lessons'][0]
        _seed_active = _norm({'rev': 1, 'level': 0, 'due': '', 'history': [],
                              'active': {'mode': 'test', 'stem': '在途旧题', 'hints': []}})
        _chem_a._state.setdefault('lesson_progress', {}).setdefault('H06', {}).setdefault('lessons', {})['idx_H06_1']['mastery'] = _seed_active
        _chem_a._save()
        assert _chem_a.course_track_snapshot('H06')['lessons'][0]['has_active_legacy_check'] is True
        with _patch('course.lesson_mastery.call_model_text', return_value=_pass):
            _fin_res = _chem_a.lesson_check('H06', 'idx_H06_1', 'submit', '答案', 1, {'mock': True})
        _mv = _fin_res['mastery']
        assert 'active' not in _mv and _mv['level'] == 4
        assert _chem_a.course_track_snapshot('H06')['lessons'][0]['has_active_legacy_check'] is False
        # 4) 底层历史状态机兼容回归（仅直接调 _advance，不影响生产已停用）
        _lesson = dict(_lesson_seed, mastery={})
        with _patch('course.lesson_mastery.call_model_text', return_value='{"stem":"练习"}'):
            _lesson['mastery'] = _advance(_lesson, '化学', 'start', 'practice', {'mock': True})
        with _patch('course.lesson_mastery.call_model_text', return_value=_pass):
            _m = _advance(_lesson, '化学', 'submit', '答案', {'mock': True})
        assert _m['level'] == 3 and not _m['due']
        _due_day = _Date.today() + _Delta(days=3)
        _lesson['mastery'] = dict(_mv)
        # 跨端同步仍保留旧 mastery 历史档案结构
        _cs_b.apply_sync_doc(_cs_a.sync_doc())
        _cs_b.apply_sync_doc(_doc_lc)
        _reloaded = GaokaoChemistryStore(_lc_b, course_store=CourseStore(_lc_b))
        _restored = _reloaded.course_track_snapshot('H06')['lessons'][0]
        assert _restored['mastery'] == _mv and _restored['status'] == 'done'
        # Web 前端检查：旧画像/推荐入口/收尾替换工坊入口已退出，新统一训练/教学策略/工坊保留
        assert 'openLessonCheck' in _COURSE_HTML and 'openUnifiedTraining' in _COURSE_HTML
        assert 'data-track-check' not in _COURSE_HTML and '收尾未完成旧检验' not in _COURSE_HTML
        assert 'data-track-plan' not in _COURSE_HTML and '本节个性化授课策略' not in _COURSE_HTML and '长期掌握画像' not in _COURSE_HTML
        assert '本学科素养教学策略' in _COURSE_HTML
        assert 'openLessonStudio' in _COURSE_HTML and 'openLessonVisual' in _COURSE_HTML
        # 即使存在历史残留 mastery.active，也不应拦截学习工坊
        _legacy_bak = _chem_a._state['lesson_progress']['H06']['lessons']['idx_H06_1'].get('mastery')
        _chem_a._state['lesson_progress']['H06']['lessons']['idx_H06_1']['mastery'] = _seed_active
        _chem_a._save()
        with _patch('course.lesson_studio.call_model_text', return_value='{"focus":"速率","question":"基础题"}'):
            _studio_with_legacy = _chem_a.lesson_studio('H06', 'idx_H06_1', {'section': 'prep', 'action': 'start', 'rev': 0}, {'mock': True})['studio']
        assert _studio_with_legacy['prep']['focus'] == '速率'
        _chem_a._state['lesson_progress']['H06']['lessons']['idx_H06_1'].pop('studio', None)
        _chem_a._state['lesson_progress']['H06']['lessons']['idx_H06_1']['mastery'] = _legacy_bak
        _chem_a._save()
        _sample = dict(_restored, mastery={}, status='todo')
        _day = _Date(2026, 12, 30)

        # 工坊与独立检验分开写入；模拟补习、更换复测题、过期回包和跨设备清空。
        from course.lesson_studio import update_studio as _update_studio
        import json as _studio_json

        def _studio(section, action, raw, **args):
            cur = _chem_a.course_track_snapshot('H06')['lessons'][0]['studio']
            payload = {'section': section, 'action': action, 'rev': cur.get('rev', 0), **args}
            with _patch('course.lesson_studio.call_model_text', return_value=raw):
                return _chem_a.lesson_studio('H06', 'idx_H06_1', payload, {'mock': True})['studio']

        _first = _studio('prep', 'start', '{"focus":"浓度","question":"基础题"}')
        _assert_error(ValueError, _studio, 'prep', 'submit', '{"passed":"false"}', text='回答')
        _assert_error(ValueError, _studio, 'prep', 'submit', '{"passed":false,"feedback":"补习","question":"基础题","outcome":"confirmed"}', text='回答')
        _retry = _studio('prep', 'submit', '{"passed":false,"feedback":"补习","question":"新题","outcome":"confirmed"}', text='回答')
        assert _retry['prep']['question'] == '新题' and _retry['prep']['previous'] == '基础题'
        _assert_error(ValueError, _studio, 'prep', 'submit', '{"passed":true,"feedback":"通过","question":"","outcome":"ruled_out"}', rev=_first['rev'], text='答')
        _ruled_out = _studio('prep', 'submit', '{"passed":true,"feedback":"通过","question":"","outcome":"ruled_out"}', text='答')
        assert _ruled_out['prep']['passed'] and _ruled_out['prep']['outcome'] == 'ruled_out'
        _sample['studio'] = {'prep': _ruled_out['prep']}
        _assertion = _profile(_sample, _day.isoformat())
        assert '排除候选错因' in _assertion['evidence']
        assert '未通过' in _assertion['reason'] or _assertion['action'] != 'prep'
        _studio('repair', 'start', '{"question":"含错推导"}')
        _studio('repair', 'submit', _pass, text='纠错')
        _s = _studio('teach', 'submit', '{"feedback":"为什么？"}', text='讲解')
        assert _s['repair']['passed'] and _s['teach']['turns'][0]['text'] == '讲解'
        _assert_error(ValueError, _studio, 'writing', 'submit', _pass, text='跨科', topic='题目')
        _older = _cs_a.sync_doc()
        _cs_b.apply_sync_doc(_older)
        _newer = _studio('teach', 'reset', '')
        _cs_b.apply_sync_doc(_cs_a.sync_doc())
        _cs_b.apply_sync_doc(_older)
        _saved = GaokaoChemistryStore(_lc_b, course_store=CourseStore(_lc_b)).course_track_snapshot('H06')['lessons'][0]
        assert _saved['studio'] == _newer and 'teach' not in _newer and _saved['mastery'] == _mv
        for _lang in ('chinese', 'gaokao_english'):
            _writing = dict(_saved, studio={})
            with _patch('course.lesson_studio.call_model_text', return_value='{"feedback":"建议"}') as _mock:
                for _n in range(5):
                    _writing['studio'] = _update_studio(_writing, _lang, _lang, 'writing', 'submit',
                                                       {'topic': '题目', 'text': str(_n)}, {'mock': True})
                assert _studio_json.loads(_mock.call_args.args[2][0]['content'])['previous']['text'] == '3'
                _assert_error(ValueError, _update_studio, _writing, _lang, _lang, 'writing', 'submit', {'text':'6'}, {'mock':True})
                assert _mock.call_count == 5

        # Web 前端 HTML 包含连续微课轨道与沉浸上课流入口
        assert "openImmersiveLesson" in _COURSE_HTML and "_renderGaokaoCourseTrackCard" in _COURSE_HTML

    # 9) 课程页隐藏侧边栏回调 + 都市之意深色主题可读性自检
    with tempfile.TemporaryDirectory() as _ui_tmp:
        _exited = []
        _toggled = []
        _root_u = None
        try:
            _pgu = CoursePage(
                _root_u, _ui_tmp,
                on_exit=lambda: _exited.append(True),
                toggle_sidebar=lambda: _toggled.append(True),
            )
            assert _pgu._handle_web_action({"type": "course_toggle_sidebar"})["ok"] is True
            assert _pgu._handle_web_action({"type": "course_exit_page"})["ok"] is True
            assert _toggled == [True] and _exited == [True]
            _st_theme = _pgu._build_live_web_state()["theme"]
            assert "dark" in _st_theme and "name" in _st_theme and "seamless" in _st_theme
            _pgu.destroy()
        finally:
            pass
    assert 'id="btnCourseExit"' in _COURSE_HTML and 'id="btnCourseSidebar"' in _COURSE_HTML
    from pages.course_web.styles import COURSE_HEAD_CSS as _CSS
    _css_body = _CSS.split(":root {", 1)[1].split("}", 1)[1] if ":root {" in _CSS else _CSS.split("}", 1)[1]  # 跳过 :root 默认浅色变量段
    for _bad_hex in ("#f7f6ef", "#eff2e9", "#1b362b", "#243d33", "#365344"):
        assert _bad_hex not in _css_body, f"样式表仍残留写死浅色字面量: {_bad_hex}"
    if node_bin:
        from pages.course_web import JS_APP_SHELL as _JS_APP
        _theme_fn = _JS_APP[_JS_APP.index("function _hexLum("):_JS_APP.index("function renderSidebarNav(")]
        _urban_js = _theme_fn + r"""
const props = {};
const document = { documentElement: { dataset: {}, style: { setProperty: (k, v) => { props[k] = v; } } } };
applyTheme({
  name: 'urban_will', dark: true, seamless: true,
  bg: '#000000', bg_card: '#000000', border: '#000000',
  text: '#E8F7F6', text_dim: '#6F8F8C', text_strong: '#FFFFFF',
  accent: '#A5F3FF', accent_fill: '#062226', on_accent_fill: '#A5F3FF',
});
if (document.documentElement.dataset.theme !== 'dark') throw new Error('expected dark');
if (props['--border'] === '#000000') throw new Error('border vanished on black');
if (_hexLum(props['--bg-reply']) > 0.2) throw new Error('reply bubble too bright on dark: ' + props['--bg-reply']);
if (_hexLum(props['--btn-fg']) < 0.5) throw new Error('btn text too dark on black: ' + props['--btn-fg']);
if (_hexLum(props['--math-fg']) < 0.5) throw new Error('math text too dark on black: ' + props['--math-fg']);
console.log('URBAN_THEME_OK');
"""
        _p_u = subprocess.run([node_bin, "-"], input=_urban_js, capture_output=True, text=True, encoding="utf-8", timeout=15)
        assert _p_u.returncode == 0 and "URBAN_THEME_OK" in _p_u.stdout, _p_u.stderr

    # 回归检查：课程模块审计修复验证（SRS 间隔、placement 同步、音乐毕业判定、物理单位、LaTeX JSON、和弦逆序、SVG 容错）
    from course.gaokao_physics import _phys_answers_match
    assert not _phys_answers_match("5 km", "5 mm")
    assert not _phys_answers_match("5 m/s", "5 m/s²")
    assert _phys_answers_match("10 m/s^2", "10m/s²")

    from course.gaokao_rubric import extract_json_object
    _lj = extract_json_object(r'{"stem": "\\frac{1}{2} + \alpha", "answer": "A"}')
    assert _lj and _lj.get("answer") == "A" and r"\frac" in _lj.get("stem", "")

    from course.diagram_renderer import render_diagram, sanitize_svg
    _bc_svg = render_diagram({"type": "bar_chart", "bars": ["bad", {"label": "A", "value": "nan"}]})
    assert "<svg" in _bc_svg and "nan" not in _bc_svg.lower()
    assert render_diagram({"type": "bar_chart", "bars": ["bad"]}) == ""
    assert "<svg" in sanitize_svg('<svg viewBox="0 0 100 40"><text x="5" y="20">30&deg;&times;2</text></svg>')

    from course.music_grader import grade_performance_take as _grade_perf_reg
    _chord_exp = [{"midi": 48, "beat": 0.0, "dur": 1.0}, {"midi": 60, "beat": 0.0, "dur": 1.0},
                  {"midi": 64, "beat": 0.0, "dur": 1.0}, {"midi": 67, "beat": 0.0, "dur": 1.0}]
    _chord_rec = [{"midi": 67, "ts_ms": 0.0, "type": "on"}, {"midi": 64, "ts_ms": 5.0, "type": "on"},
                  {"midi": 60, "ts_ms": 10.0, "type": "on"}, {"midi": 48, "ts_ms": 15.0, "type": "on"}]
    _cres = _grade_perf_reg(_chord_exp, _chord_rec, target_bpm=60.0)
    assert all(nr["ok"] for nr in _cres["note_results"]), f"4音和弦逆序落键不应漏判: {_cres}"

    from course.english_grader import grade_english_drill_session as _grade_eng_drill_reg
    assert _grade_eng_drill_reg({"questions": []}, {})["grade"] == "fail"

    from course.music_stage0 import _weak_to_drill as _weak_to_drill_reg
    assert _weak_to_drill_reg({"id": "w1", "kind": "ear_rhythm_tap", "prompt": "r", "target": {"beats": [0, 1]}}, 0) is not None
    assert _weak_to_drill_reg({"id": "w2", "kind": "ear_interval", "prompt": "i", "target": {"answer": "3rd", "options": []}}, 1) is not None

    from course.oep_math import OEPMathStore as _OepMathStoreReg
    with tempfile.TemporaryDirectory() as _rtmp:
        _om = _OepMathStoreReg(_rtmp)
        try:
            _om.set_module("P01", subject="physics")
            raise AssertionError("OEPMathStore 不应接受无效模块 P01")
        except ValueError:
            pass
        assert _om.set_module("m02", subject="oep")["selected_module"] == "M02"
        _cs = CourseStore(_rtmp)
        _cs.apply_english_placement(2, 85.0)
        _sdoc = _cs.sync_doc()
        assert _sdoc["prog:english"]["placement_done"] is True and _sdoc["prog:english"]["placement_stage"] == 2
        _cs2 = CourseStore(os.path.join(_rtmp, "peer"))
        assert _cs2.apply_sync_doc(_sdoc) is True
        assert _cs2.english_snapshot()["placement"]["done"] is True
        assert _cs2.english_snapshot()["placement"]["stage"] == 2
        # 音乐通过 Stage 4 合并大考即视为音乐课程毕业
        _cs.record_session("performance", "4.exam", 88.0, "pass", mode="exam", day="2026-12-10")
        assert _cs.all_courses_completed()["courses"]["music"]["passed"] is True
        # 表达库 SRS 间隔严格按 1 -> 3 -> 7 天推进
        _ex_item = _cs.add_expression("cut corners", note="偷工减料")
        _cs.mark_expression_reviewed([_ex_item["id"]], hit=True, day="2026-12-01")
        assert _cs.english_snapshot()["expression_bank"][0]["next_review_day"] == "2026-12-02"
        _cs.mark_expression_reviewed([_ex_item["id"]], hit=True, day="2026-12-02")
        assert _cs.english_snapshot()["expression_bank"][0]["next_review_day"] == "2026-12-05"
        _cs.mark_expression_reviewed([_ex_item["id"]], hit=True, day="2026-12-05")
        assert _cs.english_snapshot()["expression_bank"][0]["next_review_day"] == "2026-12-12"

    _check_wrong_book_sync()
    _check_vision_first_six_subjects()
    print("_course_check OK")


def _check_wrong_book_sync():
    """异议撤销跨端持久化；订正图与验证独立于掌握进度同步。"""
    from unittest.mock import patch
    from course import GaokaoChemistryStore, GaokaoPhysicsStore
    from course.course_sync import merge_wrong_book

    for subject, mid in ((GaokaoChemistryStore, 'H06'), (GaokaoPhysicsStore, 'P03')):
        key = 'gaokao:' + subject.course_id
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            left, right = CourseStore(a), CourseStore(b)
            g = subject(a, course_store=left)
            ex = dict(id='Q', module_id=mid)
            g._state['exercises'][mid] = [ex] if subject is GaokaoChemistryStore else ex
            g._state['wrong_book'] = [dict(ex, exercise_id='Q', wrong_count=4, corrected_img_ref={'id': 'old'},
                                           correction_verified=True)]
            g._save()
            old = {key: left.sync_doc()[key]}
            assert right.apply_sync_doc(old)
            with patch.object(g, '_run_dispute_arbitration', return_value=({'verdict': 'NEEDS_WORK'}, 'ok', '')):
                assert not g.dispute_exercise(mid, 'Q')['dispute_accepted']
                assert left.sync_doc()[key] == old[key]
            assert g.dispute_exercise(mid, 'Q')['dispute_accepted']
            cleared = {key: left.sync_doc()[key]}
            assert not cleared[key]['wrong_book']
            assert right.apply_sync_doc(cleared)
            for path in (a, b):
                store = CourseStore(path)
                subject(path, course_store=store)
                store.apply_sync_doc(old)
                assert not store.sync_doc()[key]['wrong_book']
                assert not CourseStore(path).sync_doc()[key]['wrong_book']

            # 撤销后再次答错，重放旧错题或撤销快照均不影响新一轮。
            right = CourseStore(b)
            other = subject(b, course_store=right)
            other._record_wrong_book(mid, ex, False)
            other._save()
            fresh = {key: right.sync_doc()[key]}
            assert left.apply_sync_doc(fresh)
            for store in (left, right):
                for doc in (old, cleared, fresh):
                    store.apply_sync_doc(doc)
                row, = store.sync_doc()[key]['wrong_book']
                assert row['wrong_count'] == 1 and 'corrected_img_ref' not in row
            assert g.dispute_exercise(mid, 'Q')['dispute_accepted']
            assert right.apply_sync_doc({key: {'wrong_resets': left.sync_doc()[key]['wrong_resets']}})
            right.apply_sync_doc(fresh)
            assert not CourseStore(b).sync_doc()[key]['wrong_book']

    key = 'gaokao:chemistry'
    first = dict(id='Q', exercise_id='Q', wrong_count=1, updated_at='2026-01-01T10:00:00',
                 corrected_img_ref={'id': 'img'}, correction_verified=True)
    progress = dict(id='Q', exercise_id='Q', wrong_count=1, updated_at='2026-01-01T10:02:00', mastered=True)
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        left, right = CourseStore(a), CourseStore(b)
        for store, row in ((left, first), (right, progress)):
            assert store.apply_sync_doc({key: {'wrong_book': [row]}})
        sa, sb = left.sync_doc(), right.sync_doc()
        left.apply_sync_doc(sb)
        right.apply_sync_doc(sa)
        merged, = CourseStore(a).sync_doc()[key]['wrong_book']
        assert [merged] == CourseStore(b).sync_doc()[key]['wrong_book']
        assert merged['mastered'] and merged['correction_verified'] and merged['corrected_img_ref'] == {'id': 'img'}
        legacy = CourseStore(a)
        chem = GaokaoChemistryStore(a, course_store=legacy)
        chem._state['wrong_book'] = [dict(first)]
        assert chem.resolve_wrong_item('Q')
        assert legacy.sync_doc()[key]['wrong_book'][0]['corrected_at'] == first['updated_at']

    same_time = dict(progress, updated_at=first['updated_at'])
    assert merge_wrong_book([first], [same_time])[0] == merge_wrong_book([same_time], [first])[0]

    # 新图早于标掌握、晚于原图；同戳换图也必须双向一致，同图则继承验证。
    for ts, image in (('2026-01-01T10:01:00', 'new'), (first['updated_at'], 'new'),
                      ('2026-01-01T10:01:00', 'img')):
        replacement = dict(first, updated_at=ts, corrected_img_ref={'sha256': image}, correction_verified=False)
        rows, _ = merge_wrong_book([merged], [replacement])
        assert rows == merge_wrong_book([replacement], [merged])[0]
        assert rows[0]['corrected_img_ref'] == replacement['corrected_img_ref']
        assert rows[0]['correction_verified'] is (image == 'img')
        assert merge_wrong_book(rows, [first]) == (rows, False)
        assert merge_wrong_book(rows, rows) == (rows, False)


def _check_vision_first_six_subjects():
    """验证六科传图主路径、指纹去重、拒判护栏、红笔 SVG、错题本图片引用与 lesson_studio 传图。"""
    import base64
    import json
    import struct
    import zlib
    from unittest.mock import patch

    from course.attempt_media import AttemptMediaStore
    from course.course_ai import CourseAIStore
    from course.diagram_renderer import render_annotation_overlay
    from course.gaokao_biology import GaokaoBiologyStore
    from course.gaokao_chemistry import GaokaoChemistryStore
    from course.gaokao_chinese import GaokaoChineseStore
    from course.gaokao_english import GaokaoEnglishStore
    from course.gaokao_physics import GaokaoPhysicsStore
    from course.lesson_studio import normalize_studio, update_studio
    from course.oep_math import OEPMathStore

    def _png_url(color: tuple[int, int, int]) -> str:
        def _chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        ihdr = struct.pack(">IIBBBBB", 6, 4, 8, 2, 0, 0, 0)
        raw = b"".join(b"\x00" + bytes(color) * 6 for _ in range(4))
        b = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
        return "data:image/png;base64," + base64.b64encode(b).decode("ascii")

    img1 = _png_url((20, 40, 60))
    img2 = _png_url((80, 100, 120))
    prof = {"id": "v1", "protocol": "openai", "base_url": "https://example.invalid", "model": "gpt-4o", "api_key": "dummy"}

    # 红笔批注 SVG 覆层渲染与 XSS 净化
    overlay = render_annotation_overlay(
        [
            {"kind": "skip_step", "bbox": [0.1, 0.2, 0.5, 0.3], "text": "跳步"},
            {"kind": "correct_tick", "bbox": [0.6, 0.2, 0.8, 0.3], "text": "ok"},
        ],
        first_error={"bbox": [0.1, 0.4, 0.6, 0.5], "error_type": "符号错<script>"},
    )
    assert overlay.startswith("<svg") and "<script" not in overlay.lower() and "&lt;script&gt;" in overlay

    def _make_grade_reply(verdict: str, passed, ans: str = "x=1", feedback: str = "批改意见"):
        return json.dumps({
            "verdict": verdict,
            "passed": passed,
            "recognized_answer": ans,
            "transcription": ans,
            "transcription_confidence": "high" if passed is not None else "low",
            "first_error": {"step_index": 1, "bbox": [0.1, 0.2, 0.5, 0.35], "anchor_text": "首错处", "error_type": "运算失误"},
            "annotations": [{"kind": "error_box", "bbox": [0.1, 0.2, 0.5, 0.35], "text": "检查符号"}],
            "sub_tags": ["跳步失分"],
            "confidence": 0.9 if passed is not None else 0.4,
            "feedback": feedback,
        }, ensure_ascii=False)

    with tempfile.TemporaryDirectory() as td:
        media = AttemptMediaStore(td)
        ai_store = CourseAIStore(td)

        # 三科单题字典结构：oep / physics / chinese
        single_specs = [
            ("oep", OEPMathStore(td), "M01"),
            ("physics", GaokaoPhysicsStore(td), "P03"),
            ("chinese", GaokaoChineseStore(td), "C03"),
        ]
        for cid, st, mid in single_specs:
            st.attach_media_store(media)
            ex_id = f"{cid}_v_ex_1"
            ex = {
                "id": ex_id, "module_id": mid, "question_type": "open_ended",
                "stem": f"{cid} 测试题", "expected_answer": "42", "solution": "解析",
                "submitted": False, "user_answer": "", "user_process": "", "is_correct": None,
                "process_feedback": "", "disputed": False,
            }
            with st._lock:
                st._state["exercises"][mid] = ex
                st._save()

            calls = {"n": 0}
            def _fake_unreadable(*a, **k):
                calls["n"] += 1
                return _make_grade_reply("UNREADABLE", None, feedback="模糊不清")

            # 拒判护栏：UNREADABLE 不得置 submitted=True，也不写入错题本
            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_unreadable):
                pending = st.submit_exercise(mid, exercise_id=ex_id, evaluator_profile=prof, image_data_url=img1)
            assert pending["verdict"] == "UNREADABLE" and pending["submitted"] is False and pending["needs_rescan"] is True
            assert not st.snapshot().get("wrong_book")

            # 正常错题传图（image_only）-> 写入红笔 SVG + 错题本图片引用
            calls["n"] = 0
            def _fake_wrong(*a, **k):
                calls["n"] += 1
                return _make_grade_reply("NEEDS_WORK", False, ans="41", feedback="符号错误")

            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_wrong):
                res = st.submit_exercise(mid, exercise_id=ex_id, evaluator_profile=prof, image_data_url=img1, upload_ms=320)
            assert res["submission_mode"] == "image_only" and res["is_correct"] is False
            assert res.get("annotation_overlay", "").startswith("<svg")
            assert res.get("user_image_refs") and len(res["user_image_refs"][0]["sha256"]) == 64
            wb = st.snapshot().get("wrong_book") or []
            assert wb and wb[0]["id"] == ex_id and wb[0].get("user_image_refs")
            assert wb[0].get("annotation_overlay", "").startswith("<svg")
            assert wb[0]["user_image_refs"][0]["sha256"] in st.referenced_image_hashes()
            assert calls["n"] == 1

            # 同图重复提交 -> 指纹去重，不再触发模型调用
            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_wrong):
                dup = st.submit_exercise(mid, exercise_id=ex_id, evaluator_profile=prof, image_data_url=img1)
            assert dup["id"] == ex_id and calls["n"] == 1

            # 空文字换图且 is_retry=True -> 指纹不同，重新调用模型并标记订正图
            def _fake_pass(*a, **k):
                calls["n"] += 1
                return _make_grade_reply("PASS", True, ans="42", feedback="订正通过")

            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_pass):
                retried = st.submit_exercise(mid, exercise_id=ex_id, evaluator_profile=prof, image_data_url=img2, is_retry=True)
            assert retried["is_correct"] is True and calls["n"] == 2
            assert retried.get("verdict") == "PASS"
            assert retried.get("needs_rescan") is False and retried.get("needs_user_confirm") is False
            # 纯文字订正重交也必须刷新既有判分与待核标记（此前被 submitted 拦住）。
            with st._lock:
                st._state["exercises"][mid]["question_type"] = "objective"
            retry_txt = st.submit_exercise(mid, exercise_id=ex_id, answer="42", is_retry=True)
            assert retry_txt["submission_mode"] == "text_only" and retry_txt["is_correct"] is True
            assert retry_txt.get("verdict") == "PASS"
            assert retry_txt.get("needs_rescan") is False and retry_txt.get("needs_user_confirm") is False
            wb_after = st.snapshot().get("wrong_book") or []
            assert wb_after and wb_after[0].get("correction_verified") is True and wb_after[0].get("corrected_img_ref")

        # 三科列表结构：chemistry / biology / gaokao_english
        list_specs = [
            ("chemistry", GaokaoChemistryStore(td), "K01"),
            ("biology", GaokaoBiologyStore(td), "B01"),
            ("gaokao_english", GaokaoEnglishStore(td), "E01"),
        ]
        for cid, st, mid in list_specs:
            st.attach_media_store(media)
            ex_id = f"{cid}_v_ex_1"
            mid_real = st.get_module(mid)["id"]
            item = {
                "id": ex_id, "module_id": mid_real, "question_type": "open_ended",
                "stem": f"{cid} 主观题", "answer": "标准答案", "solution": "解析",
                "status": "open", "disputed": False, "user_answer": "", "process_feedback": "",
            }
            with st._lock:
                st._state.setdefault("exercises", {})[mid_real] = [item]
                st._save()

            # 拒判护栏
            with patch("course.vision_pipeline._default_call_model", return_value=_make_grade_reply("CONFLICT", None, feedback="图字冲突")):
                p = st.submit_attempt(ai_store, mid_real, ex_id, "文字A", profile=prof, image_data_url=img1)
            assert p["verdict"] == "CONFLICT" and p["needs_user_confirm"] is True
            assert not st.snapshot().get("wrong_book")

            # 错题传图写入错题本与红笔 SVG
            calls_l = {"n": 0}
            def _fake_l_wrong(*a, **k):
                calls_l["n"] += 1
                return _make_grade_reply("NEEDS_WORK", False, ans="错误草稿", feedback="待修正")

            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_l_wrong):
                r = st.submit_attempt(ai_store, mid_real, ex_id, "", profile=prof, image_data_url=img1)
            assert r["submission_mode"] == "image_only" and r["is_correct"] is False
            assert r.get("annotation_overlay", "").startswith("<svg")
            assert st.snapshot()["wrong_book"][0].get("user_image_refs")
            assert calls_l["n"] == 1

            # 同图重复提交命中指纹去重
            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_l_wrong):
                st.submit_attempt(ai_store, mid_real, ex_id, "", profile=prof, image_data_url=img1)
            assert calls_l["n"] == 1

            # 换图重交不误判重复
            def _fake_l_pass(*a, **k):
                calls_l["n"] += 1
                return _make_grade_reply("PASS", True, ans="标准答案", feedback="通过")

            with patch("course.vision_pipeline._default_call_model", side_effect=_fake_l_pass):
                r2 = st.submit_attempt(ai_store, mid_real, ex_id, "", profile=prof, image_data_url=img2, is_retry=True)
            assert r2["is_correct"] is True and calls_l["n"] == 2
            assert r2.get("verdict") == "PASS"
            assert r2.get("needs_rescan") is False and r2.get("needs_user_confirm") is False
            with st._lock:
                for _row in st._state["exercises"][mid_real]:
                    if _row.get("id") == ex_id:
                        _row["question_type"] = "objective"
            retry_l_txt = st.submit_attempt(ai_store, mid_real, ex_id, "标准答案", is_retry=True)
            assert retry_l_txt["submission_mode"] == "text_only" and retry_l_txt["is_correct"] is True
            assert retry_l_txt.get("verdict") == "PASS"
            assert retry_l_txt.get("needs_rescan") is False and retry_l_txt.get("needs_user_confirm") is False

        # lesson_studio 传图（writing / teach / repair），不填纯文字也可提交并保留 image_refs
        fake_sha = media.put_data_url(img1)["sha256"]
        ref_item = {"sha256": fake_sha, "mime": "image/png", "role": "answer"}
        base_lesson = {"id": "L1", "title": "导数", "goal": "掌握求导", "summary": "概要", "prep_options": ["函数"], "studio": {}}
        with patch("course.lesson_studio.call_model_text", return_value=json.dumps({"feedback": "卷面清晰，注意分段"}, ensure_ascii=False)):
            st_w = update_studio(base_lesson, "英语", "gaokao_english", "writing", "submit",
                                 {"topic": "邀请信", "text": "", "image_data_url": img1, "image_refs": [ref_item]}, prof)
        assert st_w["writing"]["drafts"][0]["image_refs"][0]["sha256"] == fake_sha
        norm_w = normalize_studio(st_w)
        assert norm_w["writing"]["drafts"][0]["image_refs"][0]["sha256"] == fake_sha

        with patch("course.lesson_studio.call_model_text", return_value=json.dumps({"feedback": "思维导图结构清楚"}, ensure_ascii=False)):
            st_t = update_studio(base_lesson, "数学", "oep", "teach", "submit",
                                 {"text": "", "image_data_url": img1, "image_refs": [ref_item]}, prof)
        assert st_t["teach"]["turns"][0]["image_refs"][0]["sha256"] == fake_sha

        repair_lesson = dict(base_lesson, studio={"rev": 1, "repair": {"question": "错解如下", "text": "", "feedback": "", "passed": False}})
        with patch("course.lesson_studio.call_model_text", return_value=json.dumps({"passed": True, "feedback": "订正准确", "question": ""}, ensure_ascii=False)):
            st_r = update_studio(repair_lesson, "物理", "physics", "repair", "submit",
                                 {"text": "", "image_data_url": img2, "image_refs": [ref_item]}, prof)
        assert st_r["repair"]["passed"] is True and st_r["repair"]["image_refs"][0]["sha256"] == fake_sha

    # 12) 出题个性化数据闭环（错题本/战绩/未背必背项/私教记忆/个人素养错因注入 + 保密隔离）
    from course.competency_framework import format_generation_competency_prompt as _fmt_gen_comp
    from course.course_ai import CourseAIStore as _AIStoreGen, format_ai_learner_memory_context as _fmt_ai_mem
    with tempfile.TemporaryDirectory() as _gen_tmp:
        _cs_g = CourseStore(_gen_tmp)
        _ai_g = _AIStoreGen(_gen_tmp)
        with _ai_g._lock:
            _slot_bio = _ai_g._course_ctx("biology")
            _slot_bio["summary"] = "学生常漏写气孔限制因果链的中间环节"
            _ai_g._state["context"]["live_memories"] = [{"id": "lm1", "body": "近期晚上刷题容易粗心"}]
            _ai_g._state["context"]["shared_notes"] = [{"id": "sn1", "body": "做题喜欢跳步写结论"}]
            _ai_g._state["context"]["exchanges"] = [{"id": 1, "course": "biology", "prompt": "不应泄露的原始对话密文", "reply": "回复"}]
        _ai_g.add_teacher_notes([{"course": "biology", "message": "保密家主指令绝不可进出题", "visibility": "confidential"}])

        _snap_bio = _ai_g.learner_memory_snapshot("biology")
        _mem_txt = _fmt_ai_mem(_snap_bio)
        assert "气孔限制因果链" in _mem_txt and "晚上刷题容易粗心" in _mem_txt and "跳步写结论" in _mem_txt
        assert "不应泄露的原始对话密文" not in _mem_txt and "保密家主指令绝不可进出题" not in _mem_txt

        _om_g = OEPMathStore(_gen_tmp, course_store=_cs_g)
        _om_g._state["history"] = [
            {"id": "mh1", "module_id": "M09", "is_correct": True, "difficulty": 40, "novelty": 30},
            {"id": "mh2", "module_id": "M09", "is_correct": False, "difficulty": 45, "novelty": 35},
        ]
        _om_g._state["wrong_book"] = [{
            "id": "mw1", "exercise_id": "mw1", "module_id": "M09",
            "stem": "求含参函数单调区间", "feedback": "未检验定义域 x>0",
            "first_error_summary": "参变分离漏讨论除数符号", "sub_tags": ["定义域", "分类讨论"],
            "wrong_count": 2, "srs_level": 0, "next_review_day": "2000-01-01", "mastered": False,
        }]
        _captured_prompts: list[str] = []
        def _cap_gen(prof_arg, sys_arg, msgs_arg, json_output=False):
            _captured_prompts.append(str(msgs_arg[0]["content"]))
            return json.dumps({
                "question_type": "open_ended", "stem": "新导数变式题",
                "answer": "a>0", "solution": "先查定义域再分类讨论",
            }, ensure_ascii=False)
        with patch("course.oep_math.call_model_text", side_effect=_cap_gen):
            _om_g.generate_exercise("M09", profile={"model": "mock"}, learner_context="【私教观察】导数易漏端点极限")
        _mp = _captured_prompts[-1]
        assert "已练 2 题" in _mp and "参变分离漏讨论除数符号" in _mp and "定义域/分类讨论" in _mp
        assert "导数易漏端点极限" in _mp

        _bio_g = GaokaoBiologyStore(_gen_tmp, course_store=_cs_g)
        _bio_mem_ids = [e["id"] for e in _bio_g._module_raw_entries("B04") if e.get("kind") == "memory"]
        assert len(_bio_mem_ids) >= 2
        _bio_g._state["memorized_ids"] = [_bio_mem_ids[0]]
        with patch("course.gaokao_biology.call_model_text", side_effect=_cap_gen):
            _bio_g.generate_exercise(_ai_g, "B04", profile={"model": "mock"})
        _bp = _captured_prompts[-1]
        assert "气孔限制因果链" in _bp and "跳步写结论" in _bp and "保密家主指令绝不可进出题" not in _bp
        assert f"1/{len(_bio_mem_ids)}" in _bp and "尚未标记掌握" in _bp

        _comp_txt = _fmt_gen_comp(
            [{"part_index": 1, "ability_id": "ab_x", "dimension_id": "d1", "ability_name": "分类讨论", "target_level": "III", "criteria_text": "完备", "typical_mistakes": ["通用易错"]}],
            user_ability_notes={"ab_x": {"status": "有失误记录", "recent_cause": "漏掉 a=0 退化分支", "due_day": "2000-01-01", "independent_fail_count": 2}},
            today_day="2026-12-22",
        )
        assert "漏掉 a=0 退化分支" in _comp_txt and "有失误记录" in _comp_txt and "已到延迟复验日" in _comp_txt


if __name__ == "__main__":
    main()
