# -*- coding: utf-8 -*-
"""文件通道: 安装包 / 录像 / 照片的发送与接收, 删除与停止录像的同步.

从 devsync.py 的 SyncService 拆出来; 状态仍然全在实例的 self 上.
"""

import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import tempstore
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from devsync.devsync_crypto import (
    P, SealError, accept_proof, dh_keypair, dh_shared, file_key, file_xor, pair_code, seal, unseal
)
from devsync.devsync_util import *


def _safe_stderr(msg: str):
    """pythonw 无控制台时 sys.stderr 为 None，安全写入以免二次抛 AttributeError 刷爆 crash.log。"""
    err = getattr(sys, "stderr", None)
    if err is None:
        return
    try:
        err.write(msg)
    except Exception:
        pass


class TransferMixin:
    def _voice_inventory(self):
        return {key: {"audio": os.path.isfile(path), "played": os.path.isfile(path + ".played")}
                for key, path in _call(self.local, "voice_files", {}).items()}

    def _send_voices(self, peer_id, snap):
        """清单随快照走，缺失的音频走已有加密文件通道，不占文档体积。"""
        remote = snap.get("voices")
        if not isinstance(remote, dict):
            return  # 旧版本不支持自动接收语音。
        with self.lock:
            busy = self._voice_sending
            if peer_id in busy:
                return
            busy.add(peer_id)

        def work():
            try:
                files = self.runner.call(lambda: _call(self.local, "voice_files", {}))
                for key, path in files.items():
                    if self.dead or peer_id not in self.peers():
                        break
                    entry = remote.get(key)
                    if isinstance(entry, dict) and entry.get("audio") is not True and os.path.isfile(path):
                        try:
                            self.send_file(peer_id, path, voice=key)
                        except Exception:
                            pass  # 下轮同步会再次比较清单并重试。
            finally:
                with self.lock:
                    busy.discard(peer_id)
        threading.Thread(target=work, name="oit-voice-sync", daemon=True).start()

    def _receive_voice(self, peer_id, offer):
        key = offer["voice"]
        files = self.runner.call(lambda: _call(self.local, "voice_files", {}))
        if key not in files or os.path.isfile(files[key]):
            return "unneeded"
        with self.lock:
            busy = self._voice_receiving
            if key in busy:
                return "busy"
            busy.add(key)

        def work():
            folder = None
            try:
                folder = tempstore.mkdtemp("misc", prefix="voice_sync_")
                dest = os.path.join(folder, "audio.mp3")
                self.fetch_file(peer_id, offer, dest)
                # 下载期间可能清空聊天或解除绑定，落盘前再次核对。
                if peer_id in self.peers():
                    self.runner.call(lambda: _call(self.local, "voice_received", None, key, dest))
            except Exception:
                pass
            finally:
                if folder:
                    shutil.rmtree(folder, ignore_errors=True)
                with self.lock:
                    busy.discard(key)
        threading.Thread(target=work, name="oit-voice-receive", daemon=True).start()
        return ""

    def _attempt_media_store(self):
        """获取本机 AttemptMediaStore；未挂载 data_dir 或加载失败时返回 None。"""
        try:
            data_dir = os.path.dirname(self.file)
            if not data_dir:
                return None
            from course.attempt_media import AttemptMediaStore
            return AttemptMediaStore(data_dir)
        except Exception:
            return None

    def _course_media_inventory(self) -> dict:
        """导出课程答题图片轻量清单：{sha256: {"thumb": bool, "orig": bool}}。"""
        fn = getattr(self.local, "course_media_inventory", None)
        if callable(fn):
            try:
                inv = fn()
                if isinstance(inv, dict):
                    return inv
            except Exception:
                pass
        store = self._attempt_media_store()
        if store is None:
            return {}
        try:
            idx = store._load_index()
            out = {}
            for sha in (idx.get("items") or {}).keys():
                h = str(sha or "").strip().lower()
                if not re.fullmatch(r"[0-9a-f]{64}", h):
                    continue
                out[h] = {
                    "thumb": store.has_blob(h, kind="thumb"),
                    "orig": store.has_blob(h, kind="orig"),
                }
            return out
        except Exception:
            return {}

    def _send_course_media(self, peer_id, want=None, snap=None):
        """复用既有加密文件通道静默推送课程媒体。

        - L1 (thumb)：当 snap 中包含 course_media 清单时，自动把对端缺失的缩略图推送过去（并发上限 2）。
        - L2 (orig / thumb)：按 want 列表（[{"sha256": ..., "kind": "orig"|"thumb"}] 或哈希字符串）按需推送。
        - 对端缺少 course_media 字段时静默跳过，兼容旧版本。
        """
        tasks: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        store = self._attempt_media_store()
        if store is None:
            return 0

        if want is not None:
            items = want if isinstance(want, (list, tuple)) else []
            for it in items[:20]:
                if isinstance(it, str):
                    sha, kind = it.strip().lower(), "orig"
                elif isinstance(it, dict):
                    sha = str(it.get("sha256") or it.get("hash") or "").strip().lower()
                    kind = "thumb" if str(it.get("kind") or "orig").strip().lower() == "thumb" else "orig"
                else:
                    continue
                if not re.fullmatch(r"[0-9a-f]{64}", sha):
                    continue
                if (sha, kind) in seen:
                    continue
                if store.has_blob(sha, kind=kind):
                    seen.add((sha, kind))
                    tasks.append((sha, kind))
        elif isinstance(snap, dict):
            remote = snap.get("course_media")
            if not isinstance(remote, dict):
                return 0  # 旧版本对端没有 course_media 字段，静默跳过
            # 兼容旧版数组清单 {"orig": [...], "thumb": [...]} 与标准清单 {sha: {"thumb": bool, "orig": bool}}
            norm_remote: dict[str, dict[str, bool]] = {}
            if any(k in remote for k in ("orig", "thumb")) and (
                isinstance(remote.get("orig"), list) or isinstance(remote.get("thumb"), list)
            ):
                for kind_key in ("orig", "thumb"):
                    arr = remote.get(kind_key)
                    if not isinstance(arr, list):
                        continue
                    for item in arr:
                        h = str(item or "").strip().lower()
                        if not re.fullmatch(r"[0-9a-f]{64}", h):
                            continue
                        norm_remote.setdefault(h, {"thumb": False, "orig": False})[kind_key] = True
            else:
                for h_raw, meta_raw in remote.items():
                    h = str(h_raw or "").strip().lower()
                    if not re.fullmatch(r"[0-9a-f]{64}", h) or not isinstance(meta_raw, dict):
                        continue
                    norm_remote[h] = {
                        "thumb": meta_raw.get("thumb") is True,
                        "orig": meta_raw.get("orig") is True,
                    }
            local_inv = self._course_media_inventory()
            for sha, meta in local_inv.items():
                if not re.fullmatch(r"[0-9a-f]{64}", str(sha)):
                    continue
                if not (isinstance(meta, dict) and meta.get("thumb")):
                    continue
                r_meta = norm_remote.get(sha)
                if isinstance(r_meta, dict) and r_meta.get("thumb") is True:
                    continue
                if (sha, "thumb") not in seen and store.has_blob(sha, kind="thumb"):
                    seen.add((sha, "thumb"))
                    tasks.append((sha, "thumb"))
        else:
            return 0

        if not tasks:
            return 0

        sem = getattr(self, "_course_media_sem", None)
        if sem is None:
            sem = threading.Semaphore(2)
            self._course_media_sem = sem
        auto_push = want is None
        now_mono = time.monotonic()
        with self.lock:
            busy = self.__dict__.setdefault("_course_media_sending", set())
            backoff = self.__dict__.setdefault("_course_media_backoff", {})
            queued = []
            for sha, kind in tasks:
                key = (peer_id, sha, kind)
                if key in busy:
                    continue
                if auto_push:
                    rec = backoff.get(key)
                    if rec and now_mono < rec[1]:
                        continue
                busy.add(key)
                queued.append((sha, kind))
        if not queued:
            return 0

        def _mark_backoff(key, ok: bool):
            with self.lock:
                bo = self.__dict__.setdefault("_course_media_backoff", {})
                if ok:
                    bo.pop(key, None)
                    return
                fails = int((bo.get(key) or (0, 0.0))[0]) + 1
                wait = CMEDIA_BACKOFF_STEPS_S[min(fails - 1, len(CMEDIA_BACKOFF_STEPS_S) - 1)]
                bo[key] = (fails, time.monotonic() + wait)

        def _push_one(sha: str, kind: str):
            folder = None
            key = (peer_id, sha, kind)
            try:
                if self.dead or peer_id not in self.peers():
                    return
                sem.acquire()
                try:
                    if self.dead or peer_id not in self.peers():
                        return
                    raw, mime = store.read_bytes(sha, kind=kind)
                    ext = ".jpg" if "jpeg" in (mime or "") else (".png" if "png" in (mime or "") else ".bin")
                    folder = tempstore.mkdtemp("misc", prefix="cmedia_tx_")
                    tmp_path = os.path.join(folder, f"{sha}_{kind}{ext}")
                    with open(tmp_path, "wb") as f:
                        f.write(raw)
                    res = self.send_file(
                        peer_id,
                        tmp_path,
                        course_media={"sha256": sha, "kind": kind, "mime": mime or ""},
                    )
                    if res in ("sent", "already"):
                        _mark_backoff(key, True)
                    else:
                        _mark_backoff(key, False)
                        with self.lock:
                            self._course_media_tx_fail = int(getattr(self, "_course_media_tx_fail", 0)) + 1
                        _safe_stderr(f"[devsync] course_media push {sha[:12]}:{kind} -> {res}\n")
                finally:
                    sem.release()
            except Exception as exc:
                _mark_backoff(key, False)
                with self.lock:
                    self._course_media_tx_fail = int(getattr(self, "_course_media_tx_fail", 0)) + 1
                _safe_stderr(f"[devsync] course_media push {sha[:12]}:{kind} failed: {exc}\n")
            finally:
                if folder:
                    shutil.rmtree(folder, ignore_errors=True)
                with self.lock:
                    busy.discard(key)

        for sha, kind in queued:
            threading.Thread(
                target=_push_one,
                args=(sha, kind),
                name=f"oit-cmedia-tx-{kind}",
                daemon=True,
            ).start()
        return len(queued)

    def _receive_course_media(self, peer_id, offer):
        """静默接收课程媒体：校验 SHA-256 后写入 AttemptMediaStore，不弹“收到文件”提示。"""
        cm = offer.get("course_media")
        if not isinstance(cm, dict):
            return "bad-request"
        sha = str(cm.get("sha256") or "").strip().lower()
        kind = "thumb" if str(cm.get("kind") or "orig").strip().lower() == "thumb" else "orig"
        mime = str(cm.get("mime") or "").strip().lower()[:64]
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            return "bad-request"
        store = self._attempt_media_store()
        if store is None:
            return "unsupported"
        if store.has_blob(sha, kind=kind):
            return "already"
        key = (sha, kind)
        with self.lock:
            busy = self.__dict__.setdefault("_course_media_receiving", set())
            if key in busy:
                return "busy"
            busy.add(key)

        def work():
            folder = None
            try:
                folder = tempstore.mkdtemp("misc", prefix="cmedia_rx_")
                dest = os.path.join(folder, f"{sha}_{kind}.bin")
                self.fetch_file(peer_id, offer, dest)
                if peer_id not in self.peers():
                    return
                with open(dest, "rb") as f:
                    raw = f.read()
                if kind == "orig":
                    actual = hashlib.sha256(raw).hexdigest()
                    if actual != sha:
                        return
                    store.put_bytes(raw, mime=mime, make_thumb=True)
                else:
                    # thumb 文件传输本身的完整性已在 fetch_file 中对照 offer["sha256"] 校验
                    if hashlib.sha256(raw).hexdigest() != offer.get("sha256"):
                        return
                    from course.attempt_media import _atomic_write_bytes, _ext_for_mime, seal_media
                    t_ext = _ext_for_mime(mime or "image/jpeg", raw)
                    t_path = store._blob_path("thumb", sha, t_ext)
                    with store._lock:
                        _atomic_write_bytes(t_path, seal_media(raw))
                        idx = store._load_index()
                        item = idx["items"].setdefault(sha, {"sha256": sha})
                        item["thumb_rel"] = os.path.relpath(t_path, store.root).replace("\\", "/")
                        if mime:
                            item["thumb_mime"] = mime
                        item["updated_at"] = int(time.time())
                        store._save_index()
            except Exception as exc:
                with self.lock:
                    self._course_media_rx_fail = int(getattr(self, "_course_media_rx_fail", 0)) + 1
                _safe_stderr(f"[devsync] course_media recv {sha[:12]}:{kind} failed: {exc}\n")
            finally:
                if folder:
                    shutil.rmtree(folder, ignore_errors=True)
                with self.lock:
                    busy.discard(key)

        threading.Thread(target=work, name=f"oit-cmedia-rx-{kind}", daemon=True).start()
        return ""

    def offer_update(self, peer_id: str, path: str, platform: str, version: str) -> str:
        """把安装包发给一台设备: 先发签名的说明 (平台, 版本, 大小, SHA-256, 取件码), 对方再来取文件,
        取到后核对大小和 SHA-256. 返回 'sent', 或对方不要的原因 (platform / not-newer / dev …)."""
        p = self.peers().get(peer_id)
        if not p:
            return "unpaired"
        size = os.path.getsize(path)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
        token = secrets.token_hex(16)
        now = time.time()
        with self.lock:
            self.offers = {t: v for t, v in self.offers.items() if v[1] > now}
            self.offers[token] = (path, now + OFFER_TTL)
        env = seal(bytes.fromhex(p["key"]), self.my_id, {"offer": {
            "platform": platform, "version": version, "sha256": h.hexdigest(), "size": size,
            "token": token, "name": os.path.basename(path)}})
        st, reply = self._http(p["addr"], p["port"], "POST", "/oit/v1/offer", env, timeout=10.0)
        if st == 401:
            raise RuntimeError("unpaired")
        if st != 200:
            raise RuntimeError(reply.get("error") or f"HTTP {st}")
        return "sent" if reply.get("ok") else str(reply.get("why") or "declined")


    def offer_file(self, token: str):
        return self.offer_get(token)[0]


    def offer_get(self, token: str):
        """(文件, 加密用的 (密钥, nonce) 或 None); 没有 / 过期了是 (None, None)."""
        with self.lock:
            v = self.offers.get(token)
        if v and v[1] > time.time() and os.path.isfile(v[0]):
            return v[0], (v[2] if len(v) > 2 else None)
        return None, None


    def send_file(self, peer_id: str, path: str, cid: str = "", kind: str = "", final: bool = False, voice: str = "", course_media: dict = None) -> str:
        """后台线程: 先发签名的说明 (文件名, 大小, SHA-256, 取件码, nonce), 对方同意后来取 (内容加密传).
        cid: 不为空时这是合约录像 (MECHANICS 18.8), 对方自动收下 (不问用户存到哪里): kind = camera / screen;
        final=True 时是合约主人合并好的最终录像 (对方直接存进 merged 展示), 否则是片段 (发给主人合并).
        voice 不为空时自动接收为聊天语音缓存，等待取件确认后再传下一条。
        course_media 不为空时静默同步课程答题图片（L1 thumb / L2 orig），不弹收到文件提示。
        返回 'sent', 或对方不要的原因 ('old' = 对方的 OIT 太旧)."""
        p = self.peers().get(peer_id)
        if not p:
            return "unpaired"
        size = os.path.getsize(path)
        if not 0 < size <= FILE_MAX:
            return "size"
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
        token, nonce = secrets.token_hex(16), secrets.token_bytes(16)
        k = bytes.fromhex(p["key"])
        now = time.time()
        with self.lock:
            self.offers = {t: v for t, v in self.offers.items() if v[1] > now}
            self.offers[token] = (path, now + OFFER_TTL, (file_key(k), nonce), bool(voice or cid or course_media))
        offer = {"name": os.path.basename(path), "size": size, "sha256": h.hexdigest(),
                 "token": token, "nonce": nonce.hex()}
        if cid:
            offer["cid"] = str(cid)
            offer["kind"] = "camera" if kind == "camera" else "screen"
            if final:
                offer["final"] = True
        if voice:
            offer["voice"] = voice
        if isinstance(course_media, dict) and course_media.get("sha256"):
            offer["course_media"] = {
                "sha256": str(course_media["sha256"]).strip().lower(),
                "kind": "thumb" if str(course_media.get("kind") or "orig").strip().lower() == "thumb" else "orig",
                "mime": str(course_media.get("mime") or "")[:64],
            }
        env = seal(k, self.my_id, {"send": offer})
        st, reply = self._http(p["addr"], p["port"], "POST", "/oit/v1/send", env, timeout=10.0)
        if st == 404:
            return "old"
        if st == 401:
            raise RuntimeError("unpaired")
        if st != 200:
            raise RuntimeError(reply.get("error") or f"HTTP {st}")
        if not reply.get("ok") and reply.get("why") == "already":
            with self.lock:
                self.offers.pop(token, None)
            return "sent"
        if (voice or cid or course_media) and reply.get("ok"):
            wait_sec = 90 if cid else (10 if course_media else 35)
            end = time.monotonic() + wait_sec
            got = False
            while time.monotonic() < end:
                with self.lock:
                    if token not in self.offers:
                        got = True
                        break
                if self.dead or peer_id not in self.peers():
                    break
                time.sleep(.1)
            if cid and not got:
                return "timeout"
            if course_media and not got:
                return "timeout"
        return "sent" if reply.get("ok") else str(reply.get("why") or "declined")


    def del_recording(self, cid: str, kind: str):
        """删掉某个合约某一路合并好的录像时, 通知所有绑定的设备也删 (MECHANICS 18.8). 后台线程里调用."""
        cid = re.sub(r"[^0-9A-Za-z]", "", str(cid))[:24]
        kind = "camera" if kind == "camera" else "screen"
        for pid, p in list(self.peers().items()):
            env = seal(bytes.fromhex(p["key"]), self.my_id, {"recdel": {"cid": cid, "kind": kind}})
            try:
                self._http(p["addr"], p["port"], "POST", "/oit/v1/recdel", env, timeout=5.0)
            except Exception:       # noqa: BLE001
                pass


    def stop_recording(self, cid: str):
        """终止整个录制过程 (MECHANICS 18.8): 通知所有绑定设备停止录像 (违反随合约同步). 后台线程里调用."""
        cid = re.sub(r"[^0-9A-Za-z]", "", str(cid))[:24]
        for pid, p in list(self.peers().items()):
            env = seal(bytes.fromhex(p["key"]), self.my_id, {"recstop": {"cid": cid}})
            try:
                self._http(p["addr"], p["port"], "POST", "/oit/v1/recstop", env, timeout=5.0)
            except Exception:       # noqa: BLE001
                pass


    def _on_recstop(self, env: dict):
        """别的设备终止了录制: 本机也停."""
        pid = str(env.get("from"))
        p = self.peers().get(pid)
        if not p:
            return 401, {"error": "unpaired"}
        try:
            raw = unseal(bytes.fromhex(p["key"]), env)["recstop"]
            cid = re.sub(r"[^0-9A-Za-z]", "", str(raw["cid"]))[:24]
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        fn = getattr(self.local, "rec_stop", None)
        if fn is not None:
            try:
                self.runner.call(lambda: fn(cid))
            except Exception:       # noqa: BLE001
                pass
        return 200, {"ok": True}


    def _on_recdel(self, env: dict):
        """别的设备删了某个录像: 本机也删掉对应的 (按 合约 id + 路)."""
        pid = str(env.get("from"))
        p = self.peers().get(pid)
        if not p:
            return 401, {"error": "unpaired"}
        try:
            raw = unseal(bytes.fromhex(p["key"]), env)["recdel"]
            cid = re.sub(r"[^0-9A-Za-z]", "", str(raw["cid"]))[:24]
            kind = "camera" if str(raw.get("kind")) == "camera" else "screen"
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        fn = getattr(self.local, "rec_deleted", None)
        if fn is not None:
            try:
                self.runner.call(lambda: fn(cid, kind))
            except Exception:       # noqa: BLE001
                pass
        return 200, {"ok": True}


    def _on_send(self, env: dict):
        """别的设备要发文件过来: 核对说明, 交给本机 (问用户存到哪里 / 直接存), 本机决定后再来取 (fetch_file)."""
        pid = str(env.get("from"))
        p = self.peers().get(pid)
        if not p:
            return 401, {"error": "unpaired"}
        try:
            raw = unseal(bytes.fromhex(p["key"]), env)["send"]
            o = {"name": str(raw["name"]), "size": int(raw["size"]), "sha256": str(raw["sha256"]),
                 "token": str(raw["token"]), "nonce": str(raw["nonce"])}
            if "voice" in raw:
                o["voice"] = str(raw["voice"])
            if isinstance(raw.get("course_media"), dict):
                cm_raw = raw["course_media"]
                o["course_media"] = {
                    "sha256": str(cm_raw.get("sha256") or "").strip().lower(),
                    "kind": "thumb" if str(cm_raw.get("kind") or "orig").strip().lower() == "thumb" else "orig",
                    "mime": str(cm_raw.get("mime") or "")[:64],
                }
            if raw.get("cid"):
                o["cid"] = re.sub(r"[^0-9A-Za-z]", "", str(raw["cid"]))[:24]
                o["kind"] = "camera" if str(raw.get("kind")) == "camera" else "screen"
                o["final"] = bool(raw.get("final"))
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        if not (0 < o["size"] <= FILE_MAX) or not re.fullmatch(r"[0-9a-f]{64}", o["sha256"]) \
                or not re.fullmatch(r"[0-9a-f]{32}", o["token"]) or not re.fullmatch(r"[0-9a-f]{32}", o["nonce"]):
            return 400, {"error": "bad-request"}
        o["name"] = safe_name(o["name"])
        if "voice" in o:
            if not re.fullmatch(r"[0-9a-f]{64}/[0-9a-f]{64}", o["voice"]):
                return 400, {"error": "bad-request"}
            why = self._receive_voice(pid, o)
            return 200, {"ok": not why, "why": why}
        if "course_media" in o:
            why = self._receive_course_media(pid, o)
            if why == "bad-request":
                return 400, {"error": "bad-request"}
            return 200, {"ok": not why, "why": why}
        # 刻痕的录屏片段 (18.8): 合约主人自动收下合并, 不问用户存到哪里
        if o.get("cid"):
            fn = getattr(self.local, "rec_offered", None)
            if fn is None:
                return 200, {"ok": False, "why": "unsupported"}
            try:
                why = self.runner.call(lambda: fn(pid, str(p.get("name") or "?"), o))
            except Exception as e:      # noqa: BLE001
                return 503, {"error": str(e)}
            return 200, ({"ok": True} if not why else {"ok": False, "why": why})
        fn = getattr(self.local, "file_offered", None)
        if fn is None:
            return 200, {"ok": False, "why": "unsupported"}
        try:
            why = self.runner.call(lambda: fn(pid, str(p.get("name") or "?"), o))
        except Exception as e:      # noqa: BLE001
            return 503, {"error": str(e)}
        return 200, ({"ok": True} if not why else {"ok": False, "why": why})


    def _on_media_want(self, env: dict):
        """对端按需请求课程媒体（带鉴权，单次上限 20 条，触发后台静默推送）。"""
        pid = str(env.get("from"))
        p = self.peers().get(pid)
        if not p:
            return 401, {"error": "unpaired"}
        try:
            body = unseal(bytes.fromhex(p["key"]), env)
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        want_raw = body.get("want") if isinstance(body, dict) else None
        if not isinstance(want_raw, list):
            want_raw = body.get("media_want") if isinstance(body, dict) else None
        if not isinstance(want_raw, list):
            return 400, {"error": "bad-request"}
        if len(want_raw) > 20:
            want_raw = want_raw[:20]
        queued = self._send_course_media(pid, want=want_raw)
        return 200, {"ok": True, "queued": int(queued or 0)}

    def fetch_file(self, peer_id: str, o: dict, dest: str):
        """后台线程: 到发来说明的那台设备上取文件, 解密, 核对大小和 SHA-256, 写到 dest; 告诉对方收到了.
        出错时删掉 dest, 抛出异常."""
        p = self.peers().get(peer_id)
        if not p:
            raise RuntimeError("unpaired")
        k = bytes.fromhex(p["key"])
        fk, nonce = file_key(k), bytes.fromhex(o["nonce"])
        h, n, size = hashlib.sha256(), 0, int(o["size"])
        tmp = dest + ".part"
        try:
            conn = http.client.HTTPConnection(p["addr"], int(p["port"]), timeout=30)
            try:
                conn.request("GET", f"/oit/v1/file/{o['token']}", headers={"Content-Length": "0", "Connection": "close"})
                r = conn.getresponse()
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                with open(tmp, "wb") as f:
                    while True:
                        chunk = r.read(1 << 16)
                        if not chunk:
                            break
                        if n + len(chunk) > size:
                            raise ValueError("size mismatch")
                        plain = file_xor(fk, nonce, n, chunk)
                        n += len(chunk)
                        h.update(plain)
                        f.write(plain)
            finally:
                conn.close()
            if n != size or h.hexdigest() != o["sha256"]:
                raise ValueError("checksum mismatch")
            os.replace(tmp, dest)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        try:                         # 告诉对方收到了 (旧版本不认, 不要紧)
            env = seal(k, self.my_id, {"got": {"token": o["token"]}})
            self._http(p["addr"], p["port"], "POST", "/oit/v1/got", env, timeout=5.0)
        except Exception:
            pass


    def _on_got(self, env: dict):
        pid = str(env.get("from"))
        p = self.peers().get(pid)
        if not p:
            return 401, {"error": "unpaired"}
        try:
            token = str(unseal(bytes.fromhex(p["key"]), env)["got"]["token"])
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        with self.lock:
            v = self.offers.pop(token, None)
        if v and len(v) > 2 and not (len(v) > 3 and v[3]):
            fn = getattr(self.local, "file_delivered", None)
            if fn is not None:
                try:
                    self.runner.call(lambda: fn(str(p.get("name") or "?"), os.path.basename(v[0])))
                except Exception:
                    pass
        return 200, {"ok": True}


    def request_update(self, peer_id: str) -> str:
        """请一台绑定的设备给本机下载新版本并发过来 (本机连 GitHub 下不动时). 对方下载好后用 offer 发过来.
        返回 'asked', 或对方不肯的原因 ('old' = 对方的 OIT 太旧, 不认这个请求)."""
        p = self.peers().get(peer_id)
        if not p:
            return "unpaired"
        env = seal(bytes.fromhex(p["key"]), self.my_id, {"want": {
            "platform": "windows", "version": self.runner.call(self.local.app_version)}})
        st, reply = self._http(p["addr"], p["port"], "POST", "/oit/v1/want", env, timeout=10.0)
        if st == 404:
            return "old"
        if st == 401:
            raise RuntimeError("unpaired")
        if st != 200:
            raise RuntimeError(reply.get("error") or f"HTTP {st}")
        return "asked" if reply.get("ok") else str(reply.get("why") or "declined")


    def _on_want(self, env: dict):
        """绑定的设备请本机给它下载新版本并发过去 (例如手机连 GitHub 下不动, 电脑开着代理)."""
        pid = str(env.get("from"))
        p = self.peers().get(pid)
        if not p:
            return 401, {"error": "unpaired"}
        try:
            body = unseal(bytes.fromhex(p["key"]), env)
            if not isinstance(body.get("want"), dict):
                raise ValueError
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        fn = getattr(self.local, "update_requested", None)
        if fn is None:
            return 200, {"ok": False, "why": "unsupported"}
        try:
            why = self.runner.call(lambda: fn(pid))
        except Exception as e:      # noqa: BLE001
            return 503, {"error": str(e)}
        return 200, ({"ok": True} if not why else {"ok": False, "why": why})


    def _on_offer(self, env: dict):
        p = self.peers().get(str(env.get("from")))
        if not p:
            return 401, {"error": "unpaired"}
        try:
            body = unseal(bytes.fromhex(p["key"]), env)
            o = body["offer"]
            size, sha, token = int(o["size"]), str(o["sha256"]), str(o["token"])
            platform, version = str(o["platform"]), str(o["version"])
        except SealError as e:
            return 403, {"error": str(e)}
        except Exception:
            return 400, {"error": "bad-request"}
        if not (0 < size <= UPDATE_MAX) or not re.fullmatch(r"[0-9a-f]{64}", sha) \
                or not re.fullmatch(r"[0-9a-f]{32}", token):
            return 400, {"error": "bad-request"}
        try:
            why = self.runner.call(lambda: self.local.update_wanted(platform, version))
        except Exception as e:      # noqa: BLE001
            return 503, {"error": str(e)}
        if why:
            return 200, {"ok": False, "why": why}
        threading.Thread(target=self._fetch_update, args=(dict(p), dict(o)), daemon=True).start()
        return 200, {"ok": True}


    def _fetch_update(self, p: dict, o: dict):
        """后台线程: 到发来说明的那台设备上取安装包, 核对后交给本机安装."""
        dest = None
        try:
            dest = self.runner.call(lambda: self.local.update_dest(str(o["version"])))
            h, n, size = hashlib.sha256(), 0, int(o["size"])
            conn = http.client.HTTPConnection(p["addr"], int(p["port"]), timeout=30)
            try:
                conn.request("GET", f"/oit/v1/file/{o['token']}",
                             headers={"Content-Length": "0", "Connection": "close"})
                r = conn.getresponse()
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                with open(dest, "wb") as f:
                    while True:
                        chunk = r.read(1 << 16)
                        if not chunk:
                            break
                        n += len(chunk)
                        if n > size:
                            raise ValueError("size mismatch")
                        h.update(chunk)
                        f.write(chunk)
            finally:
                conn.close()
            if n != size or h.hexdigest() != o["sha256"]:
                raise ValueError("checksum mismatch")
        except Exception as e:      # noqa: BLE001 —— 告诉用户
            if dest:
                try:
                    os.remove(dest)
                except OSError:
                    pass
            err = str(e) or type(e).__name__
            try:
                self.runner.call(lambda: self.local.update_failed(err))
            except Exception:
                pass
            return
        self.runner.call(lambda: self.local.update_received(dest, str(o["version"]), str(p.get("name") or "?")))
