# -*- coding: utf-8 -*-
"""指令页纯常量、过滤规则与 MCI 音效辅助（零 Tkinter 依赖）。"""

import ctypes
import os
import sys

import config
from i18n import tr

IDLE_TEXT = "谨遵指令之意"
SOUND_ALIAS = "oit_prescript"
SCRAMBLE_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*()_+-=[]{}|;:,.?"


class PrescriptLogicMixin:
    """供 PrescriptModel / PrescriptPage 共用的无界面规则与 MCI 音效方法。"""

    @staticmethod
    def _body_text(cur) -> str:
        """指令正文; 带数字的 (II / III / IV) 按模板翻译。"""
        n = cur.get("n")
        templates = {"II": "完成一次至少{n}级的合约.", "III": "休息{n}min.", "IV": "今天专注至少{n} h"}
        tpl = templates.get(cur.get("type"))
        if tpl and n is not None:
            return tr(tpl, n=int(n))
        return tr(cur.get("body", ""))

    def _fresh_grants(self):
        """只显示这一次打开页面之后给出的代码, 而且不到 3 分钟的不写出来。"""
        out = []
        for g in self.engine.granted_today():
            try:
                seconds = int(g.get("seconds") or 0)
            except (TypeError, ValueError):
                seconds = 0
            if str(g.get("at") or "") >= self._visit_since and seconds >= 180:
                out.append(g)
        return out

    def _mci(self, command, want_text=False):
        buf = ctypes.create_unicode_buffer(64)
        code = ctypes.windll.winmm.mciSendStringW(command, buf, 63, None)
        return (code, buf.value) if want_text else code

    def _open_sound(self) -> int:
        self._sound_open = False
        if sys.platform != "win32":
            return 0
        import sound_effects
        path = sound_effects.resolve("PRESCRIPT_RECEIVE_SOUND", config.PRESCRIPT_RECEIVE_SOUND,
                                     config.app_data_dir())
        if not path:
            return 0
        fallback = sound_effects.resolve("PRESCRIPT_RECEIVE_SOUND", "__builtin__", config.app_data_dir())
        for candidate in dict.fromkeys((path, fallback) if path else ()):
            if not os.path.isfile(candidate):
                continue
            try:
                self._mci(f"close {SOUND_ALIAS}")
                if self._mci(f'open "{candidate}" type mpegvideo alias {SOUND_ALIAS}') != 0:
                    continue
                self._mci(f"set {SOUND_ALIAS} time format milliseconds")
                code, text = self._mci(f"status {SOUND_ALIAS} length", want_text=True)
                self._sound_open = True
                self._sound_len = int(text) if code == 0 and text.isdigit() else 0
                return self._sound_len
            except Exception:
                continue
        return 0

    def _play_sound(self):
        if getattr(self, "_sound_open", False):
            try:
                self._mci(f"play {SOUND_ALIAS} from 0")
            except Exception:
                pass
            self._cancel("_sound_job")
            self._sound_job = self.after(getattr(self, "_sound_len", 0) + 500, self._close_sound)

    def _close_sound(self):
        self._sound_job = None
        if getattr(self, "_sound_open", False):
            try:
                self._mci(f"close {SOUND_ALIAS}")
            except Exception:
                pass
            self._sound_open = False

    def _cancel(self, name):
        job = getattr(self, name)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            setattr(self, name, None)
