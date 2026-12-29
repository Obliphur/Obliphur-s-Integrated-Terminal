'use strict';
// 排练楼办公室控制器：多楼层建筑剖面、三级缩放、增量刷新、右侧管理面板与 AI 装修。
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
    viewMode: 'daily', // daily | work | cost | alert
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
    draftTask: '',
    designDraft: '',
    designProfile: 'demo',
    pendingApprovalKey: '',
  };

  let root, bar, viewport, world, buildingEl, linksSvg, panelEl, drawerEl, zoomEl, searchResults;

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

  function lodName(sc) {
    if (sc < 0.72) return 'far';
    if (sc < 1.35) return 'mid';
    return 'near';
  }

  function lodLabel(lod) {
    return lod === 'far' ? '远景' : lod === 'mid' ? '中景' : '近景';
  }

  function applyTransform() {
    if (!world || !root) return;
    state.scale = Math.max(0.42, Math.min(2.2, state.scale));
    world.style.transform = `translate(${state.ox}px, ${state.oy}px) scale(${state.scale})`;
    const lod = lodName(state.scale);
    root.dataset.lod = lod;
    root.dataset.mode = state.viewMode;
    const lbl = zoomEl?.querySelector('.rh-zoom-lod');
    if (lbl) lbl.textContent = `${lodLabel(lod)} ${Math.round(state.scale * 100)}%`;
  }

  function fitView() {
    if (!viewport || !buildingEl) return;
    const vw = viewport.clientWidth;
    const vh = viewport.clientHeight;
    const bw = Math.max(buildingEl.offsetWidth + 176, 400);
    const bh = Math.max(buildingEl.offsetHeight + 128, 300);
    if (!vw || !vh) return;
    state.scale = Math.max(0.45, Math.min(1.25, Math.min(vw / bw, vh / bh) * 0.94));
    state.ox = Math.round((vw - bw * state.scale) / 2);
    state.oy = Math.round((vh - bh * state.scale) / 2);
    applyTransform();
  }

  function focusRoom(roomId, zoomTarget = 1.08) {
    const node = buildingEl?.querySelector(`.rh-room[data-room="${CSS.escape(roomId)}"]`);
    if (!node || !viewport) return;
    const nr = node.getBoundingClientRect();
    const wr = world.getBoundingClientRect();
    const cx = (nr.left + nr.width / 2 - wr.left) / state.scale;
    const cy = (nr.top + nr.height / 2 - wr.top) / state.scale;
    state.scale = Math.max(state.scale, zoomTarget);
    state.ox = Math.round(viewport.clientWidth / 2 - cx * state.scale);
    state.oy = Math.round(viewport.clientHeight / 2 - cy * state.scale);
    applyTransform();
  }

  function getRoom(roomId) {
    for (const fl of state.building?.floors || []) {
      const rm = fl.rooms.find(r => r.id === roomId);
      if (rm) return { floor: fl, room: rm };
    }
    return null;
  }

  function getEmp(empId) {
    return (state.live?.employees || []).find(e => e.id === empId) || null;
  }

  function findRoomItems(room) {
    return room?.items || [];
  }

  function applyBuildingPayload(data) {
    state.canvas = data.canvas || canvasId;
    state.building = data.building;
    state.catalog = data.catalog || {};
    state.templates = data.templates || {};
    state.appearanceOptions = data.appearance_options || RehearsalArt.DEFAULT_OPTIONS;
    state.accents = data.accents || ['#7c6ae6', '#4a9eff', '#38b28c', '#d99b38', '#d46a84', '#6b8299'];
    state.live = data.live;
    state.loaded = true;
    renderToolbarCounts();
    renderBuilding(false);
    renderLiveLayer();
    if (state.drawerOpen) renderDrawer();
    if (state.selected) renderPanel(true);
  }

  async function loadBuilding() {
    if (state.loading) return;
    state.loading = true;
    const cur = canvasId;
    try {
      const data = await api('office_building', { canvas: cur });
      if (cur !== canvasId) return;
      applyBuildingPayload(data);
    } catch (err) {
      notify(err.message || '无法加载排练楼');
    } finally {
      state.loading = false;
    }
  }

  async function fetchLive() {
    if (!state.open || !state.loaded || state.loading) return;
    const cur = canvasId;
    try {
      const live = await api('office_live', { canvas: cur });
      if (cur !== canvasId) return;
      if (state.building && live.edit_revision !== state.building.edit_revision) {
        return loadBuilding();
      }
      state.live = live;
      renderToolbarCounts();
      renderLiveLayer();
      if (state.drawerOpen) renderDrawer();
      if (state.selected && state.selected.type === 'emp') refreshEmpPanelLive();
    } catch {
      // 轮询失败保持当前视图不打扰
    }
  }

  async function editBuilding(action, fields = {}) {
    if (!state.building) return;
    const data = await api('office_edit', {
      canvas: canvasId,
      action,
      edit_revision: state.building.edit_revision,
      ...fields,
    });
    if (data.canvas && data.canvas !== canvasId) return;
    if (state.preview && fields.room_id === state.preview.room_id) state.preview = null;
    applyBuildingPayload(data);
  }

  function initDOM() {
    root = document.getElementById('rehearsal');
    if (!root) return;
    root.replaceChildren();

    bar = h('div', '', 'rh-bar');
    bar.append(h('span', '排练楼', 'rh-title'));

    const modeSeg = h('div', '', 'rh-seg');
    modeSeg.setAttribute('role', 'group');
    modeSeg.setAttribute('aria-label', '观察模式');
    const modes = [['daily', '日常'], ['work', '工作'], ['cost', '消耗'], ['alert', '异常']];
    for (const [key, label] of modes) {
      const b = btn(label, () => {
        state.viewMode = key;
        modeSeg.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.mode === key)));
        applyTransform();
        renderLiveLayer();
      });
      b.dataset.mode = key;
      b.setAttribute('aria-pressed', String(state.viewMode === key));
      modeSeg.append(b);
    }
    bar.append(modeSeg);

    const searchWrap = h('div', '', 'rh-search-wrap');
    const searchInput = h('input', '', 'rh-search');
    searchInput.type = 'search';
    searchInput.placeholder = '搜索员工或房间…';
    searchInput.setAttribute('aria-label', '搜索员工或房间');
    searchResults = h('div', '', 'rh-search-results');
    searchResults.hidden = true;
    searchInput.addEventListener('input', () => {
      state.searchQuery = searchInput.value.trim();
      renderSearchResults();
    });
    searchInput.addEventListener('focus', renderSearchResults);
    searchInput.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') {
        const first = searchResults.querySelector('button');
        if (first) first.click();
      } else if (ev.key === 'Escape') {
        searchResults.hidden = true;
      }
    });
    document.addEventListener('click', ev => {
      if (!searchWrap.contains(ev.target)) searchResults.hidden = true;
    });
    searchWrap.append(searchInput, searchResults);
    bar.append(searchWrap);

    const actions = h('div', '', 'rh-actions');
    const attnBtn = btn('待处理 0', jumpNextAttention, 'rh-btn warn');
    attnBtn.id = 'rhAttnBtn';
    attnBtn.hidden = true;
    const unBtn = btn('未入驻 0', () => {
      state.drawerOpen = !state.drawerOpen;
      drawerEl.hidden = !state.drawerOpen;
      if (state.drawerOpen) renderDrawer();
    }, 'rh-btn');
    unBtn.id = 'rhUnassignedBtn';
    const editBtn = btn('编辑布局', () => {
      state.editMode = !state.editMode;
      editBtn.classList.toggle('active', state.editMode);
      editBtn.textContent = state.editMode ? '完成编辑' : '编辑布局';
      renderBuilding(true);
      renderLiveLayer();
    }, 'rh-btn');
    editBtn.id = 'rhEditBtn';
    const backBtn = btn('返回画布', () => setOpen(false), 'rh-btn');
    actions.append(attnBtn, unBtn, editBtn, backBtn);
    bar.append(actions);

    const body = h('div', '', 'rh-body');
    viewport = h('div', '', 'rh-viewport');
    world = h('div', '', 'rh-world');
    buildingEl = h('div', '', 'rh-building');
    linksSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    linksSvg.setAttribute('class', 'rh-links-svg');
    world.append(buildingEl, linksSvg);
    viewport.append(world);

    // 拖拽平移与滚轮缩放
    let pan = null;
    viewport.addEventListener('pointerdown', ev => {
      if (ev.button !== 0 || ev.target.closest('.rh-actor, .rh-room-edit-bar, button, input, select')) return;
      pan = { x: ev.clientX, y: ev.clientY, ox: state.ox, oy: state.oy, moved: false };
      viewport.classList.add('panning');
    });
    window.addEventListener('pointermove', ev => {
      if (!pan) return;
      const dx = ev.clientX - pan.x;
      const dy = ev.clientY - pan.y;
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) pan.moved = true;
      state.ox = pan.ox + dx;
      state.oy = pan.oy + dy;
      applyTransform();
    });
    window.addEventListener('pointerup', () => {
      if (pan) {
        viewport.classList.remove('panning');
        pan = null;
      }
    });
    viewport.addEventListener('wheel', ev => {
      ev.preventDefault();
      const rect = viewport.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const my = ev.clientY - rect.top;
      const wx = (mx - state.ox) / state.scale;
      const wy = (my - state.oy) / state.scale;
      const factor = ev.deltaY < 0 ? 1.12 : 0.89;
      const next = Math.max(0.42, Math.min(2.2, state.scale * factor));
      state.scale = next;
      state.ox = mx - wx * next;
      state.oy = my - wy * next;
      applyTransform();
    }, { passive: false });

    zoomEl = h('div', '', 'rh-zoom');
    zoomEl.append(
      btn('−', () => { state.scale *= 0.82; applyTransform(); }),
      btn('适合窗口', fitView),
      h('span', '中景 100%', 'rh-zoom-lod'),
      btn('＋', () => { state.scale *= 1.22; applyTransform(); }),
    );
    viewport.append(zoomEl);

    drawerEl = h('aside', '', 'rh-drawer');
    drawerEl.hidden = true;
    viewport.append(drawerEl);

    panelEl = h('aside', '', 'rh-panel');
    panelEl.hidden = true;
    body.append(viewport, panelEl);

    root.append(bar, body);
    applyTransform();
  }

  function renderToolbarCounts() {
    if (!root) return;
    const attnBtn = document.getElementById('rhAttnBtn');
    const attnCount = state.live?.attention_count || 0;
    if (attnBtn) {
      attnBtn.hidden = attnCount === 0;
      attnBtn.textContent = '待处理 ' + attnCount;
    }
    const unBtn = document.getElementById('rhUnassignedBtn');
    const unCount = state.live?.unassigned_ids?.length || 0;
    if (unBtn) {
      unBtn.hidden = unCount === 0 && !state.drawerOpen;
      unBtn.textContent = unCount ? '未入驻 ' + unCount : '未入驻';
    }
  }

  function renderSearchResults() {
    const q = state.searchQuery.toLowerCase();
    if (!q || !state.building) {
      searchResults.hidden = true;
      return;
    }
    const hits = [];
    for (const fl of state.building.floors) {
      for (const rm of fl.rooms) {
        if (rm.name.toLowerCase().includes(q)) {
          hits.push({ label: rm.name, meta: fl.label + ' · 房间', action: () => { selectRoom(rm.id); focusRoom(rm.id, 1.12); } });
        }
      }
    }
    for (const emp of state.live?.employees || []) {
      if (emp.name.toLowerCase().includes(q) || (emp.task_title || '').toLowerCase().includes(q)) {
        const rmInfo = emp.room_id ? getRoom(emp.room_id)?.room.name : '未入驻';
        hits.push({
          label: emp.name,
          meta: rmInfo + ' · ' + (emp.attention_label || emp.work_label),
          action: () => {
            selectEmp(emp.id);
            if (emp.room_id) focusRoom(emp.room_id, 1.25);
          },
        });
      }
    }
    searchResults.replaceChildren();
    if (!hits.length) {
      searchResults.append(h('div', '没有匹配的结果', 'rh-muted'));
    } else {
      for (const hit of hits.slice(0, 12)) {
        const row = btn('', () => { searchResults.hidden = true; hit.action(); }, 'rh-search-item');
        row.append(h('span', hit.label), h('small', hit.meta, 'rh-muted'));
        searchResults.append(row);
      }
    }
    searchResults.hidden = false;
  }

  function jumpNextAttention() {
    const items = state.live?.attention_items || [];
    if (!items.length) return;
    const item = items[state.attnCursor % items.length];
    state.attnCursor++;
    selectEmp(item.employee_id);
    const emp = getEmp(item.employee_id);
    if (emp?.room_id) focusRoom(emp.room_id, 1.22);
    else notify('「' + (emp?.name || item.employee_id) + '」尚未入驻房间，已在右侧打开详情');
  }

  function selectEmp(empId) {
    state.selected = { type: 'emp', id: empId };
    state.panelSig = '';
    panelEl.hidden = false;
    highlightSelection();
    renderPanel(true);
  }

  function selectRoom(roomId) {
    state.selected = { type: 'room', id: roomId };
    state.panelSig = '';
    panelEl.hidden = false;
    highlightSelection();
    renderPanel(true);
  }

  function closePanel() {
    state.selected = null;
    state.preview = null;
    panelEl.hidden = true;
    highlightSelection();
    renderBuilding(false);
    renderLiveLayer();
  }

  function highlightSelection() {
    buildingEl?.querySelectorAll('.rh-room.selected').forEach(el => el.classList.remove('selected'));
    buildingEl?.querySelectorAll('.rh-actor.selected').forEach(el => el.classList.remove('selected'));
    if (!state.selected) return;
    if (state.selected.type === 'room') {
      buildingEl?.querySelector(`.rh-room[data-room="${CSS.escape(state.selected.id)}"]`)?.classList.add('selected');
    } else {
      buildingEl?.querySelector(`.rh-actor[data-emp="${CSS.escape(state.selected.id)}"]`)?.classList.add('selected');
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
    buildingEl.replaceChildren();

    if (state.editMode) {
      buildingEl.append(btn('＋ 在顶部新建楼层', () => editBuilding('add_floor', { position: 'top' }), 'rh-add-floor-btn'));
    }
    buildingEl.append(h('div', '', 'rh-roof'));

    for (const fl of state.building.floors) {
      const row = h('div', '', 'rh-floor-row');
      row.dataset.floor = fl.id;
      const tag = h('div', '', 'rh-floor-tag');
      tag.append(h('span', fl.label));
      if (state.editMode && !fl.rooms.length && state.building.floors.length > 1) {
        tag.append(btn('删', () => editBuilding('remove_floor', { floor_id: fl.id }), 'rh-floor-del'));
      }
      const roomsWrap = h('div', '', 'rh-floor-rooms');
      if (!fl.rooms.length && !state.editMode) {
        roomsWrap.append(h('div', '空楼层（进入编辑布局添加房间）', 'rh-room-empty-hint'));
      }
      for (let idx = 0; idx < fl.rooms.length; idx++) {
        const rawRoom = fl.rooms[idx];
        const previewing = state.preview && state.preview.room_id === rawRoom.id;
        const rm = previewing ? state.preview.room : rawRoom;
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
          stage.append(editBar);
        }

        const sceneHolder = h('div', '', 'rh-scene-holder');
        sceneHolder.style.cssText = 'position:absolute;inset:0;z-index:2;pointer-events:none;';
        stage.append(sceneHolder);

        const actorsHolder = h('div', '', 'rh-actors-holder');
        actorsHolder.style.cssText = 'position:absolute;inset:0;z-index:4;pointer-events:none;';
        stage.append(actorsHolder);

        card.addEventListener('click', ev => {
          if (ev.target.closest('.rh-actor, .rh-room-edit-bar')) return;
          selectRoom(rawRoom.id);
        });
        card.addEventListener('dblclick', ev => {
          if (ev.target.closest('.rh-actor, .rh-room-edit-bar')) return;
          selectRoom(rawRoom.id);
          focusRoom(rawRoom.id, 1.38);
        });

        card.append(head, stage);
        roomsWrap.append(card);
      }

      if (state.editMode) {
        roomsWrap.append(btn('＋ 添加房间', () => openAddRoomDialog(fl.id), 'rh-add-room-slot'));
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

  function renderLiveLayer() {
    if (!buildingEl || !state.building || !state.live) return;
    const summaries = state.live.room_summaries || {};
    const empsByRoom = new Map();
    for (const emp of state.live.employees || []) {
      if (!emp.room_id) continue;
      if (!empsByRoom.has(emp.room_id)) empsByRoom.set(emp.room_id, []);
      empsByRoom.get(emp.room_id).push(emp);
    }
    const appearances = state.building.appearances || {};

    for (const fl of state.building.floors) {
      for (const rawRoom of fl.rooms) {
        const card = buildingEl.querySelector(`.rh-room[data-room="${CSS.escape(rawRoom.id)}"]`);
        if (!card) continue;
        const previewing = state.preview && state.preview.room_id === rawRoom.id;
        const rm = previewing ? state.preview.room : rawRoom;
        const sum = summaries[rawRoom.id] || { count: 0, working: 0, attention: 0, errors: 0, tokens: 0, cost: 0, lit: false, alert: false };
        card.classList.toggle('lit', !!sum.lit);
        card.classList.toggle('alert', !!sum.alert);
        card.classList.toggle('has-attn', sum.attention > 0);

        const statsEl = card.querySelector('.rh-room-stats');
        if (statsEl) {
          statsEl.replaceChildren();
          if (previewing) statsEl.append(h('span', '预览中', 'rh-pill preview'));
          if (state.viewMode === 'cost') {
            statsEl.append(h('span', fmtTokens(sum.tokens) + ' tok', 'rh-pill'));
            if (sum.cost > 0) statsEl.append(h('span', '¥' + sum.cost.toFixed(2), 'rh-pill'));
          } else {
            statsEl.append(h('span', sum.count + ' 人', 'rh-pill'));
            if (sum.working) statsEl.append(h('span', '执行 ' + sum.working, 'rh-pill work'));
            if (sum.errors) statsEl.append(h('span', '异常 ' + sum.errors, 'rh-pill err'));
            else if (sum.attention) statsEl.append(h('span', '待处 ' + sum.attention, 'rh-pill attn'));
          }
        }

        const residents = empsByRoom.get(rawRoom.id) || [];
        const activeFacs = new Set(residents.filter(e => e.busy && e.active_facility).map(e => e.active_facility));
        const sceneHolder = card.querySelector('.rh-scene-holder');
        const sceneSig = JSON.stringify([rm.items, rm.style?.lighting, [...activeFacs].sort()]);
        if (sceneHolder && sceneHolder.dataset.sig !== sceneSig) {
          sceneHolder.dataset.sig = sceneSig;
          sceneHolder.replaceChildren(RehearsalArt.renderRoomSceneSVG(rm, SLOT_W, ROOM_STAGE_H, activeFacs));
        }

        const actorsHolder = card.querySelector('.rh-actors-holder');
        if (!actorsHolder) continue;
        const aliveIds = new Set(residents.map(e => e.id));
        for (const existing of [...actorsHolder.querySelectorAll('.rh-actor')]) {
          if (!aliveIds.has(existing.dataset.emp)) existing.remove();
        }
        for (const emp of residents) {
          let node = actorsHolder.querySelector(`.rh-actor[data-emp="${CSS.escape(emp.id)}"]`);
          const ap = appearances[emp.id];
          const charSig = JSON.stringify([emp.pose, emp.flip, ap || null, emp.color, emp.is_main]);
          if (!node) {
            node = h('div', '', 'rh-actor');
            node.dataset.emp = emp.id;
            node.style.pointerEvents = 'auto';
            node.addEventListener('click', ev => { ev.stopPropagation(); selectEmp(emp.id); });
            node.append(h('div', '', 'rh-actor-art'), h('span', emp.name, 'rh-actor-name'), h('span', '', 'rh-actor-meta'));
            actorsHolder.append(node);
          }
          node.style.left = Math.round(emp.slot_x * SLOT_W) + 'px';
          node.classList.toggle('attn', emp.attention_kind === 'approval' || emp.attention_kind === 'reply');
          node.classList.toggle('err', emp.attention_kind === 'error');
          node.classList.toggle('selected', state.selected?.type === 'emp' && state.selected.id === emp.id);
          const artHolder = node.querySelector('.rh-actor-art');
          if (artHolder.dataset.sig !== charSig) {
            artHolder.dataset.sig = charSig;
            artHolder.replaceChildren(RehearsalArt.renderCharacterSVG(emp, ap, emp.pose, { flip: emp.flip }));
          }
          const nameEl = node.querySelector('.rh-actor-name');
          if (nameEl.textContent !== emp.name) nameEl.textContent = emp.name;
          const metaEl = node.querySelector('.rh-actor-meta');
          let metaText = '';
          if (state.viewMode === 'cost') {
            metaText = fmtTokens(emp.tokens_total) + (emp.cost_est > 0 ? ' · ¥' + emp.cost_est.toFixed(2) : '');
          } else if (emp.attention_label) {
            metaText = emp.attention_label + (emp.elapsed_sec ? ' ' + fmtElapsed(emp.elapsed_sec) : '');
          } else if (emp.busy) {
            metaText = (emp.task_title || emp.work_label).slice(0, 10) + ' ' + fmtElapsed(emp.elapsed_sec);
          } else {
            metaText = emp.work_label;
          }
          metaEl.textContent = metaText;
          metaEl.className = 'rh-actor-meta' + (emp.attention_kind === 'error' ? ' err' : emp.needs_attention ? ' attn' : '');
        }
      }
    }

    renderCausalLinks();
  }

  function renderCausalLinks() {
    if (!linksSvg || !world || !state.live) return;
    linksSvg.replaceChildren();
    if (state.viewMode !== 'alert') return;
    const wr = world.getBoundingClientRect();
    linksSvg.setAttribute('width', String(world.offsetWidth));
    linksSvg.setAttribute('height', String(world.offsetHeight));
    const ns = 'http://www.w3.org/2000/svg';
    const centerOf = empId => {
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
        const mx = (from[0] + to[0]) / 2;
        const my = Math.min(from[1], to[1]) - 42;
        const path = document.createElementNS(ns, 'path');
        path.setAttribute('d', `M ${from[0]} ${from[1]} Q ${mx} ${my} ${to[0]} ${to[1]}`);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', color);
        path.setAttribute('stroke-width', '2.2');
        path.setAttribute('stroke-dasharray', '5 4');
        linksSvg.appendChild(path);
      }
    }
  }

  function renderDrawer() {
    if (!drawerEl || !state.live) return;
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
        const info = h('div', '');
        info.style.minWidth = '0';
        info.append(h('div', emp.name), h('small', emp.attention_label || emp.work_label, 'rh-muted'));
        const sel = h('select', '', 'rh-select');
        sel.style.width = '112px';
        sel.add(new Option('入驻到…', ''));
        for (const [rid, rlabel] of rooms) sel.add(new Option(rlabel, rid));
        sel.addEventListener('change', () => {
          if (!sel.value) return;
          editBuilding('assign_employee', { employee_id: eid, room_id: sel.value }).catch(err => notify(err.message));
        });
        row.addEventListener('click', ev => { if (ev.target.tagName !== 'SELECT') selectEmp(eid); });
        row.append(info, sel);
        list.append(row);
      }
    }
    drawerEl.append(head, list);
  }

  function renderPanel(force = false) {
    if (!panelEl || !state.selected || !state.building || !state.live) return;
    if (state.selected.type === 'emp') renderEmpPanel(state.selected.id, force);
    else renderRoomPanel(state.selected.id, force);
  }

  function refreshEmpPanelLive() {
    const emp = state.selected?.type === 'emp' ? getEmp(state.selected.id) : null;
    if (!emp) return;
    const elapsedEl = panelEl.querySelector('.rh-live-elapsed');
    if (elapsedEl) elapsedEl.textContent = emp.elapsed_sec ? fmtElapsed(emp.elapsed_sec) : '--:--';
    const statusEl = panelEl.querySelector('.rh-live-status');
    if (statusEl) statusEl.textContent = emp.attention_label || emp.work_label;
  }

  function renderEmpPanel(empId, force) {
    const emp = getEmp(empId);
    if (!emp) { closePanel(); return; }
    const rmWrap = emp.room_id ? getRoom(emp.room_id) : null;
    const ap = state.building.appearances?.[empId] || null;
    const sig = JSON.stringify(['emp', empId, emp.room_id, emp.facility_id, emp.task_id, emp.attention_kind, emp.work_state, ap, state.building.edit_revision]);
    if (!force && sig === state.panelSig) return;
    state.panelSig = sig;
    panelEl.replaceChildren();

    const head = h('div', '', 'rh-panel-head');
    const av = h('div', '', 'rh-avatar-lg');
    av.append(RehearsalArt.renderPortraitSVG(emp, ap));
    const titleBox = h('div', '');
    titleBox.style.minWidth = '0';
    titleBox.append(
      h('h3', emp.name),
      h('div', (rmWrap ? rmWrap.room.name : '未入驻') + ' · ' + (emp.attention_label || emp.work_label), 'rh-panel-sub rh-live-status'),
    );
    head.append(av, titleBox, btn('×', closePanel, 'rh-panel-close'));

    const body = h('div', '', 'rh-panel-body');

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
      taskCard.append(h('div', '当前暂无进行中任务', 'rh-muted'));
    }

    const opRow = h('div', '', 'rh-btn-row');
    if (emp.attention_kind === 'approval' && emp.approval_id) {
      opRow.append(btn('核对并审批', () => {
        if (typeof deferred !== 'undefined') deferred.delete(emp.approval_id);
        if (typeof poll === 'function') poll();
      }, 'rh-btn warn'));
    }
    if (emp.task_id && typeof taskDetail === 'function') {
      opRow.append(btn('查看任务', () => taskDetail(emp.task_id), 'rh-btn primary'));
    }
    if (typeof openPanel === 'function') {
      opRow.append(btn('对话', () => openPanel(emp.id), 'rh-btn'));
    }
    taskCard.append(opRow);

    if (!emp.is_main && !emp.busy) {
      const dispatchRow = h('div', '', 'rh-card-row');
      const input = h('input', '', 'rh-input');
      input.placeholder = '直接派发新任务…';
      input.value = state.draftTask;
      input.addEventListener('input', () => { state.draftTask = input.value; });
      const sendBtn = btn('派发', async () => {
        const msg = input.value.trim();
        if (!msg) return;
        await api('queue', { canvas: canvasId, source: 'main', target: emp.id, message: msg, revision: board.revision });
        state.draftTask = '';
        input.value = '';
        notify('已向 ' + emp.name + ' 派发任务');
        if (typeof poll === 'function') poll();
        fetchLive();
      }, 'rh-btn primary sm');
      dispatchRow.append(input, sendBtn);
      taskCard.append(dispatchRow);
    }
    body.append(taskCard);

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
    body.append(secTasks);

    // 工作数据
    const secData = h('details', '', 'rh-sec');
    secData.append(h('summary', '工作数据'));
    const db = h('div', '', 'rh-sec-body');
    db.append(
      h('div', `配置：${emp.profile_name}${emp.model_name ? ' · ' + emp.model_name : ''}`, 'rh-muted'),
      h('div', `调用 ${emp.calls_count} 次 · ${fmtTokens(emp.tokens_total)} tok · 费用 ¥${Number(emp.cost_est || 0).toFixed(4)} · 成果 ${emp.artifacts_count}`),
    );
    if (typeof openMetrics === 'function') db.append(btn('打开完整评价报表', () => openMetrics(), 'rh-btn sm'));
    secData.append(db);
    body.append(secData);

    // 外观与服装
    const secLook = h('details', '', 'rh-sec');
    secLook.append(h('summary', '外观与服装'));
    const lb = h('div', '', 'rh-sec-body');
    const resolved = RehearsalArt.resolveAppearance(emp, ap);
    const draft = { ...resolved };
    const opts = state.appearanceOptions;
    const labelMap = {
      hair_style: ['发型', { short: '短发', bob: '波波头', long: '长发', ponytail: '高马尾', curly: '微卷' }],
      top_style: ['上衣', { shirt: '衬衫', hoodie: '卫衣', blazer: '西装外套', sweater: '毛衣', vest: '马甲' }],
      accessory: ['配饰', { none: '无', round_glasses: '圆框眼镜', square_glasses: '方框眼镜', headphones: '耳机', star_clip: '四芒星发卡', badge: '工牌' }],
      eye_style: ['眼神', { bright: '清亮', focused: '专注', gentle: '温和' }],
    };
    for (const [k, [lbl, map]] of Object.entries(labelMap)) {
      const sel = h('select', '', 'rh-select');
      for (const v of opts[k] || []) sel.add(new Option(map[v] || v, v));
      sel.value = draft[k];
      sel.addEventListener('change', () => { draft[k] = sel.value; });
      const wrap = h('label', lbl, 'rh-label');
      wrap.append(sel);
      lb.append(wrap);
    }
    for (const [k, lbl] of [['hair_color', '发色'], ['top_color', '上衣颜色'], ['bottom_color', '下装颜色']]) {
      const row = h('div', '', 'rh-palette-row');
      for (const hex of opts[k] || []) {
        const sw = h('button', '', 'rh-swatch' + (draft[k] === hex ? ' active' : ''));
        sw.type = 'button';
        sw.style.backgroundColor = hex;
        sw.addEventListener('click', () => {
          draft[k] = hex;
          row.querySelectorAll('.rh-swatch').forEach(x => x.classList.remove('active'));
          sw.classList.add('active');
        });
        row.append(sw);
      }
      const wrap = h('label', lbl, 'rh-label');
      wrap.append(row);
      lb.append(wrap);
    }
    const lookBtns = h('div', '', 'rh-btn-row');
    lookBtns.append(
      btn('保存外观', () => editBuilding('set_appearance', { employee_id: emp.id, appearance: draft }).then(() => notify('已保存外观')), 'rh-btn primary sm'),
      btn('恢复默认', () => editBuilding('set_appearance', { employee_id: emp.id, appearance: null }).then(() => notify('已恢复默认外观')), 'rh-btn sm'),
    );
    lb.append(lookBtns);
    secLook.append(lb);
    body.append(secLook);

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
    const sig = JSON.stringify(['room', roomId, state.building.edit_revision, state.preview?.token, sum]);
    if (!force && sig === state.panelSig) return;
    state.panelSig = sig;
    panelEl.replaceChildren();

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
    const residents = (state.live.employees || []).filter(e => e.room_id === roomId);
    if (!residents.length) resCard.append(h('span', '暂无员工入驻', 'rh-muted'));
    else for (const emp of residents) {
      const item = h('div', '', 'rh-list-item');
      item.style.cursor = 'pointer';
      const info = h('div', '');
      info.append(h('div', emp.name), h('small', emp.attention_label || emp.work_label, 'rh-muted'));
      item.append(info, btn('移出', ev => {
        ev.stopPropagation();
        return editBuilding('unassign_employee', { employee_id: emp.id });
      }, 'rh-btn sm'));
      item.addEventListener('click', () => selectEmp(emp.id));
      resCard.append(item);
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
        btn('应用此方案', async () => {
          const res = await api('office_apply_design', {
            canvas: canvasId, room_id: roomId,
            edit_revision: state.building.edit_revision, token: state.preview.token,
          });
          state.preview = null;
          applyBuildingPayload(res);
          notify('已应用 AI 装修方案');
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
      const data = await api('office_design', {
        canvas: canvasId, room_id: roomId,
        edit_revision: state.building.edit_revision,
        profile: aiModel.value, description: desc,
      });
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
      frow.append(h('span', `${it.label} · 槽${it.slot}`));
      const ops = h('div', '', 'rh-btn-row');
      ops.append(
        btn('←', () => editBuilding('move_item', { room_id: roomId, item_id: it.id, slot: Math.max(0, it.slot - 1) }), 'rh-btn sm'),
        btn('→', () => editBuilding('move_item', { room_id: roomId, item_id: it.id, slot: Math.min(room.slots - it.span, it.slot + 1) }), 'rh-btn sm'),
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
    db.append(g2, btn('保存外观配色', () => editBuilding('update_room', {
      room_id: roomId, wall: wallIn.value, floor: floorIn.value, accent: accIn.value, lighting: lightSel.value,
    }).then(() => notify('已保存房间配色')), 'rh-btn sm'));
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
    rb.append(ln, ls, btn('保存设置', () => editBuilding('update_room', {
      room_id: roomId, name: nameIn.value.trim(), slots: Number(slotIn.value),
    }).then(() => notify('已保存房间设置')), 'rh-btn sm'));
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
          resCount ? `拆除「${room.name}」并将 ${resCount} 名员工退回未入驻列表？` : `确定拆除「${room.name}」？`,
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

  function openAddRoomDialog(floorId) {
    const dlgBody = dialog('添加新房间');
    const nameIn = h('input', ''); nameIn.maxLength = 30; nameIn.placeholder = '例如：开发部门';
    const tplSel = h('select', '');
    for (const [k, v] of Object.entries(state.templates)) {
      tplSel.add(new Option(`${v.label}（${v.default_slots}格）`, k));
    }
    tplSel.value = 'office';
    const slotsIn = h('input', ''); slotsIn.type = 'number'; slotsIn.min = 6; slotsIn.max = 16; slotsIn.value = '10';
    tplSel.addEventListener('change', () => {
      const def = state.templates[tplSel.value]?.default_slots;
      if (def) slotsIn.value = String(def);
    });
    const accIn = h('input', ''); accIn.type = 'color'; accIn.value = state.accents[Math.floor(Math.random() * state.accents.length)] || '#4a9eff';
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
        await editBuilding('add_room', {
          floor_id: floorId, name, template: tplSel.value,
          slots: Number(slotsIn.value), accent: accIn.value,
        });
        $('tools').close();
        notify('已创建房间「' + name + '」');
      }, 'primary'),
    );
    dlgBody.append(l1, l2, l3, l4, foot);
    nameIn.focus();
  }

  function setOpen(flag) {
    if (!root) initDOM();
    if (!root) return;
    state.open = !!flag;
    document.body.classList.toggle('rehearsal-open', state.open);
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
      if (!state.loaded || state.canvas !== canvasId) {
        state.preview = null;
        state.selected = null;
        loadBuilding().then(() => setTimeout(fitView, 40));
      } else {
        fetchLive();
        setTimeout(fitView, 30);
      }
      if (!state.liveTimer) state.liveTimer = setInterval(fetchLive, 2500);
    } else {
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
    sync: () => { if (state.open) fetchLive(); },
    onBoardChanged: () => { if (state.open) loadBuilding(); },
    _debugState: () => state,
  };
})();
