"""联网页 (MECHANICS 2) 与断网的辅助检查: 额度 / 申请 / 快速访问 / 借贷 / 篡改检测.

从 app.py 的 BreakTimerApp 拆出来的 mixin: 状态都在 self 上, 这里只放方法.
真正的断网判定在 netproxy/rules.py 的 decide(), 本文件只负责界面与每秒的 _net_tick.
"""

import os
import threading
import time
from datetime import datetime

import config
import continuity
import devsync
import linkd
import securefile
import srcguard
import toast
from config import COLORS, ON_BREAK, fmt_hm
from i18n import tr
from pages.net_model import NetModel, net_mode, net_snapshot
from .app_base import cfg, hide_pack, show_pack


class NetMixin:
    def _build_net_page(self, _page):
        return None

    def on_net_request(self):
        ok, minutes, reason = self._read_net_form()
        if not ok:
            return
        rate = 1.0
        if self.state == ON_BREAK and minutes * 60 <= self.countdown_seconds:
            # 休息中, 且申请时长不超过剩余休息时间 → 冷静期 ×BREAK_COOLDOWN_RATE
            rate = config.BREAK_COOLDOWN_RATE
        # 合约的侵蚀: 冷静期 ×2 / ×3
        ok, msg = self.net.request(minutes, reason, cooldown_rate=rate, cooldown_mult=self.contract.cooldown_factor())
        if not ok:
            toast.warn(tr(msg))
            return
        self.var_reason.set("")
        self.refresh_net(force=True)

    def on_net_quick(self):
        ok, minutes, reason = self._read_net_form()
        if not ok:
            return
        ok2, msg2 = self.net.can_quick(minutes)
        if not ok2:
            toast.warn(tr(msg2))
            return
        if not toast.ask(
            tr("快速访问跳过冷静期立刻联网,额度按 ×{a:g} 消耗.").format(
                a=config.QUICK_MULTIPLIER, m=minutes,
                cost=fmt_hm(minutes * 60 * config.QUICK_MULTIPLIER)),
            title=tr("快速访问"), danger=True
        ):
            return
        ok, msg = self.net.request(minutes, reason, quick=True)
        if not ok:
            toast.warn(tr(msg))
            return
        self.var_reason.set("")
        self.refresh_net(force=True)
        self._contract_quick()

    def on_net_loan(self):
        ok, minutes, reason = self._read_net_form()
        if not ok:
            return
        ok2, msg2 = self.net.can_borrow(minutes)
        if not ok2:
            toast.warn(tr(msg2))
            return
        if not toast.ask(
            tr("紧急借贷不会联网,只会给今天加额度;明天扣 {b:g} 倍.").format(
                b=config.LOAN_RATE, add=fmt_hm(minutes * 60),
                cost=fmt_hm(minutes * 60 * config.LOAN_RATE)),
            title=tr("紧急借贷"), danger=True
        ):
            return
        before = self.net.tomorrow_used_all
        ok, msg = self.net.borrow(minutes, reason)
        if not ok:
            toast.warn(tr(msg))
            return
        self.var_reason.set("")
        toast.success(tr("今天额度 +{add}.").format(add=fmt_hm(minutes * 60)))
        self.refresh_net(force=True)
        self._check_heavy_loan(before)

    def _check_heavy_loan(self, before: float):
        """借贷借掉明天额度的 LOAN_WARN_SHARE (默认一半) 以上: 提醒增加休息时间,
        并让下一次修改「每日联网额度」立即生效. 每天只在刚越过这条线时触发一次."""
        limit = self.net.tomorrow_limit
        if limit <= 0:
            return
        line = limit * float(config.LOAN_WARN_SHARE)
        after = self.net.tomorrow_used_all
        if not (before < line <= after):
            return
        granted = self.settings.grant_free_change("DAILY_LIMIT")
        if granted:
            self._log_notice("DAILY_LIMIT next change free — loan took "
                             f"{after / limit:.0%} of tomorrow's quota")
            self.update_settings_badge()
            if "settings" in self.pages:
                self.pages["settings"].refresh()
        msg = tr("明天的联网额度已经借掉了 {pct} ({used} / {limit}).").format(
            pct=f"{after / limit:.0%}", used=fmt_hm(after), limit=fmt_hm(limit))
        msg += "\n\n" + tr("也许是休息不够,可以调高「休息时间倍率」.")
        msg += "\n\n" + tr("下一次修改「每日联网额度」免等待.")
        toast.notice(tr("💳  借得有点多了"), msg, [
            (tr("去设置"), self._open_detail_settings, True), (tr("知道了"), None, False)])

    def _open_detail_settings(self):
        self.show_page("settings")
        try:
            self.pages["settings"].show_tab("timer")
        except Exception:
            pass

    def _read_net_form(self):
        try:
            minutes = int(self.var_min.get())
        except ValueError:
            toast.warn(tr("分钟数必须是整数."))
            return False, 0, ""
        reason = self.var_reason.get().strip()
        if not reason:
            toast.warn(tr("请写一个申请理由."))
            return False, 0, ""
        return True, minutes, reason

    def on_net_ctrl(self):
        if self.net.mode == "pending":
            if not toast.ask(tr("确定取消本次联网申请的冷静期吗？"),
                             title=tr("取消申请"), ok_text=tr("取消申请"), danger=True):
                return
            if self.net.mode == "pending":
                self.net.cancel()
        elif self.net.mode == "online":
            if not toast.ask(tr("确定现在提前断开网络吗？"),
                             title=tr("提前断网"), ok_text=tr("立即断网"), danger=True):
                return
            if self.net.mode == "online":
                self.net.end_early()
        self.refresh_net(force=True)

    def on_net_upgrade(self):
        p = self.net.pending or {}
        minutes = p.get("minutes", 0)
        ok2, msg2 = self.net.can_quick(minutes)
        if not ok2:
            toast.warn(tr(msg2))
            return
        if not toast.ask(
            tr("立刻结束冷静期并联网?额度按 ×{a:g} 消耗.").format(
                m=minutes, cost=fmt_hm(minutes * 60 * config.QUICK_MULTIPLIER), a=config.QUICK_MULTIPLIER),
            title=tr("快速访问"), danger=True
        ):
            return
        ok, msg = self.net.convert_to_quick()
        if not ok:
            toast.warn(tr(msg))
            return
        self.refresh_net(force=True)
        self._contract_quick()

    def _net_bar_set(self, n):
        mx, val = max(1.0, n.today_total), float(n.quota_used)
        try:
            if float(self.net_bar["maximum"]) != mx:
                self.net_bar["maximum"] = mx
            if abs(float(self.net_bar["value"]) - val) >= 0.5:
                self.net_bar["value"] = val
        except Exception:
            self.net_bar["maximum"] = mx
            self.net_bar["value"] = val

    def refresh_net(self, force: bool = False):
        mode = net_mode(self.net)
        ctrl = getattr(self, "net_ctrl", None)
        # 主题重建会重置页面注册表，不能刷新上一次布局遗留的模型或控件。
        if ctrl is None or self.pages.get("net") is None:
            self._net_view = mode
            return
        if isinstance(ctrl, NetModel):
            ctrl.refresh()
            return

        data = net_snapshot(self, mode)
        view_changed = mode != self._net_view or force
        if view_changed:
            self._net_view = mode
            # 只在需要时才收起 / 显示 (重复 pack 会触发整页重新布局)
            if mode == "offline":
                hide_pack(self.net_ctrl)
                show_pack(self.net_form, anchor="w", fill="x")
            else:
                hide_pack(self.net_form)
                show_pack(self.net_ctrl, anchor="w")
                cfg(self.btn_net_ctrl, text=data["ctrl"])
                if mode == "pending":
                    show_pack(self.btn_net_upgrade, side="left", padx=(8, 0))
                else:
                    hide_pack(self.btn_net_upgrade)

        if mode == "offline":
            cfg(self.btn_net_quick, text=data["quick"])
            for key, button in (("request", self.btn_net_req), ("quick", self.btn_net_quick),
                                ("loan", self.btn_net_loan)):
                button.state(["!disabled" if data["enabled"][key] else "disabled"])
        elif mode == "pending":
            cfg(self.btn_net_upgrade, text=data["upgrade"])
        color = COLORS[{"offline": "text_dim", "pending": "warn", "online": "success"}[mode]]
        if self.net_dot_canvas.itemcget(self.net_dot_id, "fill") != color:
            self.net_dot_canvas.itemconfig(self.net_dot_id, fill=color)
        cfg(self.net_lbl_status, text=data["status"])
        cfg(self.net_lbl_time, text=data["clock"])
        cfg(self.net_lbl_sub, text=data["sub"])
        self._net_bar_set(self.net)
        cfg(self.net_lbl_quota, text=data["quota"])
        cfg(self.net_lbl_debt, text=data["debt"])

    def _safe_minutes(self):
        try:
            return int(self.var_min.get())
        except (TypeError, ValueError):
            return 0

    def _preset_rule_keys(self):
        """过滤名单模式的切换在排队时: 新模式里(当前模式没有的)那些名单的 key —— 可以提前设置, 改动立即保存 (MECHANICS 4.4)."""
        try:
            from netproxy.rules import keys_for_mode, WHITE_UPS, MODE_WHITELIST
            st = self.settings.staged("FILTER_MODE")
            if not st:
                return frozenset()
            new = st["value"]
            keys = set(keys_for_mode(new)) - set(keys_for_mode(getattr(config, "FILTER_MODE", "blacklist")))
            if new == MODE_WHITELIST and keys:
                keys.add(WHITE_UPS)
            return frozenset(keys)
        except Exception:
            return frozenset()

    def _check_source(self):
        """后台线程: 程序文件和清单对不上 (不是更新) → 回到界面线程处理."""
        if self.shutting_down or self._cont_broken or not srcguard.enabled():
            return
        try:
            bad = srcguard.running_check()
        except Exception as e:
            self._log_window(f"ERROR    srcguard {type(e).__name__}: {e}")
            return
        if bad:
            try:
                self.root.after(0, lambda: self._source_modified(bad))
            except Exception:
                pass

    def _source_modified(self, bad):
        """源码被非更新地改动: 和数据被改过一样, 在锚点里标记 pending, 马上重启, 下一次启动清数据 (启动时 srcguard.verify 也会发现)."""
        if self._cont_broken or self.shutting_down or self.dm.resetting or continuity.current is None:
            return
        self._cont_broken = True
        why = "source modified: " + ", ".join(bad[:8])
        self._log_notice("SOURCE " + why)
        continuity.current.mark_pending(why)
        self._restart_for_update()

    def _check_clock(self):
        """系统时间被改 (MECHANICS 9.6): 第一次发现弹窗警告, 10 分钟内改回来就解除; 没改回来 / 又改了一次就清数据"""
        if self.clock is None or self._cont_broken or self.shutting_down or self.dm.resetting:
            return
        try:
            ev = self.clock.tick()
        except Exception as e:
            self._log_window(f"ERROR    clockguard {type(e).__name__}: {e}")
            return
        if ev == "warn":
            self._log_notice("CLOCK modified: warned")
            who = continuity.current.username() if continuity.current is not None else ""
            toast.notice(tr("⚠  系统时间"), tr("{name},这没有意义.请在10min内改回系统时间,否则下次启动会提示数据连续性异常.", name=who),
                         [(tr("知道了"), None, True)])
        elif ev == "restored":
            self._log_notice("CLOCK restored")
            toast.success(tr("系统时间已改回来."))
        elif ev == "wipe" and continuity.current is not None:
            # 在锚点里标记 pending 并重启, 下次启动由连续性检查提示
            self._cont_broken = True
            self._log_notice("CLOCK modified: continuity warning")
            continuity.current.mark_pending("system clock modified")
            self._restart_for_update()

    def _net_tick(self):
        """每秒驱动联网与后台检查; 单次异常不能让后续 tick 永久停止."""
        if self.shutting_down:
            return
        try:
            self._net_tick_body()
        except Exception as e:
            self._log_window(f"ERROR    net tick {type(e).__name__}: {e}")
        finally:
            if not self.shutting_down:
                try:
                    self.net_job = self.root.after(1000, self._net_tick)
                except Exception:
                    pass

    def _net_tick_body(self):
        if self.shutting_down:
            return
        if hasattr(self, "dm") and datetime.now().strftime("%Y-%m-%d") != self.dm.today_date:
            self._on_midnight()
        now = time.monotonic()
        dt = now - self._net_last
        self._net_last = now
        event = self.net.tick(dt)
        if self.current_page == "net" or event:
            self.refresh_net()
        self._sync_break_lock()
        self.net.proxy.rules.promote_due()
        minecraft = getattr(self, 'minecraft', None)
        if minecraft and getattr(minecraft, 'resume_op', None):
            try:
                minecraft.network_tick()
            except Exception:
                self._log_window('Minecraft 网络恢复失败')
        rules_visible = self.current_page == "rules"
        rules_win = getattr(self, "_rules_win", None)
        if rules_win is not None:
            try:
                rules_visible = rules_visible or bool(rules_win.winfo_exists() and rules_win.winfo_ismapped())
            except Exception:
                pass
        if rules_visible and "rules" in self.pages:
            self.pages["rules"].refresh()
        self._comm_tick()
        self._alarm_tick()
        if self.current_page == "settings" and "settings" in self.pages:
            self.pages["settings"].refresh_sync()
        if event == "started" and self._update_retry and getattr(config, "UPDATE_CHECK", 1):
            self._update_retry = False
            self.check_update(auto=True)
        self._beat_power()
        self._check_desktop()
        if time.monotonic() - self._battery_at >= 20:   # 本机电量: 发给其他设备 (MECHANICS 15.4)
            self._battery_at = time.monotonic()
            self.battery = devsync.battery_percent()
        if securefile.tampered and not self._cont_broken and continuity.current is not None and not self.shutting_down and not self.dm.resetting:
            # 数据文件被改过 / 删了 / 倒回去了 (securefile.py, MECHANICS 9.4): 在锚点里标记 pending, 下次启动提示
            self._cont_broken = True
            self._log_notice("SECURE tampered " + ", ".join(f"{n}:{w}" for n, w in securefile.tampered[:8]))
            continuity.current.mark_pending("tampered: " + ", ".join(f"{n}:{w}" for n, w in securefile.tampered[:8]))
            self._restart_for_update()
        self._check_clock()
        if time.monotonic() - self._src_at >= 300:
            self._src_at = time.monotonic()
            threading.Thread(target=self._check_source, daemon=True).start()
        if time.monotonic() - self._purge_at >= 3600:
            self._purge_at = time.monotonic()
            threading.Thread(target=self._purge_recordings, daemon=True).start()
        if time.monotonic() - self._cont_at >= continuity.TICK:
            self._cont_at = time.monotonic()             # 数据的连续性: 序号推进一次 (MECHANICS 9.3)
            if continuity.current is not None:
                threading.Thread(target=continuity.current.tick, daemon=True).start()
        if time.monotonic() - self._link_at >= 15:
            self._link_at = time.monotonic()             # 联动程序 (15.8) 在不在: 15 秒看一次 (它也看着本机的 OIT, 互相拉起来)
            threading.Thread(target=self._check_link, daemon=True).start()
        if time.monotonic() - self._autostart_at >= 300 and self.autostart_state != "unknown":
            self._autostart_at = time.monotonic()        # 开机自启动的任务有没有被禁用 / 删掉 (有就重建): 5 分钟看一次
            threading.Thread(target=self._check_autostart, daemon=True).start()
        try:
            self._check_adapter_overlap()
            self._check_away_priority()
            self._check_contract_conflicts()
        except Exception as e:
            self._log_window(f"ERROR    adapter overlap {type(e).__name__}: {e}")
        self.sync.track_offline()               # 每秒: 同步失败的设备马上算离线 (MECHANICS 8.4)
        try:
            # 设备离线了: 马上请它重新启动 OIT (15.3); 外出期间的设备不算离线
            outing = self.behavior.current()
            self.sync.check_restart(hold=outing is not None)
            # 联动程序 (15.8) 在 OIT 关掉后替本机收启动请求: 外出的计划结束之前别启动 (外出期间的设备不算离线)
            linkd.write_hold(self.dm.data_dir, int(outing["end"].timestamp() * 1000) if outing is not None else 0)
        except Exception as e:
            self._log_window(f"ERROR    restart request {type(e).__name__}: {e}")
        if time.monotonic() - self._outbox_at >= 30:   # 没发出去的录像片段: 每 30 秒再试一次 (18.8)
            self._outbox_at = time.monotonic()
            if os.path.exists(self._outbox_path()):
                self._flush_outbox()
        try:
            self._check_contract()
        except Exception as e:
            self._log_window(f"ERROR    contract {type(e).__name__}: {e}")
        if self.current_page == "timer":
            self._sync_bonus_button()           # 计时页可见时更新每周领取按钮
        if self.current_page == "timer" and hasattr(self, "lbl_peers"):
            text, off = self._peer_line()
            cfg(self.lbl_peers, text=text, fg=COLORS["warn"] if off else COLORS["text_dim"])
        if event:
            self._refresh_if_visible("stats")
        if event == "started":
            self._net_expire_warned = ""
            toast.success(tr("网络已开启."))
        elif event == "ended":
            self._net_expire_warned = ""
            toast.warn(tr("时间到,网络已断开."))
        elif self.net.mode != "online":
            self._net_expire_warned = ""
        if self.net.mode == "online" and not self.net.dev_mode:
            left = float(getattr(self.net, "grant_left", 0.0) or 0.0)
            lid = str(getattr(self.net, "live_id", "") or "online")
            if 0 < left <= 60 and getattr(self, "_net_expire_warned", "") != lid:
                self._net_expire_warned = lid
                toast.warn(tr("联网将在 1 分钟内到期断开，请注意保存进度。"))
