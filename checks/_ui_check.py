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
print("contract page UI check OK")
