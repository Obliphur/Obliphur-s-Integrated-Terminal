"""音效设置、草稿、播放回退与小窗口标签布局的自检，不播放真实音频。"""
import os
import sys
import wave
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("sound_check")

import config
import sound_effects as effects
from settings_manager import SettingsManager, page_specs
from pages.settings_page import SettingsPage


folder = tempstore.mkdtemp("sound")
settings_path = os.path.join(folder, "settings.json")
sm = SettingsManager(settings_path)
assert {s["key"] for s in page_specs("sound")[0]} == set(effects.EVENTS)
assert "CHIME_WAV" not in {s["key"] for s in page_specs("log")[0]}
for key in effects.EVENTS:
    assert sm.stage(key, "__silent__")[0] == "instant"
    assert not sm.is_staged(key)
loaded = SettingsManager(settings_path)
assert all(loaded.value(key) == "__silent__" for key in effects.EVENTS)
assert sm.stage("DAMAGE_SOUND", "__wood__")[0] == "instant"
assert sm.value("COMM_SOUND") == "__silent__"

# 每种内置音色都有可播放的文件；新增 WAV 在双端保持一致。
for value, _label in effects.CHOICES:
    if value == "__silent__":
        assert not effects.resolve("CHIME_WAV", value, folder)
        continue
    assert os.path.isfile(effects.resolve("CHIME_WAV", value, folder)), value
for name in ("bell", "rise", "fall", "wood", "sparkle"):
    path = config.asset_path("sounds", f"effect_{name}.wav")
    with wave.open(path) as audio:
        assert audio.getnchannels() == 1 and audio.getsampwidth() == 2
        assert 0.1 < audio.getnframes() / audio.getframerate() < 3
    android = config.asset_path("Android version", "app", "src", "main", "res", "raw", f"effect_{name}.wav")
    with open(path, "rb") as a, open(android, "rb") as b:
        assert a.read() == b.read()

# 静音完全跳过播放；自选文件失效时回退到该事件默认音效。
with patch("app.app_base._play_audio_file", side_effect=[False, True]) as play:
    assert effects.play("CHIME_WAV", folder, "__silent__") is None
    play.assert_not_called()
    thread = effects.play("COMM_SOUND", folder, os.path.join(folder, "missing.mp3"))
    thread.join(5)
    assert not thread.is_alive() and play.call_count == 2
    assert play.call_args.args[0].endswith("comm_ping.wav")

previews = []
page = SettingsPage(None, sm, data_dir=folder, on_sound=previews.append)
page.show_tab("sound")
model = page.web_model()
assert any((t[0] if isinstance(t, (tuple, list)) else t.get("key")) == "sound" for t in model.get("tabs", [])), model.get("tabs")
with patch("sound_effects.play"):
    page.web_action({"type": "command", "id": "sound.preview.COMM_SOUND"})
with patch("win32_dialogs.open_file", return_value=os.path.join(folder, "my_sound.wav")):
    page.web_action({"type": "change", "id": "setting.COMM_SOUND", "value": "__sparkle__"})
print("sound settings check OK")
