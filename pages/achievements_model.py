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
.ach-head{position:sticky;top:0;z-index:2;background:var(--bg);display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:6px 0 16px;margin-bottom:18px;border-bottom:1px solid var(--border)}
.ach-head strong{font-size:22px;font-weight:750;letter-spacing:-.015em;margin-right:auto}
.ach-count{font-size:13px;font-variant-numeric:tabular-nums;padding:4px 12px;border-radius:999px;border:1px solid var(--border);background:var(--bg-card);color:var(--text-dim)}
.ach-head button{border-radius:999px;padding:6px 14px;font-size:13px}
.ach-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:12px;padding-bottom:8px}
.ach-list .card{min-height:84px;margin:0;padding:16px 18px;border-radius:12px;display:flex;flex-direction:column;gap:7px;white-space:pre-line;overflow-wrap:anywhere;line-height:1.6;border-color:color-mix(in srgb,var(--accent) 28%,var(--border));transition:border-color .15s ease,background .15s ease}
.ach-list .card:not(.ach-locked):hover{border-color:color-mix(in srgb,var(--accent) 52%,var(--border))}
.ach-card-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px}
.ach-card-head strong{font-size:15px;font-weight:680;color:var(--text)}
.ach-list time{flex:none;color:var(--text-dim);font-size:12px;font-variant-numeric:tabular-nums;padding:2px 8px;border-radius:999px;border:1px solid var(--border);background:var(--bg)}
.ach-desc{font-size:13.5px;color:var(--text);line-height:1.6}
.ach-list small{display:block;font-size:12.5px;color:var(--text-dim);margin-top:2px;padding-top:6px;border-top:1px dashed color-mix(in srgb,var(--border) 80%,transparent)}
.ach-list .ach-locked{color:var(--text-dim);background:var(--bg);border-style:dashed;border-color:var(--border);box-shadow:none}
.ach-list .ach-locked .ach-card-head strong{color:var(--text-dim);font-weight:500}
"""
JS = r"""
const root=$('body'),sig=JSON.stringify(m.items);
if(root.achSig!==sig){
  root.achSig=sig;
  const add=(parent,tag,text='')=>{const el=document.createElement(tag);el.textContent=text;parent.append(el);return el};
  root.replaceChildren();
  const head=add(root,'div');head.className='ach-head';add(head,'strong','🏆 成就');
  const count=add(head,'span','已达成 '+m.count+' / '+m.items.length);count.className='ach-count';
  add(head,'button','← 返回设置').onclick=()=>action('back');
  const list=add(root,'div');list.className='ach-list';
  for(const [name,date,desc,note] of m.items){
    const card=add(list,'div');card.className='card'+(date?'':' ach-locked');
    const top=add(card,'div');top.className='ach-card-head';
    add(top,'strong',(date?'🏆  ':'🔒  ')+name);
    if(date)add(top,'time',date);
    if(desc){const body=add(card,'div',desc);body.className='ach-desc'}
    if(note)add(card,'small',note);
  }
}
if(root.visit!==m.visit){root.visit=m.visit;root.scrollTop=0}
"""
