"""真实画布页面的经验与技能交互检查；模拟时序后再接临时画布的真实后端。"""
from http.server import ThreadingHTTPServer
import secrets
import threading
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempstore


if __name__ == '__main__':
    root = tempstore.mkdtemp('misc', prefix='orchestra-experience-ui-')
    try:
        env = dict(os.environ, TMP=root, TEMP=root, TMPDIR=root)
        modules = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
        if modules.is_dir():
            env['NODE_PATH'] = os.pathsep.join(filter(None, [env.get('NODE_PATH'), str(modules)]))
        from orchestra.__main__ import Handler
        from _orchestra_p14_check import setup_org
        class Quiet(Handler):
            def log_message(self,*args): pass
        hub,g=setup_org(Path(root))
        try:
            req=dict(op='knowledge',scope='experience',owner='one')
            hub.request(dict(req,action='add',summary='联调经验',revision=hub.request(req)['revision']))
            with ThreadingHTTPServer(('127.0.0.1',0),Quiet) as server:
                server.desk,server.host,server.token=hub,'127.0.0.1:'+str(server.server_port),secrets.token_urlsafe()
                threading.Thread(target=server.serve_forever,daemon=True).start()
                try:
                    subprocess.run(['node',str(Path(__file__).with_suffix('.js')),'http://'+server.host+'/workflow#'+server.token],
                                   cwd=ROOT,env=env,timeout=75,check=True)
                    item,=hub.request(req)['entries']
                    assert item['summary']=='联调修订' and not item['enabled']
                finally:
                    server.shutdown()
        finally:
            hub.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('共享记忆：经验与技能真实页面、确认与版本隔离 OK')
