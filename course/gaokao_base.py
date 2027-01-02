# -*- coding: utf-8 -*-
"""高考可选学科统一基类：收拢共享状态、SRS 错题本、必背卡同步、学习画像与队列操作。"""

from __future__ import annotations

import copy
import inspect
from functools import wraps
from datetime import datetime, timedelta
from typing import Any, Callable

from i18n import tr

from .gaokao_rubric import (
    exercise_answer,
    module_targets,
    planned_coverage,
    question_text,
    record_practice_result,
    remember_exercise,
    restore_practice_state,
    update_module_targets,
)
from .storage import CourseSubjectStore
from .course_sync import preserve_correction_time, stamp
from .lesson_mastery import advance, normalize_mastery, revision
from .lesson_studio import normalize_studio, prerequisites, update_studio

SRS_WRONG_INTERVALS = (1, 3, 7, 14, 30)
MAX_WRONG_BOOK = 240
LESSON_STATUS_RANK = {"todo": 0, "in_progress": 1, "done": 2}


def _submission_image_hashes(kwargs: dict[str, Any]) -> list[str]:
    """为 guard_submission 计算保序图片哈希（前 16 位 hex），避免空文字换图误判重复提交。"""
    import base64
    import hashlib
    from .question_images import _sha_from_ref

    hashes: list[str] = []
    seen: set[str] = set()

    def _add(short_h: str) -> None:
        if short_h and short_h not in seen:
            seen.add(short_h)
            hashes.append(short_h)

    refs = kwargs.get("image_refs")
    if isinstance(refs, list):
        for r in refs:
            sha = _sha_from_ref(r)
            if sha:
                _add(sha[:16])
    raw_imgs = kwargs.get("image_data_url")
    raw_imgs_multi = kwargs.get("image_data_urls")
    seq: list[Any] = []
    if raw_imgs:
        seq.extend([raw_imgs] if isinstance(raw_imgs, str) else list(raw_imgs))
    if raw_imgs_multi:
        seq.extend([raw_imgs_multi] if isinstance(raw_imgs_multi, str) else list(raw_imgs_multi))
    for url in seq:
        s = str(url or "").strip()
        if not s:
            continue
        if "," in s and s.startswith("data:image/"):
            enc = s.partition(",")[2]
            try:
                _add(hashlib.sha256(base64.b64decode(enc, validate=False)).hexdigest()[:16])
            except Exception:
                _add(hashlib.sha256(s.encode("utf-8")).hexdigest()[:16])
        else:
            _add(hashlib.sha256(s.encode("utf-8")).hexdigest()[:16])
    return hashes


def guard_submission(method):
    """防止同一题相同答案的并发/重复请求重复阅卷及记账。"""
    signature = inspect.signature(method)

    @wraps(method)
    def wrapped(self, *args, **kwargs):
        bound = signature.bind(self, *args, **kwargs)
        bound.apply_defaults()
        mid = self.get_module(bound.arguments.get("module_id"))["id"]
        exercise_id = str(bound.arguments.get("exercise_id") or "").strip()
        answer = str(bound.arguments.get("answer", bound.arguments.get("user_answer", "")) or "").strip()
        process = str(bound.arguments.get("process") or "").strip()
        img_hashes = _submission_image_hashes(bound.arguments)
        fingerprint = f"{answer}\u241f{process}\u241f{','.join(img_hashes)}"
        legacy_fp = f"{answer}\u241f{process}"
        with self._lock:
            collection = (self._state.get("exercises") or {}).get(mid)
            if isinstance(collection, list):
                target = next((row for row in collection if row.get("id") == exercise_id), None)
            else:
                target = collection if isinstance(collection, dict) else None
                exercise_id = exercise_id or str((target or {}).get("id") or "")
                if target and exercise_id and target.get("id") != exercise_id:
                    target = None
            previous_fingerprint = ""
            if target:
                previous_fingerprint = str(target.get("_submitted_fingerprint") or "") or (
                    f"{str(target.get('user_answer') or '').strip()}\u241f{str(target.get('user_process') or '').strip()}"
                )
            same_fp = previous_fingerprint == fingerprint or (not img_hashes and previous_fingerprint == legacy_fp)
            if target and same_fp and not bound.arguments.get("is_retry") and (
                target.get("submitted") or target.get("evaluated_at")
            ):
                return copy.deepcopy(target)
            if target is None:
                key = None
                inflight = None
            else:
                inflight = getattr(self, "_grading_inflight", None)
                if inflight is None:
                    inflight = set()
                    self._grading_inflight = inflight
                key = (mid, str(target.get("id") or exercise_id))
                if key in inflight:
                    raise ValueError("这道题正在阅卷，请稍候。")
                inflight.add(key)
        if key is None:
            # 让原方法返回其既有、较具体的过期题目错误；不持锁调用，避免长时间阻塞其他课程操作。
            return method(self, *args, **kwargs)
        try:
            return method(self, *args, **kwargs)
        finally:
            with self._lock:
                inflight.discard(key)

    return wrapped


def _pack_memory_chunks(items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """将必背条目按每组 3–5 条均衡打包为专门课时，避免一章拆得过碎。"""
    n = len(items)
    if n == 0:
        return []
    if n <= 5:
        return [list(items)]
    k = (n + 4) // 5
    base, rem = divmod(n, k)
    chunks: list[list[dict[str, Any]]] = []
    pos = 0
    for i in range(k):
        sz = base + (1 if i < rem else 0)
        chunks.append(list(items[pos:pos + sz]))
        pos += sz
    return chunks


def normalize_lesson_progress(raw: Any) -> dict[str, dict[str, Any]]:
    """规范化各章连续课程学习进度。"""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    for mid, mdata in raw.items():
        smid = str(mid or "").strip()
        if not smid or not isinstance(mdata, dict):
            continue
        lessons_in = mdata.get("lessons")
        lessons_out: dict[str, dict[str, Any]] = {}
        if isinstance(lessons_in, dict):
            for lid, ldata in lessons_in.items():
                slid = str(lid or "").strip()
                if not slid or not isinstance(ldata, dict):
                    continue
                status = str(ldata.get("status") or "todo").strip().lower()
                if status not in LESSON_STATUS_RANK:
                    status = "todo"
                lessons_out[slid] = {
                    "status": status,
                    "note": str(ldata.get("note") or "")[:2000],
                    "completed_at": str(ldata.get("completed_at") or ""),
                    "passed_by": str(ldata.get("passed_by") or ""),
                    "review_count": max(0, int(ldata.get("review_count") or 0)),
                    "updated_at": str(ldata.get("updated_at") or ""),
                    "reset_rev": str(ldata.get("reset_rev") or ""),
                    "note_rev": str(ldata.get("note_rev") or ""),
                    "mastery": normalize_mastery(ldata.get("mastery")),
                    "studio": normalize_studio(ldata.get("studio")),
                }
        out[smid] = {
            "current_lesson_id": str(mdata.get("current_lesson_id") or "").strip(),
            "lessons": lessons_out,
        }
    return out


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _add_days(days: int) -> str:
    return (datetime.now() + timedelta(days=max(0, int(days)))).strftime("%Y-%m-%d")


def _clean_prompt_snippet(text: Any, limit: int = 80) -> str:
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    return s if len(s) <= limit else s[: max(1, limit - 1)] + "…"


class GaokaoSubjectStore(CourseSubjectStore):
    """高考六科共享基类：统一错题本 SRS、模块目标、基础模式与伴侣/教师学习画像。"""

    modules_tuple: tuple[dict[str, Any], ...] = ()
    default_module_id: str = ""
    subject_label: str = ""

    def _module_map(self) -> dict[str, dict[str, Any]]:
        return {m["id"]: m for m in self.modules_tuple}

    def attach_media_store(self, media_store: Any) -> None:
        """挂载内容寻址 AttemptMediaStore，用于持久化作答图与读取原图做订正/重判。"""
        self._media_store = media_store

    def _prepare_submission_inputs(
        self,
        *,
        image_data_url: str | list[str] | None = None,
        image_data_urls: list[str] | tuple[str, ...] | None = None,
        image_meta: list[dict[str, Any]] | dict[str, Any] | None = None,
        image_refs: list[dict[str, Any]] | None = None,
        prev_image_data_url: str | list[str] | None = None,
        prev_image_ref: dict[str, Any] | str | None = None,
        enhance: bool = False,
        prefer: str = "",
        protocol: str = "openai",
        model: str = "",
    ) -> dict[str, Any]:
        """统一归一化六科作答图片（兼容 data URL 与 CAS image_refs），绝不把 base64 写进 JSON。"""
        import base64
        import re
        from . import image_pipeline
        from .grading_prompts import _norm_meta, normalize_submission_images

        media_store = getattr(self, "_media_store", None)
        proto = str(protocol or "openai").strip().lower() or "openai"
        warnings: list[str] = []
        urls: list[str] = []
        metas: list[dict[str, Any]] = []
        hashes: list[str] = []
        persisted_refs: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        media_url_re = re.compile(r"/api/course_media/([0-9a-fA-F]{64})")

        def _sha_from_ref_or_url(raw: Any) -> str:
            if isinstance(raw, dict):
                cand = str(raw.get("sha256") or raw.get("id") or raw.get("hash") or "").strip().lower()
                if re.fullmatch(r"[0-9a-f]{64}", cand):
                    return cand
                for k in ("orig_url", "url", "thumb_url"):
                    m = media_url_re.search(str(raw.get(k) or ""))
                    if m:
                        return m.group(1).lower()
                return ""
            s = str(raw or "").strip()
            if not s:
                return ""
            if re.fullmatch(r"[0-9a-fA-F]{64}", s):
                return s.lower()
            m = media_url_re.search(s)
            return m.group(1).lower() if m else ""

        def _enhance_bytes(data: bytes, mime: str) -> tuple[bytes, str]:
            """对送检图做轻量文档增强；无专用增强函数时走规范压缩/EXIF旋正。"""
            if not enhance or not data:
                return data, mime
            fn = getattr(image_pipeline, "enhance_document_image", None) or getattr(image_pipeline, "enhance_image", None)
            if callable(fn):
                try:
                    out = fn(data, mime)
                    if isinstance(out, tuple) and len(out) >= 2 and out[0]:
                        return out[0], str(out[1] or mime)
                    if isinstance(out, (bytes, bytearray)) and out:
                        return bytes(out), mime
                except Exception:
                    pass
            # 兜底：经 prepare_grade_image 执行 EXIF 旋正、去 GPS 与高质压缩
            try:
                out_b, out_m, _ = image_pipeline.prepare_grade_image(
                    data, mime, protocol=proto, model=model, image_count=1,
                )
                if out_b:
                    return out_b, out_m or mime
            except Exception:
                pass
            return data, mime

        def _bytes_to_data_url(raw_bytes: bytes, mime: str) -> str:
            m = str(mime or "").strip().lower() or "image/jpeg"
            return f"data:{m};base64,{base64.b64encode(raw_bytes).decode('ascii')}"

        def _load_cas_data_url(sha: str, image_count: int = 1) -> str:
            if media_store is None or not sha:
                return ""
            raw_bytes = b""
            mime = ""
            if hasattr(media_store, "get_grade_bytes"):
                try:
                    raw_bytes, mime, _ = media_store.get_grade_bytes(
                        sha, protocol=proto, model=model, image_count=max(1, image_count),
                    )
                except Exception:
                    raw_bytes = b""
                    mime = ""
            if not raw_bytes and hasattr(media_store, "read_bytes"):
                try:
                    orig_bytes, orig_mime = media_store.read_bytes(sha, kind="orig")
                    raw_bytes, mime, _ = image_pipeline.prepare_grade_image(
                        orig_bytes, orig_mime, protocol=proto, model=model, image_count=max(1, image_count),
                    )
                except Exception:
                    raw_bytes = b""
                    mime = ""
            if raw_bytes:
                raw_bytes, mime = _enhance_bytes(raw_bytes, mime)
                return _bytes_to_data_url(raw_bytes, mime)
            if hasattr(media_store, "to_data_url"):
                try:
                    return media_store.to_data_url(sha, kind="orig")
                except TypeError:
                    return media_store.to_data_url(sha, variant="orig")
            return ""

        def _maybe_prepare_data_url(url: str, image_count: int = 1) -> str:
            if not enhance and proto == "openai":
                return url
            if not url.startswith("data:image/") or "," not in url:
                return url
            header, _, encoded = url.partition(",")
            if not header.endswith(";base64") or not encoded:
                return url
            try:
                raw_bytes = base64.b64decode(encoded, validate=True)
                mime = header[5:].split(";", 1)[0] or "image/jpeg"
                if enhance:
                    raw_bytes, mime = _enhance_bytes(raw_bytes, mime)
                return _bytes_to_data_url(raw_bytes, mime)
            except Exception:
                return url

        # 1) 先解析 CAS image_refs（优先走 get_grade_bytes 实现 EXIF 旋正/去 GPS/预算控制）
        if image_refs:
            valid_refs = []
            for raw_ref in image_refs:
                if not isinstance(raw_ref, dict):
                    continue
                ref_sha = _sha_from_ref_or_url(raw_ref)
                if not ref_sha:
                    continue
                norm_ref = dict(raw_ref)
                norm_ref["sha256"] = ref_sha
                valid_refs.append(norm_ref)
            if media_store is not None:
                for idx, ref in enumerate(valid_refs):
                    sha = str(ref.get("sha256") or "").strip().lower()
                    if not sha:
                        continue
                    short_h = sha[:16]
                    if short_h in seen_hashes:
                        continue
                    try:
                        u = _load_cas_data_url(sha, image_count=len(valid_refs))
                    except Exception:
                        u = ""
                    if not u:
                        raise ValueError(f"第 {idx + 1} 张作答图片本地缺失，请等待同步完成后重试。")
                    urls.append(u)
                    metas.append(_norm_meta(ref, len(metas)))
                    hashes.append(short_h)
                    persisted_refs.append(ref)
                    seen_hashes.add(short_h)
            else:
                for ref in valid_refs:
                    sha = str(ref.get("sha256") or "").strip().lower()
                    short_h = sha[:16]
                    if short_h in seen_hashes:
                        continue
                    hashes.append(short_h)
                    persisted_refs.append(ref)
                    seen_hashes.add(short_h)

        # 2) 合并 image_data_url 与 image_data_urls（保序去重）
        raw_data_urls: list[str] = []
        if image_data_url:
            if isinstance(image_data_url, str):
                raw_data_urls.append(image_data_url)
            else:
                raw_data_urls.extend(image_data_url)
        if image_data_urls:
            if isinstance(image_data_urls, str):
                raw_data_urls.append(image_data_urls)
            else:
                raw_data_urls.extend(image_data_urls)

        if raw_data_urls:
            u2, m2, h2 = normalize_submission_images(raw_data_urls, image_meta=image_meta)
            for idx, (u, m, h) in enumerate(zip(u2, m2, h2)):
                if h in seen_hashes:
                    continue
                send_u = _maybe_prepare_data_url(u, image_count=len(u2))
                urls.append(send_u)
                metas.append(m)
                hashes.append(h)
                seen_hashes.add(h)
                if media_store is not None:
                    try:
                        role = m.get("role") if isinstance(m, dict) else "answer"
                        ref = media_store.put_data_url(u, meta={"role": role})
                        if ref:
                            persisted_refs.append(ref)
                    except Exception:
                        pass

        # 3) 解析上次原图（兼容 data URL、/api/course_media/<sha> 与 prev_image_ref）
        prev_urls: list[str] = []
        prev_seen: set[str] = set()

        def _append_prev_sha(sha: str) -> None:
            if not sha or sha[:16] in prev_seen:
                return
            if media_store is None:
                warnings.append("未挂载媒体存储，已跳过上次原图对比。")
                return
            try:
                u = _load_cas_data_url(sha, image_count=1)
                if u:
                    prev_urls.append(u)
                    prev_seen.add(sha[:16])
                else:
                    warnings.append(f"上次原图缺失（{sha[:12]}），已跳过双图对比。")
            except Exception as exc:
                warnings.append(f"上次原图读取失败（{str(exc)[:60]}），已跳过双图对比。")

        if prev_image_ref:
            sha = _sha_from_ref_or_url(prev_image_ref)
            if sha:
                _append_prev_sha(sha)
            elif isinstance(prev_image_ref, str) and prev_image_ref.strip().startswith("data:image/"):
                try:
                    pu, _, ph = normalize_submission_images(prev_image_ref.strip())
                    for u, h in zip(pu, ph):
                        if h not in prev_seen:
                            prev_urls.append(_maybe_prepare_data_url(u))
                            prev_seen.add(h)
                except Exception as exc:
                    warnings.append(f"上次原图解析失败（{str(exc)[:60]}），已跳过双图对比。")

        if prev_image_data_url:
            prev_items = [prev_image_data_url] if isinstance(prev_image_data_url, str) else list(prev_image_data_url)
            for item in prev_items:
                s = str(item or "").strip()
                if not s:
                    continue
                if s.startswith("data:image/"):
                    try:
                        pu, _, ph = normalize_submission_images(s)
                        for u, h in zip(pu, ph):
                            if h not in prev_seen:
                                prev_urls.append(_maybe_prepare_data_url(u))
                                prev_seen.add(h)
                    except Exception as exc:
                        warnings.append(f"上次原图解析失败（{str(exc)[:60]}），已跳过双图对比。")
                else:
                    sha = _sha_from_ref_or_url(s)
                    if sha:
                        _append_prev_sha(sha)
                    else:
                        warnings.append("上次原图地址无法识别，已跳过双图对比。")

        prefer_norm = str(prefer or "").strip().lower()
        if prefer_norm not in ("image", "text"):
            prefer_norm = ""

        return {
            "urls": urls,
            "metas": metas,
            "hashes": hashes,
            "refs": persisted_refs,
            "prev_urls": prev_urls,
            "prefer": prefer_norm,
            "enhanced": bool(enhance),
            "warnings": warnings,
        }

    def _apply_vision_fields(
        self,
        target: dict[str, Any],
        result: dict[str, Any],
        *,
        submission_mode: str,
        img_pack: dict[str, Any],
        upload_ms: int = 0,
        is_retry: bool = False,
    ) -> None:
        from .diagram_renderer import render_annotation_overlay
        overlay = render_annotation_overlay(
            result.get("annotations"),
            first_error=result.get("first_error"),
        )
        # 本轮已获得明确结果：先清掉上一次拒判留下的待核标记；待核分支随后会重新置位。
        target["needs_rescan"] = False
        target["needs_user_confirm"] = False
        target["submission_mode"] = submission_mode
        target["image_count"] = len(img_pack.get("hashes") or ())
        target["image_hashes"] = list(img_pack.get("hashes") or ())
        if img_pack.get("refs"):
            target["user_image_refs"] = list(img_pack["refs"])
            media_store = getattr(self, "_media_store", None)
            if media_store is not None and overlay:
                try:
                    first_sha = str(img_pack["refs"][0].get("sha256") or "")
                    if first_sha:
                        media_store.save_annotation(first_sha, {"svg": overlay, "first_error": result.get("first_error")})
                except Exception:
                    pass
        if img_pack.get("prefer"):
            target["prefer"] = img_pack["prefer"]
        for key in ("recognized_answer", "transcription", "transcription_confidence", "first_error",
                    "annotations", "sub_tags", "consensus_state", "trace_id", "error_attribution",
                    "models_used", "arbitrated", "single_model_fallback"):
            if key in result and result.get(key) not in (None, ""):
                target[key] = result.get(key)
        if overlay:
            target["annotation_overlay"] = overlay
        if upload_ms:
            target["upload_ms"] = max(0, int(upload_ms))
        if is_retry:
            target["is_retry"] = True

    @staticmethod
    def _prefer_note(prefer: str) -> str:
        p = str(prefer or "").strip().lower()
        if p == "image":
            return "【图字优先级】学生已指定以图片作答为准；若图片与文字存在微小差异，优先采信图片内容。"
        if p == "text":
            return "【图字优先级】学生已指定以文字作答为准；若图片与文字存在微小差异，优先采信文字内容。"
        return ""

    def _persist_pending_vision_unlocked(
        self,
        target: dict[str, Any],
        res: dict[str, Any],
        *,
        submission_mode: str,
        img_pack: dict[str, Any],
        upload_ms: int = 0,
        is_retry: bool = False,
        is_list_style: bool = False,
    ) -> dict[str, Any]:
        """将 UNREADABLE/CONFLICT/QUESTION_INVALID 等待核状态落盘（不锁定、不写错题本、不计成绩）。"""
        self._apply_vision_fields(
            target, res, submission_mode=submission_mode,
            img_pack=img_pack, upload_ms=upload_ms, is_retry=is_retry,
        )
        verdict = str(res.get("verdict") or "UNREADABLE")
        feedback = str(res.get("feedback") or "")
        if img_pack.get("warnings"):
            warn_text = "；".join(str(w) for w in img_pack["warnings"][:3])
            feedback = f"{feedback}\n（提示：{warn_text}）" if feedback else f"（提示：{warn_text}）"
        updates: dict[str, Any] = {
            "verdict": verdict,
            "submitted": False,
            "is_correct": None,
            "process_feedback": feedback,
            "feedback": feedback,
            "unreadable_regions": res.get("unreadable_regions") or [],
            "needs_rescan": (verdict == "UNREADABLE"),
            "needs_user_confirm": (verdict == "CONFLICT" or res.get("transcription_confidence") == "low"),
        }
        if is_list_style:
            updates["evaluated_at"] = ""
            if target.get("status") in ("passed", "evaluated"):
                updates["status"] = "open"
        target.update(updates)
        self._save()
        return copy.deepcopy(target)

    def referenced_image_hashes(self) -> set[str]:
        """导出本学科当前所有活跃引用的 SHA-256 哈希集合（供 CAS 垃圾回收使用）。"""
        out: set[str] = set()
        def _collect(refs: Any) -> None:
            if isinstance(refs, dict):
                sha = str(refs.get("sha256") or refs.get("id") or refs.get("hash") or "").strip().lower()
                if len(sha) == 64:
                    out.add(sha)
            elif isinstance(refs, list):
                for item in refs:
                    _collect(item)
        with self._lock:
            for w in self._state.get("wrong_book") or []:
                if isinstance(w, dict):
                    for k in ("user_image_refs", "first_image_refs", "question_image_refs", "origin_img_ref", "corrected_img_ref"):
                        _collect(w.get(k))
            for h in self._state.get("history") or []:
                if isinstance(h, dict):
                    for k in ("user_image_refs", "question_image_refs"):
                        _collect(h.get(k))
            for bucket_key in ("exercises", "exercise_queue", "staged_questions"):
                bucket = self._state.get(bucket_key) or {}
                if isinstance(bucket, dict):
                    for v in bucket.values():
                        rows = v if isinstance(v, list) else [v]
                        for r in rows:
                            if isinstance(r, dict):
                                for k in ("user_image_refs", "question_image_refs"):
                                    _collect(r.get(k))
        return out

    def _load_exercise_question_images(
        self,
        ex: dict[str, Any] | None,
        *,
        protocol: str = "openai",
        model: str = "",
    ) -> tuple[list[str], list[dict[str, Any]]]:
        """读取题目附带的生图配图为 (data_urls, metas)，meta 均标注 role='question'。"""
        from .question_images import load_question_images
        return load_question_images(
            ex,
            getattr(self, "_media_store", None),
            protocol=protocol,
            model=model,
        )

    def _call_evaluator_with_question_images(
        self,
        prof: dict[str, Any],
        sys_p: str,
        usr_p: str,
        ex: dict[str, Any] | None,
        *,
        json_output: bool = False,
        call_fn: Any = None,
    ) -> str:
        """纯文字作答提交时，若题目本身附有配图，一并发送题目图给阅卷/评估模型；不支持看图时平滑退回纯文本。"""
        from .course_ai import _build_image_user_content, call_model_text
        from .vision_pipeline import _is_vision_error, check_vision_profile

        invoke = call_fn or call_model_text
        q_urls, q_metas = self._load_exercise_question_images(
            ex,
            protocol=str(prof.get("protocol") or "openai"),
            model=str(prof.get("model") or ""),
        )
        can_send = bool(q_urls) and check_vision_profile(prof)[0]
        if can_send:
            sys_eff = sys_p + "\n【题目配图】所附「题目图」是题干的一部分（并非学生作答），请结合图示条件与文字题干进行评判。"
            try:
                content = _build_image_user_content(
                    prof,
                    q_urls,
                    usr_p,
                    image_metas=q_metas,
                    label_pages=True,
                    max_images=max(6, len(q_urls)),
                )
            except Exception:
                can_send = False
                sys_eff = sys_p
                content = usr_p
        else:
            sys_eff = sys_p
            content = usr_p
        try:
            return invoke(prof, sys_eff, [{"role": "user", "content": content}], json_output=json_output)
        except Exception as exc:
            if can_send and _is_vision_error(exc):
                return invoke(prof, sys_p, [{"role": "user", "content": usr_p}], json_output=json_output)
            raise

    def transcribe_exercise(
        self,
        module_id: str,
        *,
        exercise_id: str = "",
        image_data_url: str | list[str] | None = None,
        image_data_urls: list[str] | tuple[str, ...] | None = None,
        image_meta: list[dict[str, Any]] | dict[str, Any] | None = None,
        image_refs: list[dict[str, Any]] | None = None,
        reader_profiles: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
        profile: dict[str, Any] | None = None,
        evaluator_profile: dict[str, Any] | None = None,
        enhance: bool = False,
    ) -> dict[str, Any]:
        """两阶段 Stage 1：双路视觉转录并返回可编辑摘要供学生确认。"""
        del module_id, exercise_id
        from .vision_pipeline import transcribe_dual
        pack = self._prepare_submission_inputs(
            image_data_url=image_data_url,
            image_data_urls=image_data_urls,
            image_meta=image_meta,
            image_refs=image_refs,
            enhance=enhance,
        )
        if not pack["urls"]:
            raise ValueError("请先上传作答图片。")
        readers = list(reader_profiles or ())
        if not readers:
            readers = [p for p in (profile, evaluator_profile) if p]
        res = transcribe_dual(pack["urls"], self.course_id, readers, metas=pack["metas"])
        res["image_hashes"] = pack["hashes"]
        if pack["refs"]:
            res["user_image_refs"] = pack["refs"]
        return res

    @staticmethod
    def is_pending_exercise(ex: dict | None) -> bool:
        return bool(ex and not (ex.get("teacher_confirmed") or ex.get("submitted")
                                or ex.get("evaluated_at") or ex.get("disputed"))
                    and (ex.get("status") or "open") == "open")

    def _current_exercise_id(self, mid: str) -> str:
        slot = self._state.get("exercises", {}).get(mid)
        if isinstance(slot, list):
            slot = slot[0] if slot else None
        return str(slot.get("id") or "") if isinstance(slot, dict) else ""

    def _publish_exercise(
        self, draft: dict, expected_id: str, keep_current: bool,
        review_draft: Callable[[dict, str], dict] | None,
    ) -> dict:
        """锁外完成截图、视觉修图和解题；通过前不占当前题、队列或去重名额。"""
        mid = draft["module_id"]
        item = review_draft(draft, self.course_id) if review_draft else draft
        with self._lock:
            if self._current_exercise_id(mid) != expected_id:
                raise RuntimeError("出题期间当前题已切换，请重新出题。")
            slots = self._state.setdefault("exercises", {})
            if keep_current and expected_id:
                self._state.setdefault("exercise_queue", {}).setdefault(mid, []).append(item)
            elif isinstance(self, GaokaoListSubjectStore):
                slots[mid] = [item, *(slots.get(mid) or [])[:29]]
            else:
                slots[mid] = item
            remember_exercise(self._state, item)
            self._save()
            return copy.deepcopy(item)

    def _pending_queue(self, mid: str) -> list[dict]:
        queue = (self._state.get("exercise_queue") or {}).get(mid) or []
        return [ex for ex in queue if self.is_pending_exercise(ex)]

    def _pop_pending(self, mid: str) -> dict | None:
        queue = self._pending_queue(mid)
        if not queue:
            return None
        self._state["exercise_queue"][mid] = queue[1:]
        return queue[0]

    def get_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or self.default_module_id).strip().upper()
        mmap = self._module_map()
        if mid in mmap:
            return dict(mmap[mid])
        if self.default_module_id in mmap:
            return dict(mmap[self.default_module_id])
        return dict(self.modules_tuple[0]) if self.modules_tuple else {"id": mid, "name": mid}

    def is_memory_item(self, item_id: str, module_id: str | None = None) -> bool:
        iid = str(item_id or "").strip()
        if not iid:
            return False
        module_ids = [self.get_module(module_id)["id"]] if module_id else [m["id"] for m in self.modules_tuple]
        for mid in module_ids:
            for key in ("indexes", "index_items"):
                bucket = self._state.get(key) or {}
                rows = bucket.get(mid) if isinstance(bucket, dict) else None
                if isinstance(rows, list) and any(isinstance(row, dict) and row.get("id") == iid and row.get("kind") == "memory" for row in rows):
                    return True
                if isinstance(rows, dict):
                    entries = rows.get("entries")
                    if isinstance(entries, list) and any(isinstance(row, dict) and row.get("id") == iid and row.get("kind") == "memory" for row in entries):
                        return True
                    if any(isinstance(row, dict) and row.get("id") == iid and row.get("kind") == "memory" for row in rows.values()):
                        return True
            raw_entries = self._module_raw_entries(mid)
            if any(isinstance(row, dict) and row.get("id") == iid and row.get("kind") == "memory" for row in raw_entries):
                return True
        return False

    def _reset_progress_for_changed_lessons_unlocked(self, module_id: str, old_entries: list[dict[str, Any]], new_entries: list[dict[str, Any]]) -> None:
        """索引重生成后，只重置内容发生变化或已移除课时的进度，保留未变条目。"""
        mid = self.get_module(module_id)["id"]
        old_map = {str(row.get("id") or ""): row for row in old_entries if isinstance(row, dict) and row.get("id")}
        new_map = {str(row.get("id") or ""): row for row in new_entries if isinstance(row, dict) and row.get("id")}
        changed_ids = {
            lid for lid in old_map.keys() | new_map.keys()
            if lid not in old_map or lid not in new_map or any(
                old_map[lid].get(key) != new_map[lid].get(key)
                for key in ("kind", "title", "name", "summary", "goal", "pitfall", "prerequisites")
            )
        }
        if not changed_ids:
            return
        progress = self._state.setdefault("lesson_progress", {}).get(mid)
        if not isinstance(progress, dict):
            return
        lessons = progress.get("lessons")
        if isinstance(lessons, dict):
            for lid in changed_ids:
                lessons.pop(lid, None)
        if str(progress.get("current_lesson_id") or "") in changed_ids:
            progress["current_lesson_id"] = ""

    def _current_module_id(self) -> str:
        return str(
            self._state.get("active_module_id")
            or self._state.get("selected_module")
            or self.default_module_id
        )

    def set_basic_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["basic_mode"] = bool(enabled)
            from .course_sync import touch_setting_mt
            touch_setting_mt(self._state, "basic_mode")
            self._save()
        return self.snapshot()

    def set_targets(
        self,
        *,
        difficulty: int | None = None,
        novelty: int | None = None,
        module_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            from .course_sync import touch_setting_mt
            mid = self.get_module(module_id or self._current_module_id())["id"]
            d, n = update_module_targets(self._state, mid, difficulty=difficulty, novelty=novelty)
            self._state["difficulty_target"] = d
            self._state["novelty_target"] = n
            touch_setting_mt(self._state, f"mt:{mid}")
            touch_setting_mt(self._state, "difficulty_target")
            touch_setting_mt(self._state, "novelty_target")
            self._save()
        return self.snapshot()

    # ---- 全科 SRS 错题本 ----

    def _record_wrong_book(
        self,
        module_id: str,
        ex: dict[str, Any],
        is_correct: bool,
        *,
        user_answer: str = "",
        feedback: str = "",
        submission_mode: str = "",
        recognized_answer: str = "",
        image_count: int = 0,
        image_hashes: list[str] | None = None,
        user_image_refs: list[dict[str, Any]] | None = None,
        origin_img_ref: dict[str, Any] | None = None,
        annotation_overlay: str = "",
        first_error_summary: str = "",
        sub_tags: list[str] | None = None,
        consensus_state: str = "",
        transcription: str = "",
        is_retry: bool = False,
    ) -> None:
        """答错自动入错题本并安排次日复刷；复刷答对推进 SRS 间隔等级。"""
        book = self._state.setdefault("wrong_book", [])
        ex_id = str(ex.get("id") or "")
        if not ex_id:
            return
        now_s = _now_iso()
        existing = next((item for item in book if item.get("id") == ex_id), None)
        if existing is not None:
            preserve_correction_time(existing)
        refs_list = [dict(r) for r in (user_image_refs or ()) if isinstance(r, dict) and r.get("sha256")]
        q_refs_list = [dict(r) for r in (ex.get("question_image_refs") or ()) if isinstance(r, dict) and r.get("sha256")]
        if not is_correct:
            if existing is not None:
                existing["wrong_count"] = int(existing.get("wrong_count") or 1) + 1
                existing["srs_level"] = 0
                existing["next_review_day"] = _add_days(SRS_WRONG_INTERVALS[0])
                existing["mastered"] = False
                existing["last_wrong_at"] = now_s
                existing["updated_at"] = now_s
                if user_answer:
                    existing["user_answer"] = str(user_answer)[:2000]
                if feedback:
                    existing["feedback"] = str(feedback)[:2000]
                if refs_list:
                    if not existing.get("first_image_refs"):
                        existing["first_image_refs"] = list(refs_list)
                    existing["user_image_refs"] = list(refs_list)
                if q_refs_list and not existing.get("question_image_refs"):
                    existing["question_image_refs"] = list(q_refs_list)
                if image_hashes:
                    existing["image_hashes"] = list(image_hashes)
                if image_count:
                    existing["image_count"] = int(image_count)
                if submission_mode:
                    existing["submission_mode"] = submission_mode
                if recognized_answer:
                    existing["recognized_answer"] = str(recognized_answer)[:1000]
                if annotation_overlay:
                    existing["annotation_overlay"] = str(annotation_overlay)[:16000]
                if first_error_summary:
                    existing["first_error_summary"] = str(first_error_summary)[:240]
                if sub_tags:
                    existing["sub_tags"] = list(sub_tags)[:6]
                if consensus_state:
                    existing["consensus_state"] = consensus_state
                if transcription:
                    existing["transcription"] = str(transcription)[:3000]
            else:
                entry: dict[str, Any] = {
                    "id": ex_id,
                    "exercise_id": ex_id,
                    "module_id": module_id,
                    "question_type": str(ex.get("question_type") or "open_ended"),
                    "stem": str(ex.get("stem") or "")[:3000],
                    "diagram_svg": str(ex.get("diagram_svg") or "")[:12000],
                    "expected_answer": exercise_answer(ex)[:2000],
                    "solution": str(ex.get("solution") or "")[:3000],
                    "user_answer": str(user_answer)[:2000],
                    "feedback": str(feedback)[:2000],
                    "wrong_count": 1,
                    "srs_level": 0,
                    "next_review_day": _add_days(SRS_WRONG_INTERVALS[0]),
                    "mastered": False,
                    "last_wrong_at": now_s,
                    "updated_at": now_s,
                }
                # 同题重新答错属于撤销后的新一轮，即使与异议发生在同一秒。
                reset = (self._state.get("wrong_resets") or {}).get(ex_id)
                if reset:
                    entry["wrong_reset_rev"] = reset
                if refs_list:
                    entry["first_image_refs"] = list(refs_list)
                    entry["user_image_refs"] = list(refs_list)
                if q_refs_list:
                    entry["question_image_refs"] = list(q_refs_list)
                if origin_img_ref and isinstance(origin_img_ref, dict):
                    entry["origin_img_ref"] = dict(origin_img_ref)
                if image_hashes:
                    entry["image_hashes"] = list(image_hashes)
                if image_count:
                    entry["image_count"] = int(image_count)
                if submission_mode:
                    entry["submission_mode"] = submission_mode
                if recognized_answer:
                    entry["recognized_answer"] = str(recognized_answer)[:1000]
                if annotation_overlay:
                    entry["annotation_overlay"] = str(annotation_overlay)[:16000]
                if first_error_summary:
                    entry["first_error_summary"] = str(first_error_summary)[:240]
                if sub_tags:
                    entry["sub_tags"] = list(sub_tags)[:6]
                if consensus_state:
                    entry["consensus_state"] = consensus_state
                if transcription:
                    entry["transcription"] = str(transcription)[:3000]
                book.append(entry)
                if len(book) > MAX_WRONG_BOOK:
                    del book[:-MAX_WRONG_BOOK]
        elif existing is not None:
            lvl = min(len(SRS_WRONG_INTERVALS) - 1, int(existing.get("srs_level") or 0) + 1)
            existing["srs_level"] = lvl
            existing["next_review_day"] = _add_days(SRS_WRONG_INTERVALS[lvl])
            existing["mastered"] = lvl >= len(SRS_WRONG_INTERVALS) - 1
            existing["last_reviewed_at"] = now_s
            existing["updated_at"] = now_s
            if is_retry and refs_list:
                existing["corrected_img_ref"] = dict(refs_list[0])
                existing["corrected_at"] = datetime.now().isoformat(timespec="microseconds")
                existing["correction_verified"] = True

    def due_wrong_items(self, module_id: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        today = _today_str()
        with self._lock:
            out = []
            for item in self._state.get("wrong_book") or []:
                if not isinstance(item, dict) or item.get("mastered"):
                    continue
                if module_id and item.get("module_id") != module_id:
                    continue
                if str(item.get("next_review_day") or "") <= today:
                    out.append(copy.deepcopy(item))
            out.sort(key=lambda x: (-int(x.get("wrong_count") or 1), str(x.get("next_review_day") or "")))
            return out[: max(1, int(limit))]

    def resolve_wrong_item(self, ex_id: str) -> bool:
        target = str(ex_id or "").strip()
        if not target:
            return False
        with self._lock:
            book = self._state.setdefault("wrong_book", [])
            for item in book:
                if item.get("id") == target:
                    preserve_correction_time(item)
                    item["mastered"] = True
                    item["srs_level"] = len(SRS_WRONG_INTERVALS) - 1
                    now_s = _now_iso()
                    item["last_reviewed_at"] = now_s
                    item["updated_at"] = now_s
                    self._save()
                    return True
        return False

    # ---- 连续课程流（由章节知识与必背索引编译为有序课时） ----

    def _normalize_lesson_progress(self, st: dict[str, Any], raw: dict[str, Any]) -> None:
        lp = raw.get("lesson_progress") if isinstance(raw, dict) else None
        st["lesson_progress"] = normalize_lesson_progress(lp)
        if isinstance(raw, dict) and isinstance(raw.get("lesson_catalog"), dict):
            st["lesson_catalog"] = copy.deepcopy(raw["lesson_catalog"])

    def _module_raw_entries(self, module_id: str) -> list[dict[str, Any]]:
        """统一读取指定模块的原始知识点/技巧/必背条目（兼容列表式与单题槽位式存储）。"""
        mid = self.get_module(module_id)["id"]
        mod = self.get_module(mid)
        entries: list[dict[str, Any]] = []
        if isinstance(self._state.get("index_items"), dict):
            raw_list = self._state["index_items"].get(mid) or []
            for idx, it in enumerate(raw_list, 1):
                if not isinstance(it, dict):
                    continue
                kind = str(it.get("kind") or "knowledge").strip().lower()
                if kind not in ("knowledge", "technique", "memory"):
                    kind = "knowledge"
                title = str(it.get("title") or it.get("name") or "").strip()
                summary = str(it.get("summary") or "").strip()
                if not title and not summary:
                    continue
                entries.append({
                    "id": str(it.get("id") or f"{mid}-{kind[0].upper()}-{idx:02d}"),
                    "kind": kind,
                    "title": title or summary[:32],
                    "summary": summary or title,
                    "goal": str(it.get("goal") or "").strip(),
                    "pitfall": str(it.get("pitfall") or "").strip(),
                    "prerequisites": list(it.get("prerequisites") or []),
                    "builtin": bool(it.get("builtin", False)),
                })
        else:
            idx_obj = (self._state.get("indexes") or {}).get(mid) or {}
            raw_list = idx_obj.get("entries") if isinstance(idx_obj, dict) else []
            for idx, it in enumerate(raw_list or [], 1):
                if not isinstance(it, dict):
                    continue
                kind = str(it.get("kind") or "knowledge").strip().lower()
                if kind not in ("knowledge", "technique", "memory"):
                    kind = "knowledge"
                name = str(it.get("name") or it.get("title") or "").strip()
                if not name:
                    continue
                entries.append({
                    "id": str(it.get("id") or f"{mid}-{kind[0].upper()}-{idx:02d}"),
                    "kind": kind,
                    "title": name,
                    "summary": str(it.get("summary") or name).strip(),
                    "goal": str(it.get("goal") or "").strip(),
                    "pitfall": str(it.get("pitfall") or "").strip(),
                    "prerequisites": list(it.get("prerequisites") or []),
                    "builtin": bool(it.get("builtin", False)),
                })
            # 若模块自带必背清单且索引里尚未包含 memory 条目，则自动补入打包课时
            if mod.get("must_memorize") and not any(e["kind"] == "memory" for e in entries):
                for i, tip in enumerate(mod.get("must_memorize") or [], 1):
                    text = str(tip or "").strip()
                    if not text:
                        continue
                    entries.append({
                        "id": f"{mid}-M-{i:02d}",
                        "kind": "memory",
                        "title": f"必背要点 {i}",
                        "summary": text,
                        "goal": "",
                        "pitfall": "",
                        "prerequisites": [],
                        "builtin": True,
                    })
        if not any(e['kind'] != 'memory' for e in entries):
            catalog = (self._state.get('lesson_catalog') or {}).get(mid)
            if isinstance(catalog, list):
                extra = []
                for entry in catalog:
                    if not isinstance(entry, dict) or entry.get('kind') not in ('knowledge', 'technique'):
                        continue
                    if entry.get('id') and entry.get('title'):
                        row = {k: str(entry.get(k) or '') for k in
                               ('id', 'title', 'kind', 'goal', 'summary', 'pitfall')}
                        row['prerequisites'] = list(entry.get('prerequisites') or [])
                        extra.append(row)
                entries = extra + entries
        return entries

    def _compile_lessons_unlocked(self, module_id: str) -> list[dict[str, Any]]:
        """将模块的原始条目编译为连续微课列表（调用方需持锁）。"""
        mid = self.get_module(module_id)["id"]
        raw_entries = self._module_raw_entries(mid)
        mem_set = set(self._state.get("memorized_ids") or [])
        mod_prog = (self._state.get("lesson_progress") or {}).get(mid) or {}
        saved_map = mod_prog.get("lessons") if isinstance(mod_prog.get("lessons"), dict) else {}

        kt_items = [e for e in raw_entries if e["kind"] != "memory"]
        mem_items = [e for e in raw_entries if e["kind"] == "memory"]

        compiled: list[dict[str, Any]] = []
        for e in kt_items:
            lid = e["id"]
            st_row = saved_map.get(lid) or {}
            status = str(st_row.get("status") or "todo")
            if status not in LESSON_STATUS_RANK:
                status = "todo"
            default_goal = (
                "掌握核心概念边界、适用前提与直觉理解"
                if e["kind"] == "knowledge"
                else "识别题型触发信号、熟练拆解模型并规避易错点"
            )
            compiled.append({
                "id": lid,
                "module_id": mid,
                "kind": e["kind"],
                "title": e["title"],
                "goal": e["goal"] or default_goal,
                "summary": e["summary"],
                "pitfall": e["pitfall"],
                "prerequisites": list(e.get("prerequisites") or []),
                "memory_ids": [],
                "items": [],
                "source_item_ids": [lid],
                "status": status,
                "note": str(st_row.get("note") or ""),
                "completed_at": str(st_row.get("completed_at") or ""),
                "passed_by": str(st_row.get("passed_by") or ""),
                "review_count": int(st_row.get("review_count") or 0),
                "updated_at": str(st_row.get("updated_at") or ""),
            })

        chunks = _pack_memory_chunks(mem_items)
        total_chunks = len(chunks)
        for ci, chunk in enumerate(chunks, 1):
            lid = f"{mid}-MEM-L{ci:02d}"
            mids = [c["id"] for c in chunk]
            st_row = saved_map.get(lid)
            if isinstance(st_row, dict):
                status = str(st_row.get("status") or "todo")
                if status not in LESSON_STATUS_RANK:
                    status = "todo"
            else:
                # 兼容旧版：若该组必背条目已全部手动勾选，则自动视为已掌握
                status = "done" if (mids and all(x in mem_set for x in mids)) else "todo"
                st_row = {}
            chunk_title = "核心必背与防坑" if total_chunks == 1 else f"核心必背与防坑（{ci}/{total_chunks}）"
            sub_items = [
                {
                    "id": c["id"],
                    "title": c["title"],
                    "summary": c["summary"],
                    "pitfall": c["pitfall"],
                    "memorized": c["id"] in mem_set,
                }
                for c in chunk
            ]
            summary_lines = "\n".join(f"- {c['summary']}" for c in chunk)
            compiled.append({
                "id": lid,
                "module_id": mid,
                "kind": "memory",
                "title": chunk_title,
                "goal": f"准确复述并辨析本组 {len(chunk)} 条核心必背结论及常见避坑边界",
                "summary": summary_lines,
                "pitfall": chunk[0]["pitfall"] if chunk else "",
                "prerequisites": [],
                "memory_ids": mids,
                "items": sub_items,
                "source_item_ids": list(mids),
                "status": status,
                "note": str(st_row.get("note") or ""),
                "completed_at": str(st_row.get("completed_at") or ""),
                "passed_by": str(st_row.get("passed_by") or ""),
                "review_count": int(st_row.get("review_count") or 0),
                "updated_at": str(st_row.get("updated_at") or ""),
            })

        total = len(compiled)
        for idx, row in enumerate(compiled, 1):
            saved = saved_map.get(row["id"]) or {}
            row["mastery"] = normalize_mastery(saved.get("mastery"))
            row["has_active_legacy_check"] = bool((row.get("mastery") or {}).get("active"))
            row["studio"] = normalize_studio(saved.get("studio"))
            row["index"] = idx
            row["total"] = total
        return compiled

    def lesson_check(self, mid, lid, action, value, expected_rev, profile, image_data_url=''):
        act = str(action or '').strip().lower()
        if act == 'start':
            raise ValueError('旧版课时检验已停用，请使用沉浸式刷题。')
        with self._lock:
            if not mid or self.get_module(mid)['id'] != mid:
                raise ValueError('无效章节')
            lessons = self._compile_lessons_unlocked(mid)
            target = next((x for x in lessons if x['id'] == lid), None)
            if not target:
                raise ValueError('课时或训练已变化，请刷新后重试')
            if not bool((target.get('mastery') or {}).get('active')):
                raise ValueError('旧版课时检验已停用，请使用沉浸式刷题。')
        if act not in ('submit', 'hint', 'cancel'):
            raise ValueError('旧版课时检验已停用，请使用沉浸式刷题。')
        return self._lesson_update(mid, lid, 'mastery', expected_rev,
                                   lambda lesson: advance(lesson, self.subject_label, act, value, profile,
                                                          image_data_url=image_data_url))

    def lesson_studio(self, mid, lid, body, profile):
        def run(lesson):
            return update_studio(lesson, self.subject_label, self.course_id, body.get('section'),
                                 body.get('action'), body, profile)
        return self._lesson_update(mid, lid, 'studio', body.get('rev'), run)

    def _lesson_update(self, mid, lid, field, expected_rev, run):
        """模型请求不占存档锁，返回后复核课时内容与版本，拒绝过期提交。"""
        if not mid or self.get_module(mid)['id'] != mid:
            raise ValueError('无效章节')

        def current():
            lessons = self._compile_lessons_unlocked(mid)
            target = next((x for x in lessons if x['id'] == lid), None)
            if not target or revision(target[field]) != expected_rev:
                raise ValueError('课时或训练已变化，请刷新后重试')
            if field == 'studio':
                target['prep_options'] = prerequisites(target, lessons, self.get_module(mid), self.modules_tuple)
            return target

        with self._lock:
            lesson = current()
        result = run(lesson)
        with self._lock:
            fresh = current()
            if any(fresh[k] != lesson[k] for k in ('title', 'goal', 'summary')):
                raise ValueError('课时内容已变化，请重新出题')
            progress = self._state.setdefault('lesson_progress', {}).setdefault(mid, {'lessons': {}})
            rows = progress.setdefault('lessons', {})
            old = rows.get(lid)
            base_row = {
                "status": str(fresh.get("status") or "todo"),
                "note": str(fresh.get("note") or ""),
                "completed_at": str(fresh.get("completed_at") or ""),
                "passed_by": str(fresh.get("passed_by") or ""),
                "review_count": int(fresh.get("review_count") or 0),
                "updated_at": "",
            }
            rows[lid] = {**base_row, **(old or {}), field: result, "updated_at": _now_iso()}
            try:
                self._save()
            except Exception:
                if old is None:
                    del rows[lid]
                else:
                    rows[lid] = old
                raise
            return {field: result}

    def _course_track_unlocked(
        self,
        module_id: str | None = None,
        *,
        modules: tuple[dict[str, Any], ...] | list[dict[str, Any]] | None = None,
        competency_teaching_guidance: str = "",
    ) -> dict[str, Any]:
        """构建连续课程轨道快照（调用方需持锁；仅包含教学进度，不计算旧版课时掌握度）。"""
        mid = self.get_module(module_id or self._current_module_id())["id"]
        mod = self.get_module(mid)
        lessons = self._compile_lessons_unlocked(mid)
        for lesson in lessons:
            lesson['prep_options'] = prerequisites(lesson, lessons, mod, self.modules_tuple)
        total = len(lessons)
        completed = sum(1 for x in lessons if x["status"] == "done")
        in_progress = sum(1 for x in lessons if x["status"] == "in_progress")
        has_ai_lessons = any(x["kind"] != "memory" for x in lessons)

        mod_prog = (self._state.get("lesson_progress") or {}).get(mid) or {}
        saved_cur = str(mod_prog.get("current_lesson_id") or "")
        lesson_ids = {x["id"] for x in lessons}
        first_in_prog = next((x["id"] for x in lessons if x["status"] == "in_progress"), "")
        first_todo = next((x["id"] for x in lessons if x["status"] != "done"), "")
        next_lid = first_in_prog or first_todo or (lessons[-1]["id"] if lessons else "")
        cur_lid = saved_cur if (saved_cur in lesson_ids) else next_lid

        mods_iter = modules if modules is not None else self.modules_tuple
        modules_progress = {}
        for m in mods_iter:
            m_id = m["id"]
            ml = lessons if m_id == mid else self._compile_lessons_unlocked(m_id)
            modules_progress[m_id] = {
                "name": m.get('name', m_id),
                "done": sum(1 for x in ml if x["status"] == "done"),
                "in_progress": sum(1 for x in ml if x["status"] == "in_progress"),
                "total": len(ml),
            }

        return {
            "module_id": mid,
            "module_name": str(mod.get("name") or mid),
            "lessons": lessons,
            "total": total,
            "completed": completed,
            "in_progress": in_progress,
            "current_lesson_id": cur_lid,
            "next_lesson_id": next_lid,
            "all_done": bool(total > 0 and completed == total),
            "has_ai_lessons": has_ai_lessons,
            "modules_progress": modules_progress,
            "competency_teaching_guidance": str(competency_teaching_guidance or ""),
        }

    def course_track_snapshot(
        self,
        module_id: str | None = None,
        *,
        modules: tuple[dict[str, Any], ...] | list[dict[str, Any]] | None = None,
        competency_teaching_guidance: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            return self._course_track_unlocked(
                module_id,
                modules=modules,
                competency_teaching_guidance=competency_teaching_guidance,
            )

    def attach_exercise_competency_meta(
        self,
        module_id: str,
        exercise_id: str,
        meta: dict[str, Any],
    ) -> dict[str, Any] | None:
        """将出题前确定的素养考核规划/会话元数据持久化到已保存题目（兼容单题与列表学科）。"""
        eid = str(exercise_id or "").strip()
        if not eid or not isinstance(meta, dict) or not meta:
            return None
        mid = self.get_module(module_id)["id"]
        allowed_keys = ("assessment_plan", "part_count", "training_session_id", "effective_mode", "competency_evidence")
        patch = {k: copy.deepcopy(v) for k, v in meta.items() if k in allowed_keys and v is not None}
        if not patch:
            return None
        with self._lock:
            ex_slot = (self._state.get("exercises") or {}).get(mid)
            target = None
            if isinstance(ex_slot, dict) and str(ex_slot.get("id") or "") == eid:
                target = ex_slot
            elif isinstance(ex_slot, list):
                target = next((e for e in ex_slot if isinstance(e, dict) and str(e.get("id") or "") == eid), None)
            if target is None:
                q_list = (self._state.get("exercise_queue") or {}).get(mid) or []
                target = next((e for e in q_list if isinstance(e, dict) and str(e.get("id") or "") == eid), None)
            if target is None:
                return None
            target.update(patch)
            self._save()
            return copy.deepcopy(target)

    def completed_lesson_item_ids(self, module_id: str) -> set[str]:
        """返回该模块已学完课时对应的原始条目 ID 集合，用于基础模式优先定向巩固。"""
        with self._lock:
            lessons = self._compile_lessons_unlocked(module_id)
            out: set[str] = set()
            for lsn in lessons:
                if lsn["status"] == "done":
                    for sid in lsn.get("source_item_ids") or []:
                        if sid:
                            out.add(str(sid))
            return out

    def start_lesson(self, module_id: str, lesson_id: str) -> dict[str, Any]:
        """进入指定课时学习：记录断点，未学课时标记为学习中，已完成课时累加复习次数。"""
        mid = self.get_module(module_id)["id"]
        lid = str(lesson_id or "").strip()
        if not lid:
            raise ValueError("lesson_id 不能为空")
        with self._lock:
            lessons = self._compile_lessons_unlocked(mid)
            target = next((x for x in lessons if x["id"] == lid), None)
            if target is None:
                raise ValueError(f"未找到课时：{lid}")
            lp = self._state.setdefault("lesson_progress", {})
            mp = lp.setdefault(mid, {"current_lesson_id": lid, "lessons": {}})
            mp["current_lesson_id"] = lid
            row = mp.setdefault("lessons", {}).setdefault(lid, {
                "status": target["status"],
                "note": target["note"],
                "completed_at": target["completed_at"],
                "passed_by": target["passed_by"],
                "review_count": target["review_count"],
                "updated_at": "",
            })
            if row["status"] == "done":
                row["review_count"] = int(row.get("review_count") or 0) + 1
            else:
                row["status"] = "in_progress"
            row["updated_at"] = _now_iso()
            self._save()
            track = self._course_track_unlocked(mid)
            cur = next((x for x in track["lessons"] if x["id"] == lid), None)
            return {"lesson": cur, "course_track": track}

    def complete_lesson(
        self,
        module_id: str,
        lesson_id: str,
        *,
        passed_by: str = "manual",
        note: str = "",
    ) -> dict[str, Any]:
        """标记课时完成（支持教师 [LESSON_PASS] 或手动兜底），同步必背条目并推进断点到下一节。"""
        mid = self.get_module(module_id)["id"]
        lid = str(lesson_id or "").strip()
        if not lid:
            raise ValueError("lesson_id 不能为空")
        now_s = _now_iso()
        with self._lock:
            lessons = self._compile_lessons_unlocked(mid)
            idx_pos = next((i for i, x in enumerate(lessons) if x["id"] == lid), -1)
            if idx_pos < 0:
                raise ValueError(f"未找到课时：{lid}")
            target = lessons[idx_pos]
            lp = self._state.setdefault("lesson_progress", {})
            mp = lp.setdefault(mid, {"current_lesson_id": lid, "lessons": {}})
            row = mp.setdefault("lessons", {}).setdefault(lid, {
                "status": "done",
                "note": "",
                "completed_at": "",
                "passed_by": "",
                "review_count": 0,
                "updated_at": "",
            })
            row["status"] = "done"
            row["passed_by"] = "teacher" if passed_by == "teacher" else "manual"
            if not row.get("completed_at"):
                row["completed_at"] = now_s
            clean_note = str(note or "").strip()[:2000]
            if clean_note:
                row["note"] = clean_note
                stamp(row, "note_rev")
            row["updated_at"] = now_s

            # 必背课时完成后，自动同步勾选该组必背条目
            mids = target.get("memory_ids") or []
            if mids:
                mem = list(self._state.get("memorized_ids") or [])
                for m_id in mids:
                    if m_id not in mem:
                        mem.append(m_id)
                self._state["memorized_ids"] = mem

            # 推进断点到下一个未完成课时（优先往后找，再回绕检查）
            after_lessons = self._compile_lessons_unlocked(mid)
            nxt = next((x for x in after_lessons[idx_pos + 1:] if x["status"] != "done"), None)
            if nxt is None:
                nxt = next((x for x in after_lessons if x["status"] != "done"), None)
            mp["current_lesson_id"] = nxt["id"] if nxt else lid
            self._save()
            track = self._course_track_unlocked(mid)
            cur = next((x for x in track["lessons"] if x["id"] == lid), None)
            return {
                "lesson": cur,
                "next_lesson": copy.deepcopy(nxt) if nxt else None,
                "all_done": track["all_done"],
                "course_track": track,
            }

    def reset_lesson(self, module_id: str, lesson_id: str) -> dict[str, Any]:
        """将指定课时重置为未开始（保留已有笔记便于回看）。"""
        mid = self.get_module(module_id)["id"]
        lid = str(lesson_id or "").strip()
        if not lid:
            raise ValueError("lesson_id 不能为空")
        with self._lock:
            lessons = self._compile_lessons_unlocked(mid)
            target = next((x for x in lessons if x["id"] == lid), None)
            if target is None:
                raise ValueError(f"未找到课时：{lid}")
            lp = self._state.setdefault("lesson_progress", {})
            mp = lp.setdefault(mid, {"current_lesson_id": lid, "lessons": {}})
            row = mp.setdefault("lessons", {}).setdefault(lid, {
                "status": "todo",
                "note": target["note"],
                "completed_at": "",
                "passed_by": "",
                "review_count": target["review_count"],
                "updated_at": "",
            })
            row["status"] = "todo"
            stamp(row, "reset_rev")
            row["completed_at"] = ""
            row["passed_by"] = ""
            row["updated_at"] = _now_iso()
            mp["current_lesson_id"] = lid
            self._save()
            return {"course_track": self._course_track_unlocked(mid)}

    def save_lesson_note(self, module_id: str, lesson_id: str, note: str) -> dict[str, Any]:
        """保存或更新指定课时的浓缩板书笔记。"""
        mid = self.get_module(module_id)["id"]
        lid = str(lesson_id or "").strip()
        if not lid:
            raise ValueError("lesson_id 不能为空")
        clean_note = str(note or "").strip()[:2000]
        with self._lock:
            lessons = self._compile_lessons_unlocked(mid)
            target = next((x for x in lessons if x["id"] == lid), None)
            if target is None:
                raise ValueError(f"未找到课时：{lid}")
            lp = self._state.setdefault("lesson_progress", {})
            mp = lp.setdefault(mid, {"current_lesson_id": lid, "lessons": {}})
            row = mp.setdefault("lessons", {}).setdefault(lid, {
                "status": target["status"],
                "note": "",
                "completed_at": target["completed_at"],
                "passed_by": target["passed_by"],
                "review_count": target["review_count"],
                "updated_at": "",
            })
            row["note"] = clean_note
            stamp(row, "note_rev")
            row["updated_at"] = _now_iso()
            self._save()
            track = self._course_track_unlocked(mid)
            cur = next((x for x in track["lessons"] if x["id"] == lid), None)
            return {"lesson": cur, "course_track": track}

    def record_lesson_wrong(
        self,
        module_id: str,
        lesson_id: str,
        *,
        title: str = "",
        detail: str = "",
    ) -> dict[str, Any]:
        """将当堂微检验踩坑记录写入本学科 SRS 错题本，安排次日复刷。"""
        mid = self.get_module(module_id)["id"]
        lid = str(lesson_id or "").strip()
        with self._lock:
            lessons = self._compile_lessons_unlocked(mid)
            target = next((x for x in lessons if x["id"] == lid), None)
            lesson_title = str(title or (target or {}).get("title") or lid or mid).strip()
            stem = f"【当堂微检验复盘】{lesson_title}" + (f"\n{detail.strip()}" if str(detail or "").strip() else "")
            ex_stub = {
                "id": f"lsn_wrong_{mid}_{lid or 'x'}",
                "question_type": "open_ended",
                "stem": stem[:3000],
                "solution": str((target or {}).get("note") or (target or {}).get("summary") or "")[:3000],
                "expected_answer": str((target or {}).get("goal") or "")[:500],
            }
            self._record_wrong_book(mid, ex_stub, False, feedback=str(detail or "").strip()[:2000])
            self._save()
            return {"id": ex_stub["id"], "module_id": mid}

    def learner_summary_text(self) -> str:
        """为授课教师与伴侣提供该高考学科的实时学习画像摘要。"""
        with self._lock:
            mid = self._current_module_id()
            mod = self.get_module(mid)
            d, n = module_targets(self._state, mid)
            hist = list(self._state.get("history") or [])
            valid_hist = [h for h in hist if isinstance(h, dict) and not h.get("disputed")]
            total = len(valid_hist)
            correct = sum(1 for h in valid_hist if h.get("is_correct"))
            mod_hist = [h for h in valid_hist if h.get("module_id") == mid]
            mod_ok = sum(1 for h in mod_hist if h.get("is_correct"))
            mem_cnt = len(self._state.get("memorized_ids") or [])
            due_wrong = [
                w for w in (self._state.get("wrong_book") or [])
                if isinstance(w, dict) and not w.get("mastered") and str(w.get("next_review_day") or "") <= _today_str()
            ]
            track = self._course_track_unlocked(mid)
            lines = [
                f"当前模块：{mid}《{mod.get('name', mid)}》（难度目标 {d} / 创新度 {n}{'，基础扫盲模式' if self._state.get('basic_mode') else ''}）",
                f"累计做题：{total} 题（正确 {correct}，正确率 {round(correct * 100 / total)}%）" if total else "累计做题：0 题（刚开始练习）",
            ]
            if track["total"]:
                cur_l = next((x for x in track["lessons"] if x["id"] == track["current_lesson_id"]), None)
                cur_part = f"，当前停在第 {cur_l['index']} 节《{cur_l['title']}》" if cur_l else ""
                lines.append(f"连续课程进度：本模块已完成 {track['completed']}/{track['total']} 节{cur_part}")
            if mod_hist:
                lines.append(f"本模块已练：{len(mod_hist)} 题（正确 {mod_ok}）")
            if mem_cnt:
                lines.append(f"已标记掌握必背/结论条目：{mem_cnt} 条")
            if due_wrong:
                stems = "；".join(question_text(w)[:40] for w in due_wrong[:2])
                lines.append(f"到期错题待复刷：{len(due_wrong)} 道（如：{stems}）")
            return "\n".join(lines)

    def learner_generation_context(
        self,
        module_id: str,
        *,
        max_wrong: int = 3,
        max_unmemorized: int = 3,
    ) -> str:
        """汇总本模块历史表现、待复刷错题真实错因与未掌握必背项，供出题模型个性化定向出题。"""
        mid = self.get_module(module_id)["id"]
        today = _today_str()
        with self._lock:
            basic_mode = bool(self._state.get("basic_mode", False))
            hist = [
                h for h in (self._state.get("history") or [])
                if isinstance(h, dict) and not h.get("disputed") and h.get("module_id") == mid
            ]
            wrong_items = [
                w for w in (self._state.get("wrong_book") or [])
                if isinstance(w, dict) and not w.get("mastered") and w.get("module_id") == mid
            ]
            wrong_items.sort(
                key=lambda x: (
                    0 if str(x.get("next_review_day") or "") <= today else 1,
                    -int(x.get("wrong_count") or 1),
                    str(x.get("next_review_day") or ""),
                )
            )
            mem_set = set(str(x) for x in (self._state.get("memorized_ids") or []) if x)
            mem_entries = [e for e in self._module_raw_entries(mid) if e.get("kind") == "memory"]

        lines: list[str] = []
        if hist:
            ok_cnt = sum(1 for h in hist if h.get("is_correct"))
            recent_marks = "".join("✓" if h.get("is_correct") else "✗" for h in hist[-6:])
            lines.append(f"- 本模块近期战绩：已练 {len(hist)} 题，正确 {ok_cnt}（{round(ok_cnt * 100 / len(hist))}%），近 {min(6, len(hist))} 题：{recent_marks}")
        if wrong_items:
            lines.append("- 本模块待复刷/高频错题（请优先围绕下列真实错因变换情境出新题，严禁照抄原题干）：")
            for w in wrong_items[: max(1, int(max_wrong))]:
                cnt = max(1, int(w.get("wrong_count") or 1))
                due_tag = "到期" if str(w.get("next_review_day") or "") <= today else "未掌握"
                err_txt = _clean_prompt_snippet(w.get("first_error_summary") or w.get("feedback") or "", 90)
                tags = [str(t).strip() for t in (w.get("sub_tags") or []) if str(t or "").strip()][:3]
                stem_snip = _clean_prompt_snippet(w.get("stem") or "", 42)
                detail_parts = [f"{due_tag}·错{cnt}次"]
                if tags:
                    detail_parts.append("标签：" + "/".join(tags))
                if err_txt:
                    detail_parts.append(f"错因：{err_txt}")
                if stem_snip:
                    detail_parts.append(f"原题简述：{stem_snip}")
                lines.append("  * " + "；".join(detail_parts))
        if not basic_mode and mem_entries:
            done_cnt = sum(1 for e in mem_entries if e.get("id") in mem_set)
            todo_mem = [e for e in mem_entries if e.get("id") not in mem_set]
            if todo_mem:
                sample = "；".join(
                    _clean_prompt_snippet(e.get("summary") or e.get("title") or "", 64)
                    for e in todo_mem[: max(1, int(max_unmemorized))]
                )
                lines.append(
                    f"- 本模块必背/核心结论掌握：{done_cnt}/{len(mem_entries)} 条；"
                    f"尚未标记掌握（契合当前难度时优先融入考查）：{sample}"
                )
            elif done_cnt:
                lines.append(f"- 本模块必背/核心结论掌握：{done_cnt}/{len(mem_entries)} 条（已全部标记掌握，避免重复出纯记忆送分题）")
        if not lines:
            return ""
        return "【学习者本模块真实数据（仅供选题与变式避坑，严禁将原话或原题照抄入题干）】\n" + "\n".join(lines)

    def _compose_generation_learner_context(
        self,
        module_id: str,
        external_context: str = "",
        *,
        ai_store: Any = None,
    ) -> str:
        """合并本地做题/错题/必背数据与外部注入的私教记忆及素养证据，返回可直接拼接的提示词段。"""
        parts: list[str] = []
        local_ctx = self.learner_generation_context(module_id)
        if local_ctx:
            parts.append(local_ctx)
        ext = str(external_context or "").strip()
        if not ext and ai_store is not None and hasattr(ai_store, "learner_memory_snapshot"):
            try:
                from .course_ai import format_ai_learner_memory_context
                ext = format_ai_learner_memory_context(ai_store.learner_memory_snapshot(self.course_id))
            except Exception:
                ext = ""
        if ext:
            parts.append(ext)
        return ("\n\n" + "\n\n".join(parts)) if parts else ""

    def _run_dispute_arbitration(
        self,
        ex_copy: dict[str, Any],
        *,
        reason: str = "",
        arbiter_profile: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str, str]:
        """执行异议仲裁并返回 (arb_res, arbiter_status, arbiter_error)。"""
        if not arbiter_profile:
            return None, "skipped", ""
        try:
            from .vision_pipeline import arbitrate_dispute
            proto = str(arbiter_profile.get("protocol") or "openai").strip().lower() or "openai"
            arb_model = str(arbiter_profile.get("model") or "")
            imgs, img_metas = self._load_exercise_question_images(ex_copy, protocol=proto, model=arb_model)
            media_store = getattr(self, "_media_store", None)
            if media_store is not None and ex_copy.get("user_image_refs"):
                ref_list = [r for r in ex_copy["user_image_refs"] if isinstance(r, dict) and r.get("sha256")]
                for idx, r in enumerate(ref_list):
                    sha = str(r["sha256"]).strip().lower()
                    u = ""
                    if hasattr(media_store, "get_grade_bytes"):
                        try:
                            import base64
                            raw_b, mime, _ = media_store.get_grade_bytes(
                                sha, protocol=proto, image_count=max(1, len(ref_list)),
                            )
                            if raw_b:
                                u = f"data:{mime or 'image/jpeg'};base64,{base64.b64encode(raw_b).decode('ascii')}"
                        except Exception:
                            u = ""
                    if not u:
                        u = media_store.to_data_url(sha, kind="orig")
                    if u:
                        imgs.append(u)
                        img_metas.append({
                            "role": str(r.get("role") or "answer"),
                            "page": idx + 1,
                            "note": str(r.get("note") or ""),
                        })
            arb_res = arbitrate_dispute(
                subject_id=self.course_id,
                exercise=ex_copy,
                arbiter_profile=arbiter_profile,
                dispute_reason=reason,
                images=imgs,
                image_metas=img_metas or None,
            )
        except Exception as exc:
            return None, "failed", str(exc).strip()[:300] or "仲裁调用异常"
        if isinstance(arb_res, dict) and arb_res.get("ok"):
            return arb_res, "ok", ""
        err = str((arb_res or {}).get("error") or "仲裁返回无效结果").strip()[:300]
        return (arb_res if isinstance(arb_res, dict) else None), "failed", err

    def _apply_dispute_outcome_unlocked(
        self,
        mid: str,
        ex: dict[str, Any],
        *,
        reason: str,
        arb_res: dict[str, Any] | None,
        arbiter_status: str,
        arbiter_error: str,
    ) -> dict[str, Any]:
        """按仲裁结论决定是否标记异议并移出错题本（拒绝时保留原错题，失败时不吞错）。"""
        ex["arbiter_status"] = arbiter_status
        if arbiter_error:
            ex["arbiter_error"] = arbiter_error
        else:
            ex.pop("arbiter_error", None)

        verdict = str((arb_res or {}).get("verdict") or "").strip().upper()
        attr = str((arb_res or {}).get("error_attribution") or "").strip().lower()

        should_accept_dispute = False
        if arbiter_status == "skipped":
            should_accept_dispute = True
        elif arbiter_status == "ok":
            ex["error_attribution"] = attr
            ex["arbitration_feedback"] = str((arb_res or {}).get("feedback") or "")[:1500]
            ex["arbitrated"] = True
            # 明确判定学生自身错误或维持 NEEDS_WORK 时，不撤销错题与原判
            if verdict == "NEEDS_WORK" or attr == "student_error":
                should_accept_dispute = False
            elif verdict in ("PASS", "QUESTION_INVALID") or attr in ("ocr_mistake", "question_invalid", "question_defect"):
                should_accept_dispute = True
            else:
                should_accept_dispute = False

        if reason:
            ex["dispute_reason"] = str(reason)[:500]

        self._state.setdefault("disputes", []).append({
            "module_id": mid,
            "exercise_id": ex.get("id", ""),
            "reason": str(reason)[:300],
            "error_attribution": str((arb_res or {}).get("error_attribution") or ""),
            "arbiter_status": arbiter_status,
            "arbiter_error": arbiter_error,
            "accepted": should_accept_dispute,
            "ts": _now_iso(),
        })
        self._state["disputes"] = self._state["disputes"][-100:]

        if should_accept_dispute:
            ex["disputed"] = True
            for h in self._state.get("history") or []:
                if h.get("id") == ex.get("id"):
                    h["disputed"] = True
            ex_id = str(ex.get("id") or "")
            if ex_id:
                stamp(self._state.setdefault("wrong_resets", {}), ex_id)
                self._state["wrong_book"] = [
                    w for w in (self._state.get("wrong_book") or [])
                    if str((w or {}).get("id") or (w or {}).get("exercise_id") or "") != ex_id
                ]
        else:
            ex["disputed"] = bool(ex.get("disputed"))
        self._save()
        out = copy.deepcopy(ex)
        out["arbiter_status"] = arbiter_status
        out["arbiter_error"] = arbiter_error
        out["dispute_accepted"] = should_accept_dispute
        return out


class GaokaoListSubjectStore(GaokaoSubjectStore):
    """列表式练习的高考学科基类（化学 / 生物 / 高考英语）。"""

    memory_id_prefix: str = "gmem"
    memory_title_prefix: str = "必背条目"
    memory_pitfall: str = ""
    not_found_label: str = "题目"

    def _default_state(self) -> dict[str, Any]:
        return {
            "active_module_id": self.default_module_id,
            "difficulty_target": 25,
            "novelty_target": 20,
            "module_targets": {},
            "basic_mode": False,
            "basic_coverage": {},
            "index_items": {},
            "memorized_ids": [],
            "lesson_progress": {},
            "exercises": {},
            "history": [],
            "wrong_book": [],
            "disputes": [],
        }

    def _normalize_state(self, raw: dict[str, Any]) -> dict[str, Any]:
        base = self._default_state()
        if isinstance(raw, dict):
            base.update(copy.deepcopy(raw))
            if not isinstance(base.get("history"), list):
                base["history"] = []
            else:
                base["history"] = base["history"][-200:]
            if not isinstance(base.get("wrong_book"), list):
                base["wrong_book"] = []
            else:
                base["wrong_book"] = base["wrong_book"][-MAX_WRONG_BOOK:]
                for item in base["wrong_book"]:
                    if isinstance(item, dict):
                        eid = str(item.get("id") or item.get("exercise_id") or "").strip()
                        if eid:
                            item["id"] = eid
                            item["exercise_id"] = eid
            if not isinstance(base.get("disputes"), list):
                base["disputes"] = []
            else:
                base["disputes"] = base["disputes"][-100:]
            restore_practice_state(base, raw)
            self._normalize_lesson_progress(base, raw)
        self._ensure_builtin_memory_cards(base)
        return base

    def _ensure_builtin_memory_cards(self, state: dict[str, Any]) -> None:
        idx_map = state.setdefault("index_items", {})
        for mod in self.modules_tuple:
            mid = mod["id"]
            items = idx_map.setdefault(mid, [])
            by_id = {it.get("id"): it for it in items if isinstance(it, dict) and it.get("id")}
            by_title = {it.get("title"): it for it in items if isinstance(it, dict) and it.get("title")}
            for i, tip in enumerate(mod.get("must_memorize") or [], 1):
                cid = f"{self.memory_id_prefix}_{mid}_{i}"
                title = f"{self.memory_title_prefix} {i}"
                existing = by_id.get(cid) or by_title.get(title)
                if existing is not None:
                    if existing.get("builtin"):
                        existing["summary"] = tip
                        if self.memory_pitfall:
                            existing["pitfall"] = self.memory_pitfall
                else:
                    items.append({
                        "id": cid,
                        "kind": "memory",
                        "title": title,
                        "summary": tip,
                        "pitfall": self.memory_pitfall,
                        "builtin": True,
                    })

    def set_active_module(self, module_id: str) -> dict[str, Any]:
        mid = str(module_id or "").strip().upper()
        mod = self._module_map().get(mid)
        if mod is None:
            raise ValueError(f"无效的高考模块编号：{mid or '(空)'}")
        with self._lock:
            from .course_sync import touch_setting_mt
            self._state["active_module_id"] = mid
            touch_setting_mt(self._state, "selected_module")
            self._save()
            return dict(mod)

    def set_module(self, module_id: str) -> dict[str, Any]:
        """兼容统一 set_module 调用约定。"""
        self.set_active_module(module_id)
        return self.snapshot()

    def toggle_memorized(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            iid = str(item_id or "").strip()
            mem = list(self._state.get("memorized_ids") or [])
            if iid in mem:
                mem.remove(iid)
                memorized = False
            elif iid:
                if not self.is_memory_item(iid):
                    raise ValueError(f"无效的必背条目编号：{iid}")
                mem.append(iid)
                memorized = True
            else:
                raise ValueError("item_id 不能为空")
            self._state["memorized_ids"] = mem
            self._save()
            return {"item_id": iid, "memorized": memorized}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            active_id = self._state.get("active_module_id") or self.default_module_id
            mem_set = set(self._state.get("memorized_ids") or [])
            hist = list(self._state.get("history") or [])
            modules = []
            for m in self.modules_tuple:
                mid = m["id"]
                items = list((self._state.get("index_items") or {}).get(mid) or [])
                exs = list((self._state.get("exercises") or {}).get(mid) or [])
                mem_total = sum(1 for it in items if it.get("kind") == "memory")
                mem_done = sum(1 for it in items if it.get("kind") == "memory" and it.get("id") in mem_set)
                modules.append({
                    **m,
                    "index_count": len(items),
                    "exercise_count": len(exs),
                    "done_count": sum(1 for e in exs if not e.get("disputed") and (e.get("teacher_confirmed") or e.get("status") == "passed")),
                    "memory_total": mem_total,
                    "memory_done": mem_done,
                })
            cur_d, cur_n = module_targets(self._state, active_id)
            cur_exs = list((self._state.get("exercises") or {}).get(active_id) or [])
            valid_hist = [h for h in hist if isinstance(h, dict) and not h.get("disputed")]
            total = len(valid_hist)
            correct = sum(1 for h in valid_hist if h.get("is_correct"))
            today = _today_str()
            wbook = [w for w in (self._state.get("wrong_book") or []) if isinstance(w, dict) and not w.get("mastered")]
            due_cnt = sum(1 for w in wbook if str(w.get("next_review_day") or "") <= today)
            return {
                "active_module_id": active_id,
                "selected_module": active_id,
                "active_module": self.get_module(active_id),
                "difficulty_target": cur_d,
                "novelty_target": cur_n,
                "module_targets": copy.deepcopy(self._state.get("module_targets") or {}),
                "basic_mode": bool(self._state.get("basic_mode", False)),
                "basic_coverage": dict(self._state.get("basic_coverage") or {}),
                "modules": modules,
                "index_items": copy.deepcopy((self._state.get("index_items") or {}).get(active_id) or []),
                "memorized_ids": list(mem_set),
                "course_track": self._course_track_unlocked(active_id),
                "exercises": copy.deepcopy(cur_exs),
                "current_exercise": copy.deepcopy(cur_exs[0]) if cur_exs else None,
                "exercise_queue": copy.deepcopy(self._pending_queue(active_id)),
                "disputes": copy.deepcopy((self._state.get("disputes") or [])[-20:]),
                "stats": {
                    "total": total,
                    "correct": correct,
                    "accuracy": round(correct * 100 / total, 1) if total else 0.0,
                    "wrong_book_count": len(wbook),
                    "wrong_book_due": due_cnt,
                },
                "wrong_book": copy.deepcopy(wbook[-20:]),
            }

    def next_exercise(self, module_id: str) -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            nxt = self._pop_pending(mid)
            if not nxt:
                return None
            exs = self._state.setdefault("exercises", {}).setdefault(mid, [])
            exs.insert(0, nxt)
            self._state["exercises"][mid] = exs[:30]
            self._save()
            return copy.deepcopy(nxt)

    def confirm_exercise(self, module_id: str, exercise_id: str = "") -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = (self._state.get("exercises") or {}).get(mid) or []
            if not exs or not isinstance(exs[0], dict):
                return None
            ex = next((e for e in exs if e.get("id") == exercise_id), None) if exercise_id else exs[0]
            if not ex:
                return None
            record_practice_result(self._state, mid, ex, True)
            self._record_wrong_book(mid, ex, True)
            ex["teacher_confirmed"] = True
            self._save()
            return copy.deepcopy(ex)

    def dispute_exercise(self, module_id: str, exercise_id: str = "", *, reason: str = "", arbiter_profile: dict[str, Any] | None = None) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            exs = (self._state.get("exercises") or {}).get(mid) or []
            if not exs:
                raise ValueError(f"当前模块暂无可标记异议的{self.not_found_label}。")
            ex = next((row for row in exs if row.get("id") == exercise_id), None) if exercise_id else exs[0]
            if ex is None:
                raise ValueError("当前题目已切换，请重新进入刷题。")
            ex_copy = copy.deepcopy(ex)
        arb_res, arb_status, arb_error = self._run_dispute_arbitration(
            ex_copy, reason=reason, arbiter_profile=arbiter_profile,
        )
        with self._lock:
            exs = (self._state.get("exercises") or {}).get(mid) or []
            ex = next((row for row in exs if row.get("id") == ex_copy.get("id")), None)
            if ex is None:
                raise ValueError("当前题目已切换，请重新进入刷题。")
            return self._apply_dispute_outcome_unlocked(
                mid, ex, reason=reason, arb_res=arb_res, arbiter_status=arb_status, arbiter_error=arb_error,
            )


class GaokaoSingleSubjectStore(GaokaoSubjectStore):
    """单题槽位式高考学科基类（高考数学 / 高考物理 / 高考语文）。"""

    def _normalize_wrong_book(self, st: dict[str, Any], raw: dict[str, Any]) -> None:
        if isinstance(raw.get("wrong_resets"), dict):
            st["wrong_resets"] = dict(raw["wrong_resets"])
        wb = raw.get("wrong_book") if isinstance(raw, dict) else None
        st["wrong_book"] = copy.deepcopy(wb[-MAX_WRONG_BOOK:]) if isinstance(wb, list) else []
        for item in st["wrong_book"]:
            if not isinstance(item, dict):
                continue
            eid = str(item.get("id") or item.get("exercise_id") or "").strip()
            if eid:
                item["id"] = eid
                item["exercise_id"] = eid

    def _wrong_book_stats(self) -> tuple[int, int, list[dict[str, Any]]]:
        today = _today_str()
        wbook = [w for w in (self._state.get("wrong_book") or []) if isinstance(w, dict) and not w.get("mastered")]
        due_cnt = sum(1 for w in wbook if str(w.get("next_review_day") or "") <= today)
        return len(wbook), due_cnt, copy.deepcopy(wbook[-20:])

    def next_exercise(self, module_id: str) -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            nxt = self._pop_pending(mid)
            if not nxt:
                return None
            self._state["exercises"][mid] = nxt
            self._save()
            return copy.deepcopy(nxt)

    def confirm_exercise(self, module_id: str, exercise_id: str = "") -> dict[str, Any] | None:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex or (exercise_id and ex.get("id") != exercise_id):
                return None
            record_practice_result(self._state, mid, ex, True)
            self._record_wrong_book(mid, ex, True)
            ex["teacher_confirmed"] = True
            self._save()
            return copy.deepcopy(ex)

    def dispute_exercise(self, module_id: str, exercise_id: str = "", *, reason: str = "", arbiter_profile: dict[str, Any] | None = None) -> dict[str, Any]:
        mid = self.get_module(module_id)["id"]
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("没有可标记异议的题目。")
            if exercise_id and ex.get("id") != exercise_id:
                raise ValueError("当前题目已切换，请重新进入刷题。")
            ex_copy = copy.deepcopy(ex)
        arb_res, arb_status, arb_error = self._run_dispute_arbitration(
            ex_copy, reason=reason, arbiter_profile=arbiter_profile,
        )
        with self._lock:
            ex = self._state["exercises"].get(mid)
            if not ex:
                raise ValueError("没有可标记异议的题目。")
            if ex.get("id") != ex_copy.get("id"):
                raise ValueError("当前题目已切换，请重新进入刷题。")
            return self._apply_dispute_outcome_unlocked(
                mid, ex, reason=reason, arb_res=arb_res, arbiter_status=arb_status, arbiter_error=arb_error,
            )
