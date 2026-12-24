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

import tempstore
from course import english_tts_models as _tts_models

_TTS_LOCK = threading.Lock()
_SAPI_RETRY_AT = 0.0
_EDGE_RETRY_AT = 0.0
_MAX_TTS_CHARS = 1000
_MAX_CACHE_FILES = 160

_KOKORO_CACHE: dict[str, object] = {}
_PIPER_CACHE: dict[str, object] = {}


def _cache_dir() -> str:
    # 放在 tempstore 的 misc/eng_tts（归属标准 SUBDIRS，享 24h 清理策略）
    return tempstore.path("misc", "eng_tts")


def _prune_cache(directory: str) -> None:
    try:
        entries = [
            os.path.join(directory, fn)
            for fn in os.listdir(directory)
            if fn.endswith((".wav", ".mp3"))
        ]
        if len(entries) <= _MAX_CACHE_FILES:
            return
        entries.sort(key=lambda p: os.path.getmtime(p))
        for old in entries[:-_MAX_CACHE_FILES]:
            try:
                os.remove(old)
            except OSError:
                pass
    except OSError:
        pass


def _cache_path(text: str, lang: str, rate: float, engine: str = "sapi", voice: str = "", ext: str = ".wav") -> str:
    if engine == "sapi" and not voice and ext == ".wav":
        key = hashlib.sha256(f"{lang}|{rate:.2f}|{text}".encode("utf-8")).hexdigest()[:24]
        return os.path.join(_cache_dir(), f"speech_{key}.wav")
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
    with _TTS_LOCK:
        if kind in (None, "kokoro"):
            _KOKORO_CACHE.clear()
        if kind in (None, "piper"):
            _PIPER_CACHE.clear()


# ---------- 1. Edge 在线神经语音（免 Key） ----------

def _edge_voice(lang: str) -> str:
    return "en-GB-SoniaNeural" if _is_gb(lang) else "en-US-AriaNeural"


def _edge_rate_str(rate: float) -> str:
    pct = max(-50, min(100, int(round((rate - 1.0) * 100))))
    return f"{pct:+d}%"


def _synth_via_edge(text: str, lang: str, rate: float) -> bytes | None:
    if not _tts_models.edge_tts_available():
        return None
    import urllib.request
    import edge_tts  # type: ignore

    voice = _edge_voice(lang)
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

        def _thread_entry(proxy: str | None = px) -> None:
            try:
                result.append(asyncio.run(asyncio.wait_for(_run(proxy), timeout=12.0)))
            except Exception as exc:
                err.append(exc)

        th = threading.Thread(target=_thread_entry, daemon=True)
        th.start()
        th.join(timeout=14.0)
        if not th.is_alive() and not err and result and len(result[0]) > 256:
            return result[0]
    return None


# ---------- 2. Kokoro 本地神经语音 ----------

def _kokoro_voice(lang: str) -> str:
    return "bf_emma" if _is_gb(lang) else "af_heart"


def _synth_via_kokoro(text: str, lang: str, rate: float, data_dir: str = "") -> bytes | None:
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
        voice = _kokoro_voice(lang)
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

def _piper_model_name(lang: str) -> str:
    return "en_GB-alba-medium.onnx" if _is_gb(lang) else "en_US-lessac-medium.onnx"


def _synth_via_piper(text: str, lang: str, rate: float, data_dir: str = "") -> bytes | None:
    mgr = _tts_models.model_manager(data_dir)
    if not (mgr.is_installed("piper") and _tts_models.runtime_installed("piper")):
        return None
    mdir = mgr.model_dir("piper")
    model_path = os.path.join(mdir, _piper_model_name(lang))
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


def _pick_com_voice(speaker, lang: str):
    target = (lang or "en-US").lower().replace("_", "-")
    lang_code = "809" if "gb" in target else "409"
    voices = speaker.GetVoices()
    fallback_en = None
    for i in range(voices.Count):
        v = voices.Item(i)
        desc = ""
        try:
            desc = str(v.GetDescription() or "").lower()
        except Exception:
            pass
        try:
            lid = str(v.GetAttribute("Language") or "").lower()
        except Exception:
            lid = ""
        if lang_code in lid or target in desc:
            return v
        if fallback_en is None and ("english" in desc or "409" in lid or "809" in lid or "en-" in desc):
            fallback_en = v
    return fallback_en


def _synth_via_com(text: str, lang: str, rate: float, out_path: str) -> bool:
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
        voice = _pick_com_voice(speaker, lang)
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


def _synth_via_powershell(text: str, lang: str, rate: float, out_path: str) -> bool:
    if sys.platform != "win32":
        return False
    ps_script = (
        "$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$lang = $env:OIT_TTS_LANG; "
        "$rate = [int]$env:OIT_TTS_RATE; "
        "$text = $env:OIT_TTS_TEXT; "
        "$out = $env:OIT_TTS_OUT; "
        "$voices = $s.GetInstalledVoices() | Where-Object { $_.Enabled }; "
        "$pick = $voices | Where-Object { $_.VoiceInfo.Culture.Name -ieq $lang } | Select-Object -First 1; "
        "if (-not $pick) { $pick = $voices | Where-Object { $_.VoiceInfo.Culture.TwoLetterISOLanguageName -ieq 'en' } | Select-Object -First 1 }; "
        "if (-not $pick) { exit 2 }; $s.SelectVoice($pick.VoiceInfo.Name); "
        "$s.Rate = $rate; "
        "$s.SetOutputToWaveFile($out); "
        "$s.Speak($text); "
        "$s.Dispose();"
    )
    env = os.environ.copy()
    env["OIT_TTS_LANG"] = str(lang or "en-US")
    env["OIT_TTS_RATE"] = str(_sapi_rate(rate))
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


def synthesize_english_audio(
    text: str,
    lang: str = "en-US",
    rate: float = 1.0,
    *,
    engine: str | None = None,
    data_dir: str = "",
) -> tuple[bytes, str, str]:
    """按当前选择的引擎链合成英语语音，返回 (audio_bytes, mime, used_engine)。"""
    global _SAPI_RETRY_AT, _EDGE_RETRY_AT
    clean = " ".join(str(text or "").replace("\x00", "").split())[:_MAX_TTS_CHARS]
    if not clean:
        raise ValueError("empty text")
    lang = str(lang or "en-US")
    rate = _clamp_rate(rate)
    mgr = _tts_models.model_manager(data_dir)
    mgr.set_reset_callback(reset_loaded_models)
    selected = str(engine).strip().lower() if engine is not None else mgr.selected_engine()
    order = _engine_order(selected, data_dir)

    with _TTS_LOCK:
        for eng in order:
            if eng == "edge":
                voice = _edge_voice(lang)
                path = _cache_path(clean, lang, rate, engine="edge", voice=voice, ext=".mp3")
                if _has_audio(path):
                    with open(path, "rb") as fh:
                        return fh.read(), "audio/mpeg", "edge"
                if time.monotonic() >= _EDGE_RETRY_AT:
                    data = _synth_via_edge(clean, lang, rate)
                    if data:
                        _write_cache(path, data)
                        return data, "audio/mpeg", "edge"
                    _EDGE_RETRY_AT = time.monotonic() + 60
                continue

            if eng == "kokoro":
                voice = _kokoro_voice(lang)
                path = _cache_path(clean, lang, rate, engine="kokoro", voice=voice, ext=".wav")
                if _has_audio(path):
                    with open(path, "rb") as fh:
                        return fh.read(), "audio/wav", "kokoro"
                data = _synth_via_kokoro(clean, lang, rate, data_dir)
                if data:
                    _write_cache(path, data)
                    return data, "audio/wav", "kokoro"
                continue

            if eng == "piper":
                voice = _piper_model_name(lang)
                path = _cache_path(clean, lang, rate, engine="piper", voice=voice, ext=".wav")
                if _has_audio(path):
                    with open(path, "rb") as fh:
                        return fh.read(), "audio/wav", "piper"
                data = _synth_via_piper(clean, lang, rate, data_dir)
                if data:
                    _write_cache(path, data)
                    return data, "audio/wav", "piper"
                continue

            if eng == "sapi" and sys.platform == "win32":
                path = _cache_path(clean, lang, rate)
                if _has_audio(path):
                    with open(path, "rb") as fh:
                        return fh.read(), "audio/wav", "sapi"
                tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
                try:
                    data = None
                    if time.monotonic() >= _SAPI_RETRY_AT:
                        for synth in (_synth_via_com, _synth_via_powershell):
                            if synth(clean, lang, rate, tmp):
                                with open(tmp, "rb") as fh:
                                    data = fh.read()
                                break
                        else:
                            _SAPI_RETRY_AT = time.monotonic() + 60
                    if data is not None:
                        _write_cache(path, data)
                        return data, "audio/wav", "sapi"
                finally:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

        # 最终离线共振峰兜底（仅 Windows 附带 english.exe）
        if sys.platform != "win32":
            raise RuntimeError("English speech is unavailable on this platform")
        offline_path = _cache_path(clean, lang, rate) + ".offline.wav"
        if _has_audio(offline_path):
            with open(offline_path, "rb") as fh:
                return fh.read(), "audio/wav", "offline"
        data = _offline_wav(clean, rate)
        _write_cache(offline_path, data)
        return data, "audio/wav", "offline"


def synthesize_english_wav(text: str, lang: str = "en-US", rate: float = 1.0) -> bytes:
    """兼容旧接口：始终返回 WAV 字节（跳过 MP3 的 Edge 引擎）。"""
    data, mime, _ = synthesize_english_audio(text, lang=lang, rate=rate, engine="sapi")
    if mime != "audio/wav":
        raise RuntimeError("unexpected non-wav speech output")
    return data
