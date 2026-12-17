# -*- coding: utf-8 -*-
"""读取显式 JSON 模板；现有规则计算器共用一份内部表示。"""

import json
import math
import re
from typing import NamedTuple

from .persona_codec import MAX_PERSONA

TEMPLATE_SUFFIX = "_templates.json"
_BLOCK_NAME = re.compile(r"[a-z][a-z0-9_]*(?::[a-z][a-z0-9_]*)*\Z")


def _line(value):
    if not isinstance(value, str) or not value.strip() or "\x00" in value or value.splitlines() != [value]:
        raise ValueError("模板字段必须是非空单行文本")
    return value.strip()


def _lines(value):
    if not isinstance(value, list):
        raise ValueError("模板日程及有序规则必须是数组")
    return [_line(line) for line in value]


def _fields(value):
    if not isinstance(value, dict):
        raise ValueError("模板设置必须是对象")
    lines = []
    for key, field in value.items():
        key = _line(key)
        if any(ch in key for ch in ":：[]"):
            raise ValueError("无效模板字段名")
        if type(field) in (int, float) and (type(field) is int or math.isfinite(field)):
            field = str(field)
        lines.append(f"{key}:{_line(field)}")
    return lines


class CompiledTemplate(NamedTuple):
    schedule: str = ""
    timing: str = ""
    rules: str = ""


def compile_template(data) -> CompiledTemplate:
    """校验模板结构，并返回规则计算器使用的内容。"""
    if not isinstance(data, dict) or data.keys() - {"schedule", "settings", "blocks"}:
        raise ValueError("无效模板对象")
    schedule = _lines(data.get("schedule", []))
    lines = schedule + _fields(data.get("settings", {}))
    timing = "\n".join(lines)
    blocks = data.get("blocks", {})
    if not isinstance(blocks, dict):
        raise ValueError("模板规则区块必须是对象")
    for name, fields in blocks.items():
        if not _BLOCK_NAME.fullmatch(name):
            raise ValueError("无效模板区块名")
        lines.extend((f"[{name}]", *(_lines(fields) if isinstance(fields, list) else _fields(fields)), f"[/{name}]"))
    return CompiledTemplate("\n".join(schedule), timing, "\n".join(lines))


def validate_template(text: str) -> CompiledTemplate:
    if len(text) > MAX_PERSONA:
        raise ValueError("模板内容过长")
    try:
        return compile_template(json.loads(text.removeprefix("\ufeff")))
    except RecursionError as exc:
        raise ValueError("模板嵌套过深") from exc


def parse_template(text: str) -> CompiledTemplate:
    """模板缺失或无效时不启用规则，也不回退识别其它文件。"""
    try:
        return validate_template(text)
    except (ValueError, TypeError):
        return CompiledTemplate()


def template_rules(text: str) -> str:
    return parse_template(text).rules
