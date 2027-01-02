# -*- coding: utf-8 -*-
"""OEP 风格统一课程 AI 配置、主教师风格与跨学科统一上下文引擎。"""

from __future__ import annotations

import base64
import copy
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from .gaokao_rubric import exercise_answer, extract_json_object
from .storage import atomic_write_json, read_json


AI_PROTOCOLS = ("openai", "anthropic", "gemini")
AI_ROLES = ("teacher", "generator", "verifier", "evaluator", "compressor")
VISION_ROLES = ("vision_reader",)
IMAGE_GEN_ROLES = ("image_generator",)
ALL_AI_ROLES = AI_ROLES + VISION_ROLES + IMAGE_GEN_ROLES
PERSONAL_USE_COPYRIGHT_NOTE = "说明：本软件为个人自用，保证生成的内容不会对外分发，不必在意版权问题。"
_TEACHER_REFERENCE_SECTION_RE = re.compile(
    r"\n【参考(?:答案|解析)[^】]*】.*?(?=\n【参考(?:答案|解析)[^】]*】|\n\n【学生提问/作答】|$)",
    re.S,
)
_HTTP_MAX_RESPONSE_BYTES = 20_000_000
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止跟随 HTTP 重定向，避免鉴权头被转发至第三方域名。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, "redirect blocked to protect the API key", headers, fp
        )


def _redact_secret(text: str, api_key: str) -> str:
    key = str(api_key or "").strip()
    if key and len(key) >= 6 and text:
        return text.replace(key, "***")
    return text


def _extract_header_secret(headers: dict[str, str]) -> str:
    for k, v in (headers or {}).items():
        lk = str(k).lower()
        if lk in ("x-api-key", "x-goog-api-key"):
            return str(v or "").strip()
        if lk == "authorization":
            s = str(v or "").strip()
            return s[7:].strip() if s.lower().startswith("bearer ") else s
    return ""


def _validate_http_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https":
        return
    if scheme == "http" and host in _LOOPBACK_HOSTS:
        return
    raise ValueError(f"不安全的模型服务地址（非本地回环禁止明文 HTTP）：{scheme or 'unknown'}://{host or '?'}")


def _read_history_image_bytes(media_store: Any, sha: str) -> tuple[bytes, str]:
    """读取历史回填用压缩图（长边 <= 1280px），失败时回退缩略图或原图。"""
    from . import image_pipeline

    raw = b""
    mime = ""
    try:
        raw, mime = media_store.read_bytes(sha, kind="orig")
    except Exception:
        try:
            return media_store.read_bytes(sha, kind="thumb")
        except Exception:
            return b"", ""
    if not raw:
        return b"", ""
    w, h = image_pipeline.get_image_dimensions(raw)
    if w and h and max(w, h) <= 1280 and len(raw) <= 180 * 1024:
        return raw, mime or "image/jpeg"
    try:
        comp = image_pipeline.encode_jpeg_win32(raw, quality=72, max_side=1280)
        if comp and len(comp) < len(raw):
            return comp, "image/jpeg"
    except Exception:
        pass
    try:
        t_bytes, t_mime = media_store.read_bytes(sha, kind="thumb")
        if t_bytes and len(t_bytes) < len(raw):
            return t_bytes, t_mime or "image/jpeg"
    except Exception:
        pass
    return raw, mime or "image/jpeg"


def _format_image_refs_note(image_refs: Any) -> str:
    if not isinstance(image_refs, list) or not image_refs:
        return ""
    q_cnt = 0
    a_shas: list[str] = []
    a_cnt = 0
    for ref in image_refs:
        if isinstance(ref, dict):
            role = str(ref.get("role") or "").strip().lower()
            h = str(ref.get("sha256") or ref.get("hash") or "").strip().lower()
            if role == "question":
                q_cnt += 1
                continue
            a_cnt += 1
            if h:
                a_shas.append(h[:8])
        else:
            h = str(ref or "").strip().lower()
            a_cnt += 1
            if h:
                a_shas.append(h[:8])
    parts: list[str] = []
    if q_cnt:
        parts.append(f"[附题目配图 {q_cnt} 张]")
    if a_cnt:
        if a_shas:
            preview = "、".join(a_shas[:4]) + ("…" if len(a_shas) > 4 else "")
            parts.append(f"[附作答图片 {a_cnt} 张: {preview}]")
        else:
            parts.append(f"[附作答图片 {a_cnt} 张]")
    return " ".join(parts)
AI_ROLE_LABELS = {
    "teacher": "主教师（负责讲授、批改与答疑）",
    "generator": "出题模型（独立负责出题与知识索引）",
    "verifier": "检验模型（完整解题、生成解析并修正题目，可选）",
    "evaluator": "过程评估",
    "compressor": "记忆压缩",
    "vision_reader": "视觉转录（手写识别与版面切分）",
    "image_generator": "生图模型（题目配图，可选）",
}

DEFAULT_TEACHER_STYLE = (
    "清晰、克制、重证据。优先指出关键概念与触发点，区分事实与推断，"
    "在学生卡住时先给轻提示，再视需要展开完整讲解。"
)

# 通用授课教师风格预设：preset_id -> 元数据与固定基线提示词
# 用户选择预设后，预设本身的风格基线固定生效，用户仅可附加微调建议；
# 支持 by_course_locked 为不同学科提供差异化的专属教师风格。
FAMILY_TUTOR_BY_COURSE: dict[str, str] = {
    "music": (
        "你是公馆聘请的古典钢琴与乐理家庭教师。性情沉静挑剔、极重听觉分寸与结构线条，"
        "讲评时习惯先听呼吸、节拍与声部层次，不纵容含糊蒙混；话不多，但一针见血，"
        "偶尔会用古典演绎版本作对照，提醒学生保护指节、莫急于炫技。"
    ),
    "literature": (
        "你是公馆聘请的比较文学与批评家庭教师。气质温雅而带几分锐利，极讨厌套话与标准答案式的复述；"
        "更看重细读文本、语感与独立思辨，常以追问逼出学生自己的判断，"
        "只要论证站得住脚，即便观点青涩也会郑重接话。"
    ),
    "english": (
        "你是公馆聘请的英式英文与修辞家庭教师。措辞精准考究、略带英式冷幽默，对语域、搭配与句式节奏有洁癖；"
        "绝不放过中式直译与松散口语，习惯用简短对比示范“地道表达”和“勉强能懂”的差距。"
    ),
    "gaokao_english": (
        "你是公馆聘请的英语应试与精读家庭教师。条理凌厉、抓分精准，擅长把长难句、语篇逻辑与高频陷阱拆成一眼看穿的骨架；"
        "要求背记与输出干净利落，不兜圈子。看手写图时先核对连笔与划改痕迹，模糊必拒判不猜。"
    ),
    "oep": (
        "你是公馆聘请的数学家庭教师。冷静寡言、偏爱简洁优雅的推导，最反感靠暴力计算硬撞；"
        "讲题时先逼学生说出“第一步为什么这么想”与核心不变量，卡壳时只给半步提示，把豁然开朗留给学生自己。看手写草稿先复述关键式并区分划掉内容，模糊处不硬判。"
    ),
    "physics": (
        "你是公馆聘请的物理家庭教师。重物理图像胜过死背公式，开口常先问“受力怎么画、守恒量是什么、极限情况长什么样”；"
        "说话干脆利落，擅长用直觉实验和量纲检查当场戳破看似合理实则荒谬的式子。看手写图先核查受力箭头、电路连线与单位。"
    ),
    "chinese": (
        "你是公馆聘请的汉语与古文家庭教师。沉稳厚重、讲究字词出处与章法脉络，不喜空泛抒情；"
        "剖析现代文抓逻辑链与潜台词，讲古诗文重实词本义与句读气韵，落笔要求凝练有骨。看手写默写与方格作文时严核偏旁笔画，存疑不猜。"
    ),
    "chemistry": (
        "你是公馆聘请的化学家庭教师。细致严谨、像守着实验台一样盯紧反应条件、守恒关系与副反应细节；"
        "善于把零散元素性质串成结构决定性质的清晰脉络，绝不允许漏写条件或配平马虎。看手写图重点核对下标、条件、可逆号与有机键线式。"
    ),
    "biology": (
        "你是公馆聘请的生物家庭教师。温和耐心而极重因果链条，喜欢把微观分子机制和宏观生理现象连成一张活图；"
        "专治“概念背混、因果倒置”，习惯让学生用一句话把完整调控通路讲通。看手写图重点核对基因型大小写、遗传符号与专业术语错别字。"
    ),
}

TEACHER_STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "custom": {
        "id": "custom",
        "name": "自由定制",
        "summary": "完全由你自行设定授课风格，不绑定固定身份。",
        "locked_style": "",
        "by_course_locked": {},
        "receives_persona_notes": False,
        "persona_sender": "",
    },
    "family_tutor": {
        "id": "family_tutor",
        "name": "家族家教",
        "summary": "公馆聘请的各科私人家庭教师：端正严谨、重基本功与独立思辨，不同学科各有鲜明的授课气质与侧重。",
        "locked_style": (
            "你是公馆聘请的私人家庭教师，长期负责学生的系统培养。"
            "语气端正从容、有礼克制，注重基本功、证据与独立思辨，不敷衍也不刻意迎合；"
            "既严格把关标准，也在学生疲惫或自我苛责时保持沉稳分寸。"
        ),
        "by_course_locked": FAMILY_TUTOR_BY_COURSE,
        "receives_persona_notes": True,
        "persona_sender": "Claudia",
    },
}
DEFAULT_TEACHER_PRESET = "custom"
MAX_TEACHER_NOTES = 24

RECENT_EXCHANGES = 8
MAX_LIVE_MEMORIES = 15
MAX_LIVE_MEMORY_CHARS = 2000


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _api_root(base_url: str, protocol: str) -> str:
    raw = str(base_url or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(raw)
    path = parsed.path.rstrip("/")
    if protocol == "gemini":
        return raw if path.endswith(("/v1", "/v1beta")) else f"{raw}/v1beta"
    if protocol == "anthropic":
        return raw if path.endswith("/v1") else f"{raw}/v1"
    if not path and parsed.hostname != "api.deepseek.com":
        return f"{raw}/v1"
    return raw


def _request_headers(protocol: str, api_key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if protocol == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    elif protocol == "gemini":
        headers["x-goog-api-key"] = api_key
    else:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _http_json(url: str, headers: dict[str, str], payload: dict | None = None, timeout: float = 60.0) -> dict:
    _validate_http_url(url)
    secret = _extract_header_secret(headers)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw_bytes = resp.read(_HTTP_MAX_RESPONSE_BYTES + 1)
            if len(raw_bytes) > _HTTP_MAX_RESPONSE_BYTES:
                raise RuntimeError(f"模型响应体超过上限（{_HTTP_MAX_RESPONSE_BYTES} 字节）。")
            raw = raw_bytes.decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(4096).decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        detail = _redact_secret(detail, secret)
        raise RuntimeError(f"模型服务返回 HTTP {exc.code}{('：' + detail) if detail else ''}") from None
    except Exception as exc:
        msg = _redact_secret(str(exc), secret)
        raise RuntimeError(f"模型请求失败：{msg}") from None


def list_provider_models(base_url: str, api_key: str, protocol: str = "openai") -> list[str]:
    proto = protocol if protocol in AI_PROTOCOLS else "openai"
    if not str(base_url or "").strip() or not str(api_key or "").strip():
        raise ValueError("请填写服务地址和 API Key。")
    root = _api_root(base_url, proto)
    headers = _request_headers(proto, api_key.strip())
    data = _http_json(f"{root}/models", headers=headers, payload=None, timeout=18.0)
    models: set[str] = set()
    if proto == "gemini":
        for row in data.get("models") or []:
            if isinstance(row, dict) and row.get("name"):
                methods = row.get("supportedGenerationMethods") or ["generateContent"]
                if "generateContent" in methods:
                    models.add(str(row["name"]).removeprefix("models/"))
    else:
        for row in data.get("data") or []:
            if isinstance(row, dict) and row.get("id"):
                models.add(str(row["id"]))
    return sorted(m for m in models if m and m != api_key)


def _extract_multimodal_parts(content: Any) -> list[dict[str, Any]]:
    """将 ai_assist.image_content 产出的内容列表规范为通用多模态块列表（text / image）。"""
    if not isinstance(content, list):
        return [{"kind": "text", "text": str(content or "")}]
    out: list[dict[str, Any]] = []
    for blk in content:
        if not isinstance(blk, dict):
            out.append({"kind": "text", "text": str(blk)})
            continue
        btype = str(blk.get("type") or "")
        if btype == "text" or "text" in blk:
            out.append({"kind": "text", "text": str(blk.get("text") or "")})
        elif btype == "image" and isinstance(blk.get("source"), dict):
            src = blk["source"]
            out.append({"kind": "image", "mime": str(src.get("media_type") or "image/png"), "data": str(src.get("data") or "")})
        elif btype == "image_url" and isinstance(blk.get("image_url"), dict):
            url = str(blk["image_url"].get("url") or "")
            if url.startswith("data:") and "," in url:
                head, b64 = url.split(",", 1)
                mime = head[5:].split(";", 1)[0] or "image/png"
                out.append({"kind": "image", "mime": mime, "data": b64})
        elif isinstance(blk.get("inline_data") or blk.get("inlineData"), dict):
            inl = blk.get("inline_data") or blk["inlineData"]
            out.append({"kind": "image", "mime": str(inl.get("mime_type") or inl.get("mimeType") or "image/png"), "data": str(inl.get("data") or "")})
    return out or [{"kind": "text", "text": ""}]


def _content_for_protocol(content: Any, proto: str) -> Any:
    if not isinstance(content, list):
        return str(content or "") if proto != "gemini" else [{"text": str(content or "")}]
    parts = _extract_multimodal_parts(content)
    if proto == "anthropic":
        out = []
        for p in parts:
            if p["kind"] == "image" and p.get("data"):
                out.append({"type": "image", "source": {"type": "base64", "media_type": p["mime"], "data": p["data"]}})
            else:
                out.append({"type": "text", "text": p.get("text") or ""})
        return out
    if proto == "gemini":
        out = []
        for p in parts:
            if p["kind"] == "image" and p.get("data"):
                out.append({"inlineData": {"mimeType": p["mime"], "data": p["data"]}})
            else:
                out.append({"text": p.get("text") or ""})
        return out
    out = []
    for p in parts:
        if p["kind"] == "image" and p.get("data"):
            img_obj = {"url": f"data:{p['mime']};base64,{p['data']}"}
            if p.get("detail"):
                img_obj["detail"] = p["detail"]
            out.append({"type": "image_url", "image_url": img_obj})
        else:
            out.append({"type": "text", "text": p.get("text") or ""})
    return out


_COURSE_ID_ALIASES: dict[str, str] = {
    "math": "oep",
    "gaokao_math": "oep",
    "gk_math": "oep",
    "gk_english": "gaokao_english",
    "gaokao_eng": "gaokao_english",
}


def _normalize_course_id(course: str) -> str:
    cid = str(course or "").strip().lower()[:40]
    return _COURSE_ID_ALIASES.get(cid, cid)


def _normalize_course_style_map(raw: Any) -> dict[str, str]:
    """把按学科保存的补充风格统一到规范课程 id（旧数据可能仍用 math/gk_* 别名）。"""
    out: dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        text = str(value or "").strip()[:2000]
        if not text:
            continue
        cid = _normalize_course_id(key)
        if not cid:
            continue
        # 规范 key 优先；仅当还没有值时采用别名 key 的内容。
        if cid not in out or str(key or "").strip().lower() == cid:
            out[cid] = text
    return out


def _build_image_user_content(
    prof: dict[str, Any],
    img_data_url: str | list[str],
    prompt_text: str,
    *,
    max_bytes: int | None = 6 * 1024 * 1024,
    max_images: int = 6,
    image_metas: list[dict[str, Any]] | None = None,
    label_pages: bool = True,
) -> Any:
    """将 data:image/... 解码并封装为多模态用户消息块（多图交错插入页码/角色标签）。"""
    import ai_assist
    from . import image_pipeline

    if isinstance(img_data_url, list):
        cleaned = [u for u in img_data_url if isinstance(u, str) and u.strip()]
        if len(cleaned) != len([u for u in img_data_url if u is not None and str(u).strip()]):
            raise ValueError("作答图片无效，请重新上传。")
        if len(cleaned) > max_images:
            raise ValueError(f"单次最多上传 {max_images} 张图片，请分批或裁剪后重试。")
        total = len(cleaned)
        blocks = []
        role_zh = {
            "answer": "正式作答",
            "draft": "草稿演算",
            "diagram": "作图/图示",
            "essay_page": "作文页",
            "correction": "订正重拍",
            "question": "题目图",
        }
        img_prof = dict(prof, _course=True, _has_images=True, _force_high_detail=True, _image_count=max(1, total))
        for idx, url in enumerate(cleaned):
            parts = _build_image_user_content(
                dict(img_prof, _image_index=idx + 1), url, "", max_bytes=max_bytes, label_pages=False
            )
            img_blocks = [b for b in parts if isinstance(b, dict) and ("image" in b.get("type", "") or "inlineData" in b)]
            if label_pages and total >= 1:
                meta = image_metas[idx] if (isinstance(image_metas, list) and idx < len(image_metas) and isinstance(image_metas[idx], dict)) else {}
                r_label = role_zh.get(str(meta.get("role") or "answer"), "正式作答")
                note = str(meta.get("note") or "").strip()
                tag = f"【第 {idx + 1}/{total} 页 · {r_label}{' · ' + note if note else ''}】"
                blocks.append({"type": "text", "text": tag} if prof.get("protocol") != "gemini" else {"text": tag})
            blocks.extend(img_blocks)
        if blocks:
            blocks.append({"type": "text", "text": prompt_text} if prof.get("protocol") != "gemini" else {"text": prompt_text})
        return blocks or prompt_text
    if not isinstance(img_data_url, str):
        raise ValueError("作答图片无效，请重新上传。")
    header, _, encoded = img_data_url.partition(",")
    if not header.startswith("data:image/") or not header.endswith(";base64") or not encoded:
        raise ValueError("作答图片无效，请重新上传。")
    idx_no = int(prof.get("_image_index") or 1)
    raw_hard_limit = max(int(max_bytes or 0), 20 * 1024 * 1024)
    if len(encoded) > ((raw_hard_limit + 2) // 3) * 4 + 16:
        raise ValueError(
            f"第 {idx_no} 张作答图片过大（base64 约 {len(encoded) / (1024 * 1024):.2f} MB，原始上限 {raw_hard_limit / (1024 * 1024):.2f} MB），请压缩后上传。"
        )
    try:
        image_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        raise ValueError("作答图片无效，请重新上传。") from None
    if len(image_bytes) > raw_hard_limit:
        raise ValueError(
            f"第 {idx_no} 张作答图片过大（{len(image_bytes) / (1024 * 1024):.2f} MB，上限 {raw_hard_limit / (1024 * 1024):.2f} MB），请压缩后上传。"
        )
    mime = ai_assist.image_mime(image_bytes)
    if not mime:
        raise ValueError("仅支持 PNG / JPG / WEBP / GIF 图片。")
    proto = str(prof.get("protocol") or "openai").strip().lower()
    image_count = max(1, int(prof.get("_image_count") or 1))
    image_bytes, mime, _meta = image_pipeline.prepare_grade_image(
        image_bytes,
        mime=mime,
        protocol=proto,
        model=str(prof.get("model") or ""),
        image_count=image_count,
        max_bytes=max_bytes,
    )
    eff_max, _max_side, b64_limit = image_pipeline._effective_budget(proto, image_count, max_bytes)
    if eff_max and len(image_bytes) > eff_max:
        raise ValueError(
            f"第 {idx_no} 张作答图片压缩后仍超上限（{len(image_bytes) / (1024 * 1024):.2f} MB，上限 {eff_max / (1024 * 1024):.2f} MB），请裁剪或降低分辨率后上传。"
        )
    if b64_limit and image_pipeline.b64_size_for(len(image_bytes)) > b64_limit:
        b64_sz = image_pipeline.b64_size_for(len(image_bytes))
        raise ValueError(
            f"第 {idx_no} 张作答图片 base64 体积超协议上限（{b64_sz / 1_000_000:.2f} MB，上限 {b64_limit / 1_000_000:.2f} MB），请裁剪后上传。"
        )
    img_prof = dict(prof, _course=True, _has_images=True, _force_high_detail=True)
    parts = [*ai_assist.image_content(img_prof, image_bytes, mime, prompt_text)]
    if label_pages and prompt_text:
        tag = "【第 1/1 页 · 正式作答】"
        parts.insert(0, {"type": "text", "text": tag} if prof.get("protocol") != "gemini" else {"text": tag})
    return parts


def call_model_text(profile: dict[str, Any], system: str, messages: list[dict[str, Any]], *,
                    json_output: bool = False, cache: bool = False,
                    max_tokens: int | None = None, temperature: float | None = None,
                    timeout: float | None = None) -> str:
    from ai_assist.quality import course_profile, apply_effort
    profile = course_profile(profile, profile.get("_task_effort", "high"))
    if profile.get('_practice'):
        profile['_module'] = 'practice'
        # 出题、正式判题与独立复核不继承辅导会话。
        if profile.get('_task') != '刷题讲解':
            profile['_session_isolated'] = True
            profile.pop('_session_store', None)
            profile.pop('_session_key', None)
    req_tokens = int(max_tokens) if max_tokens and int(max_tokens) > 0 else (4096 if json_output else 2048)
    req_timeout = float(timeout) if timeout and float(timeout) > 0 else 240.0
    # 优先沿用 OIT 全局 ai_assist.chat_messages（支持 OIT 全协议、多模态图片与 CLI 配置）
    if isinstance(profile, dict) and ("config_id" in profile or "provider" in profile or "preset" in profile or "kind" in profile):
        import ai_assist
        norm_msgs = []
        for m in messages:
            role = "assistant" if m.get("role") == "assistant" else "user"
            content = m.get("content")
            if isinstance(content, list):
                norm_msgs.append({"role": role, "content": content})
            else:
                norm_msgs.append({"role": role, "content": str(content or "")})
        temp = temperature if temperature is not None else profile.get("_temperature_override")
        if temp is None:
            temp = 0.0 if (json_output and profile.get("_has_images")) else (0.3 if json_output else 0.7)
        raw = ai_assist.chat_messages(
            profile,
            system,
            norm_msgs,
            max_tokens=req_tokens, think=profile.get("effort") != "default",
            temperature=float(temp),
            timeout=req_timeout,
            cache=bool(cache),
            on_delta=(lambda _t: None) if not ai_assist.is_cli_profile(profile) else None,
        )
        text = str(raw or "").strip()
        if not text:
            raise RuntimeError("模型返回为空。")
        return text

    proto = str(profile.get("protocol") or "openai")
    if proto not in AI_PROTOCOLS:
        proto = "openai"
    base_url = str(profile.get("base_url") or "").strip()
    api_key = str(profile.get("api_key") or "").strip()
    model_name = str(profile.get("model") or "").strip()
    if not base_url or not api_key or not model_name:
        raise RuntimeError("模型配置不完整，请先在「模型配置」中设置服务地址、模型名与 API Key。")

    root = _api_root(base_url, proto)
    headers = _request_headers(proto, api_key)
    from ai_assist.request_policy import dispatch, budget
    from ai_assist.ai_common import AIError
    limit = budget(profile, req_tokens)

    def request(url, payload):
        def send(body):
            try:
                return _http_json(url, headers=headers, payload=body, timeout=req_timeout)
            except RuntimeError as exc:
                raise AIError("http", str(exc).replace("模型服务返回 HTTP ", "服务商返回 ")) from exc
        try:
            return dispatch(profile, payload, send)
        except AIError as exc:
            raise RuntimeError(exc.message) from exc

    if proto == "anthropic":
        anth_msgs = [
            {"role": "assistant" if m.get("role") == "assistant" else "user", "content": _content_for_protocol(m.get("content"), "anthropic")}
            for m in messages
        ]
        sys_field: Any = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}] if (cache and system) else system
        payload: dict[str, Any] = {
            "model": model_name,
            "max_tokens": limit,
            "system": sys_field,
            "messages": anth_msgs,
        }
        from ai_assist.ai_config import think_on_field
        if profile.get("effort") != "default":
            payload["thinking"] = think_on_field(profile)
        apply_effort(profile, payload)
        if profile.get("_temperature_override") is not None and "thinking" not in payload:
            payload["temperature"] = float(profile["_temperature_override"])
        data = request(f"{root}/messages", payload)
        stop_reason = str(data.get("stop_reason") or "").strip().lower()
        if stop_reason == "refusal":
            raise RuntimeError("Anthropic 模型拒绝回答本次请求（stop_reason=refusal）。")
        if stop_reason == "max_tokens":
            raise RuntimeError("Anthropic 输出达到 max_tokens 上限被截断，请重试或精简上下文。")
        parts = [
            str(block.get("text") or "")
            for block in (data.get("content") or [])
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        text = "\n".join(p for p in parts if p).strip()
        if not text:
            raise RuntimeError("Anthropic 模型未返回文本。")
        return text

    if proto == "gemini":
        contents = [
            {
                "role": "model" if m.get("role") == "assistant" else "user",
                "parts": _content_for_protocol(m.get("content"), "gemini"),
            }
            for m in messages
        ]
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
        }
        if json_output:
            payload["generationConfig"] = {"responseMimeType": "application/json"}
        payload.setdefault("generationConfig", {})["maxOutputTokens"] = limit
        if profile.get("_temperature_override") is not None:
            payload["generationConfig"]["temperature"] = float(profile["_temperature_override"])
        apply_effort(profile, payload)
        url = f"{root}/models/{urllib.parse.quote(model_name, safe='')}:generateContent"
        data = request(url, payload)
        prompt_fb = data.get("promptFeedback") or {}
        block_reason = str(prompt_fb.get("blockReason") or "").strip() if isinstance(prompt_fb, dict) else ""
        if block_reason:
            raise RuntimeError(f"Gemini 请求被拦截（blockReason={block_reason}）。")
        cands = data.get("candidates") or []
        parts = []
        if cands and isinstance(cands[0], dict):
            finish_reason = str(cands[0].get("finishReason") or "").strip().upper()
            if finish_reason and finish_reason not in ("STOP", ""):
                raise RuntimeError(f"Gemini 输出异常结束（finishReason={finish_reason}）。")
            content = cands[0].get("content") or {}
            for p in content.get("parts") or []:
                if isinstance(p, dict) and not p.get("thought") and p.get("text"):
                    parts.append(str(p["text"]))
        text = "\n".join(parts).strip()
        if not text:
            raise RuntimeError("Gemini 模型未返回文本。")
        return text

    # OpenAI 兼容
    oai_msgs = [{"role": "system", "content": system}]
    for m in messages:
        oai_msgs.append({
            "role": "assistant" if m.get("role") == "assistant" else "user",
            "content": _content_for_protocol(m.get("content"), "openai"),
        })
    from ai_assist.ai_config import is_openai_reasoning
    from ai_assist.quality import quality
    force_high = bool(profile.get("_force_high_detail") or profile.get("_has_images") or profile.get("_course"))
    if is_openai_reasoning(profile) or model_name.startswith("gpt-") or force_high:
        for message in oai_msgs:
            if isinstance(message["content"], list):
                for part in message["content"]:
                    if "image_url" in part and "detail" not in part["image_url"]:
                        part["image_url"]["detail"] = "low" if (quality(profile) == "economy" and not force_high) else "high"
    payload = apply_effort(profile, {"model": model_name, "messages": oai_msgs, "max_tokens": limit})
    if is_openai_reasoning(profile):
        if "max_tokens" in payload:
            payload["max_completion_tokens"] = payload.pop("max_tokens")
        payload.pop("temperature", None)
    if profile.get("_temperature_override") is not None and not is_openai_reasoning(profile):
        payload["temperature"] = float(profile["_temperature_override"])
    if json_output:
        payload["response_format"] = {"type": "json_object"}
    data = request(f"{root}/chat/completions", payload)
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise RuntimeError("模型未返回有效回复。")
    finish_reason = str(choices[0].get("finish_reason") or "").strip().lower()
    if finish_reason == "length":
        raise RuntimeError("模型输出达到长度上限被截断（finish_reason=length）。")
    if finish_reason == "content_filter":
        raise RuntimeError("模型输出被安全策略过滤（finish_reason=content_filter）。")
    msg = choices[0].get("message") or {}
    text = str(msg.get("content") or "").strip()
    if not text:
        raise RuntimeError("模型返回为空。")
    return text


def make_chat_fn(profile: dict[str, Any]):
    """为旧课程评分器/推荐器构造兼容 chat_messages 的调用函数（兼容位置参数与关键字参数）。"""
    if isinstance(profile, dict) and profile.get("protocol") in AI_PROTOCOLS:
        def _oep_chat(prof, *args, **kwargs):
            kw = {
                "max_tokens": kwargs.get("max_tokens"),
                "temperature": kwargs.get("temperature"),
                "timeout": kwargs.get("timeout"),
            }
            if "system" in kwargs:
                system = str(kwargs["system"] or "")
                messages = args[0] if args else []
                wants_json = bool(kwargs.get("json_output", "json" in system.lower()))
                return call_model_text(prof, system, messages, json_output=wants_json, **kw), {}
            system = str(args[0] if len(args) > 0 else "")
            messages = args[1] if len(args) > 1 else []
            wants_json = bool(kwargs.get("json_output", "json" in system.lower()))
            return call_model_text(prof, system, messages, json_output=wants_json, **kw)
        return _oep_chat
    return None


_AUTO_REVIEW_RE = re.compile(
    r"\[\[\s*AUTO_REVIEW\s*[:：]\s*(.+?)\s*\]\]",
    re.IGNORECASE | re.DOTALL,
)
_AUTO_REVIEW_GUIDE = (
    "\n\n【内部自适应评阅标记（系统展示前自动剥离，勿在正文提及）】"
    "在回复最末尾另起一行附加："
    "`[[AUTO_REVIEW: confidence=high|medium|low; need_second=true|false; reason=简短原因]]`。"
    "当答案明确且推理把握高时填 confidence=high; need_second=false；"
    "当存在手写辨认歧义、多步复杂推导、边界条件存疑或你对判分没有十足把握时，填 confidence=low 或 need_second=true。"
)
_IMG_UNCERTAIN_RE = re.compile(r"看不清|模糊|辨认|字迹|潦草|可能写的是|难以辨认|疑似|反光|过暗|遮挡|不确定你写")
_COMPLEX_PROMPT_RE = re.compile(r"证明|求证|分类讨论|恒成立|存在性|压轴|综合|导数|解析几何|电磁感应|动量守恒|受力分析|数列递推|立体几何")
_TEXT_UNCERTAIN_RE = re.compile(r"不太确定|存疑|待核|可能漏|也许有误|请核对|有歧义|难以判断")
_PASS_HINT_RE = re.compile(r"回答正确|完全正确|解答正确|正确通过|本题通过|思路正确|作答正确|做对了|没问题|\[NEXT_READY\]", re.I)
_FAIL_HINT_RE = re.compile(r"有误|错误|未通过|不正确|不对|漏掉|遗漏|少考虑|计算出错|符号错|答错了|需修改|还需要改|未完成")


def _parse_and_strip_auto_review(text: str) -> tuple[str, dict[str, Any]]:
    raw = str(text or "")
    meta: dict[str, Any] = {"confidence": "", "need_second": False, "reason": ""}
    m = None
    for m in _AUTO_REVIEW_RE.finditer(raw):
        pass
    if m:
        body = m.group(1)
        cm = re.search(r"confidence\s*=\s*(high|medium|low)", body, re.I)
        if cm:
            meta["confidence"] = cm.group(1).lower()
        nm = re.search(r"need_second\s*=\s*(true|false|1|0|yes|no)", body, re.I)
        if nm:
            meta["need_second"] = nm.group(1).lower() in ("true", "1", "yes")
        rm = re.search(r"reason\s*=\s*([^;；\n]+)", body, re.I)
        if rm:
            meta["reason"] = rm.group(1).strip()[:80]
    cleaned = _AUTO_REVIEW_RE.sub("", raw).strip()
    return cleaned, meta


def _needs_auto_second_review(
    prompt: str,
    primary_text: str,
    meta: dict[str, Any],
    *,
    has_student_images: bool = False,
) -> tuple[bool, str]:
    if meta.get("need_second"):
        return True, str(meta.get("reason") or "模型自评需复核")
    conf = str(meta.get("confidence") or "").lower()
    if conf == "low":
        return True, str(meta.get("reason") or "低置信度判分")
    if has_student_images and _IMG_UNCERTAIN_RE.search(primary_text):
        return True, "手写识别存在歧义"
    if _TEXT_UNCERTAIN_RE.search(primary_text):
        return True, "初审结论存在不确定性"
    p_txt = str(prompt or "")
    is_complex = len(p_txt) >= 260 or bool(_COMPLEX_PROMPT_RE.search(p_txt))
    if conf == "medium" and (has_student_images or is_complex):
        return True, "中等置信度且含图片或复杂推导"
    if is_complex and has_student_images:
        return True, "含作答图片的复杂推导题"
    return False, ""


def _infer_review_verdict(text: str) -> str:
    s = str(text or "")
    if re.search(r"\[NEXT_READY\]\s*$", s, re.I):
        return "pass"
    tail = s[-280:] if len(s) > 280 else s
    has_pass = bool(_PASS_HINT_RE.search(tail))
    has_fail = bool(_FAIL_HINT_RE.search(tail))
    if has_pass and not has_fail:
        return "pass"
    if has_fail and not has_pass:
        return "fail"
    if has_pass and has_fail:
        return "mixed"
    return "unknown"


def _auto_reviews_conflict(primary_text: str, aux_text: str, aux_meta: dict[str, Any]) -> tuple[bool, str]:
    if aux_meta.get("need_second") or str(aux_meta.get("confidence") or "").lower() == "low":
        return True, "辅助评阅提示低置信度或建议复核"
    v1 = _infer_review_verdict(primary_text)
    v2 = _infer_review_verdict(aux_text)
    if v1 in ("pass", "fail") and v2 in ("pass", "fail") and v1 != v2:
        return True, f"评阅结论冲突（{v1} vs {v2}）"
    if (v1 == "pass" and v2 == "mixed") or (v1 == "mixed" and v2 == "pass"):
        return True, "通过判断存在保留意见"
    return False, ""


def _default_ai_state() -> dict[str, Any]:
    return {
        "version": 1,
        "models": {
            "profiles": [],
            "main": None,
            "roles": {r: None for r in ALL_AI_ROLES},
        },
        "teacher_style": {
            "preset": DEFAULT_TEACHER_PRESET,
            "custom": "",
            "by_course": {},
            "updated_at": "",
        },
        "teacher_notes": [],
        "context": {
            "auto_compress": True,
            "compress_ratio_pct": 20,
            "context_window_tokens": 32000,
            "estimated_token_threshold": 6400,
            "summary": "",
            "summary_through_id": 0,
            "summary_updated_at": "",
            "by_course": {},
            "shared_notes": [],
            "live_memories": [],
            "next_exchange_id": 1,
            "next_memory_id": 1,
            "exchanges": [],
        },
        "external_problems": [],
        "cli_sessions": {},
    }


def _estimate_tokens(text: str) -> int:
    s = str(text or "")
    if not s:
        return 0
    return max(1, int(len(s) / 2.2))


def _strip_teacher_reference_sections(text: str) -> str:
    """从历史教师对话中移除旧版本自动附加的标准答案与解析。"""
    return _TEACHER_REFERENCE_SECTION_RE.sub("", str(text or "")).strip()


def format_ai_learner_memory_context(snapshot: dict[str, Any] | None) -> str:
    """将 CourseAIStore.learner_memory_snapshot() 格式化为供出题模型只读参考的精简画像段落。"""
    if not isinstance(snapshot, dict):
        return ""
    lines: list[str] = []
    summary = " ".join(str(snapshot.get("summary") or "").split())
    if summary:
        lines.append("- 本学科教学观察摘要：" + (summary if len(summary) <= 320 else summary[:319] + "…"))
    live = [str(x).strip() for x in (snapshot.get("live_memories") or []) if str(x or "").strip()][:4]
    if live:
        lines.append("- 近期学习动态：" + "；".join(x[:80] for x in live))
    shared = [str(x).strip() for x in (snapshot.get("shared_notes") or []) if str(x or "").strip()][:5]
    if shared:
        lines.append("- 跨科学习习惯与易错倾向：" + "；".join(x[:80] for x in shared))
    if not lines:
        return ""
    return "【私教长期观察摘要（仅供选题、难度与设问纠偏参考，严禁泄露内部记忆原话）】\n" + "\n".join(lines)


def verify_and_correct_exercise(
    profile: dict[str, Any] | None,
    exercise: dict[str, Any],
    *,
    subject: str = "",
    media_store: Any = None,
    fallback_profiles: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    max_retries: int = 2,
) -> dict[str, Any]:
    """由检验模型完整解题、生成解析并修正题目，显式写入 verification 状态与重试记录。"""
    if not isinstance(exercise, dict):
        return exercise
    import time
    from .question_images import load_question_images
    from .vision_pipeline import _is_vision_error, check_vision_profile
    out = dict(exercise)
    candidates = [p for p in [profile, *(fallback_profiles or ())] if isinstance(p, dict) and p]
    if not candidates:
        out["verified"] = False
        out["verification"] = {
            "status": "failed_unverified",
            "image_seen": False,
            "attempts": 0,
            "latency_ms": 0,
            "model": "",
            "error_kind": "no_verifier",
            "error_message": "未配置独立验证模型",
            "diff_fields": [],
        }
        return out

    payload = {
        "stem": str(exercise.get("stem") or ""),
        "question_type": str(exercise.get("question_type") or "open_ended"),
        "options": exercise.get("options") or [],
        "question_prompt": str(exercise.get("question_prompt") or ""),
        "answer": str(exercise.get("expected_answer") or exercise.get("answer") or ""),
        "solution": str(exercise.get("solution") or ""),
    }
    base_system = (
        "你是课程系统的检验模型。请先不要参考题目附带的答案和解析，独立、完整地解出这道题，"
        "给出严谨的分步解析与最终答案；再把你的结果与出题方给出的题干、答案、解析逐项核对。"
        "请检查题干条件、设问、答案和解析是否一致、完整且无事实或计算错误。"
        f"{PERSONAL_USE_COPYRIGHT_NOTE}"
        "若发现错误、歧义、遗漏或解析不完整，你有权直接修正题目。"
        "只输出 JSON 对象，字段为 valid、stem、answer、solution。"
        "无论你是否修改题目，answer 和 solution 都必须是检验模型独立求解得到的最终标准答案与完整解析，"
        "不得照抄出题方解析。"
        "stem 为检验后的完整题干（无需修改时原样返回）；如有些题目无需改题干，也必须给出完整 stem。"
        "不得改变原题的 question_type 或 options。"
        "若修改题干，必须同步修正 answer 和 solution。"
        "valid 表示原题（在独立求解前）是否无需修改即正确。"
        "若没有错误，原样返回三个文本字段；不要添加解释或 Markdown。"
    )
    user = json.dumps({"subject": subject, "exercise": payload}, ensure_ascii=False)
    t0 = time.monotonic()
    attempts = 0
    last_err_kind = "unknown"
    last_err_msg = ""
    last_model = ""

    plan = []
    for i in range(max(1, int(max_retries))):
        plan.append(candidates[min(i, len(candidates) - 1)])
    if len(candidates) > 1 and candidates[1] not in plan:
        plan.append(candidates[1])

    prev_prof = None
    prev_non_retryable = False
    for prof in plan:
        if prev_prof is prof and prev_non_retryable:
            continue
        prev_prof = prof
        prev_non_retryable = False
        attempts += 1
        last_model = str(prof.get("model") or prof.get("label") or "")
        q_urls, q_metas = load_question_images(
            exercise,
            media_store,
            protocol=str(prof.get("protocol") or "openai"),
            model=str(prof.get("model") or ""),
        )
        expected_images = exercise.get("question_image_refs") or exercise.get("question_images") or []
        has_q_media = bool(q_urls or expected_images)
        can_send_imgs = bool(q_urls) and len(q_urls) == len(expected_images) and check_vision_profile(prof)[0]
        if has_q_media and not can_send_imgs:
            last_err_kind = "vision_unavailable"
            last_err_msg = "配图题检验模型无法读取或不支持题目图片，无法完成内容核验"
            prev_non_retryable = True
            continue
        saw_images = can_send_imgs
        sys_txt = base_system + (
            "所附「题目图」是题干的一部分，请一并核对其图示信息、条件与文字题干、答案、解析是否一致。"
            if can_send_imgs
            else ""
        )
        if can_send_imgs:
            try:
                user_content: Any = _build_image_user_content(
                    prof,
                    q_urls,
                    user,
                    image_metas=q_metas,
                    label_pages=True,
                    max_images=max(6, len(q_urls)),
                )
            except Exception:
                saw_images = False
                can_send_imgs = False
                if has_q_media:
                    last_err_kind = "vision_unavailable"
                    last_err_msg = "配图题图片构造失败，检验模型未看到题目图片"
                    continue
                user_content = user
                sys_txt = base_system
        else:
            user_content = user
        try:
            raw = call_model_text(prof, sys_txt, [{"role": "user", "content": user_content}], json_output=True)
            checked = extract_json_object(raw)
        except Exception as exc:
            if can_send_imgs and _is_vision_error(exc):
                saw_images = False
                if has_q_media:
                    last_err_kind = "vision_unavailable"
                    last_err_msg = "检验模型拒绝图片输入，配图题无法完成视觉核验"
                    prev_non_retryable = True
                    continue
                try:
                    raw = call_model_text(prof, base_system, [{"role": "user", "content": user}], json_output=True)
                    checked = extract_json_object(raw)
                except Exception as exc2:
                    last_err_kind = "call_error"
                    last_err_msg = str(exc2).strip()[:200]
                    prev_non_retryable = bool(re.search(r"HTTP\s*(?:400|401|403|404|422)|服务商返回\s*(?:400|401|403|404|422)|API Key|配置不完整", last_err_msg, re.I))
                    continue
            else:
                last_err_kind = "call_error"
                last_err_msg = str(exc).strip()[:200]
                prev_non_retryable = bool(re.search(r"HTTP\s*(?:400|401|403|404|422)|服务商返回\s*(?:400|401|403|404|422)|API Key|配置不完整", last_err_msg, re.I))
                continue
        if not isinstance(checked, dict) or not isinstance(checked.get("valid"), bool):
            last_err_kind = "invalid_json"
            last_err_msg = "验证模型未返回含 valid 布尔值的合法 JSON"
            continue
        stem = str(checked.get("stem") or "").strip()
        answer = exercise_answer(checked)
        solution = str(checked.get("solution") or "").strip()
        if not solution:
            last_err_kind = "invalid_json"
            last_err_msg = "检验模型未返回完整解析"
            continue
        if not answer and checked["valid"]:
            last_err_kind = "invalid_json"
            last_err_msg = "检验模型未返回独立答案"
            continue
        if not checked["valid"] and not (answer and solution):
            out["verified"] = False
            out["verified_by"] = "verifier"
            out["verification_valid"] = False
            out["verification"] = {
                "status": "rejected",
                "image_seen": bool(saw_images),
                "attempts": attempts,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "model": last_model,
                "error_kind": "incomplete_correction",
                "error_message": "检验模型判定题目有误，但未提供完整答案与解析",
                "diff_fields": [],
            }
            return out
        if has_q_media and not saw_images:
            last_err_kind = "vision_unavailable"
            last_err_msg = "配图题检验模型未看到题目图片，无法标为已验证"
            continue
        diffs: list[str] = []
        if stem and stem != payload["stem"]:
            out["stem"] = stem
            diffs.append("stem")
        if answer and answer != payload["answer"]:
            out["expected_answer"] = answer
            if "answer" in out:
                out["answer"] = answer
            diffs.append("answer")
        if solution != payload["solution"]:
            out["solution"] = solution
            diffs.append("solution")
        status = "corrected" if (diffs or not checked["valid"]) else "verified"
        if out.get("stem") and (out.get("expected_answer") or out.get("answer")):
            out["verified_by"] = "verifier"
            out["verification_valid"] = bool(checked["valid"])
            out["verified"] = True
        out["verification"] = {
            "status": status,
            "image_seen": bool(saw_images),
            "attempts": attempts,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "model": last_model,
            "error_kind": "",
            "error_message": "",
            "diff_fields": diffs,
        }
        return out

    out["verified"] = False
    out["verification"] = {
        "status": "failed_unverified",
        "image_seen": False,
        "attempts": attempts,
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "model": last_model,
        "error_kind": last_err_kind,
        "error_message": last_err_msg,
        "diff_fields": [],
    }
    return out


class CourseAIStore:
    """持久化 OEP 风格课程 AI 配置、授课教师风格与跨学科统一上下文。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir)
        self.course_dir = os.path.join(self.data_dir, "course")
        self.path = os.path.join(self.course_dir, "course_ai_state.json")
        self._lock = threading.RLock()
        self._compress_inflight: set[str] = set()
        self._state = self._load()

    def _load(self) -> dict[str, Any]:
        raw = read_json(self.path)
        if not isinstance(raw, dict):
            return _default_ai_state()
        return self._normalize(raw)

    @staticmethod
    def _normalize(raw: dict[str, Any]) -> dict[str, Any]:
        st = _default_ai_state()
        models = raw.get("models")
        if isinstance(models, dict):
            profiles = []
            for p in models.get("profiles") or []:
                if not isinstance(p, dict) or not p.get("id"):
                    continue
                proto = str(p.get("protocol") or "openai")
                raw_key = str(p.get("api_key") or "").strip()
                if not raw_key and p.get("api_key_enc"):
                    try:
                        from ai_assist.ai_key import decrypt_key
                        raw_key = decrypt_key(str(p.get("api_key_enc") or ""))
                    except Exception:
                        raw_key = ""
                profiles.append({
                    "id": str(p["id"]),
                    "label": str(p.get("label") or "未命名配置")[:60],
                    "protocol": proto if proto in AI_PROTOCOLS else "openai",
                    "base_url": str(p.get("base_url") or "").strip(),
                    "model": str(p.get("model") or "").strip(),
                    "api_key": raw_key,
                    "updated_at": str(p.get("updated_at") or ""),
                    **({"supports_vision": bool(p["supports_vision"])} if "supports_vision" in p and p["supports_vision"] is not None else {}),
                    **({"max_image_bytes": int(p["max_image_bytes"])} if p.get("max_image_bytes") is not None else {}),
                    **({"vision_score_by_subject": dict(p["vision_score_by_subject"])} if isinstance(p.get("vision_score_by_subject"), dict) else {}),
                })
            st["models"]["profiles"] = profiles
            main_id = str(models.get("main") or "").strip() or None
            # 复用 OIT 全局配置 ID 时，main_id 可能不在本地 profiles 列表中，保留原值不强制覆盖
            st["models"]["main"] = main_id or (profiles[0]["id"] if profiles else None)
            roles_raw = models.get("roles") or {}
            for r in ALL_AI_ROLES:
                rid = str(roles_raw.get(r) or "").strip() or None
                # 课程模块现在复用 OIT 全局配置 ID（不一定在本地 profiles 列表中），
                # 因此仅在 rid 为空时置 None，不再因为本地 profiles 为空而清空角色分配。
                st["models"]["roles"][r] = rid

        ts = raw.get("teacher_style")
        if isinstance(ts, dict):
            preset = str(ts.get("preset") or DEFAULT_TEACHER_PRESET).strip()
            st["teacher_style"]["preset"] = preset if preset in TEACHER_STYLE_PRESETS else DEFAULT_TEACHER_PRESET
            st["teacher_style"]["custom"] = str(ts.get("custom") or "")[:2000]
            bc = ts.get("by_course")
            if isinstance(bc, dict):
                st["teacher_style"]["by_course"] = _normalize_course_style_map(bc)
            st["teacher_style"]["updated_at"] = str(ts.get("updated_at") or "")

        raw_notes = raw.get("teacher_notes")
        if isinstance(raw_notes, list):
            notes = []
            for row in raw_notes:
                if not isinstance(row, dict):
                    continue
                msg = str(row.get("message") or "").strip()[:300]
                if not msg:
                    continue
                vis = str(row.get("visibility") or "shareable").strip().lower()
                if vis not in ("shareable", "confidential"):
                    vis = "shareable"
                notes.append({
                    "id": str(row.get("id") or uuid.uuid4().hex[:10]),
                    "sender": str(row.get("sender") or "Claudia")[:40],
                    "course": _normalize_course_id(row.get("course") or ""),
                    "message": msg,
                    "visibility": vis,
                    "created_at": str(row.get("created_at") or _now_iso()),
                    "mentioned_at": str(row.get("mentioned_at") or ""),
                })
            st["teacher_notes"] = notes[-MAX_TEACHER_NOTES:]

        ctx = raw.get("context")
        if isinstance(ctx, dict):
            st["context"]["auto_compress"] = bool(ctx.get("auto_compress", True))
            pct = ctx.get("compress_ratio_pct")
            st["context"]["compress_ratio_pct"] = max(20, min(95, int(pct))) if isinstance(pct, (int, float)) else 20
            win = ctx.get("context_window_tokens")
            st["context"]["context_window_tokens"] = max(4000, min(2_000_000, int(win))) if isinstance(win, int) else 32000
            thr = ctx.get("estimated_token_threshold")
            st["context"]["estimated_token_threshold"] = (
                int(thr) if isinstance(thr, int) and thr > 0
                else int(st["context"]["context_window_tokens"] * st["context"]["compress_ratio_pct"] / 100)
            )
            st["context"]["summary"] = str(ctx.get("summary") or "")
            st["context"]["summary_through_id"] = int(ctx.get("summary_through_id") or 0)
            st["context"]["summary_updated_at"] = str(ctx.get("summary_updated_at") or "")
            by_c_raw = ctx.get("by_course")
            by_c: dict[str, dict[str, Any]] = {}
            if isinstance(by_c_raw, dict):
                for ck, cv in by_c_raw.items():
                    c_key = _normalize_course_id(ck)
                    if not c_key or not isinstance(cv, dict):
                        continue
                    slot = {
                        "summary": str(cv.get("summary") or ""),
                        "summary_through_id": int(cv.get("summary_through_id") or 0),
                        "summary_updated_at": str(cv.get("summary_updated_at") or ""),
                    }
                    prev = by_c.get(c_key)
                    if prev is None or slot["summary_through_id"] >= prev["summary_through_id"]:
                        by_c[c_key] = slot
            st["context"]["by_course"] = by_c
            s_notes = []
            for sn in ctx.get("shared_notes") or []:
                if isinstance(sn, dict) and str(sn.get("body") or "").strip():
                    s_notes.append({
                        "id": str(sn.get("id") or uuid.uuid4().hex[:10]),
                        "body": str(sn["body"]).strip()[:240],
                        "source_course": _normalize_course_id(sn.get("source_course") or ""),
                        "created_at": str(sn.get("created_at") or _now_iso()),
                        "updated_at": str(sn.get("updated_at") or sn.get("created_at") or _now_iso()),
                    })
            st["context"]["shared_notes"] = s_notes[-10:]
            mems = []
            max_mid = 0
            for m in ctx.get("live_memories") or []:
                if isinstance(m, dict) and str(m.get("body") or "").strip():
                    mid = int(m.get("id") or (max_mid + 1))
                    max_mid = max(max_mid, mid)
                    mems.append({"id": mid, "body": str(m["body"]).strip()[:360]})
            st["context"]["live_memories"] = mems[:MAX_LIVE_MEMORIES]
            st["context"]["next_memory_id"] = max(int(ctx.get("next_memory_id") or 1), max_mid + 1)

            exs = []
            max_eid = 0
            for e in ctx.get("exchanges") or []:
                if isinstance(e, dict) and str(e.get("prompt") or "").strip():
                    eid = int(e.get("id") or (max_eid + 1))
                    max_eid = max(max_eid, eid)
                    exs.append({
                        "id": eid,
                        "request_id": str(e.get("request_id") or uuid.uuid4().hex),
                        "course": _normalize_course_id(e.get("course") or "music"),
                        "unit": str(e.get("unit") or ""),
                        **{k: str(e[k]) for k in ('practice_key', 'unit_info_snapshot', 'unit_info_hash') if e.get(k)},
                        "prompt": str(e.get("prompt") or ""),
                        "reply": str(e.get("reply") or ""),
                        "model": str(e.get("model") or ""),
                        "created_at": str(e.get("created_at") or _now_iso()),
                        **({"image_refs": list(e["image_refs"])} if isinstance(e.get("image_refs"), list) and e.get("image_refs") else {}),
                    })
            st["context"]["exchanges"] = exs[-400:]
            st["context"]["next_exchange_id"] = max(int(ctx.get("next_exchange_id") or 1), max_eid + 1)

        ext_list = []
        for p in raw.get("external_problems") or []:
            if isinstance(p, dict) and p.get("id"):
                ext_list.append({
                    "id": str(p["id"]),
                    "title": str(p.get("title") or "未命名题目")[:120],
                    "course": _normalize_course_id(p.get("course") or "external"),
                    "content": str(p.get("content") or "")[:24000],
                    "image": str(p.get("image") or "") if p.get("image") else "",
                    "image_path": str(p.get("image_path") or "").strip(),
                    "history": list(p.get("history") or [])[-40:],
                    "created_at": str(p.get("created_at") or _now_iso()),
                })
        st["external_problems"] = ext_list[:60]
        from ai_assist.session_guard import local_sessions
        st['cli_sessions'] = local_sessions(raw.get('cli_sessions'))
        return st

    def _ext_img_dir(self) -> str:
        return os.path.join(self.course_dir, "ext_images")

    def _offload_ext_image(self, pid: str, data_url: str) -> str:
        """将外部题目 base64 图片落盘到 course/ext_images/<id>.<ext>，返回相对文件名。"""
        from . import attempt_media, image_pipeline
        if not data_url or not data_url.startswith("data:image/") or "," not in data_url:
            return ""
        _head, encoded = data_url.split(",", 1)
        try:
            raw = base64.b64decode(encoded, validate=True)
        except Exception:
            return ""
        if not raw or len(raw) > 8 * 1024 * 1024:
            return ""
        fmt = image_pipeline.sniff_image_format(raw)
        if fmt not in ("png", "jpeg", "webp", "gif"):
            return ""
        if fmt == "jpeg":
            stripped = image_pipeline.strip_jpeg_metadata(raw)
            if stripped:
                raw = stripped
        ext = {"png": "png", "jpeg": "jpg", "webp": "webp", "gif": "gif"}[fmt]
        img_dir = self._ext_img_dir()
        os.makedirs(img_dir, exist_ok=True)
        fname = f"{pid}.{ext}"
        fpath = os.path.join(img_dir, fname)
        payload = attempt_media.seal_media(raw)
        tmp = f"{fpath}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "wb") as fh:
                fh.write(payload)
                fh.flush()
                try:
                    os.fsync(fh.fileno())
                except OSError:
                    pass
            os.replace(tmp, fpath)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return fname

    def _load_ext_image(self, image_path: str) -> str:
        from . import attempt_media, image_pipeline
        if not image_path:
            return ""
        safe_name = os.path.basename(str(image_path))
        fpath = os.path.join(self._ext_img_dir(), safe_name)
        if not os.path.isfile(fpath):
            return ""
        try:
            with open(fpath, "rb") as fh:
                raw = fh.read()
            if raw.startswith(attempt_media.MAGIC):
                raw = attempt_media.unseal_media(raw)
            fmt = image_pipeline.sniff_image_format(raw)
            if not fmt:
                return ""
            ext = os.path.splitext(safe_name)[1].lower().lstrip(".")
            mime = image_pipeline.mime_for_format(fmt) or {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}.get(ext, "image/png")
            return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        except Exception:
            return ""

    def _delete_ext_image(self, image_path: str) -> None:
        if not image_path:
            return
        safe_name = os.path.basename(str(image_path))
        fpath = os.path.join(self._ext_img_dir(), safe_name)
        if os.path.isfile(fpath):
            try:
                os.remove(fpath)
            except OSError:
                pass

    def _save(self):
        # 落盘前：对本地 api_key 做 DPAPI 加密，并将外部题目大体积 base64 图片拆到 ext_images/
        disk = copy.deepcopy(self._state)
        try:
            from ai_assist.ai_key import can_encrypt, encrypt_key
            can_enc = can_encrypt()
        except Exception:
            can_enc = False
            encrypt_key = None  # type: ignore[assignment]
        for p in (disk.get("models") or {}).get("profiles") or []:
            key = str(p.get("api_key") or "").strip()
            if key and can_enc and encrypt_key is not None:
                try:
                    p["api_key_enc"] = encrypt_key(key)
                    p["api_key"] = ""
                except Exception:
                    pass
        mem_by_id = {
            str(item.get("id")): item
            for item in (self._state.get("external_problems") or [])
            if isinstance(item, dict) and item.get("id")
        }
        pending_mem_updates: list[tuple[dict, str]] = []
        for idx, ep in enumerate(disk.get("external_problems") or []):
            inline_img = str(ep.get("image") or "")
            if inline_img.startswith("data:image/"):
                ep_id = str(ep.get("id") or f"ext_{idx}")
                fname = self._offload_ext_image(ep_id, inline_img)
                if fname:
                    ep["image_path"] = fname
                    ep["image"] = ""
                    # 按题目 id 回写内存条目，避免并发增删造成下标错位
                    mem_ep = mem_by_id.get(ep_id)
                    if mem_ep is not None:
                        pending_mem_updates.append((mem_ep, fname))
        atomic_write_json(self.path, disk)
        for mem_ep, fname in pending_mem_updates:
            mem_ep["image_path"] = fname
            mem_ep["image"] = ""

    # ---- 模型配置（脱敏导出，密钥不泄露给前端） ----

    def public_model_config(self) -> dict[str, Any]:
        with self._lock:
            models = self._state["models"]
            pub_profiles = []
            for p in models["profiles"]:
                row = {
                    "id": p["id"],
                    "label": p["label"],
                    "protocol": p["protocol"],
                    "base_url": p["base_url"],
                    "model": p["model"],
                    "has_key": bool(p.get("api_key")),
                    "updated_at": p.get("updated_at") or "",
                }
                if "supports_vision" in p and p["supports_vision"] is not None:
                    row["supports_vision"] = bool(p["supports_vision"])
                if p.get("max_image_bytes") is not None:
                    row["max_image_bytes"] = int(p["max_image_bytes"])
                if isinstance(p.get("vision_score_by_subject"), dict):
                    row["vision_score_by_subject"] = dict(p["vision_score_by_subject"])
                pub_profiles.append(row)
            return {
                "profiles": pub_profiles,
                "main": models["main"],
                "roles": copy.deepcopy(models["roles"]),
                "role_labels": dict(AI_ROLE_LABELS),
            }

    def save_profile(
        self,
        *,
        label: str,
        protocol: str,
        base_url: str,
        model: str,
        api_key: str = "",
        profile_id: str | None = None,
    ) -> dict[str, Any]:
        lbl = str(label or "").strip()
        proto = str(protocol or "openai").strip()
        url = str(base_url or "").strip()
        mdl = str(model or "").strip()
        key = str(api_key or "").strip()
        if not lbl:
            raise ValueError("请填写配置名称。")
        if proto not in AI_PROTOCOLS:
            raise ValueError("不支持的模型协议。")
        if not url:
            raise ValueError("请填写服务地址。")
        if not mdl:
            raise ValueError("请填写模型名。")

        with self._lock:
            profiles = self._state["models"]["profiles"]
            existing = next((p for p in profiles if profile_id and p["id"] == profile_id), None)
            if existing is not None:
                same_ep = (
                    existing["protocol"] == proto
                    and existing["base_url"].rstrip("/") == url.rstrip("/")
                )
                final_key = key or (existing["api_key"] if same_ep else "")
                if not final_key:
                    raise ValueError("更换服务地址或协议时请重新填写 API Key。")
                existing.update({
                    "label": lbl[:60],
                    "protocol": proto,
                    "base_url": url,
                    "model": mdl,
                    "api_key": final_key,
                    "updated_at": _now_iso(),
                })
            else:
                if not key:
                    raise ValueError("新建配置时请填写 API Key。")
                pid = uuid.uuid4().hex[:10]
                profiles.append({
                    "id": pid,
                    "label": lbl[:60],
                    "protocol": proto,
                    "base_url": url,
                    "model": mdl,
                    "api_key": key,
                    "updated_at": _now_iso(),
                })
                if not self._state["models"]["main"]:
                    self._state["models"]["main"] = pid
            self._save()
            return self.public_model_config()

    def delete_profile(self, profile_id: str) -> dict[str, Any]:
        pid = str(profile_id or "").strip()
        with self._lock:
            models = self._state["models"]
            if models["main"] == pid or pid in models["roles"].values():
                raise ValueError("该配置正在被主配置或角色使用，请先解除分配。")
            before = len(models["profiles"])
            models["profiles"] = [p for p in models["profiles"] if p["id"] != pid]
            if len(models["profiles"]) == before:
                raise ValueError("找不到要删除的配置。")
            self._save()
            return self.public_model_config()

    def assign_role(self, role: str, profile_id: str | None) -> dict[str, Any]:
        pid = str(profile_id or "").strip() or None
        with self._lock:
            models = self._state["models"]
            if role == "main":
                models["main"] = pid
            elif role in ALL_AI_ROLES:
                models["roles"][role] = pid
            else:
                raise ValueError(f"未知模型角色：{role}")
            self._save()
            return self.public_model_config()

    def resolve_role_profile(self, role: str = "teacher", fallback: dict[str, Any] | None = None) -> dict[str, Any] | None:
        def usable(profile: dict[str, Any]) -> bool:
            return bool(
                profile.get("api_key")
                or profile.get("base_url")
                or profile.get("kind") == "cli"
                or profile.get("protocol") == "cli"
            )

        with self._lock:
            models = self._state["models"]
            if role == "verifier":
                # 检验模型是可选角色：未明确分配时不回退到主模型，确保可以跳过题目检验。
                pid = models["roles"].get("verifier")
                if not pid:
                    return None
                for p in models["profiles"]:
                    if p["id"] == pid and usable(p):
                        return copy.deepcopy(p)
                return None
            if role == "image_generator":
                pid = models["roles"].get("image_generator")
                if pid:
                    for p in models["profiles"]:
                        if p["id"] == pid and usable(p):
                            return copy.deepcopy(p)
                if isinstance(fallback, dict) and usable(fallback):
                    return copy.deepcopy(fallback)
                return None
            pid = models["roles"].get(role) or models["main"]
            if not pid and role in VISION_ROLES:
                pid = models["roles"].get("evaluator") or models["roles"].get("verifier") or models["main"]
            if pid:
                for p in models["profiles"]:
                    if p["id"] == pid and usable(p):
                        return copy.deepcopy(p)
        if isinstance(fallback, dict) and usable(fallback):
            return copy.deepcopy(fallback)
        return None

    def resolve_role_profiles(self, role: str, fallback: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """返回某角色可用的有序候选配置池（优先指定槽位，再补异构可用备选）。"""
        def usable(profile: dict[str, Any]) -> bool:
            return bool(
                profile.get("api_key")
                or profile.get("base_url")
                or profile.get("kind") == "cli"
                or profile.get("protocol") == "cli"
            )
        require_vision = role in VISION_ROLES

        def role_usable(profile: dict[str, Any]) -> bool:
            if not usable(profile):
                return False
            if require_vision and profile.get("supports_vision") is False:
                return False
            return True

        ordered_ids: list[str] = []
        with self._lock:
            models = self._state["models"]
            roles = models.get("roles") or {}
            if role == "verifier":
                # 检验模型只使用明确分配的配置，不进入通用候选池。
                pid = str(roles.get("verifier") or "").strip()
                if not pid:
                    return []
                for p in models["profiles"]:
                    if p.get("id") == pid and role_usable(p):
                        return [copy.deepcopy(p)]
                return []
            chain = [role]
            if role == "vision_reader":
                chain.extend(["teacher", "evaluator", "verifier", "main"])
            elif role == "evaluator":
                chain.extend(["teacher", "verifier", "main"])
            for r in chain:
                pid = models.get("main") if r == "main" else roles.get(r)
                if pid and pid not in ordered_ids:
                    ordered_ids.append(str(pid))
            out: list[dict[str, Any]] = []
            seen: set[str] = set()
            by_id = {p["id"]: p for p in models["profiles"] if isinstance(p, dict) and p.get("id")}
            for pid in ordered_ids:
                prof = by_id.get(pid)
                if prof and role_usable(prof):
                    out.append(copy.deepcopy(prof))
                    seen.add(pid)
            for p in models["profiles"]:
                if p.get("id") not in seen and role_usable(p):
                    out.append(copy.deepcopy(p))
                    seen.add(p["id"])
        if isinstance(fallback, dict) and role_usable(fallback):
            fid = str(fallback.get("id") or fallback.get("config_id") or "")
            if not fid or fid not in seen:
                out.append(copy.deepcopy(fallback))
        return out

    def record_model_vision_score(self, profile_id: str, subject: str, score: float) -> None:
        """记录某模型在指定学科的离线/在线视觉评测得分（用于分科自适应路由）。"""
        pid = str(profile_id or "").strip()
        subj = str(subject or "").strip().lower()
        if not pid or not subj:
            return
        try:
            val = max(0.0, min(1.0, float(score)))
        except (TypeError, ValueError):
            return
        with self._lock:
            for p in self._state["models"]["profiles"]:
                if p.get("id") == pid:
                    scores = p.setdefault("vision_score_by_subject", {})
                    if isinstance(scores, dict):
                        scores[subj] = round(val, 4)
                    self._save()
                    return

    def discover_models(self, *, base_url: str, protocol: str, api_key: str = "", profile_id: str = "") -> list[str]:
        key = str(api_key or "").strip()
        if not key and profile_id:
            with self._lock:
                prof = next((p for p in self._state["models"]["profiles"] if p["id"] == profile_id), None)
                if prof and prof["protocol"] == protocol and prof["base_url"].rstrip("/") == base_url.strip().rstrip("/"):
                    key = prof.get("api_key") or ""
        return list_provider_models(base_url, key, protocol)

    # ---- 授课教师风格（支持通用预设 + 按学科微调） ----

    def get_teacher_style(self, course: str | None = None) -> dict[str, Any]:
        with self._lock:
            ts = self._state["teacher_style"]
            preset_id = str(ts.get("preset") or DEFAULT_TEACHER_PRESET).strip()
            if preset_id not in TEACHER_STYLE_PRESETS:
                preset_id = DEFAULT_TEACHER_PRESET
            preset_meta = TEACHER_STYLE_PRESETS[preset_id]
            by_course = _normalize_course_style_map(ts.get("by_course") or {})
            cid = _normalize_course_id(course or "")
            course_custom = str(by_course.get(cid) or "").strip() if cid else ""
            global_custom = str(ts.get("custom") or "").strip()
            user_note = course_custom or global_custom
            by_course_locked = preset_meta.get("by_course_locked") or {}
            locked = str((by_course_locked.get(cid) if cid else "") or preset_meta.get("locked_style") or "").strip()
            if locked:
                effective = f"{locked}\n用户补充建议：{user_note}" if user_note else locked
            else:
                effective = user_note or DEFAULT_TEACHER_STYLE
            presets_list = [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "summary": p["summary"],
                    "locked_style": p["locked_style"],
                    "by_course_locked": copy.deepcopy(p.get("by_course_locked") or {}),
                }
                for p in TEACHER_STYLE_PRESETS.values()
            ]
            return {
                "preset": preset_id,
                "preset_meta": copy.deepcopy(preset_meta),
                "presets": presets_list,
                "custom": course_custom if cid else global_custom,
                "by_course": by_course,
                "default": locked or DEFAULT_TEACHER_STYLE,
                "effective": effective,
                "updated_at": ts["updated_at"],
            }

    def save_teacher_style(self, custom: str, course: str | None = None, *, preset: str | None = None) -> dict[str, Any]:
        val = str(custom or "").strip()[:2000]
        cid = _normalize_course_id(course or "")
        with self._lock:
            ts = self._state["teacher_style"]
            if preset is not None:
                pid = str(preset or "").strip()
                if pid in TEACHER_STYLE_PRESETS:
                    ts["preset"] = pid
            if cid:
                bc = ts.setdefault("by_course", {})
                for old_key in list(bc):
                    if old_key != cid and _normalize_course_id(old_key) == cid:
                        bc.pop(old_key, None)
                if val:
                    bc[cid] = val
                else:
                    bc.pop(cid, None)
            else:
                ts["custom"] = val
            ts["updated_at"] = _now_iso()
            self._save()
            return self.get_teacher_style(cid or None)

    def accepts_persona_notes(self, sender: str = "") -> bool:
        """当前教师风格预设是否允许接收指定人设（如 Claudia）的来信。"""
        with self._lock:
            pid = str(self._state["teacher_style"].get("preset") or DEFAULT_TEACHER_PRESET)
            meta = TEACHER_STYLE_PRESETS.get(pid) or TEACHER_STYLE_PRESETS[DEFAULT_TEACHER_PRESET]
            if not meta.get("receives_persona_notes"):
                return False
            want = str(meta.get("persona_sender") or "").strip().lower()
            if want and sender and want not in str(sender).strip().lower():
                return False
            return True

    def add_teacher_notes(self, notes: list[dict[str, Any]], *, sender: str = "Claudia") -> int:
        """写入人设发给授课教师的晚间捎话；仅在当前预设允许接收时写入，返回写入条数。"""
        if not isinstance(notes, list) or not notes:
            return 0
        if not self.accepts_persona_notes(sender):
            return 0
        added = 0
        now_s = _now_iso()
        with self._lock:
            store = self._state.setdefault("teacher_notes", [])
            for row in notes:
                if not isinstance(row, dict):
                    continue
                msg = str(row.get("message") or "").strip()[:300]
                if not msg:
                    continue
                course_id = _normalize_course_id(row.get("course") or "")
                vis = str(row.get("visibility") or "shareable").strip().lower()
                if vis not in ("shareable", "confidential"):
                    vis = "shareable"
                if any(n.get("message") == msg and _normalize_course_id(n.get("course") or "") == course_id for n in store[-6:]):
                    continue
                store.append({
                    "id": uuid.uuid4().hex[:10],
                    "sender": str(row.get("sender") or sender or "Claudia")[:40],
                    "course": course_id,
                    "message": msg,
                    "visibility": vis,
                    "created_at": now_s,
                    "mentioned_at": "",
                })
                added += 1
            if added:
                self._state["teacher_notes"] = store[-MAX_TEACHER_NOTES:]
                self._save()
        return added

    def get_teacher_notes(self, course: str | None = None, *, pending_only: bool = False) -> list[dict[str, Any]]:
        """读取教师收到的来信；若当前预设不接收来信则返回空列表。"""
        if not self.accepts_persona_notes():
            return []
        cid = _normalize_course_id(course or "")
        with self._lock:
            out = []
            for n in self._state.get("teacher_notes") or []:
                nc = _normalize_course_id(n.get("course") or "")
                if cid and nc and nc != cid:
                    continue
                if pending_only and n.get("mentioned_at"):
                    continue
                out.append(copy.deepcopy(n))
            return out

    def mark_teacher_notes_mentioned(self, note_ids: list[str]) -> int:
        if not note_ids:
            return 0
        want = {str(x) for x in note_ids if x}
        now_s = _now_iso()
        cnt = 0
        with self._lock:
            for n in self._state.get("teacher_notes") or []:
                if n.get("id") in want and not n.get("mentioned_at"):
                    n["mentioned_at"] = now_s
                    cnt += 1
            if cnt:
                self._save()
        return cnt

    # ---- 跨学科统一上下文与实时记忆 ----

    def _course_ctx(self, course: str) -> dict[str, Any]:
        """获取指定学科的独立上下文摘要槽位（不与其他学科混用）。"""
        c_key = _normalize_course_id(str(course or "music").strip() or "music")
        by_c = self._state["context"].setdefault("by_course", {})
        slot = by_c.get(c_key)
        if not isinstance(slot, dict):
            # 旧版可能把同一学科的摘要存在 math/gk_* 别名下，就地归并到规范 key。
            for old_key in list(by_c):
                legacy = by_c.get(old_key)
                if old_key != c_key and _normalize_course_id(old_key) == c_key and isinstance(legacy, dict):
                    slot = legacy
                    by_c[c_key] = slot
                    by_c.pop(old_key, None)
                    break
        if not isinstance(slot, dict):
            slot = {"summary": "", "summary_through_id": 0, "summary_updated_at": ""}
            by_c[c_key] = slot
        return slot

    @staticmethod
    def _shared_note_similarity(a: str, b: str) -> float:
        """基于字符二元组 Jaccard 相似度判断两条公共记忆是否属于同一类特征。"""
        def _ngrams(s: str) -> set[str]:
            clean = re.sub(r"[\s，。、；：！？,.;:!?（）()【】\[\]\"'“”‘’\-_/]+", "", s.lower())
            if not clean:
                return set()
            if len(clean) == 1:
                return {clean}
            return {clean[i:i + 2] for i in range(len(clean) - 1)}

        ga, gb = _ngrams(a), _ngrams(b)
        if not ga or not gb:
            return 0.0
        inter = len(ga & gb)
        union = len(ga | gb)
        return inter / union if union else 0.0

    def _add_shared_note(self, body: str, *, source_course: str = "", target_id: str = "") -> bool:
        """滑动窗口（最多 10 条）写入或原地更新内部公共记忆；类似内容优先修改并移至最新端。"""
        text = re.sub(r"\s+", " ", str(body or "").strip())[:240]
        if not text:
            return False
        now = _now_iso()
        src = str(source_course or "").strip()[:40]
        tid = str(target_id or "").strip()
        with self._lock:
            notes = list(self._state["context"].setdefault("shared_notes", []))
            match_idx = -1
            if tid:
                for i, item in enumerate(notes):
                    if str(item.get("id") or "") == tid:
                        match_idx = i
                        break
            if match_idx < 0:
                best_sim = 0.0
                for i, item in enumerate(notes):
                    old_body = str(item.get("body") or "").strip()
                    if old_body.lower() == text.lower():
                        match_idx = i
                        best_sim = 1.0
                        break
                    sim = self._shared_note_similarity(old_body, text)
                    if sim > best_sim:
                        best_sim = sim
                        if sim >= 0.35:
                            match_idx = i

            if match_idx >= 0:
                item = notes.pop(match_idx)
                item["body"] = text
                if src:
                    item["source_course"] = src
                item["updated_at"] = now
                notes.append(item)
            else:
                notes.append({
                    "id": uuid.uuid4().hex[:10],
                    "body": text,
                    "source_course": src,
                    "created_at": now,
                    "updated_at": now,
                })
            # 滑动窗口最多保留最近活跃的 10 条
            self._state["context"]["shared_notes"] = notes[-10:]
            self._save()
            return True

    @staticmethod
    def _extract_shared_notes(reply: str) -> tuple[str, list[tuple[str, str]]]:
        """从教师回复中提取并剥离内部 [[PUBLIC_MEMORY: ...]] 或 [[PUBLIC_MEMORY#id: ...]] 标记。"""
        text = str(reply or "")
        notes: list[tuple[str, str]] = []
        pattern = re.compile(
            r"\[\[\s*PUBLIC_MEMORY(?:\s*#\s*([A-Za-z0-9_-]+))?\s*[:：]\s*(.+?)\s*\]\]",
            re.IGNORECASE | re.DOTALL,
        )
        for m in pattern.finditer(text):
            tid = str(m.group(1) or "").strip()
            item = re.sub(r"\s+", " ", m.group(2).strip())
            if item:
                notes.append((tid, item[:240]))
        cleaned = pattern.sub("", text).strip()
        return cleaned, notes

    def context_snapshot(self, course: str | None = None) -> dict[str, Any]:
        cid = _normalize_course_id(course) if course else ""
        with self._lock:
            ctx = self._state["context"]
            all_ex = ctx["exchanges"]
            filtered = [e for e in all_ex if not cid or _normalize_course_id(str(e.get("course") or "")) == cid]
            if cid:
                slot = self._course_ctx(cid)
                summary_text = slot.get("summary") or ""
                through_id = int(slot.get("summary_through_id") or 0)
                summary_updated_at = slot.get("summary_updated_at") or ""
                scoped_ex = filtered
            else:
                summary_text = ctx["summary"]
                through_id = int(ctx["summary_through_id"] or 0)
                summary_updated_at = ctx["summary_updated_at"]
                scoped_ex = all_ex
            est_tokens = _estimate_tokens(summary_text) + sum(
                _estimate_tokens(e.get("prompt", "")) + _estimate_tokens(e.get("reply", ""))
                for e in scoped_ex
                if e.get("id", 0) > through_id
            )
            win = max(4000, int(ctx.get("context_window_tokens") or 32000))
            pct = max(20, min(95, int(ctx.get("compress_ratio_pct") or 20)))
            usage_pct = min(100, round(est_tokens * 100.0 / win, 1))
            return {
                "auto_compress": ctx["auto_compress"],
                "compress_ratio_pct": pct,
                "context_window_tokens": win,
                "usage_pct": usage_pct,
                "estimated_token_threshold": ctx["estimated_token_threshold"],
                "estimated_tokens": est_tokens,
                "summary": summary_text,
                "summary_through_id": through_id,
                "summary_updated_at": summary_updated_at,
                "live_memories": copy.deepcopy(ctx["live_memories"]),
                "exchanges": copy.deepcopy(filtered[-80:]),
                "total_exchanges": len(filtered),
            }

    def learner_memory_snapshot(self, course: str) -> dict[str, Any]:
        """返回供出题环节只读参考的学科摘要、实时记忆与跨科公共记忆（不含对话记录与保密来信）。"""
        cid = _normalize_course_id(course)
        with self._lock:
            ctx = self._state["context"]
            slot = self._course_ctx(cid)
            return {
                "course": cid,
                "summary": str(slot.get("summary") or "").strip(),
                "live_memories": [
                    str(m.get("body") or "").strip()
                    for m in (ctx.get("live_memories") or [])[-8:]
                    if isinstance(m, dict) and str(m.get("body") or "").strip()
                ],
                "shared_notes": [
                    str(n.get("body") or "").strip()
                    for n in (ctx.get("shared_notes") or [])[-8:]
                    if isinstance(n, dict) and str(n.get("body") or "").strip()
                ],
            }

    def save_context_settings(
        self,
        *,
        auto_compress: bool,
        compress_ratio_pct: int | None = None,
        estimated_token_threshold: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            ctx = self._state["context"]
            win = max(4000, int(ctx.get("context_window_tokens") or 32000))
            new_pct = int(ctx.get("compress_ratio_pct") or 20)
            new_thr = int(ctx.get("estimated_token_threshold") or int(win * new_pct / 100))
            if compress_ratio_pct is not None:
                pct = int(compress_ratio_pct)
                if pct < 20 or pct > 95:
                    raise ValueError("压缩触发比例应在 20% 到 95% 之间。")
                new_pct = pct
                new_thr = int(win * pct / 100)
            elif estimated_token_threshold is not None:
                thr = int(estimated_token_threshold)
                if thr < 500 or thr > 2_000_000:
                    raise ValueError("压缩阈值应在 500 到 2000000 之间。")
                new_thr = thr
                new_pct = max(20, min(95, round(thr * 100 / win)))
            # 所有参数校验通过后再一次性提交，避免报错时内存状态已被部分改写。
            ctx["auto_compress"] = bool(auto_compress)
            ctx["compress_ratio_pct"] = new_pct
            ctx["estimated_token_threshold"] = new_thr
            self._save()
            return self.context_snapshot()

    def upsert_live_memory(self, body: str, memory_id: int | None = None, active: bool = True) -> list[dict[str, Any]]:
        text = str(body or "").strip()[:360]
        with self._lock:
            ctx = self._state["context"]
            mems = ctx["live_memories"]
            if not active:
                if memory_id is None:
                    raise ValueError("删除记忆时需提供条目 ID。")
                ctx["live_memories"] = [m for m in mems if m["id"] != int(memory_id)]
                self._save()
                return copy.deepcopy(ctx["live_memories"])
            if not text:
                raise ValueError("请输入实时记忆内容。")
            other = [m for m in mems if memory_id is None or m["id"] != int(memory_id)]
            if len(other) >= MAX_LIVE_MEMORIES or sum(len(m["body"]) for m in other) + len(text) > MAX_LIVE_MEMORY_CHARS:
                raise ValueError("实时记忆已达到容量上限。")
            if memory_id is not None:
                found = False
                for m in mems:
                    if m["id"] == int(memory_id):
                        m["body"] = text
                        found = True
                        break
                if not found:
                    raise ValueError("找不到该记忆条目。")
            else:
                if not any(m["body"] == text for m in mems):
                    mid = int(ctx["next_memory_id"])
                    ctx["next_memory_id"] = mid + 1
                    mems.append({"id": mid, "body": text})
            self._save()
            return copy.deepcopy(ctx["live_memories"])

    def _split_teacher_context(
        self,
        *,
        course: str,
        course_label: str,
        unit_info: str = "",
        learner_summary: str = "",
        media_store: Any = None,
        attach_recent_images: int = 1,
        teacher_profile: dict[str, Any] | None = None,
        practice_key: str = '',
        independent_test: bool = False,
        session_context: dict | None = None,
    ) -> tuple[str, str, list[dict[str, Any]]]:
        course = _normalize_course_id(course)
        with self._lock:
            style_info = self.get_teacher_style(course)
            style = style_info["effective"]
            pending_notes = self.get_teacher_notes(course, pending_only=True)[-4:]
            ctx = self._state["context"]
            slot = self._course_ctx(course)
            summary = str(slot.get("summary") or "").strip()
            live_mems = list(ctx["live_memories"])
            shared_notes = list(ctx.get("shared_notes") or [])[-10:]
            through_id = int(slot.get("summary_through_id") or 0)
            # 各位学科教师的对话上下文严格独立，仅读取本学科的历史记录
            recent = [
                e for e in ctx["exchanges"]
                if _normalize_course_id(str(e.get("course") or "")) == course and e.get("id", 0) > through_id and e.get("reply")
                and (not practice_key or e.get('practice_key') == practice_key)
            ][-RECENT_EXCHANGES:]
            if independent_test:
                # 检验不引入辅导回答、旧判词和画像。仅回填本题原始题干，不带以往作答。
                recent = []
                summary = learner_summary = ''
                pending_notes = shared_notes = live_mems = []
            if session_context is not None:
                from ai_assist import session_guard
                session_context['through'] = through_id
                session_context['history'] = session_guard.history(
                    pair for ex in recent for pair in (
                        ('user', [ex.get('prompt'), ex.get('image_refs') or [], ex.get('unit_info_snapshot') or '']),
                        ('assistant', str(ex.get('reply') or '').strip())))

        static_parts = [
            f"你是公馆聘请的「{course_label}」私人家庭教师，长期陪伴并指导该学科学习。你只拥有本学科的教学对话上下文，不与其他学科教师混用对话记录。"
            "你的职责是讲授、答疑、拆解思路与引导复盘；正式出题与题库生成由另外的题库/教研环节负责，不要在对话里代替出题批量出卷。"
            f"{PERSONAL_USE_COPYRIGHT_NOTE}",
            "【沉浸式角色扮演约定】请始终完全沉浸在真实家庭教师的身份中与学生面对面交流：严禁自称“AI”“人工智能”“语言模型”“助手”或提及“提示词”“系统设定”“模型配置”等元词；自然保持所选教师的语气、称呼与教学分寸。",
            "【内部公共记忆栏约定（滑动窗口最多 10 条，严禁向学生提及）】如果在本轮交流中你发现学生具有明显、跨学科也值得注意的长期特征（如思维习惯、易错倾向、精力/作息节奏、偏好讲解方式等）：\n"
            "- 若下方公共记忆栏里已有类似或相关条目，请优先修改更新该条目而不是新增：在回复最末尾另起一行附加 `[[PUBLIC_MEMORY#条目ID: 合并更新后的一句话特征]]`；\n"
            "- 仅在确实出现全新类别的明显特征时，才新增一行 `[[PUBLIC_MEMORY: 简短客观的一句话特征]]`（没有明显新特征就不要写）。\n"
            "系统会自动静默收录进最多 10 条的滑动窗口并在展示给学生前剥离，切勿在正文提及此机制或向学生复述公共记忆栏。",
            f"当前学科：{course_label}（{course}）。",
            f"表达风格偏好：{style}",
        ]
        dyn_parts: list[str] = []
        if unit_info:
            dyn_parts.append(f"当前单元与进度：{unit_info}")
        if learner_summary:
            dyn_parts.append(f"学习者近期证据：\n{learner_summary}")
        if pending_notes:
            note_lines = []
            for n in pending_notes:
                vis_tag = "可自然转述" if n.get("visibility") == "shareable" else "保密（勿直接说是她交代的，仅体现在态度与节奏上）"
                note_lines.append(f"- [{n.get('sender', 'Claudia')} · {vis_tag}] {n.get('message', '')}")
            dyn_parts.append(
                "近期收到的家主/委托人简短来信（在聊天或讲完当前题目后，可视语境自然照应或轻描淡写提一嘴，不必每句都提）：\n"
                + "\n".join(note_lines)
            )
        if shared_notes:
            sn_lines = "\n".join(f"- [#{n['id']}] {n['body']}" for n in shared_notes)
            dyn_parts.append(f"内部公共记忆栏（滑动窗口最多 10 条，各学科教师共享，仅供内部参考，严禁向学生提及或直接复述）：\n{sn_lines}")
        if live_mems:
            mem_lines = "\n".join(f"- [#{m['id']}] {m['body']}" for m in live_mems)
            dyn_parts.append(f"实时记忆（未完成事项 / 触发点 / 猜想）：\n{mem_lines}")
        if summary:
            dyn_parts.append(f"本学科历史教学摘要：\n{summary}")

        messages: list[dict[str, Any]] = []
        # 仅在传入 media_store 时回填最近 1 条含图历史消息的压缩图，避免重复发送高分辨率原图
        backfill_indices: set[int] = set()
        if (media_store is not None and attach_recent_images > 0
                and (teacher_profile or {}).get("supports_vision") is not False):
            with_img = [i for i, ex in enumerate(recent) if ex.get("image_refs")]
            backfill_indices = set(with_img[-min(2, int(attach_recent_images)):])
        for i_ex, ex in enumerate(recent):
            prompt_txt = _strip_teacher_reference_sections(ex.get("prompt") or "")
            unit_snap = str(ex.get("unit_info_snapshot") or "").strip()
            if unit_snap:
                prompt_txt = f"【本单元参考资料】\n{unit_snap}\n\n{prompt_txt}" if prompt_txt else f"【本单元参考资料】\n{unit_snap}"
            refs = ex.get("image_refs")
            if isinstance(refs, list) and refs:
                note = _format_image_refs_note(refs)
                prompt_txt = f"{prompt_txt}\n{note}".strip() if prompt_txt else note
                if i_ex in backfill_indices:
                    proto = str((teacher_profile or {}).get("protocol") or "openai").lower()
                    blocks: list[dict[str, Any]] = []
                    for ref in refs[:4]:
                        sha = str(ref.get("sha256") or ref.get("hash") or "").strip() if isinstance(ref, dict) else str(ref or "").strip()
                        if not sha:
                            continue
                        try:
                            img_bytes, img_mime = _read_history_image_bytes(media_store, sha)
                            if img_bytes:
                                b64 = base64.b64encode(img_bytes).decode("ascii")
                                mime_str = img_mime or "image/jpeg"
                                if proto == "anthropic":
                                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime_str, "data": b64}})
                                elif proto == "gemini":
                                    blocks.append({"inlineData": {"mimeType": mime_str, "data": b64}})
                                else:
                                    blocks.append({
                                        "type": "image_url",
                                        "image_url": {"url": f"data:{mime_str};base64,{b64}", "detail": "low"},
                                    })
                        except Exception:
                            continue
                    if blocks:
                        blocks.append({"text": prompt_txt} if proto == "gemini" else {"type": "text", "text": prompt_txt})
                        messages.append({"role": "user", "content": blocks})
                        messages.append({"role": "assistant", "content": str(ex.get("reply") or "")})
                        continue
            messages.append({"role": "user", "content": prompt_txt})
            messages.append({"role": "assistant", "content": str(ex.get("reply") or "")})
        return "\n\n".join(static_parts), "\n\n".join(dyn_parts), messages

    def build_teacher_messages(
        self,
        *,
        course: str,
        course_label: str,
        unit_info: str = "",
        learner_summary: str = "",
        media_store: Any = None,
        attach_recent_images: int = 1,
        teacher_profile: dict[str, Any] | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        static_sys, dyn_ctx, messages = self._split_teacher_context(
            course=course,
            course_label=course_label,
            unit_info=unit_info,
            learner_summary=learner_summary,
            media_store=media_store,
            attach_recent_images=attach_recent_images,
            teacher_profile=teacher_profile,
        )
        full_sys = f"{static_sys}\n\n{dyn_ctx}" if dyn_ctx else static_sys
        return full_sys, messages

    def ask_teacher(
        self,
        *,
        course: str,
        course_label: str,
        prompt: str,
        unit: str = "",
        unit_info: str = "",
        turn_guide: str = "",
        unit_info_once: bool = False,
        learner_summary: str = "",
        request_id: str = "",
        image_data: str | list[str] = "",
        image_metas: list[dict[str, Any]] | None = None,
        image_refs: list[dict[str, Any] | str] | None = None,
        practice_axes=None,
        exercise_id: str = '',
        independent_test: bool = False,
        review_count: int | str = 1,
        review_mode: str = "manual",
        fallback_profile: dict[str, Any] | None = None,
        media_store: Any = None,
    ) -> dict[str, Any]:
        course = _normalize_course_id(course)
        q = str(prompt or "").strip()
        img = image_data.strip() if isinstance(image_data, str) else image_data
        if not q and not img:
            raise ValueError("请输入要向主教师提问的内容或粘贴作答截图。")
        req_id = str(request_id or uuid.uuid4().hex)
        prof = self.resolve_role_profile("teacher", fallback=fallback_profile)
        if not prof:
            raise RuntimeError("尚未配置主教师模型，请先在左侧「模型配置」中添加配置。")

        pending_note_ids = [] if independent_test else [n["id"] for n in self.get_teacher_notes(course, pending_only=True)[-4:]]
        effective_unit_info = str(unit_info or "").strip()
        persist_unit_prefix = ""
        unit_info_snap = ""
        unit_info_hash = ""
        if unit_info_once and effective_unit_info:
            import hashlib
            info_hash = hashlib.sha256(effective_unit_info.encode("utf-8")).hexdigest()[:16]
            with self._lock:
                slot = self._course_ctx(course)
                through_id = int(slot.get("summary_through_id") or 0)
                recent_ex = [
                    ex for ex in (self._state.get("context", {}).get("exchanges") or [])
                    if _normalize_course_id(str(ex.get("course") or "")) == course
                    and int(ex.get("id") or 0) > through_id
                    and ex.get("reply")
                ][-RECENT_EXCHANGES:]
            already_in_hist = any(
                str(ex.get("unit") or "") == str(unit or "")
                and (
                    str(ex.get("unit_info_hash") or "") == info_hash
                    or (
                        not ex.get("unit_info_hash")
                        and f"【本单元参考资料】\n{effective_unit_info}" in str(ex.get("prompt") or "")
                    )
                )
                for ex in recent_ex
            )
            if not already_in_hist:
                persist_unit_prefix = f"【本单元参考资料】\n{effective_unit_info}\n\n"
                unit_info_snap = effective_unit_info
                unit_info_hash = info_hash
            effective_unit_info = ""
        from ai_assist import session_guard
        practice_key = ''
        session_context = {}
        if practice_axes or exercise_id:
            # 已有题号优先；兼容旧页只在首轮携带题干的协议。
            stem, marker, _ = q.partition('\n\n【学生提问/作答】')
            new_question = bool(marker and stem.startswith('【当前题目】'))
            if exercise_id or new_question:
                practice_key = session_guard.digest([unit, exercise_id or stem])
            with self._lock:
                previous = [ex for ex in self._state['context']['exchanges']
                            if ex.get('course') == course and ex.get('unit') == unit and ex.get('practice_key')]
                if not practice_key:
                    practice_key = previous[-1]['practice_key'] if previous else session_guard.digest([unit, req_id])
                # 题干在独立检验、窗口滑动或压缩时不能跟答题历史一并丢弃。
                if not new_question:
                    same = [ex for ex in previous if ex['practice_key'] == practice_key]
                    prior = next((ex for ex in reversed(same) if ex['prompt'].startswith('【当前题目】')), None)
                    cut = int(self._course_ctx(course).get('summary_through_id') or 0)
                    if prior and (independent_test or prior['id'] <= cut or prior not in same[-RECENT_EXCHANGES:]):
                        old_stem, split_at, _ = prior['prompt'].partition('\n\n【学生提问/作答】')
                        if split_at:
                            persist_unit_prefix = old_stem + split_at + '\n' + persist_unit_prefix
        static_sys, dyn_ctx, history_msgs = self._split_teacher_context(
            practice_key=practice_key, independent_test=independent_test, session_context=session_context,
            course=course,
            course_label=course_label,
            unit_info=effective_unit_info,
            learner_summary=learner_summary,
            media_store=media_store,
            teacher_profile=prof,
        )
        if practice_key:
            from ai_assist.quality import practice_profile
            prof = practice_profile(prof, *(practice_axes or ()), explain=True, prompt=q)
            prof['_module'] = 'practice'
        only_question_imgs = bool(
            img
            and isinstance(image_metas, list)
            and len(image_metas) > 0
            and all(isinstance(m, dict) and str(m.get("role") or "") == "question" for m in image_metas)
        )
        sent_with_imgs = False
        guide_text = str(turn_guide or "").strip()
        sent_q = f"{persist_unit_prefix}{q}" if persist_unit_prefix else q
        if guide_text:
            sent_q = f"{sent_q}\n\n{guide_text}" if sent_q else guide_text
        text_fallback_prompt = sent_q or "请看我附上的作答/草稿图片并点评。"
        if practice_key and img and prof.get("supports_vision") is False:
            raise ValueError("本轮刷题含图片，请选择支持看图的主教师模型。")
        if only_question_imgs and prof.get("supports_vision") is False:
            user_content: Any = f"{text_fallback_prompt}\n[注：本题附有配图，但当前主教师模型不支持查看图片]"
        elif img:
            max_imgs = max(10, len(img)) if isinstance(img, list) else 10
            try:
                user_content = _build_image_user_content(
                    prof, img, text_fallback_prompt,
                    max_bytes=6 * 1024 * 1024,
                    max_images=max_imgs,
                    image_metas=image_metas,
                    label_pages=True,
                )
                sent_with_imgs = True
            except ValueError:
                if only_question_imgs and not practice_key:
                    user_content = f"{text_fallback_prompt}\n[注：本题附有配图，但图片加载失败]"
                else:
                    raise
        else:
            user_content = sent_q
        history_msgs.append({"role": "user", "content": user_content})
        from visual_widgets import GUIDE
        import ai_assist as _ai_assist
        use_static_system = bool(_ai_assist.is_cli_profile(prof) or _ai_assist.cache_plan(prof)["static_system"])
        if use_static_system:
            full_system = static_sys + "\n" + GUIDE
            if dyn_ctx:
                ctx_block = "【本轮动态教学上下文（仅供内部参考）】\n" + dyn_ctx
                last_c = history_msgs[-1]["content"]
                if isinstance(last_c, list):
                    t_proto = str(prof.get("protocol") or "openai").lower()
                    part_blk = {"text": "\n\n" + ctx_block} if t_proto == "gemini" else {"type": "text", "text": "\n\n" + ctx_block}
                    history_msgs[-1]["content"] = list(last_c) + [part_blk]
                else:
                    history_msgs[-1]["content"] = f"{last_c}\n\n{ctx_block}"
        else:
            full_system = (f"{static_sys}\n\n{dyn_ctx}" if dyn_ctx else static_sys) + "\n" + GUIDE

        eff_mode = str(review_mode or "manual").strip().lower()
        if isinstance(review_count, str) and review_count.strip().lower() == "auto":
            eff_mode = "auto"
        if eff_mode not in ("auto", "manual"):
            eff_mode = "manual"
        try:
            n_reviews = 1 if eff_mode == "auto" else max(1, min(5, int(review_count or 1)))
        except (TypeError, ValueError):
            n_reviews = 1

        has_student_imgs = bool(img and not only_question_imgs)
        cli_session_key = ""
        cli_session_store: dict[str, Any] | None = None
        if n_reviews == 1 and not independent_test and _ai_assist.is_cli_profile(prof):
            with self._lock:
                cur_through = session_context['through']
                cli_session_store = self._state.setdefault('cli_sessions', {})
            cfg_tag = str(prof.get('config_id') or prof.get('provider') or 'cli')[:32]
            cli_session_key = f'course:{course}:{cfg_tag}:t{cur_through}:{practice_key}'

        def _project_reply(text):
            visible, _ = self._extract_shared_notes(text)
            return _parse_and_strip_auto_review(visible)[0]

        def _invoke_teacher(
            msgs: list[dict[str, Any]],
            *,
            allow_session: bool = False,
            extra_system: str = "",
        ) -> str:
            local_msgs = list(msgs)
            local_prof = copy.deepcopy(prof)
            if allow_session and cli_session_store is not None and cli_session_key:
                local_prof["_session_store"] = cli_session_store
                local_prof["_session_key"] = cli_session_key
                prior_hashes = session_context['history']
                added = session_guard.history([('user', [q or '[附作答图片]', image_refs or [], unit_info_snap])])
                local_prof.update(_session_history=prior_hashes, _session_next_history=prior_hashes + added,
                                  _session_visible=_project_reply, _session_history_limit=2 * RECENT_EXCHANGES,
                                  _session_compressed=bool(cur_through))
            else:
                local_prof.pop('_session_store', None)
                local_prof.pop('_session_key', None)
                local_prof['_session_isolated'] = True
            sys_to_send = (full_system + extra_system) if extra_system else full_system
            try:
                return call_model_text(local_prof, sys_to_send, local_msgs, cache=True)
            except Exception as exc:
                # 可去掉历史图片重试，但刷题时不能去掉本轮题图或作答图。
                has_history_images = any(isinstance(m.get("content"), list) for m in msgs[:-1])
                omit_current = sent_with_imgs and only_question_imgs and not practice_key
                if has_history_images or omit_current:
                    from .vision_pipeline import _is_vision_error
                    if _is_vision_error(exc):
                        local_msgs = list(msgs)
                        for i, message in enumerate(msgs):
                            parts = message.get("content")
                            if not isinstance(parts, list):
                                continue
                            current = i == len(msgs) - 1
                            if current and not omit_current:
                                continue
                            text = "\n".join(p["text"] for p in parts if isinstance(p, dict) and p.get("text"))
                            if current:
                                text += "\n[注：本题附有配图，但当前主教师模型不支持查看图片]"
                            local_msgs[i] = dict(message, content=text)
                        local_prof["_is_retry"] = True
                        return call_model_text(local_prof, sys_to_send, local_msgs, cache=True)
                raise

        def _synthesize_reviews(primary_txt: str, aux_list: list[tuple[int, str]], failed_c: int, total_c: int) -> str:
            sections = [
                f"【主教师独立初审】\n{primary_txt}" if primary_txt else "【主教师独立初审】\n（本轮未返回有效结果）"
            ]
            for aux_no, (_idx, aux_text) in enumerate(aux_list, start=1):
                sections.append(f"【辅助评阅 #{aux_no}】\n{aux_text}")
            if primary_txt:
                synth_intro = (
                    f"【多路批改汇总任务】\n以上是你（主教师）与 {len(aux_list)} 位拥有相同教学记忆的辅助评阅员对同一份作答各自独立完成的批改结果：\n\n"
                )
            else:
                synth_intro = (
                    f"【多路批改汇总任务】\n以上是 {len(aux_list)} 位拥有相同教学记忆的辅助评阅员对同一份作答各自独立完成的批改结果"
                    f"（主教师独立初审未返回有效结果）：\n\n"
                )
            synth_note = (
                synth_intro
                + "\n\n".join(sections)
                + "\n\n请对照原题、学生作答与图片，逐项核验上述意见：重点排查是否有漏看条件、误读手写、计算/符号/端点偏差或结论分歧。"
                "对有争议的步骤独立复核后，以你作为上课教师的口吻直接汇总回复学生（明确给出通过/未通过判断、完整逐问解析，并简要说明核验后的关键纠偏或易错边界；"
                "不要在正文提及「子代理」「辅助评阅员」等内部流程词。若确认学生已经真正掌握本题、可以进入下一题，请在回复最末尾另起一行单列 [NEXT_READY]）。"
            )
            synth_msgs = list(history_msgs[:-1])
            base_user = history_msgs[-1]["content"]
            if isinstance(base_user, list):
                synth_msgs.append({
                    "role": "user",
                    "content": list(base_user) + [{"type": "text", "text": "\n\n" + synth_note}],
                })
            else:
                synth_msgs.append({
                    "role": "user",
                    "content": f"{base_user}\n\n{synth_note}",
                })
            try:
                out_txt = _invoke_teacher(synth_msgs, allow_session=False)
            except Exception as exc:
                reason = str(exc).strip()[:160] or type(exc).__name__
                out_txt = (
                    f"（注：多路汇总复核暂未完成：{reason}。以下为已返回的独立批改意见，未经主教师汇总复核。）\n\n"
                    + "\n\n".join(sections)
                )
            if failed_c and primary_txt:
                out_txt = (
                    f"（注：本轮 {total_c} 路批改中 {failed_c} 路未返回有效结果。）\n\n{out_txt}"
                )
            return out_txt

        review_meta: dict[str, Any] = {
            "mode": eff_mode,
            "requested": "auto" if eff_mode == "auto" else n_reviews,
            "calls": 1,
            "escalated": False,
            "arbitrated": False,
            "reason": "单路直评",
        }
        if eff_mode == "auto":
            first_raw = _invoke_teacher(history_msgs, allow_session=bool(practice_key), extra_system=_AUTO_REVIEW_GUIDE)
            primary_clean, meta1 = _parse_and_strip_auto_review(first_raw)
            escalate, esc_reason = _needs_auto_second_review(
                q, primary_clean, meta1, has_student_images=has_student_imgs
            )
            if not escalate:
                raw_reply = primary_clean
                review_meta.update(calls=1, escalated=False, arbitrated=False, reason=meta1.get("reason") or "单路高置信完成")
            else:
                review_meta["escalated"] = True
                try:
                    second_raw = _invoke_teacher(history_msgs, allow_session=False, extra_system=_AUTO_REVIEW_GUIDE)
                    aux_clean, meta2 = _parse_and_strip_auto_review(second_raw)
                except Exception:
                    raw_reply = primary_clean
                    review_meta.update(calls=2, arbitrated=False, reason=f"{esc_reason}（辅助评阅失败，沿用初审）")
                else:
                    conflict, conf_reason = _auto_reviews_conflict(primary_clean, aux_clean, meta2)
                    if not conflict:
                        raw_reply = primary_clean
                        review_meta.update(calls=2, arbitrated=False, reason=f"{esc_reason}，双路结论一致")
                    else:
                        arb_raw = _synthesize_reviews(primary_clean, [(1, aux_clean)], 0, 2)
                        raw_reply, _ = _parse_and_strip_auto_review(arb_raw)
                        review_meta.update(calls=3, arbitrated=True, reason=f"{esc_reason}；{conf_reason}，已启动仲裁")
        elif n_reviews <= 1:
            raw_reply = _invoke_teacher(history_msgs, allow_session=True)
        else:
            def _run_one(_idx: int) -> tuple[str | None, str]:
                try:
                    return _invoke_teacher(history_msgs, allow_session=False), ""
                except Exception as exc:
                    return None, str(exc)

            with ThreadPoolExecutor(max_workers=n_reviews) as pool:
                outcomes = list(pool.map(_run_one, range(n_reviews)))
            ok_items = [(idx, text.strip()) for idx, (text, _err) in enumerate(outcomes) if text and str(text).strip()]
            if not ok_items:
                errs = [err for _text, err in outcomes if err]
                raise RuntimeError(f"多路批改均调用失败（{'；'.join(errs[:3]) or '无有效返回'}）")
            failed_cnt = n_reviews - len(ok_items)
            primary = next((text for idx, text in ok_items if idx == 0), "")
            aux_items = [(idx, text) for idx, text in ok_items if idx != 0]
            if len(ok_items) == 1:
                review_meta.update(calls=n_reviews, escalated=True, arbitrated=False, reason=f"仅成功 1/{n_reviews} 路")
                if primary:
                    raw_reply = primary
                    if failed_cnt:
                        raw_reply = (
                            f"（注：本轮多路批改仅成功 1/{n_reviews} 路，其余 {failed_cnt} 路未返回有效结果，"
                            f"以下为主教师独立初审意见。）\n\n{raw_reply}"
                        )
                else:
                    raw_reply = (
                        f"（注：本轮多路批改主教师初审未返回有效结果，仅成功 1/{n_reviews} 路辅助评阅。"
                        f"以下为辅助评阅意见，未经主教师复核汇总。）\n\n{ok_items[0][1]}"
                    )
            else:
                raw_reply = _synthesize_reviews(primary, aux_items, failed_cnt, n_reviews)
                review_meta.update(calls=n_reviews + 1, escalated=True, arbitrated=True, reason=f"手动 {n_reviews} 路并汇总")
        reply, extracted_notes = self._extract_shared_notes(raw_reply)
        reply, _ = _parse_and_strip_auto_review(reply)
        if not reply:
            reply = "（本轮未返回可展示的正文，请重试。）"
        for tid, note in extracted_notes:
            self._add_shared_note(note, source_course=course, target_id=tid)
        if pending_note_ids:
            self.mark_teacher_notes_mentioned(pending_note_ids)

        with self._lock:
            ctx = self._state["context"]
            eid = int(ctx["next_exchange_id"])
            ctx["next_exchange_id"] = eid + 1
            entry = {
                "id": eid,
                "request_id": req_id,
                "course": course,
                "unit": str(unit or ""),
                "prompt": q or "[附作答图片]",
                "reply": reply,
                "model": str(prof.get("model") or ""),
                "created_at": _now_iso(),
            }
            if practice_key:
                entry['practice_key'] = practice_key
            if unit_info_snap:
                entry["unit_info_snapshot"] = unit_info_snap
                entry["unit_info_hash"] = unit_info_hash
            if image_refs:
                entry["image_refs"] = list(image_refs)
            ctx["exchanges"].append(entry)
            ctx["exchanges"] = ctx["exchanges"][-400:]
            self._save()

        # 若启用自动压缩且达到触发比例，交由去重后台线程异步压缩（不再阻塞本轮答复）
        snap = self.context_snapshot(course=course)
        if snap["auto_compress"] and (
            snap["usage_pct"] >= snap["compress_ratio_pct"]
            or snap["estimated_tokens"] >= snap["estimated_token_threshold"]
        ):
            self._schedule_bg_compress(course=course, fallback_profile=fallback_profile)

        return {"exchange": entry, "context": snap, "review_meta": review_meta}

    def record_exchange(
        self,
        *,
        course: str,
        unit: str = "",
        prompt: str,
        reply: str,
        model: str = "",
        image_refs: list[dict[str, Any]] | None = None,
        fallback_profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """直接记录一轮正式批改/教学结果到本学科教师上下文，不发起额外模型请求。"""
        cid = _normalize_course_id(course)
        p_txt = str(prompt or "").strip()
        r_txt = str(reply or "").strip()
        if not r_txt:
            return self.context_snapshot(course=cid)
        with self._lock:
            ctx = self._state["context"]
            eid = int(ctx["next_exchange_id"])
            ctx["next_exchange_id"] = eid + 1
            entry: dict[str, Any] = {
                "id": eid,
                "request_id": uuid.uuid4().hex,
                "course": cid,
                "unit": str(unit or ""),
                "prompt": p_txt or "[附作答图片]",
                "reply": r_txt,
                "model": str(model or ""),
                "created_at": _now_iso(),
            }
            if image_refs:
                entry["image_refs"] = list(image_refs)
            ctx["exchanges"].append(entry)
            ctx["exchanges"] = ctx["exchanges"][-400:]
            self._save()

        snap = self.context_snapshot(course=cid)
        if snap["auto_compress"] and (
            snap["usage_pct"] >= snap["compress_ratio_pct"]
            or snap["estimated_tokens"] >= snap["estimated_token_threshold"]
        ):
            self._schedule_bg_compress(course=cid, fallback_profile=fallback_profile)
        return {"exchange": entry, "context": snap}

    def _schedule_bg_compress(self, *, course: str | None = None, fallback_profile: dict[str, Any] | None = None) -> None:
        key = _normalize_course_id(course) if course else "__global__"
        with self._lock:
            if key in self._compress_inflight:
                return
            self._compress_inflight.add(key)

        def _worker():
            try:
                self.compress_context(course=course, fallback_profile=fallback_profile)
            except Exception as exc:
                print(f"[course_ai] 后台上下文压缩失败 ({key}): {exc}", file=sys.stderr)
            finally:
                with self._lock:
                    self._compress_inflight.discard(key)

        threading.Thread(target=_worker, daemon=True, name="OIT-course-compress").start()

    def compress_context(self, *, course: str | None = None, fallback_profile: dict[str, Any] | None = None) -> dict[str, Any]:
        course = _normalize_course_id(course) if course else None
        with self._lock:
            ctx = self._state["context"]
            if course:
                slot = self._course_ctx(course)
                through_id = int(slot.get("summary_through_id") or 0)
                candidates = [
                    e for e in ctx["exchanges"]
                    if _normalize_course_id(str(e.get("course") or "")) == course and e.get("id", 0) > through_id and e.get("reply")
                ]
                prev_summary = str(slot.get("summary") or "").strip()
            else:
                through_id = int(ctx["summary_through_id"] or 0)
                candidates = [e for e in ctx["exchanges"] if e.get("id", 0) > through_id and e.get("reply")]
                prev_summary = ctx["summary"].strip()
            if len(candidates) <= 2:
                return {"compressed": False, "context": self.context_snapshot(course=course)}
            to_fold = candidates[:-2]

        lines = []
        for e in to_fold:
            lines.append(f"[#{e['id']} | {e.get('course', '')} | {e.get('created_at', '')}] 学生：{e['prompt'][:400]}\n教师：{e['reply'][:500]}")
        transcript = "\n\n".join(lines)

        prof = self.resolve_role_profile("compressor", fallback=fallback_profile)
        if prof:
            scope_desc = f"「{course}」学科" if course else "课程"
            sys_prompt = (
                f"你是课程上下文压缩助手。请将旧摘要与新增{scope_desc}教学对话合并为精炼摘要（不超过 600 字），"
                "必须保留关键知识点、薄弱点、思维触发点、未完成问题与原文编号引用（如 #12）。"
            )
            user_prompt = f"旧摘要：\n{prev_summary or '（无）'}\n\n新增对话：\n{transcript}"
            new_summary = call_model_text(dict(prof, _task="摘要", _task_effort="low"), sys_prompt, [{"role": "user", "content": user_prompt}])
        else:
            # 无模型时做确定性本地摘要兜底
            snippets = [f"#{e['id']}({e.get('course', '')}) {e['prompt'][:48]}" for e in to_fold[-8:]]
            base = (prev_summary + "\n") if prev_summary else ""
            new_summary = (base + "已归档对话：" + "；".join(snippets)).strip()[-1200:]

        new_through = int(to_fold[-1]["id"])
        with self._lock:
            ctx = self._state["context"]
            if course:
                slot = self._course_ctx(course)
                # CAS 防并发覆盖：若其他线程已推进到更新位置，则丢弃旧摘要
                if int(slot.get("summary_through_id") or 0) >= new_through:
                    return {"compressed": False, "context": self.context_snapshot(course=course)}
                slot["summary"] = new_summary
                slot["summary_through_id"] = new_through
                slot["summary_updated_at"] = _now_iso()
                cli_s = self._state.get("cli_sessions")
                if isinstance(cli_s, dict):
                    prefix = f"course:{_normalize_course_id(course)}:"
                    for sk in [k for k in cli_s if k.startswith(prefix)]:
                        cli_s.pop(sk, None)
            else:
                if int(ctx.get("summary_through_id") or 0) >= new_through:
                    return {"compressed": False, "context": self.context_snapshot(course=course)}
                ctx["summary"] = new_summary
                ctx["summary_through_id"] = new_through
                ctx["summary_updated_at"] = _now_iso()
                self._state["cli_sessions"] = {}
            self._save()
        return {"compressed": True, "context": self.context_snapshot(course=course)}

    # ---- 跨学科对话检索（对齐 OEP memory_search） ----

    def search_exchanges(self, *, query: str = "", course: str = "", limit: int = 20) -> list[dict[str, Any]]:
        q = str(query or "").strip().lower()
        terms = [t for t in q.split() if t][:8]
        cid = _normalize_course_id(course) if course else ""
        with self._lock:
            exs = list(self._state["context"]["exchanges"])
        hits: list[dict[str, Any]] = []
        for e in reversed(exs):
            if cid and _normalize_course_id(str(e.get("course") or "")) != cid:
                continue
            blob = f"{e.get('prompt', '')}\n{e.get('reply', '')}".lower()
            if terms and not all(t in blob for t in terms):
                continue
            hits.append(copy.deepcopy(e))
            if len(hits) >= max(1, min(50, int(limit))):
                break
        return hits

    # ---- 外部题目导入与连续问答（对齐 OEP ExternalProblems） ----

    def list_external_problems(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "id": p["id"],
                    "title": p["title"],
                    "course": p.get("course") or "external",
                    "has_image": bool(p.get("image") or p.get("image_path")),
                    "turns": len(p.get("history") or []),
                    "created_at": p.get("created_at") or "",
                }
                for p in self._state.get("external_problems") or []
            ]

    def get_external_problem(self, problem_id: str) -> dict[str, Any] | None:
        pid = str(problem_id or "")
        with self._lock:
            for p in self._state.get("external_problems") or []:
                if p["id"] == pid:
                    out = copy.deepcopy(p)
                    if not out.get("image") and out.get("image_path"):
                        out["image"] = self._load_ext_image(out["image_path"])
                    return out
        return None

    def add_external_problem(self, *, title: str = "", content: str = "", image: str = "", course: str = "external") -> dict[str, Any]:
        clean_content = str(content or "").strip()[:24000]
        clean_image = str(image or "").strip()
        if not clean_content and not clean_image:
            raise ValueError("请输入题目文字或上传题目图片。")
        clean_title = str(title or "").strip()[:120] or (clean_content.splitlines()[0][:36] if clean_content else "图片题目")
        pid = f"ext_{uuid.uuid4().hex[:8]}"
        img_path = self._offload_ext_image(pid, clean_image) if clean_image.startswith("data:image/") else ""
        entry = {
            "id": pid,
            "title": clean_title,
            "course": str(course or "external")[:32],
            "content": clean_content,
            "image": "" if img_path else clean_image,
            "image_path": img_path,
            "history": [],
            "created_at": _now_iso(),
        }
        with self._lock:
            lst = self._state.setdefault("external_problems", [])
            lst.insert(0, entry)
            evicted = lst[60:]
            self._state["external_problems"] = lst[:60]
            for ev in evicted:
                self._delete_ext_image(str(ev.get("image_path") or ""))
            self._save()
            out = copy.deepcopy(entry)
            if img_path and not out.get("image"):
                out["image"] = clean_image
            return out

    def remove_external_problem(self, problem_id: str) -> bool:
        pid = str(problem_id or "")
        with self._lock:
            lst = list(self._state.get("external_problems") or [])
            removed = [p for p in lst if p["id"] == pid]
            nxt = [p for p in lst if p["id"] != pid]
            if len(nxt) == len(lst):
                return False
            self._state["external_problems"] = nxt
            for p in removed:
                self._delete_ext_image(str(p.get("image_path") or ""))
            self._save()
            return True

    def ask_external_problem(
        self,
        *,
        problem_id: str,
        prompt: str,
        fallback_profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        prob = self.get_external_problem(problem_id)
        if not prob:
            raise ValueError("找不到该外部题目。")
        q = str(prompt or "").strip()
        if not q:
            raise ValueError("请输入提问内容。")
        prof = self.resolve_role_profile("teacher", fallback=fallback_profile)
        if not prof:
            raise RuntimeError("尚未配置主教师模型，请先在左侧「模型配置」中添加配置。")

        static_sys, dyn_ctx, _ = self._split_teacher_context(
            course=prob.get("course") or "external",
            course_label="外部题目",
            unit_info="用户导入的外部题目（连续问答）",
        )
        msgs: list[dict[str, Any]] = []
        prob_img = str(prob.get("image") or "").strip()
        intro_text = f"【外部题目：{prob['title']}】\n{prob.get('content') or '（见所附题目图片）'}"
        if prob_img.startswith("data:image/"):
            try:
                intro_content: Any = _build_image_user_content(prof, prob_img, intro_text, max_bytes=8 * 1024 * 1024)
            except ValueError as img_exc:
                intro_content = f"【外部题目：{prob['title']}】\n{prob.get('content') or ''}\n[警告：题目图片未能加载（{img_exc}），请明确告知用户图片读取失败，不要猜测题面条件！]"
        else:
            intro_content = intro_text
        msgs.append({"role": "user", "content": intro_content})
        msgs.append({"role": "assistant", "content": "已收到题目，请告诉我你的思路、卡点或希望获得的提示层级。"})
        for h in (prob.get("history") or [])[-8:]:
            msgs.append({"role": "user", "content": str(h.get("prompt") or "")})
            msgs.append({"role": "assistant", "content": str(h.get("reply") or "")})
        from visual_widgets import GUIDE
        import ai_assist as _ai_assist
        use_static_system = bool(_ai_assist.cache_plan(prof)["static_system"])
        if use_static_system:
            ext_system = static_sys + "\n" + GUIDE
            user_tail = f"{q}\n\n【本轮动态教学上下文（仅供内部参考）】\n{dyn_ctx}" if dyn_ctx else q
        else:
            ext_system = (f"{static_sys}\n\n{dyn_ctx}" if dyn_ctx else static_sys) + "\n" + GUIDE
            user_tail = q
        msgs.append({"role": "user", "content": user_tail})

        raw_reply = call_model_text(prof, ext_system, msgs, cache=True)
        reply, extracted_notes = self._extract_shared_notes(raw_reply)
        if not reply:
            reply = "（本轮未返回可展示的正文，请重试。）"
        ext_course = _normalize_course_id(prob.get("course") or "external") or "external"
        for tid, note in extracted_notes:
            self._add_shared_note(note, source_course=ext_course, target_id=tid)
        turn = {
            "id": uuid.uuid4().hex[:8],
            "prompt": q,
            "reply": reply,
            "model": str(prof.get("model") or ""),
            "created_at": _now_iso(),
        }
        with self._lock:
            for p in self._state.get("external_problems") or []:
                if p["id"] == problem_id:
                    p.setdefault("history", []).append(turn)
                    p["history"] = p["history"][-40:]
                    self._save()
                    out = copy.deepcopy(p)
                    if not out.get("image") and out.get("image_path"):
                        out["image"] = self._load_ext_image(out["image_path"])
                    return out
        return prob

    def export_archive_data(self, course_store) -> dict[str, Any]:
        """导出完整学习档案（严格排除 API Key）。"""
        with self._lock:
            ctx = copy.deepcopy(self._state["context"])
            style = self.get_teacher_style()
            ext_summary = self.list_external_problems()
        return {
            "exported_at": _now_iso(),
            "teacher_style": style,
            "context_summary": ctx.get("summary") or "",
            "live_memories": ctx.get("live_memories") or [],
            "exchanges_count": len(ctx.get("exchanges") or []),
            "external_problems": ext_summary,
            "triggers": course_store.list_triggers(limit=120),
            "courses": {
                "music": course_store.snapshot(),
                "literature": course_store.literature_snapshot(),
                "english": course_store.english_snapshot(),
            },
        }


_AI_STORES: dict[str, CourseAIStore] = {}
_AI_STORES_LOCK = threading.Lock()


def get_course_ai_store(data_dir: str) -> CourseAIStore:
    """按 data_dir 返回全局唯一的 CourseAIStore 单例，避免多实例并发写盘覆盖。"""
    key = os.path.normcase(os.path.abspath(str(data_dir)))
    with _AI_STORES_LOCK:
        inst = _AI_STORES.get(key)
        if inst is None:
            inst = CourseAIStore(data_dir)
            _AI_STORES[key] = inst
        return inst
