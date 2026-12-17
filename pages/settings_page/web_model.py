"""设置的按标签数据模型；共用 SettingsManager 的校验、延迟生效和原生对话框。"""

from datetime import datetime
from tkinter import filedialog
import webbrowser

import config
import toast
from settings_manager import APPLY_INSTANT, SETTINGS_PAGES, page_specs, chime_name
from sound_effects import EVENTS
from . import SettingsPage


class SettingsModel(SettingsPage):
    def _build(self):
        # 只初始化业务状态。继承的 Frame 仅用作系统对话框的父级和调度器。
        self._sounds = {}
        self._ack = {}
        self._visible = False
        self.notify_changed = lambda: None

    def show(self):
        self._visible = True
        self.refresh()

    def hide(self):
        self._visible = False

    def show_tab(self, key):
        self._tab = key if key in dict(SETTINGS_PAGES) else 'basic'
        self.refresh()

    def refresh(self):
        if self._visible:
            self.notify_changed()

    def refresh_sync(self):
        if self._tab in ('basic', 'extra', 'record'):
            self.refresh()

    def refresh_alarm(self):
        if self._tab == 'alarm':
            self.refresh()

    def refresh_achievements(self):
        if self._tab == 'basic':
            self.refresh()

    def _sync_widget(self, key):
        self._ack[key] = self._ack.get(key, 0) + 1

    def _modules(self):
        if self._tab in ('comm', 'models'):
            from . import web_comm
            yield web_comm
        if self._tab in ('basic', 'alarm'):
            from . import web_devices
            yield web_devices
        if self._tab in ('basic', 'extra', 'record', 'floating'):
            from . import web_tools
            yield web_tools

    def _basic(self):
        cards = []
        def button(key, label):
            return dict(id=key, label=label, kind='button')
        left = self.sm.setup_left_seconds()
        if left > 0:
            cards.append(dict(title=f'配置期 · 还剩 {left//3600} 小时 {left%3600//60} 分',
                              rows=[button('end_setup', '结束配置期')]))
        if self.username_get and self.username_set:
            cards.append(dict(title='用户名', rows=[dict(kind='text', label='用户名', id='username',
                                                       value=str(self.username_get() or ''))]))
        if self.ach_store is not None:
            cards.append(dict(title='成就', rows=[button('achievements', f'已达成 {len(self.ach_store.unlocked)} · 查看成就')]))
        u = self.updater
        if u is not None:
            status = {'checking': '正在检查…', 'latest': '已是最新版本', 'available': f'发现新版本 {u.latest_text}',
                      'downloading': '正在下载更新…', 'installed': f'已更新到 {u.latest_text}，重启后生效',
                      'dev': '开发版，请使用 git pull 更新', 'error': f'检查 / 更新失败：{u.error}'}.get(u.state, '')
            rows = [dict(kind='label', label=status)] if status else []
            rows.append(button('check', '检查更新'))
            if u.state == 'available':
                rows.append(button('install', '立即更新'))
            rows += [button('relay', '发给其他设备'), button('releases', '发布页')]
            cards.append(dict(title=f'当前版本 {config.APP_VERSION}', rows=rows))
        return cards

    def _field_options(self, key):
        pairs = self.sm.labeled_values(key, translate=True)
        if key in EVENTS:
            for path in (self.sm.value(key), self._sounds.get(key)):
                if path and path not in dict(pairs):
                    pairs.append((path, chime_name(path)))
        return {str(value): (value, label) for value, label in pairs}

    def _field(self, spec):
        key = spec['key']
        number = spec['kind'] == 'num'
        options = self._field_options(key)
        value = self.sm.ui_number(key) if number else self._sounds.get(key, self.sm.value(key))
        label = spec.get('short') or spec.get('label') or key
        if key in config.WEEKDAY_KEYS:
            if config.WEEKDAY_KEYS.index(key) == datetime.now().weekday():
                label += '（今天）'
            label += ' → ' + config.fmt_hm(config.DAILY_LIMIT * float(self.sm.value(key)))
        pending = ''
        if self.sm.is_staged(key):
            target = self.sm.display_value(key, self.sm.staged(key)['value'])
            pending = f'待生效：{target} · {self.sm.apply_at_text(key)}'
        return dict(id=key, label=label, value=str(value), kind='select' if options and spec['kind']!='instant' else 'text',
                    options=[[v, lab] for v, (_, lab) in options.items()], unit=spec.get('unit',''),
                    pending=pending, badge=self._badge(key)[0], sound=key in EVENTS,
                    instant=spec['kind']=='choice' and spec['apply']==APPLY_INSTANT,
                    ack=self._ack.get(key, 0))

    def web_model(self):
        cards = self._basic() if self._tab == 'basic' else []
        if self._tab == 'net' and self.on_open_rules:
            cards.append(dict(title='规则', rows=[dict(kind='button', id='rules', label='打开')]))
        for module in self._modules():
            cards.extend(module.cards(self))
        choices, nums = page_specs(self._tab)
        due = int(self.sm.seconds_until_next() or 0)
        n = self.sm.staged_count()
        status = f'待生效修改 {n} 项 · 最近一项 {due//3600} 小时 {due%3600//60} 分后生效' if n else '当前没有待生效的修改'
        return dict(view='settings', tabs=SETTINGS_PAGES, tab=self._tab, cards=cards,
                    fields=[self._field(s) for s in choices + nums], status=status, pending=n)

    def _submit(self, data, specs):
        if not isinstance(data, dict) or not data.keys() <= specs.keys():
            return False
        staged = instant = 0
        hooks, errors = [], []
        for key, raw in data.items():
            spec = specs[key]
            if not isinstance(raw, str):
                return False
            options = self._field_options(key)
            if spec['kind'] == 'num':
                value = self.sm.from_ui_number(key, raw)
            elif spec['kind'] == 'instant':
                value = options[raw][0] if raw in options else self.sm._coerce(key, raw.strip())
            elif raw in options:
                value = options[raw][0]
            else:
                return False
            if not self._confirm_setting_change(key, value) or not self._adapter_ok(key, value):
                self._sync_widget(key)
                continue
            status, msg = self.sm.stage(key, value)
            if status == 'invalid':
                errors.append(msg)
                continue
            self._sync_widget(key)
            self._sounds.pop(key, None)
            if status == 'dev' and self.on_dev_mode:
                self.on_dev_mode(config.dev_mode_enabled())
            if status == 'instant':
                instant += 1
                hooks.append(key)
            elif status == 'staged':
                staged += 1
            if status in ('staged','instant') and self.on_changed:
                self.on_changed(status, key)
        if errors:
            toast.warn('\n'.join(errors))
        elif instant or staged:
            toast.success(' · '.join(v for v in (f'{instant} 项已生效' if instant else '',
                                                f'{staged} 项已提交' if staged else '') if v))
        elif not data:
            toast.info('没有需要保存的修改')
        if hooks:
            self.after_idle(lambda: self._run_ui_hooks(hooks))
        return True

    def web_action(self, body):
        key, value = str(body.get('id', '')), body.get('value', '')
        op = body.get('type')
        if op == 'tab' and key in dict(SETTINGS_PAGES):
            self.show_tab(key)
            return True
        if op == 'save' and key == self._tab:
            return self._submit(value, {s['key']:s for group in page_specs(self._tab) for s in group})
        if op == 'cancel':
            if key == 'all':
                self._cancel_all()
            elif any(s['key']==key for group in page_specs(self._tab) for s in group):
                self._cancel(key)
            else:
                return False
            return True
        if self._tab == 'sound' and key in EVENTS:
            if op == 'pick':
                path = filedialog.askopenfilename(parent=self.winfo_toplevel(), title='选择提示音',
                                                  filetypes=[('音频文件', '*.wav *.mp3')])
                if path:
                    self._sounds[key] = path
                    self._sync_widget(key)
                return True
            if op == 'preview' and value in self._field_options(key):
                if key == 'CHIME_WAV' and self.on_sound:
                    self.on_sound(value)
                else:
                    import sound_effects
                    sound_effects.play(key, self.data_dir or config.app_data_dir(), value)
                return True
        if op != 'card' or not isinstance(value, str):
            return False
        if self._tab == 'basic':
            if key == 'username' and self.username_set:
                name = value.strip()[:40]
                if name:
                    self.username_set(name)
                else:
                    toast.warn('用户名不能为空')
                return True
            if key == 'releases':
                import updater
                webbrowser.open(updater.RELEASES_PAGE)
                return True
            callbacks = dict(achievements=self.open_achievements, check=self.on_update_check,
                             relay=self.on_update_relay, end_setup=self._end_setup if self.sm.in_setup() else None,
                             install=self.on_update_install if self.updater and self.updater.state=='available' else None)
            if key in callbacks and callbacks[key]:
                callbacks[key]()
                return True
        if self._tab == 'net' and key == 'rules' and self.on_open_rules:
            self.on_open_rules()
            return True
        return any(module.handle(self, key, value) for module in self._modules())


CSS = r"""
#body{display:flex;flex-direction:column;overflow:hidden;padding-bottom:0}
.st-tabs,.st-foot,.st-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.st-tabs{padding-bottom:12px;gap:5px}
.st-tabs button{font-size:.92em;padding:6px 10px}
.st-main{overflow-y:auto;min-height:0;flex:1;padding-right:6px;scrollbar-gutter:stable}
.st-main .card{padding:14px 16px;margin:0 0 10px;border-radius:9px}
.st-line{padding:7px 0;overflow-wrap:anywhere;white-space:pre-wrap;line-height:1.55}
.st-line+.st-line{border-top:1px solid var(--border)}
.st-line label{flex:1 1 155px;min-width:0}
.st-line input:not([type=checkbox]),.st-line select,.st-line textarea{max-width:100%;width:min(310px,100%);box-sizing:border-box}
.st-line input[type=checkbox]{accent-color:var(--accent);width:18px;height:18px}
.st-line textarea{font:inherit;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:5px;min-height:92px;padding:8px;resize:vertical;flex:1 1 300px}
.st-line small,.st-foot span{color:var(--text-dim);font-size:.88em}
.st-line .st-pending{color:var(--warn);flex-basis:100%}
.st-line .st-number{width:7em!important;text-align:right}
.st-foot{padding:10px 0 2px}.st-foot span{margin-right:auto}
.st-foot:empty{display:none}
"""
JS = r"""
const root=$('body');
function add(p,tag,cls='',text=''){
  const el=document.createElement(tag);el.className=cls;el.textContent=text;p.append(el);return el;
}
function btn(p,title,fn,cls=''){
  const b=add(p,'button',cls,title);b.type='button';b.onclick=fn;return b;
}
if(!root.settings){
  const tabs=add(root,'div','st-tabs'),main=add(root,'div','st-main'),foot=add(root,'div','st-foot');
  root.settings={tabs,main,foot,drafts:new Map(),positions:new Map()};
  for(const [id,title] of m.tabs)btn(tabs,title,()=>action(id,'tab')).dataset.tab=id;
}
const state=root.settings,{main,tabs,foot,drafts,positions}=state;
const changed=state.tab!==m.tab;
if(changed){
  if(state.tab)positions.set(state.tab,main.scrollTop);
  state.tab=m.tab;
  main.replaceChildren();foot.replaceChildren();
  for(const b of tabs.children){b.classList.toggle('accent',b.dataset.tab===m.tab);b.setAttribute('aria-pressed',String(b.dataset.tab===m.tab))}
}
const tab=m.tab;
const save=data=>action(tab,'save',data);
function renderRow(parent,r,field){
  const row=add(parent,'div','st-line');
  if(r.kind==='button'){
    const b=btn(row,r.label,()=>action(r.id,'card',''));b.disabled=!!r.disabled;
    if(r.value)add(row,'small','',r.value);return;
  }
  const label=add(row,'label','',r.label||'');
  if(!r.kind||r.kind==='label'){if(r.value)add(row,'span','',r.value);return}
  if(r.badge)add(row,'small','',r.badge);
  const el=add(row,r.kind==='select'?'select':r.kind==='textarea'?'textarea':'input');
  el.dataset.key=r.id;el.id='field-'+r.id;label.htmlFor=el.id;el.disabled=!!r.disabled;
  const draft=field?drafts.get(r.id):null;
  const val=draft?.value??r.value??'';
  if(r.kind==='select')for(const [v,t] of r.options||[]){const o=add(el,'option','',t);o.value=v}
  if(r.kind==='toggle'){el.type='checkbox';el.checked=String(val)==='1'}else el.value=val;
  const read=()=>r.kind==='toggle'?(el.checked?'1':'0'):el.value;
  if(!field){
    el.onchange=()=>action(r.id,'card',read());
    if(el.tagName==='INPUT'&&r.kind==='text')el.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)el.blur()};
    return;
  }
  function stage(){save({[r.id]:read()})}
  el.oninput=()=>drafts.set(r.id,{value:read(),ack:r.ack});
  if(r.instant)el.onchange=stage;
  if(r.unit){el.classList.add('st-number');add(row,'span','',r.unit)}
  if(r.sound){btn(row,'选择音频…',()=>action(r.id,'pick'));btn(row,'试听',()=>action(r.id,'preview',read()))}
  if(!r.instant){
    btn(row,'提交',stage);
    el.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)stage()};
  }
  if(r.pending){add(row,'small','st-pending',r.pending);btn(row,'取消这项修改',()=>action(r.id,'cancel'))}
}
// 只更新内容改变的卡片，定时同步或闹钟倒计时不重建相邻输入框。
let index=0;
function card(c,field=false){
  const old=main.children[index++],sig=JSON.stringify(c);
  if(old?.sig===sig)return;
  const focus=old?.contains(document.activeElement)?document.activeElement:null;
  if(focus&&!field&&focus.matches('input:not([type=checkbox]),textarea,select'))return;
  const box=document.createElement('section');box.className='card';box.sig=sig;
  if(c.title)add(box,'strong','',c.title);
  for(const r of c.rows)renderRow(box,r,field);
  if(old)old.replaceWith(box);else main.append(box);
}
for(const c of m.cards)card(c);
for(const r of m.fields){
  if(drafts.get(r.id)?.ack!==r.ack)drafts.delete(r.id);
  card({rows:[r]},true);
}
while(main.children.length>index)main.lastChild.remove();
if(changed)main.scrollTop=positions.get(tab)||0;
if(m.fields.length){
  if(!foot.children.length){
    add(foot,'span');
    btn(foot,'保存本页修改',()=>{
      const data={};for(const r of m.fields)if(drafts.has(r.id))data[r.id]=drafts.get(r.id).value;
      save(data);
    },'accent');
    btn(foot,'取消全部待生效修改',()=>action('all','cancel'));
  }
  foot.firstChild.textContent=m.status;foot.lastChild.disabled=!m.pending;
}
"""
