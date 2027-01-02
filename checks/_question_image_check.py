# -*- coding: utf-8 -*-
"""课程生图模型配置、现成工具优先提示与全观察者配图透传离线自检。"""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from course import course_ai
from course.attempt_media import AttemptMediaStore
from course.course_ai import (
    ALL_AI_ROLES,
    AI_ROLE_LABELS,
    CourseAIStore,
    verify_and_correct_exercise,
)
from course.gaokao_biology import GaokaoBiologyStore
from course.oep_math import OEPMathStore
from course.question_images import (
    exercise_has_question_images,
    load_question_images,
    materialize_question_image,
    question_image_prompt_instruction,
)
from course.vision_pipeline import arbitrate_dispute, grade_multimodal
from pages.course_page.page import _ALL_AI_ROLES, _AI_ROLE_LABELS

# 1x1 合法 PNG 测试图
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
_TINY_PNG_URL = "data:image/png;base64," + base64.b64encode(_TINY_PNG).decode("ascii")


def main() -> None:
    # 1. 角色定义与不回退到 main 的语义
    assert "image_generator" in ALL_AI_ROLES
    assert "image_generator" in AI_ROLE_LABELS
    assert "image_generator" in _ALL_AI_ROLES
    assert "image_generator" in _AI_ROLE_LABELS

    with tempfile.TemporaryDirectory() as tmp:
        ai_store = CourseAIStore(tmp)
        ai_store.save_profile(
            label="TextMain",
            protocol="openai",
            base_url="https://api.example.com/v1",
            model="gpt-4o",
            api_key="sk-test-main-123456",
        )
        # 未分配生图模型时必须返回 None，绝不能回退到文本主模型
        assert ai_store.resolve_role_profile("image_generator") is None

        cfg = ai_store.save_profile(
            label="ImgGen",
            protocol="gemini",
            base_url="https://generativelanguage.googleapis.com",
            model="gemini-2.5-flash-image",
            api_key="sk-test-img-123456",
        )
        img_pid = [p["id"] for p in cfg["profiles"] if p["label"] == "ImgGen"][0]
        ai_store.assign_role("image_generator", img_pid)
        resolved = ai_store.resolve_role_profile("image_generator")
        assert resolved is not None and resolved["model"] == "gemini-2.5-flash-image"

        # 2. 提示词规约：启用时必须提示「现成工具优先，不要使用生图模型」
        assert question_image_prompt_instruction(False) == ""
        note_sci = question_image_prompt_instruction(True, has_diagram_tools=True)
        assert "不要使用生图模型" in note_sci
        assert "image_prompt" in note_sci
        assert "diagram_spec" in note_sci
        note_hum = question_image_prompt_instruction(True, has_diagram_tools=False)
        assert "不要使用生图模型" in note_hum
        assert "image_prompt" in note_hum

        # 3. materialize_question_image：代码层强执行现成工具优先
        media = AttemptMediaStore(tmp)
        called = {"n": 0}

        def _fake_gen(profile, prompt, *, aspect_ratio="4:3", image_size="1K"):
            called["n"] += 1
            assert profile["model"] == "gemini-2.5-flash-image"
            assert prompt
            return _TINY_PNG, "image/png"

        # 有 diagram_svg 时绝不调用生图模型
        r_skip, fb_skip = materialize_question_image(
            {"image_prompt": "画一个斜面物块"},
            diagram_svg='<svg viewBox="0 0 100 100"></svg>',
            image_gen_profile=resolved,
            media_store=media,
            subject="physics",
            generate_fn=_fake_gen,
        )
        assert r_skip == [] and fb_skip == [] and called["n"] == 0

        # 无 diagram_svg 时调用生图模型并写入 CAS
        r_ok, fb_ok = materialize_question_image(
            {"image_prompt": "白底教科书风格蒸馏实验装置图", "image_caption": "图1 蒸馏装置", "image_aspect_ratio": "16:9"},
            diagram_svg="",
            image_gen_profile=resolved,
            media_store=media,
            subject="chemistry",
            generate_fn=_fake_gen,
        )
        assert called["n"] == 1 and fb_ok == [] and len(r_ok) == 1
        assert r_ok[0]["role"] == "question"
        assert r_ok[0]["caption"] == "图1 蒸馏装置"
        assert exercise_has_question_images({"question_image_refs": r_ok})

        loaded_urls, loaded_metas = load_question_images({"question_image_refs": r_ok}, media)
        assert len(loaded_urls) == 1 and loaded_urls[0].startswith("data:image/png;base64,")
        assert loaded_metas[0]["role"] == "question"

        # 4. OEPMathStore.generate_exercise 端到端：提示词包含规则、落盘 question_image_refs、GC 引用保留
        math_store = OEPMathStore(tmp)
        math_store.attach_media_store(media)
        captured_prompts = []

        def _mock_math_gen(prof, sys_p, msgs, **kw):
            captured_prompts.append(msgs[0]["content"])
            return json.dumps({
                "question_type": "open_ended",
                "stem": "如图所示，观察该三维立体装置并求体积。",
                "answer": "42",
                "solution": "由图可得体积为 42。",
                "image_prompt": "白底教科书风格不规则透明玻璃容器剖面示意图",
                "image_caption": "图1 容器示意图",
            }, ensure_ascii=False)

        with patch("course.oep_math.call_model_text", side_effect=_mock_math_gen), \
             patch("ai_assist.generate_image", side_effect=_fake_gen):
            ex = math_store.generate_exercise(
                "M01",
                profile={"protocol": "openai", "base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "sk-test-123456"},
                image_gen_profile=resolved,
            )
        assert len(captured_prompts) == 1 and "不要使用生图模型" in captured_prompts[0]
        assert called["n"] == 2
        assert ex.get("question_image_refs") and ex["question_image_refs"][0]["role"] == "question"
        q_sha = ex["question_image_refs"][0]["sha256"]
        assert q_sha in math_store.referenced_image_hashes()

        # 5. GaokaoBiologyStore.generate_exercise：生物同时有 diagram_spec 时不触发生图
        bio_store = GaokaoBiologyStore(tmp)
        bio_store.attach_media_store(media)
        bio_prompts = []

        def _mock_bio_gen(prof, sys_p, msgs, **kw):
            bio_prompts.append(msgs[0]["content"])
            return json.dumps({
                "question_type": "open_ended",
                "stem": "根据柱状图分析实验结果。",
                "diagram_spec": {"type": "bar_chart", "title": "对照", "y_label": "值", "bars": [{"label": "A", "value": 3}]},
                "image_prompt": "不应该被调用的图",
                "answer": "A组更高",
                "solution": "由柱状图可知。",
            }, ensure_ascii=False)

        with patch("course.gaokao_biology.call_model_text", side_effect=_mock_bio_gen), \
             patch("ai_assist.generate_image", side_effect=_fake_gen):
            bio_ex = bio_store.generate_exercise(ai_store, "B01")
        assert len(bio_prompts) == 1 and "不要使用生图模型" in bio_prompts[0]
        assert called["n"] == 2  # diagram_svg 已存在，必须跳过生图
        assert not bio_ex.get("question_image_refs")

        # 6. verify_and_correct_exercise 必须把题目配图发给独立验证模型
        verifier_seen = {}

        def _mock_verify(prof, sys_p, msgs, **kw):
            verifier_seen["sys"] = sys_p
            verifier_seen["content"] = msgs[0]["content"]
            return json.dumps({
                "valid": True,
                "stem": ex["stem"],
                "answer": ex["expected_answer"],
                "solution": ex["solution"],
            }, ensure_ascii=False)

        with patch("course.course_ai.call_model_text", side_effect=_mock_verify):
            v_res = verify_and_correct_exercise(
                {"protocol": "openai", "base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "sk-test-123456"},
                ex,
                subject="oep",
                media_store=media,
            )
        assert v_res["verified"] is True
        assert v_res["verification"]["image_seen"] is True
        assert isinstance(verifier_seen["content"], list)
        assert any(b.get("type") == "image_url" for b in verifier_seen["content"])
        assert "题目图" in verifier_seen["sys"]

        # 6b. P0: 配图题在检验模型无法看到图片时，绝不能标记为 verified
        with patch("course.course_ai.call_model_text", side_effect=_mock_verify) as m_blind:
            v_blind = verify_and_correct_exercise(
                {"protocol": "openai", "base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "sk-test-123456", "supports_vision": False},
                ex,
                subject="oep",
                media_store=media,
            )
            assert v_blind["verified"] is False
            assert v_blind["verification"]["status"] == "failed_unverified"
            assert v_blind["verification"]["image_seen"] is False
            assert v_blind["verification"]["error_kind"] == "vision_unavailable"
            assert m_blind.call_count == 0

        # 6c. P0: 检验模型调用时拒绝图片输入，配图题降级纯文本不得放行
        with patch("course.course_ai.call_model_text", side_effect=RuntimeError("HTTP 400: model does not support image_url")) as m_rej:
            v_rej = verify_and_correct_exercise(
                {"protocol": "openai", "base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "sk-test-123456"},
                ex,
                subject="oep",
                media_store=media,
            )
            assert v_rej["verified"] is False
            assert v_rej["verification"]["error_kind"] == "vision_unavailable"
            assert m_rej.call_count == 1

        # 6d. P1: 检验模型未返回独立答案时，禁止沿用原答案并通过验证
        def _mock_no_answer(prof, sys_p, msgs, **kw):
            return json.dumps({"valid": True, "stem": ex["stem"], "answer": "", "solution": "仅写了分析过程。"}, ensure_ascii=False)

        with patch("course.course_ai.call_model_text", side_effect=_mock_no_answer):
            v_no_ans = verify_and_correct_exercise(
                {"protocol": "openai", "base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "sk-test-123456"},
                ex,
                subject="oep",
                media_store=media,
            )
            assert v_no_ans["verified"] is False
            assert v_no_ans["verification"]["status"] == "failed_unverified"
            assert v_no_ans["verification"]["error_kind"] == "invalid_json"

        # 7. ask_teacher 必须把题目配图发给授课教师
        teacher_seen = {}

        def _mock_teacher(prof, sys_p, msgs, **kw):
            teacher_seen["content"] = msgs[-1]["content"]
            return "我看到题目图里的容器结构啦，先提示第一步！"

        with patch("course.course_ai.call_model_text", side_effect=_mock_teacher):
            t_res = ai_store.ask_teacher(
                course="oep",
                course_label="高考数学",
                prompt="这题怎么看图？",
                image_data=loaded_urls,
                image_metas=loaded_metas,
                image_refs=ex["question_image_refs"],
            )
        assert isinstance(teacher_seen["content"], list)
        assert any(b.get("type") == "image_url" for b in teacher_seen["content"])
        assert "附题目配图 1 张" in course_ai._format_image_refs_note(t_res["exchange"]["image_refs"])

        # 刷题本轮的题图不可降级为文字，即使拒图重试也不能无图批改。
        def _reject_image(prof, sys_p, msgs, **kw):
            assert isinstance(msgs[-1]["content"], list)
            raise RuntimeError("model does not support image_url")

        with patch("course.course_ai.call_model_text", side_effect=_reject_image) as reject:
            try:
                ai_store.ask_teacher(course="oep", course_label="高考数学", prompt="选 A", exercise_id=ex["id"],
                                     image_data=loaded_urls, image_metas=loaded_metas)
                raise AssertionError("主教师看不到图时不应继续判题")
            except RuntimeError as exc:
                assert reject.called and "image_url" in str(exc), exc

        # 8. grade_multimodal：题目配图排在学生作答图之前，且系统提示词明确区分
        grader_seen = {}

        def _mock_grader(prof, sys_p, prompt_text, images, image_metas, *, temperature=0.0, json_output=True):
            grader_seen["sys"] = sys_p
            grader_seen["prompt"] = prompt_text
            grader_seen["images"] = list(images)
            grader_seen["metas"] = list(image_metas or [])
            return json.dumps({
                "verdict": "PASS",
                "passed": True,
                "score": 100,
                "max_score": 100,
                "feedback": "ok",
            }, ensure_ascii=False)

        g_res = grade_multimodal(
            subject_id="oep",
            question_text=ex["stem"],
            expected_answer="42",
            images=[_TINY_PNG_URL],
            image_metas=[{"role": "answer", "page": 1, "note": ""}],
            question_images=loaded_urls,
            question_image_metas=loaded_metas,
            primary_profile={"id": "p1", "protocol": "openai", "model": "gpt-4o"},
            call_fn=_mock_grader,
        )
        assert g_res["passed"] is True
        assert len(grader_seen["images"]) == 2
        assert grader_seen["metas"][0]["role"] == "question"
        assert grader_seen["metas"][1]["role"] == "answer"
        assert "题目配图说明" in grader_seen["sys"]

        # 9. 纯文字作答提交（OEPMathStore.submit_exercise）也把题目配图发给 evaluator，且错题保留 question_image_refs
        eval_seen = {}

        def _mock_eval(prof, sys_p, msgs, **kw):
            eval_seen["sys"] = sys_p
            eval_seen["content"] = msgs[0]["content"]
            return "NEEDS_WORK\n再核对一次图中高度。"

        with patch("course.oep_math.call_model_text", side_effect=_mock_eval):
            sub_res = math_store.submit_exercise(
                "M01",
                answer="10",
                process="瞎猜的",
                exercise_id=ex["id"],
                evaluator_profile={"protocol": "openai", "base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "sk-test-123456"},
            )
        assert sub_res["is_correct"] is False
        assert isinstance(eval_seen["content"], list)
        assert any(b.get("type") == "image_url" for b in eval_seen["content"])
        assert "题目图" in eval_seen["sys"]
        wb = math_store.snapshot("oep")["wrong_book"]
        assert wb and wb[-1].get("question_image_refs") and wb[-1]["question_image_refs"][0]["sha256"] == q_sha

        # 10. dispute_exercise / _run_dispute_arbitration / arbitrate_dispute 必须把题目配图发给仲裁模型
        arb_seen = {}

        def _mock_arb(prof, sys_p, prompt_text, images, image_metas, *, temperature=0.0, json_output=True):
            arb_seen["sys"] = sys_p
            arb_seen["images"] = list(images)
            arb_seen["metas"] = list(image_metas or [])
            return json.dumps({
                "verdict": "NEEDS_WORK",
                "passed": False,
                "error_attribution": "student_error",
                "feedback": "看图确认原判无误。",
            }, ensure_ascii=False)

        with patch("course.vision_pipeline._invoke_with_circuit", side_effect=lambda p, s, u, imgs, metas, fn, temperature=0.0: (_mock_arb(p, s, u, imgs, metas), "")):
            arb_out = arbitrate_dispute(
                subject_id="oep",
                exercise=sub_res,
                arbiter_profile={"id": "arb", "protocol": "openai", "model": "gpt-4o"},
                dispute_reason="我觉得图上标的是 10",
                images=loaded_urls,
                image_metas=loaded_metas,
            )
        assert arb_out["ok"] is True
        assert "题目图" in arb_seen["sys"]
        assert len(arb_seen["images"]) == 1 and arb_seen["metas"][0]["role"] == "question"

        # 11. 配图截图文档模板的 CSS 百分号不能撞上 % 格式化，且必须真的把 HTML 交给截图器
        from types import SimpleNamespace
        from course.question_media_review import screenshot_diagram

        shot = {}

        def _fake_shot(html, width, height, prefix=""):
            shot["html"] = html
            shot["width"] = width
            shot["height"] = height
            shot["prefix"] = prefix
            return _TINY_PNG

        fake_mod = SimpleNamespace(screenshot_html=_fake_shot, last_error=lambda: "")
        svg = '<svg viewBox="0 0 800 400" xmlns="http://www.w3.org/2000/svg"><rect width="800" height="400" fill="#fff"/></svg>'
        with patch.dict(sys.modules, {"answer_images": fake_mod}):
            raw = screenshot_diagram(svg)
        assert raw == _TINY_PNG
        assert "width:100%" in shot["html"] and "max-height:" in shot["html"]
        assert "<svg" in shot["html"].lower()
        assert (shot["width"], shot["height"]) == (1100, 562)
        with patch.dict(sys.modules, {"answer_images": fake_mod}):
            screenshot_diagram(svg.replace('viewBox="0 0 800 400"', 'width="300" height="900" style="max-width:300px"'))
            assert (shot["width"], shot["height"]) == (549, 1600)
            assert "max-width:300px" not in shot["html"] and "getBBox" in shot["html"]

        # 多图逐张修正，未修的原图保持原位。末轮失败不能再重绘。
        from course.question_media_review import review_question_images
        profile = {"protocol": "openai", "model": "mock"}
        first = _TINY_PNG_URL
        draft = {"stem": "根据图示选择", "options": [{"label": "A", "text": "甲"}, "乙"],
                 "question_images": [first, first], "verified": True, "answer": "B"}
        issue = {"ok": False, "reason": "留白过多", "fix": {"image_index": 2, "diagram_svg": svg}}
        for approved in (False, True):
            calls, shots = [], []
            def inspect_images(prof, system, messages, **kw):
                content = messages[0]["content"]
                assert "留白" in system and "B. 乙" in content[-1]["text"] and "仅供核对）：B" in content[-1]["text"]
                assert len([x for x in content if x.get("type") == "image_url"]) == 2
                calls.append(content)
                return {"ok": True} if approved and len(calls) == 2 else issue

            result = review_question_images(draft, reviewer_profiles=[profile], call_fn=inspect_images,
                screenshot_fn=lambda s: shots.append(s) or _TINY_PNG + b"new")
            assert len(calls) == 2 and len(shots) == 1
            assert len(result["question_images"]) == 2 and result["question_images"][0] == first
            assert result["question_images"][1] != first and not result["verified"]
            assert result["image_verification"]["status"] == ("fixed" if approved else "failed_unverified")
        # 逆序修正多张引用图；复审必须保持原始顺序、图注和图数。
        ref_draft = {"stem": "图一与图二", "question_image_refs": [dict(r_ok[0], caption=c) for c in ("左图", "右图")]}
        fixes = [dict(issue["fix"], image_index=i) for i in (2, 1)]
        replies = iter([{"ok": False, "fix": fixes}, {"ok": True}])
        images = iter([_TINY_PNG + b"right", _TINY_PNG + b"left"])
        result = review_question_images(ref_draft, reviewer_profiles=[profile], media_store=media,
            call_fn=lambda *a, **kw: next(replies), screenshot_fn=lambda s: next(images))
        assert result["image_verification"]["status"] == "fixed", result
        assert [r["caption"] for r in result["question_image_refs"]] == ["左图", "右图"]
        assert [media.read_bytes(r["sha256"], kind="orig")[0][-4:] for r in result["question_image_refs"]] == [b"left", b"ight"]
        for invalid in ([fixes[0]] * 2, [dict(fixes[0], image_index=3)], [{"diagram_svg": svg}]):
            calls = []
            refused = review_question_images(draft, reviewer_profiles=[profile],
                call_fn=lambda *a, **kw: {"ok": False, "fix": invalid}, screenshot_fn=lambda s: calls.append(s))
            assert refused["image_verification"]["status"] == "failed_unverified" and not calls
        bad = dict(draft, question_images=[first, "缺图"])
        failed = review_question_images(bad, reviewer_profiles=[profile], call_fn=lambda *a, **kw: {"ok": True})
        assert failed["image_verification"]["status"] == "failed_unverified"
        for request in ({"diagram_spec": {"type": "unknown"}}, {"image_prompt": "画图"}):
            try:
                materialize_question_image(request, require_requested=True)
                raise AssertionError("不能将配图失败的题作为无图题交付")
            except RuntimeError:
                pass
        assert materialize_question_image({"diagram_spec": {}}, require_requested=True) == ([], [])

    print("question_image_check OK")


if __name__ == "__main__":
    main()
