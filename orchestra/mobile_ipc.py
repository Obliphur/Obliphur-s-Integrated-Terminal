"""PC 端 Orchestra 手机协同本机回环 IPC 桥接（白板 v1）。

手机端不可脱离 PC 独立运行：所有请求经由 devsync 加密通道验签后，
通过本机回环地址 + 随机令牌转发给运行中的 Orchestra Hub。
"""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import threading

import config
from . import board, forms, rehearsal, relations, tasks


def ipc_meta_path(folder=None):
    base = Path(folder) if folder is not None else (Path(config.app_data_dir()) / "Orchestra")
    return base / "mobile_ipc.json"


def _int_in(val, lo, hi):
    return type(val) is int and lo <= val <= hi


def _build_floors(hub, cid, rooms_by_id):
    floors = []
    try:
        desk = hub.desk(cid)
        building = rehearsal.load(desk.folder)
        live_emps = {}
        try:
            snap = rehearsal.live_snapshot(hub, cid)
            for emp in snap.get("employees", ()):
                if isinstance(emp, dict) and emp.get("room_id"):
                    live_emps.setdefault(emp["room_id"], []).append(str(emp.get("name") or emp.get("id") or ""))
        except Exception:
            pass
        for idx, fl in enumerate(building.get("floors") or (), 1):
            if not isinstance(fl, dict):
                continue
            label = str(fl.get("label") or f"{fl.get('level', idx)}F")
            f_rooms = []
            for rm in fl.get("rooms") or ():
                if not isinstance(rm, dict):
                    continue
                rid = str(rm.get("id") or "")
                rname = str(rm.get("name") or rid or "房间")
                members = list(live_emps.get(rid, ()))
                if not members:
                    for eid in rm.get("employees") or rm.get("members") or ():
                        key = str(eid)
                        members.append(rooms_by_id.get(key, {}).get("name", key))
                f_rooms.append({"id": rid or f"r{idx}", "name": rname, "members": [m for m in members if m]})
            if f_rooms:
                floors.append({"label": label, "rooms": f_rooms})
    except Exception:
        floors = []
    if not floors:
        names = [r.get("name", r.get("id", "")) for r in rooms_by_id.values() if r.get("id") != "main" and r.get("visible", True)]
        floors = [{"label": "1F", "rooms": [{"id": "boss_office", "name": "主管办公室", "members": [str(n) for n in names if n]}]}]
    return floors


_PENDING = ('等待授权', '待确认', '预算挂起')


def _form(job):
    """只同步当前可答复的信息表，权限类请求没有移动端操作入口。"""
    form = job.get('form')
    if (job.get('status') == '待确认' and not job.get('finished') and not job.get('approval')
            and not job.get('uncertain') and type(job.get('rev')) is int
            and isinstance(form, dict) and form.get('id') and form.get('fields')):
        return form
    return None


def _respond_form(hub, rid, req):
    cid, tid, rev, fid, values, declined = (req.get(k) for k in ('canvas', 'id', 'rev', 'form_id', 'values', 'declined'))
    result = dict(v=1, rid=rid, ok=False)
    if (not all(isinstance(s, str) and s.strip() for s in (cid, tid, fid)) or type(rev) is not int
            or not isinstance(values, dict) or type(declined) is not bool or (declined and values)):
        return dict(result, error='信息表答复无效')
    try:
        with hub.lock:
            if cid not in hub.index:
                return dict(result, error='画布不存在')
            jobs = hub.request(dict(op='jobs', canvas=cid))
            job = next((j for j in jobs if j.get('id') == tid and j.get('rev') == rev), {})
            form = _form(job)
            if not form or form['id'] != fid:
                return dict(result, error='信息表已变更或处理，请刷新')
            if not values.keys() <= {f['id'] for f in form['fields']}:
                return dict(result, error='信息表字段无效')
            # 只转发原任务答复。归属、字段值、权限与版本由宿主在恢复时再次核对。
            hub.request(dict(op='respond', canvas=cid, id=tid, rev=rev, form_id=fid,
                             values=values, declined=declined))
    except ValueError as exc:
        return dict(result, error=str(exc)[:160])
    return dict(result, ok=True)


def _snapshot(hub, rid, req):
    cid, _ = hub.active_canvas(req.get("canvas", ""))
    desk = hub.desk(cid)
    graph = board.load(desk.folder)
    canvas_name = str(hub.index.get(cid, cid))
    rooms_by_id = {r["id"]: r for r in graph.get("rooms", ()) if isinstance(r, dict) and "id" in r}

    # 加载失败不伪造空列表，否则手机会把输入中的表单当成已处理并清空。
    jobs_raw = list(hub.request(dict(op="jobs", canvas=cid)) or [])

    live_status = {}
    live_usage = {}
    # 失败记录可重试但并未占用员工；同一人以正在运行的任务为准。
    for j in reversed(jobs_raw):
        if isinstance(j, dict) and not j.get('finished') and (not j.get('done') or j.get('status') in _PENDING):
            for r_id, r_st in (j.get("room_states") or {}).items():
                if isinstance(r_st, dict) and r_id not in live_status:
                    live_status[r_id] = str(r_st.get("op") or r_st.get("kind") or "执行中")
                    if r_st.get('context_usage'):
                        live_usage[r_id] = r_st['context_usage']

    rooms = []
    effective = board.effective_rooms(graph, desk)
    for r in graph.get("rooms", ()):
        if r.get("id") == "main" or not r.get("visible", True):
            continue
        r_id = r["id"]
        paused = bool(r.get("paused"))
        sendable = (not paused) and bool(relations.allowed(graph, "main", r_id, "send"))
        st = "已暂停" if paused else live_status.get(r_id, "空闲")
        if sendable and r_id not in live_status and desk.context_samples:
            try:
                route = board.route(graph, dict(source='main', target=r_id, task='', revision=graph['revision']), desk.catalog)
                usage = desk.context_usage(graph, route, effective[r_id])
                if usage:
                    live_usage[r_id] = usage
            except (ValueError, OSError):
                pass
        rooms.append({
            "id": r_id,
            "name": str(r.get("name") or r_id),
            "status": str(st),
            "sendable": sendable,
            **({'context_usage': live_usage[r_id]} if r_id in live_usage else {}),
        })

    messages = []
    tasks_out = []
    # 新回复优先；任务列表使用短预览，聊天只在预览不完整时读取原交付。
    remaining = 220_000
    # 即使排在最近 30 条历史以外，仍保留未处理的决策；不挤占聊天历史。
    form_bytes = 500_000
    for index, j in enumerate(reversed(jobs_raw)):
        if not isinstance(j, dict):
            continue
        pending = not j.get('finished') and (j.get('status') in _PENDING or bool(j.get('uncertain')))
        if index >= 30 and not pending:
            continue
        tid = str(j.get("id") or "")
        title = str(j.get("title") or j.get("message") or "任务")[:100]
        status = str(j.get("status") or "")
        calls = int(j.get("calls") or 0)
        limit = int(j.get("limit") or 0)
        progress = f"{calls}/{limit}" if limit else str(calls)
        decision = str((j.get('approval') or {}).get('title') or j.get('question') or '')
        detail = str(decision or j.get('error') or j.get('stop_report') or j.get('result') or '')[:300]
        row = dict(id=tid, title=title, status=status, progress=progress, detail=detail, pending=pending)
        form = _form(j)
        if form and form_bytes:
            # 手机端直接调用系统浏览器；不把已撤权或已失效的链接留在新快照中。
            try:
                tree = desk.tasks.load(tid)
                form = forms.authorize(tree, graph, form['id']) if tree['rev'] == j['rev'] else None
            except ValueError:
                form = None
        if form and form_bytes:
            size = len(json.dumps(form, ensure_ascii=False).encode('utf-8'))
            if size <= form_bytes:
                sender = j.get('active') or j.get('target')
                row.update(rev=j['rev'], form=form, owner=rooms_by_id.get(sender, {}).get('name', ''))
                form_bytes -= size
        tasks_out.append(row)
        if index >= 30:
            continue
        target = str(j.get("target") or "")
        created = int(float(j.get("created") or 0) * 1000)
        msg_text = str(j.get("message") or "").strip()
        if msg_text:
            messages.append({"room": target, "from": "main", "text": msg_text[:1000], "time": created})
        stopped = j.get('stop_report')
        res_text = str(stopped or decision or j.get('result') or '').strip()
        if res_text:
            if j.get('finished') and len(j.get('result') or '') == 4000 and remaining > 4000:
                tree = desk.tasks.load(tid)
                if tree['rev'] == j.get('rev'):
                    res_text = tree['nodes'][0]['output']
            limit = max(1000, min(24000, remaining))
            if len(res_text) > limit:
                res_text = res_text[:limit-320] + '\n…完整内容见电脑端…\n' + res_text[-280:]
            remaining -= len(res_text)
            sender = '系统' if stopped else rooms_by_id.get(target, {}).get('name', target)
            at = int(float(j.get('ended') or 0) * 1000)
            messages.append({'room': target, 'from': sender, 'text': res_text, 'time': max(created + 1, at)})

    messages = sorted(messages, key=lambda row: row['time'])[-40:]
    eff = {**board.RUN_DEFAULTS, **hub.system_defaults}
    cfg_obj = {
        "timeout": max(10, min(1800, int(eff.get("timeout", 180)))),
        "retries": max(0, min(10, int(eff.get("retries", 0)))),
    }
    floors = _build_floors(hub, cid, rooms_by_id)
    return {
        "v": 1,
        "rid": rid,
        "ok": True,
        "canvas": cid,
        "name": canvas_name,
        "revision": int(graph.get("revision", 0)),
        "paused": bool(desk.paused),
        "rooms": rooms,
        "messages": messages,
        "tasks": sorted(tasks_out, key=lambda j: (not j['pending'], 'form' not in j)),
        "config": cfg_obj,
        "office": {"floors": floors},
    }


def _send(hub, rid, req):
    cid = str(req.get("canvas") or "").strip()
    target = str(req.get("target") or "").strip()
    message = req.get("message")
    revision = req.get("revision")
    if not cid or cid not in hub.index:
        return {"v": 1, "rid": rid, "ok": False, "error": "画布不存在"}
    if not target or not isinstance(message, str) or not 0 < len(message.strip()) <= tasks.MAX_MESSAGE:
        return {"v": 1, "rid": rid, "ok": False, "error": f"请选择收件人并输入 1 至 {tasks.MAX_MESSAGE} 字"}
    if type(revision) is not int:
        return {"v": 1, "rid": rid, "ok": False, "error": "画布版本无效"}
    try:
        res = hub.request(dict(op="queue", canvas=cid, source="main", target=target, revision=revision, message=message.strip()))
    except ValueError as exc:
        return {"v": 1, "rid": rid, "ok": False, "error": str(exc)[:160]}
    return {"v": 1, "rid": rid, "ok": True, "id": str(res.get("id") or "")}


def _config(hub, rid, req):
    values = req.get("values")
    previous = req.get("previous")
    if not isinstance(values, dict) or not isinstance(previous, dict):
        return {"v": 1, "rid": rid, "ok": False, "error": "配置参数无效"}
    timeout = values.get("timeout")
    retries = values.get("retries")
    prev_t = previous.get("timeout")
    prev_r = previous.get("retries")
    if not (_int_in(timeout, 10, 1800) and _int_in(retries, 0, 10)):
        return {"v": 1, "rid": rid, "ok": False, "error": "超时须为 10-1800，重试须为 0-10"}
    with hub.lock:
        eff = {**board.RUN_DEFAULTS, **hub.system_defaults}
        cur_t = int(eff.get("timeout", 180))
        cur_r = int(eff.get("retries", 0))
        if prev_t != cur_t or prev_r != cur_r:
            return {"v": 1, "rid": rid, "ok": False, "error": "配置已在 PC 端变更，请刷新"}
        new_vals = dict(hub.system_defaults, timeout=timeout, retries=retries)
        prev_sys = hub.system_defaults.copy()
    try:
        hub.request(dict(op="system_defaults", values=new_vals, previous=prev_sys))
    except ValueError as exc:
        return {"v": 1, "rid": rid, "ok": False, "error": str(exc)[:160]}
    return {"v": 1, "rid": rid, "ok": True}


def handle(hub, req):
    if not isinstance(req, dict) or req.get("v") != 1:
        return {"v": 1, "rid": "", "ok": False, "error": "协议版本无效"}
    rid = str(req.get("rid") or "")
    op = req.get("op")
    if op == "snapshot":
        return _snapshot(hub, rid, req)
    if op == "send":
        return _send(hub, rid, req)
    if op == 'respond_form':
        return _respond_form(hub, rid, req)
    if op == "config":
        return _config(hub, rid, req)
    return {"v": 1, "rid": rid, "ok": False, "error": "不支持的操作"}


def start(hub):
    token = secrets.token_urlsafe(24)
    meta_path = ipc_meta_path(hub.main.folder)

    class IPCHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _reply(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/ipc" or self.headers.get("X-Orchestra-IPC") != token:
                return self._reply(403, {"error": "forbidden"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 300_000:
                    return self._reply(400, {"error": "bad-size"})
                req = json.loads(self.rfile.read(size).decode("utf-8"))
                return self._reply(200, handle(hub, req))
            except Exception as exc:
                return self._reply(200, {"v": 1, "rid": "", "ok": False, "error": str(exc)[:160]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), IPCHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="OrchestraMobileIPC")
    thread.start()
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = meta_path.with_suffix(".new")
    tmp.write_text(json.dumps({"pid": os.getpid(), "port": server.server_port, "token": token}), "utf-8")
    tmp.replace(meta_path)

    def stop():
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
        try:
            if meta_path.exists():
                data = json.loads(meta_path.read_text("utf-8"))
                if data.get("pid") == os.getpid():
                    meta_path.unlink(missing_ok=True)
        except Exception:
            pass

    return stop


def forward(peer_id, req, *, folder=None, timeout=7.5):
    meta_path = ipc_meta_path(folder)
    if not meta_path.exists():
        raise OSError("PC 端 Orchestra 未运行")
    try:
        meta = json.loads(meta_path.read_text("utf-8"))
        port = int(meta["port"])
        token = str(meta["token"])
    except Exception as exc:
        raise OSError("PC 端 Orchestra 未运行") from exc
    data = json.dumps(req, ensure_ascii=False).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(
            "POST",
            "/ipc",
            body=data,
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(len(data)),
                "X-Orchestra-IPC": token,
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        raw = resp.read(2_000_000)
        if resp.status != 200:
            raise OSError("PC 端 Orchestra 未运行")
        return json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise OSError("PC 端 Orchestra 回复无效") from exc
    finally:
        conn.close()
