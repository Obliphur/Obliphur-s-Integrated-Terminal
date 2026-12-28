"""人物部件合图：只接受内置角色与指定方向组，不将用户界面传入的文本或路径发给模型。"""
import base64
import json
import secrets
import threading
from pathlib import Path

HEAD_SETS = {
    'axes': ('s', 'w', 'n', 'e'),
    'diagonal': ('sw', 'nw', 'ne', 'se'),
}
NAMES = {'claudia': 'Claudia', 'charlotte': 'Charlotte', 'gemina': 'Gemina'}
FACING = {'s': '正面', 'w': '纯侧面朝画面左', 'n': '背面', 'e': '纯侧面朝画面右',
          'sw': '斜前朝画面左', 'nw': '斜后朝画面左', 'ne': '斜后朝画面右', 'se': '斜前朝画面右'}


# 只缓存人工确认后的固定大小 RGBA，不保存参考图、请求参数或原始回执。
_TILE_BYTES = 52 * 41 * 4
_CACHE_LOCK = threading.Lock()


def _validated_tiles(tiles):
    if not isinstance(tiles, list) or len(tiles) != 4:
        raise ValueError()
    for encoded in tiles:
        if not isinstance(encoded, str) or len(encoded) != 4 * ((_TILE_BYTES + 2) // 3):
            raise ValueError()
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) != _TILE_BYTES:
            raise ValueError()
        alpha = raw[3::4]
        if sum(a > 32 for a in alpha) < 90 or any(alpha[::52]) or any(alpha[51::52]):
            raise ValueError()
    return tiles


def atlas_cache(data_dir, body):
    """按人设原子更新；先核对版本，旧页面的保存、恢复操作均不能覆盖较新的素材。"""
    from continuity import durable_write
    model, op = body.get('model'), body.get('op')
    if not isinstance(model, str) or model not in NAMES or op not in ('load', 'save', 'reset'):
        return dict(ok=False, toast='无效的头像操作')
    path = Path(data_dir) / 'room_visuals' / 'pixel' / (model + '.atlas')
    try:
        with _CACHE_LOCK:
            if path.resolve() != Path(data_dir).resolve() / 'room_visuals' / 'pixel' / (model + '.atlas'):
                raise ValueError()
            groups = {}
            revision = ''
            if path.exists():
                if path.stat().st_size > 100_000:
                    raise ValueError()
                record = json.loads(path.read_bytes())
                if not isinstance(record, dict) or record.get('format') != 1 or record.get('model') != model:
                    raise ValueError()
                revision = record['revision']
                if not isinstance(revision, str) or not revision or not isinstance(record['groups'], dict):
                    raise ValueError()
                for key, tiles in record['groups'].items():
                    if key not in HEAD_SETS:
                        raise ValueError()
                    groups[key] = _validated_tiles(tiles)
            if op == 'load':
                return dict(ok=True, model=model, revision=revision, groups=groups)
            if body.get('revision') != revision:
                return dict(ok=False, toast='素材已更新，请重新加载后再试')
            if op == 'reset':
                groups.clear()
            else:
                group = body.get('group')
                if (not isinstance(group, str) or group not in HEAD_SETS or body.get('confirmed') is not True
                        or body.get('directions') != list(HEAD_SETS[group])):
                    raise ValueError()
                groups[group] = _validated_tiles(body.get('tiles'))
            revision = secrets.token_hex(12)
            record = dict(format=1, model=model, revision=revision, groups=groups)
            durable_write(str(path), json.dumps(record, separators=(',', ':')).encode())
            return dict(ok=True, model=model, revision=revision)
    except (OSError, ValueError, KeyError, RecursionError):
        return dict(ok=False, toast='头像缓存不可用，原素材未变更', warn=True)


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
    if model == 'charlotte':
        prompt += '保留银白偏淡紫发丝和头顶弯曲翘发，浅紫色瞳孔。务必去掉眼镜与发夹，游戏中另加。'
    elif model == 'gemina':
        prompt += ('保留双丸子发型、头顶翘发、蓝紫色发丝；本人右眼洋红、左眼金黄，'
                   '即正面画面左眼洋红、右眼金黄。星星发卡和耳机由游戏另加。')
    if group == 'diagonal':
        prompt += ('四格均为45度斜向，不能有正面、纯侧面、纯背面。上排两格朝画面左，下排两格朝画面右。'
                   '左上和右下是正面偏转、能看到两只眼；右上和左下是背面偏转，只看到后发和侧脸轮廓，不露眼。')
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
      const whiteBackground=pixels.data[3]>240;
      const bounds=isolate(pixels.data,320,320);
      // 仅对白底、彩色头发处理发梢外缘的封闭白缝。透明源图和浅色头发保留原高光。
      const [l,t,w,h]=bounds,d=pixels.data;
      let bright=0;
      for(let y=t;y<t+h;y++)for(let x=l;x<l+w;x++){
        const i=(y*320+x)*4;
        if(d[i+3]>32&&Math.min(d[i],d[i+1],d[i+2])>198&&Math.max(d[i],d[i+1],d[i+2])-Math.min(d[i],d[i+1],d[i+2])<44)bright++;
      }
      if(whiteBackground&&bright<w*h*.12)for(let y=t;y<t+h;y++)for(let x=l;x<l+w;x++){
        if(Math.min(x-l,l+w-1-x)>=w*.17)continue;
        const i=(y*320+x)*4;
        if(Math.min(d[i],d[i+1],d[i+2])>=247)d[i+3]=0;
      }
      ctx.putImageData(pixels,0,0);
      packed.push({box,bounds});
    }
    const heights=packed.map(x=>x.bounds[3]);
    if(Math.max(...heights)>Math.min(...heights)*1.32)throw Error('各方向头部比例不一致');
    return packed.map(({box,bounds})=>{
      const c=document.createElement('canvas');c.width=52;c.height=41;
      // 先做面积采样再收紧轮廓，避免大图直接最近邻缩小时眼睛、发丝只剩断点。
      const ctx=c.getContext('2d'),scale=Math.min(48/bounds[2],39/bounds[3]);
      ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality='medium';
      const w=Math.round(bounds[2]*scale),h=Math.round(bounds[3]*scale);
      const left=Math.round((52-w)/2);
      ctx.drawImage(box,...bounds,left,41-h,w,h);
      const pixels=ctx.getImageData(0,0,52,41),p=pixels.data,source=p.slice();
      for(let y=0;y<41;y++)for(let x=0;x<52;x++){
        const i=(y*52+x)*4;
        p[i+3]=p[i+3]<110?0:255;
        if(!p[i+3])continue;
        const around=[i-4,i+4,i-208,i+208].filter(k=>source[k+3]>=110);
        for(let ch=0;ch<3;ch++){
          const v=source[i+ch];
          const avg=around.reduce((a,k)=>a+source[k+ch],v)/(around.length+1);
          p[i+ch]=Math.round((v+1.3*(v-avg))/12)*12;
        }
      }
      ctx.putImageData(pixels,0,0);
      return c;
    });
  }
  let busy=false,roomId,epoch=0,preview=0;
  const revisions=new Map(),models=['claudia','charlotte','gemina'];
  function encode(tile){
    const data=tile.getContext('2d').getImageData(0,0,52,41).data;
    return btoa(String.fromCharCode(...data));
  }
  function decode(raw){
    const rgba=Uint8ClampedArray.from(atob(raw),ch=>ch.charCodeAt(0));
    const c=document.createElement('canvas');c.width=52;c.height=41;
    c.getContext('2d').putImageData(new ImageData(rgba,52,41),0,0);
    return c;
  }
  function refresh(){
    document.getElementById('sceneStage').dataset.rsSig='';
    renderScene(STATE);
  }
  let builtin;
  async function loadBuiltin(){
    async function load(name,install){
      try{
        const image=new Image();image.src=apiUrl('/assets/'+name+'.png');
        await image.decode();install(image);return true;
      }catch{return false} // 内置图集独立降级，不影响个人素材。
    }
    return (await Promise.all([load('room_art',RoomPixel.loadArt),load('room_bodies',RoomPixel.loadBodies),
      load('room_user',image=>RoomPixel.loadBodies(image,true)),load('room_rest',RoomPixel.loadRest),
      load('room_relax',RoomPixel.loadRelax),load('room_keys',RoomPixel.loadKeys)])).some(Boolean);
  }
  async function enter(room){
    if(room===roomId)return;
    roomId=room;const token=++epoch;
    preview++;revisions.clear();
    for(const m of models)RoomPixel.resetHeads(m);
    builtin??=loadBuiltin();
    const [loaded,...replies]=await Promise.all([builtin,...models.map(model=>
      doAction({type:'pixel_atlas',op:'load',room_id:room,model}))]);
    if(token!==epoch||room!==STATE?.room?.id)return;
    let changed=loaded;
    for(const [i,r] of replies.entries()){
      if(!r.ok||r.model!==models[i]){revisions.set(models[i],null);continue;}
      try{
        const sets=Object.entries(r.groups).map(([key,tiles])=>[atlasGroups[key],tiles.map(decode)]);
        for(const [dirs,tiles] of sets)RoomPixel.install(r.model,dirs,tiles);
        revisions.set(r.model,r.revision);
        changed||=sets.length>0;
      }catch{revisions.set(r.model,null);RoomPixel.resetHeads(r.model);showToast('头像缓存异常，已使用内置像素帧',true)}
    }
    if(changed){refresh();document.getElementById('pixelTrialWho')?.dispatchEvent(new Event('change'));}
  }
  async function persist(model,params,active,apply){
    if(busy||!active())return;
    if(!revisions.has(model)){showToast('本地素材尚未就绪，请稍后再试',true);return;}
    busy=true;
    const token=epoch;
    try{
      const r=await doAction({type:'pixel_atlas',room_id:roomId,model,revision:revisions.get(model),...params});
      if(token!==epoch||!r.ok||r.model!==model)return;
      revisions.set(model,r.revision);
      apply();
      if(active())redraw();else refresh();
    }finally{busy=false}
  }
  async function prepare(model,group,src=null){
    if(busy||!STATE?.room||!revisions.has(model)){showToast('请等待当前素材处理完成');return;}
    busy=true;
    const room=STATE.room.id, dirs=atlasGroups[group], ticket=++preview;
    const live=node=>ticket===preview&&room===STATE?.room?.id&&node.isConnected&&
      document.getElementById('modalMask').classList.contains('open');
    const wait=document.createElement('div');wait.textContent=src?'正在切分头像…':'正在生成并检查四个方向…';
    openModal('像素头像',wait,[{label:'关闭',onClick:closeModal}]);
    const active=()=>live(wait);
    try{
      if(!src){
        const r=await doAction({type:'pixel_head_sheet',room_id:room,model,group});
        if(!active())return;
        if(!r.ok||r.model!==model||r.group!==group||JSON.stringify(r.directions)!==JSON.stringify(dirs)){
          wait.textContent=r.toast||'生成失败，原头像未变更';return;
        }
        src=r.image;
      }
      const faces=await heads(src,dirs);
      if(!active())return;
      const sample=document.createElement('div');
      sample.style.cssText='display:grid;grid-template-columns:repeat(2,1fr);text-align:center';
      const cells=[];
      function update(){
        cells.forEach((img,i)=>{img.src=RoomPixel.frame(dirs[i],'idle',0,model,{},faces[i]).url});
      }
      faces.forEach((face,i)=>{
        const cell=document.createElement('div'),img=document.createElement('img');
        img.style.cssText='width:112px;max-width:100%;image-rendering:pixelated;background:#263449';
        const label=document.createElement('div');label.textContent=atlasLabels[dirs[i]];
        const select=document.createElement('select');select.className='btn';
        select.add(new Option('交换方向',''));
        dirs.forEach((d,j)=>{if(i!==j)select.add(new Option(atlasLabels[d],String(j)))});
        select.onchange=()=>{
          if(busy||!live(sample)||select.value==='')return;
          const j=Number(select.value);select.value='';
          [faces[i],faces[j]]=[faces[j],faces[i]];update();
        };
        cells.push(img);cell.append(img,label,select);sample.append(cell);
      });
      update();
      const save=document.createElement('a');save.href=src;save.download=model+'-'+group+'.png';
      save.textContent='保存原始合图';save.style.color='var(--accent)';
      if(src.startsWith('data:image/png;'))sample.append(save);
      openModal(model+' · 核对身份、方向和发色',sample,[{label:'放弃',onClick:closeModal},
        {label:'仅本页',onClick:()=>{
          if(busy||!live(sample))return;
          RoomPixel.install(model,dirs,faces);redraw();
        }},
        {label:'确认并保存',accent:true,disabled:revisions.get(model)===null,onClick:()=>{
          if(!live(sample)||busy)return;
          persist(model,{op:'save',group,directions:dirs,tiles:faces.map(encode),confirmed:true},
            ()=>live(sample),()=>RoomPixel.install(model,dirs,faces));
        }}]);
    }catch{wait.textContent='无法识别完整的四格头像，未替换原素材。请使用白底或透明底、等大、无分隔线的四宫格。';}
    finally{busy=false}
  }
  function redraw(){
    closeModal();refresh();document.getElementById('btnPixel').click();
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
      const m=who.value,g=group.value,t=epoch;
      confirmModal('生成像素头像','将仅发送 '+m+' 的常服三视图给当前生图模型，一次生成一张四宫格，可能产生费用。不会自动重试。',()=>{if(t===epoch)prepare(m,g)});
    });
    button('导入四格头像',()=>{
      const m=who.value,g=group.value,t=epoch,file=document.createElement('input');
      file.type='file';file.accept='image/png,image/jpeg,image/webp';
      file.onchange=async()=>{
        const f=file.files?.[0];if(!f||t!==epoch||!row.isConnected)return;
        if(!['image/png','image/jpeg','image/webp'].includes(f.type)||f.size>16777216){showToast('仅支持 16 MB 以内的 PNG、JPEG 或 WebP');return;}
        const url=URL.createObjectURL(f);
        try{await prepare(m,g,url)}finally{URL.revokeObjectURL(url)}
      };
      file.click();
    });
    button('恢复内置头像',()=>{
      const m=who.value,t=epoch;
      if(revisions.get(m)===null){RoomPixel.resetHeads(m);redraw();return;}
      confirmModal('恢复内置头像','清除 '+m+' 的已保存头像并恢复内置八方向帧？',()=>{
        const content=document.getElementById('modalBody')?.firstChild;
        persist(m,{op:'reset'},()=>t===epoch&&content===document.getElementById('modalBody')?.firstChild,
          ()=>RoomPixel.resetHeads(m));
      });
    });
    body.append(row);
  }
  return {controls,isolate,heads,enter};
})();
"""
