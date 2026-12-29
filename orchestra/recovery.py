"""模型故障只按已知信号恢复，不把上游正文、凭据或地址带入事件和监督提示。"""
import json
import re
import subprocess


TRANSIENT = frozenset(('rate_limit', 'timeout', 'server_error', 'network', 'format'))
REBUILD = frozenset(('session', 'context_limit'))


def classify_error(exc, provider):
    kind = getattr(exc, 'kind', '')
    text = str(exc).lower()
    code = getattr(exc, 'code', None) or getattr(exc, 'status_code', None)
    if not code:
        match = re.search(r'(?<![\w.])([45]\d\d)(?![\w.])', text)
        code = match.group(1) if match else ''
    code = str(code)

    def has(*words):
        return any(word in text for word in words)

    if kind == 'blocked' or has('内容安全', '被拦截', 'content_filter', 'safety policy'):
        return 'blocked', '请求被安全策略拦截'
    if provider == 'agy' and has('命令行过长', 'winerror 206'):
        return 'config', 'Antigravity 命令行过长，请缩短任务或附件，或切换 API'
    if kind == 'config' or isinstance(exc, (FileNotFoundError, PermissionError)) or has(
            '未找到客户端', '请使用原生', '命令行过长', '不支持图片', 'unknown option',
            'unexpected argument', 'unknown flag', 'winerror 193'):
        return 'config', '请检查 API 配置' if provider == 'api' else '请检查客户端配置'
    if kind == 'auth' or code in ('401', '403') or has('unauthorized', 'forbidden', 'invalid api key',
            'invalid_api_key', 'authentication', '鉴权', '请检查登录'):
        return 'auth', '鉴权失败（401/403），请检查密钥与权限'
    if kind == 'session' or has('session not found', 'no conversation found', 'no rollout found',
                                'session does not exist', '会话已失效', '会话编号无效'):
        return 'session', '原会话失效'
    if kind == 'context_limit' or has('context length', 'context_length', 'context window', 'token limit',
                                     'maximum context', 'prompt is too long', '上下文'):
        return 'context_limit', '上下文超出模型上限'
    if kind == 'rate_limit' or code == '429' or has('rate limit', 'rate_limit', 'too many requests', 'quota', '限流'):
        return 'rate_limit', '上游限流（429），建议稍后或切换备用'
    if code.startswith('4') and code != '408' or kind == 'bad_request' or has('model not found', 'does not exist'):
        return 'bad_request', '模型或请求参数错误（4xx）'
    if kind == 'timeout' or code == '408' or isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)) or has(
            'timeout', 'timed out', '超时'):
        return 'timeout', '请求超时'
    if kind in ('upstream', 'server_error') or code.startswith('5') or has('overloaded', 'bad gateway', 'service unavailable'):
        return 'server_error', '上游服务异常（5xx）'
    if kind == 'format' or isinstance(exc, json.JSONDecodeError) or has('标准输出为空', '没有收到 codex 回复',
            '没有收到 claude 回复', '客户端返回空结果', '模型返回的通信格式无效'):
        return 'format', '客户端标准输出为空' if '标准输出为空' in text else '模型回复为空或格式异常'
    if kind == 'network' or isinstance(exc, ConnectionError) or has('connection', 'network', 'econnreset',
            '连接中断', '连接失败', '网络', '短暂故障'):
        return 'network', '连接出现短暂故障，请检查网络'
    return 'unknown', '模型调用失败，请检查配置与连接'


def connected():
    """只查询本地网络状态，不向任何站点发探测请求；信号不可用时走原冷却。"""
    import ctypes
    try:
        flags = ctypes.c_ulong()
        return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
    except (AttributeError, OSError):
        return None
