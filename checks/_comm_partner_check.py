# -*- coding: utf-8 -*-
"""主人设、非主人设伴侣状态、伴侣话题频率与伴侣弧线（[partner:arc]）检查。"""

from datetime import date, datetime
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from comm import Comm
from comm.comm_templates import template_rules
from comm.comm_builtin import (
    BUILTIN_PERSONAS,
    CHARLOTTE_PARTNER_PROFILE,
    CHARLOTTE_PERSONA,
    CHARLOTTE_PROFILE,
    CHARLOTTE_ROUTINE,
    DEFAULT_PARTNER_PROFILE,
    DEFAULT_PERSONA,
    DEFAULT_PROFILE,
    DEFAULT_ROUTINE,
    GEMINA_PARTNER_PROFILE,
    GEMINA_PERSONA,
    GEMINA_PROFILE,
    GEMINA_ROUTINE,
)
from comm.comm_memory import strip_machine_template_blocks
from comm.comm_persona import (
    list_personas,
    other_profiles_text,
    persona_system,
    pid_of,
    read_partner_profile,
    read_persona_prompt,
)
from comm.comm_prompt import conditional_protocol_note
from comm.comm_realism import daily_progress_due, partner_arc_note, partner_arc_state, realism_note
from comm.comm_rules import partner_arc_rules


def _pick_due_day(owner: str, start: date) -> date:
    from datetime import timedelta
    for offset in range(90):
        cand = start + timedelta(days=offset)
        if daily_progress_due(owner, cand, 20, ""):
            return cand
    raise AssertionError("90 天内未命中 daily_progress_due")


def main():
    # 1. 伴侣档案文件与内置一致性、gitignore 与隔离
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "youth_profile.txt" not in gitignore
    assert not (ROOT / "personas" / "scenarios" / "youth_profile.txt").exists()

    for fname in (DEFAULT_PARTNER_PROFILE, CHARLOTTE_PARTNER_PROFILE, GEMINA_PARTNER_PROFILE):
        disk = (ROOT / "personas" / fname).read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        assert disk, f"{fname} 不应为空"
        assert BUILTIN_PERSONAS[fname].replace("\r\n", "\n").strip() == disk, f"{fname} 与 BUILTIN_PERSONAS 不一致"

    for fname in (DEFAULT_PROFILE, CHARLOTTE_PROFILE, GEMINA_PROFILE):
        disk = (ROOT / "personas" / fname).read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        assert disk, f"{fname} 不应为空"
        assert BUILTIN_PERSONAS[fname].replace("\r\n", "\n").strip() == disk, f"{fname} 与 BUILTIN_PERSONAS 不一致"
    assert "Gemina 是一位 19 岁的跨学科女大学生" in other_profiles_text(str(ROOT / "personas"), DEFAULT_PERSONA)

    names = list_personas(str(ROOT / "personas"))
    for fname in (DEFAULT_PARTNER_PROFILE, CHARLOTTE_PARTNER_PROFILE, GEMINA_PARTNER_PROFILE):
        assert fname not in names, f"{fname} 不应出现在可聊天人设列表"
    for main_name, partner_marker in (
        (DEFAULT_PERSONA, "琴师｜人物档案与性格分析"),
        (CHARLOTTE_PERSONA, "骑士｜人物档案与性格分析"),
        (GEMINA_PERSONA, "领航员｜人物档案与性格分析"),
    ):
        assert partner_marker not in read_persona_prompt(str(ROOT / "personas"), main_name)
        assert partner_marker in read_partner_profile(str(ROOT / "personas"), main_name)

    # 2. [partner:arc] 解析、机读块剥离与阶段推进
    for rname, owner, expected_name in (
        (DEFAULT_ROUTINE, DEFAULT_PERSONA, "琴师"),
        (CHARLOTTE_ROUTINE, CHARLOTTE_PERSONA, "骑士"),
        (GEMINA_ROUTINE, GEMINA_PERSONA, "领航员"),
    ):
        raw = template_rules(BUILTIN_PERSONAS[rname])
        spec = partner_arc_rules(raw)
        assert spec and spec["name"] == expected_name
        assert len(spec["stages"]) == 4 and spec["stages"][-1]["id"] == "together"
        assert "[partner:arc]" not in strip_machine_template_blocks(raw)

        # partnered 直接进入已确立伴侣阶段
        st_p = partner_arc_state(raw, owner, date(2026, 12, 15), "partnered")
        assert st_p and st_p["active_stage"]["id"] == "together" and len(st_p["arc_lines"]) >= 2

        # natural 从首日初识逐步推进到确立伴侣
        st_n0 = partner_arc_state(raw, owner, date(2026, 12, 15), "natural", "2026-12-15")
        assert st_n0 and st_n0["active_stage"]["id"] == "acquaintance" and st_n0["stage_day"] == 1
        assert any("early_" in ln for ln in st_n0["arc_lines"])
        assert not any("partner_" in ln for ln in st_n0["arc_lines"])

        st_n_late = partner_arc_state(raw, owner, date(2027, 3, 15), "natural", "2026-12-15")
        assert st_n_late and st_n_late["active_stage"]["id"] == "together"
        assert any("partner_" in ln for ln in st_n_late["arc_lines"])

    # 3. 话题频率控制：仅 natural 进入 [OIT_DAILY_PROGRESS]
    due_day = _pick_due_day(CHARLOTTE_PERSONA, date(2026, 12, 15))
    raw_ch = template_rules(BUILTIN_PERSONAS[CHARLOTTE_ROUTINE])
    note_ask = realism_note(
        raw_ch, CHARLOTTE_PERSONA, due_day, [], "", {}, False,
        now=datetime(due_day.year, due_day.month, due_day.day, 20, 0),
        partner_mode="partnered", partner_freq="ask_only",
    )
    assert "[OIT_PARTNER_ARC]" in note_ask and "仅被询问时" in note_ask
    assert "[OIT_PARTNER_DAILY_ARC]" not in note_ask

    note_occ = realism_note(
        raw_ch, CHARLOTTE_PERSONA, due_day, [], "", {}, False,
        now=datetime(due_day.year, due_day.month, due_day.day, 20, 0),
        partner_mode="partnered", partner_freq="occasional",
    )
    assert "[OIT_PARTNER_ARC]" in note_occ and "偶尔提及" in note_occ
    assert "[OIT_PARTNER_DAILY_ARC]" not in note_occ

    note_nat = realism_note(
        raw_ch, CHARLOTTE_PERSONA, due_day, [], "", {}, False,
        now=datetime(due_day.year, due_day.month, due_day.day, 20, 0),
        partner_mode="partnered", partner_freq="natural",
    )
    assert "[OIT_PARTNER_ARC]" in note_nat and "[OIT_PARTNER_DAILY_ARC]" in note_nat

    # 4. system 提示词四状态分流
    pdir = str(ROOT / "personas")
    sys_unset = persona_system(pdir, CHARLOTTE_PERSONA, is_primary=False, partner_mode="unset")
    assert "非主人设" in sys_unset and "未设定（默认）" in sys_unset and "骑士｜人物档案与性格分析" not in sys_unset

    sys_single = persona_system(pdir, CHARLOTTE_PERSONA, is_primary=False, partner_mode="single")
    assert "感情状态：单身" in sys_single and "骑士｜人物档案与性格分析" not in sys_single

    sys_partnered = persona_system(pdir, CHARLOTTE_PERSONA, is_primary=False, partner_mode="partnered", partner_freq="ask_only")
    assert "感情状态：已有伴侣" in sys_partnered and "骑士｜人物档案与性格分析" in sys_partnered and "仅被询问时" in sys_partnered

    sys_natural = persona_system(pdir, GEMINA_PERSONA, is_primary=False, partner_mode="natural", partner_freq="natural")
    assert "感情状态：自然发展" in sys_natural and "领航员｜人物档案与性格分析" in sys_natural and "自然分享" in sys_natural

    sys_primary = persona_system(pdir, DEFAULT_PERSONA, is_primary=True)
    assert "OIT 关系定位：主人设" in sys_primary and "琴师｜人物档案与性格分析" not in sys_primary

    # 5. 非主人设禁止亲密关系判定与协议，且双端同步字段正常往返
    assert "accept_relationship=true" not in conditional_protocol_note(
        user_text="我们在一起吧", related=False, allow_relationship=False
    )
    assert "accept_relationship=true" in conditional_protocol_note(
        user_text="我们在一起吧", related=False, allow_relationship=True
    )

    with tempfile.TemporaryDirectory() as td:
        c1 = Comm(td + "/d1", td + "/p1", now=lambda: datetime(2026, 12, 15, 20, 0))
        c2 = Comm(td + "/d2", td + "/p2", now=lambda: datetime(2026, 12, 15, 20, 0))
        assert c1.primary_persona() == ""
        assert not c1.is_primary_persona(DEFAULT_PERSONA)
        c1._love_confirm("user")
        assert not c1.related(), "非主人设不应允许确立亲密关系"

        # 设为主人设后允许确立，但另一位非主人设仍受限
        assert c1.set_primary_persona(DEFAULT_PERSONA)
        assert c1.is_primary_persona(DEFAULT_PERSONA)
        assert not c1.is_primary_persona(CHARLOTTE_PERSONA)
        assert c1.set_partner_config(CHARLOTTE_PERSONA, mode="natural", freq="natural")
        ch_cfg = c1.partner_config(CHARLOTTE_PERSONA)
        assert ch_cfg["mode"] == "natural" and ch_cfg["freq"] == "natural" and ch_cfg["since"] == "2026-12-15"

        # 验证搭档文件发送门控：主人设或无搭档（未设定/单身）绝不发送搭档文件
        assert "骑士｜人物档案与性格分析" in c1.persona_system_for(CHARLOTTE_PERSONA)
        assert c1.set_partner_config(CHARLOTTE_PERSONA, mode="single")
        assert "骑士｜人物档案与性格分析" not in c1.persona_system_for(CHARLOTTE_PERSONA)
        assert "[OIT_PARTNER_ARC]" not in c1.realism_note(pid_of(CHARLOTTE_PERSONA), commit=False)
        assert c1.set_partner_config(CHARLOTTE_PERSONA, mode="unset")
        assert "骑士｜人物档案与性格分析" not in c1.persona_system_for(CHARLOTTE_PERSONA)
        assert c1.set_partner_config(CHARLOTTE_PERSONA, mode="partnered")
        assert "骑士｜人物档案与性格分析" in c1.persona_system_for(CHARLOTTE_PERSONA)
        # 一旦切换为主人设，即使保留着之前的 partner_config，也绝不发送搭档文件与伴侣弧线
        assert c1.set_primary_persona(CHARLOTTE_PERSONA)
        assert "骑士｜人物档案与性格分析" not in c1.persona_system_for(CHARLOTTE_PERSONA)
        assert "[OIT_PARTNER_ARC]" not in c1.realism_note(pid_of(CHARLOTTE_PERSONA), commit=False)
        assert c1.set_primary_persona(DEFAULT_PERSONA)
        assert c1.set_partner_config(CHARLOTTE_PERSONA, mode="natural", freq="natural")

        # 自定义搭档文件变体（_partner_profile.md / _partner.txt）同样受门控，不泄露进普通配套文件
        Path(td, "p1", "测试角色.txt").write_text("你是测试角色。", encoding="utf-8")
        Path(td, "p1", "测试角色_partner_profile.md").write_text("秘密搭档档案_MD", encoding="utf-8")
        assert "测试角色_partner_profile.md" not in list_personas(td + "/p1")
        assert "秘密搭档档案_MD" not in c1.persona_system_for("测试角色.txt")
        assert c1.set_partner_config("测试角色.txt", mode="partnered")
        assert "秘密搭档档案_MD" in c1.persona_system_for("测试角色.txt")
        assert c1.set_primary_persona("测试角色.txt")
        assert "秘密搭档档案_MD" not in c1.persona_system_for("测试角色.txt")
        assert c1.set_primary_persona(DEFAULT_PERSONA)

        # 同步到另一台设备
        # 重启后主人设与伴侣设定仍应从 comm_config.json 恢复
        c1.flush()
        c1_restarted = Comm(td + "/d1", td + "/p1", now=lambda: datetime(2026, 12, 15, 20, 0))
        assert c1_restarted.primary_persona() == DEFAULT_PERSONA
        assert c1_restarted.partner_config(CHARLOTTE_PERSONA)["mode"] == "natural"
        assert c1_restarted.partner_config(CHARLOTTE_PERSONA)["freq"] == "natural"
        c1_restarted.flush()

        doc = c1.sync_doc()
        c2.apply_doc(doc)
        assert c2.primary_persona() == DEFAULT_PERSONA
        assert c2.partner_config(CHARLOTTE_PERSONA)["mode"] == "natural"
        assert c2.partner_config(CHARLOTTE_PERSONA)["freq"] == "natural"
        assert c2.partner_config(CHARLOTTE_PERSONA)["since"] == "2026-12-15"

        # 验证老存档单亲密关系自动迁移为主人设
        c1._love_confirm("user")
        assert c1.related()
        c1.cfg.pop("primary_persona", None)
        c1.cfg.pop("primary_persona_ts", None)
        c1.save_cfg()
        c1.flush()
        c1_reloaded = Comm(td + "/d1", td + "/p1", now=lambda: datetime(2026, 12, 15, 20, 0))
        assert c1_reloaded.primary_persona() == DEFAULT_PERSONA
        c1.flush()
        c2.flush()
        c1_reloaded.flush()

    print("comm_partner_check OK")


if __name__ == "__main__":
    main()
