# -*- coding: utf-8 -*-
"""英语课程优先使用 Windows SAPI，系统语音不可用时使用随附的离线合成器。"""

from __future__ import annotations

import hashlib
import io
import re
import textwrap
import time
import unicodedata
import wave
import os
import subprocess
import sys
import threading

import tempstore

_TTS_LOCK = threading.Lock()
_SAPI_RETRY_AT = 0.0
_MAX_TTS_CHARS = 1000
_MAX_CACHE_FILES = 120


def _cache_dir() -> str:
    # 放在 tempstore 的 misc/eng_tts（归属标准 SUBDIRS，享 24h 清理策略）
    return tempstore.path("misc", "eng_tts")


def _prune_cache(directory: str) -> None:
    try:
        entries = [
            os.path.join(directory, fn)
            for fn in os.listdir(directory)
            if fn.endswith(".wav")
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


def _cache_path(text: str, lang: str, rate: float) -> str:
    key = hashlib.sha256(f"{lang}|{rate:.2f}|{text}".encode("utf-8")).hexdigest()[:24]
    return os.path.join(_cache_dir(), f"speech_{key}.wav")


def _has_audio(path: str) -> bool:
    """排除合成失败后只剩文件头的空 WAV。"""
    try:
        with wave.open(path, "rb") as audio:
            frames = audio.getnframes()
            return frames > 0 and len(audio.readframes(frames)) == frames * audio.getnchannels() * audio.getsampwidth()
    except (OSError, EOFError, wave.Error):
        return False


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


def synthesize_english_wav(text: str, lang: str = "en-US", rate: float = 1.0) -> bytes:
    """优先系统人声。系统语音暂不可用时单独缓存备用音色，稍后自动重试。"""
    global _SAPI_RETRY_AT
    clean = " ".join(str(text or "").replace("\x00", "").split())[:_MAX_TTS_CHARS]
    if not clean:
        raise ValueError("empty text")
    if sys.platform != "win32":
        raise RuntimeError("Windows speech is unavailable on this platform")
    try:
        rate = float(rate if rate is not None else 1.0)
    except (TypeError, ValueError):
        rate = 1.0
    if not (0.25 <= rate <= 4.0):
        rate = 1.0
    path = _cache_path(clean, lang or "en-US", rate)
    with _TTS_LOCK:
        if _has_audio(path):
            with open(path, "rb") as fh:
                return fh.read()
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
        try:
            data = None
            if time.monotonic() >= _SAPI_RETRY_AT:
                # 优先进程内 COM（避免每次缓存未命中都冷启动 PowerShell），不可用时再回退 PowerShell
                for synth in (_synth_via_com, _synth_via_powershell):
                    if synth(clean, lang, rate, tmp):
                        with open(tmp, "rb") as fh:
                            data = fh.read()
                        break
                else:
                    _SAPI_RETRY_AT = time.monotonic() + 60
            if data is None:
                path = path + ".offline.wav"
                if _has_audio(path):
                    with open(path, "rb") as fh:
                        return fh.read()
                data = _offline_wav(clean, rate)
                with open(tmp, "wb") as fh:
                    fh.write(data)
            try:
                os.replace(tmp, path)
                _prune_cache(os.path.dirname(path))
            except OSError:
                pass  # 缓存被占用仍可播放已合成的音频。
            return data
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
