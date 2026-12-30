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

    # Stage 1: Codex 无回答 JSONL 禁止原样透传；多条事件去重并只取末态终态答复；resume 保留 thread_id 与 context_reason
    with patch.object(ai_cli, "command_path", return_value="mock"), \
            patch.object(ai_cli, "_label", return_value="Codex"), \
            patch.object(ai_cli, "capabilities", return_value={}), \
            patch.object(ai_cli, "_run_cli") as run, patch.object(usage_log, "record_entry") as log:
        empty_jsonl = '{"type":"thread.started","thread_id":"th_1"}\n{"type":"turn.completed","usage":{"input_tokens":50,"output_tokens":0}}'
        run.return_value = subprocess.CompletedProcess([], 0, empty_jsonl)
        try:
            ai_cli.chat_messages({"model": "gpt-5"}, "sys", [{"role": "user", "content": "hi"}])
        except ai_assist.AIError as exc:
            assert exc.kind == "format"
        else:
            raise AssertionError("Codex 无回答时不应把原始 JSONL 当成答复返回")
        assert log.call_count == 1 and log.call_args.kwargs["outcome"] == "失败"
        assert log.call_args.kwargs["context_reason"] == "stateless"
        assert usage_log.parse_usage(log.call_args.kwargs["usage"])["input_tokens"] == 50

        multi_jsonl = "\n".join([
            '{"type":"thread.started","thread_id":"th_9"}',
            '{"type":"item.started","item":{"id":"m1","type":"agent_message","text":"草稿"}}',
            '{"type":"item.completed","item":{"id":"m1","type":"agent_message","text":"中间说明"}}',
            '{"type":"item.updated","item":{"id":"m2","type":"agent_message","text":"半成品"}}',
            '{"type":"item.completed","item":{"id":"m2","type":"agent_message","text":"最终答案"}}',
            '{"type":"turn.completed","usage":{"input_tokens":90,"cached_input_tokens":40,"output_tokens":15}}',
        ])
        sstore = {}
        run.return_value = subprocess.CompletedProcess([], 0, multi_jsonl)
        log.reset_mock()
        r1 = ai_cli.chat_messages({"model": "gpt-5"}, "sys", [{"role": "user", "content": "q1"}],
                                  session_store=sstore, session_key="k1")
        assert r1 == "最终答案", r1
        assert sstore["k1"]["id"] == "th_9" and sstore["k1"]["model"] == "gpt-5"
        assert log.call_args.kwargs["context_reason"] == "new_session"

        resume_jsonl = '{"type":"item.completed","item":{"id":"m3","type":"agent_message","text":"续接成功"}}\n{"type":"turn.completed","usage":{"input_tokens":40,"cached_input_tokens":30,"output_tokens":10}}'
        run.return_value = subprocess.CompletedProcess([], 0, resume_jsonl)
        log.reset_mock()
        r2 = ai_cli.chat_messages({"model": "gpt-5"}, "sys", [{"role": "user", "content": "q2"}],
                                  session_store=sstore, session_key="k1")
        assert r2 == "续接成功" and sstore["k1"]["id"] == "th_9"
        assert log.call_args.kwargs["context_reason"] == "reused"

        log.reset_mock()
        ai_cli.chat_messages({"model": "gpt-5-mini"}, "sys", [{"role": "user", "content": "q3"}],
                             session_store=sstore, session_key="k1")
        assert log.call_args.kwargs["context_reason"] == "model_changed"

        sstore["k1"] = {"id": "th_9", "model": "gpt-5", "sig": "old"}
        log.reset_mock()
        ai_cli.chat_messages({"model": "gpt-5"}, "sys-changed", [{"role": "user", "content": "q4"}],
                             session_store=sstore, session_key="k1")
        assert log.call_args.kwargs["context_reason"] == "system_changed"

    # Stage 2: 用量日志 v3 效率/损耗/趋势/周期与预警指标
    lp3 = os.path.join(td, "v3_usage.jsonl")
    usage_log.save_settings({"cycle_mode": "days", "cycle_days": 7, "daily_token_budget": 1000, "large_context_threshold": 600}, path=lp3)
    assert usage_log.record_entry(
        task="课程", model="gpt-5", protocol="cli", effort="high", outcome="成功", elapsed_ms=900,
        usage={"input_tokens": 700, "input_tokens_details": {"cached_tokens": 350}, "output_tokens": 100},
        is_course=True, context_reason="reused", path=lp3,
    )
    assert usage_log.record_entry(
        task="记忆整理", model="gpt-5", protocol="openai", effort="low", outcome="失败", elapsed_ms=200,
        usage={"prompt_tokens": 300, "completion_tokens": 50}, context_reason="system_changed", path=lp3,
    )
    assert usage_log.record_question_done(course="oep", question_id="q-101", path=lp3)
    assert usage_log.record_question_done(course="oep", question_id="q-101", path=lp3)  # 同题去重
    assert usage_log.record_study_seconds(1800, course="oep", path=lp3)
    s3 = usage_log.summary(days=7, cycle=True, path=lp3)
    assert s3["questions_done"] == 1 and s3["avg_tokens_per_question"] == 800.0, s3
    assert s3["study_hours"] == 0.5 and s3["avg_tokens_per_study_hour"] == 1600.0, s3
    assert s3["background"]["calls"] == 1 and s3["retry_failed"]["calls"] == 1, s3
    assert s3["context_reasons"]["reused"] == 1 and s3["context_reasons"]["system_changed"] == 1, s3
    assert len(s3["warnings"]) == 2 and len(s3["large_context_calls"]) == 1, s3["warnings"]
    rep3 = usage_log.format_report(cycle=True, path=lp3)
    assert "不等同于官方 Plus 剩余额度" in rep3 and "单道题平均消耗" in rep3 and "有效学习小时消耗" in rep3, rep3
    assert "会话复用 1" in rep3 and "后台任务消耗" in rep3 and "重试与失败消耗" in rep3, rep3

    # Stage 3: 自适应多路批改（1路高置信 / 2路一致 / 3路冲突仲裁）
    with patch.object(teacher, "resolve_role_profile", return_value={"protocol": "openai", "model": "gpt-5"}):
        with patch.object(course_ai, "call_model_text", return_value="回答正确！\n[[AUTO_REVIEW: confidence=high; need_second=false; reason=明确]]") as c1:
            r_auto1 = teacher.ask_teacher(course="math", course_label="数学", prompt="1+1=?", review_mode="auto")
            assert c1.call_count == 1 and r_auto1["review_meta"]["calls"] == 1
            assert not r_auto1["review_meta"]["escalated"] and "AUTO_REVIEW" not in r_auto1["exchange"]["reply"]
        with patch.object(course_ai, "call_model_text", side_effect=[
            "解题正确，但字迹有点模糊。\n[NEXT_READY]\n[[AUTO_REVIEW: confidence=medium; need_second=true; reason=手写歧义]]",
            "核对正确，步骤完整。\n[NEXT_READY]\n[[AUTO_REVIEW: confidence=high; need_second=false; reason=一致]]",
        ]) as c2:
            r_auto2 = teacher.ask_teacher(course="math", course_label="数学", prompt="求解过程见图", image_data="data:image/png;base64," + "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", review_mode="auto")
            assert c2.call_count == 2 and r_auto2["review_meta"]["calls"] == 2
            assert r_auto2["review_meta"]["escalated"] and not r_auto2["review_meta"]["arbitrated"]
        with patch.object(course_ai, "call_model_text", side_effect=[
            "回答正确。\n[NEXT_READY]\n[[AUTO_REVIEW: confidence=low; need_second=true; reason=存疑]]",
            "第二步符号错误，未通过。\n[[AUTO_REVIEW: confidence=high; need_second=false; reason=发现错误]]",
            "经过独立复核，第二步符号有误，请修正。",
        ]) as c3:
            r_auto3 = teacher.ask_teacher(course="math", course_label="数学", prompt="证明恒成立", review_mode="auto")
            assert c3.call_count == 3 and r_auto3["review_meta"]["calls"] == 3
            assert r_auto3["review_meta"]["arbitrated"] and "符号有误" in r_auto3["exchange"]["reply"]

    # CLI 预设切换与 Codex 参数位置回归：切换后自动修正残留 command，且 _label 优先认 provider
    cfg_cli = ai_assist.AIConfig(os.path.join(td, "cli_cfg.json"))
    cid_cli = cfg_cli.add_config("codex-switch")
    cfg_cli.set_profile(cid_cli, preset="antigravity", command="agy")
    assert cfg_cli.profile(cid_cli)["command"] == "agy"
    cfg_cli.set_profile(cid_cli, preset="codex")
    assert cfg_cli.profile(cid_cli)["command"] == "codex", cfg_cli.profile(cid_cli)
    cfg_cli.set_profile(cid_cli, preset="custom")
    assert cfg_cli.profile(cid_cli)["command"] == ""
    assert ai_cli._label({"provider": "codex", "preset": "codex", "command": "agy"}) == "Codex"
    assert ai_cli._effective_command({"provider": "codex", "preset": "codex", "command": "agy"}) == "codex"
    with patch.object(ai_cli, "command_path", return_value="codex.exe"), \
            patch.object(ai_cli, "capabilities", return_value={"effort": True, "model": True}), \
            patch.object(ai_cli, "_run_cli", return_value=subprocess.CompletedProcess([], 0, events)) as run_codex:
        assert ai_cli.chat_messages(
            {"provider": "codex", "preset": "codex", "command": "agy", "model": "gpt-6.2-sol", "effort": "low"},
            "sys", [{"role": "user", "content": "hi"}],
        ) == "ok"
        argv = run_codex.call_args.args[0]
        exec_idx = argv.index("exec")
        assert argv.index("--ignore-user-config") > exec_idx
        assert argv.index("--model") > exec_idx
        assert argv.index("--ephemeral") > exec_idx
        assert "-c" in argv[exec_idx:]

print("ai_assist check OK")
