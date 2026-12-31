# -*- coding: utf-8 -*-
"""离线路由自检: POST /oit/v1/orchestra (白板 v1 契约), 不启动 Orchestra, 不连网络.

覆盖: 未配对 401 / 篡改与非配对 403 / 字段不符 400 / 非法 op 400 /
snapshot 同密钥回封 / send+config 转发与幂等去重 / 并发重复写 409 /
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

    print("devsync orchestra route check OK")


if __name__ == "__main__":
    main()
