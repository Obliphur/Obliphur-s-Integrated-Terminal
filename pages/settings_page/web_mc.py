"""沟通与额外功能共享同一受管服务；仅向页面投影展示项。"""
import config


def _service(page):
    import mc_runtime
    return mc_runtime.manager(getattr(page, 'data_dir', None) or config.app_data_dir())


def _watch(page, service, snapshot):
    if not getattr(page, '_visible', False) or getattr(page, '_mc_timer', None) or not hasattr(page, 'after'):
        return
    def tick():
        page._mc_timer = None
        if not page._visible or page._tab not in ('comm', 'extra'):
            return
        now = service.status()
        if now != snapshot:
            page.refresh()
        _watch(page, service, now)
    page._mc_timer = page.after(800, tick)


def _panel(page):
    from .web_tools import _Panel
    p = _Panel()
    if page._tab not in ('comm', 'extra'):
        return p
    p.card('Minecraft')
    try:
        service = _service(page)
        state = service.status()
    except Exception:
        p.label('组件不可用，保留标准小屋')
        return p
    _watch(page, service, state)
    def button(op, label, disabled=False):
        p.button('mc.'+op, label, lambda: service.action(op), disabled)
    def toggle(op, label):
        p.field('mc.'+op, label, 'toggle', int(state[op]), lambda v: service.action(op, v == '1'))
    busy = state['busy']
    pending = state['pending_start'] and not busy
    message = ('等待启动 · ' if pending else '') + state['message']
    if page._tab == 'comm':
        toggle('autostart', '自启动')
        p.label('打开 OIT 时启动 Minecraft，退出 OIT 时一同关闭')
        p.field('mc.renderer', '场景环境', 'select', state['renderer'], lambda v: service.action('renderer', v),
                [('classic', '标准小屋'), ('minecraft', 'Minecraft')])
        p.label('状态', message)
        if pending:
            button('cancel', '取消本次启动')
        else:
            button('start', '立即启动', busy)
        p.button('mc.extra', '前往额外功能', lambda: page.show_tab('extra'))
    else:
        p.label('状态', message, 'mc.status')
        p.label('账号', state['player'] or '未登录')
        p.label('Java 版权益', '已确认' if state['authorized'] else '未确认')
        button('login', '登录 Minecraft 账号', busy or state['authorized'])
        button('switch', '切换账号', busy and not state['pid'])
        button('logout', '退出登录')
        toggle('auto_download', '自动下载所需资源')
        if state['measured']:
            p.label('占用 / 剩余下载', '%.1f / %.1f MiB' % (state['installed_bytes']/1048576, state['remaining_bytes']/1048576))
        else:
            p.label('资源', '待检查')
        if state['state'] == 'preparing':
            p.label('进度', str(state['progress'])+'%')
        button('inspect', '检查用量', busy)
        button('prepare', '检查并安装', busy)
        button('cancel', '取消本次启动' if pending else '取消',
               (not busy and not pending and state['state'] != 'network') or bool(state['pid']))
        button('repair', '校验与修复', busy)
        p.card('Minecraft · 环境与网络', collapsible=True)
        p.label('目标环境', 'Java 21 · 1.21.1 · Fabric Loader 0.16.10')
        p.label('必要连接', state['network'])
        if state['state'] == 'network':
            p.label('联网限制', '未修改专注规则，可取消等待')
        try:
            from mc_identity import registration
            p.label('应用登记', registration() or '已配置')
        except ImportError:
            p.label('登录组件不可用')
    return p


def cards(page):
    return _panel(page).cards


def handle(page, key, value):
    if not isinstance(key, str) or not key.startswith('mc.') or not isinstance(value, str):
        return False
    item = _panel(page).actions.get(key)
    if not item:
        return False
    row, fn = item
    try:
        if row['kind'] == 'button' and not value:
            fn()
        elif row['kind'] == 'toggle' and value in ('0', '1'):
            fn(value)
        elif row['kind'] == 'select' and value in {v for v, _ in row['options']}:
            fn(value)
        else:
            return False
    except (ValueError, OSError):
        import toast
        toast.warn('无法保存 Minecraft 设置，请检查受管目录')
        return False
    page.refresh()
    return True
