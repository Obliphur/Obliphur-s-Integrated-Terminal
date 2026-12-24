"""AI 名单建议 / 模型调用离线自检（含三种协议的流式重建与正文预览过滤）。"""

import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore

tempstore.session("ai_assist_check")

import ai_assist

with contextlib.redirect_stderr(io.StringIO()):
    result = ai_assist._selftest()
assert result == "ai_assist selftest OK", result
print("ai_assist check OK")
