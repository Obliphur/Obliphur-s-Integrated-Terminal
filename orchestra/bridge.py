"""只读的 OIT 课程工具，供本地演示与 MCP 标准输入输出共用。"""
import json
import sys
from pathlib import Path

TOOLS = {"courses": "列出 OIT 注册课程及简介", "progress": "读取 OIT 长期课程阶段和练习次数"}


def query(name):
    import config
    from .profiles import ensure_secure
    ensure_secure(Path(config.app_data_dir()))
    from course import get_course_registry
    from course.storage import _load_one_json

    courses = get_course_registry().list_dicts()
    if name == "courses":
        return "\n".join(f"{c['name']} · {c['description']}" for c in courses)
    if name != "progress":
        raise ValueError("未知工具")
    state, corrupt = _load_one_json(str(Path(config.app_data_dir()) / "course" / "course_state.json"))
    if corrupt:
        raise ValueError('课程数据格式异常，未做修改。')
    saved = (state or {}).get("courses") or {}
    lines = []
    for c in courses:
        if c["id"] in saved:
            data = saved[c["id"]]
            lines.append(f"{c['name']} · 阶段 {data.get('stage', '—')} · 已记录 {len(data.get('sessions') or [])} 次练习")
    return "\n".join(lines) or "没有可读取的长期课程进度。"


def handle(method, params, channel=None):
    if method == "initialize":
        versions = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
        version = params.get("protocolVersion")
        return {"protocolVersion": version if version in versions else versions[-1],
                "serverInfo": {"name": "oit", "version": "1.0"}, "capabilities": {"tools": {}}}
    if method == "ping":
        return {}
    if channel and method in ("tools/list", "tools/call"):
        from .native import schemas
        context = json.loads((channel/"context.json").read_text("utf8"))
        if method == "tools/list":
            return {"tools":list(schemas(context["tools"]))}
        name = params["name"]
        if name not in context["tools"]:
            raise ValueError("工具未授权")
        if name=="list_connections":
            output=json.dumps(context["info"]["connections"],ensure_ascii=False)
        elif name in TOOLS:
            output=query(name)
        else:
            with (channel/"action.json").open("x",encoding="utf8") as f:
                json.dump(dict(tool=name,args=params.get("arguments") or {}),f)
            output="操作已排队，请结束本轮并返回静默对象，等待宿主处理。"
        return {"content":[{"type":"text","text":output}]}
    if method == "tools/list":
        return {"tools": [{"name": k, "description": v, "inputSchema": {
            "type": "object", "properties": {}, "additionalProperties": False}} for k, v in TOOLS.items()]}
    if method == "tools/call" and params.get("name") in TOOLS and not params.get("arguments"):
        return {"content": [{"type": "text", "text": query(params["name"])}]}
    raise ValueError("不支持的请求")


if __name__ == "__main__":
    channel = Path(sys.argv[1]) if len(sys.argv)>1 else None
    if channel and not channel.name.startswith("orchestra-mcp-"):
        raise ValueError("无效的请求目录")
    for line in sys.stdin.buffer:
        response = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if "id" not in request:
                continue
            response["id"] = request["id"]
            response["result"] = handle(request["method"], request.get("params") or {}, channel)
        except Exception as exc:
            response["error"] = {"code": -32602, "message": str(exc)}
        print(json.dumps(response), flush=True)
