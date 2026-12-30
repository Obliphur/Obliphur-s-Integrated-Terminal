"""衣柜的只读试穿、角色发型设置与本地换装界面。试搭不获得、转移或修改物品。"""
import json

from clothing_design import DESIGN_BRIEFS
from comm.room_actions import run
from comm.room_appearance import appearance, clean_hair
from comm.room_layers import replace_slots


def try_on(actor, outfit, items, hair=None):
    draft = {part: list(layers) for part, layers in outfit.items()}
    for item in items:
        draft.setdefault(item['part'], []).append(item)
        draft = replace_slots(draft, {item['id']})
    return appearance(actor, draft, hair=hair, preview=True)


def fitting(page, body):
    store = page.store
    rid, actor = store.current_room_id(), body.get('actor_id')
    if rid != body.get('room_id') or actor not in store.occupants_in(rid):
        return dict(ok=False, toast='房间或角色已变化')
    if body.get('op') == 'hair':
        hair = clean_hair(body.get('hair_style'), body.get('hair_color'))
        if hair is None:
            return dict(ok=False, toast='发型或发色无效')

        def plan(draft, user, room, intent, management):
            if draft.hair.get(actor, {}) == hair:
                return {}
            if hair:
                draft.hair[actor] = hair
            else:
                draft.hair.pop(actor, None)
            return dict(actor_id=actor)

        result = run(store, 'user', rid, {}, plan)
        if not result['ok']:
            return dict(ok=False, toast=result['message'])
        state = page._build_web_state()
        look = state['world']['actors'][actor]['appearance'] or try_on(actor, page._menu_outfit(actor), [])
        return dict(ok=True, state=state, look=look)
    hair = store.hair.get(actor)
    if 'preset_id' in body:
        for preset in store.wardrobe_outfits(rid, actor):
            if preset['id'] == body['preset_id']:
                return dict(ok=True, look=appearance(actor, preset['outfit'], hair=hair, preview=True))
        return dict(ok=False, toast='配装已变化')
    ids = body.get('ids')
    if not isinstance(ids, list) or len(ids) > 32 or not all(isinstance(k, str) for k in ids):
        return dict(ok=False)
    pool = store.clothing_items_at(rid, 'user', store.position_of('user'))
    catalog = {item['id']: item for item in pool}
    entries, seen = [], set()
    for key in ids:
        if key not in catalog:
            return dict(ok=False, toast='衣物已变化，请重新选择')
        item = catalog[key]
        pair = item.get('pair')
        group = [x for x in pool if x.get('pair') == pair] if pair else [item]
        for piece in group:
            if piece['id'] not in seen:
                entries.append(piece)
                seen.add(piece['id'])
    return dict(ok=True, look=try_on(actor, page._menu_outfit(actor), entries, hair))


CLOSET_JS = r"""
const Closet=(()=>{
  function el(tag,cls='',text=''){
    const node=document.createElement(tag);node.className=cls;node.textContent=text;return node;
  }
  function button(text,fn,accent=false){
    const b=el('button',accent?'btn btn-accent':'btn',text);b.onclick=fn;return b;
  }
  const palette=[[/奶油|米色|象牙/,"#f5e6cc"],[/黑|墨/,"#313044"],[/白|银/,"#eeeef6"],
    [/紫|薰衣草/,"#a897c8"],[/蓝|靛/,"#526ea2"],[/绿|青/,"#527a71"],[/棕|咖|焦糖/,"#a87250"],
    [/橘|橙/,"#e88754"],[/红|酒/,"#ac5260"],[/粉/,"#edb7bc"],[/金|黄/,"#e5be72"],[/灰/,"#83889a"]];
  function shape(item){
    const spec=item.visual_spec,part=item.part;
    const n=({accessory:'眼镜',neckwear:'领结',top_style:'衬衫',outer_style:'外套',
      bottom_style:spec?.design?.cut==='skirt'?'半裙':'裤'})[spec?.slot]||item.name||'';
    if(/眼镜/.test(n))return ["glasses","M12 32H46V57Q29 73 12 57ZM54 32H88V57Q71 73 54 57ZM46 40H54"];
    if(/领带|领结|蝴蝶结/.test(n))return ["tie","M12 26L50 43L88 26V72L50 55L12 72ZM43 40H57V57H43Z"];
    if(/包|提袋/.test(n))return ["bag","M30 40V26Q50 4 70 26V40H64V28Q50 15 36 28V40ZM13 36H87V84H13ZM13 52H87M44 48H56V59H44Z"];
    if(/鞋|靴/.test(n))return ["shoe","M9 32H31L35 53L46 60V72H6ZM91 32H69L65 53L54 60V72H94ZM6 66H46M54 66H94"];
    if(/袜/.test(n))return ["sock","M18 12H42V66L26 85H6V71L18 61ZM58 12H82V61L94 71V85H74L58 66Z"];
    if(/连衣裙|礼服|长袍/.test(n))return ["dress","M32 6L50 14L68 6L85 20L74 35L65 28L63 43L90 92H10L37 43L35 28L26 35L15 20ZM37 43H63"];
    if(/裙/.test(n))return ["bottom","M25 16H75L94 85H6ZM23 25H77M40 25L32 85M60 25L68 85M50 25V85"];
    if(part==="lower_body"||/裤/.test(n))return ["bottom","M22 9H78L83 91H55L50 38L45 91H17ZM22 20H78"];
    if(part==="body"||/衫|外套|大衣/.test(n))return [/开衫|外套|大衣/.test(n)?"coat":"top",
      "M32 11Q50 30 68 11L86 20L97 68L81 74L72 42V89H28V42L19 74L3 68L14 20ZM32 11L38 32L50 21L62 32L68 11M50 21V89"];
    return ["accessory","M50 8L60 38L92 50L60 62L50 92L40 62L8 50L40 38Z"];
  }
  function tile(item){
    const node=new Image(), spec=item.visual_spec, design=spec?.design;
    const ink=spec?.color||design?.color;
    const color=/^#[a-f0-9]{6}$/i.test(ink)?ink:palette.find(([re])=>re.test(item.name))?.[1]||'#98a8be';
    const cut=shape(item)[1];
    const rows=(design?.front||[]).filter(([fill,...pts])=>/^#[a-f0-9]{6}$/i.test(fill)&&pts.every(Number.isFinite));
    const pattern=rows.map(([fill,...pts])=>`<polygon fill="${fill}" points="${pts.join(' ')}"/>`).join('');
    node.alt='';node.src='data:image/svg+xml,'+encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
      <rect width="100" height="100" fill="#e8ebf2"/><clipPath id="cut"><path d="${cut}"/></clipPath>
      <path stroke-linejoin="round" stroke="#414258" stroke-width="2.4" fill="${color}" d="${cut}"/>
      <g clip-path="url(#cut)"><g transform="translate(15 13) scale(3.5 4.5)">${pattern}</g></g></svg>`);
    return node;
  }
  function show(view,look,items){
    view.replaceChildren();
    if(look){
      for(const dir of ['s','e','n']){
        const image=new Image();image.alt=({s:'正面',e:'侧面',n:'背面'})[dir];
        image.src=RoomPixel.frame(dir,'idle',0,look.model,look).url;view.append(image);
      }
    }else for(const item of items)view.append(tile(item));
    if(items.length)view.append(el('div','fit-names',[...new Set(items.map(x=>x.name))].join('、')));
  }
  function open(previousActor,previousPart='body'){
    const data=STATE.wardrobe, room_id=STATE.room.id;
    const actor=el('select','select'), part=el('select','select'), search=el('input','input');
    actor.setAttribute('aria-label','换装角色');part.setAttribute('aria-label','部位');
    search.placeholder='搜索全部衣物';search.type='search';
    for(const a of data.actors)actor.add(new Option(a.name,a.id));
    actor.value=data.actors.some(a=>a.id===previousActor)?previousActor:'user';
    part.add(new Option('全部部位',''));
    for(const p of data.parts)part.add(new Option(p.label,p.id));
    part.value=previousPart;
    const bar=el('div','closet-bar'),grid=el('div','closet-grid'),focus=el('div','closet-focus');
    const draft=new Map();let pending=false,styling=false,previewId=0;
    const hair=button('发型与发色',()=>{if(!pending){styling=!styling;render()}});
    function salon(look){
      const actor_id=actor.value,view=el('div','fit-view hair-preview'),choices=el('div','hair-cuts');
      const colors=el('div','hair-colors'),custom=el('input','hair-pick'),actions=el('div','closet-bar');
      const natural=RoomPixel.naturalCut(look.model);
      let hair_style=look.hair_style||'',hair_color=look.hair_color||'';
      const changed=()=>hair_style!==(look.hair_style||'')||hair_color!==(look.hair_color||'');
      const restore=button('恢复默认',()=>{hair_style=hair_color='';refresh()});
      const save=button('应用',async()=>{
        if(pending||!current()||!changed())return;
        pending=true;
        for(const b of focus.querySelectorAll('button,input'))b.disabled=true;
        hair.disabled=actor.disabled=true;
        const result=await doAction({type:'wardrobe_fit',op:'hair',room_id,actor_id,hair_style,hair_color});
        pending=false;hair.disabled=actor.disabled=false;
        if(!view.isConnected)return;
        if(result.ok){styling=false;render();return;}
        for(const b of focus.querySelectorAll('button,input'))b.disabled=false;
        refresh();
      },true);
      function refresh(){
        show(view,{...look,hair_style,hair_color},[]);
        for(const b of choices.children){
          b.setAttribute('aria-pressed',String(b.value===(hair_style||natural)));
          const f=RoomPixel.frame('e','idle',0,look.model,{...look,hair_style:b.value,hair_color});
          b.querySelector('img').src=f.url;
        }
        for(const b of colors.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.value===hair_color));
        custom.value=hair_color||RoomPixel.naturalColor(look.model);
        restore.disabled=!hair_style&&!hair_color;save.disabled=!changed();
      }
      for(const [key,title] of Object.entries({short:'短碎发',bob:'齐肩发',long:'长卷发',pony:'高马尾',twin:'双马尾'})){
        const b=button(title,()=>{hair_style=key===natural?'':key;refresh()});b.value=key;
        if(key===natural)b.title='原发型';
        const pic=new Image();pic.alt='';b.prepend(pic);choices.append(b);
      }
      for(const [name,value] of [['原发色',''],['墨黑','#303044'],['栗棕','#865045'],['焦糖','#c27b50'],['蜜金','#efbf78'],
        ['银白','#dcdced'],['蔷薇','#c7798b'],['藤紫','#9883ce'],['雾蓝','#5375a1'],['松绿','#467367']]){
        const b=button(value?'':name,()=>{hair_color=value;refresh()});b.value=value;b.title=name;b.setAttribute('aria-label',name);
        if(value)b.style.setProperty('--dye',value);colors.append(b);
      }
      custom.type='color';custom.title='自定义发色';custom.setAttribute('aria-label',custom.title);
      let redraw=0;
      custom.oninput=()=>{
        hair_color=custom.value;
        if(!redraw)redraw=requestAnimationFrame(()=>{redraw=0;if(view.isConnected&&!pending)refresh()});
      };
      const picker=el('label','hair-custom','自定义');picker.prepend(custom);colors.append(picker);
      actions.append(restore,save);focus.append(view,choices,colors,actions);refresh();
    }
    const current=()=>room_id===STATE.room.id&&STATE.wardrobe.near;
    const back=()=>openWardrobeModal(actor.value,part.value);
    const slot=x=>x.pair||x.wear_spec?.slot||x.id;
    async function render(active=''){
      const id=++previewId;
      focus.replaceChildren();grid.replaceChildren();
      const a=STATE.wardrobe.actors.find(x=>x.id===actor.value);
      if(!a||!current()){closeModal();return;}
      hair.textContent=styling?'返回衣物':'发型与发色';
      part.hidden=search.hidden=grid.hidden=styling;
      if(styling){
        let look=STATE.world?.actors?.[a.id]?.appearance;
        if(!look||draft.size){
          const r=await doAction({type:'wardrobe_fit',room_id,actor_id:a.id,ids:[...draft.values()].map(x=>x.id)});
          if(id!==previewId||!focus.isConnected)return;
          if(!r.ok||!r.look){styling=false;return render();}
          look=r.look;
        }
        salon(look);return;
      }
      const worn=Object.values(a.outfit).flat(), on=new Set(worn.map(x=>x.id));
      const items=[...worn,...STATE.wardrobe.items];
      const query=search.value.trim().toLowerCase();
      for(const item of items){
        if(query?!item.name.toLowerCase().includes(query):part.value&&item.part!==part.value)continue;
        const selected=active===item.id;
        const b=button('',()=>render(selected?'':item.id));
        b.setAttribute('aria-pressed',String(selected));
        const status=on.has(item.id)?'已穿':({carried:'随身',dropped:'掉落'})[item.state];
        b.append(tile(item),el('span','',(draft.get(slot(item))?.id===item.id?'＋ ':'')+item.name+(status?' · '+status:'')));
        grid.append(b);
        if(selected)inspect(item,on.has(item.id));
      }
      if(!active&&draft.size){
        focus.append(button('清空试搭 · '+draft.size,()=>{draft.clear();render()}));
      }
    }
    async function inspect(item,worn){
      const actor_id=actor.value, op=el('div','closet-bar'),view=el('div','fit-view');
      focus.append(view,op);
      focus.parentElement.scrollTop=0;
      function add(label,action,accent=false){
        op.append(button(label,async()=>{
          if(pending||!current())return;
          pending=true;
          const transfer=action==='store'||action==='take';
          const result=await doAction({type:'clothing_action',target_id:transfer?'user':actor_id,item_id:item.id,
            action,wardrobe_room_id:room_id,return_to:actor_id==='user'?'wardrobe':'carried'});
          pending=false;
          if(result.ok&&op.isConnected){draft.clear();render(item.id)}
        },accent));
      }
      if(worn){
        add('脱下','remove',true);
        if(item.closure)add(item.closure==='open'?'扣好':'敞开',item.closure==='open'?'close':'open');
      }else{
        if(item.state==='dropped')add('拾起','pickup',true);else add('穿上','wear',true);
        const key=slot(item),included=draft.get(key)?.id===item.id;
        op.append(button(included?'移出试搭':'加入试搭',()=>{
          if(included){draft.delete(key);render();return}
          draft.set(key,item);render(item.id);
        }));
        if(item.state==='wardrobe')add('取出','take');
        if(item.state==='carried')add('放入衣柜','store');
        if(item.state==='wardrobe'&&item.origin==='room_garment')op.append(button('删除',()=>{
          confirmModal('删除衣物',`从衣柜删除「${item.name}」？`,async()=>{
            await doAction({type:'garment',room_id,op:'delete',id:item.id});back();
          });
        }));
      }
      if(draft.size)op.append(button('清空试搭',()=>{draft.clear();render()}));
      const chosen=new Map(draft);if(!worn)chosen.set(slot(item),item);
      const pieces=[...chosen.values()];
      const r=await doAction({type:'wardrobe_fit',room_id,actor_id,ids:pieces.map(x=>x.id)});
      if(view.isConnected&&r.ok)show(view,r.look,worn?[item,...pieces]:pieces);
    }
    actor.onchange=()=>{draft.clear();render()};part.onchange=()=>{search.value='';render()};
    search.oninput=()=>render();
    if(data.actors.length>1)bar.append(actor);bar.append(part,search,hair);
    openModal('衣柜',body=>{body.append(bar,focus,grid);render()},[
      {label:'配装',onClick:()=>openOutfitModal(actor.value)},
      {label:'包裹',onClick:openPackageModal},
      {label:'设计衣物',accent:true,onClick:()=>design(actor.value,part.value,room_id)},
    ]);
  }
  function design(actor_id,part,room_id){
    const choices=__DESIGN_CHOICES__;
    const slots=new Set([({head:'headwear',face:'accessory',lower_body:'bottom_style'})[part]||'top_style']);
    const bar=el('div','closet-bar'),input=el('textarea','input'),view=el('div','fit-view');
    input.rows=3;input.maxLength=600;input.placeholder='描述想要的款式、配色和图案';
    let preview=null,busy=false;
    const back=()=>openWardrobeModal(actor_id,part);
    const request=(op,fields)=>doAction({type:'garment',op,room_id,actor_id,...fields});
    function discard(){
      if(preview)request('discard',{ticket:preview.ticket});
      preview=null;view.replaceChildren();sync();
    }
    function sync(){
      input.disabled=busy;
      retry.hidden=!preview||busy;
      for(const b of bar.children){b.disabled=busy;b.setAttribute('aria-pressed',String(slots.has(b.value)))}
      if(!input.isConnected)return;
      const primary=document.querySelector('#modalFtr .btn-accent');
      primary.disabled=busy||!slots.size||!input.value.trim();
      primary.textContent=busy?(preview?'正在收好…':'设计中…'):preview?'放入衣柜':'生成试穿';
    }
    for(const [key,label] of Object.entries(choices)){
      const b=button(label,()=>{if(slots.has(key))slots.delete(key);else slots.add(key);discard()});
      b.value=key;bar.append(b);
    }
    input.oninput=discard;
    const retry=button('重新设计',discard);
    retry.hidden=true;
    async function submit(){
      if(busy||!slots.size||!input.value.trim())return;
      busy=true;sync();
      const saving=!!preview;
      const r=saving?await request('save',{ticket:preview.ticket}):
        await request('preview',{slots:[...slots],prompt:input.value.trim()});
      busy=false;
      if(!input.isConnected||!document.getElementById('modalMask').classList.contains('open')){
        if(!saving&&r.ticket)request('discard',{ticket:r.ticket});return;
      }
      if(!r.ok){sync();return}
      if(saving){const first=preview.items[0];preview=null;openWardrobeModal(actor_id,first.part);return}
      preview=r;show(view,r.look,r.items);sync();
    }
    openModal('设计衣物',body=>body.append(bar,input,view,retry),[
      {label:'返回',onClick:()=>{if(!busy)discard();back()}},
      {label:'生成试穿',accent:true,onClick:submit},
    ]);
    const modal=document.getElementById('modalMask');
    const closed=new MutationObserver(()=>{
      if(input.isConnected&&modal.classList.contains('open'))return;
      closed.disconnect();
      if(preview&&!busy)request('discard',{ticket:preview.ticket});
    });
    closed.observe(modal,{attributes:true,attributeFilter:['class']});
    closed.observe(input.parentNode,{childList:true});
    sync();input.focus();
  }
  return {open,show};
})();
""".replace("__DESIGN_CHOICES__", json.dumps({k: v[0] for k, v in DESIGN_BRIEFS.items()}, ensure_ascii=False))
