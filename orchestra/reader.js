'use strict';
// 独立阅读窗口只接收文本，不执行文档中的 HTML，也不加载远程资源。
function renderReader(doc,title,source){
 const make=(tag,text='')=>{const n=doc.createElement(tag);n.textContent=text;return n};
 doc.title=title+' · Orchestra';
 doc.documentElement.lang='zh-CN';
 doc.head.append(make('style', `
 *{box-sizing:border-box}body{margin:0;color:#25382f;background:#fcfcfa;font:16px/1.85 "Segoe UI","Microsoft YaHei UI",sans-serif;overflow-wrap:anywhere}
 header{position:sticky;top:0;display:flex;gap:6px;align-items:center;padding:12px 4%;background:#fff;border-bottom:1px solid #dce5e0;font-size:14px}
 header b{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 button{background:transparent;color:#355a4c;border:0;border-radius:8px;padding:7px 12px;cursor:pointer;font:inherit;white-space:nowrap}
 button:hover,button[aria-pressed=true]{background:#e2efe9}
 main{max-width:820px;margin:auto;padding:28px 6% 75px}
 h1,h2,h3,h4,h5,h6{line-height:1.45;margin:1.4em 0 .5em;color:#163c32}
 main>:first-child{margin-top:0}p{margin:.8em 0;white-space:pre-line}
 blockquote{border-left:3px solid #619884;background:#edf4f0;margin:14px 0;padding:8px 16px;white-space:pre-line}
 pre,code{background:#eaf0ed;border-radius:5px;font: .92em/1.6 Consolas,monospace}
 code{padding:2px 5px}pre{padding:16px;overflow:auto}pre.raw{padding:0;background:none;white-space:pre-wrap}
 section{overflow:auto}table{border-collapse:collapse;width:100%;font-size:.94em}th,td{border:1px solid #dbe4df;padding:7px 12px;text-align:left}th{background:#eaf0ed}
 th input{display:block;width:10em;max-width:100%;min-width:0}
 hr{border:0;border-top:1px solid #dbe4df;margin:24px 0}
 `));
 const bar=make('header'),body=make('main'),preview=make('button','阅读'),raw=make('button','原文');
 bar.append(make('b',title),preview,raw);doc.body.replaceChildren(bar,body);
 function inline(tag,text){
  const n=make(tag);
  const parts=text.split(/(\x60[^\x60\n]+\x60|\*\*[^*\n]+\*\*|~~[^~\n]+~~|\[[^\]\n]+\]\([^) \n]+\)|\*(?!\s)[^*\n]+(?<!\s)\*|(?<!\w)_(?!\s)[^_\n]+(?<!\s)_(?!\w))/);
  parts.forEach((part,i)=>{
   if(i%2===0)n.append(part);
   else if(part.startsWith('\x60'))n.append(make('code',part.slice(1,-1)));
   else if(part.startsWith('**'))n.append(make('strong',part.slice(2,-2)));
   else if(part.startsWith('~~'))n.append(make('del',part.slice(2,-2)));
   else if(part.startsWith('['))n.append(part.replace(/^\[([^\]]+)\]\(([^)]+)\)$/,'$1（$2）'));
   else n.append(make('em',part.slice(1,-1)))
  });
  return n
 }
 const cells=line=>line.trim().replace(/^\||\|$/g,'').split('|').map(s=>s.trim());
 function parse(){
  const lines=source.replace(/\r\n?/g,'\n').split('\n');
  const lists=[];let paragraph=[];
  const flush=()=>{if(paragraph.length)body.append(inline('p',paragraph.join('\n')));paragraph=[]};
  for(let i=0;i<lines.length;i++){
   const line=lines[i],s=line.trim(),item=s.match(/^([-*+]|\d+[.)])\s+(.+)/);
   if(item){
    flush();
    const tag=/^\d/.test(item[1])?'ol':'ul',indent=line.match(/^\s*/)[0].replace(/\t/g,'    ').length;
    while(lists.at(-1)?.indent>indent)lists.pop();
    if(lists.at(-1)?.indent===indent&&lists.at(-1).node.localName!==tag)lists.pop();
    if(lists.at(-1)?.indent!==indent){
     const node=make(tag),parent=lists.at(-1)?.node.lastElementChild||body;
     if(tag==='ol')node.start=parseInt(item[1],10);
     parent.append(node);lists.push({indent,node})
    }
    lists.at(-1).node.append(inline('li',item[2]));continue
   }
   lists.length=0;
   const heading=s.match(/^(#{1,6})\s+(.+)/),fence=s.match(/^(\x60{3,}|~{3,})/);
   if(fence){
    flush();const code=[];
    while(++i<lines.length&&!lines[i].trim().startsWith(fence[1]))code.push(lines[i]);
    body.append(make('pre',code.join('\n')))
   }else if(!s)flush();
   else if(heading){flush();body.append(inline('h'+heading[1].length,heading[2]))}
   else if(/^(-{3,}|\*{3,}|_{3,})$/.test(s)){flush();body.append(make('hr'))}
   else if(s.startsWith('>')){
    flush();const quote=[s.slice(1).trim()];
    while(lines[i+1]?.trimStart().startsWith('>'))quote.push(lines[++i].trim().slice(1).trim());
    body.append(inline('blockquote',quote.join('\n')))
   }
   else if(s.includes('|')&&lines[i+1]?.includes('|')&&cells(lines[i+1]).every(c=>/^:?-{3,}:?$/.test(c))){
    flush();const section=make('section'),table=make('table');
    const row=(text,tag)=>{const tr=make('tr');for(const c of cells(text))tr.append(inline(tag,c));table.append(tr)};
    row(s,'th');i++;
    while(lines[i+1]?.includes('|'))row(lines[++i],'td');
    section.append(table);body.append(section)
   }else paragraph.push(line)
  }
  flush()
 }
 function structured(){
  if(/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(source)){
   bar.replaceChildren(bar.firstChild);
   const img=make('img');img.src=source;img.alt=title;let scale=100;
   for(const delta of [-25,25]){const b=make('button',delta<0?'缩小':'放大');b.onclick=()=>{scale=Math.max(25,Math.min(500,scale+delta));img.style.width=scale+'%'};bar.append(b)}
   img.style.width='100%';body.append(img);return
  }
  if(/\.json$/i.test(title)){
   try{
    const root=JSON.parse(source);
    function branch(key,value){
     if(!value||typeof value!=='object')return make('div',key+JSON.stringify(value));
     const d=make('details');d.style.marginLeft='1em';d.append(make('summary',key+(Array.isArray(value)?'数组':'对象')+' · '+Object.keys(value).length));
     d.ontoggle=()=>{if(d.open&&d.children.length===1)for(const [k,v] of Object.entries(value))d.append(branch(k+' : ',v))};return d
    }
    const tree=branch('',root);tree.open=true;body.append(tree);
    const pretty=make('details');pretty.append(make('summary','格式化'),make('pre',JSON.stringify(root,null,2)));body.append(pretty)
   }catch(e){body.append(make('p','JSON 校验失败：'+e.message))}return
  }
  if(/\.[ct]sv$/i.test(title)){
   const sep=/\.tsv$/i.test(title)||source.split('\n',1)[0].includes('\t')?'\t':',';
   const rows=[];let row=[],cell='',quoted=false;
   for(let i=0;i<source.length;i++){
    const c=source[i];if(c==='"'){if(quoted&&source[i+1]==='"'){cell+='"';i++}else quoted=!quoted}
    else if(!quoted&&c===sep){row.push(cell);cell=''}
    else if(!quoted&&(c==='\n'||c==='\r')){
     if(c==='\r'&&source[i+1]==='\n')i++;
     row.push(cell);rows.push(row);row=[];cell=''
    }else cell+=c
   }
   if(cell||row.length)rows.push([...row,cell]);
   const head=rows.shift()||[],table=make('table'),section=make('section'),tr=make('tr'),data=make('tbody'),filters=[];
   section.style.maxHeight='74vh';section.append(table);table.append(tr,data);body.append(section);
   function refresh(){data.replaceChildren();for(const values of rows){if(filters.some((f,i)=>!(values[i]||'').includes(f.value)))continue;const r=make('tr');for(const v of values)r.append(make('td',v));data.append(r)}}
   head.forEach((h,i)=>{const th=make('th'),b=make('button',h+' ↕'),f=make('input');let dir=1;th.style.cssText='position:sticky;top:0';f.placeholder='筛选';f.oninput=refresh;filters.push(f);b.onclick=()=>{rows.sort((a,b)=>dir*(a[i]||'').localeCompare(b[i]||'','zh',{numeric:true}));dir*=-1;refresh()};th.append(b,f);tr.append(th)});refresh();return
  }
  if(/\.(code|py|js|ts|kt|java|css|html|xml|yaml|toml|sql|cpp|c|go|rs)$/i.test(title)){
   const code=make('pre');source.split('\n').forEach((line,i)=>{const n=make('span',String(i+1).padStart(5)+' │ ');n.style.color='#789388';code.append(n);line.split(/\b(def|class|function|return|if|else|for|while|const|let|var|import|from|async|await|try|except|true|false|null|None|fun|val)\b/g).forEach((v,j)=>{if(j%2){const k=make('b',v);k.style.color='#8545ab';code.append(k)}else code.append(v)});code.append('\n')});body.append(code);return
  }
  parse()
 }
 const offsets=[0,0];let mode=-1;
 function show(index){
  if(index===mode)return;
  if(mode>=0)offsets[mode]=doc.documentElement.scrollTop;
  mode=index;body.replaceChildren();
  preview.setAttribute('aria-pressed',String(!index));raw.setAttribute('aria-pressed',String(!!index));
  if(index){const pre=make('pre',source);pre.className='raw';body.append(pre)}else structured();
  doc.documentElement.scrollTop=offsets[index]
 }
 preview.onclick=()=>show(0);raw.onclick=()=>show(1);show(0)
}

function openAttachment(file){
 if(['image/png','image/jpeg','image/webp'].includes(file.type))openReader(file.name,'data:'+file.type+';base64,'+file.data);
 else openReader(file.name,new TextDecoder().decode(Uint8Array.from(atob(file.data),c=>c.charCodeAt(0))))
}
function openReader(title,source,fallback=false){
 if(typeof source!=='string')return;
 if(desktop&&!fallback&&source.length<700000){
  window.chrome.webview.postMessage({key:desktopKey,reader:{title,text:source}});return
 }
 const win=desktop?null:window.open('','_blank','popup,width=880,height=820,resizable=yes');
 if(win){win.opener=null;renderReader(win.document,title,source);return}
 // 弹窗受限或文档超出原生 HTML 大小限制时仍可在应用内阅读。
 const d=el('dialog','','readerFallback'),frame=el('iframe','');
 frame.title=title;d.append(button('关闭',()=>d.close()),frame);
 d.onclose=()=>d.remove();document.body.append(d);d.showModal();renderReader(frame.contentDocument,title,source)
}
