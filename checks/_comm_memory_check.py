# -*- coding: utf-8 -*-
"""验证第二步记忆系统升级：
1. persona_system 自动剥离纯机读模板块（保留日程正文，区分配套原文与编译后的规则）；
2. mem_live 短 ID 分配与多形式定位（E1/#E1/[#E1]/正文），兼容 callback_note；
3. 双端拆分 mem_auto_ts / mem_live_ts 独立合并（互不覆盖）及旧端单时间戳兼容；
4. 超出 KEEP=600 的本地冷归档 JSONL、L4 归档索引指针、oit_memory_search 检索与 clear 清理；
5. 每日睡眠期 Dreaming 触发、纠错、跨层晋升与说教未完成条目硬保护。
"""

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import comm
from comm.comm_const import KEEP
from comm.comm_memory import (
    apply_dream_live_removals,
    apply_live_edit,
    archive_path,
    parse_dream_result,
    search_memory_archive,
    strip_machine_template_blocks,
)
from comm.comm_persona import persona_system, read_persona_full
from comm.comm_realism import callback_note


def _book_check(tmp, c):
    from comm import comm_book as b
    from comm.comm_memory import archive_append, append_archive_index, quick_recall
    from time import perf_counter
    now = c._ms()
    today = c.now().date().isoformat()
    msg = lambda uid, text, role='me': dict(uid=uid, role=role, text=text, at=today, ts=now - 60_000)
    msgs = [msg('a1', '今天吃炒饭'), msg('a2', '外面下雨了'), msg('a3', '钢琴刚调完音')]
    append_archive_index(tmp, 'saturn', [dict(date=today, tags=['天文'], topic='约好观测土星环')])
    r = search_memory_archive(tmp, 'saturn', msgs, query='土星环')
    assert r['topic_cards'] and not r['results'], r
    left = dict(clear_ts=0, mem_live='- [#E1] 考试', mem_auto='- 喜欢咖啡')
    right = dict(clear_ts=0, mem_live='- [#E1] 演出', mem_auto='- 喜欢咖啡')
    for st in [left, right]:
        b.capture(st, now)
    def push(src, dst):
        return b.merge(dst, dict(clear=0, rows=b._rows(src)), now, today)
    assert push(left, right) and push(right, left)
    assert left['mem_live'] == right['mem_live'] and '[#E2]' in left['mem_live']
    assert '考试' in left['mem_live'] and '演出' in left['mem_live']
    assert not push(left, right)
    old = next(k for k, r in b._rows(left).items() if r['lane'] == 'auto')
    assert b.update(left, old, 'correct', '下午不喝咖啡', '', now + 2)
    assert push(left, right) and right['mem_auto'] == '- 下午不喝咖啡'
    assert b._rows(right)[old]['status'] == 'superseded'
    assert not b.safe_summary(right, '- 喜欢咖啡', [])
    data = [msg('u1', '我想先得到安慰'), msg('u2', '写个故事，骑士讨厌音乐'),
            msg('u3', '读完巴赫就给你写信', 'ai')]
    memories = [dict(kind='experience', source='user', text='难过时先安慰', uids=['u1']),
                dict(kind='preference', source='user', text='讨厌音乐', uids=['u2']),
                dict(kind='commitment', source='ai', text='巴赫读完写信', uids=['u3']),
                dict(kind='episode', source='user', text='虚构经历', uids=['无此编号']),
                dict(kind='fact', source='user', text='说话人错误', uids=['u3'])]
    assert b.ingest(left, dict(memories=memories), data, now)
    assert not b.ingest(left, dict(memories=memories), data, now)
    assert len([r for r in b._rows(left).values() if r['lane']=='book']) == 2
    assert '巴赫' in b.recall(left, '读完巴赫', today, now)
    assert '巴赫' not in b.recall(left, '读完巴赫', today, now+1)
    assert '先安慰' in b.recall(left, '我难过', today, now)
    key = next(k for k, r in b._rows(left).items() if r['kind'] == 'commitment')
    assert b.update(left, key, 'defer', '', '2099-03-18', now+2)
    assert not b.recall(left, '巴赫', today, now+2*b.DAY)
    assert b.update(left, key, 'done', '', '', now+3)
    assert not b.recall(left, '还记得巴赫', today, now+2*b.DAY)
    assert b.update(left, key, 'delete', '', '', now+4)
    assert push(left, right) and 'u3' in b.blocked(right)
    assert b._rows(right)[key]['text'] == ''
    names = ['海王星', '北海道', '羽毛球', '微积分', '音叉']
    rows = [msg('q'+str(i), '记得上次提到的'+name) for i,name in enumerate(names)]
    archive_append(tmp, 'quality', rows)
    start = perf_counter()
    found = [quick_recall(tmp, 'quality', q, 5) for q in names]
    hits = sum(any(q in m['text'] for m in result) for q, result in zip(names, found))
    wrong = len(quick_recall(tmp, 'quality', '火龙果'))
    assert hits == len(names) and not wrong, found
    print('本地检索样例 Recall@5=%d/%d 空查误召回=%d 六次耗时=%.1fms' % (hits, len(names), wrong, (perf_counter()-start)*1000))
    # 使用临时 Comm 对象检查来源、撤回、重载、清空代际与迟到的回复。
    assert c.memory_update('', 'add', '晚间散步')
    row = next(r for r in c.memory_rows() if r['text']=='晚间散步')
    assert c.memory_update(row['id'], 'mute') and '晚间散步' not in c.memory_recall('散步')
    assert c.memory_update(row['id'], 'unmute') and '晚间散步' in c.memory_recall('散步')
    saved = c._state_payload(c._active_state())
    assert row['id'] in b._rows(c._norm_state(saved))
    old_doc = c.sync_doc()[f'book:{c.pid}']
    archive_append(tmp, c.pid, [dict(msg('x1','那年北海道'), ts=now+10)])
    c.cfg['dream_notes'] = dict(day=today, today_brief='旧预热')
    c.apply_doc({f'clear:{c.pid}':now+500})
    c.apply_doc({f'book:{c.pid}':old_doc})
    c._mem_finish('- 迟到的旧摘要', '', now+500, c.pid, [], (now,0))
    assert '旧预热' not in c.memory_block() and not c.memory_rows()
    assert not search_memory_archive(tmp,c.pid,[],query='北海道')['results']


def main():
    tmp = tempfile.mkdtemp(prefix="oit_mem_check_")
    personas_dir = os.path.join(tmp, "personas")
    os.makedirs(personas_dir, exist_ok=True)
    try:
        # 1. templates 读取机制：persona_system 彻底排除 _templates 文件并剥离单文件机读块，read_persona_rules 带缓存读取规则
        from comm.comm_persona import read_persona_prompt, read_persona_rules
        from comm.comm_templates import template_rules
        sample_json = json.dumps({
            "schedule": ["08:00-09:00:晨间阅读", "[循环 210min][60min]"],
            "settings": {"空闲发起谈话概率": "45%", "休息发起谈话概率": 30},
            "blocks": {
                "life:arcs": ["arc1:[3,5] 阶段A | 阶段B"],
                "anti_repeat": ["window=10", "min_hits=3", "forbid=秘密禁词"],
                "callback": {"lookahead_days": 0, "expire_days": 2, "max_due": 2},
                "tension": {"cond_a": "[20] 张力说明"},
                "valence": {"val_a": "[10] 效价说明"},
            },
        }, ensure_ascii=False)
        sample_tpl = template_rules(sample_json)
        assert "空闲发起谈话概率:45%" in sample_tpl and "休息发起谈话概率:30" in sample_tpl
        for bad in ("", "{", "[]", "{}", "[typing]", '{"schedule":"上课"}', '{"schedule":[1]}',
                    '{"settings":{"x":true}}', '{"blocks":{"typing":{"char":[]}}}',
                    '{"blocks":{"life:arcs":[null]}}', '{"schedule":["上课"],"blocks":{"typing":1}}'):
            assert not template_rules(bad), bad
        stripped = strip_machine_template_blocks(sample_tpl)
        assert "晨间阅读" in stripped
        assert "[life:arcs]" not in stripped and "阶段A" not in stripped
        assert "[anti_repeat]" not in stripped and "秘密禁词" not in stripped
        assert "[callback]" not in stripped
        assert "[tension]" not in stripped and "张力说明" not in stripped
        assert "[valence]" not in stripped and "效价说明" not in stripped

        with open(os.path.join(personas_dir, "TestP.txt"), "w", encoding="utf-8") as f:
            f.write("你是测试角色。\n")
        with open(os.path.join(personas_dir, "TestP_background.txt"), "w", encoding="utf-8") as f:
            f.write("这是角色背景。\n")
        with open(os.path.join(personas_dir, "TestP_templates.json"), "w", encoding="utf-8") as f:
            f.write(sample_json)
        raw_full = read_persona_full(personas_dir, "TestP.txt")
        rules_txt = read_persona_rules(personas_dir, "TestP.txt")
        prompt_txt = read_persona_prompt(personas_dir, "TestP.txt")
        sys_prompt = persona_system(personas_dir, "TestP.txt")
        assert raw_full.endswith(sample_json) and "[life:arcs]" not in raw_full
        assert rules_txt == sample_tpl
        assert "[life:arcs]" in rules_txt and "张力说明" in rules_txt and "这是角色背景" not in rules_txt
        assert "你是测试角色" in prompt_txt and "这是角色背景" in prompt_txt
        assert "晨间阅读" in prompt_txt and "[循环 210min][60min]" in prompt_txt and "全部可以用于" in prompt_txt
        assert "[life:arcs]" not in prompt_txt and "张力说明" not in prompt_txt
        assert "晨间阅读" in sys_prompt and "[循环 210min][60min]" in sys_prompt
        assert "[life:arcs]" not in sys_prompt and "秘密禁词" not in sys_prompt and "张力说明" not in sys_prompt

        # 2. mem_live 短 ID 分配、ID/正文兼容定位与 callback_note 兼容
        ok, live, disp, err = apply_live_edit("", "add", "", "[回访:2026-11-27] 物理期末考")
        assert ok and live == "- [#E1] [回访:2026-11-27] 物理期末考", (ok, live, err)
        ok, live, disp, _ = apply_live_edit(live, "add", "", "说教主题：早睡，改变目标：23点前睡觉，未完成")
        assert ok and "[#E2]" in live
        # callback_note 必须能识别带 [#E1] 前缀的回访条目
        cb_note = callback_note("[callback]\nlookahead_days: 0\nexpire_days: 2\nmax_due: 2\n[/callback]", live, date(2026, 11, 27))
        assert "物理期末考" in cb_note and "今天到期" in cb_note, cb_note
        # 按短 ID 修改（支持 E1 / #E1 / [#E1]），保留原 ID
        ok, live, _, _ = apply_live_edit(live, "correct", "#E1", "[回访:2026-11-28] 物理期末考改期")
        assert ok and "- [#E1] [回访:2026-11-28] 物理期末考改期" in live
        # 按正文移除（兼容旧习惯）
        ok, live, _, _ = apply_live_edit(live, "remove", "[回访:2026-11-28] 物理期末考改期", "")
        assert ok and "物理期末考" not in live and "[#E2]" in live
        capped = ""
        for index in range(20):
            ok, capped, _, err = apply_live_edit(capped, "add", "", f"短期事件{index + 1}")
            assert ok, (index, err)
        ok, _, _, err = apply_live_edit(capped, "add", "", "第21条事件")
        assert not ok and "上限" in err

        # 3. 双端拆分 mem_auto_ts / mem_live_ts 独立合并（互不覆盖）
        now_t = [datetime(2026, 11, 27, 2, 0, 0)]
        c1 = comm.Comm(tmp, personas_dir, now=lambda: now_t[0])
        c1.set_persona("TestP.txt")
        base_ms = c1._ms()
        c1.cfg["mem_auto"] = "- 旧长期事实"
        c1.cfg["mem_auto_ts"] = base_ms + 100
        c1.cfg["mem_live"] = "- [#E1] 本地新实时事件"
        c1.cfg["mem_live_ts"] = base_ms + 500
        c1.cfg["mem_ts"] = base_ms + 500
        c1.save_chat()

        # 模拟另一台设备：mem_auto 更新（at=600 > 100），但 mem_live 较旧（et=200 < 500）
        c1.apply_doc({
            f"mem:{c1.pid}": {
                "a": "- 远端更新的长期事实",
                "e": "- [#E1] 远端旧实时事件",
                "u": base_ms + 50,
                "t": base_ms + 600,
                "at": base_ms + 600,
                "et": base_ms + 200,
            }
        })
        assert c1.cfg["mem_auto"] == "- 远端更新的长期事实", c1.cfg["mem_auto"]
        assert c1.cfg["mem_live"] == "- [#E1] 本地新实时事件", c1.cfg["mem_live"]
        doc_out = c1.sync_doc()
        assert doc_out[f"mem:{c1.pid}"]["at"] == base_ms + 600
        assert doc_out[f"mem:{c1.pid}"]["et"] == base_ms + 500

        # 兼容旧端无 at/et 的整块同步包
        c1.apply_doc({
            f"mem:{c1.pid}": {
                "a": "- 旧端整块长期",
                "e": "- 旧端整块实时",
                "u": base_ms + 700,
                "t": base_ms + 900,
            }
        })
        assert c1.cfg["mem_auto"] == "- 旧端整块长期" and c1.cfg["mem_live"] == "- 旧端整块实时"

        # 4. 超出 KEEP=600 的本地冷归档 JSONL、L4 目录指针、oit_memory_search 与 clear 清理
        c1.messages = []
        start_dt = datetime(2026, 10, 1, 10, 0, 0)
        for i in range(KEEP + 35):
            dt = start_dt + timedelta(minutes=i)
            text = "我们约定冬天一起去北海道看雪" if i == 5 else f"普通对话消息编号 {i}"
            c1.messages.append({
                "id": i + 1,
                "uid": f"u_{i}",
                "role": "me" if i % 2 == 0 else "ai",
                "text": text,
                "at": dt.isoformat(timespec="seconds"),
                "ts": int(dt.timestamp() * 1000),
            })
        c1.save_chat()
        c1.flush()
        assert len(c1.messages) <= KEEP
        ap = archive_path(tmp, c1.pid)
        assert os.path.isfile(ap), "超出 KEEP 的旧消息必须归档到 JSONL"
        mb = c1.memory_block()
        assert "【可检索档案】" in mb and "oit_memory_search" in mb, mb
        sr = search_memory_archive(tmp, c1.pid, c1.messages, query="北海道 看雪", limit=5)
        assert sr["ok"] and sr["matched"] >= 1 and sr["results"][0]["source"] == "archive"
        assert "北海道" in sr["results"][0]["text"] and "before" in sr["results"][0] and "after" in sr["results"][0]

        # 5. 睡眠期 Dreaming 解析、硬保护说教未完成条目、每日去重
        c1.cfg["mem_auto"] = "- 喜欢猫?\n- 住在上海"
        c1.cfg["mem_live"] = (
            "- [#E1] [回访:2026-11-20] 上周面试结果\n"
            "- [#E2] 说教主题：拖延，改变目标：每天先做数学，未完成\n"
            "- [#E3] 喜欢喝燕麦拿铁"
        )
        c1.cfg["dream_day"] = ""
        parsed = parse_dream_result(
            '```json\n{"mem_auto": "- 确认养了一只橘猫\\n- 住在上海\\n- 喜欢喝燕麦拿铁", "remove_live_ids": ["E1", "E2", "E3"]}\n```'
        )
        assert parsed and parsed["remove_live_ids"] == ["E1", "E2", "E3"]
        new_live, removed = apply_dream_live_removals(c1.cfg["mem_live"], parsed["remove_live_ids"])
        assert removed == ["E1", "E3"], f"说教未完成条目 E2 必须受硬保护不得移除: {removed}"
        assert "[#E2]" in new_live and "[#E1]" not in new_live and "[#E3]" not in new_live

        # 通过 _dream_finish 走完整落盘与 dream_day 标记（含次日预热全套字段）
        dream_full = {
            "mem_auto": "- 确认养了一只橘猫\n- 喜欢喝燕麦拿铁",
            "remove_live_ids": ["E1", "E2", "E3"],
            "today_brief": "- 明天早上要早起复习微积分\n- 刚领养了一只橘猫",
            "yesterday_recap": "昨晚聊了微积分错题并约定早起打卡。",
            "proactive_pool": [
                {"slot": "morning", "text": "早安，昨晚说的微积分错题今天先过一遍？"},
                {"slot": "evening", "text": "今天过得怎么样，橘猫有没有捣乱？"},
            ],
            "life_plan": [
                {"slot": "morning", "activity": "整理书房书架并听巴赫"},
                {"slot": "afternoon", "activity": "去咖啡馆看文献"},
            ],
            "study_warmup": "微积分换元法与分部积分混合题型",
            "focus_guard": "下午 15:00 后容易走神，建议切 25 分钟短番茄",
            "tomorrow_hook": "问问早起打卡有没有成功",
            "tomorrow_tone": "encourage",
        }
        c1._dream_finish(
            json.dumps(dream_full, ensure_ascii=False),
            "", c1._ms(), int(c1.cfg.get("clear_ts") or 0), "2026-11-27", c1.pid,
        )
        assert c1.cfg["dream_day"] == "2026-11-27"
        assert "确认养了一只橘猫" in c1.cfg["mem_auto"]
        assert "[#E2]" in c1.cfg["mem_live"] and "[#E1]" not in c1.cfg["mem_live"]
        assert c1._dream_due() is False, "同一天已完成 Dreaming 后不得重复触发"

        # 5b. 验证次日热记忆与完整 mem_auto 同时注入、生活线预排与主动开口池消费
        from comm.comm_memory import dream_life_plan_line, pop_dream_proactive
        mb_dream = c1.memory_block()
        assert "【今日热记忆】" in mb_dream and "【昨日收尾摘要】" in mb_dream
        assert "【今日复习预热】" in mb_dream and "【今日专注防线】" in mb_dream
        assert "喜欢喝燕麦拿铁" in mb_dream, "有今日热记忆时仍应注入完整 mem_auto"
        lp_line = dream_life_plan_line(c1.cfg.get("dream_notes"), "2026-11-28", 9)
        assert "整理书房书架" in lp_line, lp_line
        pro_1 = pop_dream_proactive(c1.cfg.get("dream_notes"), "2026-11-28", 9)
        assert "微积分错题" in pro_1, pro_1
        pro_2 = pop_dream_proactive(c1.cfg.get("dream_notes"), "2026-11-28", 9)
        assert pro_2 == "", "同槽位候选消费后不得重复弹出"

        # 6. 清空聊天时同步清理冷归档
        c1.clear()
        assert not os.path.isfile(ap), "清空对话时必须同步清理冷归档 JSONL"
        assert not c1.cfg.get('dream_notes') and '橘猫' not in c1.memory_block()
        _book_check(tmp, c1)

        # 6b. 回归：ROOM_MAP_MARKER 不得截断用户实时记忆，也不计入 20 条上限或被 edit 误删
        from comm.comm_memory import ROOM_MAP_MARKER, upsert_room_map_memory
        live_20 = "\n".join(f"- [#E{i}] 重要事件_{i}" for i in range(1, 21))
        with_map = upsert_room_map_memory(live_20, "超长房间地图描述" * 300, max_chars=2400)
        assert with_map.startswith(ROOM_MAP_MARKER)
        for i in range(1, 21):
            assert f"[#E{i}] 重要事件_{i}" in with_map, f"upsert_room_map_memory 不应截断已有条目 E{i}"
        ok_del, _, _, _ = apply_live_edit(with_map, "remove", ROOM_MAP_MARKER.lstrip("- "), "")
        assert not ok_del, "模型不得通过 oit_memory_edit 删除房间地图行"
        live_19 = "\n".join(f"- [#E{i}] 重要事件_{i}" for i in range(1, 20))
        with_map_19 = upsert_room_map_memory(live_19, "客厅与卧室", max_chars=2400)
        ok_add20, new_20, _, err_20 = apply_live_edit(with_map_19, "add", "", "第二十条事件", max_items=20, max_chars=2400)
        assert ok_add20 and "[#E20] 第二十条事件" in new_20 and new_20.startswith(ROOM_MAP_MARKER), (ok_add20, err_20)

        # 7. Gemina / Charlotte 内置文件自动升级：未改过的旧内置版本自动补齐 [consent]，用户自定义修改不覆盖
        up_tmp = tempfile.mkdtemp(prefix="oit_builtin_up_")
        up_p = os.path.join(up_tmp, "personas")
        os.makedirs(up_p, exist_ok=True)
        try:
            c_up = comm.Comm(up_tmp, up_p, now=lambda: now_t[0])
            c_up.flush()
            # 模拟老用户：builtin_bases 为旧版 CRC 且模板缺失同意声明
            old_tpl = '{"schedule":["08:00-09:00:空闲"]}'
            custom_tpl = '{"schedule":["08:00-09:00:用户自定义"]}'
            with open(os.path.join(up_p, "Gemina_templates.json"), "w", encoding="utf-8", newline="\n") as f:
                f.write(old_tpl)
            with open(os.path.join(up_p, "Charlotte_templates.json"), "w", encoding="utf-8", newline="\n") as f:
                f.write(custom_tpl)
            c_up.cfg["builtin_bases"] = {
                "Gemina_templates.json": comm.Comm._text_crc(old_tpl),
                "Charlotte_templates.json": "00000000",
            }
            c_up.save_cfg()
            c_up.flush()
            c_up2 = comm.Comm(up_tmp, up_p, now=lambda: now_t[0])
            c_up2.set_persona("Gemina.txt")
            consent_rules = c_up2.burst_consent_rules_for()
            assert "sensual_intimacy" in consent_rules and "sensual_whisper" in consent_rules and "private_relief" not in consent_rules and "sexual_imagination" not in consent_rules, "未修改的旧版 Gemina_templates 应自动升级补齐同意声明"
            with open(os.path.join(up_p, "Charlotte_templates.json"), encoding="utf-8") as f:
                assert f.read().strip() == custom_tpl, "用户手动改过的内置配套文件绝不能被覆盖"
            # CRLF 归一化与 Claudia claudia_differs() 假阳性防护
            c_up2.set_persona("Claudia.txt")
            assert not c_up2.claudia_differs(), "默认 Claudia 不应误报与默认人设不同"
            assert comm.Comm._text_crc("line1\r\nline2") == comm.Comm._text_crc("line1\nline2")
            c_up2.flush()
        finally:
            shutil.rmtree(up_tmp, ignore_errors=True)

        # 8. 本地混合检索升级：BM25 + 中英文 n-gram 向量余弦相似度 + 同义词簇跨词语义召回
        hybrid_msgs = [
            {"uid": "h1", "ts": 1000, "at": "2026-10-01T22:10:00", "role": "me", "text": "今晚真的好委屈，忍不住哭了好久"},
            {"uid": "h2", "ts": 2000, "at": "2026-10-02T22:15:00", "role": "ai", "text": "我陪着你呢，先把纸巾拿好"},
            {"uid": "h3", "ts": 3000, "at": "2026-10-03T20:00:00", "role": "me", "text": "肖邦那首降E大调夜曲的左手伴奏总是弹不稳"},
            {"uid": "h4", "ts": 4000, "at": "2026-10-04T09:00:00", "role": "me", "text": "今天去超市买了苹果和牛奶"},
        ]
        # 跨词同义召回：查询“心态崩 难过”应能召回“委屈/哭了”
        res_syn = search_memory_archive(tmp, "hybrid_test_pid", hybrid_msgs, query="心态崩 难过", limit=5)
        assert res_syn["ok"] and res_syn.get("mode", "").startswith("hybrid_rrf") and res_syn["matched"] >= 1, res_syn
        assert "委屈" in res_syn["results"][0]["text"], res_syn
        # 模糊 n-gram 召回：查询“肖邦夜曲钢琴伴奏”应优先命中 h3
        res_ng = search_memory_archive(tmp, "hybrid_test_pid", hybrid_msgs, query="肖邦夜曲钢琴伴奏", limit=5)
        assert res_ng["ok"] and res_ng["matched"] >= 1 and "肖邦" in res_ng["results"][0]["text"], res_ng

        # 8b. 进阶检索：对话回合分块（跨句语义）+ 多路 queries + Dreaming 话题索引卡回流 + 可选 ONNX 向量/重排
        from comm.comm_memory import append_archive_index
        from comm import comm_semantic
        chunk_msgs = [
            {"uid": "c1", "ts": 1000000, "at": "2026-10-10T21:00:00", "role": "me", "text": "今天的物理模考完全考砸了"},
            {"uid": "c2", "ts": 1060000, "at": "2026-10-10T21:01:00", "role": "ai", "text": "别委屈了，先把错题放一边休息会儿"},
            {"uid": "c3", "ts": 9000000, "at": "2026-10-12T10:00:00", "role": "me", "text": "午饭想吃番茄炒蛋"},
        ]
        # 跨句查询：单条里没有同时含“物理模考”和“委屈”，靠回合分块命中
        res_chunk = search_memory_archive(tmp, "chunk_pid", chunk_msgs, query="物理模考 委屈", queries=["物理考砸安慰"], limit=5)
        assert res_chunk["ok"] and res_chunk["matched"] >= 1, res_chunk
        assert res_chunk["results"][0]["at"].startswith("2026-10-10"), res_chunk
        # Dreaming 话题索引卡解析与落盘检索
        dream_with_card = parse_dream_result(json.dumps({
            "mem_auto": "- 保留事实",
            "remove_live_ids": [],
            "topic_cards": [{"date": "2026-10-10", "tags": ["受挫", "安慰"], "topic": "考后情绪低落得到暖心陪伴"}],
        }, ensure_ascii=False))
        assert dream_with_card and len(dream_with_card.get("topic_cards") or []) == 1, dream_with_card
        assert append_archive_index(tmp, "chunk_pid", dream_with_card["topic_cards"]) == 1
        res_card = search_memory_archive(tmp, "chunk_pid", chunk_msgs, query="受挫 暖心陪伴", limit=5)
        assert res_card["ok"] and res_card.get("topic_cards") and res_card["results"][0]["at"].startswith("2026-10-10"), res_card

        # 可选 ONNX 语义向量缓存 + Cross-Encoder 重排链路校验（使用轻量 mock 后端）
        def _mock_embed(texts):
            out = []
            for t in texts:
                if any(k in t for k in ("秘密基地", "星尘", "老地方", "番茄炒蛋")):
                    out.append([1.0, 0.0])
                else:
                    out.append([0.0, 1.0])
            return out

        def _mock_rerank(q, passages):
            return [0.95 if "番茄炒蛋" in p else 0.05 for p in passages]

        comm_semantic.set_custom_backends(_mock_embed, _mock_rerank)
        try:
            res_sem = search_memory_archive(tmp, "chunk_pid", chunk_msgs, query="完全无关的暗语秘密基地", limit=5)
            assert res_sem["ok"] and res_sem["mode"] == "hybrid_rrf+onnx+rerank", res_sem
            assert "番茄炒蛋" in res_sem["results"][0]["text"], res_sem
            assert os.path.isfile(comm_semantic.vec_cache_path(tmp, "chunk_pid")), "应生成本地向量缓存"
        finally:
            comm_semantic.set_custom_backends(None, None)

        # 9. 动态关键词世界书（Lorebook）：全局+专属、次关键词、递归、粘性、冷却、ST JSON 兼容，且不污染静态 System
        from comm.comm_lorebook import build_lorebook_note
        from comm.comm_persona import list_personas
        with open(os.path.join(personas_dir, "lorebook.json"), "w", encoding="utf-8") as f:
            json.dump({
                "entries": {
                    "0": {
                        "uid": "g_club",
                        "comment": "天体摄影社",
                        "key": ["望远镜", "星图"],
                        "content": "天体摄影社每周五晚上在实验楼顶层天台集合观测双子座流星雨。",
                        "order": 80,
                        "personas": ["TestP"],
                    },
                    "1": {
                        "uid": "g_other",
                        "key": ["望远镜"],
                        "content": "仅限其他角色的条目不应触发。",
                        "personas": ["OtherRole"],
                    },
                }
            }, f, ensure_ascii=False)
        with open(os.path.join(personas_dir, "TestP_lorebook.json"), "w", encoding="utf-8") as f:
            json.dump({
                "scan_depth": 4,
                "budget_chars": 1200,
                "max_entries": 4,
                "recursive_depth": 2,
                "entries": [
                    {
                        "id": "cafe",
                        "title": "街角咖啡馆",
                        "keys": ["咖啡馆"],
                        "secondary_keys": ["下雨"],
                        "selective_logic": "and_any",
                        "content": "街角那家叫「星尘」的咖啡馆是两人常去的自习据点，店长养了一只橘猫叫麦芽。",
                        "sticky": 2,
                        "cooldown": 2,
                        "order": 120,
                    },
                    {
                        "id": "cat",
                        "title": "橘猫麦芽",
                        "keys": ["麦芽"],
                        "content": "麦芽特别爱趴在暖气片旁打盹，听到撕零食袋的声音就会立刻跑过来。",
                        "order": 90,
                    },
                ],
            }, f, ensure_ascii=False)
        # 确认 lorebook.json 不进入人设列表、不污染静态 System Prompt
        assert "lorebook.json" not in list_personas(personas_dir)
        assert "TestP_lorebook.json" not in list_personas(personas_dir)
        sys_after_lb = persona_system(personas_dir, "TestP.txt")
        assert "星尘" not in sys_after_lb and "麦芽" not in sys_after_lb and "天体摄影社" not in sys_after_lb

        lb_state = {}
        # 未满足次关键词（只有咖啡馆没有下雨）不应触发 cafe
        n0 = build_lorebook_note(personas_dir, "TestP.txt", [{"role": "me", "text": "今天想去咖啡馆"}], state=lb_state)
        assert "星尘" not in n0, n0
        # 满足主词+次词：触发 cafe，且递归触发 cat（麦芽），同时全局望远镜条目按 personas 白名单过滤
        n1 = build_lorebook_note(
            personas_dir,
            "TestP.txt",
            [{"role": "me", "text": "外面下雨了，我们去咖啡馆带望远镜画星图吧"}],
            state=lb_state,
        )
        assert "[OIT_LOREBOOK]" in n1 and "星尘" in n1 and "麦芽" in n1 and "天体摄影社" in n1, n1
        assert "仅限其他角色" not in n1, n1
        # 下一轮不含关键词：cafe 因 sticky=2 仍保持挂载
        n2 = build_lorebook_note(personas_dir, "TestP.txt", [{"role": "me", "text": "今天午饭吃什么"}], state=lb_state)
        assert "星尘" in n2, n2
        # 再下一轮（sticky 结束，进入 cooldown=2）：即使再提咖啡馆+下雨也不触发 cafe
        n3 = build_lorebook_note(personas_dir, "TestP.txt", [{"role": "me", "text": "又下雨了去咖啡馆"}], state=lb_state)
        assert "星尘" not in n3, n3

        # 9b. 世界书进阶：OIT 状态条件门控（hours 跨午夜 / related / valence_min / same_room）+ 语义兜底触发
        with open(os.path.join(personas_dir, "GateP.txt"), "w", encoding="utf-8") as f:
            f.write("门控测试角色。\n")
        with open(os.path.join(personas_dir, "GateP_lorebook.json"), "w", encoding="utf-8") as f:
            json.dump({
                "entries": [
                    {
                        "id": "late_secret",
                        "title": "深夜心事",
                        "keys": ["秘密"],
                        "content": "只有在深夜且确立亲密关系并同处一室时才会提起的童年往事。",
                        "conditions": {"related": True, "hours": [22, 4], "valence_min": 20, "same_room": True},
                    },
                    {
                        "id": "sem_place",
                        "title": "老地方",
                        "keys": ["绝不会命中的词"],
                        "content": "两人约定好的天台长椅是专属秘密基地。",
                        "semantic": True,
                        "semantic_threshold": 0.7,
                    },
                ]
            }, f, ensure_ascii=False)
        # 白天或未确立关系：门控拦截
        g_block = build_lorebook_note(
            personas_dir, "GateP.txt", [{"role": "me", "text": "跟我说说那个秘密"}],
            context={"related": False, "hour": 23, "valence": 30, "same_room": True},
        )
        assert "童年往事" not in g_block, g_block
        g_day = build_lorebook_note(
            personas_dir, "GateP.txt", [{"role": "me", "text": "跟我说说那个秘密"}],
            context={"related": True, "hour": 14, "valence": 30, "same_room": True},
        )
        assert "童年往事" not in g_day, g_day
        # 深夜 1 点（跨午夜 [22,4]）+ 已确立关系 + 高效价 + 同屋：放行
        g_pass = build_lorebook_note(
            personas_dir, "GateP.txt", [{"role": "me", "text": "跟我说说那个秘密"}],
            context={"related": True, "hour": 1, "valence": 30, "same_room": True},
        )
        assert "童年往事" in g_pass, g_pass
        # 语义兜底触发：无关键词命中，但向量相似度 >= 0.7 时自动激活
        comm_semantic.set_custom_backends(
            lambda texts: [[1.0, 0.0] if any(k in t for k in ("老地方", "秘密基地")) else [0.0, 1.0] for t in texts],
            None,
        )
        try:
            g_sem = build_lorebook_note(
                personas_dir, "GateP.txt", [{"role": "me", "text": "去老地方坐一会儿吧"}], data_dir=tmp
            )
            assert "天台长椅" in g_sem, g_sem
        finally:
            comm_semantic.set_custom_backends(None, None)

        # 10. 手机同步新用户消息给 PC 时，PC 作为主端立即接管处理
        pc_tmp = tempfile.mkdtemp(prefix="oit_pc_handover_")
        pc_p = os.path.join(pc_tmp, "personas")
        os.makedirs(pc_p, exist_ok=True)
        try:
            with open(os.path.join(pc_p, "HandP.txt"), "w", encoding="utf-8") as f:
                f.write("你是测试接管角色。\n")
            called = []
            pc_now = [datetime(2026, 11, 27, 14, 0, 0)]
            c_pc = comm.Comm(
                pc_tmp, pc_p, now=lambda: pc_now[0],
                chat_fn=lambda *a, **kw: (called.append(1) or '{"text":"PC已接管回复"}'),
            )
            c_pc._ai_problem = lambda: ""
            c_pc.set_persona("HandP.txt")
            c_pc.leader = lambda: True
            ts_now = c_pc._ms()
            c_pc.apply_doc({
                f"m:{c_pc.pid}:ph01-{ts_now}": {
                    "role": "me",
                    "text": "我在手机上发的消息",
                    "at": "2026-11-27T14:00:00",
                    "ts": ts_now,
                }
            })
            # 等待后台请求线程完成
            import time
            deadline = time.monotonic() + 5.0
            while c_pc.busy and time.monotonic() < deadline:
                time.sleep(0.05)
            c_pc.tick()
            assert called, "PC 收到手机同步的新用户消息后应立即自动接管并请求 AI"
            c_pc.flush()
        finally:
            shutil.rmtree(pc_tmp, ignore_errors=True)

        print("COMM MEMORY CHECK OK")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
