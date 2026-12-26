# -*- coding: utf-8 -*-
"""设置 → 日常页与 Web SettingsModel 回归检查（零 Tkinter）。"""
import json
import os
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("daily_ui_check")

import config
config.UI_SCALE = 1.0
import settings_manager as SM
import ui_motion
from devsync.devsync_util import LOCAL_SETTINGS
from pages.settings_page import web_model
from pages.web_page import WebPageAdapter

sm = SM.SettingsManager(os.path.join(tempfile.mkdtemp(), "settings.json"))
web = WebPageAdapter(
    None,
    lambda p: web_model.SettingsModel(p, sm, data_dir=tempfile.mkdtemp()),
    model=lambda p: web_model.SettingsModel(p, sm, data_dir=tempfile.mkdtemp()),
    renderer=web_model,
)
web.show()
assert not web._delegate.winfo_children()


def send(op, key, value=""):
    return web._handle_action(dict(type=op, id=key, value=value))


assert send("tab", "daily")["ok"]
assert not send("save", "daily", {"THEME": "classic"})["ok"]
assert not send("save", "net", {"SLEEP_MON": "23:15"})["ok"]

with patch("toast.warn") as warn, patch("toast.success"):
    send("save", "daily", {"SLEEP_MON": "25:66"})
    assert warn.called and not sm.is_staged("SLEEP_MON")
    assert send("save", "daily", {"SLEEP_MON": "23:30"})["ok"]
    assert sm.is_staged("SLEEP_MON") or sm.ui_number("SLEEP_MON") == "23:30"
    send("cancel", "SLEEP_MON")

keys = [f"SLEEP_{d}" for d in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")]
for key in ("basic", "timer", "log", "window", "daily", "sound", "net", "floating"):
    state = send("tab", key)["state"]
    assert state["model"]["tab"] == key and "tree" not in state
    json.dumps(state)
    fields = {r["id"]: r for r in state["model"]["fields"]}
    if key == "daily":
        assert fields["BEHAVIOR_MODE"]["group"] == "options"
        assert [k for k, r in fields.items() if r["group"] == "sleep"] == keys
    elif key == "net":
        assert fields["COOLDOWN"]["group"] == "numbers"
        assert [k for k, r in fields.items() if r["group"] == "weekday"] == list(config.WEEKDAY_KEYS)
    elif key == "sound":
        chime = fields["CHIME_WAV"]
        assert chime["value"] == "__builtin__" and chime["value"] in dict(chime["options"])

web.hide()
web.destroy()

assert "REDUCE_MOTION" in LOCAL_SETTINGS
assert sm.stage("REDUCE_MOTION", 1)[0] == "instant" and ui_motion.reduced()
assert sm.stage("REDUCE_MOTION", 0)[0] == "instant"
print("daily settings page check OK")
