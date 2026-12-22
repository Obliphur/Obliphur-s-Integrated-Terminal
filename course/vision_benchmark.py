# -*- coding: utf-8 -*-
"""六科高考视觉阅卷离线评测框架。

支持加载样本目录（每条样本包含图片与同主名 JSON 元数据），
统计五态准确率、拒判召回率、OCR 错判率、关键步骤 F1 与平均延迟，
并通过 run_benchmark(..., record_to=ai_store) 将各科得分写回模型路由表。
"""

from __future__ import annotations

import base64
import json
import os
import time
from typing import Any, Callable

from .grading_prompts import parse_grading_result
from .image_pipeline import mime_for_format, sniff_image_format

SUBJECTS: tuple[str, ...] = ("oep", "physics", "chemistry", "biology", "gaokao_english", "chinese")
IMAGE_EXTS: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
UNGRADED_VERDICTS: tuple[str, ...] = ("UNREADABLE", "CONFLICT", "QUESTION_INVALID")


def _encode_image_data_url(path: str) -> str:
    with open(path, "rb") as f:
        raw = f.read()
    fmt = sniff_image_format(raw)
    mime = mime_for_format(fmt)
    if not mime:
        ext = os.path.splitext(path)[1].lower()
        mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
            ".bmp": "image/bmp",
        }.get(ext, "image/png")
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def load_dataset(dataset_dir: str) -> list[dict[str, Any]]:
    """加载评测数据集目录中的样本（支持根目录或按学科子目录组织）。"""
    root = os.path.abspath(dataset_dir)
    if not os.path.isdir(root):
        raise FileNotFoundError(f"评测数据集目录不存在：{root}")
    samples: list[dict[str, Any]] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        files_lower = {name.lower(): name for name in filenames}
        for name in sorted(filenames):
            if not name.lower().endswith(".json"):
                continue
            meta_path = os.path.join(dirpath, name)
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(meta, dict):
                continue
            stem = os.path.splitext(name)[0]
            rel_parts = os.path.relpath(dirpath, root).split(os.sep)
            inferred_subject = rel_parts[0].lower() if rel_parts and rel_parts[0].lower() in SUBJECTS else "oep"

            image_paths: list[str] = []
            raw_imgs = meta.get("images")
            if isinstance(raw_imgs, list) and raw_imgs:
                for p in raw_imgs:
                    full = os.path.join(dirpath, str(p))
                    if os.path.isfile(full):
                        image_paths.append(full)
            elif meta.get("image"):
                full = os.path.join(dirpath, str(meta["image"]))
                if os.path.isfile(full):
                    image_paths.append(full)
            else:
                for ext in IMAGE_EXTS:
                    cand = files_lower.get((stem + ext).lower())
                    if cand:
                        image_paths.append(os.path.join(dirpath, cand))
                        break

            if not image_paths and not meta.get("image_data_urls"):
                continue

            expected_verdict = str(meta.get("expected_verdict") or meta.get("verdict") or "").strip().upper()
            if expected_verdict not in ("PASS", "NEEDS_WORK", "UNREADABLE", "CONFLICT", "QUESTION_INVALID"):
                if meta.get("expected_passed") is True:
                    expected_verdict = "PASS"
                elif meta.get("expected_passed") is False:
                    expected_verdict = "NEEDS_WORK"
                else:
                    expected_verdict = "PASS"

            samples.append({
                "id": str(meta.get("id") or stem),
                "subject": str(meta.get("subject") or inferred_subject).strip().lower(),
                "question_text": str(meta.get("question_text") or meta.get("stem") or "").strip(),
                "expected_answer": str(meta.get("expected_answer") or meta.get("answer") or "").strip(),
                "solution": str(meta.get("solution") or "").strip(),
                "user_answer": str(meta.get("user_answer") or "").strip(),
                "expected_verdict": expected_verdict,
                "expected_error_step": meta.get("expected_error_step"),
                "expected_key_steps": list(meta.get("expected_key_steps") or ()),
                "image_paths": image_paths,
                "image_data_urls": list(meta.get("image_data_urls") or ()),
            })
    return samples


def _step_f1(expected_steps: list[Any], pred_result: dict[str, Any]) -> float | None:
    exp = [str(s).strip().lower() for s in (expected_steps or ()) if str(s).strip()]
    if not exp:
        return None
    hay_parts = [
        str(pred_result.get("transcription") or ""),
        str(pred_result.get("feedback") or ""),
    ]
    fe = pred_result.get("first_error")
    if isinstance(fe, dict):
        hay_parts.append(str(fe.get("anchor_text") or ""))
        hay_parts.append(str(fe.get("visual_evidence") or ""))
    for ann in pred_result.get("annotations") or ():
        if isinstance(ann, dict):
            hay_parts.append(str(ann.get("text") or ""))
    hay = " ".join(hay_parts).lower()
    hits = sum(1 for kw in exp if kw in hay)
    precision = hits / max(1, len(exp))
    recall = hits / len(exp)
    if precision + recall == 0:
        return 0.0
    return round(2.0 * precision * recall / (precision + recall), 4)


def score_predictions(records: list[dict[str, Any]]) -> dict[str, Any]:
    """根据预测明细计算汇总指标与分科得分。"""
    total = len(records)
    if total == 0:
        return {
            "total": 0,
            "verdict_accuracy": 0.0,
            "abstention_recall": None,
            "ocr_error_rate": 0.0,
            "key_step_f1": None,
            "avg_latency_ms": 0.0,
            "by_subject": {},
        }

    correct = 0
    abstain_expected = 0
    abstain_hit = 0
    ocr_mistakes = 0
    f1_scores: list[float] = []
    latencies: list[float] = []
    by_subj_buckets: dict[str, list[dict[str, Any]]] = {}

    for rec in records:
        exp_v = str(rec.get("expected_verdict") or "").upper()
        pred_v = str(rec.get("predicted_verdict") or "").upper()
        subj = str(rec.get("subject") or "oep").lower()
        by_subj_buckets.setdefault(subj, []).append(rec)

        if pred_v == exp_v:
            correct += 1
        if exp_v in UNGRADED_VERDICTS:
            abstain_expected += 1
            if pred_v in UNGRADED_VERDICTS:
                abstain_hit += 1
        elif pred_v != exp_v and (rec.get("error_attribution") == "ocr_mistake" or pred_v in UNGRADED_VERDICTS):
            ocr_mistakes += 1

        if rec.get("step_f1") is not None:
            f1_scores.append(float(rec["step_f1"]))
        if rec.get("latency_ms") is not None:
            latencies.append(float(rec["latency_ms"]))

    by_subject: dict[str, dict[str, Any]] = {}
    for subj, rows in sorted(by_subj_buckets.items()):
        s_total = len(rows)
        s_ok = sum(1 for r in rows if str(r.get("predicted_verdict") or "").upper() == str(r.get("expected_verdict") or "").upper())
        s_f1 = [float(r["step_f1"]) for r in rows if r.get("step_f1") is not None]
        s_abs_exp = sum(1 for r in rows if str(r.get("expected_verdict") or "").upper() in UNGRADED_VERDICTS)
        s_abs_hit = sum(
            1 for r in rows
            if str(r.get("expected_verdict") or "").upper() in UNGRADED_VERDICTS
            and str(r.get("predicted_verdict") or "").upper() in UNGRADED_VERDICTS
        )
        s_acc = s_ok / s_total
        s_abs = (s_abs_hit / s_abs_exp) if s_abs_exp else s_acc
        # 综合分：以五态准确率为基石，兼顾拒判召回率与关键步骤覆盖
        composite = 0.65 * s_acc + 0.25 * s_abs + 0.10 * ((sum(s_f1) / len(s_f1)) if s_f1 else s_acc)
        by_subject[subj] = {
            "total": s_total,
            "verdict_accuracy": round(s_acc, 4),
            "abstention_recall": round(s_abs_hit / s_abs_exp, 4) if s_abs_exp else None,
            "key_step_f1": round(sum(s_f1) / len(s_f1), 4) if s_f1 else None,
            "score": round(max(0.0, min(1.0, composite)), 4),
        }

    return {
        "total": total,
        "verdict_accuracy": round(correct / total, 4),
        "abstention_recall": round(abstain_hit / abstain_expected, 4) if abstain_expected else None,
        "ocr_error_rate": round(ocr_mistakes / total, 4),
        "key_step_f1": round(sum(f1_scores) / len(f1_scores), 4) if f1_scores else None,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "by_subject": by_subject,
    }


def run_benchmark(
    dataset: str | list[dict[str, Any]],
    profile: dict[str, Any],
    *,
    call_fn: Callable[..., str] | None = None,
    record_to: Any = None,
    profile_id: str = "",
) -> dict[str, Any]:
    """执行六科视觉阅卷基准评测。

    `call_fn` 若提供，签名为 (profile, system, prompt_text, images, image_metas, **kw) -> str，
    供离线单测或回放使用；省略时走真实 `vision_pipeline.grade_multimodal`。
    `record_to` 若为 CourseAIStore 实例且能确定 profile_id，会自动写回分科视觉得分。
    """
    from .vision_pipeline import grade_multimodal

    samples = load_dataset(dataset) if isinstance(dataset, str) else list(dataset or ())
    records: list[dict[str, Any]] = []

    for sample in samples:
        images = list(sample.get("image_data_urls") or ())
        if not images:
            images = [_encode_image_data_url(p) for p in (sample.get("image_paths") or ())]
        t0 = time.monotonic()
        res = grade_multimodal(
            subject_id=str(sample.get("subject") or "oep"),
            question_text=str(sample.get("question_text") or ""),
            expected_answer=str(sample.get("expected_answer") or ""),
            solution=str(sample.get("solution") or ""),
            user_answer=str(sample.get("user_answer") or ""),
            images=images,
            primary_profile=profile,
            call_fn=call_fn,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        if not res.get("verdict"):
            parsed = parse_grading_result(str(res.get("raw") or ""))
            pred_v = parsed["verdict"]
        else:
            pred_v = str(res["verdict"]).upper()

        records.append({
            "id": str(sample.get("id") or ""),
            "subject": str(sample.get("subject") or "oep"),
            "expected_verdict": str(sample.get("expected_verdict") or "").upper(),
            "predicted_verdict": pred_v,
            "error_attribution": str(res.get("error_attribution") or ""),
            "step_f1": _step_f1(sample.get("expected_key_steps") or [], res),
            "latency_ms": int(res.get("latency_ms") if res.get("latency_ms") is not None else latency_ms),
            "trace_id": str(res.get("trace_id") or ""),
        })

    summary = score_predictions(records)
    summary["model"] = str((profile or {}).get("model") or "")
    summary["records"] = records

    pid = str(profile_id or (profile or {}).get("id") or (profile or {}).get("config_id") or "").strip()
    if record_to is not None and pid and hasattr(record_to, "record_model_vision_score"):
        for subj, sinfo in summary["by_subject"].items():
            record_to.record_model_vision_score(pid, subj, float(sinfo["score"]))
    return summary
