# -*- coding: utf-8 -*-
"""可选本地 ONNX 真语义向量（Embedding）与 Cross-Encoder 重排（Reranker）引擎。

设计原则：
1. 零强依赖：未安装 onnxruntime / numpy 或未放置本地模型文件时，静默返回不可用，自动回退纯标准库混合检索；
2. 内置纯 Python WordPiece 分词器，只需 vocab.txt + model.onnx（如 bge-small-zh-v1.5 / bge-reranker int8 量化版）；
3. 支持按 pid 维护增量向量缓存 archive_vec_<pid>.json，避免重复推理；
4. 支持单元测试注入轻量 mock 后端，完整校验向量融合与重排链路。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
from typing import Callable

_LOCK = threading.Lock()
_EMBED_CACHE: dict[str, "_OnnxEmbedder | None"] = {}
_RERANK_CACHE: dict[str, "_OnnxReranker | None"] = {}

# 可选测试/自定义钩子（默认 None，仅在测试或显式扩展时设置）
_CUSTOM_EMBED_FN: Callable[[list[str]], list[list[float]]] | None = None
_CUSTOM_RERANK_FN: Callable[[str, list[str]], list[float]] | None = None


def set_custom_backends(
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    rerank_fn: Callable[[str, list[str]], list[float]] | None = None,
) -> None:
    """注入自定义向量/重排函数（供测试或外挂本地推理服务使用；传 None 恢复默认 ONNX 探测）。"""
    global _CUSTOM_EMBED_FN, _CUSTOM_RERANK_FN
    _CUSTOM_EMBED_FN = embed_fn
    _CUSTOM_RERANK_FN = rerank_fn


def _is_cjk_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        (0x4E00 <= cp <= 0x9FFF)
        or (0x3400 <= cp <= 0x4DBF)
        or (0x20000 <= cp <= 0x2A6DF)
        or (0xF900 <= cp <= 0xFAFF)
    )


def _is_punct(ch: str) -> bool:
    cp = ord(ch)
    if (33 <= cp <= 47) or (58 <= cp <= 64) or (91 <= cp <= 96) or (123 <= cp <= 126):
        return True
    return unicodedata.category(ch).startswith("P")


class _WordPieceTokenizer:
    """轻量纯 Python WordPiece 分词器，兼容标准 BERT/BGE vocab.txt。"""

    def __init__(self, vocab_path: str):
        self.vocab: dict[str, int] = {}
        with open(vocab_path, "r", encoding="utf-8") as f:
            for idx, line in enumerate(f):
                tok = line.rstrip("\r\n")
                if tok:
                    self.vocab[tok] = idx
        self.unk_id = self.vocab.get("[UNK]", 100)
        self.cls_id = self.vocab.get("[CLS]", 101)
        self.sep_id = self.vocab.get("[SEP]", 102)
        self.pad_id = self.vocab.get("[PAD]", 0)

    def _basic_tokens(self, text: str) -> list[str]:
        buf: list[str] = []
        for ch in str(text or "").lower():
            if _is_cjk_char(ch) or _is_punct(ch):
                buf.append(" ")
                buf.append(ch)
                buf.append(" ")
            elif ch.isspace():
                buf.append(" ")
            else:
                buf.append(ch)
        return [t for t in "".join(buf).split() if t]

    def _wordpiece(self, token: str) -> list[int]:
        if token in self.vocab:
            return [self.vocab[token]]
        if len(token) > 64:
            return [self.unk_id]
        ids: list[int] = []
        start = 0
        n = len(token)
        while start < n:
            end = n
            cur_id = None
            while start < end:
                sub = token[start:end] if start == 0 else "##" + token[start:end]
                vid = self.vocab.get(sub)
                if vid is not None:
                    cur_id = vid
                    break
                end -= 1
            if cur_id is None:
                return [self.unk_id]
            ids.append(cur_id)
            start = end
        return ids

    def encode_single(self, text: str, max_len: int = 256) -> tuple[list[int], list[int], list[int]]:
        toks: list[int] = []
        for bt in self._basic_tokens(text):
            toks.extend(self._wordpiece(bt))
            if len(toks) >= max_len - 2:
                break
        toks = toks[: max_len - 2]
        ids = [self.cls_id] + toks + [self.sep_id]
        mask = [1] * len(ids)
        ttype = [0] * len(ids)
        return ids, mask, ttype

    def encode_pair(self, text_a: str, text_b: str, max_len: int = 384) -> tuple[list[int], list[int], list[int]]:
        a_ids: list[int] = []
        for bt in self._basic_tokens(text_a):
            a_ids.extend(self._wordpiece(bt))
            if len(a_ids) >= max_len // 3:
                break
        b_ids: list[int] = []
        limit_b = max(16, max_len - len(a_ids) - 3)
        for bt in self._basic_tokens(text_b):
            b_ids.extend(self._wordpiece(bt))
            if len(b_ids) >= limit_b:
                break
        a_ids = a_ids[: max_len // 3]
        b_ids = b_ids[: max(16, max_len - len(a_ids) - 3)]
        ids = [self.cls_id] + a_ids + [self.sep_id] + b_ids + [self.sep_id]
        mask = [1] * len(ids)
        ttype = [0] * (len(a_ids) + 2) + [1] * (len(b_ids) + 1)
        return ids, mask, ttype


class _OnnxEmbedder:
    def __init__(self, model_dir: str):
        import numpy as np  # type: ignore
        import onnxruntime as ort  # type: ignore

        self._np = np
        model_path = os.path.join(model_dir, "model.onnx")
        vocab_path = os.path.join(model_dir, "vocab.txt")
        self.tok = _WordPieceTokenizer(vocab_path)
        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2)))
        self.sess = ort.InferenceSession(model_path, sess_options=sess_opts, providers=["CPUExecutionProvider"])
        self.input_names = {inp.name for inp in self.sess.get_inputs()}

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        np = self._np
        encoded = [self.tok.encode_single(t) for t in texts]
        max_len = max(len(x[0]) for x in encoded)
        pad_id = self.tok.pad_id
        ids_mat = np.full((len(texts), max_len), pad_id, dtype=np.int64)
        mask_mat = np.zeros((len(texts), max_len), dtype=np.int64)
        type_mat = np.zeros((len(texts), max_len), dtype=np.int64)
        for i, (ids, mask, ttype) in enumerate(encoded):
            L = len(ids)
            ids_mat[i, :L] = ids
            mask_mat[i, :L] = mask
            type_mat[i, :L] = ttype
        feeds = {}
        if "input_ids" in self.input_names:
            feeds["input_ids"] = ids_mat
        if "attention_mask" in self.input_names:
            feeds["attention_mask"] = mask_mat
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = type_mat
        outputs = self.sess.run(None, feeds)
        arr = outputs[0]
        if arr.ndim == 3:
            # mean pooling over valid tokens
            m = mask_mat[:, :, None].astype(np.float32)
            pooled = (arr * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
        else:
            pooled = arr.astype(np.float32)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        pooled = pooled / np.maximum(norms, 1e-9)
        return [[round(float(v), 5) for v in row] for row in pooled]


class _OnnxReranker:
    def __init__(self, model_dir: str):
        import numpy as np  # type: ignore
        import onnxruntime as ort  # type: ignore

        self._np = np
        model_path = os.path.join(model_dir, "model.onnx")
        vocab_path = os.path.join(model_dir, "vocab.txt")
        self.tok = _WordPieceTokenizer(vocab_path)
        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2)))
        self.sess = ort.InferenceSession(model_path, sess_options=sess_opts, providers=["CPUExecutionProvider"])
        self.input_names = {inp.name for inp in self.sess.get_inputs()}

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        np = self._np
        encoded = [self.tok.encode_pair(query, p) for p in passages]
        max_len = max(len(x[0]) for x in encoded)
        pad_id = self.tok.pad_id
        ids_mat = np.full((len(passages), max_len), pad_id, dtype=np.int64)
        mask_mat = np.zeros((len(passages), max_len), dtype=np.int64)
        type_mat = np.zeros((len(passages), max_len), dtype=np.int64)
        for i, (ids, mask, ttype) in enumerate(encoded):
            L = len(ids)
            ids_mat[i, :L] = ids
            mask_mat[i, :L] = mask
            type_mat[i, :L] = ttype
        feeds = {}
        if "input_ids" in self.input_names:
            feeds["input_ids"] = ids_mat
        if "attention_mask" in self.input_names:
            feeds["attention_mask"] = mask_mat
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = type_mat
        logits = self.sess.run(None, feeds)[0]
        scores: list[float] = []
        for row in logits:
            val = float(row[0]) if hasattr(row, "__len__") else float(row)
            # sigmoid 映射到 (0, 1)
            if val >= 0:
                s = 1.0 / (1.0 + math.exp(-val))
            else:
                ez = math.exp(val)
                s = ez / (1.0 + ez)
            scores.append(s)
        return scores


def _models_root(data_dir: str) -> str:
    env_dir = os.environ.get("OIT_SEMANTIC_MODELS_DIR", "").strip()
    if env_dir and os.path.isdir(env_dir):
        return env_dir
    if data_dir:
        cand = os.path.join(data_dir, "models")
        if os.path.isdir(cand):
            return cand
    return ""


def _get_embedder(data_dir: str) -> _OnnxEmbedder | None:
    root = _models_root(data_dir)
    if not root:
        return None
    mdir = os.path.join(root, "embedding")
    if not (os.path.isfile(os.path.join(mdir, "model.onnx")) and os.path.isfile(os.path.join(mdir, "vocab.txt"))):
        return None
    with _LOCK:
        if mdir in _EMBED_CACHE:
            return _EMBED_CACHE[mdir]
        try:
            inst = _OnnxEmbedder(mdir)
        except Exception:
            inst = None
        _EMBED_CACHE[mdir] = inst
        return inst


def _get_reranker(data_dir: str) -> _OnnxReranker | None:
    root = _models_root(data_dir)
    if not root:
        return None
    mdir = os.path.join(root, "reranker")
    if not (os.path.isfile(os.path.join(mdir, "model.onnx")) and os.path.isfile(os.path.join(mdir, "vocab.txt"))):
        return None
    with _LOCK:
        if mdir in _RERANK_CACHE:
            return _RERANK_CACHE[mdir]
        try:
            inst = _OnnxReranker(mdir)
        except Exception:
            inst = None
        _RERANK_CACHE[mdir] = inst
        return inst


def embedding_available(data_dir: str = "") -> bool:
    return _CUSTOM_EMBED_FN is not None or _get_embedder(data_dir) is not None


def reranker_available(data_dir: str = "") -> bool:
    return _CUSTOM_RERANK_FN is not None or _get_reranker(data_dir) is not None


def embed_texts(texts: list[str], data_dir: str = "") -> list[list[float]] | None:
    """批量计算归一化语义向量；若本地引擎未就绪则返回 None。"""
    if not texts:
        return []
    if _CUSTOM_EMBED_FN is not None:
        try:
            return _CUSTOM_EMBED_FN(texts)
        except Exception:
            return None
    emb = _get_embedder(data_dir)
    if emb is None:
        return None
    try:
        return emb.embed(texts)
    except Exception:
        return None


def rerank_passages(query: str, passages: list[str], data_dir: str = "") -> list[float] | None:
    """用本地 Cross-Encoder 对候选片段精排打分；未就绪返回 None。"""
    if not passages:
        return []
    if _CUSTOM_RERANK_FN is not None:
        try:
            return _CUSTOM_RERANK_FN(query, passages)
        except Exception:
            return None
    rr = _get_reranker(data_dir)
    if rr is None:
        return None
    try:
        return rr.score(query, passages)
    except Exception:
        return None


def cosine_sim(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = 0.0
    n1 = 0.0
    n2 = 0.0
    for a, b in zip(v1, v2):
        dot += a * b
        n1 += a * a
        n2 += b * b
    if n1 <= 1e-12 or n2 <= 1e-12:
        return 0.0
    return dot / math.sqrt(n1 * n2)


def _text_hash(text: str) -> str:
    return hashlib.sha1(str(text or "").encode("utf-8", errors="ignore")).hexdigest()[:16]


def vec_cache_path(data_dir: str, pid: str) -> str:
    if not data_dir or not pid:
        return ""
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(pid))
    return os.path.join(data_dir, f"archive_vec_{safe}.json") if safe else ""


def clear_vec_cache(data_dir: str, pid: str) -> None:
    path = vec_cache_path(data_dir, pid)
    if path and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _embed_model_fingerprint(data_dir: str) -> str:
    """向量模型指纹：换了模型旧的缓存向量就必须作废，不然两套向量空间会混在一起算相似度。"""
    if _CUSTOM_EMBED_FN is not None:
        mod = getattr(_CUSTOM_EMBED_FN, "__module__", "")
        qual = getattr(_CUSTOM_EMBED_FN, "__qualname__", getattr(_CUSTOM_EMBED_FN, "__name__", "fn"))
        return f"custom:{mod}.{qual}@{id(_CUSTOM_EMBED_FN)}"
    root = _models_root(data_dir)
    if not root:
        return ""
    try:
        st = os.stat(os.path.join(root, "embedding", "model.onnx"))
    except OSError:
        return ""
    return f"{st.st_size}:{st.st_mtime_ns}"


def embed_texts_cached(data_dir: str, pid: str, texts: list[str]) -> list[list[float]] | None:
    """带磁盘增量缓存的批量向量计算；仅对未缓存文本推理，避免重复消耗 CPU。"""
    if not embedding_available(data_dir):
        return None
    if not texts:
        return []
    path = vec_cache_path(data_dir, pid)
    fingerprint = _embed_model_fingerprint(data_dir)
    cache: dict[str, list[float]] = {}
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if (isinstance(raw, dict) and raw.get("model") == fingerprint
                        and isinstance(raw.get("vectors"), dict)):
                    cache = raw["vectors"]
        except (OSError, ValueError):
            cache = {}

    hashes = [_text_hash(t) for t in texts]
    missing_idx: list[int] = []
    missing_texts: list[str] = []
    seen_missing: set[str] = set()
    for i, h in enumerate(hashes):
        if h not in cache and h not in seen_missing:
            seen_missing.add(h)
            missing_idx.append(i)
            missing_texts.append(texts[i])

    if missing_texts:
        vecs = embed_texts(missing_texts, data_dir=data_dir)
        if vecs is None or len(vecs) != len(missing_texts):
            return None
        for idx, vec in zip(missing_idx, vecs):
            cache[hashes[idx]] = [round(float(x), 4) for x in vec]
        # 控制缓存体积（最多保留 6000 条）
        if len(cache) > 6000:
            keep_keys = list(cache.keys())[-6000:]
            cache = {k: cache[k] for k in keep_keys}
        if path:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"model": fingerprint, "vectors": cache}, f, ensure_ascii=False)
            except OSError:
                pass

    return [cache.get(h, []) for h in hashes]


# ══════════════ 可选 ONNX 模型一键下载与管理（供「设置 → 额外功能」调用） ══════════════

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

MODEL_SPECS: dict[str, dict] = {
    "embedding": {
        "name": "语义向量模型 (bge-small-zh)",
        "repo": "Xenova/bge-small-zh-v1.5",
        "files": (
            ("onnx/model_quantized.onnx", "model.onnx", 80 * 1024 * 1024),
            ("vocab.txt", "vocab.txt", 4 * 1024 * 1024),
        ),
    },
    "reranker": {
        "name": "两阶段精排模型 (bge-reranker-base)",
        "repo": "Xenova/bge-reranker-base",
        "files": (
            ("onnx/model_quantized.onnx", "model.onnx", 450 * 1024 * 1024),
            ("vocab.txt", "vocab.txt", 8 * 1024 * 1024),
        ),
    },
}

_MIRROR_BASES = (
    "https://hf-mirror.com",
    "https://huggingface.co",
)


def runtime_installed() -> bool:
    """检查当前 Python 环境是否已安装 onnxruntime 与 numpy。"""
    return importlib.util.find_spec("onnxruntime") is not None and importlib.util.find_spec("numpy") is not None


def reset_loaded_models() -> None:
    """清空内存中的 ONNX 会话缓存，使新安装或卸载的模型立即生效。"""
    with _LOCK:
        _EMBED_CACHE.clear()
        _RERANK_CACHE.clear()


class SemanticModelManager:
    """桌面端可选本地 ONNX 模型下载、依赖安装与卸载管理器。"""

    def __init__(self, data_dir: str):
        self.data_dir = str(data_dir or "")
        self._lock = threading.Lock()
        self._tasks: dict[str, dict] = {
            k: {"state": "idle", "progress": 0, "stage": "", "error": ""}
            for k in MODEL_SPECS
        }

    def models_dir(self) -> str:
        env_dir = os.environ.get("OIT_SEMANTIC_MODELS_DIR", "").strip()
        if env_dir:
            return env_dir
        return os.path.join(self.data_dir, "models") if self.data_dir else ""

    def model_dir(self, kind: str) -> str:
        root = self.models_dir()
        return os.path.join(root, kind) if root else ""

    def is_installed(self, kind: str) -> bool:
        mdir = self.model_dir(kind)
        return bool(
            mdir
            and os.path.isfile(os.path.join(mdir, "model.onnx"))
            and os.path.isfile(os.path.join(mdir, "vocab.txt"))
        )

    def status(self) -> dict:
        rt_ok = runtime_installed()
        out: dict = {"runtime_ok": rt_ok, "models_dir": self.models_dir(), "models": {}}
        with self._lock:
            for kind, spec in MODEL_SPECS.items():
                st = dict(self._tasks[kind])
                st["name"] = spec["name"]
                st["installed"] = self.is_installed(kind)
                out["models"][kind] = st
        return out

    def start_install(self, kind: str) -> None:
        if kind not in MODEL_SPECS:
            raise ValueError(f"未知模型类型: {kind}")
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
        mdir = self.model_dir(kind)
        reset_loaded_models()
        if mdir and os.path.isdir(mdir):
            shutil.rmtree(mdir, ignore_errors=True)

    def _set_task(self, kind: str, **kw) -> None:
        with self._lock:
            self._tasks[kind].update(kw)

    def _ensure_runtime(self, kind: str) -> None:
        if runtime_installed():
            return
        self._set_task(kind, stage="安装 onnxruntime / numpy…", progress=5)
        cmd = [
            sys.executable, "-m", "pip", "install",
            "--disable-pip-version-check", "--no-input",
            "onnxruntime", "numpy",
        ]
        creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, creationflags=creation)
        if r.returncode != 0 or not runtime_installed():
            msg = (r.stderr or r.stdout or "pip 安装失败").strip().splitlines()
            tail = msg[-1][:140] if msg else "请手动运行 pip install onnxruntime numpy"
            raise RuntimeError(f"运行环境安装失败: {tail}")

    def _install_worker(self, kind: str) -> None:
        import updater
        spec = MODEL_SPECS[kind]
        mdir = self.model_dir(kind)
        try:
            self._ensure_runtime(kind)
            os.makedirs(mdir, exist_ok=True)
            files = spec["files"]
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
                        last_err = None
                        break
                    except Exception as exc:
                        last_err = exc
                if last_err is not None:
                    raise RuntimeError(f"下载 {local_name} 失败: {last_err}") from last_err
            reset_loaded_models()
            self._set_task(kind, state="done", progress=100, stage="已安装", error="")
        except Exception as exc:
            self._set_task(kind, state="error", error=str(exc)[:200])


_MANAGERS: dict[str, SemanticModelManager] = {}


def model_manager(data_dir: str) -> SemanticModelManager:
    key = os.path.abspath(data_dir) if data_dir else ""
    inst = _MANAGERS.get(key)
    if inst is None:
        inst = SemanticModelManager(data_dir)
        _MANAGERS[key] = inst
    return inst
