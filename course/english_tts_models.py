# -*- coding: utf-8 -*-
"""英语语音可选本地神经 TTS 模型（Kokoro / Piper）的下载、管理与引擎选择配置。"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading

import config

EDGE_TTS_HOSTS = frozenset({
    "speech.platform.bing.com",
})

PIP_HOSTS = frozenset({
    "pypi.org",
    "files.pythonhosted.org",
})

MODEL_HOSTS = frozenset({
    "huggingface.co",
    "hf-mirror.com",
    "cdn-lfs.huggingface.co",
    "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs-eu-1.huggingface.co",
    "cas-bridge.xethub.hf.co",
    "xethub.hf.co",
    ".cdn.hf.co",
    ".xethub.hf.co",
    ".hf-mirror.com",
    ".huggingface.co",
})

_MIRROR_BASES = (
    "https://hf-mirror.com",
    "https://huggingface.co",
)

MODEL_SPECS: dict[str, dict] = {
    "kokoro": {
        "name": "Kokoro 本地神经语音 (kokoro-v1.0)",
        "repo": "fastrtc/kokoro-onnx",
        "runtime_modules": ("kokoro_onnx", "onnxruntime", "numpy"),
        "pip_packages": ("kokoro-onnx",),
        "files": (
            ("kokoro-v1.0.onnx", "kokoro-v1.0.onnx", 380 * 1024 * 1024),
            ("voices-v1.0.bin", "voices-v1.0.bin", 60 * 1024 * 1024),
        ),
    },
    "piper": {
        "name": "Piper 本地神经语音 (en_US / en_GB)",
        "repo": "rhasspy/piper-voices",
        "runtime_modules": ("piper", "onnxruntime"),
        "pip_packages": ("piper-tts",),
        "files": (
            ("en/en_US/lessac/medium/en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx", 100 * 1024 * 1024),
            ("en/en_US/lessac/medium/en_US-lessac-medium.onnx.json", "en_US-lessac-medium.onnx.json", 1024 * 1024),
            ("en/en_GB/alba/medium/en_GB-alba-medium.onnx", "en_GB-alba-medium.onnx", 100 * 1024 * 1024),
            ("en/en_GB/alba/medium/en_GB-alba-medium.onnx.json", "en_GB-alba-medium.onnx.json", 1024 * 1024),
        ),
    },
}

ENGINE_LABELS: dict[str, str] = {
    "auto": "自动（优先 Edge 在线）",
    "edge": "Edge 神经语音（在线）",
    "kokoro": "Kokoro 本地神经语音",
    "piper": "Piper 本地神经语音",
    "sapi": "Windows 系统语音",
}

_BASE_ENGINES = ("auto", "edge", "sapi")
_VALID_ENGINES = frozenset(ENGINE_LABELS)


def edge_tts_available() -> bool:
    """检查当前环境是否已安装 edge-tts。"""
    return importlib.util.find_spec("edge_tts") is not None


def runtime_installed(kind: str) -> bool:
    """检查指定本地语音模型的 Python 运行依赖是否已安装。"""
    spec = MODEL_SPECS.get(kind)
    if not spec:
        return False
    return all(importlib.util.find_spec(mod) is not None for mod in spec["runtime_modules"])


def _default_data_dir() -> str:
    try:
        return str(config.app_data_dir() or "")
    except Exception:
        return ""


def _config_path(data_dir: str = "") -> str:
    root = str(data_dir or _default_data_dir())
    return os.path.join(root, "english_tts.json") if root else ""


def get_selected_engine(data_dir: str = "") -> str:
    """读取当前选择的英语语音引擎；未配置时返回 auto。"""
    path = _config_path(data_dir)
    if not path or not os.path.isfile(path):
        return "auto"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        eng = str((raw or {}).get("engine") or "auto").strip().lower()
        return eng if eng in _VALID_ENGINES else "auto"
    except (OSError, ValueError, TypeError):
        return "auto"


def set_selected_engine(engine: str, data_dir: str = "") -> str:
    """保存英语语音引擎选择，即时生效。"""
    eng = str(engine or "auto").strip().lower()
    if eng not in _VALID_ENGINES:
        raise ValueError(f"未知英语语音引擎: {eng}")
    path = _config_path(data_dir)
    if not path:
        raise ValueError("未配置数据目录")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"engine": eng}, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return eng


class EnglishTtsModelManager:
    """桌面端英语语音本地神经模型（Kokoro / Piper）下载、依赖安装与卸载管理器。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir or "")
        self._lock = threading.Lock()
        self._tasks: dict[str, dict] = {
            k: {"state": "idle", "progress": 0, "stage": "", "error": ""}
            for k in MODEL_SPECS
        }
        self._on_reset = None

    def set_reset_callback(self, fn) -> None:
        self._on_reset = fn

    def models_dir(self) -> str:
        env_dir = os.environ.get("OIT_ENGLISH_TTS_MODELS_DIR", "").strip()
        if env_dir:
            return env_dir
        return os.path.join(self.data_dir, "tts_models") if self.data_dir else ""

    def model_dir(self, kind: str) -> str:
        root = self.models_dir()
        return os.path.join(root, kind) if root else ""

    def files_present(self, kind: str) -> bool:
        spec = MODEL_SPECS.get(kind)
        mdir = self.model_dir(kind)
        if not spec or not mdir:
            return False
        for _, local_name, _ in spec["files"]:
            fp = os.path.join(mdir, local_name)
            try:
                if not os.path.isfile(fp) or os.path.getsize(fp) <= 0:
                    return False
            except OSError:
                return False
        return True

    def _has_files(self, kind: str) -> bool:
        """安装中断后仍允许清理已下载文件和遗留的临时文件。"""
        mdir = self.model_dir(kind)
        return bool(mdir) and any(
            os.path.isfile(os.path.join(mdir, name + suffix))
            for _, name, _ in MODEL_SPECS[kind]["files"] for suffix in ("", ".part")
        )

    def is_installed(self, kind: str) -> bool:
        """文件和运行依赖都就绪时才可作为合成引擎。"""
        return self.files_present(kind) and runtime_installed(kind)

    def available_engines(self) -> list[str]:
        """返回额外功能下拉框可选的引擎列表：只有已安装的本地模型才会出现在选项中。"""
        items = list(_BASE_ENGINES)
        for kind in ("kokoro", "piper"):
            if self.is_installed(kind):
                items.append(kind)
        return items

    def selected_engine(self) -> str:
        eng = get_selected_engine(self.data_dir)
        if eng in ("kokoro", "piper") and not self.is_installed(eng):
            return "auto"
        return eng

    def set_engine(self, engine: str) -> str:
        eng = str(engine or "auto").strip().lower()
        if eng in ("kokoro", "piper") and not self.is_installed(eng):
            raise ValueError(f"请先安装或修复 {MODEL_SPECS[eng]['name']}")
        return set_selected_engine(eng, self.data_dir)

    def status(self) -> dict:
        out: dict = {
            "edge_ok": edge_tts_available(),
            "models_dir": self.models_dir(),
            "selected_engine": self.selected_engine(),
            "available_engines": self.available_engines(),
            "models": {},
        }
        with self._lock:
            for kind, spec in MODEL_SPECS.items():
                st = dict(self._tasks[kind])
                st["name"] = spec["name"]
                st["files_present"] = self.files_present(kind)
                st["has_files"] = st["files_present"] or self._has_files(kind)
                st["runtime_ok"] = runtime_installed(kind)
                st["installed"] = st["files_present"] and st["runtime_ok"]
                out["models"][kind] = st
        return out

    def start_install(self, kind: str) -> None:
        if kind not in MODEL_SPECS:
            raise ValueError(f"未知语音模型: {kind}")
        if not self.models_dir():
            raise ValueError("未配置数据目录")
        with self._lock:
            if self._tasks[kind]["state"] == "installing":
                return
            self._tasks[kind] = {"state": "installing", "progress": 0, "stage": "准备环境…", "error": ""}
        t = threading.Thread(target=self._install_worker, args=(kind,), daemon=True)
        t.start()

    def uninstall(self, kind: str) -> None:
        if kind not in MODEL_SPECS:
            return
        with self._lock:
            if self._tasks[kind]["state"] == "installing":
                raise RuntimeError("正在安装中，请稍后再卸载")
            self._tasks[kind] = {"state": "idle", "progress": 0, "stage": "", "error": ""}
        if self._on_reset is not None:
            try:
                self._on_reset(kind)
            except Exception:
                pass
        mdir = self.model_dir(kind)
        if mdir and os.path.isdir(mdir):
            shutil.rmtree(mdir)
        if get_selected_engine(self.data_dir) == kind:
            try:
                set_selected_engine("auto", self.data_dir)
            except Exception:
                pass

    def _set_task(self, kind: str, **kw) -> None:
        with self._lock:
            self._tasks[kind].update(kw)

    def _ensure_runtime(self, kind: str) -> None:
        if runtime_installed(kind):
            return
        spec = MODEL_SPECS[kind]
        pkgs = list(spec["pip_packages"])
        self._set_task(kind, stage=f"安装 {', '.join(pkgs)}…", progress=5)
        cmd = [
            sys.executable, "-m", "pip", "install",
            "--disable-pip-version-check", "--no-input",
            *pkgs,
        ]
        creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, creationflags=creation)
        if r.returncode == 0:
            import site
            user_site = site.getusersitepackages()
            if user_site and os.path.isdir(user_site) and user_site not in sys.path:
                site.addsitedir(user_site)
            importlib.invalidate_caches()
        if r.returncode != 0 or not runtime_installed(kind):
            msg = (r.stderr or r.stdout or "pip 安装失败").strip().splitlines()
            tail = msg[-1][:140] if msg else f"请手动运行 pip install {' '.join(pkgs)}"
            raise RuntimeError(f"运行环境安装失败: {tail}")

    def _install_worker(self, kind: str) -> None:
        import updater
        spec = MODEL_SPECS[kind]
        mdir = self.model_dir(kind)
        try:
            repair_runtime = self.files_present(kind) and not runtime_installed(kind)
            self._ensure_runtime(kind)
            os.makedirs(mdir, exist_ok=True)
            files = () if repair_runtime and self.files_present(kind) else spec["files"]
            total_files = len(files)
            for idx, (remote_rel, local_name, max_bytes) in enumerate(files):
                dest = os.path.join(mdir, local_name)
                last_err: Exception | None = None
                self._set_task(kind, stage=f"下载 {local_name}…")
                for base in _MIRROR_BASES:
                    url = f"{base}/{spec['repo']}/resolve/main/{remote_rel}"
                    expected = [max_bytes]
                    try:
                        updater.download_file(
                            {"url": url, "accept": "application/octet-stream", "size": None, "sha256": None},
                            dest,
                            allowed_hosts=MODEL_HOSTS,
                            max_download=max_bytes,
                            progress=lambda done, ex=expected, i=idx, n=total_files: self._set_task(
                                kind,
                                progress=min(99, int(((i + min(0.95, done / max(1, ex[0]))) / n) * 90) + 8),
                            ),
                            on_total=lambda total, ex=expected: ex.__setitem__(0, total),
                        )
                        if os.path.getsize(dest) == 0:
                            raise ValueError(f"{local_name} 下载内容为空")
                        last_err = None
                        break
                    except Exception as exc:
                        last_err = exc
                if last_err is not None:
                    raise last_err
            if self._on_reset is not None:
                try:
                    self._on_reset(kind)
                except Exception:
                    pass
            if not self.files_present(kind):
                raise RuntimeError("语音模型文件不完整，请重新安装")
            self._set_task(kind, state="idle", progress=100, stage="已安装", error="")
        except Exception as exc:
            self._set_task(kind, state="error", stage="", error=str(exc)[:180])


_MGR_LOCK = threading.Lock()
_MGR_INSTANCES: dict[str, EnglishTtsModelManager] = {}


def model_manager(data_dir: str = "") -> EnglishTtsModelManager:
    """获取指定数据目录对应的语音模型管理器单例。"""
    key = os.path.abspath(str(data_dir or _default_data_dir() or "."))
    with _MGR_LOCK:
        mgr = _MGR_INSTANCES.get(key)
        if mgr is None:
            mgr = EnglishTtsModelManager(key)
            _MGR_INSTANCES[key] = mgr
        return mgr
