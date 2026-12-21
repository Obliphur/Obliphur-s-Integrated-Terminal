"""
设备同步 (MECHANICS.md 第 15 节): 本机信息, 寻找 / 按地址连接, 绑定, 已绑定的设备.
显示在 设置 → 基本设置 (第一页).
"""

import tkinter as tk
from datetime import datetime
from tkinter import ttk

import config
import devsync
import toast
from config import COLORS
from i18n import tr
from .widgets import cfg, show_pack, hide_pack


def sync_error_text(err) -> str:
    """同步 / 绑定出错的原因, 换成看得懂的话."""
    e = str(err or "")
    low = e.lower()
    known = {"not-proxy": "本机不是 Proxy 断网方式", "peer-not-proxy": "对方不是 Proxy 断网方式",
             "unpaired": "对方已经解除了绑定 (或重置过), 在这里解除绑定后重新绑定",
             "clock": "两台设备的系统时间相差太大，请校准时间后重试",
             "bad mac": "同步校验失败，请确认绑定状态或重新绑定",
             "replay": "检测到重复或过期的同步请求，请重试",
             "main thread busy": "对方主线程繁忙，请稍后重试",
             "bad proof": "配对或身份校验失败，请重新绑定"}
    if e in known:
        return tr(known[e])
    if "clock" in low:
        return tr(known["clock"])
    if "bad mac" in low:
        return tr(known["bad mac"])
    if "replay" in low:
        return tr(known["replay"])
    if "main thread busy" in low:
        return tr(known["main thread busy"])
    if "bad proof" in low:
        return tr(known["bad proof"])
    if "timed out" in low or "timeout" in low:
        return tr("对方没有响应: 对方的 OIT 可能没在运行, 或者熄屏后被系统暂停了 (手机上打开 OIT 再试)")
    if "refused" in low or "10061" in low:
        return tr("对方没有在等连接: OIT 没在运行, 或者端口不对")
    return e



def sync_state_text(err, last_ok=0) -> str:
    """一台绑定的设备的同步状态 (列表里每台一行): 直接写状态, 不写成一句话. 出错的原因见 devsync.HARD_ERRORS / refused."""
    e = str(err or "")
    low = e.lower()
    known = {"not-proxy": "本机非 Proxy", "peer-not-proxy": "对方非 Proxy", "unpaired": "已被解除绑定",
             "wipe-pending": "等待清空", "away": "对方在别的桌面",
             "clock": "时间偏差过大", "bad mac": "校验失败", "replay": "请求重复/过期",
             "main thread busy": "对方繁忙", "bad proof": "校验失败"}
    if not e:
        state = tr("正常") if last_ok else tr("未同步")
    elif e in known:
        state = tr(known[e])
    elif "clock" in low:
        state = tr("时间偏差过大")
    elif "bad mac" in low:
        state = tr("校验失败")
    elif "replay" in low:
        state = tr("请求重复/过期")
    elif "main thread busy" in low:
        state = tr("对方繁忙")
    elif "bad proof" in low:
        state = tr("校验失败")
    elif "refused" in low or "10061" in low or "积极拒绝" in e:
        state = tr("拒绝连接")
    elif "timed out" in low or "timeout" in low:
        state = tr("超时")
    else:
        state = tr("出错: {e}", e=e[:40])
    out = tr("同步状态: {s}", s=state)
    if last_ok:
        out += "  ·  " + tr("上次成功 {t}", t=datetime.fromtimestamp(last_ok / 1000).strftime("%H:%M:%S"))
    return out


class SyncPanel(tk.Frame):

    def __init__(self, master, sync, bg=None):
        super().__init__(master, bg=bg or COLORS["bg"])
        self.sync = sync
        self._found_ids = []
        self._peer_ids = []
        self._shown = {}
        self._syncing_now = False
        self._discovering = False
        self._build(self)

    def _build(self, body):
        bg, card = COLORS["bg"], COLORS["bg_card"]
        tk.Label(body, text=tr("🔗  设备同步"), bg=bg, fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", pady=(4, 2))
        fr = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        fr.pack(fill="x", pady=(0, 8))
        inner = tk.Frame(fr, bg=card)
        inner.pack(fill="x", padx=14, pady=10)
        self.lbl_sync_me = tk.Label(inner, text="", bg=card, fg=COLORS["text_dim"],
                                    font=config.font("small"), anchor="w", justify="left")
        self.lbl_sync_me.pack(fill="x")
        self.lbl_sync_focus = tk.Label(inner, text="", bg=card, fg=COLORS["accent"],
                                       font=config.font("small"), anchor="w", justify="left")
        self.lbl_sync_focus.pack(fill="x", pady=(2, 0))

        row = tk.Frame(inner, bg=card)
        row.pack(fill="x", pady=(8, 4))
        self.btn_discover = ttk.Button(row, text=tr("🔍 寻找设备"), command=self._sync_discover)
        self.btn_discover.pack(side="left")
        self.var_sync_addr = tk.StringVar()
        ent = ttk.Entry(row, textvariable=self.var_sync_addr, width=22)
        ent.pack(side="left", padx=(8, 0))
        ent.bind("<Return>", lambda _e: self._sync_connect())
        ttk.Button(row, text=tr("按地址连接"), command=self._sync_connect).pack(side="left", padx=(6, 0))

        self.lb_found = tk.Listbox(inner, height=3, activestyle="none", exportselection=False,
                                   font=config.font("small"), highlightbackground=COLORS["border"])
        self.lb_found.pack(fill="x", pady=(4, 4))
        row2 = tk.Frame(inner, bg=card)
        row2.pack(fill="x")
        ttk.Button(row2, text=tr("绑定 · 本机为母端"), style="Accent.TButton",
                   command=lambda: self._sync_pair(True)).pack(side="left")
        ttk.Button(row2, text=tr("绑定 · 对方为母端"),
                   command=lambda: self._sync_pair(False)).pack(side="left", padx=(6, 0))
        self.btn_pair_cancel = ttk.Button(row2, text=tr("取消"), command=self._sync_cancel)
        self.lbl_pair = tk.Label(inner, text="", bg=card, fg=COLORS["accent"],
                                 font=config.font("body", bold=True), anchor="w", justify="left")
        self.lbl_pair.pack(fill="x", pady=(6, 0))

        tk.Label(inner, text=tr("已绑定的设备"), bg=card, fg=COLORS["text"],
                 font=config.font("small", bold=True), anchor="w").pack(fill="x", pady=(10, 2))
        self.lb_peers = tk.Listbox(inner, height=3, activestyle="none", exportselection=False,
                                   font=config.font("small"), highlightbackground=COLORS["border"])
        self.lb_peers.pack(fill="x")
        row3 = tk.Frame(inner, bg=card)
        row3.pack(fill="x", pady=(4, 0))
        self.btn_sync_now = ttk.Button(row3, text=tr("立即同步"), command=self._sync_now)
        self.btn_sync_now.pack(side="left")
        ttk.Button(row3, text=tr("解除绑定"), command=self._sync_unpair).pack(side="left", padx=(6, 0))

    def _sync_discover(self):
        import threading
        if self._discovering:
            return
        self._discovering = True
        try:
            self.btn_discover.state(["disabled"])
        except Exception:
            pass
        peers = set(self.sync.peers().keys())
        before = {did for did in self.sync.found.keys() if did not in peers}

        def done(err=None):
            self._discovering = False
            try:
                self.btn_discover.state(["!disabled"])
            except Exception:
                pass
            if err is not None:
                toast.warn(tr("寻找设备失败: {e}", e=sync_error_text(err)))
                return
            try:
                self.refresh()
            except Exception:
                pass
            cur_peers = set(self.sync.peers().keys())
            after = {did for did in self.sync.found.keys() if did not in cur_peers}
            new_ids = after - before
            if new_ids:
                toast.success(tr("发现了 {n} 台局域网设备", n=len(new_ids)))
            else:
                toast.info(tr("未发现局域网设备"))

        def go():
            err = None
            try:
                self.sync.discover(2.5)
            except Exception as e:
                err = e
            try:
                self.after(0, lambda er=err: done(er))
            except (tk.TclError, RuntimeError):
                self._discovering = False

        threading.Thread(target=go, daemon=True).start()
        toast.info(tr("正在寻找同一局域网里的 OIT…"))

    def _sync_now(self):
        if self._syncing_now:
            return
        peers = self.sync.peers()
        if not peers:
            toast.info(tr("当前没有已绑定的设备"))
            return
        self._syncing_now = True
        try:
            self.btn_sync_now.configure(text=tr("同步中…"))
            self.btn_sync_now.state(["disabled"])
        except Exception:
            pass
        before = {pid: (p.get("last_ok") or 0, str(p.get("last_err") or "")) for pid, p in peers.items()}
        self.sync.sync_now()
        self.after(150, lambda: self._poll_sync_done(before, 0))

    def _poll_sync_done(self, before: dict, tries: int):
        if not self._syncing_now:
            return
        still_waiting = bool(getattr(self.sync, "_manual", False))
        if still_waiting and tries < 65:
            self.after(150, lambda: self._poll_sync_done(before, tries + 1))
            return
        self._syncing_now = False
        try:
            self.btn_sync_now.configure(text=tr("立即同步"))
            self.btn_sync_now.state(["!disabled"])
        except Exception:
            pass
        try:
            self.refresh()
        except Exception:
            pass
        peers = self.sync.peers()
        if not peers:
            return
        errs = []
        ok_count = 0
        for pid, p in peers.items():
            err = str(p.get("last_err") or "")
            if err:
                errs.append(f"{p.get('name', pid)}: {sync_error_text(err)}")
            elif (p.get("last_ok") or 0) > (before.get(pid, (0, ""))[0] or 0) or not err:
                ok_count += 1
        if errs and ok_count:
            toast.warn(tr("部分设备同步失败:\n{e}", e="\n".join(errs[:3])))
        elif errs:
            toast.warn(tr("同步失败:\n{e}", e="\n".join(errs[:3])))
        else:
            toast.success(tr("同步完成"))

    def _sync_connect(self):
        import threading
        text = self.var_sync_addr.get().strip()
        if not text:
            return
        host, _, port = text.partition(":")
        try:
            port = int(port) if port else 17930
        except ValueError:
            toast.warn(tr("地址格式: 192.168.1.5 或 192.168.1.5:17930"))
            return

        def go():
            try:
                d = self.sync.hello(host, port)
                self.sync._note_found(d, host)
            except Exception as e:
                err = sync_error_text(e)
                try:
                    self.after(0, lambda msg=err: toast.warn(tr("连接失败: {e}", e=msg)))
                except (tk.TclError, RuntimeError):
                    pass
        threading.Thread(target=go, daemon=True).start()

    def _sync_pair(self, mother_is_me: bool):
        sel = self.lb_found.curselection()
        if not sel or sel[0] >= len(self._found_ids):
            toast.warn(tr("先在上面选一台设备."))
            return
        if getattr(config, "NET_MODE", "adapter") not in ("proxy", "proxy_all"):
            toast.warn(tr("两端都使用 Proxy 断网方式时才能同步."))
            return
        d = self.sync.found.get(self._found_ids[sel[0]])
        if not d:
            return
        if not mother_is_me and not toast.ask(
                tr("本机的设置, 名单和记录将被对方的数据替换."), title=tr("绑定"), danger=True):
            return
        self.sync.start_pairing(d["addr"], d["port"], mother_is_me)

    def _sync_cancel(self):
        self.sync.cancel_pairing()

    def _sync_unpair(self):
        """解除绑定 (MECHANICS 15.1): 默认冷静期 120 小时, 期间再按一次取消; 到时间后解除, 并清空本机上的全部数据 (对方的数据不受影响).
        devsync.UNBIND_FREE 为真 (无代价解绑) 时: 确认后马上解除, 本机的数据不清空."""
        sel = self.lb_peers.curselection()
        if not sel or sel[0] >= len(self._peer_ids):
            toast.warn(tr("先在上面选一台设备."))
            return
        pid = self._peer_ids[sel[0]]
        p = self.sync.peers().get(pid, {})
        name = p.get("name", "?")
        if self.sync.unbind_at(pid):
            if toast.ask(tr("取消解除和 {name} 的绑定?", name=name), title=tr("✕  取消解除绑定")):
                self.sync.cancel_unbind(pid)
                toast.info(tr("已取消解除绑定."))
            return
        if p.get("last_err") == "unpaired":
            msg = tr("解除和 {name} 的绑定?", name=name)          # 对方已经解除了 / 重置过: 直接解除
        elif devsync.UNBIND_FREE:
            msg = tr("解除和 {name} 的绑定? (不会清空本机的数据.)", name=name)     # 无代价解绑 (MECHANICS 15.1)
        else:
            msg = tr("120 小时后解除和 {name} 的绑定, 并清空本机上的全部数据 ({name} 的数据不受影响). 期间可以取消.", name=name)
        if toast.ask(msg, title=tr("解除绑定"), danger=not devsync.UNBIND_FREE):
            self.sync.request_unbind(pid)

    def refresh(self):
        s = self.sync
        if s is None:
            return
        proxy_on = getattr(config, "NET_MODE", "adapter") in ("proxy", "proxy_all")
        me = tr("本机: {name} · 端口 {port}", name=s.my_name, port=s.port or "-")
        if not proxy_on:
            me += "\n" + tr("两端都使用 Proxy 断网方式时才能同步.")
        # 防火墙挡住入站连接时, 别的设备找不到本机 / 连不进来 (firewall.py)
        fw = getattr(s, "firewall", None) or {}
        fw_bad = bool(fw.get("blockers") or fw.get("error"))
        if fw.get("blockers"):
            me += "\n" + tr("Windows 防火墙里有阻止 Python 入站连接的规则, 其他设备连不进本机: {names}",
                            names=", ".join(fw["blockers"][:4]))
        elif fw.get("error"):
            me += "\n" + tr("没能在 Windows 防火墙里放行同步端口: {e}", e=fw["error"][:120])
        cfg(self.lbl_sync_me, text=me,
            fg=COLORS["text_dim"] if proxy_on and not fw_bad else COLORS["warn"])

        peers = s.peers()
        is_focus = bool(s.is_latest_active())
        focus_name = tr("本机")
        if not is_focus:
            best_op = 0.0
            best_name = ""
            for st_ in s.peer_status():
                pid_s = st_.get("id")
                op = float(st_.get("last_op", 0) or 0)
                if pid_s and pid_s != s.my_id and op > best_op:
                    best_op = op
                    best_name = (peers.get(pid_s) or {}).get("name") or str(st_.get("name") or "")
            focus_name = best_name or tr("其他设备")
        app = getattr(getattr(s, "local", None), "app", None)
        if app is not None and hasattr(app, "timer_owner_name"):
            owner_name = app.timer_owner_name()
        else:
            owner_id = str(getattr(app, "timer_owner", "") or "")
            if not owner_id or owner_id == s.my_id:
                owner_name = tr("本机")
            else:
                owner_name = (peers.get(owner_id) or {}).get("name") or owner_id
        cfg(self.lbl_sync_focus,
            text=tr("焦点设备: {focus}  ·  计时器主人: {owner}", focus=focus_name, owner=owner_name),
            fg=COLORS["accent"] if is_focus else COLORS["text_dim"])

        found = [d for d in s.found.values() if d["id"] not in peers]
        ids = [d["id"] for d in found]
        rows = [f"{d['name']}  ({d['platform']})  {d['addr']}:{d['port']}"
                + ("" if d.get("net_mode") in ("proxy", "proxy_all") else "  · " + tr("不是 Proxy 模式")) for d in found]
        if self._shown.get("_found") != rows:
            sel_found = self.lb_found.curselection()
            prev_fid = self._found_ids[sel_found[0]] if sel_found and sel_found[0] < len(self._found_ids) else None
            self._shown["_found"] = rows
            self._found_ids = ids
            self.lb_found.delete(0, "end")
            for r in rows:
                self.lb_found.insert("end", r)
            if prev_fid is not None and prev_fid in ids:
                idx = ids.index(prev_fid)
                self.lb_found.selection_set(idx)
                self.lb_found.activate(idx)

        o = s.outgoing or {}
        st = o.get("state")
        text = {
            "connecting": tr("正在连接…"),
            "waiting": tr("配对码 {code} · 请在 {name} 上确认", code=o.get("code"), name=o.get("name")),
            "accepted": tr("已绑定 {name}.", name=o.get("name")),
            "rejected": tr("对方拒绝了绑定."),
            "timeout": tr("对方没有在 2 分钟内确认."),
            "cancelled": tr("已取消."),
            "error": tr("绑定失败: {e}", e=sync_error_text(o.get("error"))),
        }.get(st, "")
        cfg(self.lbl_pair, text=text)
        if st in ("connecting", "waiting"):
            show_pack(self.btn_pair_cancel, side="left", padx=(6, 0))
        else:
            hide_pack(self.btn_pair_cancel)

        now = datetime.now().timestamp() * 1000
        status = {st_["id"]: st_ for st_ in s.peer_status()}
        prow, pids = [], []
        for pid, p in peers.items():
            role = tr("母端") if p.get("mother") == pid else (
                tr("本机是母端") if p.get("mother") == s.my_id else "")
            when = sync_state_text(p.get("last_err"), p.get("last_ok") or 0)
            at = s.unbind_at(pid)
            if at:
                when = tr("将在 {t} 解除绑定", t=datetime.fromtimestamp(at / 1000).strftime("%m-%d %H:%M"))
            live = ""
            stt = status.get(pid)
            if stt and now - float(stt.get("ts", 0)) < 60_000:
                live = {"running": tr("专注中…"), "break": tr("休息中 ☕")}.get(stt.get("timer"), "")
            prow.append("  ·  ".join(x for x in (f"{p['name']} ({p['platform']})", role, when, live) if x))
            pids.append(pid)
        if self._shown.get("_peers") != prow:
            sel_peers = self.lb_peers.curselection()
            prev_pid = self._peer_ids[sel_peers[0]] if sel_peers and sel_peers[0] < len(self._peer_ids) else None
            prev_text = self.lb_peers.get(sel_peers[0]) if sel_peers else None
            self._shown["_peers"] = prow
            self._peer_ids = pids
            self.lb_peers.delete(0, "end")
            for r in prow:
                self.lb_peers.insert("end", r)
            restore_idx = None
            if prev_pid is not None and prev_pid in pids:
                restore_idx = pids.index(prev_pid)
            elif prev_text is not None and prev_text in prow:
                restore_idx = prow.index(prev_text)
            if restore_idx is not None:
                self.lb_peers.selection_set(restore_idx)
                self.lb_peers.activate(restore_idx)

