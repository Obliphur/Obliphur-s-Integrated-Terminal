# -*- coding: utf-8 -*-
"""悬浮窗工具箱检查：快捷键解析与边沿触发、设置持久化、选择面板与尺寸校准、SettingsPage 悬浮窗页。"""

import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config
import floating_tools
from floating_tools import (
    FLOATING_TOOLS,
    FloatingSizeDialog,
    FloatingTool,
    FloatingToolPicker,
    HotkeyEdgeDetector,
    normalize_hotkey,
    parse_hotkey,
)
from pages.settings_page import SettingsPage
from settings_manager import SETTINGS_PAGES, SettingsManager


def main():
    # 1. 工具注册表检查与白名单域名提取（内置小工具不进入域名白名单）
    assert any(t.id == "timer" and t.kind == "builtin" for t in FLOATING_TOOLS), "计时器小工具未注册"
    assert any(t.url == "https://zh.punctuator.org/" for t in FLOATING_TOOLS), "zh.punctuator.org 未注册"
    assert any(t.id == "orchestra" and t.kind == "builtin" for t in FLOATING_TOOLS)
    domains = floating_tools.floating_tool_domains()
    assert "zh.punctuator.org" in domains, f"悬浮窗域名未提取: {domains}"
    assert "" not in domains, "空域名不应进入白名单"
    extra_domains = floating_tools.floating_tool_domains([
        FloatingTool(id="b", name="B", kind="builtin"),
        FloatingTool(id="t", name="T", url="https://App.Example.com/path", extra_domains=("cdn.example.com",)),
    ])
    assert extra_domains == {"app.example.com", "cdn.example.com"}

    # 1.5 计时器结束音效已接入 设置-音效 与本地不同步清单
    import sound_effects
    from devsync.devsync_util import LOCAL_SETTINGS
    assert "FLOATING_TIMER_SOUND" in sound_effects.EVENTS
    assert "FLOATING_TIMER_SOUND" in LOCAL_SETTINGS
    assert "FLOATING_TIMER_AUTOSTART" in LOCAL_SETTINGS
    assert os.path.isfile(sound_effects.resolve("FLOATING_TIMER_SOUND", "__builtin__", tempfile.gettempdir()))

    # 2. 快捷键解析与规范化
    assert normalize_hotkey("ctrl+x+c") == "Ctrl+X+C"
    assert normalize_hotkey("  shift + control + p ") == "Ctrl+Shift+P"
    assert normalize_hotkey("alt+space") == "Alt+Space"
    assert parse_hotkey("Ctrl+X+C") == (frozenset({"Ctrl"}), (ord("X"), ord("C")))
    assert parse_hotkey("X") is None, "无修饰键必须拒绝"
    assert parse_hotkey("Ctrl") is None, "无主键必须拒绝"
    assert parse_hotkey("") is None

    # 3. 边沿触发状态机：只在首次完整按下时触发，按住不重复，松开后可再次触发，额外修饰键不触发
    det = HotkeyEdgeDetector(parse_hotkey("Ctrl+X+C"))
    assert det.update({0x11}) is False
    assert det.update({0x11, ord("X")}) is False
    assert det.update({0x11, ord("X"), ord("C")}) is True
    assert det.update({0x11, ord("X"), ord("C")}) is False, "按住期间不应重复触发"
    assert det.update({0x11, ord("X")}) is False
    assert det.update({0x11, ord("X"), ord("C")}) is True, "松开再按应再次触发"
    det.update(set())
    assert det.update({0x11, 0x10, ord("X"), ord("C")}) is False, "多按 Shift 时不应触发 Ctrl+X+C"

    # 4. SettingsManager 默认值、校验与即时保存
    tmp_dir = tempfile.mkdtemp()
    sm = SettingsManager(os.path.join(tmp_dir, "settings.json"), delay_hours=48)
    assert sm.value("FLOATING_HOTKEY") == "Ctrl+X+C"
    manager = floating_tools.FloatingToolManager(None, sm)
    with patch("subprocess.Popen") as launch:
        manager.open_tool("orchestra")
        launch.assert_called_once()
        assert os.path.normcase(launch.call_args.args[0][1]) == os.path.normcase(os.path.join(ROOT, "Orchestra.pyw"))
        assert "orchestra" not in manager._windows
    assert sm.value("FLOATING_WIDTH") == 480
    assert sm.value("FLOATING_HEIGHT") == 680
    assert int(sm.value("FLOATING_TIMER_AUTOSTART") or 0) == 0
    assert sm.stage("FLOATING_HOTKEY", "X")[0] == "invalid"
    assert sm.stage("FLOATING_HOTKEY", "Alt+Q")[0] == "instant"
    assert sm.stage("FLOATING_WIDTH", 520)[0] == "instant"
    assert sm.stage("FLOATING_HEIGHT", 740)[0] == "instant"
    assert sm.stage("FLOATING_TIMER_AUTOSTART", 1)[0] == "instant"
    sm2 = SettingsManager(os.path.join(tmp_dir, "settings.json"), delay_hours=48)
    assert sm2.value("FLOATING_HOTKEY") == "Alt+Q"
    assert sm2.value("FLOATING_WIDTH") == 520
    assert sm2.value("FLOATING_HEIGHT") == 740
    assert int(sm2.value("FLOATING_TIMER_AUTOSTART") or 0) == 1
    assert any(k == "floating" for k, _ in SETTINGS_PAGES)

    # 4.1 Win32WebViewWindow 窗口类名单调唯一（避免 GC 复用 id(self) 导致 err=1410）
    from win32_shell import Win32WebViewWindow
    w1 = Win32WebViewWindow(title="t1")
    name1 = w1._class_name
    del w1
    w2 = Win32WebViewWindow(title="t2")
    name2 = w2._class_name
    assert name1 != name2, (name1, name2)

    # 4.2 picker 线程异常退出（_ctrl["closed"]=True）时，open_picker 应重建而非卡死
    dead = floating_tools.FloatingToolPicker.__new__(floating_tools.FloatingToolPicker)
    dead._closed = False
    dead._ctrl = {"closed": True}
    dead.bring_to_front = lambda: (_ for _ in ()).throw(AssertionError("不应唤醒已关闭 picker"))
    manager._picker = dead
    with patch.object(floating_tools, "FloatingToolPicker", return_value="NEW_PICKER") as ctor:
        manager.open_picker()
        ctor.assert_called_once()
        assert manager._picker == "NEW_PICKER"

    # 4.5 悬浮计时器纯逻辑状态机与时长解析
    import floating_timer as ft
    assert ft.parse_duration_text("25") == 1500
    assert ft.parse_duration_text("15:30") == 930
    assert ft.parse_duration_text("1:05:30") == 3930
    assert ft.parse_duration_text("90s") == 90
    assert ft.parse_duration_text("1h30m") == 5400
    assert ft.parse_duration_text("0.5") == 30
    assert ft.parse_duration_text("bad") is None
    assert ft.parse_duration_text("0") is None
    assert ft.format_time_text(1500) == "25:00"
    assert ft.format_time_text(3661) == "01:01:01"
    assert ft.format_time_text(12.34, show_ms=True) == "00:12.3"
    assert ft.format_time_text(5.2, prefix="+") == "+00:05"

    now_box = [100.0]
    eng = ft.FloatingTimerEngine(mode="countdown", countdown_sec=10, overtime=False, clock=lambda: now_box[0])
    s0 = eng.sample()
    assert not s0.running and s0.display_s == 10.0 and s0.progress == 1.0
    eng.start()
    now_box[0] = 104.0
    s1 = eng.sample()
    assert s1.running and abs(s1.display_s - 6.0) < 1e-6 and abs(s1.progress - 0.6) < 1e-6
    eng.pause()
    now_box[0] = 120.0
    s2 = eng.sample()
    assert not s2.running and s2.paused and abs(s2.display_s - 6.0) < 1e-6
    eng.start()
    now_box[0] = 127.0
    s3 = eng.sample()
    assert s3.finished and s3.just_finished and not s3.running and s3.display_s == 0.0
    assert not eng.sample().just_finished, "结束事件只能触发一次"

    eng.set_overtime(True)
    eng.set_countdown(5)
    eng.start()
    now_box[0] = 135.0
    s4 = eng.sample()
    assert s4.finished and s4.overtime_active and s4.prefix == "+" and abs(s4.display_s - 3.0) < 1e-6

    eng.set_mode("stopwatch")
    assert eng.mode == "stopwatch" and not eng.running and not eng.finished
    eng.start()
    now_box[0] = 142.5
    s5 = eng.sample()
    assert s5.running and abs(s5.display_s - 7.5) < 1e-6 and abs(s5.progress - (7.5 / 60.0)) < 1e-6

    # 4.6 偏好持久化
    tpath = os.path.join(tmp_dir, "floating_timer.json")
    prefs = ft.load_timer_prefs(tpath)
    prefs.update({"mode": "stopwatch", "scale": 1.5, "compact": True, "label": "阅读"})
    assert ft.save_timer_prefs(tpath, prefs) is True
    loaded_prefs = ft.load_timer_prefs(tpath)
    assert loaded_prefs["mode"] == "stopwatch" and loaded_prefs["scale"] == 1.5
    assert loaded_prefs["compact"] is True and loaded_prefs["label"] == "阅读"

    # 5. 零 Tk 设置页与悬浮工具模型检查
    page = SettingsPage(
        None, sm2,
        on_open_floating_picker=lambda: None,
        on_calibrate_floating_size=lambda _cb=None: None,
    )
    page.show_tab("floating")
    model = page.web_model()
    assert any((t[0] if isinstance(t, (tuple, list)) else t.get("key")) == "floating" for t in model.get("tabs", []))
    print("floating_check OK")


if __name__ == "__main__":
    main()
