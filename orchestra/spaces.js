// 真实空间与工作流节点分离；监控只切换观察目标，不移动主管。
function seatTaken(id) {
  return appState.rooms.some(p => p.room === appState.state.current && p.seat_id === id);
}

async function editSpace(action, room, fields = {}) {
  ++navSeq;
  ++refreshSeq;
  activeKeys.clear();
  clearTimeout(flushTimer);
  stopWalkAnim();
  const data = await api('office_edit', { action, room, edit_revision: appState.state.edit_revision, ...fields });
  ++refreshSeq;
  applyPayload(data);
}

function spaceSelect(label, rows, value) {
  const s = el('select');
  s.setAttribute('aria-label', label);
  for (const [key, name] of rows) s.add(new Option(name, key));
  if (rows.some(([k]) => k === value)) s.value = value;
  return s;
}

function spaceField(label, input) {
  const box = el('label', label);
  box.append(input);
  return box;
}

function spaceInput(value, type = 'text') {
  const n = el('input');
  n.type = type;
  n.value = value;
  if (type === 'text') n.maxLength = 30;
  return n;
}

function openMonitor(key = 'public', employee = '', tab = '工位') {
  if (!appState.state) return;
  const dlg = $('officeDialog');
  let chosen = '', placing = null, saving = false, reading = false, preview = null;
  const stage = el('div', '', 'urban-stage camera-stage');
  const panel = el('aside', '', 'camera-panel');
  const tools = el('div', '', 'camera-tools');
  const status = el('span', '', 'camera-status');
  const tabs = el('div', '', 'seg-group');
  const fold = button('', () => expand(panel.hidden));
  fold.id = 'cameraFold';
  panel.id = 'cameraSettings';
  fold.setAttribute('aria-controls',panel.id);
  function expand(show) {
    panel.hidden = !show;
    stage.classList.toggle('wide',!show);
    fold.textContent = show ? '收起侧栏 ›' : '‹ 展开侧栏';
    fold.setAttribute('aria-expanded',String(show));
  }
  expand(true);
  const st = () => appState.state;
  const space = () => st().spaces[key];
  const people = () => appState.rooms.filter(p => p.room === key);
  const items = () => space().layout.items;
  const roster = () => Object.entries(st().spaces).map(([id,r]) => [id,r.name]);
  const select = spaceSelect('监控房间', roster(), key);
  const labels = ['工位','互动','装修','建房'];
  const tabBtns = labels.map(t => button(t, () => { tab = t; chosen = ''; expand(true); controls(); }));
  tabs.append(...tabBtns);
  select.onchange = () => { key = select.value; chosen = ''; controls(); paint(); };
  showDialog('房间监控', body => {
    const top = el('div', '', 'camera-top');
    top.append(select, status, tabs, fold);
    panel.append(tools);
    body.append(top, stage, panel);
  });
  dlg.classList.add('monitor');

  async function save(action, fields = {}) {
    if (saving) return;
    saving = true;
    const parent = space().parent;
    try {
      await editSpace(action, key, fields);
      if (!stage.isConnected || !dlg.open) return;
      if (action === 'build') {
        key = Object.keys(st().spaces).find(k => st().spaces[k].name === fields.name);
        tab = '装修';
      } else if (action === 'demolish') key = parent;
      if (['remove','build','demolish'].includes(action)) chosen = '';
      if (action === 'add') chosen = items().filter(i => !i.paired).at(-1).id;
      select.replaceChildren(...roster().map(([k,n]) => new Option(n,k)));
      select.value = key;
      paint(); controls(); notify('已保存');
    } finally { saving = false; }
  }

  function hit(item) {
    if (placing || preview || panel.hidden) return;
    chosen = item.paired || item.id;
    if (tab !== '工位' || !items().find(i => i.id === chosen)?.work) tab = '装修';
    controls();
  }
  function paint() {
    const staff = people();
    status.textContent = preview ? '◉ 装修预览 · 尚未应用' : '● 实时 · ' + staff.length + ' 人 / ' + staff.filter(p => p.busy).length + ' 工作中';
    UrbanOfficeScene.render(stage, {
      layout: preview?.layout || space().layout, actor: {...st().actor, looks: appState.outfit?.looks},
      hideActor: key !== st().current, staff, unread: appState.unread,
      tasks_active: appState.tasksActive, tasks_total: appState.tasksTotal, computer_mode: computerMode(),
    }, { light: effectiveLight(), mode: 'iso',
      onStaffClick: p => { if (!preview) { expand(true); employee = p.id; tab = '互动'; controls(); } },
      callbacks: {onClickItem: hit, onContextItem: hit},
    });
    stage.querySelector('svg').setAttribute('aria-label', space().name);
    const list = tools.querySelector('.live-people');
    if (list) list.replaceChildren(...staff.map(p => {
      const place = items().find(i => i.id === p.facility);
      return button(p.name + ' · ' + (p.busy ? (place?.label || '无空位') + ' · ' + (p.activity || '工作中') : p.activity || '空闲'), () => {
        employee = p.id; tab = '互动'; controls();
      });
    }));
  }

  stage.addEventListener('click', e => {
    if (!placing || saving) return;
    e.stopPropagation();
    const svg = stage.querySelector('svg');
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
    const [x,y] = UrbanOfficeScene.unprojectIso(p.x, p.y);
    const {action, ...fields} = placing;
    save(action, {...fields, x, y}).catch(err => notify(err.message));
  }, true);

  function controls() {
    if (preview) { preview = null; paint(); }
    panel.scrollTop = 0;
    placing = null;
    stage.classList.remove('placing');
    tools.replaceChildren();
    tabBtns.forEach((b,i) => b.setAttribute('aria-pressed', String(labels[i] === tab)));
    const list = el('div', '', 'live-people');
    if (tab === '工位' || tab === '互动') {
      if (!appState.rooms.length) { tools.append(el('p','请先在工作台添加员工')); return; }
      const who = spaceSelect('员工', appState.rooms.map(p => [p.id,p.name]), employee || people()[0]?.id);
      employee = who.value;
      who.onchange = () => { employee = who.value; chosen = ''; controls(); };
      const person = appState.rooms.find(p => p.id === employee);
      const home = st().spaces[person.home];
      const fixed = home.layout.items.find(i => i.id === person.fixed);
      tools.append(spaceField('员工', who), el('div', '工作地点 · ' + home.name + ' / ' + (fixed?.label || '自动选位'), 'current-post'));
      if (tab === '工位') {
        const rows = items().filter(i => i.work).map(i => {
          const owner = appState.rooms.find(p => p.home === key && p.fixed === i.id);
          return [i.id, i.label + (owner ? ' · ' + owner.name : '')];
        });
        rows.unshift(['','自动选择空闲设施']);
        const facility = spaceSelect('工作设施', rows, chosen || (person.home === key ? person.fixed : ''));
        facility.onchange = () => { chosen = facility.value; };
        tools.append(spaceField('指定到 ' + space().name, facility),
          button('保存工作地点', () => save('assign',{employee, facility:facility.value}), 'primary'),
          button('恢复公共办公室自动选位', () => save('release',{employee})));
      } else {
        tools.append(button('邀请到此房间', async () => {
          await save('invite',{employee});
          if (person.busy) notify('工作结束后到场');
        }), button('返回工作地点', () => save('dismiss',{employee})),
        button('同室对话与群发', () => roomChat(key, employee), 'primary'));
      }
      tools.append(el('strong','在场员工'), list);
      paint();
      return;
    }
    if (tab === '建房') {
      const name = spaceInput('');
      const preset = spaceSelect('房型', [['empty','空房间'],['shared','开放办公区 · 9 台电脑'],['lounge','休息室']]);
      const width = spaceInput(10,'number'), depth = spaceInput(8,'number');
      width.max = 24; depth.max = 20;
      preset.onchange = () => {
        const shared = preset.value === 'shared';
        width.value = shared ? 16 : 10; depth.value = shared ? 12 : 8;
        width.min = shared ? 16 : 6; depth.min = shared ? 12 : 5;
      };
      preset.onchange();
      const size = el('div','','camera-size');
      size.append(spaceField('宽度（米）',width),spaceField('纵深（米）',depth));
      tools.append(el('strong','从 ' + space().name + ' 接出新房间'), spaceField('新房间名称', name), spaceField('房型', preset), size,
        button('创建并连接', () => save('build',{name:name.value.trim(),preset:preset.value,width:width.valueAsNumber,depth:depth.valueAsNumber}), 'primary'));
      for (const [id,row] of Object.entries(st().spaces)) {
        if (row.parent === key || space().parent === id) tools.append(button('↔ ' + row.name, () => { select.value=id; select.onchange(); }));
      }
      if (!['director','public'].includes(key)) tools.append(button('拆除此房间', e => {
        if (e.currentTarget.textContent === '确认拆除并清空家具') return save('demolish');
        e.currentTarget.textContent = '确认拆除并清空家具';
      }, 'danger'));
      return;
    }
    const lit = space().layout.main_light !== false;
    const lighting = button(lit ? '关闭主灯' : '打开主灯', () => save('light',{on:!lit}));
    const actions = el('div','','camera-size');
    actions.append(button('AI 装修',design,'primary'),lighting);
    tools.append(actions,el('div',space().name + ' · ' + space().layout.room_w_m+' × '+space().layout.room_d_m+' 米','current-post'));
    const kind = spaceSelect('新增家具', Object.entries(appState.furniture));
    const rotation = spaceSelect('朝向', [0,90,180,270].map(n => [String(n), n+'°']));
    function start(fields) {
      placing = {...fields, rot:Number(rotation.value)};
      stage.classList.add('placing');
      tools.replaceChildren(el('strong','点击画面中的落点'), button('取消放置',controls));
    }
    const options = items().filter(i => !i.paired && i.kind in appState.furniture);
    const pick = spaceSelect('编辑家具', [['','选择现有家具'], ...options.map(i => [i.id,i.label])],chosen);
    pick.onchange = () => { chosen = pick.value; controls(); };
    tools.append(spaceField('朝向',rotation),spaceField('新增家具',kind), button('在画面中放置', () => start({action:'add',kind:kind.value}), 'primary'), pick);
    const item = options.find(i => i.id === chosen);
    if (item) {
      rotation.value = String(item.rot || 0);
      const label = spaceInput(item.label), work = spaceInput('', 'checkbox');
      work.checked = !!item.work;
      tools.append(spaceField('家具名称',label),spaceField('是工作设施',work),
        button('保存家具属性',()=>save('properties',{id:item.id,label:label.value,work:work.checked}), 'primary'));
      if (item.id !== 'main_workstation') tools.append(button('移动 / 旋转',()=>start({action:'move',id:item.id})));
      if (key !== 'director' || !item.id.startsWith('main_')) tools.append(button('移除家具',()=>save('remove',{id:item.id}), 'danger'));
    }
    const name = spaceInput(space().name), tint = spaceInput(space().layout.tint || '#46536a','color'), floor = spaceInput(space().layout.floor || '#777e8a','color');
    tools.append(spaceField('房间名称',name),spaceField('墙面',tint),spaceField('地板',floor),
      button('保存房间外观',()=>save('style',{name:name.value.trim(),tint:tint.value,floor:floor.value})));
  }
  async function design() {
    const {canvas} = appState, room = key, edit_revision = st().edit_revision;
    const description = el('textarea');
    description.placeholder = '例如：加两盆绿植和一台饮水机，墙面改成暖色';
    description.maxLength = 1500;
    description.rows = 5;
    const msg = el('div','正在读取模型…','current-post');
    msg.setAttribute('role','status');
    tools.replaceChildren(el('strong','AI 装修 · '+space().name),msg,button('返回装修',controls));
    const valid = () => msg.isConnected && dlg.open && key === room && appState.canvas === canvas && st().edit_revision === edit_revision;
    const catalog = await api('catalog');
    if (!valid()) return;
    const rows = (catalog.rows||[]).filter(p => p.ready && ['api','codex','claude'].includes(p.provider)).map(p => [p.id,p.name+' · '+p.model]);
    const model = spaceSelect('装修模型', [...rows,['demo','离线演示（不调用模型）']],catalog.active);
    const reset = () => { preview=null; result.replaceChildren(); msg.textContent=''; paint(); };
    const result = el('div','','camera-tools');
    const generate = button('生成预览', async () => {
      if (!description.value.trim()) { msg.textContent='请填写装修要求'; return; }
      reset();
      msg.textContent='正在生成方案…';
      model.disabled=description.disabled=true;
      try {
        const data = await api('office_design',{canvas,room,edit_revision,profile:model.value,description:description.value});
        if (!valid()) return;
        preview=data; paint();
        msg.textContent=data.summary;
        result.append(button('应用此方案',async () => {
          if (!valid() || preview !== data || saving) return;
          saving=true;
          try {
            const fresh = await api('office_apply_design',{canvas,room,edit_revision,token:data.token});
            if (canvas !== appState.canvas) return;
            ++refreshSeq;
            applyPayload(fresh);
            if (stage.isConnected && dlg.open) { preview=null; controls(); paint(); notify('已应用装修方案'); }
          } finally { saving=false; }
        },'primary'),button('放弃预览',reset));
      } catch (e) { if (valid()) msg.textContent=e.message; }
      finally { model.disabled=description.disabled=false; }
    },'primary');
    model.onchange=description.oninput=() => { if (preview) reset(); };
    msg.textContent='';
    tools.replaceChildren(el('strong','AI 装修 · '+space().name),spaceField('装修模型',model),spaceField('装修要求',description),generate,msg,result,button('返回装修',controls));
    description.focus();
  }
  controls(); paint();
  const timer = setInterval(async () => {
    if (!dlg.open || !stage.isConnected) { clearInterval(timer); return; }
    if (saving || reading) return;
    reading = true;
    const revision = st().edit_revision;
    try {
      const data = await api('office_get');
      if (!stage.isConnected || !dlg.open || saving || revision !== st().edit_revision) return;
      if (data.canvas !== appState.canvas || data.state.edit_revision !== revision || data.board_revision !== appState.boardRevision) {
        applyPayload(data); openMonitor(st().spaces[key] ? key : 'public',employee,tab); return;
      }
      const changed = JSON.stringify(data.rooms) !== JSON.stringify(appState.rooms);
      appState.rooms = data.rooms;
      if (changed) renderScene();
      paint();
    } catch (err) { status.textContent = '连接中断 · 正在重试'; }
    finally { reading = false; }
  }, 1500);
  dlg.addEventListener('close', () => clearInterval(timer), {once:true});
}

async function roomChat(key, employee, throughDoor=false) {
  const boundCanvas = appState.canvas;
  const g = (await api('board', { canvas: boundCanvas })).board;
  if (boundCanvas !== appState.canvas) return;
  const targets = appState.rooms.filter(p => p.room === key && g.edges.some(e => e.includes('main') && e.includes(p.id)));
  showDialog(appState.state.spaces[key].name + (throughDoor?' · 隔门说话':' · 同室对话'), body => {
    const checks = targets.map(p => {
      const input = spaceInput(p.id,'checkbox'); input.checked = throughDoor || p.id === employee;
      body.append(spaceField(p.name,input)); return input;
    });
    if (!checks.length) body.append(el('p','没有与主管直连的在场员工'));
    else {
      const draft = el('textarea'); draft.placeholder = '向所选员工发送消息';
      body.append(draft,button('发送消息',async () => {
        if (boundCanvas !== appState.canvas) return notify('画布已变更，已停止发送并保留草稿');
        const ids = checks.filter(c => c.checked).map(c => c.value);
        const rawDraft = draft.value;
        const text = rawDraft.trim();
        if (!ids.length || !text) return notify('请选择员工并输入消息');
        await api('queue', {canvas:boundCanvas,source:'main',target:ids[0],revision:g.revision,message:text,...(ids.length>1 ? {batch_targets:ids} : {})});
        if (draft.value === rawDraft && boundCanvas === appState.canvas) draft.value = '';
        notify('已加入任务队列');
      }, 'primary'));
      if (targets.some(p => p.id === employee)) body.append(button('查看单聊记录',()=>openToolDialog('open_chat',employee)));
    }
    if (!throughDoor) body.append(button('返回监控',()=>openMonitor(key,employee,'互动')));
  });
}

// 门和小屋使用相同的就地两级菜单，跨画布操作只放在顶栏入口。
function doorMenu(ev, header = false) {
  const state = appState.state;
  if (!state) return;
  const {spaces,current} = state;
  const menu = $('contextMenu');
  const anchor = (header ? $('spaceDoor') : document.querySelector('#officeStage [data-furniture=main_door]'))?.getBoundingClientRect();
  const x = header ? anchor.left : ev?.clientX || anchor?.right || 12;
  const y = header ? anchor.bottom+6 : ev?.clientY || anchor?.top || 54;
  function show(nodes) {
    menu.replaceChildren(...nodes);
    menu.hidden=false;
    menu.style.left=Math.max(6,Math.min(x,innerWidth-menu.offsetWidth-8))+'px';
    menu.style.top=Math.max(6,Math.min(y,innerHeight-menu.offsetHeight-8))+'px';
    menu.querySelector('button')?.focus({preventScroll:true});
    updateActionHint();
  }
  const act = (label, fn) => button(label, () => { hideContextMenu(); return fn(); });
  function main() {
    const nodes = [act('移动到「门边」', () => performAction(findItem('main_door'),{action:'to_door'}))];
    for (const [id,room] of Object.entries(spaces)) {
      if (room.parent !== current && spaces[current].parent !== id) continue;
      const staff = appState.rooms.filter(p=>p.room===id);
      nodes.push(button(room.name+'（'+staff.length+'人）  ›', () => show([
        button('‹ '+room.name,main),
        act('进入「'+room.name+'」',async () => { await editSpace('enter',id); $('officeStage').focus(); }),
        act('敲门（门内可听见）', async () => {
          const data = await api('office_knock',{room:id});
          notify(data.message);
        }),
        act('对着此门说话', () => roomChat(id,'',true)),
        act('听听门内的动静', () => notify(staff.map(p => p.name+' · '+(p.busy?'正在工作':p.activity||'空闲')).join('，')||'门内很安静')),
      ])));
    }
    nodes.push(button('房间管理  ›', () => show([button('‹ 房间管理',main),
      act('管理房间与连接',()=>openMonitor(current,'','建房')),act('装修当前房间',()=>openMonitor(current,'','装修'))])));
    if (header) {
      for (const c of appState.canvases) if (c.id !== appState.canvas) {
        nodes.push(act('切换画布 · '+c.name,async () => {
          const data=await api('office_select_canvas',{target_canvas:c.id});
          ++refreshSeq; applyPayload(data);
        }));
      }
      nodes.push(act('打开工作台',()=>openWorkflowWindow()));
    }
    show(nodes);
  }
  main();
}

$('spaceDoor').onclick = ev => doorMenu(ev,true);
$('monitorBtn').onclick = () => openMonitor();
