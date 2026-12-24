

import tkinter as tk
import calendar
import random
from datetime import datetime
from tkinter import ttk

import config
from config import COLORS
from i18n import tr
from .widgets import smooth, cfg

DAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
MONTHS_ZH = ("1 月", "2 月", "3 月", "4 月", "5 月", "6 月",
             "7 月", "8 月", "9 月", "10 月", "11 月", "12 月")
# 合约的黑雾 (MECHANICS 18.3): 日历上随机的学习时长在这个范围里 (小时)
FOG_MIN, FOG_MAX = 16, 80
# 日历能看的四种时间 (睡眠是单独的一种时间, MECHANICS 23): 专注 / 休息 / 空闲 / 睡眠
KINDS = ("study", "break", "idle", "sleep")
KIND_TEXT = {"study": "专注", "break": "休息", "idle": "空闲", "sleep": "睡眠"}
TOTAL_TEXT = {"break": "休息合计: {h:.1f} h", "idle": "空闲合计: {h:.1f} h", "sleep": "睡眠合计: {h:.1f} h"}


class CalendarPage(tk.Frame):
    def __init__(self, master, data_manager):
        super().__init__(master, bg=COLORS["bg"])
        self.dm = data_manager
        # 合约的黑雾 (MECHANICS 18.3): 不为 None 时显示随机的学习时长, 月份和合计写成 ???
        self.fog = lambda: None
        self.live = lambda: None   # 正在进行的一段 (kind, 开始时刻), 算今天的休息 / 睡眠 / 空闲时间时用 (由 app 接上)
        self.kind = "study"        # 切换: 日历格子里写哪一种时间 (MECHANICS 8.2)
        self.display_year = datetime.now().year
        self.display_month = datetime.now().month
        self.offset = 0            # 0 = 本月, -1 = 上月(只保留这两个月)
        self._web_mode = False
        self._model = None
        self.day_labels = []

    def set_web_mode(self, enabled):
        self._web_mode = enabled

    def web_model(self):
        if self._model is None:
            self.refresh()
        return self._model

    def web_action(self, body):
        if body.get("type") != "invoke":
            return False
        action = body.get("id")
        if action in KINDS:
            self.kind = action
        elif action in ("prev", "current"):
            self.offset = -1 if action == "prev" else 0
        else:
            return False
        self.refresh()
        return True

    def _build_ui(self):
        nav_frame = tk.Frame(self, bg=COLORS["bg"])
        nav_frame.pack(fill="x", padx=18, pady=(20, 5))

        self.lbl_month_title = tk.Label(
            nav_frame, text="", font=config.font("h2", bold=True),
            bg=COLORS["bg"], fg=COLORS["text"], anchor="w"
        )
        self.lbl_month_title.pack(side="left", expand=True, fill="x")

        self.btn_next = ttk.Button(nav_frame, text=tr("本月 ›"), command=lambda: self._go(0))
        self.btn_next.pack(side="right", padx=(4, 0))
        self.btn_prev = ttk.Button(nav_frame, text=tr("‹ 上月"), command=lambda: self._go(-1))
        self.btn_prev.pack(side="right", padx=(10, 0))

        # 四种时间的切换: 专注 / 休息 / 空闲 / 睡眠
        self.kind_btns = {}
        for kind in reversed(KINDS):
            b = ttk.Button(nav_frame, text=tr(KIND_TEXT[kind]), command=lambda k=kind: self._set_kind(k))
            b.pack(side="right", padx=(4, 0))
            self.kind_btns[kind] = b
        self.kind_btns[KINDS[0]].pack_configure(padx=(4, 10))

        self.lbl_month_total = tk.Label(
            nav_frame, text=tr("合计: {h:.1f} h").format(h=0.0),
            font=config.font("body", bold=True),
            bg=COLORS["bg"], fg=COLORS["accent"]
        )
        self.lbl_month_total.pack(side="right", padx=(10, 5))

        header_frame = tk.Frame(self, bg=COLORS["bg"])
        header_frame.pack(fill="x", padx=18, pady=(5, 0))
        for i, _day in enumerate(DAYS):
            lbl = tk.Label(
                header_frame, text="", font=config.font("small", bold=True),
                bg=COLORS["bg_card"], fg=COLORS["text_dim"],
                width=8, height=1, anchor="center"
            )
            lbl.grid(row=0, column=i, padx=1, pady=1, sticky="nsew")
            header_frame.columnconfigure(i, weight=1)
            self.day_labels.append(lbl)

        self.grid_frame = tk.Frame(self, bg=COLORS["bg"])
        self.grid_frame.pack(fill="both", expand=True, padx=18, pady=(0, 18))

        # 6 行 × 7 列的格子只建一次, 之后每次刷新只改文字和颜色
        # (以前每次都全部销毁重建 42 个控件, 切到这页时会明显卡一下).
        self.cells = []
        for r in range(6):
            row = []
            for c in range(7):
                lbl = tk.Label(
                    self.grid_frame, text="", bg=COLORS["bg"], fg=COLORS["text"],
                    font=config.font("small"), width=8, height=2,
                    relief="flat", bd=0, anchor="center"
                )
                lbl.grid(row=r, column=c, padx=1, pady=1, sticky="nsew")
                row.append(lbl)
            self.cells.append(row)
        for i in range(7):
            self.grid_frame.columnconfigure(i, weight=1)

    def _apply_day_headers(self):
        for lbl, day in zip(self.day_labels, DAYS):
            cfg(lbl, text=tr(day))

    @smooth
    def _set_kind(self, kind: str):
        self.kind = kind
        self.refresh()

    def _kind_hours(self, kind, prefix, now):
        floor = self.dm._focus_floor(now)
        days = [datetime(self.display_year, self.display_month, day)
                for day in range(1, calendar.monthrange(self.display_year, self.display_month)[1] + 1)]
        days = [day for day in days if floor <= day <= now]
        live = self.live() if prefix == now.strftime("%Y-%m") else None
        data = self.dm.days_kinds(days, live, now)
        return {day.strftime("%Y-%m-%d"): values[kind] / 3600 for day, values in data.items()}

    @smooth
    def _go(self, offset: int):
        self.offset = offset
        self.refresh()

    def show(self):
        self.offset = 0
        self.refresh()

    def refresh(self):
        now = datetime.now()
        self.display_year, self.display_month = now.year, now.month
        if self.offset < 0:
            if self.display_month == 1:
                self.display_year, self.display_month = self.display_year - 1, 12
            else:
                self.display_month -= 1
        prefix = f"{self.display_year}-{self.display_month:02d}"
        today = now.strftime("%Y-%m-%d")
        title = tr("{year} 年 {month}").format(year=self.display_year, month=MONTHS_ZH[self.display_month - 1])
        seed = self.fog()
        if seed is not None:
            rnd = random.Random(f"{seed}/{prefix}")
            month_data = {f"{prefix}-{d:02d}": round(rnd.uniform(FOG_MIN, FOG_MAX), 1)
                          for d in range(1, 32) if f"{prefix}-{d:02d}" <= today}
            title, total = "???", tr("合计: ???")
        elif self.kind != "study":
            month_data = self._kind_hours(self.kind, prefix, now)
            total = tr(TOTAL_TEXT[self.kind]).format(h=sum(month_data.values()))
        else:
            # 学习时长按合并口径: 其他设备的账 + 行为模式的外出也叠加上去 (MECHANICS 15 / 21)
            study = getattr(self.dm, "month_study", None)
            if callable(study):
                month_data = study(prefix)
            else:
                month_data = {k: v for k, v in self.dm.study_data.items() if k.startswith(prefix)}
            total = tr("合计: {h:.1f} h").format(h=sum(month_data.values()))

        cells = []
        for week in calendar.monthcalendar(self.display_year, self.display_month):
            for day in week:
                date_str = f"{prefix}-{day:02d}"
                hours = month_data.get(date_str, 0.0)
                cells.append(f"{day}\n{hours:.1f}h" if hours > 0 else str(day) if day else "")
        cells.extend([""] * (42 - len(cells)))
        current = now.day if prefix == today[:7] else 0
        self._model = {"view": "calendar", "title": title, "total": total, "days": DAYS, "cells": cells,
                       "today": current, "kind": self.kind, "kinds": KIND_TEXT, "previous": self.offset < 0}
        if self._web_mode:
            return
        # 只在原生路径创建控件；WebView 初始化失败时也能随时切回来。
        if not hasattr(self, "cells"):
            self._build_ui()
        cfg(self.lbl_month_title, text=title)
        cfg(self.lbl_month_total, text=total)
        self._apply_day_headers()
        for btn, off in ((self.btn_prev, self.offset < 0), (self.btn_next, self.offset == 0)):
            btn.state(["disabled" if off else "!disabled"])
        for kind, btn in self.kind_btns.items():
            btn.state(["disabled" if kind == self.kind else "!disabled"])
        for i, label in enumerate(cells):
            is_today = label.split("\n", 1)[0] == str(current)
            cfg(self.cells[i // 7][i % 7], text=label,
                bg=COLORS["accent"] if is_today else COLORS["bg_card"] if label else COLORS["bg"],
                fg=COLORS["on_accent"] if is_today else COLORS["text"])
