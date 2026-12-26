# -*- coding: utf-8 -*-
"""设置页导出（零 Tkinter，统一使用 WebView2 SettingsModel）。"""

from .web_model import SettingsModel

SettingsPage = SettingsModel

__all__ = ["SettingsModel", "SettingsPage"]
