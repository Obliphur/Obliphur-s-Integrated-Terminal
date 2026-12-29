"""同一份工具定义转换为各 API 与 MCP 的调用格式。"""
from . import devkit
import copy
import json

DESCRIPTIONS = {
    "update_plan":"多阶段工作时保存完整阶段清单，重要进展或调整后更新。计划不替代验收或授权",
    "follow_up":"向直属下属追加纠偏，不替换运行中的任务", "report_progress":"向直属上级报告阶段进度并继续工作",
    "broadcast_down":"向有委派权限的直属下属广播统一规范或背景",
    "ask_user":"请示缺失信息，由主管先行答复，必要时转交用户", "notify_user":"不等待答复，直接通知主管",
    "escalate":"沿监督链上报阻塞与解决建议", "submit_final_result":"向主管交付最终成果，可选附带 artifact_id",
    "request_review":"委托具有审核关系的员工独立检查成果，可选附带 artifact_id",
    "create_artifact":"创建独立版本化成果对象，返回编号和版本号",
    "list_artifacts":"列出当前任务下的全部成果元数据",
    "read_artifact":"按编号读取当前任务的完整成果内容",
    "review_artifact":"对指定成果提交 approve 或 reject 审核结论（仅审查节点可用）",
    "dispatch_parallel":"一次并行派发 2 至 6 个相互独立的子任务并在全部完成后自动汇总，items 为 JSON 数组",
    "dispatch_plan":"按依赖编排多个串行/并行子任务（DAG），支持 depends_on 指定前置步骤 id",
    "create_room":"申请在画布上创建新员工并设置合理配置（零文件提权，需用户审批后生效）",
    "write_whiteboard":"记录本任务跨员工共享的阶段结论或约束变化", "read_whiteboard":"查询本任务共享白板",
    "list_connections":"查询允许通信的员工", "get_task_status":"查询任务进展事件流",
    "inspect_subtasks":"主动检查下属与子任务的最新状态、耗时、工具操作与交付预览",
    "send_message":"向已连接员工发送单向消息或指示；对方回复会返回给你继续决策（不会直接结束整个任务）",
    "request_task":"向已连接的员工正式委托子任务并取得成果返回给你",
    "handoff_file":"向允许普通通信的员工交接工作区文件只读快照",
    "read_handoff":"读取本任务发给该员工的只读交接包",
    "share_artifact":"携带 artifact_id 交接该员工成果，否则仅发送通知", "request_approval":"提交业务方案，优先由直属主管审议",
    "submit_result":"静默提交工作成果", "remember":"申请记录长期记忆（scope 可选 work 工作记忆 或 persona 个性记忆，默认 work）",
    "list_files":"列出目录", "read_file":"读取授权范围内的文本", "write_file":"写入授权范围内的文本",
    "run_program":"L5：直接运行本机程序，arguments 为独立字符串参数数组，cwd 为工作目录，不解析 shell 语法",
    "run_test":"运行指定自检", "request_access":"申请更多权限",
    "courses":"查询 OIT 课程", "progress":"查询学习进度",
    "schedule_task":"按用户明确要求创建单次或周期定时任务，需批准；后台无文件、委托、MCP 权限",
    "list_schedules":"查看当前员工的后台定时任务",
    "cancel_schedule":"取消当前员工的后台定时任务，需要用户批准",
}

_PARAM_SPECS = {
    ("read_file", "start_line"): dict(type="integer", minimum=1, description="起始行，从 1 开始"),
    ("read_file", "end_line"): dict(type="integer", minimum=1, description="结束行，含本行"),
    ("update_plan", "stages"): dict(type="array", minItems=1, maxItems=24, items=dict(
        type="object", required=["title", "status"], properties=dict(
            title=dict(type="string"), status=dict(type="string", enum=["待办","进行中","已完成","受阻"]),
            note=dict(type="string", description="结果或恢复条件")))),
    ("update_plan", "reason"): dict(type="string", description="调整或合并阶段的理由"),
    ("run_program", "arguments"): dict(type="array", items=dict(type="string"), description="每个参数单独一项"),
    ("review_artifact", "verdict"): dict(type="string", enum=["approve", "reject"], description="审核结论"),
    ("remember", "scope"): dict(type="string", enum=["work", "persona"], description="记忆类型"),
    ("schedule_task", "minutes"): dict(type="integer", minimum=1, maximum=525600, description="延时分钟数，周期任务至少 5 分钟"),
    ("schedule_task", "once"): dict(type="boolean", description="仅执行一次为 true，默认循环"),
    ("schedule_task", "target"): dict(type="string", description="目标员工名称，可省略为当前员工"),
    ("schedule_task", "message"): dict(type="string", description="每次执行时发送给员工的任务"),
    ("list_schedules", "target"): dict(type="string", description="目标员工名称，可省略为当前员工"),
    ("cancel_schedule", "id"): dict(type="string", description="定时任务编号"),
    ("cancel_schedule", "target"): dict(type="string", description="目标员工名称，可省略为当前员工"),
    ("create_artifact", "kind"): dict(type="string", enum=["text", "code", "design", "report", "file_manifest", "other"], description="成果类型"),
    ("inspect_subtasks", "target"): dict(type="string", description="可选，按员工名称或编号过滤"),
    ("inspect_subtasks", "include_steps"): dict(type="boolean", description="是否附带下属近期工具足迹"),
    ("dispatch_parallel", "items"): dict(
        type="array", minItems=2, maxItems=6,
        description="2 至 6 个独立子任务；示例：[{\"target\":\"员工名\",\"message\":\"完整指令\"}]",
        items=dict(
            type="object", required=["target", "message"],
            properties=dict(
                target=dict(type="string", description="已连接的员工名称"),
                message=dict(type="string", description="交给该员工的指令"),
                action=dict(type="string", enum=["send", "delegate", "notice", "review"], description="连线动作"),
            ),
        ),
    ),
    ("dispatch_plan", "steps"): dict(
        type="array", minItems=1, maxItems=8,
        description="支持串行、并行与汇聚依赖的步骤列表；前置步骤完成后会自动把输出注入后续步骤",
        items=dict(
            type="object", required=["id", "target", "message"],
            properties=dict(
                id=dict(type="string", description="步骤短代号，如 s1、dev、review"),
                target=dict(type="string", description="已连接的员工名称"),
                message=dict(type="string", description="交给该员工的任务指令"),
                action=dict(type="string", enum=["send", "delegate", "notice", "review"], description="可选，默认按连接授权推断"),
                depends_on=dict(type="array", items=dict(type="string"), description="可选，须等待的前置步骤 id 列表"),
            ),
        ),
    ),
}


def schemas(tools):
    for name, fields in tools.items():
        tokens = [k.strip() for k in fields.split(":")[0].split(",") if k.strip()]
        props, req = {}, []
        for tok in tokens:
            optional = tok.endswith("?")
            key = tok[:-1] if optional else tok
            spec=devkit.param(name,key)
            if spec:
                props[key]=copy.deepcopy(spec)
            elif (name, key) in _PARAM_SPECS:
                props[key] = copy.deepcopy(_PARAM_SPECS[(name, key)])
            else:
                props[key] = dict(type="string")
            if not optional:
                req.append(key)
        yield dict(name=name, description=devkit.definitions()[1].get(name,DESCRIPTIONS.get(name,"外部 MCP 工具，arguments 为 JSON 对象字符串")) + "，参数：" + fields,
                   inputSchema=dict(type="object", properties=props,
                                    required=req, additionalProperties=False))


def declarations(tools, protocol):
    result = []
    for item in schemas(tools):
        schema = item.pop("inputSchema")
        if protocol=="anthropic":
            result.append(dict(item,input_schema=schema))
        elif protocol=="gemini":
            schema.pop("additionalProperties")
            result.append(dict(item,parameters=schema))
        else:
            result.append(dict(type="function",function=dict(item,parameters=schema)))
    return [{"functionDeclarations":result}] if protocol=="gemini" else result


def native_call(data, protocol):
    calls = []
    if protocol=="anthropic":
        for b in data.get("content",[]):
            if b.get("type")=="tool_use":
                calls.append(dict(tool=b["name"],args=b["input"]))
    elif protocol=="gemini":
        for p in data.get("candidates",[{}])[0].get("content",{}).get("parts",[]):
            if "functionCall" in p and not p.get("thought"):
                f=p["functionCall"]
                calls.append(dict(tool=f["name"],args=f.get("args",{})))
    else:
        raw_calls=data.get("choices",[{}])[0].get("message",{}).get("tool_calls",[])
        for c in raw_calls:
            f=c["function"]
            calls.append(dict(tool=f["name"],args=json.loads(f["arguments"] or "{}")))
    if not calls:
        return None
    if len(calls)==1:
        return calls[0]
    return dict(tools=calls)
