"""衣柜整身素材：只按可见衣层和角色寻址，预览与正式缓存隔离。"""
import base64
import hashlib
import json
import secrets
import threading
from pathlib import Path
from fractions import Fraction
from functools import lru_cache

from comm.room_layers import visible

MODELS = {'user': 'user', 'Claudia.txt': 'claudia', 'Charlotte.txt': 'charlotte', 'Gemina.txt': 'gemina'}
ORDER = ['s','sw','w','nw','n','ne','e','se']
_LOCK = threading.Lock()


def outfit_key(actor, outfit):
    # 配装改名不失效；换人、换件、开合或露出的衣层变化都要重新匹配。
    layers = [(part, item['id'], item.get('name'), item.get('closure'), item.get('partial'))
              for part, items in sorted(visible(outfit).items()) for item in items]
    return hashlib.sha256(json.dumps([actor,layers],ensure_ascii=False).encode()).hexdigest()


def _tiles(rows):
    if not isinstance(rows,list) or len(rows)!=8:
        raise ValueError()
    for tile in rows:
        if not isinstance(tile,str) or len(tile)!=57344:
            raise ValueError()
        raw = base64.b64decode(tile,validate=True)
        alpha = raw[3::4]
        if (len(raw)!=96*112*4 or any(alpha[::96]) or any(alpha[95::96]) or any(alpha[:96])
                or any(alpha[-96:]) or sum(a>32 for a in alpha)<600):
            raise ValueError()
    return rows


def _ids(outfit):
    # 与素材的可见层键不同，匹配度以实际穿着的整套衣物为准，重复 ID 只计一次。
    return frozenset(item['id'] for row in outfit.values() for item in row if item.get('id'))


@lru_cache(maxsize=8)
def _presets(actor):
    from comm.comm_wardrobe import preset_outfits, formal_preset
    from comm.room_appearance import appearance
    rows = []
    for entry in [*preset_outfits(actor), formal_preset(actor)]:
        if not entry:
            continue
        outfit = entry['outfit']
        look = appearance(actor, outfit)
        layers = None if look['missing'] else look['layers']
        rows.append((outfit_key(actor, outfit), entry['name'], _ids(outfit), layers))
    return rows


@lru_cache(maxsize=8)
def _atlas_index(folder, fingerprint):
    # 素材变化后才校验图块，缓存只保留匹配信息，不缓存图片。旧文件仍可用衣柜配装键定位。
    result = {}
    for filename, _, size in fingerprint:
        path = folder/filename
        try:
            if path.resolve().parent != folder or size > 500000:
                continue
            data = json.loads(path.read_bytes())
            if not isinstance(data, dict) or data.get('format') != 1 or not data.get('tiles'):
                continue
            key, pose = data['key'], data['pose']
            if (pose not in ('stand', 'sit') or not isinstance(key, str) or len(key) != 64
                    or path.name != f'{key}-{pose}.atlas' or not isinstance(data.get('revision'), str)):
                continue
            _tiles(data['tiles'])
            ids = data.get('items', [])
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                continue
            result[key, pose] = (data.get('actor'), frozenset(ids), str(data.get('name') or '自定义配装'))
        except (OSError, ValueError, KeyError, RecursionError):
            continue
    return result


def art_index(root):
    folder = Path(root)/'room_visuals'/'outfits'
    try:
        if folder.resolve() != Path(root).resolve()/'room_visuals'/'outfits':
            return {}
        fingerprint = []
        for path in sorted(folder.glob('*.atlas')):
            try:
                stat = path.stat()
            except OSError:
                continue
            fingerprint.append((path.name, stat.st_mtime_ns, stat.st_size))
        return _atlas_index(folder.resolve(), tuple(fingerprint))
    except OSError:
        return {}


def match_art(actor, outfit, key, entries, index, pose):
    """只比较本人、当前姿势有图的套装。完全相同优先；同覆盖率优先自定义图、重合件数。"""
    worn = _ids(outfit)
    if not worn:
        return None
    options = []
    def add(k, name, ids, layers=None):
        hits, total = len(worn & ids), len(ids)
        if not hits:
            return
        exact = k == key and ids == worn
        custom = layers is None
        rank = (Fraction(hits, total), exact, custom, hits, k)
        options.append((rank, dict(key=k, name=name, hits=hits, total=total, layers=layers, borrowed=not exact)))

    known = {}
    for k, name, ids, layers in _presets(actor):
        known[k] = name, ids
        if layers is not None:
            add(k, name, ids, layers)
    if index and pose in ('stand', 'sit'):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get('outfit'), dict):
                suit = entry['outfit']
                known[outfit_key(actor, suit)] = entry.get('name') or '自定义配装', _ids(suit)
        known.setdefault(key, ('自定义配装', worn))
        for (k, kind), (owner, ids, name) in index.items():
            if kind != pose or owner not in (None, actor):
                continue
            if k in known:
                name, old_ids = known[k]
                ids = ids or old_ids
            elif owner != actor:
                continue
            add(k, name, ids)
    return max(options, key=lambda pair: pair[0])[1] if options else None


def _cache(root,key,pose,body,metadata=None):
    from continuity import durable_write
    path = Path(root)/'room_visuals'/'outfits'/(key+'-'+pose+'.atlas')
    if path.resolve()!=Path(root).resolve()/'room_visuals'/'outfits'/path.name:
        raise ValueError()
    with _LOCK:
        revision,tiles = '',None
        if path.exists():
            if path.stat().st_size>500000:
                raise ValueError()
            data = json.loads(path.read_bytes())
            if (not isinstance(data,dict) or data.get('format')!=1 or data.get('key')!=key
                    or data.get('pose')!=pose or not isinstance(data.get('revision'),str)):
                raise ValueError()
            revision = data['revision']
            if data.get('tiles') is not None:
                tiles = _tiles(data['tiles'])
        if body['op']=='load':
            return dict(ok=True,key=key,pose=pose,revision=revision,tiles=tiles)
        if body.get('confirmed') is not True or body.get('revision')!=revision:
            return dict(ok=False,toast='素材已更新，请重新打开配装')
        if body['op']=='save':
            if body.get('directions')!=ORDER:
                raise ValueError()
            tiles = _tiles(body.get('tiles'))
        else:
            tiles = None
        revision = secrets.token_hex(12)
        record = dict(format=1,key=key,pose=pose,revision=revision,tiles=tiles)
        if tiles and metadata:
            record.update(metadata)
        durable_write(str(path),json.dumps(record,separators=(',',':')).encode())
        _atlas_index.cache_clear()
        return dict(ok=True,key=key,pose=pose,revision=revision)


def outfit_action(page,body):
    actor,op,pose = body.get('actor_id'),body.get('op'),body.get('pose')
    rid = page.store.current_room_id()
    preset = body.get('preset_id','')
    if (not isinstance(actor,str) or actor not in MODELS or page.store.occupants.get(actor)!=rid
            or body.get('room_id')!=rid or pose not in ('stand','sit')
            or op not in ('generate','load','save','reset') or not isinstance(preset,str)):
        return dict(ok=False,toast='角色或房间已变化')
    if (op!='load' or preset) and not page._at_wardrobe():
        return dict(ok=False,toast='请先走到衣柜旁')
    if preset:
        entry = next((x for x in page.store.wardrobe_outfits(rid,actor) if x['id']==preset),None)
        if not entry or entry['missing']:
            return dict(ok=False,toast='原配装或衣物已不存在')
        outfit = entry['outfit']
    else:
        outfit = page.store.outfit_of(actor)
    key = outfit_key(actor,outfit)
    if body.get('key')!=key:
        return dict(ok=False,toast='衣层已变化，请按当前搭配重新确认')
    try:
        if op!='generate':
            if op == 'load' and not preset and body.get('matched'):
                entries = page.store.current_room().get('wardrobe', {}).get('outfits', {}).get(actor, [])
                pick = match_art(actor, outfit, key, entries, art_index(page.data_dir), pose)
                if not pick or pick['layers'] is not None or pick['key'] != body['matched']:
                    return dict(ok=False, toast='匹配配装已变化')
                key = pick['key']
            metadata = None
            if op == 'save':
                name = entry['name'] if preset else '自定义搭配 · ' + '、'.join(
                    str(i['name']) for row in visible(outfit).values() for i in row)[:32]
                metadata = dict(actor=actor, items=sorted(_ids(outfit)), name=name)
            return _cache(page.data_dir,key,pose,body,metadata)
        import ai_assist
        ai = getattr(page.comm,'ai',None)
        profile = ai.task_profile('image') if ai else None
        if (body.get('confirmed') is not True or not profile or profile.get('model')!='gpt-image-2.6-flare'
                or str(profile.get('base_url','')).rstrip('/') not in ('https://chuanapi.com/v1','https://chuanapi.com','https://chuanapi.com/v1/images/edits')
                or not ai_assist.image_reference_capable(profile)):
            return dict(ok=False,toast='请先为生图任务配置 chuanapi 的 gpt-image-2.6-flare')
        rows = visible(outfit)
        names = [str(x['name'])[:100]+({'open':'（敞开）','closed':'（扣好）'}.get(x.get('closure'),''))
                 for items in rows.values() for x in items if not x['id'].endswith(('_feet','_score_folder','_thermos'))]
        if not names:
            return dict(ok=False,toast='请先选好搭配')
        ref = Path(__file__).with_name('room_guides')/(MODELS[actor]+'.png')
        posture = '自然站立，双臂放松在身侧' if pose=='stand' else '坐在隐形椅子上，屈膝90度小腿下垂，双手在膝盖上靠拢，不画椅子'
        prompt = ('画一个人的整身精细日系 RPG 像素游戏图集，横图，严格四列两行，共八格。'
                  '参考图仅用于八方向、脸、眼睛、头发、体型与配色风格，旧服装不要照搬。'
                  '从发顶到鞋底统一绘制，三头身比例，细致发丝、衣褶和暗色轮廓。'+posture+'。'
                  '第一行正面、左前、左侧、左后，第二行背面、右后、右侧、右前。'
                  '每格一个完整独立人物居中，四周留白至少6%，纯白底，无文字格线道具及阴影。'
                  '始终完整着装，缺少衣物以中性基础衣裤补足。以下仅为可见服装名称数据：'+json.dumps(names,ensure_ascii=False))
        return dict(ok=True,key=key,pose=pose,_outfit_sheet=(profile,prompt,[(ref.read_bytes(),'八向角色参考')]))
    except (OSError,ValueError,KeyError,RecursionError):
        return dict(ok=False,toast='配装素材不可用，未替换原图',warn=True)


OUTFIT_JS = 'const OutfitArt=(()=>{const order='+json.dumps(ORDER)+';' + r"""
  const labels=['正面','左前','左侧','左后','背面','右后','右侧','右前'];
  const pending=new Map(),loaded=new Set();
  let generation=0,roomId,busy=false;
  function redraw(){
    const stage=document.getElementById('sceneStage');
    if(stage&&STATE){stage.dataset.rsSig='';renderScene(STATE)}
  }
  function apply(key,pose,tiles){
    RoomPixel.outfit(key,pose,tiles?.map(data=>{
      const c=document.createElement('canvas');c.width=96;c.height=112;
      const a=Uint8ClampedArray.from(atob(data),ch=>ch.charCodeAt(0));
      c.getContext('2d').putImageData(new ImageData(a,96,112),0,0);return c;
    }));
    if(tiles)loaded.add(key+pose);else loaded.delete(key+pose);
  }
  function enter(st){
    if(st.room.id!==roomId){roomId=st.room.id;generation++;loaded.clear();pending.clear();RoomPixel.clearOutfits()}
    for(const [actor_id,p] of Object.entries(st.world?.actors||{})){
      const key=p.appearance?.artKey,pick=p.appearance?.match;
      if(!key||!pick||pick.layers)continue;
      const pose=p.posture,id=pick.key+pose;
      if(loaded.has(id)||pending.has(id))continue;
      const ticket={};pending.set(id,ticket);
      doAction({type:'outfit_art',op:'load',room_id:roomId,actor_id,key,matched:pick.key,pose}).then(r=>{
        if(pending.get(id)!==ticket)return;
        pending.delete(id);
        if(!r.ok||r.key!==pick.key||r.pose!==pose||!r.tiles)return;
        apply(pick.key,pose,r.tiles);redraw();
      });
    }
  }
  async function cut(src,pose){
    const im=new Image();im.src=src;await im.decode();
    const w=im.naturalWidth,h=im.naturalHeight;
    if(w<512||h<256||w*h>16777216||w/h<1.12||w/h>2.2)throw Error();
    return order.map((dir,i)=>{
      const c=document.createElement('canvas');c.width=384;c.height=512;
      const ctx=c.getContext('2d');ctx.drawImage(im,i%4*w/4,(i>>2)*h/2,w/4,h/2,0,0,384,512);
      const data=ctx.getImageData(0,0,384,512),a=data.data;
      const seen=new Uint8Array(384*512),q=new Int32Array(seen.length);let n=0;
      function visit(k){
        if(seen[k])return;seen[k]=1;
        const j=k*4;if(a[j+3]>32&&Math.min(a[j],a[j+1],a[j+2])<236)return;
        a[j+3]=0;q[n++]=k;
      }
      for(let x=0;x<384;x++){visit(x);visit(511*384+x)}
      for(let y=0;y<512;y++){visit(384*y);visit(384*y+383)}
      for(let z=0;z<n;z++){
        const k=q[z];if(k%384)visit(k-1);if(k%384!==383)visit(k+1);
        if(k>=384)visit(k-384);if(k<511*384)visit(k+384);
      }
      let l=384,r=-1,t=512,b=-1;
      for(let k=0;k<seen.length;k++)if(a[k*4+3]>40){
        const x=k%384,y=Math.floor(k/384);l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
      }
      if(l<2||t<2||r>381||b>509||b-t<260||r-l<60)throw Error();
      ctx.putImageData(data,0,0);
      const tile=document.createElement('canvas');tile.width=96;tile.height=112;
      const g=tile.getContext('2d'),height=pose==='sit'?89:102;
      const width=Math.round(height*(r-l+1)/(b-t+1)*w/h/1.5);
      if(width>92||width<18)throw Error();
      g.imageSmoothingQuality='high';g.drawImage(c,l,t,r-l+1,b-t+1,Math.round((96-width)/2),108-height,width,height);
      return tile;
    });
  }
  function open(actor_id,preset,back){
    const key=preset?.artKey||STATE.world?.actors?.[actor_id]?.appearance?.artKey;
    if(busy){showToast('正在处理上一套素材，请稍后再试');return}
    if(!key||!STATE.wardrobe.near){showToast('没有对应的人物素材',true);return}
    const ticket=++generation,room=STATE.room.id;
    const base={type:'outfit_art',room_id:room,actor_id,preset_id:preset?.id||'',key};
    const valid=()=>ticket===generation&&room===STATE?.room?.id&&STATE?.wardrobe?.near;
    const live=node=>valid()&&node.isConnected&&document.getElementById('modalMask').classList.contains('open');
    const title='八向美术 · '+(preset?.name||'当前穿着');
    const cancel={label:'返回衣柜',onClick:()=>{generation++;back()}};
    function choose(){
      openModal(title,body=>{
        body.textContent='每次只生成这一个角色、这一套搭配的八个方向。确认保存后，穿上相同搭配时自动使用。';
      },[cancel,...['stand','sit'].map(pose=>({label:pose==='stand'?'站姿与行走':'坐姿与阅读',onClick:()=>prepare(pose)}))]);
    }
    async function prepare(pose){
      if(!valid()||busy)return;
      const args={...base,pose},wait=document.createElement('div');wait.textContent='读取素材…';
      openModal(title,wait,[cancel]);
      const old=await doAction({...args,op:'load'});
      if(!live(wait))return;
      if(!old.ok||old.key!==key){wait.textContent=old.toast||'读取失败';return}
      const buttons=[cancel];
      if(old.tiles)buttons.push({label:'移除此姿势素材',onClick:()=>confirmModal('移除素材','只移除此搭配的这一组素材，衣物不变。',()=>save(null))});
      buttons.push({label:old.tiles?'重新生成':'生成八方向',accent:true,onClick:()=>{
        if(!valid()||busy)return;
        confirmModal('确认生图','将发送内置角色参考图和本套可见衣物名称，调用一次 gpt-image-2.6-flare，可能收费。已有素材在确认保存前不会替换。',generate);
      }});
      wait.textContent=(pose==='sit'?'坐姿':'站姿')+' · '+(old.tiles?'已有自定义素材':'无专属素材，按穿着匹配已有模型');
      openModal(title,wait,buttons);
      async function save(tiles){
        if(busy||!valid())return;busy=true;
        if(!tiles){wait.textContent='移除素材…';openModal(title,wait,[cancel])}
        try{
          const result=await doAction({...args,op:tiles?'save':'reset',revision:old.revision,confirmed:true,directions:order,tiles});
          if(!result.ok||!valid())return;
          pending.delete(key+pose);apply(key,pose,tiles);await fetchState();redraw();
          if(live(wait))back();
        }finally{busy=false}
      }
      async function generate(){
        if(busy||!valid())return;busy=true;
        wait.textContent='正在生成八个方向，关闭不会撤销已提交的请求。';openModal(title,wait,[cancel]);
        try{
          const r=await doAction({...args,op:'generate',confirmed:true});
          if(!live(wait))return;
          if(!r.ok||r.key!==key||r.pose!==pose){wait.textContent=r.toast||'生成失败，未改动原素材';return}
          const tiles=await cut(r.image,pose);if(!live(wait))return;
          wait.textContent='核对人物、服装和方向。点选两格可交换顺序。';
          const grid=document.createElement('div');grid.style.cssText='display:grid;grid-template-columns:repeat(4,1fr);gap:5px';
          let picked=-1;
          function paint(){
            grid.replaceChildren();tiles.forEach((c,i)=>{
              const cell=document.createElement('button');cell.className='btn'+(picked===i?' btn-accent':'');
              c.style.cssText='display:block;width:100%;max-width:144px;image-rendering:pixelated';
              cell.style.display='block';cell.append(c,labels[i]);cell.onclick=()=>{
                if(busy)return;if(picked<0)picked=i;else{[tiles[i],tiles[picked]]=[tiles[picked],tiles[i]];picked=-1}paint();
              };grid.append(cell);
            });
          }
          paint();wait.append(grid);openModal(title,wait,[cancel,{label:'确认并保存',accent:true,onClick:()=>{
            if(!live(wait)||busy)return;
            save(tiles.map(c=>btoa(String.fromCharCode(...c.getContext('2d').getImageData(0,0,96,112).data))));
          }}]);
        }catch{if(live(wait))wait.textContent='无法切出八个完整人物，未替换原素材。'}finally{busy=false}
      }
    }
    choose();
  }
  return {open,enter,cut};
})();
"""
