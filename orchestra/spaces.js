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
  let chosen = '', placing = null, saving = false, reading = false;
  const stage = el('div', '', 'urban-stage camera-stage');
  const panel = el('aside', '', 'camera-panel');
  const tools = el('div', '', 'camera-tools');
  const status = el('span', '', 'camera-status');
  const tabs = el('div', '', 'seg-group');
  const st = () => appState.state;
  const space = () => st().spaces[key];
  const people = () => appState.rooms.filter(p => p.room === key);
  const items = () => space().layout.items;
  const roster = () => Object.entries(st().spaces).map(([id,r]) => [id,r.name]);
  const select = spaceSelect('监控房间', roster(), key);
  const labels = ['工位','互动','装修','建房'];
  const tabBtns = labels.map(t => button(t, () => { tab = t; chosen = ''; controls(); }));
  tabs.append(...tabBtns);
  select.onchange = () => { key = select.value; chosen = ''; controls(); paint(); };
  showDialog('房间监控', body => {
    const top = el('div', '', 'camera-top');
    top.append(select, status, tabs);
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
    if (placing) return;
    chosen = item.paired || item.id;
    if (tab !== '工位' || !items().find(i => i.id === chosen)?.work) tab = '装修';
    controls();
  }
  function paint() {
    const staff = people();
    status.textContent = '● 实时 · ' + staff.length + ' 人 / ' + staff.filter(p => p.busy).length + ' 工作中';
    UrbanOfficeScene.render(stage, {
      layout: space().layout, actor: {...st().actor, looks: appState.outfit?.looks},
      hideActor: key !== st().current, staff, unread: appState.unread,
      tasks_active: appState.tasksActive, tasks_total: appState.tasksTotal, computer_mode: computerMode(),
    }, { light: effectiveLight(), mode: 'iso',
      onStaffClick: p => { employee = p.id; tab = '互动'; controls(); },
      callbacks: {onClickItem: hit, onContextItem: hit},
    });
    stage.querySelector('svg').setAttribute('aria-label', space().name);
    const list = tools.querySelector('.live-people');
    if (list) list.replaceChildren(...staff.map(p => {
      const place = items().find(i => i.id === p.facility);
      return button(p.name + ' · ' + (p.busy ? (place?.label || '无空位') + ' · ' + (p.activity || '工作中') : '空闲'), () => {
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
      tools.append(el('strong','从 ' + space().name + ' 接出新房间'), spaceField('新房间名称', name), spaceField('房型', preset),
        button('创建并连接', () => save('build',{name:name.value.trim(),preset:preset.value}), 'primary'));
      for (const [id,row] of Object.entries(st().spaces)) {
        if (row.parent === key || space().parent === id) tools.append(button('↔ ' + row.name, () => { select.value=id; select.onchange(); }));
      }
      if (!['director','public'].includes(key)) tools.append(button('拆除此房间', e => {
        if (e.currentTarget.textContent === '确认拆除并清空家具') return save('demolish');
        e.currentTarget.textContent = '确认拆除并清空家具';
      }, 'danger'));
      return;
    }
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

async function roomChat(key, employee) {
  const g = (await api('board')).board;
  const targets = appState.rooms.filter(p => p.room === key && g.edges.some(e => e.includes('main') && e.includes(p.id)));
  showDialog(appState.state.spaces[key].name + ' · 同室对话', body => {
    const checks = targets.map(p => {
      const input = spaceInput(p.id,'checkbox'); input.checked = p.id === employee;
      body.append(spaceField(p.name,input)); return input;
    });
    if (!checks.length) body.append(el('p','没有与主管直连的在场员工'));
    else {
      const draft = el('textarea'); draft.placeholder = '向所选员工发送消息';
      body.append(draft,button('发送消息',async () => {
        const ids = checks.filter(c => c.checked).map(c => c.value);
        if (!ids.length || !draft.value.trim()) return notify('请选择员工并输入消息');
        await api('queue', {source:'main',target:ids[0],revision:g.revision,message:draft.value.trim(),...(ids.length>1 ? {batch_targets:ids} : {})});
        draft.value = ''; notify('已加入任务队列');
      }, 'primary'));
      if (targets.some(p => p.id === employee)) body.append(button('查看单聊记录',()=>openToolDialog('open_chat',employee)));
    }
    body.append(button('返回监控',()=>openMonitor(key,employee,'互动')));
  });
}

$('spaceDoor').onclick = () => openToolDialog('select_office').catch(e => notify(e.message));
$('monitorBtn').onclick = () => openMonitor();
