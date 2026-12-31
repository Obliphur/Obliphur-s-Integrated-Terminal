# -*- coding: utf-8 -*-
"""题目工具配图的截图检验与修正：无论是否设置检验模型，都在生成收尾时做视觉核对。"""

from __future__ import annotations

import base64
import re
import time
from typing import Any, Callable

from .diagram_renderer import render_diagram, sanitize_svg
from .gaokao_rubric import extract_json_object
from .question_images import load_question_images, materialize_question_image

_TOOL_DESCRIPTIONS = (
    "xy_plot：坐标曲线图（title/x_label/y_label/series:[{name,points:[[x,y],...]}]/markers:[{x,y,label}]）；\n"
    "bar_chart：柱状图（title/y_label/bars:[{label,value}]）；\n"
    "gel_electrophoresis：电泳条带图（title/band_labels/lanes:[{name,bands:[0,1]}]）；\n"
    "pedigree：遗传系谱图（title/generations/…）；\n"
    "flow_scheme：流程图（title/steps:[{label,sub,next_top,next_bottom,highlight}]）；\n"
    "physics_scene：物理场景图（title/elements:[{type:'ground'|'incline'|'block'|'circle'|'vector'|'field_region'|'line'|'text',...}]）。"
)
_NO_DIAGRAM_TOOL_SUBJECTS = frozenset({"chinese", "gaokao_english"})


def available_diagram_tools(subject: str) -> str:
    return "" if str(subject or "").strip().lower() in _NO_DIAGRAM_TOOL_SUBJECTS else _TOOL_DESCRIPTIONS


def _viewbox_size(svg: str) -> tuple[int, int]:
    m = re.search(r'viewBox\s*=\s*["\']\s*[-,\d.]+\s+[-,\d.]+\s+([\d.]+)\s+([\d.]+)', svg, re.I)
    if m:
        try:
            w, h = float(m.group(1)), float(m.group(2))
            if w > 0 and h > 0:
                return max(1, int(round(w))), max(1, int(round(h)))
        except ValueError:
            pass
    return 800, 500


def screenshot_diagram(svg: str, *, screenshot_fn: Callable[[str], bytes] | None = None) -> bytes:
    """把题目 SVG 实际渲染后截图，返回 PNG 字节。"""
    safe = sanitize_svg(str(svg or ""))
    if not safe:
        raise ValueError("题目 SVG 为空或不合法，无法截图。")
    if screenshot_fn is not None:
        raw = screenshot_fn(safe)
        return bytes(raw or b"")
    vw, vh = _viewbox_size(safe)
    width = 1100
    height = max(360, min(1600, int(round(width * vh / max(1, vw))) + 56))
    document = (
        '<!doctype html><meta charset="utf-8"><style>'
        "html,body{margin:0;background:#fff}"
        "body{padding:22px;box-sizing:border-box}"
        ".frame{width:100%;display:flex;align-items:center;justify-content:center}"
        f".frame svg{{width:100%;height:auto;max-height:{height - 44}px;display:block}}"
        f'</style><div class="frame">{safe}</div>'
    )
    try:
        import answer_images
        raw = answer_images.screenshot_html(document, width=width, height=height, prefix="diagram-shot-")
    except Exception as exc:
        raise RuntimeError(f"题目配图截图失败：{exc}") from exc
    if not raw:
        try:
            import answer_images
            reason = answer_images.last_error() or "浏览器未返回截图"
        except Exception:
            reason = "浏览器不可用"
        raise RuntimeError(f"题目配图截图失败：{reason}")
    return raw


def _screenshot_data_url(raw: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def _replace_with_screenshot(
    exercise: dict[str, Any],
    raw: bytes,
    *,
    media_store: Any = None,
    subject: str = "",
    caption: str = "",
) -> dict[str, Any]:
    ex = dict(exercise)
    ex.pop("diagram_svg", None)
    ex.pop("question_image_refs", None)
    ex.pop("question_images", None)
    if media_store is not None and hasattr(media_store, "put_bytes"):
        stored = media_store.put_bytes(
            raw,
            mime="image/png",
            meta={"role": "question", "caption": caption[:120], "prompt": "tool-render-screenshot", "subject": str(subject or "")[:40]},
        )
        sha = str((stored or {}).get("sha256") or (stored or {}).get("id") or "").strip().lower()
        if not sha:
            raise RuntimeError("题目配图截图入库失败。")
        ref: dict[str, Any] = {
            "sha256": sha,
            "id": sha,
            "mime": str((stored or {}).get("mime") or "image/png"),
            "role": "question",
            "thumb_url": f"/api/course_media/{sha}?variant=thumb",
            "orig_url": f"/api/course_media/{sha}?variant=orig",
        }
        for key in ("width", "height"):
            if (stored or {}).get(key) is not None:
                ref[key] = stored[key]
        if caption:
            ref["caption"] = caption[:120]
        ex["question_image_refs"] = [ref]
    else:
        ex["question_images"] = [_screenshot_data_url(raw)]
    return ex


def prepare_diagram_screenshot(
    exercise: dict[str, Any],
    media_store: Any = None,
    *,
    subject: str = "",
    screenshot_fn: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """把工具渲染的 diagram_svg 固化成实际截图，供展示、检验与阅卷共用。"""
    if not isinstance(exercise, dict):
        return exercise
    svg = str(exercise.get("diagram_svg") or "").strip()
    if not svg:
        return dict(exercise)
    raw = screenshot_diagram(svg, screenshot_fn=screenshot_fn)
    if not raw:
        raise RuntimeError("题目配图截图为空。")
    caption = str(exercise.get("image_caption") or "").strip()[:120]
    return _replace_with_screenshot(exercise, raw, media_store=media_store, subject=subject, caption=caption)


def _has_question_media(exercise: dict[str, Any]) -> bool:
    if str(exercise.get("diagram_svg") or "").strip():
        return True
    refs = exercise.get("question_image_refs")
    if isinstance(refs, list) and refs:
        return True
    imgs = exercise.get("question_images")
    return bool(isinstance(imgs, list) and any(str(x or "").startswith("data:image/") for x in imgs))


def _dedupe_profiles(items: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in items or ():
        if not isinstance(p, dict) or not p:
            continue
        if p.get("supports_vision") is False or str(p.get("supports_vision") or "").strip().lower() in ("no", "false", "0"):
            continue
        key = str(p.get("config_id") or p.get("id") or f"{p.get('protocol')}|{p.get('base_url')}|{p.get('model')}")
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _review_system_prompt(subject: str, *, can_generate: bool) -> str:
    tools = available_diagram_tools(subject)
    tool_text = tools if tools else "当前学科没有内置绘图工具。"
    fallback = (
        "当前已配置生图模型；当内置绘图工具无法准确表达时，必须改用 image_prompt 交给生图模型，不要硬用不合适的工具。"
        if can_generate else
        "当前未配置生图模型；只有能够用内置工具准确表达时才给修正，否则 fix 留空并说明缺少合适工具。"
    )
    return (
        "你是课程系统的题目配图检验员。所附图片是工具生成后实际渲染截取的截图（或生图模型生成的题目配图）。"
        "请先独立阅读题干，再逐项核对配图：图型、图形结构、数据与标注、坐标轴/刻度/单位、图例与正负号、比例与连接关系、"
        "文字是否重叠/截断、是否空白、关键条件是否有遗漏或与题干矛盾。\n"
        "只输出一个 JSON 对象，不要输出 Markdown。字段为 ok、reason、fix。ok 为布尔值。\n"
        "若配图正确，返回 {\"ok\":true,\"reason\":\"\",\"fix\":{}}。\n"
        "若配图错误或与题干不一致，返回 ok=false，并在 fix 中给出完整修正。可使用以下字段：\n"
        "1) diagram_spec：如果下面列出的内置工具能准确表达，放入完整的新 diagram_spec；\n"
        "2) diagram_svg：如需自定义 SVG，放入完整、干净、自包含的 inline SVG；\n"
        "3) image_prompt / image_aspect_ratio / image_caption：如无合适内置工具，放入生图提示词。\n"
        f"{fallback}\n"
        f"内置绘图工具说明：\n{tool_text}\n"
        "优先选择能准确表达题干的最简单工具。错误的图必须修正，不要返回 ok=true 敷衍。"
    )


def _review_images_for_call(
    exercise: dict[str, Any],
    media_store: Any,
    *,
    protocol: str = "openai",
    model: str = "",
) -> tuple[list[str], list[dict[str, Any]]]:
    urls, metas = load_question_images(exercise, media_store, protocol=protocol, model=model)
    return urls, metas


def _apply_media_fix(
    exercise: dict[str, Any],
    review: dict[str, Any],
    *,
    subject: str,
    image_gen_profile: dict[str, Any] | None,
    media_store: Any,
    screenshot_fn: Callable[[str], bytes] | None,
    image_generate_fn: Callable[..., Any] | None,
) -> tuple[dict[str, Any], list[str]]:
    fix = review.get("fix") if isinstance(review.get("fix"), dict) else review
    if not isinstance(fix, dict):
        return exercise, []
    if not any(fix.get(k) for k in ("diagram_spec", "diagram_svg", "image_prompt")):
        return exercise, []

    errors: list[str] = []
    # 1) 结构化工具
    spec = fix.get("diagram_spec")
    if isinstance(spec, dict) and spec:
        try:
            svg = render_diagram(spec, "")
            if not svg:
                raise ValueError("diagram_spec 无法渲染")
            out = prepare_diagram_screenshot(
                {**exercise, "diagram_svg": svg}, media_store, subject=subject, screenshot_fn=screenshot_fn
            )
            return out, ["diagram_spec"]
        except Exception as exc:
            errors.append(f"diagram_spec: {exc}")

    # 2) 自定义 SVG
    raw_svg = fix.get("diagram_svg")
    if isinstance(raw_svg, str) and raw_svg.strip():
        try:
            safe = sanitize_svg(raw_svg)
            if not safe:
                raise ValueError("diagram_svg 为空或不合法")
            out = prepare_diagram_screenshot(
                {**exercise, "diagram_svg": safe}, media_store, subject=subject, screenshot_fn=screenshot_fn
            )
            return out, ["diagram_svg"]
        except Exception as exc:
            errors.append(f"diagram_svg: {exc}")

    # 3) 没有合适工具时，走生图模型
    prompt = fix.get("image_prompt")
    if isinstance(prompt, str) and prompt.strip():
        if not isinstance(image_gen_profile, dict) or not image_gen_profile:
            errors.append("未配置生图模型，无法使用 image_prompt 兜底")
        else:
            try:
                req = {
                    "image_prompt": prompt.strip()[:1500],
                    "image_aspect_ratio": str(fix.get("image_aspect_ratio") or "4:3")[:16],
                    "image_caption": str(fix.get("image_caption") or "")[:120],
                }
                refs, fallback = materialize_question_image(
                    req,
                    diagram_svg="",
                    image_gen_profile=image_gen_profile,
                    media_store=media_store,
                    subject=subject,
                    generate_fn=image_generate_fn,
                )
                if not refs and not fallback:
                    raise RuntimeError("生图模型未返回有效图像")
                out = dict(exercise)
                out.pop("diagram_svg", None)
                if refs:
                    out["question_image_refs"] = refs
                    out.pop("question_images", None)
                else:
                    out["question_images"] = fallback
                    out.pop("question_image_refs", None)
                return out, ["image_prompt"]
            except Exception as exc:
                errors.append(f"image_prompt: {exc}")
    if errors:
        raise RuntimeError("；".join(errors)[:400])
    return exercise, []


def review_question_images(
    exercise: dict[str, Any],
    *,
    subject: str = "",
    reviewer_profiles: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    image_gen_profile: dict[str, Any] | None = None,
    media_store: Any = None,
    max_rounds: int = 2,
    screenshot_fn: Callable[[str], bytes] | None = None,
    call_fn: Callable[..., str] | None = None,
    image_generate_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """通过截图核对题目配图；错误时按内置工具修正，无合适工具时改用生图模型。"""
    if not isinstance(exercise, dict) or not _has_question_media(exercise):
        return exercise
    out = dict(exercise)
    # 兜底：若调用方直接传入 diagram_svg，也先固化为截图再送检。
    if str(out.get("diagram_svg") or "").strip():
        out = prepare_diagram_screenshot(out, media_store, subject=subject, screenshot_fn=screenshot_fn)
    profiles = _dedupe_profiles(reviewer_profiles)
    if not profiles:
        out["image_verification"] = {
            "status": "failed_unverified",
            "method": "screenshot",
            "rounds": 0,
            "model": "",
            "reason": "",
            "error": "未配置可用的视觉模型，未能核对题目配图",
            "fixed_fields": [],
        }
        return out
    if call_fn is None:
        from .course_ai import call_model_text as call_fn
    try:
        from .course_ai import _build_image_user_content
    except Exception:
        _build_image_user_content = None

    can_generate = bool(isinstance(image_gen_profile, dict) and image_gen_profile)
    sys_prompt = _review_system_prompt(subject, can_generate=can_generate)
    attempts = 0
    fixed_fields: list[str] = []
    last_reason = ""
    last_model = ""
    last_error = ""
    status = "failed_unverified"
    t0 = time.monotonic()
    for _round in range(max(1, int(max_rounds))):
        review: dict[str, Any] | None = None
        user_text = (
            f"学科：{subject or '未指定'}\n"
            f"题干：\n{str(out.get('stem') or '')[:12000]}\n\n"
            "请核对以上题干与所附配图截图，按指定 JSON 返回结果。"
        )
        for prof in profiles:
            try:
                if _build_image_user_content is None:
                    raise RuntimeError("视觉消息构建器不可用")
                urls, metas = _review_images_for_call(
                    out, media_store,
                    protocol=str(prof.get("protocol") or "openai"),
                    model=str(prof.get("model") or ""),
                )
                if not urls:
                    raise ValueError("未找到可送检的题目配图截图")
                content = _build_image_user_content(
                    prof, urls, user_text, image_metas=metas, label_pages=True, max_images=max(4, len(urls))
                )
                if not isinstance(content, list) or not any(
                    isinstance(block, dict) and ("image" in str(block.get("type", "")) or "inlineData" in block)
                    for block in content
                ):
                    raise ValueError("视觉消息缺少图片块")
            except Exception as exc:
                last_error = f"构建视觉送检消息失败: {exc}"[:300]
                continue
            attempts += 1
            last_model = str(prof.get("model") or prof.get("label") or "")
            try:
                raw = call_fn(prof, sys_prompt, [{"role": "user", "content": content}], json_output=True)
                parsed = raw if isinstance(raw, dict) else extract_json_object(str(raw or ""))
                if isinstance(parsed, dict) and isinstance(parsed.get("ok"), bool):
                    review = parsed
                    break
                last_error = "配图检验模型未返回含 ok 布尔值的合法 JSON"
            except Exception as exc:
                last_error = str(exc).strip()[:240]
        if review is None:
            status = "failed_unverified"
            if not last_error:
                last_error = "所有视觉检验模型均未能完成配图核对"
            break
        last_reason = str(review.get("reason") or "").strip()[:600]
        if review.get("ok"):
            status = "fixed" if fixed_fields else "passed"
            last_error = ""
            break
        try:
            changed, fields = _apply_media_fix(
                out,
                review,
                subject=subject,
                image_gen_profile=image_gen_profile,
                media_store=media_store,
                screenshot_fn=screenshot_fn,
                image_generate_fn=image_generate_fn,
            )
        except Exception as exc:
            status = "failed_unverified"
            last_error = str(exc)[:300]
            break
        if not fields:
            status = "failed_unverified"
            last_error = last_error or "配图检验未通过，且检验模型未给出可用的修正"
            break
        fixed_fields.extend(fields)
        out = changed
        out.pop("image_verification", None)
    out["image_verification"] = {
        "status": status,
        "method": "screenshot",
        "rounds": attempts,
        "model": last_model,
        "reason": last_reason,
        "error": last_error,
        "fixed_fields": fixed_fields,
        "latency_ms": int((time.monotonic() - t0) * 1000),
    }
    return out
