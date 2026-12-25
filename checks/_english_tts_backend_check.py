# -*- coding: utf-8 -*-
"""英语合成后端离线自检；使用占位数据，不请求在线服务或调用语音引擎。"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from course import english_tts as tts
from course.stage0.english_part2 import _DEMO_10_TEXT


def _check_voices(directory: str, manager: Mock):
    manager.selected_engine.return_value = "edge"
    us = tts.english_voice_options()
    uk = tts.english_voice_options(lang="en-GB")
    assert us["engine"] == "edge" and us["voices"][1]["id"] == "en-US-GuyNeural"
    assert uk["voices"][0]["id"] == "en-GB-SoniaNeural"
    manager.selected_engine.return_value = "piper"
    assert len(tts.english_voice_options()["voices"]) == 1
    manager.selected_engine.return_value = "kokoro"
    manager.model_dir.return_value = directory
    with zipfile.ZipFile(Path(directory) / "voices-v1.0.bin", "w") as bundle:
        for name in ("af_heart", "af_bella", "am_michael", "bf_emma", "bm_george", "jf_alpha"):
            bundle.writestr(name + ".npy", b"placeholder")
    assert [v["id"] for v in tts.english_voice_options()["voices"]] == ["af_heart", "am_michael", "af_bella"]
    assert [v["id"] for v in tts.english_voice_options("en-GB")["voices"]] == ["bf_emma", "bm_george"]
    manager.selected_engine.return_value = "auto"
    with patch.object(tts._tts_models, "edge_tts_available", return_value=False):
        assert tts.english_voice_options()["engine"] == "kokoro"
    with patch.object(tts, "_synth_via_edge", return_value=None), \
         patch.object(tts, "_synth_via_kokoro", return_value=b"placeholder") as synth, \
         patch.object(tts, "_EDGE_RETRY_AT", 0):
        result = tts.synthesize_english_audio("Test.", slot=1, voice="en-US-AriaNeural")
        assert result[2] == "kokoro" and synth.call_args.args[3] == "am_michael"


def _check_requests():
    def request(text: str, **params):
        return tts.synthesize_english_audio(text, engine="edge", **params)[0]

    def stub(text: str, voice: str, rate: float):
        return (text + voice + str(rate)).encode() * 300

    with patch.object(tts, "_synth_via_edge", side_effect=stub) as synth:
        try:
            request(_DEMO_10_TEXT + "x" * 1001)
        except ValueError as exc:
            assert "1000" in str(exc)
        else:
            raise AssertionError("超长文本不能静默截断")
        assert not synth.called
        default = request("A.")
        other = request("A.", slot=1)
        assert default != other and request("A.", voice="en-US-GuyNeural") == other
        assert request("A.", voice="en-GB-SoniaNeural") == default
        assert synth.call_count == 2
        assert request("A.", rate=0.8) != default

    entered = {name: threading.Event() for name in ("B.", "C.")}
    release = threading.Event()

    def slow(text, voice, rate):
        entered[text].set()
        assert release.wait(8)
        return stub(text, voice, rate)

    with patch.object(tts, "_synth_via_edge", side_effect=slow) as synth, ThreadPoolExecutor(5) as pool:
        try:
            first = pool.submit(request, "B.")
            assert entered["B."].wait(3)
            duplicate = pool.submit(request, "B.")
            second = pool.submit(request, "C.")
            assert entered["C."].wait(3)
            assert pool.submit(request, "A.").result(timeout=3) == default
        finally:
            release.set()
        assert first.result() == duplicate.result() != second.result()
        assert synth.call_count == 2 and not tts._PENDING


def _check_prune():
    with tempfile.TemporaryDirectory() as path, patch.object(tts, "_MAX_CACHE_FILES", 2):
        files = [Path(path, f"{i}.mp3") for i in range(3)]
        for i, file in enumerate(files):
            file.write_bytes(b"test")
            os.utime(file, (i + 10, i + 10))
        tts._prune_cache(path)
        assert [file.exists() for file in files] == [False, True, True]
        with patch.object(tts, "_MAX_CACHE_BYTES", 5):
            tts._prune_cache(path)
            assert [file.exists() for file in files] == [False, False, True]


def _check_sapi_accents():
    from contextlib import nullcontext
    from course.english_tts_voices import voices_for
    voices = {'US1': '409', 'GB1': '809', 'GB2': '809'}
    reg = Mock()
    reg.OpenKey.side_effect = lambda _, path: nullcontext(path.split('\\')[0])
    reg.QueryInfoKey.side_effect = lambda _: (len(voices),)
    reg.EnumKey.side_effect = lambda _, i: list(voices)[i]
    reg.QueryValueEx.side_effect = lambda name, key: (name if key == 'Name' else voices[name],)
    with patch.dict(sys.modules, {'winreg': reg}):
        assert [v['id'] for v in voices_for('sapi', 'en-US')] == ['US1']
        assert [v['id'] for v in voices_for('sapi', 'en-GB')] == ['GB1', 'GB2']
        del voices['US1']
        assert all('改用英音' in v['label'] for v in voices_for('sapi', 'en-US'))


def _check_partial_install():
    import io
    from types import SimpleNamespace
    from pages.settings_page.web_tools import _Commands, _Panel, _english_tts
    models = tts._tts_models
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'OIT_ENGLISH_TTS_MODELS_DIR': ''}), \
         patch.object(models, 'runtime_installed', return_value=True), \
         patch('updater._download_parallel', return_value=False), patch('updater._open_source') as source:
        def response(src):
            stream = io.BytesIO(b'abc')
            stream.headers = {'Content-Length': '3' if src['url'].endswith('.onnx') else '10000'}
            return stream
        source.side_effect = response
        mgr = models.EnglishTtsModelManager(directory)
        mgr._install_worker('kokoro')
        info = mgr.status()['models']['kokoro']
        assert info['state'] == 'error' and 'size mismatch' in info['error']
        assert info['has_files'] and not info['files_present'] and not info['installed']
        folder = Path(mgr.model_dir('kokoro'))
        assert [f.name for f in folder.iterdir()] == ['kokoro-v1.0.onnx']
        for current in (mgr, models.EnglishTtsModelManager(directory)):
            panel = _Panel()
            _english_tts(_Commands(SimpleNamespace(eng_tts_mgr=current)), panel)
            assert 'eng_tts.remove.kokoro' in panel.actions
        mgr.uninstall('kokoro')
        assert not folder.exists() and not mgr.status()['models']['kokoro']['has_files']


def _check_preview():
    from types import SimpleNamespace
    from pages.settings_page import settings_extra
    manager = Mock()
    manager.selected_engine.return_value = 'edge'
    with tempfile.TemporaryDirectory() as directory, patch('tempstore.path', return_value=directory), \
         patch.object(settings_extra, 'toast') as notice, patch('ctypes.windll', create=True) as win, \
         patch.object(tts, 'synthesize_english_audio', return_value=(b'placeholder', 'audio/wav', 'sapi')), \
         patch('threading.Thread', side_effect=lambda target, daemon: SimpleNamespace(start=target)):
        page = SimpleNamespace(eng_tts_mgr=manager, data_dir=directory, after=lambda _, fn: fn())
        send = win.winmm.mciSendStringW
        send.side_effect = [0, 0, 71, 0]
        settings_extra.ExtraSettingsMixin._preview_eng_tts(page)
        assert '改用 Windows' in notice.warn.call_args_list[0].args[0]
        assert '71' in notice.warn.call_args.args[0] and not page._eng_tts_previewing
        assert send.call_args.args[0].startswith('close ')
        send.side_effect = [0, 72]
        settings_extra.ExtraSettingsMixin._preview_eng_tts(page)
        assert '72' in notice.warn.call_args.args[0] and not page._eng_tts_previewing


def _check_runtime_repair():
    from types import SimpleNamespace
    from pages.settings_page.web_tools import _Commands, _Panel, _english_tts
    models = tts._tts_models
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'OIT_ENGLISH_TTS_MODELS_DIR': ''}), \
         patch.object(models, 'runtime_installed', return_value=False) as runtime, \
         patch('updater.download_file') as download:
        mgr = models.EnglishTtsModelManager(directory)
        for kind in ('kokoro', 'piper'):
            runtime.return_value = False
            folder = Path(mgr.model_dir(kind))
            folder.mkdir(parents=True)
            for _, filename, _ in models.MODEL_SPECS[kind]['files']:
                (folder / filename).write_bytes(b'placeholder')
            models.set_selected_engine(kind, directory)
            assert mgr.selected_engine() == 'auto' and kind not in mgr.available_engines()
            panel = _Panel()
            _english_tts(_Commands(SimpleNamespace(eng_tts_mgr=mgr)), panel)
            assert panel.actions['eng_tts.install.' + kind][0]['label'].startswith('修复依赖')
            assert 'eng_tts.remove.' + kind in panel.actions
            with patch.object(mgr, '_ensure_runtime', side_effect=lambda _: setattr(runtime, 'return_value', True)):
                mgr._install_worker(kind)
            download.assert_not_called()
            assert mgr.selected_engine() == kind and kind in mgr.available_engines()
            assert mgr.status()['models'][kind]['progress'] == 100


def main():
    _check_sapi_accents()
    _check_preview()
    _check_partial_install()
    _check_runtime_repair()
    manager = Mock()
    manager.is_installed.return_value = True
    with tempfile.TemporaryDirectory() as directory, \
         patch.object(tts, "_cache_dir", return_value=directory), \
         patch.object(tts._tts_models, "model_manager", return_value=manager), \
         patch.object(tts._tts_models, "edge_tts_available", return_value=True), \
         patch.object(tts._tts_models, "runtime_installed", return_value=True):
        _check_voices(directory, manager)
        _check_requests()
        _check_prune()
    print("English TTS backend OK")


if __name__ == "__main__":
    main()
