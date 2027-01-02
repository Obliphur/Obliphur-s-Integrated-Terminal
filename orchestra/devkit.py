"""开发能力的共同入口：模型说明与宿主执行共用一组定义。"""
from functools import lru_cache

READ = {'read_file','search_files','search_code','file_diff','read_result'}
EDIT = {'edit_file','apply_patch','file_manage'}
PROGRAM = {'git','project_test','browser_test'}
TIMED = frozenset(('run_program', 'run_test', 'project_test'))


def operation_args(name, args):
    """调整等待时长不改变操作身份，不能绕过已核实操作防重或切断复测关联。"""
    if name in TIMED and isinstance(args, dict) and 'timeout' in args:
        return {k: v for k, v in args.items() if k != 'timeout'}
    return args


def is_stat(call):
    return call['tool'] == 'file_manage' and call['args'].get('action') == 'stat'


@lru_cache(maxsize=1)
def definitions():
    from . import source_tools, edit_tools, project_tools, browser_check
    signatures={'read_result':'id,offset?,limit?'}
    labels={'read_result':'按编号读取本节点历史工具输出；id=task 取本节点原始任务书，offset 和 limit 为字符偏移和页长，不会重新执行'}
    for module in (source_tools,edit_tools,project_tools,browser_check):
        signatures.update(module.SIGNATURES)
        labels.update(module.DESCRIPTIONS)
    return signatures,labels


def tools(level):
    if level<1:
        return {}
    allowed=READ.copy()
    if level>=2:allowed.update(EDIT)
    if level>=3:allowed.add('browser_test')
    if level==5:allowed.update(PROGRAM)
    return {k:v for k,v in definitions()[0].items() if k in allowed}


def param(name,key):
    if name not in READ|EDIT|PROGRAM:return None
    from . import source_tools,edit_tools
    if name=='read_result' and key in ('offset','limit'):return dict(type='integer')
    if name=='browser_test':
        from . import browser_check
        return {'files':dict(type='array', minItems=1, maxItems=64, items=dict(type='string', minLength=1, maxLength=512)),
                'steps':dict(type='array', maxItems=24, items=browser_check.spec()),
                'viewport':dict(type='string', enum=['desktop','mobile'])}.get(key)
    if name=='git' and key=='paths':return dict(type='array',items=dict(type='string'))
    return source_tools.PARAM_SPECS.get((name,key)) or edit_tools.PARAM_SPECS.get((name,key))


def label(name,args):
    labels={'search_files':'查找文件','search_code':'搜索代码','edit_file':'局部编辑','apply_patch':'应用补丁',
            'file_diff':'核对差异','file_manage':'管理文件','git':'Git','project_test':'项目检查','browser_test':'网页自检','read_result':'找回记录'}
    return (labels[name]+' · '+str(args.get('action') or args.get('path') or args.get('query') or args.get('id') or ''))[:100]


def focus(tools,message,criterion,attachments):
    """仅收窄明确的纯对话；未命中不猜测。自定义方案不受影响。"""
    import re
    if criterion or attachments or not isinstance(message,str):
        return tools
    if re.fullmatch(r'\s*(你好|早上好|早安|晚上好|谢谢|多谢|好的|收到|晚安)[。！!~ ]*',message):
        return {}
    if re.fullmatch(r'\s*(?:英译中|中译英|翻译为中文|翻译成英文|翻译)[：:][^\n]{1,600}',message):
        return {}
    return tools
