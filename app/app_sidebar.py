# -*- coding: utf-8 -*-
"""侧边栏排序与最小化窗口清单（零 Tkinter；渲染由 UnifiedWebShellServer 承担）。"""

from __future__ import annotations

from pathlib import Path

import config
from i18n import tr

DIVIDER = "__divider__"
DEFAULT_ORDER = ["prescript", "timer", "net", "log", "stats", "contract", "course", "settings", DIVIDER, "comm"]


def normalize_order(value, keys=DEFAULT_ORDER):
    if not isinstance(value, list):
        value = DEFAULT_ORDER
    allowed = set(keys) | {DIVIDER}
    result = list(dict.fromkeys(k for k in value if isinstance(k, str) and k and k in allowed))
    if DIVIDER not in result:
        result.append(DIVIDER)
    for key in keys:
        if key not in result:
            result.insert(result.index(DIVIDER), key)
    return result


def _read_prefs(path):
    data = config.load_json_file(str(path), {})
    return data if isinstance(data, dict) else {}


def _write_prefs(path, data):
    config.save_json_file(str(path), data)


class SidebarMixin:
    def _save_nav_mode(self, key, mode):
        prefs = _read_prefs(self._sidebar_prefs)
        modes = prefs.get("nav_modes")
        modes = dict(modes) if isinstance(modes, dict) else {}
        modes[key] = mode
        prefs["nav_modes"] = modes
        _write_prefs(self._sidebar_prefs, prefs)

    def _build_sidebar_order(self):
        self._sidebar_prefs = Path(self.dm.data_dir) / "ui_prefs.json"
        self._nav_prefs = self._sidebar_prefs
        self.sidebar_order = normalize_order(_read_prefs(self._sidebar_prefs).get("sidebar_order"), DEFAULT_ORDER)
        self._nav_widgets = {}
        self._init_minimized_dock()

    def _sidebar_label(self, key, suffix):
        label = self.nav_labels[key] + suffix
        web = getattr(self, "web_sidebar", None)
        if web is not None:
            web.badge(key, label)
        srv = getattr(self, "shell_server", None)
        if srv is not None:
            srv.set_label(key, label)

    def _init_minimized_dock(self):
        if not hasattr(self, "_minimized_windows"):
            self._minimized_windows = []
        if hasattr(self, "root") and self.root is not None:
            self.root._oit_window_dock = self

    def dock_minimized_window(self, window, title: str = ""):
        if not hasattr(self, "_minimized_windows"):
            self._minimized_windows = []
        self._minimized_windows = [(w, t) for w, t in self._minimized_windows if w is not window and self._win_alive(w)]
        self._minimized_windows.append((window, str(title or "").strip() or tr("窗口")))
        self._render_minimized_dock()

    def undock_minimized_window(self, window):
        if not hasattr(self, "_minimized_windows"):
            return
        before = len(self._minimized_windows)
        self._minimized_windows = [(w, t) for w, t in self._minimized_windows if w is not window and self._win_alive(w)]
        if len(self._minimized_windows) != before:
            self._render_minimized_dock()

    @staticmethod
    def _win_alive(window) -> bool:
        try:
            return bool(window and window.winfo_exists())
        except Exception:
            return False

    def _render_minimized_dock(self):
        self._minimized_windows = [(w, t) for w, t in getattr(self, "_minimized_windows", []) if self._win_alive(w)]
        web = getattr(self, "web_sidebar", None)
        if web is not None:
            web.set_windows(self._minimized_windows)

    def reorder_sidebar(self, key: str, before: str | None = None) -> bool:
        order = list(getattr(self, "sidebar_order", []))
        if key not in order:
            return False
        if before is not None and (before == key or before not in order):
            return False
        order.remove(key)
        idx = order.index(before) if before is not None else len(order)
        order.insert(idx, key)
        if order != self.sidebar_order:
            self.sidebar_order = order
            prefs = _read_prefs(self._sidebar_prefs)
            prefs["sidebar_order"] = self.sidebar_order
            _write_prefs(self._sidebar_prefs, prefs)
            srv = getattr(self, "shell_server", None)
            if srv is not None:
                srv.set_order(self.sidebar_order)
            web = getattr(self, "web_sidebar", None)
            if web is not None:
                web.notify()
        return True

    def _is_nav_dimmed(self, key):
        order = getattr(self, "sidebar_order", DEFAULT_ORDER)
        return key in order and order.index(key) > order.index(DIVIDER)
