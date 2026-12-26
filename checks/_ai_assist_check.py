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
import subprocess
from unittest.mock import patch
from ai_assist import ai_cli, usage_log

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
    assert s["total"]["output_tokens"] == 950, s["total"]
    assert s["total"]["reasoning_tokens"] == 190, s["total"]
    rep = usage_log.format_report(days=7, path=lp)
    assert "日常沟通" in rep and "课程" in rep and "claude-sonnet-4" in rep and "64.8%" in rep, rep
    assert "【三大类汇总" in rep, rep
    s_comm = usage_log.summary(days=7, category="comm", path=lp)
    assert s_comm["total"]["calls"] == 2 and s_comm["total"]["input_tokens"] == 1700, s_comm
    s_course = usage_log.summary(days=7, category="course", path=lp)
    assert s_course["total"]["calls"] == 1 and s_course["total"]["input_tokens"] == 1000, s_course
    rep_course = usage_log.format_report(days=7, category="course", path=lp)
    assert "视图：课程" in rep_course and "日常沟通" not in rep_course and "gemini-3.5-flash" in rep_course, rep_course
    assert usage_log.clear(path=lp) and not os.path.exists(lp)

    with open(lp, "w", encoding="utf-8") as f:
        f.write('{"protocol":"gemini","output_tokens":100,"reasoning_tokens":900}\n')
    assert "90.0%" in usage_log.format_report(days=0, path=lp)

    events = ('{"item":{"type":"agent_message","text":"ok"}}\n'
              '{"type":"turn.completed","usage":{"input_tokens":120,"cached_input_tokens":80,"output_tokens":30}}')
    with patch.object(ai_cli, "command_path", return_value="mock"), \
            patch.object(ai_cli, "_label", return_value="Codex"), \
            patch.object(ai_cli, "capabilities", return_value={}), \
            patch.object(ai_cli, "_run_cli") as run, patch.object(usage_log, "record_entry") as log:
        def ask():
            return ai_cli.chat_messages({}, "", [{"role": "user", "content": "test"}])
        run.return_value = subprocess.CompletedProcess([], 0, events)
        assert ask() == "ok" and log.call_count == 1
        stats = usage_log.parse_usage(log.call_args.kwargs["usage"])
        assert (stats["input_tokens"], stats["cached_tokens"], stats["output_tokens"]) == (120, 80, 30)
        for exc in (subprocess.TimeoutExpired("mock", 10), FileNotFoundError(), OSError()):
            log.reset_mock()
            run.side_effect = exc
            try:
                ask()
            except ai_assist.AIError:
                pass
            else:
                raise AssertionError("未报告 CLI 失败")
            assert log.call_count == 1 and log.call_args.kwargs["outcome"] in ("超时", "未找到客户端", "启动失败")

    from course import course_ai
    teacher = course_ai.CourseAIStore(td)
    teacher._state["context"]["exchanges"] = [
        dict(id=1, course="math", prompt="旧问题", reply="旧回答", image_refs=[{"sha256": "a" * 64}])]
    ctx = dict(course="math", course_label="数学", media_store=object())
    with patch.object(course_ai, "_read_history_image_bytes", return_value=(b"mock", "image/png")) as read:
        _, msgs = teacher.build_teacher_messages(**ctx, teacher_profile={"supports_vision": False})
        assert not read.called and "旧问题" in msgs[0]["content"]
        with patch.object(teacher, "resolve_role_profile", return_value={"protocol": "openai"}), \
                patch.object(course_ai, "call_model_text", side_effect=[ValueError("不支持图片"), "ok"]) as call:
            teacher.ask_teacher(**ctx, prompt="追问")
            before, after = [c.args[2] for c in call.call_args_list]
            assert isinstance(before[0]["content"], list) and "旧问题" in after[0]["content"]
            assert all(isinstance(m["content"], str) for m in after)
            assert "追问" in after[-1]["content"]

print("ai_assist check OK")
