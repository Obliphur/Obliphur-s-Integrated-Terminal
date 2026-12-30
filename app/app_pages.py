# -*- coding: utf-8 -*-
"""页面侧的小块：日程跟随 / 闹钟 / 规则弹窗 / 侧边栏状态 / 外出按钮文字（零 Tkinter）。"""

from __future__ import annotations

import sys
from datetime import datetime

import comm as comm_mod
import config
import toast
from config import IDLE, ON_BREAK, RUNNING
from i18n import tr


class PagesMixin:
    # ---- 日程跟随 (MECHANICS 24.17) ----
    def _sf_close(self):
        self._sf_win = None

    def _sf_ask(self, kind: str, text: str):
        self._sf_close()
        if self.shutting_down:
            return
        self._sf_win = toast.notice(tr("日程跟随"), text, [
            (tr("不用"), None, False),
            (tr("跟随"), lambda: self._sf_follow(kind), True),
        ])

    def _sf_follow(self, kind: str):
        self._sf_win = None
        try:
            if self.contract.active:
                toast.warn(tr("合约中不能跟随。"))
                return
            if self.behavior.active() is not None:
                toast.warn(tr("外出中不能跟随。"))
                return
            if self.sleep_since is not None and kind != "sleep":
                self.wake()
            if kind == "focus":
                if self.state != RUNNING:
                    self.on_action()
            elif kind == "rest":
                if self.state == RUNNING:
                    self.on_action()
                elif self.state == IDLE:
                    self.on_break_button()
            elif kind == "sleep":
                if self.sleep_since is None:
                    if self.state == RUNNING:
                        self.on_action()
                    if self.state == ON_BREAK:
                        self.end_break_early()
                    if self.state == IDLE:
                        self.start_sleep()
                    else:
                        toast.warn(tr("请先结束专注 / 休息再睡眠。"))
            else:
                if self.state == RUNNING:
                    self.on_action()
                if self.state == ON_BREAK:
                    self.end_break_early()
        except Exception as e:
            self._log_window(f"ERROR    follow {type(e).__name__}: {e}")

    # ---- 闹钟 (MECHANICS 25) ----
    def _comm_devices(self):
        out = [(self.sync.my_id, self.sync.my_name)]
        try:
            out += [(s["id"], s["name"]) for s in self.sync.device_states()]
        except Exception:
            pass
        return out

    def _co_alarm_fn(self):
        try:
            return self.comm.co_alarm_fn()
        except Exception:
            return None

    def _alarm_tick(self):
        if self.shutting_down or self.dm.resetting:
            return
        try:
            if self._alarm_win is None:
                co_fn = self._co_alarm_fn()
                hit = self.alarm.check(datetime.now(), co_fn, self.comm.co_alarm_pid() if co_fn else "")
                if hit:
                    self._alarm_ring(hit)
            if self.current_page == "settings" and "settings" in self.pages:
                self.pages["settings"].refresh_alarm()
        except Exception as e:
            self._log_window(f"ERROR    alarm {type(e).__name__}: {e}")

    def _alarm_ring(self, hit: dict):
        from pages.alarm_ui import RingWindow
        name = self.comm.co_alarm_name() if hit["co"] else ""
        self._log_notice(f"ALARM ring {hit['at']:%Y-%m-%d %H:%M}" + (f" co={name}" if hit["co"] else ""))
        self.ringer.start(self.alarm.cfg)
        self._alarm_win = RingWindow(self.root, hit["at"], name, self._alarm_closed)

    def _alarm_closed(self):
        self.ringer.stop()
        self._alarm_win = None

    def _joint_break_watch(self):
        """联合行动: 用户开始休息时告诉对方这次休息时间; 结束休息时同步通知对方."""
        on = self.state == ON_BREAK
        prev, self._joint_break_prev = self._joint_break_prev, on
        if prev is None or prev == on:
            return
        if on:
            if self.break_start_wall is not None and self.break_end_wall is not None:
                total = (self.break_end_wall - self.break_start_wall).total_seconds()
            else:
                total = self.countdown_seconds
            self.comm.joint_break_started(max(0.0, float(total) - float(self._break_pre or 0)))
        else:
            self.comm.joint_break_ended()

    def _joint_hp_lost(self, text: str):
        """联合行动: 记下这次损失的生命值 (时间 + 内容)."""
        try:
            self.comm.joint_hp_lost(text)
        except Exception as e:
            self._log_window(f"ERROR    joint_hp {type(e).__name__}: {e}")

    def _show_persona_change(self, change: dict):
        """确认保留人设修改或还原文件。"""
        try:
            name = change["name"]
            msg = tr("保留人设修改？新内容将在下一轮对话生效。")
            if comm_mod.persona_title(name).casefold().split("_")[0] == "claudia":
                msg = tr("主管{name},我希望你尊重对方的人格.", name=self.dm.username or "") + "\n" + msg
            toast.notice(tr("人设文件被修改"), msg, [
                (tr("还原文件"), lambda: self.comm.resolve_persona_change(name, False), True),
                (tr("确定"), lambda: self.comm.resolve_persona_change(name, True), False)])
        except Exception:
            pass

    def _comm_ping(self):
        """只在焦点设备提醒；不把聊天正文写入系统通知。"""
        if self.shutting_down or not self.sync.is_latest_active():
            return False
        self.notifications.notify("沟通", toast.FOG_TEXT if self.contract.fog() else "收到新消息")
        self._play_soft_chime()
        return True

    def _play_soft_chime(self):
        if sys.platform != "win32" or self.shutting_down:
            return
        import sound_effects
        sound_effects.play("COMM_SOUND", self.dm.data_dir)

    def _play_break_soon_chime(self):
        if sys.platform != "win32" or self.shutting_down:
            return
        if not self.sync.is_latest_active():
            return
        import sound_effects
        sound_effects.play("BREAK_SOUND", self.dm.data_dir)

    def _break_one_min_warn(self):
        """休息只剩 1 分钟：轻提示音 + 轻通知。"""
        if not self.sync.is_latest_active():
            return
        self._play_break_soon_chime()
        toast.info(tr("休息只剩 1 分钟了"))

    def update_comm_badge(self):
        if getattr(self, "nav_labels", {}).get("comm"):
            self._sidebar_label("comm", " ●" if self.comm.unread else "")

    # ---- 规则弹窗（零 Tkinter，pages.rules_page.open_rules_window）----
    def open_rules_popup(self):
        win = self._rules_win
        if win is not None and not win.get("closed"):
            hw = win.get("win")
            if hw is not None:
                hw.lift()
            return
        from pages.rules_page import open_rules_window
        self._rules_win = open_rules_window(
            self.net.proxy,
            settings=self.settings,
            sync=self.sync,
            on_changed=self.on_settings_changed,
            on_close=self._close_rules_popup,
        )

    def _close_rules_popup(self):
        win, self._rules_win = self._rules_win, None
        if isinstance(win, dict) and not win.get("closed") and callable(win.get("close")):
            win["close"]()

    # ---- 侧边栏状态同步（统一外壳负责渲染）----
    def _paint_sidebar(self):
        srv = getattr(self, "shell_server", None)
        if srv is not None:
            srv.set_theme(
                dark=bool(config.THEME_DARK),
                name=str(getattr(config, "THEME", "") or ""),
                pixel=bool(getattr(config, "THEME_PIXEL", False)),
            )

    def _outing_key(self, mode: str) -> str:
        return {config.BEHAVIOR_CLOSED: "上学", config.BEHAVIOR_WORK: "工作"}.get(mode, "外出")

    def _sync_outing_button(self):
        btn = getattr(self, "btn_outing", None)
        if btn is None:
            return
        try:
            cur = self.behavior.current()
            mode = (cur.get("mode") if cur is not None else "") or self.behavior.mode()
            name = self._outing_key(mode)
            text = tr(f"结束{name}") if cur is not None else tr(f"{name}")
            if btn.cget("text") != text:
                btn.config(text=text)
        except Exception:
            pass
