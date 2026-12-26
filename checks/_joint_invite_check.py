# -*- coding: utf-8 -*-
"""AI 发起联合行动（零 Tkinter）：ContractModel 邀请模式 + BreakTimerApp._joint_invite_watch。"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("joint_invite_check")

import config
config.UI_SCALE = 1.0
import contract as C
from pages.contract_model import ContractModel

c = C.Contract(tempfile.mkdtemp())
inv = {}
answers = []
model = ContractModel(None, c, invite_fn=lambda: inv, on_invite=answers.append)

# 没有邀请：默认可编辑
st = model.web_model()
assert not st.get("invite"), st
assert st.get("button") == "开始行动"

# 有邀请：词条板锁定，拒绝 / 接受触发回调
c.set_draft(["retreat1", "deep1"])
inv.update({"id": "1", "hint": "Claudia 邀请你一起行动 14:00 - 18:48"})
st = model.web_model()
assert st.get("invite"), st
assert "邀请你一起行动" in st.get("block", "")
before = list(c.draft)
model._toggle("deep1")
model._toggle("short1")
model._clear()
assert c.draft == before, f"邀请中不能改词条: {c.draft}"
assert model.web_action({"type": "respond", "accept": False})
assert model.web_action({"type": "respond", "accept": True})
assert answers == [False, True], answers

# 邀请结束：恢复编辑
inv.clear()
model._toggle("deep1")
assert "deep1" not in c.draft, "邀请结束后词条又能改了"

# ---- app._joint_invite_watch ----
import app as A
from app import app_comm

log = []
app_comm.toast = types.SimpleNamespace(
    notice=lambda *a, **k: log.append(("notice", a, k)),
    info=lambda *a, **k: log.append(("info", a, k)),
    warn=lambda *a, **k: log.append(("warn", a, k)),
)


class FakeComm:
    def __init__(self):
        self.invite = {}
        self.state = ""
        self.blocked = ""
        self.answer = ""

    def joint_invite(self):
        return dict(self.invite)

    def joint_state(self):
        return self.state

    def joint_partner(self):
        return "Claudia"

    def joint_respond(self, accept):
        self.state = "yes" if accept else "no"
        self.invite = {}
        return self.answer


def make(draft):
    me = types.SimpleNamespace()
    me.comm = FakeComm()
    me.contract = types.SimpleNamespace(active=False, draft=list(draft))
    me.contract.set_draft = lambda terms: setattr(me.contract, "draft", list(terms))
    me.shutting_down = False
    me.sync = types.SimpleNamespace(is_latest_active=lambda: True)
    me.current_page = "timer"
    me._inv_id = ""
    me._inv_prev = []
    me.shown = []
    me._comm_blocked = lambda: me.comm.blocked
    me._joint_pick_cancel = lambda: me.shown.append("pick_cancel")
    me._paint_sidebar = lambda: None
    me.show_page = lambda key: (me.shown.append(key), setattr(me, "current_page", key))
    me._refresh_if_visible = lambda *k: me.shown.append("refresh")
    watch = lambda: A.BreakTimerApp._joint_invite_watch(me)
    me._joint_invite_watch = watch
    respond = lambda ok: A.BreakTimerApp._joint_invite_respond(me, ok)
    return me, watch, respond


INV = {"id": "100", "terms": ["retreat1", "deep1"], "start": "2026-11-04T14:00:00", "end": "2026-11-04T18:48:00"}

me, watch, respond = make(["short1"])
watch()
assert me.shown == [] and me.contract.draft == ["short1"]
log.clear()
me.comm.invite = dict(INV)
watch()
assert "contract" not in me.shown and me.contract.draft == INV["terms"] and me._inv_id == "100" and me._inv_prev == ["short1"]
notices = [item for item in log if item[0] == "notice"]
assert len(notices) == 1
btns = notices[0][2].get("buttons") or []
go_btn = next((b for b in btns if b[0] == "前往查看" and callable(b[1])), None)
assert go_btn is not None
go_btn[1]()
assert "contract" in me.shown
n_notices = len(notices)
n = len(me.shown)
watch()
assert len(me.shown) == n and len([item for item in log if item[0] == "notice"]) == n_notices

respond(False)
assert me.contract.draft == ["short1"] and me._inv_id == "" and me._inv_prev == []

me, watch, respond = make(["short1"])
me.comm.invite = dict(INV)
watch()
respond(True)
assert me.contract.draft == INV["terms"] and me._inv_id == ""

me, watch, respond = make([])
me.comm.invite = dict(INV)
me.comm.blocked = "专注中不能使用沟通"
watch()
assert me.shown == [] and me._inv_id == ""
me.comm.blocked = ""
me.current_page = "prescript"
watch()
assert me.shown == [] and me._inv_id == ""
me.current_page = "timer"
me.contract.active = True
watch()
assert me.shown == [] and me._inv_id == ""
me.contract.active = False
log.clear()
watch()
assert "contract" not in me.shown and me._inv_id == "100" and me.contract.draft == INV["terms"]

me, watch, respond = make(["short1"])
me.comm.invite = dict(INV)
watch()
me.comm.invite = {}
me.comm.state = "missed"
watch()
assert me.contract.draft == ["short1"] and me._inv_id == ""

me, watch, respond = make(INV["terms"])
me.comm.invite = dict(INV)
watch()
assert me._inv_prev == []
respond(False)
assert me.contract.draft == []

me, watch, respond = make(["short1"])
me.comm.invite = dict(INV)
watch()
me.comm.invite = dict(INV, id="101", terms=["deep1"])
watch()
assert me._inv_id == "101" and me.contract.draft == ["deep1"] and me._inv_prev == ["short1"]

me, watch, respond = make(["short1"])
me.comm.invite = dict(INV)
watch()
me.comm.answer = "约定的开始时间已经过了"
log.clear()
respond(True)
assert any(item[0] == "warn" for item in log)


class LazyPages(dict):
    def __init__(self):
        super().__init__()
        self.factory_calls = 0

    def __contains__(self, key):
        return dict.__contains__(self, key) or key == "contract"

    def __getitem__(self, key):
        self.factory_calls += 1
        raise AssertionError("联合行动到时不应创建懒加载合约页")


me = types.SimpleNamespace(
    sync=types.SimpleNamespace(is_latest_active=lambda: True),
    contract=types.SimpleNamespace(active=False, draft=[]),
    pages=LazyPages(),
    comm=types.SimpleNamespace(joint_partner=lambda: "Claudia"),
)
me.contract.set_draft = lambda terms: setattr(me.contract, "draft", list(terms))
me._paint_sidebar = lambda: None
me._log_window = lambda text: (_ for _ in ()).throw(AssertionError(text))
A.BreakTimerApp._joint_due(me, {"terms": ["deep1"]})
assert me.contract.draft == ["deep1"] and me.pages.factory_calls == 0
assert any(item[0] == "notice" for item in log)
print("joint invite check OK")
