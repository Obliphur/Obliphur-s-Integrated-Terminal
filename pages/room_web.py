# -*- coding: utf-8 -*-
"""情景房间本地 WebView2 服务与纯本地单页前端（零外部依赖，支持离线运行）。"""

import http.server
import os
import ui_motion
import json
import queue
import secrets
import threading
import urllib.parse
from typing import Callable


class RoomWebServer:
    """仅监听 127.0.0.1 随机端口的小屋本地 HTTP + SSE 服务。"""

    def __init__(
        self,
        get_state: Callable[[], dict],
        handle_action: Callable[[dict], dict],
        snapshot_dir: str = "",
        visual_dir: str = "",
        avatar_dir: str = "",
        ref_dir: str = "",
    ):
        self._get_state = get_state
        self._handle_action = handle_action
        self._snapshot_dir = snapshot_dir
        self._visual_dir = visual_dir
        self._avatar_dir = avatar_dir
        self._ref_dir = ref_dir
        self.token = secrets.token_urlsafe(16)
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0
        self._sse_lock = threading.Lock()
        self._sheet_lock = threading.Lock()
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

            def handle(self):
                try:
                    super().handle()
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    # 退出画布或取消过时请求时，WebView2 会主动关闭复用连接。
                    self.close_connection = True

            def _check_token(self) -> tuple[bool, urllib.parse.ParseResult]:
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                tok = (qs.get("token") or [""])[0]
                if not tok:
                    auth = self.headers.get("Authorization") or ""
                    if auth.startswith("Bearer "):
                        tok = auth[7:].strip()
                return (bool(tok) and secrets.compare_digest(tok, srv_ref.token)), parsed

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
                ok, parsed = self._check_token()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "forbidden"})
                    return
                path = parsed.path
                if path in ("/", "/index.html"):
                    html = ui_motion.web_motion(_ROOM_HTML.replace("__TOKEN__", json.dumps(srv_ref.token)).replace("__TOKEN_RAW__", urllib.parse.quote(srv_ref.token)))
                    self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")
                    return
                if path == "/api/state":
                    try:
                        data = srv_ref._get_state()
                        if not isinstance(data, dict) or data.get("ok") is False or "room" not in data:
                            err = data.get("error", "unavailable") if isinstance(data, dict) else "unavailable"
                            self._send_json(503, {"ok": False, "error": err})
                        else:
                            self._send_json(200, {"ok": True, "state": data})
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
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
                if path in ("/assets/room_art.png", "/assets/room_bodies.png", "/assets/room_user.png",
                            "/assets/room_rest.png", "/assets/room_relax.png", "/assets/room_keys.png"):
                    from pathlib import Path
                    try:
                        data = Path(__file__).with_name(path.rsplit('/',1)[1]).read_bytes()
                    except OSError:
                        self._send_json(404, {"ok": False, "error": "art_not_found"})
                        return
                    self._send_bytes(200, data, "image/png")
                    return
                if path == "/assets/room_scene.css":
                    self._send_bytes(200, SCENE_CSS.encode("utf-8"), "text/css; charset=utf-8", cache="no-store")
                    return
                if path == "/assets/room_scene.js":
                    self._send_bytes(200, SCENE_JS.encode("utf-8"), "application/javascript; charset=utf-8", cache="no-store")
                    return
                if path == "/api/events":
                    self._handle_sse()
                    return
                def _serve_local_image(base_dir: str, rel_name: str, cache: str = "no-store") -> bool:
                    import os as _os
                    if not base_dir:
                        return False
                    fname = _os.path.basename(urllib.parse.unquote(rel_name))
                    fpath = _os.path.join(base_dir, fname) if fname else ""
                    if fpath and _os.path.isfile(fpath):
                        try:
                            with open(fpath, "rb") as _f:
                                raw = _f.read()
                            ext = _os.path.splitext(fname)[1].lower()
                            ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                                     ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "application/octet-stream")
                            self._send_bytes(200, raw, ctype, cache=cache)
                            return True
                        except OSError:
                            pass
                    return False

                if path.startswith("/api/snapshot/") and srv_ref._snapshot_dir:
                    if _serve_local_image(srv_ref._snapshot_dir, path[len("/api/snapshot/"):]):
                        return
                    self._send_json(404, {"ok": False, "error": "snapshot_not_found"})
                    return
                if path.startswith("/api/visual/scene/") and srv_ref._visual_dir:
                    if _serve_local_image(os.path.join(srv_ref._visual_dir, "scenes"), path[len("/api/visual/scene/"):]):
                        return
                    self._send_json(404, {"ok": False, "error": "visual_not_found"})
                    return
                if path.startswith('/api/visual/furniture/') and srv_ref._visual_dir:
                    import re
                    name = path.removeprefix('/api/visual/furniture/')
                    if re.fullmatch(r'[a-f0-9]{64}\.png', name) and _serve_local_image(
                            os.path.join(srv_ref._visual_dir, 'furniture'), name):
                        return
                    self._send_json(404, {'ok': False, 'error': 'visual_not_found'})
                    return
                if path.startswith("/api/visual/standee/") and srv_ref._visual_dir:
                    if _serve_local_image(os.path.join(srv_ref._visual_dir, "standees"), path[len("/api/visual/standee/"):]):
                        return
                    self._send_json(404, {"ok": False, "error": "visual_not_found"})
                    return
                if path.startswith("/api/avatar/") and srv_ref._avatar_dir:
                    if _serve_local_image(srv_ref._avatar_dir, path[len("/api/avatar/"):]):
                        return
                    self._send_json(404, {"ok": False, "error": "avatar_not_found"})
                    return
                if path.startswith("/api/ref/") and srv_ref._ref_dir:
                    if _serve_local_image(srv_ref._ref_dir, path[len("/api/ref/"):]):
                        return
                    self._send_json(404, {"ok": False, "error": "ref_not_found"})
                    return
                self._send_json(404, {"ok": False, "error": "not_found"})

            def do_POST(self):
                ok, parsed = self._check_token()
                if not ok:
                    self._send_json(403, {"ok": False, "error": "forbidden"})
                    return
                if parsed.path != "/api/action":
                    self._send_json(404, {"ok": False, "error": "not_found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                    if length < 0 or length > 6 * 1024 * 1024:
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
                    if isinstance(res, dict) and any(k in res for k in ('_sheet','_outfit_sheet')):
                        import base64
                        import ai_assist
                        outfit = res.pop('_outfit_sheet', None)
                        clothing = res.pop('_sheet', None)
                        if not srv_ref._sheet_lock.acquire(blocking=False):
                            self._send_json(200, dict(ok=False, toast='已有合图在生成，请稍后再试', warn=True))
                            return
                        try:
                            if outfit:
                                profile, prompt, refs = outfit
                                ratio = '3:2'
                            else:
                                profile, names = clothing
                                prompt, ratio = wardrobe_sheet(names)
                                refs = []
                            raw, mime = ai_assist.generate_image(profile, prompt, reference_images=refs,
                                                                 aspect_ratio=ratio, image_size='1K', timeout=300.0)
                            if mime not in ('image/png', 'image/jpeg', 'image/webp') or len(raw)>16777216:
                                raise ValueError()
                            res['image'] = 'data:'+mime+';base64,'+base64.b64encode(raw).decode('ascii')
                        except Exception:
                            res = dict(ok=False, toast='合图生成失败，请检查生图配置', warn=True)
                        finally:
                            srv_ref._sheet_lock.release()
                    if body.get("type") == "live_pov" and isinstance(res, dict) and res.get("scene"):
                        scene = res["scene"]
                        scene["patterns"] = scene_tiles(scene["parts"], body.get("materials"))
                    if body.get("type") == "local_pov" and isinstance(res, dict) and "_camera" in res:
                        import base64
                        from comm.room_perspective import render_perspective
                        raw = render_perspective(*res.pop("_camera"))
                        res["png"] = base64.b64encode(raw).decode("ascii")
                    self._send_json(200, res if isinstance(res, dict) else {"ok": True})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})

            def _handle_sse(self):
                self.close_connection = True
                q: queue.Queue = queue.Queue(maxsize=32)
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
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True, name="oit-room-web")
        self._thread.start()
        return self.url

    def notify_update(self, reason: str = "refresh"):
        """通知所有已连接的 WebView2 前端增量拉取最新状态。"""
        self.notify("update", {"reason": reason})

    def notify(self, event, data):
        payload = f"event: {event}\ndata: {json.dumps(data)}\n\n".encode("utf-8")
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
from .room_scene import SCENE_CSS, SCENE_JS
from .room_controls import CONTROLS_JS
from .room_pov import POV_JS, scene_tiles
from .room_closet import CLOSET_JS, wardrobe_sheet
from .room_atlas import ATLAS_JS
from .room_outfit_art import OUTFIT_JS

_ROOM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OIT 小屋</title>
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
    --danger: #ef4444;
    --warn: #f59e0b;
    --npc: #a78bfa;
    --me: #a6e3a1;
    --pos: #94e2d5;
    --door: #f6c177;
    --map-bg: #12161f;
    --map-fg: #dce4f2;
    --map-border: #293245;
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
  .app-shell {
    display: flex; flex-direction: column;
    width: 100%; height: 100%;
    overflow: hidden;
  }
  .portrait-pane {
    position: relative;
    grid-column: 1; grid-row: 1 / span 2;
    min-width: 180px;
    max-width: min(680px, 46vw);
    min-height: 0;
    display: flex; flex-direction: column;
    background: var(--bg-card);
    border: 1px solid color-mix(in srgb, var(--text) 12%, var(--border));
    border-radius: 12px;
    overflow: visible;
  }
  .portrait-pane[hidden] { display: none !important; }
  .portrait-inner {
    display: flex; flex-direction: column;
    width: 100%; height: 100%; min-height: 0;
    border-radius: 12px; overflow: hidden;
  }
  .portrait-hdr {
    display: flex; align-items: center; gap: 4px;
    padding: 6px 8px;
    border-bottom: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
    flex-shrink: 0;
  }
  .portrait-title {
    font-size: 12px; font-weight: 700; color: var(--text);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    flex: 1; min-width: 0;
  }
  .portrait-btn {
    appearance: none; border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border));
    background: var(--bg); color: var(--text);
    border-radius: 6px; padding: 3px 6px;
    font-size: 11px; line-height: 1.2; cursor: pointer; font-family: inherit;
    flex-shrink: 0;
  }
  .portrait-btn:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
  .portrait-btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .portrait-body {
    position: relative; flex: 1; min-height: 0;
    display: flex; align-items: center; justify-content: center;
    background: color-mix(in srgb, var(--text) 4%, var(--bg));
    overflow: hidden;
  }
  .portrait-img {
    width: 100%; height: 100%;
    object-fit: cover; object-position: center top;
    display: block; cursor: zoom-in;
  }
  .portrait-img[hidden], .portrait-empty[hidden], .portrait-caption[hidden] {
    display: none !important;
  }
  .portrait-empty {
    padding: 16px; text-align: center;
    display: flex; flex-direction: column; align-items: center; gap: 10px;
    color: var(--text-dim); font-size: 12px;
  }
  .portrait-caption {
    flex-shrink: 0;
    background: var(--bg-card);
    border-top: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
    padding: 6px 9px;
    font-size: 11px; color: var(--text-dim); line-height: 1.38;
  }
  .portrait-resizer {
    position: absolute; top: 8px; bottom: 8px; right: -8px; width: 7px;
    cursor: ew-resize; z-index: 20; border-radius: 4px;
    background: transparent;
    transition: background .14s;
  }
  .portrait-resizer:hover, .portrait-resizer.dragging {
    background: color-mix(in srgb, var(--accent) 42%, transparent);
  }
  body.is-resizing-portrait { cursor: ew-resize !important; user-select: none !important; }
  body.is-resizing-portrait .portrait-img { pointer-events: none; }
  .app {
    display: flex; flex-direction: column;
    flex: 1; min-width: 0; height: 100%;
    padding: 8px 12px 10px;
    gap: 8px;
  }
  /* 顶栏 */
  .hdr {
    display: flex; align-items: center; gap: 10px; flex-wrap: nowrap;
    min-height: 36px;
    padding: 0 2px 6px;
    border-bottom: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
  }
  .hdr-left { display: flex; align-items: center; gap: 12px; min-width: 0; flex: 1; }
  .hdr-right { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
  .room-title {
    font-size: 18px; font-weight: 700; letter-spacing: 0.2px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .room-theme {
    font-size: 12px; color: var(--accent); white-space: nowrap;
    opacity: 0.9;
  }
  .room-theme.locked { color: var(--danger); opacity: 1; }
  .auto-status {
    font-size: 12px; color: var(--text-dim); cursor: pointer;
    padding: 4px 8px; border-radius: 7px; transition: background .15s, color .15s;
    white-space: nowrap;
  }
  .auto-status.on { color: var(--accent); }
  .auto-status:hover { background: color-mix(in srgb, var(--text) 7%, transparent); }

  .btn {
    appearance: none; border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border));
    background: var(--bg-card); color: var(--text);
    padding: 6px 12px; border-radius: 8px;
    font-size: 12.5px; cursor: pointer; font-family: inherit;
    transition: background .14s, border-color .14s, color .14s, transform .08s;
    white-space: nowrap;
  }
  .btn:hover:not(:disabled) {
    border-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 10%, var(--bg-card));
  }
  .btn:active:not(:disabled) { transform: translateY(1px); }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-accent {
    background: var(--accent-fill, var(--accent));
    color: var(--on-accent-fill, var(--bg));
    border-color: var(--accent-fill, var(--accent));
    font-weight: 600;
  }
  .btn-accent:hover:not(:disabled) {
    filter: brightness(1.08);
    border-color: var(--accent-hover);
  }
  .select {
    background: var(--bg-card); color: var(--text);
    border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border)); border-radius: 8px;
    padding: 6px 10px; font-size: 12.5px; font-family: inherit;
    max-width: 220px; outline: none; cursor: pointer;
    transition: border-color .14s;
  }
  .select:hover { border-color: color-mix(in srgb, var(--accent) 55%, var(--border)); }
  .select:focus { border-color: var(--accent); }

  /* 主体栏：未开立绘时为双栏；开启立绘后立绘放在左侧列，顶底与中间/右侧卡片严格对齐 */
  .main {
    --portrait-w: 260px;
    display: grid;
    grid-template-columns: minmax(0, 1.38fr) minmax(300px, 0.88fr);
    grid-template-rows: minmax(0, 1fr) auto;
    gap: 10px;
    flex: 1; min-height: 0;
  }
  .app-shell.has-portrait .main {
    grid-template-columns: var(--portrait-w) minmax(0, 1.50fr) minmax(256px, 0.72fr);
  }
  .app-shell.has-portrait .room-panel { grid-column: 2; grid-row: 1; }
  .app-shell.has-portrait .room-occupants { grid-column: 2; grid-row: 2; }
  .app-shell.has-portrait .room-occupants + .panel { grid-column: 3; grid-row: 1 / span 2; }
  .main > .room-panel {
    grid-column: 1; grid-row: 1;
    padding: 8px 10px;
    gap: 6px;
  }
  .panel {
    background: var(--bg-card);
    border: 1px solid color-mix(in srgb, var(--text) 12%, var(--border));
    border-radius: 12px;
    display: flex; flex-direction: column;
    min-height: 0; overflow: hidden;
    padding: 10px 12px;
    gap: 8px;
  }

  /* 放大保留原画布、镜头和输入焦点，弹窗与菜单仍在其上层。 */
  .scene-viewport { display:flex; position:relative; flex:1; min-height:0; }
  #btnExpandView {
    position:absolute; top:9px; left:10px; z-index:7;
    display:grid; place-items:center; width:32px; height:32px; padding:0;
    color:var(--text); background:color-mix(in srgb, var(--bg-card) 84%, transparent);
    border:1px solid var(--border); border-radius:9px; cursor:pointer;
  }
  #btnExpandView:is(:hover,:focus-visible) { color:var(--accent); background:var(--bg-card); }
  #btnExpandView .shrink, .scene-expanded #btnExpandView .expand { display:none; }
  .scene-expanded #btnExpandView .shrink { display:block; }
  .scene-expanded .hdr, .scene-expanded .main > :not(.room-panel),
  .scene-expanded .room-panel > :not(.scene-viewport) { display:none !important; }
  .scene-expanded .scene-viewport { position:fixed; inset:0; z-index:50; background:var(--bg); }
  .scene-expanded #sceneStage { border:none; border-radius:0; outline:none; }
  .ambience {
    font-size: 12.5px; color: var(--text-dim); line-height: 1.45;
    padding: 0 2px;
  }
  /* 悬停提示已由画布内悬浮气泡承担，隐藏底部占位行以释放纵向空间 */
  .hover-tip { display: none; }
  .occ-bar {
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
    font-size: 12.5px; color: var(--text-dim);
  }
  .room-occupants {
    grid-column: 1; grid-row: 2;
    padding: 6px 10px;
    min-height: 0;
    background: var(--bg-card);
    border: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
    border-radius: 10px;
  }
  .room-occupants + .panel { grid-column: 2; grid-row: 1 / span 2; }
  .chip {
    display: inline-flex; align-items: center; gap: 4px;
    background: var(--bg); color: var(--text);
    border: 1px solid color-mix(in srgb, var(--text) 12%, var(--border)); border-radius: 8px;
    padding: 4px 10px; font-size: 12.5px;
    transition: border-color .14s, background .14s;
  }
  .chip.me { color: var(--accent); cursor: pointer; }
  .chip.me:hover { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 10%, var(--bg)); }
  .chip.npc { cursor: pointer; }
  .chip.npc:hover { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 10%, var(--bg)); }

  /* 右侧日志与输入 */
  .log-head {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding-bottom: 4px;
  }
  .log-title { font-size: 14px; font-weight: 700; letter-spacing: 0.2px; }
  .busy-lbl { font-size: 12px; color: var(--accent); }
  .hdr-menu-wrap { position: relative; display: inline-flex; align-items: center; }
  .hdr-popover {
    position: absolute; right: 0; top: calc(100% + 6px); z-index: 45;
    min-width: 144px; padding: 5px; border-radius: 10px;
    background: var(--bg-card); border: 1px solid var(--border);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.28);
    display: none; flex-direction: column; gap: 3px;
  }
  #roomManageMenu { max-width:min(84vw,320px); }
  #roomSelect, #btnViewMode { width:100%; min-width:0; }
  #roomManageMenu [hidden] { display:none; }
  .hdr-popover.open { display: flex; }
  .hdr-popover .btn { width: 100%; text-align: left; justify-content: flex-start; border-color: transparent; background: transparent; }
  .hdr-popover .btn:hover:not(:disabled) { border-color: var(--accent); background: rgba(255,255,255,0.06); }
  #btnClearLogs {
    padding: 4px 8px; border-color: transparent; background: transparent;
    color: var(--text-dim);
  }
  #btnClearLogs:hover:not(:disabled) {
    color: var(--danger);
    border-color: color-mix(in srgb, var(--border) 72%, transparent);
    background: color-mix(in srgb, var(--danger) 10%, transparent);
  }
  .log-box {
    flex: 1; min-height: 0;
    background: var(--bg);
    border: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
    border-radius: 10px;
    padding: 12px 14px;
    overflow-y: auto;
    user-select: text;
    line-height: 1.62;
    font-size: 13.5px;
  }
  /* 地图占位样式已迁至 room_scene.css */
  .log-msg {
    margin: 10px 0 14px;
    padding: 2px 0 2px 12px;
    border-left: 2px solid color-mix(in srgb, var(--npc) 38%, var(--border));
  }
  .log-msg.is-me {
    border-left-color: color-mix(in srgb, var(--accent) 55%, var(--border));
  }
  .log-who-row {
    display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
    margin-bottom: 4px;
  }
  .log-who-me { color: var(--accent); font-weight: 650; font-size: 13px; letter-spacing: 0.01em; }
  .log-who-npc { color: var(--npc); font-weight: 650; font-size: 13px; letter-spacing: 0.01em; }
  .log-room-tag {
    display: inline-flex; align-items: center;
    padding: 1px 6px; border-radius: 999px;
    font-size: 11px; color: var(--text-dim);
    background: color-mix(in srgb, var(--text) 6%, transparent);
    border: 1px solid color-mix(in srgb, var(--text) 8%, transparent);
    white-space: nowrap;
  }
  .log-meta-tag {
    display: inline-flex; align-items: center;
    padding: 1px 6px; border-radius: 999px;
    font-size: 11px; color: var(--text-dim);
    background: color-mix(in srgb, var(--warn) 10%, transparent);
  }
  .log-meta-tag.muffled {
    color: var(--danger);
    background: color-mix(in srgb, var(--danger) 10%, transparent);
  }
  .log-act {
    display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap;
    margin: 3px 0; padding: 2px 8px;
    border-left: 2px solid color-mix(in srgb, var(--warn) 45%, transparent);
    border-radius: 0 5px 5px 0;
    background: color-mix(in srgb, var(--text) 2.5%, transparent);
    color: var(--text-dim); font-size: 12px; line-height: 1.5; font-style: italic;
  }
  .log-act-badge {
    font-style: normal; font-size: 11px; font-weight: 600;
    color: color-mix(in srgb, var(--warn) 86%, var(--text));
    white-space: nowrap;
  }
  .log-speech {
    color: var(--text); margin-top: 3px;
    font-size: 13.5px; line-height: 1.72;
    white-space: pre-wrap; word-break: break-word;
  }
  .log-speech.is-whisper {
    color: color-mix(in srgb, var(--text) 80%, var(--text-dim));
    font-style: italic;
  }
  .log-speech.is-shout {
    font-weight: 600;
    letter-spacing: 0.015em;
  }
  .log-muffled-blk {
    display: inline-block;
    min-width: 0.9em;
    color: transparent;
    background: color-mix(in srgb, var(--text-dim) 28%, transparent);
    border-radius: 3px;
    margin: 0 1px;
    vertical-align: -0.1em;
    height: 1em;
    line-height: 1em;
    user-select: none;
  }
  .log-snap {
    margin: 12px 0; padding: 10px 10px 12px;
    border: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
    border-radius: 12px;
    background: color-mix(in srgb, var(--bg-card) 92%, var(--bg));
    box-shadow: 0 6px 18px -10px rgba(0,0,0,0.28);
  }
  .log-snap-cap { font-size: 12px; color: var(--text-dim); margin-bottom: 8px; display: flex; align-items: center; gap: 6px; }
  .log-snap-img { max-width: 100%; max-height: 360px; border-radius: 8px; display: block; cursor: pointer; }
  .log-sys {
    color: var(--text-dim); margin: 8px 0; font-size: 12px;
    display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
    padding: 2px 4px; opacity: 0.88;
  }
  .log-private {
    color: var(--text-dim); font-style: italic; margin: 6px 0; font-size: 12px;
    padding: 3px 10px;
    border-left: 2px dotted color-mix(in srgb, var(--text-dim) 45%, transparent);
  }
  .snap-panel {
    display: none; align-items: center; gap: 8px; flex-wrap: wrap;
    padding: 9px 12px; border: 1px solid color-mix(in srgb, var(--accent) 55%, var(--border));
    border-radius: 10px;
    background: color-mix(in srgb, var(--accent) 8%, var(--bg-card));
    font-size: 12.5px;
  }
  .snap-panel.open { display: flex; }
  #snapPoseRow[hidden] { display:none; }
  #snapView { max-width: 160px; }
  .snap-panel select, .snap-panel input {
    background: var(--bg-card); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 8px; font-size: 12px; font-family: inherit;
    outline: none;
  }
  .snap-panel select:focus, .snap-panel input:focus { border-color: var(--accent); }

  /* 右侧底部状态与输入分组（弱化低频控件视觉噪音，统一收拢节奏） */
  .hand-bar {
    display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
    padding-top: 2px;
  }
  .hand-pill {
    background: transparent; color: var(--text-dim);
    border: 1px solid color-mix(in srgb, var(--text) 10%, var(--border));
    border-radius: 999px;
    padding: 2px 10px; font-size: 12px; cursor: default;
    transition: border-color .14s, color .14s, background .14s;
  }
  .hand-pill.holding { color: var(--accent); cursor: pointer; border-color: color-mix(in srgb, var(--accent) 45%, var(--border)); }
  .hand-pill.holding:hover { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 10%, transparent); }
  .hand-pill.held { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 55%, transparent); cursor: pointer; }
  .hand-pill.held:hover { border-color: var(--danger); background: color-mix(in srgb, var(--danger) 10%, transparent); }
  .hand-pill.bound { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 55%, transparent); }
  .dim-tip { font-size: 11.5px; color: var(--text-dim); opacity: 0.78; }

  .pending-list {
    display: flex; flex-direction: column; gap: 4px; max-height: 84px; overflow-y: auto;
  }
  .pending-list:empty { display: none; }
  .pending-item {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    background: color-mix(in srgb, var(--accent) 7%, var(--bg));
    border: 1px solid color-mix(in srgb, var(--border) 72%, transparent);
    border-radius: 8px;
    padding: 4px 10px; font-size: 12px; color: var(--accent);
  }
  .pending-del {
    color: var(--text-dim); cursor: pointer; padding: 0 4px; font-weight: 700;
  }
  .pending-del:hover { color: var(--danger); }

  .composer-box {
    display: flex; flex-direction: column; gap: 6px;
    background: var(--bg);
    border: 1px solid color-mix(in srgb, var(--text) 14%, var(--border));
    border-radius: 12px;
    padding: 7px 10px 8px;
    transition: border-color .15s, box-shadow .15s;
  }
  .composer-box:focus-within {
    border-color: var(--accent);
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 16%, transparent);
  }
  .vol-bar {
    display: flex; align-items: center; gap: 8px; row-gap: 4px; flex-wrap: wrap; font-size: 12px;
    color: var(--text-dim);
    padding-bottom: 5px;
    min-width: 0;
    border-bottom: 1px solid color-mix(in srgb, var(--text) 8%, var(--border));
  }
  .vol-bar label {
    display: inline-flex; align-items: center; gap: 4px; cursor: pointer; white-space: nowrap;
    transition: color .12s;
  }
  .vol-bar label:has(input:checked:not(:disabled)) { color: var(--text); }
  .vol-bar label:has(input:disabled) { opacity: 0.52; cursor: not-allowed; }
  .vol-hint {
    color: var(--text-dim); opacity: 0.72; font-size: 11.5px;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; min-width: 0;
    text-align: right;
  }
  .app-shell.has-portrait .vol-hint {
    flex: 1 1 100%;
    text-align: left;
  }

  .inp-row { display: flex; gap: 10px; align-items: flex-end; }
  .entry {
    flex: 1; min-height: 52px; max-height: 116px; resize: none;
    background: transparent; color: var(--text);
    border: none; border-radius: 6px;
    padding: 4px 2px; font-family: inherit; font-size: 13.5px; line-height: 1.5;
    outline: none;
  }
  #btnSend {
    height: 34px; padding: 0 16px; border-radius: 9px; flex-shrink: 0;
  }

  /* 悬浮菜单与多级子菜单 */
  .menu {
    position: fixed; z-index: 900; min-width: 196px; max-width: 290px;
    background: color-mix(in srgb, var(--bg-card) 94%, transparent);
    backdrop-filter: blur(12px);
    border: 1px solid color-mix(in srgb, var(--text) 12%, var(--border));
    border-radius: 12px; padding: 5px;
    box-shadow: 0 16px 36px -10px rgba(0,0,0,0.38), 0 2px 8px rgba(0,0,0,0.12);
    display: none; max-height:calc(100vh - 20px); overflow-y:auto;
  }
  .menu.open { display: block; animation: fadeIn .12s ease-out; }
  .menu-item {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 7px 11px; border-radius: 7px; font-size: 12.5px; cursor: pointer;
    color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .menu-item-label { overflow: hidden; text-overflow: ellipsis; }
  .menu-item-arrow { color: var(--text-dim); font-size: 11px; flex-shrink: 0; }
  .menu-item:hover, .menu-item.active { background: color-mix(in srgb, var(--accent) 14%, transparent); color: var(--accent); }
  .menu-item:hover .menu-item-arrow, .menu-item.active .menu-item-arrow { color: var(--accent); }
  .menu-sep { height: 1px; background: var(--border); margin: 4px 6px; }

  /* 弹窗（工作室浮层质感） */
  .modal-mask {
    position: fixed; inset: 0; z-index: 1000;
    background: rgba(10,14,22,0.46);
    backdrop-filter: blur(5px);
    display: none; align-items: center; justify-content: center;
    padding: 18px;
  }
  .modal-mask.open { display: flex; }
  .modal {
    width: 560px; max-width: 100%; max-height: 88vh;
    background: var(--bg-card); border: 1px solid color-mix(in srgb, var(--text) 12%, var(--border));
    border-radius: 16px;
    box-shadow: 0 24px 60px -18px rgba(0,0,0,0.48), 0 4px 16px rgba(0,0,0,0.16);
    display: flex; flex-direction: column; overflow: hidden;
    animation: modalPop .16s cubic-bezier(.22,.61,.36,1);
  }
  @keyframes modalPop {
    from { opacity: 0; transform: translateY(6px) scale(0.985); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }
  .modal-hdr {
    display: flex; align-items: center; justify-content: space-between;
    padding: 14px 18px;
    border-bottom: 1px solid color-mix(in srgb, var(--text) 9%, var(--border));
    font-size: 14.5px; font-weight: 650; letter-spacing: 0.015em;
  }
  .modal-body {
    padding: 16px 18px; overflow-y: auto; display: flex; flex-direction: column; gap: 11px;
    background: color-mix(in srgb, var(--bg) 52%, var(--bg-card));
  }
  .modal-ftr {
    padding: 12px 18px;
    border-top: 1px solid color-mix(in srgb, var(--text) 9%, var(--border));
    display: flex; justify-content: flex-end; gap: 8px;
    background: var(--bg-card);
  }
  /* 纸条与来信专用质感卡片（书桌留物 & 储物柜阅读） */
  .paper-card {
    position: relative;
    background: linear-gradient(180deg, #faf5e8 0%, #f3ead5 100%);
    color: #2f261c;
    border: 1px solid #d8c8a8;
    border-radius: 6px;
    padding: 14px 16px 12px;
    box-shadow: 0 4px 14px rgba(0,0,0,0.22), inset 0 1px 0 rgba(255,255,255,0.65);
    font-family: "Georgia", "Songti SC", "SimSun", serif;
  }
  .paper-card.paper-letter {
    background: linear-gradient(180deg, #fbf7ee 0%, #efe4cc 100%);
    border-color: #c5ae82;
    border-left: 4px solid #8c2f39;
    padding-left: 18px;
  }
  .paper-card.paper-item {
    background: var(--bg-card);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    font-family: inherit;
    box-shadow: none;
  }
  .paper-hdr {
    display: flex; align-items: baseline; justify-content: space-between; gap: 8px;
    border-bottom: 1px dashed rgba(110,88,58,0.28);
    padding-bottom: 6px; margin-bottom: 8px;
  }
  .paper-card.paper-item .paper-hdr { border-bottom-color: var(--border); }
  .paper-title { font-size: 14.5px; font-weight: 700; letter-spacing: 0.3px; }
  .paper-meta { font-size: 11.5px; opacity: 0.72; white-space: nowrap; }
  .paper-body {
    font-size: 13.5px; line-height: 1.72; white-space: pre-wrap;
    letter-spacing: 0.2px;
  }
  .paper-sign {
    margin-top: 8px; text-align: right; font-size: 12px; font-style: italic; opacity: 0.78;
  }
  .paper-ops {
    display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px;
    padding-top: 8px; border-top: 1px dashed rgba(110,88,58,0.22);
    font-family: inherit;
  }
  .paper-card.paper-item .paper-ops { border-top-color: var(--border); }
  .paper-card:not(.paper-item) .btn {
    background: rgba(255,252,244,0.85);
    color: #3d3124;
    border-color: #cbb996;
    font-size: 12px;
  }
  .paper-card:not(.paper-item) .btn:hover {
    background: #fffdf7;
    border-color: #9e8455;
  }
  .field-label { font-size: 12.5px; font-weight: 600; color: var(--text); margin-bottom: 4px; }
  .input, .textarea {
    width: 100%; background: var(--bg-card); color: var(--text);
    border: 1px solid var(--border); border-radius: 6px;
    padding: 7px 9px; font-family: inherit; font-size: 13px; outline: none;
  }
  .input:focus, .textarea:focus { border-color: var(--accent); }
  .textarea { min-height: 68px; resize: vertical; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 12px; }
  .part-table {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px;
  }
  .part-row {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 5px 8px; border-radius: 6px;
    border: 1px solid var(--border); background: var(--bg);
    font-size: 12.5px; cursor: pointer;
    transition: border-color .12s, background .12s;
  }
  .part-row:hover:not(.disabled) { border-color: var(--accent); }
  .part-row.checked { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 12%, transparent); }
  .part-row.disabled { opacity: 0.45; cursor: not-allowed; }
  .part-row-left { display: flex; align-items: center; gap: 6px; min-width: 0; }
  .part-tags { display: flex; gap: 4px; flex-shrink: 0; }
  .part-tag {
    font-size: 11px; padding: 1px 5px; border-radius: 4px;
    background: color-mix(in srgb, var(--accent) 18%, transparent); color: var(--accent);
    white-space: nowrap;
  }
  .part-tag.gaze { background: rgba(196,167,231,0.2); color: #c4a7e7; }
  .sel-summary {
    display: flex; flex-wrap: wrap; gap: 10px;
    font-size: 12px; color: var(--text-dim);
    padding: 5px 8px; border-radius: 6px;
    background: var(--bg); border: 1px solid var(--border);
  }
  .sel-summary b { color: var(--accent); font-weight: 600; }
  .radio-opt {
    display: flex; align-items: center; gap: 6px; font-size: 12.5px; cursor: pointer;
  }
  .radio-opt.disabled { opacity: 0.45; cursor: not-allowed; }
  .row-between { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .card-box {
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px;
  }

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
    animation: fadeIn .15s ease-out;
  }
  .toast.warn { border-color: var(--warn); color: var(--text); }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(-6px); } to { opacity: 1; transform: translateY(0); } }
""" + SERENE_CSS + r"""
html[data-theme-name^="serene"] .wardrobe-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr)); gap:10px; }
html[data-theme-name^="serene"] .wardrobe-grid .btn { min-height:60px; padding:12px; overflow-wrap:anywhere; }
html:not([data-theme-name^="serene"]) .wardrobe-grid { display:flex; flex-direction:column; gap:6px; }
html[data-theme-name^="serene"] .ambience {
  padding-inline:2px;
  line-height:1.65; max-height:5em; overflow:auto; flex-shrink:0;
}
.scene-mark { display:none; }
html[data-theme-name^="serene"] .scene-heading {
  display:flex; align-items:center; gap:12px; flex:none;
}
html[data-theme-name^="serene"] .scene-mark {
  display:block; flex:none; width:58px; height:34px;
  color:var(--accent); border-radius:10px; background:var(--wash);
}
.scene-mark .moon, .scene-mark[data-light="night"] .sun { display:none; }
.scene-mark[data-light="night"] .moon { display:block; }
.scene-mark[data-light="dawn"] .sun { transform:translate(-12px,7px); }
.scene-mark[data-light="dusk"] .sun { transform:translate(12px,7px); }
@media(max-width:800px),(max-height:540px) {
  html[data-theme-name^="serene"] .scene-mark { display:none; }
}
html[data-theme-name^="serene"] .wardrobe-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 168px), 1fr));
  gap: var(--sp-3);
}
html[data-theme-name^="serene"] .wardrobe-grid .btn {
  display: flex; flex-direction: column; align-items: stretch; gap: var(--sp-2);
  min-height: 112px; padding: var(--sp-2); border-radius: var(--r-md);
  border-color: var(--hairline); background: var(--bg-card); overflow-wrap: anywhere;
  transition: transform var(--dur-fast) var(--ease-calm), border-color var(--dur-fast) var(--ease-calm), box-shadow var(--dur-fast) var(--ease-calm);
}
html[data-theme-name^="serene"] .wardrobe-grid .btn:hover {
  border-color: var(--edge); box-shadow: var(--lift); transform: translateY(-1px);
}
html[data-theme-name^="serene"] .wardrobe-grid .btn.btn-accent {
  border-color: var(--accent); background: var(--wash-soft); color: var(--text-strong);
  box-shadow: inset 0 2px 0 var(--accent);
}
html[data-theme-name^="serene"] .wardrobe-grid .btn.is-gift {
  border-left: 3px solid var(--gold);
  background: color-mix(in srgb, var(--gold) 6%, var(--bg-card));
}
.wardrobe-preview { display: none; }
html[data-theme-name^="serene"] .wardrobe-preview {
  display: flex; align-items: center; justify-content: center;
  height: 54px; border-radius: var(--r-sm);
  background: color-mix(in srgb, var(--border) 34%, var(--bg));
  color: var(--text-dim);
}
html[data-theme-name^="serene"] .wardrobe-grid .btn.is-gift .wardrobe-preview {
  background: color-mix(in srgb, var(--gold) 12%, var(--bg));
  color: var(--gold);
}
html[data-theme-name^="serene"] .wardrobe-meta {
  font-size: 12.5px; line-height: 1.45; text-align: left; padding: 0 var(--sp-1) var(--sp-1);
}
html[data-theme-name^="serene"] :is(.card-box, .sel-summary, .toast) {
  border-radius: var(--r-sm); border-color: var(--hairline);
}
html[data-theme-name^="serene"] .part-tag {
  border-radius: var(--r-xs);
}
html[data-theme-name^="serene"] .room-title { color: var(--accent); display: inline-flex; align-items: center; gap: 8px; }
html[data-theme-name^="serene"] .log-title { display: inline-flex; align-items: center; gap: 6px; }
@media (max-width: 900px) {
  .main {
    display: flex !important;
    flex-direction: column !important;
    gap: 10px;
  }
  .main > .room-panel { flex: 1.05; min-height: 290px; }
  .room-occupants { flex: none; }
  .room-occupants + .panel { flex: 1; min-height: 230px; }
}
.chip-name { font-weight: 600; color: var(--text); }
.chip.me .chip-name { color: var(--accent); }
.chip-meta {
  font-size: 11px; color: var(--text-dim);
  padding-left: 5px;
  white-space: nowrap;
  border-left: 1px solid color-mix(in srgb, var(--text) 14%, var(--border));
}
</style>
<link rel="stylesheet" href="/assets/room_scene.css?token=__TOKEN_RAW__" />
</head>
<body>
<div class="app-shell" id="appShell">
<div class="app">
  <div class="hdr">
    <div class="hdr-left">
      <button class="btn" id="btnBack">← 返回沟通</button>
      <div class="room-title" id="roomTitle">加载中…</div>
      <div class="room-theme" id="roomTheme" hidden></div>
    </div>
    <div class="hdr-right">
      <button class="btn" id="btnPortraitToggle" type="button" title="收起左侧导航栏并显示第一人称立绘">显示立绘</button>
      <div class="hdr-menu-wrap">
        <button class="btn" id="btnRoomManage" type="button">房间管理 ▾</button>
        <div class="hdr-popover" id="roomManageMenu">
          <select class="select" id="roomSelect" aria-label="切换房间"></select>
          <select class="select" id="btnViewMode" aria-label="视角">
            <option value="iso">视角：等距剖面</option>
            <option value="plan">视角：平面蓝图</option>
            <option value="pov">视角：三维视图</option>
          </select>
          <button class="btn" id="btnRotate" type="button">转向观察 · 0°</button>
          <button class="btn" id="btnCamera" type="button">跟随 / 全屋</button>
          <button class="btn" id="btnPixel" type="button">人物样式</button>
          <button class="btn" id="btnRoomPerf" type="button">性能采样 · 60 秒</button>
          <button class="btn" id="btnObjects" type="button">物品与家具</button>
          <button class="btn" id="btnRenovate" type="button">装修房间</button>
          <button class="btn" id="btnCreate" type="button">＋ 协商建房</button>
        </div>
      </div>
    </div>
  </div>

  <div class="main" id="roomMain">
    <aside class="portrait-pane" id="portraitPane" hidden>
      <div class="portrait-inner">
        <div class="portrait-hdr">
          <div class="portrait-title" id="portraitTitle">第一人称场景</div>
          <button class="portrait-btn" id="btnPortraitRefresh" type="button" title="按当前房间状态刷新生成第一人称场景">↻</button>
          <button class="portrait-btn" id="btnPortraitFresh" type="button" title="忽略同位置历史图，全新重绘">重绘</button>
          <button class="portrait-btn" id="btnPortraitZoom" type="button" title="查看大图">⤢</button>
          <button class="portrait-btn" id="btnPortraitClose" type="button" title="收起立绘并恢复导航栏">×</button>
        </div>
        <div class="portrait-body">
          <img class="portrait-img" id="portraitImg" alt="第一人称场景立绘" hidden />
          <div class="portrait-empty" id="portraitEmpty">
            <div style="color:var(--text-dim);">当前状态暂无已生成场景</div>
            <button class="btn btn-accent" id="btnPortraitGenNow" type="button">生成当前场景</button>
          </div>
        </div>
        <div class="portrait-caption" id="portraitCaption" hidden></div>
      </div>
      <div class="portrait-resizer" id="portraitResizer" title="拖动调整立绘宽度"></div>
    </aside>
    <div class="panel room-panel">
      <div class="scene-heading">
        <svg class="scene-mark" id="sceneMark" aria-hidden="true" viewBox="0 0 58 34">
          <circle class="sun" cx="29" cy="10" r="5" fill="var(--gold)"/>
          <path class="moon" fill="var(--gold)" d="M34 5a7 7 0 1 0 7 10A8 8 0 0 1 34 5M16 7l1 2 2 1-2 1-1 2-1-2-2-1 2-1Z"/>
          <path fill="currentColor" opacity=".18" d="M0 23L12 16 23 22 36 14 58 26V34H0Z"/>
          <path fill="currentColor" opacity=".38" d="M0 19L9 22 18 18 35 26 49 19 58 23V34H0Z"/>
          <path fill="currentColor" opacity=".8" d="M0 27Q15 23 29 28T58 24V34H0Z"/>
        </svg>
        <div class="ambience" id="ambience"></div>
        <button class="btn" id="perfStatus" type="button" hidden style="white-space:nowrap;font-variant-numeric:tabular-nums"></button>
      </div>
      <div class="scene-viewport">
        <div class="scene-stage" id="sceneStage"></div>
        <button id="btnExpandView" type="button" title="放大视图" aria-label="放大视图" aria-controls="sceneStage" aria-pressed="false">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path class="expand" d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>
            <path class="shrink" d="M4 9h5V4m6 0v5h5m0 6h-5v5m-6 0v-5H4"/>
          </svg>
        </button>
      </div>
      <div class="hover-tip" id="hoverTip">悬停查看家具与人物；点击家具互动或移动，点击人物交流或换装。</div>
      <div class="snap-panel" id="snapPanel">
        <span style="color:var(--accent);font-weight:600;">生成场景</span>
        <label>画幅
          <select id="snapAspect"></select>
        </label>
        <label id="snapPoseRow" hidden>姿态 <select id="snapPose"></select></label>
        <label>视角
          <select id="snapView">
            <option value="auto">自然</option>
            <option value="up">抬头</option>
            <option value="left">向左</option>
            <option value="right">向右</option>
            <option value="down">低头</option>
          </select>
        </label>
        <label><span id="snapSizeLabel">分辨率</span>
          <select id="snapSize">
            <option value="1K">1K</option>
            <option value="2K">2K</option>
          </select>
        </label>
        <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.5px;color:var(--text-dim);">
          <input id="snapIgnoreHist" type="checkbox" /> 忽略历史图
        </label>
        <input id="snapNote" type="text" placeholder="可选补充细节（留空 OIT 会自动补全）…" style="flex:1;min-width:130px;" />
        <button class="btn" id="btnLocalPov" type="button">预览构图</button>
        <button class="btn btn-accent" id="btnSnapShoot" type="button">立即生成</button>
        <button class="btn" id="btnSnapCancel" type="button">取消</button>
      </div>
    </div>

    <div class="occ-bar room-occupants">
      <span>当前在场</span>
      <div id="occChips" style="display:flex;gap:6px;flex-wrap:wrap;flex:1;"></div>
      <button class="btn" id="btnGenStandee" type="button" title="为指定角色生成当前状态的场景立牌并自动校准偏移">生成立牌</button>
      <button class="btn" id="btnSnapshotResult" type="button" hidden>查看上次生成</button>
      <button class="btn" id="btnSnapshot" type="button" title="按当前房间状态与第一人称视角生成场景立绘（留空细节由 OIT 自动补全）">生成场景</button>
    </div>

    <div class="panel">
      <div class="log-head">
        <div class="log-title">记录</div>
        <div style="display:flex;align-items:center;gap:8px;">
          <div class="busy-lbl" id="busyLbl"></div>
          <div class="hdr-menu-wrap">
            <button class="btn" id="btnLogMore" type="button" title="更多操作">⋯</button>
            <div class="hdr-popover" id="logMoreMenu">
              <button class="btn" id="btnClearLogs" type="button" title="清空记录">清空记录</button>
            </div>
          </div>
        </div>
      </div>
      <div class="log-box" id="logBox"></div>
      <div class="hand-bar">
        <div class="hand-pill" id="leftHand"></div>
        <div class="hand-pill" id="rightHand"></div>
        <span class="dim-tip">(自由/握住时可脱离作出其他动作；点握住可松开)</span>
      </div>
      <div class="pending-list" id="pendingList"></div>
      <div class="composer-box">
        <div class="vol-bar">
          <span class="dim-tip">音量：</span>
          <label><input type="radio" name="vol" value="normal" checked disabled /> 正常音量</label>
          <label><input type="radio" name="vol" value="whisper" disabled /> 轻语</label>
          <label><input type="radio" name="vol" value="shout" disabled /> 大声呼喊</label>
          <div class="vol-hint" id="volHint"></div>
        </div>
        <div class="inp-row">
          <textarea class="entry" id="entry" placeholder="输入发言内容（Enter 发送，Shift+Enter 换行）…"></textarea>
          <button class="btn btn-accent" id="btnSend">发送</button>
        </div>
      </div>
    </div>
  </div>
</div>
</div>

<div class="menu" id="ctxMenu"></div>
<div class="modal-mask" id="modalMask">
  <div class="modal" id="modalBox">
    <div class="modal-hdr">
      <span id="modalTitle"></span>
      <button class="btn" id="modalClose" style="padding:2px 8px;">✕</button>
    </div>
    <div class="modal-body" id="modalBody"></div>
    <div class="modal-ftr" id="modalFtr"></div>
  </div>
</div>
<div class="toast-wrap" id="toastWrap"></div>

<script src="/assets/room_scene.js?token=__TOKEN_RAW__"></script>
<script>
const TOKEN = __TOKEN__;
const DEFAULT_HOVER = "悬停查看家具与人物；点击家具互动或移动，点击人物交流或换装。";
let viewMode = (function () {
  try {
    const saved = localStorage.getItem("oitRoomViewMode");
    if (saved === "plan" || saved === "pov") return saved;
  } catch (_) {}
  return "iso";
})();
function syncViewModeBtn() {
  document.getElementById("btnViewMode").value = viewMode;
  document.getElementById("btnRoomPerf").hidden = viewMode === "plan";
  for (const id of ["btnRotate", "btnCamera", "btnPixel", "btnGenStandee"]) {
    document.getElementById(id).hidden = viewMode === "pov";
  }
}
function rememberViewMode(mode) {
  if(mode!==viewMode)roomMeter.cancel();
  viewMode = mode;
  try { localStorage.setItem("oitRoomViewMode", mode); } catch (_) {}
  syncViewModeBtn();
}

let STATE = null;
// 只改变本地显示，不删除已有立牌，也不触发生成请求。
let pixelTrial=true, cameraQuarter=0;
// 仅本次躺卧的显示选择；不写存档，不执行更衣或收纳。
let bedCover=null;
function inBed(p){return p?.map_kind==='bed'&&p.posture==='lie'}
function covered(p,me){return inBed(p)&&(me?(bedCover?.value??currentRoomLight()==='night'):p.appearance?.expression==='sleep')}
try {pixelTrial=localStorage.getItem('oitRoomActorStyle')!=='standee';}catch{}
let recoveringScene=false;
let lastMapSig = "";
let lastOccSig = "";
let lastPendingSig = "";
let lastLogRoom = "";
let lastLogCount = -1;
let lastLogTail = "";
let currentHotspots = [];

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

function updateVolumeAvailability() {
  const hasDraftSpeech = document.getElementById("entry").value.trim().length > 0;
  document.querySelectorAll('input[name="vol"]').forEach(rad => {
    rad.disabled = !hasDraftSpeech;
  });
}

let stateFetch=0,acceptedWalk=-1;
async function fetchState() {
  const id=++stateFetch;
  try {
    const r = await fetch(apiUrl("/api/state"));
    const j = await r.json();
    if (id===stateFetch && j.ok && j.state) applyState(j.state);
  } catch (e) {}
}

async function doAction(payload) {
  try {
    if(!["walk_floor","plan_floor","cancel_contact","seat_contact","outfit_art"].includes(payload.type))await roomControls.settle();
    if (["object_action", "clothing_action", "wardrobe_outfit_apply", "wardrobe_toggle"].includes(payload.type)) {
      payload.request_id ??= crypto.randomUUID();
      payload.expected_revision ??= STATE?.wardrobe?.revision;
    }
    const r = await fetch(apiUrl("/api/action"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const j = await r.json();
    if(payload.type==="walk_floor"){
      roomMeter.walk(j);
      if(j.ok&&j.seq===payload.seq)acceptedWalk=Math.max(acceptedWalk,j.seq);
    }
    if (j.toast) showToast(j.toast, !!j.warn);
    if (!j.ok && j.error) showToast(j.error, true);
    if (j.state) {stateFetch++;applyState(j.state);}
    return j;
  } catch (e) {
    showToast("请求失败", true);
    return { ok: false };
  }
}

function applyTheme(colors) {
  if (!colors) return;
  const r = document.documentElement.style;
  if (colors.bg) r.setProperty("--bg", colors.bg);
  if (colors.bg_card) r.setProperty("--bg-card", colors.bg_card);
  if (colors.border) r.setProperty("--border", colors.border);
  if (colors.text) r.setProperty("--text", colors.text);
  if (colors.text_dim) r.setProperty("--text-dim", colors.text_dim);
  if (colors.accent) r.setProperty("--accent", colors.accent);
  if (colors.accent_hover) r.setProperty("--accent-hover", colors.accent_hover);
  if (colors.accent_fill) r.setProperty("--accent-fill", colors.accent_fill);
  if (colors.on_accent_fill) r.setProperty("--on-accent-fill", colors.on_accent_fill);
  document.documentElement.dataset.themeName = colors.name || "";
  document.documentElement.dataset.pixel = colors.pixel ? "1" : "0";
}

// 只改变地图衬色。明确写出的场景时间优先于本机时钟。
let lightTimer;
function currentRoomLight() {
  return STATE?.room?.phase || "day";
}
async function refreshRoomTime() {
  clearTimeout(lightTimer);
  if (document.hidden) return;
  await fetchState();
  updateRoomLight();
}
function updateRoomLight() {
  clearTimeout(lightTimer);
  if (!STATE?.room || document.hidden) return;
  const now = new Date();
  const light = currentRoomLight();
  const stage = document.getElementById("sceneStage");
  if (stage && stage.dataset.light !== light) stage.dataset.light = light;
  const mark = document.getElementById("sceneMark");
  if (mark && mark.dataset.light !== light) mark.dataset.light = light;
  if (stage && window.RoomScene) renderScene(STATE);
  const next = new Date(now);
  next.setHours(now.getHours() + 1, 0, 0, 0);
  lightTimer = setTimeout(refreshRoomTime, next - now + 250);
}
document.addEventListener("visibilitychange", refreshRoomTime);

let sceneFade;
function applyState(st) {
  if (!st || !st.room) return;
  if(st.wardrobe?.revision<STATE?.wardrobe?.revision||st.walk_seq<acceptedWalk)return;
  const changed = STATE?.room && STATE.room.id !== st.room.id;
  if(changed){closeMenu();roomMeter.cancel();}
  const relight = changed || STATE?.room?.phase !== st.room.phase || STATE?.room?.ambience !== st.room.ambience ||
    STATE?.colors?.name !== st.colors?.name || !STATE;
  const giftChanged = STATE?.gift_id !== st.gift_id || STATE?.furniture_art?.busy !== st.furniture_art?.busy;
  const newPreview = st.renovation && STATE?.renovation?.id !== st.renovation.id;
  STATE = st;
  RoomAtlas.enter(st.room.id);
  OutfitArt.enter(st);
  document.getElementById("btnRenovate").textContent = st.renovation ? "查看装修预览" : "装修房间";
  if (newPreview && !document.getElementById("modalMask").classList.contains("open")) showRenovationPreview(st.renovation);
  if (giftChanged && document.getElementById("modalMask").classList.contains("open") &&
      document.getElementById("modalTitle").textContent.startsWith("物品与家具 · ")) openObjects();
  applyTheme(st.colors);
  if (relight) updateRoomLight();

  const roomIco = (d, s = 17) => `<svg class="oit-ico" viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
  const rTitle = document.getElementById("roomTitle");
  rTitle.innerHTML = roomIco("M4 10.5L12 4L20 10.5V19A1 1 0 0 1 19 20H5A1 1 0 0 1 4 19Z M9.5 20V14H14.5V20", 17) + "<span></span>";
  rTitle.lastChild.textContent = st.room.name;
  const themeEl = document.getElementById("roomTheme");
  themeEl.textContent = "[" + st.room.theme + (st.lock_tag || "") + "]";
  themeEl.hidden = !st.room.locked_inside && !st.lock_tag;
  themeEl.className = "room-theme" + (st.room.locked_inside ? " locked" : "");
  document.getElementById("ambience").textContent = st.room.ambience || "安静的室内空间。";


  // 房间下拉：只列当前房间与有门相连的房间（只有互相连接的房间能走过去）
  document.getElementById("roomTitle").title = themeEl.textContent;
  const sel = document.getElementById("roomSelect");
  const doorRooms = (st.rooms || []).filter(r => r.linked);
  const optsSig = doorRooms.map(r => r.id + "|" + r.label).join("\n");
  if (sel.dataset.sig !== optsSig) {
    sel.dataset.sig = optsSig;
    sel.innerHTML = "";
    for (const r of doorRooms) {
      const opt = document.createElement("option");
      opt.value = r.id;
      opt.textContent = r.label;
      sel.appendChild(opt);
    }
  }
  sel.value = st.room.id;
  sel.hidden = doorRooms.length < 2;

  syncViewModeBtn();
  renderScene(st);
  if (changed) {
    sceneFade?.cancel();
    const box = document.getElementById("sceneStage");
    document.getElementById("ambience").scrollTop = 0;
    if (box && !document.hidden && document.documentElement.hasAttribute("data-oit-motion")) {
      sceneFade = box.animate([{opacity:.65}, {opacity:1}], {duration:200, easing:"ease-out"});
    }
  }
  renderOccupants(st.occupants);
  renderPortraitPane(st.portrait, st.snapshot);
  renderHands(st.hands, st.pending_actions);
  if (typeof syncSnapshotUI === "function") syncSnapshotUI();
  renderLogs(st.room.id, st.logs);
  const logTitleEl = document.querySelector(".log-title");
  const rawLogTitle = st.log_title || "记录";
  const cleanLogTitle = rawLogTitle.replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, "").trim() || "记录";
  logTitleEl.innerHTML = roomIco("M6 4H18Q20 4 20 6V19Q20 21 18 21H6Q4 21 4 19V6Q4 4 6 4 M8 2V6 M16 2V6 M8 11H16 M8 15H13", 14) + "<span></span>";
  logTitleEl.lastChild.textContent = cleanLogTitle;

  document.getElementById("busyLbl").textContent = st.busy_text || "";
  const clearLogs = document.getElementById("btnClearLogs");
  clearLogs.title = st.clear_logs_label || "清空记录";
  clearLogs.setAttribute("aria-label", clearLogs.title);
  clearLogs.onclick = () => {
    closeRoomMenus();
    confirmModal(
      st.clear_logs_label || "清空记录",
      st.clear_logs_confirm || "清空所有小屋聊天记录？房间与当前状态会保留。",
      () => doAction({ type: "clear_room_logs" }),
    );
  };
  document.getElementById("volHint").textContent = st.vol_hint || "";
  const volRadios = document.querySelectorAll('input[name="vol"]');
  volRadios.forEach(rad => { rad.checked = (rad.value === st.volume); });
  updateVolumeAvailability();
}

let lastPortraitUrl = "";
function applyPortraitWidth(px) {
  const maxW = Math.min(680, Math.round(window.innerWidth * 0.46));
  const clamped = Math.max(180, Math.min(maxW, Math.round(Number(px) || 260)));
  const main = document.getElementById("roomMain");
  if (main) main.style.setProperty("--portrait-w", clamped + "px");
  return clamped;
}
function renderPortraitPane(info, snap) {
  const shell = document.getElementById("appShell");
  const pane = document.getElementById("portraitPane");
  const toggleBtn = document.getElementById("btnPortraitToggle");
  if (!shell || !pane) return;
  const vis = !!(info && info.visible);
  shell.classList.toggle("has-portrait", vis);
  pane.hidden = !vis;
  if (toggleBtn) {
    toggleBtn.textContent = vis ? "隐藏立绘" : "显示立绘";
    toggleBtn.classList.toggle("btn-accent", vis);
  }
  if (!vis) return;
  let storedW = 0;
  try { storedW = Number(localStorage.getItem("oitRoomPortraitW") || 0); } catch (e) {}
  if (!document.body.classList.contains("is-resizing-portrait")) {
    applyPortraitWidth(storedW >= 180 ? storedW : ((info && info.width) || 260));
  }
  const img = document.getElementById("portraitImg");
  const empty = document.getElementById("portraitEmpty");
  const cap = document.getElementById("portraitCaption");
  const title = document.getElementById("portraitTitle");
  const refBtn = document.getElementById("btnPortraitRefresh");
  const freshBtn = document.getElementById("btnPortraitFresh");
  const zoomBtn = document.getElementById("btnPortraitZoom");
  const busy = !!(snap && snap.busy);
  if (refBtn) { refBtn.disabled = busy; refBtn.textContent = busy ? "…" : "↻"; }
  if (freshBtn) freshBtn.disabled = busy;
  if (title) {
    const lk = (info && info.light_key) || "";
    const tag = lk === "night_lamp" ? " · 台灯" : (lk === "night_ceiling" ? " · 大灯" : (lk === "night_off" ? " · 关灯" : ""));
    title.textContent = "第一人称场景" + tag;
  }
  const file = (info && info.file) || "";
  const pkind = (info && info.path_kind) || "";
  const url = (file && pkind)
    ? apiUrl((pkind === "ref" ? "/api/ref/" : "/api/visual/scene/") + encodeURIComponent(file))
    : "";
  lastPortraitUrl = url;
  if (url) {
    if (img.dataset.srcUrl !== url) { img.dataset.srcUrl = url; img.src = url; }
    img.hidden = false;
    if (empty) empty.hidden = true;
    if (cap) {
      const prefix = info.source === "fallback" ? "默认兜底 · " : (info.has_history ? "同位置可复用 · " : "");
      cap.textContent = prefix + (info.label || "");
      cap.hidden = false;
    }
    if (zoomBtn) zoomBtn.disabled = false;
  } else {
    img.hidden = true;
    if (empty) empty.hidden = false;
    if (cap) cap.hidden = true;
    if (zoomBtn) zoomBtn.disabled = true;
  }
}

function openLampMenu(ev, desk) {
  const light = currentRoomLight();
  const cur = (STATE && STATE.lamp_mode) || "off";
  const dayNote = light !== "night" ? "（仅夜晚生效，当前自动关灯）" : "";
  const row = (mode, label) => ({
    label: (cur === mode ? "● " : "○ ") + label + (mode !== "off" && light !== "night" ? " · 夜晚预设" : ""),
    onClick: () => doAction({ type: "set_lamp_mode", mode }),
  });
  openMenu(ev.clientX, ev.clientY, [
    { label: "照明模式" + dayNote, disabled: true },
    row("off", "关灯"),
    row("lamp", "开台灯（局部暖光）"),
    row("ceiling", "开大灯（全屋柔和照明）"),
    ...(desk ? [{label:"移动到「" + desk.label + "」", onClick:()=>roomControls.approach(desk.label,()=>doAction({type:"move_position",label:desk.label}),null,desk.id)},
      {label:"调节桌灯亮度", onClick:()=>visitFurniture(STATE.objects.furniture.find(f=>f.id===desk.id),openObjects)}] : []),
  ]);
}

// 只采集本页帧间隔与首个绘制回调，不记录键值、位置或聊天内容。
const roomMeter=(()=>{
  const button=document.getElementById("btnRoomPerf"),stage=document.getElementById("sceneStage");
  let run=null,report="";
  const status=document.getElementById("perfStatus");
  function display(text){
    status.hidden=!text;
    status.textContent=text;
  }
  const percentile=a=>a.length?a.slice().sort((x,y)=>x-y)[Math.ceil(.95*a.length)-1].toFixed(2)+" ms":"无样本";
  const sum=a=>a.reduce((x,y)=>x+y,0);
  function input(e){
    if(!run||e.repeat)return;
    if(run.pov){
      if(e.type==='pointermove' ? !(e.buttons&1) : e.type!=='keydown'||!(/^(?:Key[WASD]|Arrow(?:Up|Down|Left|Right))$/).test(e.code))return;
    }else if(e.type==='pointermove')return;
    run.pending??=performance.now();
  }
  function cancel(){
    if(run?.pov)clearTimeout(run.id);
    else if(run)cancelAnimationFrame(run.id);
    run=null;report="";button.textContent="性能采样 · 60 秒";display("");
  }
  // 三维只记录已提交到 WebGL 的移动与环顾帧。静止后重新活动的第一帧不跨段计时。
  function frame(t,dt,w,h){
    const s=run;
    if(!s?.pov)return;
    if(s.frames++ && dt>0)s.times.push(dt);
    if(s.pending!==null){
      if(t>=s.pending&&(dt>0||t-s.pending<200))s.inputs.push(t-s.pending);
      s.pending=null;
    }
    s.size=w+" × "+h;
    s.last=t;
  }
  function tick(t){
    const s=run;
    if(!s)return;
    if(document.hidden||STATE?.room?.id!==s.room||viewMode!==s.mode){finish("已提前结束");return;}
    if(cameraQuarter!==s.q||pixelTrial!==s.trial||STATE.occupants.length!==s.people||
       devicePixelRatio!==s.dpr||stage.clientWidth!==s.w||stage.clientHeight!==s.h)s.changed=true;
    if(!s.pov){
      if(s.pending!==null){s.inputs.push(performance.now()-s.pending);s.pending=null;}
      if(s.begin===null)s.begin=t;
      else s.times.push(t-s.prev);
    }
    s.prev=t;
    const remaining=60000-t+s.begin,seconds=Math.ceil(remaining/1000);
    if(remaining<=0){finish("已完成");return;}
    if(seconds!==s.seconds){
      s.seconds=seconds;
      const recent=s.times.slice(-60);
      const fps=recent.length&&(!s.pov||t-s.last<200)?Math.round(1000*recent.length/sum(recent)):0;
      display("采样 "+seconds+"s"+(fps?" · "+fps+" FPS":""));
    }
    // 三维倒计时不申请绘制帧，避免静止画布因采样本身持续运行。
    s.id=s.pov?setTimeout(()=>tick(performance.now()),Math.min(1000,remaining)):requestAnimationFrame(tick);
  }
  function finish(reason){
    const s=run;
    if(!s)return;
    cancel();
    const elapsed=sum(s.times);
    if(elapsed<=0){showToast(s.pov?"未采集到连续走动或环顾":"采样时间过短");return;}
    const c=s.pov?null:RoomPixel.stats();
    const ratio=s.pov?100*s.times.filter(dt=>dt<=33.3).length/s.times.length:0;
    const size=s.w+" × "+s.h+" · DPR "+s.dpr;
    report=[
      reason+(s.changed?" · 视图或人数有变化，以下为起始配置":""),
      s.pov?size+" · 末帧渲染 "+s.size:size+" · "+s.people+" 人 · "+s.pixels+" 个像素人物",
      (s.pov?"活动 ":"")+(elapsed/1000).toFixed(1)+" 秒 · "+(1000*s.times.length/elapsed).toFixed(1)+" FPS",
      "帧间隔 P95  "+percentile(s.times),
      (s.pov?"输入至绘制":"输入至帧回调")+" P95  "+percentile(s.inputs)+"（"+s.inputs.length+" 次）",
      s.pov?"帧间隔 ≤ 33.3 ms  "+ratio.toFixed(2)+"%（"+s.times.length+" 个间隔）":
        "帧缓存命中 "+(c.hits-s.cache.hits)+" · 未命中 "+(c.misses-s.cache.misses)+" · 当前 "+c.size,
      "移动请求 "+s.requests+" · 位置保存 "+s.saves
    ].join("\n");
    button.textContent="查看采样结果";display("查看采样结果");showToast("性能采样"+reason);
  }
  function start(){
    const pov=viewMode==="pov";
    if(!STATE||!window.RoomScene||viewMode==="plan")return;
    if(pov&&!liveView.renderer()){showToast("三维视图尚未就绪");return;}
    closeRoomMenus();stage.focus({preventScroll:true});report="";
    display("采样 60s");
    run={room:STATE.room.id,mode:viewMode,pov,q:cameraQuarter,trial:pixelTrial,dpr:devicePixelRatio,w:stage.clientWidth,h:stage.clientHeight,
      people:STATE.occupants.length,pixels:pov?0:stage.querySelectorAll(".rs-pixel,.rs-supported").length,
      inputs:[],times:[],cache:pov?null:RoomPixel.stats(),requests:0,saves:0,pending:null,frames:0,begin:pov?performance.now():null};
    button.textContent="停止采样";
    if(pov)tick(run.begin);else run.id=requestAnimationFrame(tick);
    showToast(pov?"开始采样，请走动或环顾 60 秒":"开始采样，请在剖面内走动 60 秒");
  }
  for(const type of ["keydown","pointerdown","pointermove","wheel"])stage.addEventListener(type,input,{passive:true});
  const pause=()=>finish("已暂停并结算");
  document.addEventListener("visibilitychange",()=>{if(document.hidden)pause()});
  status.onclick=button.onclick=()=>{
    if(run){finish("已提前结束");if(!report)return;}
    if(!report){start();return;}
    const body=document.createElement("div");body.style.whiteSpace="pre-line";body.textContent=report;
    openModal(viewMode==="pov"?"三维视图性能":"剖面性能",body,[{label:"关闭",onClick:()=>{cancel();closeModal();}},
      {label:"重新采样",onClick:()=>{closeModal();start()}}]);
  };
  return {cancel,pause,frame,walk(result){if(run){run.requests++;if(result.saved)run.saves++;}}};
})();

function renderScene(st) {
  try{
    drawRoomScene(st);
  }catch(error){
    if(viewMode!=="iso"||recoveringScene)throw error;
    recoveringScene=true;
    try{
      roomMeter.cancel();
      pixelTrial=false;cameraQuarter=0;
      const stage=document.getElementById("sceneStage");
      stage.dataset.rsSig="";
      stage.replaceChildren();
      viewMode="plan";
      syncViewModeBtn();
      drawRoomScene(st);
      showToast("剖面渲染失败，已切回平面蓝图",true);
      console.warn("剖面渲染失败",error);
    }finally{recoveringScene=false;}
  }
}
function drawRoomScene(st) {
  currentHotspots = (st && st.hotspots) || [];
  const stage = document.getElementById("sceneStage");
  if (!stage || !window.RoomScene) return;
  stage.style.touchAction=viewMode==="plan"?"auto":"none";
  if (viewMode === "pov") {
    roomControls.sync(st);
    liveView.show(st);
    return;
  }
  liveView.close();
  const quarter=viewMode==="iso"?cameraQuarter:0;
  document.getElementById("btnRotate").disabled=viewMode!=="iso";
  document.getElementById("btnRotate").textContent="转向观察 · "+quarter*90+"°";
  const sleeper=st.world?.actors?.user;
  const bedKey=JSON.stringify([st.room.id,sleeper?.location?.furniture_id,sleeper?.location?.slot_id]);
  if(!inBed(sleeper)||bedCover?.key!==bedKey)bedCover=inBed(sleeper)?{key:bedKey}:null;
  const enriched = Object.assign({}, st, {
    furnitureFrames: Object.fromEntries(Object.entries(st.furniture_art?.ready||{}).map(([id,name])=>
      [id,apiUrl('/api/visual/furniture/'+encodeURIComponent(name))])),
    lamp_mode: st.lamp_mode || "off",
    show_pin_avatar: st.show_pin_avatar !== false,
    occupants: (st.occupants || []).map(o => Object.assign({}, o, {
      pixelModel:st.world?.actors?.[o.id]?.appearance?.model,
      pixelDir: pixelTrial && viewMode==="iso" && st.world?.actors?.[o.id]?.appearance?.model &&
        st.world?.actors?.[o.id]?.facing ? RoomPixel.direction(st.world.actors[o.id].facing) : null,
      pixelPose:pixelTrial && viewMode==="iso" ? (()=>{
        const p=st.world?.actors?.[o.id];
        return covered(p,o.id==='user')?{...p,appearance:{...p.appearance,covered:true}}:p;
      })() : null,
      avatar_url: o.avatar_file ? apiUrl("/api/avatar/" + encodeURIComponent(o.avatar_file) + "?v=" + encodeURIComponent(o.avatar_revision || "")) : "",
      standee_url: o.standee_file ? apiUrl("/api/visual/standee/" + encodeURIComponent(o.standee_file)) : "",
    })),
  });
  window.RoomScene.render(stage, enriched, {
    mode: viewMode, quarter,
    light: currentRoomLight(),
    onHover: (txt) => {
      document.getElementById("hoverTip").textContent = txt || DEFAULT_HOVER;
    },
    onClickLamp: (ev, desk) => openLampMenu(ev, desk),
    onClickFacility: (hs, ev) => roomControls.facility(hs, ev),
    onClickActor: (actor) => {
      if (actor.is_me || actor.id === "user") openSelfClothingModal();
      else openActorModal(actor.id, actor.name);
    },
    onClickDropped: openDropMenu,
  });
  roomControls.sync(st);
}

function renderOccupants(occupants) {
  const sig = JSON.stringify(occupants);
  if (sig === lastOccSig) return;
  lastOccSig = sig;
  const wrap = document.getElementById("occChips");
  wrap.innerHTML = "";
  for (const occ of occupants) {
    const el = document.createElement("div");
    el.className = "chip " + (occ.is_me ? "me" : "npc");
    const nm = document.createElement("span");
    nm.className = "chip-name";
    nm.textContent = occ.is_me ? `${occ.name} · 我` : occ.name;
    el.appendChild(nm);
    const extras = [occ.position && occ.position !== "房间中央" ? occ.position : "", occ.activity || ""].filter(Boolean);
    if (extras.length) {
      const meta = document.createElement("span");
      meta.className = "chip-meta";
      meta.textContent = extras.join(" · ");
      el.appendChild(meta);
    }
    if (occ.visible_outfit) el.title = "可见穿着：" + occ.visible_outfit;
    if (occ.is_me) el.addEventListener("click", openSelfClothingModal);
    else el.addEventListener("click", () => openActorModal(occ.id, occ.name));
    wrap.appendChild(el);
  }
}

function channelLabel(ch) {
  if (ch === "left") return "左手";
  if (ch === "right") return "右手";
  if (ch === "gaze") return "目光";
  return "手部";
}

function handSuffix(state) {
  if (state === "holding") return " (握住)";
  if (state === "held") return " (被牵着)";
  if (state === "bound") return " (被束缚)";
  if (state === "used") return " (刚用过)";
  return "";
}

function renderHands(hands, pending) {
  const setPill = (id, h) => {
    const el = document.getElementById(id);
    el.textContent = "[" + h.label + "]";
    const cls = h.state === "bound" ? " bound"
      : (h.state === "held" ? " held"
        : (h.state === "holding" || h.state === "used" ? " holding" : ""));
    el.className = "hand-pill" + cls;
    el.title = h.state === "holding" ? "点击松开握持"
      : (h.state === "held" ? "点击把手抽回来" : "");
  };
  setPill("leftHand", hands.left);
  setPill("rightHand", hands.right);

  const sig = JSON.stringify(pending);
  if (sig === lastPendingSig) return;
  lastPendingSig = sig;
  const list = document.getElementById("pendingList");
  list.innerHTML = "";
  pending.forEach((act, idx) => {
    const row = document.createElement("div");
    row.className = "pending-item";
    const handTxt = channelLabel(act.hand);
    const secTxt = act.secret ? "·隐秘" : "";
    const next = pending[idx + 1];
    const showText = !next || (next.text || "") !== (act.text || "");
    const txt = document.createElement("span");
    txt.textContent = showText && act.text
      ? `[${handTxt}${secTxt} → ${act.target_name}·${act.part}] ${act.text}`
      : `[${handTxt}${secTxt} → ${act.target_name}·${act.part}]`;
    const del = document.createElement("span");
    del.className = "pending-del";
    del.textContent = "✕";
    del.addEventListener("click", () => doAction({ type: "remove_pending", index: idx }));
    row.append(txt, del);
    list.appendChild(row);
  });
}

function appendRichSpeech(container, text) {
  const raw = String(text || "");
  if (!raw.includes("□")) {
    container.textContent = raw;
    return;
  }
  const parts = raw.split(/(□+)/);
  for (const part of parts) {
    if (!part) continue;
    if (part[0] === "□") {
      const blk = document.createElement("span");
      blk.className = "log-muffled-blk";
      blk.textContent = part;
      blk.title = "门已反锁，声音模糊";
      container.appendChild(blk);
    } else {
      container.appendChild(document.createTextNode(part));
    }
  }
}

function buildLogNode(e) {
  const kind = e.kind;
  if (kind === "snapshot") {
    const d = document.createElement("div");
    d.className = "log-snap";
    const cap = document.createElement("div");
    cap.className = "log-snap-cap";
    cap.textContent = e.text || "第一人称记录";
    d.appendChild(cap);
    if (e.image) {
      const img = document.createElement("img");
      img.className = "log-snap-img";
      img.src = apiUrl("/api/snapshot/" + encodeURIComponent(e.image));
      img.alt = e.text || "snapshot";
      img.addEventListener("click", () => window.open(img.src, "_blank"));
      d.appendChild(img);
    }
    return d;
  }
  if (kind === "sys" || kind === "move") {
    const d = document.createElement("div");
    d.className = "log-sys";
    if (e.room_name && (!STATE?.room?.name || e.room_name !== STATE.room.name)) {
      const rt = document.createElement("span");
      rt.className = "log-room-tag";
      rt.textContent = e.room_name;
      d.appendChild(rt);
    }
    const tx = document.createElement("span");
    tx.textContent = e.text;
    d.appendChild(tx);
    return d;
  }
  if (kind === "private_hint") {
    const d = document.createElement("div");
    d.className = "log-private";
    d.textContent = (e.room_name && (!STATE?.room?.name || e.room_name !== STATE.room.name) ? `${e.room_name} · ` : "") + e.text;
    return d;
  }
  const wrap = document.createElement("div");
  wrap.className = "log-msg" + (e.sender === "user" ? " is-me" : "");
  const hdr = document.createElement("div");
  hdr.className = "log-who-row";
  if (e.room_name && (!STATE?.room?.name || e.room_name !== STATE.room.name)) {
    const rt = document.createElement("span");
    rt.className = "log-room-tag";
    rt.textContent = e.room_name;
    hdr.appendChild(rt);
  }
  const who = document.createElement("span");
  who.className = e.sender === "user" ? "log-who-me" : "log-who-npc";
  who.textContent = e.sender_name;
  hdr.appendChild(who);

  const lockSuffix = e.muffled_by_lock ? " · 门已反锁" : "";
  if (e.from_room) {
    const ft = document.createElement("span");
    ft.className = "log-meta-tag" + (e.muffled_by_lock ? " muffled" : "");
    ft.textContent = e.from_door_outside
      ? `门外「${e.from_room}」对着门`
      : (e.heard_at_door
          ? `偷听「${e.from_room}」门内${lockSuffix}`
          : `隔墙「${e.from_room}」${lockSuffix}`);
    hdr.appendChild(ft);
  }
  if (e.volume === "whisper") {
    const vt = document.createElement("span");
    vt.className = "log-meta-tag";
    vt.textContent = `轻语 · ${e.pos || "原处"}`;
    hdr.appendChild(vt);
  } else if (e.volume === "shout") {
    const vt = document.createElement("span");
    vt.className = "log-meta-tag";
    vt.textContent = "大声呼喊";
    hdr.appendChild(vt);
  }
  wrap.appendChild(hdr);

  const acts = e.actions || [];
  acts.forEach((a, idx) => {
    const act = document.createElement("div");
    act.className = "log-act";
    const h = channelLabel(a.hand);
    const sec = a.secret ? " · 隐秘" : "";
    const badge = document.createElement("span");
    badge.className = "log-act-badge";
    badge.textContent = `${h}${sec} → ${a.target_name} · ${a.part}`;
    act.appendChild(badge);
    const next = acts[idx + 1];
    const showText = !next || (next.text || "") !== (a.text || "");
    if (showText && a.text) {
      const tx = document.createElement("span");
      tx.textContent = a.text;
      act.appendChild(tx);
    }
    wrap.appendChild(act);
  });
  if (e.text) {
    const sp = document.createElement("div");
    sp.className = "log-speech" + (e.volume === "whisper" ? " is-whisper" : (e.volume === "shout" ? " is-shout" : ""));
    appendRichSpeech(sp, e.text);
    wrap.appendChild(sp);
  }
  return wrap;
}

function renderLogs(roomId, entries) {
  const box = document.getElementById("logBox");
  const list = entries || [];
  const tail = list.length ? JSON.stringify(list[list.length - 1]) : "";
  const atBottom = (box.scrollHeight - box.scrollTop - box.clientHeight) <= 60;
  const prevScrollTop = box.scrollTop;
  const sameRoom = (roomId === lastLogRoom && lastLogCount > 0);

  // 同一房间且仅追加了新日志：增量 appendChild，零闪烁
  if (sameRoom && list.length > lastLogCount &&
      JSON.stringify(list[lastLogCount - 1]) === lastLogTail) {
    const frag = document.createDocumentFragment();
    for (let i = lastLogCount; i < list.length; i++) {
      frag.appendChild(buildLogNode(list[i]));
    }
    box.appendChild(frag);
    lastLogCount = list.length;
    lastLogTail = tail;
    if (atBottom) box.scrollTop = box.scrollHeight;
    return;
  }

  if (roomId === lastLogRoom && list.length === lastLogCount && tail === lastLogTail) return;

  lastLogRoom = roomId;
  lastLogCount = list.length;
  lastLogTail = tail;
  box.innerHTML = "";
  if (!list.length) {
    const empty = document.createElement("div");
    empty.className = "log-sys";
    empty.textContent = "你环顾四周，房间里安静而温暖。";
    box.appendChild(empty);
  } else {
    const frag = document.createDocumentFragment();
    for (const e of list) frag.appendChild(buildLogNode(e));
    box.appendChild(frag);
  }
  if (!sameRoom || atBottom) {
    box.scrollTop = box.scrollHeight;
  } else {
    box.scrollTop = Math.min(prevScrollTop, Math.max(0, box.scrollHeight - box.clientHeight));
  }
}

/* 悬浮菜单与通用子菜单机制 */
let openSubmenus = [];
function closeSubmenusFrom(level = 0) {
  while (openSubmenus.length > level) {
    const entry = openSubmenus.pop();
    if (entry.trigger) entry.trigger.classList.remove("active");
    if (entry.el && entry.el.parentNode) entry.el.parentNode.removeChild(entry.el);
  }
}
function closeMenu() {
  closeSubmenusFrom(0);
  const m = document.getElementById("ctxMenu");
  if (m) m.classList.remove("open");
}
function populateMenuContainer(container, items, level) {
  container.innerHTML = "";
  for (const it of items) {
    if (!it || it.separator) {
      const sep = document.createElement("div");
      sep.className = "menu-sep";
      container.appendChild(sep);
      continue;
    }
    const d = document.createElement("div");
    const hasSub = Array.isArray(it.children) && it.children.length > 0;
    d.className = "menu-item" + (hasSub ? " has-sub" : "");
    const lbl = document.createElement("span");
    lbl.className = "menu-item-label";
    lbl.textContent = it.label;
    d.appendChild(lbl);
    if (hasSub) {
      const arrow = document.createElement("span");
      arrow.className = "menu-item-arrow";
      arrow.textContent = "▸";
      d.appendChild(arrow);
      const showSub = () => {
        closeSubmenusFrom(level);
        const sub = document.createElement("div");
        sub.className = "menu submenu open";
        sub.style.zIndex = String(901 + level);
        sub.addEventListener("click", (ev) => ev.stopPropagation());
        populateMenuContainer(sub, it.children, level + 1);
        document.body.appendChild(sub);
        const rect = d.getBoundingClientRect();
        const sw = sub.offsetWidth || 210;
        const sh = sub.offsetHeight || 120;
        let left = rect.right + 1;
        if (left + sw > window.innerWidth - 8) {
          left = Math.max(8, rect.left - sw - 1);
        }
        const top = Math.max(8, Math.min(rect.top - 4, window.innerHeight - sh - 8));
        sub.style.left = left + "px";
        sub.style.top = top + "px";
        d.classList.add("active");
        openSubmenus.push({ el: sub, trigger: d });
      };
      d.addEventListener("mouseenter", showSub);
      d.addEventListener("click", (ev) => {
        ev.stopPropagation();
        showSub();
      });
    } else {
      d.addEventListener("mouseenter", () => closeSubmenusFrom(level));
      d.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeMenu();
        if(viewMode==='pov')document.getElementById('sceneStage').focus({preventScroll:true});
        if (typeof it.onClick === "function") it.onClick();
      });
    }
    container.appendChild(d);
  }
}
function openMenu(x, y, items) {
  closeSubmenusFrom(0);
  const m = document.getElementById("ctxMenu");
  populateMenuContainer(m, items, 0);
  m.classList.add("open");
  const mw = m.offsetWidth || 210;
  const mh = m.offsetHeight || 160;
  const left = Math.min(x, window.innerWidth - mw - 10);
  const top = Math.min(y, window.innerHeight - mh - 10);
  m.style.left = Math.max(8, left) + "px";
  m.style.top = Math.max(8, top) + "px";
}
document.addEventListener("click", closeMenu);
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") closeMenu();
});

/* 弹窗工具 */
function openModal(title, bodyBuilder, footerButtons) {
  document.getElementById("modalTitle").textContent = title;
  const body = document.getElementById("modalBody");
  const ftr = document.getElementById("modalFtr");
  body.innerHTML = "";
  ftr.innerHTML = "";
  if (typeof bodyBuilder === "function") {
    bodyBuilder(body);
  } else if (bodyBuilder instanceof Node) {
    body.appendChild(bodyBuilder);
  }
  for (const b of footerButtons) {
    const btn = document.createElement("button");
    btn.className = "btn" + (b.accent ? " btn-accent" : "");
    btn.textContent = b.label;
    if (b.disabled) btn.disabled = true;
    btn.addEventListener("click", typeof b.onClick === "function" ? b.onClick : closeModal);
    ftr.appendChild(btn);
  }
  document.getElementById("modalMask").classList.add("open");
}
function closeModal() {
  document.getElementById("modalMask").classList.remove("open");
}
document.getElementById("modalClose").addEventListener("click", closeModal);
document.getElementById("modalMask").addEventListener("click", (e) => {
  if (e.target.id === "modalMask") closeModal();
});
function confirmModal(title, message, onConfirm) {
  openModal(title, (body) => {
    const p = document.createElement("div");
    p.style.cssText = "font-size:13px;line-height:1.55;color:var(--text);padding:4px 0;";
    p.textContent = message;
    body.appendChild(p);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "确定", accent: true, onClick: async () => { closeModal(); if (typeof onConfirm === "function") await onConfirm(); } },
  ]);
}
function promptModal(title, labelText, initial, onOk) {
  let inp = null;
  openModal(title, (body) => {
    const l = document.createElement("div"); l.className = "field-label"; l.textContent = labelText;
    inp = document.createElement("input"); inp.className = "input"; inp.value = initial || "";
    body.append(l, inp);
    setTimeout(() => inp.focus(), 30);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "确定", accent: true, onClick: async () => { const v = inp ? inp.value.trim() : ""; closeModal(); if (v && typeof onOk === "function") await onOk(v); } },
  ]);
}
async function captureRoomDiagramPng() {
  try {
    if (!STATE || !window.RoomScene) return "";
    const cleanState = Object.assign({}, STATE, {
      lamp_mode: STATE.lamp_mode || "off",
      show_pin_avatar: false,
      occupants: (STATE.occupants || []).map(o => Object.assign({}, o, {
        avatar_file: "", avatar_url: "", standee_file: "", standee_url: "",
      })),
    });
    const light = currentRoomLight();
    const renderSvgToImg = (mode) => new Promise((resolve) => {
      const box = document.createElement("div");
      box.className = "scene-stage is-preview";
      box.style.cssText = "position:fixed;left:-9999px;top:0;width:640px;height:480px;visibility:hidden;pointer-events:none;";
      document.body.appendChild(box);
      try {
        window.RoomScene.render(box, cleanState, { mode, light });
        const svg = box.querySelector("svg.scene-svg");
        if (!svg) { box.remove(); resolve(null); return; }
        const clone = svg.cloneNode(true);
        clone.setAttributeNS("http://www.w3.org/2000/xmlns/", "xmlns", "http://www.w3.org/2000/svg");
        clone.setAttribute("width", "640");
        clone.setAttribute("height", "480");
        const stEl = document.createElementNS("http://www.w3.org/2000/svg", "style");
        stEl.textContent = '.rs-item-label{opacity:1!important}text{font-family:"Microsoft YaHei UI","Segoe UI",sans-serif}';
        clone.insertBefore(stEl, clone.firstChild);
        const xml = new XMLSerializer().serializeToString(clone);
        const img = new Image();
        const url = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
        img.onload = () => { box.remove(); resolve(img); };
        img.onerror = () => { box.remove(); resolve(null); };
        img.src = url;
      } catch (e) {
        box.remove();
        resolve(null);
      }
    });
    const isoImg = await renderSvgToImg("iso");
    if (!isoImg || !STATE || STATE.room.id !== cleanState.room.id) return "";
    const cw = 960, ch = 720;
    const cv = document.createElement("canvas");
    cv.width = cw; cv.height = ch;
    const ctx = cv.getContext("2d");
    const bg = (STATE.colors && STATE.colors.bg) || "#f4f6fa";
    const card = (STATE.colors && STATE.colors.bg_card) || "#ffffff";
    const fg = (STATE.colors && STATE.colors.text) || "#1f2733";
    const border = (STATE.colors && STATE.colors.border) || "#d5dce6";
    ctx.fillStyle = bg; ctx.fillRect(0, 0, cw, ch);
    ctx.fillStyle = card; ctx.strokeStyle = border; ctx.lineWidth = 2;
    ctx.fillRect(14, 42, cw - 28, ch - 56); ctx.strokeRect(14, 42, cw - 28, ch - 56);
    ctx.fillStyle = fg; ctx.font = 'bold 17px "Microsoft YaHei UI","Segoe UI",sans-serif';
    ctx.fillText(`房间等距剖面图：${STATE.room.name}`, 18, 27);
    // 等比缩放，避免参考图中的家具被横向拉宽。
    const scale = Math.min((cw - 40) / isoImg.width, (ch - 68) / isoImg.height);
    const iw = isoImg.width * scale, ih = isoImg.height * scale;
    ctx.drawImage(isoImg, (cw - iw) / 2, 48 + (ch - 68 - ih) / 2, iw, ih);
    return cv.toDataURL("image/png");
  } catch (e) {
    return "";
  }
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeModal();
    if (typeof setSnapPanel === "function" && snapPanelOpen) setSnapPanel(false);
  }
});

function openCabinetModal(activeLayer = "top") {
  const cab = (STATE && STATE.cabinet) || { enabled: false, layers: { top: [], middle: [], bottom: [] } };
  if (!cab.enabled) {
    showToast("当前房间没有可用的储物柜。", true);
    return;
  }
  const layerMeta = [["top", "上层"], ["middle", "中层"], ["bottom", "下层"]];
  let curLayer = activeLayer;
  const root = document.createElement("div");
  root.style.display = "flex";
  root.style.flexDirection = "column";
  root.style.gap = "10px";

  const render = () => {
    const curCab = (STATE && STATE.cabinet) || cab;
    const layers = curCab.layers || { top: [], middle: [], bottom: [] };
    const items = layers[curLayer] || [];
    root.innerHTML = "";

    const tabRow = document.createElement("div");
    tabRow.style.display = "flex";
    tabRow.style.gap = "6px";
    for (const [k, lbl] of layerMeta) {
      const b = document.createElement("button");
      b.className = "btn" + (curLayer === k ? " btn-accent" : "");
      b.textContent = `${lbl}（${(layers[k] || []).length}）`;
      b.onclick = () => { curLayer = k; render(); };
      tabRow.appendChild(b);
    }
    root.appendChild(tabRow);

    const listBox = document.createElement("div");
    listBox.style.display = "flex";
    listBox.style.flexDirection = "column";
    listBox.style.gap = "8px";
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "dim-tip";
      empty.textContent = "这一层暂时空着。";
      listBox.appendChild(empty);
    } else {
      for (const it of items) {
        const kind = it.kind || "item";
        const card = document.createElement("div");
        card.className = "paper-card" + (kind === "letter" ? " paper-letter" : (kind === "item" ? " paper-item" : ""));
        const hdr = document.createElement("div");
        hdr.className = "paper-hdr";
        const titleEl = document.createElement("div");
        titleEl.className = "paper-title";
        titleEl.textContent = it.title;
        const metaEl = document.createElement("div");
        metaEl.className = "paper-meta";
        metaEl.textContent = it.created_at || (kind === "letter" ? "信件" : (kind === "note" ? "便签" : "物件"));
        hdr.append(titleEl, metaEl);
        card.appendChild(hdr);
        if (it.content) {
          const bodyEl = document.createElement("div");
          bodyEl.className = "paper-body";
          bodyEl.textContent = it.content;
          card.appendChild(bodyEl);
        }
        if (it.sender) {
          const signEl = document.createElement("div");
          signEl.className = "paper-sign";
          signEl.textContent = `—— ${it.sender}`;
          card.appendChild(signEl);
        }
        const ops = document.createElement("div");
        ops.className = "paper-ops";
        for (const [k, lbl] of layerMeta) {
          if (k === curLayer) continue;
          const mb = document.createElement("button");
          mb.className = "btn";
          mb.textContent = `移到${lbl}`;
          mb.onclick = async () => {
            const r = await doAction({ type: "cabinet_move", item_id: it.id, from_layer: curLayer, to_layer: k });
            if (r && r.ok) render();
          };
          ops.appendChild(mb);
        }
        const del = document.createElement("button");
        del.className = "btn";
        del.textContent = "取出/移除";
        del.onclick = async () => {
          const r = await doAction({ type: "cabinet_remove", layer: curLayer, item_id: it.id });
          if (r && r.ok) render();
        };
        ops.appendChild(del);
        card.appendChild(ops);
        listBox.appendChild(card);
      }
    }
    root.appendChild(listBox);

    const addBox = document.createElement("div");
    addBox.style.display = "flex";
    addBox.style.flexDirection = "column";
    addBox.style.gap = "6px";
    addBox.style.borderTop = "1px solid var(--border)";
    addBox.style.paddingTop = "8px";
    const tInput = document.createElement("input");
    tInput.className = "input";
    tInput.placeholder = "放入新物品 / 便签标题";
    const cInput = document.createElement("input");
    cInput.className = "input";
    cInput.placeholder = "简短说明或正文（可选）";
    const addBtn = document.createElement("button");
    addBtn.className = "btn btn-accent";
    addBtn.textContent = "存入当前层";
    addBtn.onclick = async () => {
      if (!tInput.value.trim()) { showToast("请填写物品名称", true); return; }
      const r = await doAction({ type: "cabinet_add", layer: curLayer, title: tInput.value.trim(), content: cInput.value.trim() });
      if (r && r.ok) render();
    };
    addBox.append(tInput, cInput, addBtn);
    root.appendChild(addBox);
  };

  render();
  openModal("三层储物柜", (body) => body.appendChild(root), [{ label: "关闭", onClick: closeModal }]);
}

function openDeskItemsModal() {
  const root = document.createElement("div");
  root.style.display = "flex";
  root.style.flexDirection = "column";
  root.style.gap = "8px";
  const layerMeta = [["top", "上层"], ["middle", "中层"], ["bottom", "下层"]];
  const render = () => {
    const items = (STATE && STATE.desk_items) || [];
    root.innerHTML = "";
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "dim-tip";
      empty.textContent = "书桌上现在空空如也。";
      root.appendChild(empty);
      return;
    }
    for (const it of items) {
      const kind = it.kind || "note";
      const card = document.createElement("div");
      card.className = "paper-card" + (kind === "letter" ? " paper-letter" : (kind === "item" ? " paper-item" : ""));
      const hdr = document.createElement("div");
      hdr.className = "paper-hdr";
      const titleEl = document.createElement("div");
      titleEl.className = "paper-title";
      titleEl.textContent = it.title;
      const metaEl = document.createElement("div");
      metaEl.className = "paper-meta";
      metaEl.textContent = it.created_at || (kind === "letter" ? "信件" : (kind === "note" ? "纸条" : "物件"));
      hdr.append(titleEl, metaEl);
      card.appendChild(hdr);
      if (it.content) {
        const bodyEl = document.createElement("div");
        bodyEl.className = "paper-body";
        bodyEl.textContent = it.content;
        card.appendChild(bodyEl);
      }
      if (it.sender) {
        const signEl = document.createElement("div");
        signEl.className = "paper-sign";
        signEl.textContent = `—— ${it.sender}`;
        card.appendChild(signEl);
      }
      if (STATE && STATE.cabinet && STATE.cabinet.enabled) {
        const ops = document.createElement("div");
        ops.className = "paper-ops";
        for (const [k, lbl] of layerMeta) {
          const btn = document.createElement("button");
          btn.className = "btn";
          btn.textContent = `收入储物柜${lbl}`;
          btn.onclick = async () => {
            const r = await doAction({ type: "desk_store_to_cabinet", item_id: it.id, layer: k });
            if (r && r.ok) render();
          };
          ops.appendChild(btn);
        }
        card.appendChild(ops);
      }
      root.appendChild(card);
    }
  };
  render();
  openModal("书桌上的物件", (body) => body.appendChild(root), [{ label: "关闭", onClick: closeModal }]);
}

function openDropMenu(hit, ev){
  const item=STATE.dropped_clothing.find(x=>x.id===hit.id&&(x.object_type??null)===(hit.object_type??null));
  if(!item)return;
  openMenu(ev.clientX,ev.clientY,[
    {label:`${item.hung?"取下":"拾起"}「${item.name||item.id}」`,onClick:()=>collectDrop(item)},
  ]);
}
function handleSceneTarget(hit,e){
  if(hit.kind==="drop")return openDropMenu(hit,e);
  const f=STATE.objects.furniture.find(x=>x.id===hit.id);
  if(hit.kind==="lamp")return openLampMenu(e,f);
  if(hit.kind==="switch"&&f?.slots.some(s=>s.id===hit.slot_id&&s.type==="switch"&&s.on)){
    visitFurniture(f,openObjects);
  }
}
function collectDrop(item){
  const pos=item.position||"房间中央";
  const collect=()=>{
    if(item.hung&&item.object_type==="clothing")return doAction({type:"clothing_action",action:"unhang",
      item_id:item.id,furniture_id:item.furniture_id,slot_id:item.slot_id});
    if(item.object_type)return doAction({type:"object_action",action:"take",item_id:item.id});
    return doAction({type:"clothing_action",action:"pickup",item_id:item.id,target_id:"user"});
  };
  if(pos==="房间中央"&&item.anchor&&viewMode!=="plan"){
    const p=STATE.world?.actors?.user?.anchor;
    if(p&&Math.hypot(item.anchor.x-p[0],item.anchor.y-p[1])>.13)return roomControls.collect(item.anchor,collect);
  }
  if(STATE.objects.position===pos&&!roomControls.inTransit())return collect();
  const f=STATE.objects.furniture.find(x=>item.furniture_id?x.id===item.furniture_id:x.label===pos);
  if(f)return visitFurniture(f,collect);
  if(viewMode==="plan")return doAction({type:"move_position",label:pos}).then(r=>{if(r.ok)collect()});
  if(pos==="房间中央"&&item.anchor)return roomControls.collect(item.anchor,collect);
  showToast("请先走到物品旁",true);
}
function visitFurniture(f,after){
  if(!f){showToast("家具位置已变化",true);return;}
  const arrived=()=>{
    const opened=after===openWardrobeModal ? STATE.wardrobe?.near&&STATE.wardrobe.destinations?.length :
      after===openCabinetModal&&STATE.cabinet?.enabled;
    if(viewMode==='iso'&&opened)
      document.querySelector('#sceneStage svg.scene-svg')?.playFurniture?.(f.id);
    return after();
  };
  if(f.near&&!roomControls.inTransit())return arrived();
  closeMenu();closeModal();
  return roomControls.approach(f.label,()=>doAction({type:"move_position",label:f.label}),arrived,f.id);
}
function openWardrobeModal(previousActor,previousPart="body",draft=new Map()) {
  if(!STATE?.wardrobe?.near){showToast("请先走到衣柜旁",true);return;}
  if (!STATE || !STATE.wardrobe || !(STATE.wardrobe.destinations || []).length) {
    showToast("当前没有可用衣柜。", true);
    return;
  }
  const data = STATE.wardrobe;
  const labels = data.labels || {};
  let actorId = (data.actors || []).find(x => x.id === "user")?.id || (data.actors || [])[0]?.id || "user";
  if(data.actors.some(a=>a.id===previousActor))actorId=previousActor;
  let partId = previousPart;
  let fitting;
  function showFitting(){
    fitting.replaceChildren();
    if(!draft.size)return;
    const bar=document.createElement("div");bar.className="row-between";
    const inspect=document.createElement("button");inspect.className="btn";
    inspect.textContent="预览搭配 · "+draft.size+" 件";
    inspect.onclick=()=>ClosetPreview.preview([...draft.values()],"试搭预览",()=>openWardrobeModal(actorId,partId,draft));
    const clear=document.createElement("button");clear.className="btn";clear.textContent="清空试搭";
    clear.onclick=()=>{draft.clear();renderItems()};
    bar.append(inspect,clear);fitting.append(bar,ClosetPreview.board([...draft.values()]));
  }
  let itemBox = null;
  let visibleBox = null;
  let destinationSelect = null;
  let takeItemSelect = null;
  let storeItemSelect = null;
  const destinationItems = () => {
    const destination = (STATE.wardrobe.destinations || []).find(x => x.room_id === destinationSelect?.value);
    return destination ? (destination.items || []) : [];
  };
  const renderTransfer = () => {
    if (!destinationSelect || !takeItemSelect || !storeItemSelect) return;
    const currentDestinations = (STATE.wardrobe.destinations || []).filter(d=>d.room_id===STATE.room.id);
    const selectedDestination = destinationSelect.value;
    destinationSelect.innerHTML = "";
    for (const destination of currentDestinations) {
      const option = document.createElement("option");
      option.value = destination.room_id;
      option.textContent = destination.name;
      destinationSelect.appendChild(option);
    }
    destinationSelect.value = currentDestinations.some(x => x.room_id === selectedDestination)
      ? selectedDestination : (currentDestinations[0]?.room_id || "");
    takeItemSelect.innerHTML = "";
    for (const item of destinationItems()) {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name;
      takeItemSelect.appendChild(option);
    }
    storeItemSelect.innerHTML = "";
    for (const item of (STATE.wardrobe.items || []).filter(x => x.state === "carried")) {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name;
      storeItemSelect.appendChild(option);
    }
  };
  const renderItems = () => {
    itemBox.innerHTML = "";
    showFitting();
    const actor = (STATE.wardrobe.actors || []).find(x => x.id === actorId);
    if (!actor) return;
    const worn = (actor.outfit || {})[partId] || [];
    const byId = new Map();
    for (const item of STATE.wardrobe.items || []) if (item.part === partId) byId.set(item.id, item);
    for (const item of worn) byId.set(item.id, item);
    if (!byId.size) {
      const empty = document.createElement("div");
      empty.className = "dim-tip";
      empty.textContent = labels.empty || "该部位暂无衣物。";
      itemBox.appendChild(empty);
    }
    for (const item of byId.values()) {
      const isWorn = worn.some(current => current.id === item.id);
      const button = document.createElement("button");
      const isGift = /礼物|包裹|礼盒|纸箱|袋/.test(item.name || "");
      button.className = "btn" + (isWorn ? " btn-accent" : "") + (isGift ? " is-gift" : "");
      button.style.cssText = "width:100%;text-align:left;white-space:normal;";
      const itemState = isWorn ? "worn" : item.state;
      const stateLabel = itemState === "dropped" ? " · 掉落" : itemState === "carried" ? " · 随身" : "";
      const preview = document.createElement("div");
      preview.className = "wardrobe-preview";
      preview.innerHTML = isGift
        ? '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9H20V13H4Z M5.5 13V20H18.5V13 M12 9V20 M12 9C10 9 7.5 8 7.5 6C7.5 4.4 9.6 4.4 12 9 M12 9C14 9 16.5 8 16.5 6C16.5 4.4 14.4 4.4 12 9"/></svg>'
        : '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 6A2 2 0 1 1 14 4 M12 6L4 12.5V14.5H20V12.5Z"/></svg>';
      const meta = document.createElement("div");
      meta.className = "wardrobe-meta";
      meta.textContent = `${isWorn ? "✓ " : ""}${item.name} [${item.coverage === "C" ? (labels.c || "遮盖性 C") : (labels.n || "非遮盖性 N")}]${isWorn ? " · " + (labels.worn || "当前穿着") : stateLabel}`;
      button.append(preview, meta);
      button.addEventListener("click", async () => {
        const action = itemState === "worn" ? "remove" : itemState === "dropped" ? "pickup" : "wear";
        const result = await doAction({ type: "clothing_action", target_id: actorId, item_id: item.id, action,
          return_to: actorId === "user" ? "wardrobe" : "carried" });
        if (result.ok) { renderItems(); renderTransfer(); }
      });
      const card=document.createElement("div"),buttons=document.createElement("div");
      buttons.style.cssText="display:flex;gap:6px;margin-top:4px;flex-wrap:wrap";
      const thumb=ClosetPreview.tile(item);thumb.style.width=thumb.style.height="42px";
      preview.replaceChildren(thumb);preview.style.display="flex";
      const inspect=document.createElement("button"),tryOn=document.createElement("button");
      inspect.className=tryOn.className="btn";
      inspect.style.minHeight=tryOn.style.minHeight="30px";
      inspect.textContent="单件预览";
      inspect.onclick=()=>ClosetPreview.preview([item],"单件预览",()=>openWardrobeModal(actorId,partId,draft));
      const slot=item.pair||item.id;
      tryOn.textContent=draft.has(slot)?"移出试搭":"加入试搭";
      tryOn.onclick=()=>{
        if(draft.has(slot))draft.delete(slot);else draft.set(slot,item);
        renderItems();
      };
      buttons.append(inspect,tryOn);card.append(button,buttons);itemBox.append(card);
      if (isWorn && item.closure) {
        const toggle = document.createElement("button");
        toggle.className = "btn";
        toggle.textContent = item.closure === "open" ? "扣好" : "敞开";
        toggle.onclick = async () => {
          const r = await doAction({type: "clothing_action", target_id: actorId, item_id: item.id,
                                    action: item.closure === "open" ? "close" : "open"});
          if (r.ok) renderItems();
        };
        buttons.appendChild(toggle);
      }
    }
    visibleBox.textContent = (labels.visible || "观察者可见：") + actor.visible;
  };
  openModal(labels.title || "衣柜换装", (body) => {
    const actorLabel = document.createElement("div");
    actorLabel.className = "field-label";
    actorLabel.textContent = labels.actor || "选择角色：";
    const actorSelect = document.createElement("select");
    actorSelect.className = "select";
    for (const actor of data.actors || []) {
      const option = document.createElement("option");
      option.value = actor.id; option.textContent = actor.name;
      actorSelect.appendChild(option);
    }
    actorSelect.value = actorId;
    actorSelect.addEventListener("change", () => { actorId = actorSelect.value; draft.clear();renderItems(); });
    const art=document.createElement('button');art.className='btn';art.textContent='生成当前穿着美术';
    art.onclick=()=>OutfitArt.open(actorId,null,()=>openWardrobeModal(actorId,partId,draft));
    body.append(actorLabel, actorSelect,art);

    const transferLabel = document.createElement("div");
    transferLabel.className = "field-label";
    transferLabel.textContent = labels.wardrobe_room || "选择衣柜：";
    destinationSelect = document.createElement("select");
    destinationSelect.className = "select";
    destinationSelect.addEventListener("change", renderTransfer);
    body.append(transferLabel, destinationSelect);
    const takeRow = document.createElement("div");
    takeRow.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;";
    takeItemSelect = document.createElement("select");
    takeItemSelect.className = "select";
    const takeButton = document.createElement("button");
    takeButton.className = "btn";
    takeButton.textContent = labels.take || "从衣柜取出";
    takeButton.addEventListener("click", async () => {
      if (!takeItemSelect.value || !destinationSelect.value) return;
      const result = await doAction({ type: "clothing_action", target_id: "user",
        item_id: takeItemSelect.value, action: "take",
        wardrobe_room_id: destinationSelect.value });
      if (result.ok) { renderTransfer(); renderItems(); }
    });
    takeRow.append(takeItemSelect, takeButton);
    body.appendChild(takeRow);
    const storeRow = document.createElement("div");
    storeRow.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;";
    storeItemSelect = document.createElement("select");
    storeItemSelect.className = "select";
    const storeButton = document.createElement("button");
    storeButton.className = "btn";
    storeButton.textContent = labels.store || "放入衣柜";
    storeButton.addEventListener("click", async () => {
      if (!storeItemSelect.value || !destinationSelect.value) return;
      const result = await doAction({ type: "clothing_action", target_id: "user",
        item_id: storeItemSelect.value, action: "store",
        wardrobe_room_id: destinationSelect.value });
      if (result.ok) { renderTransfer(); renderItems(); }
    });
    storeRow.append(storeItemSelect, storeButton);
    body.appendChild(storeRow);
    renderTransfer();
    const partLabel = document.createElement("div");
    partLabel.className = "field-label";
    partLabel.textContent = labels.part || "选择部位：";
    body.appendChild(partLabel);
    const parts = document.createElement("div");
    parts.className = "part-table";
    for (const part of data.parts || []) {
      const button = document.createElement("button");
      button.className = "btn" + (part.id === partId ? " btn-accent" : "");
      button.textContent = part.label;
      button.addEventListener("click", () => {
        partId = part.id;
        parts.querySelectorAll("button").forEach(x => x.classList.remove("btn-accent"));
        button.classList.add("btn-accent");
        renderItems();
      });
      parts.appendChild(button);
    }
    body.appendChild(parts);
    const order = document.createElement("div");
    order.className = "dim-tip";
    order.textContent = labels.order || "按顺序点击衣物；先点击的穿在里面。";
    body.appendChild(order);
    fitting=document.createElement("div");body.append(fitting);
    itemBox = document.createElement("div");
    itemBox.className = "wardrobe-grid";
    body.appendChild(itemBox);
    visibleBox = document.createElement("div");
    visibleBox.className = "dim-tip";
    body.appendChild(visibleBox);
    renderItems();
  }, [
    { label: labels.outfits || "配装", onClick: () => { closeModal(); openOutfitModal(actorId); } },
    { label: labels.packages || "包裹", onClick: () => { closeModal(); openPackageModal(); } },
    { label: "关闭", onClick: closeModal },
  ]);
}

function openOutfitModal(previousActor="user") {
  if(!STATE?.wardrobe?.near){showToast("请先走到衣柜旁",true);return;}
  const data = (STATE && STATE.wardrobe) || {};
  const labels = data.labels || {};
  let actorId = (data.actors || []).find(x => x.id === previousActor)?.id || "user";
  let selectedId = "";
  let listBox = null;
  const actor = () => (((STATE && STATE.wardrobe && STATE.wardrobe.actors) || data.actors || []).find(x => x.id === actorId) || {});
  const render = () => {
    listBox.innerHTML = "";
    const entries = actor().outfits || [];
    if (!entries.length) {
      const empty = document.createElement("div"); empty.className = "dim-tip";
      empty.textContent = "还没有保存的配装。"; listBox.appendChild(empty); return;
    }
    for (const preset of entries) {
      const card = document.createElement("div"); card.className = "card-box";
      const head = document.createElement("div"); head.className = "row-between";
      const title = document.createElement("button"); title.className = "btn";
      title.textContent = preset.name; title.style.flex = "1";
      const usable = !!preset.usable;
      const reason = preset.missing?.length ? "缺少组件：" + preset.missing.join("、") :
        Object.values(preset.problems || {}).includes("ITEM_HELD_BY_OTHER") ? "衣物正由其他角色保管或穿着" : "有衣物当前无法取用";
      const apply = document.createElement("button"); apply.className = "btn btn-accent";
      apply.textContent = labels.apply_outfit || "使用"; apply.disabled = !usable;
      apply.title = usable ? "" : reason;
      apply.onclick = async () => { const r = await doAction({ type: "wardrobe_outfit_apply", actor_id: actorId, preset_id: preset.id }); if (r.ok) render(); };
      const rename = document.createElement("button"); rename.className = "btn"; rename.textContent = labels.rename_outfit || "重命名";
      rename.onclick = () => {
        promptModal(labels.outfit_name || "配装名称", "输入新名称：", preset.name, async (name) => {
          const r = await doAction({ type: "wardrobe_outfit_rename", actor_id: actorId, preset_id: preset.id, name });
          if (r && r.ok) openOutfitModal();
        });
      };
      const del = document.createElement("button"); del.className = "btn"; del.textContent = labels.delete_outfit || "删除";
      del.onclick = () => {
        confirmModal("删除配装", `确定删除「${preset.name}」这套配装？`, async () => {
          const r = await doAction({ type: "wardrobe_outfit_delete", actor_id: actorId, preset_id: preset.id });
          if (r && r.ok) openOutfitModal();
        });
      };
      const inspect=document.createElement("button");inspect.className="btn";inspect.textContent="搭配预览";
      inspect.onclick=()=>ClosetPreview.preview(Object.values(preset.outfit||{}).flat(),"搭配 · "+preset.name,openOutfitModal);
      const art=document.createElement('button');art.className='btn';art.textContent='生成配装美术';
      art.disabled=!!preset.missing?.length;
      art.onclick=()=>OutfitArt.open(actorId,preset,()=>openOutfitModal(actorId));
      head.style.flexWrap='wrap';head.append(title,inspect,art,apply,rename,del);card.appendChild(head);
      const details = document.createElement("div"); details.className = "dim-tip"; details.style.display = "none";
      const rows = [];
      for (const [part, items] of Object.entries(preset.outfit || {})) for (const item of items || []) rows.push(item.name || item.id);
      details.textContent = (rows.length ? rows.join("、") : "空配装") + (usable ? "" : " · " + reason);
      title.onclick = () => { details.style.display = details.style.display === "none" ? "" : "none"; };
      card.appendChild(details); listBox.appendChild(card);
    }
  };
  openModal(labels.outfits || "配装", (body) => {
    const actorLabel = document.createElement("div"); actorLabel.className = "field-label"; actorLabel.textContent = labels.actor || "选择角色：";
    const actorSelect = document.createElement("select"); actorSelect.className = "select";
    for (const item of ((STATE && STATE.wardrobe && STATE.wardrobe.actors) || data.actors || [])) { const option = document.createElement("option"); option.value = item.id; option.textContent = item.name; actorSelect.appendChild(option); }
    actorSelect.value = actorId; actorSelect.onchange = () => { actorId = actorSelect.value; render(); };
    body.append(actorLabel, actorSelect);
    const saveRow = document.createElement("div"); saveRow.style.cssText = "display:flex;gap:6px;align-items:center;";
    const nameInput = document.createElement("input"); nameInput.className = "input"; nameInput.placeholder = labels.outfit_name || "配装名称";
    const saveButton = document.createElement("button"); saveButton.className = "btn btn-accent"; saveButton.textContent = labels.save_outfit || "保存当前配装";
    saveButton.onclick = async () => { const name = nameInput.value.trim(); if (!name) { showToast("请填写配装名称", true); return; } const r = await doAction({ type: "wardrobe_outfit_save", actor_id: actorId, name }); if (r.ok) { nameInput.value = ""; render(); } };
    saveRow.append(nameInput, saveButton); body.appendChild(saveRow);
    listBox = document.createElement("div"); listBox.style.cssText = "display:flex;flex-direction:column;gap:8px;"; body.appendChild(listBox); render();
  }, [{ label: "返回换装", onClick: () => { closeModal(); openWardrobeModal(); } },
      { label: labels.packages || "包裹", onClick: () => { closeModal(); openPackageModal(); } },
      { label: "关闭", onClick: closeModal }]);
}

function openPackageModal() {
  const labels = (STATE.wardrobe || {}).labels || {};
  const wardrobeRoomId = (STATE.room || {}).id || "";
  let listBox, clothesBox, recipient, nameInput;
  const send = async (action, packageId = "") => {
    const itemIds = Array.from(clothesBox.querySelectorAll("input:checked")).map(input => input.value);
    const result = await doAction({ type: "package_action", action, package_id: packageId,
      wardrobe_room_id: wardrobeRoomId, target_id: recipient.value,
      name: nameInput.value.trim(), item_ids: itemIds });
    if (result.ok) render();
  };
  const render = () => {
    listBox.replaceChildren(); clothesBox.replaceChildren();
    const data = STATE.wardrobe || {};
    const wardrobe = (data.destinations || []).find(item => item.room_id === wardrobeRoomId) || {};
    const carried = (data.items || []).filter(item => item.state === "carried");
    const items = new Map([...(wardrobe.items || []), ...carried].map(item => [item.id, item]));
    for (const item of items.values()) {
      const row = document.createElement("label"); row.className = "check-opt";
      const check = document.createElement("input"); check.type = "checkbox"; check.value = item.id;
      row.append(check, document.createTextNode(item.name)); clothesBox.appendChild(row);
    }
    const packages = (data.packages || []).filter(item => item.state === "carried" || item.room_id === wardrobeRoomId);
    if (!packages.length) listBox.textContent = labels.package_empty || "暂无包裹。";
    for (const item of packages) {
      const row = document.createElement("div"); row.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;";
      const title = document.createElement("span"); title.textContent = item.name; title.style.flex = "1";
      row.appendChild(title);
      const actions = item.state === "wardrobe"
        ? [["take", labels.take], ["open", labels.open_package]]
        : [["store", labels.store], ["give", labels.give]];
      for (const [action, text] of actions) {
        const button = document.createElement("button"); button.className = "btn"; button.textContent = text;
        button.onclick = () => send(action, item.id); row.appendChild(button);
      }
      listBox.appendChild(row);
    }
  };
  openModal(labels.packages || "包裹", body => {
    const field = text => { const label = document.createElement("div"); label.className = "field-label"; label.textContent = text; body.appendChild(label); };
    field(labels.give);
    recipient = document.createElement("select"); recipient.className = "select";
    const user = (STATE.wardrobe.actors || []).find(item => item.id === "user");
    for (const item of STATE.wardrobe.actors || []) { if (item.id === "user" || (user && item.position !== user.position)) continue; const option = document.createElement("option"); option.value = item.id; option.textContent = item.name; recipient.appendChild(option); }
    body.appendChild(recipient);
    listBox = document.createElement("div"); listBox.style.cssText = "display:flex;flex-direction:column;gap:8px;"; body.appendChild(listBox);
    field(labels.package_name);
    nameInput = document.createElement("input"); nameInput.className = "input"; body.appendChild(nameInput);
    field(labels.package_items);
    clothesBox = document.createElement("div"); clothesBox.style.cssText = "display:flex;flex-direction:column;gap:6px;"; body.appendChild(clothesBox);
    const pack = document.createElement("button"); pack.className = "btn"; pack.textContent = labels.pack; pack.onclick = () => send("pack"); body.appendChild(pack);
    render();
  }, [
    { label: labels.title, onClick: () => { closeModal(); openWardrobeModal(); } },
    { label: labels.outfits, onClick: () => { closeModal(); openOutfitModal(); } },
    { label: "关闭", onClick: closeModal },
  ]);
}

function openSelfClothingModal() {
  const data = (STATE && STATE.wardrobe) || {};
  const labels = data.labels || {};
  const findActor = () => ((STATE && STATE.wardrobe && STATE.wardrobe.actors) || [])
    .find(actor => actor.id === "user");
  if (!findActor()) {
    showToast(labels.modifier_no_worn || "当前没有穿着可调整的衣物。", true);
    return;
  }
  let selectedId = "";
  let itemBox = null;
  let coverageBox = null;
  let modifierBox = null;
  let visibleBox = null;
  let modifierInput = null;
  let addButton = null;
  let clearButton = null;

  const wornItems = () => {
    const actor = findActor();
    const currentData = (STATE && STATE.wardrobe) || data;
    const partLabels = new Map((currentData.parts || []).map(part => [part.id, part.label]));
    const result = [];
    for (const part of currentData.parts || []) {
      for (const item of ((actor.outfit || {})[part.id] || [])) {
        result.push({ ...item, part_label: part.label || partLabels.get(item.part) || item.part });
      }
    }
    return result;
  };

  const currentItem = () => wornItems().find(item => item.id === selectedId);
  const render = () => {
    const actor = findActor();
    const items = wornItems();
    if (!items.some(item => item.id === selectedId)) selectedId = items[0]?.id || "";
    itemBox.innerHTML = "";
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "dim-tip";
      empty.textContent = labels.modifier_no_worn || "当前没有穿着可调整的衣物。";
      itemBox.appendChild(empty);
    } else {
      for (const item of items) {
        const button = document.createElement("button");
        button.className = "btn" + (item.id === selectedId ? " btn-accent" : "");
        button.style.cssText = "width:100%;text-align:left;white-space:normal;";
        const suffix = (item.modifiers || []).length ? `（${item.modifiers.join("、")}）` : "";
        button.textContent = `${item.part_label} · ${item.name}${suffix}`;
        button.addEventListener("click", () => { selectedId = item.id; render(); });
        itemBox.appendChild(button);
      }
    }

    const item = currentItem();
    coverageBox.innerHTML = "";
    if (item) {
      const coverage = document.createElement("div");
      coverage.className = "dim-tip";
      coverage.textContent = (labels.coverage || "当前遮盖性：") + item.coverage;
      coverageBox.appendChild(coverage);
      for (const [value, text] of [["C", labels.set_c || "遮盖性 C"], ["N", labels.set_n || "非遮盖性 N"]]) {
        const button = document.createElement("button");
        button.className = "btn" + (item.coverage === value ? " btn-accent" : "");
        button.textContent = text;
        button.addEventListener("click", () => submitCoverage(value));
        coverageBox.appendChild(button);
      }
    }
    modifierBox.innerHTML = "";
    const modifiers = item ? (item.modifiers || []) : [];
    if (!item || !modifiers.length) {
      const empty = document.createElement("div");
      empty.className = "dim-tip";
      empty.textContent = labels.modifier_empty || "当前没有修饰词。";
      modifierBox.appendChild(empty);
    } else {
      for (const modifier of modifiers) {
        const row = document.createElement("div");
        row.className = "row-between card-box";
        const text = document.createElement("span");
        text.textContent = modifier;
        const remove = document.createElement("button");
        remove.className = "btn";
        remove.textContent = labels.modifier_remove || "移除";
        remove.addEventListener("click", () => submitModifier("remove", modifier));
        row.append(text, remove);
        modifierBox.appendChild(row);
      }
    }
    const hasItem = !!item;
    modifierInput.disabled = !hasItem;
    addButton.disabled = !hasItem;
    clearButton.disabled = !hasItem || !modifiers.length;
    visibleBox.textContent = (labels.visible || "观察者可见：") + (actor?.visible || "");
  };

  const submitCoverage = async (coverage) => {
    const item = currentItem();
    if (!item) return;
    const result = await doAction({
      type: "wardrobe_coverage",
      target_id: "user",
      item_id: item.id,
      coverage,
    });
    if (result.ok) render();
  };
  const submitModifier = async (operation, modifier = "") => {
    const item = currentItem();
    if (!item) return;
    const result = await doAction({
      type: "wardrobe_modifier",
      target_id: "user",
      item_id: item.id,
      operation,
      modifier,
    });
    if (result.ok) {
      modifierInput.value = "";
      render();
    }
  };

  openModal(labels.modifier_title || "整理自己的衣物", (body) => {
    const intro = document.createElement("div");
    intro.className = "dim-tip";
    intro.textContent = labels.modifier_intro || "点击当前穿着的衣物，再新增、移除或清空修饰词。";
    body.appendChild(intro);
    const itemLabel = document.createElement("div");
    itemLabel.className = "field-label";
    itemLabel.textContent = labels.modifier_item || "当前穿着：";
    body.appendChild(itemLabel);
    itemBox = document.createElement("div");
    itemBox.style.cssText = "display:flex;flex-direction:column;gap:6px;";
    body.appendChild(itemBox);
    const modifierLabel = document.createElement("div");
    modifierLabel.className = "field-label";
    modifierLabel.textContent = labels.modifier_add || "新增修饰";
    body.appendChild(modifierLabel);
    const inputRow = document.createElement("div");
    inputRow.style.cssText = "display:flex;gap:6px;align-items:center;";
    modifierInput = document.createElement("input");
    modifierInput.className = "input";
    modifierInput.placeholder = labels.modifier_placeholder || "输入修饰词";
    addButton = document.createElement("button");
    addButton.className = "btn btn-accent";
    addButton.textContent = labels.modifier_add || "新增修饰";
    addButton.addEventListener("click", () => submitModifier("add", modifierInput.value));
    modifierInput.addEventListener("keydown", event => {
      if (event.key === "Enter") {
        event.preventDefault();
        submitModifier("add", modifierInput.value);
      }
    });
    inputRow.append(modifierInput, addButton);
    body.appendChild(inputRow);
    coverageBox = document.createElement("div");
    coverageBox.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;";
    body.appendChild(coverageBox);
    modifierBox = document.createElement("div");
    modifierBox.style.cssText = "display:flex;flex-direction:column;gap:6px;";
    body.appendChild(modifierBox);
    clearButton = document.createElement("button");
    clearButton.className = "btn";
    clearButton.textContent = labels.modifier_clear || "清空修饰";
    clearButton.addEventListener("click", () => submitModifier("clear"));
    body.appendChild(clearButton);
    visibleBox = document.createElement("div");
    visibleBox.className = "dim-tip";
    body.appendChild(visibleBox);
    render();
    modifierInput.focus();
  }, [{ label: "关闭", onClick: closeModal }]);
}

/* 空间场景热点交互（供 RoomScene 回调复用既有菜单与弹窗） */
async function openObjects() {
  closeRoomMenus();
  if(roomControls.inTransit()){
    await roomControls.settle();
    await fetchState();
  }
  if (!STATE?.objects) return;
  const data = STATE.objects;
  const revision = STATE.wardrobe.revision;
  let pending=false;
  const run = async (action, fields = {}, arrived=false) => {
    if(pending)return;
    pending=true;
    const body=document.getElementById("modalBody"),original=body.firstChild;
    const slow=setTimeout(()=>showToast("正在处理家具互动…"),300);
    try{
      const r=await doAction({type:"object_action",action,expected_revision:arrived?STATE.wardrobe.revision:revision,...fields});
      if(r.state&&(arrived||body.firstChild===original&&document.getElementById("modalMask").classList.contains("open")))openObjects();
    }finally{pending=false;clearTimeout(slow);}
  };
  const row = (body, text) => {
    const line = document.createElement("div");
    line.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:5px 0";
    const label = document.createElement("span"); label.textContent = text; label.style.flex = "1";
    line.append(label); body.append(line); return line;
  };
  const button = (line, label, fn) => {
    const b = document.createElement("button"); b.className = "btn"; b.textContent = label;
    b.onclick = fn; line.append(b);
  };
  const nearby = data.furniture.filter(x => x.near);
  const carried = data.items.filter(x => ["carried", "in_hand"].includes(x.state));
  const gift_id = STATE.gift_id;
  openModal("物品与家具 · " + data.position, body => {
    if(STATE.furniture_art?.ticket){
      const line=row(body,'家具动画');
      button(line,STATE.furniture_art.busy?'生成中…':'管理',async()=>{
        const art=await doAction({type:'furniture_art',op:'inspect'});
        if(!art.ok||!line.isConnected||art.room_id!==STATE.room.id)return;
        const manage=(op,message)=>confirmModal('家具动画',message,()=>doAction({
          type:'furniture_art',op,room_id:art.room_id,confirmed:true,ticket:art.ticket,count:art.count}));
        openModal('家具动画',target=>{
          if(art.busy){row(target,'正在生成…');return;}
          if(art.count)button(row(target,'全部房间 · 缺少的款式'),'补生成 · '+art.count+' 张',()=>manage('fill',
            `向生图模型发送互动效果描述和自定义家具名称，消耗 ${art.count} 张生图额度。已生成的同款不会重复调用。`));
          if(art.saved)button(row(target,'已生成 · '+art.saved+' 款'),'恢复基础动画',()=>manage('clear',
            '清除全部房间当前所用的生成素材。再次生成将消耗生图额度。'));
          if(!art.count&&!art.saved)row(target,'暂无可生成动画的家具');
        },[{label:'返回',onClick:openObjects}]);
      });
    }
    if (gift_id) button(row(body, "礼物 · 等待对方确认"), "取消赠送", async () => {
      await doAction({type:"cancel_gift", gift_id});
      openObjects();
    });
    if (data.plan) {
      const p = data.plan, id = {item_id:p.item_id};
      const line = row(body, p.label ? "待入座 · " + p.label + " · " + p.slot_id : "待入座 · 原座位不可用");
      if (p.available) button(line, "继续入座", () => {
        if(viewMode==="plan")return run("finish_seat", id);
        closeModal();return roomControls.sit(p.furniture_id,p.slot_id);
      });
      else if (p.label) line.firstChild.textContent += " · 暂不可用";
      button(line, "取消入座", () => run("cancel_seat", id));
    }
    if (data.seated) button(row(body, "已入座"), "起身", () => run("stand"));
    for (const f of [...nearby, ...data.furniture.filter(x => !x.near)]) {
      const line = row(body, f.label);
      if (!f.near) {
        button(line, "走近", async () => {
          await visitFurniture(f,openObjects);
        });
        continue;
      }
      if(f.kind==="wardrobe")button(line,"打开衣柜",()=>visitFurniture(f,openWardrobeModal));
      for (const slot of f.slots) {
        const args = { furniture_id: f.id, slot_id: slot.id };
        if (slot.type === "switch") {
          button(line, (slot.on ? "关闭 " : "打开 ") + slot.id, () => run("switch", args));
          if (slot.on) button(line, "亮度 · " + ["", "低", "中", "高"][slot.level],
            () => run("brightness", {...args, level:slot.level % 3 + 1}));
        }
        if (slot.type === "turn" && !slot.busy) button(line, "转向 90°", () => run("turn", args));
        if (slot.type === "contain") {
          const name = slot.id === "contain" ? "收纳区" : slot.id;
          button(line, (slot.open ? "关闭" : "打开") + name, () => run(slot.open ? "close_slot" : "open_slot", args));
        }
        if (slot.type === "hang") {
          const hook = row(body, slot.id + (slot.full ? " · 已满" : ""));
          const clothes = data.clothes || [];
          const wear = (action, c) => run(action, {...args, type:"clothing_action", item_id:c.id});
          for (const c of clothes.filter(c => c.state === "hung" && c.furniture_id === f.id && c.slot_id === slot.id)) {
            button(hook, "取回 · " + c.name, () => wear("unhang", c));
          }
          if (!slot.full && clothes.some(c => c.state !== "hung")) button(hook, "挂衣物", () => {
            openModal("挂到「" + f.label + "」", body => {
              for (const c of clothes.filter(c => c.state !== "hung")) {
                button(row(body, c.name), c.state === "worn" ? "脱下并挂好" : "挂好", () => wear("hang", c));
              }
            }, [{label:"返回", onClick:openObjects}]);
          });
        }
        if (slot.type === "seat" && !slot.busy) button(line, "坐下 · " + slot.id, () => {
          if(viewMode==="plan")return run("sit",args);
          closeModal();return roomControls.sit(f.id,slot.id);
        });
        if (slot.type === "support") row(body, slot.id === "support" ? "台面" : "台面 · " + slot.id);
      }
    }
    for (const item of data.items) {
      const source = data.items.find(x => x.id === item.inside);
      const where = source?.name || item.slot || ({carried:"随身", in_hand:"手持", dropped:"地面"})[item.state];
      const isBook = item.template === "book";
      const progress = isBook ? (item.page ? "第 " + item.page + (item.pages ? "/" + item.pages : "") + " 页" : "未读")
        : item.template === "consumable" ? "剩 " + item.remaining + " 份" : "";
      const line = row(body, [item.name, where, progress].filter(Boolean).join(" · "));
      const id = { item_id: item.id };
      if (isBook && item.state === "in_hand") {
        if (item.opened) button(line, "合书", () => run("close_book", id));
        else button(line, item.page ? "续读" : "打开书", () => run("read", {...id, page:item.page || 1}));
        button(line, "翻页", () => promptModal(item.name, item.pages ? "页码（1–" + item.pages + "）" : "页码",
          String(Math.min(item.page + 1, item.pages || 99999)), page => run("read", {...id, page})));
      }
      if ((isBook || item.template === "consumable") && !data.plan) {
        const seats = data.furniture.flatMap(f => f.slots.filter(s => s.type === "seat" && !s.busy).map(s => [f,s]));
        if (seats.length) button(line, item.state === "in_hand" ? "选座" : isBook ? "取书入座" : "取用入座", () => {
          openModal("选择座位 · " + item.name, body => {
            for (const [f, slot] of seats) button(row(body, f.label + " · " + slot.id), "选择",
              () => run("take_seat", {...id, furniture_id:f.id, slot_id:slot.id}));
          }, [{label:"返回", onClick:openObjects}]);
        });
      }
      if (item.state !== "in_hand") button(line, "拿起", () => run("take", id));
      else button(line, "收起", () => run("carry", id));
      if (!carried.includes(item)) continue;
      if (item.template === "consumable" && item.mine) {
        button(line, "使用一份", () => confirmModal("使用「" + item.name + "」",
          item.remaining === 1 ? "用完最后一份后将移除这件物品。" : "使用后剩余 " + (item.remaining - 1) + " 份。",
          () => run("consume", id)));
      }
      const choices = [{ label: "放在这里", onClick: () => run("drop", id) }];
      if (isBook) for (const f of data.furniture.filter(f => f.kind === "bookshelf")) {
        for (const slot of f.slots.filter(s => s.type === "contain" && s.open && !s.full)) {
          choices.push({label:"归还到" + f.label + " · " + slot.id,
            onClick:()=>visitFurniture(f,()=>run("return_book",{...id,furniture_id:f.id,slot_id:slot.id},true))});
        }
      }
      for (const f of nearby) for (const slot of f.slots) {
        if (slot.type === "hang" && !slot.full && item.template === "bag" && item.mine) {
          choices.push({label:"挂到" + f.label + " · " + slot.id,
            onClick: () => run("hang_bag", {...id, furniture_id:f.id, slot_id:slot.id})});
        }
        if (!["support", "contain"].includes(slot.type) || slot.full || slot.open === false) continue;
        choices.push({label: (slot.type === "support" ? "放到" : "放入") + f.label + " · " + slot.id,
          onClick: () => run("put", {...id, furniture_id:f.id, slot_id:slot.id})});
      }
      for (const box of data.items.filter(x => x.container && x.id !== item.id)) {
        choices.push({label: "放入" + box.name, onClick: () => run("put", {...id, container_id:box.id})});
      }
      for (const person of data.people) {
        choices.push({label:"递给" + person.name, onClick: () => run("give", {...id, target_id:person.id})});
        if (item.giftable && !gift_id) choices.push({label:"赠送给" + person.name, onClick: () =>
          confirmModal("赠送「" + item.name + "」", person.name + " 接受后，这件物品将归对方所有。",
            () => run("gift", {...id, target_id:person.id}))});
      }
      const options = document.createElement("div");
      options.hidden = true;
      for (const choice of choices) button(options, choice.label, choice.onClick);
      button(line, item.giftable && data.people.length ? "放置 / 递交 / 赠送" : "放置 / 递交", () => { options.hidden = !options.hidden; });
      body.append(options);
    }
    const line = row(body, "添置随身物品");
    for (const [template, label] of [["book", "书籍"], ["box", "箱子"], ["bag", "背包"], ["item", "小物件"], ["consumable", "消耗品"]]) {
      button(line, "＋" + label, () => promptModal("添置" + label, "名称", "", name => {
        if (template === "book") return promptModal(name, "总页数", "100", pages => run("create", {template, name, pages}));
        if (template === "consumable") return promptModal(name, "份数", "1", uses => run("create", {template, name, uses}));
        return run("create", {template, name});
      }));
    }
    if (data.gifts.length) button(line, "礼物记录", () => openModal("礼物记录", body => {
      for (const g of data.gifts) row(body, new Date(g.ts).toLocaleString() + " · " +
        (g.sent ? "送给" : "收到来自") + g.person + " · " + g.name);
    }, [{label:"返回", onClick:openObjects}]));
  }, [{label:"完成", onClick:closeModal}]);
}
document.getElementById("btnObjects").addEventListener("click", openObjects);

function handleFacilityClick(hs, e, original = false) {
  if (!hs) return;
  if (hs.kind === "actor") {
    if (hs.id === "user") {
      openSelfClothingModal();
      return;
    }
    openActorModal(hs.id, hs.label);
    return;
  }
  const cx = (e && typeof e.clientX === "number") ? e.clientX : window.innerWidth * 0.4;
  const cy = (e && typeof e.clientY === "number") ? e.clientY : window.innerHeight * 0.4;
  e = { clientX: cx, clientY: cy };
  const act = hs.action || "custom";
  const myOcc = STATE && STATE.occupants ? STATE.occupants.find(o => o.is_me) : null;
  const moveOpt = {
    label: `🚶 移动到「${hs.label}」`,
    onClick: () => roomControls.approach(hs.label,()=>doAction({ type: "move_position", label: hs.label, hs }),null,hs.furniture_id),
  };
  const interactive = STATE?.objects?.furniture?.find(x => hs.furniture_id ? x.id === hs.furniture_id : x.token === (hs.token || hs.id) || x.id === hs.id);
  if (act === "wardrobe" || act === "cabinet") {
    const closet = act === "wardrobe";
    const fixture=interactive||STATE.objects?.furniture?.find(f=>f.label===hs.label);
    const entries = [moveOpt, {label: (fixture?.near?"打开":"走近并打开")+(closet?"衣柜":"储物柜"),
      onClick:()=>visitFurniture(fixture,closet?openWardrobeModal:openCabinetModal)}];
    if (fixture) entries.push({label: closet ? "挂放与收纳" : "物品与家具", onClick:()=>visitFurniture(fixture,openObjects)});
    openMenu(cx, cy, entries);
    return;
  }
  if (!original && interactive) {
    const seats = (interactive.slots || []).filter(s => s.type === "seat");
    const poses=STATE.world?.furniture?.[interactive.id]?.poses||["sit"];
    const verbs={sit:"坐下",lean:"倚靠",lie:"躺下",recline:"斜靠"};
    const entries=seats.filter(s=>!s.busy).flatMap(s=>poses.map(posture=>({
      label: verbs[posture]+" · "+interactive.label+(seats.length>1?" · "+s.id:""),
      onClick:()=>roomControls.sit(interactive.id,s.id,posture),
    })));
    if(STATE.world?.actors?.user?.location?.furniture_id===interactive.id && STATE.objects.seated){
      if(pixelTrial&&viewMode==='iso'&&bedCover&&inBed(STATE.world.actors.user)){
        const on=covered(STATE.world.actors.user,true);
        entries.push({label:on?'揭被':'盖被',onClick:()=>{if(bedCover){bedCover.value=!on;renderScene(STATE)}}});
      }
      for(const posture of poses)if(posture!==STATE.world.actors.user.posture)entries.push({
        label:verbs[posture],onClick:()=>doAction({type:"object_action",action:"posture",posture})
      });
    }
    if (seats.length) {
      moveOpt.label = "走到「" + interactive.label + "」旁";
      moveOpt.onClick = () => roomControls.approach(interactive.label,()=>doAction({type:"move_position", label:interactive.label, beside:interactive.id}),null,interactive.id);
      if (interactive.near && STATE.objects.seated) entries.unshift({label:"起身", onClick:() =>
        doAction({type:"object_action",action:"stand"})});
    }
    if (!(seats.length && interactive.near && STATE.objects.seated)) entries.push(moveOpt);
    openMenu(cx, cy, [...entries, {label:"物品与家具", onClick:()=>visitFurniture(interactive,openObjects)}, {label:"更多互动", onClick:() => handleFacilityClick(hs, e, true)}]);
    return;
  }
  if (act === "piano") {
    openMenu(e.clientX, e.clientY, [
      moveOpt,
      { label: "🎹 打开音乐演奏", onClick: () => doAction({ type: "open_music" }) },
      { label: `✋ 与「${hs.label}」互动…`, onClick: () => openFacilityModal(hs) },
    ]);
  } else if (act === "bookshelf") {
    openMenu(e.clientX, e.clientY, [
      moveOpt,
      { label: "📚 打开共读 / 书库", onClick: () => doAction({ type: "open_coread" }) },
      { label: `✋ 与「${hs.label}」互动…`, onClick: () => openFacilityModal(hs) },
    ]);
  } else if (act === "desk") {
    const deskItems = (STATE && STATE.desk_items) || [];
    const deskMenu = [
      moveOpt,
      { label: "⏱ 打开专注计时器", onClick: () => doAction({ type: "open_page", page: "timer" }) },
      { label: "🤝 发起联合行动", onClick: () => doAction({ type: "open_joint" }) },
    ];
    if (deskItems.length) {
      deskMenu.push({ label: `✉️ 查看书桌上的物件（${deskItems.length}）`, onClick: () => openDeskItemsModal() });
    }
    deskMenu.push({ label: `✋ 与「${hs.label}」互动…`, onClick: () => openFacilityModal(hs) });
    openMenu(e.clientX, e.clientY, deskMenu);
  } else if (act === "board") {
    openMenu(e.clientX, e.clientY, [
      moveOpt,
      { label: "⚔ 打开合约页", onClick: () => doAction({ type: "open_page", page: "contract" }) },
      { label: `✋ 与「${hs.label}」互动…`, onClick: () => openFacilityModal(hs) },
    ]);
  } else if (act === "position") {
    const dropped = (STATE && STATE.dropped_clothing || []).filter(x => !x.object_type && (x.position || "") === hs.label);
    const menu = [moveOpt];
    if (dropped.length === 1) {
      const item = dropped[0];
      menu.push({ label: `拾起「${item.name || item.id}」`, onClick:()=>collectDrop(item)});
    } else if (dropped.length > 1) {
      menu.push({
        label: `👕 拾起衣物（${dropped.length}）`,
        children: dropped.map(item => ({
          label: `拾起「${item.name || item.id}」`,
          onClick:()=>collectDrop(item),
        })),
      });
    }
    openMenu(e.clientX, e.clientY, menu);
  } else if (["timer", "contract"].includes(act)) {
    doAction({ type: "open_page", page: act });
  } else if (act === "music") {
    doAction({ type: "open_music" });
  } else if (act === "coread") {
    doAction({ type: "open_coread" });
  } else if (act === "joint") {
    doAction({ type: "open_joint" });
  } else if (act === "door") {
    const doorPos = hs.label === "门" ? "门边" : hs.label;
    const items = [{
      label: `🚶 移动到「${doorPos}」`,
      onClick: () => roomControls.approach(hs.label,()=>doAction({ type: "move_position", label: doorPos, hs }),null,hs.furniture_id),
    }];
    const doors = (STATE && Array.isArray(STATE.doors)) ? STATE.doors : [];
    if (doors.length) {
      items.push({ separator: true });
      for (const d of doors) {
        const tags = (d.locked ? " 🔒" : "") + (d.listening ? " 👂" : "") + (d.speaking ? " 🗣️" : "");
        items.push({
          label: `${d.badge || "🚪"} ${d.name} (${d.occupants_count || 0}人)${tags}`,
          children: [
            {
              label: `🚪 进入「${d.name}」`,
              onClick: () => doAction({ type: "switch_room", room_id: d.room_id }),
            },
            {
              label: "🤜 敲门（门内可听见）",
              onClick: () => doAction({ type: "knock_door", target_room_id: d.room_id }),
            },
            {
              label: d.speaking ? "🔇 结束对着此门说话" : "🗣️ 对着此门说话（正常音量门内可听）",
              onClick: () => doAction({ type: "set_speaking_door", target_room_id: d.speaking ? "" : d.room_id }),
            },
            {
              label: d.listening
                ? "🔇 停止偷听此门"
                : (d.locked ? "👂 偷听此门（门已反锁·模糊）" : "👂 偷听此门"),
              onClick: () => doAction({ type: "set_listening_door", target_room_id: d.listening ? "" : d.room_id }),
            },
          ],
        });
      }
    }
    const curLs = STATE && STATE.listening_door;
    const curSp = STATE && STATE.speaking_door;
    if (curLs || curSp) {
      items.push({ separator: true });
      if (curLs) {
        items.push({
          label: `🔇 停止偷听「${curLs.name}」`,
          onClick: () => doAction({ type: "set_listening_door", target_room_id: "" }),
        });
      }
      if (curSp) {
        items.push({
          label: `🔇 结束对「${curSp.name}」隔门说话`,
          onClick: () => doAction({ type: "set_speaking_door", target_room_id: "" }),
        });
      }
    }
    const locked = STATE && STATE.room && STATE.room.locked_inside;
    items.push({ separator: true });
    items.push({
      label: "⚙️ 门锁与房间管理",
      children: [
        {
          label: locked ? "🔓 解除房门反锁" : "🔒 从内部反锁房门",
          onClick: () => doAction({ type: "toggle_lock" }),
        },
        { label: "🔑 管理房间钥匙与连接…", onClick: openKeysModal },
        { label: "＋ 协商新建房间…", onClick: openCreateRoomModal },
      ],
    });
    openMenu(e.clientX, e.clientY, items);
  } else {
    openMenu(e.clientX, e.clientY, [
      moveOpt,
      { label: `✋ 与「${hs.label}」互动…`, onClick: () => openFacilityModal(hs) },
    ]);
  }
}

/* 部位互动弹窗 */
async function openActorModal(actorId, actorName) {
  const res = await doAction({ type: "actor_interact_info", actor_id: actorId });
  if (!res.ok || !res.info) return;
  const info = res.info;
  const samePos = info.same_position ?? (info.user_pos === info.target_pos);
  const handBusy = (st) => ["bound", "held", "in_hand"].includes(st);
  const leftBound = handBusy(info.hands.left.state);
  const rightBound = handBusy(info.hands.right.state);
  const handsBlocked = !samePos || (leftBound && rightBound);
  let activeHand = (!samePos ? "" : (!leftBound ? "left" : (!rightBound ? "right" : "")));
  let gazeChecked = false;
  const handPart = { left: "", right: "" };
  const customPart = { left: "", right: "" };
  const actionTextFields = {};
  let customPartInput = null;
  let secretCheck = null;

  openModal(`与 ${actorName} 互动`, (body) => {
    const top = document.createElement("div");
    top.className = "row-between";
    const meta = document.createElement("div");
    meta.style.cssText = "font-size:12px;color:var(--accent);";
    meta.textContent = `位置：你在「${info.user_pos}」· 对方在「${info.target_pos}」`
      + (info.target_hands ? ` · 对方双手：${info.target_hands}` : "");
    const btns = document.createElement("div");
    btns.style.cssText = "display:flex;gap:6px;";
    if (!samePos) {
      const bMove = document.createElement("button");
      bMove.className = "btn btn-accent";
      bMove.textContent = `🚶 走到「${info.target_pos}」身旁`;
      bMove.addEventListener("click", async () => {
        closeModal();
        if(viewMode!=="plan")return roomControls.near(actorId);
        await doAction({ type: "move_near", target_pos: info.target_pos });
        openActorModal(actorId, actorName);
      });
      btns.appendChild(bMove);
    }
    if(actorId!=="user" && viewMode==="iso"){
      const call=document.createElement("button"),room_id=STATE.room.id,expected_revision=STATE.wardrobe.revision;
      call.className="btn";call.textContent="叫到身边";
      call.onclick=()=>{closeModal();doAction({type:"call_near",actor_id:actorId,room_id,expected_revision})};
      btns.style.flexWrap="wrap";
      btns.append(call);
    }
    if(STATE.moving_actors?.includes(actorId)||info.reading_trips?.length){
      const read=document.createElement("button");
      const cancel=STATE.moving_actors?.includes(actorId), revision=STATE.wardrobe.revision;
      read.className="btn";read.textContent=cancel?"停止行动":"去书架阅读";
      read.onclick=async e=>{
        const run=async choice=>{
          closeModal();
          await doAction({type:"reading_trip",actor_id:actorId,cancel,expected_revision:revision,...choice});
        };
        if(cancel)return run({});
        e.stopPropagation();closeModal();
        openMenu(e.clientX,e.clientY,info.reading_trips.map(choice=>({
          label:"《"+choice.title+"》 · "+choice.seat,onClick:()=>run(choice)
        })));
      };
      btns.append(read);
    }
    top.append(meta, btns);
    body.appendChild(top);

    // 切换当前正在安排动作的手（左手 / 右手各自独立，可同时选）
    const handRow = document.createElement("div");
    handRow.style.cssText = "display:flex;align-items:center;gap:12px;flex-wrap:wrap;";
    handRow.innerHTML = `<span class="field-label" style="margin:0;">当前设置：</span>`;
    const handDefs = [
      { id: "left", label: "左手" + handSuffix(info.hands.left.state), disabled: !samePos || leftBound },
      { id: "right", label: "右手" + handSuffix(info.hands.right.state), disabled: !samePos || rightBound },
    ];
    for (const ch of handDefs) {
      const lbl = document.createElement("label");
      lbl.className = "radio-opt" + (ch.disabled ? " disabled" : "");
      const inp = document.createElement("input");
      inp.type = "radio"; inp.name = "m_hand"; inp.value = ch.id;
      inp.disabled = ch.disabled;
      inp.checked = activeHand === ch.id;
      inp.addEventListener("change", () => {
        activeHand = ch.id;
        if (customPartInput) customPartInput.value = customPart[activeHand] || "";
        syncTable();
      });
      lbl.append(inp, document.createTextNode(ch.label));
      handRow.appendChild(lbl);
    }
    const tip = document.createElement("span");
    tip.className = "dim-tip";
    tip.textContent = "（切左手/右手各选一项，目光注视可自由多选共存）";
    handRow.appendChild(tip);
    body.appendChild(handRow);

    const summaryEl = document.createElement("div");
    summaryEl.className = "sel-summary";
    body.appendChild(summaryEl);

    if (!samePos) {
      const warn = document.createElement("div");
      warn.style.cssText = "color:var(--danger);font-size:12px;";
      warn.textContent = `你与 ${actorName} 不在同一位置，请先点击「走到「${info.target_pos}」身旁」再使用手部动作（当前仍可勾选「目光注视」）。`;
      body.appendChild(warn);
    } else if (leftBound && rightBound) {
      const warn = document.createElement("div");
      warn.style.cssText = "color:var(--danger);font-size:12px;";
      warn.textContent = "双手正被束缚，当前仅可勾选「目光注视」。";
      body.appendChild(warn);
    }

    const rowRefs = [];
    const makeRow = (p) => {
      const isGaze = p.label === "目光注视";
      const disabled = !p.allowed || (!isGaze && handsBlocked);
      const row = document.createElement("label");
      row.className = "part-row" + (disabled ? " disabled" : "");
      const left = document.createElement("span");
      left.className = "part-row-left";
      const chk = document.createElement("input");
      chk.type = "checkbox";
      chk.disabled = disabled;
      chk.addEventListener("change", () => {
        if (isGaze) {
          gazeChecked = chk.checked;
        } else if (activeHand) {
          if (chk.checked) {
            handPart[activeHand] = p.label;
          } else if (handPart[activeHand] === p.label) {
            handPart[activeHand] = "";
          }
        }
        syncTable();
      });
      const txt = document.createElement("span");
      txt.textContent = p.allowed ? p.label : `${p.label} (未解锁)`;
      left.append(chk, txt);
      const tags = document.createElement("span");
      tags.className = "part-tags";
      row.append(left, tags);
      rowRefs.push({ p, isGaze, disabled, row, chk, tags });
      return row;
    };

    const syncTable = () => {
      for (const r of rowRefs) {
        r.tags.innerHTML = "";
        let anyChecked = false;
        if (r.isGaze) {
          anyChecked = gazeChecked;
          r.chk.checked = gazeChecked;
          if (gazeChecked) {
            const tg = document.createElement("span");
            tg.className = "part-tag gaze";
            tg.textContent = "目光";
            r.tags.appendChild(tg);
          }
        } else {
          const hasL = handPart.left === r.p.label;
          const hasR = handPart.right === r.p.label;
          anyChecked = hasL || hasR;
          r.chk.checked = activeHand ? (handPart[activeHand] === r.p.label) : false;
          if (hasL) {
            const tg = document.createElement("span");
            tg.className = "part-tag";
            tg.textContent = "左手";
            r.tags.appendChild(tg);
          }
          if (hasR) {
            const tg = document.createElement("span");
            tg.className = "part-tag";
            tg.textContent = "右手";
            r.tags.appendChild(tg);
          }
        }
        r.row.className = "part-row" + (r.disabled ? " disabled" : "") + (anyChecked ? " checked" : "");
      }
      const leftPart = (info.custom_ok && customPart.left) ? customPart.left : handPart.left;
      const rightPart = (info.custom_ok && customPart.right) ? customPart.right : handPart.right;
      const lTxt = leftPart || "未选";
      const rTxt = rightPart || "未选";
      summaryEl.textContent = "";
      for (const [label, val] of [["目光：", gazeChecked ? "目光注视" : "未选"], ["左手：", lTxt], ["右手：", rTxt]]) {
        const sp = document.createElement("span");
        sp.append(document.createTextNode(label));
        const b = document.createElement("b");
        b.textContent = val;
        sp.appendChild(b);
        summaryEl.appendChild(sp);
      }
      const selected = {
        gaze: gazeChecked,
        left: !!leftPart && !leftBound,
        right: !!rightPart && !rightBound,
      };
      for (const channel of ["gaze", "left", "right"]) {
        if (actionTextFields[channel]) {
          actionTextFields[channel].container.style.display = selected[channel] ? "" : "none";
        }
      }
    };

    // 部位多选表格
    const pTitle = document.createElement("div");
    pTitle.className = "field-label";
    pTitle.textContent = "选择互动部位（多选表格：目光 + 左手 + 右手可共存）：";
    body.appendChild(pTitle);
    const grid = document.createElement("div");
    grid.className = "part-table";
    for (const p of info.parts) {
      grid.appendChild(makeRow(p));
    }
    body.appendChild(grid);

    if (info.pos_parts && info.pos_parts.length) {
      const pt = document.createElement("div");
      pt.className = "field-label";
      pt.style.color = "var(--accent)";
      pt.textContent = "基于当前位置的互动：";
      body.appendChild(pt);
      const pg = document.createElement("div");
      pg.className = "part-table";
      for (const p of info.pos_parts) {
        pg.appendChild(makeRow(p));
      }
      body.appendChild(pg);
    }

    const cRow = document.createElement("div");
    cRow.style.cssText = "display:flex;align-items:center;gap:8px;";
    const cLbl = document.createElement("span");
    cLbl.className = "dim-tip";
    cLbl.textContent = info.custom_ok ? "或为当前手自定义部位：" : "自定义部位 (未解锁)：";
    customPartInput = document.createElement("input");
    customPartInput.className = "input";
    customPartInput.style.flex = "1";
    customPartInput.disabled = !info.custom_ok || handsBlocked;
    customPartInput.addEventListener("input", () => {
      if (activeHand) customPart[activeHand] = customPartInput.value.trim();
      syncTable();
    });
    cRow.append(cLbl, customPartInput);
    body.appendChild(cRow);

    const secLbl = document.createElement("label");
    secLbl.className = "radio-opt";
    secLbl.style.color = "var(--text-dim)";
    secretCheck = document.createElement("input");
    secretCheck.type = "checkbox";
    secLbl.append(secretCheck, document.createTextNode(`隐秘进行（仅你与 ${actorName} 知晓，房间内其他人看不见）`));
    body.appendChild(secLbl);

    const textFieldsBox = document.createElement("div");
    textFieldsBox.style.cssText = "display:flex;flex-direction:column;gap:8px;";
    const textLabels = STATE.action_text_labels || {
      gaze: "目光附加发言：", left: "左手附加发言：", right: "右手附加发言：",
    };
    for (const channel of ["gaze", "left", "right"]) {
      const container = document.createElement("div");
      container.style.display = "none";
      const label = document.createElement("div");
      label.className = "field-label";
      label.textContent = textLabels[channel];
      const input = document.createElement("textarea");
      input.className = "textarea";
      actionTextFields[channel] = { container, input };
      container.append(label, input);
      textFieldsBox.appendChild(container);
    }
    body.appendChild(textFieldsBox);
    syncTable();
    const interactionPage = document.createElement("div");
    interactionPage.style.cssText = "display:flex;flex-direction:column;gap:10px;";
    while (body.firstChild) interactionPage.appendChild(body.firstChild);
    const tabs = document.createElement("div");
    tabs.style.cssText = "display:flex;gap:6px;";
    const interactionTab = document.createElement("button");
    interactionTab.className = "btn btn-accent";
    interactionTab.textContent = "互动";
    const clothingTab = document.createElement("button");
    clothingTab.className = "btn";
    const wardrobeLabels = info.wardrobe_labels || {};
    interactionTab.textContent = wardrobeLabels.interaction || "互动";
    clothingTab.textContent = wardrobeLabels.clothing || "服饰";
    const clothingPage = document.createElement("div");
    clothingPage.style.cssText = "display:none;flex-direction:column;gap:10px;";
    if (info.same_position && (info.available_clothing || []).length) {
      const wearRow = document.createElement("div");
      wearRow.style.cssText = "display:flex;gap:6px;align-items:center;";
      const clothingSelect = document.createElement("select");
      clothingSelect.className = "select";
      for (const item of info.available_clothing) {
        if (info.outfit && Object.values(info.outfit).some(items => items.some(worn => worn.id === item.id))) continue;
        const option = document.createElement("option");
        option.value = item.id; option.textContent = item.name;
        clothingSelect.appendChild(option);
      }
      if (clothingSelect.options.length) {
        const wearButton = document.createElement("button");
        wearButton.className = "btn btn-accent";
        wearButton.textContent = wardrobeLabels.wear || "穿上";
        wearButton.addEventListener("click", async () => {
          const result = await doAction({ type: "clothing_action", target_id: actorId,
            item_id: clothingSelect.value, action: "wear" });
          if (result.ok) { closeModal(); openActorModal(actorId, actorName); }
        });
        wearRow.append(clothingSelect, wearButton);
        clothingPage.appendChild(wearRow);
      }
    }
    const outfit = info.outfit || {};
    const visibleIds = new Set(info.visible_item_ids || []);
    const clothingHandAvailable = (side) => {
      const h = info.hands[side] || {};
      if (!info.same_position || ["bound", "held", "holding", "in_hand"].includes(h.state)) return false;
      return h.state !== "used" || /^(调整衣物|整理|拾起|放下|穿上|脱下|从衣柜取出|放入衣柜)/.test(h.note || "");
    };
    for (const part of (info.wear_parts || [])) {
      const items = (outfit[part.id] || []).filter(item => actorId === "user" || visibleIds.has(item.id));
      if (!items.length) continue;
      const section = document.createElement("div");
      section.className = "field-label";
      section.textContent = `${part.label}：${items.map(item => item.name + (item.modifiers && item.modifiers.length ? `（${item.modifiers.join("、")}）` : "")).join("、")}`;
      clothingPage.appendChild(section);
      for (const item of items) {
        const row = document.createElement("div");
        row.style.cssText = "display:flex;gap:6px;align-items:center;flex-wrap:wrap;";
        const label = document.createElement("span");
        label.textContent = item.name;
        label.style.flex = "1";
        const input = document.createElement("input");
        input.className = "input";
        input.placeholder = wardrobeLabels.modifier || "修饰词";
        input.style.width = "120px";
        const hand = document.createElement("select");
        hand.className = "input";
        hand.style.width = "85px";
        for (const [id, name] of [["left", "左手"], ["right", "右手"]]) {
          const option = document.createElement("option"); option.value = id; option.textContent = name;
           option.disabled = !clothingHandAvailable(id);
          hand.appendChild(option);
        }
         const firstHand = ["left", "right"].find(clothingHandAvailable);
         hand.value = firstHand || "left";
        const submit = async (operation) => {
           if (!clothingHandAvailable(hand.value)) { showToast(wardrobeLabels.hand_unavailable || "这只手当前无法行动。", true); return; }
          const result = await doAction({ type: "wardrobe_modifier", target_id: actorId, item_id: item.id,
            operation, modifier: input.value.trim(), hand: hand.value });
          if (result.ok) { closeModal(); openActorModal(actorId, actorName); }
        };
        for (const [text, operation] of [[wardrobeLabels.add || "新增", "add"], [wardrobeLabels.remove || "删除", "remove"]]) {
          const button = document.createElement("button"); button.className = "btn"; button.textContent = text;
          button.addEventListener("click", () => submit(operation)); row.appendChild(button);
        }
        row.prepend(label, input, hand);
        if (info.same_position) {
           for (const [coverage, text] of [["C", wardrobeLabels.set_c || "遮盖性 C"], ["N", wardrobeLabels.set_n || "非遮盖性 N"]]) {
             const coverageButton = document.createElement("button"); coverageButton.className = "btn";
             coverageButton.textContent = text;
             coverageButton.disabled = item.coverage === coverage;
             coverageButton.addEventListener("click", async () => {
               if (!clothingHandAvailable(hand.value)) { showToast(wardrobeLabels.hand_unavailable || "这只手当前无法行动。", true); return; }
               const result = await doAction({ type: "wardrobe_coverage", target_id: actorId,
                 item_id: item.id, coverage, hand: hand.value });
               if (result.ok) { closeModal(); openActorModal(actorId, actorName); }
             });
             row.appendChild(coverageButton);
           }
          const more = document.createElement("details");
          const title = document.createElement("summary");
          title.textContent = "更多";
          more.appendChild(title);
          for (const control of [...row.children]) if (control !== label) more.appendChild(control);
          if (item.closure) {
            const toggle = document.createElement("button");
            toggle.className = "btn";
            toggle.textContent = item.closure === "open" ? "扣好" : "敞开";
            toggle.onclick = async () => {
              const r = await doAction({type: "clothing_action", target_id: actorId, item_id: item.id,
                                        action: item.closure === "open" ? "close" : "open"});
              if (r.ok) { closeModal(); openActorModal(actorId, actorName); }
            };
            row.appendChild(toggle);
          }
          const takeOff = document.createElement("button"); takeOff.className = "btn";
          takeOff.textContent = wardrobeLabels.take_off || "Take off";
          takeOff.addEventListener("click", async () => {
            const result = await doAction({ type: "clothing_action", target_id: actorId, item_id: item.id, action: "remove", hand: more.open ? hand.value : "" });
            if (result.ok) { closeModal(); openActorModal(actorId, actorName); }
          });
          row.append(takeOff, more);
        }
        clothingPage.appendChild(row);
      }
    }
    const setPage = (clothing) => {
      interactionPage.style.display = clothing ? "none" : "flex";
      clothingPage.style.display = clothing ? "flex" : "none";
      interactionTab.className = clothing ? "btn" : "btn btn-accent";
      clothingTab.className = clothing ? "btn btn-accent" : "btn";
      const joinButton = document.querySelector("#modalFtr button.btn-accent");
      if (joinButton) joinButton.style.display = clothing ? "none" : "";
    };
    interactionTab.addEventListener("click", () => setPage(false));
    clothingTab.addEventListener("click", () => setPage(true));
    tabs.append(interactionTab, clothingTab);
    body.append(tabs, interactionPage, clothingPage);
  }, [
    { label: "取消", onClick: closeModal },
    {
      label: "加入待发动作", accent: true,
      onClick: async () => {
        const secret = !!secretCheck.checked;
        const leftPart = (info.custom_ok && customPart.left) ? customPart.left : handPart.left;
        const rightPart = (info.custom_ok && customPart.right) ? customPart.right : handPart.right;
        const actions = [];
        if (gazeChecked) {
          actions.push({
            hand: "gaze", target_id: actorId, target_name: actorName,
            part: "目光注视", text: actionTextFields.gaze.input.value.trim(), secret,
          });
        }
        if (leftPart && !leftBound) {
          actions.push({
            hand: "left", target_id: actorId, target_name: actorName,
            part: leftPart, text: actionTextFields.left.input.value.trim(), secret,
          });
        }
        if (rightPart && !rightBound) {
          actions.push({
            hand: "right", target_id: actorId, target_name: actorName,
            part: rightPart, text: actionTextFields.right.input.value.trim(), secret,
          });
        }
        if (!actions.length) {
          showToast("请至少勾选一项互动（目光 / 左手 / 右手）。", true);
          return;
        }
        const r = await doAction({ type: "queue_actions", actions });
        if (r.ok) closeModal();
      },
    },
  ]);
}

/* 自定义设施互动弹窗（支持多选左手 / 右手） */
function openFacilityModal(hs) {
  const hands = STATE ? STATE.hands : { left: { state: "free" }, right: { state: "free" } };
  const handBusy = (st) => ["bound", "held", "in_hand"].includes(st);
  const leftBound = handBusy(hands.left.state);
  const rightBound = handBusy(hands.right.state);
  const checkedHands = { left: !leftBound, right: false };
  if (leftBound && !rightBound) checkedHands.right = true;
  const actionTextFields = {};

  openModal(`互动设施：${hs.label}`, (body) => {
    if (hs.desc) {
      const desc = document.createElement("div");
      desc.className = "dim-tip";
      desc.textContent = hs.desc;
      body.appendChild(desc);
    }
    const hTitle = document.createElement("div");
    hTitle.className = "field-label";
    hTitle.textContent = "选择使用的手（可多选，同时用左手和右手）：";
    body.appendChild(hTitle);

    const grid = document.createElement("div");
    grid.className = "part-table";
    const channels = [
      { id: "left", label: "左手" + handSuffix(hands.left.state), disabled: leftBound },
      { id: "right", label: "右手" + handSuffix(hands.right.state), disabled: rightBound },
    ];
    for (const ch of channels) {
      const row = document.createElement("label");
      row.className = "part-row" + (ch.disabled ? " disabled" : "") + (checkedHands[ch.id] ? " checked" : "");
      const left = document.createElement("span");
      left.className = "part-row-left";
      const inp = document.createElement("input");
      inp.type = "checkbox";
      inp.disabled = ch.disabled;
      inp.checked = checkedHands[ch.id];
      inp.addEventListener("change", () => {
        checkedHands[ch.id] = inp.checked;
        row.className = "part-row" + (ch.disabled ? " disabled" : "") + (inp.checked ? " checked" : "");
        updateActionTextVisibility();
      });
      left.append(inp, document.createTextNode(ch.label));
      row.appendChild(left);
      grid.appendChild(row);
    }
    body.appendChild(grid);

    const updateActionTextVisibility = () => {
      for (const side of ["left", "right"]) {
        if (actionTextFields[side]) {
          actionTextFields[side].container.style.display = checkedHands[side] ? "" : "none";
        }
      }
    };
    const textFieldsBox = document.createElement("div");
    textFieldsBox.style.cssText = "display:flex;flex-direction:column;gap:8px;";
    const textLabels = STATE.action_text_labels || {
      left: "左手附加发言：", right: "右手附加发言：",
    };
    for (const side of ["left", "right"]) {
      const container = document.createElement("div");
      const label = document.createElement("div");
      label.className = "field-label";
      label.textContent = textLabels[side];
      const input = document.createElement("textarea");
      input.className = "textarea";
      actionTextFields[side] = { container, input };
      container.append(label, input);
      textFieldsBox.appendChild(container);
    }
    body.appendChild(textFieldsBox);
    updateActionTextVisibility();
  }, [
    { label: "取消", onClick: closeModal },
    {
      label: "加入待发动作", accent: true, disabled: leftBound && rightBound,
      onClick: async () => {
        const actions = [];
        for (const side of ["left", "right"]) {
          if (checkedHands[side] && !handBusy(hands[side].state)) {
            actions.push({
              hand: side,
              target_id: hs.id,
              target_name: hs.label,
              part: "设施",
              text: actionTextFields[side].input.value.trim(),
              secret: false,
              is_facility: true,
            });
          }
        }
        if (!actions.length) {
          showToast("请至少勾选一只手。", true);
          return;
        }
        const r = await doAction({ type: "queue_actions", actions });
        if (r.ok) closeModal();
      },
    },
  ]);
}

/* 钥匙管理弹窗 */
function openKeysModal() {
  if (!STATE) return;
  openModal("🔑 钥匙与门禁管理", (body) => {
    const tip = document.createElement("div");
    tip.className = "dim-tip";
    tip.textContent = "每个人默认拥有自己房间的钥匙，公共空间无需钥匙。你可以把手里拥有的钥匙分发给其他人；门从内部反锁后即使有钥匙也打不开。";
    body.appendChild(tip);

    if (STATE.shareable_rooms.length && STATE.personas.length) {
      const box = document.createElement("div");
      box.className = "card-box";
      box.innerHTML = `<div class="field-label">分发我持有的钥匙</div>`;
      const row = document.createElement("div");
      row.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;";
      const selR = document.createElement("select");
      selR.className = "select";
      for (const r of STATE.shareable_rooms) {
        const o = document.createElement("option");
        o.value = r.id; o.textContent = r.name;
        selR.appendChild(o);
      }
      const selP = document.createElement("select");
      selP.className = "select";
      for (const p of STATE.personas) {
        const o = document.createElement("option");
        o.value = p.id; o.textContent = p.name;
        selP.appendChild(o);
      }
      const btn = document.createElement("button");
      btn.className = "btn btn-accent";
      btn.textContent = "分发";
      btn.addEventListener("click", async () => {
        const r = await doAction({ type: "grant_key", room_id: selR.value, to_id: selP.value });
        if (r.ok) closeModal();
      });
      row.append(selR, document.createTextNode("分给"), selP, btn);
      box.appendChild(row);
      body.appendChild(box);
    }

    const title = document.createElement("div");
    title.className = "field-label";
    title.textContent = "房间门禁与当前位置总览：";
    body.appendChild(title);
    for (const r of STATE.rooms_overview) {
      const line = document.createElement("div");
      line.className = "dim-tip";
      line.style.lineHeight = "1.5";
      line.textContent = r;
      body.appendChild(line);
    }

    const delTitle = document.createElement("div");
    delTitle.className = "field-label";
    delTitle.textContent = "删除房间（只有自建房间能删；断开的子房间会自动清理）：";
    body.appendChild(delTitle);
    for (const r of (STATE.rooms || []).filter(x => x.deletable)) {
      const row = document.createElement("div");
      row.className = "row-between";
      row.style.cssText = "gap:8px;margin-bottom:4px;";
      const nameEl = document.createElement("span");
      nameEl.textContent = r.name;
      const del = document.createElement("button");
      del.className = "btn";
      del.textContent = "删除";
      del.addEventListener("click", () => {
        confirmModal("删除房间", `确定删除「${r.name}」？里面的人会回到公共客厅。`, async () => {
          await doAction({ type: "delete_room", room_id: r.id });
        });
      });
      row.append(nameEl, del);
      body.appendChild(row);
    }
    const newBtn = document.createElement("button");
    newBtn.className = "btn";
    newBtn.textContent = "＋ 协商新建房间…";
    newBtn.addEventListener("click", () => { closeModal(); openCreateRoomModal(); });
    body.appendChild(newBtn);
  }, [{ label: "关闭", onClick: closeModal }]);
}

function furnitureOption(box, cost){
  const label=document.createElement('label');label.className='radio-opt';
  box.type='checkbox';box.checked=false;
  label.append(box,'生成家具动画（'+cost+'）');
  return label;
}
function showRenovationPreview(preview) {
  const animate=document.createElement('input');
  const decide = async type => {
    closeModal();
    await doAction({type, id:preview.id, animate:type==='apply_renovation' && animate.checked});
  };
  openModal(preview.local ? "添置预览 · 保留原有家具" : "整屋装修预览", body => {
    const diff = document.createElement("div");
    diff.textContent = Object.entries(preview.changes).filter(([,xs]) => xs.length)
      .map(([key,xs]) => key + "：" + xs.join("、")).join("  ·  ") || "家具无变化";
    const note = document.createElement("div");
    note.textContent = preview.note;
    const box = document.createElement("div");
    box.className = "scene-stage is-preview";
    box.style.cssText = "width:100%;height:min(44vh,380px);flex:none;pointer-events:none";
    const controls = document.createElement("div");
    controls.style.cssText = "display:flex;gap:8px";
    let before=false, mode="iso";
    const draw = () => {
      const state = {...STATE, furniture_art:null, layout:before ? STATE.layout : preview.layout,
        occupants:[], dropped_clothing:[], hotspots:[]};
      window.RoomScene.render(box, state, {mode, light:"day"});
    };
    for (const [label, fn] of [["原房间",()=>before=true],["装修后",()=>before=false],
                               ["等距图",()=>mode="iso"],["平面图",()=>mode="plan"]]) {
      const btn=document.createElement("button");
      btn.className="btn"; btn.textContent=label; btn.onclick=()=>{fn();draw();};
      controls.append(btn);
    }
    body.append(diff,controls,box,note);
    if(preview.sheets)body.append(furnitureOption(animate,`应用后消耗 ${preview.sheets} 张生图额度`));
    draw();
  }, [{label:"放弃方案",onClick:()=>decide("discard_renovation")},
      {label:"应用装修",accent:true,onClick:()=>decide("apply_renovation")}]);
}

function openRenovateModal() {
  if (STATE?.renovation) return showRenovationPreview(STATE.renovation);
  if (STATE && STATE.generating_map) { showToast("正在生成地图，请稍候…"); return; }
  let txt = null;
  const whole = document.createElement("input"); whole.type="checkbox";
  openModal("装修当前房间", (body) => {
    const tip = document.createElement("div"); tip.className = "dim-tip";
    tip.textContent = "添置家具时保留原布局，预览后再应用。";
    body.appendChild(tip);
    const lab = document.createElement("div"); lab.className = "field-label"; lab.textContent = "装修要求：";
    txt = document.createElement("textarea"); txt.className = "textarea";
    const scope=document.createElement("label"); scope.append(whole," 允许整屋重新布置");
    body.append(lab, txt, scope); setTimeout(() => txt.focus(), 30);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "生成预览", accent: true, onClick: async () => {
      const desc = (txt.value || "").trim();
      if (!desc) { showToast("请先输入装修要求", true); return; }
      const r = await doAction({ type: "renovate_room", desc, whole:whole.checked });
      if (r.ok) closeModal();
    } },
  ]);
}

/* 协商建房弹窗 */
function openCreateRoomModal() {
  if (STATE && STATE.generating_map) {
    showToast("正在生成地图，请稍候…");
    return;
  }
  let inpTheme = null, txtDesc = null, chkPub = null;
  const animate=document.createElement('input');
  const size = document.createElement('select');
  size.className = 'input';
  size.setAttribute('aria-label', '房间尺寸');
  for (const [label, m] of [['紧凑',4], ['标准',5.2], ['宽敞',7.8], ['大厅',10.4]]) {
    size.add(new Option(label + ' · ' + m + ' × ' + m + ' 米', String(m)));
  }
  size.value = '5.2';
  openModal("协商新建房间", (body) => {
    const tip = document.createElement("div");
    tip.className = "dim-tip";
    tip.textContent = "输入你想和 AI 协商的主题与场景细节，AI 会为你布置一间可交互的空间房间。";
    body.appendChild(tip);

    const l1 = document.createElement("div");
    l1.className = "field-label";
    l1.textContent = "房间主题（如：深夜天文台、雨夜旧书店）：";
    inpTheme = document.createElement("input");
    inpTheme.className = "input";
    const sizeLabel = document.createElement('div');
    sizeLabel.className = 'field-label';
    sizeLabel.textContent = '房间尺寸：';
    body.append(l1, inpTheme, sizeLabel, size);

    const l2 = document.createElement("div");
    l2.className = "field-label";
    l2.textContent = "场景设定与想要包含的设施：";
    txtDesc = document.createElement("textarea");
    txtDesc.className = "textarea";
    body.append(l2, txtDesc);

    const pubLbl = document.createElement("label");
    pubLbl.className = "radio-opt";
    chkPub = document.createElement("input");
    chkPub.type = "checkbox";
    pubLbl.append(chkPub, document.createTextNode("设为公共空间（所有人无需钥匙皆可进入；否则默认归创建者持有钥匙）"));
    body.append(pubLbl,furnitureOption(animate,'每 4 款合用 1 张生图额度，不足 4 款按 1 张计，最多 10 张，同款复用'));
    setTimeout(() => inpTheme.focus(), 30);
  }, [
    { label: "取消", onClick: closeModal },
    {
      label: "由 AI 生成房间", accent: true,
      onClick: async () => {
        const theme = inpTheme.value.trim();
        if (!theme) { showToast("请先输入房间主题", true); return; }
        const r = await doAction({
          type: "create_room",
          theme,
          room_m: Number(size.value),
          desc: txtDesc.value.trim(),
          is_public: !!chkPub.checked,
          animate: animate.checked,
        });
        if (r.ok) closeModal();
      },
    },
  ]);
}

/* 顶栏与基础控件事件（管理菜单 / 日志更多菜单收起） */
function closeRoomMenus() {
  for (const [bId, mId] of [["btnRoomManage", "roomManageMenu"], ["btnLogMore", "logMoreMenu"]]) {
    const m = document.getElementById(mId);
    if (m) m.classList.remove("open");
  }
}
for (const [bId, mId] of [["btnRoomManage", "roomManageMenu"], ["btnLogMore", "logMoreMenu"]]) {
  const b = document.getElementById(bId), m = document.getElementById(mId);
  if (b && m) {
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !m.classList.contains("open");
      closeRoomMenus();
      if (willOpen) m.classList.add("open");
    });
    m.addEventListener("click", (e) => { if (e.target && e.target.closest("button")) closeRoomMenus(); });
  }
}
document.addEventListener("click", closeRoomMenus);
function confirmModal(title, message, onConfirm) {
  openModal(title, (body) => {
    const p = document.createElement("div");
    p.style.cssText = "font-size:13px;line-height:1.55;color:var(--text);padding:4px 0;";
    p.textContent = message;
    body.appendChild(p);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "确定", accent: true, onClick: async () => { closeModal(); if (typeof onConfirm === "function") await onConfirm(); } },
  ]);
}
function promptModal(title, labelText, initial, onOk) {
  let inp = null;
  openModal(title, (body) => {
    const l = document.createElement("div"); l.className = "field-label"; l.textContent = labelText;
    inp = document.createElement("input"); inp.className = "input"; inp.value = initial || "";
    body.append(l, inp);
    setTimeout(() => inp.focus(), 30);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "确定", accent: true, onClick: async () => { const v = inp ? inp.value.trim() : ""; closeModal(); if (v && typeof onOk === "function") await onOk(v); } },
  ]);
}

document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeRoomMenus(); });
document.getElementById("btnBack").addEventListener("click", () => doAction({ type: "back" }));
document.getElementById("roomSelect").addEventListener("click", e => e.stopPropagation());
document.getElementById("roomSelect").addEventListener("change", (e) => {
  closeRoomMenus();
  doAction({ type: "switch_room", room_id: e.target.value });
});
// 只铺满 OIT 客户区。复用外壳的临时沉浸模式，不请求系统全屏或改写导航设置。
const expandView = document.getElementById("btnExpandView");
function setExpanded(expanded) {
  if (document.body.classList.contains("scene-expanded") === expanded) return;
  document.body.classList.toggle("scene-expanded", expanded);
  expandView.setAttribute("aria-pressed", String(expanded));
  expandView.title = expanded ? "还原视图 (Esc)" : "放大视图";
  expandView.setAttribute("aria-label", expandView.title);
  if (parent !== window) parent.postMessage({type:"room_focus", active:expanded}, "*");
  if (!expanded) roomControls.stop();
  document.getElementById("sceneStage").focus({preventScroll:true});
}
expandView.onclick = () => setExpanded(!document.body.classList.contains("scene-expanded"));
document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || e.isComposing || !document.body.classList.contains("scene-expanded")) return;
  if (document.querySelector("#modalMask.open,#ctxMenu.open,.hdr-popover.open")) return;
  e.preventDefault();
  e.stopPropagation();
  setExpanded(false);
}, true);
window.addEventListener("message", e => {
  if (e.source === parent && e.data?.type === "room_restore") setExpanded(false);
});
window.addEventListener("pagehide", () => setExpanded(false));

async function chooseViewMode(mode) {
  closeRoomMenus();
  await roomControls.settle();
  rememberViewMode(mode);
  if (STATE) renderScene(STATE);
  document.getElementById("sceneStage").focus({preventScroll:true});
}
document.getElementById("btnViewMode").addEventListener("click", e => e.stopPropagation());
document.getElementById("btnViewMode").addEventListener("change", e => chooseViewMode(e.target.value));
// 镜头按钮不抢画布焦点；否则按下鼠标时 blur 会提前取消正在执行的路线。
for(const id of ['btnRotate','btnCamera'])document.getElementById(id).addEventListener('pointerdown',e=>{
  if(e.button===0 && document.activeElement===document.getElementById('sceneStage'))e.preventDefault();
});
document.getElementById("btnRotate").onclick=()=>{
  if(!STATE||viewMode!=="iso")return;
  roomControls.rotate();
  cameraQuarter=(cameraQuarter+1)%4;
  renderScene(STATE);
  closeRoomMenus();
  document.getElementById("sceneStage").focus({preventScroll:true});
};
document.getElementById("btnLocalPov").onclick=async()=>{
  if(!STATE)return;
  closeRoomMenus();
  const rid=STATE.room.id;
  const pane=document.createElement("div");
  pane.textContent="正在绘制…";
  openModal("预览构图",pane,[{label:"返回",onClick:closeModal}]);
  const data=await doAction({type:"local_pov",room_id:rid,...snapshotFraming()});
  if(!pane.isConnected)return;
  if(!data.ok||!data.png||STATE?.room?.id!==data.room_id){
    pane.textContent="当前视角暂不可用";return;
  }
  const img=new Image();
  img.alt="第一人称空间预览";
  img.style.cssText="display:block;width:100%;max-height:65vh;object-fit:contain";
  img.src="data:image/png;base64,"+data.png;
  pane.replaceChildren(img);
};
let trialPersona='claudia';
document.getElementById("btnPixel").addEventListener("click",()=>{
  closeRoomMenus();
  let walking=false;
  openModal("常服试装",body=>{
    const who=document.createElement("select"), face=document.createElement("select");
    for(const name of ["Claudia","Charlotte","Gemina"])who.add(new Option(name,name.toLowerCase()));
    for(const [key,name] of Object.entries({neutral:"自然",smile:"微笑",focus:"专注",frown:"皱眉",sleep:"闭眼"}))
      face.add(new Option(name,key));
    who.id='pixelTrialWho';who.className=face.className="btn";
    who.value=trialPersona;
    who.onchange=face.onchange=()=>{trialPersona=who.value;draw()};
    const row=document.createElement("div"), toggle=document.createElement("button");
    row.style.cssText="display:grid;grid-template-columns:repeat(4,1fr);background:#202e44;border-radius:12px;margin-bottom:12px";
    toggle.className="btn";
    function draw(){
      toggle.textContent=walking?"切换待机":"切换行走";
      row.replaceChildren();
      for(const dir of RoomPixel.directions){
        const img=document.createElement("img");
        img.style.cssText="width:100%;max-width:116px;justify-self:center;image-rendering:pixelated";
        img.alt=dir;
        row.append(img);
        RoomPixel.play(img,dir,walking,who.value,[],{expression:face.value});
      }
    }
    toggle.onclick=()=>{walking=!walking;draw()};
    body.append(row,who,face,toggle);
    draw();
  },[{label:"关闭",onClick:closeModal},{label:pixelTrial?"切换为原立牌":"切换为像素人物",accent:true,onClick:()=>{
    pixelTrial=!pixelTrial;
    try{localStorage.setItem('oitRoomActorStyle',pixelTrial?'pixel':'standee');}catch{}
    closeModal();
    if(pixelTrial && viewMode==="plan")chooseViewMode("iso");
    else if(STATE)renderScene(STATE);
  }}]);
});
document.getElementById("btnRenovate").addEventListener("click", openRenovateModal);
document.getElementById("btnCreate").addEventListener("click", openCreateRoomModal);

/* 左下角生成场景设置面板 + 立牌弹窗 + 左侧立绘栏拖动缩放 */
let snapPanelOpen = false;
// 草稿只留在当前页面内。普通生成和全新重绘互不覆盖。
const snapshotDrafts = new Map();
let draftRoom = null;
function roomDraft(id) {
  if (!snapshotDrafts.has(id)) snapshotDrafts.set(id, {note: "", ignore: false, fresh: ""});
  return snapshotDrafts.get(id);
}
function syncSnapshotDraft(roomId, result) {
  const note = document.getElementById("snapNote");
  const ignore = document.getElementById("snapIgnoreHist");
  if (draftRoom !== null) {
    Object.assign(roomDraft(draftRoom), {note: note.value, ignore: ignore.checked});
  }
  draftRoom = roomId;
  if (result && result.draft_id) {
    for (const draft of snapshotDrafts.values()) {
      if (draft.pending === result.draft_id) {
        if (draft.note === draft.sent && draft.ignore === draft.sentIgnore) {
          draft.note = "";
          draft.ignore = false;
        }
        delete draft.pending;
        delete draft.sent;
      }
      if (draft.freshId === result.draft_id) {
        draft.fresh = "";
        delete draft.freshId;
      }
    }
  }
  const current = roomDraft(roomId);
  if (note.value !== current.note) note.value = current.note;
  ignore.checked = current.ignore;
}
function syncSnapshotSize(quality) {
  const size = document.getElementById("snapSize");
  document.getElementById("snapSizeLabel").textContent = quality ? "画质" : "分辨率";
  size.options[0].textContent = quality ? "标准" : "1K";
  size.options[1].textContent = quality ? "高清" : "2K";
}
function fillSnapshotFormats(select, size, value) {
  const options = STATE.snapshot.formats[size];
  select.replaceChildren();
  for (const option of options) {
    const el = document.createElement("option");
    el.value = option.value;
    el.textContent = option.label;
    el.selected = option.value === value;
    select.appendChild(el);
  }
}
function syncSnapshotUI() {
  const result = STATE.snapshot.result;
  syncSnapshotDraft(STATE.room.id, result);
  syncSnapshotSize(STATE.snapshot.quality_mode);
  const portrait = STATE.portrait || {};
  document.getElementById("btnSnapshotResult").hidden = !result || (portrait.visible && portrait.file === result.file);
  const snap = (STATE && STATE.snapshot) || {};
  const btn = document.getElementById("btnSnapshot");
  const stdBtn = document.getElementById("btnGenStandee");
  const shoot = document.getElementById("btnSnapShoot");
  if (btn) {
    btn.disabled = !!snap.busy;
    btn.textContent = snap.busy ? "生成中…" : "生成场景";
  }
  if (stdBtn) {
    stdBtn.disabled = !!snap.standee_busy;
    stdBtn.textContent = snap.standee_busy ? "立牌中…" : "生成立牌";
  }
  if (shoot) shoot.disabled = !!snap.busy;
  if (!snapPanelOpen) {
    const aSel = document.getElementById("snapAspect");
    const sSel = document.getElementById("snapSize");
    if (aSel && snap.aspect_ratio) fillSnapshotFormats(aSel, snap.image_size, snap.aspect_ratio);
    if (sSel && snap.image_size) sSel.value = snap.image_size;
  }
}
function setSnapPanel(open) {
  snapPanelOpen = !!open;
  const panel = document.getElementById("snapPanel");
  if (panel) panel.classList.toggle("open", snapPanelOpen);
  if (snapPanelOpen && STATE && STATE.snapshot) {
    const aSel = document.getElementById("snapAspect");
    const sSel = document.getElementById("snapSize");
    const vSel = document.getElementById("snapView");
    const [pose, ...direction] = (STATE.snapshot.view_mode || "auto").split(":");
    const look = direction.join(":");
    const pSel = document.getElementById("snapPose");
    const names = {sit:"坐姿", lie:"躺姿", lean:"倚靠", recline:"半躺"};
    const poses = STATE.snapshot.poses || [];
    document.getElementById("snapPoseRow").hidden = poses.length < 2;
    pSel.replaceChildren(...poses.map(p => new Option(names[p],p)));
    if (poses.includes(pose)) pSel.value = pose;
    while (vSel.options.length > 5) vSel.remove(5);
    for (const a of STATE.occupants || []) if (!a.is_me) vSel.add(new Option("看向"+a.name, "actor/"+a.id));
    for (const it of STATE.layout.items) if (it.kind !== "wall") vSel.add(new Option("看向"+it.label, "item/"+it.label));
    for (const d of STATE.dropped_clothing || []) vSel.add(new Option("看向"+d.name, "drop/"+d.id));
    vSel.value = look || "auto";
    if (!vSel.value) vSel.value = "auto";
    fillSnapshotFormats(aSel, STATE.snapshot.image_size, STATE.snapshot.aspect_ratio);
    if (sSel && STATE.snapshot.image_size) sSel.value = STATE.snapshot.image_size;
  }
}
function openPortraitZoom() {
  showSnapshotImage(lastPortraitUrl);
}
document.getElementById("btnSnapshotResult").addEventListener("click", () => {
  const result = STATE.snapshot.result;
  if (result) showSnapshotImage(apiUrl(result.path + encodeURIComponent(result.file)));
});
function showSnapshotImage(url) {
  if (!url) return;
  openModal("第一人称场景立绘", (body) => {
    const im = document.createElement("img");
    im.src = url;
    im.style.cssText = "max-width:100%;max-height:74vh;display:block;margin:0 auto;border-radius:8px;";
    body.appendChild(im);
  }, [{ label: "关闭", onClick: closeModal }]);
}
async function standeeReference(file) {
  if (!file) return "";
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 16 * 1024 * 1024)
    throw new Error("请选择 16 MB 以内的 PNG、JPEG 或 WebP 图片");
  const img = await createImageBitmap(file);
  try {
    const scale = Math.min(1, 896 / Math.max(img.width, img.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.width * scale));
    canvas.height = Math.max(1, Math.round(img.height * scale));
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png");
  } finally { img.close(); }
}
function openGenerateStandeeModal() {
  const occs = (STATE && STATE.occupants) || [];
  const targets = [...occs.filter(o => !o.is_me), ...occs.filter(o => o.is_me)];
  if (!targets.length) {
    showToast("当前房间没有可生成立牌的角色", true);
    return;
  }
  let selEl = null, noteEl = null, igEl = null, fileEl = null, submitting = false;
  openModal("生成角色场景立牌", (body) => {
    const tip = document.createElement("div");
    tip.className = "dim-tip";
    tip.style.marginBottom = "8px";
    const useRefs = !!STATE.snapshot.standee_refs;

    const row = document.createElement("div");
    row.style.cssText = "display:flex;align-items:center;gap:8px;margin-bottom:8px;";
    const lbl = document.createElement("span"); lbl.textContent = "目标对象：";
    selEl = document.createElement("select"); selEl.className = "select"; selEl.style.flex = "1";
    for (const o of targets) {
      const opt = document.createElement("option");
      opt.value = o.id;
      opt.textContent = `${o.name}（${o.position || "房间中央"}${o.activity ? " · " + o.activity : ""}）`;
      selEl.appendChild(opt);
    }
    row.append(lbl, selEl);
    body.appendChild(row);
    fileEl = document.createElement("input");
    fileEl.type = "file"; fileEl.accept = "image/png,image/jpeg,image/webp";
    fileEl.className = "input"; fileEl.hidden = !useRefs;
    const update = () => {
      fileEl.value = "";
      const self = selEl.value === "user";
      tip.textContent = (self ? "我 · 白色哑光塑料小人，保留当前衣物颜色。" : "人设 · 白色哑光塑料小人，无五官，保留发型、发色和当前穿搭。") +
        (useRefs ? (self ? "可选一张材质样图。" : "可选一张人物参考图替代图库。") + "选图仅发送给本次生图模型，不加入图库。" : "当前模型仅支持文字提示。");
    };
    selEl.addEventListener("change", update);
    update();
    body.append(tip, fileEl);
    noteEl = document.createElement("input");
    noteEl.type = "text"; noteEl.className = "entry"; noteEl.style.minHeight = "34px";
    noteEl.placeholder = "可选补充姿态细节（留空 OIT 会按位置自动推断角度）…";
    body.appendChild(noteEl);

    const igRow = document.createElement("label");
    igRow.style.cssText = "display:inline-flex;align-items:center;gap:6px;margin-top:8px;font-size:12px;color:var(--text-dim);";
    igEl = document.createElement("input"); igEl.type = "checkbox";
    igRow.append(igEl, document.createTextNode("忽略灯效历史立牌，全新绘制"));
    body.appendChild(igRow);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "生成立牌", accent: true, onClick: async () => {
      if (!selEl || !selEl.value || submitting) return;
      const target_id = selEl.value;
      const extra_note = noteEl.value.trim();
      const ignore_history = igEl.checked;
      const diagram_key = STATE.snapshot.diagram_key;
      const roomId = STATE.room.id;
      submitting = true;
      try {
        const file = fileEl.files[0];
        const reference_png = await standeeReference(file);
        const room_layout_png = await captureRoomDiagramPng();
        if (!selEl.isConnected || !document.getElementById("modalMask").classList.contains("open") ||
            selEl.value !== target_id || fileEl.files[0] !== file || !STATE || STATE.room.id !== roomId) return;
        closeModal();
        await doAction({type:"generate_standee", target_id, extra_note, ignore_history,
                        diagram_key, room_layout_png, reference_png});
      } catch (err) {
        showToast(err.message || "参考图读取失败", true);
      } finally { submitting = false; }
    }},
  ]);
}
document.getElementById("btnSnapshot").addEventListener("click", () => {
  if (STATE && STATE.snapshot && STATE.snapshot.busy) return;
  setSnapPanel(!snapPanelOpen);
});
document.getElementById("btnGenStandee").addEventListener("click", () => {
  if (STATE && STATE.snapshot && STATE.snapshot.standee_busy) return;
  openGenerateStandeeModal();
});
document.getElementById("btnPortraitToggle").addEventListener("click", () => doAction({ type: "toggle_portrait" }));
document.getElementById("btnPortraitClose").addEventListener("click", () => doAction({ type: "toggle_portrait", visible: false }));
document.getElementById("btnPortraitZoom").addEventListener("click", openPortraitZoom);
document.getElementById("portraitImg").addEventListener("click", openPortraitZoom);
document.getElementById("btnPortraitRefresh").addEventListener("click", async () => {
  if (STATE && STATE.snapshot && STATE.snapshot.busy) return;
  const aspect_ratio = (STATE && STATE.snapshot && STATE.snapshot.aspect_ratio) || "9:16";
  doAction({ type: "take_snapshot", aspect_ratio, ignore_history: false });
});
function openFreshRedrawModal() {
  const roomId = STATE.room.id;
  const draft = roomDraft(roomId);
  let noteEl = null, aspectEl = null;
  const curAspect = (STATE && STATE.snapshot && STATE.snapshot.aspect_ratio) || "9:16";
  openModal("全新重绘场景立绘", (body) => {
    const tip = document.createElement("div");
    tip.className = "dim-tip";
    tip.style.marginBottom = "8px";
    tip.textContent = "将忽略同位置历史图，严格按你当前的第一人称视角重新构图；留空也可直接重绘，OIT 会自动补全细节。";
    body.appendChild(tip);

    const row = document.createElement("div");
    row.style.cssText = "display:flex;align-items:center;gap:8px;margin-bottom:8px;";
    const lbl = document.createElement("span"); lbl.textContent = "画幅比例：";
    aspectEl = document.createElement("select"); aspectEl.className = "select";
    fillSnapshotFormats(aspectEl, STATE.snapshot.image_size, curAspect);
    row.append(lbl, aspectEl);
    body.appendChild(row);

    noteEl = document.createElement("textarea");
    noteEl.className = "entry";
    noteEl.style.cssText = "width:100%;min-height:80px;resize:vertical;";
    noteEl.value = draft.fresh;
    noteEl.placeholder = "想补充什么细节？（例如：桌上摊着乐谱、窗外有点细雨、手边放一杯热茶…）";
    body.appendChild(noteEl);
  }, [
    { label: "取消", onClick: closeModal },
    { label: "开始重绘", accent: true, onClick: async () => {
      if (STATE && STATE.snapshot && STATE.snapshot.busy) return;
      const aspect_ratio = aspectEl ? aspectEl.value : "9:16";
      if (roomId !== STATE.room.id) return closeModal();
      draft.fresh = noteEl.value;
      draft.freshId = crypto.randomUUID();
      const extra_note = draft.fresh.trim();
      closeModal();
      await doAction({
        type: "take_snapshot", draft_id: draft.freshId,
        aspect_ratio,
        extra_note,
        ignore_history: true,
      });
    }},
  ]);
}
document.getElementById("btnPortraitFresh").addEventListener("click", () => {
  if (STATE && STATE.snapshot && STATE.snapshot.busy) return;
  openFreshRedrawModal();
});
document.getElementById("btnPortraitGenNow").addEventListener("click", async () => {
  if (STATE && STATE.snapshot && STATE.snapshot.busy) return;
  const aspect_ratio = (STATE && STATE.snapshot && STATE.snapshot.aspect_ratio) || "9:16";
  doAction({ type: "take_snapshot", aspect_ratio, ignore_history: false });
});
(function initPortraitResizer() {
  const handle = document.getElementById("portraitResizer");
  if (!handle) return;
  let dragging = false;
  let lastW = 260;
  handle.addEventListener("pointerdown", (ev) => {
    dragging = true;
    handle.classList.add("dragging");
    document.body.classList.add("is-resizing-portrait");
    try { handle.setPointerCapture(ev.pointerId); } catch (e) {}
    ev.preventDefault();
  });
  handle.addEventListener("pointermove", (ev) => {
    if (!dragging) return;
    const main = document.getElementById("roomMain");
    const left = main ? main.getBoundingClientRect().left : 0;
    lastW = applyPortraitWidth(ev.clientX - left);
    try { localStorage.setItem("oitRoomPortraitW", String(lastW)); } catch (e) {}
  });
  const endDrag = () => {
    if (!dragging) return;
    dragging = false;
    handle.classList.remove("dragging");
    document.body.classList.remove("is-resizing-portrait");
    doAction({ type: "save_portrait_width", width: lastW });
  };
  handle.addEventListener("pointerup", endDrag);
  handle.addEventListener("pointercancel", endDrag);
})();
document.getElementById("btnSnapCancel").addEventListener("click", () => setSnapPanel(false));
document.getElementById("snapSize").addEventListener("change", (event) => {
  const select = document.getElementById("snapAspect");
  fillSnapshotFormats(select, event.target.value, select.value);
});
function snapshotFraming() {
  return {
    aspect_ratio: document.getElementById("snapAspect").value,
    image_size: document.getElementById("snapSize").value,
    view_mode: (document.getElementById("snapPose").value || "auto") + ":" + document.getElementById("snapView").value,
  };
}
document.getElementById("btnSnapShoot").addEventListener("click", async () => {
  const framing = snapshotFraming();
  const noteEl = document.getElementById("snapNote");
  const igEl = document.getElementById("snapIgnoreHist");
  const extra_note = (noteEl.value || "").trim();
  const ignore_history = !!(igEl && igEl.checked);
  setSnapPanel(false);
  const draft = roomDraft(STATE.room.id);
  const draft_id = crypto.randomUUID();
  Object.assign(draft, {pending: draft_id, sent: noteEl.value, sentIgnore: ignore_history});
  await doAction({ type: "take_snapshot", draft_id, ...framing, extra_note, ignore_history });
});
document.getElementById("leftHand").addEventListener("click", () => {
  if (STATE && STATE.hands && ["holding", "held"].includes(STATE.hands.left.state)) {
    doAction({ type: "release_hand", side: "left" });
  }
});
document.getElementById("rightHand").addEventListener("click", () => {
  if (STATE && STATE.hands && ["holding", "held"].includes(STATE.hands.right.state)) {
    doAction({ type: "release_hand", side: "right" });
  }
});
document.querySelectorAll('input[name="vol"]').forEach(rad => {
  rad.addEventListener("change", () => {
    if (rad.checked && !rad.disabled) {
      const draftText = document.getElementById("entry").value;
      doAction({ type: "set_volume", volume: rad.value, draft_text: draftText });
    }
  });
});

document.getElementById("entry").addEventListener("input", updateVolumeAvailability);
let sending = false;
async function sendNow() {
  if (sending) return;
  const el = document.getElementById("entry");
  const raw = el.value;
  const text = raw.trim();
  if (!text && (!STATE || !STATE.pending_actions.length)) return;
  sending = true;
  try {
    const r = await doAction({ type: "send", text });
    if (r && r.ok) {
      if (el.value === raw) el.value = "";
      updateVolumeAvailability();
    } else if (r && !r.toast && !r.error) {
      showToast("发送失败，请重试", true);
    }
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

"""+ CLOSET_JS + ATLAS_JS + OUTFIT_JS + CONTROLS_JS + POV_JS + r"""
// 三维是同一画布的另一种投影。眼点独立同步，只有可见环境变化时才重取部件。
const liveView = (() => {
  const stage = document.getElementById("sceneStage");
  const defaultLabel = stage.getAttribute("aria-label");
  let active = null;
  function close() {
    if (!active) return;
    const old = active;
    active = null;
    roomControls.cancelClick();
    old.pending?.abort();
    old.renderer?.dispose();
    stage.replaceChildren();
    stage.dataset.rsSig = "";
    stage.setAttribute("aria-label", defaultLabel);
  }
  async function fallback(session, error) {
    if (active !== session || session.failed || viewMode !== "pov") return;
    session.failed = true;
    console.warn("三维视图不可用", error);
    await roomControls.settle();
    if (active !== session || viewMode !== "pov") return;
    close();
    rememberViewMode("iso");
    renderScene(STATE);
    if (viewMode === "iso") showToast("三维视图不可用，已切回等距剖面", true);
  }
  async function load(session, request) {
    const timer = setTimeout(() => request.abort(), 8000);
    try {
      // 只读请求不经过 doAction，不能因为环境同步而停止移动或刷新整页状态。
      const response = await fetch(apiUrl("/api/action"), {
        method:"POST", headers:{"Content-Type":"application/json"}, signal:request.signal,
        body:JSON.stringify({type:"live_pov", room_id:session.room, materials:RoomPov.materials(), stamps:session.stamps}),
      });
      const data = await response.json();
      if (active !== session || session.failed || session.pending !== request) return;
      if (data.room_id && data.room_id !== session.room) {
        session.key = null;
        await fetchState();
        if (active !== session || session.pending !== request) return;
      }
      if (!response.ok || !data.ok || !data.scene || data.room_id !== session.room) throw Error("房间状态不可用");
      session.renderer ??= RoomPov.create(stage, error => fallback(session, error), roomControls.cancelClick, roomMeter.frame);
      // 环境请求可能慢于走动和换姿。以当前回执与未提交步点为准，不倒退到发请求时的位置。
      session.renderer.update({...data.scene, ...session.camera}, true);
      session.stamps=data.scene.stamps;
      const predicted = roomControls.prediction();
      if (predicted) session.renderer.move(predicted.xy, predicted.facing);
    } catch (error) {
      if (session.pending === request) fallback(session, error);
    } finally {
      clearTimeout(timer);
      if (session.pending === request) session.pending = null;
    }
  }
  function show(st) {
    if (active && active.room !== st.room.id) close();
    if (!active) {
      stage.replaceChildren();
      stage.dataset.rsSig = "";
      stage.setAttribute("aria-label", "三维视图，拖动环顾，WASD 或方向键行走，点击地面寻路，双击座位入座，F 入座或起身，E 互动，Home 回正");
      active = {room:st.room.id};
    }
    if (document.hidden || suspended || active.failed) return;
    if (!st.live_camera) return fallback(active, Error("无法确定当前视点"));
    const support = JSON.stringify(st.live_camera.support);
    const sameSupport = support === active.support;
    active.support = support;
    active.camera = st.live_camera;
    if (active.renderer && (!sameSupport || !roomControls.prediction())) {
      active.renderer.setCamera(active.camera, sameSupport);
    }
    const key = JSON.stringify([st.layout, st.room.phase, st.room.phase==='night' && st.lamp_mode,
      st.local_lights, st.dropped_clothing, !!st.desk_items?.length]);
    if (active.key === key) return;
    if(active.key)closeMenu();
    roomControls.cancelClick();
    active.pending?.abort();
    active.key = key;
    active.pending = new AbortController();
    load(active, active.pending);
  }
  stage.addEventListener("keydown", e => {
    if (active && e.key === "Home" && !e.isComposing && !document.querySelector("#modalMask.open,#ctxMenu.open,.hdr-popover.open")) {
      e.preventDefault();
      active.renderer?.reset();
    }
  });
  // 统一外壳以 display:none 切换 iframe，并不一定触发文档 visibilitychange。
  let suspended=false;
  function suspend(){
    if(!active)return;
    roomMeter.pause();roomControls.interrupt();closeMenu();
    if(active.pending){
      active.pending.abort();active.pending=null;active.key=null;
    }
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden)suspend();});
  new ResizeObserver(()=>{
    const hidden=!stage.clientWidth||!stage.clientHeight;
    if(hidden===suspended)return;
    suspended=hidden;
    if(hidden)suspend();
    else if(active&&!document.hidden)refreshRoomTime();
  }).observe(stage);
  window.addEventListener("pagehide", ()=>{roomMeter.pause();close();});
  window.addEventListener("pageshow", e => {
    if (e.persisted && STATE && viewMode === "pov") show(STATE);
  });
  const renderer=()=>active&&!active.failed&&!suspended&&!document.hidden?active.renderer:null;
  return {show, close, renderer, pick:(x,y)=>!active?.pending?renderer()?.pick(x,y):null};
})();

/* 启动 SSE + 首屏拉取 */
fetchState();
const es = new EventSource(apiUrl("/api/events"));
window.oitMotion?.bind(es);
es.addEventListener("update", () => fetchState());
es.addEventListener("room_motion",e=>roomControls.motion(JSON.parse(e.data)));
</script>
</body>
</html>
"""
