'use strict';
// 截获所有请求，使用真实的画布资源与虚构任务；不启动服务端或访问登录站点。
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({channel:process.env.ORCHESTRA_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 try{
  const page=await browser.newPage({viewport:{width:620,height:680}}),errors=[],requests=[];
  let rejectOnce=true;
  page.setDefaultTimeout(4800);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
   const url=new URL(route.request().url());
   if(url.origin!=='https://orchestra.invalid'){errors.push(url.origin);return route.abort()}
   if(url.pathname==='/api'){
    const req=route.request().postDataJSON();
    // 不加载真实画布；只测量发送给宿主的原生请求，禁用自动轮询。
    if(req.op==='board')return route.fulfill({status:409,json:{error:'离线画布'}});
    requests.push(req);
    if(req.op==='form_open')return route.fulfill({json:{value:req.field==='folder'?'D:/示例':''}});
    if(req.op==='respond'){
     if(rejectOnce){rejectOnce=false;return route.fulfill({status:409,json:{error:'未接收答复'}})}
     return route.fulfill({json:{}})
    }
    errors.push(req.op);return route.abort()
   }
   if(!/^\/[a-z_]+\.(js|css|html)$/.test(url.pathname))return route.fulfill({status:204,body:''});
   return route.fulfill({path:path.join(__dirname,'../orchestra',url.pathname)})
  });
  const fields=[
   {id:'name',type:'text',label:'名称',required:true},
   {id:'amount',type:'number',label:'数值',min:0,max:10,required:true},
   {id:'mode',type:'select',label:'模式',options:['自动','手动'],default:'手动'},
   {id:'note',type:'textarea',label:'补充',when:{field:'mode',value:'手动'},required:true},
   {id:'items',type:'multi',label:'范围',options:['甲','乙'],required:true},
   {id:'flag',type:'boolean',label:'保留',required:true,default:false},
   {id:'day',type:'date',label:'日期',default:'2026-06-20'},
   {id:'at',type:'time',label:'时间',default:'19:30'},
   {id:'folder',type:'directory',label:'位置'},
   {id:'file',type:'file',label:'文档',default:'D:/原件'},
   {id:'doc',type:'link',label:'参考',url:'https://docs.invalid/'},
   {id:'sign',type:'login',label:'登录',url:'https://login.invalid/auth',required:true}
  ];
  await page.goto('https://orchestra.invalid/index.html');
  await page.waitForFunction(()=>document.getElementById('notice').textContent==='离线画布');
  await page.evaluate(fields=>{
   board={rooms:[{id:'main',name:'主控'},{id:'one',name:'主管'}]};poll=async()=>{};
   const j={id:'task',rev:7,source:'main',active:'one',target:'one',status:'待确认',done:true,question:'请补充信息',form:{id:'fid',title:'信息表',fields}};
   jobs=[j];
   const box=el('div',''),feed=el('div','');box.id='fixture';feed.id='chatFixture';
   document.body.append(box,feed);addTaskActions(box,j);
   chatEntries(feed,[{task_id:j.id,user:'测试',source:'main',target:'one'}],'main',new Map([[j.id,j]]),'','one',()=>{throw Error('误用聊天输入框')});
   if(chatInstruction({...j,form:null}).op!=='respond')throw Error('普通答复损坏');
   for(const [id,n] of [[1,box],[2,feed]])Object.assign(n.style,{position:'fixed',zIndex:999,top:id*80+'px'})
  },fields);
  const modal=page.locator('dialog.infoForm'),click=name=>modal.getByRole('button',{name,exact:true}).click();
  const open=()=>page.locator('#fixture').getByText('填写信息表').click();
  const submit=()=>click('提交并继续');
  await page.locator('#chatFixture .chatGuide').click();await click('暂不处理');await modal.waitFor({state:'detached'});
  assert.deepEqual(requests,[]);
  await open();await submit();assert.equal(await modal.locator(':invalid').count()>=1,true);
  await modal.getByLabel('名称').fill('样例');await modal.getByLabel('数值').fill('11');await submit();
  assert.equal(await modal.getByLabel('数值').evaluate(e=>e.validity.rangeOverflow),true);
  await modal.getByLabel('数值').fill('0');await modal.getByLabel('补充').fill('不应提交');
  await modal.getByLabel('模式').selectOption('自动');assert.equal(await modal.getByLabel('补充').isVisible(),false);
  await modal.getByLabel('甲').check();await click('选择目录');await click('选择文件');
  assert.equal(await modal.getByLabel('文档').inputValue(),'D:/原件');
  assert.equal(await modal.locator('a').count(),0);assert.match(await modal.innerText(),/login\.invalid/);
  await click('打开网页 ↗');await click('前往登录 ↗');await submit();
  assert.equal(await modal.getByLabel('我已完成登录').isChecked(),false);
  const ref={canvas:'default',id:'task',rev:7,form_id:'fid'};
  assert.deepEqual(requests.splice(0),['folder','file','doc','sign'].map(field=>({...ref,op:'form_open',field})));
  await modal.getByLabel('我已完成登录').check();await submit();
  await modal.getByText('未接收答复').waitFor();assert.equal(await modal.getByLabel('名称').inputValue(),'样例');
  assert.equal(requests.length,1);const rejected=requests.pop();
  await submit();await modal.waitFor({state:'detached'});assert.deepEqual(requests[0],rejected);
  assert.deepEqual(requests.pop(),{...ref,op:'respond',values:{name:'样例',amount:0,mode:'自动',items:['甲'],flag:false,day:'2026-06-20',at:'19:30',folder:'D:/示例',file:'D:/原件',sign:true},declined:false});
  await open();await modal.getByLabel('名称').fill('无需外发');await click('拒绝');await modal.waitFor({state:'detached'});
  assert.deepEqual(requests.pop(),{...ref,op:'respond',values:{},declined:true});
  for(const field of [{id:'bad',label:'密码',type:'text'},{id:'bad',label:'网站',type:'login',url:'http://example.invalid'}]){
   await page.evaluate(field=>jobs[0].form.fields=[field],field);await open();
   assert.equal(await modal.getByRole('alert').isVisible(),true);assert.equal(await modal.locator('input').count(),0);
   await click('暂不处理');await modal.waitFor({state:'detached'})
  }
  await page.evaluate(()=>jobs[0].form.fields=[{id:'version',type:'text',label:'版本'}]);await open();
  await modal.getByLabel('版本').fill('password=synthetic');await submit();
  assert.equal(await modal.getByLabel('版本').evaluate(e=>e.validity.customError),true);
  await modal.getByLabel('版本').fill('示例');
  await page.evaluate(()=>jobs=[{...jobs[0],rev:8}]);await submit();assert.match(await modal.innerText(),/任务已变化/);
  assert.deepEqual(requests,[]);assert.deepEqual(errors,[]);
  console.log('P53 桌面信息表、任务与聊天入口、校验、暂缓、拒绝、过期及链接隔离 OK')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
