"""Minecraft 受管资源安装器（任务书 M5）。

固定锁清单、摘要强制、独立目录防逃逸；联网前必须经 gate(host) 授权。
本模块不下载游戏资源、不登录、不接触私人实例。
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import threading
import time
import zipfile

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
IMAGE_EXT = (".dll", ".so", ".dylib", ".jnilib")
SECTIONS = ("java", "libraries", "natives", "assets")


class ResourceError(Exception):
    """面向用户的资源准备错误，文案为中文。"""


class PolicyDenied(ResourceError):
    pass


class IntegrityError(ResourceError):
    pass


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel(rel) -> pathlib.PurePosixPath:
    """校验锁内相对 POSIX 路径：无盘符、无绝对、无 ..、无空段。"""
    if not isinstance(rel, str) or not rel:
        raise ResourceError("清单路径非法")
    text = rel.replace("\\", "/")
    if text.startswith("/") or ":" in text:
        raise ResourceError("清单路径越界")
    p = pathlib.PurePosixPath(text)
    if any(not part or part.endswith(('.', ' ')) or re.search(r'[\x00-\x1f<>"|?*]', part)
           or re.fullmatch(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])',
                           part.split('.', 1)[0].rstrip(), re.I) for part in text.split('/')):
        raise ResourceError("清单路径越界")
    return p


def _digest(value) -> str:
    if not isinstance(value, str) or not _HEX64.fullmatch(value.lower()):
        raise IntegrityError("锁清单缺少有效摘要")
    return value.lower()


def _size(value) -> int:
    if type(value) is not int or value < 0:
        raise IntegrityError("锁清单缺少有效大小")
    return value


def _entry(item, section: str) -> dict:
    """规范化锁内单条：path 必须以所属分区目录为前缀，摘要与大小必填。"""
    if not isinstance(item, dict):
        raise ResourceError("清单条目格式错误")
    p = _rel(item.get("path"))
    if len(p.parts) < 2 or p.parts[0] != section:
        raise ResourceError("清单路径越界")
    digest = _digest(item.get("sha256"))
    size = _size(item.get("size"))
    url = item.get("url")
    if not isinstance(url, str) or not url:
        raise ResourceError("清单条目缺少地址")
    out = {"path": str(p), "url": url, "size": size, "sha256": digest}
    if section == "libraries":
        out["extract_natives"] = bool(item.get("extract_natives"))
    return out


class Install:
    """受管 root 下的资源安装与启动前校验。"""

    def __init__(self, root: pathlib.Path, lock: dict, gate: callable):
        if not callable(gate):
            raise ResourceError("缺少联网授权回调")
        self.root = pathlib.Path(root).resolve()
        self.gate = gate
        self.lock = lock
        self._lock = threading.RLock()
        self._validate()

    # ── 锁清单校验 ────────────────────────────────────────
    def _validate(self):
        if not isinstance(self.lock, dict) or self.lock.get("version") != 1:
            raise ResourceError("锁清单版本不受支持")
        self.items = []
        seen = set()
        java = self.lock.get("java")
        if java is not None:
            e = _entry(java, "runtime")
            if not (e["path"].endswith((".exe", ".sh")) and "/bin/" in e["path"]):
                raise ResourceError("Java 路径非法")
            seen.add(e["path"].casefold())
            self.items.append(("java", e))
        for section in ("runtime", "libraries", "natives", "assets", "mods"):
            arr = self.lock.get(section) or []
            if not isinstance(arr, list):
                raise ResourceError("锁清单格式错误")
            for it in arr:
                e = _entry(it, section)
                if e["path"].casefold() in seen:
                    raise ResourceError("清单路径重复：" + e["path"])
                seen.add(e["path"].casefold())
                self.items.append((section, e))
        idx = self.lock.get("asset_index")
        if idx is not None:
            p = _rel(idx)
            if len(p.parts) < 3 or p.parts[:2] != ("assets", "indexes"):
                raise ResourceError("资源索引路径越界")
            if str(p).casefold() not in seen:
                raise ResourceError("锁清单缺少资源条目")

    # ── 路径 ──────────────────────────────────────────────
    def _target(self, rel: str) -> pathlib.Path:
        p = _rel(rel)
        # 原生压缩包不能放在待切换的 DLL 目录中，否则解压一步会删掉已校验的源文件。
        if p.parts[0] == 'natives':
            p = pathlib.PurePosixPath('native-archives', *p.parts[1:])
        raw = self.root.joinpath(*p.parts)
        dest = raw.resolve()
        if dest != raw:
            raise ResourceError('受管路径包含重定向')
        if dest != self.root and self.root not in dest.parents:
            raise ResourceError("清单路径越界")
        cur = dest.parent
        while cur != self.root and self.root in cur.parents:
            if cur.exists() and cur.is_symlink():
                raise ResourceError("清单路径越界")
            cur = cur.parent
        if dest.exists() and dest.is_symlink():
            raise ResourceError("清单路径越界")
        return dest

    # ── 校验 ──────────────────────────────────────────────
    def _ok(self, entry: dict) -> bool:
        try:
            dest = self._target(entry["path"])
        except ResourceError:
            return False
        if not dest.is_file() or dest.stat().st_nlink != 1:
            return False
        if dest.stat().st_size != entry["size"]:
            return False
        return _sha256(dest) == entry["sha256"]

    def inspect(self) -> dict:
        installed = remaining = 0
        ready = True
        for _section, e in self.items:
            if self._ok(e):
                installed += e["size"]
            else:
                remaining += e["size"]
                ready = False
        return {"installed_bytes": installed, "remaining_bytes": remaining,
                "ready": bool(ready and self.items)}

    # ── 准备 ──────────────────────────────────────────────
    def prepare(self, cancel: threading.Event, progress: callable) -> None:
        from mc_download import Downloader, DownloadPolicyDenied, DownloadIntegrityError
        if cancel is None:
            cancel = threading.Event()
        self.root.mkdir(parents=True, exist_ok=True)
        total = sum(e["size"] for _s, e in self.items)
        done = 0
        dl = Downloader(self.gate, self.root)
        import updater
        from urllib.parse import urlsplit
        hosts = {urlsplit(e['url']).hostname for _, e in self.items}
        if shutil.disk_usage(self.root).free < self.inspect()['remaining_bytes']:
            raise ResourceError('受管目录空间不足')

        def emit(value, state):
            if progress:
                progress(value, total)
            if cancel.is_set():
                raise ResourceError("已取消")

        emit(done, "校验")
        for section, e in self.items:
            dest = self._target(e["path"])
            if self._ok(e):
                done += e["size"]
                emit(done, "校验")
                continue
            try:
                updater.download_file(e, str(dest), allowed_hosts=hosts, max_download=e['size'],
                                      progress=lambda d: emit(done+d, '下载'), workers=1,
                                      resumable=dl, cancel=cancel)
            except DownloadPolicyDenied as exc:
                raise PolicyDenied('资源连接受限') from exc
            except DownloadIntegrityError as exc:
                raise IntegrityError('资源校验失败') from exc
            if not self._ok(e):
                raise IntegrityError("摘要校验不符：" + e["path"])
            if e["path"].endswith((".exe",)):
                try:
                    os.chmod(dest, os.stat(dest).st_mode | stat.S_IXUSR)
                except OSError:
                    pass
            done += e["size"]
            emit(done, "完成")
        self._extract_natives(cancel)
        if self.inspect()["ready"] is not True:
            raise IntegrityError("安装后校验未通过")

    def _extract_natives(self, cancel):
        target = self.root / "natives"
        for name in ('natives', 'natives.old', 'natives.tmp'):
            path = self.root / name
            if path.resolve() != path or path.is_symlink():
                raise ResourceError('原生目录越界')
        jars = [(s, e) for s, e in self.items if s == "natives"]
        if not jars:
            target.mkdir(exist_ok=True)
            return
        tmp = target.with_name("natives.tmp")
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True, exist_ok=False)
        extracted = set()
        expanded = 0
        for _section, e in jars:
            jar = self._target(e["path"])
            try:
                with zipfile.ZipFile(jar) as z:
                    for info in z.infolist():
                        name = info.filename.replace("\\", "/")
                        if not name.lower().endswith(IMAGE_EXT) or info.is_dir():
                            continue
                        p = _rel(name)
                        # LWJGL 的 Windows 库也可能放在平台子目录；java.library.path 只查目录本层。
                        if any(x.endswith(('.', ' ')) for x in p.parts) or p.name.casefold() in extracted:
                            raise ResourceError('原生库名称冲突或不合法')
                        extracted.add(p.name.casefold())
                        expanded += info.file_size
                        if expanded > 512 * 1024 * 1024:
                            raise ResourceError('原生库展开超出限制')
                        out = (tmp / p.name).resolve()
                        if tmp.resolve() not in out.parents:
                            raise ResourceError("压缩包路径越界")
                        out.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as src, out.open("xb") as dst:
                            shutil.copyfileobj(src, dst, 1 << 16)
                        if cancel.is_set():
                            raise ResourceError("已取消")
            except zipfile.BadZipFile as ex:
                shutil.rmtree(tmp, ignore_errors=True)
                raise IntegrityError("原生库压缩包损坏") from ex
        if cancel.is_set():
            shutil.rmtree(tmp, ignore_errors=True)
            raise ResourceError("已取消")
        if not extracted:
            raise IntegrityError('未发现受管平台原生库')
        # 原子切换：旧目录保留到新目录就绪后整体替换，失败时回滚。
        backup = target.with_name("natives.old")
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        moved_old = False
        try:
            if target.exists():
                os.replace(target, backup)
                moved_old = True
            os.replace(tmp, target)
        except OSError as ex:
            shutil.rmtree(tmp, ignore_errors=True)
            if moved_old and not target.exists() and backup.exists():
                os.replace(backup, target)
            raise ResourceError("原生库切换失败") from ex
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)

    # ── 启动 ──────────────────────────────────────────────
    def launch(self) -> dict:
        state = self.inspect()
        if not state["ready"]:
            raise IntegrityError("资源尚未通过校验")
        java = None
        cp, mods = [], []
        natives = self.root / "natives"
        assets = self.root / "assets"
        for section, e in self.items:
            dest = self._target(e["path"])
            if section == "java":
                java = dest
            elif section == "mods":
                mods.append(str(dest))
            elif section == "libraries" and e["path"].endswith(".jar"):
                if not e.get("extract_natives"):
                    cp.append(str(dest))
            # 原生归档仅作为解压来源，不加入 Java 类搜索路径。
        if java is None:
            raise ResourceError("锁清单缺少 Java 运行时")
        self._extract_natives(threading.Event())
        idx = self.lock.get("asset_index") or "assets/indexes/index.json"
        index = self._target(idx)
        for path in (natives, assets, index):
            if not path.exists():
                raise IntegrityError("启动路径不存在")
        return {"java": str(java), "classpath": cp, "mods": mods, "assets": str(assets),
                "index": str(index), "natives": str(natives)}


class Resources:
    """旧版接口的兼容包装：按 items 清单结构映射为 Install。"""

    def __init__(self, root: pathlib.Path, allow: callable):
        self.root = pathlib.Path(root).resolve()
        self.allow = allow
        self._install = None

    def load_lock(self) -> dict:
        p = self.root / "mc_manifest.lock.json"
        if not p.is_file():
            raise ResourceError("缺少锁清单")
        data = json.loads(p.read_text("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ResourceError("锁清单格式错误")
        return data

    def _install_for(self, data: dict) -> Install:
        lock = {"version": 1, "libraries": [], "natives": [], "assets": [],
                "asset_index": data.get("asset_index")}
        for it in data["items"]:
            kind = it.get("kind")
            item = {"path": it["path"], "url": it.get("url"),
                    "size": it.get("size"), "sha256": it.get("sha256")}
            if kind == "java":
                lock["java"] = dict(item, path="runtime/" + it["path"].lstrip("/"))
            elif kind in ("library", "natives", "assets"):
                lock[{"library": "libraries"}.get(kind, kind)].append(item)
        return Install(self.root, lock, self.allow)

    def verify(self) -> bool:
        try:
            data = self.load_lock()
            inst = self._install_for(data)
            state = inst.inspect()
        except ResourceError:
            return False
        for it in data["items"]:
            if it.get("required", True):
                try:
                    if not inst._ok({"path": self._fix(it), "size": int(it["size"]),
                                      "sha256": (it["sha256"] or "").lower()}):
                        return False
                except (ResourceError, KeyError, ValueError):
                    return False
        return True

    _fix = staticmethod(lambda it: {"java": "runtime/", "library": "libraries/"}.get(it.get("kind"), "") + it["path"])

    def prepare(self, cancel: threading.Event, progress: callable) -> None:
        self._install_for(self.load_lock()).prepare(cancel, progress)

    def launch(self) -> dict:
        inst = self._install_for(self.load_lock())
        out = inst.launch()
        out["mods"] = str((self.root / "mods").resolve())
        return out

    @staticmethod
    def extract(zip_path: pathlib.Path, dest: pathlib.Path) -> None:
        dest = pathlib.Path(dest).resolve()
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                p = (dest / info.filename).resolve()
                if dest not in p.parents and p != dest:
                    raise ResourceError("压缩包路径越界")
            z.extractall(dest)
