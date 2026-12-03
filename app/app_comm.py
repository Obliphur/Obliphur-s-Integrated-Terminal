"""沟通 (MECHANICS 24): 沟通页状态 / 分享 / 联合行动.

从 app.py 的 BreakTimerApp 拆出来的 mixin: 状态都在 self 上, 这里只放方法.
夹在中间的闹钟 (MECHANICS 25) 和"规则"弹窗还留在 app.py.
"""

import time
from datetime import datetime, timedelta

import comm as comm_mod
import ai_assist
from comm import comm_data
import config
import toast
from config import ON_BREAK, RUNNING
import i18n
from i18n import tr


class CommMixin:
    def _sync_mcp_bridge(self, silent_deploy: bool = False):
        """按 AI_CHAT_TAKEOVER 启停本地 MCP HTTP/SSE Bridge；启动时若已开启接管则后台静默自动部署以同步更新。"""
        bridge = getattr(self, "mcp_bridge", None)
        want = str(getattr(config, "AI_CHAT_TAKEOVER", "") or "") == "antigravity"
        if want:
            if bridge is None:
                from mcp_bridge import OitMcpBridge
                bridge = self.mcp_bridge = OitMcpBridge(
                    self.comm, self.dm.data_dir,
                    call_main=lambda fn: self.sync_runner.call(fn, timeout=10.0),
                    open_native_dialog=self._mcp_native_dialog,
                )
            bridge.start()
            self.comm.mcp_bridge = bridge
            if silent_deploy and not getattr(self, "_mcp_silent_deployed", False):
                self._mcp_silent_deployed = True
                import threading

                def _bg_deploy():
                    try:
                        from mcp_bridge import deploy_antigravity_plugin
                        res = deploy_antigravity_plugin(self.dm.data_dir)
                        if hasattr(self.comm, "log"):
                            self.comm.log(f"MCP silent deploy {'ok' if res.get('ok') else 'FAIL ' + str(res.get('error', ''))}")
                    except Exception as exc:  # noqa: BLE001
                        if hasattr(self.comm, "log"):
                            self.comm.log(f"MCP silent deploy FAIL {type(exc).__name__}: {exc}")

                threading.Thread(target=_bg_deploy, daemon=True, name="oit-mcp-silent-deploy").start()
        else:
            if bridge is not None:
                bridge.stop()
                self.mcp_bridge = None
            self.comm.mcp_bridge = None

    def _mcp_native_dialog(self, kind: str, params: dict = None):
        """由 MCP App 侧栏触发，拉起 OIT 原生弹窗或执行审批横幅回调。"""
        params = params or {}
        page = self.pages.get("comm")
        if page is None:
            return {"ok": False, "error": "comm page not ready"}
        self.root.deiconify()
        self.root.lift()
        if kind == "kb_trace":
            from knowledge import get_knowledge
            from pages.knowledge_page import show_trace
            show_trace(self.root, str(params.get("card_id", "")), get_knowledge(self.dm.data_dir),
                       self.pages["knowledge"].open_card)
            return {"opened": kind}
        actions = {
            "joint": getattr(page, "_joint", None),
            "shift": getattr(page, "_shift", None),
            "review": getattr(page, "_review_performance", None),
            "coread": getattr(page, "_reading", None),
            "ocr": getattr(page, "_ocr", None),
            "pick_image": getattr(page, "_pick_image", None),
            "burst_consent": getattr(page, "_open_burst_consent", None),
        }
        if kind in actions and callable(actions[kind]):
            self.root.after(10, actions[kind])
            return {"opened": kind}
        responders = {
            "respond_coread": getattr(page, "_coread_respond", None),
            "respond_share": getattr(page, "_share_respond", None),
            "respond_joint": getattr(page, "_joint_respond", None),
            "respond_love": getattr(page, "_love_respond", None),
        }
        if kind in responders and callable(responders[kind]):
            responders[kind](bool(params.get("accept")))
            return {"responded": kind, "accept": bool(params.get("accept"))}
        return {"ok": False, "error": f"unsupported dialog: {kind}"}

    def _comm_remote_chat(self, profile, system, messages, **kwargs):
        """把设备代理配置转成一次加密请求；回复仍由当前 Comm 继续处理。"""
        target = str(profile.get("target_device") or "")
        if not target:
            raise ai_assist.AIError("config", "没有选择设备代理目标.")
        allowed = {"timeout", "max_tokens", "temperature", "cache", "think", "web", "tools"}
        body = {"system": str(system or ""), "messages": messages,
                "session_key": str(profile.get("_session_key") or profile.get("config_id") or "default"),
                "kwargs": {k: v for k, v in kwargs.items() if k in allowed and isinstance(v, (str, int, float, bool))}}
        try:
            result = self.sync.request_ai(target, body, read_timeout=max(60.0, float(kwargs.get("timeout") or 240.0) + 30.0))
        except Exception as exc:  # noqa: BLE001
            raise ai_assist.AIError("network", f"设备代理请求失败: {exc}") from exc
        if result.get("error"):
            raise ai_assist.AIError(str(result.get("kind") or "network"), str(result["error"]))
        reply = str(result.get("reply") or "").strip()
        if not reply:
            raise ai_assist.AIError("format", "设备没有返回内容.")
        return reply

    def _comm_ai_request(self, body):
        """设备端处理远程请求时使用本机当前模型配置和订阅会话。"""
        source = str(body.get("source") or "peer")
        system = str(body.get("system") or "")
        messages = body.get("messages") if isinstance(body.get("messages"), list) else []
        if not messages:
            raise ValueError("empty messages")
        kwargs = body.get("kwargs") if isinstance(body.get("kwargs"), dict) else {}
        session_key = str(body.get("session_key") or "default")[:160]

        def prepare():
            profile = self.comm.profile()
            if profile.get("kind") == "device":
                fallback = next((cid for cid in self.comm.ai.order
                                 if self.comm.ai.profile(cid).get("kind") != "device"), "")
                if fallback:
                    profile = self.comm.ai.profile(fallback)
            sessions = self.comm.cfg.setdefault("cli_sessions", {})
            profile["_session_store"] = sessions
            profile["_session_key"] = f"remote:{source}:{session_key}"
            return profile

        profile = self.sync_runner.call(prepare, timeout=8.0)
        reply = ai_assist.chat_messages(profile, system, messages,
                                         timeout=float(kwargs.get("timeout") or 240.0),
                                         max_tokens=int(kwargs.get("max_tokens") or 4096),
                                         temperature=float(kwargs.get("temperature") or 0.2),
                                         cache=bool(kwargs.get("cache")), think=bool(kwargs.get("think")),
                                         web=bool(kwargs.get("web")), tools=bool(kwargs.get("tools")))
        self.sync_runner.call(self.comm.save_chat, timeout=8.0)
        return {"reply": reply}
    def _ensure_coread_bridge(self, service):
        from coread_service import OitChatBridge
        bridge = getattr(self, "coread_bridge", None)
        if bridge is None or not bridge.port:
            bridge = self.coread_bridge = OitChatBridge(self, service.access_key)
            bridge.start()
        service.bridge_port = bridge.port
        return bridge

    def _sync_coread_link(self, service):
        if service is None or service.refresh() != "ready":
            return
        hosts = service.lan_hosts()
        host = hosts[0] if hosts else "127.0.0.1"
        desired = {"url": service.url(host).split("/?", 1)[0], "access_key": service.access_key}
        if self.comm.cfg.get("coread_link") != desired:
            self.comm.set_cfg(coread_link=desired)

    def _open_coread(self, together=True):
        """显示服务启动进度, 就绪后按所选模式打开本机阅读网页."""
        try:
            import webbrowser
            from urllib.parse import quote
            from coread_service import manager
            if together and not self.comm.pid:
                toast.warn(tr("请先选择聊天对象，再开始共读."))
                return
            self.comm.on_coread_open = self._open_coread
            service = getattr(self, "coread_service", None)
            if service is None:
                service = self.coread_service = manager(self.dm.data_dir)
            bridge = self._ensure_coread_bridge(service)
            if service.refresh() == "ready" and getattr(service, "started_bridge_port", 0) != bridge.port:
                service.stop()

            def open_page():
                self._sync_coread_link(service)
                mode = "coread" if together else "solo"
                persona_name = quote(self.comm.share_ai_name()) if together else ""
                name_arg = f"&persona_name={persona_name}" if persona_name else ""
                url = service.url().replace("/?", f"/?reading_mode={mode}&persona_pid={quote(self.comm.pid)}{name_arg}&")
                if not webbrowser.open(url, new=2):
                    raise RuntimeError(tr("无法打开共读网页."))

            if service.refresh() != "ready":
                import tkinter as tk
                from tkinter import ttk
                from pages.widgets import Modal
                from config import COLORS
                dlg = Modal(self.root, tr("阅读"), width=config.scaled(460), height=config.scaled(190))
                status = tk.Label(dlg.body, text=tr("准备 coread 服务…"), bg=COLORS["bg"],
                                  fg=COLORS["text"], font=config.font("body"), wraplength=config.scaled(400))
                status.pack(fill="both", expand=True)
                ttk.Button(dlg.buttons, text=tr("取消"), command=dlg.cancel).pack(side="right")

                poll_job = None

                def poll():
                    nonlocal poll_job
                    poll_job = None
                    state = service.refresh()
                    if state == "ready":
                        dlg.finish(True)
                    elif state in ("error", "stopped"):
                        dlg.finish(False)
                    else:
                        status.configure(text=service.progress or tr("准备 coread 服务…"))
                        poll_job = dlg.after(250, poll)

                try:
                    service.start()
                    poll_job = dlg.after(0, poll)
                    ready = dlg.wait()
                finally:
                    if poll_job is not None:
                        self.root.after_cancel(poll_job)
                    if dlg.winfo_exists():
                        dlg.destroy()
                if ready is None:
                    return
                if not ready:
                    raise RuntimeError(service.error or tr("共读服务启动失败，请查看 OIT 日志."))
            open_page()
        except Exception as exc:
            self._log_window(f"ERROR    coread start {type(exc).__name__}: {exc}")
            toast.warn(tr("启动共读室失败: {error}", error=str(exc)))

    def _coread_manager(self, start=False):
        from coread_service import manager
        service = getattr(self, "coread_service", None)
        if service is None:
            service = self.coread_service = manager(self.dm.data_dir)
        self._ensure_coread_bridge(service)
        if start and service.refresh() != "ready":
            raise RuntimeError(tr("本机共读服务没有运行."))
        return service

    def _coread_books(self):
        return self._coread_manager(start=True).books()

    def _coread_read(self, book_id, page):
        return self._coread_manager(start=True).read_book(book_id, page)

    def _coread_comment(self, book_id, paragraph_idx, content, selected_text=""):
        return self._coread_manager(start=True).add_comment(
            book_id, paragraph_idx, content, selected_text, self.comm.share_ai_name())

    def _coread_memory(self, **kwargs):
        service = self._coread_manager()
        if service.refresh() != "ready":
            service.start()
            deadline = time.monotonic() + 25
            while service.refresh() in ("installing", "starting") and time.monotonic() < deadline:
                time.sleep(.1)
            if service.refresh() != "ready":
                raise RuntimeError(service.error or tr("本机共读服务没有运行."))
        return service.reading_memory(**kwargs)

    def _coread_offer_respond(self, accept):
        why = self.comm.coread_offer_respond(bool(accept))
        if why:
            toast.warn(tr(why))
        page = getattr(self, "pages", {}).get("comm")
        if page is not None:
            page.refresh(force=True)

    def _end_coread_session(self, reason=""):
        """离开阅读页时解除原沟通页的输入锁."""
        self.comm.reading_mode = False
        self.comm.coread_session_id = ""
        self.comm._coread_pending_end = None
        bridge = getattr(self, "coread_bridge", None)
        if bridge is not None:
            bridge.clear_session(reason)
        page = getattr(self, "pages", {}).get("comm")
        if page is not None:
            page.set_reading_mode(False)
        if reason:
            toast.info(tr(reason))

    def _stop_coread(self):
        self._end_coread_session()
        service = getattr(self, "coread_service", None)
        if service is not None:
            service.stop()
        bridge = getattr(self, "coread_bridge", None)
        if bridge is not None:
            bridge.close()
            self.coread_bridge = None

    # ---- 沟通 (MECHANICS 24) ----

    def _comm_state(self) -> str:
        """计时器现在的状态: sleep / focus / break / out / idle. 沟通只在 break / idle 时能用:
        外出期间只要计时器在休息就是 break (能用), 外出而没在休息才是 out (不能用)."""
        if self.sleep_since is not None:
            return "sleep"
        if self.state == RUNNING:
            return "focus"
        if self.state == ON_BREAK:
            return "break"
        if self.behavior.active() is not None:
            return "out"
        return "idle"

    def _comm_break_end(self):
        """用户这次休息结束的时刻 (没在休息 = None): 联合行动结束后对方的休息跟着它."""
        if self.state != ON_BREAK:
            return None
        if self.break_end_wall is not None:
            return self.break_end_wall
        return datetime.now() + timedelta(seconds=max(0, int(self.countdown_seconds)))

    def _comm_blocked(self) -> str:
        """现在不能用沟通的原因 ("" = 可以). 开发者模式下沟通总是开放."""
        if config.dev_mode_enabled():
            return ""
        if self.contract.has("silent"):
            return tr("无言为真生效中, 无法使用沟通")
        st = self._comm_state()
        if st == "focus" and self.comm.is_builtin_assistant_unmodified():
            return ""                              # 特例: 没改过提示词的内置 Assistant, 专注时也能用
        if st in ("focus", "sleep", "out"):
            return tr({"focus": "专注中不能使用沟通", "sleep": "睡眠中不能使用沟通", "out": "外出中不能使用沟通"}[st])
        if st == "idle" and self.comm.idle_over():
            return tr("今天空闲时间里能用沟通的 30 分钟已经用完了 (休息时不限)")
        return ""

    def _comm_ai_blocked(self) -> str:
        """对方现在不能主动发消息的原因 ("" = 可以). 用户专注 / 睡眠时对方仍可以发 (消息先藏起来, 回到休息 / 空闲再通知);
        外出 / 无言为真 / 空闲额度用完时不会尝试发消息. 开发者模式下总是开放."""
        if config.dev_mode_enabled():
            return ""
        if self.contract.has("silent"):
            return tr("无言为真生效中, 无法使用沟通")
        st = self._comm_state()
        if st == "out":
            return tr("外出中不能使用沟通")
        if st == "idle" and self.comm.idle_over():
            return tr("今天空闲时间里能用沟通的 30 分钟已经用完了 (休息时不限)")
        return ""

    def _comm_snapshot(self) -> dict:
        """发给对方的计时器状态; 黑雾中不给 (免得对方把看不到的数字说出来)."""
        if self.contract.fog():
            return {}
        now = datetime.now()
        st = self._comm_state()
        snap = {"state": st, "focus_total_min": self._today_hours_live() * 60.0, "focus_cur_min": 0.0,
                "rest_left_min": 0.0, "break_start": None, "break_total_s": 0}
        if self.state == RUNNING and self.start_wall is not None:
            snap["focus_cur_min"] = self.contract.focus_minutes(self.start_wall, self._focus_wall())
        if self.state == ON_BREAK and self.break_end_wall is not None and self.break_start_wall is not None:
            snap["rest_left_min"] = max(0.0, (self.break_end_wall - now).total_seconds()) / 60.0
            snap["break_start"] = self.break_start_wall
            snap["break_total_s"] = (self.break_end_wall - self.break_start_wall).total_seconds()
        return snap

    SHARE_SEL = {"timer": {"today": ["timer"]}, "log": {"today": ["log"]},
                 "cal": {"cal": ["study", "break", "idle", "sleep"]},
                 "stats": {"stats": ["log", "net", "window", "focus", "contracts"]}}
    SHARE_TAGS = {"timer": "timer", "log": "log", "cal": "calendar", "stats": "stats"}

    def _comm_share(self, page: str) -> tuple:
        """share data: 这一页上 (页面名, 用户的数据, 对方的数据). 黑雾中用户的数据不给; 对方没有日程文件就没有自己的数据."""
        name = comm_mod.SHARE_PAGE_NAMES.get(page, page)
        sel = self.SHARE_SEL.get(page)
        if not sel:
            return name, "", ""
        mine = self._comm_data(sel) or (comm_data.FOG_TEXT if self.contract.fog() else "")
        ai = self.comm.routine_info(self.SHARE_TAGS[page])
        return name, mine, ai

    def _share_sync_ui(self, force: bool = False):
        """share data 的界面: 聊天悬浮窗 (打开着、在设置 / 指令 / 重置 / 沟通以外的页面时显示) 和"AI 的数据"."""
        if not hasattr(self, "share_dock"):          # 界面还没建好
            return
        c = self.comm
        page = c.share_page()
        show = c.share_on() and bool(page)
        has_ai = show and page in comm_mod.SHARE_DATA_PAGES and bool(self.comm._rt)
        if show:
            if self.share_dock.winfo_manager() != "grid":
                self.share_dock.grid(row=1, column=0, sticky="ew")
            self.share_dock.refresh(has_ai)
        elif self.share_dock.winfo_manager() == "grid":
            self.share_dock.grid_remove()
        want_ai = has_ai and c.share_view() == "ai"
        if want_ai:
            now = time.monotonic()
            if force or now - self._share_ai_at >= 5:
                self._share_ai_at = now
                try:
                    self.ai_data_view.render(c.share_ai_view(page), c.share_ai_name())
                except Exception as e:      # noqa: BLE001
                    self._log_window(f"ERROR    share view {type(e).__name__}: {e}")
            if self.ai_data_view.winfo_manager() != "grid":
                self.ai_data_view.grid(row=0, column=0, sticky="nsew")
            self.ai_data_view.lift()
        elif self.ai_data_view.winfo_manager() == "grid":
            self.ai_data_view.grid_remove()

    def _comm_data(self, sel: dict) -> str:
        """share data 里用户的数据: 今天的整点记录 / 计时器, 日历, 统计 (黑雾中什么也不给)."""
        if self.contract.fog():
            return ""
        return comm_data.build(sel, self.dm, self.net, self.contract, focus_live=self._focus_live(),
                               cal_live=self._calendar_live(),
                               today_log=lambda: self._comm_real("log"), today_timer=lambda: self._comm_real("timer"))

    def _comm_user_day(self, day) -> tuple:
        """某一天 (date) 用户的 (专注秒, 空闲秒); 只有最近 7 天有计时记录 (dm.day_kinds), 更早的由沟通模块自己存的账补."""
        now = datetime.now()
        k = self.dm.day_kinds(datetime.combine(day, datetime.min.time()), self._calendar_live() if day == now.date() else None, now, False)
        return k["study"], k["idle"]

    def _comm_objective_facts(self, now: datetime) -> dict:
        from data_manager.data_common import _merge_spans, _subtract

        first_day = now.date() - timedelta(days=29)
        records = list(self.dm.focus_sessions)
        for ledger in self.dm.peer_ledgers() or []:
            records.extend(r for r in ledger.get("focus", []) if isinstance(r, dict))
        parsed = []
        for row in records:
            try:
                start = datetime.strptime(row["s"], self.dm._TS)
                end = datetime.strptime(row["e"], self.dm._TS)
            except (KeyError, TypeError, ValueError):
                continue
            if end > start:
                parsed.append((row, start, end))

        sleep_spans = [(start, end) for row, start, end in parsed if row.get("k") == "sleep"]
        live = self._calendar_live()
        if live and live[0] == "sleep" and live[1] < now:
            sleep_spans.append((live[1], now))
        sleep_spans = _merge_spans(sleep_spans)
        daily_sleep = []
        for offset in range(30):
            day_start = datetime.combine(first_day + timedelta(days=offset), datetime.min.time())
            day_end = min(day_start + timedelta(days=1), now)
            spans = [(max(a, day_start), min(b, day_end)) for a, b in sleep_spans
                     if a < day_end and b > day_start]
            seconds = sum(max(0.0, (b - a).total_seconds()) for a, b in spans)
            daily_sleep.append(seconds / 3600.0 if seconds > 0 else None)
        complete = all(value is not None for value in daily_sleep)
        if not complete:
            return {"sleep_range": None, "short_focus": None, "idle_days": None}
        sleep_range = max(daily_sleep) - min(daily_sleep) if complete else None

        idle_by_focus = {}
        studies = {}
        for row, start, end in parsed:
            if row.get("k") == "study" and end <= now:
                studies[start] = max(studies.get(start, end), end)
            elif row.get("k") == "idle" and not row.get("p"):
                idle_by_focus.setdefault(str(row.get("f") or ""), []).append((start, end))
        short_focus = None
        if complete:
            short_focus = 0
            for start, end in studies.items():
                if end.date() < first_day:
                    continue
                pieces = _subtract(start, end, idle_by_focus.get(start.strftime(self.dm._TS), []))
                effective = sum((b - a).total_seconds() for a, b in pieces)
                if 0 < effective < 40 * 60:
                    short_focus += 1

        idle_days = None
        if complete:
            idle_days = 0
            default_auto = i18n.auto_names_in(self.dm.auto_text)
            for offset in range(30):
                day = first_day + timedelta(days=offset)
                day_start = datetime.combine(day, datetime.min.time())
                day_end = min(day_start + timedelta(days=1), now)
                if day_end <= day_start:
                    continue
                active = [(a, b) for _kind, a, b in self.dm.day_intervals(
                    day_start, live if day == now.date() else None, now)]
                date_key = f"{day:%Y-%m-%d}"
                day_halves = self.dm.hour_halves.get(date_key, {})
                day_hours = self.dm.hour_days.get(date_key, {})
                for hour in range(24):
                    halves = day_halves.get(str(hour))
                    if isinstance(halves, list) and len(halves) == 2:
                        slots = [(halves[i], i * 30, (i + 1) * 30) for i in range(2)]
                    else:
                        text = str(day_hours.get(str(hour)) or "")
                        slots = [(text, 0, 60)]
                    for text, start_minute, end_minute in slots:
                        if not text or i18n.auto_names_in(text) == default_auto:
                            continue
                        start = day_start + timedelta(hours=hour, minutes=start_minute)
                        end = min(day_start + timedelta(hours=hour, minutes=end_minute), day_end)
                        if end > start:
                            active.append((start, end))
                cursor = day_start
                has_long_gap = False
                for start, end in _merge_spans(active):
                    start, end = max(start, day_start), min(end, day_end)
                    if start > cursor and (start - cursor).total_seconds() >= 4 * 3600:
                        has_long_gap = True
                        break
                    cursor = max(cursor, end)
                if not has_long_gap and (day_end - cursor).total_seconds() >= 4 * 3600:
                    has_long_gap = True
                idle_days += int(has_long_gap)

        return {"sleep_range": sleep_range, "short_focus": short_focus, "idle_days": idle_days}

    def _comm_info(self, tag: str) -> str:
        """对方查询的模块 ([模块名]): 只给一个参考模板 (格式和占位符, 24.2.1), 具体内容由对方按人设自己填写; 没有用户的真实数据, 黑雾中也能给."""
        rows = None
        if tag == "settings":
            from settings_manager import SETTINGS_PAGES, page_specs
            rows = []
            for page, title in SETTINGS_PAGES:
                if page == "comm":
                    continue
                choices, nums = page_specs(page)
                rows += [(tr(title), tr(spec.get("short") or spec["label"])) for spec in choices + nums]
        return comm_data.template(tag, rows)

    def _comm_real(self, tag: str) -> str:
        """今天的整点记录 / 计时器的真实文字 (share data 用): 黑雾中不给."""
        if self.contract.fog():
            return comm_data.FOG_TEXT
        if tag == "timer":
            now = datetime.now()
            try:
                intervals = self.dm.day_intervals(now, self._calendar_live(), now)
            except Exception:       # noqa: BLE001
                intervals = []
            return comm_data.timer_text(self._comm_snapshot(), intervals, now)
        if tag == "log":
            today = datetime.now().strftime("%Y-%m-%d")
            lines = [f"{h:02d}:00 {self.dm.get_hour_text(today, h)}" for h in range(24) if self.dm.get_hour_text(today, h)]
            return comm_data.hour_text(lines, self.dm.hour_enabled)
        return ""

    def _comm_leader(self) -> bool:
        """本机是不是聊天的主端: 最晚的一条消息是本机写的 (MECHANICS 24.6). 主端不在线 / 还没有消息时, 看谁最后有人操作."""
        # 自由学习的外出由另一台设备持有时, 家里的设备不能替用户调用 API.
        # 外出记录会先同步过来; 由外出设备回来后再恢复主端竞争.
        outing = self.behavior.away()
        if outing is not None and str(outing.get("owner") or "") != str(self.sync.my_id or ""):
            return False
        if not self.sync.peers():
            return True
        mid = self.comm.last_author()
        if not mid:
            return self.sync.is_latest_active()
        if mid == (self.sync.my_id or "")[:4]:
            return True
        for s in self.sync.device_states():
            if str(s["id"]).startswith(mid) and s.get("online"):
                return False
        return self.sync.is_latest_active()

    def _comm_tick(self):
        if self.dm.resetting:
            return
        try:
            bridge = getattr(self, "coread_bridge", None)
            if bridge is not None:
                bridge.pump()
                bridge.watchdog()
            service = getattr(self, "coread_service", None)
            if service is not None and service.state == "ready":
                self._sync_coread_link(service)
            self._joint_break_watch()
            self.comm.tick()
            for text in self.comm.take_focus_notices():
                toast.info(tr(text))
            self._joint_invite_watch()
            if self._sf_win is not None and (not self.comm.sf_live() or not self.sync.is_latest_active()):
                self._sf_close()
            change = self.comm.check_persona_changes()
            if change:
                self._show_persona_change(change)
            if self.current_page == "comm" and "comm" in self.pages:
                self.pages["comm"].refresh()
            self._share_sync_ui()
        except Exception as e:
            self._log_window(f"ERROR    comm {type(e).__name__}: {e}")

    # ---- 联合行动 (MECHANICS 24.9): 沟通页 🤝 → 合约页选词条 → 点"确定选择" → 回到沟通页输入开始时间 → 随下一条消息发给对方 ----
    def _joint_pick_start(self):
        """沟通页的 🤝: 界面移到合约页, 让用户选词条 (开始行动的按钮换成"确定选择")."""
        why = self.comm.joint_block() or self.comm.problem()
        if not why and self.contract.active:
            why = "合约进行中, 不能发起联合行动"
        if not why and self.contract.fog():
            why = "黑雾中无法发送"
        if why:
            toast.warn(tr(why))
            return
        self._joint_pick = True
        self.pages["contract"].set_joint_pick(True)
        self.show_page("contract")
        toast.info(tr("联合行动: 选好词条后, 点右下角的「确定选择」."))

    def _joint_pick_cancel(self):
        self._joint_pick = False
        if "contract" in self.pages:
            self.pages["contract"].set_joint_pick(False)

    def _joint_pick_done(self, terms):
        """合约页点了"确定选择": 回到沟通页, 让用户输入开始时间."""
        self._joint_pick_cancel()
        self.show_page("comm")
        self.pages["comm"].ask_joint_time(list(terms))

    # ---- 对方 (AI) 发起的联合行动 (MECHANICS 24.9.3): 邀请到了 → 界面跳到合约页, 词条换成对方选的, 右下角是 拒绝 / 接受 ----
    def _joint_invite_info(self) -> dict:
        """合约页用: 有没有等用户回复的邀请 ({} = 没有), 以及右下角上方的说明."""
        j = self.comm.joint_invite()
        if not j:
            return {}
        try:
            a, b = datetime.fromisoformat(j["start"]), datetime.fromisoformat(j["end"])
            span = f"{a:%H:%M} - {b:%H:%M}" if a.date() == datetime.now().date() else f"{a:%m-%d %H:%M} - {b:%H:%M}"
        except (KeyError, TypeError, ValueError):
            span = ""
        return {"id": str(j.get("id") or ""),
                "hint": tr("🤝  {name} 邀请你一起行动 {span}", name=self.comm.joint_partner(), span=span).strip()}

    def _joint_invite_watch(self):
        """每秒看一次: 对方发起了联合行动 → 跳到合约页, 词条换成对方选的 (用户原来选的先记着). 拒绝 / 错过 / 聊天被清空以后换回原来的,
        接受了就留着 (到约定的开始时间在这里点开始行动). 邀请到的时候在合约中 / 指令页 / 沟通不能用 (专注 / 睡眠 / 外出): 先不跳, 能跳了再跳."""
        inv = self.comm.joint_invite()
        iid = str(inv.get("id") or "") if inv else ""
        if iid and iid != self._inv_id:
            if not self.sync.is_latest_active():
                return
            if self.shutting_down or self.contract.active or getattr(self, "current_page", "") == "prescript" or self._comm_blocked():
                return
            terms = list(inv.get("terms") or [])
            if not self._inv_id:
                self._inv_prev = [] if list(self.contract.draft) == terms else list(self.contract.draft)
            self._inv_id = iid
            self._joint_pick_cancel()                      # 正在为自己发起的联合行动选词条: 取消
            self.contract.set_draft(terms)
            self._paint_sidebar()
            self.show_page("contract")
            toast.notice(tr("🤝  联合行动"), tr("{name} 邀请你一起行动: 词条已换成对方所选的, 在右下角选择「拒绝」或「接受」.",
                                                name=self.comm.joint_partner()))
        elif not iid and self._inv_id:
            self._inv_id = ""
            prev, self._inv_prev = self._inv_prev, []
            if self.comm.joint_state() != "yes" and not self.contract.active:      # 拒绝 / 错过 / 作废: 换回原来选的词条
                self.contract.set_draft(prev)
            self._paint_sidebar()
            self._refresh_if_visible("contract")

    def _joint_invite_respond(self, accept: bool):
        """合约页右下角点了 拒绝 / 接受."""
        why = self.comm.joint_respond(accept)
        if why:
            toast.warn(tr(why))
        else:
            toast.info(tr("已接受联合行动: 到约定的开始时间, 在这里点「开始行动」.") if accept else tr("已拒绝联合行动."))
        self._joint_invite_watch()

    def _joint_due(self, joint: dict):
        """联合行动约定的开始时间到了 (对方已经接受): 把约定的词条放进合约页, 提示用户开始行动."""
        if not self.sync.is_latest_active():
            return
        try:
            if not self.contract.active:
                self.contract.set_draft(joint.get("terms") or [])
                self._paint_sidebar()
                contract_page = self.pages.get("contract")
                if contract_page is not None:
                    contract_page.refresh()
            toast.notice(tr("🤝  联合行动"), tr("约定的开始时间到了: 在合约页点「开始行动」(词条已经选好), {name} 会和你同步专注 / 休息.", name=self.comm.joint_partner() or "AI"))
        except Exception as e:      # noqa: BLE001
            self._log_window(f"ERROR    joint_due {type(e).__name__}: {e}")

    def _open_comm_settings(self):
        self.show_page("settings")
        if "settings" in self.pages:
            self.pages["settings"].show_tab("comm")

    def _open_rules_assistant(self):
        """从规则页切到 Assistant，并预填模型配置请求。"""
        self._close_rules_popup()
        self.comm.set_cfg(persona="Assistant.txt")
        self.show_page("comm")
        page = self.pages.get("comm")
        if page is not None:
            page.entry.delete("1.0", "end")
            page.entry.insert("1.0", tr("请帮我配置规则页 AI 建议使用的模型。"))
            page.entry.focus_set()
