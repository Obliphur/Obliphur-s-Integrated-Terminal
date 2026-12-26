"""统计页的网页模型。只借用宿主的定时器，不创建或读取 Tk 控件。"""

import calendar as _cal
import random
from datetime import datetime, timedelta

import contract as C
from config import COLORS, fmt_hm
from data_manager import month_prefixes
from data_manager.data_focus import compute_focus_days
from i18n import tr
from .contract_logic import marks, term_line, term_short
from .stats_logic import (DAYS as _CAL_DAYS, FOG_MAX as _FOG_MAX, FOG_MIN as _FOG_MIN,
                          JOURNAL_FLAG, JOURNAL_TEXT, KIND_TEXT as _CAL_KINDS,
                          MONTHS_ZH as _MONTHS_ZH, OTHER_BELOW, PALETTE,
                          TOTAL_TEXT as _CAL_TOTALS, StatsLogicMixin,
                          _focus_worker, _level_text, journal_wait)
from .ui_perf import measure


_TABS = (("overview", "📅  概览"), ("time", "⏱  时间"), ("records", "📝  记录"),
         ("contracts", "⚔  合约"), ("ach", "🏆  成就"))
_TIME_MODES = (("focus", "专注计时"), ("window", "窗口"))
_REC_MODES = (("journal", "日志"), ("log", "整点记录"), ("net", "联网理由"))


def _terms(rows, combos):
    """保留记录的组合顺序、降级前名称和失效标记。"""
    result = []
    for level, tid, void, orig in rows:
        combo = C.COMBOS_BY_ID.get(combos.get(tid)) if not void else None
        color = ""
        if combo:
            key = combo["color"]
            color = "#d9a400" if key == "yellow" else C.COMBO_COLORS[key]
        text = term_line(tid)
        if orig:
            text += tr("   [原 {name}]", name=term_short(orig))
        if void:
            text += "   [已失效]"
        result.append({"marks": marks(level) or "—", "text": text, "void": void, "color": color,
                       "combo": combo["name"] if combo else "", "effect": combo["desc"] if combo else ""})
    return result


class StatsModel:
    # 仅复用不涉及控件的统计口径，原生页仍可独立回退。
    _data = StatsLogicMixin._data
    _color = StatsLogicMixin._color
    _other_text = StatsLogicMixin._other_text
    _contract_rows_data = StatsLogicMixin._contract_rows_data
    _violation_rows_data = StatsLogicMixin._violation_rows_data

    def __init__(self, master, data_manager, net_guard, focus_live=None):
        self.master = master
        self.dm = data_manager
        self.net = net_guard
        self.focus_live = focus_live
        self.notify_changed = None
        self.fog = lambda: None
        self.contract_log = lambda: []
        self.violation_log = lambda: []
        self.journal_logs = lambda: []
        self.journal_get = lambda: self.dm.daily_flag(JOURNAL_FLAG)
        self.journal_set = lambda now: self.dm.set_daily_flag(JOURNAL_FLAG, now.strftime("%Y-%m-%dT%H:%M:%S"))
        self.journal_synced = None
        self.cal_live = lambda: None
        self.ach_store = None
        self.page = "overview"
        self.time_mode = "focus"
        self.rec_mode = "log"
        self.cal_kind = "study"
        self.cal_offset = 0
        self.cal_day = ""
        self.mode = {"log": "pct", "net": "pct", "window": "pct"}
        self.month = "this"
        self.device = "all"
        self.contract_mode = "done"
        self._journal_open = False
        self._model = None
        self._seed = None
        self._hidden = False
        self._focus_days = []
        self._focus_cache = self._pending = None
        self._focus_job = self._focus_poll = self._tick = None

    def show(self):
        # 重进时不能因上次停留在日志而消耗阅读机会。
        self._hidden = self._journal_open = False
        self.page = "overview"
        self.cal_offset = 0
        self.refresh()

    def hide(self):
        self._hidden = True
        self._journal_open = False
        self._stop_focus()
        self._model = {"view": "stats", "hidden": True}

    def web_model(self):
        if not self._hidden and (self._model is None or self._seed != self.fog()):
            self.refresh()
        return self._model

    def _tabs(self):
        return {key: tr(label) for key, label in _TABS if key != "ach" or self.ach_store is not None}

    def _rec_modes(self):
        return {k: tr(v) for k, v in _REC_MODES if k != "log" or self.dm.hour_enabled}

    def _time_modes(self):
        return {k: tr(v) for k, v in _TIME_MODES}

    def _active_subpage(self):
        if self.page == "time":
            return self.time_mode
        if self.page == "records":
            return self.rec_mode if self.rec_mode in self._rec_modes() else "net"
        return self.page

    def _devices(self):
        devices = {"all": "全部设备"}
        devices.update((k, "本机" if k == "self" else n) for k, n in self.dm.window_devices())
        return devices if len(devices) > 2 else {}

    def _cal_kind_hours(self, kind, prefix, now):
        year, month = int(prefix[:4]), int(prefix[5:7])
        floor = self.dm._focus_floor(now)
        days = [datetime(year, month, day) for day in range(1, _cal.monthrange(year, month)[1] + 1)]
        days = [day for day in days if floor <= day <= now]
        if not days:
            return {}
        live = self.cal_live() if prefix == now.strftime("%Y-%m") else None
        data = self.dm.days_kinds(days, live, now)
        return {day.strftime("%Y-%m-%d"): values[kind] / 3600.0 for day, values in data.items()}

    def _cal_day_hours(self, date_str, now):
        if self._seed is not None or not date_str:
            return None
        prefix = date_str[:7]
        study_fn = getattr(self.dm, "month_study", None)
        study_m = study_fn(prefix) if callable(study_fn) else {k: v for k, v in self.dm.study_data.items() if k.startswith(prefix)}
        try:
            day = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return None
        floor = self.dm._focus_floor(now)
        if floor <= day <= now:
            live = self.cal_live() if prefix == now.strftime("%Y-%m") else None
            values = self.dm.day_kinds(day, live, now)
            return {
                "date": date_str,
                "study": round(float(values.get("study", 0.0)) / 3600.0, 1),
                "break": round(float(values.get("break", 0.0)) / 3600.0, 1),
                "idle": round(float(values.get("idle", 0.0)) / 3600.0, 1),
                "sleep": round(float(values.get("sleep", 0.0)) / 3600.0, 1),
            }
        return {
            "date": date_str,
            "study": round(float(study_m.get(date_str, 0.0)), 1),
            "break": 0.0,
            "idle": 0.0,
            "sleep": 0.0,
        }

    def _overview(self):
        now = datetime.now()
        y, mo = now.year, now.month
        if self.cal_offset < 0:
            y, mo = (y - 1, 12) if mo == 1 else (y, mo - 1)
        prefix = f"{y}-{mo:02d}"
        today = now.strftime("%Y-%m-%d")
        title = tr("{year} 年 {month}").format(year=y, month=_MONTHS_ZH[mo - 1])
        if self._seed is not None:
            rnd = random.Random(f"{self._seed}/{prefix}")
            month_data = {f"{prefix}-{d:02d}": round(rnd.uniform(_FOG_MIN, _FOG_MAX), 1)
                          for d in range(1, 32) if f"{prefix}-{d:02d}" <= today}
            title, total = "???", tr("合计: ???")
        elif self.cal_kind != "study":
            month_data = self._cal_kind_hours(self.cal_kind, prefix, now)
            total = tr(_CAL_TOTALS[self.cal_kind]).format(h=sum(month_data.values()))
        else:
            study_fn = getattr(self.dm, "month_study", None)
            month_data = study_fn(prefix) if callable(study_fn) else {k: v for k, v in self.dm.study_data.items() if k.startswith(prefix)}
            total = tr("合计: {h:.1f} h").format(h=sum(month_data.values()))
        cells = []
        for week in _cal.monthcalendar(y, mo):
            for day in week:
                if not day:
                    cells.append({"day": 0, "date": "", "hours": 0.0, "label": ""})
                else:
                    ds = f"{prefix}-{day:02d}"
                    hrs = float(month_data.get(ds, 0.0))
                    cells.append({"day": day, "date": ds, "hours": round(hrs, 1),
                                  "label": f"{hrs:.1f}h" if hrs > 0 else ""})
        selected_day = self.cal_day if self.cal_day.startswith(prefix) else (today if prefix == today[:7] else "")
        day_detail = self._cal_day_hours(selected_day, now) if selected_day else None
        # GitHub 风格长期学习热力图（近 16 周 / 112 天，黑雾期间隐藏真实分布）
        heatmap = []
        end_day = now.date()
        start_day = end_day - timedelta(days=111)
        if self._seed is None:
            study_all = getattr(self.dm, "study_data", {}) or {}
            cur = start_day
            while cur <= end_day:
                ds = cur.strftime("%Y-%m-%d")
                hrs = round(float(study_all.get(ds, 0.0)), 1)
                heatmap.append({"date": ds, "hours": hrs})
                cur += timedelta(days=1)
        return {
            "cal": {
                "title": title, "total": total, "days": list(_CAL_DAYS),
                "cells": cells, "today": today, "selected": selected_day,
                "kind": self.cal_kind, "kinds": dict(_CAL_KINDS),
                "previous": self.cal_offset < 0, "detail": day_detail,
                "heatmap": heatmap,
            }
        }

    def _achievements(self):
        from .stats_logic import ACHIEVEMENTS, ach_name, ach_text
        items = []
        for aid, _, _, hidden, note in ACHIEVEMENTS:
            got = self.ach_store.at(aid)
            name = tr("???") if (hidden and not got) else ach_name(aid)
            desc = ach_text(aid) if got else ""
            if got and note:
                desc = f"{desc} · {note}".strip(" ·")
            items.append({
                "name": name,
                "desc": desc,
                "date": got.strftime("%Y-%m-%d") if got else "",
                "done": bool(got),
            })
        return {"ach": {"count": len(self.ach_store.unlocked), "total": len(ACHIEVEMENTS), "items": items}}

    def web_action(self, body):
        if self._hidden or not isinstance(body, dict) or body.get("type", "invoke") != "invoke":
            return False
        key, value = body.get("id"), body.get("value")
        if not isinstance(value, str):
            return False
        if key == "page":
            if value in ("focus", "window"):
                self.page, self.time_mode = "time", value
            elif value in ("journal", "log", "net"):
                self.page = "records"
                self.rec_mode = value if value in self._rec_modes() else "net"
            elif value in self._tabs():
                if value == "contracts":
                    self.contract_mode = "done"
                if value != "records" or self.rec_mode != "journal":
                    self._journal_open = False
                self.page = value
            else:
                return False
        elif key == "time_mode" and self.page == "time" and value in self._time_modes():
            self.time_mode = value
        elif key == "rec_mode" and self.page == "records" and value in self._rec_modes():
            if value != "journal":
                self._journal_open = False
            self.rec_mode = value
        elif key == "cal_kind" and self.page == "overview" and value in _CAL_KINDS:
            self.cal_kind = value
        elif key == "cal_offset" and self.page == "overview" and value in ("prev", "next"):
            self.cal_offset = -1 if value == "prev" else 0
            self.cal_day = ""
        elif key == "cal_day" and self.page == "overview" and len(value) == 10:
            self.cal_day = value
        elif key == "month" and self._active_subpage() in self.mode and value in ("this", "last"):
            self.month = value
        elif key == "mode" and self._active_subpage() in self.mode and value in ("pct", "total"):
            self.mode[self._active_subpage()] = value
        elif key == "device" and self._active_subpage() == "window" and value in self._devices():
            self.device = value
        elif key == "contract_mode" and self.page == "contracts" and value in ("done", "violations"):
            self.contract_mode = value
        else:
            return False
        self.refresh()
        return True

    def refresh(self):
        if self._hidden:
            return
        tabs = self._tabs()
        if self.page not in tabs:
            self.page = "overview"
        self._seed = self.fog()
        sub = self._active_subpage()
        if sub != "focus":
            self._stop_focus()
        model = {"view": "stats", "title": tr("📊  统计"), "page": self.page, "subpage": sub, "tabs": tabs}
        if self.page == "overview":
            model.update(self._overview())
        elif self.page == "ach" and self.ach_store is not None:
            model.update(self._achievements())
        elif self.page == "time":
            model["time_modes"] = self._time_modes()
            model["time_mode"] = sub
            if sub == "focus":
                self._load_focus()
                model.update(self._focus_chart())
            else:
                devices = self._devices()
                if self.device not in devices:
                    self.device = "all"
                model.update(devices=devices, device=self.device)
                model.update(self._pie_for("window"))
        elif self.page == "records":
            model["rec_modes"] = self._rec_modes()
            model["rec_mode"] = sub
            if sub == "journal":
                model.update(self._journal())
            else:
                model.update(self._pie_for(sub))
        elif self.page == "contracts":
            model["contract_mode"] = self.contract_mode
            if self.contract_mode == "violations":
                model.update(heading=tr("⚠  违规记录"), violations=self._violation_rows_data())
            else:
                model.update(heading=tr("⚔  合约记录"), detail_title=tr("⚔  合约词条"))
                model["contracts"] = [
                    {"level": _level_text(a, b), "joint": tr("🤝 {who}", who=who) if who else "",
                     "terms": _terms(terms, combos)}
                    for (a, b), terms, combos, who in self._contract_rows_data()]
        self._model = model

    def _pie_for(self, target_page):
        saved = self.page
        self.page = target_page
        try:
            return self._pie()
        finally:
            self.page = saved

    def _journal(self):
        if self._seed is not None:
            return {"text": "???"}
        if not self._journal_open:
            now = datetime.now()
            left = journal_wait(self.journal_get(), now)
            if left > 0:
                return {"text": "已经看过了.", "note": f"{fmt_hm(left)} 之后才能再看."}
            self.journal_set(now)
            self._journal_open = True
            if self.journal_synced:
                self.journal_synced()
        return {"text": tr(JOURNAL_TEXT), "note": "2 小时只能看一次.",
                "logs": [(str(day), str(text)) for day, text in self.journal_logs()]}

    def _pie(self):
        this, last = month_prefixes()
        label, prefix = ("上月", last) if self.month == "last" else ("本月", this)
        pct = self.mode[self.page] == "pct"
        items = sorted(self._data(prefix).items(), key=lambda pair: (-pair[1], pair[0]))
        total = sum(v for _, v in items)
        main = [(k, v) for k, v in items if total > 0 and v / total >= OTHER_BELOW][:len(PALETTE)]
        other = items[len(main):]
        slices = []
        if other and total > 0:
            main.append(("???" if self._seed is not None else "其他", sum(v for _, v in other)))
        for i, (name, seconds) in enumerate(main):
            grouped = bool(other) and i == len(main) - 1
            color = COLORS["chart_other"] if grouped else self._color(i, name)
            ratio = seconds / total
            value = f"{ratio:.1%}" if pct else fmt_hm(seconds)
            tip = self._other_text({"other": other, "grand": total}) if grouped else ""
            slices.append({"name": name, "value": value, "ratio": ratio, "color": color, "tip": tip,
                           "ink": COLORS["text_dim" if color == COLORS["chart_empty"] else "on_accent"],
                           "label": (f"{ratio:.0%}" if pct else value) if ratio >= .06 else ""})
        return {"heading": f"{label} · {prefix}", "month": self.month, "mode": self.mode[self.page],
                "duration": fmt_hm(total), "total": f"合计 {fmt_hm(total)} · {len(items)} 项", "slices": slices, "empty": COLORS["chart_empty"]}

    def _stop_focus(self):
        for timer in (self._focus_poll, self._tick):
            if timer is not None:
                self.master.after_cancel(timer)
        if self._focus_job is not None:
            self._focus_job.cancel()
        self._focus_job = self._pending = self._focus_poll = self._tick = None

    def _focus_tick(self):
        self._tick = None
        if self.page == "focus" and not self._hidden:
            self.refresh()
            if self.notify_changed:
                self.notify_changed()

    def _load_focus(self):
        now = datetime.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        days = [today - timedelta(days=i) for i in range(self.dm.FOCUS_DAYS)]
        if self._seed is not None:
            self._stop_focus()
            self._focus_cache = None
            self._focus_days = []
            for day in days:
                rnd = random.Random(f"{self._seed}/focus/{day:%Y-%m-%d}")
                hours = []
                for h in range(24):
                    st = rnd.choice((0, 0, rnd.uniform(0, 3600), 3600))
                    br = rnd.uniform(0, 3600 - st)
                    hours.append((st, br) if day + timedelta(hours=h) <= now else (0, 0))
                self._focus_days.append((day, hours))
        else:
            live = self.focus_live() if self.focus_live else None
            with measure("focus.snapshot"):
                snapshot = self.dm.focus_snapshot(days, live)
            if snapshot != self._pending:
                if self._focus_job is not None:
                    self._stop_focus()
                if snapshot != self._focus_cache:
                    # 跨日或刚退出黑雾时，等待新快照期间不展示旧数据。
                    if self._focus_cache is None or not self._focus_days or self._focus_days[0][0] != today:
                        self._focus_days = []
                    self._pending = snapshot
                    self._focus_job = _focus_worker.submit(compute_focus_days, snapshot)
                    self._focus_poll = self.master.after(12, self._finish_focus)
        if self._tick is None:
            self._tick = self.master.after(60000, self._focus_tick)

    def _finish_focus(self):
        self._focus_poll = None
        job = self._focus_job
        if job is None:
            return
        if not job.done():
            self._focus_poll = self.master.after(12, self._finish_focus)
            return
        snapshot = self._pending
        self._focus_job = self._pending = None
        if self.fog() is not None or snapshot[-1][0][0].date() != datetime.now().date():
            self.refresh()
        else:
            self._focus_days = job.result()
            self._focus_cache = snapshot
            self._model = {**self._model, **self._focus_chart()}
        if self.notify_changed:
            self.notify_changed()

    def _focus_chart(self):
        now = datetime.now()
        fog = self._seed is not None
        days = []
        minute = StatsLogicMixin._fmt_min
        for i, (day, hours) in enumerate(self._focus_days):
            bars = []
            for h, (st, br) in enumerate(hours):
                future = day + timedelta(hours=h) > now
                blank = max(0, 3600 - st - br)
                body = ("尚未到来" if future else
                        f"专注 {minute(st)} 分 · 休息 {minute(br)} 分 · 空白 {minute(blank)} 分")
                date = "???" if fog else day.strftime("%m-%d")
                tip = f"{date}  {h:02d}:00–{(h + 1) % 24:02d}:00\n{body}"
                bars.append([st, br, future, tip])
            days.append({"day": StatsLogicMixin._day_label(day, i == 0, fog), "hours": bars,
                         "study": fmt_hm(sum(s for s, _ in hours)), "rest": fmt_hm(sum(b for _, b in hours))})
        return {"days": days, "study": COLORS["focus_study"], "rest": COLORS["focus_break"],
                "empty": COLORS["chart_empty"], "future": COLORS["chart_future"]}


CSS = r"""
.st-view{font-variant-numeric:tabular-nums;line-height:1.5;overflow-wrap:anywhere}
.st-view h2,.st-view h3{margin:0;font-weight:750;letter-spacing:-.015em}
.st-view h2{font-size:22px}
.st-view h3{font-size:16.5px}
.st-history{display:grid;gap:8px}
.st-line,.st-choices,.st-key,.st-record{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.st-line{justify-content:space-between;margin-bottom:14px}
.st-head{padding-bottom:14px;border-bottom:1px solid var(--border);margin-bottom:14px}
.st-nav{gap:10px 14px;margin-bottom:16px}
.st-panel-head{margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid color-mix(in srgb,var(--border) 75%,transparent)}
.st-panel-head strong{font-size:16px;font-weight:700;letter-spacing:-.01em}
.st-panel-head .st-dim{font-size:13px;padding:3px 11px;border-radius:999px;border:1px solid var(--border);background:var(--bg)}
.st-choices{display:inline-flex;gap:3px;padding:3px;border-radius:10px;border:1px solid var(--border);background:color-mix(in srgb,var(--bg-card) 85%,var(--bg))}
.st-choices>span{font-size:12.5px;color:var(--text-dim);padding:0 4px 0 8px}
.st-choices button{font-size:13px;padding:6px 12px;border-radius:7px;border:1px solid transparent;background:transparent;color:var(--text-dim);font-weight:500}
.st-choices button:hover:not(:disabled){background:color-mix(in srgb,var(--accent) 8%,transparent);border-color:transparent;color:var(--text)}
.st-choices button[aria-pressed=true]{background:var(--accent-fill);border-color:var(--accent-fill);color:var(--on-accent-fill);font-weight:600}
.st-sub{margin-left:auto;font-size:13px;color:var(--text-dim)}
.st-sub button[aria-pressed=true]{background:var(--text);color:var(--bg);border-color:var(--text)}
.st-keys{gap:12px;padding:5px 12px;border-radius:999px;border:1px solid var(--border);background:var(--bg-card);margin-bottom:0}
.st-key{gap:6px;font-size:12.5px;color:var(--text-dim)}
.st-panel,.st-dialog{border:1px solid var(--border);border-radius:14px;padding:20px 22px;background:var(--bg-card);color:var(--text);box-shadow:0 1px 2px rgba(0,0,0,.03)}
.st-panel h3,.st-dialog h3{margin-bottom:12px}
.st-article{white-space:pre-wrap;line-height:1.75;user-select:text}
.st-dim,.st-time{color:var(--text-dim);font-size:13.5px}
.st-entry{padding:14px 4px;border-top:1px solid var(--border);margin-top:4px;display:flex;flex-direction:column;gap:6px}
.st-entry:first-of-type{margin-top:12px}
.st-entry:last-child{padding-bottom:2px}
.st-accent{color:var(--accent);font-weight:600}
.st-record{gap:14px;width:100%;margin-top:10px;padding:15px 18px;border-radius:11px;text-align:left;background:var(--bg)}
.st-record:hover:not(:disabled){background:color-mix(in srgb,var(--accent) 5%,var(--bg));border-color:color-mix(in srgb,var(--accent) 50%,var(--border))}
.st-record strong{font-size:19px;letter-spacing:-.01em}
.st-record span:last-child{margin-left:auto}
.st-dialog{width:min(660px,92vw);max-height:88vh;overflow:auto;padding:22px 24px}
.st-dialog::backdrop{background:rgba(0,0,0,.42);backdrop-filter:blur(2px)}
.st-term{display:grid;grid-template-columns:4.2em 1fr;gap:10px;margin:10px 0;white-space:pre-wrap;line-height:1.55}
.st-term b{font-size:13px}
.st-dialog button{display:block;margin:18px 0 0 auto}
.st-pie{display:grid;grid-template-columns:minmax(0,1fr) minmax(250px,1fr);gap:24px;align-items:center;padding:6px 0}
.st-pie svg{width:100%;max-width:390px;justify-self:center;display:block}
.st-pie text{font-weight:600;pointer-events:none}
.st-pie path,.st-pie circle{transition:filter .15s ease}
.st-pie path:hover,.st-pie circle:hover{filter:brightness(1.08)}
.st-legend{max-height:max(240px,100vh - 270px);overflow:auto;font-size:14px;padding:2px 6px 2px 2px;display:flex;flex-direction:column;gap:4px}
.st-item{display:grid;align-items:center;grid-template-columns:auto 1fr auto;gap:10px;padding:8px 11px;border-radius:8px;border:1px solid transparent;transition:background .12s ease,border-color .12s ease}
.st-item:hover,.st-item:focus-visible{background:var(--bg);border-color:var(--border)}
.st-item b{font-variant-numeric:tabular-nums;font-weight:650}
.st-dot{display:inline-block;width:11px;height:11px;border-radius:4px;flex:none}
.st-days{overflow-x:auto;font-size:13px;padding:8px 2px 6px}
.st-day{display:grid;grid-template-columns:96px 1fr 112px;align-items:center;gap:12px;min-width:500px}
.st-day+.st-day{margin-top:clamp(12px,2.2vh,22px)}
.st-hours{display:grid;position:relative;grid-template-columns:repeat(24,1fr)}
.st-axis{color:var(--text-dim);height:16px;font-size:11.5px;margin-bottom:4px}.st-axis span{position:absolute}
.st-day:not(:nth-child(2)){color:var(--text-dim)}.st-day:nth-child(2)>span{font-weight:650;color:var(--text)}
.st-hour{padding:0 10%;height:clamp(30px,calc((100vh - 345px) / 7),68px)}
.st-bar{display:flex;height:100%;flex-direction:column-reverse;overflow:hidden;border-radius:4px}
.st-hour:hover .st-bar{outline:1.5px solid var(--accent);outline-offset:1px}
.st-tip{position:fixed;z-index:10;pointer-events:none;background:var(--text);color:var(--bg);font-size:13px;
 white-space:pre-wrap;max-width:min(460px,94vw);max-height:96vh;overflow:hidden;line-height:1.45;border-radius:8px;padding:8px 12px;box-shadow:0 6px 18px rgba(0,0,0,.18)}
.st-cal-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px;margin-top:10px}
.st-cal-hdr{text-align:center;font-size:12px;color:var(--text-dim);padding:4px 0}
.st-cal-cell{min-height:58px;border:1px solid var(--border);border-radius:9px;background:var(--bg);color:var(--text);display:flex;flex-direction:column;align-items:flex-start;justify-content:space-between;padding:6px 8px;font-size:12.5px;text-align:left}
.st-cal-cell:hover:not(:disabled){border-color:var(--accent)}
.st-cal-cell.is-empty{background:transparent;border-color:transparent;pointer-events:none}
.st-cal-cell.is-today{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 12%,var(--bg-card))}
.st-cal-cell.is-sel{outline:2px solid var(--accent);outline-offset:-1px}
.st-cal-cell small{color:var(--accent);font-weight:600;font-size:11.5px}
.st-cal-detail{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:12px;padding-top:12px;border-top:1px solid var(--border)}
.st-cal-stat{background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:8px 10px}
.st-cal-stat span{display:block;font-size:12px;color:var(--text-dim)}
.st-cal-stat strong{font-size:16px}
.st-ach-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin-top:10px}
.st-ach-card{border:1px solid var(--border);border-radius:10px;padding:12px 14px;background:var(--bg)}
.st-ach-card.is-done{border-color:color-mix(in srgb,var(--accent) 45%,var(--border));background:color-mix(in srgb,var(--accent) 8%,var(--bg-card))}
.st-ach-card small{display:block;color:var(--text-dim);margin-top:4px;font-size:12px}
.st-trend,.st-heatmap-wrap{display:none}
/* ── P2 · 静谧日历去表格化 + GitHub 热力图 + 趋势折线图 ── */
html[data-theme-name^="serene"] .st-view h2{font-weight:650;letter-spacing:.02em}
html[data-theme-name^="serene"] .st-head,html[data-theme-name^="serene"] .st-panel-head{border-bottom-color:var(--hairline)}
html[data-theme-name^="serene"] .st-choices{border-color:var(--hairline);border-radius:var(--r-sm);background:var(--bg)}
html[data-theme-name^="serene"] .st-choices button{border-radius:var(--r-xs)}
html[data-theme-name^="serene"] .st-choices button[aria-pressed=true]{background:var(--wash-strong);border-color:var(--edge);color:var(--accent)}
html[data-theme-name^="serene"] .st-panel{border-radius:var(--r-md);border-color:var(--hairline);box-shadow:var(--lift)}
html[data-theme-name^="serene"] .st-record,html[data-theme-name^="serene"] .st-ach-card,html[data-theme-name^="serene"] .st-cal-stat{border-radius:var(--r-sm);border-color:var(--hairline)}
html[data-theme-name^="serene"] .st-dialog{border-radius:var(--r-md);box-shadow:var(--lift-float)}
html[data-theme-name^="serene"] .st-dialog::backdrop{backdrop-filter:blur(6px)}
html[data-theme-name^="serene"] .st-item{border-radius:var(--r-xs)}
html[data-theme-name^="serene"] .st-tip{border-radius:var(--r-xs);box-shadow:var(--lift-float)}
html[data-theme-name^="serene"] .st-cal-grid{gap:var(--sp-1)}
html[data-theme-name^="serene"] .st-cal-cell{
  border:0;border-radius:var(--r-sm);background:transparent;align-items:center;justify-content:center;
  gap:4px;min-height:54px;font-variant-numeric:tabular-nums;position:relative;
  transition:background var(--dur-fast) var(--ease-calm),color var(--dur-fast) var(--ease-calm);
}
html[data-theme-name^="serene"] .st-cal-cell:hover:not(:disabled){background:var(--wash-soft)}
html[data-theme-name^="serene"] .st-cal-cell.is-today:not(.is-sel){
  background:transparent;box-shadow:inset 0 0 0 1.5px var(--accent);color:var(--accent);font-weight:650;
}
html[data-theme-name^="serene"] .st-cal-cell.is-sel{
  background:var(--accent);color:var(--on-accent-fill,#fff);outline:none;font-weight:650;
}
html[data-theme-name^="serene"] .st-cal-cell.is-sel small{color:var(--on-accent-fill,#fff);opacity:.86}
html[data-theme-name^="serene"] .st-cal-bar{display:block;width:18px;height:3px;border-radius:var(--r-pill);background:color-mix(in srgb,var(--accent) calc(22% + var(--lvl,0) * 78%),transparent)}
html[data-theme-name^="serene"] .st-cal-cell.is-sel .st-cal-bar{background:rgba(255,255,255,.72)}
html[data-theme-name^="serene"] .st-cal-cell small{display:none}
html[data-theme-name^="serene"] .st-cal-detail{border-top-color:var(--hairline)}
html[data-theme-name^="serene"] .st-cal-stat{background:var(--bg-card)}
html[data-theme-name^="serene"] .st-heatmap-wrap{
  display:block;margin-top:var(--sp-5);padding-top:var(--sp-4);border-top:1px solid var(--hairline);
}
html[data-theme-name^="serene"] .st-heatmap-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:var(--sp-2);font-size:var(--fs-meta);color:var(--text-dim)}
html[data-theme-name^="serene"] .st-heatmap{
  display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,11px);gap:3px;overflow-x:auto;padding-bottom:2px;
}
html[data-theme-name^="serene"] .st-hm-cell{width:11px;height:11px;border-radius:3px;background:color-mix(in srgb,var(--border) 55%,transparent);transition:transform var(--dur-fast) var(--ease-calm)}
html[data-theme-name^="serene"] .st-hm-cell[data-lv="1"]{background:color-mix(in srgb,var(--accent) 26%,var(--bg-card))}
html[data-theme-name^="serene"] .st-hm-cell[data-lv="2"]{background:color-mix(in srgb,var(--accent) 48%,var(--bg-card))}
html[data-theme-name^="serene"] .st-hm-cell[data-lv="3"]{background:color-mix(in srgb,var(--accent) 72%,var(--bg-card))}
html[data-theme-name^="serene"] .st-hm-cell[data-lv="4"]{background:var(--accent)}
html[data-theme-name^="serene"] .st-hm-cell:hover{transform:scale(1.25)}
html[data-theme-name^="serene"] .st-trend{display:block;width:100%;height:auto;max-height:132px;margin-top:var(--sp-4);padding-top:var(--sp-3);border-top:1px solid var(--hairline)}
html[data-theme-name^="serene"] .st-ach-card{border-radius:var(--r-md);border-color:var(--hairline);background:var(--bg-card);transition:transform var(--dur-fast) var(--ease-calm),box-shadow var(--dur-fast) var(--ease-calm)}
html[data-theme-name^="serene"] .st-ach-card.is-done{border-color:color-mix(in srgb,var(--gold) 44%,var(--hairline));border-left:3px solid var(--gold);background:color-mix(in srgb,var(--gold) 6%,var(--bg-card))}
html[data-theme-name^="serene"] .st-ach-card:hover{transform:translateY(-1px);box-shadow:var(--lift)}
html[data-theme-name^="serene"] .st-panel-head strong{display:inline-flex;align-items:center;gap:8px}
@media(max-width:640px){.st-pie{grid-template-columns:1fr}.st-pie svg{max-width:300px}.st-legend{max-height:none}.st-sub{margin-left:0}.st-cal-detail{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""


JS = r"""
const root=$('body');
if(m.hidden){root.replaceChildren();return}
const old=root.querySelector('.st-view');
const signature=JSON.stringify(m);
if(old?.signature===signature)return;
const scroll=root.scrollTop, legendScroll=old?.querySelector('.st-legend')?.scrollTop||0;
const daysScroll=old?.querySelector('.st-days')?.scrollLeft||0;
const active=document.activeElement?.dataset?.statsKey;
const controls=new Map();
function el(parent,tag,cls='',text=''){
  const node=document.createElement(tag);
  if(cls)node.className=cls;
  if(text!=='')node.textContent=text;
  if(parent)parent.appendChild(node);
  return node;
}
function key(node,id){node.dataset.statsKey=id;controls.set(id,node)}
function choices(parent,id,options,sub=false){
  const group=el(parent,'div','st-choices'+(sub?' st-sub':''));
  if(id==='mode')el(group,'span','','显示:');
  for(const [value,label] of Object.entries(options)){
    const b=el(group,'button','',label);
    key(b,id+':'+value);
    b.setAttribute('aria-pressed',String(m[id]===value));
    b.onclick=()=>action(id,'invoke',value);
  }
}
function dot(parent,color){el(parent,'i','st-dot').style.backgroundColor=color}
const view=el(null,'section','st-view');
view.signature=signature;
const tip=el(view,'div','st-tip');
tip.hidden=true;
function hover(node,text){
  node.setAttribute('aria-label',text);
  function show(x,y){
    if(tip.textContent!==text)tip.textContent=text;
    tip.hidden=false;
    const w=tip.offsetWidth,h=tip.offsetHeight;
    tip.style.left=Math.max(4,x+w+18<innerWidth?x+13:x-w-9)+'px';
    tip.style.top=Math.max(4,y+h+18<innerHeight?y+13:y-h-9)+'px';
  }
  node.onpointermove=e=>show(e.clientX,e.clientY);
  node.onpointerleave=node.onblur=()=>tip.hidden=true;
  node.onfocus=()=>{const r=node.getBoundingClientRect();show(r.left,r.bottom)};
}
view.addEventListener('wheel',()=>tip.hidden=true,{passive:true});
const head=el(view,'header','st-line st-head');
el(head,'h2','',m.title);
if(m.month)choices(head,'month',{last:'上月',this:'本月'});
const nav=el(view,'div','st-line st-nav');
choices(nav,'page',m.tabs);
if(m.time_modes)choices(nav,'time_mode',m.time_modes,true);
if(m.rec_modes)choices(nav,'rec_mode',m.rec_modes,true);
if(m.mode)choices(nav,'mode',{pct:'占比',total:'总时间'},true);
if(m.contract_mode)choices(nav,'contract_mode',{done:'通过记录',violations:'违规记录'},true);
if(m.devices && Object.keys(m.devices).length)choices(el(view,'div','st-line'),'device',m.devices);
const panel=el(view,'section','st-panel');
function recent(rows,draw,limit=5){
  const sectionKey=[m.page,m.subpage,m.contract_mode].join('/');
  view.expanded=old?.listKey===sectionKey && old.expanded;
  view.listKey=sectionKey;
  const host=el(panel,'div','st-history');
  const toggle=rows.length>limit?el(panel,'button','st-history-more'):null;
  function show(){
    host.replaceChildren();
    (view.expanded?rows:rows.slice(0,limit)).forEach((row,i)=>draw(host,row,i));
    if(toggle){
      toggle.textContent=view.expanded?'收起记录':'展开其余 '+(rows.length-limit)+' 条';
      toggle.setAttribute('aria-expanded',String(!!view.expanded));
    }
  }
  if(toggle)toggle.onclick=()=>{view.expanded=!view.expanded;show()};
  show();
}
function entries(rows,empty){
  if(!rows.length)el(panel,'div','st-dim',empty);
  recent(rows,(host,[at,text])=>{
    const entry=el(host,'article','st-entry');
    el(entry,'div',m.logs?'st-accent':'st-time',at);
    el(entry,'div','st-article',text);
  });
}
function details(rec){
  const dialog=el(view,'dialog','st-dialog');
  dialog.setAttribute('aria-label',m.detail_title);
  el(dialog,'h3','',m.detail_title);
  el(dialog,'div','st-accent','等级 '+rec.level);
  let combo='';
  for(const t of rec.terms){
    if(t.combo && t.combo!==combo){
      const name=el(dialog,'strong','',t.combo);
      name.style.color=t.color;
      name.title=t.effect;
    }
    combo=t.combo;
    const term=el(dialog,'div','st-term');
    term.style.color=t.void?'var(--text-dim)':t.color;
    const marks=el(term,'b','',t.marks);
    if(!t.void&&!t.color)marks.style.color='var(--accent)';
    el(term,'span','',t.text);
  }
  el(dialog,'button','accent','关闭').onclick=()=>dialog.close();
  dialog.onclose=()=>dialog.remove();
  dialog.showModal();
}
function pie(){
  const line=el(panel,'div','st-line st-panel-head');
  el(line,'strong','',m.heading);
  el(line,'span','st-dim',m.total);
  const body=el(panel,'div','st-pie');
  function svg(parent,tag,attrs){
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    parent.appendChild(node);
    return node;
  }
  const ring=document.documentElement.dataset.themeName?.startsWith('serene');
  const chart=svg(body,'svg',{viewBox:'0 0 340 340'});
  const legend=el(body,'div','st-legend');
  const point=(angle,r)=>[170+r*Math.sin(angle),170-r*Math.cos(angle)];
  const label=(x,y,text,color)=>{
    const t=svg(chart,'text',{x,y,fill:color,'text-anchor':'middle','dominant-baseline':'central','font-size':13});
    t.textContent=text;
  };
  if(!m.slices.length){
    svg(chart,'circle',{cx:170,cy:170,r:165,fill:m.empty});
    label(170,170,'暂无数据','var(--text-dim)');
    return;
  }
  let start=0;
  const labels=[];
  for(const item of m.slices){
    const end=start+item.ratio*2*Math.PI;
    let shape;
    if(item.ratio>=1)shape=svg(chart,'circle',{cx:170,cy:170,r:165,fill:item.color});
    else {
      const d=`M170,170 L${point(start,165)} A165,165 0 ${item.ratio>.5?1:0} 1 ${point(end,165)} Z`;
      shape=svg(chart,'path',{d,fill:item.color,stroke:'var(--bg-card)','stroke-width':2});
    }
    if(item.label)labels.push([...point((start+end)/2,ring?126:item.ratio>=1?0:102),item.label,item.ink]);
    start=end;
    const row=el(legend,'div','st-item');
    dot(row,item.color);
    el(row,'span','',item.name);
    el(row,'b','',item.value);
    const text=item.name+'    '+item.value+(item.tip?'\n'+item.tip:'');
    hover(shape,text);
    if(item.tip){row.tabIndex=0;key(row,'other');hover(row,text)}
  }
  if(ring){
    svg(chart,'circle',{cx:170,cy:170,r:88,fill:'var(--bg-card)'});
    label(170,147,'合计','var(--text-dim)');
    const duration=svg(chart,'text',{x:170,y:184,fill:'var(--text)','text-anchor':'middle','font-size':Math.min(22,145/m.duration.length)});
    duration.textContent=m.duration;
  }
  for(const args of labels)label(...args);
}
function focusChart(){
  const keys=el(nav,'div','st-line st-sub st-keys');
  for(const [name,color] of [['专注',m.study],['休息',m.rest],['空白',m.empty]]){
    const item=el(keys,'span','st-key');
    dot(item,color);
    el(item,'span','',name);
  }
  const days=el(panel,'div','st-days');
  const top=el(days,'div','st-day');
  el(top,'span');
  const axis=el(top,'div','st-hours st-axis');
  for(let h=0;h<=24;h+=3){
    const tick=el(axis,'span','',String(h).padStart(2,'0'));
    if(h===24)tick.style.right='0';else tick.style.left=h/24*100+'%';
  }
  for(const day of m.days){
    const row=el(days,'div','st-day');
    el(row,'span','',day.day);
    const hours=el(row,'div','st-hours');
    for(const [st,br,future,text] of day.hours){
      const hour=el(hours,'div','st-hour');
      const bar=el(hour,'div','st-bar');
      bar.style.backgroundColor=future?m.future:m.empty;
      for(const [sec,color] of [[st,m.study],[br,m.rest]]){
        if(!sec)continue;
        const part=el(bar,'i');
        part.style.height=sec/36+'%';
        part.style.backgroundColor=color;
      }
      hover(hour,text);
    }
    const totals=el(row,'div');
    el(totals,'b','','专注 '+day.study).style.color=m.study;
    el(totals,'div','','休息 '+day.rest).style.color=m.rest;
  }
  if(document.documentElement.dataset.themeName?.startsWith('serene') && m.days.length>=2){
    const ordered=[...m.days].reverse();
    const secs=ordered.map(d=>d.hours.reduce((a,b)=>a+(b[0]||0),0));
    const maxS=Math.max(3600,...secs);
    const W=640,H=110,px=24,py=16,iw=W-px*2,ih=H-py*2-10;
    const pts=secs.map((v,i)=>[px+(i/(secs.length-1))*iw, py+(1-v/maxS)*ih]);
    const NS='http://www.w3.org/2000/svg';
    const sv=(p,t,a)=>{const n=document.createElementNS(NS,t);for(const [k,v] of Object.entries(a))n.setAttribute(k,v);p.appendChild(n);return n};
    const chart=sv(panel,'svg',{class:'st-trend',viewBox:`0 0 ${W} ${H}`,'aria-label':'近七日专注趋势'});
    const defs=sv(chart,'defs',{});
    const grad=sv(defs,'linearGradient',{id:'stTrendGrad',x1:'0',y1:'0',x2:'0',y2:'1'});
    sv(grad,'stop',{offset:'0%','stop-color':m.study,'stop-opacity':'.20'});
    sv(grad,'stop',{offset:'100%','stop-color':m.study,'stop-opacity':'0'});
    for(const lv of [0,0.5,1]){
      const y=(py+lv*ih).toFixed(1);
      sv(chart,'line',{x1:px,y1:y,x2:W-px,y2:y,stroke:'var(--hairline)','stroke-width':'1'});
    }
    const lineD='M '+pts.map(p=>p[0].toFixed(1)+' '+p[1].toFixed(1)).join(' L ');
    const areaD=lineD+` L ${pts[pts.length-1][0].toFixed(1)} ${(py+ih).toFixed(1)} L ${pts[0][0].toFixed(1)} ${(py+ih).toFixed(1)} Z`;
    sv(chart,'path',{d:areaD,fill:'url(#stTrendGrad)'});
    sv(chart,'path',{d:lineD,fill:'none',stroke:m.study,'stroke-width':'1.8','stroke-linejoin':'round','stroke-linecap':'round'});
    pts.forEach(([x,y],i)=>{
      const dotNode=sv(chart,'circle',{cx:x.toFixed(1),cy:y.toFixed(1),r:'3.5',fill:m.study,stroke:'var(--bg-card)','stroke-width':'1.5'});
      hover(dotNode,`${ordered[i].day} · 专注 ${ordered[i].study}`);
      const lbl=sv(chart,'text',{x:x.toFixed(1),y:H-4,'text-anchor':'middle',fill:'var(--text-dim)','font-size':'10.5'});
      lbl.textContent=ordered[i].day.replace(/^今天.*$/,'今');
    });
  }
}
if(m.page==='overview'&&m.cal){
  const cal=m.cal;
  const serene=document.documentElement.dataset.themeName?.startsWith('serene');
  const line=el(panel,'div','st-line st-panel-head');
  el(line,'strong','',cal.title);
  const navGrp=el(line,'div','st-choices');
  const prev=el(navGrp,'button','','上月');prev.disabled=cal.previous;prev.onclick=()=>action('cal_offset','invoke','prev');
  const next=el(navGrp,'button','','本月');next.disabled=!cal.previous;next.onclick=()=>action('cal_offset','invoke','next');
  el(line,'span','st-dim',cal.total);
  const kindRow=el(panel,'div','st-line');
  const kGrp=el(kindRow,'div','st-choices');
  for(const [k,lbl] of Object.entries(cal.kinds)){
    const kb=el(kGrp,'button','',lbl);kb.setAttribute('aria-pressed',String(cal.kind===k));kb.onclick=()=>action('cal_kind','invoke',k);
  }
  const maxHrs=Math.max(1,...cal.cells.map(c=>c.hours||0));
  const grid=el(panel,'div','st-cal-grid');
  for(const d of cal.days)el(grid,'div','st-cal-hdr',d);
  for(const c of cal.cells){
    const cell=el(grid,'button','st-cal-cell'+(c.day?'':' is-empty')+(c.date===cal.today?' is-today':'')+(c.date===cal.selected?' is-sel':''));
    cell.disabled=!c.day;
    if(c.day){
      el(cell,'span','',String(c.day));
      if(c.hours>0){
        const bar=el(cell,'i','st-cal-bar');
        bar.style.setProperty('--lvl',(c.hours/maxHrs).toFixed(2));
        if(serene)hover(cell,`${c.date} · ${c.label}`);
      }
      if(c.label)el(cell,'small','',c.label);
      cell.onclick=()=>action('cal_day','invoke',c.date);
    }
  }
  if(cal.detail){
    const d=cal.detail, det=el(panel,'div','st-cal-detail');
    for(const [lbl,val] of [['专注',d.study],['休息',d.break],['空闲',d.idle],['睡眠',d.sleep]]){
      const box=el(det,'div','st-cal-stat');el(box,'span','',d.date.slice(5)+' · '+lbl);el(box,'strong','',val.toFixed(1)+' h');
    }
  }
  if(serene && Array.isArray(cal.heatmap) && cal.heatmap.length){
    const wrap=el(panel,'div','st-heatmap-wrap');
    const hh=el(wrap,'div','st-heatmap-head');
    el(hh,'span','','近 16 周学习节奏');
    const totalH=cal.heatmap.reduce((a,b)=>a+(b.hours||0),0);
    el(hh,'span','',`累计 ${totalH.toFixed(1)} h`);
    const hm=el(wrap,'div','st-heatmap');
    const maxHm=Math.max(2,...cal.heatmap.map(x=>x.hours||0));
    for(const it of cal.heatmap){
      const cell=el(hm,'i','st-hm-cell');
      const r=it.hours/maxHm;
      cell.dataset.lv=it.hours<=0?'0':r<.25?'1':r<.55?'2':r<.8?'3':'4';
      hover(cell,`${it.date} · ${it.hours.toFixed(1)} h`);
    }
  }
}else if(m.page==='ach'&&m.ach){
  const line=el(panel,'div','st-line st-panel-head');
  const achTitle=el(line,'strong','','');
  if(document.documentElement.dataset.themeName?.startsWith('serene')){
    achTitle.innerHTML='<svg class="oit-ico" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="var(--gold)" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 4H16V9A4 4 0 0 1 8 9Z M8 6H5A2 2 0 0 0 7 10 M16 6H19A2 2 0 0 1 17 10 M12 13V17 M8 20H16 M9.5 17H14.5"/></svg><span>成就</span>';
  }else achTitle.textContent='🏆 成就';
  el(line,'span','st-dim',m.ach.count+' / '+m.ach.total);
  const grid=el(panel,'div','st-ach-grid');
  for(const it of m.ach.items){
    const card=el(grid,'div','st-ach-card'+(it.done?' is-done':''));
    el(card,'strong','',it.name);
    if(it.desc)el(card,'small','',it.desc);
  }
}else if(m.subpage==='journal'){
  el(panel,'h3','',m.rec_modes?.journal||'日志');
  el(panel,'div','st-article',m.text);
  if(m.note)el(panel,'div','st-dim',m.note);
  if(m.logs)entries(m.logs,'还没有日志.');
}else if(m.page==='contracts'){
  el(panel,'h3','',m.heading);
  if(m.violations)entries(m.violations,'还没有违规记录.');
  else {
    if(!m.contracts.length)el(panel,'div','st-dim','还没有顺利完成的合约.');
    recent(m.contracts,(host,rec,i)=>{
      const b=el(host,'button','st-record');
      key(b,'record:'+i);
      el(b,'span','st-dim','等级');
      el(b,'strong','st-accent',rec.level);
      if(rec.joint)el(b,'span','st-accent',rec.joint);
      el(b,'span','st-dim','点击查看词条');
      b.onclick=()=>details(rec);
    },3);
  }
}else if(m.subpage==='focus')focusChart();
else pie();
const section=m.page+':'+(m.subpage||'')+':'+(m.contract_mode||'');
const same=old?.section===section;
view.section=section;
root.replaceChildren(view);
root.scrollTop=same?scroll:0;
if(same){
  const legend=view.querySelector('.st-legend'),days=view.querySelector('.st-days');
  if(legend)legend.scrollTop=legendScroll;
  if(days)days.scrollLeft=daysScroll;
}
controls.get(active)?.focus({preventScroll:true});
"""
