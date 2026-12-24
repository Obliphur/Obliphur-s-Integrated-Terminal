import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("stats_ui_check")      # 临时文件放在 %TEMP%\OIT 里, 退出时整个删掉 (tempstore.py)

import os
import re
import shutil
import tempfile
import tkinter as tk
from datetime import datetime
from unittest.mock import patch

# 用临时目录当用户目录: 检查不会碰真实的数据 (违规记录要写文件)
_TMP = tempfile.mkdtemp(prefix="oit_stats_check_")
os.environ["USERPROFILE"] = _TMP
os.environ["APPDATA"] = os.path.join(_TMP, "AppData", "Roaming")
os.environ["LOCALAPPDATA"] = os.path.join(_TMP, "AppData", "Local")

import config
config.UI_SCALE = 1.0
import contract as C
from data_manager import DataManager, VIOLATION_KEEP
from pages.stats_page import StatsPage, CONTRACT_ROWS, VIOLATION_ROWS, _level_text

root = tk.Tk()
root.withdraw()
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


class _Net:
    def usage_by_reason(self, prefix):
        return {}


page = StatsPage(root, dm, _Net())
page.pack(fill="both", expand=True)


def rec(i, result="completed", orig=("long3", "tired3", "silent", "music"), terms=("long3", "tired2", "silent")):
    return {"id": i, "end": f"2026-10-{i:02d}T10:00:00", "result": result,
            "orig": list(orig), "terms": list(terms), "orig_level": i + 2, "level": i}


# 第 7 条没有失效 (初始等级和结算等级一样) → 只显示一个数字
hist = [rec(1), rec(2, "failed"), rec(3), rec(4, "abandoned"), rec(5), rec(6),
        dict(rec(7), orig_level=7, level=7)]
page.contract_log = lambda: hist
page.fog = lambda: None
page._set_page("contracts")
root.update()
rows = page.contract_rows.winfo_children()
assert len(rows) == CONTRACT_ROWS, [type(r).__name__ for r in rows]
labels = []
for row in rows:
    labels += [w.cget("text") for w in row.winfo_children() if isinstance(w, tk.Label)]
assert "6[8-2]" in labels and "5[7-2]" in labels and "3[5-2]" in labels and "1[3-2]" in labels, labels
assert "7" in labels and "7[9-2]" not in labels, labels      # 最新那条没失效: 只写 7
assert "等级" in labels

# 点一条 → 弹出词条: 降级的写降级后的名字, 失效的变灰
page._show_contract(9, 7, C.record_rows(hist[5]))
root.update()
dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
texts = []


def walk(w):
    for c in w.winfo_children():
        if isinstance(c, tk.Label):
            texts.append((c.cget("text"), str(c.cget("fg"))))
        walk(c)


walk(dlg)
names = [t for t, _ in texts]
assert any(t.startswith("环境:持久战-III") for t in names), names
assert any(t.startswith("环境:疲惫-II") for t in names), names
assert any(t.startswith("环境:无言为真") for t in names), names


def fg_of(prefix: str) -> str:
    return next(fg for t, fg in texts if t.startswith(prefix))


assert fg_of("环境:乐理之灾") == config.COLORS["text_dim"]
assert fg_of("环境:疲惫-II") == config.COLORS["text"]
dlg.destroy()

# 黑雾: 补满 5 条; 初始等级 -50 ~ 99, 失效等级 1 ~ 30; 词条随机
page.contract_log = lambda: hist[:2]          # 只有 2 条真实的
page.fog = lambda: 12345
page._contract_sig = None
page.refresh()
root.update()
rows = page.contract_rows.winfo_children()
assert len(rows) == CONTRACT_ROWS, len(rows)


def parse_level(text: str):
    # 写法: 最终等级[最初等级-扣的等级], 没扣过只写最终等级 (contract.level_label)
    m = re.match(r"^(-?\d+)\[(-?\d+)-(-?\d+)\]$", text)
    if m:
        return int(m.group(2)), int(m.group(1))
    m = re.match(r"^(-?\d+)$", text)
    assert m, text
    return int(m.group(1)), int(m.group(1))


for row in rows:
    lv = [w.cget("text") for w in row.winfo_children()
          if isinstance(w, tk.Label) and re.match(r"^-?\d+(\[-?\d+--?\d+\])?$", w.cget("text"))][0]
    a, b = parse_level(lv)
    assert -50 <= a <= 99 and 1 <= b <= 30, lv
# 同一个合约 (同一个种子) 里反复刷不变
before = [w.cget("text") for r in rows for w in r.winfo_children() if isinstance(w, tk.Label)]
page._contract_sig = None
page.refresh()
root.update()
after = [w.cget("text") for r in page.contract_rows.winfo_children() for w in r.winfo_children() if isinstance(w, tk.Label)]
assert before == after
# 假数据的词条也是随机的
data = page._contract_rows_data()
page._show_contract(data[0][0][0], data[0][0][1], data[0][1])
root.update()
dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
assert len(dlg.winfo_children()) > 0
dlg.destroy()

assert _level_text(-5, 3) == "3" and _level_text(12, 9) == "9[12-3]"
assert _level_text(7, 7) == "7" and _level_text(-5, -5) == "-5" and _level_text(-8, -3) == "-3"
page.fog = lambda: None
page.contract_log = lambda: []
page._contract_sig = None
page.refresh()
root.update()
assert len(page.contract_rows.winfo_children()) == 1        # "还没有顺利完成的合约."

# ---------- 合约页: 通过记录 / 违规记录 两个模式 ----------

assert "violations" not in page.tab_btns, "违规记录不再是单独一栏"
assert "contracts" in page.tab_btns and set(page.contract_btns) == {"done", "violations"}
assert VIOLATION_ROWS == VIOLATION_KEEP == 15

# 存: 只留最近 15 条, 新的在前, 换一个 DataManager 也能读回来
for i in range(20):
    dm.add_violation(f"⚠ 违反合约: 第 {i} 次 · 目标生命值 1 / 4\n违反一次  ·  危机等级 3")
assert len(dm.violations) == 15, len(dm.violations)
assert "第 19 次" in dm.recent_violations()[0]["text"]
assert "第 5 次" in dm.recent_violations()[-1]["text"]
dm2 = DataManager()
assert len(dm2.violations) == 15 and dm2.recent_violations()[0]["text"] == dm.recent_violations()[0]["text"]

page.violation_log = lambda: dm.recent_violations()
page.contract_log = lambda: hist
page.fog = lambda: None
page._violation_sig = None
page._contract_sig = None

# 通过记录在左, 违规记录在右
order = [w.cget("text") for w in page.contract_mode_bar.pack_slaves()]
assert order == ["通过记录", "违规记录"], order

page._set_page("contracts")                      # 默认: 通过记录
root.update()
assert page.contract_mode == "done"
assert page.contracts_body.winfo_manager() == "pack" and page.violations_body.winfo_manager() == ""
assert len(page.contract_rows.winfo_children()) == CONTRACT_ROWS

page._set_contract_mode("violations")            # 切到违规记录
root.update()
assert page.violations_body.winfo_manager() == "pack" and page.contracts_body.winfo_manager() == ""
rows = page.violation_rows.winfo_children()
assert len(rows) == VIOLATION_ROWS, len(rows)
texts0 = [w.cget("text") for w in rows[0].winfo_children() if isinstance(w, tk.Label)]
assert any("第 19 次" in t for t in texts0) and any("目标生命值" in t for t in texts0), texts0
assert texts0[0].count(":") == 1, texts0          # 上面一行是时间
# 滚动: 整条违规记录栏都能滚 (不只是右边的滚动条)
assert page.violation_area.canvas.bind("<MouseWheel>")
assert all(r.bind("<MouseWheel>") for r in rows), "每一行都要绑上滚轮"

# 两个板块都不再有小字描述
small = []
for body in (page.contracts_body, page.violations_body):
    def walk(w):
        for c in w.winfo_children():
            if isinstance(c, tk.Label):
                small.append(c.cget("text"))
            walk(c)
    walk(body)
assert not any("最近 5 条" in t or "最近 15 条" in t for t in small), small

# 黑雾: 全部换成 ???, 不足 15 条补满
page.fog = lambda: 12345
page._violation_sig = None
page.refresh()
root.update()
rows = page.violation_rows.winfo_children()
assert len(rows) == VIOLATION_ROWS, len(rows)
for r in rows:
    ts = [w.cget("text") for w in r.winfo_children() if isinstance(w, tk.Label)]
    assert ts == ["???", "???"], ts

# 只有 3 条真记录时黑雾照样补满 15 条 ???
page.fog = lambda: None
page.violation_log = lambda: dm.recent_violations()[:3]
page._violation_sig = None
page.refresh()
root.update()
assert len(page.violation_rows.winfo_children()) == 3
page.fog = lambda: 7
page._violation_sig = None
page.refresh()
root.update()
assert len(page.violation_rows.winfo_children()) == 15

# 空
page.fog = lambda: None
page.violation_log = lambda: []
page._violation_sig = None
page.refresh()
root.update()
assert len(page.violation_rows.winfo_children()) == 1        # "还没有违规记录."

# 切回通过记录
page._set_contract_mode("done")
root.update()
assert page.contracts_body.winfo_manager() == "pack" and page.violations_body.winfo_manager() == ""

# 再打开一次合约页: 又回到通过记录 (上次停在违规记录也一样)
page._set_contract_mode("violations")
root.update()
page._set_page("net")
root.update()
page._set_page("contracts")
root.update()
assert page.contract_mode == "done"
assert page.contracts_body.winfo_manager() == "pack" and page.violations_body.winfo_manager() == ""

# 跨午夜的专注、暂停、对端休息和外出；计算使用快照而非后续修改的记录。
from datetime import datetime, timedelta
import time
from data_manager.data_focus import compute_focus_days
from pages.web_page import WebPageAdapter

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

page._set_page("focus")
page._set_page("net")
assert page._focus_job is None and page._focus_poll is None
page._set_page("focus")
deadline = time.monotonic() + 5
while page._focus_job is not None and time.monotonic() < deadline:
    root.update()
    time.sleep(.01)
assert page._focus_days[0][1][0] == (600, 1800)
page.refresh()
assert page._focus_job is None, "相同快照不重复提交计算"
root.geometry("950x680+5000+5000")
root.deiconify()
root.update()
items = page.focus_cv.find_all()
assert len(items) > 600
page._draw_focus()
assert items == page.focus_cv.find_all()
page.fog = lambda: 42
page.refresh()
assert page._focus_cache is None
# 日历：网页模式不创建单元格控件，不遍历控件树，回退后的原生文本一致。
from unittest.mock import patch, Mock
from pages.calendar_page import CalendarPage
from pages.web_page import WebSidebar
from data_manager.data_focus import FocusMixin

class CalendarDM(FocusMixin):
    study_data = {"2024-12-31": 2.5}
    focus_sessions = [dict(k="sleep", s="2024-12-31 23:00:00", e="2025-01-01 01:00:00")]
    def peer_ledgers(self):
        return [{"focus": [dict(k="sleep", s="2025-01-01 00:30:00", e="2025-01-01 02:00:00")]}]
    def month_study(self, prefix):
        return {"2024-12-31": 4.0} if prefix == "2024-12" else {}      # 合并其他设备 / 外出的口径, 不是本机 study_data 的 2.5

class Clock(datetime):
    @classmethod
    def now(cls):
        return cls(2025, 1, 1, 4)

with patch("pages.web_page.is_webview2_available", return_value=False), patch("pages.calendar_page.datetime", Clock):
    cal = WebPageAdapter(root, lambda parent: CalendarPage(parent, CalendarDM()))
    delegate = cal._delegate
    cal._visible = True
    delegate.set_web_mode(True)
    delegate.show()
    def switch(key):
        return cal._handle_action({"id": key, "type": "invoke"})["state"]["model"]
    assert not hasattr(cal, "_walk")
    with patch.object(delegate, "_build_ui", side_effect=AssertionError("日历不应构建原生控件")):
        assert switch("sleep")["cells"][2] == "1\n2.0h"
        assert switch("idle")["cells"][2] == "1\n2.0h"
        switch("sleep")
        assert "31\n1.0h" in switch("prev")["cells"]
        assert "31\n4.0h" in switch("study")["cells"], "专注格应按合并口径的 month_study 显示"
        assert not delegate.winfo_children()
        delegate.fog = lambda: 123
        model = switch("current")
        assert model["title"] == "???" and model["total"].endswith("???")
        assert not cal._handle_action({"type": "invoke", "id": "bad"})["ok"]
    delegate.set_web_mode(False)
    delegate.refresh()
    assert [lbl.cget("text") for row in delegate.cells for lbl in row] == model["cells"]
    nav = WebSidebar(root, {}, lambda: [], lambda: "cal", lambda key: None)
    nav._server = Mock()
    nav.show()
    for _ in range(10):
        nav.notify()
    root.update_idletasks()
    nav._server.notify.assert_called_once_with("update")
    nav.hide()
    nav.notify()
    root.update_idletasks()
    assert nav._server.notify.call_count == 1
    nav.destroy()
root.destroy()
shutil.rmtree(_TMP, ignore_errors=True)
print("stats check OK (通过记录 / 违规记录 / 专注图异步刷新 / 日历 / 侧栏)")
