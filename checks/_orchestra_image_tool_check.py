"""真实调度，拦截生图网络层；仅在临时画布验证真实请求、授权与回退。"""
import base64
import io
import json
import struct
import zlib
from types import SimpleNamespace
from _orchestra_approvals_check import allow, setup_org, Path, tempstore, shutil, patch, reply, wait
from orchestra import areas, files_flow, image_tool, tasks, tool_registry, verifier, workspace
from ai_assist import ai_http


def png(color, size=1):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    head = struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)
    pixels = (bytes(1) + color*size)*size
    return (files_flow.PNG + chunk(b'IHDR', head) + chunk(b'IDAT', zlib.compress(pixels, 0))
            + chunk(b'IEND', b''))


def denied(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except (ValueError, ai_http.AIError):
        return
    raise AssertionError('未拒绝越权或失效操作')


def run(hub, graph, project):
    request = hub.request
    graph['rooms'][1].update(level=2, tool_plan='files')
    graph['areas'] = [dict(id='docs', name='资料', color='jade', x=-280, y=0, w=720, h=200, folders=[str(project)])]
    graph = request(dict(op='save_board', board=graph))
    catalog = hub.main.catalog
    catalog.reload().task_assign['image'] = 'offline'
    config = dict(model='gpt-image-1', api_key='offline-secret', base_url='https://offline.invalid/v1', protocol='openai')
    def file(name, data, mime='image/png'):
        return dict(name=name, type=mime, data=base64.b64encode(data).decode())
    first, second = png(b'abc'), png(b'def')
    output = png(b'xyz', 1024)
    denied(image_tool.png, first[:25] + b'X' + first[26:], 'image/png')
    denied(image_tool.png, first[:-1], 'image/png')
    req = dict(op='queue', source='main', target='one', message='请根据第二张参考图生图', revision=graph['revision'],
               files=[file('private.png', first), file('note.txt', b'private-note', 'text/plain'), file('ref.png', second)])
    args = dict(path='test.png', prompt='窗台上的花', references=[2])
    tool = dict(tool='generate_image', args=args)
    tools = {'generate_image': image_tool.SIGNATURE}
    for bad in (dict(url='http://bad'), dict(references=[0]), dict(references=['a.png']), dict(references=[True])):
        denied(tool_registry.normalize, dict(tool, args=dict(args, **bad)), tools)
    tree = tasks.create(req, graph, catalog.stamp())
    node = tree['nodes'][0]
    node.update(provider='codex', tool_names=['generate_image'])
    job = SimpleNamespace(t=tree, desk=hub.main, graph=graph)
    scope = areas.effective(graph, graph['rooms'][1])
    worker = tasks.node('one', 'two', '测试', parent=node['id'], action='delegate')
    denied(image_tool.references, job, worker, [1])
    node['reference_targets'] = ['two']
    assert image_tool.references(job, worker, [2])[0][0] == second
    denied(image_tool.references, job, dict(worker, parent='other'), [1])
    denied(image_tool.references, job, worker, [2, 2])
    denied(image_tool.references, job, node, [3])
    denied(workspace.require_writable, scope, project/'test.png')
    def respond(req, timeout, opener=None, **kwargs):
        assert req.full_url == 'https://offline.invalid/v1/images/edits' and kwargs['retry_tls'] is False
        assert req.data.count(b'name="image[]"') == 1 and second in req.data and first not in req.data
        assert all(value not in req.data for value in (b'private-note', b'private.png', b'ref.png'))
        return io.BytesIO(json.dumps(dict(data=[dict(b64_json=base64.b64encode(output).decode())])).encode())
    hub.auto_approve = False
    store = hub.main.tasks
    with patch.object(catalog, 'resolve', return_value=config), patch.object(ai_http, '_open_url', side_effect=respond) as http, \
            patch('ai_assist.usage_log.record_entry'):
        for bad in (dict(level=1), dict(tool_plan='chat'), dict(portal='other'), dict(mounts=[])):
            assert not image_tool.profile(job, node, dict(scope, **bad))
        assert not image_tool.profile(SimpleNamespace(t=dict(tree, scheduled=True)), node, scope)
        for path in ('test.js', '../escape.png', str(project/'absolute.png')):
            denied(image_tool.generate, job, node, dict(scope, level=5), dict(args, path=path))
        with patch.object(catalog, 'resolve', return_value=dict(config, supports_vision=False)):
            denied(image_tool.generate, job, node, scope, args)
        denied(ai_http.generate_image, dict(config, model='other'), '花', reference_images=[(first, '')], strict_inline=True)
        denied(ai_http.generate_image, config, '花', reference_images=[(first, ''), (b'invalid', '')], strict_inline=True)
        with patch('orchestra.runtime.turn', return_value=reply(**tool)):
            tid = request(req)['id']
            pending = wait(hub, tid, '等待授权')
            request(dict(op='approve', id=tid, approval=pending['approval']['id'], accept=False))
            assert store.load(tid)['status'] == '已取消' and not http.called
        with patch('orchestra.runtime.turn', side_effect=[reply(**tool), reply(**tool), reply(result='已生成 test.png')]):
            tid = request(req)['id']
            pending = wait(hub, tid, '等待授权')
            approval = pending['approval']
            assert '参考图 2' in approval['detail'] and 'offline-secret' not in str(approval) and not approval.get('scope')
            assert not http.called
            allow(hub, pending)
            done = wait(hub, tid, '已完成')
        target = project/'test.png'
        assert http.call_count == 1 and target.read_bytes() == output and not done.get('effect')
        assert done['diagnostics']['generation_references'] == done['diagnostics']['generated_images'] == 1
        claim = '已将参考图发给生图模型'
        delivery = done['nodes'][0]
        verifier.declare(delivery, claim, dict(claims=['reference_image']))
        ledger = verifier.build_ledger(done)
        assert not verifier.detect_fabrication(delivery, claim, ledger)
        for c in ledger['tool_calls']:
            if c['tool'] == 'generate_image':
                c['args']['references'] = []
        assert verifier.detect_fabrication(delivery, claim, ledger)
        assert done['completion_report']['evidence_level'] == 'static' and done['write_epoch'] == 1
        assert len(store.file_revisions(tid)) == 1 and len(output) > files_flow.MAX_SNAPSHOT
        denied(files_flow.snapshot, target)
        denied(image_tool.generate, job, node, scope, args)
        preview = request(dict(op='task_file_preview', task=tid, revision=graph['revision']))
        assert preview['count'] == 1 and 'PNG' in preview['files'][0]['diff_text']
        rollback = dict(op='task_file_rollback', task=tid, revision=graph['revision'], plan=preview['plan'], confirm=True)
        target.write_bytes(first)
        denied(request, rollback)
        target.write_bytes(output)
        request(rollback)
        assert not target.exists()
        request(dict(op='file_rollback', task=tid, id=store.file_revisions(tid)[0]['id'], confirm=True))
        assert target.read_bytes() == output
        print('逐次授权、参考图筛选、真实 multipart 请求、幂等防重、超 2 MiB 图片历史回退 OK')
        hub.auto_approve = True
        for index, failure in enumerate((TimeoutError(), lambda *a, **kw: (target.write_bytes(first), respond(*a, **kw))[1])):
            target.unlink(missing_ok=True)
            http.side_effect = failure
            with patch('orchestra.runtime.turn', return_value=reply(**tool)):
                tid = request(req)['id']
                failed = wait(hub, tid, '失败')
                assert not failed.get('approval')
            assert http.call_count == index + 2 and failed['effect'] and not tasks.restartable(failed)
            assert '计费' in tasks.recovery_info(failed, graph)['verification_label']
            assert not store.file_revisions(tid) and (not target.exists() if not index else target.read_bytes() == first)
    print('生图超时、并发抢建保留待核实状态，不重发、不覆盖 OK')


if __name__ == '__main__':
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-image-')).resolve()
    hub, graph = setup_org(root)
    try:
        project = root/'project'
        project.mkdir()
        run(hub, graph, project)
    finally:
        hub.close()
        shutil.rmtree(root, ignore_errors=True)
    print('Orchestra 原生生图 OK')
