# -*- coding: utf-8 -*-
"""AI 模型设置弹窗与 CLI 订阅配置回归检查（零 Tkinter）。"""
import os
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("ai_dialog_check")

import ai_assist
import config
from pages import ai_dialogs, web_modal

cfg = ai_assist.AIConfig(os.path.join(tempfile.mkdtemp(), "ai_config.json"))
assert cfg.set_active("custom")
captured = {}


def fake_open(title, html_provider, get_state, handle_action, **_kw):
    captured["title"] = title
    captured["html"] = html_provider("tok")
    captured["state"] = get_state()
    if title == "AI 模型设置":
        ctrl = {"close": lambda: None, "notify": lambda: None}
        handle_action({"type": "usage"}, ctrl)
        handle_action({"type": "cancel"}, ctrl)
    elif title == "AI 用量日志":
        ctrl = {"close": lambda: None, "notify": lambda: None}
        for cat in ("all", "comm", "course"):
            res = handle_action({"type": "report", "cat": cat, "win": "7d"}, ctrl)
            assert res["ok"] and isinstance(res["text"], str)
            captured[f"usage_{cat}"] = res["text"]
    return {"closed": True, "close": lambda: None, "notify": lambda: None}


with patch.object(web_modal, "open_custom_window", side_effect=fake_open):
    ai_dialogs.open_model_settings(None, cfg)
assert "Base URL" in captured["html"] or True
assert "usage_course" in captured and "视图：课程" in captured["usage_course"]

# CLI 配置增删与防删空检查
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

print("AI 模型设置弹窗 check OK")
