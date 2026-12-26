"""设置的沟通、AI 模型子页。网页只接收展示字段，原生对话框仍在本地操作。"""

import os
from functools import partial

from .web_comm_ops import CommWebOps


_MODELS = (
    ("main", "聊天模型（主模型）"), ("ocr", "识字模型"), ("review", "评判模型"),
    ("memory", "记忆整理模型"), ("image", "生图模型（小屋记录）"),
)
_ROOM_NUMBERS = (
    ("room_npc_interval", "触发间隔（秒）", 10, 300, 30),
    ("room_npc_prob", "每次触发概率（%）", 5, 100, 30),
    ("room_npc_idle_min", "注意力半衰期（分钟）", 1, 120, 15),
)


class _Page(CommWebOps):
    """一次构造同时产生行和允许的操作，不把回调或整个配置交给网页。"""

    def __init__(self, owner, request=None):
        self.owner = owner
        self.request = request
        self.comm = owner.comm
        self.cards = []
        self.actions = {}
        if self.comm is None:
            return
        if owner._tab == "models":
            self._models()
        elif owner._tab == "comm":
            if request is None or request in ("persona", "primary_persona", "show_avatar", "room_show_pin_avatar", "room_show_portrait") or request.startswith(("persona.", "partner.", "room_avatar.")) or ".avatar." in request:
                self._personas()
            self._preferences()
            self._room()

    def winfo_toplevel(self):
        return self._top()

    def _refresh_avatars(self):
        pass  # 同步操作统一由 handle 刷新。

    def _refresh_snapshot_refs(self):
        # 标注参考图的对话框在 handle 返回后才完成保存。
        self.owner.refresh()

    def _section(self, title):
        self.cards.append({"title": title, "rows": []})

    def _label(self, label, value=""):
        self.cards[-1]["rows"].append({"kind": "label", "label": label, "value": value})

    def _row(self, kind, key, label, value, action, *, disabled=False, options=None):
        row = {"kind": kind, "id": key, "label": label, "value": value, "disabled": disabled}
        if options is not None:
            row["options"] = [[v, text] for v, text in options]
        self.cards[-1]["rows"].append(row)
        if not disabled and self.request == key:
            self.actions[key] = (row, action)

    def _button(self, key, label, action, *, disabled=False):
        self._row("button", key, label, "", action, disabled=disabled)

    def _toggle(self, key, label, enabled):
        def save(value):
            if key == "user_adult":
                self.comm.set_user_adult(value == "1")
            else:
                self.comm.set_cfg(**{key: value == "1"})

        self._row("toggle", key, label, "1" if enabled else "0", save)

    def _models(self):
        ai = self.comm.ai
        main = ai.config_for("")
        visible = {item["id"]: item for item in ai.configs()}
        # 统一模型配置表：默认展示主模型与已单独配置的用途，其余收进「更多模型」。
        self._section("AI 模型配置")
        self._button("models.api", "管理 API 配置", self._comm_api)
        following = []
        for role, title in _MODELS:
            short = title.split("（", 1)[0]
            cid = main if role == "main" else ai.task_assign.get(role, "")
            item = visible.get(cid)
            if role != "main" and not item:
                following.append((role, title, short))
                continue
            text = f"{item['name']} · {item.get('model') or '—'}" if item else "—"
            self._label(short, text)
            self._button(f"models.{role}", "修改", partial(self._pick_task_model, role, title),
                         disabled=role == "main" and not visible)
        if following:
            self._section(f"更多模型（{len(following)}）")
            self.cards[-1]["collapsible"] = True
            for role, title, short in following:
                self._label(short, "跟随主模型")
                self._button(f"models.{role}", "单独配置", partial(self._pick_task_model, role, title))

    def _show_restore(self, current):
        """定时刷新不反复解码内置档案；实际还原前仍按最新内容校验。"""
        import comm
        if current != comm.DEFAULT_PERSONA or self.request is not None:
            return self.request in (None, "persona.restore") and self.comm.claudia_differs()
        names = (comm.DEFAULT_PERSONA, comm.DEFAULT_BACKGROUND, comm.DEFAULT_ROUTINE,
                 comm.DEFAULT_EXAMPLE, comm.DEFAULT_PROFILE)
        folder = self.comm.personas
        try:
            stats = (os.stat(os.path.join(folder, n)) for n in names)
            sig = (folder, tuple((s.st_mtime_ns, s.st_size) for s in stats))
        except OSError:
            return self.comm.claudia_differs()
        cached = getattr(self.owner, "_web_restore_state", None)
        if cached is None or cached[0] != sig:
            cached = self.owner._web_restore_state = (sig, self.comm.claudia_differs())
        return cached[1]

    def _personas(self):
        import comm
        from comm.comm_persona import read_partner_profile

        c = self.comm
        labels = comm.persona_labels(comm.list_personas(c.personas))
        current = c.persona_name()
        self._section("人设管理")
        self._row("select", "persona", "当前人设", current, lambda v: c.set_cfg(persona=v),
                  options=labels, disabled=not labels)
        rec = {"claudia": "Claude", "gemina": "Gemini", "charlotte": "ChatGPT"}.get(
            comm.persona_title(current).strip().casefold())
        if rec:
            self._label(f"推荐使用{rec}")
        self._button("persona.profile", "档案简介", self._comm_open_persona_profile, disabled=not current)
        self._button("persona.create", "新建", self._comm_create_persona)
        self._button("persona.import", "导入", self._comm_import)
        self._button("persona.folder", "目录", self._comm_open_folder)
        if self._show_restore(current):
            self._label("Claudia 的内容和默认人设不一样")
            self._button("persona.restore", "还原", self._comm_restore_claudia)

        primary = c.primary_persona()
        people = [(n, lab) for n, lab in labels
                  if comm.persona_title(n).strip().casefold() != comm.ASSISTANT_TITLE]
        self._row("select", "primary_persona", "主人设", primary, c.set_primary_persona,
                  options=[("", "无（纯友谊）"), *people])
        # 只展开当前选中的人设的关系设定与头像，避免随角色增多无限拉长设置页。
        cur_is_person = any(n == current for n, _ in people)
        if cur_is_person and current != primary:
            cur_label = dict(people).get(current, current)
            partner = c.partner_config(current)
            self._row("select", f"partner.mode:{current}", f"{cur_label} · 伴侣状态", partner["mode"],
                      lambda v, n=current: c.set_partner_config(n, mode=v), options=self._partner_mode_choices())
            self._row("select", f"partner.freq:{current}", f"{cur_label} · 话题频率", partner["freq"],
                      lambda v, n=current: c.set_partner_config(n, freq=v), options=self._partner_freq_choices(),
                      disabled=partner["mode"] not in ("partnered", "natural"))
            if read_partner_profile(c.personas, current):
                self._button(f"partner.profile:{current}", "伴侣档案",
                             partial(self._comm_open_partner_profile, current))
        show = bool(c.cfg.get("show_avatar"))
        self._toggle("show_avatar", "显示头像", show)
        if show:
            for who, label in (("me", "我"), ("ai", "对方")):
                key = f"avatar.{who}:{current}"
                has_avatar = bool(current and c.avatar_path(who))
                self._button(f"pick.{key}", f"{label} · 选择头像", partial(self._comm_pick_avatar, who),
                             disabled=not current)
                self._button(f"view.{key}", f"{label} · 预览", partial(self._view_avatar, who),
                             disabled=not has_avatar)
                self._button(f"remove.{key}", f"{label} · 移除", partial(self._comm_remove_avatar, who),
                             disabled=not has_avatar)

        # 若操作指向其他非当前人设的伴侣设定，仍允许 handle() 精确解析。
        if self.request and self.request.startswith("partner."):
            for name, label in people:
                if name == current or name == primary:
                    continue
                partner = c.partner_config(name)
                self._row("select", f"partner.mode:{name}", f"{label} · 伴侣状态", partner["mode"],
                          lambda v, n=name: c.set_partner_config(n, mode=v), options=self._partner_mode_choices())
                self._row("select", f"partner.freq:{name}", f"{label} · 伴侣话题频率", partner["freq"],
                          lambda v, n=name: c.set_partner_config(n, freq=v), options=self._partner_freq_choices(),
                          disabled=partner["mode"] not in ("partnered", "natural"))
                if read_partner_profile(c.personas, name):
                    self._button(f"partner.profile:{name}", f"{label} · 伴侣档案",
                                 partial(self._comm_open_partner_profile, name))

    def _preferences(self):
        import comm

        c = self.comm
        self._section("我的身份背景")
        profile = str(c.cfg.get("user_profile") or "")

        def save_profile(value):
            text = value.strip()[:comm.MAX_PROFILE]
            if text != profile:
                c.set_cfg(user_profile=text)

        self._row("textarea", "user_profile", "身份背景", profile, save_profile)
        self._toggle("user_adult", "我已满 18 岁（成年状态，同步至已绑定设备）", c.user_adult())
        self._section("解答图片")
        self._toggle("answer_images", "使用解答图片模式", c.answer_images_on())
        self._section("主动发起")
        self._toggle("bg_pro", "允许非正在聊天的人发起对话", c.bg_on())
        self._section("主动谈话语言")
        lang = c.pro_lang()
        options = [("", "不指定")] + [(s, s) for s in comm.PRO_LANGS]
        custom = lang if lang not in comm.PRO_LANGS else ""
        if custom:
            options.append((custom, custom))

        def save_lang(value):
            text = value.strip()[:comm.MAX_PRO_LANG]
            if text == "不指定":
                text = ""
            if text != lang:
                c.set_cfg(pro_lang=text)

        self._row("select", "pro_lang", "主动谈话语言", lang, save_lang, options=options)
        self._row("text", "pro_lang.custom", "自定义语言", custom, save_lang)
        self._section("日程跟随")
        self._toggle("sched_follow", "开启日程跟随", c.sf_on())

    def _room(self):
        c = self.comm
        self._section("情景房间")
        self._toggle("room_npc_chat", "允许角色自动行动 / 对话", c.cfg.get("room_npc_chat", False))
        self._toggle("room_auto_enter", "默认页面为小屋", c.cfg.get("room_auto_enter", True))
        self._toggle("room_show_pin_avatar", "小屋显示小头像", c.cfg.get("room_show_pin_avatar", True))
        self._toggle("room_show_portrait", "小屋左侧显示立绘", c.cfg.get("room_show_portrait", False))

        # 小屋小头像（与沟通页头像共用 avatars/ 目录，独立可预览/更换/移除）
        from comm.comm_persona import room_personas, persona_title
        personas = room_personas(c.personas)
        self._section(f"小屋小头像（{len(personas) + 1}）")
        self.cards[-1]["collapsible"] = True
        av_targets = [("__user__", "我")] + [(p, persona_title(p)) for p in personas]
        for aid, alabel in av_targets:
            has_av = bool(self._room_avatar_path(aid))
            self._button(f"room_avatar.pick:{aid}", f"{alabel} · 选择小头像", partial(self._comm_pick_room_avatar, aid))
            self._button(f"room_avatar.view:{aid}", f"{alabel} · 预览", partial(self._view_room_avatar, aid),
                         disabled=not has_av)
            self._button(f"room_avatar.remove:{aid}", f"{alabel} · 移除", partial(self._comm_remove_room_avatar, aid),
                         disabled=not has_av)

        # 低频行为参数默认折叠，搜索仍可自动展开定位。
        self._section("高级参数")
        self.cards[-1]["collapsible"] = True
        self._toggle("room_npc_always_api", "每次行动都调用 API", c.cfg.get("room_npc_always_api", True))
        self._toggle("room_react_to_move", "对移动作出反应", c.cfg.get("room_react_to_move", False))
        for key, label, low, high, default in _ROOM_NUMBERS:
            self._row("text", key, f"{label} {low}–{high}", str(c.cfg.get(key) or default),
                      lambda v, k=key: c.set_cfg(**{k: int(v)}))

        refs = getattr(c, "snapshot_refs", None)
        if refs is None:
            return
        items = refs.list_refs()
        draft = getattr(self.owner, "_ref_draft", None)
        self._section(f"参考图库（{len(items)}）")
        self.cards[-1]["collapsible"] = True
        from comm.comm_snapshot import BG_TAG, REF_PRESET_CHOICES
        preset_labels = dict(REF_PRESET_CHOICES)
        if draft:
            self.cards[-1]["open"] = True
            choices = [(t, t) for t in ([BG_TAG] + [persona_title(p) for p in personas])]
            self._label("待添加图片", os.path.basename(str(draft.get("path") or "")))
            self._row("select", "refs.draft.tag", "标注对象", str(draft.get("tag") or BG_TAG),
                      lambda v: draft.__setitem__("tag", v), options=choices)
            if str(draft.get("tag") or "") != BG_TAG:
                self._row("select", "refs.draft.preset", "服装套装 / 用途", str(draft.get("outfit_preset") or ""),
                          lambda v: draft.__setitem__("outfit_preset", v), options=list(REF_PRESET_CHOICES))
            self._row("text", "refs.draft.note", "备注（可选）", str(draft.get("note") or ""),
                      lambda v: draft.__setitem__("note", v.strip()))
            self._button("refs.draft.save", "确定添加", self._comm_save_snapshot_ref)
            self._button("refs.draft.cancel", "取消", self._comm_cancel_snapshot_ref)
        else:
            self._button("refs.add", "＋ 添加参考图", self._comm_add_snapshot_ref)
        if not items:
            self._label("尚未添加参考图")
        for item in items:
            rid = item["id"]
            is_bg = item.get("tag") == BG_TAG
            plbl = "" if is_bg else preset_labels.get(item.get("outfit_preset") or "", "通用人设参考")
            label = f"[{item['tag']}]" + (f" · {plbl}" if plbl else "") + f" · {item['file']}"
            if item.get("note"):
                label += f" · {item['note']}"
            self._button(f"refs.view:{rid}", f"预览 · {label}", partial(self._comm_view_snapshot_ref, rid))
            if not is_bg:
                self._row("select", f"refs.preset:{rid}", f"套装 · [{item['tag']}]", str(item.get("outfit_preset") or ""),
                          lambda v, r=rid: refs.update_ref(r, outfit_preset=v), options=list(REF_PRESET_CHOICES))
            self._button(f"refs.remove:{rid}", f"移除 · {item['file']}", partial(refs.remove, rid))

    def _avatars(self):
        c = self.comm
        self._section("头像")
        show = bool(c.cfg.get("show_avatar"))
        self._toggle("show_avatar", "显示头像", show)
        if not show:
            return
        current = c.persona_name()
        for who, label in (("me", "我"), ("ai", "对方")):
            # 把目标人设绑定到操作，切换人设后拒绝旧页面的移除请求。
            key = f"avatar.{who}:{current}"
            has_avatar = bool(current and c.avatar_path(who))
            self._button(f"pick.{key}", f"{label} · 选择头像", partial(self._comm_pick_avatar, who),
                         disabled=not current)
            self._button(f"view.{key}", f"{label} · 预览头像", partial(self._view_avatar, who),
                         disabled=not has_avatar)
            self._button(f"remove.{key}", f"{label} · 移除头像", partial(self._comm_remove_avatar, who),
                         disabled=not has_avatar)

def cards(self) -> list:
    return _Page(self).cards


def handle(self, id, value) -> bool:
    """按当前状态重建可用操作，拒绝跨页、失效、禁用和不在候选项中的请求。"""
    if not isinstance(id, str) or not id or len(id) > 512:
        return False
    if not isinstance(value, str) or "\0" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    entry = _Page(self, id).actions.get(id)
    if entry is None:
        return False
    row, action = entry
    kind = row["kind"]
    if kind == "button":
        if value:
            return False
        action()
    else:
        if kind == "toggle" and value not in ("0", "1"):
            return False
        if kind == "select" and not any(value == v for v, _ in row["options"]):
            return False
        if kind == "text":
            if not value.isprintable():
                return False
            for key, _, low, high, _ in _ROOM_NUMBERS:
                if id == key and not (len(value) <= 3 and value.isascii() and value.isdecimal()
                                      and low <= int(value) <= high):
                    return False
        action(value)
    self.refresh()
    return True
