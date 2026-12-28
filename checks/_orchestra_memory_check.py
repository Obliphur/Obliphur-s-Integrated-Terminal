"""Orchestra 员工双轨记忆、定时更新与自动清空离线检查。"""
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra import board, memories, native, tasks, workspace


def tool(_name, **args):
    return dict(tool=_name, args=args)


def wait_task(hub, canvas, ident, status):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        j = next(r for r in hub.request(dict(op="jobs", canvas=canvas)) if r["id"] == ident)
        if j["done"]:
            assert j["status"] == status, j
            return j
        time.sleep(0.02)
    raise AssertionError("等待任务超时：" + status)


def wait_memory_done(desk, room_id, expected=("已完成", "失败", "已取消")):
    end = time.monotonic() + 6
    while time.monotonic() < end:
        job = memories.get_job(desk.tasks, room_id)
        if job and job["status"] in expected:
            return job
        time.sleep(0.02)
    raise AssertionError("等待记忆整理完成超时")


def check_storage_and_migration(root):
    desk = Desk(root / "Mig")
    hub = Hub(desk)
    try:
        g = board.initial()
        g["rooms"][1].update(name="研发室", profile="demo", notes="旧版房间长期记忆")
        g = hub.request(dict(op="save_board", canvas="default", board=g))
        # 写入旧版单字符串 memory.json 格式
        mpath = desk.folder / "canvas" / "memory.json"
        mpath.parent.mkdir(exist_ok=True)
        mpath.write_text(json.dumps({"one": "旧版已审批记忆"}, ensure_ascii=False), "utf-8")

        res = hub.request(dict(op="notes", canvas="default", target="one"))
        assert "旧版房间长期记忆" in res["work"] and "旧版已审批记忆" in res["work"], res
        assert res["persona"] == "", res
        assert "旧版已审批记忆" in res["text"]

        # 独立编辑保存双轨记忆并标记已迁移，避免旧 room.notes 复活
        res2 = hub.request(dict(op="notes", canvas="default", target="one", set=True,
                               work="新工作规范：先跑检查", persona="偏爱简短冷静的汇报语气"))
        assert res2["work"] == "新工作规范：先跑检查"
        assert res2["persona"] == "偏爱简短冷静的汇报语气"
        assert "【工作记忆】" in res2["text"] and "【个性记忆】" in res2["text"]

        # 单独清空工作记忆不影响个性记忆，且旧 notes 不复活
        res3 = hub.request(dict(op="notes", canvas="default", target="one", clear=True, scope="work"))
        assert res3["work"] == "", res3
        assert res3["persona"] == "偏爱简短冷静的汇报语气", res3

        # 单独清空个性记忆
        res4 = hub.request(dict(op="notes", canvas="default", target="one", clear=True, scope="persona"))
        assert res4["work"] == "" and res4["persona"] == "", res4
    finally:
        hub.close()


def check_remember_tool_and_schedule(root):
    hub = Hub(Desk(root / "Auto"))
    desk = hub.desk("default")
    try:
        # 校验协议工具定义包含可选 scope
        sch = {s["name"]: s for s in native.schemas(workspace.tools(dict(agent=False, delegate=False), False))}
        assert "scope" in sch["remember"]["inputSchema"]["properties"]
        assert "scope" not in sch["remember"]["inputSchema"]["required"]

        g = board.initial()
        g["profiles"].append(dict(id="mock", provider="codex", name="模拟", model="", instruction=""))
        g["rooms"][1].update(name="开关关", profile="mock", policy="always",
                             auto_work_memory=False, auto_persona_memory=False)
        g["rooms"][2].update(name="自动室", profile="mock", policy="always",
                             auto_work_memory=True, auto_persona_memory=False)
        g = hub.request(dict(op="save_board", canvas="default", board=g))

        # 校验 board.validate 拒绝非布尔开关
        bad = json.loads(json.dumps(g))
        bad["rooms"][1]["auto_work_memory"] = "yes"
        try:
            board.validate(bad)
            raise AssertionError("应拒绝非布尔 auto_work_memory")
        except ValueError:
            pass

        step = {"n": 0, "prompts": []}

        def fake_turn(chat, message, folder, ctx):
            step["prompts"].append(ctx.get("notes", ""))
            step["n"] += 1
            if "记住工作" in message and "已记录" not in message:
                return json.dumps(tool("remember", message="统一使用 UTF-8 编码", scope="work")), "s1", "mock"
            if "记住个性" in message and "已记录" not in message:
                return json.dumps(tool("remember", message="回答末尾习惯带一个简短总结", scope="persona")), "s2", "mock"
            if "非法scope" in message and "已记录" not in message:
                return json.dumps(tool("remember", message="默认归入工作记忆", scope="invalid_scope")), "s3", "mock"
            return json.dumps({"reply": f"完成第{step['n']}轮：{message[:40]}"}), "s4", "mock"

        with patch("orchestra.runtime.turn", fake_turn):
            # 1) 开关关闭的房间完工不创建记忆排程
            tid0 = hub.request(dict(op="queue", canvas="default", source="main", target="one",
                                    message="普通任务", revision=g["revision"]))["id"]
            wait_task(hub, "default", tid0, "已完成")
            assert memories.get_job(desk.tasks, "one") is None

            # 2) remember tool 支持 scope=work / persona 与非法 scope 回退
            for msg in ("记住工作", "记住个性", "非法scope"):
                tid = hub.request(dict(op="queue", canvas="default", source="main", target="two",
                                       message=msg, revision=g["revision"]))["id"]
                j = wait_task(hub, "default", tid, "等待授权")
                hub.request(dict(op="approve", canvas="default", id=tid, approval=j["approval"]["id"], accept=True))
                wait_task(hub, "default", tid, "已完成")

            eff = memories.effective(desk, g["rooms"][2])
            assert "统一使用 UTF-8 编码" in eff["work"] and "默认归入工作记忆" in eff["work"], eff
            assert "回答末尾习惯带一个简短总结" in eff["persona"], eff
            # 确认最近一次调用的 ctx['notes'] 已经双轨分段注入
            assert "【工作记忆】" in step["prompts"][-1] and "【个性记忆】" in step["prompts"][-1], step["prompts"][-1]

            # 3) 校验 4 分钟排程时间与防抖合并
            job1 = memories.get_job(desk.tasks, "two")
            assert job1 and job1["status"] == "等待中", job1
            rem = job1["run_at"] - job1["updated"]
            assert 235 <= rem <= 245, rem
            assert "记住工作" in job1["summary"] and "非法scope" in job1["summary"], job1["summary"]

            # 4) 模拟重启恢复：残留“更新中”重置为“等待中”
            memories.claim_job(desk.tasks, "two")
            assert memories.get_job(desk.tasks, "two")["status"] == "更新中"
            restored_store = tasks.Store(desk.folder)
            restored_store.restore()
            assert memories.get_job(desk.tasks, "two")["status"] == "等待中"

            # 5) 模拟 4 分钟已到，验证 Hub.tick() 仅更新开启的 work 维度，不覆写 persona
            with desk.tasks.open() as db:
                db.execute("UPDATE memory_jobs SET run_at=? WHERE room='two'", (time.time() - 5,))

            captured_prompt = []

            def fake_mem_turn(chat, prompt, folder, ctx):
                captured_prompt.append(prompt)
                return json.dumps({
                    "work": "工作记忆已整理：UTF-8 + 默认归类规范",
                    "persona": "不应该被覆盖的个性内容",
                }, ensure_ascii=False), "ms", "mock"

            with patch("orchestra.engine.turn", fake_mem_turn):
                hub.tick()
                done_job = wait_memory_done(desk, "two")
                assert done_job["status"] == "已完成", done_job

            eff2 = memories.effective(desk, g["rooms"][2])
            assert eff2["work"] == "工作记忆已整理：UTF-8 + 默认归类规范", eff2
            assert eff2["persona"] == "回答末尾习惯带一个简短总结", eff2
            assert "work" in captured_prompt[0]

            # 6) 协议外层 {"reply": "..."} 自动解包 & turn cwd 指向 empty 子目录
            wrapped_raw = json.dumps({"reply": json.dumps({"work": "已解包的外层协议工作记忆"}, ensure_ascii=False)}, ensure_ascii=False)
            assert memories._parse_update_json(wrapped_raw, ["work"]) == {"work": "已解包的外层协议工作记忆"}
            seen_dirs = []
            def capture_turn(chat, prompt, folder, ctx):
                seen_dirs.append(Path(folder).name)
                return wrapped_raw, "ms2", "mock"
            memories.schedule(desk.tasks, "two", tid, "验证 empty 目录与解包", delay_seconds=0, now=time.time() - 10)
            with patch("orchestra.engine.turn", capture_turn):
                hub.tick()
                ok_job = wait_memory_done(desk, "two")
                assert ok_job["status"] == "已完成", ok_job
            assert seen_dirs == ["empty"], seen_dirs
            assert memories.effective(desk, g["rooms"][2])["work"] == "已解包的外层协议工作记忆"

            # 7) 模型返回损坏 JSON 时报错但不破坏现有记忆
            memories.schedule(desk.tasks, "two", tid, "触发坏 JSON", delay_seconds=0, now=time.time() - 10)
            with patch("orchestra.engine.turn", lambda *a, **k: ("not-json", "x", "mock")):
                hub.tick()
                bad_job = wait_memory_done(desk, "two")
                assert bad_job["status"] == "失败", bad_job
            eff3 = memories.effective(desk, g["rooms"][2])
            assert eff3["work"] == "已解包的外层协议工作记忆", eff3

            # 7) 取消排程与时间线检查
            memories.schedule(desk.tasks, "two", tid, "待取消记录", delay_seconds=240)
            canceled = hub.request(dict(op="notes", canvas="default", target="two", cancel_job=True))
            assert canceled["job"]["status"] == "已取消", canceled
            tl = desk.tasks.timeline(room_id="two", limit=50)
            kinds = {e["kind"] for e in tl}
            assert "memory_scheduled" in kinds and "memory_updated" in kinds, kinds
    finally:
        hub.close()


def check_demo_and_manual_update(root):
    hub = Hub(Desk(root / "Demo"))
    desk = hub.desk("default")
    try:
        g = board.initial()
        g["rooms"][1].update(name="演示室", profile="demo", policy="always",
                             auto_work_memory=True, auto_persona_memory=True)
        g = hub.request(dict(op="save_board", canvas="default", board=g))
        tid = hub.request(dict(op="queue", canvas="default", source="main", target="one",
                               message="请整理今天的双轨记忆方案", revision=g["revision"]))["id"]
        wait_task(hub, "default", tid, "已完成")
        job = memories.get_job(desk.tasks, "one")
        assert job and job["status"] == "等待中", job
        # 手动立即整理无需等待 4 分钟
        res = hub.request(dict(op="update_memory_now", canvas="default", target="one"))
        assert "[工作沉淀]" in res["work"], res
        assert "[个性印象]" in res["persona"], res
        assert res["job"]["status"] == "已完成", res
    finally:
        hub.close()


def check_auto_clear(root):
    folder = root / 'AutoClear'
    hub = Hub(Desk(folder))
    try:
        graph = board.initial()
        room = graph['rooms'][1]
        room.update(profile='demo', policy='always', auto_clear=True, auto_clear_minutes=2,
                    auto_work_memory=True, auto_persona_memory=True, auto_memory_minutes=7)
        for field, invalid in [('auto_clear', 1), ('auto_memory_minutes', False), ('auto_clear_minutes', 0),
                               ('auto_clear_minutes', 1.5), ('auto_memory_minutes', 10081)]:
            prev = room[field]
            room[field] = invalid
            try:
                board.validate(graph)
                raise AssertionError((field, invalid))
            except ValueError:
                pass
            room[field] = prev
        graph = hub.request(dict(op='save_board', board=graph))
        route = dict(source='main', target='one', revision=graph['revision'])
        def finish(message):
            tid = hub.request(dict(op='queue', message=message, **route))['id']
            wait_task(hub, 'default', tid, '已完成')
            return tid

        def clear_row():
            with hub.main.tasks.open() as db:
                return db.execute("SELECT task,run_at,pending FROM clear_jobs WHERE room='one'").fetchone()

        def expire():
            with hub.main.tasks.open() as db:
                db.execute("UPDATE clear_jobs SET run_at=0 WHERE room='one'")

        tid = finish('第一轮')
        job = memories.get_job(hub.main.tasks, 'one')
        assert job['run_at'] == job['updated'] + 420
        assert clear_row() == (tid, job['updated'] + 120, 'work,persona')
        expire()
        hub.tick()
        assert hub.request(dict(op='history', **route))
        # 工作记忆成功仍须等待个性记忆；缺失字段的返回不能解锁清空。
        hub.request(dict(op='update_memory_now', target='one', scopes=['work']))
        assert clear_row()[2] == 'persona'
        memories.run_update(hub.main, hub.main.tasks, graph, hub.main.catalog, 'one',
                            llm_turn=lambda *_: '{"work":"缺个性"}')
        hub.tick()
        assert memories.get_job(hub.main.tasks, 'one')['status'] == '失败'
        assert hub.request(dict(op='history', **route))
        hub.request(dict(op='update_memory_now', target='one', scopes=['persona']))
        assert clear_row()[2] == ''
        # 仅清除此员工接收的会话，含旧路由、仅摘要会话，保留任务和长期记忆。
        hub.main.save(dict(id='a'*24, target='one', source='two', history=[], summary='旧摘要', sid='旧标识'))
        hub.main.save(dict(id='b'*24, target='two', source='one', history=[], summary='保留'))
        hub.close()
        hub = Hub(Desk(folder))
        hub.tick()
        assert not clear_row() and not hub.request(dict(op='history', **route))
        assert not (folder / ('a'*24 + '.json')).exists() and hub.main.load('b'*24)['summary'] == '保留'
        assert hub.main.tasks.load(tid)['finished'] and hub.main.memories('one')['persona']
        # 旧记忆回调即便晚于下一轮完工，也不得把新排程标为完成。
        finish('第二轮')
        def late_result(*args):
            finish('第三轮')
            return '{"work":"过时","persona":"过时"}'
        memories.run_update(hub.main, hub.main.tasks, graph, hub.main.catalog, 'one', llm_turn=late_result)
        job = memories.get_job(hub.main.tasks, 'one')
        assert job['status'] == '等待中' and '第二轮' in job['summary'] and '第三轮' in job['summary']
        assert clear_row()[2] == 'work,persona' and hub.main.memories('one')['work'] != '过时'
        # 整理早于清空截止时间时，不提前清空。
        with hub.main.tasks.open() as db:
            db.execute('UPDATE memory_jobs SET run_at=0')
        hub.tick()
        assert wait_memory_done(hub.main, 'one')['status'] == '已完成'
        hub.tick()
        assert clear_row()[2] == '' and hub.request(dict(op='history', **route))
        # 没有自动记忆时只等完工延时，新一轮运行中旧排程已撤销。
        room.update(auto_work_memory=False, auto_persona_memory=False)
        graph = hub.request(dict(op='save_board', board=graph))
        route['revision'] = graph['revision']
        from orchestra.runtime import Job
        original = Job._process_message
        def during(job, node):
            assert clear_row() is None
            return original(job, node)
        expire()
        with patch.object(Job, '_process_message', during):
            tid = finish('第四轮')
        assert clear_row()[0] == tid and clear_row()[1] > time.time() + 115 and clear_row()[2] == ''
        hub.tick()
        assert hub.request(dict(op='history', **route))
        expire()
        hub.tick()
        assert not hub.request(dict(op='history', **route)) and not clear_row()
        finish('关闭开关')
        room['auto_clear'] = False
        hub.request(dict(op='save_board', board=graph))
        assert not clear_row()
    finally:
        hub.close()


def check_frontend():
    orch = ROOT / "orchestra"
    html = (orch / "index.html").read_text("utf-8")
    m = re.search(r'<dialog id="room">[\s\S]*?</dialog>', html)
    assert m, "未找到房间属性弹窗"
    dlg = m.group(0)
    # 核心设置置顶且在折叠分组之前
    core_pos = dlg.find('class="roomCore"')
    sec_mem = dlg.find('id="secMemory"')
    sec_col = dlg.find('id="secCollab"')
    sec_exe = dlg.find('id="secExec"')
    sec_misc = dlg.find('id="secMisc"')
    assert 0 < core_pos < sec_mem < sec_col < sec_exe < sec_misc, (core_pos, sec_mem, sec_col, sec_exe, sec_misc)
    for must in ('id="roomName"', 'id="binding"', 'id="memory"', 'id="policy"', 'id="mode"',
                 'id="autoWorkMemory"', 'id="autoPersonaMemory"', 'id="workMemory"', 'id="personaMemory"',
                 'id="autoClear"', 'id="autoMemoryMinutes"', 'id="autoClearMinutes"',
                 'id="updateMemoryNow"', 'id="cancelMemoryJob"', 'value="slate"', 'id="persona"'):
        assert must in dlg, f"房间弹窗缺少：{must}"
    assert " open" not in dlg[sec_misc:sec_misc + 60], "其他与杂项分组必须默认收起"
    # 校验 JS 语法与零原生弹窗
    for js_name in ("board.js", "studio.js", "areas.js"):
        p = orch / js_name
        src = p.read_text("utf-8")
        assert not re.search(r"(?<![.\w])(confirm|prompt|alert)\s*\(", src), f"{js_name} 含原生浏览器弹窗"
        r = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr or r.stdout


def main():
    root = Path(tempstore.root()) / ("orch_mem_" + str(int(time.time() * 1000)))
    root.mkdir(parents=True, exist_ok=True)
    try:
        check_storage_and_migration(root)
        check_remember_tool_and_schedule(root)
        check_demo_and_manual_update(root)
        check_auto_clear(root)
        check_frontend()
        print("Orchestra memory OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
