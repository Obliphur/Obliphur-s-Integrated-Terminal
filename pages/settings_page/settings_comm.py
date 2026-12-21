"""设置页的沟通模块: API / 人设 / 头像 / 主动发起 / 日程跟随 (即时保存)。

从 pages/settings_page.py 拆出来的 mixin; 依赖方向: settings_page.py 导入它们, 它们从不导入 settings_page.py.
"""

import os
import tkinter as tk
from tkinter import filedialog
from tkinter import ttk
import config
import toast
from config import COLORS
from i18n import tr

from ..widgets import (cfg, set_var, focus_name, show_pack, hide_pack)


class CommSettingsMixin:
    def _build_models_page(self, body):
        if self.comm is None:
            return
        fr, _head = self._card(body, "新增/修改 AI 配置")
        ttk.Button(fr, text=tr("设置"), command=self._comm_api).pack(anchor="w", padx=12, pady=(2, 10))

        fr, _head = self._card(body, "聊天模型（主模型）")
        self.lbl_main_model = tk.Label(fr, text="", bg=COLORS["bg_card"], fg=COLORS["text"],
                                       font=config.font("small"), anchor="w")
        self.lbl_main_model.pack(fill="x", padx=12, pady=(2, 4))
        self.btn_main_model = ttk.Button(
            fr, text=tr("选择"), command=lambda: self._pick_task_model("main", "聊天模型（主模型）"))
        self.btn_main_model.pack(anchor="w", padx=12, pady=(0, 10))

        for role, title in (("ocr", "识字模型"), ("review", "评判模型"),
                            ("memory", "记忆整理模型"),
                            ("image", "生图模型（小屋记录）")):
            fr, _head = self._card(body, title)
            label = tk.Label(fr, text="", bg=COLORS["bg_card"], fg=COLORS["text"],
                             font=config.font("small"), anchor="w")
            label.pack(fill="x", padx=12, pady=(2, 4))
            setattr(self, f"lbl_{role}_model", label)
            ttk.Button(fr, text=tr("选择"), command=lambda r=role, t=title: self._pick_task_model(r, t))\
                .pack(anchor="w", padx=12, pady=(0, 10))

    def _pick_task_model(self, role, title):
        from .. import ai_dialogs
        ai_dialogs.open_task_model_settings(self.winfo_toplevel(), self.comm.ai, role, title)
        self._refresh_models_page()
        if role == "main" and self.comm is not None:
            self.comm._changed()

    def _refresh_models_page(self):
        if self.comm is None or not hasattr(self, "lbl_main_model"):
            return
        model_cfg = self.comm.ai
        main_id = model_cfg.config_for("")
        main = f"{model_cfg.config_name(main_id)} · {model_cfg.profile(main_id).get('model') or '—'}"
        self.btn_main_model.state(["!disabled"])
        cfg(self.lbl_main_model, text=main)
        for role in ("ocr", "review", "memory", "image"):
            cid = model_cfg.task_assign.get(role, "")
            if cid and cid not in {item["id"] for item in model_cfg.configs()}:
                cid = ""
            text = tr("跟随聊天模型") if not cid else \
                f"{model_cfg.config_name(cid)} · {model_cfg.profile(cid).get('model') or '—'}"
            cfg(getattr(self, f"lbl_{role}_model"), text=text)

    def _build_comm_page(self, body):
        c = self.comm
        self.comm_vars = {}
        if c is None:
            return
        card = COLORS["bg_card"]
        small = config.font("small")

        fr, head = self._card(body, "🎭  人设")
        self._track(ttk.Button(head, text=tr("打开文件夹"), command=self._comm_open_folder),
                    "打开文件夹").pack(side="right")
        self._track(ttk.Button(head, text=tr("导入"), command=self._comm_import),
                    "导入").pack(side="right", padx=(0, 6))
        self.comm_persona = tk.StringVar()
        self.cb_persona = ttk.Combobox(fr, textvariable=self.comm_persona, state="readonly", width=40)
        self.cb_persona.pack(fill="x", padx=12, pady=(2, 10))
        self.cb_persona.bind("<<ComboboxSelected>>", lambda _e: self._comm_pick_persona())
        self.lbl_claudia_recommend = tk.Label(fr, text=tr("推荐使用Claude"), bg=card, fg=COLORS["accent"],
                                              font=small, anchor="w")
        actions = tk.Frame(fr, bg=card)
        actions.pack(fill="x", padx=12, pady=(0, 10))
        self.btn_persona_profile = ttk.Button(actions, text=tr("打开人设简介"), command=self._comm_open_persona_profile)
        self.btn_persona_profile.pack(side="left", padx=(0, 6))
        ttk.Button(actions, text=tr("创建人设"), command=self._comm_create_persona).pack(side="left")
        # 选着 Claudia 而它的内容和默认人设不一样时, 显示"还原"
        self.row_restore = tk.Frame(fr, bg=card)
        tk.Label(self.row_restore, text=tr("Claudia 的内容和默认人设不一样"), bg=card, fg=COLORS["text_dim"], font=small,
                 anchor="w").pack(side="left", padx=(12, 8))
        ttk.Button(self.row_restore, text=tr("还原"), command=self._comm_restore_claudia).pack(side="left")

        fr, _head = self._card(body, "💞  主人设与伴侣设定")
        prim_row = tk.Frame(fr, bg=card)
        prim_row.pack(fill="x", padx=12, pady=(2, 8))
        self._track(tk.Label(prim_row, text=tr("主人设"), bg=card, fg=COLORS["text"], font=config.font("body"),
                             anchor="w"), "主人设").pack(side="left", padx=(0, 8))
        self.comm_primary_persona = tk.StringVar()
        self.cb_primary_persona = ttk.Combobox(prim_row, textvariable=self.comm_primary_persona, state="readonly", width=26)
        self.cb_primary_persona.pack(side="left")
        self.cb_primary_persona.bind("<<ComboboxSelected>>", lambda _e: self._comm_pick_primary_persona())
        self.partner_cfg_box = tk.Frame(fr, bg=card)
        self.partner_cfg_box.pack(fill="x", padx=12, pady=(0, 8))
        self._partner_cfg_sig = None

        fr, _head = self._card(body, "🧑  我的身份背景")
        self.txt_profile = tk.Text(fr, height=6, wrap="word", font=config.font("body"), bg=card, fg=COLORS["text"],
                                   insertbackground=COLORS["text"], relief="flat", highlightthickness=1,
                                   highlightbackground=COLORS["border"], highlightcolor=COLORS["accent"])
        self.txt_profile.pack(fill="x", padx=12, pady=(2, 4))
        self.txt_profile.insert("1.0", str(c.cfg.get("user_profile") or ""))
        self._profile_job = None
        self.txt_profile.bind("<KeyRelease>", lambda _e: self._comm_profile_later())
        self.txt_profile.bind("<FocusOut>", lambda _e: self._comm_profile_save())
        tk.Label(fr, text=tr("只在这段对话的第一轮发送, 改动在下一段对话生效."), bg=card, fg=COLORS["text_dim"],
                 font=small, anchor="w").pack(fill="x", padx=12, pady=(0, 6))
        v_adult = tk.BooleanVar(value=c.user_adult())
        self.comm_vars["user_adult"] = v_adult
        self._track(tk.Checkbutton(fr, text=tr("我已满 18 岁（成年状态，同步至已绑定设备）"), variable=v_adult, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self.comm.set_user_adult(bool(self.comm_vars["user_adult"].get()))),
                    "我已满 18 岁（成年状态，同步至已绑定设备）").pack(fill="x", padx=12, pady=(0, 8))

        fr, _head = self._card(body, "🧾  解答图片")
        v = tk.BooleanVar(value=c.answer_images_on())
        self.comm_vars["answer_images"] = v
        self._track(tk.Checkbutton(fr, text=tr("使用解答图片模式"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("answer_images")), "使用解答图片模式").pack(
                                       fill="x", padx=12, pady=(0, 8))

        fr, _head = self._card(body, "💬  主动发起")
        v = tk.BooleanVar(value=c.bg_on())
        self.comm_vars["bg_pro"] = v
        self._track(tk.Checkbutton(fr, text=tr("允许非正在聊天的人发起对话"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("bg_pro")), "允许非正在聊天的人发起对话").pack(
            fill="x", padx=12, pady=(0, 8))

        fr, _head = self._card(body, "🌐  主动谈话语言")
        tk.Label(fr, text=tr("对方主动发起谈话时使用的语言 (只管主动发起的那一句, 其他对话不限制)."), bg=card, fg=COLORS["text_dim"],
                 font=small, anchor="w", justify="left", wraplength=560).pack(fill="x", padx=12, pady=(0, 4))
        import comm as comm_mod
        self.var_pro_lang = tk.StringVar(value=c.pro_lang() or tr("不指定"))
        self.cb_pro_lang = ttk.Combobox(fr, textvariable=self.var_pro_lang, width=24,
                                        values=[tr("不指定")] + list(comm_mod.PRO_LANGS))      # 可以直接输入别的语言
        self.cb_pro_lang.pack(anchor="w", padx=12, pady=(0, 10))
        self.cb_pro_lang.bind("<<ComboboxSelected>>", lambda _e: self._comm_pro_lang_save())
        self.cb_pro_lang.bind("<Return>", lambda _e: self._comm_pro_lang_save())
        self.cb_pro_lang.bind("<FocusOut>", lambda _e: self._comm_pro_lang_save())

        fr, _head = self._card(body, "📅  日程跟随")
        tk.Label(fr, text=tr("人设的日程状态改变时 (包括睡眠), 询问是否跟随; 合约期间自动关闭, 结束后再开启."), bg=card, fg=COLORS["text_dim"],
                 font=small, anchor="w", justify="left", wraplength=560).pack(fill="x", padx=12, pady=(0, 2))
        v = tk.BooleanVar(value=c.sf_on())
        self.comm_vars["sched_follow"] = v
        self._track(tk.Checkbutton(fr, text=tr("开启"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("sched_follow")), "开启").pack(
            fill="x", padx=12, pady=(0, 8))

        fr, _head = self._card(body, "🏠  情景房间 · 角色对话")
        tk.Label(fr, text=tr("开启后，房间内的非玩家角色每隔 X 秒以设定概率行动一次；是否每次调用 API 可单独设置。"),
                 bg=card, fg=COLORS["text_dim"], font=small, anchor="w", justify="left", wraplength=560).pack(
            fill="x", padx=12, pady=(0, 4))
        v = tk.BooleanVar(value=bool(c.cfg.get("room_npc_chat", False)))
        self.comm_vars["room_npc_chat"] = v
        self._track(tk.Checkbutton(fr, text=tr("允许非玩家角色自动行动 / 对话"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("room_npc_chat")), "允许非玩家角色自动行动 / 对话").pack(
            fill="x", padx=12, pady=(0, 4))
        v = tk.BooleanVar(value=bool(c.cfg.get("room_npc_always_api", True)))
        self.comm_vars["room_npc_always_api"] = v
        self._track(tk.Checkbutton(fr, text=tr("每次行动都调用 API"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("room_npc_always_api")),
                    "每次行动都调用 API").pack(fill="x", padx=12, pady=(0, 4))
        v = tk.BooleanVar(value=bool(c.cfg.get("room_auto_enter", True)))
        self.comm_vars["room_auto_enter"] = v
        self._track(tk.Checkbutton(fr, text=tr("默认页面为小屋"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("room_auto_enter")),
                    "默认页面为小屋").pack(fill="x", padx=12, pady=(0, 4))
        v = tk.BooleanVar(value=bool(c.cfg.get("room_react_to_move", False)))
        self.comm_vars["room_react_to_move"] = v
        self._track(tk.Checkbutton(fr, text=tr("对移动作出反应"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("room_react_to_move")),
                    "对移动作出反应").pack(fill="x", padx=12, pady=(0, 4))
        npc_row = tk.Frame(fr, bg=card)
        npc_row.pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(npc_row, text=tr("触发间隔 X (秒)"), bg=card, fg=COLORS["text"], font=small).pack(side="left")
        self.var_room_interval = tk.StringVar(value=str(int(c.cfg.get("room_npc_interval") or 30)))
        sb_int = ttk.Spinbox(npc_row, from_=10, to=300, increment=5, textvariable=self.var_room_interval, width=6)
        sb_int.pack(side="left", padx=(6, 16))
        tk.Label(npc_row, text=tr("每次触发概率 (%)"), bg=card, fg=COLORS["text"], font=small).pack(side="left")
        self.var_room_prob = tk.StringVar(value=str(int(c.cfg.get("room_npc_prob") or 30)))
        sb_prob = ttk.Spinbox(npc_row, from_=5, to=100, increment=5, textvariable=self.var_room_prob, width=6)
        sb_prob.pack(side="left", padx=(6, 0))

        idle_row = tk.Frame(fr, bg=card)
        idle_row.pack(fill="x", padx=12, pady=(0, 10))
        tk.Label(idle_row, text=tr("注意力半衰期 N (分钟)"), bg=card, fg=COLORS["text"], font=small).pack(side="left")
        self.var_room_idle = tk.StringVar(value=str(int(c.cfg.get("room_npc_idle_min") or 15)))
        sb_idle = ttk.Spinbox(idle_row, from_=1, to=120, increment=1, textvariable=self.var_room_idle, width=6)
        sb_idle.pack(side="left", padx=(6, 0))
        self._track(ttk.Button(idle_row, text=tr("确定"), style="Accent.TButton",
                               command=self._comm_room_npc_save), "确定").pack(side="left", padx=(16, 0))

        fr_ref, _head = self._card(body, "📷  小屋记录 · 参考图库")
        ref_ctrl = tk.Frame(fr_ref, bg=card)
        ref_ctrl.pack(fill="x", padx=12, pady=(4, 6))
        self._track(ttk.Button(ref_ctrl, text=tr("＋ 添加参考图"), style="Accent.TButton",
                               command=self._comm_add_snapshot_ref), "＋ 添加参考图").pack(side="left")
        self.snapshot_ref_box = tk.Frame(fr_ref, bg=card)
        self.snapshot_ref_box.pack(fill="x", padx=12, pady=(0, 8))
        self._refresh_snapshot_refs()

        fr, _head = self._card(body, "🖼  头像")
        v = tk.BooleanVar(value=bool(c.cfg.get("show_avatar")))
        self.comm_vars["show_avatar"] = v
        self._track(tk.Checkbutton(fr, text=tr("显示头像"), variable=v, bg=card, fg=COLORS["text"],
                                   selectcolor=card, activebackground=card, activeforeground=COLORS["text"],
                                   font=config.font("body"), anchor="w",
                                   command=lambda: self._comm_flag("show_avatar")), "显示头像").pack(
            fill="x", padx=12, pady=(0, 2))
        self.avatar_box = tk.Frame(fr, bg=card)
        self.avatar_prev = {}
        self._avatar_photos = []
        for who, text in (("me", "我"), ("ai", "对方")):
            row = tk.Frame(self.avatar_box, bg=card)
            row.pack(fill="x", padx=12, pady=3)
            self._track(tk.Label(row, text=tr(text), bg=card, fg=COLORS["text"], font=config.font("body"),
                                 width=6, anchor="w"), text).pack(side="left")
            prev = tk.Label(row, text="", bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                            width=5, anchor="center", highlightthickness=1,
                            highlightbackground=COLORS["border"])
            prev.pack(side="left", padx=(0, 8))
            self.avatar_prev[who] = prev
            self._track(ttk.Button(row, text=tr("选择"), command=lambda w=who: self._comm_pick_avatar(w)),
                        "选择").pack(side="left")
            self._track(ttk.Button(row, text=tr("移除"), command=lambda w=who: self._comm_remove_avatar(w)),
                        "移除").pack(side="left", padx=(6, 0))
        self.avatar_foot = tk.Frame(fr, bg=card, height=8)
        self.avatar_foot.pack()
        self._comm_avatar_visible()
        self.areas["comm"].bind_children()

    def _comm_api(self):
        from .. import ai_dialogs
        ai_dialogs.open_model_settings(self.winfo_toplevel(), self.comm.ai)
        self._refresh_comm()
        self._refresh_models_page()

    def _comm_open_folder(self):
        folder = self.comm.personas
        os.makedirs(folder, exist_ok=True)
        self._open_uri(folder)

    def _comm_open_persona_profile(self):
        from comm.comm_persona import read_profile
        from .. import persona_dialogs
        persona_dialogs.open_profile(self.winfo_toplevel(), read_profile(self.comm.personas, self.comm.persona_name()))

    def _comm_open_partner_profile(self, name: str):
        from comm.comm_persona import read_partner_profile
        from .. import persona_dialogs
        persona_dialogs.open_profile(self.winfo_toplevel(), read_partner_profile(self.comm.personas, name))

    def _partner_mode_choices(self):
        return [
            ("unset", tr("未设定（默认）")),
            ("single", tr("单身")),
            ("partnered", tr("已有伴侣")),
            ("natural", tr("自然发展")),
        ]

    def _partner_freq_choices(self):
        return [
            ("ask_only", tr("仅被询问时")),
            ("occasional", tr("偶尔提及")),
            ("natural", tr("自然分享")),
        ]

    def _comm_pick_primary_persona(self):
        label = self.comm_primary_persona.get().strip()
        if label == tr("无（纯友谊）"):
            name = ""
        else:
            name = next((n for n, lab in getattr(self, "_primary_labels", []) if lab == label), "")
        self.comm.set_primary_persona(name)
        self._refresh_partner_settings()

    def _refresh_partner_settings(self):
        c = self.comm
        if c is None or not hasattr(self, "cb_primary_persona"):
            return
        import comm as comm_mod
        from comm.comm_persona import read_partner_profile
        all_labels = [
            (n, lab) for n, lab in getattr(self, "_persona_labels", [])
            if comm_mod.persona_title(n).strip().casefold() != comm_mod.ASSISTANT_TITLE
        ]
        self._primary_labels = all_labels
        none_label = tr("无（纯友谊）")
        self.cb_primary_persona.config(values=[none_label] + [lab for _n, lab in all_labels])
        prim = c.primary_persona()
        prim_lab = next((lab for n, lab in all_labels if n == prim), none_label)
        set_var(self.comm_primary_persona, prim_lab)

        non_prim = [(n, lab) for n, lab in all_labels if n != prim]
        mode_choices = self._partner_mode_choices()
        freq_choices = self._partner_freq_choices()
        sig = (
            prim,
            tuple(
                (n, lab, c.partner_config(n)["mode"], c.partner_config(n)["freq"], bool(read_partner_profile(c.personas, n)))
                for n, lab in non_prim
            ),
            tuple(mode_choices),
            tuple(freq_choices),
        )
        if sig == getattr(self, "_partner_cfg_sig", None):
            return
        self._partner_cfg_sig = sig
        for w in self.partner_cfg_box.winfo_children():
            w.destroy()
        card = COLORS["bg_card"]
        small = config.font("small")
        if not non_prim:
            return
        hdr = tk.Frame(self.partner_cfg_box, bg=card)
        hdr.pack(fill="x", pady=(2, 4))
        tk.Label(hdr, text=tr("非主人设"), bg=card, fg=COLORS["text_dim"], font=small, width=12, anchor="w").pack(side="left")
        tk.Label(hdr, text=tr("伴侣状态"), bg=card, fg=COLORS["text_dim"], font=small, width=15, anchor="w").pack(side="left", padx=(6, 0))
        tk.Label(hdr, text=tr("伴侣话题频率"), bg=card, fg=COLORS["text_dim"], font=small, width=14, anchor="w").pack(side="left", padx=(8, 0))
        mode_map = dict(mode_choices)
        mode_rev = {lab: key for key, lab in mode_choices}
        freq_map = dict(freq_choices)
        freq_rev = {lab: key for key, lab in freq_choices}
        for name, lab in non_prim:
            pcfg = c.partner_config(name)
            row = tk.Frame(self.partner_cfg_box, bg=card)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=lab, bg=card, fg=COLORS["text"], font=config.font("body"), width=12, anchor="w").pack(side="left")
            v_mode = tk.StringVar(value=mode_map.get(pcfg["mode"], mode_choices[0][1]))
            cb_mode = ttk.Combobox(row, textvariable=v_mode, state="readonly", width=13,
                                   values=[text for _k, text in mode_choices])
            cb_mode.pack(side="left", padx=(6, 0))

            def _on_mode(_e=None, target=name, var=v_mode):
                key = mode_rev.get(var.get(), "unset")
                self.comm.set_partner_config(target, mode=key)
                self._refresh_partner_settings()

            cb_mode.bind("<<ComboboxSelected>>", _on_mode)

            v_freq = tk.StringVar(value=freq_map.get(pcfg["freq"], freq_choices[1][1]))
            cb_freq = ttk.Combobox(row, textvariable=v_freq, state="readonly", width=12,
                                   values=[text for _k, text in freq_choices])
            cb_freq.pack(side="left", padx=(8, 0))
            if pcfg["mode"] not in ("partnered", "natural"):
                cb_freq.state(["disabled"])

            def _on_freq(_e=None, target=name, var=v_freq):
                key = freq_rev.get(var.get(), "occasional")
                self.comm.set_partner_config(target, freq=key)
                self._refresh_partner_settings()

            cb_freq.bind("<<ComboboxSelected>>", _on_freq)

            if read_partner_profile(c.personas, name):
                ttk.Button(row, text=tr("伴侣档案"),
                           command=lambda target=name: self._comm_open_partner_profile(target)).pack(side="left", padx=(8, 0))
        if hasattr(self, "areas") and "comm" in self.areas:
            self.areas["comm"].bind_children()

    def _comm_create_persona(self):
        from .. import persona_dialogs
        name = persona_dialogs.create_persona(self.winfo_toplevel(), self.comm)
        if name:
            self.comm.set_cfg(persona=name)
            self._refresh_comm()

    def _comm_import(self):
        import comm as comm_mod
        path = filedialog.askopenfilename(
            title=tr("导入人设"), parent=self.winfo_toplevel(),
            filetypes=[(tr("人设文件"), "*.txt *.md *_templates.json"), (tr("所有文件"), "*.*")])
        if not path:
            return
        name = comm_mod.import_persona(self.comm.personas, path)
        if not name:
            toast.warn(tr("请选择 .txt 人设、.md 人设，或与已有人设同名且未导入过的有效 _templates.json。"))
            return
        if comm_mod.is_template_file(name):
            self.comm.reload_schedule("导入人设模板")
            toast.ok(tr("人设模板已导入"))
        else:
            self.comm.set_cfg(persona=comm_mod.companion_base(self.comm.personas, name) or name)
        self._refresh_comm()

    def _comm_profile_later(self):
        if self._profile_job:
            self.after_cancel(self._profile_job)
        self._profile_job = self.after(600, self._comm_profile_save)

    def _comm_profile_save(self):
        """身份背景: 随时保存 (即时生效, 没有等待期), 发给对方时附在人设后面."""
        self._profile_job = None
        import comm as comm_mod
        text = self.txt_profile.get("1.0", "end").strip()[:comm_mod.MAX_PROFILE]
        if text != str(self.comm.cfg.get("user_profile") or ""):
            self.comm.set_cfg(user_profile=text)

    def _comm_pro_lang_save(self):
        """主动谈话语言: 选了 / 输入了就保存 (「不指定」或空 = 不指定)."""
        import comm as comm_mod
        text = self.var_pro_lang.get().strip()
        if text == tr("不指定"):
            text = ""
        text = text[:comm_mod.MAX_PRO_LANG]
        if text != self.comm.pro_lang():
            self.comm.set_cfg(pro_lang=text)

    def _comm_pick_persona(self):
        label = self.comm_persona.get().strip()
        name = next((n for n, lab in getattr(self, "_persona_labels", []) if lab == label), "")
        if name:
            self.comm.set_cfg(persona=name)
            self._refresh_comm()

    def _comm_restore_claudia(self):
        self.comm.restore_claudia()
        self._refresh_comm()
        toast.info(tr("已还原默认人设"))

    def _comm_flag(self, key):
        self.comm.set_cfg(**{key: bool(self.comm_vars[key].get())})
        if key == "show_avatar":
            self._comm_avatar_visible()

    def _comm_room_npc_save(self):
        errors = []
        parsed = {}
        checks = (
            ("room_npc_interval", self.var_room_interval, "触发间隔", 10, 300, "秒"),
            ("room_npc_prob", self.var_room_prob, "每次触发概率", 5, 100, "%"),
            ("room_npc_idle_min", self.var_room_idle, "注意力半衰期", 1, 120, "分钟"),
        )
        for key, var, name, lo, hi, unit in checks:
            raw = str(var.get() or "").strip()
            try:
                val = int(raw)
            except (ValueError, TypeError):
                errors.append(tr("{name}需为 {lo}~{hi} {unit}的整数").format(
                    name=name, lo=lo, hi=hi, unit=unit))
                continue
            if val < lo or val > hi:
                errors.append(tr("{name}需在 {lo}~{hi} {unit}之间").format(
                    name=name, lo=lo, hi=hi, unit=unit))
                continue
            parsed[key] = val
        if errors:
            toast.warn("\n".join(errors))
            return
        self.var_room_interval.set(str(parsed["room_npc_interval"]))
        self.var_room_prob.set(str(parsed["room_npc_prob"]))
        self.var_room_idle.set(str(parsed["room_npc_idle_min"]))
        self.comm.set_cfg(**parsed)
        toast.info(tr("已保存角色对话设置"))

    def _comm_add_snapshot_ref(self):
        if self.comm is None or not hasattr(self.comm, "snapshot_refs"):
            return
        path = filedialog.askopenfilename(
            title=tr("选择参考图"), parent=self.winfo_toplevel(),
            filetypes=[(tr("图片文件"), "*.png *.jpg *.jpeg *.webp *.gif"), (tr("所有文件"), "*.*")])
        if not path:
            return
        from comm.comm_persona import room_personas, persona_title
        from comm.comm_snapshot import BG_TAG
        choices = [BG_TAG] + [persona_title(p) for p in room_personas(self.comm.personas)]
        dlg = tk.Toplevel(self.winfo_toplevel())
        dlg.title(tr("标注参考图"))
        dlg.configure(bg=COLORS["bg"])
        dlg.resizable(False, False)
        dlg.transient(self.winfo_toplevel())
        dlg.grab_set()
        tk.Label(dlg, text=tr("标注对象（人设名或背景）"), bg=COLORS["bg"], fg=COLORS["text"],
                 font=config.font("body")).pack(anchor="w", padx=16, pady=(14, 4))
        var_tag = tk.StringVar(value=choices[0] if choices else BG_TAG)
        cb = ttk.Combobox(dlg, textvariable=var_tag, values=choices, width=26)
        cb.pack(fill="x", padx=16, pady=(0, 8))
        tk.Label(dlg, text=tr("备注（可选）"), bg=COLORS["bg"], fg=COLORS["text"],
                 font=config.font("body")).pack(anchor="w", padx=16, pady=(0, 4))
        var_note = tk.StringVar()
        ttk.Entry(dlg, textvariable=var_note, width=28).pack(fill="x", padx=16, pady=(0, 12))
        btn_row = tk.Frame(dlg, bg=COLORS["bg"])
        btn_row.pack(fill="x", padx=16, pady=(0, 14))

        def _ok():
            tag = var_tag.get().strip()
            if not tag:
                toast.warn(tr("请填写人设名或选择「背景」。"))
                return
            entry = self.comm.snapshot_refs.add_image(path, tag, var_note.get().strip())
            if not entry:
                toast.warn(tr("只支持 PNG / JPG / WEBP / GIF 图片。"))
                return
            dlg.destroy()
            self._refresh_snapshot_refs()
            toast.ok(tr("已添加参考图：{tag}", tag=tag))

        ttk.Button(btn_row, text=tr("取消"), command=dlg.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btn_row, text=tr("确定"), style="Accent.TButton", command=_ok).pack(side="right")

    def _comm_remove_snapshot_ref(self, ref_id: str):
        if self.comm is None or not hasattr(self.comm, "snapshot_refs"):
            return
        if self.comm.snapshot_refs.remove(ref_id):
            self._refresh_snapshot_refs()

    def _refresh_snapshot_refs(self):
        if not hasattr(self, "snapshot_ref_box") or self.comm is None or not hasattr(self.comm, "snapshot_refs"):
            return
        for w in self.snapshot_ref_box.winfo_children():
            w.destroy()
        card = COLORS["bg_card"]
        refs = self.comm.snapshot_refs.list_refs()
        if not refs:
            tk.Label(self.snapshot_ref_box, text=tr("尚未添加参考图"), bg=card, fg=COLORS["text_dim"],
                     font=config.font("small"), anchor="w").pack(fill="x", pady=2)
            return
        for item in refs:
            row = tk.Frame(self.snapshot_ref_box, bg=card)
            row.pack(fill="x", pady=2)
            label = f"[{item['tag']}] {item['file']}" + (f" · {item['note']}" if item.get("note") else "")
            tk.Label(row, text=label, bg=card, fg=COLORS["text"], font=config.font("small"),
                     anchor="w").pack(side="left", fill="x", expand=True)
            ttk.Button(row, text=tr("移除"),
                       command=lambda rid=item["id"]: self._comm_remove_snapshot_ref(rid)).pack(side="right")

    def _comm_pick_avatar(self, who):
        from ..avatar_dialog import pick_avatar
        if not self.comm.persona_name():                              # 我的头像和对方的头像都跟着人设走
            toast.warn(tr("还没有选人设"))
            return
        if pick_avatar(self.winfo_toplevel(), self.comm.avatar_dest(who)):
            self.comm.avatars_changed()
            self._refresh_avatars()

    def _comm_remove_avatar(self, who):
        self.comm.remove_avatar(who)
        self._refresh_avatars()

    def _refresh_avatars(self):
        import avatar
        self._avatar_photos = []
        for who, lb in self.avatar_prev.items():
            path = self.comm.avatar_path(who)
            photo = None
            if path:
                try:
                    photo = tk.PhotoImage(file=avatar.sized(path, config.scaled(40)))
                except (OSError, tk.TclError):
                    photo = None
            if photo is not None:
                self._avatar_photos.append(photo)
                lb.config(image=photo, text="", width=0)
            else:
                lb.config(image="", text="—", width=5)

    def _comm_avatar_visible(self):
        if self.comm.cfg.get("show_avatar"):
            show_pack(self.avatar_box, fill="x", before=self.avatar_foot)
        else:
            hide_pack(self.avatar_box)

    def _refresh_comm(self):
        c = self.comm
        if c is None or not hasattr(self, "cb_persona"):
            return
        import comm as comm_mod
        self._persona_labels = comm_mod.persona_labels(comm_mod.list_personas(c.personas))
        self.cb_persona.config(values=[lab for _n, lab in self._persona_labels])
        cur = c.persona_name()
        cfg(self.btn_persona_profile, state="normal" if cur else "disabled")
        if hasattr(self, "_voice_settings_refresh"):
            self._voice_settings_refresh()
        set_var(self.comm_persona, next((lab for n, lab in self._persona_labels if n == cur), ""))
        title = comm_mod.persona_title(cur).strip().casefold() if cur else ""
        rec = {
            "claudia": tr("推荐使用Claude"),
            "gemina": tr("推荐使用Gemini"),
            "charlotte": tr("推荐使用ChatGPT"),
        }.get(title, "")
        if rec:
            cfg(self.lbl_claudia_recommend, text=rec)
            if not self.lbl_claudia_recommend.winfo_manager():
                self.lbl_claudia_recommend.pack(fill="x", padx=12, pady=(0, 8))
        elif self.lbl_claudia_recommend.winfo_manager():
            self.lbl_claudia_recommend.pack_forget()
        if c.claudia_differs():
            show_pack(self.row_restore, fill="x", pady=(0, 10))
        else:
            hide_pack(self.row_restore)
        self._refresh_partner_settings()
        if focus_name(self.txt_profile) != str(self.txt_profile) \
                and self.txt_profile.get("1.0", "end").strip() != str(c.cfg.get("user_profile") or ""):
            self.txt_profile.delete("1.0", "end")                       # 别的设备同步来了新的身份背景
            self.txt_profile.insert("1.0", str(c.cfg.get("user_profile") or ""))
        if self.comm_vars["bg_pro"].get() != c.bg_on():
            self.comm_vars["bg_pro"].set(c.bg_on())
        if self.comm_vars["sched_follow"].get() != c.sf_on():
            self.comm_vars["sched_follow"].set(c.sf_on())
        if "room_npc_chat" in self.comm_vars:
            want_npc = bool(c.cfg.get("room_npc_chat", False))
            if self.comm_vars["room_npc_chat"].get() != want_npc:
                self.comm_vars["room_npc_chat"].set(want_npc)
        if "room_npc_always_api" in self.comm_vars:
            want_always = bool(c.cfg.get("room_npc_always_api", True))
            if self.comm_vars["room_npc_always_api"].get() != want_always:
                self.comm_vars["room_npc_always_api"].set(want_always)
        if "room_auto_enter" in self.comm_vars:
            want_auto = bool(c.cfg.get("room_auto_enter", True))
            if self.comm_vars["room_auto_enter"].get() != want_auto:
                self.comm_vars["room_auto_enter"].set(want_auto)
        if "room_react_to_move" in self.comm_vars:
            want_move = bool(c.cfg.get("room_react_to_move", False))
            if self.comm_vars["room_react_to_move"].get() != want_move:
                self.comm_vars["room_react_to_move"].set(want_move)
        if hasattr(self, "var_room_interval"):
            self.var_room_interval.set(str(int(c.cfg.get("room_npc_interval") or 30)))
        if hasattr(self, "var_room_prob"):
            self.var_room_prob.set(str(int(c.cfg.get("room_npc_prob") or 30)))
        if hasattr(self, "var_room_idle"):
            self.var_room_idle.set(str(int(c.cfg.get("room_npc_idle_min") or 15)))
        if self.comm_vars["answer_images"].get() != c.answer_images_on():
            self.comm_vars["answer_images"].set(c.answer_images_on())
        if "user_adult" in self.comm_vars and self.comm_vars["user_adult"].get() != c.user_adult():
            self.comm_vars["user_adult"].set(c.user_adult())
        if focus_name(self.cb_pro_lang) not in (str(self.cb_pro_lang), "popdown"):          # 不在输入时: 别的设备同步来了新的语言
            want = c.pro_lang() or tr("不指定")
            if self.var_pro_lang.get() != want:
                self.var_pro_lang.set(want)
        if hasattr(self, "lbl_main_model"):
            self._refresh_models_page()
        self._refresh_avatars()

    def _comm_api_missing(self) -> bool:
        import ai_assist
        try:
            ai_assist.check_profile(self.comm.ai.profile())
        except ai_assist.AIError:
            return True
        return False

