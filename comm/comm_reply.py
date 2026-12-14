# -*- coding: utf-8 -*-
"""回复解析: 对方回复里的 [cut off] / [apply for network] / [waiting for reply] 等标记的清理与分钟数 (从 comm.py 拆出; 纯函数)."""

import re
from ai_assist.ai_tools import args_of, unpack, text_of


CUT_DEFAULT_MIN = 10                  # [cut off] 后面没写分钟数时切断多久

CUT_MAX_MIN = 24 * 60                 # 一次最多切断多久

NET_DEFAULT_MIN = 5                   # [apply for network] 后面没写分钟数时开通多久

NET_MAX_MIN = 30                      # 一次最多开通多久

_WAIT_RE = re.compile(r"\[\s*waiting\s+for\s+reply\s*\](?:\s*(?:[:：]\s*)?\[\s*(\d+(?:\.\d+)?)\s*\]|\s*[:：]\s*\[?\s*(\d+(?:\.\d+)?)\s*\]?|\s*[:：])?"
                      r"(?:[ \t]*(?:minutes?|mins?|分钟))?", re.I)

_BRACKET_RE = re.compile(r"[\[［][^\[\]［］\n]*[\]］](?:[ \t]*[:：][ \t]*\d+(?:\.\d+)?)?")       # 空的 [] 也算; 紧跟的 ":1" 这样的数字一起去掉

WAIT_MAX_MIN = 1440

# 去掉 [] 之后留下的空壳: 对方常把标记写在行内代码 / 引号 / 括号里 (`[waiting for reply]:[1]`), 剩下 `` “” 「」 () 之类的就不显示了
_EMPTY_WRAP_RE = re.compile(r"`[ \t]*`|“[ \t]*”|「[ \t]*」|『[ \t]*』|\([ \t]*\)|（[ \t]*）|\"[ \t]*\"|'[ \t]*'")

_CUT_RE = re.compile(r"[\[［]\s*cut\s*off\s*[\]］]", re.I)

_CUT_N_RE = re.compile(r"\s*(?:[:：]\s*)?[\[［]?\s*(\d+(?:\.\d+)?)")

_IRONY_PREFIX_RE = re.compile(r"(?i)^irony(?=\s|$)")
_IRONY_SUFFIX_RE = re.compile(r"(?i)(?<=\s)irony$")


def strip_irony(text: str) -> tuple[str, bool]:
    """移除聊天消息首尾的 irony 标记, 返回 (显示正文, 是否命中)."""
    value = str(text or "").strip()
    marked = False
    if _IRONY_PREFIX_RE.search(value):
        value = value[5:].lstrip()
        marked = True
    if _IRONY_SUFFIX_RE.search(value):
        value = value[:-5].rstrip()
        marked = True
    return value, marked

def cut_minutes(reply: str):
    """对方回复里的 [cut off][N] → 切断多少分钟 (没写 N = CUT_DEFAULT_MIN, 最多 CUT_MAX_MIN, 最少 1); 没有 [cut off] = None."""
    if unpack(reply) is not None:
        return args_of(reply).get("cut_minutes")
    s = str(reply or "")
    m = _CUT_RE.search(s)
    if not m:
        return None
    n = _CUT_N_RE.match(s, m.end())
    try:
        minutes = float(n.group(1)) if n else float(CUT_DEFAULT_MIN)
    except ValueError:
        minutes = float(CUT_DEFAULT_MIN)
    return min(float(CUT_MAX_MIN), max(1.0, minutes))

_NET_RE = re.compile(r"[\[［]\s*apply\s+for\s+network\s*[\]］]", re.I)

def net_minutes(reply: str):
    """对方回复里的 [apply for network][N] → 申请开通多少分钟 (没写 N = NET_DEFAULT_MIN, 最少 1, 最多 NET_MAX_MIN); 没有这个标记 = None."""
    if unpack(reply) is not None:
        return args_of(reply).get("network_minutes")
    s = str(reply or "")
    m = _NET_RE.search(s)
    if not m:
        return None
    n = _CUT_N_RE.match(s, m.end())
    try:
        minutes = float(n.group(1)) if n else float(NET_DEFAULT_MIN)
    except ValueError:
        minutes = float(NET_DEFAULT_MIN)
    return min(float(NET_MAX_MIN), max(1.0, minutes))

_VISUAL = re.compile(r"^```oit[ \t]*\r?\n.*?^```[ \t]*\r?$", re.M | re.S)


def _outside_visuals(text, transform):
    """保留图表 JSON 的数组、引号和标点。"""
    out, start = [], 0
    for block in _VISUAL.finditer(text):
        out.extend((transform(text[start:block.start()]), block.group()))
        start = block.end()
    return "".join(out) + transform(text[start:])


def clean_reply(reply: str) -> tuple:
    """对方的回复 → (聊天里显示的文字, 等用户回复的分钟数 or None). 去掉 [waiting for reply]:[N] 和所有别的 [...]; N 不是 0 < N <= 1440 就当没写."""
    if unpack(reply) is not None:
        text, _ = strip_irony(text_of(reply))
        return text, args_of(reply).get("wait_minutes")
    reply = str(reply or "")
    m = _WAIT_RE.search(_VISUAL.sub("", reply))
    minutes = None
    if m and (m.group(1) or m.group(2)):
        n = float(m.group(1) or m.group(2))
        minutes = n if 0 < n <= WAIT_MAX_MIN else None
    return strip_irony(_outside_visuals(reply, _clean_plain).strip())[0], minutes


def _clean_plain(text):
    text = _BRACKET_RE.sub("", _WAIT_RE.sub("", text))
    prev = None
    while prev != text:                                   # 一层一层剥 (括号里的空代码 ...)
        prev, text = text, _EMPTY_WRAP_RE.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text

# ---- 全角符号 → 半角符号 (1.0.408): 名字是 Claudia 的人设, 显示给用户前自动转 ----
HALFWIDTH_SYMBOLS = {
    "。": ".", "、": ",", "【": "[", "】": "]", "「": '"', "」": '"', "『": "'", "』": "'",
    "“": '"', "”": '"', "‘": "'", "’": "'", "《": "<", "》": ">", "〈": "<", "〉": ">",
    "〔": "[", "〕": "]", "〖": "[", "〗": "]", "〘": "[", "〙": "]", "〝": '"', "〞": '"', "〟": '"',
    "〜": "~", "–": "-", "—": "-", "―": "-", "‒": "-", "−": "-", "‐": "-", "‑": "-",
    "‥": "..", "…": "...", "　": " ", "｡": ".", "｢": '"', "｣": '"', "､": ",", "･": ".",
}

def to_halfwidth(text: str) -> str:
    """全角符号 → 半角符号: 全角 ASCII (U+FF01-FF5E) 按码位换, 全角空格换成半角空格, 中文标点按表换."""
    return _outside_visuals(str(text or ""), _halfwidth_plain)


def _halfwidth_plain(s):
    if not s:
        return s
    s = s.replace("……", "...").replace("——", "--")          # 成对的先换 (…… 是两个 …)
    out = []
    for ch in s:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        elif code == 0x3000:
            out.append(" ")
        else:
            out.append(HALFWIDTH_SYMBOLS.get(ch, ch))
    return "".join(out)
