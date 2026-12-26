# -*- coding: utf-8 -*-
"""合约词条板模型与前端布局数据检查（零 Tkinter）。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("contract_board_check")

import config
config.UI_SCALE = 1.0
import contract as C
from pages.contract_model import ContractModel

c = C.Contract(tempfile.mkdtemp())
model = ContractModel(None, c)

# 翻页 / 分页 / 全部词条完整分布到各页 tiles 中
assert model.pages == C.PAGES, model.pages
assert model._page_count() == len(C.PAGES) + 1
seen_tiles = 0
for i in range(len(model.pages)):
    model.page = i
    st = model.web_model()
    a, b = model.pages[i]
    want = sum(1 for t in C.TERMS if a <= C.LAYOUT[t[0]][0] < b)
    assert len(st["tiles"]) == want, (i, len(st["tiles"]), want)
    for tile in st["tiles"]:
        assert tile["preview"] == C.level_of(C.clean_terms([tile["id"]], prereq=True))
    assert not c.draft
    seen_tiles += len(st["tiles"])
assert seen_tiles == len(C.TERMS), (seen_tiles, len(C.TERMS))
assert model.pages[1] == (C.PAGE_SPLIT, C.PAGE_SPLIT + 10)

# 高机动 / 禁足 前置依赖与草稿增删
assert C.BY_ID["move"][3] == "目标:高机动" and C.BY_ID["confine"][3] == "目标:禁足"
model._toggle("gaze")
assert "gaze" in c.draft, c.draft
model._toggle("move")
assert "move" in c.draft, c.draft
before = list(c.draft)
for i in range(len(model.pages)):
    model.page = i
    for tile in model.web_model()["tiles"]:
        tid = tile["id"]
        if C.blocked_by(tid, before):
            assert tile["conflict"] and tile["preview"] is None
        else:
            candidate = [t for t in before if t != tid] if tid in before else before + [tid]
            assert tile["preview"] == C.level_of(C.clean_terms(candidate, prereq=True))
assert before == c.draft
model.locked_fn = lambda: True
assert all(t["preview"] is None for t in model.web_model()["tiles"])
model.locked_fn = lambda: False
model._toggle("confine")
assert "confine" in c.draft, c.draft
model._toggle("move")
assert "move" not in c.draft and "confine" in c.draft

assert C.BY_ID["seal"][4] == "无法修改已经被填写的格子 (包括自动填写和手动填写); 每次完成填写时, 另外随机封锁两个可以封锁的格子"

# 组合页完整暴露
model.page = model._page_count() - 1
st = model.web_model()
assert st["combo_page"] is True
assert len(st["combos"]) == len(C.COMBOS)
assert all(cb.get("name") and cb.get("need") for cb in st["combos"])

print("contract board check OK")
