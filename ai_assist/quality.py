"""按请求选择推理和图片质量，不修改持久化配置。"""
import re


def effort(profile):
    value = profile.get("effort", "auto")
    if value not in ("default", "minimal", "low", "medium", "high", "xhigh", "max"):
        return profile.get("_task_effort", "")
    return value


def course_profile(profile, level="high"):
    return dict(profile, _task_effort=level, _course=True, _task=profile.get("_task", "课程教学"))


def practice_profile(profile, difficulty=None, novelty=None, *, question=None, explain=False, prompt="",
                     has_images=False, image_count=0):
    if question:
        difficulty, novelty = question.get("difficulty"), question.get("novelty")
        prompt = str(question.get("stem") or question.get("question") or "")
    try:
        score = max(float(x) for x in (difficulty, novelty) if x is not None)
    except (TypeError, ValueError):
        score = 50
    index = 0 if score <= 30 else 1 if score <= 50 else (2 if explain else 1) if score <= 70 else 2 if score <= 85 else 3
    proof = bool(re.search("证明|求证|推导|复杂几何", prompt or ""))
    if proof:
        index = min(index + 1, 3)
    img_cnt = max(0, int(image_count or 0))
    with_images = bool(has_images or img_cnt > 0)
    if with_images:
        # 传图批改/讲解最低保底 high；多图(>=3)或主观大题再抬到 xhigh/max
        index = max(index, 1)
        subjective = bool(re.search("解答|简答|论述|计算题|作文|材料分析|实验设计|证明|求证|推导", prompt or ""))
        if img_cnt >= 3 or subjective:
            index = max(index, 2)
        if (img_cnt >= 3 and subjective) or (proof and img_cnt >= 3):
            index = 3
    role = "讲解" if explain else "批改" if question else "出题"
    extra = dict(profile, _practice=True, _task="刷题" + role, _proof=proof)
    if with_images:
        extra["_has_images"] = True
        extra["_image_count"] = img_cnt or 1
        extra["_force_high_detail"] = True
    return course_profile(extra, ("medium", "high", "xhigh", "max")[index])


def quality(profile):
    value = profile.get("image_quality", "auto")
    if profile.get("_force_high_detail") or profile.get("_has_images"):
        if value == "auto":
            return "original"
        if value == "economy" and not profile.get("_allow_economy_image"):
            return "standard"
    return ("original" if profile.get("_course") else "standard") if value == "auto" else value


def apply_effort(profile, body):
    level = effort(profile)
    if not level:
        return body
    model = profile.get("model", "").lower()
    if level == "default":
        body.pop("thinking", None)
        body.pop("reasoning", None)
        body.get("generationConfig", {}).pop("thinkingConfig", None)
        return body
    from .ai_config import is_deepseek, is_openai_reasoning, family_of
    tier = {"minimal": "low", "xhigh": "high", "max": "high"}.get(level, level)
    if "generationConfig" in body:
        if "gemini-2.5" in model:
            cfg = {"thinkingBudget": {"low": 1024, "medium": 4096, "high": 8192}[tier]}
        elif re.search(r"gemini[-_ /]*[34]", model):
            cfg = {"thinkingLevel": "high" if "pro" in model and tier == "medium" else tier}
        else:
            return body
        body["generationConfig"]["thinkingConfig"] = cfg
    elif is_deepseek(profile) or family_of(profile) == "deepseek":
        ds = "max" if level in ("max", "xhigh") else "low" if tier == "low" else "high"
        if profile["protocol"] == "anthropic":
            body["reasoning"] = {"effort": ds}
        else:
            body["thinking"] = {"type": "enabled"}
            body["reasoning_effort"] = ds
            body.pop("temperature", None)
    elif profile["protocol"] == "openai" and is_openai_reasoning(profile):
        body.pop("thinking", None)
        body.pop("temperature", None)
        if "max_tokens" in body:
            body["max_completion_tokens"] = body.pop("max_tokens")
        if level in ("xhigh", "max") and re.search(r"gpt-(5[.][2-9]|[6-9])", model):
            tier = "xhigh"
        elif level == "minimal" and model in ("gpt-5", "gpt-5-mini", "gpt-5-nano"):
            tier = level
        body["reasoning_effort"] = tier
    elif profile["protocol"] == "anthropic" and "thinking" in body:
        if body["thinking"]["type"] == "adaptive":
            body["output_config"] = {"effort": "max" if level == "max" and "opus" in model else tier}
        else:
            budget = {"low": 1024, "medium": 4096, "high": 8192}[tier]
            available = body["max_tokens"] - 512
            if available < 1024:
                body.pop("thinking", None)
            else:
                body["thinking"]["budget_tokens"] = min(budget, available)
    return body
