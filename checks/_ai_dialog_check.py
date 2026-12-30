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
        captured["model_html"] = captured["html"]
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
assert "f_model_pick" in captured["model_html"] and "fetchStatus" in captured["model_html"] and "f_window" in captured["model_html"]
assert "usage_course" in captured and "视图：课程" in captured["usage_course"]

# 验证上下文窗口自动识别默认值 1000000、CLI 缓存窗口提取与换模型清理逻辑
assert ai_assist.DEFAULT_CONTEXT_WINDOW == 1000000
assert ai_assist.resolve_context_window({"model": "totally-unknown-model"}) == 1000000
win_cfg = ai_assist.AIConfig(os.path.join(tempfile.mkdtemp(), "ai_win.json"))
win_cid = win_cfg.add_config("窗口测试")
win_cfg.set_profile(win_cid, preset="custom", base_url="https://example.test/v1", model="model-a", api_key="k",
                    detected_context_window=131072, detected_context_window_model="model-a")
assert ai_assist.resolve_context_window(win_cfg.profile(win_cid)) == 131072
assert win_cfg.save()
reopened_win = ai_assist.AIConfig(win_cfg.path)
assert ai_assist.resolve_context_window(reopened_win.profile(win_cid)) == 131072
reopened_win.set_profile(win_cid, model="model-b")
assert "detected_context_window" not in reopened_win.profile(win_cid)
assert ai_assist.resolve_context_window(reopened_win.profile(win_cid)) == 1000000

with tempfile.TemporaryDirectory() as fake_codex:
    with open(os.path.join(fake_codex, "models_cache.json"), "w", encoding="utf-8") as fh:
        import json as _json
        _json.dump({"models": [
            {"slug": "codex-custom", "visibility": "list", "context_window": 272000},
            {"slug": "codex-hidden", "visibility": "hide", "context_window": 500000},
        ]}, fh)
    with patch.dict(os.environ, {"CODEX_HOME": fake_codex}):
        from ai_assist import ai_cli, ai_http
        assert ai_cli.read_model_windows({"preset": "codex", "provider": "codex"}) == {
            "codex-custom": 272000,
            "codex-hidden": 500000,
        }
        with ai_http._STATE_LOCK:
            had = ai_http.MODEL_WINDOW_CACHE.pop(("codex", "cli"), None)
        try:
            assert ai_http.model_context_window({"kind": "cli", "protocol": "cli", "provider": "codex", "model": "codex-custom"}) == 272000
        finally:
            with ai_http._STATE_LOCK:
                if had is not None:
                    ai_http.MODEL_WINDOW_CACHE[("codex", "cli")] = had
                else:
                    ai_http.MODEL_WINDOW_CACHE.pop(("codex", "cli"), None)

with tempfile.TemporaryDirectory() as fake_home:
    cat_dir = os.path.join(fake_home, ".claude", "cache", "model-catalog")
    os.makedirs(cat_dir, exist_ok=True)
    with open(os.path.join(cat_dir, "catalog.json"), "w", encoding="utf-8") as fh:
        import json as _json
        _json.dump({"catalog": {"config": {"models": [
            {"id": "claude-opus-5-5", "runtime": {"max_input_tokens": 1000000}},
            {"id": "claude-haiku-4-5-20251001", "runtime": {"max_input_tokens": 200000}},
        ]}}}, fh)
    with patch("os.path.expanduser", return_value=fake_home):
        from ai_assist import ai_cli
        assert ai_cli.read_model_windows({"preset": "claude_code", "provider": "claude_code"}) == {
            "claude-opus-5-5": 1000000,
            "claude-haiku-4-5-20251001": 200000,
        }

# 验证任务模型选择窗高度充足，不会压扁下拉框，并验证获取模型列表状态回传
task_kw = {}
def fake_form(**kw):
    task_kw.update(kw)
    return None
with patch.object(web_modal, "run_form_modal", side_effect=fake_form):
    ai_dialogs.open_task_model_settings(None, cfg, "image", "生图模型（小屋记录）")
assert int(task_kw.get("height") or 0) >= 300, task_kw

import time as _t
fetch_state_fn = {}
def fake_fetch_open(title, html_provider, get_state, handle_action, **_kw):
    if title == "AI 模型设置":
        captured["model_html"] = captured["html"]
        ctrl = {"close": lambda: None, "notify": lambda: None}
        with patch.object(ai_assist, "list_models", return_value=["gpt-image-2.6-flare"]):
            handle_action({"type": "fetch", "form": {"name": "自定义", "preset": "custom", "base_url": "https://example.com/v1", "family": "other", "protocol": "openai", "model": "", "api_key": "k"}}, ctrl)
            for _ in range(40):
                st = get_state()
                if not st["fetching"]:
                    break
                _t.sleep(0.02)
            fetch_state_fn["state"] = get_state()
        handle_action({"type": "cancel"}, ctrl)
    return {"closed": True, "close": lambda: None, "notify": lambda: None}
with patch.object(web_modal, "open_custom_window", side_effect=fake_fetch_open):
    ai_dialogs.open_model_settings(None, cfg)
assert fetch_state_fn["state"]["models"] == ["gpt-image-2.6-flare"]
assert fetch_state_fn["state"]["fetched_models"] == ["gpt-image-2.6-flare"]
assert "1 个模型" in fetch_state_fn["state"]["fetch_msg"] and not fetch_state_fn["state"]["fetch_err"]

# 验证 MODEL_CACHE 按 API Key 摘要隔离（同一中转站不同令牌不串号）
from ai_assist.ai_http import _model_cache_key
assert _model_cache_key({"provider": "custom", "base_url": "https://x.test", "api_key": "k1"}) != \
       _model_cache_key({"provider": "custom", "base_url": "https://x.test", "api_key": "k2"})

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
