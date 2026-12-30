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
        if job and (job["status"] in expected or ('重试' in expected and job['status'] == '等待中' and job['error'])):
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
                bad_job = wait_memory_done(desk, "two", ('重试',))
                assert bad_job['attempts'] == 1 and bad_job['run_at'] > time.time(), bad_job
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
                db.execute("UPDATE clear_jobs SET run_at=0, finished_at=0 WHERE room='one'")
                db.execute("UPDATE memory_jobs SET finished_at=0 WHERE room='one'")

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
        failed = memories.get_job(hub.main.tasks, 'one')
        assert failed['status'] == '等待中' and failed['attempts'] == 1 and clear_row()[2] == 'persona'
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


def check_retries_and_reconcile(root):
    folder = root / 'Retry'
    desk = Desk(folder)
    graph = board.initial()
    room = graph['rooms'][1]
    room.update(profile='demo', auto_clear=True, auto_clear_minutes=1, auto_work_memory=True)
    now = time.time() - 3600

    def job():
        return memories.get_job(desk.tasks, 'one')

    def clear():
        with desk.tasks.open() as db:
            return db.execute("SELECT run_at,pending FROM clear_jobs WHERE room='one'").fetchone()

    def run(turn=None, **kw):
        return memories.run_update(desk, desk.tasks, graph, desk.catalog, 'one', llm_turn=turn, **kw)

    # 兼容旧表，首次恢复不能丢失待整理摘要或提前放行清空。
    with desk.tasks.open() as db:
        db.execute("INSERT INTO memory_jobs(room,task,summary,run_at,status,error,updated) "
                   "VALUES('one','old','旧版摘要',?,'等待中','',?)", (now + 240, now))
        db.execute("INSERT INTO clear_jobs(room,task,run_at,pending) VALUES('one','old',?,'work')", (now + 60,))
    memories.reconcile(desk, graph)
    for index, delay in enumerate(memories.RETRY_SECONDS, 1):
        with patch('orchestra.memories.time.time', return_value=now + 300):
            run(lambda *_: 'not-json')
        now += 300 + delay
        assert job()['run_at'] == now and job()['attempts'] == index and clear()[1] == 'work'
        assert not memories.due_jobs(desk.tasks, now - 1) and memories.due_jobs(desk.tasks, now)
        desk = Desk(folder)
        memories.reconcile(desk, graph)
        assert job()['run_at'] == now and job()['attempts'] == index
    run(lambda *_: 'not-json')
    assert job()['status'] == '失败' and not memories.due_jobs(desk.tasks, now + 100000)
    assert clear()[1] == 'work'
    memories.interrupt(desk, 'one')
    assert not clear() and job()['status'] == '失败'  # 打断不应重置已耗尽的重试次数
    memories.reconcile(desk, graph)
    assert not memories.due_jobs(desk.tasks, now + 100000)
    memories.schedule(desk.tasks, 'one', 'new', '新任务', room=room, now=now)
    assert '旧版摘要' in job()['summary'] and '新任务' in job()['summary'] and job()['attempts'] == 0

    def pause(*_):
        room.update(paused=True, auto_memory_minutes=11, auto_clear_minutes=15)
        graph['auto_defaults'] = dict(auto_persona_memory=True)
        memories.reconcile(desk, graph)
        return '{"work":"过时"}'
    assert not run(pause) and not desk.memories('one')['work']
    assert job()['status'] == '已暂停' and job()['run_at'] == now + 660
    assert clear() == (now + 900, 'work,persona') and not memories.due_jobs(desk.tasks, now + 100000)
    room['paused'] = False
    memories.reconcile(desk, graph)
    assert job()['status'] == '等待中'
    run(manual=True, force_scopes=['work'])
    assert clear()[1] == 'persona'
    room['auto_persona_memory'] = False
    memories.reconcile(desk, graph)
    assert clear() == (now + 900, '') and job()['status'] == '已完成'
    room['auto_clear'] = False
    memories.reconcile(desk, graph)
    room['auto_clear'] = True
    memories.reconcile(desk, graph)
    assert not clear()  # 不给历史任务追溯清空。

    # 仅有清空排程时新开启记忆，也要等待整理成功。
    room['auto_work_memory'] = False
    memories.schedule(desk.tasks, 'one', 'clear', '仅清空', room=room, now=now)
    room['auto_work_memory'] = True
    memories.reconcile(desk, graph)
    assert job()['summary'] == '仅清空' and clear()[1] == 'work'
    def clear_memory(*_):
        desk.notes('one', clear=True, scope='all')
        return '{"work":"不应写回"}'
    assert not run(clear_memory) and not desk.memories('one')['work'] and not clear()
    memories.schedule(desk.tasks, 'one', 'clean', '手动清理', room=room)
    assert memories.claim_job(desk.tasks, 'one')
    def clear_history(*_):
        memories.history_cleared(desk, 'one')
        return '{"work":"过时"}'
    assert not run(clear_history, claimed=True) and not clear() and job()['status'] == '等待中'
    assert not desk.memories('one')['work']
    def clear_empty(*_):
        memories.memory_cleared(desk, 'one')
        return '{"work":"不应写回"}'
    assert not run(clear_empty) and job()['status'] == '已取消' and not desk.memories('one')['work']
    memories.schedule(desk.tasks, 'one', 'last', '最后一轮', room=room)
    def remove(*_):
        graph['rooms'].remove(room)
        memories.reconcile(desk, graph)
        return '{"work":"过时"}'
    assert not run(remove) and not clear() and not job() and not desk.memories('one')['work']


def check_memory_preflight(root):
    from ai_assist import AIError

    folder = root / 'Preflight'
    desk = Desk(folder)
    graph = board.initial()
    room = graph['rooms'][1]
    room.update(profile='oit:bound', auto_clear=True, auto_clear_minutes=1,
                auto_work_memory=True, auto_persona_memory=True)
    now = time.time() - 3600

    def schedule(tid):
        return memories.schedule(desk.tasks, 'one', tid, tid, room=room, now=now)

    def run(**kw):
        return memories.run_update(desk, desk.tasks, graph, desk.catalog, 'one', **kw)

    def job():
        return memories.get_job(desk.tasks, 'one')

    def pending():
        with desk.tasks.open() as db:
            row = db.execute("SELECT pending FROM clear_jobs WHERE room='one'").fetchone()
            return row[0] if row else None

    desk.save_memories('one', work='原有记忆')
    agy = dict(preset='antigravity', command='agy.exe', model='订阅模型')
    first = schedule('旧摘要')
    assert memories.claim_job(desk.tasks, 'one', expected=first['updated'])
    with patch.object(desk.catalog, 'resolve', return_value=agy), patch('orchestra.scheduler.room_turn') as turn:
        assert not run(claimed=True)
        failed = job()
        assert failed['status'] == '失败' and 'Antigravity' in failed['error'] and '前台授权' in failed['error']
        assert failed['attempts'] == failed['retry_at'] == 0 and failed['run_at'] == first['run_at']
        assert not memories.due_jobs(desk.tasks, now + 100000) and not memories.claim_job(desk.tasks, 'one')
        assert any(e['kind'] == 'memory_failed' and 'Antigravity' in e['summary']
                   for e in desk.tasks.timeline(room_id='one', limit=10))
        try:
            run(manual=True, llm_turn=turn)
            raise AssertionError('手动整理也不能绕过前台授权')
        except ValueError as exc:
            assert 'Antigravity' in str(exc)
        turn.assert_not_called()
    assert pending() == 'work,persona' and desk.memories('one')['work'] == '原有记忆'

    # 重新启动、调整延时和合并新任务均不能绕过停用；同一共享配置改为受控客户端后可恢复。
    desk = Desk(folder)
    with patch.object(desk.catalog, 'resolve', return_value=agy) as resolve:
        memories.reconcile(desk, graph)
        room.update(name='改名', auto_memory_minutes=9)
        memories.reconcile(desk, graph)
        assert job()['error'] == failed['error'] and job()['status'] == '失败'
        merged = schedule('新摘要')
        assert merged['status'] == '失败' and merged['error'] == failed['error'] and pending() == 'work,persona'
        assert '旧摘要' in merged['summary'] and '新摘要' in merged['summary']
        resolve.return_value = dict(preset='codex', command='codex.exe')
        memories.reconcile(desk, graph)
        assert job()['status'] == '等待中' and not job()['error'] and job()['run_at'] == now + 540
        assert not memories.claim_job(desk.tasks, 'one', expected=merged['updated'])
        with patch('orchestra.scheduler.room_turn', side_effect=TimeoutError('连接超时')):
            assert not run()
        retry = job()
        assert retry['attempts'] == 1 and retry['status'] == '等待中' and retry['retry_at'] > time.time()
        with patch('orchestra.scheduler.room_turn', side_effect=AIError('auth', '鉴权失败')):
            assert not run()
        assert job()['status'] == '失败' and job()['attempts'] == 1 and '鉴权' in job()['error']
        assert pending() == 'work,persona' and job()['retry_at'] == retry['retry_at']
        memories.reconcile(desk, graph)
        assert job()['status'] == '失败'
        assert run(manual=True, force_scopes=['work'], llm_turn=lambda *_: '{"work":"手动恢复"}')
        assert job()['status'] == '等待中' and not job()['error'] and job()['run_at'] == retry['retry_at']
        assert pending() == 'persona'
        assert run(llm_turn=lambda *_: '{"persona":"已整理"}')
        assert job()['status'] == '已完成' and pending() == '' and job()['attempts'] == 0

    # API 配置本地校验先于模型与计量；同一配置修好后，旧的永久错误回调也不能覆盖新任务。
    schedule('未填写地址')
    with patch.object(desk.catalog, 'resolve', return_value=dict(preset='custom', model='local')) as resolve, \
            patch('orchestra.scheduler.room_turn') as turn:
        assert not run() and 'Base URL' in job()['error'] and job()['attempts'] == 0
        turn.assert_not_called()
        resolve.return_value = dict(preset='custom', base_url='http://localhost', model='local')
        memories.reconcile(desk, graph)
        assert job()['status'] == '等待中' and not job()['error']
        def stale(*_):
            schedule('新的完工记录')
            raise AIError('config', '旧配置失效')
        assert not run(llm_turn=stale)
        assert job()['task'] == '新的完工记录' and job()['status'] == '等待中' and not job()['error']
        assert pending() == 'work,persona'

    # 未绑定停用，关闭记忆不能误放行已经到期的清空；改绑兼容配置后继续整理，不追溯清空。
    room['profile'] = ''
    schedule('缺失配置')
    assert not run() and '未绑定' in job()['error'] and job()['attempts'] == 0
    room.update(auto_work_memory=False, auto_persona_memory=False)
    memories.reconcile(desk, graph)
    assert pending() is None and job()['status'] == '已停用'
    room.update(profile='demo', auto_work_memory=True)
    memories.reconcile(desk, graph)
    assert run() and job()['status'] == '已完成' and pending() is None


def check_blocked_clear(root):
    """复现共享前台客户端继承双轨更新、到期清空未释放，使用隔离画布与虚拟回包。"""
    from orchestra.runtime import Job
    desk = Desk(root / 'BlockedClear')
    hub = Hub(desk)
    try:
        graph = board.initial()
        graph['auto_defaults'] = dict(auto_work_memory=True, auto_persona_memory=True,
                                      auto_clear=True, auto_clear_minutes=1)
        graph['rooms'][1].update(profile='oit:bound', backup='demo')
        graph = hub.request(dict(op='save_board', board=graph))
        desk.save_memories('one', work='原有工作', persona='原有个性')
        ident = 'c' * 24
        desk.save(dict(id=ident, target='one', source='main', history=[dict(user='保留会话', answer='原文')]))
        def finish(text):
            job = Job(desk, dict(source='main', target='one', message=text), graph)
            job._schedule_after_completion(dict(target='one', state='已完成', message=text,
                                                output='成果', finished_at=time.time()-1200))
            assert not job.t.get('schedule_warnings')
        def view(**kw):
            return hub.request(dict(op='notes', target='one', **kw))
        def job():
            return memories.get_job(desk.tasks, 'one')
        agy = dict(preset='antigravity', kind='cli', model='订阅模型')
        with patch.object(desk.catalog, 'resolve', return_value=agy) as resolve, \
                patch('orchestra.scheduler.room_turn') as turn:
            finish('第一轮')
            finish('第二轮')
            before = job()
            assert before['status'] == '已暂停' and before['attempts'] == 0 and before['blocked_profile']
            assert '第一轮' in before['summary'] and '第二轮' in before['summary']
            assert 'auto_work_memory' not in board.load(desk.folder)['rooms'][1]
            for _ in range(2):
                hub.tick()
                state = view()
                assert state['clear_pending'] == 'work,persona' and state['clear_overdue']
                assert 'Antigravity' in state['memory_unavailable'] and 'API' in state['memory_unavailable']
                assert 'summary' not in state['job'] and 'blocked_profile' not in state['job']
                result = hub.request(dict(op='update_memory_now', target='one'))
                assert result['updated'] is False and result['work'] == '原有工作'
                assert job() == before and not memories.due_jobs(desk.tasks)
            turn.assert_not_called()
            assert not any(e['kind'] == 'memory_failed' for e in desk.tasks.timeline(room_id='one'))
            assert desk.load(ident)['history'] and desk.memories('one')['persona'] == '原有个性'
            # 在原共享配置上明确改用兼容模型，既不改原先的完工时间，也不改用备用配置。
            resolve.return_value = dict(preset='codex', command='codex.exe')
            with patch.object(desk.catalog, 'view', return_value=dict(rows=[])):
                hub.request(dict(op='catalog', version='已过期'))
            assert job()['status'] == '等待中' and job()['run_at'] == before['run_at']
            assert not view()['memory_unavailable'] and view()['clear_pending'] == 'work,persona'
            turn.return_value = '{"work":"工作已整理"}'
            hub.request(dict(op='update_memory_now', target='one', scopes=['work']))
            assert view()['clear_pending'] == 'persona' and desk.load(ident)['history']
            turn.return_value = '{"persona":"个性已整理"}'
            hub.tick()
            assert wait_memory_done(desk, 'one')['status'] == '已完成'
            assert turn.call_count == 2 and all(call.args[3] == 'oit:bound' for call in turn.call_args_list)
            assert desk.memories('one')['work'] == '工作已整理' and desk.memories('one')['persona'] == '个性已整理'
            hub.tick()
            assert not view()['clear_pending'] and not (desk.folder / (ident+'.json')).exists()
            # 重新绑定时旧弹窗不得把内容发送到另一个配置；取消排程也必须同步撤销清空。
            resolve.return_value = agy
            finish('第三轮')
            assert view(cancel_job=True)['job']['status'] == '已取消' and not view()['clear_pending']
            finish('第四轮')
            graph['rooms'][1].update(profile='demo', backup='')
            hub.request(dict(op='save_board', board=graph))
            assert job()['status'] == '等待中' and not view()['memory_unavailable']
            try:
                hub.request(dict(op='update_memory_now', target='one', expected_profile='oit:bound'))
                raise AssertionError('旧弹窗不能沿用已更换的绑定')
            except ValueError as exc:
                assert '绑定已变化' in str(exc)
            assert view()['clear_pending'] == 'work,persona' and turn.call_count == 2
    finally:
        hub.close()


def check_isolation(root):
    desk = Desk(root / 'Independent')
    hub = Hub(desk)
    try:
        graph = board.initial()
        graph['rooms'][1].update(profile='demo', auto_work_memory=True)
        graph = hub.request(dict(op='save_board', board=graph))
        room = board.effective_rooms(graph)['one']
        memories.schedule(desk.tasks, 'one', 'previous', '上次成果', room=room)
        assert memories.claim_job(desk.tasks, 'one')
        def independent(*_):
            graph['rooms'][2]['compact_percent'] = 37
            hub.request(dict(op='save_board', board=graph))
            return '{"work":"已保存"}'
        assert memories.run_update(desk, desk.tasks, graph, desk.catalog, 'one', llm_turn=independent, claimed=True)
        assert desk.memories('one')['work'] == '已保存'
        graph = board.load(desk.folder)
        def send(kind='normal'):
            tid = hub.request(dict(op='queue', source='main', target='one', kind=kind,
                                   message='交付', revision=graph['revision']))['id']
            wait_task(hub, 'default', tid, '已接收' if kind == 'notice' else '已完成')
            return desk.tasks.load(tid)
        before = memories.schedule(desk.tasks, 'one', 'previous', '待整理', room=room)
        send('notice')
        assert memories.get_job(desk.tasks, 'one')['run_at'] == before['run_at']
        assert memories.due_jobs(desk.tasks, before['run_at'] + 1)
        original = memories.schedule
        def retry(*args, **kw):
            if flaky.call_count == 1:
                raise OSError('临时写入失败')
            return original(*args, **kw)
        with patch.object(memories, 'schedule', side_effect=retry) as flaky:
            tree = send()
            assert flaky.call_count == 2 and not tree.get('schedule_warnings') and tree['calls'] == 1
        with patch.object(memories, 'schedule', side_effect=OSError('无法写入')) as broken:
            tree = send()
            assert broken.call_count == 3 and tasks.public(tree)['schedule_warnings'] and tree['calls'] == 1
        assert memories.get_job(desk.tasks, 'one')['status'] == '等待中'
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
        check_retries_and_reconcile(root)
        check_memory_preflight(root)
        check_blocked_clear(root)
        check_isolation(root)
        check_frontend()
        print("Orchestra memory OK")
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
