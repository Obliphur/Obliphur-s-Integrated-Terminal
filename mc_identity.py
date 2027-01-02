"""OIT 公共客户端。没有获批登记时停在本地，不向第三方发送登录请求。"""
import json
import os
import re
import uuid
from urllib.parse import urlsplit

# 只由维护者在核验登记、个人账号、localhost 重定向和游戏服务准入后更新。
CLIENT_ID = ''
GAME_API_APPROVED = False
AUTH_HOSTS = frozenset({'login.microsoftonline.com', 'login.live.com', 'user.auth.xboxlive.com',
                        'xsts.auth.xboxlive.com', 'api.minecraftservices.com'})
SCOPES = ['XboxLive.signin']


class LoginError(Exception):
    pass


def registration():
    if not CLIENT_ID or not GAME_API_APPROVED:
        return '待核验 OIT 公共客户端登记与 Java 游戏服务准入'
    try:
        uuid.UUID(CLIENT_ID)
    except (ValueError, TypeError, AttributeError):
        return '公共客户端登记配置不可用'
    try:
        import msal, win32crypt, requests
    except (ImportError, OSError):
        return '登录组件不可用，请检查 MSAL、requests 和 pywin32'
    return ''


def _http(gate):
    import requests

    class Official(requests.Session):
        def send(self, request, **kw):
            u = urlsplit(request.url)
            if (u.scheme != 'https' or u.port not in (None, 443) or u.username is not None or
                    u.hostname not in AUTH_HOSTS or not gate(u.hostname)):
                raise LoginError('认证网络受限')
            kw.update(allow_redirects=False, timeout=(5, 15), verify=True)
            response = super().send(request, **kw)
            if 300 <= response.status_code < 400:
                response.close()
                raise LoginError('拒绝认证跳转')
            return response
    return Official()


def _call(http, url, data=None, bearer=None, phase='认证'):
    headers = {'Accept': 'application/json'}
    if bearer:
        headers['Authorization'] = 'Bearer ' + bearer
    if data is None:
        r = http.get(url, headers=headers)
    else:
        r = http.post(url, json=data, headers=headers)
    if phase == '档案' and r.status_code == 404:
        raise LoginError('尚无 Java 版玩家档案')
    if r.status_code in (401, 403):
        raise LoginError('Xbox 账号受限或未开通' if phase == 'XSTS' else '授权失效或服务拒绝访问')
    if r.status_code != 200:
        raise LoginError(phase + '服务不可用')
    return r.json()


def exchange(http, token):
    def xbox(host, properties, audience, phase):
        return _call(http, 'https://' + host, {'Properties': properties, 'RelyingParty': audience,
                                              'TokenType': 'JWT'}, phase=phase)
    live = xbox('user.auth.xboxlive.com/user/authenticate',
                {'AuthMethod': 'RPS', 'SiteName': 'user.auth.xboxlive.com', 'RpsTicket': 'd=' + token},
                'http://auth.xboxlive.com', 'Xbox')
    xsts = xbox('xsts.auth.xboxlive.com/xsts/authorize', {'SandboxId': 'RETAIL', 'UserTokens': [live['Token']]},
                'rp://api.minecraftservices.com/', 'XSTS')
    uhs = xsts['DisplayClaims']['xui'][0]['uhs']
    if not uhs or uhs != live['DisplayClaims']['xui'][0]['uhs']:
        raise LoginError('账号不匹配')
    api = 'https://api.minecraftservices.com/'
    access = _call(http, api + 'authentication/login_with_xbox',
                   {'identityToken': 'XBL3.0 x=' + uhs + ';' + xsts['Token']})['access_token']
    items = _call(http, api + 'entitlements/mcstore', bearer=access, phase='权益')['items']
    if not any(i.get('name') in ('game_minecraft', 'product_minecraft') for i in items):
        raise LoginError('未确认 Java 版权益')
    player = _call(http, api + 'minecraft/profile', bearer=access, phase='档案')
    if not re.fullmatch('[a-zA-Z0-9_]{1,16}', player['name']) or not re.fullmatch('[a-fA-F0-9]{32}', player['id']):
        raise LoginError('玩家档案无效')
    return dict(name=player['name'], id=player['id'].lower(), accessToken=access)


class Identity:
    def __init__(self, root, gate):
        self.path = root / 'account.dpapi'
        self.gate = gate

    def clear(self):
        self.path.unlink(missing_ok=True)
        self.path.with_suffix('.new').unlink(missing_ok=True)

    def login(self, interactive, cancel):
        reason = registration()
        if reason:
            raise LoginError(reason)
        if not interactive and not self.path.is_file():
            raise LoginError('需要登录')
        import msal, win32crypt
        cache = msal.SerializableTokenCache()
        if not interactive:
            try:
                blob = win32crypt.CryptUnprotectData(self.path.read_bytes(), None, None, None, 1)[1]
                cache.deserialize(blob.decode())
            except Exception:
                raise LoginError('需要重新登录') from None
        if cancel.is_set() or not all(self.gate(h) for h in sorted(AUTH_HOSTS)):
            raise LoginError('认证网络受限')
        # 交互回调由 MSAL 自己关闭；取消后禁止继续兑换授权码或刷新令牌。
        with _http(lambda host: not cancel.is_set() and self.gate(host)) as http:
            client = msal.PublicClientApplication(CLIENT_ID, authority='https://login.microsoftonline.com/consumers',
                token_cache=cache, http_client=http, instance_discovery=False, enable_pii_log=False)
            if cancel.is_set():
                raise LoginError('已取消')
            if interactive:
                # MSAL 生成 PKCE、state 并在 localhost 临时端口校验回调。
                result = client.acquire_token_interactive(scopes=SCOPES, prompt='select_account', timeout=120)
            else:
                users = client.get_accounts()
                if len(users) != 1:
                    raise LoginError('需要登录')
                result = client.acquire_token_silent_with_error(SCOPES, users[0], force_refresh=True)
            if not result or 'access_token' not in result:
                if not interactive and result and result.get('error') in ('invalid_grant', 'interaction_required'):
                    self.clear()
                raise LoginError('登录已取消或未获授权' if interactive else '需要重新登录')
            if cancel.is_set():
                raise LoginError('已取消')
            profile = exchange(http, result['access_token'])
        if cancel.is_set():
            raise LoginError('已取消')
        encrypted = win32crypt.CryptProtectData(cache.serialize().encode(), 'OIT Minecraft', None, None, None, 1)
        tmp = self.path.with_suffix('.new')
        tmp.unlink(missing_ok=True)
        try:
            with tmp.open('xb') as f:
                f.write(encrypted)
            if cancel.is_set():
                raise LoginError('已取消')
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
        return profile
