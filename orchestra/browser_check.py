"""受控网页自检：仅向一次性浏览器提供获批文件，不加载用户浏览器或任意测试脚本。"""
import json
import os
from pathlib import Path
import shutil

import tempstore
from . import files_flow, project_tools, workspace
from .board import require

SIGNATURES = {'browser_test': 'folder?,path,files,steps?,viewport?'}
DESCRIPTIONS = {'browser_test': 'L3 起：逐次审批的离线网页自检。path 是 HTML 入口，files 必须列出全部本地依赖（含入口），不运行项目测试脚本、不访问外网或其他本机文件。steps 支持 click/press/assert_text/assert_visible/assert_attribute/assert_canvas/snapshot/assert_changed；仅首帧成功不代表交互或美术合格。需要 Node、Playwright 和 Edge/Chromium，缺少时明确受阻，不自动安装'}
ACTIONS = ['click', 'press', 'assert_text', 'assert_visible', 'assert_attribute', 'assert_canvas', 'snapshot', 'assert_changed']
EXTENSIONS = {'.html', '.htm', '.js', '.mjs', '.css', '.json', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.woff', '.woff2', '.ttf', '.wasm', '.txt'}
MAX_TOTAL = 24 * 1024 * 1024


def spec():
    return dict(type='object', required=['action', 'selector'], additionalProperties=False, properties=dict(
        action=dict(type='string', enum=ACTIONS), selector=dict(type='string', minLength=1, maxLength=240),
        text=dict(type='string', maxLength=1000), attribute=dict(type='string', maxLength=80),
        key=dict(type='string', maxLength=40), x=dict(type='integer', minimum=0, maximum=2048),
        y=dict(type='integer', minimum=0, maximum=2048)))


def _inputs(room, args):
    require(room.get('level', 0) >= 3 and room.get('mode', 'controlled') == 'controlled'
            and not room.get('deny_files') and not room.get('portal'), '需要获准运行自检的受控工作区')
    scope = dict(room, level=2)
    folder = args.get('folder', '')
    base = workspace.root(scope, folder)
    entry = args.get('path')
    names = args.get('files')
    require(isinstance(names, list) and 1 <= len(names) <= 64 and all(isinstance(n, str) for n in names), '请明确列出 1 至 64 个网页文件')
    require(isinstance(entry, str) and entry in names and Path(entry).suffix.lower() in ('.html', '.htm'), '入口必须是 files 中的 HTML 文件')
    require(len(set(names)) == len(names), '文件不能重复')
    files = {}
    total = 0
    for name in names:
        path = workspace.resolve(scope, name, folder)
        require(path.is_file() and path.relative_to(base).as_posix() == name
                and path.suffix.lower() in EXTENSIONS and path.stat().st_size <= 8*1024*1024,
                '仅支持规范相对路径及不超过 8 MiB 的网页资源')
        with path.open('rb') as stream:
            data = stream.read(8*1024*1024+1)
        total += len(data)
        require(total <= MAX_TOTAL and len(data) <= 8*1024*1024, '网页自检文件总量超过 24 MiB')
        files[name] = data
    steps = args.get('steps', [])
    require(isinstance(steps, list) and len(steps) <= 24, '最多 24 步交互')
    for step in steps:
        require(isinstance(step, dict) and step.get('action') in ACTIONS and isinstance(step.get('selector'), str)
                and 0 < len(step['selector']) <= 240 and set(step) <= set(spec()['properties']), '交互步骤无效')
        for key in ('text', 'attribute', 'key'):
            require(key not in step or isinstance(step[key], str) and len(step[key]) <= (1000 if key == 'text' else 80), '交互参数无效')
        require(all(type(step[k]) is int and 0 <= step[k] <= 2048 for k in ('x', 'y') if k in step), '点击位置无效')
        require(('x' in step) == ('y' in step), '点击坐标须同时填写')
        required = {'press': ('key',), 'assert_text': ('text',), 'assert_attribute': ('attribute', 'text')}.get(step['action'], ())
        require(all(k in step and step[k] for k in required), '该交互缺少必要参数')
    require(args.get('viewport', 'desktop') in ('desktop', 'mobile'), '窗口仅支持 desktop 或 mobile')
    return base, files


def execute(room, args, approve, *, cancel=None, progress=None, timeout=120):
    base, files = _inputs(room, args)
    node = project_tools._which('node')
    require(node, '缺少 Node，未运行网页自检；请先配置现有运行环境')
    detail = (f"入口：{args.get('folder') or 'D1'}/{args['path']}\n窗口：{args.get('viewport', 'desktop')}\n"
              '仅在独立临时浏览器执行以下快照；外网、本机其他文件、下载、弹窗和持久化权限均禁止。\n'
              + '\n'.join(f'{name} · {len(data)} 字节 · SHA {files_flow.version(data)}' for name, data in files.items())
              + '\n交互：' + json.dumps(args.get('steps', []), ensure_ascii=False))
    require(approve and approve('运行隔离网页自检', detail, readonly=True), '用户拒绝网页自检')
    # 审批和运行使用同一份内容；不能在等候授权期间换掉入口或依赖。
    current_base, current = _inputs(room, args)
    require(current_base == base and current == files, '审批后网页文件已改变，请重新确认')
    root = Path(tempstore.mkdtemp('misc', prefix='orchestra-browser-')).resolve()
    try:
        resources = root/'resources'
        resources.mkdir()
        for name, data in files.items():
            dest = resources/name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        config = root/'request.json'
        config.write_text(json.dumps(dict(path=args['path'], files=list(files), steps=args.get('steps', []),
                                         viewport=args.get('viewport', 'desktop')), ensure_ascii=False), encoding='utf8')
        # 不从测试项目解析 Node 包；沿用用户配置的 NODE_PATH，不自动下载或安装依赖。
        env = dict(os.environ, TEMP=str(root), TMP=str(root), TMPDIR=str(root))
        # 使用已安装的模块，避免就近从待验项目加载同名依赖。
        modules = Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
        if modules.is_dir():
            env['NODE_PATH'] = os.pathsep.join(filter(None, (env.get('NODE_PATH'), str(modules))))
        output = project_tools.run([node, str(Path(__file__).with_suffix('.js')), str(config)],
                                   root, cancel=cancel, progress=progress, timeout=min(timeout, 90), env=env)
        receipt = root/'receipt.json'
        require(receipt.is_file(), '浏览器未返回有效回执，请检查 Node、Playwright 和 Edge/Chromium；不能视为测试通过')
        info = json.loads(receipt.read_text(encoding='utf8'))
        require(type(info.get('passed')) is bool and isinstance(info.get('checks'), list)
                and info['passed'] == (output.metadata['returncode'] == 0), '浏览器回执无效')
        if info.get('unavailable'):
            raise project_tools.ProgramNotStarted('网页自检未启动，请核对 Node、Playwright 和 Edge/Chromium 的配置，不要自动安装或改用任意脚本')
        output.browser_receipt = dict(root=workspace.version_key(base), files=[dict(path=n, sha=files_flow.version(d)) for n, d in files.items()],
                                      checks=info['checks'], interactions=info.get('interactions', 0),
                                      frame=info.get('frame', False), viewport=args.get('viewport', 'desktop'))
        return output
    finally:
        shutil.rmtree(root, ignore_errors=True)
