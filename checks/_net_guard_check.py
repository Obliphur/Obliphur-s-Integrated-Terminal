# -*- coding: utf-8 -*-
"""联网守护与双端共享网络规则测试向量自检。"""

from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tempstore

tempstore.session("net_guard_check")

import net_guard
from netproxy.rules import RuleStore, WHITE_DOMAINS, BLACK_DOMAINS


def _check_shared_vectors() -> None:
    vec_path = os.path.join(ROOT, "defaults", "net_rule_vectors.json")
    with open(vec_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    lists = data["lists"]
    with tempfile.TemporaryDirectory() as td:
        store = RuleStore(os.path.join(td, "rules.json"))
        store.dev_getter = lambda: True
        for d in lists.get("white_domains") or ():
            store.add(WHITE_DOMAINS, d)
        for d in lists.get("black_domains") or ():
            store.add(BLACK_DOMAINS, d)
        for case in data["cases"]:
            allow, reason = store.decide(case["host"], "", bool(case["online"]), case["mode"])
            assert (allow, reason) == (bool(case["allow"]), case["reason"]), (
                f"向量 {case['name']} 不匹配: got {(allow, reason)}, expected {(case['allow'], case['reason'])}"
            )


def main() -> None:
    res = net_guard._selftest()
    assert "OK" in str(res), res
    _check_shared_vectors()
    print("_net_guard_check OK")


if __name__ == "__main__":
    main()
