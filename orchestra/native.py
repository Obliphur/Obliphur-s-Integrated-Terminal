"""同一份工具定义转换为各 API 与 MCP 的调用格式。"""
import json

DESCRIPTIONS = {
    "ask_user":"直接提问主房间并挂起任务", "notify_user":"不等待答复，直接通知主房间",
    "escalate":"直接向主房间报告阻塞并等待处理", "submit_final_result":"向主房间交付最终成果，可选附带 artifact_id",
    "request_review":"委托具有审核关系的房间独立检查成果，可选附带 artifact_id",
    "create_artifact":"创建独立版本化成果对象，返回编号和版本号",
    "list_artifacts":"列出当前任务下的全部成果元数据",
    "read_artifact":"按编号读取当前任务的完整成果内容",
    "review_artifact":"对指定成果提交 approve 或 reject 审核结论（仅审查节点可用）",
    "dispatch_parallel":"一次并行派发 2 至 6 个子任务并在全部完成后自动汇总，items 为 JSON 数组",
    "create_room":"申请在画布上创建新房间并设置合理配置（零文件提权，需用户审批后生效）",
    "list_connections":"查询允许通信的房间", "get_task_status":"查询任务进展",
    "send_message":"向已连接的房间发送消息", "request_task":"向已连接的房间委托任务并取得成果",
    "share_artifact":"发送资料，不唤醒对方", "request_approval":"请用户作出决定",
    "submit_result":"静默提交工作成果", "remember":"申请记录长期记忆（scope 可选 work 工作记忆 或 persona 个性记忆，默认 work）",
    "list_files":"列出工作目录", "read_file":"读取工作区内的文本", "write_file":"申请写入文本",
    "run_test":"申请运行指定自检", "request_access":"申请更多权限",
    "courses":"查询 OIT 课程", "progress":"查询学习进度",
}


def schemas(tools):
    for name, fields in tools.items():
        tokens = [k.strip() for k in fields.split(":")[0].split(",") if k.strip()]
        props, req = {}, []
        for tok in tokens:
            optional = tok.endswith("?")
            key = tok[:-1] if optional else tok
            if name == "dispatch_parallel" and key == "items":
                props[key] = dict(type="array", minItems=2, maxItems=6, items=dict(
                    type="object", required=["target", "message"],
                    properties=dict(target=dict(type="string", description="已连接的房间名称"),
                                    message=dict(type="string", description="交给该房间的指令"),
                                    action=dict(type="string", enum=["send", "delegate", "notice", "review"]))))
            else:
                props[key] = dict(type="string")
            if not optional:
                req.append(key)
        yield dict(name=name, description=DESCRIPTIONS[name] + "，参数：" + fields,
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
