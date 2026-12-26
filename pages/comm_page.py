# -*- coding: utf-8 -*-
"""沟通页控制器（零 Tkinter，驱动 CommWebServer）。"""

import base64
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta

import ai_assist
import avatar as avatar_mod
import comm as comm_mod
from comm import comm_data
import config
import toast
import win32_dialogs
from config import COLORS
from i18n import tr
from . import web_modal
from .comm_voice import CommVoiceMixin
from .comm_web import CommWebServer
from .webview2_host import WebHostBase

def _message_time(m):
    """人设消息隔天才送达时显示送达时间，同日仍显示原定时间。"""
    def local_time(key):
        try:
            ms = int(m.get(key) or 0)
            return datetime.fromtimestamp(ms / 1000) if ms > 0 else None
        except (ValueError, TypeError, OverflowError, OSError):
            return None

    try:
        sent = datetime.fromisoformat(m["at"])
    except (KeyError, TypeError, ValueError):
        sent = local_time("ts")
    if m.get("role") == "ai":
        shown = local_time("shown")
        if shown and (not sent or shown.date() > sent.date()):
            sent = shown
    return sent.strftime("%H:%M") if sent else ""


def _take_camera_photo():
    """后台拍一张桌面摄像头照片，返回 PNG 字节。"""
    from camera_capture import capture
    return capture()

# 这些原因是"还没配置好", 提示之后直接带去 设置 → 沟通
NEEDS_SETUP = ("还没有选人设",)
RENDER_MAX = 80          # 打开聊天页时画最近多少条 (全部画出来要等一阵); 往上翻到顶会再接着加载更早的
LOAD_MORE = 40           # 每次往上翻到顶, 多加载多少条




class CommPage(CommVoiceMixin, WebHostBase):

    def __init__(self, master, comm, username=None, on_open_settings=None, on_joint=None, on_coread=None,
                 on_coread_end=None, on_room=None):
        super().__init__(master)
        self.comm = comm
        self.username = username or (lambda: "")
        self.on_open_settings = on_open_settings
        self.on_joint = on_joint
        self.on_coread = on_coread
        self.on_coread_end = on_coread_end
        self.on_room = on_room
        self._ver = -1
        self._blocked = ""
        self._reading_mode_flag = False
        self._wv_active = True
        self._tk_built = False
        self._web_server: CommWebServer | None = None
        self._ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self._ui_poll_job = None
        self._wv_last_status_sig = None
        self._burst_consent_open = False
        self._pending_image = ""
        self._pending_temp_files = set()
        self._camera_busy = False
        self._ocr_text = ""
        self._ocr_seq = 0
        self._ensure_webview()

    def _ensure_webview(self):
        if self._web_server is not None or self._destroyed:
            return
        self._web_server = CommWebServer(
            get_state=lambda limit: self._call_on_ui(lambda: self._build_web_state(limit)),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_web_action(body)),
            resolve_media=lambda kind, name: self._call_on_ui(lambda: self._resolve_web_media(kind, name)),
        )
        self._wv_active = True
        self._schedule_ui_poll()

    def destroy(self):
        self._on_comm_destroy()
        super().destroy()

    def _on_comm_destroy(self, _event=None):
        if self._destroyed:
            return
        self._destroyed = True
        self._visible = False
        self._wv_active = False
        if self._ui_poll_job:
            try:
                self.after_cancel(self._ui_poll_job)
            except Exception:
                pass
            self._ui_poll_job = None
        self._voice_cancel()
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass

    def _schedule_ui_poll(self):
        if self._destroyed:
            return
        self._drain_ui_queue()
        try:
            delay = 50 if getattr(self, "_visible", False) else 300
            self._ui_poll_job = self.after(delay, self._schedule_ui_poll)
        except Exception:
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
        except Exception:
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
        v_state, v_mid = self._voice_ui_state()

        msgs_out = []
        for m in sliced:
            img_name = str(m.get("img") or "").strip()
            img_path = c.chat_image_path(img_name) if img_name else ""
            img_url = ""
            if img_path and os.path.isfile(img_path):
                img_url = self._media_url("chat_img", name=img_name)
            when = _message_time(m)
            msgs_out.append({
                "id": m["id"],
                "role": m.get("role", "ai"),
                "text": m.get("text", ""),
                "time": when,
                "minute": str(m.get("at") or "")[:16],
                "img_url": img_url,
                "voice_enabled": voice_enabled,
            })

        return {
            "colors": config.web_theme_payload("comm"),
            "labels": {
                "title": tr("💬  沟通"),
                "clear": tr("清空"),
                "send": tr("发送"),
                "reading_lock": tr("正在共读，请在阅读网页里的聊天框继续沟通。"),
                "end_reading": tr("结束阅读并恢复沟通"),
            },
            "cfg_options": cfg_options,
            "cfg_current": cfg_current,
            "who_options": who_options,
            "who_current": who_current,
            "clear_ts": c.cfg.get("clear_ts", 0),
            "snapshot_ns": str(time.monotonic_ns()),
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
            "camera_busy": bool(self._camera_busy),
            "ocr_text": self._ocr_text,
            "ocr_seq": self._ocr_seq,
            "show_avatar": show_avatar,
            "me_avatar_url": me_av_url,
            "ai_avatar_url": ai_av_url,
            "ai_full_avatar_url": ai_full_url,
            "me_char": (self.username() or "我")[:1],
            "ai_char": (comm_mod.persona_title(c.persona_name())[:1] or "?"),
            "voice_enabled": voice_enabled,
            "voice_state": v_state,
            "voice_msg_id": v_mid,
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
            fd, tmp_path = tempstore.mkstemp("misc", prefix="comm-paste-", suffix=ext)
            os.close(fd)
            try:
                with open(tmp_path, "wb") as f:
                    f.write(raw)
            except OSError:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                return {"ok": False, "toast": tr("剪贴板图片保存失败"), "warn": True}
            self._pending_temp_files.add(tmp_path)
            if not self._set_pending_image(tmp_path):
                self._remove_temp_image(tmp_path)
                return {"ok": False, "state": self._build_web_state()}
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
            v_state, v_mid = self._voice_ui_state()
            return {"ok": True, "voice_state": v_state, "voice_msg_id": v_mid}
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
        self._clear_pending_image_state()
        self.refresh(force=True)
        return {"ok": True, "state": self._build_web_state()}

    # ---- 显示 ----

    def show(self):
        self._visible = True
        self.comm.set_viewing(True)
        self._ensure_webview()
        if self._web_server is not None:
            self._web_server.start()
        self.refresh(force=False)
        self._voice_start()
        self._voice_job = self.after(100, self._voice_poll)

    def hide(self):
        self._visible = False
        self._voice_cancel()
        self.comm.set_viewing(False)

    def set_reading_mode(self, enabled):
        self._reading_mode_flag = bool(enabled)
        if self._web_server is not None:
            self._web_server.notify("update")

    def _coread_respond(self, accept):
        why = self.comm.coread_offer_respond(accept)
        if why:
            toast.warn(tr(why))
        self.refresh(force=True)

    def _sync_status(self):
        c = self.comm
        blocked = c.blocked()
        text = blocked or (tr(c.error) if c.error else "")
        other, kind = c.other_status_display()
        tension = c.tension_display(config.COMM_SHOW_TENSION)
        sig = (text, other, kind, tension)
        if sig != self._wv_last_status_sig:
            self._wv_last_status_sig = sig
            if self._web_server is not None:
                self._web_server.notify("update")

    def refresh(self, force: bool = False):
        if self._destroyed:
            return
        c = self.comm
        self._sync_status()
        blocked = c.blocked()
        if force or blocked != self._blocked or c.version != self._ver:
            self._ver = c.version
            self._blocked = blocked
            if self._web_server is not None:
                self._web_server.notify("update")

    def _show_image(self, path: str):
        web_modal.show_image_modal(path, title=tr("图片"))

    def _report(self, why: str):
        toast.warn(tr(why))
        if why in NEEDS_SETUP and callable(self.on_open_settings):
            self.on_open_settings()

    def _pending_image_label(self) -> str:
        if not self._pending_image:
            return ""
        name = os.path.basename(self._pending_image)
        if name.startswith("comm-paste-"):
            return tr("📎 剪贴板图片")
        return f"📎 {name}"

    def _is_owned_temp_image(self, path: str) -> bool:
        if not path:
            return False
        return path in self._pending_temp_files

    def _remove_temp_image(self, path: str):
        if not path or not self._is_owned_temp_image(path):
            return
        self._pending_temp_files.discard(path)
        try:
            os.unlink(path)
        except OSError:
            pass

    def _clear_pending_image_state(self):
        old = self._pending_image
        self._pending_image = ""
        self._pending_image_photo = None
        self._remove_temp_image(old)

    def _clear_pending_image(self):
        self._clear_pending_image_state()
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
        old = self._pending_image
        if old and old != path:
            self._remove_temp_image(old)
        self._pending_image = path
        if self._tk_built and not getattr(self, "_destroyed", False):
            if hasattr(self, "btn_image") and self.btn_image.winfo_exists():
                self.btn_image.config(text="📎")
        self.refresh(force=True)
        if self._tk_built and not getattr(self, "_destroyed", False):
            if hasattr(self, "entry") and self.entry.winfo_exists():
                self.entry.focus_set()
        return True


    def _pick_image(self):
        path = win32_dialogs.open_file(
            title=tr("选择图片"),
            filetypes=[(tr("图片"), "*.png *.jpg *.jpeg *.webp *.gif"), (tr("所有文件"), "*.*")],
            parent=self.winfo_toplevel(),
        )
        if path:
            self._set_pending_image(path)

    def _review_performance(self):
        """乐曲分析弹窗（零 Tk）：演奏复盘或原曲解析。"""
        html = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>乐曲分析</title>
<style>
  :root { __VARS__ }
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{height:100%;background:var(--bg);color:var(--text);font-family:"Microsoft YaHei UI","Segoe UI",sans-serif;font-size:13px}
  body{display:flex;flex-direction:column;padding:16px 18px;gap:12px}
  .tabs,.row,.foot{display:flex;gap:8px;align-items:center}
  .card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:8px}
  .dim{color:var(--dim);font-size:12.5px}
  button{border:1px solid var(--border);background:var(--card);color:var(--text);border-radius:8px;padding:7px 14px;font:inherit;cursor:pointer}
  button.primary{background:var(--accent-fill);border-color:var(--accent-fill);color:var(--on-accent);font-weight:600}
  .foot{margin-top:auto;justify-content:flex-end}
</style></head><body>
  <div class="tabs">
    <button id="tRev">1. 演奏复盘</button>
    <button id="tScore">2. 原曲解析</button>
  </div>
  <div id="revBox" class="card">
    <div class="row"><button id="pickRef">选择参考谱/MIDI</button><span id="lblRef" class="dim">未选择</span></div>
    <div class="row"><button id="pickPerf">选择演奏MIDI/音频</button><button id="recPerf">录制 MIDI…</button><span id="lblPerf" class="dim">未选择</span></div>
  </div>
  <div id="scoreBox" class="card" style="display:none">
    <div class="row"><button id="pickScore">选择原乐谱/MIDI</button><span id="lblScore" class="dim">未选择</span></div>
  </div>
  <div class="foot"><button id="cancelBtn">取消</button><button class="primary" id="startBtn">开始分析</button></div>
<script>
const TOKEN=__TOKEN__;
async function post(b){return (await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})).json();}
function render(s){
  const rev=s.mode==='review';
  document.getElementById('tRev').classList.toggle('primary',rev);
  document.getElementById('tScore').classList.toggle('primary',!rev);
  document.getElementById('revBox').style.display=rev?'flex':'none';
  document.getElementById('scoreBox').style.display=rev?'none':'flex';
  document.getElementById('lblRef').textContent=s.ref_label||'未选择';
  document.getElementById('lblPerf').textContent=s.perf_label||'未选择';
  document.getElementById('lblScore').textContent=s.score_label||'未选择';
}
async function load(){const j=await (await fetch('/api/state?token='+encodeURIComponent(TOKEN))).json();if(j&&j.ok)render(j.state);}
document.getElementById('tRev').onclick=async()=>{await post({type:'mode',mode:'review'});load();};
document.getElementById('tScore').onclick=async()=>{await post({type:'mode',mode:'score'});load();};
document.getElementById('pickRef').onclick=async()=>{await post({type:'pick',key:'reference'});load();};
document.getElementById('pickPerf').onclick=async()=>{await post({type:'pick',key:'performance'});load();};
document.getElementById('recPerf').onclick=async()=>{await post({type:'record'});load();};
document.getElementById('pickScore').onclick=async()=>{await post({type:'pick',key:'score'});load();};
document.getElementById('cancelBtn').onclick=()=>post({type:'cancel'});
document.getElementById('startBtn').onclick=()=>post({type:'start'});
load();
</script></body></html>"""
        st = {"mode": "review", "reference": "", "performance": "", "score": "", "recorded": None}
        review_exts = "*.mid *.midi *.mxl *.musicxml *.xml *.mscz *.mscx *.mp3 *.wav *.flac *.ogg *.png *.jpg *.jpeg *.pdf *.tif *.tiff *.bmp"
        score_exts = "*.mid *.midi *.mxl *.musicxml *.xml *.mscz *.mscx *.png *.jpg *.jpeg *.pdf *.tif *.tiff *.bmp"

        def _state():
            return {
                "mode": st["mode"],
                "ref_label": os.path.basename(st["reference"]) if st["reference"] else "未选择",
                "perf_label": "已录制 MIDI" if st["recorded"] else (os.path.basename(st["performance"]) if st["performance"] else "未选择"),
                "score_label": os.path.basename(st["score"]) if st["score"] else "未选择",
            }

        def _run_analysis(mode_val, paths, recorded_midi, target_pid, target_cfg):
            tmp = ""
            try:
                import external_software, music_tools, tempstore
                ext = external_software.manager(self.comm.dir)
                music = music_tools.manager(self.comm.dir, ext)
                tmp = tempstore.mkdtemp("misc", prefix="comm-review-")
                if mode_val == "score":
                    import music_score_analyze
                    data = music_score_analyze.analyze_file(paths["score"], converter=music.convert, temp_dir=tmp)
                    prompt = music_score_analyze.build_score_analysis_prompt(data)
                    outcome = ("ok", prompt, 0, "原曲解析")
                else:
                    def as_midi(path, name):
                        if os.path.splitext(path)[1].lower() in (".mid", ".midi"):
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
                    review = self.comm.subagent_call("music_review", session, "本次结构化演奏差异:\n" + data_json,
                                                     max_tokens=500, temperature=0.2, timeout=120)
                    duration = max(0, int(data.get("summary", {}).get("performance_duration_ms") or 0)) / 1000
                    if os.path.splitext(paths["performance"])[1].lower() in (".mp3", ".wav", ".flac", ".ogg"):
                        duration = max(duration, music.audio_duration(paths["performance"]))
                    if review:
                        prompt = (
                            "请结合独立评判和结构化演奏差异，以你平常的语气自然评判用户演奏，并给出简洁建议。\n"
                            "独立评判：\n" + str(review).strip() + "\n结构化差异：\n" + data_json
                        )
                    else:
                        prompt = (
                            "请先调用原生子代理 oit-music-review 对以下结构化演奏差异做客观评判，再结合其结果自然评判。\n"
                            "结构化差异：\n" + data_json
                        )
                    outcome = ("ok", prompt, 60 + duration, "演奏复盘")
            except Exception as err:
                outcome = ("err", str(err))
            finally:
                if tmp:
                    import shutil
                    shutil.rmtree(tmp, ignore_errors=True)
            def _finish():
                if outcome[0] == "err":
                    toast.warn(tr(outcome[1]))
                elif self.comm.pid != target_pid or self.comm.current_config() != target_cfg:
                    toast.warn(tr("聊天对象或模型已更改，评判结果未发送。"))
                else:
                    self.comm.set_music_review_draft(outcome[1], outcome[2], label=outcome[3])
                    self.refresh(force=True)
            self.after(0, _finish)

        def _action(body, ctrl):
            t = str(body.get("type") or "")
            if t == "mode":
                st["mode"] = str(body.get("mode") or "review")
                return {"ok": True}
            if t == "pick":
                k = str(body.get("key") or "")
                exts = score_exts if k == "score" else review_exts
                fp = win32_dialogs.open_file(title=tr("选择文件"), filetypes=[(tr("支持的音乐文件"), exts), (tr("所有文件"), "*.*")])
                if fp:
                    st[k] = fp
                    if k == "performance":
                        st["recorded"] = None
                return {"ok": True}
            if t == "record":
                from pages.midi_input_dialog import record_midi
                data = record_midi(None)
                if data:
                    st["recorded"] = data
                    st["performance"] = ""
                return {"ok": True}
            if t == "cancel":
                ctrl["close"]()
                return {"ok": True}
            if t == "start":
                if st["mode"] == "review":
                    if not st["reference"] or not (st["performance"] or st["recorded"]):
                        toast.warn(tr("请先选择参考文件和演奏文件，或录制 MIDI。"))
                        return {"ok": True}
                elif not st["score"]:
                    toast.warn(tr("请先选择原乐谱或 MIDI 文件。"))
                    return {"ok": True}
                pid, cfg_id = self.comm.pid, self.comm.current_config()
                ctrl["close"]()
                toast.info(tr("正在分析演奏文件…") if st["mode"] == "review" else tr("正在解析原曲乐谱…"))
                threading.Thread(
                    target=_run_analysis,
                    args=(st["mode"], dict(st), st["recorded"], pid, cfg_id),
                    daemon=True,
                ).start()
                return {"ok": True}
            return {"ok": False}

        web_modal.open_custom_window(
            title=tr("乐曲分析"),
            html_provider=lambda tok: html.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
            get_state=_state,
            handle_action=_action,
            width=560,
            height=300,
            block=False,
            thread_name="oit-music-review-dlg",
        )

    def _clear(self):
        if not self.comm.messages:
            return
        if toast.ask(tr("清空聊天记录？"), title=tr("清空"), danger=True):
            self.comm.clear()
            self.refresh(force=True)

    def _toggle_share(self):
        why = self.comm.toggle_request_draft("share")
        if why:
            toast.warn(tr(why))
        self.refresh(force=True)

    def _clear_package_drafts(self):
        self.comm.clear_joint_draft()
        self.comm.clear_request_draft()
        self._clear_pending_image_state()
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
        if self.comm.pid:
            self.comm.set_muted(not self.comm.is_muted())
            self.refresh(force=True)

    def _co_alarm(self):
        from .alarm_ui import open_co_alarm
        open_co_alarm(self.winfo_toplevel(), self.comm)
        self.refresh(force=True)

    def _joint_respond(self, accept: bool):
        why = self.comm.joint_respond(accept)
        if why:
            toast.warn(tr(why))

    def _joint(self):
        if self.on_joint:
            self.on_joint()

    def ask_joint_time(self, terms: list):
        import contract as C
        dur = C.duration_of(C.clean_terms(terms, prereq=True))
        default_t = (datetime.now() + timedelta(minutes=30)).strftime("%H:%M")

        def _parse(s: str):
            m = re.fullmatch(r"\s*(\d{1,2})\s*[:：]?\s*(\d{2})\s*", s)
            if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                return None
            t = datetime.now()
            start = t.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
            return start if start > t else start + timedelta(days=1)

        def _validate(vals: dict) -> str:
            start = _parse(str(vals.get("start") or ""))
            return "" if start is not None else tr("请输入 时:分，例如 14:30")

        def _done(vals: dict | None):
            if not vals:
                return
            start = _parse(str(vals.get("start") or ""))
            if start is None:
                return
            why = self.comm.set_joint_draft(terms, start)
            if why:
                toast.warn(tr(why))
                return
            self.refresh(force=True)

        web_modal.run_form_modal(
            title=tr("联合行动"),
            message=tr("合约时长 {d}", d=config.fmt_hm(dur)),
            fields=[{"key": "start", "label": tr("合约开始时间 (时:分)"), "type": "text", "value": default_t}],
            validate=_validate,
            width=380,
            height=250,
            block=False,
            on_done=_done,
        )

    def _reading(self):
        """选择独自阅读或发起共读（零 Tkinter，pages.web_modal）。"""
        html = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8" /><title>阅读</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 14px; }
  body { display: flex; flex-direction: column; justify-content: center; gap: 10px; padding: 20px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 10px; padding: 11px 16px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
</style></head>
<body>
  <button id="soloBtn">自己阅读</button>
  <button id="coBtn" class="primary">发起 coread</button>
<script>
const TOKEN = __TOKEN__;
async function post(together) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ type: 'pick', together })
  });
}
document.getElementById('soloBtn').onclick = () => post(false);
document.getElementById('coBtn').onclick = () => post(true);
</script></body></html>"""

        def _action(body: dict, ctrl: dict) -> dict:
            if body.get("type") == "pick":
                together = bool(body.get("together"))
                ctrl["close"]()
                if together:
                    why = self.comm.toggle_request_draft("coread")
                    if why:
                        toast.warn(tr(why))
                    self.refresh(force=True)
                elif self.on_coread:
                    self.on_coread(together=False)
            return {"ok": True}

        web_modal.open_custom_window(
            title=tr("阅读"),
            html_provider=lambda tok: html.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: {},
            handle_action=_action,
            width=340,
            height=175,
            block=False,
            thread_name="oit-comm-reading",
        )

    def _open_burst_consent(self):
        """打开同意声明管理窗口（零 Tkinter，pages.web_modal）。"""
        if self._burst_consent_open:
            return
        c = self.comm
        items = c.burst_consent_items_for()
        if not items:
            return
        self._burst_consent_open = True
        current = c.burst_consent_state()
        rows_data = []
        for cid, (level, label) in items.items():
            if level >= 4.5:
                bg = "#301c3d" if config.THEME_DARK else "#f5ebfc"
                fg = "#d8b4fe" if config.THEME_DARK else "#7e22ce"
                badge = tr("4.5级")
            elif level >= 4:
                bg = "#381e25" if config.THEME_DARK else "#fcecef"
                fg = "#fda4af" if config.THEME_DARK else "#be123c"
                badge = tr("4级")
            elif level >= 3:
                bg = "#1d2836" if config.THEME_DARK else "#eaf2fc"
                fg = "#93c5fd" if config.THEME_DARK else "#1d4ed8"
                badge = tr("3级")
            else:
                bg = "#1d3826" if config.THEME_DARK else "#e8f5e9"
                fg = "#86efac" if config.THEME_DARK else "#15803d"
                badge = tr("2级")
            rows_data.append({
                "id": cid, "label": label, "checked": bool(current.get(cid, False)),
                "bg": bg, "fg": fg, "badge": badge, "level": level,
            })
        intro = tr("管理 {name} 的同意声明。勾选表示你希望对方依据当前人设实施对应内容，而不只是允许；取消勾选即撤回，后续回复将停止使用该项内容。", name=c.share_ai_name())
        tip = tr("提示：勾选表示你希望对方依据当前人设实施对应内容，而不只是允许；未勾选项目不会使用，已勾选项目仍受人设、关系与其他边界约束。")
        html = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8" /><title>同意声明</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13.5px; }
  body { display: flex; flex-direction: column; gap: 8px; padding: 16px 18px; }
  .tip { font-size: 12px; color: var(--dim); line-height: 1.5; }
  .list { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding: 8px;
    border: 1px solid var(--border); border-radius: 10px; background: var(--card); }
  .row { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 8px; }
  .row label { flex: 1; display: flex; align-items: center; gap: 8px; cursor: pointer; }
  .badge { font-size: 11.5px; font-weight: 700; white-space: nowrap; }
  .foot { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding-top: 6px; }
  .grp { display: flex; gap: 8px; }
  button { border: 1px solid var(--border); background: var(--card); color: var(--text);
    border-radius: 8px; padding: 7px 14px; font: inherit; cursor: pointer; }
  button.primary { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); font-weight: 600; }
</style></head>
<body>
  <div id="intro"></div>
  <div id="tip" class="tip"></div>
  <div id="list" class="list"></div>
  <div class="foot">
    <button id="allBtn">全选</button>
    <div class="grp">
      <button id="cancelBtn">取消</button>
      <button id="okBtn" class="primary">确定</button>
    </div>
  </div>
<script>
const TOKEN = __TOKEN__;
let boxes = {};
async function post(body) {
  await fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
}
fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  const s = j.state || {};
  document.getElementById('intro').textContent = s.intro || '';
  document.getElementById('tip').textContent = s.tip || '';
  const list = document.getElementById('list');
  (s.rows || []).forEach(r => {
    const row = document.createElement('div'); row.className = 'row'; row.style.background = r.bg;
    const lbl = document.createElement('label');
    const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = !!r.checked;
    boxes[r.id] = cb;
    const txt = document.createElement('span'); txt.textContent = r.label;
    lbl.append(cb, txt);
    const b = document.createElement('span'); b.className = 'badge'; b.style.color = r.fg; b.textContent = r.badge;
    row.append(lbl, b);
    list.appendChild(row);
  });
});
document.getElementById('allBtn').onclick = () => Object.values(boxes).forEach(cb => cb.checked = true);
document.getElementById('cancelBtn').onclick = () => post({ type: 'cancel' });
document.getElementById('okBtn').onclick = () => {
  const vals = {};
  Object.entries(boxes).forEach(([k, cb]) => vals[k] = !!cb.checked);
  post({ type: 'save', values: vals });
};
</script></body></html>"""

        def _action(body: dict, ctrl: dict) -> dict:
            t = str(body.get("type") or "")
            if t == "save":
                vals = body.get("values") if isinstance(body.get("values"), dict) else {}
                c.submit_burst_consent({cid: bool(vals.get(cid, False)) for cid in items})
                ctrl["close"]()
            elif t == "cancel":
                ctrl["close"]()
            return {"ok": True}

        def _cleanup():
            self._burst_consent_open = False
            self.refresh(force=True)

        web_modal.open_custom_window(
            title=tr("同意声明"),
            html_provider=lambda tok: html.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: {"intro": intro, "tip": tip, "rows": rows_data},
            handle_action=_action,
            width=600,
            height=540,
            block=False,
            on_close=_cleanup,
            thread_name="oit-comm-consent",
        )

    def _take_photo(self):
        """使用本机摄像头拍照并放入待发送附件。"""
        if getattr(self, "_destroyed", False) or self._camera_busy:
            return
        if self._pending_image:
            toast.info(tr("已有待发送图片."))
            return
        self._camera_busy = True
        if self._wv_active and self._web_server is not None:
            self._web_server.notify("update")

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
                try:
                    self.after(0, lambda: self._camera_done(path))
                except Exception:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            except Exception as error:
                message = str(error)
                try:
                    self.after(0, lambda message=message: self._camera_failed(message))
                except Exception:
                    pass

        threading.Thread(target=work, daemon=True).start()

    def _camera_done(self, path):
        self._camera_busy = False
        if getattr(self, "_destroyed", False):
            try:
                os.remove(path)
            except OSError:
                pass
            return
        self._pending_temp_files.add(path)
        if not self._set_pending_image(path):
            self._remove_temp_image(path)
            self.refresh(force=True)
        elif self._wv_active and self._web_server is not None:
            self._web_server.notify("update")

    def _camera_failed(self, message):
        self._camera_busy = False
        if getattr(self, "_destroyed", False):
            return
        toast.warn(tr(message))
        self.refresh(force=True)
        if self._wv_active and self._web_server is not None:
            self._web_server.notify("update")

    def _shift(self):
        """起点平移：范围由人设模板声明，明天起生效；等回复时再点即取消。"""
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

        def _parse_hhmm(s: str):
            m = re.fullmatch(r"\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*", s)
            if not m:
                return None
            hh, mm = int(m.group(1)), int(m.group(2))
            if not (0 <= hh <= 23 and 0 <= mm <= 59):
                return None
            return hh * 60 + mm

        def _validate(vals: dict) -> str:
            mins = _parse_hhmm(str(vals.get("time") or ""))
            return "" if mins is not None else tr("时间不对")

        def _done(vals: dict | None):
            if not vals:
                return
            mins = _parse_hhmm(str(vals.get("time") or ""))
            if mins is None:
                toast.warn(tr("时间不对"))
                return
            why = c.shift_request(mins)
            if why:
                toast.warn(tr(why))
                return
            toast.info(tr("已向 {name} 提出请求, 等待回复", name=c.share_ai_name()))
            self.refresh(force=True)

        web_modal.run_form_modal(
            title=tr("起点平移"),
            message=tr("请求对方把日程的起点平移到新的时刻 ({lo} - {hi}). 对方同意后明天起生效, 今天的日程不变; 只记在 OIT 里, 不会修改人设文件. 对方可以拒绝.",
                       lo=comm_mod.hm_text(bounds[0]), hi=comm_mod.hm_text(bounds[1])),
            fields=[{"key": "time", "label": tr("明天的起点 (时:分)"), "type": "text", "value": comm_mod.hm_text(cur)}],
            validate=_validate,
            width=440,
            height=280,
            block=False,
            on_done=_done,
        )

    def _ocr(self):
        """识字：选图片并把识别结果同步到网页输入框及剪贴板。"""
        path = win32_dialogs.open_file(
            parent=self.winfo_toplevel(),
            title=tr("选择要识别文字的图片"),
            filetypes=[(tr("图片"), "*.png *.jpg *.jpeg *.webp *.gif"), (tr("所有文件"), "*.*")],
        )
        if not path:
            return
        toast.info(tr("正在识别图片上的文字…"))

        def work():
            try:
                res = ("ok", self.comm.ocr_image(path))
            except ai_assist.AIError as e:
                res = ("err", e.message)
            except Exception as e:
                res = ("err", type(e).__name__)
            try:
                self.after(0, lambda: done(res))
            except Exception:
                pass

        def done(res):
            if getattr(self, "_destroyed", False):
                return
            if res[0] != "ok":
                toast.warn(tr(res[1]))
            elif not res[1].strip():
                toast.warn(tr("图片上没有识别到文字."))
            else:
                self._ocr_text = res[1]
                self._ocr_seq += 1
                if self._wv_active and self._web_server is not None:
                    self._web_server.notify("update")
                toast.success(tr("文字已识别."))

        threading.Thread(target=work, daemon=True).start()

    def _help(self):
        """沟通页按钮说明弹窗（零 Tkinter，pages.web_modal）。"""
        rows = [
            ("❓", "帮助", "打开这个说明."),
            ("↔", "反话标记", "你或角色可在一条消息正文开头或结尾加独立的 irony，系统会隐藏标记，正文不按字面理解而由语境判断实际含义；含义不一定与字面相反，也不限于表示同意。它不会撤回或修改任何同意声明。"),
            ("📚", "阅读", "选择「自己阅读」可独自打开书库；选择「发起 coread」会作为附件加入待发送内容，随下一条消息发送，待对方明确同意后才打开共读室。共读期间请在阅读网页聊天，结束后恢复沟通。手机需连接 Windows 的阅读服务。"),
            ("🛡", "同意声明", "当且仅当当前人设有同意声明时在工具栏显示。勾选表示你希望对方依据人设实施对应内容，而不只是允许；未勾选项目不会使用。你可以随时逐项撤回。"),
            ("💬", "说教", "你可以请求对方针对现实中想改变的状态、行为、习惯或语言进行说教，分条分析问题与解决方案。"),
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
            ("🤝", "联合行动", "邀请对方一起做一次合约: 在合约页选词条, 输入开始时间; 对方回 [Yes] 就按约开始. 有日程的人设会按自己的日程接续和结转剩余休息。"),
        ]
        html = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8" /><title>帮助</title>
<style>
  :root { __VARS__ }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif; font-size: 13px; }
  body { display: flex; flex-direction: column; gap: 10px; padding: 16px 18px; }
  .grid { flex: 1; overflow-y: auto; display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .item { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
  .hd { font-weight: 700; margin-bottom: 4px; }
  .desc { color: var(--dim); line-height: 1.5; }
  .foot { display: flex; justify-content: flex-end; }
  button { border: 1px solid var(--accent-fill); background: var(--accent-fill); color: var(--on-accent);
    border-radius: 8px; padding: 7px 18px; font: inherit; font-weight: 600; cursor: pointer; }
</style></head>
<body>
  <div id="grid" class="grid"></div>
  <div class="foot"><button id="closeBtn">关闭</button></div>
<script>
const TOKEN = __TOKEN__;
fetch('/api/state?token=' + encodeURIComponent(TOKEN)).then(r => r.json()).then(j => {
  const grid = document.getElementById('grid');
  ((j.state || {}).rows || []).forEach(([icon, name, desc]) => {
    const el = document.createElement('div'); el.className = 'item';
    const hd = document.createElement('div'); hd.className = 'hd'; hd.textContent = icon + '  ' + name;
    const tx = document.createElement('div'); tx.className = 'desc'; tx.textContent = desc;
    el.append(hd, tx); grid.appendChild(el);
  });
});
document.getElementById('closeBtn').onclick = () => fetch('/api/action?token=' + encodeURIComponent(TOKEN), {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ type: 'close' })
});
</script></body></html>"""

        web_modal.open_custom_window(
            title=tr("帮助"),
            html_provider=lambda tok: html.replace("__VARS__", web_modal.theme_css_vars()).replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: {"rows": rows},
            handle_action=lambda body, ctrl: (ctrl["close"]() if body.get("type") == "close" else None) or {"ok": True},
            width=760,
            height=480,
            block=False,
            thread_name="oit-comm-help",
        )
