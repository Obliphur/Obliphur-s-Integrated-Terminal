"""默认使用原生桌面窗口。浏览器兼容模式仅监听本机。"""
import json
import secrets
import sys
import threading
import time
from . import board, idle_context, chat_images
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
        self.context_samples = {}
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

    def persona_snapshot(self, targets):
        """一次只读快照，仅提取指定员工的个性，不读取工作内容作为搭配依据。"""
        with self.lock:
            entries = self._read_memory_map()
            return {key: self._unpack_memory(entries.get(key))["persona"] for key in targets}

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
        chat = json.loads((self.folder / (key + ".json")).read_text("utf-8"))
        if isinstance(chat, dict) and chat.get('id') == key:
            self._sample(chat)
        return chat

    def _sample(self, chat):
        # 复用读档、存档及空闲扫描，手机同步时不逐个加载会话正文。
        used = chat.get('last_context_tokens')
        if type(used) is int and used > 0 and chat.get('context') != 'none':
            self.context_samples[chat['id']] = (used, chat.get('last_context_estimated') is not False,
                                                chat.get('compact_state'))
        else:
            self.context_samples.pop(chat['id'], None)

    def context_usage(self, graph, route, room):
        sample = self.context_samples.get(route['id'])
        if not sample:
            return None
        used, estimated, state = sample
        window = idle_context.context_window(graph, route.get('context_profile'), self.catalog)
        limit = idle_context.compact_threshold(window, room, state=state) if room['auto_compact'] else 0
        return dict(used=used, window=window, limit=limit, estimated=estimated)

    def save(self, chat):
        if 'last_context_tokens' not in chat:
            chat.pop('last_context_estimated', None)
        path = self.folder / (chat["id"] + ".json")
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(chat, ensure_ascii=False), "utf-8")
        tmp.replace(path)
        if chat.get('target'):
            self._sample(chat)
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
                graph = board.load(self.folder)
                route = board.route(graph, req, self.catalog)
                key = route["id"]
                if op == "history":
                    rows = self.load(key)["history"] if (self.folder / (key + ".json")).exists() else []
                    if rows and req.get('with_context') and key not in self.busy:
                        room = board.effective_rooms(graph, self)[route['target']]
                        rows[-1]['context_usage'] = self.context_usage(graph, route, room)
                    return rows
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
            if op == "chat_image":
                return chat_images.read(self, req)
            if key in self.busy:
                raise ValueError("这段对话正在运行。")
            if op == "delete":
                self.load(key)
                (self.folder / (key + ".json")).unlink()
                self.context_samples.pop(key, None)
                chat_images.clear(self.folder, key)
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
        files = {
            "/": ("index.html", "text/html"),
            "/office": ("index.html", "text/html"),
            "/workflow": ("index.html", "text/html"),
            "/board.css": ("board.css", "text/css"),
            "/board.js": ("board.js", "text/javascript"),
            "/studio.js": ("studio.js", "text/javascript"),
            "/task_center.js": ("task_center.js", "text/javascript"),
            "/files.css": ("files.css", "text/css"),
            "/rehearsal.css": ("rehearsal.css", "text/css"),
            "/rehearsal_chars.js": ("rehearsal_chars.js", "text/javascript"),
            "/rehearsal.js": ("rehearsal.js", "text/javascript"),
            **{f"/{name}.js": (f"{name}.js", "text/javascript")
               for name in ("resources", "files", "knowledge", "advisor")},
            "/reader.js": ("reader.js", "text/javascript"),
            "/areas.js": ("areas.js", "text/javascript"),
        }
        if self.headers.get("Host") != self.server.host:
            return self.reply(404, {})
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path not in files:
            return self.reply(404, {})
        name, mime = files[self.path]
        raw = Path(__file__).with_name(name).read_bytes()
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
    from . import mobile_ipc
    stop_ipc = mobile_ipc.start(hub)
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
        stop_ipc()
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
