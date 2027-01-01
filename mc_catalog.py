"""只接受随 OIT 审定的本地清单。游戏内容由用户从原站获取，不信任实例里的启动参数。"""
from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import json
import os
import platform
import re
import struct

from mc_resources import Install

HOSTS = frozenset({'piston-data.mojang.com', 'piston-meta.mojang.com', 'libraries.minecraft.net',
                   'resources.download.minecraft.net', 'maven.fabricmc.net', 'piston-data.mojang.com'})
BRIDGE = 'oit-bridge-1.0.0.jar'
# 受管运行组的待审定坐标；不从开发者私人实例推断版本或摘要。
API_VERSION = '0.116.1+1.21.1'
API_COORD = 'net.fabricmc.fabric-api:fabric-api:' + API_VERSION
API_PATH = 'mods/fabric-api-' + API_VERSION + '.jar'
API_URL = 'https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/' + API_VERSION + '/' + API_PATH.split('/')[1]
BASE = Path(__file__).resolve().parent
# 仅在核对全量锁和桥构建产物后，由维护者随代码固定；禁止从用户目录引入指纹。
LOCK_SHA256 = ''


class Missing(Exception):
    pass


def _local(p):
    if p.is_symlink() or p.resolve() != p or ';' in str(p):
        raise Missing('受管目录不能重定向或包含分号')
    return p


def _validated(raw, digest):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise Missing('资源锁摘要不符')
    lock = json.loads(raw)
    if (lock.get('minecraft'), lock.get('loader'), lock.get('java_major'), lock.get('platform')) != (
            '1.21.1', '0.16.10', 21, 'windows-x64'):
        raise Missing('受管组件版本不符')
    if lock['java']['path'] != 'runtime/bin/javaw.exe' or not re.fullmatch('[0-9a-f]{64}', lock['bridge_sha256']):
        raise Missing('运行环境或桥摘要无效')
    mods = lock.get('mods')
    if not isinstance(mods, list) or len(mods) != 1 or not isinstance(mods[0], dict):
        raise Missing('缺少审定的 Fabric API')
    api = mods[0]
    if (api.get('component') != API_COORD or api.get('path') != API_PATH or api.get('url') != API_URL
            or api.get('required') is not True or not re.fullmatch('[0-9a-f]{64}', api.get('sha256', ''))):
        raise Missing('Fabric API 版本或来源不符')
    entries = [lock['java']] + mods + sum((lock[k] for k in ('runtime', 'libraries', 'assets', 'natives')), [])
    paths = set()
    for item in entries:
        p = item['path'].casefold()
        uri = urlsplit(item['url'])
        if (p in paths or not re.fullmatch(r'[a-z0-9_./+@-]+', p) or any(i.endswith('.') for i in p.split('/'))
                or uri.scheme != 'https' or uri.hostname not in HOSTS or uri.port not in (443, None)
                or uri.username is not None or uri.query or uri.fragment):
            raise Missing('资源锁路径或来源不合法')
        paths.add(p)
    required = {'runtime/bin/server/jvm.dll','runtime/lib/modules','libraries/client-1.21.1.jar',
                lock['asset_index'], 'libraries/net/fabricmc/fabric-loader/0.16.10/fabric-loader-0.16.10.jar',
                'libraries/net/fabricmc/intermediary/1.21.1/intermediary-1.21.1.jar'}
    if not required <= paths or not re.fullmatch(r'assets/indexes/\d+\.json', lock['asset_index']):
        raise Missing('资源锁不完整')
    return lock


def catalog(root, gate):
    if os.name != 'nt' or platform.machine().lower() not in ('amd64', 'x86_64') or struct.calcsize('P') != 8:
        raise Missing('需要 Windows x64 运行环境')
    if not LOCK_SHA256:
        raise Missing('待准备 · 尚无已核验的 1.21.1 资源锁与桥组件')
    try:
        lock = _validated(_local(BASE / 'mc_manifest.lock.json').read_bytes(), LOCK_SHA256)
        bridge = _local(BASE / BRIDGE)
        if hashlib.sha256(bridge.read_bytes()).hexdigest() != lock['bridge_sha256']:
            raise Missing('桥组件校验不符')
    except (OSError, KeyError, TypeError, ValueError):
        raise Missing('受管组件缺失或锁无效') from None
    # 新锁独占目录；新版本失败不修改旧版本和账号存档。
    bucket = _local(_local(root) / 'versions' / LOCK_SHA256[:20])
    return Install(bucket, lock, lambda h: h in HOSTS and gate(h))


def command(files, root, account):
    if not re.fullmatch('[0-9a-f]{32}', account):
        raise Missing('档案无效')
    game = _local(_local(root) / 'profiles' / account)
    game.mkdir(parents=True, exist_ok=True)
    mods = _local(game / 'mods')
    mods.mkdir(exist_ok=True)
    if any(mods.iterdir()):
        raise Missing('受管实例存在额外模组，请保留存档并检查环境')
    for folder, dirs, names in os.walk(game):
        for name in dirs + names:
            _local(Path(folder) / name)
    bridge = str(_local(BASE / BRIDGE))
    # 模组目录始终为空，只传递审定清单中的两个文件；启动前再次核验，避免准备后被替换。
    bucket = _local(root / 'versions' / LOCK_SHA256[:20])
    api = _local(bucket / API_PATH)
    lock = _validated(_local(BASE / 'mc_manifest.lock.json').read_bytes(), LOCK_SHA256)
    if (files.get('mods') != [str(api)] or hashlib.sha256(api.read_bytes()).hexdigest() != lock['mods'][0]['sha256']
            or hashlib.sha256(Path(bridge).read_bytes()).hexdigest() != lock['bridge_sha256']):
        raise Missing('受管模组校验不符')
    cp = os.pathsep.join([bridge] + files['classpath'])
    args = [files['java'], '-Xmx2G', '-Djava.library.path=' + files['natives'],
            '-Dfabric.addMods=' + os.pathsep.join([bridge, str(api)]), '-cp', cp, 'oit.bridge.Bootstrap',
            '--gameDir', str(game), '--assetsDir', files['assets'], '--assetIndex', Path(files['index']).stem,
            '--version', '1.21.1']
    return args, game
