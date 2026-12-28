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


def document(token, view):
    from . import office_scene
    def read(file):
        return Path(__file__).with_name(file).read_text("utf8")
    page = read("index.html")
    css = read("board.css") + "\n" + office_scene.css_bundle()
    csp = f"default-src 'none'; script-src 'nonce-{token}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
    page = page.replace('<link rel="stylesheet" href="/board.css">',
                        f'<meta http-equiv="Content-Security-Policy" content="{csp}"><style>{css}</style>')
    state = json.dumps(view).replace("<", "\\u003c")
    scripts = [f'const desktopKey="{token}",desktopView={state};', office_scene.js_bundle()]
    for file in ("board.js", "areas.js", "reader.js", "studio.js"):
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
    def __init__(self, hub):
        self.hub = hub
        self.token = secrets.token_urlsafe()
        self.connected = False
        self.fallback = False
        self.view = hub.read("view", {})
        self.window = Win32WebViewWindow(title="Orchestra", width=1300, height=860, min_width=760,
                         min_height=520, bg_hex="#f6f8f5", allow_context_menu=True, on_ready=self.ready,
                         user_data_dir=str(hub.main.folder / "WebView2"))
        hub.window = self.window
        self.pool = ThreadPoolExecutor(max_workers=4,thread_name_prefix="OrchestraUI")

    def send(self, payload):
        ptr = self.window._wv_ptr
        if ptr:
            # ICoreWebView2::PostWebMessageAsJson
            _vcall(ptr,32,HR,ctypes.c_wchar_p)(ptr,json.dumps(payload))

    def dispatch(self, seq, request):
        try:
            payload = dict(id=seq, data=self.hub.request(request))
        except Exception as exc:
            payload = dict(id=seq, error=str(exc)[:600])
        self.window.post_callback(lambda:self.send(payload))

    def open_reader(self, msg):
        title = str(msg.get("title") or "文档")[:180]
        text = msg.get("text")
        if not isinstance(text, str):
            return
        page = reader_document(title, text)
        if len(page.encode("utf-16-le")) >= 2_000_000:
            self.send(dict(readerFallback=msg))
            return

        def run():
            try:
                # 独立消息循环，关闭阅读窗不会结束画布线程。
                reader = Win32WebViewWindow(title=title + " · Orchestra", width=880, height=820,
                                            min_width=380, min_height=300, allow_context_menu=True,
                                            user_data_dir=str(self.hub.main.folder / "WebView2"),
                                            on_ready=lambda win: win.navigate_html(page))
                reader.run()
            except Exception:
                self.window.post_callback(lambda: self.send(dict(readerFallback=msg)))

        threading.Thread(target=run, daemon=True, name="OrchestraReader").start()

    def receive(self, this, sender, args):
        text = PTR()
        try:
            # ICoreWebView2WebMessageReceivedEventArgs::get_WebMessageAsJson
            if _vcall(args,4,HR,ctypes.POINTER(PTR))(args,ctypes.byref(text)) or not text.value:
                return 0
            msg = json.loads(ctypes.wstring_at(text))
            if not isinstance(msg,dict) or msg.get("key") != self.token:
                return 0
            if isinstance(msg.get("reader"), dict):
                self.open_reader(msg["reader"])
            elif "view" in msg:
                self.view = msg["view"]
                if msg.get("reload"):
                    self.window.post_callback(lambda:self.window.navigate_html(document(self.token,self.view)))
            elif "request" in msg:
                self.connected = True
                self.pool.submit(self.dispatch,msg["id"],msg["request"])
        finally:
            if text.value:
                ctypes.windll.ole32.CoTaskMemFree(text)
        return 0

    def check_ready(self):
        if not self.connected:
            from win32_dialogs import msg_confirm
            self.fallback = msg_confirm("WebView2 未能加载画布。改用本机浏览器打开？",
                                        "Orchestra", parent=self.window)
            if self.fallback:
                self.window.destroy()

    def ready(self, win):
        def query(this, iid, ppv):
            ppv[0] = this
            return 0
        table = Table(_QI_TYPE(query),_ADDREF_TYPE(lambda _:1),_RELEASE_TYPE(lambda _:1),EVENT(self.receive))
        listener = Listener(ctypes.pointer(table))
        win._com_refs.extend([table,listener])
        cookie = ctypes.c_int64()
        # ICoreWebView2::add_WebMessageReceived
        hr = _vcall(win._wv_ptr,34,HR,PTR,ctypes.POINTER(ctypes.c_int64))(
            win._wv_ptr,ctypes.byref(listener),ctypes.byref(cookie))
        win.after(15000,self.check_ready)
        if hr:
            win.navigate_html("<h2>Orchestra · 无法初始化窗口消息通道</h2>")
            return
        win.navigate_html(document(self.token,self.view))

    def run(self):
        if not is_webview2_available():
            raise RuntimeError("未找到 Microsoft Edge WebView2 运行时")
        try:
            self.window.run()
            return self.fallback
        finally:
            self.pool.shutdown(wait=False,cancel_futures=True)
            self.hub.store("view",self.view)
