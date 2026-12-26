"""成就 (MECHANICS 17): 条件判定 / 同步 / 弹窗 / 成就页入口.

从 app.py 的 BreakTimerApp 拆出来的 mixin: 状态都在 self 上, 这里只放方法.
成就本身的规则在 achievements.py.
"""

from datetime import datetime

import achievements


class AchievementsMixin:
    # ---- 成就 (MECHANICS 17) ----

    def check_achievements(self):
        """每 5 秒 (以及启动时) 判定一遍; 新达成的弹出提示, 浮在窗口上直到手动关掉."""
        if self.shutting_down or self.dm.resetting:
            return
        days = set(self.dm.study_data).union(
            *((led.get("study") or {}) for led in (self.dm.peer_ledgers() or [])))
        try:
            days.update(self.dm.extra_days())
        except Exception:
            pass
        study = {d: self.dm._study_all(d) for d in days}
        facts = achievements.Facts(datetime.now(), self.ach.first, self.settings.in_setup(),
                                   study, self.dm.hour_days, self.contract.history,
                                   carry=self.break_carry)
        self._after_achievements(self.ach.check(facts))

    def on_achievements_synced(self, changes: dict):
        """别的设备达成的成就 (设备同步): 本机也算达成, 同样弹出提示."""
        self._after_achievements(self.ach.merge(changes))

    def _after_achievements(self, new):
        settings_page = self.pages.get("settings") if new else None
        if settings_page is not None:
            settings_page.refresh_achievements()
        achievements_page = self.pages.get("ach") if new and self.current_page == "ach" else None
        if achievements_page is not None:
            achievements_page.refresh()
        self.ach_popups.sync()

    def _open_achievements(self):
        try:
            if self.root.state() in ("iconic", "withdrawn"):
                self.root.deiconify()
            self.root.lift()
        except Exception:
            pass
        self.show_page("ach")


class AchievementPopups:
    """新达成成就的零 Tkinter 提示管理器（路由至 toast.notice）。"""

    def __init__(self, _root, store, on_open=None):
        self.store = store
        self.on_open = on_open
        self.hold = lambda: False
        self._shown: set[str] = set()

    def sync(self):
        if callable(self.hold) and self.hold():
            return
        import toast
        from i18n import tr
        pending = []
        if hasattr(self.store, "pending_popups"):
            try:
                pending = list(self.store.pending_popups() or [])
            except Exception:
                pending = []
        elif hasattr(self.store, "unseen"):
            try:
                pending = list(self.store.unseen() or [])
            except Exception:
                pending = []
        for aid in pending:
            key = str(aid)
            if key in self._shown:
                continue
            self._shown.add(key)
            meta = achievements.BY_ID.get(key) if hasattr(achievements, "BY_ID") else None
            name = meta.name if meta and hasattr(meta, "name") else key
            btns = [(tr("查看"), self.on_open, True), (tr("知道了"), None, False)] if callable(self.on_open) else [(tr("知道了"), None, True)]
            toast.notice(tr("成就达成"), str(name), btns)

    def close_all_windows(self):
        return None

