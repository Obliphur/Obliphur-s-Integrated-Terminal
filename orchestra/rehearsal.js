'use strict';
// 排练楼办公室控制器：多楼层建筑剖面、连续缩放、增量刷新、右侧管理面板与 AI 装修。
window.RehearsalOffice = (() => {
  const SLOT_W = 68;
  const ROOM_STAGE_H = 162;

  const state = {
    open: false,
    loaded: false,
    loading: false,
    canvas: '',
    building: null,
    catalog: {},
    templates: {},
    appearanceOptions: {},
    accents: [],
    live: null,
    editMode: false,
    viewMode: 'daily', // daily | work
    mapCover: (() => { try { return localStorage.getItem('office.mapCover') === 'on'; } catch { return false; } })(),
    selected: null, // { type: 'emp'|'room', id: string }
    drawerOpen: false,
    preview: null, // { room_id, room, summary, token }
    scale: 1,
    ox: 40,
    oy: 30,
    attnCursor: 0,
    structureSig: '',
    liveTimer: 0,
    searchQuery: '',
    profileCache: null,
    panelSig: '',
    follow: '',
    designDraft: '',
    designProfile: 'demo',
    pendingApprovalKey: '',
  };

  let root, bar, viewport, world, buildingEl, linksSvg, panelEl, drawerEl, zoomEl, searchResults;
  let headerTools, searchInput, modeBtn, modeMenu, moreBtn, moreMenu, coverBtn, hoverTip;

  const drafts = new Map(), sending = new Set(), views = new Map();
  let epoch = 0, request = 0, lastFetch = 0, pendingClick, stale, followBtn;
  const keyFor = id => JSON.stringify([state.canvas, id]);

  function rememberView() {
    if (!state.loaded) return;
    const { scale, ox, oy } = state;
    const view = { scale, ox, oy };
    views.set(state.canvas, view);
    try { localStorage.setItem('office.view.' + state.canvas, JSON.stringify(view)); } catch {}
  }

  function restoreView() {
    let v = views.get(state.canvas);
    try { v ||= JSON.parse(localStorage.getItem('office.view.' + state.canvas)); } catch {}
    if (!v || ![v.scale, v.ox, v.oy].every(Number.isFinite)) return fitView();
    Object.assign(state, { scale: v.scale, ox: v.ox, oy: v.oy });
    applyTransform();
    const b = buildingEl.getBoundingClientRect(), r = viewport.getBoundingClientRect();
    if (b.right < r.left || b.left > r.right || b.bottom < r.top || b.top > r.bottom) fitView();
  }

  const parkedDrafts = new Map();
  let draftId = '', editingBusy = false, historyBar;
  function syncHistory(data = {}) {
    draftId = data.draft_id || '';
    historyBar.hidden = !state.editMode;
    historyBar.children[0].disabled = !data.can_undo;
    historyBar.children[1].disabled = !data.can_redo;
  }

  async function mutate(op, fields) {
    if (editingBusy || !state.editMode || !state.building || state.canvas !== canvasId) throw Error('请等待当前编辑完成');
    editingBusy = true;
    const session = epoch;
    try {
      const data = await api(op, { canvas: canvasId, draft: true, draft_id: draftId,
        edit_revision: state.building.edit_revision, ...fields });
      if (session !== epoch || state.canvas !== canvasId) {
        if (data.draft_id) parkedDrafts.set(data.canvas, data.draft_id);
        else parkedDrafts.delete(data.canvas);
        return;
      }
      request++;
      state.loading = false;
      state.preview = null;
      state.structureSig = '';
      state.panelSig = '';
      syncHistory(data);
      if (!draftId) setEditing(false);
      applyBuildingPayload(data);
    } finally { editingBusy = false; }
  }

  async function finishEdit(save) {
    if (editingBusy) throw Error('请等待当前编辑完成');
    if (save && state.preview) throw Error('请先应用或取消装修预览');
    if (!draftId) return setEditing(false);
    await mutate('office_draft', { action: save ? 'commit' : 'cancel' });
  }

  function closePopovers() {
    if (modeMenu) modeMenu.hidden = true;
    if (moreMenu) moreMenu.hidden = true;
    modeBtn?.setAttribute('aria-expanded', 'false');
    moreBtn?.setAttribute('aria-expanded', 'false');
  }

  function hideHoverTip() {
    if (hoverTip) hoverTip.hidden = true;
  }

  function setEditing(on) {
    clearTimeout(pendingClick);
    closePopovers();
    hideHoverTip();
    state.editMode = on;
    syncHistory();
    state.drawerOpen = false;
    drawerEl.hidden = true;
    stopFollowing();
    closePanel();
    const edit = bar.querySelector('#rhEditBtn');
    edit.setAttribute('aria-pressed', String(on));
    edit.classList.toggle('active', on);
    edit.textContent = on ? '完成编辑' : '编辑布局';
    root.classList.toggle('editing', on);
    document.body.classList.toggle('rehearsal-editing', on);
    if (state.live) collaboration();
    applyTransform();
    renderToolbarCounts();
  }

  function stopFollowing() {
    state.follow = '';
    if (followBtn) followBtn.textContent = '跟随';
  }

  function activate(ev, single, double) {
    ev.stopPropagation();
    if (!ev.detail) return single();
    clearTimeout(pendingClick);
    if (ev.detail === 2) double();
    else pendingClick = setTimeout(single, 235);
  }

  function h(tag, text = '', cls = '') {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }

  function btn(text, onClick, cls = '') {
    const b = h('button', text, cls);
    b.type = 'button';
    b.addEventListener('click', ev => {
      if (b.dataset.pending) return;
      const res = onClick(ev);
      if (res && typeof res.then === 'function') {
        b.dataset.pending = '1';
        res.catch(err => notify(err.message || String(err))).finally(() => { delete b.dataset.pending; });
      }
    });
    return b;
  }

  function fmtElapsed(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0');
  }

  function fmtTokens(n) {
    const v = Number(n || 0);
    if (v >= 1000000) return (v / 1000000).toFixed(1) + 'M';
    if (v >= 1000) return (v / 1000).toFixed(1) + 'k';
    return String(v);
  }

  function zoomBy(factor) {
    stopFollowing();
    const next = Math.max(.3, Math.min(2.2, state.scale * factor));
    const ratio = next / state.scale;
    state.ox = availableWidth() / 2 * (1 - ratio) + state.ox * ratio;
    state.oy = viewport.clientHeight / 2 * (1 - ratio) + state.oy * ratio;
    state.scale = next;
    applyTransform();
  }

  function availableWidth() {
    return viewport.clientWidth - (!panelEl.hidden && getComputedStyle(panelEl).position === 'absolute' ? panelEl.offsetWidth : 0);
  }

  function reveal(id, emp) {
    if (emp && (!state.mapCover || state.scale > .6)) id = onStage(emp).room_id;
    const room = buildingEl.querySelector(`[data-room="${CSS.escape(id)}"]`);
    if (!room) return;
    const target = emp && (!state.mapCover || state.scale > .6) ? room.querySelector(`.rh-actor[data-emp="${CSS.escape(emp.id)}"]`) : room;
    const b = (target || room).getBoundingClientRect(), v = viewport.getBoundingClientRect();
    const w = availableWidth();
    if (w < 80) return;
    const dx = b.left - v.left, dy = b.top - v.top;
    if (dx < 0 || dx + b.width > w) state.ox += (w - b.width) / 2 - dx;
    if (dy < 0 || dy + b.height > v.height) state.oy += (v.height - b.height) / 2 - dy;
    applyTransform();
  }

  // 缩略图与部门操作按常驻关系，近景和跟随按实际位置。
  function onStage(emp) {
    if (state.editMode || !emp) return emp;
    const position = emp.visit || outing(emp);
    return position ? {...emp, ...position} : emp;
  }

  function stageLook(emp) {
    const base=state.building.appearances?.[emp.id];
    const suit=!state.editMode && state.building.wardrobe?.suits?.[emp.outfit?.suit];
    return suit ? {...RehearsalArt.resolveAppearance(emp,base),...suit.clothes} : base;
  }

  function sameLook(emp,a,b) {
    const before=RehearsalArt.resolveAppearance(emp,a), after=RehearsalArt.resolveAppearance(emp,b);
    return Object.keys(before).every(key=>{
      if (before[key]===after[key]) return true;
      if (!key.endsWith('_color')) return false;
      const part=key.slice(0,-6);
      return (before[part] ?? before[part+'_style'])==='none';
    });
  }

  function outing(emp) {
    return state.viewMode === 'daily' && !state.editMode && !replay && !emp.visit && !emp.busy &&
      !emp.task_id && !emp.attention_kind && !emp.paused && emp.work_state === 'idle' && emp.outing;
  }

  function warning(emp) {
    if (emp.attention_kind === 'error' || emp.work_state === 'error') return '执行异常';
    if (emp.stall_reason) return emp.stall_reason;
    if (emp.attention_kind === 'approval') return '待审批';
    if (emp.attention_kind === 'reply') return '待确认';
    if (emp.attention_kind === 'cooldown' && emp.activity === 'retry') return '冷却重试';
    return emp.needs_attention ? emp.attention_label || '待处理' : '';
  }

  function roomWarning(residents) {
    if (state.viewMode !== 'work' || state.editMode) return null;
    const issues = residents.filter(warning);
    if (!issues.length) return null;
    const urgent = issues.find(e=>e.attention_kind==='error'||e.work_state==='error');
    const first = urgent || issues[0];
    return {level:urgent ? 'error':'warn', label:'⚠ ' + warning(first) + (issues.length>1?' · '+issues.length+' 人':''),
      title:issues.map(e=>e.name+' · '+warning(e)).join('\n')};
  }

  function presence(emp) {
    if (emp.attention_label || emp.stall_reason || state.editMode) return emp.attention_label || emp.work_label;
    if (emp.visit) return '参会中';
    if (emp.reported_task && !emp.paused && (state.viewMode === 'work' || (!outing(emp) && !emp.break_label))) return emp.reported_task.state==='受阻'?'受阻回报':'已回报';
    if (outing(emp)) return emp.outing.room_id === getEmp(emp.id)?.room_id ? '散步' : '串门';
    return emp.break_label || emp.work_label;
  }

  function meetingRoom(m) {
    return m.room_id || getEmp(m.host)?.room_id || 'director';
  }

  function meetingLabel(group) {
    if (!group.length) return '';
    const count = new Set(group.flatMap(m => m.participants)).size;
    return (group.length > 1 ? group.length+' 场会议' : '会议中') + ' · '+count+' 人';
  }

  function renderMap(card, rm, residents, sum) {
    const map = card.querySelector('.rh-map');
    const width = rm.slots * SLOT_W * state.scale;
    const compact = width < 235;
    const issue = card.issue;
    const rows = issue ? Math.min(2, residents.length) : residents.length > 4 ? 2 : residents.length;
    const pinned = residents.length > rows && state.selected?.type === 'emp' &&
      residents.find(e => e.id === state.selected.id);
    const meeting = card.meetingLabel;
    const sig = JSON.stringify([compact, issue, pinned?.id, rm.name, meeting, sum.attention, sum.working, state.viewMode,
      residents.map(e => [e.id, e.name, presence(e), e.attention_label, e.task_title, e.attention_kind,
        e.busy, e.needs_attention, e.stall_reason,
        !compact && rows === 1 && e.busy && e.elapsed_sec])]);
    if (map.dataset.sig === sig) return;
    map.dataset.sig = sig;
    const focused = map.contains(document.activeElement) && document.activeElement.dataset.emp;
    map.replaceChildren();
    const title = h('strong', meeting ? rm.name + ' · ' + meeting : residents.length ? rm.name : rm.name + ' · 空置');
    if (!meeting && residents.length > 4) title.textContent += ' · ' + sum.working + '/' + residents.length + ' 工作中';
    if (issue) {
      title.textContent = issue.label + (residents.length > rows ? ' · 共' + residents.length + '人' : '') + ' · ' + rm.name;
      title.title = issue.title;
      title.classList.add('rh-map-warning');
    } else if (sum.attention) title.textContent = '待处理 ' + sum.attention + ' · ' + title.textContent;
    map.append(title);
    const priority = e => e.attention_kind === 'error' || e.work_state === 'error' ? 3 : warning(e) ? 2 : e.busy ? 1 : 0;
    const ordered = [...residents].sort((a, b) => priority(b) - priority(a));
    const visible = ordered.slice(0, rows);
    if (pinned && !visible.includes(pinned)) visible[rows - 1] = pinned;
    for (const emp of visible) {
      const row = btn('', ev => {
        activate(ev, () => selectEmp(emp.id), () => openPanel(emp.id));
      }, 'rh-map-person');
      row.dataset.emp = emp.id;
      row.dataset.priority = priority(emp);
      row.classList.toggle('selected', state.selected?.type === 'emp' && state.selected.id === emp.id);
      row.classList.toggle('stalled', !!emp.stall_reason);
      row.classList.toggle('in-meeting', !!emp.visit);
      row.title = [emp.name, emp.task_title, presence(emp), emp.stall_reason].filter(Boolean).join(' · ');
      const status = (issue && warning(emp)) || emp.attention_label || emp.stall_reason || presence(emp);
      row.append(h('b', emp.name), h('span', status));
      if (!compact && rows === 1 && emp.busy) row.append(h('small', fmtElapsed(emp.elapsed_sec)));
      map.append(row);
    }
    if (focused) map.querySelector(`[data-emp="${CSS.escape(focused)}"]`)?.focus({preventScroll:true});
    if (!issue && rows < residents.length) map.append(h('small', '另有 ' + (residents.length - rows) + ' 人'));
  }

  function applyRoomZoom(card, fade, active) {
    const map = card.querySelector('.rh-map');
    if (map.inert !== !active) map.inert = !active;
    if (fade) map.style.setProperty('--unit', (1 / state.scale) + 'px');
    map.style.opacity = fade;
    card.querySelector('.rh-room-stage').style.opacity = 1 - fade;
    card.querySelector('.rh-room-head').style.opacity = 1 - fade;
    if (fade && card.mapArgs) renderMap(card, ...card.mapArgs);
  }

  function applyTransform() {
    if (!world || !root) return;
    world.getAnimations().forEach(a => a.cancel());
    state.scale = Math.max(0.3, Math.min(2.2, state.scale));
    world.style.transform = `translate(${state.ox}px, ${state.oy}px) scale(${state.scale})`;
    const sc = state.scale;
    const lod = state.mapCover ? (sc <= .45 ? 'map' : sc < .75 ? 'far' : sc < 1.1 ? 'mid' : 'near') : 'full';
    if (root.dataset.mode !== state.viewMode) root.dataset.mode = state.viewMode;
    if (lastScale === sc && lastEditing === state.editMode) return;
    lastEditing = state.editMode;
    if (root.dataset.lod !== lod) root.dataset.lod = lod;
    const fade = (!state.mapCover || state.editMode) ? 0 : Math.min(1, Math.max(0, (.75 - sc) / .30));
    root.style.setProperty('--cover', fade);
    const active = fade >= .5;
    root.classList.toggle('cover-off', !state.mapCover);
    root.classList.toggle('map-active', active);
    if (active) { stopWalks(); hideHoverTip(); }
    if (lastScale !== sc) hideHoverTip();
    const lbl = zoomEl?.querySelector('.rh-zoom-lod');
    const lodText = state.mapCover
      ? `${({ map: '管理', far: '远景', mid: '日常', near: '近景' })[lod]} ${Math.round(sc * 100)}%`
      : `${Math.round(sc * 100)}%`;
    if (lbl) lbl.textContent = lodText;
    if (fade || lastScale < .75 || !state.mapCover) for (const card of roomCards.values()) applyRoomZoom(card, fade, active);
    if (lastScale !== sc && state.viewMode === 'work' && state.live) renderCausalLinks();
    lastScale = sc;
  }
  let lastScale, lastEditing;
  const roomCards = new Map();
  const employeesById = new Map();
  let visibility;
  function resetRooms() {
    stopWalks();
    visibility?.disconnect();
    roomCards.clear();
    buildingEl.replaceChildren();
  }

  function fitView() {
    stopFollowing();
    if (!viewport || !buildingEl) return;
    const vw = availableWidth();
    const vh = viewport.clientHeight;
    const bw = Math.max(buildingEl.offsetWidth + 176, 400);
    const bh = Math.max(buildingEl.offsetHeight + 128, 300);
    if (!vw || !vh) return;
    // 以实际楼体留白计算，窄窗口优先保留可读的管理视图。
    state.scale = Math.max(.3, Math.min(1.25, (vw - 40) / buildingEl.offsetWidth,
      (vh - 104) / buildingEl.offsetHeight));
    state.ox = Math.round((vw - bw * state.scale) / 2);
    state.oy = Math.round((vh - bh * state.scale) / 2);
    applyTransform();
  }

  function focusRoom(roomId, zoomTarget = 1.08, emp = null) {
    if (emp && (!state.mapCover || Math.max(state.scale, zoomTarget) > .6)) roomId = onStage(emp).room_id;
    const node = buildingEl?.querySelector(`.rh-room[data-room="${CSS.escape(roomId)}"]`);
    if (!node || !viewport) return;
    const actor = emp && node.querySelector(`.rh-actor[data-emp="${CSS.escape(emp.id)}"]`);
    world.getAnimations().forEach(a => a.cancel());
    const start = world.style.transform;
    const nr = (actor || node).getBoundingClientRect();
    const wr = world.getBoundingClientRect();
    const cx = (nr.left + nr.width / 2 - wr.left) / state.scale;
    const cy = (nr.top + nr.height / 2 - wr.top) / state.scale;
    state.scale = Math.max(state.scale, zoomTarget);
    state.ox = Math.round(availableWidth() / 2 - cx * state.scale);
    state.oy = Math.round(viewport.clientHeight / 2 - cy * state.scale);
    applyTransform();
    if (start && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      world.animate([{ transform: start }, { transform: world.style.transform }], { duration: 190, easing: 'ease-out' });
    }
  }

  function getRoom(roomId) {
    for (const fl of state.building?.floors || []) {
      const rm = fl.rooms.find(r => r.id === roomId);
      if (rm) return { floor: fl, room: rm };
    }
    return null;
  }

  function getEmp(empId) {
    return employeesById.get(empId) || null;
  }

  function findRoomItems(room) {
    return room?.items || [];
  }

  function adoptLive(live) {
    const previous = employeesById;
    for (const emp of live.employees) {
      const old = previous.get(emp.id);
      if (old && !state.editMode && !replay && lastSeq !== null &&
          ['reply','approval'].includes(emp.attention_kind) &&
          !live.collaboration?.events?.some(e=>e.seq>lastSeq && e.room===emp.id && e.kind==='escalate') &&
          (old.attention_kind !== emp.attention_kind || emp.task_id !== old.task_id)) {
        signal(emp.id,'main',warning(emp));
      }
      if (!emp.visit && !emp.task_id && emp.completed_task?.id && old?.task_id === emp.completed_task.id) {
        delete emp.outing;
        emp.pose = 'celebrate';
        emp.work_label = '已完成';
        emp.activity = 'done';
      }
    }
    employeesById.clear();
    for (const emp of live.employees) employeesById.set(emp.id,emp);
    state.live = live;
  }

  function applyBuildingPayload(data) {
    if (state.building?.edit_revision !== data.building.edit_revision) state.preview = null;
    capturePositions();
    state.building = data.building;
    state.catalog = data.catalog || {};
    state.templates = data.templates || {};
    state.appearanceOptions = data.appearance_options || RehearsalArt.DEFAULT_OPTIONS;
    state.accents = data.accents || ['#7c6ae6', '#4a9eff', '#38b28c', '#d99b38', '#d46a84', '#6b8299'];
    adoptLive(data.live);
    state.loaded = true;
    renderBuilding(false);
    updateLive();
  }

  function resetCanvas() {
    employeesById.clear();
    lastSeq = null;
    routes.clear();
    stopReplay(false);
    rememberView();
    if (draftId) parkedDrafts.set(state.canvas, draftId);
    epoch++;
    request++;
    lastFetch = 0;
    Object.assign(state, { loaded: false, loading: false, building: null, canvas: canvasId,
      live: null, structureSig: '', designDraft: '', searchQuery: '', attnCursor: 0 });
    resetRooms();
    linksSvg.replaceChildren();
    bar.querySelector('.rh-search').value = '';
    searchResults.hidden = true;
    setEditing(false);
  }

  async function refresh(full = false, force = false) {
    if (!state.open) return;
    if (state.canvas !== canvasId) resetCanvas();
    // Explicit updates supersede an older poll. Only the latest sequence can apply its result.
    if (replay || document.hidden || editingBusy || (!force && (state.loading || Date.now() - lastFetch < 2200))) return;
    lastFetch = Date.now();
    const seq = ++request, cur = canvasId;
    const valid = () => seq === request && state.open && cur === canvasId;
    state.loading = true;
    try {
      if (state.loaded && (!full || draftId)) {
        const live = await api('office_live', { canvas: cur, draft_id: draftId });
        if (!valid()) return;
        if (draftId && live.edit_revision !== state.building.edit_revision) throw Error('草稿已变化，请取消后重试');
        if (live.edit_revision === state.building.edit_revision) {
          // 仅在同一布局内冻结穿着。还没到衣柜时暂停，保留身上那套而非终点预览。
          if (!state.editMode) {
            const trips=new Map([...walking].map(node=>[node.dataset.emp,node.walk]));
            for (const emp of live.employees) {
              if (!(live.paused || emp.paused || emp.attention_kind || emp.needs_attention)) continue;
              const trip=trips.get(emp.id);
              const worn=trip ? trip.outfit : getEmp(emp.id)?.outfit;
              if (worn) emp.outfit=worn;
              else delete emp.outfit;
            }
          }
          capturePositions(live);
          adoptLive(live);
          updateLive();
          if (!stale.hidden) stale.hidden = true;
          return;
        }
      }
      const parked = parkedDrafts.get(cur);
      const data = parked ? await api('office_draft', {canvas:cur, action:'resume', draft_id:parked}) :
        await api('office_building', { canvas: cur });
      if (!valid()) return;
      if (parked) {
        parkedDrafts.delete(cur);
        if (data.draft_id) {
          setEditing(true);
          syncHistory(data);
        } else notify('临时布局草稿已过期，已加载保存的布局');
      }
      const first = !state.loaded;
      applyBuildingPayload(data);
      if (first) restoreView();
      stale.hidden = true;
    } catch (err) {
      if (valid()) {
        stale.hidden = false;
        stale.title = err.message || '无法同步办公室';
      }
    } finally {
      if (seq === request) state.loading = false;
    }
  }

  function updateLive() {
    lightCity();
    renderToolbarCounts();
    renderLiveLayer();
    collaboration();
    if (state.drawerOpen) renderDrawer();
    if (!searchResults.hidden) renderSearchResults();
    if (state.selected) renderPanel();
    if (state.follow) {
      const emp = getEmp(state.follow);
      if (emp?.room_id) focusRoom(emp.room_id, state.scale, emp);
      else stopFollowing();
    }
  }

  function editBuilding(action, fields = {}) {
    return mutate('office_edit', { action, ...fields });
  }

  const atmosphere = { light:'auto', weather:'clear', effects:'on', quality:'auto', facade:'glass' };
  try { Object.assign(atmosphere, JSON.parse(localStorage.getItem('office.atmosphere'))); } catch {}
  let replay = null, lastSeq = null, routes = new Map();

  function lightCity() {
    const hour = new Date().getHours();
    const time = hour < 6 || hour >= 20 ? 'night' : hour < 8 || hour >= 17 ? 'dusk' : 'day';
    const mode = atmosphere.light === 'auto' ? time : atmosphere.light;
    if (root.dataset.time !== mode) root.dataset.time = mode;
    if (root.dataset.weather !== atmosphere.weather) root.dataset.weather = atmosphere.weather;
    if (root.dataset.effects !== atmosphere.effects) root.dataset.effects = atmosphere.effects;
    const facade = atmosphere.facade === 'terrace' ? 'terrace' : 'glass';
    if (root.dataset.facade !== facade) root.dataset.facade = facade;
    const economy = atmosphere.quality === 'low' || (atmosphere.quality !== 'full' &&
      (state.live?.employees?.length >= 100 || matchMedia('(prefers-reduced-motion: reduce)').matches));
    root.classList.toggle('economy', economy);
    if (economy) stopWalks();
  }

  function showUsage() {
    if (!state.live) return notify('办公室尚未同步');
    const body = dialog('消耗统计');
    const people = state.live.employees;
    const table = h('table','','rh-usage');
    const row = (parent, label, group) => {
      const tr = h('tr');
      const sum = key => group.reduce((n,e)=>n+Number(e[key]||0),0);
      for (const value of [label, sum('calls_count').toLocaleString(), sum('tokens_total').toLocaleString()]) tr.append(h('td',value));
      parent.append(tr);
    };
    const head = table.createTHead().insertRow();
    for (const label of ['常驻房间','已结算调用','Token']) head.append(h('th',label));
    const groups = new Map();
    for (const emp of people) {
      if (!groups.has(emp.room_id)) groups.set(emp.room_id,[]);
      groups.get(emp.room_id).push(emp);
    }
    const list = table.createTBody();
    for (const [id,group] of groups) row(list,getRoom(id)?.room.name || '未入驻',group);
    const other = state.live.other_usage;
    if (other?.calls_count) row(list,'历史及未归属',[other]);
    row(table.createTFoot(),'合计',other?.calls_count ? [...people,other] : people);
    body.append(table);
  }

  function settings() {
    const body = dialog('办公室环境');
    for (const [key,label,choices] of [
      ['light','光线',{auto:'跟随本机时间',day:'白昼',dusk:'暮色',night:'夜晚'}],
      ['weather','窗外效果',{clear:'晴朗',rain:'细雨',snow:'飘雪'}],
      ['facade','空区外立面',{glass:'玻璃幕墙',terrace:'观景露台'}],
      ['quality','渲染质量',{auto:'自动',full:'完整',low:'轻量'}],
      ['effects','协作动画',{on:'开启',off:'关闭'}],
    ]) {
      const row = h('label',label,'rh-pref');
      const sel = h('select');
      for (const [value,text] of Object.entries(choices)) sel.add(new Option(text,value));
      sel.value = atmosphere[key];
      sel.onchange = () => {
        atmosphere[key] = sel.value;
        lightCity();
        if (atmosphere.effects === 'off') clearSignals();
        try { localStorage.setItem('office.atmosphere',JSON.stringify(atmosphere)); } catch {}
      };
      row.append(sel);
      body.append(row);
    }
  }

  function clearSignals() {
    world.querySelectorAll('.rh-signal').forEach(n=>n.remove());
  }

  function endpoint(id) {
    const emp = getEmp(id);
    const rid = (root.classList.contains('map-active') ? emp : onStage(emp))?.room_id || (id === 'main' ? 'director' : '');
    if (!rid) return null;
    const card = buildingEl.querySelector(`.rh-room[data-room="${CSS.escape(rid)}"]`);
    const who = root.classList.contains('map-active') ? '.rh-map-person' : '.rh-actor';
    return card?.querySelector(who + `[data-emp="${CSS.escape(id)}"]`) || card;
  }

  function signal(source,target,label) {
    if (root.classList.contains('economy') || atmosphere.effects !== 'on' || matchMedia('(prefers-reduced-motion: reduce)').matches ||
        document.hidden || state.editMode || world.querySelectorAll('.rh-signal').length >= 4) return;
    const from = endpoint(source), to = endpoint(target);
    if (!from && !to) return;
    const wr = world.getBoundingClientRect();
    const pos = el => {
      const r = el.getBoundingClientRect();
      return [(r.left+r.width/2-wr.left)/state.scale,(r.top+r.height*.27-wr.top)/state.scale];
    };
    const [x,y] = pos(from || to), [u,v] = pos(to || from);
    const lane = [...world.querySelectorAll('.rh-signal')].filter(el =>
      el.dataset.source === source && el.dataset.target === target).length;
    const tag = h('span', label, 'rh-signal');
    tag.dataset.source = source || '';
    tag.dataset.target = target || '';
    world.append(tag);
    const step = (a,b,opacity) => ({transform:`translate(${a}px,${b-lane*26/state.scale}px) translate(-50%,-50%) scale(${1/state.scale})`,opacity});
    const anim = tag.animate([step(x,y,0),step(x,y-18,1),step((x+u)/2,Math.min(y,v)-48,1),
      step(u,v-18,1),step(u,v-12,0)],{duration:1300,easing:'ease-in-out'});
    anim.onfinish = () => tag.remove();
  }

  function collaboration() {
    const {events=[], meetings=[]} = state.live.collaboration || {};
    const next = new Map();
    const routeKey = (task,ref) => JSON.stringify([task || '',ref]);
    const deliveries = new Set(events.filter(e=>e.kind==='delivered' && e.sender).map(e=>routeKey(e.task,e.ref)));
    const dispatches = new Set(events.filter(e=>e.kind==='delegated').map(e=>routeKey(e.task,e.ref)));
    const reports = new Set(events.filter(e=>e.seq > lastSeq && e.kind==='progress_report' && e.sender)
      .map(e=>routeKey(e.task,[e.sender,e.room])));
    for (const e of state.live.employees) {
      for (const d of e.waiting_targets || []) {
        if (!d.node) continue;
        const key = routeKey(e.task_id,d.node);
        next.set(key,[e.id,d.room_id,d.settled]);
        if (!replay && lastSeq !== null && !routes.has(key) && !deliveries.has(key) && !d.settled) signal(e.id,d.room_id,'派发');
      }
    }
    for (const event of events) {
      if (replay || lastSeq === null || event.seq <= lastSeq) continue;
      const key = routeKey(event.task,event.ref);
      const pair = next.get(key) || routes.get(key);
      if (event.kind === 'delivered' && event.sender) {
        if (!reports.has(routeKey(event.task,[event.sender,event.room]))) signal(event.sender,event.room,dispatches.has(key) || pair ? '派发' : '送达');
      } else if (event.kind === 'progress_report') signal(event.sender || pair?.[1],event.room,'汇报');
      else if (['branch_done','subtask_done'].includes(event.kind)) signal(event.room,event.target || pair?.[0],'交付');
      else if (event.kind === 'delegated' && !pair && !deliveries.has(key)) signal(event.room,event.target,'派发');
      else if (event.kind === 'escalate') signal(event.room,'main','待确认');
      else if (event.kind === 'artifact_reviewed') signal(event.room,'','审核');
      else if (event.kind === 'artifact_created') signal(event.room,'','成果');
      else if (event.kind === 'meeting_turn') {
        signal(event.room,'','发言');
        const speaker = endpoint(event.room);
        if (!state.editMode && atmosphere.effects === 'on' && !root.classList.contains('economy') &&
            !matchMedia('(prefers-reduced-motion: reduce)').matches && speaker?.classList.contains('visiting')) {
          speaker.querySelector('.rh-hand')?.animate(
            [{rotate:'0deg'},{rotate:'-48deg'},{rotate:'-28deg'},{rotate:'-48deg'},{rotate:'0deg'}],
            {duration:1250, easing:'ease-in-out'});
        }
      }
    }
    routes = next;
    lastSeq = events.at(-1)?.seq || 0;
    // 保留未变化的会议标记，避免每次轮询重建和闪烁。
    if (!meetings.length && !buildingEl.querySelector('.in-meeting, .rh-meeting')) return;
    const members = new Set(), badges = new Map();
    if (!state.editMode) for (const m of meetings) {
      for (const id of m.participants) members.add(id);
      const card = roomCards.get(meetingRoom(m));
      if (!card) continue;
      if (!badges.has(card)) badges.set(card, []);
      badges.get(card).push(m);
    }
    for (const el of buildingEl.querySelectorAll('.rh-actor, .rh-map-person')) {
      el.classList.toggle('in-meeting', members.has(el.dataset.emp));
    }
    for (const tag of buildingEl.querySelectorAll('.rh-meeting')) {
      if (!badges.has(tag.parentElement)) tag.remove();
    }
    for (const [card, group] of badges) {
      const tag = card.querySelector('.rh-meeting') || h('span','','rh-meeting');
      const label = meetingLabel(group);
      const title = group.map(m=>m.topic+' · '+m.participants.map(id=>getEmp(id)?.name || id).join('、')).join('\n');
      if (tag.textContent !== label) tag.textContent = label;
      if (tag.title !== title) tag.title = title;
      if (!tag.parentElement) card.append(tag);
    }
  }

  function stopReplay(sync = true) {
    if (!replay) return;
    clearTimeout(replay.timer);
    replay.box.remove();
    replay = null;
    root.classList.remove('replaying');
    document.body.classList.remove('rehearsal-replaying');
    world.querySelectorAll('.rh-cue').forEach(el=>el.classList.remove('rh-cue'));
    clearSignals();
    buildingEl.inert = false;
    if (sync && state.open) refresh(false,true);
  }

  function playTimeline(events,title) {
    if (!events.length) return notify('这项任务没有时间线');
    request++;
    state.loading = false;
    clearTimeout(pendingClick);
    closePanel();
    clearSignals();
    drawerEl.hidden = true;
    state.drawerOpen = false;
    closePopovers();
    hideHoverTip();
    stopWalks();
    root.classList.add('replaying');
    document.body.classList.add('rehearsal-replaying');
    buildingEl.inert = true;
    const box = h('section','','rh-replay'), controls = h('div','','rh-controls');
    const speed = h('select'), seek = h('input'), readout = h('div','','rh-caption');
    const player = replay = {box,timer:0};
    let index = 0, playing = false, started = 0, remaining = 0;
    for (const n of [1,2,5,10]) speed.add(new Option(n+'×',n));
    speed.value='2';
    speed.setAttribute('aria-label','回放速度');
    seek.type='range'; seek.min=0; seek.max=events.length-1; seek.value=0;
    seek.setAttribute('aria-label','事件位置');
    const toggle = btn('播放',()=>{
      if (playing) return pause();
      if (index === events.length-1) show(0);
      playing = true;
      schedule();
    },'rh-btn primary');
    function pause() {
      if (playing) remaining = Math.max(0,remaining-(performance.now()-started)*player.rate);
      clearTimeout(player.timer);
      playing=false;
      toggle.textContent='播放';
    }
    function schedule() {
      clearTimeout(player.timer);
      if (index === events.length-1) return pause();
      started=performance.now();
      player.rate=Number(speed.value);
      toggle.textContent='暂停';
      player.timer=setTimeout(()=>{
        if (player !== replay || !playing) return;
        show(index+1);
        schedule();
      },Math.max(350,remaining/player.rate));
    }
    function show(i) {
      index=Math.max(0,Math.min(events.length-1,i));
      const e=events[index];
      remaining=((events[index+1]?.stamp || e.stamp)-e.stamp)*1000;
      seek.value=index;
      const name=getEmp(e.room)?.name || e.actor || e.room;
      const target=e.target ? ' → '+(getEmp(e.target)?.name || e.target) : '';
      readout.textContent=(index+1)+' / '+events.length+' · '+new Date(e.stamp*1000).toLocaleString('zh-CN')+' · '+name+target+'　'+e.summary;
      world.querySelectorAll('.rh-cue').forEach(el=>el.classList.remove('rh-cue'));
      for (const id of [e.room,e.target]) {
        const el=id && endpoint(id);
        if (el) { el.classList.add('rh-cue'); el.closest('.rh-room').classList.add('rh-cue'); }
      }
      clearSignals();
      if (e.target) signal(e.room,e.target,['delegated','delivered','dispatched','batch_dispatched'].includes(e.kind)?'派发':'交付');
    }
    seek.oninput=()=>{pause();show(Number(seek.value));};
    speed.onchange=()=>{if(playing){pause();playing=true;schedule();}};
    controls.append(h('strong','回放 · '+title),btn('上一步',()=>{pause();show(index-1);},'rh-btn'),toggle,
      btn('下一步',()=>{pause();show(index+1);},'rh-btn'),speed,btn('返回实时',stopReplay,'rh-btn'));
    box.append(controls,seek,readout);
    root.append(box);
    show(0);
    playing=true;
    schedule();
  }

  async function replayMenu() {
    const body=dialog('任务回放'), session=epoch;
    const rows=await api('office_replay',{canvas:canvasId});
    if (!currentPage(body) || session!==epoch) return;
    if (!rows.length) body.append(h('p','暂无可回放的任务'));
    else {
      const filter=h('input');
      filter.type='search';
      filter.placeholder='搜索最近 100 项任务';
      filter.oninput=()=>body.querySelectorAll('button').forEach(b=>{ b.hidden=!b.textContent.toLowerCase().includes(filter.value.trim().toLowerCase()); });
      body.append(filter);
    }
    for (const row of rows) body.append(btn(row.title,async()=>{
      const events=await api('office_replay',{canvas:canvasId,task:row.id});
      if (!currentPage(body) || session!==epoch || !state.open) return;
      $('tools').close();
      playTimeline(events,row.title);
    },'rh-result'));
  }

  const MODE_LABELS = { daily: '日常', work: '工作' };

  function setViewMode(key) {
    if (!Object.hasOwn(MODE_LABELS,key)) return;
    stopWalks();
    hideHoverTip();
    state.viewMode = key;
    if (modeBtn) modeBtn.textContent = (MODE_LABELS[key] || '日常') + ' ▾';
    modeMenu?.querySelectorAll('button[data-mode]').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.mode === key)));
    closePopovers();
    applyTransform();
    if (!state.live) return;
    updateLive();
    if (state.selected?.type === 'emp') {
      const emp = getEmp(state.selected.id);
      if (emp?.room_id) reveal(emp.room_id, emp);
    }
  }

  function handleKeyDown(ev) {
    if (ev.isComposing || ev.keyCode === 229 || !state.open || document.querySelector('dialog[open], body > .panel:not([hidden])')) return false;
    if (ev.target.closest?.('.rh-furn-wardrobe') && ['Enter',' '].includes(ev.key)) {
      ev.preventDefault();
      if (!ev.repeat && !root.classList.contains('map-active')) openTeamWardrobe();
      return true;
    }
    const typing = !!ev.target.closest?.('input, textarea, select, [contenteditable]');
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'f') {
      ev.preventDefault();
      searchInput?.focus();
      searchInput?.select();
      return true;
    }
    if (state.editMode && (ev.ctrlKey || ev.metaKey)) {
      const k = ev.key.toLowerCase();
      if (k === 'z' && !ev.shiftKey) {
        ev.preventDefault();
        if (draftId) mutate('office_draft', { action: 'undo' }).catch(err => notify(err.message));
        return true;
      }
      if (k === 'y' || (k === 'z' && ev.shiftKey)) {
        ev.preventDefault();
        if (draftId) mutate('office_draft', { action: 'redo' }).catch(err => notify(err.message));
        return true;
      }
    }
    if (!typing && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
      if (ev.key === '/') {
        ev.preventDefault();
        searchInput?.focus();
        searchInput?.select();
        return true;
      }
      if (ev.key === '0') {
        ev.preventDefault();
        fitView();
        return true;
      }
      if (ev.key === 'e' || ev.key === 'E') {
        ev.preventDefault();
        (state.editMode ? finishEdit(true) : setEditing(true))?.catch?.(err => notify(err.message));
        return true;
      }
    }
    if (ev.key !== 'Escape') return false;
    ev.stopPropagation();
    ev.preventDefault();
    clearTimeout(pendingClick);
    if (replay) { stopReplay(); return true; }
    if (modeMenu && !modeMenu.hidden || moreMenu && !moreMenu.hidden) { closePopovers(); return true; }
    if (drag) endDrag(false);
    else if (!searchResults.hidden) {
      searchInput.focus({ preventScroll: true });
      searchResults.hidden = true;
    }
    else if (state.selected) closePanel();
    else if (state.drawerOpen) {
      state.drawerOpen = false;
      drawerEl.hidden = true;
      renderToolbarCounts();
    } else if (state.editMode && !draftId) setEditing(false);
    else if (draftId) notify('请完成或取消编辑');
    return true;
  }

  function showHoverTip(actorEl) {
    if (!hoverTip || state.editMode || replay || root.classList.contains('map-active')) return hideHoverTip();
    const emp = getEmp(actorEl.dataset.emp);
    if (!emp) return hideHoverTip();
    const parts = [emp.name, emp.attention_label || presence(emp)];
    if (emp.stall_reason) parts.push(emp.stall_reason);
    else if (emp.task_title) parts.push(emp.task_title.slice(0, 22) + (emp.busy && emp.elapsed_sec ? ' · ' + fmtElapsed(emp.elapsed_sec) : ''));
    else if (emp.busy && emp.elapsed_sec) parts.push(fmtElapsed(emp.elapsed_sec));
    hoverTip.textContent = parts.join(' · ');
    const r = actorEl.getBoundingClientRect();
    hoverTip.hidden = false;
    const tw = hoverTip.offsetWidth || 120;
    const left = Math.max(8, Math.min(window.innerWidth - tw - 8, r.left + r.width / 2 - tw / 2));
    const top = Math.max(8, r.top - (hoverTip.offsetHeight || 26) - 6);
    hoverTip.style.left = Math.round(left) + 'px';
    hoverTip.style.top = Math.round(top) + 'px';
  }

  function initDOM() {
    root = document.getElementById('rehearsal');
    if (!root) return;
    root.replaceChildren();

    headerTools = document.getElementById('rhHeaderTools');
    if (!headerTools) {
      headerTools = h('div', '', 'rh-header-tools');
      headerTools.id = 'rhHeaderTools';
      const header = document.querySelector('header');
      const nav = header?.querySelector('nav');
      if (header) header.insertBefore(headerTools, nav || null);
    }
    headerTools.replaceChildren();
    headerTools.hidden = !state.open;

    bar = h('div', '', 'rh-toolbar');

    const modeWrap = h('div', '', 'rh-pop-wrap rh-mode-wrap');
    modeBtn = btn((MODE_LABELS[state.viewMode] || '日常') + ' ▾', ev => {
      ev.stopPropagation();
      const willOpen = modeMenu.hidden;
      closePopovers();
      modeMenu.hidden = !willOpen;
      modeBtn.setAttribute('aria-expanded', String(willOpen));
    }, 'rh-btn');
    modeBtn.id = 'rhModeBtn';
    modeBtn.setAttribute('aria-haspopup', 'menu');
    modeBtn.setAttribute('aria-expanded', 'false');
    modeMenu = h('div', '', 'rh-popover rh-seg');
    modeMenu.id = 'rhModeMenu';
    modeMenu.hidden = true;
    modeMenu.setAttribute('role', 'menu');
    for (const [key, label] of Object.entries(MODE_LABELS)) {
      const b = btn(label, () => setViewMode(key));
      b.dataset.mode = key;
      b.setAttribute('role', 'menuitem');
      b.setAttribute('aria-pressed', String(state.viewMode === key));
      modeMenu.append(b);
    }
    modeWrap.append(modeBtn, modeMenu);

    const searchWrap = h('div', '', 'rh-search-wrap');
    searchInput = h('input', '', 'rh-search');
    searchInput.type = 'search';
    searchInput.placeholder = '搜索员工或房间… (/)';
    searchInput.setAttribute('aria-label', '搜索员工或房间');
    searchResults = h('div', '', 'rh-search-results');
    searchResults.hidden = true;
    searchInput.addEventListener('input', () => {
      state.searchQuery = searchInput.value.trim();
      renderSearchResults();
    });
    searchInput.addEventListener('focus', renderSearchResults);
    searchInput.addEventListener('click', () => {
      if (searchResults.hidden && state.searchQuery) renderSearchResults();
    });
    searchWrap.addEventListener('keydown', ev => {
      if (ev.isComposing || ev.keyCode === 229) return;
      if (ev.key === 'Enter' && ev.target === searchInput) {
        ev.preventDefault();
        if (!searchResults.hidden) searchResults.querySelector('button')?.click();
        return;
      }
      if (!['ArrowUp', 'ArrowDown'].includes(ev.key) || !state.searchQuery) return;
      ev.preventDefault();
      if (searchResults.hidden) renderSearchResults();
      const rows = [...searchResults.querySelectorAll('button')];
      const i = rows.indexOf(ev.target);
      const next = i + (ev.key === 'ArrowDown' ? 1 : -1);
      (i < 0 && ev.key === 'ArrowUp' ? rows.at(-1) : rows[next] || searchInput)?.focus();
    });
    searchWrap.addEventListener('focusout', ev => {
      if (!searchWrap.contains(ev.relatedTarget)) searchResults.hidden = true;
    });
    searchWrap.append(searchInput, searchResults);

    const actions = h('div', '', 'rh-actions');
    const attnBtn = btn('待处理 0', jumpNextAttention, 'rh-btn warn');
    attnBtn.id = 'rhAttnBtn';
    attnBtn.hidden = true;
    const unBtn = btn('未入驻 0', () => {
      closePopovers();
      state.drawerOpen = !state.drawerOpen;
      drawerEl.hidden = !state.drawerOpen;
      if (state.drawerOpen) renderDrawer();
    }, 'rh-btn');
    unBtn.id = 'rhUnassignedBtn';
    historyBar = h('div', '', 'rh-history');
    historyBar.hidden = true;
    historyBar.append(
      btn('撤销', () => mutate('office_draft', { action: 'undo' }), 'rh-btn'),
      btn('重做', () => mutate('office_draft', { action: 'redo' }), 'rh-btn'),
      btn('取消编辑', () => finishEdit(false), 'rh-btn'),
    );
    const editBtn = btn('编辑布局', () => state.editMode ? finishEdit(true) : setEditing(true), 'rh-btn');
    stale = btn('同步中断 · 重试', () => refresh(true, true), 'rh-btn warn');
    stale.hidden = true;
    editBtn.id = 'rhEditBtn';

    const moreWrap = h('div', '', 'rh-pop-wrap rh-more-wrap');
    moreBtn = btn('⋯', ev => {
      ev.stopPropagation();
      const willOpen = moreMenu.hidden;
      closePopovers();
      moreMenu.hidden = !willOpen;
      moreBtn.setAttribute('aria-expanded', String(willOpen));
    }, 'rh-btn');
    moreBtn.id = 'rhMoreBtn';
    moreBtn.title = '更多选项';
    moreBtn.setAttribute('aria-label', '更多选项');
    moreBtn.setAttribute('aria-haspopup', 'menu');
    moreBtn.setAttribute('aria-expanded', 'false');
    moreMenu = h('div', '', 'rh-popover');
    moreMenu.id = 'rhMoreMenu';
    moreMenu.hidden = true;
    moreMenu.setAttribute('role', 'menu');
    moreMenu.append(
      btn('消耗统计', () => { closePopovers(); showUsage(); }, 'rh-btn rh-usage-open'),
      btn('环境', () => { closePopovers(); settings(); }, 'rh-btn rh-ambient'),
      btn('回放', () => { closePopovers(); replayMenu(); }, 'rh-btn rh-history-open'),
    );
    moreWrap.append(moreBtn, moreMenu);

    document.addEventListener('click', ev => {
      if (!searchWrap.contains(ev.target)) searchResults.hidden = true;
      if (!modeWrap.contains(ev.target) && !moreWrap.contains(ev.target)) closePopovers();
    });

    actions.append(stale, attnBtn, unBtn, historyBar, editBtn, moreWrap);
    bar.append(searchWrap, modeWrap, actions);
    headerTools.append(bar);

    const body = h('div', '', 'rh-body');
    viewport = h('div', '', 'rh-viewport');
    world = h('div', '', 'rh-world');
    buildingEl = h('div', '', 'rh-building');
    linksSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    linksSvg.setAttribute('class', 'rh-links-svg');
    world.append(buildingEl, linksSvg);
    lightCity();
    visibility = new IntersectionObserver(entries => {
      for (const { target, isIntersecting } of entries) {
        if (target.isConnected) target.classList.toggle('offscreen', !isIntersecting);
      }
    }, { root: viewport, rootMargin: '80px' });
    hoverTip = h('div', '', 'rh-hover-tip');
    hoverTip.hidden = true;
    viewport.append(RehearsalArt.cityscape(), h('div', '', 'rh-weather'), world);
    root.append(hoverTip);

    viewport.addEventListener('pointerover', ev => {
      const actor = ev.target.closest?.('.rh-actor');
      if (actor && viewport.contains(actor)) showHoverTip(actor);
    });
    viewport.addEventListener('pointerout', ev => {
      const actor = ev.target.closest?.('.rh-actor');
      if (actor && !actor.contains(ev.relatedTarget)) hideHoverTip();
    });

    // 拖拽平移与滚轮缩放
    let pan = null, suppress = false, drag;
    function endDrag(commit) {
      if (!drag) return;
      const { ghost, run } = drag;
      drag = null;
      ghost?.remove();
      viewport.querySelectorAll('.rh-drop').forEach(n => n.classList.remove('rh-drop'));
      if (commit && run) run().catch(err => notify(err.message));
    }
    function dragOver(ev) {
      if (!drag || ev.pointerId !== drag.pointer || !ev.target.closest) return;
      if (!drag.ghost && Math.hypot(ev.clientX-drag.x, ev.clientY-drag.y) < 5) return;
      suppress = true;
      clearTimeout(pendingClick);
      if (!drag.ghost) {
        drag.ghost = h('div', drag.label, 'rh-drag-label');
        viewport.append(drag.ghost);
      }
      const { ghost, emp, item, roomId } = drag;
      const floor = ev.target.closest('.rh-floor-row');
      const card = ev.target.closest('.rh-room');
      const target = card?.dataset.room;
      const dest = getRoom(target)?.room;
      drag.run = null;
      viewport.querySelectorAll('.rh-drop').forEach(n => n.classList.remove('rh-drop'));
      ghost.textContent = drag.label;
      ghost.style.left = (ev.clientX + 10) + 'px';
      ghost.style.top = (ev.clientY + 10) + 'px';
      ghost.style.width = '';
      if (emp && dest) {
        const fac = ev.target.closest('[data-furniture]')?.dataset.furniture;
        const desk = dest.items.find(i => i.id === fac && i.work);
        ghost.textContent += ' → ' + (desk?.label || dest.name);
        drag.run = () => editBuilding('assign_employee', { employee_id: emp, room_id: target, facility: desk?.id || '' });
      } else if (item && target === roomId) {
        const rect = card.querySelector('.rh-room-stage').getBoundingClientRect();
        const unit = rect.width / dest.slots;
        const slot = Math.max(0, Math.min(dest.slots-item.span, item.slot + Math.round((ev.clientX-drag.x)/unit)));
        ghost.style.left = rect.left + slot*unit + 'px';
        ghost.style.top = rect.top + 4 + 'px';
        ghost.style.width = unit*item.span + 'px';
        ghost.textContent += ' · ' + slot;
        if (!dest.items.some(i => i.id !== item.id && i.lane === item.lane && slot < i.slot+i.span && slot+item.span > i.slot))
          drag.run = () => editBuilding('move_item', {room_id:roomId, item_id:item.id, slot});
      } else if (!emp && !item && floor && target !== roomId) {
        const ids = [...floor.querySelectorAll('.rh-room')].map(n => n.dataset.room).filter(id => id !== roomId);
        const index = card ? ids.indexOf(target) + Number(ev.clientX > card.getBoundingClientRect().left + card.getBoundingClientRect().width/2) : ids.length;
        ghost.textContent += ' → 第 ' + (index+1) + ' 间';
        drag.run = () => editBuilding('move_room', {room_id:roomId,target_floor_id:floor.dataset.floor,target_index:index});
      }
      if (drag.run) (card || floor).classList.add('rh-drop');
      ghost.classList.toggle('invalid', !drag.run);
    }
    viewport.addEventListener('click', ev => {
      if (suppress && ev.detail) { ev.stopPropagation(); return; }
      if (replay || ev.target.closest('.rh-room, button, .rh-drawer, .rh-zoom')) return;
      clearTimeout(pendingClick);
      closePanel();
      drawerEl.hidden = true;
      state.drawerOpen = false;
      renderToolbarCounts();
      if (ev.detail === 2) fitView();
    }, true);
    document.addEventListener('keydown', handleKeyDown, true);
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) rememberView();
      else refresh(false, true);
    });
    window.addEventListener('pagehide', rememberView);
    viewport.addEventListener('pointerdown', ev => {
      suppress = false;
      if (state.editMode && !state.preview && ev.button === 0 && !ev.target.closest('button, input, select')) {
        const emp = ev.target.closest('[data-emp]')?.dataset.emp;
        const roomId = ev.target.closest('.rh-room')?.dataset.room;
        const room = getRoom(roomId)?.room;
        const id = ev.target.closest('[data-furniture]')?.dataset.furniture;
        const item = room?.items.find(i => i.id === id);
        if (emp || item || ev.target.closest('.rh-room-head')) {
          if (!item?.fixed) drag = { emp, roomId, item, pointer:ev.pointerId, x:ev.clientX, y:ev.clientY,
            label: getEmp(emp)?.name || item?.label || room.name };
          ev.preventDefault();
          return;
        }
      }
      if (ev.button !== 0 || ev.target.closest('.rh-actor, .rh-room-edit-bar, button, input, select, .rh-drawer, .rh-zoom')) return;
      pan = { x: ev.clientX, y: ev.clientY, ox: state.ox, oy: state.oy, moved: false };
      viewport.classList.add('panning');
    });
    window.addEventListener('pointermove', ev => {
      if (drag) return dragOver(ev);
      if (!pan) return;
      const dx = ev.clientX - pan.x;
      const dy = ev.clientY - pan.y;
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) pan.moved = true;
      if (!pan.moved) return;
      suppress = true;
      stopFollowing();
      clearTimeout(pendingClick);
      state.ox = pan.ox + dx;
      state.oy = pan.oy + dy;
      applyTransform();
    });
    function endPan(ev) {
      if (drag && ev.type === 'pointerup') dragOver(ev);
      endDrag(ev.type === 'pointerup' && state.editMode);
      if (pan) {
        viewport.classList.remove('panning');
        pan = null;
      }
    }
    window.addEventListener('pointerup', endPan);
    window.addEventListener('pointercancel', endPan);
    window.addEventListener('blur', endPan);
    viewport.addEventListener('wheel', ev => {
      if (ev.target.closest('.rh-drawer')) return;
      stopFollowing();
      ev.preventDefault();
      const rect = viewport.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const my = ev.clientY - rect.top;
      const wx = (mx - state.ox) / state.scale;
      const wy = (my - state.oy) / state.scale;
      const factor = ev.deltaY < 0 ? 1.12 : 0.89;
      const next = Math.max(0.3, Math.min(2.2, state.scale * factor));
      state.scale = next;
      state.ox = mx - wx * next;
      state.oy = my - wy * next;
      applyTransform();
    }, { passive: false });

    zoomEl = h('div', '', 'rh-zoom');
    coverBtn = btn('简卡', () => {
      state.mapCover = !state.mapCover;
      coverBtn.setAttribute('aria-pressed', String(state.mapCover));
      coverBtn.title = state.mapCover ? '关闭远景简卡遮盖' : '开启远景简卡遮盖';
      try { localStorage.setItem('office.mapCover', state.mapCover ? 'on' : 'off'); } catch {}
      lastScale = undefined;
      applyTransform();
      renderLiveLayer();
    }, 'rh-cover-toggle');
    coverBtn.id = 'rhCoverToggle';
    coverBtn.setAttribute('aria-pressed', String(state.mapCover));
    coverBtn.title = state.mapCover ? '关闭远景简卡遮盖' : '开启远景简卡遮盖';
    zoomEl.append(
      btn('−', () => zoomBy(.82)),
      btn('适合窗口', fitView),
      coverBtn,
      h('span', '100%', 'rh-zoom-lod'),
      btn('＋', () => zoomBy(1.22)),
    );
    viewport.append(zoomEl);

    drawerEl = h('aside', '', 'rh-drawer');
    drawerEl.hidden = true;
    viewport.append(drawerEl);

    panelEl = h('aside', '', 'rh-panel');
    panelEl.hidden = true;
    body.append(viewport, panelEl);

    root.append(body);
    let lastWidth = 0, lastHeight = 0;
    new ResizeObserver(() => {
      if (!state.open || !viewport.clientHeight) return;
      const w = availableWidth(), h = viewport.clientHeight;
      const shrinking = w < lastWidth || h < lastHeight;
      lastWidth = w;
      lastHeight = h;
      if (!state.loaded || !shrinking) return;
      // 窗口变窄时，只把越界且能完整容纳的楼体移回可见区，保留手动缩放。
      const bounds = buildingEl.getBoundingClientRect(), frame = viewport.getBoundingClientRect();
      const x = bounds.left - frame.left, y = bounds.top - frame.top;
      if (bounds.width <= w && (x < 0 || x + bounds.width > w)) state.ox += (w - bounds.width) / 2 - x;
      if (bounds.height <= h && (y < 0 || y + bounds.height > h)) state.oy += (h - bounds.height) / 2 - y;
      applyTransform();
      if (!state.selected) return;
      const emp = state.selected.type === 'emp' && getEmp(state.selected.id);
      const room = emp ? emp.room_id : state.selected.id;
      if (room) reveal(room, emp);
    }).observe(viewport);
    applyTransform();
  }

  function renderToolbarCounts() {
    if (!root) return;
    const attnBtn = document.getElementById('rhAttnBtn');
    const attnCount = state.live?.attention_count || 0;
    if (attnBtn && attnBtn.textContent !== '待处理 ' + attnCount) {
      attnBtn.hidden = attnCount === 0;
      attnBtn.textContent = '待处理 ' + attnCount;
    }
    const unBtn = document.getElementById('rhUnassignedBtn');
    const unCount = state.live?.unassigned_ids?.length || 0;
    if (unBtn && (unBtn.hidden !== (unCount === 0 && !state.drawerOpen) || unBtn.textContent !== (unCount ? '未入驻 ' + unCount : '未入驻'))) {
      unBtn.hidden = unCount === 0 && !state.drawerOpen;
      unBtn.textContent = unCount ? '未入驻 ' + unCount : '未入驻';
    }
  }

  function renderSearchResults() {
    const q = state.searchQuery.toLowerCase();
    if (!q || !state.building) {
      searchResults.replaceChildren();
      searchResults.hidden = true;
      return;
    }
    const hits = [];
    for (const fl of state.building.floors) {
      for (const rm of fl.rooms) {
        if (rm.name.toLowerCase().includes(q)) {
          hits.push({ key: 'room-' + rm.id, label: rm.name, meta: fl.label + ' · 房间', action: () => { selectRoom(rm.id); focusRoom(rm.id, 1.12); } });
        }
      }
    }
    for (const emp of state.live?.employees || []) {
      if (emp.name.toLowerCase().includes(q) || (emp.task_title || '').toLowerCase().includes(q)) {
        const rmInfo = emp.room_id ? getRoom(onStage(emp).room_id)?.room.name : '未入驻';
        hits.push({
          key: 'emp-' + emp.id, label: emp.name, room: emp.room_id,
          meta: rmInfo + ' · ' + presence(emp),
          action: () => {
            selectEmp(emp.id);
            if (emp.room_id) focusRoom(emp.room_id, 1.25, getEmp(emp.id));
          },
        });
      }
    }
    hits.sort((a, b) => Number(b.label.toLowerCase() === q) - Number(a.label.toLowerCase() === q));
    const current = document.activeElement;
    const activeKey = searchResults.contains(current) && current.dataset.key;
    const rows = hits.slice(0, 12);
    const sig = JSON.stringify(rows.map(hit => [hit.key, hit.label, hit.meta, hit.room]));
    if (!searchResults.childElementCount || searchResults.dataset.sig !== sig) {
      searchResults.dataset.sig = sig;
      searchResults.replaceChildren();
      if (!rows.length) searchResults.append(h('div', '没有匹配的结果', 'rh-muted'));
      for (const hit of rows) {
        const row = btn('', () => {
          bar.querySelector('.rh-search').focus({preventScroll:true});
          searchResults.hidden = true;
          hit.action();
        }, 'rh-search-item');
        row.dataset.key = hit.key;
        row.append(h('span', hit.label), h('small', hit.meta, 'rh-muted'));
        searchResults.append(row);
      }
      // Removing the focused row fires focusout and hides the list synchronously.
      searchResults.hidden = false;
      if (activeKey) {
        const target = [...searchResults.children].find(row => row.dataset.key === activeKey);
        if (target) target.focus();
        else bar.querySelector('.rh-search').focus();
      } else searchResults.scrollTop = 0;
    }
    searchResults.hidden = false;
  }

  function jumpNextAttention() {
    if (state.editMode) return notify("请先完成或取消编辑");
    const items = state.live?.attention_items || [];
    if (!items.length) return;
    const item = items[state.attnCursor % items.length];
    state.attnCursor++;
    const emp = getEmp(item.employee_id);
    if (!emp || emp.task_id !== item.task_id) return taskDetail(item.task_id);
    selectEmp(item.employee_id);
    if (emp?.room_id) focusRoom(emp.room_id, 1.22, emp);
    else notify('「' + (emp?.name || item.employee_id) + '」尚未入驻房间，已在右侧打开详情');
  }

  function selectEmp(empId) {
    clearTimeout(pendingClick);
    if (state.preview || (state.editMode && state.selected?.type === 'room')) closePanel();
    if (state.follow !== empId) stopFollowing();
    state.selected = { type: 'emp', id: empId };
    state.panelSig = '';
    panelEl.hidden = false;
    highlightSelection();
    renderPanel(true);
    const emp = getEmp(empId);
    if (emp?.room_id) reveal(emp.room_id, emp);
  }

  function selectRoom(roomId) {
    clearTimeout(pendingClick);
    if (state.editMode && state.selected?.type === 'room' && state.selected.id !== roomId) closePanel();
    stopFollowing();
    state.selected = { type: 'room', id: roomId };
    state.panelSig = '';
    panelEl.hidden = false;
    highlightSelection();
    renderPanel(true);
    reveal(roomId);
  }

  function closePanel() {
    stopFollowing();
    state.selected = null;
    if (state.editMode) state.structureSig = '';
    state.preview = null;
    panelEl.hidden = true;
    panelEl.replaceChildren();
    highlightSelection();
    renderBuilding(false);
    renderLiveLayer();
  }

  function highlightSelection() {
    if (state.mapCover && !state.editMode && state.scale < .75) {
      for (const card of roomCards.values()) {
        if (card.mapArgs?.[1].length > 4) renderMap(card, ...card.mapArgs);
      }
    }
    buildingEl?.querySelectorAll('.rh-room.selected').forEach(el => el.classList.remove('selected'));
    buildingEl?.querySelectorAll('.rh-actor.selected, .rh-map-person.selected').forEach(el => el.classList.remove('selected'));
    if (!state.selected) return;
    if (state.selected.type === 'room') {
      buildingEl?.querySelector(`.rh-room[data-room="${CSS.escape(state.selected.id)}"]`)?.classList.add('selected');
    } else {
      buildingEl?.querySelectorAll(`:is(.rh-actor,.rh-map-person)[data-emp="${CSS.escape(state.selected.id)}"]`)
        .forEach(el => el.classList.add('selected'));
    }
  }

  function renderBuilding(force) {
    if (!buildingEl || !state.building) return;
    const sig = JSON.stringify([
      state.building.edit_revision,
      state.editMode,
      state.preview ? [state.preview.room_id, state.preview.token] : null,
      state.building.floors.map(f => [f.id, f.label, f.rooms.map(r => r.id)]),
    ]);
    if (!force && sig === state.structureSig) return;
    state.structureSig = sig;
    resetRooms();

    if (state.editMode) {
      buildingEl.append(btn('＋ 在顶部新建楼层', () => editBuilding('add_floor', { position: 'top' }), 'rh-add-floor-btn'));
    }
    buildingEl.append(h('div', '', 'rh-roof'));

    for (const fl of state.building.floors) {
      const row = h('div', '', 'rh-floor-row');
      row.dataset.floor = fl.id;
      const tag = h('div', '', 'rh-floor-tag');
      tag.title = '聚焦 ' + fl.label;
      if (!state.editMode) tag.append(h('div','','rh-lift'));
      tag.append(btn(fl.label, () => {
        stopFollowing();
        const rect = row.getBoundingClientRect(), wr = world.getBoundingClientRect();
        const x = (rect.left - wr.left) / state.scale, y = (rect.top - wr.top) / state.scale;
        state.scale = Math.max(.3, Math.min(1.65, (availableWidth() - 24) / row.offsetWidth));
        state.ox = (availableWidth() - row.offsetWidth * state.scale) / 2 - x * state.scale;
        state.oy = viewport.clientHeight / 2 - (y + row.offsetHeight / 2) * state.scale;
        applyTransform();
      }, 'rh-focus-floor'));
      if (state.editMode) {
        const pos = state.building.floors.indexOf(fl);
        for (const [label, at] of [['↑', pos-1], ['↓', pos+1]]) {
          if (at >= 0 && at < state.building.floors.length) tag.append(btn(label, () =>
            editBuilding('move_floor', {floor_id: fl.id, target_index: at}), 'rh-floor-del'));
        }
        tag.append(btn('复制', () => editBuilding('copy_floor', {floor_id: fl.id}), 'rh-floor-del'));
      }
      if (state.editMode && fl.rooms.length < 32 && state.building.floors.length > 1 && !fl.rooms.some(r => r.locked)) {
        tag.append(btn('删', async () => {
          if (fl.rooms.length) {
            const count = (state.live?.employees || []).filter(e => fl.rooms.some(r => r.id === e.room_id)).length;
            const ok = await uiConfirm(
              `删除「${fl.label}」及其 ${fl.rooms.length} 个房间` + (count ? `（${count} 名员工将退回未入驻）` : '') + '？',
              { title: '删除楼层', ok: '删除', danger: true },
            );
            if (!ok) return;
          }
          await editBuilding('remove_floor', { floor_id: fl.id, force_demolish: fl.rooms.length > 0 });
        }, 'rh-floor-del'));
      }
      const roomsWrap = h('div', '', 'rh-floor-rooms');
      if (state.editMode) {
        row.addEventListener('click', ev => {
          if (ev.target === row || ev.target === roomsWrap) openAddRoomDialog(fl.id, 'right');
        });
      }
      if (!fl.rooms.length && !state.editMode) {
        roomsWrap.append(h('div', '空楼层（进入编辑布局添加房间）', 'rh-room-empty-hint'));
      }
      if (state.editMode && fl.rooms.length > 0) {
        const leftAdd = btn('＋', ev => { ev.stopPropagation(); openAddRoomDialog(fl.id, 'left'); }, 'rh-add-room-slot left');
        leftAdd.title = '在左侧添加房间';
        leftAdd.setAttribute('aria-label', '在左侧添加房间');
        roomsWrap.append(leftAdd);
      }
      for (let idx = 0; idx < fl.rooms.length; idx++) {
        const rawRoom = fl.rooms[idx];
        const previewing = state.preview && state.preview.room_id === rawRoom.id;
        const rm = previewing && !state.preview.original ? state.preview.room : rawRoom;
        const card = h('div', '', 'rh-room' + (previewing ? ' previewing' : ''));
        card.dataset.room = rawRoom.id;
        card.dataset.lighting = rm.style?.lighting || 'warm';
        card.style.width = (rm.slots * SLOT_W + 4) + 'px';
        card.style.setProperty('--rh-wall', rm.style?.wall || '#232b38');
        card.style.setProperty('--rh-floor', rm.style?.floor || '#463c34');
        card.style.setProperty('--rh-accent', rm.style?.accent || '#7c6ae6');

        const head = h('div', '', 'rh-room-head');
        head.append(h('span', rm.name, 'rh-room-name'), h('div', '', 'rh-room-stats'));
        const stage = h('div', '', 'rh-room-stage');
        stage.style.height = ROOM_STAGE_H + 'px';
        stage.append(h('div', '', 'rh-room-light'), h('div', '', 'rh-room-lamp-bar'), h('div', '', 'rh-room-floor'));

        if (state.editMode) {
          const guides = h('div', '', 'rh-slot-guides');
          for (let s = 0; s < rm.slots; s++) guides.append(h('div', String(s), 'rh-slot-cell'));
          stage.append(guides);
          const editBar = h('div', '', 'rh-room-edit-bar');
          if (idx > 0) editBar.append(btn('←', ev => { ev.stopPropagation(); return editBuilding('move_room', { room_id: rawRoom.id, target_floor_id: fl.id, target_index: idx - 1 }); }));
          if (idx < fl.rooms.length - 1) editBar.append(btn('→', ev => { ev.stopPropagation(); return editBuilding('move_room', { room_id: rawRoom.id, target_floor_id: fl.id, target_index: idx + 1 }); }));
          const cloneBtn = btn('复制', ev => {
            ev.stopPropagation();
            return editBuilding('copy_room', { floor_id: fl.id, room_id: rawRoom.id, position: 'adjacent' });
          }, 'rh-room-clone');
          cloneBtn.title = '复制此房间';
          editBar.append(cloneBtn);
          if (!rawRoom.locked) {
            const delBtn = btn('×', async ev => {
              ev.stopPropagation();
              const residents = (state.live?.employees || []).filter(e => e.room_id === rawRoom.id);
              if (residents.length) {
                const ok = await uiConfirm(
                  `拆除「${rawRoom.name}」并将 ${residents.map(e => e.name).join('、')} 退回未入驻列表？`,
                  { title: '拆除房间', ok: '拆除', danger: true },
                );
                if (!ok) return;
              }
              await editBuilding('demolish_room', { room_id: rawRoom.id, force_unassign: residents.length > 0 });
              if (state.selected?.type === 'room' && state.selected.id === rawRoom.id) closePanel();
            }, 'rh-room-del');
            delBtn.title = '拆除此房间';
            delBtn.setAttribute('aria-label', '拆除 ' + rawRoom.name);
            editBar.append(delBtn);
          }
          stage.append(editBar);
        }

        const sceneHolder = h('div', '', 'rh-scene-holder');
        sceneHolder.style.cssText = 'position:absolute;inset:0;z-index:2;pointer-events:none;';
        stage.append(sceneHolder);

        const actorsHolder = h('div', '', 'rh-actors-holder');
        actorsHolder.style.cssText = 'position:absolute;inset:0;z-index:4;pointer-events:none;';
        stage.append(actorsHolder);

        card.addEventListener('click', ev => {
          if (ev.target.closest('.rh-actor, .rh-room-edit-bar, .rh-map-person')) return;
          if (ev.target.closest('.rh-furn-wardrobe')) {
            clearTimeout(pendingClick);
            openTeamWardrobe();
            return;
          }
          const desk = ev.target.closest('[data-desk]');
          if (desk && state.editMode) {
            activate(ev, () => {
              selectRoom(rm.id);
              const item = panelEl.querySelector(`[data-item="${CSS.escape(desk.dataset.desk)}"]`);
              item?.scrollIntoView({ block: 'nearest' });
              item?.querySelector('button')?.focus({ preventScroll: true });
            }, () => focusRoom(rm.id, 1.38));
            return;
          }
          if (desk && !state.editMode) {
            const owner = state.live.employees.find(e => e.room_id === rm.id &&
              (e.active_facility === desk.dataset.desk || e.facility_id === desk.dataset.desk));
            if (owner || rm.id === 'director') {
              const id = owner?.id || 'main';
              activate(ev, () => owner ? selectEmp(id) : openPanel(id), () => openPanel(id));
              return;
            }
          }
          activate(ev, () => selectRoom(rawRoom.id), () => focusRoom(rawRoom.id, 1.38));
        });
        const map = h('div', '', 'rh-map');
        map.inert = !state.mapCover || state.editMode || state.scale > .6;
        card.append(head, stage, map);
        roomsWrap.append(card);
        roomCards.set(rawRoom.id, card);
        visibility.observe(card);
        if (state.mapCover && !state.editMode && state.scale < .75) applyRoomZoom(card, Number(root.style.getPropertyValue('--cover')),state.scale <= .6);
      }

      if (state.editMode) {
        roomsWrap.append(btn('＋ 添加房间', ev => { ev.stopPropagation(); openAddRoomDialog(fl.id, 'right'); }, 'rh-add-room-slot right'));
      }
      row.append(tag, roomsWrap);
      buildingEl.append(row);
    }

    buildingEl.append(h('div', '', 'rh-foundation'));
    if (state.editMode) {
      buildingEl.append(btn('＋ 在底部新建楼层', () => editBuilding('add_floor', { position: 'bottom' }), 'rh-add-floor-btn'));
    }
    highlightSelection();
  }

  // 将位移与姿态分开。轮询只改变目的地，过时的动画不能覆盖新任务。
  const departures = new Map();
  const walking = new Set();
  function stopWalk(node) {
    if (!node.walk) return;
    node.walk.anim.cancel();
    node.walk.ghost.remove();
    node.walk = null;
    node.classList.remove('travelling');
    walking.delete(node);
  }
  function stopWalks() {
    for (const node of walking) stopWalk(node);
  }
  function capturePositions(next) {
    departures.clear();
    if (root.classList.contains('economy') || state.editMode || !state.open || (state.mapCover && state.scale < .61) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const changed = next && new Set(next.employees.filter(e=>{
      const prev = onStage(getEmp(e.id)), dest = onStage(e);
      return prev && (dest.room_id !== prev.room_id || dest.slot_x !== prev.slot_x ||
        dest.outfit?.suit !== prev.outfit?.suit);
    }).map(e=>e.id));
    if (changed && !changed.size) return;
    const wr = world.getBoundingClientRect();
    for (const node of buildingEl.querySelectorAll('.rh-actor')) {
      if ((changed && !changed.has(node.dataset.emp)) || node.closest('.offscreen')) continue;
      const r = (node.walk?.ghost || node.querySelector('.rh-actor-art')).getBoundingClientRect();
      departures.set(node.dataset.emp, {moving: !!node.walk, seated: !node.walk && !!node.querySelector('[class*="rh-pose-sit_"]'),
        room: node.closest('.rh-room').dataset.room, look:node.walk ? node.walk.wearing : node.look,
        outfit:node.walk ? node.walk.outfit : node.outfit,
        x:(r.left + r.width/2 - wr.left)/state.scale, y:(r.bottom-wr.top)/state.scale});
    }
  }

  // 优先选择沿途的衣柜，跨层仍经由电梯；这里只移动行走替身，不改变参会和工位信息。
  const liftX=112;
  function changingPoint(old,dest,wr) {
    const distance=(a,b)=>Math.abs(a.y-b.y)>120 ?
      Math.abs(a.x-liftX)+Math.abs(b.x-liftX)+Math.abs(a.y-b.y) : Math.abs(a.x-b.x);
    let best=null, cost=Infinity;
    for (const floor of state.building.floors) for (const room of floor.rooms) {
      for (const item of room.items) {
        if (item.kind!=='wardrobe') continue;
        const stage=roomCards.get(room.id)?.querySelector('.rh-room-stage').getBoundingClientRect();
        if (!stage?.height) continue;
        const point={x:(stage.left-wr.left)/state.scale+(item.slot+item.span/2)*SLOT_W,
          y:(stage.bottom-wr.top)/state.scale-17};
        const score=distance(old,point)+distance(point,dest);
        if (score<cost) {best=point; cost=score;}
      }
    }
    return best;
  }

  function moveActor(node, emp, ap, art, sig) {
    const old = departures.get(emp.id);
    const x = Math.round(emp.slot_x * SLOT_W);
    const before = parseFloat(node.style.left);
    node.style.left = x + 'px';
    // 行走期间只更新终点人物。状态刷新不能中断同一段位移。
    const seated = emp.pose.startsWith('sit_');
    const wasSeated = art.dataset.seated === 'true';
    if (art.dataset.sig !== sig) {
      art.dataset.sig = sig;
      art.dataset.seated = String(seated);
      art.replaceChildren(RehearsalArt.renderCharacterSVG(emp, ap, emp.pose, { flip: emp.flip, designs:state.building.wardrobe?.designs }));
    }
    node.look=ap;
    node.outfit=state.editMode ? null : emp.outfit;
    if (node.walk?.dest === x && node.walk.suit===emp.outfit?.suit && node.walk.ghost.isConnected) return;
    stopWalk(node);
    const changing=old && (old.outfit || node.outfit) && !state.live.paused && !emp.paused &&
      !emp.attention_kind && !emp.needs_attention && !state.editMode && !replay && !sameLook(emp,old.look,ap);
    if (!old || (!changing && !old.moving && old.room === emp.room_id && before === x)) {
      if (Number.isFinite(before) && wasSeated !== seated && !state.editMode && (!state.mapCover || state.scale > .6) &&
          !root.classList.contains('economy') && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
        art.getAnimations().forEach(a => a.cancel());
        art.animate([{translate:seated?'0 -5px':'0 5px'},{translate:'0 0'}],{duration:220,easing:'ease-out'});
      }
      return;
    }
    const wr = world.getBoundingClientRect(), r = art.getBoundingClientRect();
    const dest = { x:(r.left+r.width/2-wr.left)/state.scale, y:(r.bottom-wr.top)/state.scale };
    if (!r.height) return;
    const point=changing && changingPoint(old,dest,wr);
    if (!point && Math.abs(dest.x-old.x)+Math.abs(dest.y-old.y)<3) return;
    const ghost = h('div', '', 'rh-walker');
    world.append(ghost);
    node.classList.add('travelling');
    const trip=node.walk={ghost,dest:x,suit:emp.outfit?.suit,outfit:point?old.outfit:emp.outfit,wearing:point?old.look:ap};
    walking.add(node);
    function arrive() {
      stopWalk(node);
      if (art.querySelector('[class*="rh-pose-sit_"]')) art.animate([{translate:'0 -6px'},{translate:'0 0'}], {duration:220});
    }
    function run(anim,then) {
      trip.anim=anim;
      anim.onfinish=()=>{
        if (node.walk!==trip || trip.anim!==anim) return;
        anim.cancel();
        then();
      };
    }
    function leg(from,to,then) {
      const flip=Math.abs(to.y-from.y)<=120 && from.x>to.x;
      ghost.replaceChildren(RehearsalArt.renderCharacterSVG(emp,trip.wearing,'walk',{flip,designs:state.building.wardrobe?.designs}));
      run(walkMotion(ghost,from,to),then);
    }
    if (!point) return leg(old,dest,arrive);
    ghost.dataset.dressing='approach';
    leg(old,point,()=>{
      ghost.dataset.dressing='change';
      ghost.replaceChildren(RehearsalArt.renderCharacterSVG(emp,trip.wearing,'back',{designs:state.building.wardrobe?.designs}));
      const transform=`translate(${point.x-26}px,${point.y-82}px)`;
      run(ghost.animate([{transform,opacity:1},{transform,opacity:1,offset:.45},{transform,opacity:0}],
        {duration:540,fill:'both'}),()=>{
        ghost.dataset.dressing='return';
        trip.wearing=ap;
        trip.outfit=emp.outfit;
        leg(point,dest,arrive);
      });
    });
  }

  function walkMotion(ghost,old,dest) {
    const cross = Math.abs(dest.y-old.y) > 120;
    // 各段按楼内距离计时，电梯淡隐与转身跟随同一时间线。
    const walkMs = distance => Math.abs(distance) * 1000 / 200;
    const enter = walkMs(old.x - liftX);
    const ride = Math.abs(dest.y - old.y) * 1000 / 360;
    const duration = cross ? enter + ride + walkMs(dest.x - liftX)
                           : Math.max(1,walkMs(Math.hypot(dest.x-old.x, dest.y-old.y)));
    const at = (x, y, ms, face = 1, opacity = 1) => ({
      transform:`translate(${x-26}px,${y-82}px) scaleX(${face})`, offset:ms/duration, opacity
    });
    const lift = (t, face, opacity) =>
      at(liftX, old.y + (dest.y-old.y)*t, enter + ride*t, face, opacity);
    const path = cross ? [
      at(old.x,old.y,0,-1), lift(0,-1,1), lift(.2,-1,0), lift(.8,1,0),
      lift(1,1,1), at(dest.x,dest.y,duration)
    ] : [at(old.x,old.y,0), at(dest.x,dest.y,duration)];
    if (old.seated) ghost.firstChild.animate([{translate:'0 6px'}, {translate:'0 0'}], {duration:180});
    return ghost.animate(path, {duration, easing:'linear', fill:'both'});
  }

  function renderLiveLayer() {
    if (!buildingEl || !state.building || !state.live) return;
    const summaries = state.live.room_summaries || {};
    const empsByRoom = new Map(), actorsByRoom = new Map();
    for (const emp of state.live.employees || []) {
      if (!emp.room_id) continue;
      if (!empsByRoom.has(emp.room_id)) empsByRoom.set(emp.room_id, []);
      empsByRoom.get(emp.room_id).push(emp);
      const actor = onStage(emp);
      if (!actorsByRoom.has(actor.room_id)) actorsByRoom.set(actor.room_id, []);
      actorsByRoom.get(actor.room_id).push(actor);
    }
    for (const fl of state.building.floors) {
      for (const rawRoom of fl.rooms) {
        const card = roomCards.get(rawRoom.id);
        if (!card) continue;
        const previewing = state.preview && state.preview.room_id === rawRoom.id;
        const rm = previewing && !state.preview.original ? state.preview.room : rawRoom;
        const sum = summaries[rawRoom.id] || { count: 0, working: 0, attention: 0, errors: 0, tokens: 0, lit: false, alert: false };
        const residents = empsByRoom.get(rawRoom.id) || [];
        const actors = actorsByRoom.get(rawRoom.id) || [];
        card.meetingLabel = meetingLabel((state.live.collaboration?.meetings || []).filter(m=>meetingRoom(m) === rm.id));
        card.issue = roomWarning(residents);
        card.mapArgs = [rm, residents, sum];
        // 只比较可见字段，任务日志、历史用量和诊断变化不触发整屋重绘。
        const sig = JSON.stringify([state.viewMode, sum.count, sum.working, sum.errors, sum.attention, sum.alert, sum.lit,
          card.issue,
          card.meetingLabel,
          residents.filter(e=>e.visit || outing(e)).map(e=>[e.id,e.name,presence(e),e.task_title,e.attention_kind,e.busy,e.stall_reason,
            e.busy && e.elapsed_sec]),
          actors.map(e=>[e.id,e.name,e.pose,e.flip,e.color,e.is_main,e.slot_x,e.active_facility,e.activity,e.outfit?.suit,
            !!e.visit,e.work_state,presence(e),e.operation,e.task_title,e.attention_kind,e.attention_label,e.needs_attention,
            e.busy,e.stall_reason,e.waiting_on?.length,(e.busy || e.attention_label) && e.elapsed_sec])]);
        if (card.renderKey === sig) continue;
        card.renderKey = sig;
        card.classList.toggle('lit', !!sum.lit);
        card.classList.toggle('alert', !!sum.alert);
        card.classList.toggle('has-attn', sum.attention > 0);
        if (card.issue) card.dataset.warning = card.issue.level;
        else delete card.dataset.warning;
        card.classList.toggle('rh-room-idle', !card.issue && !sum.working && !sum.errors && !sum.attention);

        const statsEl = card.querySelector('.rh-room-stats');
        const visiting = actors.some(e=>e.visit || outing(e)) || residents.some(e=>e.visit || outing(e));
        const statsKey = JSON.stringify([!!previewing, visiting, state.viewMode, sum.count, sum.working, sum.errors,
          sum.attention, card.issue]);
        if (statsEl && card.statsKey !== statsKey) {
          card.statsKey = statsKey;
          statsEl.replaceChildren();
          if (previewing) statsEl.append(h('span', '预览中', 'rh-pill preview'));
          if (card.issue) {
            const badge = h('span',card.issue.label,'rh-pill rh-warning');
            badge.title = card.issue.title;
            statsEl.append(badge);
          } else {
            statsEl.append(h('span', (visiting ? '常驻 ' : '') + sum.count + ' 人', 'rh-pill'));
            if (sum.working) statsEl.append(h('span', '执行 ' + sum.working, 'rh-pill work'));
            if (sum.errors) statsEl.append(h('span', '异常 ' + sum.errors, 'rh-pill err'));
            else if (sum.attention) statsEl.append(h('span', '待处理 ' + sum.attention, 'rh-pill attn'));
          }
        }

        card.classList.toggle('blocked', residents.some(e => e.waiting_on?.length || e.stall_reason));
        if (state.mapCover && !state.editMode && state.scale < .75) renderMap(card, ...card.mapArgs);
        card.title = residents.map(e => [e.name, e.task_title || e.attention_label || e.work_label].join(' · ')).join('\n');
        const activeFacs = new Set(actors.filter(e => e.busy && e.active_facility).map(e => e.active_facility));
        const sceneHolder = card.querySelector('.rh-scene-holder');
        const sceneSig = JSON.stringify([rm.items, rm.style?.lighting, [...activeFacs].sort()]);
        if (sceneHolder && sceneHolder.dataset.sig !== sceneSig) {
          sceneHolder.dataset.sig = sceneSig;
          sceneHolder.replaceChildren(RehearsalArt.renderRoomSceneSVG(rm, SLOT_W, ROOM_STAGE_H, activeFacs));
        }

        const actorsHolder = card.querySelector('.rh-actors-holder');
        if (!actorsHolder) continue;
        const crowded = new Set();
        const ordered = [...actors].sort((a, b) => a.slot_x - b.slot_x);
        for (let i = 1; i < ordered.length; i++) {
          if ((ordered[i].slot_x - ordered[i - 1].slot_x) * SLOT_W < 110) {
            crowded.add(ordered[i].id);
            crowded.add(ordered[i - 1].id);
          }
        }
        const aliveIds = new Set(actors.map(e => e.id));
        for (const existing of [...actorsHolder.querySelectorAll('.rh-actor')]) {
          if (!aliveIds.has(existing.dataset.emp)) {
            stopWalk(existing);
            existing.remove();
          }
        }
        for (const emp of actors) {
          let node = actorsHolder.querySelector(`.rh-actor[data-emp="${CSS.escape(emp.id)}"]`);
          const ap = stageLook(emp);
          const charSig = JSON.stringify([emp.pose, emp.flip, ap || null, emp.color, emp.is_main]);
          if (!node) {
            node = h('div', '', 'rh-actor');
            node.dataset.emp = emp.id;
            // 让同一房间的员工错开眨眼、呼吸和休息动作。
            let phase = 0;
            for (const c of emp.id) phase = (phase * 31 + c.codePointAt(0)) % 991;
            node.style.setProperty('--rh-phase', -(phase * 677 % 991) * 7 + 'ms');
            node.style.pointerEvents = 'auto';
            node.addEventListener('click', ev => { ev.stopPropagation(); activate(ev, () => selectEmp(emp.id), () => {
              if (state.editMode) selectEmp(emp.id);
              else openPanel(emp.id);
            }); });
            node.append(h('div', '', 'rh-actor-art'), h('span', emp.name, 'rh-actor-name'), h('span', '', 'rh-actor-meta'));
            actorsHolder.append(node);
          }

          const space = Math.round(Math.min(emp.slot_x, rm.slots - emp.slot_x) * SLOT_W * 2 - 6) + 'px';
          if (node.style.getPropertyValue('--label-space') !== space) node.style.setProperty('--label-space', space);
          node.classList.toggle('crowded', crowded.has(emp.id));
          node.classList.toggle('visiting', !!emp.visit && !state.editMode);
          if (node.dataset.activity !== (emp.activity || emp.work_state)) node.dataset.activity = emp.activity || emp.work_state;
          node.classList.toggle('stalled', !!emp.stall_reason);
          const title = [emp.name, presence(emp), emp.operation, emp.stall_reason].filter(Boolean).join(' · ');
          if (node.title !== title) node.title = title;
          node.classList.toggle('attn', emp.attention_kind === 'approval' || emp.attention_kind === 'reply');
          node.classList.toggle('err', emp.attention_kind === 'error');
          node.classList.toggle('selected', state.selected?.type === 'emp' && state.selected.id === emp.id);
          const artHolder = node.querySelector('.rh-actor-art');
          moveActor(node, emp, ap, artHolder, charSig);
          const nameEl = node.querySelector('.rh-actor-name');
          if (nameEl.textContent !== emp.name) nameEl.textContent = emp.name;
          const metaEl = node.querySelector('.rh-actor-meta');
          let metaText = '';
          if (emp.attention_label) {
            metaText = emp.attention_label + (emp.elapsed_sec ? ' ' + fmtElapsed(emp.elapsed_sec) : '');
          } else if (emp.visit && !state.editMode) {
            metaText = '参会中';
          } else if (emp.busy) {
            metaText = (emp.operation || emp.task_title || emp.work_label).slice(0, 10) + ' ' + fmtElapsed(emp.elapsed_sec);
          } else {
            metaText = presence(emp);
          }
          if (metaEl.textContent !== metaText) metaEl.textContent = metaText;
          metaEl.className = 'rh-actor-meta' + (emp.attention_kind === 'error' ? ' err' : emp.needs_attention ? ' attn' : '');
        }
      }
    }

    departures.clear();
    renderCausalLinks();
  }

  function renderCausalLinks() {
    if (!linksSvg || !world || !state.live) return;
    linksSvg.replaceChildren();
    if (state.viewMode !== 'work' || state.editMode || !state.live.employees.some(e => e.waiting_on?.length)) return;
    const wr = world.getBoundingClientRect();
    linksSvg.setAttribute('width', String(world.offsetWidth));
    linksSvg.setAttribute('height', String(world.offsetHeight));
    const ns = 'http://www.w3.org/2000/svg';
    const arrow = document.createElementNS(ns, 'marker');
    arrow.id = 'rh-arrow';
    arrow.setAttribute('markerWidth', '8');
    arrow.setAttribute('markerHeight', '8');
    arrow.setAttribute('refX', '7');
    arrow.setAttribute('refY', '4');
    arrow.setAttribute('orient', 'auto');
    const tip = document.createElementNS(ns, 'path');
    tip.setAttribute('d', 'M0,0 L8,4 L0,8 Z');
    tip.setAttribute('fill', '#ffc779');
    arrow.append(tip);
    linksSvg.append(arrow);
    const centerOf = empId => {
      if (root.classList.contains('map-active')) {
        const target = endpoint(empId);
        if (!target) return null;
        const rect = target.getBoundingClientRect();
        return [(rect.left + rect.width/2 - wr.left)/state.scale, (rect.top + rect.height/2 - wr.top)/state.scale];
      }
      const el = buildingEl.querySelector(`.rh-actor[data-emp="${CSS.escape(empId)}"]`);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return [(r.left + r.width / 2 - wr.left) / state.scale, (r.top + r.height * 0.45 - wr.top) / state.scale];
    };
    for (const emp of state.live.employees || []) {
      if (!emp.waiting_on?.length) continue;
      const from = centerOf(emp.id);
      if (!from) continue;
      for (const targetId of emp.waiting_on) {
        const to = centerOf(targetId);
        if (!to) continue;
        const targetEmp = getEmp(targetId);
        const color = targetEmp?.attention_kind === 'error' ? '#ff645a' : '#f0b64a';
        if (from[0] === to[0] && from[1] === to[1]) continue;
        const mx = (from[0] + to[0]) / 2;
        const my = Math.min(from[1], to[1]) - 42;
        const path = document.createElementNS(ns, 'path');
        path.setAttribute('d', `M ${from[0]} ${from[1]} Q ${mx} ${my} ${to[0]} ${to[1]}`);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', color);
        path.setAttribute('stroke-width', '2.2');
        path.setAttribute('stroke-dasharray', '5 4');
        path.setAttribute('marker-end', 'url(#rh-arrow)');
        linksSvg.appendChild(path);
      }
    }
  }

  function renderDrawer() {
    if (!drawerEl || !state.live) return;
    const sig = JSON.stringify([state.canvas, state.editMode, state.building.edit_revision,
      state.live.unassigned_ids.map(id => [id, getEmp(id)?.name, getEmp(id)?.work_label, getEmp(id)?.attention_label])]);
    if (drawerEl.dataset.sig === sig) return;
    drawerEl.dataset.sig = sig;
    const scroll = drawerEl.lastElementChild?.scrollTop || 0;
    drawerEl.replaceChildren();
    const head = h('div', '', 'rh-panel-head');
    const unIds = state.live.unassigned_ids || [];
    head.append(h('h3', `未入驻员工 (${unIds.length})`), btn('×', () => {
      state.drawerOpen = false;
      drawerEl.hidden = true;
      renderToolbarCounts();
    }, 'rh-panel-close'));
    const list = h('div', '', 'rh-drawer-list');
    if (!unIds.length) {
      list.append(h('div', '所有员工均已入驻房间', 'rh-muted'));
    } else {
      const rooms = state.building.floors.flatMap(f => f.rooms.map(r => [r.id, `${f.label} · ${r.name}`]));
      for (const eid of unIds) {
        const emp = getEmp(eid);
        if (!emp) continue;
        const row = h('div', '', 'rh-list-item');
        row.dataset.emp = eid;
        const info = h('div', '');
        info.style.minWidth = '0';
        info.append(h('div', emp.name), h('small', presence(emp), 'rh-muted'));
        const sel = h('select', '', 'rh-select');
        sel.style.width = '112px';
        sel.add(new Option('入驻到…', ''));
        for (const [rid, rlabel] of rooms) sel.add(new Option(rlabel, rid));
        sel.addEventListener('change', () => {
          if (!sel.value) return;
          editBuilding('assign_employee', { employee_id: eid, room_id: sel.value }).catch(err => notify(err.message));
        });
        row.addEventListener('click', ev => { if (ev.target.tagName !== 'SELECT') selectEmp(eid); });
        row.append(info);
        if (state.editMode) row.append(sel);
        list.append(row);
      }
    }
    drawerEl.append(head, list);
    list.scrollTop = scroll;
  }

  function renderPanel(force = false) {
    if (!panelEl || !state.selected || !state.building || !state.live) return;
    const { type, id } = state.selected;
    const old = panelEl.querySelector('.rh-panel-body');
    const scroll = old?.scrollTop || 0;
    const opened = [...panelEl.querySelectorAll('details')].map(d => d.open);
    const input = old?.querySelector('.rh-dispatch');
    const caret = input && input === document.activeElement && [input.selectionStart, input.selectionEnd];
    panelEl.classList.toggle('overview', type === 'room' && !state.editMode);
    if (type === 'emp') renderEmpPanel(id, force);
    else renderRoomPanel(id, force);
    const body = panelEl.querySelector('.rh-panel-body');
    if (force || !body || old === body) return;
    body.querySelectorAll('details').forEach((d, i) => { d.open = opened[i] ?? d.open; });
    if (caret) {
      const next = body.querySelector('.rh-dispatch');
      next?.focus({ preventScroll: true });
      next?.setSelectionRange(...caret);
    }
    body.scrollTop = scroll;
  }

  function locateEmployee(id) {
    const emp = getEmp(id);
    if (!emp) return;
    selectEmp(id);
    if (emp.room_id) focusRoom(emp.room_id, 1.15, emp);
  }

  async function officeInstruction(emp) {
    const cur = canvasId, session = epoch;
    const { state: job, nodes = [] } = await api('task_detail', { id: emp.task_id });
    if (cur !== canvasId || session !== epoch || !state.open) return;
    if (job.finished || job.approval || job.rev !== emp.task_rev) {
      notify('任务已变化，请核对当前状态');
      return refresh(false, true);
    }
    const reply = !!job.question || TaskCenter.retryable(job);
    const matches = nodes.filter(n => n.target === emp.id && canInterject(n) && (!emp.node_id || n.id === emp.node_id));
    if (reply ? (job.active || job.target) !== emp.id : matches.length !== 1) return taskDetail(job.id);
    const action = instructionButton(job, emp.id, reply ? undefined : matches[0]);
    if (!action) return taskDetail(job.id);
    return action.onclick();
  }

  function appendProgress(body, emp) {
    if (!emp.task_id) return;
    const deps = emp.waiting_targets || [];
    if (deps.length) {
      const box = h('div', '', 'rh-card rh-dependencies');
      const title = h('div', '', 'rh-card-row');
      title.append(h('strong', '子任务 · ' + deps.filter(d => d.settled).length + '/' + deps.length),
        h('span', emp.wait_seconds == null ? '' : '已等待 ' + fmtElapsed(emp.wait_seconds), 'rh-wait-time'));
      box.append(title);
      for (const dep of deps) {
        const row = btn('', () => dep.node ? taskDetail(emp.task_id,false,dep.node) : locateEmployee(dep.room_id), 'rh-dependency');
        row.append(h('span', getEmp(dep.room_id)?.name || dep.room_id), h('b', dep.state || '待核对'));
        row.classList.toggle('settled', !!dep.settled);
        row.title = dep.op || dep.state;
        box.append(row);
      }
      body.append(box);
    }
    const recent = emp.recent_ops || [];
    if (recent.length || emp.recoveries || emp.stall_reason) {
      const details = h('details', '', 'rh-sec');
      details.append(h('summary', '最近操作'));
      const list = h('div', '', 'rh-sec-body');
      if (emp.recoveries) list.append(h('span', '任务已自动恢复 ' + emp.recoveries + ' 次', 'rh-muted'));
      for (const op of [...recent].reverse()) list.append(h('div', op, 'rh-operation'));
      details.append(list);
      body.append(details);
    }
  }

  async function showResults(room) {
    const body = dialog((room.id === 'director' ? '全部' : room.name) + '成果');
    const session = epoch, cur = canvasId;
    async function page(offset) {
      const data = await api('office_artifacts', { room_id: room.id, offset, canvas: cur });
      if (!currentPage(body) || session !== epoch || cur !== canvasId) return;
      body.replaceChildren();
      if (!data.rows.length) body.append(h('p', '暂无成果'));
      for (const item of data.rows) {
        const row = btn('', () => taskDetail(item.task), 'rh-result');
        row.append(h('strong', item.name + ' · v' + item.version),
          h('span', (getEmp(item.room)?.name || item.room) + ' · ' + item.status));
        body.append(row);
      }
      if (offset) body.append(btn('上一页', () => page(offset - 20)));
      if (data.more) body.append(btn('下一页', () => page(offset + 20)));
    }
    await page(0);
  }

  function roomActions(body, room, residents) {
    const all = room.id === 'director';
    const members = all ? state.live.employees : residents;
    const ids = members.filter(e => !e.is_main).map(e => e.id);
    const actions = h('div', '', 'rh-btn-row rh-office-actions');
    if (all) {
      const issues = state.live.attention_items || [];
      const card = h('div', '', 'rh-card');
      card.append(h('strong', '全员 ' + members.length + ' · 工作中 ' + members.filter(e => e.busy).length +
        ' · 待处理 ' + issues.length + (state.live.paused ? ' · 已暂停' : '')));
      for (const item of issues) {
        card.append(btn((getEmp(item.employee_id)?.name || item.employee_id) + ' · ' + item.label +
          ' · ' + item.title, () => taskDetail(item.task_id), 'rh-btn warn sm'));
      }
      body.append(card);
      actions.append(btn('主对话', () => openPanel('main'), 'rh-btn sm'));
    }
    if (ids.length) actions.append(btn(all ? '批量派发' : '部门群发', () => officeCompose(ids), 'rh-btn primary sm'));
    actions.append(btn(all ? '全部成果' : '部门成果', () => showResults(room), 'rh-btn sm'));
    body.append(actions);
    if (!all) {
      const managers = new Set(members.flatMap(e => [...(e.supervisors || []), ...(e.is_supervisor && !e.is_main ? [e.id] : [])]));
      for (const id of managers) {
        const manager = getEmp(id);
        if (manager) actions.append(btn('主管 · ' + manager.name, () => locateEmployee(id), 'rh-btn sm'));
      }
    }
    const tasks = new Map();
    for (const emp of members) {
      for (const task of emp.active_tasks || []) {
        if (!tasks.has(task.id)) tasks.set(task.id, { task, names: [] });
        tasks.get(task.id).names.push(emp.name);
      }
    }
    const section = h('details', '', 'rh-sec');
    section.append(h('summary', (all ? '全部活跃任务' : '部门任务') + ' · ' + tasks.size));
    const list = h('div', '', 'rh-sec-body');
    if (!tasks.size) list.append(h('span', '暂无活跃任务', 'rh-muted'));
    for (const {task, names} of tasks.values()) {
      const b = btn(task.title + ' · ' + task.status, () => taskDetail(task.id), 'rh-btn sm');
      b.title = names.join('、');
      list.append(b);
    }
    section.append(list);
    body.append(section);
  }

  function openTeamWardrobe() {
    if (!state.open || replay || editingBusy || document.querySelector('dialog[open]')) return;
    if (state.preview) return notify('请先应用或取消装修预览');
    const session=epoch, canvas=canvasId;
    const modal=h('dialog','','rh-closet wc-team');
    modal.setAttribute('aria-label','公共衣柜');
    const heading=h('header'), body=h('div','','wc-items'), footer=h('footer');
    const pages=h('div','','wc-pages'), toolbar=h('div','','wc-extra'), grid=h('div','','wc-grid');
    const scope=h('select'), theme=h('select'), message=h('small');
    scope.setAttribute('aria-label','换装范围');
    theme.setAttribute('aria-label','搭配方案');
    message.setAttribute('role','status');
    let mode='people', variant=0, seq=0, preview=null, saving=false;
    let revision, boardRevision, people;
    const excluded=new Set();
    const modes={people:'员工',uniform:'部门制服',coordinate:'同风格搭配',smart:'智能搭配'};
    const close=()=>{if (!saving) modal.close();};
    const valid=()=>session===epoch && canvas===canvasId && state.open && !state.preview &&
      revision===state.building.edit_revision && boardRevision===state.live.board_revision;
    const refreshRoster=()=>{
      revision=state.building.edit_revision;
      boardRevision=state.live.board_revision;
      people=state.live.employees;
      const previous=scope.options.length ? scope.value : '*';
      scope.replaceChildren(new Option('全体员工 · '+people.length,'*'));
      const counts=new Map();
      for (const emp of people) counts.set(emp.room_id,(counts.get(emp.room_id)||0)+1);
      for (const floor of state.building.floors) for (const room of floor.rooms) {
        if (counts.has(room.id)) scope.add(new Option(room.name+' · '+counts.get(room.id),room.id));
      }
      if (counts.has('')) scope.add(new Option('未入驻 · '+counts.get(''),''));
      if ([...scope.options].some(o=>o.value===previous)) scope.value=previous;
    };
    const chooseAll=btn('全选',()=>{
      const ids=Object.keys(preview.outfits);
      if (ids.some(id=>excluded.has(id))) excluded.clear();
      else for (const id of ids) excluded.add(id);
      draw();
    });
    const another=btn('换一组',()=>{variant=(variant+1)%10000; plan();});
    const apply=btn('加入草稿',async()=>{
      if (!preview || saving) return;
      const outfits=Object.fromEntries(Object.entries(preview.outfits).filter(([id])=>!excluded.has(id)));
      if (!Object.keys(outfits).length) return;
      saving=heading.inert=body.inert=footer.inert=true;
      try {
        if (!valid()) throw Error('办公室或员工已变化，请重新打开衣柜');
        if (!state.editMode) setEditing(true);
        await editBuilding('set_outfits',{...preview.params,outfits});
        modal.close();
        notify(Object.keys(outfits).length+' 人的装扮已加入草稿，点击「完成编辑」保存');
      } catch (err) { message.textContent=err.message; }
      finally { saving=heading.inert=body.inert=footer.inert=false; }
    },'wc-apply');
    function updateCount() {
      const total=Object.keys(preview.outfits).length;
      const count=Object.keys(preview.outfits).filter(id=>!excluded.has(id)).length;
      apply.disabled=!count;
      chooseAll.disabled=!total;
      chooseAll.textContent=count===total && total?'全不选':'全选';
      message.textContent=total?'已选 '+count+' / '+total+' 人':'没有可搭配的单品';
    }
    function individual(emp) {
      if (!valid()) return void (message.textContent='办公室或员工已变化，请重新打开衣柜');
      const fitting=openWardrobe(emp,state.building.appearances[emp.id]);
      fitting.addEventListener('close',()=>{
        if (session!==epoch || !state.open || canvas!==canvasId) return close();
        refreshRoster();
        plan();
      },{once:true});
    }
    function draw() {
      const scroll=grid.scrollTop;
      grid.replaceChildren();
      for (const emp of people) {
        if (scope.value!=='*' && scope.value!==emp.room_id) continue;
        const patch=preview?.outfits[emp.id];
        const current=stageLook(emp);
        const card=btn('',()=>{
          if (mode==='people') return individual(emp);
          if (excluded.has(emp.id)) excluded.delete(emp.id); else excluded.add(emp.id);
          paintCard();
          updateCount();
        },'wc-member');
        card.setAttribute('aria-label',emp.name);
        card.dataset.member=emp.id;
        const portrait=h('div','','wc-portrait');
        const name=h('span',emp.name);
        const dept=h('small',getRoom(emp.room_id)?.room.name || '未入驻');
        card.append(portrait,name,dept);
        function paintCard() {
          const selected=!!patch && !excluded.has(emp.id);
          if (mode!=='people') {
            card.disabled=!patch;
            card.setAttribute('aria-pressed',String(selected));
          }
          const look=selected?{...state.building.appearances[emp.id],...patch}:current;
          const svg=RehearsalArt.renderCharacterSVG(emp,look,'stand_idle',{designs:state.building.wardrobe.designs});
          svg.setAttribute('viewBox','-25 -64 50 72');
          portrait.replaceChildren(svg);
        }
        paintCard();
        grid.append(card);
      }
      grid.scrollTop=scroll;
      if (preview) updateCount();
    }
    async function plan() {
      const id=++seq;
      preview=null;
      apply.disabled=chooseAll.disabled=true;
      message.textContent='';
      if (!valid()) {
        grid.replaceChildren();
        message.textContent='办公室或员工已变化，请重新打开衣柜';
        return;
      }
      if (mode==='people') return draw();
      const params={mode,scope:scope.value,theme:theme.value,variant,board_revision:boardRevision};
      grid.replaceChildren();
      try {
        const outfits=await api('office_outfits',{canvas,draft_id:draftId,edit_revision:revision,...params});
        if (!modal.open || id!==seq) return;
        if (!valid()) throw Error('办公室或员工已变化，请重新打开衣柜');
        preview={params,outfits};
        draw();
      } catch (err) {if (id===seq) message.textContent=err.message;}
    }
    function setMode(next) {
      mode=next;
      variant=0;
      for (const b of pages.children) b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
      const roster=mode==='people';
      if (roster) excluded.clear();
      toolbar.hidden=roster;
      chooseAll.hidden=apply.hidden=roster;
      another.hidden=roster || mode==='uniform';
      theme.hidden=roster || mode==='smart';
      theme.replaceChildren();
      if (mode==='uniform') state.building.wardrobe.suits.forEach((s,i)=>theme.add(new Option('套装 · '+s.name,'suit:'+i)));
      for (const [key,label] of Object.entries({business:'都市通勤',creative:'文艺复古',casual:'轻松休闲'})) {
        theme.add(new Option(label,key));
      }
      plan();
    }
    for (const [key,label] of Object.entries(modes)) {
      const b=btn(label,()=>setMode(key));
      b.dataset.mode=key;
      pages.append(b);
    }
    scope.onchange=()=>{excluded.clear();variant=0;plan();};
    theme.onchange=()=>{variant=0;plan();};
    heading.append(h('strong','公共衣柜'),scope);
    toolbar.append(theme,another,chooseAll);
    body.append(pages,toolbar,grid);
    footer.append(message,btn('取消',close),apply);
    modal.append(heading,body,footer);
    modal.oncancel=e=>{if(saving)e.preventDefault();};
    modal.onclose=()=>modal.remove();
    document.body.append(modal);
    modal.showModal();
    refreshRoster();
    setMode('people');
  }

  function openWardrobe(emp, ap) {
    const art = RehearsalArt;
    const initial = art.resolveAppearance(emp, ap);
    const options = { ...art.DEFAULT_OPTIONS, ...state.appearanceOptions };
    const slots = {
      top_style: ['上装', 'top_color', {shirt:'衬衫',hoodie:'卫衣',sweater:'条纹毛衣',vest:'马甲',blazer:'西装上衣'}],
      outer_style: ['外套', 'outer_color', {none:'无外套',jacket:'短夹克',trench:'束腰风衣',cardigan:'针织开衫'}],
      bottom_style: ['下装','bottom_color',{straight:'直筒裤',wide:'阔腿裤',pleated:'百褶裙'}],
      shoe_style: ['鞋履','shoe_color',{loafers:'便鞋',sneakers:'运动鞋',boots:'短靴'}],
      accessory: ['眼镜','accessory_color',{none:'不佩戴',round_glasses:'圆框眼镜',square_glasses:'方框眼镜'}],
      headwear: ['头饰','headwear_color',{none:'不佩戴',headphones:'耳机',star_clip:'四芒星发卡'}],
      neckwear: ['胸饰','neckwear_color',{none:'不佩戴',badge:'工牌',tie:'领带',bow:'领结'}],
      hair_style: ['发型','hair_color',{short:'短发',bob:'波波头',long:'长发',ponytail:'高马尾',curly:'微卷'}],
      eye_style: ['眼神',null,{bright:'清亮',focused:'专注',gentle:'温和'}],
      build: ['身形','skin_tone',{regular:'标准',slim:'修长',broad:'宽肩'}],
    };
    const poses = [['正面','stand_idle'],['右侧','walk'],['背面','back'],['左侧','walk'],['坐姿','sit_type']];
    const modal = h('dialog','','rh-closet');
    modal.setAttribute('aria-label','员工衣柜');
    const heading = h('header');
    const main = h('div','','wc-main'), left = h('div','','wc-stage'), right = h('div','','wc-items');
    const model = h('div','','wc-model'), views = h('div','','wc-views');
    const tabs = h('nav'), grid = h('div','','wc-grid'), dye = h('div','','wc-dye');
    const message = h('small'), footer = h('footer');
    message.setAttribute('role','status');
    let look = initial, slot = 'top_style', view = 0, saving = false;
    const wardrobe = state.building.wardrobe || {};
    const suits = [...(wardrobe.suits || [])];
    const designs = {...wardrobe.designs};
    const added = new Set(), removed = new Set();
    const designSlot = key => designs[key]?.slot || 'top_style';
    function listDesign(key) {
      slots[designSlot(key)][2][key] = designs[key].name;
    }
    Object.keys(designs).forEach(listDesign);
    function keepDesign(key) {
      if (!designs[key] || slots[designSlot(key)][2][key]) return;
      added.add(key);
      listDesign(key);
      paint();
      message.textContent='已收入「'+designs[key].name+'」，完成编辑后同画布共享';
    }
    // 未收纳的试穿稿仅在实际穿着或套装引用时入库；撤销、重试不消耗名额。
    function newDesigns(current=look) {
      const keys = new Set(added);
      for (const outfit of [current,...suits.map(row=>row.clothes)]) {
        for (const part of clothing) {
          const key = outfit?.[part];
          if (designs[key] && !wardrobe.designs?.[key]) keys.add(key);
        }
      }
      return Object.fromEntries([...keys].map(key=>[key,designs[key]]));
    }
    const personal = wardrobe.people?.[emp.id];
    const hidden = new Set(personal?.hidden), stars = new Set(personal?.stars);
    const scenes = {daily:'日常',work:'工作',meeting:'会议',night:'夜间'};
    let rotation=structuredClone(personal?.rotation || {}), paused=!!personal?.rotation_paused;
    let scene='', sample=null;
    const configured=()=>Object.keys(rotation).length>0;
    function rememberRotation(restore) {
      const old=structuredClone(rotation), wasPaused=paused;
      history.push(()=>{restore?.(); rotation=old; paused=wasPaused; sample=null;});
    }
    function forgetSuit(name) {
      for (const key of Object.keys(rotation)) {
        rotation[key]=rotation[key].filter(n=>n!==name);
        if (!rotation[key].length) delete rotation[key];
      }
      if (!configured()) paused=false;
    }
    function editRotation() {
      const nav=h('div','','wc-pages wc-scenes');
      for (const [key,label] of Object.entries(scenes)) {
        const count=rotation[key]?.length;
        const tab=btn(label+(count?' · '+count:''),()=>{scene=key; sample=null; message.textContent=''; paint();});
        tab.setAttribute('aria-label',label+'换装');
        tab.setAttribute('aria-pressed',String(scene===key));
        nav.append(tab);
      }
      extra.append(btn('返回套装',()=>go('公共套装')));
      if (configured()) {
        extra.append(btn(paused?'恢复自动换装':'暂停自动换装',()=>{
          rememberRotation(); paused=!paused; sample=null; message.textContent=''; paint();
        }),btn('清空授权',()=>{rememberRotation(); rotation={}; paused=false; sample=null; message.textContent=''; paint();}));
      }
      extra.append(nav);
      suits.forEach(row=>{
        const selected=rotation[scene]?.includes(row.name) || false;
        const archived=Object.entries(row.clothes).some(([k,v])=>hidden.has(k+':'+v));
        const card=btn('',()=>{
          if (archived && !selected) {message.textContent='请先恢复套装中的归档单品'; return;}
          rememberRotation();
          if (selected) {
            rotation[scene]=rotation[scene].filter(n=>n!==row.name);
            if (!rotation[scene].length) delete rotation[scene];
            if (!configured()) paused=false;
            sample=null;
          } else {
            (rotation[scene]??=[]).push(row.name);
            sample=row;
          }
          message.textContent=''; paint();
        });
        card.setAttribute('aria-label',row.name);
        card.setAttribute('aria-pressed',String(selected));
        card.append(figure({...(look || art.resolveAppearance(emp)),...row.clothes},0),h('span',row.name));
        if (archived) card.append(h('small','含归档款','wc-archived'));
        grid.append(card);
      });
      const count=rotation[scene]?.length || 0;
      const label=scene==='night'?'夜间 20:00–06:00':scenes[scene];
      message.textContent=label+' · 已选 '+count+' 套'+(paused?' · 已暂停':count>1?' · 按天轮换':'');
    }
    const clothing = ['top_style','outer_style','bottom_style','shoe_style','accessory','headwear','neckwear'];
    const fields = clothing.concat(clothing.map(key=>slots[key][1]).filter(Boolean));
    const clothes = data => Object.fromEntries(fields.map(key=>[key,data[key]]));
    const revision = state.building.edit_revision;
    const pages = h('div','','wc-pages'), extra = h('div','','wc-extra');
    let page = '单品', requestId = 0;
    function go(name) {
      scene=''; sample=null;
      page = name;
      message.textContent = '';
      paint();
    }
    for (const name of ['单品','收藏','归档','公共套装','AI 设计']) {
      pages.append(btn(name,()=>go(name)));
    }
    const suitName = h('input');
    suitName.placeholder = '给当前搭配取名';
    suitName.maxLength = 32;
    const saveSuit = btn('存为套装',()=>{
      const name = suitName.value.trim();
      if (!name) return void (message.textContent='请填写套装名称');
      if (suits.some(row=>row.name===name)) return void (message.textContent='已有同名套装，请换一个名称');
      if (suits.length>=48) return void (message.textContent='公共套装已满，请先移除一套');
      suits.unshift({name,clothes:clothes(look || art.resolveAppearance(emp))});
      history.push(()=>{suits.shift(); sample=null;});
      suitName.value='';
      paint();
      message.textContent='已添加，加入草稿并完成编辑后由同画布员工共享';
    });
    const brief = h('textarea'), profile = h('select');
    const mode=h('select'), parts=h('div','','wc-design-parts');
    mode.setAttribute('aria-label','设计范围');
    parts.setAttribute('aria-label','原创部位');
    const referenceInput=h('input'), referenceBar=h('div','','wc-reference');
    const referenceList=h('div','','wc-reference-list');
    referenceInput.type='file';
    referenceInput.accept='image/png,image/jpeg,image/webp';
    referenceInput.multiple=true;
    referenceInput.hidden=true;
    const examples = {
      top_style: ['暮蓝飞鸟','深蓝收腰短衫，金色飞鸟纹样，背面用几何色块呼应'],
      outer_style: ['银扣夜航','深灰色的都市风双排扣西装外套，配银色纽扣'],
      bottom_style: ['落日格裙 / 极夜侧线裤','酒红色格纹半裙，裙摆有一道浅金锁边'],
      headwear: ['海盐贝雷帽','海蓝贝雷帽，帽沿绣一枚金色的星星'],
      accessory: ['琥珀眉框','琥珀色的圆角眼镜，眉框有一条金线'],
      neckwear: ['金羽胸针','一枚小巧的羽毛胸针，金色羽轴和浅色羽尖'],
    };
    let target='', multi=false, multiTargets=new Set(['top_style','outer_style','bottom_style']), isolate=false;
    let references=[], reading=false;
    // 在本地解码再缩放，不透传文件名、原图或 EXIF。
    async function referenceData(file) {
      if (!['image/png','image/jpeg','image/webp'].includes(file.type)) throw Error('仅支持 PNG、JPG 或 WebP 参考图');
      if (file.size>12_000_000) throw Error('单张参考图不能超过 12 MB');
      const image=new Image(), url=URL.createObjectURL(file);
      try {
        image.src=url;
        try { await image.decode(); } catch { throw Error('参考图无法读取，请换一张图片'); }
        const scale=Math.min(1,1600/Math.max(image.naturalWidth,image.naturalHeight));
        const canvas=document.createElement('canvas');
        canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));
        canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
        const ctx=canvas.getContext('2d');
        ctx.fillStyle='#fff'; ctx.fillRect(0,0,canvas.width,canvas.height);
        ctx.drawImage(image,0,0,canvas.width,canvas.height);
        const data=canvas.toDataURL('image/jpeg',.86).split(',')[1];
        if (!data || data.length>3_200_000) throw Error('压缩后图片仍过大，请换一张图');
        return {mime:'image/jpeg',data};
      } finally { URL.revokeObjectURL(url); }
    }
    function paintReferences() {
      referenceList.replaceChildren();
      addReference.hidden=references.length>=3;
      references.forEach((ref,index)=>{
        const item=h('div','','wc-reference-item');
        const image=h('img'); image.src='data:'+ref.mime+';base64,'+ref.data; image.alt='参考图 '+(index+1);
        const remove=btn('×',()=>{references.splice(index,1);message.textContent='';paintReferences();},'wc-reference-remove');
        remove.setAttribute('aria-label','移除参考图 '+(index+1));
        item.append(image,remove); referenceList.append(item);
      });
    }
    const addReference=btn('＋ 参考图',()=>referenceInput.click(),'wc-reference-add');
    addReference.title='添加参考图（最多 3 张）';
    addReference.setAttribute('aria-label','添加参考图');
    async function addImages(files) {
      if (!files.length || reading || generate.disabled || saving) return;
      reading=generate.disabled=addReference.disabled=true;
      try {
        if (references.length+files.length>3) throw Error('最多添加 3 张参考图');
        const ready=[];
        for (const file of files) ready.push(await referenceData(file));
        if (!modal.open || session!==epoch || saving) return;
        if ([...references,...ready].reduce((n,r)=>n+r.data.length,0)>5_333_332) throw Error('压缩后合计超过 4 MB，请减少图片');
        references.push(...ready);
        paintReferences();
        if (page==='AI 设计') message.textContent=visionIssue();
      } catch (err) { if (page==='AI 设计') message.textContent=err.message; }
      finally { reading=generate.disabled=addReference.disabled=false; }
    }
    referenceInput.onchange=()=>{addImages([...referenceInput.files]); referenceInput.value='';};
    modal.addEventListener('paste',ev=>{
      if (page!=='AI 设计' || !ev.clipboardData?.files.length) return;
      ev.preventDefault(); ev.stopPropagation(); addImages([...ev.clipboardData.files]);
    });
    referenceBar.append(referenceList,addReference);
    function visionIssue() {
      return references.length && (profile.value==='demo' || profile.selectedOptions[0]?.dataset.vision==='false') ?
        '参考图需要视觉 API 或 Codex，请更换模型' : '';
    }
    profile.onchange=()=>{message.textContent=visionIssue();};
    function switchMode(part) {
      multi=part==='multi';
      target=multi?'':part;
      isolate=false;
      mode.value=part;
      parts.hidden=!multi;
      for (const b of parts.children) b.setAttribute('aria-pressed',String(multiTargets.has(b.dataset.slot)));
      const [sample,hint]=multi?['多部位原创','雾蓝短外套、米白内搭与深色阔腿裤，用银色扣子呼应']:examples[target] || ['通勤 / 休闲 / 裙装','深灰风衣搭配白衬衫和短靴，保留眼镜'];
      profile.options[0].text='离线示例';
      profile.options[0].title=sample;
      brief.placeholder='例如：'+hint;
    }
    mode.add(new Option('搭配现有单品',''));
    mode.add(new Option('多部位原创','multi'));
    for (const part of Object.keys(examples)) {
      mode.add(new Option('原创'+slots[part][0],part));
      const choice=btn(slots[part][0],()=>{
        if (multiTargets.has(part)) multiTargets.delete(part); else multiTargets.add(part);
        switchMode('multi'); message.textContent=''; paint();
      });
      choice.dataset.slot=part; parts.append(choice);
    }
    mode.onchange=()=>{switchMode(mode.value);message.textContent='';paint();};
    brief.maxLength=600;
    brief.setAttribute('aria-label','服装需求');
    profile.add(new Option('','demo'));
    switchMode('');
    profile.setAttribute('aria-label','服装设计模型');
    let loaded = false;
    async function loadProfiles() {
      if (loaded) return;
      loaded = true;
      try {
        const catalog = state.profileCache || await api('catalog');
        for (const p of catalog.rows || []) {
          if (!p.ready || !['api','codex','claude'].includes(p.provider)) continue;
          const option=new Option(p.name+' · '+(p.model||p.provider),p.id);
          option.dataset.vision=String(p.provider!=='claude' && p.supports_vision!==false);
          profile.add(option);
        }
        if (!references.length && [...profile.options].some(o=>o.value===state.designProfile)) profile.value=state.designProfile;
      } catch {
        loaded=false;
        if (page==='AI 设计') message.textContent='模型列表加载失败，可先用离线示例';
      }
    }
    function registerDesign(row, part) {
      const key=row.clothes[part], base=row.design.name;
      const names=new Set([...Object.values(slots[part][2]),...Object.values(designs).map(d=>d.name)]);
      let name=base;
      for (let i=2;names.has(name);i++) name=base.slice(0,19)+' · '+i;
      designs[key]={...row.design,name};
      return name;
    }
    const generate = btn('生成并试穿',async()=>{
      const description=brief.value.trim();
      if (reading) return;
      if (!description && !references.length) { brief.focus(); message.textContent='请填写需求或添加参考图'; return; }
      const data=look || art.resolveAppearance(emp);
      const selected=multi?[...multiTargets]:target?[target]:[];
      if (multi && !selected.length) {message.textContent='请选择至少一个原创部位';return;}
      const replacement={...data,...Object.fromEntries(selected.map(part=>[part,null]))};
      const stored = Object.keys(wardrobe.designs || {}).length - removed.size;
      if (selected.length && stored+Object.keys(newDesigns(replacement)).length+selected.length>48) {
        message.textContent='原创单品空间不足，请先移除闲置款。未调用模型';
        return;
      }
      if (visionIssue()) { message.textContent=visionIssue(); profile.focus(); return; }
      const id=++requestId;
      mode.disabled=parts.inert=referenceBar.inert=generate.disabled=brief.disabled=profile.disabled=true;
      generate.textContent='设计中…';
      try {
        const result=await api('office_outfit',{canvas:canvasId,description,original:!!target,slot:target,
          ...(multi?{slots:selected}:{}),profile:profile.value,current:clothes(data),images:references});
        if (!modal.open || session!==epoch || saving || id!==requestId) return;
        if (result.garments) {
          const patch={};
          for (const row of result.garments) {registerDesign(row,row.slot); Object.assign(patch,row.clothes);}
          isolate=false;
          change({...data,...patch});
          message.textContent='已试穿 '+result.garments.length+' 件原创服装';
          return;
        }
        if (result.design) {
          const name=registerDesign(result,target);
          isolate=target==='top_style' && (data.outer_style!=='none' || data.neckwear!=='none');
          change({...data,...result.clothes});
          message.textContent='已试穿「'+name+'」'+(isolate?'，仅预览时隐藏外套和胸饰':'');
          return;
        }
        change({...data,...result.clothes});
        message.textContent='已试穿';
      } catch(err) {
        if (id===requestId) message.textContent=err.message;
      } finally {
        mode.disabled=parts.inert=referenceBar.inert=generate.disabled=brief.disabled=profile.disabled=false;
        generate.textContent='生成并试穿';
      }
    },'wc-apply');
    function tile(card, ...actions) {
      const box=h('div','','wc-tile');
      box.append(card,...actions);
      grid.append(box);
    }
    function isolated(data,part) {
      const sample = {...data};
      if (part==='top_style' || part==='bottom_style') sample.outer_style='none';
      if (part==='bottom_style') sample.top_style='shirt';
      if (['top_style','outer_style','bottom_style'].includes(part)) sample.neckwear='none';
      return sample;
    }
    function item(data,part,key,name) {
      const id=part+':'+key;
      const next={...data,[part]:key};
      if (designs[key] && key!==data[part]) next[slots[part][1]]=designs[key].color;
      const card = btn('',()=>change(next));
      const svg = figure(isolated(next,part),0);
      const crop = {top_style:'-19 -30 38 26',outer_style:'-20 -31 40 30',bottom_style:'-16 -15 32 22',
        shoe_style:'-13 -10 26 17',neckwear:'-15 -28 30 21',eye_style:'-16 -51 32 23'};
      if (part!=='build') svg.setAttribute('viewBox',crop[part] || '-23 -64 46 42');
      card.setAttribute('aria-label',name);
      card.append(svg,h('span',name));
      card.setAttribute('aria-pressed',String(data[part]===key));
      if (key==='none' || !clothing.includes(part)) return tile(card);
      function toggle(set,on,off,icon) {
        const active=set.has(id), label=(active?off:on)+name;
        const action=btn(icon,()=>{ if(active) set.delete(id); else set.add(id); paint(); });
        action.title=label;
        action.setAttribute('aria-label',label);
        return action;
      }
      const actions=[toggle(stars,'收藏','取消收藏',stars.has(id)?'★':'☆'),
                     toggle(hidden,'归档','恢复',hidden.has(id)?'恢复':'归档')];
      if (page==='归档' && designs[key]) actions.push(removeButton(part,key,name));
      tile(card,...actions);
    }
    function removeButton(part,key,name) {
      const id=part+':'+key;
      const remove=btn('移除',()=>{
        const worn = Object.entries(state.building.appearances || {}).some(([eid,ap])=>
          eid!==emp.id && getEmp(eid) && ap[part]===key);
        if (worn || look?.[part]===key || suits.some(row=>row.clothes[part]===key)) {
          message.textContent='仍有员工穿着或公共套装使用该单品';
          return;
        }
        if (stars.has(id) || Object.entries(wardrobe.people || {}).some(([eid,p])=>
          eid!==emp.id && getEmp(eid) && p.stars.includes(id))) {
          message.textContent='仍有员工收藏该单品';
          return;
        }
        if (remove.textContent!=='确认移除') {
          remove.textContent='确认移除';
          remove.setAttribute('aria-label','确认移除'+name);
          message.textContent='从公共衣柜移除「'+name+'」？';
          return;
        }
        const design=designs[key];
        const pending=added.delete(key);
        if (!pending) removed.add(key);
        delete designs[key];
        delete slots[part][2][key];
        history.push(()=>{
          designs[key]=design;
          listDesign(key);
          removed.delete(key);
          if (pending) added.add(key);
        });
        paint();
        message.textContent='已移除「'+name+'」，可撤销';
      });
      remove.setAttribute('aria-label','移除'+name);
      return remove;
    }
    const history = [];
    function change(next) {
      const previous=look, wasPaused=paused;
      history.push(()=>{look=previous; paused=wasPaused;});
      const manual=configured() && !paused && (!next || fields.some(k=>next[k]!==previous?.[k]));
      if (manual) paused=true;
      look = next;
      message.textContent = manual?'已优先手动穿着，可在公共套装中恢复自动换装':'';
      paint();
    }
    function figure(data, index) {
      const svg = art.renderCharacterSVG(emp,data,poses[index][1],{flip:index===3,designs});
      svg.setAttribute('viewBox','-25 -64 50 72');
      return svg;
    }
    function preview() {
      const data=look || art.resolveAppearance(emp);
      const solo=page==='AI 设计' && isolate && designs[data[target]];
      const show=sample?{...data,...sample.clothes}:data;
      model.replaceChildren(figure(solo?isolated(data,target):show,view));
      Array.from(views.children).forEach((el,i)=>el.setAttribute('aria-pressed',String(i===view)));
    }
    function paint() {
      const data = look || art.resolveAppearance(emp);
      undo.disabled = !history.length;
      preview();
      for (const tab of tabs.children) tab.setAttribute('aria-pressed',String(tab.dataset.slot===slot));
      requestId++;
      for (const tab of pages.children) tab.setAttribute('aria-pressed',String(tab.textContent===page));
      tabs.hidden = dye.hidden = page!=='单品';
      extra.hidden = !['公共套装','AI 设计'].includes(page);
      grid.hidden = page==='AI 设计';
      tools.hidden=!!scene;
      tools.open=false;
      extra.classList.toggle('wc-design',page==='AI 设计');
      extra.replaceChildren();
      grid.replaceChildren();
      dye.replaceChildren();
      if (page==='AI 设计') {
        const setup=h('div','','wc-design-setup');
        setup.append(mode,profile);
        const composer=h('div','','wc-composer'), actions=h('div','','wc-design-actions');
        composer.append(brief,referenceBar);
        actions.append(generate);
        extra.append(setup,parts,composer,actions);
        const pending=(multi?[...multiTargets]:target?[target]:[]).map(part=>data[part]).filter(key=>
          designs[key] && !slots[designSlot(key)][2][key]);
        if (multi && pending.length) actions.append(btn('收入衣柜',()=>{
          for (const key of pending) {added.add(key);listDesign(key);}
          paint(); message.textContent='已收纳 '+pending.length+' 件原创服装';
        }));
        const key=data[target];
        if (target && designs[key]) {
          if (['top_style','outer_style','bottom_style'].includes(target)) {
            actions.append(btn(isolate?'查看整套':'单看'+slots[target][0],()=>{
              isolate=!isolate;
              message.textContent='';
              paint();
            }));
          }
          if (!slots[target][2][key]) actions.append(btn('收入衣柜',()=>keepDesign(key)));
        }
        loadProfiles();
        return;
      }
      if (page==='公共套装') {
        if (scene) return editRotation();
        extra.append(suitName,saveSuit);
        if (suits.length) {
          const auto=btn('自动换装'+(configured()?(paused?' · 暂停':' · 已启用'):''),()=>{
            scene=Object.keys(rotation)[0] || 'daily'; message.textContent=''; paint();
          });
          auto.setAttribute('aria-label','自动换装');
          extra.append(auto);
        }
        suits.forEach((row,i)=>{
          const next={...data,...row.clothes};
          const card=btn('',()=>change(next));
          card.setAttribute('aria-label',row.name);
          card.append(figure(next,0),h('span',row.name));
          const remove=btn('移除',()=>{
            if (remove.textContent!=='确认移除') {
              remove.textContent='确认移除';
              message.textContent='移除后所有员工将停止轮换「'+row.name+'」';
              return;
            }
            rememberRotation(()=>suits.splice(i,0,row));
            forgetSuit(row.name);
            suits.splice(i,1);
            message.textContent='已移除，可撤销';
            paint();
          });
          tile(card,remove);
        });
        if (!suits.length) grid.append(h('small','暂无套装。保存当前衣着后，同画布员工都可试穿，发型和身形保持不变。'));
        return;
      }
      const [label,color] = slots[slot];
      for (const part of page==='单品'?[slot]:clothing) {
        for (const [key,name] of Object.entries(slots[part][2])) {
          const id=part+':'+key;
          if (hidden.has(id)!==(page==='归档') || (page==='收藏' && !stars.has(id))) continue;
          item(data,part,key,name);
        }
      }
      if (!grid.children.length) grid.append(h('small',page==='归档'?'暂无归档单品':page==='收藏'?'点单品下方的 ☆ 收藏常用款式':'此类单品已全部归档，可到归档页恢复'));
      if (page!=='单品') return;
      if (color && data[slot]!=='none') {
        dye.append(h('small',color==='skin_tone'?'肤色':label+'配色'));
        for (const hex of options[color]) {
          const sw = btn('',()=>change({...data,[color]:hex}),'wc-color');
          sw.style.backgroundColor = hex;
          sw.setAttribute('aria-label',hex);
          sw.setAttribute('aria-pressed',String(data[color]===hex));
          dye.append(sw);
        }
        if (color!=='skin_tone') {
          const picker = h('input');
          picker.type='color';
          picker.value=data[color];
          picker.setAttribute('aria-label','自定义颜色');
          picker.onchange=()=>change({...data,[color]:picker.value});
          dye.append(picker);
        }
      }
    }
    function close() { if (!saving) modal.close(); }
    const undo = btn('撤销',()=>{ history.pop()?.(); message.textContent=''; paint(); });
    const tools=h('details','','wc-more'), more=h('summary','•••');
    more.setAttribute('aria-label','更多装扮操作'); more.title='更多装扮操作';
    tools.append(more);
    tools.addEventListener('click',e=>{if(e.target.closest('button')) tools.open=false;});
    modal.addEventListener('pointerdown',e=>{if(!tools.contains(e.target)) tools.open=false;});
    modal.addEventListener('cancel',e=>{if(tools.open){ e.preventDefault(); tools.open=false; }});
    heading.append(h('strong','员工衣柜 · '+emp.name),undo,tools);
    poses.forEach(([name],i)=>views.append(btn(name,()=>{view=i;preview();})));
    left.append(model,views);
    for (const [key,[name]] of Object.entries(slots)) {
      const tab = btn(name,()=>{slot=key;paint();});
      tab.dataset.slot=key;
      tabs.append(tab);
    }
    const optionsMenu=h('div','','wc-tools');
    tools.append(optionsMenu);
    optionsMenu.append(btn('恢复默认',()=>change(null)),btn('存为预设',()=>{
      try {
        localStorage.setItem('office.look',JSON.stringify(look || art.resolveAppearance(emp)));
        message.textContent='已保存本机预设';
      } catch { message.textContent='无法保存预设'; }
    }),btn('试穿预设',()=>{
      try {
        const saved=JSON.parse(localStorage.getItem('office.look'));
        if (!saved) { message.textContent='尚无预设'; return; }
        const valid={};
        for (const [key,values] of Object.entries(options)) {
          const value=saved[key];
          if (designs[value] && designSlot(value)===key) valid[key]=value;
          else if (values.includes(value) || (key.endsWith('_color') && /^#[a-f0-9]{6}$/i.test(value))) valid[key]=value;
        }
        change(art.resolveAppearance(emp,valid));
      } catch { message.textContent='无法读取预设'; }
    }));
    right.append(pages,tabs,extra,grid,dye);
    main.append(left,right);
    const session=epoch;
    footer.append(message,btn('取消',close),btn('加入草稿',async()=>{
      saving=true;
      main.inert=heading.inert=footer.inert=true;
      try {
        if (session!==epoch || revision!==state.building.edit_revision || state.preview || !getEmp(emp.id)) throw Error('办公室已变化或正在预览装修，请重新打开衣柜');
        if (!state.editMode) setEditing(true);
        // 仅授权或收纳时不把试穿图、自动穿着或默认值写成手动外观。
        await editBuilding('set_appearance',{employee_id:emp.id,appearance:look===initial?(ap || null):look,
          wardrobe:{suits,designs:newDesigns(),removed:[...removed],prefs:{hidden:[...hidden],stars:[...stars],
            rotation,rotation_paused:paused}}});
        modal.close();
        notify('装扮已加入草稿，点击「完成编辑」保存');
      } catch (err) { message.textContent=err.message; }
      finally { saving=false; main.inert=heading.inert=footer.inert=false; }
    },'wc-apply'));
    modal.append(heading,main,footer,referenceInput);
    modal.oncancel=e=>{if(saving)e.preventDefault();};
    modal.onclose=()=>{references=[];referenceList.replaceChildren();modal.remove();};
    paint();
    document.body.append(modal);
    modal.showModal();
    return modal;
  }

  function renderEmpPanel(empId, force) {
    const emp = getEmp(empId);
    if (!emp) { closePanel(); return; }
    const rmWrap = emp.room_id ? getRoom(onStage(emp).room_id) : null;
    const ap = stageLook(emp) || null;
    const sig = JSON.stringify([state.viewMode, state.live.board_revision, state.live.paused, state.editMode ? [emp.id, emp.name, emp.room_id, emp.facility_id] : emp,
      ap, state.building.edit_revision], (k, v) => k === 'elapsed_sec' || k === 'wait_seconds' || k === 'slot_x' ? undefined : v);
    if (!force && sig === state.panelSig) {
      const wait = panelEl.querySelector('.rh-wait-time');
      if (wait) wait.textContent = emp.wait_seconds == null ? '' : '已等待 ' + fmtElapsed(emp.wait_seconds);
      const timer = panelEl.querySelector('.rh-live-elapsed');
      if (timer) timer.textContent = fmtElapsed(emp.elapsed_sec);
      const status = panelEl.querySelector('.rh-live-status');
      if (status) status.textContent = (rmWrap ? rmWrap.room.name : '未入驻') + ' · ' + presence(emp);
      return;
    }
    state.panelSig = sig;
    panelEl.replaceChildren();

    const head = h('div', '', 'rh-panel-head');
    const av = h('div', '', 'rh-avatar-lg');
    av.append(RehearsalArt.renderPortraitSVG(emp,ap,state.building.wardrobe?.designs));
    const titleBox = h('div', '');
    titleBox.style.minWidth = '0';
    titleBox.append(
      h('h3', emp.name),
      h('div', (rmWrap ? rmWrap.room.name : '未入驻') + ' · ' + presence(emp), 'rh-panel-sub rh-live-status'),
    );
    head.append(av, titleBox, btn('×', closePanel, 'rh-panel-close'));

    const body = h('div', '', 'rh-panel-body');

    if (!state.editMode) {
      // 当前任务与快捷动作
      const taskCard = h('div', '', 'rh-card');
      if (emp.task_id) {
        taskCard.append(
          h('div', '当前任务', 'rh-muted'),
          h('strong', emp.task_title || emp.task_id.slice(0, 8)),
        );
        const row = h('div', '', 'rh-card-row');
        row.append(h('span', emp.task_status || emp.work_label, 'rh-muted'), h('span', fmtElapsed(emp.elapsed_sec), 'rh-live-elapsed'));
        taskCard.append(row);
      } else {
        if (emp.reported_task) {
          const report = emp.reported_task;
          taskCard.append(h('div', (report.state||'已回报')+' · '+new Date(report.finished_at*1000).toLocaleTimeString()+' · 调用 '+report.calls+' 次', 'rh-muted'),
            h('strong', report.title), btn('查看任务', () => taskDetail(report.id,false,report.node_id), 'rh-btn sm'));
        } else if (emp.completed_task) {
          taskCard.append(h('div', '已完成', 'rh-muted'), h('strong', emp.completed_task.title),
            btn('查看成果', () => taskDetail(emp.completed_task.id), 'rh-btn sm'));
        } else taskCard.append(h('div', '当前暂无进行中任务', 'rh-muted'));
      }

      if (emp.operation && emp.operation !== emp.task_status) taskCard.append(h('div', emp.operation, 'rh-operation'));
      if (emp.issue) taskCard.append(h('div', emp.issue, 'rh-problem'));
      if (emp.stall_reason) {
        const count = emp.stall_count ? ' ×' + emp.stall_count : '';
        taskCard.append(h('div', '重复操作' + count + ' · ' + emp.stall_reason, 'rh-problem'));
      }
      const opRow = h('div', '', 'rh-btn-row');
      if (emp.task_id && !state.live.paused && !emp.is_main && !emp.approval_id &&
          (emp.task_status === '执行中' || ['reply', 'error'].includes(emp.attention_kind))) {
        const label = emp.attention_kind === 'reply' ? '答复' : emp.attention_kind === 'error' ? '补充指示' : '插话';
        opRow.append(btn(label, () => officeInstruction(emp), 'rh-btn'));
      }
      if (emp.attention_kind === 'approval' && emp.approval_id) {
        opRow.append(btn('核对并审批', () => {
          if (typeof deferred !== 'undefined') deferred.delete(emp.approval_id);
          if (typeof poll === 'function') poll();
        }, 'rh-btn warn'));
      }
      if (emp.task_id && typeof taskDetail === 'function') {
        opRow.append(btn('查看任务', () => taskDetail(emp.task_id,false,emp.node_id), 'rh-btn primary'));
      }
      if (typeof openPanel === 'function') {
        opRow.append(btn('对话', () => openPanel(emp.id), 'rh-btn'));
      }
      if (emp.room_id) {
        followBtn = btn(state.follow === emp.id ? '取消跟随' : '跟随', () => {
          if (state.follow) return stopFollowing();
          state.follow = emp.id;
          followBtn.textContent = '取消跟随';
          focusRoom(emp.room_id, 1.12, getEmp(emp.id));
        }, 'rh-btn');
        opRow.append(followBtn);
      }
      opRow.append(btn('更换装扮',()=>openWardrobe(emp,state.building.appearances?.[empId]),'rh-btn'));
      taskCard.append(opRow);

      if (!emp.is_main && !emp.busy && !emp.needs_attention && !state.live.paused &&
          relationAllowed('main', emp.id, 'send') && usable(room(emp.id))) {
        const dispatchRow = h('div', '', 'rh-card-row');
        const input = h('input', '', 'rh-input');
        input.placeholder = '直接派发新任务…';
        const key = keyFor(emp.id);
        input.classList.add('rh-dispatch');
        input.value = drafts.get(key) || '';
        input.addEventListener('input', () => drafts.set(key, input.value));
        const sendBtn = btn('派发', async () => {
          const msg = input.value.trim();
          if (!msg || sending.has(key) || key !== keyFor(emp.id) || state.canvas !== canvasId || getEmp(emp.id)?.busy) return;
          sending.add(key);
          try {
            await api('queue', { canvas: canvasId, source: 'main', target: emp.id, message: msg, revision: board.revision });
            if (drafts.get(key)?.trim() === msg) {
              drafts.delete(key);
              if (state.selected?.type === 'emp' && keyFor(state.selected.id) === key) {
                const current = panelEl.querySelector('.rh-dispatch');
                if (current) current.value = '';
              }
            }
            notify('已向 ' + emp.name + ' 派发任务');
            if (typeof poll === 'function') poll();
            await refresh(false, true);
          } finally { sending.delete(key); }
        }, 'rh-btn primary sm');
        dispatchRow.append(input, sendBtn);
        taskCard.append(dispatchRow);
      }
      body.append(taskCard);
      appendProgress(body, emp);

      // 其他任务
      const otherTasks = (emp.active_tasks || []).filter(t => t.id !== emp.task_id);
      const secTasks = h('details', '', 'rh-sec');
      secTasks.append(h('summary', `其他任务 (${otherTasks.length})`));
      const tb = h('div', '', 'rh-sec-body');
      if (!otherTasks.length) tb.append(h('span', '暂无其他活跃任务', 'rh-muted'));
      else for (const t of otherTasks) {
        tb.append(btn(t.title + ' · ' + t.status, () => taskDetail(t.id), 'rh-btn sm'));
      }
      secTasks.append(tb);
      if (otherTasks.length) body.append(secTasks);

      // 工作数据
      const secData = h('details', '', 'rh-sec');
      secData.append(h('summary', '工作数据'));
      const db = h('div', '', 'rh-sec-body');
      db.append(
        h('div', `配置：${emp.profile_name}${emp.model_name ? ' · ' + emp.model_name : ''}`, 'rh-muted'),
        h('div', `调用 ${emp.calls_count} 次 · ${fmtTokens(emp.tokens_total)} tok · 成果 ${emp.artifacts_count}`),
      );
      if (typeof openMetrics === 'function') db.append(btn('打开完整评价报表', () => openMetrics(), 'rh-btn sm'));
      secData.append(db);
      body.append(secData);

      panelEl.append(head, body);
      return;
    }

    body.append(btn('更换装扮',()=>openWardrobe(emp, ap),'rh-btn'));

    // 员工设置与工位
    const secSet = h('details', '', 'rh-sec');
    secSet.append(h('summary', '员工设置与工位'));
    const sb = h('div', '', 'rh-sec-body');
    const rmSel = h('select', '', 'rh-select');
    rmSel.add(new Option('未入驻', ''));
    for (const fl of state.building.floors) {
      for (const rm of fl.rooms) rmSel.add(new Option(`${fl.label} · ${rm.name}`, rm.id));
    }
    rmSel.value = emp.room_id || '';
    const facSel = h('select', '', 'rh-select');
    function fillFac(rid) {
      facSel.replaceChildren(new Option('自动选位', ''));
      const found = rid ? getRoom(rid)?.room : null;
      if (!found) return;
      for (const it of found.items) {
        if (!it.work) continue;
        const owner = Object.entries(state.building.assignments).find(([eid, a]) => eid !== emp.id && a.room === rid && a.facility === it.id);
        facSel.add(new Option(it.label + (owner ? '（已占用）' : ''), it.id));
      }
      facSel.value = rid === emp.room_id ? (emp.facility_id || '') : '';
    }
    fillFac(rmSel.value);
    rmSel.addEventListener('change', () => fillFac(rmSel.value));
    const l1 = h('label', '常驻房间', 'rh-label'); l1.append(rmSel);
    const l2 = h('label', '固定工位', 'rh-label'); l2.append(facSel);
    sb.append(l1, l2, btn('保存入驻位置', () => {
      if (!rmSel.value) return editBuilding('unassign_employee', { employee_id: emp.id }).then(() => notify('已移出房间'));
      return editBuilding('assign_employee', { employee_id: emp.id, room_id: rmSel.value, facility: facSel.value }).then(() => notify('已更新入驻位置'));
    }, 'rh-btn primary sm'));
    if (!emp.is_main && typeof roomSettings === 'function') {
      sb.append(btn('打开工作流员工属性', () => {
        const node = board?.rooms?.find(r => r.id === emp.id);
        if (node) roomSettings(node);
      }, 'rh-btn sm'));
    }
    secSet.append(sb);
    body.append(secSet);

    panelEl.append(head, body);
  }

  function renderRoomPanel(roomId, force) {
    const wrap = getRoom(roomId);
    if (!wrap) { closePanel(); return; }
    const { floor, room } = wrap;
    const sum = state.live.room_summaries?.[roomId] || { count: 0, working: 0, attention: 0, errors: 0 };
    const residents = state.live.employees.filter(e => e.room_id === roomId);
    const meetings = state.editMode ? [] : (state.live.collaboration?.meetings || []).filter(m=>meetingRoom(m) === roomId);
    const sig = JSON.stringify(['room', roomId, meetings, state.live.board_revision, state.building.edit_revision, state.preview?.token, sum.count, sum.working, sum.errors,
      !state.editMode && roomId === 'director' && [state.live.paused, state.live.attention_items],
      (!state.editMode && roomId === 'director' ? state.live.employees : residents).map(e =>
        [e.id, e.name, presence(e), e.attention_label, e.task_title, e.busy, e.active_tasks?.map(t => [t.id, t.title, t.status])])]);
    if (!force && sig === state.panelSig) return;
    state.panelSig = sig;
    const editing = !force && state.editMode && panelEl.querySelector('.rh-textarea') &&
      panelEl.dataset.revision === String(state.building.edit_revision);
    panelEl.dataset.revision = state.building.edit_revision;
    if (!editing) panelEl.replaceChildren();

    const head = h('div', '', 'rh-panel-head');
    const titleBox = h('div', '');
    titleBox.append(
      h('h3', room.name),
      h('div', `${floor.label} · ${room.slots} 格 · ${sum.count} 人 / 执行 ${sum.working}` + (sum.errors ? ` / 异常 ${sum.errors}` : ''), 'rh-panel-sub'),
    );
    head.append(titleBox, btn('×', closePanel, 'rh-panel-close'));

    const body = h('div', '', 'rh-panel-body');

    // 常驻员工与快速入驻
    const resCard = h('div', '', 'rh-card');
    resCard.append(h('strong', '常驻员工'));

    if (!residents.length) resCard.append(h('span', '暂无员工入驻', 'rh-muted'));
    else for (const emp of residents) {
      const item = h('div', '', 'rh-list-item');
      item.style.cursor = 'pointer';
      const info = h('div', '');
      info.append(h('div', emp.name), h('small', presence(emp), 'rh-muted'));
      item.append(info);
      if (emp.task_title) item.title = emp.task_title;
      if (!state.editMode && emp.task_id) item.append(btn('任务', ev => {
        ev.stopPropagation();
        return taskDetail(emp.task_id,false,emp.node_id);
      }, 'rh-btn sm'));
      if (state.editMode) item.append(btn('移出', ev => {
        ev.stopPropagation();
        return editBuilding('unassign_employee', { employee_id: emp.id });
      }, 'rh-btn sm'));
      item.addEventListener('click', () => selectEmp(emp.id));
      resCard.append(item);
    }
    if (!state.editMode) {
      for (const meeting of meetings) {
        const section = h('div', '', 'rh-card rh-attendees');
        section.append(h('strong', '会议中 · ' + meeting.topic));
        const list = h('div', '', 'rh-btn-row');
        for (const id of meeting.participants) {
          const member = getEmp(id);
          if (member) list.append(btn(member.name, () => locateEmployee(id), 'rh-btn sm'));
        }
        section.append(list);
        body.append(section);
      }
      roomActions(body, room, residents);
      if (room.id !== 'director' || residents.length) body.append(resCard);
      panelEl.append(head, body);
      return;
    }
    const others = (state.live.employees || []).filter(e => e.room_id !== roomId);
    if (others.length) {
      const addRow = h('div', '', 'rh-card-row');
      const sel = h('select', '', 'rh-select');
      for (const e of others) sel.add(new Option(e.name + (e.room_id ? '（调入）' : '（未入驻）'), e.id));
      addRow.append(sel, btn('安排入驻', () => editBuilding('assign_employee', { employee_id: sel.value, room_id: roomId }), 'rh-btn primary sm'));
      resCard.append(addRow);
    }
    body.append(resCard);

    if (editing) {
      panelEl.firstElementChild.replaceWith(head);
      panelEl.querySelector('.rh-card').replaceWith(resCard);
      return;
    }

    // 房间装修与 AI 装修
    const secDecor = h('details', '', 'rh-sec');
    secDecor.open = true;
    secDecor.append(h('summary', '房间装修与 AI 装修'));
    const db = h('div', '', 'rh-sec-body');
    const previewActive = state.preview && state.preview.room_id === roomId;
    if (previewActive) {
      db.append(h('div', '预览：' + state.preview.summary, 'rh-preview-banner'));
      const pvRow = h('div', '', 'rh-btn-row');
      pvRow.append(
        btn(state.preview.original ? '查看方案' : '查看原貌', () => {
          state.preview.original = !state.preview.original;
          renderBuilding(true);
          renderLiveLayer();
          renderRoomPanel(roomId, true);
        }, 'rh-btn sm'),
        btn('应用此方案', async () => {
          await mutate('office_apply_design', { room_id: roomId, token: state.preview.token });
          notify('装修方案已加入草稿');
        }, 'rh-btn primary sm'),
        btn('取消预览', () => {
          state.preview = null;
          renderBuilding(true);
          renderLiveLayer();
          renderRoomPanel(roomId, true);
        }, 'rh-btn sm'),
      );
      db.append(pvRow);
    }

    const aiText = h('textarea', '', 'rh-textarea');
    aiText.placeholder = '例如：暖木咖啡风，添置一盆绿植和一块协作白板';
    aiText.value = state.designDraft;
    aiText.addEventListener('input', () => { state.designDraft = aiText.value; });
    const aiModel = h('select', '', 'rh-select');
    aiModel.add(new Option('离线演示（不调用模型）', 'demo'));
    const fillModels = async () => {
      if (!state.profileCache) {
        try { state.profileCache = await api('catalog'); } catch { state.profileCache = { rows: [] }; }
      }
      if (!aiModel.isConnected) return;
      for (const p of state.profileCache.rows || []) {
        if (p.ready && ['api', 'codex', 'claude'].includes(p.provider)) {
          aiModel.add(new Option(p.name + ' · ' + (p.model || p.provider), p.id));
        }
      }
      if ([...aiModel.options].some(o => o.value === state.designProfile)) aiModel.value = state.designProfile;
    };
    fillModels();
    aiModel.addEventListener('change', () => { state.designProfile = aiModel.value; });
    const aiLbl = h('label', 'AI 装修需求', 'rh-label'); aiLbl.append(aiText);
    db.append(aiLbl, aiModel, btn('生成 AI 装修预览', async () => {
      const desc = aiText.value.trim();
      if (!desc) throw Error('请先输入装修需求');
      const selection = state.selected, revision = state.building.edit_revision;
      const data = await api('office_design', {
        draft_id: draftId,
        canvas: canvasId, room_id: roomId,
        edit_revision: state.building.edit_revision,
        profile: aiModel.value, description: desc,
      });
      if (!state.editMode || state.selected !== selection || revision !== state.building.edit_revision) return;
      state.preview = { room_id: roomId, room: data.room, summary: data.summary, token: data.token };
      renderBuilding(true);
      renderLiveLayer();
      renderRoomPanel(roomId, true);
      notify('已生成预览，确认后点击应用');
    }, 'rh-btn primary sm'));

    // 手动添加家具
    const furnSel = h('select', '', 'rh-select');
    for (const [kind, spec] of Object.entries(state.catalog)) {
      furnSel.add(new Option(`${spec.label}（${spec.lane === 'back' ? '后墙' : '主轨'} · ${spec.span}格）`, kind));
    }
    const addFurnRow = h('div', '', 'rh-card-row');
    addFurnRow.append(furnSel, btn('添加', () => editBuilding('add_item', { room_id: roomId, kind: furnSel.value }), 'rh-btn sm'));
    db.append(h('div', '手动家具', 'rh-muted'), addFurnRow);

    for (const it of findRoomItems(room)) {
      const frow = h('div', '', 'rh-list-item');
      frow.dataset.item = it.id;
      frow.append(h('span', `${it.label} · 槽${it.slot}`));
      const ops = h('div', '', 'rh-btn-row');
      ops.append(
        btn('←', () => editBuilding('move_item', { room_id: roomId, item_id: it.id, slot: Math.max(0, it.slot - 1) }), 'rh-btn sm'),
        btn('→', () => editBuilding('move_item', { room_id: roomId, item_id: it.id, slot: Math.min(room.slots - it.span, it.slot + 1) }), 'rh-btn sm'),
        btn(it.fixed ? '解锁' : '锁定', () => editBuilding('update_item', {room_id: roomId, item_id: it.id, fixed: !it.fixed}), 'rh-btn sm'),
        btn('翻转', () => editBuilding('move_item', { room_id: roomId, item_id: it.id, slot: it.slot, flip: !it.flip }), 'rh-btn sm'),
        btn('删', () => editBuilding('remove_item', { room_id: roomId, item_id: it.id }), 'rh-btn danger sm'),
      );
      frow.append(ops);
      db.append(frow);
    }

    // 配色与灯光
    const wallIn = h('input', '', 'rh-input'); wallIn.type = 'color'; wallIn.value = room.style?.wall || '#232b38';
    const floorIn = h('input', '', 'rh-input'); floorIn.type = 'color'; floorIn.value = room.style?.floor || '#463c34';
    const accIn = h('input', '', 'rh-input'); accIn.type = 'color'; accIn.value = room.style?.accent || '#7c6ae6';
    const lightSel = h('select', '', 'rh-select');
    for (const [k, v] of [['warm', '暖光'], ['cool', '冷光'], ['dim', '柔暗']]) lightSel.add(new Option(v, k));
    lightSel.value = room.style?.lighting || 'warm';
    const g2 = h('div', '', 'rh-grid2');
    const lw = h('label', '墙面', 'rh-label'); lw.append(wallIn);
    const lf = h('label', '地板', 'rh-label'); lf.append(floorIn);
    const la = h('label', '门牌色条', 'rh-label'); la.append(accIn);
    const ll = h('label', '室内灯光', 'rh-label'); ll.append(lightSel);
    g2.append(lw, lf, la, ll);
    for (const field of [wallIn, floorIn, accIn, lightSel]) field.addEventListener('input', () => {
      const card = buildingEl.querySelector(`.rh-room[data-room="${CSS.escape(roomId)}"]`);
      for (const [key, value] of [['wall',wallIn.value],['floor',floorIn.value],['accent',accIn.value]]) {
        card.style.setProperty('--rh-' + key, value);
      }
      card.dataset.lighting = lightSel.value;
    });
    db.append(g2, btn('保存外观配色', () => editBuilding('update_room', {
      room_id: roomId, wall: wallIn.value, floor: floorIn.value, accent: accIn.value, lighting: lightSel.value,
    }).then(() => notify('配色已加入草稿')), 'rh-btn sm'));
    secDecor.append(db);
    body.append(secDecor);

    // 房间设置与拆除
    const secRoom = h('details', '', 'rh-sec');
    secRoom.append(h('summary', '房间设置'));
    const rb = h('div', '', 'rh-sec-body');
    const nameIn = h('input', '', 'rh-input'); nameIn.maxLength = 30; nameIn.value = room.name;
    const slotIn = h('input', '', 'rh-input'); slotIn.type = 'number'; slotIn.min = 6; slotIn.max = 16; slotIn.value = String(room.slots);
    const ln = h('label', '房间名称', 'rh-label'); ln.append(nameIn);
    const ls = h('label', '宽度格数 (6–16)', 'rh-label'); ls.append(slotIn);
    rb.append(btn('保存为模板', async () => {
      const name = await uiPrompt('模板名称', room.name, {title:'保存房间模板', maxLength:30});
      if (name?.trim()) await editBuilding('save_template', {room_id:roomId, name});
    }, 'rh-btn sm'));
    rb.append(btn('复制房间', () => editBuilding('copy_room', {room_id: roomId, floor_id: floor.id}), 'rh-btn sm'));
    rb.append(ln, ls, btn('保存设置', () => editBuilding('update_room', {
      room_id: roomId, name: nameIn.value.trim(), slots: Number(slotIn.value),
    }).then(() => notify('房间设置已加入草稿')), 'rh-btn sm'));
    if (state.building.floors.length > 1) {
      const flSel = h('select', '', 'rh-select');
      for (const fl of state.building.floors) flSel.add(new Option(fl.label, fl.id));
      flSel.value = floor.id;
      const moveRow = h('div', '', 'rh-card-row');
      moveRow.append(flSel, btn('移动楼层', () => editBuilding('move_room', { room_id: roomId, target_floor_id: flSel.value }), 'rh-btn sm'));
      rb.append(moveRow);
    }
    if (!room.locked) {
      rb.append(btn('拆除此房间', async () => {
        const resCount = residents.length;
        const ok = await uiConfirm(
          resCount ? `拆除「${room.name}」并将 ${residents.map(e => e.name).join("、")} 退回未入驻列表？` : `确定拆除「${room.name}」？`,
          { title: '拆除房间', ok: '拆除', danger: true },
        );
        if (!ok) return;
        await editBuilding('demolish_room', { room_id: roomId, force_unassign: true });
        closePanel();
        notify('已拆除房间');
      }, 'rh-btn danger sm'));
    }
    secRoom.append(rb);
    body.append(secRoom);

    panelEl.append(head, body);
  }

  function openAddRoomDialog(floorId, position = 'right') {
    const dlgBody = dialog('添加新房间');
    const nameIn = h('input', ''); nameIn.maxLength = 30; nameIn.placeholder = '例如：开发部门';
    const tplSel = h('select', '');
    for (const [k, v] of Object.entries(state.templates)) {
      tplSel.add(new Option(`${v.label}（${v.default_slots}格）`, k));
    }
    for (const f of state.building.floors) for (const r of f.rooms) {
      tplSel.add(new Option('套用 · ' + r.name, 'copy:' + r.id));
    }
    for (const name of Object.keys(state.building.saved_rooms || {})) {
      tplSel.add(new Option('模板 · ' + name, 'saved:' + name));
    }
    tplSel.value = 'office';
    const slotsIn = h('input', ''); slotsIn.type = 'number'; slotsIn.min = 6; slotsIn.max = 16; slotsIn.value = '10';
    tplSel.addEventListener('change', () => {
      removeTemplate.hidden = !tplSel.value.startsWith('saved:');
      slotsIn.disabled = accIn.disabled = tplSel.value.includes(':');
      const def = state.templates[tplSel.value]?.default_slots;
      if (def) slotsIn.value = String(def);
      if (state.templates[tplSel.value]?.accent) accIn.value = state.templates[tplSel.value].accent;
    });
    const accIn = h('input', ''); accIn.type = 'color'; accIn.value = state.accents[Math.floor(Math.random() * state.accents.length)] || '#4a9eff';
    const removeTemplate = btn('删除模板', async () => {
      await editBuilding('delete_template', {name:tplSel.value.slice(6)});
      tplSel.remove(tplSel.selectedIndex);
      tplSel.value = 'office';
      tplSel.dispatchEvent(new Event('change'));
    });
    removeTemplate.hidden = true;
    const l1 = h('label', '房间名称'); l1.append(nameIn);
    const l2 = h('label', '初始模板'); l2.append(tplSel);
    const l3 = h('label', '宽度格数 (6–16)'); l3.append(slotsIn);
    const l4 = h('label', '部门色条'); l4.append(accIn);
    const foot = h('div', '', 'bar');
    foot.append(
      btn('取消', () => $('tools').close()),
      btn('创建房间', async () => {
        const name = nameIn.value.trim();
        if (!name) throw Error('请填写房间名称');
        if (tplSel.value.startsWith('saved:')) {
          await editBuilding('use_template', { floor_id: floorId, template: tplSel.value.slice(6), name, position });
        } else if (tplSel.value.startsWith('copy:')) {
          await editBuilding('copy_room', { floor_id: floorId, room_id: tplSel.value.slice(5), name, position });
        } else await editBuilding('add_room', {
          floor_id: floorId, name, template: tplSel.value,
          slots: Number(slotsIn.value), accent: accIn.value, position,
        });
        $('tools').close();
        notify('已创建房间「' + name + '」');
      }, 'primary'),
    );
    dlgBody.append(l1, l2, removeTemplate, l3, l4, foot);
    nameIn.focus();
  }

  function setOpen(flag) {
    if (!root) initDOM();
    if (!root) return;
    if (!!flag === state.open) return;
    if (!flag && (draftId || editingBusy)) return notify("请先完成或取消编辑");
    state.open = !!flag;
    document.body.classList.toggle('rehearsal-open', state.open);
    if (headerTools) headerTools.hidden = !state.open;
    if (!state.open) {
      closePopovers();
      hideHoverTip();
      document.body.classList.remove('rehearsal-editing', 'rehearsal-replaying');
    }
    root.hidden = !state.open;
    const canvasEl = document.getElementById('canvas');
    if (canvasEl) canvasEl.hidden = state.open;
    for (const id of ['zoom', 'guide', 'selectionBar']) {
      const el = document.getElementById(id);
      if (el) el.hidden = state.open || (id === 'selectionBar' && el.children.length === 0);
    }
    const officeBtn = document.getElementById('office');
    if (officeBtn) officeBtn.classList.toggle('chosen', state.open);

    if (state.open) {
      lastSeq = null;
      lightCity();
      if (state.canvas !== canvasId) resetCanvas();
      if (state.loaded) restoreView();
      refresh(false, true);
      if (!state.liveTimer) state.liveTimer = setInterval(() => refresh(), 2500);
    } else {
      stopReplay();
      stopWalks();
      clearSignals();
      rememberView();
      request++;
      epoch++;
      state.loading = false;
      setEditing(false);
      searchResults.hidden = true;
      if (state.liveTimer) {
        clearInterval(state.liveTimer);
        state.liveTimer = 0;
      }
      if (window.__canvasNeedsFit && typeof fit === 'function') {
        fit();
      }
    }
  }

  return {
    toggle: () => setOpen(!state.open),
    open: () => setOpen(true),
    close: () => setOpen(false),
    isOpen: () => state.open,
    sync: () => refresh(),
    onBoardChanged: () => refresh(false, true),
    handleKeyDown,
    _debugState: () => state,
  };
})();
