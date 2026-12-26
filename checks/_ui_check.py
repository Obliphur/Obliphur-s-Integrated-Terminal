# -*- coding: utf-8 -*-
"""合约页 UI 状态机检查（零 Tkinter，直接检验 ContractModel）。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("ui_check")

import config
config.UI_SCALE = 1.0
import contract as C
from pages.contract_model import ContractModel

c = C.Contract(tempfile.mkdtemp())
state = {"why": "", "starts": 0, "joint_accepted": False}
model = ContractModel(
    None, c,
    on_start=lambda terms: state.__setitem__("starts", state["starts"] + 1),
    blocked=lambda: state["why"],
    locked_fn=lambda: state["joint_accepted"],
)

s = model.web_model()
assert not s["active"] and not s["block"] and not s["button_disabled"]

state["why"] = "休息中, 不能开始行动"
s = model.web_model()
assert "休息中" in s["block"] and s["button_disabled"]
model.web_action({"type": "start"})
assert state["starts"] == 0, "阻塞状态不能开始合约"

state["why"] = ""
s = model.web_model()
assert not s["block"] and not s["button_disabled"]
model.web_action({"type": "start"})
assert state["starts"] == 1, "恢复后可以开始合约"

state["joint_accepted"] = True
c.set_draft(["short1"])
model._toggle("move")
model._clear()
assert c.draft == ["short1"]
state["joint_accepted"] = False

c.start([], owner="me")
state["why"] = "休息中"
s = model.web_model()
assert s["active"] is True and s["button"] == "■  提前结束"

# 全局主题与页面覆盖互不干扰，深浅切换不丢失原生控件色值。
assert config.DEFAULT_THEME == "serene"
for name in ("serene_dark", "classic", "serene"):
    config.apply_theme(name)
    payload = config.web_theme_payload("timer")
    assert payload["name"] == name and payload["dark"] == (name == "serene_dark")
    assert config.THEMES["classic"]["ttk"].keys() <= config.TTK_COLORS.keys()
config.PAGE_THEME_TIMER = "serene_dark"
assert config.web_theme_payload("timer")["dark"]
assert not config.web_theme_payload("net")["dark"]
config.PAGE_THEME_TIMER = ""

# 静谧公共规范必须严格限定在 serene 作用域下，不污染都市之意等老主题。
from themes import serene_web
for tok in ("--r-xs: 6px", "--r-sm: 10px", "--r-md: 16px", "--r-lg: 24px", "--focus-ring", "--lift-float", "scrollbar-color", "prefers-reduced-motion"):
    assert tok in serene_web.CSS, f"missing serene token: {tok}"
for line in serene_web.CSS.splitlines():
    s = line.strip()
    if "border-radius" in s and not s.startswith((".oit-skel",)):
        assert any(k in s for k in ("var(--r-", "var(--focus-ring")) or s.startswith("border-radius: var(--r-"), s
for icon_key in ("timer", "net", "net_off", "log", "calendar", "stats", "course", "comm", "settings", "contract", "prescript", "room"):
    assert icon_key in serene_web.SVG_ICONS and "<svg" in serene_web.svg_icon(icon_key), icon_key
assert "urban_will" not in serene_web.CSS
print("contract page UI check OK")
