"""AI-generated relationship clothing gifts."""

import json
import re
from pathlib import Path

from .comm_persona import pid_of
from .comm_wardrobe import normalize_items, normalize_outfit, outfit_coverage_error


def parse_relationship_clothing(reply, actor_id, recipient_items=()):
    text = re.sub(r"^\s*```(?:json)?\s*\n|\n\s*```\s*$", "", str(reply or "").strip(), flags=re.I)
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError("服装设计结果不是有效 JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("服装设计结果必须是 JSON 对象")
    name = str(data.get("name") or "").strip()[:80]
    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not 8 <= len(raw_items) <= 24:
        raise ValueError("礼服衣物数量必须为八至二十四件")
    items = normalize_items(raw_items)
    if not name or len(items) < 8:
        raise ValueError("服装设计缺少名称或衣物不足八件")

    prefix = f"gift_{pid_of(actor_id)}"
    id_map = {item["id"]: f"{prefix}_{index:02d}" for index, item in enumerate(items, 1)}
    pair_map = {}
    for item in items:
        if item.get("pair") and item["pair"] not in pair_map:
            pair_map[item["pair"]] = f"{prefix}_pair_{len(pair_map) + 1:02d}"
    generated_items = []
    for item in items:
        generated = dict(item)
        generated["id"] = id_map[item["id"]]
        generated["pair"] = pair_map.get(item.get("pair"), "")
        generated_items.append(generated)

    existing_items = normalize_items(list(recipient_items))
    catalog = {item["id"]: item for item in existing_items}
    catalog.update({item["id"]: item for item in generated_items})
    raw_outfit = data.get("outfit")
    if not isinstance(raw_outfit, dict):
        raise ValueError("服装设计缺少配装")
    outfit_ids = {}
    for part, values in raw_outfit.items():
        if not isinstance(values, list):
            raise ValueError("配装部位必须使用衣物 ID 列表")
        mapped = []
        for value in values:
            item_id = str(value.get("id") or "") if isinstance(value, dict) else str(value or "")
            if item_id not in id_map and item_id not in catalog:
                raise ValueError("配装引用了不存在的衣物")
            mapped.append(id_map.get(item_id, item_id))
        outfit_ids[part] = mapped
    outfit = normalize_outfit(outfit_ids, catalog)
    if outfit_coverage_error(outfit):
        raise ValueError("配装未满足身体和下半身的遮盖要求")
    if not any(item["part"] == "body" and item["coverage"] == "C" for item in generated_items):
        raise ValueError("礼服没有身体遮盖衣物")
    if not any(item["part"] == "lower_body" and item["coverage"] == "C" for item in generated_items):
        raise ValueError("礼服没有下半身遮盖衣物")
    return {
        "name": name,
        "payload": {
            "items": generated_items,
            "outfit": {part: [item["id"] for item in entries] for part, entries in outfit.items() if entries},
        },
    }


def design_relationship_clothing(chat, profile, actor_id, persona_name, persona_text, recipient_items=()):
    prompt_path = Path(__file__).resolve().parent.parent / "defaults" / "relationship_clothing_author.txt"
    system = prompt_path.read_text(encoding="utf-8")
    request = json.dumps({
        "persona_name": persona_name,
        "persona_style_reference": str(persona_text or "")[:24000],
        "recipient_wardrobe": [
            {key: item.get(key, "") for key in ("id", "name", "part", "coverage", "pair")}
            for item in recipient_items if isinstance(item, dict)
        ],
    }, ensure_ascii=False)
    reply = chat(profile, system, [{"role": "user", "content": request}],
                 max_tokens=4096, temperature=0.4)
    return parse_relationship_clothing(reply, actor_id, recipient_items)
