# -*- coding: utf-8 -*-
"""沟通页面本地 WebView2 服务与纯本地单页前端（零外部依赖，支持离线运行）。"""

from visual_widgets import HEAD
import http.server
import ui_motion
import json
import mimetypes
import os
import queue
import secrets
import threading
import urllib.parse
from typing import Callable


class CommWebServer:
    """仅监听 127.0.0.1 随机端口的沟通页本地 HTTP + SSE 服务。"""

    def __init__(
        self,
        get_state: Callable[[int], dict],
        handle_action: Callable[[dict], dict],
        resolve_media: Callable[[str, str], str],
    ):
        self._get_state = get_state
        self._handle_action = handle_action
        self._resolve_media = resolve_media
        self.token = secrets.token_urlsafe(16)
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0
        self._sse_lock = threading.Lock()
        self._sse_clients: list[queue.Queue] = []
        self._stopped = False

    @property
    def url(self) -> str:
        if not self._port:
            return ""
        return f"http://127.0.0.1:{self._port}/?token={urllib.parse.quote(self.token)}"

    def start(self) -> str:
        if self._server is not None:
            return self.url

        srv_ref = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, _fmt, *_args):
                return

            def _check_token(self) -> tuple[bool, urllib.parse.ParseResult, dict]:
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                tok = (qs.get("token") or [""])[0]
                if not tok:
                    auth = self.headers.get("Authorization") or ""
                    if auth.startswith("Bearer "):
                        tok = auth[7:].strip()
                return (bool(tok) and secrets.compare_digest(tok, srv_ref.token)), parsed, qs

            def _send_bytes(self, code: int, body: bytes, content_type: str, cache: str = "no-store"):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", cache)
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass

            def _send_json(self, code: int, payload: dict):
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self._send_bytes(code, raw, "application/json; charset=utf-8")

            def do_GET(self):
                ok, parsed, qs = self._check_token()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "forbidden"})
                    return
                path = parsed.path
                if path in ("/", "/index.html"):
                    html = ui_motion.web_motion(_COMM_HTML.replace("__TOKEN__", json.dumps(srv_ref.token)).replace("__TOKEN_RAW__", urllib.parse.quote(srv_ref.token)))
                    self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")
                    return
                if path == "/api/state":
                    try:
                        limit = int((qs.get("limit") or ["80"])[0])
                    except ValueError:
                        limit = 80
                    limit = max(20, min(2000, limit))
                    try:
                        data = srv_ref._get_state(limit)
                        if isinstance(data, dict) and data.get("ok") is False:
                            self._send_json(503, {"ok": False, "error": data.get("error") or "timeout"})
                            return
                        self._send_json(200, {"ok": True, "state": data})
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                    return
                if path == "/api/media":
                    kind = (qs.get("kind") or [""])[0]
                    name = (qs.get("name") or [""])[0]
                    try:
                        fpath = srv_ref._resolve_media(kind, name)
                    except Exception:
                        fpath = ""
                    if not isinstance(fpath, str) or not fpath or not os.path.isfile(fpath):
                        self._send_json(404, {"ok": False, "error": "not_found"})
                        return
                    try:
                        with open(fpath, "rb") as f:
                            raw = f.read()
                        ctype = mimetypes.guess_type(fpath)[0] or "application/octet-stream"
                        self._send_bytes(200, raw, ctype, cache="private, max-age=60")
                    except OSError:
                        self._send_json(404, {"ok": False, "error": "read_failed"})
                    return
                if path == "/fonts/unifont.ttf":
                    try:
                        import config as _cfg
                        fp = _cfg.unifont_path()
                        if fp and os.path.isfile(fp):
                            with open(fp, "rb") as _ff:
                                self._send_bytes(200, _ff.read(), "font/ttf", cache="public, max-age=86400")
                            return
                    except Exception:
                        pass
                    self._send_json(404, {"ok": False, "error": "font_not_found"})
                    return
                if path == "/api/events":
                    self._handle_sse()
                    return
                self._send_json(404, {"ok": False, "error": "not_found"})

            def do_POST(self):
                ok, parsed, _qs = self._check_token()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "forbidden"})
                    return
                if parsed.path != "/api/action":
                    self._send_json(404, {"ok": False, "error": "not_found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                    if length < 0 or length > 10 * 1024 * 1024:
                        self._send_json(413, {"ok": False, "error": "payload_too_large"})
                        return
                    raw = self.rfile.read(length) if length else b"{}"
                    body = json.loads(raw.decode("utf-8") or "{}")
                    if not isinstance(body, dict):
                        body = {}
                except Exception:
                    self._send_json(400, {"ok": False, "error": "invalid_json"})
                    return
                try:
                    res = srv_ref._handle_action(body)
                    self._send_json(200, res if isinstance(res, dict) else {"ok": True})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})

            def _handle_sse(self):
                q: queue.Queue = queue.Queue(maxsize=64)
                with srv_ref._sse_lock:
                    srv_ref._sse_clients.append(q)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    self.wfile.write(b": connected\n\n")
                    self.wfile.flush()
                    while not srv_ref._stopped:
                        try:
                            msg = q.get(timeout=15.0)
                            if msg is None:
                                break
                            self.wfile.write(msg)
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    pass
                finally:
                    with srv_ref._sse_lock:
                        if q in srv_ref._sse_clients:
                            srv_ref._sse_clients.remove(q)

        self._stopped = False
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True, name="oit-comm-web")
        self._thread.start()
        return self.url

    def notify(self, event: str = "update", data: dict | None = None):
        payload = f"event: {event}\ndata: {json.dumps(data or {}, ensure_ascii=False)}\n\n".encode("utf-8")
        with self._sse_lock:
            clients = list(self._sse_clients)
        for q in clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    def stop(self):
        self._stopped = True
        with self._sse_lock:
            clients = list(self._sse_clients)
            self._sse_clients.clear()
        for q in clients:
            try:
                q.put_nowait(None)
            except queue.Full:
                pass
        srv = self._server
        self._server = None
        self._port = 0
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass


from themes.serene_web import CSS as SERENE_CSS

_COMM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT 沟通</title>
<style>
  @font-face { font-family: "OITUnifont"; src: url("/fonts/unifont.ttf?token=__TOKEN_RAW__") format("truetype"); font-display: swap; }
  html[data-pixel="1"], html[data-pixel="1"] body, html[data-pixel="1"] button, html[data-pixel="1"] input, html[data-pixel="1"] select, html[data-pixel="1"] textarea {
    font-family: "OITUnifont", "Unifont", monospace !important;
    -webkit-font-smoothing: none;
  }
  :root {
    --bg: #0f131b;
    --bg-card: #171c28;
    --border: #2a3346;
    --text: #e6edf7;
    --text-dim: #8b97ad;
    --accent: #67d5f7;
    --accent-hover: #8be0fa;
    --accent-fill: #2563eb;
    --on-accent-fill: #ffffff;
    --danger: #ef4444;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    overflow: hidden;
    background: var(--bg);
    color: var(--text);
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, -apple-system, sans-serif;
    font-size: 13.5px;
    user-select: none;
    -webkit-font-smoothing: antialiased;
  }
  .app {
    display: flex; flex-direction: column;
    width: 100%; height: 100%;
    padding: 14px 24px 16px;
    gap: 8px;
    position: relative;
  }

  /* 顶栏 */
  .hdr {
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
    min-height: 44px;
    padding: 2px 2px 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
  }
  .hdr-title {
    font-size: 19px; font-weight: 700; letter-spacing: 0.2px; white-space: nowrap;
    line-height: 1.25;
  }
  .hdr-right {
    display: flex; align-items: center; gap: 10px; flex-wrap: nowrap; min-width: 0;
  }
  .hdr-right .btn { flex-shrink: 0; white-space: nowrap; }
  .select {
    min-width: 0;
    background: var(--bg-card); color: var(--text);
    border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border)); border-radius: 8px;
    padding: 6px 10px; font-size: 12.5px; font-family: inherit;
    outline: none; cursor: pointer; max-width: 190px;
    transition: border-color .14s, background .14s;
  }
  .select:hover { border-color: color-mix(in srgb, var(--accent) 55%, var(--border)); }
  .select:focus { border-color: var(--accent); }
  .btn {
    appearance: none; border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border));
    background: var(--bg-card); color: var(--text);
    padding: 6px 13px; border-radius: 8px;
    font-size: 12.5px; cursor: pointer; font-family: inherit;
    transition: background .14s, border-color .14s, color .14s, transform .08s;
    white-space: nowrap;
  }
  .btn:hover:not(:disabled) { border-color: var(--accent); background: color-mix(in srgb, var(--text) 7%, var(--bg-card)); }
  .btn:active:not(:disabled) { transform: translateY(1px); }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-accent {
    background: var(--accent-fill); color: var(--on-accent-fill);
    border-color: var(--accent-fill); font-weight: 600;
  }
  .btn-accent:hover:not(:disabled) { filter: brightness(1.08); }
  .btn-icon {
    padding: 4px 6px; min-width: 30px; height: 30px;
    display: inline-flex; align-items: center; justify-content: center;
    border-color: transparent; background: transparent;
    border-radius: 8px; text-align: center; font-size: 14px;
    color: var(--text-dim);
  }
  .btn-icon:hover:not(:disabled) {
    color: var(--text);
    border-color: color-mix(in srgb, var(--border) 75%, transparent);
    background: color-mix(in srgb, var(--text) 8%, transparent);
  }
  .btn-tool {
    padding: 5px 10px; height: 30px; border-radius: 8px;
    display: inline-flex; align-items: center; gap: 5px;
    font-size: 12.5px; color: var(--text-dim);
    border-color: transparent; background: transparent;
  }
  .btn-tool:hover:not(:disabled), .btn-tool.open {
    color: var(--text);
    border-color: color-mix(in srgb, var(--border) 80%, transparent);
    background: color-mix(in srgb, var(--text) 7%, transparent);
  }
  .tool-menu-wrap { position: relative; display: inline-flex; align-items: center; }
  .tool-popover {
    position: absolute; left: 0; bottom: calc(100% + 6px); z-index: 40;
    min-width: 152px; padding: 5px; border-radius: 10px;
    background: var(--bg-card); border: 1px solid var(--border);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.2);
    display: none; flex-direction: column; gap: 2px;
  }
  .tool-popover.open { display: flex; }
  .tool-popover .btn-icon {
    width: 100%; justify-content: flex-start; gap: 8px;
    padding: 6px 10px; height: auto; font-size: 12.5px; color: var(--text);
    text-align: left;
  }
  .ctx-status-row {
    display: none; flex-wrap: wrap; gap: 6px; padding: 0 2px 6px;
  }
  .ctx-status-row.has-items { display: flex; }
  .ctx-pill {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 10px; border-radius: 999px; font-size: 12px;
    background: color-mix(in srgb, var(--accent) 12%, var(--bg-card));
    border: 1px solid color-mix(in srgb, var(--accent) 32%, var(--border));
    color: var(--text); cursor: pointer; font-family: inherit;
  }
  .ctx-pill:hover { border-color: var(--accent); }

  /* 状态小行 */
  .sub-meta {
    display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px;
    min-height: 0; padding: 0 2px;
  }
  .sub-meta:not(:has(> [style*="flex"], > [style*="block"])) { display: none; }
  .other-row {
    display: flex; align-items: center; gap: 6px;
    font-size: 12px; color: var(--text-dim); line-height: 1.35;
  }
  .other-dot { font-size: 10px; line-height: 1; }
  .tension-row {
    font-size: 11.5px; color: var(--text-dim); line-height: 1.35;
    opacity: 0.9;
  }

  /* 消息流 */
  .chat-pane { flex: 1; min-height: 0; position: relative; }
  .chat-pane .new-messages {
    position: absolute; right: max(18px, calc((100% - 920px) / 2 + 16px)); bottom: 12px;
    border-radius: 999px; padding: 6px 14px; font-size: 12px;
    box-shadow: 0 2px 8px #0003;
  }
  .chat-wrap {
    height: 100%;
    overflow-y: auto;
    padding: 12px max(12px, calc((100% - 920px) / 2)) 16px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .load-more {
    align-self: center;
    font-size: 12px; color: var(--text-dim);
    background: transparent; border: 1px dashed var(--border);
    border-radius: 999px; padding: 4px 16px; cursor: pointer;
    margin-bottom: 6px;
    transition: color .14s, border-color .14s;
  }
  .load-more:hover { color: var(--accent); border-color: var(--accent); }

  .msg-row {
    display: flex; align-items: flex-start; gap: 11px;
    width: 100%;
  }
  .msg-row.mine { flex-direction: row-reverse; }

  .avatar {
    width: 34px; height: 34px; flex-shrink: 0;
    margin-top: 2px;
    border-radius: 10px; border: 1px solid var(--border);
    background: var(--bg-card); color: var(--text);
    display: flex; align-items: center; justify-content: center;
    font-weight: 700; font-size: 13px; overflow: hidden;
  }
  .avatar.mine {
    background: var(--accent-fill); color: var(--on-accent-fill);
    border-color: transparent;
  }
  .msg-row.followup .avatar { visibility:hidden; }
  .msg-row.followup .msg-time { display:none; }
  .avatar.clickable { cursor: pointer; }
  .avatar img { width: 100%; height: 100%; object-fit: cover; display: block; }

  .msg-col {
    display: flex; flex-direction: column; max-width: 74%; min-width: 0;
    align-items: flex-start;
  }
  .msg-row.mine .msg-col { align-items: flex-end; }

  .bubble {
    background: var(--bg-card); color: var(--text);
    border: 1px solid color-mix(in srgb, var(--text) 12%, var(--border));
    border-radius: 4px 16px 16px 16px;
    padding: 10px 14px;
    font-size: 14px;
    line-height: 1.62;
    white-space: pre-wrap; word-break: break-word;
    user-select: text;
    position: relative;
  }
  .msg-row.mine .bubble {
    background: var(--accent-fill); color: var(--on-accent-fill);
    border-color: transparent;
    border-radius: 16px 4px 16px 16px;
  }
  .bubble-img {
    display: block; max-width: 260px; max-height: 260px;
    border-radius: 8px; cursor: pointer; margin-bottom: 6px;
    object-fit: contain;
  }
  .bubble-img.only { margin-bottom: 0; }
  .bubble-text { white-space: pre-wrap; word-break: break-word; }

  .voice-btn {
    margin-top: 5px; background: transparent; border: none;
    color: var(--text-dim); cursor: pointer; font-size: 12px; padding: 0 2px;
  }
  .voice-btn:hover, .voice-btn.active { color: var(--accent); }

  .msg-time {
    font-size: 11px; color: var(--text-dim); opacity: 0.72;
    margin-top: 4px; padding: 0 4px;
    letter-spacing: 0.2px;
  }
  .msg-row.highlight .bubble {
    box-shadow: 0 0 0 2px var(--accent);
  }

  /* 底部输入容器（统一收拢状态、工具栏、草稿与输入框） */
  .composer {
    width: 100%;
    max-width: 920px;
    margin: 0 auto;
    display: flex; flex-direction: column; gap: 4px;
  }
  /* 状态错误提示 */
  .status-line {
    font-size: 11.5px; color: var(--text-dim);
    min-height: 0; padding: 0 6px;
  }
  .status-line:empty { display: none; }
  .status-line.danger { color: var(--danger); }

  .composer-box {
    display: flex; flex-direction: column;
    background: var(--bg-card);
    border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border));
    border-radius: 14px;
    padding: 6px 10px 8px;
    gap: 6px;
    transition: border-color .15s, box-shadow .15s;
  }
  .composer-box:focus-within {
    border-color: var(--accent);
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 18%, transparent);
  }

  /* 工具栏与邀请条 */
  .tools-bar {
    display: flex; align-items: center; gap: 3px; flex-wrap: wrap;
    padding-bottom: 5px;
    border-bottom: 1px solid color-mix(in srgb, var(--text) 8%, var(--border));
  }
  .invite-chip {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 3px 9px; border-radius: 8px;
    border: 1px solid var(--border); background: var(--bg);
    font-size: 12px; color: var(--accent); margin-left: 4px;
  }
  .invite-chip .btn { padding: 2px 8px; font-size: 11.5px; }

  /* 草稿行 */
  .draft-row {
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
    min-height: 0; padding: 0 4px;
  }
  .draft-row:empty { display: none; }
  .draft-text { font-size: 12px; color: var(--text-dim); }
  .draft-text.active { color: var(--accent); }
  .draft-x {
    cursor: pointer; color: var(--text-dim); font-size: 12px; padding: 0 4px;
  }
  .draft-x:hover { color: var(--danger); }
  .pending-thumb-wrap {
    display: inline-flex; align-items: center; gap: 5px;
    background: var(--bg); border: 1px solid var(--border);
    border-radius: 8px; padding: 3px 6px;
  }
  .pending-thumb {
    max-width: 64px; max-height: 64px; border-radius: 5px; display: block; object-fit: cover;
  }

  /* 输入区 */
  .inp-row {
    display: flex; gap: 10px; align-items: flex-end;
  }
  .entry {
    flex: 1; min-height: 52px; max-height: 148px; resize: none;
    background: transparent; color: var(--text);
    border: none; border-radius: 6px;
    padding: 5px 4px; font-family: inherit; font-size: 14px; line-height: 1.55;
    outline: none;
  }
  .entry:disabled { opacity: 0.5; cursor: not-allowed; }
  #btnSend {
    height: 36px; padding: 0 18px; border-radius: 10px; flex-shrink: 0;
    margin-bottom: 1px;
  }

  /* 共读独占遮罩 */
  .reading-lock {
    position: absolute; inset: 0; z-index: 800;
    background: var(--bg);
    display: none; flex-direction: column; align-items: center; justify-content: center;
    gap: 18px; padding: 28px; text-align: center;
  }
  .reading-lock.open { display: flex; }
  .reading-lock-title { font-size: 17px; font-weight: 700; max-width: 520px; line-height: 1.5; }

  /* 大图灯箱 */
  .lightbox {
    position: fixed; inset: 0; z-index: 1000;
    background: rgba(0,0,0,0.78);
    display: none; align-items: center; justify-content: center; padding: 24px;
    cursor: zoom-out;
  }
  .lightbox.open { display: flex; }
  .lightbox img {
    max-width: 92vw; max-height: 90vh; border-radius: 8px;
    box-shadow: 0 18px 50px rgba(0,0,0,0.6); cursor: default;
  }

  .lightbox nav { position:absolute; bottom:12px; display:flex; gap:14px; align-items:center;
    background:#122537ee; padding:6px 14px; border-radius:24px; color:white; cursor:default }
  .lightbox nav[hidden] { display:none }
  .lightbox nav button { background:transparent; color:white; border:0; font-size:24px; cursor:pointer }
  /* Toast */
  .toast-wrap {
    position: fixed; top: 14px; left: 50%; transform: translateX(-50%);
    z-index: 1200; display: flex; flex-direction: column; gap: 6px; pointer-events: none;
  }
  .toast {
    background: var(--bg-card); color: var(--text);
    border: 1px solid var(--accent); border-radius: 8px;
    padding: 7px 14px; font-size: 12.5px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.4);
  }
  .toast.warn {
    border-color: var(--danger);
    color: var(--text);
  }
""" + SERENE_CSS + r"""
/* ── P4 · 沟通界面精修（弱化边框 / 成组圆角 / 整体输入容器 / 三点输入 / 日期分隔 / 人设印象色） ── */
html[data-theme-name^="serene"] {
  --persona-ring: var(--edge);
  --persona-tint: var(--accent);
}
html[data-theme-name^="serene"] .hdr-title { display:inline-flex; align-items:center; gap:8px; }
html[data-theme-name^="serene"] .hdr-title::after {
  content:""; width:6px; height:6px; border-radius:50%; background:var(--persona-tint); opacity:.82;
}
html[data-theme-name^="serene"] .msg-row { gap:var(--sp-3); }
html[data-theme-name^="serene"] .msg-row.followup { margin-top:-8px; }
html[data-theme-name^="serene"] .msg-row:not(.mine) .bubble {
  border-radius:var(--r-xs) var(--r-md) var(--r-md) var(--r-md);
  border-color:var(--hairline);
  box-shadow:0 1px 2px var(--depth);
}
html[data-theme-name^="serene"] .msg-row.mine .bubble {
  border-radius:var(--r-md) var(--r-xs) var(--r-md) var(--r-md);
}
html[data-theme-name^="serene"] .msg-row.followup:not(.mine) .bubble {
  border-top-left-radius:var(--r-xs);
  border-bottom-left-radius:var(--r-xs);
}
html[data-theme-name^="serene"] .msg-row.mine.followup .bubble {
  border-top-right-radius:var(--r-xs);
  border-bottom-right-radius:var(--r-xs);
}
html[data-theme-name^="serene"] .bubble {
  line-height:1.72; padding:10px 14px;
  transition:box-shadow var(--dur-fast) var(--ease-calm), border-color var(--dur-fast) var(--ease-calm);
}
html[data-theme-name^="serene"] .bubble-img { border-radius:var(--r-xs); }
html[data-theme-name^="serene"] .avatar {
  border-radius:var(--r-sm); border:0;
  box-shadow:0 0 0 2px var(--bg-card), 0 0 0 3.5px var(--edge);
}
html[data-theme-name^="serene"] .avatar:not(.mine) {
  box-shadow:0 0 0 2px var(--persona-inner, var(--bg-card)), 0 0 0 3.5px var(--persona-ring);
}
html[data-theme-name^="serene"] .msg-time {
  font-variant-numeric:tabular-nums; margin-top:4px; padding:0 2px; font-size:11px;
}
html[data-theme-name^="serene"] .date-sep {
  display:flex; align-items:center; gap:var(--sp-3);
  margin:var(--sp-2) 0; color:var(--text-dim); font-size:11.5px;
  font-variant-numeric:tabular-nums; letter-spacing:.03em;
}
html[data-theme-name^="serene"] .date-sep::before,
html[data-theme-name^="serene"] .date-sep::after {
  content:""; flex:1; height:1px; background:var(--hairline);
}
.date-sep { display:none; }
html[data-theme-name^="serene"] .composer-box {
  border-radius:var(--r-md); border-color:var(--hairline);
  background:var(--bg-card); box-shadow:var(--lift); padding:var(--sp-2) var(--sp-3);
}
html[data-theme-name^="serene"] .composer-box:focus-within {
  border-color:color-mix(in srgb, var(--accent) 62%, var(--border));
  box-shadow:var(--focus-ring), var(--lift);
}
html[data-theme-name^="serene"] .tools-bar { border-bottom-color:var(--hairline); gap:2px; }
html[data-theme-name^="serene"] .btn-tool { display:inline-flex; align-items:center; gap:5px; border-radius:var(--r-xs); }
html[data-theme-name^="serene"] .invite-chip,
html[data-theme-name^="serene"] .pending-thumb-wrap,
html[data-theme-name^="serene"] .toast { border-radius:var(--r-sm); }
html[data-theme-name^="serene"] .pending-thumb { width:56px; height:56px; max-width:56px; max-height:56px; border-radius:var(--r-xs); }
html[data-theme-name^="serene"] #btnSend { border-radius:var(--r-sm); }
html[data-theme-name^="serene"] .lightbox img { border-radius:var(--r-md); }
html[data-theme-name^="serene"] .lightbox nav { border-radius:var(--r-pill); }
html[data-theme-name^="serene"] .select,
html[data-theme-name^="serene"] .btn { border-radius:var(--r-sm); border-color:var(--hairline); }
html[data-theme-name^="serene"] .tool-popover { border-radius:var(--r-md); box-shadow:var(--lift-float); border-color:var(--edge); }
html[data-theme-name^="serene"] .entry { border-radius:var(--r-xs); }
@keyframes oitTypingDot {
  0%, 80%, 100% { opacity:.28; transform:translateY(0); }
  40% { opacity:.95; transform:translateY(-3px); }
}
.typing-row { display:none; }
html[data-theme-name^="serene"] .typing-row.show {
  display:flex; align-items:center; gap:5px; align-self:flex-start;
  margin-left:46px; padding:10px 14px;
  border-radius:var(--r-xs) var(--r-md) var(--r-md) var(--r-md);
  background:var(--bg-card); border:1px solid var(--hairline);
}
html[data-theme-name^="serene"] .typing-row i {
  width:6px; height:6px; border-radius:50%; background:var(--persona-tint, var(--text-dim));
  animation:oitTypingDot 1.2s ease-in-out infinite;
}
html[data-theme-name^="serene"] .typing-row i:nth-child(2) { animation-delay:.16s; }
html[data-theme-name^="serene"] .typing-row i:nth-child(3) { animation-delay:.32s; }
</style>
</head>
<body>
<div class="app">
  <div class="hdr">
    <div class="hdr-title" id="hdrTitle">💬  沟通</div>
    <div class="hdr-right">
      <select class="select" id="cfgSelect" title="AI 模型配置"></select>
      <select class="select" id="whoSelect" title="聊天对象"></select>
    </div>
  </div>

  <div class="sub-meta">
    <div class="other-row" id="otherRow" style="display:none;">
      <span class="other-dot" id="otherDot">●</span>
      <span id="otherText"></span>
    </div>
    <div class="tension-row" id="tensionRow" style="display:none;"></div>
  </div>

  <div class="chat-pane">
    <div class="chat-wrap" id="chatWrap"></div>
    <button class="btn btn-accent new-messages" id="newMessages" hidden></button>
  </div>

  <div class="composer">
    <div class="status-line" id="statusLine"></div>
    <div class="ctx-status-row" id="ctxStatusRow"></div>
    <div class="composer-box">
      <div class="tools-bar" id="toolsBar">
        <button class="btn btn-tool" id="btnRoom" title="小屋">🏠 小屋</button>
        <button class="btn btn-tool" id="btnJoint" title="联合行动">🤝 联合行动</button>
        <div class="tool-menu-wrap">
          <button class="btn btn-tool" id="btnAttach" type="button" title="附件">＋ 附件</button>
          <div class="tool-popover" id="attachMenu">
            <button class="btn btn-icon" id="btnImage" title="发送图片">📎 发送图片</button>
            <button class="btn btn-icon" id="btnCamera" title="拍照">📷 拍照</button>
            <button class="btn btn-icon" id="btnOcr" title="独立识字">🖼 独立识字</button>
            <button class="btn btn-icon" id="btnReview" title="乐曲分析">🎼 乐曲分析</button>
            <button class="btn btn-icon" id="btnCoread" title="阅读 / 共读">📚 阅读 / 共读</button>
          </div>
        </div>
        <div class="tool-menu-wrap">
          <button class="btn btn-tool" id="btnMore" type="button" title="更多">⋯ 更多</button>
          <div class="tool-popover" id="moreMenu">
            <button class="btn btn-icon" id="btnAlarm" title="共时闹钟">⏲ 共时闹钟</button>
            <button class="btn btn-icon" id="btnShift" title="起点平移">🕰 起点平移</button>
            <button class="btn btn-icon" id="btnShare" title="分享数据">🙈 分享数据</button>
            <button class="btn btn-icon" id="btnHelp" title="帮助">❓ 帮助</button>
            <button class="btn btn-icon" id="btnClear" title="清空当前会话及记忆">清空会话</button>
            <button class="btn btn-icon" id="btnConsent" title="同意声明" style="display:none;">🛡 同意声明</button>
          </div>
        </div>
        <button class="btn btn-tool" id="btnMute" title="主动发起开关">🔔 通知</button>
        <div id="invitesWrap" style="display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;"></div>
      </div>

      <div class="draft-row" id="draftRow"></div>

      <div class="inp-row">
        <textarea class="entry" id="entry" placeholder="输入消息（Enter 发送，Shift+Enter 换行，支持粘贴图片）…"></textarea>
        <button class="btn btn-accent" id="btnSend">发送</button>
      </div>
    </div>
  </div>

  <div class="reading-lock" id="readingLock">
    <div class="reading-lock-title" id="readingLockTitle">正在共读，请在阅读网页里的聊天框继续沟通。</div>
    <button class="btn btn-accent" id="btnEndReading">结束阅读并恢复沟通</button>
  </div>
</div>

<div class="lightbox" id="lightbox"><img id="lightboxImg" alt="" /><nav hidden><button>‹</button><span></span><button>›</button></nav></div>
<div class="toast-wrap" id="toastWrap"></div>

<script>
const TOKEN = __TOKEN__;
let STATE = null;
let curLimit = 80;
let lastMsgKey = "";
let lastPersonaKey = "";
let renderedIds = [];
let conversation = null;
let renderedMessages = [];
let unreadIds = [];
let voiceState = "idle";
let voiceMsgId = null;
let lastOcrSeq = 0;
let cameraPending = false;
let cameraPendingTimer = null;
let sending = false;
const chatWrap = document.getElementById("chatWrap");
const newMessages = document.getElementById("newMessages");
function atChatBottom() {
  return chatWrap.scrollHeight - chatWrap.scrollTop - chatWrap.clientHeight <= 3;
}
function showUnread(ids) {
  unreadIds = ids;
  newMessages.hidden = !ids.length;
  newMessages.textContent = `↓ ${ids.length}条新消息`;
}
chatWrap.addEventListener("scroll", () => {
  if (unreadIds.length && atChatBottom()) showUnread([]);
});
newMessages.addEventListener("click", () => {
  const row = chatWrap.querySelector(`[data-msg-id="${unreadIds[0]}"]`);
  if (!row) return;
  row.scrollIntoView({block: "start"});
  row.classList.add("highlight");
  setTimeout(() => row.classList.remove("highlight"), 1400);
  showUnread([]);
});

function apiUrl(path) {
  const sep = path.includes("?") ? "&" : "?";
  return path + sep + "token=" + encodeURIComponent(TOKEN);
}

function showToast(msg, warn = false) {
  if (!msg) return;
  const wrap = document.getElementById("toastWrap");
  const el = document.createElement("div");
  el.className = "toast" + (warn ? " warn" : "");
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity .2s";
    setTimeout(() => el.remove(), 220);
  }, 2400);
}

const galleryNav = document.querySelector('#lightbox nav');
function openLightbox(url, images = [url]) {
  galleryNav.hidden = images.length < 2;
  let index = images.indexOf(url);
  function move(delta) {
    index = (index + delta + images.length) % images.length;
    document.getElementById("lightboxImg").src = images[index];
    galleryNav.querySelector("span").textContent = (index + 1) + " / " + images.length;
  }
  galleryNav.firstElementChild.onclick = () => move(-1);
  galleryNav.lastElementChild.onclick = () => move(1);
  if (!galleryNav.hidden) move(0);
  if (!url) return;
  document.getElementById("lightboxImg").src = url;
  document.getElementById("lightbox").classList.add("open");
}
document.getElementById("lightbox").addEventListener("click", (e) => {
  if (e.target.id === "lightbox") document.getElementById("lightbox").classList.remove("open");
});
document.addEventListener("keydown", (e) => {
  const box = document.getElementById("lightbox");
  if (!box.classList.contains("open")) return;
  if (e.key === "Escape") box.classList.remove("open");
  if (!galleryNav.hidden && e.key === "ArrowLeft") galleryNav.firstElementChild.click();
  if (!galleryNav.hidden && e.key === "ArrowRight") galleryNav.lastElementChild.click();
});

async function fetchState() {
  try {
    const r = await fetch(apiUrl("/api/state?limit=" + curLimit));
    const j = await r.json();
    if (j.ok && j.state) applyState(j.state);
  } catch (e) {}
}

async function doAction(payload) {
  try {
    const r = await fetch(apiUrl("/api/action"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const j = await r.json();
    if (j.toast) showToast(j.toast, !!j.warn);
    if (!j.ok && j.error) showToast(j.error, true);
    if (j.voice_state !== undefined) {
      voiceState = j.voice_state || "idle";
      voiceMsgId = j.voice_msg_id ?? null;
      syncVoiceButtons();
    }
    if (j.state) applyState(j.state);
    return j;
  } catch (e) {
    showToast("请求失败，请重试", true);
    return { ok: false };
  }
}

function applyTheme(c) {
  if (!c) return;
  const s = document.documentElement.style;
  if (c.bg) s.setProperty("--bg", c.bg);
  if (c.bg_card) s.setProperty("--bg-card", c.bg_card);
  if (c.border) s.setProperty("--border", c.border);
  if (c.text) s.setProperty("--text", c.text);
  if (c.text_dim) s.setProperty("--text-dim", c.text_dim);
  if (c.accent) s.setProperty("--accent", c.accent);
  if (c.accent_hover) s.setProperty("--accent-hover", c.accent_hover);
  if (c.accent_fill) s.setProperty("--accent-fill", c.accent_fill);
  if (c.on_accent_fill) s.setProperty("--on-accent-fill", c.on_accent_fill);
  if (c.danger) s.setProperty("--danger", c.danger);
  document.documentElement.dataset.themeName = c.name || "";
  document.documentElement.dataset.pixel = c.pixel ? "1" : "0";
}

function syncSelect(el, options, current) {
  const sig = options.map(o => o.value + "|" + o.label).join("\n");
  if (el.dataset.sig !== sig) {
    el.dataset.sig = sig;
    el.innerHTML = "";
    for (const o of options) {
      const opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = o.label;
      el.appendChild(opt);
    }
  }
  if (document.activeElement !== el && el.value !== current) {
    el.value = current;
  }
}

function _voiceButtonMeta(msgId) {
  if (voiceMsgId !== null && String(voiceMsgId) === String(msgId)) {
    if (voiceState === "loading") return { text: "…", title: "合成中，点击停止", active: true };
    if (voiceState === "playing") return { text: "■", title: "播放中，点击停止", active: true };
  }
  return { text: "▶", title: "播放语音", active: false };
}

function syncVoiceButtons() {
  chatWrap.querySelectorAll(".voice-btn").forEach((vb) => {
    const meta = _voiceButtonMeta(vb.dataset.msgId);
    vb.textContent = meta.text;
    vb.title = meta.title;
    vb.classList.toggle("active", meta.active);
  });
}

function buildMsgRow(m, st) {
  const mine = m.role === "me";
  const row = document.createElement("div");
  row.className = "msg-row" + (mine ? " mine" : "");
  row.dataset.msgId = String(m.id);

  if (st.show_avatar) {
    const av = document.createElement("div");
    av.className = "avatar" + (mine ? " mine" : "") + (!mine && st.ai_avatar_url ? " clickable" : "");
    const url = mine ? st.me_avatar_url : st.ai_avatar_url;
    if (url) {
      const img = document.createElement("img");
      img.src = url;
      av.appendChild(img);
      if (!mine) {
        av.addEventListener("click", () => openLightbox(st.ai_full_avatar_url || url));
      }
    } else {
      av.textContent = mine ? st.me_char : st.ai_char;
    }
    row.appendChild(av);
  }

  const col = document.createElement("div");
  col.className = "msg-col";

  const bubble = document.createElement("div");
  bubble.className = "bubble";

  if (m.img_url) {
    const img = document.createElement("img");
    img.className = "bubble-img" + (m.text === "[图片]" ? " only" : "");
    img.src = m.img_url;
    img.loading = "lazy";
    img.addEventListener("click", () => openLightbox(img.src, Array.from(document.querySelectorAll("#chatWrap .bubble-img"), item => item.src)));
    bubble.appendChild(img);
  }
  if (!m.img_url || m.text !== "[图片]") {
    const txt = document.createElement("div");
    txt.className = "bubble-text";
    if (mine) txt.textContent = m.text || "";
    else OitVisual.message(txt, m.text || "");
    bubble.appendChild(txt);
  }

  if (!mine && m.voice_enabled) {
    const vb = document.createElement("button");
    vb.className = "voice-btn";
    vb.dataset.msgId = String(m.id);
    const meta = _voiceButtonMeta(m.id);
    vb.textContent = meta.text;
    vb.title = meta.title;
    if (meta.active) vb.classList.add("active");
    vb.addEventListener("click", () => doAction({ type: "voice_play", msg_id: m.id }));
    bubble.appendChild(vb);
  }

  col.appendChild(bubble);
  if (m.time) {
    const tm = document.createElement("div");
    tm.className = "msg-time";
    tm.textContent = m.time;
    col.appendChild(tm);
  }
  row.appendChild(col);
  return row;
}

function renderMessages(st) {
  const wrap = chatWrap;
  const key = JSON.stringify([st.who_current, st.clear_ts]);
  const sameChat = conversation === key;
  const atBottom = !sameChat || atChatBottom();
  let msgs = st.messages || [];
  // 动作回包只带最近 80 条；翻阅中还要保留被新消息挤出分页窗口的旧行。
  if (sameChat && st.has_more && msgs.length) {
    const start = renderedIds.indexOf(msgs[0].id);
    if (start > 0 && (!atBottom || msgs.length < curLimit)) {
      msgs = renderedMessages.slice(0, start).concat(msgs);
      curLimit = Math.max(curLimit, msgs.length);
    }
  }
  const pKey = `${key}|${st.show_avatar}|${st.me_avatar_url}|${st.ai_avatar_url}|${st.voice_enabled}`;
  const ids = msgs.map(m => m.id);
  const msgSig = msgs.map(m => {
    const t = String(m.text || "");
    const head = t.slice(0, 8);
    const tail = t.length > 8 ? t.slice(-8) : "";
    let h = 0;
    for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0;
    return `${m.id}:${m.role || ""}:${m.time || ""}:${t.length}:${h}:${head}:${tail}:${m.img_url || ""}:${m.voice_enabled ? 1 : 0}`;
  }).join("|");
  const sig = pKey + "|" + st.has_more + "|" + msgs.length + "|" + msgSig;
  if (sig === lastMsgKey) return;

  const previousTail = sameChat && renderedIds.length ? ids.indexOf(renderedIds.at(-1)) : -1;
  const added = previousTail < 0 ? [] : msgs.slice(previousTail + 1)
    .filter(m => m.role === "ai" && !renderedIds.includes(m.id)).map(m => m.id);
  showUnread(atBottom || previousTail < 0 ? [] : unreadIds.filter(id => ids.includes(id)).concat(added));
  if (!sameChat) curLimit = 80;
  conversation = key;
  renderedMessages = msgs;
  // 只有样式、历史入口和原有消息均未变化时才增量追加。
  const isAppend = pKey === lastPersonaKey && renderedIds.length > 0 && ids.length > renderedIds.length
    && !!wrap.querySelector(".load-more") === !!st.has_more && renderedIds.every((id, i) => ids[i] === id);
  function messageRow(m, i) {
    const row = buildMsgRow(m, st);
    const prev = msgs[i - 1];
    if (prev && prev.role === m.role && m.time && prev.time === m.time &&
        m.minute && prev.minute === m.minute) row.classList.add("followup");
    if (previousTail >= 0 && i > previousTail && atBottom && !document.hidden &&
        document.documentElement.hasAttribute('data-oit-motion')) {
      row.animate([{opacity:.45,translate:'0 6px'},{opacity:1,translate:'0 0'}],
                  {duration:155,easing:'cubic-bezier(.2,.7,.25,1)'});
    }
    return row;
  }
  function dateOf(m) {
    const raw = String((m && (m.date || m.minute || m.at)) || "");
    const hit = raw.match(/^\d{4}-\d{2}-\d{2}/);
    return hit ? hit[0] : "";
  }
  function appendRow(parent, m, i) {
    const prev = msgs[i - 1];
    const dCur = dateOf(m);
    const dPrev = prev ? dateOf(prev) : "";
    if (dCur && dCur !== dPrev) {
      const sep = document.createElement("div");
      sep.className = "date-sep";
      sep.textContent = dCur;
      parent.appendChild(sep);
    }
    parent.appendChild(messageRow(m, i));
  }
  if (isAppend) {
    const frag = document.createDocumentFragment();
    for (let i = renderedIds.length; i < msgs.length; i++) {
      appendRow(frag, msgs[i], i);
    }
    const typingEl = wrap.querySelector(".typing-row");
    if (typingEl) wrap.insertBefore(frag, typingEl);
    else wrap.appendChild(frag);
    renderedIds = ids;
    lastMsgKey = sig;
    if (atBottom) wrap.scrollTop = wrap.scrollHeight;
    return;
  }

  // 全量渲染（切换对象 / 清空 / 加载更早历史）
  // 全量重绘时用首个仍存在的可见气泡定位，不把尾部新增的高度算进偏移。
  const top = wrap.getBoundingClientRect().top;
  const anchor = !atBottom && Array.from(wrap.querySelectorAll(".msg-row")).find(row =>
    row.getBoundingClientRect().bottom > top && ids.includes(Number(row.dataset.msgId)));
  const offset = anchor && anchor.getBoundingClientRect().top - top;
  wrap.innerHTML = "";
  if (st.has_more) {
    const moreBtn = document.createElement("button");
    moreBtn.className = "load-more";
    moreBtn.textContent = "加载更早记录";
    moreBtn.addEventListener("click", () => {
      curLimit += 80;
      fetchState();
    });
    wrap.appendChild(moreBtn);
  }
  const frag = document.createDocumentFragment();
  msgs.forEach((m, i) => appendRow(frag, m, i));
  const typingEl = document.createElement("div");
  typingEl.className = "typing-row";
  typingEl.setAttribute("aria-label", "正在输入");
  typingEl.innerHTML = "<i></i><i></i><i></i>";
  frag.appendChild(typingEl);
  wrap.appendChild(frag);

  lastPersonaKey = pKey;
  renderedIds = ids;
  lastMsgKey = sig;

  if (anchor) {
    const row = wrap.querySelector(`[data-msg-id="${anchor.dataset.msgId}"]`);
    wrap.scrollTop += row.getBoundingClientRect().top - top - offset;
  } else if (atBottom || previousTail < 0) {
    wrap.scrollTop = wrap.scrollHeight;
  }
}

function applyState(st) {
  // SSE 与动作回包可能乱序，不能让旧快照把已读消息再次变成新增。
  if (STATE && BigInt(st.snapshot_ns || 0) < BigInt(STATE.snapshot_ns || 0)) return;
  STATE = st;
  applyTheme(st.colors);

  const isSerene = (st.colors?.name || "").startsWith("serene");
  const icoSvg = (d, s = 15) => `<svg class="oit-ico" viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
  const hdrTitleEl = document.getElementById("hdrTitle");
  const cleanHdr = (st.labels.title || "沟通").replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, "").trim();
  if (isSerene) hdrTitleEl.innerHTML = icoSvg("M7 18L3 21V7Q3 4 6 4H18Q21 4 21 7V15Q21 18 18 18H7 M8 9H16 M8 13H13", 17) + "<span>" + cleanHdr + "</span>";
  else hdrTitleEl.textContent = st.labels.title;
  document.getElementById("btnClear").textContent = st.labels.clear + "会话";
  document.getElementById("btnSend").textContent = st.labels.send;
  document.getElementById("readingLockTitle").textContent = st.labels.reading_lock;
  document.getElementById("btnEndReading").textContent = st.labels.end_reading;

  syncSelect(document.getElementById("cfgSelect"), st.cfg_options, st.cfg_current);
  const personaStyle = {
    charlotte: { ring: "#7b9ac9", inner: "#eef2f7", tint: "#7b9ac9" },
    claudia: { ring: "var(--gold)", inner: "#f8f4ec", tint: "var(--gold)" },
    gemina: { ring: "#9f8cc4", inner: "#ebf6f7", tint: "#7eb6bf" },
  };
  const persona = String(st.who_current || "").toLowerCase();
  const hitP = Object.hasOwn(personaStyle, persona) ? personaStyle[persona] : null;
  const rs = document.documentElement.style;
  rs.setProperty("--persona-ring", hitP ? hitP.ring : "var(--edge)");
  rs.setProperty("--persona-inner", hitP ? (document.documentElement.dataset.theme === "dark" ? "var(--bg-card)" : hitP.inner) : "var(--bg-card)");
  rs.setProperty("--persona-tint", hitP ? hitP.tint : "var(--accent)");
  syncSelect(document.getElementById("whoSelect"), st.who_options, st.who_current);

  const otherRow = document.getElementById("otherRow");
  if (st.other_text) {
    otherRow.style.display = "flex";
    document.getElementById("otherDot").style.color = st.other_dot_color || "var(--text-dim)";
    document.getElementById("otherText").textContent = st.other_text;
  } else {
    otherRow.style.display = "none";
  }

  const tensionRow = document.getElementById("tensionRow");
  if (st.tension_text) {
    tensionRow.style.display = "block";
    tensionRow.textContent = st.tension_text;
  } else {
    tensionRow.style.display = "none";
  }

  const statusLine = document.getElementById("statusLine");
  statusLine.textContent = st.status_text || "";
  statusLine.className = "status-line" + (st.status_danger ? " danger" : "");
  const typingNode = chatWrap.querySelector(".typing-row");
  if (typingNode) {
    const busyTyping = !st.status_danger && /思考|输入|回复中|生成中|正在/.test(st.status_text || "");
    typingNode.classList.toggle("show", !!st.busy || busyTyping);
  }

  if (isSerene) {
    const setTool = (id, path, label) => {
      const b = document.getElementById(id);
      if (b && b.dataset.icoSet !== "1") {
        b.innerHTML = icoSvg(path, 14) + "<span>" + label + "</span>";
        b.dataset.icoSet = "1";
      }
    };
    setTool("btnRoom", "M4 10.5L12 4L20 10.5V19A1 1 0 0 1 19 20H5A1 1 0 0 1 4 19Z M9.5 20V14H14.5V20", "小屋");
    setTool("btnJoint", "M8.5 11A3 3 0 1 1 8.5 5A3 3 0 0 1 8.5 11 M16 11.5A2.5 2.5 0 1 1 16 6.5A2.5 2.5 0 0 1 16 11.5 M3 19C3 15.8 5.4 13.8 8.5 13.8C11.6 13.8 14 15.8 14 19 M14.2 14.5C16.8 14.2 20 15.6 20 19", "联合行动");
    setTool("btnAttach", "M12 5V19 M5 12H19", "附件");
    setTool("btnMore", "M5 12H5.01 M12 12H12.01 M19 12H19.01", "更多");
  }
  const mute = document.getElementById("btnMute");
  const muteState = st.muted ? "off" : "on";
  if (isSerene) {
    if (mute.dataset.icoMute !== muteState) {
      mute.innerHTML = icoSvg(st.muted
        ? "M9.5 4.6A6 6 0 0 1 18 10V14.5 M6 10V15L4 17H16.5 M10 20A2 2 0 0 0 14 20 M3 3L21 21"
        : "M6 10A6 6 0 0 1 18 10V15L20 17H4L6 15Z M10 20A2 2 0 0 0 14 20", 15);
      mute.dataset.icoMute = muteState;
    }
  } else {
    delete mute.dataset.icoMute;
    mute.textContent = st.muted ? "🔕" : "🔔";
  }
  mute.title = st.muted ? "恢复主动通知" : "静音主动通知";
  mute.setAttribute("aria-label", mute.title);
  document.getElementById("btnAlarm").textContent = st.co_alarm_active ? "⏰ 共时闹钟（已开）" : "⏲ 共时闹钟";
  document.getElementById("btnShare").textContent = st.share_state === "on" ? "👀 分享数据（进行中）" : (st.share_state === "asking" ? "⏳ 分享数据（等待确认）" : "🙈 分享数据");
  document.getElementById("btnShift").textContent = st.shift_asking ? "⏳ 起点平移（等待确认）" : "🕰 起点平移";
  document.getElementById("btnConsent").style.display = st.show_consent_btn ? "" : "none";

  // 情境化状态条：仅在共时闹钟、起点平移或数据共享激活时显示
  const ctxRow = document.getElementById("ctxStatusRow");
  if (ctxRow) {
    const items = [];
    if (st.co_alarm_active) items.push({ text: "⏰ 共时闹钟已设置", type: "co_alarm" });
    if (st.shift_asking) items.push({ text: "⏳ 起点平移等待确认", type: "shift" });
    if (st.share_state === "on") items.push({ text: "👀 数据共享中", type: "toggle_share" });
    else if (st.share_state === "asking") items.push({ text: "⏳ 数据共享等待确认", type: "toggle_share" });
    const sig = JSON.stringify(items);
    if (ctxRow.dataset.sig !== sig) {
      ctxRow.dataset.sig = sig;
      ctxRow.innerHTML = "";
      for (const it of items) {
        const pill = document.createElement("button");
        pill.type = "button";
        pill.className = "ctx-pill";
        pill.textContent = it.text;
        pill.addEventListener("click", () => doAction({ type: it.type }));
        ctxRow.appendChild(pill);
      }
      ctxRow.classList.toggle("has-items", items.length > 0);
    }
  }

  // 邀请条
  const invWrap = document.getElementById("invitesWrap");
  const invSig = JSON.stringify(st.invites);
  if (invWrap.dataset.sig !== invSig) {
    invWrap.dataset.sig = invSig;
    invWrap.innerHTML = "";
    for (const inv of st.invites) {
      const chip = document.createElement("div");
      chip.className = "invite-chip";
      if (inv.text) {
        const span = document.createElement("span");
        span.textContent = inv.text;
        chip.appendChild(span);
      }
      for (const b of inv.buttons) {
        const btn = document.createElement("button");
        btn.className = "btn";
        btn.textContent = b.label;
        btn.addEventListener("click", () => doAction(b.action));
        chip.appendChild(btn);
      }
      invWrap.appendChild(chip);
    }
  }

  // 草稿与待发图片
  const draftRow = document.getElementById("draftRow");
  const draftSig = JSON.stringify({
    t: st.draft_text, p: st.draft_is_pending, img: st.pending_image_url, lbl: st.pending_image_label
  });
  if (draftRow.dataset.sig !== draftSig) {
    draftRow.dataset.sig = draftSig;
    draftRow.innerHTML = "";
    if (st.draft_text) {
      const sp = document.createElement("span");
      sp.className = "draft-text" + (st.draft_is_pending ? " active" : "");
      sp.textContent = st.draft_text;
      draftRow.appendChild(sp);
      if (st.draft_is_pending) {
        const x = document.createElement("span");
        x.className = "draft-x";
        x.textContent = "✕";
        x.addEventListener("click", () => doAction({ type: "clear_package_drafts" }));
        draftRow.appendChild(x);
      }
    }
    if (st.pending_image_url || st.pending_image_label) {
      const box = document.createElement("div");
      box.className = "pending-thumb-wrap";
      if (st.pending_image_url) {
        const img = document.createElement("img");
        img.className = "pending-thumb";
        img.src = st.pending_image_url;
        box.appendChild(img);
      } else {
        const sp = document.createElement("span");
        sp.className = "draft-text";
        sp.textContent = st.pending_image_label;
        box.appendChild(sp);
      }
      const x = document.createElement("button");
      x.className = "btn";
      x.style.padding = "1px 6px";
      x.textContent = "✕";
      x.addEventListener("click", () => doAction({ type: "clear_pending_image" }));
      box.appendChild(x);
      draftRow.appendChild(box);
    }
  }

  const entry = document.getElementById("entry");
  entry.disabled = !!st.blocked;
  document.getElementById("btnSend").disabled = !!st.blocked;

  const btnCamera = document.getElementById("btnCamera");
  if (st.camera_busy) {
    cameraPending = false;
    if (cameraPendingTimer) {
      clearTimeout(cameraPendingTimer);
      cameraPendingTimer = null;
    }
    btnCamera.disabled = true;
  } else if (!cameraPending) {
    btnCamera.disabled = false;
  }

  const ocrSeq = Number(st.ocr_seq || 0);
  if (ocrSeq > lastOcrSeq) {
    lastOcrSeq = ocrSeq;
    const ocrText = String(st.ocr_text || "");
    if (ocrText) {
      const start = typeof entry.selectionStart === "number" ? entry.selectionStart : entry.value.length;
      const end = typeof entry.selectionEnd === "number" ? entry.selectionEnd : entry.value.length;
      const before = entry.value.slice(0, start);
      const after = entry.value.slice(end);
      const prefix = before && !/\s$/.test(before) ? "\n" : "";
      const insert = prefix + ocrText;
      entry.value = before + insert + after;
      const pos = before.length + insert.length;
      entry.focus();
      if (typeof entry.setSelectionRange === "function") entry.setSelectionRange(pos, pos);
      if (typeof entry.scrollTop === "number") entry.scrollTop = entry.scrollHeight;
    }
  }

  const lock = document.getElementById("readingLock");
  lock.classList.toggle("open", !!st.reading_mode);

  if (st.voice_state !== undefined) {
    voiceState = st.voice_state || "idle";
    voiceMsgId = st.voice_msg_id ?? null;
  }
  renderMessages(st);
  syncVoiceButtons();
}

/* 顶部与工具栏按钮绑定（附件 / 更多折叠菜单） */
function closeToolMenus() {
  for (const [btnId, menuId] of [["btnAttach", "attachMenu"], ["btnMore", "moreMenu"]]) {
    const b = document.getElementById(btnId), m = document.getElementById(menuId);
    if (b) b.classList.remove("open");
    if (m) m.classList.remove("open");
  }
}
for (const [btnId, menuId] of [["btnAttach", "attachMenu"], ["btnMore", "moreMenu"]]) {
  const b = document.getElementById(btnId), m = document.getElementById(menuId);
  if (b && m) {
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !m.classList.contains("open");
      closeToolMenus();
      if (willOpen) { b.classList.add("open"); m.classList.add("open"); }
    });
    m.addEventListener("click", (e) => {
      if (e.target && e.target.closest("button")) closeToolMenus();
    });
  }
}
document.addEventListener("click", closeToolMenus);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeToolMenus(); });
document.getElementById("cfgSelect").addEventListener("change", (e) => doAction({ type: "pick_config", id: e.target.value }));
document.getElementById("whoSelect").addEventListener("change", (e) => {
  doAction({ type: "pick_who", name: e.target.value });
});
document.getElementById("btnClear").addEventListener("click", () => doAction({ type: "clear" }));
document.getElementById("btnHelp").addEventListener("click", () => doAction({ type: "help" }));
document.getElementById("btnRoom").addEventListener("click", () => doAction({ type: "open_room" }));
document.getElementById("btnMute").addEventListener("click", () => doAction({ type: "toggle_mute" }));
document.getElementById("btnJoint").addEventListener("click", () => doAction({ type: "joint" }));
document.getElementById("btnAlarm").addEventListener("click", () => doAction({ type: "co_alarm" }));
document.getElementById("btnShift").addEventListener("click", () => doAction({ type: "shift" }));
document.getElementById("btnShare").addEventListener("click", () => doAction({ type: "toggle_share" }));
document.getElementById("btnOcr").addEventListener("click", () => doAction({ type: "ocr" }));
document.getElementById("btnImage").addEventListener("click", () => doAction({ type: "pick_image" }));
document.getElementById("btnCamera").addEventListener("click", async () => {
  const btn = document.getElementById("btnCamera");
  if (btn.disabled || (STATE && STATE.camera_busy) || cameraPending) return;
  cameraPending = true;
  btn.disabled = true;
  if (cameraPendingTimer) clearTimeout(cameraPendingTimer);
  cameraPendingTimer = setTimeout(() => {
    cameraPending = false;
    cameraPendingTimer = null;
    if (!STATE || !STATE.camera_busy) btn.disabled = false;
  }, 5000);
  const r = await doAction({ type: "take_photo" });
  if (!r || !r.ok) {
    cameraPending = false;
    if (cameraPendingTimer) {
      clearTimeout(cameraPendingTimer);
      cameraPendingTimer = null;
    }
    if (!STATE || !STATE.camera_busy) btn.disabled = false;
  }
});
document.getElementById("btnReview").addEventListener("click", () => doAction({ type: "review_performance" }));
document.getElementById("btnCoread").addEventListener("click", () => doAction({ type: "reading" }));
document.getElementById("btnConsent").addEventListener("click", () => doAction({ type: "open_consent" }));
document.getElementById("btnEndReading").addEventListener("click", () => doAction({ type: "end_reading" }));

async function sendNow() {
  if (sending) return;
  const el = document.getElementById("entry");
  const raw = el.value;
  const text = raw.trim();
  if (!text && !(STATE && (STATE.pending_image_url || STATE.pending_image_label))) return;
  sending = true;
  try {
    const r = await doAction({ type: "send", text });
    if (r && r.ok && el.value === raw) el.value = "";
  } finally {
    sending = false;
  }
}
document.getElementById("btnSend").addEventListener("click", sendNow);
document.getElementById("entry").addEventListener("keydown", (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendNow();
  }
});

/* 支持在输入框直接 Ctrl+V 粘贴图片 */
document.getElementById("entry").addEventListener("paste", (e) => {
  const items = e.clipboardData && e.clipboardData.items;
  if (!items) return;
  for (const it of items) {
    if (it.type && it.type.startsWith("image/")) {
      const file = it.getAsFile();
      if (!file) continue;
      e.preventDefault();
      const reader = new FileReader();
      reader.onload = () => {
        doAction({ type: "paste_image_data", data_url: reader.result });
      };
      reader.readAsDataURL(file);
      return;
    }
  }
});

/* SSE 实时更新与滚动定位 */
fetchState();
const es = new EventSource(apiUrl("/api/events"));
window.oitMotion?.bind(es);
es.addEventListener("update", () => fetchState());
es.addEventListener("voice_state", (ev) => {
  try {
    const d = JSON.parse(ev.data || "{}");
    voiceState = d.state || "idle";
    voiceMsgId = d.msg_id ?? null;
    syncVoiceButtons();
  } catch (e) {}
});
es.addEventListener("scroll_to", (ev) => {
  try {
    const d = JSON.parse(ev.data || "{}");
    const row = document.querySelector(`.msg-row[data-msg-id="${d.msg_id}"]`);
    if (row && atChatBottom()) {
      row.scrollIntoView({ behavior: "smooth", block: "center" });
      row.classList.add("highlight");
      setTimeout(() => row.classList.remove("highlight"), 1400);
    }
  } catch (e) {}
});
</script>
</body>
</html>
""".replace("</head>", HEAD + "</head>")
