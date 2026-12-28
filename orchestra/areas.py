"""画布坐标决定挂载范围。文件授权只由后端从已保存的画布计算。"""
import os
import re
from pathlib import Path

COLORS = ("jade", "blue", "gold", "rose", "violet", "cyan")
FULL_ACCESS = 5


def valid_level(value):
    return type(value) is int and 0 <= value <= FULL_ACCESS


def validate(areas):
    if not isinstance(areas, list) or len(areas)>60:
        raise ValueError("工作区数量超出限制")
    ids = set()
    for a in areas:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", a["id"]) or a["id"] in ids:
            raise ValueError("工作区编号重复或无效")
        ids.add(a["id"])
        if not valid_level(a.get("level", 1)):
            raise ValueError("工作区权限须为 L0 至 L5")
        if not 0<len(a["name"].strip())<=40 or a["color"] not in COLORS:
            raise ValueError("工作区名称或颜色无效")
        if not all(type(a[k]) is int and abs(a[k])<=50000 for k in ("x","y","w","h")) or a["w"]<120 or a["h"]<80:
            raise ValueError("工作区尺寸无效")
        if not isinstance(a["folders"], list) or len(a["folders"])>24:
            raise ValueError("一个工作区最多绑定 24 个目录")
        for raw in a["folders"]:
            if not isinstance(raw,str) or len(raw)>1024 or not Path(raw).is_absolute() or raw.startswith(("\\\\","//")) or "\0" in raw:
                raise ValueError("请使用本机绝对目录路径")


def effective(graph, room):
    """旧员工 level=0 且未禁用即跟随。重叠时取最低级，避免扩大其他区的授权。"""
    denied = dict(room, mounts=[], level=0, agent=False)
    if (room['id'] == 'main' or room.get('portal') or room.get('deny_files')
            or room.get('mode', 'controlled') != 'controlled'):
        return denied
    explicit = room.get('level', 0) or int(bool(room.get('agent')))
    groups = []
    if 'areas' in graph:
        groups = [a for a in graph['areas'] if a['x'] <= room['x'] <= a['x'] + a['w']
                  and a['y'] <= room['y'] <= a['y'] + a['h']]
        levels = [a.get('level', 1) for a in groups]
        if not all(map(valid_level, levels)):
            return denied
        level = explicit or min(levels, default=0)
        paths = (raw for a in groups for raw in a['folders'])
    else:
        level = explicit
        paths = [room['workspace']] if room.get('workspace') and room.get('level', 0) else []
    if not valid_level(level) or not level:
        return denied
    result = {}
    for raw in paths:
        result.setdefault(os.path.normcase(os.path.normpath(raw)), raw)
    # 空工作区也保留成员等级，但仅 L5 可在没有挂载的情况下使用文件工具。
    if not result and not groups and level != FULL_ACCESS:
        return denied
    return dict(room, mounts=[result[k] for k in sorted(result)], level=level, agent=True)


def paths(graph, room):
    return effective(graph, room)['mounts']


def access(graph):
    """以实际挂载和权限级别比对布局，排除 main 和没有文件访问权的房间。"""
    result = {}
    for room in graph["rooms"]:
        scope = effective(graph, room)
        if scope["level"]:
            result[room["id"]] = (scope["level"], tuple(scope["mounts"]))
    return result


def aliases(room):
    return {"D"+str(i):Path(path).name or Path(path).drive for i,path in enumerate(room["mounts"],1)}
