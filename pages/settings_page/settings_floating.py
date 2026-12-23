"""设置 → 悬浮窗：全局快捷键、默认窗口大小校准与已内置悬浮工具列表。"""

import tkinter as tk
from tkinter import ttk

import config
import floating_tools
import toast
from config import COLORS
from i18n import tr
from ..widgets import cfg, wrap_label


class FloatingSettingsMixin:
    def _build_floating_page(self, body):
        card = COLORS["bg_card"]

        # 1. 呼出快捷键卡片
        fr_hk = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        fr_hk.pack(fill="x", pady=(2, 8))
        tk.Label(
            fr_hk, text=tr("悬浮工具箱快捷键"), bg=card, fg=COLORS["text"],
            font=config.font("body", bold=True),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        self.floating_hk_cur = tk.Label(
            fr_hk, text="", bg=card, fg=COLORS["text_dim"],
            font=config.font("body"), anchor="w", justify="left",
        )
        self.floating_hk_cur.pack(fill="x", padx=12, pady=(0, 6))
        wrap_label(self.floating_hk_cur, 24)

        hk_row = tk.Frame(fr_hk, bg=card)
        hk_row.pack(fill="x", padx=12, pady=(0, 6))
        self.floating_hk_var = tk.StringVar(
            value=str(self.sm.value("FLOATING_HOTKEY") or config.FLOATING_HOTKEY)
        )
        self.floating_hk_entry = tk.Entry(
            hk_row, textvariable=self.floating_hk_var,
            bg=COLORS["bg"], fg=COLORS["text"], insertbackground=COLORS["text"],
            relief="solid", bd=1, font=config.font("body"), width=24,
        )
        self.floating_hk_entry.pack(side="left", padx=(0, 8))
        ttk.Button(
            hk_row, text=tr("保存快捷键"), style="Accent.TButton",
            command=self._save_floating_hotkey,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            hk_row, text=tr("打开悬浮工具箱"),
            command=self._open_floating_picker_btn,
        ).pack(side="left")

        hint_hk = tk.Label(
            fr_hk,
            text=tr("支持组合键如 Ctrl+X+C、Alt+Space、Ctrl+Shift+P，至少包含一个修饰键(Ctrl/Alt/Shift/Win)和一个主键。"),
            bg=card, fg=COLORS["text_dim"], font=config.font("small"),
            anchor="w", justify="left",
        )
        hint_hk.pack(fill="x", padx=12, pady=(0, 10))
        wrap_label(hint_hk, 24)

        # 2. 默认大小校准卡片
        fr_sz = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        fr_sz.pack(fill="x", pady=(2, 8))
        tk.Label(
            fr_sz, text=tr("悬浮窗默认大小"), bg=card, fg=COLORS["text"],
            font=config.font("body", bold=True),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        self.floating_size_lbl = tk.Label(
            fr_sz, text="", bg=card, fg=COLORS["text_dim"],
            font=config.font("body"), anchor="w", justify="left",
        )
        self.floating_size_lbl.pack(fill="x", padx=12, pady=(0, 6))
        wrap_label(self.floating_size_lbl, 24)

        ttk.Button(
            fr_sz, text=tr("调整默认大小"),
            command=self._calibrate_floating_size_btn,
        ).pack(anchor="w", padx=12, pady=(0, 6))

        hint_sz = tk.Label(
            fr_sz,
            text=tr("点击「调整默认大小」打开示例窗口，用鼠标拖动窗口边缘调好尺寸后关闭窗口，即自动保存为所有网页悬浮窗的默认大小。"),
            bg=card, fg=COLORS["text_dim"], font=config.font("small"),
            anchor="w", justify="left",
        )
        hint_sz.pack(fill="x", padx=12, pady=(0, 10))
        wrap_label(hint_sz, 24)

        # 3. 已内置悬浮工具卡片
        fr_list = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        fr_list.pack(fill="x", pady=(2, 8))
        tk.Label(
            fr_list, text=tr("已内置悬浮工具"), bg=card, fg=COLORS["text"],
            font=config.font("body", bold=True),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        for tool in floating_tools.FLOATING_TOOLS:
            suffix = tr("内置小工具") if getattr(tool, "kind", "web") == "builtin" or not tool.url else tool.url
            item = tk.Label(
                fr_list,
                text=f"• {tr(tool.name)}  ({suffix})",
                bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                anchor="w", justify="left",
            )
            item.pack(fill="x", padx=12, pady=2)
            wrap_label(item, 24)
        tk.Frame(fr_list, bg=card, height=8).pack(fill="x")

        # 4. 悬浮计时器选项卡片
        fr_timer = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        fr_timer.pack(fill="x", pady=(2, 8))
        tk.Label(
            fr_timer, text=tr("悬浮计时器"), bg=card, fg=COLORS["text"],
            font=config.font("body", bold=True),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        self.floating_timer_autostart_var = tk.BooleanVar(
            value=bool(int(self.sm.value("FLOATING_TIMER_AUTOSTART") or 0))
        )
        ttk.Checkbutton(
            fr_timer,
            text=tr("打开 OIT 时自动启动计时器"),
            variable=self.floating_timer_autostart_var,
            command=self._toggle_floating_timer_autostart,
        ).pack(anchor="w", padx=12, pady=(0, 6))

        timer_btns = tk.Frame(fr_timer, bg=card)
        timer_btns.pack(fill="x", padx=12, pady=(0, 10))
        ttk.Button(
            timer_btns, text=tr("打开计时器"),
            command=self._open_floating_timer_btn,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            timer_btns, text=tr("倒计时结束音效"),
            command=lambda: self.show_tab("sound"),
        ).pack(side="left")

        self._refresh_floating_page()
        self.areas["floating"].bind_children()

    def _save_floating_hotkey(self):
        raw = self.floating_hk_var.get().strip()
        norm = floating_tools.normalize_hotkey(raw)
        if not norm:
            toast.warn(tr("快捷键格式无效：请至少包含一个修饰键(Ctrl/Alt/Shift/Win)和一个主键，例如 Ctrl+X+C。"))
            return
        st, msg = self.sm.stage("FLOATING_HOTKEY", norm)
        if st == "invalid":
            toast.warn(msg)
            return
        self.floating_hk_var.set(norm)
        if callable(self.on_changed):
            self.on_changed("instant", "FLOATING_HOTKEY")
        self._refresh_floating_page()
        toast.success(tr("悬浮窗面板快捷键已保存：{hk}", hk=norm))

    def _open_floating_picker_btn(self):
        if callable(getattr(self, "on_open_floating_picker", None)):
            self.on_open_floating_picker()

    def _open_floating_timer_btn(self):
        if callable(getattr(self, "on_open_floating_tool", None)):
            self.on_open_floating_tool("timer")
        elif callable(getattr(self, "on_open_floating_picker", None)):
            self.on_open_floating_picker()

    def _toggle_floating_timer_autostart(self):
        val = 1 if self.floating_timer_autostart_var.get() else 0
        self.sm.stage("FLOATING_TIMER_AUTOSTART", val)
        if callable(self.on_changed):
            self.on_changed("instant", "FLOATING_TIMER_AUTOSTART")

    def _calibrate_floating_size_btn(self):
        if callable(getattr(self, "on_calibrate_floating_size", None)):
            self.on_calibrate_floating_size(lambda _w, _h: self._refresh_floating_page())

    def _refresh_floating_page(self):
        if not hasattr(self, "floating_hk_cur"):
            return
        hk = str(self.sm.value("FLOATING_HOTKEY") or config.FLOATING_HOTKEY)
        w = int(self.sm.value("FLOATING_WIDTH") or config.FLOATING_WIDTH)
        h = int(self.sm.value("FLOATING_HEIGHT") or config.FLOATING_HEIGHT)
        cfg(self.floating_hk_cur, text=f"{tr('当前快捷键')}: {hk}")
        cfg(self.floating_size_lbl, text=f"{tr('当前默认大小')}: {w} × {h} px")
        if hasattr(self, "floating_timer_autostart_var"):
            self.floating_timer_autostart_var.set(bool(int(self.sm.value("FLOATING_TIMER_AUTOSTART") or 0)))
        if hasattr(self, "floating_hk_var") and self.floating_hk_var.get() != hk:
            try:
                if self.focus_get() is not self.floating_hk_entry:
                    self.floating_hk_var.set(hk)
            except KeyError:
                pass
            except Exception:
                self.floating_hk_var.set(hk)
