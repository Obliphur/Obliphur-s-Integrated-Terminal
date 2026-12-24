# -*- coding: utf-8 -*-
"""英语课程多引擎语音合成：支持 Edge 在线神经语音、Kokoro/Piper 本地神经模型、Windows SAPI 与离线共振峰兜底。"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import subprocess
import sys
import textwrap
import threading
import time
import unicodedata
import wave
from concurrent.futures import Future

import tempstore
from course import english_tts_models as _tts_models
from course.english_tts_voices import voices_for

_ENGINE_LOCKS = {e: threading.Lock() for e in ("kokoro", "piper", "sapi", "offline")}
_ENGINE_LOCKS["edge"] = threading.BoundedSemaphore(2)
_PENDING_LOCK = threading.Lock()
_PENDING: dict[str, Future] = {}
_PRUNE_LOCK = threading.Lock()
_SAPI_RETRY_AT = 0.0
_EDGE_RETRY_AT = 0.0
_MAX_TTS_CHARS = 1000
_MAX_CACHE_FILES = 3000
_MAX_CACHE_BYTES = 256 * 1024 * 1024

_KOKORO_CACHE: dict[str, object] = {}
_PIPER_CACHE: dict[str, object] = {}


def _cache_dir() -> str:
    # 放在 tempstore 的 misc/eng_tts（归属标准 SUBDIRS，享 24h 清理策略）
    return tempstore.path("misc", "eng_tts")


def _prune_cache(directory: str) -> None:
    if not _PRUNE_LOCK.acquire(blocking=False):
        return
    try:
        entries = []
        with os.scandir(directory) as directory_entries:
            for item in directory_entries:
                if not item.name.endswith((".wav", ".mp3")):
                    continue
                try:
                    stat = item.stat()
                    entries.append((stat.st_mtime, item.path, stat.st_size))
                except OSError:
                    continue
        total = sum(entry[2] for entry in entries)
        if len(entries) <= _MAX_CACHE_FILES and total <= _MAX_CACHE_BYTES:
            return
        for index, (_, path, size) in enumerate(sorted(entries)):
            if len(entries) - index <= _MAX_CACHE_FILES and total <= _MAX_CACHE_BYTES:
                break
            try:
                os.remove(path)
                total -= size
            except OSError:
                pass
    except OSError:
        pass
    finally:
        _PRUNE_LOCK.release()


def _cache_path(text: str, lang: str, rate: float, engine: str = "sapi", voice: str = "", ext: str = ".wav") -> str:
    if engine == "sapi" and not voice and ext == ".wav":
        voices = voices_for(engine, lang)
        voice = voices[0]["id"] if voices else ""
    key = hashlib.sha256(f"{engine}|{voice}|{lang}|{rate:.2f}|{text}".encode("utf-8")).hexdigest()[:24]
    return os.path.join(_cache_dir(), f"speech_{engine}_{key}{ext}")


def _has_audio(path: str) -> bool:
    """排除合成失败后只剩文件头的空 WAV 或空 MP3。"""
    try:
        if path.endswith(".mp3"):
            return os.path.isfile(path) and os.path.getsize(path) > 256
        with wave.open(path, "rb") as audio:
            frames = audio.getnframes()
            return frames > 0 and len(audio.readframes(frames)) == frames * audio.getnchannels() * audio.getsampwidth()
    except (OSError, EOFError, wave.Error):
        return False


def _clamp_rate(rate: float) -> float:
    try:
        r = float(rate if rate is not None else 1.0)
    except (TypeError, ValueError):
        r = 1.0
    if not (0.25 <= r <= 4.0):
        r = 1.0
    return r


def _is_gb(lang: str) -> bool:
    return "gb" in (lang or "en-US").lower().replace("_", "-")


def reset_loaded_models(kind: str | None = None) -> None:
    """清空内存中的本地 TTS 模型会话，使重装或卸载立即生效。"""
    for engine, cache in (("kokoro", _KOKORO_CACHE), ("piper", _PIPER_CACHE)):
        if kind in (None, engine):
            with _ENGINE_LOCKS[engine]:
                cache.clear()


# ---------- 1. Edge 在线神经语音（免 Key） ----------

def _edge_rate_str(rate: float) -> str:
    pct = max(-50, min(100, int(round((rate - 1.0) * 100))))
    return f"{pct:+d}%"


def _synth_via_edge(text: str, voice: str, rate: float) -> bytes | None:
    if not _tts_models.edge_tts_available():
        return None
    import urllib.request
    import edge_tts  # type: ignore

    rate_str = _edge_rate_str(rate)
    proxies_map = urllib.request.getproxies()
    proxy_url = str(proxies_map.get("https") or proxies_map.get("http") or "").strip()
    if proxy_url and "://" not in proxy_url:
        proxy_url = "http://" + proxy_url
    proxy_candidates: list[str | None] = [proxy_url, None] if proxy_url else [None]

    async def _run(proxy: str | None) -> bytes:
        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate_str, proxy=proxy)
        chunks = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                chunks.extend(chunk["data"])
        return bytes(chunks)

    for px in proxy_candidates:
        result: list[bytes] = []
        err: list[Exception] = []

        def _thread_entry(proxy: str | None = px, output=result, errors=err) -> None:
            try:
                output.append(asyncio.run(asyncio.wait_for(_run(proxy), timeout=12.0)))
            except Exception as exc:
                errors.append(exc)

        th = threading.Thread(target=_thread_entry, daemon=True)
        th.start()
        th.join(timeout=14.0)
        if not th.is_alive() and not err and result and len(result[0]) > 256:
            return result[0]
    return None


# ---------- 2. Kokoro 本地神经语音 ----------

def _synth_via_kokoro(text: str, lang: str, rate: float, voice: str, data_dir: str = "") -> bytes | None:
    mgr = _tts_models.model_manager(data_dir)
    if not (mgr.is_installed("kokoro") and _tts_models.runtime_installed("kokoro")):
        return None
    mdir = mgr.model_dir("kokoro")
    model_path = os.path.join(mdir, "kokoro-v1.0.onnx")
    voices_path = os.path.join(mdir, "voices-v1.0.bin")
    try:
        import numpy as np  # type: ignore
        from kokoro_onnx import Kokoro  # type: ignore

        key = f"{model_path}|{voices_path}"
        model = _KOKORO_CACHE.get(key)
        if model is None:
            model = Kokoro(model_path, voices_path)
            _KOKORO_CACHE[key] = model
        lang_code = "en-gb" if _is_gb(lang) else "en-us"
        speed = max(0.5, min(2.0, float(rate)))
        samples, sample_rate = model.create(text, voice=voice, speed=speed, lang=lang_code)
        arr = np.asarray(samples, dtype=np.float32)
        if arr.size == 0:
            return None
        pcm = np.clip(arr, -1.0, 1.0)
        pcm16 = (pcm * 32767.0).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setparams((1, 2, int(sample_rate), 0, "NONE", "not compressed"))
            wf.writeframes(pcm16.tobytes())
        return buf.getvalue()
    except Exception:
        return None


# ---------- 3. Piper 本地神经语音 ----------

def _synth_via_piper(text: str, model_name: str, rate: float, data_dir: str = "") -> bytes | None:
    mgr = _tts_models.model_manager(data_dir)
    if not (mgr.is_installed("piper") and _tts_models.runtime_installed("piper")):
        return None
    mdir = mgr.model_dir("piper")
    model_path = os.path.join(mdir, model_name)
    cfg_path = model_path + ".json"
    if not (os.path.isfile(model_path) and os.path.isfile(cfg_path)):
        return None
    try:
        from piper.voice import PiperVoice  # type: ignore

        voice = _PIPER_CACHE.get(model_path)
        if voice is None:
            voice = PiperVoice.load(model_path, config_path=cfg_path)
            _PIPER_CACHE[model_path] = voice
        length_scale = 1.0 / max(0.5, min(2.0, float(rate)))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            try:
                from piper.config import SynthesisConfig  # type: ignore
                sc = SynthesisConfig(length_scale=length_scale)
                voice.synthesize_wav(text, wf, syn_config=sc)
            except Exception:
                voice.synthesize(text, wf, length_scale=length_scale)
        data = buf.getvalue()
        return data if len(data) > 100 else None
    except Exception:
        return None


# ---------- 4. Windows SAPI 系统语音 ----------

def _sapi_rate(rate: float) -> int:
    try:
        r = float(rate)
    except (TypeError, ValueError):
        r = 1.0
    return max(-6, min(6, int(round((r - 1.0) * 6))))


def _pick_com_voice(speaker, voice_id: str):
    voices = speaker.GetVoices()
    for i in range(voices.Count):
        token = voices.Item(i)
        try:
            if token.GetAttribute("Name") == voice_id:
                return token
        except Exception:
            continue
    return None


def _synth_via_com(text: str, rate: float, out_path: str, voice_id: str) -> bool:
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except Exception:
        return False
    com_init = False
    try:
        pythoncom.CoInitialize()
        com_init = True
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        voice = _pick_com_voice(speaker, voice_id)
        if voice is None:
            return False
        speaker.Voice = voice
        speaker.Rate = _sapi_rate(rate)
        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        stream.Open(out_path, 3, False)  # SSFMCreateForWrite = 3
        try:
            speaker.AudioOutputStream = stream
            speaker.Speak(text)
        finally:
            try:
                speaker.AudioOutputStream = None
            except Exception:
                pass
            try:
                stream.Close()
            except Exception:
                pass
            stream = None
            speaker = None
            import gc
            gc.collect()
        return _has_audio(out_path)
    except Exception:
        return False
    finally:
        if com_init:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def _synth_via_powershell(text: str, rate: float, out_path: str, voice_id: str) -> bool:
    if sys.platform != "win32":
        return False
    ps_script = (
        "$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$rate = [int]$env:OIT_TTS_RATE; "
        "$text = $env:OIT_TTS_TEXT; "
        "$out = $env:OIT_TTS_OUT; "
        "$voices = $s.GetInstalledVoices() | Where-Object { $_.Enabled }; "
        "$pick = $voices | Where-Object { $_.VoiceInfo.Name -eq $env:OIT_TTS_VOICE } | Select-Object -First 1; "
        "if (-not $pick) { exit 2 }; $s.SelectVoice($pick.VoiceInfo.Name); "
        "$s.Rate = $rate; "
        "$s.SetOutputToWaveFile($out); "
        "$s.Speak($text); "
        "$s.Dispose();"
    )
    env = os.environ.copy()
    env["OIT_TTS_RATE"] = str(_sapi_rate(rate))
    env["OIT_TTS_VOICE"] = voice_id
    env["OIT_TTS_TEXT"] = text
    env["OIT_TTS_OUT"] = out_path
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            env=env,
            capture_output=True,
            timeout=15,
            creationflags=flags,
        )
        return res.returncode == 0 and _has_audio(out_path)
    except Exception:
        return False


# ---------- 5. 本地离线共振峰合成器（最终兜底） ----------

def _offline_wav(text: str, rate: float) -> bytes:
    """无可用系统语音时，使用本地英语共振峰合成器。"""
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    text = re.sub(r"[^a-zA-Z0-9.,?!'\- ]", " ", text)
    text = re.sub(r"\d{10,}", lambda m: " ".join(m.group()), text)
    if not re.search("[a-zA-Z0-9]", text):
        raise ValueError("No English text to speak")
    lines = textwrap.wrap(text, width=240, break_on_hyphens=False)
    exe = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "third_party", "speech", "english.exe")
    if not os.path.isfile(exe):
        raise RuntimeError("系统语音不可用且本地离线语音组件缺失，请检查 Windows 英语语音包设置。")
    speed = max(60, min(160, round(100 * rate)))
    result = subprocess.run(
        [exe, str(speed)], input="\n".join(lines).encode("ascii"),
        capture_output=True, timeout=15, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if not result.stdout or not any(result.stdout):
        raise RuntimeError("Empty offline speech")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 11025, 0, "NONE", "not compressed"))
        wav.writeframes(result.stdout)
    return output.getvalue()


def _write_cache(path: str, data: bytes) -> None:
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
        _prune_cache(os.path.dirname(path))
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _engine_order(selected: str, data_dir: str = "") -> list[str]:
    mgr = _tts_models.model_manager(data_dir)
    if selected == "auto":
        order = []
        if _tts_models.edge_tts_available():
            order.append("edge")
        if mgr.is_installed("kokoro"):
            order.append("kokoro")
        if mgr.is_installed("piper"):
            order.append("piper")
        order.append("sapi")
        return order
    if selected == "sapi":
        return ["sapi"]
    return [selected, "sapi"]


def _choices(selected: str, lang: str, data_dir: str):
    for eng in _engine_order(selected, data_dir):
        choices = voices_for(eng, lang, data_dir)
        if choices:
            yield eng, choices
    if sys.platform == "win32":
        yield "offline", voices_for("offline", lang, data_dir)


def english_voice_options(lang: str = "en-US", data_dir: str = "") -> dict:
    """按引擎选择顺序列出首个已具备运行条件的音色集。"""
    selected = _tts_models.model_manager(data_dir).selected_engine()
    engine, voices = next(_choices(selected, lang, data_dir), ("", []))
    return {"engine": engine, "voices": voices}


def _read_cache(path: str) -> bytes | None:
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        if path.endswith(".mp3"):
            if len(data) <= 256:
                return None
        else:
            with wave.open(io.BytesIO(data), "rb") as audio:
                frames = audio.getnframes()
                if frames <= 0 or len(audio.readframes(frames)) != frames * audio.getnchannels() * audio.getsampwidth():
                    return None
    except (OSError, EOFError, wave.Error):
        return None
    try:
        os.utime(path, None)
    except OSError:
        pass
    return data


def _generate(eng: str, voice: str, text: str, lang: str, rate: float, data_dir: str, path: str) -> bytes | None:
    global _SAPI_RETRY_AT, _EDGE_RETRY_AT
    if eng == "edge":
        if time.monotonic() < _EDGE_RETRY_AT:
            return None
        try:
            data = _synth_via_edge(text, voice, rate)
        except (ImportError, OSError, RuntimeError):
            data = None
        if not data:
            _EDGE_RETRY_AT = time.monotonic() + 60
        return data
    if eng == "kokoro":
        return _synth_via_kokoro(text, lang, rate, voice, data_dir)
    if eng == "piper":
        return _synth_via_piper(text, voice, rate, data_dir)
    if eng == "offline":
        return _offline_wav(text, rate)
    if time.monotonic() < _SAPI_RETRY_AT:
        return None
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        for synth in (_synth_via_com, _synth_via_powershell):
            if synth(text, rate, tmp, voice):
                with open(tmp, "rb") as fh:
                    return fh.read()
        _SAPI_RETRY_AT = time.monotonic() + 60
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _cached_or_generate(path: str, engine: str, voice: str, text: str, lang: str, rate: float, data_dir: str) -> bytes | None:
    # 缓存命中不排合成队列，只有同一音频的请求共享结果。
    if data := _read_cache(path):
        return data
    with _PENDING_LOCK:
        pending = _PENDING.get(path)
        owner = pending is None
        if owner:
            pending = _PENDING[path] = Future()
    if not owner:
        return pending.result()
    try:
        data = _read_cache(path)
        if data is None:
            with _ENGINE_LOCKS[engine]:
                data = _generate(engine, voice, text, lang, rate, data_dir, path)
            if data:
                _write_cache(path, data)
        pending.set_result(data)
        return data
    except BaseException as exc:
        pending.set_exception(exc)
        raise
    finally:
        with _PENDING_LOCK:
            del _PENDING[path]


def synthesize_english_audio(
    text: str,
    lang: str = "en-US",
    rate: float = 1.0,
    *,
    engine: str | None = None,
    data_dir: str = "",
    voice: str = "",
    slot: int = 0,
) -> tuple[bytes, str, str]:
    """合成单句，返回 (audio_bytes, mime, used_engine)。引擎切换时按人物序号重新选音。"""
    clean = " ".join(str(text or "").replace("\x00", "").split())
    if not clean:
        raise ValueError("empty text")
    if len(clean) > _MAX_TTS_CHARS:
        raise ValueError(f"单次英语朗读不得超过 {_MAX_TTS_CHARS} 个字符，请先分句。")
    lang = "en-GB" if _is_gb(lang) else "en-US"
    rate = _clamp_rate(rate)
    mgr = _tts_models.model_manager(data_dir)
    mgr.set_reset_callback(reset_loaded_models)
    selected = str(engine).strip().lower() if engine is not None else mgr.selected_engine()
    for eng, choices in _choices(selected, lang, data_dir):
        ids = [item["id"] for item in choices]
        chosen = voice if voice in ids else ids[max(0, int(slot)) % len(ids)]
        ext = ".mp3" if eng == "edge" else ".wav"
        if eng == "offline":
            path = _cache_path(clean, lang, rate) + ".offline.wav"
        else:
            path = _cache_path(clean, lang, rate, engine=eng, voice=chosen, ext=ext)
        data = _cached_or_generate(path, eng, chosen, clean, lang, rate, data_dir)
        if data:
            return data, "audio/mpeg" if eng == "edge" else "audio/wav", eng
    raise RuntimeError("English speech is unavailable on this platform")


def synthesize_english_wav(text: str, lang: str = "en-US", rate: float = 1.0) -> bytes:
    """兼容旧接口：始终返回 WAV 字节（跳过 MP3 的 Edge 引擎）。"""
    data, mime, _ = synthesize_english_audio(text, lang=lang, rate=rate, engine="sapi")
    if mime != "audio/wav":
        raise RuntimeError("unexpected non-wav speech output")
    return data
