# -*- coding: utf-8 -*-
"""发请求: 三种协议的报文 / 重试与错误 / 用量 / 思考 / 图片 / 模型列表. 依赖 ai_common, ai_config, ai_web."""

import base64
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.parse
import urllib.request

import securefile
from ai_assist.ai_common import *
from .ai_common import Rejections
from . import call_trace, request_policy as policy
from ai_assist.ai_config import cache_key, check_profile, family_of, is_deepseek, is_openai_reasoning, think_on_field
from ai_assist.ai_web import web_mode, web_search

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """不跟随重定向: urllib 默认会把 Authorization / x-api-key 一起带到新地址."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code,
                                     "redirect blocked to protect the API key", headers, fp)


class _Fresh:
    """每次请求都新建 opener: build_opener 里的 ProxyHandler 在创建的那一刻读系统代理, 做成模块级常量的话 OIT 启动时是什么代理就一直用什么 ——
    之后系统代理变了 (OIT 的过滤代理换了端口 / 开发版放开限制把系统代理还原 / 换了代理软件) 就一直连旧端口, 报 WinError 10061 (积极拒绝)."""

    def open(self, req, timeout=None):
        return urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)


_OPENER = _Fresh()


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)       # 不走系统代理

_STATE_LOCK = threading.Lock()
STREAM_REJECT = Rejections()          # 能力按配置、协议、模型和策略隔离，过期后再尝试
STREAM_OPTS_REJECT = Rejections()     # 不支持 stream_options.include_usage 时跳过
MAX_TOKENS_REJECT = Rejections()      # 不接受自动提升后的 max_tokens 时退回调用方原值


_GEMINI_MODEL_RE = re.compile(r"(?:^|/)gemini(?:\b|[-_ /])", re.I)


_REASONING_MODEL_RE = re.compile(
    r"(?:^|[-_/.])(?:xhigh|high|thinking|reasoner|r1|o[134]|gpt-[56]|gemini[-_ /]*(?:2\.5|3|4))(?:$|[-_./])",
    re.I,
)


_THINK_TAGS = r"(?:think|thinking|thought)"


_THINK_BLOCK_RE = re.compile(r"<(" + _THINK_TAGS + r")\b[^>]*>.*?</\1\s*>", re.S | re.I)


_THINK_CLOSE_RE = re.compile(r"</" + _THINK_TAGS + r"\s*>", re.I)


_THINK_OPEN_RE = re.compile(r"<" + _THINK_TAGS + r"\b[^>]*>", re.I)


DEFAULT_CONTEXT_WINDOW = 1000000
MODEL_CACHE = {}                # (服务商, Base URL, keyhash) -> 取到过的模型 id 列表 (只在内存里)
MODEL_WINDOW_CACHE = {}         # (服务商, Base URL, keyhash) / (服务商, "cli") -> {模型 id: 上下文窗口 Token}

# 有的 Gemini 中转把无标签的分析混进 text, 用明确边界提取正文, 不猜测语言或段落。
_GEMINI_FINAL_RULE = ("\n输出格式:将本次唯一的正式回复(包括所需控制标记、JSON等)完整放在"
                      "<oit_final>和</oit_final>之间;思考、分析、计划和模拟的后续回复不得放在其中."
                      "OIT会移除这层标签后使用正文;后续API调用由OIT单独发起.")


def redact(text: str, key: str) -> str:
    """把错误信息里出现的 Key 抹掉 (有的服务商会在报错里回显 Key)."""
    key = (key or "").strip()
    if key and len(key) >= 6 and text:
        text = text.replace(key, "***")
    return text


def _is_tls_eof(exc) -> bool:
    """判断是否为代理/上游 TLS 握手或读取时的瞬时 EOF 断连."""
    reason = getattr(exc, "reason", exc)
    text = f"{type(reason).__name__}: {reason}"
    return "UNEXPECTED_EOF_WHILE_READING" in text or "SSLEOFError" in text


def _open_url(req, timeout, opener=None, *, retry_tls=True, on_retry=None):
    """通过当前系统代理发送请求；代理不可用时失败关闭，避免绕过 OIT 过滤规则.

    本地代理（如 127.0.0.1:7897）偶发在 TLS 握手阶段返回 UNEXPECTED_EOF_WHILE_READING，
    静默重试 2 次（短暂退避），避免单次握手抖动直接把请求打成失败.
    """
    call = (lambda: opener(req, timeout=timeout)) if opener is not None else (lambda: _OPENER.open(req, timeout=timeout))
    # 生图 POST 断连时服务端仍可能已经计费，禁止自动重发。
    if not retry_tls:
        return call()
    for attempt in range(3):
        try:
            return call()
        except (urllib.error.URLError, OSError) as e:
            if attempt < 2 and _is_tls_eof(e):
                if on_retry:
                    on_retry()
                time.sleep(0.35 * (attempt + 1))
                continue
            raise


def proxy_hint() -> str:
    """现在请求会用的系统代理 (host:port, 不含账号); 没有 = "direct". 连接失败时记进日志, 方便排查."""
    try:
        from urllib.parse import urlsplit
        proxies = urllib.request.getproxies()
        p = proxies.get("https") or proxies.get("http") or ""
        return urlsplit(p if "//" in p else "//" + p).netloc.rpartition("@")[2] or "direct" if p else "direct"
    except Exception:       # noqa: BLE001
        return "?"


def _openai_root(profile: dict) -> str:
    """OpenAI 兼容接口只填域名时补 /v1; 显式路径与 DeepSeek 官方根地址保持原样."""
    base = profile["base_url"].strip().rstrip("/")
    if not urllib.parse.urlsplit(base).path and not is_deepseek(profile):
        return base + "/v1"
    return base


def endpoint(profile: dict) -> str:
    base = profile["base_url"].strip().rstrip("/")
    if profile.get("protocol") == "anthropic":
        return base + ("/messages" if base.endswith("/v1") else "/v1/messages")
    if profile.get("protocol") == "gemini":                 # 原生 Gemini: /v1beta/models/<model>:generateContent
        root = base if base.endswith(("/v1beta", "/v1")) else base + "/v1beta"
        model = str(profile.get("model") or "").strip()
        if model.startswith("models/"):
            model = model[len("models/"):]
        return f"{root}/models/{urllib.parse.quote(model, safe='')}:generateContent"
    return _openai_root(profile) + "/chat/completions"


def _error_text(body: bytes) -> str:
    try:
        data = json.loads(body.decode("utf-8", "replace"))
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            # 部分兼容端只在结构化字段中返回被拒的参数名。
            if err.get('param') in ('prompt_cache_key', 'cache_control'):
                code = 'unsupported ' if err.get('code') == 'unsupported_parameter' else ''
                return f"{code}{err['param']}: {err.get('message') or ''}"[:300]
            return str(err.get("message") or err)[:300]
        if err:
            return str(err)[:300]
    except ValueError:
        pass
    return body.decode("utf-8", "replace")[:300]


def chat(profile: dict, system: str, user: str, timeout: float = 90.0, opener=None) -> str:
    """向模型发一次请求,返回文本.失败抛 AIError."""
    return chat_messages(profile, system, [{"role": "user", "content": user}],
                         timeout=timeout, opener=opener)


def usage_of(data: dict) -> tuple:
    """与账本使用同一解析器。缓存字段缺失时不能按零命中上报。"""
    from .usage_log import usage_pair
    return usage_pair(data)


def _request(profile, on_usage):
    call = profile.get('_call_trace')
    if call:
        call.request()
    return dict(profile, _on_usage=on_usage)


def _remember_drops(ep, dropped, data):
    if not dropped or data.get('error') or not (data.get('choices') or data.get('content') or data.get('candidates')):
        return
    with _STATE_LOCK:
        for option in dropped:
            {'stream': STREAM_REJECT, 'cache': CACHE_REJECT, 'max_tokens': MAX_TOKENS_REJECT}[option].add(ep)


def _retry_attempt(profile, body, reason):
    call = profile.get('_call_trace')
    if call:
        policy.record(profile, call.sent, *policy.wire(body), policy.image_info(body), reason)
        call.attempt()


def _gemini_parts(content) -> list:
    """一条消息的内容 → Gemini 的 parts. 文字包成 {"text"}; 图片 (OCR) 已经是 parts 形状, 原样带过去."""
    if isinstance(content, list):
        return content
    return [{"text": str(content)}]


def effective_max_tokens(profile: dict, max_tokens: int, think_on: bool = False) -> int:
    """思考与推理模型会把思考 token 计入输出上限，过小会导致频繁触顶截断。"""
    requested = int(max_tokens)
    if profile.get("_task") or profile.get("_course"):
        return max(requested, policy.budget(profile, requested))
    cap = profile.get("max_output_tokens") or profile.get("max_tokens_cap")
    cap_val = int(cap) if isinstance(cap, (int, float)) and not isinstance(cap, bool) and cap > 0 else 0
    model = str(profile.get("model") or "")
    if _REASONING_MODEL_RE.search(model):
        target = 32768 if requested >= 4096 else max(requested * 4, 8192)
        result = max(requested, target)
        return min(result, cap_val) if cap_val else result
    if think_on:
        target = 16384 if requested >= 4096 else max(requested * 4, 8192)
        result = max(requested, target)
        return min(result, cap_val) if cap_val else result
    return requested


def _check_finish_reason(protocol: str, finish: str):
    """统一校验模型结束原因，区分长度截断与内容安全拦截。"""
    reason = str(finish or "").strip()
    if not reason:
        return
    if protocol == "anthropic":
        if reason in ("max_tokens", "model_context_window_exceeded"):
            raise AIError("format", f"模型回复超出长度上限被截断 ({reason})", truncated=True)
        if reason == "refusal":
            raise AIError("format", f"模型回复被内容安全策略拦截 ({reason})")
        return
    if protocol == "gemini":
        if reason in ("STOP", "TOOL_CALLS", "FUNCTION_CALL"):
            return
        if reason == "MAX_TOKENS":
            raise AIError("format", f"模型回复超出长度上限被截断 ({reason})", truncated=True)
        if reason in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY"):
            raise AIError("format", f"模型回复被内容安全策略拦截 ({reason})")
        raise AIError("format", f"模型回复异常结束 ({reason})")
    if reason == "length":
        raise AIError("format", f"模型回复超出长度上限被截断 ({reason})", truncated=True)
    if reason == "content_filter":
        raise AIError("format", f"模型回复被内容安全策略拦截 ({reason})")


def _checked(data, protocol):
    try:
        _check_response_finish(data, protocol)
    except AIError as exc:
        exc.usage = data.get('usage') or data.get('usageMetadata')
        raise
    return data


def _check_response_finish(data: dict, protocol: str):
    """非流式响应若带有结束原因，同样区分长度截断与内容安全拦截。"""
    if not isinstance(data, dict):
        return
    if protocol == "anthropic":
        _check_finish_reason("anthropic", data.get("stop_reason") or "")
        return
    if protocol == "gemini":
        for cand in data.get("candidates") or []:
            if isinstance(cand, dict):
                _check_finish_reason("gemini", cand.get("finishReason") or "")
        return
    choices = data.get("choices") or []
    if choices and isinstance(choices[0], dict):
        _check_finish_reason("openai", choices[0].get("finish_reason") or "")


def _gemini_thinking_level(profile: dict, think_on: bool):
    """Gemini 4 的思考档位沿用沟通模块的旧规则；旧版 Gemini 不发送该字段。"""
    model = str(profile.get("model") or "").lower()
    if not re.search(r"gemini[-_ /]*4(?:\D|$)", model):
        return None
    if not think_on:
        return "low"
    if "carbon" in model:
        return "medium"
    if "neon" in model or "hydrogen" in model:
        return "high"
    return "medium"


def _gemini_body(profile: dict, system: str, messages: list, max_tokens: int, temperature: float,
                 think_on: bool = False) -> dict:
    """原生 Gemini (generateContent). 隐式缓存由 Google 按完全相同的 systemInstruction 建,
    请求里不用标缓存位置; 所以 system 里不能放会变的东西 (动态内容由 comm 贴到最后一条用户消息)."""
    contents = [{"role": "model" if m.get("role") == "assistant" else "user",
                 "parts": _gemini_parts(m.get("content"))} for m in messages]
    generation = {"maxOutputTokens": max_tokens, "temperature": temperature}
    thinking_level = _gemini_thinking_level(profile, think_on)
    if thinking_level:
        generation["thinkingConfig"] = {"thinkingLevel": thinking_level}
    body = {"contents": contents, "generationConfig": generation}
    body["systemInstruction"] = {"parts": [{"text": (system or "") + _GEMINI_FINAL_RULE}]}
    return body


def _build_body(profile, system, messages, max_tokens, temperature, cache, think_off=True, think_on=False):
    from .quality import apply_effort
    return apply_effort(profile, _base_body(profile, system, messages, max_tokens, temperature, cache, think_off, think_on))


def _base_body(profile: dict, system: str, messages: list, max_tokens: int, temperature: float,
                cache: bool, think_off: bool = True, think_on: bool = False) -> dict:
    """请求体 + 这个模型自己的策略. 每家的思考 / 缓存字段都只出现在自己那一支里:
    Anthropic 只认 cache_control 和 thinking; OpenAI 不认 thinking 字段 (带了可能 400), 缓存用 prompt_cache_key;
    Gemini 用原生 generateContent, 隐式缓存不用在请求里标; DeepSeek / 中转才要 thinking 开关."""
    fam = family_of(profile)
    if profile["protocol"] == "gemini":
        return _gemini_body(profile, system, messages, max_tokens, temperature, think_on)
    if profile["protocol"] == "anthropic":
        sys_field, msgs = system, list(messages)
        if cache:
            mark = {"type": "ephemeral"}
            sys_field = [{"type": "text", "text": system, "cache_control": mark}] if system else system
            if len(msgs) >= 2:
                # 多轮对话优先将断点放在倒数第二条（稳定历史结尾），避免动态尾块白付写费且避免多图页码块超 4 断点上限
                idx = -2
            elif msgs:
                idx = -1
            else:
                idx = None
            if idx is not None:
                content = msgs[idx].get("content")
                if isinstance(content, list):
                    copied = [dict(part) if isinstance(part, dict) else part for part in content]
                    if copied and isinstance(copied[-1], dict):
                        last_part = copied[-1]
                        part_type = last_part.get("type")
                        if part_type not in ("thinking", "redacted_thinking") and (part_type != "text" or last_part.get("text")):
                            copied[-1] = dict(last_part, cache_control=mark)
                    content = copied
                else:
                    s_val = str(content)
                    content = [{"type": "text", "text": s_val, "cache_control": mark}] if s_val else content
                msgs[idx] = {"role": msgs[idx]["role"], "content": content}
        body = {"model": profile["model"], "max_tokens": max_tokens, "system": sys_field, "messages": msgs}
        if think_on:                                        # 开思考 (OIT 的规则判断需要时才开, comm.think_reason)
            if is_deepseek(profile):
                body["reasoning"] = {"effort": "medium"}
            else:
                body["thinking"] = think_on_field(profile)   # enabled 要求 max_tokens 大于 budget_tokens; 都不能带 temperature
        elif is_deepseek(profile):
            body["reasoning"] = {"effort": "none"}          # Anthropic 格式: none = 关思考
        # 关思考: 不写 thinking. 新版 Claude 不认 {"type": "disabled"}, 带上会 400 (1.0.427)
        return body
    body = {"model": profile["model"], "max_tokens": max_tokens, "temperature": temperature,
            "messages": [{"role": "system", "content": system}] + list(messages)}
    if cache and profile["protocol"] == "openai" and (profile.get("_orchestra_key") or fam == "chatgpt"):
        body["prompt_cache_key"] = profile.get("_orchestra_key") or cache_key(system, profile.get("model"))
    if fam in ("chatgpt", "gemini"):                        # Gemini 的 OpenAI 中转也不发送其他模型的 thinking 字段
        if fam == "chatgpt":
            if is_openai_reasoning(profile):
                body.pop("max_tokens", None)
                body.pop("temperature", None)
                body["max_completion_tokens"] = max_tokens
        return body
    if fam == "deepseek":                                   # 官方地址: 用自己的思考开关
        if think_on:
            body.pop("temperature", None)                    # 思考模式下 temperature 不起作用
        body["thinking"] = {"type": "enabled"} if think_on else {"type": "disabled"}
        return body
    # other: 中转 / 本地模型: 默认关思考, 不认就 400 后去掉重试 (chat_messages); Gemini 中转不发 Anthropic 的 thinking 字段
    if _GEMINI_MODEL_RE.search(str(profile.get("model") or "")):
        return body
    if think_on:
        body.pop("temperature", None)
        body["thinking"] = think_on_field(profile)
    elif think_off:
        body["thinking"] = {"type": "disabled"}
    return body


@call_trace.traced
def chat_messages(profile: dict, system: str, messages: list, timeout: float = 90.0, opener=None,
                  max_tokens: int = MAX_TOKENS, temperature: float = 0.2, cache: bool = False, on_usage=None,
                  think: bool = False, web: bool = False, tools: bool = False, on_delta=None, room_action: bool = True,
                  reading_tools: bool = True, answer_image: bool = True, tool_allowlist=None) -> str:
    """发送消息。仅在服务商明确拒绝具体参数时兼容重试，工具调用不重放。"""
    cache = policy.cache_enabled(profile, cache)
    if profile.get('_single_generation'):
        # 非关键后台任务只允许一次潜在付费发送，禁用所有隐式续轮。
        tools = web = False
    if policy.effort(profile):
        think = policy.effort(profile) != "default"
    if tools:
        from .ai_tools import tool_chat
        return tool_chat(profile, system, messages, timeout, opener, max_tokens, temperature, cache, on_usage, think, web,
                         on_delta, room_action=room_action, reading_tools=reading_tools,
                         answer_image=answer_image, allowlist=tool_allowlist)
    if web and profile.get("base_url"):
        try:
            return _web_chat(profile, system, messages, timeout, opener, max_tokens, temperature, cache, on_usage)
        except AIError as e:
            if not (e.kind == "http" and e.message.startswith(WEB_UNSUPPORTED)):
                raise
            system = system + WEB_FAIL_NOTE
    enabled = think and effective_max_tokens(profile, max_tokens, think) > THINK_BUDGET
    return _chat_once(profile, system, messages, timeout, opener, max_tokens, temperature, cache, on_usage,
                      not enabled and not policy.effort(profile), enabled, on_delta)


def strip_think(text: str) -> str:
    """去掉混进正文的思考内容: 有的中转 / 本地模型把思考写在正文里 (<think>…</think>), 不能让它出现在聊天 / 记忆卡里.
    成对的整段删掉; 只有结尾标签 (开头标签被服务商吃掉了) 就删掉它和它前面的所有字; 只有开头标签 (思考到一半被截断) 就从它开始全删."""
    if "<" not in text:
        return text
    t = _THINK_BLOCK_RE.sub("", text)
    m = _THINK_CLOSE_RE.search(t)
    if m:
        t = t[m.end():]
    m = _THINK_OPEN_RE.search(t)
    if m:
        t = t[:m.start()]
    return t.strip() if t != text else text


def _gemini_text(data: dict, fallback_plain: bool = False) -> str:
    """跳过 thought 部分, 从剩余 text 中提取最后一个完整的正式回复块."""
    cands = data.get("candidates") if isinstance(data, dict) else None
    if not isinstance(cands, list) or not cands or not isinstance(cands[0], dict):
        fb = data.get("promptFeedback") if isinstance(data, dict) else None
        reason = fb.get("blockReason") if isinstance(fb, dict) else ""
        raise AIError("format", "Gemini 没有返回内容" + (f" (被拦截: {reason})" if reason else ""))
    content = cands[0].get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        return ""
    text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought"))
    # 最后一个完整正文块才是答案; 缺失或截断时拒绝展示, 防止退回未隔离的分析。
    blocks = re.findall(r"<oit_final>(.*?)</oit_final>", text, re.S)
    if not blocks:
        if fallback_plain:
            cleaned = re.sub(r"</?oit_final\s*>", "", strip_think(text), flags=re.I).strip()
            if cleaned:
                return cleaned
        raise AIError("format", "模型没有返回内容")
    return blocks[-1].strip()


def _chat_once(profile: dict, system: str, messages: list, timeout: float, opener, max_tokens: int,
               temperature: float, cache: bool, on_usage, think_off: bool, think_on: bool = False,
               on_delta=None) -> str:
    """带历史的一次请求: messages = [{"role": "user" | "assistant", "content": 文字}], 以 user 开头, 以 user 结尾.
    API 本身没有记忆, 想让模型记得前面说过的话, 就得每次把历史一起发过去 (沟通页, comm.py).
    cache: 提示缓存 (后续对话及工具往返可复用前面的历史). 标缓存位置 / 带缓存键的只有
    Anthropic (cache_control) 和支持 prompt_cache_key 的 OpenAI 兼容接口；Gemini 依赖隐式缓存。
    on_usage(输入 token 数, 命中缓存的 token 数): 响应里有用量时调用."""
    ep = policy.scope(profile, endpoint(profile))
    profile = _request(profile, on_usage)
    with _STATE_LOCK:
        cache_rejected = ep in CACHE_REJECT
        max_tokens_rejected = ep in MAX_TOKENS_REJECT
        stream_rejected = ep in STREAM_REJECT
    if cache and cache_rejected:              # 这个地址以前就不认 cache_control: 这次直接不标
        cache = False
    req_max_tokens = max_tokens if max_tokens_rejected else effective_max_tokens(profile, max_tokens, think_on)
    if think_on and req_max_tokens <= THINK_BUDGET and not adaptive_thinking(profile):
        think_on = False
    body = _build_body(profile, system, messages, req_max_tokens, temperature, cache, think_off, think_on)
    stream = bool(on_delta and not stream_rejected)
    dropped = set()
    upstream_retried = False
    truncation_retries = 0
    # 宿主可提供独立工具声明与解析器，默认对话完全沿用原协议。
    native = profile.get("_native_adapter")
    while True:
        if native:
            body["tools"] = native[0]
        emitted = [False]
        if stream and on_delta:
            def delta_hook(text):
                if text:
                    emitted[0] = True
                on_delta(text)
        else:
            delta_hook = on_delta
        try:
            def send_request(b):
                if profile.get('_orchestra_gate'):
                    profile['_orchestra_gate']()
                trace = profile.get("_orchestra_trace")
                if trace is not None:
                    import hashlib
                    key = b.get("prompt_cache_key")
                    trace["sent"] = "key" if key else ("explicit" if cache and profile["protocol"] == "anthropic" else "none")
                    trace["key_digest"] = hashlib.sha256(key.encode()).hexdigest()[:16] if key else ""
                    trace["fallback"] = trace["strategy"] in ("key", "explicit") and not cache
                    if trace['fallback']:
                        trace['fallback_reason'] = 'remembered' if cache_rejected else 'rejected'
                if stream:
                    return _send_stream(profile, b, timeout, opener, delta_hook)
                return _checked(_send(profile, b, timeout, opener), profile["protocol"])
            data = policy.dispatch(profile, body, send_request)
            _remember_drops(ep, dropped, data)
            break
        except AIError as e:
            if profile.get('_single_generation'):
                raise
            if e.truncated and truncation_retries < 1 and req_max_tokens < 65536 and not emitted[0]:
                truncation_retries += 1
                req_max_tokens = min(65536, max(req_max_tokens * 2, 16384))
                body = _build_body(profile, system, messages, req_max_tokens, temperature, cache, think_off, think_on)
                continue
            if stream and e.kind == "upstream" and not getattr(e, "usage", None) and not emitted[0] and not upstream_retried:
                upstream_retried = True
                stream = False
                time.sleep(min(1.5, max(0.0, float(timeout) / 30.0)))
                continue
            if e.kind != "http" or not e.message.startswith(("服务商返回 400", "服务商返回 422")):
                raise
            if emitted[0] or getattr(e, 'usage', None) or not policy.transport_error(e.message):
                raise
            field = 'cache_control' if profile['protocol'] == 'anthropic' else 'prompt_cache_key'
            if cache and (field == 'cache_control' or field in body) and field in e.message.lower():
                cache = False
                dropped.add("cache")
                body = _build_body(profile, system, messages, req_max_tokens, temperature, False, think_off, think_on)
            elif stream and "stream" in e.message.lower():
                stream = False
                dropped.add("stream")
            elif req_max_tokens > max_tokens and "max" in e.message.lower():
                req_max_tokens = max_tokens
                dropped.add("max_tokens")
                body = _build_body(profile, system, messages, req_max_tokens, temperature, cache, think_off, think_on)
            else:
                raise
    if native:
        call = native[1](data, profile["protocol"])
        if call:
            return json.dumps(call, ensure_ascii=False)
    if profile["protocol"] == "anthropic":
        try:
            text = "".join(b.get("text", "") for b in data.get("content", [])
                           if isinstance(b, dict) and b.get("type") == "text")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise AIError("format", "服务商返回了无法识别的内容")
    elif profile["protocol"] == "gemini":
        text = _gemini_text(data)
    else:
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise AIError("format", "服务商返回了无法识别的内容")
    text = strip_think(text)
    if not text.strip():
        raise AIError("format", "模型没有返回内容")
    return text


def _http_error(e, key: str):
    try:
        payload = e.read(4000) if e.fp is not None else b""
    except Exception:
        payload = b""
    if e.code == 403 and e.headers and e.headers.get("X-OIT-Reason"):
        raise AIError("blocked", "请求被本程序的过滤代理拦截(该服务商的域名不在白名单中)")
    if 300 <= e.code < 400:
        raise AIError("http", f"服务商要求跳转到别的地址({e.code}),为保护 API Key 已拒绝.请检查 Base URL 是否填对.")
    if e.code in (401, 403):
        raise AIError("auth", "API Key 无效或没有权限:" + redact(_error_text(payload), key))
    raise AIError("http", f"服务商返回 {e.code}:" + redact(_error_text(payload), key))


def _send(profile: dict, body: dict, timeout: float, opener, url: str = None, max_bytes: int = 2_000_000,
          *, retry_tls=True) -> dict:
    """把请求体 POST 给服务商 (url 默认是聊天接口), 返回解析好的 JSON. 失败抛 AIError."""
    check_profile(profile)
    key = (profile.get("api_key") or "").strip()
    headers = {"Content-Type": "application/json", "User-Agent": "OIT/1.0"}
    if profile["protocol"] == "anthropic":
        headers["x-api-key"] = key
        headers["anthropic-version"] = ANTHROPIC_VERSION
    elif profile["protocol"] == "gemini":
        headers["x-goog-api-key"] = key                  # 原生 Gemini: Key 走请求头, 不放 URL
    elif key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url or endpoint(profile),
                                 data=json.dumps(body).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with _open_url(req, timeout, opener, retry_tls=retry_tls and not profile.get('_single_generation'),
                       on_retry=lambda: _retry_attempt(profile, body, '连接中断')) as resp:
            raw = resp.read(max_bytes)
            if profile.get('_call_trace'):
                profile['_call_trace'].returned = time.monotonic()
    except urllib.error.HTTPError as e:
        _http_error(e, key)
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise AIError("network", redact(f"连接失败:{getattr(e, 'reason', e)}", key))

    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise AIError("format", "服务商返回了无法识别的内容")
    if not isinstance(data, dict):
        raise AIError("format", "服务商返回了无法识别的内容")
    return data


def _partial_json_text(raw: str, sent: str) -> str:
    """从尚未结束的工具参数 JSON 中安全提取 oit_reply.text 的新增部分."""
    m = re.search(r'"text"\s*:\s*"((?:\\.|[^"\\])*)', raw, re.S)
    if not m:
        return ""
    src, out, i = m.group(1), [], 0
    escapes = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
    while i < len(src):
        ch = src[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= len(src):
            break
        esc = src[i + 1]
        if esc == "u":
            digits = src[i + 2:i + 6]
            if len(digits) != 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", digits):
                break
            out.append(chr(int(digits, 16)))
            i += 6
        elif esc in escapes:
            out.append(escapes[esc])
            i += 2
        else:
            break
    if out and 0xD800 <= ord(out[-1]) <= 0xDBFF:
        out.pop()  # 等待下一片 JSON 的低代理项，避免把半个 emoji 交给界面
    text = "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return text[len(sent):] if text.startswith(sent) else ""


def _stream_error_detail(obj: dict, key: str) -> str:
    """提取流式 SSE error 载荷里的真实错误类型与说明，并抹掉可能回显的 Key。"""
    err = obj.get("error") if isinstance(obj, dict) else None
    detail = ""
    if isinstance(err, dict):
        etype = str(err.get("type") or err.get("code") or "").strip()
        emsg = str(err.get("message") or "").strip()
        if etype and emsg:
            detail = f"{etype}: {emsg}"
        else:
            detail = emsg or etype or str(err)
    elif err:
        detail = str(err).strip()
    elif isinstance(obj, dict) and obj.get("message"):
        detail = str(obj.get("message")).strip()
    detail = redact(detail, key)[:240]
    return "服务商在流式响应中返回错误" + (f": {detail}" if detail else "")


def _send_stream(profile: dict, body: dict, timeout: float, opener, on_delta, url: str = None, *, omit_options=False) -> dict:
    """接收 SSE 并重建为原协议完整响应；只把正式回复正文增量交给预览回调."""
    check_profile(profile)
    protocol = profile["protocol"]
    request_body = dict(body)
    if protocol == "anthropic":
        request_body["stream"] = True
    elif protocol == "gemini":
        request_body.pop("stream", None)
        target = url or endpoint(profile)
        target = target.replace(":generateContent", ":streamGenerateContent")
        url = target + ("&" if "?" in target else "?") + "alt=sse"
    else:
        request_body["stream"] = True
        ep_key = policy.scope(profile, endpoint(profile))
        with _STATE_LOCK:
            use_stream_opts = not omit_options and ep_key not in STREAM_OPTS_REJECT
        if use_stream_opts:
            request_body["stream_options"] = {"include_usage": True}
    key = (profile.get("api_key") or "").strip()
    headers = {"Content-Type": "application/json", "User-Agent": "OIT/1.0", "Accept": "text/event-stream"}
    if protocol == "anthropic":
        headers["x-api-key"] = key
        headers["anthropic-version"] = ANTHROPIC_VERSION
    elif protocol == "gemini":
        headers["x-goog-api-key"] = key
    elif key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url or endpoint(profile), data=json.dumps(request_body).encode("utf-8"),
                                 headers=headers, method="POST")
    def emit(text):
        if text:
            call = profile.get('_call_trace')
            if call and call.first is None:
                call.first = time.monotonic()
            try:
                on_delta(text)
            except Exception:
                pass
    usage = None
    plain_raw, plain_sent = "", ""
    _think_tag_prefixes = ("<think", "</think", "<thought", "</thought")
    def emit_plain(text):
        """普通文本先过滤思考及未收全的标签；Gemini 只预览正式回复块。"""
        nonlocal plain_raw, plain_sent
        plain_raw += text
        visible = plain_raw
        if protocol == "gemini":
            if "<oit_final>" not in visible:
                return
            visible = visible.split("<oit_final>", 1)[1].split("</oit_final>", 1)[0]
        tail = visible.rfind("<")
        if tail >= 0 and ">" not in visible[tail:]:
            pending = visible[tail:].lower()
            if (any(p.startswith(pending) or pending.startswith(p) for p in _think_tag_prefixes)
                    or (protocol == "gemini" and "</oit_final>".startswith(pending))):
                visible = visible[:tail]
        if "<" in visible:
            visible = strip_think(visible)
        if visible.startswith(plain_sent):
            emit(visible[len(plain_sent):])
            plain_sent = visible
    try:
        deadline = time.monotonic() + max(5.0, float(timeout))
        with _open_url(req, timeout, opener, retry_tls=not profile.get('_single_generation'),
                       on_retry=lambda: _retry_attempt(profile, body, '连接中断')) as resp:
            content_type = str(getattr(resp, "headers", {}).get("Content-Type", "")).split(";", 1)[0].strip().lower()
            if content_type == "application/json" or content_type.endswith("+json"):
                try:
                    data = json.loads(resp.read(2_000_000).decode("utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("响应必须是对象")
                except (ValueError, UnicodeDecodeError) as e:
                    raise AIError("format", "服务商返回了无效的 JSON 响应") from e
                _checked(data, protocol)
                if not data.get('error') and (data.get('choices') or data.get('content') or data.get('candidates')):
                    with _STATE_LOCK:
                        STREAM_REJECT.add(policy.scope(profile, endpoint(profile)))
                return data
            if protocol == "openai":
                message = {"role": "assistant", "content": "", "tool_calls": []}
                reasoning_content = ""
                usage, finish = None, None
                complete = False
                tools = {}
                first_tool_index = None
                for line in resp:
                    if time.monotonic() > deadline:
                        raise AIError("network", "流式响应超时，回复尚未完成")
                    line = line.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        complete = True
                        break
                    try:
                        chunk = json.loads(raw)
                    except ValueError:
                        raise AIError("format", "服务商返回了无效的流式数据")
                    if chunk.get("error"):
                        raise AIError("upstream", _stream_error_detail(chunk, key))
                    if isinstance(chunk.get("usage"), dict):
                        usage = chunk["usage"]
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    delta = choice.get("delta") or {}
                    reasoning = delta.get("reasoning_content")
                    if isinstance(reasoning, str):
                        reasoning_content += reasoning
                    content = delta.get("content")
                    if isinstance(content, str):
                        message["content"] += content
                        if not request_body.get("tools"):
                            emit_plain(content)
                    for part in delta.get("tool_calls") or []:
                        i = part.get("index", 0)
                        if first_tool_index is None:
                            first_tool_index = i
                        tool = tools.setdefault(i, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}, "_sent": ""})
                        if part.get("id"):
                            tool["id"] = part["id"]
                        fn = part.get("function") or {}
                        tool["function"]["name"] += fn.get("name") or ""
                        tool["function"]["arguments"] += fn.get("arguments") or ""
                        if i == first_tool_index and tool["function"]["name"] == "oit_reply":
                            piece = _partial_json_text(tool["function"]["arguments"], tool["_sent"])
                            if piece:
                                tool["_sent"] += piece
                                emit(piece)
                    finish = choice.get("finish_reason") or finish
                if not complete and not finish:
                    raise AIError("network", "流式响应中断，回复尚未完成")
                try:
                    _check_finish_reason("openai", finish)
                except AIError as fin_err:
                    if isinstance(usage, dict):
                        fin_err.usage = usage
                    raise
                if reasoning_content:
                    message["reasoning_content"] = reasoning_content
                message["tool_calls"] = [{k: v for k, v in item.items() if not k.startswith("_")} for _, item in sorted(tools.items())]
                if not message["tool_calls"]:
                    message.pop("tool_calls")
                choice = {"message": message, "finish_reason": finish}
                data = {"choices": [choice]}
                if usage is not None:
                    data["usage"] = usage
                return data
            if protocol == "anthropic":
                blocks, usage, stop_reason = {}, {}, None
                complete = False
                first_tool_block = None
                event_name, data_lines = "", []
                def anth_event():
                    nonlocal usage, stop_reason, complete, first_tool_block
                    if not data_lines:
                        return
                    try:
                        obj = json.loads("\n".join(data_lines))
                    except ValueError:
                        raise AIError("format", "服务商返回了无效的流式数据")
                    kind = obj.get("type") or event_name
                    if kind == "error":
                        raise AIError("upstream", _stream_error_detail(obj, key))
                    if kind == "message_stop":
                        complete = True
                    if kind == "message_start":
                        usage = (obj.get("message") or {}).get("usage") or {}
                    elif kind == "content_block_start":
                        i, block = obj.get("index", 0), obj.get("content_block") or {}
                        blocks[i] = dict(block)
                        blocks[i]["_raw"] = ""
                        if block.get("type") == "tool_use" and first_tool_block is None:
                            first_tool_block = i
                        if block.get("type") == "text" and not request_body.get("tools"):
                            emit_plain(block.get("text") or "")
                    elif kind == "content_block_delta":
                        i, delta = obj.get("index", 0), obj.get("delta") or {}
                        block = blocks.setdefault(i, {"type": "text", "text": ""})
                        if delta.get("type") == "text_delta":
                            text = delta.get("text") or ""
                            block["text"] = block.get("text", "") + text
                            if not request_body.get("tools"):
                                emit_plain(text)
                        elif delta.get("type") == "thinking_delta":
                            block["thinking"] = block.get("thinking", "") + (delta.get("thinking") or "")
                        elif delta.get("type") == "signature_delta":
                            block["signature"] = block.get("signature", "") + (delta.get("signature") or "")
                        elif delta.get("type") == "input_json_delta":
                            raw = block.get("_raw", "") + (delta.get("partial_json") or "")
                            block["_raw"] = raw
                            if i == first_tool_block and block.get("name") == "oit_reply":
                                piece = _partial_json_text(raw, block.get("_sent", ""))
                                if piece:
                                    block["_sent"] = block.get("_sent", "") + piece
                                    emit(piece)
                    elif kind == "message_delta":
                        delta = obj.get("delta") or {}
                        stop_reason = delta.get("stop_reason") or stop_reason
                        usage.update(obj.get("usage") or {})
                for line in resp:
                    if time.monotonic() > deadline:
                        raise AIError("network", "流式响应超时，回复尚未完成")
                    line = line.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("event:"):
                        event_name = line[6:].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[5:].lstrip())
                    elif not line:
                        anth_event()
                        event_name, data_lines = "", []
                anth_event()
                if not complete and not stop_reason:
                    raise AIError("network", "流式响应中断，回复尚未完成")
                try:
                    _check_finish_reason("anthropic", stop_reason)
                except AIError as fin_err:
                    if isinstance(usage, dict):
                        fin_err.usage = usage
                    raise
                content = []
                for _, source in sorted(blocks.items()):
                    block = {k: v for k, v in source.items() if k not in ("_raw", "_sent")}
                    if block.get("type") == "tool_use":
                        try:
                            block["input"] = json.loads(source["_raw"]) if source.get("_raw") else block.get("input", {})
                        except ValueError:
                            raise AIError("format", "工具参数格式错误")
                    content.append(block)
                return {"content": content, "usage": usage, "stop_reason": stop_reason}
            candidates, usage = {}, None
            first_function_call_seen = False
            for line in resp:
                if time.monotonic() > deadline:
                    raise AIError("network", "流式响应超时，回复尚未完成")
                line = line.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                if line[5:].strip() == "[DONE]":
                    break
                try:
                    chunk = json.loads(line[5:].strip())
                except ValueError:
                    raise AIError("format", "服务商返回了无效的流式数据")
                if chunk.get("error"):
                    raise AIError("upstream", _stream_error_detail(chunk, key))
                for cand in chunk.get("candidates") or []:
                    index = cand.get("index", 0)
                    saved = candidates.setdefault(index, {"content": {"role": "model", "parts": []}})
                    parts = saved["content"]["parts"]
                    for incoming in (cand.get("content") or {}).get("parts") or []:
                        if "text" in incoming:
                            if (parts and "text" in parts[-1]
                                    and parts[-1].get("thought") == incoming.get("thought")
                                    and not (parts[-1].get("thoughtSignature") and incoming.get("thoughtSignature"))):
                                parts[-1]["text"] += incoming["text"]
                                if incoming.get("thoughtSignature"):
                                    parts[-1]["thoughtSignature"] = incoming["thoughtSignature"]
                            else:
                                parts.append(dict(incoming))
                            if not request_body.get("tools") and not incoming.get("thought"):
                                emit_plain(incoming["text"])
                        elif "functionCall" in incoming:
                            parts.append(dict(incoming))
                            call = incoming["functionCall"]
                            if incoming.get("thought"):
                                continue
                            is_first = not first_function_call_seen
                            first_function_call_seen = True
                            if is_first and call.get("name") == "oit_reply":
                                text = (call.get("args") or {}).get("text")
                                if isinstance(text, str):
                                    prev = saved.get("_sent", "")
                                    if text.startswith(prev):
                                        emit(text[len(prev):])
                                        saved["_sent"] = text
                    if cand.get("finishReason"):
                        saved["finishReason"] = cand["finishReason"]
                if isinstance(chunk.get("usageMetadata"), dict):
                    usage = chunk["usageMetadata"]
            data = {"candidates": [{k: v for k, v in c.items() if k != "_sent"} for _, c in sorted(candidates.items())]}
            if usage is not None:
                data["usageMetadata"] = usage
            if not data["candidates"]:
                raise AIError("format", "服务商没有返回流式内容")
            if any(not c.get("finishReason") for c in data["candidates"]):
                raise AIError("network", "流式响应中断，回复尚未完成")
            for c in data["candidates"]:
                try:
                    _check_finish_reason("gemini", c.get("finishReason"))
                except AIError as fin_err:
                    if isinstance(usage, dict):
                        fin_err.usage = usage
                    raise
            return data
    except urllib.error.HTTPError as e:
        if protocol == "openai" and "stream_options" in request_body and e.code in (400, 422):
            raw_err = b""
            try:
                raw_err = e.read(4000) if getattr(e, "fp", None) is not None else b""
            except Exception:
                pass
            detail = _error_text(raw_err)
            if (not profile.get('_single_generation') and re.search(r"stream_options|include_usage", detail, re.I)
                    and policy.transport_error('stream ' + detail)):
                _retry_attempt(profile, body, '流式计量参数拒绝')
                data = _send_stream(profile, body, timeout, opener, on_delta, url=url, omit_options=True)
                with _STATE_LOCK:
                    STREAM_OPTS_REJECT.add(policy.scope(profile, endpoint(profile)))
                return data
            raise AIError("http", f"服务商返回 {e.code}:{redact(detail, key)}")
        _http_error(e, key)
    except AIError as exc:
        if not getattr(exc, 'usage', None) and isinstance(usage, dict):
            exc.usage = usage
        raise
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        exc = AIError("network", redact(f"连接失败:{getattr(e, 'reason', e)}", key))
        exc.usage = usage
        raise exc from e


def responses_url(profile: dict) -> str:
    return _openai_root(profile) + "/responses"


def _responses_text(data: dict) -> str:
    """Responses API 的回复 → 文字: output 里所有 message 的 output_text 拼起来 (web_search_call 之类的条目跳过)."""
    out = []
    for item in data.get("output") or []:
        if isinstance(item, dict) and item.get("type") == "message":
            for c in item.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "output_text":
                    out.append(str(c.get("text") or ""))
    return "".join(out)


def _anthropic_final_text(content: list) -> str:
    """服务端搜索的回复: 内容里夹着 server_tool_use / web_search_tool_result, 搜索前的"我来查一下"不要, 只取最后一次搜索结果之后的文字."""
    blocks = [b for b in content if isinstance(b, dict)]
    last = max([i for i, b in enumerate(blocks) if b.get("type") == "web_search_tool_result"] + [-1])
    return "".join(str(b.get("text") or "") for b in blocks[last + 1:] if b.get("type") == "text")


@call_trace.traced
def _web_chat(profile: dict, system: str, messages: list, timeout: float, opener, max_tokens: int,
              temperature: float, cache: bool, on_usage, *, source_urls: set[str] | None = None) -> str:
    """开着网络的一次请求 (三种方式见上). 失败抛 AIError."""
    check_profile(profile)
    from .quality import effort, apply_effort
    thinking = effort(profile) not in ("", "default")
    mode = web_mode(profile)

    def send_web(body, url=None):
        request = _request(profile, on_usage)
        ep = policy.scope(profile, url or endpoint(profile))

        def send(data):
            return policy.dispatch(request, data, lambda b: _checked(
                _send(request, b, timeout, opener, url=url), request['protocol']))

        if not cache or ('prompt_cache_key' not in body and profile['protocol'] != 'anthropic'):
            return send(body)
        with _STATE_LOCK:
            rejected = ep in CACHE_REJECT
        if not rejected:
            try:
                return send(body)
            except AIError as exc:
                if (exc.kind != 'http' or not exc.message.startswith(('服务商返回 400', '服务商返回 422'))
                        or 'cache' not in exc.message.lower() or not policy.transport_error(exc.message)):
                    raise
        if 'prompt_cache_key' in body:
            body.pop('prompt_cache_key')
        else:
            body = _build_body(profile, system, msgs, max_tokens, temperature, False, False, thinking)
            body['tools'] = [dict(WEB_TOOL_ANTHROPIC)]
        data = send(body)
        if not rejected:
            with _STATE_LOCK:
                CACHE_REJECT.add(ep)
        return data

    def collect_urls(data):
        if source_urls is None:
            return
        # 只从服务商标记的搜索引用读取 URL，不采纳模型正文自己写的链接。
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            for part in item.get("content") or []:
                if not isinstance(part, dict):
                    continue
                for citation in part.get("annotations") or []:
                    if isinstance(citation, dict) and citation.get("type") == "url_citation":
                        source_urls.add(str(citation.get("url") or ""))
            action = item.get("action") if isinstance(item.get("action"), dict) else {}
            for citation in action.get("sources") or []:
                if isinstance(citation, dict):
                    source_urls.add(str(citation.get("url") or ""))
        for candidate in data.get("candidates") or []:
            meta = candidate.get("groundingMetadata") or {}
            for chunk in meta.get("groundingChunks") or []:
                source_urls.add(str((chunk.get("web") or {}).get("uri") or ""))
        for block in data.get("content") or []:
            if block.get("type") == "web_search_tool_result":
                for result in block.get("content") or []:
                    if isinstance(result, dict):
                        source_urls.add(str(result.get("url") or ""))

    if mode == "responses":
        req_max = effective_max_tokens(profile, max_tokens, thinking)
        body = {"model": profile["model"], "instructions": system, "max_output_tokens": req_max,
                "input": [{"role": m["role"], "content": m["content"]} for m in messages],
                "tools": [{"type": "web_search"}]}
        if thinking and is_openai_reasoning(profile):
            eff = apply_effort(profile, {}).get("reasoning_effort")
            if eff:
                body["reasoning"] = {"effort": eff}
        if cache and family_of(profile) == "chatgpt":
            body["prompt_cache_key"] = cache_key(system, profile.get("model"))
        if source_urls is not None:
            body["include"] = ["web_search_call.action.sources"]
        data = send_web(body, responses_url(profile))
        collect_urls(data)
        text = _responses_text(data)
    elif mode == "gemini":                                # 原生 Gemini: 服务端 google_search 工具
        body = _build_body(profile, system, messages, max_tokens, temperature, cache, False, thinking)
        body["tools"] = [{"google_search": {}}]
        data = send_web(body)
        collect_urls(data)
        text = _gemini_text(data)
    elif mode == "anthropic":
        msgs = list(messages)
        text = ""
        for _ in range(WEB_PAUSE_ROUNDS + 1):
            body = _build_body(profile, system, msgs, max_tokens, temperature, cache, False, thinking)
            body["tools"] = [dict(WEB_TOOL_ANTHROPIC)]
            data = send_web(body)
            content = data.get("content") if isinstance(data.get("content"), list) else []
            collect_urls(data)
            text = _anthropic_final_text(content)
            if data.get("stop_reason") == "pause_turn":       # 服务端搜得太久被暂停: 把到现在为止的内容原样带回去接着跑
                msgs = msgs + [{"role": "assistant", "content": content}]
                continue
            break
    else:
        msgs = list(messages)
        text = ""
        for rnd in range(WEB_ROUNDS + 1):
            body = _build_body(profile, system, msgs, max_tokens, temperature, cache, False, thinking)
            body["tools"] = [WEB_FUNCTION]
            if rnd >= WEB_ROUNDS:
                body["tool_choice"] = "none"                   # 搜够了: 这一次必须直接答
            data = send_web(body)
            try:
                msg = data["choices"][0]["message"]
            except (KeyError, IndexError, TypeError):
                raise AIError("format", "服务商返回了无法识别的内容")
            calls = [c for c in (msg.get("tool_calls") or []) if isinstance(c, dict)] if isinstance(msg, dict) else []
            if not calls or rnd >= WEB_ROUNDS:
                text = (msg.get("content") or "") if isinstance(msg, dict) else ""
                break
            msgs = msgs + [{"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}]
            for c in calls:
                try:
                    args = json.loads((c.get("function") or {}).get("arguments") or "{}")
                    with call_trace.tool_time(profile):
                        result = web_search(str(args.get("query") or ""), opener=opener)
                except AIError as e:
                    result = f"(搜索失败: {e.message})"
                except (ValueError, AttributeError):
                    result = "(搜索失败: 参数不对)"
                msgs.append({"role": "tool", "tool_call_id": str(c.get("id") or ""), "content": result})
    text = strip_think(text)
    if not text.strip():
        raise AIError("format", "模型没有返回内容")
    return text


def image_reference_capable(profile: dict) -> bool:
    """与实际发送分支共用判定，兼容显式配置的图片编辑端点。"""
    proto = str(profile.get("protocol") or "").lower()
    return proto == "gemini" or (proto not in ("cli", "anthropic") and (
        "gpt-image" in str(profile.get("model") or "gpt-image-1").lower()
        or str(profile.get("base_url") or "").rstrip("/").endswith("/images/edits")))


def image_dimensions(profile: dict, aspect_ratio: str, image_size: str) -> tuple[int, int]:
    """返回请求画布宽高；原生比例接口只需返回比例。"""
    if str(profile.get("protocol") or "").lower() == "gemini":
        a, b = aspect_ratio.split(":")
        return int(a), int(b)
    sizes = {"16:9": (1536, 1024), "9:16": (1024, 1536), "3:2": (1536, 1024)}
    if image_reference_capable(profile):
        sizes.update({"4:3": (1536, 1024), "3:4": (1024, 1536)})
        return sizes.get(aspect_ratio, (1024, 1024))
    sizes.update({"4:3": (1344, 1024), "3:4": (1024, 1344)})
    w, h = sizes.get(aspect_ratio, (1024, 1024))
    # 通用接口以长边 2048 为上限，保持原有画幅。
    if image_size.upper() == "2K":
        return {"16:9": (2048, 1152), "9:16": (1152, 2048),
                "4:3": (2048, 1536), "3:4": (1536, 2048)}.get(aspect_ratio, (2048, 2048))
    return w, h


@call_trace.traced
def generate_image(profile: dict, prompt: str, *, reference_images: list[tuple[bytes, str]] = (),
                   aspect_ratio: str = "16:9", image_size: str = "1K",
                   timeout: float = 300.0, opener=None, strict_inline: bool = False) -> tuple[bytes, str]:
    """调用生图模型返回 (image_bytes, mime)。支持原生 Gemini generateContent 与 OpenAI 兼容 /images/generations。"""
    check_profile(profile)
    prompt = str(prompt or "").strip()
    if not prompt:
        raise AIError("format", "生图提示词为空")
    protocol = str(profile.get("protocol") or "").lower()
    if protocol in ("cli", "anthropic"):
        raise AIError("config", "当前「生图模型」未配置为生图模型（当前为 "
                                f"{profile.get('model') or protocol}），请先在「设置 → 模型」或课程「模型配置」中选择 Gemini 图像模型或 gpt-image 模型")
    started = profile['_call_trace'].started
    sent_images = 0
    if strict_inline and reference_images and not image_reference_capable(profile):
        raise AIError("config", "生图配置不支持参考图")

    def _send_image(body, url):
        profile['_call_trace'].attempt()
        return _send(profile, body, timeout, opener, url=url, max_bytes=20_000_000, retry_tls=False)

    def _record_img_usage(model_label: str, proto_label: str, outcome: str, usage=None):
        try:
            from . import usage_log
            usage_log.record_entry(
                task="生图", model=model_label,
                protocol=proto_label, effort="默认", outcome=outcome,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                usage=usage if isinstance(usage, dict) else None,
                images=sent_images, **call_trace.metadata(profile),
                is_course=bool(profile.get("_course")),
            )
        except Exception:
            pass

    if protocol == "gemini":
        gem_model = str(profile.get("model") or "gemini-image")
        url = endpoint(profile)
        parts: list[dict] = []
        for raw, label in (reference_images or ()):
            if not raw:
                continue
            shrunk = shrink_image(raw, max_side=1024)
            mime = image_mime(shrunk)
            if not mime:
                continue
            if label:
                parts.append({"text": f"[Reference Image: {label}]"})
            parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(shrunk).decode("ascii")}})
        sent_images = sum("inlineData" in part for part in parts)
        if strict_inline and sent_images != len(reference_images):
            raise AIError("format", "无法携带全部指定参考图")
        parts.append({"text": prompt})
        img_cfg: dict = {}
        if aspect_ratio:
            img_cfg["aspectRatio"] = str(aspect_ratio)
        if image_size:
            img_cfg["imageSize"] = str(image_size)
        gen_cfg: dict = {"responseModalities": ["IMAGE"]}
        if img_cfg:
            gen_cfg["imageConfig"] = img_cfg
        body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": gen_cfg}
        try:
            data = _send_image(body, url)
        except Exception:
            _record_img_usage(gem_model, "gemini", "失败")
            raise
        for cand in (data.get("candidates") or []):
            content = cand.get("content") or {}
            for part in (content.get("parts") or []):
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict) and inline.get("data"):
                    raw = base64.b64decode(inline["data"])
                    mime = str(inline.get("mimeType") or inline.get("mime_type") or image_mime(raw) or "image/png")
                    _record_img_usage(gem_model, "gemini", "成功", data.get("usageMetadata") if isinstance(data, dict) else None)
                    return raw, mime
        _record_img_usage(gem_model, "gemini", "失败", data.get("usageMetadata") if isinstance(data, dict) else None)
        raise AIError("format", "模型未返回图像数据，请确认所选 Gemini 模型支持生图（如 gemini-2.5-flash-image）")

    # OpenAI 兼容 /v1/images/generations 与 gpt-image /v1/images/edits（支持多参考图）
    base = str(profile.get("base_url") or "").rstrip("/")
    if not base:
        raise AIError("config", "请先配置生图模型的 Base URL")
    model_name = str(profile.get("model") or "gpt-image-1").strip()
    size = "%dx%d" % image_dimensions(profile, aspect_ratio, image_size)
    if image_reference_capable(profile):
        quality = "high" if str(image_size).upper() == "2K" else "medium"
        valid_refs: list[tuple[bytes, str, str]] = []
        ref_notes: list[str] = []
        for idx, (raw, label) in enumerate(reference_images or (), 1):
            if not raw:
                continue
            shrunk = shrink_image(raw, max_side=1024)
            mime = image_mime(shrunk)
            if not mime:
                continue
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}.get(mime, ".png")
            valid_refs.append((shrunk, mime, f"ref_{idx}{ext}"))
            if label:
                ref_notes.append(f"Image {idx}: {label}")

        sent_images = len(valid_refs)
        if strict_inline and sent_images != len(reference_images):
            raise AIError("format", "无法携带全部指定参考图")
        full_prompt = prompt
        if ref_notes:
            full_prompt = "Reference images attached:\n" + "\n".join(ref_notes) + "\n\n" + prompt

        if valid_refs:
            # 带参考图时走 /v1/images/edits (multipart/form-data)
            if base.endswith("/images/edits"):
                url = base
            elif base.endswith("/images/generations"):
                url = base[:-len("/images/generations")] + "/images/edits"
            elif base.endswith("/v1"):
                url = f"{base}/images/edits"
            else:
                url = f"{base}/v1/images/edits"
            boundary = f"----OITFormBoundary{random.randint(100000000, 999999999)}"
            chunks: list[bytes] = []
            for field, val in (("model", model_name), ("prompt", full_prompt), ("size", size),
                               ("quality", quality), ("n", "1")):
                chunks.append(
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"\r\n\r\n{val}\r\n".encode("utf-8")
                )
            for raw, mime, fname in valid_refs:
                chunks.append(
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"image[]\"; filename=\"{fname}\"\r\n"
                    f"Content-Type: {mime}\r\n\r\n".encode("utf-8") + raw + b"\r\n"
                )
            chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
            payload = b"".join(chunks)
            api_key = (profile.get("api_key") or "").strip()
            headers = {
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            }
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            try:
                profile['_call_trace'].attempt()
                with _open_url(req, timeout, opener, retry_tls=False) as resp:
                    raw_resp = resp.read(20_000_000)
                profile['_call_trace'].returned = time.monotonic()
                data = json.loads(raw_resp.decode("utf-8", errors="replace"))
                if not isinstance(data, dict):
                    raise AIError("format", "生图接口返回了无效的数据格式")
            except AIError:
                _record_img_usage(model_name, str(profile.get("protocol") or "openai"), "失败")
                raise
            except urllib.error.HTTPError as e:
                _record_img_usage(model_name, str(profile.get("protocol") or "openai"), "失败")
                raw_err = e.read(4000) if getattr(e, "fp", None) is not None else b""
                detail = _error_text(raw_err)
                raise AIError("http", f"生图请求失败 ({e.code}): {redact(detail, profile.get('api_key', ''))}")
            except Exception as e:
                _record_img_usage(model_name, str(profile.get("protocol") or "openai"), "失败")
                raise AIError("network", f"生图请求失败: {redact(str(e), profile.get('api_key', ''))}")
        else:
            if base.endswith("/images/edits"):
                url = base[:-len("edits")] + "generations"
            elif base.endswith("/images/generations"):
                url = base
            elif base.endswith("/v1"):
                url = f"{base}/images/generations"
            else:
                url = f"{base}/v1/images/generations"
            body = {
                "model": model_name,
                "prompt": full_prompt,
                "size": size,
                "quality": quality,
                "n": 1,
            }
            try:
                data = _send_image(body, url)
            except Exception:
                _record_img_usage(model_name, str(profile.get("protocol") or "openai"), "失败")
                raise
    else:
        if base.endswith("/images/generations"):
            url = base
        elif base.endswith("/v1"):
            url = f"{base}/images/generations"
        else:
            url = f"{base}/v1/images/generations"
        body = {
            "model": model_name,
            "prompt": prompt,
            "size": size,
            "n": 1,
            "response_format": "b64_json",
        }
        try:
            data = _send_image(body, url)
        except Exception:
            _record_img_usage(model_name, str(profile.get("protocol") or "openai"), "失败")
            raise

    items = data.get("data") or []
    usage_obj = data.get("usage") if isinstance(data, dict) else None
    proto_label = str(profile.get("protocol") or "openai")
    if items and isinstance(items[0], dict):
        if items[0].get("b64_json"):
            raw = base64.b64decode(items[0]["b64_json"])
            _record_img_usage(model_name, proto_label, "成功", usage_obj)
            return raw, image_mime(raw) or "image/png"
        if items[0].get("url") and not strict_inline:
            req = urllib.request.Request(items[0]["url"], method="GET")
            try:
                with _open_url(req, timeout, opener) as resp:
                    raw = resp.read(20_000_000)
            except Exception:
                _record_img_usage(model_name, proto_label, "失败", usage_obj)
                raise
            _record_img_usage(model_name, proto_label, "成功", usage_obj)
            return raw, image_mime(raw) or "image/png"
    _record_img_usage(model_name, proto_label, "失败", usage_obj)
    raise AIError("format", "生图接口未返回图像数据")


def image_mime(data: bytes) -> str:
    """图片文件头 → MIME (模型接口只认 PNG / JPEG / WEBP / GIF); 认不出返回 ""."""
    d = bytes(data[:16])
    if d.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if d.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if d[:4] == b"RIFF" and d[8:12] == b"WEBP":
        return "image/webp"
    if d[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return ""


CHAT_IMAGE_MAX_SIDE = 1536
CHAT_IMAGE_SHRINK_MIN_BYTES = 200 * 1024


def shrink_image(data: bytes, max_side: int = CHAT_IMAGE_MAX_SIDE) -> bytes:
    """发送前等比缩放超大图片以节省视觉 token；失败或未变小时原样返回。"""
    if not data or len(data) <= CHAT_IMAGE_SHRINK_MIN_BYTES or sys.platform != "win32":
        return data
    mime = image_mime(data)
    if not mime or mime == "image/gif":
        return data
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
    try:
        import tempfile
        import avatar
        if mime == "image/jpeg":
            try:
                from course import image_pipeline
                out = image_pipeline.encode_jpeg_win32(data, quality=92, max_side=max_side)
                if out and image_mime(out) == "image/jpeg":
                    return out if 0 < len(out) < len(data) else data
            except Exception:
                pass
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "in" + ext)
            dst = os.path.join(td, "out" + (".jpg" if mime == "image/jpeg" else ".png"))
            with open(src, "wb") as f:
                f.write(data)
            avatar.render_full(src, dst, max_side=max_side)
            with open(dst, "rb") as f:
                out = f.read()
        return out if 0 < len(out) < len(data) else data
    except Exception:
        return data


def image_content(profile: dict, data: bytes, mime: str, text: str) -> list:
    """一条带图片的用户消息的 content (各协议的写法不同)."""
    from .quality import quality
    mode = quality(profile)
    force_high = bool(profile.get("_course") or profile.get("_force_high_detail"))
    if force_high and mode == "economy" and not profile.get("_allow_economy_image"):
        mode = "standard"
    before = policy.dimensions(data)
    if mode != "original":
        data = shrink_image(data, {"economy": 1536, "standard": 2560, "high": 4096}.get(mode, 2560))
        mime = image_mime(data) or mime
    b64 = policy.EncodedImage(base64.b64encode(data).decode("ascii"))
    b64.original = before
    protocol = profile.get("protocol")
    if protocol == "anthropic":
        return [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}},
                {"type": "text", "text": text}]
    if protocol == "gemini":
        return [{"inlineData": {"mimeType": mime, "data": b64}}, {"text": text}]
    encoded = policy.EncodedImage(f"data:{mime};base64,{b64}")
    encoded.original = before
    url = {"url": encoded}
    if force_high and protocol == "openai":
        url["detail"] = "low" if mode == "economy" else "high"
    elif family_of(profile) == "chatgpt" or is_openai_reasoning(profile):
        if mode in ("high", "original", "economy"):
            url["detail"] = "low" if mode == "economy" else "high"
    return [{"type": "image_url", "image_url": url},
            {"type": "text", "text": text}]


def ocr_image(profile: dict, data: bytes, timeout: float = 120.0, opener=None, chat=None) -> str:
    """识别字体: 让模型把图片上的文字返回. 图片不会存下来, 也不会发进聊天. 没有文字返回 "". 失败抛 AIError.
    chat: 发请求的函数 (默认 chat_messages; 沟通模块会传自己的, 测试里换成假的)."""
    if len(data) > OCR_MAX_BYTES:
        raise AIError("format", "图片太大了 (最大 4.5 MB)")
    mime = image_mime(data)
    if not mime:
        raise AIError("format", "只支持 PNG / JPG / WEBP / GIF 图片")
    profile = policy.task(profile, "图片识别", "medium")
    msgs = [{"role": "user", "content": image_content(profile, data, mime, OCR_USER)}]
    if chat is None:
        reply = chat_messages(profile, OCR_SYSTEM, msgs, timeout=timeout, opener=opener, max_tokens=OCR_TOKENS, temperature=0.0)
    else:
        reply = chat(profile, OCR_SYSTEM, msgs, max_tokens=OCR_TOKENS, temperature=0.0, timeout=timeout, cache=False)
    t = re.sub(r"```[^\n]*", "", str(reply or "")).replace("```", "").strip()
    return "" if t.lower().replace(" ", "") == "[notext]" else t


def models_url(profile: dict) -> str:
    base = profile["base_url"].strip().rstrip("/")
    if profile.get("protocol") == "anthropic":
        return base + ("/models" if base.endswith("/v1") else "/v1/models")
    if profile.get("protocol") == "gemini":
        return (base if base.endswith(("/v1beta", "/v1")) else base + "/v1beta") + "/models"
    return _openai_root(profile) + "/models"


def _model_cache_key(profile: dict) -> tuple:
    """按 (服务商, Base URL, API Key 摘要) 隔离模型列表缓存，避免同一中转站不同令牌串号。"""
    import hashlib
    prov = profile.get("provider") or ""
    base = (profile.get("base_url") or "").strip().rstrip("/")
    key = (profile.get("api_key") or "").strip()
    kh = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12] if key else ""
    return (prov, base, kh)


_WINDOW_KEYS = (
    "inputTokenLimit",
    "input_token_limit",
    "context_window_tokens",
    "context_window",
    "context_window_size",
    "context_length",
    "max_context_length",
    "max_context_tokens",
    "max_model_len",
    "max_input_tokens",
    "max_prompt_tokens",
    "max_sequence_length",
    "max_seq_len",
    "token_limit",
    "context_tokens",
    "context_size",
    "n_ctx",
)

_WINDOW_NESTED_PATHS = (
    ("runtime", "max_input_tokens"),
    ("runtime", "context_window"),
    ("limits", "context"),
    ("limits", "max_input_tokens"),
    ("top_provider", "context_length"),
    ("architecture", "context_length"),
    ("metadata", "context_length"),
)

_WINDOW_1M_RE = re.compile(
    r"(?:gemini(?![-.]1\.0)(?!.*pro-vision)|helium|neon|carbon|hydrogen|gpt-4\.1|gpt-5\.4|qwen-long|llama-4|"
    r"claude[-_ ]?(?:opus|sonnet|haiku)[-_ ]?(?:4[-_.][6-9]|[5-9])|claude[-_ ]?(?:fable|mythos))"
)
_WINDOW_500K_RE = re.compile(
    r"gpt-6\.[1-9][-.]?(?:sol|terra)"
)
_WINDOW_400K_RE = re.compile(
    r"gpt-5(?:\.[1-3])?(?:$|[-_.](?!.*(?:astra|luna|sol|codex)))"
)
_WINDOW_272K_RE = re.compile(
    r"(?:(?:gpt-6(?:\.\d+)?|gpt-5\.6)[-.]?(?:astra|luna|sol)|gpt-reserve|codex-auto-review)"
)
_WINDOW_262K_RE = re.compile(
    r"(?:kimi[-_.]?k2|qwen[-_.]?3)"
)
_WINDOW_256K_RE = re.compile(
    r"grok[-_.]?4"
)
_WINDOW_200K_RE = re.compile(
    r"(?:claude|sonnet|opus|haiku|(?:^|[-_.])(?:o1|o3|o4)(?:$|[-_.]))"
)
_WINDOW_128K_RE = re.compile(
    r"(?:gpt-4o|gpt-4-turbo|deepseek|qwen|glm-4|moonshot|llama-3\.[123]|mistral|grok)"
)
_WINDOW_GPT4_8K_RE = re.compile(
    r"(?:^|[-_.])gpt-4(?:$|[-_.](?!o|\d|turbo))"
)


def _coerce_window(val, *, clamp_upper: bool = False) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        iv = val
    elif isinstance(val, float):
        if not val.is_integer():
            return None
        iv = int(val)
    elif isinstance(val, str):
        s = val.strip()
        if not s.isdigit():
            return None
        iv = int(s)
    else:
        return None
    if 4000 <= iv <= 2000000:
        return iv
    if clamp_upper and 2000000 < iv <= 16000000:
        return 2000000
    return None


def _extract_context_window(item: dict) -> int | None:
    if not isinstance(item, dict):
        return None
    for key in _WINDOW_KEYS:
        iv = _coerce_window(item.get(key), clamp_upper=True)
        if iv is not None:
            return iv
    for outer_key, inner_key in _WINDOW_NESTED_PATHS:
        sub = item.get(outer_key)
        if isinstance(sub, dict):
            iv = _coerce_window(sub.get(inner_key), clamp_upper=True)
            if iv is not None:
                return iv
    return None


def _is_cli_profile(profile: dict) -> bool:
    return str(profile.get("kind") or "") == "cli" or str(profile.get("protocol") or "") == "cli"


def _window_cache_key(profile: dict):
    if _is_cli_profile(profile):
        return (profile.get("provider") or "", "cli")
    return _model_cache_key(profile)


def _ensure_cli_window_cache(profile: dict):
    if not isinstance(profile, dict) or not _is_cli_profile(profile):
        return
    ck = _window_cache_key(profile)
    with _STATE_LOCK:
        if ck in MODEL_WINDOW_CACHE:
            return
    try:
        from .ai_cli import read_model_windows
        windows = read_model_windows(profile)
    except Exception:
        windows = {}
    if windows:
        with _STATE_LOCK:
            MODEL_WINDOW_CACHE.setdefault(ck, windows)


def cached_model_windows(profile: dict) -> dict[str, int]:
    """返回当前配置在内存缓存中已探测到的 {模型 id: 上下文窗口 Token} 浅拷贝。"""
    if not isinstance(profile, dict):
        return {}
    _ensure_cli_window_cache(profile)
    with _STATE_LOCK:
        windows = MODEL_WINDOW_CACHE.get(_window_cache_key(profile)) or {}
        return dict(windows)


def model_context_window(profile: dict, model: str = "") -> int | None:
    """查询 /models 或 CLI 本地缓存中记录的模型上下文窗口 Token 数；未探测到返回 None。"""
    target = str(model or (profile or {}).get("model") or "").strip()
    if not target or not isinstance(profile, dict):
        return None
    _ensure_cli_window_cache(profile)
    with _STATE_LOCK:
        windows = MODEL_WINDOW_CACHE.get(_window_cache_key(profile)) or {}
        if target in windows:
            return windows[target]
        short = target.rsplit("/", 1)[-1]
        return windows.get(short)


def infer_context_window(model, *, provider="", protocol="") -> int | None:
    """按模型名与家族推断上下文窗口 Token 数；无法识别时返回 None。"""
    raw = str(model or "").strip().lower()
    if not raw:
        return None
    for prefix in ("models/", "openai/", "anthropic/", "google/"):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    if "gpt-3.5" in raw:
        return 16385
    if "gpt-4-32k" in raw or "moonshot-v1-32k" in raw:
        return 32768
    if "moonshot-v1-8k" in raw:
        return 8192
    if _WINDOW_1M_RE.search(raw):
        return 1000000
    if _WINDOW_500K_RE.search(raw):
        return 500000
    if _WINDOW_272K_RE.search(raw):
        return 272000
    if _WINDOW_400K_RE.search(raw):
        return 400000
    if _WINDOW_262K_RE.search(raw):
        return 262144
    if _WINDOW_256K_RE.search(raw):
        return 256000
    if _WINDOW_200K_RE.search(raw):
        return 200000
    if _WINDOW_128K_RE.search(raw):
        return 128000
    if _WINDOW_GPT4_8K_RE.search(raw):
        return 8192
    return None


def describe_context_window(profile: dict, *, fallback: int = DEFAULT_CONTEXT_WINDOW) -> tuple[int, str]:
    """按 手动设置 > 内存探测缓存 > 持久化探测值 > 模型名推断 > 默认 1M 返回 (窗口, 来源)。"""
    if isinstance(profile, dict):
        manual = _coerce_window(profile.get("context_window_tokens"))
        if manual is not None:
            return manual, "manual"
        detected = model_context_window(profile)
        if detected is not None:
            return detected, "api"
        cur_model = str(profile.get("model") or "").strip()
        saved_win = _coerce_window(profile.get("detected_context_window"))
        saved_model = str(profile.get("detected_context_window_model") or "").strip()
        if saved_win is not None and cur_model and saved_model == cur_model:
            return saved_win, "detected"
        inferred = infer_context_window(
            cur_model,
            provider=str(profile.get("preset") or profile.get("provider") or ""),
            protocol=str(profile.get("protocol") or ""),
        )
        if inferred is not None:
            return inferred, "inferred"
    return fallback, "default"


def resolve_context_window(profile: dict, *, fallback: int = DEFAULT_CONTEXT_WINDOW) -> int:
    """按 手动设置 > 内存探测缓存 > 持久化探测值 > 模型名推断 > 默认 1M 解析窗口。"""
    return describe_context_window(profile, fallback=fallback)[0]


def list_models(profile: dict, timeout: float = 20.0, opener=None) -> list:
    """向服务商取可用的模型 id (GET /models, 各协议都有；CLI 走本地 CLI 模型列表). 失败抛 AIError. 取到的记进 MODEL_CACHE."""
    if str(profile.get("kind") or "") == "cli" or str(profile.get("protocol") or "") == "cli":
        from .ai_cli import list_models as cli_list_models, read_model_windows
        ids = cli_list_models(profile, timeout=timeout)
        windows = read_model_windows(profile)
        cache_key = (profile.get("provider") or "", "cli")
        with _STATE_LOCK:
            MODEL_CACHE[cache_key] = ids
            if windows:
                MODEL_WINDOW_CACHE[cache_key] = windows
        return ids
    check_profile(dict(profile, model=profile.get("model") or "-"))
    key = (profile.get("api_key") or "").strip()
    headers = {"User-Agent": "OIT/1.0"}
    if profile["protocol"] == "anthropic":
        headers["x-api-key"] = key
        headers["anthropic-version"] = ANTHROPIC_VERSION
    elif profile["protocol"] == "gemini":
        headers["x-goog-api-key"] = key
    elif key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(models_url(profile), headers=headers, method="GET")
    try:
        with _open_url(req, timeout, opener) as resp:
            raw = resp.read(2_000_000)
    except urllib.error.HTTPError as e:
        try:
            payload = e.read(4000) if e.fp is not None else b""
        except Exception:
            payload = b""
        if e.code == 403 and e.headers and e.headers.get("X-OIT-Reason"):
            raise AIError("blocked", "请求被本程序的过滤代理拦截(该服务商的域名不在白名单中)")
        if e.code in (401, 403):
            raise AIError("auth", "API Key 无效或没有权限:" + redact(_error_text(payload), key))
        raise AIError("http", f"服务商返回 {e.code}:" + redact(_error_text(payload), key))
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise AIError("network", redact(f"连接失败:{getattr(e, 'reason', e)}", key))
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        windows = {}
        if profile["protocol"] == "gemini":                  # 原生 Gemini: {"models":[{"name":"models/...","supportedGenerationMethods":[...]}]}
            ids = []
            for m in data["models"]:
                if (isinstance(m, dict) and m.get("name")
                        and (not m.get("supportedGenerationMethods") or "generateContent" in m["supportedGenerationMethods"])):
                    mid = str(m["name"]).split("/")[-1]
                    ids.append(mid)
                    win = _extract_context_window(m)
                    if win is not None:
                        windows[mid] = win
        else:
            ids = []
            for m in data["data"]:
                if isinstance(m, dict) and m.get("id"):
                    mid = str(m["id"])
                    ids.append(mid)
                    win = _extract_context_window(m)
                    if win is not None:
                        windows[mid] = win
    except (ValueError, KeyError, TypeError):
        raise AIError("format", "服务商返回了无法识别的内容")
    ids = sorted(dict.fromkeys(ids))
    if not ids:
        raise AIError("format", "服务商没有给出模型列表")
    cache_key = _model_cache_key(profile)
    with _STATE_LOCK:
        MODEL_CACHE[cache_key] = ids
        if windows:
            MODEL_WINDOW_CACHE[cache_key] = windows
    return ids


def models_for(profile: dict) -> list:
    """下拉框里的模型: 取到过的 > 预设的; 当前用着的一定在里面."""
    prov = profile.get("provider") or ""
    if str(profile.get("kind") or "") == "cli" or str(profile.get("protocol") or "") == "cli":
        with _STATE_LOCK:
            cached = MODEL_CACHE.get((prov, "cli"))
        if cached:
            ids = list(cached)
        else:
            from .ai_cli import CLI_DEFAULT_MODELS, _label
            ids = list(CLI_DEFAULT_MODELS.get(_label(profile), ["订阅模型"]))
        cur = (profile.get("model") or "").strip()
        if cur and cur not in ids:
            ids.insert(0, cur)
        return ids
    preset = PROVIDERS.get(prov, {}).get("models") or PROVIDERS.get(family_of(profile), {}).get("models") or []
    with _STATE_LOCK:
        cached = MODEL_CACHE.get(_model_cache_key(profile))
    ids = list(cached or preset or [])
    cur = (profile.get("model") or "").strip()
    if cur and cur not in ids:
        ids.insert(0, cur)
    return ids
