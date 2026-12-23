# -*- coding: utf-8 -*-
"""高精度理科示意图：立体几何、化学结构/实验装置、物理电路/光学/受力。

这些渲染器只接受结构化数值参数，不运行模型或脚本，所有输出均可确定性复现。
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
from typing import Any, Iterable


_COLORS = {
    "ink": "#1f302b",
    "dim": "#526459",
    "muted": "#829384",
    "line": "#d8ded0",
    "paper": "#fffef9",
    "panel": "#eff2e9",
    "green": "#243d33",
    "red": "#882d21",
    "blue": "#355c7d",
    "ochre": "#72531c",
    "gold": "#b7791f",
    "purple": "#6b4c8a",
}
_PALETTE = ("#243d33", "#882d21", "#355c7d", "#72531c", "#6b4c8a", "#2f6f73")
_COLOR_RE = re.compile(r"^(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,20})$")


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _color(value: Any, default: str = "#1f302b") -> str:
    s = str(value or "").strip()
    if s.lower() == "none":
        return "none"
    return s if _COLOR_RE.match(s) else default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        v = float(value)
        return v if math.isfinite(v) else default
    except Exception:
        return default


def _int(value: Any, default: int = 0, lo: int = -10000, hi: int = 10000) -> int:
    try:
        v = int(float(value))
        return max(lo, min(hi, v))
    except Exception:
        return default


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _n(value: float, digits: int = 2) -> str:
    text = f"{float(value):.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _text_width(text: str, size: float) -> float:
    width = 0.0
    for ch in str(text):
        width += size * (0.58 if ord(ch) < 128 else 1.0)
    return width


def _calc_digest(spec: dict[str, Any]) -> str:
    try:
        raw = json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        raw = repr(spec)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:10]


def _svg_open(width: int, height: int, title: str = "") -> list[str]:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'style="width:100%;max-width:{width}px;height:auto;display:block;background:{_COLORS["paper"]};'
        f'border:1px solid {_COLORS["line"]};border-radius:8px;">',
    ]
    if title:
        parts.append(
            f'<text x="{width / 2:.1f}" y="21" text-anchor="middle" font-size="13" '
            f'font-weight="700" fill="{_COLORS["ink"]}">{_esc(title)}</text>'
        )
    return parts


def _halo_text(
    x: float,
    y: float,
    text: str,
    *,
    size: float = 12,
    color: str = "#1f302b",
    anchor: str = "middle",
    halo: bool = True,
    weight: str = "600",
    opacity: float = 0.88,
) -> str:
    label = _esc(text)
    if not label:
        return ""
    out: list[str] = []
    if halo:
        tw = _text_width(str(text), size) + 5
        rx = x - tw / 2 if anchor == "middle" else (x - tw + 3 if anchor == "end" else x - 3)
        out.append(
            f'<rect x="{rx:.1f}" y="{y - size * 0.95:.1f}" width="{tw:.1f}" height="{size * 1.4:.1f}" '
            f'rx="3" fill="{_COLORS["paper"]}" fill-opacity="{opacity:.2f}"/>'
        )
    out.append(
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{_n(size, 1)}" '
        f'font-weight="{weight}" fill="{_color(color)}">{label}</text>'
    )
    return "".join(out)


def _arrow_head(x1: float, y1: float, x2: float, y2: float, color: str, size: float = 7.0) -> str:
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 0.2:
        return ""
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    bx, by = x2 - ux * size, y2 - uy * size
    pts = (
        f"{_n(x2)},{_n(y2)} {_n(bx + px * size * 0.46)},{_n(by + py * size * 0.46)} "
        f"{_n(bx - px * size * 0.46)},{_n(by - py * size * 0.46)}"
    )
    return f'<polygon points="{pts}" fill="{_color(color)}"/>'


def _arrow_segment(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    color: str = "#1f302b",
    width: float = 1.8,
    head: float = 7.0,
    dashed: bool = False,
    both: bool = False,
) -> str:
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 0.1:
        return ""
    ux, uy = dx / length, dy / length
    sx, sy = x1 + ux * (head * 0.55 if both else 0), y1 + uy * (head * 0.55 if both else 0)
    ex, ey = x2 - ux * head * 0.55, y2 - uy * head * 0.55
    dash = ' stroke-dasharray="5 3"' if dashed else ""
    out = [
        f'<line x1="{_n(sx)}" y1="{_n(sy)}" x2="{_n(ex)}" y2="{_n(ey)}" '
        f'stroke="{_color(color)}" stroke-width="{_n(width)}"{dash}/>',
        _arrow_head(x1, y1, x2, y2, color, head),
    ]
    if both:
        out.append(_arrow_head(x2, y2, x1, y1, color, head))
    return "".join(out)


# ---------------------------------------------------------------------------
# 立体几何：真实三维坐标 → 斜二测/正交透视投影
# ---------------------------------------------------------------------------


def _parse_solid_vertices(raw: Any) -> dict[str, tuple[float, float, float]]:
    result: dict[str, tuple[float, float, float]] = {}
    if isinstance(raw, dict):
        for name, point in raw.items():
            if isinstance(point, (list, tuple)) and len(point) >= 3:
                x, y, z = (_float(point[0]), _float(point[1], 0.0), _float(point[2], 0.0))
                if all(math.isfinite(v) for v in (x, y, z)):
                    result[str(name)] = (x, y, z)
    elif isinstance(raw, list):
        for idx, point in enumerate(raw):
            if isinstance(point, dict):
                name = str(point.get("name") or point.get("id") or f"P{idx + 1}")
                xyz = point.get("xyz")
                if isinstance(xyz, (list, tuple)) and len(xyz) >= 3:
                    vals = xyz[:3]
                else:
                    vals = (point.get("x"), point.get("y"), point.get("z"))
                result[name] = tuple(_float(v) for v in vals)  # type: ignore[assignment]
            elif isinstance(point, (list, tuple)) and len(point) >= 3:
                # [x, y, z] 或 [x, y, z, "A"]
                name = str(point[3]) if len(point) >= 4 else f"P{idx + 1}"
                result[name] = tuple(_float(v) for v in point[:3])  # type: ignore[assignment]
    return result


def _solid_face_names(face: Any) -> list[str]:
    if isinstance(face, dict):
        raw = face.get("vertices") or face.get("points") or face.get("names") or []
    else:
        raw = face
    if not isinstance(raw, (list, tuple)):
        return []
    return [str(n) for n in raw]


def _newell_normal(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    nx = ny = nz = 0.0
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length < 1e-12:
        return (0.0, 0.0, 0.0)
    return (nx / length, ny / length, nz / length)


def _dot3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub3(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _solid_view(spec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    proj = spec.get("projection")
    if not isinstance(proj, dict):
        proj = {}
    kind = str(proj.get("kind") or "oblique").strip().lower()
    return (kind if kind in {"oblique", "orthographic", "isometric"} else "oblique"), proj


def _solid_projector(spec: dict[str, Any]):
    """返回 (project(point), view_direction)；view 指向观察者。"""
    kind, proj = _solid_view(spec)
    if kind == "oblique":
        angle = math.radians(_clamp(_float(proj.get("angle"), 45.0), -80.0, 80.0))
        k = _clamp(_float(proj.get("scale"), 0.5), 0.05, 1.2)
        ca, sa = math.cos(angle), math.sin(angle)

        def project(p: tuple[float, float, float]) -> tuple[float, float, float]:
            # 返回 (屏幕 x, 屏幕 y=向下, 深度)
            return (p[0] + k * ca * p[2], -(p[1] + k * sa * p[2]), _dot3(p, (k * ca, k * sa, -1.0)))

        return project, (k * ca, k * sa, -1.0)

    if kind == "isometric":
        az = math.radians(45.0)
        el = math.radians(35.264389682754654)
    else:
        az = math.radians(_float(proj.get("azimuth"), 35.0))
        el = math.radians(_clamp(_float(proj.get("elevation"), 20.0), -89.0, 89.0))
    ca, sa = math.cos(az), math.sin(az)
    ce, se = math.cos(el), math.sin(el)
    right = (-sa, ca, 0.0)
    up = (-se * ca, -se * sa, ce)
    view = (ce * ca, ce * sa, se)

    def project(p: tuple[float, float, float]) -> tuple[float, float, float]:
        return (_dot3(p, right), -_dot3(p, up), _dot3(p, view))

    return project, view


def _render_solid_geometry(spec: dict[str, Any]) -> str:
    """由真实三维坐标渲染立体几何图：自动隐藏线、辅助线、直角标记与尺寸线。"""
    vertices = _parse_solid_vertices(spec.get("vertices"))
    if not vertices:
        return ""
    title = str(spec.get("title") or "")
    project, view = _solid_projector(spec)
    centroid = (
        sum(p[0] for p in vertices.values()) / len(vertices),
        sum(p[1] for p in vertices.values()) / len(vertices),
        sum(p[2] for p in vertices.values()) / len(vertices),
    )

    faces: list[dict[str, Any]] = []
    raw_faces = spec.get("faces") or []
    if isinstance(raw_faces, (list, tuple)):
        for f_idx, raw in enumerate(raw_faces):
            names = _solid_face_names(raw)
            if len(names) < 3 or any(n not in vertices for n in names):
                continue
            pts3 = [vertices[n] for n in names]
            normal = _newell_normal(pts3)
            center = (
                sum(p[0] for p in pts3) / len(pts3),
                sum(p[1] for p in pts3) / len(pts3),
                sum(p[2] for p in pts3) / len(pts3),
            )
            if _dot3(normal, _sub3(center, centroid)) < 0:
                normal = (-normal[0], -normal[1], -normal[2])
            fill = raw.get("fill") if isinstance(raw, dict) else None
            faces.append({
                "names": names,
                "normal": normal,
                "center": center,
                "fill": _color(fill, _PALETTE[f_idx % len(_PALETTE)]),
                "opacity": _clamp(_float(raw.get("opacity") if isinstance(raw, dict) else None, 0.10), 0.02, 0.42),
                "visible": _dot3(normal, view) > 1e-8,
                "stroke": _color(raw.get("stroke"), "none") if isinstance(raw, dict) else "none",
                "stroke_width": _clamp(_float(raw.get("stroke_width") if isinstance(raw, dict) else None, 1.0), 0.4, 2.4),
            })

    edge_incidence: dict[tuple[str, str], set[int]] = {}
    derived_edges: list[tuple[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()
    for f_idx, face in enumerate(faces):
        name_list = face["names"]
        for i, a in enumerate(name_list):
            b = name_list[(i + 1) % len(name_list)]
            key = tuple(sorted((a, b)))
            edge_incidence.setdefault(key, set()).add(f_idx)
            if key not in seen_edges:
                seen_edges.add(key)
                derived_edges.append((key[0], key[1]))

    raw_edges = spec.get("edges")
    if raw_edges is None:
        raw_edges = [{"from": a, "to": b} for a, b in derived_edges]
    edges: list[dict[str, Any]] = []
    if isinstance(raw_edges, (list, tuple)):
        for raw in raw_edges:
            if isinstance(raw, dict):
                a = raw.get("from") or raw.get("a")
                b = raw.get("to") or raw.get("b")
                data = raw
            elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
                a, b, data = raw[0], raw[1], {}
            else:
                continue
            a, b = str(a or ""), str(b or "")
            if a not in vertices or b not in vertices or a == b:
                continue
            key = tuple(sorted((a, b)))
            explicit_hidden = data.get("hidden") if isinstance(data, dict) else None
            if isinstance(explicit_hidden, bool):
                hidden = explicit_hidden
            elif bool(spec.get("auto_hidden", bool(faces))) and edge_incidence.get(key):
                hidden = not any(faces[fi]["visible"] for fi in edge_incidence[key])
            else:
                hidden = False
            edges.append({
                "a": a,
                "b": b,
                "hidden": hidden,
                "dashed": bool(data.get("dashed")) if isinstance(data, dict) else False,
                "color": _color(data.get("color") if isinstance(data, dict) else None,
                                _COLORS["muted"] if hidden else _COLORS["ink"]),
                "width": _clamp(_float(data.get("width") if isinstance(data, dict) else None,
                                       1.15 if hidden else 1.8), 0.6, 4.0),
                "label": str(data.get("label") or "")[:40] if isinstance(data, dict) else "",
                "aux": bool(data.get("aux")) if isinstance(data, dict) else False,
            })

    projected = {name: project(p) for name, p in vertices.items()}
    xs = [p[0] for p in projected.values()]
    ys = [p[1] for p in projected.values()]
    width = _int(spec.get("width") or 560, 560, 320, 1100)
    height = _int(spec.get("height") or 360, 360, 220, 900)
    title_h = 30 if title else 8
    pad_x, pad_b, pad_t = 48.0, 34.0, 28.0 + title_h
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    scale = min((width - pad_x * 2) / max(span_x, 1e-6), (height - pad_t - pad_b) / max(span_y, 1e-6))
    scale = _clamp(scale, 0.05, 800.0)
    offset_x = (width - span_x * scale) / 2 - min(xs) * scale
    offset_y = pad_t + (height - pad_t - pad_b - span_y * scale) / 2 - min(ys) * scale
    p2d = {name: (v[0] * scale + offset_x, v[1] * scale + offset_y) for name, v in projected.items()}
    depth = {name: projected[name][2] for name in projected}

    parts = _svg_open(width, height, title)
    # 半透明面按远到近涂色，便于分辨遮挡关系。
    for face in sorted(faces, key=lambda f: _dot3(f["center"], view)):
        pts = " ".join(f"{_n(p2d[n][0], 1)},{_n(p2d[n][1], 1)}" for n in face["names"])
        if face["fill"] != "none":
            parts.append(
                f'<polygon points="{pts}" fill="{face["fill"]}" fill-opacity="{_n(face["opacity"], 2)}" '
                f'stroke="{face["stroke"]}" stroke-width="{_n(face["stroke_width"], 2)}"/>'
            )

    # 隐藏线先行，实线覆盖其上。
    for want_hidden in (True, False):
        for edge in edges:
            if edge["hidden"] != want_hidden:
                continue
            p1, p2 = p2d[edge["a"]], p2d[edge["b"]]
            dash = ' stroke-dasharray="5 4"' if (edge["hidden"] or edge["dashed"]) else ""
            parts.append(
                f'<line x1="{_n(p1[0], 1)}" y1="{_n(p1[1], 1)}" x2="{_n(p2[0], 1)}" y2="{_n(p2[1], 1)}" '
                f'stroke="{edge["color"]}" stroke-width="{_n(edge["width"], 2)}" stroke-linecap="round"{dash}/>'
            )
            if edge["label"]:
                mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
                parts.append(_halo_text(mx, my + 4, edge["label"], size=11, color=edge["color"]))

    # 直角标记（[A, B, C] 表示 ∠ABC 的顶点在 B）。
    for raw in (spec.get("right_angles") or []):
        if isinstance(raw, dict):
            a = raw.get("from") or raw.get("a") or (raw.get("arms") or [None, None])[0]
            b = raw.get("vertex") or raw.get("at") or raw.get("b")
            c = raw.get("to") or raw.get("c") or (raw.get("arms") or [None, None])[-1]
        elif isinstance(raw, (list, tuple)) and len(raw) >= 3:
            a, b, c = raw[0], raw[1], raw[2]
        else:
            continue
        a, b, c = str(a or ""), str(b or ""), str(c or "")
        if a not in p2d or b not in p2d or c not in p2d:
            continue
        vx, vy = p2d[b]
        u1 = (p2d[a][0] - vx, p2d[a][1] - vy)
        u2 = (p2d[c][0] - vx, p2d[c][1] - vy)
        l1, l2 = math.hypot(*u1), math.hypot(*u2)
        if l1 < 1 or l2 < 1:
            continue
        s = _clamp(min(l1, l2) * 0.16, 8.0, 14.0)
        s1, s2 = (u1[0] / l1 * s, u1[1] / l1 * s), (u2[0] / l2 * s, u2[1] / l2 * s)
        poly = " ".join(f"{_n(vx + p[0], 1)},{_n(vy + p[1], 1)}"
                        for p in ((0, 0), s1, (s1[0] + s2[0], s1[1] + s2[1]), s2))
        parts.append(f'<polygon points="{poly}" fill="none" stroke="{_COLORS["red"]}" stroke-width="1.3"/>')

    # 角度弧可标注线面角/二面角的平面角（按投影后的夹角绘制，标签由题面给定）。
    for raw in (spec.get("angles") or []):
        if not isinstance(raw, dict):
            continue
        b = str(raw.get("vertex") or raw.get("at") or "")
        arms = raw.get("arms") or [raw.get("from"), raw.get("to")]
        if not isinstance(arms, (list, tuple)) or len(arms) < 2 or b not in p2d:
            continue
        a, c = str(arms[0]), str(arms[-1])
        if a not in p2d or c not in p2d:
            continue
        vx, vy = p2d[b]
        a1 = math.atan2(p2d[a][1] - vy, p2d[a][0] - vx)
        a2 = math.atan2(p2d[c][1] - vy, p2d[c][0] - vx)
        delta = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        radius = _clamp(_float(raw.get("radius"), 25.0), 10.0, 80.0)
        sx, sy = vx + radius * math.cos(a1), vy + radius * math.sin(a1)
        ex, ey = vx + radius * math.cos(a2), vy + radius * math.sin(a2)
        sweep = 1 if delta > 0 else 0
        parts.append(
            f'<path d="M {_n(sx, 1)} {_n(sy, 1)} A {_n(radius, 1)} {_n(radius, 1)} 0 0 {sweep} '
            f'{_n(ex, 1)} {_n(ey, 1)}" fill="none" stroke="{_COLORS["red"]}" stroke-width="1.3"/>'
        )
        label = str(raw.get("label") or "")
        if label:
            la = a1 + delta / 2
            lx, ly = vx + (radius + 16) * math.cos(la), vy + (radius + 16) * math.sin(la)
            parts.append(_halo_text(lx, ly + 4, label, size=11, color=_COLORS["red"]))

    # 尺寸线：两端箭头 + 延长线，默认标注真实三维距离。
    for raw in (spec.get("dimensions") or []):
        if isinstance(raw, dict):
            a = str(raw.get("from") or raw.get("a") or "")
            b = str(raw.get("to") or raw.get("b") or "")
            data = raw
        elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
            a, b, data = str(raw[0]), str(raw[1]), ({"label": raw[2]} if len(raw) >= 3 else {})
        else:
            continue
        if a not in p2d or b not in p2d:
            continue
        p_a, p_b = p2d[a], p2d[b]
        dx, dy = p_b[0] - p_a[0], p_b[1] - p_a[1]
        length = math.hypot(dx, dy)
        if length < 1.0:
            continue
        nx, ny = -dy / length, dx / length
        dist = _float(data.get("offset"), 18.0) if isinstance(data, dict) else 18.0
        if abs(dist) < 1:
            dist = 18.0
        a2 = (p_a[0] + nx * dist, p_a[1] + ny * dist)
        b2 = (p_b[0] + nx * dist, p_b[1] + ny * dist)
        sign = 1 if dist >= 0 else -1
        ext = 5.0 * sign
        col = _color(data.get("color") if isinstance(data, dict) else None, _COLORS["dim"])
        parts.append(
            f'<line x1="{_n(p_a[0], 1)}" y1="{_n(p_a[1], 1)}" x2="{_n(a2[0] + nx * ext, 1)}" '
            f'y2="{_n(a2[1] + ny * ext, 1)}" stroke="{col}" stroke-width="1" stroke-opacity="0.8"/>'
        )
        parts.append(
            f'<line x1="{_n(p_b[0], 1)}" y1="{_n(p_b[1], 1)}" x2="{_n(b2[0] + nx * ext, 1)}" '
            f'y2="{_n(b2[1] + ny * ext, 1)}" stroke="{col}" stroke-width="1" stroke-opacity="0.8"/>'
        )
        parts.append(_arrow_segment(a2[0], a2[1], b2[0], b2[1], color=col, width=1.1, head=6, both=True))
        label = str(data.get("label") or "") if isinstance(data, dict) else ""
        if not label:
            true_len = math.sqrt(sum((vertices[a][i] - vertices[b][i]) ** 2 for i in range(3)))
            label = _n(true_len, 2)
        lx, ly = (a2[0] + b2[0]) / 2 + nx * (12 if dist >= 0 else -12), \
                 (a2[1] + b2[1]) / 2 + ny * (12 if dist >= 0 else -12)
        parts.append(_halo_text(lx, ly + 4, label, size=11, color=col))

    # 顶点、标签。
    if spec.get("show_points", True):
        for name in vertices:
            px, py = p2d[name]
            parts.append(
                f'<circle cx="{_n(px, 1)}" cy="{_n(py, 1)}" r="2.7" fill="{_COLORS["ink"]}"/>'
            )
    if spec.get("show_labels", True):
        cx2 = sum(p[0] for p in p2d.values()) / len(p2d)
        cy2 = sum(p[1] for p in p2d.values()) / len(p2d)
        for name in vertices:
            px, py = p2d[name]
            vx, vy = px - cx2, py - cy2
            vl = math.hypot(vx, vy) or 1.0
            lx, ly = px + vx / vl * 15, py + vy / vl * 15
            anchor = "start" if vx > 4 else ("end" if vx < -4 else "middle")
            parts.append(_halo_text(lx, ly + 4, name, size=13, color=_COLORS["ink"], anchor=anchor))

    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 化学结构式：原子-键图、自动/指定坐标、隐式氢、多重键、楔形键/虚楔键
# ---------------------------------------------------------------------------


_VALENCE = {
    "H": 1, "B": 3, "C": 4, "N": 3, "O": 2, "F": 1, "Si": 4,
    "P": 3, "S": 2, "Cl": 1, "Br": 1, "I": 1,
}
_SUB_DIGITS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_SUP_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _element_symbol(value: Any) -> str:
    s = re.sub(r"[^A-Za-z]", "", str(value or "C"))
    if not s:
        return "C"
    return s[0].upper() + s[1:].lower()


def _charge_text(charge: Any) -> str:
    s = str(charge or "").strip().replace("−", "-").replace("+", "+")
    if not s:
        return ""
    signs = [ch for ch in s if ch in "+-"]
    if not signs:
        return ""
    sign = signs[-1]
    digits = "".join(ch for ch in s if ch.isdigit())
    if not digits and s.count(sign) > 1:
        digits = str(s.count(sign))
    sup = digits.translate(_SUP_DIGITS)
    # 常见输入写法 +2 / +1 显示为 2+；+ 显示为 ⁺。
    if digits in ("1", ""):
        return ("⁺" if sign == "+" else "⁻") * (int(digits) if digits else 1)
    return (sup, "⁺" if sign == "+" else "⁻")[0] + ("⁺" if sign == "+" else "⁻")


def _bond_order(value: Any) -> float:
    if isinstance(value, (list, tuple)):
        return float(len(value) or 1)
    s = str(value if value is not None else "1").strip().lower()
    if s in ("aromatic", "arom", "芳香", "苯"):
        return 1.5
    if s in ("single", "单键"):
        return 1.0
    if s in ("double", "双键"):
        return 2.0
    if s in ("triple", "三键"):
        return 3.0
    try:
        return _clamp(float(s), 1.0, 3.0)
    except Exception:
        return 1.0


def _chem_parse(spec: dict[str, Any]):
    raw_atoms = spec.get("atoms")
    if isinstance(raw_atoms, dict):
        items: list[dict[str, Any]] = []
        for aid, data in raw_atoms.items():
            item = dict(data) if isinstance(data, dict) else {"element": str(data or "C")}
            item.setdefault("id", str(aid))
            items.append(item)
    elif isinstance(raw_atoms, list):
        items = [dict(a) if isinstance(a, dict) else {"element": str(a or "C")} for a in raw_atoms]
    else:
        items = []
    atoms: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for idx, item in enumerate(items):
        aid = str(item.get("id") or item.get("name") or f"A{idx + 1}").strip()
        if not aid or aid in atoms:
            continue
        element = _element_symbol(item.get("element") or item.get("symbol") or "C")
        has_xy = ("x" in item and "y" in item and
                  math.isfinite(_float(item.get("x"), float("nan"))) and
                  math.isfinite(_float(item.get("y"), float("nan")))) if False else False
        try:
            x_raw = item.get("x")
            y_raw = item.get("y")
            has_xy = x_raw is not None and y_raw is not None and math.isfinite(float(x_raw)) and math.isfinite(float(y_raw))
        except Exception:
            has_xy = False
        atoms[aid] = {
            "id": aid,
            "element": element,
            "x": _float(item.get("x"), 0.0),
            "y": _float(item.get("y"), 0.0),
            "has_xy": has_xy,
            "label": item.get("label"),
            "charge": item.get("charge"),
            "hydrogens": item.get("hydrogens"),
            "implicit_h": bool(item.get("implicit_h", True)),
            "color": _color(item.get("color"), _COLORS["ink"]),
            "valence": item.get("valence"),
        }
        order.append(aid)

    bonds: list[dict[str, Any]] = []
    raw_bonds = spec.get("bonds") or []
    if isinstance(raw_bonds, (list, tuple)):
        for raw in raw_bonds:
            if not isinstance(raw, dict):
                continue
            a = str(raw.get("from") or raw.get("a") or raw.get("begin") or "")
            b = str(raw.get("to") or raw.get("b") or raw.get("end") or "")
            if a not in atoms or b not in atoms or a == b:
                continue
            bonds.append({
                "from": a,
                "to": b,
                "order": _bond_order(raw.get("order") or raw.get("type")),
                "stereo": str(raw.get("stereo") or raw.get("style") or "").strip().lower(),
                "color": _color(raw.get("color"), _COLORS["ink"]),
                "width": _clamp(_float(raw.get("width"), 1.8), 0.8, 4.0),
            })
    return atoms, order, bonds


def _chem_auto_layout(order: list[str], neighbors: dict[str, list[str]]) -> dict[str, tuple[float, float]]:
    """确定性的简化化学布局：环用正多边形，链用分层，复杂多环用弹簧布局。"""
    n = len(order)
    pos: dict[str, tuple[float, float]] = {}
    if n == 0:
        return pos
    if n == 1:
        return {order[0]: (0.0, 0.0)}

    # 通过叶子剥离找简单环（单环 + 支链的情况最常见）。
    degree = {aid: len(neighbors[aid]) for aid in order}
    queue = [aid for aid in order if degree.get(aid, 0) <= 1]
    removed: set[str] = set()
    while queue:
        cur = queue.pop()
        if cur in removed:
            continue
        removed.add(cur)
        for nb in neighbors[cur]:
            if nb in removed:
                continue
            degree[nb] = degree.get(nb, 0) - 1
            if degree[nb] <= 1:
                queue.append(nb)
    ring = [aid for aid in order if aid not in removed]
    if 3 <= len(ring) <= 8:
        side = 1.0
        radius = side / (2 * math.sin(math.pi / len(ring)))
        for i, aid in enumerate(ring):
            theta = -math.pi / 2 + i * 2 * math.pi / len(ring)
            pos[aid] = (radius * math.cos(theta), radius * math.sin(theta))
        # 从环向外画支链。
        assigned = set(ring)
        queue_nodes = list(ring)
        while queue_nodes:
            parent = queue_nodes.pop(0)
            px, py = pos[parent]
            base_ang = math.atan2(py, px) if abs(px) + abs(py) > 1e-8 else 0.0
            kids = [nb for nb in neighbors[parent] if nb not in assigned]
            if not kids:
                continue
            for k, child in enumerate(kids):
                if parent in ring:
                    ang = base_ang + (k - (len(kids) - 1) / 2) * math.radians(55)
                else:
                    ang = base_ang + (k - (len(kids) - 1) / 2) * math.radians(70)
                pos[child] = (px + math.cos(ang) * 1.0, py + math.sin(ang) * 1.0)
                assigned.add(child)
                queue_nodes.append(child)
        if len(pos) == n:
            return pos
        pos.clear()

    # 判断是否无环：边数 = 点数 - 1。
    edge_count = sum(len(neighbors[aid]) for aid in order) // 2
    if edge_count == n - 1:
        root = order[0]
        depth = {root: 0}
        q = [root]
        while q:
            cur = q.pop(0)
            for nb in neighbors[cur]:
                if nb not in depth:
                    depth[nb] = depth[cur] + 1
                    q.append(nb)
        levels: dict[int, list[str]] = {}
        for aid in order:
            levels.setdefault(depth.get(aid, 0), []).append(aid)
        for level, members in levels.items():
            for i, aid in enumerate(members):
                pos[aid] = (level * 1.18, (i - (len(members) - 1) / 2) * 1.05)
        return pos

    # 多环/复杂图：确定性弹簧布局（用圆作为初值）。
    ids = list(order)
    radius = max(1.0, n / (2 * math.pi))
    pos = {aid: (radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n))
           for i, aid in enumerate(ids)}
    index = {aid: i for i, aid in enumerate(ids)}
    edges = []
    for aid in ids:
        for nb in neighbors[aid]:
            if index[aid] < index[nb]:
                edges.append((aid, nb))
    k = 1.05
    for step in range(110):
        temp = 0.28 * (1 - step / 110) + 0.01
        disp = {aid: [0.0, 0.0] for aid in ids}
        for i, a in enumerate(ids):
            ax, ay = pos[a]
            for j in range(i + 1, n):
                b = ids[j]
                bx, by = pos[b]
                dx, dy = ax - bx, ay - by
                dist = max(0.03, math.hypot(dx, dy))
                force = k * k / dist
                ux, uy = dx / dist, dy / dist
                disp[a][0] += ux * force
                disp[a][1] += uy * force
                disp[b][0] -= ux * force
                disp[b][1] -= uy * force
        for a, b in edges:
            ax, ay = pos[a]
            bx, by = pos[b]
            dx, dy = ax - bx, ay - by
            dist = max(0.03, math.hypot(dx, dy))
            force = dist * dist / k
            ux, uy = dx / dist, dy / dist
            disp[a][0] -= ux * force
            disp[a][1] -= uy * force
            disp[b][0] += ux * force
            disp[b][1] += uy * force
        for aid in ids:
            dx, dy = disp[aid]
            length = math.hypot(dx, dy) or 1.0
            step_len = min(length, temp) / length
            pos[aid] = (pos[aid][0] + dx * step_len, pos[aid][1] + dy * step_len)
    # 归一化到键长约 1。
    if edges:
        lengths = [math.hypot(pos[a][0] - pos[b][0], pos[a][1] - pos[b][1]) for a, b in edges]
        med = sorted(lengths)[len(lengths) // 2]
        if med > 1e-6:
            pos = {aid: (p[0] / med, p[1] / med) for aid, p in pos.items()}
    return pos


def _clip_bond_to_labels(
    p1: tuple[float, float],
    p2: tuple[float, float],
    half1: float,
    half2: float,
    half_h: float = 10.0,
) -> tuple[tuple[float, float], tuple[float, float]]:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return p1, p2
    ux, uy = dx / length, dy / length

    def edge_dist(half_w: float) -> float:
        if half_w <= 0:
            return 0.0
        tx = half_w / abs(ux) if abs(ux) > 1e-9 else float("inf")
        ty = half_h / abs(uy) if abs(uy) > 1e-9 else float("inf")
        return min(tx, ty)

    t1 = edge_dist(half1)
    t2 = edge_dist(half2)
    max_trim = length * 0.42
    t1 = min(t1, max_trim)
    t2 = min(t2, max_trim)
    return (p1[0] + ux * t1, p1[1] + uy * t1), (p2[0] - ux * t2, p2[1] - uy * t2)


def _render_chemical_structure(spec: dict[str, Any]) -> str:
    """渲染有机/无机结构简式；原子坐标可自动布局，键级与立体化学可精确表达。"""
    atoms, order, bonds = _chem_parse(spec)
    if not atoms:
        return ""
    neighbors: dict[str, list[str]] = {aid: [] for aid in order}
    bond_sum: dict[str, float] = {aid: 0.0 for aid in order}
    for bond in bonds:
        a, b = bond["from"], bond["to"]
        if b not in neighbors[a]:
            neighbors[a].append(b)
        if a not in neighbors[b]:
            neighbors[b].append(a)
        bond_sum[a] += 1.5 if bond["order"] == 1.5 else bond["order"]
        bond_sum[b] += 1.5 if bond["order"] == 1.5 else bond["order"]

    if all(atom["has_xy"] for atom in atoms.values()):
        raw_pos = {aid: (atoms[aid]["x"], atoms[aid]["y"]) for aid in order}
    elif not any(atom["has_xy"] for atom in atoms.values()):
        raw_pos = _chem_auto_layout(order, neighbors)
    else:
        # 部分给坐标时保留已给坐标；缺失的原子放在圆上并由弹簧均匀拉开。
        raw_pos = {aid: (atoms[aid]["x"], atoms[aid]["y"]) for aid in order}
        missing = [aid for aid in order if not atoms[aid]["has_xy"]]
        n = len(order)
        for i, aid in enumerate(missing):
            raw_pos[aid] = (math.cos(2 * math.pi * i / max(1, n)) * 2.0,
                            math.sin(2 * math.pi * i / max(1, n)) * 2.0)

    lengths = [math.hypot(raw_pos[b["from"]][0] - raw_pos[b["to"]][0],
                          raw_pos[b["from"]][1] - raw_pos[b["to"]][1]) for b in bonds]
    positive = sorted(v for v in lengths if v > 1e-6)
    median = positive[len(positive) // 2] if positive else 1.0
    scale = 56.0 / max(median, 1e-6)
    pos = {aid: (raw_pos[aid][0] * scale, raw_pos[aid][1] * scale) for aid in order}

    show_h = bool(spec.get("show_hydrogens", False))
    show_c = bool(spec.get("show_carbons", False))
    labels: dict[str, str] = {}
    for aid, atom in atoms.items():
        raw_label = atom.get("label")
        explicit_empty = raw_label is not None and str(raw_label).strip() == ""
        if raw_label is not None and not explicit_empty:
            label = str(raw_label)
        elif explicit_empty:
            label = ""
        else:
            el = atom["element"]
            explicit_h = atom.get("hydrogens")
            if explicit_h is not None:
                try:
                    hcount = max(0, int(round(float(explicit_h))))
                except Exception:
                    hcount = 0
            else:
                valence = atom.get("valence")
                valence = _float(valence, _VALENCE.get(el, 0.0)) if valence is not None else _VALENCE.get(el, -1)
                hcount = max(0, int(round(valence - bond_sum[aid]))) if (atom["implicit_h"] and valence >= 0) else 0
            if el == "H":
                label = "H"
            elif el == "C":
                label = ("C" + ("H" + (str(hcount).translate(_SUB_DIGITS) if hcount > 1 else ""))
                         if hcount > 0 else "C") if (show_h or show_c or len(neighbors[aid]) == 0) else ""
            else:
                label = el + ("H" + (str(hcount).translate(_SUB_DIGITS) if hcount > 1 else "") if hcount > 0 else "")
        if label and atom.get("charge"):
            label += _charge_text(atom["charge"])
        labels[aid] = label

    half_w = {aid: (max(8.0, _text_width(labels[aid], 14.0) / 2 + 2.0) if labels[aid] else 0.0)
              for aid in order}
    half_h = {aid: (10.0 if labels[aid] else 0.0) for aid in order}
    minx = min(pos[aid][0] - half_w[aid] for aid in order)
    maxx = max(pos[aid][0] + half_w[aid] for aid in order)
    miny = min(pos[aid][1] - half_h[aid] for aid in order)
    maxy = max(pos[aid][1] + half_h[aid] for aid in order)
    pad = 28.0
    title = str(spec.get("title") or "")
    title_h = 28.0 if title else 6.0
    width = _int(spec.get("width") or max(280, int(maxx - minx + pad * 2)), 560, 240, 900)
    height = _int(spec.get("height") or max(170, int(maxy - miny + title_h + pad * 2)), 300, 150, 900)
    fit = min((width - pad * 2) / max(maxx - minx, 1e-6),
              (height - title_h - pad * 2) / max(maxy - miny, 1e-6), 1.0)
    ox = (width - (maxx - minx) * fit) / 2 - minx * fit
    oy = title_h + (height - title_h - (maxy - miny) * fit) / 2 - miny * fit
    pos2 = {aid: (pos[aid][0] * fit + ox, pos[aid][1] * fit + oy) for aid in order}

    parts = _svg_open(width, height, title)

    # 高亮原子。
    for raw in (spec.get("highlight") or []):
        hid = str(raw if not isinstance(raw, dict) else (raw.get("id") or raw.get("atom") or ""))
        if hid in pos2:
            parts.append(
                f'<circle cx="{_n(pos2[hid][0], 1)}" cy="{_n(pos2[hid][1], 1)}" r="16" '
                f'fill="{_COLORS["gold"]}" fill-opacity="0.16"/>'
            )

    # 键。
    for bond in bonds:
        a, b = bond["from"], bond["to"]
        p1, p2 = pos2[a], pos2[b]
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        q1, q2 = _clip_bond_to_labels(p1, p2, half_w[a] * fit, half_w[b] * fit,
                                      max(half_h[a], half_h[b]) * fit)
        order_val = bond["order"]
        stereo = bond["stereo"]
        col = bond["color"]
        bw = bond["width"]
        if stereo in ("wedge", "solid_wedge", "楔形", "up") and order_val == 1.0:
            tip = (q1[0] + (q2[0] - q1[0]) * 0.94, q1[1] + (q2[1] - q1[1]) * 0.94)
            pts = (f"{_n(q1[0] - px * 0.8, 1)},{_n(q1[1] - py * 0.8, 1)} "
                   f"{_n(tip[0] - px * 4.8, 1)},{_n(tip[1] - py * 4.8, 1)} "
                   f"{_n(tip[0] + px * 4.8, 1)},{_n(tip[1] + py * 4.8, 1)} "
                   f"{_n(q1[0] + px * 0.8, 1)},{_n(q1[1] + py * 0.8, 1)}")
            parts.append(f'<polygon points="{pts}" fill="{col}"/>')
        elif stereo in ("hash", "hashed", "dashed", "down", "虚楔形") and order_val == 1.0:
            for i in range(1, 7):
                t = i / 7.0
                cx_, cy_ = q1[0] + (q2[0] - q1[0]) * t, q1[1] + (q2[1] - q1[1]) * t
                wdt = 0.8 + 3.4 * t
                parts.append(
                    f'<line x1="{_n(cx_ - px * wdt, 1)}" y1="{_n(cy_ - py * wdt, 1)}" '
                    f'x2="{_n(cx_ + px * wdt, 1)}" y2="{_n(cy_ + py * wdt, 1)}" '
                    f'stroke="{col}" stroke-width="{_n(bw, 2)}" stroke-linecap="round"/>'
                )
        elif order_val == 1.5:
            parts.append(
                f'<line x1="{_n(q1[0], 1)}" y1="{_n(q1[1], 1)}" x2="{_n(q2[0], 1)}" y2="{_n(q2[1], 1)}" '
                f'stroke="{col}" stroke-width="{_n(bw, 2)}" stroke-linecap="round"/>'
            )
            off = 3.4
            parts.append(
                f'<line x1="{_n(q1[0] + px * off, 1)}" y1="{_n(q1[1] + py * off, 1)}" '
                f'x2="{_n(q2[0] + px * off, 1)}" y2="{_n(q2[1] + py * off, 1)}" '
                f'stroke="{col}" stroke-width="{_n(max(1.0, bw * 0.72), 2)}" stroke-dasharray="3 2.4"/>'
            )
        else:
            n_lines = max(1, int(round(order_val)))
            offsets = {"1": [0.0], "2": [-2.8, 2.8], "3": [-5.2, 0.0, 5.2]}.get(
                str(n_lines), [(-2.8 * n_lines / 2) + 2.8 * i for i in range(n_lines)])
            for off in offsets:
                parts.append(
                    f'<line x1="{_n(q1[0] + px * off, 1)}" y1="{_n(q1[1] + py * off, 1)}" '
                    f'x2="{_n(q2[0] + px * off, 1)}" y2="{_n(q2[1] + py * off, 1)}" '
                    f'stroke="{col}" stroke-width="{_n(bw, 2)}" stroke-linecap="round"/>'
                )

    # 原子文本（有标签才显示，如杂原子、端基或显式 show_hydrogens）。
    for aid in order:
        if not labels[aid]:
            continue
        x_, y_ = pos2[aid]
        col = atoms[aid]["color"]
        parts.append(
            f'<text x="{_n(x_, 1)}" y="{_n(y_, 1)}" text-anchor="middle" dominant-baseline="central" '
            f'font-size="14" font-weight="600" fill="{col}">{_esc(labels[aid])}</text>'
        )

    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 化学实验装置：常用仪器的参数化矢量组件
# ---------------------------------------------------------------------------


def _liquid_level(value: Any) -> float:
    return _clamp(_float(value, 0.45), 0.0, 1.0)


def _render_lab_apparatus(spec: dict[str, Any]) -> str:
    """渲染常用化学实验装置；装置以顶部/中心点和尺寸定位，可组合、旋转与标注。"""
    elements = spec.get("elements") or []
    if not isinstance(elements, list) or not elements:
        return ""
    width = _int(spec.get("width") or 620, 620, 300, 1200)
    height = _int(spec.get("height") or 300, 300, 180, 900)
    title = str(spec.get("title") or "")
    parts = _svg_open(width, height, title)
    defs: list[str] = []
    body: list[str] = []
    uid = _calc_digest(spec)
    clip_seq = 0
    glass = "#41564c"
    fill_glass = "#f6f8f1"
    liquid_color = "#9cc5c9"

    def next_clip(path_d: str) -> str:
        nonlocal clip_seq
        clip_seq += 1
        cid = f"lab_{uid}_{clip_seq}"
        defs.append(f'<clipPath id="{cid}"><path d="{path_d}"/></clipPath>')
        return cid

    def has_liquid(value: Any) -> bool:
        return _float(value, 0.0) > 0.0

    def decorate_liquid(group_local: list[str], clip: str, r: float, y_liq: float,
                        bottom: float, color: str = liquid_color) -> None:
        group_local.append(
            f'<rect x="{-r:.1f}" y="{_n(y_liq, 1)}" width="{_n(2 * r, 1)}" '
            f'height="{_n(max(0.0, bottom - y_liq), 1)}" fill="{_color(color, liquid_color)}" '
            f'fill-opacity="0.45" clip-path="url(#{clip})"/>'
        )
        group_local.append(
            f'<path d="M {-r + 2:.1f} {_n(y_liq, 1)} q {_n(r / 2, 1)} -3 {_n(r, 1)} 0 '
            f't {_n(r - 2, 1)} 0" fill="none" stroke="{_color(color, liquid_color)}" stroke-width="1.2" '
            f'stroke-opacity="0.8" clip-path="url(#{clip})"/>'
        )

    for el in elements:
        if not isinstance(el, dict):
            continue
        kind = str(el.get("type") or "").strip().lower()
        label = str(el.get("label") or "")
        color = _color(el.get("color"), glass)
        if kind in ("text", "label"):
            body.append(_halo_text(
                _float(el.get("x"), 40), _float(el.get("y"), 30), label,
                size=_float(el.get("size"), 11.5), color=_color(el.get("color"), _COLORS["ink"]),
                anchor=str(el.get("anchor") or "middle"), halo=False,
            ))
        elif kind == "line":
            dash = ' stroke-dasharray="5 3"' if el.get("dashed") else ""
            body.append(
                f'<line x1="{_n(_float(el.get("x1"), 0), 1)}" y1="{_n(_float(el.get("y1"), 0), 1)}" '
                f'x2="{_n(_float(el.get("x2"), 100), 1)}" y2="{_n(_float(el.get("y2"), 0), 1)}" '
                f'stroke="{_color(el.get("color"), _COLORS["ink"])}" '
                f'stroke-width="{_n(_clamp(_float(el.get("width"), 1.5), 0.4, 8.0), 2)}"{dash}/>'
            )
        elif kind == "arrow":
            body.append(_arrow_segment(
                _float(el.get("x1"), 30), _float(el.get("y1"), 30),
                _float(el.get("x2"), 110), _float(el.get("y2"), 30),
                color=_color(el.get("color"), _COLORS["red"]),
                width=_clamp(_float(el.get("width"), 1.8), 0.6, 5.0),
                head=7, dashed=bool(el.get("dashed")),
            ))
            if label:
                body.append(_halo_text((_float(el.get("x1"), 30) + _float(el.get("x2"), 110)) / 2,
                                       (_float(el.get("y1"), 30) + _float(el.get("y2"), 30)) / 2 - 7,
                                       label, size=10.5, color=_color(el.get("color"), _COLORS["red"])))
        elif kind == "circle":
            body.append(
                f'<circle cx="{_n(_float(el.get("cx"), 60), 1)}" cy="{_n(_float(el.get("cy"), 60), 1)}" '
                f'r="{_n(max(1.0, _float(el.get("r"), 10)), 1)}" '
                f'fill="{_color(el.get("fill"), "none")}" stroke="{_color(el.get("stroke"), _COLORS["ink"])}" '
                f'stroke-width="{_n(_clamp(_float(el.get("width"), 1.5), 0.4, 5.0), 2)}"/>'
            )
            if label:
                body.append(_halo_text(_float(el.get("cx"), 60), _float(el.get("cy"), 60) - _float(el.get("r"), 10) - 7,
                                       label, size=10.5))
        elif kind in ("delivery_tube", "tube", "rubber_tube"):
            pts = el.get("points") or el.get("path") or []
            coords = []
            if isinstance(pts, list):
                for pt in pts:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        coords.append((_float(pt[0]), _float(pt[1])))
            if len(coords) >= 2:
                x1, y1 = coords[0]
                x2, y2 = coords[-1]
                if el.get("arrow"):
                    pts2 = " ".join(f"{_n(x, 1)},{_n(y, 1)}" for x, y in coords[:-1])
                    body.append(
                        f'<polyline points="{pts2}" fill="none" stroke="{color}" '
                        f'stroke-width="{_n(_clamp(_float(el.get("width"), 3.0), 1.0, 7.0), 2)}" '
                        f'stroke-linecap="round" stroke-linejoin="round"/>'
                    )
                    body.append(_arrow_head(coords[-2][0], coords[-2][1], x2, y2, color, 7))
                else:
                    pts_txt = " ".join(f"{_n(x, 1)},{_n(y, 1)}" for x, y in coords)
                    dash = ' stroke-dasharray="5 3"' if el.get("dashed") else ""
                    body.append(
                        f'<polyline points="{pts_txt}" fill="none" stroke="{color}" '
                        f'stroke-width="{_n(_clamp(_float(el.get("width"), 3.0), 1.0, 7.0), 2)}" '
                        f'stroke-linecap="round" stroke-linejoin="round"{dash}/>'
                    )
                if label:
                    body.append(_halo_text((x1 + x2) / 2, min(y1, y2) - 8, label, size=10.5))
        elif kind == "test_tube":
            x, y = _float(el.get("x"), 80), _float(el.get("y"), 30)
            w = _clamp(_float(el.get("w"), 26), 10, 80)
            h = _clamp(_float(el.get("h"), 100), 30, 260)
            r = w / 2
            angle = _float(el.get("angle"), 0.0)
            local: list[str] = []
            outline = (f"M {-r:.1f} 0 L {-r:.1f} {_n(h - r, 1)} "
                       f"A {r:.1f} {r:.1f} 0 0 0 {r:.1f} {_n(h - r, 1)} L {r:.1f} 0")
            if has_liquid(el.get("liquid")):
                lev = _liquid_level(el.get("liquid"))
                yl = (h - r) * (1 - lev) + r * 0.08
                yl = max(yl, 3.0)
                lq = (f"M {-r + 1.0:.1f} {_n(yl, 1)} L {-r + 1.0:.1f} {_n(h - r, 1)} "
                      f"A {max(1.0, r - 1):.1f} {max(1.0, r - 1):.1f} 0 0 0 {r - 1:.1f} {_n(h - r, 1)} "
                      f"L {r - 1:.1f} {_n(yl, 1)} Z")
                local.append(
                    f'<path d="{lq}" fill="{_color(el.get("liquid_color"), liquid_color)}" fill-opacity="0.45"/>'
                )
                local.append(
                    f'<line x1="{-r + 2:.1f}" y1="{_n(yl, 1)}" x2="{r - 2:.1f}" y2="{_n(yl, 1)}" '
                    f'stroke="{_color(el.get("liquid_color"), liquid_color)}" stroke-width="1"/>'
                )
            local.append(f'<path d="{outline}" fill="{fill_glass}" fill-opacity="0.55" stroke="{color}" stroke-width="1.7"/>')
            local.append(f'<line x1="{-r - 3:.1f}" y1="0" x2="{-r + 3:.1f}" y2="0" stroke="{color}" stroke-width="1.7"/>')
            local.append(f'<line x1="{r - 3:.1f}" y1="0" x2="{r + 3:.1f}" y2="0" stroke="{color}" stroke-width="1.7"/>')
            if el.get("heated"):
                local.append(_arrow_segment(0, h + 18, 0, h + 4, color=_COLORS["red"], width=1.8, head=6))
            body.append(
                f'<g transform="translate({_n(x, 1)} {_n(y, 1)}) rotate({_n(angle, 1)})">'
                + "".join(local) + '</g>'
            )
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "alcohol_lamp":
            x, y = _float(el.get("x"), 100), _float(el.get("y"), 190)
            w = _clamp(_float(el.get("w"), 56), 24, 120)
            h = _clamp(_float(el.get("h"), 48), 24, 120)
            r = w / 2
            body.append(
                f'<path d="M {_n(x - r * 0.66, 1)} {_n(y + 8, 1)} L {_n(x - r, 1)} {_n(y + h, 1)} '
                f'Q {_n(x - r, 1)} {_n(y + h + 5, 1)} {_n(x - r + 6, 1)} {_n(y + h + 5, 1)} '
                f'L {_n(x + r - 6, 1)} {_n(y + h + 5, 1)} Q {_n(x + r, 1)} {_n(y + h + 5, 1)} '
                f'{_n(x + r, 1)} {_n(y + h, 1)} L {_n(x + r * 0.66, 1)} {_n(y + 8, 1)} Z" '
                f'fill="{fill_glass}" fill-opacity="0.7" stroke="{color}" stroke-width="1.6"/>'
            )
            body.append(
                f'<rect x="{_n(x - r * 0.66, 1)}" y="{_n(y + 2, 1)}" width="{_n(r * 1.32, 1)}" '
                f'height="9" rx="2" fill="#d8c7a5" stroke="{color}" stroke-width="1.3"/>'
            )
            body.append(f'<line x1="{_n(x, 1)}" y1="{_n(y + 2, 1)}" x2="{_n(x, 1)}" y2="{_n(y - 6, 1)}" stroke="#3b3b32" stroke-width="2.4"/>')
            if el.get("lit", True):
                body.append(
                    f'<path d="M {_n(x, 1)} {_n(y - 4, 1)} C {_n(x - 12, 1)} {_n(y - 13, 1)} '
                    f'{_n(x - 3, 1)} {_n(y - 25, 1)} {_n(x + 1, 1)} {_n(y - 34, 1)} '
                    f'C {_n(x + 3, 1)} {_n(y - 23, 1)} {_n(x + 12, 1)} {_n(y - 15, 1)} '
                    f'{_n(x, 1)} {_n(y - 4, 1)} Z" fill="#ee9b33" fill-opacity="0.85" stroke="#b85c17" stroke-width="1.1"/>'
                )
                body.append(
                    f'<path d="M {_n(x, 1)} {_n(y - 7, 1)} Q {_n(x + 6, 1)} {_n(y - 16, 1)} '
                    f'{_n(x + 1, 1)} {_n(y - 22, 1)} Q {_n(x - 5, 1)} {_n(y - 15, 1)} {_n(x, 1)} {_n(y - 7, 1)} Z" '
                    f'fill="#ffe08a" fill-opacity="0.85"/>'
                )
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "beaker":
            x, y = _float(el.get("x"), 120), _float(el.get("y"), 100)
            w = _clamp(_float(el.get("w"), 82), 24, 200)
            h = _clamp(_float(el.get("h"), 92), 24, 240)
            r = w / 2
            radius = min(9.0, h * 0.12)
            x_left, x_right = -r, r
            outline = (f"M {x_left:.1f} 0 L {x_left:.1f} {_n(h - radius, 1)} "
                       f"Q {x_left:.1f} {_n(h, 1)} {_n(x_left + radius, 1)} {_n(h, 1)} "
                       f"L {_n(x_right - radius, 1)} {_n(h, 1)} Q {_n(x_right, 1)} {_n(h, 1)} "
                       f"{_n(x_right, 1)} {_n(h - radius, 1)} L {_n(x_right, 1)} 0")
            local = []
            if has_liquid(el.get("liquid")):
                lev = _liquid_level(el.get("liquid"))
                yl = h * (1 - lev) + 2
                clip = next_clip(outline + " Z")
                local.append(
                    f'<rect x="{-r + 2:.1f}" y="{_n(yl, 1)}" width="{max(1, w - 4):.1f}" '
                    f'height="{_n(max(0.0, h - yl), 1)}" fill="{_color(el.get("liquid_color"), liquid_color)}" '
                    f'fill-opacity="0.44" clip-path="url(#{clip})"/>'
                )
            local.append(f'<path d="{outline}" fill="{fill_glass}" fill-opacity="0.5" stroke="{color}" stroke-width="1.8"/>')
            local.append(f'<line x1="{-r - 3:.1f}" y1="0" x2="{-r + 4:.1f}" y2="0" stroke="{color}" stroke-width="1.8"/>')
            local.append(f'<line x1="{r - 4:.1f}" y1="0" x2="{r + 3:.1f}" y2="0" stroke="{color}" stroke-width="1.8"/>')
            for j, frac in enumerate((0.3, 0.5, 0.7)):
                gy = h * frac
                local.append(
                    f'<line x1="{_n(r - 13, 1)}" y1="{_n(gy, 1)}" x2="{_n(r - 2, 1)}" y2="{_n(gy, 1)}" '
                    f'stroke="{color}" stroke-width="1" stroke-opacity="0.7"/>'
                )
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)})">' + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "flask":
            x, y = _float(el.get("x"), 160), _float(el.get("y"), 60)
            w = _clamp(_float(el.get("w"), 92), 34, 240)
            h = _clamp(_float(el.get("h"), 118), 56, 300)
            r = w / 2
            fkind = str(el.get("kind") or el.get("shape") or "round_bottom").strip().lower()
            nh = _clamp(_float(el.get("neck_width"), 18) / 2, 4.0, 18.0)
            local = []
            if fkind in ("conical", "triangle", "锥形", "conical_flask"):
                shoulder = h * 0.26
                body_top = h * 0.74
                outline = (f"M {-nh:.1f} 0 L {-nh:.1f} {_n(shoulder, 1)} L {-r:.1f} {_n(body_top, 1)} "
                           f"L {-r:.1f} {_n(h - 7, 1)} Q {-r:.1f} {_n(h, 1)} {_n(-r + 7, 1)} {_n(h, 1)} "
                           f"L {_n(r - 7, 1)} {_n(h, 1)} Q {r:.1f} {_n(h, 1)} {r:.1f} {_n(h - 7, 1)} "
                           f"L {r:.1f} {_n(body_top, 1)} L {nh:.1f} {_n(shoulder, 1)} L {nh:.1f} 0")
                bottom = h
            elif fkind in ("flat_bottom", "flat", "平底", "flat_bottom_flask"):
                shoulder = h * 0.30
                body_top = h * 0.42
                outline = (f"M {-nh:.1f} 0 L {-nh:.1f} {_n(shoulder, 1)} "
                           f"C {-nh:.1f} {_n(shoulder + 12, 1)} {-r:.1f} {_n(body_top - 8, 1)} {-r:.1f} {_n(body_top, 1)} "
                           f"L {-r:.1f} {_n(h - 9, 1)} Q {-r:.1f} {_n(h, 1)} {_n(-r + 9, 1)} {_n(h, 1)} "
                           f"L {_n(r - 9, 1)} {_n(h, 1)} Q {r:.1f} {_n(h, 1)} {r:.1f} {_n(h - 9, 1)} "
                           f"L {r:.1f} {_n(body_top, 1)} C {r:.1f} {_n(body_top - 8, 1)} {nh:.1f} {_n(shoulder + 12, 1)} "
                           f"{nh:.1f} {_n(shoulder, 1)} L {nh:.1f} 0")
                bottom = h
            else:
                radius = min(r, h * 0.42)
                cy = h - radius
                dy = math.sqrt(max(0.0, radius * radius - nh * nh))
                ny = max(0.0, cy - dy)
                outline = (f"M {-nh:.1f} 0 L {-nh:.1f} {_n(ny, 1)} "
                           f"A {radius:.1f} {radius:.1f} 0 1 0 {nh:.1f} {_n(ny, 1)} L {nh:.1f} 0")
                bottom = h
            if has_liquid(el.get("liquid")):
                lev = _liquid_level(el.get("liquid"))
                yl = bottom * (1 - lev)
                clip = next_clip(outline + " Z")
                local.append(
                    f'<rect x="{-r - 1:.1f}" y="{_n(yl, 1)}" width="{_n(w + 2, 1)}" '
                    f'height="{_n(max(0.0, bottom - yl), 1)}" fill="{_color(el.get("liquid_color"), liquid_color)}" '
                    f'fill-opacity="0.44" clip-path="url(#{clip})"/>'
                )
            local.append(f'<path d="{outline}" fill="{fill_glass}" fill-opacity="0.5" stroke="{color}" stroke-width="1.8"/>')
            local.append(f'<line x1="{-nh - 4:.1f}" y1="0" x2="{-nh + 3:.1f}" y2="0" stroke="{color}" stroke-width="1.8"/>')
            local.append(f'<line x1="{nh - 3:.1f}" y1="0" x2="{nh + 4:.1f}" y2="0" stroke="{color}" stroke-width="1.8"/>')
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)})">' + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "condenser":
            x1, y1 = _float(el.get("x1"), 160), _float(el.get("y1"), 100)
            x2, y2 = _float(el.get("x2"), 360), _float(el.get("y2"), 100)
            length = math.hypot(x2 - x1, y2 - y1)
            if length < 5:
                continue
            cw = _clamp(_float(el.get("w"), 22), 12, 50)
            ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
            local = []
            local.append(f'<line x1="0" y1="0" x2="{_n(length, 1)}" y2="0" stroke="{color}" stroke-width="1.6"/>')
            local.append(
                f'<rect x="7" y="{_n(-cw / 2, 1)}" width="{_n(max(1.0, length - 14), 1)}" '
                f'height="{_n(cw, 1)}" rx="{_n(cw / 2, 1)}" fill="#edf3ef" fill-opacity="0.7" '
                f'stroke="{color}" stroke-width="1.5"/>'
            )
            local.append(
                f'<line x1="10" y1="{_n(-cw / 2 - 12, 1)}" x2="10" y2="{_n(-cw / 2, 1)}" '
                f'stroke="{color}" stroke-width="1.6"/>'
            )
            local.append(
                f'<line x1="{_n(length - 10, 1)}" y1="{_n(cw / 2 + 12, 1)}" x2="{_n(length - 10, 1)}" '
                f'y2="{_n(cw / 2, 1)}" stroke="{color}" stroke-width="1.6"/>'
            )
            body.append(
                f'<g transform="translate({_n(x1, 1)} {_n(y1, 1)}) rotate({_n(ang, 1)})">'
                + "".join(local) + '</g>'
            )
            if label:
                body.append(_halo_text((x1 + x2) / 2, (y1 + y2) / 2 - cw / 2 - 10, label, size=10.5))
        elif kind == "dropping_funnel":
            x, y = _float(el.get("x"), 200), _float(el.get("y"), 50)
            w = _clamp(_float(el.get("w"), 58), 24, 120)
            h = _clamp(_float(el.get("h"), 105), 50, 240)
            r = w / 2
            local = []
            outline = (f"M -7 0 L -7 {_n(h * 0.16, 1)} C {_n(-r, 1)} {_n(h * 0.2, 1)} {_n(-r, 1)} {_n(h * 0.5, 1)} 0 {_n(h * 0.53, 1)} "
                       f"C {_n(r, 1)} {_n(h * 0.5, 1)} {_n(r, 1)} {_n(h * 0.2, 1)} 7 {_n(h * 0.16, 1)} L 7 0")
            local.append(f'<path d="{outline}" fill="{fill_glass}" fill-opacity="0.5" stroke="{color}" stroke-width="1.7"/>')
            local.append(f'<line x1="0" y1="{_n(h * 0.53, 1)}" x2="0" y2="{_n(h, 1)}" stroke="{color}" stroke-width="1.6"/>')
            local.append(f'<line x1="-9" y1="{_n(h * 0.64, 1)}" x2="9" y2="{_n(h * 0.64, 1)}" stroke="{color}" stroke-width="3"/>')
            local.append(f'<circle cx="0" cy="{_n(h * 0.64, 1)}" r="3.5" fill="{fill_glass}" stroke="{color}" stroke-width="1.5"/>')
            local.append(f'<line x1="-9" y1="0" x2="9" y2="0" stroke="{color}" stroke-width="1.7"/>')
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)})">' + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "gas_jar":
            x, y = _float(el.get("x"), 280), _float(el.get("y"), 60)
            w = _clamp(_float(el.get("w"), 66), 24, 180)
            h = _clamp(_float(el.get("h"), 100), 30, 240)
            ang = 180 if el.get("inverted") else 0
            r = w / 2
            local = [
                f'<rect x="{-r:.1f}" y="0" width="{_n(w, 1)}" height="{_n(h, 1)}" rx="7" '
                f'fill="{fill_glass}" fill-opacity="0.5" stroke="{color}" stroke-width="1.7"/>',
                f'<line x1="{-r + 3:.1f}" y1="5" x2="{r - 3:.1f}" y2="5" stroke="{color}" stroke-width="1"/>',
                f'<rect x="{-r + 9:.1f}" y="{_n(h - 5, 1)}" width="{_n(max(1, w - 18), 1)}" height="5" '
                f'fill="#d9c9a9" stroke="{color}" stroke-width="1"/>',
            ]
            if has_liquid(el.get("liquid")):
                lev = _liquid_level(el.get("liquid"))
                yl = h * (1 - lev)
                local.insert(1, f'<rect x="{-r + 2:.1f}" y="{_n(yl, 1)}" width="{_n(w - 4, 1)}" '
                                f'height="{_n(max(0.0, h - yl - 2), 1)}" fill="{_color(el.get("liquid_color"), liquid_color)}" fill-opacity="0.4"/>')
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)}) rotate({ang} {_n(w / 2, 1)} {_n(h / 2, 1)})">'
                        + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "trough":
            x, y = _float(el.get("x"), 300), _float(el.get("y"), 160)
            w = _clamp(_float(el.get("w"), 150), 24, 420)
            h = _clamp(_float(el.get("h"), 62), 20, 200)
            r = w / 2
            local = [
                f'<rect x="{-r:.1f}" y="0" width="{_n(w, 1)}" height="{_n(h, 1)}" '
                f'fill="{fill_glass}" fill-opacity="0.5" stroke="{color}" stroke-width="1.8"/>',
            ]
            if has_liquid(el.get("liquid", 0.7)):
                lev = _liquid_level(el.get("liquid", 0.7))
                yl = h * (1 - lev)
                local.insert(0, f'<rect x="{-r + 2:.1f}" y="{_n(yl, 1)}" width="{_n(w - 4, 1)}" '
                                f'height="{_n(max(0.0, h - yl - 2), 1)}" fill="{_color(el.get("liquid_color"), liquid_color)}" fill-opacity="0.4"/>')
            local.append(f'<line x1="{-r - 4:.1f}" y1="0" x2="{r + 4:.1f}" y2="0" stroke="{color}" stroke-width="1.4"/>')
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)})">' + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "funnel":
            x, y = _float(el.get("x"), 300), _float(el.get("y"), 60)
            w = _clamp(_float(el.get("w"), 68), 20, 200)
            h = _clamp(_float(el.get("h"), 100), 30, 260)
            r = w / 2
            local = [
                f'<path d="M {-r:.1f} 0 L {r:.1f} 0 L 5 {_n(h * 0.52, 1)} L 5 {_n(h, 1)} '
                f'L -5 {_n(h, 1)} L -5 {_n(h * 0.52, 1)} Z" fill="{fill_glass}" fill-opacity="0.5" '
                f'stroke="{color}" stroke-width="1.6"/>',
                f'<line x1="{-r - 3:.1f}" y1="0" x2="{r + 3:.1f}" y2="0" stroke="{color}" stroke-width="1.6"/>',
            ]
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)})">' + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x, y + h + 21, label, size=10.5))
        elif kind == "thermometer":
            x, y = _float(el.get("x"), 60), _float(el.get("y"), 40)
            h = _clamp(_float(el.get("h"), 120), 40, 280)
            body.append(f'<line x1="{_n(x, 1)}" y1="{_n(y, 1)}" x2="{_n(x, 1)}" y2="{_n(y + h, 1)}" '
                        f'stroke="{color}" stroke-width="3" stroke-linecap="round"/>')
            body.append(f'<circle cx="{_n(x, 1)}" cy="{_n(y + h + 5, 1)}" r="5.5" fill="#9d2f22" stroke="{color}" stroke-width="1.2"/>')
            for j in range(1, 5):
                ty = y + h * (0.1 + j * 0.17)
                body.append(f'<line x1="{_n(x - 5, 1)}" y1="{_n(ty, 1)}" x2="{_n(x + 5, 1)}" y2="{_n(ty, 1)}" '
                            f'stroke="{color}" stroke-width="0.9"/>')
            body.append(f'<line x1="{_n(x, 1)}" y1="{_n(y + h * 0.62, 1)}" x2="{_n(x, 1)}" y2="{_n(y + h + 2, 1)}" '
                        f'stroke="#9d2f22" stroke-width="1.5"/>')
            if label:
                body.append(_halo_text(x + 12, y + h * 0.5, label, size=10.5, anchor="start"))
        elif kind == "burette":
            x, y = _float(el.get("x"), 70), _float(el.get("y"), 30)
            h = _clamp(_float(el.get("h"), 160), 50, 330)
            r = _clamp(_float(el.get("w"), 9) / 2, 3, 14)
            local = [
                f'<rect x="{-r:.1f}" y="0" width="{_n(2 * r, 1)}" height="{_n(h, 1)}" rx="{_n(min(r, 4), 1)}" '
                f'fill="{fill_glass}" fill-opacity="0.5" stroke="{color}" stroke-width="1.6"/>',
                f'<rect x="{-r - 5:.1f}" y="-3" width="{_n(2 * r + 10, 1)}" height="7" rx="2" '
                f'fill="#d8c7a5" stroke="{color}" stroke-width="1.1"/>',
            ]
            for j in range(1, 10):
                ty = h * j / 10
                local.append(f'<line x1="{-r + 2:.1f}" y1="{_n(ty, 1)}" x2="{_n(r - 2, 1)}" y2="{_n(ty, 1)}" '
                             f'stroke="{color}" stroke-width="0.8"/>')
            local.append(f'<line x1="0" y1="{_n(h, 1)}" x2="0" y2="{_n(h + 12, 1)}" stroke="{color}" stroke-width="1.6"/>')
            local.append(f'<circle cx="0" cy="{_n(h + 8, 1)}" r="4" fill="{fill_glass}" stroke="{color}" stroke-width="1.3"/>')
            body.append(f'<g transform="translate({_n(x, 1)} {_n(y, 1)})">' + "".join(local) + '</g>')
            if label:
                body.append(_halo_text(x + r + 13, y + h * 0.5, label, size=10.5, anchor="start"))
        elif kind == "stand":
            x, y = _float(el.get("x"), 80), _float(el.get("y"), 240)
            base = _clamp(_float(el.get("w"), 80), 30, 200)
            pole_h = _clamp(_float(el.get("h"), 180), 40, 380)
            body.append(
                f'<rect x="{_n(x - base / 2, 1)}" y="{_n(y, 1)}" width="{_n(base, 1)}" height="8" rx="3" '
                f'fill="#c9cfc3" stroke="{color}" stroke-width="1.3"/>'
            )
            body.append(f'<line x1="{_n(x, 1)}" y1="{_n(y, 1)}" x2="{_n(x, 1)}" y2="{_n(y - pole_h, 1)}" '
                        f'stroke="{color}" stroke-width="4" stroke-linecap="round"/>')
            clamp_y = y - pole_h * _clamp(_float(el.get("clamp_y"), 0.55), 0.1, 0.95)
            body.append(f'<line x1="{_n(x - base * 0.32, 1)}" y1="{_n(clamp_y, 1)}" x2="{_n(x + base * 0.38, 1)}" '
                        f'y2="{_n(clamp_y, 1)}" stroke="{color}" stroke-width="3" stroke-linecap="round"/>')
            body.append(f'<circle cx="{_n(x + base * 0.38, 1)}" cy="{_n(clamp_y, 1)}" r="5" fill="none" '
                        f'stroke="{color}" stroke-width="1.5"/>')
            if label:
                body.append(_halo_text(x, y + 24, label, size=10.5))
        elif kind == "rect":
            x, y = _float(el.get("x"), 0), _float(el.get("y"), 0)
            rw, rh = max(1.0, _float(el.get("w"), 40)), max(1.0, _float(el.get("h"), 30))
            dash = ' stroke-dasharray="5 3"' if el.get("dashed") else ""
            body.append(
                f'<rect x="{_n(x, 1)}" y="{_n(y, 1)}" width="{_n(rw, 1)}" height="{_n(rh, 1)}" '
                f'rx="{_n(_clamp(_float(el.get("radius"), 3), 0, 30), 1)}" '
                f'fill="{_color(el.get("fill"), "none")}" '
                f'fill-opacity="{_n(_clamp(_float(el.get("opacity"), 1), 0, 1), 2)}" '
                f'stroke="{_color(el.get("stroke"), _COLORS["ink"])}" '
                f'stroke-width="{_n(_clamp(_float(el.get("width"), 1.5), 0.4, 5), 2)}"{dash}/>'
            )
            if label:
                body.append(_halo_text(x + rw / 2, y + rh / 2 + 4, label, size=10.5))
        else:
            # 未知装置不报错，降级为可读的占位说明。
            if label:
                body.append(_halo_text(_float(el.get("x"), 40), _float(el.get("y"), 30), label,
                                       size=10.5, color=_COLORS["dim"], halo=False))

    if defs:
        parts.append("<defs>" + "".join(defs) + "</defs>")
    parts.extend(body)
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 物理电路图：标准元件符号、端口引用、自/Manual 正交布线
# ---------------------------------------------------------------------------


_CIRCUIT_LEAD = 30.0
_CIRCUIT_KINDS = frozenset({
    "battery", "cell", "source", "resistor", "rheostat", "lamp", "ammeter",
    "voltmeter", "galvanometer", "switch", "capacitor", "diode", "inductor",
    "motor", "fuse", "ac_source",
})


def _circuit_component_label(el: dict[str, Any]) -> str:
    label = str(el.get("label") or "").strip()
    value = str(el.get("value") or "").strip()
    if label and value and "=" not in label and label != value:
        return f"{label}={value}"
    return label or value


def _circuit_symbol(kind: str, el: dict[str, Any]) -> tuple[list[str], str]:
    """返回局部坐标系（x 向右为元件轴向，水平引线在 y=0）下的符号片段和内部文字。"""
    ink = _COLORS["ink"]
    paper = _COLORS["paper"]
    sw = 1.7
    p: list[str] = []

    def lead(x1: float, x2: float) -> None:
        p.append(
            f'<line x1="{_n(x1, 1)}" y1="0" x2="{_n(x2, 1)}" y2="0" '
            f'stroke="{ink}" stroke-width="{sw}"/>'
        )

    inner = ""
    if kind in ("battery", "cell", "source"):
        cells = _int(el.get("cells") or 1, 1, 1, 4)
        cur = -_CIRCUIT_LEAD
        for i in range(cells):
            center = (i - (cells - 1) / 2) * 14
            long_x, short_x = center - 3, center + 3
            if i == 0:
                lead(cur, long_x)
            else:
                lead(cur, long_x)
            p.append(
                f'<line x1="{_n(long_x, 1)}" y1="-11" x2="{_n(long_x, 1)}" y2="11" '
                f'stroke="{ink}" stroke-width="1.8"/>'
            )
            p.append(
                f'<line x1="{_n(short_x, 1)}" y1="-6" x2="{_n(short_x, 1)}" y2="6" '
                f'stroke="{ink}" stroke-width="2.3"/>'
            )
            cur = short_x
        lead(cur, _CIRCUIT_LEAD)
        p.append(f'<text x="{_n(-_CIRCUIT_LEAD + 8, 1)}" y="-14" font-size="11" font-weight="700" fill="{ink}">+</text>')
        p.append(f'<text x="{_n(_CIRCUIT_LEAD - 8, 1)}" y="-14" text-anchor="end" font-size="12" font-weight="700" fill="{ink}">−</text>')
    elif kind in ("resistor", "rheostat"):
        lead(-_CIRCUIT_LEAD, -18)
        lead(18, _CIRCUIT_LEAD)
        p.append(
            f'<rect x="-18" y="-8" width="36" height="16" rx="2" fill="{paper}" '
            f'stroke="{ink}" stroke-width="{sw}"/>'
        )
        if kind == "rheostat":
            p.append(_arrow_segment(-15, 13, 13, -14, color=ink, width=1.4, head=5.5))
    elif kind == "lamp":
        lead(-_CIRCUIT_LEAD, -16)
        lead(16, _CIRCUIT_LEAD)
        p.append(f'<circle cx="0" cy="0" r="16" fill="{paper}" stroke="{ink}" stroke-width="{sw}"/>')
        p.append(f'<line x1="-10" y1="-10" x2="10" y2="10" stroke="{ink}" stroke-width="1.3"/>')
        p.append(f'<line x1="-10" y1="10" x2="10" y2="-10" stroke="{ink}" stroke-width="1.3"/>')
    elif kind in ("ammeter", "voltmeter", "galvanometer"):
        letter = {"ammeter": "A", "voltmeter": "V", "galvanometer": "G"}[kind]
        inner = letter
        lead(-_CIRCUIT_LEAD, -16)
        lead(16, _CIRCUIT_LEAD)
        p.append(f'<circle cx="0" cy="0" r="16" fill="{paper}" stroke="{ink}" stroke-width="{sw}"/>')
        p.append(
            f'<text x="0" y="5" text-anchor="middle" font-size="15" font-weight="700" fill="{ink}">{letter}</text>'
        )
    elif kind == "switch":
        closed = not bool(el.get("open", False))
        if el.get("closed") is not None:
            closed = bool(el.get("closed"))
        lead(-_CIRCUIT_LEAD, -11)
        lead(11, _CIRCUIT_LEAD)
        p.append(f'<circle cx="-11" cy="0" r="2.7" fill="{ink}"/>')
        p.append(f'<circle cx="11" cy="0" r="2.7" fill="{ink}"/>')
        if closed:
            p.append(f'<line x1="-11" y1="0" x2="11" y2="0" stroke="{ink}" stroke-width="2.0"/>')
        else:
            p.append(f'<line x1="-11" y1="0" x2="8" y2="-14" stroke="{ink}" stroke-width="2.0"/>')
    elif kind == "capacitor":
        lead(-_CIRCUIT_LEAD, -4)
        lead(4, _CIRCUIT_LEAD)
        p.append(f'<line x1="-4" y1="-14" x2="-4" y2="14" stroke="{ink}" stroke-width="2.1"/>')
        p.append(f'<line x1="4" y1="-14" x2="4" y2="14" stroke="{ink}" stroke-width="2.1"/>')
    elif kind == "diode":
        lead(-_CIRCUIT_LEAD, -12)
        lead(10, _CIRCUIT_LEAD)
        p.append(f'<polygon points="-9,-10 -9,10 8,0" fill="{paper}" stroke="{ink}" stroke-width="{sw}"/>')
        p.append(f'<line x1="8" y1="-11" x2="8" y2="11" stroke="{ink}" stroke-width="2.0"/>')
    elif kind == "inductor":
        lead(-_CIRCUIT_LEAD, -22)
        lead(22, _CIRCUIT_LEAD)
        p.append(
            f'<path d="M -22 0 A 7.5 9 0 0 1 -7 0 A 7.5 9 0 0 1 8 0 A 7.5 9 0 0 1 23 0" '
            f'fill="none" stroke="{ink}" stroke-width="{sw}"/>'
        )
    elif kind in ("motor", "ac_source"):
        letter = "M" if kind == "motor" else "~"
        inner = letter
        lead(-_CIRCUIT_LEAD, -16)
        lead(16, _CIRCUIT_LEAD)
        p.append(f'<circle cx="0" cy="0" r="16" fill="{paper}" stroke="{ink}" stroke-width="{sw}"/>')
        p.append(
            f'<text x="0" y="5" text-anchor="middle" font-size="15" font-weight="700" fill="{ink}">{letter}</text>'
        )
    elif kind == "fuse":
        lead(-_CIRCUIT_LEAD, -16)
        lead(16, _CIRCUIT_LEAD)
        p.append(f'<rect x="-16" y="-6" width="32" height="12" rx="2" fill="{paper}" stroke="{ink}" stroke-width="{sw}"/>')
        p.append(f'<line x1="-16" y1="0" x2="16" y2="0" stroke="{ink}" stroke-width="1.2"/>')
    else:
        p.append(f'<rect x="-20" y="-10" width="40" height="20" rx="4" fill="{paper}" stroke="{_COLORS["muted"]}" stroke-dasharray="3 2"/>')
        p.append(f'<text x="0" y="4" text-anchor="middle" font-size="11" fill="{ink}">?</text>')
    return p, inner


def _circuit_layout_loop(components: list[dict[str, Any]], width: int, height: int):
    count = len(components)
    if count == 0:
        return
    left, right = 74.0, width - 74.0
    top, bottom = 74.0, height - 62.0
    if right - left < 160:
        left, right = 28.0, width - 28.0
    if bottom - top < 80:
        top, bottom = 44.0, height - 36.0
    w, h = right - left, bottom - top
    perimeter = 2 * (w + h)
    for i, comp in enumerate(components):
        target = (i + 0.5) / count * perimeter
        if target < w:
            side, local = 0, target
            x, y, orient = left + local, top, "horizontal"
        elif target < w + h:
            side, local = 1, target - w
            x, y, orient = right, top + local, "vertical"
        elif target < 2 * w + h:
            side, local = 2, target - w - h
            x, y, orient = right - local, bottom, "horizontal"
        else:
            side, local = 3, target - 2 * w - h
            x, y, orient = left, bottom - local, "vertical"
        comp["x"], comp["y"] = x, y
        comp["_auto"] = True
        comp["_side"] = side
        comp["_side_local"] = local
        comp["_orientation"] = orient
        comp["_param"] = target
        comp["_start_port"] = "left" if side in (0, 1) else "right"
        comp["_end_port"] = "right" if side in (0, 1) else "left"

    corners_params = (0.0, w, w + h, 2 * w + h, perimeter)

    def perimeter_point(param: float):
        p = param % perimeter
        if p < w:
            return (left + p, top)
        if p < w + h:
            return (right, top + p - w)
        if p < 2 * w + h:
            return (right - (p - w - h), bottom)
        return (left, bottom - (p - 2 * w - h))

    wires: list[list[tuple[float, float]]] = []
    for i in range(count):
        nxt = components[(i + 1) % count]
        p_start = components[i]["_param"] + _CIRCUIT_LEAD
        p_end = nxt["_param"] - _CIRCUIT_LEAD
        if p_end <= p_start:
            p_end += perimeter
        pts = [perimeter_point(p_start)]
        for cp in corners_params:
            k = cp
            while k <= p_start:
                k += perimeter
            if p_start < k < p_end:
                pts.append(perimeter_point(k))
        pts.append(perimeter_point(p_end))
        # 合并共线点，消除绕主回路的冗余顶点。
        cleaned = []
        for pt in pts:
            if not cleaned or math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > 0.2:
                cleaned.append(pt)
        i2 = 1
        while i2 < len(cleaned) - 1:
            a, b, c = cleaned[i2 - 1], cleaned[i2], cleaned[i2 + 1]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if abs(cross) < 0.05:
                cleaned.pop(i2)
            else:
                i2 += 1
        wires.append(cleaned)
    return wires


def _render_physics_circuit(spec: dict[str, Any]) -> str:
    """渲染标准电路符号；支持自动单回路布局和显式坐标/端口正交布线。"""
    raw_components = spec.get("components") or []
    if not isinstance(raw_components, list) or not raw_components:
        return ""
    components: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, raw in enumerate(raw_components):
        if not isinstance(raw, dict):
            raw = {"type": str(raw or "")}
        el = dict(raw)
        cid = str(el.get("id") or f"C{idx + 1}").strip()
        if not cid or cid in seen_ids:
            cid = f"C{idx + 1}"
        el["id"] = cid
        seen_ids.add(cid)
        el["type"] = str(el.get("type") or "resistor").strip().lower()
        components.append(el)

    width = _int(spec.get("width") or 560, 560, 320, 1200)
    height = _int(spec.get("height") or 290, 290, 200, 900)
    all_xy = all(el.get("x") is not None and el.get("y") is not None for el in components)
    auto_wires: list[list[tuple[float, float]]] | None = None
    if not all_xy:
        for el in components:
            el.pop("orientation", None)
        auto_wires = _circuit_layout_loop(components, width, height)
    else:
        for el in components:
            el["x"] = _float(el.get("x"), 100.0)
            el["y"] = _float(el.get("y"), 100.0)
            el["_orientation"] = "vertical" if str(el.get("orientation") or "").lower() in ("vertical", "v") else "horizontal"
        max_x = max(el["x"] for el in components)
        max_y = max(el["y"] for el in components)
        if spec.get("width") is None:
            width = _int(max(width, max_x + 80), width, 320, 1200)
        if spec.get("height") is None:
            height = _int(max(height, max_y + 70), height, 200, 900)

    # 端口坐标（以元件轴向的 left/right 为主，battery 同时暴露 +/−）。
    ports: dict[str, dict[str, tuple[float, float]]] = {}
    for el in components:
        x, y = _float(el.get("x")), _float(el.get("y"))
        vertical = el.get("_orientation") == "vertical"
        left = (x, y - _CIRCUIT_LEAD) if vertical else (x - _CIRCUIT_LEAD, y)
        right = (x, y + _CIRCUIT_LEAD) if vertical else (x + _CIRCUIT_LEAD, y)
        port_map = {"left": left, "right": right, "l": left, "r": right}
        if vertical:
            port_map.update({"top": left, "bottom": right})
        if el["type"] in ("battery", "cell", "source"):
            port_map.update({"+": left, "-": right, "plus": left, "minus": right})
        ports[el["id"]] = port_map
        el["_ports"] = port_map

    def as_point(value: Any):
        if isinstance(value, (list, tuple)) and len(value) >= 2:
            return (_float(value[0]), _float(value[1]))
        return None

    def resolve_port(ref: Any):
        pt = as_point(ref)
        if pt is not None:
            return pt
        if not isinstance(ref, str) or "." not in ref:
            return None
        cid, port = ref.rsplit(".", 1)
        return ports.get(cid, {}).get(port)

    def wire_path(from_ref: Any, to_ref: Any, via: list[tuple[float, float]], route: str):
        p1 = resolve_port(from_ref)
        p2 = resolve_port(to_ref)
        if p1 is None or p2 is None:
            return None
        if via:
            return [p1] + via + [p2]
        if abs(p1[0] - p2[0]) < 0.2 or abs(p1[1] - p2[1]) < 0.2:
            return [p1, p2]
        r = route.lower()
        if r in ("vh", "vertical_first"):
            return [p1, (p1[0], p2[1]), p2]
        if r in ("hv", "horizontal_first"):
            return [p1, (p2[0], p1[1]), p2]
        if abs(p2[0] - p1[0]) >= abs(p2[1] - p1[1]):
            return [p1, (p2[0], p1[1]), p2]
        return [p1, (p1[0], p2[1]), p2]

    wire_items: list[dict[str, Any]] = []
    raw_wires = spec.get("wires")
    if raw_wires is None and auto_wires is not None:
        wire_items = [{"points": pts} for pts in auto_wires]
    elif isinstance(raw_wires, list):
        for raw in raw_wires:
            if isinstance(raw, dict):
                item = dict(raw)
                pts = item.get("points")
                if isinstance(pts, list) and len(pts) >= 2 and all(as_point(p) is not None for p in pts):
                    item["points"] = [as_point(p) for p in pts]
                else:
                    via = item.get("via") or []
                    via_pts = [as_point(p) for p in via if as_point(p) is not None]
                    path = wire_path(item.get("from"), item.get("to"), via_pts, str(item.get("route") or "auto"))
                    if path is None:
                        continue
                    item["points"] = path
                wire_items.append(item)
            elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
                # 形式 1：坐标折线；形式 2：["E.-", "R1.left"] 端口引用。
                if all(as_point(p) is not None for p in raw):
                    wire_items.append({"points": [as_point(p) for p in raw]})
                elif isinstance(raw[0], str) and isinstance(raw[1], str):
                    path = wire_path(raw[0], raw[1], [], "auto")
                    if path:
                        wire_items.append({"points": path})

    title = str(spec.get("title") or "")
    parts = _svg_open(width, height, title)
    # 导线与节点。
    for item in wire_items:
        pts = item.get("points") or []
        if len(pts) < 2:
            continue
        pt_txt = " ".join(f"{_n(x, 1)},{_n(y, 1)}" for x, y in pts)
        color = _color(item.get("color"), _COLORS["ink"])
        sw = _clamp(_float(item.get("width"), 1.7), 0.7, 4.0)
        dash = ' stroke-dasharray="5 3"' if item.get("dashed") else ""
        parts.append(
            f'<polyline points="{pt_txt}" fill="none" stroke="{color}" stroke-width="{_n(sw, 2)}" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
        if item.get("arrow") and len(pts) >= 2:
            parts.append(_arrow_head(pts[-2][0], pts[-2][1], pts[-1][0], pts[-1][1], color, 6.5))
    for j in (spec.get("junctions") or []):
        pt = as_point(j)
        if pt is None and isinstance(j, dict):
            pt = (_float(j.get("x")), _float(j.get("y")))
        if pt is not None:
            parts.append(f'<circle cx="{_n(pt[0], 1)}" cy="{_n(pt[1], 1)}" r="3.2" fill="{_COLORS["ink"]}"/>')

    # 元件符号与文字。
    for el in components:
        kind = el["type"]
        x, y = _float(el.get("x")), _float(el.get("y"))
        vertical = el.get("_orientation") == "vertical"
        local, _inner = _circuit_symbol(kind, el)
        transform = f"translate({_n(x, 1)} {_n(y, 1)})" + (" rotate(90)" if vertical else "")
        parts.append(f'<g transform="{transform}">' + "".join(local) + '</g>')

        label = _circuit_component_label(el)
        if not label:
            continue
        # 标签不随符号旋转。
        if el.get("label_dx") is not None or el.get("label_dy") is not None:
            lx = x + _float(el.get("label_dx"), 0.0)
            ly = y + _float(el.get("label_dy"), 0.0)
            anchor = str(el.get("label_anchor") or "middle")
        elif el.get("label_left"):
            lx, ly, anchor = x - _CIRCUIT_LEAD - 5, y + 4, "end"
        elif el.get("label_right"):
            lx, ly, anchor = x + _CIRCUIT_LEAD + 5, y + 4, "start"
        elif vertical:
            lx, ly, anchor = x + 22, y + 4, "start"
        else:
            lx, ly, anchor = x, y + 33, "middle"
        parts.append(_halo_text(lx, ly, label, size=11.5, color=_COLORS["ink"], anchor=anchor))

    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 几何光学：薄透镜/球面镜成像公式 + 三条特殊光线，斯涅尔定律折射
# ---------------------------------------------------------------------------


def _world_mapper(
    points: Iterable[tuple[float, float]],
    width: int,
    height: int,
    *,
    title_h: float = 0.0,
    side_pad: float = 36.0,
    bottom_pad: float = 26.0,
):
    """把任意世界坐标（y 向上）等比例居中映射到 SVG 像素坐标（y 向下）。"""
    pts = [(float(x), float(y)) for x, y in points if math.isfinite(float(x)) and math.isfinite(float(y))]
    if not pts:
        pts = [(0.0, 0.0), (1.0, 1.0)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    if xmax - xmin < 1e-6:
        xmin -= 0.5
        xmax += 0.5
    if ymax - ymin < 1e-6:
        ymin -= 0.5
        ymax += 0.5
    left, right = side_pad, width - side_pad
    top, bottom = max(32.0, title_h + 22.0), height - bottom_pad
    if right <= left or bottom <= top:
        left, right, top, bottom = 10.0, width - 10.0, 10.0, height - 10.0
    scale = min((right - left) / (xmax - xmin), (bottom - top) / (ymax - ymin))
    scale = max(scale, 1e-6)
    xmid, ymid = (xmin + xmax) / 2, (ymin + ymax) / 2
    cx, cy = (left + right) / 2, (top + bottom) / 2

    def to_px(x: float, y: float) -> tuple[float, float]:
        return (cx + (x - xmid) * scale, cy - (y - ymid) * scale)

    return to_px


def thin_lens_image(f: float, u: float, h: float) -> dict[str, float] | None:
    """薄透镜高斯成像公式：1/f = 1/u + 1/v，f>0 凸透镜，f<0 凹透镜。"""
    f, u, h = _float(f), _float(u), _float(h)
    if abs(f) < 1e-9 or u <= 0 or abs(u - f) < 1e-9:
        return None
    v = f * u / (u - f)
    if not math.isfinite(v):
        return None
    m = -v / u
    return {"v": v, "magnification": m, "height": h * m, "real": v > 0}


def mirror_image(kind: str, f: float, u: float, h: float) -> dict[str, float] | None:
    """球面镜/平面镜成像：f>0 凹面镜，f<0 凸面镜；返回有符号像距 v（正=镜前实像）。"""
    kind = str(kind or "plane").strip().lower()
    u, h = _float(u), _float(h)
    if u <= 0:
        return None
    if kind in ("plane", "flat", "平面镜"):
        return {"v": -u, "magnification": 1.0, "height": h, "real": False}
    if kind in ("concave", "凹面镜", "凹"):
        fs = abs(_float(f, 80.0)) or 80.0
    elif kind in ("convex", "凸面镜", "凸"):
        fs = -abs(_float(f, 80.0) or 80.0)
    else:
        fs = abs(_float(f, 80.0)) or 80.0
    if abs(u - fs) < 1e-9:
        return None
    v = fs * u / (u - fs)
    if not math.isfinite(v):
        return None
    m = -v / u
    return {"v": v, "magnification": m, "height": h * m, "real": v > 0, "f": fs}


def _draw_lens_symbol(parts: list[str], cx: float, y_top: float, y_bottom: float, convex: bool) -> None:
    color = _COLORS["ink"]
    parts.append(
        f'<line x1="{_n(cx, 1)}" y1="{_n(y_top, 1)}" x2="{_n(cx, 1)}" y2="{_n(y_bottom, 1)}" '
        f'stroke="{color}" stroke-width="2.2"/>'
    )
    ah = 8.0
    px, py = cx, y_top
    if convex:
        parts.append(_arrow_head(px, py + ah, px, py - ah, color, 8))
        parts.append(_arrow_head(px, py - ah, px, py + ah, color, 8))
    else:
        parts.append(_arrow_head(px, py - ah, px, py + ah, color, 8))
        parts.append(_arrow_head(px, py + ah, px, py - ah, color, 8))


def _render_thin_lens(spec: dict[str, Any]) -> str:
    """按高斯公式精确绘制薄透镜成像光路，并自动处理实像/虚像、会聚/发散。"""
    lens_kind = str(spec.get("lens_type") or spec.get("kind") or "convex").strip().lower()
    f_raw = _float(spec.get("f") or spec.get("focal_length"), 80.0)
    f = -abs(f_raw) if lens_kind in ("concave", "凹透镜", "凹", "diverging") else abs(f_raw)
    if abs(f) < 1e-6:
        return ""
    u = _float(spec.get("object_distance") or spec.get("u"), 150.0)
    h = abs(_float(spec.get("object_height") or spec.get("h"), 40.0))
    if u <= 0 or h <= 0:
        return ""
    image = thin_lens_image(f, u, h)
    if image is None:
        return ""
    v, hi = image["v"], image["height"]
    width = _int(spec.get("width") or 640, 640, 360, 1200)
    height = _int(spec.get("height") or 320, 320, 240, 900)
    title = str(spec.get("title") or ("凸透镜成像" if f > 0 else "凹透镜成像"))
    aperture = max(h * 0.85, abs(f) * 0.34, 1e-3)
    fabs = abs(f)
    x_right = max(2 * fabs, u * 0.92, v * 1.15 if v > 0 else 0.0, fabs * 1.15)
    x_left = min(-u * 1.12, v * 1.12 if v < 0 else -u * 1.12, -2 * fabs, -fabs)
    # 三条特殊光线的出射端点。
    y1_end = h * (1 - x_right / f)
    y2_end = -h * x_right / u
    y_hit = -h * f / (u - f)
    y3_end = y_hit
    points = [(-u, h), v and (v, hi) or (0, 0), (0, 0), (x_left, 0), (x_right, 0),
              (0, aperture), (0, -aperture), (v, hi), (-fabs, 0), (fabs, 0),
              (-2 * fabs, 0), (2 * fabs, 0), (x_left, y1_end), (x_left, y2_end),
              (x_right, y1_end), (x_right, y2_end), (x_right, y3_end)]
    points = [(float(p[0]), float(p[1])) for p in points]
    to_px = _world_mapper(points, width, height, title_h=28 if title else 0)
    axis_y = to_px(0, 0)[1]
    parts = _svg_open(width, height, title)
    # 主光轴、刻度与焦点。
    lx, _ = to_px(x_left, 0)
    rx, _ = to_px(x_right, 0)
    parts.append(
        f'<line x1="{_n(lx, 1)}" y1="{_n(axis_y, 1)}" x2="{_n(rx, 1)}" y2="{_n(axis_y, 1)}" '
        f'stroke="{_COLORS["muted"]}" stroke-width="1.1" stroke-dasharray="7 4"/>'
    )
    for mark_x, label in ((-fabs, "F"), (fabs, "F′"), (-2 * fabs, "2F"), (2 * fabs, "2F′")):
        px, py = to_px(mark_x, 0)
        parts.append(f'<circle cx="{_n(px, 1)}" cy="{_n(py, 1)}" r="2.4" fill="{_COLORS["muted"]}"/>')
        parts.append(_halo_text(px, py + 16, label, size=10, color=_COLORS["dim"], halo=False))
    # 透镜符号。
    top_px, bottom_px = to_px(0, aperture), to_px(0, -aperture)
    _draw_lens_symbol(parts, top_px[0], top_px[1], bottom_px[1], convex=f > 0)
    parts.append(_halo_text((top_px[0] + 14), (top_px[1] + bottom_px[1]) / 2, "凸透镜" if f > 0 else "凹透镜",
                            size=11, color=_COLORS["dim"], anchor="start"))
    # 允许只画部分光线。
    requested = spec.get("rays")
    allow = {"parallel", "center", "focus"}
    if isinstance(requested, (list, tuple, set)):
        lowered = {str(x).strip().lower() for x in requested}
        if lowered & allow:
            allow = lowered & allow
    ray_specs = [
        ("parallel", _COLORS["blue"], [(0, h), (x_right, y1_end)]),
        ("center", _COLORS["red"], [(0, 0), (x_right, y2_end)]),
        ("focus", _COLORS["ochre"], [(0, y_hit), (x_right, y3_end)]),
    ]
    for key, color, (lens_pt, end_pt) in ray_specs:
        if key not in allow:
            continue
        hit_px = to_px(*lens_pt)
        tip_px = to_px(-u, h)
        end_px = to_px(*end_pt)
        parts.append(_arrow_segment(tip_px[0], tip_px[1], hit_px[0], hit_px[1],
                                    color=color, width=1.6, head=6.5))
        # 出射段从透镜面到画布右端。
        parts.append(_arrow_segment(hit_px[0], hit_px[1], end_px[0], end_px[1],
                                    color=color, width=1.6, head=6.5))
        if v < 0:
            img_px = to_px(v, hi)
            parts.append(
                f'<line x1="{_n(hit_px[0], 1)}" y1="{_n(hit_px[1], 1)}" '
                f'x2="{_n(img_px[0], 1)}" y2="{_n(img_px[1], 1)}" stroke="{color}" '
                f'stroke-width="1.2" stroke-dasharray="5 3" stroke-opacity="0.72"/>'
            )
    # 物与像。
    obj_px, obj_base = to_px(-u, h), to_px(-u, 0)
    parts.append(_arrow_segment(obj_base[0], obj_base[1], obj_px[0], obj_px[1],
                                color=_COLORS["ink"], width=2.1, head=7))
    parts.append(_halo_text(obj_px[0], obj_px[1] - 8, "物", size=11, color=_COLORS["ink"], halo=False))
    if spec.get("show_image", True):
        img_tip, img_base = to_px(v, hi), to_px(v, 0)
        parts.append(_arrow_segment(img_base[0], img_base[1], img_tip[0], img_tip[1],
                                    color=_COLORS["red"], width=2.0, head=7, dashed=v < 0))
        parts.append(_halo_text(img_tip[0] + 6, img_tip[1] - 7, "像", size=11, color=_COLORS["red"], halo=False))
        if spec.get("show_data", False):
            note = f"v={_n(v, 2)}, m={_n(image['magnification'], 2)}"
            parts.append(_halo_text(width / 2, height - 12, note, size=10.5, color=_COLORS["dim"], halo=False))
    parts.append("</svg>")
    return "".join(parts)


def _render_optics_mirror(spec: dict[str, Any]) -> str:
    """按球面镜成像公式绘制凹/凸/平面镜光路，支持实像、虚像与放大率。"""
    raw_kind = str(spec.get("mirror_type") or spec.get("kind") or "concave").strip().lower()
    kind = "plane" if raw_kind in ("plane", "flat", "平面镜") else (
        "convex" if raw_kind in ("convex", "凸面镜", "凸") else "concave")
    f_raw = abs(_float(spec.get("f") or spec.get("focal_length"), 80.0)) or 80.0
    f_signed = abs(f_raw) if kind == "concave" else (-abs(f_raw) if kind == "convex" else 0.0)
    u = _float(spec.get("object_distance") or spec.get("u"), 150.0)
    h = abs(_float(spec.get("object_height") or spec.get("h"), 40.0))
    image = mirror_image(kind, abs(f_raw), u, h)
    if image is None:
        return ""
    v, hi = image["v"], image["height"]
    x_img = -v
    width = _int(spec.get("width") or 640, 640, 360, 1200)
    height = _int(spec.get("height") or 320, 320, 240, 900)
    title = str(spec.get("title") or {"concave": "凹面镜成像", "convex": "凸面镜成像", "plane": "平面镜成像"}[kind])
    aperture = max(h * 0.9, abs(f_raw) * 0.36 if kind != "plane" else h * 0.9, 1e-3)
    bend = aperture * 0.12 if kind != "plane" else 0.0
    if kind == "concave":
        bend = abs(bend)
    elif kind == "convex":
        bend = -abs(bend)
    x_left = min(-u, x_img if x_img < 0 else 0, -2 * abs(f_raw) if kind != "plane" else -u) - max(u * 0.07, 0.5)
    x_right = max(0.0, x_img if x_img > 0 else 0.0, abs(f_raw) * 0.38 if kind != "plane" else 0.0,
                  abs(bend) * 1.4) + max(u * 0.08, 0.5)
    # 三条镜面光线的入射/反射点（世界坐标 x=0 处为镜面顶点）。
    y_hit_focus = -h * f_signed / (u - f_signed) if kind != "plane" else 0.0
    pts = [(-u, h), (-u, 0), (0, 0), (0, aperture), (0, -aperture),
           (x_img, hi), (x_img, 0), (x_left, 0), (x_right, 0),
           (x_left, h if kind == "plane" else h + h * x_left / f_signed if abs(f_signed) > 1e-9 else h),
           (0, y_hit_focus), (x_left, y_hit_focus)]
    if kind != "plane":
        pts += [(-f_signed, 0), (-2 * f_signed, 0), (-f_signed, 0)]
    to_px = _world_mapper(pts, width, height, title_h=28 if title else 0)
    axis_y = to_px(0, 0)[1]
    parts = _svg_open(width, height, title)
    lx, _ = to_px(x_left, 0)
    rx, _ = to_px(x_right, 0)
    parts.append(
        f'<line x1="{_n(lx, 1)}" y1="{_n(axis_y, 1)}" x2="{_n(rx, 1)}" y2="{_n(axis_y, 1)}" '
        f'stroke="{_COLORS["muted"]}" stroke-width="1.1" stroke-dasharray="7 4"/>'
    )
    if kind != "plane":
        for mark_x, label in ((-f_signed, "F"), (-2 * f_signed, "2F")):
            px, py = to_px(mark_x, 0)
            parts.append(f'<circle cx="{_n(px, 1)}" cy="{_n(py, 1)}" r="2.4" fill="{_COLORS["muted"]}"/>')
            parts.append(_halo_text(px, py + 16, label, size=10, color=_COLORS["dim"], halo=False))
    # 镜面弧（凹面向左弯，中间更靠右；凸面向外鼓）。
    mtop, mbot = to_px(0, aperture), to_px(0, -aperture)
    xm, ym = to_px(0, 0)
    bend_px = bend * (to_px(0, 1)[0] - to_px(0, 0)[0])
    if kind == "plane":
        parts.append(
            f'<line x1="{_n(mtop[0], 1)}" y1="{_n(mtop[1], 1)}" x2="{_n(mbot[0], 1)}" '
            f'y2="{_n(mbot[1], 1)}" stroke="{_COLORS["ink"]}" stroke-width="2.2"/>'
        )
    else:
        parts.append(
            f'<path d="M {_n(mtop[0], 1)} {_n(mtop[1], 1)} Q {_n(xm + 2 * bend_px, 1)} {_n(ym, 1)} '
            f'{_n(mbot[0], 1)} {_n(mbot[1], 1)}" fill="none" stroke="{_COLORS["ink"]}" stroke-width="2.2"/>'
        )
        back_side = 1 if kind == "concave" else -1
        for i in range(9):
            t = (i + 0.7) / 9.7
            y_px = mtop[1] + (mbot[1] - mtop[1]) * t
            curve_x = mtop[0] + 4 * t * (1 - t) * bend_px
            parts.append(
                f'<line x1="{_n(curve_x + back_side * 2, 1)}" y1="{_n(y_px, 1)}" '
                f'x2="{_n(curve_x + back_side * 9, 1)}" y2="{_n(y_px + 5, 1)}" '
                f'stroke="{_COLORS["dim"]}" stroke-width="1.1"/>'
            )
    parts.append(_halo_text(xm + (12 if kind != "convex" else -12), mtop[1] - 8,
                            {"concave": "凹面镜", "convex": "凸面镜", "plane": "平面镜"}[kind],
                            size=11, color=_COLORS["dim"], anchor="start" if kind != "convex" else "end"))

    # 光线。
    colors = (_COLORS["blue"], _COLORS["red"], _COLORS["ochre"])
    ray_hits = [(0.0, h), (0.0, y_hit_focus), (0.0, 0.0)]
    if kind == "plane":
        ray_hits = [(0.0, h), (0.0, 0.0)]
    ray_ids = ["parallel", "focus", "pole"] if kind != "plane" else ["parallel", "pole"]
    requested = spec.get("rays")
    if isinstance(requested, (list, tuple, set)):
        wanted = {str(x).strip().lower() for x in requested}
        allowed = {name for name in ray_ids if name in wanted}
        if allowed:
            ray_ids = [name for name in ray_ids if name in allowed]
    for idx, name in enumerate(ray_ids):
        color = colors[idx % len(colors)]
        _, y_hit = ray_hits[idx]
        hit_px = to_px(0, y_hit)
        tip_px = to_px(-u, h)
        parts.append(_arrow_segment(tip_px[0], tip_px[1], hit_px[0], hit_px[1],
                                    color=color, width=1.6, head=6.5))
        if kind == "plane":
            if name == "parallel":
                ref_end_world = (x_left, h)
            else:
                ref_end_world = (x_left, (h / u) * x_left)
        else:
            if name == "parallel":
                # 过焦点 F=(-f_signed, 0) 的反射线。
                ref_end_world = (x_left, h + (h / f_signed) * x_left)
            elif name == "focus":
                ref_end_world = (x_left, y_hit)
            else:
                ref_end_world = (x_left, (h / u) * x_left)
        end_px = to_px(*ref_end_world)
        parts.append(_arrow_segment(hit_px[0], hit_px[1], end_px[0], end_px[1],
                                    color=color, width=1.6, head=6.5))
        if v < 0:
            img_px = to_px(x_img, hi)
            parts.append(
                f'<line x1="{_n(hit_px[0], 1)}" y1="{_n(hit_px[1], 1)}" '
                f'x2="{_n(img_px[0], 1)}" y2="{_n(img_px[1], 1)}" stroke="{color}" '
                f'stroke-width="1.2" stroke-dasharray="5 3" stroke-opacity="0.72"/>'
            )
    # 物与像。
    obj_tip, obj_base = to_px(-u, h), to_px(-u, 0)
    parts.append(_arrow_segment(obj_base[0], obj_base[1], obj_tip[0], obj_tip[1],
                                color=_COLORS["ink"], width=2.1, head=7))
    parts.append(_halo_text(obj_tip[0], obj_tip[1] - 8, "物", size=11, color=_COLORS["ink"], halo=False))
    if spec.get("show_image", True):
        img_tip, img_base = to_px(x_img, hi), to_px(x_img, 0)
        parts.append(_arrow_segment(img_base[0], img_base[1], img_tip[0], img_tip[1],
                                    color=_COLORS["red"], width=2.0, head=7, dashed=v < 0))
        parts.append(_halo_text(img_tip[0] + 6, img_tip[1] - 7, "像", size=11, color=_COLORS["red"], halo=False))
        if spec.get("show_data", False):
            note = f"v={_n(v, 2)}, m={_n(image['magnification'], 2)}"
            parts.append(_halo_text(width / 2, height - 12, note, size=10.5, color=_COLORS["dim"], halo=False))
    parts.append("</svg>")
    return "".join(parts)


def _render_refraction(spec: dict[str, Any]) -> str:
    """按斯涅尔定律绘制水平界面上的折射/全反射，角度由矢量计算而非手画近似。"""
    raw_from = spec.get("from") if spec.get("from") is not None else spec.get("source")
    raw_hit = spec.get("hit") if spec.get("hit") is not None else spec.get("point")

    def _pair(raw: Any):
        if isinstance(raw, (list, tuple)) and len(raw) >= 2:
            return (_float(raw[0], float("nan")), _float(raw[1], float("nan")))
        if isinstance(raw, dict):
            return (_float(raw.get("x"), float("nan")), _float(raw.get("y"), float("nan")))
        return (float("nan"), float("nan"))

    start, hit = _pair(raw_from), _pair(raw_hit)
    if not all(math.isfinite(v) for v in start + hit):
        return ""
    n1 = _float(spec.get("n1"), 1.0)
    n2 = _float(spec.get("n2"), 1.5)
    if n1 <= 0 or n2 <= 0:
        return ""
    interface_y = _float(spec.get("interface_y"), hit[1]) if spec.get("interface_y") is not None else hit[1]
    # 约定：入射光从上方介质射向水平界面；若起点在界面下方则自动翻转坐标轴。
    flip_y = start[1] > interface_y
    if flip_y:
        start = (start[0], 2 * interface_y - start[1])
        hit = (hit[0], 2 * interface_y - hit[1])
    dx, dy = hit[0] - start[0], hit[1] - start[1]
    length = math.hypot(dx, dy)
    if length < 1e-6 or dy <= 1e-9:
        return ""
    ux, uy = dx / length, dy / length
    sin1 = abs(ux)
    ratio = n1 / n2 * sin1
    total_reflection = ratio > 1.0
    if total_reflection:
        out_dir = (ux, -uy)
    else:
        sin2 = ratio
        cos2 = math.sqrt(max(0.0, 1.0 - sin2 * sin2))
        out_dir = (math.copysign(sin2, ux), cos2)
    ray_len = max(110.0, _float(spec.get("ray_length"), 120.0))
    out_end = (hit[0] + out_dir[0] * ray_len, hit[1] + out_dir[1] * ray_len)
    normal_top = (hit[0], interface_y - 70.0)
    normal_bottom = (hit[0], interface_y + 70.0)
    interface_l = (min(start[0], hit[0]) - max(40.0, abs(dx) * 0.35), interface_y)
    interface_r = (max(start[0], hit[0], out_end[0]) + max(40.0, abs(dx) * 0.35), interface_y)
    pts = [start, hit, out_end, normal_top, normal_bottom, interface_l, interface_r]
    width = _int(spec.get("width") or 600, 600, 320, 1200)
    height = _int(spec.get("height") or 320, 320, 220, 900)
    title = str(spec.get("title") or "光的折射")
    to_px0 = _world_mapper(pts, width, height, title_h=28 if title else 0)

    def to_px(p: tuple[float, float]) -> tuple[float, float]:
        x, y = to_px0(p[0], p[1])
        if flip_y:
            y = height - y
        return (x, y)

    parts = _svg_open(width, height, title)
    # 两层介质浅色底。
    y_if = to_px(hit)[1]
    parts.append(
        f'<rect x="1" y="{_n(y_if, 1)}" width="{width - 2}" height="{_n(max(0.0, height - y_if - 1), 1)}" '
        f'fill="{_COLORS["blue"]}" fill-opacity="0.06"/>'
    )
    parts.append(
        f'<line x1="{_n(to_px(interface_l)[0], 1)}" y1="{_n(y_if, 1)}" '
        f'x2="{_n(to_px(interface_r)[0], 1)}" y2="{_n(y_if, 1)}" stroke="{_COLORS["ink"]}" stroke-width="1.7"/>'
    )
    n_top, n_bot = to_px(normal_top), to_px(normal_bottom)
    parts.append(
        f'<line x1="{_n(n_top[0], 1)}" y1="{_n(n_top[1], 1)}" x2="{_n(n_bot[0], 1)}" '
        f'y2="{_n(n_bot[1], 1)}" stroke="{_COLORS["muted"]}" stroke-width="1.2" stroke-dasharray="5 4"/>'
    )
    # 入射与出射/反射。
    s_px, h_px, e_px = to_px(start), to_px(hit), to_px(out_end)
    parts.append(_arrow_segment(s_px[0], s_px[1], h_px[0], h_px[1], color=_COLORS["blue"], width=1.9, head=7.5))
    parts.append(_arrow_segment(h_px[0], h_px[1], e_px[0], e_px[1],
                                color=_COLORS["red"] if total_reflection else _COLORS["ochre"],
                                width=1.9, head=7.5, dashed=total_reflection))
    # 介质名与法线标注。
    top_side_label = str(spec.get("n1_label") or f"n₁={_n(n1, 3)}")
    bottom_side_label = str(spec.get("n2_label") or f"n₂={_n(n2, 3)}")
    parts.append(_halo_text(to_px(interface_l)[0] + 8, y_if - 14, top_side_label, size=11,
                            color=_COLORS["dim"], anchor="start", halo=False))
    parts.append(_halo_text(to_px(interface_l)[0] + 8, y_if + 20, bottom_side_label, size=11,
                            color=_COLORS["dim"], anchor="start", halo=False))
    parts.append(_halo_text(n_top[0] + 7, (n_top[1] + h_px[1]) / 2, "法线", size=10,
                            color=_COLORS["dim"], anchor="start", halo=False))
    if total_reflection:
        parts.append(_halo_text(h_px[0] + 12, h_px[1] + 26, "发生全反射", size=11.5,
                                color=_COLORS["red"], anchor="start"))
    if spec.get("label"):
        parts.append(_halo_text(width / 2, height - 14, str(spec["label"]), size=10.5,
                                color=_COLORS["dim"], halo=False))
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------


def render_precision_diagram(spec: Any) -> str:
    """渲染精确理科图；未知/非法规格返回空串，由上层继续尝试基础图表或 SVG 兜底。"""
    if not isinstance(spec, dict):
        return ""
    kind = str(spec.get("type") or spec.get("diagram_type") or "").strip().lower()
    aliases = {
        "solid": "solid_geometry",
        "solid3d": "solid_geometry",
        "3d_geometry": "solid_geometry",
        "stereo_geometry": "solid_geometry",
        "立体几何": "solid_geometry",
        "chemical": "chemical_structure",
        "chem_structure": "chemical_structure",
        "molecule": "chemical_structure",
        "化学结构式": "chemical_structure",
        "apparatus": "lab_apparatus",
        "chemical_apparatus": "lab_apparatus",
        "experiment_apparatus": "lab_apparatus",
        "化学实验装置": "lab_apparatus",
        "circuit": "physics_circuit",
        "electric_circuit": "physics_circuit",
        "电路图": "physics_circuit",
        "lens": "thin_lens",
        "optics_lens": "thin_lens",
        "透镜成像": "thin_lens",
        "mirror": "optics_mirror",
        "spherical_mirror": "optics_mirror",
        "球面镜": "optics_mirror",
        "refraction": "optics_refraction",
        "optics_refraction": "optics_refraction",
        "折射": "optics_refraction",
    }
    kind = aliases.get(kind, kind)
    try:
        if kind == "solid_geometry":
            return _render_solid_geometry(spec)
        if kind == "chemical_structure":
            return _render_chemical_structure(spec)
        if kind == "lab_apparatus":
            return _render_lab_apparatus(spec)
        if kind == "physics_circuit":
            return _render_physics_circuit(spec)
        if kind == "thin_lens":
            return _render_thin_lens(spec)
        if kind == "optics_mirror":
            return _render_optics_mirror(spec)
        if kind == "optics_refraction":
            return _render_refraction(spec)
    except (ArithmeticError, KeyError, TypeError, ValueError):
        return ""
    return ""
