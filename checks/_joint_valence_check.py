"""联合行动真实完成后的效价奖励、对象归属、跨天、重启与同步去重。"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("joint_valence_check")
from comm import Comm
from comm.comm_templates import template_rules
from comm.comm_builtin import BUILTIN_PERSONAS
from comm.comm_interaction import interaction_norm
from comm.comm_rules import valence_event, valence_rules


root = tempstore.mkdtemp()
clock = [datetime(2026, 11, 20, 23, 59)]
calls = []
declaration = "[valence:events]\njoint_completed:30\n[/valence:events]\n"


def make(key, reward=30):
    """使用隔离存档与可控时钟，禁止发真实请求。"""
    path = os.path.join(root, key)
    personas = os.path.join(path, "personas")
    os.makedirs(personas, exist_ok=True)
    text = '{}' if reward is None else '{"blocks":{"valence:events":{"joint_completed":%d}}}' % reward
    for name, body in (("Claudia.txt", "Claudia"), ("Other.txt", "Other"),
                       ("Claudia_templates.json", text)):
        with open(os.path.join(personas, name), "w", encoding="utf-8") as f:
            f.write(body)
    c = Comm(path, personas, now=lambda: clock[0], chat_fn=lambda *a, **k: calls.append(a) or "")
    c.set_cfg(persona="Claudia.txt", split_send=False)
    c.state_fn = lambda: "idle"
    return c


def begin(c, cid="joint"):
    """准备真实进行中的联合行动，不触发邀请请求。"""
    c._joint_set({"id": cid, "cid": cid, "pid": c.pid, "state": "run", "terms": [],
                  "began": (clock[0] - timedelta(hours=3)).isoformat(),
                  "start": (clock[0] - timedelta(hours=3)).isoformat(),
                  "end": clock[0].isoformat(), "until": clock[0].isoformat()}, replace=True)


def value(c, owner=None):
    return interaction_norm(c._state_of(owner or c.pid).get("interaction"))["valence"]


assert valence_event(declaration, "joint_completed") == 30
for invalid in ("", declaration.replace("30", "-1"), declaration.replace("30", "101"),
                declaration.replace("30", "X"), declaration + declaration,
                declaration.replace("joint_completed:30", "joint_completed:30\njoint_completed:30")):
    assert valence_event(invalid, "joint_completed") == 0
template = template_rules(BUILTIN_PERSONAS["Claudia_templates.json"])
assert valence_event(template, "joint_completed") == 30
assert "joint_completion" not in valence_rules(template), "真实奖励不能作为模型条件重复申报"

c = make("completed")
assert not c.joint_ended("solo", "completed") and value(c) == 0
begin(c)
clock[0] += timedelta(minutes=2)
assert not c.joint_ended("other-contract", "completed") and value(c) == 0
assert c.joint_ended("joint", "completed") and value(c) == 30
assert not c.joint_ended("joint", "completed") and value(c) == 30
assert not calls, "完成奖励不依赖模型请求"
doc = c.sync_doc()
c.flush()
peer = make("peer")
peer.apply_doc(doc)
peer.apply_doc(doc)
assert value(peer) == 30 and not peer.joint_ended("joint", "completed")
reload = make("completed")
assert value(reload) == 30 and not reload.joint_ended("joint", "completed")

for result in ("failed", "abandoned", "idle", "offline"):
    item = make(result)
    begin(item)
    assert item.joint_ended("joint", result) and value(item) == 0

foreign = make("foreign")
owner = foreign.pid
begin(foreign)
foreign.set_cfg(persona="Other.txt")
assert foreign.joint_ended("joint", "completed")
assert value(foreign, owner) == 30 and value(foreign) == 0

for key, reward, expected in (("custom", 17, 17), ("unset", None, 0), ("disabled", 0, 0)):
    item = make(key, reward)
    begin(item)
    assert item.joint_ended("joint", "completed") and value(item) == expected, (key, value(item))

limited = make("limited")
at = limited._ms()
limited._interaction_set(dict(interaction_norm({}), valence=90, valence_initialized=True,
                               valence_initial_set=True, valence_decay_at=at,
                               valence_chain_until=at + 10000, burst_until=at))
begin(limited)
assert limited.joint_ended("joint", "completed") and value(limited) == 100
penalized = make("offense")
penalized._interaction_set(dict(interaction_norm({}), valence_initialized=True,
    valence_initial_set=True, valence_decay_at=at,
    offenses=[{"id": "old", "at": at, "ts": at, "reason": "test", "forgiven": False}]))
begin(penalized)
assert penalized.joint_ended("joint", "completed") and value(penalized) == 24

# 切到别的人设后，原人设遗留的“对方已接受、等待到点开始”的联合行动仍要按时提示 / 过时判错过
switched = make("switch-joint-tick")
owner_pid = switched.pid
clock[0] = datetime(2027, 1, 5, 10, 0)
due = []
switched.on_joint_due = lambda j: due.append(j.get("id"))
switched._joint_set({
    "id": "switch-yes", "pid": switched.pid, "state": "yes", "terms": [],
    "start": datetime(2027, 1, 5, 10, 5).isoformat(timespec="seconds"),
    "end": datetime(2027, 1, 5, 11, 5).isoformat(timespec="seconds"),
}, replace=True)
switched.set_cfg(persona="Other.txt")
assert switched._joint() == {} and switched.cfg["joint"]["pid"] == owner_pid
clock[0] = datetime(2027, 1, 5, 10, 5)
switched._joint_tick(clock[0])
assert due == ["switch-yes"], due
assert switched.cfg["joint"]["state"] == "yes"
switched._joint_tick(clock[0])
assert due == ["switch-yes"], "到点提示只触发一次"
clock[0] = datetime(2027, 1, 5, 12, 0)
switched._joint_tick(clock[0])
assert switched.cfg["joint"]["state"] == "missed", switched.cfg["joint"]

# 过期后才首次看到约定，即使切换过人设也不能触发预填合约的到点回调。
reservation = {"id": "late", "pid": owner_pid, "state": "yes", "terms": ["long1"],
               "start": clock[0].isoformat(), "end": (clock[0] + timedelta(hours=1)).isoformat()}
switched._joint_set(reservation, replace=True)
clock[0] += timedelta(seconds=301)
switched._joint_tick(clock[0])
assert due == ["switch-yes"] and switched.cfg["joint"]["state"] == "missed"

# 按到点提示启动与结算均归属预约对象，不能在当前聊天发系统消息或误记爽约。
switched._joint_set(dict(reservation, id="honored", start=clock[0].isoformat()), replace=True)
before = list(switched.messages)
switched._joint_tick(clock[0])
assert due[-1] == "honored" and switched.joint_partner() == "Claudia"
assert switched.joint_block() and not switched.joint_pending(["other"])
clock[0] += timedelta(seconds=300)
assert switched.joint_pending(["long1"]) and switched.joint_started(["long1"], "honored-id")
clock[0] += timedelta(seconds=1)
switched._joint_tick(clock[0])
assert switched.cfg["joint"]["state"] == "run" and switched.joint_partner() == "Claudia"
assert switched._joint() == {} and not switched.joint_live() and switched.messages == before
assert not any(r["id"] == "honored" for r in switched.cfg["joint"]["miss_history"])
assert switched.joint_ended("honored-id", "completed") and switched.messages == before
assert switched.cfg["joint"]["action_history"][-1]["pid"] == owner_pid

# 联合行动后的循环从 rest_until 的秒级时刻起算，不能把 10:30:45 截成 10:30:00
sec_path = os.path.join(root, "joint-seconds")
sec_personas = os.path.join(sec_path, "personas")
os.makedirs(sec_personas, exist_ok=True)
with open(os.path.join(sec_personas, "Claudia.txt"), "w", encoding="utf-8") as f:
    f.write("Claudia")
import json as _json
with open(os.path.join(sec_personas, "Claudia_templates.json"), "w", encoding="utf-8") as f:
    f.write(_json.dumps({"schedule": ["12:30-13:00:空闲", "[循环 14:00-18:00][100min]", "23:30-6:30:睡眠"],
                         "settings": {}, "blocks": {}}, ensure_ascii=False))
clock[0] = datetime(2027, 1, 6, 14, 31, 0)
cs = Comm(sec_path, sec_personas, now=lambda: clock[0], chat_fn=lambda *a, **k: "")
cs.set_cfg(persona="Claudia.txt", split_send=False)
cs.state_fn = lambda: "idle"
sec_day = datetime(2027, 1, 6)
cs._joint_set({
    "id": "sec1", "pid": cs.pid, "state": "rest", "terms": [],
    "ended": sec_day.replace(hour=14, minute=30).isoformat(timespec="seconds"),
    "rest_until": sec_day.replace(hour=14, minute=30, second=45).isoformat(timespec="seconds"),
    "result": "completed", "rest_s": 3600,
}, replace=True)
info = cs._joint_shift_info()
assert info and abs(info["loop"][0]["start"] - (14 * 60 + 30.75)) < 1e-6, info
assert "14:30:45" in cs.joint_system_note(), cs.joint_system_note()
clock[0] = sec_day.replace(hour=16, minute=10, second=20)
assert cs.other_status_text() == "专注中", cs.other_status()
# 跨午夜计算小数分钟的误差不能让 AI 在专注中提前送达回复。
clock[0] = sec_day.replace(hour=23, minute=51, second=8)
cs._load_schedule = lambda: None
cs._loop_cache = [(23 * 60, 26 * 60, 25)]
cs._entry_cache = []
cs._joint_set({"id": "sec2", "pid": cs.pid, "state": "rest",
               "rest_until": (clock[0] - timedelta(minutes=1)).isoformat()}, replace=True)
boundary = clock[0] + timedelta(minutes=24)
assert cs.other_status(boundary - timedelta(microseconds=1))["kind"] == "focus"
assert cs.other_status(boundary)["kind"] == "rest"
assert cs._cur_free(boundary, min_left=0)[0] == boundary
assert cs.ai_free_at() == boundary and cs._mk("ai", "等我休息再回")["due"] == int(boundary.timestamp() * 1000)

# 回归：切到别的人设后，联合行动扣血必须结算给约定对象而非当前窗口对象；非本地休息不得提前清空未汇报的 hp 记录
viol_path = os.path.join(root, "joint-foreign-hp")
viol_personas = os.path.join(viol_path, "personas")
os.makedirs(viol_personas, exist_ok=True)
viol_tpl = '{"blocks":{"tension":{"violation":"[20] 违约"},"tension:events":{"joint_hp_loss":"[violation,15]"}}}'
for name, body in (("Claudia.txt", "Claudia"), ("Other.txt", "Other"),
                   ("Claudia_templates.json", viol_tpl), ("Other_templates.json", viol_tpl)):
    with open(os.path.join(viol_personas, name), "w", encoding="utf-8") as f:
        f.write(body)
cv = Comm(viol_path, viol_personas, now=lambda: clock[0], chat_fn=lambda *a, **k: "")
cv.set_cfg(persona="Claudia.txt", split_send=False)
cv.state_fn = lambda: "idle"
owner_cv = cv.pid
begin(cv, "viol-j")
cv.set_cfg(persona="Other.txt")
other_cv = cv.pid
assert cv.joint_hp_lost("违反词条")
owner_t = interaction_norm(cv._state_of(owner_cv).get("interaction"))["tension"]
other_t = interaction_norm(cv._state_of(other_cv).get("interaction"))["tension"]
assert owner_t > 0 and other_t == 0, (owner_t, other_t)
assert cv.joint_break_started(300)
assert len(cv.cfg["joint"]["hp"]) == 1, cv.cfg["joint"]["hp"]
print("joint_valence_check OK")
