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
.rs-door-ghost { opacity: 0; pointer-events: none; }
.rs-item:hover .rs-door-ghost, .rs-item:focus-visible .rs-door-ghost { opacity: .32; }
.rs-item:focus-visible .rs-item-label { opacity: 1; }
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
    const point=p=>{
      if(!q||!p)return p;
      const [x,y]=turn(q,[p.x,p.y]);
      return {...p,x,y};
    };
    // 先逐人校验原始坐标，再解构旋转；损坏的地图锚点也不能传给回退棋子。
    const occupants=(state.occupants||[]).map(a=>{
      const at=a.anchor;
      const anchor=Number.isFinite(at?.x)&&Number.isFinite(at.y)&&
        (at.z===undefined||Number.isFinite(at.z))?point(at):null;
      if(!a.pixelDir)return {...a,anchor};
      if(!anchor||!RoomPixel.canRender(a)){
        const avatar_url=a.is_me||a.id==='user'||state.show_pin_avatar===false?'':a.avatar_url;
        return {...a,anchor,pixelDir:null,pixelPose:null,standee_url:'',standee_offset:null,avatar_url};
      }
      if(!q)return a;
      const p=a.pixelPose,facing=turn(q,p.facing,true);
      const contacts=p.contacts&&{...p.contacts,points:Object.fromEntries(
        Object.entries(p.contacts.points).map(([key,v])=>[key,turn(q,v)]))};
      return {...a,anchor,pixelDir:RoomPixel.direction(facing),
        pixelPose:{...p,anchor:turn(q,p.anchor),facing,contacts}};
    });
    if(!q)return {...state,occupants};
    const walls=['north','east','south','west'];
    const items=(state.layout?.items||[]).map(it=>{
      const wall=walls.indexOf(it.wall);
      return {...point(it),w:q%2?it.h:it.w,h:q%2?it.w:it.h,
        wall:wall<0?it.wall:walls[(wall+q)%4],sourceItem:it};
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
    const text = colors.text || (isDarkBg(bg) ? '#edf3ff' : '#1f2733');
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
    const trim = finishes.wood || (dark ? '#6e5647' : '#c6a481');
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
      baseboardW: mix(trim,'#241a16',.36),
      baseboardN: mix(trim,'#241a16',.22),
      woodTop: trim,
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
  // 一个尺寸一个投影闭包。预览不同大小的房间不会影响主场景的遮挡或动画。
  function scaledScene(side) {
  const scale = side / 5.2;
  const ISO = { ...__ROOM_PROJECTION__, wallH: 146, wt: 11, slab: 24 };
  ISO.hw *= scale;
  ISO.hh *= scale;
  const viewport=[ISO.ox-ISO.hw-22, 12, 2*ISO.hw+44, 2*ISO.hh+180];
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
      fill: pal.shadowSoft,'pointer-events':'none',
    }, g._shadows || g);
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
    const floor = (x,y,z) => iso(...RoomView.turn(state.quarter||0,[x,y]),z);
    // 地板质感线条
    if (pal.tone === "wood") {
      const n = 10;
      for (let i = 1; i < n; i++) {
        const t = i / n;
        const a = floor(0, t, 0), b = floor(1, t, 0);
        el("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: pal.floorLine, "stroke-width": 1 }, parent);
      }
      for (let i = 0; i < n; i++) {
        const y0 = i / n, y1 = (i + 1) / n;
        // 固定木板色差和细纹，不在每次重绘时随机变化。
        el('polygon',{points:pts([floor(0,y0),floor(1,y0),floor(1,y1),floor(0,y1)]),
          fill:i%3===1?'#392819':'#ffe1a8',opacity:[.025,.052,.065,.035][i%4]},parent);
        const sx=.05+(i*.317)%.5, sy=y0+.035;
        el('polyline',{points:pts([floor(sx,sy),floor(sx+.11,sy+.003),floor(sx+.26,sy)]),
          fill:'none',stroke:pal.floorLine,'stroke-width':.8},parent);
        for (let k = 0; k < 2; k++) {
          const sx = ((i * 0.37 + k * 0.51) % 0.88) + 0.06;
          const a = floor(sx, y0, 0), b = floor(sx, y1, 0);
          el("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: pal.floorLine, "stroke-width": 0.9 }, parent);
        }
      }
    } else if (pal.tone === "slate" || pal.tone === "stone") {
      for (let i = 1; i < 6; i++) {
        const t = i / 6;
        const a1 = floor(0, t, 0), b1 = floor(1, t, 0);
        const a2 = floor(t, 0, 0), b2 = floor(t, 1, 0);
        el("line", { x1: a1[0], y1: a1[1], x2: b1[0], y2: b1[1], stroke: pal.floorLine, "stroke-width": 1 }, parent);
        el("line", { x1: a2[0], y1: a2[1], x2: b2[0], y2: b2[1], stroke: pal.floorLine, "stroke-width": 1 }, parent);
      }
    } else {
      for (let i = 1; i < 5; i++) {
        const t = i / 5;
        const a = floor(0, t, 0), b = floor(1, t, 0);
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
      points: pts([floor(rx0, ry0, 0.5), floor(rx1, ry0, 0.5), floor(rx1, ry1, 0.5), floor(rx0, ry1, 0.5)]),
      fill: pal.rugFill, stroke: pal.rugBorder, "stroke-width": 1.15, opacity: 0.92,
    }, parent);
    el("polygon", {
      points: pts([floor(rx0 + 0.03, ry0 + 0.03, 0.6), floor(rx1 - 0.03, ry0 + 0.03, 0.6), floor(rx1 - 0.03, ry1 - 0.03, 0.6), floor(rx0 + 0.03, ry1 - 0.03, 0.6)]),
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

    // 墙角和底缘的接触暗部限在墙面内，不扩大拾取区域。
    for(const west of [true,false]){
      const at=(s,z)=>west?iso(0,s,z):iso(s,0,z);
      for(const width of [.025,.055,.095,.15]){
        el('polygon',{points:pts([at(0,9),at(width,9),at(width,H),at(0,H)]),fill:'#231a29',opacity:.034},g);
        const h=9+width*98;
        el('polygon',{points:pts([at(0,9),at(1,9),at(1,h),at(0,h)]),fill:'#291a24',opacity:.025},g);
      }
      el('polyline',{points:pts([at(0,9),at(1,9)]),stroke:pal.woodTop,'stroke-width':1.8},g);
    }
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

  // 沿墙坐标 s、向房内进深 d。墙面转到剖切边时只改变表现，不裁短开口。
  function opening(it) {
    const b = boundsOf(it), wall = it.wall || 'north';
    const side = wall === 'west' || wall === 'east';
    const front = wall === 'east' || wall === 'south';
    const a = side ? b.y0 : b.x0, c = side ? b.y1 : b.x1;
    function xy(s, d) {
      const n = front ? 1-d : d;
      return side ? [n,s] : [s,n];
    }
    const at = (s,d,z) => iso(...xy(s,d),z);
    const strip = (l,r,u,v,z) => pts([at(l,u,z),at(r,u,z),at(r,v,z),at(l,v,z)]);
    const panel = (l,r,d,lo,hi) => pts([at(l,d,lo),at(r,d,lo),at(r,d,hi),at(l,d,hi)]);
    function box(g,l,r,u,v,lo,hi,fills,pal){
      const [x,y]=xy(l,u), [xx,yy]=xy(r,v);
      drawIsoBox(g,Math.min(x,xx),Math.min(y,yy),Math.max(x,xx),Math.max(y,yy),lo,hi,fills,pal,{sw:.7});
    }
    return {a,c,mid:(a+c)/2,span:c-a,front,xy,at,strip,panel,box};
  }

  function drawBeam(parent,it,q,idPrefix) {
    const {a,c,xy} = opening(it.sourceItem || it);
    const view = (s,d) => {
      const [x,y]=xy(s,d);
      return iso(...RoomView.turn(q,[x,y]),.8);
    };
    el('polygon',{points:pts([view(a,.01),view(c,.01),view(Math.min(1,c+.08),.58),
      view(Math.max(0,a-.12),.58)]),fill:'url(#'+idPrefix+'-beam)'},parent);
  }

  function drawWindowIso(g,it,pal,light,idPrefix) {
    const {a,c,mid,span,front,at,strip,box} = opening(it);
    const tall = String(it.label || '').includes('落地');
    const lo = tall ? 10 : 42, hi = tall ? 116 : 114;
    const frame = pal.dark ? '#9da9ba' : '#fcfdff';
    const trim = {top:pal.whiteTop,left:pal.whiteLeft,right:pal.whiteRight};
    if(front){
      // 窗台坐落于剖切边，双层玻璃和分格沿墙排列。
      box(g,a,c,-.012,.018,0,5,trim,pal);
      el('polygon',{points:strip(a,c,-.007,.013,5.5),fill:pal.sky[1],stroke:frame,
        'stroke-width':1.2,class:'rs-sill'},g);
      for(const t of tall?[0,1/3,2/3,1]:[0,.5,1]){
        const s=a+span*t;
        box(g,Math.max(a,s-.005),Math.min(c,s+.005),-.009,.015,5,8,trim,pal);
      }
      const [x,y]=at(mid,0,15);
      appendHoverLabel(g,x,y,it.label,pal);
      return;
    }
    const tl=at(a,.002,hi), tr=at(c,.002,hi), br=at(c,.002,lo), bl=at(a,.002,lo);
    el('polygon',{points:pts([tl,tr,br,bl]),fill:'url(#'+idPrefix+'-sky)',stroke:frame,
      'stroke-width':4.5,'stroke-linejoin':'round',class:'rs-outline'},g);
    drawSkyDetails(g,tl,tr,br,bl,light);
    function bar([x1,y1],[x2,y2]){el('line',{x1,y1,x2,y2,stroke:frame,'stroke-width':2.4},g);}
    for(const t of tall?[1/3,2/3]:[.5]) bar(at(a+span*t,.004,lo),at(a+span*t,.004,hi));
    if(!tall)bar(at(a,.004,(hi+lo)/2),at(c,.004,(hi+lo)/2));
    box(g,Math.max(0,a-.01),Math.min(1,c+.01),0,.036,lo-4,lo+2,trim,pal);
    appendHoverLabel(g,(tl[0]+tr[0])/2,Math.min(tl[1],tr[1])-4,it.label,pal);
  }

  function drawCutBoard(g,it,pal){
    const {a,c,mid,span,at,panel,box}=opening(it);
    box(g,a,c,-.008,.008,0,13,{top:pal.woodTop,left:pal.woodLeft,right:pal.woodRight},pal);
    for(const t of [.13,.55]){
      const l=a+t*span;
      el('polygon',{points:panel(l,l+span*.26,-.009,3,11),fill:t<.5?'#f8e6ae':'#e6eef8'},g);
    }
    const [x,y]=at(mid,0,19);
    appendHoverLabel(g,x,y,it.label,pal);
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

  function drawDoorIso(g,it,pal,state) {
    const {a,c,span,mid,front,strip,panel,at,box}=opening(it);
    const ds=doorStateSummary(state);
    const edge=pal.dark?'#ba9874':'#815637',leaf = pal.dark?'#805e45':'#bc9066';
    const trim={top:edge,left:pal.woodLeft,right:pal.woodRight};
    const pad=Math.min(.022,span*.16);
    const jamb=panel(a,c,.002,0,107);
    if(!front){
      el('polygon',{points:panel(Math.max(0,a-.012),Math.min(1,c+.012),.001,0,109),
        fill:edge,stroke:pal.stroke,'stroke-width':1},g);
      el('polygon',{points:jamb,fill:leaf,stroke:pal.woodDarkTop,class:'rs-outline'},g);
      for(const [lo,hi] of [[12,46],[58,96]]){
        el('polygon',{points:panel(a+pad,c-pad,.004,lo,hi),fill:'none',stroke:edge,'stroke-width':1.4},g);
      }
      // 把手跟随原墙的同一侧，转向后不能从左开门变成右开门。
      const original=opening(it.sourceItem||it);
      const [hx,hy]=RoomView.turn(state.quarter||0,original.xy(original.c-pad,.009));
      const [cx,cy]=iso(hx,hy,49);
      el('circle',{cx,cy,r:3.2,fill:pal.gold,stroke:pal.stroke,'stroke-width':.8},g);
    }else{
      el('polygon',{points:jamb,class:'rs-door-ghost',fill:leaf,stroke:edge,'stroke-dasharray':'5 3'},g);
      // 门套在净宽外收边，顶端只略高于门槛。门外剖面也保留门洞轮廓。
      el('polygon',{points:panel(a,c,0,-7,0),fill:pal.woodDarkLeft,stroke:edge},g);
      for(const [l,r] of [[Math.max(0,a-.014),a],[c,Math.min(1,c+.014)]]){
        if(r>l)box(g,l,r,-.008,.026,0,7,trim,pal);
      }
    }
    el('polygon',{points:strip(a,c,0,.029,1),fill:edge,stroke:ds.locked?pal.danger:pal.gold,
      'stroke-width':1.2,class:'rs-threshold'},g);
    const statusZ=front?17:115;
    const [x,y]=at(mid,.012,statusZ);
    if(ds.locked){
      const [x1,y1]=at(a+pad,.014,front?3:53),[x2,y2]=at(c-pad,.014,front?3:53);
      el('line',{x1,y1,x2,y2,stroke:pal.danger,'stroke-width':3,'stroke-linecap':'round',class:'rs-lock'},g);
    }
    for(let i=0;i<Math.min(3,ds.neighborsWithPeople);i++){
      el('circle',{cx:x+6*i,cy:y,r:2.3,fill:pal.accent},g);
    }
    for(const [on,dir,color] of [[ds.listening,1,pal.accent],[ds.speaking,-1,pal.gold]]){
      if(on)el('path',{d:'M'+(x+dir*12)+' '+(y-7)+'q'+dir*10+' 7 0 14',stroke:color,
        fill:'none','stroke-width':2.4,'stroke-linecap':'round',class:'rs-wave'},g);
    }
    appendHoverLabel(g,x,y-6,it.label+(ds.locked?' · 反锁':''),pal);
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

  // 镜头朝 +x、+y、+z 方向。投影有交集的分离盒，至少有一条轴能确定前后。
  // 两条轴相反时投影不相交；同深度或循环约束按原序稳定退回。
  function depthOrder(parts) {
    const after=parts.map(()=>[]), count=parts.map(()=>0), result=[];
    const behind=(a,b)=>a[1]<=b[0]+1e-8 || a[3]<=b[2]+1e-8 || a[5]<=b[4]+1e-8;
    for(let i=0;i<parts.length;i++)for(let j=i+1;j<parts.length;j++){
      const a=parts[i].bounds,b=parts[j].bounds;
      const ab=behind(a,b),ba=behind(b,a);
      if(ab===ba)continue;
      const first=ab?i:j,last=ab?j:i;
      after[first].push(last);count[last]++;
    }
    while(result.length<parts.length){
      let i=count.indexOf(0);
      if(i<0)i=count.findIndex(n=>n>0);
      count[i]=-1;result.push(parts[i]);
      for(const j of after[i])if(count[j]>0)count[j]--;
    }
    return result;
  }

  // 家具自身的局部坐标与 room_objects.local_point 一致，+v 是正面或床尾。
  function localFrame(it,q){
    const b=boundsOf(it);
    const turn=({north:0,east:1,south:2,west:3})[it.wall] ?? Math.round(Number(it.rot||0)/90);
    const xy=(u,v)=>{
      const [x,y]=RoomView.turn(turn,[u,v]);
      return [b.x0+(b.x1-b.x0)*x,b.y0+(b.y1-b.y0)*y];
    };
    const view=(u,v)=>RoomView.turn(q,xy(u,v));
    const [fx,fy]=RoomView.turn(q+turn,[0,1],true);
    return {view,front:fx+fy>0};
  }

  // 只标记参与运动的零件，不改深度盒、碰撞边界、热点或标签。
  function movingParts(g,first,part){
    const parts=g.motionParts??={};
    (parts[part]??=[]).push(...Array.from(g.children||[]).slice(first));
  }
  function drawAssembly(g,it,q,pal,wood,woodD,white,fabric){
    const {view,front}=localFrame(it,q), parts=[];
    const at=(u,v,z)=>iso(...view(u,v),z);
    function part(u,r,v,t,lo,hi,fills,detail){
      const [x,y]=view(u,v),[a,b]=view(r,t);
      parts.push({bounds:[Math.min(x,a),Math.max(x,a),Math.min(y,b),Math.max(y,b),lo,hi],fills,detail});
    }
    function line(a,b,stroke,sw=1){
      el('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke,'stroke-width':sw},g);
    }
    if(it.blocks?.length){
      const fills={top:it.tint,left:mix(it.tint,'#000000',.22),right:mix(it.tint,'#000000',.34)};
      for(const [u,r,v,t,lo,hi] of it.blocks)part(u,r,v,t,lo*ISO.pixelsPerMetre,hi*ISO.pixelsPerMetre,fills);
    }else if(it.kind==='chair'){
      for(const u of [.05,.81])for(const v of [.05,.81])part(u,u+.14,v,v+.14,0,20,woodD);
      part(0,1,0,1,20,24.75,wood);
      part(0,1,0,.16,24.75,44,wood);
    }else if(it.kind==='bed'){
      // 床头、床垫和被褥不共用体积；背面观察时床头板在枕头之前。
      part(0,1,0,1,0,16,woodD);
      part(0,1,0,.065,16,48,wood,()=>{
        const v=front ? .065 : 0;
        line(at(.05,v,42),at(.95,v,42),pal.woodDarkTop,1.6);
      });
      part(.015,.985,.065,1,16,25.5,white);
      part(.01,.99,.30,1,25.5,27.5,fabric);
      part(.01,.99,.30,.39,27.5,29.5,{...fabric,top:mix(fabric.top,'#ffffff',.26)});
      for(const u of [.085,.525])part(u,u+.39,.09,.27,25.5,31,white);
    }else if(it.kind==='sofa'){
      part(0,1,0,1,0,18,fabric);
      for(const u of [0,.92])part(u,u+.08,0,1,18,33,fabric);
      for(const u of [.08,.5]){
        part(u,u+.42,0,.22,18,43,fabric);
        part(u,u+.42,.22,1,18,23.5,fabric);
      }
      part(.14,.32,.24,.47,23.5,36,white);
    }else if(it.kind==='piano'){
      const pno={top:pal.pianoTop,left:pal.pianoLeft,right:pal.pianoRight};
      part(0,1,0,.54,0,62.5,pno,()=>{
        if(front){
          el('polygon',{class:'rs-score',points:pts([at(.32,.56,44),at(.68,.56,44),
            at(.68,.54,59),at(.32,.54,59)]),fill:'#fbf7ec',stroke:pal.strokeSoft,'stroke-width':.6},g);
        }else{
          for(const u of [.08,.36,.64,.92])line(at(u,0,5),at(u,0,56),pal.pianoTop,2.4);
          for(const h of [5,56])line(at(.04,0,h),at(.96,0,h),pal.strokeSoft,1.6);
        }
      });
      for(const u of [0,.94])part(u,u+.06,.54,1,0,34.5,pno);
      part(0,1,.54,1,34.5,39.5,pno,()=>{
        if(!front)return;
        el('polygon',{class:'rs-keys',points:pts([at(.04,.54,39.5),at(.96,.54,39.5),
          at(.96,.97,39.5),at(.04,.97,39.5)]),fill:'#f5f4ef',stroke:pal.stroke,'stroke-width':.55},g);
        const first=g.children?.length;
        for(let k=1;k<15;k++){
          const u=.04+.92*k/15;
          line(at(u,.54,39.5),at(u,.97,39.5),'#b6b7c0',.45);
          if(k%7!==0&&k%7!==3)line(at(u,.54,39.5),at(u,.79,39.5),'#1f2430',1.8);
        }
        movingParts(g,first,'keys');
      });
    }
    for(const {bounds:[x,a,y,b,lo,hi],fills,detail} of depthOrder(parts)){
      const start=g.children?.length;
      drawIsoBox(g,x,y,a,b,lo,hi,fills,pal,{sw:.75});
      if(it.kind==='bed'&&lo>=25 || it.kind==='chair'&&lo===20 || it.kind==='sofa'&&lo===18&&hi<30 ||
         it.blocks?.length&&Math.abs(hi-it.space.surface*ISO.pixelsPerMetre)<.1)movingParts(g,start,'pad');
      detail?.();
    }
  }

  // 柜体正反面共享同一套朝向和板件尺寸；把手、抽屉与书脊仅在正面显示。
  function drawStorage(g,it,q,pal,state,wood,woodD){
    const {view,front}=localFrame(it,q), kind=it.kind;
    const shelf=kind==='bookshelf', h={wardrobe:96,cabinet:48,bookshelf:94}[kind];
    const [u0,v0]=view(0,0),[u1,v1]=view(1,1);
    const x0=Math.min(u0,u1),x1=Math.max(u0,u1),y0=Math.min(v0,v1),y1=Math.max(v0,v1);
    const plane=front?1:0;
    const at=(u,z)=>iso(...view(u,plane),z);
    function line(u,z,v,t,color,width=1){
      const [x,y]=at(u,z),[a,b]=at(v,t);
      el('line',{x1:x,y1:y,x2:a,y2:b,stroke:color,'stroke-width':width},g);
    }
    function panel(l,r,lo,hi,fill){
      el('polygon',{points:pts([at(l,lo),at(r,lo),at(r,hi),at(l,hi)]),fill,
        stroke:pal.strokeSoft,'stroke-width':.5},g);
    }
    drawIsoBox(g,x0,y0,x1,y1,0,h,shelf?woodD:wood,pal,{outline:true});
    if(!shelf)drawIsoBox(g,x0-.006,y0-.006,x1+.006,y1+.006,h,h+4,woodD,pal,{sw:.75});
    if(!front){
      panel(.055,.945,5,h-5,shelf?pal.woodDarkLeft:pal.woodLeft);
      for(const u of [.06,.5,.94])line(u,5,u,h-5,pal.woodDarkTop,.8);
      for(const z of [4,h-4])line(.04,z,.96,z,pal.woodTop,1.5);
    }else if(kind==='wardrobe'){
      panel(.03,.97,5,h-4,pal.woodDarkRight);
      for(const u of [.42,.58]){
        const first=g.children?.length;
        panel(u<.5 ? .03 : .51,u<.5 ? .49 : .97,5,h-4,wood.left);
        line(u,44,u,53,pal.gold,2.2);
        movingParts(g,first,u<.5?'left':'right');
      }
    }else if(kind==='cabinet'){
      const layers=state.cabinet?.layers;
      ['bottom','middle','top'].forEach((key,i)=>{
        const z=16+i*14, first=g.children?.length;
        if(i===2)panel(.06,.94,z-13,z,wood.left);
        line(.06,z,.94,z,pal.woodDarkRight);
        const [cx,cy]=at(.5,z-6);
        el('circle',{cx,cy,r:2,fill:pal.gold},g);
        if(i===2)movingParts(g,first,'drawer');
        if(layers?.[key]?.length){
          const [x,y]=at(.85,z-6);
          el('circle',{cx:x,cy:y,r:2.4,fill:pal.accent},g);
        }
      });
    }else{
      const colors=['#7a8eb5','#9c7ca8','#b38e6d','#6e9990','#8e7b70','#a6757f'];
      panel(.06,.94,7,86,pal.dark?'#1b2029':'#4a3c32');
      for(let s=0;s<3;s++){
        const z=11+s*25;
        line(.055,z,.945,z,pal.woodTop,2.3);
        for(let j=0;j<8;j++){
          const u=.09+j*.104, first=g.children?.length;
          panel(u,u+.09,z+1,z+15+(s*3+j*5)%8,colors[(s*5+j)%colors.length]);
          if(s===1&&j===4)movingParts(g,first,'book');
        }
      }
    }
    return h+10;
  }

  function drawFurnitureIso(g, it, pal, state, idPrefix,
      {iso,drawIsoBox,drawIsoFloorShadow}=furnitureView(0)) {
    const b = boundsOf(it);
    const kind = it.kind || "custom";
    const wood = { top: pal.woodTop, left: pal.woodLeft, right: pal.woodRight };
    const woodD = { top: pal.woodDarkTop, left: pal.woodDarkLeft, right: pal.woodDarkRight };
    const white = { top: pal.whiteTop, left: pal.whiteLeft, right: pal.whiteRight };
    let labelPt = iso(b.cx, b.cy, 62);

    // 柜门、抽屉和书脊只画在朝向镜头的面，背面保留完整箱体。
    const q=state.quarter||0;
    if(['wardrobe','cabinet','bookshelf'].includes(kind)){
      drawIsoFloorShadow(g,b.x0,b.y0,b.x1,b.y1,.015,pal);
      labelPt=iso(b.cx,b.cy,drawStorage(g,it,q,pal,state,wood,woodD));
    } else if (it.blocks?.length || ['bed','sofa','piano'].includes(kind)) {
      if(it.space?.material==='glass')g.setAttribute('opacity','0.5');
      drawIsoFloorShadow(g,b.x0,b.y0,b.x1,b.y1,.016,pal);
      const color=kind==='sofa' && state.layout.colors?.sofa;
      const fabric=color ? {top:color,left:mix(color,'#000000',.22),right:mix(color,'#000000',.34)} :
        {top:pal.fabricTop,left:pal.fabricLeft,right:pal.fabricRight};
      drawAssembly(g,it,q,pal,wood,woodD,white,fabric);
      const top=it.blocks?.length ? it.space.height*ISO.pixelsPerMetre : {bed:48,sofa:43,piano:63}[kind];
      labelPt=iso(b.cx,b.cy,top+10);
    } else if (kind === "desk") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.015, pal);
      // 细木桌腿
      const legPos = [[b.x0 + 0.015, b.y0 + 0.015], [b.x1 - 0.015, b.y0 + 0.015], [b.x0 + 0.015, b.y1 - 0.015], [b.x1 - 0.015, b.y1 - 0.015]];
      for (const [lx, ly] of legPos) {
        drawIsoBox(g, lx - 0.009, ly - 0.009, lx + 0.009, ly + 0.009, 0, 32, woodD, pal, { sw: 0.6 });
      }
      const {view}=localFrame(it,q);
      const top=(u,v,z)=>{
        const [x,y]=view(u,v);
        return iso(x,y,z);
      };
      // 桌面
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 32, 38, wood, pal, { outline: true });
      const first=g.children?.length;
      // 打开的本子
      el("polygon", {
        points: pts([top(.33,.29,39),top(.64,.29,39),top(.64,.77,39),top(.33,.77,39)]),
        fill: "#f7f3ea", stroke: pal.strokeSoft, "stroke-width": 0.7,
      }, g);
      movingParts(g,first,'book');
      // 小台灯（夜晚点击可切换 关灯 / 台灯 / 大灯）
      const lp = top(.18,.30,39);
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
        const ep = top(.85,.75,53);
        const env = el("g", { class: "rs-float" }, g);
        el("rect", { x: ep[0] - 11, y: ep[1] - 8, width: 22, height: 14, rx: 2.5, fill: "#faf3e3", stroke: pal.gold, "stroke-width": 1.2 }, env);
        el("path", { d: `M ${ep[0] - 10} ${ep[1] - 7} L ${ep[0]} ${ep[1]} L ${ep[0] + 10} ${ep[1] - 7}`, fill: "none", stroke: pal.danger, "stroke-width": 1.1 }, env);
      }
      labelPt = iso(b.cx, b.cy, 62);
    } else if (kind === "chair") {
      drawIsoFloorShadow(g,b.x0,b.y0,b.x1,b.y1,.011,pal);
      drawAssembly(g,it,q,pal,wood,woodD,white,null);
      labelPt=iso(b.cx,b.cy,51);
    } else if (kind === "table") {
      drawIsoFloorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.014, pal);
      const leg = [[b.x0 + 0.014, b.y0 + 0.014], [b.x1 - 0.014, b.y0 + 0.014], [b.x0 + 0.014, b.y1 - 0.014], [b.x1 - 0.014, b.y1 - 0.014]];
      for (const [lx, ly] of leg) {
        drawIsoBox(g, lx - 0.007, ly - 0.007, lx + 0.007, ly + 0.007, 0, 18, woodD, pal, { sw: 0.55 });
      }
      drawIsoBox(g, b.x0, b.y0, b.x1, b.y1, 17, 22, wood, pal, { outline: true });
      // 茶壶与小茶杯
      const tp = iso(b.cx - 0.02, b.cy, 24), first=g.children?.length;
      el("circle", { cx: tp[0], cy: tp[1] - 3, r: 4.5, fill: pal.whiteTop, stroke: pal.stroke, "stroke-width": 0.7 }, g);
      el("circle", { cx: tp[0] + 10, cy: tp[1] + 2, r: 2.3, fill: pal.gold, stroke: pal.stroke, "stroke-width": 0.5 }, g);
      movingParts(g,first,'cup');
      labelPt = iso(b.cx, b.cy, 38);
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
  const clearClip='M-44 -108h88v114h-88Z';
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
    const u=(x-y)*ISO.hw-44, v=(x+y)*ISO.hh-108, limit=(x+y)*ISO.hw+1.5;
    let mask=null;
    for(const b of index){
      if(b.front<=limit||b.left>u+88||b.right<u||b.top>v+114||b.bottom<v)continue;
      const left=Math.max(0,Math.ceil(b.left-u-.5)),right=Math.min(88,Math.floor(b.right-u-.5)+1);
      for(let i=left;i<right;i++){
        const col=u+i+.5,lo=Math.max(b.x0-col,b.y0+col),hi=Math.min(b.x1-col,b.y1+col);
        if(hi<lo||hi<=limit)continue;
        // 每列的遮挡区间由箱体的上下表面和人物所在深度共同截取。
        const ratio=ISO.hh/ISO.hw;
        const first=Math.max(0,Math.ceil((lo-b.high)*ratio-v-.5-1e-9),
          Math.floor((limit-b.high)*ratio-v-.5)+1);
        const end=Math.min(114,Math.floor((hi-b.low)*ratio-v-.5+1e-9)+1);
        if(first>=end)continue;
        mask??=new Uint8Array(88*114);
        mask.fill(1,i*114+first,i*114+end);
      }
    }
    if(!mask)return clearClip;
    let path='';
    for(let i=0;i<88;i++){
      let start=0;
      for(let j=0;j<=114;j++){
        if(j===114||mask[i*114+j]){
          if(j>start)path+='M'+(i-44)+' '+(start-108)+'h1v'+(j-start)+'h-1Z';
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
    return total && hidden ? (path || 'M0 0Z') : '';
  }

  // 取已落地的交互，不把靠近、预占、待发动作或查看菜单当成使用。
  function furnitureSnapshot(state){
    const items=state.layout.items, rows=new Map(), actions=[];
    const slots=new Map((state.objects?.furniture||[]).map(f=>[f.id,f.slots]));
    for(const it of items){
      const at=[];
      for(const [id,p] of Object.entries(state.world?.actors||{})){
        if(p.location?.furniture_id===it.id)at.push([id,p.location.slot_id,p.posture]);
        if(p.work?.furniture_id===it.id&&p.appearance?.playing)at.push([id,'playing']);
      }
      const settings=(slots.get(it.id)||[]).map(s=>[s.id,s.open,s.on,s.level,s.rotation,s.full]);
      const held=(state.scene_objects||[]).filter(o=>o.fixture===it.id).map(o=>[o.id,o.slot]);
      for(const o of state.dropped_clothing||[]){
        if(o.furniture_id===it.id||!o.furniture_id&&o.position===it.label)held.push([o.id,o.slot_id]);
      }
      const extra=it.kind==='desk'?[state.lamp_mode,state.desk_items?.length]:
        it.kind==='door'?[state.room.locked_inside,state.listening_door?.room_id,state.speaking_door?.room_id]:
        it.kind==='cabinet'?Object.values(state.cabinet?.layers||{}).map(list=>list.length):null;
      rows.set(it.id,{kind:it.kind, data:JSON.stringify([at,settings,held.sort(),extra])});
    }
    for(const log of state.logs||[]){
      if(log.room_id!==state.room.id)continue;
      for(const a of log.actions||[]){
        if(a.part!=='设施')continue;
        const item=items.find(it=>it.token===a.target_id||it.id===a.target_id)||items.find(it=>it.label===a.target_name);
        if(item)actions.push([log.id,item.id]);
      }
    }
    const layout=JSON.stringify(items.map(it=>[it.id,it.kind,it.label,it.x,it.y,it.w,it.h]));
    // 窗户没有槽位，只有导航完成时服务端才会把位置写为该窗的名称。
    const position=state.objects?.position;
    return {rows,actions,layout,position,revision:state.wardrobe?.revision,
      sig:[[...rows],actions,position,state.furniture_art.ticket]};
  }
  function reactFurniture(svg,state,old,next){
    if(next.layout!==old.layout)return;
    if(next.revision<old.revision){svg.furnitureMotion=old;return;}
    const changed=new Set();
    for(const [id,row] of next.rows){
      const before=old.rows.get(id);
      if(before&&before.kind===row.kind&&before.data!==row.data)changed.add(id);
    }
    if(next.position!==old.position){
      const windowItem=state.layout.items.find(it=>it.kind==='window'&&it.label===next.position);
      if(windowItem)changed.add(windowItem.id);
    }
    const seen=new Set(old.actions.map(a=>a[0]));
    for(const [event,id] of next.actions)if(!seen.has(event))changed.add(id);
    for(const id of changed)playFurniture(svg,state,id);
  }
  function playFurniture(svg,state,id){
    if(!svg.animate||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const it=state.layout.items.find(t=>t.id===id);
    if(!it||it.kind==='wall')return;
    const g=Array.from(svg.querySelectorAll('g.rs-item')).find(n=>n.getAttribute('data-token')===it.token);
    if(!g)return;
    const {view}=localFrame(it.sourceItem||it,state.quarter||0);
    const project=(u,v)=>iso(...view(u,v),0);
    const [x0,y0]=project(0,0),[x1,y1]=project(1,0),[x2,y2]=project(0,1);
    const parts=g.motionParts||{};
    function shift(nodes,dx,dy,ms,delay=0){
      for(const node of nodes||[])node.animate([
        {transform:'translate(0,0)'},{transform:`translate(${dx}px,${dy}px)`,offset:.38},
        {transform:`translate(${-dx*.12}px,${-dy*.12}px)`,offset:.8},{transform:'translate(0,0)'}
      ],{duration:ms,delay,easing:'ease-in-out'});
    }
    shift(parts.pad,0,2.4,470,80);
    shift(parts.cup,0,-4,510);
    shift(parts.book,(x2-x0)*.09,-5,540);
    shift(parts.drawer,(x2-x0)*.27,(y2-y0)*.27,630);
    for(const d of [-1,1])shift(parts[d<0?'left':'right'],d*(x1-x0)*.15,d*(y1-y0)*.15,620);
    if(parts.keys)for(const [i,node] of parts.keys.entries())shift([node],0,2.1,210,Math.floor(i/4)*68);
    if(it.kind==='board')shift(g.querySelectorAll('polygon:not(.rs-outline)'),0,-2,430);
    if(it.kind==='door')shift(g.querySelectorAll('circle'),0,2.5,370);
    const light=g.querySelector('.rs-lamp-hit');
    if(light)light.animate([{opacity:1},{opacity:.45},{opacity:1}],420);
    const href=state.furnitureFrames?.[id];
    if(it.kind==='window'){
      const {mid,front,at}=opening(it), [x,y]=at(mid,0,front?16:76);
      const wind=el('g',{class:'rs-breeze','pointer-events':'none'},g);
      for(const d of [-1,1])el('path',{d:`M${x-16} ${y+d*4} q9 -6 19 0 t14 -3`,
        fill:'none',stroke:'#b4e8ef','stroke-width':1.8,'stroke-linecap':'round'},wind);
      const breeze=wind.animate([{opacity:0,transform:'translateX(-10px)'},{opacity:1},
        {opacity:0,transform:'translateX(15px)'}],640);
      breeze.onfinish=breeze.oncancel=()=>wind.remove();
    }
    if(!Object.keys(parts).length||it.kind==='custom'){
      g.animate([{filter:'brightness(1)'},{filter:'brightness(1.22)'},{filter:'brightness(1)'}],480);
    }
    if(!href)return;
    // 帧图只绘制局部动效。保留原家具朝向与遮挡，不覆盖人物或参与拾取。
    g.querySelector('.rs-furniture-frames')?.remove();
    const box=g.getBBox(),size=Math.max(27,Math.min(44,box.width*.56));
    const clip=el('svg',{class:'rs-furniture-frames',x:box.x+box.width/2-size/2,y:Math.max(14,box.y-size*.16),
      width:size,height:size,viewBox:'0 0 64 64',overflow:'hidden','pointer-events':'none'},g);
    const strip=el('image',{href,width:256,height:64,style:'image-rendering:pixelated'},clip);
    strip.animate([{transform:'translateX(0)'},{transform:'translateX(-256px)'}],{duration:720,easing:'steps(4,end)'});
    const fade=clip.animate([{opacity:0},{opacity:1,offset:.12},{opacity:1,offset:.78},{opacity:0}],720);
    fade.onfinish=fade.oncancel=()=>clip.remove();
  }

  // 只比较前后两次真实物品落点。没有唯一物品 ID、同名但不同物、跨房和换镜头不补动画。
  function itemSnapshot(state){
    const items=new Map();
    for(const row of state.scene_objects||[])items.set(row.id,row);
    for(const item of state.dropped_clothing||[]){
      if(item.object_type&&item.object_type!=='clothing'&&item.anchor)
        items.set(item.id,{id:item.id,kind:item.object_type,anchor:item.anchor});
    }
    return {items,revision:state.wardrobe?.revision,layout:JSON.stringify(state.layout)};
  }
  function exchanges(before,after){
    if(!before||before.layout!==after.layout||!(after.revision>before.revision))return [];
    const moves=[];
    for(const [id,to] of after.items){
      const from=before.items.get(id);
      if(!from||from.kind!==to.kind||(!from.actor&&!to.actor))continue;
      if(from.actor===to.actor&&!!from.hands.length===!!to.hands.length)continue;
      moves.push([from,to]);
    }
    // 同一角色一帧里有多次取放时，直接画最终状态，避免复制另一只手的物品。
    const busy=new Set(),multiple=new Set();
    for(const pair of moves)for(const id of new Set(pair.map(row=>row.actor).filter(Boolean))){
      if(busy.has(id))multiple.add(id);
      busy.add(id);
    }
    return moves.filter(pair=>!pair.some(row=>multiple.has(row.actor)));
  }
  function animateExchange(svg,state,prevActors,from,to){
    const nodes=new Map(Array.from(svg.querySelectorAll('g.rs-actor[data-actor-id]'),n=>[n.getAttribute('data-actor-id'),n]));
    const participants=new Set([from.actor,to.actor].filter(Boolean));
    const group=[];
    for(const aid of participants){
      const node=nodes.get(aid),pose=node?.poseState,last=prevActors.get(aid)?.pose;
      if(!pose||!last||node.finishPose||pose.posture!==last.posture||pose.dir!==last.dir||
         !['stand','sit'].includes(pose.posture)||pose.costume!==last.costume||
         Math.hypot(pose.x-last.x,pose.y-last.y)>.025)return;
      group.push(node);
    }
    const boxes=group[0].poseState.boxes;
    function endpoint(row,source){
      if(row.actor){
        const node=nodes.get(row.actor);
        // 交出物品后手掌可能已经收回，源端坐标和握点必须同取上一帧。
        const pose=source?prevActors.get(row.actor).pose:node.poseState;
        const [u,v]=iso(pose.x,pose.y,pose.z*ISO.pixelsPerMetre);
        const z=(pose.x+pose.y)*ISO.hw;
        if(!row.hands.length)return {x:u,y:v-(pose.posture==='sit'?9:42),z,stored:true};
        const prop=pose.props.find(a=>a.kind===row.kind&&a.hands.join()===row.hands.join());
        if(!prop)return;
        let grip;
        if(pose.posture==='stand'){
          const f=RoomPixel.frame(pose.dir,'holding',0,pose.model,pose.look);
          grip=RoomPixel.gripPoint(f,prop);
        }else{
          const first=pose.palms[row.hands[0]],other=pose.palms[row.hands[1]];
          grip=other?first.map((v,i)=>(v+other[i])/2):first;
        }
        if(grip)return {x:u-48+grip[0],y:v-111+grip[1],z,node,prop};
        return;
      }
      if(row.anchor){
        const a=row.anchor,[x,y]=iso(a.x,a.y,a.z);
        return {x,y:y+4,z:(a.x+a.y)*ISO.hw,placed:true};
      }
      const item=state.layout.items.find(it=>it.id===row.fixture);if(!item)return;
      const [a,b]=localFrame(item.sourceItem||item,state.quarter||0).view(.5,1);
      const [x,y]=iso(a,b,{wardrobe:46,bookshelf:43,cabinet:30,desk:25}[item.kind]||26);
      return {x,y,z:(a+b)*ISO.hw,stored:true};
    }
    const a=endpoint(from,true),b=endpoint(to,false);
    if(!a||!b||(!a.prop&&!b.prop)||Math.hypot(b.x-a.x,b.y-a.y)>114||Math.abs(b.z-a.z)>114)return;
    const prop=b.prop||a.prop;
    const ox=Math.round((a.x+b.x)/2)-92,oy=Math.round((a.y+b.y)/2)-100;
    const canvas=document.createElement('canvas');canvas.width=canvas.height=184;
    const ctx=canvas.getContext('2d');ctx.imageSmoothingEnabled=false;
    const env=furnitureDepth(boxes,ox-ISO.ox,oy-ISO.oy,184,184,1);
    const layer=el('image',{class:'rs-exchange',x:ox,y:oy,width:184,height:184,
      style:'image-rendering:auto','pointer-events':'none'},svg);
    svg.insertBefore(layer,svg.querySelector('.rs-actor-labels'));
    const restore=[];
    // 站姿从脚底微微前倾，不移动脚点。另一手照常持物，交接物只画一份。
    for(const end of [a,b]){
      if(!end.node)continue;
      const sprite=end.node.querySelector('.rs-pixel,.rs-supported');
      const bare=sprite.cloneNode(false);bare.classList.remove('rs-pixel','rs-supported');
      if(end===b||end.node.poseState.posture==='stand')
        bare.setAttribute('href',end.node.withoutProp(end.prop));
      const holder=el('g',{'clip-path':sprite.getAttribute('clip-path')});
      bare.removeAttribute('clip-path');holder.appendChild(bare);sprite.after(holder);end.bare=bare;
      sprite.style.visibility='hidden';restore.push(()=>{holder.remove();sprite.style.visibility=''});
    }
    if(b.placed){
      const drop=Array.from(svg.querySelectorAll('.rs-dropped')).find(n=>n.itemId===to.id);
      if(drop){drop.style.visibility='hidden';restore.push(()=>drop.style.visibility='');}
    }
    layer.style.filter=group[0].querySelector('.rs-pixel,.rs-supported').style.filter;
    const start=performance.now(),duration=group.length===2?400:320;
    // 后脑、长发和衣摆位于远手前面，活动物品只在越出轮廓后显露。
    const masks=[];
    for(const end of [a,b]){
      const p=end.node?.poseState;if(!p||p.posture!=='stand'||!p.dir.startsWith('n'))continue;
      const [u,v]=iso(p.x,p.y,p.z*ISO.pixelsPerMetre);
      masks.push([end,RoomPixel.frame(p.dir,'holding',0,p.model,p.look).canvas,Math.round(u-ox),Math.round(v-oy)]);
    }
    let raf,last=-1;
    function finish(){
      cancelAnimationFrame(raf);layer.remove();for(const f of restore)f();
      for(const node of group)node.finishPose=null;
    }
    for(const node of group)node.finishPose=finish;
    function paint(now){
      if(!layer.isConnected||now-start>=duration){finish();return;}
      const k=Math.max(0,Math.floor((now-start)*8/duration));
      if(last!==k){
        last=k;
        const phase=k/7;
        const t=group.length===2?phase:a.node?Math.min(1,phase*1.4):Math.max(0,(phase-2/7)*1.4);
        const w=t*t*(3-2*t),h=Math.sin(Math.PI*t);
        const x=Math.round(a.x+(b.x-a.x)*w-ox),y=Math.round(a.y+(b.y-a.y)*w-oy-8*h);
        ctx.clearRect(0,0,184,184);
        for(const end of [a,b]){
          if(!end.node)continue;
          const p=end.node.poseState,base=iso(p.x,p.y,p.z*ISO.pixelsPerMetre);
          const joining=end===a?1-t:t;
          const use=group.length===2?Math.min(1,Math.max(0,(joining-.12)*3)):
            Math.min(1,3.5*(end===a?1-phase:phase));
          if(!use){end.matrix=[1,0,0,1,0,0];end.bare.removeAttribute('transform');continue;}
          // 背向时远手伸出发梢，前臂仍须从袖子而非物品中心出发。
          const offset=p.posture==='sit'?end.x-base[0]:Math.max(-13,Math.min(13,end.x-base[0]));
          const pt=[Math.round(base[0]+offset-ox),Math.round(end.y-oy)-3];
          const bend=p.posture==='stand'?Math.min(1,Math.max(0,(Math.hypot(x-pt[0],y-pt[1])-28)/32))*use:0;
          const lean=Math.sign(x-pt[0])*bend*.24,lower=Math.max(0,Math.min(.22,(y-pt[1])/100))*bend;
          end.matrix=[1,0,-lean,1-lower,0,0];
          end.bare.setAttribute('transform','matrix('+end.matrix.join(' ')+')');
          const rise=base[1]-oy-pt[1];pt[0]+=Math.round(lean*rise);pt[1]+=Math.round(lower*rise);
          for(const d of end.prop.hands.length===2?[-1,1]:[0]){
            const start=d?[p.posture==='sit'?pt[0]+d*7:Math.round(base[0]-ox+lean*rise)+d*12,pt[1]+3]:pt;
            const dx=x+d*8-start[0],dy=y-start[1];
            const reach=Math.min(use,52/Math.max(1,Math.hypot(dx,dy)));
            RoomPixel.reachArm(ctx,start,[start[0]+Math.round(dx*reach),start[1]+Math.round(dy*reach)],p.model,p.look);
          }
        }
        if(!(t===0&&a.stored||t===1&&b.stored))RoomPixel.propAt(ctx,prop,[x,y]);
        ctx.globalCompositeOperation='destination-out';
        for(const [end,image,u,v] of masks){
          ctx.save();ctx.translate(u,v);ctx.transform(...end.matrix);ctx.drawImage(image,-48,-111,96,128);ctx.restore();
        }
        ctx.globalCompositeOperation='source-over';
        const pixels=ctx.getImageData(0,0,184,184);
        const vx=b.x-a.x,vy=b.y-a.y,len=Math.max(1,vx*vx+vy*vy);
        for(let i=0;i<env.length;i++)if(pixels.data[i*4+3]){
          const f=Math.min(1,Math.max(0,((ox+i%184-a.x)*vx+(oy+Math.floor(i/184)-a.y)*vy)/len));
          const z=a.z+(b.z-a.z)*f+9;
          // 桌面会遮住低于桌沿的手臂，但不能把已拿起的物品整个裁掉。
          const nearProp=Math.abs(i%184-x)<=11&&Math.abs(Math.floor(i/184)-y+5)<=9;
          const height=nearProp?Math.max(z,a.z+(b.z-a.z)*w+8):z;
          if(env[i]>height)pixels.data[i*4+3]=0;
        }
        ctx.putImageData(pixels,0,0);layer.setAttribute('href',canvas.toDataURL());
      }
      raf=requestAnimationFrame(paint);
    }
    paint(start);
  }

  // 支撑姿势只在同一承重点交替。揭被用旧卧姿的投影，避免起身后把被子带到脚边。
  function supportChange(node,previous){
    const next=node.poseState,old=previous.pose;
    if(!old||!next||old.identity!==next.identity||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const before=!!old.look.covered,after=!!next.look.covered;
    const same=old.slot&&old.slot===next.slot&&old.dir===next.dir&&
      Math.hypot(old.x-next.x,old.y-next.y,old.z-next.z)<.001;
    const rise=old.posture==='lie'&&next.posture==='stand'&&before&&Math.hypot(old.x-next.x,old.y-next.y)<.32;
    if(!same&&!rise||old.posture===next.posture&&before===after||!previous.still||!next.still&&!rise)return;
    const sprite=node.querySelector('.rs-supported,.rs-pixel');
    const [u,v]=iso(old.x,old.y,old.z*ISO.pixelsPerMetre),[x,y]=iso(next.x,next.y,next.z*ISO.pixelsPerMetre);
    const ghost=el('image',{x:u-x-96,y:v-y-96,width:192,height:192,class:'rs-support-change',
      style:'image-rendering:auto','pointer-events':'none'},node);
    ghost.style.filter=sprite.style.filter;
    const open=before&&!after,close=after&&!before,change=old.posture!==next.posture;
    const quilt=open?previous.cover:close?node.cover:null;
    const start=performance.now(),duration=(quilt?240:0)+(change?180:0);
    let raf,last=-1;
    function finish(){
      cancelAnimationFrame(raf);ghost.remove();sprite.style.opacity='';node.finishPose=null;
      if(close)sprite.setAttribute('href',next.still);
    }
    function paint(now){
      if(!node.isConnected||now-start>=duration){finish();return;}
      const elapsed=Math.max(0,now-start),k=Math.floor(elapsed/45);
      if(k!==last){
        last=k;
        const slide=quilt&&(open?elapsed<240:elapsed>=(change?180:0));
        const t=change?Math.max(0,Math.min(1,(elapsed-(open?240:0))/180)):0;
        const w=Math.min(1,(elapsed-(close&&change?180:0))/240);
        ghost.setAttribute('href',slide?quilt(open?1-w:w):previous.still);
        ghost.style.opacity=slide?1:1-t;sprite.style.opacity=slide?0:t;
        if(close&&change&&!slide)sprite.setAttribute('href',node.cover(0));
        else if(close)sprite.setAttribute('href',next.still);
      }
      raf=requestAnimationFrame(paint);
    }
    node.finishPose=finish;paint(start);
  }

  // 只有同一角色在相邻落点间确实站坐切换才补帧。最终场景和交互仍由事务回执决定。
  function seatChange(node,previous){
    const next=node.poseState, old=previous.pose;
    if(!old||!next||old.posture===next.posture||old.identity!==next.identity||
       matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const down=next.posture==='sit',sitting=down?next:old,standing=down?old:next;
    if(sitting.posture!=='sit'||standing.posture!=='stand'||!sitting.slot||
       Math.hypot(sitting.x-standing.x,sitting.y-standing.y)>.24)return;
    const sprite=node.querySelector('.rs-pixel,.rs-supported');
    const layer=el('g',{'class':'rs-seat-change','pointer-events':'none'},node);
    const clip=el('clipPath',{id:'rs-bend-'+uidCounter++,clipPathUnits:'userSpaceOnUse'},layer);
    const cut=el('path',{},clip);
    const temp=el('image',{x:-48,y:-111,width:96,height:128,'clip-path':'url(#'+clip.id+')',
      style:'image-rendering:auto'},layer);
    temp.style.filter=sprite.style.filter;
    const base=iso(next.x,next.y,next.z*ISO.pixelsPerMetre),start=performance.now();
    const levels=[0,.15,.37,.64,.88,1];
    const footEnd=node.foot?.getAttribute('transform');
    let raf,last=-1;
    function finish(){
      cancelAnimationFrame(raf);layer.remove();sprite.style.visibility='';node.finishPose=null;
      if(footEnd)node.foot.setAttribute('transform',footEnd);
    }
    node.finishPose=finish;
    function paint(now){
      if(!node.isConnected||now-start>=300){finish();return;}
      const progress=Math.max(0,(now-start)/300);
      const t=down?progress:1-progress;
      const k=Math.min(5,Math.floor(t*6));
      if(k!==last){
        const dir=k===0?standing.dir:sitting.dir;
        // 握点以坐姿快照的道具对象为键，起身时不能改用新站姿的同名副本。
        temp.setAttribute('href',RoomPixel.bend(dir,next.model,next.look,sitting.props,levels[k],sitting.grip));last=k;
      }
      const w=t*t*(3-2*t),x=standing.x+(sitting.x-standing.x)*w,y=standing.y+(sitting.y-standing.y)*w;
      const [u,v]=iso(x,y,0);
      layer.setAttribute('transform','translate('+(u-base[0])+' '+(v-base[1])+')');
      if(footEnd)node.foot.setAttribute('transform','translate('+u+' '+v+')');
      cut.setAttribute('d',pixelClip(next.boxes,x,y));
      sprite.style.visibility='hidden';
      raf=requestAnimationFrame(paint);
    }
    paint(start);
  }

  function drawOverlayActorsAndDrops(svg, state, pal, mode, callbacks, depthBoxes=[], footprints=null) {
    const layoutItems = (state.layout && Array.isArray(state.layout.items)) ? state.layout.items : [];
    const proj = (nx, ny, nz) => mode === "plan" ? pl(nx, ny) : iso(nx, ny, nz || 0);

    const sources=[...(state.local_lights||[])];
    if(pal.isLightNight)for(const it of layoutItems){
      if(it.kind!=='desk')continue;
      const [x,y]=localFrame(it.sourceItem||it,state.quarter||0).view(.18,.30);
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
        cg.itemId=item.id;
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
      if (a.pixelDir && mode!=='plan'){
        const pose=a.pixelPose;
        if(pose.posture!=='stand'&&pose.contacts?.points){
          const joints=Object.values(pose.contacts.points).map(([x,y,z])=>iso(x,y,z*ISO.pixelsPerMetre));
          if(pose.posture==='lie')return [p[0]-80,p[1]-63,p[0]+80,p[1]+55];
          if(pose.posture==='lean'||pose.posture==='recline')return [p[0]-72,p[1]-96,p[0]+72,p[1]+42];
          const xs=joints.map(t=>t[0]),ys=joints.map(t=>t[1]);
          return [Math.min(p[0],...xs)-18,Math.min(p[1],...ys)-23,
            Math.max(p[0],...xs)+18,Math.max(p[1],...ys)+6];
        }
        return [p[0]-40,p[1]-105,p[0]+40,p[1]+6];
      }
      const off = (a.standee_url && a.standee_offset) ? a.standee_offset : null;
      const sc = off ? Math.max(0.65, Math.min(1.45, Number(off.scale || 1))) : 1;
      if (mode !== "plan" && a.standee_url) {
        const x = p[0] + Number(off?.offset_x || 0), y = p[1] + Number(off?.offset_y || 0) + 6;
        return [x - 38 * sc, y - 96 * sc, x + 38 * sc, y];
      }
      return [p[0] - 18, p[1] - 42, p[0] + 18, p[1] + 6];
    });
    // 标签上移后还可能碰到另一张标签。沿原横坐标逐层避让，顶端空间不足时试下方。
    function labelY(x,y,w,rects){
      const column=rects.filter(r=>x<r[2]+2&&x+w>r[0]-2);
      for(const up of [true,false]){
        let t=Math.max(12,Math.min(508,y));
        while(t>=12&&t<=508){
          const hit=column.find(r=>t<r[3]+2&&t+22>r[1]);
          if(!hit)return t;
          t=up?Math.floor(hit[1])-23:Math.ceil(hit[3])+3;
        }
      }
      return y;
    }
    if (mode !== "plan") {
      for (const label of svg.querySelectorAll(".rs-item-label")) {
        const box = label.querySelector("rect");
        if (!box) continue;
        const x = +box.getAttribute("x"), y = +box.getAttribute("y"), w = +box.getAttribute("width");
        const top = labelY(x,y,w,obstacles);
        if (top !== y) label.setAttribute("transform", "translate(0," + (top - y) + ")");
        obstacles.push([x, top, x + w, top + 20]);
      }
    }
    const labels=[];
    // 与初次绘制共用避让规则；只在坐标变化时更新标签，不重新测量 DOM。
    function placeLabels(){
      const taken=obstacles.slice();
      for(const row of labels){
        const {lg,tw,th,cands,x,y}=row;
        let best=Infinity,chosen;
        for(const [dx,dy] of cands){
          const l=x+dx-tw/2,r=l+tw,t=y+dy,b=t+th;
          let score=mode!=='plan' && (l<68||r>752||t<12||b>528) ? 1e6 : 0;
          for(const [x0,y0,x1,y1] of taken){
            score+=Math.max(0,Math.min(r+2,x1)-Math.max(l-2,x0))*Math.max(0,Math.min(b+2,y1)-Math.max(t-2,y0));
          }
          if(score<best){best=score;chosen=[l,t,r,b];}
          if(!score)break;
        }
        taken.push(chosen);
        const shift='translate('+(chosen[0]+tw/2-lg.origin[0])+' '+(chosen[1]-lg.origin[1])+')';
        if(shift!==row.shift){lg.setAttribute('transform',shift);row.shift=shift;}
      }
    }
    const bodyBounds=new Map(occs.map((a,i)=>[a.id,obstacles[i]]));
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
      // 光圈和阴影属于地面，不在人物图层盖住前景柜体和桌面。
      const foot=footprints && a.anchor ? el('g',{'data-foot':a.id},footprints) : ag;
      if(foot!==ag){
        ag.foot=foot;
        const [u,v]=iso(a.anchor.x,a.anchor.y,0);
        foot.setAttribute('transform','translate('+u+' '+v+')');
      }
      const standing=a.pixelDir&&mode!=='plan'&&a.pixelPose?.posture==='stand';
      if(standing){
        // 阴影贴近鞋底，避免脚下出现悬空的深色圆盘。
        el('ellipse',{cx:0,cy:-1,rx:15,ry:5,fill:pal.shadow,opacity:.42},foot);
        el('ellipse',{cx:0,cy:-1.5,rx:10,ry:3,fill:pal.shadow,opacity:.64},foot);
      }else{
        const wide=!a.pixelDir&&a.standee_url;
        el('ellipse',{cx:0,cy:3,rx:wide?20:13.5,ry:wide?8:6,fill:pal.shadow},foot);
      }
      if (a.bound) {
        el("ellipse", { cx: 0, cy: 2, rx: 17, ry: 8, fill: "none", stroke: pal.danger, "stroke-width": 1.6, "stroke-dasharray": "4 2" }, foot);
      }
      if (a.is_me) {
        el("ellipse", { cx: 0, cy: standing?-1:2, rx: 16.5, ry: standing?6:7.8, fill: "none", stroke: pal.accent, "stroke-width": 1.4, opacity: standing ? .48:.78 }, foot);
      }

      if (!a.pixelDir && a.handheld?.length && (!a.standee_url || mode === "plan")) {
        const icon = el("rect", {x:9, y:-19, width:13, height:10, rx:2, fill:"#456586", stroke:"#fff"}, ag);
        el("title", {}, icon).textContent = a.handheld.join("、");
      }
      if(a.pixelDir&&mode!=='plan'){
        const pose=a.pixelPose,look=pose.appearance||{},props=pose.contacts?.props||[];
        // 交接只比较可见穿搭，站坐切换还要确认手持物未变。
        const costume=[a.pixelModel,look.layers,look.visuals,look.hair_style,look.hair_color];
        ag.poseState={x:a.anchor.x,y:a.anchor.y,z:pose.anchor[2],posture:pose.posture,dir:a.pixelDir,
          slot:pose.location?.furniture_id,model:a.pixelModel,look,props,boxes:depthBoxes,
          palms:{},grip:RoomPixel.seatedGrip(a,iso,ISO),
          costume:JSON.stringify(costume),identity:JSON.stringify([...costume,props])};
        if(pose.posture==='sit')for(const side of ['left','right']){
          const [x,y,z]=pose.contacts.points[side+'_palm'],[u,v]=iso(x,y,z*ISO.pixelsPerMetre);
          ag.poseState.palms[side]=[48+u-sp[0],111+v-sp[1]];
        }
        ag.withoutProp=prop=>{
          const rest=props.filter(item=>item!==prop);
          if(pose.posture==='stand')return RoomPixel.withProps(
            RoomPixel.frame(ag.poseState.dir,'holding',0,a.pixelModel,look),rest,a.pixelModel,look,prop);
          const pixelPose={...pose,contacts:{...pose.contacts,props:rest}};
          return RoomPixel.supported({...a,pixelPose},depthBoxes,iso,ISO,furnitureDepth);
        };
      }
      let labelTopOffset = -58;
      if (a.pixelDir && a.pixelPose.posture!=="stand" && mode!=="plan"){
        labelTopOffset=-92;
        // 兼容没有独立琴凳的旧房间；临时座面在琴体之后参与遮挡。
        if(a.pixelPose.map_kind==='piano' && footprints){
          const [x,y]=a.pixelPose.anchor;
          drawIsoBox(footprints,x-.029,y-.029,x+.029,y+.029,0,24.5,
            {top:pal.pianoTop,left:pal.pianoLeft,right:pal.pianoRight},pal);
        }
        const url=RoomPixel.stillFrame(a,depthBoxes,iso,ISO,furnitureDepth);
        ag.poseState.still=url;
        if(a.pixelPose.appearance?.covered){
          ag.cover=covered=>RoomPixel.supported({...a,pixelPose:{...a.pixelPose,
            appearance:{...a.pixelPose.appearance,covered}}},depthBoxes,iso,ISO,furnitureDepth);
        }
        const reading=a.pixelPose.appearance?.reading;
        if(reading){
          ag.reading=reading;
          ag.turnLeaf=leaf=>RoomPixel.stillFrame(a,depthBoxes,iso,ISO,furnitureDepth,leaf);
        }
        const seated=el("image",{href:url,x:-96,y:-96,width:192,height:192,class:"rs-supported",
          style:"image-rendering:auto","pointer-events":"none"},ag);
        let hx, hy, hw, hh;
        if(a.pixelPose.posture==='lie' && a.pixelPose.contacts?.points){
          const jpts=Object.values(a.pixelPose.contacts.points).map(([x,y,z])=>iso(x,y,z*ISO.pixelsPerMetre));
          const xs=jpts.map(t=>t[0]), ys=jpts.map(t=>t[1]);
          const x0=Math.min(...xs)-14, x1=Math.max(...xs)+14, y0=Math.min(...ys)-14, y1=Math.max(...ys)+14;
          hx=x0-sp[0]; hy=y0-sp[1]; hw=Math.max(28,x1-x0); hh=Math.max(28,y1-y0);
        }else{
          const bb=bodyBounds.get(a.id);
          hx=bb[0]-sp[0]; hy=bb[1]-sp[1]; hw=Math.max(28,bb[2]-bb[0]); hh=Math.max(28,bb[3]-bb[1]);
        }
        el("rect",{class:"rs-actor-hit",x:hx.toFixed(1),y:hy.toFixed(1),width:hw.toFixed(1),height:hh.toFixed(1),
          fill:"transparent","pointer-events":"all"},ag);
        illuminate(seated,a.anchor.x,a.anchor.y);
        if(RoomPixel.resting(a)&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
          const inhale=RoomPixel.stillFrame(a,depthBoxes,iso,ISO,furnitureDepth,0,'inhale');
          let up=false;
          setTimeout(function breathe(){
            if(!seated.isConnected)return;
            if(!document.hidden){up=!up;seated.setAttribute('href',up?inhale:url);}
            setTimeout(breathe,up?1600:2300);
          },1900);
        }else if(a.pixelPose.appearance?.playing && a.pixelPose.contacts?.working?.length===2 &&
           !matchMedia('(prefers-reduced-motion: reduce)').matches){
          // 两个交替抬腕帧仅在落座时生成，页面重绘或关闭后终止旧回调。
          const [left,right]=['left','right'].map(side=>RoomPixel.stillFrame(a,depthBoxes,iso,ISO,furnitureDepth,0,side));
          const frames=[url,left,url,right];let step=0;
          setTimeout(function play(){
            if(!seated.isConnected)return;
            if(!document.hidden)seated.setAttribute('href',frames[++step%4]);
            setTimeout(play,230);
          },230);
        }else if(a.pixelPose.posture==='sit'&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
          // 错开眨眼，首次需要时再构建两张待机帧。不抢占翻页、递交或起身动画。
          const variants={},delay=2700+Array.from(a.id).reduce((n,c)=>(n*31+c.charCodeAt(0))%1300,0);
          let step=0;
          setTimeout(function idle(){
            if(!seated.isConnected)return;
            if(document.hidden||ag.finishPose){setTimeout(idle,900);return;}
            const key=['sway','','blink',''][step];
            seated.setAttribute('href',key?(variants[key]??=RoomPixel.stillFrame(a,depthBoxes,iso,ISO,furnitureDepth,0,key)):url);
            step=(step+1)%4;setTimeout(idle,[delay,590,1270,110][step]);
          },delay);
        }
      } else if (a.pixelDir && mode !== "plan") {
        labelTopOffset=-114;
        const sprite=el("image",{class:"rs-pixel",x:-48,y:-111,width:96,height:128,
          style:"image-rendering:auto", "pointer-events":"none"},ag);
        el("rect",{class:"rs-actor-hit",x:-16,y:-101,width:32,height:104,
          fill:"transparent","pointer-events":"all"},ag);
        const id='rs-pixel-'+uidCounter++;
        const clip=el("clipPath",{id,clipPathUnits:'userSpaceOnUse'},defsNode);
        let outline=pixelClip(depthBoxes,a.anchor.x,a.anchor.y);
        const cut=el("path",{d:outline},clip);
        sprite.setAttribute("clip-path","url(#"+id+")");
        const props=a.pixelPose.contacts?.props||[];
        illuminate(sprite,a.anchor.x,a.anchor.y);
        let cancel=RoomPixel.play(sprite,a.pixelDir,false,a.pixelModel,props,a.pixelPose.appearance);
        let last=a.pixelDir+'false',px=a.anchor.x,py=a.anchor.y;
        ag.updatePixel=(x,y,dir,moving)=>{
          if(ag.finishPose)ag.finishPose();
          Object.assign(ag.poseState,{x,y,dir});
          illuminate(sprite,x,y);
          const next=pixelClip(depthBoxes,x,y);
          if(outline!==next){outline=next;cut.setAttribute("d",outline);}
          if(moving){
            if(cancel){
              cancel();cancel=null;
              RoomPixel.travel(sprite,dir,a.pixelModel,props,a.pixelPose.appearance,px,py);
            }
            RoomPixel.travel(sprite,dir,a.pixelModel,props,a.pixelPose.appearance,x,y);
          }else if(last!==dir+moving){
            cancel?.();
            cancel=RoomPixel.play(sprite,dir,false,a.pixelModel,props,a.pixelPose.appearance);
          }
          last=dir+moving;px=x;py=y;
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
        let parent = ag;
        if(a.anchor && off.depth_v1 && depthBoxes.length){
          const clipId = 'rs-depth-' + (uidCounter++);
          const cp = el('clipPath', {id:clipId, clipPathUnits:'userSpaceOnUse'}, defsNode);
          const cut=el('path',{transform:'translate('+(ox-sw*.5)+' '+(oy-sh+6)+') scale('+(sc/1.5)+')'},cp);
          parent=el('g',{class:'rs-depth-mask'},ag);
          let previous=null;
          ag.moveMask=(x,y,p)=>{
            const mask=standeeMask(depthBoxes,{...a,anchor:{x,y}},p,sc);
            if(mask===previous)return;
            previous=mask;
            if(mask)cut.setAttribute('d',mask);
            parent.setAttribute('clip-path',mask?'url(#'+clipId+')':'none');
          };
          ag.moveMask(a.anchor.x,a.anchor.y,sp);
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
      } else if (showPinAvatar && !a.is_me && a.id!=='user' && a.avatar_url) {
        // 回退到圆形 Q 版小头像立牌
        const clipId = `rs-av-${hashStr(a.id + "|" + mode)}-${Math.round(Math.random() * 99999)}`;
        const cp = el("clipPath", { id: clipId }, defsNode);
        el("circle", { cx: 0, cy: -28.5, r: 16.5 }, cp);
        el("path", { d: "M -6 1 L 0 -12 L 6 1 Z", fill: col, stroke: pal.card, "stroke-width": 1.1 }, ag);
        el("circle", { cx: 0, cy: -28.5, r: 18, fill: pal.card, stroke: col, "stroke-width": 2.3 }, ag);
        const avatar=el("image", {
          href: a.avatar_url,
          x: -16.5, y: -45, width: 33, height: 33,
          preserveAspectRatio: "xMidYMid slice",
          "clip-path": `url(#${clipId})`,
        }, ag);
        avatar.addEventListener('error',()=>avatar.remove(),{once:true});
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
      const tagTxt = a.name || (a.is_me ? "我" : "?");
      const tw = Math.max(30, Math.round(textPixelWidth(tagTxt, 10) + 14));
      const th = 16;
      const cands = [
        [0, Math.max(10,bodyBounds.get(a.id)[3]-sp[1]+4)],
        [0, labelTopOffset],
        [tw * 0.5 + 18, -24],
        [-(tw * 0.5 + 18), -24],
        [0, 28],
        [0, labelTopOffset - 20],
        ...Array.from({length:Math.min(occs.length,6)},(_,i)=>[0,48+20*i]),
        [tw*.5+44,-24],[-tw*.5-44,-24],
      ];
      const lx=sp[0], ly=sp[1];
      const lg = el('g',{class:'rs-actor-label','data-actor-id':a.id},labelLayer);
      const label={lg,tw,th,cands,x:lx,y:ly,body:bodyBounds.get(a.id)};
      labels.push(label);
      ag.positionLabel=(u,v)=>{
        const du=u-label.x,dv=v-label.y;
        label.x=u;label.y=v;
        label.body[0]+=du;label.body[2]+=du;label.body[1]+=dv;label.body[3]+=dv;
        placeLabels();
      };
      lg.origin=[lx,ly];
      lg.setAttribute("aria-label",tagTxt);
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
    placeLabels();
  }

  function findHotspotForItem(it, state) {
    const hsList = (state && Array.isArray(state.hotspots)) ? state.hotspots : [];
    const hit = hsList.find(h => h.id === it.token);
    if (hit) return {...hit, furniture_id:it.id};
    return {
      kind: "facility",
      id: it.token, furniture_id:it.id,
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
    svg.setAttribute("viewBox", viewport.join(" "));
    drawIsoShell(svg, pal, state);
    const beamLayer = el("g", { class: "rs-beams", style: "pointer-events:none" }, svg);
    const items = (state.layout && Array.isArray(state.layout.items)) ? state.layout.items : [];

    // 地垫和光斑在地板上。前沿门套、窗台和告示牌则必须盖住远处家具。
    const depthBoxes=[], floorFurn=[], back=[], front=[];
    for(const it of items){
      if(!['door','window','board'].includes(it.kind)){
        floorFurn.push(it);
        continue;
      }
      if(it.kind==='window')drawBeam(beamLayer,it,state.quarter||0,idPrefix);
      const edge=opening(it);
      if(it.kind==='door'){
        const {a,c,strip,span}=edge,pad=span*.08;
        el('polygon',{points:strip(a,c,.032,.113,.8),fill:pal.rugBorder,opacity:.86},beamLayer);
        el('polygon',{points:strip(a+pad,c-pad,.044,.101,1),fill:pal.rugFill,
          stroke:pal.whiteTop,'stroke-width':.8,'stroke-dasharray':'2 2'},beamLayer);
      }
      (edge.front?front:back).push(it);
    }
    function openings(layer,list,cut){
      for(const it of list){
        const g=el('g',{class:'rs-item',tabindex:'0','data-token':it.token},layer);
        if(cut)g._depthBoxes=depthBoxes;
        if(it.kind==='door')drawDoorIso(g,it,pal,state);
        else if(it.kind==='window')drawWindowIso(g,it,pal,light,idPrefix);
        else if(cut)drawCutBoard(g,it,pal);
        else drawFurnitureIso(g,it,pal,state,idPrefix);
        bindItemEvents(g,it,state,callbacks);
      }
    }
    openings(el('g',{class:'rs-wall-openings'},svg),back,false);
    // 按平面占地关系排序，避免狭长物件仅因中心点靠后而盖住前景。
    const footprint=it=>{
      const b=boundsOf(it);
      return {it,bounds:[b.x0,b.x1,b.y0,b.y1,0,1]};
    };
    const order=items=>depthOrder(items.map(footprint)).map(row=>row.it);
    const shadows=el('g',{class:'rs-floor-shadows','pointer-events':'none'},svg);
    const footprints=el('g',{class:'rs-footprints','pointer-events':'none'},svg);
    const furnLayer = el('g', { class: 'rs-furniture' }, svg);
    for (const it of order(floorFurn)) {
      const g = el('g', { class: 'rs-item', tabindex: '0', 'data-token': it.token }, furnLayer);
      g._shadows=shadows;
      if (it.space?.material !== 'glass') g._depthBoxes = depthBoxes;
      drawFurnitureIso(g,it.sourceItem||it,pal,state,idPrefix,furnitureView(state.quarter||0));
      if (state.highlight_token && (it.token === state.highlight_token || it.label === state.highlight_token)) {
        const b = boundsOf(it);
        el("polygon", {
          points: pts([iso(b.x0 - 0.02, b.y0 - 0.02, 2), iso(b.x1 + 0.02, b.y0 - 0.02, 2), iso(b.x1 + 0.02, b.y1 + 0.02, 2), iso(b.x0 - 0.02, b.y1 + 0.02, 2)]),
          fill: "rgba(255,96,96,0.16)", stroke: "#e5484d", "stroke-width": 2.4, "stroke-dasharray": "6 3",
        }, g);
      }
      bindItemEvents(g, it, state, callbacks);
    }

    openings(el('g',{class:'rs-cut-openings'},svg),order(front),true);

    // 统一给地面、墙壁和家具着色，避免夜间仍有白墙或灯晕溢到房间外。
    const shadeLayer=el('g',{class:'rs-lighting-wash','pointer-events':'none'},svg);
    const contour=pts([iso(0,0,ISO.wallH),iso(1,0,ISO.wallH),iso(1,0,0),
      iso(1,1,0),iso(0,1,0),iso(0,1,ISO.wallH)]);
    const night=pal.isCeilingOn?'rgba(45,40,62,.11)':pal.isLightNight?'rgba(15,25,57,.36)':'rgba(13,24,53,.49)';
    const tone={dawn:'rgba(255,192,138,.11)',dusk:'rgba(128,65,71,.17)',night}[light];
    if(tone)el('polygon',{points:contour,fill:tone,class:'rs-ambience'},shadeLayer);
    if(pal.isCeilingOn){
      el('polygon',{points:contour,fill:'url(#'+idPrefix+'-ceiling)'},shadeLayer);
    }else if(pal.isLightNight || state.local_lights?.length){
      const id=idPrefix+'-interior';
      const cp=el('clipPath',{id},el('defs',{},shadeLayer));
      el('polygon',{points:contour},cp);
      const pool=el('g',{'clip-path':'url(#'+id+')'},shadeLayer);
      const sources=[...(state.local_lights||[])];
      if(pal.isLightNight)for(const desk of floorFurn.filter(it=>it.kind==='desk')){
        const [x,y]=localFrame(desk.sourceItem||desk,state.quarter||0).view(.18,.30);
        sources.push({x,y,z:1.03,level:3});
      }
      for(const p of sources){
        const [cx,cy]=iso(p.x,p.y,(p.z||0)*ISO.pixelsPerMetre);
        el('ellipse',{cx,cy,rx:122,ry:84,fill:'url(#'+idPrefix+'-lamp)',
          opacity:(light==='night' ? .68 : .26)*Math.min(1,(p.level??2)/3)},pool);
      }
    }

    drawOverlayActorsAndDrops(svg, state, pal, "iso", callbacks, depthBoxes, footprints);
  }

  let uidCounter = 1;
  return {
    iso, viewport, findHotspotForItem,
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
      node.positionLabel?.(u,v);
      node.foot?.setAttribute('transform','translate('+u+' '+((x+y)*ISO.hh+ISO.oy)+')');
      node.moveMask?.(x,y,[u,v]);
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

      const motion=mode==='iso'&&state.furniture_art?furnitureSnapshot(state):null;
      const sig = JSON.stringify([
        mode, q, light, state.lamp_mode || "off", state.show_pin_avatar !== false, state.highlight_token || "",
        state.colors, state.room.id, state.room.locked_inside,
        state.layout, state.occupants, state.doors, state.listening_door, state.speaking_door,
        (state.desk_items || []).length,
        state.cabinet && state.cabinet.layers ? [
          (state.cabinet.layers.top || []).length,
          (state.cabinet.layers.middle || []).length,
          (state.cabinet.layers.bottom || []).length,
        ] : [],
        state.dropped_clothing, state.local_lights, state.scene_objects, motion?.sig,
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

      const previousMotion=svg.furnitureMotion;
      svg.furnitureMotion=motion;
      const previousItems=svg.itemSnapshot;
      svg.itemSnapshot=mode==='iso'&&state.scene_objects?itemSnapshot(state):null;
      // 旧回执不能降低动画修订基线，否则同一次拿取会在下一帧重放。
      if(svg.itemSnapshot&&previousItems&&container.dataset.rsRoom===state.room.id&&
         svg.itemSnapshot.revision<previousItems.revision)svg.itemSnapshot=previousItems;
      const prevActors = new Map();
      svg.querySelectorAll("g.rs-actor[data-actor-id]").forEach(node => {
        prevActors.set(node.getAttribute("data-actor-id"), {transform:node.style.transform,
          pose:node.poseState,reading:node.reading,still:node.poseState?.still,cover:node.cover});
        node.finishPose?.();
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

      if(motion){
        svg.playFurniture=id=>playFurniture(svg,state,id);
        if(sameRoom && previousMotion)reactFurniture(svg,state,previousMotion,motion);
      }else svg.playFurniture=null;
      if (sameRoom && prevActors.size > 0) {
        svg.querySelectorAll("g.rs-actor[data-actor-id]").forEach(node => {
          const aid = node.getAttribute("data-actor-id");
          const previous=prevActors.get(aid), oldT=previous?.transform;
          const newT = node.style.transform;
          const [book,page]=node.reading||[];
          if(book&&previous?.reading?.[0]===book&&previous.reading[1]+1===page&&
             !matchMedia('(prefers-reduced-motion: reduce)').matches){
            const sprite=node.querySelector('.rs-supported'),rest=sprite.getAttribute('href');
            const first=node.turnLeaf(1),second=node.turnLeaf(2);
            sprite.setAttribute('href',first);
            setTimeout(()=>{if(sprite.isConnected)sprite.setAttribute('href',second)},130);
            setTimeout(()=>{if(sprite.isConnected)sprite.setAttribute('href',rest)},280);
          }
          if (previous?.pose && node.poseState){
            supportChange(node,previous);
            if(!node.finishPose)seatChange(node,previous);
          }else if (!node.updatePixel && oldT && newT && oldT !== newT) {
            node.style.transition = "none";
            node.style.transform = oldT;
            node.getBoundingClientRect();
            node.style.transition = "";
            node.style.transform = newT;
          }
        });
        if(svg.itemSnapshot&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
          for(const [from,to] of exchanges(previousItems,svg.itemSnapshot))
            animateExchange(svg,state,prevActors,from,to);
        }
      }
    },
  };
  }
  const projections = new Map([4,5.2,7.8,10.4].map(side=>[side,scaledScene(side)]));
  const sceneFor = side => projections.get(side) || projections.get(5.2);
  window.RoomScene = {
    ...sceneFor(5.2),
    forSize: sceneFor,
    move(container, ...args) { sceneFor(Number(container.dataset.roomM)).move(container, ...args); },
    render(container, state, options) {
      if(!container || !state)return;
      const side = state.layout?.room_m || 5.2;
      container.dataset.roomM = String(side);
      sceneFor(side).render(container,state,options);
    },
  };
})();
""".replace("__ROOM_PROJECTION__", json.dumps(ISO))
