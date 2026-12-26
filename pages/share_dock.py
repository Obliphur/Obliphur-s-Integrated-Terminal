# -*- coding: utf-8 -*-
"""share data 数据视图与聊天悬浮窗（零 Tkinter）。"""

from __future__ import annotations

import json
from typing import Any, Callable

SHOW_MSGS = 12


def comm_mod_names() -> dict:
    import comm as comm_mod
    return comm_mod.SHARE_PAGE_NAMES


class AiDataView:
    """AI 数据只读视图模型（零 Tkinter，供统一外壳或网页渲染）。"""

    def __init__(self, _master=None):
        self._kind = "focus"
        self.view: dict[str, Any] = {}
        self.name: str = "AI"

    def render(self, view: dict, name: str = "AI"):
        self.view = dict(view or {})
        self.name = str(name or "AI")

    def to_payload(self) -> dict[str, Any]:
        return {"kind": self._kind, "name": self.name, "view": self.view}

    def pack(self, **_kw):
        return None

    def pack_forget(self):
        return None

    def place(self, **_kw):
        return None

    def place_forget(self):
        return None


class ShareDock:
    """共享数据聊天悬浮栏控制器（零 Tkinter）。"""

    def __init__(self, _master, comm, on_view: Callable[[], None] | None = None):
        self.comm = comm
        self.on_view = on_view or (lambda: None)
        self._folded = False
        self.visible = False

    def refresh(self, has_ai: bool = False):
        self.has_ai = bool(has_ai)

    def payload(self) -> dict[str, Any]:
        c = self.comm
        page = c.share_page()
        name = comm_mod_names().get(page, page)
        msgs = c.visible()[-SHOW_MSGS:]
        return {
            "visible": self.visible,
            "folded": self._folded,
            "title": f"share data · {name}",
            "ai_name": c.share_ai_name(),
            "view": c.share_view(),
            "locked": bool(getattr(c, "reading_mode", False)),
            "messages": [{"role": m.get("role"), "text": m.get("text", "")} for m in msgs],
        }

    def send(self, text: str) -> str:
        if getattr(self.comm, "reading_mode", False):
            return "locked"
        return str(self.comm.send(str(text or "").strip()) or "")

    def set_view(self, view: str):
        self.comm.set_share_view(view)
        self.on_view()

    def pack(self, **_kw):
        self.visible = True

    def pack_forget(self):
        self.visible = False

    def place(self, **_kw):
        self.visible = True

    def place_forget(self):
        self.visible = False

    def winfo_manager(self) -> str:
        return "pack" if self.visible else ""
