"""默认使用原生桌面窗口。浏览器兼容模式仅监听本机。"""
import json
import secrets
import sys
import threading
import time
from . import board, idle_context
from .profiles import Catalog, ensure_secure
from .hub import Hub

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import config
from .engine import turn, PROVIDERS, command_path


class Desk:
    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.busy = set()
        self.context_dirty = set()
        self.busy_cond = threading.Condition(self.lock)
        self.paused = False
        self.catalog = Catalog(folder)
        from .tasks import Store
        self.tasks = Store(folder)
        self.states = self.tasks.restore()
        self.available = [p for p in PROVIDERS if p == "demo" or command_path({"command": p})]

    def refresh_available(self):
        self.available = [p for p in PROVIDERS if p == "demo" or command_path({"command": p})]
        return list(self.available)

    def _memory_path(self):
        return self.folder / "canvas" / "memory.json"

    def _read_memory_map(self):
        path = self._memory_path()
        if not path.exists():
            return {}
        data = json.loads(path.read_text("utf8"))
        return data if isinstance(data, dict) else {}

    def _write_memory_map(self, data):
        path = self._memory_path()
        path.parent.mkdir(exist_ok=True)
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf8")
        tmp.replace(path)

    @staticmethod
    def _unpack_memory(raw):
        if isinstance(raw, dict):
            return dict(work=str(raw.get("work", "")), persona=str(raw.get("persona", "")),
                        migrated=bool(raw.get("migrated", False)))
        if isinstance(raw, str):
            return dict(work=raw, persona="", migrated=False)
        return dict(work="", persona="", migrated=False)

    def memories(self, target):
        """读取员工的双轨记忆（兼容旧版单字符串格式）。"""
        with self.lock:
            entry = self._unpack_memory(self._read_memory_map().get(target))
            return {"work": entry["work"], "persona": entry["persona"], "migrated": entry["migrated"]}

    def save_memories(self, target, *, work=None, persona=None, migrated=None):
        """原子更新员工的双轨记忆并限制单类长度不超过 8000 字。"""
        with self.lock:
            data = self._read_memory_map()
            entry = self._unpack_memory(data.get(target))
            if work is not None:
                entry["work"] = str(work).strip()[-8000:]
            if persona is not None:
                entry["persona"] = str(persona).strip()[-8000:]
            if migrated is not None:
                entry["migrated"] = bool(migrated)
            data[target] = entry
            self._write_memory_map(data)
            return {"work": entry["work"], "persona": entry["persona"], "migrated": entry["migrated"]}

    def notes(self, target, note="", clear=False, scope="work"):
        """向后兼容的记忆读写入口；支持 work / persona / all（仅清空时）。"""
        sc = str(scope or "work").strip().lower()
        with self.lock:
            data = self._read_memory_map()
            entry = self._unpack_memory(data.get(target))
            if clear:
                if sc == "persona":
                    entry["persona"] = ""
                elif sc == "work":
                    entry["work"] = ""
                    entry["migrated"] = True
                else:
                    entry["work"] = ""
                    entry["persona"] = ""
                    entry["migrated"] = True
                data[target] = entry
                self._write_memory_map(data)
            elif note:
                key = "persona" if sc == "persona" else "work"
                prev = entry[key]
                entry[key] = (prev + "\n" + str(note) if prev else str(note)).strip()[-8000:]
                data[target] = entry
                self._write_memory_map(data)
            work, persona = entry["work"].strip(), entry["persona"].strip()
            if not persona:
                return work
            if not work:
                return "【个性记忆】\n" + persona
            return "【工作记忆】\n" + work + "\n\n【个性记忆】\n" + persona

    def load(self, key):
        if len(key) != 24 or not all(c in "0123456789abcdef" for c in key):
            raise ValueError("无效的会话")
        return json.loads((self.folder / (key + ".json")).read_text("utf-8"))

    def save(self, chat):
        path = self.folder / (chat["id"] + ".json")
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(chat, ensure_ascii=False), "utf-8")
        tmp.replace(path)
        if chat.get('target'):
            self.context_dirty.add(chat['id'])

    def request(self, req):
        op, key = req["op"], req.get("id", "")
        with self.lock:
            if op == "board":
                return dict(board=board.load(self.folder), available=self.available)
            if op == "save_board":
                if self.busy:
                    raise ValueError("消息处理中，请稍后编辑画布。")
                return board.update(self.folder, req["board"])
            route = None
            if op in ("deliver", "history"):
                route = board.route(board.load(self.folder), req, self.catalog)
                key = route["id"]
                if op == "history":
                    return self.load(key)["history"] if (self.folder / (key + ".json")).exists() else []
                req = dict(route, message=req["message"], reset=req.get("reset"))
                op = "send"
            if op == "list":
                rows = []
                for path in sorted(self.folder.glob("*.json"), key=lambda p: -p.stat().st_mtime):
                    stem = path.stem
                    if len(stem) != 24 or not all(c in "0123456789abcdef" for c in stem):
                        continue
                    try:
                        chat = self.load(stem)
                        hist = chat.get("history") if isinstance(chat, dict) else None
                        if not isinstance(hist, list):
                            continue
                    except Exception:
                        continue
                    rows.append({"id": stem, "room": chat.get("room_name", ""), "title": hist[0]["user"][:32]
                                 if hist else "新对话", "provider": chat.get("provider", ""), "count": len(hist)})
                return {"rows": rows, "available": self.available}
            if op == "get":
                return self.load(key)
            if key in self.busy:
                raise ValueError("这段对话正在运行。")
            if op == "delete":
                self.load(key)
                (self.folder / (key + ".json")).unlink()
                return {}
            if op != "send" or req["provider"] not in self.available:
                raise ValueError("客户端不可用")
            message = req["message"].strip()
            memory = req["memory"].strip()
            if not 0 < len(message) <= 24000 or len(memory) > 2000:
                raise ValueError("请检查消息和偏好长度。")
            chat = self.load(key) if key and (not route or (self.folder / (key + ".json")).exists()) else {"id": key or secrets.token_hex(12), "history": []}
            settings = dict(provider=req["provider"], agent=req["agent"] is True, memory=memory)
            if route:
                settings.update(model=route["model"])
                chat.update(source=route['source'], target=route['target'], room_name=route['room_name'],
                            context=route['context'], context_profile=route.get('context_profile'))
            if req.get("reset") or any(chat.get(k) != v for k, v in settings.items()):
                chat.pop("sid", None)
            chat.update(settings)
            self.busy.add(chat["id"])
        try:
            local = dict(chat, history=idle_context.visible_history(chat), memory=idle_context.prompt_memory(chat))
            answer, sid, status = turn(local, message, self.folder / "empty")
            chat["sid"] = sid
            chat["history"].append(dict(user=message, answer=answer, timestamp=time.time_ns() // 1000000, status=status, provider=chat["provider"]))
            with self.lock:
                self.save(chat)
            return chat
        finally:
            with self.lock:
                self.busy.discard(chat["id"])
                if route and hasattr(self, 'hub'):
                    self.hub.wake_idle.set()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if sys.stderr is not None:
            super().log_message(fmt, *args)

    def reply(self, status, result, mime="text/html"):
        page = isinstance(result, bytes)
        body = result if page else json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", (mime if page else "application/json") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        from . import office_scene
        files = {
            "/": ("index.html", "text/html"),
            "/office": ("office.html", "text/html"),
            "/office.css": ("office.css", "text/css"),
            "/spaces.js": ("spaces.js", "text/javascript"),
            "/task_center.js": ("task_center.js", "text/javascript"),
            "/office.js": ("office.js", "text/javascript"),
            "/workflow": ("index.html", "text/html"),
            "/board.css": ("board.css", "text/css"),
            "/board.js": ("board.js", "text/javascript"),
            "/studio.js": ("studio.js", "text/javascript"),
            "/files.css": ("files.css", "text/css"),
            **{f"/{name}.js": (f"{name}.js", "text/javascript")
               for name in ("resources", "files", "knowledge", "advisor")},
            "/reader.js": ("reader.js", "text/javascript"),
            "/areas.js": ("areas.js", "text/javascript"),
        }
        if self.headers.get("Host") != self.server.host:
            return self.reply(404, {})
        if self.path == "/urban_scene.css":
            return self.reply(200, office_scene.urban_css_bundle().encode("utf-8"), "text/css")
        if self.path == "/urban_scene.js":
            return self.reply(200, office_scene.urban_js_bundle().encode("utf-8"), "text/javascript")
        if self.path == "/office_scene.css":
            return self.reply(200, office_scene.css_bundle().encode("utf-8"), "text/css")
        if self.path == "/office_scene.js":
            return self.reply(200, office_scene.js_bundle().encode("utf-8"), "text/javascript")
        if self.path not in files:
            return self.reply(404, {})
        name, mime = files[self.path]
        raw = Path(__file__).with_name(name).read_bytes()
        if name == "office.html":
            text = raw.decode("utf-8").replace(
                '<link rel="stylesheet" href="/office.css">',
                '<link rel="stylesheet" href="/office.css"><link rel="stylesheet" href="/urban_scene.css">'
                '<script defer src="/urban_scene.js"></script><script defer src="/reader.js"></script>',
            )
            raw = text.encode("utf-8")
        elif name == "index.html":
            text = raw.decode("utf-8").replace(
                '<link rel="stylesheet" href="/board.css">',
                '<link rel="stylesheet" href="/board.css"><link rel="stylesheet" href="/office_scene.css"><script defer src="/office_scene.js"></script>',
            )
            raw = text.encode("utf-8")
        self.reply(200, raw, mime)

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("X-Orchestra") != self.server.token):
            return self.reply(403, {"error": "请从启动窗口重新打开工作台。"})
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 18000000:
                raise ValueError("请求过长")
            request = json.loads(self.rfile.read(size))
            result = self.server.desk.request(request)
        except Exception as exc:
            return self.reply(400, {"error": str(exc)[:600]})
        self.reply(200, result)


def serve(folder, launch=True):
    instance = None
    if sys.platform == 'win32':
        from .background import Instance
        instance = Instance(Path(folder))
    try:
        if not instance or instance.owner:
            _serve(folder, launch, instance)
    finally:
        if instance:
            instance.close()


def _serve(folder, launch, instance):
    ensure_secure(Path(folder).parent)
    settings = config.load_json_file(config.settings_file(), {})
    if isinstance(settings, dict) and isinstance(settings.get("effective"), dict):
        config.CLI_SUBSCRIPTION_ENABLED = int(settings["effective"].get("CLI_SUBSCRIPTION_ENABLED") in (True, 1, "1"))
    hub = Hub(Desk(folder))
    threading.Thread(target=hub.loop, daemon=True).start()
    try:
        browser = launch and "--browser" in sys.argv
        if launch and not browser:
            from .desktop import Desktop
            browser = Desktop(hub, instance).run()
            hub.window = None
        if not launch or browser:
            with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
                server.desk = hub
                server.host = "127.0.0.1:" + str(server.server_port)
                server.token = secrets.token_urlsafe()
                url = "http://" + server.host + "/#" + server.token
                if browser:
                    import webbrowser
                    webbrowser.open(url)
                elif sys.stdout:
                    print(url, flush=True)
                if instance and browser:
                    instance.watch(lambda: webbrowser.open(url))
                server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        hub.close()


def _hide_owned_console():
    """双击 .py 启动时仅隐藏并脱离当前进程独享的控制台，不误伤开发终端。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        hwnd = kernel32.GetConsoleWindow()
        if not hwnd:
            return
        pids = (ctypes.c_uint32 * 4)()
        count = kernel32.GetConsoleProcessList(pids, 4)
        if count <= 1:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
            kernel32.FreeConsole()
    except Exception:
        pass


def main():
    try:
        if "--no-browser" not in sys.argv and "--console" not in sys.argv:
            _hide_owned_console()
        serve(Path(config.app_data_dir()) / "Orchestra", "--no-browser" not in sys.argv)
    except Exception as exc:
        if sys.platform == "win32" and "--no-browser" not in sys.argv:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(exc), "Orchestra 启动失败", 0x10)
        raise


if __name__ == "__main__":
    main()
