"""界面文本格式化与主题图标过滤 (仅提供中文, 不再提供多语言翻译)."""

import config

DEFAULT_LANGUAGE = "zh"


def set_language(_lang: str):
    """已停止多语言支持, 保留空实现兼容旧调用."""


def get_language() -> str:
    return DEFAULT_LANGUAGE


def is_en() -> bool:
    return False


def init_from_config():
    """已停止多语言支持, 保留空实现兼容旧调用."""


def tr(zh: str, **kwargs) -> str:
    if kwargs:
        try:
            return config.pixel_safe(zh.format(**kwargs))
        except (KeyError, IndexError, ValueError, AttributeError):
            return config.pixel_safe(zh)
    return config.pixel_safe(zh)


# 整点记录的自动填写内容 (MECHANICS 8.2 / 23): 兼容旧记录中的英文默认名, 统一规范为中文
AUTO_NAMES = (("Sleeping", "睡眠"), ("Distracted", "分心"), ("Idle", "发呆"), ("Break", "休息"),
              ("School", "上学"), ("Work", "工作"), ("Out", "外出"))


def auto_name(text) -> str:
    """Sleeping / Distracted / Idle / Break 等默认自动名统一转为中文; 别的文字原样."""
    t = str(text or "")
    key = t.strip().casefold()
    for en, zh in AUTO_NAMES:
        if key in (en.casefold(), zh):
            return zh
    return t


def auto_names_in(text) -> str:
    """一小时的记录里 (多项活动用 / 连接) 每一项都按 auto_name 规范为中文; 没有要换的原样返回."""
    t = str(text or "")
    if not t:
        return t
    sep = "／" if "／" in t and "/" not in t else "/"
    parts = t.replace("／", "/").split("/")
    out = [auto_name(p) if p.strip() else p for p in parts]
    if out == parts:
        return t
    return sep.join(out)
