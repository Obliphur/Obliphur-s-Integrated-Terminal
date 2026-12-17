"""成就页：隐藏成就未解锁时不向网页发送名称或说明。"""
from .achievements_page import ACHIEVEMENTS, ach_name, ach_text


class AchievementsModel:
    def __init__(self, master, store, on_back=None):
        self.store = store
        self.on_back = on_back
        self.visit = 0

    def show(self):
        self.visit += 1

    def refresh(self):
        self.notify_changed()

    def web_model(self):
        items = []
        for aid, _, _, hidden, note in ACHIEVEMENTS:
            got = self.store.at(aid)
            items.append([ach_name(aid) if got or not hidden else "???",
                          got.strftime("%Y-%m-%d") if got else "",
                          ach_text(aid) if got else "", note if got else ""])
        return dict(view="ach", count=len(self.store.unlocked), items=items, visit=self.visit)

    def web_action(self, body):
        if body.get("id") != "back" or not self.on_back:
            return False
        self.on_back()
        return True


CSS = """
.ach-head{position:sticky;top:0;background:var(--bg);display:flex;align-items:center;gap:14px;padding:8px 0 15px}
.ach-head strong{font-size:21px;margin-right:auto}
.ach-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(345px,100%),1fr));gap:10px}
.ach-list time{float:right;color:var(--text-dim);font-size:.86em}
.ach-list .card{min-height:60px;margin:0;white-space:pre-line;overflow-wrap:anywhere;line-height:1.55}
.ach-list small,.ach-locked{color:var(--text-dim)}
"""
JS = r"""
const root=$('body'),sig=JSON.stringify(m.items);
if(root.achSig!==sig){
  root.achSig=sig;
  const add=(parent,tag,text='')=>{const el=document.createElement(tag);el.textContent=text;parent.append(el);return el};
  root.replaceChildren();
  const head=add(root,'div');head.className='ach-head';add(head,'strong','🏆 成就');
  add(head,'span','已达成 '+m.count+' / '+m.items.length);
  add(head,'button','← 返回设置').onclick=()=>action('back');
  const list=add(root,'div');list.className='ach-list';
  for(const [name,date,desc,note] of m.items){
    const card=add(list,'div');card.className='card'+(date?'':' ach-locked');
    if(date)add(card,'time',date);
    add(card,'strong',(date?'🏆  ':'🔒  ')+name);
    if(desc)add(card,'div',desc);if(note)add(card,'small',note);
  }
}
if(root.visit!==m.visit){root.visit=m.visit;root.scrollTop=0}
"""
