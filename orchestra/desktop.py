"""独立 WebView2 宿主。通过本地消息通道通信，不打开端口。"""
import ctypes
import json
import secrets
import threading
import logging
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from win32_shell import Win32WebViewWindow
from pages.webview2_host import (_vcall, _QI_TYPE, _ADDREF_TYPE, _RELEASE_TYPE, is_webview2_available)

PTR = ctypes.c_void_p
HR = ctypes.c_long
EVENT = ctypes.WINFUNCTYPE(HR, PTR, PTR, PTR)


class Table(ctypes.Structure):
    _fields_ = [("query", _QI_TYPE), ("add", _ADDREF_TYPE), ("release", _RELEASE_TYPE), ("invoke", EVENT)]


class Listener(ctypes.Structure):
    _fields_ = [("table", ctypes.POINTER(Table))]


def document(token, view):
    def read(file):
        return Path(__file__).with_name(file).read_text("utf8")
    page = read("index.html")
    page = page.replace('<link rel="stylesheet" href="/files.css">', '')
    page = page.replace('<link rel="stylesheet" href="/rehearsal.css">', '')
    css = "\n".join((read("board.css"), read("files.css"), read("rehearsal.css")))
    csp = f"default-src 'none'; script-src 'nonce-{token}'; style-src 'unsafe-inline'; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'"
    page = page.replace('<link rel="stylesheet" href="/board.css">',
                        f'<meta http-equiv="Content-Security-Policy" content="{csp}"><style>{css}</style>')
    state = json.dumps(view).replace("<", "\\u003c")
    scripts = [f'const desktopKey="{token}",desktopView={state};']
    for file in ("board.js", "areas.js", "reader.js", "resources.js", "files.js", "knowledge.js", "advisor.js", "task_center.js", "studio.js", "rehearsal_chars.js", "rehearsal.js"):
        page = page.replace(f'<script defer src="/{file}"></script>', "")
        scripts.append(read(file))
    return page.replace("</html>", "\n".join(f'<script nonce="{token}">{code}</script>' for code in scripts)+"</html>")


def reader_document(title, text):
    """只传入文本，不向阅读窗口提供工作台令牌或消息接口。"""
    nonce = secrets.token_urlsafe()
    script = Path(__file__).with_name("reader.js").read_text("utf8")
    args = json.dumps([title, text], ensure_ascii=False).replace("<", "\\u003c")
    return (f'<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
            f'content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'; script-src \'nonce-{nonce}\'">'
            f'<body><script nonce="{nonce}">{script}\nrenderReader(document,...{args})</script></body>')


class Desktop:
    def __init__(self, hub, instance=None):
        self.instance = instance
        self.tray = None
        self.pending = []
        self.balloons = deque()
        self.balloon = self.balloon_timer = None
        self.hub = hub
        self.token = secrets.token_urlsafe()
        self.connected = False
        self.fallback = False
        self.view = hub.read("view", {})
        self.window = Win32WebViewWindow(title="Orchestra · 工作流画布", width=1300, height=860, min_width=760,
                         min_height=520, bg_hex="#f6f8f5", allow_context_menu=True, on_ready=self.ready,
                         user_data_dir=str(hub.main.folder / "WebView2"))
        self.window.protocol("WM_DELETE_WINDOW", self._on_main_close)
        hub.window = self.window
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="OrchestraUI")

    def send(self, payload, win=None):
        target = win or self.window
        ptr = getattr(target, "_wv_ptr", None)
        if ptr:
            # ICoreWebView2::PostWebMessageAsJson
            _vcall(ptr, 32, HR, ctypes.c_wchar_p)(ptr, json.dumps(payload))

    def dispatch(self, seq, request, win=None):
        target = win or self.window
        try:
            payload = dict(id=seq, data=self.hub.request(request))
        except Exception as exc:
            payload = dict(id=seq, error=str(exc)[:600])
        try:
            target.post_callback(lambda: self.send(payload, target))
        except Exception:
            pass

    def open_reader(self, msg, owner_win=None):
        title = str(msg.get("title") or "文档")[:180]
        text = msg.get("text")
        if not isinstance(text, str):
            return
        host = owner_win or self.window
        page = reader_document(title, text)
        if len(page.encode("utf-16-le")) >= 2_000_000:
            host.post_callback(lambda: self.send(dict(readerFallback=msg), host))
            return

        def run():
            try:
                # 独立消息循环，关闭阅读窗不会结束画布或办公室主线程。
                reader = Win32WebViewWindow(title=title + " · Orchestra", width=880, height=820,
                                            min_width=380, min_height=300, allow_context_menu=True,
                                            user_data_dir=str(self.hub.main.folder / "WebView2"),
                                            on_ready=lambda win: win.navigate_html(page))
                reader.run()
            except Exception:
                try:
                    host.post_callback(lambda: self.send(dict(readerFallback=msg), host))
                except Exception:
                    pass

        threading.Thread(target=run, daemon=True, name="OrchestraReader").start()

    def _on_main_close(self):
        # 通知区不可用时不隐藏到无法找回的后台。
        if self.tray and self.tray.show():
            self.hub.workflow_open = False
            self.window.withdraw()
            return
        self._quit()

    def _pending(self, routes):
        self.pending = routes
        count = len(routes)
        self.window.title_set((f'({count} 待处理) ' if count else '') + 'Orchestra · 工作流画布')
        if self.tray:
            # 最后一项答复与新交付可能在同一轮到达。清空计数时保留在途气泡的图标。
            self.tray.set_pending(count, hidden=not self.hub.workflow_open, in_flight=self.balloon is not None)

    def _open_notice(self, route):
        self._restore()
        self.send(dict(openNotice=route))

    def _tray_open(self):
        if self.pending:
            self._open_notice(self.pending[0])
        else:
            self._restore()

    def _notify(self, title, message, kind, key):
        self.window.post_callback(lambda: self._enqueue(title, message, kind, key))

    def _enqueue(self, title, message, kind, key):
        self.balloons.append((title, message, kind, key))
        self._next_balloon()

    def _next_balloon(self):
        # 同一图标的系统回调只带图标号，故一次仅允许一个在途气泡，不能用最后发出的任务覆盖点击目标。
        while self.balloons and self.balloon is None:
            title, message, kind, key = self.balloons.popleft()
            book = self.hub.deliveries
            if not book.ready(key):
                continue
            try:
                result = self.notices._show(title, message, kind, identity=key)
                book.mark(key, result)
                if result == 'submitted':
                    self.balloon = key
                    self.balloon_timer = self.window.after(30000, self._expire_balloon, key)
            except Exception:
                book.mark(key, 'failed')
                logging.exception('Orchestra 系统提醒不可用')

    def _expire_balloon(self, key):
        if self.balloon != key:
            return
        self.hub.deliveries.mark(key, 'expired')
        try:
            if self.tray:
                self.tray.expire_balloon()
        finally:
            self._release_balloon(key)

    def _release_balloon(self, key):
        if self.balloon == key:
            self.window.after_cancel(self.balloon_timer)
            self.balloon = self.balloon_timer = None
            self._next_balloon()
            if self.hub.workflow_open:
                self._hide_unused_tray()

    def _balloon_event(self, event):
        key = self.balloon
        if not key:
            return False
        if event == 0x402:  # Windows 报告展示，不等于已阅读。
            self.hub.deliveries.mark(key, 'shown')
        else:
            if event == 0x405:
                self.hub.deliveries.mark(key, 'clicked')
                self.window.post_callback(lambda: self._open_notice(dict(canvas=key[0], id=key[1])))
            self.window.post_callback(lambda: self._release_balloon(key))
        return True

    def _restore(self):
        self.window.deiconify()
        self.window.restore()
        self.window.lift()
        self.window.focus_force()
        self.hub.workflow_open = True
        self._hide_unused_tray()

    def _hide_unused_tray(self):
        if self.tray and not getattr(self, 'pending', None) and getattr(self, 'balloon', None) is None:
            self.tray.hide()

    def _quit(self):
        with self.hub.lock:
            running = bool(self.hub.jobs or self.hub.meeting_cancels or self.hub.memory_running or
                           any(s.get('resume_at') for d in self.hub.desks.values() for s in d.states.values()))
        if running:
            self._restore()
            from win32_dialogs import msg_confirm
            if not msg_confirm("仍有任务在后台运行，确定关闭 Orchestra 吗？", "Orchestra", parent=self.window):
                return
        self.window.destroy()

    def _receive_from(self, target_win, is_workflow, this, sender, args):
        text = PTR()
        try:
            # ICoreWebView2WebMessageReceivedEventArgs::get_WebMessageAsJson
            if _vcall(args, 4, HR, ctypes.POINTER(PTR))(args, ctypes.byref(text)) or not text.value:
                return 0
            msg = json.loads(ctypes.wstring_at(text))
            if not isinstance(msg, dict) or msg.get("key") != self.token:
                return 0
            if isinstance(msg.get("reader"), dict):
                self.open_reader(msg["reader"], target_win)
            elif is_workflow and "view" in msg:
                self.view = msg["view"]
                if msg.get("reload"):
                    target_win.post_callback(lambda: target_win.navigate_html(document(self.token, self.view)))
            elif "request" in msg:
                self.connected = True
                self.pool.submit(self.dispatch, msg["id"], msg["request"], target_win)
        finally:
            if text.value:
                ctypes.windll.ole32.CoTaskMemFree(text)
        return 0

    def check_ready(self):
        if not self.connected:
            from win32_dialogs import msg_confirm
            self.fallback = msg_confirm("WebView2 未能加载工作流画布。改用本机浏览器打开？",
                                        "Orchestra", parent=self.window)
            if self.fallback:
                self.window.destroy()

    def _ready_window(self, win, *, is_workflow, canvas="default"):
        def query(this, iid, ppv):
            ppv[0] = this
            return 0
        q_cb = _QI_TYPE(query)
        a_cb = _ADDREF_TYPE(lambda _: 1)
        r_cb = _RELEASE_TYPE(lambda _: 1)
        e_cb = EVENT(lambda this, sender, args: self._receive_from(win, is_workflow, this, sender, args))
        table = Table(q_cb, a_cb, r_cb, e_cb)
        listener = Listener(ctypes.pointer(table))
        win._com_refs.extend([q_cb, a_cb, r_cb, e_cb, table, listener])
        cookie = ctypes.c_int64()
        # ICoreWebView2::add_WebMessageReceived
        hr = _vcall(win._wv_ptr, 34, HR, PTR, ctypes.POINTER(ctypes.c_int64))(
            win._wv_ptr, ctypes.byref(listener), ctypes.byref(cookie))
        if is_workflow:
            win.after(15000, self.check_ready)
        if hr:
            win.navigate_html("<h2>Orchestra · 无法初始化窗口消息通道</h2>")
            return
        win.navigate_html(document(self.token, self.view))

    def ready(self, win):
        from .background import Tray
        from win32_notify import DesktopNotifications
        try:
            self.tray = Tray(win, self._tray_open, self._quit)
            self.tray.balloon_listener = self._balloon_event
        except (AttributeError, OSError):
            self.tray = None
        self.notices = DesktopNotifications(win, 'Orchestra', self.tray)
        self.hub.on_delivery = self._notify
        self.hub.on_pending = lambda routes: win.post_callback(lambda: self._pending(routes))
        self.hub.wake_idle.set()
        if self.instance:
            self.instance.watch(lambda: win.post_callback(self._restore))
        self.hub.workflow_open = True
        self._ready_window(win, is_workflow=True)

    def run(self):
        if not is_webview2_available():
            raise RuntimeError("未找到 Microsoft Edge WebView2 运行时")
        try:
            self.window.run()
            return self.fallback
        finally:
            self.hub.on_delivery = None
            self.hub.on_pending = None
            self.hub.workflow_open = False
            self.pool.shutdown(wait=False, cancel_futures=True)
            # 一次性定位只在跨画布重载时中转，不能在下次启动时重放。
            self.view.pop('openNotice', None)
            self.hub.store("view", self.view)
