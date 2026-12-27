# -*- coding: utf-8 -*-
"""外出 / 上学 / 工作时长输入弹窗（零 Tkinter，基于 pages.web_modal）。"""

from __future__ import annotations

from typing import Callable

import config
from i18n import tr
from . import web_modal


class OutingDialog:
    """设置持续多少小时（1 ~ OUTING_MAX_HOURS），可跨天。"""

    def __init__(self, master, on_done: Callable[[int], None] | None = None,
                 max_hours: int | None = None, name: str = "外出"):
        self.master = master
        self.on_done = on_done
        self.max_hours = max(1, int(max_hours or config.OUTING_MAX_HOURS))
        self.name = name if name in ("上学", "工作") else "外出"
        self._closed = False

        def _validate(vals: dict) -> str:
            raw = str(vals.get("hours") or "").strip()
            try:
                h = int(raw)
            except (TypeError, ValueError):
                return tr("请填写整数小时。")
            if h < 1 or h > self.max_hours:
                return tr("持续时间要在 1 ~ {n} 小时之间。").format(n=self.max_hours)
            return ""

        def _done(vals: dict | None):
            # 表单可能由 HTTP 线程或独立窗口关闭；计时器和外壳只在主窗口线程更新。
            def finish():
                if self._closed:
                    return
                self._closed = True
                if vals and callable(self.on_done):
                    self.on_done(int(vals["hours"]))
            master.post_callback(finish)

        web_modal.run_form_modal(
            title=tr(f"{self.name}"),
            fields=[{
                "key": "hours",
                "label": tr("持续小时数 (1 ~ {n})", n=self.max_hours),
                "type": "number",
                "value": 2,
                "min": 1,
                "max": self.max_hours,
            }],
            ok_text=tr(f"开始{self.name}"),
            cancel_text=tr("取消"),
            width=380,
            height=240,
            topmost=True,
            validate=_validate,
            block=False,
            on_done=_done,
        )

    def winfo_exists(self) -> bool:
        return not self._closed

    def lift(self):
        return None

    def close(self):
        self._closed = True

    destroy = close
