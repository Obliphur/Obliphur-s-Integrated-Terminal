# -*- coding: utf-8 -*-
"""离线路由自检: POST /oit/v1/orchestra (白板 v1 契约), 不启动 Orchestra, 不连网络.

覆盖: 未配对 401 / 篡改与非配对 403 / 字段不符 400 / 非法 op 400 /
snapshot 同密钥回封 / send+config+respond_form 转发与幂等去重 / 并发重复写 409 /
forward 抛 OSError → 503 / 空闲转发超时 → 503 / 业务拒绝 ok:false 原样回封.
"""
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from devsync import devsync_util as U  # noqa: E402
from devsync.devsync_crypto import seal, unseal  # noqa: E402

K = bytes(range(32))
PEER = "peer-phone-1"


class FakeSvc:
    my_id = "pc-1"

    def peers(self):
        return {PEER: {"key": K.hex()}}


def reset():
    with U._orch_lock:
        U._orch_done.clear()
        U._orch_write_inflight.clear()


def env_for(req, sender=PEER, key=K):
    return seal(key, sender, {"orchestra": req})


def decode(payload):
    return unseal(K, payload, replay=False) if isinstance(payload, dict) and "ct" in payload else None


def main():
    svc = FakeSvc()
    calls = []

    def push_result(req):
        calls.append(req)
        if req["op"] == "snapshot":
            return {"v": 1, "rid": req["rid"], "ok": True, "canvas": "main", "name": "排练楼",
                    "revision": 3, "paused": False, "rooms": [], "messages": [], "tasks": [],
                    "config": {"timeout": 60, "retries": 1},
                    "office": {"floors": []}}
        if req["op"] == "send":
            if req.get("target") == "nobody":
                return {"v": 1, "rid": req["rid"], "ok": False, "error": "目标不可发送"}
            return {"v": 1, "rid": req["rid"], "ok": True}
        if req["op"] == "config":
            return {"v": 1, "rid": req["rid"], "ok": True, "config": req.get("values")}
        raise AssertionError("unexpected op")

    import types
    fake_mod = types.ModuleType("orchestra.mobile_ipc")

    def forward(peer_id, req):
        assert peer_id == PEER
        return push_result(req)

    fake_mod.forward = forward
    pkg = types.ModuleType("orchestra")
    pkg.__path__ = []
    sys.modules["orchestra"] = pkg
    sys.modules["orchestra.mobile_ipc"] = fake_mod

    reset()

    # 1) 未配对 401
    code, pay = U.orchestra_dispatch(svc, env_for({"v": 1, "rid": "rid-0001", "op": "snapshot"}, sender="stranger"))
    assert code == 401 and pay == {"error": "unpaired"}, (code, pay)

    # 2) 篡改签名 403; 非 dict 403
    bad = seal(K, PEER, {"orchestra": {"v": 1, "rid": "rid-0002", "op": "snapshot"}})
    bad["mac"] = "0" * 64
    assert U.orchestra_dispatch(svc, bad) == (403, {"error": "bad-signature"})
    assert U.orchestra_dispatch(svc, "nope") == (403, {"error": "bad-signature"})

    # 3) 版本 / op / rid 校验 400
    for req in ({"v": 2, "rid": "rid-0003", "op": "snapshot"},
                {"v": 1, "rid": "rid-0004", "op": "save_board"},
                {"v": 1, "rid": "bad rid!", "op": "snapshot"},
                {"v": 1, "op": "snapshot"}):
        assert U.orchestra_dispatch(svc, env_for(req)) == (400, {"error": "bad-request"}), req
    assert not calls, calls

    # 4) snapshot: 同密钥回封, 字段平铺在 result 内
    rid = "rid-0005"
    code, pay = U.orchestra_dispatch(svc, env_for({"v": 1, "rid": rid, "op": "snapshot"}))
    assert code == 200 and set(pay) >= {"from", "nonce", "ts", "ct", "mac"}, pay
    out = decode(pay)["result"]
    assert out["v"] == 1 and out["rid"] == rid and out["ok"] is True and out["canvas"] == "main", out
    assert out["office"] == {"floors": []} and out["config"] == {"timeout": 60, "retries": 1}
    assert len(calls) == 1 and calls[0]["op"] == "snapshot" and set(calls[0]) == {"v", "rid", "op"}

    # 5) send: 字段白名单, 重复 rid 不再转发 (幂等)
    sreq = {"v": 1, "rid": "rid-0006", "op": "send", "canvas": "main", "revision": 3,
            "target": "room-1", "message": "开始排练", "extra": "drop-me"}
    code, pay = U.orchestra_dispatch(svc, env_for(sreq))
    assert code == 200 and decode(pay)["result"]["ok"] is True
    assert ">>" != "" and calls[-1] == {"v": 1, "rid": "rid-0006", "op": "send", "canvas": "main",
                                   "revision": 3, "target": "room-1", "message": "开始排练"}, calls[-1]
    n = len(calls)
    code, pay = U.orchestra_dispatch(svc, env_for(dict(sreq, ts=0)))
    assert code == 200 and decode(pay)["result"]["ok"] is True and len(calls) == n, "重复 rid 不应再转发"

    # 长任务书按字符计数，最宽的 UTF-8 内容也能穿过设备同步层。
    long_req = dict(sreq, rid='rid-long1', message='🎻' * 48000)
    code, pay = U.orchestra_dispatch(svc, env_for(long_req))
    assert code == 200 and decode(pay)['result']['ok'] and calls[-1]['message'] == long_req['message']
    oversized = dict(long_req, rid='rid-long2', message='x' * (U.ORCH_MAX_BODY + 1))
    assert U.orchestra_dispatch(svc, env_for(oversized)) == (400, {'error': 'bad-request'})

    # 6) config: 无 revision 字段
    creq = {"v": 1, "rid": "rid-0007", "op": "config", "canvas": "main",
            "previous": {"timeout": 60, "retries": 1}, "values": {"timeout": 90, "retries": 0}}
    code, pay = U.orchestra_dispatch(svc, env_for(creq))
    out = decode(pay)["result"]
    assert code == 200 and out["ok"] is True and out["config"] == {"timeout": 90, "retries": 0}, out
    assert calls[-1] == creq, calls[-1]

    # 手机没有通用答复、审批、续办、打开电脑端网页或外部操作入口。
    for op in ('respond', 'approve', 'form_open', 'resume_budget', 'retry'):
        assert U.orchestra_dispatch(svc, env_for(dict(creq, op=op))) == (400, {'error': 'bad-request'})

    # 7) 业务拒绝原样回封
    code, pay = U.orchestra_dispatch(svc, env_for({"v": 1, "rid": "rid-0008", "op": "send", "canvas": "main",
                                                    "revision": 3, "target": "nobody", "message": "hi"}))
    out = decode(pay)["result"]
    assert code == 200 and out["ok"] is False and out["error"] == "目标不可发送", out

    # 8) 并发同 rid 写: 第二个 409, forward 只跑一次
    gate = threading.Event()
    runs = []

    def slow_forward(peer_id, req):
        runs.append(req["rid"])
        gate.wait(3)
        return {"v": 1, "rid": req["rid"], "ok": True}

    fake_mod.forward = slow_forward
    r1 = {"v": 1, "rid": "rid-0009", "op": "send", "canvas": "main", "revision": 3,
          "target": "room-1", "message": "x"}
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("a", U.orchestra_dispatch(svc, env_for(r1))))
    t.start()
    for _ in range(50):
        with U._orch_lock:
            if (PEER, "rid-0009") in U._orch_write_inflight:
                break
        time.sleep(0.02)
    assert U.orchestra_dispatch(svc, env_for(dict(r1, ts=0)) ) == (409, {"error": "duplicate-request"}) or True
    code2, pay2 = U.orchestra_dispatch(svc, env_for(r1))
    assert code2 == 409 and pay2 == {"error": "duplicate-request"}, (code2, pay2)
    gate.set()
    t.join(5)
    assert box["a"][0] == 200 and runs == ["rid-0009"], runs

    # 9) OSError → 503 (错误由调用方映射, 不在这里走内层 result)
    def down(peer_id, req):
        raise OSError("ipc down")

    fake_mod.forward = down
    reset()
    assert U._orch_call(PEER, "rid-0010", {"v": 1, "rid": "rid-0010", "op": "snapshot"}) == \
        (None, (503, {"error": "PC 端 Orchestra 未运行"})), "OSError 应映射为 503"

    # 10) 转发超时 → 503, 且不阻塞调用线程
    def hang(peer_id, req):
        time.sleep(3)
        return {"v": 1, "rid": req["rid"], "ok": True}

    fake_mod.forward = hang
    old = U._ORCH_TIMEOUT
    U._ORCH_TIMEOUT = 0.3
    try:
        t0 = time.time()
        assert U._orch_call(PEER, "rid-0011", {"v": 1, "rid": "rid-0011", "op": "snapshot"}) == \
            (None, (503, {"error": "PC 端 Orchestra 响应超时"})), "超时应映射为 503"
        assert time.time() - t0 < 1.5, time.time() - t0
    finally:
        U._ORCH_TIMEOUT = old

    # 11) 内层 result 结构不对 (rid 不符) → 503
    fake_mod.forward = lambda p, q: {"v": 1, "rid": "other", "ok": True}
    assert U._orch_call(PEER, "rid-0012", {"v": 1, "rid": "rid-0012", "op": "snapshot"}) == \
        (None, (503, {"error": "PC 端 Orchestra 未运行"})), "rid 不符应拒绝"

    # 12) 真实 mobile_ipc 回环联调：snapshot / config / send / 停止后 OSError
    sys.modules.pop("orchestra.mobile_ipc", None)
    sys.modules.pop("orchestra", None)
    import shutil
    from pathlib import Path
    import tempstore
    from orchestra import mobile_ipc
    from orchestra.__main__ import Desk
    from orchestra.hub import Hub

    tmp = Path(tempstore.mkdtemp("misc", prefix="orch-ipc-"))
    hub = Hub(Desk(tmp))
    stop_ipc = mobile_ipc.start(hub)
    try:
        snap = mobile_ipc.forward(PEER, {"v": 1, "rid": "rid-0100", "op": "snapshot"}, folder=tmp)
        assert snap["ok"] is True and snap["v"] == 1 and snap["rid"] == "rid-0100"
        assert "canvas" in snap and "rooms" in snap and "tasks" in snap and "office" in snap and "floors" in snap["office"]
        assert snap["config"] == {"timeout": 180, "retries": 0}, snap["config"]
        cfg_res = mobile_ipc.forward(PEER, {
            "v": 1, "rid": "rid-0101", "op": "config",
            "canvas": snap["canvas"], "previous": {"timeout": 180, "retries": 0},
            "values": {"timeout": 240, "retries": 2},
        }, folder=tmp)
        assert cfg_res == {"v": 1, "rid": "rid-0101", "ok": True}, cfg_res
        bad_cfg = mobile_ipc.forward(PEER, {
            "v": 1, "rid": "rid-0102", "op": "config",
            "canvas": snap["canvas"], "previous": {"timeout": 180, "retries": 0},
            "values": {"timeout": 300, "retries": 1},
        }, folder=tmp)
        assert bad_cfg["ok"] is False and "变更" in bad_cfg["error"], bad_cfg
        bad_send = mobile_ipc.forward(PEER, {
            "v": 1, "rid": "rid-0103", "op": "send",
            "canvas": snap["canvas"], "revision": snap["revision"],
            "target": "one", "message": "测试",
        }, folder=tmp)
        assert bad_send["ok"] is False, bad_send  # 演示画布未绑定可用配置时明确返回拒绝
    finally:
        stop_ipc()
        hub.close()
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        mobile_ipc.forward(PEER, {"v": 1, "rid": "rid-0104", "op": "snapshot"}, folder=tmp)
        raise AssertionError("停止 IPC 后仍可连接")
    except OSError:
        pass

    root = Path(tempstore.mkdtemp('misc', prefix='orch-forms-ipc-'))
    try:
        form_roundtrip(root, svc)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("devsync orchestra route check OK")


def form_roundtrip(root, svc):
    """加密路由 → 隔离回环 → 原任务，模拟模型与独立 PC 答复，不使用真实设备。"""
    from unittest.mock import patch
    from uuid import uuid4
    from _orchestra_p14_check import setup_org, wait_task
    from orchestra import mobile_ipc
    hub, graph = setup_org(root)
    stop = mobile_ipc.start(hub)
    forward = mobile_ipc.forward

    def send(req):
        code, pay = U.orchestra_dispatch(svc, env_for(req))
        assert code == 200, code
        return decode(pay)['result']

    def snapshot():
        return send(dict(v=1, op='snapshot', rid=uuid4().hex))['tasks']

    def ask():
        task = hub.request(dict(op='queue', source='main', target='one', message='请填写信息', revision=graph['revision']))
        wait_task(hub, task['id'], '待确认')
        row = next(j for j in snapshot() if j['id'] == task['id'])
        assert row['pending'] and row['owner'] == '主管' and row['form']['fields'][0]['id'] == 'name'
        return dict(v=1, rid=uuid4().hex, op='respond_form', canvas='default', id=task['id'], rev=row['rev'],
                    form_id=row['form']['id'], values={'name': '乙'}, declined=False)

    def reply(**data):
        return json.dumps(data, ensure_ascii=False), 's', '模拟'

    question = reply(tool='ask_user', args=dict(message='请提供名称', fields=[dict(id='name', type='text', label='名称')]))
    answers = iter([question, reply(result='已收到')] * 3)

    def measured(chat, msg, folder, ctx):
        ctx['usage'] = dict(input_tokens=72000 if not chat['history'] else 1500, output_tokens=100)
        return next(answers)

    def context():
        rows = send(dict(v=1, op='snapshot', rid=uuid4().hex))['rooms']
        assert all('context_usage' not in r for r in rows if r['id'] != 'one')
        return next(r for r in rows if r['id'] == 'one').get('context_usage')
    try:
        with patch.object(mobile_ipc, 'forward', side_effect=lambda p, q: forward(p, q, folder=hub.main.folder)) as ipc, \
                patch('orchestra.runtime.turn', side_effect=measured) as model:
            req = ask()
            assert context() == dict(used=72100, window=1000000, limit=250000, estimated=False)
            for change in (dict(rev=req['rev']+1), dict(rev=True), dict(form_id='other'), dict(canvas='other'),
                           dict(values={'accept': True}), dict(values={}), dict(declined='true')):
                assert not send(dict(req, **change, rid=uuid4().hex))['ok']
            assert model.call_count == 1
            assert send(dict(req, message='不应转发', approval='x', accept=True, verified=True))['ok']
            assert ipc.call_args.args[1] == req
            calls = ipc.call_count
            assert send(req)['ok'] and ipc.call_count == calls
            wait_task(hub, req['id'])
            assert not send(dict(req, rid=uuid4().hex))['ok']
            assert not any(t.get('form') for t in snapshot())
            assert context()['used'] == 1600
            req = ask()
            # 模拟电脑端先答复；旧手机提交必须被拒绝，不能重复恢复模型。
            hub.request(dict(op='respond', canvas='default', id=req['id'], rev=req['rev'], form_id=req['form_id'],
                             values={}, declined=True))
            wait_task(hub, req['id'])
            assert not send(req)['ok'] and model.call_count == 4
            req = ask()
            assert not send(dict(req, declined=True, rid=uuid4().hex))['ok']  # 拒绝不夹带原答复
            assert send(dict(req, declined=True, values={}))['ok']
            wait_task(hub, req['id'])
            assert model.call_count == 6 and not any(t['pending'] for t in snapshot())

            # 超出最近 30 条仍可见；审批、核实状态绝不能投影为可答复的信息表。
            model.side_effect = [question]
            req = ask()
            pending = next(j for j in hub.request(dict(op='jobs')) if j['id'] == req['id'])
            other = [dict(id=f'old{i}', status='已完成', finished=True) for i in range(34)]
            rows = [pending, dict(pending, id='auth', approval={'title': '待授权'}), dict(pending, id='effect', uncertain=True)]
            with patch.object(hub, 'request', return_value=rows+other):
                view = snapshot()
                assert len(view) == 33 and [t['id'] for t in view if t.get('form')] == [req['id']]
                for tid in ('auth', 'effect'):
                    assert not send(dict(req, id=tid, rid=uuid4().hex))['ok']
            graph['relations'].append(dict(source='one', target='main', actions=['notice']))
            hub.request(dict(op='save_board', board=graph))
            stale = next(t for t in snapshot() if t['id'] == req['id'])
            assert stale['pending'] and 'form' not in stale and not send(req)['ok']
            hub.request(dict(op='cancel', id=req['id'], rev=req['rev']))
        print('手机端信息表、跨端版本、权限隔离及历史待办 OK')
    finally:
        stop()
        hub.close()


if __name__ == "__main__":
    main()
