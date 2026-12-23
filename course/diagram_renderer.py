# -*- coding: utf-8 -*-
"""通用理科题目 SVG 绘图引擎：将结构化 diagram_spec 确定性渲染为清晰 SVG，并支持安全降级到原始 diagram_svg。"""

from __future__ import annotations

import html
import math
import re
from typing import Any
from xml.etree import ElementTree as ET

from .precision_diagrams import render_precision_diagram

_SVG_ALLOWED_TAGS = frozenset({
    "svg", "g", "path", "rect", "circle", "ellipse", "line",
    "polyline", "polygon", "text", "tspan", "defs", "marker",
    "lineargradient", "radialgradient", "stop", "clippath", "title", "desc",
})
_SVG_ALLOWED_ATTRS = frozenset({
    "viewbox", "width", "height", "x", "y", "x1", "y1", "x2", "y2",
    "cx", "cy", "r", "rx", "ry", "d", "points", "fill", "fill-opacity",
    "fill-rule", "stroke", "stroke-width", "stroke-dasharray",
    "stroke-linecap", "stroke-linejoin", "stroke-opacity", "opacity",
    "transform", "font-size", "font-weight", "font-family", "text-anchor",
    "dominant-baseline", "dx", "dy", "id", "marker-start", "marker-mid",
    "marker-end", "markerwidth", "markerheight", "refx", "refy", "orient",
    "offset", "stop-color", "stop-opacity", "clip-path", "style",
    "preserveaspectratio",
})
_SVG_ALLOWED_STYLE_PROPS = frozenset({
    "width", "max-width", "height", "display", "background", "background-color",
    "border", "border-radius", "font-size", "font-weight", "font-family",
    "color", "fill", "stroke", "stroke-width", "opacity", "margin",
})
_DANGEROUS_VAL_RE = re.compile(r"(?:javascript|vbscript|data\s*:|expression\s*\(|@import|url\s*\(\s*['\"]?\s*(?!#))", re.I)


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _sanitize_style_attr(val: str) -> str:
    safe_parts: list[str] = []
    for decl in str(val or "").split(";"):
        if ":" not in decl:
            continue
        k, v = decl.split(":", 1)
        kl = k.strip().lower()
        vs = v.strip()
        if kl in _SVG_ALLOWED_STYLE_PROPS and vs and not _DANGEROUS_VAL_RE.search(html.unescape(vs)):
            safe_parts.append(f"{kl}:{vs}")
    return ";".join(safe_parts)


def _sanitize_svg_elem(elem: ET.Element) -> ET.Element | None:
    local = _strip_ns(elem.tag)
    if local.lower() not in _SVG_ALLOWED_TAGS:
        return None
    clean = ET.Element(local)
    for k, v in elem.attrib.items():
        ak = _strip_ns(k)
        akl = ak.lower()
        if akl.startswith("on") or akl in ("href", "xlink:href"):
            continue
        if akl not in _SVG_ALLOWED_ATTRS:
            continue
        vs = str(v or "")
        if akl == "style":
            vs = _sanitize_style_attr(vs)
            if not vs:
                continue
        elif _DANGEROUS_VAL_RE.search(html.unescape(vs)):
            continue
        clean.attrib[ak] = vs
    if elem.text:
        clean.text = elem.text
    for child in elem:
        c_clean = _sanitize_svg_elem(child)
        if c_clean is not None:
            if child.tail:
                c_clean.tail = child.tail
            clean.append(c_clean)
    return clean


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        v = float(val)
        return v if math.isfinite(v) else default
    except Exception:
        return default


def _safe_int(val: Any, default: int = 0, lo: int = -10000, hi: int = 10000) -> int:
    try:
        v = int(float(val))
        return max(lo, min(hi, v))
    except Exception:
        return default


_HTML_ENTITY_MAP = {
    "&nbsp;": "&#160;", "&deg;": "°", "&times;": "×", "&divide;": "÷", "&plusmn;": "±",
    "&alpha;": "α", "&beta;": "β", "&gamma;": "γ", "&delta;": "δ", "&Delta;": "Δ",
    "&theta;": "θ", "&pi;": "π", "&mu;": "μ", "&Omega;": "Ω", "&omega;": "ω",
    "&lambda;": "λ", "&sigma;": "σ", "&le;": "≤", "&ge;": "≥", "&ne;": "≠",
    "&rarr;": "→", "&larr;": "←", "&harr;": "↔", "&middot;": "·", "&minus;": "−",
}


def sanitize_svg(svg: str) -> str:
    """使用严格 XML 白名单净化 SVG，仅保留安全几何与文本元素，防止脚本/样式/外链注入。"""
    s = str(svg or "").strip()
    if not s or "<svg" not in s.lower():
        return ""
    m = re.search(r"<svg\b[\s\S]*?</svg>", s, flags=re.I)
    if not m:
        return ""
    fragment = m.group(0)
    for ent, ch in _HTML_ENTITY_MAP.items():
        if ent in fragment:
            fragment = fragment.replace(ent, ch)
    try:
        root = ET.fromstring(fragment)
    except ET.ParseError:
        return ""
    if _strip_ns(root.tag).lower() != "svg":
        return ""
    clean_root = _sanitize_svg_elem(root)
    if clean_root is None:
        return ""
    clean_root.attrib.setdefault("xmlns", "http://www.w3.org/2000/svg")
    return ET.tostring(clean_root, encoding="unicode")


def _e(text: Any) -> str:
    return html.escape(str(text or ""), quote=True)


def _render_xy_plot(spec: dict[str, Any]) -> str:
    """渲染通用二维坐标系图像（v-t / x-t / U-I / p-V / 平衡转化率-T / 滴定曲线 / 反应历程能量图）。"""
    title = _e(spec.get("title") or "")
    x_label = _e(spec.get("x_label") or "x")
    y_label = _e(spec.get("y_label") or "y")
    series = spec.get("series") or []
    markers = spec.get("markers") or []

    all_x: list[float] = []
    all_y: list[float] = []
    for s in series:
        for pt in (s.get("points") or []):
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    fx, fy = float(pt[0]), float(pt[1])
                    if math.isfinite(fx) and math.isfinite(fy):
                        all_x.append(fx)
                        all_y.append(fy)
                except Exception:
                    pass
    for m in markers:
        try:
            fx, fy = float(m["x"]), float(m["y"])
            if math.isfinite(fx) and math.isfinite(fy):
                all_x.append(fx)
                all_y.append(fy)
        except Exception:
            pass

    if not all_x or not all_y:
        return ""

    x_range = spec.get("x_range")
    y_range = spec.get("y_range")
    xmin = _safe_float(x_range[0], min(0.0, min(all_x))) if isinstance(x_range, (list, tuple)) and len(x_range) >= 2 else min(0.0, min(all_x))
    xmax = _safe_float(x_range[1], max(all_x)) if isinstance(x_range, (list, tuple)) and len(x_range) >= 2 else max(all_x)
    ymin = _safe_float(y_range[0], min(0.0, min(all_y))) if isinstance(y_range, (list, tuple)) and len(y_range) >= 2 else min(0.0, min(all_y))
    ymax = _safe_float(y_range[1], max(all_y)) if isinstance(y_range, (list, tuple)) and len(y_range) >= 2 else max(all_y)
    if not (xmax > xmin):
        xmax = xmin + 1.0
    if not (ymax > ymin):
        ymax = ymin + 1.0

    w, h = 540, 240
    pl, pr, pt_pad, pb = 62, 56, 36, 44
    pw, ph = w - pl - pr, h - pt_pad - pb

    def sx(x: float) -> float:
        return pl + (x - xmin) / (xmax - xmin) * pw

    def sy(y: float) -> float:
        return pt_pad + ph - (y - ymin) / (ymax - ymin) * ph

    palette = ["#243d33", "#882d21", "#355c7d", "#72531c"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        'style="width:100%;max-width:540px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">',
        '<defs><marker id="xyArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#1f302b"/></marker></defs>',
    ]
    if title:
        parts.append(f'<text x="{w / 2:.1f}" y="20" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">{title}</text>')

    # 网格与刻度
    for i in range(1, 5):
        yv = ymin + (ymax - ymin) * i / 4.0
        yp = sy(yv)
        parts.append(f'<line x1="{pl}" y1="{yp:.1f}" x2="{w - pr}" y2="{yp:.1f}" stroke="#e3eadc" stroke-dasharray="3 3" stroke-width="1"/>')
        parts.append(f'<text x="{pl - 6}" y="{yp + 4:.1f}" text-anchor="end" font-size="10.5" fill="#526459">{yv:g}</text>')
    parts.append(f'<text x="{pl - 6}" y="{sy(ymin) + 4:.1f}" text-anchor="end" font-size="10.5" fill="#526459">{ymin:g}</text>')

    for i in range(5):
        xv = xmin + (xmax - xmin) * i / 4.0
        xp = sx(xv)
        parts.append(f'<text x="{xp:.1f}" y="{h - pb + 16}" text-anchor="middle" font-size="10.5" fill="#526459">{xv:g}</text>')

    # 坐标轴
    parts.append(f'<line x1="{pl}" y1="{h - pb}" x2="{w - pr + 14}" y2="{h - pb}" stroke="#1f302b" stroke-width="1.5" marker-end="url(#xyArr)"/>')
    parts.append(f'<line x1="{pl}" y1="{h - pb}" x2="{pl}" y2="{pt_pad - 10}" stroke="#1f302b" stroke-width="1.5" marker-end="url(#xyArr)"/>')
    parts.append(f'<text x="{w - pr + 18}" y="{h - pb + 4}" font-size="11.5" fill="#1f302b">{x_label}</text>')
    parts.append(f'<text x="{pl - 6}" y="{pt_pad - 14}" text-anchor="end" font-size="11" fill="#1f302b">{y_label}</text>')

    # 曲线与图例
    for idx, s in enumerate(series):
        pts_raw = s.get("points") or []
        coords = []
        for pt in pts_raw:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    xv, yv = float(pt[0]), float(pt[1])
                    if math.isfinite(xv) and math.isfinite(yv):
                        coords.append((sx(xv), sy(yv)))
                except Exception:
                    pass
        if len(coords) < 2:
            continue
        color = _e(s.get("color") or palette[idx % len(palette)])
        dash = ' stroke-dasharray="6 3"' if s.get("dashed") else ""
        if s.get("shade"):
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords) + f" {coords[-1][0]:.1f},{sy(ymin):.1f} {coords[0][0]:.1f},{sy(ymin):.1f}"
            parts.append(f'<polygon points="{poly}" fill="{color}" opacity="0.16"/>')
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in coords)
        parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.3"{dash}/>')
        sname = _e(s.get("name") or "")
        if sname:
            lx = pl + 12 + (idx % 3) * 150
            ly = pt_pad + 12 + (idx // 3) * 16
            parts.append(f'<line x1="{lx}" y1="{ly - 4}" x2="{lx + 18}" y2="{ly - 4}" stroke="{color}" stroke-width="2.3"{dash}/>')
            parts.append(f'<text x="{lx + 24}" y="{ly}" font-size="11" font-weight="700" fill="{color}">{sname}</text>')

    # 关键标注点
    for m in markers:
        try:
            xv, yv = float(m["x"]), float(m["y"])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            mx, my = sx(xv), sy(yv)
        except Exception:
            continue
        mlabel = _e(m.get("label") or "")
        mcolor = _e(m.get("color") or "#882d21")
        parts.append(f'<line x1="{mx:.1f}" y1="{h - pb}" x2="{mx:.1f}" y2="{my:.1f}" stroke="#829384" stroke-dasharray="3 3"/>')
        parts.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="3.8" fill="{mcolor}"/>')
        if mlabel:
            parts.append(f'<text x="{mx + 6:.1f}" y="{my - 6:.1f}" font-size="10.5" font-weight="700" fill="{mcolor}">{mlabel}</text>')

    parts.append("</svg>")
    return "".join(parts)


def _render_flow_scheme(spec: dict[str, Any]) -> str:
    """渲染化学合成路线 / 工业流程框图（自动按每行最多 4 节点换行排版）。"""
    title = _e(spec.get("title") or "反应/工艺流程图")
    steps = spec.get("steps") or []
    if not steps:
        return ""
    per_row = 4
    rows = [steps[i : i + per_row] for i in range(0, len(steps), per_row)]
    w = 660
    row_h = 92
    h = 44 + len(rows) * row_h
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        'style="width:100%;max-width:660px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">',
        '<defs><marker id="flArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#243d33"/></marker></defs>',
        f'<text x="{w / 2:.1f}" y="22" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">{title}</text>',
    ]
    box_w, box_h, gap = 104, 42, 62
    for r_idx, row in enumerate(rows):
        y = 42 + r_idx * row_h
        for c_idx, st in enumerate(row):
            x = 24 + c_idx * (box_w + gap)
            label = _e(st.get("label") or "")
            sub = _e(st.get("sub") or "")
            highlight = bool(st.get("highlight"))
            fill = "#dcebdd" if highlight else "#eff2e9"
            parts.append(f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="6" fill="{fill}" stroke="#365344" stroke-width="1.4"/>')
            if sub:
                parts.append(f'<text x="{x + box_w / 2:.1f}" y="{y + 18}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1f302b">{label}</text>')
                parts.append(f'<text x="{x + box_w / 2:.1f}" y="{y + 34}" text-anchor="middle" font-size="10" fill="#526459">{sub}</text>')
            else:
                parts.append(f'<text x="{x + box_w / 2:.1f}" y="{y + 25}" text-anchor="middle" font-size="12" font-weight="700" fill="#1f302b">{label}</text>')
            # 连接下一个节点
            top_lbl = _e(st.get("next_top") or "")
            bot_lbl = _e(st.get("next_bottom") or "")
            if c_idx < len(row) - 1:
                x1, x2, ym = x + box_w + 3, x + box_w + gap - 5, y + box_h / 2
                parts.append(f'<line x1="{x1}" y1="{ym:.1f}" x2="{x2}" y2="{ym:.1f}" stroke="#243d33" stroke-width="1.5" marker-end="url(#flArr)"/>')
                if top_lbl:
                    parts.append(f'<text x="{(x1 + x2) / 2:.1f}" y="{ym - 6:.1f}" text-anchor="middle" font-size="9.5" fill="#526459">{top_lbl}</text>')
                if bot_lbl:
                    parts.append(f'<text x="{(x1 + x2) / 2:.1f}" y="{ym + 13:.1f}" text-anchor="middle" font-size="9.5" fill="#526459">{bot_lbl}</text>')
            elif r_idx < len(rows) - 1:
                # 折返箭头到下一行首节点
                sx1, sy1 = x + box_w / 2, y + box_h + 2
                mid_y = y + box_h + 22
                tx2, ty2 = 24 + box_w / 2, y + row_h - 4
                parts.append(f'<path d="M {sx1:.1f} {sy1:.1f} L {sx1:.1f} {mid_y:.1f} L {tx2:.1f} {mid_y:.1f} L {tx2:.1f} {ty2:.1f}" fill="none" stroke="#243d33" stroke-width="1.4" marker-end="url(#flArr)"/>')
                if top_lbl:
                    parts.append(f'<text x="{w / 2:.1f}" y="{mid_y - 5:.1f}" text-anchor="middle" font-size="10" fill="#526459">{top_lbl}</text>')
                if bot_lbl:
                    parts.append(f'<text x="{w / 2:.1f}" y="{mid_y + 13:.1f}" text-anchor="middle" font-size="10" fill="#526459">{bot_lbl}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_physics_scene(spec: dict[str, Any]) -> str:
    """渲染通用物理示意图画布（支持地面、斜面、滑块、小球、矢量箭头、磁场区、连线与标注）。"""
    w = _safe_int(spec.get("width") or 480, 480, 120, 1200)
    h = _safe_int(spec.get("height") or 210, 210, 80, 900)
    title = _e(spec.get("title") or "")
    elements = spec.get("elements") or []
    if not elements:
        return ""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'style="width:100%;max-width:{w}px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">',
        '<defs><marker id="scArr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#243d33"/></marker></defs>',
    ]
    if title:
        parts.append(f'<text x="{w / 2:.1f}" y="20" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1f302b">{title}</text>')

    for el in elements:
        if not isinstance(el, dict):
            continue
        kind = str(el.get("type") or "").lower()
        if kind == "ground":
            y = _safe_float(el.get("y"), h - 30)
            parts.append(f'<line x1="{_safe_float(el.get("x1"), 24):.1f}" y1="{y:.1f}" x2="{_safe_float(el.get("x2"), w - 24):.1f}" y2="{y:.1f}" stroke="#1f302b" stroke-width="1.8"/>')
        elif kind == "incline":
            x1, y1 = _safe_float(el.get("x1"), 60), _safe_float(el.get("y1"), 170)
            x2, y2 = _safe_float(el.get("x2"), 340), _safe_float(el.get("y2"), 170)
            x3, y3 = _safe_float(el.get("x3"), 60), _safe_float(el.get("y3"), 60)
            parts.append(f'<polygon points="{x1:.1f},{y1:.1f} {x2:.1f},{y2:.1f} {x3:.1f},{y3:.1f}" fill="#eff2e9" stroke="#365344" stroke-width="1.5"/>')
            if el.get("label"):
                parts.append(f'<text x="{(x1 + x2 + x3) / 3:.1f}" y="{(y1 + y2 + y3) / 3:.1f}" text-anchor="middle" font-size="11" fill="#526459">{_e(el["label"])}</text>')
        elif kind == "block":
            x, y = _safe_float(el.get("x"), 100), _safe_float(el.get("y"), 120)
            bw, bh = max(1.0, _safe_float(el.get("w"), 56)), max(1.0, _safe_float(el.get("h"), 38))
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="4" fill="#dcebdd" stroke="#243d33" stroke-width="1.6"/>')
            if el.get("label"):
                parts.append(f'<text x="{x + bw / 2:.1f}" y="{y + bh / 2 + 4:.1f}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1f302b">{_e(el["label"])}</text>')
        elif kind == "circle":
            cx, cy, r = _safe_float(el.get("cx"), 120), _safe_float(el.get("cy"), 90), max(1.0, _safe_float(el.get("r"), 10))
            fill = _e(el.get("fill") or "#243d33")
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}" stroke="#1f302b" stroke-width="1.2"/>')
            if el.get("label"):
                parts.append(f'<text x="{cx:.1f}" y="{cy - r - 5:.1f}" text-anchor="middle" font-size="11" fill="#1f302b">{_e(el["label"])}</text>')
        elif kind == "vector":
            x1, y1 = _safe_float(el.get("x1"), 100), _safe_float(el.get("y1"), 100)
            x2, y2 = _safe_float(el.get("x2"), 180), _safe_float(el.get("y2"), 100)
            color = _e(el.get("color") or "#882d21")
            parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="2" marker-end="url(#scArr)"/>')
            if el.get("label"):
                parts.append(f'<text x="{(x1 + x2) / 2:.1f}" y="{(y1 + y2) / 2 - 7:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="{color}">{_e(el["label"])}</text>')
        elif kind == "field_region":
            x, y = _safe_float(el.get("x"), 180), _safe_float(el.get("y"), 40)
            rw, rh = max(10.0, min(float(w), _safe_float(el.get("w"), 180))), max(10.0, min(float(h), _safe_float(el.get("h"), 120)))
            sym = "×" if str(el.get("dir", "in")) == "in" else "•"
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="#eff2e9" fill-opacity="0.55" stroke="#829384" stroke-dasharray="4 3"/>')
            for gx in range(int(x + 22), int(x + rw - 10), 34):
                for gy in range(int(y + 24), int(y + rh - 8), 32):
                    parts.append(f'<text x="{gx}" y="{gy}" text-anchor="middle" font-size="12" fill="#526459">{sym}</text>')
            if el.get("label"):
                parts.append(f'<text x="{x + rw - 8:.1f}" y="{y + 16:.1f}" text-anchor="end" font-size="11" font-weight="700" fill="#243d33">{_e(el["label"])}</text>')
        elif kind == "line":
            dash = ' stroke-dasharray="5 3"' if el.get("dashed") else ""
            parts.append(
                f'<line x1="{_safe_float(el.get("x1"), 0):.1f}" y1="{_safe_float(el.get("y1"), 0):.1f}" '
                f'x2="{_safe_float(el.get("x2"), 100):.1f}" y2="{_safe_float(el.get("y2"), 100):.1f}" '
                f'stroke="{_e(el.get("color") or "#1f302b")}" stroke-width="1.6"{dash}/>'
            )
        elif kind == "text":
            parts.append(
                f'<text x="{_safe_float(el.get("x"), 100):.1f}" y="{_safe_float(el.get("y"), 100):.1f}" '
                f'text-anchor="middle" font-size="11.5" fill="{_e(el.get("color") or "#1f302b")}">{_e(el.get("label") or "")}</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def _render_bar_chart(spec: dict[str, Any]) -> str:
    """渲染生物/化学对照实验柱状图（支持分组标签与数值标注）。"""
    title = _e(spec.get("title") or "对照实验结果柱状图")
    y_label = _e(spec.get("y_label") or "相对值")
    bars = [b for b in (spec.get("bars") or []) if isinstance(b, dict)]
    if not bars:
        return ""
    vals = []
    for b in bars:
        try:
            fv = float(b.get("value", 0))
            vals.append(fv if math.isfinite(fv) else 0.0)
        except Exception:
            vals.append(0.0)
    vmin = min(0.0, min(vals))
    vmax = max(0.0, max(vals))
    if vmax <= vmin:
        vmax = vmin + 1.0
    span = (vmax - vmin) * 1.15
    w, h = 520, 230
    pl, pr, pt_pad, pb = 62, 30, 38, 48
    pw, ph = w - pl - pr, h - pt_pad - pb
    zero_y = pt_pad + (vmax / span) * ph if vmin < 0 else (h - pb)
    palette = ["#243d33", "#526459", "#882d21", "#72531c", "#355c7d"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        'style="width:100%;max-width:520px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">',
        f'<text x="{w / 2:.1f}" y="22" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">{title}</text>',
        f'<line x1="{pl}" y1="{zero_y:.1f}" x2="{w - pr}" y2="{zero_y:.1f}" stroke="#1f302b" stroke-width="1.5"/>',
        f'<line x1="{pl}" y1="{h - pb}" x2="{pl}" y2="{pt_pad - 6}" stroke="#1f302b" stroke-width="1.5"/>',
        f'<text x="{pl - 6}" y="{pt_pad - 10}" text-anchor="end" font-size="11" fill="#1f302b">{y_label}</text>',
    ]
    n = len(bars)
    slot = pw / max(1, n)
    bw = min(56.0, slot * 0.56)
    for i, b in enumerate(bars):
        v = vals[i]
        bh = abs(v) / span * ph
        x = pl + i * slot + (slot - bw) / 2
        y = (zero_y - bh) if v >= 0 else zero_y
        val_y = (y - 5) if v >= 0 else (y + bh + 12)
        color = _e(b.get("color") or palette[i % len(palette)])
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{color}" opacity="0.86"/>')
        parts.append(f'<text x="{x + bw / 2:.1f}" y="{val_y:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="#1f302b">{v:g}</text>')
        parts.append(f'<text x="{x + bw / 2:.1f}" y="{h - pb + 18}" text-anchor="middle" font-size="11" fill="#1f302b">{_e(b.get("label") or "")}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_gel_electrophoresis(spec: dict[str, Any]) -> str:
    """渲染 DNA 电泳条带图（用于遗传基因定位、PCR 鉴定与系谱分子检测题）。"""
    title = _e(spec.get("title") or "PCR 产物电泳条带图")
    lanes = spec.get("lanes") or []
    bands_ref = spec.get("band_labels") or ["条带1", "条带2", "条带3"]
    if not lanes:
        return ""
    w, h = 520, 215
    pl, pr, pt_pad, pb = 78, 24, 52, 24
    pw, ph = w - pl - pr, h - pt_pad - pb
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        'style="width:100%;max-width:520px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">',
        f'<text x="{w / 2:.1f}" y="20" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">{title}</text>',
        f'<rect x="{pl}" y="{pt_pad}" width="{pw}" height="{ph}" rx="4" fill="#eff2e9" stroke="#365344" stroke-width="1.3"/>',
    ]
    n_ref = max(1, len(bands_ref))
    for r_i, bl in enumerate(bands_ref):
        ry = pt_pad + (r_i + 0.5) * (ph / n_ref)
        parts.append(f'<line x1="{pl}" y1="{ry:.1f}" x2="{w - pr}" y2="{ry:.1f}" stroke="#d8ded0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pl - 8}" y="{ry + 4:.1f}" text-anchor="end" font-size="11" fill="#526459">{_e(bl)}</text>')
    slot = pw / max(1, len(lanes))
    for i, lane in enumerate(lanes):
        cx = pl + (i + 0.5) * slot
        parts.append(f'<text x="{cx:.1f}" y="{pt_pad - 10}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#1f302b">{_e(lane.get("name") or "")}</text>')
        for b_idx in (lane.get("bands") or []):
            try:
                bi = int(b_idx)
            except Exception:
                continue
            if 0 <= bi < n_ref:
                ry = pt_pad + (bi + 0.5) * (ph / n_ref)
                parts.append(f'<rect x="{cx - 18:.1f}" y="{ry - 4:.1f}" width="36" height="8" rx="2" fill="#243d33"/>')
    parts.append("</svg>")
    return "".join(parts)


def _render_pedigree(spec: dict[str, Any]) -> str:
    """渲染遗传系谱图（□ 正常男、■ 患病男、○ 正常女、● 患病女，含婚配线与亲子/同胞连线）。"""
    title = _e(spec.get("title") or "遗传系谱图")
    gens = spec.get("generations") or []
    if not gens:
        return ""
    w = 540
    row_h = 74
    h = 70 + len(gens) * row_h
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        'style="width:100%;max-width:540px;height:auto;display:block;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;">',
        f'<text x="{w / 2:.1f}" y="20" text-anchor="middle" font-size="13" font-weight="700" fill="#1f302b">{title}</text>',
        f'<text x="{w / 2:.1f}" y="36" text-anchor="middle" font-size="10" fill="#526459">□正常男 ■患病男 ○正常女 ●患病女</text>',
    ]
    roman = ["Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ"]
    pos: dict[str, tuple[float, float, int]] = {}
    for g_idx, gen in enumerate(gens):
        if not isinstance(gen, list):
            continue
        cy = 72 + g_idx * row_h
        n = max(1, len(gen))
        span = (w - 90) / n
        for i, p in enumerate(gen):
            pid = str((p or {}).get("id") or f"G{g_idx + 1}-{i + 1}")
            cx = 56 + (i + 0.5) * span
            pos[pid] = (cx, cy, g_idx)

    # 收集婚配与亲子关系（显式 couples/marriages + 个体 parents 字段 + 经典两亲本自动兜底）
    couples: list[tuple[str, str]] = []
    seen_couples: set[tuple[str, str]] = set()
    for pair in (spec.get("couples") or spec.get("marriages") or []):
        if isinstance(pair, (list, tuple)) and len(pair) >= 2:
            a, b = str(pair[0]), str(pair[1])
            if a in pos and b in pos and (a, b) not in seen_couples and (b, a) not in seen_couples:
                couples.append((a, b))
                seen_couples.add((a, b))

    children_by_couple: dict[tuple[str, str], list[str]] = {}
    has_explicit_parents = False
    for g_idx, gen in enumerate(gens):
        for i, p in enumerate(gen):
            pid = str((p or {}).get("id") or f"G{g_idx + 1}-{i + 1}")
            pars = (p or {}).get("parents") or []
            if isinstance(pars, (list, tuple)) and len(pars) >= 2:
                a, b = str(pars[0]), str(pars[1])
                if a in pos and b in pos:
                    has_explicit_parents = True
                    key = (a, b) if (a, b) in seen_couples else ((b, a) if (b, a) in seen_couples else (a, b))
                    if key not in seen_couples:
                        couples.append(key)
                        seen_couples.add(key)
                    children_by_couple.setdefault(key, []).append(pid)

    # 兼容未提供 couples/parents 的旧结构：若第 0 代恰好 2 人且有第 1 代，默认连成经典双亲与子代
    if not couples and not has_explicit_parents and len(gens) >= 2 and len(gens[0]) == 2:
        p0 = str((gens[0][0] or {}).get("id") or "G1-1")
        p1 = str((gens[0][1] or {}).get("id") or "G1-2")
        if p0 in pos and p1 in pos:
            couples.append((p0, p1))
            seen_couples.add((p0, p1))
            children_by_couple[(p0, p1)] = [
                str((c or {}).get("id") or f"G2-{ci + 1}") for ci, c in enumerate(gens[1])
            ]

    # 1) 先绘制婚配横线与亲子/同胞连线（置底不遮挡图形）
    for a, b in couples:
        ax, ay, _ = pos[a]
        bx, by, _ = pos[b]
        if abs(ay - by) < 1.0:
            x_lo, x_hi = min(ax, bx), max(ax, bx)
            parts.append(f'<line x1="{x_lo + 11:.1f}" y1="{ay:.1f}" x2="{x_hi - 11:.1f}" y2="{by:.1f}" stroke="#1f302b" stroke-width="1.5"/>')
            mid_x = (x_lo + x_hi) / 2.0
            kids = [k for k in children_by_couple.get((a, b), []) if k in pos]
            if kids:
                kid_y = pos[kids[0]][1]
                bar_y = ay + (kid_y - ay) * 0.56
                parts.append(f'<line x1="{mid_x:.1f}" y1="{ay:.1f}" x2="{mid_x:.1f}" y2="{bar_y:.1f}" stroke="#1f302b" stroke-width="1.4"/>')
                kxs = [pos[k][0] for k in kids]
                lx, rx = min(min(kxs), mid_x), max(max(kxs), mid_x)
                if rx - lx > 0.5:
                    parts.append(f'<line x1="{lx:.1f}" y1="{bar_y:.1f}" x2="{rx:.1f}" y2="{bar_y:.1f}" stroke="#1f302b" stroke-width="1.4"/>')
                for k in kids:
                    kx, ky, _ = pos[k]
                    parts.append(f'<line x1="{kx:.1f}" y1="{bar_y:.1f}" x2="{kx:.1f}" y2="{ky - 11:.1f}" stroke="#1f302b" stroke-width="1.4"/>')

    # 2) 绘制各世代标签与个体符号
    for g_idx, gen in enumerate(gens):
        cy = 58 + g_idx * row_h
        parts.append(f'<text x="26" y="{cy + 4}" font-size="12" font-weight="700" fill="#526459">{roman[g_idx] if g_idx < len(roman) else g_idx + 1}</text>')
        for i, p in enumerate(gen):
            pid = str((p or {}).get("id") or f"G{g_idx + 1}-{i + 1}")
            cx, _, _ = pos[pid]
            sex = str((p or {}).get("sex") or "M").upper()
            aff = bool((p or {}).get("affected"))
            carrier = bool((p or {}).get("carrier")) and not aff
            fill = "#243d33" if aff else "#fffef9"
            if sex == "M":
                parts.append(f'<rect x="{cx - 11:.1f}" y="{cy - 11:.1f}" width="22" height="22" fill="{fill}" stroke="#1f302b" stroke-width="1.6"/>')
            else:
                parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="11" fill="{fill}" stroke="#1f302b" stroke-width="1.6"/>')
            if carrier:
                parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.2" fill="#243d33"/>')
            parts.append(f'<text x="{cx:.1f}" y="{cy + 25:.1f}" text-anchor="middle" font-size="10.5" fill="#1f302b">{_e((p or {}).get("id") or "")}</text>')
    parts.append("</svg>")
    return "".join(parts)


def render_diagram(diagram_spec: Any = None, diagram_svg: str = "") -> str:
    """优先将结构化 diagram_spec 渲染为标准 SVG；若未提供或不支持则安全降级到 diagram_svg。"""
    if isinstance(diagram_spec, dict):
        dtype = str(diagram_spec.get("type") or "").strip().lower()
        rendered = ""
        try:
            rendered = render_precision_diagram(diagram_spec)
            if not rendered and dtype == "xy_plot":
                rendered = _render_xy_plot(diagram_spec)
            elif not rendered and dtype == "flow_scheme":
                rendered = _render_flow_scheme(diagram_spec)
            elif not rendered and dtype == "physics_scene":
                rendered = _render_physics_scene(diagram_spec)
            elif not rendered and dtype == "bar_chart":
                rendered = _render_bar_chart(diagram_spec)
            elif not rendered and dtype == "gel_electrophoresis":
                rendered = _render_gel_electrophoresis(diagram_spec)
            elif not rendered and dtype == "pedigree":
                rendered = _render_pedigree(diagram_spec)
        except Exception:
            rendered = ""
        if rendered:
            # 为内部 marker id 附加唯一短后缀，防止主视图与沉浸视图同时挂载同一 SVG 时 ID 冲突
            uid = f"{abs(hash(rendered)) & 0xFFFFF:05x}"
            for mid_name in ("xyArr", "flArr", "scArr"):
                if f'id="{mid_name}"' in rendered:
                    uniq = f"{mid_name}_{uid}"
                    rendered = rendered.replace(f'id="{mid_name}"', f'id="{uniq}"').replace(f'url(#{mid_name})', f'url(#{uniq})')
            return rendered
    return sanitize_svg(diagram_svg)


def render_annotation_overlay(
    annotations: list[dict[str, Any]] | None = None,
    *,
    first_error: dict[str, Any] | None = None,
    width: int = 1000,
    height: int = 1000,
) -> str:
    """根据归一化 [0..1] bbox 渲染透明底红笔批注 SVG 覆层，经严格白名单净化。"""
    w = max(100, min(4000, int(width or 1000)))
    h = max(100, min(4000, int(height or 1000)))
    items: list[dict[str, Any]] = []
    if isinstance(first_error, dict) and first_error.get("bbox"):
        items.append({
            "kind": "error_box",
            "bbox": first_error["bbox"],
            "text": str(first_error.get("error_type") or "首错处")[:16],
            "primary": True,
        })
    for ann in (annotations or [])[:8]:
        if isinstance(ann, dict) and ann.get("bbox"):
            items.append(ann)
    if not items:
        return ""

    uid = f"ov_{abs(hash(str(items))) & 0xFFFFF:05x}"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none">',
        f'<defs><marker id="{uid}_arr" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto">'
        f'<path d="M0,0 L8,3 L0,6 Z" fill="#dc2626"/></marker></defs>',
    ]
    for item in items:
        bbox = item.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            continue
        try:
            x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in bbox]
        except (TypeError, ValueError):
            continue
        if x2 <= x1 or y2 <= y1:
            continue
        px, py = x1 * w, y1 * h
        pw, ph = (x2 - x1) * w, (y2 - y1) * h
        kind = str(item.get("kind") or "error_box").strip().lower()
        label = _e(str(item.get("text") or "").strip()[:24])
        is_primary = bool(item.get("primary"))
        if kind == "correct_tick":
            tx, ty = px + pw * 0.85, py + ph * 0.5
            parts.append(
                f'<path d="M{tx - 18:.1f},{ty:.1f} L{tx - 6:.1f},{ty + 14:.1f} L{tx + 20:.1f},{ty - 16:.1f}" '
                f'fill="none" stroke="#16a34a" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
            )
            if label:
                parts.append(f'<text x="{px + 4:.1f}" y="{max(22.0, py - 6):.1f}" font-size="22" font-weight="700" fill="#15803d">{label}</text>')
        elif kind == "skip_step":
            parts.append(
                f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="8" '
                f'fill="#f59e0b" fill-opacity="0.08" stroke="#d97706" stroke-width="4" stroke-dasharray="10,6"/>'
            )
            if label:
                parts.append(f'<text x="{px:.1f}" y="{max(24.0, py - 8):.1f}" font-size="22" font-weight="700" fill="#b45309">{label}</text>')
        elif kind == "arrow":
            parts.append(
                f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{px + pw:.1f}" y2="{py + ph:.1f}" '
                f'stroke="#dc2626" stroke-width="5" marker-end="url(#{uid}_arr)"/>'
            )
            if label:
                parts.append(f'<text x="{px + pw * 0.5:.1f}" y="{max(24.0, py - 8):.1f}" font-size="22" font-weight="700" fill="#b91c1c">{label}</text>')
        elif kind == "label":
            if label:
                parts.append(
                    f'<rect x="{px:.1f}" y="{max(0.0, py - 26):.1f}" width="{max(64, len(label) * 24):.1f}" height="32" rx="6" fill="#dc2626" fill-opacity="0.9"/>'
                    f'<text x="{px + 8:.1f}" y="{max(22.0, py - 3):.1f}" font-size="20" font-weight="700" fill="#ffffff">{label}</text>'
                )
        else:
            sw = "5" if is_primary else "3.5"
            parts.append(
                f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="8" '
                f'fill="#dc2626" fill-opacity="{0.11 if is_primary else 0.06}" stroke="#dc2626" stroke-width="{sw}"/>'
            )
            if label:
                parts.append(
                    f'<rect x="{px:.1f}" y="{max(0.0, py - 30):.1f}" width="{max(68, len(label) * 24 + 14):.1f}" height="30" rx="6" fill="#dc2626"/>'
                    f'<text x="{px + 8:.1f}" y="{max(22.0, py - 8):.1f}" font-size="20" font-weight="700" fill="#ffffff">{label}</text>'
                )
    parts.append("</svg>")
    return sanitize_svg("".join(parts))
