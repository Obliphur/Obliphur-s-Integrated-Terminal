# -*- coding: utf-8 -*-
"""通用页面 WebView2 外壳。

现有页面的业务逻辑仍由 Tk 页面对象持有；这里把它的控件树投影到本地
HTML，并把网页操作安全地调度回 Tk 主线程。这样页面可以统一使用计时器 /
沟通页的 WebView2 体验，同时在没有 WebView2 时保留原来的界面。
"""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable

import config
import contract as C
from config import COLORS
from i18n import tr
from .contract_page import marks, palette as contract_palette, term_desc, term_short
from .ui_perf import measure
from .webview2_host import call_on_ui, LocalWebServer, WebView2Host, is_webview2_available


def _blend_hex(fg: str, bg: str, ratio: float = 0.45) -> str:
    try:
        a = fg.lstrip("#")
        b = bg.lstrip("#")
        if len(a) == 6 and len(b) == 6:
            r = int(int(a[0:2], 16) * (1 - ratio) + int(b[0:2], 16) * ratio)
            g = int(int(a[2:4], 16) * (1 - ratio) + int(b[2:4], 16) * ratio)
            bl = int(int(a[4:6], 16) * (1 - ratio) + int(b[4:6], 16) * ratio)
            return f"#{r:02x}{g:02x}{bl:02x}"
    except Exception:
        pass
    return fg


def _text(widget) -> str:
    for key in ("text", "label"):
        try:
            value = widget.cget(key)
            if value is not None:
                return str(value)
        except Exception:
            pass
    return ""


_FONT_CACHE: dict[object, tuple[int, bool]] = {}


def _font_info(widget) -> tuple[int, bool]:
    try:
        f = widget.cget("font")
        if not f:
            return (0, False)
        key = str(f)
        cached = _FONT_CACHE.get(key)
        if cached is not None:
            return cached
        actual = tkfont.Font(font=f).actual()
        res = (abs(int(actual.get("size", 0))), str(actual.get("weight", "")).lower() == "bold")
        _FONT_CACHE[key] = res
        return res
    except Exception:
        return (0, False)


def _cget_str(widget, key: str) -> str:
    try:
        v = widget.cget(key)
        return str(v) if v is not None else ""
    except Exception:
        return ""


class WebPageAdapter(tk.Frame):
    """把一个已有页面适配成 WebView2 页面。

    ``builder`` 接收一个隐藏的 Tk 容器并返回原页面对象。所有原页面方法
    和属性通过代理继续暴露给 app，避免迁移期间破坏状态机和自检。
    """

    def __init__(self, master, builder: Callable[[tk.Frame], object], title: str = ""):
        super().__init__(master, bg=COLORS["bg"])
        object.__setattr__(self, "_web_adapter_ready", False)
        self._destroyed = False
        self._visible = False
        self._title = title
        self._use_webview = is_webview2_available()
        self._native_host = tk.Frame(self, bg=COLORS["bg"])
        self._native_host.place(x=0, y=0, relwidth=1, relheight=1)
        self._delegate = builder(self._native_host)
        self._model_page = callable(getattr(self._delegate, "web_model", None))
        if self._model_page:
            self._delegate.set_web_mode(self._use_webview)
        try:
            self._delegate.pack(fill="both", expand=True)
        except Exception:
            try:
                self._delegate.grid(row=0, column=0, sticky="nsew")
            except Exception:
                pass
        self._wv_show_job = None
        self._notify_job = None
        self._wv_started = False
        self._wv_host: WebView2Host | None = None
        self._wv_loading: tk.Label | None = None
        self._web_server: LocalWebServer | None = None
        self._control_map: dict[str, object] = {}
        self._revision = 0
        if hasattr(self._delegate, "on_chart_changed"):
            self._delegate.on_chart_changed = self.notify_changed
        self.bind("<Destroy>", self._on_destroy, add="+")
        if self._use_webview:
            self._build_webview()
        object.__setattr__(self, "_web_adapter_ready", True)

    def __getattr__(self, name):
        delegate = self.__dict__.get("_delegate")
        if delegate is not None:
            return getattr(delegate, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name.startswith("_") or not self.__dict__.get("_web_adapter_ready"):
            object.__setattr__(self, name, value)
            return
        delegate = self.__dict__.get("_delegate")
        if delegate is not None and hasattr(delegate, name):
            setattr(delegate, name, value)
        else:
            object.__setattr__(self, name, value)

    @staticmethod
    def _colors():
        return {
            "bg": COLORS.get("bg", ""),
            "bg_card": COLORS.get("bg_card", ""),
            "border": COLORS.get("border", ""),
            "text": COLORS.get("text", ""),
            "text_dim": COLORS.get("text_dim", ""),
            "accent": COLORS.get("accent", ""),
            "accent_hover": COLORS.get("accent_hover", ""),
            "accent_fill": COLORS.get("accent_fill", COLORS.get("accent", "")),
            "on_accent_fill": COLORS.get("on_accent_fill", COLORS.get("on_accent", "#ffffff")),
            "danger": COLORS.get("danger", ""),
            "warn": COLORS.get("warn", ""),
            "success": COLORS.get("success", ""),
            "danger_bg": COLORS.get("danger_bg", ""),
        }

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _GENERIC_HTML.replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: self._call_on_ui(self._build_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_action(body)),
            thread_name="oit-page-web",
        )
        self._wv_host = WebView2Host(self, bg=COLORS["bg"], on_ready=self._on_webview_ready,
                                     on_error=self._fallback_to_tk)
        self._wv_host.pack(fill="both", expand=True)
        self._wv_loading = tk.Label(self, text=tr("正在加载网页界面…"), bg=COLORS["bg"],
                                    fg=COLORS["text_dim"], font=config.font("body"))
        self._wv_loading.place(relx=0.5, rely=0.5, anchor="center")

    def _start_webview_after_show(self):
        self._wv_show_job = None
        if self._destroyed or not self._visible or not self._use_webview:
            return
        if self._wv_host is None or self._web_server is None:
            return
        if not self._wv_started:
            self._wv_started = True
            self._web_server.start()
            self._wv_host.lift()
            self._wv_host.start(self._web_server.url)
        else:
            self._wv_host.lift()
            self._wv_host.sync_bounds()
        self._wv_host.set_visible(True)
        self.after(40, self._sync_webview_visible)
        self._notify()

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

    def _sync_webview_visible(self):
        if self._destroyed or not self._use_webview or self._wv_host is None:
            return
        self._wv_host.sync_bounds()
        self._wv_host.set_visible(self._visible)
        if self._visible:
            self._wv_host.notify_parent_moved()

    def _fallback_to_tk(self, _reason=""):
        if self._destroyed or not self._use_webview:
            return
        self._use_webview = False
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
            self._web_server.stop()
            self._web_server = None
        if self._model_page:
            self._delegate.set_web_mode(False)
        self._native_host.pack(fill="both", expand=True)
        try:
            self._delegate.show()
        except Exception:
            try:
                self._delegate.refresh()
            except Exception:
                pass

    def show(self):
        self._visible = True
        try:
            self._delegate.show()
        except AttributeError:
            try:
                self._delegate.refresh()
            except Exception:
                pass
        if self._use_webview:
            if self._wv_show_job:
                try:
                    self.after_cancel(self._wv_show_job)
                except tk.TclError:
                    pass
            if self._wv_started and self._wv_host is not None:
                self._wv_host.lift()
                self._wv_host.sync_bounds()
                self._wv_host.set_visible(True)
                self._notify()
            else:
                self._wv_show_job = self.after_idle(self._start_webview_after_show)
                self._notify()

    def hide(self):
        self._visible = False
        if hasattr(self._delegate, "on_chart_changed"):
            self._delegate.hide()
        if self._wv_show_job:
            try:
                self.after_cancel(self._wv_show_job)
            except tk.TclError:
                pass
            self._wv_show_job = None
        if self._wv_host is not None:
            self._wv_host.set_visible(False)

    def refresh(self, *args, **kwargs):
        result = self._delegate.refresh(*args, **kwargs)
        self._notify()
        return result

    def notify_changed(self):
        """外部直接更新了 Tk 控件时，通知可见的网页重新取值。"""
        if self._visible:
            self._notify()

    def _notify(self):
        if not self._visible or self._web_server is None or self._destroyed:
            return
        if self._notify_job is not None:
            return
        try:
            self._notify_job = self.after(50, self._flush_notify)
        except tk.TclError:
            self._notify_job = None

    def _flush_notify(self):
        self._notify_job = None
        if self._visible and self._web_server is not None and not self._destroyed:
            self._web_server.notify("update")

    def _call_on_ui(self, fn):
        return call_on_ui(self, self, fn)

    @staticmethod
    def _layout_info(children):
        sides = set()
        grid_cols = set()
        grid_rows = set()
        mgrs = set()
        for ch in children:
            try:
                mgr = ch.winfo_manager()
                if mgr:
                    mgrs.add(mgr)
                if mgr == "pack":
                    sides.add(ch.pack_info().get("side", "top"))
                elif mgr == "grid":
                    info = ch.grid_info()
                    grid_cols.add(int(info.get("column", 0)))
                    grid_rows.add(int(info.get("row", 0)))
            except Exception:
                pass
        if grid_cols and (len(grid_cols) > 1 or len(grid_rows) > 1):
            return ("grid", max(grid_cols) + 1)
        if sides and sides.issubset({"left", "right"}):
            return ("row", 0)
        if mgrs == {"place"} and len(children) > 1:
            return ("row", 0)
        return ("col", 0)

    @staticmethod
    def _canvas_svg(canvas):
        # 仅缓存主动标记失效的统计图；其它画布仍实时读取。
        cached = getattr(canvas, "_chart_svg", None)
        if cached is not None:
            return cached
        try:
            items = canvas.find_all()
        except Exception:
            return None
        if not items:
            return None
        try:
            w = max(int(canvas.winfo_width()), int(float(canvas.cget("width") or 0)), 1)
            h = max(int(canvas.winfo_height()), int(float(canvas.cget("height") or 0)), 1)
        except Exception:
            w, h = 200, 120
        shapes = []
        chart = hasattr(canvas, "_chart_svg")
        for iid in (items if chart else items[:600]):
            try:
                t = canvas.type(iid)
                coords = [round(float(x), 1) for x in canvas.coords(iid)]
                if not coords:
                    continue
                if t == "rectangle" and len(coords) >= 4:
                    shapes.append({
                        "t": "rect", "x": min(coords[0], coords[2]), "y": min(coords[1], coords[3]),
                        "w": abs(coords[2] - coords[0]), "h": abs(coords[3] - coords[1]),
                        "fill": _cget_str(canvas, "bg") if canvas.itemcget(iid, "fill") == "" else canvas.itemcget(iid, "fill"),
                        "stroke": canvas.itemcget(iid, "outline"),
                        "no_fill": canvas.itemcget(iid, "fill") == "",
                    })
                elif t == "oval" and len(coords) >= 4:
                    shapes.append({
                        "t": "oval", "cx": (coords[0] + coords[2]) / 2, "cy": (coords[1] + coords[3]) / 2,
                        "rx": abs(coords[2] - coords[0]) / 2, "ry": abs(coords[3] - coords[1]) / 2,
                        "fill": canvas.itemcget(iid, "fill"), "stroke": canvas.itemcget(iid, "outline"),
                    })
                elif t == "arc" and len(coords) >= 4:
                    shapes.append({
                        "t": "arc", "cx": (coords[0] + coords[2]) / 2, "cy": (coords[1] + coords[3]) / 2,
                        "rx": abs(coords[2] - coords[0]) / 2, "ry": abs(coords[3] - coords[1]) / 2,
                        "start": float(canvas.itemcget(iid, "start") or 0),
                        "extent": float(canvas.itemcget(iid, "extent") or 90),
                        "style": str(canvas.itemcget(iid, "style") or "pieslice"),
                        "fill": canvas.itemcget(iid, "fill"), "stroke": canvas.itemcget(iid, "outline"),
                    })
                elif t == "line" and len(coords) >= 4:
                    shapes.append({
                        "t": "line", "pts": coords,
                        "stroke": canvas.itemcget(iid, "fill"),
                        "sw": canvas.itemcget(iid, "width"),
                    })
                elif t == "polygon" and len(coords) >= 6:
                    shapes.append({
                        "t": "poly", "pts": coords,
                        "fill": canvas.itemcget(iid, "fill"), "stroke": canvas.itemcget(iid, "outline"),
                    })
                elif t == "text" and len(coords) >= 2:
                    shapes.append({
                        "t": "text", "x": coords[0], "y": coords[1],
                        "text": canvas.itemcget(iid, "text"),
                        "fill": canvas.itemcget(iid, "fill"),
                        "anchor": canvas.itemcget(iid, "anchor"),
                    })
            except Exception:
                continue
        if not shapes:
            return None
        result = {"w": w, "h": h, "bg": _cget_str(canvas, "bg"), "shapes": shapes}
        if chart:
            canvas._chart_svg = result
        return result

    def _walk(self, widget, path="0", parent_bg=""):
        self._control_map[path] = widget
        kind = widget.winfo_class().lower()
        if kind.startswith("t"):
            kind = kind[1:]
        if kind == "scrollbar":
            return {"id": path, "kind": "skip", "text": "", "children": []}
        try:
            if kind == "label" and widget.bind("<Button-1>"):
                kind = "button"
        except Exception:
            pass

        bg = _cget_str(widget, "bg")
        fg = _cget_str(widget, "fg")
        style_name = _cget_str(widget, "style")
        size, bold = _font_info(widget)
        is_card = False
        border_col = ""
        if kind in ("frame", "labelframe"):
            try:
                ht = int(widget.cget("highlightthickness") or 0)
            except Exception:
                ht = 0
            if ht > 0:
                is_card = True
                border_col = _cget_str(widget, "highlightbackground")
            elif bg and bg == COLORS.get("bg_card") and parent_bg != bg:
                is_card = True

        node = {
            "id": path,
            "kind": kind,
            "text": _text(widget),
            "children": [],
        }
        try:
            if widget.winfo_manager() == "grid":
                gi = widget.grid_info()
                node["gr"] = int(gi.get("row", 0))
                node["gc"] = int(gi.get("column", 0))
                cs = int(gi.get("columnspan", 1))
                if cs > 1:
                    node["gcs"] = cs
        except Exception:
            pass

        if is_card:
            node["card"] = True
            if bg and bg.startswith("#"):
                node["bg"] = bg
            if border_col and border_col.startswith("#"):
                node["border"] = border_col
        if fg and fg.startswith("#"):
            node["fg"] = fg
        if bg and bg.startswith("#") and kind in ("button", "label"):
            node["bg"] = bg
        if kind == "label":
            anc = _cget_str(widget, "anchor")
            if anc == "center":
                try:
                    mgr = widget.winfo_manager()
                    p_anc = widget.pack_info().get("anchor", "center") if mgr == "pack" else "center"
                except Exception:
                    p_anc = "center"
                if p_anc == "center":
                    node["align"] = "center"
            elif anc == "e":
                node["align"] = "right"
        if style_name:
            if "Accent" in style_name:
                node["variant"] = "accent"
            elif "Danger" in style_name:
                node["variant"] = "danger"
        if size:
            node["size"] = size
        if bold:
            node["bold"] = True

        if kind == "text":
            try:
                node["value"] = widget.get("1.0", "end-1c")
                node["disabled"] = str(widget.cget("state")) == "disabled"
            except Exception:
                node["value"] = ""
        elif kind == "progressbar":
            try:
                node["value"] = float(widget.cget("value") or 0)
                node["max"] = float(widget.cget("maximum") or 100)
            except Exception:
                node["value"], node["max"] = 0.0, 100.0
        elif kind in ("entry", "spinbox", "combobox"):
            try:
                node["value"] = widget.get()
            except Exception:
                node["value"] = ""
            if kind == "combobox":
                try:
                    node["options"] = list(widget.cget("values"))
                except Exception:
                    node["options"] = []
        elif kind == "treeview":
            try:
                node["rows"] = self._tree_rows(widget)
            except Exception:
                node["rows"] = []
        elif kind in ("checkbutton", "radiobutton"):
            try:
                var_name = widget.cget("variable")
                if var_name:
                    val = widget.tk.globalgetvar(var_name)
                    if kind == "radiobutton":
                        node["checked"] = str(val) == str(widget.cget("value"))
                    else:
                        node["checked"] = bool(int(val)) if str(val).isdigit() else bool(val)
            except Exception:
                pass

        if kind in ("button", "checkbutton", "radiobutton", "entry", "spinbox", "combobox", "scale"):
            try:
                node["disabled"] = "disabled" in widget.state()
            except Exception:
                try:
                    node["disabled"] = str(widget.cget("state")) == "disabled"
                except Exception:
                    node["disabled"] = False

        try:
            all_children = widget.winfo_children()
            if kind == "canvas":
                raw_children = list(all_children)
            else:
                raw_children = [ch for ch in all_children if ch.winfo_manager()]
        except Exception:
            raw_children = []

        if kind == "canvas" and not raw_children:
            svg = self._canvas_svg(widget)
            if svg:
                node["svg"] = svg

        if raw_children:
            layout, cols = self._layout_info(raw_children)
            if layout != "col":
                node["layout"] = layout
            if cols:
                node["cols"] = cols

        # 隐藏前面的兄弟节点时，后面的输入框仍须保留原来的身份。
        for child in raw_children:
            child_node = self._walk(child, str(child), bg or parent_bg)
            if child_node.get("kind") == "skip":
                continue
            if child_node.get("text") or child_node.get("children") or child_node.get("svg") or child_node.get("kind") in (
                    "button", "checkbutton", "radiobutton", "entry", "spinbox", "combobox", "text",
                    "treeview", "separator", "progressbar"):
                node["children"].append(child_node)
        return node

    def _tree_rows(self, tree):
        out = []
        for iid in tree.get_children(""):
            vals = tree.item(iid)
            out.append({"text": vals.get("text", ""), "values": list(vals.get("values", ()))})
        return out[:200]

    def _build_state(self):
        stage = "model" if self._model_page else "tree"
        with measure(f"web.{stage}.{type(self._delegate).__name__}"):
            self._revision += 1
            if self._model_page:
                return {"model": self._delegate.web_model(), "colors": self._colors(),
                        "revision": self._revision, "profile": config.dev_mode_enabled()}
            self._control_map = {}
            root = self._walk(self._delegate, "0", COLORS.get("bg", ""))
            return {"title": self._title, "colors": self._colors(), "tree": root,
                    "revision": self._revision, "profile": config.dev_mode_enabled()}

    def _handle_action(self, body):
        path = str(body.get("id") or "")
        if self._model_page:
            if body.get("type") != "invoke" or not self._delegate.web_action(path):
                return {"ok": False, "error": "unknown_control"}
            return {"ok": True, "state": self._build_state()}
        widget = self._control_map.get(path)
        if widget is None:
            return {"ok": False, "error": "unknown_control"}
        kind = widget.winfo_class().lower()
        if kind.startswith("t"):
            kind = kind[1:]
        try:
            if body.get("type") == "set" and kind in ("entry", "spinbox", "combobox", "text"):
                value = str(body.get("value") or "")
                if kind == "combobox":
                    widget.set(value)
                    widget.event_generate("<<ComboboxSelected>>")
                elif kind == "text":
                    widget.delete("1.0", "end")
                    widget.insert("1.0", value)
                    widget.event_generate("<FocusOut>")
                else:
                    widget.delete(0, "end")
                    widget.insert(0, value)
                    widget.event_generate("<Return>")
            elif hasattr(widget, "invoke"):
                widget.invoke()
            else:
                widget.event_generate("<Button-1>")
            # 同步操作直接返回新状态；下拉框可能延迟提交，保留合并后的二次通知。
            if kind == "combobox":
                self._notify()
            return {"ok": True, "state": self._build_state()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "state": self._build_state()}

    def _on_destroy(self, event=None):
        if event is not None and event.widget is not self:
            return
        self._destroyed = True
        for attr in ("_wv_show_job", "_notify_job"):
            job = getattr(self, attr, None)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        if self._wv_host is not None:
            try:
                self._wv_host.close()
            except Exception:
                pass
        if self._web_server is not None:
            self._web_server.stop()


class ContractWebPageAdapter(WebPageAdapter):
    """合约专用网页：保留起源 / 都市之意两套词条板视觉和交互。"""

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _CONTRACT_HTML.replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: self._call_on_ui(self._build_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_action(body)),
            thread_name="oit-contract-web",
        )
        self._wv_host = WebView2Host(self, bg=COLORS["bg"], on_ready=self._on_webview_ready,
                                     on_error=self._fallback_to_tk)
        self._wv_host.pack(fill="both", expand=True)
        self._wv_loading = tk.Label(self, text=tr("正在加载合约界面…"), bg=COLORS["bg"],
                                    fg=COLORS["text_dim"], font=config.contract_font("body"))
        self._wv_loading.place(relx=0.5, rely=0.5, anchor="center")

    @staticmethod
    def _label(widget, default=""):
        try:
            return str(widget.cget("text") or default)
        except Exception:
            return default

    def _build_state(self):
        d = self._delegate
        p = d.P
        state = {
            "theme": d.theme,
            "colors": {k: p.get(k, COLORS.get(k, "")) for k in (
                "bg", "text", "dim", "line", "board", "band", "band_text", "band_dim",
                "tile", "tile_text", "tile_rim", "tile_on", "tile_on_text", "tile_on_rim",
                "tile_off", "tile_off_text", "tile_off_rim", "tile_rand", "tile_rand_text",
                "tile_rand_rim", "tile_ban", "tile_ban_text", "tile_ban_rim", "sel", "sel_text",
                "sel_dim", "bar", "start", "start_hover", "start_text", "start_off",
                "start_off_text", "clear", "clear_hover", "clear_text", "danger", "idle",
                "live", "live_rim", "hint", "nav", "nav_off", "badge_hi", "badge_hi_text",
                "badge_lo", "badge_lo_text")},
            "title": tr("⚔  合约"), "brand": p.get("brand", ""),
            "tag": tr(p.get("tag_name", "")), "page": d.page + 1, "page_count": d._page_count(),
            "combo_page": d._on_combo_page(), "tiles": [], "cols": 1, "rows": 1,
            "combos": [], "selected": [],
            "level": self._label(d.lbl_level, "0"), "info": self._label(d.lbl_info),
            "state": tr("合约进行中") if d.c.active else self._label(d.lbl_state), "left": self._label(d.lbl_left),
            "viol": self._label(d.lbl_viol), "live": self._label(d.lbl_live),
            "idle": self._label(d.lbl_idle), "last": self._label(d.lbl_last),
            "block": "" if d.c.active or not d.lbl_block.winfo_manager() else self._label(d.lbl_block),
            "rules": [self._label(x) for x in d.lbl_rules],
            "active": bool(d.c.active), "button": self._label(d.btn_end if d.c.active else d.btn_start),
            "button_disabled": bool(getattr(d, "_start_off", False)) and not d.c.active,
            "invite": bool(d._inv_on()),
            "accept_label": tr("接受"), "reject_label": tr("拒绝"),
            "rec_text": self._label(d.lbl_rec),
            "stop_rec": bool(d.btn_stop_rec.winfo_manager()),
            "stop_rec_label": tr("■ 终止录像"),
        }
        if d._on_combo_page():
            for combo, st in d._combos():
                state["combos"].append({
                    "id": combo["id"], "name": tr(combo["name"]), "state": st,
                    "need": " · ".join(tr(C.req_name(r)) for r in combo["reqs"]),
                    "desc": d._combo_desc(combo), "color": d._combo_color(combo),
                })
        else:
            a, b = d.pages[d.page]
            max_col = 1
            max_row = 1
            for tid, _g, lv, _n, _desc, _x in C.TERMS:
                col, row = C.LAYOUT[tid]
                if not a <= col < b:
                    continue
                c_idx = col - a
                max_col = max(max_col, c_idx + 1)
                max_row = max(max_row, row + 1)
                st = d._tile_state.get(tid, (("tile", "tile_text", "tile_rim"), ""))[0]
                state["tiles"].append({
                    "id": tid, "level": lv, "mark": marks(lv), "name": term_short(tid),
                    "desc": term_desc(tid), "col": c_idx, "row": row,
                    "fill": p.get(st[0], p["tile"]),
                    "fg": p.get(st[1], p["tile_text"]), "rim": p.get(st[2], p["tile_rim"]),
                })
            state["cols"] = max_col
            state["rows"] = max_row
        for lv, text, void, rand, tid in d._rows(d._selected()):
            state["selected"].append({
                "level": lv, "mark": marks(lv) or "—", "text": text, "void": void,
                "rand": bool(rand), "tid": tid,
            })
        return state

    def _handle_action(self, body):
        d = self._delegate
        typ = str(body.get("type") or "")
        try:
            if typ == "tile":
                d._click(str(body.get("id") or ""))
            elif typ == "flip":
                d._flip(int(body.get("step") or 0))
            elif typ == "clear":
                d._clear()
            elif typ == "start":
                d._start()
            elif typ == "end" and d.on_abandon:
                d.on_abandon()
            elif typ == "respond":
                d._respond(bool(body.get("accept")))
            elif typ == "stop_rec" and d.on_stop_screen:
                d.on_stop_screen()
            elif typ == "selected" and body.get("tid"):
                if d.on_close_rand and body.get("rand"):
                    d.on_close_rand(body["tid"])
                elif d.on_lift_ban:
                    d.on_lift_ban(body["tid"])
            else:
                return {"ok": False, "error": "unknown_action"}
            self.after_idle(self._notify)
            return {"ok": True, "state": self._build_state()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "state": self._build_state()}


class WebSidebar:
    """左侧导航的 WebView2 版本，Tk 导航保留为无运行时降级。"""

    def __init__(self, master, labels: dict[str, str], order_get: Callable[[], list[str]],
                 current_get: Callable[[], str], on_select: Callable[[str], None],
                 on_reorder: Callable[[str, str | None], Any] | None = None):
        self.master = master
        self.labels = labels
        self.order_get = order_get
        self.current_get = current_get
        self.on_select = on_select
        self.on_reorder = on_reorder
        self._nav_revision = 0
        self._destroyed = False
        self._visible = False
        self._host = None
        self._server = None
        self._nav_job = None
        self._use_webview = is_webview2_available()
        if self._use_webview:
            self._server = LocalWebServer(
                html_provider=lambda tok: _SIDEBAR_HTML.replace("__TOKEN__", json.dumps(tok)),
                get_state=lambda: self._call_on_ui(self._state),
                handle_action=lambda body: self._call_on_ui(lambda: self._action(body)),
                thread_name="oit-sidebar-web",
            )
            self._host = WebView2Host(master, bg=COLORS["bg_card"], on_ready=self._ready,
                                      on_error=lambda _reason: self.fallback())
            self._host.place(x=0, y=0, relwidth=1, relheight=1)

    def _call_on_ui(self, fn):
        return call_on_ui(self, self.master, fn)

    @property
    def enabled(self):
        return self._use_webview

    def start(self):
        if not self.enabled or self._host is None or self._server is None:
            return
        self._server.start()
        self._host.start(self._server.url)
        self._host.set_visible(self._visible)
        self.notify()

    def show(self):
        self._visible = True
        if self._host:
            self._host.set_visible(True)
        self.notify()

    def hide(self):
        self._visible = False
        if self._host:
            self._host.set_visible(False)

    def notify(self):
        if self._visible and self._server and not self._destroyed and self._nav_job is None:
            self._nav_job = self.master.after_idle(self._flush_nav)

    def _flush_nav(self):
        self._nav_job = None
        if self._visible and self._server and not self._destroyed:
            self._server.notify("update")

    def _state(self):
        self._nav_revision += 1
        current = self.current_get()
        look = "settings" if current == "ach" else ("comm" if current == "room" else current)
        P = contract_palette()
        on_contract = current == "contract" and bool(P.get("side"))
        side_bg = P["side"] if on_contract else COLORS["bg_card"]
        text_fg = P["side_text"] if on_contract else COLORS["text"]
        dim_fg = _blend_hex(text_fg, side_bg, 0.45)
        active_bg = P["side_on"] if on_contract else COLORS.get("accent_fill", COLORS["accent"])
        active_fg = P["side_on_text"] if on_contract else COLORS.get("on_accent_fill", COLORS.get("on_accent", "#ffffff"))
        hover_bg = P["side_hover"] if on_contract else COLORS["border"]
        divider_bg = P["side_rim"] if on_contract else COLORS["text_dim"]
        accent_fg = P.get("line", COLORS["accent"]) if on_contract else COLORS["accent"]
        nav_font = config.font("nav")
        nav_size = max(13, round(int(nav_font[1]) * 1.35)) if isinstance(nav_font, (tuple, list)) and len(nav_font) > 1 else 15

        order = []
        divider_at = None
        for x in self.order_get():
            if x == "__divider__":
                divider_at = len(order)
            elif x in self.labels:
                order.append(x)
        if divider_at is None:
            divider_at = len(order)

        return {
            "colors": {
                "side_bg": side_bg,
                "side_text": text_fg,
                "side_dim": dim_fg,
                "side_active_bg": active_bg,
                "side_active_fg": active_fg,
                "side_hover": hover_bg,
                "side_divider": divider_bg,
                "side_accent": accent_fg,
            },
            "font_size": nav_size,
            "divider_at": divider_at,
            "items": [{"key": k, "label": self.labels[k], "dim": i >= divider_at} for i, k in enumerate(order)],
            "current": look,
            "revision": self._nav_revision,
        }

    def _action(self, body):
        body = body or {}
        if body.get("type") == "reorder":
            key = str(body.get("key") or "")
            raw_before = body.get("before")
            before = str(raw_before) if raw_before else None
            valid_key = key == "__divider__" or key in self.labels
            valid_before = before is None or before == "__divider__" or before in self.labels
            if not valid_key or not valid_before or before == key:
                return {"ok": False, "error": "invalid_reorder"}
            if callable(self.on_reorder):
                self.on_reorder(key, before)
            return {"ok": True, "state": self._state()}
        key = str(body.get("key") or "")
        if key not in self.labels:
            return {"ok": False, "error": "unknown_page"}
        self.on_select(key)
        return {"ok": True, "state": self._state()}

    def _ready(self):
        if self._host:
            self._host.set_visible(self._visible)

    def fallback(self):
        self._use_webview = False
        if self._host:
            try:
                self._host.close()
                self._host.destroy()
            except Exception:
                pass
            self._host = None
        if self._server:
            self._server.stop()
            self._server = None

    def destroy(self):
        self._destroyed = True
        if self._nav_job:
            try:
                self.master.after_cancel(self._nav_job)
            except tk.TclError:
                pass
        if self._host:
            try:
                self._host.close()
            except Exception:
                pass
        if self._server:
            self._server.stop()


_SIDEBAR_HTML = r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>
:root{--side-bg:#f8f9fa;--side-text:#1e293b;--side-dim:#64748b;--side-active-bg:#2563eb;--side-active-fg:#ffffff;--side-hover:#e2e8f0;--side-divider:#64748b;--side-accent:#2563eb;--nav-size:13px}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow-x:hidden;overflow-y:auto;background:var(--side-bg);color:var(--side-text);font:var(--nav-size) "Microsoft YaHei UI","Segoe UI",system-ui,sans-serif;user-select:none}
body::-webkit-scrollbar{width:5px}
body::-webkit-scrollbar-thumb{background:var(--side-hover);border-radius:3px}
body.is-dragging,body.is-dragging *{cursor:move !important}
.nav{position:relative;min-height:100%;padding:14px 0 10px 0;display:flex;flex-direction:column;gap:2px}
.item{width:100%;border:0;border-radius:0;background:transparent;color:var(--side-text);padding:11px 14px;text-align:left;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:inherit;line-height:1.25;transition:background-color .1s ease,color .1s ease;touch-action:none}
.item:hover{background:var(--side-hover)}
.item.dim{color:var(--side-dim)}
.item.active,.item.dim.active,.item.active:hover{background:transparent;color:var(--side-active-fg);font-weight:600}
.item{position:relative;z-index:1}
.nav-mark{position:absolute;inset:0 0 auto;pointer-events:none;background:var(--side-active-bg)}
html[data-oit-motion] .nav-mark.ready{transition:transform 155ms cubic-bezier(.2,.8,.2,1)}
html:not([data-oit-motion]) .item{transition:none}
.divider-wrap{width:100%;height:12px;display:flex;align-items:center;padding:0 10px;cursor:ns-resize;touch-action:none}
.divider{width:100%;height:2px;background:var(--side-divider);pointer-events:none}
.nav-entry.dragging{opacity:.6;outline:1px solid var(--side-accent)}
.drop-indicator{position:absolute;left:2px;right:2px;height:2px;background:var(--side-accent);pointer-events:none;display:none;z-index:10}
</style></head><body><div class="nav" id="nav"></div><script>
const TOKEN=__TOKEN__;const $=id=>document.getElementById(id);
let drag=null,pendingState=null;
function css(c,sz){for(const[k,v]of Object.entries(c||{})){if(v)document.documentElement.style.setProperty('--'+k.replaceAll('_','-'),v)}if(sz)document.documentElement.style.setProperty('--nav-size',sz+'px')}
async function postAction(payload){try{const r=await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const j=await r.json();if(j&&j.state){pendingState=null;render(j.state)}else if(pendingState){const s=pendingState;pendingState=null;render(s)}}catch(e){if(pendingState){const s=pendingState;pendingState=null;render(s)}}}
let selecting=false,queuedKey=null,navRevision=0,layoutSig='';
function highlight(key){
  const mark=$('navMark');
  if(!mark)return;
  let active=null;
  for(const b of $('nav').querySelectorAll('button.item')){
    const selected=b.dataset.key===key;
    b.classList.toggle('active',selected);
    if(selected){active=b;b.setAttribute('aria-current','page')}else b.removeAttribute('aria-current');
  }
  mark.hidden=!active;
  if(active){
    mark.style.height=active.offsetHeight+'px';
    mark.style.transform='translateY('+active.offsetTop+'px)';
    if(!mark.classList.contains('ready'))requestAnimationFrame(()=>mark.classList.add('ready'));
  }
}
async function selectPage(key){
  queuedKey=key;
  highlight(key);
  if(selecting)return;
  selecting=true;
  try{
    while(queuedKey!==null){
      const target=queuedKey;queuedKey=null;
      await postAction({type:'select',key:target});
    }
  }finally{
    selecting=false;
    if(pendingState){const s=pendingState;pendingState=null;render(s)}else load();
  }
}
function reorderItem(key,before){return postAction({type:'reorder',key,before})}
function cleanupDrag(){if(!drag)return;drag.el.classList.remove('dragging');document.body.classList.remove('is-dragging');const ind=$('dropIndicator');if(ind)ind.style.display='none';try{if(drag.el.hasPointerCapture&&drag.el.hasPointerCapture(drag.pointerId))drag.el.releasePointerCapture(drag.pointerId)}catch(e){}drag=null}
function attachDrag(el,key){
  el.addEventListener('pointerdown',e=>{
    if(e.button!==0)return;
    drag={key,el,pointerId:e.pointerId,startY:e.clientY,dragging:false,before:null};
    try{el.setPointerCapture(e.pointerId)}catch(err){}
  });
  el.addEventListener('pointermove',e=>{
    if(!drag||e.pointerId!==drag.pointerId)return;
    if(!drag.dragging&&Math.abs(e.clientY-drag.startY)>=6){
      drag.dragging=true;
      drag.el.classList.add('dragging');
      document.body.classList.add('is-dragging');
    }
    if(!drag.dragging)return;
    const n=$('nav');
    const entries=[...n.querySelectorAll('.nav-entry')].filter(node=>node!==drag.el);
    let before=null,beforeNode=null;
    for(const node of entries){
      const rect=node.getBoundingClientRect();
      if(e.clientY<rect.top+rect.height/2){before=node.dataset.key;beforeNode=node;break}
    }
    drag.before=before;
    const ind=$('dropIndicator');
    if(ind){
      let y=0;
      if(beforeNode){y=beforeNode.offsetTop}
      else if(entries.length){const last=entries[entries.length-1];y=last.offsetTop+last.offsetHeight}
      ind.style.top=y+'px';
      ind.style.display='block';
    }
  });
  el.addEventListener('pointerup',e=>{
    if(!drag||e.pointerId!==drag.pointerId)return;
    const d=drag;
    cleanupDrag();
    if(!d.dragging){
      if(d.key!=='__divider__')selectPage(d.key);
      else if(pendingState){const s=pendingState;pendingState=null;render(s)}
      return;
    }
    reorderItem(d.key,d.before);
  });
  el.addEventListener('pointercancel',e=>{
    if(!drag||e.pointerId!==drag.pointerId)return;
    cleanupDrag();
    if(pendingState){const s=pendingState;pendingState=null;render(s)}
  });
}
function makeDivider(){
  const w=document.createElement('div');
  w.className='divider-wrap nav-entry';
  w.dataset.key='__divider__';
  const d=document.createElement('div');
  d.className='divider';
  w.appendChild(d);
  attachDrag(w,'__divider__');
  return w;
}
function render(s){
  if(!s)return;
  if(s.revision<navRevision)return;
  navRevision=s.revision;
  if(drag||selecting){pendingState=s;return}
  css(s.colors,s.font_size);
  const n=$('nav');
  const items=s.items||[];
  const sig=JSON.stringify([items.map(x=>x.key),s.divider_at]);
  if(sig===layoutSig){
    n.querySelectorAll('button.item').forEach((b,i)=>{
      if(b.textContent!==items[i].label)b.textContent=items[i].label;
      b.classList.toggle('dim',!!items[i].dim);
    });
    highlight(s.current);return;
  }
  layoutSig=sig;
  const mark=document.createElement('div');mark.id='navMark';mark.className='nav-mark';
  n.replaceChildren(mark);
  const divAt=Math.max(0,Math.min(Number.isFinite(s.divider_at)?s.divider_at:items.length,items.length));
  for(let i=0;i<=items.length;i++){
    if(i===divAt)n.appendChild(makeDivider());
    if(i===items.length)break;
    const x=items[i];
    const b=document.createElement('button');
    b.type='button';
    b.className='item nav-entry'+(x.dim?' dim':'')+(x.key===s.current?' active':'');
    b.dataset.key=x.key;
    b.textContent=x.label;
    b.onclick=e=>{if(e.detail===0)selectPage(x.key)};
    attachDrag(b,x.key);
    n.appendChild(b);
  }
  const ind=document.createElement('div');
  ind.id='dropIndicator';
  ind.className='drop-indicator';
  n.appendChild(ind);
  highlight(s.current);
}
async function load(){try{const r=await fetch('/api/state?token='+encodeURIComponent(TOKEN));const j=await r.json();render(j.state)}catch(e){}}
const es=new EventSource('/api/events?token='+encodeURIComponent(TOKEN));window.oitMotion?.bind(es);es.addEventListener('update',load);load();
</script></body></html>'''


_GENERIC_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OIT</title><style>
:root{--bg:#ffffff;--bg-card:#f8f9fa;--border:#e2e8f0;--text:#1e293b;--text-dim:#64748b;--accent:#2563eb;--accent-hover:#1d4ed8;--accent-fill:#2563eb;--on-accent-fill:#ffffff;--danger:#dc2626;--warn:#d97706;--success:#16a34a;--danger-bg:#fef2f2}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--text);font:15px "Microsoft YaHei UI","Segoe UI",system-ui,sans-serif}
button,input,select{font:inherit}
button{border:1px solid var(--border);background:var(--bg-card);color:var(--text);border-radius:4px;padding:6px 12px;cursor:pointer;line-height:1.3}
button:hover{border-color:var(--accent);filter:brightness(1.06)}
button:disabled{opacity:.45;cursor:not-allowed}
button.accent{background:var(--accent-fill);color:var(--on-accent-fill);border-color:var(--accent-fill);font-weight:600}
button.danger{background:var(--danger);color:#ffffff;border-color:var(--danger);font-weight:600}
input,select{background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:4px;padding:5px 9px;outline:0}
input:focus,select:focus{border-color:var(--accent)}
.app{height:100%;display:flex;flex-direction:column;padding:18px 26px 14px}
.body{flex:1;min-height:0;overflow:auto;padding:2px 2px 16px}
.col{display:flex;flex-direction:column;gap:7px}
.row{display:flex;flex-direction:row;align-items:center;gap:8px;flex-wrap:wrap}
.grid{display:grid;gap:6px;align-items:stretch}
.card{border:1px solid var(--border);background:var(--bg-card);border-radius:6px;padding:12px 14px;margin:4px 0}
.sep{height:1px;background:var(--border);margin:6px 0;width:100%}
.label{white-space:pre-wrap;line-height:1.45}
.control{display:inline-flex;align-items:center;gap:6px}
.check{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--border);background:var(--bg);color:var(--text);padding:5px 10px;border-radius:4px;cursor:pointer}
.check.on{border-color:var(--accent);background:var(--accent-fill);color:var(--on-accent-fill)}
.pbar{width:100%;height:10px;background:var(--border);border-radius:5px;overflow:hidden;margin:6px 0}
.pbar-fill{height:100%;background:var(--accent-fill);transition:width .2s ease}
.svg-wrap{display:block;max-width:100%}
.rows{display:flex;flex-direction:column;border:1px solid var(--border);border-radius:4px;overflow:hidden}
.trow{padding:6px 10px;border-bottom:1px solid var(--border);background:var(--bg)}
.trow:last-child{border-bottom:0}
.month-head{display:flex;align-items:center;gap:7px;flex-wrap:wrap;margin:0 0 16px}
.month-head strong{font-size:20px;margin-right:auto}
.month-head span{font-variant-numeric:tabular-nums;margin-right:8px;color:var(--text-dim)}
.month-head button[aria-pressed=true]{background:var(--accent-fill);color:var(--on-accent-fill);opacity:1}
.month-grid{display:grid;grid-template-columns:repeat(7,minmax(45px,1fr));gap:4px;text-align:center}
.month-grid>div{display:grid;place-content:center;min-height:clamp(54px,11vh,98px);border-radius:5px;white-space:pre-line;line-height:1.55;font-variant-numeric:tabular-nums}
.month-grid>div:not(:empty){background:var(--bg-card)}
.month-grid>div.today:not(:empty){background:var(--accent-fill);color:var(--on-accent-fill);font-weight:600}
.month-grid>span{padding:7px;color:var(--text-dim)}
.body::-webkit-scrollbar{width:8px}
.body::-webkit-scrollbar-thumb{background:var(--border);border-radius:4px}
</style></head><body><div class="app"><div id="body" class="body"></div></div><script>
const TOKEN=__TOKEN__;const $=id=>document.getElementById(id);const SVG_NS='http://www.w3.org/2000/svg';
function colors(c){if(!c)return;for(const [k,v] of Object.entries(c)){if(v)document.documentElement.style.setProperty('--'+k.replaceAll('_','-'),v)}}
async function action(id,type='invoke',value=''){try{const r=await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,type,value})});const j=await r.json();if(j.state)render(j.state)}catch(e){}}
function renderSvg(svg){
  const el=document.createElementNS(SVG_NS,'svg');
  el.setAttribute('viewBox','0 0 '+svg.w+' '+svg.h);
  el.style.width=svg.w<=32?svg.w+'px':'100%';
  el.style.maxWidth=svg.w+'px';
  el.style.height=svg.h+'px';
  el.classList.add('svg-wrap');
  if(svg.bg&&svg.bg.startsWith('#'))el.style.background=svg.bg;
  (svg.shapes||[]).forEach(sh=>{
    if(sh.t==='rect'){
      const r=document.createElementNS(SVG_NS,'rect');
      r.setAttribute('x',sh.x);r.setAttribute('y',sh.y);r.setAttribute('width',sh.w);r.setAttribute('height',sh.h);
      r.setAttribute('fill',sh.no_fill?'none':(sh.fill||'none'));
      if(sh.stroke)r.setAttribute('stroke',sh.stroke);
      el.appendChild(r);
    }else if(sh.t==='oval'){
      const o=document.createElementNS(SVG_NS,'ellipse');
      o.setAttribute('cx',sh.cx);o.setAttribute('cy',sh.cy);o.setAttribute('rx',sh.rx);o.setAttribute('ry',sh.ry);
      o.setAttribute('fill',sh.fill||'none');if(sh.stroke)o.setAttribute('stroke',sh.stroke);
      el.appendChild(o);
    }else if(sh.t==='arc'){
      if(Math.abs(sh.extent)>=359.9){
        const o=document.createElementNS(SVG_NS,'ellipse');
        o.setAttribute('cx',sh.cx);o.setAttribute('cy',sh.cy);o.setAttribute('rx',sh.rx);o.setAttribute('ry',sh.ry);
        o.setAttribute('fill',sh.fill||'none');if(sh.stroke)o.setAttribute('stroke',sh.stroke);
        el.appendChild(o);
      }else{
        const a1=sh.start*Math.PI/180,a2=(sh.start+sh.extent)*Math.PI/180;
        const x1=sh.cx+sh.rx*Math.cos(a1),y1=sh.cy-sh.ry*Math.sin(a1);
        const x2=sh.cx+sh.rx*Math.cos(a2),y2=sh.cy-sh.ry*Math.sin(a2);
        const lg=Math.abs(sh.extent)>180?1:0,sw=sh.extent>=0?0:1;
        let d='';
        if(sh.style==='arc'){d=`M ${x1} ${y1} A ${sh.rx} ${sh.ry} 0 ${lg} ${sw} ${x2} ${y2}`}
        else if(sh.style==='chord'){d=`M ${x1} ${y1} A ${sh.rx} ${sh.ry} 0 ${lg} ${sw} ${x2} ${y2} Z`}
        else{d=`M ${sh.cx} ${sh.cy} L ${x1} ${y1} A ${sh.rx} ${sh.ry} 0 ${lg} ${sw} ${x2} ${y2} Z`}
        const p=document.createElementNS(SVG_NS,'path');
        p.setAttribute('d',d);p.setAttribute('fill',sh.style==='arc'?'none':(sh.fill||'none'));
        if(sh.stroke)p.setAttribute('stroke',sh.stroke);
        el.appendChild(p);
      }
    }else if(sh.t==='line'){
      const p=document.createElementNS(SVG_NS,'polyline');
      const pts=[];for(let i=0;i+1<sh.pts.length;i+=2)pts.push(sh.pts[i]+','+sh.pts[i+1]);
      p.setAttribute('points',pts.join(' '));p.setAttribute('fill','none');
      p.setAttribute('stroke',sh.stroke||'currentColor');if(sh.sw)p.setAttribute('stroke-width',sh.sw);
      el.appendChild(p);
    }else if(sh.t==='poly'){
      const p=document.createElementNS(SVG_NS,'polygon');
      const pts=[];for(let i=0;i+1<sh.pts.length;i+=2)pts.push(sh.pts[i]+','+sh.pts[i+1]);
      p.setAttribute('points',pts.join(' '));p.setAttribute('fill',sh.fill||'none');
      if(sh.stroke)p.setAttribute('stroke',sh.stroke);
      el.appendChild(p);
    }else if(sh.t==='text'){
      const t=document.createElementNS(SVG_NS,'text');
      t.setAttribute('x',sh.x);t.setAttribute('y',sh.y);t.textContent=sh.text||'';
      t.setAttribute('fill',sh.fill||'currentColor');t.setAttribute('font-size','11');
      const a=sh.anchor||'center';
      t.setAttribute('text-anchor',a.includes('w')?'start':(a.includes('e')?'end':'middle'));
      t.setAttribute('dominant-baseline',a.includes('n')?'hanging':(a.includes('s')?'auto':'central'));
      el.appendChild(t);
    }
  });
  return el;
}
function control(n){
  const k=n.kind||'';
  if(k==='separator'){const d=document.createElement('div');d.className='sep';return d}
  if(k==='progressbar'){
    const p=document.createElement('div');p.className='pbar';
    const f=document.createElement('div');f.className='pbar-fill';
    const pct=n.max>0?Math.max(0,Math.min(100,(n.value/n.max)*100)):0;
    f.style.width=pct+'%';p.appendChild(f);return p;
  }
  if(k==='checkbutton'||k==='radiobutton'){
    const b=document.createElement('button');b.className='check'+(n.checked?' on':'');
    b.textContent=(n.checked?'✓ ':'○ ')+(n.text||'');b.disabled=!!n.disabled;
    b.onclick=()=>action(n.id);return b;
  }
  if(k.includes('button')){
    const b=document.createElement('button');b.className='control'+(n.variant?' '+n.variant:'');
    b.textContent=n.text||'操作';b.disabled=!!n.disabled;
    if(!n.variant&&n.bg)b.style.background=n.bg;if(!n.variant&&n.fg)b.style.color=n.fg;if(n.bold)b.style.fontWeight='700';
    b.onclick=()=>action(n.id);return b;
  }
  if(k==='entry'||k==='spinbox'){
    const i=document.createElement('input');i.dataset.id=n.id;i.value=n.value||'';i.disabled=!!n.disabled;
    i.onchange=()=>action(n.id,'set',i.value);i.onkeydown=e=>{if(e.key==='Enter')action(n.id,'set',i.value)};return i;
  }
  if(k==='combobox'){
    const s=document.createElement('select');(n.options||[]).forEach(x=>{const o=document.createElement('option');o.textContent=x;o.value=x;s.appendChild(o)});
    s.value=n.value||'';s.onchange=()=>action(n.id,'set',s.value);return s;
  }
  if(k==='text'){
    const ta=document.createElement('textarea');ta.dataset.id=n.id;ta.value=n.value||'';ta.disabled=!!n.disabled;
    ta.rows=4;ta.style.cssText='width:100%;min-height:76px;resize:vertical;padding:8px 10px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font:inherit';
    ta.onchange=()=>action(n.id,'set',ta.value);return ta;
  }
  return null;
}
function shell(n,inGrid){
  const wrap=document.createElement('div');
  const cls=[];
  if(n.card)cls.push('card');
  cls.push(n.layout==='grid'?'grid':(n.layout==='row'?'row':'col'));
  wrap.className=cls.join(' ');
  if(n.layout==='grid'&&n.cols)wrap.style.gridTemplateColumns='repeat('+n.cols+',minmax(0,1fr))';
  if(inGrid&&typeof n.gc==='number'){
    wrap.style.gridColumn=(n.gc+1)+(n.gcs?' / span '+n.gcs:'');
    if(typeof n.gr==='number')wrap.style.gridRow=(n.gr+1);
  }
  if(n.card){if(n.bg)wrap.style.background=n.bg;if(n.border)wrap.style.borderColor=n.border}
  if(n.svg)wrap.appendChild(renderSvg(n.svg));
  const c=control(n);
  if(c){wrap.appendChild(c)}
  else if(n.text){
    const l=document.createElement('div');l.className='label';l.textContent=n.text;
    if(n.fg)l.style.color=n.fg;if(n.bg)l.style.background=n.bg;if(n.bold)l.style.fontWeight='700';
    if(n.align){l.style.textAlign=n.align;l.style.width='100%'}
    if(n.size&&n.size>=14)l.style.fontSize=(n.size+2)+'px';
    wrap.appendChild(l);
  }
  if(n.rows&&n.rows.length){
    const rs=document.createElement('div');rs.className='rows';
    n.rows.forEach(r=>{const x=document.createElement('div');x.className='trow';x.textContent=[r.text,...(r.values||[])].filter(Boolean).join('  ');rs.appendChild(x)});
    wrap.appendChild(rs);
  }
  return wrap;
}
// 只比较本节点的属性。按 Tk 控件标识复用子树，保留焦点、草稿和滚动位置。
function patch(parent,old,n,inGrid){
  const {children=[],...own}=n;
  const sig=JSON.stringify([inGrid,own]);
  if(!old || old.sig!==sig){
    const el=shell(n,inGrid);
    if(old)old.el.replaceWith(el);else parent.appendChild(el);
    old={el,sig,children:new Map(),offset:el.childElementCount};
  }
  const next=new Map();
  for(const child of children){
    next.set(child.id,patch(old.el,old.children.get(child.id),child,n.layout==='grid'));
  }
  for(const [id,row] of old.children)if(!next.has(id))row.el.remove();
  let i=old.offset;
  for(const {el} of next.values()){
    const at=old.el.children[i++];
    if(at!==el)old.el.insertBefore(el,at||null);
  }
  old.children=next;
  return old;
}
let current=null,lastRevision=0,month=null;
function renderMonth(m){
  if(!month){
    const add=(parent,tag,text='')=>{const el=document.createElement(tag);el.textContent=text;parent.appendChild(el);return el};
    const head=add($('body'),'div');head.className='month-head';
    const title=add(head,'strong'),total=add(head,'span'),buttons={};
    for(const [key,text] of Object.entries({...m.kinds,prev:'‹ 上月',current:'本月 ›'})){
      const b=buttons[key]=add(head,'button',text);
      b.onclick=()=>action(key);
    }
    const grid=add($('body'),'div');grid.className='month-grid';
    m.days.forEach(d=>add(grid,'span',d));
    month={title,total,buttons,cells:m.cells.map(()=>add(grid,'div'))};
  }
  month.title.textContent=m.title;month.total.textContent=m.total;
  for(const [k,b] of Object.entries(month.buttons)){
    b.disabled=k==='prev'?m.previous:k==='current'?!m.previous:k===m.kind;
    if(k in m.kinds)b.setAttribute('aria-pressed',String(k===m.kind));
  }
  m.cells.forEach((v,i)=>{
    const cell=month.cells[i];
    if(cell.textContent!==v)cell.textContent=v;
    cell.classList.toggle('today',m.today>0&&parseInt(v,10)===m.today);
  });
}
function render(s){
  if(!s||(!s.tree&&!s.model)||s.revision<=lastRevision)return;
  const start=performance.now();
  const ae=document.activeElement;
  const fid=ae?.dataset?.id;
  const sel=fid?ae.selectionStart:null;
  colors(s.colors);
  if(s.model?.view==='calendar')renderMonth(s.model);
  else current=patch($('body'),current,s.tree,false);
  lastRevision=s.revision;
  if(fid&&!ae.isConnected){
    const el=document.querySelector('[data-id="'+CSS.escape(fid)+'"]');
    if(el){el.focus({preventScroll:true});if(sel!==null&&el.setSelectionRange)el.setSelectionRange(sel,sel)}
  }
  if(s.profile)console.debug('[UI] web.patch',performance.now()-start,'ms');
}
async function load(){try{const r=await fetch('/api/state?token='+encodeURIComponent(TOKEN));const j=await r.json();render(j.state)}catch(e){}}
const es=new EventSource('/api/events?token='+encodeURIComponent(TOKEN));window.oitMotion?.bind(es);es.addEventListener('update',load);load();
</script></body></html>'''


_CONTRACT_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OIT Contract</title><style>
:root{--bg:#1f2023;--text:#f2f2f2;--dim:#9a9ca1;--line:#c8202f;--board:#d6d7da;--band:#2c2d31;--band-text:#ececec;--band-dim:#9a9ca1;--tile:#45474d;--tile-text:#f4f4f4;--tile-rim:#6b6d73;--tile-on:#1d6fc4;--tile-on-text:#fff;--tile-on-rim:#9cc8ff;--tile-off:#bdbec1;--tile-off-text:#8e9095;--tile-off-rim:#a9aaad;--tile-rand:#f2b33d;--tile-rand-text:#141416;--tile-rand-rim:#ffd27a;--tile-ban:#7c3aed;--tile-ban-text:#fff;--tile-ban-rim:#c4a1ff;--sel:#141416;--sel-text:#f2f2f2;--sel-dim:#77797e;--bar:#26272b;--start:#9e1b28;--start-hover:#bf2433;--start-text:#fff;--start-off:#4a4b51;--start-off-text:#8e9095;--clear:#3a3b40;--clear-hover:#4a4b51;--clear-text:#ececec;--danger:#ff4d5a;--idle:#f2b33d;--live:#18181b;--live-rim:#c8202f;--hint:#2c2d31;--nav:#ececec;--nav-off:#55575c}
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--text);font:14.5px "Microsoft YaHei UI","Segoe UI",system-ui,sans-serif}button{font:inherit;border:1px solid var(--clear);background:var(--clear);color:var(--clear-text);padding:7px 14px;border-radius:3px;cursor:pointer}button:hover{background:var(--clear-hover)}button:disabled{opacity:.45;cursor:not-allowed}.app{height:100%;display:flex;flex-direction:column;padding:16px 22px 12px;gap:8px}.head{display:flex;align-items:center;gap:10px;min-height:31px}.tag{background:var(--line);color:#fff;padding:4px 8px;font-weight:700;font-size:12px}.title{font-size:22px;font-weight:700}.brand{color:var(--dim);font-weight:700;font-size:12px;letter-spacing:1px}.head-state{margin-left:auto;color:var(--danger);font-weight:700}.rules{margin-left:auto;border:1px solid var(--line);background:var(--live);padding:8px 12px;white-space:pre-wrap;color:var(--dim);font-size:12px;max-width:440px}.rule-title{color:var(--danger);font-weight:700}.line{height:2px;background:var(--line)}.live{border:2px solid var(--live-rim);background:var(--live);padding:8px 14px;display:flex;flex-wrap:wrap;gap:4px 18px;align-items:center}.left{font-size:24px;font-weight:700}.viol{margin-left:auto;color:var(--danger);font-size:17px;font-weight:700}.live-sub{width:100%;color:var(--dim);white-space:pre-wrap}.idle{color:var(--idle);font-weight:700}.board-wrap{flex:1;min-height:220px;overflow:hidden;background:var(--board);color:var(--band-text);display:flex;flex-direction:column}.board{display:flex;flex:1;min-height:0;overflow:hidden}.band{width:112px;flex:0 0 112px;background:var(--band);display:flex;flex-direction:column;padding:10px 8px}.band-title{writing-mode:vertical-rl;transform:rotate(180deg);color:var(--band-dim);font-weight:700;letter-spacing:1px;margin:auto}.band-sub{writing-mode:vertical-rl;transform:rotate(180deg);color:var(--band-text);font-weight:700;margin:auto}.nav{display:flex;justify-content:space-between;align-items:center;color:var(--nav);padding-top:8px}.nav button{background:transparent;border:0;color:var(--nav);font-size:20px;padding:0 4px}.tiles{flex:1;min-width:0;overflow:auto;display:grid;gap:6px;padding:14px 16px;align-content:start;justify-content:start}.tile{position:relative;display:flex;align-items:center;justify-content:center;text-align:center;white-space:pre-wrap;cursor:pointer;clip-path:polygon(22% 2%,78% 2%,98% 50%,78% 98%,22% 98%,2% 50%);border:0;background:var(--t-rim,var(--tile-rim));padding:2px;height:62px;font-size:12.5px;font-weight:700;line-height:1.2}.tile-in{width:100%;height:100%;clip-path:inherit;background:var(--t-bg,var(--tile));color:var(--t-fg,var(--tile-text));display:flex;align-items:center;justify-content:center;padding:4px 6px}.tile:hover{filter:brightness(1.12)}.combo-grid{flex:1;min-width:0;overflow:auto;display:grid;grid-template-columns:repeat(2,minmax(180px,1fr));gap:9px;padding:12px}.combo{background:var(--sel);border:1px solid var(--tile-rim);padding:12px;min-height:105px}.combo.done{border-color:var(--accent,#a5f3ff)}.combo-name{font-weight:700;font-size:16px}.combo-need{color:var(--sel-dim);margin-top:8px;font-size:13.5px}.combo-desc{color:var(--sel-text);margin-top:7px;white-space:pre-wrap;font-size:13.5px}.selected{width:100%;background:var(--sel);color:var(--sel-text);padding:10px 14px;max-height:175px;overflow-y:auto;overflow-x:hidden;flex-shrink:0}.selected-title{color:var(--sel-dim);font-weight:700;margin-bottom:6px;font-size:13px}.selected-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 16px}.selected-row{padding:4px 6px;white-space:pre-wrap;cursor:pointer;font-size:13.5px;line-height:1.4}.selected-row.void{color:var(--sel-dim)}.selected-row.rand{color:var(--tile-rand)}.bottom{background:var(--bar);display:flex;align-items:center;gap:18px;padding:9px 14px}.level-label{color:var(--dim);font-size:12px}.level{font-size:22px;font-weight:700}.info{white-space:pre-wrap;color:var(--text);font-size:13.5px}.bottom-actions{margin-left:auto;display:flex;align-items:flex-end;gap:6px;flex-direction:column}.block{color:var(--dim);font-size:12px;white-space:pre-wrap;text-align:right}.start{background:var(--start);color:var(--start-text);font-size:16px;font-weight:700;padding:9px 22px;border:0}.start:hover{background:var(--start-hover)}.start.off{background:var(--start-off);color:var(--start-off-text);cursor:default}.last{color:var(--dim);font-size:12px;padding:2px 4px}.hidden{display:none}@media(max-width:760px){.rules{display:none}.band{width:78px;flex-basis:78px}.selected-grid{grid-template-columns:1fr}.bottom{gap:8px;padding:7px}.info{display:none}}
</style></head><body><div class="app"><div class="head"><div id="tag" class="tag"></div><div class="title" id="title"></div><div class="brand" id="brand"></div><div class="head-state" id="state"></div><div class="rules"><span class="rule-title">合约期间</span><br><span id="rules"></span></div></div><div class="line"></div><div id="live" class="live hidden"><div id="left" class="left"></div><div id="viol" class="viol"></div><div id="liveSub" class="live-sub"></div><div id="idle" class="idle"></div><div id="recRow" class="live-sub hidden" style="display:flex;align-items:center;gap:10px;color:var(--danger);font-weight:700"><span id="recText"></span><button id="stopRec" class="hidden" style="margin-left:auto"></button></div></div><div class="board-wrap"><div class="board"><div class="band"><div id="bandTitle" class="band-title">CONTRACT LIST</div><div id="bandSub" class="band-sub">可选词条</div><div class="nav"><button id="prev">◀</button><span id="page"></span><button id="next">▶</button></div></div><div id="tiles" class="tiles"></div><div id="combos" class="combo-grid hidden"></div></div><div id="selected" class="selected"></div></div><div id="last" class="last"></div><div class="bottom"><button id="clear">🗑 清空</button><div><div class="level-label">危机等级</div><div id="level" class="level">0</div></div><div id="info" class="info"></div><div class="bottom-actions"><div id="block" class="block"></div><div id="invBox" class="hidden" style="display:flex;gap:8px"><button id="reject"></button><button id="accept" class="start"></button></div><button id="start" class="start"></button></div></div></div><script>
const TOKEN=__TOKEN__;const $=id=>document.getElementById(id);let curActive=false;function css(c){for(const[k,v]of Object.entries(c||{})){if(v)document.documentElement.style.setProperty('--'+k.replaceAll('_','-'),v)}}async function act(type,extra={}){try{const r=await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type,...extra})});const j=await r.json();if(j.state)render(j.state)}catch(e){}}function render(s){if(!s)return;curActive=!!s.active;css(s.colors);$('tag').textContent=s.tag||'';$('title').textContent=s.title||'';$('brand').textContent=s.brand||'';$('state').textContent=s.state||'';$('rules').textContent=(s.rules||[]).join('\n');$('page').textContent=s.page+' / '+s.page_count;$('prev').disabled=s.page<=1;$('next').disabled=s.page>=s.page_count;$('live').classList.toggle('hidden',!s.active);$('left').textContent=s.left||'';$('viol').textContent=s.viol||'';$('liveSub').textContent=s.live||'';$('idle').textContent=s.idle||'';const hasRec=!!(s.rec_text||s.stop_rec);$('recRow').classList.toggle('hidden',!hasRec);$('recRow').style.display=hasRec?'flex':'none';$('recText').textContent=s.rec_text||'';$('stopRec').textContent=s.stop_rec_label||'■ 终止录像';$('stopRec').classList.toggle('hidden',!s.stop_rec);$('bandTitle').textContent=s.combo_page?'CONTRACT EFFECT':'CONTRACT LIST';$('bandSub').textContent=s.combo_page?'词条组合':'可选词条';$('tiles').classList.toggle('hidden',s.combo_page);$('combos').classList.toggle('hidden',!s.combo_page);$('clear').classList.toggle('hidden',s.active||s.invite);$('level').textContent=s.level||'0';$('info').textContent=s.info||'';$('block').textContent=s.block||'';$('last').textContent=s.last||'';const inv=!!s.invite&&!s.active;$('invBox').classList.toggle('hidden',!inv);$('invBox').style.display=inv?'flex':'none';$('accept').textContent=s.accept_label||'接受';$('reject').textContent=s.reject_label||'拒绝';const b=$('start');b.classList.toggle('hidden',inv);b.textContent=s.button||'';b.classList.toggle('off',!!s.button_disabled);b.disabled=!!s.button_disabled&&!s.active;const tg=$('tiles');tg.replaceChildren();tg.style.gridTemplateColumns='repeat('+(s.cols||1)+',minmax(64px,82px))';(s.tiles||[]).forEach(t=>{const b=document.createElement('button');b.className='tile';b.style.setProperty('--t-bg',t.fill);b.style.setProperty('--t-fg',t.fg);b.style.setProperty('--t-rim',t.rim);b.style.gridColumn=(t.col+1);b.style.gridRow=(t.row+1);b.title=t.desc;const inner=document.createElement('span');inner.className='tile-in';inner.textContent=t.mark+'\n'+t.name;b.appendChild(inner);b.onclick=()=>act('tile',{id:t.id});tg.appendChild(b)});$('combos').replaceChildren();(s.combos||[]).forEach(c=>{const x=document.createElement('div');x.className='combo '+(c.state==='done'?'done':'');x.style.borderColor=c.color;const badge=c.state==='done'?' <small>已达成</small>':(c.state==='locked'?' <small>未解锁</small>':'');x.innerHTML='<div class="combo-name" style="color:'+c.color+'">'+c.name+badge+'</div><div class="combo-need">需要 '+c.need+'</div><div class="combo-desc">'+c.desc+'</div>';$('combos').appendChild(x)});const sel=$('selected');sel.innerHTML='<div class="selected-title">CONTRACT SELECTED · 已选中词条</div>';const sg=document.createElement('div');sg.className='selected-grid';(s.selected||[]).forEach(x=>{const r=document.createElement('div');r.className='selected-row'+(x.void?' void':'')+(x.rand?' rand':'');r.textContent=x.mark+'  '+x.text;r.onclick=()=>x.tid&&act('selected',{tid:x.tid,rand:x.rand});sg.appendChild(r)});sel.appendChild(sg)}async function load(){try{const r=await fetch('/api/state?token='+encodeURIComponent(TOKEN));const j=await r.json();render(j.state)}catch(e){}}$('prev').onclick=()=>act('flip',{step:-1});$('next').onclick=()=>act('flip',{step:1});$('clear').onclick=()=>act('clear');$('start').onclick=()=>act(curActive?'end':'start');$('accept').onclick=()=>act('respond',{accept:true});$('reject').onclick=()=>act('respond',{accept:false});$('stopRec').onclick=()=>act('stop_rec');const es=new EventSource('/api/events?token='+encodeURIComponent(TOKEN));window.oitMotion?.bind(es);es.addEventListener('update',load);load();
</script></body></html>'''
