"""独立 WebView2 宿主。通过本地消息通道通信，不打开端口。"""
import ctypes
import json
import secrets
import threading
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


def office_document(token, view):
    """生成主窗口加载的都市办公室首屏文档。"""
    from . import office_scene
    def read(file):
        return Path(__file__).with_name(file).read_text("utf8")
    page = read("office.html")
    css = read("office.css") + "\n" + office_scene.urban_css_bundle()
    csp = f"default-src 'none'; script-src 'nonce-{token}'; style-src 'unsafe-inline'; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'"
    page = page.replace('<link rel="stylesheet" href="/office.css">',
                        f'<meta http-equiv="Content-Security-Policy" content="{csp}"><style>{css}</style>')
    state = json.dumps(view).replace("<", "\\u003c")
    scripts = [f'const desktopKey="{token}",desktopView={state};', office_scene.urban_js_bundle()]
    for file in ("reader.js", "task_center.js", "office.js", "spaces.js"):
        page = page.replace(f'<script defer src="/{file}"></script>', "")
        scripts.append(read(file))
    return page.replace("</html>", "\n".join(f'<script nonce="{token}">{code}</script>' for code in scripts) + "</html>")


def document(token, view):
    from . import office_scene
    def read(file):
        return Path(__file__).with_name(file).read_text("utf8")
    page = read("index.html")
    page = page.replace('<link rel="stylesheet" href="/files.css">', '')
    css = "\n".join((read("board.css"), read("files.css"), office_scene.css_bundle()))
    csp = f"default-src 'none'; script-src 'nonce-{token}'; style-src 'unsafe-inline'; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'"
    page = page.replace('<link rel="stylesheet" href="/board.css">',
                        f'<meta http-equiv="Content-Security-Policy" content="{csp}"><style>{css}</style>')
    state = json.dumps(view).replace("<", "\\u003c")
    scripts = [f'const desktopKey="{token}",desktopView={state};', office_scene.js_bundle()]
    for file in ("board.js", "areas.js", "reader.js", "resources.js", "files.js", "knowledge.js", "advisor.js", "task_center.js", "studio.js"):
        page = page.replace(f'<script defer src="/{file}"></script>', "")
        scripts.append(read(file))
    return page.replace("</html>", "\n".join(f'<script nonce="{token}">{code}</script>' for code in scripts)+"</html>")


def reader_document(title, text):
    """只传入文本，不向阅读窗口提供工作台令牌或消息接口。"""
    nonce = secrets.token_urlsafe()
    script = Path(__file__).with_name("reader.js").read_text("utf8")
    args = json.dumps([title, text], ensure_ascii=False).replace("<", "\\u003c")
    return (f'<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
            f'content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'nonce-{nonce}\'">'
            f'<body><script nonce="{nonce}">{script}\nrenderReader(document,...{args})</script></body>')


class Desktop:
    def __init__(self, hub, instance=None):
        self.instance = instance
        self.tray = None
        self.hub = hub
        self.token = secrets.token_urlsafe()
        self.connected = False
        self.fallback = False
        self.view = hub.read("view", {})
        self._wf_lock = threading.Lock()
        self.workflow_win = None
        self.window = Win32WebViewWindow(title="Orchestra", width=1300, height=860, min_width=760,
                         min_height=520, bg_hex="#0d1520", allow_context_menu=True, on_ready=self.ready,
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

    def open_workflow(self, msg=None):
        target_canvas = (msg or {}).get("target_canvas") or (msg or {}).get("canvas") if isinstance(msg, dict) else ""
        if target_canvas:
            self.view = dict(self.view or {}, orchestraCanvas=str(target_canvas))
        with self._wf_lock:
            existing = self.workflow_win
            if existing is not None:
                def focus_existing():
                    try:
                        existing.deiconify()
                        existing.restore()
                        existing.lift()
                        existing.focus_force()
                        if target_canvas:
                            self.send({"selectCanvas": str(target_canvas)}, existing)
                    except Exception:
                        pass
                try:
                    existing.post_callback(focus_existing)
                    self.hub.workflow_open = True
                    self.window.post_callback(lambda: self.send({"workflowState": {"open": True}}))
                    return
                except Exception:
                    self.workflow_win = None
            self.hub.workflow_open = True

        def run_wf():
            wf = None
            try:
                wf = Win32WebViewWindow(
                    title="Orchestra · 工作流画布", width=1300, height=860,
                    min_width=760, min_height=520, bg_hex="#f6f8f5", allow_context_menu=True,
                    user_data_dir=str(self.hub.main.folder / "WebView2"),
                    on_ready=lambda win: self._ready_window(win, is_workflow=True),
                )
                with self._wf_lock:
                    self.workflow_win = wf
                wf.run()
            finally:
                with self._wf_lock:
                    if self.workflow_win is wf:
                        self.workflow_win = None
                        self.hub.workflow_open = False
                try:
                    self.window.post_callback(lambda: self.send({"workflowState": {"open": False}}))
                except Exception:
                    pass

        threading.Thread(target=run_wf, daemon=True, name="OrchestraWorkflow").start()

    def _on_main_close(self):
        # 通知区不可用时不隐藏到无法找回的后台。
        if self.tray and self.tray.show():
            self.send({'officeHidden': True})
            self.window.withdraw()
            return
        self._quit()

    def _restore(self):
        self.window.deiconify()
        self.window.restore()
        self.window.lift()
        self.window.focus_force()
        if self.tray:
            self.tray.hide()
        self.send({'officeHidden': False})

    def _quit(self):
        with self.hub.lock:
            running = bool(self.hub.jobs or self.hub.meeting_cancels or self.hub.memory_running or
                           any(s.get('resume_at') for d in self.hub.desks.values() for s in d.states.values()))
        if running:
            self._restore()
            from win32_dialogs import msg_confirm
            if not msg_confirm("仍有任务在后台运行，确定关闭 Orchestra 吗？", "Orchestra", parent=self.window):
                return
        with self._wf_lock:
            wf = self.workflow_win
            self.workflow_win = None
            self.hub.workflow_open = False
        if wf is not None:
            try:
                wf.post_callback(wf.destroy)
            except Exception:
                pass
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
            if isinstance(msg.get("openWorkflow"), dict):
                self.open_workflow(msg["openWorkflow"])
            elif isinstance(msg.get("reader"), dict):
                self.open_reader(msg["reader"], target_win)
            elif "view" in msg:
                self.view = msg["view"]
                if msg.get("reload"):
                    html_fn = document if is_workflow else office_document
                    target_win.post_callback(lambda: target_win.navigate_html(html_fn(self.token, self.view)))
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
            self.fallback = msg_confirm("WebView2 未能加载办公室画面。改用本机浏览器打开？",
                                        "Orchestra", parent=self.window)
            if self.fallback:
                self.window.destroy()

    def _ready_window(self, win, *, is_workflow=False):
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
        if not is_workflow:
            win.after(15000, self.check_ready)
        if hr:
            win.navigate_html("<h2>Orchestra · 无法初始化窗口消息通道</h2>")
            return
        html_fn = document if is_workflow else office_document
        win.navigate_html(html_fn(self.token, self.view))

    def ready(self, win):
        from .background import Tray
        try:
            self.tray = Tray(win, self._restore, self._quit)
        except (AttributeError, OSError):
            self.tray = None
        if self.instance:
            self.instance.watch(lambda: win.post_callback(self._restore))
        self._ready_window(win, is_workflow=False)

    def run(self):
        if not is_webview2_available():
            raise RuntimeError("未找到 Microsoft Edge WebView2 运行时")
        try:
            self.window.run()
            return self.fallback
        finally:
            with self._wf_lock:
                wf = self.workflow_win
                self.workflow_win = None
                self.hub.workflow_open = False
            if wf is not None:
                try:
                    wf.post_callback(wf.destroy)
                except Exception:
                    pass
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.hub.store("view", self.view)
