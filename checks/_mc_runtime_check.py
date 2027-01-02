"""只用临时目录、合成档案和 Python 子进程检查桌面托管链。"""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mc_runtime
import mc_catalog
import mc_identity
import mc_session


def wait_until(test, timeout=6):
    end = time.monotonic()+timeout
    while not test():
        if time.monotonic() > end:
            raise AssertionError('等待状态超时')
        time.sleep(.02)


class Runtime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.m = mc_runtime.manager(self.dir)
        self.addCleanup(self.m.shutdown)

    def idle(self):
        wait_until(lambda: not self.m.status()['busy'])
        return self.m.status()

    def test_default_and_settings(self):
        from pages.settings_page import web_mc
        page = NS(_tab='comm', data_dir=str(self.dir), refresh=lambda: None)
        page.show_tab = lambda tab: setattr(page, '_tab', tab)
        self.m.bind(None)
        self.assertIs(self.m, mc_runtime.manager(page.data_dir))
        self.assertFalse(self.m.root.exists())
        self.assertFalse(self.m.status()['busy'])
        self.assertEqual(self.m.status()['renderer'], 'classic')
        text = json.dumps(web_mc.cards(page), ensure_ascii=False)
        self.assertIn('打开 OIT 时启动 Minecraft，退出 OIT 时一同关闭', text)
        for key, value in [('login',''),('renderer','../'),('autostart','true'),('start','x'),('run','')]:
            self.assertFalse(web_mc.handle(page, 'mc.'+key, value))
        self.assertFalse(self.m.root.exists())
        self.assertTrue(web_mc.handle(page, 'mc.renderer', 'minecraft'))
        self.assertTrue(web_mc.handle(page, 'mc.autostart', '1'))
        self.assertEqual(self.idle()['state'], 'auth')
        self.assertIn('取消本次启动', str(web_mc.cards(page)))
        self.assertTrue(web_mc.handle(page, 'mc.cancel', ''))
        self.assertTrue(self.m.status()['autostart'])
        self.assertFalse(self.m.status()['pending_start'])
        self.assertTrue(web_mc.handle(page, 'mc.start', ''))
        self.assertTrue(self.idle()['pending_start'])
        self.assertTrue(web_mc.handle(page, 'mc.extra', ''))
        self.assertIn('等待启动 · 需要登录', str(web_mc.cards(page)))
        self.assertTrue(web_mc.handle(page, 'mc.cancel', ''))
        self.assertFalse(web_mc.handle(page, 'mc.cancel', ''))
        self.assertFalse(self.m.status()['pending_start'])
        self.assertFalse(web_mc.handle(page, 'mc.start', ''))
        extra = web_mc.cards(page)
        self.assertTrue(extra[-1]['collapsible'])
        self.assertIn('检查并安装', str(extra))
        self.assertEqual(set(json.loads(self.m.prefs.read_text())), {'renderer','autostart','auto_download'})
        self.assertTrue(mc_runtime.Manager(self.dir).status()['autostart'])
        with patch.object(mc_identity, 'CLIENT_ID', ''), patch.object(mc_identity, '_http') as http:
            self.assertTrue(web_mc.handle(page, 'mc.login', ''))
            self.assertFalse(self.idle()['authorized'])
            http.assert_not_called()
        with patch.object(mc_catalog, 'LOCK_SHA256', ''):
            self.m.action('prepare')
            self.assertEqual(self.idle()['state'], 'resources')

    def test_pending_start_resumes_once_after_prepare_or_repair(self):
        for start, follow in (('start', 'prepare'), ('enable', 'repair'), ('bind', 'prepare')):
            with self.subTest(start=start, follow=follow):
                case = self.dir / start
                m = mc_runtime.Manager(case)
                self.addCleanup(m.shutdown)
                m.root.mkdir(parents=True)
                if start == 'bind':
                    m.prefs.write_text('{"autostart":true}')
                    m = mc_runtime.Manager(case)
                    self.addCleanup(m.shutdown)
                (m.root / 'account.dpapi').write_bytes(b'synthetic')
                attempts = []
                def prepare(*args):
                    attempts.append(follow)
                install = NS(inspect=lambda stop: dict(ready=bool(attempts)), prepare=prepare, launch=lambda stop: {})
                profile = dict(name='Sample', id='0'*32)
                with patch.object(mc_catalog, 'catalog', return_value=install), \
                     patch.object(mc_catalog, 'command', return_value=([], case)), \
                     patch.object(mc_identity.Identity, 'login', return_value=profile) as login, \
                     patch.object(m, '_play', return_value=False) as play:
                    m.bind(None)
                    if start == 'enable':
                        m.action('autostart', True)
                    elif start == 'start':
                        m.action('start')
                    wait_until(lambda: not m.status()['busy'])
                    self.assertEqual(m.status()['state'], 'resources')
                    self.assertTrue(m.status()['pending_start'])
                    m.action('inspect')
                    wait_until(lambda: not m.status()['busy'])
                    self.assertTrue(m.status()['pending_start'])
                    play.assert_not_called()
                    m.action(follow)
                    wait_until(lambda: not m.status()['busy'])
                    self.assertEqual(attempts, [follow])
                    self.assertFalse(m.status()['pending_start'])
                    m.action(follow)
                    wait_until(lambda: not m.status()['busy'])
                    m.bind(None)
                    m.network_tick()
                    wait_until(lambda: not m.status()['busy'])
                    self.assertFalse(m.status()['pending_start'])
                    play.assert_called_once()
                    login.assert_called_once()

    def test_pending_start_resumes_after_explicit_login(self):
        profile = dict(name='Sample', id='0'*32)
        install = NS(inspect=lambda stop: dict(ready=True), launch=lambda stop: {})
        with patch.object(mc_catalog, 'catalog', return_value=install), \
             patch.object(mc_catalog, 'command', return_value=([], self.dir)), \
             patch.object(mc_identity.Identity, 'login', side_effect=[mc_identity.LoginError('未获授权'), profile, profile]) as login, \
             patch.object(self.m, '_play', return_value=False) as play:
            self.m.action('start')
            self.assertEqual(self.idle()['state'], 'auth')
            self.assertTrue(self.m.status()['pending_start'])
            login.assert_not_called()
            self.m.action('login')
            self.assertTrue(self.idle()['pending_start'])
            play.assert_not_called()
            self.m.action('login')
            self.assertFalse(self.idle()['pending_start'])
            play.assert_called_once()
            self.m.action('login')
            self.assertFalse(self.idle()['pending_start'])
            self.assertEqual([call.args[0] for call in login.call_args_list], [True, True, True])
            play.assert_called_once()

    def test_bind_pending_start_resumes_once_after_login(self):
        self.m.root.mkdir()
        self.m.prefs.write_text('{"autostart":true}')
        m = mc_runtime.Manager(self.dir)
        self.addCleanup(m.shutdown)
        profile = dict(name='Sample', id='0'*32)
        install = NS(inspect=lambda stop: dict(ready=True), prepare=lambda *args: None, launch=lambda stop: {})
        with patch.object(mc_catalog, 'catalog', return_value=install), \
             patch.object(mc_catalog, 'command', return_value=([], self.dir)), \
             patch.object(mc_identity.Identity, 'login', return_value=profile) as login, \
             patch.object(m, '_play', return_value=False) as play:
            m.bind(None)
            wait_until(lambda: not m.status()['busy'])
            self.assertEqual(m.status()['state'], 'auth')
            self.assertTrue(m.status()['pending_start'] and m.status()['cancellable'])
            # 准备资源和策略轮询不能代开交互登录。
            m.action('prepare')
            wait_until(lambda: not m.status()['busy'])
            m.bind(None)
            m.network_tick()
            self.assertTrue(m.status()['pending_start'])
            login.assert_not_called()
            play.assert_not_called()
            for _ in range(2):
                m.action('login')
                wait_until(lambda: not m.status()['busy'])
                self.assertFalse(m.status()['pending_start'])
                play.assert_called_once()
            self.assertEqual([call.args[0] for call in login.call_args_list], [True, True])

    def test_pending_start_cleared_without_replaying_preference(self):
        profile = dict(name='Sample', id='0'*32)
        install = NS(inspect=lambda stop: dict(ready=True), prepare=lambda *args: None, launch=lambda stop: {})
        for clear in (('cancel',), ('switch',), ('logout',), ('autostart', False), ('shutdown',)):
            with self.subTest(clear=clear):
                case = self.dir / clear[0]
                root = case / 'oit-minecraft'
                root.mkdir(parents=True)
                (root / 'preferences.json').write_text('{"autostart":true}')
                m = mc_runtime.Manager(case)
                self.addCleanup(m.shutdown)
                with patch.object(mc_catalog, 'catalog', return_value=install), \
                     patch.object(mc_catalog, 'command', return_value=([], case)), \
                     patch.object(mc_identity.Identity, 'login', return_value=profile) as login, \
                     patch.object(m, '_play', return_value=False) as play:
                    m.bind(None)
                    wait_until(lambda: not m.status()['busy'])
                    self.assertEqual(m.status()['state'], 'auth')
                    self.assertTrue(m.status()['pending_start'])
                    if clear[0] == 'shutdown':
                        m.shutdown()
                    else:
                        m.action(*clear)
                        wait_until(lambda: not m.status()['busy'])
                    self.assertFalse(m.status()['pending_start'])
                    self.assertIsNone(m.resume_op)
                    if clear[0] == 'switch':
                        login.assert_called_once()
                        self.assertTrue(m.status()['authorized'])
                    m.bind(None)
                    m.action('autostart', m.status()['autostart'])
                    for action in ('login', 'prepare'):
                        m.action(action)
                        wait_until(lambda: not m.status()['busy'])
                        m.network_tick()
                        self.assertFalse(m.status()['pending_start'])
                    play.assert_not_called()
                    if clear[0] == 'shutdown':
                        login.assert_not_called()
                        # 构造新管理器仅加载偏好；下一次首次绑定是独立的新请求。
                        fresh = mc_runtime.Manager(case)
                        self.addCleanup(fresh.shutdown)
                        self.assertTrue(fresh.status()['autostart'])
                        self.assertFalse(fresh.status()['pending_start'])

    def test_auto_prepare_before_login_and_no_preference_replay(self):
        from pages.settings_page import web_mc
        page = NS(_tab='extra', data_dir=str(self.dir), refresh=lambda:None)
        calls = []
        def prepare(stop, progress):
            calls.append('prepare')
            progress(4, 4)
        install = NS(inspect=lambda stop:dict(ready=bool(calls)), prepare=prepare)
        with patch.object(mc_catalog, 'catalog', return_value=install), \
             patch.object(mc_identity.Identity, 'login') as login, patch.object(self.m, '_play') as play:
            self.assertTrue(web_mc.handle(page, 'mc.auto_download', '1'))
            self.assertTrue(self.idle()['ready'])
            self.assertFalse(self.m.status()['pending_start'])
            for _ in range(2):
                self.assertTrue(web_mc.handle(page, 'mc.auto_download', '1'))
                self.idle()
            self.assertEqual(calls, ['prepare'])
            calls.clear()
            self.m.action('start')
            state = self.idle()
            self.assertEqual(calls, ['prepare'])
            self.assertTrue(state['ready'] and state['pending_start'])
            self.assertEqual(state['state'], 'auth')
            login.assert_not_called()
            play.assert_not_called()

    def test_disable_auto_download_drops_only_automatic_retry(self):
        from mc_resources import PolicyDenied
        proxy = NS(online=False, filter_mode='whitelist', rules=NS(decide=lambda *a:(True,'allow')))
        net = NS(online=False, proxy=proxy, net_mode='proxy')
        self.m.bind(net)
        calls = []
        def prepare(stop, progress):
            calls.append(self.m._gate('libraries.minecraft.net'))
            if not calls[-1]:
                raise PolicyDenied()
        install = NS(inspect=lambda stop:dict(ready=bool(calls and calls[-1])), prepare=prepare)
        with patch.object(mc_catalog, 'catalog', return_value=install):
            self.m.action('auto_download', True)
            self.assertEqual(self.idle()['state'], 'network')
            self.m.action('auto_download', False)
            self.assertFalse(self.idle()['cancellable'])
            net.online = proxy.online = True
            self.m.network_tick()
            self.assertEqual(calls, [False])
            net.online = proxy.online = False
            self.m.action('auto_download', True)
            self.assertEqual(self.idle()['state'], 'network')
            self.m.action('repair')
            self.assertEqual(self.idle()['state'], 'network')
            self.m.action('inspect')
            self.assertEqual(self.idle()['state'], 'network')
            self.m.action('auto_download', False)
            self.assertTrue(self.idle()['cancellable'])
            net.online = proxy.online = True
            self.m.network_tick()
            self.assertTrue(self.idle()['ready'])
            self.assertEqual(calls, [False,False,False,True])

    def test_cold_start_policy_retry(self):
        # 从已保存偏好绑定一次主进程，不依赖打开房间页；仅本次网络阻塞允许自动恢复。
        self.m.root.mkdir()
        self.m.prefs.write_text('{"autostart":true,"auto_download":true}')
        (self.m.root / 'account.dpapi').write_bytes(b'synthetic')
        from mc_resources import PolicyDenied
        net = NS(online=False, net_mode='proxy', proxy=NS(online=False, filter_mode='whitelist',
                 rules=NS(decide=lambda *a:(True, 'allow'))))
        attempts = []
        def prepare(stop, progress):
            attempts.append(m._gate('libraries.minecraft.net'))
            if not attempts[-1]:
                raise PolicyDenied()
        install = NS(inspect=lambda stop:dict(ready=any(attempts)), prepare=prepare, launch=lambda stop:{})
        for cancel in (True, False):
            net.online = net.proxy.online = False
            attempts.clear()
            m = mc_runtime.Manager(self.dir)
            self.addCleanup(m.shutdown)
            with patch.object(mc_catalog, 'catalog', return_value=install), \
                 patch.object(mc_catalog, 'command', return_value=([], self.dir)), \
                 patch.object(mc_identity.Identity, 'login', return_value=dict(name='Sample', id='0'*32)) as login, \
                 patch.object(m, '_play', return_value=False) as play:
                m.bind(net)
                wait_until(lambda:not m.status()['busy'])
                self.assertEqual(m.status()['state'], 'network')
                self.assertTrue(m.status()['cancellable'])
                if cancel:
                    m.action('cancel')
                net.online = net.proxy.online = True
                m.network_tick()
                wait_until(lambda:not m.status()['busy'])
                m.bind(net)
                m.network_tick()
                self.assertEqual(attempts, [False] if cancel else [False, True])
                self.assertEqual(play.call_count, int(not cancel))
                self.assertEqual([c.args[0] for c in login.call_args_list], [] if cancel else [False])
                self.assertFalse(m.status()['pending_start'])
                m.shutdown()

    def test_cancel_waiting_browser(self):
        entered, release = threading.Event(), threading.Event()
        def wait_browser(interactive, cancel):
            entered.set()
            release.wait(4)
            raise mc_identity.LoginError('已取消')
        with patch.object(mc_identity.Identity, 'login', side_effect=wait_browser) as login:
            self.m.action('login')
            try:
                self.assertTrue(entered.wait(3))
                state = self.m.action('cancel')
                self.assertEqual(state['state'], 'cancelling')
                self.assertFalse(state['cancellable'])
                self.m.action('login')
            finally:
                release.set()
            self.assertEqual(self.idle()['state'], 'off')
            login.assert_called_once()
            self.assertFalse((self.m.root / 'account.dpapi').exists())

    def test_auth(self):
        def exchange(items, status=200):
            user = {'DisplayClaims':{'xui':[{'uhs':'sample'}]}, 'Token':'local'}
            queue = iter([user, user, {'access_token':'local'}, {'items':items}, {'name':'Sample','id':'0'*32}])
            def reply(url, **kwargs):
                return NS(status_code=status if url.endswith('/profile') else 200, json=lambda:next(queue))
            return mc_identity.exchange(NS(get=reply,post=reply),'synthetic')
        with self.assertRaises(mc_identity.LoginError):
            exchange([])
        with self.assertRaises(mc_identity.LoginError):
            exchange([{'name':'game_minecraft'}],404)
        self.assertEqual(exchange([{'name':'game_minecraft'}])['name'],'Sample')

    def test_cache_revocation_and_cancel(self):
        from contextlib import nullcontext
        identity = mc_identity.Identity(self.dir, lambda host: True)
        cancel = threading.Event()
        cache = NS(deserialize=lambda value: None, serialize=lambda: '{}')
        client = NS(get_accounts=lambda: [{}],
                    acquire_token_silent_with_error=lambda *a, **kw: {'error':'invalid_grant'},
                    acquire_token_interactive=lambda **kw: {'error':'interaction_required'})
        def protect(*args):
            cancel.set()
            return b'new-synthetic-cache'
        modules = {'msal': NS(SerializableTokenCache=lambda: cache,
                              PublicClientApplication=lambda *a, **kw: client),
                   'win32crypt': NS(CryptUnprotectData=lambda *a: (None,b'{}'), CryptProtectData=protect)}
        identity.path.write_bytes(b'old-synthetic-cache')
        with patch.dict(sys.modules, modules), patch.object(mc_identity,'registration',return_value=''), \
             patch.object(mc_identity,'_http',return_value=nullcontext()), patch.object(mc_identity,'exchange',return_value={}):
            with self.assertRaises(mc_identity.LoginError):
                identity.login(True, cancel)
            self.assertEqual(identity.path.read_bytes(), b'old-synthetic-cache')
            client.acquire_token_interactive = lambda **kw: {'access_token':'test-only'}
            with self.assertRaisesRegex(mc_identity.LoginError, '已取消'):
                identity.login(True, cancel)
            self.assertEqual(identity.path.read_bytes(), b'old-synthetic-cache')
            self.assertFalse(identity.path.with_suffix('.new').exists())
            cancel.clear()
            with self.assertRaisesRegex(mc_identity.LoginError, '需要重新登录'):
                identity.login(False, cancel)
            self.assertFalse(identity.path.exists())

    def test_cancel_during_launch_validation(self):
        from pages.settings_page import web_mc
        page = NS(_tab='comm', data_dir=str(self.dir), refresh=lambda:None)
        entered, resume = threading.Event(), threading.Event()
        def launch(cancel):
            self.assertIs(cancel, self.m.stop)
            entered.set()
            if not resume.wait(5):
                raise AssertionError('未释放校验')
            return {}
        self.m.root.mkdir(parents=True, exist_ok=True)
        mc_identity.Identity(self.m.root, lambda host: True).path.write_bytes(b'test-only')
        fake = NS(inspect=lambda stop:dict(ready=True), launch=launch)
        with patch.object(mc_catalog, 'catalog', return_value=fake), patch.object(mc_identity.Identity,'login') as login, \
             patch.object(self.m, '_play') as play:
            self.m.action('start')
            try:
                self.assertTrue(entered.wait(4))
                worker, stop = self.m.worker, self.m.stop
                callers = [threading.Thread(target=self.m.action, args=('start',)) for _ in range(8)]
                for caller in callers:
                    caller.start()
                for caller in callers:
                    caller.join(2)
                    self.assertFalse(caller.is_alive())
                self.assertIs(self.m.worker, worker)
                self.assertIs(self.m.stop, stop)
                self.assertIsNone(self.m.next)
                self.assertIn('取消本次启动', str(web_mc.cards(page)))
                self.assertTrue(web_mc.handle(page, 'mc.cancel', ''))
                self.assertFalse(web_mc.handle(page, 'mc.cancel', ''))
                self.m.action('start')
                self.assertIs(self.m.worker, worker)
                self.assertTrue(stop.is_set())
                self.assertFalse(self.m.want)
                self.assertIsNone(self.m.next)
            finally:
                resume.set()
            self.assertEqual(self.idle()['state'], 'off')
            login.assert_not_called()
            play.assert_not_called()

    def test_protocol(self):
        channel = mc_session.Channel()
        def push(i,kind,**params):
            raw = json.dumps(dict(v=1,id=i,type=kind,session=channel.session,**params)).encode()
            return channel.event(raw,42,NS(attach=lambda p,h:self.assertEqual((p,h),(42,123))))
        for pid,key in ((41,channel.secret),(42,'x')):
            with self.assertRaises(ValueError):
                push(1,'hello',pid=pid,secret=key)
        push(1,'hello',pid=42,secret=channel.secret)
        for i,kind in ((1,'heartbeat'),(2,'world_ready'),(True,'heartbeat'),(2,'save_complete')):
            with self.assertRaises(ValueError):
                push(i,kind)
        push(2,'window_ready',hwnd=123)
        push(3,'world_ready')
        self.assertTrue(channel.ready)
        with self.assertRaises(ValueError):
            channel.event(b' '*4096,42,None)

    def test_policy(self):
        rules = NS(decide=lambda host,*a:(not host.startswith('maven.'),'ban'))
        net = NS(online=False,net_mode='proxy',proxy=NS(online=False,rules=rules,filter_mode='whitelist'))
        self.m.bind(net)
        self.assertFalse(self.m._gate('libraries.minecraft.net'))
        net.online = net.proxy.online = True
        self.assertTrue(self.m._gate('libraries.minecraft.net'))
        self.assertFalse(self.m._gate('maven.fabricmc.net'))
        self.assertFalse(self.m._gate('unrelated.example'))
        self.m.shutdown()
        self.assertFalse(self.m._gate('libraries.minecraft.net'))

    def test_resume_after_policy(self):
        from netproxy.rules import RuleStore
        from mc_resources import PolicyDenied
        from pages.settings_page import web_mc
        rules_file = self.dir / 'rules.json'
        rules = RuleStore(str(rules_file))
        before = rules_file.read_bytes() if rules_file.exists() else None
        proxy = NS(online=False, rules=rules, filter_mode='whitelist')
        net = NS(online=False, proxy=proxy, net_mode='proxy')
        self.m.bind(net)
        page = NS(_tab='extra', data_dir=str(self.dir), refresh=lambda:None)
        attempts = []
        def prepare(cancel, progress):
            attempts.append(self.m._gate('libraries.minecraft.net'))
            if not attempts[-1]:
                raise PolicyDenied()
            progress(1, 1)
        fake = NS(inspect=lambda stop:dict(ready=bool(attempts and attempts[-1])), prepare=prepare)
        with patch.object(mc_catalog, 'catalog', return_value=fake), patch.object(mc_identity.Identity,'login') as login:
            self.m.action('prepare')
            self.assertEqual(self.idle()['state'], 'network')
            self.m.network_tick()
            self.assertEqual(attempts, [False])
            self.assertTrue(web_mc.handle(page, 'mc.cancel', ''))
            net.online = proxy.online = True
            self.m.network_tick()
            self.assertIsNone(self.m.resume_op)
            self.assertFalse(self.m.status()['busy'])
            net.online = proxy.online = False
            self.m.action('repair')
            self.assertEqual(self.idle()['state'], 'network')
            net.online = True
            self.m.network_tick()
            self.assertEqual(attempts, [False,False])
            proxy.online = True
            self.m.network_tick()
            self.assertTrue(self.idle()['ready'])
            self.m.network_tick()
            self.assertEqual(attempts, [False,False,True])
            login.assert_not_called()
        self.assertEqual(before, rules_file.read_bytes() if rules_file.exists() else None)

    def test_pixels(self):
        from pages.room_mc import pixels
        for scale in (1.,1.25,1.5):
            self.assertEqual(pixels(dict(x=8,y=16,right=408,bottom=316,dpr=scale)),
                             tuple(int(i*scale) for i in (8,16,400,300)))
        with self.assertRaises(ValueError):
            pixels(dict(x=0,y=0,right=8,bottom=8,dpr=float('nan')))

    @unittest.skipUnless(os.name=='nt','仅 Windows Job')
    def test_job(self):
        import _winapi
        from mc_process import Lease, Child
        lease = Lease(self.dir)
        try:
            with self.assertRaises(RuntimeError):
                Lease(self.dir)
        finally:
            lease.close()
        child = Child([sys.executable,'-I','-c','import time;time.sleep(60)'],self.dir,{})
        try:
            self.assertFalse(child.wait(.1))
            child.job.Close()
            child.job = None
            self.assertTrue(child.wait(3))
            self.assertNotEqual(_winapi.GetExitCodeProcess(child.process),259)
        finally:
            child.close()

    def test_cancel_before_child_preserves_prior_pending(self):
        marker = self.dir / 'session.pending'
        for prior in (False, True):
            with self.subTest(prior=prior):
                self.m.stop.clear()
                if prior:
                    marker.write_bytes(b'prior-session')
                with patch('mc_host.Host') as host, patch.object(mc_session, 'Child') as child, \
                     patch.object(mc_session.socket, 'socket') as socket:
                    listener = socket.return_value.__enter__.return_value
                    def cancel():
                        self.assertTrue(marker.is_file())
                        self.m.stop.set()
                    listener.listen.side_effect = lambda _: cancel()
                    self.assertFalse(self.m._play([], self.dir, {}))
                    child.assert_not_called()
                    host.return_value.close.assert_called_once()
                self.assertEqual(self.m.status()['state'], 'off')
                self.assertFalse(self.m.status()['saved'])
                self.assertEqual(marker.exists(), prior)
                if prior:
                    self.assertEqual(marker.read_bytes(), b'prior-session')

    def test_pending_requires_save_ack_and_clean_exit(self):
        marker = self.dir / 'session.pending'
        for ack, clean in ((False, True), (True, False), (True, True)):
            with self.subTest(ack=ack, clean=clean):
                self.m.stop.clear()
                marker.write_bytes(b'unconfirmed')
                channel = mc_session.Channel()
                def frame(i, kind, **fields):
                    return (json.dumps(dict(v=1, session=channel.session, id=i, type=kind,
                                            **fields)) + '\n').encode()
                hello = frame(1, 'hello', pid=42, secret=channel.secret)
                with patch('mc_host.Host') as host, patch.object(mc_session, 'Child') as child, \
                     patch.object(mc_session, 'Channel', return_value=channel), \
                     patch.object(mc_session.socket, 'socket') as socket, \
                     patch.object(mc_session.select, 'select', side_effect=lambda r, *a: (r, [], [])):
                    listener = socket.return_value.__enter__.return_value
                    listener.accept.return_value = (socket.return_value, ('127.0.0.1', 0))
                    peer = socket.return_value
                    proc = child.return_value
                    proc.pid = 42
                    proc.wait.return_value = False
                    proc.clean_exit.return_value = clean
                    def receive(_):
                        if not channel.rx:
                            self.m.stop.set()
                            return hello
                        self.assertTrue(channel.stopping)
                        self.assertEqual(marker.read_bytes(), b'unconfirmed')
                        return frame(2, 'save_complete') if ack else b''
                    peer.recv.side_effect = receive
                    self.assertFalse(self.m._play([], self.dir, {}))
                    sent = [json.loads(call.args[0])['type'] for call in peer.sendall.call_args_list]
                    self.assertEqual(sent, ['save_exit'])
                    self.assertEqual(proc.clean_exit.call_count, int(ack))
                    proc.close.assert_called_once()
                    host.return_value.close.assert_called_once()
                self.assertEqual(self.m.status()['saved'], ack and clean)
                self.assertEqual(self.m.status()['state'], 'off' if ack and clean else 'error')
                if ack and clean:
                    self.assertFalse(marker.exists())
                else:
                    self.assertEqual(marker.read_bytes(), b'unconfirmed')

    def test_crash_budget(self):
        # 用可控时钟检查五分钟窗口和退出闩锁，不实际等待退避时间。
        with patch('mc_session.run', side_effect=ConnectionError), \
                patch.object(self.m.stop,'wait',return_value=False) as wait, \
                patch('mc_runtime.time.monotonic',return_value=50) as clock:
            def crash():
                return self.m._play([], self.dir, {})
            self.assertEqual([crash() for _ in range(3)], [True, True, False])
            self.assertEqual([c.args[0] for c in wait.call_args_list], [3,6])
            self.assertEqual(self.m.status()['state'],'error')
            self.assertTrue((self.dir/'session.pending').exists())
            clock.return_value = 351
            self.assertTrue(crash())
            self.m.stop.set()
            self.assertFalse(crash())
            self.assertEqual(wait.call_count,3)

    @unittest.skipUnless(os.name=='nt','仅 Windows Job')
    def test_owner_loss(self):
        # 仅让自建测试宿主异常退出；持有进程同步句柄，不按 PID 结束外部进程。
        import subprocess, _winapi, win32api, pywintypes
        # 使用父进程已加载的 pywin32，重定向 APPDATA 后无需开启测试宿主的用户站点。
        win32 = Path(win32api.__file__).resolve().parent
        dlls = Path(pywintypes.__file__).resolve().parent
        owner_code = '''import sys,os,time
win32, dlls = sys.argv[3:5]
dll_dir = os.add_dll_directory(dlls)
sys.path[:0] = [sys.argv[1], win32, os.path.join(win32, 'lib')]
from mc_process import Child
child=Child([sys.executable,'-I','-c',sys.argv[2]],os.getcwd(),{})
print(child.pid,flush=True)
for _ in range(200):
 if os.path.exists('release'):os._exit(23)
 time.sleep(.05)
os._exit(24)
'''
        tree_code = '''import sys,subprocess,time,pathlib
p=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(20)'],creationflags=subprocess.CREATE_NO_WINDOW)
pathlib.Path('leaf').write_text(str(p.pid))
time.sleep(20)
'''
        def create(code,*args):
            p = subprocess.Popen([sys.executable,'-IB','-c',code,*args],cwd=self.dir,
                                 creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.PIPE)
            self.addCleanup(p.stdout.close)
            self.addCleanup(p.wait,5)
            self.addCleanup(p.kill)
            return p
        sibling = create('import time;time.sleep(20)')
        owner = create(owner_code,str(Path(__file__).resolve().parents[1]),tree_code,str(win32),str(dlls))
        leaf = self.dir/'leaf'
        wait_until(lambda:owner.poll() is not None or (leaf.exists() and leaf.stat().st_size))
        self.assertIsNone(owner.poll(),'测试宿主在创建受管进程树之前退出')
        handles = []
        for pid in (int(owner.stdout.readline()), int(leaf.read_text())):
            h = _winapi.OpenProcess(0x00100000, False, pid)
            self.addCleanup(_winapi.CloseHandle,h)
            handles.append(h)
            self.assertEqual(_winapi.WaitForSingleObject(h,0),258)
        self.assertIsNone(sibling.poll())
        (self.dir/'release').touch()
        self.assertEqual(owner.wait(5),23)
        for h in handles:
            self.assertEqual(_winapi.WaitForSingleObject(h,3000),0)
        self.assertIsNone(sibling.poll())

    @unittest.skipUnless(os.name=='nt','仅 Windows Job')
    def test_failed_save_exit(self):
        # 即便已收到保存事件，子进程异常退出时也不能删恢复标记。
        code = '''import sys,json,socket,os
cfg=json.load(sys.stdin)
with socket.create_connection(('127.0.0.1',cfg['port']),5) as s:
 def send(i,kind,**kw):
  s.sendall((json.dumps(dict(v=1,id=i,type=kind,session=cfg['session'],**kw))+'\\n').encode())
 send(1,'hello',secret=cfg['secret'],pid=os.getpid())
 send(2,'window_ready',hwnd=123)
 send(3,'world_ready')
 f=s.makefile('rb')
 while json.loads(f.readline())['type']!='save_exit':pass
 send(4,'save_complete')
 sys.exit(7)
'''
        def track(event,pid=0):
            mc_runtime.Manager._report(self.m,event,pid)
            if event=='world_ready':
                self.m.stop.set()
        with patch('mc_host.Host.attach'), patch.object(self.m,'_report',track):
            self.assertFalse(self.m._play([sys.executable,'-I','-c',code],self.dir,{}))
        self.assertTrue(self.m.stop.is_set())
        self.assertFalse(self.m.status()['saved'])
        self.assertEqual(self.m.status()['state'],'error')
        self.assertTrue((self.dir/'session.pending').is_file())

    @unittest.skipUnless(os.name=='nt','仅 Windows Job')
    def test_lifecycle(self):
        # 合成客户端不创建游戏窗口；真实的 stdin、Job、回环和保存应答。
        code = '''import sys,json,socket,os
cfg=json.load(sys.stdin)
assert cfg['profile']['accessToken']=='synthetic-only'
s=socket.create_connection(('127.0.0.1',cfg['port']),5)
f=s.makefile('rb')
def emit(i,kind,**kw):
 s.sendall((json.dumps(dict(v=1,id=i,type=kind,session=cfg['session'],**kw))+'\\n').encode())
emit(1,'hello',secret=cfg['secret'],pid=os.getpid())
emit(2,'window_ready',hwnd=123)
emit(3,'world_ready')
first=json.loads(f.readline())
assert first['type']=='viewport'
f.close();s.close()
s=socket.create_connection(('127.0.0.1',cfg['port']),5)
f=s.makefile('rb')
emit(4,'hello',secret=cfg['secret'],pid=os.getpid())
while True:
 msg=json.loads(f.readline())
 assert msg['id']>first['id']
 if msg['type']=='save_exit':break
 assert msg['type']=='viewport'
emit(5,'save_complete')
'''
        self.m.root.mkdir()
        (self.m.root/'account.dpapi').write_bytes(b'synthetic')
        profile = dict(name='Sample',id='0'*32,accessToken='synthetic-only')
        install = NS(inspect=lambda stop:dict(ready=True),launch=lambda stop:{})
        with patch('mc_catalog.catalog',return_value=install), patch('mc_identity.Identity.login',return_value=profile) as auth, \
                patch('mc_host.Host.attach'), patch('mc_catalog.command',return_value=([sys.executable,'-I','-c',code],self.dir)):
            events = []
            report = self.m._report
            def track(event, pid=0):
                report(event,pid)
                events.append(event)
            self.m._report = track
            self.m.action('autostart',True)
            wait_until(lambda:events.count('world_ready')==2)
            self.assertEqual(events, ['process','window_ready','world_ready','reconnecting','world_ready'])
            self.assertTrue(self.m.status()['world_ready'])
            pid = self.m.status()['pid']
            self.assertGreater(pid,0)
            for _ in range(20):
                self.m.action('start')
                self.m.detach_view()
            self.m.action('cancel')
            self.m.action('autostart',False)
            self.assertFalse(self.m.status()['pending_start'])
            self.assertFalse(self.m.stop.is_set())
            self.assertEqual(pid,self.m.status()['pid'])
            self.assertNotIn('synthetic-only',json.dumps(self.m.status()))
            self.m.action('logout')
            state = self.idle()
            self.assertTrue(state['saved'])
            self.assertFalse(state['pid'] or state['authorized'])
            self.assertFalse((self.m.root/'account.dpapi').exists())
            self.assertFalse((self.dir/'session.pending').exists())
            auth.assert_called_once()


if __name__=='__main__':
    unittest.main(exit=False,verbosity=2).result.wasSuccessful() or sys.exit(1)
    print('mc_runtime_check OK')
