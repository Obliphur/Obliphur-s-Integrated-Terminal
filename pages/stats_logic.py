# -*- coding: utf-8 -*-
"""统计、日历与成就的纯常量及无 UI 依赖辅助函数（零 Tkinter 依赖）。"""

import random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import config
import contract as C
import window_guard
from achievements import ACHIEVEMENTS, BY_ID, is_english_name
from config import COLORS, fmt_hm
from data_manager import tally_items
from i18n import tr
from prescript import IDLE_ENTRIES

# ---- 日历 ----
DAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
MONTHS_ZH = ("1 月", "2 月", "3 月", "4 月", "5 月", "6 月",
             "7 月", "8 月", "9 月", "10 月", "11 月", "12 月")
FOG_MIN, FOG_MAX = 16, 80
KINDS = ("study", "break", "idle", "sleep")
KIND_TEXT = {"study": "专注", "break": "休息", "idle": "空闲", "sleep": "睡眠"}
TOTAL_TEXT = {"break": "休息合计: {h:.1f} h", "idle": "空闲合计: {h:.1f} h", "sleep": "睡眠合计: {h:.1f} h"}

# ---- 统计 ----
JOURNAL_TEXT = IDLE_ENTRIES["X"]["body"]
JOURNAL_FLAG = "journal_view"
JOURNAL_GAP = 2 * 3600
PALETTE = config.CHART_PALETTE
OTHER_BELOW = 0.01
OTHER_TIP_LINES = 25
FOG_ITEMS = 10
CONTRACT_ROWS = 5
VIOLATION_ROWS = 15

_focus_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="oit-focus-chart")


def journal_wait(viewed: str, now: datetime) -> float:
    """上一次看日志是 viewed 的话, 还要等多少秒才能再看; 0 = 现在可以看。"""
    try:
        at = datetime.fromisoformat(str(viewed))
    except ValueError:
        return 0.0
    return min(float(JOURNAL_GAP), max(0.0, JOURNAL_GAP - (now - at).total_seconds()))


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _level_text(orig, level) -> str:
    """一条合约的等级: 最终等级[最初等级-扣的等级] (没扣过只写最终等级)。"""
    return C.level_label(_int(level), _int(orig))


def _fog_contracts(seed) -> list:
    """黑雾: 5 条假记录。"""
    ids = [t[0] for t in C.TERMS]
    out = []
    for i in range(CONTRACT_ROWS):
        rnd = random.Random(f"{seed}/contracts/{i}")
        rows = [(C.BY_ID[t][2], t, rnd.random() < 0.35, "") for t in rnd.sample(ids, rnd.randint(2, 5))]
        out.append(((rnd.randint(0, 99), rnd.randint(1, 30)), rows, {}))
    return out


class StatsLogicMixin:
    """不依赖任何 UI 控件的统计页数据与格式化方法。"""

    def _data(self, prefix: str):
        seed = self.fog()
        if seed is not None:
            rnd = random.Random(f"{seed}/{self.page}/{prefix}")
            return {"???" + "\u200b" * i: rnd.uniform(1, 9) * 3600 for i in range(FOG_ITEMS)}
        if self.page == "log":
            return self.dm.hour_activity_seconds(prefix)
        if self.page == "window":
            names = {window_guard.BLANK: tr("空白"), window_guard.UNKNOWN: tr("未知程序")}
            for led in (self.dm.peer_ledgers_by_id() or {}).values():
                labels = led.get("labels") if isinstance(led.get("labels"), dict) else {}
                for k, v in labels.items():
                    names.setdefault(k, str(v))
            out = {}
            for k, v in self.dm.window_seconds(prefix, self.device).items():
                n = names.get(k, k)
                out[n] = out.get(n, 0.0) + v
            return out
        return tally_items(self.net.usage_by_reason(prefix))

    def _color(self, i: int, name: str) -> str:
        if self.page == "window" and name == tr("空白"):
            return COLORS["chart_empty"]
        return PALETTE[i] if i < len(PALETTE) else COLORS["chart_other"]

    def _other_text(self, col) -> str:
        items = col["other"]
        total = sum(v for _, v in items) or 1.0
        grand = col["grand"] or total
        pct_mode = self.mode.get(self.page, "pct") == "pct"
        lines = [f"{k}    {v / grand * 100:.2f}%" if pct_mode else f"{k}    {fmt_hm(v)}"
                 for k, v in items[:OTHER_TIP_LINES]]
        if len(items) > OTHER_TIP_LINES:
            lines.append(tr("…以及另外 {n} 项").format(n=len(items) - OTHER_TIP_LINES))
        return "\n".join(lines)

    def _contract_rows_data(self) -> list:
        seed = self.fog()
        if seed is not None:
            return [x + ("",) for x in _fog_contracts(seed)]
        recs = C.recent_completed(self.contract_log(), CONTRACT_ROWS)
        return [((int(r.get("orig_level") or r.get("level") or 0), int(r.get("level") or 0)),
                 C.record_rows(r), C.record_marks(r), str(r.get("joint") or "")) for r in recs]

    def _violation_rows_data(self) -> list:
        if self.fog() is not None:
            return [("???", "???")] * VIOLATION_ROWS
        data = []
        for rec in list(self.violation_log() or [])[:VIOLATION_ROWS]:
            if not isinstance(rec, dict):
                continue
            text = str(rec.get("text") or "").strip()
            if text:
                data.append((str(rec.get("at") or "???"), text))
        return data

    @staticmethod
    def _day_label(day: datetime, today: bool, fog: bool = False) -> str:
        if fog:
            return "???"
        wd = DAYS[day.weekday()]
        return tr("今天") + f" {wd}" if today else f"{day:%m-%d} {wd}"

    @staticmethod
    def _fmt_min(sec: float) -> str:
        if 0 < sec < 30:
            return "<1"
        return str(int(round(sec / 60.0)))


# ---- 成就 ----
def ach_name(aid: str) -> str:
    name = BY_ID[aid][1]
    return name if is_english_name(name) else tr(name)


def ach_text(aid: str) -> str:
    text = BY_ID[aid][2]
    return text if is_english_name(text) else tr(text)
