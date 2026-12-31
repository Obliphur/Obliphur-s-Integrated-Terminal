"""请求级预算、兼容重试和仅保存在内存中的诊断记录。"""
import base64
import re
import time
from collections import deque
from threading import Lock

from .ai_common import AIError
from .quality import effort, apply_effort

_records = deque(maxlen=60)
_lock = Lock()
# 只记住同一接口、协议、模型、参数组合已经成功的替代档位，十分钟后重探。
_routes = {}
_fields = re.compile(r"reasoning(?:_effort)?|effort|thinking(?:level|budget|config)?|budget_tokens|output_config", re.I)
_reject = re.compile(r"unsupported|not support|unknown|invalid|unexpected|not (?:allowed|permitted|available)|unrecognized|must be|only supports|extra inputs|不支持|未知|无效|不允许", re.I)
_REJECT_IMAGE_RE = re.compile(
    r"(?:"
    r"image_url|inline_?data|input_image|media_type|base64"
    r"|(?:images?|vision|multimodal|media|pictures?)\b.{0,40}\b(?:not supported|unsupported|not allowed|invalid|disabled|unavailable|does not support)"
    r"|(?:does not support|do not support|not support|cannot process|can't process|no support for)\b.{0,40}\b(?:images?|vision|multimodal|media|pictures?|image_url)"
    r"|unknown variant.*image|expected.*string.*content"
    r"|不支持.{0,12}(?:图片|图像|视觉|多模态)|无法.{0,10}(?:识别|处理|读取).{0,8}(?:图片|图像)|(?:图片|图像|视觉).{0,12}(?:不支持|无效|不允许)"
    r")",
    re.I | re.S,
)


def is_vision_rejected(error_text: str) -> bool:
    """判定错误文本是否明确表明当前模型/代理拒绝图片或不支持视觉输入。"""
    text = str(error_text or "")
    if not text:
        return False
    return bool(_REJECT_IMAGE_RE.search(text))


def task(profile, name, level):
    return dict(profile, _task=name, _task_effort=level)


def budget(profile, requested):
    level = effort(profile)
    if profile.get("_task") == "摘要":
        target = 4096
    elif profile.get("_course"):
        auto = profile.get("_task_effort")
        if auto == "max":
            target = 65536 if profile.get("_proof") else 32768
        else:
            target = 16384 if profile.get("_practice") and auto in ("medium", "high") else 32768
    elif profile.get("_task"):
        target = 4096 if level == "low" else 16384
    else:
        target = requested
    return max(requested, target)


def transport_error(message):
    return bool(re.search("stream|cache|(?:max_tokens|max_completion_tokens|maxOutputTokens|max_output_tokens)", message, re.I)
                and not _fields.search(message))


def scope(profile, url):
    if not effort(profile) and not profile.get("_task"):
        return url
    return (url, profile.get("protocol"), profile.get("model"), effort(profile), profile.get("config_id"))


def recent(clear=False):
    with _lock:
        if clear:
            _records.clear()
            _routes.clear()
        return "\n".join(_records) or "暂无请求"


def record(profile, started, actual, limit, images, outcome, reasoning=None, usage=None, write_log=True):
    name = profile.get("_task") or ("课程" if profile.get("_course") else "模型调用")
    model = str(profile.get("model") or "默认").split("?")[0][:80]
    desired = effort(profile) or "自动"
    elapsed = time.monotonic() - started
    line = (f"{time.strftime('%H:%M:%S')}  {name} · {model} · {profile.get('protocol')}  "
            f"目标 {desired}  发送 {actual}  预算 {limit}  推理用量 {reasoning if isinstance(reasoning, int) else '未知'}  "
            f"{images}  {elapsed:.2f}s  {outcome}")
    with _lock:
        _records.appendleft(line)
    if not write_log:
        return
    try:
        from . import usage_log
        img_cnt = 0
        if isinstance(images, str):
            m = re.match(r"(\d+)\s*图", images.strip())
            if m:
                img_cnt = int(m.group(1))
        usage_log.record_entry(
            task=name,
            model=model,
            protocol=str(profile.get("protocol") or ""),
            effort=str(actual),
            outcome=outcome,
            elapsed_ms=int(elapsed * 1000),
            usage=usage,
            reasoning_tokens=reasoning if isinstance(reasoning, int) else None,
            images=img_cnt,
            is_course=bool(profile.get("_course")),
            context_reason=str(profile.get("_context_reason") or ""),
            is_retry=bool(profile.get("_is_retry") or str(outcome or "").startswith("降级")),
        )
    except Exception:
        pass


def dimensions(raw):
    if raw.startswith(b"\x89PNG") and len(raw) >= 24:
        return f"{int.from_bytes(raw[16:20], 'big')}×{int.from_bytes(raw[20:24], 'big')}"
    if raw.startswith(b"GIF") and len(raw) >= 10:
        return f"{int.from_bytes(raw[6:8], 'little')}×{int.from_bytes(raw[8:10], 'little')}"
    if raw.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 < len(raw) and raw[i] == 255:
            if raw[i+1] in (192, 193, 194, 195):
                return f"{int.from_bytes(raw[i+7:i+9], 'big')}×{int.from_bytes(raw[i+5:i+7], 'big')}"
            i += 2 + int.from_bytes(raw[i+2:i+4], "big")
    return "未知"


class EncodedImage(str):
    """字符串照常序列化，原始尺寸只留在本地。"""


def image_info(body):
    found = []
    for msg in body.get("messages", body.get("contents", [])):
        blocks = msg.get("content", msg.get("parts"))
        if not isinstance(blocks, list):
            continue
        for part in blocks:
            if not isinstance(part, dict):
                continue
            source = part.get("image_url") or part.get("source") or part.get("inlineData") or {}
            if not isinstance(source, dict):
                continue
            url = source.get("url", "")
            value = source.get("data") or (url.partition(",")[2] if url.startswith("data:image/") else "")
            if value:
                try:
                    size = dimensions(base64.b64decode(value[:131072]))
                except (TypeError, ValueError):
                    size = "未知"
                original = getattr(source.get("data") or url, "original", size)
                found.append(f"{original}→{size}/{source.get('detail', '自动')}")
    return f"{len(found)}图 " + " ".join(found[:8])


def wire(body):
    gem = body.get("generationConfig", {})
    cfg = gem.get("thinkingConfig", {})
    thinking = body.get("thinking", {})
    actual = (body.get("reasoning_effort") or body.get("reasoning", {}).get("effort")
              or body.get("output_config", {}).get("effort") or cfg.get("thinkingLevel")
              or cfg.get("thinkingBudget") or thinking.get("budget_tokens") or thinking.get("type") or "默认")
    limit = body.get("max_tokens") or body.get("max_completion_tokens") or body.get("max_output_tokens") or gem.get("maxOutputTokens")
    return actual, limit


def lower(profile, body, level):
    new = dict(body)
    for key in ("generationConfig", "thinking", "output_config"):
        if isinstance(new.get(key), dict):
            new[key] = dict(new[key])
    if "generationConfig" in new and isinstance(new["generationConfig"].get("thinkingConfig"), dict):
        new["generationConfig"]["thinkingConfig"] = dict(new["generationConfig"]["thinkingConfig"])
    if level == "default":
        for key in ("reasoning", "reasoning_effort", "thinking", "output_config"):
            new.pop(key, None)
        new.get("generationConfig", {}).pop("thinkingConfig", None)
    elif "max_output_tokens" in new:
        new["reasoning"] = {"effort": level}
    else:
        prof = dict(profile, effort=level)
        if "protocol" not in prof:
            prof["protocol"] = profile.get("protocol")
        apply_effort(prof, new)
    return new


def measure(profile, usage):
    # 供调用方逐次收集原始用量，不改变既有 on_usage 双参数约定。
    sink = profile.get('_usage_sink')
    if isinstance(sink, list) and isinstance(usage, dict) and usage:
        sink.append(usage)
    metrics = profile.get("_metrics")
    if isinstance(metrics, dict) and isinstance(usage, dict):
        total = usage.get("total_tokens", usage.get("totalTokenCount"))
        if total is None and "input_tokens" in usage and "output_tokens" in usage:
            total = sum(usage.get(k, 0) or 0 for k in ("input_tokens", "output_tokens",
                                                        "cache_read_input_tokens", "cache_creation_input_tokens"))
        if isinstance(total, int):
            metrics["tokens"] = metrics.get("tokens", 0) + total


def dispatch(profile, body, send):
    """重试范围仅限当前 HTTP 请求，避免重放已经完成的工具调用。"""
    started = time.monotonic()
    level = effort(profile)
    strict_vision = bool(profile.get("_strict_vision"))
    strict = bool((profile.get("_course") and profile.get("strict_course") == "on") or strict_vision)
    images = image_info(body)
    route = []
    key = (profile.get("base_url"), profile.get("config_id"), profile.get("protocol"), profile.get("model"),
           level, wire(body)[0], tuple(k for k in ("reasoning", "reasoning_effort", "thinking", "output_config",
                                                  "generationConfig", "max_output_tokens") if k in body))
    with _lock:
        expired = [k for k, (exp, _) in _routes.items() if exp <= started]
        for k in expired:
            _routes.pop(k, None)
        expires, cached = _routes.get(key, (0, None))
    if not strict and expires > started:
        route.append(str(wire(body)[0]))
        level = cached
        body = lower(profile, body, level)
    changed = False
    while True:
        actual, limit = wire(body)
        route.append(str(actual))
        # 仅让启用预算的宿主在每次真实发送（含协议回退、截断重试）前核对最终输出额度。
        reserve = profile.get('_reserve_output')
        if callable(reserve):
            reserve(limit)
        try:
            result = send(body)
        except AIError as exc:
            msg = exc.message
            compatible = (exc.kind == "http" and msg.startswith(("服务商返回 400", "服务商返回 422"))
                          and _fields.search(msg) and _reject.search(msg)
                          and not re.search("quota|balance|billing|credit|rate limit|余额|额度|context length", msg, re.I))
            if not compatible or level == "default" or strict or actual == "默认":
                err_usage = getattr(exc, "usage", None)
                if isinstance(profile.get('_usage_sink'), list):
                    measure(profile, err_usage)
                record(profile, started, actual, limit, images,
                       "严格视觉模式拒绝降级" if strict_vision and compatible else ("严格模式拒绝降级" if strict and compatible else "失败"),
                       usage=err_usage if isinstance(err_usage, dict) else None)
                raise
            level = "high" if level in ("max", "xhigh") else "default"
            candidate = lower(profile, body, level)
            if wire(candidate) == wire(body):
                level = "default"
                candidate = lower(profile, body, level)
            body = candidate
            changed = True
            continue
        if changed and not result.get("error"):
            with _lock:
                expired = [k for k, (exp, _) in _routes.items() if exp <= started]
                for k in expired:
                    _routes.pop(k, None)
                if len(_routes) >= 128:
                    _routes.pop(next(iter(_routes)))
                _routes[key] = (started + 600, level)
        usage = result.get("usage") or result.get("usageMetadata") or {}
        measure(profile, usage)
        details = usage.get("completion_tokens_details") or usage.get("output_tokens_details") or {}
        tokens = details.get("reasoning_tokens", usage.get("thoughtsTokenCount"))
        record(profile, started, actual, limit, images, "成功" if len(route) == 1 else "降级 " + "→".join(route), tokens, usage=usage)
        return result
