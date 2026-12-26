"""统计页零 Tkinter 模型检查：通过/违规记录、黑雾、专注异步快照、概览日历与 WebSidebar 通知去重。"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("stats_ui_check")

import re
import shutil
import tempfile
import time
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

# 用临时目录当用户目录: 检查不会碰真实的数据 (违规记录要写文件)
_TMP = tempfile.mkdtemp(prefix="oit_stats_check_")
os.environ["USERPROFILE"] = _TMP
os.environ["APPDATA"] = os.path.join(_TMP, "AppData", "Roaming")
os.environ["LOCALAPPDATA"] = os.path.join(_TMP, "AppData", "Local")

import config
config.UI_SCALE = 1.0
import contract as C
from data_manager import DataManager, VIOLATION_KEEP
from data_manager.data_focus import compute_focus_days, FocusMixin
from pages.stats_model import StatsModel, _terms
from pages.stats_logic import CONTRACT_ROWS, VIOLATION_ROWS, _level_text
from pages.web_page import WebSidebar


class _Net:
    def usage_by_reason(self, prefix):
        return {}


class _Sched:
    def __init__(self):
        self._seq = 0
        self.jobs = {}

    def after(self, _ms, fn):
        self._seq += 1
        jid = self._seq
        self.jobs[jid] = fn
        return jid

    def after_cancel(self, jid):
        self.jobs.pop(jid, None)

    def pump(self):
        for jid, fn in list(self.jobs.items()):
            self.jobs.pop(jid, None)
            fn()


dm = DataManager()

# 按墙钟比例分配扣除暂停后的有效时长，跨年、闰日和零点结束均不能漏记或多记。
with patch.object(dm, "study_data", {}), patch.object(dm, "save_study_data") as save:
    start = datetime(2026, 12, 30, 23)
    dm.add_study_session(start, datetime(2027, 1, 1, 1), 780)
    assert dm.study_data == {"2026-12-30": 0.5, "2026-12-31": 12.0, "2027-01-01": 0.5}
    save.assert_called_once_with()
    dm.add_study_session(start, datetime(2026, 12, 29, 23), 30)
    assert dm.study_data["2026-12-30"] == 1.0
    dm.study_data.clear()
    dm.add_study_session(datetime(2028, 2, 28, 23), datetime(2028, 3, 1), 1500)
    dm.add_study_session(start, datetime(2027, 1, 1), 0)
    assert dm.study_data == {"2028-02-28": 1.0, "2028-02-29": 24.0}
    assert save.call_count == 3


sched = _Sched()
model = StatsModel(sched, dm, _Net())


def rec(i, result="completed", orig=("long3", "tired3", "silent", "music"), terms=("long3", "tired2", "silent")):
    return {"id": i, "end": f"2026-10-{i:02d}T10:00:00", "result": result,
            "orig": list(orig), "terms": list(terms), "orig_level": i + 2, "level": i}


# 第 7 条没有失效 (初始等级和结算等级一样) -> 只显示一个数字
hist = [rec(1), rec(2, "failed"), rec(3), rec(4, "abandoned"), rec(5), rec(6),
        dict(rec(7), orig_level=7, level=7)]
model.contract_log = lambda: hist
model.fog = lambda: None
model.show()
assert model.web_action({"id": "page", "value": "contracts"})
contracts = model.web_model()["contracts"]
assert len(contracts) == CONTRACT_ROWS
levels = [c["level"] for c in contracts]
assert "6[8-2]" in levels and "5[7-2]" in levels and "3[5-2]" in levels and "1[3-2]" in levels, levels
assert "7" in levels and "7[9-2]" not in levels, levels

# 词条保留降级后名称、失效标记
terms_out = _terms(C.record_rows(hist[5]), {})
texts = [t["text"] for t in terms_out]
assert any(t.startswith("环境:持久战-III") for t in texts), texts
assert any(t.startswith("环境:疲惫-II") for t in texts), texts
assert any(t.startswith("环境:无言为真") for t in texts), texts
music_row = next(t for t in terms_out if t["text"].startswith("环境:乐理之灾"))
tired_row = next(t for t in terms_out if t["text"].startswith("环境:疲惫-II"))
assert music_row["void"] is True and tired_row["void"] is False

# 黑雾: 补满 5 条; 初始等级 -50 ~ 99, 失效等级 1 ~ 30; 同一随机种子结果稳定
model.contract_log = lambda: hist[:2]
model.fog = lambda: 12345
model.refresh()
rows = model.web_model()["contracts"]
assert len(rows) == CONTRACT_ROWS


def parse_level(text: str):
    m = re.match(r"^(-?\d+)\[(-?\d+)-(-?\d+)\]$", text)
    if m:
        return int(m.group(2)), int(m.group(1))
    m = re.match(r"^(-?\d+)$", text)
    assert m, text
    return int(m.group(1)), int(m.group(1))


for r in rows:
    a, b = parse_level(r["level"])
    assert -50 <= a <= 99 and 1 <= b <= 30, r["level"]
before = [r["level"] for r in rows]
model.refresh()
assert [r["level"] for r in model.web_model()["contracts"]] == before

assert _level_text(-5, 3) == "3" and _level_text(12, 9) == "9[12-3]"
assert _level_text(7, 7) == "7" and _level_text(-5, -5) == "-5" and _level_text(-8, -3) == "-3"
model.fog = lambda: None
model.contract_log = lambda: []
model.refresh()
assert model.web_model()["contracts"] == []

# ---------- 合约页: 通过记录 / 违规记录 两个模式 ----------
assert "violations" not in model.web_model()["tabs"]
assert "contracts" in model.web_model()["tabs"]
assert VIOLATION_ROWS == VIOLATION_KEEP == 15

for i in range(20):
    dm.add_violation(f"⚠ 违反合约: 第 {i} 次 · 目标生命值 1 / 4\n违反一次  ·  危机等级 3")
assert len(dm.violations) == 15
assert "第 19 次" in dm.recent_violations()[0]["text"]
assert "第 5 次" in dm.recent_violations()[-1]["text"]
dm2 = DataManager()
assert len(dm2.violations) == 15 and dm2.recent_violations()[0]["text"] == dm.recent_violations()[0]["text"]

model.violation_log = lambda: dm.recent_violations()
model.contract_log = lambda: hist
model.fog = lambda: None
model.refresh()
assert model.contract_mode == "done"
assert model.web_action({"id": "contract_mode", "value": "violations"})
vrows = model.web_model()["violations"]
assert len(vrows) == VIOLATION_ROWS
assert "第 19 次" in str(vrows[0])

# 黑雾: 全部换成 ???, 不足 15 条补满
model.fog = lambda: 12345
model.refresh()
vrows = model.web_model()["violations"]
assert len(vrows) == VIOLATION_ROWS
assert all(r == ("???", "???") or (isinstance(r, dict) and r.get("when") == "???" and r.get("text") == "???") for r in vrows), vrows

model.fog = lambda: None
model.violation_log = lambda: dm.recent_violations()[:3]
model.refresh()
assert len(model.web_model()["violations"]) == 3
model.fog = lambda: 7
model.refresh()
assert len(model.web_model()["violations"]) == 15
model.fog = lambda: None
model.violation_log = lambda: []
model.refresh()
assert model.web_model()["violations"] == []

# 再切进合约页默认回到 done
assert model.web_action({"id": "contract_mode", "value": "violations"})
assert model.web_action({"id": "page", "value": "net"})
assert model.web_action({"id": "page", "value": "contracts"})
assert model.contract_mode == "done"

# 跨午夜的专注、暂停、对端休息和外出；计算使用快照而非后续修改的记录。
today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
yesterday = today - timedelta(days=1)
st = yesterday.replace(hour=23, minute=30)
dm.focus_sessions = [dict(k="study", s=str(st), e=str(today.replace(minute=30))),
                     dict(k="idle", s=str(today), e=str(today.replace(minute=10)), f=str(st), p=True)]
dm.peer_ledgers = lambda: [{"focus": [dict(k="break", s=str(today.replace(minute=30)),
                                           e=str(today.replace(hour=1)))]}]
dm.extra_focus = lambda day: [("study", day.replace(hour=8), day.replace(hour=9))]
snap = dm.focus_snapshot([today, yesterday])
assert dm.focus_hours(today, None, False)[0] == (1800, 1800)
dm.focus_sessions[0]["e"] = str(today.replace(minute=20))
result = compute_focus_days(snap)
assert result[0][1][0] == (1200, 1800) and result[1][1][23] == (1800, 0)
assert result[0][1][8] == (3600, 0)

# 专注异步计算与切页取消
assert model.web_action({"id": "page", "value": "focus"})
assert model.web_action({"id": "page", "value": "net"})
assert model._focus_job is None and model._focus_poll is None
assert model.web_action({"id": "page", "value": "focus"})
deadline = time.monotonic() + 5
while model._focus_job is not None and time.monotonic() < deadline:
    sched.pump()
    time.sleep(.01)
assert model._focus_days[0][1][0] == (600, 1800)
model.refresh()
assert model._focus_job is None, "相同快照不重复提交计算"
model.fog = lambda: 42
model.refresh()
assert model._focus_cache is None

# 概览日历: 合并口径 month_study / 跨零点 sleep / 黑雾
class CalendarDM(FocusMixin):
    study_data = {"2024-12-31": 2.5}
    focus_sessions = [dict(k="sleep", s="2024-12-31 23:00:00", e="2025-01-01 01:00:00")]
    hour_enabled = False
    def peer_ledgers(self):
        return [{"focus": [dict(k="sleep", s="2025-01-01 00:30:00", e="2025-01-01 02:00:00")]}]
    def month_study(self, prefix):
        return {"2024-12-31": 4.0} if prefix == "2024-12" else {}

class Clock(datetime):
    @classmethod
    def now(cls):
        return cls(2025, 1, 1, 4)

cal_model = StatsModel(None, CalendarDM(), _Net())
with patch("pages.stats_model.datetime", Clock):
    cal_model.show()
    assert cal_model.web_action({"id": "cal_kind", "value": "sleep"})
    cells = cal_model.web_model()["cal"]["cells"]
    assert any(c["day"] == 1 and c["hours"] == 2.0 for c in cells), cells
    assert cal_model.web_action({"id": "cal_kind", "value": "idle"})
    cells = cal_model.web_model()["cal"]["cells"]
    assert any(c["day"] == 1 and c["hours"] == 2.0 for c in cells), cells
    assert cal_model.web_action({"id": "cal_kind", "value": "sleep"})
    assert cal_model.web_action({"id": "cal_offset", "value": "prev"})
    cells = cal_model.web_model()["cal"]["cells"]
    assert any(c["day"] == 31 and c["hours"] == 1.0 for c in cells), cells
    assert cal_model.web_action({"id": "cal_kind", "value": "study"})
    cells = cal_model.web_model()["cal"]["cells"]
    assert any(c["day"] == 31 and c["hours"] == 4.0 for c in cells), cells
    cal_model.fog = lambda: 123
    cal_model.refresh()
    fog_cal = cal_model.web_model()["cal"]
    assert fog_cal["title"] == "???" and fog_cal["total"].endswith("???")
    assert not cal_model.web_action({"id": "bad", "value": ""})

# WebSidebar 无宿主后仍能正常通过回调通知并管理 visible / destroy 状态
nav = WebSidebar(None, {}, lambda: [], lambda: "cal", lambda key: None)
changed = []
nav._on_change = lambda: changed.append(True)
nav.show()
assert len(changed) == 1
nav.notify()
assert len(changed) == 2
nav.hide()
assert nav._visible is False
nav.destroy()
nav.notify()
assert len(changed) == 2

shutil.rmtree(_TMP, ignore_errors=True)
print("stats check OK (通过记录 / 违规记录 / 专注图异步刷新 / 概览日历 / 侧栏)")
