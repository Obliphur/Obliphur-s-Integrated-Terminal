# -*- coding: utf-8 -*-
"""情景房间纯本地 SVG 空间渲染引擎（A2 2.5D 等距微缩剖面屋 + A1 2D 建筑平面蓝图）。

零外部依赖，共享同一份归一化 layout JSON，通过 CSS 变量自适应全部 OIT 主题与昼夜光影。
"""

import json

from comm.room_space import ISO
from .room_pixel import PIXEL_JS

SCENE_CSS = r"""
.scene-stage {
  position: relative;
  flex: 1;
  min-height: 0;
  border-radius: 14px;
  border: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
  background: radial-gradient(ellipse at 52% 28%,
    color-mix(in srgb, var(--accent) 7%, var(--bg-card)) 0%,
    color-mix(in srgb, var(--bg) 94%, var(--bg-card)) 78%,
    var(--bg) 100%);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 480ms ease, border-color 320ms ease;
}
.scene-stage[data-light="dawn"] {
  background: radial-gradient(ellipse at 64% 18%,
    color-mix(in srgb, #f1b99a 18%, var(--bg-card)) 0%,
    color-mix(in srgb, var(--bg) 92%, var(--bg-card)) 76%,
    var(--bg) 100%);
}
.scene-stage[data-light="day"] {
  background: radial-gradient(ellipse at 66% 14%,
    color-mix(in srgb, #a9d0ee 18%, var(--bg-card)) 0%,
    color-mix(in srgb, var(--bg) 95%, var(--bg-card)) 78%,
    var(--bg) 100%);
}
.scene-stage[data-light="dusk"] {
  background: radial-gradient(ellipse at 68% 20%,
    color-mix(in srgb, #e5986e 18%, var(--bg-card)) 0%,
    color-mix(in srgb, var(--bg) 92%, var(--bg-card)) 78%,
    var(--bg) 100%);
}
.scene-stage[data-light="night"] {
  background: radial-gradient(ellipse at 60% 16%,
    color-mix(in srgb, #5270aa 16%, var(--bg-card)) 0%,
    color-mix(in srgb, var(--bg) 96%, #0c1018) 82%,
    color-mix(in srgb, var(--bg) 94%, #090d14) 100%);
}
html[data-theme-name="serene"] .scene-stage {
  border-color: var(--hairline);
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.65), inset 0 -18px 36px -28px rgba(38,54,84,0.16);
}
html[data-theme-name="serene_dark"] .scene-stage {
  border-color: var(--hairline);
  box-shadow: inset 0 0 42px rgba(0,0,0,0.36);
}
.scene-svg {
  width: 100%;
  height: 100%;
  display: block;
  user-select: none;
  touch-action: manipulation;
}
.scene-svg text {
  font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
}
.rs-mode-chip {
  position: absolute;
  top: 8px;
  right: 10px;
  z-index: 6;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  color: var(--text-dim);
  background: color-mix(in srgb, var(--bg-card) 82%, transparent);
  border: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
  backdrop-filter: blur(8px);
  white-space: nowrap;
  pointer-events: none;
  letter-spacing: 0.02em;
}
.rs-light-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: var(--gold, #c9a46d);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--gold, #c9a46d) 24%, transparent);
}
.scene-stage[data-light="day"] .rs-light-dot { background: #77b2dd; }
.scene-stage[data-light="dawn"] .rs-light-dot { background: #e8b093; }
.scene-stage[data-light="dusk"] .rs-light-dot { background: #e29664; }
.scene-stage[data-light="night"] .rs-light-dot { background: #8fa9e0; }

.rs-item {
  cursor: pointer;
  outline: none;
  transition: filter 160ms ease, opacity 160ms ease;
}
.rs-item:hover,
.rs-item.is-hovered {
  filter: drop-shadow(0 0 5px color-mix(in srgb, var(--accent) 52%, transparent)) brightness(1.06);
}
.rs-item:hover .rs-outline,
.rs-item.is-hovered .rs-outline {
  stroke: var(--accent) !important;
  stroke-width: 1.8 !important;
}
.rs-item:hover .rs-wall-zone,
.rs-item.is-hovered .rs-wall-zone,
.scene-stage.is-preview .rs-wall-zone {
  opacity: 0.16 !important;
  stroke: var(--accent) !important;
  stroke-dasharray: 4 3;
}
.rs-item-label {
  opacity: 0;
  pointer-events: none;
  transition: opacity 150ms ease;
}
.rs-item:hover .rs-item-label,
.rs-item.is-hovered .rs-item-label,
.rs-item.always-label .rs-item-label,
.scene-stage.is-preview .rs-item-label {
  opacity: 1;
}
.rs-actor {
  cursor: pointer;
  transition: transform 420ms cubic-bezier(.22,.61,.36,1), filter 160ms ease;
}
.rs-actor:hover {
  filter: drop-shadow(0 0 7px color-mix(in srgb, var(--accent) 58%, transparent));
}
.rs-standee-acrylic {
  filter: drop-shadow(0 0 1.2px #ffffff) drop-shadow(0 0 1.2px #ffffff) drop-shadow(0 2px 4px rgba(0,0,0,0.28));
}
.rs-standee-img {
  filter: drop-shadow(0 2px 4px rgba(0,0,0,0.22));
}
.rs-lamp-hit:hover {
  filter: brightness(1.12);
}
.rs-dropped {
  cursor: pointer;
  transition: transform 150ms ease, filter 150ms ease;
}
.rs-dropped:hover {
  filter: drop-shadow(0 0 5px color-mix(in srgb, var(--gold, #c9a46d) 72%, transparent));
}
.rs-tether {
  fill: none;
  stroke: var(--accent);
  stroke-width: 2;
  stroke-linecap: round;
  stroke-dasharray: 4 4;
  opacity: 0.72;
  pointer-events: none;
}
@keyframes rsWavePulse {
  0% { opacity: 0.48; transform: scale(0.92); }
  50% { opacity: 1.0; transform: scale(1.04); }
  100% { opacity: 0.48; transform: scale(1.08); }
}
.rs-wave {
  transform-box: fill-box;
  transform-origin: center;
  animation: rsWavePulse 2.1s ease-in-out infinite;
}
@keyframes rsFloatSoft {
  0%, 100% { transform: translateY(0px); }
  50% { transform: translateY(-2.4px); }
}
.rs-float {
  animation: rsFloatSoft 3.2s ease-in-out infinite;
}
@keyframes rsLampBreath {
  0%, 100% { opacity: 0.56; }
  50% { opacity: 0.78; }
}
.rs-lamp-glow {
  pointer-events: none;
  animation: rsLampBreath 4.6s ease-in-out infinite;
}
.rs-hover-pill {
  position: absolute;
  left: 14px;
  bottom: 12px;
  z-index: 6;
  max-width: calc(100% - 28px);
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 1.35;
  color: var(--text);
  background: color-mix(in srgb, var(--bg-card) 88%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent) 26%, var(--border));
  backdrop-filter: blur(10px);
  box-shadow: 0 6px 20px rgba(0,0,0,0.14);
  pointer-events: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  opacity: 0;
  transform: translateY(4px);
  transition: opacity 150ms ease, transform 150ms ease;
}
.rs-hover-pill.visible {
  opacity: 1;
  transform: translateY(0);
}
html[data-pixel="1"] .scene-svg {
  shape-rendering: crispEdges;
}
html[data-pixel="1"] .rs-actor,
html[data-pixel="1"] .rs-wave,
html[data-pixel="1"] .rs-float,
html[data-pixel="1"] .rs-lamp-glow {
  animation: none !important;
  transition: none !important;
}
html[data-pixel="1"] .scene-stage,
html[data-pixel="1"] .rs-hover-pill,
html[data-pixel="1"] .rs-mode-chip {
  border-radius: 4px;
  backdrop-filter: none;
}
@media (prefers-reduced-motion: reduce) {
  .rs-actor, .rs-wave, .rs-float, .rs-lamp-glow {
    animation: none !important;
    transition: none !important;
  }
}
"""

VIEW_JS = r"""
// 只投影视图副本。世界坐标、交互 ID 和服务器的路径始终保持原值。
const RoomView=(()=>{
  function turn(q,[x,y,...tail],vector=false){
    const a=vector?0:1;
    switch(q&3){
      case 1:return [a-y,x,...tail];
      case 2:return [a-x,a-y,...tail];
      case 3:return [y,a-x,...tail];
      default:return [x,y,...tail];
    }
  }
  function scene(state,q){
    if(!q)return state;
    const point=p=>{
      if(!p)return p;
      const [x,y]=turn(q,[p.x,p.y]);
      return {...p,x,y};
    };
    const walls=['north','east','south','west'];
    const items=(state.layout?.items||[]).map(it=>{
      const wall=walls.indexOf(it.wall);
      return {...point(it),w:q%2?it.h:it.w,h:q%2?it.w:it.h,
        wall:wall<0?it.wall:walls[(wall+q)%4],sourceItem:it};
    });
    const occupants=(state.occupants||[]).map(a=>{
      const p=a.pixelPose;
      const row={...a,anchor:point(a.anchor),standee_url:''};
      if(!a.pixelDir||!p)return row;
      const facing=turn(q,p.facing,true);
      const contacts=p.contacts&&{...p.contacts,points:Object.fromEntries(
        Object.entries(p.contacts.points).map(([key,v])=>[key,turn(q,v)]))};
      return {...row,pixelDir:RoomPixel.direction(facing),
        pixelPose:{...p,anchor:turn(q,p.anchor),facing,contacts}};
    });
    return {...state,quarter:q,layout:{...state.layout,items},occupants,
      local_lights:(state.local_lights||[]).map(point),
      dropped_clothing:(state.dropped_clothing||[]).map(d=>({...d,anchor:point(d.anchor)}))};
  }
  return {turn,scene};
})();
"""

SCENE_JS = PIXEL_JS + VIEW_JS + r"""
(function () {
  "use strict";

  const NS = "http://www.w3.org/2000/svg";
  const LIGHT_NAMES = { dawn: "晨光", day: "白昼", dusk: "暮色", night: "夜色" };
  const ACTOR_PALETTE_LIGHT = ["#4f6fa8", "#8f6aa6", "#4f8d85", "#b2725b", "#648258", "#9c6278"];
  const ACTOR_PALETTE_DARK  = ["#95b2ec", "#c8a8ec", "#7ed0c6", "#e0a58b", "#a2cb8f", "#df9eb6"];

  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    if (attrs) {
      for (const k in attrs) {
        if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) {
          n.setAttribute(k, String(attrs[k]));
        }
      }
    }
    if (parent) parent.appendChild(n);
    return n;
  }

  function pts(list) {
    return list.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  }

  function hashStr(s) {
    let h = 2166136261;
    const str = String(s || "");
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return Math.abs(h);
  }

  function hexToRgb(hex) {
    const m = String(hex || "").trim().match(/^#?([0-9a-f]{3}|[0-9a-f]{6})$/i);
    if (!m) return null;
    let h = m[1];
    if (h.length === 3) h = h[0]+h[0]+h[1]+h[1]+h[2]+h[2];
    const n = parseInt(h, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function mix(c1, c2, t) {
    const a = hexToRgb(c1), b = hexToRgb(c2);
    if (!a || !b) return c1;
    const k = Math.max(0, Math.min(1, t));
    const r = Math.round(a[0] + (b[0] - a[0]) * k);
    const g = Math.round(a[1] + (b[1] - a[1]) * k);
    const bl = Math.round(a[2] + (b[2] - a[2]) * k);
    return `rgb(${r},${g},${bl})`;
  }

  function isDarkBg(bgHex) {
    const rgb = hexToRgb(bgHex);
    if (!rgb) return false;
    const lum = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
    return lum < 0.45;
  }

  function getPalette(state, light) {
    const colors = (state && state.colors) || {};
    const theme = String(colors.name || "");
    const bg = colors.bg || "#f4f6fa";
    const card = colors.bg_card || "#ffffff";
    const accent = colors.accent || "#526da5";
    const text = colors.text || "#1f2733";
    const textDim = colors.text_dim || "#64748b";
    const border = colors.border || "#d5dce6";
    const dark = isDarkBg(bg);
    const tone = String((state && state.layout && state.layout.floor_tone) || "wood");
    const isClaude = theme.startsWith("claude");

    const floorBases = dark
      ? { wood: "#3a312c", stone: "#323943", linen: "#3b3831", slate: "#272e3a" }
      : { wood: "#dfd1bc", stone: "#d9dde2", linen: "#e5decb", slate: "#cbd2dc" };
    const wallTopBase = dark ? "#404858" : (isClaude ? "#f0eae0" : "#eef1f6");
    const wallWestBase = dark ? "#2c3341" : (isClaude ? "#e5ddd0" : "#dfe5ee");
    const wallNorthBase = dark ? "#333b4a" : (isClaude ? "#ede6da" : "#e8edf4");

    const finishes = state?.layout?.colors || {};
    const floorBase = finishes.floor || floorBases[tone] || floorBases.wood;
    const skyMap = {
      dawn: ["#e5a98d", "#f5d7be", "#98a9cf"],
      day:  ["#7cb0db", "#bddbf2", "#e8f3fb"],
      dusk: ["#6f6493", "#cf8e76", "#f2c399"],
      night: ["#101828", "#1d2b48", "#354a73"],
    };
    const beamMap = {
      dawn: dark ? "rgba(244,187,145,0.16)" : "rgba(255,212,174,0.34)",
      day:  dark ? "rgba(182,216,245,0.14)" : "rgba(255,250,236,0.42)",
      dusk: dark ? "rgba(235,152,108,0.18)" : "rgba(255,196,144,0.34)",
      night: dark ? "rgba(146,178,236,0.13)" : "rgba(162,188,232,0.22)",
    };

    const rawLamp = String((state && state.lamp_mode) || "off").toLowerCase();
    const lampMode = (light === "night" && (rawLamp === "lamp" || rawLamp === "ceiling")) ? rawLamp : "off";
    const isLampOn = light === "night" && lampMode === "lamp";
    const isCeilingOn = light === "night" && lampMode === "ceiling";

    return {
      dark, theme, bg, card, accent, text, textDim, border,
      gold: dark ? "#d1af7a" : "#ab8753",
      danger: dark ? "#e57373" : "#c84646",
      stroke: dark ? "rgba(220,230,248,0.22)" : "rgba(38,52,74,0.24)",
      strokeSoft: dark ? "rgba(220,230,248,0.11)" : "rgba(38,52,74,0.12)",
      shadow: dark ? "rgba(0,0,0,0.44)" : "rgba(32,44,64,0.15)",
      shadowSoft: dark ? "rgba(0,0,0,0.26)" : "rgba(32,44,64,0.09)",
      floorBase,
      floorLine: dark ? "rgba(255,255,255,0.045)" : "rgba(62,48,32,0.075)",
      slabLeft: mix(floorBase, dark ? "#141820" : "#5e564c", 0.36),
      slabRight: mix(floorBase, dark ? "#0f1218" : "#49423a", 0.50),
      wallTop: wallTopBase,
      wallWest: finishes.wall || wallWestBase,
      wallNorth: finishes.wall ? mix(finishes.wall,"#ffffff",0.06) : wallNorthBase,
      baseboardW: mix(wallWestBase, dark ? "#181d26" : "#807a72", 0.30),
      baseboardN: mix(wallNorthBase, dark ? "#181d26" : "#807a72", 0.25),
      woodTop: finishes.wood || (dark ? "#6e5647" : "#c6a481"),
      woodLeft: finishes.wood ? mix(finishes.wood,"#000000",.22) : dark ? "#534035" : "#ab8967",
      woodRight: finishes.wood ? mix(finishes.wood,"#000000",.34) : dark ? "#403128" : "#8f7052",
      woodDarkTop: dark ? "#4c3b32" : "#7b604a",
      woodDarkLeft: dark ? "#392c25" : "#644c39",
      woodDarkRight: dark ? "#2a201b" : "#4f3b2c",
      whiteTop: dark ? "#6a7486" : "#f6f7fa",
      whiteLeft: dark ? "#525b6b" : "#dfe4ec",
      whiteRight: dark ? "#404856" : "#cbd2de",
      fabricTop: mix(accent, dark ? "#364052" : "#edf1f7", dark ? 0.58 : 0.62),
      fabricLeft: mix(accent, dark ? "#28303e" : "#cfd8e6", dark ? 0.62 : 0.58),
      fabricRight: mix(accent, dark ? "#1e2531" : "#b8c4d8", dark ? 0.68 : 0.55),
      rugFill: finishes.rug || mix(accent, dark ? "#2b323e" : "#efeae1", dark ? 0.72 : 0.76),
      rugBorder: mix(accent, dark ? "#5a677e" : "#b5a690", 0.55),
      pianoTop: dark ? "#2a2f3a" : "#343a47",
      pianoLeft: dark ? "#1d212a" : "#252b36",
      pianoRight: dark ? "#161921" : "#1c212b",
      sky: skyMap[light] || skyMap.day,
      beam: beamMap[light] || beamMap.day,
      tone, light,
      lampMode,
      isLightNight: isLampOn,
      isCeilingOn,
      actorPalette: dark ? ACTOR_PALETTE_DARK : ACTOR_PALETTE_LIGHT,
    };
  }

  function actorColor(actor, pal) {
    if (actor.is_me) return pal.accent;
    return pal.actorPalette[hashStr(actor.id) % pal.actorPalette.length];
  }

  function pickLabelBg(pal) {
    return pal.dark ? "rgba(22,27,36,0.88)" : "rgba(255,255,255,0.92)";
  }

  /* ── 等距投影 A2（x: 西->东, y: 北->南, z: 高度 px） ── */
  const ISO = { ...__ROOM_PROJECTION__, wallH: 146, wt: 11, slab: 24 };
  function iso(x, y, z) {
    return [ISO.ox + (x - y) * ISO.hw, ISO.oy + (x + y) * ISO.hh - (z || 0)];
  }

  function drawIsoBox(g, x0, y0, x1, y1, z0, z1, fills, pal, opts) {
    const o = opts || {};
    if (g._depthBoxes) g._depthBoxes.push([x0,x1,y0,y1,z0,z1]);
    const sw = o.sw !== undefined ? o.sw : 0.9;
    const stroke = o.stroke !== undefined ? o.stroke : pal.stroke;
    const cls = o.outline ? "rs-outline" : null;
    // 右侧面 (x = x1)
    el("polygon", {
      points: pts([iso(x1, y0, z0), iso(x1, y1, z0), iso(x1, y1, z1), iso(x1, y0, z1)]),
      fill: fills.right, stroke, "stroke-width": sw, "stroke-linejoin": "round", class: cls,
    }, g);
    // 左侧面 (y = y1)
    el("polygon", {
      points: pts([iso(x0, y1, z0), iso(x1, y1, z0), iso(x1, y1, z1), iso(x0, y1, z1)]),
      fill: fills.left, stroke, "stroke-width": sw, "stroke-linejoin": "round", class: cls,
    }, g);
    // 顶面 (z = z1)
    el("polygon", {
      points: pts([iso(x0, y0, z1), iso(x1, y0, z1), iso(x1, y1, z1), iso(x0, y1, z1)]),
      fill: fills.top, stroke, "stroke-width": sw, "stroke-linejoin": "round", class: cls,
    }, g);
  }

  function drawIsoFloorShadow(g, x0, y0, x1, y1, pad, pal) {
    const p = pad || 0.014;
    el("polygon", {
      points: pts([
        iso(x0 - p * 0.4, y0 - p * 0.2, 0),
        iso(x1 + p, y0 + p * 0.2, 0),
        iso(x1 + p * 1.1, y1 + p * 1.1, 0),
        iso(x0 - p * 0.2, y1 + p * 0.9, 0),
      ]),
      fill: pal.shadowSoft,
    }, g);
  }

  function drawSkyBackdrop(defs, idPrefix, pal, light) {
    const grad = el("linearGradient", { id: idPrefix + "-sky", x1: "0%", y1: "0%", x2: "0%", y2: "100%" }, defs);
    el("stop", { offset: "0%", "stop-color": pal.sky[0] }, grad);
    el("stop", { offset: "58%", "stop-color": pal.sky[1] }, grad);
    el("stop", { offset: "100%", "stop-color": pal.sky[2] }, grad);

    const beamGrad = el("linearGradient", { id: idPrefix + "-beam", x1: "75%", y1: "0%", x2: "15%", y2: "100%" }, defs);
    el("stop", { offset: "0%", "stop-color": pal.beam }, beamGrad);
    el("stop", { offset: "100%", "stop-color": "rgba(255,255,255,0)" }, beamGrad);

    const lampGrad = el("radialGradient", { id: idPrefix + "-lamp", cx: "50%", cy: "50%", r: "50%" }, defs);
    el("stop", { offset: "0%", "stop-color": pal.dark ? "rgba(255,204,126,0.68)" : "rgba(255,214,126,0.52)" }, lampGrad);
    el("stop", { offset: "52%", "stop-color": pal.dark ? "rgba(255,190,104,0.24)" : "rgba(255,204,116,0.20)" }, lampGrad);
    el("stop", { offset: "100%", "stop-color": "rgba(255,204,126,0)" }, lampGrad);

    const ceilGrad = el("radialGradient", { id: idPrefix + "-ceiling", cx: "50%", cy: "38%", r: "65%" }, defs);
    el("stop", { offset: "0%", "stop-color": "rgba(255,248,230,0.34)" }, ceilGrad);
    el("stop", { offset: "65%", "stop-color": "rgba(255,244,218,0.12)" }, ceilGrad);
    el("stop", { offset: "100%", "stop-color": "rgba(255,244,218,0)" }, ceilGrad);
  }

  function drawIsoFloorDetails(parent, pal, state) {
    // 地板质感线条
    if (pal.tone === "wood") {
      const n = 10;
      for (let i = 1; i < n; i++) {
        const t = i / n;
        const a = iso(0, t, 0), b = iso(1, t, 0);
        el("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: pal.floorLine, "stroke-width": 1 }, parent);
      }
      for (let i = 0; i < n; i++) {
        const y0 = i / n, y1 = (i + 1) / n;
        for (let k = 0; k < 2; k++) {
          const sx = ((i * 0.37 + k * 0.51) % 0.88) + 0.06;
          const a = iso(sx, y0, 0), b = iso(sx, y1, 0);
          el("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: pal.floorLine, "stroke-width": 0.9 }, parent);
        }
      }
    } else if (pal.tone === "slate" || pal.tone === "stone") {
      for (let i = 1; i < 6; i++) {
        const t = i / 6;
        const a1 = iso(0, t, 0), b1 = iso(1, t, 0);
        const a2 = iso(t, 0, 0), b2 = iso(t, 1, 0);
        el("line", { x1: a1[0], y1: a1[1], x2: b1[0], y2: b1[1], stroke: pal.floorLine, "stroke-width": 1 }, parent);
        el("line", { x1: a2[0], y1: a2[1], x2: b2[0], y2: b2[1], stroke: pal.floorLine, "stroke-width": 1 }, parent);
      }
    } else {
      for (let i = 1; i < 5; i++) {
        const t = i / 5;
        const a = iso(0, t, 0), b = iso(1, t, 0);
        el("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: pal.floorLine, "stroke-width": 1.1 }, parent);
      }
    }

    // 中央编织地毯：严格铺在中央活动区，避免压在家具脚下显得杂乱
    const style = (state && state.layout && state.layout.style) || "room";
    const rx0 = style === "lounge" ? 0.24 : 0.23;
    const ry0 = style === "lounge" ? 0.45 : 0.39;
    const rx1 = style === "lounge" ? 0.72 : 0.67;
    const ry1 = style === "lounge" ? 0.81 : 0.77;
    el("polygon", {
      points: pts([iso(rx0, ry0, 0.5), iso(rx1, ry0, 0.5), iso(rx1, ry1, 0.5), iso(rx0, ry1, 0.5)]),
      fill: pal.rugFill, stroke: pal.rugBorder, "stroke-width": 1.15, opacity: 0.92,
    }, parent);
    el("polygon", {
      points: pts([iso(rx0 + 0.03, ry0 + 0.03, 0.6), iso(rx1 - 0.03, ry0 + 0.03, 0.6), iso(rx1 - 0.03, ry1 - 0.03, 0.6), iso(rx0 + 0.03, ry1 - 0.03, 0.6)]),
      fill: "none", stroke: pal.rugBorder, "stroke-width": 0.85, "stroke-dasharray": "4 3", opacity: 0.52,
    }, parent);
  }

  function drawIsoShell(svg, pal, state) {
    const g = el("g", { class: "rs-shell" }, svg);
    // 接地悬影
    el("polygon", {
      points: pts([
        [ISO.ox, ISO.oy + 12],
        [ISO.ox + ISO.hw + 8, ISO.oy + ISO.hh + ISO.slab + 10],
        [ISO.ox, ISO.oy + ISO.hh * 2 + ISO.slab + 20],
        [ISO.ox - ISO.hw - 8, ISO.oy + ISO.hh + ISO.slab + 10],
      ]),
      fill: pal.shadow,
    }, g);

    // 地板厚度边
    el("polygon", {
      points: pts([iso(0, 1, 0), iso(1, 1, 0), iso(1, 1, -ISO.slab), iso(0, 1, -ISO.slab)]),
      fill: pal.slabLeft, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    el("polygon", {
      points: pts([iso(1, 0, 0), iso(1, 1, 0), iso(1, 1, -ISO.slab), iso(1, 0, -ISO.slab)]),
      fill: pal.slabRight, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);

    // 地板顶面
    el("polygon", {
      points: pts([iso(0, 0, 0), iso(1, 0, 0), iso(1, 1, 0), iso(0, 1, 0)]),
      fill: pal.floorBase, stroke: pal.stroke, "stroke-width": 1,
    }, g);
    drawIsoFloorDetails(g, pal, state);

    const H = ISO.wallH;
    const t = 0.036; // 归一化墙厚

    // 西墙（左侧背墙 x=0）
    el("polygon", {
      points: pts([iso(0, 0, 0), iso(0, 1, 0), iso(0, 1, H), iso(0, 0, H)]),
      fill: pal.wallWest, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    // 西墙外沿切面
    el("polygon", {
      points: pts([iso(-t, 1, -ISO.slab), iso(0, 1, -ISO.slab), iso(0, 1, H), iso(-t, 1, H)]),
      fill: pal.slabRight, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    // 西墙顶部切面
    el("polygon", {
      points: pts([iso(-t, -t, H), iso(0, 0, H), iso(0, 1, H), iso(-t, 1, H)]),
      fill: pal.wallTop, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    // 西墙踢脚线
    el("polygon", {
      points: pts([iso(0, 0, 0), iso(0, 1, 0), iso(0, 1, 9), iso(0, 0, 9)]),
      fill: pal.baseboardW,
    }, g);

    // 北墙（右侧背墙 y=0）
    el("polygon", {
      points: pts([iso(0, 0, 0), iso(1, 0, 0), iso(1, 0, H), iso(0, 0, H)]),
      fill: pal.wallNorth, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    // 北墙外沿切面
    el("polygon", {
      points: pts([iso(1, -t, -ISO.slab), iso(1, 0, -ISO.slab), iso(1, 0, H), iso(1, -t, H)]),
      fill: pal.slabLeft, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    // 北墙顶部切面
    el("polygon", {
      points: pts([iso(-t, -t, H), iso(1, -t, H), iso(1, 0, H), iso(0, 0, H)]),
      fill: pal.wallTop, stroke: pal.stroke, "stroke-width": 0.9,
    }, g);
    // 北墙踢脚线
    el("polygon", {
      points: pts([iso(0, 0, 0), iso(1, 0, 0), iso(1, 0, 9), iso(0, 0, 9)]),
      fill: pal.baseboardN,
    }, g);

    // 墙角柔和垂直线
    const c0 = iso(0, 0, 0), c1 = iso(0, 0, H);
    el("line", { x1: c0[0], y1: c0[1], x2: c1[0], y2: c1[1], stroke: pal.stroke, "stroke-width": 1 }, g);
  }

  function appendHoverLabel(g, sx, sy, text, pal) {
    const lg = el("g", { class: "rs-item-label" }, g);
    const w = Math.max(40, String(text || "").length * 12 + 16);
    el("rect", {
      x: sx - w / 2, y: sy - 22, width: w, height: 20, rx: 10,
      fill: pickLabelBg(pal), stroke: pal.accent, "stroke-width": 1,
    }, lg);
    const t = el("text", {
      x: sx, y: sy - 8.5, "text-anchor": "middle", "font-size": 11,
      fill: pal.text, "font-weight": 600,
    }, lg);
    t.textContent = text;
  }

  function boundsOf(it) {
    const x0 = Math.max(0.0, it.x - it.w * 0.5);
    const x1 = Math.min(1.0, it.x + it.w * 0.5);
    const y0 = Math.max(0.0, it.y - it.h * 0.5);
    const y1 = Math.min(1.0, it.y + it.h * 0.5);
    return { x0, y0, x1, y1, cx: (x0 + x1) * 0.5, cy: (y0 + y1) * 0.5 };
  }

  function drawSkyDetails(g, tl, tr, br, bl, light) {
    // 极简窗景：月亮/星点或云带
    const cx = (tl[0] + tr[0] + br[0] + bl[0]) * 0.25;
    const cy = (tl[1] + tr[1] + br[1] + bl[1]) * 0.25;
    if (light === "night") {
      el("circle", { cx: cx + 14, cy: cy - 12, r: 7, fill: "#f4e6bd", opacity: 0.92 }, g);
      el("circle", { cx: cx + 18, cy: cy - 14, r: 6.2, fill: "#18243c" }, g);
      const stars = [[-18, -14], [-6, -20], [2, -6], [-26, 2], [28, -4]];
      for (const [dx, dy] of stars) {
        el("circle", { cx: cx + dx, cy: cy + dy, r: 1.15, fill: "#f7eed6", opacity: 0.8 }, g);
      }
    } else if (light === "dawn" || light === "dusk") {
      el("circle", { cx: cx + (light === "dawn" ? -14 : 16), cy: cy + 8, r: 8.5, fill: "#fff0d2", opacity: 0.78 }, g);
    } else {
      el("ellipse", { cx: cx - 10, cy: cy - 6, rx: 14, ry: 4.5, fill: "#ffffff", opacity: 0.55 }, g);
      el("ellipse", { cx: cx + 12, cy: cy + 4, rx: 11, ry: 3.5, fill: "#ffffff", opacity: 0.42 }, g);
    }
  }

  function drawWindowIso(g, it, pal, state, light, idPrefix, beamLayer) {
    const b = boundsOf(it);
    const isFloorWin = String(it.label || "").includes("落地");
    const z0 = isFloorWin ? 10 : 42;
    const z1 = isFloorWin ? 116 : 114;
    const frameFill = pal.dark ? "#545f73" : "#fcfdff";
    if (it.wall === "west") {
      const y0 = Math.max(0.08, b.y0), y1 = Math.min(0.92, b.y1);
      const tl = iso(0.002, y0, z1), tr = iso(0.002, y1, z1), br = iso(0.002, y1, z0), bl = iso(0.002, y0, z0);
      el("polygon", { points: pts([tl, tr, br, bl]), fill: `url(#${idPrefix}-sky)`, stroke: frameFill, "stroke-width": 4.5, class: "rs-outline" }, g);
      drawSkyDetails(g, tl, tr, br, bl, light);
      const ym = (y0 + y1) * 0.5, zm = (z0 + z1) * 0.5;
      el("line", { x1: iso(0.004, ym, z0)[0], y1: iso(0.004, ym, z0)[1], x2: iso(0.004, ym, z1)[0], y2: iso(0.004, ym, z1)[1], stroke: frameFill, "stroke-width": 2.4 }, g);
      el("line", { x1: iso(0.004, y0, zm)[0], y1: iso(0.004, y0, zm)[1], x2: iso(0.004, y1, zm)[0], y2: iso(0.004, y1, zm)[1], stroke: frameFill, "stroke-width": 2.4 }, g);
      // 地板光斑
      if (beamLayer) {
        el("polygon", {
          points: pts([iso(0.01, y0, 0.8), iso(0.01, y1, 0.8), iso(0.42, y1 + 0.08, 0.8), iso(0.42, y0 + 0.08, 0.8)]),
          fill: `url(#${idPrefix}-beam)`,
        }, beamLayer);
      }
      appendHoverLabel(g, (tl[0] + tr[0]) * 0.5, Math.min(tl[1], tr[1]) - 4, it.label, pal);
      return;
    }
    if (it.wall === "south" || it.wall === "east") {
      // 前沿低窗台示意
      const y = it.wall === "south" ? 0.99 : b.y0;
      const x = it.wall === "east" ? 0.99 : b.x0;
      const p1 = it.wall === "south" ? iso(b.x0, y, 2) : iso(x, b.y0, 2);
      const p2 = it.wall === "south" ? iso(b.x1, y, 2) : iso(x, b.y1, 2);
      el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: pal.sky[1], "stroke-width": 7, "stroke-linecap": "round", class: "rs-outline" }, g);
      appendHoverLabel(g, (p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5 - 6, it.label, pal);
      return;
    }
    // 默认北墙窗（斜射光斑铺满书桌与木地板！）
    const x0 = Math.max(0.08, b.x0), x1 = Math.min(0.92, b.x1);
    const tl = iso(x0, 0.002, z1), tr = iso(x1, 0.002, z1), br = iso(x1, 0.002, z0), bl = iso(x0, 0.002, z0);
    el("polygon", { points: pts([tl, tr, br, bl]), fill: `url(#${idPrefix}-sky)`, stroke: frameFill, "stroke-width": 5, "stroke-linejoin": "round", class: "rs-outline" }, g);
    drawSkyDetails(g, tl, tr, br, bl, light);
    const mid1 = x0 + (x1 - x0) * (isFloorWin ? 0.33 : 0.5);
    const mid2 = x0 + (x1 - x0) * 0.67;
    const zm = (z0 + z1) * 0.52;
    el("line", { x1: iso(mid1, 0.004, z0)[0], y1: iso(mid1, 0.004, z0)[1], x2: iso(mid1, 0.004, z1)[0], y2: iso(mid1, 0.004, z1)[1], stroke: frameFill, "stroke-width": 2.4 }, g);
    if (isFloorWin) {
      el("line", { x1: iso(mid2, 0.004, z0)[0], y1: iso(mid2, 0.004, z0)[1], x2: iso(mid2, 0.004, z1)[0], y2: iso(mid2, 0.004, z1)[1], stroke: frameFill, "stroke-width": 2.4 }, g);
    } else {
      el("line", { x1: iso(x0, 0.004, zm)[0], y1: iso(x0, 0.004, zm)[1], x2: iso(x1, 0.004, zm)[0], y2: iso(x1, 0.004, zm)[1], stroke: frameFill, "stroke-width": 2.2 }, g);
    }
    // 突出窗台板
    drawIsoBox(g, x0 - 0.015, 0.0, x1 + 0.015, 0.036, z0 - 4, z0 + 2, {
      top: pal.whiteTop, left: pal.whiteLeft, right: pal.whiteRight,
    }, pal, { sw: 0.7 });
    // 斜向窗光
    if (beamLayer) {
      el("polygon", {
        points: pts([
          iso(x0, 0.01, 0.8),
          iso(x1, 0.01, 0.8),
          iso(Math.min(0.96, x1 + 0.08), 0.58, 0.8),
          iso(Math.max(0.08, x0 - 0.12), 0.58, 0.8),
        ]),
        fill: `url(#${idPrefix}-beam)`,
      }, beamLayer);
    }
    appendHoverLabel(g, (tl[0] + tr[0]) * 0.5, Math.min(tl[1], tr[1]) - 4, it.label, pal);
  }

  function doorStateSummary(state) {
    const doors = (state && Array.isArray(state.doors)) ? state.doors : [];
    return {
      locked: Boolean((state && state.room && state.room.locked_inside) || doors.some(d => d.locked)),
      listening: doors.some(d => d.listening) || Boolean(state && state.listening_door),
      speaking: doors.some(d => d.speaking) || Boolean(state && state.speaking_door),
      neighborsWithPeople: doors.filter(d => (d.occupants_count || 0) > 0).length,
    };
  }

  function drawDoorIso(g, it, pal, state) {
    const b = boundsOf(it);
    const ds = doorStateSummary(state);
    const leafTop = pal.woodDarkTop;
    const leafFill = pal.dark ? "#564336" : "#b38c67";
    const trimFill = pal.dark ? "#475060" : "#ece8e0";

    if (it.wall === "west") {
      const y0 = Math.max(0.08, b.y0), y1 = Math.min(0.92, b.y1);
      const ym = (y0 + y1) * 0.5;
      // 迎宾小垫
      el("polygon", {
        points: pts([iso(0.01, y0 - 0.01, 0.8), iso(0.11, y0 - 0.01, 0.8), iso(0.11, y1 + 0.01, 0.8), iso(0.01, y1 + 0.01, 0.8)]),
        fill: pal.rugBorder, opacity: 0.45,
      }, g);
      // 门框
      el("polygon", {
        points: pts([iso(0.002, y0 - 0.012, 0), iso(0.002, y1 + 0.012, 0), iso(0.002, y1 + 0.012, 108), iso(0.002, y0 - 0.012, 108)]),
        fill: trimFill, stroke: pal.stroke, "stroke-width": 1, class: "rs-outline",
      }, g);
      // 门扇
      el("polygon", {
        points: pts([iso(0.008, y0, 1), iso(0.008, y1, 1), iso(0.008, y1, 102), iso(0.008, y0, 102)]),
        fill: leafFill, stroke: leafTop, "stroke-width": 1.1,
      }, g);
      // 门板嵌线
      el("polygon", {
        points: pts([iso(0.010, y0 + 0.025, 58), iso(0.010, y1 - 0.025, 58), iso(0.010, y1 - 0.025, 92), iso(0.010, y0 + 0.025, 92)]),
        fill: "none", stroke: pal.strokeSoft, "stroke-width": 1,
      }, g);
      el("polygon", {
        points: pts([iso(0.010, y0 + 0.025, 14), iso(0.010, y1 - 0.025, 14), iso(0.010, y1 - 0.025, 48), iso(0.010, y0 + 0.025, 48)]),
        fill: "none", stroke: pal.strokeSoft, "stroke-width": 1,
      }, g);
      // 黄铜门把手
      const knob = iso(0.014, y1 - 0.032, 48);
      el("circle", { cx: knob[0], cy: knob[1], r: 3.1, fill: pal.gold, stroke: pal.stroke, "stroke-width": 0.6 }, g);
      // 反锁门栓
      if (ds.locked) {
        const lk0 = iso(0.018, y0 + 0.02, 54), lk1 = iso(0.018, y1 - 0.02, 54);
        el("line", { x1: lk0[0], y1: lk0[1], x2: lk1[0], y2: lk1[1], stroke: pal.danger, "stroke-width": 3.4, "stroke-linecap": "round" }, g);
        const dot = iso(0.016, ym, 114);
        el("circle", { cx: dot[0], cy: dot[1], r: 4.2, fill: pal.danger }, g);
      }
      // 隔壁有人提示微点
      if (ds.neighborsWithPeople > 0) {
        for (let i = 0; i < Math.min(3, ds.neighborsWithPeople); i++) {
          const nd = iso(0.016, ym - 0.025 + i * 0.025, 114);
          el("circle", { cx: nd[0], cy: nd[1], r: 2.3, fill: pal.accent, opacity: 0.85 }, g);
        }
      }
      // 偷听 / 对门说话声波
      const waveAnchor = iso(0.032, ym, 64);
      if (ds.listening) {
        for (let k = 0; k < 2; k++) {
          el("path", {
            d: `M ${waveAnchor[0] + 10 + k * 8} ${waveAnchor[1] - 11 - k * 5} Q ${waveAnchor[0] + 19 + k * 10} ${waveAnchor[1]} ${waveAnchor[0] + 10 + k * 8} ${waveAnchor[1] + 11 + k * 5}`,
            fill: "none", stroke: pal.accent, "stroke-width": 2.2, "stroke-linecap": "round", class: "rs-wave",
          }, g);
        }
      }
      if (ds.speaking) {
        for (let k = 0; k < 2; k++) {
          el("path", {
            d: `M ${waveAnchor[0] - 8 - k * 7} ${waveAnchor[1] - 10 - k * 5} Q ${waveAnchor[0] - 16 - k * 9} ${waveAnchor[1]} ${waveAnchor[0] - 8 - k * 7} ${waveAnchor[1] + 10 + k * 5}`,
            fill: "none", stroke: pal.gold, "stroke-width": 2.2, "stroke-linecap": "round", class: "rs-wave",
          }, g);
        }
      }
      const lp = iso(0.02, ym, 114);
      appendHoverLabel(g, lp[0], lp[1] - 4, it.label + (ds.locked ? " · 反锁" : ""), pal);
      return;
    }

    if (it.wall === "north") {
      const x0 = Math.max(0.08, b.x0), x1 = Math.min(0.92, b.x1);
      const xm = (x0 + x1) * 0.5;
      el("polygon", {
        points: pts([iso(x0 - 0.012, 0.002, 0), iso(x1 + 0.012, 0.002, 0), iso(x1 + 0.012, 0.002, 108), iso(x0 - 0.012, 0.002, 108)]),
        fill: trimFill, stroke: pal.stroke, "stroke-width": 1, class: "rs-outline",
      }, g);
      el("polygon", {
        points: pts([iso(x0, 0.008, 1), iso(x1, 0.008, 1), iso(x1, 0.008, 102), iso(x0, 0.008, 102)]),
        fill: leafFill, stroke: leafTop, "stroke-width": 1.1,
      }, g);
      const knob = iso(x1 - 0.03, 0.014, 48);
      el("circle", { cx: knob[0], cy: knob[1], r: 3.1, fill: pal.gold }, g);
      if (ds.locked) {
        const lk0 = iso(x0 + 0.02, 0.018, 54), lk1 = iso(x1 - 0.02, 0.018, 54);
        el("line", { x1: lk0[0], y1: lk0[1], x2: lk1[0], y2: lk1[1], stroke: pal.danger, "stroke-width": 3.4, "stroke-linecap": "round" }, g);
      }
      const lp = iso(xm, 0.02, 114);
      appendHoverLabel(g, lp[0], lp[1] - 4, it.label + (ds.locked ? " · 反锁" : ""), pal);
      return;
    }

    // 南 / 东前沿剖面门（兼容旧 AI 房间底部门）
    const isSouth = it.wall !== "east";
    const x0 = isSouth ? Math.max(0.14, b.x0) : 0.96;
    const x1 = isSouth ? Math.min(0.86, b.x1) : 1.00;
    const y0 = isSouth ? 0.95 : Math.max(0.14, b.y0);
    const y1 = isSouth ? 1.00 : Math.min(0.86, b.y1);
    el("polygon", {
      points: pts([iso(x0, y0 - (isSouth ? 0.07 : 0), 1.0), iso(x1, y0 - (isSouth ? 0.07 : 0), 1.0), iso(x1, y1, 1.0), iso(x0, y1, 1.0)]),
      fill: leafFill, stroke: ds.locked ? pal.danger : pal.gold, "stroke-width": 1.6, class: "rs-outline",
    }, g);
    // 门侧矮柱
    const pA = isSouth ? [x0, 0.99] : [0.99, y0];
    const pB = isSouth ? [x1, 0.99] : [0.99, y1];
    drawIsoBox(g, pA[0] - 0.012, pA[1] - 0.012, pA[0] + 0.012, pA[1] + 0.012, 0, 26, { top: trimFill, left: leafTop, right: leafFill }, pal, { sw: 0.7 });
    drawIsoBox(g, pB[0] - 0.012, pB[1] - 0.012, pB[0] + 0.012, pB[1] + 0.012, 0, 26, { top: trimFill, left: leafTop, right: leafFill }, pal, { sw: 0.7 });
    const lp = iso((x0 + x1) * 0.5, (y0 + y1) * 0.5, 22);
    if (ds.listening || ds.speaking) {
      el("circle", { cx: lp[0], cy: lp[1], r: 10, fill: "none", stroke: ds.listening ? pal.accent : pal.gold, "stroke-width": 1.5, class: "rs-wave" }, g);
    }
    appendHoverLabel(g, lp[0], lp[1] - 4, it.label + (ds.locked ? " · 反锁" : ""), pal);
  }

  function normRot(it) {
    // 旧版等距钢琴用 90 表示西墙，空间协议则用 270；两种存档都以墙为准。
    if (it.kind === "piano" && (it.wall === "west" || (!it.wall && it.rot === 270))) return 90;
    const r = ((Number(it.rot || 0) % 360) + 360) % 360;
    if (r >= 45 && r < 135) return 90;
    if (r >= 135 && r < 225) return 180;
    if (r >= 225 && r < 315) return 270;
    return it.wall === "west" ? 90 : 0;
  }

  // 家具的每个局部部件先转到观察坐标再投影，让靠背、桌腿和深度盒共用边界。
  function furnitureView(q){
    function box(draw){
      return (g,x,y,u,v,...args)=>{
        const [a,b]=RoomView.turn(q,[x,y]),[c,d]=RoomView.turn(q,[u,v]);
        return draw(g,Math.min(a,c),Math.min(b,d),Math.max(a,c),Math.max(b,d),...args);
      };
    }
    return {iso:(x,y,z)=>iso(...RoomView.turn(q,[x,y]),z),
      drawIsoBox:box(drawIsoBox),drawIsoFloorShadow:box(drawIsoFloorShadow)};
  }

  function drawFurnitureIso(g, it, pal, state, idPrefix,
      {iso,drawIsoBox,drawIsoFloorShadow}=furnitureView(0)) {
    const b = boundsOf(it);
    const kind = it.kind || "custom";
    const rot = normRot(it);
    const wood = { top: pal.woodTop, left: pal.woodLeft, right: pal.woodRight };
    const woodD = { top: pal.woodDarkTop, left: pal.woodDarkLeft, right: pal.woodDarkRight };
    const white = { top: pal.whiteTop, left: pal.whiteLeft, right: pal.whiteRight };
    let labelPt = iso(b.cx, b.cy, 62);

    // 柜门、抽屉和书脊只画在朝向镜头的面，背面保留完整箱体。
    const q=state.quarter||0;
    const [faceX,faceY]=RoomView.turn(q,rot===90?[1,0]:[0,1],true);
    if(["wardrobe","cabinet","bookshelf"].includes(kind)&&faceX+faceY<0){
      const h={wardrobe:96,cabinet:48,bookshelf:94}[kind];
      drawIsoFloorShadow(g,b.x0,b.y0,b.x1,b.y1,.015,pal);
      drawIsoBox(g,b.x0,b.y0,b.x1,b.y1,0,h,kind==="bookshelf"?woodD:wood,pal,{outline:true});
      if(kind!=="bookshelf")drawIsoBox(g,b.x0-.006,b.y0-.006,b.x1+.006,b.y1+.006,h-1,h+4,woodD,pal);
      labelPt=iso(b.cx,b.cy,h+10);
    } else if (it.blocks && it.blocks.length) {
      if (it.space.material === "glass") g.setAttribute("opacity","0.5");
      const angle = ({north:0, south:180, east:90, west:270})[it.wall] ?? rot;
      for (let [u,v,a,c,low,high] of it.blocks) {
        if (angle === 90) [u,v,a,c] = [1-c,1-a,u,v];
        if (angle === 180) [u,v,a,c] = [1-v,1-u,1-c,1-a];
        if (angle === 270) [u,v,a,c] = [a,c,1-v,1-u];
        drawIsoBox(g,b.x0+it.w*u,b.y0+it.h*a,b.x0+it.w*v,b.y0+it.h*c,low*ISO.pixelsPerMetre,high*ISO.pixelsPerMetre,
          {top:it.tint,left:mix(it.tint,"#000000",.22),right:mix(it.tint,"#000000",.34)},pal,{outline:true});
      }
      labelPt = iso(b.cx,b.cy,it.space.height*ISO.pixelsPerMetre+12);
    } else if (kind === "wardrobe") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.015, pal);
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 0, 96, wood, pal, { outline: true });
      drawIsoBox(g, b.x0 - 0.008, b.y0 - 0.006, b.x1 + 0.008, b.y1 + 0.008, 94, 101, woodD, pal, { sw: 0.8 });
      if (rot === 90) {
        const ym = (b.y0 + b.y1) * 0.5;
        const t = iso(b.x1, ym, 90), bt = iso(b.x1, ym, 6);
        el("line", { x1: t[0], y1: t[1], x2: bt[0], y2: bt[1], stroke: pal.woodDarkRight, "stroke-width": 1.3 }, g);
        const h1 = iso(b.x1 + 0.004, ym - 0.018, 48), h2 = iso(b.x1 + 0.004, ym + 0.018, 48);
        el("line", { x1: h1[0], y1: h1[1] - 4, x2: h1[0], y2: h1[1] + 5, stroke: pal.gold, "stroke-width": 2.2, "stroke-linecap": "round" }, g);
        el("line", { x1: h2[0], y1: h2[1] - 4, x2: h2[0], y2: h2[1] + 5, stroke: pal.gold, "stroke-width": 2.2, "stroke-linecap": "round" }, g);
      } else {
        const xm = (b.x0 + b.x1) * 0.5;
        const t = iso(xm, b.y1, 90), bt = iso(xm, b.y1, 6);
        el("line", { x1: t[0], y1: t[1], x2: bt[0], y2: bt[1], stroke: pal.woodDarkRight, "stroke-width": 1.3 }, g);
        const h1 = iso(xm - 0.018, b.y1 + 0.004, 48), h2 = iso(xm + 0.018, b.y1 + 0.004, 48);
        el("line", { x1: h1[0], y1: h1[1] - 4, x2: h1[0], y2: h1[1] + 5, stroke: pal.gold, "stroke-width": 2.2, "stroke-linecap": "round" }, g);
        el("line", { x1: h2[0], y1: h2[1] - 4, x2: h2[0], y2: h2[1] + 5, stroke: pal.gold, "stroke-width": 2.2, "stroke-linecap": "round" }, g);
      }
      labelPt = iso(b.cx, b.cy, 108);
    } else if (kind === "cabinet") {
      // 精致三层矮斗柜（与书桌/床协调，不再笨重如保险柜）
      const cabH = 48;
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.014, pal);
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 0, cabH, wood, pal, { outline: true });
      drawIsoBox(g, b.x0 - 0.006, b.y0 - 0.006, b.x1 + 0.006, b.y1 + 0.006, cabH - 1, cabH + 4, woodD, pal, { sw: 0.75 });
      const layers = (state && state.cabinet && state.cabinet.layers) || {};
      const keys = ["bottom", "middle", "top"];
      for (let i = 0; i < 3; i++) {
        const z = 16 + i * 14;
        if (rot === 90) {
          const a = iso(b.x1 + 0.002, b.y0 + 0.012, z), c = iso(b.x1 + 0.002, b.y1 - 0.012, z);
          el("line", { x1: a[0], y1: a[1], x2: c[0], y2: c[1], stroke: pal.woodDarkRight, "stroke-width": 1.0 }, g);
          const handle = iso(b.x1 + 0.004, b.cy, z - 6);
          el("circle", { cx: handle[0], cy: handle[1], r: 2.0, fill: pal.gold }, g);
          if (Array.isArray(layers[keys[i]]) && layers[keys[i]].length > 0) {
            const pip = iso(b.x1 + 0.005, b.y1 - 0.022, z - 6);
            el("circle", { cx: pip[0], cy: pip[1], r: 2.4, fill: pal.accent }, g);
          }
        } else {
          const a = iso(b.x0 + 0.012, b.y1 + 0.002, z), c = iso(b.x1 - 0.012, b.y1 + 0.002, z);
          el("line", { x1: a[0], y1: a[1], x2: c[0], y2: c[1], stroke: pal.woodDarkRight, "stroke-width": 1.0 }, g);
          const handle = iso(b.cx, b.y1 + 0.004, z - 6);
          el("circle", { cx: handle[0], cy: handle[1], r: 2.0, fill: pal.gold }, g);
          if (Array.isArray(layers[keys[i]]) && layers[keys[i]].length > 0) {
            const pip = iso(b.x1 - 0.022, b.y1 + 0.005, z - 6);
            el("circle", { cx: pip[0], cy: pip[1], r: 2.4, fill: pal.accent }, g);
          }
        }
      }
      labelPt = iso(b.cx, b.cy, cabH + 10);
    } else if (kind === "bookshelf") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.015, pal);
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 0, 94, woodD, pal, { outline: true });
      const bookColors = pal.dark
        ? ["#7a8eb5", "#9c7ca8", "#b38e6d", "#6e9990", "#8e7b70", "#a6757f"]
        : ["#647aa6", "#9f7ea8", "#c29268", "#6d9d92", "#b36b6b", "#8a9a6d"];
      if (rot === 90) {
        // 靠西墙：开口朝东 (+x)，书脊面向房间中央
        el("polygon", {
          points: pts([iso(b.x1 + 0.002, b.y0 + 0.014, 8), iso(b.x1 + 0.002, b.y1 - 0.014, 8), iso(b.x1 + 0.002, b.y1 - 0.014, 86), iso(b.x1 + 0.002, b.y0 + 0.014, 86)]),
          fill: pal.dark ? "#1b2029" : "#4a3c32",
        }, g);
        for (let s = 0; s < 3; s++) {
          const z = 12 + s * 25;
          const sa = iso(b.x1 + 0.004, b.y0 + 0.012, z), sb = iso(b.x1 + 0.004, b.y1 - 0.012, z);
          el("line", { x1: sa[0], y1: sa[1], x2: sb[0], y2: sb[1], stroke: pal.woodTop, "stroke-width": 2.3 }, g);
          let by = b.y0 + 0.018, idx = s * 5 + 2;
          while (by + 0.022 < b.y1 - 0.014) {
            const bw = 0.015 + ((idx * 7) % 3) * 0.005;
            const bh = 15 + ((idx * 11) % 4) * 2;
            el("polygon", {
              points: pts([iso(b.x1 + 0.005, by, z + 1), iso(b.x1 + 0.005, by + bw, z + 1), iso(b.x1 + 0.005, by + bw, z + bh), iso(b.x1 + 0.005, by, z + bh)]),
              fill: bookColors[idx % bookColors.length], stroke: "rgba(0,0,0,0.18)", "stroke-width": 0.45,
            }, g);
            by += bw + 0.004;
            idx++;
          }
        }
      } else {
        // 靠北墙：开口朝南 (+y)
        el("polygon", {
          points: pts([iso(b.x0 + 0.014, b.y1 + 0.002, 8), iso(b.x1 - 0.014, b.y1 + 0.002, 8), iso(b.x1 - 0.014, b.y1 + 0.002, 86), iso(b.x0 + 0.014, b.y1 + 0.002, 86)]),
          fill: pal.dark ? "#1b2029" : "#4a3c32",
        }, g);
        for (let s = 0; s < 3; s++) {
          const z = 12 + s * 25;
          const sa = iso(b.x0 + 0.012, b.y1 + 0.004, z), sb = iso(b.x1 - 0.012, b.y1 + 0.004, z);
          el("line", { x1: sa[0], y1: sa[1], x2: sb[0], y2: sb[1], stroke: pal.woodTop, "stroke-width": 2.3 }, g);
          let bx = b.x0 + 0.018, idx = s * 5;
          while (bx + 0.022 < b.x1 - 0.014) {
            const bw = 0.016 + ((idx * 7) % 3) * 0.005;
            const bh = 15 + ((idx * 11) % 4) * 2;
            el("polygon", {
              points: pts([iso(bx, b.y1 + 0.005, z + 1), iso(bx + bw, b.y1 + 0.005, z + 1), iso(bx + bw, b.y1 + 0.005, z + bh), iso(bx, b.y1 + 0.005, z + bh)]),
              fill: bookColors[idx % bookColors.length], stroke: "rgba(0,0,0,0.18)", "stroke-width": 0.45,
            }, g);
            bx += bw + 0.004;
            idx++;
          }
        }
      }
      labelPt = iso(b.cx, b.cy, 102);
    } else if (kind === "desk") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.015, pal);
      // 细木桌腿
      const legPos = [[b.x0 + 0.015, b.y0 + 0.015], [b.x1 - 0.015, b.y0 + 0.015], [b.x0 + 0.015, b.y1 - 0.015], [b.x1 - 0.015, b.y1 - 0.015]];
      for (const [lx, ly] of legPos) {
        drawIsoBox(g, lx - 0.009, ly - 0.009, lx + 0.009, ly + 0.009, 0, 35, woodD, pal, { sw: 0.6 });
      }
      // 桌面
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 34, 41, wood, pal, { outline: true });
      // 打开的本子
      el("polygon", {
        points: pts([iso(b.cx - 0.045, b.cy - 0.025, 42), iso(b.cx + 0.035, b.cy - 0.025, 42), iso(b.cx + 0.035, b.cy + 0.032, 42), iso(b.cx - 0.045, b.cy + 0.032, 42)]),
        fill: "#f7f3ea", stroke: pal.strokeSoft, "stroke-width": 0.7,
      }, g);
      // 小台灯（夜晚点击可切换 关灯 / 台灯 / 大灯）
      const lp = iso(b.x0 + 0.048, b.y0 + 0.036, 42);
      const lampG = el("g", { class: "rs-lamp-hit", style: "cursor:pointer" }, g);
      if (pal.isLightNight) {
        el("ellipse", { cx: lp[0] + 6, cy: lp[1] + 6, rx: 64, ry: 38, fill: `url(#${idPrefix}-lamp)`, class: "rs-lamp-glow", style: "pointer-events:none" }, lampG);
      }
      el("line", { x1: lp[0], y1: lp[1], x2: lp[0], y2: lp[1] - 18, stroke: pal.gold, "stroke-width": 2.2, "stroke-linecap": "round" }, lampG);
      el("polygon", {
        points: pts([[lp[0] - 8, lp[1] - 18], [lp[0] + 8, lp[1] - 18], [lp[0] + 5, lp[1] - 28], [lp[0] - 5, lp[1] - 28]]),
        fill: pal.isLightNight ? "#ffd98c" : pal.whiteTop, stroke: pal.isLightNight ? pal.gold : pal.stroke, "stroke-width": pal.isLightNight ? 1.2 : 0.8,
      }, lampG);
      el("circle", { cx: lp[0], cy: lp[1] - 16, r: 16, fill: "transparent" }, lampG);
      lampG.dataset.rsLamp = "1";
      // 书桌有未收起的纸条/来信时，浮出信封角标！
      const deskItems = (state && Array.isArray(state.desk_items)) ? state.desk_items : [];
      if (deskItems.length > 0) {
        const ep = iso(b.x1 - 0.04, b.y1 - 0.03, 56);
        const env = el("g", { class: "rs-float" }, g);
        el("rect", { x: ep[0] - 11, y: ep[1] - 8, width: 22, height: 14, rx: 2.5, fill: "#faf3e3", stroke: pal.gold, "stroke-width": 1.2 }, env);
        el("path", { d: `M ${ep[0] - 10} ${ep[1] - 7} L ${ep[0]} ${ep[1]} L ${ep[0] + 10} ${ep[1] - 7}`, fill: "none", stroke: pal.danger, "stroke-width": 1.1 }, env);
      }
      labelPt = iso(b.cx, b.cy, 62);
    } else if (kind === "bed") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.018, pal);
      // 床架底座
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 0, 18, woodD, pal, { outline: true });
      // 床头板
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y0 + 0.028, 16, 48, wood, pal, { sw: 0.8 });
      // 床垫
      drawIsoBox(g, b.x0 + 0.01, b.y0 + 0.026, b.x1 - 0.01, b.y1 - 0.01, 16, 28, white, pal, { sw: 0.7 });
      // 被褥（占后三分之二）
      drawIsoBox(g, b.x0 + 0.008, b.y0 + 0.115, b.x1 - 0.008, b.y1 - 0.006, 22, 31, {
        top: pal.fabricTop, left: pal.fabricLeft, right: pal.fabricRight,
      }, pal, { sw: 0.7 });
      // 两个枕头
      const pm = (b.x0 + b.x1) * 0.5;
      drawIsoBox(g, b.x0 + 0.024, b.y0 + 0.038, pm - 0.008, b.y0 + 0.105, 28, 35, white, pal, { sw: 0.65 });
      drawIsoBox(g, pm + 0.008, b.y0 + 0.038, b.x1 - 0.024, b.y0 + 0.105, 28, 35, white, pal, { sw: 0.65 });
      labelPt = iso(b.cx, b.cy, 46);
    } else if (kind === "sofa") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.016, pal);
      const fabric = state.layout.colors?.sofa || pal.fabricTop;
      const fab = {top:fabric, left:mix(fabric,"#000000",.22), right:mix(fabric,"#000000",.34)};
      // 坐垫
      drawIsoBox(g, b.x0, b.y0 + 0.03, b.x1, b.y1, 0, 20, fab, pal, { outline: true });
      // 靠背
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y0 + 0.048, 0, 42, fab, pal, { sw: 0.85 });
      // 扶手
      drawIsoBox(g, b.x0, b.y0, b.x0 + 0.034, b.y1, 0, 30, fab, pal, { sw: 0.8 });
      drawIsoBox(g, b.x1 - 0.034, b.y0, b.x1, b.y1, 0, 30, fab, pal, { sw: 0.8 });
      // 抱枕
      drawIsoBox(g, b.x0 + 0.044, b.y0 + 0.052, b.x0 + 0.095, b.y0 + 0.085, 20, 33, white, pal, { sw: 0.65 });
      labelPt = iso(b.cx, b.cy, 50);
    } else if (kind === "chair") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.011, pal);
      const leg = [[b.x0 + 0.012, b.y0 + 0.012], [b.x1 - 0.012, b.y0 + 0.012], [b.x0 + 0.012, b.y1 - 0.012], [b.x1 - 0.012, b.y1 - 0.012]];
      for (const [lx, ly] of leg) {
        drawIsoBox(g, lx - 0.008, ly - 0.008, lx + 0.008, ly + 0.008, 0, 19, woodD, pal, { sw: 0.55 });
      }
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 18, 22, wood, pal, { outline: true });
      if (rot === 180) {
        // 面向北墙书桌：靠背在南侧 (y = b.y1)
        drawIsoBox(g, b.x0, b.y1 - 0.016, b.x1, b.y1, 22, 41, wood, pal, { sw: 0.7 });
      } else if (rot === 90) {
        drawIsoBox(g, b.x1 - 0.016, b.y0, b.x1, b.y1, 22, 41, wood, pal, { sw: 0.7 });
      } else if (rot === 270) {
        drawIsoBox(g, b.x0, b.y0, b.x0 + 0.016, b.y1, 22, 41, wood, pal, { sw: 0.7 });
      } else {
        drawIsoBox(g, b.x0, b.y0, b.x1, b.y0 + 0.016, 22, 41, wood, pal, { sw: 0.7 });
      }
      labelPt = iso(b.cx, b.cy, 48);
    } else if (kind === "table") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.014, pal);
      const leg = [[b.x0 + 0.014, b.y0 + 0.014], [b.x1 - 0.014, b.y0 + 0.014], [b.x0 + 0.014, b.y1 - 0.014], [b.x1 - 0.014, b.y1 - 0.014]];
      for (const [lx, ly] of leg) {
        drawIsoBox(g, lx - 0.007, ly - 0.007, lx + 0.007, ly + 0.007, 0, 18, woodD, pal, { sw: 0.55 });
      }
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 17, 22, wood, pal, { outline: true });
      // 茶壶与小茶杯
      const tp = iso(b.cx - 0.02, b.cy, 24);
      el("circle", { cx: tp[0], cy: tp[1] - 3, r: 4.5, fill: pal.whiteTop, stroke: pal.stroke, "stroke-width": 0.7 }, g);
      el("circle", { cx: tp[0] + 10, cy: tp[1] + 2, r: 2.3, fill: pal.gold, stroke: pal.stroke, "stroke-width": 0.5 }, g);
      labelPt = iso(b.cx, b.cy, 38);
    } else if (kind === "piano") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.016, pal);
      const pno = { top: pal.pianoTop, left: pal.pianoLeft, right: pal.pianoRight };
      if (rot === 90) {
        // 琴背严丝合缝贴西墙，琴键朝东 (+x) 面向房间中央！
        const splitX = b.x0 + Math.min(0.068, (b.x1 - b.x0) * 0.60);
        drawIsoBox(g, b.x0, b.y0, splitX, b.y1, 0, 64, pno, pal, { outline: true });
        drawIsoBox(g, splitX - 0.008, b.y0 + 0.005, b.x1, b.y1 - 0.005, 24, 33, pno, pal, { sw: 0.85 });
        el("polygon", {
          points: pts([iso(splitX + 0.002, b.y0 + 0.014, 34), iso(b.x1 - 0.008, b.y0 + 0.014, 34), iso(b.x1 - 0.008, b.y1 - 0.014, 34), iso(splitX + 0.002, b.y1 - 0.014, 34)]),
          fill: "#f5f4ef", stroke: pal.stroke, "stroke-width": 0.55,
        }, g);
        const nKeys = 9;
        for (let k = 1; k < nKeys; k++) {
          if (k === 3 || k === 7) continue;
          const ky = b.y0 + 0.014 + ((b.y1 - b.y0 - 0.028) * k) / nKeys;
          const p1 = iso(splitX + 0.003, ky, 34.6), p2 = iso(splitX + 0.028, ky, 34.6);
          el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: "#1f2430", "stroke-width": 2.3 }, g);
        }
        // 乐谱页朝室内
        el("polygon", {
          points: pts([iso(splitX + 0.005, b.cy - 0.04, 44), iso(splitX + 0.005, b.cy + 0.04, 44), iso(splitX - 0.003, b.cy + 0.04, 60), iso(splitX - 0.003, b.cy - 0.04, 60)]),
          fill: "#fbf7ec", stroke: pal.strokeSoft, "stroke-width": 0.65,
        }, g);
      } else {
        drawIsoBox(g, b.x0, b.y0, b.x1, b.y0 + 0.072, 0, 64, pno, pal, { outline: true });
        drawIsoBox(g, b.x0 + 0.005, b.y0 + 0.062, b.x1 - 0.005, b.y1, 24, 33, pno, pal, { sw: 0.85 });
        el("polygon", {
          points: pts([iso(b.x0 + 0.015, b.y0 + 0.074, 34), iso(b.x1 - 0.015, b.y0 + 0.074, 34), iso(b.x1 - 0.015, b.y1 - 0.010, 34), iso(b.x0 + 0.015, b.y1 - 0.010, 34)]),
          fill: "#f5f4ef", stroke: pal.stroke, "stroke-width": 0.55,
        }, g);
        const nKeys = 8;
        for (let k = 1; k < nKeys; k++) {
          if (k === 3 || k === 7) continue;
          const kx = b.x0 + 0.015 + ((b.x1 - b.x0 - 0.03) * k) / nKeys;
          const p1 = iso(kx, b.y0 + 0.075, 34.6), p2 = iso(kx, b.y0 + 0.104, 34.6);
          el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: "#1f2430", "stroke-width": 2.3 }, g);
        }
        el("polygon", {
          points: pts([iso(b.cx - 0.04, b.y0 + 0.075, 44), iso(b.cx + 0.04, b.y0 + 0.075, 44), iso(b.cx + 0.04, b.y0 + 0.065, 60), iso(b.cx - 0.04, b.y0 + 0.065, 60)]),
          fill: "#fbf7ec", stroke: pal.strokeSoft, "stroke-width": 0.65,
        }, g);
      }
      labelPt = iso(b.cx, b.cy, 72);
    } else if (kind === "board") {
      if (it.wall === "west") {
        const y0 = Math.max(0.10, b.y0), y1 = Math.min(0.88, b.y1);
        el("polygon", {
          points: pts([iso(0.008, y0, 78), iso(0.008, y1, 78), iso(0.008, y1, 120), iso(0.008, y0, 120)]),
          fill: pal.dark ? "#544638" : "#c7aa82", stroke: pal.woodDarkTop, "stroke-width": 2.4, class: "rs-outline",
        }, g);
        const notes = [[y0 + 0.025, 92, "#faf2dc"], [y0 + 0.078, 86, "#e6eef8"], [y0 + 0.056, 102, "#f7e3d4"]];
        for (const [ny, nz, nc] of notes) {
          if (ny + 0.032 < y1) {
            el("polygon", {
              points: pts([iso(0.012, ny, nz), iso(0.012, ny + 0.032, nz), iso(0.012, ny + 0.032, nz + 12), iso(0.012, ny, nz + 12)]),
              fill: nc,
            }, g);
          }
        }
        labelPt = iso(0.02, b.cy, 126);
      } else {
        const x0 = Math.max(0.08, b.x0), x1 = Math.min(0.92, b.x1);
        el("polygon", {
          points: pts([iso(x0, 0.008, 66), iso(x1, 0.008, 66), iso(x1, 0.008, 108), iso(x0, 0.008, 108)]),
          fill: pal.dark ? "#544638" : "#c7aa82", stroke: pal.woodDarkTop, "stroke-width": 2.4, class: "rs-outline",
        }, g);
        const n1 = x0 + (x1 - x0) * 0.16, n2 = x0 + (x1 - x0) * 0.54;
        el("polygon", { points: pts([iso(n1, 0.012, 78), iso(n1 + 0.03, 0.012, 78), iso(n1 + 0.03, 0.012, 92), iso(n1, 0.012, 92)]), fill: "#faf2dc" }, g);
        el("polygon", { points: pts([iso(n2, 0.012, 86), iso(n2 + 0.028, 0.012, 86), iso(n2 + 0.028, 0.012, 100), iso(n2, 0.012, 100)]), fill: "#e6eef8" }, g);
        labelPt = iso(b.cx, 0.02, 114);
      }
    } else if (kind === "wall") {
      // 极度克制的隐形可点击墙边热区（平时融入房间不打扰，悬停/验收时轻描提示）
      el("polygon", {
        points: pts([iso(b.x0, b.y0, 0.8), iso(b.x1, b.y0, 0.8), iso(b.x1, b.y1, 0.8), iso(b.x0, b.y1, 0.8)]),
        fill: pal.accent, opacity: 0.001, stroke: "transparent", "stroke-width": 1.2, class: "rs-outline rs-wall-zone",
      }, g);
      labelPt = iso(b.cx, b.cy, 28);
    } else {
      // 通用精致底座（兼容 AI 新建的望远镜/花架/工作台等任意设施）
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.012, pal);
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 0, 26, {
        top: pal.fabricTop, left: pal.fabricLeft, right: pal.fabricRight,
      }, pal, { outline: true });
      const gp = iso(b.cx, b.cy, 36);
      el("polygon", {
        points: pts([[gp[0], gp[1] - 7], [gp[0] + 7, gp[1]], [gp[0], gp[1] + 7], [gp[0] - 7, gp[1]]]),
        fill: pal.accent, opacity: 0.85,
      }, g);
      g.classList.add("always-label");
      labelPt = iso(b.cx, b.cy, 60);
    }

    appendHoverLabel(g, labelPt[0], labelPt[1], it.label, pal);
  }

  /* ── 平面蓝图 A1（与 A2 共享同一份 layout JSON） ── */
  const PLAN = { x: 108, y: 62, w: 564, h: 432 };
  function pl(x, y) {
    return [PLAN.x + x * PLAN.w, PLAN.y + y * PLAN.h];
  }

  function drawPlanScene(svg, state, pal, light, callbacks, idPrefix) {
    svg.setAttribute("viewBox", "78 36 624 484");
    const items = (state.layout && Array.isArray(state.layout.items)) ? state.layout.items : [];
    const shell = el("g", { class: "rs-shell" }, svg);
    // 淡淡图纸背格
    el("rect", {
      x: PLAN.x - 14, y: PLAN.y - 14, width: PLAN.w + 28, height: PLAN.h + 28, rx: 10,
      fill: pal.wallTop, stroke: pal.stroke, "stroke-width": 1.6,
    }, shell);
    el("rect", {
      x: PLAN.x, y: PLAN.y, width: PLAN.w, height: PLAN.h,
      fill: pal.floorBase, stroke: pal.stroke, "stroke-width": 2,
    }, shell);
    for (let i = 1; i < 8; i++) {
      const gx = PLAN.x + (PLAN.w * i) / 8;
      el("line", { x1: gx, y1: PLAN.y, x2: gx, y2: PLAN.y + PLAN.h, stroke: pal.floorLine, "stroke-width": 1 }, shell);
    }
    for (let i = 1; i < 6; i++) {
      const gy = PLAN.y + (PLAN.h * i) / 6;
      el("line", { x1: PLAN.x, y1: gy, x2: PLAN.x + PLAN.w, y2: gy, stroke: pal.floorLine, "stroke-width": 1 }, shell);
    }
    // 中心地毯（对齐等距屋的中央活动区）
    const pStyle = (state && state.layout && state.layout.style) || "room";
    const prx0 = pStyle === "lounge" ? 0.24 : 0.23;
    const pry0 = pStyle === "lounge" ? 0.45 : 0.39;
    const prx1 = pStyle === "lounge" ? 0.72 : 0.67;
    const pry1 = pStyle === "lounge" ? 0.81 : 0.77;
    el("rect", {
      x: PLAN.x + PLAN.w * prx0, y: PLAN.y + PLAN.h * pry0,
      width: PLAN.w * (prx1 - prx0), height: PLAN.h * (pry1 - pry0), rx: 4,
      fill: pal.rugFill, stroke: pal.rugBorder, "stroke-width": 1.1, "stroke-dasharray": "5 4",
    }, shell);

    const ds = doorStateSummary(state);
    const deskItems = (state && Array.isArray(state.desk_items)) ? state.desk_items : [];
    const cabLayers = (state && state.cabinet && state.cabinet.layers) || {};
    const itemLayer = el("g", {}, svg);

    for (const it of items) {
      const b = boundsOf(it);
      const px = PLAN.x + b.x0 * PLAN.w;
      const py = PLAN.y + b.y0 * PLAN.h;
      const pw = Math.max(22, (b.x1 - b.x0) * PLAN.w);
      const ph = Math.max(16, (b.y1 - b.y0) * PLAN.h);
      const cx = px + pw * 0.5, cy = py + ph * 0.5;
      const g = el("g", { class: "rs-item", tabindex: "0", "data-token": it.token }, itemLayer);

      if (it.kind === "window") {
        const horiz = it.wall === "north" || it.wall === "south" || pw >= ph;
        el("rect", {
          x: horiz ? px : (it.wall === "east" ? PLAN.x + PLAN.w - 5 : PLAN.x - 9),
          y: horiz ? (it.wall === "south" ? PLAN.y + PLAN.h - 5 : PLAN.y - 9) : py,
          width: horiz ? pw : 14, height: horiz ? 14 : ph, rx: 3,
          fill: `url(#${idPrefix}-sky)`, stroke: pal.accent, "stroke-width": 1.4, class: "rs-outline",
        }, g);
        if (it.wall === "north") {
          el("polygon", {
            points: pts([[px, PLAN.y + 4], [px + pw, PLAN.y + 4], [px + pw + 26, PLAN.y + 150], [px - 26, PLAN.y + 150]]),
            fill: `url(#${idPrefix}-beam)`, style: "pointer-events:none",
          }, g);
        }
        appendHoverLabel(g, horiz ? cx : (it.wall === "east" ? PLAN.x + PLAN.w - 28 : PLAN.x + 28), horiz ? (it.wall === "south" ? PLAN.y + PLAN.h - 14 : PLAN.y - 4) : cy + 4, it.label, pal);
      } else if (it.kind === "door") {
        const rx = it.wall === "west" ? PLAN.x - 6 : (it.wall === "east" ? PLAN.x + PLAN.w - 8 : px);
        const ry = it.wall === "north" ? PLAN.y - 6 : (it.wall === "south" ? PLAN.y + PLAN.h - 8 : py);
        const rw = (it.wall === "west" || it.wall === "east") ? 14 : pw;
        const rh = (it.wall === "west" || it.wall === "east") ? ph : 14;
        el("rect", {
          x: rx, y: ry, width: rw, height: rh, rx: 2,
          fill: pal.woodTop, stroke: ds.locked ? pal.danger : pal.gold, "stroke-width": 2, class: "rs-outline",
        }, g);
        // 建筑门扇开启弧线
        const swingR = Math.min(54, Math.max(pw, ph) * 0.65);
        if (it.wall === "west") {
          el("path", {
            d: `M ${PLAN.x + 8} ${py} A ${swingR} ${swingR} 0 0 1 ${PLAN.x + 8 + swingR} ${py + swingR}`,
            fill: "none", stroke: pal.gold, "stroke-width": 1.2, "stroke-dasharray": "4 3", opacity: 0.72,
          }, g);
        } else {
          el("path", {
            d: `M ${px} ${PLAN.y + PLAN.h - 8} A ${swingR} ${swingR} 0 0 1 ${px + swingR} ${PLAN.y + PLAN.h - 8 - swingR}`,
            fill: "none", stroke: pal.gold, "stroke-width": 1.2, "stroke-dasharray": "4 3", opacity: 0.72,
          }, g);
        }
        if (ds.listening || ds.speaking) {
          el("circle", { cx: rx + rw * 0.5, cy: ry + rh * 0.5, r: 16, fill: "none", stroke: ds.listening ? pal.accent : pal.gold, "stroke-width": 1.6, class: "rs-wave" }, g);
        }
        appendHoverLabel(g, rx + rw * 0.5, ry - 4, it.label + (ds.locked ? " · 反锁" : ""), pal);
      } else {
        const fillMap = {
          piano: pal.pianoTop, bed: pal.fabricTop, sofa: pal.fabricTop,
          wall: "transparent", desk: pal.woodTop, wardrobe: woodOr(pal),
          cabinet: woodOr(pal), bookshelf: pal.woodDarkTop,
        };
        const isWallZone = it.kind === "wall";
        const isThinBoard = it.kind === "board" && (it.wall === "west" || it.wall === "east");
        const isNorthBoard = it.kind === "board" && it.wall === "north";
        const rot = normRot(it);
        el("rect", {
          x: px, y: isNorthBoard ? PLAN.y - 6 : py, width: pw, height: isNorthBoard ? 10 : ph, rx: it.kind === "table" ? 10 : 5,
          fill: isWallZone ? "rgba(120,150,210,0.06)" : (fillMap[it.kind] || pal.woodTop),
          stroke: isWallZone ? "rgba(120,150,210,0.38)" : pal.stroke,
          "stroke-width": 1.2,
          "stroke-dasharray": isWallZone ? "3 3" : null,
          class: "rs-outline",
        }, g);
        // 建筑平面细节纹理（同步支持 rot=90/180 朝向）
        if (it.kind === "bed") {
          el("rect", { x: px + 6, y: py + 6, width: pw - 12, height: Math.min(28, ph * 0.24), rx: 3, fill: pal.whiteTop, stroke: pal.strokeSoft, "stroke-width": 0.9 }, g);
          el("rect", { x: px + 10, y: py + 10, width: (pw - 26) * 0.5, height: 18, rx: 3, fill: "#ffffff", opacity: 0.72 }, g);
          el("rect", { x: px + 16 + (pw - 26) * 0.5, y: py + 10, width: (pw - 26) * 0.5, height: 18, rx: 3, fill: "#ffffff", opacity: 0.72 }, g);
          el("line", { x1: px + 3, y1: py + ph * 0.34, x2: px + pw - 3, y2: py + ph * 0.34, stroke: pal.strokeSoft, "stroke-width": 1.2 }, g);
        } else if (it.kind === "sofa") {
          el("rect", { x: px + 4, y: py + 4, width: pw - 8, height: 14, rx: 3, fill: pal.fabricLeft, stroke: pal.strokeSoft, "stroke-width": 0.7 }, g);
          el("line", { x1: cx, y1: py + 20, x2: cx, y2: py + ph - 4, stroke: pal.strokeSoft, "stroke-width": 1 }, g);
          el("rect", { x: px + 8, y: py + 14, width: 18, height: 12, rx: 3, fill: pal.whiteTop, opacity: 0.8 }, g);
        } else if (it.kind === "wardrobe") {
          el("line", { x1: cx, y1: py + 4, x2: cx, y2: py + ph - 4, stroke: pal.woodDarkRight, "stroke-width": 1.2 }, g);
          el("circle", { cx: cx - 5, cy: py + ph - 9, r: 2.2, fill: pal.gold }, g);
          el("circle", { cx: cx + 5, cy: py + ph - 9, r: 2.2, fill: pal.gold }, g);
        } else if (it.kind === "bookshelf") {
          const bcols = ["#7a8eb5", "#9f7ea8", "#c29268", "#6d9d92", "#b36b6b", "#8a9a6d"];
          if (rot === 90) {
            const nBooks = Math.max(4, Math.floor((ph - 14) / 13));
            for (let bi = 0; bi < nBooks; bi++) {
              el("rect", { x: px + 7, y: py + 8 + bi * 12, width: pw - 14, height: 8.5, rx: 1.5, fill: bcols[bi % bcols.length], opacity: 0.86 }, g);
            }
          } else {
            const nBooks = Math.max(4, Math.floor((pw - 14) / 14));
            for (let bi = 0; bi < nBooks; bi++) {
              el("rect", { x: px + 8 + bi * 13, y: py + 7, width: 9, height: ph - 14, rx: 1.5, fill: bcols[bi % bcols.length], opacity: 0.86 }, g);
            }
          }
        } else if (it.kind === "desk") {
          el("rect", { x: cx - 18, y: cy - 10, width: 32, height: 22, rx: 2, fill: "#faf5ea", stroke: pal.strokeSoft, "stroke-width": 0.7 }, g);
          const pLamp = el("g", { class: "rs-lamp-hit", style: "cursor:pointer" }, g);
          pLamp.dataset.rsLamp = "1";
          if (pal.isLightNight) {
            el("circle", { cx: px + 14, cy: py + 14, r: 24, fill: `url(#${idPrefix}-lamp)`, class: "rs-lamp-glow", style: "pointer-events:none" }, pLamp);
          }
          el("circle", { cx: px + 14, cy: py + 14, r: 5.5, fill: pal.isLightNight ? "#ffd98c" : pal.whiteTop, stroke: pal.gold, "stroke-width": 1.1 }, pLamp);
          el("circle", { cx: px + 14, cy: py + 14, r: 12, fill: "transparent" }, pLamp);
          if (deskItems.length > 0) {
            el("rect", { x: px + pw - 20, y: py + 8, width: 14, height: 10, rx: 1.5, fill: "#faf3e3", stroke: pal.gold, "stroke-width": 1.1 }, g);
          }
        } else if (it.kind === "piano") {
          if (rot === 90) {
            el("rect", { x: px + pw - 14, y: py + 8, width: 9, height: ph - 16, rx: 1.5, fill: "#f5f4ef" }, g);
            for (let k = 1; k < 8; k++) {
              if (k === 3 || k === 7) continue;
              const ky = py + 8 + ((ph - 16) * k) / 8;
              el("line", { x1: px + pw - 14, y1: ky, x2: px + pw - 8, y2: ky, stroke: "#1f2430", "stroke-width": 2.3 }, g);
            }
          } else {
            el("rect", { x: px + 8, y: py + ph - 14, width: pw - 16, height: 9, rx: 1.5, fill: "#f5f4ef" }, g);
            for (let k = 1; k < 8; k++) {
              if (k === 3 || k === 7) continue;
              const kx = px + 8 + ((pw - 16) * k) / 8;
              el("line", { x1: kx, y1: py + ph - 14, x2: kx, y2: py + ph - 8, stroke: "#1f2430", "stroke-width": 2.3 }, g);
            }
          }
        } else if (it.kind === "cabinet") {
          el("line", { x1: px + 6, y1: py + ph * 0.5, x2: px + pw - 6, y2: py + ph * 0.5, stroke: pal.woodDarkRight, "stroke-width": 0.9 }, g);
          ["top", "middle", "bottom"].forEach((k, idx) => {
            if (Array.isArray(cabLayers[k]) && cabLayers[k].length > 0) {
              el("circle", { cx: px + pw - 9, cy: py + 10 + idx * (ph * 0.3), r: 3.1, fill: pal.accent }, g);
            }
          });
        } else if (it.kind === "chair") {
          if (rot === 90 || rot === 270) {
            const x = rot === 90 ? px + pw - 4 : px + 4;
            el("line", {x1:x, y1:py+5, x2:x, y2:py+ph-5, stroke:pal.woodDarkRight, "stroke-width":2.2}, g);
          } else if (rot === 180) {
            el("line", { x1: px + 5, y1: py + ph - 4, x2: px + pw - 5, y2: py + ph - 4, stroke: pal.woodDarkRight, "stroke-width": 2.2 }, g);
          } else {
            el("line", { x1: px + 5, y1: py + 4, x2: px + pw - 5, y2: py + 4, stroke: pal.woodDarkRight, "stroke-width": 2.2 }, g);
          }
        } else if (it.kind === "table") {
          el("circle", { cx: cx - 6, cy: cy, r: 5.5, fill: pal.whiteTop, stroke: pal.strokeSoft, "stroke-width": 0.8 }, g);
          el("circle", { cx: cx + 9, cy: cy + 3, r: 2.8, fill: pal.gold }, g);
        }

        if (isThinBoard || isNorthBoard) {
          appendHoverLabel(g, isNorthBoard ? cx : px + pw + 26, isNorthBoard ? PLAN.y - 10 : cy + 12, it.label, pal);
        } else {
          const ly = it.kind === "desk"
            ? py + 15
            : ((it.kind === "piano" || it.kind === "bookshelf") ? py + ph + 13 : cy + 4);
          const lbl = el("text", {
            x: cx, y: Math.min(PLAN.y + PLAN.h - 4, ly), "text-anchor": "middle", "font-size": 10.5, "font-weight": 600,
            fill: it.kind === "wall" ? pal.textDim : pal.text,
            style: "pointer-events:none",
          }, g);
          lbl.textContent = it.label;
        }
      }
      bindItemEvents(g, it, state, callbacks);
    }

    drawOverlayActorsAndDrops(svg, state, pal, "plan", callbacks);
  }

  function woodOr(pal) { return pal.woodLeft; }

  /* ── 角色锚点计算、防重叠与牵手柔弧 ── */
  function actorAnchorNorm(posName, layoutItems) {
    const pos = String(posName || "").trim();
    if (!pos || pos === "房间中央") return { x: 0.48, y: 0.56, z: 4 };
    if (pos === "门边" || pos === "门") {
      const door = layoutItems.find(it => it.kind === "door");
      if (door) {
        if (door.wall === "west") return { x: 0.14, y: door.y, z: 4 };
        if (door.wall === "east") return { x: 0.86, y: door.y, z: 4 };
        if (door.wall === "north") return { x: door.x, y: 0.16, z: 4 };
        return { x: door.x, y: 0.86, z: 4 };
      }
      return { x: 0.14, y: 0.80, z: 4 };
    }
    const hit = layoutItems.find(it => it.label === pos || it.token === `[${pos}]` || (pos && it.label && pos.includes(it.label)));
    if (!hit) return { x: 0.48, y: 0.56, z: 4 };
    // 可坐 / 可躺家具优先落到座面或床面上（避免被 hit.wall 逻辑踢到地板外侧！）
    if (hit.kind === "chair") return { x: hit.x, y: hit.y, z: 22 };
    if (hit.kind === "bed") return { x: hit.x, y: hit.y + 0.03, z: 30 };
    if (hit.kind === "sofa") return { x: hit.x, y: hit.y, z: 20 };
    if (hit.wall === "north") return { x: hit.x, y: Math.min(0.84, hit.y + hit.h * 0.5 + 0.09), z: 4 };
    if (hit.wall === "south") return { x: hit.x, y: Math.max(0.16, hit.y - hit.h * 0.5 - 0.09), z: 4 };
    if (hit.wall === "west") return { x: Math.min(0.84, hit.x + hit.w * 0.5 + 0.09), y: hit.y, z: 4 };
    if (hit.wall === "east") return { x: Math.max(0.16, hit.x - hit.w * 0.5 - 0.09), y: hit.y, z: 4 };
    if (hit.kind === "desk") return { x: Math.max(0.18, hit.x - hit.w * 0.36), y: Math.min(0.84, hit.y + hit.h * 0.5 + 0.09), z: 4 };
    if (hit.kind === "piano") {
      if (normRot(hit) === 90) return { x: Math.min(0.84, hit.x + hit.w * 0.5 + 0.08), y: hit.y, z: 4 };
      return { x: hit.x, y: Math.min(0.91, hit.y + hit.h * 0.5 + 0.06), z: 4 };
    }
    if (hit.kind === "bookshelf" && normRot(hit) === 90) return { x: Math.min(0.84, hit.x + hit.w * 0.5 + 0.08), y: hit.y, z: 4 };
    return { x: hit.x, y: Math.min(0.86, hit.y + hit.h * 0.5 + 0.06), z: 4 };
  }

  function textPixelWidth(str, fontSize) {
    let w = 0;
    const s = String(str || "");
    for (let i = 0; i < s.length; i++) {
      w += s.charCodeAt(i) > 255 ? fontSize : fontSize * 0.58;
    }
    return w;
  }

  function resolvePositions(items, keys, getPos) {
    const groups = new Map();
    for (const obj of items) {
      const a = actorAnchorNorm(getPos(obj), keys);
      const gk = `${Math.round(a.x * 16)}:${Math.round(a.y * 16)}`;
      if (!groups.has(gk)) groups.set(gk, { base: a, list: [] });
      groups.get(gk).list.push(obj);
    }
    const out = new Map();
    for (const grp of groups.values()) {
      const n = grp.list.length;
      grp.list.forEach((obj, idx) => {
        if (n === 1) {
          out.set(obj, grp.base);
        } else {
          const ang = (idx / n) * Math.PI * 2 - Math.PI * 0.12;
          const rad = n === 2 ? 0.095 : 0.105;
          out.set(obj, {
            x: Math.max(0.10, Math.min(0.90, grp.base.x + Math.cos(ang) * rad)),
            y: Math.max(0.12, Math.min(0.90, grp.base.y + Math.sin(ang) * rad)),
            z: grp.base.z || 4,
          });
        }
      });
    }
    return out;
  }

  // 正交射线：固定屏幕 (u,v) 时，X-Y=u，Z=(X+Y)*hh/hw-v。
  // 用实际画出的家具盒体求射线最前交点，深度单位为 (X+Y)，不依赖对象画序。
  function furnitureDepth(boxes, x, y, width, height, step) {
    const map = new Float32Array(width * height).fill(-Infinity);
    const ratio = ISO.hh / ISO.hw;
    for (const [a,b,c,d,z0,z1] of boxes) {
      const x0 = a*ISO.hw, x1 = b*ISO.hw, y0 = c*ISO.hw, y1 = d*ISO.hw;
      const left = Math.max(0, Math.ceil((x0-y1-x)/step - .5));
      const right = Math.min(width, Math.floor((x1-y0-x)/step - .5)+1);
      if (left >= right) continue;
      const top = Math.max(0, Math.ceil(((x0+y0)*ratio-z1-y)/step - .5));
      const bottom = Math.min(height, Math.floor(((x1+y1)*ratio-z0-y)/step - .5)+1);
      for (let row=top; row<bottom; ++row) {
        const v = y+(row+.5)*step, near = (v+z1)/ratio, far = (v+z0)/ratio;
        for (let col=left; col<right; ++col) {
          const u = x+(col+.5)*step;
          const lo = Math.max(2*x0-u,2*y0+u,far), hi = Math.min(2*x1-u,2*y1+u,near);
          const k = row*width+col;
          if (hi >= lo && hi > map[k]) map[k] = hi;
        }
      }
    }
    return map;
  }

  // 像素帧沿用实际家具深度，遮挡路径仅随落点和布局更新。
  // 每批家具只建立一次投影边界。每个角色只检查可能挡住自己的盒子。
  const clipIndex=new WeakMap();
  const clearClip='M-30 -108h60v114h-60Z';
  function pixelClip(boxes,x,y){
    let index=clipIndex.get(boxes);
    if(!index){
      const ratio=ISO.hh/ISO.hw;
      index=boxes.map(([a,b,c,d,z0,z1])=>({
        left:(a-d)*ISO.hw,right:(b-c)*ISO.hw,top:(a+c)*ISO.hh-z1,
        bottom:(b+d)*ISO.hh-z0,front:(b+d)*ISO.hw,
        x0:2*a*ISO.hw,x1:2*b*ISO.hw,y0:2*c*ISO.hw,y1:2*d*ISO.hw,
        low:z0/ratio,high:z1/ratio
      }));
      clipIndex.set(boxes,index);
    }
    const u=(x-y)*ISO.hw-30, v=(x+y)*ISO.hh-108, limit=(x+y)*ISO.hw+1.5;
    let mask=null;
    for(const b of index){
      if(b.front<=limit||b.left>u+60||b.right<u||b.top>v+114||b.bottom<v)continue;
      const left=Math.max(0,Math.ceil(b.left-u-.5)),right=Math.min(60,Math.floor(b.right-u-.5)+1);
      for(let i=left;i<right;i++){
        const col=u+i+.5,lo=Math.max(b.x0-col,b.y0+col),hi=Math.min(b.x1-col,b.y1+col);
        if(hi<lo||hi<=limit)continue;
        // 每列的遮挡区间由箱体的上下表面和人物所在深度共同截取。
        const ratio=ISO.hh/ISO.hw;
        const first=Math.max(0,Math.ceil((lo-b.high)*ratio-v-.5-1e-9),
          Math.floor((limit-b.high)*ratio-v-.5)+1);
        const end=Math.min(114,Math.floor((hi-b.low)*ratio-v-.5+1e-9)+1);
        if(first>=end)continue;
        mask??=new Uint8Array(60*114);
        mask.fill(1,i*114+first,i*114+end);
      }
    }
    if(!mask)return clearClip;
    let path='';
    for(let i=0;i<60;i++){
      let start=0;
      for(let j=0;j<=114;j++){
        if(j===114||mask[i*114+j]){
          if(j>start)path+='M'+(i-30)+' '+(start-108)+'h1v'+(j-start)+'h-1Z';
          start=j+1;
        }
      }
    }
    return path||'M0 0Z';
  }

  function standeeMask(boxes, actor, sp, scale) {
    const off = actor.standee_offset, depth = off?.depth_v1;
    if (!actor.anchor || actor.standee_cutout === false || typeof depth !== 'string' || depth.length !== 21888 || !boxes.length) return '';
    let body;
    try { body = atob(depth); } catch { return ''; }
    const w=114, h=144, step=scale/1.5;
    if (body.length !== w*h) return '';
    const dx=Number(off.offset_x||0)-38*scale, dy=Number(off.offset_y||0)+6-96*scale;
    const z = furnitureDepth(boxes, sp[0]+dx-ISO.ox, sp[1]+dy-ISO.oy, w,h,step);
    const base = (actor.anchor.x + actor.anchor.y)*ISO.hw;
    let hidden=0, total=0, path='';
    for (let y=0; y<h; ++y) {
      let start=0;
      for (let x=0; x<=w; ++x) {
        const k=y*w+x, d=x<w ? body.charCodeAt(k) : 0;
        if (d) total++;
        if (x===w || (d && z[k]>base+d-128+1.5)) {
          if (x<w) hidden++;
          if (start<x) path+='M'+start+' '+y+'h'+(x-start)+'v1H'+start+'Z';
          start=x+1;
        }
      }
    }
    // 只遮去确实被挡住的区域。姓名签和交互点仍保留，绝不将人物推离座面。
    return total && hidden ? path : '';
  }

  function drawOverlayActorsAndDrops(svg, state, pal, mode, callbacks, depthBoxes=[]) {
    const layoutItems = (state.layout && Array.isArray(state.layout.items)) ? state.layout.items : [];
    const proj = (nx, ny, nz) => mode === "plan" ? pl(nx, ny) : iso(nx, ny, nz || 0);

    const sources=[...(state.local_lights||[])];
    if(pal.isLightNight)for(const it of layoutItems){
      if(it.kind!=='desk')continue;
      const b=boundsOf(it.sourceItem||it);
      const [x,y]=RoomView.turn(state.quarter||0,[b.x0+.048,b.y0+.036]);
      sources.push({x,y,level:3});
    }
    function illuminate(node,x,y){
      const value=RoomPixel.lighting(pal.light,pal.lampMode,sources,x,y);
      if(node.dataset.tone!==value){
        node.style.filter=value;
        node.dataset.tone=value;
      }
    }
    for (const light of state.local_lights || []) {
      const [x, y] = proj(light.x, light.y, 5 + 50 * light.z);
      const marker = el("g", {"pointer-events":"none"}, svg);
      const level = light.level || 2;
      for (const r of [32, 22, 13]) el("circle", {cx:x, cy:y, r:r*(.6+.2*level), fill:"#ffcb5e", opacity:.075*level}, marker);
      el("circle", {cx:x, cy:y, r:5, fill:"#fff7bf", stroke:"#bb852c"}, marker);
    }
    // 地面与支撑面上的衣物、普通物品共用后端锚点。
    const dropped = Array.isArray(state.dropped_clothing) ? state.dropped_clothing : [];
    if (dropped.length > 0) {
      const dg = el("g", { class: "rs-drops" }, svg);
      const dropPos = resolvePositions(dropped, layoutItems, d => d.position || "房间中央");
      for (const item of dropped) {
        const pt = dropPos.get(item) || { x: 0.5, y: 0.56 };
        const p = item.anchor ? proj(item.anchor.x,item.anchor.y,item.anchor.z) : proj(pt.x,pt.y,4);
        const cg = el("g", { class: "rs-dropped", style: `transform: translate(${p[0].toFixed(1)}px, ${p[1].toFixed(1)}px)` }, dg);
        if(mode!=="plan"&&item.anchor){
          const z=furnitureDepth(depthBoxes,p[0]-ISO.ox-14,p[1]-ISO.oy-16,28,28,1);
          const limit=(item.anchor.x+item.anchor.y)*ISO.hw+2;
          let mask="";
          for(let y=0;y<28;y++){
            let start=0;
            for(let x=0;x<=28;x++)if(x===28||z[y*28+x]>limit){
              if(x>start)mask+="M"+(start-14)+" "+(y-16)+"h"+(x-start)+"v1H"+(start-14)+"Z";
              start=x+1;
            }
          }
          const clipId="rs-item-clip-"+uidCounter++;
          const clip=el("clipPath",{id:clipId},cg);
          el("path",{d:mask||"M0 0Z"},clip);
          cg.setAttribute("clip-path","url(#"+clipId+")");
        }
        el("ellipse", { cx: 0, cy: 5, rx: 11, ry: 5, fill: pal.shadowSoft }, cg);
        el("rect", { x: -10, y: -4, width: 20, height: 10, rx: 3.5, fill: pal.gold, stroke: pal.dark ? "#1b2029" : "#ffffff", "stroke-width": 1.2 }, cg);
        el("line", { x1: -6, y1: 1, x2: 6, y2: 1, stroke: "rgba(255,255,255,0.68)", "stroke-width": 1.1 }, cg);
        if (item.object_type) {
          el("rect", {x:-10, y:-5, width:20, height:12, rx:2, fill:item.object_type === "book" ? "#456586" : "#a16844", stroke:"#f6ecd4"}, cg);
          el("line", {x1:-6, y1:-4, x2:-6, y2:6, stroke:"#fcf4d8", "stroke-width":1.5}, cg);
        }
        if (item.hung) {
          el("path", {d:"M0 -7 q-4 -6 1 -6 q4 1 0 5 l-10 4 h19 l-9 -4", fill:"none", stroke:pal.text, "stroke-width":1.5}, cg);
        }
        cg.addEventListener("mouseenter", () => callbacks.onHover && callbacks.onHover(`${item.hung ? "挂放" : item.object_type ? "物品" : "掉落衣物"}：${item.name || item.id}（点击${item.hung ? "取下" : "拾起"}）`));
        cg.addEventListener("mouseleave", () => callbacks.onHover && callbacks.onHover(null));
        cg.addEventListener("click", (ev) => {
          ev.stopPropagation();
          callbacks.onClickDropped && callbacks.onClickDropped(item, ev);
        });
      }
    }

    // 世界坐标已在后端避让。只对无锚点的旧数据做屏幕排斥，避免地图与镜头错位。
    const occs = Array.isArray(state.occupants) ? state.occupants : [];
    const actorNormMap = resolvePositions(occs.filter(a => !a.anchor), layoutItems, a => a.position || "房间中央");
    const actorScreen = new Map();
    for (const a of occs) {
      const n = a.anchor || actorNormMap.get(a) || { x: 0.48, y: 0.56, z: 4 };
      const pt = proj(n.x, n.y, a.pixelDir && mode!=='plan' ? a.pixelPose.anchor[2]*ISO.pixelsPerMetre : n.z || 4);
      actorScreen.set(a.id, [pt[0], pt[1]]);
    }
    const ids = occs.map(a => a.id);
    for (let it = 0; it < 12; it++) {
      for (let i = 0; i < ids.length; i++) {
        for (let j = i + 1; j < ids.length; j++) {
          const pa = actorScreen.get(ids[i]), pb = actorScreen.get(ids[j]);
          let dx = pb[0] - pa[0], dy = pb[1] - pa[1];
          const d = Math.hypot(dx, dy);
          if (d < 44) {
            if (d < 0.1) { dx = 1; dy = 0; }
            else { dx /= d; dy /= d; }
            const push = (44 - d) * 0.52;
            if (!occs[i].anchor && !occs[i].fixed_seat) { pa[0] -= dx * push; pa[1] -= dy * push * 0.65; }
            if (!occs[j].anchor && !occs[j].fixed_seat) { pb[0] += dx * push; pb[1] += dy * push * 0.65; }
          }
        }
      }
    }

    // 牵手柔弧
    const tetherLayer = el("g", { class: "rs-tethers" }, svg);
    const drawnPairs = new Set();
    for (const a of occs) {
      for (const lk of (a.hand_links || [])) {
        const bPos = actorScreen.get(lk.target_id);
        const aPos = actorScreen.get(a.id);
        if (!aPos || !bPos) continue;
        const pairKey = [a.id, lk.target_id].sort().join("|");
        if (drawnPairs.has(pairKey)) continue;
        drawnPairs.add(pairKey);
        const mx = (aPos[0] + bPos[0]) * 0.5;
        const my = (aPos[1] + bPos[1]) * 0.5 - 18;
        el("path", {
          d: `M ${aPos[0].toFixed(1)} ${(aPos[1] - 12).toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${bPos[0].toFixed(1)} ${(bPos[1] - 12).toFixed(1)}`,
          class: "rs-tether", "data-first":a.id, "data-second":lk.target_id,
        }, tetherLayer);
      }
    }

    const actorLayer = el("g", { class: "rs-actors" }, svg);
    const labelLayer = el("g", { class: "rs-actor-labels", style: "pointer-events:none" }, svg);
    const defsNode = svg.querySelector("defs") || el("defs", {}, svg);
    const showPinAvatar = state.show_pin_avatar !== false;
    const obstacles = occs.map(a => {
      const p = actorScreen.get(a.id) || [400, 300];
      if (a.pixelDir && mode!=="plan") return [p[0]-28,p[1]-96,p[0]+28,p[1]+6];
      const off = (a.standee_url && a.standee_offset) ? a.standee_offset : null;
      const sc = off ? Math.max(0.65, Math.min(1.45, Number(off.scale || 1))) : 1;
      if (mode !== "plan" && a.standee_url) {
        const x = p[0] + Number(off?.offset_x || 0), y = p[1] + Number(off?.offset_y || 0) + 6;
        return [x - 38 * sc, y - 96 * sc, x + 38 * sc, y];
      }
      return [p[0] - 18, p[1] - 42, p[0] + 18, p[1] + 6];
    });
    // 不挪动支撑面上的人物；让重叠的家具标签移到立牌上方。
    if (mode !== "plan" && occs.length) {
      for (const label of svg.querySelectorAll(".rs-item-label")) {
        const box = label.querySelector("rect");
        if (!box) continue;
        const x = +box.getAttribute("x"), y = +box.getAttribute("y"), w = +box.getAttribute("width");
        const hit = obstacles.filter(r => x < r[2] && x + w > r[0] && y < r[3] && y + 20 > r[1]);
        const top = hit.length ? Math.min(...hit.map(r => r[1])) - 26 : y;
        if (top !== y) label.setAttribute("transform", "translate(0," + (top - y) + ")");
        obstacles.push([x, top, x + w, top + 20]);
      }
    }
    const sorted = occs.slice().sort((a, b) => {
      const za = (actorScreen.get(a.id)[1]) + (!a.pixelDir && a.standee_offset ? Number(a.standee_offset.z_bias || 0) * 28 : 0);
      const zb = (actorScreen.get(b.id)[1]) + (!b.pixelDir && b.standee_offset ? Number(b.standee_offset.z_bias || 0) * 28 : 0);
      return za - zb;
    });
    for (const a of sorted) {
      const sp = actorScreen.get(a.id) || [400, 300];
      const col = actorColor(a, pal);
      const ag = el("g", {
        class: "rs-actor",
        "data-actor-id": a.id,
        style: `transform: translate(${sp[0].toFixed(1)}px, ${sp[1].toFixed(1)}px)`,
      }, actorLayer);
      el("ellipse", { cx: 0, cy: 3, rx: a.standee_url ? 20 : 13.5, ry: a.standee_url ? 8 : 6, fill: pal.shadow }, ag);
      if (a.bound) {
        el("ellipse", { cx: 0, cy: 2, rx: 17, ry: 8, fill: "none", stroke: pal.danger, "stroke-width": 1.6, "stroke-dasharray": "4 2" }, ag);
      }
      if (a.is_me) {
        el("ellipse", { cx: 0, cy: 2, rx: 16.5, ry: 7.8, fill: "none", stroke: pal.accent, "stroke-width": 1.4, opacity: 0.78 }, ag);
      }

      if (!a.pixelDir && a.handheld?.length && (!a.standee_url || mode === "plan")) {
        const icon = el("rect", {x:9, y:-19, width:13, height:10, rx:2, fill:"#456586", stroke:"#fff"}, ag);
        el("title", {}, icon).textContent = a.handheld.join("、");
      }
      let labelTopOffset = -58;
      if (a.pixelDir && a.pixelPose.posture!=="stand" && mode!=="plan"){
        labelTopOffset=-92;
        if(a.pixelPose.map_kind==="piano"){
          el("path",{d:"M-19 0L0 -10L19 0L0 10Z M-15 2v21h3V3 M15 2v21h-3V3",fill:pal.pianoLeft,stroke:pal.stroke},ag);
        }
        const url=RoomPixel.supported(a,depthBoxes,iso,ISO,furnitureDepth);
        const seated=el("image",{href:url,x:-96,y:-96,width:192,height:192,class:"rs-supported",
          style:"image-rendering:pixelated","pointer-events":"visiblePainted"},ag);
        illuminate(seated,a.anchor.x,a.anchor.y);
      } else if (a.pixelDir && mode !== "plan") {
        labelTopOffset=-114;
        const sprite=el("image",{class:"rs-pixel",x:-48,y:-111,width:96,height:128,
          style:"image-rendering:pixelated", "pointer-events":"visiblePainted"},ag);
        const id='rs-pixel-'+uidCounter++;
        const clip=el("clipPath",{id,clipPathUnits:'userSpaceOnUse'},defsNode);
        let outline=pixelClip(depthBoxes,a.anchor.x,a.anchor.y);
        const cut=el("path",{d:outline},clip);
        sprite.setAttribute("clip-path","url(#"+id+")");
        const props=a.pixelPose.contacts?.props||[];
        illuminate(sprite,a.anchor.x,a.anchor.y);
        let cancel=RoomPixel.play(sprite,a.pixelDir,false,a.pixelModel,props,a.pixelPose.appearance);
        let last=a.pixelDir+'false';
        ag.updatePixel=(x,y,dir,moving)=>{
          illuminate(sprite,x,y);
          const next=pixelClip(depthBoxes,x,y);
          if(outline!==next){outline=next;cut.setAttribute("d",outline);}
          if(last!==dir+moving){
            last=dir+moving;
            cancel();
            cancel=RoomPixel.play(sprite,dir,moving,a.pixelModel,props,a.pixelPose.appearance);
          }
        };
      } else if (a.standee_url && mode !== "plan") {
        // 优先渲染带 AI 自动校准偏移量的角色场景立牌
        const off = a.standee_offset || {};
        const ox = Number(off.offset_x || 0);
        const oy = Number(off.offset_y || 0);
        const sc = Math.max(0.65, Math.min(1.45, Number(off.scale || 1)));
        const flip = !!off.flip_x;
        const sh = 96 * sc;
        const sw = 76 * sc;
        labelTopOffset = Math.min(-58, oy - sh - 18);
        const mask = standeeMask(depthBoxes,a,sp,sc);
        let parent = ag;
        if (mask) {
          const clipId = 'rs-depth-' + (uidCounter++);
          const cp = el('clipPath', {id:clipId, clipPathUnits:'userSpaceOnUse'}, defsNode);
          el('path', {d:mask, transform:'translate('+(ox-sw*.5)+' '+(oy-sh+6)+') scale('+(sc/1.5)+')'}, cp);
          parent = el('g', {'clip-path':'url(#'+clipId+')',class:'rs-depth-mask'}, ag);
        }
        const imgG = el("g", {
          transform: `translate(${ox.toFixed(1)}, ${oy.toFixed(1)})` + (flip ? " scale(-1,1)" : ""),
        }, parent);
        el("image", {
          href: a.standee_url,
          x: (-sw * 0.5).toFixed(1),
          y: (-sh + 6).toFixed(1),
          width: sw.toFixed(1),
          height: sh.toFixed(1),
          preserveAspectRatio: "xMidYMax meet",
          class: a.standee_cutout === false ? "rs-standee-acrylic" : "rs-standee-img",
        }, imgG);
        if (a.activity) {
          el("circle", { cx: sw * 0.34, cy: oy - sh + 14, r: 3.8, fill: pal.gold, stroke: pal.card, "stroke-width": 1.2 }, ag);
        }
      } else if (showPinAvatar && a.avatar_url) {
        // 回退到圆形 Q 版小头像立牌
        const clipId = `rs-av-${hashStr(a.id + "|" + mode)}-${Math.round(Math.random() * 99999)}`;
        const cp = el("clipPath", { id: clipId }, defsNode);
        el("circle", { cx: 0, cy: -28.5, r: 16.5 }, cp);
        el("path", { d: "M -6 1 L 0 -12 L 6 1 Z", fill: col, stroke: pal.card, "stroke-width": 1.1 }, ag);
        el("circle", { cx: 0, cy: -28.5, r: 18, fill: pal.card, stroke: col, "stroke-width": 2.3 }, ag);
        el("image", {
          href: a.avatar_url,
          x: -16.5, y: -45, width: 33, height: 33,
          preserveAspectRatio: "xMidYMid slice",
          "clip-path": `url(#${clipId})`,
        }, ag);
        labelTopOffset = -64;
        if (a.activity) {
          el("circle", { cx: 13.5, cy: -41, r: 3.8, fill: pal.gold, stroke: pal.card, "stroke-width": 1.2 }, ag);
        }
      } else {
        el("path", {
          d: "M -8.5 1 C -8.5 -14 -4.5 -21 0 -21 C 4.5 -21 8.5 -14 8.5 1 Z",
          fill: col, stroke: pal.dark ? "rgba(18,22,30,0.88)" : "rgba(255,255,255,0.94)", "stroke-width": 1.5,
        }, ag);
        el("circle", {
          cx: 0, cy: -28.5, r: 10,
          fill: pal.dark ? "#1f2633" : "#ffffff",
          stroke: col, "stroke-width": 2.3,
        }, ag);
        const ini = el("text", {
          x: 0, y: -24.8, "text-anchor": "middle", "font-size": 10, "font-weight": 700, fill: col,
        }, ag);
        ini.textContent = a.is_me ? "我" : String(a.name || "?").slice(0, 1);
        if (a.activity) {
          el("circle", { cx: 8.5, cy: -37, r: 3.4, fill: pal.gold, stroke: pal.card, "stroke-width": 1.2 }, ag);
        }
      }

      // 姓名签统一绘制在顶层，并避开所有棋子本体与其他标签
      const tagTxt = (a.name || (a.is_me ? "我" : "?")) +
        (a.pixelDir&&a.pixelPose.appearance?.missing?" · 部分衣装暂缺":"");
      const tw = Math.max(30, Math.round(textPixelWidth(tagTxt, 10) + 14));
      const th = 16;
      const cands = [
        [0, mode !== "plan" && a.standee_url ? Math.max(10, Number(a.standee_offset?.offset_y || 0) + 10) : 10],
        [0, labelTopOffset],
        [tw * 0.5 + 18, -24],
        [-(tw * 0.5 + 18), -24],
        [0, 28],
        [0, labelTopOffset - 18],
      ];
      let chosen = cands[0];
      for (const [cxOff, cyOff] of cands) {
        const bx0 = sp[0] + cxOff - tw * 0.5 - 2, bx1 = sp[0] + cxOff + tw * 0.5 + 2;
        const by0 = sp[1] + cyOff - 2, by1 = sp[1] + cyOff + th + 2;
        const hit = obstacles.some(r => bx0 < r[2] && bx1 > r[0] && by0 < r[3] && by1 > r[1]);
        if (!hit) { chosen = [cxOff, cyOff]; break; }
      }
      const lx = sp[0] + chosen[0], ly = sp[1] + chosen[1];
      obstacles.push([lx - tw * 0.5, ly, lx + tw * 0.5, ly + th]);
      const lg = el("g", { class: "rs-actor-label", "data-actor-id": a.id }, labelLayer);
      lg.origin=[lx,ly];
      el("rect", {
        x: lx - tw * 0.5, y: ly, width: tw, height: th, rx: 8,
        fill: pickLabelBg(pal), stroke: col, "stroke-width": 1,
      }, lg);
      const nm = el("text", {
        x: lx, y: ly + 11.3, "text-anchor": "middle", "font-size": 10, "font-weight": 600, fill: pal.text,
      }, lg);
      nm.textContent = tagTxt;

      ag.addEventListener("mouseenter", () => {
        const extra = [a.position, a.activity, a.hands && a.hands.includes("握") ? a.hands : ""].filter(Boolean).join(" · ");
        callbacks.onHover && callbacks.onHover(extra ? `${a.name}（${extra}）` : a.name);
      });
      ag.addEventListener("mouseleave", () => callbacks.onHover && callbacks.onHover(null));
      ag.addEventListener("click", (ev) => {
        ev.stopPropagation();
        callbacks.onClickActor && callbacks.onClickActor(a, ev);
      });
    }
  }

  function findHotspotForItem(it, state) {
    const hsList = (state && Array.isArray(state.hotspots)) ? state.hotspots : [];
    const hit = hsList.find(h => h.id === it.token || h.label === it.label);
    if (hit) return hit;
    return {
      kind: "facility",
      id: it.token,
      label: it.label,
      action: it.action || "custom",
      desc: it.desc || "",
    };
  }

  function bindItemEvents(g, it, state, callbacks) {
    const hs = findHotspotForItem(it, state);
    g.addEventListener("mouseenter", () => {
      g.classList.add("is-hovered");
      callbacks.onHover && callbacks.onHover(it.desc ? `${it.label} — ${it.desc}` : it.label);
    });
    g.addEventListener("mouseleave", () => {
      g.classList.remove("is-hovered");
      callbacks.onHover && callbacks.onHover(null);
    });
    g.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (ev.target && ev.target.closest && ev.target.closest("[data-rs-lamp='1']")) {
        callbacks.onClickLamp && callbacks.onClickLamp(ev, it);
        return;
      }
      callbacks.onClickFacility && callbacks.onClickFacility(hs, ev);
    });
    const lampNode = g.querySelector("[data-rs-lamp='1']");
    if (lampNode) {
      lampNode.addEventListener("mouseenter", (ev) => {
        ev.stopPropagation();
        callbacks.onHover && callbacks.onHover("台灯 — 点击切换夜晚照明（关灯 / 台灯 / 大灯）");
      });
    }
    g.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        callbacks.onClickFacility && callbacks.onClickFacility(hs, ev);
      }
    });
  }

  function drawIsoScene(svg, state, pal, light, callbacks, idPrefix) {
    svg.setAttribute("viewBox", "68 12 684 516");
    drawIsoShell(svg, pal, state);
    const beamLayer = el("g", { class: "rs-beams", style: "pointer-events:none" }, svg);
    const items = (state.layout && Array.isArray(state.layout.items)) ? state.layout.items : [];

    // 先绘墙面开口与壁挂（窗、门、布告板）
    const wallOpenings = [];
    const floorFurn = [];
    for (const it of items) {
      if (it.kind === "window" || it.kind === "door" || (it.kind === "board" && (it.wall === "west" || it.wall === "north"))) {
        wallOpenings.push(it);
      } else {
        floorFurn.push(it);
      }
    }

    const wallLayer = el("g", { class: "rs-wall-openings" }, svg);
    for (const it of wallOpenings) {
      const g = el("g", { class: "rs-item", tabindex: "0", "data-token": it.token }, wallLayer);
      if (it.kind === "window") drawWindowIso(g, it, pal, state, light, idPrefix, beamLayer);
      else if (it.kind === "door") drawDoorIso(g, it, pal, state);
      else drawFurnitureIso(g, it, pal, state, idPrefix);
      bindItemEvents(g, it, state, callbacks);
    }

    // 家具按 x + y 画家算法严格深度排序，高家具靠背墙零遮挡
    floorFurn.sort((a, b) => (a.x + a.y) - (b.x + b.y));
    const depthBoxes = [];
    const furnLayer = el("g", { class: "rs-furniture" }, svg);
    for (const it of floorFurn) {
      const g = el("g", { class: "rs-item", tabindex: "0", "data-token": it.token }, furnLayer);
      if (it.space?.material !== 'glass') g._depthBoxes = depthBoxes;
      if(it.kind==="board" && (it.wall==="south"||it.wall==="east")){
        const [x,y]=iso(it.x,it.y,6);
        el("rect",{x:x-18,y:y-5,width:36,height:10,rx:3,fill:pal.woodTop,stroke:pal.stroke},g);
        appendHoverLabel(g,x,y-8,it.label,pal);
      }else drawFurnitureIso(g,it.sourceItem||it,pal,state,idPrefix,furnitureView(state.quarter||0));
      if (state.highlight_token && (it.token === state.highlight_token || it.label === state.highlight_token)) {
        const b = boundsOf(it);
        el("polygon", {
          points: pts([iso(b.x0 - 0.02, b.y0 - 0.02, 2), iso(b.x1 + 0.02, b.y0 - 0.02, 2), iso(b.x1 + 0.02, b.y1 + 0.02, 2), iso(b.x0 - 0.02, b.y1 + 0.02, 2)]),
          fill: "rgba(255,96,96,0.16)", stroke: "#e5484d", "stroke-width": 2.4, "stroke-dasharray": "6 3",
        }, g);
      }
      bindItemEvents(g, it, state, callbacks);
    }

    // 夜晚模式环境照明叠加：大灯柔和暖白光 / 全暗夜色微暗 / 台灯周围暗角对比
    const shadeLayer = el("g", { class: "rs-lighting-wash", style: "pointer-events:none" }, svg);
    if (pal.isCeilingOn) {
      el("ellipse", { cx: ISO.ox, cy: ISO.oy + ISO.hh - 30, rx: 320, ry: 215, fill: `url(#${idPrefix}-ceiling)` }, shadeLayer);
    } else if (light === "night" && pal.lampMode === "off") {
      el("polygon", {
        points: pts([iso(0, 0, 0), iso(1, 0, 0), iso(1, 1, 0), iso(0, 1, 0)]),
        fill: "rgba(12,18,36,0.22)",
      }, shadeLayer);
    } else if (light === "night" && pal.lampMode === "lamp") {
      el("polygon", {
        points: pts([iso(0, 0, 0), iso(1, 0, 0), iso(1, 1, 0), iso(0, 1, 0)]),
        fill: "rgba(12,16,32,0.14)",
      }, shadeLayer);
    }

    drawOverlayActorsAndDrops(svg, state, pal, "iso", callbacks, depthBoxes);
  }

  let uidCounter = 1;
  window.RoomScene = {
    iso,
    floorPoint(sx,sy){
      const u=(sx-ISO.ox)/ISO.hw,v=(sy-ISO.oy)/ISO.hh;
      return [(u+v)/2,(v-u)/2];
    },
    move(container,x,y,facing,moving,actor="user"){
      const q=Number(container.dataset.quarter||0);
      [x,y]=RoomView.turn(q,[x,y]);
      facing=RoomView.turn(q,facing,true);
      const id=CSS.escape(actor);
      const node=container.querySelector('g.rs-actor[data-actor-id="'+id+'"]');
      if(!node)return;
      const [u,v]=iso(x,y,node.updatePixel?0:4);
      node.style.transition="none";
      node.style.transform="translate("+u+"px,"+v+"px)";
      node.updatePixel?.(x,y,RoomPixel.direction(facing),moving);
      const tag=container.querySelector('g.rs-actor-label[data-actor-id="'+id+'"]');
      if(tag)tag.setAttribute("transform","translate("+(u-tag.origin[0])+" "+(v+12-tag.origin[1])+")");
      for(const arc of container.querySelectorAll(".rs-tether")){
        if(arc.dataset.first!==actor&&arc.dataset.second!==actor)continue;
        const ends=[arc.dataset.first,arc.dataset.second].map(k=>{
          const person=container.querySelector('g.rs-actor[data-actor-id="'+CSS.escape(k)+'"]');
          const nums=person?.style.transform.match(/-?[\d.]+/g);
          return nums?[+nums[0],+nums[1]-(person.updatePixel?37:12)]:[u,v-12];
        });
        const [[a,b],[c,d]]=ends;
        arc.setAttribute("d","M"+a+" "+b+" Q"+((a+c)/2)+" "+((b+d)/2-6)+" "+c+" "+d);
      }
      const next=Array.from(node.parentNode.children).find(other=>other!==node && parseFloat(other.style.transform.split(',')[1])>v);
      if(node.nextElementSibling!==(next||null))node.parentNode.insertBefore(node,next||null);
    },
    render(container, state, options) {
      if (!container || !state || !state.room) return;
      const opts = options || {};
      const mode = opts.mode === "plan" ? "plan" : "iso";
      const light = opts.light || "day";
      const q=mode==="iso"?(opts.quarter&3):0;
      state=RoomView.scene(state,q);
      const callbacks = {
        onClickFacility: opts.onClickFacility,
        onClickActor: opts.onClickActor,
        onClickDropped: opts.onClickDropped,
        onClickLamp: opts.onClickLamp,
        onHover: (txt) => {
          const pill = container.querySelector(".rs-hover-pill");
          if (pill) {
            if (txt) {
              pill.textContent = txt;
              pill.classList.add("visible");
            } else {
              pill.classList.remove("visible");
            }
          }
          if (typeof opts.onHover === "function") opts.onHover(txt);
        },
      };

      const sig = JSON.stringify([
        mode, q, light, state.lamp_mode || "off", state.show_pin_avatar !== false, state.highlight_token || "",
        state.colors, state.room.id, state.room.locked_inside,
        state.layout, state.occupants, state.doors,
        (state.desk_items || []).length,
        state.cabinet && state.cabinet.layers ? [
          (state.cabinet.layers.top || []).length,
          (state.cabinet.layers.middle || []).length,
          (state.cabinet.layers.bottom || []).length,
        ] : [],
        state.dropped_clothing, state.local_lights,
      ]);
      if (container.dataset.rsSig === sig) return;
      container.dataset.rsSig = sig;
      container.dataset.light = light;

      let svg = container.querySelector("svg.scene-svg");
      let pill = container.querySelector(".rs-hover-pill");
      let chip = container.querySelector(".rs-mode-chip");
      if (!svg) {
        container.textContent = "";
        svg = el("svg", { class: "scene-svg", role: "img", "aria-label": state.room.name || "小屋空间" }, container);
        chip = document.createElement("div");
        chip.className = "rs-mode-chip";
        const dot = document.createElement("span");
        dot.className = "rs-light-dot";
        const txt = document.createElement("span");
        chip.append(dot, txt);
        container.appendChild(chip);
        pill = document.createElement("div");
        pill.className = "rs-hover-pill";
        container.appendChild(pill);
      }

      if (chip) {
        const lm = (light === "night" && state.lamp_mode === "lamp") ? " · 台灯"
          : ((light === "night" && state.lamp_mode === "ceiling") ? " · 大灯"
            : (light === "night" ? " · 关灯" : ""));
        chip.lastChild.textContent = `${mode === "plan" ? "平面蓝图" : "等距剖面"} · ${LIGHT_NAMES[light] || "白昼"}${lm}`;
      }

      const prevActors = new Map();
      svg.querySelectorAll("g.rs-actor[data-actor-id]").forEach(node => {
        prevActors.set(node.getAttribute("data-actor-id"), {transform:node.style.transform,
          supported:!!node.querySelector(".rs-supported")});
      });

      const sameRoom = container.dataset.rsRoom === state.room.id && container.dataset.rsMode === mode &&
        Number(container.dataset.quarter||0)===q;
      container.dataset.quarter=String(q);
      container.dataset.rsRoom = state.room.id;
      container.dataset.rsMode = mode;

      while (svg.firstChild) svg.removeChild(svg.firstChild);
      const pal = getPalette(state, light);
      const idPrefix = "rs-" + (uidCounter++);
      const defs = el("defs", {}, svg);
      drawSkyBackdrop(defs, idPrefix, pal, light);

      if (mode === "plan") drawPlanScene(svg, state, pal, light, callbacks, idPrefix);
      else drawIsoScene(svg, state, pal, light, callbacks, idPrefix);

      if (sameRoom && prevActors.size > 0) {
        svg.querySelectorAll("g.rs-actor[data-actor-id]").forEach(node => {
          const aid = node.getAttribute("data-actor-id");
          const previous=prevActors.get(aid), oldT=previous?.transform;
          const newT = node.style.transform;
          if (oldT && newT && oldT !== newT && (previous.supported || node.querySelector(".rs-supported"))){
            if(!matchMedia("(prefers-reduced-motion: reduce)").matches)
              node.animate([{transform:oldT},{transform:newT}],{duration:260,easing:"ease-out"});
          }else if (!node.updatePixel && oldT && newT && oldT !== newT) {
            node.style.transition = "none";
            node.style.transform = oldT;
            node.getBoundingClientRect();
            node.style.transition = "";
            node.style.transform = newT;
          }
        });
      }
    },
  };
})();
""".replace("__ROOM_PROJECTION__", json.dumps(ISO))
