"""Orchestra 离线回归，不调用付费模型。"""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra.__main__ import Desk, Handler
from io import BytesIO
from types import SimpleNamespace


def check(folder):
    desk = Desk(folder)
    desk.available = ["codex", "claude", "demo"]
    req = dict(op="send", provider="demo", agent=False, memory="", message="查看课程")
    first = desk.request(req)
    assert "音乐" in first["history"][0]["answer"]
    assert Desk(folder).request(dict(op="get", id=first["id"])) == first
    req.update(id=first["id"], provider="codex", message="第一句")
    events = '\n'.join(json.dumps(e) for e in [
        {"type": "thread.started", "thread_id": "test-123"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "收到"}}])
    with patch("orchestra.engine.command_path", side_effect=lambda p: p["command"]+".exe"), \
            patch("orchestra.engine._run_cli", return_value=subprocess.CompletedProcess([], 0, events)) as run:
        assert desk.request(req)["sid"] == "test-123"
        assert "查看课程" in run.call_args.kwargs["input"]
        assert "shell_tool" in run.call_args.args[0]
        from orchestra.engine import command
        for provider in ("codex", "claude"):
            args = command(provider, False, "", "my-model")
            assert args[args.index("--model")+1] == "my-model"
        req.update(message="第二句")
        desk.request(req)
        assert "resume" in run.call_args.args[0] and run.call_args.kwargs["input"] == "第二句"
        req.update(agent=True)
        desk.request(req)
        assert "resume" not in run.call_args.args[0] and "shell_tool" not in run.call_args.args[0]
        assert "第一句" in run.call_args.kwargs["input"]
        req.update(provider="claude")
        run.return_value = subprocess.CompletedProcess([], 0, '{"result":"ok","session_id":"s1"}')
        desk.request(req)
        assert "--resume" not in run.call_args.args[0]
        desk.request(req)
        assert "--resume" in run.call_args.args[0]
        req.update(memory="中文")
        desk.request(req)
        assert "--resume" not in run.call_args.args[0]
        before = desk.load(req["id"])
        run.return_value = subprocess.CompletedProcess([], 1, "", "失败")
        try:
            desk.request(req)
            raise AssertionError("应返回失败")
        except ValueError:
            assert desk.load(req["id"]) == before and not desk.busy
    desk.request(dict(op="delete", id=req["id"]))
    assert not desk.request(dict(op="list"))["rows"]


def check_board(folder):
    desk = Desk(folder)
    def call(op, **kw):
        return desk.request(dict(op=op, **kw))

    def reject(op, **kw):
        try:
            call(op, **kw)
        except ValueError:
            return
        raise AssertionError("不应接受此操作")

    graph = call("board")["board"]
    route = dict(source="main", target="one", revision=0)
    reject("deliver", **route, message="未配置")
    for r in graph["rooms"][1:]:
        r.update(profile="demo", x=r["x"] + 10)
    graph = call("save_board", board=graph)
    reject("save_board", board=dict(graph, revision=0))
    reject("save_board", board=dict(graph, profiles=[]))
    reject("save_board", board=dict(graph, edges=[["main", "one"], ["one", "main"]]))
    assert Desk(folder).request({"op": "board"})["board"] == graph
    route["revision"] = graph["revision"]
    call("deliver", **route, message="仅一号可见")
    assert call("history", **dict(route, target="two")) == []
    assert "仅一号可见" in call("deliver", **route, message="上轮")["history"][-1]["answer"]
    reject("deliver", **dict(route, source="two"), message="未连接")
    graph["edges"].remove(["main", "one"])
    graph = call("save_board", board=graph)
    reject("deliver", **route, message="旧窗口")
    reject("deliver", **dict(route, revision=graph["revision"]), message="断开后")


def check_profile_probe(hub, new):
    """模拟 HTTP 响应，覆盖新建、编辑、换地址与试连的副作用边界。"""
    import ai_assist as ai
    catalog = hub.main.catalog
    draft = dict(preset="custom", protocol="openai", version=new["version"],
                 base_url="https://example.org/v1", key="draft-secret", model="")
    before = catalog.path.read_bytes()
    with patch("ai_assist.ai_http._open_url", side_effect=[
        BytesIO(b'{"data":[{"id":"small"},{"id":"large"}]}'),
        BytesIO(b'{"choices":[{"message":{"content":"OK"}}]}')
    ]) as send:
        assert hub.request(dict(draft, op="models"))["models"] == ["large", "small"]
        request = send.call_args.args[0]
        assert request.full_url == "https://example.org/v1/models"
        assert request.get_header("Authorization") == "Bearer draft-secret"
        assert hub.request(dict(draft, op="probe", ref=new["ref"], model="small")) == {"ok": True}
        request = send.call_args.args[0]
        assert request.full_url == "https://example.org/v1/chat/completions"
        assert json.loads(request.data)["model"] == "small"
    assert catalog.path.read_bytes() == before
    assert catalog.resolve(new["ref"])["model"] == "offline"
    saved = catalog.cfg.profiles[new["ref"].removeprefix("oit:")]
    with patch.dict(saved, api_key="stored-secret"), patch.object(ai, "list_models", return_value=["ok"]) as listing:
        existing = dict(draft, op="models", ref=new["ref"], key="", base_url=saved["base_url"])
        assert hub.request(existing)["models"] == ["ok"]
        assert listing.call_args.args[0]["api_key"] == "stored-secret"
        for bad in [dict(existing, base_url="https://other.example"), dict(existing, version="stale"),
                    dict(existing, protocol="cli")]:
            try:
                hub.request(bad)
                raise AssertionError("不应发送请求")
            except ValueError:
                pass
        assert listing.call_count == 1
        listing.side_effect = ai.AIError("auth", "stored-secret")
        try:
            hub.request(existing)
            raise AssertionError("不应忽略鉴权失败")
        except ValueError as exc:
            assert "密钥" in str(exc) and "stored-secret" not in str(exc)
    # 共享视图带 models/model_windows，CLI 切换归一化 command 且错误保留原文
    import config
    prev_cli = getattr(config, "CLI_SUBSCRIPTION_ENABLED", 0)
    config.CLI_SUBSCRIPTION_ENABLED = 1
    try:
        view = catalog.view()
        assert all("models" in row and "model_windows" in row for row in view["rows"])
        cli_prof = dict(preset="codex", provider="codex", protocol="cli", command="agy", model="gpt-6.2-sol")
        with patch.object(ai, "list_models", return_value=["订阅模型", "gpt-6.2-sol"]), \
                patch.object(ai, "cached_model_windows", return_value={"gpt-6.2-sol": 500000}), \
                patch.object(ai, "model_context_window", return_value=500000):
            res_cli = catalog.probe(dict(op="models"), profile=cli_prof)
            assert res_cli["models"] == ["订阅模型", "gpt-6.2-sol"]
            assert res_cli["windows"] == {"gpt-6.2-sol": 500000}
            assert res_cli["detected_window"] == 500000
        with patch.object(ai, "list_models", side_effect=ai.AIError("network", "Codex 拉取模型列表超时.")):
            try:
                catalog.probe(dict(op="models"), profile=cli_prof)
                raise AssertionError("不应吞掉 CLI 错误")
            except ValueError as exc:
                assert str(exc) == "Codex 拉取模型列表超时." and "密钥" not in str(exc)
        draft_cfg = catalog.reload()
        from copy import copy as _copy
        tmp_cfg = _copy(draft_cfg)
        tmp_cfg.profiles = {"c1": dict(ai.default_profile("antigravity"), command="agy")}
        applied = catalog._apply(tmp_cfg, "c1", dict(preset="codex", command="agy", model="订阅模型"))
        assert applied["command"] == "codex", applied
    finally:
        config.CLI_SUBSCRIPTION_ENABLED = prev_cli


def check_studio(folder):
    import time
    from orchestra.hub import Hub
    from orchestra.protocol import parse
    from orchestra.workspace import execute
    from orchestra import runtime
    hub = Hub(Desk(folder / "Orchestra"))
    def call(op, **fields):
        return hub.request(dict(op=op, **fields))

    def wait_for(job, approval=False):
        until = time.monotonic() + 6
        while time.monotonic() < until:
            row = next(v for v in call("jobs") if v["id"] == job)
            if row["done"] or (approval and row["approval"]):
                return row
            time.sleep(.025)
        raise AssertionError("任务超时")

    try:
        cat = call("catalog")
        assert not any("api_key" in p for p in cat["rows"])
        new = call("config_save", name="测试配置", preset="custom", version=cat["version"],
                   base_url="https://example.org", protocol="openai", model="offline", context_window_tokens=64000)
        from orchestra.idle_context import context_window
        assert context_window({}, new['ref'], hub.main.catalog) == 64000
        assert context_window({'profile_limits': {new['ref']: {'context_window_tokens': 48000}}},
                              new['ref'], hub.main.catalog) == 48000
        from ai_assist import ai_http
        probe_prof = dict(preset="custom", provider="custom", protocol="openai",
                          base_url="https://example.org/v1", api_key="k-probe", model="probe-m")
        probe_ck = ai_http._model_cache_key(probe_prof)
        with ai_http._STATE_LOCK:
            ai_http.MODEL_WINDOW_CACHE[probe_ck] = {"probe-m": 131072}
        try:
            with patch("ai_assist.list_models", return_value=["probe-m"]):
                res_m = hub.main.catalog.probe(dict(op="models"), profile=probe_prof)
            assert res_m["windows"] == {"probe-m": 131072} and res_m["default_window"] == 1000000, res_m
        finally:
            with ai_http._STATE_LOCK:
                ai_http.MODEL_WINDOW_CACHE.pop(probe_ck, None)
        assert new["ref"] in {p["id"] for p in call("catalog")["rows"]}
        check_profile_probe(hub, new)
        try:
            call("config_save", version=cat["version"], ref=new["ref"], remove=True)
            raise AssertionError("未拦截并发配置更新")
        except ValueError:
            pass
        g = call("board")["board"]
        g["rooms"][1].update(delegate=True,profile="demo")
        g["rooms"][2].update(profile="demo")
        g["edges"].append(["one", "two"])
        g = call("save_board", board=g)
        def route(target="one", source="main"):
            return dict(source=source, target=target, revision=g["revision"])
        def run(message, kind="normal", **args):
            result = wait_for(call("queue", **route(), message=message, kind=kind, **args)["id"])
            assert not result.get("error"), result
            return call("history", **route())[-1]

        # 原图独立保存；跨画布不可读取，清空原会话不破坏独立副本。
        png = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk'
               '+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        row = run('查看图片', 'ask', files=[dict(name='样板.png', type='image/png', data=png)])
        assert png not in json.dumps(row)
        pic = row['pictures'][0]
        def original(pic, **extra):
            return call('chat_image', chat=pic['chat'], image=pic['image'], **extra)['data']
        assert original(pic) == png
        other_canvas = call('new_canvas', name='图片隔离', graph=g)['id']
        for invalid, kwargs in [(pic, dict(canvas=other_canvas)), (dict(pic, image='../board.json'), {})]:
            try:
                original(invalid, **kwargs)
                raise AssertionError('读取了不属于当前会话的图片')
            except (ValueError, FileNotFoundError):
                pass
        g = call('copy_room', target='one', revision=g['revision'], name='图片副本', history=True)
        duplicate = call('history', **route(g['rooms'][-1]['id']))[-1]['pictures'][0]
        assert duplicate['chat'] != pic['chat']
        call('clear_history', **route(), stamp=call('clear_history', **route())['stamp'])
        assert not (hub.main.folder / 'chat_images' / pic['chat']).exists()
        assert original(duplicate, small=True) == png
        print('会话图片隔离、复制与清空 OK')
        assert run("静默执行")["silent"]
        assert run("请求确认：请选择")["confirmation"]
        assert run("收到","ask")["answer"]
        with patch.object(runtime,"turn",side_effect=AssertionError("通知不能调用模型")):
            assert run("进度","notice")["pending"]
        assert run("委托：员工 02：查看课程")["result"]
        assert call("history",**route("two","one"))[-1]["sender"]=="员工 01"
        assert not call("history",**route("two"))
        assert parse('{"silent":true,"reply":"不应显示"}',"silent","")=={"silent":True}
        g["rooms"][1].update(context="shared",overrides={"main":"receive"})
        g = call("save_board",board=g)
        with patch.object(runtime,"turn",side_effect=AssertionError):
            assert run("仅接收","ask")["pending"]
        assert call("history",**route("one","two"))[-1]["pending"]
        g["rooms"][1].update(overrides={},level=2)
        g["areas"]=[dict(id="area",x=-300,y=0,w=260,h=200,name="测试",color="jade",folders=[str(folder)])]
        g = call("save_board",board=g)
        with patch.object(runtime,"turn",side_effect=[
                ('{"tool":"write_file","args":{"path":"sample.txt","content":"ok"}}',"","模拟"),
                ('{"result":"完成"}',"","模拟")]), patch.object(runtime.protocol,"parse",
                    side_effect=lambda raw,p,m,d: json.loads(raw)):
            job=call("queue",**route(),message="写入")["id"]
            approval=wait_for(job,True)["approval"]
            assert approval and not (folder/"sample.txt").exists()
            call("approve",id=job,approval=approval["id"],accept=True)
            assert wait_for(job)["status"]=="已完成"
            assert (folder/"sample.txt").read_text()=="ok"
        try:
            execute(g["rooms"][1],"read_file",dict(path="../bad"),None)
            raise AssertionError("越界路径未拦截")
        except ValueError:
            pass
        copy=call("new_canvas",graph=g,name="导入",imported=True)
        other=call("board",canvas=copy["id"])["board"]
        assert all(not r["profile"] and not r["level"] for r in other["rooms"])
        # 聊天创建、查询和取消计划：员工可照常使用委托与文件，后台按受限工具集执行。
        g = call('board')['board']
        def timer_turn(tool, args, approve=False):
            outputs = [json.dumps(dict(tool=tool, args=args)), '{"result":"完成"}']
            with patch.object(runtime, 'turn', side_effect=lambda *a: (outputs.pop(0), '', '模拟')), \
                    patch.object(runtime.protocol, 'parse', side_effect=lambda raw,*a: json.loads(raw)):
                tid = call('queue', **route(), message='处理定时计划')['id']
                row = wait_for(tid)
                if approve:
                    assert row['status'] == '等待授权' and '定时任务' in row['approval']['title'], row
                    call('approve', id=tid, approval=row['approval']['id'], accept=True)
                    row = wait_for(tid)
                assert row['status'] == '已完成', row
                return hub.main.tasks.load(tid)['nodes'][0]['steps']
        plan = dict(minutes=20, message='查询学习进度')
        timer_turn('schedule_task', plan, True)
        timer_turn('schedule_task', plan)
        assert len(call('timers')) == 1 and not call('timers', canvas=copy['id'])
        ident = call('timers')[0]['id']
        assert ident in str(timer_turn('list_schedules', {}))
        # 反向仅有普通发送权限的员工，不能管理上级的计划。
        peer = runtime.Job(hub.main, dict(source='main', target='two', message='查看计划'), g)
        node = peer.t['nodes'][0]
        _, grants, tools = peer._refresh_links('two', node, peer.rooms['two'])
        for op in ('schedule_task', 'list_schedules', 'cancel_schedule'):
            try:
                peer._run_tool_single(op, dict(target='员工 01', id=ident, **plan), node, peer.rooms['two'], 'two', grants)
                raise AssertionError('仅有发送权限却可管理对方计划')
            except ValueError as exc:
                assert '未授权' in str(exc), exc
        peer.t['scheduled'] = True
        elevated = dict(peer.rooms['two'], level=5, agent=True, delegate=True, mounts=[str(folder)])
        _, grants, tools = peer._refresh_links('two', node, elevated)
        for op in ('schedule_task', 'write_file', 'run_program'):
            try:
                peer._run_tool_single(op, {}, node, elevated, 'two', grants)
                raise AssertionError('越权的后台工具调用未被拒绝')
            except ValueError as exc:
                assert '未授权' in str(exc), exc
        def restricted(chat, message, folder, ctx):
            assert not set(ctx['tools']).intersection({'schedule_task', 'list_schedules', 'cancel_schedule',
                'write_file', 'list_files', 'read_file', 'run_program', 'create_room', 'request_task', 'send_message'})
            return '进度', '', '模拟'
        with patch.object(runtime, 'turn', side_effect=restricted):
            hub.timers[0]['next'] = 0
            hub.tick()
            assert wait_for(call('jobs')[-1]['id'])['status'] == '已完成'
        timer_turn('cancel_schedule', {'id': ident}, True)
        assert not call('timers')
        timer_turn('schedule_task', dict(target='员工 02', once=True, minutes=1, message='一次提醒'), True)
        assert hub.timers[0]['target'] == 'two'
        hub.timers[0]['next'] = 0
        hub.tick()
        assert wait_for(call('jobs')[-1]['id'])['status'] == '已完成' and not call('timers')
        call("schedule",target="two",message="查看课程",minutes=10)
        g=call("board")["board"]
        g["rooms"][2]["x"]+=30
        g=call("save_board",board=g)
        hub.timers[0]["next"]=0
        hub.tick()
        assert wait_for(call("jobs")[-1]["id"])["status"]=="已完成"
        g["rooms"][2]["level"]=1
        call("save_board",board=g)
        hub.timers[0]["next"]=0
        hub.tick()
        assert hub.timers[0].get("error")
        call("unschedule",id=hub.timers[0]["id"])
        assert not call("timers")
    finally:
        hub.close()



def check_native(folder):
    import threading
    from orchestra.bridge import handle
    from orchestra.stream import preview, run
    from orchestra.engine import turn
    from orchestra.native import declarations, native_call
    import ai_assist

    tools = {"request_task":"target,message","list_connections":""}
    args = {"target":"审查","message":"检查"}
    channel = folder / "channel"
    channel.mkdir()
    (channel/"context.json").write_text(json.dumps(dict(tools=tools,info={"connections":["审查"]})),"utf8")
    assert len(handle("tools/list",{},channel)["tools"])==2
    handle("tools/call",{"name":"request_task","arguments":args},channel)
    assert json.loads((channel/"action.json").read_text())["args"] == args
    assert preview('{"tool":"write_file","args":{"content":"私有"}}')==""
    assert preview('{"reply":"正在')=="正在"
    signals = []
    event = {"type":"agent_message_delta","delta":"回复"}
    ctx = dict(cancel=threading.Event(), delta=signals.append, log=signals.append)
    result = run([sys.executable,"-c","import sys;sys.stdin.read();print("+repr(json.dumps(event))+")"],
                 "codex",folder,"test",10,ctx)
    assert not result.returncode and signals==["回复"]
    wire = {"name":"request_task","arguments":json.dumps(args)}
    openai = dict(choices=[{"message":{"tool_calls":[{"function":wire}]}}])
    samples = {"openai":openai,
               "anthropic":{"content":[{"type":"tool_use","name":"request_task","input":args}]},
               "gemini":{"candidates":[{"content":{"parts":[{"functionCall":{"name":"request_task","args":args}}]}}]}}
    for kind, sample in samples.items():
        assert declarations(tools,kind)
        assert native_call(sample,kind)==dict(tool="request_task",args=args)
    profile=ai_assist.default_profile("custom")
    profile.update(base_url="https://example.org/v1",model="mock",api_key="offline")
    ctx.update(profile=profile,tools=tools,info={},notes="",policy="always")
    with patch("ai_assist.ai_http._send_stream",return_value=openai) as send:
        text, _, _ = turn(dict(provider="api",agent=False,history=[],memory=""),"检查",folder,ctx)
        assert json.loads(text)["args"]==args
        # 原生请求按名称稳定排序；校验完整声明及逆序输入，不只检查首项。
        declared = send.call_args.args[1]["tools"]
        assert [v['function']['name'] for v in declared] == sorted(tools)
        ctx['tools'] = dict(reversed(list(tools.items())))
        turn(dict(provider="api",agent=False,history=[],memory=""),"再次检查",folder,ctx)
        assert send.call_args.args[1]['tools'] == declared



def check_areas(folder):
    from orchestra import board, workspace, areas
    from orchestra.hub import Hub
    from orchestra.runtime import Job
    import ai_assist
    base = folder / "area-test"
    hub = Hub(Desk(base / "Orchestra"))
    try:
        oit = ai_assist.shared_config(str(base/"ai_config.json"), template=ai_assist.DEFAULT_TEMPLATE)
        catalog = hub.request(dict(op="catalog"))
        saved = hub.request(dict(op="config_save", name="区域 API", preset="custom",
                               version=catalog["version"],base_url="https://example.org/v1",
                               protocol="openai", model="offline"))
        ref=saved["ref"]
        cid=ref.removeprefix("oit:")
        assert oit.profile(cid)["model"]=="offline"
        assert oit.rename_config(cid,"测试读取")
        assert oit.save()
        assert any(p["id"]==ref and p["name"]=="测试读取" for p in hub.request(dict(op="catalog"))["rows"])
        folders = []
        for key in ("a","b","c"):
            directory=(base/key).resolve()
            directory.mkdir()
            (directory/"sample.txt").write_text("unique-"+key,"utf8")
            folders.append(str(directory))
        g=board.initial()
        r=g["rooms"][1]
        r.update(x=10,y=10,profile=ref)
        g["areas"]=[dict(id="a",x=-80,y=-80,w=180,h=140,name="开发",color="jade",folders=folders[:2]),
                    dict(id="b",x=0,y=0,w=180,h=140,name="素材",color="blue",folders=folders[1:])]
        g=hub.request(dict(op="save_board",board=g))
        scope=areas.effective(g,r)
        assert scope["mounts"]==folders and scope["level"]==1
        assert not areas.paths(g,dict(r,deny_files=True))
        assert "write_file" not in workspace.tools(scope,[])
        for bad in (dict(path="sample.txt"),dict(folder="D4",path="sample.txt"),dict(folder="D1",path="../b/sample.txt")):
            try:
                workspace.execute(scope,"read_file",bad,None)
                raise AssertionError("目录选择校验失败")
            except ValueError:
                pass
        req=dict(source="main",target="one",revision=g["revision"],message="请回答第三个目录的内容")
        key=board.route(g,req,hub.main.catalog)["id"]
        def packet(text):
            return {"choices":[{"message":{"role":"assistant","content":text}}]}
        fn=dict(name="read_file",arguments=json.dumps({"folder":"D3","path":"sample.txt"}))
        tool=dict(choices=[{"message":{"tool_calls":[{"function":fn}]}}])
        profile=hub.main.catalog.resolve(ref)
        profile["api_key"]="offline"
        with patch.object(hub.main.catalog,"resolve",return_value=profile), \
             patch("ai_assist.ai_http._send_stream",side_effect=[tool,packet('{"reply":"读取成功"}')]) as http:
            job=Job(hub.main,req,g)
            job.run()
            assert job.state["status"]=="已完成", job.state
            assert http.call_count==2
            assert "unique-c" in json.dumps(http.call_args.args[1])
            assert "unique-b" not in json.dumps(http.call_args.args[1])
        r["x"]=-10
        assert areas.paths(g,r)==folders[:2] and board.route(g,req,hub.main.catalog)["id"]!=key
        r["x"]=-160
        assert not areas.paths(g,r)
        assert "read_file" not in workspace.tools(areas.effective(g,r),[])
        r["x"]=0
        r["y"]=0
        assert len(areas.paths(g,r))==3
        g["areas"].clear()
        assert not areas.paths(g,r)
    finally:
        hub.close()



def check_http(folder):
    server = SimpleNamespace(host="127.0.0.1:7777", token="test", desk=Desk(folder))
    for method, token, status in (("GET", "", 200), ("POST", "", 403), ("POST", "test", 200)):
        path = "/" if method == "GET" else "/api"
        body = b'{"op":"list"}'
        headers = (f"{method} {path} HTTP/1.0\r\nHost: {server.host}\r\nOrigin: http://{server.host}\r\n"
                   f"X-Orchestra: {token}\r\nContent-Length: {len(body)}\r\n\r\n")
        response = BytesIO()
        connection = SimpleNamespace(makefile=lambda *a: BytesIO(headers.encode() + body),
                                     sendall=response.write)
        with patch.object(Handler, "log_message"):
            Handler(connection, ("127.0.0.1", 1), server)
        assert response.getvalue().startswith(f"HTTP/1.0 {status} ".encode())
        if method == "GET":
            assert b'/board.js' in response.getvalue() and b'/office.js' not in response.getvalue()


def check_encrypted_shared_config(folder):
    if sys.platform != "win32":
        return
    import config
    import securefile
    import ai_assist
    from ai_assist import ai_config
    from orchestra.hub import Hub

    saved_sf = (securefile._dir, securefile._key, securefile._strict, securefile._idx, securefile._on_tamper)
    saved_tampered = list(securefile.tampered)
    saved_cli = config.CLI_SUBSCRIPTION_ENABLED
    saved_configs = dict(ai_config._CONFIGS)
    dd = folder / "enc-oit"
    dd.mkdir()
    hub = None
    try:
        (dd / "ai_config.json").write_text(json.dumps({
            "provider": "cfgabc123",
            "order": ["cfgabc123"],
            "names": {"cfgabc123": "加密共享"},
            "profiles": {
                "cfgabc123": {
                    "base_url": "https://example.org/v1",
                    "model": "mock-enc",
                    "protocol": "openai",
                    "api_key": "",
                    "family": "other",
                    "kind": "api",
                    "command": "",
                    "effort": "auto",
                    "image_quality": "auto",
                    "strict_course": "off",
                    "preset": "custom",
                }
            },
            "assign": {},
            "tasks": {},
            "dismissed_cli": [],
            "model_help_seen": True,
        }, ensure_ascii=False), "utf-8")
        (dd / "app_settings.json").write_text(json.dumps({"effective": {"CLI_SUBSCRIPTION_ENABLED": 1}}), "utf-8")
        securefile.configure(str(dd))
        assert securefile.ensure_key()
        assert (dd / "ai_config.json").read_bytes().startswith(securefile.MAGIC)
        assert (dd / "app_settings.json").read_bytes().startswith(securefile.MAGIC)

        # 模拟新启动的 Orchestra 进程：未提前调用 securefile.configure。
        securefile._dir = securefile._key = securefile._idx = securefile._on_tamper = None
        securefile._strict = False
        del securefile.tampered[:]
        config.CLI_SUBSCRIPTION_ENABLED = 0
        ai_config._CONFIGS.clear()

        hub = Hub(Desk(dd / "Orchestra"))
        cat = hub.request(dict(op="catalog", force=True))
        assert any(r["id"] == "oit:cfgabc123" and r["name"] == "加密共享" for r in cat["rows"]), cat
        assert "claude_code" in cat["presets"], cat["presets"]
        assert isinstance(cat.get("available"), list)

        saved = hub.request(dict(op="config_save", name="新增加密", preset="custom",
                                version=cat["version"], base_url="https://example.org/v1",
                                protocol="openai", model="mock-new"))
        assert (dd / "ai_config.json").read_bytes().startswith(securefile.MAGIC)
        assert not securefile.tampered, securefile.tampered
        refreshed = hub.request(dict(op="catalog", force=True))
        assert saved["ref"] in {r["id"] for r in refreshed["rows"]}

        oit = ai_assist.shared_config(str(dd / "ai_config.json"), template=ai_assist.DEFAULT_TEMPLATE)
        assert oit.profile(saved["ref"].removeprefix("oit:"))["model"] == "mock-new"
        assert oit.save()
        assert (dd / "ai_config.json").read_bytes().startswith(securefile.MAGIC)
        assert not securefile.tampered, securefile.tampered
    finally:
        if hub is not None:
            hub.close()
        securefile._dir, securefile._key, securefile._strict, securefile._idx, securefile._on_tamper = saved_sf
        securefile.tampered[:] = saved_tampered
        config.CLI_SUBSCRIPTION_ENABLED = saved_cli
        ai_config._CONFIGS.clear()
        ai_config._CONFIGS.update(saved_configs)


def check_mcp():
    calls = [("initialize", {}), ("tools/list", {}), ("tools/call", {"name": "courses"})]
    lines = [json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) for i, (m, p) in enumerate(calls)]
    result = subprocess.run([sys.executable, "-m", "orchestra.bridge"], input="\n".join(lines),
                            text=True, capture_output=True, check=True, cwd=Path(__file__).resolve().parents[1])
    init, listing, reply = [json.loads(line)["result"] for line in result.stdout.splitlines()]
    assert "tools" in init["capabilities"] and len(listing["tools"]) == 2
    assert "音乐" in reply["content"][0]["text"]


if __name__ == "__main__":
    directory = Path(tempstore.mkdtemp("misc", prefix="orchestra-check-"))
    try:
        check(directory)
        check_http(directory)
        check_board(directory)
        check_studio(directory)
        check_native(directory)
        check_areas(directory)
        check_encrypted_shared_config(directory)
        check_mcp()
        print("Orchestra OK")
    finally:
        shutil.rmtree(directory)

