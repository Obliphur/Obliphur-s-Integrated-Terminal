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

# 验证用量日志解析、汇总、脱敏落盘与清空
import tempfile
from ai_assist import usage_log

with tempfile.TemporaryDirectory() as td:
    lp = os.path.join(td, "ai_usage.jsonl")
    assert usage_log.record_entry(
        task="日常沟通", model="claude-sonnet-4", protocol="anthropic", effort="low",
        outcome="成功", elapsed_ms=1230, images=1, path=lp,
        usage={"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 200, "output_tokens": 300},
    )
    assert usage_log.record_entry(
        task="课程", model="gemini-3.5-flash", protocol="gemini", effort="high",
        outcome="成功", elapsed_ms=2500, path=lp,
        usage={"promptTokenCount": 1000, "cachedContentTokenCount": 600, "candidatesTokenCount": 400, "thoughtsTokenCount": 150},
    )
    assert usage_log.record_entry(
        task="日常沟通", model="gpt-5", protocol="openai", effort="medium",
        outcome="成功", elapsed_ms=800, path=lp,
        usage={"prompt_tokens": 500, "prompt_tokens_details": {"cached_tokens": 250}, "completion_tokens": 100,
               "completion_tokens_details": {"reasoning_tokens": 40}},
    )
    s = usage_log.summary(days=7, path=lp)
    assert s["total"]["calls"] == 3 and s["total"]["ok"] == 3
    assert s["total"]["input_tokens"] == 2700, s["total"]
    assert s["total"]["cached_tokens"] == 1750, s["total"]
    assert s["total"]["cache_write_tokens"] == 200, s["total"]
    assert s["total"]["output_tokens"] == 800, s["total"]
    assert s["total"]["reasoning_tokens"] == 190, s["total"]
    rep = usage_log.format_report(days=7, path=lp)
    assert "日常沟通" in rep and "课程" in rep and "claude-sonnet-4" in rep and "64.8%" in rep, rep
    assert usage_log.clear(path=lp) and not os.path.exists(lp)

print("ai_assist check OK")
