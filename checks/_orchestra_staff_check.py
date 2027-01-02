"""直属员工：只替换模型回复，使用隔离画布、真实调度、任务库与重启续办。"""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tempstore
from orchestra import areas, artifacts, board, org_adjust, relations, tasks, tool_registry, workspace
from orchestra.__main__ import Desk
from orchestra.hub import Hub
from orchestra.runtime import Job
from _orchestra_stability_check import tool, wait_task


def fixture(folder):
    g = board.initial()
    for key in ('lead', 'spare', 'other'):
        g['profiles'].append(dict(id=key, name='配置-' + key, provider='codex', model='model-' + key,
                                  instruction='配置私有指令'))
    g['rooms'][1].update(name='组长', profile='lead', backup='spare', delegate=True, bridge=False,
                         memory='负责调研', notes='私人笔记', color='violet', context='task', policy='auto',
                         tool_plan='manage', tool_protocol='json', mcp_tools=['local'], level=2,
                         timeout=222, retries=0, cooldown_reset=False, cooldown_minutes=7, cooldown_cycles=3,
                         auto_compact=True, compact_percent=43, auto_clear_minutes=17)
    g['rooms'][2].update(name='同事', profile='spare', memory='同事私有记忆')
    g['edges'].append(['one', 'two'])
    g['relations'] = [dict(source='one', target='two', actions=['send', 'delegate', 'supervise'])]
    # 两个工作区仅覆盖组长；失效目录项即使在交集中也不可用。
    base = dict(x=-280, y=0, w=220, h=190, level=2, folders=[str(folder)], color='jade')
    g['areas'] = [dict(base, id='a', name='甲', model_whitelist=['lead', 'spare', 'demo', 'oit:missing'],
                       model_notes={'lead': '综合分析', 'spare': '长文审校'}),
                  dict(base, id='b', name='乙', model_whitelist=['lead', 'spare', 'other', 'oit:missing'],
                       model_notes={'lead': '规划', 'spare': '长文审校'})]
    return board.update(folder, g)


def dispatch(name, visible):
    return [tool('create_room', name=name, visible=visible),
            tool('request_task', wait=True, target=name, message='核对清单'),
            tool('ask_user', message='采用哪个版本？'), dict(reply='user:需要用户选择版本')]


def by_id(rows, rid):
    return next(r for r in rows if r['id'] == rid)


class StaffCheck(unittest.TestCase):
    def setUp(self):
        root = Path(tempstore.mkdtemp('misc', prefix='orchestra-staff-'))
        self.addCleanup(shutil.rmtree, root)
        self.folder = root / 'Orchestra'
        desk = Desk(self.folder)
        self.graph = fixture(self.folder)
        self.hub = Hub(desk)
        guard = patch('orchestra.runtime.turn', side_effect=AssertionError('不应调度模型'))
        guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(lambda: self.hub.close())

    def execute(self, *plan, status='已完成', resume=None, backup=False):
        self.calls = []

        def model(chat, msg, folder, ctx):
            self.calls.append((chat['room_name'], msg, deepcopy(ctx['info'])))
            return json.dumps(plan[len(self.calls) - 1], ensure_ascii=False), '', 'mock'

        if backup:
            req = dict(op='retry', id=resume['id'], rev=resume['rev'], backup=True)
        elif resume:
            req = dict(op='respond', id=resume['id'], rev=resume['rev'], message='采用蓝版')
        else:
            req = dict(op='queue', source='main', target='one', message='整理调研资料', reset=True,
                       revision=board.load(self.folder)['revision'])
        with patch('orchestra.runtime.turn', side_effect=model):
            ident = self.hub.request(req)['id']
            wait_task(self.hub, ident, status)
        tree = self.hub.main.tasks.load(ident)
        self.assertEqual(len(self.calls), len(plan), tree['error'])
        self.assertFalse(tree.get('effect') or tree.get('approval'))
        return tree

    def assert_public(self, tree, graph):
        self.assertEqual(board.load(self.folder), graph)
        self.assertEqual(self.hub.request(dict(op='board'))['board'], graph)
        self.assertEqual(tree['graph'], graph['revision'])
        self.assertEqual(tree['scope'], tasks.scope(graph))
        self.assertEqual(tree['org_snapshot'], org_adjust.snapshot(graph))

    def resume_child(self, tree, name):
        done = self.execute(dict(result='已核对蓝版'), dict(result='清单汇总完毕'), resume=tree)
        self.assertEqual([c[0] for c in self.calls], [name, '组长'])
        self.assertIn('采用蓝版', self.calls[0][1])
        self.assertIn('已核对蓝版', self.calls[1][1])
        self.assertEqual((done['id'], done['runs'], len(done['nodes'])), (tree['id'], 2, 2))
        self.assertEqual(done['nodes'][1]['id'], tree['current'])
        self.assertEqual(done['nodes'][1]['state'], '已完成')
        self.assertTrue(done['finished'])
        return done

    def test_temporary(self):
        paused = self.execute(*dispatch('临时助理', False), status='待确认')
        self.assertEqual([c[0] for c in self.calls], ['组长', '组长', '临时助理', '组长'])
        self.assertIn('主管审议', self.calls[-1][1])
        private = paused['temporary_org']
        child, = private['rooms']
        rid = child['id']
        self.assertEqual(tasks.current(paused)['target'], rid)
        peer = by_id(self.calls[1][2]['connections'], rid)
        self.assertTrue(peer['direct'] and peer['temporary'] and not peer['visible'])
        self.assertTrue(child['temporary'] and not child['visible'] and child['lifecycle'] == 'active')
        self.assertEqual(private['edges'], [['one', rid]])
        self.assertEqual(private['relations'][0]['target'], rid)
        self.assert_public(paused, self.graph)
        merged = org_adjust.with_temporary(self.graph, paused)
        self.assertTrue(relations.allowed(merged, 'one', rid, 'supervise'))
        with self.assertRaisesRegex(ValueError, '临时'):
            board.update(self.folder, merged)
        with self.assertRaisesRegex(ValueError, '临时'):
            org_adjust.add_room_to_graph(merged, dict(name='越级转正', visible=True), creator_id=rid)

        self.hub.close()
        self.hub = Hub(Desk(self.folder))
        restored = self.hub.main.tasks.load(paused['id'])
        self.assertEqual(restored['temporary_org'], private)
        with self.assertRaisesRegex(ValueError, '任务已更新'):
            self.hub.request(dict(op='respond', id=restored['id'], rev=restored['rev'] - 1, message='过期答复'))
        self.assertEqual(self.hub.main.tasks.load(restored['id']), restored)
        # 同一主管的另一个任务不应看到这条私有连线。
        self.execute(tool('list_connections'), dict(result='已查看'))
        self.assertNotIn('临时助理', str(self.calls[0][2]))
        self.assertNotIn(rid, self.calls[1][1])
        done = self.resume_child(restored, '临时助理')
        self.assertNotIn('temporary_org', done)
        expired, = done['archived_rooms']
        self.assertEqual((expired['id'], expired['parent_id'], expired['lifecycle']), (rid, 'one', 'expired'))
        self.assertTrue(expired['temporary'])
        self.assert_public(done, self.graph)

    def test_cancel_after_revocation(self):
        paused = self.execute(*dispatch('临时助理', False), status='待确认')
        restricted = deepcopy(self.graph)
        restricted['areas'][0]['model_whitelist'] = []
        updated = board.update(self.folder, restricted)
        self.assertNotEqual(paused['scope'], tasks.scope(updated))
        diff = org_adjust.diff_scope(paused, updated, paused['version'])
        self.assertIn('撤销可用于增员的模型', str(diff['summary']))
        self.assertFalse(diff['escalated'])
        with self.assertRaisesRegex(ValueError, '配置或授权已变化'):
            self.hub.request(dict(op='respond', id=paused['id'], rev=paused['rev'], message='继续'))
        self.hub.request(dict(op='cancel', id=paused['id'], rev=paused['rev']))
        cancelled = self.hub.main.tasks.load(paused['id'])
        self.assertEqual(cancelled['status'], '已取消')
        self.assertNotIn('temporary_org', cancelled)
        expired, = cancelled['archived_rooms']
        self.assertEqual((expired['id'], expired['lifecycle']), (tasks.current(paused)['target'], 'expired'))
        self.assertEqual(board.load(self.folder), updated)

    def test_temporary_retry(self):
        failed = self.execute(tool('create_room', name='临时助理', visible=False),
                              tool('request_task', wait=True, target='临时助理', message='核对'),
                              tool('nonexistent_tool'), status='失败')
        self.assertIn('未授权工具', failed['error'])
        self.assertEqual(tasks.current(failed)['target'], failed['temporary_org']['rooms'][0]['id'])
        done = self.execute(dict(result='备用核对完成'), dict(result='清单汇总完毕'), resume=failed, backup=True)
        self.assertEqual([c[0] for c in self.calls], ['临时助理', '组长'])
        self.assertEqual(done['nodes'][1]['profile'], 'spare')
        self.assertNotIn('temporary_org', done)
        self.assert_public(done, self.graph)

    def test_mixed(self):
        # 私有连线已存在时，新增、归档固定员工也只能写入公共部分。
        create = tool('create_room', name='常驻')
        paused = self.execute(tool('create_room', name='随行', visible=False), create, create,
                              dict(confirm='是否继续？'), status='待确认')
        public = board.load(self.folder)
        self.assert_public(paused, public)
        self.assertEqual(public['revision'], self.graph['revision'] + 1)
        self.assertEqual([r['name'] for r in public['rooms']], ['main', '组长', '同事', '常驻'])
        temp, = paused['temporary_org']['rooms']
        self.assertEqual(temp['name'], '随行')
        done = self.execute(tool('archive_room', target='常驻'), tool('request_task', wait=True, target='随行', message='核对'),
                            dict(result='核对无误'), dict(result='已汇总'), resume=paused)
        self.assertEqual(done['nodes'][1]['target'], temp['id'])
        self.assertEqual({r['name']: r['lifecycle'] for r in done['archived_rooms']},
                         {'常驻': 'archived', '随行': 'expired'})
        self.assert_public(done, dict(self.graph, revision=public['revision'] + 1))

    def test_copy_does_not_delegate_management(self):
        self.execute(tool('create_room', name='助理'), dict(result='已安排'))
        graph = board.load(self.folder)
        original = graph['rooms'][-1]['id']
        for history in (False, True):
            graph = self.hub.request(dict(op='copy_room', target=original, history=history,
                                          name='副本' + str(int(history)), revision=graph['revision']))
            clone = graph['rooms'][-1]['id']
            self.assertEqual(any(clone in edge for edge in graph['edges']), history)
            self.assertEqual(org_adjust.direct_parent(graph, original), 'one')
            self.assertFalse(org_adjust.direct_parent(graph, clone))
            self.assertFalse(relations.allowed(graph, 'one', clone, 'supervise'))
            with self.assertRaisesRegex(ValueError, '只能归档自己的直属下级'):
                org_adjust.remove_room_from_graph(graph, 'one', clone)

    def test_permanent(self):
        paused = self.execute(*dispatch('固定助理', True), status='待确认')
        g = board.load(self.folder)
        self.assertEqual(g['revision'], self.graph['revision'] + 1)
        self.assert_public(paused, g)
        self.assertNotIn('temporary_org', paused)
        rid = tasks.current(paused)['target']
        child = by_id(g['rooms'], rid)
        # 在 request_task 发起的当轮，模型就能按用途及忙闲选择新员工。
        candidate = by_id(self.calls[1][2]['connections'], rid)
        self.assertEqual((candidate['model_note'], candidate['busy']), ('综合分析；规划', False))
        self.assertIn('delegate', self.calls[1][2]['actions']['固定助理'])
        self.assertEqual((child['name'], child['parent_id'], child['lifecycle']), ('固定助理', 'one', 'permanent'))
        self.assertTrue(child['visible'] and not child['temporary'])
        parent = by_id(g['rooms'], 'one')
        for key in ('profile', 'backup', 'delegate', 'bridge', 'context', 'policy', 'memory', 'color',
                    'tool_plan', 'tool_protocol', 'auto_clear_minutes', *board.SYSTEM_KEYS):
            self.assertEqual(child[key], parent[key], key)
        self.assertTrue(child['deny_files'] and child['mode'] == 'controlled' and not child['agent'])
        self.assertFalse(child['level'] or child.get('mcp_tools') or child.get('notes') or child['workspace'])
        self.assertEqual(areas.access(g), areas.access(self.graph))
        self.assertEqual(areas.access(g)['one'][0], 2)
        self.assertTrue(relations.allowed(g, 'one', rid, 'supervise'))
        self.assertFalse(relations.allowed(g, rid, 'one', 'delegate'))
        with self.assertRaisesRegex(ValueError, '画布'):
            board.update(self.folder, deepcopy(self.graph))
        with self.assertRaisesRegex(ValueError, '画布'):
            self.hub.request(dict(op='queue', source='main', target='one', message='旧请求', revision=self.graph['revision']))

        self.hub.close()
        self.hub = Hub(Desk(self.folder))
        archive = tool('archive_room', target=rid)
        blocked = self.execute(tool('list_connections'), archive, dict(result='保留员工'))
        info = self.calls[0][2]
        peer = by_id(info['connections'], rid)
        self.assertTrue(peer['direct'] and peer['busy'] and peer['accepting'] and peer['visible'])
        self.assertEqual((peer['profile'], peer['model'], peer['model_note']), ('lead', 'model-lead', '综合分析；规划'))
        self.assertIn('delegate', peer['actions'])
        self.assertEqual(json.loads(blocked['nodes'][0]['steps'][0]), ['list_connections', {}, info['connections']])
        self.assertIn('综合分析；规划', self.calls[1][1])
        self.assertIn('未结束任务', self.calls[2][1])
        self.assert_public(blocked, g)
        done = self.resume_child(paused, '固定助理')
        self.assert_public(done, g)
        store = self.hub.main.tasks
        draft = artifacts.create(store, task_id=done['id'], node_id=done['nodes'][1]['id'], room_id=rid,
                                 name='待交接', content='初版')
        self.execute(archive, dict(result='等待交接'))
        self.assertFalse(by_id(self.calls[0][2]['connections'], rid)['busy'])
        self.assertIn('未交接成果', self.calls[1][1])
        self.assertEqual(board.load(self.folder), g)
        artifacts.deliver(store, draft['id'], done['id'])
        removed = self.execute(archive, archive, dict(result='归档完毕'))
        self.assertNotIn(rid, str(self.calls[1][2]['connections']))
        self.assertNotIn('固定助理', self.calls[1][2]['actions'])
        record, = removed['archived_rooms']
        self.assertEqual((record['id'], record['parent_id'], record['lifecycle']), (rid, 'one', 'archived'))
        self.assert_public(removed, dict(self.graph, revision=g['revision'] + 1))
        for tree, kind in ((done, 'ai_room_created'), (removed, 'ai_room_archived')):
            events = self.hub.request(dict(op='timeline', task=tree['id']))
            self.assertEqual([e['ref'] for e in events if e['kind'] == kind], [rid])

    def test_profiles(self):
        g = self.graph
        parent = g['rooms'][1]
        self.execute(tool('list_connections'), dict(result='已查阅'))
        info = self.calls[0][2]
        self.assertEqual({p['id']: p['model_note'] for p in info['available_profiles']},
                         {'lead': '综合分析；规划', 'spare': '长文审校'})
        peer = by_id(info['connections'], 'two')
        self.assertFalse(peer['busy'] or peer['direct'])
        self.assertEqual((peer['profile_name'], peer['model_note']), ('配置-spare', '长文审校'))
        for secret in ('配置私有指令', '私人笔记', '同事私有记忆', 'oit:missing', str(self.folder)):
            self.assertNotIn(secret, str(info))
        for key in ('profile', 'backup'):
            for ref in ('other', 'demo', 'oit:missing'):
                with self.subTest(key=key, ref=ref):
                    self.execute(tool('create_room', name='无效绑定', **{key: ref}), dict(result='放弃增员'))
                    self.assertIn('未授权', self.calls[1][1])
                    self.assertEqual(board.load(self.folder), g)

        changed = deepcopy(g)
        for choices in ([], ['other'], ['oit:missing']):
            changed['areas'][1]['model_whitelist'] = choices
            changed = board.update(self.folder, changed)
            rejected = self.execute(tool('create_room', name='空集'), dict(result='放弃增员'))
            self.assertEqual(self.calls[0][2]['available_profiles'], [])
            self.assertIn('没有可用配置', self.calls[1][1])
            self.assert_public(rejected, changed)
        a, b = g['areas']
        for group in (a, b):
            group.pop('model_whitelist')
        self.assertEqual(org_adjust.area_profiles(g, parent), {'lead', 'spare'})
        with patch.dict(parent, backup='oit:missing'):
            new, rid = org_adjust.add_room_to_graph(g, dict(name='不继承失效备用'), creator_id='one')
            self.assertEqual(by_id(new['rooms'], rid)['backup'], '')
        with patch.dict(parent, profile='oit:missing'), self.assertRaisesRegex(ValueError, '未授权'):
            org_adjust.add_room_to_graph(g, dict(name='失效主配置'), creator_id='one')
        for invalid in (dict(model_whitelist=['lead', 'lead']), dict(model_whitelist='lead'),
                        dict(model_notes={'lead': '长' * 241}), dict(model_notes={'lead': False})):
            with patch.dict(a, invalid), self.assertRaisesRegex(ValueError, '工作区模型'):
                board.validate(g)
        # 模型配置自带 model_note：工作区未覆盖时自动继承，并在提示词、connections 与 available_profiles 中可见。
        inherited = deepcopy(board.load(self.folder))
        for group in inherited['areas']:
            group.pop('model_notes', None)
        inherited['areas'][0]['model_whitelist'] = ['lead', 'spare']
        inherited['areas'][1]['model_whitelist'] = ['lead', 'spare']
        by_id(inherited['profiles'], 'lead')['model_note'] = '默认规划与统筹'
        by_id(inherited['profiles'], 'spare')['model_note'] = '默认深度校对'
        board.validate(inherited)
        inherited = board.update(self.folder, inherited)
        saved_g = deepcopy(inherited)
        try:
            self.execute(tool('list_connections'), dict(result='已核对默认建议'))
            def_info = self.calls[0][2]
            self.assertEqual({p['id']: p['model_note'] for p in def_info['available_profiles']},
                             {'lead': '默认规划与统筹', 'spare': '默认深度校对'})
            self.assertEqual(by_id(def_info['connections'], 'two')['model_note'], '默认深度校对')
            from orchestra import protocol
            prompt_text = protocol.prompt(dict(policy='silent', tools=workspace.CREATE_ROOM_OP, info=def_info, notes=''))
            self.assertIn('默认规划与统筹', prompt_text)
            self.assertIn('默认深度校对', prompt_text)
            # 本地配置超过 240 字被拒绝
            too_long = deepcopy(inherited)
            by_id(too_long['profiles'], 'lead')['model_note'] = '长' * 241
            with self.assertRaisesRegex(ValueError, '模型建议'):
                board.validate(too_long)
            # OIT 共享配置 model_note 持久化、暴露及回退读取
            from orchestra.profiles import Catalog
            cat = Catalog(self.folder)
            cfg = cat.reload()
            cid = cfg.add_config('共享建议模型')
            cfg.set_profile(cid, preset='custom', base_url='https://example.invalid/v1',
                            model='test-model', protocol='openai', model_note='  OIT默认分工建议  ')
            self.assertEqual(cfg.profile(cid)['model_note'], 'OIT默认分工建议')
            cat.version = cat.stamp()
            row = next(r for r in cat.view()['rows'] if r['id'] == 'oit:' + cid)
            self.assertEqual(row['model_note'], 'OIT默认分工建议')
            self.assertEqual(org_adjust.model_note(inherited, parent, 'oit:' + cid, catalog=cat), 'OIT默认分工建议')
            # 工作区覆盖优先于模型配置默认值
            overridden = deepcopy(inherited)
            overridden['areas'][0]['model_notes'] = {'oit:' + cid: '本区覆盖建议'}
            self.assertEqual(org_adjust.model_note(overridden, parent, 'oit:' + cid, catalog=cat), '本区覆盖建议')
            with self.assertRaisesRegex(ValueError, '模型建议'):
                cat._apply(cfg, cid, dict(preset='custom', protocol='openai', base_url='https://example.invalid/v1', model_note='长' * 241))
        finally:
            self.graph = board.update(self.folder, dict(g, revision=saved_g['revision']))

    def test_authority(self):
        g = self.graph
        for key, value in (('parent_id', 'two'), ('parent_room', 'two'), ('level', 5), ('mcp_tools', ['local'])):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, '不接受参数'):
                tool_registry.normalize(tool('create_room', name='越权', **{key: value}), workspace.CREATE_ROOM_OP)
        with self.assertRaisesRegex(ValueError, '直属'):
            org_adjust.add_room_to_graph(g, dict(name='冒用上级', parent_id='two'), creator_id='one')
        with self.assertRaisesRegex(ValueError, '直属'):
            org_adjust.add_room_to_graph(g, dict(name='无管理权'), creator_id='two')
        # 普通连线即使授权了监督，也不自动取得归档权。
        self.execute(tool('archive_room', target='同事'), dict(result='保留原员工'))
        self.assertIn('只能归档自己的直属下级', self.calls[1][1])
        self.assertEqual(board.load(self.folder), g)
        middle, mid = org_adjust.add_room_to_graph(g, dict(name='中层'), creator_id='one')
        deep, leaf = org_adjust.add_room_to_graph(middle, dict(name='末级'), creator_id=mid)
        for rid in (leaf, mid):
            with self.assertRaisesRegex(ValueError, '直属下级'):
                org_adjust.remove_room_from_graph(deep, 'one', rid)
        with patch.dict(deep['rooms'][1], parent_id=mid), self.assertRaisesRegex(ValueError, '循环'):
            board.validate(deep)
        with patch.dict(deep['rooms'][-1], parent_id='two'), self.assertRaisesRegex(ValueError, '直接连接'):
            board.validate(deep)
        req = dict(source='main', target='one', message='组织调整')
        for changes, scheduled in ((dict(delegate=False), False), (dict(mode='chat'), False),
                                   (dict(mode='native'), False), ({}, True)):
            job = Job(self.hub.main, dict(req, scheduled=scheduled), g)
            job.rooms['one'].update(changes)
            node = tasks.current(job.t)
            _, _, tools = job._refresh_links('one', node, job.rooms['one'])
            for op in ('create_room', 'archive_room'):
                self.assertNotIn(op, tools)
                with self.assertRaisesRegex(ValueError, '无权管理'):
                    job._change_staff(node, op, {})
        # 旧任务不能在新版本上执行增员或归档，即使普通连线及模型没有改变。
        current = board.update(self.folder, middle)
        stale = Job(self.hub.main, req, current)
        updated = board.update(self.folder, dict(current, theme='gold'))
        for action in (tool('create_room', name='迟到增员'), tool('archive_room', target=mid)):
            with self.assertRaisesRegex(ValueError, '画布已改变'):
                stale._change_staff(tasks.current(stale.t), action['tool'], action['args'])
            self.assertEqual(board.load(self.folder), updated)


if __name__ == '__main__':
    result = unittest.main(exit=False).result
    if not result.wasSuccessful():
        sys.exit(1)
    print('Orchestra 直属员工、临时续办、派工与归档 OK')
