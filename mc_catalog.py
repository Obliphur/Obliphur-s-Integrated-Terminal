"""只接受随 OIT 审定的本地清单。游戏内容由用户从原站获取，不信任实例里的启动参数。"""
from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import io
import json
import os
import platform
import re
import struct
import zipfile

from mc_resources import Install, ResourceError, _rel

HOSTS = frozenset({'piston-data.mojang.com', 'piston-meta.mojang.com', 'libraries.minecraft.net',
                   'resources.download.minecraft.net', 'maven.fabricmc.net', 'piston-data.mojang.com'})
BRIDGE = 'oit-bridge-1.0.0.jar'
# 受管运行组的待审定坐标；不从开发者私人实例推断版本或摘要。
API_VERSION = '0.116.1+1.21.1'
API_COORD = 'net.fabricmc.fabric-api:fabric-api:' + API_VERSION
API_PATH = 'mods/fabric-api-' + API_VERSION + '.jar'
API_URL = 'https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/' + API_VERSION + '/' + API_PATH.split('/')[1]
# 固定版本的运行时依赖闭包只固定坐标；摘要以独立审定的输入为准。
LOADER_COORDS = frozenset({
    'net.fabricmc:fabric-loader:0.16.10', 'net.fabricmc:intermediary:1.21.1',
    'net.fabricmc:sponge-mixin:0.15.4+mixin.0.8.7',
    'org.ow2.asm:asm:9.7.1', 'org.ow2.asm:asm-analysis:9.7.1', 'org.ow2.asm:asm-commons:9.7.1',
    'org.ow2.asm:asm-tree:9.7.1', 'org.ow2.asm:asm-util:9.7.1',
})


def _maven_jar(coord):
    group, artifact, version = coord.split(':')
    return f"{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}.jar"


BASE = Path(__file__).resolve().parent
# 仅在核对全量锁和桥构建产物后，由维护者随代码固定；禁止从用户目录引入指纹。
LOCK_SHA256 = ''


class Missing(Exception):
    pass


def _local(p):
    if p.is_symlink() or p.resolve() != p or ';' in str(p):
        raise Missing('受管目录不能重定向或包含分号')
    return p


def _verified_bridge(path, reviewed_sha256):
    """先核对独立提供的摘要，再检查当前正式 remapJar 的归档契约。"""
    if path.name != BRIDGE or not isinstance(reviewed_sha256, str) or not re.fullmatch('[0-9a-f]{64}', reviewed_sha256):
        raise Missing('需要正式桥文件名与独立审定的 SHA-256')
    try:
        raw = _local(path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != reviewed_sha256:
            raise Missing('桥组件校验不符')
        with zipfile.ZipFile(io.BytesIO(raw)) as jar:
            names = jar.namelist()
            if len(set(names)) != len(names):
                raise Missing('桥归档含重复条目')
            meta = json.loads(jar.read('fabric.mod.json'))
            if (not isinstance(meta, dict) or type(meta.get('schemaVersion')) is not int
                    or meta['schemaVersion'] != 1 or meta.get('id') != 'oit_bridge'
                    or meta.get('version') != '1.0.0' or meta.get('environment') != 'client'
                    or meta.get('depends') != {'fabricloader': '=0.16.10', 'minecraft': '=1.21.1', 'java': '>=21'}
                    or meta.get('mixins') != ['oit-bridge.mixins.json']):
                raise Missing('桥版本或依赖与受管实例不符')
            cfg = json.loads(jar.read('oit-bridge.mixins.json'))
            hooks = {'WindowMixin', 'ClientMixin', 'MouseMixin', 'KeyboardMixin', 'ServerMixin'}
            refmap = 'oit-bridge-refmap.json'
            if (not isinstance(cfg, dict) or cfg.get('required') is not True
                    or cfg.get('package') != 'oit.bridge.mixin' or cfg.get('refmap') != refmap
                    or cfg.get('compatibilityLevel') != 'JAVA_21' or cfg.get('minVersion') != '0.8'
                    or cfg.get('injectors') != {'defaultRequire': 1}
                    or not isinstance(cfg.get('client'), list) or len(cfg['client']) != len(hooks)
                    or set(cfg['client']) != hooks):
                raise Missing('桥钩子配置不符合正式构建')
            mapping = json.loads(jar.read(refmap))
            if (not isinstance(mapping, dict) or not isinstance(mapping.get('mappings'), dict)
                    or not any(isinstance(v, dict) and v for v in mapping['mappings'].values())):
                raise Missing('桥缺少有效的正式映射')
            classes = ['Bootstrap', 'Managed', 'Protocol', 'VoidSave'] + ['mixin/' + name for name in sorted(hooks)]
            for name in classes:
                data = jar.read('oit/bridge/' + name + '.class')
                if len(data) <= 8 or data[:8] != b'\xca\xfe\xba\xbe\x00\x00\x00\x41':
                    raise Missing('桥类不符合 Java 21 构建格式')
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        raise Missing('桥归档缺失或格式无效') from exc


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
    groups = dict(runtime=[lock['java']] + lock['runtime'], mods=mods,
                  libraries=lock['libraries'], assets=lock['assets'], natives=lock['natives'])
    paths = set()
    for section, entries in groups.items():
        for item in entries:
            path = item['path']
            uri = urlsplit(item['url'])
            if (item.get('required') is not True or type(item.get('size')) is not int or item['size'] < 0
                    or not re.fullmatch('[0-9a-f]{64}', item.get('sha256', '') or '')):
                raise Missing('资源锁必需项的大小或摘要无效')
            try:
                canonical = _rel(path).as_posix()
            except ResourceError as exc:
                raise Missing('资源锁路径不合法') from exc
            if (path != canonical or not path.startswith(section + '/') or path.casefold() in paths
                    or not re.fullmatch(r'[A-Za-z0-9_./+@-]+', path)
                    or uri.scheme != 'https' or uri.hostname not in HOSTS or uri.port not in (443, None)
                    or uri.username is not None or uri.query or uri.fragment):
                raise Missing('资源锁路径或来源不合法')
            paths.add(path.casefold())
    loader_jars = {(item['path'], item.get('component')) for item in lock['libraries']
                   if not item.get('extract_natives')}
    if any(('libraries/' + _maven_jar(coord), coord) not in loader_jars for coord in LOADER_COORDS):
        raise Missing('资源锁缺少 Loader 依赖')
    required = {'runtime/bin/server/jvm.dll', 'runtime/lib/modules', 'libraries/client-1.21.1.jar',
                lock['asset_index']}
    if (not required <= paths or not re.fullmatch(r'assets/indexes/[0-9]+\.json', lock['asset_index'])
            or not lock['natives'] or not any(p.startswith('assets/objects/') for p in paths)):
        raise Missing('资源锁不完整')
    return lock


def catalog(root, gate):
    if os.name != 'nt' or platform.machine().lower() not in ('amd64', 'x86_64') or struct.calcsize('P') != 8:
        raise Missing('需要 Windows x64 运行环境')
    if not LOCK_SHA256:
        raise Missing('待准备 · 尚无已核验的 1.21.1 资源锁与桥组件')
    try:
        lock = _validated(_local(BASE / 'mc_manifest.lock.json').read_bytes(), LOCK_SHA256)
        _verified_bridge(BASE / BRIDGE, lock['bridge_sha256'])
    except (OSError, KeyError, TypeError, ValueError):
        raise Missing('受管组件缺失或锁无效') from None
    # 新锁独占目录；新版本失败不修改旧版本和账号存档。
    bucket = _local(_local(root) / 'versions' / LOCK_SHA256[:20])
    return Install(bucket, lock, lambda h: h in HOSTS and gate(h))


def command(files, root, account):
    if not re.fullmatch('[0-9a-f]{32}', account):
        raise Missing('档案无效')
    if not LOCK_SHA256:
        raise Missing('待准备 · 尚无已核验的 1.21.1 资源锁与桥组件')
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
    _verified_bridge(Path(bridge), lock['bridge_sha256'])
    if files.get('mods') != [str(api)] or hashlib.sha256(api.read_bytes()).hexdigest() != lock['mods'][0]['sha256']:
        raise Missing('受管模组校验不符')
    cp = os.pathsep.join([bridge] + files['classpath'])
    args = [files['java'], '-Xmx2G', '-Djava.library.path=' + files['natives'],
            '-Dfabric.addMods=' + os.pathsep.join([bridge, str(api)]), '-cp', cp, 'oit.bridge.Bootstrap',
            '--gameDir', str(game), '--assetsDir', files['assets'], '--assetIndex', Path(files['index']).stem,
            '--version', '1.21.1']
    return args, game
