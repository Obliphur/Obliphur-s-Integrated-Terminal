

import tkinter as tk
from datetime import datetime
from tkinter import ttk

import config
import toast
from config import COLORS
from i18n import tr
from settings_manager import SETTINGS_PAGES
from ..ui_perf import measure
from ..widgets import (ScrollArea, smooth, cfg, flavor,
                       show_pack, hide_pack, show_grid, hide_grid)



from .settings_form import FormMixin
from .settings_cards import CardsMixin
from .settings_comm import CommSettingsMixin
from .settings_record import RecordSettingsMixin
from .settings_external import ExternalSettingsMixin
from .settings_extra import ExtraSettingsMixin
from .settings_floating import FloatingSettingsMixin


class SettingsPage(FormMixin, CardsMixin, CommSettingsMixin, RecordSettingsMixin, ExternalSettingsMixin, ExtraSettingsMixin, FloatingSettingsMixin, tk.Frame):
    def __init__(self, master, settings, on_changed=None, on_sound=None,
                 on_dev_mode=None, on_font_scale=None,
                 on_theme=None, on_end_setup=None, updater=None, on_update_check=None,
                 on_update_install=None, on_update_relay=None, sync=None, achievements=None,
                 on_open_achievements=None, data_dir=None, recording=None, on_delete_record=None,
                 on_contract_theme=None, comm=None, on_open_rules=None,
                 alarm=None, ringer=None, co_alarm_fn=None, ring_busy=None,
                 username_get=None, username_set=None,
                 on_open_floating_picker=None, on_calibrate_floating_size=None,
                 on_open_floating_tool=None, on_open_reset=None):
        super().__init__(master, bg=COLORS["bg"])
        self.comm = comm
        self.on_open_floating_picker = on_open_floating_picker
        self.on_open_reset = on_open_reset
        self.on_calibrate_floating_size = on_calibrate_floating_size
        self.on_open_floating_tool = on_open_floating_tool
        self.username_get = username_get
        self.username_set = username_set
        self.on_open_rules = on_open_rules
        self.alarm = alarm                              # 闹钟 (1.0.359): alarm.Alarm / alarm.Ringer / 共时闹钟 f() / 现在有没有在响
        self.ringer = ringer
        self._co_alarm_fn = co_alarm_fn or (lambda: None)
        self._ring_busy = ring_busy or (lambda: False)
        self.alarm_ui = None
        self.sm = settings
        self.ach_store = achievements
        self.on_open_achievements = on_open_achievements
        self.data_dir = data_dir                        # 录像: 数据目录 (recordings/merged/<kind>)
        self.recording = recording or (lambda kind: False)   # 本机此刻在录这一路吗 (合约页"录像中"用)
        self.on_delete_record = on_delete_record or (lambda cid, kind: None)   # 删录像 (并同步删除给别的设备)
        self._rec_lists = {}
        self._rec_sig = {}
        self._cam_state = None
        self._cam_devices = []          # 本机的摄像头 [{id, name}] (后台线程枚举)
        self._cam_choices = []          # 选择摄像头下拉框: [(值, 显示的文字)]
        self._cam_sig = None
        self.lbl_ach_count = None
        self.updater = updater
        self.on_update_check = on_update_check
        self.on_update_install = on_update_install
        self.on_update_relay = on_update_relay
        self.sync = sync
        self.sync_panel = None
        self.update_card = None
        self.on_changed = on_changed
        self.on_sound = on_sound
        self.on_dev_mode = on_dev_mode
        self.on_font_scale = on_font_scale
        self.on_theme = on_theme
        self.on_contract_theme = on_contract_theme
        self.on_end_setup = on_end_setup
        self.setup_card = None
        self._page_keys = {}
        self._rows = {}          # 选项类设置的行 (各页上半部分)
        self._num_rows = {}      # 数值类设置的行 (各页下半部分)
        self.areas = {}          # 每个模块一页
        self._tab = "basic"
        self._syncing = False
        self._dirty_keys = set()
        self._search_matches = []
        self._highlight_job = None
        self._highlight_restore = None

        self._i18n_widgets = []
        self._choices_widgets = []
        self._build()


    def _track(self, widget, key=None, *, translate: bool = True):
        self._i18n_widgets.append((widget, key, translate))
        return widget

    def _retranslate(self):
        for widget, key, translate in self._i18n_widgets:
            try:
                if callable(key):
                    widget.config(text=key())
                else:
                    widget.config(text=tr(key) if translate else key)
            except Exception:
                continue

        for key, widget in self._choices_widgets:
            try:
                widget.config(values=[lab for _v, lab in
                                      self.sm.labeled_values(key, translate=True)])
            except Exception:
                continue

    def _build(self):
        bg = COLORS["bg"]

        hdr = tk.Frame(self, bg=bg)
        hdr.pack(fill="x", padx=28, pady=(18, 6))
        self._track(tk.Label(
            hdr, text=tr("⚙  设置"), bg=bg, fg=COLORS["text"],
            font=config.font("h1", bold=True)
        ), "⚙  设置").pack(side="left")

        search_box = tk.Frame(hdr, bg=bg)
        search_box.pack(side="right", pady=(4, 0))
        tk.Label(search_box, text="🔍", bg=bg, fg=COLORS["text_dim"],
                 font=config.font("body")).pack(side="left", padx=(0, 4))
        self.var_search = tk.StringVar()
        self.ent_search = ttk.Entry(search_box, textvariable=self.var_search, width=22)
        self.ent_search.pack(side="left")
        self.ent_search.bind("<Return>", lambda _e: self._jump_search_first())
        self.ent_search.bind("<Escape>", lambda _e: self._clear_search())
        self.btn_search_clear = tk.Label(
            search_box, text="×", bg=bg, fg=COLORS["text_dim"],
            font=config.font("body", bold=True), cursor="hand2", padx=4)
        self.btn_search_clear.bind("<Button-1>", lambda _e: self._clear_search())
        self.var_search.trace_add("write", lambda *_a: self._on_search_change())

        # 一个模块一页, 顺序和左侧导航一致
        tabs = tk.Frame(self, bg=bg)
        tabs.pack(fill="x", padx=28, pady=(2, 4))
        self._tab_btns = {}
        for key, text in SETTINGS_PAGES:
            b = self._track(tk.Label(
                tabs, text=tr(text), font=config.font("body", bold=True),
                padx=14, pady=4, cursor="hand2"), text)
            b.place(x=0, y=0)
            b.bind("<Button-1>", lambda e, k=key: self._click_tab(k))
            self._tab_btns[key] = b

        def wrap_tabs(event):
            row = used = 0
            height = max(button.winfo_reqheight() for button in self._tab_btns.values()) + 4
            for button in self._tab_btns.values():
                width = button.winfo_reqwidth() + 6
                if used and used + width > event.width:
                    row += 1
                    used = 0
                button.place(x=used, y=row * height)
                used += width
            tabs.configure(height=(row + 1) * height)
        tabs.bind("<Configure>", wrap_tabs)

        self.search_results_frame = tk.Frame(
            self, bg=COLORS["bg_card"],
            highlightbackground=COLORS["border"], highlightthickness=1)

        self.stack = tk.Frame(self, bg=bg)
        self.stack.pack(fill="both", expand=True, padx=26, pady=(6, 0))

        for key, _text in SETTINGS_PAGES:
            self.areas[key] = ScrollArea(self.stack, height=420, bg=bg)

        # ---- 基本设置: 配置期, 成就, 设备同步, 以及整个程序的外观 (语言 / 字号 / 主题) ----
        self.area = self.areas["basic"]
        body = self.area.inner
        self._build_setup_card(body)
        self._build_username_card(body)
        self._build_achievements_card(body)
        if self.sync is not None:
            from ..sync_panel import SyncPanel
            self.sync_panel = SyncPanel(body, self.sync)
            self.sync_panel.pack(fill="x")
        self._build_page_items("basic")
        self._build_update_card(body)
        self._build_external_card(body)
        # 作者的话: 为什么设置要等 48 小时 (MECHANICS.md 1.1)
        for i, zh in enumerate((
                "在设计预期上 只要不是有绝对的正当理由 应该很少有改变能坚持过48h的等待期.\n这是一个理智与本能的抗争的常见结果.\n这个软件的一个理念就是放大理智优势,保留本能空间.",
                "'放松'方向的改变会被限制,是在希望未来的某一刻,理智只需要占据短暂的上风,就能阻止这个进程.\n为什么'收紧'也需要限制?作者希望用户不要竭泽而渔.你可能想到多的一个小时学习时间有多有价值 但是可能想不到少的一个小时休息时间会对心理健康有多大的压力.所以请在这一段时间好好考虑少的时间/禁用某些关键网站会对你的生活有什么影响.",
                "如果你很有动力,试试合约!")):
            fv = flavor(body, tr(zh), bg=bg, pad=12)
            self._track(fv.label, zh)
            fv.pack(fill="x", pady=(14 if i == 0 else 8, 6 if i else 0))

        # ---- 其余模块: 上面是选项, 下面是数值 ----
        for key, _text in SETTINGS_PAGES[1:]:
            if key == "record":
                self._build_record_page(self.areas[key].inner)
            if key == "net":
                self._build_rules_card(self.areas[key].inner)
            if key == "comm":
                self._build_comm_page(self.areas[key].inner)
            if key == "models":
                self._build_models_page(self.areas[key].inner)
            if key == "extra":
                self._build_extra_page(self.areas[key].inner)
            if key == "floating":
                self._build_floating_page(self.areas[key].inner)
            if key == "alarm" and self.alarm is not None:
                from ..alarm_ui import AlarmSettings
                self.alarm_ui = AlarmSettings(self, self.areas[key].inner)
            self._build_page_items(key)
            if key == "record":
                self._build_record_lists(self.areas[key].inner)

        # ---- 各页共用的底栏 ----
        foot = tk.Frame(self, bg=bg)
        foot.pack(fill="x", padx=28, pady=(4, 10))
        self.foot = foot
        self.lbl_global = tk.Label(
            foot, text="", bg=bg, fg=COLORS["text_dim"],
            font=config.font("small"), anchor="w", justify="left"
        )
        self.lbl_global.pack(fill="x", pady=(0, 6))
        btns = tk.Frame(foot, bg=bg)
        btns.pack(fill="x")
        self._track(ttk.Button(btns, text=tr("💾 保存本页修改"), style="Accent.TButton",
                               command=self._save_all),
                    "💾 保存本页修改").pack(side="left")
        self.btn_cancel_all = self._track(
            ttk.Button(btns, text=tr("↩ 取消全部待生效修改"), command=self._cancel_all),
            "↩ 取消全部待生效修改")
        self.btn_cancel_all.pack(side="left", padx=(8, 0))

        self.show_tab(self._tab)

    def co_alarm_fn(self):
        return self._co_alarm_fn()

    def ring_busy(self) -> bool:
        return bool(self._ring_busy())

    def refresh_alarm(self):
        """闹钟页开着时每秒调一次: 下一次响铃的时间 / 试听按钮."""
        if self.alarm_ui is not None and self._tab == "alarm":
            self.alarm_ui.refresh()

    def _dirty_in_tab(self, tab: str):
        choices, nums = self._page_keys.get(tab, ([], []))
        return [k for k in (choices + nums) if k in self._dirty_keys]

    def _confirm_leave_tab(self, target_tab: str) -> bool:
        if target_tab == self._tab:
            return True
        dirty = self._dirty_in_tab(self._tab)
        if not dirty:
            return True
        if not toast.ask(
            tr("当前页有未保存的修改，切换分页将放弃这些修改，确定继续吗？"),
            title=tr("放弃未保存修改"),
            ok_text=tr("放弃并切换"),
            cancel_text=tr("留在本页"),
            danger=True,
        ):
            return False
        self._discard_dirty(dirty)
        return True

    @smooth
    def _click_tab(self, key: str):
        if key == self._tab:
            return
        if not self._confirm_leave_tab(key):
            return
        self.show_tab(key)

    def _clear_search(self):
        if self.var_search.get():
            self.var_search.set("")
        hide_pack(self.search_results_frame)
        hide_pack(self.btn_search_clear)

    def _on_search_change(self):
        kw = self.var_search.get().strip().lower()
        for w in self.search_results_frame.winfo_children():
            w.destroy()
        self._search_matches = []
        if not kw:
            hide_pack(self.search_results_frame)
            hide_pack(self.btn_search_clear)
            return
        show_pack(self.btn_search_clear, side="left", padx=(2, 0))
        page_titles = {k: tr(t) for k, t in SETTINGS_PAGES}
        matches = []
        for page, _title in SETTINGS_PAGES:
            choices, nums = self._page_keys.get(page, ([], []))
            p_title = page_titles.get(page, page)
            for key in choices:
                spec = self._rows[key]["spec"]
                label = tr(spec.get("label", key))
                if kw in label.lower() or kw in key.lower() or kw in p_title.lower():
                    matches.append((page, key, p_title, label))
            for key in nums:
                spec = self._num_rows[key]["spec"]
                label = tr(spec.get("short") or spec.get("label") or key)
                if kw in label.lower() or kw in key.lower() or kw in p_title.lower():
                    matches.append((page, key, p_title, label))
        self._search_matches = matches
        card = COLORS["bg_card"]
        if not matches:
            tk.Label(
                self.search_results_frame, text=tr("未找到匹配的设置项"),
                bg=card, fg=COLORS["text_dim"], font=config.font("small"), anchor="w",
                padx=12, pady=6
            ).pack(fill="x")
        else:
            for page, key, p_title, label in matches[:8]:
                item = tk.Label(
                    self.search_results_frame,
                    text=f"[{p_title}]  {label}",
                    bg=card, fg=COLORS["text"], font=config.font("small"),
                    anchor="w", padx=12, pady=4, cursor="hand2"
                )
                item.pack(fill="x")
                item.bind("<Enter>", lambda _e, w=item: cfg(w, fg=COLORS["accent"]))
                item.bind("<Leave>", lambda _e, w=item: cfg(w, fg=COLORS["text"]))
                item.bind("<Button-1>", lambda _e, p=page, k=key: self._jump_to_setting(p, k))
        show_pack(self.search_results_frame, fill="x", padx=28, pady=(2, 4), before=self.stack)

    def _jump_search_first(self):
        if self._search_matches:
            page, key, _pt, _lb = self._search_matches[0]
            self._jump_to_setting(page, key)

    def _jump_to_setting(self, page: str, key: str):
        if page != self._tab and not self._confirm_leave_tab(page):
            return
        self._clear_search()
        self.show_tab(page)
        self.after(30, lambda p=page, k=key: self._scroll_and_highlight(p, k))

    def _scroll_and_highlight(self, page: str, key: str):
        area = self.areas.get(page)
        if area is None:
            return
        if self._highlight_job is not None:
            try:
                self.after_cancel(self._highlight_job)
            except tk.TclError:
                pass
            self._highlight_job = None
        if self._highlight_restore is not None:
            try:
                self._highlight_restore()
            except Exception:
                pass
            self._highlight_restore = None

        target = None
        restore = None
        if key in self._rows:
            frame = self._rows[key]["frame"]
            target = frame
            old_bg = frame.cget("highlightbackground")
            old_th = frame.cget("highlightthickness")
            frame.configure(highlightbackground=COLORS["accent"], highlightthickness=2)
            restore = lambda f=frame, b=old_bg, t=old_th: f.configure(
                highlightbackground=b, highlightthickness=t)
        elif key in self._num_rows:
            row = self._num_rows[key]
            target = row["name"]
            old_fg = target.cget("fg")
            target.configure(fg=COLORS["accent"])
            restore = lambda w=target, fg=old_fg: w.configure(fg=fg)
        if target is None:
            return
        try:
            area.inner.update_idletasks()
            total_h = max(1, area.inner.winfo_height())
            y = target.winfo_rooty() - area.inner.winfo_rooty()
            frac = max(0.0, min(1.0, (y - 40) / float(total_h)))
            area.canvas.yview_moveto(frac)
        except Exception:
            pass
        self._highlight_restore = restore

        def _clear():
            self._highlight_job = None
            fn = self._highlight_restore
            self._highlight_restore = None
            if fn is not None:
                try:
                    fn()
                except Exception:
                    pass

        self._highlight_job = self.after(1800, _clear)

    def show_tab(self, key: str):
        if key not in self.areas:
            key = "basic"
        self._tab = key
        for k, a in self.areas.items():
            if k != key:
                hide_pack(a)
        show_pack(self.areas[key], fill="both", expand=True)
        if key == "record":
            self._rec_sig = {}
            self._check_camera()
        if key == "alarm" and self.alarm_ui is not None:
            self.alarm_ui.refresh()
        if key in ("comm", "models", "alarm", "extra", "floating"):
            if key == "comm":
                self._refresh_comm()
            if key == "models":
                self._refresh_models_page()

            hide_pack(self.foot)                 # 沟通 / 额外功能 / 悬浮窗 / 闹钟即时保存，无需提交本页。
        else:
            show_pack(self.foot, fill="x", padx=28, pady=(4, 10))
        self.refresh()
        for k, b in self._tab_btns.items():
            if k == key:
                cfg(b, bg=COLORS.get("accent_fill", COLORS["accent"]),
                    fg=COLORS.get("on_accent_fill", COLORS["on_accent"]))
            else:
                cfg(b, bg=COLORS["bg_card"], fg=COLORS["text"])

    # ---- 标记: 不需要等待的设置项 ----

    def _badge(self, key: str):
        tag = self.sm.wait_tag(key)
        if tag == "instant":
            return tr("⚡ 即时生效"), COLORS["success"]
        if tag == "setup":
            return tr("⚡ 配置期内即时"), COLORS["success"]
        if tag == "free":
            return tr("⚡ 这一次修改免等待"), COLORS["success"]
        return "", COLORS["text_dim"]


    def refresh(self):
        with measure(f"settings.{self._tab}"):
            self._refresh_tab()

    def _refresh_tab(self):
        if self._tab == "basic":
            self._refresh_update_card()
            self.refresh_achievements()
        elif self._tab == "record":
            self.refresh_records()
        elif self._tab == "floating":
            self._refresh_floating_page()
        # 文字翻译不用每次刷新都重设: 换语言时整个界面会重建.
        # 下面只改真正变了的属性 (cfg), 避免每次刷新把几十个控件全部重画一遍.
        if self._tab == "basic" and self.setup_card is not None:
            left = self.sm.setup_left_seconds()
            if left > 0:
                h, rem = divmod(left, 3600)
                cfg(self.lbl_setup, text=tr("还剩 {h} 小时 {m} 分.").format(h=h, m=rem // 60))
                if self.setup_card.winfo_manager() != "pack":
                    others = [w for w in self.area.inner.pack_slaves() if w is not self.setup_card]
                    kw = {"before": others[0]} if others else {}
                    self.setup_card.pack(fill="x", pady=(2, 8), **kw)
            else:
                hide_pack(self.setup_card)

        self._syncing = True
        try:
            choices, numbers = self._page_keys[self._tab]
            for key in choices:
                row = self._rows[key]
                self._sync_widget(key)
                cfg(row["lbl_current"],
                    text=f"{tr('当前')}: {tr(self.sm.display(key))}")
                overridden, over_disp = self._contract_override_info(key)
                if overridden:
                    cfg(row["badge"],
                        text=tr("🔒 合约覆盖中 ({v})").format(v=over_disp),
                        fg=COLORS["warn"])
                    w = row["widget"]
                    if row.get("readonly"):
                        cfg(w, state="disabled")
                    else:
                        w.state(["disabled"])
                    for extra in (row.get("custom_entry"), row.get("btn_submit"), row.get("btn_pick")):
                        if extra is not None:
                            extra.state(["disabled"])
                else:
                    text, color = self._badge(key)
                    cfg(row["badge"], text=text, fg=color)
                    w = row["widget"]
                    if row.get("readonly"):
                        cfg(w, state="readonly")
                    else:
                        w.state(["!disabled"])
                    for extra in (row.get("custom_entry"), row.get("btn_submit"), row.get("btn_pick")):
                        if extra is not None:
                            extra.state(["!disabled"])

                if self.sm.is_staged(key):
                    cfg(row["lbl_pending"],
                        text=tr("待生效: {value}   ·   {when}").format(
                            value=tr(self.sm.display_value(key, self.sm.staged(key)['value'])),
                            when=self.sm.apply_at_text(key))
                    )
                    show_pack(row["btn_cancel"], side="left", padx=(10, 0))
                else:
                    cfg(row["lbl_pending"], text="")
                    hide_pack(row["btn_cancel"])

            today = datetime.now().weekday()
            for key in numbers:
                row = self._num_rows[key]
                spec = row["spec"]
                self._sync_num(key)
                cur = ""                  # 不再显示 "当前: …"
                if key in config.WEEKDAY_KEYS:
                    # 星期倍率: 显示这一天实际能联网多久, 并标出今天
                    quota = float(config.DAILY_LIMIT) * float(self.sm.value(key))
                    cur = f"→  {config.fmt_hm(quota)}"
                    is_today = config.WEEKDAY_KEYS.index(key) == today
                    cfg(row["name"], text=tr(spec["short"]) + (
                        f"  ({tr('今天')})" if is_today else ""),
                        fg=COLORS["accent"] if is_today else COLORS["text"])
                cfg(row["lbl_current"], text=cur)
                overridden, over_disp = self._contract_override_info(key)
                if overridden:
                    cfg(row["badge"],
                        text=tr("🔒 合约覆盖中 ({v})").format(v=over_disp),
                        fg=COLORS["warn"])
                    row["entry"].state(["disabled"])
                    if row.get("btn_submit") is not None:
                        row["btn_submit"].state(["disabled"])
                else:
                    text, color = self._badge(key)
                    cfg(row["badge"], text=text, fg=color)
                    row["entry"].state(["!disabled"])
                    if row.get("btn_submit") is not None:
                        row["btn_submit"].state(["!disabled"])
                if self.sm.is_staged(key):
                    cfg(row["lbl_pending"],
                        text=tr("待生效: {value}   ·   {when}").format(
                            value=self.sm.display_value(key, self.sm.staged(key)['value']),
                            when=self.sm.apply_at_text(key)))
                    show_grid(row["pend"])
                else:
                    cfg(row["lbl_pending"], text="")
                    hide_grid(row["pend"])
        finally:
            self._syncing = False

        n = self.sm.staged_count()
        nxt = self.sm.seconds_until_next()
        if n and nxt is not None:
            h, rem = divmod(int(nxt), 3600)
            m = rem // 60
            cfg(self.lbl_global,
                text=tr("待生效修改 {n} 项 · 最近一项 {h} 小时 {m} 分后生效").format(
                    n=n, h=h, m=m),
                fg=COLORS["warn"]
            )
            if self.btn_cancel_all.instate(["disabled"]):
                self.btn_cancel_all.state(["!disabled"])
        else:
            cfg(self.lbl_global, text=tr("当前没有待生效的修改."), fg=COLORS["text_dim"])
            if not self.btn_cancel_all.instate(["disabled"]):
                self.btn_cancel_all.state(["disabled"])




def _provider_label(provider: str) -> str:
    import ai_assist
    return ai_assist.PROVIDERS.get(provider, ai_assist.PROVIDERS["custom"])["label"]


def _fmt_size(n: int) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.2f} GB"
