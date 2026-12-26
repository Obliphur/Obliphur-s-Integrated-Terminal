

import sys
import tkinter as tk
from tkinter import ttk

import config
import ui_motion
from i18n import tr


_RUNTIME = {
    "root": None,
    "toasts": [],
    "queue": [],
    "notices": [],
    "recording": None,
    "fog": None,          # () -> bool: 黑雾中. 黑雾时普通提示 (info/success/warn) 一律显示为 [???] (违规记录用 error, 不遮)
    "web_toast": None,    # 零 Tk 宿主下的 toast 回调 (text, kind, timeout)
    "web_ask": None,      # 零 Tk 宿主下的确认框回调 (message, title, ok_text, cancel_text, danger) -> bool
    "web_notice": None,   # 零 Tk 宿主下的提醒窗回调
}


def set_web_sink(*, toast_fn=None, ask_fn=None, notice_fn=None):
    """注册零 Tkinter 宿主（如 Win32WebViewWindow / UnifiedWebShell）的消息与弹窗接收器。"""
    _RUNTIME["web_toast"] = toast_fn
    _RUNTIME["web_ask"] = ask_fn
    _RUNTIME["web_notice"] = notice_fn

FOG_TEXT = "[???]"
MAX_QUEUE = 8


def set_fog(fn):
    """注入"现在是不是黑雾"的判断 (黑雾: 合约期间看不到各种提示, MECHANICS 18.3)."""
    _RUNTIME["fog"] = fn


def _fogged() -> bool:
    fn = _RUNTIME["fog"]
    try:
        return bool(fn and fn())
    except Exception:
        return False

KIND_STYLE = {
    "info": ("accent", 4200),
    "success": ("success", 4200),
    "warn": ("warn", 6500),
    "error": ("danger", 9000),
}
MAX_VISIBLE = 3
TOAST_W = 380
PAD = 18
GAP = 8


def font_of(size_key: str, bold: bool = False):
    return config.font(size_key, bold)


def bind_root(root):
    _RUNTIME["root"] = root


def _root():
    return _RUNTIME["root"]


def _work_area(ref_widget=None) -> tuple[int, int, int, int]:
    """获取参考窗口（或光标）所在显示器的工作区 (left, top, right, bottom)，扣除任务栏。"""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            u32 = ctypes.windll.user32
            hmon = None
            if ref_widget is not None:
                try:
                    if ref_widget.winfo_exists():
                        hwnd = int(ref_widget.winfo_id())
                        if hwnd:
                            u32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
                            u32.GetAncestor.restype = wintypes.HWND
                            root_hwnd = u32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT = 2
                            u32.IsIconic.argtypes = (wintypes.HWND,)
                            u32.IsIconic.restype = wintypes.BOOL
                            if not u32.IsIconic(root_hwnd):
                                u32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
                                u32.MonitorFromWindow.restype = wintypes.HMONITOR
                                hmon = u32.MonitorFromWindow(root_hwnd, 2)  # MONITOR_DEFAULTTONEAREST
                except Exception:
                    hmon = None
            if not hmon:
                pt = wintypes.POINT()
                u32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
                u32.GetCursorPos.restype = wintypes.BOOL
                if u32.GetCursorPos(ctypes.byref(pt)):
                    u32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
                    u32.MonitorFromPoint.restype = wintypes.HMONITOR
                    hmon = u32.MonitorFromPoint(pt, 2)
            if hmon:
                info = _MONITORINFO()
                info.cbSize = ctypes.sizeof(_MONITORINFO)
                u32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO))
                u32.GetMonitorInfoW.restype = wintypes.BOOL
                if u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    rc = info.rcWork
                    if rc.right > rc.left and rc.bottom > rc.top:
                        return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
            rect = wintypes.RECT()
            if u32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
                if rect.right > rect.left and rect.bottom > rect.top:
                    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        except Exception:
            pass
    w_ref = ref_widget or _root()
    if w_ref is not None:
        try:
            return 0, 0, int(w_ref.winfo_screenwidth()), int(w_ref.winfo_screenheight())
        except Exception:
            pass
    return 0, 0, 1920, 1080


def _clamp_to_work_area(x: int, y: int, w: int, h: int, ref_widget=None) -> tuple[int, int]:
    """将窗口坐标钳制在所在显示器的工作区内。"""
    left, top, right, bottom = _work_area(ref_widget)
    x = max(left, min(int(x), max(left, right - int(w))))
    y = max(top, min(int(y), max(top, bottom - int(h))))
    return x, y


class Toast(tk.Toplevel):
    def __init__(self, master, text: str, kind: str = "info", timeout: int = None):
        super().__init__(master, bg=config.COLORS["bg"])
        color_key, default_ms = KIND_STYLE.get(kind, KIND_STYLE["info"])
        accent = config.COLORS.get(color_key, config.COLORS["accent"])
        self._alive = True
        self._text = text
        self._kind = kind
        self._ms = timeout if timeout is not None else default_ms

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        ui_motion.fade_in(self, .97)

        outer = tk.Frame(self, bg=accent, bd=0, highlightthickness=0)
        outer.pack(fill="both", expand=True)
        inner = tk.Frame(outer, bg=config.COLORS["bg_card"])
        inner.pack(fill="both", expand=True, padx=config.scaled(2), pady=config.scaled(2))

        lbl = tk.Label(
            inner, text=text, bg=config.COLORS["bg_card"], fg=config.COLORS["text"],
            font=font_of("small"), justify="left", anchor="w",
            wraplength=config.scaled(TOAST_W - 2 * PAD)
        )
        lbl.pack(fill="x", padx=config.scaled(PAD), pady=config.scaled(12))

        for w in (self, outer, inner, lbl):
            w.bind("<Button-1>", lambda e: self.close())

        self._reposition()
        self.after(self._ms, self.close)

    def _reposition(self):
        root = _root()
        if root is None:
            return
        try:
            self.update_idletasks()
            w = max(config.scaled(TOAST_W), self.winfo_reqwidth())
            h = self.winfo_reqheight()
            left, top, right, bottom = _work_area(root)
            pad = config.scaled(PAD)
            toasts = _RUNTIME["toasts"]
            index = toasts.index(self) if self in toasts else 0
            gap = config.scaled(GAP)
            below = 0
            for other in toasts[:index]:
                try:
                    oh = other.winfo_reqheight() or h
                except Exception:
                    oh = h
                below += oh + gap
            x = max(left, right - w - pad)
            y = max(top + pad, bottom - pad - h - below)
            y = min(y, max(top, bottom - h - pad))
            self.geometry(f"{w}x{h}{x:+d}{y:+d}")
        except Exception:
            pass

    def close(self):
        if not self._alive:
            return
        self._alive = False
        try:
            if self in _RUNTIME["toasts"]:
                _RUNTIME["toasts"].remove(self)
            self.destroy()
        except Exception:
            pass
        _restack()
        _drain()


def _restack():
    for t in list(_RUNTIME["toasts"]):
        t._reposition()


def _drain():
    while _RUNTIME["queue"] and len(_RUNTIME["toasts"]) < MAX_VISIBLE:
        text, kind, timeout = _RUNTIME["queue"].pop(0)
        _show_now(text, kind, timeout)


def _show_now(text: str, kind: str, timeout):
    root = _root()
    if root is None:

        _record(text, kind)
        return
    try:
        if not root.winfo_exists():
            _record(text, kind)
            return
        t = Toast(root, text, kind, timeout)
        _RUNTIME["toasts"].append(t)
        _restack()
    except Exception:
        _record(text, kind)


def _record(text: str, kind: str):
    if _RUNTIME["recording"] is not None:
        _RUNTIME["recording"].append((kind, text))


def toast(text, kind: str = "info", timeout=None, clear: bool = False):
    """clear: 词条自己的提示 (支援短缺, 未知变量), 黑雾也不遮."""
    text = str(text)
    _record(text, kind)
    if kind != "error" and not clear and _fogged():      # 黑雾: 遮住除违规记录 (error) 和词条提示外的所有提示
        text = FOG_TEXT
    if _RUNTIME["web_toast"] is not None:
        try:
            _RUNTIME["web_toast"](text, kind, timeout)
            return None
        except Exception:
            pass
    # 对当前可见与排队消息按 (kind, text) 去重，避免短时间刷屏堆叠
    if any(getattr(t, "_alive", False) and getattr(t, "_kind", None) == kind and getattr(t, "_text", None) == text
           for t in _RUNTIME["toasts"]):
        return None
    if any(q_kind == kind and q_text == text for q_text, q_kind, _ in _RUNTIME["queue"]):
        return None
    if len(_RUNTIME["toasts"]) >= MAX_VISIBLE:
        q = _RUNTIME["queue"]
        if len(q) >= MAX_QUEUE:
            del q[:len(q) - MAX_QUEUE + 1]
        q.append((text, kind, timeout))
        return None
    _show_now(text, kind, timeout)
    return None


def info(text, timeout=None, clear=False):
    return toast(text, "info", timeout, clear)


def success(text, timeout=None, clear=False):
    return toast(text, "success", timeout, clear)


def warn(text, timeout=None, clear=False):
    return toast(text, "warn", timeout, clear)


def error(text, timeout=None):
    return toast(text, "error", timeout)



class Confirm(tk.Toplevel):
    def __init__(self, master, title: str, message: str,
                 ok_text: str = None, cancel_text: str = None, danger: bool = False):
        super().__init__(master, bg=config.COLORS["bg"])
        self.result = False
        self.title(title if master is None else "")
        self.transient(master)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda e: self._cancel())
        if not danger:
            self.bind("<Return>", lambda e: self._ok())

        body = tk.Frame(self, bg=config.COLORS["bg"])
        body.pack(fill="both", expand=True, padx=config.scaled(20), pady=config.scaled(16))

        tk.Label(
            body, text=title, bg=config.COLORS["bg"], fg=config.COLORS["text"],
            font=font_of("h2", bold=True), anchor="w"
        ).pack(anchor="w", pady=(0, config.scaled(8)))

        tk.Label(
            body, text=message, bg=config.COLORS["bg"], fg=config.COLORS["text"],
            font=font_of("body"), justify="left", anchor="w",
            wraplength=config.scaled(520)
        ).pack(anchor="w", fill="x")

        btns = tk.Frame(self, bg=config.COLORS["bg"])
        btns.pack(fill="x", padx=config.scaled(20), pady=(0, config.scaled(16)))
        ttk.Button(
            btns, text=ok_text or tr("确定"),
            style="Danger.TButton" if danger else "Accent.TButton", command=self._ok
        ).pack(side="right")
        cancel_btn = ttk.Button(
            btns, text=cancel_text or tr("取消"), command=self._cancel
        )
        cancel_btn.pack(side="right", padx=(0, config.scaled(8)))

        ui_motion.fade_in(self)
        self._center(master)
        try:
            self.grab_set()
            if danger:
                cancel_btn.focus_set()
            else:
                self.focus_force()
        except Exception:
            pass

    def _center(self, master):
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        try:
            px, py = master.winfo_rootx(), master.winfo_rooty()
            pw, ph = master.winfo_width(), master.winfo_height()
            x = px + max(0, (pw - w) // 2)
            y = py + max(0, (ph - h) // 3)
        except Exception:
            left, top, right, bottom = _work_area(self)
            x = left + max(0, (right - left - w) // 2)
            y = top + max(0, (bottom - top - h) // 3)
        x, y = _clamp_to_work_area(x, y, w, h, master or self)
        self.geometry(f"{w}x{h}{x:+d}{y:+d}")

    def _ok(self):
        self.result = True
        self.destroy()

    def _cancel(self):
        self.result = False
        self.destroy()

    def wait(self) -> bool:
        self.wait_window(self)
        return bool(self.result)


def ask(message, title: str = None, ok_text: str = None,
        cancel_text: str = None, danger: bool = False) -> bool:
    root = _root()
    title = title or tr("提示")
    _record(f"[ask] {title}: {message}", "ask")
    if _RUNTIME["web_ask"] is not None:
        try:
            return bool(_RUNTIME["web_ask"](message, title, ok_text, cancel_text, danger))
        except Exception:
            return False
    if root is None:
        return False
    if not hasattr(root, "tk"):
        import win32_dialogs
        return win32_dialogs.msg_confirm(message, title=title, danger=danger, parent=root)
    dlg = None
    try:
        if not root.winfo_exists():
            return False
        dlg = Confirm(root, title, message, ok_text, cancel_text, danger)
        return dlg.wait()
    except Exception:
        if dlg is not None:
            try:
                dlg.destroy()
            except Exception:
                pass
        return False



class Notice(tk.Toplevel):
    """只能手动关闭的提醒窗: 不会自动消失, 点窗口本身也不会关, 只能点按钮或右上角 ✕.

    置顶但不抢占输入 (不 grab), 不妨碍继续操作主窗口.
    buttons: [(文字, 回调或 None, 是否强调)], 点任何一个按钮都会先关闭窗口再执行回调.
    options: [(键, 文字, 默认勾选)] 显示成一列勾选框; 点任何按钮时先把 {键: 是否勾选} 交给 on_options
    (点 ✕ 关掉时不交).
    hint: 正文下面多一行半透明的小字 (颜色往背景色靠, Tk 没有真正的透明字)."""

    def __init__(self, master, title: str, message: str, buttons=None, options=None, on_options=None, hint=None):
        super().__init__(master, bg=config.COLORS["bg"],
                         highlightbackground=config.COLORS["accent"], highlightthickness=2)
        self._alive = True
        self.title(title)
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())

        body = tk.Frame(self, bg=config.COLORS["bg"])
        body.pack(fill="both", expand=True, padx=config.scaled(22), pady=config.scaled(18))
        tk.Label(
            body, text=title, bg=config.COLORS["bg"], fg=config.COLORS["text"],
            font=font_of("h2", bold=True), anchor="w"
        ).pack(anchor="w", pady=(0, config.scaled(8)))
        self.lbl = tk.Label(
            body, text=message, bg=config.COLORS["bg"], fg=config.COLORS["text"],
            font=font_of("body"), justify="left", anchor="w",
            wraplength=config.scaled(440)
        )
        self.lbl.pack(anchor="w", fill="x")
        if hint:
            tk.Label(body, text=hint, bg=config.COLORS["bg"], fg=_fade(config.COLORS["text"], config.COLORS["bg"], 0.5),
                     font=font_of("small"), justify="left", anchor="w",
                     wraplength=config.scaled(440)).pack(anchor="w", fill="x", pady=(config.scaled(8), 0))
        self._opts = {}
        self._on_options = on_options
        if options:
            box = tk.Frame(body, bg=config.COLORS["bg"])
            box.pack(anchor="w", fill="x", pady=(config.scaled(12), 0))
            for key, text, default in options:
                var = tk.BooleanVar(value=bool(default))
                tk.Checkbutton(box, text=text, variable=var, bg=config.COLORS["bg"],
                               fg=config.COLORS["text"], activebackground=config.COLORS["bg"],
                               selectcolor=config.COLORS["bg_card"], font=font_of("body"),
                               anchor="w").pack(anchor="w")
                self._opts[key] = var

        btns = tk.Frame(self, bg=config.COLORS["bg"])
        btns.pack(fill="x", padx=config.scaled(22), pady=(0, config.scaled(18)))
        btn_specs = list(buttons or [(tr("知道了"), None, True)])
        accent_cb = None
        has_accent = False
        for _text, cb, accent in btn_specs:
            if accent and not has_accent:
                has_accent = True
                accent_cb = cb
        for text, cb, accent in reversed(btn_specs):
            ttk.Button(btns, text=text, style="Accent.TButton" if accent else "TButton",
                       command=lambda c=cb: self._press(c)).pack(
                side="right", padx=(config.scaled(8), 0))
        if has_accent:
            self.bind("<Return>", lambda e, c=accent_cb: self._press(c))

        # 追踪存活的 Notice，用于阶梯错位排布，避免多弹窗完全重合盖死
        _RUNTIME["notices"] = [n for n in _RUNTIME["notices"] if n.alive()]
        self._stack_index = len(_RUNTIME["notices"])
        _RUNTIME["notices"].append(self)

        ui_motion.fade_in(self)
        self._place(master)

    def _place(self, master):
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        left, top, right, bottom = _work_area(master or self)
        step = config.scaled(28)
        offset = (self._stack_index % 6) * step
        x = left + max(0, (right - left - w) // 2) + offset
        y = top + max(0, (bottom - top - h) // 3) + offset
        x, y = _clamp_to_work_area(x, y, w, h, master or self)
        self.geometry(f"{w}x{h}{x:+d}{y:+d}")

    def _press(self, cb):
        values = {k: bool(v.get()) for k, v in self._opts.items()}
        self.close()
        if self._on_options and values:
            self._on_options(values)
        if cb:
            cb()

    def alive(self) -> bool:
        try:
            return self._alive and bool(self.winfo_exists())
        except Exception:
            return False

    def close(self):
        if not self._alive:
            return
        self._alive = False
        if self in _RUNTIME["notices"]:
            try:
                _RUNTIME["notices"].remove(self)
            except ValueError:
                pass
        try:
            self.destroy()
        except Exception:
            pass


def _fade(c1: str, c2: str, k: float) -> str:
    """c1 和 c2 按 k : (1 - k) 混合; 不是 #RRGGBB 时原样返回 c1."""
    try:
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
        return "#%02x%02x%02x" % tuple(round(x * k + y * (1 - k)) for x, y in zip(a, b))
    except (ValueError, TypeError, IndexError):
        return c1


def notice(title: str, message: str, buttons=None, options=None, on_options=None, hint=None):
    """弹出一个只能手动关闭的提醒窗, 返回窗口对象 (没有主窗口时返回 None). hint: 正文下面半透明的一行小字."""
    root = _root()
    _record(f"[notice] {title}: {message}" + (f"\n{hint}" if hint else ""), "notice")
    if _RUNTIME["web_notice"] is not None:
        try:
            return _RUNTIME["web_notice"](title, message, buttons, options, on_options, hint)
        except Exception:
            return None
    if root is None:
        return None
    if not hasattr(root, "tk"):
        import win32_dialogs
        win32_dialogs.msg_info(f"{message}" + (f"\n{hint}" if hint else ""), title=title, parent=root)
        return None
    try:
        if not root.winfo_exists():
            return None
        return Notice(root, title, message, buttons, options, on_options, hint)
    except Exception:
        return None


class NamePrompt(tk.Toplevel):
    """填写用户名的窗口: 填好按"确定"或回车提交，允许关闭或取消（返回空字符串）。"""

    def __init__(self, master, title: str, message: str, on_done, limit: int = 24):
        super().__init__(master, bg=config.COLORS["bg"],
                         highlightbackground=config.COLORS["accent"], highlightthickness=2)
        self._on_done = on_done
        self._limit = limit
        self._finished = False
        self.result = ""
        self.title(title)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda e: self._cancel())

        body = tk.Frame(self, bg=config.COLORS["bg"])
        body.pack(fill="both", expand=True, padx=config.scaled(22), pady=config.scaled(18))
        tk.Label(
            body, text=title, bg=config.COLORS["bg"], fg=config.COLORS["text"],
            font=font_of("h2", bold=True), anchor="w"
        ).pack(anchor="w", pady=(0, config.scaled(8)))
        tk.Label(
            body, text=message, bg=config.COLORS["bg"], fg=config.COLORS["text"],
            font=font_of("body"), justify="left", anchor="w",
            wraplength=config.scaled(440)
        ).pack(anchor="w", fill="x")
        self.var = tk.StringVar()
        self.entry = ttk.Entry(body, textvariable=self.var, font=font_of("body"), width=30)
        self.entry.pack(anchor="w", fill="x", pady=(config.scaled(12), 0))
        self.entry.bind("<Return>", lambda e: self._ok())

        btns = tk.Frame(self, bg=config.COLORS["bg"])
        btns.pack(fill="x", padx=config.scaled(22), pady=(0, config.scaled(18)))
        self.btn = ttk.Button(btns, text=tr("确定"), style="Accent.TButton", command=self._ok,
                              state="disabled")
        self.btn.pack(side="right")
        ttk.Button(btns, text=tr("取消"), command=self._cancel).pack(
            side="right", padx=(0, config.scaled(8)))
        self.var.trace_add("write", lambda *_: self._changed())
        ui_motion.fade_in(self)
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        left, top, right, bottom = _work_area(master or self)
        x = left + max(0, (right - left - w) // 2)
        y = top + max(0, (bottom - top - h) // 3)
        x, y = _clamp_to_work_area(x, y, w, h, master or self)
        self.geometry(f"{w}x{h}{x:+d}{y:+d}")
        try:
            self.lift()
            self.entry.focus_force()
        except Exception:
            pass

    def _changed(self):
        text = self.var.get()
        if len(text) > self._limit:
            text = text[:self._limit]
            self.var.set(text)         # 写回时不会再触发这个回调
        self.btn.config(state="normal" if text.strip() else "disabled")

    def _finish(self, name: str):
        if self._finished:
            return
        self._finished = True
        self.result = name
        try:
            self.destroy()
        except Exception:
            pass
        if callable(self._on_done):
            self._on_done(name)

    def _ok(self):
        name = self.var.get().strip()
        if not name:
            return
        self._finish(name)

    def _cancel(self):
        self._finish("")


def prompt_name(title: str, message: str, on_done, limit: int = 24):
    """弹出填写用户名的窗口，返回窗口对象（没有主窗口时返回 None）。"""
    root = _root()
    _record(f"[name] {title}: {message}", "notice")
    if root is None:
        return None
    try:
        if not root.winfo_exists():
            return None
        return NamePrompt(root, title, message, on_done, limit)
    except Exception:
        return None


def start_recording():
    _RUNTIME["recording"] = []
    return _RUNTIME["recording"]


def stop_recording():
    out = _RUNTIME["recording"] or []
    _RUNTIME["recording"] = None
    return out


def messages():
    return list(_RUNTIME["recording"] or [])


def close_all():
    for t in list(_RUNTIME["toasts"]):
        t.close()



showinfo = info
showwarning = warn
showerror = error
