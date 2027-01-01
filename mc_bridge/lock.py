"""维护者离线制锁：从已审计的官方元数据和独立构建缓存生成候选；不联网、不激活。"""
from pathlib import Path
from urllib.parse import urlsplit
import argparse
import hashlib
import json
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mc_catalog import API_COORD, API_PATH, API_URL, API_VERSION, BRIDGE, _validated
from mc_resources import Install, _rel


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inside(root, name):
    path = root.joinpath(*_rel(name).parts)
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
    allowed = 'rules' not in item
    for rule in item.get('rules', []):
        os_rule = rule.get('os', {})
        if os_rule.get('name', 'windows') != 'windows' or os_rule.get('arch','x86_64') not in ('x86_64','amd64'):
            continue
        require(not rule.get('features') and not os_rule.get('version'), '平台条件需人工审定')
        allowed = rule['action'] == 'allow'
    return allowed


def build(source, cache, bridge):
    def metadata(name):
        return json.loads(inside(source, name+'.json').read_bytes())
    game, runtime, fabric = (metadata(k) for k in ('version','runtime','fabric'))
    require(game['id']=='1.21.1' and game['javaVersion']['majorVersion']==21, '游戏版本不符')
    require(fabric['id']=='fabric-loader-0.16.10-1.21.1' and
            fabric['mainClass']=='net.fabricmc.loader.impl.launch.knot.KnotClient','Loader 不符')
    with zipfile.ZipFile(bridge) as jar:
        meta = json.loads(jar.read('fabric.mod.json'))
        require(meta.get('id') == 'oit_bridge' and meta.get('version') == '1.0.0'
                and meta.get('environment') == 'client'
                and meta.get('depends') == {'fabricloader': '=0.16.10', 'minecraft': '=1.21.1', 'java': '>=21'}
                and meta.get('mixins') == ['oit-bridge.mixins.json'], '桥版本或依赖与受管实例不符')
        config = json.loads(jar.read('oit-bridge.mixins.json'))
        hooks = {'WindowMixin', 'ClientMixin', 'MouseMixin', 'KeyboardMixin', 'ServerMixin'}
        require(config.get('required') is True and config.get('package') == 'oit.bridge.mixin'
                and config.get('refmap') == 'oit-bridge-refmap.json'
                and set(config.get('client', [])) == hooks, '桥钩子配置不完整')
        required = {'oit/bridge/' + name + '.class' for name in ('Bootstrap', 'Managed', 'Protocol', 'VoidSave')}
        required.update('oit/bridge/mixin/' + name + '.class' for name in hooks)
        required.add('oit-bridge-refmap.json')
        require(len(set(jar.namelist())) == len(jar.namelist()) and required <= set(jar.namelist())
                and all(jar.getinfo(name).file_size for name in required), '桥缺少类或映射，或含重复条目')
    lock = dict(version=1,minecraft='1.21.1',java_major=21,platform='windows-x64',loader='0.16.10',
                bridge_sha256=hashes(bridge)[0],libraries=[],runtime=[],natives=[],assets=[],mods=[])
    seen = {}
    def put(path, entry, component):
        file = inside(cache, path)
        sha, official = hashes(file)
        size = file.stat().st_size
        if 'sha1' in entry:
            require(official==entry['sha1'] and size==entry['size'], '官方摘要或大小不符：'+path)
        else:
            require(sha==entry['sha256'], '审定摘要不符：'+path)
        item = dict(path=path, url=entry['url'],size=size,sha256=sha,component=component,required=True)
        key = path.casefold()
        if key in seen:
            require(seen[key]==item,'清单路径冲突：'+path)
            return file
        seen[key] = item
        if path=='runtime/bin/javaw.exe':
            lock['java']=item
        else:
            lock[path.split('/')[0]].append(item)
        return file
    for name, rec in sorted(runtime['files'].items()):
        if rec['type']=='directory':
            continue
        require(rec['type']=='file','不支持运行时链接')
        put('runtime/'+name,rec['downloads']['raw'],'java21')
    hashes_fabric = metadata('fabric-sha256')
    api = put(API_PATH, dict(url=API_URL, sha256=hashes_fabric[API_COORD]), API_COORD)
    with zipfile.ZipFile(api) as jar:
        names = jar.namelist()
        require(len(set(names)) == len(names) and 'fabric.mod.json' in names, 'API 归档不完整')
        info = json.loads(jar.read('fabric.mod.json'))
        require(info.get('id') == 'fabric-api' and info.get('version') == API_VERSION, 'API 标识或版本不符')
        require(info.get('jars') and all(mod['file'] in names and mod['file'].startswith('META-INF/jars/')
                and '..' not in mod['file'] and mod['file'].endswith('.jar') for mod in info['jars']), 'API 内嵌依赖不完整')
    modules = set()
    for lib in fabric['libraries']:
        if not windows(lib):
            continue
        group, artifact, version = lib['name'].split(':')
        require((group, artifact) not in modules, 'Loader 依赖坐标重复：' + lib['name'])
        modules.add((group,artifact))
        rel = '/'.join([group.replace('.','/'),artifact,version,artifact+'-'+version+'.jar'])
        url = lib.get('url','https://libraries.minecraft.net/').rstrip('/')+'/'+rel
        put('libraries/'+rel,dict(url=url,sha256=hashes_fabric[lib['name']]),lib['name'])
    for lib in game['libraries']:
        if not windows(lib):
            continue
        parts = lib['name'].split(':')
        if len(parts) == 3 and tuple(parts[:2]) in modules:
            continue
        a = lib['downloads']['artifact']
        if len(parts)>3 and parts[3].startswith('natives-'):
            if parts[3] != 'natives-windows':
                continue
            section = 'natives/'
        else:
            section = 'libraries/'
        put(section+a['path'],a,lib['name'])
    put('libraries/client-1.21.1.jar', game['downloads']['client'],'minecraft:1.21.1')
    idx = game['assetIndex']
    lock['asset_index']='assets/indexes/'+idx['id']+'.json'
    index = put(lock['asset_index'],idx,'index:'+idx['id'])
    objects = json.loads(index.read_bytes())['objects']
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
    Install(cache,_validated(raw,digest),lambda _:False)
    return raw,digest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('audit',type=Path,help='专用审计目录，内含四份元数据、cache/ 与正式桥 jar')
    args = p.parse_args()
    source = args.audit.resolve(strict=True)
    cache = source/'cache'
    require(cache.is_dir() and cache.resolve()==cache,'缓存目录无效')
    raw,digest = build(source,cache,inside(source,BRIDGE))
    with (source/'mc_manifest.candidate.json').open('xb') as out:
        out.write(raw)
    print('候选 SHA-256（尚未启用）：',digest)


if __name__=='__main__':
    main()
