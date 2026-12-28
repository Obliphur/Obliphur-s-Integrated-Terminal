"""画布坐标决定挂载范围。文件授权只由后端从已保存的画布计算。"""
import os
import re
from pathlib import Path

COLORS = ("jade", "blue", "gold", "rose", "violet", "cyan")


def validate(areas):
    if not isinstance(areas, list) or len(areas)>60:
        raise ValueError("工作区数量超出限制")
    ids = set()
    for a in areas:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", a["id"]) or a["id"] in ids:
            raise ValueError("工作区编号重复或无效")
        ids.add(a["id"])
        if not 0<len(a["name"].strip())<=40 or a["color"] not in COLORS:
            raise ValueError("工作区名称或颜色无效")
        if not all(type(a[k]) is int and abs(a[k])<=50000 for k in ("x","y","w","h")) or a["w"]<120 or a["h"]<80:
            raise ValueError("工作区尺寸无效")
        if not isinstance(a["folders"], list) or len(a["folders"])>24:
            raise ValueError("一个工作区最多绑定 24 个目录")
        for raw in a["folders"]:
            if not isinstance(raw,str) or len(raw)>1024 or not Path(raw).is_absolute() or raw.startswith(("\\\\","//")) or "\0" in raw:
                raise ValueError("请使用本机绝对目录路径")


def paths(graph, room):
    if room["id"] == "main" or room.get("deny_files") or room.get('mode','controlled')!='controlled':
        return []
    if "areas" not in graph:
        return [room["workspace"]] if room.get("workspace") and room.get("level",0)>0 else []
    result = {}
    for a in graph["areas"]:
        if a["x"]<=room["x"]<=a["x"]+a["w"] and a["y"]<=room["y"]<=a["y"]+a["h"]:
            for raw in a["folders"]:
                result.setdefault(os.path.normcase(os.path.normpath(raw)),raw)
    return [result[k] for k in sorted(result)]


def effective(graph, room):
    folders = paths(graph,room)
    level = max(1,room.get("level",int(room["agent"]))) if folders else 0
    return dict(room, mounts=folders,level=level,agent=level>0)


def access(graph):
    """以实际挂载和权限级别比对布局，排除 main 和没有文件访问权的房间。"""
    result = {}
    for room in graph["rooms"]:
        scope = effective(graph, room)
        if scope["mounts"]:
            result[room["id"]] = (scope["level"], tuple(scope["mounts"]))
    return result


def aliases(room):
    return {"D"+str(i):Path(path).name or Path(path).drive for i,path in enumerate(room["mounts"],1)}
