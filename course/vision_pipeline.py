# -*- coding: utf-8 -*-
"""多模型视觉阅卷与仲裁流水线：异构双路转录/盲评、拒图熔断、随机去偏仲裁与可观测追踪。"""

from __future__ import annotations

import json
import random
import re
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .grading_prompts import (
    build_grading_system_prompt,
    build_transcription_prompt,
    parse_grading_result,
    parse_transcription_result,
)

# 拒图熔断缓存：profile_key -> expire_monotonic
_CIRCUIT_LOCK = threading.Lock()
_VISION_CIRCUIT: dict[str, float] = {}
_CIRCUIT_TTL_SECONDS = 30 * 60

# 内存诊断追踪环形日志
_TRACE_LOCK = threading.Lock()
_RECENT_TRACES: deque[dict[str, Any]] = deque(maxlen=60)

_HIGH_RISK_RE = re.compile(
    r"证明|求证|压轴|导数|圆锥曲线|受力|电路|电磁|实验设计|误差|有机|合成|推断|流程|"
    r"遗传|系谱|电泳|作文|读后续写|概要写作|应用文|默写|翻译|键线式",
    re.I,
)


def _profile_key(profile: dict[str, Any] | None) -> str:
    if not isinstance(profile, dict):
        return ""
    return "|".join([
        str(profile.get("config_id") or profile.get("id") or ""),
        str(profile.get("protocol") or ""),
        str(profile.get("base_url") or ""),
        str(profile.get("model") or ""),
    ])


def _profile_family(profile: dict[str, Any] | None) -> str:
    if not isinstance(profile, dict):
        return ""
    fam = str(profile.get("family") or "").strip().lower()
    if fam and fam != "other":
        return fam
    model = str(profile.get("model") or "").strip().lower()
    if "claude" in model or "anthropic" in model:
        return "claude"
    if "gemini" in model:
        return "gemini"
    if "gpt-" in model or re.match(r"^o[134](?:$|-)", model):
        return "chatgpt"
    if "deepseek" in model:
        return "deepseek"
    if "qwen" in model:
        return "qwen"
    if "glm" in model or "zhipu" in model:
        return "zhipu"
    return str(profile.get("protocol") or "unknown").lower() + ":" + (model.split("-")[0] if model else "x")


def check_vision_profile(profile: dict[str, Any] | None) -> tuple[bool, str]:
    """检查模型配置是否允许发送图片（显式不支持或处于拒图熔断期时拦截）。"""
    if not isinstance(profile, dict) or not profile:
        return False, "未配置可用的视觉模型"
    sv = profile.get("supports_vision")
    if sv is False or str(sv or "").strip().lower() in ("no", "false", "0"):
        return False, f"模型 {profile.get('model') or profile.get('label') or ''} 已标记为不支持视觉输入"
    key = _profile_key(profile)
    if key and is_vision_circuit_open(key):
        return False, f"模型 {profile.get('model') or profile.get('label') or ''} 近期拒收图片，已临时熔断"
    return True, ""


def mark_vision_rejected(profile_key: str, *, ttl_seconds: int = _CIRCUIT_TTL_SECONDS) -> None:
    if not profile_key:
        return
    with _CIRCUIT_LOCK:
        _VISION_CIRCUIT[profile_key] = time.monotonic() + max(60, int(ttl_seconds))


def is_vision_circuit_open(profile_key: str) -> bool:
    if not profile_key:
        return False
    now = time.monotonic()
    with _CIRCUIT_LOCK:
        exp = _VISION_CIRCUIT.get(profile_key, 0.0)
        if exp <= now:
            _VISION_CIRCUIT.pop(profile_key, None)
            return False
        return True


def clear_vision_circuit() -> None:
    with _CIRCUIT_LOCK:
        _VISION_CIRCUIT.clear()


def _is_vision_error(exc: Exception | str) -> bool:
    msg = str(exc or "")
    try:
        from ai_assist.request_policy import is_vision_rejected
        if is_vision_rejected(msg):
            return True
    except Exception:
        pass
    return bool(re.search(
        r"(?:does not support|not support|unsupported).{0,24}(?:image|vision|multimodal|media)|"
        r"image_url.{0,20}(?:not supported|invalid|unexpected)|不支持.{0,8}(?:图片|视觉|多模态)",
        msg,
        re.I,
    ))


def pick_heterogeneous_pair(
    candidates: list[dict[str, Any]] | tuple[dict[str, Any], ...],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, bool]:
    """从候选视觉模型池中优先选取跨家族异构双路；返回 (primary, secondary, single_model_fallback)。"""
    usable: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for p in candidates or ():
        if not isinstance(p, dict) or not p:
            continue
        ok, _ = check_vision_profile(p)
        if not ok:
            continue
        pk = _profile_key(p)
        if pk and pk in seen_keys:
            continue
        seen_keys.add(pk)
        usable.append(p)
    if not usable:
        return None, None, True
    if len(usable) == 1:
        return usable[0], None, True
    primary = usable[0]
    pfam = _profile_family(primary)
    secondary = next((p for p in usable[1:] if _profile_family(p) != pfam), None)
    if secondary is None:
        # 同家族不同模型仍比单路好，但尽量避开同一 model
        pmodel = str(primary.get("model") or "").lower()
        secondary = next((p for p in usable[1:] if str(p.get("model") or "").lower() != pmodel), None)
    if secondary is None:
        return primary, None, True
    return primary, secondary, False


def is_high_risk_submission(
    subject_id: str,
    exercise: dict[str, Any] | None,
    image_count: int = 0,
    user_text: str = "",
) -> bool:
    """判定是否属于高风险主观/视觉复杂题（推荐两阶段核对与异构双路）。"""
    del user_text
    if image_count >= 3:
        return True
    ex = exercise if isinstance(exercise, dict) else {}
    qtype = str(ex.get("question_type") or "").strip().lower()
    if qtype == "open_ended" and str(subject_id or "").lower() in ("oep", "physics", "chemistry", "chinese", "gaokao_english"):
        return True
    stem = str(ex.get("stem") or "")
    if _HIGH_RISK_RE.search(stem):
        return True
    try:
        if int(ex.get("difficulty") or 0) >= 70:
            return True
    except (TypeError, ValueError):
        pass
    return False


def _record_trace(trace: dict[str, Any]) -> None:
    with _TRACE_LOCK:
        _RECENT_TRACES.append(dict(trace))


def recent_traces(limit: int = 50) -> list[dict[str, Any]]:
    n = max(1, min(60, int(limit or 50)))
    with _TRACE_LOCK:
        items = list(_RECENT_TRACES)[-n:]
    items.reverse()
    return items


def _default_call_model(
    profile: dict[str, Any],
    system: str,
    prompt_text: str,
    images: list[str],
    image_metas: list[dict[str, Any]] | None = None,
    *,
    temperature: float = 0.0,
    json_output: bool = True,
) -> str:
    from .course_ai import _build_image_user_content, call_model_text
    prof = dict(profile)
    prof["_strict_vision"] = True
    prof["_has_images"] = bool(images)
    prof["_temperature_override"] = temperature
    if images:
        content = _build_image_user_content(
            prof,
            images,
            prompt_text,
            image_metas=image_metas,
            label_pages=True,
            max_images=max(10, len(images)),
        )
    else:
        content = prompt_text
    return call_model_text(prof, system, [{"role": "user", "content": content}], json_output=json_output)


def _norm_compare_text(s: str) -> str:
    # 基因型、化学式和变量名的大小写会改变含义。
    t = re.sub(r"\s+", "", str(s or ""))
    t = t.replace("，", ",").replace("；", ";").replace("。", ".").replace("$", "")
    return t


def _invoke_with_circuit(
    profile: dict[str, Any],
    system: str,
    prompt_text: str,
    images: list[str],
    image_metas: list[dict[str, Any]] | None,
    call_fn: Callable[..., str] | None,
    *,
    temperature: float = 0.0,
) -> tuple[str | None, str]:
    ok, reason = check_vision_profile(profile)
    if images and not ok:
        return None, reason
    fn = call_fn or _default_call_model
    try:
        raw = fn(profile, system, prompt_text, images, image_metas, temperature=temperature, json_output=True)
        return str(raw or ""), ""
    except Exception as exc:
        if images and _is_vision_error(exc):
            mark_vision_rejected(_profile_key(profile))
        return None, str(exc).strip()[:200]


def _pick_working_candidates(
    primary: dict[str, Any] | None,
    secondaries: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    pool: list[dict[str, Any]] = []
    if isinstance(primary, dict) and primary:
        pool.append(primary)
    for p in secondaries or ():
        if isinstance(p, dict) and p:
            pool.append(p)
    return pool


def transcribe_dual(
    images: list[str],
    subject_id: str,
    readers: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    metas: list[dict[str, Any]] | None = None,
    call_fn: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """双路独立视觉转录：完全一致直接共识，存在差异或存疑标 needs_user_confirm。"""
    t0 = time.monotonic()
    system = build_transcription_prompt(subject_id)
    user_prompt = "请按页面顺序忠实转录学生作答图片中的全部正式作答内容与关键图元。"
    r1, r2, single = pick_heterogeneous_pair(list(readers or ()))
    if not r1:
        return {
            "status": "failed",
            "error": "没有可用的视觉转录模型，请检查模型配置。",
            "recognized_answer": "",
            "raw_markdown_latex": "",
            "uncertain_spans": [],
            "pages": [],
            "models": [],
            "latency_ms": int((time.monotonic() - t0) * 1000),
        }

    def _run(prof: dict[str, Any]):
        raw, err = _invoke_with_circuit(prof, system, user_prompt, images, metas, call_fn, temperature=0.0)
        if raw is None:
            return None, err, prof
        return parse_transcription_result(raw), "", prof

    active = [r1] + ([r2] if r2 else [])
    results: list[tuple[dict[str, Any] | None, str, dict[str, Any]]] = []
    if len(active) == 2:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(_run, p) for p in active]
            results = [f.result() for f in futs]
    else:
        results = [_run(r1)]

    good = [(res, prof) for res, _err, prof in results if res is not None]
    if not good:
        errs = [e for _r, e, _p in results if e]
        return {
            "status": "failed",
            "error": "；".join(errs) or "视觉转录失败。",
            "recognized_answer": "",
            "raw_markdown_latex": "",
            "uncertain_spans": [],
            "pages": [],
            "models": [str(p.get("model") or "") for p in active],
            "latency_ms": int((time.monotonic() - t0) * 1000),
        }

    p0 = good[0][0]
    models_used = [str(p.get("model") or "") for _r, p in good]
    latency_ms = int((time.monotonic() - t0) * 1000)

    if any(r.get("readability") == "unreadable" for r, _p in good):
        return {
            **p0,
            "status": "unreadable",
            "single_model_fallback": len(good) < 2 or single,
            "models": models_used,
            "latency_ms": latency_ms,
        }

    if len(good) == 1:
        status = "needs_user_confirm" if (p0.get("confidence") == "low" or p0.get("uncertain_spans")) else "consensus"
        return {
            **p0,
            "status": status,
            "single_model_fallback": True,
            "models": models_used,
            "latency_ms": latency_ms,
        }

    p1 = good[1][0]
    a0 = _norm_compare_text(p0.get("recognized_answer") or "")
    a1 = _norm_compare_text(p1.get("recognized_answer") or "")
    t0_txt = _norm_compare_text(p0.get("raw_markdown_latex") or "")
    t1_txt = _norm_compare_text(p1.get("raw_markdown_latex") or "")
    all_uncertain = list(dict.fromkeys([*(p0.get("uncertain_spans") or []), *(p1.get("uncertain_spans") or [])]))
    agreed = (a0 == a1) and (t0_txt == t1_txt) and not all_uncertain
    return {
        **p0,
        "status": "consensus" if agreed else "needs_user_confirm",
        "single_model_fallback": False,
        "alt_transcript": p1 if not agreed else None,
        "uncertain_spans": all_uncertain,
        "models": models_used,
        "latency_ms": latency_ms,
    }


def _needs_arbitration(r1: dict[str, Any], r2: dict[str, Any]) -> tuple[bool, str]:
    if r1["verdict"] != r2["verdict"]:
        return True, f"判定冲突（{r1['verdict']} vs {r2['verdict']}）"
    if r1["verdict"] in ("UNREADABLE", "CONFLICT", "QUESTION_INVALID"):
        return True, f"存在不可判定状态（{r1['verdict']}）"
    if float(r1.get("confidence") or 0) < 0.75 or float(r2.get("confidence") or 0) < 0.75:
        return True, "存在低置信度判分"
    s1, s2 = r1.get("score"), r2.get("score")
    ms = r1.get("max_score") or r2.get("max_score")
    if isinstance(s1, (int, float)) and isinstance(s2, (int, float)):
        tol = max(1.0, float(ms) * 0.1) if isinstance(ms, (int, float)) and ms > 0 else 1.0
        if abs(float(s1) - float(s2)) > tol:
            return True, f"分差超过阈值（{s1} vs {s2}）"
    fe1 = (r1.get("first_error") or {}).get("step_index")
    fe2 = (r2.get("first_error") or {}).get("step_index")
    if fe1 and fe2 and fe1 != fe2:
        return True, f"首错步骤不一致（步骤 {fe1} vs {fe2}）"
    return False, ""


def _build_user_prompt(
    question_text: str,
    expected_answer: str,
    solution: str,
    user_answer: str,
    user_process: str,
    *,
    confirmed_transcription: str = "",
    has_student_images: bool = True,
) -> str:
    blocks = [f"【题干】\n{question_text}"]
    if expected_answer:
        blocks.append(f"【参考答案】\n{expected_answer}")
    if solution:
        blocks.append(f"【参考解析】\n{solution[:3000]}")
    if confirmed_transcription:
        blocks.append(f"【学生已确认的手写转写】\n{confirmed_transcription[:4000]}")
    if user_answer:
        blocks.append(f"【学生文字作答/补充】\n{user_answer[:2000]}")
    if user_process:
        blocks.append(f"【学生文字过程】\n{user_process[:2000]}")
    if not user_answer and not user_process:
        if has_student_images:
            blocks.append("【学生文字作答】无（请直接从所附作答图片中读取并批改）。")
        else:
            blocks.append("【学生文字作答】无。")
    return "\n\n".join(blocks)


def grade_multimodal(
    *,
    subject_id: str,
    question_text: str,
    expected_answer: str = "",
    solution: str = "",
    user_answer: str = "",
    user_process: str = "",
    images: list[str] | None = None,
    image_metas: list[dict[str, Any]] | None = None,
    image_hashes: list[str] | None = None,
    question_images: list[str] | None = None,
    question_image_metas: list[dict[str, Any]] | None = None,
    primary_profile: dict[str, Any] | None = None,
    secondary_profiles: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
    arbiter_profile: dict[str, Any] | None = None,
    competency_prompt: str = "",
    confirmed_transcription: str = "",
    prev_images: list[str] | None = None,
    call_fn: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """执行异构双路视觉盲评 + 分歧仲裁；支持退化为单路直评并记录完整可观测 trace。"""
    t0 = time.monotonic()
    trace_id = f"tr_{uuid.uuid4().hex[:10]}"
    img_list = list(images or ())
    q_list = list(question_images or ())
    q_metas = [
        {
            "role": "question",
            "page": i + 1,
            "note": str((question_image_metas[i] if (question_image_metas and i < len(question_image_metas) and isinstance(question_image_metas[i], dict)) else {}).get("note") or "题目配图"),
        }
        for i in range(len(q_list))
    ]
    if prev_images:
        send_images = q_list + list(prev_images) + img_list
        send_metas = q_metas + [
            *[{"role": "answer", "page": i + 1, "note": "上次原图（对比用）"} for i in range(len(prev_images))],
            *(image_metas or [{"role": "correction", "page": i + 1, "note": "本次订正图"} for i in range(len(img_list))]),
        ]
    else:
        send_images = q_list + img_list
        if q_metas:
            student_metas = list(image_metas or ()) if image_metas else [
                {"role": "answer", "page": i + 1, "note": ""} for i in range(len(img_list))
            ]
            send_metas = q_metas + student_metas
        else:
            send_metas = list(image_metas or ()) if image_metas else None

    system = build_grading_system_prompt(
        subject_id,
        has_images=bool(img_list or prev_images),
        has_question_images=bool(q_list),
        competency_prompt=competency_prompt,
        two_stage=bool(confirmed_transcription),
        is_retry_comparison=bool(prev_images),
    )
    user_prompt = _build_user_prompt(
        question_text, expected_answer, solution, user_answer, user_process,
        confirmed_transcription=confirmed_transcription,
        has_student_images=bool(img_list or prev_images),
    )

    candidates = _pick_working_candidates(primary_profile, secondary_profiles)
    if send_images:
        p1, p2, single_fallback = pick_heterogeneous_pair(candidates)
    else:
        p1 = candidates[0] if candidates else None
        p2 = candidates[1] if len(candidates) > 1 else None
        single_fallback = p2 is None

    if not p1:
        raise ValueError("图片作答需要配置支持视觉的阅卷模型，当前无可用视觉模型。")

    def _run_grader(prof: dict[str, Any]):
        raw, err = _invoke_with_circuit(prof, system, user_prompt, send_images, send_metas, call_fn, temperature=0.0)
        if raw is None:
            return None, err, prof
        try:
            parsed = parse_grading_result(raw, confirmed_transcription=bool(confirmed_transcription))
        except Exception as exc:
            return None, f"解析失败: {exc}", prof
        return parsed, "", prof

    # 若候选池多于 2 个，且 p1 熔断/失败，允许后续替补
    active = [p1] + ([p2] if p2 else [])
    if len(active) == 2:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(_run_grader, p) for p in active]
            outcomes = [f.result() for f in futs]
    else:
        outcomes = [_run_grader(p1)]

    good = [(res, prof) for res, _err, prof in outcomes if res is not None]
    # 如果主/备全部失败但候选池还有其他未试过的模型，尝试替补
    if not good and len(candidates) > len(active):
        tried = {_profile_key(p) for p in active}
        for extra in candidates:
            if _profile_key(extra) in tried:
                continue
            r, e, p = _run_grader(extra)
            outcomes.append((r, e, p))
            if r is not None:
                good.append((r, p))
                break

    if not good:
        errs = [e for _r, e, _p in outcomes if e]
        trace = {
            "trace_id": trace_id,
            "subject": subject_id,
            "mode": "dual" if len(active) == 2 else "single",
            "models": [str(p.get("model") or "") for p in active],
            "consensus_state": "failed",
            "arbitrated": False,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "image_hashes": list(image_hashes or ()),
            "error": "；".join(errs)[:240],
        }
        _record_trace(trace)
        raise RuntimeError(f"阅卷模型调用失败（{'；'.join(errs) or '无有效返回'}），本次作答未计入结果。")

    r1, prof1 = good[0]
    models_used = [str(p.get("model") or p.get("label") or "") for _r, p in good]
    consensus_state = "single_model"
    arbitrated = False
    self_arbitrated = False
    arb_reason = ""
    final_res = dict(r1)
    error_attribution = ""

    if len(good) >= 2:
        r2, prof2 = good[1]
        need_arb, arb_reason = _needs_arbitration(r1, r2)
        if not need_arb:
            consensus_state = "agreed"
            # 合并最优非空字段
            final_res = dict(r1)
            if not final_res.get("annotations") and r2.get("annotations"):
                final_res["annotations"] = r2["annotations"]
            if not final_res.get("first_error") and r2.get("first_error"):
                final_res["first_error"] = r2["first_error"]
            if r2.get("sub_tags"):
                final_res["sub_tags"] = list(dict.fromkeys([*(r1.get("sub_tags") or []), *r2["sub_tags"]]))[:4]
        else:
            grader_keys = {_profile_key(prof1), _profile_key(prof2)}
            arb = arbiter_profile or next(
                (p for p in candidates if _profile_key(p) not in grader_keys),
                None,
            )
            if arb is None:
                arb = prof1
                self_arbitrated = True
            # 随机打乱 A/B 顺序去位置偏置
            pair = [("评阅意见", r1), ("评阅意见", r2)]
            random.shuffle(pair)
            anon_reports = [
                {
                    "label": f"匿名评阅 {chr(65 + i)}",
                    "verdict": item[1]["verdict"],
                    "score": item[1].get("score"),
                    "transcription": item[1].get("transcription"),
                    "recognized_answer": item[1].get("recognized_answer"),
                    "first_error": item[1].get("first_error"),
                    "feedback": item[1].get("feedback"),
                }
                for i, item in enumerate(pair)
            ]
            arb_sys = build_grading_system_prompt(
                subject_id,
                has_images=bool(img_list or prev_images),
                has_question_images=bool(q_list),
                competency_prompt=competency_prompt,
                two_stage=bool(confirmed_transcription),
                is_retry_comparison=bool(prev_images),
            ) + (
                "\n【仲裁任务】两位独立阅卷员意见存在分歧（" + arb_reason + "）。"
                "请直接对照原图与题目独立求解后裁决，并在 JSON 额外返回 "
                '"error_attribution":"student_error|ocr_mistake|grader_disagreement|question_defect" 与 "resolution_reason":"裁决依据"。'
            )
            arb_user = user_prompt + "\n\n【匿名双路评阅报告】\n" + json.dumps(anon_reports, ensure_ascii=False)
            raw_arb, err_arb = _invoke_with_circuit(arb, arb_sys, arb_user, send_images, send_metas, call_fn, temperature=0.0)
            arb_parsed = None
            if raw_arb is not None:
                try:
                    arb_parsed = parse_grading_result(raw_arb, confirmed_transcription=bool(confirmed_transcription))
                except Exception as exc:
                    err_arb = f"解析失败: {exc}"
            if arb_parsed is not None:
                final_res = arb_parsed
                arbitrated = True
                consensus_state = "arbitrated"
                models_used.append(str(arb.get("model") or arb.get("label") or "arbiter"))
                try:
                    from .gaokao_rubric import extract_json_object
                    arb_obj = extract_json_object(raw_arb) or {}
                    error_attribution = str(arb_obj.get("error_attribution") or "").strip()[:32]
                    res_reason = str(arb_obj.get("resolution_reason") or "").strip()[:200]
                    if res_reason:
                        final_res["resolution_reason"] = res_reason
                except Exception:
                    pass
            else:
                # 仲裁失败时保守返回 UNREADABLE，防止分歧题误判入错题本
                final_res = {
                    **r1,
                    "verdict": "UNREADABLE",
                    "passed": None,
                    "feedback": f"双路阅卷存在分歧（{arb_reason}），且仲裁模型暂时不可用（{err_arb}），请稍后重试。",
                }
                consensus_state = "disagreed_unverified"
    elif single_fallback:
        consensus_state = "single_model"

    latency_ms = int((time.monotonic() - t0) * 1000)
    trace = {
        "trace_id": trace_id,
        "subject": subject_id,
        "mode": "dual" if len(good) >= 2 else "single",
        "models": models_used,
        "verdict": final_res.get("verdict"),
        "consensus_state": consensus_state,
        "arbitrated": arbitrated,
        "self_arbitrated": self_arbitrated,
        "arbitration_reason": arb_reason,
        "error_attribution": error_attribution,
        "latency_ms": latency_ms,
        "image_hashes": list(image_hashes or ()),
    }
    _record_trace(trace)
    final_res.update({
        "trace_id": trace_id,
        "consensus_state": consensus_state,
        "arbitrated": arbitrated,
        "self_arbitrated": self_arbitrated,
        "error_attribution": error_attribution,
        "models_used": models_used,
        "latency_ms": latency_ms,
        "single_model_fallback": consensus_state == "single_model",
    })
    return final_res


def arbitrate_dispute(
    *,
    subject_id: str,
    exercise: dict[str, Any],
    arbiter_profile: dict[str, Any] | None,
    dispute_reason: str = "",
    images: list[str] | None = None,
    image_metas: list[dict[str, Any]] | None = None,
    call_fn: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """供 dispute_exercise 升级为高阶仲裁自动复核，输出 error_attribution。"""
    if not isinstance(arbiter_profile, dict) or not arbiter_profile:
        return {"ok": False, "error": "未配置仲裁模型", "error_attribution": ""}
    has_q_img = any(isinstance(m, dict) and str(m.get("role") or "") == "question" for m in (image_metas or ()))
    q_note = "标注为「题目图」的图片是题干的一部分（并非学生作答）。" if has_q_img else ""
    system = (
        "你是高考课程终审仲裁官。学生对题目或上次判分提出了异议。"
        "请独立核对题干、标准答案、学生作答（含附图）与原评语，判断真正原因。"
        f"{q_note}"
        "仅输出 JSON 对象："
        '{"verdict":"PASS|NEEDS_WORK|QUESTION_INVALID|UNREADABLE","passed":true或false或null,'
        '"error_attribution":"student_error|ocr_mistake|grader_disagreement|question_defect",'
        '"feedback":"简洁清晰的仲裁结论与依据"}'
    )
    user_prompt = json.dumps({
        "subject": subject_id,
        "stem": str(exercise.get("stem") or ""),
        "expected_answer": str(exercise.get("expected_answer") or exercise.get("answer") or ""),
        "solution": str(exercise.get("solution") or "")[:2000],
        "user_answer": str(exercise.get("user_answer") or "")[:2000],
        "user_process": str(exercise.get("user_process") or "")[:4000],
        "previous_feedback": str(exercise.get("process_feedback") or "")[:1500],
        "previous_verdict": "PASS" if exercise.get("is_correct") else "NEEDS_WORK",
        "student_dispute_reason": str(dispute_reason or "")[:500],
    }, ensure_ascii=False)
    raw, err = _invoke_with_circuit(arbiter_profile, system, user_prompt, list(images or ()), image_metas, call_fn, temperature=0.0)
    if raw is None:
        return {"ok": False, "error": err or "仲裁调用失败", "error_attribution": ""}
    parsed = parse_grading_result(raw, confirmed_transcription=True)
    attr = ""
    try:
        from .gaokao_rubric import extract_json_object
        obj = extract_json_object(raw) or {}
        attr = str(obj.get("error_attribution") or "").strip()[:32]
    except Exception:
        attr = ""
    if attr not in ("student_error", "ocr_mistake", "grader_disagreement", "question_defect"):
        attr = "question_defect" if parsed["verdict"] == "QUESTION_INVALID" else "grader_disagreement"
    return {
        "ok": True,
        "verdict": parsed["verdict"],
        "passed": parsed["passed"],
        "feedback": parsed["feedback"],
        "error_attribution": attr,
        "model": str(arbiter_profile.get("model") or arbiter_profile.get("label") or "arbiter"),
    }
