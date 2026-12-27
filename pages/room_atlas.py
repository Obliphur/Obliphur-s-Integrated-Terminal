"""人物部件合图：只接受内置角色与指定方向组，不将用户界面传入的文本或路径发给模型。"""
import json
from pathlib import Path

HEAD_SETS = {
    'axes': ('s', 'w', 'n', 'e'),
    'diagonal': ('sw', 'nw', 'ne', 'se'),
}
NAMES = {'claudia': 'Claudia', 'charlotte': 'Charlotte', 'gemina': 'Gemina'}
FACING = {'s': '正面', 'w': '纯侧面朝画面左', 'n': '背面', 'e': '纯侧面朝画面右',
          'sw': '斜前朝画面左', 'nw': '斜后朝画面左', 'ne': '斜后朝画面右', 'se': '斜前朝画面右'}


def head_sheet(comm, model, group):
    import ai_assist
    name = NAMES.get(str(model))
    directions = HEAD_SETS.get(str(group))
    if not name or not directions:
        raise ValueError('角色或方向组不可用')
    refs = getattr(comm, 'snapshot_refs', None)
    if not refs:
        raise ValueError('请先配置常服三视图和支持参考图的生图模型')
    profile = comm.ai.task_profile('image')
    if not profile or not ai_assist.image_reference_capable(profile):
        raise ValueError('当前生图模型不支持参考图')
    rows = [row for row in refs.list_refs() if str(row.get('tag')).casefold() == name.casefold()
            and row.get('outfit_preset') == 'preset_default']
    if len(rows) != 1:
        raise ValueError(f'请为 {name} 保留一张明确的常服三视图')
    path = Path(refs.ref_path(rows[0]['id'])).resolve()
    if not path.is_relative_to(Path(refs.dir).resolve()) or not path.is_file() or path.stat().st_size > 12*1024**2:
        raise ValueError('常服三视图文件缺失或过大')
    raw = path.read_bytes()
    if ai_assist.image_mime(raw) not in ('image/png', 'image/jpeg', 'image/webp'):
        raise ValueError('常服三视图格式不可用')
    order = '、'.join(FACING[d] for d in directions)
    prompt = (f'为 {name} 绘制一张正方形游戏像素头像图集。参考图仅供识别脸、发型、发色、眼睛和肤色。'
              '固定等距镜头，轻微俯视，精细方块像素分层发丝，方形像素五官，深色单像素外轮廓，平涂色阶，'
              '同一人的中性表情、睁眼，保留眼睛左右差异；不画眼镜、发饰、耳机、衣物、颈肩、手或文字。'
              '只画头部到下巴，长发在下巴处结束，长发后段由游戏另画。背面不画眼睛。'
              '严格两行两列，四个等大方格，背景纯白，无分割线、投影、水印或底座。每格一个独立完整头部居中，'
              f'发顶和下巴高度统一，四周留白至少12%。从左上到右上、左下到右下依次为：{order}。')
    return dict(ok=True, model=model, group=group, directions=list(directions),
                _head_sheet=(profile, prompt, [(raw, name + ' · 常服三视图')]))


ATLAS_JS = ('const atlasGroups=' + json.dumps(HEAD_SETS) + ';const atlasLabels='
            + json.dumps(FACING, ensure_ascii=False) + ';') + r"""
const RoomAtlas=(()=>{
  // 只清除与四边连通的底色，保留轮廓以内的白色、银发与高光。
  function isolate(rgba,w,h){
    const queue=new Int32Array(w*h),seen=new Uint8Array(w*h);
    let read=0,end=0;
    function visit(i){
      if(seen[i])return;
      seen[i]=1;
      const k=i*4;
      if(rgba[k+3]>32 && Math.min(rgba[k],rgba[k+1],rgba[k+2])<239)return;
      rgba[k+3]=0;queue[end++]=i;
    }
    for(let x=0;x<w;x++){visit(x);visit((h-1)*w+x)}
    for(let y=0;y<h;y++){visit(y*w);visit(y*w+w-1)}
    while(read<end){
      const i=queue[read++],x=i%w;
      if(x)visit(i-1);if(x<w-1)visit(i+1);
      if(i>=w)visit(i-w);if(i<w*(h-1))visit(i+w);
    }
    let l=w,r=-1,t=h,b=-1,count=0;
    for(let i=0;i<w*h;i++)if(rgba[4*i+3]>32){
      const x=i%w,y=Math.floor(i/w);
      l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);count++;
    }
    const width=r-l+1,height=b-t+1;
    if(count<w*h*.04||l<2||t<2||r>w-3||b>h-3||width<height*.55||width>height*1.85||
       count<width*height*.32)throw Error('轮廓不完整或背景不干净');
    return [l,t,width,height];
  }
  async function heads(src,dirs){
    const tiles=await RoomSheet.split(src,dirs);
    const packed=[];
    for(const url of tiles){
      const image=new Image();image.src=url;await image.decode();
      const box=document.createElement('canvas');box.width=box.height=320;
      const ctx=box.getContext('2d');ctx.drawImage(image,0,0);
      const pixels=ctx.getImageData(0,0,320,320);
      const bounds=isolate(pixels.data,320,320);
      ctx.putImageData(pixels,0,0);
      packed.push({box,bounds});
    }
    const heights=packed.map(x=>x.bounds[3]);
    if(Math.max(...heights)>Math.min(...heights)*1.32)throw Error('各方向头部比例不一致');
    return packed.map(({box,bounds})=>{
      const c=document.createElement('canvas');c.width=52;c.height=41;
      const ctx=c.getContext('2d'),scale=Math.min(48/bounds[2],37/bounds[3]);
      ctx.imageSmoothingEnabled=false;
      const w=Math.round(bounds[2]*scale),h=Math.round(bounds[3]*scale);
      ctx.drawImage(box,...bounds,Math.round((52-w)/2),40-h,w,h);
      return c;
    });
  }
  let busy=false;
  async function prepare(model,group,src=null){
    if(busy||!STATE?.room){showToast('请等待当前合图处理完成');return;}
    busy=true;
    const room=STATE.room.id, dirs=atlasGroups[group];
    const wait=document.createElement('div');wait.textContent=src?'正在切分头像…':'正在生成并检查四个方向…';
    openModal('像素头像',wait,[{label:'关闭',onClick:closeModal}]);
    const active=()=>wait.isConnected&&document.getElementById('modalMask').classList.contains('open');
    try{
      if(!src){
        const r=await doAction({type:'pixel_head_sheet',room_id:room,model,group});
        if(!r.ok||r.model!==model||r.group!==group||JSON.stringify(r.directions)!==JSON.stringify(dirs)){
          wait.textContent=r.toast||'生成失败，原头像未变更';return;
        }
        src=r.image;
      }
      const faces=await heads(src,dirs);
      if(!active())return;
      if(STATE.room.id!==room){wait.textContent='房间已切换，未应用';return;}
      const sample=document.createElement('div');
      sample.style.cssText='display:grid;grid-template-columns:repeat(2,1fr);text-align:center';
      faces.forEach((face,i)=>{
        const cell=document.createElement('div'),img=document.createElement('img');
        img.src=face.toDataURL();img.style.cssText='width:130px;max-width:100%;image-rendering:pixelated;background:#263449';
        const label=document.createElement('div');label.textContent=atlasLabels[dirs[i]];
        cell.append(img,label);sample.append(cell);
      });
      const save=document.createElement('a');save.href=src;save.download=model+'-'+group+'.png';
      save.textContent='保存原始合图';save.style.color='var(--accent)';
      if(src.startsWith('data:image/png;'))sample.append(save);
      openModal(model+' · 核对方向和发色',sample,[{label:'放弃',onClick:closeModal},
        {label:'本页应用',accent:true,onClick:()=>{
          if(STATE.room.id!==room||!sample.isConnected){closeModal();return;}
          RoomPixel.install(model,dirs,faces);redraw();
        }}]);
    }catch{wait.textContent='无法识别完整的四格头像，未替换原素材。请使用白底或透明底、等大、无分隔线的四宫格。';}
    finally{busy=false}
  }
  function redraw(){
    closeModal();document.getElementById('sceneStage').dataset.rsSig='';
    renderScene(STATE);document.getElementById('btnPixel').click();
  }
  function controls(body,who){
    const row=document.createElement('div'),group=document.createElement('select');
    row.style.cssText='display:flex;flex-wrap:wrap;gap:6px;margin-top:10px';group.className='btn';
    for(const [id,dirs] of Object.entries(atlasGroups))group.add(new Option(dirs.map(d=>atlasLabels[d]).join(' / '),id));
    row.append(group);
    function button(label,fn){
      const b=document.createElement('button');b.className='btn';b.textContent=label;b.onclick=fn;row.append(b);
    }
    button('生成四格头像',()=>{
      const m=who.value,g=group.value;
      confirmModal('生成像素头像','将仅发送 '+m+' 的常服三视图给当前生图模型，一次生成一张四宫格，可能产生费用。不会自动重试。',()=>prepare(m,g));
    });
    button('导入四格头像',()=>{
      const m=who.value,g=group.value,file=document.createElement('input');
      file.type='file';file.accept='image/png,image/jpeg,image/webp';
      file.onchange=async()=>{
        const f=file.files?.[0];if(!f)return;
        if(!['image/png','image/jpeg','image/webp'].includes(f.type)||f.size>16777216){showToast('仅支持 16 MB 以内的 PNG、JPEG 或 WebP');return;}
        const url=URL.createObjectURL(f);
        try{await prepare(m,g,url)}finally{URL.revokeObjectURL(url)}
      };
      file.click();
    });
    button('恢复本地头像',()=>{RoomPixel.resetHeads(who.value);redraw()});
    body.append(row);
  }
  return {controls,isolate,heads};
})();
"""
