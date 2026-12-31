"""按员工裁剪宿主工具，外部 MCP 仅可使用画布本地登记的命令与工具。"""
import json
from pathlib import Path
import queue
import re
import subprocess
import threading
import time
from .board import require
from .tool_registry import DESCRIPTIONS
from . import devkit

PLANS = {
    'auto': None, 'chat': set(),
    'lookup': set('list_files read_file read_handoff list_artifacts read_artifact courses progress read_whiteboard'.split()),
    'files': set('update_plan list_files read_file write_file generate_image handoff_file read_handoff create_artifact list_artifacts read_artifact'.split()),
    'dev': set('update_plan list_files read_file write_file generate_image run_test run_program handoff_file read_handoff create_artifact list_artifacts read_artifact'.split()),
    'manage': set(DESCRIPTIONS)-set('discover_tools run_program run_test write_file generate_image read_file list_files handoff_file courses progress'.split()),
    'oit': {'courses','progress'}, 'custom': set()
}


PLANS['lookup'].update(devkit.READ)
PLANS['files'].update(devkit.READ|devkit.EDIT)
PLANS['dev'].update(devkit.READ|devkit.EDIT|devkit.PROGRAM)


def catalog():
    # discover_tools 是宿主的动态查询入口，不是可单独签发的员工权限。
    labels = {**DESCRIPTIONS, **devkit.definitions()[1]}
    labels.pop('discover_tools', None)
    return labels


def protocol(room, provider):
    """API 沿用原生调用及自动回退；CLI 仍由 engine 使用通道或文本协议。"""
    return room.get('tool_protocol', 'auto') if provider == 'api' else 'json'


def validate(room):
    require(isinstance(room.get('tool_plan','auto'),str) and room.get('tool_plan','auto') in PLANS,'工具方案无效')
    require(room.get('tool_protocol','auto') in ('auto','json','native'),'工具协议无效')
    for key in ('tool_allow','mcp_tools'):
        values=room.get(key,[])
        require(isinstance(values,list) and len(values)<=64 and all(isinstance(v,str) and
                re.fullmatch('[A-Za-z0-9_-]{1,48}',v) for v in values),'工具选择无效')
    require(set(room.get('tool_allow',[]))<=catalog().keys(),'未知工具')


def select(room, tools):
    plan=room.get('tool_plan','auto')
    allowed=set(room.get('tool_allow',[])) if plan=='custom' else PLANS[plan]
    return {k: v for k, v in tools.items() if k != 'discover_tools' and (allowed is None or k in allowed)}


def registry(folder):
    path=folder/'mcp_tools.json'
    if not path.is_file():
        return {}
    try:
        raw=json.loads(path.read_text('utf-8-sig'))
        require(isinstance(raw,dict) and len(raw)<=64,'MCP 登记格式无效')
        for key,s in raw.items():
            require(re.fullmatch('[A-Za-z0-9_-]{1,48}',key) and isinstance(s,dict),'MCP 名称无效')
            exe=Path(s['command'])
            require(exe.is_absolute() and not str(exe).startswith('\\\\') and exe.suffix.lower() not in ('.bat','.cmd') and exe.is_file(),'MCP 需要本地可执行文件绝对路径')
            require(isinstance(s.get('args',[]),list) and all(isinstance(a,str) for a in s.get('args',[])),'MCP 启动参数无效')
            require(isinstance(s['tool'],str) and s['tool'] and isinstance(s['description'],str)
                    and 0<len(s['description'])<=800,'MCP 工具或说明无效')
        return raw
    except (KeyError,TypeError,OSError,UnicodeError,json.JSONDecodeError) as exc:
        raise ValueError('请检查画布 mcp_tools.json 配置') from exc


def describe(spec,payload):
    return ('外部程序以本机权限运行，无法实施工作区隔离。\n程序及参数：'+
            json.dumps([spec['command'],*spec.get('args',[])],ensure_ascii=False)+
            '\n工具：'+spec['tool']+'\n输入：'+json.dumps(payload,ensure_ascii=False,sort_keys=True))


def invoke(spec,payload,cancel,timeout):
    """一次审批对应一次 stdio 会话，参数只写入标准输入。"""
    deadline=time.monotonic()+timeout
    require(not cancel.is_set() and timeout>0,'已取消或超时')
    proc=subprocess.Popen([spec['command'],*spec.get('args',[])],stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    result=queue.Queue()
    def rpc(method,params,ident=None):
        req=dict(jsonrpc='2.0',method=method,params=params)
        if ident is not None:
            req['id']=ident
        proc.stdin.write((json.dumps(req)+'\n').encode())
        proc.stdin.flush()
        if ident is None:
            return
        while True:
            line=proc.stdout.readline(1048577)
            require(line and len(line)<=1048576,'MCP 进程退出或响应过大')
            data=json.loads(line)
            if data.get('id')==ident and 'method' not in data:
                require('result' in data,'MCP 服务拒绝操作')
                return data['result']
    def session():
        try:
            rpc('initialize',dict(protocolVersion='2025-03-26',capabilities={},
                                  clientInfo=dict(name='Orchestra',version='1')),1)
            rpc('notifications/initialized',{})
            reply=rpc('tools/call',dict(name=spec['tool'],arguments=payload),2)
            require(not reply.get('isError'),'MCP 工具执行失败')
            result.put(json.dumps(reply,ensure_ascii=False)[:24000])
        except Exception as exc:
            result.put(exc)
    worker=threading.Thread(target=session,daemon=True)
    worker.start()
    try:
        while time.monotonic()<deadline and not cancel.is_set():
            try:
                value=result.get(timeout=.1)
            except queue.Empty:
                continue
            if isinstance(value,Exception):
                raise ValueError('MCP 调用失败，请检查服务配置及参数') from value
            return value
        raise ValueError('MCP 任务取消或超时')
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        worker.join(1)
        proc.stdin.close()
        proc.stdout.close()
