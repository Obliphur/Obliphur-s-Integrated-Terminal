# -*- coding: utf-8 -*-
"""桌面端真实钢琴音源采样管理（按需下载 FluidR3_GM 钢琴采样 MP3，供课程 WebView 低延迟播放）。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import threading

import config
import updater

_BASE_URL = "https://raw.githubusercontent.com/gleitz/midi-js-soundfonts/gh-pages/FluidR3_GM/acoustic_grand_piano-mp3"
_ALLOWED_HOSTS = frozenset({"raw.githubusercontent.com"})
_MAX_SAMPLE_BYTES = 512 * 1024

# 每隔 3 半音采样（C2=36 到 C7=96），共 21 个音，总大小约 2~3 MB，覆盖全部钢琴常用音域
SAMPLE_NOTES: tuple[tuple[int, str], ...] = (
    (36, "C2"), (39, "Eb2"), (42, "Gb2"), (45, "A2"),
    (48, "C3"), (51, "Eb3"), (54, "Gb3"), (57, "A3"),
    (60, "C4"), (63, "Eb4"), (66, "Gb4"), (69, "A4"),
    (72, "C5"), (75, "Eb5"), (78, "Gb5"), (81, "A5"),
    (84, "C6"), (87, "Eb6"), (90, "Gb6"), (93, "A6"),
    (96, "C7"),
)

_NOTE_MAP: dict[int, str] = dict(SAMPLE_NOTES)
_LOCK = threading.Lock()
_STATE = {
    "downloading": False,
    "progress": 0,
    "error": "",
}


def samples_dir() -> str:
    return os.path.join(config.app_data_dir(), "piano_samples")


def sample_path(midi: int) -> str | None:
    try:
        m = int(midi)
    except (TypeError, ValueError):
        return None
    if m not in _NOTE_MAP:
        return None
    p = os.path.join(samples_dir(), f"{m}.mp3")
    if os.path.isfile(p) and os.path.getsize(p) > 256:
        return p
    return None


def installed_midis() -> list[int]:
    return [m for m, _ in SAMPLE_NOTES if sample_path(m) is not None]


def piano_samples_status() -> dict:
    have = installed_midis()
    total = len(SAMPLE_NOTES)
    with _LOCK:
        downloading = _STATE["downloading"]
        progress = _STATE["progress"]
        error = _STATE["error"]
    return {
        "installed": len(have) == total,
        "count": len(have),
        "total": total,
        "downloading": downloading,
        "progress": 100 if len(have) == total else progress,
        "error": error,
        "sample_midis": have,
    }


def install_piano_samples(on_update=None) -> bool:
    """在后台线程按需下载钢琴采样包；已在下载或已安装时直接返回 False。"""
    with _LOCK:
        if _STATE["downloading"]:
            return False
        if len(installed_midis()) == len(SAMPLE_NOTES):
            return False
        _STATE["downloading"] = True
        _STATE["progress"] = 0
        _STATE["error"] = ""

    def _notify():
        if callable(on_update):
            try:
                on_update(piano_samples_status())
            except Exception:
                pass

    def _run():
        target_dir = samples_dir()
        try:
            os.makedirs(target_dir, exist_ok=True)
            total = len(SAMPLE_NOTES)
            done_count = 0
            count_lock = threading.Lock()

            def _fetch_one(midi: int, name: str) -> None:
                dest = os.path.join(target_dir, f"{midi}.mp3")
                if not (os.path.isfile(dest) and os.path.getsize(dest) > 256):
                    url = f"{_BASE_URL}/{name}.mp3"
                    updater.download_file(
                        url,
                        dest,
                        allowed_hosts=_ALLOWED_HOSTS,
                        max_download=_MAX_SAMPLE_BYTES,
                        workers=1,
                    )

            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = [pool.submit(_fetch_one, midi, name) for midi, name in SAMPLE_NOTES]
                for fut in as_completed(futures):
                    fut.result()
                    with count_lock:
                        done_count += 1
                        pct = int(round(done_count * 100 / total))
                    with _LOCK:
                        _STATE["progress"] = pct
                    _notify()
            manifest = os.path.join(target_dir, "manifest.json")
            with open(manifest, "w", encoding="utf-8") as f:
                json.dump({"source": _BASE_URL, "notes": [m for m, _ in SAMPLE_NOTES]}, f)
            with _LOCK:
                _STATE["progress"] = 100
                _STATE["error"] = ""
        except Exception as exc:
            with _LOCK:
                _STATE["error"] = str(exc)
        finally:
            with _LOCK:
                _STATE["downloading"] = False
            _notify()

    threading.Thread(target=_run, name="oit-piano-samples", daemon=True).start()
    return True
