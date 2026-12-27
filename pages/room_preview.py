# -*- coding: utf-8 -*-
"""情景房间无头截图预览工具：复用 RoomScene 渲染「等距剖面 + 平面蓝图」双视图供 AI 看图验收。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid

import config
import tempstore
from comm.room_space import map_layout
from .room_scene import SCENE_CSS, SCENE_JS

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def find_headless_browser() -> str:
    """探测本机可用的 Edge / Chrome / Chromium 可执行文件路径；找不到返回空字符串。"""
    local_app = os.environ.get("LOCALAPPDATA") or ""
    candidates = list(_BROWSER_CANDIDATES)
    if local_app:
        candidates.append(os.path.join(local_app, r"Google\Chrome\Application\chrome.exe"))
        candidates.append(os.path.join(local_app, r"Microsoft\Edge\Application\msedge.exe"))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def infer_preview_light(ambience: str, default: str = "day") -> str:
    """按氛围描述推断预览光影档位（与 room_web.py 的 roomLight 一致）。"""
    txt = str(ambience or "")
    if re.search(r"夜色|深夜|夜幕|月光|夜空", txt):
        return "night"
    if re.search(r"黄昏|夕阳|落日|晚霞", txt):
        return "dusk"
    if re.search(r"清晨|晨光|黎明|朝霞", txt):
        return "dawn"
    if re.search(r"正午|午后|白昼|烈日", txt):
        return "day"
    return default


def build_preview_html(room: dict, colors: dict | None = None, light: str = "", *,
                       view: str = "both", lamp_mode: str = "",
                       occupants: list[dict] | None = None,
                       highlight_token: str = "") -> str:
    """生成零外链、零 SSE 的房间静态 HTML（支持双视图验收或含人物位置的等距单视图供生图/偏移校准）。"""
    theme = dict(colors or config.web_theme_payload("room"))
    from comm.room_time import phase_at, room_ambience
    from comm.comm_visuals import placed_geometry
    resolved_light = light if light in ("dawn", "day", "dusk", "night") else phase_at()
    amb = room_ambience(room, resolved_light)
    resolved_lamp = str(lamp_mode or room.get("lamp_mode") or "off").strip().lower()
    if resolved_lamp not in ("off", "lamp", "ceiling"):
        resolved_lamp = "off"
    state = {
        "colors": theme,
        "lamp_mode": resolved_lamp,
        "show_pin_avatar": False,
        "highlight_token": str(highlight_token or ""),
        "room": {
            "id": str(room.get("id") or "preview"),
            "name": str(room.get("name") or "未命名房间"),
            "theme": str(room.get("theme") or ""),
            "ambience": amb,
            "locked_inside": bool(room.get("locked_inside")),
        },
        "layout": map_layout(room["layout"]) if room.get("layout") else {"version": 1, "ratio": 1.32, "style": "room", "floor_tone": "wood", "items": []},
        "hotspots": [],
        "doors": [],
        "desk_items": list(room.get("desk_items") or []),
        "cabinet": room.get("cabinet") or {"enabled": False, "layers": {"top": [], "middle": [], "bottom": []}},
        "dropped_clothing": placed_geometry(room, []),
        "local_lights": room.get("_visual", {}).get("switches", []),
        "occupants": list(occupants or []),
    }
    css_vars = "; ".join([
        f"--bg: {theme.get('bg') or '#f4f6fa'}",
        f"--bg-card: {theme.get('bg_card') or '#ffffff'}",
        f"--border: {theme.get('border') or '#d5dce6'}",
        f"--text: {theme.get('text') or '#1f2733'}",
        f"--text-dim: {theme.get('text_dim') or '#64748b'}",
        f"--accent: {theme.get('accent') or '#526da5'}",
        f"--gold: {'#d1af7a' if str(theme.get('name') or '').endswith('dark') else '#ac8958'}",
    ])
    safe_state = json.dumps(state, ensure_ascii=False).replace("</", "<\\/")
    safe_theme_name = json.dumps(str(theme.get("name") or "serene"))
    safe_light = json.dumps(resolved_light)
    room_name = str(room.get("name") or "未命名房间").replace("&", "&amp;").replace("<", "&lt;")
    room_theme = str(room.get("theme") or "").replace("&", "&amp;").replace("<", "&lt;")
    single_iso = (view == "iso")
    grid_css = "grid-template-columns: 1fr;" if single_iso else "grid-template-columns: 1.18fr 1fr;"
    grid_html = (
        '<div class="scene-stage is-preview" id="pvIso"></div>'
        if single_iso else
        '<div class="scene-stage is-preview" id="pvIso"></div>\n    <div class="scene-stage is-preview" id="pvPlan"></div>'
    )
    render_js = (
        'window.RoomScene.render(document.getElementById("pvIso"), ST, { mode: "iso", light: LIGHT });'
        if single_iso else
        'window.RoomScene.render(document.getElementById("pvIso"), ST, { mode: "iso", light: LIGHT });\nwindow.RoomScene.render(document.getElementById("pvPlan"), ST, { mode: "plan", light: LIGHT });'
    )
    subtitle = "等距剖面（含当前位置与照明状态）" if single_iso else "左：等距剖面 / 右：平面蓝图（用于 AI 验收）"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
:root {{ {css_vars}; }}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0; padding: 0; width: 100%; height: 100%;
  background: var(--bg); color: var(--text);
  font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
  overflow: hidden;
}}
.pv-wrap {{
  display: flex; flex-direction: column; width: 100vw; height: 100vh;
  padding: 16px 18px; gap: 10px;
}}
.pv-hdr {{
  display: flex; align-items: baseline; gap: 12px;
  border-bottom: 1px solid color-mix(in srgb, var(--text) 12%, var(--border));
  padding-bottom: 6px;
}}
.pv-title {{ font-size: 16px; font-weight: 700; }}
.pv-meta {{ font-size: 12px; color: var(--text-dim); }}
.pv-grid {{
  flex: 1; min-height: 0;
  display: grid; {grid_css} gap: 14px;
}}
.scene-stage {{ width: 100%; height: 100%; }}
{SCENE_CSS}
</style>
</head>
<body>
<div class="pv-wrap">
  <div class="pv-hdr">
    <div class="pv-title">{room_name}</div>
    <div class="pv-meta">{room_theme} · {subtitle}</div>
  </div>
  <div class="pv-grid">
    {grid_html}
  </div>
</div>
<script>{SCENE_JS}</script>
<script>
document.documentElement.dataset.themeName = {safe_theme_name};
const ST = {safe_state};
const LIGHT = {safe_light};
{render_js}
</script>
</body>
</html>
"""


def _long_path(path: str) -> str:
    """将 Windows 8.3 短路径（如 DEFAUL~1）还原为完整长路径，避免 Edge 拒绝写入 user-data-dir。"""
    if not path or os.name != "nt":
        return path
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(max(1024, len(path) * 2))
        n = ctypes.windll.kernel32.GetLongPathNameW(path, buf, len(buf))
        if 0 < n < len(buf):
            return buf.value
    except Exception:
        pass
    return path


def capture_room_preview(
    room: dict,
    colors: dict | None = None,
    light: str = "",
    timeout: float = 30.0,
    *,
    view: str = "both",
    lamp_mode: str = "",
    occupants: list[dict] | None = None,
    highlight_token: str = "",
) -> bytes | None:
    """用无头 Edge/Chrome 渲染双视图或含人物等距单视图并返回 PNG 字节；无浏览器或失败时返回 None。"""
    browser = find_headless_browser()
    if not browser or not isinstance(room, dict) or not room.get("layout"):
        return None
    # 不用 tempfile.mkdtemp()：Python 3.13 在 Windows 上对 0o700 创建仅管理员可读写 ACL，
    # 而 OIT 以管理员运行、Edge 无头模式会降权为普通用户，导致 "We couldn't create the data directory"。
    # 改用 os.makedirs 继承 Temp\OIT\misc 的正常 ACL，并在 finally 中清理。
    base_dir = _long_path(os.path.abspath(tempstore.path("misc")))
    tmpdir = os.path.join(base_dir, f"room_preview_{uuid.uuid4().hex[:12]}")
    os.makedirs(tmpdir, exist_ok=True)
    try:
        html_path = os.path.join(tmpdir, "preview.html")
        png_path = os.path.join(tmpdir, "preview.png")
        prof_dir = os.path.join(tmpdir, "prof")
        os.makedirs(prof_dir, exist_ok=True)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(build_preview_html(
                room, colors=colors, light=light, view=view,
                lamp_mode=lamp_mode, occupants=occupants, highlight_token=highlight_token,
            ))
        target_url = "file:///" + html_path.replace("\\", "/")
        win_size = "--window-size=900,660" if view == "iso" else "--window-size=1280,620"
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-sandbox",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-crash-reporter",
            "--disable-extensions",
            "--disable-sync",
            "--disable-background-networking",
            f"--user-data-dir={prof_dir}",
            win_size,
            "--virtual-time-budget=900",
            f"--screenshot={png_path}",
            target_url,
        ]
        kwargs = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "timeout": max(5.0, float(timeout)),
            "check": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(cmd, **kwargs)
        if not os.path.isfile(png_path):
            return None
        with open(png_path, "rb") as f:
            raw = f.read()
        if len(raw) < 2000 or raw[:8] != PNG_MAGIC:
            return None
        return raw
    except Exception:
        return None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
