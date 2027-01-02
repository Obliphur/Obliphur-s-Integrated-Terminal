"""维护者离线制锁与 Fabric 依赖预检；不联网、不激活。"""
from pathlib import Path
import argparse
import hashlib
import io
import json
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mc_catalog import (API_COORD, API_PATH, API_URL, API_VERSION, BRIDGE, LOADER_COORDS,
                        Missing, _maven_jar, _validated, _verified_bridge)
from mc_resources import Install, ResourceError, _rel


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inside(root, name):
    try:
        rel = _rel(name)
    except ResourceError as exc:
        raise ValueError('审计输入路径无效：' + name) from exc
    require(name == rel.as_posix(), '审计输入路径不规范：' + name)
    path = root.joinpath(*rel.parts)
    require(path.resolve() == path and root in path.parents and path.is_file(), '缺少审计输入或出现链接：' + name)
    return path


def hashes(path):
    a, b = hashlib.sha256(), hashlib.sha1()
    with path.open('rb') as file:
        for chunk in iter(lambda:file.read(1024*1024), b''):
            a.update(chunk)
            b.update(chunk)
    return a.hexdigest(), b.hexdigest()


def windows(item):
    # Mojang 规则按顺序应用；存在规则时默认拒绝，最后一条匹配规则胜出。
    allowed = 'rules' not in item
    for rule in item.get('rules', []):
        os_rule = rule.get('os', {})
        if os_rule.get('name', 'windows') != 'windows' or os_rule.get('arch', 'amd64') not in ('x86_64', 'amd64'):
            continue
        require(rule.get('action') in ('allow', 'disallow') and not rule.get('features')
                and not (set(rule) - {'action', 'os', 'features'})
                and not (set(os_rule) - {'name', 'arch'}), '平台条件需人工审定')
        allowed = rule['action'] == 'allow'
    return allowed


FABRIC_METADATA_NAMES = ('fabric', 'fabric-sha256')
METADATA_NAMES = ('version', 'runtime', *FABRIC_METADATA_NAMES)
FABRIC_PREFLIGHT = 'fabric-preflight'


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'JSON 键重复：' + key)
        result[key] = value
    return result


def _check_api(path):
    try:
        with zipfile.ZipFile(path) as jar:
            names = jar.namelist()
            require(len(set(names)) == len(names), 'API 归档含重复条目')
            info = json.loads(jar.read('fabric.mod.json'), object_pairs_hook=_unique_keys)
            require(isinstance(info, dict) and info.get('id') == 'fabric-api'
                    and info.get('version') == API_VERSION, 'API 标识或版本不符')
            refs = info.get('jars')
            require(isinstance(refs, list) and refs, 'API 内嵌依赖不完整')
            seen = set()
            for ref in refs:
                name = ref.get('file') if isinstance(ref, dict) else None
                require(isinstance(name, str) and name.startswith('META-INF/jars/') and name.endswith('.jar')
                        and all(p not in ('', '.', '..') for p in name.split('/')) and '\\' not in name
                        and name not in seen and name in names, 'API 内嵌依赖缺失或引用无效')
                seen.add(name)
                with zipfile.ZipFile(io.BytesIO(jar.read(name))) as nested:
                    require(nested.namelist().count('fabric.mod.json') == 1,
                            'API 内嵌依赖缺少唯一模组描述：' + name)
                    mod = json.loads(nested.read('fabric.mod.json'), object_pairs_hook=_unique_keys)
                    require(isinstance(mod, dict) and isinstance(mod.get('id'), str) and mod['id'],
                            'API 内嵌依赖缺少模组标识：' + name)
            require(seen == {n for n in names if n.startswith('META-INF/jars/') and n.endswith('.jar')},
                    'API 含未声明的内嵌依赖')
            return tuple(sorted(seen))
    except (KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError('API 或其内嵌依赖归档无效') from exc


def _metadata(source, name, digest):
    require(isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest),
            '缺少独立审定的元数据 SHA-256：' + name)
    raw = inside(source, name+'.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, '元数据审定摘要不符：' + name)
    return json.loads(raw, object_pairs_hook=_unique_keys)


def _cache_item(cache, path, entry, component):
    require('sha1' in entry or 'sha256' in entry, '缺少审定或官方摘要：' + path)
    file = inside(cache, path)
    size = file.stat().st_size
    if 'size' in entry:
        require(type(entry['size']) is int and size == entry['size'], '声明大小不符：' + path)
    sha, official = hashes(file)
    if 'sha1' in entry:
        require(official == entry['sha1'] and 'size' in entry, '官方摘要或大小不符：' + path)
    if 'sha256' in entry:
        require(sha == entry['sha256'], '审定摘要不符：' + path)
    return file, dict(path=path, url=entry['url'], size=size, sha256=sha, component=component, required=True)


def _fabric_items(cache, fabric, hashes_fabric):
    require(isinstance(hashes_fabric, dict) and set(hashes_fabric) == LOADER_COORDS | {API_COORD},
            'Fabric 摘要表与固定依赖集合不一致')
    for coord, digest in hashes_fabric.items():
        require(isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest),
                '缺少审定的 Fabric 依赖摘要：' + coord)
    require(isinstance(fabric, dict) and fabric.get('id') == 'fabric-loader-0.16.10-1.21.1' and
            fabric.get('mainClass') == 'net.fabricmc.loader.impl.launch.knot.KnotClient', 'Loader 不符')
    libraries = fabric.get('libraries')
    require(isinstance(libraries, list), 'Loader profile 缺少依赖列表')
    modules, items = {}, []
    for lib in libraries:
        require(isinstance(lib, dict), 'Loader 依赖条目无效')
        if not windows(lib):
            continue
        coord = lib.get('name')
        require(isinstance(coord, str) and re.fullmatch(r'[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.+-]+', coord),
                'Loader 依赖坐标无效')
        require(coord in LOADER_COORDS and lib.get('url') == 'https://maven.fabricmc.net/',
                'Loader 依赖坐标或来源未获准：' + coord)
        module = tuple(coord.split(':')[:2])
        require(module not in modules, 'Loader 依赖坐标重复：' + coord)
        modules[module] = coord
        digest = hashes_fabric[coord]
        if 'sha256' in lib:
            require(lib['sha256'] == digest, 'Loader profile 与审定摘要不符：' + coord)
        rel = _maven_jar(coord)
        url = lib['url'] + rel
        entry = dict(url=url, sha256=digest)
        if 'size' in lib:
            entry['size'] = lib['size']
        _, item = _cache_item(cache, 'libraries/' + rel, entry, coord)
        items.append(item)
    missing = LOADER_COORDS.difference(modules.values())
    require(not missing, 'Loader profile 缺少必需依赖：' + ', '.join(sorted(missing)))
    api, item = _cache_item(cache, API_PATH, dict(url=API_URL, sha256=hashes_fabric[API_COORD]), API_COORD)
    items.append(item)
    return modules, items, _check_api(api)


def _cache_dir(source):
    cache = source / 'cache'
    require(cache.is_dir() and cache.resolve() == cache, '缓存目录无效')
    return cache


def preflight_fabric(source, *, reviewed_metadata_sha256):
    """只读验证两份审定元数据及固定 Fabric 依赖；不制锁。"""
    require(isinstance(reviewed_metadata_sha256, dict)
            and set(reviewed_metadata_sha256) == set(FABRIC_METADATA_NAMES),
            '必须提供两份独立审定的 Fabric 元数据 SHA-256')
    cache = _cache_dir(source)
    fabric, sums = (_metadata(source, k, reviewed_metadata_sha256[k]) for k in FABRIC_METADATA_NAMES)
    _, items, nested = _fabric_items(cache, fabric, sums)
    return items, nested


def build(source, cache, bridge, *, reviewed_bridge_sha256, reviewed_metadata_sha256):
    require(bridge == source / BRIDGE, '正式桥必须位于审计目录且使用正式文件名')
    try:
        _verified_bridge(bridge, reviewed_bridge_sha256)
    except Missing as exc:
        raise ValueError(str(exc)) from exc

    require(isinstance(reviewed_metadata_sha256, dict) and set(reviewed_metadata_sha256) == set(METADATA_NAMES),
            '必须提供四份独立审定的元数据 SHA-256')
    game, runtime, fabric, hashes_fabric = (_metadata(source, k, reviewed_metadata_sha256[k]) for k in METADATA_NAMES)
    require(game['id']=='1.21.1' and game['javaVersion']['majorVersion']==21
            and game['javaVersion'].get('component') == 'java-runtime-delta', '游戏或运行时版本不符')
    lock = dict(version=1,minecraft='1.21.1',java_major=21,platform='windows-x64',loader='0.16.10',
                bridge_sha256=reviewed_bridge_sha256,libraries=[],runtime=[],natives=[],assets=[],mods=[])
    seen = {}

    def add(item):
        path = item['path']
        key = path.casefold()
        if key in seen:
            require(seen[key]==item,'清单路径冲突：'+path)
            return
        seen[key] = item
        if path=='runtime/bin/javaw.exe':
            lock['java']=item
        else:
            lock[path.split('/')[0]].append(item)

    def put(path, entry, component):
        file, item = _cache_item(cache, path, entry, component)
        add(item)
        return file

    for name, rec in sorted(runtime['files'].items()):
        if rec['type']=='directory':
            continue
        require(rec['type']=='file','不支持运行时链接')
        put('runtime/'+name,rec['downloads']['raw'],'java21')
    modules, items, _ = _fabric_items(cache, fabric, hashes_fabric)
    for item in items:
        add(item)
    for lib in game['libraries']:
        if not windows(lib):
            continue
        parts = lib['name'].split(':')
        if len(parts) == 3 and tuple(parts[:2]) in modules:
            continue
        classifier = parts[3] if len(parts) > 3 else ''
        # 1.21.1 用带 classifier 的 artifact；natives-windows 是默认 x64，
        # 即使其他架构也声明 os.name=windows，也不能将其解压到 x64 的目录。
        if classifier.startswith('natives-') and classifier != 'natives-windows':
            continue
        section = 'natives/' if classifier == 'natives-windows' else 'libraries/'
        a = lib['downloads']['artifact']
        require(a['path'] == _maven_jar(lib['name']) and a['url'] == 'https://libraries.minecraft.net/' + a['path'],
                '游戏运行库坐标、路径或来源不一致')
        put(section + a['path'], a, lib['name'])
    put('libraries/client-1.21.1.jar', game['downloads']['client'],'minecraft:1.21.1')
    idx = game['assetIndex']
    lock['asset_index']='assets/indexes/'+idx['id']+'.json'
    index = put(lock['asset_index'],idx,'index:'+idx['id'])
    objects = json.loads(index.read_bytes(), object_pairs_hook=_unique_keys)['objects']
    require(isinstance(objects, dict) and objects, '资源索引没有对象')
    unique = {}
    for obj in objects.values():
        key = obj['hash']
        require(re.fullmatch('[a-f0-9]{40}',key) and unique.setdefault(key,obj['size'])==obj['size'],'对象摘要无效')
    for key, size in sorted(unique.items()):
        rel = key[:2]+'/'+key
        put('assets/objects/'+rel,dict(url='https://resources.download.minecraft.net/'+rel,
                                        sha1=key,size=size),'asset:'+key)
    require(any(x['component'].startswith('org.lwjgl:lwjgl:') for x in lock['natives']), '缺少 x64 原生库')
    raw = json.dumps(lock,sort_keys=True,separators=(',',':')).encode('utf8')+b'\n'
    digest = hashlib.sha256(raw).hexdigest()
    try:
        Install(cache, _validated(raw, digest), lambda _: False)
    except (Missing, ResourceError) as exc:
        raise ValueError(str(exc)) from exc
    return raw,digest


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == [FABRIC_PREFLIGHT]:
        p = argparse.ArgumentParser(prog=f'{Path(sys.argv[0]).name} {FABRIC_PREFLIGHT}',
                                    description='只读预检 Fabric 依赖；不需要游戏或桥，不生成或启用锁。')
        p.add_argument('audit', type=Path, help='专用审计目录，内含 fabric.json、fabric-sha256.json 和 cache/')
        p.add_argument('--reviewed-metadata-sha256', nargs=2, required=True, metavar=('FABRIC', 'FABRIC_SUMS'),
                       help='分别由独立审查确认的原文 SHA-256；不得用待验件现场自签')
        args = p.parse_args(argv[1:])
        try:
            items, nested = preflight_fabric(args.audit.resolve(strict=True),
                reviewed_metadata_sha256=dict(zip(FABRIC_METADATA_NAMES, args.reviewed_metadata_sha256)))
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            p.exit(1, f'Fabric 预检失败：{exc}\n')
        for item in items:
            print(f"{item['component']}  cache/{item['path']}  {item['url']}  {item['size']} 字节  SHA-256 {item['sha256']}")
        for name in nested:
            print('Fabric API 内嵌依赖：', name)
        print(f'Fabric 预检通过：{len(items)} 件缓存；未生成或启用锁。')
        return

    p = argparse.ArgumentParser(description=__doc__,
                                epilog=f'仅预检 Fabric：%(prog)s {FABRIC_PREFLIGHT} --help')
    p.add_argument('audit',type=Path,help='专用审计目录，内含四份元数据、cache/ 与正式桥 jar')
    p.add_argument('--reviewed-bridge-sha256', required=True,
                   help='由独立构建审查确认的正式 remapJar SHA-256；不得用待审查输入自行计算代替')
    p.add_argument('--reviewed-metadata-sha256', nargs=4, required=True,
                   metavar=('VERSION', 'RUNTIME', 'FABRIC', 'FABRIC_SUMS'),
                   help='四份独立审定的元数据 SHA-256，依次为 version、runtime、fabric、fabric-sha256；不得现场自签')
    args = p.parse_args(argv)
    source = args.audit.resolve(strict=True)
    cache = _cache_dir(source)
    raw,digest = build(source,cache,source / BRIDGE, reviewed_bridge_sha256=args.reviewed_bridge_sha256,
                       reviewed_metadata_sha256=dict(zip(METADATA_NAMES, args.reviewed_metadata_sha256)))
    with (source/'mc_manifest.candidate.json').open('xb') as out:
        out.write(raw)
    print('候选 SHA-256（尚未启用）：',digest)


if __name__=='__main__':
    main()
