# -*- coding: utf-8 -*-
"""OEP（Obliphur's Educational Platform）可选衍生模块桥接层。"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import urllib.error
import urllib.request
from typing import Any


DEFAULT_OEP_ROOT = r"E:\OEP"
DEFAULT_OEP_URL = "http://127.0.0.1:8000"


def _default_oep_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "root_path": DEFAULT_OEP_ROOT,
        "base_url": DEFAULT_OEP_URL,
    }


def _http_probe(url: str, timeout: float = 1.5) -> tuple[bool, str]:
    target = str(url or "").strip().rstrip("/")
    if not target:
        return False, "未配置地址"
    for suffix in ("/api/catalog", "/catalog", "/health", "/"):
        try:
            req = urllib.request.Request(target + suffix, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= getattr(resp, "status", 200) < 400:
                    return True, target
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 404, 405):
                continue
        except Exception:
            break
    return False, "未检测到运行中的 OEP 服务"


class OEPBridge:
    """管理 OEP 可选衍生模块的配置、本地安装检测、服务探测与启动。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir)
        self.course_dir = os.path.join(self.data_dir, "course")
        self.path = os.path.join(self.course_dir, "oep_module.json")
        self._lock = threading.RLock()
        self._cfg = self._load()

    def _load(self) -> dict[str, Any]:
        cfg = _default_oep_config()
        if not os.path.isfile(self.path):
            return cfg
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                cfg["enabled"] = bool(raw.get("enabled", False))
                cfg["root_path"] = str(raw.get("root_path") or DEFAULT_OEP_ROOT).strip()
                cfg["base_url"] = str(raw.get("base_url") or DEFAULT_OEP_URL).strip()
        except Exception:
            pass
        return cfg

    def _save(self):
        os.makedirs(self.course_dir, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._cfg, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def is_enabled(self) -> bool:
        with self._lock:
            return bool(self._cfg.get("enabled", False))

    def configure(self, *, enabled: bool | None = None, root_path: str | None = None, base_url: str | None = None) -> dict[str, Any]:
        with self._lock:
            if enabled is not None:
                self._cfg["enabled"] = bool(enabled)
            if root_path is not None:
                self._cfg["root_path"] = str(root_path).strip() or DEFAULT_OEP_ROOT
            if base_url is not None:
                self._cfg["base_url"] = str(base_url).strip() or DEFAULT_OEP_URL
            self._save()
        return self.status(probe=False)

    def status(self, *, probe: bool = True) -> dict[str, Any]:
        with self._lock:
            cfg = dict(self._cfg)
        root = cfg["root_path"]
        launcher_cmd = os.path.join(root, "Start OEP.cmd")
        start_ps1 = os.path.join(root, "start-local.ps1")
        installed = os.path.isdir(root) and (os.path.isfile(launcher_cmd) or os.path.isfile(start_ps1))
        running = False
        probe_msg = ""
        if probe and cfg["enabled"]:
            running, probe_msg = _http_probe(cfg["base_url"])
        return {
            "enabled": cfg["enabled"],
            "root_path": root,
            "base_url": cfg["base_url"],
            "installed": installed,
            "launcher_path": launcher_cmd if os.path.isfile(launcher_cmd) else (start_ps1 if os.path.isfile(start_ps1) else ""),
            "running": running,
            "message": probe_msg,
        }

    def launch_local(self) -> dict[str, Any]:
        st = self.status(probe=False)
        if not st["installed"]:
            raise RuntimeError(f"未在「{st['root_path']}」找到 OEP 启动脚本（Start OEP.cmd）。")
        launcher = st["launcher_path"]
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        if launcher.lower().endswith(".cmd"):
            subprocess.Popen(["cmd.exe", "/c", launcher], cwd=st["root_path"], creationflags=flags)
        else:
            subprocess.Popen(
                ["powershell.exe", "-ExecutionPolicy", "Bypass", "-File", launcher],
                cwd=st["root_path"],
                creationflags=flags,
            )
        return self.status(probe=False)
