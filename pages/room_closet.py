"""衣柜平铺预览。试搭与分格图仅在本次页面内保留，不写入物品或穿着状态。"""

CLOSET_JS = r"""
const ClosetPreview=(()=>{
  const images=new Map();
  const key=item=>JSON.stringify([item.id,item.name]);
  const unique=items=>[...new Map(items.map(x=>[x.pair||x.id,x])).values()];
  const palette=[[/奶油|米色|象牙/,"#f5e6cc"],[/黑|墨/,"#313044"],[/白|银/,"#eeeef6"],
    [/紫|薰衣草/,"#a897c8"],[/蓝|靛/,"#526ea2"],[/绿|青/,"#527a71"],[/棕|咖|焦糖/,"#a87250"],
    [/橘|橙/,"#e88754"],[/红|酒/,"#ac5260"],[/粉/,"#edb7bc"],[/金|黄/,"#e5be72"],[/灰/,"#83889a"]];
  function shape(item){
    const n=item.name||"",part=item.part;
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
    const node=document.createElement("img");
    const cached=images.get(key(item));
    const color=palette.find(([re])=>re.test(item.name))?.[1]||"#98a8be";
    node.alt=item.name||item.id;
    node.title=node.alt+(cached?" · 生成预览":" · 款式示意");
    node.style.cssText="width:72px;height:72px;object-fit:contain;border-radius:10px;background:#e5e8ef";
    node.src=cached||"data:image/svg+xml,"+encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path stroke-linejoin="round" stroke="#414258" stroke-width="2.4" fill="'+color+'" d="'+shape(item)[1]+'"/></svg>');
    return node;
  }
  function board(items){
    const panel=document.createElement("div");
    panel.style.cssText="display:flex;gap:8px;flex-wrap:wrap;padding:8px 0";
    for(const item of unique(items)){
      const card=document.createElement("div"),title=document.createElement("div");
      card.style.cssText="width:92px;text-align:center;overflow-wrap:anywhere";
      title.textContent=item.name||item.id;
      card.append(tile(item),title);panel.append(card);
    }
    return panel;
  }
  // 白底四宫格。空白格、越过分界的物品与非方图整批拒收。
  function validate(data,w,h,count){
    if(w<256||h<256||Math.abs(w-h)>Math.min(w,h)*.03)return false;
    const ink=[0,0,0,0];
    for(let y=0;y<h;y+=2)for(let x=0;x<w;x+=2){
      const i=4*(y*w+x);
      if(data[i+3]<60||Math.min(data[i],data[i+1],data[i+2])>231)continue;
      if(Math.abs(x/w-.5)<.008||Math.abs(y/h-.5)<.008)return false;
      ink[Number(x>=w/2)+2*Number(y>=h/2)]++;
    }
    return ink.every((n,i)=>i<count?n>w*h*.0006:n<w*h*.0002);
  }
  async function split(url,items){
    const image=new Image();image.src=url;await image.decode();
    const w=image.naturalWidth,h=image.naturalHeight;
    if(w*h>16777216)throw Error();
    const sheet=document.createElement("canvas");sheet.width=w;sheet.height=h;
    const ctx=sheet.getContext("2d");ctx.drawImage(image,0,0);
    if(!validate(ctx.getImageData(0,0,w,h).data,w,h,items.length))throw Error();
    const part=document.createElement("canvas");part.width=part.height=320;
    return items.map((item,i)=>{
      const g=part.getContext("2d");g.clearRect(0,0,320,320);
      g.drawImage(sheet,(i%2)*w/2,Math.floor(i/2)*h/2,w/2,h/2,0,0,320,320);
      return part.toDataURL();
    });
  }
  function preview(items,label,back){
    const list=unique(items);
    if(!list.length){showToast("暂无可预览的衣物");return;}
    openModal(label,body=>{
      const gallery=board(list);
      const size=list.length===1?240:list.length<=4?144:96;
      for(const card of gallery.children){
        card.style.width=size+"px";
        const img=card.querySelector("img");
        img.style.width=img.style.height=size+"px";
      }
      gallery.style.justifyContent="center";
      const daily=list.filter(x=>/^(claudia|charlotte|gemina)_daily_/.test(x.id));
      const models=new Set(daily.map(x=>x.id.split("_daily_")[0]));
      const model=[...models][0];
      if(daily.length>1&&models.size===1){
        const layers=daily.map(x=>x.id.slice(model.length+7));
        if(list.some(x=>x.closure==="closed"&&x.id.endsWith("_cardigan")))layers.push("closed");
        const row=document.createElement("div");
        row.style.cssText="display:flex;justify-content:center;background:#23314a;border-radius:12px";
        for(const d of ["sw","se","nw","ne"]){
          const img=new Image();img.alt="搭配示意";
          img.style.cssText="width:25%;max-width:144px;image-rendering:pixelated";
          img.src=RoomPixel.frame(d,"idle",0,model,{layers}).url;
          row.append(img);
        }
        const heading=document.createElement("div");
        heading.textContent="常服部件 · 四向试搭";
        body.append(heading,row);
      }
      const note=document.createElement("div");
      note.textContent=list.some(x=>!images.has(key(x)))?"款式示意 · 勾选衣物可生成细节图":"已生成的衣物预览";
      body.append(note,gallery);
      const picked=new Set();
      const gen=document.createElement("button");gen.className="btn";
      const refresh=()=>{
        gen.textContent="生成选中衣物 · "+picked.size+"/4 · 一张图";
        gen.disabled=!picked.size;
      };
      [...gallery.children].forEach((card,i)=>{
        const check=document.createElement("input");check.type="checkbox";check.ariaLabel="选择"+list[i].name;
        check.onchange=()=>{
          if(check.checked&&picked.size>=4){check.checked=false;showToast("每批最多四件");return;}
          if(check.checked)picked.add(list[i]);else picked.delete(list[i]);
          refresh();
        };
        card.prepend(check);card.querySelector("img").onclick=()=>check.click();
      });
      refresh();body.append(gen);
      gen.onclick=()=>{
        const selected=[...picked],room=STATE.room.id;
        confirmModal("生成衣物预览","将通过当前生图模型生成一张四宫格，可能产生费用。仅在本次页面保留。",async()=>{
          const waiting=document.createElement("div");waiting.textContent="正在生成并检查分格…";
          openModal("衣物预览",waiting,[{label:"关闭",onClick:closeModal}]);
          const r=await doAction({type:"wardrobe_sheet",room_id:room,ids:selected.map(x=>x.id)});
          try{
            if(!r.ok)throw Error();
            const tiles=await split(r.image,selected);
            if(STATE.room.id!==room||!STATE.wardrobe.near){waiting.textContent="已离开衣柜，未替换原预览。";return;}
            const sample=board(selected);
            [...sample.children].forEach((c,i)=>c.querySelector("img").src=tiles[i]);
            if(!waiting.isConnected||!document.getElementById("modalMask").classList.contains("open"))return;
            openModal("核对衣物与名称",sample,[{label:"放弃",onClick:()=>preview(list,label,back)},
              {label:"使用预览",accent:true,onClick:()=>{
                selected.forEach((x,i)=>images.set(key(x),tiles[i]));
                while(images.size>80)images.delete(images.keys().next().value);
                preview(list,label,back);
              }}]);
          }catch{
            waiting.textContent=r.ok?"分格不完整，未替换原预览。":"生成失败，未替换原预览。";
          }
        });
      };
    },[{label:"返回",onClick:back}]);
  }
  return {tile,board,preview,validate,split};
})();
"""
