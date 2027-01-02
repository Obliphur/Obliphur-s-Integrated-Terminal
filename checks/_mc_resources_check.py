"""M5 受管资源安装器离线自检（不联网，不下载游戏资源）。

覆盖：锁格式/摘要强制/路径防逃逸、inspect 统计、Range 续传与取消、
公网地址与逐跳策略校验、原子安装、原生库解压、launch 启动前校验、Fabric 离线预检。
运行：python checks/_mc_resources_check.py（退出码 0 且输出 … OK）。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import urllib.parse
import zipfile
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tempstore  # noqa: E402
import mc_download  # noqa: E402
import mc_resources  # noqa: E402
from mc_resources import Install, ResourceError, IntegrityError, PolicyDenied  # noqa: E402


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _zip_native() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("windows/x64/liblwjgl.dll", b"native-bytes")
        z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
    return buf.getvalue()


def _expect(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception as e:  # 允许子类
        if isinstance(e, exc):
            return True
        raise AssertionError(f"期望 {exc.__name__}，得到 {type(e).__name__}: {e}")
    raise AssertionError(f"期望抛出 {exc.__name__}")


def test_lock_validation():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        bad_digest = {"version": 1, "java": None, "libraries": [
            {"path": "libraries/a.jar", "url": "https://example.com/a.jar",
             "size": 3, "sha256": "abc"}], "natives": [], "assets": []}
        _expect(lambda: Install(root, bad_digest, lambda h: True), IntegrityError)
        no_sha = {"version": 1, "libraries": [
            {"path": "libraries/a.jar", "url": "https://example.com/a.jar", "size": 3}],
            "natives": [], "assets": []}
        _expect(lambda: Install(root, no_sha, lambda h: True), IntegrityError)
        one = dict(no_sha['libraries'][0], sha256='a'*64)
        _expect(lambda: Install(root, dict(no_sha, libraries=[dict(one, sha256='a'*64+'\n')]), lambda h: True), IntegrityError)
        _expect(lambda: Install(root, dict(no_sha, libraries=[one, dict(one, path='libraries/A.JAR')]), lambda h: True), ResourceError)
        for bad in ("libraries/../escape.jar", "/abs/x.jar", "C:/x.jar", "runtime/a.jar", "libraries/",
                    'libraries/AUX.jar', 'libraries/COM1.dll', 'libraries/x. /y.jar', 'libraries/*.jar'):
            lock = {"version": 1, "libraries": [
                {"path": bad, "url": "https://example.com/x.jar", "size": 1,
                 "sha256": "0" * 64}], "natives": [], "assets": []}
            _expect(lambda: Install(root, lock, lambda h: True), ResourceError)
        _expect(lambda: Install(root, {"version": 2}, lambda h: True), ResourceError)
        _expect(lambda: Install(root, {"version": 1}, "not-callable"), ResourceError)
        lock = {"version": 1, "java": {"path": "runtime/bin/javaw.exe",
                "url": "https://example.com/j.zip", "size": 1, "sha256": "a" * 64},
                "libraries": [], "natives": [], "assets": []}
        Install(root, lock, lambda h: True)
    return "锁校验"


def test_inspect_and_atomic():
    data = b"library-bytes"
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        lock = {"version": 1, "libraries": [
            {"path": "libraries/x.jar", "url": "https://example.com/x.jar",
             "size": len(data), "sha256": _sha(data)}], "natives": [], "assets": []}
        inst = Install(root, lock, lambda h: True)
        state = inst.inspect()
        assert state["installed_bytes"] == 0 and state["remaining_bytes"] == len(data)
        assert state["ready"] is False
        (root / "libraries").mkdir(parents=True)
        (root / "libraries" / "x.jar").write_bytes(b"tampered!!!!!")
        assert inst.inspect()["ready"] is False
        (root / "libraries" / "x.jar").write_bytes(data)
        assert inst.inspect()["ready"] is True
        # 目标为目录时不得覆盖写入
        dest_dir = root / "libraries" / "d.jar"
        lock2 = {"version": 1, "libraries": [
            {"path": "libraries/d.jar", "url": "https://example.com/d.jar",
             "size": len(data), "sha256": _sha(data)}], "natives": [], "assets": []}
        inst2 = Install(root, lock2, lambda h: True)
        dest_dir.mkdir()
        assert inst2.inspect()["ready"] is False
        # 目标为目录时，原子替换必须失败且不得破坏现有目录
        part = root / "libraries" / ("d.jar.part")
        part.write_bytes(data)
        _expect(lambda: os.replace(part, dest_dir), OSError)
        assert dest_dir.is_dir()
        part.unlink()
    return "统计与原子安装"


def test_policy_and_public_ip():
    assert mc_download._is_public_ip("8.8.8.8") is True
    for bad in ("127.0.0.1", "10.0.0.1", "192.168.1.1", "172.16.0.1", "169.254.1.1",
                "::1", "fe80::1", "fc00::1", "0.0.0.0", "224.0.0.1", "::ffff:127.0.0.1"):
        assert mc_download._is_public_ip(bad) is False, bad
    with tempfile.TemporaryDirectory() as td:
        seen = []
        def gate(host):
            seen.append(host)
            return host == "good.example"
        dl = mc_download.Downloader(gate, td)
        for url in ("http://good.example/a", "https://good.example:8443/a",
                    "https://user:pw@good.example/a", "https://bad.example/a",
                    "https://127.0.0.1/a", "ftp://good.example/a"):
            _expect(lambda u=url: dl.check_url(u), mc_download.DownloadPolicyDenied)
        dl.check_url("https://good.example/a")
        assert "good.example" in seen and "bad.example" in seen
        # 替代 DNS，离线验证解析结果同样受公网策略约束。
        with patch.object(mc_download.socket, 'getaddrinfo', return_value=[(0, 0, 0, '', ('127.0.0.1', 443))]):
            _expect(lambda: dl.resolve('good.example'), mc_download.DownloadPolicyDenied)
    return "策略与公网校验"


def test_resume_and_cancel():
    payload = bytes(range(256)) * 400
    sha = _sha(payload)
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        dl = mc_download.Downloader(lambda h: True, root)
        dest = root / "libraries" / "big.jar"
        part = dest.with_name(dest.name + ".part")
        dest.parent.mkdir(parents=True)
        part.write_bytes(payload[:1000])
        calls = []
        class FakeResp:
            status = 206
            def __init__(self, start):
                self.start = start
            def getheader(self, name):
                if name == "Content-Range":
                    return "bytes %d-%d/%d" % (self.start, len(payload) - 1, len(payload))
                return None
            def read(self, n):
                if self.start >= len(payload):
                    return b""
                chunk = payload[self.start:self.start + n]
                self.start += len(chunk)
                return chunk
        class FakeConn:
            def close(self):
                pass
        def fake_open(url, headers, method="GET"):
            calls.append(dict(headers))
            rng = headers.get("Range")
            start = int(rng.split("=")[1].split("-")[0]) if rng else 0
            response = FakeResp(start)
            response.status = 206 if rng else 200
            return FakeConn(), response, None
        dl._open = fake_open
        dl.fetch("https://good.example/big.jar", dest, len(payload), sha, threading.Event())
        assert calls and calls[0].get("Range") == "bytes=1000-", calls
        assert dest.read_bytes() == payload
        assert not part.exists()
        # 摘要不符必须拒绝且不留目标文件
        bad = root / "libraries" / "bad.jar"
        with patch.object(mc_download, 'MAX_ATTEMPTS', 1):
            _expect(lambda: dl.fetch("https://good.example/bad.jar", bad, len(payload), "0" * 64,
                                     threading.Event()), mc_download.DownloadIntegrityError)
        assert not bad.exists()
        # 取消：预先置位
        cancel = threading.Event()
        cancel.set()
        _expect(lambda: dl.fetch("https://good.example/c.jar", root / "libraries" / "c.jar",
                                 len(payload), sha, cancel), mc_download.DownloadError)
        # 取消：流中置位
        cancel2 = threading.Event()
        class Cancelling(FakeResp):
            status = 200

            def read(self, n):
                cancel2.set()
                return FakeResp.read(self, n)
        dl._open = lambda url, headers, method="GET": (FakeConn(), Cancelling(0), None)
        _expect(lambda: dl.fetch("https://good.example/d.jar", root / "libraries" / "d.jar",
                                 len(payload), sha, cancel2), mc_download.DownloadError)
        assert not (root / 'libraries' / 'd.jar').exists()
        assert (root / 'libraries' / 'd.jar.part').read_bytes() == b''
        # 已建连后撤销策略也必须停止，恢复时只补未写入部分。
        dl._open = fake_open
        target = root / 'libraries' / 'policy.jar'
        allowed = [True]
        dl.gate = lambda host: allowed[0]
        _expect(lambda: dl.fetch('https://good.example/policy.jar', target, len(payload), sha,
                                 threading.Event(), lambda *_: allowed.clear() if False else allowed.__setitem__(0,False)),
                mc_download.DownloadPolicyDenied)
        partial = target.with_suffix('.jar.part')
        assert not target.exists() and partial.read_bytes() == payload[:mc_download.CHUNK]
        allowed[0] = True
        dl.fetch('https://good.example/policy.jar', target, len(payload), sha, threading.Event())
        assert calls[-1]['Range'] == f'bytes={mc_download.CHUNK}-' and target.read_bytes() == payload
    return "续传与取消"


def test_repair_interrupted_transfer():
    url = 'https://good.example/repair.jar'
    data = b'a' * mc_download.CHUNK + b'b' * 13
    entry = dict(path='libraries/repair.jar', url=url, size=len(data), sha256=_sha(data))
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inst = Install(root, dict(version=1, libraries=[entry]), lambda host: True)
        dest = inst.root / entry['path']
        part = dest.with_suffix('.jar.part')
        calls = []
        closed = []

        class Response(io.BytesIO):
            status = 200

            def read(self, n):
                if len(calls) == 1 and self.tell() == mc_download.CHUNK:
                    raise OSError('模拟连接断开')
                return super().read(n)

            def getheader(self, name):
                assert self.status == 206 and name == 'Content-Range'
                return f'bytes {mc_download.CHUNK}-{len(data) - 1}/{len(data)}'

            def close(self):
                if not self.closed:
                    closed.append(self.status)
                super().close()

        def serve(self, request, headers):
            assert request == url
            calls.append(headers.get('Range'))
            if len(calls) == 1:
                resp = Response(data)
            else:
                resp = Response(data[mc_download.CHUNK:])
                resp.status = 206
            return resp, resp, None

        cancel = threading.Event()
        cancel.set()
        _expect(lambda: inst.prepare(cancel, None), ResourceError)
        assert not dest.parent.exists()
        dest.parent.mkdir()
        dest.write_bytes(b'old')
        cancel.clear()
        with patch.object(mc_download.Downloader, '_open', serve), patch.object(mc_download, 'MAX_ATTEMPTS', 1):
            _expect(lambda: inst.prepare(cancel, None), mc_download.DownloadError)
            assert dest.read_bytes() == b'old' and part.read_bytes() == data[:mc_download.CHUNK]
            # 剩余空间只够补尾段，不够重下整个文件，仍能继续修复。
            with patch.object(shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(99, 86, 13)):
                _expect(lambda: inst.prepare(cancel, lambda n, t: cancel.set() if n == t else None), ResourceError)
                assert dest.read_bytes() == b'old' and part.read_bytes() == data
            cancel.clear()
            # 完整分片可直接发布，不再要求额外下载空间。
            with patch.object(shutil, 'disk_usage', side_effect=AssertionError('完整分片无需下载空间')):
                inst.prepare(cancel, None)
        assert calls == [None, f'bytes={mc_download.CHUNK}-'] and closed == [200, 206]
        assert inst.inspect()['ready'] and dest.read_bytes() == data and not part.exists()
    return '修复中断、取消及恢复'


def test_native_transaction():
    data = _zip_native()
    entry = dict(path='natives/lwjgl.jar', url='https://good.example/native.jar', size=len(data), sha256=_sha(data))
    for fail_at in ('read', 'publish', 'invalid'):
        with tempfile.TemporaryDirectory() as td:
            inst = Install(pathlib.Path(td), dict(version=1, natives=[entry]), lambda host: False)
            archive = inst._target(entry['path'])
            archive.parent.mkdir()
            archive.write_bytes(data)
            target = inst.root / 'natives'
            backup = inst.root / 'natives.old'
            tmp = inst.root / 'natives.tmp'
            # 模拟上次在切换间退出，旧目录应恢复；失败不覆盖它。
            backup.mkdir()
            (backup / 'keep.dll').write_bytes(b'old')
            cancel = threading.Event()
            original_read = zipfile.ZipExtFile.read
            original_replace = os.replace

            def read(src, n):
                chunk = original_read(src, n)
                if fail_at == 'read':
                    cancel.set()
                return chunk

            def replace(src, dst):
                if fail_at == 'publish' and src == tmp:
                    raise OSError('模拟发布失败')
                original_replace(src, dst)

            if fail_at == 'invalid':
                with zipfile.ZipFile(archive, 'w') as z:
                    z.writestr('x/lib.dll', b'a')
                    z.writestr('y/LIB.DLL', b'b')
            with patch.object(zipfile.ZipExtFile, 'read', read), patch.object(os, 'replace', replace):
                _expect(lambda: inst._extract_natives(cancel), ResourceError)
            assert (target / 'keep.dll').read_bytes() == b'old' and not backup.exists() and not tmp.exists()
            archive.write_bytes(data)
            cancel.clear()
            inst.prepare(cancel, None)
            assert (target / 'liblwjgl.dll').read_bytes() == b'native-bytes'
            assert not (target / 'keep.dll').exists() and not backup.exists() and not tmp.exists()
    return '原生库取消、回滚及恢复'


def test_prepare_launch_and_natives():
    lib = b"loader-jar"
    native = _zip_native()
    asset = b'{"objects":{}}'
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        lock = {"version": 1, "minecraft": "1.21.4",
                "java": {"path": "runtime/bin/javaw.exe", "url": "https://good.example/j.zip",
                         "size": 4, "sha256": _sha(b"java")},
                "libraries": [{"path": "libraries/loader.jar", "url": "https://good.example/l.jar",
                                "size": len(lib), "sha256": _sha(lib), "extract_natives": False}],
                "natives": [{"path": "natives/lwjgl.jar", "url": "https://good.example/n.jar",
                              "size": len(native), "sha256": _sha(native)}],
                "assets": [{"path": "assets/indexes/17.json", "url": "https://good.example/i.json",
                             "size": len(asset), "sha256": _sha(asset)}],
                "asset_index": "assets/indexes/17.json"}
        files = {}
        files.update({"https://good.example/j.zip": b"java", "https://good.example/l.jar": lib,
                      "https://good.example/n.jar": native, "https://good.example/i.json": asset})
        # 离线：拦截真实网络入口，直接按锁内地址返回本地构造的字节。
        orig_open = mc_download.Downloader._open
        orig_resolve = mc_download.Downloader.resolve

        class FakeResp:
            status = 200

            def __init__(self, body):
                self.body = body
                self.pos = 0

            def getheader(self, name):
                return None

            def read(self, n):
                chunk = self.body[self.pos:self.pos + n]
                self.pos += len(chunk)
                return chunk

        class FakeConn:
            def close(self):
                pass

        mc_download.Downloader.resolve = lambda self, host, port=443: "93.184.216.34"
        mc_download.Downloader._open = lambda self, url, headers, method="GET": (
            FakeConn(), FakeResp(files[url]), urllib.parse.urlsplit(url))
        try:
            inst = Install(root, lock, lambda h: True)
            _expect(lambda: inst.launch(), IntegrityError)
            seen = []
            inst.prepare(threading.Event(), lambda d, t: seen.append((d, t)))
            assert seen and seen[-1][0] == seen[-1][1], seen
            assert inst.inspect()["ready"] is True
            out = inst.launch()
            assert pathlib.Path(out["java"]).is_absolute()
            assert out["classpath"] == [str((root / "libraries" / "loader.jar").resolve())]
            assert out["index"].endswith("17.json") and pathlib.Path(out["assets"]).is_absolute()
            assert (root / "natives" / "liblwjgl.dll").read_bytes() == b"native-bytes"
            assert not (root / "natives" / "META-INF").exists()
            # 篡改后启动必须失败
            (root / "libraries" / "loader.jar").write_bytes(b"broken!!!!")
            _expect(lambda: inst.launch(), IntegrityError)
            marker = root / 'saves' / 'marker'
            marker.parent.mkdir()
            marker.write_bytes(b'keep')
            fetched = []
            def repair_open(self, url, headers, method='GET'):
                fetched.append(url)
                return FakeConn(), FakeResp(files[url]), urllib.parse.urlsplit(url)
            mc_download.Downloader._open = repair_open
            inst.prepare(threading.Event(), None)
            inst.prepare(threading.Event(), None)
            assert fetched == ['https://good.example/l.jar'] and inst.inspect()['ready']
            assert marker.read_bytes() == b'keep'
        finally:
            mc_download.Downloader._open = orig_open
            mc_download.Downloader.resolve = orig_resolve
    return "准备/解压/启动"


def test_launch_asset_closure():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td).resolve()

        def put(path, data, **fields):
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return dict(dict(path=path, url='https://good.example/' + path,
                             size=len(data), sha256=_sha(data), required=True), **fields)

        def asset(data, *, key=None):
            key = key or hashlib.sha1(data).hexdigest()
            rel = key[:2] + '/' + key
            return put('assets/objects/' + rel, data, component='asset:' + key,
                       url='https://resources.download.minecraft.net/' + rel)

        java = put('runtime/bin/javaw.exe', b'java')
        data = b'object'
        key = hashlib.sha1(data).hexdigest()
        obj = asset(data)
        idx = 'assets/indexes/17.json'
        ref = dict(hash=key, size=len(data))
        valid = dict(a=ref, alias=ref)

        def install(locked, *, refs=valid, raw=None):
            index = put(idx, json.dumps(dict(objects=refs)).encode() if raw is None else raw)
            lock = dict(version=1, bridge_sha256='0'*64, java=java, asset_index=idx,
                        assets=[index, *locked])
            return Install(root, lock, lambda _: False)

        inst = install([obj])
        stop = threading.Event()
        stop.set()
        with patch.object(pathlib.Path, 'open', side_effect=AssertionError('取消后不能继续校验')):
            _expect(lambda: inst.launch(stop), ResourceError)
        opened = []
        original_open = pathlib.Path.open

        def record_open(path, *args, **kwargs):
            opened.append(path.relative_to(root).as_posix())
            return original_open(path, *args, **kwargs)

        with patch.object(pathlib.Path, 'open', record_open):
            assert pathlib.Path(inst.launch()['index']) == root / idx
        assert sorted(opened) == sorted([idx, obj['path'], java['path']]), opened

        def reject(locked, **kwargs):
            suspect = install(locked, **kwargs)
            # 每个锁内文件的大小和 SHA-256 本身均匹配，旧校验原本会放行。
            assert suspect.inspect()['ready']
            with patch.object(suspect, '_extract_natives') as extract:
                _expect(suspect.launch, IntegrityError)
                extract.assert_not_called()

        extra_data = b'extra'
        extra_key = hashlib.sha1(extra_data).hexdigest()
        extra = asset(extra_data)
        reject([obj], refs=dict(valid, missing=dict(hash=extra_key, size=len(extra_data))))
        reject([obj, extra])
        reject([obj, put('assets/indexes/18.json', b'{}')])
        reject([obj], refs=dict(a=ref, alias=dict(ref, size=len(data) + 1)))
        reject([obj], refs=dict(a=dict(ref, size=len(data) + 1)))
        reject([obj], refs=dict(a=dict(ref, size=True)))
        reject([obj], refs=dict(a=dict(ref, hash=key.upper())))
        reject([obj], refs={})
        encoded_ref = json.dumps(ref).encode()
        reject([obj], raw=b'{"objects":{"a":' + encoded_ref + b',"a":' + encoded_ref + b'}}')
        _expect(lambda: install([obj, obj]), ResourceError)
        wrong_shard = '00' if key[:2] != '00' else 'ff'
        reject([put('assets/objects/' + wrong_shard + '/' + key, data,
                    url=obj['url'], component=obj['component'])])
        reject([dict(obj, component='asset:' + extra_key)])
        reject([dict(obj, url='https://piston-data.mojang.com/' + key[:2] + '/' + key)])
        reject([dict(obj, url=obj['url'] + '?extra=1')])
        reject([asset(b'forged', key=key)])  # SHA-256 与锁一致，但实际 SHA-1 与名称不符。

        # 旧版包装仍接受只有索引的清单，不要求正式锁的对象闭包。
        legacy_index = put(idx, b'{"objects":{}}')
        legacy = mc_resources.Resources(root, lambda _: False)
        (root / 'mc_manifest.lock.json').write_text(json.dumps(dict(asset_index=idx, items=[
            dict(java, kind='java', path='bin/javaw.exe'), dict(legacy_index, kind='assets')])), 'utf-8')
        assert pathlib.Path(legacy.launch()['index']) == root / idx
    return '正式资源闭包/旧版兼容'


def test_gate_denied():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        calls = []
        def gate(host):
            calls.append(host)
            return False
        lock = {"version": 1, "libraries": [{"path": "libraries/a.jar",
                "url": "https://deny.example/a.jar", "size": 3, "sha256": _sha(b"abc")}],
                "natives": [], "assets": []}
        inst = Install(root, lock, gate)
        _expect(lambda: inst.prepare(threading.Event(), None), PolicyDenied)
        assert calls == ["deny.example"], calls
        assert not (root / "libraries" / "a.jar").exists()
    return "gate 拒绝"


def test_audit():
    # 仅构造结构样本，不执行样本 JAR、DLL 或 Java；从独立审计缓存模拟原站返回。
    from mc_bridge import lock as audit
    import mc_catalog as cat
    with tempfile.TemporaryDirectory() as td:
        base = pathlib.Path(td).resolve()
        cache = base / 'cache'
        bodies = {}
        def put(rel, data, origin='https://piston-data.mojang.com/'):
            target = cache / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            url = origin + rel
            bodies[url] = data
            return dict(url=url, size=len(data), sha1=hashlib.sha1(data).hexdigest())
        reviewed_metadata = {}
        def meta(key, value):
            raw = json.dumps(value).encode('utf8')
            (base / (key+'.json')).write_bytes(raw)
            if key in audit.METADATA_NAMES:
                reviewed_metadata[key] = _sha(raw)  # 模拟独立审定；只用于合成样本
        resources = ROOT / 'mc_bridge/src/main/resources'
        bridge = base / cat.BRIDGE
        def jar(kind='formal', path=bridge):
            with zipfile.ZipFile(path, 'w') as z:
                z.write(resources / 'fabric.mod.json', 'fabric.mod.json')
                cfg = json.loads((resources / 'oit-bridge.mixins.json').read_bytes())
                refmap = cfg['refmap']
                if kind == 'intermediary':
                    del cfg['refmap']
                z.writestr('oit-bridge.mixins.json', json.dumps(cfg))
                for name in ['Bootstrap','Protocol','Managed','VoidSave'] + ['mixin/'+n for n in cfg['client']]:
                    header = bytes.fromhex('cafebabe00000041') if kind != 'invalid-class' else b''
                    z.writestr('oit/bridge/'+name+'.class', header + b'structure-only')
                if kind != 'intermediary':
                    mapping = {'oit/bridge/mixin/' + n: {'synthetic': 'method_4500'} for n in cfg['client']}
                    if kind == 'empty-refmap':
                        mapping.clear()
                    if kind == 'partial-refmap':
                        mapping.pop('oit/bridge/mixin/ServerMixin')
                    z.writestr(refmap, json.dumps({'mappings': mapping}))
            return _sha(path.read_bytes())
        libs, sums = [], {}
        loader_coords = [
            'org.ow2.asm:asm:9.7.1', 'org.ow2.asm:asm-analysis:9.7.1',
            'org.ow2.asm:asm-commons:9.7.1', 'org.ow2.asm:asm-tree:9.7.1',
            'org.ow2.asm:asm-util:9.7.1', 'net.fabricmc:sponge-mixin:0.15.4+mixin.0.8.7',
            'net.fabricmc:intermediary:1.21.1', 'net.fabricmc:fabric-loader:0.16.10',
        ]
        loader_paths = {}
        for coord in loader_coords:
            group, name, version = coord.split(':')
            url = 'https://maven.fabricmc.net/'
            rel = '/'.join([group.replace('.','/'), name, version, name+'-'+version+'.jar'])
            raw = coord.encode()
            put('libraries/'+rel, raw)
            bodies[url+rel] = raw
            sums[coord] = _sha(raw)
            loader_paths[coord] = 'libraries/' + rel
            entry = dict(name=coord, url=url)
            # 结构同参考 profile：ASM/Mixin 有摘要和大小，Loader/Intermediary 没有。
            if coord in loader_coords[:6]:
                entry.update(sha256=_sha(raw), size=len(raw))
            libs.append(entry)
        loader = dict(id='fabric-loader-0.16.10-1.21.1', mainClass='net.fabricmc.loader.impl.launch.knot.KnotClient', libraries=libs)
        meta('fabric', loader)
        def api_fixture(kind):
            data = io.BytesIO()
            names = ['META-INF/jars/first.jar', 'META-INF/jars/second.jar']
            refs = names + names[:1] if kind == 'duplicate-ref' else names
            with zipfile.ZipFile(data, 'w') as api:
                api.writestr('fabric.mod.json', json.dumps(dict(id='fabric-api', version=cat.API_VERSION,
                                                                jars=[dict(file=n) for n in refs])))
                if kind == 'undeclared':
                    names.append('META-INF/jars/unlisted.jar')
                for i, nested in enumerate(names):
                    if i == 1 and kind == 'missing':
                        continue
                    if i == 1 and kind == 'invalid-zip':
                        api.writestr(nested, b'structure-only')
                        continue
                    mod = io.BytesIO()
                    with zipfile.ZipFile(mod, 'w') as sub:
                        sub.writestr('fabric.mod.json', json.dumps(dict(id=f'test-module-{i}', version='1.0.0')))
                    api.writestr(nested, mod.getvalue())
            content = data.getvalue()
            put(cat.API_PATH, content)
            bodies[cat.API_URL] = content
            sums[cat.API_COORD] = _sha(content)
            meta('fabric-sha256', sums)
        # 此时只有两份 Fabric 元数据及九件缓存；桥、Java、游戏和锁都不存在。
        def preflight_inputs():
            return {k: reviewed_metadata[k] for k in ('fabric', 'fabric-sha256')}

        def preflight():
            return audit.preflight_fabric(base, reviewed_metadata_sha256=preflight_inputs())

        def cli(*digests):
            return audit.main(['fabric-preflight', str(base), '--reviewed-metadata-sha256', *digests])

        def snapshot():
            return {p.relative_to(base).as_posix(): p.read_bytes() if p.is_file() else None for p in base.rglob('*')}

        api_fixture('valid')
        items, nested = preflight()
        assert len(items) == 9 and {x['component'] for x in items} == set(loader_coords) | {cat.API_COORD}
        by_coord = {x['component']: x for x in items}
        for coord, path in {**loader_paths, cat.API_COORD: cat.API_PATH}.items():
            item = by_coord[coord]
            url = cat.API_URL if coord == cat.API_COORD else 'https://maven.fabricmc.net/' + path.removeprefix('libraries/')
            assert (item['path'], item['url'], item['size'], item['sha256']) == (path, url, len(bodies[url]), sums[coord])
        assert nested == ('META-INF/jars/first.jar', 'META-INF/jars/second.jar')
        assert {p.name for p in base.iterdir()} == {'fabric.json', 'fabric-sha256.json', 'cache'}
        assert {p.name for p in cache.iterdir()} == {'libraries', 'mods'}
        inputs = preflight_inputs()
        before = snapshot()
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, 'stdout', out), patch.object(sys, 'stderr', err):
            with patch.object(audit, 'build', side_effect=AssertionError('预检不得制锁')):
                cli(*inputs.values())
            for invalid, exit_code in [((), 2), ((inputs['fabric'],), 2), (tuple(reversed(inputs.values())), 1)]:
                try:
                    cli(*invalid)
                except SystemExit as exc:
                    assert exc.code == exit_code
                else:
                    raise AssertionError('预检接受了缺失或不匹配的独立审定摘要')
        assert '9 件缓存' in out.getvalue() and 'Fabric 预检失败' in err.getvalue()
        for item in items:
            assert 'cache/' + item['path'] in out.getvalue() and item['sha256'] in out.getvalue()
        assert all(name in out.getvalue() for name in nested)
        assert snapshot() == before  # 成功和失败均不得写入候选锁、正式锁或缓存。
        for name in inputs:
            source = base / (name + '.json')
            original = source.read_bytes()
            source.write_bytes(original + b' ')
            _expect(preflight, ValueError)
            source.write_bytes(original)
        for item in items:
            target = cache / item['path']
            original = target.read_bytes()
            target.unlink()
            _expect(preflight, ValueError)
            target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            _expect(preflight, ValueError)  # 长度不变，仍须验摘要。
            target.write_bytes(original)
        for change in (dict(url='https://libraries.minecraft.net/'), dict(size=libs[0]['size']+1),
                       dict(sha256='0'*64)):
            meta('fabric', dict(loader, libraries=[dict(libs[0], **change)] + libs[1:]))
            _expect(preflight, ValueError)
        meta('fabric', loader)
        for invalid in ({**sums, 'extra:thing:1': '0'*64}, {**sums, cat.API_COORD: 'not-a-digest'}):
            meta('fabric-sha256', invalid)
            _expect(preflight, ValueError)
        for kind in ('missing', 'invalid-zip', 'duplicate-ref', 'undeclared'):
            api_fixture(kind)
            _expect(preflight, ValueError)  # 即使整个样本 JAR 摘要匹配，也必须核验第二个嵌套件。
        api_fixture('missing')
        rt = {}
        for name in ('bin/javaw.exe','bin/server/jvm.dll','lib/modules'):
            rt[name] = dict(type='file', downloads=dict(raw=put('runtime/'+name, name.encode())))
        meta('runtime', dict(files=rt))
        obj = b'object'
        key = hashlib.sha1(obj).hexdigest()
        rel = key[:2]+'/'+key
        put('assets/objects/'+rel, obj)
        bodies['https://resources.download.minecraft.net/'+rel] = obj
        item = dict(hash=key, size=len(obj))
        index = json.dumps(dict(objects=dict(a=item,b=item))).encode()
        lwjgl = 'org.lwjgl:lwjgl:3.3.3'
        lwjgl_path = 'org/lwjgl/lwjgl/3.3.3/lwjgl-3.3.3.jar'
        native_path = 'org/lwjgl/lwjgl/3.3.3/lwjgl-3.3.3-natives-windows.jar'
        def library(coord):
            path = cat._maven_jar(coord)
            if coord in cat.NATIVE_COORDS:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, 'w') as z:
                    z.writestr('win/x64/lib' + coord.split(':')[1] + '.dll', b'native-bytes')
                data, section = buf.getvalue(), 'natives/'
            else:
                data, section = coord.encode(), 'libraries/'
            rec = put(section + path, data)
            rec.update(path=path, url='https://libraries.minecraft.net/' + path)
            bodies[rec['url']] = data
            return rec
        native = library(lwjgl + ':natives-windows')
        artifact = library(lwjgl)
        assert len(cat.GAME_COORDS) == 46 and len(cat.NATIVE_COORDS) == 8
        assert native['path'] == native_path and artifact['path'] == lwjgl_path
        allow_win = dict(action='allow', os=dict(name='windows'))
        game = dict(id='1.21.1', javaVersion=dict(majorVersion=21, component='java-runtime-delta'),
                    libraries=[dict(name=lwjgl, downloads=dict(artifact=artifact)),
                               dict(name=lwjgl+':natives-windows', rules=[allow_win], downloads=dict(artifact=native)),
                               dict(name=lwjgl+':natives-windows-arm64', rules=[allow_win]),
                               dict(name=lwjgl+':natives-windows-x86', rules=[allow_win]),
                               dict(name=lwjgl+':natives-linux', rules=[dict(action='allow', os=dict(name='linux'))]),
                               dict(name='example:nonwindows:1', rules=[dict(action='allow'),
                                                                         dict(action='disallow', os=dict(name='windows'))]),
                               # 没有旧版 ASM 的缓存：应由 Loader 中同模块的新版本覆盖。
                               dict(name='org.ow2.asm:asm:9.6')],
                    assetIndex=dict(put('assets/indexes/17.json', index), id='17'),
                    downloads=dict(client=put('libraries/client-1.21.1.jar', b'client')))
        extra = sorted((cat.GAME_COORDS | cat.NATIVE_COORDS) - {lwjgl, lwjgl + ':natives-windows'})
        game['libraries'].extend(dict(name=c, downloads=dict(artifact=library(c))) for c in extra)
        meta('version', game)
        _expect(lambda: audit.build(base, cache, bridge, reviewed_metadata_sha256=reviewed_metadata), TypeError)
        reviewed = jar()
        _expect(lambda: audit.build(base, cache, bridge, reviewed_bridge_sha256=reviewed), TypeError)
        def build_with(path, digest, metadata=reviewed_metadata):
            return audit.build(base, cache, path, reviewed_bridge_sha256=digest,
                               reviewed_metadata_sha256=metadata)
        build = lambda: build_with(bridge, reviewed)
        _expect(lambda: build_with(bridge, ''), ValueError)
        _expect(lambda: build_with(bridge, reviewed, {}), ValueError)
        renamed = base/'oit-bridge-1.0.0-intermediary-r2.jar'
        renamed.write_bytes(bridge.read_bytes())
        _expect(lambda: build_with(renamed, reviewed), ValueError)
        for kind in ('intermediary', 'empty-refmap', 'partial-refmap', 'invalid-class'):
            unreviewed = jar(kind)
            _expect(build, ValueError)  # 与独立审定摘要不符
            _expect(lambda: build_with(bridge, unreviewed), ValueError)
        reviewed = jar()
        _expect(build, ValueError)  # 清单引用的内嵌依赖缺失
        api_fixture('invalid-zip')
        _expect(build, ValueError)  # 后缀和条目存在不代表依赖是有效 JAR
        api_fixture('valid')
        for name in audit.METADATA_NAMES:
            source = base / (name + '.json')
            original = source.read_bytes()
            source.write_bytes(original + b' ')
            _expect(build, ValueError)  # JSON 内容等价也不得替换审定原文
            source.write_bytes(original)
        broken_json = base / 'fabric.json'
        original = broken_json.read_bytes()
        duplicate = original[:-1] + b', "id": "fabric-loader-0.16.10-1.21.1"}'
        broken_json.write_bytes(duplicate)
        _expect(lambda: build_with(bridge, reviewed, dict(reviewed_metadata, fabric=_sha(duplicate))), ValueError)
        broken_json.write_bytes(original)
        meta('fabric', dict(loader, libraries=libs+libs[:1]))
        _expect(build, ValueError)
        for coord in loader_coords:
            meta('fabric', dict(loader, libraries=[lib for lib in libs if lib['name'] != coord]))
            _expect(build, ValueError)
        for change in (dict(url='https://libraries.minecraft.net/'), dict(sha256='0'*64), dict(size=libs[0]['size']+1), dict(size=True),
                       dict(rules=[dict(action='allow', os=dict(name='linux'))])):
            meta('fabric', dict(loader, libraries=[dict(libs[0], **change)] + libs[1:]))
            _expect(build, ValueError)
        meta('fabric', loader)
        asm = loader_coords[0]
        meta('fabric-sha256', {k: v for k, v in sums.items() if k != asm})
        _expect(build, ValueError)
        meta('fabric-sha256', sums)
        target = cache / loader_paths[asm]
        data = target.read_bytes()
        target.unlink()
        _expect(build, ValueError)
        target.write_bytes(b'!' + data[1:])  # 大小不变，仅内容不符
        _expect(build, ValueError)
        target.write_bytes(data)
        for bad_path in ('../escape.jar', 'org/./alias.jar', r'org\backslash.jar', 'org/AUX.jar'):
            bad = dict(game['libraries'][0], downloads=dict(artifact=dict(artifact, path=bad_path)))
            meta('version', dict(game, libraries=[bad] + game['libraries'][1:]))
            _expect(build, ValueError)
        client = {k: v for k, v in game['downloads']['client'].items() if k != 'sha1'}
        meta('version', dict(game, downloads=dict(client=client)))
        _expect(build, ValueError)
        for omitted in ('com.google.code.gson:gson:2.10.1', 'org.lwjgl:lwjgl-glfw:3.3.3:natives-windows'):
            meta('version', dict(game, libraries=[lib for lib in game['libraries'] if lib['name'] != omitted]))
            _expect(build, ValueError)
        meta('version', game)
        target = cache / 'assets/objects' / rel
        target.unlink()
        _expect(build, ValueError)
        target.write_bytes(obj)
        raw, digest = build()
        locked = json.loads(raw)
        assert build() == (raw, digest) and len(locked['assets']) == 2
        expected_cp = set(loader_paths.values()) | {'libraries/client-1.21.1.jar'}
        expected_cp.update('libraries/' + cat._maven_jar(c) for c in cat.GAME_COORDS)
        assert {item['path'] for item in locked['libraries']} == expected_cp
        assert {item['path'] for item in locked['natives']} == {'natives/' + cat._maven_jar(c) for c in cat.NATIVE_COORDS}
        for section in ('libraries', 'natives'):
            for change in (dict(url='https://maven.fabricmc.net/other.jar'), dict(component='other:code:1')):
                suspect = json.loads(raw)
                suspect[section][0].update(change)
                altered = json.dumps(suspect).encode()
                _expect(lambda: cat._validated(altered, _sha(altered)), cat.Missing)
        _expect(lambda: cat._validated(raw+b' ', digest), cat.Missing)
        for path in loader_paths.values():
            suspect = dict(locked, libraries=[item for item in locked['libraries'] if item['path'] != path])
            altered = json.dumps(suspect).encode()
            _expect(lambda: cat._validated(altered, _sha(altered)), cat.Missing)
        for change in (dict(component='other'), dict(extract_natives=True), dict(path='libraries/./asm.jar')):
            suspect = json.loads(raw)
            suspect['libraries'][0].update(change)
            altered = json.dumps(suspect).encode()
            _expect(lambda: cat._validated(altered, _sha(altered)), cat.Missing)
        for field, value in [('url', 'https://maven.fabricmc.net/other.jar'), ('required', False), ('component','other')]:
            suspect = json.loads(raw)
            suspect['mods'][0][field] = value
            altered = json.dumps(suspect).encode()
            _expect(lambda: cat._validated(altered, _sha(altered)), cat.Missing)
        for suspect in (dict(json.loads(raw), natives=[]),
                        dict(json.loads(raw), assets=json.loads(raw)['assets'][:1])):
            altered = json.dumps(suspect).encode()
            _expect(lambda: cat._validated(altered, _sha(altered)), cat.Missing)
        suspect = json.loads(raw)
        suspect['libraries'][0]['required'] = False
        altered = json.dumps(suspect).encode()
        _expect(lambda: cat._validated(altered, _sha(altered)), cat.Missing)
        (base/'mc_manifest.lock.json').write_bytes(raw)
        root = base/'managed'
        class Response(io.BytesIO):
            status = 200
        requests = []
        def serve(self,url,headers,method='GET'):
            self.check_url(url)
            requests.append(url)
            stream = Response(bodies[url])
            return stream, stream, urllib.parse.urlsplit(url)
        with patch.multiple(cat, BASE=base, LOCK_SHA256=digest), patch.object(mc_download.Downloader,'_open', serve):
            inst = cat.catalog(root, lambda host: True) if os.name == 'nt' else Install(root/'versions'/digest[:20], cat._validated(raw,digest), lambda host: True)
            inst.prepare(threading.Event(), None)
            files = inst.launch()
            assert {pathlib.Path(p).relative_to(inst.root).as_posix() for p in files['classpath']} == expected_cp
            assert pathlib.Path(files['natives'], 'liblwjgl.dll').is_file()
            args, game_dir = cat.command(files,root,'1'*32)
            assert 'oit.bridge.Bootstrap' in args and '--accessToken' not in args and game_dir.parent == root/'profiles'
            api = inst.root/cat.API_PATH
            assert files['mods'] == [str(api)] and str(api) not in files['classpath']
            assert '-Dfabric.addMods=' + os.pathsep.join([str(bridge),str(api)]) in args
            api.write_bytes(b'changed')
            _expect(lambda: cat.command(files,root,'1'*32), cat.Missing)
            _expect(inst.launch, IntegrityError)
            requests.clear()
            inst.prepare(threading.Event(), None)
            assert requests == [cat.API_URL] and inst.inspect()['ready']
            unmanaged = game_dir/'mods/unmanaged.jar'
            unmanaged.touch()
            _expect(lambda: cat.command(files,root,'1'*32), cat.Missing)
            unmanaged.unlink()
            bridge.write_bytes(b'changed')
            _expect(lambda: cat.command(files,root,'1'*32), cat.Missing)
            # 即使人为将结构不合格的桥写入一份摘要匹配的合成锁，运行态仍拒绝。
            unreviewed = jar('intermediary')
            suspect = dict(json.loads(raw), bridge_sha256=unreviewed)
            altered = json.dumps(suspect).encode()
            (base/'mc_manifest.lock.json').write_bytes(altered)
            with patch.object(cat, 'LOCK_SHA256', _sha(altered)):
                _expect(lambda: cat.command(files,root,'1'*32), cat.Missing)
                if os.name == 'nt':
                    _expect(lambda: cat.catalog(root,lambda h:True), cat.Missing)
    return 'Fabric 离线预检与合成制锁至启动参数'


def main():
    tempstore.install_default()
    parts = [test_lock_validation(), test_inspect_and_atomic(), test_policy_and_public_ip(),
             test_resume_and_cancel(), test_repair_interrupted_transfer(), test_native_transaction(),
             test_prepare_launch_and_natives(), test_launch_asset_closure(), test_gate_denied(), test_audit()]
    print("mc_resources_check OK：" + "、".join(parts))


if __name__ == "__main__":
    main()
