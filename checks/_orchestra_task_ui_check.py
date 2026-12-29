"""真实工作流页面、隔离的任务快照与请求；不启动工作台、模型或工具。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore


if __name__ == '__main__':
    root = tempstore.mkdtemp('misc', prefix='orchestra-task-ui-')
    try:
        env = dict(os.environ, TEMP=root, TMP=root, TMPDIR=root)
        modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
        if modules.is_dir():
            env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
        subprocess.run(['node', str(Path(__file__).with_suffix('.js'))],
                       cwd=ROOT, env=env, timeout=70, check=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('任务界面：入口去重、原任务补充、异常恢复与按需诊断 OK')
