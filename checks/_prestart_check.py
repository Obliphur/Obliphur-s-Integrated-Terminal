# -*- coding: utf-8 -*-
"""提前启动逻辑 + 弹窗状态机自检（零 Tkinter）。"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("prestart_check")

import config
config.UI_SCALE = 1.0

import audiomute
import prestart
import window_guard
from pages.prestart_dialog import PrestartDialog

apps = [
    {"name": "Alpha", "exe": "alpha.exe", "launch": r"C:\a\Alpha.lnk", "running": False},
    {"name": "Beta", "exe": "beta.exe", "launch": r"C:\a\Beta.lnk", "running": True},
    {"name": "Gamma", "exe": "gamma.exe", "launch": "", "running": True},
    {"name": "Delta", "exe": "delta.exe", "launch": r"C:\a\Delta.lnk", "running": False},
]
got = []
dlg = PrestartDialog(None, apps, got.append, limit=2, open_window=False)
assert len(dlg.shown) == 4 and dlg.picked == []

dlg.toggle("alpha.exe")
dlg.toggle("beta.exe")
assert dlg.picked == ["alpha.exe", "beta.exe"]
assert [a["name"] for a in dlg._selected()] == ["Alpha", "Beta"]

dlg.toggle("gamma.exe")
assert dlg.picked == ["beta.exe", "gamma.exe"]
dlg.toggle("gamma.exe")
assert dlg.picked == ["beta.exe"]

dlg._filter("gam")
assert len(dlg.shown) == 1 and dlg.shown[0]["name"] == "Gamma"
dlg._filter("")
assert len(dlg.shown) == 4

dlg.remove("beta.exe")
assert "Beta" not in [a["name"] for a in dlg.apps] and dlg.picked == []
assert len(dlg.shown) == 3

dlg.toggle("alpha.exe")
dlg.toggle("delta.exe")
dlg._ok()
assert len(got) == 1 and [a["name"] for a in got[0]] == ["Alpha", "Delta"]

got2 = []
dlg2 = PrestartDialog(None, apps, got2.append, limit=2, open_window=False)
dlg2.close()
assert got2 == []

_tmp = tempfile.mkdtemp(prefix="oit_prestart_")
_exe = os.path.join(_tmp, "Demo Game.exe")
open(_exe, "w").close()
_setup = os.path.join(_tmp, "setup.exe")
open(_setup, "w").close()

item = prestart.program_from_path(_exe)
assert item and item["name"] == "Demo Game" and item["exe"] == "demo game.exe"
assert prestart.program_from_path(_setup) is None
assert prestart.program_from_path(os.path.join(_tmp, "x.txt")) is None
assert prestart.program_from_path(os.path.join(_tmp, "missing.exe")) is None

got3 = []
dlg3 = PrestartDialog(None, [apps[0]], got3.append, limit=2, open_window=False)
dlg3.add_item(item)
assert len(dlg3.shown) == 2 and dlg3.picked == []
dlg3.toggle("demo game.exe")
dlg3.add_item(item)
assert len(dlg3.shown) == 2 and dlg3.picked == ["demo game.exe"]
dlg3.toggle("alpha.exe")
other = os.path.join(_tmp, "Third App.exe")
open(other, "w").close()
dlg3.add_item(prestart.program_from_path(other))
dlg3.toggle("third app.exe")
dlg3._ok()
assert len(got3) == 1 and {a["exe"] for a in got3[0]} == {"alpha.exe", "third app.exe"}

# 2. Prestart 纯逻辑
state = {"hidden": set(), "shown": [], "muted": []}
windows = [
    {"hwnd": 101, "pid": 10, "visible": True, "title": "main"},
    {"hwnd": 102, "pid": 10, "visible": False, "title": "tray"},
    {"hwnd": 103, "pid": 11, "visible": True, "title": "child popup"},
    {"hwnd": 104, "pid": 99, "visible": True, "title": "unrelated"},
    {"hwnd": 105, "pid": 10, "visible": True, "title": "minimized"},
]
procs = [(10, 0, "demo.exe"), (11, 10, "helper.exe"), (99, 0, "other.exe")]
window_guard.list_processes_full = lambda: list(procs)
window_guard.list_top_windows = lambda: [dict(w) for w in windows]
window_guard.is_iconic = lambda hwnd: hwnd == 105
window_guard.window_alive = lambda hwnd: True
window_guard.hide_window = lambda hwnd: state["hidden"].add(hwnd) or True
window_guard.show_window = lambda hwnd: state["shown"].append(hwnd) or True
audiomute.set_muted = lambda pids, muted: state["muted"].append((set(pids), bool(muted))) or len(pids)

ps = prestart.Prestart()
assert ps.start([{"name": "Demo", "exe": "demo.exe", "launch": "", "running": True}]) == []
assert ps.in_grace and ps.pids == {10, 11}
ps.grace_until = 0.0
ps.step()
assert state["hidden"] == {101, 103} and state["muted"][-1] == ({10, 11}, True)
windows.append({"hwnd": 106, "pid": 11, "visible": True, "title": "late child"})
ps.step()
assert state["hidden"] == {101, 103, 106}
ps.stop()
assert set(state["shown"]) == {101, 103, 106} and state["muted"][-1][1] is False

ps2 = prestart.Prestart()
ps2.marked = {"demo.exe", "helper.exe"}
ps2.active = True
assert ps2.exe_names() == {"demo.exe", "helper.exe"}
ps2.stop()
assert ps2.exe_names() == set()

ps4 = prestart.Prestart()
ps4.start([{"name": "Demo", "exe": "demo.exe", "launch": "", "running": True}])
ps4.grace_until = 0.0
ps4.step()
ps4.park()
ps4.stop()
assert ps4.resume_last() and not ps4.in_grace and ps4.hidden
ps4.drop_last()
ps4.stop()
assert ps4.resume_last() is False

shutil.rmtree(_tmp, ignore_errors=True)
print("prestart check OK")
