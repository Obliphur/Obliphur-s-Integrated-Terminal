# -*- coding: utf-8 -*-
"""💬 沟通页: 和人设聊天 (逻辑在 comm.py). 左边对方, 右边自己; 头像默认不显示, 在 设置 → 沟通 里打开.

消息是增量画的: 新消息只加一行, 不重画整页 (整页重画会有卡顿感); 宽度 / 头像设置变了才重画."""

import base64
import os
import json
import queue
import sys
import threading
import tkinter as tk
import urllib.parse
from datetime import datetime
from tkinter import ttk

import avatar as avatar_mod
import ai_assist
import comm as comm_mod
from comm import comm_data
import config
import toast
from config import COLORS
from i18n import tr
from .widgets import Modal, ScrollArea, cfg, focus_name, frozen, wrap_label
from .comm_voice import CommVoiceMixin
from .comm_web import CommWebServer
from .webview2_host import WebView2Host, is_webview2_available


def _take_camera_photo():
    """后台拍一张桌面摄像头照片，返回 PNG 字节。"""
    from camera_capture import capture
    return capture()

# 这些原因是"还没配置好", 提示之后直接带去 设置 → 沟通
NEEDS_SETUP = ("还没有选人设",)
RENDER_MAX = 80          # 打开聊天页时画最近多少条 (全部画出来要等一阵); 往上翻到顶会再接着加载更早的
LOAD_MORE = 40           # 每次往上翻到顶, 多加载多少条


class CommPage(CommVoiceMixin, tk.Frame):

    def __init__(self, master, comm, username=None, on_open_settings=None, on_joint=None, on_coread=None,
                 on_coread_end=None, on_room=None):
        super().__init__(master, bg=COLORS["bg"])
        self.comm = comm
        self.username = username or (lambda: "")
        self.on_open_settings = on_open_settings
        self.on_joint = on_joint            # 🤝 联合行动: 界面移到合约页选词条 (app._joint_pick_start)
        self.on_coread = on_coread
        self.on_coread_end = on_coread_end
        self.on_room = on_room
        self._reading_lock = None
        self._ver = -1
        self._blocked = ""
        self._resize_job = None
        self._rendered = []          # 已经画出来的消息 id (从旧到新)
        self._rows = []              # 对应的行控件
        self._cap = RENDER_MAX + 40  # 最多同时画多少行
        self._top_pad = self._bottom_pad = None
        self._first_draw = True
        self._sig = None             # 画法变了 (宽度 / 头像) 才需要重画
        self._photos = {}            # (路径, 大小, 修改时间) → PhotoImage
        self._destroyed = False
        self._visible = False
        self._reading_mode_flag = False
        self._use_webview = is_webview2_available()
        self._wv_active = False
        self._wv_host: WebView2Host | None = None
        self._wv_loading: tk.Label | None = None
        self._web_server: CommWebServer | None = None
        self._ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self._ui_poll_job = None
        self._wv_show_job = None
        self._wv_last_status_sig = None
        self._tk_built = False
        self._who_labels = []
        self._cfg_ids = []
        self._burst_consent_open = False
        self._pending_image = ""
        self._pending_image_photo = None

        self.bind("<Destroy>", self._on_comm_destroy)
        if self._use_webview:
            self._ensure_webview()
        else:
            self._build()

    def _build(self):
        self._tk_built = True
        bg = COLORS["bg"]
        hdr = tk.Frame(self, bg=bg)
        hdr.pack(fill="x", padx=28, pady=(18, 6))
        tk.Label(hdr, text=tr("💬  沟通"), bg=bg, fg=COLORS["text"],
                 font=config.font("h1", bold=True)).pack(side="left")
        ttk.Button(hdr, text=tr("清空"), command=self._clear).pack(side="right")
        # 聊天对象: 换了就换成那个对象自己的聊天记录 (各聊各的)
        self.var_who = tk.StringVar()
        self._who_labels = []
        self.cb_who = ttk.Combobox(hdr, textvariable=self.var_who, state="readonly", width=16)
        self.cb_who.pack(side="right", padx=(0, 12))
        self.cb_who.bind("<<ComboboxSelected>>", lambda _e: self._pick_who())
        # 对方现在在做什么 (按人设日程; 每秒刷新, 没有选人设时不显示): 小圆点的颜色跟着状态变
        self.other_row = tk.Frame(self, bg=bg)
        self.other_row.pack(fill="x", padx=30, pady=(0, 2))
        self.lbl_other_dot = tk.Label(self.other_row, text="", bg=bg, fg=COLORS["text_dim"], font=config.font("small"))
        self.lbl_other_dot.pack(side="left")
        self.lbl_other = tk.Label(self.other_row, text="", bg=bg, fg=COLORS["text_dim"], font=config.font("small"), anchor="w")
        self.lbl_other.pack(side="left", padx=(4, 0))
        self.lbl_tension = tk.Label(self, text="", bg=bg, fg=COLORS["text_dim"],
                                    font=config.font("small"), anchor="w")
        # AI 配置: 每个聊天对象各用一份 (在 设置 → 模型 里建 / 改)
        self.var_cfg = tk.StringVar()
        self._cfg_ids = []
        self.cb_cfg = ttk.Combobox(hdr, textvariable=self.var_cfg, state="readonly", width=18)
        self.cb_cfg.pack(side="right", padx=(0, 8))
        self.cb_cfg.bind("<<ComboboxSelected>>", lambda _e: self._pick_config())

        self.area = ScrollArea(self, height=300, bg=bg)
        self.area.pack(fill="both", expand=True, padx=26, pady=(4, 4))
        self.area.canvas.bind("<Configure>", self._on_resize, add="+")
        self.area.scroll.bind("<B1-Motion>", lambda _e: self.after_idle(self._check_top), add="+")
        self.area.scroll.bind("<ButtonRelease-1>", lambda _e: self.after_idle(self._check_top), add="+")
        self.area._scroller.on_after_scroll = self._check_top

        self.lbl_status = tk.Label(self, text="", bg=bg, fg=COLORS["text_dim"], font=config.font("small"),
                                   anchor="w")
        self.lbl_status.pack(fill="x", padx=30)

        tools = tk.Frame(self, bg=bg)
        tools.pack(fill="x", padx=28, pady=(2, 0))
        ttk.Button(tools, text="❓", width=3, command=self._help).pack(side="left")                # 帮助: 每个按钮是干什么的
        self.btn_room = ttk.Button(tools, text="🏠", width=3,
                                   command=lambda: self.on_room() if callable(self.on_room) else None)
        self.btn_room.pack(side="left", padx=(4, 0))
        self.btn_mute = ttk.Button(tools, text="🔔", width=3, command=self._toggle_mute)        # 🔔 可以主动发起 / 🔕 禁止这个人主动发起
        self.btn_mute.pack(side="left", padx=(4, 0))
        ttk.Button(tools, text="🤝", width=3, command=self._joint).pack(side="left", padx=(4, 0))   # 联合行动
        self.btn_alarm = ttk.Button(tools, text="⏲", width=3, command=self._co_alarm)           # ⏰ 现在的对象是共时闹钟 / ⏲ 不是
        self.btn_alarm.pack(side="left", padx=(4, 0))
        self.btn_shift = ttk.Button(tools, text="🕰", width=3, command=self._shift)              # 起点平移：范围由人设模板声明 (⏳ = 等对方回复)
        self.btn_shift.pack(side="left", padx=(4, 0))
        # share data: 打开后离开沟通页, 在别的页面里对方能看到那一页上你们的数据, 页面下方有聊天悬浮窗; 回到沟通自动关闭
        self.btn_share = ttk.Button(tools, text="🙈", width=3, command=self._toggle_share)         # 👀 share data 开着 / 🙈 关着
        self.btn_share.pack(side="left", padx=(4, 0))
        self.btn_ocr = ttk.Button(tools, text="🖼", width=3, command=self._ocr)                    # 独立识字, 图片不进入聊天消息
        self.btn_ocr.pack(side="left", padx=(4, 0))
        self.btn_image = ttk.Button(tools, text="📎", width=3, command=self._pick_image)
        self.btn_image.pack(side="left", padx=(4, 0))
        self.btn_camera = ttk.Button(tools, text="📷", width=3, command=self._take_photo)
        self.btn_camera.pack(side="left", padx=(4, 0))
        self.btn_review = ttk.Button(tools, text="🎼", width=3, command=self._review_performance)
        self.btn_review.pack(side="left", padx=(4, 0))
        self.btn_coread = ttk.Button(tools, text="📚", width=3, command=self._reading)
        self.btn_coread.pack(side="left", padx=(4, 0))
        self.btn_consent = ttk.Button(tools, text="🛡", width=3, command=self._open_burst_consent)
        self._burst_consent_open = False
        self.coread_btns = tk.Frame(tools, bg=bg)
        self.lbl_coread_inv = tk.Label(self.coread_btns, text="", bg=bg, fg=COLORS["accent"], font=config.font("small"))
        self.lbl_coread_inv.pack(side="left")
        ttk.Button(self.coread_btns, text=tr("接受"), width=6,
                   command=lambda: self._coread_respond(True)).pack(side="left", padx=(6, 0))
        ttk.Button(self.coread_btns, text=tr("拒绝"), width=6,
                   command=lambda: self._coread_respond(False)).pack(side="left", padx=(4, 0))
        self._pending_image = ""
        self._pending_image_photo = None
        # 对方发了 [share data]: 等用户点 接受 / 拒绝
        self.share_btns = tk.Frame(tools, bg=bg)
        self.lbl_share_inv = tk.Label(self.share_btns, text="", bg=bg, fg=COLORS["accent"], font=config.font("small"))
        self.lbl_share_inv.pack(side="left")
        ttk.Button(self.share_btns, text=tr("接受"), width=6, command=lambda: self._share_respond(True)).pack(side="left", padx=(6, 0))
        ttk.Button(self.share_btns, text=tr("拒绝"), width=6, command=lambda: self._share_respond(False)).pack(side="left", padx=(4, 0))
        # 草稿附件和联合行动状态放在工具栏下方。
        draft_row = tk.Frame(self, bg=bg)
        draft_row.pack(fill="x", padx=28, pady=(2, 0))
        self.lbl_joint = tk.Label(draft_row, text="", bg=bg, fg=COLORS["accent"], font=config.font("small"), anchor="w")
        self.lbl_joint.pack(side="left")
        self.lbl_pending_image = tk.Label(draft_row, text="", bg=bg, fg=COLORS["text_dim"], font=config.font("small"), anchor="w")
        self.btn_pending_image_x = ttk.Button(draft_row, text="✕", width=2, command=self._clear_pending_image)
        self.btn_joint_x = tk.Label(draft_row, text="✕", bg=bg, fg=COLORS["text_dim"], font=config.font("small"), cursor="hand2")
        self.btn_joint_x.bind("<Button-1>", lambda _e: self._clear_package_drafts())
        # 对方发起的联合行动: 等用户点 接受 / 拒绝 (只有 invite 的时候显示)
        self.joint_btns = tk.Frame(tools, bg=bg)
        ttk.Button(self.joint_btns, text=tr("接受"), width=6, command=lambda: self._joint_respond(True)).pack(side="left")
        ttk.Button(self.joint_btns, text=tr("拒绝"), width=6, command=lambda: self._joint_respond(False)).pack(side="left", padx=(4, 0))
        # 对方向你告白 (特殊空闲时由 OIT 判定): 等用户点 接受 / 拒绝 (拒绝后 10 天内不再判定)
        self.love_btns = tk.Frame(tools, bg=bg)
        self.lbl_love_inv = tk.Label(self.love_btns, text="", bg=bg, fg=COLORS["accent"], font=config.font("small"))
        self.lbl_love_inv.pack(side="left")
        ttk.Button(self.love_btns, text=tr("接受"), width=6, command=lambda: self._love_respond(True)).pack(side="left", padx=(6, 0))
        ttk.Button(self.love_btns, text=tr("拒绝"), width=6, command=lambda: self._love_respond(False)).pack(side="left", padx=(4, 0))

        row = tk.Frame(self, bg=bg)
        row.pack(fill="x", padx=28, pady=(4, 14))
        self.entry = tk.Text(row, height=3, wrap="word", font=config.font("body"),
                             bg=COLORS["bg_card"], fg=COLORS["text"], insertbackground=COLORS["text"],
                             relief="flat", highlightthickness=1, highlightbackground=COLORS["border"],
                             highlightcolor=COLORS["accent"])
        self.entry.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text=tr("发送"), style="Accent.TButton", command=self._send).pack(
            side="left", padx=(8, 0), anchor="s")
        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<<Paste>>", self._paste_image)

    # ---- WebView2 原生内嵌层 ----

    def _ensure_webview(self):
        if not self._use_webview or self._wv_host is not None or self._destroyed:
            return
        self._web_server = CommWebServer(
            get_state=lambda limit: self._call_on_ui(lambda: self._build_web_state(limit)),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_web_action(body)),
            resolve_media=lambda kind, name: self._call_on_ui(lambda: self._resolve_web_media(kind, name)),
        )
        self._schedule_ui_poll()
        self._wv_host = WebView2Host(
            self,
            bg=COLORS["bg"],
            on_ready=self._on_webview_ready,
            on_error=self._fallback_to_tk,
        )
        self._wv_host.pack(fill="both", expand=True)
        self._wv_loading = tk.Label(
            self,
            text=tr("正在加载沟通界面…"),
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=config.font("body"),
        )
        self._wv_loading.place(relx=0.5, rely=0.5, anchor="center")
        self._wv_active = True

    def _start_webview_after_show(self):
        self._wv_show_job = None
        if self._destroyed or not self._visible or not self._use_webview:
            return
        self._ensure_webview()
        if self._wv_host is None or self._web_server is None:
            return
        url = self._web_server.start()
        self._wv_host.lift()
        self._wv_host.start(url)
        self._wv_host.set_visible(True)
        self.after(120, self._sync_webview_visible)
        if self._web_server is not None:
            self._web_server.notify("update")

    def _on_webview_ready(self):
        if self._wv_loading is not None:
            try:
                self._wv_loading.place_forget()
            except tk.TclError:
                pass
        if self._wv_host is not None:
            self._wv_host.set_visible(self._visible)
            if self._visible:
                self.after_idle(self._sync_webview_visible)
                self.after(250, self._sync_webview_visible)
                self.after(800, self._sync_webview_visible)

    def _sync_webview_visible(self):
        if self._destroyed or not self._wv_active or self._wv_host is None:
            return
        self._wv_host.sync_bounds()
        self._wv_host.set_visible(self._visible)
        if self._visible:
            self._wv_host.notify_parent_moved()

    def _fallback_to_tk(self, _reason: str = ""):
        if self._destroyed:
            return
        self._use_webview = False
        self._wv_active = False
        if self._wv_host is not None:
            try:
                self._wv_host.close()
                self._wv_host.destroy()
            except Exception:
                pass
            self._wv_host = None
        if self._wv_loading is not None:
            try:
                self._wv_loading.destroy()
            except Exception:
                pass
            self._wv_loading = None
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass
            self._web_server = None
        if not self._tk_built:
            self._build()
        self.refresh(force=True)

    def _on_comm_destroy(self, event=None):
        if event is not None and event.widget is not self:
            return
        self._destroyed = True
        self._visible = False
        self._wv_active = False
        if self._ui_poll_job:
            try:
                self.after_cancel(self._ui_poll_job)
            except tk.TclError:
                pass
            self._ui_poll_job = None
        if self._wv_host is not None:
            try:
                self._wv_host.close()
            except Exception:
                pass
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass

    def _schedule_ui_poll(self):
        if self._destroyed or not self._use_webview:
            return
        self._drain_ui_queue()
        try:
            delay = 50 if getattr(self, "_visible", False) else 300
            self._ui_poll_job = self.after(delay, self._schedule_ui_poll)
        except tk.TclError:
            self._ui_poll_job = None

    def _drain_ui_queue(self):
        while not self._destroyed:
            try:
                fn, done, box = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                box["val"] = fn()
            except Exception as exc:
                box["err"] = exc
            finally:
                done.set()

    def _call_on_ui(self, fn):
        if self._destroyed:
            return {"ok": False, "error": "closed"}
        if threading.current_thread() is threading.main_thread():
            return fn()
        done = threading.Event()
        box: dict = {}
        self._ui_queue.put((fn, done, box))
        try:
            self.after(0, self._drain_ui_queue)
        except (tk.TclError, RuntimeError):
            pass
        if not done.wait(timeout=5.0):
            return {"ok": False, "error": "timeout"}
        if "err" in box:
            raise box["err"]
        return box.get("val")

    def _media_url(self, kind: str, name: str = "", mtime: float = 0.0) -> str:
        if not self._web_server:
            return ""
        q = f"kind={urllib.parse.quote(kind)}&token={urllib.parse.quote(self._web_server.token)}"
        if name:
            q += f"&name={urllib.parse.quote(name)}"
        if mtime:
            q += f"&v={int(mtime)}"
        return f"/api/media?{q}"

    def _resolve_web_media(self, kind: str, name: str) -> str:
        c = self.comm
        if kind == "avatar_me":
            return c.avatar_path("me") or ""
        if kind == "avatar_ai":
            return c.avatar_path("ai") or ""
        if kind == "avatar_ai_full":
            cur = c.avatar_path("ai")
            if not cur:
                return ""
            full = avatar_mod.full_path(c.avatar_dest("ai"))
            return full if os.path.isfile(full) else cur
        if kind == "chat_img" and name:
            return c.chat_image_path(name)
        if kind == "pending_img":
            return self._pending_image or ""
        return ""

    def _build_web_state(self, limit: int = 80) -> dict:
        c = self.comm
        blocked = c.blocked()
        status_text = blocked or (tr(c.error) if c.error else "")
        other_text, other_kind = c.other_status_display()
        tension_text = c.tension_display(config.COMM_SHOW_TENSION)

        cfg_options = [{"value": o["id"], "label": o["name"]} for o in c.config_options()]
        cfg_current = c.current_config() or ""
        who_pairs = comm_mod.persona_labels(comm_mod.list_personas(c.personas))
        self._who_labels = who_pairs
        who_options = [{"value": n, "label": lab} for n, lab in who_pairs]
        who_current = c.persona_name() or ""

        invites = []
        if c.coread_offer():
            invites.append({
                "text": tr("📚 {name} 想和你共同阅读", name=c.share_ai_name()),
                "buttons": [
                    {"label": tr("接受"), "action": {"type": "coread_respond", "accept": True}},
                    {"label": tr("拒绝"), "action": {"type": "coread_respond", "accept": False}},
                ],
            })
        if c.share_invite():
            invites.append({
                "text": tr("{name} 想看你们的数据", name=c.share_ai_name()),
                "buttons": [
                    {"label": tr("接受"), "action": {"type": "share_respond", "accept": True}},
                    {"label": tr("拒绝"), "action": {"type": "share_respond", "accept": False}},
                ],
            })
        if c.joint_invite():
            invites.append({
                "text": "",
                "buttons": [
                    {"label": tr("接受"), "action": {"type": "joint_respond", "accept": True}},
                    {"label": tr("拒绝"), "action": {"type": "joint_respond", "accept": False}},
                ],
            })
        if c.love_invite():
            invites.append({
                "text": tr("{name} 向你告白", name=c.share_ai_name()),
                "buttons": [
                    {"label": tr("接受"), "action": {"type": "love_respond", "accept": True}},
                    {"label": tr("拒绝"), "action": {"type": "love_respond", "accept": False}},
                ],
            })

        draft = c.joint_label()
        requests = c.request_draft_labels()
        pending = " · ".join(([draft] if draft else []) + requests)
        draft_text = pending or c.joint_status_text()

        pending_img_url = ""
        pending_img_label = ""
        if self._pending_image and os.path.isfile(self._pending_image):
            try:
                mt = os.path.getmtime(self._pending_image)
            except OSError:
                mt = 0.0
            pending_img_url = self._media_url("pending_img", mtime=mt)
            pending_img_label = self._pending_image_label()

        show_avatar = bool(c.cfg.get("show_avatar"))
        me_av_path = c.avatar_path("me") if show_avatar else ""
        ai_av_path = c.avatar_path("ai") if show_avatar else ""
        me_av_url = self._media_url("avatar_me", mtime=os.path.getmtime(me_av_path)) if (me_av_path and os.path.isfile(me_av_path)) else ""
        ai_av_url = self._media_url("avatar_ai", mtime=os.path.getmtime(ai_av_path)) if (ai_av_path and os.path.isfile(ai_av_path)) else ""
        ai_full_url = self._media_url("avatar_ai_full", mtime=os.path.getmtime(ai_av_path)) if (ai_av_path and os.path.isfile(ai_av_path)) else ""

        all_msgs = c.visible()
        has_more = len(all_msgs) > limit
        sliced = all_msgs[-limit:] if limit > 0 else all_msgs
        voice_enabled = bool(c.voice.data.get("enabled"))

        kb = None
        msgs_out = []
        for m in sliced:
            img_name = str(m.get("img") or "").strip()
            img_path = c.chat_image_path(img_name) if img_name else ""
            img_url = ""
            if img_path and os.path.isfile(img_path):
                img_url = self._media_url("chat_img", name=img_name)
            try:
                at_s = str(m.get("at") or "")
                if at_s:
                    when = datetime.fromisoformat(at_s).strftime("%H:%M")
                elif int(m.get("ts") or 0) > 0:
                    when = datetime.fromtimestamp(int(m["ts"]) / 1000).strftime("%H:%M")
                else:
                    when = ""
            except (KeyError, ValueError, TypeError, OSError):
                when = ""
            cits = []
            if m.get("role") != "me" and m.get("kb_citations"):
                if kb is None:
                    from knowledge import get_knowledge
                    kb = get_knowledge(c.dir)
                for cit in m["kb_citations"]:
                    if isinstance(cit, dict) and kb.resolve_trace(cit.get("card_id", "")):
                        cits.append({"card_id": cit["card_id"], "title": cit.get("title", "")})
            msgs_out.append({
                "id": m["id"],
                "role": m.get("role", "ai"),
                "text": m.get("text", ""),
                "time": when,
                "img_url": img_url,
                "kb_citations": cits,
                "voice_enabled": voice_enabled,
            })

        return {
            "colors": {
                "bg": COLORS.get("bg", "#0f131b"),
                "bg_card": COLORS.get("bg_card", "#171c28"),
                "border": COLORS.get("border", "#2a3346"),
                "text": COLORS.get("text", "#e6edf7"),
                "text_dim": COLORS.get("text_dim", "#8b97ad"),
                "accent": COLORS.get("accent", "#67d5f7"),
                "accent_hover": COLORS.get("accent_hover", "#8be0fa"),
                "accent_fill": COLORS.get("accent_fill", COLORS.get("accent", "#2563eb")),
                "on_accent_fill": COLORS.get("on_accent_fill", COLORS.get("on_accent", "#ffffff")),
                "danger": COLORS.get("danger", "#ef4444"),
            },
            "labels": {
                "title": tr("💬  沟通"),
                "clear": tr("清空"),
                "send": tr("发送"),
                "trace_prefix": tr("结论溯源") + ": ",
                "reading_lock": tr("正在共读，请在阅读网页里的聊天框继续沟通。"),
                "end_reading": tr("结束阅读并恢复沟通"),
            },
            "cfg_options": cfg_options,
            "cfg_current": cfg_current,
            "who_options": who_options,
            "who_current": who_current,
            "other_text": other_text,
            "other_dot_color": comm_mod.STATUS_COLORS.get(other_kind, COLORS.get("text_dim", "#8b97ad")),
            "tension_text": tension_text,
            "status_text": status_text,
            "status_danger": bool(blocked or c.error),
            "blocked": bool(blocked),
            "muted": bool(c.is_muted()),
            "co_alarm_active": bool(c.co_alarm_pid() and c.co_alarm_pid() == c.pid),
            "share_state": "on" if c.share_on() else ("asking" if c.share_asking() else "off"),
            "shift_asking": bool(c.shift_asking()),
            "show_consent_btn": bool(c.burst_consent_rules_for()),
            "invites": invites,
            "draft_text": draft_text,
            "draft_is_pending": bool(pending),
            "pending_image_url": pending_img_url,
            "pending_image_label": pending_img_label,
            "show_avatar": show_avatar,
            "me_avatar_url": me_av_url,
            "ai_avatar_url": ai_av_url,
            "ai_full_avatar_url": ai_full_url,
            "me_char": (self.username() or "我")[:1],
            "ai_char": (comm_mod.persona_title(c.persona_name())[:1] or "?"),
            "voice_enabled": voice_enabled,
            "reading_mode": bool(self._reading_mode_flag or getattr(c, "reading_mode", False)),
            "has_more": has_more,
            "messages": msgs_out,
        }

    def _handle_web_action(self, body: dict) -> dict:
        atype = str(body.get("type") or "")
        if atype == "pick_who":
            name = str(body.get("name") or "")
            if name and name != self.comm.persona_name():
                self.comm.set_persona(name)
                self._ver = -1
                self.refresh(force=True)
            return {"ok": True, "state": self._build_web_state()}
        if atype == "pick_config":
            cid = str(body.get("id") or "")
            if cid != self.comm.current_config():
                self.comm.set_config(cid)
                self._ver = -1
                self.refresh(force=True)
            return {"ok": True, "state": self._build_web_state()}
        if atype == "send":
            text = str(body.get("text") or "").strip()
            return self._send_from_web(text)
        if atype == "paste_image_data":
            data_url = str(body.get("data_url") or "")
            if "," not in data_url:
                return {"ok": False, "toast": tr("剪贴板图片无效"), "warn": True}
            try:
                raw = base64.b64decode(data_url.split(",", 1)[1])
            except Exception:
                return {"ok": False, "toast": tr("剪贴板图片解码失败"), "warn": True}
            if len(raw) > ai_assist.OCR_MAX_BYTES:
                return {"ok": False, "toast": tr("图片太大了 (最大 4.5 MB)"), "warn": True}
            mime = ai_assist.image_mime(raw)
            if not mime:
                return {"ok": False, "toast": tr("只支持 PNG / JPG / WEBP / GIF 图片"), "warn": True}
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}.get(mime, ".png")
            import tempstore
            tmp_path = tempstore.mktemp("comm_paste", ext)
            with open(tmp_path, "wb") as f:
                f.write(raw)
            self._set_pending_image(tmp_path)
            return {"ok": True, "state": self._build_web_state()}
        if atype == "clear_pending_image":
            self._clear_pending_image()
            return {"ok": True, "state": self._build_web_state()}
        if atype == "clear_package_drafts":
            self._clear_package_drafts()
            return {"ok": True, "state": self._build_web_state()}
        if atype == "toggle_mute":
            self._toggle_mute()
            return {"ok": True, "state": self._build_web_state()}
        if atype == "co_alarm":
            self._co_alarm()
            return {"ok": True, "state": self._build_web_state()}
        if atype == "toggle_share":
            self._toggle_share()
            return {"ok": True, "state": self._build_web_state()}
        if atype == "coread_respond":
            self._coread_respond(bool(body.get("accept")))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "share_respond":
            self._share_respond(bool(body.get("accept")))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "joint_respond":
            self._joint_respond(bool(body.get("accept")))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "love_respond":
            self._love_respond(bool(body.get("accept")))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "voice_play":
            mid = body.get("msg_id")
            m = next((x for x in self.comm.visible() if x.get("id") == mid), None)
            if m is not None:
                self._voice_manual(m)
            return {"ok": True}
        # 弹窗 / 切页类动作异步交给 Tk 主线程，不阻塞 WebView2
        if atype == "open_room":
            if callable(self.on_room):
                self.after(0, self.on_room)
            return {"ok": True}
        if atype == "clear":
            self.after(0, self._clear)
            return {"ok": True}
        if atype == "help":
            self.after(0, self._help)
            return {"ok": True}
        if atype == "joint":
            self.after(0, self._joint)
            return {"ok": True}
        if atype == "shift":
            self.after(0, self._shift)
            return {"ok": True}
        if atype == "ocr":
            self.after(0, self._ocr)
            return {"ok": True}
        if atype == "pick_image":
            self.after(0, self._pick_image)
            return {"ok": True}
        if atype == "take_photo":
            self.after(0, self._take_photo)
            return {"ok": True}
        if atype == "review_performance":
            self.after(0, self._review_performance)
            return {"ok": True}
        if atype == "reading":
            self.after(0, self._reading)
            return {"ok": True}
        if atype == "open_consent":
            self.after(0, self._open_burst_consent)
            return {"ok": True}
        if atype == "end_reading":
            if callable(self.on_coread_end):
                self.after(0, self.on_coread_end)
            return {"ok": True}
        if atype == "open_trace":
            cid = str(body.get("card_id") or "")
            if cid:
                def _show_trace():
                    from .knowledge_page import show_trace
                    from knowledge import get_knowledge
                    kb = get_knowledge(self.comm.dir)
                    show_trace(self, cid, kb, self._open_knowledge_card)
                self.after(0, _show_trace)
            return {"ok": True}
        return {"ok": False, "error": f"unknown_action:{atype}"}

    def _send_from_web(self, text: str) -> dict:
        if getattr(self.comm, "reading_mode", False):
            return {"ok": False, "toast": tr("正在共读，请在阅读网页里的聊天框继续沟通.")}
        image = None
        if self._pending_image:
            try:
                if os.path.getsize(self._pending_image) > ai_assist.OCR_MAX_BYTES:
                    return {"ok": False, "toast": tr("图片太大了 (最大 4.5 MB)"), "warn": True}
                with open(self._pending_image, "rb") as stream:
                    image = stream.read()
                if not ai_assist.image_mime(image):
                    return {"ok": False, "toast": tr("只支持 PNG / JPG / WEBP / GIF 图片"), "warn": True}
            except OSError:
                return {"ok": False, "toast": tr("打不开这张图片."), "warn": True}
        why = self.comm.send(text, image=image)
        if why == "empty":
            return {"ok": False}
        if why:
            self._report(why)
            return {"ok": False, "toast": tr(why), "warn": True, "state": self._build_web_state()}
        self._pending_image = ""
        self._pending_image_photo = None
        self.refresh(force=True)
        return {"ok": True, "state": self._build_web_state()}

    # ---- 显示 ----

    def show(self):
        self._visible = True
        self.comm.set_viewing(True)
        if self._use_webview:
            if self._wv_show_job is not None:
                try:
                    self.after_cancel(self._wv_show_job)
                except tk.TclError:
                    pass
            self._wv_show_job = self.after(60, self._start_webview_after_show)
            self.refresh(force=False)
            self._voice_start()
            self._voice_job = self.after(100, self._voice_poll)
            return
        self.refresh(force=False)
        self.entry.focus_set()
        self._to_end()
        self._voice_start()
        self._voice_job = self.after(100, self._voice_poll)

    def hide(self):
        self._visible = False
        if self._wv_show_job is not None:
            try:
                self.after_cancel(self._wv_show_job)
            except tk.TclError:
                pass
            self._wv_show_job = None
        if self._wv_host is not None:
            self._wv_host.set_visible(False)
        self._voice_cancel()
        self.comm.set_viewing(False)

    def set_reading_mode(self, enabled):
        """阅读网页聊天独占当前人设时, 遮住原沟通页直到结束阅读."""
        enabled = bool(enabled)
        self._reading_mode_flag = enabled
        if self._wv_active and self._web_server is not None:
            self._web_server.notify("update")
            return
        if enabled and self._reading_lock is None:
            lock = self._reading_lock = tk.Frame(self, bg=COLORS["bg"])
            tk.Label(lock, text=tr("正在共读，请在阅读网页里的聊天框继续沟通。"),
                     bg=COLORS["bg"], fg=COLORS["text"], font=config.font("h2", bold=True),
                     wraplength=config.scaled(520)).pack(padx=24, pady=(32, 16))
            ttk.Button(lock, text=tr("结束阅读并恢复沟通"), command=self.on_coread_end or (lambda: None)).pack(pady=(0, 28))
            lock.place(x=0, y=0, relwidth=1, relheight=1)
            lock.lift()
        elif not enabled and self._reading_lock is not None:
            self._reading_lock.destroy()
            self._reading_lock = None
        if enabled:
            self._reading_lock.lift()

    def _reading(self):
        """先选独自阅读或共读, 再交给本机阅读服务打开网页."""
        dlg = Modal(self.winfo_toplevel(), tr("阅读"), width=config.scaled(340), height=config.scaled(180))
        for label, together in (("自己阅读", False), ("发起 coread", True)):
            ttk.Button(dlg.body, text=tr(label), command=lambda value=together: dlg.finish(value)).pack(fill="x", pady=8)
        result = dlg.wait()
        if result is True:
            why = self.comm.toggle_request_draft("coread")
            if why:
                toast.warn(tr(why))
            self.refresh(force=True)
        elif result is False and self.on_coread:
            self.on_coread(together=False)

    def _coread_respond(self, accept):
        why = self.comm.coread_offer_respond(accept)
        if why:
            toast.warn(tr(why))
        self.refresh(force=True)

    def _on_resize(self, _event):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._apply_resize)

    def _apply_resize(self):
        self._resize_job = None
        self._ensure_pads()
        wrap = self._wrap()
        if getattr(self, "_last_wrap", None) == wrap:
            return
        self._last_wrap = wrap
        if self._rows:
            for row in self._rows:
                lbl = getattr(row, "_oit_text_lbl", None)
                if lbl is not None:
                    try:
                        lbl.configure(wraplength=wrap)
                    except tk.TclError:
                        pass

    def _pick_who(self):
        label = self.var_who.get()
        name = next((n for n, lab in self._who_labels if lab == label), "")
        if name and name != self.comm.persona_name():
            self.comm.set_cfg(persona=name)
            self.refresh(force=True)
            self.entry.focus_set()

    def _pick_config(self):
        label = self.var_cfg.get()
        values = list(self.cb_cfg.cget("values"))
        idx = values.index(label) if label in values else -1
        if 0 <= idx < len(self._cfg_ids):
            self.comm.set_config(self._cfg_ids[idx])

    def _open_burst_consent(self):
        if self._burst_consent_open:
            return
        c = self.comm
        items = c.burst_consent_items_for()
        if not items:
            return
        self._burst_consent_open = True
        try:
            current = c.burst_consent_state()
            dlg = Modal(self.winfo_toplevel(), tr("同意声明"),
                        min(600, self.winfo_screenwidth() - 40),
                        min(560, self.winfo_screenheight() - 80))
            intro = tr("管理 {name} 的同意声明。勾选表示你希望对方依据当前人设实施对应内容，而不只是允许；取消勾选即撤回，后续回复将停止使用该项内容。", name=c.share_ai_name())
            lbl_intro = tk.Label(dlg.body, text=intro, bg=COLORS["bg"], fg=COLORS["text"],
                                 font=config.font("body"), justify="left", anchor="w")
            wrap_label(lbl_intro)
            lbl_intro.pack(fill="x", pady=(0, 6))
            lbl_tip = tk.Label(
                dlg.body,
                text=tr("提示：勾选表示你希望对方依据当前人设实施对应内容，而不只是允许；未勾选项目不会使用，已勾选项目仍受人设、关系与其他边界约束。"),
                bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("small"),
                justify="left", anchor="w",
            )
            wrap_label(lbl_tip)
            lbl_tip.pack(fill="x", pady=(0, 8))
            l3_bg = "#1d2836" if config.THEME_DARK else "#eaf2fc"
            l2_bg = "#1d3826" if config.THEME_DARK else "#e8f5e9"
            l4_bg = "#381e25" if config.THEME_DARK else "#fcecef"
            l45_bg = "#301c3d" if config.THEME_DARK else "#f5ebfc"
            l3_badge_fg = "#93c5fd" if config.THEME_DARK else "#1d4ed8"
            l2_badge_fg = "#86efac" if config.THEME_DARK else "#15803d"
            l4_badge_fg = "#fda4af" if config.THEME_DARK else "#be123c"
            l45_badge_fg = "#d8b4fe" if config.THEME_DARK else "#7e22ce"
            style = ttk.Style(dlg)
            style.configure("ConsentL3.TCheckbutton", background=l3_bg, foreground=COLORS["text"], font=config.font("body"))
            style.map("ConsentL3.TCheckbutton", background=[("active", l3_bg), ("selected", l3_bg)])
            style.configure("ConsentL2.TCheckbutton", background=l2_bg, foreground=COLORS["text"], font=config.font("body"))
            style.map("ConsentL2.TCheckbutton", background=[("active", l2_bg), ("selected", l2_bg)])
            style.configure("ConsentL4.TCheckbutton", background=l4_bg, foreground=COLORS["text"], font=config.font("body"))
            style.map("ConsentL4.TCheckbutton", background=[("active", l4_bg), ("selected", l4_bg)])
            style.configure("ConsentL45.TCheckbutton", background=l45_bg, foreground=COLORS["text"], font=config.font("body"))
            style.map("ConsentL45.TCheckbutton", background=[("active", l45_bg), ("selected", l45_bg)])
            vars_map = {}
            area = ScrollArea(dlg.body, height=config.scaled(310), bg=COLORS["bg_card"])
            area.pack(fill="both", expand=True)
            box = tk.Frame(area.inner, bg=COLORS["bg_card"], padx=10, pady=8)
            box.pack(fill="both", expand=True)
            for cid, (level, label) in items.items():
                if level >= 4.5:
                    row_bg, badge_fg, chk_style, badge_txt = l45_bg, l45_badge_fg, "ConsentL45.TCheckbutton", tr("4.5级")
                elif level >= 4:
                    row_bg, badge_fg, chk_style, badge_txt = l4_bg, l4_badge_fg, "ConsentL4.TCheckbutton", tr("4级")
                elif level >= 3:
                    row_bg, badge_fg, chk_style, badge_txt = l3_bg, l3_badge_fg, "ConsentL3.TCheckbutton", tr("3级")
                elif level >= 2:
                    row_bg, badge_fg, chk_style, badge_txt = l2_bg, l2_badge_fg, "ConsentL2.TCheckbutton", tr("2级")
                else:
                    row_bg, badge_fg, chk_style, badge_txt = l3_bg, l3_badge_fg, "ConsentL3.TCheckbutton", tr("3级")
                row = tk.Frame(box, bg=row_bg, padx=10, pady=6)
                row.pack(fill="x", pady=3)
                v = tk.BooleanVar(value=bool(current.get(cid, False)))
                vars_map[cid] = v
                ttk.Checkbutton(row, text=label, variable=v, style=chk_style).pack(side="left", anchor="w", fill="x", expand=True)
                tk.Label(row, text=badge_txt, bg=row_bg, fg=badge_fg,
                         font=config.font("small", bold=True)).pack(side="right", padx=(8, 0))

            def select_all():
                for v in vars_map.values():
                    v.set(True)

            def confirm():
                c.submit_burst_consent({cid: bool(v.get()) for cid, v in vars_map.items()})
                dlg.finish(True)

            ttk.Button(dlg.buttons, text=tr("全选"), command=select_all).pack(side="left")
            ttk.Button(dlg.buttons, text=tr("取消"), command=dlg.cancel).pack(side="right")
            ttk.Button(dlg.buttons, text=tr("确定"), style="Accent.TButton", command=confirm).pack(side="right", padx=(0, 8))
            dlg.wait()
        finally:
            self._burst_consent_open = False
            self.refresh(force=True)

    def _sync_status(self):
        """状态行: 不能用的原因 > 出错 (每秒看一次, 不用重画消息)."""
        c = self.comm
        blocked = c.blocked()
        text = blocked or (tr(c.error) if c.error else "")
        other, kind = c.other_status_display()
        tension = c.tension_display(config.COMM_SHOW_TENSION)
        if self._wv_active:
            sig = (text, other, kind, tension)
            if sig != self._wv_last_status_sig:
                self._wv_last_status_sig = sig
                if self._web_server is not None:
                    self._web_server.notify("update")
            return
        if not self._tk_built:
            return
        cfg(self.lbl_status, text=text, fg=COLORS["danger"] if (blocked or c.error) else COLORS["text_dim"])
        cfg(self.lbl_other_dot, text="●" if other else "", fg=comm_mod.STATUS_COLORS.get(kind, COLORS["text_dim"]))
        cfg(self.lbl_other, text=other)
        cfg(self.lbl_tension, text=tension)
        if tension and not self.lbl_tension.winfo_manager():
            self.lbl_tension.pack(fill="x", padx=30, pady=(0, 2), after=self.other_row)
        elif not tension and self.lbl_tension.winfo_manager():
            self.lbl_tension.pack_forget()

    def refresh(self, force: bool = False):
        if self._destroyed:
            return
        c = self.comm
        self._resize_job = None
        self._sync_status()
        if self._wv_active:
            blocked = c.blocked()
            if force or blocked != self._blocked or c.version != self._ver:
                self._ver = c.version
                self._blocked = blocked
                if self._web_server is not None:
                    self._web_server.notify("update")
            return
        if not self._tk_built:
            return
        if focus_name(self.cb_cfg) not in (str(self.cb_cfg), "popdown"):          # 正在选配置 (下拉框开着) 时不动它
            options = c.config_options()
            labels = [o["name"] for o in options]
            self._cfg_ids = [o["id"] for o in options]
            if list(self.cb_cfg.cget("values")) != labels:
                self.cb_cfg.config(values=labels)
            cur = next((o["name"] for o in options if o["id"] == c.current_config()), "")
            if self.var_cfg.get() != cur:
                self.var_cfg.set(cur)
        blocked = c.blocked()
        if not force and blocked == self._blocked and c.version == self._ver and self._sig == self._signature():
            return
        self._ver = c.version
        self._blocked = blocked
        self._who_labels = comm_mod.persona_labels(comm_mod.list_personas(c.personas))
        labels = [lab for _n, lab in self._who_labels]
        if list(self.cb_who.cget("values")) != labels:
            self.cb_who.config(values=labels)
        cur = next((lab for n, lab in self._who_labels if n == c.persona_name()), "")
        if self.var_who.get() != cur:
            self.var_who.set(cur)
        cfg(self.btn_mute, text="🔕" if c.is_muted() else "🔔")
        cfg(self.btn_alarm, text="⏰" if c.co_alarm_pid() and c.co_alarm_pid() == c.pid else "⏲")
        draft = c.joint_label()
        requests = c.request_draft_labels()
        img_label = self._pending_image_label()
        pending = " · ".join(([draft] if draft else []) + requests)
        cfg(self.lbl_joint, text=pending or c.joint_status_text(), fg=COLORS["accent"] if pending else COLORS["text_dim"])
        if pending:
            if self.btn_joint_x.winfo_manager() != "pack":
                self.btn_joint_x.pack(side="left", padx=(6, 0))
        elif self.btn_joint_x.winfo_manager() == "pack":
            self.btn_joint_x.pack_forget()
        if self._pending_image:
            try:
                thumb_side = config.scaled(72)
                preview = tk.PhotoImage(file=avatar_mod.fit(self._pending_image, thumb_side))
                self._pending_image_photo = preview
                self.lbl_pending_image.config(image=preview, text="")
            except (OSError, tk.TclError):
                self._pending_image_photo = None
                self.lbl_pending_image.config(image="", text=img_label)
            if self.lbl_pending_image.winfo_manager() != "pack":
                self.lbl_pending_image.pack(side="left", padx=(8, 0))
            if self.btn_pending_image_x.winfo_manager() != "pack":
                self.btn_pending_image_x.pack(side="left", padx=(2, 0))
        else:
            self._pending_image_photo = None
            self.lbl_pending_image.pack_forget()
            self.btn_pending_image_x.pack_forget()
        if c.joint_invite():
            if self.joint_btns.winfo_manager() != "pack":
                self.joint_btns.pack(side="left", padx=(8, 0))
        elif self.joint_btns.winfo_manager() == "pack":
            self.joint_btns.pack_forget()
        if c.love_invite():
            cfg(self.lbl_love_inv, text=tr("{name} 向你告白", name=c.share_ai_name()))
            if self.love_btns.winfo_manager() != "pack":
                self.love_btns.pack(side="left", padx=(8, 0))
        elif self.love_btns.winfo_manager() == "pack":
            self.love_btns.pack_forget()
        cfg(self.btn_share, text="👀" if c.share_on() else ("⏳" if c.share_asking() else "🙈"))      # ⏳ = 等对方同意
        cfg(self.btn_shift, text="⏳" if c.shift_asking() else "🕰")
        if c.coread_offer():
            cfg(self.lbl_coread_inv, text=tr("📚 {name} 想和你共同阅读", name=c.share_ai_name()))
            if self.coread_btns.winfo_manager() != "pack":
                self.coread_btns.pack(side="left", padx=(8, 0))
        elif self.coread_btns.winfo_manager() == "pack":
            self.coread_btns.pack_forget()
        if c.share_invite():
            cfg(self.lbl_share_inv, text=tr("{name} 想看你们的数据", name=c.share_ai_name()))
            if self.share_btns.winfo_manager() != "pack":
                self.share_btns.pack(side="left", padx=(8, 0))
        elif self.share_btns.winfo_manager() == "pack":
            self.share_btns.pack_forget()
        if c.burst_consent_rules_for():
            if self.btn_consent.winfo_manager() != "pack":
                self.btn_consent.pack(side="left", padx=(4, 0), after=self.btn_coread)
        elif self.btn_consent.winfo_manager() == "pack":
            self.btn_consent.pack_forget()
        self.entry.config(state="disabled" if blocked else "normal")
        self._sync_rows()

    def _wrap(self) -> int:
        return int(max(300, self.area.canvas.winfo_width()) * 0.6) // 40 * 40     # 取整: 窗口小幅拖动不会引起重画

    def _signature(self):
        c = self.comm
        on = bool(c.cfg.get("show_avatar"))
        marks = tuple((w, c.avatar_path(w), os.path.getmtime(c.avatar_path(w)) if c.avatar_path(w) else 0)
                      for w in ("me", "ai")) if on else ()
        return (on, marks, c.pid, self.username() if on else "", c.voice.data["enabled"])

    def _photo(self, path: str, size: int):
        try:
            key = (path, size, os.path.getmtime(path))
            ph = self._photos.get(key)
            if ph is None:
                ph = self._photos[key] = tk.PhotoImage(file=avatar_mod.sized(path, size))
            return ph
        except (OSError, tk.TclError):
            return None

    def _avatar(self, parent, text: str, mine: bool):
        size = config.scaled(34)
        img = self.comm.avatar_path("me" if mine else "ai")
        photo = self._photo(img, size) if img else None
        if photo is not None:
            lab = tk.Label(parent, image=photo, bg=COLORS["bg"], bd=0,
                           highlightthickness=1, highlightbackground=COLORS["border"])
            if not mine:
                lab.configure(cursor="hand2")
                lab.bind("<Button-1>", lambda e: self._show_avatar())
            return lab
        cv = tk.Canvas(parent, width=size, height=size, bg=COLORS["bg"], highlightthickness=0)
        cv.create_rectangle(1, 1, size - 1, size - 1, outline=COLORS["border"],
                            fill=COLORS.get("accent_fill", COLORS["accent"]) if mine else COLORS["bg_card"])
        cv.create_text(size // 2, size // 2, text=text,
                       fill=COLORS.get("on_accent_fill", COLORS["on_accent"]) if mine else COLORS["text"],
                       font=config.font("body", bold=True))
        return cv

    def _show_avatar(self):
        """点对方的头像: 弹窗显示完整原图 (不裁, 等比缩到屏幕放得下; 老头像没有完整图就显示方形那份)."""
        c = self.comm
        cur = c.avatar_path("ai")
        if not cur:
            return
        p = avatar_mod.full_path(c.avatar_dest("ai"))
        if not os.path.isfile(p):
            p = cur
        max_side = max(200, min(self.winfo_screenwidth() - 160, self.winfo_screenheight() - 220))
        try:
            p = avatar_mod.fit(p, max_side)
            iw, ih = avatar_mod.image_size(p)
            photo = tk.PhotoImage(file=p)
        except (OSError, tk.TclError):
            return
        dlg = Modal(self.winfo_toplevel(), tr("头像"), width=iw + 48, height=ih + 104)
        tk.Label(dlg.body, image=photo, bg=COLORS["bg"], bd=0).pack(expand=True)
        dlg._photo = photo                                  # 别让图片被回收
        ttk.Button(dlg.buttons, text=tr("关闭"), command=dlg.cancel).pack(side="right")
        dlg.wait()

    def _show_image(self, path: str):
        """点开聊天记录里的图片: 长图按阅读宽度缩放并提供垂直滚动条, 普通图自适应弹窗; 打不开则交给系统查看."""
        if not path or not os.path.isfile(path):
            return
        max_w = max(360, min(config.scaled(900), self.winfo_screenwidth() - 180))
        max_h = max(300, self.winfo_screenheight() - 220)
        try:
            ow, oh = avatar_mod.image_size(path)
            scaled_h = int(round(oh * min(1.0, max_w / max(1, ow))))
            tall = scaled_h > max_h
            if tall:
                fitted = avatar_mod.fit_width(path, max_w)
            else:
                fitted = avatar_mod.fit(path, max(200, min(max_w, max_h)))
            iw, ih = avatar_mod.image_size(fitted)
            photo = tk.PhotoImage(file=fitted)
        except (OSError, tk.TclError):
            if sys.platform == "win32":
                try:
                    os.startfile(path)
                except OSError:
                    pass
            return
        if tall:
            win_w = min(max(iw + 68, config.scaled(420)), self.winfo_screenwidth() - 100)
            win_h = max_h + 104
            dlg = Modal(self.winfo_toplevel(), tr("图片"), width=win_w, height=win_h)
            area = ScrollArea(dlg.body, height=max_h, bg=COLORS["bg"])
            area.pack(fill="both", expand=True)
            lab = tk.Label(area.inner, image=photo, bg=COLORS["bg"], bd=0)
            lab.pack(anchor="n")
            lab.bind("<MouseWheel>", area._wheel, add="+")
            area.inner.bind("<MouseWheel>", area._wheel, add="+")
            dlg.bind("<MouseWheel>", area._wheel, add="+")
            dlg.bind("<Up>", lambda _e: area.canvas.yview_scroll(-3, "units"), add="+")
            dlg.bind("<Down>", lambda _e: area.canvas.yview_scroll(3, "units"), add="+")
            dlg.bind("<Prior>", lambda _e: area.canvas.yview_scroll(-1, "pages"), add="+")
            dlg.bind("<Next>", lambda _e: area.canvas.yview_scroll(1, "pages"), add="+")
        else:
            dlg = Modal(self.winfo_toplevel(), tr("图片"), width=iw + 48, height=ih + 104)
            tk.Label(dlg.body, image=photo, bg=COLORS["bg"], bd=0).pack(expand=True)
        dlg._photo = photo
        ttk.Button(dlg.buttons, text=tr("关闭"), command=dlg.cancel).pack(side="right")
        dlg.wait()

    def _pad_height(self) -> int:
        return max(40, int(self.area.canvas.winfo_height() * 0.45))      # 上下各留半屏左右的空白: 第一条 / 最后一条也能继续滑过去

    def _ensure_pads(self):
        inner = self.area.inner
        h = self._pad_height()
        if self._top_pad is None or not self._top_pad.winfo_exists():
            self._top_pad = tk.Frame(inner, bg=COLORS["bg"], height=h)
            self._top_pad.pack(fill="x")
            self._bottom_pad = tk.Frame(inner, bg=COLORS["bg"], height=h)
            self._bottom_pad.pack(fill="x")
            self._top_pad.bind("<MouseWheel>", self.area._wheel, add="+")
            self._bottom_pad.bind("<MouseWheel>", self.area._wheel, add="+")
        elif int(self._top_pad.cget("height")) != h:
            self._top_pad.config(height=h)
            self._bottom_pad.config(height=h)

    def _sync_rows(self):
        inner = self.area.inner
        msgs = self.comm.visible()
        ids = [m["id"] for m in msgs]
        previous_ids = getattr(self, "_visible_ids", set(ids))
        self._visible_ids = set(ids)
        # 等待中的回复可能排在后来发送的用户消息之前，到点后也要补出整个气泡。
        new_before_view = bool(self._rendered and self._rendered[0] in ids and
                               any(mid not in previous_ids for mid in ids[:ids.index(self._rendered[0])]))
        sig = self._signature()
        if sig != self._sig or not self._rendered or self._rendered[-1] not in ids \
                or self._rendered[0] not in ids or new_before_view:
            for w in inner.winfo_children():
                w.destroy()
            self._rendered, self._rows, self._top_pad, self._sig = [], [], None, sig
            self._first_draw = True
            self._cap = RENDER_MAX + 40
            new = msgs[-RENDER_MAX:]                        # 先画最近的; 往上翻到顶再加载更早的
        elif ids[ids.index(self._rendered[0]):ids.index(self._rendered[-1]) + 1] != self._rendered:
            for w in inner.winfo_children():                # 别的设备的消息插在已经画出的中间: 重画
                w.destroy()
            self._rendered, self._rows, self._top_pad = [], [], None
            self._first_draw = True
            new = msgs[-RENDER_MAX:]
        else:
            new = msgs[ids.index(self._rendered[-1]) + 1:]
        self._ensure_pads()
        if not new:
            return
        follow = self._first_draw or self._near_end() or any(m["role"] == "me" for m in new)
        for m in new:
            self._rows.append(self._add_row(m))
            self._rendered.append(m["id"])
        while len(self._rendered) > self._cap:              # 一直聊下去: 顶上最老的行去掉
            self._rows.pop(0).destroy()
            self._rendered.pop(0)
        self._first_draw = False
        if follow and not getattr(self, "_voice_queue", []) and not getattr(self, "_voice_active", False):
            self._to_end()

    def _check_top(self):
        """滑到最上面 (第一条已经在视野里) 了: 再往前加载一批更早的消息, 视野不跳."""
        if not self._rendered or self._top_pad is None:
            return
        canvas, inner = self.area.canvas, self.area.inner
        total = max(1, inner.winfo_height())
        if canvas.yview()[0] * total > self._pad_height() - 4:
            return
        msgs = self.comm.visible()
        ids = [m["id"] for m in msgs]
        if self._rendered[0] not in ids:
            return
        idx = ids.index(self._rendered[0])
        older = msgs[max(0, idx - LOAD_MORE):idx]
        if not older:
            return
        top = canvas.yview()[0] * total
        with frozen(self):
            for m in reversed(older):
                self._rows.insert(0, self._add_row(m, before=self._rows[0]))
                self._rendered.insert(0, m["id"])
            self._cap += len(older)
            inner.update_idletasks()
            canvas.yview_moveto((top + (inner.winfo_height() - total)) / max(1, inner.winfo_height()))

    def _add_row(self, m, before=None):
        c = self.comm
        bg = COLORS["bg"]
        avatars = bool(c.cfg.get("show_avatar"))
        mine = m["role"] == "me"
        row = tk.Frame(self.area.inner, bg=bg)
        if before is not None:
            row.pack(fill="x", pady=4, padx=4, before=before)
        else:
            row.pack(fill="x", pady=4, padx=4, before=self._bottom_pad)
        side = "right" if mine else "left"
        if avatars:
            char = (self.username() or "我")[:1] if mine else (comm_mod.persona_title(c.persona_name())[:1] or "?")
            self._avatar(row, char, mine).pack(side=side, anchor="n", padx=6)
        box = tk.Frame(row, bg=bg)
        box.pack(side=side)
        if mine:
            fill, fg, rim = COLORS.get("accent_fill", COLORS["accent"]), COLORS.get("on_accent_fill", COLORS["on_accent"]), None
        else:
            fill, fg, rim = COLORS["bg_card"], COLORS["text"], COLORS["border"]
        bubble = tk.Frame(box, bg=fill, highlightthickness=1 if rim else 0, highlightbackground=rim or fill)
        bubble.pack(anchor="e" if mine else "w")
        img_name = str(m.get("img") or "").strip()
        img_path = c.chat_image_path(img_name) if img_name else ""
        thumb_loaded = False
        if img_path and os.path.isfile(img_path):
            thumb_side = config.scaled(220)
            key = f"msg:{m.get('uid') or m.get('id')}:{thumb_side}"
            photo = self._photos.get(key)
            if photo is None:
                try:
                    thumb_path = avatar_mod.fit(img_path, thumb_side)
                    photo = self._photos[key] = tk.PhotoImage(file=thumb_path)
                except (OSError, tk.TclError):
                    photo = None
            if photo is not None:
                thumb_loaded = True
                img_lab = tk.Label(bubble, image=photo, bg=fill, bd=0, cursor="hand2")
                img_lab.pack(anchor="e" if mine else "w", padx=6, pady=(6, 4 if m["text"] != "[图片]" else 6))
                img_lab.bind("<Button-1>", lambda _e, p=img_path: self._show_image(p))
        if not thumb_loaded or m["text"] != "[图片]":
            wrap = self._wrap()
            self._last_wrap = wrap
            text_label = tk.Label(bubble, text=m["text"], bg=fill, fg=fg, font=config.font("body"), justify="left",
                                  anchor="w", wraplength=wrap, padx=12, pady=8,
                                  highlightthickness=0)
            text_label.pack(anchor="e" if mine else "w")
            row._oit_text_lbl = text_label
            if not thumb_loaded and img_path and os.path.isfile(img_path):
                text_label.config(cursor="hand2")
                text_label.bind("<Button-1>", lambda _e, p=img_path: self._show_image(p))
        if not mine and m.get("kb_citations"):
            from .knowledge_page import show_trace
            from knowledge import get_knowledge
            kb = get_knowledge(c.dir)
            for citation in m["kb_citations"]:
                if not isinstance(citation, dict) or not kb.resolve_trace(citation.get("card_id", "")):
                    continue
                tk.Button(bubble, text=tr("结论溯源") + ": " + citation.get("title", ""),
                          command=lambda key=citation["card_id"]: show_trace(self, key, kb, self._open_knowledge_card),
                          bg=fill, fg=COLORS["accent"], relief="flat", font=config.font("small"), cursor="hand2").pack(anchor="w", padx=6, pady=2)
        if not mine and c.voice.data["enabled"]:
            tk.Button(bubble, text="▶", command=lambda: self._voice_manual(m), bg=fill, fg=COLORS["text_dim"],
                      activebackground=fill, activeforeground=COLORS["accent"], relief="flat", bd=0,
                      padx=3, pady=0, cursor="hand2", font=config.font("small"), takefocus=True).pack(anchor="sw", padx=1, pady=1)
        try:
            at_s = str(m.get("at") or "")
            if at_s:
                when = datetime.fromisoformat(at_s).strftime("%H:%M")
            elif int(m.get("ts") or 0) > 0:
                when = datetime.fromtimestamp(int(m["ts"]) / 1000).strftime("%H:%M")
            else:
                when = ""
        except (KeyError, ValueError, TypeError, OSError):
            when = ""
        tk.Label(box, text=when, bg=bg, fg=COLORS["text_dim"], font=config.font("small")).pack(
            anchor="e" if mine else "w")
        self._bind_wheel(row)
        return row

    def _bind_wheel(self, _w):
        """滚轮事件已由 ScrollArea 的顶层分发器统一路由, 不再给每条消息的子控件逐个绑定."""
        return

    def _open_knowledge_card(self, card_id):
        callback = getattr(self, "open_knowledge_card", None)
        if callback:
            callback(card_id)

    def _near_end(self) -> bool:
        """视野离最新一条不远 (3 屏之内): 新消息来了才自动滑下去; 正在往上翻很早的记录就不打断."""
        canvas, inner = self.area.canvas, self.area.inner
        total = max(1, inner.winfo_height())
        if total <= 1 or not self._rendered:
            return True
        bottom = canvas.yview()[1] * total
        return bottom >= total - self._pad_height() - 3 * max(1, canvas.winfo_height())

    def _to_end(self):
        """最后一条贴着视野底部 (下面还有空白可以继续往下滑). 合并重复调用, 避免连续重排."""
        if getattr(self, "_to_end_job", None):
            try:
                self.after_cancel(self._to_end_job)
            except Exception:
                pass
            self._to_end_job = None

        def go():
            self._to_end_job = None
            canvas, inner = self.area.canvas, self.area.inner
            try:
                inner.update_idletasks()
                w = max(1, inner.winfo_reqwidth(), canvas.winfo_width())
                total = max(1, inner.winfo_reqheight(), inner.winfo_height())
                canvas.configure(scrollregion=(0, 0, w, total))
                canvas.yview_moveto(max(0.0, (total - self._pad_height() - canvas.winfo_height()) / total))
            except tk.TclError:
                pass

        self._to_end_job = self.after_idle(go)

    # ---- 操作 ----

    def _on_return(self, event):
        if event.state & 0x1:                  # Shift+Enter: 换行
            return None
        self._send()
        return "break"

    def _report(self, why: str):
        """不能发的原因: 提示; 是没配置好的(没填 API / 没选人设), 直接带去 设置 → 沟通."""
        toast.warn(tr(why))
        fixable = why in NEEDS_SETUP or (not self.comm.blocked() and any(k in why for k in ("API", "Base URL", "模型")))
        if fixable and self.on_open_settings:
            self.on_open_settings()

    def _send(self):
        if getattr(self.comm, "reading_mode", False):
            toast.info(tr("正在共读，请在阅读网页里的聊天框继续沟通."))
            return
        text = self.entry.get("1.0", "end").strip()
        image = None
        if self._pending_image:
            try:
                if os.path.getsize(self._pending_image) > ai_assist.OCR_MAX_BYTES:
                    toast.warn(tr("图片太大了 (最大 4.5 MB)"))
                    return
                with open(self._pending_image, "rb") as stream:
                    image = stream.read()
                if not ai_assist.image_mime(image):
                    toast.warn(tr("只支持 PNG / JPG / WEBP / GIF 图片"))
                    return
            except OSError:
                toast.warn(tr("打不开这张图片."))
                return
        why = self.comm.send(text, image=image)             # "/clear" 在 send 里处理: 清空记录
        if why == "empty":
            return
        if why:
            self._report(why)
            return
        self.entry.delete("1.0", "end")
        self._pending_image = ""
        self._pending_image_photo = None
        self.refresh(force=True)

    def _pending_image_label(self) -> str:
        if not self._pending_image:
            return ""
        name = os.path.basename(self._pending_image)
        if name.startswith("comm-paste-"):
            return tr("📎 剪贴板图片")
        return f"📎 {name}"

    def _clear_pending_image(self):
        self._pending_image = ""
        self._pending_image_photo = None
        self.refresh(force=True)

    def _set_pending_image(self, path: str) -> bool:
        """暂存待发送图片；附件按钮始终保持 📎，避免和识字按钮混淆。"""
        try:
            if not os.path.isfile(path):
                return False
            if os.path.getsize(path) > ai_assist.OCR_MAX_BYTES:
                toast.warn(tr("图片太大了 (最大 4.5 MB)"))
                return False
            with open(path, "rb") as stream:
                data = stream.read()
            if not ai_assist.image_mime(data):
                toast.warn(tr("只支持 PNG / JPG / WEBP / GIF 图片"))
                return False
        except OSError:
            toast.warn(tr("打不开这张图片."))
            return False
        self._pending_image = path
        self.btn_image.config(text="📎")
        self.refresh(force=True)
        self.entry.focus_set()
        return True

    def _pick_image(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(), title=tr("选择图片"),
                filetypes=[(tr("图片"), "*.png *.jpg *.jpeg *.webp *.gif"), (tr("所有文件"), "*.*")])
        if path:
            self._set_pending_image(path)

    def _take_photo(self):
        """使用本机摄像头拍照并放入待发送附件。"""
        if self._pending_image:
            toast.info(tr("已有待发送图片."))
            return
        self.btn_camera.state(["disabled"])
        def work():
            try:
                data = _take_camera_photo()
                if not data:
                    raise RuntimeError("没有找到可用的摄像头或拍照组件")
                from tempstore import mkstemp
                fd, path = mkstemp("misc", prefix="comm-camera-", suffix=".png")
                os.close(fd)
                with open(path, "wb") as stream:
                    stream.write(data)
                self.after(0, lambda: self._camera_done(path))
            except Exception as error:  # noqa: BLE001
                message = str(error)
                self.after(0, lambda message=message: self._camera_failed(message))
        import threading
        threading.Thread(target=work, daemon=True).start()

    def _camera_done(self, path):
        self.btn_camera.state(["!disabled"])
        if not self._set_pending_image(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def _camera_failed(self, message):
        self.btn_camera.state(["!disabled"])
        toast.warn(tr(message))

    def _paste_image(self, _event=None):
        try:
            candidates = avatar_mod.clipboard_paths()
            path = next((p for p in candidates if os.path.splitext(p)[1].lower() in
                         (".png", ".jpg", ".jpeg", ".webp", ".gif")), "")
            if path:
                if self._set_pending_image(path):
                    return "break"
            from tempstore import mkstemp
            fd, target = mkstemp("misc", prefix="comm-paste-", suffix=".png")
            os.close(fd)
            os.unlink(target)
            if avatar_mod.clipboard_image(target):
                if not self._set_pending_image(target):
                    try:
                        os.unlink(target)
                    except OSError:
                        pass
                return "break"
        except Exception:
            return None
        return None

    def _review_performance(self):
        """乐曲分析弹窗：分支 1「演奏复盘」（对比参考谱与演奏/录制 MIDI），分支 2「原曲解析」（单份原谱/MIDI 技巧与情感解析）。"""
        from tkinter import filedialog
        dlg = Modal(self.winfo_toplevel(), tr("乐曲分析"), width=config.scaled(580), height=config.scaled(360))
        mode = tk.StringVar(value="review")
        paths = {"reference": "", "performance": "", "score": ""}
        recorded_midi = None

        tab_bar = tk.Frame(dlg.body, bg=COLORS["bg"])
        tab_bar.pack(fill="x", pady=(0, 10))
        desc_var = tk.StringVar()

        btn_tab_review = ttk.Button(tab_bar, text=tr("1. 演奏复盘"), command=lambda: set_mode("review"))
        btn_tab_review.pack(side="left", padx=(0, 8))
        btn_tab_score = ttk.Button(tab_bar, text=tr("2. 原曲解析"), command=lambda: set_mode("score"))
        btn_tab_score.pack(side="left")

        desc_lbl = tk.Label(dlg.body, textvariable=desc_var, bg=COLORS["bg"], fg=COLORS["text_dim"],
                            font=config.font("small"), anchor="w", wraplength=config.scaled(530), justify="left")
        desc_lbl.pack(fill="x", pady=(0, 10))

        review_body = tk.Frame(dlg.body, bg=COLORS["bg"])
        score_body = tk.Frame(dlg.body, bg=COLORS["bg"])

        # 分支 1：演奏复盘
        review_exts = "*.mid *.midi *.mxl *.musicxml *.xml *.mscz *.mscx *.mp3 *.wav *.flac *.ogg *.png *.jpg *.jpeg *.pdf *.tif *.tiff *.bmp"
        for col, (key, title) in enumerate((("reference", "参考乐谱 / MIDI"), ("performance", "演奏 MIDI / 音频"))):
            frame = tk.Frame(review_body, bg=COLORS["bg"])
            frame.grid(row=0, column=col, sticky="nsew", padx=(0, 12) if col == 0 else (12, 0))
            review_body.grid_columnconfigure(col, weight=1)
            tk.Label(frame, text=tr(title), bg=COLORS["bg"], fg=COLORS["text"],
                     font=config.font("body", bold=True)).pack(anchor="w", pady=(4, 8))
            label = tk.Label(frame, text=tr("未选择"), bg=COLORS["bg"], fg=COLORS["text_dim"],
                             font=config.font("small"), anchor="w", wraplength=config.scaled(220), justify="left")
            label.pack(fill="x", pady=(0, 10))
            def choose(k=key, lab=label):
                nonlocal recorded_midi
                path = filedialog.askopenfilename(parent=dlg, title=tr("选择文件"),
                    filetypes=[(tr("支持的音乐文件"), review_exts), (tr("所有文件"), "*.*")])
                if path:
                    paths[k] = path
                    if k == "performance":
                        recorded_midi = None
                    lab.config(text=os.path.basename(path))
            ttk.Button(frame, text=tr("选择文件"), command=choose).pack(anchor="w")
            if key == "performance" and sys.platform == "win32":
                def record(lab=label):
                    nonlocal recorded_midi
                    from pages.midi_input_dialog import record_midi
                    data = record_midi(dlg)
                    if data:
                        recorded_midi = data
                        paths["performance"] = ""
                        lab.config(text=tr("已录制 MIDI"))
                ttk.Button(frame, text=tr("录制 MIDI…"), command=record).pack(anchor="w", pady=(8, 0))

        # 分支 2：原曲解析
        score_exts = "*.mid *.midi *.mxl *.musicxml *.xml *.mscz *.mscx *.png *.jpg *.jpeg *.pdf *.tif *.tiff *.bmp"
        tk.Label(score_body, text=tr("原乐谱 / MIDI"), bg=COLORS["bg"], fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", pady=(4, 8))
        score_label = tk.Label(score_body, text=tr("未选择"), bg=COLORS["bg"], fg=COLORS["text_dim"],
                               font=config.font("small"), anchor="w", wraplength=config.scaled(520), justify="left")
        score_label.pack(fill="x", pady=(0, 10))
        def choose_score():
            path = filedialog.askopenfilename(parent=dlg, title=tr("选择文件"),
                filetypes=[(tr("支持的音乐文件"), score_exts), (tr("所有文件"), "*.*")])
            if path:
                paths["score"] = path
                score_label.config(text=os.path.basename(path))
        ttk.Button(score_body, text=tr("选择文件"), command=choose_score).pack(anchor="w")

        def set_mode(next_mode):
            mode.set(next_mode)
            if next_mode == "review":
                btn_tab_review.configure(style="Accent.TButton")
                btn_tab_score.configure(style="TButton")
                desc_var.set(tr("对比参考乐谱与你的演奏文件或实时 MIDI，输出客观练习评判。"))
                score_body.pack_forget()
                review_body.pack(fill="both", expand=True)
            else:
                btn_tab_review.configure(style="TButton")
                btn_tab_score.configure(style="Accent.TButton")
                desc_var.set(tr("只上传一份原乐谱或 MIDI，无需对比，提取调性、速度、力度、踏板与分小节特征，由对方解析演奏技巧与具体情感。"))
                review_body.pack_forget()
                score_body.pack(fill="both", expand=True)

        set_mode("review")

        def start():
            cur_mode = mode.get()
            if cur_mode == "review":
                if not paths["reference"] or not (paths["performance"] or recorded_midi):
                    toast.warn(tr("请先选择参考文件和演奏文件，或录制 MIDI."))
                    return
            else:
                if not paths["score"]:
                    toast.warn(tr("请先选择原乐谱或 MIDI 文件."))
                    return
            target_pid = self.comm.pid
            target_config = self.comm.current_config()
            dlg.finish(True)
            toast.info(tr("正在分析演奏文件…") if cur_mode == "review" else tr("正在解析原曲乐谱…"))

            def work():
                tmp = ""
                try:
                    import external_software
                    import music_tools
                    import tempstore
                    ext = external_software.manager(self.comm.dir)
                    music = music_tools.manager(self.comm.dir, ext)
                    tmp = tempstore.mkdtemp("misc", prefix="comm-review-")
                    if cur_mode == "score":
                        import music_score_analyze
                        data = music_score_analyze.analyze_file(paths["score"], converter=music.convert, temp_dir=tmp)
                        prompt = music_score_analyze.build_score_analysis_prompt(data)
                        outcome = ("ok", prompt, 0, "🎼 原曲解析")
                    else:
                        def as_midi(path, name):
                            suffix = os.path.splitext(path)[1].lower()
                            if suffix in (".mid", ".midi"):
                                return path
                            out = os.path.join(tmp, name + ".mid")
                            music.convert(path, out)
                            return out
                        reference = as_midi(paths["reference"], "reference")
                        if recorded_midi:
                            from pathlib import Path
                            performance = Path(tmp, "performance.mid")
                            performance.write_bytes(recorded_midi)
                        else:
                            performance = as_midi(paths["performance"], "performance")
                        data = music.compare_midi(reference, performance)
                        data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                        session = "music:" + self.comm.persona_name()[:40] + ":" + os.path.basename(paths["reference"] or "reference")[:80]
                        bridge = getattr(self.comm, "mcp_bridge", None)
                        takeover = bool(str(getattr(config, "AI_CHAT_TAKEOVER", "") or "").strip())
                        use_host_subagent = False
                        if takeover:
                            route_mode = ""
                            if bridge and hasattr(bridge, "_subagent_routes"):
                                try:
                                    route_mode = (bridge._subagent_routes().get("music_review") or {}).get("mode", "")
                                except Exception:
                                    route_mode = ""
                            if route_mode:
                                use_host_subagent = route_mode != "external_api"
                            else:
                                rev_cid = str(getattr(self.comm.ai, "task_assign", {}).get("review") or "").strip()
                                rev_prof = getattr(self.comm.ai, "profiles", {}).get(rev_cid) if rev_cid else None
                                has_ext = bool(
                                    rev_prof and str(rev_prof.get("kind") or "") != "cli"
                                    and str(rev_prof.get("protocol") or "") not in ("cli", "device")
                                    and (str(rev_prof.get("api_key") or "").strip() or str(rev_prof.get("base_url") or "").strip())
                                )
                                use_host_subagent = not has_ext
                        if use_host_subagent:
                            review = ""
                        else:
                            review = self.comm.subagent_call(
                                "music_review", session,
                                "本次结构化演奏差异:\n" + data_json,
                                max_tokens=500, temperature=0.2, timeout=120)
                        duration = max(0, int(data.get("summary", {}).get("performance_duration_ms") or 0)) / 1000
                        if os.path.splitext(paths["performance"])[1].lower() in (".mp3", ".wav", ".flac", ".ogg"):
                            duration = max(duration, music.audio_duration(paths["performance"]))
                        if review:
                            prompt = (
                                "请结合独立评判和结构化演奏差异，以你平常的语气自然评判用户演奏，并给出简洁建议。"
                                "额外留意用户对这一首的处理意图：根据整体速度比例、起音与时值误差、漏音/多音分布及独立评判，"
                                "谨慎判断是否存在连贯且有依据的有意处理；只有能与偶发失误区分时，才自然提及你观察到的意图。"
                                "证据不足、只有零散偏差或无法区分意图与失误时，不要推测或提及演奏意图，也不要把技术误差解释成表达。\n"
                                "独立评判：\n" + str(review).strip()
                                + "\n结构化差异：\n"
                                + data_json
                            )
                        else:
                            prompt = (
                                "请先调用原生子代理 oit-music-review 对以下结构化演奏差异做客观评判，再结合其结果以你平常的语气自然评判用户演奏，并给出简洁建议。"
                                "额外留意用户对这一首的处理意图：根据整体速度比例、起音与时值误差、漏音/多音分布，"
                                "谨慎判断是否存在连贯且有依据的有意处理；证据不足时不要推测或把技术误差解释成表达。\n"
                                "结构化差异：\n"
                                + data_json
                            )
                        outcome = ("ok", prompt, 60 + duration, "🎼 演奏复盘")
                except Exception as error:
                    outcome = ("err", str(error))
                finally:
                    if tmp:
                        import shutil
                        shutil.rmtree(tmp, ignore_errors=True)
                try:
                    self.after(0, lambda: finish(outcome))
                except Exception:
                    pass

            def finish(outcome):
                if outcome[0] == "err":
                    toast.warn(tr(outcome[1]))
                else:
                    if self.comm.pid != target_pid or self.comm.current_config() != target_config:
                        toast.warn(tr("聊天对象或模型已更改，评判结果未发送."))
                        return
                    self.comm.set_music_review_draft(outcome[1], outcome[2], label=outcome[3])
                    self.refresh(force=True)

            import threading
            threading.Thread(target=work, daemon=True).start()

        ttk.Button(dlg.buttons, text=tr("开始分析"), style="Accent.TButton", command=start).pack(side="right")
        ttk.Button(dlg.buttons, text=tr("取消"), command=dlg.cancel).pack(side="right", padx=(0, 8))
        dlg.wait()

    def _clear(self):
        if not self.comm.messages:
            return
        if toast.ask(tr("清空聊天记录?"), title=tr("清空"), danger=True):
            self.comm.clear()
            self.refresh(force=True)

    # ---- share data ----
    def _toggle_share(self):
        if self.comm.share_on() or self.comm.share_asking():
            why = self.comm.share_enable(False)
        else:
            why = self.comm.toggle_request_draft("share")
        if why:
            toast.warn(tr(why))
        self.refresh(force=True)

    def _clear_package_drafts(self):
        self.comm.clear_joint_draft()
        self.comm.clear_request_draft()
        self._pending_image = ""
        self._pending_image_photo = None
        self.refresh(force=True)

    # ---- 起点平移 ----
    def _shift(self):
        """🕰 起点平移：范围由人设模板声明，明天起生效；等回复时再点即取消。"""
        c = self.comm
        if c.shift_asking():
            c.shift_cancel()
            self.refresh(force=True)
            return
        if not c.pid:
            toast.warn(tr("先选一个聊天对象."))
            return
        cur = c.shift_start()
        if cur is None:
            toast.warn(tr("这个人设没有日程文件, 不能平移起点"))
            return
        bounds = c.shift_range()
        if bounds is None:
            toast.warn(tr("起点平移模板格式错误"))
            return
        bg = COLORS["bg"]
        width = config.scaled(460)
        dlg = Modal(self.winfo_toplevel(), tr("起点平移"), width=width, height=config.scaled(300))
        wrap = width - config.scaled(60)
        tk.Label(dlg.body, text=tr("请求对方把日程的起点平移到新的时刻 ({lo} - {hi}). 对方同意后明天起生效, 今天的日程不变; "
                                   "只记在 OIT 里, 不会修改人设文件. 对方可以拒绝.", lo=comm_mod.hm_text(bounds[0]), hi=comm_mod.hm_text(bounds[1])),
                 bg=bg, fg=COLORS["text_dim"], font=config.font("small"), justify="left", anchor="w", wraplength=wrap).pack(fill="x")
        tk.Label(dlg.body, text=tr("明天的起点: {t}", t=comm_mod.hm_text(cur)), bg=bg, fg=COLORS["text"],
                 font=config.font("body"), anchor="w").pack(fill="x", pady=(10, 4))
        row = tk.Frame(dlg.body, bg=bg)
        row.pack(fill="x")
        lo_h, hi_h = 0, 23
        var_h = tk.StringVar(value=str(cur // 60))
        var_m = tk.StringVar(value=f"{cur % 60:02d}")
        ttk.Spinbox(row, from_=lo_h, to=hi_h, textvariable=var_h, width=4, wrap=False).pack(side="left")
        tk.Label(row, text=":", bg=bg, fg=COLORS["text"], font=config.font("body", bold=True)).pack(side="left", padx=4)
        minute_values = tuple(f"{m:02d}" for m in range(cur % config.COMM_SHIFT_STEP_MINUTES, 60, config.COMM_SHIFT_STEP_MINUTES))
        ttk.Spinbox(row, values=minute_values, textvariable=var_m, width=4, wrap=True, state="readonly").pack(side="left")

        def go():
            try:
                mins = int(var_h.get()) * 60 + int(var_m.get())
            except ValueError:
                toast.warn(tr("时间不对"))
                return
            why = c.shift_request(mins)
            if why:
                toast.warn(tr(why))
                return
            toast.info(tr("已向 {name} 提出请求, 等待回复", name=c.share_ai_name()))
            dlg.finish(True)

        ttk.Button(dlg.buttons, text=tr("请求"), style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(dlg.buttons, text=tr("取消"), command=lambda: dlg.finish(False)).pack(side="right", padx=(0, 8))
        dlg.update_idletasks()
        dlg._center(self.winfo_toplevel(), width, dlg.winfo_reqheight())
        dlg.wait()
        self.refresh(force=True)

    def _love_respond(self, accept: bool):
        why = self.comm.love_respond(accept)
        if why:
            toast.warn(tr(why))
        self.refresh(force=True)

    def _share_respond(self, accept: bool):
        why = self.comm.share_respond(accept)
        if why:
            toast.warn(tr(why))
        self.refresh(force=True)

    def _toggle_mute(self):
        """禁止 / 允许这个人主动发起对话 (主动发消息和追问都不发); 没选人的时候不动."""
        if self.comm.pid:
            self.comm.set_muted(not self.comm.is_muted())
            self.refresh(force=True)

    def _co_alarm(self):
        """⏰ 共时闹钟: 闹钟的时间跟随这个对象的实际起床时间, 手动选响铃的设备."""
        from .alarm_ui import open_co_alarm
        open_co_alarm(self.winfo_toplevel(), self.comm)
        self.refresh(force=True)

    def _ocr(self):
        """🖼 识字只把识别结果放入输入框; 用 📎 发送图片本身."""
        from tkinter import filedialog
        import ai_assist
        path = filedialog.askopenfilename(
            parent=self.winfo_toplevel(), title=tr("选择要识别文字的图片"),
            filetypes=[(tr("图片"), "*.png *.jpg *.jpeg *.webp *.gif"), (tr("所有文件"), "*.*")])
        if not path:
            return
        if self._tk_built:
            self.btn_ocr.config(state="disabled", text="…")
        toast.info(tr("正在识别图片上的文字…"))

        def work():
            try:
                res = ("ok", self.comm.ocr_image(path))
            except ai_assist.AIError as e:
                res = ("err", e.message)
            except Exception as e:      # noqa: BLE001
                res = ("err", type(e).__name__)
            try:
                self.after(0, lambda: done(res))
            except Exception:
                pass

        def done(res):
            if not self.winfo_exists():
                return
            if self._tk_built:
                self.btn_ocr.config(state="normal", text="🖼")
            if res[0] != "ok":
                toast.warn(tr(res[1]))
            elif not res[1].strip():
                toast.warn(tr("图片上没有识别到文字."))
            elif self._tk_built:
                cur = self.entry.get("1.0", "end-1c")
                self.entry.insert("end", ("\n" if cur.strip() else "") + res[1])
                self.entry.focus_set()
                self.entry.see("end")
                toast.success(tr("文字已放进聊天框."))
            else:
                try:
                    self.clipboard_clear()
                    self.clipboard_append(res[1])
                except Exception:
                    pass
                toast.success(tr("文字已识别并复制到剪贴板."))
        import threading
        threading.Thread(target=work, daemon=True).start()

    def _help(self):
        """帮助: 沟通页上每个小按钮是干什么的 (分两栏, 说明尽量短), 还有"无言为真"会禁止沟通的提醒."""
        width = config.scaled(780)
        dlg = Modal(self.winfo_toplevel(), tr("帮助"), width=width, height=config.scaled(400))
        bg = COLORS["bg"]
        rows = (("❓", "帮助", "打开这个说明."),
                ("↔", "反话标记", "你或角色可在一条消息正文开头或结尾加独立的 irony，系统会隐藏标记，正文不按字面理解而由语境判断实际含义；含义不一定与字面相反，也不限于表示同意。它不会撤回或修改任何同意声明。"),
                ("📚", "阅读", "选择「自己阅读」可独自打开书库；选择「发起 coread」会作为附件加入待发送内容，随下一条消息发送，待对方明确同意后才打开共读室。共读期间请在阅读网页聊天，结束后恢复沟通。手机需连接 Windows 的阅读服务。"),
                ("🛡", "同意声明", "当且仅当当前人设有同意声明时在工具栏显示。勾选表示你希望对方依据人设实施对应内容，而不只是允许；未勾选项目不会使用。你可以随时逐项撤回。"),
                ("💬", "说教", "你可以请求对方针对现实中想改变的状态、行为、习惯或语言进行说教，分条分析问题与解决方案；主题会简短记入记忆卡，实际完成改变后才移除。"),
                ("🏠", "情景房间", "沟通页为手机聊天，可随时私发给任意对象；点击 🏠 进入古早文字游戏风格的面对面情景房间，支持分人设房间、钥匙与反锁、牵手/跟随同行、位置互动，以及按音量（正常/轻语）决定谁能听见。"),
                ("👀 / 🙈", "分享数据 (share data)", "🙈 会把请求作为附件加入待发送内容，随下一条消息询问对方；同意后才打开. 👀 表示已打开，去别的页面时对方会收到那一页上你们的数据；回到沟通自动关闭. 对方也可以发邀请，点「接受」才会打开."),
                ("🔔 / 🔕", "主动发起", "🔔 = 允许这个对象主动找你, 🔕 = 禁止."),
                ("⏰ / ⏲", "共时闹钟", "⏰ = 闹钟跟随这个对象的起床时间; 响铃的设备手动选, 一次只能有一个对象."),
                ("🕰", "起点平移", "请求对方平移日程起点, 允许范围由人设模板决定, 同意后明天起生效."),
                ("📎", "图片消息", "选择图片，或在输入框按 Ctrl+V 粘贴剪贴板图片，然后随消息发送."),
                ("📷", "拍照", "使用本机摄像头拍照并预览，确认后随消息发送；手机端会打开系统相机."),
                ("🖼", "识别字体", "选一张图片，把识别出的文字放进聊天框供你编辑；用 📎 发送图片本身."),
                ("🧾", "解答图片", "开启设置中的解答图片模式后，数学、物理、化学子代理的解答会由聊天 AI 风格化，再生成一张可滑动长图."),
                ("🎼", "乐曲分析", "含「演奏复盘」（对比参考谱与演奏/录制 MIDI）和「原曲解析」（单份乐谱/MIDI 技巧与情感解析），结果作为附件交给聊天对象."),
                ("🤝", "联合行动", "邀请对方一起做一次合约: 在合约页选词条, 输入开始时间; 对方回 [Yes] 就按约开始. 有日程的人设会按自己的日程接续和结转剩余休息。"))
        area = ScrollArea(dlg.body, height=config.scaled(400), bg=bg)
        area.pack(fill="both", expand=True)
        cols = tk.Frame(area.inner, bg=bg)
        cols.pack(fill="x")
        cols.columnconfigure(0, weight=1, uniform="help")
        cols.columnconfigure(1, weight=1, uniform="help")
        half = (len(rows) + 1) // 2                                   # 左栏先排满, 剩下的放第二栏
        cell = (width - config.scaled(60)) // 2
        for i, (icon, name, text) in enumerate(rows):
            col = 0 if i < half else 1
            f = tk.Frame(cols, bg=bg)
            f.grid(row=i if col == 0 else i - half, column=col, sticky="nw", padx=(0, config.scaled(12)) if col == 0 else 0, pady=(0, 8))
            tk.Label(f, text=icon, bg=bg, fg=COLORS["text"], font=config.font("body", bold=True), width=7, anchor="nw").pack(side="left", anchor="n")
            tk.Label(f, text=tr(name) + ": " + tr(text), bg=bg, fg=COLORS["text"], font=config.font("body"), justify="left",
                     anchor="w", wraplength=cell - config.scaled(100)).pack(side="left", fill="x", expand=True)
        tk.Label(area.inner, text="⚠  " + tr("特别提醒: 「无言为真」生效时无法使用「沟通」."),
                 bg=bg, fg=COLORS["danger"], font=config.font("body", bold=True), justify="left", anchor="w",
                 wraplength=width - config.scaled(60)).pack(fill="x", pady=(6, 0))
        ttk.Button(dlg.buttons, text=tr("知道了"), style="Accent.TButton", command=lambda: dlg.finish(True)).pack(side="right")
        dlg.update_idletasks()
        dlg._center(self.winfo_toplevel(), min(width, int(dlg.winfo_screenwidth() * .9)),
                    min(dlg.winfo_reqheight(), int(dlg.winfo_screenheight() * .85)))
        dlg.wait()

    def _joint_respond(self, accept: bool):
        why = self.comm.joint_respond(accept)
        if why:
            toast.warn(tr(why))

    def _joint(self):
        """🤝 联合行动: 界面移到合约页, 选好词条再回来输入开始时间."""
        if self.on_joint:
            self.on_joint()

    def ask_joint_time(self, terms: list):
        """合约页点了"确定选择"之后: 输入开始时间 (时:分, 已经过了的算明天), 下面实时算出结束时间; 确定后打包成联合行动, 随下一条消息发出."""
        import re
        from datetime import timedelta
        import contract as C
        width = config.scaled(360)
        dlg = Modal(self.winfo_toplevel(), tr("联合行动"), width=width, height=config.scaled(260))
        bg = COLORS["bg"]
        dur = C.duration_of(C.clean_terms(terms, prereq=True))
        now = datetime.now()
        tk.Label(dlg.body, text=tr("合约开始时间 (时:分)"), bg=bg, fg=COLORS["text"], font=config.font("body", bold=True),
                 anchor="w").pack(fill="x")
        var = tk.StringVar(value=(now + timedelta(minutes=30)).strftime("%H:%M"))
        ent = tk.Entry(dlg.body, textvariable=var, font=config.font("body"), bg=COLORS["bg_card"], fg=COLORS["text"],
                       insertbackground=COLORS["text"], relief="flat", highlightthickness=1,
                       highlightbackground=COLORS["border"], highlightcolor=COLORS["accent"])
        ent.pack(fill="x", pady=(4, 8))
        lbl = tk.Label(dlg.body, text="", bg=bg, fg=COLORS["text_dim"], font=config.font("small"), anchor="w", justify="left",
                       wraplength=width - config.scaled(60))
        lbl.pack(fill="x")

        def parse():
            m = re.fullmatch(r"\s*(\d{1,2})\s*[:：]?\s*(\d{2})\s*", var.get())
            if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                return None
            t = datetime.now()
            start = t.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
            return start if start > t else start + timedelta(days=1)

        def show(*_a):
            start = parse()
            if start is None:
                cfg(lbl, text=tr("请输入 时:分, 例如 14:30"), fg=COLORS["danger"])
                return
            end = start + timedelta(seconds=dur)
            day = "" if start.date() == datetime.now().date() else tr("(明天)") + " "
            cfg(lbl, text=tr("预计 {a} - {b} (合约时长 {d})", a=day + start.strftime("%H:%M"), b=end.strftime("%H:%M"),
                             d=config.fmt_hm(dur)), fg=COLORS["text_dim"])
        var.trace_add("write", show)
        show()

        def go():
            start = parse()
            if start is None:
                return
            why = self.comm.set_joint_draft(terms, start)
            if why:
                toast.warn(tr(why))
                return
            dlg.finish(True)
            self.refresh(force=True)
            self.entry.focus_set()

        ttk.Button(dlg.buttons, text=tr("确定"), style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(dlg.buttons, text=tr("取消"), command=dlg.cancel).pack(side="right", padx=(0, 8))
        ent.bind("<Return>", lambda _e: go())
        ent.focus_set()
        ent.select_range(0, "end")
        dlg.wait()

