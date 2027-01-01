// 画布默认额度与单次发送的覆盖值共用表单。仅在保存时读取。
function resourceFields(source, scope='task'){
 const panel=el('div','','resourceForm'),fields=new Map();
 function field(key,title,initial,options=null){
  const label=el('label',title),control=el(options?'select':'input');
  if(options){for(const [v,name] of Object.entries(options))control.add(new Option(name,v))}
  else if(typeof initial==='boolean'){control.type='checkbox';control.checked=!!(source[key]??initial)}
  else{
   control.type='number';control.required=true;control.min=0;
   control.step=key.includes('price')||key==='budget_cost'?'any':'1';
   if(key==='max_concurrency'){control.min=1;control.max=32}
   if(key==='context_window_tokens'){control.min=4000;control.max=2000000}
  }
  if(control.type!=='checkbox')control.value=source[key]??initial;
  if(scope==='profile')control.defaultValue=control.value;
  control.name=key;fields.set(key,control);label.append(control);panel.append(label)
 }
 if(scope!=='profile'){
  field('budget_tokens','Token 上限（0 不限）',0);field('budget_cost','费用上限（美元，0 不限）',0);
  if(scope!=='resume'){
   field('budget_policy','达到上限后','warn',{warn:'提醒',pause:'挂起确认',downgrade:'改用经济配置'});
   field('priority','任务优先级','normal',{high:'高',normal:'普通',background:'后台'})
  }
  if(scope==='task')field('lightweight','轻量任务',false)
 }
 if(scope==='canvas'||scope==='profile')field('max_concurrency','并发上限',2);
 if(scope==='canvas')field('economy_route','轻量任务优先用备用配置',false);
 if(scope==='profile'){
  field('context_window_tokens','画布上下文窗口（Token）',1000000);
  field('input_price','输入单价',1);field('output_price','输出单价',3);field('cached_price','缓存单价',0.25)
 }
 function value(){
  const data={};
  for(const [key,c] of fields){
   if(!c.checkValidity()){
    const details=c.closest('details');if(details)details.open=true;
    c.reportValidity();return null
   }
   if(scope==='profile'&&c.valueAsNumber===Number(c.defaultValue))continue;
   data[key]=c.type==='checkbox'?c.checked:c.type==='number'?c.valueAsNumber:c.value
  }
  return data
 }
 return {panel,value}
}
function canvasResources(){
 const details=el('details','','resourceBox'),base=resourceFields(board,'canvas');
 details.append(el('summary','模型窗口、预算与调度'),base.panel);
 const choice=el('select'),rates=el('div'),limits={__proto__:null,...board.profile_limits};
 const concurrency=base.panel.querySelector('[name=max_concurrency]');
 choice.setAttribute('aria-label','单独设置配置');
 function refreshChoices(){
  const current=choice.value;
  choice.replaceChildren(new Option('单独设置配置…',''));
  for(const {name,id} of profiles()){
   const custom=Object.keys(limits[id]||{}).length>0;
   choice.add(new Option(name+(custom?' · 已自定义':''),id))
  }
  choice.value=current
 }
 refreshChoices();
 let selected='',editor,original;
 function save(){
  if(!editor)return true;
  const data=editor.value();if(!data)return false;
  if(original||Object.keys(data).length)limits[selected]={...original,...data};
  else delete limits[selected];
  refreshChoices();return true
 }
 choice.onchange=()=>{
  if(!save()){choice.value=selected;return}
  selected=choice.value;editor=null;rates.replaceChildren();if(!selected)return;
  original=limits[selected];
  const row=profile(selected);
  // 只预览并发默认值，画布预算留到保存时再校验。
  const max=concurrency.validity.valid?concurrency.valueAsNumber:board.max_concurrency??2;
  const values={max_concurrency:max,context_window_tokens:row?.context_window_tokens??row?.detected_context_window??1000000,...original};
  editor=resourceFields(values,'profile');
  const prices=['input_price','output_price','cached_price'].filter(k=>Object.hasOwn(original||{},k)).length;
  rates.append(el('h4',`配置限额与${prices===3?'配置单价':prices?'混合单价':'默认单价'}（美元 / 百万 Token）`),editor.panel,button('跟随默认',()=>{
   delete limits[selected];selected=choice.value='';editor=null;rates.replaceChildren();refreshChoices()
  }))
 };
 details.append(choice,rates);
 return {panel:details,value:()=>{const v=base.value();return v&&save()?{...v,profile_limits:limits}:null}}
}
function editTaskResources(initial,apply){
 const body=dialog('本次发送 · 预算与优先级'),form=resourceFields({...board,...initial});
 const bar=el('div','','bar');body.append(form.panel,bar);
 bar.append(button('跟随画布',()=>{apply({});$('tools').close()}),button('确定',()=>{
  const data=form.value();if(data){apply(data);$('tools').close()}
 },'primary'))
}
// 每轮只替换数值；刻度表示本轮自动压缩线，满格始终是模型窗口。
function contextMeter(){
 const bar=el('span','','contextMeter');bar.hidden=true;
 bar.setAttribute('role','meter');bar.setAttribute('aria-label','上下文占用');
 bar.setAttribute('aria-valuemin','0');bar.setAttribute('aria-valuemax','100');
 bar.append(el('span','','contextLabel'),el('span','','contextTrack'),el('span','','contextValue'));
 return bar
}
function showContext(bar,data){
 const {used,window:capacity,limit,estimated}=data||{};
 if(!(Number.isSafeInteger(used)&&used>0&&Number.isSafeInteger(capacity)&&capacity>0)){
  bar.hidden=true;return ''
 }
 const ratio=used/capacity,fill=Math.min(100,ratio*100);
 const line=limit>0&&limit<=capacity?limit:0;
 const percent=value=>value<.001?'<0.1%':Number((value*100).toFixed(1))+'%';
 const label=(estimated?'≈':'')+percent(ratio);
 const amount=n=>n.toLocaleString('zh-CN');
 const tip='最近一轮上下文'+(estimated?'（估算）':'')+'：'+amount(used)+' / '+amount(capacity)+' Token · '+label+
  (line?' · 自动压缩线 '+percent(line/capacity)+'（'+amount(line)+'）':' · 自动压缩已关闭');
 bar.hidden=false;
 if(bar.title===tip)return tip;
 bar.title=tip;bar.setAttribute('aria-valuetext',tip);bar.setAttribute('aria-valuenow',String(fill));
 bar.classList.toggle('atLimit',used>=(line||capacity));
 bar.style.setProperty('--used',fill+'%');bar.style.setProperty('--limit',line?line/capacity*100+'%':'-5px');
 bar.firstElementChild.textContent='上下文';bar.lastElementChild.textContent=label;
 return tip
}
function usdCost(n){return '$'+Number(n||0).toFixed(6)}
function taskUsage(body,state){
 if(state.total_tokens||state.budget_cost||state.budget_tokens){
  body.append(el('div',[(state.estimated?'估算 ':'')+(state.total_tokens||0)+(state.budget_tokens?' / '+state.budget_tokens:'')+' Token',
   '输入内缓存 '+(state.cached_tokens||0),(state.price_source||'本地')+'估算 '+usdCost(state.cost_est)+(state.budget_cost?' / $'+state.budget_cost:'')].join(' · '),'planMeta'))
 }
 if(state.budget_warning)body.append(el('div',state.budget_warning,'planWarn'));
 if(state.status==='预算挂起'){
  const editor=resourceFields(state,'resume');body.append(editor.panel,button('更新预算并继续',()=>{
   const data=editor.value();if(data)return taskAction(state,'resume_budget',data)
  },'primary'))
 }
}
function usageLedger(data){
 const box=el('details','','resourceBox'),view=el('div','','usageScroll'),tabs=el('div','','tabBar');
 const ov=data.overview,cache=ov.cache_read_tokens>0?` · 任务独立缓存读取 ${ov.cache_read_tokens} Token`:'';
 box.append(el('summary',`用量与费用 · ${ov.total_tokens||0} Token · 本地估算 ${usdCost(ov.cost_est)}${cache}`),tabs,view);
 function draw(key){
  const table=el('table','','metricTable'),head=table.insertRow();
  const separate=key==='tasks'&&ov.cache_read_tokens>0;
  for(const label of ['名称','输入','输出','输入内缓存','合计','本地估算（美元）',...(separate?['独立缓存读取']:[]),'Token 计量'])head.append(el('th',label));
  for(const x of data[key]||[]){
   const row=table.insertRow();row.append(el('td',x.name||x.id));
   for(const v of [x.in_tokens,x.out_tokens,x.cached_tokens,x.total_tokens,(x.price_source?x.price_source+' ':'')+usdCost(x.cost_est),...(separate?[x.cache_read_tokens]:[]),x.estimated?'含估算':x.total_tokens?'已上报':'—'])row.append(el('td',String(v??0)))
  }
  for(const b of tabs.children)b.classList.toggle('chosen',b.dataset.key===key);
  view.replaceChildren(table)
 }
 for(const [k,v] of Object.entries({rooms:'员工',profiles:'配置',tasks:'任务'})){
  const b=button(v,()=>draw(k));b.dataset.key=k;tabs.append(b)
 }
 box.ontoggle=()=>{
  if(!box.open)return;
  if(!view.firstChild)draw('rooms');
  box.scrollIntoView({block:'nearest'})
 };return box
}
