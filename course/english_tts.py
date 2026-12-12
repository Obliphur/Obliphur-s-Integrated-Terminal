# -*- coding: utf-8 -*-
"""英语课程离线 TTS 合成：使用 Windows 内置 SAPI 生成 WAV 并缓存到 tempstore。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading

import tempstore

_TTS_LOCK = threading.Lock()


def _cache_path(text: str, lang: str, rate: float) -> str:
    key = hashlib.sha256(f"{lang}|{rate:.2f}|{text}".encode("utf-8")).hexdigest()[:24]
    # tempstore.path 会创建目录，不能把 WAV 文件名交给它；避开旧版同名目录。
    return os.path.join(tempstore.path("eng_tts"), f"speech_{key}.wav")


def _has_audio(path: str) -> bool:
    """排除合成失败后只剩文件头的空 WAV。"""
    if not os.path.isfile(path) or os.path.getsize(path) <= 46:
        return False
    with open(path, "rb") as fh:
        header = fh.read(12)
    return header[:4] == b"RIFF" and header[8:] == b"WAVE"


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
    pythoncom.CoInitialize()
    try:
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        voice = _pick_com_voice(speaker, lang)
        if voice is not None:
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
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _synth_via_powershell(text: str, lang: str, rate: float, out_path: str) -> bool:
    if sys.platform != "win32":
        return False
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$lang = $env:OIT_TTS_LANG; "
        "$rate = [int]$env:OIT_TTS_RATE; "
        "$text = $env:OIT_TTS_TEXT; "
        "$out = $env:OIT_TTS_OUT; "
        "$voices = $s.GetInstalledVoices() | Where-Object { $_.Enabled }; "
        "$pick = $voices | Where-Object { $_.VoiceInfo.Culture.Name -ieq $lang } | Select-Object -First 1; "
        "if (-not $pick) { $pick = $voices | Where-Object { $_.VoiceInfo.Culture.TwoLetterISOLanguageName -ieq 'en' } | Select-Object -First 1 }; "
        "if ($pick) { $s.SelectVoice($pick.VoiceInfo.Name) }; "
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


def synthesize_english_wav(text: str, lang: str = "en-US", rate: float = 1.0) -> bytes:
    """将英文文本合成为 WAV 字节流（带磁盘缓存）；非 Windows 或无语音引擎时抛出 RuntimeError。"""
    clean = " ".join(str(text or "").split()).strip()
    if not clean:
        raise ValueError("empty text")
    if sys.platform != "win32":
        raise RuntimeError("Windows SAPI TTS is unavailable on this platform")
    out_path = _cache_path(clean, lang or "en-US", float(rate or 1.0))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with _TTS_LOCK:
        if _has_audio(out_path):
            with open(out_path, "rb") as f:
                return f.read()
        tmp_path = f"{out_path}.{os.getpid()}.part"
        ok = _synth_via_powershell(clean, lang, rate, tmp_path)
        if not ok:
            ok = _synth_via_com(clean, lang, rate, tmp_path)
        if not ok:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise RuntimeError("SAPI speech synthesis failed")
        with open(tmp_path, "rb") as f:
            data = f.read()
        for _ in range(5):
            try:
                os.replace(tmp_path, out_path)
                break
            except PermissionError:
                import time
                time.sleep(0.05)
        return data
