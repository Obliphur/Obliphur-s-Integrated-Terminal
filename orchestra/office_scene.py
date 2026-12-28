"""P15 复用 OIT 小屋（平面图与 2.5D 等距剖面图）并提供 Orchestra 通用默认办公室。"""
import copy
import json
from pathlib import Path

from comm.room_space import ISO, map_layout
from pages.room_scene import SCENE_CSS, SCENE_JS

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
"""
    return bridge_css + "\n" + SCENE_CSS


_OFFICE_ADAPTER_JS = r"""
window.OrchestraOffice = (() => {
  const GENERIC_LAYOUT = __GENERIC_LAYOUT__;
  const PALETTES = __THEME_PALETTES__;
  const STATE_LABELS = {
    idle: '空闲',
    thinking: '思考中',
    tool: '执行工具',
    dispatching: '下发任务',
    waiting_sub: '等待下属',
    review: '审核中',
    waiting_user: '等待用户',
    error: '异常',
  };

  function actorAnchorForState(kind, isMain) {
    if (isMain) return { x: 0.54, y: 0.61, z: 4 };
    if (kind === 'dispatching' || kind === 'waiting_user' || kind === 'waiting_sub') {
      return { x: 0.16, y: 0.78, z: 4 };
    }
    if (kind === 'thinking' || kind === 'tool' || kind === 'review' || kind === 'error') {
      return { x: 0.42, y: 0.24, z: 4 };
    }
    return { x: 0.68, y: 0.30, z: 4 };
  }

  function buildState(roomObj, roomState, themeKey, layoutOverride = null) {
    const kind = roomState?.kind || 'idle';
    const isMain = roomObj?.id === 'main';
    const pal = PALETTES[themeKey] || PALETTES.jade;
    const layout = layoutOverride || GENERIC_LAYOUT;
    const active = kind !== 'idle';
    const opLabel = roomState?.op || STATE_LABELS[kind] || '';
    const waitBadge = roomState?.progress || '';
    const actorName = roomObj?.persona ? `${roomObj.name} · ${roomObj.persona}` : (roomObj?.name || '工位');
    const deskItems = active || (roomState?.artifacts_count > 0) ? [{ id: 'task_doc', name: roomState?.task_title || '在办工作' }] : [];
    const occ = {
      id: roomObj?.id || 'worker',
      name: actorName,
      is_me: isMain,
      anchor: actorAnchorForState(kind, isMain),
      position: opLabel,
      activity: active ? (waitBadge ? `${opLabel} (${waitBadge})` : opLabel) : '',
    };
    const hasMem = !!(roomObj?.memory || roomObj?.auto_work_memory || roomObj?.auto_persona_memory);
    return {
      room: {
        id: roomObj?.id || 'office',
        name: roomObj?.name || '通用办公室',
        locked_inside: !!(roomObj?.paused || kind === 'error'),
      },
      colors: { ...pal, accent: pal.accent },
      layout,
      lamp_mode: kind === 'idle' ? 'off' : 'lamp',
      show_pin_avatar: false,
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
    const light = options.light || 'day';
    const themeKey = options.theme || 'jade';
    const state = buildState(roomObj, roomState, themeKey, options.layout || null);
    window.RoomScene.render(container, state, {
      mode,
      light,
      quarter: 0,
      onClickFacility: options.onClickFacility,
      onClickActor: options.onClickActor,
      onHover: options.onHover,
    });
    return true;
  }

  return { GENERIC_LAYOUT, STATE_LABELS, buildState, render };
})();
"""


def js_bundle():
    """返回完整 OIT 小屋脚本与 Orchestra 通用办公室适配器。"""
    adapter = (
        _OFFICE_ADAPTER_JS
        .replace("__GENERIC_LAYOUT__", json.dumps(GENERIC_OFFICE_LAYOUT, ensure_ascii=False))
        .replace("__THEME_PALETTES__", json.dumps(THEME_PALETTES, ensure_ascii=False))
    )
    return SCENE_JS + "\n" + adapter
