"""AI 模型设置弹窗: 内容放得下时窗口收紧, 放不下时能滚到底, 字段都点得到.

以前窗口固定 600x660, 125% 缩放下后面的字段被切掉、点不到.
窗口开在屏幕外, 只读 AI 配置的临时副本, 不碰真实数据.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("ai_dialog_check")     # 临时文件放在 %TEMP%\OIT 里, 退出时整个删掉 (tempstore.py)

import os
import tempfile
import tkinter as tk

import config

import ai_assist
from pages import ai_dialogs
from pages.widgets import Modal

root = tk.Tk()
root.geometry("1280x860+5000+5000")
root.update()

cfg = ai_assist.AIConfig(os.path.join(tempfile.mkdtemp(), "ai_config.json"))
assert cfg.set_active("custom")
seen = {}


def fake_wait(self):
    """不真的进事件循环: 量一下滚动区并真实点击打开一次「用量日志」弹窗, 再关掉."""
    self.update_idletasks()
    if self.title() == "AI 模型设置":
        area = seen["area"]
        x0, y0, x1, y1 = area.canvas.bbox("all")
        seen.update(viewport=area.canvas.winfo_height(), content=y1,
                    inner=area.inner.winfo_reqheight(), height=self.winfo_height(),
                    screen=self.winfo_screenheight())
        seen["base_url"] = any(
            child.winfo_class() == "Label" and child.cget("text") == "Base URL"
            for block in area.inner.winfo_children()
            for child in block.winfo_children()
        )
        if not seen.get("usage_checked"):
            seen["usage_checked"] = True
            usage_btn = next(
                (w for w in self.buttons.winfo_children()
                 if w.winfo_class() == "TButton" and w.cget("text") == "用量日志"),
                None,
            )
            assert usage_btn is not None, "模型设置弹窗应包含「用量日志」按钮"
            usage_btn.invoke()
            assert seen.get("usage_dialog_opened"), "点击「用量日志」应成功打开日志弹窗"
    elif self.title() == "AI 用量日志":
        seen["usage_dialog_opened"] = True
        texts = []
        def _collect(w):
            if w.winfo_class() == "Text":
                texts.append(w.get("1.0", "end"))
            for ch in w.winfo_children():
                _collect(ch)
        def _find_btn(w, label):
            if w.winfo_class() == "TButton" and w.cget("text") == label:
                return w
            for ch in w.winfo_children():
                found = _find_btn(ch, label)
                if found is not None:
                    return found
            return None
        for label in ("总", "沟通", "课程"):
            b = _find_btn(self, label)
            assert b is not None, f"用量日志弹窗缺少「{label}」切换按钮"
            b.invoke()
        _collect(self)
        assert texts and "视图：课程" in texts[-1], texts
    self.destroy()


class Spy(ai_dialogs.ScrollArea):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        seen["area"] = self


orig_wait, orig_area = Modal.wait, ai_dialogs.ScrollArea
Modal.wait = fake_wait
ai_dialogs.ScrollArea = Spy
try:
    for scale in (1.0, 1.25, 1.5):
        config.UI_SCALE = scale
        seen.clear()
        ai_dialogs.open_model_settings(root, cfg)
        assert seen["content"] >= seen["inner"] - 2, (scale, seen)     # 滚动区包住全部内容
        assert seen["viewport"] > 0, (scale, seen)
        assert seen["height"] <= seen["screen"] * 0.9, (scale, seen)   # 不能高过屏幕
        assert seen["base_url"], (scale, seen)                         # Base URL 不能因重排消失
        if scale >= 1.5:
            # 字号很大时一定放不下: 这时才真的在测滚动
            assert seen["content"] > seen["viewport"], (scale, seen)
finally:
    Modal.wait, ai_dialogs.ScrollArea = orig_wait, orig_area
    config.UI_SCALE = 1.0

root.destroy()

# 回归检查: 已安装 CLI 配置及用户新建的 CLI 预设副本均可删除, 且不会自动复活;
# 关闭 CLI 订阅时仍保护最后一个可见配置不被删空.
from unittest.mock import patch
orig_cli_flag = getattr(config, "CLI_SUBSCRIPTION_ENABLED", 0)
try:
    config.CLI_SUBSCRIPTION_ENABLED = 1
    with patch("ai_assist.ai_cli.installed", return_value=True):
        cli_cfg_path = os.path.join(tempfile.mkdtemp(), "ai_cli_del.json")
        cli_cfg = ai_assist.AIConfig(cli_cfg_path)
        for preset in ("antigravity", "codex", "claude_code"):
            assert preset in cli_cfg.profiles, (preset, cli_cfg.order)
        custom_cid = cli_cfg.add_config("Antigravity 副本")
        cli_cfg.set_profile(custom_cid, preset="antigravity")
        assert cli_cfg.remove_config(custom_cid) is True
        assert custom_cid not in cli_cfg.profiles
        assert cli_cfg.remove_config("antigravity") is True
        assert "antigravity" not in cli_cfg.profiles
        assert cli_cfg.save()
        reopened = ai_assist.AIConfig(cli_cfg_path)
        assert "antigravity" not in reopened.profiles
        assert "antigravity" in reopened.dismissed_cli

    config.CLI_SUBSCRIPTION_ENABLED = 0
    hidden_cfg_path = os.path.join(tempfile.mkdtemp(), "ai_hidden_cli.json")
    hidden_cfg = ai_assist.AIConfig(hidden_cfg_path)
    hidden_cfg.order = ["antigravity", "custom"]
    hidden_cfg.profiles = {
        "antigravity": ai_assist.default_profile("antigravity"),
        "custom": ai_assist.default_profile("custom"),
    }
    hidden_cfg.names = {"antigravity": "Antigravity", "custom": "自定义"}
    hidden_cfg.provider = "custom"
    assert hidden_cfg.remove_config("custom") is False
    assert "custom" in hidden_cfg.profiles
finally:
    config.CLI_SUBSCRIPTION_ENABLED = orig_cli_flag

print("AI 模型设置弹窗 check OK (放得下就收紧, 放不下能滚到底)")
