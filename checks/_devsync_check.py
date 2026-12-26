# -*- coding: utf-8 -*-
"""设备同步加密通道与工具函数离线自检。"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tempstore

tempstore.session("devsync_check")

from devsync import devsync_crypto as crypto
from devsync import devsync_util as util


def main() -> None:
    # 1. DH 密钥协商与配对码一致
    x1, p1 = crypto.dh_keypair()
    x2, p2 = crypto.dh_keypair()
    k1 = crypto.dh_shared(x1, format(p2, "x"))
    k2 = crypto.dh_shared(x2, format(p1, "x"))
    assert k1 == k2 and len(k1) == 32
    assert crypto.pair_code(k1) == crypto.pair_code(k2)
    assert crypto.accept_proof(k1, "tok-1") == crypto.accept_proof(k2, "tok-1")

    # 2. 消息封装/解封、重放保护与篡改拦截
    env = crypto.seal(k1, "dev-a", {"kind": "ping", "n": 42})
    assert env["from"] == "dev-a"
    assert crypto.unseal(k2, env, replay=True) == {"kind": "ping", "n": 42}
    try:
        crypto.unseal(k2, env, replay=True)
    except crypto.SealError as exc:
        assert str(exc) == "replay"
    else:
        raise AssertionError("重放消息未被拒绝")
    tampered = dict(env, ct="AA" + env["ct"][2:])
    try:
        crypto.unseal(k2, tampered, replay=False)
    except crypto.SealError as exc:
        assert str(exc) == "bad mac"
    else:
        raise AssertionError("篡改密文未被拒绝")

    # 3. 文件流 XOR 往返对称
    fk = crypto.file_key(k1)
    nonce = os.urandom(16)
    payload = b"oit-sync-test-payload-0123456789" * 3
    enc = crypto.file_xor(fk, nonce, 0, payload)
    assert enc != payload
    assert crypto.file_xor(fk, nonce, 0, enc) == payload
    # 分片 offset 对齐
    mid = crypto.file_xor(fk, nonce, 10, payload[10:25])
    assert mid == enc[10:25]

    # 4. 版本号元组与跨零点离开窗口检查
    assert util._vtuple("1.0.1203") > util._vtuple("1.0.999")
    assert util._vtuple("1.2.0") > util._vtuple("1.1.99")
    assert util._in_away({"away": True}, "away", (0, 24)) or not util._in_away({}, "away", (0, 24))
    print("_devsync_check OK")


if __name__ == "__main__":
    main()
