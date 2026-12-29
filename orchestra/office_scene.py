"""P15 复用 OIT 小屋（平面图与 2.5D 等距剖面图）并提供 Orchestra 通用默认办公室。"""
import copy
import json
from pathlib import Path

from comm.room_space import ISO, map_layout
from pages.room_pixel import PIXEL_JS
from pages.room_scene import SCENE_CSS, SCENE_JS, VIEW_JS

GENERIC_OFFICE_ID = "office"
GENERIC_OFFICE_NAME = "通用办公室"

# 通用办公室标准布局（0..1 归一化坐标，无重叠，适配 OIT drawPlanScene 与 drawIsoScene）
_RAW_GENERIC_OFFICE_ITEMS = [
    {"id": "fac_window", "token": "[落地窗]", "label": "落地窗", "kind": "window", "action": "window",
     "x": 0.41, "y": 0.00, "w": 0.34, "h": 0.06, "rot": 0, "wall": "north"},
    {"id": "fac_board", "token": "[任务白板]", "label": "任务白板", "kind": "board", "action": "board",
     "x": 0.78, "y": 0.00, "w": 0.24, "h": 0.04, "rot": 0, "wall": "north"},
    {"id": "fac_cabinet", "token": "[资料柜]", "label": "资料柜", "kind": "cabinet", "action": "cabinet",
     "x": 0.13, "y": 0.075, "w": 0.16, "h": 0.11, "rot": 0, "wall": "north"},
    {"id": "fac_desk", "token": "[办公桌]", "label": "办公桌", "kind": "desk", "action": "desk",
     "x": 0.42, "y": 0.09, "w": 0.28, "h": 0.13, "rot": 0, "wall": "north"},
    {"id": "fac_chair_main", "token": "[办公椅]", "label": "办公椅", "kind": "chair", "action": "seat",
     "x": 0.42, "y": 0.225, "w": 0.095, "h": 0.095, "rot": 180, "wall": ""},
    {"id": "fac_sofa", "token": "[会客沙发]", "label": "会客沙发", "kind": "sofa", "action": "seat",
     "x": 0.78, "y": 0.21, "w": 0.30, "h": 0.14, "rot": 0, "wall": ""},
    {"id": "fac_bookshelf", "token": "[文档书架]", "label": "文档书架", "kind": "bookshelf", "action": "bookshelf",
     "x": 0.06, "y": 0.31, "w": 0.105, "h": 0.24, "rot": 90, "wall": "west"},
    {"id": "fac_wardrobe", "token": "[档案柜]", "label": "档案柜", "kind": "wardrobe", "action": "cabinet",
     "x": 0.065, "y": 0.59, "w": 0.11, "h": 0.20, "rot": 90, "wall": "west"},
    {"id": "fac_door", "token": "[入口门]", "label": "入口门", "kind": "door", "action": "door",
     "x": 0.00, "y": 0.855, "w": 0.06, "h": 0.16, "rot": 90, "wall": "west"},
    {"id": "fac_table", "token": "[协作圆桌]", "label": "协作圆桌", "kind": "table", "action": "table",
     "x": 0.54, "y": 0.61, "w": 0.19, "h": 0.14, "rot": 0, "wall": ""},
    {"id": "fac_chair_guest", "token": "[客座椅]", "label": "客座椅", "kind": "chair", "action": "seat",
     "x": 0.71, "y": 0.61, "w": 0.095, "h": 0.095, "rot": 90, "wall": ""},
]

GENERIC_OFFICE_LAYOUT = map_layout({
    "version": 1,
    "ratio": 1.32,
    "style": "study",
    "floor_tone": "wood",
    "items": copy.deepcopy(_RAW_GENERIC_OFFICE_ITEMS),
})

THEME_PALETTES = {
    "jade": {"name": "orch_jade", "bg": "#f6f8f5", "bg_card": "#ffffff", "accent": "#156351",
             "text": "#193e39", "text_dim": "#5f776d", "border": "#cfe0d7"},
    "blue": {"name": "orch_blue", "bg": "#f3f7fb", "bg_card": "#ffffff", "accent": "#2f6c99",
             "text": "#1a364d", "text_dim": "#577087", "border": "#c5d7e8"},
    "gold": {"name": "orch_gold", "bg": "#fbf8f0", "bg_card": "#ffffff", "accent": "#9e6f20",
             "text": "#4a3715", "text_dim": "#7d6840", "border": "#e3d4b4"},
    "rose": {"name": "orch_rose", "bg": "#fbf4f6", "bg_card": "#ffffff", "accent": "#a64d63",
             "text": "#4a232e", "text_dim": "#825a66", "border": "#e4c8d0"},
    "violet": {"name": "orch_violet", "bg": "#f7f4fb", "bg_card": "#ffffff", "accent": "#6f509c",
               "text": "#32224a", "text_dim": "#6d5b87", "border": "#d6c9e8"},
    "slate": {"name": "orch_slate", "bg": "#f4f6f7", "bg_card": "#ffffff", "accent": "#455d69",
              "text": "#24333b", "text_dim": "#5a6c75", "border": "#cad4d9"},
}


def load_oit_room_layout(folder, room_id="my_home"):
    """只读读取 OIT 小屋布局；不存在或读取失败时静默回退到通用办公室。"""
    try:
        path = Path(folder).parent / "rooms.json"
        if path.is_file():
            data = json.loads(path.read_text("utf-8"))
            raw = (data.get("rooms") or {}).get(room_id)
            if isinstance(raw, dict) and isinstance(raw.get("layout"), dict) and raw["layout"].get("items"):
                return map_layout(copy.deepcopy(raw["layout"]))
    except Exception:
        pass
    return copy.deepcopy(GENERIC_OFFICE_LAYOUT)


def office_layout(preset=GENERIC_OFFICE_ID, folder=None):
    """返回房间对应的空间布局；新建与未指定房间默认使用通用办公室。"""
    if preset == "oit_home" and folder is not None:
        return load_oit_room_layout(folder, "my_home")
    if preset == "oit_lounge" and folder is not None:
        return load_oit_room_layout(folder, "lounge")
    return copy.deepcopy(GENERIC_OFFICE_LAYOUT)


def css_bundle():
    """注入 OIT 小屋 SVG 样式并绑定 Orchestra 主题变量与工作态样式。"""
    bridge_css = """
.officeSceneHost {
  --bg: var(--canvas-bg);
  --bg-card: #ffffff;
  --text: var(--theme-ink);
  --text-dim: var(--theme-muted);
  --accent: var(--theme-main);
  --border: var(--theme-line);
  --gold: #b07e2f;
  --danger: #dc2626;
}
[data-work] .rs-actor-labels, [data-work] .rs-mode-chip { display: none; }
"""
    return bridge_css + "\n" + SCENE_CSS


_OFFICE_SHARED_JS = r"""
function officeDaylight(now=new Date()) {
  const h = now.getHours();
  if (h >= 5 && h <= 7) return 'dawn';
  if (h >= 8 && h <= 16) return 'day';
  if (h >= 17 && h <= 19) return 'dusk';
  return 'night';
}

const OFFICE_ACTIVITIES = {
  idle: '空闲',
  thinking: '思考中',
  tool: '操作中',
  dispatching: '分派中',
  waiting_sub: '等待协作',
  review: '审核中',
  waiting_user: '等你确认',
  error: '异常',
  waiting: '等待中',
};

// 两套投影共用同一组无文字图形。等待与异常比普通工作醒目。
function officeSignal(parent, kind, x, y, urgent = kind === 'waiting_user' || kind === 'error') {
  const marks = {
    thinking: ['#386479','M-5 0h.1 M0 0h.1 M5 0h.1'],
    tool: ['#206565','M-5 -3h10v6h-10z M-2 0h4'],
    dispatching: ['#23658e','M-5 -4l5 4-5 4 M1 -4l5 4-5 4'],
    review: ['#7051a4','M-5 0l3 3 7-7'],
    waiting_sub: ['#37677b','M-4 -5h8l-8 10h8z'],
    waiting_user: ['#b55604','M-3 -3a3.2 3.2 0 1 1 5 3L0 2 M0 5h.1'],
    error: ['#b82d44','M0 -5v6 M0 5h.1'],
    waiting: ['#53657a','M0 -5v5l4 2'],
  };
  const mark = marks[kind];
  if (!mark) return;
  const add = (tag, attrs) => {
    const node = document.createElementNS(parent.namespaceURI,tag);
    for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
    parent.append(node);
    return node;
  };
  add('circle',{cx:x,cy:y,r:urgent?13:9,fill:urgent && kind!=='error'?'#ae5008':mark[0],stroke:urgent?'#fff1b2':'#e1ecf5','stroke-width':urgent?2.5:1});
  add('path',{d:mark[1],transform:'translate('+x+' '+y+') scale('+(urgent?1.4:1)+')',fill:'none',
    stroke:'white','stroke-width':2,'stroke-linecap':'round','stroke-linejoin':'round'});
}
"""

_OFFICE_ADAPTER_JS = r"""
window.OrchestraOffice = (() => {
  const GENERIC_LAYOUT = __GENERIC_LAYOUT__;
  const PALETTES = __THEME_PALETTES__;
  const STATE_LABELS = OFFICE_ACTIVITIES;
  function personaModel(room) {
    const id = String(room?.persona || '').trim().toLowerCase();
    return ['claudia','charlotte','gemina'].includes(id) ? id : 'user';
  }

  const portraits = new Map();
  function avatar(room) {
    const model = personaModel(room);
    const pin = RoomPixel.pinAvatar(model);
    if (pin) return pin;
    // 未安装头像图集时从同一角色的正面帧裁切，避免依赖外部资源。
    if (!portraits.has(model)) {
      const tile = document.createElement('canvas');
      tile.width = tile.height = 52;
      tile.getContext('2d').drawImage(RoomPixel.frame('s','idle',0,model,{}).canvas,22,6,52,52,0,0,52,52);
      portraits.set(model,tile.toDataURL());
    }
    return portraits.get(model);
  }

  function actorAnchorForState(kind, isMain) {
    if (isMain) return { x: 0.54, y: 0.61, z: 4 };
    if (kind === 'dispatching' || kind === 'waiting_user' || kind === 'waiting_sub' || kind === 'waiting') {
      return { x: 0.16, y: 0.78, z: 4 };
    }
    if (kind === 'thinking' || kind === 'tool' || kind === 'review' || kind === 'error') {
      return { x: 0.42, y: 0.24, z: 4 };
    }
    return { x: 0.68, y: 0.30, z: 4 };
  }

  function buildState(roomObj, roomState, themeKey, layoutOverride = null) {
    const kind = roomState?.work_state || roomState?.kind || 'idle';
    const isMain = roomObj?.id === 'main';
    const basePal = PALETTES[themeKey] || PALETTES.jade;
    const stateAccent = {
      review: '#7c4dff', waiting_user: '#d97706', error: '#dc2626',
      dispatching: '#2f6c99', tool: '#2563eb', waiting_sub: '#0f766e',
    }[kind];
    const pal = stateAccent ? { ...basePal, accent: stateAccent } : basePal;
    const layout = layoutOverride || GENERIC_LAYOUT;
    const active = kind !== 'idle';
    const opLabel = STATE_LABELS[kind] || '';
    const waitBadge = roomState?.progress || '';
    const actorName = roomObj?.name || '工位';
    const deskItems = active || (roomState?.artifacts_count > 0) ? [{ id: 'task_doc', name: roomState?.task_title || '在办工作' }] : [];
    const occ = {
      id: roomObj?.id || 'worker',
      name: actorName,
      is_me: isMain,
      anchor: actorAnchorForState(kind, isMain),
      position: roomState?.task_title || '',
      activity: !active ? '' : waitBadge ? opLabel + ' · ' + waitBadge : opLabel,
    };
    const hasMem = !!(roomObj?.memory || roomObj?.auto_work_memory || roomObj?.auto_persona_memory);
    return {
      room: {
        id: roomObj?.id || 'office',
        name: roomObj?.name || '通用办公室',
        locked_inside: !!(roomObj?.paused || kind === 'error'),
      },
      colors: { ...pal, accent: pal.accent, danger: '#dc2626' },
      layout,
      lamp_mode: kind === 'idle' ? 'off' : 'lamp',
      show_pin_avatar: !!roomObj?.persona,
      highlight_token: kind === 'waiting_sub' || kind === 'review' ? '[任务白板]' : (kind === 'tool' ? '[办公桌]' : ''),
      doors: [{ locked: !!(roomObj?.paused || kind === 'error'), listening: kind === 'waiting_user', speaking: kind === 'dispatching' }],
      listening_door: kind === 'waiting_user',
      speaking_door: kind === 'dispatching',
      desk_items: deskItems,
      cabinet: { layers: { top: active ? ['在办'] : [], middle: hasMem ? ['记忆'] : [], bottom: [] } },
      occupants: [occ],
      dropped_clothing: [],
      local_lights: [],
    };
  }

  function render(container, roomObj, roomState, options = {}) {
    if (!container || !window.RoomScene) return false;
    const mode = options.mode === 'plan' ? 'plan' : 'iso';
    const light = options.light || officeDaylight();
    const themeKey = options.theme || 'jade';
    const state = buildState(roomObj, roomState, themeKey, options.layout || null);
    const actor = state.occupants[0], model = personaModel(roomObj), kind = roomState?.work_state || roomState?.kind || 'idle';
    const working = ['thinking','tool','review'].includes(kind);
    const dir = working ? 'ne' : (actor.anchor.x < 0.3 ? 'sw' : 's');
    if (mode === 'iso') {
      const frame = RoomPixel.frame(dir,'idle',0,model,{});
      actor.standee_url = kind === 'idle' ? RoomPixel.withProps(frame,[{kind:'book',opened:true,hands:['left','right']}],model,{}) : frame.url;
      actor.standee_offset = {scale:1.12, offset_y:14};
      if (working && (!roomObj.office || roomObj.office === 'office')) actor.anchor = {x:0.34,y:0.30,z:4};
    } else if (state.show_pin_avatar) actor.avatar_url = avatar(roomObj);
    const previous = container.dataset.rsSig;
    window.RoomScene.render(container, state, {
      mode,
      light,
      quarter: 0,
      onClickFacility: options.onClickFacility,
      onClickActor: options.onClickActor,
      onHover: options.onHover,
    });
    if (previous !== container.dataset.rsSig || container.dataset.work !== kind) {
      container.dataset.work = kind;
      const svg = container.querySelector('svg.scene-svg');
      container.querySelector('.rs-hover-pill')?.classList.remove('visible');
      svg?.querySelector('.officeSignal')?.remove();
      if (svg && mode === 'iso' && kind !== 'idle') {
        const sprite = svg.querySelector('.rs-standee-img');
        if (sprite) RoomPixel.play(sprite,dir,false,model);
        drawSignal(svg,state,kind);
      }
    }
    return true;
  }

  // 信号与原小屋共用家具坐标；不绑定设施、移动或存档事件。
  function drawSignal(svg,state,kind) {
    const color = state.colors.accent;
    const add = (parent,tag,attrs) => {
      const node = document.createElementNS(svg.namespaceURI,tag);
      for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
      parent.append(node);
      return node;
    };
    const item = key => state.layout.items.find(i=>i.kind===key) || GENERIC_LAYOUT.items.find(i=>i.kind===key);
    const layer = add(svg,'g',{class:'officeSignal','pointer-events':'none'});
    const at = (point,h) => {
      const [x,y] = RoomScene.iso(point.x,point.y,h);
      layer.setAttribute('transform','translate('+x+' '+Math.max(26,y)+')');
    };
    if (kind === 'thinking') {
      at(state.occupants[0].anchor,98);
      for (const x of [-12,0,12]) add(layer,'circle',{cx:x,cy:0,r:5,fill:color,stroke:'white',class:'rs-wave'});
    } else if (kind === 'tool' || kind === 'waiting_sub') {
      const wait = kind === 'waiting_sub';
      at(item(wait?'board':'desk'),wait?80:46);
      officeSignal(layer,kind,0,0);
    } else if (kind === 'review') {
      at(item('desk'),43);
      add(layer,'ellipse',{cx:0,cy:0,rx:54,ry:32,fill:color,opacity:.24,class:'rs-lamp-glow'});
      add(layer,'path',{d:'M-25 0L-3 -12L26 2L4 14Z',fill:'white',stroke:color});
      add(layer,'path',{d:'M-8 -2L-2 4L10 -5',stroke:'#dc2626','stroke-width':3,fill:'none'});
    } else if (kind === 'error' || kind === 'waiting_user' || kind === 'waiting') {
      at(state.occupants[0].anchor,98);
      officeSignal(layer,kind,0,0);
    } else {
      at(item('door'),54);
      add(layer,'circle',{r:16,fill:'none',stroke:color,'stroke-width':3,class:'rs-wave'});
    }
  }

  return { GENERIC_LAYOUT, STATE_LABELS, avatar, buildState, render };
})();
"""


def js_bundle():
    """返回完整 OIT 小屋脚本与 Orchestra 通用办公室适配器。"""
    adapter = (
        _OFFICE_ADAPTER_JS
        .replace("__GENERIC_LAYOUT__", json.dumps(GENERIC_OFFICE_LAYOUT, ensure_ascii=False))
        .replace("__THEME_PALETTES__", json.dumps(THEME_PALETTES, ensure_ascii=False))
    )
    return SCENE_JS + _OFFICE_SHARED_JS + adapter


def urban_css_bundle():
    """都市办公室专用样式（与住宅小屋主题变量隔离）。"""
    return r"""
.urban-stage {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  outline: none;
  background: radial-gradient(ellipse at 50% 24%, #1e2838 0%, #121822 72%, #0c1018 100%);
  transition: background 480ms ease;
}
.urban-stage[data-light="day"] {
  background: radial-gradient(ellipse at 54% 18%, #dce6f2 0%, #c8d4e3 68%, #b2c0d2 100%);
}
.urban-stage[data-light="dawn"] {
  background: radial-gradient(ellipse at 58% 18%, #d4c4cf 0%, #8a95ae 66%, #4e5b73 100%);
}
.urban-stage[data-light="dusk"] {
  background: radial-gradient(ellipse at 60% 20%, #7d5b76 0%, #3a3f5c 64%, #1d2334 100%);
}
.urban-stage[data-light="night"] {
  background: radial-gradient(ellipse at 52% 18%, #182336 0%, #0e1522 72%, #080c14 100%);
}
.urban-svg {
  width: 100%;
  height: 100%;
  display: block;
  user-select: none;
  touch-action: none;
}
.urban-svg text {
  font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
}
.uo-staff { cursor: pointer; outline: none; }
.uo-staff:hover .uo-hit, .uo-staff:focus-visible .uo-hit {
  stroke: #e1f7ff;
  stroke-width: 1.6;
}
.uo-staff-tip {
  position: absolute;
  pointer-events: none;
  z-index: 16;
  max-width: min(320px, 90%);
  padding: 8px 12px;
  border-radius: 9px;
  background: #0b2033f5;
  border: 1px solid #7297ad;
  box-shadow: 0 3px 12px #00101d55;
  color: #f2f9ff;
  white-space: pre-line;
  overflow-wrap: anywhere;
  line-height: 1.5;
  font-size: 14px;
}
.uo-furn {
  cursor: pointer;
  transition: filter 140ms ease;
}
.uo-furn:hover .uo-hl,
.uo-furn.is-near .uo-hl {
  stroke: #5fb3d9 !important;
  stroke-width: 1.8 !important;
  filter: drop-shadow(0 0 5px rgba(95, 179, 217, 0.45));
}
.uo-furn.is-near .uo-ring {
  opacity: 0.9 !important;
}
@keyframes uoTyping { 50% { transform: translateY(-2px) } }
.uo-tap { animation: uoTyping .5s steps(2) infinite; }
@keyframes uoLedPulse {
  0%, 100% { opacity: 0.45; }
  50% { opacity: 1.0; }
}
.uo-led-pulse {
  animation: uoLedPulse 2.4s ease-in-out infinite;
}
@keyframes uoScreenGlow {
  0%, 100% { opacity: 0.55; }
  50% { opacity: 0.85; }
}
.uo-screen-glow {
  animation: uoScreenGlow 3.6s ease-in-out infinite;
}
@media (prefers-reduced-motion: reduce) {
  .uo-led-pulse, .uo-screen-glow, .uo-tap { animation: none !important; }
}
"""


_URBAN_OFFICE_JS = r"""
window.UrbanOfficeScene = (() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const ROOM_W = 1.0;
  const ROOM_D = 0.8;
  const ISO = { ox: 445, oy: 164, hw: 370, hh: 185, wallH: 146, slab: 20, pixelsPerMetre: 48 };
  const PLAN = { x: 110, y: 76, w: 660, h: 528 };

  function iso(x, y, z = 0) {
    return [ISO.ox + (x - y) * ISO.hw, ISO.oy + (x + y) * ISO.hh - z];
  }
  function unprojectIso(sx, sy, z = 0) {
    const u = (sx - ISO.ox) / ISO.hw;
    const v = (sy - ISO.oy + z) / ISO.hh;
    return [(u + v) * 0.5, (v - u) * 0.5];
  }
  function pl(x, y) {
    return [PLAN.x + x * PLAN.w, PLAN.y + (y / ROOM_D) * PLAN.h];
  }
  function unprojectPlan(sx, sy) {
    return [(sx - PLAN.x) / PLAN.w, ((sy - PLAN.y) / PLAN.h) * ROOM_D];
  }

  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== null && v !== undefined && v !== false) n.setAttribute(k, String(v));
      }
    }
    if (parent) parent.appendChild(n);
    return n;
  }
  function pts(list) {
    return list.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  }
  function seeded(seed) {
    let s = (seed | 0) ^ 0x9e3779b9;
    return () => {
      s = Math.imul(s ^ (s >>> 16), 0x85ebca6b);
      s = Math.imul(s ^ (s >>> 13), 0xc2b2ae35);
      return ((s ^ (s >>> 16)) >>> 0) / 4294967296;
    };
  }
  function mix(c1, c2, t) {
    const p = h => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
    const [r1, g1, b1] = p(c1), [r2, g2, b2] = p(c2);
    const ch = n => Math.round(n).toString(16).padStart(2, "0");
    return "#" + ch(r1 + (r2 - r1) * t) + ch(g1 + (g2 - g1) * t) + ch(b1 + (b2 - b1) * t);
  }

  // 每个场景独立确定边界；世界坐标始终以十米为一个单位，不缩放角色及家具。
  function dimensions(layout) {
    return {w: Number(layout.room_w_m) / 10 || ROOM_W, d: Number(layout.room_d_m) / 10 || ROOM_D};
  }

  function getPalette(light, layout) {
    const mainLight = layout.main_light !== false;
    const night = light === "night" || light === "dusk";
    const dark = night && !mainLight;
    const skyMap = {
      dawn: ["#5c6f94", "#a89bb2", "#e8b99e"],
      day: ["#5e91c4", "#9bc2e6", "#dcebfa"],
      dusk: ["#2d3556", "#7a5374", "#d98b6c"],
      night: ["#090e1a", "#121d33", "#223454"],
    };
    const hazeMap = {
      dawn: "rgba(244,199,165,0.28)",
      day: "rgba(232,243,254,0.34)",
      dusk: "rgba(230,145,105,0.24)",
      night: "rgba(56,96,158,0.22)",
    };
    const paint = (value, base) => /^#[0-9a-f]{6}$/i.test(value) ? mix(value, base, dark ? .48 : mainLight ? .32 : .12) : base;
    return {
      light, dark: night, mainLight,
      sky: skyMap[light] || skyMap.day,
      haze: hazeMap[light] || hazeMap.day,
      wallWest: paint(layout.tint, mainLight ? (night ? "#a5a6ad" : "#d4d8dc") : light === "night" ? "#262d38" : light === "dusk" ? "#3b4352" : "#cfd6df"),
      wallNorth: paint(layout.tint, mainLight ? (night ? "#bcbbc1" : "#e8e7e1") : light === "night" ? "#2c3442" : light === "dusk" ? "#434c5c" : "#dde3ec"),
      wallTop: dark ? "#353e4d" : "#eef2f7",
      slabL: dark ? "#1b212b" : "#8993a0",
      slabR: dark ? "#141922" : "#6c7684",
      floor: paint(layout.floor, mainLight ? (night ? "#9c9692" : "#ccc6be") : light === "night" ? "#2f3640" : light === "dusk" ? "#5d636e" : "#bfc6cf"),
      floorLine: dark ? "rgba(255,255,255,0.04)" : "rgba(30,40,56,0.07)",
      carpet: dark ? "#344457" : "#8097aa",
      carpetEdge: dark ? "#61798b" : "#b1c4cc",
      wood: { top: dark ? "#4e392d" : mainLight ? "#a17b61" : "#6d4f3d", left: dark ? "#3a2920" : "#543c2e", right: dark ? "#2b1e17" : "#3f2c21" },
      metal: { top: dark ? "#5c6675" : "#8f9aa8", left: dark ? "#414a57" : "#6c7785", right: dark ? "#313843" : "#555f6d" },
      slate: { top: dark ? "#2f3744" : "#444e5e", left: dark ? "#222833" : "#343d4b", right: dark ? "#191e27" : "#262e39" },
      white: { top: dark ? "#6c7585" : "#eef1f5", left: dark ? "#505866" : "#d5dce5", right: dark ? "#3e4552" : "#bdc6d2" },
      fabric: { top: dark ? "#353f4e" : "#4a5669", left: dark ? "#27303c" : "#384252", right: dark ? "#1d242e" : "#2a3340" },
      stroke: dark ? "rgba(180,200,228,0.22)" : "rgba(26,36,52,0.26)",
      strokeSoft: dark ? "rgba(180,200,228,0.11)" : "rgba(26,36,52,0.12)",
      shadow: dark ? "rgba(5,11,21,0.29)" : "rgba(20,30,45,0.16)",
      accent: "#3d8fb8",
      warmGlow: "#ffcf7d",
    };
  }

  function boundsOf(it) {
    return {
      x0: Math.max(0, it.x - it.w * 0.5),
      x1: it.x + it.w * 0.5,
      y0: Math.max(0, it.y - it.h * 0.5),
      y1: it.y + it.h * 0.5,
      cx: it.x, cy: it.y,
    };
  }

  function boxFaces(g, x0, y0, x1, y1, z0, z1, fills, pal, depthBoxes, sw = 0.8) {
    if (depthBoxes) depthBoxes.push({ x0, x1, y0, y1, z0, z1 });
    el("polygon", {
      points: pts([iso(x0, y0, z1), iso(x1, y0, z1), iso(x1, y1, z1), iso(x0, y1, z1)]),
      fill: fills.top, stroke: pal.stroke, "stroke-width": sw, "stroke-linejoin": "round",
    }, g);
    el("polygon", {
      points: pts([iso(x0, y1, z0), iso(x1, y1, z0), iso(x1, y1, z1), iso(x0, y1, z1)]),
      fill: fills.left, stroke: pal.stroke, "stroke-width": sw, "stroke-linejoin": "round",
    }, g);
    el("polygon", {
      points: pts([iso(x1, y0, z0), iso(x1, y1, z0), iso(x1, y1, z1), iso(x1, y0, z1)]),
      fill: fills.right, stroke: pal.stroke, "stroke-width": sw, "stroke-linejoin": "round",
    }, g);
  }

  function floorShadow(g, x0, y0, x1, y1, pad, pal) {
    el("polygon", {
      points: pts([iso(x0 - pad, y0 - pad, 0.3), iso(x1 + pad, y0 - pad, 0.3), iso(x1 + pad, y1 + pad, 0.3), iso(x0 - pad, y1 + pad, 0.3)]),
      fill: pal.shadow, "pointer-events": "none", filter: "url(#uo-soft-shadow)",
    }, g);
  }

  function depthOrder(parts) {
    const after = parts.map(() => []), count = parts.map(() => 0), out = [];
    const behind = (a, b) => a[1] <= b[0] + 1e-8 || a[3] <= b[2] + 1e-8 || a[5] <= b[4] + 1e-8;
    for (let i = 0; i < parts.length; i++) for (let j = i + 1; j < parts.length; j++) {
      const a = parts[i].bounds, b = parts[j].bounds;
      const ab = behind(a, b), ba = behind(b, a);
      if (ab === ba) continue;
      if (ab) { after[i].push(j); count[j]++; } else { after[j].push(i); count[i]++; }
    }
    while (out.length < parts.length) {
      let i = count.indexOf(0);
      if (i < 0) i = count.findIndex(n => n >= 0);
      count[i] = -1; out.push(parts[i]);
      for (const j of after[i]) if (count[j] > 0) count[j]--;
    }
    return out;
  }

  function localTurn(it) {
    const r = ((Number(it.rot || 0) % 360) + 360) % 360;
    return Math.round(r / 90) & 3;
  }

  function drawSkylineBackdrop(defs, g, pal, it, light) {
    const b = boundsOf(it);
    const tl = iso(b.x0, 0.002, 138), tr = iso(b.x1, 0.002, 138);
    const br = iso(b.x1, 0.002, 8), bl = iso(b.x0, 0.002, 8);
    const grad = el("linearGradient", { id: "uo-sky-grad", x1: "0%", y1: "0%", x2: "15%", y2: "100%" }, defs);
    el("stop", { offset: "0%", "stop-color": pal.sky[0] }, grad);
    el("stop", { offset: "55%", "stop-color": pal.sky[1] }, grad);
    el("stop", { offset: "100%", "stop-color": pal.sky[2] }, grad);

    const cp = el("clipPath", { id: "uo-sky-clip" }, defs);
    el("polygon", { points: pts([tl, tr, br, bl]) }, cp);

    el("polygon", { points: pts([tl, tr, br, bl]), fill: "url(#uo-sky-grad)" }, g);
    const city = el("g", { class: "uo-skyline", "clip-path": "url(#uo-sky-clip)" }, g);

    // 投影辅助：沿窗面归一化横坐标 s∈[0,1] 与离窗底高度 h∈[0,1] 生成平行于窗底倾斜轴的建筑轮廓
    const projWin = (s, h) => {
      const wx = b.x0 + (b.x1 - b.x0) * s;
      return iso(wx, 0.002, 8 + h * 130);
    };
    const rnd = seeded(20261228);

    // 第一层：远景超高层天际线群（带尖塔与退台）
    const farG = el("g", { class: "sky-far" }, city);
    const farCount = 14;
    for (let i = 0; i < farCount; i++) {
      const s0 = i / farCount - 0.01;
      const sw = (1 / farCount) * (0.72 + rnd() * 0.45);
      const h = 0.34 + rnd() * 0.50;
      const farCol = mix(pal.sky[1], pal.dark ? "#1b2842" : "#5e7494", 0.48);
      el("polygon", {
        points: pts([projWin(s0, 0), projWin(s0 + sw, 0), projWin(s0 + sw, h), projWin(s0, h)]),
        fill: farCol, opacity: 0.72,
      }, farG);
      if (i % 3 === 1) {
        const sc = s0 + sw * 0.5;
        const p1 = projWin(sc, h), p2 = projWin(sc, Math.min(0.96, h + 0.14));
        el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: farCol, "stroke-width": 1.6 }, farG);
        if (light === "night" || light === "dusk") {
          el("circle", { cx: p2[0], cy: p2[1], r: 1.4, fill: "#ff5a5f", opacity: 0.9 }, farG);
        }
      }
    }

    // 大气城市光晕带
    el("polygon", {
      points: pts([projWin(0, 0), projWin(1, 0), projWin(1, 0.38), projWin(0, 0.38)]),
      fill: pal.haze,
    }, farG);

    // 第二层：中景写字楼幕墙楼群（带稳定种子的网格灯火）
    const midG = el("g", { class: "sky-mid" }, city);
    const midTowers = [
      { s: 0.02, w: 0.085, h: 0.62, roof: "crown" },
      { s: 0.12, w: 0.105, h: 0.78, roof: "step" },
      { s: 0.24, w: 0.08, h: 0.52, roof: "flat" },
      { s: 0.34, w: 0.11, h: 0.84, roof: "spire" },
      { s: 0.47, w: 0.095, h: 0.66, roof: "flat" },
      { s: 0.58, w: 0.10, h: 0.74, roof: "crown" },
      { s: 0.70, w: 0.085, h: 0.56, roof: "step" },
      { s: 0.80, w: 0.11, h: 0.80, roof: "flat" },
      { s: 0.92, w: 0.075, h: 0.54, roof: "flat" },
    ];
    midTowers.forEach((tw, ti) => {
      const baseCol = pal.dark ? mix("#131d31", "#20304d", (ti % 3) * 0.35)
        : mix("#6c819d", "#8ca2bd", (ti % 3) * 0.35);
      const sideCol = mix(baseCol, "#0b111c", 0.28);
      el("polygon", {
        points: pts([projWin(tw.s, 0), projWin(tw.s + tw.w, 0), projWin(tw.s + tw.w, tw.h), projWin(tw.s, tw.h)]),
        fill: baseCol, stroke: sideCol, "stroke-width": 0.6,
      }, midG);
      // 屋顶设备间 / 退台
      if (tw.roof === "step" || tw.roof === "crown") {
        el("polygon", {
          points: pts([projWin(tw.s + tw.w * 0.18, tw.h), projWin(tw.s + tw.w * 0.82, tw.h),
                       projWin(tw.s + tw.w * 0.82, tw.h + 0.06), projWin(tw.s + tw.w * 0.18, tw.h + 0.06)]),
          fill: sideCol,
        }, midG);
      } else if (tw.roof === "spire") {
        const sp1 = projWin(tw.s + tw.w * 0.5, tw.h), sp2 = projWin(tw.s + tw.w * 0.5, Math.min(0.98, tw.h + 0.12));
        el("line", { x1: sp1[0], y1: sp1[1], x2: sp2[0], y2: sp2[1], stroke: sideCol, "stroke-width": 2 }, midG);
      }
      // 稳定网格窗格灯光
      const cols = 4, rows = Math.max(4, Math.floor(tw.h * 14));
      const trnd = seeded(1000 + ti * 97);
      for (let r = 1; r < rows; r++) {
        const vh0 = (r / (rows + 1)) * tw.h;
        const vh1 = vh0 + 0.022;
        for (let c = 0; c < cols; c++) {
          const vs0 = tw.s + (c + 0.18) * (tw.w / cols);
          const vs1 = vs0 + (tw.w / cols) * 0.58;
          const v = trnd();
          let fill = null, op = 0.0;
          if (light === "night") {
            if (v > 0.42) {
              fill = v > 0.78 ? "#ffd789" : (v > 0.60 ? "#a9d6ff" : "#ffe7b5");
              op = 0.45 + (v - 0.42) * 0.85;
            }
          } else if (light === "dusk") {
            if (v > 0.56) { fill = "#ffd38a"; op = 0.62; }
          } else if (light === "dawn") {
            if (v > 0.72) { fill = "#ffe2ad"; op = 0.45; }
          } else {
            if (v > 0.55) { fill = "#d6eafc"; op = 0.25; }
          }
          if (fill) {
            el("polygon", {
              points: pts([projWin(vs0, vh0), projWin(vs1, vh0), projWin(vs1, vh1), projWin(vs0, vh1)]),
              fill, opacity: Math.min(0.92, op).toFixed(2),
            }, midG);
          }
        }
      }
    });

    // 第三层：近景街道低层裙房与街道流光
    const nearG = el("g", { class: "sky-near" }, city);
    const nearBlocks = [
      { s: 0.0, w: 0.14, h: 0.24 }, { s: 0.16, w: 0.12, h: 0.19 }, { s: 0.30, w: 0.13, h: 0.26 },
      { s: 0.46, w: 0.16, h: 0.21 }, { s: 0.66, w: 0.14, h: 0.25 }, { s: 0.82, w: 0.18, h: 0.22 },
    ];
    for (const nb of nearBlocks) {
      el("polygon", {
        points: pts([projWin(nb.s, 0), projWin(nb.s + nb.w, 0), projWin(nb.s + nb.w, nb.h), projWin(nb.s, nb.h)]),
        fill: pal.dark ? "#0c1322" : "#51647d", opacity: 0.88,
      }, nearG);
    }
    if (light === "night" || light === "dusk") {
      el("polygon", {
        points: pts([projWin(0, 0), projWin(1, 0), projWin(1, 0.045), projWin(0, 0.045)]),
        fill: "#ffca78", opacity: light === "night" ? 0.34 : 0.22,
      }, nearG);
    }

    // 玻璃反光斜带与金属细窗框分格
    el("polygon", {
      points: pts([projWin(0.14, 0.04), projWin(0.28, 0.04), projWin(0.42, 0.96), projWin(0.26, 0.96)]),
      fill: "#ffffff", opacity: pal.dark ? 0.04 : 0.12,
    }, city);
    el("polygon", {
      points: pts([projWin(0.62, 0.04), projWin(0.70, 0.04), projWin(0.84, 0.96), projWin(0.74, 0.96)]),
      fill: "#ffffff", opacity: pal.dark ? 0.03 : 0.09,
    }, city);

    const frameCol = "#262d38";
    el("polygon", { points: pts([tl, tr, br, bl]), fill: "none", stroke: frameCol, "stroke-width": 3.4 }, g);
    for (let m = 1; m < 6; m++) {
      const p1 = projWin(m / 6, 0), p2 = projWin(m / 6, 1);
      el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: frameCol, "stroke-width": 2.0 }, g);
    }
    const h1 = projWin(0, 0.28), h2 = projWin(1, 0.28);
    el("line", { x1: h1[0], y1: h1[1], x2: h2[0], y2: h2[1], stroke: frameCol, "stroke-width": 1.3, opacity: 0.78 }, g);
  }

  function drawShell(defs, g, pal, layout) {
    const {w:ROOM_W, d:ROOM_D} = dimensions(layout), items = layout.items || [];
    // 接地悬影与楼板厚度
    el("polygon", {
      points: pts([iso(0, 0, -2), iso(ROOM_W, 0, -2), iso(ROOM_W, ROOM_D, -2), iso(0, ROOM_D, -2)]),
      fill: pal.shadow, transform: "translate(0, 18)",
    }, g);
    el("polygon", { points: pts([iso(0, ROOM_D, 0), iso(ROOM_W, ROOM_D, 0), iso(ROOM_W, ROOM_D, -ISO.slab), iso(0, ROOM_D, -ISO.slab)]), fill: pal.slabL, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(ROOM_W, 0, 0), iso(ROOM_W, ROOM_D, 0), iso(ROOM_W, ROOM_D, -ISO.slab), iso(ROOM_W, 0, -ISO.slab)]), fill: pal.slabR, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(0, 0, 0), iso(ROOM_W, 0, 0), iso(ROOM_W, ROOM_D, 0), iso(0, ROOM_D, 0)]), fill: pal.floor, stroke: pal.stroke, "stroke-width": 1 }, g);

    // 建筑地板接缝与局部会客/工位织物地毯
    for (let gx = 0.1; gx < ROOM_W; gx += 0.1) {
      el("polyline", { points: pts([iso(gx, 0, 0.2), iso(gx, ROOM_D, 0.2)]), stroke: pal.floorLine, "stroke-width": 0.9 }, g);
    }
    for (let gy = 0.1; gy < ROOM_D; gy += 0.1) {
      el("polyline", { points: pts([iso(0, gy, 0.2), iso(ROOM_W, gy, 0.2)]), stroke: pal.floorLine, "stroke-width": 0.9 }, g);
    }
    // 地毯沿各组家具的实际占地展开，内框与楼板保持同一投影。
    const desks = items.filter(i => i.kind === "workstation");
    const rugs = desks.length > 1
      ? []
      : [items.filter(i => ["workstation", "desk_wing", "office_chair"].includes(i.kind))];
    if (!items.some(i => i.kind === "rug")) {
      rugs.push(items.filter(i => ["office_sofa", "glass_table", "lounge_chair"].includes(i.kind)));
    }
    for (const group of rugs) {
      const boxes = group.map(boundsOf);
      if (!boxes.length) continue;
      const pad = desks.length > 1 ? .017 : .03;
      const x0 = Math.max(0, Math.min(...boxes.map(b => b.x0)) - pad);
      const x1 = Math.min(ROOM_W, Math.max(...boxes.map(b => b.x1)) + pad);
      const y0 = Math.max(0, Math.min(...boxes.map(b => b.y0)) - pad);
      const y1 = Math.min(ROOM_D, Math.max(...boxes.map(b => b.y1)) + pad + .02);
      for (const d of [0, 0.009]) {
        el("polygon", { points: pts([iso(x0+d,y0+d), iso(x1-d,y0+d), iso(x1-d,y1-d), iso(x0+d,y1-d)]),
          fill: d ? "none" : pal.carpet, stroke: pal.carpetEdge, "stroke-width": d ? 0.65 : 1 }, g);
      }
    }
    const blur = el("filter", { id: "uo-soft-shadow", x: "-30%", y: "-30%", width: "160%", height: "160%" }, defs);
    el("feGaussianBlur", { stdDeviation: 2.2 }, blur);
    const glow = el("radialGradient", { id: "uo-warm-light" }, defs);
    el("stop", { offset: 0, "stop-color": pal.warmGlow, "stop-opacity": 0.58 }, glow);
    el("stop", { offset: 1, "stop-color": pal.warmGlow, "stop-opacity": 0 }, glow);
    const clip = el("clipPath", { id: "uo-floor-clip" }, defs);
    el("polygon", { points: pts([iso(0,0),iso(ROOM_W,0),iso(ROOM_W,ROOM_D),iso(0,ROOM_D)]) }, clip);
    if (pal.mainLight) {
      const wash = el('g', {'clip-path':'url(#uo-floor-clip)',opacity:.56},g);
      for (const fraction of [.25,.75]) {
        const [cx,cy] = iso(fraction*ROOM_W,ROOM_D*.5);
        el('ellipse',{cx,cy,rx:ROOM_D*350,ry:ROOM_D*180,fill:'url(#uo-warm-light)'},wash);
      }
    }
    const lamp = items.find(i => i.kind === "floor_lamp");
    if (lamp && pal.dark) {
      const [cx, cy] = iso(lamp.x, lamp.y);
      el("ellipse", { cx, cy, rx: 76, ry: 38, fill: "url(#uo-warm-light)", "clip-path": "url(#uo-floor-clip)" }, g);
    }

    const H = ISO.wallH, t = 0.028;
    // 西墙 (x=0)
    el("polygon", { points: pts([iso(0, 0, 0), iso(0, ROOM_D, 0), iso(0, ROOM_D, H), iso(0, 0, H)]), fill: pal.wallWest, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(-t, ROOM_D, -ISO.slab), iso(0, ROOM_D, -ISO.slab), iso(0, ROOM_D, H), iso(-t, ROOM_D, H)]), fill: pal.slabR, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(-t, -t, H), iso(0, 0, H), iso(0, ROOM_D, H), iso(-t, ROOM_D, H)]), fill: pal.wallTop, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(0, 0, 0), iso(0, ROOM_D, 0), iso(0, ROOM_D, 7), iso(0, 0, 7)]), fill: pal.metal.right }, g);
    // 北墙 (y=0)
    el("polygon", { points: pts([iso(0, 0, 0), iso(ROOM_W, 0, 0), iso(ROOM_W, 0, H), iso(0, 0, H)]), fill: pal.wallNorth, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(ROOM_W, -t, -ISO.slab), iso(ROOM_W, 0, -ISO.slab), iso(ROOM_W, 0, H), iso(ROOM_W, -t, H)]), fill: pal.slabL, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(-t, -t, H), iso(ROOM_W, -t, H), iso(ROOM_W, 0, H), iso(0, 0, H)]), fill: pal.wallTop, stroke: pal.stroke, "stroke-width": 0.9 }, g);
    el("polygon", { points: pts([iso(0, 0, 0), iso(ROOM_W, 0, 0), iso(ROOM_W, 0, 7), iso(0, 0, 7)]), fill: pal.metal.left }, g);
    // 顶部暗槽线性办公灯带（夜晚/清晨微亮）
    if (pal.light === "night" || pal.light === "dusk" || pal.light === "dawn") {
      el("polyline", { points: pts([iso(0.06, 0.015, H - 5), iso(ROOM_W-.05, 0.015, H - 5)]), stroke: "#ffd99a", "stroke-width": 2.4, opacity: pal.light === "dawn" ? 0.35 : 0.65 }, g);
    }
    const cwin = items.find(i => i.kind === "curtain_window");
    if (cwin) drawSkylineBackdrop(defs, g, pal, cwin, pal.light);
    // 西墙上方的线形吊灯。灯具投影贴近墙顶，以免遮住人员和可交互的桌面。
    const count = Math.max(1,Math.round(ROOM_D/.43));
    const lum = el('g',{class:'uo-main-light','data-on':String(pal.mainLight),'pointer-events':'none'},g);
    for (let i=0; i<count; i++) {
      const y = (i+.5)*ROOM_D/count, len = ROOM_D/count*.28;
      const center = iso(.06,y,H-15);
      const lamp = el('g',{transform:'translate('+center.join(' ')+') rotate(-26.565)'},lum);
      const span = len*ISO.hw*Math.sqrt(1.25);
      if (pal.mainLight) el('ellipse',{cx:0,cy:6,rx:span*1.6,ry:48,fill:'url(#uo-warm-light)'},lamp);
      for (const x of [-span*.72,span*.72]) {
        el('path',{d:'M'+x+',0 l6,-12',stroke:'#556273','stroke-width':1.2},lamp);
      }
      el('rect',{x:-span,y:-4,width:2*span,height:8,rx:2,fill:'#414854',stroke:'#788291','stroke-width':.65},lamp);
      el('rect',{x:1-span,y:0,width:2*span-2,height:4,rx:1.5,fill:pal.mainLight?'#fff9dd':'#b7c1c8'},lamp);
    }
  }

  function drawMonitor(g, cx, cy, yawDeg, zBase, pal, screenMode, iso) {
    // 绘制底座、倾斜支架、背壳、窄边框、显示面板及线缆
    const rad = (yawDeg * Math.PI) / 180;
    const dx = Math.cos(rad) * 0.042, dy = Math.sin(rad) * 0.042;
    const bx = -Math.sin(rad) * 0.014, by = Math.cos(rad) * 0.014;
    // 底座与支架
    const b0 = iso(cx - dx * 0.45, cy - dy * 0.45, zBase);
    const b1 = iso(cx + dx * 0.45, cy + dy * 0.45, zBase);
    const b2 = iso(cx + dx * 0.45 + bx, cy + dy * 0.45 + by, zBase);
    const b3 = iso(cx - dx * 0.45 + bx, cy - dy * 0.45 + by, zBase);
    el("polygon", { points: pts([b0, b1, b2, b3]), fill: pal.metal.top, stroke: pal.stroke, "stroke-width": 0.7 }, g);
    const st0 = iso(cx, cy - 0.004, zBase), st1 = iso(cx, cy - 0.004, zBase + 13);
    el("line", { x1: st0[0], y1: st0[1], x2: st1[0], y2: st1[1], stroke: pal.metal.right, "stroke-width": 3.4, "stroke-linecap": "round" }, g);
    // 电源线弧线落向走线孔
    const cb = iso(cx + 0.006, cy - 0.015, zBase);
    el("path", { d: `M ${st1[0]} ${st1[1] - 2} Q ${(st1[0] + cb[0]) * 0.5 + 3} ${(st1[1] + cb[1]) * 0.5} ${cb[0]} ${cb[1]}`, fill: "none", stroke: "#181d24", "stroke-width": 1.1 }, g);

    // 面板四角（zBase+7 至 zBase+28）
    const lo = zBase + 7, hi = zBase + 28;
    const pBL = iso(cx - dx, cy - dy, lo), pBR = iso(cx + dx, cy + dy, lo);
    const pTR = iso(cx + dx, cy + dy, hi), pTL = iso(cx - dx, cy - dy, hi);
    const backShift = [(by + bx) * ISO.hw * 0.45, (bx - by) * ISO.hh * 0.45];
    // 背壳与厚度边框
    el("polygon", {
      points: pts([[pTL[0] + backShift[0], pTL[1] + backShift[1]], [pTR[0] + backShift[0], pTR[1] + backShift[1]],
                   [pBR[0] + backShift[0], pBR[1] + backShift[1]], [pBL[0] + backShift[0], pBL[1] + backShift[1]]]),
      fill: "#1b212b", stroke: "#0e1218", "stroke-width": 0.9,
    }, g);
    el("polygon", { points: pts([pTL, pTR, pBR, pBL]), fill: "#13171f", stroke: "#2b3443", "stroke-width": 1.3 }, g);

    // 内屏幕区域（动态层可独立刷新，此处仅留定位标记）
    const inset = 0.09;
    const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    const sTL = lerp(lerp(pTL, pBR, inset), lerp(pTR, pBL, inset), 0.08);
    const sTR = lerp(lerp(pTR, pBL, inset), lerp(pTL, pBR, inset), 0.08);
    const sBR = lerp(lerp(pBR, pTL, inset), lerp(pBL, pTR, inset), 0.08);
    const sBL = lerp(lerp(pBL, pTR, inset), lerp(pBR, pTL, inset), 0.08);
    const scrBg = screenMode === "active" ? "#174866" : (screenMode === "standby" ? "#141a24" : "#0e1117");
    el("polygon", { points: pts([sTL, sTR, sBR, sBL]), fill: scrBg, class: "uo-mon-panel" }, g);
    if (screenMode === "active") {
      // 低细节节点与连线缩略图（绝不绘制敏感内容）
      const m1 = lerp(sTL, sBR, 0.32), m2 = lerp(sTR, sBL, 0.36), m3 = lerp(sBL, sTR, 0.34);
      el("line", { x1: m1[0], y1: m1[1], x2: m2[0], y2: m2[1], stroke: "#48a6c9", "stroke-width": 1.1 }, g);
      el("line", { x1: m1[0], y1: m1[1], x2: m3[0], y2: m3[1], stroke: "#48a6c9", "stroke-width": 1.1 }, g);
      for (const [pt, col] of [[m1, "#5ce1b8"], [m2, "#6ec3f5"], [m3, "#f0b95b"]]) {
        el("circle", { cx: pt[0], cy: pt[1], r: 2.1, fill: col }, g);
      }
      if (pal.dark) {
        const gc = iso(cx, cy + 0.03, zBase + 14);
        el("ellipse", { cx: gc[0], cy: gc[1], rx: 32, ry: 18, fill: "rgba(92,190,235,0.08)", class: "uo-screen-glow", "pointer-events": "none" }, g);
      }
    } else if (screenMode === "standby") {
      const mid = lerp(sTL, sBR, 0.5);
      el("line", { x1: mid[0] - 6, y1: mid[1], x2: mid[0] + 6, y2: mid[1], stroke: "#3b566e", "stroke-width": 1.2 }, g);
      const led = lerp(pBR, pBL, 0.14);
      el("circle", { cx: led[0], cy: led[1] - 1, r: 1.4, fill: "#f59e0b", class: "uo-led-pulse" }, g);
    } else {
      el("polygon", { points: pts([sTL, lerp(sTL, sTR, 0.45), lerp(sBL, sBR, 0.25), sBL]), fill: "#ffffff", opacity: 0.04 }, g);
    }
  }

  function drawOfficeChair(g, it, pal, depthBoxes) {
    const b = boundsOf(it);
    const turn = localTurn(it);
    const cx = b.cx, cy = b.cy;
    floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.008, pal);
    // 五星脚轮底座（z=0..4）+ 中心气压柱（z=4..18）
    const ctr = iso(cx, cy, 4);
    for (let k = 0; k < 5; k++) {
      const ang = (k * Math.PI * 2) / 5 + turn * (Math.PI * 0.5);
      const sx = cx + Math.cos(ang) * 0.032, sy = cy + Math.sin(ang) * 0.032;
      const tip = iso(sx, sy, 2);
      el("line", { x1: ctr[0], y1: ctr[1], x2: tip[0], y2: tip[1], stroke: pal.metal.right, "stroke-width": 2.4, "stroke-linecap": "round" }, g);
      el("circle", { cx: tip[0], cy: tip[1] + 1.5, r: 2.2, fill: "#1b2028" }, g);
    }
    const postTop = iso(cx, cy, 19);
    el("line", { x1: ctr[0], y1: ctr[1], x2: postTop[0], y2: postTop[1], stroke: pal.metal.left, "stroke-width": 4.2 }, g);

    // 局部旋转坐标 u,v ∈ [0,1] 转世界坐标，保证四向旋转同步几何与遮挡盒
    const rotXY = (u, v) => {
      const [rx, ry] = RoomView.turn(turn, [u, v]);
      return [b.x0 + (b.x1 - b.x0) * rx, b.y0 + (b.y1 - b.y0) * ry];
    };
    const parts = [];
    const addPart = (u0, u1, v0, v1, z0, z1, fills, tag) => {
      const [ax, ay] = rotXY(u0, v0), [bx, by] = rotXY(u1, v1);
      parts.push({
        bounds: [Math.min(ax, bx), Math.max(ax, bx), Math.min(ay, by), Math.max(ay, by), z0, z1],
        fills, tag,
      });
    };
    // 坐垫 + 双侧扶手 + 靠背（rot=180 时，+v 为北向朝向书桌，v∈[0,0.22] 为南向靠背）
    addPart(0.10, 0.90, 0.14, 0.92, 18, 22.5, pal.fabric, "seat");
    addPart(0.02, 0.16, 0.24, 0.80, 22.5, 32, pal.slate, "armL");
    addPart(0.84, 0.98, 0.24, 0.80, 22.5, 32, pal.slate, "armR");
    addPart(0.12, 0.88, 0.05, 0.20, 22.5, 47, pal.fabric, "back");
    addPart(0.26, 0.74, 0.06, 0.18, 47, 53, pal.slate, "headrest");
    for (const p of depthOrder(parts)) {
      const [x0, x1, y0, y1, z0, z1] = p.bounds;
      boxFaces(g, x0, y0, x1, y1, z0, z1, p.fills, pal, depthBoxes, 0.75);
    }
  }

  // 家具占地已经由布局旋转；在局部坐标里画细节，最后按相同角度还原深度盒与屏幕。
  function furnitureFrame(it) {
    const initial = { server_rack: 3, printer: 3, shelf_rack: 3, file_cabinet: 3,
      e_whiteboard: 1, proj_screen: 1, coffee_bar: 2, glass_door: 3 }[it.kind] || 0;
    const q = (localTurn(it) - initial) & 3;
    if (!q) return { b: boundsOf(it), iso, boxFaces, floorShadow, q };
    const hw = (q % 2 ? it.h : it.w) / 2, hh = (q % 2 ? it.w : it.h) / 2;
    const b = { cx: it.x, cy: it.y, x0: it.x - hw, x1: it.x + hw, y0: it.y - hh, y1: it.y + hh };
    const xy = (x, y) => {
      const [u,v] = RoomView.turn(q, [x - it.x, y - it.y], true);
      return [it.x + u, it.y + v];
    };
    const rotated = draw => (g, x0, y0, x1, y1, ...args) => {
      const [ax,ay] = xy(x0,y0), [bx,by] = xy(x1,y1);
      draw(g, Math.min(ax,bx), Math.min(ay,by), Math.max(ax,bx), Math.max(ay,by), ...args);
    };
    return { b, q, iso: (x,y,z) => iso(...xy(x,y),z), boxFaces: rotated(boxFaces), floorShadow: rotated(floorShadow) };
  }

  function pottedPlant(g, origin, scale=1) {
    const plant = el('g',{transform:'translate('+origin.join(' ')+') scale('+scale+')'},g);
    el('ellipse',{cx:0,cy:0,rx:14,ry:6,fill:'#303844',opacity:.2},plant);
    el('path',{d:'M-14 -20 H14 L11 -2 Q0 6 -11 -2 Z',fill:'#b86e50',stroke:'#855339'},plant);
    el('path',{d:'M-13 -20 L5 -20 L4 1 Q-8 2 -11 -2 Z',fill:'#eca772'},plant);
    el('ellipse',{cy:-20,rx:13,ry:5,fill:'#564339',stroke:'#ffbd89','stroke-width':3},plant);
    for (const [x,y,c] of [[-16,-60,'#216550'],[10,-73,'#418759'],[24,-50,'#1f735d'],[-25,-42,'#439167'],[4,-54,'#6eab62'],[18,-38,'#91bd6e'],[-6,-44,'#589451']]) {
      el('path',{d:'M0 -19 Q0 -34 '+x+' '+y,fill:'none',stroke:'#286949','stroke-width':2},plant);
      el('path',{d:'M0 0 Q-16 -14 0 -33 Q14 -16 0 0',fill:c,
        transform:'translate('+x*.55+','+(y+22)+') rotate('+x*2.5+') scale(.8)'},plant);
    }
  }

  function drawFurniture(g, it, pal, state, depthBoxes) {
    const {b, iso, boxFaces, floorShadow} = furnitureFrame(it), kind = it.kind;
    if (kind === "curtain_window") {
      // 可点击窗框命中热区（已在 shell 层绘完三层天际线）
      el("polygon", {
        points: pts([iso(b.x0, 0.004, 8), iso(b.x1, 0.004, 8), iso(b.x1, 0.004, 138), iso(b.x0, 0.004, 138)]),
        fill: "transparent", class: "uo-hl",
      }, g);
      return;
    }
    if (kind === "office_chair" || kind === "meeting_chair" || kind === "lounge_chair") {
      drawOfficeChair(g, it, pal, depthBoxes);
      return;
    }
    if (kind === 'plant') {
      pottedPlant(g,iso(b.cx,b.cy));
      return;
    }
    if (kind === 'water_dispenser') {
      floorShadow(g,b.x0,b.y0,b.x1,b.y1,.01,pal);
      boxFaces(g,b.x0,b.y0,b.x1,b.y1,1,48,pal.white,pal,depthBoxes);
      boxFaces(g,b.x0,b.y1,b.x1,b.y1+.002,22,41,pal.slate,pal,null);
      for (const sign of [-1,1]) {
        const [cx,cy] = iso(b.cx+.014*sign,b.y1,39);
        el('rect',{x:cx-3,y:cy-3,width:6,height:5,rx:1,fill:sign>0?'#89e6fb':'#ff8468'},g);
        el('path',{d:'M'+cx+' '+(cy+2)+'v4',stroke:'#dce4ec','stroke-width':2},g);
      }
      const [x,y] = iso(b.cx,b.cy,48);
      const bottle = el('g',{transform:'translate('+x+','+y+')'},g);
      el('rect',{x:-11,y:-26,width:22,height:26,rx:7,fill:'#9dd2ee',stroke:'#5585a2'},bottle);
      el('rect',{x:-10,y:-19,width:20,height:18,rx:6,fill:'#52add3'},bottle);
      el('path',{d:'M-6 -20v12',stroke:'#edfaff','stroke-width':3,'stroke-linecap':'round'},bottle);
      return;
    }
    if (kind === 'rug') {
      const edge = Math.min(it.w,it.h)*.08;
      for (const d of [0,edge,1.3*edge]) {
        el('polygon',{points:pts([iso(b.x0+d,b.y0+d),iso(b.x1-d,b.y0+d),iso(b.x1-d,b.y1-d),iso(b.x0+d,b.y1-d)]),
          fill:d?'none':pal.mainLight?'#638483':'#395659',stroke:'#edc69e','stroke-width':d ? .85 : 1.4},g);
      }
      return;
    }
    if (kind === "desk_wing") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      for (const [lx, ly] of [[b.x0 + 0.01, b.y1 - 0.01], [b.x1 - 0.01, b.y1 - 0.01]]) {
        boxFaces(g, lx - 0.006, ly - 0.006, lx + 0.006, ly + 0.006, 0, 32, pal.metal, pal, depthBoxes, 0.6);
      }
      // 主机在副台下方，先绘制，再由台板封顶。
      boxFaces(g, b.x0 + 0.02, b.y0 + 0.056, b.x1 - 0.01, b.y0 + 0.121, 0, 26, pal.slate, pal, depthBoxes, 0.7);
      const led = iso(b.x1 - 0.01, b.y0 + 0.102, 19);
      el("circle", { cx: led[0], cy: led[1], r: 1.5, fill: "#38bdf8", class: "uo-led-pulse" }, g);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 32, 36.5, pal.wood, pal, depthBoxes);
      // 文件立架
      boxFaces(g, b.x0 + 0.015, b.y0 + 0.02, b.x0 + 0.065, b.y0 + 0.06, 36.5, 45, pal.metal, pal, null, 0.6);
      return;
    }
    if (kind === "workstation") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.012, pal);
      for (const [lx, ly] of [[b.x0 + 0.014, b.y0 + 0.014], [b.x1 - 0.014, b.y0 + 0.014],
                              [b.x0 + 0.014, b.y1 - 0.014], [b.x1 - 0.014, b.y1 - 0.014]]) {
        boxFaces(g, lx - 0.007, ly - 0.007, lx + 0.007, ly + 0.007, 0, 32, pal.metal, pal, depthBoxes, 0.6);
      }
      // 磨砂挡板与胡桃木主桌面
      boxFaces(g, b.x0 + 0.02, b.y0 + 0.01, b.x1 - 0.02, b.y0 + 0.022, 10, 32, pal.slate, pal, depthBoxes, 0.6);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 32, 36.5, pal.wood, pal, depthBoxes);
      // 桌垫、机械键盘、鼠标
      el("polygon", {
        points: pts([iso(b.cx - 0.072, b.cy - 0.012, 36.7), iso(b.cx + 0.072, b.cy - 0.012, 36.7),
                     iso(b.cx + 0.072, b.cy + 0.044, 36.7), iso(b.cx - 0.072, b.cy + 0.044, 36.7)]),
        fill: "#1e2530", stroke: pal.strokeSoft, "stroke-width": 0.6,
      }, g);
      el("polygon", {
        points: pts([iso(b.cx - 0.048, b.cy + 0.005, 37.3), iso(b.cx + 0.024, b.cy + 0.005, 37.3),
                     iso(b.cx + 0.024, b.cy + 0.032, 37.3), iso(b.cx - 0.048, b.cy + 0.032, 37.3)]),
        fill: "#2e3746", stroke: "#4c586e", "stroke-width": 0.7,
      }, g);
      const mp = iso(b.cx + 0.048, b.cy + 0.018, 37.3);
      el("ellipse", { cx: mp[0], cy: mp[1], rx: 4.5, ry: 2.8, fill: "#2e3746", stroke: "#5c6a82", "stroke-width": 0.7 }, g);

      if (it.id !== 'main_workstation') {
        const point = iso(b.x1-.02,b.cy+.02,37);
        if (it.id.charCodeAt(it.id.length-1)%2) pottedPlant(g,point,.28);
        else {
          const [x,y] = point;
          el('circle',{cx:x+4,cy:y-4,r:3,fill:'none',stroke:'#fed39e','stroke-width':1.8},g);
          el('rect',{x:x-4,y:y-8,width:8,height:8,rx:2,fill:'#fed39e'},g);
          el('ellipse',{cx:x,cy:y-8,rx:4,ry:2,fill:'#653f30',stroke:'#fff6df'},g);
        }
      }
      // 折臂金属台灯（位于桌左前角，夜晚散发暖光）
      const lBase = iso(b.x0 + 0.032, b.y0 + 0.03, 37);
      const lJoint = [lBase[0] - 5, lBase[1] - 13], lHead = [lBase[0] + 6, lBase[1] - 20];
      el("circle", { cx: lBase[0], cy: lBase[1], r: 4.5, fill: pal.metal.top, stroke: pal.stroke, "stroke-width": 0.7 }, g);
      el("polyline", { points: pts([lBase, lJoint, lHead]), fill: "none", stroke: pal.metal.right, "stroke-width": 2.1, "stroke-linecap": "round" }, g);
      el("polygon", { points: pts([[lHead[0] - 5, lHead[1]], [lHead[0] + 7, lHead[1] + 2], [lHead[0] + 3, lHead[1] - 6], [lHead[0] - 4, lHead[1] - 5]]), fill: pal.slate.top, stroke: pal.stroke, "stroke-width": 0.7 }, g);
      if (pal.dark) {
        const cone = iso(b.x0 + 0.055, b.cy + 0.015, 37);
        el("ellipse", { cx: cone[0], cy: cone[1], rx: 29, ry: 14.5, fill: "url(#uo-warm-light)", "pointer-events": "none" }, g);
      }
      return;
    }
    if (kind === "office_phone") {
      boxFaces(g, b.x0 + 0.008, b.y0 + 0.008, b.x1 - 0.008, b.y1 - 0.008, 36.6, 40.5, pal.slate, pal, null, 0.6);
      const dp = iso(b.cx, b.cy, 41);
      el("circle", { cx: dp[0], cy: dp[1], r: 2.2, fill: "#38bdf8" }, g);
      return;
    }
    if (kind === "inbox_tray") {
      boxFaces(g, b.x0 + 0.006, b.y0 + 0.006, b.x1 - 0.006, b.y1 - 0.006, 36.6, 41.5, pal.metal, pal, null, 0.6);
      el("polygon", {
        points: pts([iso(b.x0 + 0.01, b.y0 + 0.01, 41.8), iso(b.x1 - 0.01, b.y0 + 0.01, 41.8),
                     iso(b.x1 - 0.01, b.y1 - 0.01, 41.8), iso(b.x0 + 0.01, b.y1 - 0.01, 41.8)]),
        fill: "#f4f6fa", stroke: pal.strokeSoft, "stroke-width": 0.6,
      }, g);
      return;
    }
    if (kind === "server_rack") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 0, 82, pal.slate, pal, depthBoxes);
      for (let r = 0; r < 5; r++) {
        const z = 14 + r * 13;
        const p1 = iso(b.x1 + 0.001, b.y0 + 0.014, z), p2 = iso(b.x1 + 0.001, b.y1 - 0.014, z);
        el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: "#48566a", "stroke-width": 1.6 }, g);
        el("circle", { cx: p1[0] - 3, cy: p1[1] + 1.5, r: 1.4, fill: r % 2 ? "#34d399" : "#38bdf8", class: "uo-led-pulse" }, g);
      }
      return;
    }
    if (kind === "printer") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 0, 34, pal.metal, pal, depthBoxes);
      boxFaces(g, b.x0 + 0.006, b.y0 + 0.008, b.x1 - 0.006, b.y1 - 0.008, 34, 46, pal.white, pal, depthBoxes, 0.7);
      el("polygon", { points: pts([iso(b.x1 - 0.02, b.y0 + 0.02, 46.5), iso(b.x1 + 0.015, b.y0 + 0.02, 46.5), iso(b.x1 + 0.015, b.y1 - 0.02, 46.5), iso(b.x1 - 0.02, b.y1 - 0.02, 46.5)]), fill: "#ffffff", stroke: pal.strokeSoft, "stroke-width": 0.6 }, g);
      const lp = iso(b.x1 + 0.001, b.y0 + 0.018, 40);
      el("circle", { cx: lp[0], cy: lp[1], r: 1.6, fill: "#22c55e" }, g);
      return;
    }
    if (kind === "file_cabinet" || kind === "shelf_rack") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      const h = kind === "file_cabinet" ? 42 : 76;
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 0, h, kind === "file_cabinet" ? pal.metal : pal.wood, pal, depthBoxes);
      if (kind === "file_cabinet") {
        for (const z of [14, 28]) {
          const a = iso(b.x1 + 0.001, b.y0 + 0.012, z), c = iso(b.x1 + 0.001, b.y1 - 0.012, z);
          el("line", { x1: a[0], y1: a[1], x2: c[0], y2: c[1], stroke: pal.stroke, "stroke-width": 1.1 }, g);
        }
        // 盆栽固定在柜顶，随资料柜移动。
        const [px, py] = iso(b.cx, b.cy, h);
        const pot = el("g", {transform: "translate("+px+","+py+")"}, g);
        el("path", {d: "M -8 -11 h16 l-2 11 q-6 4 -12 0 Z", fill: pal.white.left}, pot);
        el("ellipse", {cx:0,cy:-11,rx:8,ry:3.6,fill:pal.wood.left},pot);
        for (const [dx,dy,col] of [[-11,-15,"#407d6f"],[4,-21,"#639686"],[12,-12,"#57a180"],[-4,-10,"#7eb092"]]) {
          el("path", {d: ["M0 -10 q-9",dy/2,dx,dy,"q8",-dy/2,-dx,-dy].join(" "),fill:col},pot);
        }
      } else {
        // 书脊只铺在朝向室内的立面，不能穿出顶板或侧板。
        const cols = ["#7198ae", "#63a397", "#c39468", "#617089", "#bdbaa8"];
        const face = (a, c, z, h, fill) => el("polygon", { fill, points: pts([
          iso(b.x1,a,z), iso(b.x1,c,z), iso(b.x1,c,z+h), iso(b.x1,a,z+h)]) }, g);
        const step = (b.y1 - b.y0 - 0.02) / 8;
        for (let s = 0; s < 3; s++) {
          const z = 6 + s * 23;
          face(b.y0 + 0.007, b.y1 - 0.007, z, 20, "#171c24");
          for (let j = 0; j < 8; j++) {
            if (s === 1 && j < 2) continue;
            const u = b.y0 + 0.01 + j * step;
            face(u, u + step * 0.86, z, 14 + (s + 3*j) % 6, cols[(s + j) % cols.length]);
            face(u + 0.003, u + step * 0.7, z + 9, 3, "#ffffff77");
          }
        }
      }
      return;
    }
    if (kind === "glass_door") {
      // 西墙前侧通透玻璃入口门 + 磨砂腰线 + 金属拉手 + 门牌
      const tl = iso(0.005, b.y0, 108), tr = iso(0.005, b.y1, 108);
      const br = iso(0.005, b.y1, 0), bl = iso(0.005, b.y0, 0);
      el("polygon", { points: pts([tl, tr, br, bl]), fill: "rgba(155,200,232,0.28)", stroke: pal.metal.right, "stroke-width": 2.4, class: "uo-hl" }, g);
      el("polygon", { points: pts([iso(0.007, b.y0 + 0.01, 44), iso(0.007, b.y1 - 0.01, 44), iso(0.007, b.y1 - 0.01, 64), iso(0.007, b.y0 + 0.01, 64)]), fill: "rgba(255,255,255,0.22)" }, g);
      const h1 = iso(0.01, b.y1 - 0.022, 40), h2 = iso(0.01, b.y1 - 0.022, 62);
      el("line", { x1: h1[0], y1: h1[1], x2: h2[0], y2: h2[1], stroke: pal.metal.top, "stroke-width": 2.4, "stroke-linecap": "round" }, g);
      // 门侧金属门牌
      el("polygon", { points: pts([iso(0.008, b.y0 - 0.045, 76), iso(0.008, b.y0 - 0.01, 76), iso(0.008, b.y0 - 0.01, 88), iso(0.008, b.y0 - 0.045, 88)]), fill: pal.slate.top, stroke: pal.metal.top, "stroke-width": 0.9 }, g);
      return;
    }
    if (kind === "office_sofa") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 2, 15, pal.fabric, pal, depthBoxes);
      const cushion = {...pal.fabric, top: pal.dark ? "#486274" : "#688999"};
      boxFaces(g, b.x0, b.y0, b.x1, b.y0 + 0.02, 15, 39, cushion, pal, depthBoxes);
      boxFaces(g, b.x0, b.y0 + 0.02, b.x0 + 0.018, b.y1, 15, 31, cushion, pal, depthBoxes);
      for (const [a,c] of [[b.x0 + 0.018,b.cx],[b.cx,b.x1 - 0.018]]) {
        boxFaces(g, a, b.y0 + 0.02, c, b.y1, 15, 21, cushion, pal, depthBoxes);
      }
      boxFaces(g, b.x1 - 0.018, b.y0 + 0.02, b.x1, b.y1, 15, 31, cushion, pal, depthBoxes);
      return;
    }
    if (kind === "glass_table") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      for (const [lx, ly] of [[b.x0 + 0.01, b.y0 + 0.01], [b.x1 - 0.01, b.y0 + 0.01], [b.x0 + 0.01, b.y1 - 0.01], [b.x1 - 0.01, b.y1 - 0.01]]) {
        boxFaces(g, lx - 0.004, ly - 0.004, lx + 0.004, ly + 0.004, 0, 17, pal.metal, pal, depthBoxes, 0.5);
      }
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 17, 19.5, { top: "rgba(145,188,215,0.42)", left: "rgba(105,145,175,0.55)", right: "rgba(85,120,150,0.62)" }, pal, depthBoxes, 0.8);
      return;
    }
    if (kind === "floor_lamp") {
      const p0 = iso(b.cx, b.cy, 2), p1 = iso(b.cx, b.cy, 72);
      el("ellipse", { cx: p0[0], cy: p0[1], rx: 7, ry: 3.5, fill: pal.metal.top, stroke: pal.stroke, "stroke-width": 0.7 }, g);
      el("line", { x1: p0[0], y1: p0[1], x2: p1[0], y2: p1[1], stroke: pal.metal.right, "stroke-width": 2.4 }, g);
      el("polygon", { points: pts([[p1[0] - 9, p1[1]], [p1[0] + 9, p1[1]], [p1[0] + 6, p1[1] - 13], [p1[0] - 6, p1[1] - 13]]), fill: pal.dark ? "#ffe2a6" : pal.white.top, stroke: pal.stroke, "stroke-width": 0.8 }, g);
      if (pal.dark) el("circle", { cx: p1[0], cy: p1[1] - 4, r: 26, fill: "url(#uo-warm-light)", "pointer-events": "none" }, g);
      return;
    }
    if (kind === "e_whiteboard") {
      // 立式电子白板（含铝框、滚轮脚架、实时极简待办进度条）
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.008, pal);
      for (const y of [b.y0 + 0.032, b.y1 - 0.032]) {
        boxFaces(g, b.x0, y - 0.006, b.x1, y + 0.006, 0, 4, pal.metal, pal, depthBoxes);
        boxFaces(g, b.cx - 0.004, y - 0.004, b.cx + 0.004, y + 0.004, 4, 24, pal.metal, pal, depthBoxes);
      }
      boxFaces(g, b.cx - 0.008, b.y0, b.cx + 0.008, b.y1, 24, 76, pal.slate, pal, depthBoxes);
      // 屏幕与动态内容共用面向镜头的 +x 面。
      const face = (a,z) => iso(b.cx + 0.008, a, z);
      el("polygon", {points: pts([face(b.y0+0.006,27),face(b.y1-0.006,27),face(b.y1-0.006,73),face(b.y0+0.006,73)]),
        fill: "#152c40", stroke: "#537386", "stroke-width": 0.8}, g);
      return;
    }
    if (kind === "proj_screen") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.008, pal);
      boxFaces(g, b.x0 + 0.01, b.y0 + 0.02, b.x1 - 0.01, b.y1 - 0.02, 0, 14, pal.metal, pal, depthBoxes, 0.6);
      boxFaces(g, b.x0 + 0.01, b.y0 + 0.006, b.x1 - 0.01, b.y1 - 0.006, 14, 68, pal.slate, pal, depthBoxes, 0.8);
      el("polygon", {
        points: pts([iso(b.x0 + 0.004, b.y0 + 0.014, 20), iso(b.x0 + 0.004, b.y1 - 0.014, 20),
                     iso(b.x0 + 0.004, b.y1 - 0.014, 63), iso(b.x0 + 0.004, b.y0 + 0.014, 63)]),
        fill: "#162233", stroke: "#475569", "stroke-width": 0.9,
      }, g);
      // 极简多柱与折线绩效图（不含文字标签）
      for (let idx = 0; idx < 4; idx++) {
        const y0 = b.y0 + 0.024 + idx * 0.024;
        const hBar = 28 + ((idx * 13 + 7) % 18);
        const a = iso(b.x0 + 0.002, y0, 25), c = iso(b.x0 + 0.002, y0, hBar);
        el("line", { x1: a[0], y1: a[1], x2: c[0], y2: c[1], stroke: "#38bdf8", "stroke-width": 3, "stroke-linecap": "round", opacity: 0.72 }, g);
      }
      const c1 = iso(b.x0 + 0.001, b.y0 + 0.024, 34), c2 = iso(b.x0 + 0.001, b.cy, 46), c3 = iso(b.x0 + 0.001, b.y1 - 0.024, 54);
      el("polyline", { points: pts([c1, c2, c3]), fill: "none", stroke: "#34d399", "stroke-width": 1.6 }, g);
      return;
    }
    if (kind === "meeting_table") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      boxFaces(g, b.cx - 0.012, b.cy - 0.012, b.cx + 0.012, b.cy + 0.012, 0, 32, pal.metal, pal, depthBoxes, 0.6);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 32, 36, pal.wood, pal, depthBoxes);
      boxFaces(g,b.cx-.05,b.cy-.024,b.cx+.01,b.cy+.012,36,38,pal.white,pal,null,.5);
      for(const k of [0,.008,.016]) el('polyline',{points:pts([iso(b.cx-.045,b.cy+k-.016,39),iso(b.cx-.006,b.cy+k-.016,39)]),stroke:'#6c8e9d','stroke-width':.7},g);
      pottedPlant(g,iso(b.cx+.04,b.cy-.01,36),.35);
      return;
    }
    if (kind === "coffee_bar") {
      floorShadow(g, b.x0, b.y0, b.x1, b.y1, 0.01, pal);
      boxFaces(g, b.x0, b.y0, b.x1, b.y1, 0, 34, pal.slate, pal, depthBoxes);
      boxFaces(g, b.x0 - 0.003, b.y0 - 0.003, b.x1 + 0.003, b.y1 + 0.003, 34, 37.5, pal.wood, pal, depthBoxes);
      // 意式咖啡机 + 温杯托盘 + 两只陶瓷杯
      boxFaces(g, b.cx - 0.012, b.cy - 0.022, b.cx + 0.036, b.cy + 0.018, 37.5, 53, pal.metal, pal, depthBoxes, 0.7);
      boxFaces(g, b.cx - 0.016, b.cy - 0.024, b.cx + 0.04, b.cy + 0.022, 53, 56, pal.slate, pal, depthBoxes);
      const ind = iso(b.cx + 0.036, b.cy - 0.01, 49);
      el("circle", { cx: ind[0], cy: ind[1], r: 1.6, fill: "#38bdf8" }, g);
      for (const dy of [-0.01, 0.012]) {
        const [cx,cy] = iso(b.cx - 0.046, b.cy + dy, 44);
        el("rect", {x: cx-3.5, y:cy, width:7, height:6, rx:1.8, fill:pal.white.left},g);
        el("ellipse", {cx,cy,rx:3.1,ry:1.6,fill:pal.wood.left,stroke:pal.white.top,"stroke-width":1},g);
      }
    }
  }

  function furnitureDepth(boxes, x, y, width, height, step) {
    // 采用精确逐像素等距射线深度的盒子交集（避免宽桌角深污染整个包围盒）
    const cols = Math.ceil(width / step), rows = Math.ceil(height / step);
    const out = new Float32Array(cols * rows).fill(-Infinity);
    const ratio = ISO.hh / ISO.hw;
    for (const b of boxes) {
      const x0 = b.x0 * ISO.hw, x1 = b.x1 * ISO.hw, y0 = b.y0 * ISO.hw, y1 = b.y1 * ISO.hw;
      const z0 = Math.min(b.z0, b.z1), z1 = Math.max(b.z0, b.z1);
      const left = Math.max(0, Math.ceil((x0 - y1 - x) / step - 0.5));
      const right = Math.min(cols, Math.floor((x1 - y0 - x) / step - 0.5) + 1);
      if (left >= right) continue;
      const top = Math.max(0, Math.ceil(((x0 + y0) * ratio - z1 - y) / step - 0.5));
      const bottom = Math.min(rows, Math.floor(((x1 + y1) * ratio - z0 - y) / step - 0.5) + 1);
      for (let r = top; r < bottom; r++) {
        const v = y + (r + 0.5) * step, near = (v + z1) / ratio, far = (v + z0) / ratio;
        for (let c = left; c < right; c++) {
          const u = x + (c + 0.5) * step;
          const lo = Math.max(2 * x0 - u, 2 * y0 + u, far);
          const hi = Math.min(2 * x1 - u, 2 * y1 + u, near);
          const idx = r * cols + c;
          if (hi >= lo && hi > out[idx]) out[idx] = hi;
        }
      }
    }
    return out;
  }

  function buildSeatedRig(actor, seatItem, layoutItems, poseMode) {
    const fx = actor.facing?.[0] ?? 0, fy = actor.facing?.[1] ?? -1;
    const x = seatItem.x, y = seatItem.y;
    const z = Number(seatItem.surface || 0.46);
    const hip = 0.104;
    const world = ([lf, fw, up]) => [
      x + (fy * lf + fx * fw) / 10.0,
      y + (-fx * lf + fy * fw) / 10.0,
      z + up,
    ];
    const spine = (h, side = 0, fwd = 0) => [side, fwd, hip + h];
    const working = poseMode === "computer";
    const reach = 0.54;
    const hDesk = 0.76 - z;
    const pts = {
      pelvis: world(spine(0.035)),
      chest: world(spine(0.30)),
      head: world(spine(0.814)),
      hair: world(spine(0.816, 0, -0.067)),
    };
    for (const [sign, side] of [[-1, "right"], [1, "left"]]) {
      const knee = [sign * 0.11, 0.413, hip + 0.012];
      const ankle = [sign * 0.112, 0.395, Math.max(0.098 - z, hip - 0.54)];
      const toe = [ankle[0], ankle[1] + 0.155, ankle[2] - 0.038];
      const elbow = working ? [sign * 0.24, 0.085, hip + 0.195] : spine(0.222, sign * 0.238, 0.034);
      const wrist = working ? [sign * 0.17, reach - 0.085, hDesk + 0.057] : spine(0.115, sign * 0.155, 0.305);
      const palm = working ? [sign * 0.15, reach, hDesk + 0.036] : spine(0.115, sign * 0.155, 0.385);
      pts[side + "_knee"] = world(knee);
      pts[side + "_ankle"] = world(ankle);
      pts[side + "_toe"] = world(toe);
      pts[side + "_shoulder"] = world(spine(0.51, sign * 0.206));
      pts[side + "_elbow"] = world(elbow);
      pts[side + "_wrist"] = world(wrist);
      pts[side + "_palm"] = world(palm);
    }
    return {
      id: actor.id || "main_user",
      pixelModel: actor.model || "user",
      pixelDir: RoomPixel.direction([fx, fy]),
      pixelPose: {
        anchor: [x, y, z],
        posture: "sit",
        map_kind: "chair",
        facing: [fx, fy],
        work: working ? { kind: "desk", reach, z: 0.76 } : null,
        appearance: { ...actor.looks?.sit, expression: working ? "focus" : "neutral" },
        contacts: { points: pts, props: [], working: working ? ["left", "right"] : [] },
      },
    };
  }

  function drawActor(actorLayer, actorState, layout, depthBoxes) {
    actorLayer.replaceChildren();
    const xy = actorState.xy || [0.352, 0.55];
    const facing = actorState.facing || [0.7, -0.7];
    const seated = actorState.posture === "sit" && actorState.seat_id;
    const seatItem = seated ? (layout.items || []).find(i => i.id === actorState.seat_id) : null;
    const look = actorState.looks?.[seatItem ? 'sit' : 'stand'] || {};
    const model = actorState.model || "user";
    // 与本体一致：没有任何整身图匹配时只画棋子，不冒充另一套衣服。
    if (look.match === null) {
      const height = seatItem ? Number(seatItem.surface || 0.46) * ISO.pixelsPerMetre : 0;
      const ag = el('g', { class: 'uo-actor' }, actorLayer);
      el('path', { d: 'M-9 0 Q-7 -33 0 -18 Q7 -33 9 0 Z', fill: '#5fb3d9' }, ag);
      el('circle', { cx: 0, cy: -27, r: 11, fill: '#172332', stroke: '#5fb3d9', 'stroke-width': 2 }, ag);
      el('text', { x: 0, y: -23, 'text-anchor': 'middle', fill: '#edfaff', 'font-size': 11 }, ag).textContent = '我';
      ag.moveTo = (x, y) => {
        const [u, v] = iso(x, y, height);
        ag.style.transform = `translate(${u}px, ${v}px)`;
      };
      ag.moveTo(...xy);
      return ag;
    }

    if (seatItem && typeof RoomPixel !== "undefined") {
      const p = iso(seatItem.x, seatItem.y, Number(seatItem.surface || 0.46) * ISO.pixelsPerMetre);
      const ag = el("g", { class: "uo-actor", style: `transform: translate(${p[0].toFixed(1)}px, ${p[1].toFixed(1)}px)` }, actorLayer);
      const rigActor = buildSeatedRig(actorState, seatItem, layout.items || [], actorState.pose_mode || "sit");
      const url = RoomPixel.stillFrame(rigActor, depthBoxes, iso, ISO, furnitureDepth);
      const img = el("image", { href: url, x: -96, y: -96, width: 192, height: 192, style: "image-rendering:pixelated", "pointer-events": "none" }, ag);
      if (actorState.pose_mode === "computer" && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        const left = RoomPixel.stillFrame(rigActor, depthBoxes, iso, ISO, furnitureDepth, 0, "left");
        const right = RoomPixel.stillFrame(rigActor, depthBoxes, iso, ISO, furnitureDepth, 0, "right");
        const frames = [url, left, url, right];
        let step = 0;
        setTimeout(function typeAnim() {
          if (!img.isConnected) return;
          if (!document.hidden) img.setAttribute("href", frames[++step % 4]);
          setTimeout(typeAnim, 220);
        }, 220);
      }
      return ag;
    }

    const p = iso(xy[0], xy[1], 0);
    const ag = el("g", { class: "uo-actor", style: `transform: translate(${p[0].toFixed(1)}px, ${p[1].toFixed(1)}px)` }, actorLayer);
    el("ellipse", { cx: 0, cy: 2, rx: 14, ry: 6, fill: "rgba(0,0,0,0.28)" }, ag);
    if (typeof RoomPixel !== "undefined") {
      const sprite = el("image", { x: -48, y: -111, width: 96, height: 128, style: "image-rendering:pixelated", "pointer-events": "none" }, ag);
      const dir = RoomPixel.direction(facing);
      let cancel = RoomPixel.play(sprite, dir, false, model, [], look);
      let lastDir = dir, lastWalk = false;
      ag.moveTo = (nx, ny, nf, moving) => {
        const pt = iso(nx, ny, 0);
        ag.style.transform = `translate(${pt[0].toFixed(1)}px, ${pt[1].toFixed(1)}px)`;
        const ndir = RoomPixel.direction(nf);
        if (moving) {
          if (cancel) { cancel(); cancel = null; }
          RoomPixel.travel(sprite, ndir, model, [], look, nx, ny);
        } else if (ndir !== lastDir || lastWalk !== moving) {
          cancel?.();
          cancel = RoomPixel.play(sprite, ndir, false, model, [], look);
        }
        lastDir = ndir; lastWalk = moving;
      };
    }
    return ag;
  }

  function typingAtDesk(person) {
    return person.pose_mode === 'computer' && !person.needs_attention &&
      (!person.work_state || person.work_state === 'tool' || person.work_state === 'dispatching');
  }

  function screenMode(it, state) {
    const employee = it.seat && state.staff?.find(p => p.busy && p.seat_id === it.seat);
    if (employee) return typingAtDesk(employee) ? 'active' : 'standby';
    if (!state.hideActor && it.seat && it.seat === state.actor?.seat_id) {
      return state.actor.pose_mode === "computer" ? "active" : state.computer_mode || "standby";
    }
    return it.id === "main_workstation" && !state.hideActor ? state.computer_mode || "off" : "off";
  }

  // 站立者按脚底位置插入家具之间；坐姿的遮挡由 RoomPixel 逐像素计算。
  function placeStanding(cache, node, x, y) {
    const u = x - y, margin = 15 / ISO.hw;
    const front = cache.ordered.find(({it, bounds: [l,r,t,b]}) => it.collision !== false &&
      x <= r && y <= b && u >= l - b - margin && u <= r - t + margin);
    const next = front?.node || null;
    if (node.parentNode !== cache.furnLayer || node.nextSibling !== next) cache.furnLayer.insertBefore(node, next);
  }

  const accents = {jade:'#64e1b5', blue:'#77caff', gold:'#ffcc71', rose:'#ff97ab', violet:'#c3a5ff', slate:'#b0c1db'};
  // 未配置模型时使用几何小人，不借用主管的身体、衣服和头像。
  function drawFigure(parent, p, seat) {
    const [x,y] = iso(...p.xy), color = accents[p.color] || accents.jade;
    const [fx,fy] = p.facing || [1,0], dir = Math.sign(fx-fy) || 1;
    const typing = typingAtDesk(p) && seat;
    const rise = seat ? (Number(seat.surface)||.46)*ISO.pixelsPerMetre : 25;
    const body = el('g',{class:'uo-actor uo-figure','data-pose':seat?'sit':'stand',
      transform:'translate('+x+' '+(y-rise)+') scale('+dir+' 1)'},parent);
    const edge = mix(color,'#0e2337',.66), mid = mix(color,'#0e2337',.27);
    const bead = (cx,cy,r,fill,owner=body) => el('circle',{cx,cy,r,fill},owner);
    const limb = (points,stroke,width) => el('polyline',{points:pts(points),fill:'none',stroke,
      'stroke-width':width,'stroke-linecap':'round','stroke-linejoin':'round'},body);
    if (!seat) el('ellipse',{cy:rise,rx:15,ry:6,fill:'#162336',opacity:.25},body);
    for(const sign of [1,-1]) {
      const foot = sign*5+(seat?13:0), knee = seat ? -1 : rise*.46;
      limb([[sign*4,0],[foot,knee],[foot,rise-4]],edge,7);
      limb([[foot,rise-4],[foot+3,rise-4]],'#263c4b',6);
    }
    el('rect',{x:-11,y:-26,width:22,height:29,rx:8,fill:mid,stroke:edge,'stroke-width':1.2},body);
    el('rect',{x:-9,y:-26,width:19,height:23,rx:7,fill:color},body);
    if (fx+fy>=0) el('rect',{x:3,y:-19,width:5,height:7,rx:1,fill:'#edf7ff'},body);
    for(const sign of [1,-1]) {
      const x = seat ? 16+sign*5 : sign*13, y = typing ? -17-sign*3 : -5;
      limb([[sign*8,-18],[sign*12,-9],[x,y]],mid,6);
      const hand = bead(x,y,3.7,'#e6f6ff');
      if (typing) { hand.setAttribute('class','uo-tap'); hand.style.animationDelay=sign>0?'-.25s':'0s'; }
    }
    bead(0,-38,14.5,edge);
    bead(0,-39,13.4,mix(color,'#ffffff',.4));
    bead(-3,-42,10.1,mix(color,'#ffffff',.61));
    if (fx+fy>=0) {
      el('rect',{x:-6,y:-43,width:19,height:10,rx:5,fill:edge},body);
      for (const x of [1,8]) bead(x,-38,1.65,'#fff');
    }
  }

  function staffBadge(parent, person, x, y, plan, geometric) {
    const kind = person.work_state || (person.busy ? '' : 'idle');
    const urgent = person.needs_attention ?? (kind === 'waiting_user' || kind === 'error');
    const label = OFFICE_ACTIVITIES[kind] || (person.busy ? '工作中' : '空闲');
    const details = person.activity && person.activity !== label ? Array.from(person.activity).slice(0,80).join('') : '';
    const title = [(person.name || person.id) + ' · ' + label, details].filter(Boolean).join('\n');
    const color = accents[person.color] || accents.jade;
    const g = el('g', {class:'uo-staff', 'data-staff':person.id, 'data-busy':String(!!person.busy),
      'data-work-state':kind, 'data-needs-attention':String(urgent), transform:'translate('+x+','+(y+(plan ? 0 : geometric ? 8 : -10))+')',
      role:'button', 'aria-label':title, tabindex:0},parent);
    if (plan) {
      el('circle',{class:'uo-hit',r:11,fill:color,stroke:'#152b42','stroke-width':2},g);
    } else {
      // 只命中身体附近，不让 192px 透明画布挡住相邻电脑。
      el('rect',{class:'uo-hit',x:-14,y:-84,width:28,height:geometric?74:94,rx:11,fill:'transparent'},g);
    }
    officeSignal(g,urgent && kind!=='error' ? 'waiting_user' : kind,plan?11:15,plan?-15:-88,urgent);
    const stage = parent.ownerSVGElement.parentElement;
    // 提示使用屏幕像素，缩放和监控小窗中仍可读，也不会遮挡旁边工位的点击。
    const show = () => {
      stage.querySelector('.uo-staff-tip')?.remove();
      const tip = document.createElement('div');
      tip.className = 'uo-staff-tip';
      tip.dataset.for = person.id;
      tip.setAttribute('aria-hidden','true');
      tip.textContent = title;
      stage.append(tip);
      const a = g.getBoundingClientRect(), b = stage.getBoundingClientRect();
      tip.style.left = Math.max(0,Math.min(b.width-tip.offsetWidth,a.left-b.left+(a.width-tip.offsetWidth)/2))+'px';
      const above = a.top-b.top-tip.offsetHeight-8;
      tip.style.top = Math.max(0,above>=0 ? above : Math.min(a.bottom-b.top+8,b.height-tip.offsetHeight))+'px';
    };
    const hide = () => {
      const tip = stage.querySelector('.uo-staff-tip');
      if (tip?.dataset.for === person.id) tip.remove();
    };
    g.addEventListener('mouseenter',show);
    g.addEventListener('mouseleave',hide);
    g.addEventListener('focus',show);
    g.addEventListener('blur',hide);
    const open = ev => {
      ev.stopPropagation();
      hide();
      const cache = g.ownerSVGElement._uoCache;
      cache.onStaffClick?.(cache.people.get(person.id));
    };
    g.addEventListener('click',open);
    g.addEventListener('keydown',ev=>{ if (ev.key==='Enter'||ev.key===' ') { ev.preventDefault(); open(ev); } });
    return g;
  }

  function drawStaff(svg, state, click, plan = false) {
    const cache = svg._uoCache;
    const people = (state.staff || []).filter(p => Array.isArray(p.xy)).sort((a,b) => a.xy[0]+a.xy[1]-b.xy[0]-b.xy[1]);
    cache.people = new Map(people.map(p=>[p.id,p]));
    cache.onStaffClick = click;
    // 轮询未变化时保留角色、打字动画与键盘焦点。
    const sig = JSON.stringify([!!click, people]);
    if (sig === cache.peopleSig) return;
    cache.peopleSig = sig;
    svg.parentElement.querySelector('.uo-staff-tip')?.remove();
    const focused = svg.contains(document.activeElement) && document.activeElement.dataset.staff;
    for (const layer of cache.staffLayers || []) layer.remove();
    const badges = el('g', {class:'uo-staff-labels','pointer-events':click?'auto':'none'},svg);
    cache.staffLayers = [badges];
    for (const p of people) {
      const persona = String(p.persona || '').trim().toLowerCase();
      const geometric = !['claudia','charlotte','gemina'].includes(persona);
      if (!plan) {
        const layer = el('g', {class:'uo-staff-body','pointer-events':'none'},svg);
        cache.staffLayers.push(layer);
        if (geometric) drawFigure(layer,p,p.posture==='sit' && state.layout.items.find(i=>i.id===p.seat_id));
        else drawActor(layer,{...p,model:persona,pose_mode:typingAtDesk(p)?'computer':'standby'},state.layout,cache.depthBoxes);
        if (p.posture !== 'sit') placeStanding(cache,layer,...p.xy);
      }
      const badge = staffBadge(badges,p,...(plan ? pl(...p.xy) : iso(...p.xy)),plan,geometric);
      if (!click) badge.removeAttribute('tabindex');
    }
    svg.append(badges);
    if (focused && click) badges.querySelector('[data-staff="'+CSS.escape(focused)+'"]')?.focus({preventScroll:true});
  }

  function drawPlanView(svg, state) {
    const {w,d} = dimensions(state.layout);
    const plan = { ...PLAN, w:w*PLAN.w, h:d*PLAN.w };
    svg.setAttribute("viewBox", [70,36,plan.w+80,plan.h+80].join(' '));
    const pal = getPalette(state.light || "day", state.layout);
    const bgLayer = el("g", { class: "uo-bg" }, svg);
    el("rect", { x: plan.x - 12, y: plan.y - 12, width: plan.w + 24, height: plan.h + 24, rx: 8, fill: pal.wallTop, stroke: pal.stroke, "stroke-width": 1.6 }, bgLayer);
    el("rect", { x: plan.x, y: plan.y, width: plan.w, height: plan.h, fill: pal.floor, stroke: pal.stroke, "stroke-width": 2 }, bgLayer);
    for (let i = 1; i < w*10; i++) {
      const x = plan.x + PLAN.w*i/10;
      el("line", { x1: x, y1: plan.y, x2: x, y2: plan.y + plan.h, stroke: pal.floorLine }, bgLayer);
    }
    for (let j = 1; j < d*10; j++) {
      const y = plan.y + PLAN.w*j/10;
      el("line", { x1: plan.x, y1: y, x2: plan.x + plan.w, y2: y, stroke: pal.floorLine }, bgLayer);
    }
    const itemsLayer = el("g", { class: "uo-items" }, svg);
    for (const it of (state.layout?.items || [])) {
      const b = boundsOf(it);
      const [px, py] = pl(b.x0, b.y0), [px2, py2] = pl(b.x1, b.y1);
      const pw = Math.max(12, px2 - px), ph = Math.max(12, py2 - py);
      const g = el("g", { class: "uo-furn", "data-furniture": it.id }, itemsLayer);
      const fill = it.kind === "curtain_window" ? "#7bb5dc" : it.kind === "glass_door" ? "#9bd2ee"
        : it.kind === "glass_table" ? "rgba(145,188,215,0.45)"
        : ["workstation", "desk_wing", "meeting_table"].includes(it.kind) ? pal.wood.top : pal.slate.top;
      el("rect", { x: px, y: py, width: pw, height: ph, rx: 3, fill, stroke: pal.stroke, "stroke-width": 1.3, class: "uo-hl" }, g);
      if (it.kind === "workstation") {
        // 平面图上的双屏与键盘轮廓
        const active = screenMode(it, state) === "active";
        const q = localTurn(it), w = q%2 ? ph : pw, h = q%2 ? pw : ph;
        const top = el('g', { transform:'translate('+(px+pw/2)+','+(py+ph/2)+') rotate('+(q*90)+')' },g);
        for (const sign of [-1,1]) {
          el("line", { x1: sign*w*.25, y1: 12-h/2, x2: sign*w*.02, y2: 10-h/2,
            stroke: active ? "#38bdf8" : "#1f2937", "stroke-width": 4 }, top);
        }
        el("rect", { x: -w*.14, y: h*.02, width: w*.26, height: 10, rx: 2, fill: "#1e293b" }, top);
      }
      bindItemEvents(g, it, svg);
    }
    const routeLayer = el("g", { class: "uo-route-layer", style: "pointer-events:none" }, svg);
    if (state.hideActor) return {mode:'plan', actorNode:null, depthBoxes:[], routeLayer};
    const actorLayer = el("g", { class: "uo-actors" }, svg);
    const [ax, ay] = pl(...(state.actor?.xy || [0.352, 0.55]));
    const f = state.actor?.facing || [1, 0];
    const fl = Math.hypot(f[0], f[1]) || 1;
    const fx = (f[0] / fl) * 14, fy = (f[1] / fl) * 14;
    const ag = el("g", { class: "uo-actor", style: `transform: translate(${ax.toFixed(1)}px, ${ay.toFixed(1)}px)` }, actorLayer);
    el("circle", { cx: 0, cy: 0, r: 11, fill: "#3d8fb8", stroke: "#ffffff", "stroke-width": 2.2 }, ag);
    const dirDot = el("circle", { cx: fx.toFixed(1), cy: fy.toFixed(1), r: 3.4, fill: "#e0f2fe", stroke: "#0f172a", "stroke-width": 1 }, ag);
    ag.moveTo = (nx, ny, nf) => {
      const [u, v] = pl(nx, ny);
      ag.style.transform = `translate(${u.toFixed(1)}px, ${v.toFixed(1)}px)`;
      if (nf) {
        const nl = Math.hypot(nf[0], nf[1]) || 1;
        dirDot.setAttribute("cx", ((nf[0] / nl) * 14).toFixed(1));
        dirDot.setAttribute("cy", ((nf[1] / nl) * 14).toFixed(1));
      }
    };
    return { mode: "plan", actorNode: ag, depthBoxes: [], routeLayer };
  }

  function bindItemEvents(g, it, svg) {
    g.addEventListener("mouseenter", () => svg._callbacks.onHover?.(it));
    g.addEventListener("mouseleave", () => svg._callbacks.onHover?.(null));
    g.addEventListener("click", ev => { ev.stopPropagation(); svg._callbacks.onClickItem?.(it, ev); });
    g.addEventListener("contextmenu", ev => { ev.preventDefault(); ev.stopPropagation(); svg._callbacks.onContextItem?.(it, ev); });
  }

  let sceneId = 0;
  function render(container, state, options = {}) {
    if (!container || !state?.layout) return null;
    const mode = options.mode === "plan" ? "plan" : "iso";
    const light = options.light || "day";
    const callbacks = options.callbacks || {};
    const staffClick = options.onStaffClick || callbacks.onStaffClick;
    container.dataset.light = light;
    let svg = container.querySelector("svg.urban-svg");
    if (!svg) {
      container.replaceChildren();
      svg = el("svg", { class: "urban-svg", role: "group", "aria-label": "办公室" }, container);
    }
    svg._callbacks = callbacks;
    const {w,d} = dimensions(state.layout);
    const sameSize = svg.dataset.roomSize === [w,d].join();
    svg.dataset.roomSize = [w,d].join();

    if (mode === "plan") {
      delete svg.dataset.staticSig;
      svg._uoCache = null;
      const preserveVb = sameSize && options.preserveView && svg.dataset.lastMode === "plan" ? svg.getAttribute("viewBox") : "";
      svg.dataset.lastMode = "plan";
      svg.replaceChildren();
      const res = drawPlanView(svg, { ...state, light });
      if (preserveVb) svg.setAttribute("viewBox", preserveVb);
      svg._uoCache = { routeLayer: res.routeLayer };
      drawStaff(svg, state, staffClick, true);
      return res;
    }

    const staticSig = JSON.stringify([mode, light, state.layout]);
    if (svg.dataset.staticSig !== staticSig || !svg._uoCache || svg.dataset.lastMode !== "iso") {
      svg.dataset.staticSig = staticSig;
      const preserveVb = sameSize && options.preserveView && svg.dataset.lastMode === "iso" ? svg.getAttribute("viewBox") : "";
      svg.dataset.lastMode = "iso";
      const extent = [ISO.ox - ISO.hw*d - 36, 0, (w+d)*ISO.hw + 72, ISO.oy + (w+d)*ISO.hh + 48];
      svg.setAttribute("viewBox", preserveVb || extent.join(' '));
      svg.replaceChildren();
      const defs = el("defs", {}, svg);
      const pal = getPalette(light, state.layout);
      const bgLayer = el("g", { class: "uo-bg" }, svg);
      drawShell(defs, bgLayer, pal, state.layout);

      const depthBoxes = [];
      const furnLayer = el("g", { class: "uo-furn-layer" }, svg);
      const devices = new Map();
      const routeLayer = el("g", { class: "uo-route-layer", style: "pointer-events:none" }, svg);
      const actorLayer = el("g", { class: "uo-actor-layer" }, svg);

      // 先按占地的偏序绘制，不能只比较中心点。桌面小件紧跟承托它的桌板，
      // 不额外增加全局深度，否则会盖住桌前的人和椅背。
      const parts = state.layout.items.map(it => {
        const {x0, x1, y0, y1} = boundsOf(it);
        return { it, bounds: [x0, x1, y0, y1, 0, 1], accessories: [] };
      });
      const bases = parts.filter(({it}) => {
        if (!["office_phone", "inbox_tray"].includes(it.kind)) return true;
        const base = parts.find(({it: parent, bounds: [l,r,t,b]}) =>
          ["workstation", "desk_wing"].includes(parent.kind) && l <= it.x && it.x <= r && t <= it.y && it.y <= b);
        if (base) base.accessories.push(it);
        return !base;
      });
      bases.sort((a,b) => a.it.x + a.it.y - b.it.x - b.it.y);
      // 地毯不参与立体遮挡排序，避免扩展到家具下方后盖住桌椅。
      const ordered = [...bases.filter(p=>p.it.kind==='rug'), ...depthOrder(bases.filter(p=>p.it.kind!=='rug'))];
      const shadows = el("g", { class: "uo-shadows", "pointer-events": "none" }, bgLayer);
      for (const part of ordered) for (const it of [part.it, ...part.accessories]) {
        const g = el("g", { class: "uo-furn", "data-furniture": it.id }, furnLayer);
        if (it.kind === 'rug' && !container.classList.contains('camera-stage')) g.setAttribute('pointer-events','none');
        if (part.it === it) part.node = g;
        drawFurniture(g, it, pal, state, depthBoxes);
        for (const shadow of g.querySelectorAll('[filter="url(#uo-soft-shadow)"]')) shadows.append(shadow);
        // 设备随所属家具接收点击，显示器和指示灯不会把点击透传到地板。
        if (["workstation", "inbox_tray", "e_whiteboard"].includes(it.kind)) {
          devices.set(it.id, el("g", { class: "uo-dyn-layer" }, g));
        }
        bindItemEvents(g, it, svg);
      }
      // 同页多路监控需各用自己的渐变、裁切及阴影，不能引用首个房间的天空。
      const suffix = '-' + (++sceneId);
      for (const def of defs.children) if (def.id) def.id += suffix;
      for (const n of svg.querySelectorAll('[fill^="url("], [filter], [clip-path]')) {
        for (const attr of ['fill','filter','clip-path']) {
          const url = n.getAttribute(attr);
          if (url?.startsWith('url(#uo-')) n.setAttribute(attr,url.slice(0,-1)+suffix+')');
        }
      }
      svg._uoCache = { pal, depthBoxes, devices, routeLayer, actorLayer, furnLayer, ordered };
    }

    const cache = svg._uoCache;
    // 更新动态设备与角色层（不重建墙体、天空与静态家具）

    const pal = cache.pal;
    for (const it of (state.layout.items || [])) {
      const device = cache.devices.get(it.id);
      if (!device) continue;
      const status = it.kind === 'workstation' ? screenMode(it,state) : it.kind === 'inbox_tray' ? state.unread || 0 : state.tasks_active || 0;
      if (device.dataset.status === String(status)) continue;
      device.dataset.status = String(status);
      device.replaceChildren();
      if (it.kind === "workstation") {
        const {b,iso} = furnitureFrame(it);
        drawMonitor(device, b.cx - 0.048, b.y0 + 0.026, -8, 36.6, pal, status, iso);
        drawMonitor(device, b.cx + 0.048, b.y0 + 0.026, 8, 36.6, pal, status, iso);
      } else if (it.kind === "inbox_tray" && (state.unread || 0) > 0) {
        const bp = iso(it.x, it.y, 49);
        el("circle", { cx: bp[0], cy: bp[1], r: 4.5, fill: "#f59e0b", stroke: "#fff", "stroke-width": 1.2, class: "uo-led-pulse" }, device);
      } else if (it.kind === "e_whiteboard") {
        const {b,iso} = furnitureFrame(it);
        const active = state.tasks_active || 0;
        for (let r = 0; r < 4; r++) {
          const z = 65 - r * 10, point = dy => iso(b.cx + 0.008, b.y1 - dy, z);
          const [cx,cy] = point(0.025);
          el("circle", {cx, cy, r: 2.1, fill: r < active ? "#62e7ba" : "#507289"}, device);
          el("polyline", { points: pts([point(0.042),point([0.14,0.10,0.127,0.084][r])]),
            stroke: r < active ? "#5fc4e8" : "#507289", "stroke-width": 2, "stroke-linecap": "round" }, device);
        }
      }
    }
    const {actorLayer} = cache;
    actorLayer.setAttribute("pointer-events", "none");
    if (state.hideActor) actorLayer.replaceChildren();
    const actorNode = state.hideActor ? null : drawActor(actorLayer, state.actor || {}, state.layout, cache.depthBoxes);
    if (actorNode?.moveTo && state.actor?.posture !== "sit") {
      const place = (x, y) => placeStanding(cache, actorLayer, x, y);
      place(...(state.actor?.xy || [0.352, 0.55]));
      const move = actorNode.moveTo;
      actorNode.moveTo = (x, y, ...args) => { place(x, y); move(x, y, ...args); };
    } else if (actorLayer.parentNode !== svg) svg.append(actorLayer);
    drawStaff(svg,state,staffClick);
    return { mode: "iso", actorNode, depthBoxes: cache.depthBoxes, routeLayer: cache.routeLayer };
  }

  function drawRoute(container, ptsList, mode) {
    const svg = container?.querySelector("svg.urban-svg");
    const layer = svg?._uoCache?.routeLayer || svg?.querySelector(".uo-route-layer");
    if (!layer) return;
    layer.replaceChildren();
    if (!ptsList || !ptsList.length) return;
    const screenPts = ptsList.map(([x, y]) => (mode === "plan" ? pl(x, y) : iso(x, y, 1)));
    el("polyline", {
      points: pts(screenPts), fill: "none", stroke: "#5fb3d9",
      "stroke-width": 2.2, "stroke-dasharray": "4 5", "stroke-linecap": "round", opacity: 0.78,
    }, layer);
    const end = screenPts[screenPts.length - 1];
    el("ellipse", { cx: end[0], cy: end[1], rx: 7, ry: 3.5, fill: "rgba(95,179,217,0.3)", stroke: "#5fb3d9", "stroke-width": 1.6 }, layer);
  }

  return { ISO, PLAN, ROOM_W, ROOM_D, iso, unprojectIso, pl, unprojectPlan, render, drawRoute };
})();
"""


def urban_js_bundle():
    """都市办公室专用前端引擎（仅复用 RoomPixel 与 RoomView，保留住宅版不受修改）。"""
    return PIXEL_JS + "\n" + VIEW_JS + _OFFICE_SHARED_JS + _URBAN_OFFICE_JS

