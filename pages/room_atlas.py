"""小屋内置整身图和道具。单张加载失败时保留对应的分件绘制。"""

ATLAS_JS = r"""
const RoomAtlas=(()=>{
  let roomId,epoch=0;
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
      }catch{return false} // 独立降级，不阻断其他图集。
    }
    return (await Promise.all([load('room_art',RoomPixel.loadArt),load('room_bodies',RoomPixel.loadBodies),
      load('room_user',image=>RoomPixel.loadBodies(image,true)),load('room_rest',RoomPixel.loadRest),
      load('room_relax',RoomPixel.loadRelax),load('room_keys',RoomPixel.loadKeys)])).some(Boolean);
  }
  async function enter(room){
    if(room===roomId)return;
    roomId=room;const token=++epoch;
    builtin??=loadBuiltin();
    if(await builtin && token===epoch && room===STATE?.room?.id){
      refresh();document.getElementById('pixelTrialWho')?.dispatchEvent(new Event('change'));
    }
  }
  return {enter};
})();
"""
