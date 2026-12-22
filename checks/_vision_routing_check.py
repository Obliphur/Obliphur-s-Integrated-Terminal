# -*- coding: utf-8 -*-
"""视觉阅卷路由、双路转录/盲评、仲裁与离线基准评测自检脚本（全程离线）。"""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import zlib
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from course.attempt_media import AttemptMediaStore, MediaCorruptError
from course.course_ai import CourseAIStore
from course.grading_prompts import (
    IMAGE_ROLES,
    SUB_TAGS,
    VERDICTS,
    build_grading_system_prompt,
    normalize_submission_images,
    parse_grading_result,
    resolve_image_refs,
)
from course.image_pipeline import (
    PROTOCOL_IMAGE_BUDGETS,
    get_image_dimensions,
    mime_for_format,
    parse_exif_orientation,
    prepare_grade_image,
    sniff_image_format,
    strip_jpeg_metadata,
)
from course.vision_benchmark import load_dataset, run_benchmark, score_predictions
from course.vision_pipeline import (
    arbitrate_dispute,
    check_vision_profile,
    clear_vision_circuit,
    grade_multimodal,
    is_high_risk_submission,
    is_vision_circuit_open,
    mark_vision_rejected,
    pick_heterogeneous_pair,
    recent_traces,
    transcribe_dual,
)


def _make_png(width: int = 8, height: int = 6, color: tuple[int, int, int] = (240, 240, 240)) -> bytes:
    """生成最小合法 RGB PNG 字节，不依赖第三方库。"""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(color) * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def _png_data_url(width: int = 8, height: int = 6, color: tuple[int, int, int] = (240, 240, 240)) -> str:
    return "data:image/png;base64," + base64.b64encode(_make_png(width, height, color)).decode("ascii")


def _make_jpeg_with_exif_orientation(orientation: int = 6) -> bytes:
    """构造含 APP1 Exif Orientation 与 COM 注释段的最小 JPEG 字节，用于解析和剥离校验。"""
    # TIFF 小端头 + 1 个 IFD 项 (0x0112 Orientation)
    tiff = (
        b"II"
        + struct.pack("<HI", 42, 8)
        + struct.pack("<H", 1)
        + struct.pack("<HHII", 0x0112, 3, 1, orientation)
        + struct.pack("<I", 0)
    )
    app1_payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(app1_payload) + 2) + app1_payload
    com_payload = b"GPS=SECRET"
    com = b"\xff\xfe" + struct.pack(">H", len(com_payload) + 2) + com_payload
    # 最小 SOF0 (10x20) + SOS + EOI
    sof0_payload = struct.pack(">BHHB", 8, 20, 10, 1) + b"\x01\x11\x00"
    sof0 = b"\xff\xc0" + struct.pack(">H", len(sof0_payload) + 2) + sof0_payload
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x00"
    return b"\xff\xd8" + app1 + com + sof0 + sos + b"\xff\xd9"


def test_image_pipeline_and_media_store():
    png = _make_png(12, 8)
    assert sniff_image_format(png) == "png"
    assert mime_for_format("png") == "image/png"
    assert get_image_dimensions(png) == (12, 8)

    jpg = _make_jpeg_with_exif_orientation(6)
    assert sniff_image_format(jpg) == "jpeg"
    assert parse_exif_orientation(jpg) == 6
    assert get_image_dimensions(jpg) == (10, 20)
    stripped = strip_jpeg_metadata(jpg)
    assert b"Exif" not in stripped and b"GPS=SECRET" not in stripped
    assert parse_exif_orientation(stripped) == 1

    out_b, out_m, meta = prepare_grade_image(png, "image/png", protocol="anthropic", image_count=2)
    assert out_b == png and out_m == "image/png"
    assert meta["protocol"] == "anthropic" and meta["budget_bytes"] <= PROTOCOL_IMAGE_BUDGETS["anthropic"]["max_bytes"]

    with tempfile.TemporaryDirectory() as td:
        store = AttemptMediaStore(td)
        rec = store.put_bytes(png, "image/png", meta={"role": "answer"})
        sha = rec["sha256"]
        assert len(sha) == 64 and store.has_blob(sha, kind="orig")
        got, got_mime = store.read_bytes(sha, kind="orig")
        assert got == png and got_mime == "image/png"
        # 去重写入返回同一 sha256
        rec2 = store.put_bytes(png, "image/png")
        assert rec2["sha256"] == sha

        ann = store.save_annotation(sha, {"svg": "<svg></svg>", "note": "首错"})
        assert ann["note"] == "首错"
        loaded = store.get_annotation(sha)
        assert loaded and loaded["svg"] == "<svg></svg>"

        urls, metas, hashes = resolve_image_refs([{"sha256": sha, "role": "draft", "page": 1}], store)
        assert len(urls) == 1 and metas[0]["role"] == "draft" and hashes == [sha[:16]]

        # 单图损坏仅抛 MediaCorruptError，不触发全局清库
        orig_path = os.path.join(store.root, rec["orig_rel"])
        with open(orig_path, "wb") as f:
            f.write(b"CORRUPTED")
        try:
            store.read_bytes(sha, kind="orig")
            raise AssertionError("损坏图片应抛 MediaCorruptError")
        except MediaCorruptError:
            pass
        assert sha in store.missing_refs([sha])


def test_prompts_and_parser():
    for sid in ("oep", "physics", "chemistry", "biology", "gaokao_english", "chinese"):
        sys_p = build_grading_system_prompt(sid, has_images=True, two_stage=True, is_retry_comparison=True)
        assert "UNREADABLE" in sys_p and "CONFLICT" in sys_p and "防注入" in sys_p
        assert "上次原图" in sys_p and "两阶段核对" in sys_p

    # 低置信度且未人工确认时强行拒判
    low = parse_grading_result(json.dumps({
        "verdict": "PASS",
        "passed": True,
        "transcription_confidence": "low",
        "feedback": "疑似正确",
        "competency_evidence": [{"ability_id": "a1", "passed": True}],
    }))
    assert low["verdict"] == "UNREADABLE" and low["passed"] is None
    assert "模糊待核" in low["sub_tags"] and low["competency_evidence"] == []

    # 人工确认后允许放行
    confirmed = parse_grading_result(json.dumps({
        "verdict": "PASS",
        "passed": True,
        "transcription_confidence": "low",
        "feedback": "确认后正确",
    }), confirmed_transcription=True)
    assert confirmed["verdict"] == "PASS" and confirmed["passed"] is True

    # CONFLICT 与 QUESTION_INVALID 强制 passed=None
    for v in ("CONFLICT", "QUESTION_INVALID"):
        r = parse_grading_result(json.dumps({"verdict": v, "passed": False, "feedback": "需核查"}))
        assert r["verdict"] == v and r["passed"] is None

    # normalize_submission_images 保序校验与超限拦截
    u1, u2 = _png_data_url(8, 6, (10, 20, 30)), _png_data_url(8, 6, (40, 50, 60))
    urls, metas, hashes = normalize_submission_images([u1, u2], image_meta=[{"role": "answer"}, {"role": "draft"}])
    assert len(urls) == 2 and metas[1]["role"] == "draft" and hashes[0] != hashes[1]
    assert set(IMAGE_ROLES) >= {"answer", "draft", "diagram"}
    assert set(VERDICTS) == {"PASS", "NEEDS_WORK", "UNREADABLE", "CONFLICT", "QUESTION_INVALID"}
    assert "模糊待核" in SUB_TAGS
    try:
        normalize_submission_images([u1] * 7)
        raise AssertionError("超过 6 张应抛 ValueError")
    except ValueError:
        pass


def test_heterogeneous_routing_and_circuit():
    clear_vision_circuit()
    p_gpt = {"id": "p1", "protocol": "openai", "base_url": "https://a.invalid", "model": "gpt-4o", "api_key": "k1"}
    p_gpt2 = {"id": "p2", "protocol": "openai", "base_url": "https://a.invalid", "model": "gpt-4.1", "api_key": "k2"}
    p_claude = {"id": "p3", "protocol": "anthropic", "base_url": "https://b.invalid", "model": "claude-sonnet-4", "api_key": "k3"}
    p_novis = {"id": "p4", "protocol": "openai", "base_url": "https://c.invalid", "model": "text-only", "api_key": "k4", "supports_vision": False}

    ok, _ = check_vision_profile(p_novis)
    assert not ok
    a, b, fallback = pick_heterogeneous_pair([p_novis, p_gpt, p_gpt2, p_claude])
    assert not fallback and a["id"] == "p1" and b["id"] == "p3"

    # 拒图熔断后跳过该模型
    key_gpt = f"{p_gpt['id']}|{p_gpt['protocol']}|{p_gpt['base_url']}|{p_gpt['model']}"
    mark_vision_rejected(key_gpt, ttl_seconds=120)
    assert is_vision_circuit_open(key_gpt)
    a2, b2, fallback2 = pick_heterogeneous_pair([p_gpt, p_claude])
    assert fallback2 and a2["id"] == "p3" and b2 is None
    clear_vision_circuit()

    # 实际调用抛出不支持图片错误时自动熔断并切换到备用模型
    img = _png_data_url()
    seen_models: list[str] = []

    def _call_reject_first(prof, system, prompt, images, metas, **kw):
        seen_models.append(prof["model"])
        if prof["model"] == "gpt-4o":
            raise RuntimeError("This model does not support image input")
        return json.dumps({"verdict": "PASS", "passed": True, "confidence": 0.9, "feedback": "备路通过"})

    res = grade_multimodal(
        subject_id="oep",
        question_text="求 1+1",
        expected_answer="2",
        images=[img],
        primary_profile=p_gpt,
        secondary_profiles=[p_claude],
        call_fn=_call_reject_first,
    )
    assert res["verdict"] == "PASS" and res["single_model_fallback"] is True
    assert is_vision_circuit_open(key_gpt)
    clear_vision_circuit()

    assert is_high_risk_submission("physics", {"stem": "请画出滑块受力图", "question_type": "open_ended"}, 1)
    assert is_high_risk_submission("oep", {"stem": "简单计算"}, 3)


def test_transcribe_dual_and_arbitration():
    img = _png_data_url()
    p1 = {"id": "m1", "protocol": "openai", "base_url": "https://a.invalid", "model": "gpt-4o", "api_key": "k"}
    p2 = {"id": "m2", "protocol": "anthropic", "base_url": "https://b.invalid", "model": "claude-sonnet-4", "api_key": "k"}
    p_arb = {"id": "m3", "protocol": "gemini", "base_url": "https://c.invalid", "model": "gemini-2.5-pro", "api_key": "k"}

    # 双路转录一致 -> consensus
    tr_ok = transcribe_dual(
        [img], "oep", [p1, p2],
        call_fn=lambda *a, **k: json.dumps({
            "pages": [{"page": 1, "formal_text": "x=2", "uncertain_spans": []}],
            "recognized_answer": "x = 2",
            "raw_markdown_latex": "x=2",
            "confidence": "high",
            "readability": "clear",
        }),
    )
    assert tr_ok["status"] == "consensus" and not tr_ok["single_model_fallback"]

    # 双路转录分歧 -> needs_user_confirm
    tr_diff = transcribe_dual(
        [img], "oep", [p1, p2],
        call_fn=lambda prof, *a, **k: json.dumps({
            "pages": [{"page": 1, "formal_text": "x=2" if prof["id"] == "m1" else "x=-2"}],
            "recognized_answer": "2" if prof["id"] == "m1" else "-2",
            "raw_markdown_latex": "x=2" if prof["id"] == "m1" else "x=-2",
            "confidence": "high",
            "readability": "clear",
        }),
    )
    assert tr_diff["status"] == "needs_user_confirm" and tr_diff["alt_transcript"] is not None

    # 双路盲评一致 -> agreed
    def _agree(prof, system, prompt, images, metas, **kw):
        return json.dumps({
            "verdict": "PASS", "passed": True, "confidence": 0.92,
            "score": 10, "max_score": 10, "feedback": "完整正确",
            "annotations": [{"kind": "correct_tick", "bbox": [0.1, 0.2, 0.3, 0.3], "text": "✓"}],
        })

    g_agree = grade_multimodal(
        subject_id="oep", question_text="解方程", expected_answer="2",
        images=[img], primary_profile=p1, secondary_profiles=[p2], call_fn=_agree,
    )
    assert g_agree["consensus_state"] == "agreed" and not g_agree["arbitrated"]

    # 双路盲评冲突 -> 触发匿名仲裁并记录 error_attribution
    def _conflict(prof, system, prompt, images, metas, **kw):
        if "匿名评阅" in prompt:
            assert "gpt-4o" not in prompt and "claude-sonnet-4" not in prompt
            return json.dumps({
                "verdict": "NEEDS_WORK", "passed": False, "confidence": 0.95,
                "error_attribution": "ocr_mistake", "resolution_reason": "原图负号清晰",
                "feedback": "应为 -2",
            })
        if prof["id"] == "m1":
            return json.dumps({"verdict": "PASS", "passed": True, "confidence": 0.88, "feedback": "看成 2"})
        return json.dumps({"verdict": "NEEDS_WORK", "passed": False, "confidence": 0.9, "feedback": "实为 -2"})

    g_arb = grade_multimodal(
        subject_id="oep", question_text="解方程", expected_answer="-2",
        images=[img], primary_profile=p1, secondary_profiles=[p2], arbiter_profile=p_arb, call_fn=_conflict,
    )
    assert g_arb["consensus_state"] == "arbitrated" and g_arb["arbitrated"] is True
    assert g_arb["error_attribution"] == "ocr_mistake" and g_arb["verdict"] == "NEEDS_WORK"
    assert any(t["trace_id"] == g_arb["trace_id"] for t in recent_traces(10))

    # 仲裁失败 -> 保守返回 UNREADABLE
    def _arb_fail(prof, system, prompt, images, metas, **kw):
        if "匿名评阅" in prompt:
            raise RuntimeError("arbiter down")
        v = "PASS" if prof["id"] == "m1" else "NEEDS_WORK"
        return json.dumps({"verdict": v, "passed": (v == "PASS"), "confidence": 0.9, "feedback": v})

    g_fail = grade_multimodal(
        subject_id="oep", question_text="解方程", expected_answer="-2",
        images=[img], primary_profile=p1, secondary_profiles=[p2], arbiter_profile=p_arb, call_fn=_arb_fail,
    )
    assert g_fail["verdict"] == "UNREADABLE" and g_fail["passed"] is None
    assert g_fail["consensus_state"] == "disagreed_unverified"

    # 异议终审仲裁
    disp = arbitrate_dispute(
        subject_id="physics",
        exercise={"stem": "t", "expected_answer": "5 m/s", "is_correct": False},
        arbiter_profile=p_arb,
        dispute_reason="我写了 5m/s",
        images=[img],
        call_fn=lambda *a, **k: json.dumps({
            "verdict": "PASS", "passed": True,
            "error_attribution": "ocr_mistake", "feedback": "确系识别漏读单位",
        }),
    )
    assert disp["ok"] is True and disp["verdict"] == "PASS" and disp["error_attribution"] == "ocr_mistake"


def test_benchmark_and_score_writeback():
    with tempfile.TemporaryDirectory() as td:
        math_dir = os.path.join(td, "oep")
        os.makedirs(math_dir)
        img_bytes = _make_png(16, 12)
        with open(os.path.join(math_dir, "s1.png"), "wb") as f:
            f.write(img_bytes)
        with open(os.path.join(math_dir, "s1.json"), "w", encoding="utf-8") as f:
            json.dump({
                "id": "m_s1",
                "subject": "oep",
                "question_text": "求导 f(x)=x^2",
                "expected_answer": "2x",
                "expected_verdict": "PASS",
                "expected_key_steps": ["2x"],
            }, f, ensure_ascii=False)
        with open(os.path.join(math_dir, "s2.png"), "wb") as f:
            f.write(img_bytes)
        with open(os.path.join(math_dir, "s2.json"), "w", encoding="utf-8") as f:
            json.dump({
                "id": "m_s2",
                "subject": "physics",
                "question_text": "模糊受力图",
                "expected_verdict": "UNREADABLE",
            }, f, ensure_ascii=False)

        loaded = load_dataset(td)
        assert len(loaded) == 2

        ai_store = CourseAIStore(td)
        ai_store.save_profile(
            label="评测视觉",
            protocol="openai",
            base_url="https://example.invalid",
            model="gpt-4o",
            api_key="dummy",
        )
        prof = ai_store.public_model_config()["profiles"][0]
        pid = prof["id"]

        def _fake_eval(profile, system, prompt, images, metas, **kw):
            if "模糊" in prompt:
                return json.dumps({"verdict": "UNREADABLE", "passed": None, "feedback": "箭头模糊"})
            return json.dumps({"verdict": "PASS", "passed": True, "transcription": "f'(x)=2x", "feedback": "求导正确 2x"})

        summary = run_benchmark(td, {"id": pid, "protocol": "openai", "base_url": "https://example.invalid", "model": "gpt-4o", "api_key": "dummy"}, call_fn=_fake_eval, record_to=ai_store)
        assert summary["total"] == 2
        assert summary["verdict_accuracy"] == 1.0
        assert summary["abstention_recall"] == 1.0
        assert summary["key_step_f1"] == 1.0
        assert "oep" in summary["by_subject"] and "physics" in summary["by_subject"]

        saved_prof = next(p for p in ai_store._state["models"]["profiles"] if p["id"] == pid)
        assert saved_prof["vision_score_by_subject"]["oep"] == 1.0
        assert saved_prof["vision_score_by_subject"]["physics"] == 1.0

        # score_predictions 单独测试 OCR 错判率
        s_bad = score_predictions([
            {"subject": "chemistry", "expected_verdict": "NEEDS_WORK", "predicted_verdict": "UNREADABLE", "latency_ms": 120},
            {"subject": "chemistry", "expected_verdict": "PASS", "predicted_verdict": "PASS", "latency_ms": 80},
        ])
        assert s_bad["verdict_accuracy"] == 0.5 and s_bad["ocr_error_rate"] == 0.5 and s_bad["avg_latency_ms"] == 100.0


def main() -> None:
    test_image_pipeline_and_media_store()
    test_prompts_and_parser()
    test_heterogeneous_routing_and_circuit()
    test_transcribe_dual_and_arbitration()
    test_benchmark_and_score_writeback()
    print("_vision_routing_check OK")


if __name__ == "__main__":
    main()
