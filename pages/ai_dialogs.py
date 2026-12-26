# -*- coding: utf-8 -*-
"""AI 配置管理与规则页 AI 名单建议对话框.

AI 建议的每一步都由用户确认:
    ① 勾选要提供什么(应用 / 浏览器域名+次数)→ ② 预览将要发送的完整文本 →
    ③ 点「发送」才联网 → ④ 勾选要采纳的条目 → 才写入名单.
黑名单模式下不展示任何"理由"(解析器已丢弃,见 ai_assist.py).
"""

import queue
import threading
import tkinter as tk
from tkinter import ttk
from urllib.parse import urlsplit

import ai_assist
import config
import context_collect
import toast
from config import COLORS
from i18n import tr
from netproxy import WHITE_DOMAINS, WHITE_APPS, BLACK_DOMAINS, BLACK_APPS
from .widgets import Modal, ScrollArea, wrap_label

_DAYS = context_collect.HISTORY_WINDOWS


def _label(parent, text, dim=False, small=False, **kw):
    lb = tk.Label(parent, text=text, bg=COLORS["bg"],
                  fg=COLORS["text_dim"] if dim else COLORS["text"],
                  font=config.font("small" if small else "body"),
                  anchor="w", justify="left", **kw)
    return lb


def _provider_label(key: str) -> str:
    return tr(ai_assist.PROVIDERS.get(key, {}).get("label") or key)


def _host(url: str) -> str:
    try:
        return urlsplit(url).netloc or url
    except ValueError:
        return url


# ══════════════ 模型设置 ══════════════
def open_model_settings(parent, cfg: "ai_assist.AIConfig") -> bool:
    """API 配置: 最多 ai_assist.MAX_CONFIGS 份, 每份独立 (名字 / 预设 / Base URL / 型号 / Key).
    返回 True 表示保存过."""
    # 字段多, 小屏 / 大字号下一屏放不下: 内容放进滚动区, 免得下面的字段被切掉、点不到
    height = int(min(780, max(460, parent.winfo_screenheight() * 0.85)))
    dlg = Modal(parent, tr("AI 模型设置"), width=620, height=height)
    from .voice_dialogs import open_help
    help_row = tk.Frame(dlg.body, bg=COLORS["bg"])
    help_row.pack(fill="x")
    ttk.Button(help_row, text=tr("帮助"), command=lambda: open_help(dlg)).pack(side="right")
    area = ScrollArea(dlg.body, height=max(240, height - 150))
    area.pack(fill="both", expand=True)
    b = area.inner
    state = {"cid": "", "family": "other", "loading": False}

    # ---- 配置列表: 列表在左, 操作按钮在右 ----
    _label(b, tr("配置 (最多 {n} 个)").format(n=ai_assist.MAX_CONFIGS)).pack(fill="x")
    row = tk.Frame(b, bg=COLORS["bg"])
    row.pack(fill="x", pady=(4, 6))
    list_box = tk.Frame(row, bg=COLORS["bg"])
    list_box.pack(side="left", fill="both", expand=True)
    lb = tk.Listbox(list_box, height=6, exportselection=False, activestyle="none",
                    font=config.font("body"), bg=COLORS["bg_card"], fg=COLORS["text"],
                    selectbackground=COLORS["accent"], selectforeground=COLORS["bg"],
                    highlightthickness=0, relief="flat", borderwidth=0)
    sb = ttk.Scrollbar(list_box, orient="vertical", command=lb.yview)
    lb.config(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    lb.pack(side="left", fill="both", expand=True)
    col = tk.Frame(row, bg=COLORS["bg"])
    col.pack(side="left", fill="y", padx=(10, 0))
    btn_add = ttk.Button(col, text=tr("新建"), width=10)
    btn_del = ttk.Button(col, text=tr("删除"), width=10)
    for w in (btn_add, btn_del):
        w.pack(fill="x", pady=(0, 6))
    lbl_default = _label(b, "", dim=True)
    lbl_default.pack(fill="x")
    tk.Frame(b, bg=COLORS["border"], height=1).pack(fill="x", pady=(10, 12))

    # ---- 当前配置的详情: 短字段两列, 长字段占一整行 ----
    def two_col(left: str, right: str):
        r = tk.Frame(b, bg=COLORS["bg"])
        r.pack(fill="x", pady=(0, 8))
        a, c = tk.Frame(r, bg=COLORS["bg"]), tk.Frame(r, bg=COLORS["bg"])
        a.pack(side="left", fill="x", expand=True, padx=(0, 8))
        c.pack(side="left", fill="x", expand=True)
        _label(a, left).pack(fill="x")
        _label(c, right).pack(fill="x")
        return r, a, c

    _name_row, box, rbox = two_col(tr("名称"), tr("预设"))
    var_name = tk.StringVar()
    ttk.Entry(box, textvariable=var_name).pack(fill="x", pady=(2, 0))
    cli_enabled = ai_assist.cli_subscription_enabled()
    preset_keys = [k for k in ai_assist.PROVIDER_ORDER
                   if cli_enabled or k not in ai_assist.CLI_PROVIDERS]
    cb_preset = ttk.Combobox(rbox, state="readonly",
                             values=[_provider_label(k) for k in preset_keys])
    cb_preset.pack(fill="x", pady=(2, 0))

    url_box = tk.Frame(b, bg=COLORS["bg"])
    url_box.pack(fill="x", pady=(0, 8))
    _label(url_box, tr("Base URL")).pack(fill="x")
    var_url = tk.StringVar()
    ent_url = ttk.Entry(url_box, textvariable=var_url)
    ent_url.pack(fill="x", pady=(2, 0))

    model_row, box, rbox = two_col(tr("模型类型"), tr("接口协议"))
    cb_family = ttk.Combobox(box, state="readonly",
                             values=[tr(ai_assist.FAMILY_LABELS[f]) for f in ai_assist.FAMILIES])
    cb_family.pack(fill="x", pady=(2, 0))
    ent_proto = ttk.Combobox(rbox, state="readonly", values=ai_assist.PROTOCOLS)
    ent_proto.pack(fill="x", pady=(2, 0))

    _label(b, tr("型号")).pack(fill="x")
    mrow = tk.Frame(b, bg=COLORS["bg"])
    mrow.pack(fill="x", pady=(2, 8))
    cb_model = ttk.Combobox(mrow)
    cb_model.pack(side="left", fill="x", expand=True)
    btn_fetch = ttk.Button(mrow, text=tr("获取模型列表"))
    btn_fetch.pack(side="left", padx=(8, 0))

    effort_label = _label(b, tr("推理强度"))
    levels = dict(zip(("auto", "default", "minimal", "low", "medium", "high", "xhigh", "max"),
                      ("自动", "服务商默认", "极低", "低", "中", "高", "极高", "最高")))
    qualities = dict(zip(("auto", "economy", "standard", "high", "original"), ("自动", "节省", "标准", "高清", "原图")))
    effort_var = tk.StringVar(value="自动")
    effort_box = ttk.Combobox(b, textvariable=effort_var,
                              values=list(levels.values()), state="readonly")

    effort_label.pack(fill="x")
    effort_box.pack(fill="x", pady=(2, 4))
    _label(b, tr("图片质量")).pack(fill="x")
    quality_var = tk.StringVar(value="自动")
    quality_box = ttk.Combobox(b, textvariable=quality_var, state="readonly", values=list(qualities.values()))
    quality_box.pack(fill="x", pady=(2, 4))
    strict = tk.StringVar(value="off")
    ttk.Checkbutton(b, text=tr("课程严格模式（禁止推理降级）"), variable=strict,
                    onvalue="on", offvalue="off").pack(anchor="w")

    def diagnostics():
        from ai_assist.request_policy import recent
        win = tk.Toplevel(b)
        win.title(tr("模型请求诊断"))
        win.geometry("900x480")
        controls = ttk.Frame(win)
        controls.pack(fill="x")
        from tkinter.scrolledtext import ScrolledText
        log = ScrolledText(win, wrap="char", font=config.font("body"))
        log.pack(fill="both", expand=True)

        def refresh(clear=False):
            log.config(state="normal")
            log.delete("1.0", "end")
            log.insert("end", recent(clear))
            log.config(state="disabled")

        ttk.Button(controls, text=tr("刷新"), command=refresh).pack(side="left")
        ttk.Button(controls, text=tr("清空"), command=lambda: refresh(True)).pack(side="left")
        refresh()
        win.transient(b.winfo_toplevel())

    if config.dev_mode_enabled():
        ttk.Button(b, text=tr("模型请求诊断"), command=diagnostics).pack(anchor="w")
    key_box = tk.Frame(b, bg=COLORS["bg"])
    key_box.pack(fill="x")
    _label(key_box, tr("API Key")).pack(fill="x")
    var_key = tk.StringVar()
    ent_key = ttk.Entry(key_box, textvariable=var_key, show="•")
    ent_key.pack(fill="x", pady=(2, 2))
    var_show = tk.BooleanVar(value=False)
    ttk.Checkbutton(key_box, text=tr("显示 Key"), variable=var_show,
                    command=lambda: ent_key.config(show="" if var_show.get() else "•")
                    ).pack(anchor="w")
    note = _label(b, "", dim=True, small=True)
    note.pack(fill="x", pady=(8, 0))
    wrap_label(note, 20)

    def set_proto(value: str):
        ent_proto.set(value)
        ent_proto.config(state="readonly" if preset_key() == "custom" else "disabled")

    def preset_key() -> str:
        return preset_keys[max(0, cb_preset.current())]

    def family_of_ui() -> str:
        return state.get("family") or "other"

    def cli_fields(on: bool):
        """CLI 不使用 API Key；Base URL 保留显示，避免配置字段随预设消失。"""
        if on:
            url_box.pack(fill="x", pady=(0, 8), before=model_row)
            ent_url.config(state="disabled")
            key_box.pack_forget()
        else:
            url_box.pack(fill="x", pady=(0, 8), before=model_row)
            key_box.pack(fill="x", before=note)

    def list_ids() -> list:
        return [c["id"] for c in cfg.configs()]

    def refresh_list(select: str = ""):
        ids = list_ids()
        lb.delete(0, "end")
        for cid in ids:
            name = cfg.config_name(cid)
            if cid == cfg.provider:
                name += tr(" (默认)")
            lb.insert("end", name)
        state["cid"] = select or state["cid"] or (ids[0] if ids else "")
        if state["cid"] in ids:
            lb.selection_clear(0, "end")
            lb.selection_set(ids.index(state["cid"]))
            lb.see(ids.index(state["cid"]))
        lbl_default.config(text=tr("默认配置: {name} (聊天页未指定配置时使用)").format(name=cfg.config_name()))

    def store():
        """把界面上的值记回 cfg (内存), 切换配置 / 保存前调用."""
        cid = state["cid"]
        if not cid or state["loading"]:
            return
        name = var_name.get().strip()
        if name and name != cfg.config_name(cid):
            cfg.rename_config(cid, name)
        cfg.set_profile(cid, preset=preset_key(), base_url=var_url.get(), model=cb_model.get(),
                        api_key=var_key.get(), family=family_of_ui(), protocol=ent_proto.get(),
                        strict_course=strict.get(), effort=list(levels)[effort_box.current()], image_quality=list(qualities)[quality_box.current()])

    def load():
        cid = state["cid"]
        if not cid:
            return
        state["loading"] = True
        prof = cfg.profile(cid)
        preset = prof.get("provider") or "custom"
        state["family"] = prof.get("family") or "other"
        var_name.set(cfg.config_name(cid))
        cb_preset.current(preset_keys.index(preset) if preset in preset_keys else preset_keys.index("custom"))
        var_url.set(prof["base_url"])
        cb_model.config(values=ai_assist.models_for(prof))
        cb_model.set(prof["model"])
        effort_var.set(levels.get(prof.get("effort"), "自动"))
        quality_var.set(qualities.get(prof.get("image_quality"), "自动"))
        strict.set(prof.get("strict_course", "off"))
        cb_family.set(tr(ai_assist.FAMILY_LABELS[state["family"]]))
        cb_family.config(state="readonly" if preset == "custom" else "disabled")
        set_proto(prof["protocol"])
        ent_url.config(state="normal" if preset == "custom" else "readonly")
        if preset in ai_assist.CLI_PROVIDERS:
            current_model = prof.get("model") or tr("订阅模型")
            cb_model.config(values=ai_assist.models_for(prof))
            cb_model.set(current_model)
            ent_key.config(state="disabled")
            ent_url.config(state="disabled")
            btn_fetch.state(["!disabled"])
            cli_fields(True)
            note.config(text=tr("使用本机 {name} 的订阅登录状态；可选择或拉取可用模型（留作「订阅模型」则沿用 CLI 默认）。")
                        .format(name=_provider_label(preset)))
        else:
            ent_key.config(state="normal")
            btn_fetch.state(["!disabled"])
            cli_fields(False)
        var_key.set(prof["api_key"])
        if preset not in ai_assist.CLI_PROVIDERS:
            filled = "" if preset == "custom" else tr("已填入 {name} 的官方地址.").format(name=_provider_label(preset))
            note.config(text=(filled + "\n" if filled else "")
                        + tr("API Key 加密保存在本机,只会发给上面填的 Base URL."))
        state["loading"] = False

    def on_pick(_e=None):
        idx = lb.curselection()
        ids = list_ids()
        if not idx or idx[0] >= len(ids):
            return
        store()
        state["cid"] = ids[idx[0]]
        load()

    def on_preset(_e=None):
        k = preset_key()
        prof = ai_assist.default_profile(k)
        state["family"] = prof["family"]
        var_url.set(prof["base_url"])
        cb_family.set(tr(ai_assist.FAMILY_LABELS[state["family"]]))
        cb_family.config(state="readonly" if k == "custom" else "disabled")
        set_proto("cli" if k in ai_assist.CLI_PROVIDERS else ai_assist.FAMILY_PROTOCOL[state["family"]])
        cb_model.config(values=ai_assist.models_for(dict(prof, provider=k)))
        cb_model.set(prof["model"])
        effort_var.set(levels.get(prof.get("effort"), "自动"))
        quality_var.set(qualities.get(prof.get("image_quality"), "自动"))
        strict.set(prof.get("strict_course", "off"))
        ent_url.config(state="normal" if k == "custom" else "readonly")
        ent_key.config(state="disabled" if k in ai_assist.CLI_PROVIDERS else "normal")
        btn_fetch.state(["!disabled"])
        cli_fields(k in ai_assist.CLI_PROVIDERS)

    def on_family(_e=None):
        idx = cb_family.current()
        if idx < 0:
            return
        state["family"] = ai_assist.FAMILIES[idx]
        set_proto(ai_assist.FAMILY_PROTOCOL[state["family"]])

    def fetch():
        """向服务商或本机 CLI 取模型列表 (后台线程), 填进型号下拉框."""
        store()
        cid = state["cid"]
        prof = cfg.profile(cid)
        btn_fetch.config(state="disabled")
        res_q = queue.Queue()

        def work():
            try:
                res = ("ok", ai_assist.list_models(prof))
            except ai_assist.AIError as e:
                res = ("err", e.message)
            except Exception as e:      # noqa: BLE001
                res = ("err", type(e).__name__)
            res_q.put(res)

        def poll():
            if not dlg.winfo_exists():
                return
            try:
                res = res_q.get_nowait()
            except queue.Empty:
                try:
                    dlg.after(80, poll)
                except (tk.TclError, RuntimeError):
                    pass
                return
            done(res)

        def done(res):
            if not dlg.winfo_exists():
                return
            if btn_fetch.winfo_exists():
                btn_fetch.config(state="normal")
            if res[0] == "ok":
                if cb_model.winfo_exists():
                    cb_model.config(values=res[1])
                toast.success(tr("取到 {n} 个模型.").format(n=len(res[1])))
            else:
                toast.warn(tr(res[1]))
        threading.Thread(target=work, daemon=True).start()
        try:
            dlg.after(80, poll)
        except (tk.TclError, RuntimeError):
            pass

    def add():
        store()
        cid = cfg.add_config(tr("配置 {n}").format(n=len(cfg.order) + 1))
        if not cid:
            toast.info(tr("最多只能有 {n} 个配置.").format(n=ai_assist.MAX_CONFIGS))
            return
        refresh_list(cid)
        load()

    def remove():
        if not cfg.remove_config(state["cid"]):
            toast.info(tr("至少要留一个配置."))
            return
        state["cid"] = ""
        refresh_list()
        load()

    lb.bind("<<ListboxSelect>>", on_pick)
    cb_preset.bind("<<ComboboxSelected>>", on_preset)
    cb_family.bind("<<ComboboxSelected>>", on_family)
    btn_add.config(command=add)
    btn_del.config(command=remove)
    btn_fetch.config(command=fetch)
    state["cid"] = cfg.config_for("") if cfg.config_for("") else (list_ids()[0] if list_ids() else "")
    state["cid"] = state["cid"] if state["cid"] in list_ids() else (list_ids()[0] if list_ids() else "")
    refresh_list(state["cid"])
    load()

    from .model_fetch import auto_models
    def model_snapshot():
        store()
        prof = cfg.profile(state["cid"])
        if ai_assist.is_cli_profile(prof):
            sig = (state["cid"], prof.get("provider"), prof.get("command"), "cli")
            return sig, prof
        sig = (state["cid"], prof["base_url"], prof["api_key"], prof["protocol"])
        return sig, prof if prof["base_url"] and prof["api_key"] else None
    schedule_models = auto_models(dlg, model_snapshot, ai_assist.list_models,
                                 lambda models: cb_model.config(values=models))
    for var in (var_url, var_key):
        var.trace_add("write", schedule_models)
    for widget in (cb_preset, cb_family, ent_proto, lb):
        widget.bind("<<ComboboxSelected>>" if widget is not lb else "<<ListboxSelect>>", schedule_models, add="+")
    schedule_models()

    saved = {"ok": False}

    def save():
        store()
        cid = state["cid"]
        name = var_name.get().strip()
        if not name:
            toast.warn(tr("名称不能为空."))
            return
        if not cfg.rename_config(cid, name):
            toast.warn(tr("这个名称已经有了."))
            return
        if cfg.save():
            saved["ok"] = True
            toast.success(tr("已保存."))
            dlg.finish(True)
        else:
            toast.error(tr("保存失败,请检查应用数据目录的写入权限."))

    def show_usage_log():
        from ai_assist import usage_log
        ud = Modal(dlg, tr("AI 用量日志"), width=860, height=580)
        view_state = {"cat": "all", "window": "7d"}
        tabs = tk.Frame(ud.body, bg=COLORS["bg"])
        tabs.pack(fill="x", pady=(0, 8))
        tab_btns = {}
        win_btns = {}

        text_frame = tk.Frame(ud.body, bg=COLORS["bg"])
        text_frame.pack(fill="both", expand=True)
        box = tk.Text(text_frame, wrap="none", font=("Consolas", 9),
                      bg=COLORS["bg_card"], fg=COLORS["text"], relief="flat", borderwidth=1)
        sy = ttk.Scrollbar(text_frame, orient="vertical", command=box.yview)
        sx = ttk.Scrollbar(text_frame, orient="horizontal", command=box.xview)
        box.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sx.pack(side="bottom", fill="x")
        sy.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)

        def reload_text():
            cat = view_state["cat"]
            win = view_state["window"]
            for key, btn in tab_btns.items():
                btn.config(style="Accent.TButton" if key == cat else "TButton")
            for key, btn in win_btns.items():
                btn.config(style="Accent.TButton" if key == win else "TButton")
            box.config(state="normal")
            box.delete("1.0", "end")
            if win == "cycle":
                box.insert("1.0", usage_log.format_report(category=cat, cycle=True))
            elif win == "30d":
                box.insert("1.0", usage_log.format_report(days=30, category=cat))
            else:
                box.insert("1.0", usage_log.format_report(days=7, category=cat))
            box.config(state="disabled")

        def switch_cat(cat):
            view_state["cat"] = cat
            reload_text()

        def switch_win(win):
            view_state["window"] = win
            reload_text()

        for key, label in (("all", "总"), ("comm", "沟通"), ("course", "课程")):
            btn = ttk.Button(tabs, text=tr(label), width=8, command=lambda k=key: switch_cat(k))
            btn.pack(side="left", padx=(0, 6))
            tab_btns[key] = btn

        tk.Frame(tabs, bg=COLORS["border"], width=1).pack(side="left", fill="y", padx=8)
        for key, label in (("7d", "近 7 天"), ("30d", "近 30 天"), ("cycle", "当前周期")):
            btn = ttk.Button(tabs, text=tr(label), width=9, command=lambda k=key: switch_win(k))
            btn.pack(side="left", padx=(0, 6))
            win_btns[key] = btn

        def edit_cycle_settings():
            cur = usage_log.load_settings()
            sd = Modal(ud, tr("用量周期与预警设置"), width=420, height=340)
            mode_var = tk.StringVar(value=cur["cycle_mode"])
            mode_labels = {"days": "按天数滚动", "monthly": "按月重置日"}
            mode_cb = ttk.Combobox(sd.body, state="readonly", values=list(mode_labels.values()))
            mode_cb.current(0 if mode_var.get() == "days" else 1)
            _label(sd.body, tr("重置周期模式")).pack(fill="x", pady=(0, 2))
            mode_cb.pack(fill="x", pady=(0, 8))

            days_var = tk.StringVar(value=str(cur["cycle_days"]))
            rday_var = tk.StringVar(value=str(cur["reset_day"]))
            rhour_var = tk.StringVar(value=str(cur["reset_hour"]))
            budget_var = tk.StringVar(value=str(cur["daily_token_budget"]))
            large_var = tk.StringVar(value=str(cur["large_context_threshold"]))

            for lbl_txt, var in (
                ("周期天数（1-90）", days_var),
                ("每月重置日（1-28）", rday_var),
                ("重置小时（0-23）", rhour_var),
                ("每日软预算 tokens（0 关闭）", budget_var),
                ("大上下文预警阈值 tokens（0 关闭）", large_var),
            ):
                row_f = tk.Frame(sd.body, bg=COLORS["bg"])
                row_f.pack(fill="x", pady=3)
                _label(row_f, tr(lbl_txt)).pack(side="left")
                ttk.Entry(row_f, textvariable=var, width=12).pack(side="right")

            def save_cycle():
                try:
                    usage_log.save_settings({
                        "cycle_mode": "days" if mode_cb.current() == 0 else "monthly",
                        "cycle_days": int(days_var.get().strip() or 7),
                        "reset_day": int(rday_var.get().strip() or 1),
                        "reset_hour": int(rhour_var.get().strip() or 0),
                        "daily_token_budget": int(budget_var.get().strip() or 0),
                        "large_context_threshold": int(large_var.get().strip() or 0),
                    })
                except ValueError:
                    toast.warn(tr("请输入整数数值。"))
                    return
                sd.finish(True)
                reload_text()

            ttk.Button(sd.buttons, text=tr("保存"), style="Accent.TButton", command=save_cycle).pack(side="right")
            ttk.Button(sd.buttons, text=tr("取消"), command=sd.cancel).pack(side="right", padx=(0, 8))
            sd.wait()

        def open_dir():
            import os
            d = os.path.dirname(usage_log.log_path())
            os.makedirs(d, exist_ok=True)
            try:
                os.startfile(d)
            except OSError:
                pass

        def clear_log():
            usage_log.clear()
            reload_text()

        ttk.Button(ud.buttons, text=tr("刷新"), command=reload_text).pack(side="left")
        ttk.Button(ud.buttons, text=tr("周期与预警"), command=edit_cycle_settings).pack(side="left", padx=(6, 0))
        ttk.Button(ud.buttons, text=tr("打开目录"), command=open_dir).pack(side="left", padx=(6, 0))
        ttk.Button(ud.buttons, text=tr("清空"), command=clear_log).pack(side="left", padx=(6, 0))
        ttk.Button(ud.buttons, text=tr("关闭"), command=ud.cancel).pack(side="right")
        reload_text()
        ud.wait()

    ttk.Button(dlg.buttons, text=tr("用量日志"), command=show_usage_log).pack(side="left")
    ttk.Button(dlg.buttons, text=tr("保存"), style="Accent.TButton", command=save).pack(
        side="right")
    ttk.Button(dlg.buttons, text=tr("取消"), command=dlg.cancel).pack(side="right", padx=(0, 8))
    area.bind_children()          # 动态加进来的控件也要能滚
    area.scroll_to_top()

    # 第一次打开模型配置时先给出完整说明；之后仍可从右上角的帮助按钮打开。
    if not getattr(cfg, "model_help_seen", False):
        cfg.model_help_seen = True
        cfg.save()
        open_help(dlg)

    # 内容放得下就别留一大截空白: 按实际高度收一下窗口 (仍然不超过屏幕)
    dlg.update_idletasks()
    need = area.inner.winfo_reqheight() + dlg.buttons.winfo_reqheight() + 60
    h = int(min(max(420, need), height))
    if h < height:
        dlg._center(parent, 620, h)

    def fit_scrollbar():
        """放得下就不显示外层滚动条 (留着也滚不动, 看着像有两个滚动条)."""
        try:
            dlg.update_idletasks()
            if area.inner.winfo_reqheight() <= area.canvas.winfo_height():
                area.scroll.pack_forget()
        except tk.TclError:
            pass

    dlg.after(10, fit_scrollbar)
    dlg.wait()
    return saved["ok"]


def open_task_model_settings(parent, cfg: "ai_assist.AIConfig", role: str, title: str):
    """选择聊天主模型或某项任务使用的 AI 配置。"""
    dlg = Modal(parent, tr(title), width=440, height=190)
    options = cfg.configs()
    if role != "main":
        options = [{"id": "", "name": tr("跟随聊天模型")}] + options
    ids = [item["id"] for item in options]
    labels = [item["name"] for item in options]
    selected_id = cfg.config_for("") if role == "main" else cfg.task_assign.get(role, "")
    selected = tk.StringVar(value=labels[ids.index(selected_id)] if selected_id in ids else labels[0])
    _label(dlg.body, tr("模型配置")).pack(fill="x", pady=(0, 4))
    ttk.Combobox(dlg.body, textvariable=selected, values=labels, state="readonly").pack(fill="x")

    def save():
        index = labels.index(selected.get()) if selected.get() in labels else 0
        cid = ids[index]
        if role == "main":
            if cfg.set_active(cid):
                cfg.assign.clear()
        else:
            cfg.assign_task(role, cid)
        if cfg.save():
            dlg.finish(True)
        else:
            toast.error(tr("保存失败,请检查应用数据目录的写入权限."))

    ttk.Button(dlg.buttons, text=tr("保存"), style="Accent.TButton", command=save).pack(side="right")
    ttk.Button(dlg.buttons, text=tr("取消"), command=dlg.cancel).pack(side="right", padx=(0, 8))
    dlg.wait()


# ══════════════ AI 建议 ══════════════
def open_suggest(parent, cfg: "ai_assist.AIConfig", rules, mode: str, on_done=None):
    """mode: ai_assist.MODE_BLACKLIST / MODE_WHITELIST."""
    black = mode != ai_assist.MODE_WHITELIST
    prof = dict(cfg.profile())
    try:
        ai_assist.check_profile(prof)
    except ai_assist.AIError as e:
        toast.warn(tr(e.message) + " —— " + tr("请先配置聊天主模型."))
        return
    provider = cfg.config_name(cfg.provider)
    chosen_model = {"value": prof["model"]}
    target = f"{provider} · {prof['model']} · {_host(prof['base_url'])}"
    title = tr("AI 建议 · 黑名单") if black else tr("AI 建议 · 白名单")
    dlg = Modal(parent, title, width=640, height=600)
    target_var = tk.StringVar(value=tr("发送给: {t}").format(t=target))
    body = dlg.body
    ctx = {"apps": [], "domains": [], "text": "", "items": [], "edited": False}
    box = {"frame": None}

    def show(builder):
        if box["frame"] is not None:
            box["frame"].destroy()
        fr = tk.Frame(body, bg=COLORS["bg"])
        fr.pack(fill="both", expand=True)
        box["frame"] = fr
        for w in dlg.buttons.winfo_children():
            w.destroy()
        builder(fr)

    def btn(text, cmd, accent=False, left=False):
        ttk.Button(dlg.buttons, text=text, command=cmd,
                   style="Accent.TButton" if accent else "TButton").pack(
            side="left" if left else "right", padx=(0, 8) if not left else (0, 0))

    def poll(job, done):
        """线程里干活,界面线程轮询结果(tk 不允许在别的线程里碰控件)."""
        if job.get("cancelled") or not dlg.winfo_exists():
            return
        if job["done"]:
            if not job.get("cancelled"):
                done(job)
        else:
            dlg.after(120, lambda: poll(job, done))

    def run_in_thread(fn, done):
        job = {"done": False, "value": None, "error": None, "cancelled": False}
        box["job"] = job

        def work():
            try:
                job["value"] = fn()
            except Exception as e:                      # noqa: BLE001
                job["error"] = e
            job["done"] = True
        threading.Thread(target=work, daemon=True).start()
        poll(job, done)

    def cancel_wait():
        job = box.get("job")
        if job is not None:
            job["cancelled"] = True
        dlg.cancel()

    # ── ① 同意 ──
    var_apps = tk.BooleanVar(value=True)
    var_hist = tk.BooleanVar(value=True)
    var_days = tk.StringVar(value=str(_DAYS[1]))
    var_goal = tk.StringVar()
    var_model = tk.StringVar()

    def pick_model():
        """仅暂存本次建议请求使用的模型并实时刷新目标显示，不改写全局聊天主模型."""
        m = var_model.get().strip()
        if not m or m == chosen_model["value"]:
            return
        chosen_model["value"] = m
        cur_target = f"{provider} · {m} · {_host(prof['base_url'])}"
        target_var.set(tr("发送给: {t}").format(t=cur_target))

    def fetch_models(cb, btn_fetch=None):
        if btn_fetch is not None and btn_fetch.winfo_exists():
            btn_fetch.config(state="disabled", text=tr("获取中…"))
        req_prof = dict(prof, model=chosen_model["value"])
        res_q = queue.Queue()

        def work():
            try:
                res = ("ok", ai_assist.list_models(req_prof))
            except ai_assist.AIError as e:
                res = ("err", e.message)
            except Exception as e:      # noqa: BLE001
                res = ("err", type(e).__name__)
            res_q.put(res)

        def poll():
            if not dlg.winfo_exists():
                return
            try:
                res = res_q.get_nowait()
            except queue.Empty:
                try:
                    dlg.after(80, poll)
                except (tk.TclError, RuntimeError):
                    pass
                return
            finish(res)

        def finish(res):
            if not dlg.winfo_exists():
                return
            if btn_fetch is not None and btn_fetch.winfo_exists():
                btn_fetch.config(state="normal", text=tr("获取"))
            if res[0] == "ok":
                if cb.winfo_exists():
                    cb.config(values=res[1])
                toast.success(tr("取到 {n} 个模型.").format(n=len(res[1])))
            else:
                toast.warn(tr(res[1]))
        threading.Thread(target=work, daemon=True).start()
        try:
            dlg.after(80, poll)
        except (tk.TclError, RuntimeError):
            pass

    def step_consent(fr):
        _label(fr, tr("先说清楚会发生什么"), ).pack(fill="x")
        info = _label(
            fr,
            tr("· 只读取你勾选的内容,点「发送」后才联网.") + "\n" +
            tr("· 浏览器记录只取域名和访问次数.") + "\n" +
            tr("· 发送前可以在预览里删改.") + "\n" +
            tr("· 只发给下面这家服务商,本程序不保存.") + "\n" +
            (tr("· 模型只给候选条目,不给评价.") if black else
             tr("· 候选条目由你勾选后才加入名单.")),
            dim=True, small=True)
        info.pack(fill="x", pady=(4, 10))
        wrap_label(info, 20)
        _label(fr, "", textvariable=target_var).pack(fill="x", pady=(0, 4))
        mr = tk.Frame(fr, bg=COLORS["bg"])
        mr.pack(fill="x", pady=(0, 10))
        _label(mr, tr("模型")).pack(side="left", padx=(0, 6))
        var_model.set(chosen_model["value"])
        cbm = ttk.Combobox(mr, textvariable=var_model, values=ai_assist.models_for(prof), width=34)
        cbm.pack(side="left")
        cbm.bind("<<ComboboxSelected>>", lambda _e: pick_model())
        cbm.bind("<Return>", lambda _e: pick_model())
        cbm.bind("<FocusOut>", lambda _e: pick_model())
        btn_fetch = ttk.Button(mr, text=tr("获取"), width=8)
        btn_fetch.config(command=lambda: fetch_models(cbm, btn_fetch))
        btn_fetch.pack(side="left", padx=(6, 0))
        ttk.Checkbutton(fr, text=tr("已安装的应用(名称 + exe 名)"), variable=var_apps).pack(
            anchor="w")
        hr = tk.Frame(fr, bg=COLORS["bg"])
        hr.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(hr, text=tr("浏览器常访问的网站(仅域名与次数),回看"),
                        variable=var_hist).pack(side="left")
        ttk.Combobox(hr, width=5, state="readonly", textvariable=var_days,
                     values=[str(d) for d in _DAYS]).pack(side="left", padx=6)
        _label(hr, tr("天")).pack(side="left")
        _label(fr, tr("补充说明(可选,会随请求一起发送)")).pack(fill="x", pady=(14, 2))
        ttk.Entry(fr, textvariable=var_goal).pack(fill="x")
        btn(tr("采集并预览"), start_collect, accent=True)
        btn(tr("取消"), dlg.cancel)

    def start_collect():
        if not var_apps.get() and not var_hist.get():
            toast.info(tr("至少勾选一项."))
            return
        days = int(var_days.get() or 90)
        want_a, want_h = var_apps.get(), var_hist.get()

        def waiting(fr):
            _label(fr, tr("正在读取本机信息…")).pack(pady=40)
            btn(tr("取消"), cancel_wait)
        show(waiting)
        run_in_thread(lambda: context_collect.collect_context(
            want_apps=want_a, want_history=want_h, days=days), collected)

    def collected(job):
        if job["error"] is not None:
            toast.error(tr("读取失败."))
            show(step_consent)
            return
        res = job["value"]
        ctx.update(apps=res["apps"], domains=res["domains"], text=res["text"], edited=False)
        if not res["text"].strip():
            toast.info(tr("没有读到可用的内容."))
            show(step_consent)
            return
        show(step_preview)

    # ── ② 预览 ──
    def step_preview(fr):
        _label(fr, tr("将要发送的全部内容,可以直接编辑.")
               ).pack(fill="x")
        tf = tk.Frame(fr, bg=COLORS["bg"])
        tf.pack(fill="both", expand=True, pady=(6, 4))
        sb = ttk.Scrollbar(tf, orient="vertical")
        txt = tk.Text(tf, wrap="word", undo=True, font=config.font("small"),
                      yscrollcommand=sb.set,
                      highlightbackground=COLORS["border"], highlightthickness=1)
        sb.config(command=txt.yview)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        if not ctx["edited"]:                 # 第一次进来才装入采集结果;从「返回」回来保留用户的修改
            goal = var_goal.get().strip()
            ctx["text"] = ctx["text"] + (("\n\n" + tr("【补充说明】") + "\n" + goal) if goal else "")
            ctx["edited"] = True
        txt.insert("1.0", ctx["text"])
        box["txt"] = txt
        _label(fr, "", textvariable=target_var, dim=True, small=True).pack(fill="x")
        btn(tr("发送"), start_send, accent=True)
        btn(tr("返回"), back_to_consent)
        btn(tr("取消"), dlg.cancel)

    def grab_text():
        txt = box.get("txt")
        if txt is not None:
            ctx["text"] = txt.get("1.0", "end").strip()
        return ctx["text"]

    def back_to_consent():
        grab_text()
        show(step_consent)

    def start_send():
        text = grab_text()
        if not text:
            toast.info(tr("内容是空的,没有可发送的信息."))
            return
        if len(text) > ai_assist.MAX_CONTEXT_CHARS:
            toast.warn(tr("内容太长了,请删减到 {n} 字以内.").format(n=ai_assist.MAX_CONTEXT_CHARS))
            return

        def waiting(fr):
            _label(fr, tr("正在请求 {p}…").format(p=provider)).pack(pady=40)
            btn(tr("取消"), cancel_wait)
        show(waiting)
        selected_model = chosen_model["value"]
        send_prof = dict(prof, model=selected_model)
        # 清单以「最终要发送的文本」为准(用户可能删改过),而不是采集时的原始结果
        known_d, known_a = ai_assist.extract_known(text)
        run_in_thread(lambda: ai_assist.suggest(send_prof, mode, text, known_d, known_a),
                      received)

    def received(job):
        err = job["error"]
        if err is not None:
            msg = tr(err.message) if isinstance(err, ai_assist.AIError) else tr("请求失败.")
            toast.error(msg)
            show(step_preview)
            return
        res = job["value"]
        dkey, akey = (BLACK_DOMAINS, BLACK_APPS) if black else (WHITE_DOMAINS, WHITE_APPS)
        items = []
        for e in res["domains"]:
            items.append((dkey, e))
        for e in res["apps"]:
            items.append((akey, e))
        ctx["items"] = items
        show(step_result)

    # ── ③ 结果 ──
    def step_result(fr):
        items = ctx["items"]
        if not items:
            _label(fr, tr("模型没有给出可采纳的条目.")).pack(pady=30)
            btn(tr("返回修改"), lambda: show(step_preview), accent=True)
            btn(tr("关闭"), dlg.cancel)
            return
        _label(fr, tr("勾选要加入{name}的条目(默认全选):").format(
            name=tr("黑名单") if black else tr("白名单"))).pack(fill="x")
        lf = tk.Frame(fr, bg=COLORS["bg"])
        lf.pack(fill="both", expand=True, pady=(6, 4))
        sb = ttk.Scrollbar(lf, orient="vertical")
        lb = tk.Listbox(lf, selectmode="extended", activestyle="none", exportselection=False,
                        font=config.font("small"), yscrollcommand=sb.set)
        sb.config(command=lb.yview)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        for key, e in items:
            icon = "🖥" if key in (BLACK_APPS, WHITE_APPS) else "🌐"
            line = f"{icon}  {e['item']}"
            if not black:                      # 黑名单:只有条目本身,不显示任何说明
                if e["reason"]:
                    line += f"   —  {e['reason']}"
                if e["extra"]:
                    line += "   " + tr("(推荐,不在本机记录中)")
            lb.insert("end", line)
        lb.select_set(0, "end")
        hint = (tr("配置期内:立即生效.") if config.changes_instant()
                else tr("48 小时后生效."))
        _label(fr, hint, dim=True, small=True).pack(fill="x")

        def adopt():
            picked = list(lb.curselection())
            if not picked:
                toast.info(tr("没有选中任何条目."))
                return
            statuses = [rules.add(items[i][0], items[i][1]["item"])[0] for i in picked]
            if "staged" in statuses:
                toast.info(tr("已提交,48 小时后生效."))
            elif "applied" in statuses:
                toast.success(tr("已加入名单."))
            else:
                toast.info(tr("没有新增项(可能已在名单里)."))
            if on_done:
                on_done()
            dlg.finish(True)
        btn(tr("加入名单"), adopt, accent=True)
        btn(tr("全选"), lambda: lb.select_set(0, "end"), left=False)
        btn(tr("取消"), dlg.cancel)

    show(step_consent)
    dlg.wait()
