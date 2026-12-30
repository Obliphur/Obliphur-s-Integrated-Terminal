# -*- coding: utf-8 -*-
"""窗口 / 主题 / 统一单 WebView2 外壳 / 页面切换（零 Tkinter）。"""

from __future__ import annotations

import sys
from datetime import datetime

import closedtest
import config
import toast
from app.app_base import URBAN_NOTICE_FLAG, URBAN_NOTICE_HINTS
from config import APP_NAME, COLORS
from i18n import tr
from pages import (
    CommPage,
    ContractModel,
    ContractWebPageAdapter,
    HourLogPage,
    RoomPage,
    TimerPage,
    WebPageAdapter,
    WebSidebar,
    achievements_model,
    net_model,
    prescript_model,
    reset_model,
    settings_model,
    stats_model,
)
from pages.course_page import CoursePage
from pages.share_dock import AiDataView, ShareDock
from pages.ui_perf import measure
from pages.unified_shell import UnifiedWebShellServer
from .app_sidebar import SidebarMixin, _read_prefs


class _LazyPages(dict):
    """页面注册表：直接索引未创建页面时才实例化。"""

    def __init__(self):
        super().__init__()
        self.factories = {}

    def add_factory(self, key, factory):
        self.factories[key] = factory

    def __contains__(self, key):
        return dict.__contains__(self, key) or key in self.factories

    def created(self, key):
        return dict.__contains__(self, key)

    def __getitem__(self, key):
        if not dict.__contains__(self, key):
            factory = self.factories.pop(key, None)
            if factory is None:
                raise KeyError(key)
            dict.__setitem__(self, key, factory())
        return dict.__getitem__(self, key)


class WindowMixin(SidebarMixin):
    def _work_area(self):
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                rect = wintypes.RECT()
                if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
                    return rect.left, rect.top, rect.right, rect.bottom
            except Exception:
                pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _apply_geometry(self, initial=False):
        if initial:
            left, top, right, bottom = self._work_area()
            frame = config.scaled(40)
            w = min(config.scaled(config.WINDOW_W), int((right - left) * 0.96))
            h = min(config.scaled(config.WINDOW_H), int((bottom - top) * 0.96) - frame)
            x = left + max(0, (right - left - w) // 2)
            y = top + max(0, (bottom - top - h - frame) // 2)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.minsize(config.scaled(config.MIN_WINDOW_W), config.scaled(config.MIN_WINDOW_H))
        if initial and getattr(config, "FULLSCREEN_DEFAULT", 0):
            self._set_fullscreen(True)

    def _apply_theme(self):
        config.apply_theme(getattr(config, "THEME", config.DEFAULT_THEME))
        self._apply_titlebar()
        title = (tr("指令终端") if getattr(config, "THEME", "") == "urban_will" else APP_NAME) + closedtest.tag()
        if hasattr(self.root, "title_set"):
            self.root.title_set(title)
        srv = getattr(self, "shell_server", None)
        if srv is not None:
            srv.set_theme(
                dark=bool(config.THEME_DARK),
                name=str(getattr(config, "THEME", "") or ""),
                pixel=bool(getattr(config, "THEME_PIXEL", False)),
            )
        pages = getattr(self, "pages", None)
        if isinstance(pages, dict):
            for pg in list(pages.values()):
                if hasattr(pg, "apply_theme"):
                    try:
                        pg.apply_theme()
                    except Exception:
                        pass

    def _apply_titlebar(self):
        if hasattr(self.root, "apply_titlebar_theme"):
            self.root.apply_titlebar_theme()
        else:
            config.apply_titlebar(self.root)

    LAYOUT_STEPS = 1

    def _ensure_page(self, key: str):
        return self.pages[key]

    def _page_url(self, key: str) -> str:
        page = self._ensure_page(key)
        if hasattr(page, "get_web_url"):
            return str(page.get_web_url() or "")
        return ""

    def _build_layout(self, _parent, _cover=None):
        self._marks_shown = None
        self._mark_labels = {}
        self.nav_btns = {}
        self.nav_labels = {}
        if self._prescript_enabled():
            self.nav_labels["prescript"] = tr("指令")
        self.nav_labels.update({
            "timer": tr("计时器"),
            "net": tr("联网"),
            "log": tr("整点记录"),
            "stats": tr("统计"),
            "contract": tr("合约"),
            "course": tr("课程"),
            "settings": tr("设置"),
            "comm": tr("沟通"),
        })
        self._build_sidebar_order()
        self.web_sidebar = WebSidebar(
            self.root, self.nav_labels,
            order_get=lambda: self.sidebar_order,
            current_get=lambda: getattr(self, "current_page", "timer"),
            on_select=self.show_page,
            on_reorder=self.reorder_sidebar,
        )

        self.pages = _LazyPages()
        self.pages.add_factory("course", lambda: CoursePage(
            self.root, self.dm.data_dir, comm=self.comm, show_page=self.show_page,
            coread_getter=lambda: getattr(self, "coread_service", None),
            sync=getattr(self, "sync", None),
            on_exit=self._exit_course,
            toggle_sidebar=self._toggle_course_sidebar,
        ))
        if self._prescript_enabled():
            self.pages.add_factory("prescript", lambda: WebPageAdapter(
                self.root, lambda p: prescript_model.PrescriptModel(p, self.prescripts, on_exit=self._exit_prescript),
                model=lambda p: prescript_model.PrescriptModel(p, self.prescripts, on_exit=self._exit_prescript),
                renderer=prescript_model, page_key="prescript",
            ))

        def make_stats():
            def build(parent):
                page = stats_model.StatsModel(parent, self.dm, self.net, focus_live=self._focus_live)
                page.fog = self._fog_seed
                page.journal_get = self.prescripts.journal_view
                page.journal_set = self.prescripts.note_journal
                page.journal_logs = self.prescripts.logs_newest
                page.journal_synced = lambda: self.sync.sync_now() if self.sync.peers() else None
                page.contract_log = lambda: self.contract.history
                page.violation_log = lambda: self.dm.recent_violations()
                page.cal_live = self._calendar_live
                page.ach_store = self.ach
                return page
            return WebPageAdapter(self.root, build, tr("统计"), model=build, renderer=stats_model, page_key="stats")

        self.pages.add_factory("stats", make_stats)
        self.pages.add_factory("cal", make_stats)
        self.pages.add_factory("log", lambda: HourLogPage(
            self.root, self.dm, on_text_changed=self.update_log_badge,
            on_toggle=self.on_hour_log_toggle,
            on_open_settings=lambda: self.show_page("settings"),
            locked=lambda a, b, text, now: self.contract.hour_locked(
                a, b, text, now, config.FILL_WINDOW, self.dm.auto_text_for_key),
            split=self.contract.fine_hour,
            split_all=lambda: self.contract.has("fine"),
            on_filled=self._seal_extra, fog=self._fog_words,
            rest=lambda a, b, text: self.contract.rest_cell(a, b, text, self.dm.auto_text_for_key),
            sealed=lambda a, b: self.contract.hour_sealed(a, b),
        ))

        def build_contract(parent):
            return ContractModel(
                parent, self.contract, on_start=self.start_contract,
                on_abandon=self.abandon_contract, blocked=self.contract_block,
                net_used=lambda: self.net.used_all, on_change=self._paint_sidebar,
                rec_text=self._rec_text, on_stop_screen=self.terminate_recording,
                on_close_rand=self.close_random_term, on_lift_ban=self.lift_net_ban,
                on_pick=self._warn_pick_term, on_joint_pick=self._joint_pick_done,
                invite_fn=self._joint_invite_info, on_invite=self._joint_invite_respond,
                locked_fn=lambda: self.comm.joint_state() == "yes",
            )

        self.pages.add_factory("contract", lambda: ContractWebPageAdapter(
            self.root, build_contract, tr("合约"), model=build_contract,
        ))

        def build_settings(parent):
            return settings_model.SettingsModel(
                parent, self.settings,
                on_changed=self.on_settings_changed, on_sound=self.play_chime,
                on_dev_mode=self.on_dev_toggled, on_font_scale=self.on_font_scale_changed,
                on_theme=self.on_theme_changed, on_contract_theme=self.rebuild_ui,
                on_end_setup=self.end_setup_period, updater=self.updater,
                on_update_check=lambda: self.check_update(auto=False),
                on_update_install=self.install_update,
                on_update_relay=lambda: self.relay_updates(manual=True),
                sync=self.sync, achievements=self.ach,
                on_open_achievements=self._open_achievements,
                data_dir=self.dm.data_dir, recording=self.recording, on_delete_record=self.delete_recording,
                comm=self.comm, on_open_rules=self.open_rules_popup,
                alarm=self.alarm, ringer=self.ringer, co_alarm_fn=self._co_alarm_fn,
                ring_busy=lambda: self._alarm_win is not None,
                username_get=lambda: self.dm.username, username_set=self._set_username,
                on_open_floating_picker=lambda: getattr(self, "floating_tools", None) and self.floating_tools.open_picker(),
                on_open_floating_tool=lambda tid: getattr(self, "floating_tools", None) and self.floating_tools.open_tool(tid),
                on_calibrate_floating_size=lambda cb=None: getattr(self, "floating_tools", None) and self.floating_tools.open_size_calibrator(cb),
                on_open_reset=lambda: self.show_page("reset"),
            )

        self.pages.add_factory("settings", lambda: WebPageAdapter(
            self.root, build_settings, tr("设置"), model=build_settings, renderer=settings_model, page_key="settings",
        ))
        self.pages.add_factory("ach", lambda: WebPageAdapter(
            self.root, lambda p: achievements_model.AchievementsModel(p, self.ach, on_back=lambda: self.show_page("settings")),
            tr("成就"),
            model=lambda p: achievements_model.AchievementsModel(p, self.ach, on_back=lambda: self.show_page("settings")),
            renderer=achievements_model, page_key="ach",
        ))
        self.pages.add_factory("comm", lambda: CommPage(
            self.root, self.comm, username=lambda: self.dm.username,
            on_open_settings=self._open_comm_settings, on_joint=self._joint_pick_start,
            on_coread=self._open_coread, on_coread_end=self._end_coread_session,
            on_room=lambda: self.show_page("room"),
        ))
        self.pages.add_factory("room", lambda: RoomPage(
            self.root, self.comm, self.dm.data_dir, username=lambda: self.dm.username,
            on_back=self._exit_room, on_open_page=self.show_page,
            on_open_settings=self._open_comm_settings,
            on_music=lambda: self._ensure_page("comm")._review_performance(),
            on_coread=lambda: self._ensure_page("comm")._reading(),
            on_joint=self._joint_pick_start,
            on_set_sidebar_visible=self._set_sidebar_visible,
        ))
        self.pages.add_factory("net", lambda: WebPageAdapter(
            self.root, lambda p: net_model.NetModel(p, self), tr("联网申请"),
            model=lambda p: net_model.NetModel(p, self), renderer=net_model, page_key="net",
        ))
        self.pages.add_factory("timer", lambda: TimerPage(self.root, self))
        self._ensure_page("timer")
        self.pages.add_factory("reset", lambda: WebPageAdapter(
            self.root, lambda p: reset_model.ResetModel(p, self), tr("重置"),
            model=lambda p: reset_model.ResetModel(p, self), renderer=reset_model, page_key="reset",
        ))

        self.share_dock = ShareDock(self.root, self.comm, on_view=lambda: self._share_sync_ui(True))
        self.ai_data_view = AiDataView(self.root)
        self._share_ai_at = 0.0

        # 统一单 WebView2 SPA 外壳
        old_srv = getattr(self, "shell_server", None)
        if old_srv is not None:
            try:
                old_srv.stop()
            except Exception:
                pass
        shell_srv = UnifiedWebShellServer(
            order=list(self.sidebar_order),
            on_notification=self.notifications.notify,
            on_select_page=lambda k: self.root.after(0, lambda key=k: self.show_page(key)),
            on_reorder=self.reorder_sidebar,
            nav_modes=_read_prefs(self._sidebar_prefs).get("nav_modes"),
            on_nav_mode=lambda k, m: self.root.after(0, lambda: self._save_nav_mode(k, m)),
            on_sleep_wake=lambda: self.root.after(0, self.wake),
        )
        for key, label in self.nav_labels.items():
            shell_srv.register_page(key, label, url_provider=lambda k=key: self._page_url(k))
        # 隐藏路由（不占侧边栏入口）
        for hidden_key, hidden_label in (("room", "小屋"), ("ach", "成就"), ("reset", "重置"), ("cal", "日历")):
            shell_srv._pages[hidden_key] = {"key": hidden_key, "label": hidden_label, "url": ""}
            shell_srv._url_providers[hidden_key] = lambda k=hidden_key: self._page_url(k)
        shell_srv.set_theme(
            dark=bool(config.THEME_DARK),
            name=str(getattr(config, "THEME", "") or ""),
            pixel=bool(getattr(config, "THEME_PIXEL", False)),
        )
        shell_srv.attach_toast_sink()
        self.shell_server = shell_srv
        shell_url = shell_srv.start()
        if hasattr(self.root, "navigate"):
            self.root.navigate(shell_url)

    def rebuild_ui(self):
        if self._rebuilding or self.shutting_down:
            return
        self._rebuilding = True
        try:
            self._apply_theme()
            self._paint_sidebar()
            if getattr(self, "sleep_since", None) is not None:
                self._show_sleep_cover()
        finally:
            self._rebuilding = False

    def _apply_scheduled_theme(self, rebuild: bool = True) -> bool:
        """若开启了定时切换主题且当前主题与时段目标不一致，自动切换。"""
        target = config.scheduled_theme_at()
        if not target or target == getattr(config, "THEME", ""):
            return False
        config.THEME = target
        if rebuild:
            self.rebuild_ui()
            if getattr(self, "floating_tools", None) is not None:
                self.floating_tools.apply_theme()
        return True

    def _scheduled_theme_tick(self):
        if self.shutting_down:
            return
        try:
            self._apply_scheduled_theme(rebuild=True)
        except Exception:
            pass
        self._theme_sched_job = self.root.after(30000, self._scheduled_theme_tick)

    def on_theme_changed(self):
        self._apply_scheduled_theme(rebuild=False)
        self.rebuild_ui()
        if getattr(self, "floating_tools", None) is not None:
            self.floating_tools.apply_theme()
        if config.THEME == "urban_will":
            self.root.after(120, self._city_will_notice)

    def _city_will_notice(self):
        if config.THEME != "urban_will" or self.shutting_down:
            return
        shown = int(self.dm.daily_flag(URBAN_NOTICE_FLAG) or 0)
        toast.notice(
            tr("都市之意"),
            tr("也许我们时刻都在随波逐流,只不过是被赋予了选择漂流对象的那一缕所谓的自由..."),
            [(tr("确定"), None, True)],
            hint=tr("(可以在设置-日常修改日程...)") if shown < URBAN_NOTICE_HINTS else None,
        )
        if shown < URBAN_NOTICE_HINTS:
            self.dm.set_daily_flag(URBAN_NOTICE_FLAG, str(shown + 1))

    def on_font_scale_changed(self):
        self.ui_scale = config.detect_ui_scale()
        base = float(self.settings.value("FONT_SCALE") or 1.0)
        config.UI_SCALE = self.ui_scale * base
        self.rebuild_ui()

    def _cancel_jobs(self):
        self.shutting_down = True
        try:
            self.comm.flush(2.0)
        except Exception:
            pass
        for job in (
            self.midnight_job, self.hourly_job, self.update_job,
            self.net_job, getattr(self, "apply_job", None),
            getattr(self, "window_job", None),
            getattr(self, "window_focus_job", None),
            getattr(self, "app_rules_job", None),
            getattr(self, "prestart_job", None),
            getattr(self, "prescript_job", None),
            getattr(self, "sync_job", None),
        ):
            if not job:
                continue
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self.midnight_job = self.hourly_job = self.update_job = None
        self.net_job = self.apply_job = self.window_job = self.window_focus_job = None
        self.app_rules_job = None
        self.prestart_job = None
        self.prescript_job = None
        srv = getattr(self, "shell_server", None)
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass
        for pg in list((getattr(self, "pages", None) or {}).values()):
            if hasattr(pg, "destroy"):
                try:
                    pg.destroy()
                except Exception:
                    pass
        try:
            self.prescripts.save()
        except Exception:
            pass

    def _exit_room(self):
        self.show_page("comm")

    def _set_username(self, name: str):
        self.dm.set_username(name)
        if dict.__contains__(self.pages, "room"):
            self.pages["room"].refresh()
        if dict.__contains__(self.pages, "comm"):
            self.pages["comm"].refresh(force=True)

    def show_page(self, key: str):
        if key != "timer" and key != getattr(self, "current_page", None) and not getattr(self, "_page_from_sync", False):
            tid = self.contract.fog_switch(datetime.now(), self.sync.my_id)
            if tid:
                self.contract_violation(tr("黑雾中频繁切换页面"), tid)
        if key in ("settings", "ach") and self.contract.fog():
            toast.warn(tr("黑雾笼罩: 合约期间无法打开设置。"))
            return
        with measure(f"switch.{key}"):
            self._show_page(key)

    def _set_sidebar_visible(self, visible: bool):
        self._sidebar_visible = bool(visible)
        srv = getattr(self, "shell_server", None)
        if srv is not None:
            srv.set_current(getattr(self, "current_page", "timer"), fullscreen=not self._sidebar_visible)

    def _exit_course(self):
        back = getattr(self, "_course_back", "timer")
        target = back if (back in self.pages and back not in ("course", "prescript")) else "timer"
        self.show_page(target)

    def _toggle_course_sidebar(self):
        cur_vis = bool(getattr(self, "_sidebar_visible", False))
        self._set_sidebar_visible(not cur_vis)

    def _show_page(self, key: str):
        if getattr(self, "_joint_pick", False) and key != "contract":
            self._joint_pick_cancel()
        if key == "prescript" and getattr(self, "current_page", "") != "prescript":
            self._prescript_back = getattr(self, "current_page", "timer")
        if key == "course" and getattr(self, "current_page", "") != "course":
            self._course_back = getattr(self, "current_page", "timer")
        entering = key != getattr(self, "current_page", None)
        prev = getattr(self, "current_page", None)
        self.current_page = key

        on_now = key == "prescript"
        if on_now != getattr(self, "_prescript_noted", False):
            self._prescript_noted = on_now
            if not getattr(self, "_page_from_sync", False):
                try:
                    self.prescripts.note_page(on_now, self.sync.my_id)
                    if self.sync.peers():
                        self.sync.sync_now()
                except Exception:
                    pass
        try:
            self.prescripts.page_changed()
        except Exception:
            pass

        if prev and prev != key and dict.__contains__(self.pages, prev):
            old_p = self.pages[prev]
            if hasattr(old_p, "hide"):
                old_p.hide()

        target = self._ensure_page(key)
        if key == "net":
            self.refresh_net(force=True)
        elif key == "reset":
            self.refresh_reset()
        if hasattr(target, "show"):
            target.show()

        srv = getattr(self, "shell_server", None)
        if srv is not None:
            self._sidebar_visible = key not in ("course", "prescript")
            srv.set_current(key, fullscreen=not self._sidebar_visible)

        if entering:
            ws = getattr(target, "_web_server", None)
            if ws is not None:
                ws.notify("motion", {"off": bool(config.REDUCE_MOTION), "enter": True})
        if key != "comm":
            self.comm.set_viewing(False)
        try:
            self.comm.share_page_changed(key)
            self._share_sync_ui(True)
        except Exception as e:
            self._log_window(f"ERROR    share {type(e).__name__}: {e}")
        self.update_log_badge()
        self.update_settings_badge()
        self.update_comm_badge()
