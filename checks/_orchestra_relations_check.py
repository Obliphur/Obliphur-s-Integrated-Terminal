"""Orchestra 连线权限、布局授权和模式隔离，完全离线。"""
import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore
from orchestra import areas, board, relations


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("应拒绝无效数据")


def graph():
    g = board.initial()
    g["edges"].append(["one", "two"])
    for r in g["rooms"][1:]:
        r["profile"] = "demo"
    return g


def grant(source, target, *actions):
    return dict(source=source, target=target, actions=list(actions))


def check_relations():
    g = graph()
    board.validate(g)
    a, b = g["rooms"][1:]
    can = lambda action: relations.allowed(g, "one", "two", action)
    assert can("send") and can("notice") and not can("delegate")
    assert not any(can(k) for k in ("supervise", "review", "invalid"))
    a["delegate"] = True
    assert can("delegate")
    b["accept"] = False
    assert not any(can(k) for k in relations.ACTIONS)
    assert relations.allowed(g, "main", "two", "send")
    assert not relations.allowed(g, "main", "two", "supervise")
    b["accept"] = True
    g["relations"] = [grant("one", "two", "delegate", "review")]
    board.validate(g)
    assert can("delegate") and can("review") and not can("send") and not can("supervise")
    assert not relations.allowed(g, "two", "one", "notice")
    assert board.route(g, dict(source="two", target="one", revision=0))["id"]
    a["delegate"] = False
    assert not can("delegate")
    g["relations"].append(grant("two", "one", "send"))
    assert relations.allowed(g, "two", "one", "send") and not can("send")
    g["relations"] = [grant("one", "two", "supervise"), grant("two", "one")]
    board.validate(g)
    assert can("supervise") and not can("send") and not can("review")
    copied = deepcopy(g)
    copied["rooms"].append(dict(a, id="copy", name="副本"))
    copied["edges"].append(["two", "copy"])
    relations.copy_links(copied, "one", "copy")
    board.validate(copied)
    assert not any(relations.allowed(copied, "copy", "two", k) for k in relations.ACTIONS)
    assert not relations.allowed(copied, "two", "copy", "send")
    g["rooms"].append(dict(a, id="three", name="第三间"))
    g["edges"].extend([["two", "three"], ["three", "one"]])
    assert not relations.allowed(g, "main", "three", "send")
    assert not relations.allowed(g, "one", "one", "send")
    assert not relations.allowed(g, "one", "missing", "send")
    row = grant("one", "two", "supervise")
    for rows in (None, {}, [None], [row, row], [dict(row, actions="send")], [dict(row, source=[])],
                 [grant("one", "two", "bad")], [grant("one", "two", "send", "send")],
                 [grant("one", "main", "supervise")], [grant("main", "three", "send")],
                 [grant("one", "missing", "send")], [row, grant("two", "one", "supervise")],
                 [row, grant("two", "three", "supervise"), grant("three", "one", "supervise")]):
        rejected(board.validate, dict(g, relations=rows))


def check_modes():
    g = graph()
    r = g["rooms"][1]
    req = dict(source="main", target="one", revision=0)
    key = lambda **kw: board.route(g, dict(req, **kw))["id"]
    old = key()
    r.update(mode="controlled", backup="demo")
    board.validate(g)
    assert old == key(native_task="run")
    r.update(mode="chat", backup="oit:abc-0")
    board.validate(g)
    chat = key()
    r.update(mode="native", backup="")
    board.validate(g)
    assert key() == key(native_task="")
    assert len({old, chat, key(), key(native_task="a"), key(native_task="b")}) == 5
    for bad in (dict(mode="other"), dict(backup="oit:"), dict(backup="unknown"), dict(backup=None)):
        rejected(board.validate, dict(g, rooms=[g["rooms"][0], dict(r, **bad), g["rooms"][2]]))


def check_access(folder):
    g = graph()
    r = g["rooms"][1]
    r.update(x=0, y=0)
    g["areas"] = [dict(id="a", name="资料", x=0, y=0, w=120, h=80, color="jade", folders=[str(folder)])]
    assert areas.access(g) == {"one": (1, (str(folder),))}
    board.update(folder, g)
    for x in (-1, 121):
        moved = deepcopy(g)
        moved["rooms"][1]["x"] = x
        rejected(board.update, folder, dict(moved, _preserveAccess=True))
        assert board.load(folder) == g
    g["rooms"][1].update(x=120, y=80)
    g = board.update(folder, dict(g, _preserveAccess=True))
    assert "_preserveAccess" not in board.load(folder)
    r = g["rooms"][1]
    r.update(level=3)
    rejected(board.update, folder, dict(g, _preserveAccess=True))
    r["deny_files"] = True
    assert not areas.access(g)


def check_js():
    # 仅替换网络和窗口外壳；在真实 commit 中覆盖取消、确认、撤销和删除。
    js = shutil.which("node") or shutil.which("bun")
    if not js:
        print("未安装 Node 或 Bun，跳过前端检查")
        return
    script = """
const document={getElementById:()=>({addEventListener(){}}),addEventListener(){},querySelectorAll:()=>[]};
const location={hash:''},localStorage={};
""" + "\n".join((ROOT / "orchestra" / name).read_text("utf-8") for name in ("board.js", "areas.js"))
    script += "\nboard=" + json.dumps(graph()) + ";\n" + r"""
(async()=>{
 const assert=require('node:assert/strict');
 draw=notify=()=>{};
 let prompts=0,saves=0,accept=false;
 api=async(op,{board:g})=>{assert.equal(op,'save_board');saves++;delete g._preserveAccess;return g};
 confirmAccess=changes=>{prompts++;assert.equal(changes.length,1);return accept};
 board.areas=[{id:'a',x:0,y:0,w:120,h:80,folders:['D:/work']}];
 const move=g=>Object.assign(g.rooms[1],{x:0,y:0});
 assert.equal(await commit(move,true,{preserveAccess:true}),false);
 assert.equal(prompts,0);assert.equal(saves,0);
 assert.equal(await commit(move),false);assert.equal(prompts,1);assert.equal(saves,0);
 assert.equal(room('one').x,-168);
 accept=true;assert.ok(await commit(move));assert.equal(saves,1);
 accept=false;assert.equal(await commit(g=>g.areas[0].folders=['D:/other']),false);
 assert.equal(await commit(g=>g.rooms.push({...room('one'),id:'copy'})),false);
 assert.ok(await commit(g=>g.rooms.push({...room('one'),id:'copy',deny_files:true})));
 const snapshot=structuredClone(board);
 assert.ok(await commit(g=>g.relations=[{source:'one',target:'two',actions:['review']}]));
 assert.ok(relationAllowed('one','two','review'));assert.ok(!relationAllowed('two','one','send'));
 assert.ok(await commit(g=>Object.assign(g,snapshot),false));assert.ok(!board.relations);
 assert.ok(await commit(g=>{g.relations=[{source:'one',target:'two',actions:['review']}];g.rooms[1].overrides={two:'always'}}));
 assert.ok(await commit(g=>g.edges.pop()));assert.deepEqual(board.relations,[]);assert.deepEqual(room('one').overrides,{});
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    subprocess.run([js, "-"], input=script.encode(), check=True, cwd=ROOT, timeout=20)


if __name__ == "__main__":
    directory = Path(tempstore.mkdtemp("misc", prefix="orchestra-relations-"))
    try:
        check_relations()
        check_modes()
        check_access(directory)
        check_js()
        print("Orchestra relations OK")
    finally:
        shutil.rmtree(directory)
