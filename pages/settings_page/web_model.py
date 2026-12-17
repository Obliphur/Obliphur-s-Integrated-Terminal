"""设置的按标签数据模型；共用 SettingsManager 的校验、延迟生效和原生对话框。"""

from datetime import datetime
from tkinter import filedialog
import webbrowser

import config
import toast
from settings_manager import APPLY_INSTANT, SETTINGS_PAGES, page_specs, chime_name
from sound_effects import EVENTS
from . import SettingsPage


_ALIASES = {
    'PAUSE_REWIND': '暂停专注 专注暂停 回退 倒扣',
    'BREAK_CARRY_RATE': '休息暂停 暂停休息 结余',
    'BREAK_WARN_ENABLED': '休息提醒 剩余一分钟 倒计时 提示',
    'BREAK_SOUND': '休息提醒 提示音 铃声',
    'HOUR_LOG_ENABLED': '整点提醒 每小时提醒',
    'CHIME_WAV': '整点提醒 报时 铃声',
    'WINDOW_SOUND': '窗口提醒',
}
_FOCUS_TITLE = '专注确认提醒（还在吗）'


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
        if key in EVENTS and not value:
            value = '__builtin__'  # 旧配置以空串表示默认提示音，下拉框使用选项值。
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
                    group=spec.get('group') or ('numbers' if number else 'options'),
                    instant=spec['kind']=='choice' and spec['apply']==APPLY_INSTANT,
                    ack=self._ack.get(key, 0))

    def _search_items(self):
        # 只索引可见项的元数据，不加载其他页的设备、档案或动态卡片。
        for page, _ in SETTINGS_PAGES:
            for group in page_specs(page):
                for spec in group:
                    key = spec['key']
                    yield page, key, spec['label'], _ALIASES.get(key, '')
        yield 'timer', 'focus.check', _FOCUS_TITLE, '专注提醒 确认窗 超时 FOCUS_CHECK_EVERY FOCUS_CHECK_GRACE'
        if self.on_open_rules:
            yield 'net', 'rules', '规则', '名单 黑名单 白名单 过滤模式'
        if self.sm.in_setup():
            yield 'basic', 'end_setup', '结束配置期', ''
        if self.username_get and self.username_set:
            yield 'basic', 'username', '用户名', ''
        if self.ach_store is not None:
            yield 'basic', 'achievements', '成就', ''
        if self.sync is not None:
            yield 'basic', 'sync.address', '设备同步', '绑定 设备地址'
        if self.updater is not None:
            yield 'basic', 'check', '检查更新', '版本'
        if self.alarm is not None:
            for key, label in [('on', '开启闹钟'), ('time', '闹钟时间'), ('tone', '铃声'), ('volume', '音量')]:
                yield 'alarm', 'alarm.' + key, label, ''
        if self.comm is not None:
            from .web_comm import _MODELS
            yield 'models', 'models.api', '新增/修改 AI 配置', 'API'
            for role, title in _MODELS:
                yield 'models', 'models.' + role, title, ''
            for key, label in [('persona', '当前人设'), ('primary_persona', '主人设与伴侣设定'),
                               ('user_profile', '身份背景'), ('answer_images', '解答图片'),
                               ('pro_lang', '主动谈话语言'), ('sched_follow', '日程跟随'),
                               ('room_npc_chat', '情景房间 · 角色对话'), ('show_avatar', '显示头像')]:
                yield 'comm', key, label, ''
            yield 'extra', 'voice.settings', 'AI 语音配置', ''
        yield 'basic', 'external.choose', '外部软件安装位置', ''
        yield 'record', 'camera.pick', '选择摄像头', '录像 目光'
        yield 'floating', 'floating.hotkey', '网页工具面板快捷键', '热键'
        yield 'floating', 'floating.size', '悬浮窗默认大小', ''
        for key, label in [('lasso.open', 'Process Lasso'), ('java.install', 'Android 构建 Java'),
                           ('obsidian.choose', 'Obsidian'), ('semantic.folder', '本地语义检索'),
                           ('semantic.lore', '世界书'), ('music.all', '音乐工具')]:
            yield 'extra', key, label, ''

    def web_model(self):
        cards = self._basic() if self._tab == 'basic' else []
        if self._tab == 'timer':
            cards.append(dict(title=_FOCUS_TITLE, rows=[dict(kind='label', id='focus.check',
                label=f'普通专注每 {config.FOCUS_CHECK_EVERY // 60} 分钟一次，合约专注每 40–60 分钟一次。'
                      f'{config.FOCUS_CHECK_GRACE // 60} 分钟内未确认将自动结束专注。')]))
        if self._tab == 'net' and self.on_open_rules:
            cards.append(dict(title='规则', rows=[dict(kind='button', id='rules', label='打开')]))
        for module in self._modules():
            cards.extend(module.cards(self))
        choices, nums = page_specs(self._tab)
        due = int(self.sm.seconds_until_next() or 0)
        n = self.sm.staged_count()
        status = f'待生效修改 {n} 项 · 最近一项 {due//3600} 小时 {due%3600//60} 分后生效' if n else '当前没有待生效的修改'
        return dict(view='settings', tabs=SETTINGS_PAGES, tab=self._tab, cards=cards, search=list(self._search_items()),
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
#body{display:flex;flex-direction:column;overflow:hidden;padding-bottom:0;container-type:inline-size;overflow-wrap:anywhere}
.app{max-width:84em;margin:auto;padding:16px clamp(10px,2.4vw,30px) 12px}
.st-search{position:relative;flex:none;margin-bottom:8px}
.st-search input{width:100%;min-width:0}
.st-hits:not(:empty){position:absolute;inset:100% 0 auto;z-index:3;max-height:50vh;overflow:auto;background:var(--bg-card);border:1px solid var(--border);border-radius:5px;padding:4px}
.st-hits button{display:block;width:100%;text-align:left;white-space:normal;background:transparent;border:0;color:var(--text)}
.st-hits button:hover,.st-hits button:focus-visible{background:var(--clear-hover);color:var(--accent)}
.st-hit{outline:2px solid var(--accent);outline-offset:-2px;border-radius:5px}
.st-tabs{display:grid;grid-template-columns:repeat(13,auto);gap:5px;padding-bottom:12px;max-height:28vh;overflow:auto}
.st-tabs button{font-size:.92em;padding:7px .45em;font-weight:600;white-space:nowrap}
.st-tabs button:not(.accent){border-color:transparent;background:transparent;color:var(--text-dim)}
.st-tabs button:not(.accent):hover{background:var(--bg-card);color:var(--accent);border-color:var(--border)}
.st-main{overflow-y:auto;min-height:0;flex:1;scrollbar-gutter:stable;padding-right:4px}
.st-main::-webkit-scrollbar,.st-tabs::-webkit-scrollbar{width:7px}
.st-main::-webkit-scrollbar-thumb,.st-tabs::-webkit-scrollbar-thumb{background:var(--border);border-radius:4px}
.st-main .card{padding:2px 1em;margin:0 0 12px;border-radius:9px;line-height:1.5}
.st-main .card:last-child{margin-bottom:0}
.card>strong{display:block;padding:10px 0 4px;font-size:1.05em}
.st-line,.st-info,.st-name,.st-editor,.st-actions,.st-pending,.st-foot{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.st-line{padding:10px 0;column-gap:1em;justify-content:space-between}
.st-line+.st-line{border-top:1px solid var(--border)}
.st-info,.st-name{flex:1 1 10em;min-width:0;gap:4px .8em;white-space:pre-wrap}
.st-info span{flex:auto;text-align:right}
.st-info:only-child{flex-basis:100%}
.st-info+.st-actions{margin-left:auto}
.st-actions{max-width:100%}
.st-actions button,.st-foot button{max-width:100%;padding:6px .75em}
.st-editor{width:min(100%,20em);justify-content:flex-end}
.st-editor input:not([type=checkbox]),.st-editor select,.st-editor textarea{min-width:0;flex:1 1 8em;width:100%;max-width:100%}
.st-editor input[type=checkbox]{accent-color:var(--accent);width:18px;height:18px;margin:0}
.st-editor textarea{font:inherit;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:5px;min-height:92px;padding:8px;resize:vertical}
.st-textarea .st-editor{width:100%}
.st-toggle .st-editor{width:auto}
.st-sound .st-name{flex-basis:12em}
.st-sound label{min-width:6em}
.st-sound .st-editor{flex:1 1 24em;max-width:32em}
.st-number .st-editor{width:auto;max-width:100%;flex-wrap:nowrap;margin-left:auto}
.st-number input:not([type=checkbox]){width:7em;flex:0 1 7em;text-align:right;font-variant-numeric:tabular-nums}
.st-number .st-unit{flex:0 0 2.2em;color:var(--text-dim)}
.st-name small,.st-foot span{color:var(--text-dim);font-size:.88em}
.st-pending{color:var(--warn);flex-basis:100%;justify-content:space-between}
.st-pending button{font-size:.9em}
.st-foot{padding-top:10px;border-top:1px solid var(--border);margin-top:10px}
.st-foot span{flex:1 1 12em}
.st-foot:empty{display:none}
@container (max-width:55em){.st-tabs{grid-template-columns:repeat(7,auto)}}
@container (max-width:41em){
  .st-sound .st-name{flex-basis:100%}
  .st-sound .st-editor{max-width:100%}
}
@container (max-width:34em){
  .st-main .card{padding:2px .75em}
  .st-editor,.st-foot span{flex-basis:100%}
  .st-toggle .st-editor,.st-number .st-editor{flex-basis:auto}
  .st-foot{justify-content:flex-end}
}
@container (max-width:31em){.st-tabs{grid-template-columns:repeat(5,auto);max-height:28vh;overflow:auto}}
@container (max-width:24em){
  .st-tabs{grid-template-columns:repeat(auto-fit,minmax(4.6em,1fr))}
  .st-foot{gap:5px;padding-top:6px;margin-top:6px}
  .st-foot button{font-size:.86em;padding:6px .4em}
  .st-editor,.st-actions{gap:5px}
}
"""
JS = r"""
const root=$('body');
function add(p,tag,cls='',text=''){
  const el=document.createElement(tag);el.className=cls;el.textContent=text;p.append(el);return el;
}
function btn(p,title,fn,cls=''){
  const b=add(p,'button',cls,title);b.type='button';b.onclick=fn;return b;
}
function locate(key){
  const target=[...main.querySelectorAll('[data-key]')].find(el=>el.dataset.key===key);
  if(!target)return;
  const row=target.closest('.st-line')||target;
  main.querySelector('.st-hit')?.classList.remove('st-hit');
  row.classList.add('st-hit');
  row.tabIndex=-1;row.focus({preventScroll:true});
  row.scrollIntoView({block:'center',behavior:'instant'});
  clearTimeout(state.highlight);
  state.highlight=setTimeout(()=>row.classList.remove('st-hit'),3000);
}
if(!root.settings){
  const search=add(root,'div','st-search'),input=add(search,'input'),hits=add(search,'div','st-hits');
  input.type='search';input.placeholder='搜索全部设置';input.setAttribute('aria-label',input.placeholder);
  const tabs=add(root,'div','st-tabs'),main=add(root,'div','st-main'),foot=add(root,'div','st-foot');
  root.settings={tabs,main,foot,drafts:new Map(),positions:new Map()};
  const names=new Map(m.tabs);
  function results(){
    hits.replaceChildren();
    const q=input.value.trim().toLowerCase();
    if(!q)return;
    const terms=q.split(/\s+/);
    for(const [page,key,label,aliases] of state.items){
      const text=[names.get(page),label,key,aliases].join(' ').toLowerCase();
      if(!terms.every(t=>text.includes(t)))continue;
      btn(hits,names.get(page)+'  ›  '+label,()=>{
        input.value='';hits.replaceChildren();
        if(page===state.tab)locate(key);
        else{state.jump={page,key};action(page,'tab')}
      });
    }
    if(!hits.children.length)add(hits,'div','st-line','未找到相关设置');
    hits.scrollTop=0;
  }
  input.oninput=input.onfocus=results;
  search.onfocusout=e=>{if(!search.contains(e.relatedTarget))hits.replaceChildren()};
  search.onkeydown=e=>{
    if(e.isComposing)return;
    if(e.key==='Escape'){input.value='';hits.replaceChildren();input.focus()}
    if(e.target===input&&e.key==='Enter')hits.querySelector('button')?.click();
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();
      const list=[input,...hits.querySelectorAll('button')];
      list[(list.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)+list.length)%list.length].focus();
    }
  };
  for(const [id,title] of m.tabs)btn(tabs,title,()=>{state.jump=null;action(id,'tab')}).dataset.tab=id;
}
const state=root.settings,{main,tabs,foot,drafts,positions}=state;
state.items=m.search;
const changed=state.tab!==m.tab;
if(changed){
  if(state.tab)positions.set(state.tab,main.scrollTop);
  state.tab=m.tab;
  main.replaceChildren();foot.replaceChildren();
  for(const b of tabs.children){b.classList.toggle('accent',b.dataset.tab===m.tab);b.setAttribute('aria-pressed',String(b.dataset.tab===m.tab))}
}
const tab=m.tab;
const save=data=>action(tab,'save',data);
function renderEditor(row,r,field){
  row.classList.add('st-'+r.kind);
  if(r.sound)row.classList.add('st-sound');
  if(field&&r.group!=='options')row.classList.add('st-number');
  const name=add(row,'div','st-name');
  const label=add(name,'label','',r.label||'');
  if(r.badge)add(name,'small','',r.badge);
  const editor=add(row,'div','st-editor');
  const el=add(editor,r.kind==='select'?'select':r.kind==='textarea'?'textarea':'input');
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
  if(r.unit)add(editor,'span','st-unit',r.unit);
  if(!r.instant){
    const actions=add(editor,'div','st-actions');
    if(r.sound){
      btn(actions,'选择音频…',()=>action(r.id,'pick'));
      btn(actions,'试听',()=>action(r.id,'preview',read()));
    }
    btn(actions,'提交',stage);
    el.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)stage()};
  }
  if(r.pending){
    const pending=add(row,'div','st-pending');
    add(pending,'small','',r.pending);
    btn(pending,'取消这项修改',()=>action(r.id,'cancel'));
  }
}
// 连续操作共用一排，跟随前面的状态或标题，遇到下一项就另起一排。
function renderCard(box,c){
  let row=null,actions=null;
  if(c.title&&!(c.rows.length===1&&c.rows[0].label===c.title)){
    if(c.rows[0]?.kind==='button')row=add(box,'div','st-line');
    add(row||box,'strong','',c.title);
  }
  for(const r of c.rows){
    if(r.kind!=='button'){
      actions=null;
      row=add(box,'div','st-line');
      if(r.kind==='label'){
        if(r.id)row.dataset.key=r.id;
        const info=add(row,'div','st-info',r.label||'');
        if(r.value)add(info,'span','',r.value);
      }else{
        renderEditor(row,r,false);
        row=null;
      }
      continue;
    }
    if(!actions)actions=add(row||add(box,'div','st-line'),'div','st-actions');
    const b=btn(actions,r.label,()=>action(r.id,'card',''));b.disabled=!!r.disabled;b.dataset.key=r.id;
    if(r.value)add(actions,'small','',r.value);
  }
}
// 按配置表分组选项和数值。逐行更新，避免倒计时和其他字段的提交打断输入。
let index=0;
function card(c){
  const old=main.children[index++],sig=JSON.stringify(c);
  if(old?.sig===sig)return;
  if(old?.contains(document.activeElement)&&document.activeElement.matches('input:not([type=checkbox]),textarea,select'))return;
  const box=document.createElement('section');box.className='card';box.sig=sig;
  renderCard(box,c);
  if(old)old.replaceWith(box);else main.append(box);
}
function fields(group,rows){
  const title={sleep:'睡觉时间',weekday:'每日联网倍率'}[group];
  let box=main.children[index++];
  if(box?.dataset.group!==group){
    const old=box;
    box=document.createElement('section');box.className='card st-fields';box.dataset.group=group;
    if(title)add(box,'strong','',title);
    if(old)old.replaceWith(box);else main.append(box);
  }
  const offset=title?1:0;
  rows.forEach((r,i)=>{
    if(drafts.get(r.id)?.ack!==r.ack)drafts.delete(r.id);
    const old=box.children[i+offset],sig=JSON.stringify(r);
    if(old?.sig===sig)return;
    const row=document.createElement('div');row.className='st-line';row.sig=sig;
    renderEditor(row,r,true);
    if(old)old.replaceWith(row);else box.append(row);
  });
  while(box.children.length>rows.length+offset)box.lastChild.remove();
}
const groups=new Map();
for(const r of m.fields){
  if(!groups.has(r.group))groups.set(r.group,[]);
  groups.get(r.group).push(r);
}
if(tab!=='basic')for(const c of m.cards)card(c);
for(const [group,rows] of groups)fields(group,rows);
if(tab==='basic')for(const c of m.cards)card(c);
while(main.children.length>index)main.lastChild.remove();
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
// 页脚决定滚动区的实际高度，在它就位后恢复位置，避免页尾向上跳。
if(changed){
  main.scrollTop=positions.get(tab)||0;
  tabs.querySelector('.accent')?.scrollIntoView({block:'nearest'});
}
if(state.jump?.page===tab){locate(state.jump.key);state.jump=null}
"""
