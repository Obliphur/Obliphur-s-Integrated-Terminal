"""桌面主进程持有的 Minecraft 服务。页面只借用视口，所有慢操作串行化。"""
from pathlib import Path
import json
import os
import sys
import threading
import time

_pool = {}
_pool_lock = threading.Lock()


def manager(data_dir):
    path = Path(data_dir).resolve()
    with _pool_lock:
        if path not in _pool:
            _pool[path] = Manager(path)
        return _pool[path]


def _safe(path):
    if path.resolve() != path or path.is_symlink():
        raise ValueError('受管目录包含链接')
    return path


class Manager:
    def __init__(self, directory):
        self.root = directory / 'oit-minecraft'
        self.prefs = self.root / 'preferences.json'
        self.lock = threading.RLock()
        self.net = self.worker = self.host = self.next = None
        self.closed = self.want = self.bound = False
        self.signout = self.root / 'signout.pending'
        self.stop = threading.Event()
        self.retries = []
        self.waiting_host = None
        self.resume_op = None
        self.data = dict(autostart=False, auto_download=False, renderer='classic', state='off',
                         message='关闭', player='', authorized=False, world_ready=False, pid=0,
                         installed_bytes=0, remaining_bytes=0, progress=0, network='未请求',
                         saved=False, busy=False, ready=False, measured=False, pending_start=False)
        try:
            _safe(self.root)
            prefs = json.loads(_safe(self.prefs).read_text('utf8'))
            for key in ('autostart', 'auto_download'):
                self.data[key] = prefs.get(key) is True
            if prefs.get('renderer') == 'minecraft':
                self.data['renderer'] = 'minecraft'
        except (OSError, ValueError, AttributeError):
            pass

    def bind(self, net):
        with self.lock:
            self.net = net
            if self.closed or self.bound:
                return
            self.bound = True
            if self.signout.exists():
                self.action('logout')
            elif self.data['autostart'] and not self.worker and not self.want:
                # 仅首次绑定生成本进程的启动请求；后续操作只消费现有待办。
                self.action('start')

    def status(self):
        with self.lock:
            status = self.data.copy()
            status['cancellable'] = bool(not self.closed and not (self.host or status['pid']) and
                                         (status['pending_start'] or self.resume_op or self.worker) and
                                         not self.stop.is_set() and self.next not in ('logout','switch') and
                                         not (self.worker and self.current == 'logout'))
            return status

    def _set(self, state=None, message=None, **fields):
        with self.lock:
            if state:
                fields.update(state=state, message=message)
            self.data.update(fields)

    def _preference(self, op, value):
        if op == 'renderer':
            if value not in ('classic', 'minecraft'):
                raise ValueError('未知场景')
        elif type(value) is not bool:
            raise ValueError('需要开关值')
        prefs = {k:self.data[k] for k in ('renderer', 'auto_download', 'autostart')}
        prefs[op] = value
        _safe(self.root).mkdir(parents=True, exist_ok=True)
        tmp = _safe(self.prefs.with_suffix('.new'))
        tmp.unlink(missing_ok=True)
        with tmp.open('x', encoding='utf8') as f:
            json.dump(prefs, f)
        os.replace(tmp, _safe(self.prefs))
        self.data.update(prefs)

    def _clear_start(self):
        self.want = self.data['pending_start'] = False
        if self.next == 'start':
            self.next = None
        if self.resume_op == 'start':
            self.resume_op = None

    def action(self, op, value=None):
        with self.lock:
            if self.closed:
                return self.status()
            if op in ('autostart', 'auto_download', 'renderer'):
                unchanged = type(value) is type(self.data[op]) and value == self.data[op]
                if unchanged:
                    return self.status()
                self._preference(op, value)
                if op == 'renderer' and value == 'classic':
                    self.detach_view()
                if op == 'autostart' and not value and not (self.host or self.data['pid']):
                    if self.want and self.worker and (self.current == 'start' or not self.data['pending_start']):
                        self.stop.set()
                    had_pending = self.data['pending_start']
                    self._clear_start()
                    if had_pending and not (self.worker or self.resume_op):
                        self.waiting_host = None
                        self._set('off','已取消启动',network='未请求')
                if op == 'auto_download' and not value:
                    if self.next == 'auto_prepare':
                        self.next = None
                    if self.resume_op == 'auto_prepare':
                        self.resume_op = self.waiting_host = None
                        if not self.worker:
                            self._set('resources','待准备',network='未请求')
                    if self.worker and self.current == 'auto_prepare' and not self.want:
                        self.stop.set()
                if not value or op == 'renderer':
                    return self.status()
                op = 'start' if op == 'autostart' else 'auto_prepare'
            elif value is not None or op not in ('login','logout','switch','start','cancel','prepare','repair','inspect'):
                raise ValueError('无效操作')
            if op == 'cancel':
                had_pending = self.data['pending_start'] or self.resume_op
                if self.status()['cancellable']:
                    self._clear_start()
                    self.resume_op = self.waiting_host = None
                    if had_pending and not self.worker:
                        self._set('off','已取消',network='未请求')
                    if self.worker:
                        self.stop.set()
                        self.next = None
                        if self.data['state'] == 'login':
                            self._set('cancelling', '正在取消，等待浏览器授权结束')
                return self.status()
            if op in ('logout','switch'):
                self._clear_start()
                self.resume_op = None
                # 若用户随即退出 OIT，下次启动必须先结束注销，不能静默复用旧账号。
                _safe(self.root).mkdir(parents=True, exist_ok=True)
                if not _safe(self.signout).exists():
                    self.signout.touch(exist_ok=False)
                if self.worker:
                    self.stop.set()
                    self.next = op
                    self._set('saving', '正在结束当前会话')
                    return self.status()
            elif self.signout.exists():
                return self.status()
            # 已取消的工作仍占用 worker；此时的重复请求不能复活启动意图。
            if self.worker and self.stop.is_set():
                return self.status()
            if op == 'start':
                if self.host or self.data['pid']:
                    return self.status()
                if self.worker and self.want:
                    # 工作进行中已有启动请求，重复请求不排队。
                    return self.status()
                self.want = self.data['pending_start'] = True
                if self.worker:
                    if self.next is None:
                        self.next = 'start'
                    return self.status()
            if self.worker:
                if self.next is None and (self.current == 'inspect' and op != 'inspect' or
                                          op == 'auto_prepare' and self.current in ('login','switch')):
                    self.next = op
                return self.status()
            self._spawn(op)
            return self.status()

    def _spawn(self, op):
        self.stop = threading.Event()
        self.current = op
        self.launch_committed = False
        if op != 'inspect':
            self.resume_op = self.waiting_host = None
        self._set('checking','检查中',busy=True,progress=0)
        self.worker = threading.Thread(target=self._job, args=(op,), daemon=True, name='OIT-Minecraft')
        self.worker.start()

    def _gate(self, host):
        from mc_catalog import HOSTS
        from mc_identity import AUTH_HOSTS
        if host not in HOSTS | AUTH_HOSTS or self.stop.is_set() or self.closed:
            return False
        try:
            net = self.net
            allowed, why = net.proxy.rules.decide(host, Path(sys.executable).name.lower(), net.online, net.proxy.filter_mode)
            # 不向系统代理写例外，也不在断网或过滤期间直连。
            ok = bool(net.online and allowed and (net.net_mode != 'proxy' or net.proxy.online))
            phase = '账号' if host in AUTH_HOSTS else '资源'
            reason = why if not allowed else 'offline' if not ok else 'online'
            if not ok:
                self.waiting_host = host
            self._set(network=f'{phase} · {host} · {reason}')
            return ok
        except Exception:
            self.waiting_host = host
            self._set(network='网络策略未就绪')
            return False

    def network_tick(self):
        # 只恢复已获用户授权的操作；不补开交互登录，不写白名单，也不代领联网时间。
        with self.lock:
            if not self.resume_op or self.closed or self.worker or self.stop.is_set():
                return
            if self._gate(self.waiting_host):
                self._spawn(self.resume_op)

    def _job(self, op):
        lease = None
        retry = None
        silent_auth = False
        try:
            from mc_process import Lease
            from mc_identity import Identity, LoginError
            from mc_catalog import catalog, Missing
            from mc_resources import ResourceError, PolicyDenied
            from mc_download import DownloadError
            _safe(self.root).mkdir(parents=True, exist_ok=True)
            lease = Lease(self.root)
            identity = Identity(self.root, self._gate)
            _safe(identity.path)
            if op in ('logout','switch'):
                identity.clear()
                _safe(self.signout).unlink(missing_ok=True)
                self._set('off','已退出登录',player='',authorized=False)
                if op == 'logout':
                    return
            profile = None
            try:
                if op in ('login','switch'):
                    self._set('login','等待用户登录',player='',authorized=False)
                    if self.stop.is_set():
                        return
                    profile = identity.login(True, self.stop)
                    if self.stop.is_set():
                        return
                    self._set('off','已确认 Java 版权益',player=profile['name'],authorized=True)
                    if not self.want or self.next == 'start':
                        return
                elif op == 'start' and not self.data['auto_download'] and not identity.path.is_file():
                    self._set('auth','需要登录',player='',authorized=False)
                    return
                install = catalog(self.root, self._gate)
                state = install.inspect(self.stop)
                if self.stop.is_set():
                    return
                self._set(**state, measured=True)
                if op == 'inspect':
                    self._set('off' if state['ready'] else 'resources', '资源已就绪' if state['ready'] else '待准备')
                    return
                if op in ('prepare','repair') or (not state['ready'] and self.data['auto_download']):
                    self._set('preparing','准备资源')
                    install.prepare(self.stop, self._progress)
                    if self.stop.is_set():
                        return
                    state = install.inspect(self.stop)
                    self._set(**state)
                    # 安装可能跨过令牌有效期，启动时重新静默校验。
                    profile = None
                if not state['ready']:
                    self._set('resources','待准备')
                    return
                if not self.want or self.next == 'start':
                    self._set('off','资源已就绪')
                    return
                if not profile and not identity.path.is_file():
                    self._set('auth','需要登录',player='',authorized=False)
                    return
                while not self.stop.is_set():
                    from mc_catalog import command
                    self._set('checking','校验运行环境')
                    files = install.launch(self.stop)
                    if self.stop.is_set():
                        return
                    if not profile:
                        self._set('checking','核验账号',authorized=False,player='')
                        self.waiting_host = None
                        silent_auth = True
                        profile = identity.login(False, self.stop)
                        silent_auth = False
                    if self.stop.is_set():
                        return
                    self._set(player=profile['name'],authorized=True)
                    args, cwd = command(files, self.root, profile['id'])
                    with self.lock:
                        if self.stop.is_set() or not self.want or self.next == 'start':
                            break
                        # 只兑现一次待办；后续崩溃恢复仍由原会话策略负责。
                        self.launch_committed = True
                        self.data['pending_start'] = False
                    if not self._play(args, cwd, profile):
                        break
                    profile = None
            except LoginError as exc:
                if silent_auth and not self.launch_committed:
                    retry = 'start'
                self._set('auth', str(exc), player='',authorized=False)
            except Missing as exc:
                self._set('resources',str(exc),ready=False,measured=False,
                          installed_bytes=0,remaining_bytes=0,progress=0)
        except ImportError:
            self._set('error','受管组件未安装完整，请检查 pywin32、MSAL 和 requests')
        except Exception as exc:
            if self.stop.is_set():
                self._set('off','已取消')
            else:
                if isinstance(exc, PolicyDenied):
                    retry = op if op in ('prepare','repair','auto_prepare') else 'start'
                    msg = '资源连接受限，请查看环境与网络'
                elif isinstance(exc, DownloadError):
                    msg = '下载中断，已保留分片，可重新检查并安装'
                elif isinstance(exc, ResourceError):
                    msg = '空间不足' if '空间' in str(exc) else '资源校验或安装失败，请校验与修复'
                else:
                    msg = '操作失败，请检查受管目录、网络及系统依赖'
                self._set('error',msg)
        finally:
            if lease:
                lease.close()
            with self.lock:
                self.worker = self.host = None
                self._set(busy=False,pid=0,world_ready=False)
                if self.stop.is_set() and self.data['state'] not in ('error','off'):
                    self._set('off','已取消')
                next_op, self.next = self.next, None
                if not self.closed and next_op:
                    self._spawn(next_op)
                else:
                    active = not self.closed and not self.stop.is_set()
                    state = self.data['state']
                    if (active and self.waiting_host and retry and
                            (retry != 'start' or self.data['pending_start']) and
                            (retry != 'auto_prepare' or self.data['auto_download'])):
                        self.resume_op = retry
                    if not (active and self.data['pending_start'] and
                            (state in ('auth','resources') or op in ('inspect','prepare','repair','auto_prepare')
                             or self.resume_op)):
                        self._clear_start()
                    if self.resume_op:
                        self._set('network', '连接受限，现有策略允许后自动继续')

    def _progress(self, done, total):
        if not self.stop.is_set():
            self._set(progress=int(100*done/max(1,total)),remaining_bytes=max(0,total-done))

    def _report(self, event, pid=0):
        if event == 'process':
            self._set(pid=pid)
        elif event == 'reconnecting':
            self._set('reconnecting','正在恢复游戏连接',world_ready=False)
        elif event == 'window_ready':
            self._set('starting','等待世界就绪')
        elif event == 'world_ready':
            self._set('background','世界就绪 · 后台',world_ready=True)
        elif event == 'saving':
            self._set('saving','保存退出',world_ready=False)

    def _play(self, args, cwd, profile):
        from mc_host import Host
        import mc_session
        marker = _safe(cwd / 'session.pending')
        with self.lock:
            if self.stop.is_set():
                return False
            created = not marker.exists()
            if created:
                marker.touch(exist_ok=False)
            elif not marker.is_file():
                raise ValueError('会话标记不是普通文件')
            self.host = Host()
            self._set('starting','启动中',saved=False)
        try:
            result = mc_session.run(args,cwd,profile,self.host,self.stop,self._report)
            if result is None:
                # 子进程确定未启动，只撤销本次新建的标记。
                if created:
                    marker.unlink(missing_ok=True)
                self._set('off','已取消')
                return False
            if result:
                marker.unlink(missing_ok=True)
                self._set('off','已保存退出',saved=True)
                return False
        except Exception:
            pass
        finally:
            self._set(pid=0,world_ready=False)
            self.host = None
        self._set('error','游戏异常结束或未确认保存，已回退到标准小屋')
        now = time.monotonic()
        self.retries = [t for t in self.retries if now-t < 300]
        if self.stop.is_set() or len(self.retries) >= 2:
            return False
        self.retries.append(now)
        return not self.stop.wait(3*len(self.retries))

    def detach_view(self, **kw):
        host = self.host
        if host:
            host.detach_view(**kw)
            if self.data['world_ready']:
                self._set('background','世界就绪 · 后台')

    def set_viewport(self, **kw):
        host = self.host
        if not host or self.stop.is_set() or not self.data['world_ready'] or self.data['renderer'] != 'minecraft':
            return False
        try:
            host.set_viewport(**kw)
        except Exception:
            self._set('error','窗口挂载失败，已回退到标准小屋',world_ready=False)
            self.stop.set()
            raise
        if host.visible:
            self._set('visible','世界就绪 · 可见')
        else:
            self._set('background','世界就绪 · 后台')
        return host.visible

    def shutdown(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.resume_op = None
            self._clear_start()
            self.next = None
            self.stop.set()
            worker = self.worker
        if worker and worker is not threading.current_thread():
            worker.join(15 if self.data['pid'] or self.host else 1)
