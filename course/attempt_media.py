# -*- coding: utf-8 -*-
"""课程答题图片的内容寻址存储与独立加密信封 (OITM1)。

目录布局：
    <data_dir>/course/attempt_images/
        orig/<hh>/<sha256>.<ext>     原图（加密版为 OITM1 信封）
        thumb/<hh>/<sha256>.jpg      缩略图（加密版为 OITM1 信封）
        cache/<tier>/<hh>/<sha256>.* 按协议/档位缓存的阅卷图
        index.json                   元数据与标注索引

安全约定：
- 仅在 securefile.enabled() 且拿得到 master key 时启用 OITM1 加密信封。
- 单张图片解密/校验失败仅抛出 MediaCorruptError 并在索引里标记 corrupt=True，
  绝不调用 securefile._tamper / continuity.py，避免单图损坏触发全局清库。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time

import securefile
from . import image_pipeline

MAGIC = b"OITM1"
_NONCE_LEN = 16
_MAC_LEN = 32
_MEDIA_KEY_LABEL = b"oit-media-v1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DATA_URL_RE = re.compile(r"^data:([^;,]+)?(;base64)?,(.*)$", re.S | re.I)


class MediaCorruptError(ValueError):
    """单张图片校验失败、截断或损坏；严禁触发全局数据重置。"""


class MediaKeyUnavailableError(RuntimeError):
    """securefile 已启用但主密钥暂不可用；严禁按明文或空索引静默降级。"""


def _derive_media_keys() -> tuple[bytes, bytes] | None:
    """当 securefile 已启用且主密钥可用时，派生图片专用的加密与 MAC 子密钥。"""
    if not securefile.enabled():
        return None
    sf_lock = getattr(securefile, "_lock", None)
    if sf_lock is not None:
        with sf_lock:
            master = getattr(securefile, "_key", None)
    else:
        master = getattr(securefile, "_key", None)
    if not master or not isinstance(master, (bytes, bytearray)):
        raise MediaKeyUnavailableError("加密模式已启用，但主密钥暂不可用")
    media_root = hmac.new(bytes(master), _MEDIA_KEY_LABEL, hashlib.sha256).digest()
    ke = hmac.new(media_root, b"enc", hashlib.sha256).digest()
    km = hmac.new(media_root, b"mac", hashlib.sha256).digest()
    return ke, km


def _safe_is_encrypted() -> bool:
    try:
        return _derive_media_keys() is not None
    except MediaKeyUnavailableError:
        return bool(securefile.enabled())


def _xor_bytes(data: bytes, keystream: bytes) -> bytes:
    if not data:
        return b""
    # 按 64KB 分块异或，避免整图转为超大 Python int 造成 4–5x 内存峰值
    chunk = 65536
    n = len(data)
    out = bytearray(n)
    for off in range(0, n, chunk):
        end = min(off + chunk, n)
        db = data[off:end]
        kb = keystream[off:end]
        out[off:end] = (
            int.from_bytes(db, "big") ^ int.from_bytes(kb, "big")
        ).to_bytes(end - off, "big")
    return bytes(out)


def seal_media(plain: bytes) -> bytes:
    """若主密钥可用则封装为 OITM1 二进制加密信封；开发版直接返回明文。"""
    keys = _derive_media_keys()
    if keys is None:
        return plain
    ke, km = keys
    nonce = secrets.token_bytes(_NONCE_LEN)
    ct = _xor_bytes(plain, hashlib.shake_256(ke + nonce).digest(len(plain)))
    head = MAGIC + nonce
    mac = hmac.new(km, head + ct, hashlib.sha256).digest()
    return head + ct + mac


def unseal_media(raw: bytes) -> bytes:
    """解封 OITM1 信封；校验失败或截断抛 MediaCorruptError。"""
    if not raw:
        raise MediaCorruptError("图片文件为空")
    if raw.startswith(MAGIC):
        if len(raw) < len(MAGIC) + _NONCE_LEN + _MAC_LEN:
            raise MediaCorruptError("OITM1 信封被截断")
        keys = _derive_media_keys()
        if keys is None:
            raise MediaCorruptError("缺少加密主密钥，无法解密图片")
        ke, km = keys
        head = raw[: len(MAGIC) + _NONCE_LEN]
        ct = raw[len(MAGIC) + _NONCE_LEN : -_MAC_LEN]
        mac = raw[-_MAC_LEN:]
        expected = hmac.new(km, head + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected):
            raise MediaCorruptError("OITM1 校验失败")
        nonce = head[len(MAGIC) :]
        return _xor_bytes(ct, hashlib.shake_256(ke + nonce).digest(len(ct)))
    # 如果当前是加密模式但文件不是信封，视为损坏而不是静默篡改触发全局清空
    if _derive_media_keys() is not None:
        raise MediaCorruptError("加密模式下发现未封装图片")
    return raw


def _atomic_write_bytes(path: str, payload: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(payload)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _safe_tier(tier: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(tier or "default")).strip("._-")
    return cleaned[:64] or "default"


def _ext_for_mime(mime: str, data: bytes = b"") -> str:
    fmt = image_pipeline.sniff_image_format(data) if data else ""
    if fmt:
        return image_pipeline.ext_for_mime(image_pipeline.mime_for_format(fmt))
    if mime:
        return image_pipeline.ext_for_mime(mime.lower().split(";")[0].strip())
    return ".bin"


def _mime_for_ext(ext: str) -> str:
    ext_l = ext.lower()
    for fmt in ("png", "jpeg", "webp", "gif", "bmp", "tiff", "heic", "heif", "avif"):
        mime = image_pipeline.mime_for_format(fmt)
        if image_pipeline.ext_for_mime(mime) == ext_l:
            return mime
    return "application/octet-stream"


def _validate_hash(sha256_hex: str) -> str:
    h = str(sha256_hex or "").strip().lower()
    if not _SHA256_RE.match(h):
        raise ValueError(f"非法的 sha256 引用: {sha256_hex!r}")
    return h


class AttemptMediaStore:
    """课程答题图片内容寻址存储。"""

    def __init__(self, data_dir: str):
        self.data_dir = os.path.abspath(data_dir)
        self.root = os.path.join(self.data_dir, "course", "attempt_images")
        self.orig_dir = os.path.join(self.root, "orig")
        self.thumb_dir = os.path.join(self.root, "thumb")
        self.cache_dir = os.path.join(self.root, "cache")
        self.index_path = os.path.join(self.root, "index.json")
        self.index_bak_path = self.index_path + ".bak"
        self._lock = threading.RLock()
        self._index: dict | None = None
        self._index_degraded: bool = False

    def _ensure_dirs(self):
        os.makedirs(self.orig_dir, exist_ok=True)
        os.makedirs(self.thumb_dir, exist_ok=True)
        os.makedirs(self.cache_dir, exist_ok=True)

    @staticmethod
    def _parse_index_bytes(raw: bytes) -> dict | None:
        if raw.startswith(MAGIC):
            plain = unseal_media(raw)
        else:
            if _derive_media_keys() is not None:
                raise MediaCorruptError("加密模式下发现未封装索引")
            plain = raw
        parsed = json.loads(plain.decode("utf-8"))
        if not isinstance(parsed, dict):
            return None
        data = {"version": int(parsed.get("version") or 1), "items": {}, "annotations": {}}
        if isinstance(parsed.get("items"), dict):
            data["items"] = parsed["items"]
        if isinstance(parsed.get("annotations"), dict):
            data["annotations"] = parsed["annotations"]
        return data

    def _load_index(self) -> dict:
        if self._index is not None:
            return self._index
        self._ensure_dirs()
        data = {"version": 1, "items": {}, "annotations": {}}
        primary_nonempty = False
        primary_failed = False
        if os.path.isfile(self.index_path):
            try:
                with open(self.index_path, "rb") as f:
                    raw = f.read()
                if raw:
                    primary_nonempty = True
                    try:
                        parsed = self._parse_index_bytes(raw)
                        if parsed is not None:
                            self._index_degraded = False
                            self._index = parsed
                            return self._index
                        primary_failed = True
                    except (MediaCorruptError, ValueError, UnicodeDecodeError):
                        primary_failed = True
            except OSError:
                primary_failed = True
        if primary_failed and os.path.isfile(self.index_bak_path):
            try:
                with open(self.index_bak_path, "rb") as f:
                    bak_raw = f.read()
                if bak_raw:
                    parsed_bak = self._parse_index_bytes(bak_raw)
                    if parsed_bak is not None:
                        self._index_degraded = False
                        self._index = parsed_bak
                        return self._index
            except (MediaCorruptError, ValueError, UnicodeDecodeError, OSError):
                pass
        if primary_failed and primary_nonempty:
            # 主索引与 .bak 均不可读且原文件非空：标记降级，禁止静默覆盖原文件
            self._index_degraded = True
        self._index = data
        return self._index

    def _save_index(self):
        if self._index is None:
            return
        self._ensure_dirs()
        plain = json.dumps(self._index, ensure_ascii=False, indent=1).encode("utf-8")
        # 索引文件独立于 securefile.json 托管路径，使用 OITM1 或明文原子写入
        payload = seal_media(plain)
        if self._index_degraded and os.path.isfile(self.index_path):
            corrupt_dst = f"{self.index_path}.corrupt.{int(time.time())}"
            try:
                shutil.copy2(self.index_path, corrupt_dst)
            except OSError:
                pass
        elif os.path.isfile(self.index_path):
            try:
                shutil.copy2(self.index_path, self.index_bak_path)
            except OSError:
                pass
        _atomic_write_bytes(self.index_path, payload)
        self._index_degraded = False

    def _blob_path(self, kind: str, sha256_hex: str, ext: str, tier: str = "") -> str:
        prefix = sha256_hex[:2]
        if kind == "orig":
            return os.path.join(self.orig_dir, prefix, sha256_hex + ext)
        if kind == "thumb":
            return os.path.join(self.thumb_dir, prefix, sha256_hex + ext)
        return os.path.join(self.cache_dir, _safe_tier(tier), prefix, sha256_hex + ext)

    def _find_existing_path(self, kind: str, sha256_hex: str, tier: str = "") -> str:
        prefix = sha256_hex[:2]
        if kind == "orig":
            folder = os.path.join(self.orig_dir, prefix)
        elif kind == "thumb":
            folder = os.path.join(self.thumb_dir, prefix)
        else:
            folder = os.path.join(self.cache_dir, _safe_tier(tier), prefix)
        if not os.path.isdir(folder):
            return ""
        for name in os.listdir(folder):
            stem, _ext = os.path.splitext(name)
            if stem == sha256_hex:
                full = os.path.join(folder, name)
                if os.path.isfile(full):
                    return full
        return ""

    def _purge_derived(self, sha256_hex: str) -> None:
        """删除某原图派生的缩略图与阅卷缓存（原图内容被替换后这些缓存已不再可信）。"""
        folders = [os.path.join(self.thumb_dir, sha256_hex[:2])]
        try:
            for entry in os.scandir(self.cache_dir):
                if entry.is_dir():
                    folders.append(os.path.join(entry.path, sha256_hex[:2]))
        except OSError:
            pass
        for folder in folders:
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                stem, _ext = os.path.splitext(name)
                if stem != sha256_hex:
                    continue
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass

    def _mark_corrupt(self, sha256_hex: str, reason: str):
        with self._lock:
            idx = self._load_index()
            item = idx["items"].setdefault(sha256_hex, {})
            item["corrupt"] = True
            item["corrupt_reason"] = str(reason)[:200]
            item["corrupt_at"] = int(time.time())
            try:
                self._save_index()
            except OSError:
                pass

    def put_bytes(
        self,
        data: bytes,
        mime: str = "",
        *,
        make_thumb: bool = True,
        thumb_max_side: int = 640,
        meta: dict | None = None,
    ) -> dict:
        """写入原图字节（内容寻址去重），可选生成缩略图。返回索引记录副本。"""
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise ValueError("图片数据不能为空")
        raw = bytes(data)
        sha = hashlib.sha256(raw).hexdigest()
        fmt = image_pipeline.sniff_image_format(raw)
        resolved_mime = (
            image_pipeline.mime_for_format(fmt)
            or (mime.lower().split(";")[0].strip() if mime else "")
            or "application/octet-stream"
        )
        ext = _ext_for_mime(resolved_mime, raw)
        w, h = image_pipeline.get_image_dimensions(raw)
        now = int(time.time())

        with self._lock:
            idx = self._load_index()
            existing = idx["items"].get(sha) or {}
            orig_path = self._blob_path("orig", sha, ext)
            need_write = not os.path.isfile(orig_path)
            replaced_bad_orig = False
            if not need_write:
                try:
                    with open(orig_path, "rb") as f:
                        existing_plain = unseal_media(f.read())
                    need_write = hashlib.sha256(existing_plain).hexdigest() != sha
                except Exception:
                    need_write = True
                replaced_bad_orig = need_write
            if need_write:
                _atomic_write_bytes(orig_path, seal_media(raw))

            thumb_rel = existing.get("thumb_rel") or ""
            thumb_mime = existing.get("thumb_mime") or ""
            if replaced_bad_orig:
                # 原图此前虽占着内容寻址槽位但内容不一致；缩略图与阅卷缓存也一并作废重生成。
                self._purge_derived(sha)
                thumb_rel = ""
                thumb_mime = ""
            if make_thumb and (not thumb_rel or not os.path.isfile(os.path.join(self.root, thumb_rel))):
                thumb_bytes, t_mime = image_pipeline.make_thumbnail(raw, max_side=thumb_max_side)
                if thumb_bytes:
                    t_ext = _ext_for_mime(t_mime, thumb_bytes)
                    t_path = self._blob_path("thumb", sha, t_ext)
                    _atomic_write_bytes(t_path, seal_media(thumb_bytes))
                    thumb_rel = os.path.relpath(t_path, self.root).replace("\\", "/")
                    thumb_mime = t_mime

            orig_rel = os.path.relpath(orig_path, self.root).replace("\\", "/")
            record = dict(existing)
            record.update({
                "sha256": sha,
                "mime": resolved_mime,
                "ext": ext,
                "size": len(raw),
                "width": w,
                "height": h,
                "orig_rel": orig_rel,
                "thumb_rel": thumb_rel,
                "thumb_mime": thumb_mime,
                "created_at": int(existing.get("created_at") or now),
                "updated_at": now,
                "corrupt": False,
            })
            record.pop("corrupt_reason", None)
            record.pop("corrupt_at", None)
            if meta and isinstance(meta, dict):
                merged_meta = dict(record.get("meta") or {})
                merged_meta.update(meta)
                record["meta"] = merged_meta
            idx["items"][sha] = record
            self._save_index()
            return dict(record)

    def put_data_url(self, data_url: str, **kwargs) -> dict:
        """从 data URL 解析并写入图片，返回索引记录副本。"""
        m = _DATA_URL_RE.match(str(data_url or "").strip())
        if not m:
            raise ValueError("非法的 data URL")
        mime = (m.group(1) or "").strip()
        is_b64 = bool(m.group(2))
        payload = m.group(3) or ""
        if not is_b64:
            raise ValueError("仅支持 base64 编码的 data URL")
        try:
            raw = base64.b64decode(payload, validate=False)
        except Exception as exc:
            raise ValueError(f"data URL base64 解码失败: {exc}") from exc
        return self.put_bytes(raw, mime=mime, **kwargs)

    def has_blob(self, sha256_hex: str, kind: str = "orig", tier: str = "") -> bool:
        """检查指定哈希与槽位的文件是否存在。"""
        try:
            sha = _validate_hash(sha256_hex)
        except ValueError:
            return False
        with self._lock:
            if kind == "orig":
                item = self._load_index()["items"].get(sha)
                if item and item.get("orig_rel"):
                    full = os.path.join(self.root, item["orig_rel"])
                    if os.path.isfile(full):
                        return True
            elif kind == "thumb":
                item = self._load_index()["items"].get(sha)
                if item and item.get("thumb_rel"):
                    full = os.path.join(self.root, item["thumb_rel"])
                    if os.path.isfile(full):
                        return True
            return bool(self._find_existing_path(kind, sha, tier=tier))

    def read_bytes(self, sha256_hex: str, kind: str = "orig", tier: str = "") -> tuple[bytes, str]:
        """读取并解封指定槽位图片字节与 MIME。损坏抛 MediaCorruptError，缺失抛 FileNotFoundError。"""
        sha = _validate_hash(sha256_hex)
        with self._lock:
            idx = self._load_index()
            item = idx["items"].get(sha) or {}
            path = ""
            mime = ""
            if kind == "orig":
                rel = item.get("orig_rel") or ""
                if rel:
                    cand = os.path.join(self.root, rel)
                    if os.path.isfile(cand):
                        path = cand
                        mime = str(item.get("mime") or "")
            elif kind == "thumb":
                rel = item.get("thumb_rel") or ""
                if rel:
                    cand = os.path.join(self.root, rel)
                    if os.path.isfile(cand):
                        path = cand
                        mime = str(item.get("thumb_mime") or "")
            if not path:
                path = self._find_existing_path(kind, sha, tier=tier)
            if not path:
                raise FileNotFoundError(f"找不到图片: {sha} ({kind})")
            try:
                with open(path, "rb") as f:
                    raw = f.read()
            except OSError as exc:
                raise FileNotFoundError(f"读取图片失败: {exc}") from exc

        try:
            plain = unseal_media(raw)
        except MediaCorruptError as exc:
            if kind == "orig":
                self._mark_corrupt(sha, str(exc))
            raise

        if kind == "orig":
            actual = hashlib.sha256(plain).hexdigest()
            if actual != sha:
                self._mark_corrupt(sha, "sha256 不匹配")
                raise MediaCorruptError(f"原图哈希不匹配: 期望 {sha[:12]} 实际 {actual[:12]}")

        if not mime:
            mime = image_pipeline.mime_for_format(image_pipeline.sniff_image_format(plain)) or _mime_for_ext(os.path.splitext(path)[1])
        return plain, mime

    def get_grade_bytes(
        self,
        sha256_hex: str,
        *,
        protocol: str = "openai",
        model: str = "",
        image_count: int = 1,
        max_bytes: int | None = None,
    ) -> tuple[bytes, str, dict]:
        """获取按协议预算准备好的阅卷图字节、MIME 及处理元数据，并写入 cache/<tier>。"""
        sha = _validate_hash(sha256_hex)
        proto_key = (protocol or "openai").strip().lower() or "openai"
        tier_parts = [proto_key, f"n{max(1, int(image_count or 1))}"]
        if max_bytes:
            tier_parts.append(f"b{int(max_bytes)}")
        tier = _safe_tier("_".join(tier_parts))

        # 优先尝试命中缓存
        cached_path = ""
        with self._lock:
            cached_path = self._find_existing_path("cache", sha, tier=tier)
        if cached_path:
            try:
                with open(cached_path, "rb") as f:
                    plain = unseal_media(f.read())
                mime = image_pipeline.mime_for_format(image_pipeline.sniff_image_format(plain)) or _mime_for_ext(os.path.splitext(cached_path)[1])
                wh = image_pipeline.get_image_dimensions(plain)
                with self._lock:
                    item = self._load_index()["items"].get(sha) or {}
                meta = {
                    "orig_bytes": int(item.get("size") or len(plain)),
                    "sent_bytes": len(plain),
                    "orig_wh": (int(item.get("width") or wh[0]), int(item.get("height") or wh[1])),
                    "sent_wh": wh,
                    "rotated": False,
                    "compressed": len(plain) < int(item.get("size") or len(plain)),
                    "format_converted": mime != str(item.get("mime") or mime),
                    "cached": True,
                }
                return plain, mime, meta
            except (OSError, MediaCorruptError):
                # 缓存损坏时忽略并重新生成，绝不影响原图
                try:
                    os.remove(cached_path)
                except OSError:
                    pass

        orig_bytes, orig_mime = self.read_bytes(sha, kind="orig")
        out_bytes, out_mime, meta = image_pipeline.prepare_grade_image(
            orig_bytes,
            orig_mime,
            protocol=proto_key,
            model=model,
            image_count=image_count,
            max_bytes=max_bytes,
        )
        meta = dict(meta)
        meta["cached"] = False

        # 与原图不同时再落盘缓存，避免双倍占用
        if out_bytes and out_bytes != orig_bytes:
            ext = _ext_for_mime(out_mime, out_bytes)
            cache_path = self._blob_path("cache", sha, ext, tier=tier)
            with self._lock:
                try:
                    _atomic_write_bytes(cache_path, seal_media(out_bytes))
                except OSError:
                    pass
        return out_bytes, out_mime, meta

    def to_data_url(self, sha256_hex: str, kind: str = "orig", tier: str = "") -> str:
        """读取指定图片并编码为 data:<mime>;base64,... 字符串。"""
        raw, mime = self.read_bytes(sha256_hex, kind=kind, tier=tier)
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:{mime};base64,{b64}"

    def missing_refs(self, hashes) -> list[str]:
        """返回给定哈希列表中缺失或非法/已标记损坏的哈希。"""
        missing = []
        seen = set()
        for ref in hashes or ():
            h = str(ref or "").strip().lower()
            if not h or h in seen:
                continue
            seen.add(h)
            if not _SHA256_RE.match(h) or not self.has_blob(h, kind="orig"):
                missing.append(h)
                continue
            with self._lock:
                item = self._load_index()["items"].get(h) or {}
                if item.get("corrupt"):
                    missing.append(h)
        return missing

    def save_annotation(self, sha256_hex: str, annotation: dict) -> dict:
        """保存与图片关联的批注/框选数据（例如错题红框、手写批改标注）。"""
        sha = _validate_hash(sha256_hex)
        if not isinstance(annotation, dict):
            raise ValueError("annotation 必须是 dict")
        now = int(time.time())
        with self._lock:
            idx = self._load_index()
            stored = dict(annotation)
            stored["updated_at"] = now
            idx["annotations"][sha] = stored
            self._save_index()
            return dict(stored)

    def get_annotation(self, sha256_hex: str) -> dict | None:
        """读取指定图片的批注数据；不存在返回 None。"""
        sha = _validate_hash(sha256_hex)
        with self._lock:
            ann = self._load_index()["annotations"].get(sha)
            return dict(ann) if isinstance(ann, dict) else None

    @staticmethod
    def _dir_usage(directory: str) -> tuple[int, int]:
        count = 0
        total = 0
        if not os.path.isdir(directory):
            return 0, 0
        for root, _dirs, files in os.walk(directory):
            for name in files:
                full = os.path.join(root, name)
                try:
                    total += os.path.getsize(full)
                    count += 1
                except OSError:
                    pass
        return count, total

    def storage_stats(self) -> dict:
        """统计原图、缩略图、阅卷缓存与索引占用。"""
        with self._lock:
            idx = self._load_index()
            orig_count, orig_bytes = self._dir_usage(self.orig_dir)
            thumb_count, thumb_bytes = self._dir_usage(self.thumb_dir)
            cache_count, cache_bytes = self._dir_usage(self.cache_dir)
            corrupt_count = sum(1 for v in idx["items"].values() if isinstance(v, dict) and v.get("corrupt"))
            return {
                "orig_count": orig_count,
                "orig_bytes": orig_bytes,
                "thumb_count": thumb_count,
                "thumb_bytes": thumb_bytes,
                "cache_count": cache_count,
                "cache_bytes": cache_bytes,
                "total_bytes": orig_bytes + thumb_bytes + cache_bytes,
                "index_count": len(idx["items"]),
                "corrupt_count": corrupt_count,
                "encrypted": _safe_is_encrypted(),
            }

    def clear_cache(self, tier: str = "") -> int:
        """清理阅卷缓存目录（可选只清某个 tier），返回删除文件数。"""
        target = os.path.join(self.cache_dir, _safe_tier(tier)) if tier else self.cache_dir
        removed = 0
        with self._lock:
            if not os.path.isdir(target):
                return 0
            for root, _dirs, files in os.walk(target):
                for name in files:
                    full = os.path.join(root, name)
                    try:
                        os.remove(full)
                        removed += 1
                    except OSError:
                        pass
            if tier:
                try:
                    shutil.rmtree(target, ignore_errors=True)
                except OSError:
                    pass
            os.makedirs(self.cache_dir, exist_ok=True)
        return removed

    def gc_unreferenced(self, active_hashes, *, grace_seconds: int = 7 * 86400) -> dict:
        """回收未被 active_hashes 引用且超过宽限期的图片及其缩略图/缓存/批注。"""
        active = {str(h or "").strip().lower() for h in (active_hashes or ())}
        now = int(time.time())
        cutoff = now - max(0, int(grace_seconds))
        removed_hashes = []
        freed_bytes = 0

        with self._lock:
            idx = self._load_index()
            candidates = set(idx["items"].keys())
            # 同时扫描磁盘上的 orig 文件以清理孤儿
            if os.path.isdir(self.orig_dir):
                for root, _dirs, files in os.walk(self.orig_dir):
                    for name in files:
                        stem, _ext = os.path.splitext(name)
                        if _SHA256_RE.match(stem):
                            candidates.add(stem)

            for sha in sorted(candidates):
                if sha in active:
                    continue
                item = idx["items"].get(sha) or {}
                ts = int(item.get("updated_at") or item.get("created_at") or 0)
                if ts == 0:
                    p = self._find_existing_path("orig", sha)
                    if p:
                        try:
                            ts = int(os.path.getmtime(p))
                        except OSError:
                            ts = now
                if ts > cutoff:
                    continue

                # 删除 orig / thumb / cache
                for kind in ("orig", "thumb"):
                    p = self._find_existing_path(kind, sha)
                    if p:
                        try:
                            freed_bytes += os.path.getsize(p)
                            os.remove(p)
                        except OSError:
                            pass
                if os.path.isdir(self.cache_dir):
                    for tier_name in os.listdir(self.cache_dir):
                        p = self._find_existing_path("cache", sha, tier=tier_name)
                        if p:
                            try:
                                freed_bytes += os.path.getsize(p)
                                os.remove(p)
                            except OSError:
                                pass
                idx["items"].pop(sha, None)
                idx["annotations"].pop(sha, None)
                removed_hashes.append(sha)

            if removed_hashes:
                self._save_index()
        return {"removed": removed_hashes, "removed_count": len(removed_hashes), "freed_bytes": freed_bytes}
