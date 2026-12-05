# -*- coding: utf-8 -*-
"""OEP（Obliphur's Educational Platform）可选衍生模块桥接层。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.request
from typing import Any


DEFAULT_OEP_ROOT = r"E:\OEP"
DEFAULT_OEP_URL = "http://127.0.0.1:5173"


def _default_oep_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "root_path": DEFAULT_OEP_ROOT,
        "base_url": DEFAULT_OEP_URL,
    }


def _discover_candidate_urls(root_path: str, configured_url: str) -> list[str]:
    urls: list[str] = []
    if configured_url:
        urls.append(configured_url.strip().rstrip("/"))
    # 从 E:\OEP\.local\web-<Port>.log 按修改时间倒序发现最近启动的端口
    local_dir = os.path.join(root_path, ".local")
    if os.path.isdir(local_dir):
        try:
            logs = []
            for name in os.listdir(local_dir):
                m = re.match(r"^web-(\d+)\.log$", name)
                if m:
                    full = os.path.join(local_dir, name)
                    logs.append((os.path.getmtime(full), int(m.group(1))))
            logs.sort(reverse=True)
            for _, port in logs[:4]:
                u = f"http://127.0.0.1:{port}"
                if u not in urls:
                    urls.append(u)
        except Exception:
            pass
    for fallback in ("http://127.0.0.1:5173", "http://127.0.0.1:8000"):
        if fallback not in urls:
            urls.append(fallback)
    return urls


def _http_probe(url: str, timeout: float = 1.2) -> tuple[bool, str]:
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
        active_url = cfg["base_url"]
        if probe and cfg["enabled"]:
            for cand in _discover_candidate_urls(root, cfg["base_url"]):
                ok, msg = _http_probe(cand)
                if ok:
                    running = True
                    active_url = cand
                    probe_msg = cand
                    break
            if not running:
                probe_msg = "未检测到运行中的 OEP 服务"
        return {
            "enabled": cfg["enabled"],
            "root_path": root,
            "base_url": active_url,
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

    def _active_url(self) -> str:
        st = self.status(probe=True)
        if not st.get("running"):
            raise RuntimeError("未检测到运行中的 OEP 服务，请先启动本地 OEP。")
        return str(st["base_url"]).rstrip("/")

    @staticmethod
    def _oep_json(url: str, payload: dict | None = None, method: str = "GET", timeout: float = 8.0) -> Any:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}

    def sync_from_oit(self, ai_store) -> dict[str, Any]:
        """将 OIT 课程的教师风格、实时记忆与模型配置同步到运行中的 OEP 服务。"""
        base = self._active_url()
        synced = {"style": False, "memories": 0, "profiles": 0}

        style = ai_store.get_teacher_style()
        self._oep_json(f"{base}/api/teacher-style", {"speaking_style": style.get("custom") or ""}, method="POST")
        synced["style"] = True

        try:
            oep_mems = self._oep_json(f"{base}/api/teacher-memory", method="GET") or []
            existing_bodies = {str(m.get("body") or "").strip() for m in oep_mems if isinstance(m, dict)}
            for m in (ai_store.context_snapshot().get("live_memories") or []):
                body = str(m.get("body") or "").strip()
                if body and body not in existing_bodies:
                    self._oep_json(f"{base}/api/teacher-memory", {"body": body, "active": True}, method="POST")
                    existing_bodies.add(body)
                    synced["memories"] += 1
        except Exception:
            pass

        try:
            oep_cfg = self._oep_json(f"{base}/api/model-configuration/profiles", method="GET") or {}
            by_label = {str(p.get("label") or ""): p.get("id") for p in (oep_cfg.get("profiles") or []) if isinstance(p, dict)}
            with ai_store._lock:
                local_profiles = list(ai_store._state["models"]["profiles"])
            for p in local_profiles:
                if not p.get("api_key"):
                    continue
                payload = {
                    "profile_id": by_label.get(p["label"]),
                    "label": p["label"],
                    "protocol": p["protocol"],
                    "base_url": p["base_url"],
                    "model": p["model"],
                    "api_key": p["api_key"],
                }
                self._oep_json(f"{base}/api/model-configuration/profiles", payload, method="POST")
                synced["profiles"] += 1
        except Exception:
            pass

        return {"base_url": base, "synced": synced}

    def pull_to_oit(self, ai_store) -> dict[str, Any]:
        """从运行中的 OEP 服务拉取教师风格与实时记忆到 OIT 课程。"""
        base = self._active_url()
        pulled = {"style": False, "memories": 0}
        try:
            st = self._oep_json(f"{base}/api/teacher-style", method="GET") or {}
            if isinstance(st, dict) and "speaking_style" in st:
                ai_store.save_teacher_style(str(st.get("speaking_style") or ""))
                pulled["style"] = True
        except Exception:
            pass
        try:
            oep_mems = self._oep_json(f"{base}/api/teacher-memory", method="GET") or []
            cur_bodies = {str(m.get("body") or "").strip() for m in (ai_store.context_snapshot().get("live_memories") or [])}
            for m in oep_mems:
                body = str(m.get("body") or "").strip() if isinstance(m, dict) else ""
                if body and body not in cur_bodies:
                    ai_store.upsert_live_memory(body)
                    cur_bodies.add(body)
                    pulled["memories"] += 1
        except Exception:
            pass
        return {"base_url": base, "pulled": pulled}
