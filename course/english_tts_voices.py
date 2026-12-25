# -*- coding: utf-8 -*-
"""英语朗读音色目录。首次分配按角色序号轮换，不根据人名推断性别。"""

from __future__ import annotations

import os
import re
import zipfile
from functools import lru_cache

from course import english_tts_models as models


def _entry(key: str, name: str, gender: str = "") -> dict[str, str]:
    return {"id": key, "label": f"{name} · {gender}" if gender else name}


# 固定一组常用在线声音，打开设置不向在线服务发送请求。
_EDGE_NAMES = {
    "en-US": ("Aria", "Guy", "Jenny", "Christopher", "Michelle", "Eric"),
    "en-GB": ("Sonia", "Ryan", "Libby", "Thomas", "Maisie"),
}


@lru_cache(maxsize=8)
def _kokoro_names(path: str, mtime_ns: int) -> tuple[str, ...]:
    # voices-v1.0.bin 为 npz，只读目录，不加载权重。
    with zipfile.ZipFile(path) as archive:
        return tuple(name[:-4] for name in archive.namelist() if re.fullmatch(r"[ab][fm]_[a-z0-9_]+\.npy", name))


def _sapi_voices(gb: bool) -> list[dict[str, str]]:
    """按系统语音包名称匹配 COM 和 System.Speech，同一对话只轮换同一口音。"""
    try:
        import winreg
    except ImportError:
        return []
    target = 0x809 if gb else 0x409
    found = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Speech\Voices\Tokens") as root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        key = winreg.EnumKey(root, i) + r"\Attributes"
                        with winreg.OpenKey(root, key) as attrs:
                            name = str(winreg.QueryValueEx(attrs, "Name")[0])
                            language = str(winreg.QueryValueEx(attrs, "Language")[0])
                            code = int(language.split(";")[0], 16)
                            if name and code & 0x3FF == 9:
                                found[name] = code
                    except (OSError, ValueError):
                        continue
        except OSError:
            continue
    if not found:
        return []
    # 当目标地区没有语音包时选单一替代口音，并通过音色列表说明实际选择。
    accent = target if target in found.values() else min(found.values())
    fallback = {0x409: "改用美音", 0x809: "改用英音"}.get(accent, "改用其他英语口音")
    return [_entry(name, name, "" if accent == target else fallback)
            for name in sorted(found) if found[name] == accent]


def voices_for(engine: str, lang: str, data_dir: str = "") -> list[dict[str, str]]:
    """列出当前安装的引擎、语音包与口音支持的声音。"""
    gb = lang.lower().replace("_", "-") == "en-gb"
    if engine == "edge" and models.edge_tts_available():
        accent = "en-GB" if gb else "en-US"
        return [_entry(f"{accent}-{name}Neural", name, "男声" if i % 2 else "女声")
                for i, name in enumerate(_EDGE_NAMES[accent])]
    if engine in ("kokoro", "piper"):
        mgr = models.model_manager(data_dir)
        if not mgr.is_installed(engine) or not models.runtime_installed(engine):
            return []
        if engine == "piper":
            name = "alba" if gb else "lessac"
            return [_entry(f"en_{'GB' if gb else 'US'}-{name}-medium.onnx", name.title())]
        path = os.path.join(mgr.model_dir(engine), "voices-v1.0.bin")
        try:
            names = _kokoro_names(path, os.stat(path).st_mtime_ns)
        except (OSError, zipfile.BadZipFile):
            return []
        # 保持旧版首选音色，第二个角色优先选择另一种声音。
        prefix = "b" if gb else "a"
        defaults = ("bf_emma", "bm_george") if gb else ("af_heart", "am_michael")
        keys = sorted((n for n in names if n.startswith(prefix)),
                      key=lambda n: (defaults.index(n) if n in defaults else 2, n))
        return [_entry(n, n[3:].title(), "男声" if n[1] == "m" else "女声") for n in keys]
    if engine == "sapi":
        return _sapi_voices(gb)
    if engine == "offline":
        return [_entry("offline", "本地离线语音")]
    return []
