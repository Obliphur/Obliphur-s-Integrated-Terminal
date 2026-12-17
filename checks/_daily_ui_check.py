import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("daily_ui_check")      # 临时文件放在 %TEMP%\OIT 里, 退出时整个删掉 (tempstore.py)

import os
import tempfile
import tkinter as tk

import config
config.UI_SCALE = 1.0
import settings_manager as SM
from pages.settings_page import SettingsPage

root = tk.Tk()
root.withdraw()
sm = SM.SettingsManager(os.path.join(tempfile.mkdtemp(), "settings.json"))
page = SettingsPage(root, sm, data_dir=tempfile.mkdtemp())
page.pack(fill="both", expand=True)
root.update_idletasks()

# 新的一页: 设置 → 日常
assert "daily" in page.areas, "应该多一页日常"
assert "daily" in page._tab_btns and page._tab_btns["daily"].cget("text") == "日常"

page.show_tab("daily")
page.refresh()
root.update_idletasks()
# 行为模式 (MECHANICS 21) 在最上面; 外出 / 休息的自动记录内容是固定的, 不在设置里
assert "BEHAVIOR_MODE" in page._rows, "日常页应该有行为模式"
assert page._rows["BEHAVIOR_MODE"]["var"].get() == "自由学习"
assert "OUTING_TEXT" not in page._rows and "REST_TEXT" not in page._rows
assert any(isinstance(w, tk.Label) and w.cget("text") == "🌙  睡觉时间"
           for w, _k, _t in page._i18n_widgets), "睡眠时间要有标题"
keys = [f"SLEEP_{d}" for d in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")]
for k in keys:
    assert k in page._num_rows, f"{k} 应该有填写框"
    assert page._num_rows[k]["var"].get() == "23:00", f"{k} 默认 23:00"
    assert page._num_rows[k]["name"].cget("text") in ("周一", "周二", "周三", "周四",
                                                       "周五", "周六", "周日")

# 填 HH:MM: 提交后进入冷静期排队, 当前值还是 23:00
row = page._num_rows["SLEEP_MON"]
row["var"].set("22:30")
status, _ = page._stage_num("SLEEP_MON", quiet=True)
assert status == "staged"
assert sm.pending["SLEEP_MON"]["value"] == 1350
assert row["var"].get() == "23:00", "填回当前生效值"
assert row["pend"].winfo_manager() == "grid", "待生效的改动有单独一行"
assert "22:30" in row["lbl_pending"].cget("text")

# 填错: 拒绝, 排队不变
sm.cancel("SLEEP_MON")
row["var"].set("22:99")
assert page._stage_num("SLEEP_MON", quiet=True)[0] == "invalid"
assert "SLEEP_MON" not in sm.pending

# 原来联网页的星期倍率没被分组的改动弄坏
page.show_tab("net")
page.refresh()
root.update_idletasks()
for d in ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"):
    assert f"QUOTA_MULT_{d}" in page._num_rows
    assert page._num_rows[f"QUOTA_MULT_{d}"]["var"].get() == "1"

# 当前页的刷新不得读写别的标签；切回来仍保留未提交的数字。
from unittest.mock import patch
row["var"].set("22:31")
with patch.object(page, "_sync_num", wraps=page._sync_num) as sync_num:
    page.refresh()
    assert all(call.args[0] in page._page_keys["net"][1] for call in sync_num.call_args_list)
page.show_tab("daily")
assert row["var"].get() == "22:31"

# 通用网页控件编号不应随兄弟节点的显隐而发生变化。
from pages.web_page import WebPageAdapter
with patch("pages.web_page.is_webview2_available", return_value=False):
    web = WebPageAdapter(root, tk.Frame)
first, second = tk.Label(web._delegate, text="标题"), tk.Entry(web._delegate)
first.pack()
second.pack()
state = web._build_state()
entry_id = state["tree"]["children"][-1]["id"]
first.pack_forget()
new = web._build_state()
assert new["revision"] > state["revision"] and new["tree"]["children"][0]["id"] == entry_id
assert web._handle_action({"type": "set", "id": entry_id, "value": "42"})["ok"]
assert second.get() == "42"
# 动效开关只影响这台设备；滚动能反向、立即定位，并接受不足一格的输入。
from types import SimpleNamespace
from pages.widgets import ScrollArea
from devsync.devsync_util import LOCAL_SETTINGS
import ui_motion
assert "REDUCE_MOTION" in LOCAL_SETTINGS and "REDUCE_MOTION" in page._page_keys["basic"][0]
win = tk.Toplevel(root)
win.geometry("240x240+5000+5000")
area = ScrollArea(win, height=180)
area.pack(fill="both", expand=True)
tk.Frame(area.inner, height=1800).pack()
root.update()
scroll = area._scroller
scroll.moveto(.4)
with patch("ui_motion.reduced", return_value=False):
    scroll.on_wheel(SimpleNamespace(delta=-120))
    first_job = scroll._scroll_job
    scroll.on_wheel(SimpleNamespace(delta=-120))
    assert first_job == scroll._scroll_job and scroll._motion[1] > scroll._motion[0]
    scroll.on_wheel(SimpleNamespace(delta=120))
    assert scroll._motion[1] < scroll._motion[0]
    scroll.moveto(.5)
    assert scroll._scroll_job is None and scroll._motion is None
    before = area.canvas.yview()[0]
    scroll.on_wheel(SimpleNamespace(delta=15))
    assert area.canvas.yview()[0] < before and scroll._motion is None
    ui_motion.fade_in(win)
    win.destroy()
assert sm.stage("REDUCE_MOTION", 1)[0] == "instant" and ui_motion.reduced()
assert sm.stage("REDUCE_MOTION", 0)[0] == "instant"
root.destroy()
print("daily settings page check OK")
