'use strict';
const policies={silent:'静默执行',auto:'自主判断',always:'始终回复',receive:'仅接收'};
const options=(obj,value)=>Object.entries(obj).map(([k,v])=>new Option(v,k,false,k===value));
const opts=(id,obj,v)=>$(id).replaceChildren(...options(obj,v));
const value=id=>$(id).value.trim();
const fail=e=>notify(e.message);
let jobs=[],front=5,memoryLoaded='';
const ctxNames={separate:'按发送方',shared:'员工共享',task:'按任务',none:'无记忆'};
function setToggleBtn(id,on,prefix){
 const b=$(id);if(!b)return;
 b.dataset.on=on?'1':'0';
 b.setAttribute('aria-pressed',on?'true':'false');
 b.classList.toggle('on',!!on);
 b.textContent=prefix+'：'+(on?'开':'关')
}
function renderMemoryJob(job){
 const hint=$('memoryJobHint'),cancelBtn=$('cancelMemoryJob');
 if(!hint||!cancelBtn)return;
 cancelBtn.hidden=true;
 if(!job||job.status==='已完成'||job.status==='已取消'){
  hint.textContent=job?.status==='已完成'?'上次整理已完成':'';
  return
 }
 if(job.status==='待完工'){hint.textContent='等待任务完成后重新计时';return}
 if(job.status==='更新中'){hint.textContent='正在整理记忆…';return}
 if(job.status==='失败'){hint.textContent='上次整理失败：'+(job.error||'');return}
 if(job.status==='等待中'){
  const mins=Math.max(1,Math.ceil((job.run_at-Date.now()/1000)/60));
  hint.textContent='将于约 '+mins+' 分钟后自动整理';
  cancelBtn.hidden=false
 }
}
function updateRoomBadges(){
 const bm=$('badgeMemory'),bc=$('badgeCollab'),be=$('badgeExec'),bx=$('badgeMisc');
 if(bm){
  const parts=[];
  if($('autoWorkMemory')?.dataset.on==='1'||$('autoPersonaMemory')?.dataset.on==='1')parts.push('自动更新');
  if($('autoClear')?.dataset.on==='1')parts.push('自动清空');
  const hasW=!!value('workMemory'),hasP=!!value('personaMemory');
  if(hasW&&hasP)parts.push('双轨已存');
  else if(hasW)parts.push('工作已存');
  else if(hasP)parts.push('个性已存');
  bm.textContent=parts.length?parts.join(' · '):'未设置'
 }
 if(bc){
  const parts=[ctxNames[value('context')]||''];
  if($('delegate')?.checked)parts.push('可委托');
  if(!$('accept')?.checked)parts.push('拒收');
  bc.textContent=parts.filter(Boolean).join(' · ')
 }
 if(be){
  const lv=value('level');
  const mode=value('mode');
  const lvText=mode!=='controlled'?(mode==='native'?'原生 Codex':'禁用文件'):(lv==='inherit'?'跟随工作区':'L'+lv);
  be.textContent=lvText+' · 重试 '+($('retries')?.value||'0')
 }
 if(bx){
  const parts=[];
  if(value('backup'))parts.push('有备选');
  const p=value('persona');if(p)parts.push(p);
  if($('bridge')?.checked)parts.push('OIT');
  bx.textContent=parts.length?parts.join(' · '):'默认'
 }
}
let toolSelection,toolLoad=0;
function loadTools(r){
 const seq=++toolLoad;
 $('toolPlan').value=r.tool_plan||'auto';
 $('toolProtocol').value=r.tool_protocol||'auto';
 toolSelection={tool_allow:new Set(r.tool_allow||[]),mcp_tools:new Set(r.mcp_tools||[])};
 const builtin=$('toolPick'),mcp=$('mcpPick');
 builtin.replaceChildren();mcp.replaceChildren();
 const display=()=>{
   builtin.hidden=value('toolPlan')!=='custom';
   mcp.hidden=!['auto','custom','dev'].includes(value('toolPlan'))||value('mode')!=='controlled'
 };
 $('toolPlan').onchange=display;
 $('mode').oninput=display;
 display();
 api('tool_catalog').then(data=>{
   if(seq!==toolLoad)return;
   for(const [host,items,set] of [[builtin,data.builtin,toolSelection.tool_allow],[mcp,data.mcp,toolSelection.mcp_tools]]){
     for(const [key,desc] of Object.entries(items)){
       const label=el('label',''),check=el('input','');
       check.type='checkbox';check.checked=set.has(key);
       check.onchange=()=>check.checked?set.add(key):set.delete(key);
       label.append(check,document.createTextNode(key+' · '+desc));host.append(label)
     }
   }
   const info=el('details','');
   info.append(el('summary','外部 MCP 登记文件'),el('pre',data.path),el('pre',JSON.stringify({example:{command:'可执行文件绝对路径',args:[],tool:'工具名',description:'用途和参数说明'}},null,2)));
   mcp.append(info)
 }).catch(e=>{if(seq===toolLoad)builtin.textContent=mcp.textContent=e.message})
}
function roomSettings(r){
 opts('policy',policies,r.policy||'silent');
 $('mode').value=r.mode||'controlled';loadTools(r);
 $('backup').replaceChildren(new Option('不使用',''),...profiles().map(p=>new Option(p.name,p.id)));
 $('backup').value=r.backup||'';
 $('persona').value=r.persona||'';
 $('overrides').replaceChildren();
 for(const other of neighbors(r.id)){
  const label=el('label','来自 '+other.name),s=el('select','');s.dataset.source=other.id;
  s.append(...options({'':'继承员工策略',...policies},r.overrides?.[other.id]||''));label.append(s);$('overrides').append(label)
 }
 for(const [k,v] of Object.entries({context:'separate',timeout:180,retries:0,cooldownMinutes:5,cooldownCycles:2})){
  const field=k==='cooldownMinutes'?'cooldown_minutes':k==='cooldownCycles'?'cooldown_cycles':k;
  $(k).value=r[field]??v
 }
 for(const k of ['delegate','accept','bridge'])$(k).checked=r[k]??(k!=='delegate');
 $('autoCompact').checked=r.auto_compact??true;
 $('cooldownReset').checked=r.cooldown_reset??true;
 $('autoMemoryMinutes').value=r.auto_memory_minutes??4;
 $('autoClearMinutes').value=r.auto_clear_minutes??10;
 for(const [id,on,label] of [['autoWorkMemory',r.auto_work_memory,'自动更新工作记忆'],
                            ['autoPersonaMemory',r.auto_persona_memory,'自动更新个性记忆'],
                            ['autoClear',r.auto_clear,'自动清空上下文与聊天记录']]){
  setToggleBtn(id,!!on,label);
  $(id).onclick=()=>{setToggleBtn(id,$(id).dataset.on!=='1',label);updateRoomBadges()}
 }
 const inherited=fileAccess(board,{...r,mode:'controlled',level:0,agent:false,deny_files:false}).level;
 $('level').querySelector('[value="inherit"]').textContent='跟随工作区 · 当前 L'+inherited;
 $('level').value=r.deny_files?'0':String(r.level||(r.agent?1:'inherit'));
 const showMode=()=>{
  const locked=value('mode')!=='controlled',cool=$('cooldownReset').checked;
  $('level').disabled=locked;$('level').closest('label').hidden=locked;$('roomMounts').hidden=locked;
  $('cooldownMinutes').closest('.roomPairGrid').hidden=!cool;
  for(const id of ['cooldownMinutes','cooldownCycles'])$(id).disabled=!cool;
  $('overrides').hidden=!$('accept').checked||!$('overrides').children.length;
  updateRoomBadges()
 };
 $('mode').onchange=$('cooldownReset').onchange=showMode;
 roomMounts(r);showMode();
 // 默认收起所有分组，打开时直达核心属性
 const secs=$('room').querySelectorAll('details.roomSec');
 for(const d of secs)d.open=false;
 for(const id of ['context','delegate','accept','level','retries','backup','persona','bridge']){
  const node=$(id);if(node)node.onchange=updateRoomBadges
 }
 $('accept').onchange=showMode;
 $('workMemory').oninput=$('personaMemory').oninput=updateRoomBadges;
 memoryLoaded='';$('workMemory').value='';$('personaMemory').value='';renderMemoryJob(null);
 const loadNotes=()=>api('notes',{target:r.id}).then(res=>{
  if(editing!==r.id)return;
  $('workMemory').value=res.work||'';
  $('personaMemory').value=res.persona||'';
  memoryLoaded=r.id;
  renderMemoryJob(res.job);
  updateRoomBadges()
 }).catch(fail);
 $('clearWorkMemory').onclick=async()=>{
  if(!await uiConfirm('清空该员工的工作记忆？',{title:'清空工作记忆',ok:'清空',danger:true}))return;
  try{
   const res=await api('notes',{target:r.id,clear:true,scope:'work'});
   if(editing!==r.id)return;
   $('workMemory').value=res.work||'';renderMemoryJob(res.job);updateRoomBadges();notify('已清空工作记忆')
  }catch(e){fail(e)}
 };
 $('clearPersonaMemory').onclick=async()=>{
  if(!await uiConfirm('清空该员工的个性记忆？',{title:'清空个性记忆',ok:'清空',danger:true}))return;
  try{
   const res=await api('notes',{target:r.id,clear:true,scope:'persona'});
   if(editing!==r.id)return;
   $('personaMemory').value=res.persona||'';renderMemoryJob(res.job);updateRoomBadges();notify('已清空个性记忆')
  }catch(e){fail(e)}
 };
 $('cancelMemoryJob').onclick=async()=>{
  try{
   const res=await api('notes',{target:r.id,cancel_job:true});
   if(editing!==r.id)return;
   renderMemoryJob(res.job);notify('已取消自动更新排程')
  }catch(e){fail(e)}
 };
 $('updateMemoryNow').onclick=async()=>{
  const btn=$('updateMemoryNow');
  btn.disabled=true;btn.textContent='整理中…';
  try{
   const res=await api('update_memory_now',{target:r.id});
   if(editing===r.id){
    $('workMemory').value=res.work||'';
    $('personaMemory').value=res.persona||'';
    memoryLoaded=r.id;
    renderMemoryJob(res.job);
    updateRoomBadges()
   }
   notify('已更新员工记忆')
  }catch(e){fail(e)}finally{btn.disabled=false;btn.textContent='立即整理更新'}
 };
 updateRoomBadges();
 loadNotes()
}
function roomValues(){
 const attrs={overrides:{},mode:value('mode'),backup:value('backup'),persona:value('persona')};
 for(const k of ['policy','context'])attrs[k]=value(k);
 attrs.tool_plan=value('toolPlan');attrs.tool_protocol=value('toolProtocol');
 attrs.tool_allow=[...toolSelection.tool_allow];attrs.mcp_tools=[...toolSelection.mcp_tools];
 for(const k of ['timeout','retries'])attrs[k]=Number(value(k));
 attrs.cooldown_minutes=Number(value('cooldownMinutes'))||5;
 attrs.cooldown_cycles=Number(value('cooldownCycles'));
 attrs.auto_compact=$('autoCompact').checked;
 attrs.cooldown_reset=$('cooldownReset').checked;
 attrs.auto_work_memory=$('autoWorkMemory').dataset.on==='1';
 attrs.auto_persona_memory=$('autoPersonaMemory').dataset.on==='1';
 attrs.auto_memory_minutes=Number(value('autoMemoryMinutes'));
 attrs.auto_clear=$('autoClear').dataset.on==='1';
 attrs.auto_clear_minutes=Number(value('autoClearMinutes'));
 if(memoryLoaded===editing)attrs.notes='';
 for(const k of ['delegate','accept','bridge'])attrs[k]=$(k).checked;
 for(const s of $('overrides').querySelectorAll('select'))if(s.value)attrs.overrides[s.dataset.source]=s.value;
 const level=Number(value('level'))||0;
 return {...attrs,level,deny_files:value('level')==='0',agent:level>0}
}
async function activity(r){
 const body=dialog(r.name+' · 运行记录');
 const [rows,tls]=await Promise.all([api('activity',{target:r.id}),api('timeline',{target:r.id,limit:80}).catch(()=>[])]);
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
  body.append(el('div',(j.events?.join(' → ')||j.title)+' · '+j.status,'job'))
 }
 if(!body.children.length)body.textContent='暂无记录'
}
async function duplicate(r){
 const name=await uiPrompt('输入新员工名称',r.name+' 副本',{title:'复制员工',maxLength:40});if(!name||!name.trim())return;
 const trimmed=name.trim();
 const history=await uiConfirm('同时复制连接和当前上下文？点击“仅属性”则只复制员工属性。',{title:'复制方式',ok:'复制连接与上下文',cancel:'仅属性'});
 if(!history){await commit(g=>g.rooms.push({...r,id:uid(),name:trimmed,x:r.x+44,y:r.y+110,overrides:{}}));return}
 try{
  const old=board;board=await api('copy_room',{target:r.id,name:trimmed,history,revision:board.revision});
  undo.push(old);redo.length=0;draw();for(const w of windows.values())w.refresh()
 }catch(e){fail(e)}
}
function showPreset(v){
 const cli=v.protocol==='cli',oit=!!v.preset||!profileId;
 $('oitFields').hidden=!oit;$('instruction').parentElement.hidden=oit;
 $('probes').hidden=!oit;$('copyProfile').hidden=!profileId;
 $('model').placeholder=cli||!oit?'使用客户端默认模型':'输入模型名或从列表选择';
 for(const k of ['baseURL','protocol','apiKey','clearKey'])$(k).parentElement.hidden=cli;
 $('command').parentElement.hidden=!cli;
 $('apiKey').value='';$('apiKey').placeholder=v.hasKey?'已保存，留空保留':'输入 API Key';$('clearKey').checked=false;
 $('model').disabled=!oit&&v.provider==='demo';
 $('protocol').disabled=v.preset!=='custom';
 for(const [k,f] of Object.entries({baseURL:'base_url',protocol:'protocol',model:'model',command:'command',quality:'image_quality',effort:'effort'}))$(k).value=v[f]||'';
 resetProbe()
}
function editProfile(id){
 profileId=id;const p=profile(id),shared=!id||!!p?.preset;
 $('profileList').replaceChildren(el('b','OIT · 共享配置'),...catalog.rows.map(v=>button((catalog.active===v.id?'★ ':'')+v.name,()=>editProfile(v.id),v.id===id?'chosen':'')),
 el('b','画布 · 本地配置'),...board.profiles.map(v=>button(v.name,()=>editProfile(v.id),v.id===id?'chosen':'')));
 $('profileName').value=p?.name||'';$('instruction').value=p?.instruction||'';
 $('removeProfile').disabled=!id;
 const bound=p?board.rooms.map(r=>{
  const main=r.profile===id,spare=r.backup===id;
  return main&&spare?r.name+'（主/备）':main?r.name:spare?r.name+'（备用）':''
 }).filter(Boolean):[];
 $('used').textContent=bound.length?'已绑定 · '+bound.join('、'):'';
 opts('provider',shared?Object.fromEntries(Object.entries(catalog.presets).map(([k,v])=>[k,v.label])):clients,
      shared?p?.preset||'custom':p.provider);
 $('provider').disabled=!!id&&shared;
 showPreset(p||catalog.presets.custom)
}
$('provider').onchange=()=>showPreset(profileId?{provider:value('provider')}:catalog.presets[value('provider')]);
async function manage(){
 if(locked())return;
 try{
  const latest=await api('catalog',{force:true});
  catalog=latest;if(latest.available)available=latest.available;
  editProfile(($('room').open&&profile(value('binding'))?.id)||catalog.rows[0]?.id||'');
  $('profiles').showModal()
 }catch(e){fail(e)}
}
let manualSync=false;
async function syncNow(btn){
 if(manualSync)return;
 manualSync=true;
 const label=btn?.textContent;
 if(btn){btn.disabled=true;btn.textContent='同步中…'}
 try{
  const latest=await api('catalog',{force:true});
  catalog=latest;if(latest.available)available=latest.available;
  if($('profiles').open){
   const next=profileId&&profile(profileId)?profileId:(catalog.active||catalog.rows[0]?.id||'');
   editProfile(next)
  }
  if($('room').open)bindings(value('binding'));
  draw();
  for(const w of windows.values())if(!w.node.hidden)w.refresh();
  notify('已同步 OIT 共享配置（'+catalog.rows.length+' 项）')
 }catch(e){fail(e)}
 finally{
  manualSync=false;
  if(btn){btn.disabled=false;btn.textContent=label}
 }
}
$('manage').onclick=manage;
$('syncProfiles').onclick=()=>syncNow($('syncProfiles'));
$('syncRoom').onclick=()=>syncNow($('syncRoom'));
$('profiles').onclose=()=>{resetProbe();$('apiKey').value='';if($('room').open)bindings(value('binding'));draw()};
$('addProfile').onclick=()=>{editProfile('');$('profileName').focus()};
$('copyProfile').onclick=()=>{
 const p=profile(profileId);editProfile('');$('provider').value=p.preset;$('profileName').value=p.name+' 副本';showPreset({...p,hasKey:false})
};
function profileFields(){
 return {ref:profileId,version:catalog.version,name:value('profileName'),preset:value('provider'),
 base_url:value('baseURL'),model:value('model'),command:value('command'),protocol:value('protocol'),effort:value('effort'),
 image_quality:value('quality'),key:value('apiKey'),clear:$('clearKey').checked}
}
async function saveConfig(remove=false){
 catalog=await api('config_save',{...profileFields(),remove});editProfile(remove?'':catalog.ref);notify('已更新 OIT 配置')
}
$('profileForm').onsubmit=async e=>{
 e.preventDefault();
 try{
  if(!profileId||profile(profileId)?.preset){await saveConfig();return}
  const p={id:profileId,name:value('profileName'),provider:value('provider'),model:$('model').disabled?'':value('model'),instruction:value('instruction')};
  if(await commit(g=>Object.assign(g.profiles.find(v=>v.id===p.id),p))){editProfile(p.id);notify('已保存')}
 }catch(e){fail(e)}
};
$('removeProfile').onclick=async()=>{
 if(!await uiConfirm('删除这份配置？共享配置会同步从 OIT 删除。',{title:'删除配置',ok:'删除',danger:true}))return;
 if(profile(profileId)?.preset){saveConfig(true).catch(fail);return}
 if(await commit(g=>g.profiles=g.profiles.filter(p=>p.id!==profileId)))editProfile('')
};
let probeVersion=0;
function probeStatus(text='',state=''){
 $('probeStatus').textContent=text;$('probeStatus').dataset.state=state;
 $('discover').disabled=$('probe').disabled=state==='busy'
}
function resetProbe(clearModels=true){
 probeVersion++;probeStatus();
 if(clearModels){$('models').hidden=true;$('models').replaceChildren()}
}
$('profileForm').addEventListener('input',e=>{
 const id=e.target.id;
 if(id==='apiKey'&&value(id))$('clearKey').checked=false;
 if(id==='clearKey'&&$('clearKey').checked)$('apiKey').value='';
 if(id==='model')$('models').value=value(id);
 if(id!=='profileName'&&id!=='models')resetProbe(!['model','effort','quality'].includes(id))
});
$('models').onchange=()=>{
 if(!$('models').value)return;
 $('model').value=$('models').value;resetProbe(false)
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
   list.replaceChildren(new Option('选择模型…',''),...models.map(m=>new Option(m,m)));
   if(models.includes(value('model')))list.value=value('model');
   list.hidden=false;list.focus();
   probeStatus('已获取 '+models.length+' 个模型','ok')
  }else{
   if(!result.ok)throw Error('未收到有效响应');
   probeStatus('连接成功 · '+Math.round(performance.now()-start)+' ms'+(result.detail?' · '+result.detail:''),'ok')
  }
 }catch(e){if(version===probeVersion)probeStatus((discover?'获取模型失败：':'测试连接失败：')+e.message,'error')}
}
$('probe').onclick=()=>probeForm('probe');
$('discover').onclick=()=>probeForm('models');
function rich(parent,text,roomId=''){
 const filePattern=/(^|[\s(（：，])((?:D\d+\/)?[\p{L}\d_-][\p{L}\d_./-]*\.(?:txt|md|csv|tsv|json|py|js|css|html|kt|log|yaml|toml|png|jpe?g|webp))(?![\w])/giu;
 for(const [i,part] of text.split(/[\x60]{3}/).entries()){
  if(i%2){parent.append(el('pre',part));continue}
  for(const token of part.split(/(\*\*[^*\n]+\*\*|\x60[^\x60]+\x60|\$[^$\n]+\$)/)){
   if(token.startsWith('**'))parent.append(el('strong',token.slice(2,-2)));
   else if(token.startsWith('\x60')){
    const inline=token.slice(1,-1),match=inline.match(filePattern);
    if(match?.[0]===inline)rich(parent,inline,roomId);else parent.append(el('code',inline))
   }
   else if(token.startsWith('$')&&token.endsWith('$')){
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
     if(roomId&&typeof openWorkspaceFile==='function')parent.append(button(full,()=>openWorkspaceFile({room:roomId,folder:parts?.[1]||'',path:parts?.[2]||full}),'fileChip'));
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
 const p=profile(r.profile);return !!p&&(p.preset?p.ready:available.includes(p.provider))
}
function openPanel(id){
 if(windows.has(id)){const w=windows.get(id);w.node.hidden=false;w.node.classList.remove('mini');place(w.node,w.node.offsetLeft,w.node.offsetTop);w.raise();w.refresh();if(id==='main')w.input.focus();return}
 const node=$('window').content.firstElementChild.cloneNode(true);
 document.body.append(node);
 const readonly=id!=='main';
 const find=q=>node.querySelector(q),act=name=>find('[data-act="'+name+'"]');
 const input=find('textarea'),area=find('.recipients'),feed=find('.feed'),send=act('send'),kind=act('kind');
 if(readonly){
  find('.targets b').textContent='查看对话';
  find('.compose').hidden=true
 }
 let sequence=0,pinned=false,first=true,reset=false,task='',criterion='',budget={},chosen=new Set(),files=[],offset,pendingMsgs=new Map();
 let sending=false;
 const route=target=>({source:id,target,revision:board.revision,task,native_task:[...jobs].reverse().find(j=>j.source===id&&(j.target===target||j.batch_targets?.includes(target))&&j.task===task)?.id||''});
 function raise(){node.style.zIndex=(pinned?10000:0)+ ++front}
 const shift=windows.size*28;
 place(node,node.offsetLeft+shift,node.offsetTop+shift);raise();
 node.onpointerdown=raise;
 const handle=find('.handle');
 handle.onpointerdown=e=>{if(!e.target.closest('button')){offset=[e.clientX-node.offsetLeft,e.clientY-node.offsetTop];handle.setPointerCapture(e.pointerId)}};
 handle.onpointermove=e=>{if(offset)place(node,e.clientX-offset[0],e.clientY-offset[1])};
 handle.onlostpointercapture=()=>offset=null;
 act('pin').onclick=()=>{pinned=!pinned;act('pin').textContent=pinned?'◆':'◇';raise()};
 function close(){
  // 主窗口保留未发消息和附件，只读窗口直接释放。
  if(!readonly){node.hidden=true;return}
  sequence++;node.remove();if(windows.get(id)?.node===node)windows.delete(id)
 }
 act('close').onclick=close;
 act('min').onclick=()=>node.classList.toggle('mini');
 const picker=el('input','');picker.type='file';picker.accept='.md,.markdown';picker.hidden=true;
 node.append(picker);
 act('read').onclick=()=>picker.click();
 picker.onchange=async()=>{
  const file=picker.files[0];picker.value='';if(!file)return;
  try{openReader(file.name,await file.text())}catch(e){fail(e)}
 };
 const clear=act('clear');clear.hidden=readonly;
 clear.onclick=async()=>{
  if(readonly||sending||chosen.size!==1)return;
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
  }catch(e){fail(e)}finally{clear.disabled=sending||chosen.size!==1}
 };
 function contents(){
  find('.files').replaceChildren(...files.map((f,i)=>{
   const chip=el('span','','fileChip');
   chip.append(button(f.name,()=>openAttachment(f)));
   if(f.relay)chip.append(el('span',' → '+(room(f.relay.to)?.name||'不可用')));
   const remove=button('×',()=>{files.splice(i,1);contents()});remove.title='移除附件';chip.append(remove);return chip
  }))
 }
 async function addFiles(list,relay=null){
  if(readonly)return;
  try{
   if(files.length+list.length>12||[...files,...list].reduce((n,f)=>n+f.size,0)>11000000)throw Error('最多 12 个文件，合计 11 MB');
   for(const f of list){
    if(!['image/png','image/jpeg','image/webp'].includes(f.type)&&(f.size>=100000||!/\.(txt|md|csv|tsv|json|py|js|kt|html|css|xml|log|yaml|toml)$/i.test(f.name)))throw Error('仅支持图片或 100 KB 以内的文本文件');
    const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(f)});
    files.push({name:f.webkitRelativePath||f.name,type:f.type,size:f.size,data,relay});contents()
   }
  }catch(e){fail(e)}
 }
 for(const [i,file] of node.querySelectorAll('input[type=file]:not([accept])').entries()){
  act(i?'folder':'attach').onclick=()=>file.click();file.onchange=()=>{addFiles([...file.files]);file.value=''}
 }
 if(!readonly){
  input.onpaste=e=>{if(e.clipboardData.files.length){e.preventDefault();addFiles([...e.clipboardData.files])}};
  feed.ondblclick=e=>{if(e.target.closest('button'))return;const a=e.target.closest('article');if(a){input.value+='> '+(a.dataset.quote||a.innerText).replaceAll('\n','\n> ')+'\n';input.focus()}}
 }
 async function history(){
  const seq=++sequence;
  if(readonly){
   if(!chosen.size){feed.textContent='选择直连员工查看双向对话记录。';return}
   try{
    const {rows}=await api('room_dialog',{room:id,peers:[...chosen]});
    if(seq!==sequence)return;
    entries(feed,rows,{viewer:id,showPending:true});
    if(!feed.children.length)feed.textContent='暂无对话记录。'
   }catch(e){fail(e)}
   return
  }
  if(!chosen.size){feed.textContent='选择直连员工，点击未配置的员工可绑定配置。';return}
  try{
   const rows=await Promise.all([...chosen].map(async target=>(await api('history',route(target))).map(t=>({...t,source:t.source||id,target:t.target||target,name:room(target)?.name}))));
   if(seq!==sequence)return;
   const saved=rows.flat();
   const seenIds=new Set(saved.map(t=>t.task_id).filter(Boolean));
   for(const [k,v] of pendingMsgs){
    if(seenIds.has(v.task_id)||jobs.some(j=>j.id===v.task_id))pendingMsgs.delete(k);
    else if(Date.now()-v.timestamp>60000)pendingMsgs.delete(k);
   }
   const extras=[];
   for(const j of jobs){
    if(j.batch_targets?.length){
     if(!j.finished&&j.source===id&&(j.task||'')===task)for(const target of j.batch_targets){
      if(chosen.has(target)&&!saved.some(t=>t.task_id===j.id&&t.target===target))extras.push({task_id:j.id,source:id,target,user:j.message,sender:'main',name:room(target)?.name||target,timestamp:j.created*1000,status:j.status,inFlight:!j.done,communication:j.receipts?.[target]})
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
     timestamp:ts,status:j.status,confirmation:!!j.confirmation,answer:j.question||'',
     approval:j.approval?.title||'',error:j.error||'',result:j.done&&j.result?j.result:'',
     preview:j.preview||'',inFlight:!j.done,communication:j.receipts?.[j.target]
    });
   }
   for(const [k,v] of pendingMsgs){
    if(chosen.has(v.target)&&!seenIds.has(k))extras.push(v);
   }
   entries(feed,[...saved,...extras].sort((a,b)=>(a.timestamp||0)-(b.timestamp||0)),{viewer:id});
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
  const targets=neighbors(id).filter(r=>r.id!=='main'),valid=targets.filter(r=>usable(r)&&relationAllowed(id,r.id,kind.value==='notice'?'notice':'send'));
  chosen=new Set([...chosen].filter(k=>valid.some(r=>r.id===k)));
  if(first&&valid.length===1)chosen.add(valid[0].id);first=false;
  area.replaceChildren();
  for(const r of targets){
   const ok=valid.includes(r),on=chosen.has(r.id),p=profile(r.profile),policy=r.overrides?.[id]||r.policy||'silent';
   const b=button((on?'✓ ':'')+r.name+(!p?' · 未配置':!ok?' · 不可用':''),()=>{
    if(!ok){properties(r);return}
    if(on)chosen.delete(r.id);else chosen.add(r.id);refresh()
   },on?'chosen':'');
   b.title=(p?.name||'未绑定')+' · '+policies[policy];b.setAttribute('aria-pressed',String(on));area.append(b)
  }
  if(!targets.length)area.textContent='没有直连的接收方';
  act('batch').hidden=chosen.size<2;
  if(chosen.size<2)act('required').checked=false;
  clear.disabled=sending||chosen.size!==1;clear.title=chosen.size===1?'清空当前会话':'请先选择一名员工';
  send.disabled=sending||!chosen.size||paused;send.textContent=chosen.size>1?'发送 × '+chosen.size:'发送 ↑';
  history()
 }
 kind.onchange=refresh;
 act('ctx').onclick=e=>{
  const actions=[['任务编号 · '+(task||'默认'),async()=>{const next=await uiPrompt('设置任务编号',task,{title:'任务编号',maxLength:100});if(next!==null){task=next.trim().slice(0,100);refresh()}}],
   ['验收条件'+(criterion?' · 已设置':''),async()=>{const next=await uiPrompt('填写验收条件（留空取消）',criterion,{title:'验收条件',maxLength:2000});if(next!==null)criterion=next.trim().slice(0,2000)}],
   ['本次预算与优先级'+(Object.keys(budget).length?' · 已设置':''),()=>editTaskResources(budget,value=>budget=value)],
   [reset?'撤销重建':'下次重建上下文',()=>{reset=!reset;act('ctx').textContent=reset?'待重建':'上下文'}]];
  if(id==='main')actions.push(['清空全员上下文',()=>TaskCenter.clearContext(canvasId,
    msg=>uiConfirm(msg,{title:'清空全员上下文',ok:'确认清空',danger:true}))]);
  if(chosen.size===1){
   const target=[...chosen][0];
   actions.push(['压缩或清空上下文',async()=>{
    const summary=await uiPrompt('填写今后保留的摘要。留空将清空模型上下文，本地历史保留。','',{title:'压缩或清空上下文',maxLength:8000});if(summary===null)return;
    try{await api('context',{...route(target),summary});notify('上下文已更新')}catch(e){fail(e)}
   }],['导出会话',async()=>download('conversation.json',await api('history',route(target)))])
  }
  popup(e,actions)
 };
 send.onclick=async()=>{
  if(readonly||sending||paused)return;
  const draft=input.value,attached=files.slice();
  const message=input.value.trim()||(files.length?'请查看附件':'');if(!message||!chosen.size||saving)return;
  const ids=[...chosen],relay=attached.find(f=>f.relay)?.relay;
  if(relay){
   if(ids.length!==1||ids[0]!==relay.via||!attached.every(f=>f.relay?.to===relay.to&&f.relay?.via===relay.via)||kind.value==='notice'||!relationAllowed(relay.via,relay.to,'delegate')){
    notify('转交附件须单独发给原主管，不能混发或仅通知');return
   }
   if(!await uiConfirm('将 '+attached.length+' 个附件经「'+room(relay.via).name+'」转交给「'+room(relay.to).name+'」？',{title:'发送任务附件',ok:'确认转交'}))return
  }else if(files.length&&ids.some(k=>profile(room(k).profile)?.provider!=='demo')&&!await uiConfirm('将 '+files.length+' 个附件交给 '+ids.map(k=>room(k).name).join('、')+' 处理？',{title:'发送附件',ok:'确认发送'}))return;
  sending=send.disabled=true;
  const temps=ids.map(target=>{
   const key='tmp_'+uid();
   pendingMsgs.set(key,{id:key,source:id,target,user:message,sender:room(id)?.name||id,name:room(target)?.name||target,timestamp:Date.now(),status:'排队中',inFlight:true});
   return key
  });
  history();
  try{
   const batch=ids.length>1?{batch_targets:ids,required_rooms:act('required').checked?ids:[]}:{};
   const {id:qid}=await api('queue',{...route(ids[0]),...batch,message,files:attached.map(({relay,...file})=>file),attachment_target:relay?.to,kind:kind.value,reset,criterion,...budget});
   temps.forEach(k=>{if(pendingMsgs.has(k))pendingMsgs.get(k).task_id=qid});
   if(input.value===draft)input.value='';files=files.filter(f=>!attached.includes(f));contents();reset=false;budget={};act('ctx').textContent='上下文';kind.value='normal'
  }catch(e){temps.forEach(k=>pendingMsgs.delete(k));fail(e)}finally{sending=false}
  refresh();if(!node.hidden)input.focus();poll()
 };
 input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send.click()}};
 const applyDraft=draft=>{
  if(readonly)return;
  if(draft.drop)kind.value='normal';
  if(draft.target&&room(draft.target)&&usable(room(draft.target))&&relationAllowed(id,draft.target,'send'))chosen=new Set([draft.target]);
  if(draft.criterion)criterion=String(draft.criterion).slice(0,2000);
  if(draft.message)input.value=String(draft.message).slice(0,24000);
  refresh();input.focus()
 };
 const watch=readonly
  ?(j=>j.source===id||j.target===id||j.active===id||(j.active_rooms||[]).includes(id))
  :(j=>j.source===id&&(chosen.has(j.target)||j.batch_targets?.some(k=>chosen.has(k))));
 function clearLocalHistory(){
  sequence++;pendingMsgs.clear();reset=false;act('ctx').textContent='上下文';
  feed.replaceChildren();
  if(!node.hidden)history()
 }
 windows.set(id,{node,refresh,history,input,raise,applyDraft,watch,readonly,close,clearLocalHistory,addFiles});refresh();if(!readonly)input.focus()
}

const STATE_PRIORITY={idle:0,thinking:1,tool:2,dispatching:3,waiting_sub:4,review:5,waiting_user:6,error:7};
const STATE_CLASS={thinking:'state-thinking',tool:'state-tool',dispatching:'state-dispatching',waiting_sub:'state-waiting-sub',review:'state-review',waiting_user:'state-waiting-user',error:'state-error'};
const STATE_TITLE={idle:'空闲',thinking:'思考中',tool:'执行工具',dispatching:'下发任务',waiting_sub:'等待下属',review:'审核中',waiting_user:'等待用户',error:'异常'};
let inspectedRoom='',inspectedNode=null;

function getRoomLiveState(id){
 const r=room(id);
 if(!r)return {kind:'idle',badge:'',op:''};
 if(r.paused)return {kind:'idle',badge:'暂停',op:'已暂停'};
 let best=null;
 const pick=(cand)=>{
  if(!best||(STATE_PRIORITY[cand.kind]||0)>(STATE_PRIORITY[best.kind]||0))best=cand
 };
 for(const j of jobs){
  if(j.finished)continue;
  const rs=j.room_states?.[id];
  if(rs){
   let badge=rs.op||'';
   if(rs.kind==='waiting_sub')badge=rs.progress||rs.op||'等待下属';
   else if(rs.kind==='review')badge=rs.op||'审核中';
   else if(rs.kind==='waiting_user')badge=rs.op||'等待处理';
   else if(rs.kind==='error')badge=rs.op||'异常';
   else if(rs.kind==='thinking')badge='思考中';
   pick({...rs,badge});
   continue
  }
  const hit=j.target===id||j.active===id||(j.active_rooms||[]).includes(id);
  if(!hit)continue;
  if(j.status==='失败'||j.status==='已中断'||j.status==='冷却重试中'){
   const badge=j.status==='冷却重试中'&&j.resume_at?'冷却至 '+new Date(j.resume_at*1000).toLocaleTimeString():j.status;
   pick({kind:'error',badge,op:badge,task_id:j.id,task_title:j.title||j.task,error:j.error})
  }else if(j.status==='待确认'||j.status==='等待授权'){
   pick({kind:'waiting_user',badge:j.status,op:j.status,task_id:j.id,task_title:j.title||j.task,waiting_for:[j.question||j.approval?.title||j.status]})
  }else if(!j.done){
   pick({kind:'thinking',badge:j.status||'思考中',op:j.status||'思考中',task_id:j.id,task_title:j.title||j.task})
  }
 }
 return best||{kind:'idle',badge:'',op:''}
}

function renderInspector(){
 const box=$('inspector');if(!box)return;
 if(!inspectedRoom||!room(inspectedRoom)){box.hidden=true;inspectedRoom='';return}
 const r=room(inspectedRoom),st=getRoomLiveState(r.id);
 if(st.kind==='idle'&&!box.dataset.pinnedIdle){box.hidden=true;inspectedRoom='';return}
 box.hidden=false;
 const head=el('div','','bar');
 const titleWrap=el('div','','bar');
 titleWrap.append(el('h3',r.name),el('span',STATE_TITLE[st.kind]||'运行中','tag '+(st.kind==='error'?'rejected':st.kind==='waiting_user'?'pending':st.kind==='review'?'approved':'draft')));
 const closeBtn=button('×',()=>{box.hidden=true;delete box.dataset.pinnedIdle;inspectedRoom=''});
 head.append(titleWrap,closeBtn);
 const body=[head];

 const secTask=el('div','','inspSec');
 secTask.append(el('b','当前任务与状态'),el('div',(st.task_title||'当前无在途任务')+(st.op?' · '+st.op:'')));
 const job=jobs.find(j=>j.id===st.task_id);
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
 if(instruction){const detail=el('details','');detail.append(el('summary','节点指令'),el('div',instruction));detail.open=!!box.querySelector('details[open]');secTask.append(detail)}
 const start=st.started_at||job?.created,count=st.calls??st.call_count??job?.calls,stats=[];
 if(start){
  const elapsed=Math.max(0,Math.floor(Date.now()/1000-start));
  stats.push('已耗时 '+Math.floor(elapsed/60)+'分'+String(elapsed%60).padStart(2,'0')+'秒')
 }
 if(count!=null)stats.push('调用次数 '+count);
 if(stats.length)secTask.append(el('div',stats.join(' · ')));
 if(st.error)secTask.append(el('div','异常：'+st.error,'danger'));
 body.push(secTask);
 if(st.waiting_targets?.length){
  const secW=el('div','','inspSec');secW.append(el('b','等待对象（'+(st.progress||st.waiting_targets.length)+'）'));
  const ul=el('ul','','inspList');
  for(const w of st.waiting_targets){ul.append(el('li',`${w.name} · ${w.state}${w.op?'（'+w.op+'）':''}`))}
  secW.append(ul);body.push(secW)
 }else if(st.waiting_for?.length){
  const secW=el('div','','inspSec');secW.append(el('b','阻塞等待'),el('div',st.waiting_for.join('；')));body.push(secW)
 }
 const ops=st.recent_tools||st.recent_ops;
 if(ops?.length){
  const secOps=el('div','','inspSec');secOps.append(el('b','最近操作'));
  const ul=el('ul','','inspList');
  for(const op of ops.slice(-5).reverse())ul.append(el('li',op));
  secOps.append(ul);body.push(secOps)
 }
 const foot=el('div','','bar');foot.style.marginTop='10px';
 foot.append(button('打开对话',()=>openPanel(r.id)));
 if(st.task_id)foot.append(button('任务详情',()=>taskDetail(st.task_id),'primary'));
 if(st.kind==='waiting_user'&&(job?.approval||job?.question))addTaskActions(foot,job);
 body.push(foot);
 box.replaceChildren(...body)
}

function openInspector(id){
 inspectedRoom=id;delete $('inspector')?.dataset.pinnedIdle;renderInspector()
}

function paintJobs(){
 if(!board)return;
 const activeEdges=[];
 for(const j of jobs){
  if(j.finished)continue;
  if(Array.isArray(j.active_edges)&&j.active_edges.length)activeEdges.push(...j.active_edges);
  else if(!j.done){
   for(const ar of (j.active_rooms||[j.active]))if(j.source&&ar)activeEdges.push({source:j.source,target:ar,kind:'dispatch'})
  }
 }
 for(const n of document.querySelectorAll('.node')){
  const id=n.dataset.id,r=room(id);if(!r)continue;
  const st=getRoomLiveState(id);
  n.classList.toggle('running',st.kind!=='idle'&&st.kind!=='error');
  for(const cls of Object.values(STATE_CLASS))n.classList.remove(cls);
  if(STATE_CLASS[st.kind])n.classList.add(STATE_CLASS[st.kind]);
  n.querySelector('.badge').textContent=st.badge||'';
  n.title=st.error||(st.op?r.name+' · '+st.op:r.name);
 }
 document.querySelectorAll('.wire').forEach(w=>{
  w.classList.remove('flow','flow-fwd','flow-rev','flow-review');
  const from=w.dataset.from,to=w.dataset.to;
  if(!from||!to)return;
  const hit=activeEdges.find(ae=>(ae.source===from&&ae.target===to)||(ae.source===to&&ae.target===from));
  if(!hit)return;
  w.classList.add('flow',hit.source===from?'flow-fwd':'flow-rev');
  if(hit.kind==='review')w.classList.add('flow-review')
 });
 if(inspectedRoom&&!$('inspector')?.hidden)renderInspector()
}
let jobBefore=0;
let polling=false,polledOnce=false,jobView=false,approvalKey='',pausePending=false,pauseEpoch=0;
function setPaused(value){
 const changed=paused!==value;paused=value;
 $('pause').textContent=paused?'恢复全部':'暂停全部';
 if(changed)refreshPanels()
}
function adoptBoard(next){
 board=next;undo.length=redo.length=0;
 for(const id of selection)if(!room(id))selection.delete(id);
 if(link&&!room(link))link='';
 menu.hidden=true;draw();refreshPanels()
}
const deferred=new Set();
async function poll(){
 if(polling||!board)return;polling=true;
 try{
  const prev=new Map(jobs.map(j=>[j.id,j])),revision=board.revision,epoch=pauseEpoch;
  const current=canvasId;
  const known=Object.fromEntries(jobs.filter(j=>j.done).map(j=>[j.id,j.rev]));
  const state=await api('jobs',{revision,view:'updates',known});
  if(current!==canvasId)return;
  syncHistoryEpoch(current,state.history_epoch,state.auto_cleared);
  jobBefore=state.before;
  const changedRows=new Map(state.jobs.map(j=>[j.id,j]));
  jobs=state.ids?state.ids.map(id=>changedRows.get(id)||prev.get(id)).filter(Boolean):state.jobs;
  if(!pausePending&&epoch===pauseEpoch)setPaused(state.paused);
  if(state.board&&board.revision===revision&&!saving&&!busy&&!drag&&!areaDrag&&!drawing&&!document.querySelector('dialog[open]'))adoptBoard(state.board);
  const fresh=jobs.filter(j=>j.done&&prev.get(j.id)?.rev!==j.rev&&(!j.finished||prev.has(j.id)||polledOnce));
  const changed=jobs.filter(j=>!prev.has(j.id)||prev.get(j.id).rev!==j.rev||prev.get(j.id).status!==j.status);
  for(const w of windows.values()){
   if((fresh.length||changed.some(j=>w.watch(j)||(w.readonly&&!j.done))||(w.readonly&&changed.length))&&!w.node.hidden)w.history();
   let out=w.node.querySelector('.preview');
   if(!out){out=el('div','','preview');w.node.querySelector('.compose').before(out)}
   out.textContent=jobs.filter(j=>w.watch(j)&&!j.done).map(j=>j.preview||j.status).join(' · ')
  }
  polledOnce=true;
  for(const j of fresh)if(j.error||j.confirmation)notify((room(j.target)?.name||'任务')+' · '+(j.error||'等待确认'));
  // 只保留仍在等待的审批，避免长期运行时累积过期编号。
  const approvals=jobs.filter(j=>!j.finished&&j.approval);
  if(deferred.size){
   const live=new Set(approvals.map(j=>j.approval.id));
   for(const id of deferred)if(!live.has(id))deferred.delete(id)
  }
  const pending=approvals.find(j=>!deferred.has(j.approval.id));
  if(!pending){
   approvalKey='';
   if($('approval').open)$('approval').close()
  }
  if(pending&&approvalKey!==pending.approval.id){
   const d=$('approval');approvalKey=pending.approval.id;
   d.querySelector('h2').textContent=pending.approval.title;d.querySelector('pre').textContent=pending.approval.detail;
   const key=approvalKey;
   let submitting=false;
   const decide=async (accept,task_scope=false)=>{
    if(submitting)return;
    submitting=true;
    try{await api('approve',{id:pending.id,approval:key,accept,task_scope})}catch(e){fail(e)}
    finally{if(approvalKey===key){d.close();approvalKey=''}}
   };
   const later=()=>{deferred.add(pending.approval.id);approvalKey='';d.close()};
   $('allowTask').hidden=!pending.approval.scope;
   $('allowTask').onclick=()=>decide(true,true);
   $('allow').onclick=()=>decide(true);$('deny').onclick=()=>decide(false);$('later').onclick=later;d.oncancel=e=>{e.preventDefault();later()};
   if(!d.open)d.showModal()
  }
  const open=jobs.filter(j=>!j.finished).length;
  $('tasks').textContent='任务'+(open?' '+open:'');
  const unread=await api('unread');$('inbox').textContent='收件箱'+(unread?' '+unread:'');
  paintJobs();if(jobView&&$('tools').open)jobRows()
 }catch(e){$('tasks').textContent='连接中断'}finally{polling=false}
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
 const groups=[[],[],[]];
 for(const j of [...jobs].reverse()){
  groups[TaskCenter.group(j)].push(j)
 }
 const signature=JSON.stringify(groups.map(group=>group.map(j=>[j.id,j.rev,j.status,j.active,j.approval?.id,j.title])));
 if(list.dataset.signature===signature)return;
 list.dataset.signature=signature;
 const expanded=list.querySelector('details')?.open,scroll=list.scrollTop;
 const focus=list.contains(document.activeElement)?document.activeElement.closest('.job')?.dataset.id:null;
 list.replaceChildren();
 const controls=$('jobControls');
 if(controls&&!controls.querySelector('details[open]')){
  controls.replaceChildren();
  TaskCenter.controls(controls,jobs,jobBefore,async()=>{await poll();$('tasks').click()},
   msg=>uiConfirm(msg,{title:'管理任务',ok:'确认',danger:true}),canvasId);
  controls.querySelector('details').addEventListener('toggle',e=>{
    if(!e.target.open&&controls.isConnected){delete list.dataset.signature;jobRows()}
  })
 }
 groups.forEach((group,i)=>{
  if(!group.length)return;
  const section=el(i===2?'details':'section','');
  if(i===2)section.open=!!expanded;
  section.append(el(i===2?'summary':'h3',['待处理','运行中','已结束'][i]+' · '+group.length));
  for(const j of group){
   const line=el('div','','job taskRow');line.dataset.id=j.id;
   const open=button(j.title||j.task||j.id.slice(0,8),()=>taskDetail(j.id),'taskTitle');
   line.append(open,el('span',room(j.active||j.target)?.name||'原员工','planMeta'),el('span',j.status,'tag'));
   if(j.approval)line.append(button('授权',()=>{deferred.delete(j.approval.id);poll()},'primary'));
   else if(i===0)line.append(button('处理',()=>taskDetail(j.id),'primary'));
   section.append(line)
  }
  list.append(section)
 });
 if(!jobs.length)list.textContent='暂无运行记录';
 if(focus)Array.from(list.querySelectorAll('.job')).find(n=>n.dataset.id===focus)?.querySelector('button')?.focus({preventScroll:true});
 list.scrollTop=scroll
}
function taskTabs(active){
 const tabs=el('div','','tabBar');
 tabs.append(
  button('任务',()=>$('tasks').click(),active==='tasks'?'chosen':''),
  button('计划',openSchedules,active==='plans'?'chosen':''),
  button('会议',()=>openMeetings(),active==='meetings'?'chosen':''),
  button('评价',()=>openMetrics(),active==='metrics'?'chosen':'')
 );
 return tabs
}
$('tasks').onclick=()=>{
 const body=dialog('任务中心');jobView=true;
 const list=el('div',''),controls=el('div','');controls.id='jobControls';list.id='jobRows';body.append(taskTabs('tasks'),controls,list);jobRows()
};
function openSchedules(){
 const body=dialog('定时计划'),rows=el('div','');
 body.append(taskTabs('plans'),rows);
 const dest=el('select',''),interval=el('input',''),msg=el('textarea','');
 const schedTargets=neighbors('main').filter(r=>usable(r)&&!r.portal&&!r.delegate&&!r.level&&!r.agent&&!fileAccess(board,r).level&&r.mode!=='native');
 for(const r of schedTargets)dest.append(new Option(r.name,r.id));
 if(!schedTargets.length)dest.append(new Option('暂无符合条件的员工（须关闭委托且为 L0）',''));
 interval.type='number';interval.min=5;interval.value=1440;msg.placeholder='定时消息';
 const addPlanBtn=button('创建计划',async()=>{
  if(!dest.value){notify('暂无可用于定时任务的员工');return}
  if(!await uiConfirm('定时调用所选员工可能消耗模型额度，确认启用？',{title:'创建定时计划',ok:'启用'}))return;
  try{await api('schedule',{target:dest.value,message:msg.value,minutes:interval.value});msg.value='';await reloadTimers()}catch(e){fail(e)}
 },'primary');
 addPlanBtn.disabled=!schedTargets.length;
 const form=el('details','','scheduleForm');form.append(el('summary','新建计划'),dest,el('label','间隔（分钟）'),interval,msg,addPlanBtn);body.append(form);
 let seq=0;
 async function reloadTimers(){
  const request=++seq,timers=await api('timers');if(request!==seq||!currentPage(body))return;
  rows.replaceChildren();
  if(!timers.length){rows.append(el('div','暂无计划','planMeta'));form.open=true}
  for(const t of timers){
   const line=el('div','','bar job');
   line.append(el('span',(room(t.target)?.name||'已删除的员工')+' · '+(t.error||new Date(t.next*1000).toLocaleString())+' · '+t.message.slice(0,40)),button('删除',async()=>{await api('unschedule',{id:t.id});await reloadTimers()},'danger'));rows.append(line)
  }
 }
 reloadTimers().catch(fail)
}
$('pause').onclick=async()=>{
 if(pausePending||!board)return;
 pausePending=true;pauseEpoch++;$('pause').disabled=true;
 const value=!paused;
 try{await api('pause',{value});setPaused(value)}catch(e){fail(e)}
 finally{pausePending=false;pauseEpoch++;$('pause').disabled=false}
};
function download(name,data){
 const a=el('a','');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
async function rewind(stack,other){
 if(!stack.length)return;const prev=board;
 if(await commit(g=>Object.assign(g,stack.at(-1),{revision:g.revision}),false)){stack.pop();other.push(prev)}
}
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
async function switchTo(id){
 if(jobs.some(j=>!j.done)){notify('请等待任务完成或先取消');return}
 storage.orchestraCanvas=id;saveView(true)
}
async function newCanvas(graph,imported=false,presetName=''){
 const name=presetName||await uiPrompt('输入新画布名称','',{title:'新建画布',maxLength:40});
 if(!name||!name.trim())return;
 try{const {id}=await api('new_canvas',{graph,name:name.trim(),imported});switchTo(id)}catch(e){fail(e)}
}
function template(type){
 const g=structuredClone(board);g.relations=[];g.areas=[];g.rooms=[{id:'main',name:'main',x:0,y:-140,profile:'',agent:false,color:'jade',memory:''}];g.edges=[];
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
 ['新建员工',()=>create()],[drawing?'取消绘制':'绘制工作区',toggleDrawing],
 ['AI 生成工作流',()=>openNewCanvas('ai')],['新建画布',()=>openNewCanvas()]]);
$('settingsMenu').onclick=()=>navMenu('settingsMenu',[['配置管理',manage],['工作区管理',openAreas],['画布属性',()=>canvasPage('settings')],[''],['工作区文件',()=>openWorkspace()],['共享记忆',()=>openKnowledge()]]);
$('boards').onclick=()=>canvasPage();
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
  body.append(saveRow,button('清空所有聊天记录和上下文',clearCanvasHistory,'danger'));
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
   if(!minutes.reportValidity())return;
   const options=resourceOptions.value();if(!options)return;
   const res=await api('update_canvas',{...options,name:nextName,theme,bg,seconds:Number(minutes.value)*60,revision:board.revision});
   adoptBoard(res.board);notify('画布设置已保存');if(currentPage(body))$('tools').close()
  }catch(e){fail(e)}
 },'primary'));
 const lName=el('label','画布名称');lName.append(nameInput);
 body.append(lName,lMin,el('span','主题颜色'),dots,bgRow,resourceOptions.panel,saveRow);return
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
  body.append(el('div','暂无其他画布可拼接，先点击右上“＋ 新建画布”。','planMeta'))
 }
}
function openNewCanvas(tab='manual',savedForm=null){
 if(locked())return;
 const body=dialog('新建画布');
 const tabs=el('div','','tabBar');
 tabs.append(
  button('手动新建',()=>openNewCanvas('manual'),tab==='manual'?'chosen':''),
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
 if(document.querySelector('dialog[open]'))return;
 if(e.key==='Escape'){
  if(drawing||areaDrag){endAreaDraw();return}
  if(!menu.hidden)menu.hidden=true;
  else if(link){link='';draw()}
  else if(selection.size){selection.clear();draw()}
  else {const w=[...windows.values()].filter(v=>!v.node.hidden).sort((a,b)=>+b.node.style.zIndex- +a.node.style.zIndex)[0];w?.close()}
  return
 }
 if(e.target.closest('input,textarea,select'))return;
 if(e.ctrlKey&&e.key==='z')rewind(undo,redo);
 if(e.ctrlKey&&e.key==='y')rewind(redo,undo);
 if(e.key==='Delete')removeMany()
};
let viewWidth=canvas.clientWidth,viewHeight=canvas.clientHeight;
window.onresize=()=>{
 const width=canvas.clientWidth,height=canvas.clientHeight;if(!width||!height)return;
 if(board){ox+=(width-viewWidth)/2;oy+=(height-viewHeight)/2;view()}
 viewWidth=width;viewHeight=height;
 for(const {node} of windows.values())if(!node.hidden)place(node,node.offsetLeft,node.offsetTop)
};
if(wfChannel){
 wfChannel.onmessage=ev=>{
  const m=ev.data||{};
  if(m.type==='select_canvas'&&m.canvas&&m.canvas!==canvasId&&typeof switchTo==='function'){switchTo(m.canvas)}
 };
 wfChannel.postMessage({type:'workflow_opened',canvas:canvasId});
 window.addEventListener('pagehide',()=>wfChannel.postMessage({type:'workflow_closed'}));
 window.addEventListener('beforeunload',()=>wfChannel.postMessage({type:'workflow_closed'}));
}
api('board').then(data=>{
 ({board,available,catalog,paused}=data);$('pause').textContent=paused?'恢复全部':'暂停全部';
  // 旧版剖面图的视口偏移不适用于平面坐标，首次打开时重新居中。
  const legacyMode=storage['viewMode-'+canvasId];delete storage['viewMode-'+canvasId];
  let v;if(legacyMode!=='iso')try{v=JSON.parse(storage['view-'+canvasId]||'null')}catch{}
  if(Array.isArray(v)&&v.length===3&&v.every(Number.isFinite)&&v[0]>=.05&&v[0]<=2){[scale,ox,oy]=v;view()}else fit();
 draw();poll();setInterval(poll,1200);
 setInterval(syncCatalog,4000);window.addEventListener('focus',syncCatalog);
 const draftRaw=storage['plannerDraft-'+canvasId];
 if(draftRaw){
  delete storage['plannerDraft-'+canvasId];saveView();
  try{
   const draft=JSON.parse(draftRaw);
   if(draft&&draft.message){
    openPanel('main');const mw=windows.get('main');
    if(mw){mw.applyDraft(draft);notify('已预填首条任务，核对后点击发送')}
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
  await poll();notify(op==='cancel'?'已请求取消':'已提交续办')
 }catch(e){fail(e)}
}
function receiptBadge(c){
 const names={delivered:'已送达',read:'已读取',executed:'已执行'};
 const badge=el('span',names[c.status]||c.status,'tag draft');
 badge.title=Object.keys(names).filter(k=>c[k+'_at']).map(k=>names[k]+' '+new Date(c[k+'_at']*1000).toLocaleString()).join('\n');
 return badge
}
async function interjectTask(id,n){
 const message=await uiPrompt('输入补充指示','',{title:'插话 · '+(room(n.target)?.name||n.target),maxLength:24000,ok:'发送'});
 if(!message?.trim())return;
 try{await api('interject',{id,target:n.target,node:n.id,message:message.trim()});notify('插话已送达');poll()}catch(e){fail(e)}
}
function addTaskActions(line,j){
 if(j.finished)return;
 if(j.approval)line.append(button('查看授权',()=>{deferred.delete(j.approval.id);poll()},'primary'));
 if(j.question)line.append(button('答复',()=>{
  const body=dialog('答复 · '+(room(j.active)?.name||j.active)),input=el('textarea','');
  input.rows=5;input.maxLength=24000;input.placeholder='输入决定或补充说明';
  body.append(el('pre',j.question),input,button('答复并继续',()=>{if(input.value.trim())return taskAction(j,'respond',{message:input.value.trim()})},'primary'));input.focus()
 },'primary'));
 if(j.status==='失败'||j.status==='已中断'||j.status==='冷却重试中'){
  const retry=async(backup=false,rebuild=false)=>{
   let applied=false;
   if(j.uncertain){
    if(!await uiConfirm('上次操作可能已执行，请先核实文件和外部操作。确认已核实？',{title:'核实操作状态',ok:'已核实'}))return;
    applied=await uiConfirm('上次操作是否已完成？选择“已执行”则跳过，“未执行”则重新申请。',{title:'确认操作结果',ok:'已执行',cancel:'未执行'})
   }
   const renew=Boolean(j.error?.includes('超时'));
   if(renew&&!await uiConfirm('按画布设置延长任务总时长？',{title:'延长时长',ok:'延长并继续'}))return;
   if(backup&&!await uiConfirm('将当前子任务及其资料交给备用配置处理？',{title:'切换备用配置',ok:'切换'}))return;
   return taskAction(j,'retry',{backup,rebuild,verified:j.uncertain,applied,renew})
  };
  if(j.status==='冷却重试中'){
   if(j.resume_at)line.append(el('span','将于 '+new Date(j.resume_at*1000).toLocaleTimeString()+' 自动重试','planMeta'));
   line.append(button('立即重试',()=>retry()))
  }else line.append(button('重试',()=>retry()),button('重建上下文',()=>retry(false,true)));
  if(room(j.active)?.backup&&!j.backup)line.append(button('切换备用',()=>retry(true)))
 }
 line.append(button('取消',async()=>{if(await uiConfirm('取消整个任务及未完成的子任务？',{title:'取消任务',ok:'取消任务',danger:true}))return taskAction(j,'cancel')},'danger'))
}
const artStatusClass={'草稿':'draft','待审':'pending','已驳回':'rejected','已通过':'approved','已交付':'delivered'};
function showFileHistory(taskId,rows){return fileHistoryPage(taskId,rows)}
async function taskDetail(id){
 try{
  const body=dialog('任务详情'),bar=el('div','','bar');
  const {nodes,runs,events,criterion,requirements,completion_report,state,artifacts=[],timeline=[],file_revisions=[],branches=[]}=await api('task_detail',{id});
  if(!currentPage(body))return;
  $('tools').querySelector('h2').textContent='任务 · '+(state.task||id.slice(0,8));
  bar.append(button('‹ 任务列表',()=>$('tasks').click()),el('b',state.status));
  if(!state.finished&&state.done)bar.append(button('组织调整',()=>openOrgAdjust(id,state)));
  bar.append(button('创建分支',()=>openBranchDialog(id,nodes,state)),button('围绕此任务开会',()=>openMeetings({task_id:id,topic:'讨论任务：'+(state.title||''),artifact_id:artifacts.at(-1)?.id||''})));
  if(file_revisions.length)bar.append(button('文件历史',()=>showFileHistory(id,file_revisions),'chosen'));
  addTaskActions(bar,state);body.append(bar,el('h3',state.title||state.task||'任务'),el('div',(state.calls||0)+' 次调用','planMeta'));
  taskUsage(body,state);
  if(completion_report&&!completion_report.ok){
   const box=el('div','','planWarn');
   box.append(el('b','完工核对：'+completion_report.status));
   for(const m of completion_report.missing_items||[])box.append(el('div','· '+m));
   body.append(box)
  }
  if(state.question||state.error)body.append(el('pre',state.question||state.error,'job'));
  const diffSlot=el('div','');body.append(diffSlot);
  if(!state.finished&&state.done){
   api('org_diff',{id}).then(d=>{
    if(!d.changed||!$('tools').open)return;
    const warn=el('div','','planWarn bar');
    warn.append(el('span','画布或配置已变化'+(d.escalated?'（含权限扩大）':'')+'，需核对确认后方可续办'),
     button('核对并调整',()=>openOrgAdjust(id,state),'primary'));
    diffSlot.replaceChildren(warn)
   }).catch(()=>{})
  }
  if(state.branch_of||branches.length){
   const relBox=el('div','','job');
   const line=el('div','','bar');line.style.flexWrap='wrap';
   if(state.branch_of)line.append(button('↑ 返回源任务 '+state.branch_of.slice(0,6),()=>taskDetail(state.branch_of),'chosen'));
   if(state.branch_label)line.append(el('span','分支标签：'+state.branch_label,'tag draft'));
   for(const b of branches){
    line.append(button(`${b.branch_label||b.id.slice(0,6)} · ${b.status}`,()=>taskDetail(b.id)))
   }
   relBox.append(line);body.append(relBox)
  }
  if(criterion)body.append(el('pre','验收条件：'+criterion));
  const depth=new Map();
  for(const n of nodes){
   const d=el('div','','job'),level=(depth.get(n.parent)??-1)+1;depth.set(n.id,level);
   d.style.marginLeft=Math.min(6,level)*18+'px';
   const head=el('div','','bar');
   head.append(el('b',(room(n.target)?.name||n.target)+' · '+n.state+' · '+n.calls+' 次调用'));
   if(n.communication)head.append(receiptBadge(n.communication));
   if(!state.done&&!n.coordinator&&['执行中','等待子任务','等待并行子任务'].includes(n.state)&&n.action!=='notice'&&!room(n.target)?.portal)head.append(button('插话',()=>interjectTask(id,n)));
   if(n.coordinator)head.append(el('span','协同批次 ×'+state.batch_targets.length,'tag draft'));
   if(n.recipient&&state.required_rooms.includes(n.target))head.append(el('span','必选','tag pending'));
   if(n.alias)head.append(el('span','步骤 '+n.alias,'tag draft'));
   if(n.live_op)head.append(el('span',n.live_op,'tag pending'));
   if(n.waiting_batch?.length)head.append(el('span','并行汇总 ×'+n.waiting_batch.length,'tag pending'));
   else if(n.batch)head.append(el('span','并行子任务','tag draft'));
   d.append(head,el('pre',n.message));
   if(n.tool_names){
    const tools=el('details','');
    tools.append(el('summary',(n.transport||'宿主工具')+' · '+n.tool_names.length+' 项'),el('pre',n.tool_names.join('、')||'未启用宿主工具'));
    d.append(tools)
   }
   if(n.directory)d.append(el('pre','独立目录：'+n.directory));
   if(n.error)d.append(el('pre','错误：'+n.error));
   if(n.output)d.append(el('pre',n.output));body.append(d)
  }
  if(artifacts.length){
   body.append(el('h3','独立成果（Artifacts）'));
   for(const a of artifacts){
    const card=el('div','','job artCard'),top=el('div','','bar');
    const title=el('b',`${a.name} · v${a.version}（${a.kind}）`);
    const badge=el('span',a.status,'tag '+(artStatusClass[a.status]||'draft'));
    top.append(title,badge,button('新窗口阅读',()=>openReader(a.kind==='code'&&!a.name.includes('.')?a.name+'.code':a.name,a.content),'readDoc'));
    card.append(top,el('div',`产出：${room(a.room)?.name||a.room}`+(a.reviewer?`　|　审查：${room(a.reviewer)?.name||a.reviewer}`:''),'planMeta'));
    if(a.review_notes)card.append(el('div','审查意见：'+a.review_notes,'planMeta'));
    const det=el('details','');det.append(el('summary','查看内容（'+a.content.length+' 字）'),el('pre',a.content));
    card.append(det);body.append(card)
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
    diffBar.append(selA,selB,btn);body.append(diffBar,diffOut)
   }
   if(branches.length){
    const cb=el('div','','bar diffBar'),selCur=el('select',''),selBr=el('select',''),selBrArt=el('select',''),cbOut=el('div','');
    for(const a of artifacts)selCur.append(new Option(`当前：${a.name} v${a.version}`,a.id));
    for(const b of branches)selBr.append(new Option(`分支：${b.branch_label||b.title.slice(0,18)}`,b.id));
    const loadBrArts=async()=>{
     selBrArt.replaceChildren();
     try{
      const bd=await api('task_detail',{id:selBr.value});
      for(const a of bd.artifacts||[])selBrArt.append(new Option(`${a.name} v${a.version}`,a.id));
      if(!selBrArt.options.length)selBrArt.append(new Option('该分支暂无成果',''))
     }catch(e){fail(e)}
    };
    selBr.onchange=loadBrArts;loadBrArts();
    cb.append(selCur,selBr,selBrArt,button('跨分支对比',async()=>{
     if(!selBrArt.value){notify('所选分支暂无成果');return}
     try{
      const res=await api('artifact_diff',{task:id,right_task:selBr.value,left:selCur.value,right:selBrArt.value});
      cbOut.replaceChildren(el('pre',res.diff))
     }catch(e){fail(e)}
    }));
    body.append(cb,cbOut)
   }
  }
  body.append(el('h3','执行记录'));
  for(const [stamp,status,count] of runs)body.append(el('div',new Date(stamp*1000).toLocaleString()+' · '+status+' · '+count+' 次调用'));
  if(timeline.length){
   body.append(el('h3','结构化工作时间线'));
   const box=el('div','','tlBox');
   for(const ev of timeline){
    const row=el('div','','tlRow');
    row.append(el('small',new Date(ev.stamp*1000).toLocaleTimeString()),el('b',ev.actor||room(ev.room)?.name||ev.room),el('span',({delivered:'已送达',read:'已读取',executed:'已执行',follow_up:'追加要求',progress_report:'进度汇报',broadcast_down:'广播',interject_queued:'插话',circuit_open:'通信熔断',escalate:'升级',manager_request:'业务请示',manager_decision:'主管决定'})[ev.kind]||ev.kind,'tag draft'),el('span',ev.summary));
    box.append(row)
   }
   body.append(box)
  }else body.append(el('pre',events.join(' → ')))
 }catch(e){fail(e)}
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
  if(diff.uncertain){toSel.disabled=true;body.append(el('div','存在未核实的外部操作，禁止直接转派。','planWarn'))}
  const replyInput=el('textarea','');replyInput.rows=2;replyInput.placeholder='（可选）若任务为待确认且不转派，可在此输入答复并直接继续';
  const ackLabel=el('label',''),ackChk=el('input','');ackChk.type='checkbox';
  ackLabel.append(ackChk,'我已核对上述组织变化，确认重绑定并作废旧授权令牌');
  const reason=el('input','');reason.placeholder='调整备注（可选）';reason.maxLength=80;
  const doRebind=async resume=>{
   if(!ackChk.checked){notify('请先勾选确认');return}
   try{
    await api('rebind_task',{id:taskId,rev:diff.rev,confirm:true,reassign_to:toSel.value,
     reason:reason.value.trim(),resume,message:replyInput.value.trim()});
    notify(resume?'已重绑定并提交续办':'已重绑定任务');await poll();if(currentPage(body))taskDetail(taskId)
   }catch(e){fail(e)}
  };
  const lTo=el('label','转派目标'),lReason=el('label','备注');lTo.append(toSel);lReason.append(reason);
  const barA=el('div','','bar');barA.append(button('仅重绑定',()=>doRebind(false)),button('重绑定并继续',()=>doRebind(true),'primary'));
  body.append(lTo,lReason,state.status==='待确认'?replyInput:el('div',''),ackLabel,barA);
  body.append(el('h3','B. 动态增派新员工（默认 L0 禁用文件访问）'));
  const rName=el('input','');rName.maxLength=40;rName.placeholder='例如：补充审查 / 临时测试';
  const rProf=el('select','');rProf.append(new Option('暂不绑定',''),...profiles().map(p=>new Option(p.name,p.id)));
  const rParent=el('select','');
  for(const r of board.rooms)rParent.append(new Option(r.id==='main'?'main（主管）':r.name,r.id,false,r.id===(state.target||'main')));
  const rAct=el('select','');rAct.append(...options({delegate:'委派任务（send + delegate）',review:'独立审核（send + review）',send:'普通通信（send）'},'delegate'));
  const rMem=el('textarea','');rMem.rows=2;rMem.maxLength=1000;rMem.placeholder='新员工职责说明';
  const mvLabel=el('label',''),mvChk=el('input','');mvChk.type='checkbox';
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
 for(const r of neighbors('main').filter(r=>usable(r)&&!r.portal))targetSel.append(new Option(r.name,r.id,false,r.id===state.target));
 const msg=el('textarea','');msg.rows=4;msg.maxLength=24000;msg.value=nodes[0]?.message||'';
 const bkLabel=el('label',''),bkChk=el('input','');bkChk.type='checkbox';
 bkLabel.append(bkChk,'切换至目标员工的备用配置（须已绑定）');
 const submit=button('创建并运行分支',async()=>{
  try{
   const res=await api('branch_task',{id:sourceId,label:label.value.trim(),target:targetSel.value,message:msg.value.trim(),backup:bkChk.checked});
   notify('已创建分支任务');await poll();if(currentPage(body))taskDetail(res.id)
  }catch(e){fail(e)}
 },'primary');
 const l1=el('label','分支标签'),l2=el('label','入口员工'),l3=el('label','分支指令');
 l1.append(label);l2.append(targetSel);l3.append(msg);
 const bar=el('div','','bar');bar.append(button('返回详情',()=>taskDetail(sourceId)),submit);
 body.append(l1,l2,l3,bkLabel,bar)
}
async function openMeetings(preset=null){
 const body=dialog('临时会议');
 body.append(taskTabs('meetings'));
 const avail=board.rooms.filter(r=>r.id!=='main'&&!r.portal&&usable(r)&&r.accept!==false);
 const topic=el('textarea','');topic.rows=3;topic.maxLength=4000;
 topic.placeholder='输入圆桌讨论议题（仅只读讨论，不执行文件写入或委托）';
 if(preset?.topic)topic.value=preset.topic;
 const partBox=el('div','','planPool'),chosen=new Set(avail.slice(0,3).map(r=>r.id));
 const hostSel=el('select','');
 const syncHost=()=>{
  const cur=hostSel.value;hostSel.replaceChildren();
  for(const r of avail)if(chosen.has(r.id))hostSel.append(new Option(r.name,r.id,false,r.id===cur))
 };
 for(const r of avail){
  const label=el('label',''),chk=el('input','');chk.type='checkbox';chk.checked=chosen.has(r.id);
  chk.onchange=()=>{if(chk.checked)chosen.add(r.id);else chosen.delete(r.id);syncHost()};
  label.append(chk,r.name);partBox.append(label)
 }
 syncHost();
 const rounds=el('select','');rounds.append(...options({'1':'1 轮','2':'2 轮','3':'3 轮'},'2'));
 const saveLabel=el('label',''),saveChk=el('input','');saveChk.type='checkbox';saveChk.checked=!!preset?.task_id;saveChk.disabled=!preset?.task_id;
 saveLabel.append(saveChk,preset?.task_id?'将会议决议沉淀为该任务的 Artifact':'关联任务后可将决议沉淀为 Artifact');
 const startBtn=button('发起会议',async()=>{
  const list=[...chosen];
  if(!topic.value.trim()){notify('请填写会议议题');return}
  if(list.length<2||list.length>6){notify('请选择 2 至 6 名参会员工');return}
  startBtn.disabled=true;
  try{
   const res=await api('start_meeting',{topic:topic.value.trim(),participants:list,host:hostSel.value,
    rounds:Number(rounds.value),task_id:preset?.task_id||'',artifact_id:preset?.artifact_id||'',save_artifact:saveChk.checked});
   if(currentPage(body))meetingDetail(res.id)
  }catch(e){fail(e);startBtn.disabled=false}
 },'primary');
 const lTopic=el('label','会议议题'),lHost=el('label','主持人'),lRounds=el('label','讨论轮数');
 lTopic.append(topic);lHost.append(hostSel);lRounds.append(rounds);
 const grid=el('div','','planGrid');grid.append(lHost,lRounds,el('div',''));
 body.append(lTopic,el('b','参会员工（2–6 人）'),partBox,grid,saveLabel,startBtn,el('h3','历史与进行中会议'));
 try{
  const rows=await api('meetings');
  if(!rows.length)body.append(el('div','暂无会议记录','planMeta'));
  for(const m of rows){
   const card=el('div','','job'),top=el('div','','bar');
   top.append(button(m.topic.slice(0,36)+' ›',()=>meetingDetail(m.id),'chosen'),el('span',m.status,'tag '+(m.status==='已完成'?'approved':m.status==='失败'?'rejected':'pending')));
   card.append(top,el('div',`${m.participants.length} 名员工 · ${m.rounds} 轮 · ${new Date(m.updated*1000).toLocaleString()}`,'planMeta'));
   body.append(card)
  }
 }catch(e){fail(e)}
}
async function meetingDetail(id){
 try{
  const body=dialog('会议详情'),m=await api('meeting_detail',{id});
  if(!currentPage(body))return;
  $('tools').querySelector('h2').textContent='会议 · '+m.topic.slice(0,28);
  const bar=el('div','','bar');
  bar.append(button('‹ 会议列表',()=>openMeetings()),el('span',m.status,'tag '+(m.status==='已完成'?'approved':m.status==='失败'?'rejected':'pending')));
  bar.append(button('刷新',()=>meetingDetail(id)));
  if(m.status==='执行中')bar.append(button('取消会议',async()=>{try{await api('cancel_meeting',{id});if(currentPage(body))meetingDetail(id)}catch(e){fail(e)}},'danger'));
  if(m.task)bar.append(button('查看关联任务',()=>taskDetail(m.task)));
  body.append(bar,el('pre',m.topic));
  body.append(el('div','参会：'+m.participants.map(k=>room(k)?.name||k).join('、')+'　|　主持：'+(room(m.host)?.name||m.host),'planMeta'));
  if(m.error)body.append(el('pre','错误：'+m.error,'job'));
  body.append(el('h3','讨论记录'));
  if(!m.transcript.length)body.append(el('div','等待发言中…','planMeta'));
  for(const t of m.transcript){
   const c=el('div','','turnCard');
   c.append(el('b',`第 ${t.round} 轮 · ${t.name}`),el('pre',t.text));
   body.append(c)
  }
  if(m.resolution){
   body.append(el('h3','最终决议'+(m.resolution_artifact?'（已存为 Artifact）':'')),el('pre',m.resolution))
  }
 }catch(e){fail(e)}
}
async function openMetrics(){
 const body=dialog('表现评价');
 body.append(taskTabs('metrics'));
 try{
  const data=await api('metrics'),ov=data.overview;
  const pct=v=>v===null||v===undefined?'—':v+'%';
  const fmtMs=v=>v===null||v===undefined?'—':(v/1000).toFixed(1)+'s';
  const cards=el('div','','metricCards');
  for(const [k,v] of [
   ['总任务',ov.tasks_total],['已完成',ov.tasks_completed],['部分完成',ov.tasks_partial||0],['失败 / 中断',ov.tasks_failed],
   ['总调用',ov.total_calls],['平均调用 / 任务',ov.avg_calls_per_task],['并行汇总批',ov.parallel_batches],
   ['独立成果',ov.artifacts_total],['通过 / 驳回',ov.artifacts_approved+' / '+ov.artifacts_rejected],['会议次数',ov.meetings_total]
  ]){
   const c=el('div','','metricCard');c.append(el('small',k),el('strong',String(v)));cards.append(c)
  }
  body.append(cards,usageLedger(data),button('组织诊断',()=>openAdvisor()),el('h3','配置表现评价'));
  const pt=el('table','','metricTable'),ph=el('tr','');
  for(const h of ['配置','调用','节点','均耗','成功率','通过率','监督','提示'])ph.append(el('th',h));
  pt.append(ph);
  for(const p of data.profiles){
   const tr=el('tr','');
   for(const v of [p.name,p.calls,p.nodes,fmtMs(p.avg_ms),pct(p.success_rate),pct(p.approval_rate),p.supervised,p.hint||'—'])tr.append(el('td',String(v)));
   pt.append(tr)
  }
  body.append(pt,el('h3','员工表现'));
  const rt=el('table','','metricTable'),rh=el('tr','');
  for(const h of ['员工','当前配置','调用','节点','均耗','成功率','成果','参会'])rh.append(el('th',h));
  rt.append(rh);
  for(const r of data.rooms){
   const tr=el('tr','');
   for(const v of [r.name,r.profile_name,r.calls,r.nodes,fmtMs(r.avg_ms),pct(r.success_rate),r.artifacts,r.meetings])tr.append(el('td',String(v)));
   rt.append(tr)
  }
  body.append(rt)
 }catch(e){fail(e)}
}
$('inbox').onclick=async()=>{
 const body=dialog('主管 · 收件箱');
 body.append(button('历史会话',openArchive));
 try{
  const canvas=canvasId;
  const {rows:mails,before}=await api('inbox_view');
  if(!currentPage(body)||canvas!==canvasId)return;
  async function update(op,fields){
   if(!currentPage(body)||canvas!==canvasId)return;
   try{
    await api(op,fields);
    const unread=await api('unread');
    if(canvas===canvasId)$('inbox').textContent='收件箱'+(unread?' '+unread:'');
    if(currentPage(body)&&canvas===canvasId)$('inbox').click();
   }catch(e){fail(e)}
  }
  if(mails.some(m=>!m.seen))body.append(button('全部标为已读',()=>update('inbox',{mark:'all'})));
  if(mails.length)body.append(button('清空收件箱',async()=>{
   if(await uiConfirm('清空当前画布的全部来信？任务和聊天记录会保留。',{title:'清空收件箱',ok:'确认清空',danger:true}))await update('clear_inbox',{before});
  },'danger'));
  if(!mails.length)body.append(el('p','暂无消息','planMeta'));
  for(const m of mails){
   const d=el('div','','job'),bar=el('div','','bar');
   const label=(m.seen?'':'● ')+m.sender+' · '+m.kind;
   bar.append(m.task?button(label+' ›',()=>taskDetail(m.task),'chosen'):el('strong',label),el('span',new Date(m.stamp*1000).toLocaleString()));
   if(!m.seen)bar.append(button('标为已读',()=>update('inbox',{mark:m.id})));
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
  const cfgInfo=`重试 ${r.retries??2} 次`+(r.cooldown_reset===false?'':' · 间歇 '+((r.cooldown_minutes??5)+'m×'+(r.cooldown_cycles??2)))+(r.auto_compact===false?'':' · 自动压缩');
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
  if(jobs.some(j=>!j.done)){notify('请等待当前任务完成或先取消后再切换画布');return}
  const name=nameInput.value.trim();if(!name){notify('请填写画布名称');return}
  applyBtn.disabled=true;
  try{
   const {id}=await api('apply_plan',{target:'new_canvas',name,graph:plan.graph});
   if(draftChk.checked)storage['plannerDraft-'+id]=JSON.stringify(plan.initial_task);
   switchTo(id)
  }catch(e){fail(e);applyBtn.disabled=false}
 },'primary');
 if(ackChk){applyBtn.disabled=true;ackChk.onchange=()=>{applyBtn.disabled=!ackChk.checked}}
 const bar=el('div','','bar');
 bar.append(button('返回修改需求',()=>openPlanner(form)),applyBtn);body.append(bar)
}
