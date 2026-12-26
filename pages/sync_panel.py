# -*- coding: utf-8 -*-
"""设备同步状态文本格式化工具（零 Tkinter；界面位于 Web 设置页）。"""

from __future__ import annotations

from datetime import datetime

from i18n import tr


def sync_error_text(err) -> str:
    """同步 / 绑定出错的原因，换成易读提示。"""
    e = str(err or "")
    low = e.lower()
    known = {
        "not-proxy": "本机不是 Proxy 断网方式",
        "peer-not-proxy": "对方不是 Proxy 断网方式",
        "unpaired": "对方已经解除了绑定 (或重置过), 在这里解除绑定后重新绑定",
        "clock": "两台设备的系统时间相差太大，请校准时间后重试",
        "bad mac": "同步校验失败，请确认绑定状态或重新绑定",
        "replay": "检测到重复或过期的同步请求，请重试",
        "main thread busy": "对方主线程繁忙，请稍后重试",
        "bad proof": "配对或身份校验失败，请重新绑定",
    }
    if e in known:
        return tr(known[e])
    for key in ("clock", "bad mac", "replay", "main thread busy", "bad proof"):
        if key in low:
            return tr(known[key])
    if "timed out" in low or "timeout" in low:
        return tr("对方没有响应: 对方的 OIT 可能没在运行, 或者熄屏后被系统暂停了 (手机上打开 OIT 再试)")
    if "refused" in low or "10061" in low:
        return tr("对方没有在等连接: OIT 没在运行, 或者端口不对")
    return e


def sync_state_text(err, last_ok=0) -> str:
    """已绑定设备的单行同步状态文本。"""
    e = str(err or "")
    low = e.lower()
    known = {
        "not-proxy": "本机非 Proxy",
        "peer-not-proxy": "对方非 Proxy",
        "unpaired": "已被解除绑定",
        "wipe-pending": "等待清空",
        "away": "对方在别的桌面",
        "clock": "时间偏差过大",
        "bad mac": "校验失败",
        "replay": "请求重复/过期",
        "main thread busy": "对方繁忙",
        "bad proof": "校验失败",
    }
    if not e:
        state = tr("正常") if last_ok else tr("未同步")
    elif e in known:
        state = tr(known[e])
    elif "clock" in low:
        state = tr("时间偏差过大")
    elif "bad mac" in low or "bad proof" in low:
        state = tr("校验失败")
    elif "replay" in low:
        state = tr("请求重复/过期")
    elif "main thread busy" in low:
        state = tr("对方繁忙")
    elif "refused" in low or "10061" in low or "积极拒绝" in e:
        state = tr("拒绝连接")
    elif "timed out" in low or "timeout" in low:
        state = tr("超时")
    else:
        state = tr("出错: {e}", e=e[:40])
    out = tr("同步状态: {s}", s=state)
    if last_ok:
        out += "  ·  " + tr("上次成功 {t}", t=datetime.fromtimestamp(last_ok / 1000).strftime("%H:%M:%S"))
    return out
