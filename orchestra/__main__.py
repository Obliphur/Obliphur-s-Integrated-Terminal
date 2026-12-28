"""运行 python -m orchestra，浏览器仅连接本机随机端口。"""
import json
import secrets
import sys
import threading
import webbrowser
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
        self.available = [p for p in PROVIDERS if p == "demo" or command_path({"command": p})]

    def load(self, key):
        if len(key) != 24 or not all(c in "0123456789abcdef" for c in key):
            raise ValueError("无效的会话")
        return json.loads((self.folder / (key + ".json")).read_text("utf-8"))

    def save(self, chat):
        path = self.folder / (chat["id"] + ".json")
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(chat, ensure_ascii=False), "utf-8")
        tmp.replace(path)

    def request(self, req):
        op, key = req["op"], req.get("id", "")
        with self.lock:
            if op == "list":
                rows = []
                for path in sorted(self.folder.glob("*.json"), key=lambda p: -p.stat().st_mtime):
                    chat = self.load(path.stem)
                    rows.append({"id": path.stem, "title": chat["history"][0]["user"][:32]
                                 if chat["history"] else "新对话", "provider": chat["provider"]})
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
            chat = self.load(key) if key else {"id": secrets.token_hex(12), "history": []}
            settings = dict(provider=req["provider"], agent=req["agent"] is True, memory=memory)
            if req.get("reset") or any(chat.get(k) != v for k, v in settings.items()):
                chat.pop("sid", None)
            chat.update(settings)
            self.busy.add(chat["id"])
        try:
            answer, sid, status = turn(chat, message, self.folder / "empty")
            chat["sid"] = sid
            chat["history"].append(dict(user=message, answer=answer, status=status, provider=chat["provider"]))
            with self.lock:
                self.save(chat)
            return chat
        finally:
            with self.lock:
                self.busy.discard(chat["id"])


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, result):
        page = isinstance(result, bytes)
        body = result if page else json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != self.server.host:
            return self.reply(404, {})
        self.reply(200, Path(__file__).with_name("index.html").read_bytes())

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("X-Orchestra") != self.server.token):
            return self.reply(403, {"error": "请从启动窗口重新打开工作台。"})
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 150000:
                raise ValueError("请求过长")
            result = self.server.desk.request(json.loads(self.rfile.read(size)))
        except Exception as exc:
            return self.reply(400, {"error": str(exc)[:600]})
        self.reply(200, result)


def serve(folder, launch=True):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.desk = Desk(folder)
        server.host = "127.0.0.1:" + str(server.server_port)
        server.token = secrets.token_urlsafe()
        url = "http://" + server.host + "/#" + server.token
        print(url, flush=True)
        if launch:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    serve(Path(config.app_data_dir()) / "Orchestra", "--no-browser" not in sys.argv)

