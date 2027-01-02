# -*- coding: utf-8 -*-
"""课程题目配图（生图模型）公共辅助：提示词规约、按需生图落盘与多模态加载。"""

from __future__ import annotations

import base64
import re
from typing import Any, Callable

VALID_ASPECT_RATIOS = frozenset({"1:1", "4:3", "3:4", "16:9", "9:16"})
MAX_QUESTION_IMAGES = 2
_MEDIA_URL_RE = re.compile(r"/api/course_media/([0-9a-fA-F]{64})")
_LAYOUT_HINT = (
    "按题卡小图排版：选择贴合主体的画幅，主体尽量铺满，四周仅留少量安全边距；"
    "标注与线条清晰，避免重叠、截断、大片空白和装饰边框。不要画题干或答案。"
)


def question_image_prompt_instruction(
    image_gen_enabled: bool,
    *,
    has_diagram_tools: bool = True,
) -> str:
    """生成给命题模型的生图使用说明；未启用生图模型时返回空串。"""
    if not image_gen_enabled:
        return ""
    if has_diagram_tools:
        prefer_rule = (
            "1. **现成工具优先（硬性原则）**：如果有现成的工具可以生成或准确表达图像"
            "（如 `diagram_spec` 支持的 `xy_plot`、`bar_chart`、`gel_electrophoresis`、"
            "`pedigree`、`flow_scheme`、`physics_scene`、`solid_geometry`（立体几何）、"
            "`chemical_structure`（化学结构式）、`lab_apparatus`（实验装置）、"
            "`physics_circuit`（标准电路图）、`thin_lens`/`optics_mirror`/`optics_refraction`（光学），"
            "或简洁准确的 `diagram_svg`，"
            "以及纯文本、表格、LaTeX 公式），**不要使用生图模型**，直接用现成工具并省略 `image_prompt`。\n"
        )
    else:
        prefer_rule = (
            "1. **现成工具优先（硬性原则）**：如果有现成的工具可以生成或准确表达图像"
            "（例如纯文本排版、表格、Markdown/LaTeX 或简洁准确的 `diagram_svg`），"
            "**不要使用生图模型**，并省略 `image_prompt`。\n"
        )
    return (
        "【可选：生图模型题目配图】\n"
        + prefer_rule
        + "2. **何时使用生图模型**：仅当题目确实需要现有绘图工具难以表达的图像"
        "（例如真实实验装置/仪器外观、写实生物结构/显微/生态情境、生活实物场景、"
        "看图写作/漫画/艺术插图等）时，才在 JSON 中填写可选字段：\n"
        '   - `"image_prompt"`：用清晰具体的画面描述说明构图、主体、标注关系与风格（推荐教科书白底清晰插图风格；不要要求绘制大段密集文字）；\n'
        '   - `"image_aspect_ratio"`：可选，`"4:3"`（默认）、`"16:9"`、`"1:1"`、`"3:4"` 或 `"9:16"`；\n'
        '   - `"image_caption"`：可选，简短图注（如“图1 某实验装置示意图”）。\n'
        f"3. {_LAYOUT_HINT}生成的图片将同时展示给学生并发送给独立验证、阅卷评分与主教师查看；若本题不需要配图，请勿填写 `image_prompt`。"
    )


def _normalize_aspect_ratio(value: Any) -> str:
    s = str(value or "").strip()
    return s if s in VALID_ASPECT_RATIOS else "4:3"


def _extract_image_requests(parsed: dict[str, Any] | None) -> list[dict[str, str]]:
    if not isinstance(parsed, dict):
        return []
    default_ratio = _normalize_aspect_ratio(parsed.get("image_aspect_ratio") or parsed.get("aspect_ratio"))
    default_caption = str(parsed.get("image_caption") or "").strip()[:120]
    out: list[dict[str, str]] = []

    raw_list = parsed.get("image_prompts")
    if isinstance(raw_list, list):
        for item in raw_list:
            if len(out) >= MAX_QUESTION_IMAGES:
                break
            if isinstance(item, dict):
                prompt = str(item.get("prompt") or item.get("image_prompt") or "").strip()
                if not prompt:
                    continue
                out.append({
                    "prompt": prompt[:1500],
                    "aspect_ratio": _normalize_aspect_ratio(item.get("aspect_ratio") or default_ratio),
                    "caption": str(item.get("caption") or default_caption).strip()[:120],
                })
            else:
                prompt = str(item or "").strip()
                if prompt:
                    out.append({
                        "prompt": prompt[:1500],
                        "aspect_ratio": default_ratio,
                        "caption": default_caption,
                    })

    if not out:
        single = str(parsed.get("image_prompt") or "").strip()
        if single:
            out.append({
                "prompt": single[:1500],
                "aspect_ratio": default_ratio,
                "caption": default_caption,
            })
    return out


def _sha_from_ref(raw: Any) -> str:
    if isinstance(raw, dict):
        cand = str(raw.get("sha256") or raw.get("id") or raw.get("hash") or "").strip().lower()
        if re.fullmatch(r"[0-9a-f]{64}", cand):
            return cand
        for k in ("orig_url", "url", "thumb_url"):
            m = _MEDIA_URL_RE.search(str(raw.get(k) or ""))
            if m:
                return m.group(1).lower()
        return ""
    s = str(raw or "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{64}", s):
        return s.lower()
    m = _MEDIA_URL_RE.search(s)
    return m.group(1).lower() if m else ""


def materialize_question_image(
    parsed: dict[str, Any] | None,
    *,
    diagram_svg: str = "",
    image_gen_profile: dict[str, Any] | None = None,
    media_store: Any = None,
    subject: str = "",
    generate_fn: Callable[..., tuple[bytes, str]] | None = None,
    require_requested: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    """根据出题 JSON 中的 image_prompt 调用生图模型并落盘。

    代码层强制执行「现成工具优先」：若已有非空 diagram_svg，则直接跳过生图模型。
    require_requested 要求显式请求的配图必须成功生成；无图模板不受影响。
    返回 (question_image_refs, fallback_data_urls)。
    """
    if str(diagram_svg or "").strip():
        return [], []
    requests = _extract_image_requests(parsed)
    if require_requested and isinstance(parsed, dict) and parsed.get("image_prompts"):
        items = parsed["image_prompts"]
        if not isinstance(items, list) or len(items) != len(requests):
            raise RuntimeError(f"题目配图请求不完整或超过 {MAX_QUESTION_IMAGES} 张，请重新出题。")
    if not requests or not isinstance(image_gen_profile, dict) or not image_gen_profile:
        if require_requested and isinstance(parsed, dict):
            if requests:
                raise RuntimeError("题目需要配图，但未配置生图模型。请配置生图模型或重新出题。")
            if parsed.get("diagram_spec") or str(parsed.get("diagram_svg") or "").strip():
                raise RuntimeError("题目需要配图，但绘图规格或 SVG 无法渲染。请重新出题。")
        return [], []

    if generate_fn is None:
        from ai_assist import generate_image as _gen_img
        generate_fn = _gen_img

    refs: list[dict[str, Any]] = []
    fallback_urls: list[str] = []
    for req in requests:
        prompt = req["prompt"]
        aspect_ratio = req["aspect_ratio"]
        caption = req["caption"]
        try:
            res = generate_fn(
                image_gen_profile,
                f"{prompt}\n{_LAYOUT_HINT}",
                aspect_ratio=aspect_ratio,
                image_size="1K",
            )
            raw_bytes, mime = res[0], str(res[1] or "image/png")
        except Exception as exc:
            raise RuntimeError(f"题目配图生成失败：{exc}。请检查「模型配置 → 生图模型」或重试。") from exc
        if not raw_bytes:
            raise RuntimeError("题目配图生成失败：生图模型未返回有效图像数据。请检查「模型配置 → 生图模型」或重试。")

        if media_store is not None:
            stored = media_store.put_bytes(
                raw_bytes,
                mime=mime,
                meta={
                    "role": "question",
                    "caption": caption,
                    "prompt": prompt[:240],
                    "subject": str(subject or "")[:40],
                },
            )
            sha = str((stored or {}).get("sha256") or (stored or {}).get("id") or "").strip().lower()
            if sha:
                item: dict[str, Any] = {
                    "sha256": sha,
                    "id": sha,
                    "mime": str((stored or {}).get("mime") or mime),
                    "role": "question",
                    "thumb_url": f"/api/course_media/{sha}?variant=thumb",
                    "orig_url": f"/api/course_media/{sha}?variant=orig",
                }
                if (stored or {}).get("width") is not None:
                    item["width"] = stored.get("width")
                if (stored or {}).get("height") is not None:
                    item["height"] = stored.get("height")
                if caption:
                    item["caption"] = caption
                item["prompt"] = prompt[:240]
                refs.append(item)
                continue

        b64 = base64.b64encode(raw_bytes).decode("ascii")
        fallback_urls.append(f"data:{mime};base64,{b64}")

    # 展示和阅卷都按整组优先读取引用，不能把部分原图降级到另一数组。
    if refs and fallback_urls:
        raise RuntimeError("题目配图仅部分入库，无法保留全部图片及顺序，请重试。")
    return refs, fallback_urls


def sanitize_question_image_refs(raw_refs: Any) -> list[dict[str, Any]]:
    """清洗外部传入的轻量题目配图引用（严禁保留 data URL 或 base64）。"""
    if not isinstance(raw_refs, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_refs[:MAX_QUESTION_IMAGES]:
        sha = _sha_from_ref(item)
        if not sha or sha in seen:
            continue
        seen.add(sha)
        row: dict[str, Any] = {
            "sha256": sha,
            "id": sha,
            "role": "question",
            "thumb_url": f"/api/course_media/{sha}?variant=thumb",
            "orig_url": f"/api/course_media/{sha}?variant=orig",
        }
        if isinstance(item, dict):
            for k in ("mime", "caption", "prompt"):
                v = str(item.get(k) or "").strip()
                if v:
                    row[k] = v[:240] if k == "prompt" else (v[:120] if k == "caption" else v[:40])
            for k in ("width", "height"):
                if item.get(k) is not None:
                    row[k] = item.get(k)
        out.append(row)
    return out


def exercise_has_question_images(exercise: dict[str, Any] | None) -> bool:
    if not isinstance(exercise, dict):
        return False
    refs = exercise.get("question_image_refs")
    if isinstance(refs, list) and any(_sha_from_ref(r) for r in refs):
        return True
    qimgs = exercise.get("question_images")
    if isinstance(qimgs, list) and any(str(u or "").startswith("data:image/") for u in qimgs):
        return True
    return False


def load_question_images(
    exercise: dict[str, Any] | None,
    media_store: Any = None,
    *,
    refs: list[Any] | None = None,
    protocol: str = "openai",
    model: str = "",
) -> tuple[list[str], list[dict[str, Any]]]:
    """加载题目配图为 (data_urls, metas)，meta 均标注 role='question'。"""
    urls: list[str] = []
    metas: list[dict[str, Any]] = []
    src_refs = refs if refs is not None else ((exercise or {}).get("question_image_refs") if isinstance(exercise, dict) else None)
    proto = str(protocol or "openai").strip().lower() or "openai"

    if isinstance(src_refs, list) and src_refs and media_store is not None:
        total = len(src_refs)
        for idx, ref in enumerate(src_refs[:MAX_QUESTION_IMAGES]):
            sha = _sha_from_ref(ref)
            if not sha:
                continue
            caption = str(ref.get("caption") or ref.get("note") or "").strip()[:120] if isinstance(ref, dict) else ""
            raw_bytes = b""
            mime = ""
            if hasattr(media_store, "get_grade_bytes"):
                try:
                    raw_bytes, mime, _ = media_store.get_grade_bytes(
                        sha,
                        protocol=proto,
                        model=str(model or ""),
                        image_count=max(1, total),
                    )
                except Exception:
                    raw_bytes = b""
                    mime = ""
            if not raw_bytes and hasattr(media_store, "read_bytes"):
                try:
                    raw_bytes, mime = media_store.read_bytes(sha, kind="orig")
                except TypeError:
                    try:
                        res = media_store.read_bytes(sha)
                        raw_bytes, mime = (res[0], res[1]) if isinstance(res, tuple) else (res, "")
                    except Exception:
                        raw_bytes = b""
                except Exception:
                    raw_bytes = b""
            if raw_bytes:
                if not mime:
                    mime = (
                        "image/png" if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n")
                        else ("image/jpeg" if raw_bytes.startswith(b"\xff\xd8\xff") else "image/png")
                    )
                b64 = base64.b64encode(raw_bytes).decode("ascii")
                urls.append(f"data:{mime};base64,{b64}")
                metas.append({
                    "role": "question",
                    "page": idx + 1,
                    "note": caption or "题目配图",
                })

    if not urls and isinstance(exercise, dict):
        fallback_imgs = exercise.get("question_images")
        if isinstance(fallback_imgs, list):
            for idx, u in enumerate(fallback_imgs[:MAX_QUESTION_IMAGES]):
                us = str(u or "").strip()
                if us.startswith("data:image/"):
                    urls.append(us)
                    metas.append({
                        "role": "question",
                        "page": idx + 1,
                        "note": "题目配图",
                    })

    return urls, metas
