# -*- coding: utf-8 -*-
"""高保真课程图片处理管道：格式嗅探、EXIF 旋正、隐私元数据剥离、缩略图与协议级阅卷图预算。"""

from __future__ import annotations

import base64
import ctypes
import math
import os
import struct
import sys
import tempfile
from typing import Any

# 各协议阅卷图默认预算（清晰度优先：仅在触达硬限制时才做最小必要降级）
PROTOCOL_IMAGE_BUDGETS: dict[str, dict[str, Any]] = {
    "anthropic": {
        # Anthropic 单图 base64 硬限常见 5MB，解码上限压在 3.6 MiB 留安全余量
        "max_bytes": int(3.6 * 1024 * 1024),
        "total_bytes": int(20 * 1024 * 1024),
        "max_side": 4096,
        "b64_limit": 5_000_000,
    },
    "openai": {
        "max_bytes": int(12 * 1024 * 1024),
        "total_bytes": int(24 * 1024 * 1024),
        "max_side": 4096,
        "b64_limit": 0,
    },
    "gemini": {
        "max_bytes": int(10 * 1024 * 1024),
        "total_bytes": int(14 * 1024 * 1024),
        "max_side": 4096,
        "b64_limit": 0,
    },
    "default": {
        "max_bytes": int(3.2 * 1024 * 1024),
        "total_bytes": int(16 * 1024 * 1024),
        "max_side": 3072,
        "b64_limit": 0,
    },
}

_FORMAT_TO_MIME: dict[str, str] = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
    "bmp": "image/bmp",
    "tiff": "image/tiff",
    "heic": "image/heic",
    "heif": "image/heif",
    "avif": "image/avif",
}

_MIME_TO_EXT: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "image/avif": ".avif",
}

# GDI+ RotateFlipType 常量（与 EXIF Orientation 1–8 一一对应）
_EXIF_TO_ROTATE_FLIP: dict[int, int] = {
    1: 0,  # RotateNoneFlipNone
    2: 4,  # RotateNoneFlipX
    3: 2,  # Rotate180FlipNone
    4: 6,  # Rotate180FlipX
    5: 5,  # Rotate90FlipX
    6: 1,  # Rotate90FlipNone
    7: 7,  # Rotate270FlipX
    8: 3,  # Rotate270FlipNone
}


def sniff_image_format(data: bytes) -> str:
    """根据文件头魔数嗅探图片格式，支持 png/jpeg/webp/gif/bmp/tiff/heic/heif/avif。"""
    if not data:
        return ""
    d = bytes(data[:32])
    if d.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if d.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(d) >= 12 and d[:4] == b"RIFF" and d[8:12] == b"WEBP":
        return "webp"
    if d[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if d[:2] == b"BM" and len(data) >= 14:
        return "bmp"
    if d[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if len(d) >= 12 and d[4:8] == b"ftyp":
        brand = d[8:12].lower()
        if brand in (b"heic", b"heix", b"hevc", b"hevx"):
            return "heic"
        if brand in (b"mif1", b"msf1", b"heif"):
            return "heif"
        if brand in (b"avif", b"avis"):
            return "avif"
    return ""


def mime_for_format(fmt: str) -> str:
    return _FORMAT_TO_MIME.get(str(fmt or "").strip().lower(), "")


def ext_for_mime(mime: str) -> str:
    return _MIME_TO_EXT.get(str(mime or "").strip().lower(), ".bin")


def is_model_supported_mime(mime: str) -> bool:
    return str(mime or "").strip().lower() in ("image/png", "image/jpeg", "image/webp", "image/gif")


def parse_exif_orientation(data: bytes) -> int:
    """纯 Python 解析 JPEG APP1 Exif Orientation（Tag 0x0112，返回 1–8，失败返回 1）。"""
    if not data or not data.startswith(b"\xff\xd8"):
        return 1
    n = len(data)
    pos = 2
    try:
        while pos + 4 <= n:
            if data[pos] != 0xFF:
                break
            while pos < n and data[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = data[pos]
            pos += 1
            if marker in (0xD9, 0xDA):  # EOI / SOS
                break
            if pos + 2 > n:
                break
            seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
            if seg_len < 2 or pos + seg_len > n:
                break
            seg_data = data[pos + 2:pos + seg_len]
            if marker == 0xE1 and seg_data.startswith(b"Exif\x00\x00") and len(seg_data) >= 14:
                tiff = seg_data[6:]
                if tiff[:2] == b"II":
                    endian = "<"
                elif tiff[:2] == b"MM":
                    endian = ">"
                else:
                    return 1
                magic = struct.unpack(endian + "H", tiff[2:4])[0]
                if magic != 42:
                    return 1
                ifd_off = struct.unpack(endian + "I", tiff[4:8])[0]
                if ifd_off + 2 > len(tiff):
                    return 1
                count = struct.unpack(endian + "H", tiff[ifd_off:ifd_off + 2])[0]
                base = ifd_off + 2
                for i in range(min(count, 256)):
                    ent_off = base + i * 12
                    if ent_off + 12 > len(tiff):
                        break
                    tag = struct.unpack(endian + "H", tiff[ent_off:ent_off + 2])[0]
                    if tag == 0x0112:
                        val = struct.unpack(endian + "H", tiff[ent_off + 8:ent_off + 10])[0]
                        return val if 1 <= val <= 8 else 1
                return 1
            pos += seg_len
    except Exception:
        return 1
    return 1


def strip_jpeg_metadata(data: bytes) -> bytes:
    """剥离 JPEG 中的 APP1(Exif/GPS/XMP)、APP2–APP15 与 COM 段，保留图像帧与必要色彩标记。"""
    if not data or not data.startswith(b"\xff\xd8"):
        return data
    out = bytearray(b"\xff\xd8")
    n = len(data)
    pos = 2
    try:
        while pos < n:
            if data[pos] != 0xFF:
                out.extend(data[pos:])
                break
            marker_start = pos
            while pos < n and data[pos] == 0xFF:
                pos += 1
            if pos >= n:
                out.extend(data[marker_start:])
                break
            marker = data[pos]
            pos += 1
            if marker == 0xDA:  # SOS：后面是压缩熵编码流，直接拷贝到底
                out.extend(data[marker_start:])
                break
            if marker == 0xD9:  # EOI
                out.extend(b"\xff\xd9")
                break
            if 0xD0 <= marker <= 0xD7 or marker == 0x01:
                out.extend(bytes([0xFF, marker]))
                continue
            if pos + 2 > n:
                out.extend(data[marker_start:])
                break
            seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
            if seg_len < 2 or pos + seg_len > n:
                out.extend(data[marker_start:])
                break
            seg_end = pos + seg_len
            # 丢弃 APP1 (Exif/GPS/XMP), APP3–APP15, COM；保留 APP0 (JFIF) 与 APP2 (ICC)
            if marker in (0xE1, 0xFE) or (0xE3 <= marker <= 0xEF):
                pos = seg_end
                continue
            out.extend(data[marker_start:seg_end])
            pos = seg_end
        return bytes(out) if len(out) > 4 else data
    except Exception:
        return data


def get_image_dimensions(data: bytes) -> tuple[int, int]:
    """纯 Python 解析 PNG/JPEG/GIF/WEBP/BMP 尺寸，失败返回 (0, 0)。"""
    if not data:
        return (0, 0)
    fmt = sniff_image_format(data)
    try:
        if fmt == "png" and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if fmt == "gif" and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if fmt == "bmp" and len(data) >= 26:
            w, h = struct.unpack("<ii", data[18:26])
            return (abs(w), abs(h))
        if fmt == "webp" and len(data) >= 30:
            chunk = data[12:16]
            if chunk == b"VP8X" and len(data) >= 30:
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return (w, h)
            if chunk == b"VP8L" and len(data) >= 25:
                bits = int.from_bytes(data[21:25], "little")
                return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
            if chunk == b"VP8 " and len(data) >= 30:
                w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
                return (w, h)
        if fmt == "jpeg":
            pos = 2
            n = len(data)
            while pos + 4 <= n:
                if data[pos] != 0xFF:
                    break
                while pos < n and data[pos] == 0xFF:
                    pos += 1
                if pos >= n:
                    break
                marker = data[pos]
                pos += 1
                if marker in (0xD9, 0xDA):
                    break
                if pos + 2 > n:
                    break
                seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
                if seg_len < 2 or pos + seg_len > n:
                    break
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if pos + 7 <= n:
                        h, w = struct.unpack(">HH", data[pos + 3:pos + 7])
                        return (w, h)
                pos += seg_len
    except Exception:
        return (0, 0)
    return (0, 0)


def _oriented_dimensions(w: int, h: int, orientation: int) -> tuple[int, int]:
    if orientation in (5, 6, 7, 8):
        return (h, w)
    return (w, h)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _EncoderParameter(ctypes.Structure):
    _fields_ = [
        ("Guid", _GUID),
        ("NumberOfValues", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
        ("Value", ctypes.c_void_p),
    ]


class _EncoderParameters(ctypes.Structure):
    _fields_ = [
        ("Count", ctypes.c_uint32),
        ("Parameter", _EncoderParameter * 1),
    ]


_CLSID_JPEG = _GUID(0x557CF401, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))
_CLSID_PNG = _GUID(0x557CF406, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))
_GUID_QUALITY = _GUID(0x1D5BE4B5, 0xFA4A, 0x452D, (ctypes.c_ubyte * 8)(0x9C, 0xDD, 0x5D, 0xB3, 0x51, 0x05, 0xE7, 0xEB))


def _gdiplus_transform_and_save(
    src_path: str,
    dst_path: str,
    *,
    fmt: str = "jpeg",
    quality: int = 92,
    max_side: int = 0,
    orientation: int = 1,
    white_bg: bool = True,
) -> bool:
    """使用 Windows GDI+ 加载、EXIF 旋正、合白底、等比缩放并按质量保存为 JPEG/PNG。"""
    if sys.platform != "win32":
        return False
    try:
        import avatar
        g = avatar._gdi()
    except Exception:
        return False

    # 兼容 avatar.py / camera_capture.py 共享的 gdiplus 句柄：仅补齐尚未声明签名的函数，不覆盖已有签名
    c_ulong = ctypes.c_ulong
    c_int = ctypes.c_int
    c_uint = ctypes.c_uint
    c_void_p = ctypes.c_void_p
    _sigs = [
        ("GdipLoadImageFromFile", [ctypes.c_wchar_p, ctypes.POINTER(c_void_p)], c_ulong),
        ("GdipImageRotateFlip", [c_void_p, c_int], c_ulong),
        ("GdipGetImageWidth", [c_void_p, ctypes.POINTER(c_uint)], c_ulong),
        ("GdipGetImageHeight", [c_void_p, ctypes.POINTER(c_uint)], c_ulong),
        ("GdipCreateBitmapFromScan0", [c_int, c_int, c_int, c_int, c_void_p, ctypes.POINTER(c_void_p)], c_ulong),
        ("GdipGetImageGraphicsContext", [c_void_p, ctypes.POINTER(c_void_p)], c_ulong),
        ("GdipSetInterpolationMode", [c_void_p, c_int], c_ulong),
        ("GdipSetSmoothingMode", [c_void_p, c_int], c_ulong),
        ("GdipGraphicsClear", [c_void_p, ctypes.c_uint32], c_ulong),
        ("GdipDrawImageRectI", [c_void_p, c_void_p, c_int, c_int, c_int, c_int], c_ulong),
        ("GdipDeleteGraphics", [c_void_p], c_ulong),
        ("GdipDisposeImage", [c_void_p], c_ulong),
    ]
    for fn_name, argtypes, restype in _sigs:
        fn = getattr(g, fn_name, None)
        if fn is not None and fn.argtypes is None:
            fn.argtypes = argtypes
            fn.restype = restype
    # GdipSaveImageToFile 兼容 avatar._Guid 签名，若已声明则保持原样
    save_fn = getattr(g, "GdipSaveImageToFile", None)
    if save_fn is not None and save_fn.argtypes is None:
        save_fn.argtypes = [c_void_p, ctypes.c_wchar_p, ctypes.POINTER(avatar._Guid), c_void_p]
        save_fn.restype = c_ulong

    img = ctypes.c_void_p()
    canvas_bmp = ctypes.c_void_p()
    gfx = ctypes.c_void_p()
    try:
        if g.GdipLoadImageFromFile(ctypes.c_wchar_p(src_path), ctypes.byref(img)) != 0 or not img:
            return False
        rf = _EXIF_TO_ROTATE_FLIP.get(orientation, 0)
        if rf:
            try:
                g.GdipImageRotateFlip(img, ctypes.c_int(rf))
            except Exception:
                pass
        w = ctypes.c_uint(0)
        h = ctypes.c_uint(0)
        g.GdipGetImageWidth(img, ctypes.byref(w))
        g.GdipGetImageHeight(img, ctypes.byref(h))
        iw, ih = int(w.value), int(h.value)
        if iw <= 0 or ih <= 0:
            return False

        if max_side and max(iw, ih) > max_side:
            scale = max_side / float(max(iw, ih))
            ow = max(1, int(round(iw * scale)))
            oh = max(1, int(round(ih * scale)))
        else:
            ow, oh = iw, ih

        # 2498570 = PixelFormat32bppARGB; 137224 (0x00021808) = PixelFormat24bppRGB
        pix_fmt = 0x0026200A if fmt == "png" and not white_bg else 0x00021808
        if g.GdipCreateBitmapFromScan0(ow, oh, 0, pix_fmt, None, ctypes.byref(canvas_bmp)) != 0 or not canvas_bmp:
            return False
        if g.GdipGetImageGraphicsContext(canvas_bmp, ctypes.byref(gfx)) != 0 or not gfx:
            return False
        # HighQualityBicubic = 7
        try:
            g.GdipSetInterpolationMode(gfx, 7)
            g.GdipSetSmoothingMode(gfx, 4)
        except Exception:
            pass
        if white_bg:
            try:
                g.GdipGraphicsClear(gfx, ctypes.c_uint32(0xFFFFFFFF))
            except Exception:
                pass
        if g.GdipDrawImageRectI(gfx, img, 0, 0, ow, oh) != 0:
            return False
        if fmt == "jpeg":
            q_val = ctypes.c_ulong(max(40, min(100, int(quality))))
            ep = _EncoderParameters()
            ep.Count = 1
            ep.Parameter[0].Guid = _GUID_QUALITY
            ep.Parameter[0].NumberOfValues = 1
            ep.Parameter[0].Type = 4  # EncoderParameterValueTypeLong
            ep.Parameter[0].Value = ctypes.cast(ctypes.pointer(q_val), ctypes.c_void_p)
            clsid = avatar._Guid(
                _CLSID_JPEG.Data1, _CLSID_JPEG.Data2, _CLSID_JPEG.Data3,
                (ctypes.c_ubyte * 8)(*bytes(_CLSID_JPEG.Data4)),
            )
            status = g.GdipSaveImageToFile(
                canvas_bmp, ctypes.c_wchar_p(dst_path), ctypes.byref(clsid), ctypes.byref(ep)
            )
        else:
            clsid = avatar._Guid(
                _CLSID_PNG.Data1, _CLSID_PNG.Data2, _CLSID_PNG.Data3,
                (ctypes.c_ubyte * 8)(*bytes(_CLSID_PNG.Data4)),
            )
            status = g.GdipSaveImageToFile(
                canvas_bmp, ctypes.c_wchar_p(dst_path), ctypes.byref(clsid), None
            )
        return status == 0 and os.path.isfile(dst_path) and os.path.getsize(dst_path) > 0
    except Exception:
        return False
    finally:
        if gfx:
            try:
                g.GdipDeleteGraphics(gfx)
            except Exception:
                pass
        if canvas_bmp:
            try:
                g.GdipDisposeImage(canvas_bmp)
            except Exception:
                pass
        if img:
            try:
                g.GdipDisposeImage(img)
            except Exception:
                pass


def encode_jpeg_win32(
    data: bytes,
    *,
    quality: int = 92,
    max_side: int = 0,
    auto_orient: bool = True,
) -> bytes | None:
    """将图片字节重编码为高质 JPEG（支持 EXIF 自动旋正与透明底合白）；失败返回 None。"""
    if not data or sys.platform != "win32":
        return None
    fmt = sniff_image_format(data)
    if not fmt:
        return None
    orientation = parse_exif_orientation(data) if (auto_orient and fmt == "jpeg") else 1
    src_ext = ext_for_mime(mime_for_format(fmt))
    try:
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src" + src_ext)
            dst = os.path.join(td, "out.jpg")
            with open(src, "wb") as f:
                f.write(data)
            ok = _gdiplus_transform_and_save(
                src, dst, fmt="jpeg", quality=quality, max_side=max_side,
                orientation=orientation, white_bg=True,
            )
            if not ok:
                return None
            with open(dst, "rb") as f:
                out = f.read()
            return out or None
    except Exception:
        return None


def transcode_image(
    data: bytes,
    *,
    out_fmt: str = "jpeg",
    quality: int = 92,
    max_side: int = 0,
    auto_orient: bool = True,
) -> tuple[bytes, str] | None:
    """通用跨格式缩放/旋正/编码入口（支持 jpeg / png）；非 win32 或失败返回 None。"""
    if not data or sys.platform != "win32":
        return None
    fmt = sniff_image_format(data)
    if not fmt:
        return None
    orientation = parse_exif_orientation(data) if (auto_orient and fmt == "jpeg") else 1
    target = "jpeg" if out_fmt in ("jpg", "jpeg") else "png"
    src_ext = ext_for_mime(mime_for_format(fmt))
    dst_ext = ".jpg" if target == "jpeg" else ".png"
    try:
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src" + src_ext)
            dst = os.path.join(td, "out" + dst_ext)
            with open(src, "wb") as f:
                f.write(data)
            ok = _gdiplus_transform_and_save(
                src, dst, fmt=target, quality=quality, max_side=max_side,
                orientation=orientation, white_bg=(target == "jpeg"),
            )
            if not ok:
                return None
            with open(dst, "rb") as f:
                out = f.read()
            if not out:
                return None
            return out, ("image/jpeg" if target == "jpeg" else "image/png")
    except Exception:
        return None


def encode_rgba_to_jpeg(rgba: bytes, width: int, height: int, *, quality: int = 92) -> bytes | None:
    """把 32 位 BGRA/RGBA 帧直接保存为高质 JPEG（供 camera_capture 复用）；失败返回 None。"""
    if not rgba or width <= 0 or height <= 0 or sys.platform != "win32":
        return None
    try:
        import avatar
        g = avatar._gdi()
    except Exception:
        return None
    bitmap = ctypes.c_void_p()
    try:
        buf = ctypes.create_string_buffer(rgba, len(rgba))
        # PixelFormat32bppARGB = 0x0026200A
        if g.GdipCreateBitmapFromScan0(int(width), int(height), int(width) * 4, 0x0026200A, buf, ctypes.byref(bitmap)) != 0 or not bitmap:
            return None
        with tempfile.TemporaryDirectory() as td:
            dst = os.path.join(td, "cam.jpg")
            q_val = ctypes.c_ulong(max(40, min(100, int(quality))))
            ep = _EncoderParameters()
            ep.Count = 1
            ep.Parameter[0].Guid = _GUID_QUALITY
            ep.Parameter[0].NumberOfValues = 1
            ep.Parameter[0].Type = 4
            ep.Parameter[0].Value = ctypes.cast(ctypes.pointer(q_val), ctypes.c_void_p)
            clsid = avatar._Guid(
                _CLSID_JPEG.Data1, _CLSID_JPEG.Data2, _CLSID_JPEG.Data3,
                (ctypes.c_ubyte * 8)(*bytes(_CLSID_JPEG.Data4)),
            )
            st = g.GdipSaveImageToFile(bitmap, ctypes.c_wchar_p(dst), ctypes.byref(clsid), ctypes.byref(ep))
            if st != 0 or not os.path.isfile(dst):
                return None
            with open(dst, "rb") as f:
                return f.read() or None
    except Exception:
        return None
    finally:
        if bitmap:
            try:
                g.GdipDisposeImage(bitmap)
            except Exception:
                pass


def make_thumbnail(data: bytes, max_side: int = 640, quality: int = 84) -> tuple[bytes, str]:
    """生成 640px 缩略图字节与 mime；失败时安全退回原图。"""
    fmt = sniff_image_format(data)
    orig_mime = mime_for_format(fmt) or "application/octet-stream"
    if not data or fmt == "gif":
        return data, orig_mime
    w, h = get_image_dimensions(data)
    orientation = parse_exif_orientation(data) if fmt == "jpeg" else 1
    if w and h and max(w, h) <= max_side and orientation == 1 and len(data) <= 120 * 1024:
        return data, orig_mime
    encoded = encode_jpeg_win32(data, quality=quality, max_side=max_side, auto_orient=True)
    if encoded and 0 < len(encoded) < len(data):
        return encoded, "image/jpeg"
    if encoded and (fmt in ("bmp", "tiff", "heic", "heif", "avif") or orientation != 1):
        return encoded, "image/jpeg"
    return data, orig_mime


def _fits_budget(size_bytes: int, max_bytes: int, b64_limit: int) -> bool:
    if max_bytes and size_bytes > max_bytes:
        return False
    if b64_limit and ((size_bytes + 2) // 3) * 4 > b64_limit:
        return False
    return True


def _effective_budget(protocol: str, image_count: int, max_bytes: int | None) -> tuple[int, int, int]:
    key = str(protocol or "default").strip().lower()
    cfg = PROTOCOL_IMAGE_BUDGETS.get(key) or PROTOCOL_IMAGE_BUDGETS["default"]
    count = max(1, int(image_count or 1))
    per_img = int(cfg["max_bytes"])
    total = int(cfg["total_bytes"])
    if total and count > 1:
        per_img = min(per_img, max(512 * 1024, total // count))
    if max_bytes is not None and max_bytes > 0:
        per_img = min(per_img, int(max_bytes))
    b64_limit = int(cfg.get("b64_limit") or 0)
    if b64_limit:
        # 反算 base64 限制对应的解码字节上限，避免 4.5MB 编码后飙到 6MB
        per_img = min(per_img, (b64_limit * 3) // 4 - 16)
    return per_img, int(cfg["max_side"]), b64_limit


def prepare_grade_image(
    data: bytes,
    mime: str = "",
    *,
    protocol: str = "openai",
    model: str = "",
    image_count: int = 1,
    max_bytes: int | None = None,
) -> tuple[bytes, str, dict[str, Any]]:
    """按目标协议与整请求图数动态准备高保真阅卷图（绝不修改原图）。"""
    del model  # 预留模型级差异扩展
    fmt = sniff_image_format(data)
    in_mime = mime_for_format(fmt) or str(mime or "").strip().lower() or "image/jpeg"
    orig_w, orig_h = get_image_dimensions(data)
    orientation = parse_exif_orientation(data) if fmt == "jpeg" else 1
    eff_max_bytes, max_side, b64_limit = _effective_budget(protocol, image_count, max_bytes)
    rotated = orientation != 1

    meta: dict[str, Any] = {
        "orig_bytes": len(data),
        "sent_bytes": len(data),
        "orig_wh": [orig_w, orig_h],
        "sent_wh": [_oriented_dimensions(orig_w, orig_h, orientation)[0], _oriented_dimensions(orig_w, orig_h, orientation)[1]] if rotated else [orig_w, orig_h],
        "rotated": False,
        "compressed": False,
        "format_converted": False,
        "protocol": str(protocol or "default").lower(),
        "budget_bytes": eff_max_bytes,
    }

    if not data:
        return data, in_mime, meta

    need_transcode_format = not is_model_supported_mime(in_mime)
    need_resize = bool(orig_w and orig_h and max(orig_w, orig_h) > max_side)
    fits = _fits_budget(len(data), eff_max_bytes, b64_limit)

    # JPEG 先尝试无损剥离 GPS/APP1 等元数据（若无旋转需求且格式兼容）。
    # 注意：Orientation!=1 时绝不能剥离 APP1，否则查看器失去方向信息。
    cur = data
    cur_mime = in_mime
    if fmt == "jpeg" and not rotated and fits and not need_resize:
        stripped = strip_jpeg_metadata(data)
        if 0 < len(stripped) <= len(data):
            cur = stripped
            meta["sent_bytes"] = len(cur)
        return cur, cur_mime, meta

    # PNG 截图/线稿且体积与尺寸均达标、无旋转需求时直接保留 PNG，避免 JPEG 振铃伪影污染下标
    if fmt == "png" and fits and not need_resize:
        return cur, cur_mime, meta

    # GIF/WEBP 且达标时保留原格式
    if fmt in ("gif", "webp") and fits and not need_resize:
        return cur, cur_mime, meta

    # 优先尝试保分辨率退 JPEG 质量，仍超限再阶梯缩边
    side_candidates = [0] if not need_resize else [max_side]
    for s in (4096, 3072, 2560, 2048, 1600):
        if s <= max_side and s not in side_candidates:
            side_candidates.append(s)
    if rotated and 0 not in side_candidates:
        side_candidates.insert(0, 0)

    best_bytes = cur
    best_mime = cur_mime
    best_found = False

    # 如果原图只是 PNG 超尺寸但不太大，先尝试保持 PNG 缩放
    if fmt == "png" and not need_transcode_format:
        png_scaled = transcode_image(data, out_fmt="png", max_side=max_side, auto_orient=False)
        if png_scaled and _fits_budget(len(png_scaled[0]), eff_max_bytes, b64_limit):
            out_b, out_m = png_scaled
            nw, nh = get_image_dimensions(out_b)
            meta.update(
                sent_bytes=len(out_b),
                sent_wh=[nw, nh],
                compressed=(len(out_b) < len(data)),
                rotated=False,
                format_converted=False,
            )
            return out_b, out_m, meta

    for side in side_candidates:
        for q in (95, 92, 88, 82, 76):
            cand = encode_jpeg_win32(data, quality=q, max_side=side, auto_orient=True)
            if not cand:
                continue
            cand = strip_jpeg_metadata(cand)
            if not best_found or len(cand) < len(best_bytes):
                best_bytes = cand
                best_mime = "image/jpeg"
                best_found = True
            if _fits_budget(len(cand), eff_max_bytes, b64_limit):
                nw, nh = get_image_dimensions(cand)
                meta.update(
                    sent_bytes=len(cand),
                    sent_wh=[nw, nh],
                    rotated=rotated,
                    compressed=(len(cand) < len(data) or (nw, nh) != (orig_w, orig_h)),
                    format_converted=(in_mime != "image/jpeg"),
                    quality=q,
                )
                return cand, "image/jpeg", meta

    if best_found:
        nw, nh = get_image_dimensions(best_bytes)
        meta.update(
            sent_bytes=len(best_bytes),
            sent_wh=[nw, nh],
            rotated=rotated,
            compressed=(len(best_bytes) < len(data)),
            format_converted=(in_mime != best_mime),
        )
        return best_bytes, best_mime, meta

    # 极端兜底（非 win32 且无可用编码器）：只有在无需旋正时才可剥离元数据；
    # Orientation=6 等未实际旋正时，必须保留 APP1 方向信息供查看器兜底。
    if fmt == "jpeg" and not rotated:
        cur = strip_jpeg_metadata(data)
    meta["sent_bytes"] = len(cur)
    return cur, cur_mime, meta


def b64_size_for(raw_bytes: int) -> int:
    return int(math.ceil(max(0, raw_bytes) / 3.0) * 4)
