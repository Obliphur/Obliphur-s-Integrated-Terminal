'use strict';
const $ = id => document.getElementById(id);
const desktop = typeof desktopKey !== 'undefined';
const token = desktop ? '' : (location.hash.slice(1) || (() => { try { return sessionStorage.getItem('orchestraToken') || ''; } catch { return ''; } })());
if (!desktop && token) {
  try { sessionStorage.setItem('orchestraToken', token); } catch {}
}

let callId = 0;
const calls = new Map();
let noticeTimer = 0;
let navSeq = 0;
let navTargetKey = '';
let moveAnim = 0;
let flushTimer = 0;
let pollTimer = 0;
let wfPopup = !desktop && window.opener?.name === 'orchestra_workflow' ? window.opener : null;
let wfWatchTimer = 0;
const activeKeys = new Set();
const wfChannel = !desktop && typeof window !== 'undefined' && typeof window.BroadcastChannel === 'function'
  ? new window.BroadcastChannel('orchestra_workflow') : null;

const roomWidth = () => (appState.state?.layout?.room_w_m || 10) / 10;
const roomDepth = () => (appState.state?.layout?.room_d_m || 8) / 10;
const ACTOR_R = 0.036;
const SPAWN = [0.352, 0.55];
const WALK_SPEED = 0.21;

const appState = {
  canvas: (desktop ? desktopView.orchestraCanvas : localStorage.orchestraCanvas) || 'default',
  canvasName: '主画布',
  canvases: [],
  rooms: [],
  state: null,
  unread: 0,
  tasksActive: 0,
  tasksTotal: 0,
  attention: 0,
  workflowOpen: Boolean(wfPopup),
  nearItem: null,
  hoverItem: null,
  lastPersistedXy: [...SPAWN],
  viewBox: null,
  renderHandle: null,
};

function el(tag, text = '', cls = '') {
  const n = document.createElement(tag);
  if (text !== '' && text !== null && text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

function button(text, action, cls = '') {
  const b = el('button', text, cls);
  b.type = 'button';
  b.onclick = e => {
    if (b.dataset.pending) return;
    const res = action(e);
    if (res?.then) {
      b.dataset.pending = '1';
      return res.catch(err => notify(err.message)).finally(() => { delete b.dataset.pending; });
    }
  };
  return b;
}

function notify(text) {
  const n = $('notice');
  const host = document.querySelector('dialog[open]') || document.body;
  host.append(n);
  n.textContent = text;
  n.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { n.hidden = true; }, 3200);
}

let officeHidden = false;
if (desktop) {
  window.chrome.webview.addEventListener('message', e => {
    const data = e.data || {};
    if (typeof data.officeHidden === 'boolean') {
      officeHidden = data.officeHidden;
      if (!officeHidden && !$('officeDialog').open) refreshOffice(true);
      return;
    }
    if (data.readerFallback) {
      openReader(data.readerFallback.title, data.readerFallback.text, true);
      return;
    }
    if (data.workflowState) {
      onWorkflowStateChanged(Boolean(data.workflowState.open), data.workflowState.canvas);
      return;
    }
    if (data.officeRefresh) {
      const prevCanvas = appState.canvas;
      if (data.canvas) appState.canvas = data.canvas;
      if (data.canvas && data.canvas !== prevCanvas) activeChatGuard?.();
      refreshOffice(false);
      return;
    }
    const c = calls.get(data.id);
    if (!c) return;
    calls.delete(data.id);
    clearTimeout(c.timer);
    if (data.error) c.reject(Error(data.error));
    else c.resolve(data.data);
  });
}

if (wfChannel) {
  wfChannel.onmessage = ev => {
    const m = ev.data || {};
    if (m.type === 'workflow_closed') onWorkflowStateChanged(false);
    else if (m.type === 'workflow_opened') onWorkflowStateChanged(true, m.canvas);
    else if (m.type === 'board_updated') refreshOffice(false);
  };
}

let boundWorkflowId = '';
if (!desktop && typeof window !== 'undefined') {
  window.addEventListener('message', ev => {
    if (ev.origin !== location.origin) return;
    const m = ev.data || {};
    if ((m.type === 'bind_workflow' || m.type === 'workflow_ready') && ev.source) {
      wfPopup = ev.source;
      if (typeof m.windowId === 'string' && m.windowId) boundWorkflowId = m.windowId;
      onWorkflowStateChanged(true, m.canvas);
      if (m.type === 'workflow_ready' && pendingWorkflowSelect && pendingWorkflowSelect.target === ev.source) {
        const msg = pendingWorkflowSelect;
        pendingWorkflowSelect = null;
        try {
          ev.source.postMessage({ type: 'select_canvas', canvas: msg.canvas, targetWindow: boundWorkflowId, ...msg.extra }, location.origin);
        } catch {}
      }
    }
  });
}

async function api(op, fields = {}) {
  if (desktop) {
    return new Promise((resolve, reject) => {
      const id = ++callId;
      const timer = setTimeout(() => {
        calls.delete(id);
        reject(Error('窗口请求超时'));
      }, 310000);
      calls.set(id, { resolve, reject, timer });
      window.chrome.webview.postMessage({ id, key: desktopKey, request: { op, canvas: appState.canvas, ...fields } });
    });
  }
  const res = await fetch('/api', {
    method: 'POST',
    headers: { 'X-Orchestra': token, 'Content-Type': 'application/json' },
    body: JSON.stringify({ op, canvas: appState.canvas, ...fields }),
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.error || '请求失败');
  return data;
}

function effectiveLight() {
  const pref = appState.state?.prefs?.light || 'auto';
  if (pref !== 'auto') return pref;
  return officeDaylight();
}

function updateClock() {
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, '0');
  const mm = String(now.getMinutes()).padStart(2, '0');
  $('clockPill').textContent = `${hh}:${mm}`;
}

function currentPerspective() {
  return 'iso';
}

function computerMode() {
  const actor = appState.state?.actor || {};
  if (appState.workflowOpen || actor.pose_mode === 'computer') return 'active';
  if (appState.tasksActive > 0 || actor.pose_mode === 'standby' || (actor.posture === 'sit' && actor.seat_id === 'main_chair')) return 'standby';
  return 'off';
}

function renderScene(preserveView = true) {
  const st = appState.state;
  const stage = $('officeStage');
  if (!st || !st.layout) return;
  try {
    if (!window.UrbanOfficeScene) throw Error('场景渲染模块未加载');
    const mode = currentPerspective();
    const light = effectiveLight();
    const sceneState = {
      layout: st.layout,
      staff: appState.rooms.filter(p => p.room === st.current),
      actor: { ...st.actor, looks: appState.outfit?.looks },
      computer_mode: computerMode(),
      unread: appState.unread,
      tasks_active: appState.tasksActive,
      tasks_total: appState.tasksTotal,
    };
    appState.renderHandle = window.UrbanOfficeScene.render(stage, sceneState, {
      mode,
      light,
      preserveView,
      onStaffClick: person => {
        if (person.needs_attention) openToolDialog('open_tasks', person).catch(err => notify(err.message));
        else openMonitor(person.room, person.id, '互动');
      },
      callbacks: {
        onHover: it => { appState.hoverItem = it; updateActionHint(); },
        onClickItem: (it, ev) => onFurnitureClick(it, ev),
        onContextItem: (it, ev) => showContextMenu(it, ev),
      },
    });
    const svg = stage.querySelector('svg.urban-svg');
    if (svg && !appState.viewBox) {
      const parts = (svg.getAttribute('viewBox') || '70 0 800 545').split(/\s+/).map(Number);
      appState.viewBox = { x: parts[0], y: parts[1], w: parts[2], h: parts[3], baseW: parts[2], baseH: parts[3], baseX: parts[0], baseY: parts[1] };
    }
    $('officeFallback').hidden = true;
    updateNearest();
  } catch (err) {
    $('fallbackReason').textContent = err.message || '空间渲染初始化失败';
    $('officeFallback').hidden = false;
  }
}

function applyPayload(data) {
  const oldMode = currentPerspective();
  const prevCanvas = appState.canvas;
  const prevRev = appState.boardRevision;
  appState.canvas = data.canvas || 'default';
  appState.canvasName = data.canvas_name || '主画布';
  appState.canvases = data.canvases || [];
  appState.rooms = data.rooms || [];
  appState.furniture = data.furniture;
  appState.boardRevision = data.board_revision;
  if (prevCanvas !== appState.canvas || prevRev !== appState.boardRevision) activeChatGuard?.();
  if (appState.state?.current !== data.state.current) {
    appState.hoverItem = appState.nearItem = null;
    appState.viewBox = null;
  }
  appState.state = data.state;
  $('spaceDoor').textContent = data.state.spaces[data.state.current].name + ' ▾';
  appState.unread = Number(data.unread || 0);
  appState.tasksActive = Number(data.tasks_active || 0);
  appState.tasksTotal = Number(data.tasks_total || 0);
  appState.attention = Number(data.attention || 0);
  if (desktop && typeof data.workflow_open === 'boolean') appState.workflowOpen = data.workflow_open;
  if (data.state?.actor?.posture !== 'sit' && Array.isArray(data.state?.actor?.xy)) {
    appState.lastPersistedXy = [...data.state.actor.xy];
  }

  $('canvasTitle').textContent = appState.canvasName;
  const attention = $('attentionBtn');
  const needsAttention = appState.rooms.some(p => p.needs_attention);
  attention.hidden = !appState.attention && !needsAttention;
  const label = appState.attention ? '待处理 ' + appState.attention : '待处理';
  if (attention.textContent !== label) attention.textContent = label;
  $('inboxBtn').hidden = !appState.unread;
  const badge = $('inboxBadge');
  badge.textContent = String(appState.unread);
  badge.hidden = appState.unread <= 0;

  if (oldMode !== currentPerspective()) appState.viewBox = null;
  renderScene(true);
  if (data.wardrobe_stamp && appState.wardrobeStamp !== data.wardrobe_stamp) {
    appState.wardrobeStamp = data.wardrobe_stamp;
    loadWardrobe().catch(err => notify(err.message));
  }
  if (data.fallback) notify('上次停留的画布已不存在，已回到默认画布');
}

let refreshSeq = 0;
async function refreshOffice(preserveActor = true) {
  const seq = ++refreshSeq;
  const navigation = navSeq;
  try {
    const data = await api('office_get', { canvas: appState.canvas });
    if (seq !== refreshSeq) return;
    if (data.canvas === appState.canvas && data.state.current === appState.state?.current && appState.state?.actor &&
        (preserveActor || moveAnim || activeKeys.size || navigation !== navSeq)) {
      data.state.actor = structuredClone(appState.state.actor);
    }
    applyPayload(data);
  } catch (err) {
    if (!appState.state) {
      $('fallbackReason').textContent = err.message || '无法连接办公室服务';
      $('officeFallback').hidden = false;
    }
  }
}

function itemBounds(it) {
  const hw = Number(it.w || 0.1) * 0.5;
  const hh = Number(it.h || 0.1) * 0.5;
  return [
    Math.max(0, it.x - hw),
    Math.min(roomWidth(), it.x + hw),
    Math.max(0, it.y - hh),
    Math.min(roomDepth(), it.y + hh),
  ];
}

function walkableLocal(x, y) {
  if (x < ACTOR_R || x > roomWidth() - ACTOR_R) return false;
  if (y < ACTOR_R || y > roomDepth() - ACTOR_R) return false;
  if (appState.rooms.some(p => p.room === appState.state.current && Math.hypot(x-p.xy[0], y-p.xy[1]) < 2*ACTOR_R)) return false;
  for (const it of (appState.state?.layout?.items || [])) {
    if (!it.collision) continue;
    const [x0, x1, y0, y1] = itemBounds(it);
    if (x >= x0 - ACTOR_R && x <= x1 + ACTOR_R && y >= y0 - ACTOR_R && y <= y1 + ACTOR_R) return false;
  }
  return true;
}

function itemFacing(it) {
  if (it.wall === 'north') return [0, 1];
  if (it.wall === 'south') return [0, -1];
  if (it.wall === 'west') return [1, 0];
  if (it.wall === 'east') return [-1, 0];
  const r = Number(it.rot || 0) % 360;
  if (r === 90) return [-1, 0];
  if (r === 180) return [0, -1];
  if (r === 270) return [1, 0];
  return [0, 1];
}

function findItem(id) {
  return (appState.state?.layout?.items || []).find(it => it.id === id) || null;
}

function defaultAction(it) {
  const list = it?.interactions || [];
  return list.find(a => a.default) || list[0] || null;
}

function updateNearest() {
  const actor = appState.state?.actor;
  const stage = $('officeStage');
  if (!actor || !appState.state?.layout) return;
  const [ax, ay] = actor.xy;
  let best = null;
  let bestDist = 0.16;
  for (const it of appState.state.layout.items) {
    if (!(it.interactions && it.interactions.length)) continue;
    if (it.id === 'main_window_city') {
      if (ay < 0.17) {
        const d = ay;
        if (d < bestDist) { bestDist = d; best = it; }
      }
      continue;
    }
    const d = Math.hypot(ax - it.x, ay - it.y);
    if (d < bestDist) { bestDist = d; best = it; }
  }
  appState.nearItem = best;
  for (const node of stage.querySelectorAll('.uo-furn.is-near')) node.classList.remove('is-near');
  if (best) {
    stage.querySelector(`[data-furniture="${CSS.escape(best.id)}"]`)?.classList.add('is-near');
  }
  updateActionHint();
}

function updateActionHint() {
  const hint = $('actionHint');
  const it = appState.hoverItem || appState.nearItem;
  const act = defaultAction(it);
  if (!it || !act || $('officeDialog').open || !$('contextMenu').hidden) {
    hint.hidden = true;
    return;
  }
  hint.textContent = `E ${act.label}`;
  hint.hidden = false;
}

function stopWalkAnim() {
  navTargetKey = '';
  if (moveAnim) {
    cancelAnimationFrame(moveAnim);
    moveAnim = 0;
  }
  window.UrbanOfficeScene?.drawRoute($('officeStage'), [], currentPerspective());
}

async function persistActor(immediate = false) {
  if (!appState.state?.actor) return;
  const send = async () => {
    try {
      await api('office_move', { actor: appState.state.actor });
      if (appState.state.actor.posture !== 'sit' && walkableLocal(...appState.state.actor.xy)) {
        appState.lastPersistedXy = [...appState.state.actor.xy];
      }
    } catch {}
  };
  if (immediate) {
    clearTimeout(flushTimer);
    await send();
  } else {
    clearTimeout(flushTimer);
    flushTimer = setTimeout(send, 260);
  }
}

function animatePath(pts, seq) {
  return new Promise(resolve => {
    if (!pts.length || seq !== navSeq) { resolve(false); return; }
    window.UrbanOfficeScene?.drawRoute($('officeStage'), pts, currentPerspective());
    let idx = 0;
    let lastT = performance.now();
    const step = now => {
      if (seq !== navSeq) { resolve(false); return; }
      const dt = Math.min(0.05, (now - lastT) / 1000);
      lastT = now;
      let rem = WALK_SPEED * dt;
      const actor = appState.state.actor;
      let [x, y] = actor.xy;
      while (rem > 1e-6 && idx < pts.length) {
        const [tx, ty] = pts[idx];
        const dx = tx - x, dy = ty - y;
        const d = Math.hypot(dx, dy);
        if (d <= rem) {
          x = tx; y = ty;
          if (d > 1e-4) actor.facing = [dx / d, dy / d];
          idx++;
          rem -= d;
        } else {
          x += (dx / d) * rem;
          y += (dy / d) * rem;
          actor.facing = [dx / d, dy / d];
          rem = 0;
        }
      }
      actor.xy = [x, y];
      actor.posture = 'stand';
      actor.seat_id = '';
      actor.pose_mode = 'idle';
      appState.renderHandle?.actorNode?.moveTo?.(x, y, actor.facing, true);
      updateNearest();
      if (idx >= pts.length) {
        moveAnim = 0;
        window.UrbanOfficeScene?.drawRoute($('officeStage'), [], currentPerspective());
        renderScene(true);
        resolve(true);
        return;
      }
      moveAnim = requestAnimationFrame(step);
    };
    moveAnim = requestAnimationFrame(step);
  });
}

async function standUpIfSeated() {
  const actor = appState.state?.actor;
  if (!actor || actor.posture !== 'sit') return;
  const seat = findItem(actor.seat_id);
  let standXy = [...appState.lastPersistedXy];
  if (!walkableLocal(standXy[0], standXy[1])) {
    const sx = seat ? seat.x : actor.xy[0];
    const sy = seat ? seat.y : actor.xy[1];
    const [fx, fy] = seat ? itemFacing(seat) : [0, 1];
    const cands = [
      [sx + fx * 0.11, sy + fy * 0.11],
      [sx, sy + 0.11],
      [sx - 0.11, sy],
      [sx + 0.11, sy],
      [sx, sy - 0.11],
      [...SPAWN],
    ];
    standXy = cands.find(([cx, cy]) => walkableLocal(cx, cy)) || [...SPAWN];
  }
  actor.xy = standXy;
  actor.posture = 'stand';
  actor.seat_id = '';
  actor.pose_mode = 'idle';
  renderScene(true);
  await persistActor(true);
}

let pendingWorkflowSelect = null;
function openWorkflowWindow(extra = {}) {
  appState.workflowOpen = true;
  if (desktop) {
    window.chrome.webview.postMessage({ key: desktopKey, openWorkflow: { canvas: appState.canvas, ...extra } });
    return;
  }
  try { localStorage.orchestraCanvas = appState.canvas; } catch {}
  if (wfPopup && !wfPopup.closed) {
    try { wfPopup.focus(); } catch {}
    try {
      wfPopup.postMessage({ type: 'select_canvas', canvas: appState.canvas, targetWindow: boundWorkflowId, ...extra }, location.origin);
    } catch {}
    return;
  }
  const url = '/workflow#' + token;
  wfPopup = window.open(url, 'orchestra_workflow');
  if (wfPopup) {
    const targetWin = wfPopup;
    const targetCanvas = appState.canvas;
    pendingWorkflowSelect = { target: targetWin, canvas: targetCanvas, extra };
    setTimeout(() => {
      if (targetWin && !targetWin.closed) {
        try {
          targetWin.postMessage({ type: 'select_canvas', canvas: targetCanvas, targetWindow: boundWorkflowId, ...extra }, location.origin);
        } catch {}
      }
    }, 250);
    clearInterval(wfWatchTimer);
    wfWatchTimer = setInterval(() => {
      if (!wfPopup || wfPopup.closed) {
        clearInterval(wfWatchTimer);
        wfWatchTimer = 0;
        wfPopup = null;
        boundWorkflowId = '';
        pendingWorkflowSelect = null;
        onWorkflowStateChanged(false);
      }
    }, 450);
  } else {
    location.href = url;
  }
}

function onWorkflowStateChanged(isOpen) {
  appState.workflowOpen = isOpen;
  const actor = appState.state?.actor;
  if (actor) {
    if (!isOpen && actor.pose_mode === 'computer') {
      actor.pose_mode = actor.posture === 'sit' ? 'standby' : 'idle';
      persistActor(true);
    } else if (isOpen && actor.posture === 'sit' && actor.seat_id === 'main_chair') {
      actor.pose_mode = 'computer';
      persistActor(true);
    }
  }
  renderScene(true);
}

async function performAction(it, actionSpec) {
  const act = actionSpec || defaultAction(it);
  if (!act) return;
  const key = act.action;
  const actor = appState.state.actor;

  if (key === 'open_workflow') {
    const desk = it.kind === 'workstation' ? it : findItem(it.paired || 'main_workstation');
    const chair = findItem(desk?.seat || 'main_chair');
    if (chair && seatTaken(chair.id)) { openWorkflowWindow(); return; }
    if (actor.posture === 'sit' && actor.seat_id === chair?.id) {
      actor.pose_mode = 'computer';
      openWorkflowWindow();
      renderScene(true);
      await persistActor(true);
      return;
    }
    openWorkflowWindow();
    if (navTargetKey === 'open_workflow') return;
    const seq = ++navSeq;
    stopWalkAnim();
    navTargetKey = 'open_workflow';
    const targetItem = chair || desk || it;
    const plan = await api('office_plan', { start: actor.xy, item_id: targetItem.id });
    if (seq !== navSeq) return;
    if (plan.path?.length) {
      await standUpIfSeated();
      const ok = await animatePath(plan.path, seq);
      if (!ok || seq !== navSeq) return;
    }
    navTargetKey = '';
    if (chair) {
      actor.xy = [chair.x, chair.y];
      actor.facing = itemFacing(chair);
      actor.posture = 'sit';
      actor.seat_id = chair.id;
      actor.pose_mode = 'computer';
      renderScene(true);
      await persistActor(true);
    }
    return;
  }

  // 先平滑走到目标家具交互点，再执行动作
  const seq = ++navSeq;
  stopWalkAnim();
  if (actor.posture === 'sit' && actor.seat_id !== it.id) await standUpIfSeated();
  if (seq !== navSeq) return;
  if (!(actor.posture === 'sit' && actor.seat_id === it.id)) {
    const plan = await api('office_plan', { start: actor.xy, item_id: it.id });
    if (seq !== navSeq) return;
    if (plan.path?.length) {
      const ok = await animatePath(plan.path, seq);
      if (!ok || seq !== navSeq) return;
    }
    if (plan.approach && plan.approach.length >= 2) {
      const dx = it.x - plan.approach[0], dy = it.y - plan.approach[1];
      const d = Math.hypot(dx, dy);
      actor.facing = d > 0.01 ? [dx / d, dy / d] : itemFacing(it);
    } else {
      actor.facing = itemFacing(it);
    }
  }

  if (key === 'sit_chair') {
    const seat = it.poses ? it : findItem(it.seat || 'main_chair');
    if (seat && seatTaken(seat.id)) return notify('此座位已被占用');
    if (seat) {
      actor.xy = [seat.x, seat.y];
      actor.facing = itemFacing(seat);
      actor.posture = 'sit';
      actor.seat_id = seat.id;
      actor.pose_mode = seat.id === 'main_chair' ? (appState.workflowOpen ? 'computer' : 'standby') : 'sit';
      renderScene(true);
      await persistActor(true);
      notify(`已在${seat.label}就座`);
    }
    return;
  }
  if (key === 'stand_up') {
    await standUpIfSeated();
    notify('已起身');
    return;
  }
  if (key === 'local_view_city') {
    actor.facing = [0, -1];
    renderScene(true);
    await persistActor(true);
    notify('正在窗前查看城市天际线');
    return;
  }
  if (key === 'drink' || key === 'local_make_coffee') {
    renderScene(true);
    await persistActor(true);
    notify(key === 'drink' ? '已接好一杯水' : '咖啡已备好');
    return;
  }
  renderScene(true);
  await persistActor(true);
  await openToolDialog(key, it);
}

function onFurnitureClick(it, ev) {
  if (it?.kind === "glass_door") return doorMenu(ev);
  hideContextMenu();
  const act = defaultAction(it);
  if (!act) return;
  performAction(it, act).catch(err => notify(err.message));
}

function hideContextMenu() {
  $('contextMenu').hidden = true;
  updateActionHint();
}

function showContextMenu(it, ev) {
  if (it?.kind === "glass_door") return doorMenu(ev);
  const menu = $('contextMenu');
  const acts = it?.interactions || [];
  if (!acts.length && it?.id !== 'main_workstation') return;
  menu.replaceChildren();
  menu.append(el('div', it.label || '交互菜单', 'ctx-title'));
  for (const act of acts) {
    menu.append(button(act.label, () => {
      hideContextMenu();
      performAction(it, act).catch(err => notify(err.message));
    }));
  }
  if (appState.state?.actor?.posture === 'sit' && appState.state.actor.seat_id === it.id) {
    menu.append(button('起身', () => {
      hideContextMenu();
      standUpIfSeated().catch(err => notify(err.message));
    }));
  }
  menu.hidden = false;
  const x = Math.min(window.innerWidth - 196, Math.max(8, ev.clientX));
  const y = Math.min(window.innerHeight - 180, Math.max(54, ev.clientY));
  menu.style.left = `${x}px`;
  menu.style.top = `${y}px`;
}

let historyWatch=null;
let activeChatGuard=null;
function showDialog(title, buildFn) {
  historyWatch=null;
  activeChatGuard=null;
  const d = $('officeDialog');
  d.classList.remove('monitor');
  document.body.append($('notice'));
  d.replaceChildren();
  const head = el('div', '', 'dlg-head');
  head.append(el('h2', title), button('关闭', () => d.close()));
  const body = el('div', '', 'dlg-body');
  buildFn(body, d);
  d.append(head, body);
  if (!d.open) d.showModal();
}

async function openToolDialog(actionKey, focus) {
  if (actionKey === 'monitor') return openMonitor();
  if (actionKey === 'open_inbox') {
    const canvas = appState.canvas;
    const { rows, before } = await api('inbox_view');
    if (canvas !== appState.canvas) return;
    showDialog('收件箱', (body, dlg) => {
      if (!rows.length) {
        body.append(el('div', '收件箱为空', 'empty-state'));
        return;
      }
      const topBar = el('div', '', 'bar');
      async function update(op, fields) {
        if (canvas !== appState.canvas) return;
        await api(op, fields);
        await refreshOffice(true);
        if (dlg.open && body.isConnected && canvas === appState.canvas) await openToolDialog('open_inbox');
      }
      const clear = button('清空收件箱', () => {
        topBar.replaceChildren(el('span', '清空当前画布的全部来信？任务和聊天记录会保留。'),
          button('取消', actions), button('确认清空', () => update('clear_inbox', { before }), 'danger'));
      });
      function actions() {
        topBar.replaceChildren();
        if (rows.some(r => !r.seen)) topBar.append(button('全部标为已读', () => update('inbox', { mark: 'all' })));
        topBar.append(clear);
      }
      actions();
      body.append(topBar);
      for (const r of rows) {
        const card = el('div', '', 'dlg-card');
        const head = el('div', '', 'bar');
        head.append(el('strong', (r.seen ? '' : '● ') + r.sender), el('time', new Date(r.stamp * 1000).toLocaleString()));
        if (!r.seen) head.append(button('标为已读', () => update('inbox', { mark: r.id })));
        const message = el('div', r.message);
        message.style.whiteSpace = 'pre-wrap';
        message.style.overflowWrap = 'anywhere';
        card.append(head, message);
        body.append(card);
      }
    });
    return;
  }

  if (actionKey === 'select_office' || actionKey === 'to_door') return;

  if (actionKey === 'open_chat') {
    const boundCanvas = appState.canvas;
    const res = await api('board', { canvas: boundCanvas });
    if (boundCanvas !== appState.canvas) return;
    const g = res.board;
    const boundRevision = g.revision;
    const targets = g.edges
      .filter(e => e.includes('main'))
      .map(e => g.rooms.find(r => r.id === (e[0] === 'main' ? e[1] : e[0])))
      .filter(Boolean);
    const boundNames = new Map(targets.map(t => [t.id, t.name]));
    showDialog('主管直连对话（main）', (body, dlg) => {
      if (!targets.length) {
        body.append(el('div', '尚未与任何员工连线，请先打开工作台建立协作关系。', 'empty-state'));
        body.append(el('div', '', 'bar'));
        body.lastChild.append(button('打开工作台', () => { dlg.close(); openWorkflowWindow(); }, 'primary'));
        return;
      }
      const sel = el('select');
      for (const t of targets) {
        const opt = el('option', t.name);
        opt.value = t.id;
        sel.append(opt);
      }
      if (targets.some(t => t.id === focus)) sel.value = focus;
      const staleWarn = el('div', '', 'planWarn');
      staleWarn.hidden = true;
      const isStale = targetId => (
        appState.canvas !== boundCanvas ||
        (appState.boardRevision != null && appState.boardRevision !== boundRevision) ||
        Boolean(targetId && appState.canvas === boundCanvas && appState.rooms.length &&
          appState.rooms.find(r => r.id === targetId)?.name !== boundNames.get(targetId))
      );
      const markStaleIfNeeded = () => {
        if (!isStale(sel.value)) return false;
        staleWarn.textContent = '画布、员工或版本已变更，已停止发送并保留原稿，请关闭后重新选择对话对象。';
        staleWarn.hidden = false;
        return true;
      };
      activeChatGuard = markStaleIfNeeded;
      const histBox = el('div', '', 'dlg-card');
      let historySeq = 0;
      const loadHist = async () => {
        const seq = ++historySeq;
        if (markStaleIfNeeded()) {
          histBox.replaceChildren(el('span', '画布或员工已变更，请重新选择对话对象'));
          return;
        }
        histBox.replaceChildren(el('span', '正在读取记录…'));
        let rows;
        try {
          rows = await api('history', { canvas: boundCanvas, source: 'main', target: sel.value, revision: boundRevision });
        } catch (err) {
          if (seq === historySeq) histBox.replaceChildren(el('span', err.message || '读取失败'));
          return;
        }
        if (seq !== historySeq || markStaleIfNeeded()) return;
        histBox.replaceChildren();
        if (!rows.length) histBox.append(el('span', '暂无历史对话'));
        for (const row of rows.slice(-6)) {
          histBox.append(el('div', `主管：${row.user || ''}`), el('div', `回复：${row.answer || ''}`));
        }
      };
      sel.onchange = () => loadHist().catch(e => notify(e.message));
      const input = el('textarea');
      input.placeholder = '输入下发消息...';
      const bar = el('div', '', 'bar');
      bar.append(button('发送消息', async () => {
        const text = input.value.trim();
        if (!text) return;
        const target = sel.value;
        if (markStaleIfNeeded()) {
          notify('画布或员工已变更，已停止发送并保留草稿，请重新选择');
          return;
        }
        const draft = input.value;
        await api('queue', { canvas: boundCanvas, source: 'main', target, message: text, revision: boundRevision });
        if (target === sel.value && input.value === draft && !isStale(target)) input.value = '';
        notify('已发送至任务队列');
        await refreshOffice(true);
      }, 'primary'));
      historyWatch={canvas:boundCanvas,epoch:res.history_epoch,refresh:loadHist};
      body.append(staleWarn, sel, histBox, input, bar);
      loadHist();
    });
    return;
  }

  if (actionKey === 'open_tasks') {
    const canvas=appState.canvas;
    const {jobs:rows}=await api('jobs',{view:'summary'});
    if(canvas!==appState.canvas)return;
    const refresh=async()=>{
      if(canvas!==appState.canvas)return;
      await refreshOffice(true);
      if(canvas===appState.canvas&&$('officeDialog').open)await openToolDialog('open_tasks')
    };
    const confirmAction=msg=>new Promise(resolve=>{
      const d=document.createElement('dialog');
      d.append(el('p',msg),button('取消',()=>d.close()),button('确认',()=>d.close('yes'),'danger'));
      d.onclose=()=>{resolve(d.returnValue==='yes');d.remove()};
      document.body.append(d);d.showModal()
    });
    async function details(id){
      const {state:j}=await api('task_detail',{id,canvas});
      if(canvas!==appState.canvas)return;
      showDialog(j.title||'任务详情',(body,dlg)=>{
        const act=async(op,args={})=>{await api(op,{canvas,id,rev:j.rev,...args});await refresh()};
        body.append(button('返回任务',refresh),el('strong',TaskCenter.status(j)));
        if(j.approval){
          body.append(el('h3',j.approval.title),el('pre',j.approval.detail),
            button('仅允许此次',()=>act('approve',{approval:j.approval.id,accept:true}),'primary'),
            button('拒绝并取消任务',()=>act('approve',{approval:j.approval.id,accept:false}),'danger'));
          if(j.approval.scope)body.append(button('本任务允许该员工使用此客户端',()=>act('approve',{approval:j.approval.id,accept:true,task_scope:true})));
        }else if(j.status==='待确认'){
          const input=el('textarea','');input.maxLength=24000;
          body.append(el('p',j.question),input,button('答复并继续',()=>act('respond',{message:input.value.trim()}),'primary'))
        }
        if(['失败','已中断','冷却重试中'].includes(j.status)&&!j.uncertain){
          body.append(button('重试',async()=>{
            if(j.needs_renew&&!await confirmAction('按画布设置延长任务时长或调用上限？'))return;
            return act('retry',{renew:!!j.needs_renew})
          },'primary'))
        }
        if(j.status==='预算挂起'){
          const tokens=el('input',''),cost=el('input','');
          tokens.type=cost.type='number';tokens.min=cost.min='0';cost.step='any';
          tokens.value=j.budget_tokens;cost.value=j.budget_cost;
          body.append(el('span','Token 上限（0 不限）'),tokens,el('span','费用上限（美元，0 不限）'),cost,
            button('更新预算并继续',async()=>{
              if(!tokens.value||!cost.value||!tokens.checkValidity()||!cost.checkValidity())return notify('请输入有效的预算上限');
              if(await confirmAction('按新预算继续此任务？'))await act('resume_budget',{budget_tokens:Number(tokens.value),budget_cost:Number(cost.value)})
            },'primary'))
        }
        if(j.uncertain&&j.done&&!j.finished)body.append(el('div','上次操作可能已执行，请到工作台核实后续办。','planWarn'));
        if(j.error||j.result)body.append(el('pre',j.error||j.result));
        for(const text of j.schedule_warnings||[])body.append(el('div',text,'planWarn'));
        if(!j.finished&&!j.approval)body.append(button('取消任务',async()=>{if(await confirmAction('取消整个任务？'))await act('cancel')},'danger'));
        if(j.uncertain) body.append(button('到工作台核实',()=>{dlg.close();openWorkflowWindow()}))
      })
    }
    // 点击需处理的人时，仅在待处理任务能唯一对应到本人时直达详情。
    if (focus?.needs_attention) {
      const pending = rows.filter(j => TaskCenter.group(j)===0 && (j.active||j.target)===focus.id);
      if (pending.length===1) return details(pending[0].id);
    }
    showDialog('任务中心',body=>{
      const bar=el('div','','bar');
      bar.append(button('刷新',refresh),button('表现评价',()=>openToolDialog('open_metrics')));
      body.append(bar);
      if(!rows.length)body.append(el('div','当前画布暂无任务记录','empty-state'));
      ['需处理','正在工作','历史任务','历史聊天'].forEach((title,i)=>{
        const group=rows.filter(j=>TaskCenter.group(j)===i).sort((a,b)=>b.created-a.created);
        if(!group.length)return;
        const section=el(i>=2?'details':'section','');
        section.append(el(i>=2?'summary':'h3',title+' · '+group.length));
        for(const j of group){
          const line=el('div','','dlg-row'),target=j.active||j.target;
          line.append(el('span',(appState.rooms.find(r=>r.id===target)?.name||target)+' · '+j.title),
            button(TaskCenter.progress(j,rows),()=>details(j.id),i===0?'primary':''));
          section.append(line)
        }
        body.append(section)
      })
    });
    return;
  }

  if (actionKey === 'open_archive') {
    const res = await api('list');
    const rows = res.rows || [];
    showDialog('历史会话存档', body => {
      historyWatch={epoch:res.history_epoch,refresh:()=>openToolDialog('open_archive')};
      if (!rows.length) {
        body.append(el('div', '暂无历史会话记录', 'empty-state'));
        return;
      }
      for (const row of rows.slice(0, 40)) {
        const rEl = el('div', '', 'dlg-row');
        rEl.append(el('span', `${row.room || '员工'} · ${row.title || '会话'}（${row.count} 条）`));
        rEl.append(button('阅读全文', async () => {
          const full = await api('get', { id: row.id });
          const md = (full.history || []).map((t, idx) => `### 第 ${idx + 1} 轮\n\n**提问**\n\n${t.user || ''}\n\n**回复**\n\n${t.answer || ''}`).join('\n\n---\n\n');
          openReader(`${row.room || '会话'} · 存档`, md || '空白会话');
        }));
        body.append(rEl);
      }
    });
    return;
  }

  if (actionKey === 'open_reader') {
    const res = await api('office_docs');
    const docs = res.docs || [];
    showDialog('文档成果与阅读器', (body, dlg) => {
      if (!docs.length) {
        body.append(el('div', '当前画布暂无保存的 Markdown 文档成果', 'empty-state'));
        const bar = el('div', '', 'bar');
        bar.append(button('打开工作台', () => { dlg.close(); openWorkflowWindow(); }, 'primary'));
        body.append(bar);
        return;
      }
      for (const d of docs) {
        const row = el('div', '', 'dlg-row');
        row.append(el('span', `${d.name || d.id} · v${d.version}`));
        row.append(button('打开阅读', () => openReader(d.name || '成果文档', String(d.content || '')), 'primary'));
        body.append(row);
      }
    });
    return;
  }

  if (actionKey === 'open_metrics') {
    const m = await api('metrics');
    showDialog('团队表现概览', body => {
      const labels = { tasks_total: '任务总数', tasks_active: '进行中', tasks_completed: '已完成',
        tasks_partial: '部分完成', tasks_failed: '失败', tasks_cancelled: '已取消', total_calls: '模型调用次数' };
      for (const [key, label] of Object.entries(labels)) {
        const row = el('div', '', 'dlg-row');
        row.append(el('span', label), el('strong', String(m.overview[key] ?? 0)));
        body.append(row);
      }
    });
    return;
  }

  if (actionKey === 'open_profiles') {
    const cat = await api('catalog');
    const rows = cat.rows || [];
    showDialog('模型配置列表', (body, dlg) => {
      const bar = el('div', '', 'bar');
      bar.append(button('在工作台编辑模型', () => { dlg.close(); openWorkflowWindow(); }, 'primary'));
      body.append(bar);
      if (!rows.length) {
        body.append(el('div', '尚未配置共享模型，办公室本地体验与工作台仍可正常进入。', 'empty-state'));
        return;
      }
      for (const p of rows) {
        const row = el('div', '', 'dlg-row');
        row.append(el('span', p.name || p.id), el('span', `${p.provider || ''} ${p.model || ''}`.trim()));
        body.append(row);
      }
    });
  }
}

let wardrobeSeq = 0;
let bodiesReady = false;

async function loadWardrobe(previews = false, id = undefined) {
  const ticket = ++wardrobeSeq;
  const data = await api(id === undefined ? 'office_wardrobe' : 'office_outfit', {
    id, bodies: !bodiesReady, previews,
  });
  if (ticket !== wardrobeSeq) return;
  if (data.bodies) {
    const img = new Image();
    img.src = 'data:image/png;base64,' + data.bodies;
    await img.decode();
    if (ticket !== wardrobeSeq) return;
    RoomPixel.loadBodies(img, true);
    bodiesReady = true;
  }
  RoomPixel.clearOutfits();
  const installed = new Set();
  for (const row of data.rows) {
    for (const [pose, look] of Object.entries(row.looks)) {
      const pick = look.match;
      if (!pick) continue;
      // 本体按姿势分别借用整身图；不改变配装本身的素材键。
      const key = pick.key + pose;
      const tiles = data.tiles[key];
      if (tiles && !installed.has(key)) {
        RoomPixel.outfit(pick.key, pose, tiles.map(encoded => {
          const c = el('canvas');
          c.width = 96; c.height = 112;
          const pixels = Uint8ClampedArray.from(atob(encoded), ch => ch.charCodeAt(0));
          c.getContext('2d').putImageData(new ImageData(pixels, 96, 112), 0, 0);
          return c;
        }));
        installed.add(key);
      }
      row.looks[pose] = { ...look, artKey: pick.layers ? '' : pick.key,
        layers: pick.layers || look.layers, missing: !pick.layers };
    }
  }
  appState.outfit = data.rows.find(row => row.id === data.selected);
  appState.wardrobeStamp = data.stamp;
  renderScene(true);
  return data.rows;
}

function outfitMatch(look) {
  const m = look?.match;
  if (!m) return '暂无匹配素材';
  const pct = +(100 * m.hits / m.total).toFixed(1);
  return `匹配度 ${pct}% · ${m.hits}/${m.total} 件`;
}

async function openWardrobe(origin) {
  const rows = await loadWardrobe(true);
  if (!rows || !origin.isConnected || !$('officeDialog').open) return;
  showDialog('衣柜 · 快捷换装', (body, dlg) => {
    const grid = el('div', '', 'outfit-grid');
    const pose = appState.state.actor.posture === 'sit' ? 'sit' : 'stand';
    for (const row of rows) {
      const active = row.id === appState.outfit.id;
      const card = button('', async () => {
        if (active) { dlg.close(); return; }
        const buttons = grid.querySelectorAll('button');
        buttons.forEach(b => b.disabled = true);
        try {
          if (!await loadWardrobe(false, row.id)) return;
          if (grid.isConnected) dlg.close();
          const look = appState.outfit.looks[pose];
          notify(`${appState.outfit.name} · ${outfitMatch(look)}`);
        } finally {
          buttons.forEach(b => b.disabled = false);
        }
      }, 'outfit-card');
      card.dataset.outfit = row.id;
      card.setAttribute('aria-pressed', String(active));
      const look = row.looks[pose];
      const preview = el('span', '', 'outfit-preview');
      if (row.looks.stand.match) {
        const img = el('img');
        img.alt = '';
        img.src = RoomPixel.frame('s', 'idle', 0, 'user', row.looks.stand).url;
        preview.append(img);
      } else preview.textContent = '我';
      const info = el('span', '', 'outfit-info');
      info.append(el('strong', row.name), el('span', outfitMatch(look), 'outfit-match'));
      if (look.match?.borrowed) info.append(el('span', `借用「${look.match.name}」`, 'outfit-borrowed'));
      if (row.room) info.append(el('span', row.room));
      card.append(preview, info);
      if (active) card.append(el('span', '当前', 'outfit-current'));
      grid.append(card);
    }
    body.append(grid, button('返回设置', openSettingsDialog));
  });
}

function openSettingsDialog() {
  showDialog('设置 · 空间与显示', (body, dlg) => {
    const curLight = appState.state?.prefs?.light || 'auto';

    const rowLight = el('div', '', 'dlg-row');
    rowLight.append(el('span', '环境光照'));
    const lightSel = el('select');
    for (const [val, label] of [['auto', '自动（按当地时间）'], ['day', '白天'], ['dawn', '晨光'], ['dusk', '黄昏'], ['night', '夜景']]) {
      const o = el('option', label);
      o.value = val;
      if (val === curLight) o.selected = true;
      lightSel.append(o);
    }
    lightSel.onchange = async () => {
      const r = await api('office_prefs', { light: lightSel.value });
      appState.state = r.state;
      renderScene(true);
    };
    rowLight.append(lightSel);
    body.append(rowLight);

    const lamp = button(appState.state.layout.main_light === false ? '打开主灯' : '关闭主灯', async () => {
      await editSpace('light', appState.state.current, {on:appState.state.layout.main_light === false});
      openSettingsDialog();
    });
    rowLight.append(lamp);
    const rowOutfit = el('div', '', 'dlg-row');
    const closet = button('打开衣柜', () => openWardrobe(rowOutfit), 'primary');
    closet.id = 'wardrobeBtn';
    rowOutfit.append(el('span', '服装切换'));
    if (appState.outfit) rowOutfit.append(el('span', appState.outfit.name, 'outfit-name'));
    rowOutfit.append(closet);
    body.append(rowOutfit);

    const rowPos = el('div', '', 'dlg-row');
    rowPos.append(el('span', '角色出生点与视角'), button('重置位置', async () => {
      stopWalkAnim();
      navSeq++;
      const origin = appState.state.current === 'director' ? [...SPAWN] : [.06, findItem('main_door').y];
      const r = await api('office_move', { xy: origin, facing: [0.7071, -0.7071], posture: 'stand', seat_id: '', pose_mode: 'idle' });
      appState.state = r.state;
      appState.viewBox = null;
      renderScene(false);
      notify('已重置角色位置');
    }));
    body.append(rowPos);

    const rowReset = el('div', '', 'dlg-row');
    rowReset.append(el('span', '办公室空间布局'), button('重置当前房间布局', async e => {
      if (e.currentTarget.textContent !== '确认重置布局') { e.currentTarget.textContent = '确认重置布局'; return; }
      stopWalkAnim();
      navSeq++;
      const r = await api('office_reset');
      appState.state = r.state;
      appState.viewBox = null;
      await refreshOffice(false);
      dlg.close();
      notify('已恢复默认办公室布局');
    }, 'danger'));
    body.append(rowReset);
  });
}

function unprojectPoint(clientX, clientY) {
  const svg = $('officeStage').querySelector('svg.urban-svg');
  if (!svg || !window.UrbanOfficeScene) return null;
  const pt = svg.createSVGPoint();
  pt.x = clientX;
  pt.y = clientY;
  const ctm = svg.getScreenCTM();
  if (!ctm) return null;
  const p = pt.matrixTransform(ctm.inverse());
  const world = currentPerspective() === 'plan'
    ? window.UrbanOfficeScene.unprojectPlan(p.x, p.y)
    : window.UrbanOfficeScene.unprojectIso(p.x, p.y, 0);
  if (!Number.isFinite(world[0]) || !Number.isFinite(world[1])) return null;
  return [
    Math.max(0.05, Math.min(roomWidth() - 0.05, world[0])),
    Math.max(0.05, Math.min(roomDepth() - 0.05, world[1])),
  ];
}

function applyViewBox() {
  const svg = $('officeStage').querySelector('svg.urban-svg');
  const vb = appState.viewBox;
  if (!svg || !vb) return;
  svg.setAttribute('viewBox', `${vb.x.toFixed(1)} ${vb.y.toFixed(1)} ${vb.w.toFixed(1)} ${vb.h.toFixed(1)}`);
}

function bindStageEvents() {
  const stage = $('officeStage');
  let pan = null;

  stage.addEventListener('pointerdown', ev => {
    stage.focus();
    if (ev.button === 1 || (ev.button === 0 && ev.altKey)) {
      ev.preventDefault();
      pan = { x: ev.clientX, y: ev.clientY, start: appState.viewBox ? { ...appState.viewBox } : null };
      stage.setPointerCapture(ev.pointerId);
    }
  });

  stage.addEventListener('pointermove', ev => {
    if (!pan || !pan.start || !appState.viewBox) return;
    const rect = stage.getBoundingClientRect();
    const dx = ((ev.clientX - pan.x) / Math.max(1, rect.width)) * pan.start.w;
    const dy = ((ev.clientY - pan.y) / Math.max(1, rect.height)) * pan.start.h;
    appState.viewBox.x = pan.start.x - dx;
    appState.viewBox.y = pan.start.y - dy;
    applyViewBox();
  });

  stage.addEventListener('pointerup', ev => {
    if (pan) {
      pan = null;
      try { stage.releasePointerCapture(ev.pointerId); } catch {}
    }
  });

  stage.addEventListener('wheel', ev => {
    if (!appState.viewBox) return;
    ev.preventDefault();
    const vb = appState.viewBox;
    const factor = ev.deltaY > 0 ? 1.1 : 0.9;
    const newW = Math.max(vb.baseW * 0.42, Math.min(vb.baseW * 2.2, vb.w * factor));
    const newH = newW * (vb.baseH / vb.baseW);
    const rect = stage.getBoundingClientRect();
    const rx = (ev.clientX - rect.left) / Math.max(1, rect.width);
    const ry = (ev.clientY - rect.top) / Math.max(1, rect.height);
    vb.x += (vb.w - newW) * rx;
    vb.y += (vb.h - newH) * ry;
    vb.w = newW;
    vb.h = newH;
    applyViewBox();
  }, { passive: false });

  stage.addEventListener('dblclick', ev => {
    if (ev.target.closest('.uo-furn,[data-staff]')) return;
    if (!appState.viewBox) return;
    appState.viewBox.x = appState.viewBox.baseX;
    appState.viewBox.y = appState.viewBox.baseY;
    appState.viewBox.w = appState.viewBox.baseW;
    appState.viewBox.h = appState.viewBox.baseH;
    applyViewBox();
  });

  stage.addEventListener('click', ev => {
    hideContextMenu();
    if (ev.altKey || ev.button !== 0 || ev.target.closest('.uo-furn,[data-staff]')) return;
    const pt = unprojectPoint(ev.clientX, ev.clientY);
    if (!pt || !appState.state?.actor) return;
    const seq = ++navSeq;
    stopWalkAnim();
    (async () => {
      if (appState.state.actor.posture === 'sit') await standUpIfSeated();
      const plan = await api('office_plan', { start: appState.state.actor.xy, goal: pt });
      if (seq !== navSeq || !plan.path?.length) return;
      const ok = await animatePath(plan.path, seq);
      if (ok && seq === navSeq) await persistActor(true);
    })().catch(err => notify(err.message));
  });

  stage.addEventListener('contextmenu', ev => {
    if (!ev.target.closest('.uo-furn')) hideContextMenu();
  });
}

function typingDisabled(ev) {
  if (ev?.isComposing || ev?.keyCode === 229) return true;
  if ($('officeDialog').open || !$('contextMenu').hidden) return true;
  const tag = document.activeElement?.tagName;
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || document.activeElement?.isContentEditable;
}

let keyAnim = 0;
let lastKeyTick = 0;
function runKeyLoop(now) {
  if (!activeKeys.size || $('officeDialog').open || !$('contextMenu').hidden) {
    keyAnim = 0;
    return;
  }
  const dt = Math.min(0.05, Math.max(0.005, (now - lastKeyTick) / 1000));
  lastKeyTick = now;

  let dx = 0, dy = 0;
  if (activeKeys.has('w') || activeKeys.has('arrowup')) dy -= 1;
  if (activeKeys.has('s') || activeKeys.has('arrowdown')) dy += 1;
  if (activeKeys.has('a') || activeKeys.has('arrowleft')) dx -= 1;
  if (activeKeys.has('d') || activeKeys.has('arrowright')) dx += 1;
  if (dx || dy) {
    const len = Math.hypot(dx, dy);
    const vx = (dx / len) * WALK_SPEED * dt;
    const vy = (dy / len) * WALK_SPEED * dt;
    const actor = appState.state?.actor;
    if (actor) {
      if (actor.posture === 'sit') {
        standUpIfSeated().catch(() => {});
        keyAnim = requestAnimationFrame(runKeyLoop);
        return;
      }
      let [x, y] = actor.xy;
      let nx = x, ny = y;
      if (walkableLocal(x + vx, y)) nx = x + vx;
      if (walkableLocal(nx, y + vy)) ny = y + vy;
      actor.xy = [nx, ny];
      actor.facing = [dx / len, dy / len];
      actor.posture = 'stand';
      actor.seat_id = '';
      actor.pose_mode = 'idle';
      appState.renderHandle?.actorNode?.moveTo?.(nx, ny, actor.facing, true);
      updateNearest();
      persistActor(false);
    }
  }
  keyAnim = requestAnimationFrame(runKeyLoop);
}

window.addEventListener('keydown', ev => {
  const k = ev.key.toLowerCase();
  if (k === 'escape') {
    hideContextMenu();
    if ($('officeDialog').open) $('officeDialog').close();
    navSeq++;
    stopWalkAnim();
    return;
  }
  if (typingDisabled(ev)) return;
  if (k === 'e') {
    const it = appState.hoverItem || appState.nearItem;
    if (it) {
      ev.preventDefault();
      onFurnitureClick(it);
    }
    return;
  }
  if (['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright'].includes(k)) {
    ev.preventDefault();
    navSeq++;
    stopWalkAnim();
    activeKeys.add(k);
    if (!keyAnim) {
      lastKeyTick = performance.now();
      keyAnim = requestAnimationFrame(runKeyLoop);
    }
  }
});

window.addEventListener('keyup', ev => {
  const k = ev.key.toLowerCase();
  if (activeKeys.delete(k) && !activeKeys.size && appState.state?.actor) {
    renderScene(true);
    persistActor(true);
  }
});

window.addEventListener('blur', () => {
  if (activeKeys.size) {
    activeKeys.clear();
    renderScene(true);
    persistActor(true);
  }
});

document.addEventListener('click', ev => {
  if (!ev.composedPath().includes($('contextMenu')) && !ev.target.closest('#spaceDoor,.uo-furn')) hideContextMenu();
});
$('officeDialog').addEventListener('close', () => {
  historyWatch = null;
  activeChatGuard = null;
  updateActionHint();
  $('officeStage').focus();
});

$('attentionBtn').onclick = async () => {
  try { await openToolDialog('open_tasks'); } catch (e) { notify(e.message); }
};
$('inboxBtn').onclick = () => openToolDialog('open_inbox').catch(e => notify(e.message));
$('settingsBtn').onclick = () => openSettingsDialog();
$('fbWorkflow').onclick = () => openWorkflowWindow();
$('fbReset').onclick = async () => {
  try {
    const res = await api('office_reset');
    appState.state = res.state;
    appState.viewBox = null;
    $('officeFallback').hidden = true;
    renderScene(false);
  } catch (e) { notify(e.message); }
};

updateClock();
setInterval(updateClock, 15000);
bindStageEvents();
refreshOffice(false);
pollTimer = setInterval(() => {
  if (officeHidden) return;
  if (!$('officeDialog').open) {
    if (!moveAnim && !activeKeys.size) refreshOffice(true);
  } else if (historyWatch) {
    const watch=historyWatch;
    if (watch.canvas && watch.canvas !== appState.canvas) return;
    api('history_epoch', watch.canvas ? { canvas: watch.canvas } : {}).then(epoch=>{
      if(watch!==historyWatch||!$('officeDialog').open||epoch===watch.epoch)return;
      if (watch.canvas && watch.canvas !== appState.canvas) return;
      watch.epoch=epoch;
      return watch.refresh();
    }).catch(e=>notify(e.message));
  }
}, 3500);
