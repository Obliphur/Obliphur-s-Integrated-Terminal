import copy
import json
import os
import uuid

from i18n import tr

from .comm_wardrobe import formal_items, formal_preset, is_wearing_impression_outfit, normalize_items


# 人设首次穿上自己的印象装时，在其衣柜中发放的伴侣印象装包裹（不限亲密关系）。
_IMPRESSION_CLOTHING_PACKAGES = {
    "Claudia.txt": ("claudia_morning_andante", "morning_andante.json", "晨间行板"),
    "Charlotte.txt": ("charlotte_silver_oath", "silver_oath.json", "银誓守卫"),
    "Gemina.txt": ("gemina_deep_space_nav", "deep_space_nav.json", "深空领航"),
}


def _load_clothing_event_payload(filename: str) -> dict:
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "defaults", "clothing_events", filename)
    with open(path, encoding="utf-8") as stream:
        return json.load(stream)


class PackageMixin:
    def packages_for(self, actor_id="", room_id=""):
        return [copy.deepcopy(package) for package in self.clothing_packages.values()
                if (not package.get("event_id") or package.get("owner") == actor_id)
                and ((package.get("state") == "wardrobe" and
                    (not room_id or package.get("room_id") == room_id))
                or (package.get("state") == "carried" and package.get("owner") == actor_id))]

    def package_brief(self, actor_id):
        rows = [f"{package['id']}={package['name']}（" +
                ("你获得的包裹；" if package.get('owner') == actor_id else "") +
                (f"衣柜 {package.get('room_id')}" if package['state'] == 'wardrobe'
                 else "你随身携带") + "）" for package in self.packages_for(actor_id, self.occupants.get(actor_id))]
        return ("\n衣物包裹（未拆封，衣柜第三页）：" + ("；".join(rows) or "无") +
                '\n可用 package={"action":"take|store|open|give|pack",'
                '"package_id":"包裹 id","wardrobe_room_id":"衣柜房间 id",'
                '"target_id":"收件人 id","name":"包裹名称","item_ids":["衣物 id"]}。'
                'pack 将指定衣柜内或自己携带的衣物打包到指定衣柜；open 仅拆开衣柜中的包裹，'
                '衣物进入该衣柜；store 与 open 不占用手。give 必须先取出，且收件人同房间同位置。'
                '单件衣物可用 clothing.action=give 交给同位置实体，必须由自己携带。'
                '事件获得的包裹由你自行决定何时取出与赠送。\n')

    def grant_clothing_event(self, actor_id, event_id, payload, room_id, name):
        if event_id in self.clothing_events or room_id not in self.rooms:
            return False
        items = normalize_items(payload.get("items") or [])
        reserved = set(self.clothing_catalog())
        for package in self.clothing_packages.values():
            reserved.update(item['id'] for item in package.get('items', []))
        if not items or any(item['id'] in reserved for item in items):
            return False
        package_id = "event_" + event_id
        self.clothing_packages[package_id] = {
            "id": package_id, "name": name, "items": items,
            "outfit": copy.deepcopy(payload.get("outfit") or {}),
            "state": "wardrobe", "room_id": room_id, "owner": actor_id, "event_id": event_id,
            "event_owner": actor_id, "given_item_ids": [], "event_sent": False,
        }
        self.clothing_events[event_id] = True
        item_names = "、".join(str(item.get("name") or item["id"]) for item in items)
        self.append_log(self.occupants.get(actor_id) or room_id, "sys", "系统", [actor_id], "private_sys",
                        tr("你获得了衣物包裹「{name}」，其中包含：{items}。已放入自己的衣柜第三页。何时拿出和赠送由你决定。",
                           name=name, items=item_names))
        self.save()
        callback = self.on_clothing_event
        if callable(callback):
            callback("grant", actor_id, event_id, self.clothing_packages[package_id])
        return True

    def _note_event_clothing_given(self, actor_id, item_ids):
        selected = {str(item_id) for item_id in item_ids if item_id}
        if not selected:
            return
        for package in self.clothing_packages.values():
            if (not package.get("event_id") or package.get("event_sent")
                    or package.get("event_owner", package.get("owner")) != actor_id):
                continue
            package_items = {str(item.get("id") or "") for item in package.get("items", [])}
            given = set(package.get("given_item_ids") or []) | (package_items & selected)
            if given == set(package.get("given_item_ids") or []):
                continue
            package["given_item_ids"] = sorted(given)
            action = "give" if package_items <= given else "update"
            if action == "give":
                package["event_sent"] = True
            callback = self.on_clothing_event
            if callable(callback):
                callback(action, actor_id, package["event_id"], package)

    def grant_impression_clothing(self, actor_id):
        """人设首次穿上印象装时，在其衣柜中发放伴侣配套印象装包裹（不限亲密关系，仅发放一次）。"""
        spec = _IMPRESSION_CLOTHING_PACKAGES.get(str(actor_id or ""))
        if not spec:
            return False
        from .comm_room import persona_room_id

        event_id, filename, name = spec
        if event_id in self.clothing_events:
            return False
        payload = _load_clothing_event_payload(filename)
        return self.grant_clothing_event(actor_id, event_id, payload, persona_room_id(actor_id), name)

    def _maybe_grant_impression_clothing(self, actor_id):
        if is_wearing_impression_outfit(actor_id, self.outfit_of(actor_id)):
            return self.grant_impression_clothing(actor_id)
        return False

    def _grant_persona_formal_outfit(self, actor_id, room_id):
        """确立亲密关系后，将人设自己的专属礼服单品与预设放入其衣柜。"""
        wardrobe = (self.rooms.get(room_id) or {}).get("wardrobe")
        if not isinstance(wardrobe, dict) or not wardrobe.get("enabled"):
            return False
        items = formal_items(actor_id)
        preset = formal_preset(actor_id)
        if not items or not preset:
            return False
        existing_catalog = set(self.clothing_catalog())
        new_items = [item for item in items if item["id"] not in existing_catalog]
        if new_items:
            self._add_items_to_wardrobe(room_id, new_items)
            for item in new_items:
                self.clothing_locations[item["id"]] = {
                    "state": "wardrobe", "room_id": room_id, "item": copy.deepcopy(item),
                }
        entries = wardrobe.setdefault("outfits", {}).setdefault(actor_id, [])
        key = f"{actor_id}:{preset['id']}"
        added_preset = False
        if key not in self.seeded_presets:
            self.seeded_presets.append(key)
        if not any(entry.get("id") == preset["id"] for entry in entries):
            entries.append(preset)
            added_preset = True
        if new_items or added_preset:
            self.append_log(self.occupants.get(actor_id) or room_id, "sys", "系统", [actor_id], "private_sys",
                            tr("你获得了礼服「{name}」，已放入自己的衣柜。", name=preset["name"]))
            return True
        return False

    def relationship_clothing_event_id(self, actor_id):
        from .comm_persona import pid_of

        if actor_id == "Claudia.txt":
            return "claudia_relationship"
        if actor_id == "Charlotte.txt":
            return "charlotte_silver_ink"
        if actor_id == "Gemina.txt":
            return "gemina_stellar_coord"
        return f"relationship_{pid_of(actor_id)}"

    def grant_relationship_clothing(self, actor_id, payload=None, name="晨昏律动"):
        if not actor_id:
            return False
        from .comm_room import persona_room_id
        from .comm_persona import pid_of

        event_id = self.relationship_clothing_event_id(actor_id)
        if event_id in self.clothing_events:
            return False
        room_id = persona_room_id(actor_id)
        if room_id not in self.rooms:
            return False
        if payload is None:
            if actor_id == "Charlotte.txt":
                payload = _load_clothing_event_payload("silver_ink.json")
                name = "银墨回函"
            elif actor_id == "Gemina.txt":
                payload = _load_clothing_event_payload("stellar_coord.json")
                name = "恒星坐标"
            else:
                payload = _load_clothing_event_payload("dawn_dusk.json")
            if actor_id not in ("Claudia.txt", "Charlotte.txt", "Gemina.txt"):
                prefix = f"gift_{pid_of(actor_id)}"
                item_ids = {item["id"]: f"{prefix}_{index:02d}"
                            for index, item in enumerate(payload.get("items") or [], 1)}
                pair_ids = {}
                for item in payload.get("items") or []:
                    if item.get("pair") and item["pair"] not in pair_ids:
                        pair_ids[item["pair"]] = f"{prefix}_pair_{len(pair_ids) + 1:02d}"
                for item in payload.get("items") or []:
                    item["id"] = item_ids[item["id"]]
                    item["pair"] = pair_ids.get(item.get("pair"), "")
                payload["outfit"] = {
                    part: [item_ids.get(item_id, item_id) for item_id in item_ids_for_part]
                    for part, item_ids_for_part in (payload.get("outfit") or {}).items()
                }
        self._grant_persona_formal_outfit(actor_id, room_id)
        return self.grant_clothing_event(actor_id, event_id, payload, room_id, name)

    def change_package(self, room_id, actor_id, args):
        action = str(args.get("action") or "")
        if self.occupants.get(actor_id) != room_id:
            return "操作者必须在当前房间"
        hand = ""
        if action not in ("store", "open"):
            hand = str(args.get("hand") or "") or self._clothing_hand(actor_id)
            if hand not in ("left", "right") or self.hand_state(actor_id, hand) not in ("free", "used"):
                return "当前没有可用的手。"
            if any(entry.get("hand") == hand for entry in self.pending_of(actor_id)):
                return "这只手已有待发送的互动动作"
            if self._hand_used_for_clothing(actor_id, hand):
                return "这只手刚用于调整衣物"
        wardrobe_id = str(args.get("wardrobe_room_id") or room_id)
        wardrobe = (self.rooms.get(wardrobe_id) or {}).get("wardrobe") or {}
        package_id = str(args.get("package_id") or "")
        package = self.clothing_packages.get(package_id)
        if package and package.get("event_id") and package.get("owner") != actor_id:
            return "这个事件包裹由收件人自行管理"
        if action == "pack":
            name = str(args.get("name") or "").strip()[:80]
            item_ids = args.get("item_ids")
            if not name or not isinstance(item_ids, list) or not item_ids or not all(isinstance(item_id, str) for item_id in item_ids):
                return "请指定包裹名称和衣物"
            if not wardrobe.get("enabled"):
                return "指定房间没有可用的衣柜"
            self._normalize_clothing_locations()
            catalog = self.clothing_catalog()
            selected = set(item_ids)
            if not selected <= catalog.keys():
                return "找不到这件衣物"
            pairs = {catalog[item_id].get("pair") for item_id in selected} - {"", None}
            selected.update(item_id for item_id, item in catalog.items() if item.get("pair") in pairs)
            for item_id in selected:
                location = self.clothing_locations.get(item_id) or {}
                if not ((location.get("state") == "wardrobe" and location.get("room_id") == wardrobe_id)
                        or (location.get("state") == "carried" and location.get("owner") == actor_id)):
                    return "只能打包指定衣柜内或自己携带的衣物"
            items = [copy.deepcopy(item) for item_id, item in catalog.items() if item_id in selected]
            self._remove_items_from_wardrobes(selected)
            for item_id in selected:
                self.clothing_locations.pop(item_id, None)
            package_id = "package_" + uuid.uuid4().hex
            package = {"id": package_id, "name": name, "items": items, "outfit": {},
                       "state": "wardrobe", "room_id": wardrobe_id, "owner": actor_id}
            self.clothing_packages[package_id] = package
        elif not package:
            return "找不到这个包裹"
        elif action == "take":
            if package.get("state") != "wardrobe" or package.get("room_id") != wardrobe_id:
                return "包裹不在指定衣柜中"
            package.update(state="carried", owner=actor_id, room_id="")
        elif action == "store":
            if package.get("state") != "carried" or package.get("owner") != actor_id:
                return "包裹不在你身上"
            if not wardrobe.get("enabled"):
                return "指定房间没有可用的衣柜"
            package.update(state="wardrobe", room_id=wardrobe_id)
        elif action == "give":
            target_id = str(args.get("target_id") or "")
            if (not target_id or target_id == actor_id or self.occupants.get(target_id) != room_id
                    or self.position_of(target_id) != self.position_of(actor_id)):
                return "赠送时双方必须在同一房间同一位置"
            if package.get("state") != "carried" or package.get("owner") != actor_id:
                return "包裹不在你身上"
            package["owner"] = target_id
            if package.get("event_id"):
                if not package.get("event_sent") and package.get("event_owner", actor_id) == actor_id:
                    package["event_sent"] = True
                    package["given_item_ids"] = [str(item.get("id") or "") for item in package.get("items", [])]
                    callback = self.on_clothing_event
                    if callable(callback):
                        callback("give", actor_id, package["event_id"], package)
            else:
                self._note_event_clothing_given(actor_id, [item.get("id") for item in package.get("items", [])])
        elif action == "open":
            if package.get("state") != "wardrobe" or package.get("room_id") != wardrobe_id or not wardrobe.get("enabled"):
                return "请先将包裹放入指定衣柜"
            self._add_items_to_wardrobe(wardrobe_id, package["items"])
            for item in package["items"]:
                self.clothing_locations[item["id"]] = {"state": "wardrobe", "room_id": wardrobe_id}
            if package.get("outfit"):
                catalog = self.clothing_catalog()
                catalog.update({item['id']: item for item in package['items']})
                outfit = {part: [copy.deepcopy(catalog.get(item_id) or {"id": item_id})
                                 for item_id in item_ids]
                          for part, item_ids in package['outfit'].items()}
                presets = wardrobe.setdefault("outfits", {}).setdefault(actor_id, [])
                if len(presets) < 10 and not any(entry.get("id") == package_id for entry in presets):
                    presets.append({"id": package_id, "name": package["name"], "outfit": outfit})   # 跟配装上限一致
            if package.get("event_id"):
                package.update(state="opened", room_id="")
            else:
                del self.clothing_packages[package_id]
        else:
            return "包裹操作无效"
        verbs = {"pack": "打包", "take": "从衣柜取出", "store": "放入衣柜", "open": "拆开", "give": "赠送给 " + self.name_map.get(str(args.get("target_id") or ""), str(args.get("target_id") or "")) + "："}
        return self._finish_clothing_action(room_id, actor_id, package, verbs[action], hand)
