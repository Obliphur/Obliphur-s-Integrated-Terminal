# -*- coding: utf-8 -*-
"""检查拟真增强三项：角色慢变量生活线、延迟回调与跨周趋势、工程层防复读，以及双端模板同步。"""

from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from comm import Comm
from comm.comm_templates import template_rules
from comm.comm_builtin import BUILTIN_PERSONAS, CLAUDIA_LEGACY_CRCS, CHARLOTTE_ROUTINE, DEFAULT_PERSONA, DEFAULT_ROUTINE, GEMINA_ROUTINE
from comm.comm_memory import strip_machine_template_blocks
from comm.comm_realism import (
    anti_repeat_note,
    callback_note,
    daily_progress_due,
    daily_progress_note,
    life_arcs_note,
    persona_evolution_note,
    realism_note,
    weekly_trend_note,
)
from comm.comm_rules import (
    anti_repeat_rules,
    callback_rules,
    life_arcs_rules,
    life_arcs_specs,
    persona_clock_rules,
    persona_milestones_rules,
    trend_rules,
)


def main():
    # 1. 内置 Claudia 模板解析与源文件同步
    tmpl = template_rules(BUILTIN_PERSONAS[DEFAULT_ROUTINE])
    claudia = BUILTIN_PERSONAS[DEFAULT_PERSONA]
    assert BUILTIN_PERSONAS[DEFAULT_ROUTINE].strip() == (ROOT / "personas" / "Claudia_templates.json").read_text(encoding="utf-8").strip()
    assert claudia.strip() == (ROOT / "personas" / "Claudia.txt").read_text(encoding="utf-8").strip()
    assert "17ef1035" in CLAUDIA_LEGACY_CRCS[DEFAULT_PERSONA]
    assert "8eca2974" in CLAUDIA_LEGACY_CRCS[DEFAULT_ROUTINE]

    arcs = life_arcs_rules(tmpl)
    assert len(arcs) == 3 and "piano_piece" in arcs and "reading_book" in arcs and "english_calligraphy" in arcs
    assert persona_clock_rules(tmpl) is None
    assert persona_clock_rules(template_rules(BUILTIN_PERSONAS[GEMINA_ROUTINE])) == {"birth": "2007-06-02"}
    assert persona_clock_rules(template_rules(BUILTIN_PERSONAS[CHARLOTTE_ROUTINE])) == {"birth": "2004-11-30"}
    assert persona_milestones_rules(tmpl) == []
    assert trend_rules(tmpl) == {"window": 7, "min_days": 3, "delta_pct": 15}
    assert callback_rules(tmpl) == {"lookahead_days": 0, "expire_days": 2, "max_due": 2}
    ar = anti_repeat_rules(tmpl)
    assert ar == {"window": 16, "min_hits": 3, "max_items": 6, "forbid": ("接住", "记下")}

    # 非法格式整组拒绝
    assert persona_clock_rules("[persona:clock]\nbirth:2026-02-30\n[/persona:clock]") is None
    assert persona_milestones_rules("[persona:milestones]\nbad:[2026-06-09] 缺少竖线\n[/persona:milestones]") == []
    assert life_arcs_rules("[life:arcs]\nbad:[9,5] a | b\n[/life:arcs]") == {}
    assert life_arcs_rules("[life:arcs]\nbad:[3,5] only_one\n[/life:arcs]") == {}
    assert life_arcs_rules("[life:arcs]\nbad:[3,5] only_one_topic >> a | b\n[/life:arcs]") == {}
    assert trend_rules("[trend]\nwindow:99\n[/trend]") is None
    assert callback_rules("[callback]\nexpire_days:0\n[/callback]") is None
    assert anti_repeat_rules("[anti_repeat]\nwindow:2\n[/anti_repeat]") is None
    assert life_arcs_rules("") == {} and trend_rules("") is None and callback_rules("") is None and anti_repeat_rules("") is None

    # 1.5 不声明生日或单向人生阶段，只保留静态人设年龄。
    assert persona_evolution_note(tmpl, date(2026, 4, 12)) == ""
    assert "20 岁" in claudia
    profile = (ROOT / "personas" / "Claudia_profile.txt").read_text(encoding="utf-8")
    assert "20 岁的学生" in profile and "高中生" not in profile
    assert "高考" not in tmpl and "选科" not in tmpl
    stripped = strip_machine_template_blocks(tmpl)
    assert "[persona:clock]" not in stripped and "[persona:milestones]" not in stripped and "[life:arcs]" not in stripped

    # 2. 角色慢变量生活线：确定性、阶段过滤 & 结束后自动更新主题
    d0 = date(2026, 11, 24)
    n0 = life_arcs_note(tmpl, "Claudia.txt", d0)
    assert n0 == life_arcs_note(tmpl, "claudia.txt", d0), "同日同角色输出必须完全确定"
    assert "[OIT_LIFE_ARC]" in n0 and "★今日焦点 " in n0
    assert all(name in n0 for name in ("piano_piece(", "reading_book(", "english_calligraphy("))
    n_pre = life_arcs_note(tmpl, "Claudia.txt", date(2026, 6, 1))
    assert all(name in n_pre for name in ("piano_piece(", "reading_book(", "english_calligraphy("))
    n_sum = life_arcs_note(tmpl, "Claudia.txt", date(2026, 6, 15))
    assert all(name in n_sum for name in ("piano_piece(", "reading_book(", "english_calligraphy("))

    # 连续推进跨完整周期：确认今日收尾标注 + 次日自动切换新主题且不与上轮重复
    piano_topics = life_arcs_specs(tmpl)["piano_piece"]["topics"]
    found_end, found_new = False, False
    for i in range(15):
        day_note = life_arcs_note(tmpl, "Claudia.txt", d0 + timedelta(days=i))
        piano_line = next(line for line in day_note.splitlines() if "piano_piece(" in line)
        if "[今日收尾，完成后将开启下一项]" in piano_line:
            found_end = True
            next_note = life_arcs_note(tmpl, "Claudia.txt", d0 + timedelta(days=i + 1))
            next_line = next(line for line in next_note.splitlines() if "piano_piece(" in line)
            assert "[刚开启新项，上一项「" in next_line, next_line
            cur_t = next(t for t in piano_topics if f"《{t}》" in next_line)
            prev_t = next(t for t in piano_topics if f"上一项「{t}」" in next_line)
            assert cur_t != prev_t, f"结束后应自动切换不同主题: {next_line}"
            found_new = True
            break
    assert found_end and found_new, "15 天内应观察到长期活动收尾并自动切换新主题"

    seen_stages = {life_arcs_note(tmpl, "Claudia.txt", d0 + timedelta(days=i)) for i in range(12)}
    assert len(seen_stages) >= 4, "跨天应持续演进阶段"
    assert life_arcs_note("无生活线模板", "Assistant.txt", d0) == ""

    # 每日进程总结仅晚间触发，按人设/日期稳定抽样，且一天至多一次。
    eligible_days = [d0 + timedelta(days=i) for i in range(100) if daily_progress_due("Claudia.txt", d0 + timedelta(days=i), 21)]
    assert 15 <= len(eligible_days) <= 45, f"100天抽样应接近30%，实际 {len(eligible_days)} 天"
    eligible_day = eligible_days[0]
    assert not daily_progress_due("Claudia.txt", eligible_day, 17)
    assert not daily_progress_due("Claudia.txt", eligible_day, 21, eligible_day.isoformat())
    daily_note = daily_progress_note(tmpl, "Claudia.txt", eligible_day, 21, "", {}, False)
    assert "[OIT_DAILY_PROGRESS]" in daily_note and "一两句话总结性地提及" in daily_note
    assert daily_progress_note(tmpl, "Claudia.txt", eligible_day, 21, eligible_day.isoformat(), {}, False) == ""

    # 3. 跨周趋势洞察：share_enabled 门控 + 升降判断 + 连续趋势
    cond_days = {}
    # 前7天（day 8..14 ago）：每天 3h 专注, 2h 空闲
    for i in range(8, 15):
        cond_days[(d0 - timedelta(days=i)).isoformat()] = [3 * 3600, 2 * 3600]
    # 近7天（day 1..7 ago）：每天逐步走高，平均约 5h 专注, 1h 空闲
    for idx, i in enumerate(range(7, 0, -1)):
        cond_days[(d0 - timedelta(days=i)).isoformat()] = [(4 + idx * 0.3) * 3600, 3600]
    cond_days[d0.isoformat()] = [int(2.5 * 3600), 1800]

    assert weekly_trend_note(tmpl, cond_days, d0, share_enabled=False) == "", "未开启 share_data 不得注入趋势"
    tr_note = weekly_trend_note(tmpl, cond_days, d0, share_enabled=True)
    assert "[OIT_WEEKLY_TREND:" in tr_note and "上升" in tr_note and "近3日专注连续走高" in tr_note and "今日已专注 2.5h" in tr_note, tr_note

    # 记录天数不足 min_days 时不输出
    assert weekly_trend_note(tmpl, {d0.isoformat(): [7200, 0]}, d0, share_enabled=True) == ""

    # 4. 延迟回调：到期、昨天到期、未来未到期、已过期清理
    mem_live = "\n".join([
        "- 说教目标：改掉熬夜刷手机",
        "- [回访:2026-11-24] 论文预答辩",
        "- [回访:2026-11-23] 英语六级模拟考",
        "- [回访:2026-11-28] 下周钢琴汇报演出",
        "- [回访:2026-11-18] 上周旧事项",
    ])
    cb_note = callback_note(tmpl, mem_live, d0)
    assert "[OIT_CALLBACK_DUE]" in cb_note
    assert "今天到期: 论文预答辩" in cb_note
    assert "昨天到期(可顺口追问结果): 英语六级模拟考" in cb_note
    assert "钢琴汇报演出" not in cb_note, "未到 lookahead 不应提前提醒"
    assert "已过期可清理" in cb_note and "上周旧事项" in cb_note

    # 5. 工程层防复读：不误报 2 字正常话题词与「稳定」，只抓高频 3-4 字套话 / 4+次开头 / 禁用词
    clean_msgs = [
        {"role": "ai", "text": "先去洗把脸，保持稳定再继续专注。"},
        {"role": "ai", "text": "这段钢琴谱子的左手伴奏太赶了，专注一点。"},
        {"role": "ai", "text": "钢琴练完记得休息，今天专注还算平稳。"},
        {"role": "ai", "text": "钢琴音色比昨天好，专注时长也够了。"},
    ]
    assert anti_repeat_note(tmpl, clean_msgs) == "", "正常2字话题词与「稳定」不应误报"

    rep_msgs = [
        {"role": "ai", "text": "既然如此，先把桌上的书理干净，端正态度。"},
        {"role": "ai", "text": "既然答应了，就按计划走，端正态度。"},
        {"role": "ai", "text": "既然已经开始，别东张西望，端正态度，我能接住你的节奏。"},
        {"role": "ai", "text": "既然没睡好，今晚早点收尾。"},
    ]
    ar_note = anti_repeat_note(tmpl, rep_msgs)
    assert "[OIT_ANTI_REPEAT:" in ar_note, ar_note
    assert "开头「既然」×4" in ar_note, ar_note
    assert "端正态度" in ar_note, ar_note
    assert "禁用词(接住×1" in ar_note, ar_note

    # 6. Comm 实例端到端整合检查（使用临时目录，不碰真实数据）
    with tempfile.TemporaryDirectory() as tmp:
        c = Comm(tmp, str(Path(tmp) / "personas"))
        active_days = iter(eligible_days[:2])
        current_day = [next(active_days)]
        c.now = lambda: datetime.combine(current_day[0], datetime.min.time()).replace(hour=21)
        c.user_day_fn = lambda _d: (0, 0)
        c.cfg["mem_live"] = mem_live
        c.cfg["cond_days"] = cond_days
        c.messages = list(rep_msgs)
        note_no_share = c.realism_note()
        assert "[OIT_DAILY_PROGRESS]" in note_no_share
        assert "[OIT_LIFE_ARC]" in note_no_share
        assert "[OIT_CALLBACK_DUE]" in note_no_share
        assert "[OIT_ANTI_REPEAT:" in note_no_share
        assert "[OIT_WEEKLY_TREND:" not in note_no_share
        assert c._state_of(c.pid)["life_progress_day"] == current_day[0].isoformat()
        assert "[OIT_DAILY_PROGRESS]" not in c.realism_note(), "同一天重复请求不再注入长期进程"

        c.share["on"] = True
        current_day[0] = next(active_days)
        next_cond_days = {}
        for i in range(8, 15):
            next_cond_days[(current_day[0] - timedelta(days=i)).isoformat()] = [3 * 3600, 2 * 3600]
        for idx, i in enumerate(range(7, 0, -1)):
            next_cond_days[(current_day[0] - timedelta(days=i)).isoformat()] = [(4 + idx * 0.3) * 3600, 3600]
        next_cond_days[current_day[0].isoformat()] = [int(2.5 * 3600), 1800]
        c.cfg["cond_days"] = next_cond_days
        note_with_share = c.realism_note()
        assert "[OIT_DAILY_PROGRESS]" in note_with_share
        assert "[OIT_WEEKLY_TREND:" in note_with_share
        assert "[OIT_DAILY_PROGRESS]" not in c.realism_note()

        # 6b. 回归：commit=False 在请求失败时不推进 life_progress_day，成功交付后才推进
        next_day = eligible_days[2] if len(eligible_days) > 2 else eligible_days[-1]
        c.cfg["life_progress_day"] = ""
        c._state_of(c.pid)["life_progress_day"] = ""
        c.now = lambda: datetime.combine(next_day, datetime.min.time()).replace(hour=21)
        prev_progress = c._state_of(c.pid)["life_progress_day"]
        peek_note = c.realism_note(commit=False)
        assert "[OIT_DAILY_PROGRESS]" in peek_note
        assert c._state_of(c.pid)["life_progress_day"] == prev_progress, "commit=False 不应提前写入 life_progress_day"
        c._pending_life_progress_day = next_day.isoformat()
        c._finish("user", None, "", "network error", epoch=c._epoch, batch=None)
        assert c._state_of(c.pid)["life_progress_day"] == prev_progress, "请求失败不应推进 life_progress_day"
        c._pending_life_progress_day = next_day.isoformat()
        c._finish("user", None, "今天写完渲染器了", "", epoch=c._epoch, batch=None)
        assert c._state_of(c.pid)["life_progress_day"] == next_day.isoformat(), "成功交付后应推进 life_progress_day"

    # 7. 双端同步核验：Android Kotlin 文件包含对应解析与实现
    kt_rules = (ROOT / "Android version/app/src/main/java/com/obliphur/oit/core/CommRules.kt").read_text(encoding="utf-8")
    kt_realism = (ROOT / "Android version/app/src/main/java/com/obliphur/oit/core/CommRealism.kt").read_text(encoding="utf-8")
    kt_comm = (ROOT / "Android version/app/src/main/java/com/obliphur/oit/core/Comm.kt").read_text(encoding="utf-8")
    for token in ("fun personaClock(", "fun personaMilestones(", "fun lifeArcSpecs(", "fun lifeArcs(", "fun trend(", "fun callback(", "fun antiRepeat("):
        assert token in kt_rules, f"CommRules.kt 缺少 {token}"
    for token in ("object CommRealism", "dailyProgressNote(", "[OIT_PERSONA_EVOLUTION]", "[OIT_DAILY_PROGRESS]", "[OIT_LIFE_ARC]", "[OIT_WEEKLY_TREND:", "[OIT_CALLBACK_DUE]", "[OIT_ANTI_REPEAT:"):
        assert token in kt_realism, f"CommRealism.kt 缺少 {token}"
    assert "CommRealism.realismNote(" in kt_comm and "persona:clock" in kt_comm and "persona:milestones" in kt_comm
    assert "lifeProgressDay" in kt_comm and "life_progress:$p" in kt_comm

    print("comm_realism_check OK")


if __name__ == "__main__":
    main()
