/* P20 组织顾问面板；由 desktop.py 注入后提供全局 openAdvisor()。 */
(function () {
  'use strict';
  function table(parent, labels, rows) {
    const grid=el('table','','metricTable');
    for(const [i,values] of [labels,...rows].entries()){
      const tr=el('tr','');
      for(const value of values)tr.append(el(i?'td':'th',String(value??'—')));
      grid.append(tr)
    }
    const scroll=el('div','','metricScroll');scroll.append(grid);parent.append(scroll)
  }
  function approve(item){
    return new Promise(resolve=>{
      const popup=el('dialog',''), label=el('label',''), check=el('input','');
      check.type='checkbox';check.checked=false;
      label.append(check,'已核对并同意这项变更');
      const yes=button('确认应用',()=>popup.close('ok'),'primary');
      yes.disabled=true; check.onchange=()=>{yes.disabled=!check.checked};
      const bar=el('div','','bar');bar.append(button('取消',()=>popup.close()),yes);
      popup.append(el('h2','安全审批'),el('h3',item.title),el('p',item.reason),label,bar);
      popup.onclose=()=>{popup.remove();resolve(popup.returnValue==='ok'&&check.checked)};
      document.body.append(popup);popup.showModal()
    })
  }
  async function openAdvisor(){
    const body=dialog('组织顾问'), canvas=canvasId;
    const active=()=>currentPage(body)&&canvas===canvasId;
    const bar=el('div','','bar'), size=el('select',''), out=el('div','');
    for(const n of [20,50,100])size.append(new Option('近 '+n+' 项任务',n));
    size.setAttribute('aria-label','体检范围');size.style.width='auto';size.style.margin='0';
    bar.style.flexWrap='wrap';
    bar.append(button('返回评价',()=>openMetrics()),size,button('重新体检',load));body.append(bar,out);
    size.onchange=load;
    let generation=0;
    async function load(){
      const ticket=++generation, limit=Number(size.value);
      out.replaceChildren(el('p','正在体检…'));
      try{
        const [data,versions]=await Promise.all([api('org_advisor',{limit}),api('org_versions',{limit:8})]);
        if(!active()||ticket!==generation)return;
        const plan=data.proposal, name=id=>data.org_snapshot.rooms[id]?.name||id;
        const profileName=id=>id?profile(id)?.name||'配置已失效':'未配置';
        const valid=()=>active()&&ticket===generation;
        const pct=v=>v==null?'—':v+'%';
        out.replaceChildren(el('h3','v'+plan.org_version+' · '+data.totals.tasks+' 项任务 · '+data.totals.calls+' 次调用'));
        if(data.bottlenecks.length)table(out,['岗位','审核 / 秒','队列 / 秒','下属 / 秒','平均等待 / 秒','占比'],
          data.bottlenecks.map(x=>[x.room,x.kinds.review,x.kinds.queue,x.kinds.sub,x.avg_seconds,pct(x.wait_share)]));
        const details=el('details','');details.append(el('summary','模型与岗位'));
        table(details,['岗位','配置','调用','驳回','补办','均耗 / ms','均费','诊断'],data.model_fit.map(x=>[
          x.room,profileName(x.profile),x.calls,pct(x.rejection_rate),pct(x.repair_rate),x.avg_ms,x.avg_cost,x.signal||'—']));
        out.append(details);
        for(const x of data.idle)out.append(el('p',x.room+' · '+x.reason));
        for(const x of data.overlap)out.append(el('p',name(x.left)+' 与 '+name(x.right)+' · 职责相似度 '+x.similarity+'%'));
        out.append(el('h3','优化提案'));
        if(!plan.actions.length)out.append(el('p','暂无提案'));
        for(const item of plan.actions){
          const line=el('div','','bar proposalRow');
          line.append(el('strong',item.title),el('span',item.reason),button(item.dangerous?'审批':'应用',async()=>{
            if(!valid()||locked())return;
            if(item.dangerous&&!await approve(item))return;
            if(!valid()||locked())return;
            saving=true;
            try{
              const result=await api('org_apply',{proposal_id:item.id,signature:plan.signature,revision:plan.revision,limit,confirm:item.dangerous===true});
              if(canvas===canvasId)adoptBoard(result.board);
              if(valid())await load()
            }finally{saving=false}
          }));out.append(line)
        }
        out.append(el('h3','版本与验收'));
        if(versions.length){
          const history=el('details','');history.append(el('summary','组织快照'));
          for(const v of versions){
            const row=el('details','');row.append(el('summary','v'+v.snapshot.org_version+' → v'+v.org_version+' · '+v.reason+' · '+new Date(v.stamp*1000).toLocaleString()));
            const snap=v.snapshot;
            table(row,['变更前岗位','配置','职责','策略'],Object.values(snap.rooms).map(x=>[
              x.name,profileName(x.profile),x.memory||'—',policies[x.policy||'silent']||'未知策略']));
            history.append(row)
          }
          out.append(history)
        }
        const caption=t=>'v'+t.org_version+' · '+t.status+' · '+t.title+' · '+t.id.slice(0,6);
        if(data.history.length){
          const pick=el('select','');pick.setAttribute('aria-label','历史代表任务');
          for(const t of data.history)pick.append(new Option(caption(t),t.id));
          out.append(pick,button('在当前组织重跑',async()=>{
            const t=data.history.find(x=>x.id===pick.value);
            if(!valid()||!await uiConfirm('按原指令重新执行「'+t.title+'」？可能产生费用及外部写入。',{title:'重跑验收',ok:'重跑'}))return;
            if(!valid())return;
            const result=await api('branch_task',{org_rerun:true,id:t.id,rev:t.rev,revision:plan.revision,confirm:true});
            if(valid()){notify('已创建验收分支 '+result.id.slice(0,6));await load()}
          },'primary'))
        }else out.append(el('p','暂无可重跑的旧版任务'));
        if(data.pairs.length){
          const pick=el('select',''), comparison=el('div','');pick.setAttribute('aria-label','验收分支');
          for(const t of data.pairs)pick.append(new Option(caption(t),t.id));
          out.append(pick,button('查看对照',async()=>{
            const t=data.pairs.find(x=>x.id===pick.value);
            if(!valid())return;
            const result=await api('org_compare',{before:t.before,after:t.id});
            if(!valid()||pick.value!==t.id)return;
            comparison.replaceChildren();
            table(comparison,['指标','优化前','优化后','变化'],[['成功率 / %','success_rate'],['调用均耗 / ms','avg_ms'],['平均等待 / 秒','avg_wait_seconds'],['Token'+(result.before.estimated||result.after.estimated?'（含估算）':''),'total_tokens'],['预估费用','cost_est']].map(([label,key])=>[label,result.before[key],result.after[key],result.delta[key]]))
          }),comparison);
          pick.onchange=()=>comparison.replaceChildren()
        }
      }catch(error){if(active()&&ticket===generation)out.replaceChildren(el('p',error.message))}
    }
    await load()
  }
  window.openAdvisor = openAdvisor;
})();
