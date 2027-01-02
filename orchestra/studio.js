'use strict';
const policies={silent:'静默执行',auto:'自主判断',always:'始终回复',receive:'仅接收'};
const options=(obj,value)=>Object.entries(obj).map(([k,v])=>new Option(v,k,false,k===value));
const opts=(id,obj,v)=>$(id).replaceChildren(...options(obj,v));
const value=id=>$(id).value.trim();
const fail=e=>notify(e.message);
let jobs=[],front=5,otherPending=[];
const ctxNames={separate:'按发送方',shared:'员工共享',task:'按任务',none:'无记忆'};
// 三种范围复用同一份控件。显示有效值与写入覆盖分开，混合选择只提交改动。
const autoTemplate=$('roomAuto').cloneNode(true);
let roomAutoEditor,systemDefaults={};
function systemSettings(previous){
 const box=$('systemSettings');box.hidden=!previous;box.open=false;
 if(!previous)return;
 systemDefaults=previous;
 const editor=autoEditor([previous],true,true);
 box.replaceChildren(el('summary','全部画布 · 执行与压缩默认值'),editor.panel,button('保存全局默认值',async()=>{
  if(!editor.valid())return;
  const values=editor.apply({});
  const next=await api('system_defaults',{previous,values});
  if(editor.panel.isConnected)systemSettings(next);
  notify('全局默认值已更新')
 }))
}
function autoEditor(rows,canvasScope=false,globalScope=false){
 const panel=autoTemplate.cloneNode(true),fields=[],batch=rows.length>1;
 const resetLabel=globalScope?'恢复初始值':canvasScope?'恢复系统默认':'全部恢复继承';
 let ready=false;
 function dependencies(){
  const byKey=Object.fromEntries(fields.map(f=>[f.c.name,f]));
  const compact=byKey.auto_compact.c;
  byKey.compact_percent.hide(!compact.checked&&!compact.indeterminate);
  const cool=byKey.cooldown_reset.c;
  for(const key of ['cooldown_minutes','cooldown_cycles'])byKey[key].hide(!cool.checked&&!cool.indeterminate);
  if(globalScope)return;
  byKey.auto_memory_minutes.hide(byKey.auto_work_memory.c.dataset.on==='0'&&byKey.auto_persona_memory.c.dataset.on==='0');
  byKey.auto_clear_minutes.hide(byKey.auto_clear.c.dataset.on==='0')
 }
 if(canvasScope)panel.id=globalScope?'globalAuto':'canvasAuto';
 for(const c of panel.querySelectorAll('[name]')){
  const key=c.name,numeric=c.type==='number',toggle=c.type==='button';
  if(globalScope&&key!=='auto_compact'&&key.startsWith('auto_')){c.closest('div').remove();continue}
  const label=toggle?c.textContent:c.closest('label').textContent;
  const system=numeric?c.valueAsNumber:!!c.checked;
  const globalBase=globalScope?system:systemDefaults[key]??system;
  const base=canvasScope?globalBase:board.auto_defaults?.[key]??globalBase;
  const values=rows.map(r=>r[key]??base),mixed=values.some(v=>v!==values[0]);
  if(canvasScope)c.id=(globalScope?'global':'canvas')+c.id[0].toUpperCase()+c.id.slice(1);
  const source=batch?el('select','','autoSource'):button('↶',()=>change('inherit',base),'restoreField');
  source.dataset.field=key;
  if(batch){
   source.setAttribute('aria-label',label+' · 来源');
   source.add(new Option('不修改','keep'));
   source.add(new Option('继承画布','inherit'));
   source.add(new Option('单独设置','set'))
  }else{
   source.title=globalScope?'恢复初始值':canvasScope?'恢复系统默认':'恢复继承';
   source.setAttribute('aria-label',label+' · '+source.title)
  }
  c.closest('div').append(source);
  function display(v){
   if(numeric){c.required=v!==null;c.value=v??'';c.placeholder='不同'}
   else if(toggle){
    c.dataset.on=v===null?'':v?'1':'0';c.classList.toggle('on',!!v);
    c.setAttribute('aria-pressed',v===null?'mixed':String(v));
    c.textContent=label+'：'+(v===null?'不同':v?'开':'关')
   }else{c.indeterminate=v===null;c.checked=!!v}
  }
  let lastValid;
  function change(mode,v){
   source.value=mode;
   if(v!==undefined)display(v);
   if(numeric&&c.validity.valid)lastValid=[mode,c.value===''?null:c.valueAsNumber];
   if(batch)source.classList.toggle('override',mode==='set');
   else source.hidden=mode!=='set';
   if(!numeric&&ready)dependencies();
   if(panel.isConnected&&!canvasScope&&!batch)updateRoomBadges()
  }
  if(batch)source.onchange=()=>{
   if(source.value==='keep')change('keep',mixed?null:values[0]);
   else if(source.value==='inherit')change('inherit',base);
   else change('set',mixed?base:values[0])
  };
  if(toggle)c.onclick=()=>change('set',c.dataset.on!=='1');
  else c.oninput=()=>{if(numeric)c.required=true;change('set')};
  fields.push({c,hide(hidden){
   // 收起时只撤回未输入完整的数字，正常覆盖值原样保留。
   if(hidden&&!c.validity.valid&&lastValid)change(...lastValid);
   c.closest('div').hidden=hidden
  },reset:()=>change('inherit',base),apply(target){
   if(source.value==='inherit')delete target[key];
   if(source.value==='set')target[key]=numeric?c.valueAsNumber:toggle?c.dataset.on==='1':c.checked
  }});
  change(batch?'keep':key in rows[0]?'set':'inherit',mixed?null:values[0])
 }
 ready=true;dependencies();
 panel.append(button(resetLabel,()=>fields.forEach(f=>f.reset()),'resetAuto'));
 return {panel,apply(target){for(const f of fields)f.apply(target);return target},valid(){
  for(const {c} of fields)if(!c.checkValidity()){
   for(let d=c.parentElement;d;d=d.parentElement)if(d.tagName==='DETAILS')d.open=true;
   c.reportValidity();return false
  }
  return true
 }}
}
// 浏览器聚焦无效字段之前，先展开它所在的所有折叠层。
function revealRoomField(field){
 for(let d=field.closest('details');d;d=d.parentElement.closest('details'))d.open=true
}
$('roomForm').addEventListener('invalid',e=>revealRoomField(e.target),true);
function editRoomAuto(rows){
 const batch=rows.length>1;
 roomAutoEditor=autoEditor(rows);
 $('roomAuto').replaceWith(roomAutoEditor.panel);
 $('roomForm').inert=false;
 $('roomForm').noValidate=batch;
 $('roomAdvanced').open=batch;
 for(const n of $('roomForm').querySelectorAll('.roomCore,#memoryNotes,#roomAdvanced>summary,#roomAdvanced>details:not(#secMemory)'))n.hidden=batch;
 $('room').querySelector('h2').textContent=batch?'批量自动策略 · '+rows.length+' 名员工':'员工属性';
 $('secMemory').querySelector('summary span').textContent=batch?'自动策略':'执行策略与记忆';
 $('secMemory').open=batch;
 if(batch){
  $('badgeMemory').textContent='仅应用改动项';
  const label=el('label','文件权限'),select=el('select');
  select.id='batchLevel';
  select.add(new Option('保持各自权限','keep'));
  for(const opt of $('level').options)select.add(new Option(opt.value==='inherit'?'跟随工作区':opt.text,opt.value));
  const count=rows.filter(r=>r.mode==='native').length;
  if(count)label.append('（跳过 '+count+' 名原生员工）');
  select.disabled=count===rows.length;
  label.append(select);roomAutoEditor.panel.prepend(label);
  const apply=roomAutoEditor.apply;
  roomAutoEditor.apply=r=>{
   apply(r);
   if(select.value!=='keep'&&r.mode!=='native')applyLevel(r,select.value);
   return r
  }
 }
}
function renderMemoryJob(job,reason='',pending='',overdue=false){
 const hint=$('memoryJobHint'),cancelBtn=$('cancelMemoryJob');
 if(!hint||!cancelBtn)return;
 const state=job?.status;
 cancelBtn.hidden=!['等待中','已暂停','失败','已停用'].includes(state);
 let text=reason;
 if(!text&&state==='已完成')text='上次整理已完成';
 if(!text&&(state==='已暂停'||state==='已停用'))text='自动整理'+state+(job.error?'：'+job.error:'');
 if(!text&&state==='待完工')text='等待任务完成后重新计时';
 if(!text&&state==='更新中')text='正在整理记忆…';
 if(!text&&state==='失败')text='上次整理失败：'+(job.error||'');
 if(!text&&state==='等待中'){
  const seconds=Math.ceil(job.run_at-Date.now()/1000);
  const when=seconds<=0?'空闲后':seconds<60?seconds+' 秒后':'约 '+Math.ceil(seconds/60)+' 分钟后';
  text=job.error?'上次整理失败，'+when+'重试':when+'自动整理'
 }
 if(pending){
  const labels=pending.split(',').map(s=>s==='work'?'工作':'个性').join('、');
  text+=(text?'。':'')+(overdue?'自动清空已到期，':'自动清空')+'等待'+labels+'记忆保存'
 }
 hint.textContent=text
}
function updateRoomBadges(){
 const r=roomAutoEditor.room;
 if(!r)return;
 const highlights=$('roomHighlights'),items=[];
 function highlight(id,text,danger=false){
  const chip=button(text,()=>{
   const field=$(id);revealRoomField(field);field.focus();field.scrollIntoView({block:'center'})
  },danger?'danger':'');
  chip.setAttribute('aria-controls',id);items.push(chip)
 }
 const mode=value('mode'),level=value('level'),groups=memberZones(r);
 const scope=fileAccess(board,applyLevel({...r,mode},level));
 const folders=board.areas?[...new Set(groups.flatMap(a=>a.folders))]:r.workspace?[r.workspace]:[];
 const active=mode==='controlled',full=scope.level===5;
 const access=active?$('level').selectedOptions[0].text:$('mode').selectedOptions[0].text;
 $('badgeExec').textContent=access;
 if(!active||level!=='inherit'||groups.length){
  const empty=active&&!full&&level!=='0'&&!folders.length;
  highlight(active?'level':'mode',access+(empty?' · 未绑定目录':''),full)
 }
 if(folders.length){
  const count=folders.length>1?' 等 '+folders.length+' 个目录':'';
  highlight(active?'level':'mode',(scope.folders.length?'目录：':'未启用的目录：')+folders[0]+count)
 }
 if(!$('bridge').checked)highlight('bridge','不查询 OIT 课程和进度');
 const backup=value('backup');
 if(backup)highlight('backup','备用：'+$('backup').selectedOptions[0].text);
 $('badgeRuntime').textContent=backup?$('backup').selectedOptions[0].text:'';

 const memory=[$('autoCompact').checked?'压缩 '+value('compactPercent')+'%':'不压缩'];
 const auto=$('autoWorkMemory').dataset.on==='1'||$('autoPersonaMemory').dataset.on==='1';
 const state=roomAutoEditor.memoryState;
 const reason=roomAutoEditor.renderMemory?.();
 if(auto)memory.push(reason?'自动更新暂停':'自动更新');
 if($('autoClear').dataset.on==='1')memory.push(state?.clear_pending?'清空待保存':'自动清空');
 if(state?.clear_pending&&(state.clear_overdue||reason||state.job?.status==='失败'))highlight('workMemory','自动清空等待记忆保存',true);
 else if(auto&&reason)highlight('workMemory','记忆整理已暂停',true);
 const hasW=!!value('workMemory'),hasP=!!value('personaMemory');
 if(hasW||hasP)memory.push(hasW&&hasP?'双轨已存':hasW?'工作已存':'个性已存');
 $('badgeMemory').textContent=memory.join(' · ');
 const changed=[...$('roomAuto').querySelectorAll('div:not([hidden])>.restoreField:not([hidden])')];
 const runtime=changed.filter(c=>/^(?:timeout|retries|cooldown_)/.test(c.dataset.field));
 if(runtime.length)highlight(runtime[0].parentElement.querySelector('[name]').id,
  runtime.map(c=>({timeout:'超时 '+value('timeout')+' 秒',retries:'重试 '+value('retries')+' 次',cooldown_reset:$('cooldownReset').checked?'间隔后再试':'不间隔重试',cooldown_minutes:'等待 '+value('cooldownMinutes')+' 分钟',cooldown_cycles:'重试 '+value('cooldownCycles')+' 轮'})[c.dataset.field]).join(' · '));
 const custom=changed.find(c=>!runtime.includes(c));
 if(custom){
  const target=custom.parentElement.querySelector('[name]');
  const text=memory.filter(part=>!part.endsWith('已存')).join(' · ');
  highlight(target.id,'自动策略：'+text,$('autoClear').dataset.on==='1')
 }

 const collab=[ctxNames[value('context')]];
 if($('delegate').checked)collab.push('可委托');
 if(!$('accept').checked)collab.push('拒收');
 $('badgeCollab').textContent=collab.join(' · ');
 if(value('policy')!=='silent')highlight('policy',policies[value('policy')]);
 if(value('context')!=='separate')highlight('context',$('context').selectedOptions[0].text);
 if(!$('accept').checked)highlight('accept','不接收员工消息');
 else if([...$('overrides').querySelectorAll('select')].some(s=>s.value))highlight('policy','单独回复策略');
 const persona=value('persona');
 $('badgeMisc').textContent=[value('color')!=='jade'?$('color').selectedOptions[0].text:'',persona].filter(Boolean).join(' · ');
 if(persona)highlight('persona','人设：'+persona);
 if(value('toolProtocol')!=='auto')highlight('toolProtocol','自定义工具协议');
 highlights.replaceChildren(...items);highlights.hidden=!items.length
}
function roomSettings(r){
 roomAutoEditor.room=r;
 opts('policy',policies,r.policy||'silent');
 $('mode').value=r.mode||'controlled';
 $('toolProtocol').value=r.tool_protocol||'auto';
 // 暂时不可用的共享模型也保留原绑定，避免仅改姓名就清空模型。
 for(const [id,ref] of [['binding',r.profile],['backup',r.backup]]){
  if(ref&&!profile(ref))$(id).add(new Option('配置已失效 · '+ref,ref));
  $(id).value=ref||''
 }
 $('persona').value=r.persona||'';
 $('overrides').replaceChildren();
 for(const other of neighbors(r.id)){
  const label=el('label','来自 '+other.name),s=el('select','');s.dataset.source=other.id;
  s.append(...options({'':'继承员工策略',...policies},r.overrides?.[other.id]||''));label.append(s);$('overrides').append(label)
 }
 $('context').value=r.context||'separate';
 for(const k of ['delegate','accept','bridge'])$(k).checked=r[k]??(k!=='delegate');
 const inherited=fileAccess(board,{...r,mode:'controlled',level:0,agent:false,deny_files:false}).level;
 $('level').querySelector('[value="inherit"]').textContent='跟随工作区 · '+$('level').querySelector('[value="'+inherited+'"]').text;
 $('level').value=r.deny_files?'0':String(r.level||(r.agent?1:'inherit'));
 const showMode=()=>{
  const locked=value('mode')!=='controlled';
  $('level').disabled=locked;$('level').closest('label').hidden=locked;$('roomMounts').hidden=locked;
  $('overrides').hidden=!$('accept').checked||!$('overrides').children.length;
  updateRoomBadges()
 };
 $('mode').onchange=showMode;
 roomMounts(r);showMode();
 // 默认收起所有分组，打开时直达核心属性
 const secs=$('room').querySelectorAll('details.roomSec');
 for(const d of secs)d.open=false;
 for(const id of ['policy','context','delegate','level','backup','bridge','color','toolProtocol'])$(id).onchange=updateRoomBadges;
 $('overrides').onchange=$('persona').oninput=updateRoomBadges;
 $('accept').onchange=showMode;
 editRoomMemory(r,roomAutoEditor)
}
function editRoomMemory(r,editor){
 // 同一员工关闭再打开也有新编辑会话，旧请求不能刷新新草稿。
 const current=()=>roomAutoEditor===editor&&editing===r.id;
 const fields={work:$('workMemory'),persona:$('personaMemory')},base={};
 const update=$('updateMemoryNow');
 const reload=$('reloadNotes'),controls=$('memoryNotes').querySelectorAll('button,textarea');
 let locked=true;
 editor.renderMemory=()=>{
  const state=editor.memoryState;
  if(!state||editor.needsReload)return '';
  const ref=value('binding'),selected=profile(ref);
  // 切换模型只改草稿。保存前不能把当前记忆交给旧模型或尚未确认的新模型。
  let reason=state.memory_unavailable;
  if(ref!==r.profile)reason=selected?.provider==='agy'?'Antigravity 不支持后台记忆整理，请切换受控客户端或 API':'请先保存模型设置';
  else if(r.paused)reason='员工已暂停，请先恢复运行';
  update.disabled=locked||!!reason;
  renderMemoryJob(state.job,reason,state.clear_pending,state.clear_overdue);
  return reason
 };
 $('binding').onchange=updateRoomBadges;
 function disable(busy){
  locked=busy;
  for(const c of controls)c.disabled=busy;
  if(!busy)editor.renderMemory()
 }
 editor.notesFailed=message=>{
  if(!current())return;
  reload.hidden=false;$('memoryJobHint').textContent=message;
  // 从未读到原文时不能发送没有版本依据的清空或更新。
  if(!('work' in base))for(const c of controls){
   if(c.tagName==='TEXTAREA')c.readOnly=true;
   else if(c!==reload)c.disabled=true
  }
 };
 function sync(res,keys){
  for(const key of keys)fields[key].value=base[key]=res[key]||'';
  editor.memoryState={job:res.job,memory_unavailable:res.memory_unavailable,clear_pending:res.clear_pending,clear_overdue:res.clear_overdue};
  updateRoomBadges()
 }
 editor.memoryChanges=()=>{
  const expected={},changes={};
  for(const [key,c] of Object.entries(fields)){
   if(!(key in base)||c.value.trim()===base[key].replace(/\r\n?/g,'\n').trim())continue;
   changes[key]=c.value.trim();expected[key]=base[key]
  }
  return Object.keys(changes).length?{...changes,expected}:null
 };
 async function run(op,params,keys,message){
  if(!current()||editor.notesBusy)return;
  editor.notesBusy=true;disable(true);
  if(op==='update_memory_now')update.textContent='整理中…';
  try{
   const res=await api(op,{target:r.id,...params});
   if(current()){
    if(res.memory_unavailable&&op==='update_memory_now'){sync(res,[]);return}
    sync(res,keys);notify(message)
   }
  }catch(e){if(current())fail(e)}finally{
   editor.notesBusy=false;
   if(current()){disable(false);update.textContent='立即整理更新'}
  }
 }
 for(const [key,label] of Object.entries({work:'工作记忆',persona:'个性记忆'})){
  fields[key].value='';fields[key].oninput=updateRoomBadges;
  $(key==='work'?'clearWorkMemory':'clearPersonaMemory').onclick=async()=>{
   if(!await uiConfirm('清空该员工的'+label+'？',{title:'清空'+label,ok:'清空',danger:true}))return;
   await run('notes',{clear:true,scope:key,expected:{[key]:base[key]}},[key],'已清空'+label)
  }
 }
 $('cancelMemoryJob').onclick=()=>run('notes',{cancel_job:true},[],'已取消自动更新排程');
 update.textContent='立即整理更新';
 update.onclick=()=>{
  if(editor.memoryChanges())return notify('请先保存已修改的记忆');
  return run('update_memory_now',{expected_profile:r.profile},Object.keys(fields),'已更新员工记忆')
 };
 async function load(){
  if(!current()||editor.notesBusy)return;
  const draft=editor.memoryChanges();
  const keep=draft&&await uiConfirm('是否保留本地记忆改动？保留后再次保存会替换对应的最新内容。',{title:'重新加载记忆',ok:'保留改动',cancel:'读取最新内容',dismiss:'取消'});
  if(draft&&keep===null)return;
  if(!current()||editor.notesBusy)return;
  editor.notesBusy=true;disable(true);
  try{
   const res=await api('notes',{target:r.id});
   if(!current())return;
   sync(res,Object.keys(fields));
   for(const [key,c] of Object.entries(fields)){
    c.readOnly=false;
    if(keep&&key in draft)c.value=draft[key]
   }
   reload.hidden=true;editor.needsReload=false;updateRoomBadges()
  }catch(e){if(current()){disable(false);editor.notesFailed(e.message);revealRoomField(reload);fail(e)}}
  finally{editor.notesBusy=false;if(current()&&reload.hidden)disable(false)}
 }
 reload.hidden=true;reload.onclick=load;
 renderMemoryJob(null);updateRoomBadges();load()
}
function roomValues(attrs={}){
 Object.assign(attrs,{overrides:{},mode:value('mode'),backup:value('backup'),persona:value('persona')});
 for(const k of ['policy','context'])attrs[k]=value(k);
 if(value('toolProtocol')!=='auto'||'tool_protocol' in attrs)attrs.tool_protocol=value('toolProtocol');
 roomAutoEditor.apply(attrs);
 for(const k of ['delegate','accept','bridge'])attrs[k]=$(k).checked;
 for(const s of $('overrides').querySelectorAll('select'))if(s.value)attrs.overrides[s.dataset.source]=s.value;
 return applyLevel(attrs,value('level'))
}
function applyLevel(attrs,choice){
 const level=Number(choice)||0;
 return Object.assign(attrs,{level,deny_files:choice==='0',agent:level>0})
}
async function activity(r){
 const body=dialog(r.name+' · 运行记录');
 let rows,tls;
 try{[rows,tls]=await Promise.all([api('activity',{target:r.id}),api('timeline',{target:r.id,limit:80}).catch(()=>[])])}
 catch(e){
  if(currentPage(body))body.append(el('p',e.message),button('重新加载',()=>activity(r)));
  return
 }
 if(!currentPage(body))return;
 if(tls.length){
  body.append(el('h3','结构化工作时间线'));
  const box=el('div','','tlBox');
  for(const ev of tls){
   const row=el('div','','tlRow');
   row.append(el('small',new Date(ev.stamp*1000).toLocaleString()),el('span',({manager_request:'业务请示',manager_decision:'主管决定'})[ev.kind]||ev.kind,'tag'),el('span',ev.summary));
   box.append(row)
  }
  body.append(box)
 }
 if(rows.length)body.append(el('h3','消息记录'));
 for(const t of rows){
  body.append(el('b',(t.sender||'main')+' → '+t.name+'　'+new Date(t.timestamp).toLocaleString()),el('pre',t.user));
  if(t.answer||t.result)body.append(el('pre',t.answer||t.result))
 }
 for(const j of jobs.filter(j=>j.active===r.id||j.target===r.id||j.source===r.id)){
  body.append(el('div',(j.title||j.task||'任务')+' · '+TaskCenter.status(j),'job'))
 }
 if(!body.children.length)body.textContent='暂无记录'
}
async function duplicate(r){
 const name=await uiPrompt('输入新员工名称',r.name+' 副本',{title:'复制员工',maxLength:40});if(!name||!name.trim())return;
 const trimmed=name.trim();
 const history=await uiConfirm('同时复制连接和当前上下文？点击“仅属性”则只复制员工属性。',{title:'复制方式',ok:'复制连接与上下文',cancel:'仅属性'});
 if(!history){
  const {parent_id,parent_room,...attrs}=r;
  await commit(g=>g.rooms.push({...attrs,id:uid(),name:trimmed,x:r.x+44,y:r.y+110,overrides:{}}));return
 }
 try{
  const old=board;board=await api('copy_room',{target:r.id,name:trimmed,history,revision:board.revision});
  undo.push(old);redo.length=0;draw();for(const w of windows.values())w.refresh()
 }catch(e){fail(e)}
}
function fillModelDatalist(list){
 const dl=$('profileModelList');
 if(!dl)return;
 dl.replaceChildren(...(list||[]).map(m=>{const o=document.createElement('option');o.value=m;return o}));
}
function showPreset(v){
 const cli=v.protocol==='cli',oit=!!v.preset||!profileId;
 $('oitFields').hidden=!oit||cli;$('instruction').parentElement.hidden=oit;
 $('profileAdvanced').hidden=!oit;
 $('probes').hidden=!oit;$('discover').hidden=!oit;$('copyProfile').hidden=!profileId;
 $('model').placeholder=cli?'留作「订阅模型」则沿用客户端默认':(!oit?'使用客户端默认模型':'输入模型名或从列表选择');
 for(const k of ['baseURL','apiKey','clearKey'])$(k).parentElement.hidden=cli;
 $('protocol').parentElement.hidden=cli||v.preset!=='custom';
 $('command').parentElement.hidden=!cli;
 $('apiKey').value='';$('apiKey').placeholder=v.hasKey?'已保存，留空保留':'输入 API Key';$('clearKey').checked=false;
 $('model').disabled=!oit&&v.provider==='demo';
 $('sharedWindow').parentElement.hidden=!oit;$('sharedWindow').disabled=!oit;
 $('sharedWindow').value=oit?v.context_window_tokens??'':'';
 $('protocol').disabled=v.preset!=='custom';
 $('profileAdvanced').open=false;
 $('profileModelNote').value=v.model_note||'';
 for(const [k,f] of Object.entries({baseURL:'base_url',protocol:'protocol',model:'model',command:'command',quality:'image_quality',effort:'effort'}))$(k).value=v[f]||'';
 if($('orchestraCache')){
  $('orchestraCache').value=v.orchestra_cache||'auto';
  $('orchestraCache').closest('label').hidden=cli
 }
 for(const id of ['effort','quality'])if(!$(id).value)$(id).value='auto';
 resetProbe();
 discoveredWindows={...(v.model_windows||{})};
 currentDetectedModel=String(v.model||'').trim();
 currentDetectedSource=v.detected_context_window_source||'';
 currentDetectedWindow=v.detected_context_window||0;
 currentProfileWindowHint=v.detected_context_window?'自动：'+v.detected_context_window+'（'+(SOURCE_LABELS[currentDetectedSource]||'默认 1M')+'）':'自动：1000000（默认 1M）';
 fillModelDatalist(v.models||[]);
 updateSharedWindowPlaceholder(value('model'))
}
let profileBaseline='',profileSaving=false;
function profileDraft(){
 return JSON.stringify([...$('profileForm').querySelectorAll('input,select:not(#models),textarea')].map(c=>c.type==='checkbox'?c.checked:c.value))
}
async function allowProfileChange(){
 if(profileSaving||manualSync)return false;
 return profileDraft()===profileBaseline||await uiConfirm('当前配置有未保存的修改，放弃修改并继续？',{title:'未保存的配置',ok:'放弃修改',danger:true})
}
async function chooseProfile(id){
 if(await allowProfileChange()){editProfile(id);if(!id)$('profileName').focus()}
}
function editProfile(id){
 profileId=id;const p=profile(id),shared=!id||!!p?.preset;
 $('profileList').replaceChildren(el('b','OIT · 共享配置'),...catalog.rows.map(v=>button((catalog.active===v.id?'★ ':'')+v.name,()=>chooseProfile(v.id),v.id===id?'chosen':'')),
 el('b','画布 · 本地配置'),...board.profiles.map(v=>button(v.name,()=>chooseProfile(v.id),v.id===id?'chosen':'')));
 $('profileName').value=p?.name||'';$('instruction').value=p?.instruction||'';$('profileModelNote').value=p?.model_note||'';
 $('removeProfile').disabled=!id;
 const bound=p?board.rooms.map(r=>{
  const main=r.profile===id,spare=r.backup===id;
  return main&&spare?r.name+'（主/备）':main?r.name:spare?r.name+'（备用）':''
 }).filter(Boolean):[];
 $('used').textContent=bound.length?'已绑定 · '+bound.join('、'):'';
 opts('provider',shared?Object.fromEntries(Object.entries(catalog.presets).map(([k,v])=>[k,v.label])):clients,
      shared?p?.preset||'custom':p.provider);
 $('provider').disabled=!!id&&shared;
 showPreset(p||catalog.presets.custom);profileBaseline=profileDraft()
}
$('provider').onchange=()=>showPreset(profileId?{provider:value('provider')}:catalog.presets[value('provider')]);
const autoApproveLabel=$('approvalLabel').textContent;
$('autoApprove').onchange=async e=>{
 const box=e.target,enabled=box.checked;
 box.disabled=true;
 try{
  if(enabled&&!await uiConfirm('全部画布中，员工现有权限内的所有审批申请都将自动同意，包括高风险操作。员工可以删除或覆盖文件、运行程序、调用外部 MCP、生成付费图片和推送 Git 提交，无需逐次确认。重启后仍生效。关闭仅影响后续申请，无法撤销已执行的操作。',{title:'自动同意所有申请？',ok:'开启',danger:true})){
   box.checked=false;return
  }
  box.checked=(await api('auto_approve',{enabled})).enabled;
  notify(box.checked?'全部画布将自动同意所有申请，可在此关闭':'全部画布已关闭自动同意')
 }catch(err){box.checked=!enabled;fail(err)}
 finally{box.disabled=false}
};
function syncSettings(latest){
 const box=$('autoApprove');
 box.disabled=typeof latest.auto_approve!=='boolean';box.checked=latest.auto_approve===true;
 $('approvalLabel').textContent=box.disabled?'自动审批需从托盘退出 Orchestra 后重新启动':autoApproveLabel;
 systemSettings(latest.system_defaults)
}
async function manage(){
 if(locked()||profileSaving||manualSync)return;
 try{
  const latest=await api('catalog',{force:true});
  catalog=latest;if(latest.available)available=latest.available;
  editProfile(($('room').open&&profile(value('binding'))?.id)||catalog.rows[0]?.id||'');
  syncSettings(latest);
  $('profiles').showModal()
 }catch(e){fail(e)}
}
let manualSync=false;
async function syncNow(btn){
 if(!await allowProfileChange()||manualSync||profileSaving)return;
 manualSync=true;$('profiles').querySelector('.split').inert=true;
 const label=btn?.textContent;
 if(btn){btn.disabled=true;btn.textContent='同步中…'}
 try{
  const latest=await api('catalog',{force:true});
  catalog=latest;if(latest.available)available=latest.available;
  if($('profiles').open){
   const next=profileId&&profile(profileId)?profileId:(catalog.active||catalog.rows[0]?.id||'');
   editProfile(next);syncSettings(latest)
  }
  if($('room').open)bindings(value('binding'));
  draw();
  for(const w of windows.values())if(!w.node.hidden)w.refresh();
  notify('已同步 OIT 共享配置（'+catalog.rows.length+' 项）')
 }catch(e){fail(e)}
 finally{
  manualSync=false;$('profiles').querySelector('.split').inert=false;
  if(btn){btn.disabled=false;btn.textContent=label}
 }
}
$('settingsMenu').onclick=manage;
$('syncProfiles').onclick=()=>syncNow($('syncProfiles'));
$('profiles').onclose=()=>{resetProbe();$('apiKey').value='';if($('room').open)bindings(value('binding'));draw()};
$('addProfile').onclick=()=>chooseProfile('');
$('copyProfile').onclick=async()=>{
 if(!await allowProfileChange())return;
 const p=profile(profileId);editProfile('');$('provider').value=p.preset;$('profileName').value=p.name+' 副本';showPreset({...p,hasKey:false})
};
function profileFields(){
 return {ref:profileId,version:catalog.version,name:value('profileName'),preset:value('provider'),
 base_url:value('baseURL'),model:value('model'),command:value('command'),protocol:value('protocol'),effort:value('effort'),
 context_window_tokens:value('sharedWindow')?$('sharedWindow').valueAsNumber:null,
 orchestra_cache:$('orchestraCache')?.value||'auto',image_quality:value('quality'),model_note:value('profileModelNote'),key:value('apiKey'),clear:$('clearKey').checked}
}
async function saveConfig(remove=false){
 if(profileSaving||manualSync)return;
 const split=$('profiles').querySelector('.split'),save=$('profileForm').querySelector('.primary');
 profileSaving=split.inert=save.disabled=$('syncProfiles').disabled=true;
 try{
  catalog=await api('config_save',{...profileFields(),remove});
  if($('profiles').open)editProfile(remove?'':catalog.ref);
  notify('已更新 OIT 配置')
 }finally{profileSaving=split.inert=save.disabled=$('syncProfiles').disabled=false}
}
$('profileForm').onsubmit=async e=>{
 e.preventDefault();
 try{
  if(!profileId||profile(profileId)?.preset){await saveConfig();return}
  const p={id:profileId,name:value('profileName'),provider:value('provider'),model:$('model').disabled?'':value('model'),model_note:value('profileModelNote'),instruction:value('instruction')};
  if(await commit(g=>Object.assign(g.profiles.find(v=>v.id===p.id),p))){editProfile(p.id);notify('已保存')}
 }catch(e){fail(e)}
};
$('removeProfile').onclick=async()=>{
 if(!await uiConfirm('删除这份配置？共享配置会同步从 OIT 删除。',{title:'删除配置',ok:'删除',danger:true}))return;
 if(profile(profileId)?.preset){saveConfig(true).catch(fail);return}
 if(await commit(g=>g.profiles=g.profiles.filter(p=>p.id!==profileId)))editProfile('')
};
let probeVersion=0,discoveredWindows={},currentProfileWindowHint='',currentDetectedModel='',currentDetectedSource='',currentDetectedWindow=0;
const SOURCE_LABELS={api:'接口探测',detected:'已探测',inferred:'模型识别',default:'默认 1M'};
function inferClientWindow(model){
 const raw=String(model||'').trim().toLowerCase().replace(/^(?:models|openai|anthropic|google)\//,'');
 const m=raw.includes('/')?raw.slice(raw.lastIndexOf('/')+1):raw;
 if(!m)return null;
 if(m.includes('gpt-3.5'))return 16385;
 if(m.includes('gpt-4-32k')||m.includes('moonshot-v1-32k'))return 32768;
 if(m.includes('moonshot-v1-8k'))return 8192;
 if(/(?:gemini(?![-.]1\.0)(?!.*pro-vision)|helium|neon|carbon|hydrogen|gpt-4\.1|gpt-5\.4|qwen-long|llama-4|claude[-_ ]?(?:opus|sonnet|haiku)[-_ ]?(?:4[-_.][6-9]|[5-9])|claude[-_ ]?(?:fable|mythos))/.test(m))return 1000000;
 if(/gpt-6\.[1-9][-.]?(?:sol|terra)/.test(m))return 500000;
 if(/(?:(?:gpt-6(?:\.\d+)?|gpt-5\.6)[-.]?(?:astra|luna|sol)|gpt-reserve|codex-auto-review)/.test(m))return 272000;
 if(/gpt-5(?:\.[1-3])?(?:$|[-_.](?!.*(?:astra|luna|sol|codex)))/.test(m))return 400000;
 if(/(?:kimi[-_.]?k2|qwen[-_.]?3)/.test(m))return 262144;
 if(/grok[-_.]?4/.test(m))return 256000;
 if(/(?:claude|sonnet|opus|haiku|(?:^|[-_.])(?:o1|o3|o4)(?:$|[-_.]))/.test(m))return 200000;
 if(/(?:gpt-4o|gpt-4-turbo|deepseek|qwen|glm-4|moonshot|llama-3\.[123]|mistral|grok)/.test(m))return 128000;
 if(/(?:^|[-_.])gpt-4(?:$|[-_.](?!o|\d|turbo))/.test(m))return 8192;
 return null;
}
function updateSharedWindowPlaceholder(model){
 const m=String(model||'').trim(),short=m.includes('/')?m.slice(m.lastIndexOf('/')+1):m;
 const hit=discoveredWindows[m]||discoveredWindows[short];
 if(hit){$('sharedWindow').placeholder='自动：'+hit+'（接口探测）';return}
 if(m&&m===currentDetectedModel&&(currentDetectedSource==='api'||currentDetectedSource==='detected')&&currentDetectedWindow){
  $('sharedWindow').placeholder='自动：'+currentDetectedWindow+'（'+(SOURCE_LABELS[currentDetectedSource]||'已探测')+'）';return
 }
 const inf=inferClientWindow(m);
 if(inf){$('sharedWindow').placeholder='自动：'+inf+'（模型识别）';return}
 $('sharedWindow').placeholder=currentProfileWindowHint||'自动：1000000（默认 1M）'
}
function probeStatus(text='',state=''){
 $('probeStatus').textContent=text;$('probeStatus').dataset.state=state;
 $('discover').disabled=$('probe').disabled=state==='busy'
}
function resetProbe(clearModels=true){
 probeVersion++;probeStatus();
 if(clearModels){discoveredWindows={};$('models').hidden=true;$('models').replaceChildren()}
}
$('profileForm').addEventListener('input',e=>{
 const id=e.target.id;
 if(id==='apiKey'&&value(id))$('clearKey').checked=false;
 if(id==='clearKey'&&$('clearKey').checked)$('apiKey').value='';
 if(id==='sharedWindow')return;
 if(id==='model'){$('models').value=value(id);$('sharedWindow').value='';updateSharedWindowPlaceholder(value(id))}
 if(id!=='profileName'&&id!=='models')resetProbe(!['model','effort','quality'].includes(id))
});
$('models').onchange=()=>{
 if(!$('models').value)return;
 if(value('model')!==$('models').value)$('sharedWindow').value='';
 $('model').value=$('models').value;updateSharedWindowPlaceholder($('models').value);resetProbe(false)
};
async function probeForm(op){
 const discover=op==='models',version=++probeVersion;
 if(!discover&&!await uiConfirm(value('provider')==='antigravity'?'允许本次用本机权限启动 Antigravity 测试？客户端工具无法隔离。':'使用当前表单发送一次测试请求？不会保存更改。',{title:'测试连接',ok:'发送测试'}))return;
 if(version!==probeVersion)return;
 if(discover){$('models').hidden=true;$('models').replaceChildren()}
 probeStatus(discover?'正在获取模型…':'正在测试连接…','busy');
 const start=performance.now();
 try{
  const result=await api(op,profileFields());
  if(version!==probeVersion)return;
  if(discover){
   const list=$('models'),models=result.models;
   if(!models?.length)throw Error('服务商没有给出模型列表，可手动输入模型名');
   discoveredWindows=result.windows||{};
   fillModelDatalist(models);
   list.replaceChildren(new Option('选择模型（共 '+models.length+' 个）…',''),...models.map(m=>new Option(m,m)));
   const cur=value('model').trim();
   if(cur&&models.includes(cur))list.value=cur;
   updateSharedWindowPlaceholder(cur);
   list.hidden=false;list.focus();
   const detWin=result.detected_window;
   if(cur&&!models.includes(cur)){
    probeStatus('已获取 '+models.length+' 个模型；当前「'+cur+'」不在列表中，请从下方切换','error')
   }else{
    probeStatus('已获取 '+models.length+' 个模型'+(detWin?' · 上下文 '+detWin:''),'ok')
   }
  }else{
   if(!result.ok)throw Error('未收到有效响应');
   probeStatus('连接成功 · '+Math.round(performance.now()-start)+' ms'+(result.detail?' · '+result.detail:''),'ok')
  }
 }catch(e){if(version===probeVersion)probeStatus((discover?'获取模型失败：':'测试连接失败：')+e.message,'error')}
}
$('probe').onclick=()=>probeForm('probe');
$('discover').onclick=()=>probeForm('models');
function workspacePicture(ref,name){
 return pictureButton(name,async()=>{
  const data=await api('workspace_preview',{revision:board.revision,...ref,thumbnail:true});
  if(data.kind==='image')return {type:data.mime,data:data.data}
 },()=>openWorkspaceFile(ref))
}
function rich(parent,text,roomId=''){
 if(text instanceof HTMLDetailsElement){parent.append(text);return}
 const filePattern=/(^|[\s(（：，])((?:D\d+\/)?[\p{L}\d_-][\p{L}\d_./-]*\.(?:txt|md|csv|tsv|json|py|js|css|html|kt|log|yaml|toml|png|jpe?g|webp))(?![\w])/giu;
 for(const [i,part] of text.split(/[\x60]{3}/).entries()){
  if(i%2){parent.append(el('pre',part.replace(/^[ \t]*(?:[\w.+#-]+)?[ \t]*\r?\n/,'')));continue}
  // 公式的边界不能贴空白，右侧不能紧跟金额数字。
  for(const token of part.split(/(!\[[^\]\n]*\]\([^)\n]+\)|\*\*[^*\n]+\*\*|\x60[^\x60]+\x60|(?<!\\)\$(?!\s)[^$\n]+(?<!\s)\$(?!\d))/)){
   if(token.startsWith('![')){
    // 只读取本画布授权目录，不自动访问消息中的外部图片地址。
    const m=token.match(/^!\[([^\]]*)\]\((?:(D\d+)\/)?(?:\.\/)?([\p{L}\d_-][\p{L}\d_ ./-]*\.(?:png|jpe?g|webp))\)$/iu);
    if(m&&roomId&&!m[3].includes('..'))parent.append(workspacePicture({room:roomId,folder:m[2]||'',path:m[3]},m[1]||m[3]));
    else parent.append(token)
   }else if(token.startsWith('**'))parent.append(el('strong',token.slice(2,-2)));
   else if(token.startsWith('\x60')){
    const inline=token.slice(1,-1),match=inline.match(filePattern);
    if(match?.[0]===inline)rich(parent,inline,roomId);else parent.append(el('code',inline))
   }
   else if(/^\$(?!\s)[^$\n]+(?<!\s)\$$/.test(token)){
    const math=el('span','','formula');
    for(const t of token.slice(1,-1).split(/([_^](?:\{[^}]*\}|\w))/)){
     if(/^[_^]/.test(t))math.append(el(t[0]==='^'?'sup':'sub',t.slice(1).replace(/[{}]/g,'')));
     else math.append(document.createTextNode(t))
    }
    parent.append(math)
   }else{
    let last=0;
    for(const m of token.matchAll(filePattern)){
     const start=m.index+(m[1]||'').length;
     if(start>last)parent.append(document.createTextNode(token.slice(last,start)));

     const full=m[2],parts=full.match(/^(D\d+)\/(.+)$/);
     if(roomId&&typeof openWorkspaceFile==='function'){
      const ref={room:roomId,folder:parts?.[1]||'',path:parts?.[2]||full};
      const open=()=>openWorkspaceFile(ref);
      if(/\.(png|jpe?g|webp)$/i.test(full)&&!ref.path.includes('..')){
       parent.append(workspacePicture(ref,full))
      }else parent.append(button(full,open,'fileChip'))
     }
     else parent.append(full);
     last=start+full.length;
    }
    parent.append(document.createTextNode(token.slice(last)));
   }
  }
 }
}
function usable(r){
 if(!r||r.paused)return false;
 if(r.portal)return true;
 return profileAvailable(profile(r.profile))
}
function profileAvailable(p){
 return !!p&&(p.preset?p.ready:available.includes(p.provider))
}
// 沿用 entries 的原任务详情入口；同一任务多轮只在最后一条展示操作，群发插话按收件人定位。
function chatEntries(feed,rows,viewer,activeJobs,task,peer,associate){
 const streams=new Map(Array.from(feed.querySelectorAll('.chatProgress .preview'),n=>[n.dataset.task,n]));
 const last=new Map(),expanded=new Set(Array.from(feed.querySelectorAll('.technical[open]'),d=>d.dataset.key));
 const messages=rows.map(row=>{
  const job=activeJobs?.get(row.task_id);
  if(row.preview)row={...row,preview:TaskCenter.preview(job||row)};
  if(row.error){
   const error=TaskCenter.technical(row.error,job?'技术信息':TaskCenter.problem(row).title+' · 技术信息');
   error.dataset.key=[row.task_id,row.node_id,row.timestamp,job?.rev].join('/');
   error.open=expanded.has(error.dataset.key);row={...row,error}
  }
  if(job)last.set(job.id,row);
  return row
 });
 function onJob(j,row){
  if(last.get(j.id)!==row)return;
  const who=j.done?j.active||row.target:row.target;
  const name=who!==peer||j.batch_targets?.length?room(who)?.name||who:'';
  const progress=TaskCenter.progress(j,jobs).replace(/ · [0-9]+ 次调用$/,'');
  const text=[name,progress,j.done?'处理任务':''].filter(Boolean).join(' · ');
  const link=button(text+' ›',()=>taskDetail(j.id),'readDoc chatProgress');
  // 每条进度只复用同一任务的预览，不从输入区搬运节点。
  if(!j.done&&!j.batch_targets?.length&&j.source===viewer&&(j.task||'')===task){
   const stream=streams.get(j.id)||el('span','','preview');
   stream.dataset.task=j.id;stream.textContent=TaskCenter.preview(j);link.append(stream)
  }
  link.title='查看任务';feed.append(link);
  if(!associate||j.source!=='main'||(j.task||'')!==task)return;
  // 群发和子任务不从当前输入框推断节点；仍可在详情中逐项处理。
  if(peer&&j.target===peer&&row.target===peer&&!j.batch_targets?.length&&who===peer){
   const mode=chatInstruction(j);
   if(mode)feed.append(button(mode.label,()=>mode.op==='form'?openInfoForm(j):associate(j,mode),'chatGuide'))
  }
 }
 entries(feed,messages,{viewer,peer,chat:true,activeJobs,showPending:!associate,onJob})
}
function chatInstruction(j){
 if(!j||j.finished||j.approval||j.batch_targets?.length||['等待授权','预算挂起'].includes(j.status))return;
 if((j.form||j.question)&&j.status==='待确认'&&j.rev!=null)return j.form?{op:'form',label:'填写信息表'}:{op:'respond',label:'答复'};
 if(!acceptsInstructions(j.target,j.source))return;
 if(TaskCenter.retryable(j)&&j.rev!=null)return {op:'retry',label:'补充指示并继续'};
 if(TaskCenter.running(j))return {op:'interject',label:'补充指示'}
}
// 草稿只在切画布时经本机内存中转。页面只记录随机窗口标识，不把内容写入视图或浏览器存储。
function draftWindow(){
 if(desktop)return 'workflow';
 try{
  const h=window.history;
  if(!h?.replaceState)return '';
  if(h.state?.orchestraWindow)return h.state.orchestraWindow;
  const key=uid();h.replaceState({...h.state,orchestraWindow:key},'');return key
 }catch{return ''}
}
const draftClient=draftWindow();
let switchingCanvas=false;
function officeCompose(ids){
 openPanel('main');
 windows.get('main')?.officeRecipients(ids)
}
function openPanel(id,resume=null){
 if(windows.has(id)){const w=windows.get(id);w.node.hidden=false;w.minimize(false);w.raise();w.refresh();if(id==='main')w.input.focus();return}
 const node=$('window').content.firstElementChild.cloneNode(true);
 document.body.append(node);
 const readonly=id!=='main';
 const find=q=>node.querySelector(q),act=name=>find('[data-act="'+name+'"]');
 const input=find('textarea'),area=find('.recipients'),feed=find('.feed'),send=act('send'),kind=act('kind');
 if(readonly){
  act('ctx').hidden=true;find('.targets b').textContent='查看对话';
  find('.compose').hidden=true
 }
 let sequence=0,pinned=false,first=true,reset=false,task='',criterion='',budget={},chosen=new Set(),files=[],offset,pendingMsgs=new Map();
 let sending=false,loading=false,linking=false,linked=null,selecting=false,lastUsage=null;
 const peer=()=>chosen.size===1?[...chosen][0]:'';
 const recipientNames=new Map();
 function recipientIssue(target){
  const r=room(target);
  if(!r)return '已删除';
  if(!relationAllowed(id,target,kind.value==='notice'?'notice':'send'))return '未直连';
  if(r.paused)return '已暂停';
  if(!usable(r))return profile(r.profile)?'配置不可用':'未配置';
  return ''
 }
 const validPeer=()=>peer()&&!recipientIssue(peer());
 function attachmentIssue(ids,list){
  if(!list.length)return '';
  const relay=list.find(f=>f.relay)?.relay;
  if(relay){
   const {via,to}=relay;
   if(ids.length!==1||ids[0]!==via||!list.every(f=>f.relay?.to===to&&f.relay?.via===via)||kind.value==='notice')return '转交附件须单独发给原主管，不能混发或仅通知';
   if(!relationAllowed(via,to,'delegate')||[[via,id],[to,via]].some(([key,from])=>{
    const r=room(key);return !usable(r)||r.portal||(r.mode||'controlled')!=='controlled'||(r.overrides?.[from]||r.policy)==='receive'
   }))return '转交路径不可用，请检查员工和委派权限'
  }
  if(ids.some(k=>room(k)?.portal))return '外交官不支持附件';
  if(list.some(f=>f.type.startsWith('image/'))&&(kind.value==='notice'||ids.some(k=>{
   const r=room(k);return (r?.overrides?.[id]||r?.policy)==='receive'
  })))return '仅通知或仅接收不能保留图片，请更换发言方式或移除图片';
  return ''
 }
 // 只授权本次委派，不改变收件人，也不触发强制转交。
 function referenceChoices(ids,attached){
  if(id!=='main'||ids.length!==1||kind.value==='notice'||!attached.some(f=>f.type.startsWith('image/')))return null;
  const via=ids[0];
  function accepts(r,sender){
   const p=profile(r?.profile);
   return usable(r)&&!r.portal&&(r.mode||'controlled')==='controlled'&&(r.overrides?.[sender]||r.policy)!=='receive'&&
    ['api','codex'].includes(p?.provider)&&p.supports_vision!==false
  }
  if(!accepts(room(via),id))return null;
  const candidates=neighbors(via).filter(r=>relationAllowed(via,r.id,'delegate')&&accepts(r,via));
  if(!candidates.length)return null;
  const field=el('details','','folderItem');
  field.append(el('summary','委派时共享图片（不含文本附件）'));
  for(const r of candidates){
   const label=el('label','','inlineCheck'),box=el('input','');box.type='checkbox';box.value=r.id;
   label.append(box,r.name);field.append(label)
  }
  return field
 }
 function sendIssue(){
  const ids=[...chosen];
  return ids.some(recipientIssue)?'收件人不可用，请等待恢复或移除':attachmentIssue(ids,files)
 }
 const ordinary=()=>!files.length&&!loading&&kind.value==='normal'&&!reset&&!criterion&&!Object.keys(budget).length;
 function validLink(ref){
  const j=jobs.find(j=>j.id===ref.job.id);
  return ordinary()&&ref.canvas===canvasId&&j?.source===id&&j.target===ref.job.target&&j.target===peer()&&
   relationAllowed(id,j.target,'send')&&usable(room(j.target))&&(j.task||'')===task&&chatInstruction(j)?.op===ref.op&&
   (ref.op==='interject'||(j.rev===ref.job.rev&&(j.active||j.target)===j.target))
 }
 function sizeInput(){
  if(readonly||!input.offsetWidth)return;
  input.style.height='auto';input.style.height=input.scrollHeight+'px'
 }
 input.oninput=sizeInput;
 function composer(){
  if(readonly)return;
  sizeInput();
  const stale=linked&&!validLink(linked),issue=sendIssue();
  find('.chatLink').hidden=!linked;
  if(linked){
   const {job,label}=linked;
   const text=[stale?'关联已失效':label,room(job.target)?.name||job.target,job.question||job.title||job.message||job.id].join(' · ');
   const caption=find('.chatLink span');caption.title=caption.textContent=text
  }
  area.inert=!!linked||sending||loading;
  act('unlink').disabled=sending;act('plus').disabled=act('ctx').disabled=!!linked||sending;
  kind.hidden=kind.value==='normal';kind.disabled=act('required').disabled=sending;
  act('settings').textContent=[paused&&'已全局暂停',issue,reset&&'待重建',criterion&&'已设验收条件',Object.keys(budget).length&&'本次预算与优先级'].filter(Boolean).join(' · ');
  act('settings').classList.toggle('danger',!!issue||paused);
  send.disabled=sending||linking||loading||!chosen.size||paused||!!stale||!!issue;
  send.textContent=linked?({retry:'继续',respond:'答复',interject:'补充'})[linked.op]:chosen.size>1?'发送 × '+chosen.size:'发送 ↑';
  input.placeholder=linked?linked.label:'输入消息，Shift + Enter 换行'
 }
 async function directNode(ref){
  const {job}=ref;
  const {state,nodes}=await api('task_detail',{id:job.id});
  const matches=nodes.filter(n=>n.target===job.target&&n.source==='main'&&canInterject(n));
  if(!validLink(ref)||state.id!==job.id||state.batch_targets?.length||!TaskCenter.running(state)||matches.length!==1||!matches[0].id)throw Error('当前无法直接插话，请查看任务详情');
  return matches[0].id
 }
 async function associate(job,mode){
  if(linking||linked||sending)return notify('请先完成或取消当前关联');
  if(!ordinary())return notify('附件和自定义发送设置不能用于原任务，请先移除或在任务详情中处理');
  const ref={job,...mode,canvas:canvasId};
  if(!validLink(ref))return notify('任务已变化，请重新选择');
  if(mode.op==='interject'){
   linking=true;composer();
   try{ref.node=await directNode(ref)}finally{linking=false;composer()}
  }
  if(linked||sending||!validLink(ref)||node.hidden)return;
  ref.draft=input.value;linked=ref;input.value='';composer();updateContext();input.focus()
 }
 function unlink(){
  if(!linked||sending)return;
  input.value=linked.draft;linked=null;composer();updateContext();input.focus()
 }
 act('unlink').onclick=unlink;
 async function sendInstruction(ref,message){
  if(!validLink(ref))return notify('关联已失效，请取消关联后重新选择原任务');
  const {job,op}=ref;
  sending=input.readOnly=true;composer();
  let sent=false;
  try{
   if(op==='interject'){
    if(await directNode(ref)!==ref.node)throw Error('原节点已变化，请重新关联');
    const receipt=await api('interject',{id:job.id,target:job.target,node:ref.node,message});
    sent=true;notify(receipt.user_paused?'已请求暂停当前任务':'插话已送达');poll()
   }else{
    // 复用版本校验、核实操作及续期确认。取消和失败均不丢弃草稿。
    const accepted=op==='retry'?await retryTask(job,{message}):await taskAction(job,'respond',{message});
    sent=accepted===true
   }
  }catch(e){fail(e)}finally{
   sending=input.readOnly=false;
   if(sent)unlink();else composer()
  }
 }
 const route=target=>({source:id,target,revision:board.revision,task,native_task:[...jobs].reverse().find(j=>j.source===id&&(j.target===target||j.batch_targets?.includes(target))&&j.task===task)?.id||''});
 function raise(){node.style.zIndex=(pinned?10000:0)+ ++front}
 const shift=windows.size*28;
 place(node,node.offsetLeft+shift,node.offsetTop+shift);raise();
 node.onpointerdown=raise;
 const handle=find('.handle'),meter=contextMeter();
 find('h2').after(meter);
 handle.onpointerdown=e=>{if(!e.target.closest('button')){offset=[e.clientX-node.offsetLeft,e.clientY-node.offsetTop];handle.setPointerCapture(e.pointerId)}};
 handle.onpointermove=e=>{if(offset)place(node,e.clientX-offset[0],e.clientY-offset[1])};
 handle.onlostpointercapture=()=>offset=null;
 act('pin').onclick=()=>{
  pinned=!pinned;act('pin').textContent=pinned?'◆':'◇';act('pin').title=pinned?'取消置顶':'置顶';raise()
 };
 function minimize(on){
  node.classList.toggle('mini',on);act('min').textContent=on?'□':'−';act('min').title=on?'展开':'最小化';
  if(!on)sizeInput();place(node,node.offsetLeft,node.offsetTop)
 }
 handle.ondblclick=e=>{if(!e.target.closest('button'))minimize(!node.classList.contains('mini'))};
 function close(){
  // 主窗口保留未发消息和附件，只读窗口直接释放。
  if(!readonly){node.hidden=true;return}
  sequence++;node.remove();if(windows.get(id)?.node===node)windows.delete(id)
 }
 act('close').onclick=close;
 act('min').onclick=()=>minimize(!node.classList.contains('mini'));
 const picker=el('input','');picker.type='file';picker.accept='.md,.markdown';picker.hidden=true;
 node.append(picker);
 act('read').onclick=()=>picker.click();
 picker.onchange=async()=>{
  const file=picker.files[0];picker.value='';if(!file)return;
  try{openReader(file.name,await file.text())}catch(e){fail(e)}
 };
 const clear=act('clear');clear.hidden=true;act('read').hidden=!readonly;act('folder').hidden=true;
 clear.onclick=async()=>{
  if(readonly||linked||sending||!validPeer())return;
  const target=[...chosen][0],session=route(target),name=room(target).name;
  clear.disabled=true;
  try{
   const info=await api('clear_history',session);
   if(!info.stamp){notify('当前会话没有记录');return}
   const scope=info.context==='shared'?'此会话由所有发送方共享。':info.context==='task'?'此会话由同一任务编号的发送方共享。':'';
   if(!await uiConfirm(scope+'将删除「'+name+'」当前会话的 '+info.count+' 条本地记录，并重置本地上下文。任务、独立成果和员工记忆会保留。此操作无法撤销。',{title:'清空聊天记录',ok:'确认清空',danger:true}))return;
   await api('clear_history',{...session,stamp:info.stamp});
   for(const [key,item] of pendingMsgs)if(item.target===target)pendingMsgs.delete(key);
   for(const w of windows.values())if(!w.node.hidden)w.history();
   notify('已清空聊天记录')
  }catch(e){fail(e)}finally{clear.disabled=sending||!validPeer()}
 };
 function contents(){
  find('.files').replaceChildren(...files.map((f,i)=>{
   const chip=el('span','','fileChip');
   chip.append(f.type.startsWith('image/')?pictureButton(f.name,()=>f,()=>openAttachment(f)):button(f.name,()=>openAttachment(f)));
   if(f.relay)chip.append(el('span',' → '+(room(f.relay.to)?.name||'不可用')));
   const remove=button('×',()=>{if(!sending){files.splice(i,1);contents();composer()}});remove.title='移除附件';chip.append(remove);return chip
  }))
 }
 async function addFiles(list,relay=null,target=''){
  if(readonly)return;
  if(linking||linked)return notify('请先取消关联，再添加附件');
  if(sending||loading)return notify('请等待当前操作完成');
  try{
   if(files.length+list.length>12||[...files,...list].reduce((n,f)=>n+f.size,0)>11000000)throw Error('最多 12 个文件，合计 11 MB');
   for(const f of list){
    if(!['image/png','image/jpeg','image/webp'].includes(f.type)&&(f.size>=100000||!/\.(txt|md|csv|tsv|json|py|js|kt|html|css|xml|log|yaml|toml)$/i.test(f.name)))throw Error('仅支持图片或 100 KB 以内的文本文件');
   }
   const issue=attachmentIssue(target?[target]:[...chosen],[...files,...list.map(f=>({type:f.type,relay}))]);
   if(issue)return notify(issue);
   if(target&&!applyDraft({target}))return;
   loading=true;composer();
   for(const f of list){
    const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(f)});
    files.push({name:f.webkitRelativePath||f.name,type:f.type,size:f.size,data,relay});contents()
   }
  }catch(e){fail(e)}finally{loading=false;composer()}
 }
 for(const [i,file] of node.querySelectorAll('input[type=file]:not([accept])').entries()){
  act(i?'folder':'attach').onclick=()=>file.click();file.onchange=()=>{addFiles([...file.files]);file.value=''}
 }
 if(!readonly){
  input.onpaste=e=>{if(e.clipboardData.files.length){e.preventDefault();addFiles([...e.clipboardData.files])}};
  feed.ondblclick=e=>{if(e.target.closest('button'))return;const a=e.target.closest('article');if(a){input.value+='> '+(a.dataset.quote||a.innerText).replaceAll('\n','\n> ')+'\n';sizeInput();input.focus()}}
 }
 async function history(){
  lastUsage=null;updateContext();composer();
  const seq=++sequence;
  if(readonly){
   if(!chosen.size){feed.textContent='选择直连员工查看双向对话记录。';return}
   try{
    const {rows}=await api('room_dialog',{room:id,peers:[...chosen]});
    if(seq!==sequence)return;
    chatEntries(feed,rows,id,activeTasks(),'',peer());
    updateStreams();
    if(!feed.children.length)feed.textContent='暂无对话记录。'
   }catch(e){fail(e)}
   return
  }
  if(!chosen.size){feed.textContent='选择直连员工，点击未配置的员工可绑定配置。';return}
  try{
   // 失效对象仍属于草稿，但不能再请求它的会话或借用其他人的路由。
   const rows=await Promise.all([...chosen].filter(k=>!recipientIssue(k)).map(async target=>(await api('history',{...route(target),with_context:chosen.size===1})).map(t=>({...t,source:t.source||id,target:t.target||target,name:room(target)?.name}))));
   if(seq!==sequence)return;
   const saved=rows.flat();
   if(peer())lastUsage=saved.at(-1)?.context_usage;
   const seenIds=new Set(saved.map(t=>t.task_id).filter(Boolean));
   const extras=[];
   for(const j of jobs){
    if(j.batch_targets?.length){
     if(!j.finished&&j.source===id&&(j.task||'')===task)for(const target of j.batch_targets){
      if(chosen.has(target)&&!saved.some(t=>t.task_id===j.id&&t.target===target))extras.push({task_id:j.id,source:id,target,user:j.message,sender:'main',name:room(target)?.name||target,timestamp:j.created*1000,status:TaskCenter.status(j),inFlight:!j.done,communication:j.receipts?.[target]})
     }
     continue
    }
    if(j.finished||j.source!==id||!chosen.has(j.target)||(j.task||'')!==task||seenIds.has(j.id))continue;
    seenIds.add(j.id);
    const ts=j.created?j.created*1000:Date.now();
    const user=j.message||j.title||'';
    if(!user)continue;
    extras.push({
     task_id:j.id,source:id,target:j.target,user,sender:room(id)?.name||id,name:room(j.target)?.name||j.target,
     timestamp:ts,status:TaskCenter.status(j),confirmation:!!j.confirmation,answer:j.question||'',
     approval:j.approval?.title||'',error:j.error||'',stop_report:j.stop_report||'',result:j.done&&j.result?j.result:'',
     inFlight:!j.done,communication:j.receipts?.[j.target]
    });
   }
   // 轮询已接管任务但尚未写入会话时，沿用本窗口刚发送的图片，不另存草稿。
   for(const [k,v] of pendingMsgs){
    const job=v.task_id&&jobs.find(j=>j.id===v.task_id);
    if(saved.some(t=>t.task_id===v.task_id&&t.target===v.target&&v.task_id)||job?.finished||
       (!job&&Date.now()-v.timestamp>60000)){
     pendingMsgs.delete(k);continue
    }
    if(!chosen.has(v.target)||task!==v.task)continue;
    const row=job&&extras.find(t=>t.task_id===v.task_id&&t.target===v.target);
    if(row)row.localPictures=v.localPictures;
    else if(!job)extras.push(v);
   }
   chatEntries(feed,[...saved,...extras].sort((a,b)=>(a.timestamp||0)-(b.timestamp||0)),id,activeTasks(),task,peer(),associate);
   updateStreams();
   if(!feed.children.length)feed.textContent='还没有消息。'
  }catch(e){fail(e)}
 }
 function refresh(){
  if(!room(id)){node.remove();windows.delete(id);return}
  const h2=find('h2');
  h2.replaceChildren(document.createTextNode(room(id).name+(task?' / '+task:'')));
  if(readonly)h2.append(el('span','只读','roTag'));
  if(readonly){
   const targets=neighbors(id);
   chosen=new Set([...chosen].filter(k=>targets.some(r=>r.id===k)));
   if(first&&targets.length)chosen.add(targets[0].id);first=false;
   area.replaceChildren();
   for(const r of targets){
    const on=chosen.has(r.id);
    const b=button((on?'✓ ':'')+r.name,()=>{
     if(on)chosen.delete(r.id);else chosen.add(r.id);refresh()
    },on?'chosen':'');
    b.setAttribute('aria-pressed',String(on));area.append(b)
   }
   if(!targets.length)area.textContent='暂无直连员工';
   history();
   return
  }
  const targets=neighbors(id).filter(r=>r.id!=='main');
  // 仅新窗口可预选；刷新、失联和配置同步都不能替用户改写收件人。
  if(first&&!chosen.size){
   const valid=targets.filter(r=>!recipientIssue(r.id));
   if(valid.length===1)chosen.add(valid[0].id)
  }
  first=false;
  find('.targets').hidden=!!validPeer()&&(!selecting||targets.length===1);
  if(peer())h2.textContent=(room(peer())?.name||recipientNames.get(peer())||peer())+(task?' / '+task:'');
  h2.title=h2.textContent;
  area.replaceChildren();
  const keys=new Set([...chosen,...targets.map(r=>r.id)]);
  for(const key of keys){
   const r=room(key),on=chosen.has(key),issue=recipientIssue(key),blocked=on&&issue;
   const name=r?.name||recipientNames.get(key)||key;
   if(on)recipientNames.set(key,name);
   const label=(on?'✓ ':'')+name+(issue?' · '+issue:'')+(blocked?' · 移除':'');
   const b=button(label,()=>{
    if(sending||loading||linked)return;
    if(on)chosen.delete(key);
    else if(recipientIssue(key)){if(room(key))properties(room(key));return}
    else chosen.add(key);
    if(chosen.size<2)act('required').checked=false;
    selecting=chosen.size!==1;refresh()
   },blocked?'chosen danger':on?'chosen':'');
   b.title=blocked?'从收件人中移除「'+name+'」':(profile(r.profile)?.name||'未绑定')+' · '+policies[r.overrides?.[id]||r.policy||'silent'];
   b.setAttribute('aria-pressed',String(on));area.append(b)
  }
  if(!keys.size)area.textContent='没有直连的接收方';
  act('batch').hidden=chosen.size<2;
  clear.disabled=sending||!validPeer();clear.title=validPeer()?'清空当前会话':'请先选择一名可用员工';
  history()
 }
 kind.onchange=refresh;
 function chatMenu(e,items){
  const anchor=e.currentTarget,box=anchor.getBoundingClientRect();
  popup({clientX:box.left,clientY:box.bottom},items);
  const buttons=Array.from(menu.querySelectorAll('button'));
  if(box.top>menu.offsetHeight&&box.bottom+menu.offsetHeight>innerHeight)place(menu,box.left,box.top-menu.offsetHeight);
  for(const b of buttons)b.onkeydown=event=>{
   if(event.key==='Escape'){
    event.stopPropagation();menu.hidden=true;anchor.focus()
   }else if(event.key==='ArrowUp'||event.key==='ArrowDown'){
    event.preventDefault();buttons[(buttons.indexOf(b)+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus()
   }
  };
  buttons[0].focus()
 }
 act('plus').onclick=e=>{
  const actions=[['添加文件',()=>act('attach').click()],['添加目录',()=>act('folder').click()],['打开 MD',()=>picker.click()],[]];
  if(neighbors(id).length>1)actions.push([selecting&&peer()?'收起收件人':'选择收件人',()=>{
   selecting=!(selecting&&peer());refresh();if(selecting)area.querySelector('button')?.focus()
  }]);
  for(const option of kind.options)actions.push([option.text,()=>{kind.value=option.value;refresh();input.focus()},option.selected?'chosen':'']);
  chatMenu(e,actions)
 };
 act('ctx').onclick=e=>{
  const actions=[['任务编号 · '+(task||'默认'),async()=>{const next=await uiPrompt('设置任务编号',task,{title:'任务编号',maxLength:100});if(next!==null){task=next.trim().slice(0,100);refresh()}}],
   ['验收条件'+(criterion?' · 已设置':''),async()=>{const next=await uiPrompt('填写验收条件（留空取消）',criterion,{title:'验收条件',maxLength:2000});if(next!==null){criterion=next.trim().slice(0,2000);composer()}}],
   ['本次预算与优先级'+(Object.keys(budget).length?' · 已设置':''),()=>editTaskResources(budget,value=>{budget=value;composer()})],
   [reset?'撤销重建':'下次重建上下文',()=>{reset=!reset;composer()}]];
  if(validPeer()){
   const target=peer();
   const address=route(target);
   actions.push(['立即压缩上下文',async()=>{
    try{
     const res=await api('context',{...address,compact:true});
     if(res.changed)history();
     notify(res.changed?'上下文已压缩':'暂无可压缩的历史')
    }catch(e){fail(e)}
   }],['编辑保留摘要',async()=>{
    try{
     const current=await api('context',{...address,read:true});
     const summary=await uiPrompt('保存后用摘要替代已处理的历史，本地记录保留。',current.summary,{title:'编辑保留摘要',ok:'保存',multiline:true,maxLength:8000});
     if(summary===null||summary===current.summary)return;
     if(!summary.trim()){notify('如需清空，请选择「清空上下文」');return}
     await api('context',{...address,summary});history();notify('摘要已保存')
    }catch(e){fail(e)}
   }],['清空上下文',async()=>{
    if(!await uiConfirm('清空本次会话的模型上下文与摘要？保留本地聊天记录和待接收消息。',{title:'清空上下文',ok:'确认清空',danger:true}))return;
    try{await api('context',{...address,summary:''});history();notify('上下文已清空')}catch(e){fail(e)}
   }],['导出会话',async()=>download('conversation.json',await api('history',route(target)))])
  }
  if(input.value||files.length||!ordinary()||act('required').checked)actions.push(['清空草稿',async()=>{
   if(!await uiConfirm('移除本次未发送的文字、附件和发送设置？聊天记录不受影响。',{title:'清空草稿',ok:'清空草稿',danger:true}))return;
   if(linked||linking||loading||sending)return;
   input.value='';files=[];criterion='';budget={};reset=false;kind.value='normal';act('required').checked=false;
   contents();refresh();input.focus()
  },'danger']);
  if(validPeer()&&!sending)actions.push(['清空记录',()=>clear.click(),'danger']);
  chatMenu(e,actions)
 };
 // 确认框打开期间，画布、配置、草稿和附件都可能变化；不以新设置代替已确认的意图。
 function sendSettings(){
  return JSON.stringify({canvas:canvasId,address:route(chosen.values().next().value),version:catalog.version,ids:[...chosen],
   kind:kind.value,required:act('required').checked,reset,criterion,budget})
 }
 send.onclick=async()=>{
  if(readonly||sending||loading||linking||paused||saving||node.hidden)return;
  const draft=input.value,attached=files.slice();
  const single=!linked&&chosen.size===1&&kind.value==='normal'&&!room(peer())?.portal;
  if(!messageFits(input,single?48000:24000))return;
  if(id==='main'&&ordinary()&&/^(?:请)?(?:撤销|取消|收回)(?:当前|这个|该|本)任务(?:的)?(?:全部|所有|后续)?授权[。！!]*$/.test(draft.trim())){
   // 只接受完整的用户指令。歧义不猜测，不代发给模型，也不创建新任务。
   const targets=jobs.filter(j=>!j.finished&&j.source===id&&j.target===peer()&&(j.task||'')===task&&
    !j.batch_targets?.length&&(!linked||j.id===linked.job.id));
   if(targets.length!==1)return notify('请在对应任务详情撤销授权');
   const job=targets[0];
   sending=input.readOnly=true;composer();
   try{
    await api('revoke_approvals',{id:job.id,rev:job.rev});
    if(input.value===draft)input.value='';
    notify('已撤销本任务的后续授权');poll()
   }catch(e){fail(e)}finally{sending=input.readOnly=false;if(linked&&!input.value)unlink();else composer()}
   return
  }
  if(linked){if(draft.trim())await sendInstruction(linked,draft.trim());return}
  const message=draft.trim()||(attached.length?'请查看附件':'');if(!message||!chosen.size)return;
  const issue=sendIssue();
  if(issue){refresh();notify(issue);return}
  const settings=sendSettings(),ids=[...chosen],relay=attached.find(f=>f.relay)?.relay;
  let reference_targets;
  if(relay){
   if(!await uiConfirm('将 '+attached.length+' 个附件经「'+room(relay.via).name+'」转交给「'+room(relay.to).name+'」？',{title:'发送任务附件',ok:'确认转交'}))return
  }else if(attached.length&&ids.some(k=>profile(room(k).profile)?.provider!=='demo')){
   const field=referenceChoices(ids,attached);
   if(!await uiConfirm('将 '+attached.length+' 个附件交给 '+ids.map(k=>room(k).name).join('、')+' 处理？',{title:'发送附件',ok:'确认发送',field}))return;
   if(field)reference_targets=Array.from(field.querySelectorAll('input:checked'),box=>box.value)
  }
  if(linking||linked||sending||loading||paused||saving||node.hidden||windows.get(id)?.node!==node||sendIssue()||
     settings!==sendSettings()||draft!==input.value||attached.length!==files.length||attached.some((f,i)=>f!==files[i])){
   notify('发送条件已变化，请重新核对后发送');return
  }
  sending=send.disabled=true;
  const temps=ids.map(target=>{
   const key='tmp_'+uid();
   pendingMsgs.set(key,{id:key,source:id,target,task,user:message,sender:room(id)?.name||id,name:room(target)?.name||target,
    localPictures:attached.filter(f=>f.type.startsWith('image/')),timestamp:Date.now(),status:'排队中',inFlight:true});
   return key
  });
  history();
  try{
   const batch=ids.length>1?{batch_targets:ids,required_rooms:act('required').checked?ids:[]}:{};
   const {id:qid}=await api('queue',{...route(ids[0]),...batch,message,files:attached.map(({relay,...file})=>file),attachment_target:relay?.to,reference_targets,kind:kind.value,reset,criterion,...budget});
   temps.forEach(k=>{if(pendingMsgs.has(k))pendingMsgs.get(k).task_id=qid});
   if(input.value===draft)input.value='';
   files=files.filter(f=>!attached.includes(f));criterion='';reset=false;budget={};kind.value='normal';act('required').checked=false;contents()
  }catch(e){temps.forEach(k=>pendingMsgs.delete(k));fail(e)}finally{sending=false}
  refresh();if(!node.hidden)input.focus();poll()
 };
 input.onkeydown=e=>{
  if(e.isComposing||e.keyCode===229){e.stopPropagation();return}
  if(e.key==='Escape'&&linked){e.stopPropagation();e.preventDefault();unlink()}
  if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();if(!e.repeat)send.click()}
 };
 // 办公室只预选收件人，发送仍经过原有通信、附件与批次校验。
 function officeRecipients(ids){
  if(readonly||linked||linking||sending||loading||input.value||task||!ordinary()||act('required').checked){
   notify('主对话已有草稿或发送设置，已保留原收件人');return
  }
  const valid=ids.filter(key=>key!=='main'&&!recipientIssue(key));
  chosen=new Set(valid);first=false;selecting=true;refresh();input.focus();
  if(valid.length!==ids.length)notify('已选 '+valid.length+' 人，另有 '+(ids.length-valid.length)+' 人未直连、暂停或配置不可用')
 }
 const applyDraft=draft=>{
  if(readonly||linked||linking||sending||loading){notify('请先完成当前操作或取消关联');return false}
  if(draft.target&&recipientIssue(draft.target)){notify('该员工暂不可接收消息');return false}
  if(draft.target&&peer()!==draft.target){
   if(chosen.size>1||(peer()&&!validPeer())){
    notify('请先在收件人列表中调整已选员工，未切换会话');return false
   }
   if(input.value||task||!ordinary()){
    notify('当前收件人有草稿、附件或发送设置，未切换会话');return false
   }
   chosen=new Set([draft.target]);selecting=false
  }
  if(draft.criterion)criterion=String(draft.criterion).slice(0,2000);
  if(draft.message)input.value=String(draft.message);
  refresh();input.focus();return true
 };
 // 保留原收件人集合和会话编号；不能把补充指示还原成普通消息。
 function snapshot(){
  if(sending||loading||linking)throw Error('请等待当前操作完成后再切换画布');
  if(linked)throw Error('请先发送补充内容或取消关联，再切换画布');
  if(!input.value&&ordinary()&&!act('required').checked)return null;
  return {canvas:canvasId,source:id,targets:[...chosen],task,kind:kind.value,required:act('required').checked,
   text:input.value,criterion,budget,reset,files,hidden:node.hidden,
   names:[...chosen].map(key=>recipientNames.get(key)||key)}
 }
 if(!readonly&&resume&&resume.canvas===canvasId&&resume.source===id){
  first=false;chosen=new Set(resume.targets);task=resume.task;kind.value=resume.kind;
  resume.targets.forEach((key,i)=>recipientNames.set(key,resume.names?.[i]||key));
  input.value=resume.text;criterion=resume.criterion;budget=resume.budget;reset=resume.reset;
  act('required').checked=resume.required;files=resume.files;contents();node.hidden=resume.hidden
 }
 const watch=readonly
  ?(j=>j.source===id||j.target===id||j.active===id||(j.active_rooms||[]).includes(id))
  :(j=>j.source===id&&(j.task||'')===task&&(chosen.has(j.target)||j.batch_targets?.some(k=>chosen.has(k))));
 function activeTasks(){return new Map(jobs.filter(j=>!j.finished).map(j=>[j.id,j]))}
 function updateContext(){
  const target=readonly?id:peer();
  if(!target)return showContext(meter,null);
  const job=jobs.findLast(j=>!j.finished&&watch(j)&&(!linked||linked.job.id===j.id)&&
   (!j.done||j.approval||j.question||j.uncertain||linked||j.status==='预算挂起')&&j.room_states?.[target]);
  showContext(meter,job?job.room_states[target].context_usage:linked?null:lastUsage)
 }
 function updateStreams(){
  updateContext();
  const pending=new Map();
  for(const j of jobs)if(!j.done&&j.preview&&watch(j)){
   const text=TaskCenter.preview(j);
   if(text)pending.set(j.id,{text,target:j.target})
  }
  for(const span of feed.querySelectorAll('.chatProgress .preview')){
   span.textContent=pending.get(span.dataset.task)?.text||'';pending.delete(span.dataset.task)
  }
  // 群发及没有对应聊天行的任务共用固定区域，不会覆盖其他任务的进度。
  act('stream').textContent=[...pending.values()].map(j=>pending.size===1?j.text:(room(j.target)?.name||'员工')+'：'+j.text).join(' · ')
 }
 function clearLocalHistory(){
  sequence++;pendingMsgs.clear();lastUsage=null;updateContext();reset=false;composer();act('stream').textContent='';
  feed.replaceChildren();
  if(!node.hidden)history()
 }
 windows.set(id,{node,refresh,history,input,raise,applyDraft,officeRecipients,watch,readonly,close,clearLocalHistory,addFiles,snapshot,minimize,updateStreams});refresh();if(!readonly&&!node.hidden)input.focus()
}

const STATE_PRIORITY={idle:0,thinking:1,tool:2,dispatching:3,waiting_sub:4,review:5,waiting_user:6,error:7};
const STATE_CLASS={thinking:'state-thinking',tool:'state-tool',dispatching:'state-dispatching',waiting_sub:'state-waiting-sub',review:'state-review',waiting_user:'state-waiting-user',error:'state-error'};
const STATE_TITLE={idle:'空闲',queued:'排队中',thinking:'思考中',tool:'执行工具',dispatching:'下发任务',waiting_sub:'等待下属',review:'审核中',waiting_user:'等待用户',error:'异常'};
let inspectedRoom='',inspectedNode=null;

function getRoomLiveState(id){
 const r=room(id);
 const idle={kind:'idle',badge:r?.paused?'暂停':'',op:r?.paused?'已暂停':'',canvasState:'idle'};
 if(!r)return idle;
 let best=null,priority=-1;
 // 只压缩画布展示，办公室和检查窗仍可读取原始 kind、op 和进度。
 const pick=(cand,j)=>{
  const cooling=j.status==='冷却重试中'||j.offline_wait;
  const decision=cand.kind==='waiting_user'||(cand.kind==='error'&&!cooling&&!['已暂停','排队中'].includes(j.status))||
   (j.active===id&&!!(j.approval||j.question||j.status==='预算挂起'));
  const waiting=cooling||cand.kind==='queued'||cand.kind==='waiting_sub'||['已暂停','排队中','等待中'].includes(j.status);
  const canvasState=decision?'attention':waiting?'waiting':cand.kind==='error'?'attention':cand.kind==='idle'?'idle':'working';
  if(r.paused&&canvasState!=='attention')return;
  const rank=decision?(j.approval?95:cand.kind==='error'?92:90):cooling||['已暂停','排队中'].includes(j.status)?-0.5:STATE_PRIORITY[cand.kind]||0;
  if(rank>priority){
   priority=rank;best={task_id:j.id,task_title:j.title||j.task,...cand,canvasState};
   if(['已暂停','排队中'].includes(j.status)&&!decision)Object.assign(best,{badge:j.status,op:j.status,phase:'',phase_since:0})
  }
 };
 for(const j of jobs){
  // 可续办不等于仍在执行。历史故障不占用员工，也不压过新任务。
  if(j.finished||(['失败','已中断','超时'].includes(j.status)&&!j.uncertain&&!j.approval&&!j.question))continue;
  const report=j.reported_rooms?.[id];
  if(report&&!r.paused&&report.finished_at>(idle.reportedAt||0)){
   Object.assign(idle,{badge:report.state==='受阻'?'受阻回报':'已回报',reportedAt:report.finished_at,node_id:report.node_id,task_id:j.id,task_title:j.title||j.task,
    op:(report.state||'已回报')+' · '+new Date(report.finished_at*1000).toLocaleTimeString(),calls:report.calls})
  }
  const rs=j.room_states?.[id];
  if(rs){
   let badge=rs.op||'';
   if(rs.kind==='waiting_sub')badge=rs.progress||rs.op||'等待下属';
   else if(rs.kind==='review')badge=rs.op||'审核中';
   else if(rs.kind==='waiting_user')badge=rs.op||'等待处理';
   else if(rs.kind==='error')badge=rs.op||'异常';
   else if(rs.kind==='thinking')badge='思考中';
   pick({...rs,badge},j);
   continue
  }
  const hit=j.target===id||j.active===id||(j.active_rooms||[]).includes(id);
  if(!hit)continue;
  if(j.status==='失败'||j.status==='已中断'||j.status==='冷却重试中'){
   const badge=j.status==='冷却重试中'&&j.resume_at?'冷却至 '+new Date(j.resume_at*1000).toLocaleTimeString():j.status;
   pick({kind:'error',badge,op:badge,error:j.error},j)
  }else if(j.approval||j.question||j.uncertain||['待确认','等待授权','预算挂起'].includes(j.status)){
   pick({kind:'waiting_user',badge:j.status,op:j.status,waiting_for:[j.question||j.approval?.title||j.status]},j)
  }else if(!j.done){
   const status=TaskCenter.status(j);
   pick({kind:'thinking',badge:status,op:status},j)
  }
 }
 return best||idle
}

function renderInspector(){
 const box=$('inspector');if(!box)return;
 if(!inspectedRoom||!room(inspectedRoom)){box.hidden=true;inspectedRoom='';return}
 const r=room(inspectedRoom),st=getRoomLiveState(r.id);
 if(st.kind==='idle'&&!st.reportedAt&&!box.dataset.pinnedIdle){box.hidden=true;inspectedRoom='';return}
 // 轮询期间保留正在复制的文字和长日志的独立滚动位置。
 const same=!box.hidden&&box.dataset.room===r.id&&box.dataset.task===(st.task_id||'');
 const selected=window.getSelection();
 if(same&&!selected.isCollapsed&&box.contains(selected.anchorNode))return;
 const logScroll=same?box.querySelector('.technical pre')?.scrollTop:0;
 box.hidden=false;
 const head=el('div','','bar');
 const titleWrap=el('div','','bar');
 const issue=st.kind==='error',attention=st.canvasState==='attention';
 titleWrap.append(el('h3',r.name),el('span',st.reportedAt?st.badge:['已暂停','排队中'].includes(st.op)?st.op:issue?(attention?'需要处理':'等待重试'):STATE_TITLE[st.kind]||'运行中','tag '+(attention?'pending':'draft')));
 const closeBtn=button('×',()=>{box.hidden=true;delete box.dataset.pinnedIdle;inspectedRoom=''});
 head.append(titleWrap,closeBtn);
 const body=[head];

 const secTask=el('div','','inspSec');
 const job=jobs.find(j=>j.id===st.task_id);
 secTask.append(el('b','当前任务与状态'),el('div',(st.task_title||'当前无在途任务')+(!issue&&st.op?' · '+st.op:'')));
 if(issue){
  const problem=TaskCenter.problem({...job,error:st.error||job?.error});
  secTask.append(el('div',problem.title+' · '+problem.hint))
 }
 // 旧版 jobs 只带根指令；仅在检视节点变化时补取一次，不随实时刷新或切换视角重拉。
 const key=JSON.stringify([st.task_id,st.node_id]);
 if(st.task_id&&st.node_id&&!st.instruction&&inspectedNode?.key!==key){
  const pending=inspectedNode={key};
  api('task_detail',{id:st.task_id}).then(({nodes})=>{
   if(inspectedNode!==pending)return;
   pending.message=nodes.find(n=>n.id===st.node_id)?.message;
   if(inspectedRoom===r.id)renderInspector()
  }).catch(()=>{})
 }
 const instruction=st.instruction||(inspectedNode?.key===key&&inspectedNode.message)||(!st.node_id&&job?.message);
 function disclosure(cls,text){
  const d=el('details','',cls);d.append(el('summary',text));
  d.open=box.dataset.room===r.id&&!!box.querySelector('details.'+cls+'[open]');return d
 }
 if(instruction){const detail=disclosure('instruction','节点指令');detail.append(el('div',instruction));secTask.append(detail)}
 const count=st.calls??st.call_count??job?.calls,stats=[];
 if(st.work_seconds!=null){
  const span=st.phase_since&&job?.status!=='已暂停'?Math.max(0,Date.now()/1000-st.phase_since):0;
  const fmt=s=>Math.floor(s/60)+'分'+String(Math.floor(s%60)).padStart(2,'0')+'秒';
  stats.push('工作 '+fmt(st.work_seconds+(st.phase==='work'?span:0)));
  const waits={...st.wait_seconds};
  if(st.phase&&st.phase!=='work')waits[st.phase]=(waits[st.phase]||0)+span;
  for(const [key,label] of Object.entries({sub:'等待下属',review:'等待审核',queue:'排队'}))
   if(waits[key]>=1)stats.push(label+' '+fmt(waits[key]))
 }
 if(count!=null)stats.push('调用次数 '+count);
 if(stats.length)secTask.append(el('div',stats.join(' · ')));
 if(st.context_usage){const meter=contextMeter();showContext(meter,st.context_usage);secTask.append(meter)}
 const technical=st.error||(issue&&(job?.error||st.op));
 if(technical){
  const tech=disclosure('technical','技术信息');
  tech.append(el('pre',technical));secTask.append(tech)
 }
 body.push(secTask);
 if(st.waiting_for?.length){
  const secW=el('div','','inspSec');secW.append(el('b','阻塞等待'),el('div',st.waiting_for.join('；')));body.push(secW)
 }else if(st.waiting_targets?.length){
  const secW=el('div','','inspSec');secW.append(el('b','等待对象（'+(st.progress||st.waiting_targets.length)+'）'));
  const ul=el('ul','','inspList');
  for(const w of st.waiting_targets){const li=el('li','');li.append(button(`${w.name} · ${w.state}${w.op?'（'+w.op+'）':''} ›`,()=>taskDetail(st.task_id,false,w.id)));ul.append(li)}
  secW.append(ul);body.push(secW)
 }
 const ops=st.recent_tools||st.recent_ops;
 if(ops?.length){
  const secOps=disclosure('recentOps','最近操作');secOps.classList.add('inspSec');
  const ul=el('ul','','inspList');
  for(const op of ops.slice(-5).reverse())ul.append(el('li',op));
  secOps.append(ul);body.push(secOps)
 }
 const foot=el('div','','bar');foot.style.marginTop='10px';
 foot.append(button('打开对话',()=>openPanel(r.id)));
 if(st.task_id)foot.append(button(job&&TaskCenter.problem(job).loop?'查看详情':'任务详情',()=>taskDetail(st.task_id,false,st.node_id),job&&TaskCenter.retryable(job)?'':'primary'));
 if(job&&(job.approval||job.form||job.question||TaskCenter.retryable(job))){
  foot.style.flexWrap='wrap';addTaskActions(foot,job)
 }
 body.push(foot);
 box.dataset.room=r.id;box.dataset.task=st.task_id||'';box.replaceChildren(...body);
 if(!same)box.scrollTop=0;
 const log=box.querySelector('.technical pre');if(log&&logScroll)log.scrollTop=logScroll
}

function openInspector(id){
 inspectedRoom=id;delete $('inspector')?.dataset.pinnedIdle;renderInspector()
}

function paintJobs(){
 if(!board)return;
 for(const n of document.querySelectorAll('.node')){
  const id=n.dataset.id,r=room(id);if(!r)continue;
  const st=getRoomLiveState(id);
  n.classList.toggle('running',st.canvasState==='working');
  for(const cls of Object.values(STATE_CLASS))n.classList.remove(cls);
  if(STATE_CLASS[st.kind])n.classList.add(STATE_CLASS[st.kind]);
  const label={idle:st.reportedAt?st.op:'空闲',working:'工作中',waiting:['已暂停','排队中'].includes(st.op)?st.op:'等待',attention:'需处理'}[st.canvasState];
  n.dataset.state=st.canvasState;
  n.querySelector('.badge').textContent=st.canvasState==='idle'?st.badge||'':label;
  let meter=n.querySelector('.contextMeter');
  if(!meter&&st.context_usage){meter=contextMeter();n.append(meter)}
  const usage=meter&&showContext(meter,st.context_usage);
  n.title=[r.name,r.paused?'已暂停':'',n.querySelector('.nodeMissing')?.textContent,label,usage].filter(Boolean).join(' · ');
  n.setAttribute('aria-label',n.title);
 }
 paintJobEdges();
 if(inspectedRoom&&!$('inspector')?.hidden)renderInspector()
}
function paintJobEdges(){
 const activeEdges=[];
 for(const j of jobs){
  if(j.finished||j.done||j.status==='已暂停')continue;
  if(Array.isArray(j.active_edges))activeEdges.push(...j.active_edges);
  else if(j.status==='执行中'){
   for(const ar of (j.active_rooms||[j.active]))if(j.source&&ar)activeEdges.push({source:j.source,target:ar,kind:'dispatch'})
  }
 }
 document.querySelectorAll('#edges .wire').forEach(w=>{
  const {from,to}=w.dataset;
  if(!from||!to)return;
  const hit=activeEdges.find(ae=>(ae.source===from&&ae.target===to)||(ae.source===to&&ae.target===from));
  w.classList.toggle('flow',!!hit);
  w.classList.toggle('flow-fwd',!!hit&&hit.source===from);
  w.classList.toggle('flow-rev',!!hit&&hit.source===to);
  w.classList.toggle('flow-review',hit?.kind==='review')
 })
}
let jobBefore=0;
let polling=false,polledOnce=false,jobView=false,approvalKey='';
function adoptBoard(next){
 board=next;undo.length=redo.length=0;
 for(const id of selection)if(!room(id))selection.delete(id);
 if(link&&!room(link))link='';
 menu.hidden=true;draw();refreshPanels();
 window.RehearsalOffice?.onBoardChanged?.()
}
// 只打断需要人工处理的任务；审批本身已有对话框，不再重复弹提示。
function intervention(j){
 if(!j?.done||j.finished||j.approval)return '';
 if(j.uncertain)return TaskCenter.problem(j).title;
 if(j.status==='冷却重试中'||(!j.question&&!j.confirmation&&!relationAllowed('main',j.active||j.target,'send')))return '';
 if(j.status==='预算挂起')return '预算不足，请在任务详情中核对用量';
 if(j.confirmation||j.question)return '等待答复，请查看任务详情';
 return ['失败','已中断','超时'].includes(j.status)?TaskCenter.problem(j).title+' · 请查看任务详情':''
}
// 仅识别 files_flow.change 和 edit_tools._File 的单个普通文本差异。
// 仅新建源码可去掉差异头展示全文。未知格式、混合操作、删除和路径不符一律原样展开。
function plainApproval(a){
 const {title,detail}=a;
 if(typeof title!=='string'||typeof detail!=='string'||detail.length>65536||!detail.endsWith('\n')||
    a.scope&&!a.scope_label||Object.keys(a).some(k=>!['id','title','detail','owner','call','reason','scope','scope_label','applicant'].includes(k)))return;
 const [head,from,to,...lines]=detail.slice(0,-1).split('\n');
 if(!to?.startsWith('+++ '))return;
 const file=to.slice(4),sha=/^[0-9a-f]{64}$/;
 let target,before,after;
 if(title.startsWith('写入文件 ')){
  target=title.slice('写入文件 '.length);[before,after]=head.split(' → ');
  if(head!==before+' → '+after)return
 }else if(title==='精确编辑文件'){
  let info;try{info=JSON.parse(head)}catch{return}
  if(!info||info.path!==file||typeof info.folder!=='string'||!/^([Dd]\d+)?$/.test(info.folder)||
     Object.keys(info).some(k=>!['folder','path','before_sha','after_sha','target'].includes(k)))return;
  ({target,before_sha:before,after_sha:after}=info)
 }else return;
 const create=before==='MISSING',source=create&&/\.(?:js|mjs|ts|tsx|jsx|html?|css|py|kt|java|rs|go|cpp|c|h)$/i.test(file);
 if(typeof target!=='string'||!file||typeof before!=='string'||typeof after!=='string'||(!create&&!sha.test(before))||!sha.test(after)||before===after||
    from!=='--- '+(create?'/dev/null':file)||(!source&&!/(?:\.txt|\.md|\.rst|\.csv|\.tsv)$/i.test(file))||
    !/^(?:[a-z]:[\\\/]|\/(?!\/))/i.test(target)||/[\x00-\x1f\u202a-\u202e\u2066-\u2069]/.test(target)||
    /[\\/]\.|secret|password|credential|token|private[_-]?key|api[_-]?key|id_rsa|密码|口令|凭据|密钥|令牌/i.test(target)||
    !('/'+target.replaceAll('\\','/')).endsWith('/'+file.replaceAll('\\','/')))return;
 let added=0,removed=0,oldLeft=0,newLeft=0;
 for(const line of lines){
  const header=line.match(/^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@$/);
  if(header){
   if(oldLeft||newLeft)return;
   oldLeft=Number(header[1]??1);newLeft=Number(header[2]??1)
  }else if(line.startsWith('+')){added++;newLeft--}
  else if(line.startsWith('-')){removed++;oldLeft--}
  else if(line.startsWith(' ')){oldLeft--;newLeft--}
  else if(line!=='\\ 行尾无换行')return;
  if(oldLeft<0||newLeft<0)return
 }
 if(oldLeft||newLeft||!added||create&&removed)return;
 const preview=lines.filter(line=>line.startsWith('+')||!create&&line.startsWith('-')).map(line=>create?line.slice(1):line).join('\n');
 return {target,file,create,source,preview,summary:`新增 ${added} 行，移除 ${removed} 行`}
}
// 只压缩已知格式；无法确认目标时保留原请求。授权始终由后端按原始操作核对。
function approvalProgram(line){
 try{
  const args=JSON.parse(line);
  if(Array.isArray(args)&&args.every(x=>typeof x==='string')&&args[0]?.trim()&&!/[\x00-\x1f\u202a-\u202e\u2066-\u2069]/.test(args[0]))return args[0]+'（'+(args.length-1)+' 个参数）'
 }catch{}
}
function approvalImpact(a,plain){
 const title=String(a.title||''),detail=String(a.detail||''),[first,second,third,fourth]=detail.split('\n',4);
 const long=detail.length>240||detail.split('\n',7).length>6;
 if(plain)return [plain.create?'新建文件':'修改文件',plain.summary+'。'+(plain.source?'新建源码，请核对全文。':plain.create?'将创建新文件。':'将改写现有内容，请核对差异。'),plain.target];
 if(a.scope&&!a.scope_label)return ['本机权限','客户端可能读写文件或运行程序，请核对客户端及权限范围。'];
 if(title==='下载文件'||title==='查询下载来源')return [title==='下载文件'?'下载 · 新建文件':'下载 · 查询来源',
  '仅向所列站点发起 HTTPS 请求，不跟随跳转、不上传文件、不运行下载内容。',[first,second].filter(Boolean).join('\n'),'完整下载请求'];
 if(title==='确认高风险程序操作'){
  const program=approvalProgram(second);
  const fold=first&&program&&third===undefined?'完整命令和参数':'';
  return ['高风险 · 运行程序','将以本机权限执行，可能删除或覆盖文件、安装软件或向外发送数据。请核对命令及全部参数。',program?program+'\n工作目录：'+first:first&&'工作目录 '+first,fold]
 }
 if(title==='发送至生图模型并新建图片？')return ['高风险 · 付费生图','请核对发送给生图服务的提示词、参考图和保存位置。',first];
 if(title==='运行隔离网页自检')return ['高风险 · 运行网页代码','将用临时浏览器打开所列本地快照并执行指定操作，请核对入口、依赖和断言。',first];
 if(title==='运行 OIT 自检')return ['高风险 · 运行项目代码','将以当前用户权限运行本地项目代码，可能修改文件或访问网络。',first,first&&second==='将以当前用户权限运行本地项目代码。'&&third===undefined?'完整请求':''];
 if(title==='文件操作 delete'||title==='精确编辑文件'){
  let target;try{target=JSON.parse(first)?.target}catch{}
  if(title==='文件操作 delete')return ['高风险 · 删除文件','将删除目标文件，请核对路径和版本，不要假定可以恢复。',target];
  return ['核对文件修改','将改写目标文件。请核对路径、版本和完整差异。',target]
 }
 if(title.startsWith('写入文件 ')){
  const target=title.slice('写入文件 '.length);
  // 脚本、网页及敏感文件也能识别为新建，但不因此折叠正文或改变授权范围。
  if(/^MISSING → [0-9a-f]{64}$/.test(first)&&((second==='--- /dev/null'&&third?.startsWith('+++ '))||second==='空文件变更'))
   return ['新建文件','将创建新文件，请核对目标和完整内容。',target];
  return ['核对文件写入','可能覆盖原有内容，请核对目标和完整请求。',target]
 }
 if(title==='批量应用补丁')return ['批量编辑文件','可能改写多个文件。请逐一核对下方路径和差异。'];
 if(title.startsWith('允许调用外部 MCP')){
  const program=second?.startsWith('程序及参数：')&&approvalProgram(second.slice('程序及参数：'.length));
  const target=program&&third?.startsWith('工具：')&&program+'\n'+third;
  return ['高风险 · 外部工具','无法实施工作区隔离。外部程序可能使用本机权限并向外发送数据，请核对程序、工具和输入。',target,long&&target&&fourth?.startsWith('输入：')?'完整参数和输入':'']
 }
 if(title==='允许 Git 推送？')return ['高风险 · 对外推送','将向远端发送提交并更新远程分支，请核对仓库和分支。',first];
 if(/^允许 Git (暂存|提交)？$/.test(title))return ['修改本地仓库','请核对仓库、文件和本次变更范围。',first];
 if(title.startsWith('独立复核 · '))return ['发送复核资料','将把下列任务信息交给复核方，请核对接收方和内容。',title.slice('独立复核 · '.length),long?'完整复核资料':''];
 if(/^存入 .+ 的(个性|工作)记忆？$/.test(title))return ['更新员工记忆','可能影响员工今后的回答，请核对内容是否适合长期保留。',title.slice(3,-1),long?'完整记忆内容':''];
 if(title.startsWith('创建定时任务 · '))return ['启动后台任务','将按计划执行，可能持续消耗模型额度。请核对时间、频率和任务内容。',first,long&&first?'完整定时任务':''];
 return ['风险待核实','请核对操作、目标和完整内容。无法确认影响时，请先选择“稍后处理”。']
}
const approvalScopeHint=$('approvalScope').textContent;
function showApproval(j){
 const a=j.approval,plain=plainApproval(a),[risk,effect,target,fold]=approvalImpact(a,plain);
 const applicant=j.done===false&&a.applicant||room(j.active||j.target)?.name||a.applicant;
 $('approvalWho').textContent='申请员工：'+(applicant||'未识别');
 const title=String(a.title||'未标明'),inline=title.startsWith('写入文件 ')&&target&&title.endsWith(target);
 $('approvalTitle').textContent=inline?'操作：写入文件 · 目标：'+(plain?.create?plain.file:target):'操作：'+title;
 $('approvalTarget').textContent=inline?'':target?'目标：'+target:'目标及参数：请核对下方完整请求';
 $('approvalImpact').classList.toggle('plain',!!plain?.create&&!plain.source);
 $('approvalRisk').textContent=risk;$('approvalEffect').textContent=effect;
 if(a.reason)$('approvalEffect').prepend(el('div','风险原因：'+a.reason));
 const pre=$('approvalDetail'),toggle=$('approvalToggle'),label=plain?'完整差异与技术详情':fold;
 const preview=$('approvalPreview');
 preview.textContent=plain?.preview||'';preview.scrollTop=0;
 pre.textContent=(plain?.create?'目标：'+target+'\n':'')+(a.detail||'未提供完整请求，请先核实。');pre.scrollTop=0;
 const expand=open=>{
  preview.hidden=open||!plain;
  pre.hidden=!open;toggle.setAttribute('aria-expanded',String(open));
  toggle.textContent=label?(open?'收起':'展开')+label:''
 };
 toggle.hidden=!label;toggle.onclick=()=>expand(pre.hidden);expand(!label);
 $('approvalScope').textContent=approvalScopeHint;
 if(a.scope&&a.scope_label){
  const scope=el('div','本任务内允许：'+a.scope_label);scope.style.whiteSpace='pre-wrap';
  $('approvalScope').prepend(scope)
 }
 $('allowTask').textContent=a.shared_downloads?'允许所列员工共享以上下载权限':a.project_scopes?'允许本任务所列下载范围':'允许并不再询问同类请求';
 $('allowTask').hidden=!(a.scope&&a.scope_label)
}
const deferred=new Set(),resolvedApprovals=new Set();
let approvalView=null;
function sameApproval(old,j){
 if(!old||old.id!==j.id||old.active!==j.active||old.target!==j.target)return false;
 if(old.rev!==j.rev&&!(old.running&&j.done===false))return false;
 const a=old.approval,b=j.approval;
 return Object.keys(a).length===Object.keys(b).length&&Object.keys(b).every(k=>a[k]===b[k]||JSON.stringify(a[k])===JSON.stringify(b[k]))
}
function noticeSeen(j){
 if(!desktop||!j||document.hidden||!document.hasFocus())return;
 api('notice_seen',{id:j.id,rev:j.rev,approval:j.approval?.id}).catch(()=>{})
}
function openNotice(route){
 if(!route||!desktop)return;
 if(!board){storage.openNotice=route;return}
 if(document.querySelector('.modalPrompt[open],#room[open],#profiles[open],#areaEditor[open],#tools[open] [data-pending]')||saving||busy||drag){
  notify('当前编辑未结束，请稍后从任务或收件箱查看');return
 }
 if(route.canvas!==canvasId){switchTo(route.canvas,{notice:route});return}
 const job=jobs.find(j=>j.id===route.id);
 if(job?.approval){
  deferred.delete(job.approval.id);
  syncApproval(job.id)
 }else if(route.id)taskDetail(route.id);
 else $('inbox').click()
}
function syncApproval(preferred=''){
 const approvals=jobs.filter(j=>!j.finished&&j.approval?.id);
 const live=new Set(approvals.map(j=>j.approval.id));
 for(const ids of [deferred,resolvedApprovals])for(const id of ids)if(!live.has(id))ids.delete(id);
 const pending=approvals.find(j=>j.id===preferred&&!resolvedApprovals.has(j.approval.id))||
   approvals.find(j=>j.approval.id===approvalKey&&!deferred.has(j.approval.id)&&!resolvedApprovals.has(j.approval.id))||
   approvals.find(j=>!deferred.has(j.approval.id)&&!resolvedApprovals.has(j.approval.id));
 const d=$('approval');
 if(!pending){
  approvalKey='';approvalView=null;
  if(d.open)d.close();
  return
 }
 const a=pending.approval,key=a.id;
 if(d.open&&sameApproval(approvalView,pending)){
  // 兄弟分支推进时仅同步版本；申请、作用域和原始差异逐项不变才保留当前阅读位置。
  approvalView.rev=pending.rev;return
 }
 // 申请变化必须重新展示；旧按钮和迟到回执不能作用于新页面。
 const view=approvalView={id:pending.id,rev:pending.rev,running:pending.done===false,active:pending.active,target:pending.target,approval:{...a}},current=canvasId;
 const valid=()=>canvasId===current&&approvalView===view&&approvalKey===key&&d.open;
 approvalKey=key;d.querySelector('.planWarn')?.remove();showApproval(pending);
 const busy=value=>{for(const b of d.querySelectorAll('.bar button'))b.disabled=value};
 const close=()=>{approvalView=null;approvalKey='';d.close()};
 let submitting=false;
 const decide=async (accept,task_scope=false)=>{
  if(!valid()||submitting||task_scope&&!(a.scope&&a.scope_label))return;
  submitting=true;busy(true);
  try{
   await api('approve',{id:view.id,rev:view.rev,approval:key,accept,task_scope});
   if(valid()){resolvedApprovals.add(key);close();poll()}
  }catch(e){
   if(!valid())return;
   submitting=false;busy(false);
   d.querySelector('.planWarn')?.remove();
   $('approvalScope').after(el('div',e.message,'planWarn'));poll()
  }
 };
 const later=()=>{if(valid()&&!submitting){deferred.add(key);close()}};
 busy(false);
 $('allowTask').onclick=()=>decide(true,true);
 $('allow').onclick=()=>decide(true);$('deny').onclick=()=>decide(false);$('later').onclick=later;
 d.oncancel=e=>{e.preventDefault();later()};
 if(!d.open)d.showModal();
 $('later').focus({preventScroll:true});d.scrollTop=0;
 noticeSeen(pending)
}
let pollTimer,pollAgain=false,pollDelay=1200,catalogDue=0;
function resumePoll(){
 if(document.hidden)return;
 catalogDue=0;pollDelay=1200;poll()
}
async function poll(){
 if(!board)return;
 if(polling){pollAgain=true;return}
 clearTimeout(pollTimer);polling=true;
 try{
  const prev=new Map(jobs.map(j=>[j.id,j])),revision=board.revision;
  const current=canvasId;
  const known=Object.fromEntries(jobs.filter(j=>j.done||j.live_stamp).map(j=>[j.id,j.done?j.rev:j.live_stamp]));
  const knownMessages=Object.fromEntries(jobs.filter(j=>j.message_stamp&&j.message).map(j=>[j.id,j.message_stamp]));
  const request={revision,view:'updates',known,known_messages:knownMessages};
  if(!document.hidden&&Date.now()>=catalogDue&&catalog&&!$('profiles').open&&!$('room').open)request.catalog_version=catalog.version;
  const state=await api('jobs',request);
  if(current!==canvasId)return;
  if('catalog_version' in request){
   catalogDue=Date.now()+6000;
   if(state.catalog_changed&&catalog.version===request.catalog_version)syncCatalog()
  }
  if(state.system_defaults)systemDefaults=state.system_defaults;
  syncHistoryEpoch(current,state.history_epoch,state.auto_cleared);
  jobBefore=state.before;
  for(const j of state.jobs){
   const old=prev.get(j.id);
   if(j.message_stamp&&j.message_stamp===old?.message_stamp&&j.message==null)j.message=old.message
  }
  const changedRows=new Map(state.jobs.map(j=>[j.id,j]));
  jobs=state.ids?state.ids.map(id=>changedRows.get(id)||prev.get(id)).filter(Boolean):state.jobs;
  if(paused!==state.paused){paused=state.paused;refreshPanels()}
  if(state.board&&board.revision===revision&&!saving&&!busy&&!drag&&!areaDrag&&!drawing&&!document.querySelector('dialog[open]'))adoptBoard(state.board);
  const fresh=jobs.filter(j=>j.done&&prev.get(j.id)?.rev!==j.rev&&(!j.finished||prev.has(j.id)||polledOnce));
  const changed=jobs.filter(j=>!prev.has(j.id)||prev.get(j.id).rev!==j.rev||prev.get(j.id).status!==j.status||prev.get(j.id).calls!==j.calls||prev.get(j.id).room_states?.[j.active]?.op!==j.room_states?.[j.active]?.op);
  for(const w of windows.values()){
   if((fresh.length||changed.some(j=>w.watch(j)||(w.readonly&&!j.done))||(w.readonly&&changed.length))&&!w.node.hidden)w.history();
   w.updateStreams()
  }
  const firstPoll=!polledOnce;
  polledOnce=true;
  if(firstPoll&&window.location?.pathname==='/office')window.RehearsalOffice?.open?.();
  const alerts=[];
  for(const j of fresh){
   const message=intervention(j),old=prev.get(j.id);
   if(!message||(!old&&['失败','已中断','超时'].includes(j.status)&&!j.uncertain))continue;
   const sender=relationAllowed('main',j.active||j.target,'send')?room(j.active||j.target)?.name:'任务中心';
   if(message!==intervention(old)||j.question!==old?.question||j.active!==old?.active)alerts.push((sender||'任务')+' · '+message)
  }
  if(alerts.length)notify(alerts.length===1?alerts[0]:alerts.length+' 项任务需要处理，请查看任务列表');
  otherPending=state.other_pending||[];
  if(desktop&&storage.openNotice){
   const route=storage.openNotice;delete storage.openNotice;
   if(route.canvas===canvasId)openNotice(route)
  }else syncApproval();
  const decisions=jobs.filter(j=>!j.finished&&(j.approval||j.question||j.uncertain||['待确认','等待授权','预算挂起'].includes(j.status))).length+otherPending.length;
  $('tasks').textContent='任务'+(decisions?' '+decisions:'');
  $('tasks').title=decisions?decisions+' 项需要处理':'查看工作进度与历史';
  if(Number.isInteger(state.unread))$('inbox').textContent='收件箱'+(state.unread?' '+state.unread:'');
  paintJobs();window.RehearsalOffice?.sync?.();if(jobView&&$('tools').open)jobRows();
  const page=$('toolBody').firstElementChild;
  if(page?.dataset.task&&currentPage(page)){
   const job=jobs.find(j=>j.id===page.dataset.task);
   if(job&&job.rev>=Number(page.dataset.rev)){
     if(page.dataset.state!==detailState(job))taskDetail(job.id,true);
     if(!job.done){
      const live=page.querySelector('.taskLive');
      if(live)live.textContent=TaskCenter.progress(job,jobs);
      if(Number(page.dataset.rev)===job.rev&&!readingTask(page))page.syncNodes?.(job)
     }
    }
  }
  const active=jobs.some(j=>!j.done)||jobView&&$('tools').open;
  pollDelay=changed.length||active?1200:Math.min(6000,pollDelay*1.6)
 }catch(e){
  $('tasks').textContent='连接中断';pollDelay=Math.min(12000,pollDelay*2)
 }finally{
  polling=false;
  const delay=document.hidden?Math.max(6000,pollDelay):pollDelay;
  pollTimer=setTimeout(poll,pollAgain?0:delay);pollAgain=false
 }
}
function dialog(title){
 const d=$('tools'),body=el('div','');jobView=false;d.querySelector('h2').textContent=title;
 // 每页独占容器，迟到的响应只能修改已经移除的页面。
 $('toolBody').replaceChildren(body);d.scrollTop=0;
 if(!d.open)d.showModal();return body
}
function currentPage(body){return body.isConnected&&$('tools').open}
function jobRows(){
 const list=$('jobRows');if(!list)return;
 const groups=[[],[],[],[]];
 for(const j of [...jobs].reverse())groups[TaskCenter.group(j)].push(j);
 const signature=String(paused)+JSON.stringify(groups.map(group=>group.map(j=>[j.id,j.rev,j.active,j.approval?.id,j.title,TaskCenter.progress(j,jobs)])));
 if(list.dataset.signature===signature)return;
 list.dataset.signature=signature;
 const expanded=list.querySelector('.chatHistory')?.open,scroll=list.scrollTop;
 const focus=list.contains(document.activeElement)?document.activeElement.closest('.job')?.dataset.id:null;
 list.replaceChildren();
 const controls=$('jobControls');
 if(controls){
  controls.update??=TaskCenter.controls(controls,async()=>{await poll();if(controls.isConnected)$('tasks').click()},
   msg=>uiConfirm(msg,{title:'管理任务',ok:'确认',danger:true}),canvasId,board.rooms);
  controls.update(jobs,jobBefore,paused)
 }
 groups.forEach((group,i)=>{
  if(!group.length)return;
  const chat=i===3,section=el(chat?'details':'section','',chat?'chatHistory':'taskGroup');
  if(chat)section.open=!!expanded;
  section.append(el(chat?'summary':'h3',['需处理','正在工作','历史任务','历史聊天'][i]+' · '+group.length));
  for(const j of group){
   const line=el('div','','job taskRow');line.dataset.id=j.id;line.dataset.group=i;
   const open=button(TaskCenter.title(j,'任务 '+j.id.slice(0,8)),()=>taskDetail(j.id),'taskTitle');
   open.title=TaskCenter.publicText(j.title)||open.textContent;
   const label=chat&&j.created?new Date(j.created*1000).toLocaleString():TaskCenter.progress(j,jobs);
   line.append(open,el('span',room(j.active||j.target)?.name||'原员工','planMeta'),el('span',label,i===0?'tag pending':'tag'));
   if(!paused&&!j.done&&!j.finished&&(j.user_paused||TaskCenter.running(j))){
    line.append(button(j.user_paused?'恢复任务':'暂停任务',async()=>{
     try{await api('task_pause',{id:j.id,value:!j.user_paused});await poll()}
     catch(e){notify(e.message)}
    }))
   }
   if(j.approval)line.append(button('授权',()=>{deferred.delete(j.approval.id);poll()},'primary'));
   else if(i===0)open.classList.add('chosen');
   section.append(line)
  }
  list.append(section)
 });
 if(otherPending.length){
  const section=el('section','','taskGroup');section.append(el('h3','其他画布待处理 · '+otherPending.length));
  for(const route of otherPending)section.append(button(route.name+' · '+route.id.slice(0,8)+' ›',()=>openNotice(route),'taskTitle'));
  list.prepend(section)
 }
 if(!jobs.length&&!otherPending.length)list.textContent='暂无任务';
 if(focus)Array.from(list.querySelectorAll('.job')).find(n=>n.dataset.id===focus)?.querySelector('button')?.focus({preventScroll:true});
 list.scrollTop=scroll
}
function taskTabs(active){
 const tabs=el('div','','tabBar');
 tabs.append(
  button('任务',()=>$('tasks').click(),active==='tasks'?'chosen':''),
  button('评价',()=>openMetrics(),active==='metrics'?'chosen':'')
 );
 const header=el('div','','canvasBar');
 tabs.classList.add('taskTabs');
 tabs.append(button('共享记忆',openKnowledge),button('历史会话',()=>openArchive()));
 header.append(tabs);
 return header
}
$('tasks').onclick=()=>{
 const body=dialog('任务中心');jobView=true;
 const list=el('div',''),controls=el('div','');controls.id='jobControls';list.id='jobRows';body.append(taskTabs('tasks'),controls,list);jobRows();
 if(pollDelay>1200)poll()
};
function download(name,data){
 const a=el('a','');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
async function rewind(stack,other){
 if(!stack.length)return;const prev=board;
 if(await commit(g=>Object.assign(g,stack.at(-1),{revision:g.revision}),false)){stack.pop();other.push(prev);historyButtons()}
}
$('undo').onclick=()=>rewind(undo,redo);
$('redo').onclick=()=>rewind(redo,undo);
$('arrange').onclick=arrange;
function arrange(){
 commit(g=>{
  const levels=new Map([['main',0]]);
  for(const [k,v] of levels)for(const r of neighbors(k))if(!levels.has(r.id))levels.set(r.id,v+1);
  const last=Math.max(...levels.values())+1;
  for(let i=0;i<=last;i++){
   const rows=g.rooms.filter(r=>(levels.get(r.id)??last)===i);
   rows.forEach((r,j)=>{r.x=Math.round((j-(rows.length-1)/2)*285);r.y=i*165})
  }
 },true,{preserveAccess:true}).then(ok=>{if(ok)fit()})
}
async function removeMany(){
 const ids=new Set([...selection].filter(id=>id!=='main'&&room(id)&&!room(id).portal));
 if(!ids.size){notify('请选择普通员工');return}
 if(!await uiConfirm('删除所选 '+ids.size+' 名普通员工？',{title:'删除员工',ok:'删除',danger:true}))return;
 if(await commit(g=>{g.rooms=g.rooms.filter(r=>!ids.has(r.id));g.edges=g.edges.filter(e=>!e.some(id=>ids.has(id)))})){selection.clear();draw()}
}
async function switchTo(id,opts={}){
 if(switchingCanvas||id===canvasId)return;
 if(!opts.notice&&jobs.some(j=>!j.done)){notify('请等待任务完成或先取消');return}
 if($('room')?.open||$('profiles')?.open||$('areaEditor')?.open||document.querySelector('.modalPrompt[open]')||(opts.fromOffice&&document.querySelector('dialog[open]'))){
  notify('当前有未保存的编辑弹窗，已阻止切换画布');return
 }
 const w=windows.get('main');
 try{
  const draft=w?.snapshot();
  switchingCanvas=true;
  if(draft){
   if(!draftClient)throw Error('当前窗口不支持暂存草稿，请先发送或清空草稿');
   w.node.inert=true;
   await api('park_draft',{client:draftClient,draft})
  }
  // 新建、导入和应用方案都要在检查运行状态、暂存草稿之后才写盘。
  if(opts.create){
   if(jobs.some(j=>!j.done))throw Error('请等待任务完成或先取消');
   ({id}=await opts.create());
   if(opts.initial)storage['plannerDraft-'+id]=JSON.stringify(opts.initial)
  }
  if(opts.notice)storage.openNotice={canvas:id,id:opts.notice.id};
  storage.orchestraCanvas=id;saveView(true)
 }catch(e){
  switchingCanvas=false;if(w)w.node.inert=false;
  if(opts.create&&id){$('tools').close();notify('画布已创建，请从画布列表切换：'+e.message)}
  else fail(e)
 }
}
async function newCanvas(graph,imported=false,presetName=''){
 const name=presetName||await uiPrompt('输入新画布名称','',{title:'新建画布',maxLength:40});
 if(!name||!name.trim())return;
 return switchTo(null,{create:()=>api('new_canvas',{graph,name:name.trim(),imported})})
}
function template(type){
 const g=structuredClone(board);delete g.auto_defaults;g.relations=[];g.areas=[];g.rooms=[{id:'main',name:'main',x:0,y:-140,profile:'',agent:false,color:'jade',memory:''}];g.edges=[];
 const names=type===1?['项目经理','开发','审查']:type===2?['资料整理','独立审查']:[];
 names.forEach((name,i)=>{
  g.rooms.push({id:'unit'+i,name,x:type===1&&i===0?0:(i-(type===1?1.5:.5))*290,y:type===1&&i>0?200:30,profile:'',agent:false,color:['jade','blue','gold'][i],memory:'职责：'+name,delegate:type===1&&i===0});
  g.edges.push([type===1&&i>0?'unit0':'main','unit'+i])
 });
 return g
}
const canvasThemes={jade:['松绿','#156351','#f6f8f5'],blue:['海蓝','#2f6c99','#f3f7fb'],gold:['琥珀','#9e6f20','#fbf8f0'],rose:['玫瑰','#a64d63','#fbf4f6'],violet:['紫藤','#6f509c','#f7f4fb'],slate:['石青','#455d69','#f4f6f7']};
function navMenu(id,entries){
 const rect=$(id).getBoundingClientRect();
 popup({clientX:rect.left,clientY:rect.bottom+6},entries)
}
$('newMenu').onclick=()=>navMenu('newMenu',[
 ['新建员工',()=>create()],[drawing?'取消绘制':'绘制工作区',()=>{
  if(canvas.hidden)window.RehearsalOffice?.close();
  if(!canvas.hidden)toggleDrawing()
 }]]);
$('boards').onclick=()=>canvasPage();
if($('office'))$('office').onclick=()=>{if(drawing||areaDrag)endAreaDraw();window.RehearsalOffice?.toggle?.()};
document.querySelector('header .brand')?.addEventListener('click',()=>{if(window.RehearsalOffice?.isOpen?.())window.RehearsalOffice.close()});
const windowId='wf_'+Math.random().toString(36).slice(2)+Date.now().toString(36);
async function canvasPage(tab='list'){
 if(!board)return;
 const body=dialog('画布'),tabs=el('div','','tabBar');
 for(const [key,label] of [['list','切换画布'],['settings','画布属性'],['links','跨画布连接'],['more','更多']]){
  tabs.append(button(label,()=>canvasPage(key),key===tab?'chosen':''))
 }
 body.append(tabs);
 let meta;try{meta=await api('canvas_meta')}catch(e){fail(e);return}
 if(!currentPage(body))return;
 const cur=meta.find(m=>m.id===canvasId)||meta[0];
 if(tab==='list'){
 const bar=el('div','','canvasBar');
 for(const m of meta)bar.append(button(m.name,()=>m.id===canvasId?$('tools').close():switchTo(m.id),canvasId===m.id?'chosen':''));
 bar.append(button('＋ 新建画布',()=>openNewCanvas('manual'),'primary newCanvasBtn'));
 body.append(bar);return
 }
 if(tab==='more'){
  const saveRow=el('div','','bar');
  saveRow.append(button('导入画布',()=>openNewCanvas('import')),button('导出画布',()=>download('orchestra.json',board)));
  body.append(saveRow);
  if(canvasId!=='default')saveRow.append(button('删除此画布',async()=>{
   if(!await uiConfirm('删除画布“'+cur.name+'”？将同时移除对端画布的外交官。',{title:'删除画布',ok:'删除',danger:true}))return;
   const res=await api('delete_canvas');storage.orchestraCanvas=res.fallback||'default';saveView(true)
  },'danger'));
  return
 }
 if(tab==='settings'){
 const minutes=el('input','');minutes.type='number';minutes.min=1;minutes.max=1440;minutes.required=true;
 minutes.value=Math.max(1,Math.round((board.seconds||600)/60));
 const resourceOptions=canvasResources();
 const auxiliary=el('select'),lAux=el('label','轻量辅助模型');
 auxiliary.name='auxiliary_profile';auxiliary.add(new Option('不使用 · 员工自填',''));
 for(const p of catalog.rows)if(p.provider==='api'&&p.protocol!=='cli'&&p.id.startsWith('oit:')){
  auxiliary.add(new Option(p.name+(p.model?' · '+p.model:''),p.id))
 }
 const selected=board.auxiliary_profile||'';
 if(selected&&![...auxiliary.options].some(o=>o.value===selected))auxiliary.add(new Option('配置已失效 · 员工自填',selected));
 auxiliary.value=selected;lAux.append(auxiliary);
 const defaults=autoEditor([board.auto_defaults||{}],true),autoBox=el('details','','roomSec');
 autoBox.append(el('summary','默认自动策略'),defaults.panel);
 const lMin=el('label','任务总时长（分钟）');lMin.append(minutes);
 const nameInput=el('input','');nameInput.maxLength=40;nameInput.value=cur?.name||'';
 let theme=board.theme||'jade',bg=board.bg||'';
 const dots=el('div','','themeDots');
 const bgInput=el('input','');bgInput.type='color';bgInput.value=bg||canvasThemes[theme]?.[2]||'#f6f8f5';
 const renderDots=()=>{
  dots.replaceChildren(...Object.entries(canvasThemes).map(([k,[label,color]])=>{
   const b=button(theme===k?'✓':'',()=>{theme=k;if(!bg)bgInput.value=canvasThemes[k][2];renderDots()},'themeDot'+(theme===k?' chosen':''));
   b.style.backgroundColor=color;b.title=label;b.setAttribute('aria-label',label);return b
  }))
 };
 renderDots();
 const bgRow=el('div','','bgRow');
 bgInput.onchange=()=>{bg=bgInput.value};
 bgRow.append(el('span','背景色'),bgInput,button('恢复主题默认',()=>{bg='';bgInput.value=canvasThemes[theme]?.[2]||'#f6f8f5'}));
 const saveRow=el('div','','bar');
 saveRow.append(button('保存画布设置',async()=>{
  const nextName=nameInput.value.trim();if(!nextName){notify('请填写画布名称');return}
  try{
   if(!minutes.reportValidity()||!defaults.valid())return;
   const options=resourceOptions.value();if(!options)return;
   const res=await api('update_canvas',{...options,name:nextName,theme,bg,seconds:Number(minutes.value)*60,
    auxiliary_profile:auxiliary.value,auto_defaults:defaults.apply({}),revision:board.revision});
   adoptBoard(res.board);
   if(currentPage(body))$('tools').close();notify('画布设置已保存')
  }catch(e){fail(e)}
 },'primary'));
 const lName=el('label','画布名称');lName.append(nameInput);
 body.append(lName,lAux,lMin,el('span','主题颜色'),dots,bgRow,autoBox,resourceOptions.panel,saveRow);return
 }
 const linkedIds=new Set(cur?.linked||[]);
 if(linkedIds.size){
  const chips=el('div','','bar');chips.style.flexWrap='wrap';chips.style.justifyContent='flex-start';
  for(const pid of linkedIds){
   const peer=meta.find(m=>m.id===pid);if(!peer)continue;
   const chip=el('span','','portalChip'),dot=el('i','');
   dot.style.backgroundColor=canvasThemes[peer.theme||'jade']?.[1]||'#156351';
   chip.append(dot,el('span',peer.name),
    button('前往',()=>switchTo(pid)),
    button('断开',async()=>{
     if(!await uiConfirm('断开与“'+peer.name+'”的拼接？两端外交官会一并移除。',{title:'断开拼接',ok:'断开',danger:true}))return;
     try{const res=await api('unlink_canvas',{peer:pid});adoptBoard(res.board);if(currentPage(body))canvasPage('links')}catch(e){fail(e)}
    },'danger'));
   chips.append(chip)
  }
  body.append(chips)
 }
 const others=meta.filter(m=>m.id!==canvasId&&!linkedIds.has(m.id));
 if(others.length){
  const linkRow=el('div','','bar'),peerSel=el('select','');peerSel.style.margin='0';
  for(const m of others)peerSel.append(new Option(m.name,m.id));
  linkRow.append(peerSel,button('拼接画布',async()=>{
   try{const res=await api('link_canvas',{peer:peerSel.value});adoptBoard(res.board);notify('已创建双向外交官');if(currentPage(body))canvasPage('links')}catch(e){fail(e)}
  },'primary'));
  body.append(linkRow)
 }else if(!linkedIds.size){
  body.append(el('div','暂无其他画布可拼接。','planMeta'))
 }
}
function openNewCanvas(tab='manual',savedForm=null){
 if(locked())return;
 const body=dialog('新建画布');
 const tabs=el('div','','tabBar');
 tabs.append(
  button('手动新建',()=>openNewCanvas('manual'),tab!=='ai'?'chosen':''),
  button('AI 生成工作流',()=>openNewCanvas('ai',savedForm),tab==='ai'?'chosen':'')
 );
 body.append(button('‹ 返回画布',()=>$('boards').click()),tabs);
 if(tab==='ai'){
  renderPlannerForm(body,savedForm);
  return
 }
 const nameInput=el('input','');nameInput.maxLength=40;nameInput.placeholder='例如：研究工作台';
 const source=el('select','');
 source.append(...options({blank:'空白画布',copy:'复制当前画布',import:'从 JSON 导入'},'blank'));
 const imp=el('input','');imp.type='file';imp.accept='.json';imp.hidden=true;
 const impLabel=el('div','','planMeta');
 imp.onchange=()=>{impLabel.textContent=imp.files[0]?'已选择：'+imp.files[0].name:''};
 const impBtn=button('选择 JSON 文件',()=>imp.click());impBtn.hidden=true;
 source.onchange=()=>{impBtn.hidden=source.value!=='import';if(source.value!=='import')impLabel.textContent=''};
 if(tab==='import'){source.value='import';source.onchange()}
 const createBtn=button('创建画布',async()=>{
  const name=nameInput.value.trim();if(!name){notify('请填写画布名称');return}
  if(source.value==='import'){
   if(!imp.files[0]){notify('请先选择 JSON 文件');return}
   try{await newCanvas(JSON.parse(await imp.files[0].text()),true,name)}catch(e){fail(e)}
   return
  }
  await newCanvas(source.value==='copy'?board:template(0),false,name)
 },'primary');
 const lName=el('label','画布名称'),lSrc=el('label','起始内容');
 lName.append(nameInput);lSrc.append(source);
 body.append(lName,lSrc,imp,impBtn,impLabel,createBtn);
 nameInput.focus()
}
document.onkeydown=e=>{
 if(window.RehearsalOffice?.handleKeyDown?.(e))return;
 if(e.defaultPrevented||e.isComposing||document.querySelector('dialog[open]'))return;
 const panel=e.target.closest('.chatPanel:not([hidden])');
 if(e.key==='Escape'){
  if(!menu.hidden){menu.hidden=true;return}
  const top=[...windows.values()].filter(v=>!v.node.hidden).sort((a,b)=>+b.node.style.zIndex- +a.node.style.zIndex)[0];
  if(panel){top?.close();return}
  if(!canvas.hidden){
   if(drawing||areaDrag){endAreaDraw();return}
   if(!$('inspector').hidden){$('inspector').querySelector('button')?.click();return}
   if(link){link='';draw();return}
   if(selection.size){endSelection();return}
  }
  top?.close();return
 }
 if(canvas.hidden||drag||areaDrag||drawing||panel||e.altKey||e.target.isContentEditable||
    e.target.closest('input,textarea,select,#inspector,#menu'))return;
 const key=e.key.toLowerCase();
 if(e.ctrlKey&&(key==='z'||key==='y')){
  e.preventDefault();(key==='y'||e.shiftKey?$('redo'):$('undo')).click()
 }else if(e.key==='Delete'&&selection.size&&!e.repeat){e.preventDefault();removeMany()}
};
let viewWidth=canvas.clientWidth,viewHeight=canvas.clientHeight;
window.onresize=()=>{
 const width=canvas.clientWidth,height=canvas.clientHeight;if(!width||!height)return;
 if(board){ox+=(width-viewWidth)/2;oy+=(height-viewHeight)/2;view()}
 viewWidth=width;viewHeight=height;
 for(const {node} of windows.values())if(!node.hidden)place(node,node.offsetLeft,node.offsetTop)
};
if(!desktop){
 window.addEventListener('message',ev=>{
  if(ev.origin!==location.origin)return;
  const m=ev.data||{};
  if(m.type==='select_canvas'&&m.canvas&&m.canvas!==canvasId&&(!m.targetWindow||m.targetWindow===windowId)&&typeof switchTo==='function'){
   switchTo(m.canvas,{fromOffice:true})
  }
 });
}
if(wfChannel){
 wfChannel.onmessage=ev=>{
  const m=ev.data||{};
  if(m.type==='select_canvas'&&m.canvas&&m.canvas!==canvasId&&m.targetWindow===windowId&&typeof switchTo==='function'){
   switchTo(m.canvas,{fromOffice:true})
  }
 };
 wfChannel.postMessage({type:'workflow_opened',canvas:canvasId,windowId});
 window.addEventListener('pagehide',()=>wfChannel.postMessage({type:'workflow_closed',windowId}));
 window.addEventListener('beforeunload',()=>wfChannel.postMessage({type:'workflow_closed',windowId}));
}
api('board',{resume_draft:draftClient}).then(data=>{
 ({board,available,catalog,paused}=data);systemDefaults=data.system_defaults||{};
 if(!desktop&&window.opener){
  try{window.opener.postMessage({type:'workflow_ready',windowId,canvas:canvasId},location.origin)}catch{}
 }
  // 旧版剖面图的视口偏移不适用于平面坐标，首次打开时重新居中。
  const legacyMode=storage['viewMode-'+canvasId];delete storage['viewMode-'+canvasId];
  let v;if(legacyMode!=='iso')try{v=JSON.parse(storage['view-'+canvasId]||'null')}catch{}
  if(Array.isArray(v)&&v.length===3&&v.every(Number.isFinite)&&v[0]>=.05&&v[0]<=2){[scale,ox,oy]=v;view()}else fit();
 draw();catalogDue=Date.now()+6000;poll();
 window.addEventListener('focus',resumePoll);document.addEventListener('visibilitychange',resumePoll);
 if(data.draft){openPanel('main',data.draft);return}
 const draftRaw=storage['plannerDraft-'+canvasId];
 if(draftRaw){
  delete storage['plannerDraft-'+canvasId];saveView();
  try{
   const draft=JSON.parse(draftRaw);
   if(draft&&draft.message){
    openPanel('main');const mw=windows.get('main');
    if(mw?.applyDraft(draft))notify('已预填首条任务，核对后点击发送')
   }
  }catch(e){}
 }
}).catch(e=>{if(canvasId!=='default'){delete storage.orchestraCanvas;saveView(true)}else fail(e)});


let syncing=false;
async function syncCatalog(){
 if(!catalog||syncing||saving||areaDrag||drag||$('profiles').open||$('room').open||document.hidden)return;
 syncing=true;
 try{
  const version=catalog.version,latest=await api('catalog',{version});
  if(!latest.unchanged&&catalog.version===version&&!$('profiles').open&&!$('room').open&&!drag&&!areaDrag){
   catalog=latest;draw();
   for(const w of windows.values())if(!w.node.hidden)w.refresh()
  }
 }catch(e){fail(e)}finally{syncing=false}
}

// 待确认、授权与故障都属于原任务；任何恢复操作都带上看到的版本。
async function taskAction(j,op,fields={}){
 const page=$('toolBody').firstElementChild;
 try{
  await api(op,{id:j.id,rev:j.rev,...fields});
  if(page&&currentPage(page))$('tools').close();
  await poll();
  if(!fields.form_id)notify(op==='cancel'?'已请求取消':'已提交续办');
  return true
 }catch(e){if(fields.form_id)throw e;fail(e);return false}
}
function receiptBadge(c){
 const names={delivered:'已送达',read:'已读取',executed:'已执行'};
 const badge=el('span',names[c.status]||c.status,'tag draft');
 badge.title=Object.keys(names).filter(k=>c[k+'_at']).map(k=>names[k]+' '+new Date(c[k+'_at']*1000).toLocaleString()).join('\n');
 return badge
}
function acceptsInstructions(target,source){
 const r=room(target);
 return target!=='main'&&!r?.portal&&(r?.overrides?.[source]||r?.policy)!=='receive'
}
function canInterject(n){
 return !n.coordinator&&['执行中','等待子任务','等待并行子任务'].includes(n.state)&&n.action!=='notice'&&acceptsInstructions(n.target,n.source)
}
function recoveryText(j){
 const r=j?.recovery;
 if(!r)return '';
 const lines=[];
 if(r.operation)lines.push('操作：'+r.operation);
 for(const t of r.targets||[]){
  const alias=t.folder||'D1';
  const loc=t.path?`${alias}/${t.path}`:alias;
  const sha=t.expected_sha?`（预期摘要 ${t.expected_sha}）`:'';
  lines.push(`目标：${loc}${sha}`);
 }
 if(r.verification_label)lines.push('核对状态：'+r.verification_label);
 return lines.join('\n')
}
async function retryTask(j,{backup=false,rebuild=false,profile='',message}={}){
 let applied=false;
 if(j.uncertain){
  const warning='上次操作可能已执行，请先核实文件和外部操作。确认已核实？';
  const detail=recoveryText(j);
  if(!await uiConfirm([warning,detail,j.error].filter(Boolean).join('\n'),{title:'核实操作状态',ok:'已核实'}))return;
  const decision=message?'“已执行”将记录为已完成，“未执行”则按补充指示重新处理。':'选择“已执行”则跳过，“未执行”则重新申请。';
  applied=await uiConfirm('上次操作是否已完成？'+decision,{title:'确认操作结果',ok:'已执行',cancel:'未执行',dismiss:'取消'});
  if(typeof applied!=='boolean')return
 }
 const renew=j.needs_renew??Boolean(j.error?.includes('任务超时'));
 if(renew&&!await uiConfirm('按画布设置延长任务时长或调用上限？',{title:'延长时长',ok:'延长并继续'}))return;
 if(backup&&!await uiConfirm('将当前子任务及其资料交给备用配置处理？',{title:'切换备用配置',ok:'切换'}))return;
 return taskAction(j,'retry',{backup,rebuild,profile:profile||undefined,verified:j.uncertain,applied,renew,message})
}
// 信息表只在本次对话框中保留输入；选择路径不会读取文件，打开链接也不会自动勾选确认。
function openInfoForm(j){
 const spec=j.form,canvas=canvasId,who=j.active||j.target;
 if(!spec?.id||j.rev==null||j.finished||j.approval||j.status!=='待确认')return notify('任务已变化，请重新选择');
 const d=el('dialog','','modalPrompt infoForm'),body=el('div','','infoFields'),bar=el('div','','bar');
 const status=el('div','','planWarn');status.setAttribute('role','alert');status.hidden=true;
 const heading=el('h2',spec.title||'信息表');d.setAttribute('aria-label',heading.textContent);
 d.append(el('div',[room(who)?.name||who,j.title||j.task].filter(Boolean).join(' · '),'planMeta'),heading);
 if(typeof j.question==='string'&&j.question&&j.question!==spec.title)d.append(el('p',j.question,'promptMsg'));
 d.append(body,status,bar);
 const entries=new Map(),ref={id:j.id,rev:j.rev,form_id:spec.id};
 let busy=false;
 function warn(message){status.textContent=message;status.hidden=false;status.scrollIntoView({block:'nearest'})}
 function refresh(){
  // 条件只能依赖前面的可见字段，隐藏分支中的旧答案永不提交。
  const values=Object.create(null);
  for(const {field,box,read} of entries.values()){
   const cond=field.when,v=cond&&values[cond.field];
   box.hidden=!!cond&&!(Array.isArray(v)?v.includes(cond.value):v===cond.value);
   if(box.hidden)continue;
   const answer=read();
   if(answer!==undefined&&answer!==''&&(!Array.isArray(answer)||answer.length))values[field.id]=answer
  }
  return values
 }
 function lock(active){busy=active;body.inert=active;for(const b of bar.children)b.disabled=active}
 async function run(action){
  if(busy)return;
  status.hidden=true;
  const live=jobs.find(x=>x.id===j.id);
  if(canvasId!==canvas||live&&(live.rev!==j.rev||live.form?.id!==spec.id||live.finished))return warn('任务已变化，请关闭后重新选择');
  lock(true);
  try{await action()}catch(e){warn(e.message)}finally{lock(false)}
 }
 function add(field){
  const {type,id,label,required,options=[],default:value}=field;
  const secret=/密码|口令|验证码|动态码|密钥|令牌|私钥|助记词|恢复码|会话凭据|身份凭证|password|passwd|passphrase|passcode|cookie|secret|apikey|privatekey|verificationcode|token|otpcode|(?:^|[^a-z])(?:otp|pwd|pin|cvv)(?![a-z])/i;
  if(!id||entries.has(id)||field.when&&!entries.has(field.when.field)||[id,label].some(s=>secret.test(s.normalize('NFKC').replace(/[\s_.-]/g,''))))throw Error('请勿提供登录凭据');
  const box=el('div','','infoField'),caption=el('label',label+(required?' *':''));box.append(caption);
  let input,read;
  const check=(name,on=false)=>{
   const label=el('label',''),c=el('input','');c.type='checkbox';c.checked=on;label.append(c,name);box.append(label);return c
  };
  const open=target=>run(async()=>{
   const res=await api('form_open',{...ref,field:id});
   if(target&&res?.value){target.value=res.value;refresh()}
  });
  if(type==='multi'){
   const checks=options.map(name=>check(name,Array.isArray(value)&&value.includes(name)));
   input=checks[0];read=()=>options.filter((_,i)=>checks[i].checked)
  }else if(type==='login'||type==='link'){
   const url=new URL(field.url);
   if(url.protocol!=='https:'||url.username||url.password||url.hash||url.search)throw Error('无效的 HTTPS 地址');
   const b=button((type==='login'?'前往登录':'打开网页')+' ↗',()=>open(),'chosen');
   const line=el('div','','infoOpen'),domain=el('bdi',url.host);domain.dir='ltr';line.append(domain,b);box.append(line);
   input=check(type==='login'?'我已完成登录':'我已查看网页');read=()=>input.checked||undefined
  }else{
   if(type==='select'||type==='boolean'){
    input=el('select','');input.add(new Option('请选择',''));
    if(type==='boolean')input.append(new Option('是','true'),new Option('否','false'));
    else for(const name of options)input.add(new Option(name,name))
   }else if(['text','textarea','number','date','time','file','directory'].includes(type)){
    input=el(type==='textarea'?'textarea':'input','');
    if(type==='textarea'){input.rows=3;input.maxLength=4000}
    else if(type==='number'){
     input.type=type;input.step='any';input.min=field.min??Number.MIN_SAFE_INTEGER;input.max=field.max??Number.MAX_SAFE_INTEGER
    }else if(type==='date'||type==='time')input.type=type;
    else input.maxLength=512;
    input.autocomplete='off';input.spellcheck=false
   }else throw Error('当前版本不支持此字段');
   input.value=value??'';input.required=!!required;
   if(type==='file'||type==='directory'){
    const line=el('div','','infoOpen');line.append(input,button(type==='file'?'选择文件':'选择目录',()=>open(input),'chosen'));box.append(line)
   }else box.append(input);
   read=()=>!input.value?'':type==='boolean'?input.value==='true':type==='number'?input.valueAsNumber:input.value.trim()
  }
  if(!input)throw Error('缺少可用选项');
  if(input.parentNode.tagName!=='LABEL'){input.id='info-'+uid();caption.htmlFor=input.id}
  else{caption.id='info-'+uid();box.setAttribute('role','group');box.setAttribute('aria-labelledby',caption.id)}
  entries.set(id,{field,box,input,read});body.append(box)
 }
 function send(declined){
  const values=declined?{}:refresh();
  if(!declined)for(const {box,field,input} of entries.values()){
   if(box.hidden)continue;
   const value=values[field.id];input.setCustomValidity('');
   if(field.required&&value===undefined)input.setCustomValidity('请完成此项');
   if(typeof value==='string'&&/(?:\bBearer\s+\S+|-----BEGIN [\w ]*PRIVATE KEY|\bsk-[\w-]{16,}|(?:password|passwd|api[_-]?key|cookie|token|secret|密码|验证码)\s*[:：=])/i.test(value))input.setCustomValidity('请勿提交登录凭据');
   if(!input.reportValidity())return
  }
  return run(async()=>{
   if(await taskAction(j,'respond',{form_id:spec.id,values,declined}))d.close(declined?'declined':'sent')
  })
 }
 const submit=button('提交并继续',()=>send(false),'primary');
 bar.append(button('拒绝',()=>send(true),'danger'),button('暂不处理',()=>d.close()),submit);
 try{
  for(const field of spec.fields)add(field);
  if(!entries.size)throw Error('信息表为空');
  body.oninput=body.onchange=refresh;refresh()
 }catch{body.replaceChildren();submit.hidden=true;warn('信息表无效或涉及登录凭据，无法填写')}
 d.oncancel=e=>{if(busy)e.preventDefault()};
 d.onclose=()=>{
  if(d.contains($('notice')))document.body.append($('notice'));
  d.remove();if(d.returnValue)notify(d.returnValue==='declined'?'已拒绝信息请求':'已提交答复')
 };
 document.body.append(d);d.showModal()
}
// 在原任务上操作，既不借用发送框草稿，也不回退到新建任务。待处理项始终使用看到的版本。
function instructionButton(j,target,node,targets=[],draft=''){
 if(j.finished||j.approval||['等待授权','预算挂起'].includes(j.status))return;
 const retry=TaskCenter.retryable(j),reply=!retry&&!!(j.form||j.question);
 const who=reply||retry?j.active||j.target:target;
 if(!reply&&!acceptsInstructions(who,node?.source||j.source))return;
 if(!reply&&!retry&&(!TaskCenter.running(j)||!target))return;
 if(reply&&j.form)return button('填写信息表',()=>openInfoForm(j),'primary');
 const label=draft?'请主管安排返工':reply?'答复':retry?'补充指示并继续':'补充指示';
 return button(label,async()=>{
  if((reply||retry)&&j.rev==null){notify('缺少任务版本，请刷新后再试');return}
  let current=node;
  if(!reply&&!retry&&!current){
   // 同一员工可能有并行节点；仅向当前对话对应的主管直发节点插话。
   const {state,nodes}=await api('task_detail',{id:j.id});
   const matches=nodes.filter(n=>n.target===target&&n.source==='main'&&canInterject(n));
   if(!TaskCenter.running(state)||matches.length!==1){notify('当前无法直接插话，请查看任务详情');return}
   current=matches[0]
  }
  const prompt=reply?j.question:[j.title||j.task,retry?'按新指示续办，不再执行原请求中尚未开始的工具操作。':'',j.uncertain?TaskCenter.problem(j).hint:''].filter(Boolean).join('\n');
  let field;
  if(targets.length>1){
   field=el('select','');field.setAttribute('aria-label','接收人');
   for(const n of targets){
    const name=room(n.target)?.name||n.target;
    const suffix=targets.some(t=>t!==n&&t.target===n.target)?' · '+(TaskCenter.publicText(n.message)||'任务').slice(0,36):'';
    field.add(new Option(name+suffix,n.id))
   }
   field.value=current.id
  }
  const message=(await uiPrompt(prompt,draft,{title:field?label:label+' · '+(room(who)?.name||who),field,multiline:true,messageLimit:24000,ok:reply?'答复并继续':retry?'补充并继续':'发送'}))?.trim();
  if(field){current=targets.find(n=>n.id===field.value);target=current.target}
  if(!message)return;
  if(reply)return taskAction(j,'respond',{message});
  if(retry)return retryTask(j,{message});
  const receipt=await api('interject',{id:j.id,target,node:current.id,message});
  notify(receipt.user_paused?'已请求暂停当前任务':'插话已送达');poll()
 },reply?'primary':'')
}
async function changeTaskModel(j){
 const r=room(j.active||j.target);
 if(!r)return notify('请先核对任务的组织变更');
 const {state,nodes=[]}=await api('task_detail',{id:j.id});
 if(state.rev!==j.rev)return notify('任务已变化，请重新选择');
 const active=nodes.find(n=>n.target===r.id&&!n.coordinator&&['失败','已中断','受阻'].includes(n.state));
 const current=active?.profile||(j.backup?r.backup:r.profile);
 const candidates=profiles().filter(p=>p.id!==current&&profileAvailable(p));
 if(!candidates.length)return notify('没有其他可用配置');
 const d=el('dialog','','modalPrompt'),label=el('label','切换配置'),choice=el('select','');
 for(const p of candidates)choice.add(new Option(p.name+(p.model?' · '+p.model:'')+(p.id===r.backup?'（备用）':''),p.id));
 label.append(choice);
 const bar=el('div','','bar');bar.append(button('取消',()=>d.close()),button('切换并继续',()=>d.close('apply'),'primary'));
 d.append(el('h2','更换模型并继续'),label,bar);document.body.append(d);
 const apply=await new Promise(resolve=>{
  d.onclose=()=>{d.remove();resolve(d.returnValue==='apply')};d.showModal();choice.focus()
 });
 if(apply)return retryTask(j,{profile:choice.value})
}
function addTaskActions(line,j,manage=line){
 if(j.finished)return;
 if(j.approval)line.append(button('查看授权',()=>{deferred.delete(j.approval.id);poll()},'primary'));
 else if(TaskCenter.retryable(j)){
  const issue=TaskCenter.problem(j),cooling=j.status==='冷却重试中',r=room(j.active),guide=instructionButton(j);
  if(cooling&&j.resume_at)line.append(el('span','将于 '+new Date(j.resume_at*1000).toLocaleTimeString()+' 自动重试','planMeta'));
  const preferred=guide&&issue.guide;
  const retry=button(cooling?'立即重试':j.needs_renew?'延长并继续':issue.loop?'继续任务':'重试',()=>retryTask(j),issue.rebuild||preferred?'':'primary');
  if(issue.rebuild)line.append(button('重建上下文',()=>retryTask(j,{rebuild:true}),'primary'));
  line.append(retry);
  if(issue.loop&&profiles().some(p=>profileAvailable(p)&&p.id!==(j.backup?r?.backup:r?.profile)))line.append(button('更换模型',()=>changeTaskModel(j)));
  if(guide){if(preferred)guide.classList.add('primary');line.append(guide)}
  if(!issue.loop&&issue.backup&&r?.backup&&r.backup!==r.profile&&!j.backup)line.append(button('切换备用',()=>retryTask(j,{backup:true})))
 }else if(j.form||j.question){
  const reply=instructionButton(j);if(reply)line.append(reply)
 }
 manage.append(button('取消任务',async()=>{if(await uiConfirm('取消整个任务及未完成的子任务？已执行的操作不会撤销。',{title:'取消任务',ok:'取消任务',danger:true}))return taskAction(j,'cancel')},'danger'))
}
const artStatusClass={'草稿':'draft','待审':'pending','已驳回':'rejected','已通过':'approved','已交付':'delivered'};
function showFileHistory(taskId,rows){return fileHistoryPage(taskId,rows)}
// 独立于任务版本轮询，页面替换后不再更新旧元素。
setInterval(()=>{
 if($('tools').open)for(const line of $('toolBody').querySelectorAll('.taskClock'))line.tick?.()
},1000);
function detailState(j){return [j.rev,TaskCenter.status(j),j.approval?.id].join(':')}
function taskFold(key,label,cls=''){
 const d=el('details','',cls);d.dataset.fold=key;d.append(el('summary',label));return d
}
function taskNodes(records,actions,state,nodes,message,answer){
 const depth=new Map();
 const targets=TaskCenter.running(state)&&!state.question?nodes.filter(canInterject):[];
 if(targets.length){
  const preferred=targets.find(n=>!n.parent)||targets[0];
  const instruction=instructionButton(state,preferred.target,preferred,targets);
  if(instruction)actions.append(instruction)
 }
 for(const n of nodes){
  const d=el('div','','job'),level=(depth.get(n.parent)??-1)+1;depth.set(n.id,level);
  d.style.marginLeft=Math.min(6,level)*14+'px';
  const head=el('div','','bar'),who=room(n.target)?.name||n.target;
  head.append(el('b',who+' · '+n.state));
  if(n.communication)head.append(receiptBadge(n.communication));
  if(n.coordinator)head.append(el('span','协同批次 ×'+(state.batch_targets?.length||0),'tag draft'));
  if(n.recipient&&state.required_rooms?.includes(n.target))head.append(el('span','必选','tag pending'));
  if(n.alias)head.append(el('span','步骤 '+n.alias,'tag draft'));
  if(n.live_op)head.append(el('span',n.live_op,'tag pending'));
  if(n.waiting_batch?.length)head.append(el('span','并行汇总 ×'+n.waiting_batch.length,'tag pending'));
  else if(n.batch)head.append(el('span','并行子任务','tag draft'));
  d.append(head);
  if(n.message&&(level||n.message!==message))d.append(el('pre',n.message));
  if(!n.parent&&n.output&&![answer,n.error,state.error,state.question].includes(n.output))d.append(el('pre',n.output));
  if(n.parent)head.append(button('子任务详情',()=>taskDetail(state.id,false,n.id)));
  function info(key,raw,label){
   const detail=TaskCenter.technical(raw,label);detail.dataset.fold=key+':'+n.id;d.append(detail)
  }
  if(n.recent_ops?.length)info('ops',n.recent_ops.join('\n'),'最近操作');
  if(n.tool_names)info('tools',[n.transport,n.tool_names.join('、')||'未启用宿主工具'].filter(Boolean).join('\n'),'工具 · '+n.tool_names.length+' 项');
  if(n.directory)info('dir',n.directory,'独立目录');
  if(n.error&&n.error!==state.error)info('error',n.error,TaskCenter.problem(n).title+' · 技术信息');
  records.append(d)
 }
}
// 等待新快照时保留旧页，渲染完成后原位替换，按提交时的交互状态恢复，不抢其他弹窗焦点。
function replaceTaskDetail(prev,body){
 const dialog=$('tools'),scroll=dialog.scrollTop,focus=document.activeElement;
 const foldKey=n=>n.closest('[data-fold]')?.dataset.fold;
 const expanded=new Set(Array.from(prev.querySelectorAll('details[open][data-fold]'),foldKey));
 const analysis=body.querySelector('.taskAnalysis');
 if(analysis&&expanded.has('analysis')){analysis.open=true;analysis.ontoggle()}
 for(const d of body.querySelectorAll('details[data-fold]'))if(expanded.has(d.dataset.fold))d.open=true;
 let next;
 if(prev.contains(focus)){
  const match=n=>n.tagName===focus.tagName&&foldKey(n)===foldKey(focus)&&
    (!n.matches('button')||n.textContent===focus.textContent);
  const peers=box=>[...box.querySelectorAll('button,summary,pre,select,input,textarea,a')].filter(match);
  next=peers(body)[peers(prev).indexOf(focus)]
 }
 // 对比中的选项按成果编号恢复，避免新增成果时悄悄换掉用户选中的版本。
 for(const old of prev.querySelectorAll('.diffBar[data-compare]')){
  const line=body.querySelector(`.diffBar[data-compare="${old.dataset.compare}"]`);
  if(!line)continue;
  const selects=line.querySelectorAll('select');
  old.querySelectorAll('select').forEach((from,i)=>{
   const to=selects[i];
   if(to&&[...to.options].some(o=>o.value===from.value))to.value=from.value;
   else if(to&&!to.options.length)to.dataset.previous=from.value
  })
 }
 const timeline=prev.querySelector('.tlBox')?.scrollTop,log=body.querySelector('.tlBox');
 prev.replaceWith(body);
 if(timeline&&log)log.scrollTop=timeline;
 next?.focus({preventScroll:true});dialog.scrollTop=scroll
}
function readingTask(page){
 const selection=getSelection();
 return page.querySelector('[data-pending]')||selection&&!selection.isCollapsed&&page.contains(selection.anchorNode)
}
// 子任务沿用当前快照。页面栈仅存节点编号和滚动位置，轮询后重新按编号取值。
function taskTree(body,process,state,nodes,summary,stack,diag={},plan,artifacts){
 const sampled=performance.now(),times=new Map((diag.node_times||[]).map(t=>[t.id,t]));
 const usage=TaskCenter.aggregate(diag.turn_usage||[],r=>r.node);
 const liveNodes=new Map();
 function actual(n){return liveNodes.get(n.id)||n}
 function statusOf(n){
  if(state.status==='已暂停'&&!summary.returned(n))return '已暂停';
  if(actual(n).kind==='queued'||n.state==='待处理')return '排队中';
  return actual(n).node_state||n.state
 }
 const byId=new Map(nodes.map(n=>[n.id,n])),batches=new Map();
 const name=n=>room(n.target)?.name||n.target;
 const view=el('section','','nodeDetail');
 body.append(view);
 function navigate(id){
  const top=body.nodeStack.at(-1);
  top.scroll=$('tools').scrollTop;
  top.open=[...view.querySelectorAll('details[open]')].map(d=>d.dataset.fold);
  const index=id?body.nodeStack.findIndex(s=>s.id===id):-1;
  if(index>=0)body.nodeStack.length=index+1;
  else if(id)body.nodeStack.push({id});else body.nodeStack.pop();
  render();
  $('tools').scrollTop=body.nodeStack.at(-1).scroll||0
 }
 function link(n,label,cls=''){
  const b=button(label,()=>navigate(n.id),'nodeLink '+cls);
  b.dataset.node=n.id;return b
 }
 function row(n){
  const flags=[statusOf(n)];
  if(n.error)flags.push(TaskCenter.problem(n).title);
  if(n.review_status)flags.push(n.review_status);
  if(summary.next.has(n.id))flags.push('已续办');
  else if(summary.inherited.has(n.id))flags.push(summary.returned(n)?'待复核':'返工中');
  const b=link(n,'','staffRow');
  b.dataset.tone=summary.issues.includes(n)?'issue':summary.returned(n)?'done':'active';
  b.append(el('b',[name(n),n.alias].filter(Boolean).join(' · ')));
  b.dataset.liveRow=n.id;
  const op=actual(n).op??n.live_op;
  const title=op&&op!==statusOf(n)&&!summary.returned(n)&&!state.finished&&state.status!=='已暂停'?TaskCenter.publicText(op):'';
  const calls=actual(n).calls??n.calls;
  b.append(el('span',title.slice(0,60)||(calls?calls+' 次调用':''),'staffOp'),el('span',flags.filter(Boolean).join(' · '),'staffState'),el('span','›','staffArrow'));
  return b
 }
 for(const n of nodes.filter(n=>n.parent)){
  const key=n.parent+':'+(n.batch_id||n.id);
  if(!batches.has(key))batches.set(key,[]);
  const group=batches.get(key);group.number??=batches.size;group.push(n)
 }
 function groups(container,owner){
  const groups=[...batches.values()].filter(([n])=>owner?n.parent===owner.id:!byId.get(n.parent)?.parent);
  if(!groups.length)return;
  container.append(el('h3','下级员工'));
  const history=taskFold('past:'+(owner?.id||'root'),'历史派工');
  for(const group of groups.reverse()){
   const i=group.number;
   const old=group.every(n=>summary.next.has(n.id)||n.review_status==='已验收'||n.review_status==='接受限制');
   const box=old?history:container;
   if(batches.size>1||group.length>1){
    const count=group.filter(summary.returned).length;
    const blocked=group.filter(n=>n.state==='受阻').length;
    const batch=el('div','','batchHeading');
    batch.append(el('b','第 '+i+' 批'),el('span','回执 '+count+'/'+group.length+(blocked?' · 受阻 '+blocked+' 项':'')));
    box.append(batch)
   }
   for(const n of group){
    if(!old&&summary.next.has(n.id))history.append(row(n));
    else box.append(row(n))
   }
  }
  if(history.childElementCount>1)container.append(history)
 }
 function render(){
  view.replaceChildren();
  const top=body.nodeStack.at(-1),n=byId.get(top.id);
  body.classList.toggle('viewNode',!!n);
  if(!n){body.nodeStack=[body.nodeStack[0]];return}
  const bar=el('div','','bar staffHeader');
  bar.append(button('‹ 返回',()=>navigate()),el('b',name(n)+' · '+statusOf(n),'nodeState'));
  if(TaskCenter.running(state)&&canInterject(n)){
   const add=instructionButton(state,n.target,n);
   if(add)bar.append(add)
  }
  view.append(bar);
  const timing=times.get(n.id);
  if(timing)view.append(TaskCenter.nodeClock(timing,diag,(performance.now()-sampled)/1000));
  if(usage.has(n.id))view.append(el('div',TaskCenter.usageText(usage.get(n.id)),'planMeta'));
  const parent=byId.get(n.parent);
  if(parent?.parent&&parent.id!==body.nodeStack.at(-2)?.id)view.append(link(parent,'主管 · '+name(parent)+' ›'));
  view.append(el('h3','任务要求'),el('pre',n.message||'未记录'));
  if(n.write_paths?.length)view.append(el('div','拟修改 · '+n.write_paths.join('、'),'planMeta'));
  const reports=parent?.progress_reports?.filter(r=>r.node_id===n.id)||[];
  if(reports.length){
   const log=taskFold('reports:'+n.id,'阶段汇报 · '+reports.length);
   for(const report of reports)log.append(el('pre',report.message));
   view.append(log)
  }
  if(!summary.returned(n)&&!state.finished)view.append(el('div',state.status==='已暂停'?'':actual(n).op??n.live_op??'','planMeta nodeOp'));
  if(n.recent_ops?.length){
   const log=taskFold('recent:'+n.id,'最近操作');log.append(el('pre',n.recent_ops.join('\n')));view.append(log)
  }
  if(n.error)view.append(el('pre',n.error,'planWarn'));
  if(n.output){
   view.append(el('h3',summary.returned(n)?'原始交付':'当前输出'));
   const out=el('div','','taskAnswer');rich(out,n.output,n.target);view.append(out);
   if(n.supervisor_read!=null){
    view.append(el('div',(n.supervisor_read?'主管已读全文':'主管尚未读完')+' · 用户'+(n.review_status||'待验收'),'planMeta'));
    const review=taskFold('review:'+n.id,'记录验收结论'),actions=el('div','','bar');
    for(const status of ['已验收','需返工','接受限制','待验收']){
     if(status===(n.review_status||'待验收')||status==='已验收'&&n.state!=='已完成')continue;
     actions.append(button(status,async()=>{
      if(review.dataset.pending)return;
      review.dataset.pending='1';
      try{
       await api('review_delivery',{id:state.id,rev:state.rev,node:n.id,revision:n.output_revision,status});
       if(currentPage(body))await taskDetail(state.id)
      }catch(e){fail(e)}finally{delete review.dataset.pending}
     }))
    }
    review.append(actions);view.append(review)
   }
  }
  const previous=byId.get(n.previous_task_id),next=summary.next.get(n.id);
  if(!next&&n.action==='delegate'&&n.output&&summary.returned(n)&&TaskCenter.running(state)&&parent&&canInterject(parent)&&parent.tool_names?.includes('follow_up')){
   const request=instructionButton(state,parent.target,parent,[],
    '请核对「'+name(n)+'」的交付，使用 follow_up 接续原任务（task_id='+n.id+'）返工，保留已完成的部分。需要补充的内容：');
   if(request)view.append(request)
  }
  if(previous)view.append(link(previous,'上次派工 · '+previous.state+' ›'));
  if(next)view.append(link(next,'后续返工 · '+next.state+' ›'));
  groups(view,n);
  for(const d of view.querySelectorAll('details'))d.open=!!top.open?.includes(d.dataset.fold)
 }
 body.nodeStack=stack;
 for(const n of summary.issues.filter(n=>byId.get(n.parent)?.parent))process.append(link(n,[name(n),n.state,n.error&&TaskCenter.problem(n).title,
  summary.inherited.has(n.id)?'返工待核对':n.review_status].filter(Boolean).join(' · ')+' ›','planWarn'));
 groups(process,null);
 const stages=process.querySelector('.stageList');if(stages)process.append(stages);
 const panel=TaskCenter.analysisPanel(diag,nodes,plan,navigate);
 if(panel)process.append(panel);
 render();
 // 同一持久化版本内只刷新活动文案，保留正在阅读的内容和焦点。
 body.syncNodes=job=>{
  const changed=new Set(liveNodes.keys());
  liveNodes.clear();
  for(const signal of Object.values(job.room_states||{})){
   if(signal.node_id&&byId.has(signal.node_id)){
    liveNodes.set(signal.node_id,signal);changed.add(signal.node_id)
   }
  }
  for(const b of body.querySelectorAll('[data-live-row]')){
   if(!changed.has(b.dataset.liveRow))continue;
   const fresh=row(byId.get(b.dataset.liveRow));
   b.dataset.tone=fresh.dataset.tone;
   if(b.textContent!==fresh.textContent)b.replaceChildren(...fresh.childNodes)
  }
  const n=byId.get(body.nodeStack.at(-1).id);
  if(n){
   const status=view.querySelector('.nodeState'),op=view.querySelector('.nodeOp');
   status.textContent=name(n)+' · '+statusOf(n);
   if(op)op.textContent=job.status==='已暂停'?'':actual(n).op??n.live_op??''
  }
  const line=process.querySelector('.workSummary span');
  if(line){
   const text=TaskCenter.summary(job,nodes,artifacts).text;
   if(line.textContent!==text){
    line.textContent=text;
    const preview=process.querySelector('.workPreview');if(preview)preview.textContent=text
   }
  }
 };
 body.syncNodes(state)
}
async function taskDetail(id,background=false,nodeId=''){
 const prev=$('toolBody').firstElementChild,same=prev?.dataset.task===id&&currentPage(prev);
 if(background&&(!same||prev.refreshing||readingTask(prev)))return;
 const page=same?prev:dialog('任务详情'),token=page.refreshing={};
 try{
  const {nodes=[],runs=[],events=[],criterion,completion_report,work_plan,state,ended,diagnostics:diag,tool_queue,stage_report,cached_results,artifacts=[],timeline=[],file_revisions=[],branches=[],delivery=[]}=await api('task_detail',{id});
  if(page.refreshing!==token||!currentPage(page)||same&&state.rev<Number(prev.dataset.rev))return;
  if(background&&readingTask(page))return;
  const body=same?el('div',''):page,bar=el('div','','bar');
  Object.assign(body.dataset,{task:id,state:detailState(state),rev:String(state.rev)});
  body.className='taskDetail';
  const root=nodes.findLast(n=>!n.parent),message=root?.message||state.message||state.title;
  const who=room(state.active||state.target)?.name;
  $('tools').querySelector('h2').textContent=TaskCenter.title(state,'任务详情');
  const live=jobs.find(j=>j.id===id&&j.rev===state.rev&&!j.done);
  bar.append(button('‹ 任务列表',()=>$('tasks').click()),el('b',TaskCenter.progress(live||state,jobs),'taskLive'));
  if(who)bar.append(el('span',who,'planMeta'));
  const active=state.active||state.target;
  const signal=(live||state).room_states?.[active];
  const usage=signal?signal.context_usage:nodes.findLast(n=>n.target===active)?.context_usage;
  if(usage){const meter=contextMeter();showContext(meter,usage);bar.append(meter)}
  const clock=TaskCenter.clock(diag,state);
  bar.classList.add('taskHeader');
  if(clock)bar.append(clock)
  body.append(bar);
  const process=taskFold('work','工作过程','taskWork'),options=taskFold('more','更多操作','taskMore');
  const actions=el('div','','bar taskActions'),tools=el('div','','bar');
  options.append(tools);
  if(!state.finished&&state.scoped_approvals>0)tools.append(button('撤销本任务授权',async()=>{
   await api('revoke_approvals',{id,rev:state.rev});
   if(currentPage(body))await taskDetail(id);
   notify('已撤销本任务授权')
  }));
  const adjust=button('组织调整',()=>openOrgAdjust(id,state));
  if(!state.finished&&state.done)tools.append(adjust);
  tools.append(button('创建分支',()=>openBranchDialog(id,nodes,state)));
  if(file_revisions.length)tools.append(button('文件历史',()=>showFileHistory(id,file_revisions),'chosen'));
  if(state.approval)body.append(el('div',state.approval.title,'planWarn'));
  if(state.question&&state.question!==state.budget_warning)body.append(el('pre',state.question,'job taskQuestion'));
  if(TaskCenter.retryable(state)||state.uncertain||(state.error&&state.status!=='已取消')){
   const hint=TaskCenter.problem(state).hint;
   const rec=state.uncertain?recoveryText(state):'';
   body.append(el('div',rec?hint+'\n'+rec:hint,'planWarn'))
  }
  if(state.error||state.stall_report?.reason){
   const raw=TaskCenter.technical([...new Set([state.error,state.stall_report?.reason].filter(Boolean))].join('\n'));
   raw.dataset.fold='error';options.append(raw)
  }
  for(const text of state.schedule_warnings||[])body.append(el('div',text,'planWarn'));
  if(message||state.task||criterion){
   const request=taskFold('request','原始任务');
   if(state.task&&state.task!==message)request.append(el('div',state.task,'planMeta'));
   if(message)request.append(el('pre',message));
   if(criterion)request.append(el('pre','验收条件：'+criterion));
   options.append(request)
  }
  if(state.calls)options.append(el('div',state.calls+' 次调用','planMeta'));
  taskUsage(state.status==='预算挂起'||state.budget_warning?body:options,state);
  addTaskActions(actions,state,tools);
  if(!state.finished&&state.done){
   api('org_diff',{id}).then(d=>{
    if(!d.changed||!currentPage(body))return;
    const warn=el('div','','planWarn bar');
    adjust.textContent='核对并调整';adjust.classList.add('primary');
    warn.append(el('span','画布或配置已变化'+(d.escalated?'（含权限扩大）':'')+'，需核对确认后方可续办'),adjust);
    bar.after(warn)
   }).catch(()=>{})
  }
  const report=completion_report||state.completion_report;
  const summary=TaskCenter.summary(live||state,nodes,artifacts);
  if(nodes.some(n=>n.parent)){
   const preview=el('span',summary.text,'workPreview');
   process.firstChild.append(preview)
  }
  const overview=el('div','','workSummary');
  overview.append(el('b','工作摘要'),el('span',summary.text));
  process.append(overview);
  if(stage_report&&!state.question?.includes(stage_report))process.append(el('div',stage_report,'planMeta'));
  if(work_plan?.stages?.length){
   const stages=work_plan.stages.map((s,i)=>({status:s.status,title:TaskCenter.publicText(s.title)||'阶段 '+(i+1),note:TaskCenter.publicText(s.note)}));
   if(stages.some((s,i)=>s.title!==work_plan.stages[i].title||s.note!==(work_plan.stages[i].note||''))){
    const raw=TaskCenter.technical(work_plan.stages.map(s=>[s.status,s.title,s.note].filter(Boolean).join(' · ')).join('\n'),'完整阶段记录');
    raw.dataset.fold='stages';options.append(raw)
   }
   const done=stages.filter(s=>s.status==='已完成').length;
   const current=stages.find(s=>s.status==='受阻')||stages.find(s=>s.status==='进行中')||stages.find(s=>s.status==='待办');
   const blocked=current?.status==='受阻';
   if(current&&(!state.finished||blocked)&&!report?.missing_items?.some(m=>m.startsWith('阶段'+current.status+'：'+current.title)))body.append(el('div',current.status+'：'+current.title+(blocked&&current.note?' · '+current.note:''),blocked?'planWarn':'taskStage'));
   const list=el('section','','stageList');
   list.append(el('h3','阶段进度 '+done+'/'+stages.length));
   const meter=el('progress','');meter.max=stages.length;meter.value=done;meter.setAttribute('aria-label','阶段进度');
   list.append(meter);
   for(const s of stages){
    const item=el('div','','stageItem');item.dataset.status=s.status;
    item.append(el('span',s.status),el('div',s.title+(s.note?' · '+s.note:'')));list.append(item)
   }
   process.append(list)
  }
  if(report?.review){
   const risk=report.risk&&report.risk+'风险',review=TaskCenter.publicText(report.review);
   if(!review){
    const raw=TaskCenter.technical(report.review,'完整复核意见');raw.dataset.fold='review';options.append(raw)
   }
   (report.risk==='低'&&report.ok?process:body).append(el('div',[report.type,risk,review||'请在更多操作中查看完整复核意见'].filter(Boolean).join(' · '),report.risk==='高'?'planWarn':'planMeta'))
  }
  const listed=state.partial&&report?.missing_items?.length&&report.missing_items.every(m=>root?.output?.includes('- '+m));
  if(report&&!report.ok&&!listed){
   const box=el('div','','planWarn');box.append(el('b','完工核对：'+(report.status||'待核对')));
   for(const m of new Set([...(report.missing_items||[]),...(report.gaps||[])]))box.append(el('div','· '+m));
   body.append(box)
  }
  // 兼容旧宿主的节选快照，优先使用最后一个根节点的交付。
  const result=root?.output||state.result;
  const answer=result&&![state.error,root?.error,state.question].includes(result)?result:'';
  if(nodes.length){
   const records=taskFold('nodes','节点记录');
   taskNodes(records,actions,state,nodes,message,answer);options.append(records)
  }
  const stage=body.querySelector('.taskStage');
  if(stage&&actions.childElementCount===1){
   const focus=el('div','','taskFocus');stage.replaceWith(focus);focus.append(stage,actions)
  }else if(actions.childElementCount)body.append(actions);
  if(answer){
   const out=el('div','','taskAnswer');rich(out,answer,root?.target);body.append(out)
  }
  if(state.finished&&file_revisions.length){
   const paths=[...new Set(file_revisions.map(r=>r.rel_path).filter(Boolean))];
   if(paths.length)body.append(el('div','变更文件 · '+paths.slice(0,4).join('、')+(paths.length>4?' 等 '+paths.length+' 项':''),'planMeta'))
  }
  if(state.branch_of||state.branch_label||branches.length){
   const line=el('div','','bar');
   if(state.branch_of)line.append(button('↑ 返回源任务 '+state.branch_of.slice(0,6),()=>taskDetail(state.branch_of),'chosen'));
   if(state.branch_label)line.append(el('span','分支标签：'+state.branch_label,'tag draft'));
   for(const b of branches)line.append(button((b.branch_label||b.id.slice(0,6))+' · '+b.status,()=>taskDetail(b.id)));
   options.append(line)
  }
  if(artifacts.length){
   body.append(el('h3','交付成果'));
   for(const a of artifacts){
    const card=el('div','','job artCard'),top=el('div','','bar');
    const title=el('b',`${a.name} · v${a.version}（${a.kind}）`);
    const badge=el('span',a.status,'tag '+(artStatusClass[a.status]||'draft'));
    top.append(title,badge,button('新窗口阅读',()=>openReader(a.kind==='code'&&!a.name.includes('.')?a.name+'.code':a.name,a.content),'readDoc'));
    card.append(top,el('div',`产出：${room(a.room)?.name||a.room}`+(a.reviewer?`　|　审查：${room(a.reviewer)?.name||a.reviewer}`:''),'planMeta'));
    if(a.review_notes)card.append(el('div','审查意见：'+a.review_notes,'planMeta'));
    if(a.content&&a.content!==answer){
     const det=taskFold('art:'+a.id,'查看内容');det.append(el('pre',a.content));card.append(det)
    }
    body.append(card)
   }
   if(artifacts.length>=2){
    const diffBar=el('div','','bar diffBar'),selA=el('select',''),selB=el('select',''),diffOut=el('div','');
    for(const a of artifacts){
     selA.append(new Option(`${a.name} v${a.version} (${a.status})`,a.id));
     selB.append(new Option(`${a.name} v${a.version} (${a.status})`,a.id))
    }
    selB.selectedIndex=artifacts.length-1;
    const btn=button('对比差异',async()=>{
     try{
      const res=await api('artifact_diff',{task:id,left:selA.value,right:selB.value});
      diffOut.replaceChildren(el('pre',res.diff))
     }catch(e){fail(e)}
    });
    diffBar.dataset.compare='local';diffBar.append(selA,selB,btn);options.append(diffBar,diffOut)
   }
   if(branches.length){
    const cb=el('div','','bar diffBar'),selCur=el('select',''),selBr=el('select',''),selBrArt=el('select',''),cbOut=el('div','');
    for(const a of artifacts)selCur.append(new Option(`当前：${a.name} v${a.version}`,a.id));
    for(const b of branches)selBr.append(new Option(`分支：${b.branch_label||b.title.slice(0,18)}`,b.id));
    const loadBrArts=async()=>{
     selBrArt.replaceChildren();
     try{
      const selected=selBr.value,bd=await api('task_detail',{id:selected});
      if(!currentPage(body)||selBr.value!==selected)return;
      for(const a of bd.artifacts||[])selBrArt.append(new Option(`${a.name} v${a.version}`,a.id));
      if(!selBrArt.options.length)selBrArt.append(new Option('该分支暂无成果',''));
      if([...selBrArt.options].some(o=>o.value===selBrArt.dataset.previous))selBrArt.value=selBrArt.dataset.previous;
      delete selBrArt.dataset.previous
     }catch(e){fail(e)}
    };
    selBr.onchange=loadBrArts;
    options.addEventListener('toggle',()=>{if(options.open&&!selBrArt.options.length)loadBrArts()});
    cb.append(selCur,selBr,selBrArt,button('跨分支对比',async()=>{
     if(!selBrArt.value){notify('所选分支暂无成果');return}
     try{
      const res=await api('artifact_diff',{task:id,right_task:selBr.value,left:selCur.value,right:selBrArt.value});
      cbOut.replaceChildren(el('pre',res.diff))
     }catch(e){fail(e)}
    }));
    cb.dataset.compare='branch';options.append(cb,cbOut)
   }
  }
  const history=taskFold('history','历史记录');
  if(delivery.length){
   history.append(el('h3','本次启动后的提醒'));
   const labels={created:'已生成',restored:'恢复待办',submitted:'已提交系统',shown:'系统报告展示',clicked:'点击提醒',foreground:'前台静默',fallback:'任务栏回退',expired:'系统回执超时',failed:'系统提醒失败',seen:'应用内查看',processed:'已处理或失效'};
   for(const row of delivery){
    const stages=Object.entries(row).sort((a,b)=>a[1]-b[1]);
    history.append(el('div',new Date(stages[0][1]*1000).toLocaleTimeString()+' · '+stages.map(([k])=>labels[k]||k).join(' → ')))
   }
  }
  if(runs.length){
   history.append(el('h3','执行记录'));
   for(const [stamp,status] of runs)history.append(el('div',new Date(stamp*1000).toLocaleString()+' · '+status))
  }
  if(timeline.length){
   history.append(el('h3','时间线'));
   const box=el('div','','tlBox');
   for(const ev of timeline){
    const row=el('div','','tlRow');
    row.append(el('small',new Date(ev.stamp*1000).toLocaleTimeString()),el('b',ev.actor||room(ev.room)?.name||ev.room),el('span',({work_checkpoint:'进度保存',delivered:'已送达',read:'已读取',executed:'已执行',follow_up:'追加要求',progress_report:'进度汇报',broadcast_down:'广播',interject_queued:'插话',circuit_open:'通信熔断',escalate:'升级',manager_request:'业务请示',manager_decision:'主管决定'})[ev.kind]||ev.kind,'tag draft'),el('span',ev.summary));
    box.append(row)
   }
   history.append(box)
  }
  if(events.length)history.append(el('h3','运行日志'),el('pre',events.join('\n')));
  if(history.childElementCount>1)options.append(history);
  const clear=state.done&&cached_results&&button('清理工具缓存',async()=>{
   if(!await uiConfirm('删除本任务可分页取回的历史工具结果和定位索引？保留任务、执行凭证和文件历史。',{title:'清理工具缓存',ok:'清理',danger:true}))return;
   if(!currentPage(body))return;
   await api('clear_tool_results',{id,rev:state.rev,confirmed:true});if(currentPage(body))taskDetail(id)
  });
  const diagnostics=TaskCenter.diagnostics(diag||{},tool_queue,clear);
  if(diagnostics){diagnostics.dataset.fold='diagnostics';options.append(diagnostics)}
  body.append(process,options);
  const stack=nodeId&&nodes.find(n=>n.id===nodeId)?.parent?[{},{id:nodeId}]:same&&prev.nodeStack||[{}];
  taskTree(body,process,state,nodes,summary,stack,diag,work_plan,artifacts);
  if(same)replaceTaskDetail(prev,body);
  if(nodeId)$('tools').scrollTop=0;
  if(!background&&delivery.length&&!$('approval').open)noticeSeen(state)
 }catch(e){if(!background&&currentPage(page))fail(e)}
 finally{if(page.refreshing===token)delete page.refreshing}
}
async function openOrgAdjust(taskId,state){
 const body=dialog('动态组织调整');
 body.append(button('‹ 返回任务详情',()=>taskDetail(taskId)));
 try{
  const diff=await api('org_diff',{id:taskId});
  body.append(el('h3','A. 核对组织变更与人工转派'));
  if(diff.changed){
   const box=el('div','',diff.escalated?'planAccess':'job');
   box.append(el('b',diff.escalated?'检测到变更（含权限或授权扩大，请仔细核对）':'检测到画布或配置变更'));
   for(const line of diff.summary||[])box.append(el('div',line,'planMeta'));
   body.append(box)
  }else body.append(el('div','当前画布与任务快照一致，无需重绑定；仍可人工转派当前节点。','planMeta'));
  const toSel=el('select','');toSel.append(new Option('保持当前员工不变',''));
  for(const c of diff.reassign_candidates||[])toSel.append(new Option('转派给：'+c.name,c.id));
  if(diff.uncertain){toSel.disabled=true;body.append(el('div','存在未核实的外部操作，不能直接转派或续办。请返回详情核实。','planWarn'))}
  const replyInput=el('textarea','');replyInput.rows=2;replyInput.placeholder='不转派并继续时须填写答复';
  toSel.onchange=()=>{replyInput.hidden=!!toSel.value};
  const ackLabel=el('label',''),ackChk=el('input','');ackChk.type='checkbox';
  ackLabel.append(ackChk,'我已核对上述组织变化，确认重绑定并作废旧授权令牌');
  const reason=el('input','');reason.placeholder='调整备注（可选）';reason.maxLength=80;
  const doRebind=async resume=>{
   if(!ackChk.checked){notify('请先勾选确认');return}
   if(resume&&state.status==='待确认'&&!toSel.value&&!messageFits(replyInput))return;
   if(resume&&state.status==='待确认'&&!toSel.value&&!replyInput.value.trim()){
    replyInput.focus();return notify('待确认任务续办请填写答复内容')
   }
   try{
    await api('rebind_task',{id:taskId,rev:diff.rev,confirm:true,reassign_to:toSel.value,
     reason:reason.value.trim(),resume,message:replyInput.value.trim()});
    notify(resume?'已重绑定并提交续办':'已重绑定任务');await poll();if(currentPage(body))taskDetail(taskId)
   }catch(e){fail(e)}
  };
  const lTo=el('label','转派目标'),lReason=el('label','备注');lTo.append(toSel);lReason.append(reason);
  const barA=el('div','','bar');barA.append(button('仅重绑定',()=>doRebind(false)));
  if(!diff.uncertain&&!state.form&&state.status!=='预算挂起')barA.append(button('重绑定并继续',()=>doRebind(true),'primary'));
  body.append(lTo,lReason,state.status==='待确认'&&!state.form?replyInput:el('div',''),ackLabel,barA);
  body.append(el('h3','B. 动态增派新员工（默认 L0 禁用文件访问）'));
  const rName=el('input','');rName.maxLength=40;rName.placeholder='例如：补充审查 / 临时测试';
  const rProf=el('select','');rProf.append(new Option('暂不绑定',''),...profiles().map(p=>new Option(p.name,p.id)));
  const rParent=el('select','');
  for(const r of board.rooms)if(!r.portal)rParent.append(new Option(r.id==='main'?'main（主管）':r.name,r.id,false,r.id===(state.target||'main')));
  const rAct=el('select','');rAct.append(...options({delegate:'委派任务（send + delegate）',review:'独立审核（send + review）',send:'普通通信（send）'},'delegate'));
  const rMem=el('textarea','');rMem.rows=2;rMem.maxLength=1000;rMem.placeholder='新员工职责说明';
  const mvLabel=el('label',''),mvChk=el('input','');mvChk.type='checkbox';
  mvChk.disabled=!!diff.uncertain;
  mvLabel.append(mvChk,'创建后将当前任务节点转派给该新员工');
  const addBtn=button('增派员工并重新绑定任务',async()=>{
   if(!rName.value.trim()){notify('请填写新员工名称');return}
   const actions=rAct.value==='review'?['send','review']:rAct.value==='delegate'?['send','delegate']:['send'];
   try{
    const res=await api('adjust_org',{name:rName.value.trim(),profile:rProf.value,parent_room:rParent.value,
     actions,memory:rMem.value.trim(),task_id:taskId,rev:diff.rev,rebind:true,reassign_to_new:mvChk.checked,resume:false});
    adoptBoard(res.board);notify('已增派新员工并重新绑定任务');if(currentPage(body))taskDetail(taskId)
   }catch(e){fail(e)}
  },'primary');
  const lr1=el('label','新员工名称'),lr2=el('label','绑定配置'),lr3=el('label','接入上级'),lr4=el('label','关系类型');
  lr1.append(rName);lr2.append(rProf);lr3.append(rParent);lr4.append(rAct);
  body.append(lr1,lr2,lr3,lr4,rMem,mvLabel,addBtn)
 }catch(e){fail(e)}
}
function openBranchDialog(sourceId,nodes,state){
 const body=dialog('创建任务分支');
 const label=el('input','');label.maxLength=60;label.placeholder='例如：备用方案 / 换用另一模型';
 const targetSel=el('select','');
 for(const r of neighbors('main').filter(r=>usable(r)&&!r.portal&&relationAllowed('main',r.id,'send')))targetSel.append(new Option(r.name,r.id,false,r.id===state.target));
 const msg=el('textarea','');msg.rows=4;msg.value=nodes[0]?.message||'';
 const bkLabel=el('label',''),bkChk=el('input','');bkChk.type='checkbox';
 const backupTitle=el('span','');bkLabel.append(bkChk,backupTitle);
 const submit=button('创建并运行分支',async()=>{
  if(!messageFits(msg))return;
  try{
   const res=await api('branch_task',{id:sourceId,label:label.value.trim(),target:targetSel.value,message:msg.value.trim(),backup:bkChk.checked});
   notify('已创建分支任务');await poll();if(currentPage(body))taskDetail(res.id)
  }catch(e){fail(e)}
 },'primary');
 const l1=el('label','分支标签'),l2=el('label','入口员工'),l3=el('label','分支指令');
 l1.append(label);l2.append(targetSel);l3.append(msg);
 targetSel.onchange=()=>{
  const r=room(targetSel.value);
  submit.disabled=targetSel.disabled=!r;
  bkChk.disabled=!r?.backup||r.backup===r.profile||!profileAvailable(profile(r.backup));
  if(bkChk.disabled)bkChk.checked=false;
  backupTitle.textContent=!r?'暂无可用的直连员工':bkChk.disabled?'目标员工无可用备用配置':'使用备用配置 · '+profile(r.backup).name
 };
 targetSel.onchange();
 const bar=el('div','','bar');bar.append(button('返回详情',()=>taskDetail(sourceId)),submit);
 body.append(l1,l2,l3,bkLabel,bar)
}
async function openMetrics(){
 const body=dialog('表现评价');
 body.append(taskTabs('metrics'));
 try{
  const data=await api('metrics'),ov=data.overview;
  const pct=v=>v===null||v===undefined?'—':v+'%';
  const fmtMs=v=>v===null||v===undefined?'—':(v/1000).toFixed(1)+'s';
  const cards=el('div','','metricCards'),extra=taskFold('metrics','更多统计');
  for(const [k,v,always] of [
   ['总任务',ov.tasks_total,true],['已完成',ov.tasks_completed],['部分完成',ov.tasks_partial||0],['失败 / 中断',ov.tasks_failed],
   ['已结算调用',ov.total_calls,true],['调用中',ov.inflight_calls],['平均调用 / 任务',ov.avg_calls_per_task],['并行汇总批',ov.parallel_batches],
   ['独立成果',ov.artifacts_total],['通过 / 驳回',(ov.artifacts_approved||ov.artifacts_rejected)&&ov.artifacts_approved+' / '+ov.artifacts_rejected],['会议次数',ov.meetings_total]
  ]){
   if(!always&&!v)continue;
   if(!always&&!['已完成','部分完成','失败 / 中断','调用中'].includes(k)){
    extra.append(el('div',k+' · '+v));continue
   }
   const c=el('div','','metricCard');c.append(el('small',k),el('strong',String(v)));cards.append(c)
  }
  body.append(cards,usageLedger(data));
  if(extra.childElementCount>1)body.append(extra);
  body.append(button('组织诊断',()=>openAdvisor()));
  const pt=el('table','','metricTable'),ph=el('tr','');
  for(const h of ['配置','调用','节点','均耗','成功率','通过率','监督','提示'])ph.append(el('th',h));
  pt.append(ph);
  for(const p of data.profiles){
   const tr=el('tr','');
   for(const v of [p.name,p.calls,p.nodes,fmtMs(p.avg_ms),pct(p.success_rate),pct(p.approval_rate),p.supervised,p.hint||'—'])tr.append(el('td',String(v)));
   pt.append(tr)
  }
  const profileScroll=el('div','','metricScroll');profileScroll.append(pt);
  if(data.profiles.length)body.append(el('h3','配置表现评价'),profileScroll);
  const rt=el('table','','metricTable'),rh=el('tr','');
  for(const h of ['员工','当前配置','调用','节点','均耗','成功率','成果','参会'])rh.append(el('th',h));
  rt.append(rh);
  for(const r of data.rooms){
   const tr=el('tr','');
   for(const v of [r.name,r.profile_name,r.calls,r.nodes,fmtMs(r.avg_ms),pct(r.success_rate),r.artifacts,r.meetings])tr.append(el('td',String(v)));
   rt.append(tr)
  }
  const roomScroll=el('div','','metricScroll');roomScroll.append(rt);if(data.rooms.length)body.append(el('h3','员工表现'),roomScroll)
 }catch(e){fail(e)}
}
$('inbox').onclick=async()=>{
 const body=dialog('主管 · 收件箱');
 try{
  const canvas=canvasId;
  const {rows:mails,before}=await api('inbox_view');
  if(!currentPage(body)||canvas!==canvasId)return;
  async function update(op,fields,marked){
   if(!currentPage(body)||canvas!==canvasId)return;
   try{
    await api(op,fields);
    const unread=await api('unread');
    if(canvas===canvasId)$('inbox').textContent='收件箱'+(unread?' '+unread:'');
    if(!currentPage(body)||canvas!==canvasId)return;
    if(marked){marked();return}
    $('inbox').click();
   }catch(e){fail(e)}
  }
  const markAll=button('全部标为已读',()=>update('inbox',{mark:'all'}));
  if(mails.some(m=>!m.seen))body.append(markAll);
  if(mails.length){
   const actions=el('details','','mailManage');actions.append(el('summary','管理来信'),button('清空收件箱',async()=>{
   if(await uiConfirm('清空当前画布的全部来信？任务和聊天记录会保留。',{title:'清空收件箱',ok:'确认清空',danger:true}))await update('clear_inbox',{before});
   },'danger'));body.append(actions)
  }
  if(!mails.length)body.append(el('p','暂无来信','planMeta'));
  for(const m of mails){
   const d=el('div','','job'),bar=el('div','','bar');
   const title=m.sender+' · '+m.kind+(m.task?' ›':''),label=(m.seen?'':'● ')+title;
   const head=m.task?button(label,()=>taskDetail(m.task),'chosen'):el('strong',label);
   bar.append(head,el('span',new Date(m.stamp*1000).toLocaleString()));
   if(!m.seen){
    const mark=button('标为已读',()=>update('inbox',{mark:m.id},()=>{
     m.seen=true;head.textContent=title;mark.remove();if(mails.every(m=>m.seen))markAll.remove()
    }));bar.append(mark)
   }
   d.append(bar,el('pre',m.message));body.append(d)
  }
 }catch(e){fail(e)}
};

// P4 AI 自动布线向导：需求表单 -> 硬校验预览与微调 -> 创建新画布并预填首条任务
function planRelationSummary(graph,src,dst){
 const rows=(graph.relations||[]).filter(r=>(r.source===src&&r.target===dst)||(r.source===dst&&r.target===src));
 if(!rows.length)return {kind:'default',ab:[],ba:[]};
 const ab=rows.find(r=>r.source===src&&r.target===dst)?.actions||[];
 const ba=rows.find(r=>r.source===dst&&r.target===src)?.actions||[];
 const all=new Set([...ab,...ba]);
 const kind=all.has('supervise')?'supervise':all.has('review')?'review':all.has('delegate')?'delegate':all.has('send')?'send':all.has('notice')?'notice':'blocked';
 return {kind,ab,ba}
}
function buildPlanPreviewSvg(graph){
 const rooms=graph.rooms||[],areas=graph.areas||[],byId=new Map(rooms.map(r=>[r.id,r]));
 const xs=[],ys=[];
 for(const r of rooms){xs.push(r.x-115,r.x+115);ys.push(r.y-50,r.y+50)}
 for(const a of areas){xs.push(a.x,a.x+a.w);ys.push(a.y,a.y+a.h)}
 const minX=Math.min(...xs)-24,minY=Math.min(...ys)-24,maxX=Math.max(...xs)+24,maxY=Math.max(...ys)+24;
 const svg=svgEl('svg',{viewBox:`${minX} ${minY} ${Math.max(300,maxX-minX)} ${Math.max(180,maxY-minY)}`,class:'planSvg'});
 const defs=svgEl('defs');
 const colors={default:'#7ca596',supervise:'#156351',delegate:'#3f78a6',review:'#b07e2f',send:'#5d8f7e',notice:'#8ba39a',blocked:'#c6d2cc'};
 for(const [k,color] of Object.entries(colors)){
  const m=svgEl('marker',{id:'p-arr-'+k,viewBox:'0 0 10 10',refX:8,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});
  m.append(svgEl('path',{d:'M0 1.5 L8.5 5 L0 8.5 Z',fill:color}));defs.append(m)
 }
 svg.append(defs);
 for(const a of areas){
  const rect=svgEl('rect',{x:a.x,y:a.y,width:a.w,height:a.h,rx:14,fill:'#32997418',stroke:'#329974aa','stroke-width':2});
  const label=svgEl('text',{x:a.x+12,y:a.y+22,fill:'#1f654e','font-size':13,'font-weight':600});
  label.textContent=a.name+'（只读）';svg.append(rect,label)
 }
 for(const [aid,bid] of graph.edges||[]){
  let a=byId.get(aid),b=byId.get(bid);if(!a||!b)continue;
  if(b.id==='main')[a,b]=[b,a];
  const sign=a.id==='main'||b.y>=a.y?1:-1;
  const y=a.y+sign*36,z=b.y-sign*36,bend=Math.max(32,Math.abs(y-z)*.5)*sign;
  const meta=planRelationSummary(graph,a.id,b.id);
  const p=svgEl('path',{d:`M${a.x} ${y} C${a.x} ${y+bend} ${b.x} ${z-bend} ${b.x} ${z}`,fill:'none',stroke:colors[meta.kind],'stroke-width':meta.kind==='supervise'?2.6:2});
  if(meta.kind==='review')p.setAttribute('stroke-dasharray','6 4');
  else if(meta.kind==='notice')p.setAttribute('stroke-dasharray','2 4');
  if(meta.ab.length)p.setAttribute('marker-end','url(#p-arr-'+meta.kind+')');
  if(meta.ba.length)p.setAttribute('marker-start','url(#p-arr-'+meta.kind+')');
  svg.append(p)
 }
 const roomColors={jade:'#28866d',blue:'#467fa9',gold:'#b07e2f',rose:'#bc6579',violet:'#8264ac',slate:'#516d7a'};
 for(const r of rooms){
  const main=r.id==='main',g=svgEl('g');
  g.append(svgEl('rect',{x:r.x-96,y:r.y-36,width:192,height:72,rx:14,fill:main?'#123f39':'#fff',stroke:main?'#103a37':(roomColors[r.color]||'#c5d7cc'),'stroke-width':1.6}));
  const title=svgEl('text',{x:r.x,y:r.y-(main?-6:5),'text-anchor':'middle',fill:main?'#fff':'#193e39','font-size':main?20:14,'font-weight':600});
  title.textContent=r.name;g.append(title);
  if(!main){
   const sub=svgEl('text',{x:r.x,y:r.y+18,'text-anchor':'middle',fill:'#617a70','font-size':11});
   const p=profile(r.profile);
   sub.textContent=(p?p.name:'未配置')+(r.level>0?' · L'+r.level:'');g.append(sub)
  }
  svg.append(g)
 }
 return svg
}
function openPlanner(savedForm=null){
 openNewCanvas('ai',savedForm)
}
function renderPlannerForm(body,savedForm=null){
 const readyRows=(catalog?.rows||[]).filter(r=>r.ready);
 const form=savedForm||{
  goal:'',planner:readyRows.find(r=>r.provider!=='demo')?.id||'demo',
  allowed:readyRows.filter(r=>r.provider!=='demo').map(r=>r.id),
  max_rooms:6,strategy:'balanced',automation:'controlled',independent_review:true,directories:[]
 };
 const goal=el('textarea','');goal.rows=4;goal.maxLength=4000;
 goal.placeholder='例如：开发一款本地音乐学习软件，完成后由独立审查员检查质量和边界。';goal.value=form.goal;
 const plannerSel=el('select','');
 plannerSel.append(new Option('离线演示（不调用模型）','demo',false,form.planner==='demo'));
 for(const r of readyRows)plannerSel.append(new Option(r.name+(r.model?' · '+r.model:''),r.id,false,form.planner===r.id));
 const poolBox=el('div','','planPool'),poolChecks=new Map();
 const renderPool=()=>{
  poolBox.replaceChildren();
  const candidates=[...(catalog?.rows||[]).filter(r=>r.ready),...board.profiles];
  for(const c of candidates){
   const label=el('label',''),chk=el('input','');chk.type='checkbox';chk.checked=form.allowed.includes(c.id);
   chk.onchange=()=>{if(chk.checked){if(!form.allowed.includes(c.id))form.allowed.push(c.id)}else form.allowed=form.allowed.filter(k=>k!==c.id)};
   poolChecks.set(c.id,chk);label.append(chk,c.name+(c.model?' ('+c.model+')':''));poolBox.append(label)
  }
  if(!candidates.length)poolBox.textContent='当前无可用配置，将生成未绑定模型的员工框架'
 };
 renderPool();
 const maxRooms=el('input','');maxRooms.type='number';maxRooms.min=1;maxRooms.max=15;maxRooms.value=form.max_rooms;
 const strategy=el('select','');strategy.append(...options({balanced:'均衡',economy:'省额度',quality:'质量优先'},form.strategy));
 const automation=el('select','');automation.append(...options({controlled:'受控工作（仅只读工作区）',chat:'仅对话（禁用文件工具）'},form.automation));
 const reviewLabel=el('label',''),reviewChk=el('input','');reviewChk.type='checkbox';reviewChk.checked=form.independent_review;
 reviewLabel.append(reviewChk,'需要独立审查员');
 const dirList=el('div',''),dirInput=el('input','');dirInput.placeholder='可选：输入本机绝对目录路径';dirInput.style.margin='0';
 const renderDirs=()=>{
  dirList.replaceChildren(...form.directories.map((p,i)=>{
   const row=el('div','','bar');row.append(el('span',p),button('×',()=>{form.directories.splice(i,1);renderDirs()}));return row
  }))
 };
 renderDirs();
 const addDir=p=>{
  const item=(p||'').trim();if(!item)return;
  if(!form.directories.some(v=>v.toLowerCase()===item.toLowerCase()))form.directories.push(item);
  dirInput.value='';renderDirs()
 };
 dirInput.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();addDir(dirInput.value)}};
 const dirBar=el('div','','bar');
 dirBar.append(dirInput,button('添加',()=>addDir(dirInput.value)),button('选取…',async()=>{
  try{const res=await api('pick_directory');addDir(res.path)}catch(e){fail(e)}
 }));
 const poolTools=el('div','','bar');
 poolTools.append(el('b','可用配置池'),el('span',''),button('全选',()=>{
  for(const [id,chk] of poolChecks){chk.checked=true;if(!form.allowed.includes(id))form.allowed.push(id)}
 }),button('清空',()=>{for(const chk of poolChecks.values())chk.checked=false;form.allowed=[]}));
 const grid=el('div','','planGrid');
 const fMax=el('label','最大员工数'),fStrat=el('label','策略'),fAuto=el('label','自动化程度');
 fMax.append(maxRooms);fStrat.append(strategy);fAuto.append(automation);grid.append(fMax,fStrat,fAuto);
 const submit=button('生成组织方案',async()=>{
  addDir(dirInput.value);
  const nextForm={
   goal:goal.value.trim(),planner:plannerSel.value,allowed:[...form.allowed],
   max_rooms:clamp(Math.round(Number(maxRooms.value)||6),1,15),strategy:strategy.value,
   automation:automation.value,independent_review:reviewChk.checked,directories:[...form.directories]
  };
  if(!nextForm.goal){notify('请填写工作目标');return}
  submit.disabled=true;submit.textContent='正在设计工作流…';
  try{
   const plan=await api('plan_workflow',{
    goal:nextForm.goal,planner:nextForm.planner,allowed_profiles:nextForm.allowed,
    max_rooms:nextForm.max_rooms,strategy:nextForm.strategy,automation:nextForm.automation,
    independent_review:nextForm.independent_review,directories:nextForm.directories
   });
   if(currentPage(body))renderPlanPreview(plan,nextForm)
  }catch(e){fail(e);submit.disabled=false;submit.textContent='生成组织方案'}
 },'primary');
 const footer=el('div','','bar');footer.append(el('span','预览确认前不会修改当前画布'),submit);
 const lGoal=el('label','工作目标'),lPlan=el('label','规划师配置'),lDir=el('label','工作目录（可选，仅授权 L1 只读）');
 lGoal.append(goal);lPlan.append(plannerSel);
 body.append(lGoal,lPlan,poolTools,poolBox,grid,reviewLabel,lDir,dirList,dirBar,footer);
 goal.focus()
}
function renderPlanPreview(plan,form){
 const body=dialog('预览工作流方案');
 const nameInput=el('input','');nameInput.maxLength=40;nameInput.value=plan.canvas_name||'AI 工作流';
 const lName=el('label','新画布名称');lName.append(nameInput);
 body.append(lName,el('div',plan.summary+' · 总时长 '+Math.max(1,Math.round((plan.graph.seconds||600)/60))+' 分钟','planMeta'));
 for(const w of plan.warnings||[])body.append(el('div','提示：'+w,'planWarn'));
 const svgWrap=el('div','','planSvgWrap');
 const refreshSvg=()=>svgWrap.replaceChildren(buildPlanPreviewSvg(plan.graph));
 refreshSvg();body.append(svgWrap);
 // 员工清单与即时配置微调
 body.append(el('h3','员工与模型绑定'));
 const candidateSet=new Set(form.allowed);
 // 方案会创建新画布，不沿用当前画布的覆盖，也不把预览值写回方案。
 const initial=Object.fromEntries([...autoTemplate.querySelectorAll('input[name]')].map(c=>[c.name,c.type==='number'?c.valueAsNumber:c.checked]));
 const defaults={...initial,...systemDefaults,...plan.graph.auto_defaults};
 const assignable=profiles().filter(p=>candidateSet.has(p.id));
 for(const r of plan.graph.rooms){
  if(r.id==='main')continue;
  const card=el('div','','job planRoom');
  const sel=el('select','');sel.append(new Option('未配置','',false,!r.profile));
  const pool=assignable.some(p=>p.id===r.profile)||!r.profile?assignable:[...assignable,profile(r.profile)].filter(Boolean);
  for(const p of pool)sel.append(new Option(p.name,p.id,false,p.id===r.profile));
  sel.onchange=()=>{r.profile=sel.value;refreshSvg()};
  const top=el('div','','bar');
  top.append(el('b',r.name+(r.level>0?' · L'+r.level+' 只读':' · 禁用文件')),el('span',policies[r.policy||'silent']+' · '+r.context));
  const cfg={...defaults,...r};
  const cfgInfo=`超时 ${cfg.timeout} 秒 · 重试 ${cfg.retries} 次`+
   (cfg.cooldown_reset?` · 间歇 ${cfg.cooldown_minutes} 分钟 × ${cfg.cooldown_cycles} 轮`:' · 间歇关闭')+
   (cfg.auto_compact?` · 自动压缩 ${cfg.compact_percent}%`:' · 自动压缩关闭');
  card.append(top,el('div',r.memory||''),el('div',cfgInfo,'planMeta'),sel);body.append(card)
 }
 // 连线关系清单
 body.append(el('h3','有向连线关系'));
 const byId=new Map(plan.graph.rooms.map(r=>[r.id,r.name]));
 const fmtActs=list=>list.length?list.map(k=>relationNames[k]).join('、'):'禁止';
 for(const [a,b] of plan.graph.edges){
  const m=planRelationSummary(plan.graph,a,b);
  body.append(el('div',`${byId.get(a)} → ${byId.get(b)}：${fmtActs(m.ab)}　|　${byId.get(b)} → ${byId.get(a)}：${fmtActs(m.ba)}`,'planMeta'))
 }
 // 目录授权明示区
 let ackChk=null;
 if(plan.access_summary?.length){
  const warn=el('div','','planAccess');
  warn.append(el('b','目录授权确认（L1 只读）'));
  for(const item of plan.access_summary){
   warn.append(el('div',item.room_name+'：'+item.folders.join('；')))
  }
  const label=el('label','');ackChk=el('input','');ackChk.type='checkbox';
  label.append(ackChk,'我已核对以上工作区只读目录授权');warn.append(label);body.append(warn)
 }
 // 首条任务预填选项
 const draftLabel=el('label',''),draftChk=el('input','');draftChk.type='checkbox';draftChk.checked=true;
 const initBox=el('div','','job');
 initBox.append(el('b','首条任务预览 → '+(byId.get(plan.initial_task.target)||plan.initial_task.target)),el('pre',plan.initial_task.message));
 if(plan.initial_task.criterion)initBox.append(el('div','验收条件：'+plan.initial_task.criterion,'planMeta'));
 draftLabel.append(draftChk,'进入画布后在 main 消息窗预填首条任务（不自动发送）');initBox.append(draftLabel);body.append(initBox);
 const applyBtn=button('创建新画布并应用',async()=>{
  const name=nameInput.value.trim();if(!name){notify('请填写画布名称');return}
  if(ackChk&&!ackChk.checked)return;
  await switchTo(null,{create:()=>api('apply_plan',{target:'new_canvas',name,graph:plan.graph}),
   initial:draftChk.checked?plan.initial_task:null})
 },'primary');
 if(ackChk){applyBtn.disabled=true;ackChk.onchange=()=>{applyBtn.disabled=!ackChk.checked}}
 const bar=el('div','','bar');
 bar.append(button('返回修改需求',()=>openPlanner(form)),applyBtn);body.append(bar)
}
