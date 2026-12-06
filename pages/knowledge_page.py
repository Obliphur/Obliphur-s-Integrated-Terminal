"""Desktop knowledge browser, reviewed editing/import and reusable citation dialog."""
import json
import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
import config
import toast
from config import COLORS
from i18n import tr
from knowledge import get_knowledge, select_vault
from knowledge.kb_ai import complete_card, import_previews
from knowledge.kb_auto_import import auto_generate, clear_auto_progress, load_auto_progress
from knowledge.kb_store import read_json
from .knowledge_web import _KNOWLEDGE_HTML
from .webview2_host import LocalWebServer, WebView2Host, is_webview2_available
from .widgets import Modal, ScrollArea, wrap_label

LABELS = {"title": "标题", "category": "分类", "topic": "主题", "aliases": "别名", "triggers": "触发特征",
          "parent_ids": "父结论 ID", "statement": "结论本体", "preconditions": "适用前提与禁区",
          "proof_sketch": "大题补证提示", "generality": "通用性", "examples": "典型例题", "body": "正文"}

GENERALITY_LABELS = {"universal": "通用", "explain_first": "解释后通用", "non_universal": "不通用"}
ACTION_LABELS = {"ADD_CARD": "新增技巧", "ADD_DERIVED": "新增衍生技巧", "UPDATE_CARD": "更新技巧", "MERGE_CARD": "合并技巧"}


def open_obsidian(path, data_dir=None):
    import external_software
    try:
        external_software.manager(data_dir or config.app_data_dir()).open_obsidian(path)
        return True
    except (OSError, ValueError) as error:
        toast.warn(str(error))
        return False


def modal(parent, title, width=680, height=650):
    root = parent.winfo_toplevel()
    return Modal(root, tr(title), width=min(config.scaled(width), root.winfo_screenwidth()-60),
                 height=min(config.scaled(height), root.winfo_screenheight()-100))


def show_trace(parent, card_id, kb=None, on_open=None, data_dir=None):
    kb = kb or get_knowledge()
    item = kb.resolve_trace(card_id)
    if not item:
        return
    dlg = modal(parent, "结论溯源")
    area = ScrollArea(dlg.body, bg=COLORS["bg"])
    area.pack(fill="both", expand=True)
    body = area.inner
    tk.Label(body, text=item["title"], bg=COLORS["bg"], fg=COLORS["text"], font=config.font("h2", bold=True)).pack(anchor="w")
    state = {"unfamiliar": "未用过", "learning": "刚接触", "familiar": "已熟悉"}[item["familiarity"]]
    tk.Label(body, text=tr(state), bg=COLORS["bg"], fg=COLORS["accent"], font=config.font("body")).pack(anchor="w")
    for key in ("statement", "preconditions", "proof_sketch"):
        tk.Label(body, text=tr(LABELS[key]), bg=COLORS["bg"], fg=COLORS["warn"] if key == "preconditions" else COLORS["text"], font=config.font("body", bold=True)).pack(anchor="w", pady=(12, 4))
        label = tk.Label(body, text=item[key], bg=COLORS["bg"], fg=COLORS["text"], justify="left", anchor="w", font=config.font("body"))
        label.pack(fill="x")
        wrap_label(label)
    for ancestor in item["lineage"]:
        ttk.Button(body, text="← " + ancestor["title"], command=lambda key=ancestor["card_id"]: show_trace(dlg, key, kb, on_open, data_dir)).pack(anchor="w", pady=3)
    children = [c for c in kb.cards.values() if card_id in c.get("parent_ids", [])]
    for child in children:
        ttk.Button(body, text="→ " + child["title"], command=lambda key=child["id"]: show_trace(dlg, key, kb, on_open, data_dir)).pack(anchor="w", pady=3)
    if item.get("file_path"):
        ttk.Button(dlg.buttons, text=tr("在 Obsidian 中打开"), command=lambda: open_obsidian(item["file_path"], data_dir)).pack(anchor="w", pady=3)
    if on_open:
        ttk.Button(dlg.buttons, text=tr("在 OIT 知识库打开"), command=lambda: (dlg.destroy(), on_open(card_id))).pack(anchor="w", pady=3)
    area.bind_children()


class KnowledgePage(tk.Frame):
    def __init__(self, master, data_dir, comm=None, show_page=None):
        super().__init__(master, bg=COLORS["bg"])
        self.data_dir, self.comm, self.show_page = data_dir, comm, show_page
        self.kb = get_knowledge(data_dir)
        self._kb_ctx_lock = threading.Lock()
        self._kb_sessions = {}
        self._kb_ctx_turns = 0
        self._kb_ctx_started = 0.0
        self._jobs = queue.Queue()
        self._poll_job = None
        self._active_bg = 0
        self._destroyed = False
        self._visible = False
        self._use_webview = is_webview2_available()
        self._tk_built = False
        self._wv_host: WebView2Host | None = None
        self._wv_loading: tk.Label | None = None
        self._web_server: LocalWebServer | None = None
        self._ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self._ui_poll_job = None
        self._wv_show_job = None
        self._web_tab = "tactical"
        self.lists = {}
        self.bind("<Destroy>", self._destroy, add="+")
        self.subject, self.category, self.query, self.sort = tk.StringVar(value=tr("全部")), tk.StringVar(value=tr("全部分类")), tk.StringVar(), tk.StringVar(value=tr("综合权重"))
        self.mode = tk.StringVar(value=self.kb.config.get("solver_mode", "exploration"))
        if self._use_webview:
            self._build_webview()
        else:
            self._build_tk()
            self.show()

    def _build_tk(self):
        self._tk_built = True
        tk.Label(self, text=tr("📚  知识库"), bg=COLORS["bg"], fg=COLORS["text"], font=config.font("h1", bold=True)).pack(anchor="w", padx=18, pady=12)
        tools = tk.Frame(self, bg=COLORS["bg"])
        tools.pack(fill="x", padx=16)
        for i, (label, fn) in enumerate((("在 Obsidian 中打开", lambda: open_obsidian(self.kb.root, self.data_dir)), ("新建卡片", self.new_card),
                                         ("导入笔记", self.import_notes), ("刷新索引", self.show), ("知识库帮助", self.help), ("知识库设置", self.settings))):
            ttk.Button(tools, text=tr(label), command=fn).grid(row=i//3, column=i%3, sticky="ew", padx=2, pady=3)
        for col in range(3):
            tools.columnconfigure(col, weight=1)
        mode_row = tk.Frame(self, bg=COLORS["bg"])
        mode_row.pack(fill="x", padx=18, pady=4)
        for value, label in (("exploration", "探索模式"), ("conservative", "保守模式")):
            ttk.Radiobutton(mode_row, text=tr(label), variable=self.mode, value=value,
                            command=lambda: self.kb.configure(solver_mode=self.mode.get())).pack(side="left", padx=(0, 12))
        filters = tk.Frame(self, bg=COLORS["bg"])
        filters.pack(fill="x", padx=18, pady=6)
        self.subject_box = ttk.Combobox(filters, textvariable=self.subject, state="readonly", width=8)
        self.subject_box.pack(side="left")
        self.subject_box.bind("<<ComboboxSelected>>", lambda _: (self.category.set(tr("全部分类")), self.show()))
        self.category_box = ttk.Combobox(filters, textvariable=self.category, state="readonly", width=11)
        self.category_box.pack(side="left", padx=(4, 0))
        self.category_box.bind("<<ComboboxSelected>>", lambda _: self.show())
        search_box = tk.Frame(filters, bg=COLORS["bg_card"], highlightbackground=COLORS["border"], highlightthickness=1)
        search_box.pack(side="left", fill="x", expand=True, padx=6)
        self.search_entry = tk.Entry(search_box, textvariable=self.query, bg=COLORS["bg_card"], fg=COLORS["text"],
                                     insertbackground=COLORS["text"], relief="flat", bd=0, font=config.font("body"))
        self.search_entry.pack(fill="x", expand=True, padx=6, pady=4)
        self.search_entry.bind("<Return>", lambda _: self.show())
        self.search_entry.bind("<Escape>", lambda _: (self.query.set(""), self.show()))
        ttk.Button(filters, text=tr("搜索"), command=self.show).pack(side="left")
        ttk.Button(filters, text=tr("清空"), command=lambda: (self.query.set(""), self.show())).pack(side="left", padx=(4, 0))
        self._search_job = None
        def _on_query_change(*_):
            if self._search_job:
                try:
                    self.after_cancel(self._search_job)
                except tk.TclError:
                    pass
            self._search_job = self.after(120, self.show)
        self.query.trace_add("write", _on_query_change)
        def _on_ctrl_f(_e=None):
            try:
                if self.winfo_exists() and self.winfo_ismapped():
                    self._focus_search()
            except tk.TclError:
                pass
        self.bind_all("<Control-f>", _on_ctrl_f, add="+")
        self.bind_all("<Control-F>", _on_ctrl_f, add="+")
        self.sort_box = ttk.Combobox(self, textvariable=self.sort, state="readonly", values=[tr(x) for x in ("综合权重", "频次", "最近使用", "层级视图")])
        self.sort_box.pack(fill="x", padx=18, pady=3)
        self.sort_box.bind("<<ComboboxSelected>>", lambda _: self.show())
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=8)
        self.lists = {}
        for key, label in (("tactical", "技巧库"), ("conceptual", "概念库"), ("reminder", "提醒库"), ("proposals", "待审提案")):
            frame = tk.Frame(self.tabs, bg=COLORS["bg"])
            self.tabs.add(frame, text=tr(label))
            if key == "conceptual":
                note = tk.Label(frame, text=tr("概念性笔记仅供阅读与复习，AI 解题不会读取，也无权重排序"), bg=COLORS["bg"], fg=COLORS["text_dim"], justify="left", font=config.font("body"))
                note.pack(fill="x", pady=6)
                wrap_label(note)
            elif key == "reminder":
                note = tk.Label(frame, text=tr("提醒库记录踩过的坑与易错检查点；解题命中时 AI 会顺带提醒，并随提醒次数自动拉长间隔（置顶可始终提醒）"), bg=COLORS["bg"], fg=COLORS["text_dim"], justify="left", font=config.font("body"))
                note.pack(fill="x", pady=6)
                wrap_label(note)
            tree = ttk.Treeview(frame, columns=("info",), show="tree headings", selectmode="extended")
            tree.heading("#0", text=tr("标题"))
            tree.heading("info", text=tr("学科 / 统计"))
            tree.column("#0", width=240, minwidth=100)
            tree.column("info", width=155, minwidth=100)
            scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
            scroll.pack(side="right", fill="y")
            tree.configure(yscrollcommand=scroll.set)
            tree.pack(fill="both", expand=True)
            tree.bind("<Double-1>", lambda e, k=key: self.open_selected(k))
            tree.bind("<Return>", lambda e, k=key: self.open_selected(k))
            tree.bind("<Control-a>", lambda e, k=key: (self.select_all(k), "break")[1])
            tree.bind("<Control-A>", lambda e, k=key: (self.select_all(k), "break")[1])
            tree.bind("<Delete>", lambda e, k=key: self.delete_selected(k))
            self.lists[key] = tree
        footer = tk.Frame(self, bg=COLORS["bg"])
        footer.pack(fill="x", padx=18, pady=(0, 10))
        batch_row = tk.Frame(footer, bg=COLORS["bg"])
        batch_row.pack(fill="x", pady=(0, 6))
        ttk.Button(batch_row, text=tr("全选"), command=self.select_all).pack(side="left")
        ttk.Button(batch_row, text=tr("全不选"), command=self.clear_selection).pack(side="left", padx=(6, 0))
        self.batch_approve_btn = ttk.Button(batch_row, text=tr("批量批准"), style="Accent.TButton", command=self.approve_selected)
        self.batch_delete_btn = ttk.Button(batch_row, text=tr("批量删除"), command=self.delete_selected)
        self.batch_delete_btn.pack(side="left", padx=(6, 0))
        item_row = tk.Frame(footer, bg=COLORS["bg"])
        item_row.pack(fill="x")
        ttk.Button(item_row, text=tr("查看所选卡片或提案"), command=lambda: self.open_selected(self.active_tab())).pack(side="left")
        ttk.Button(item_row, text=tr("管理所选卡片"), command=lambda: self.details(self.active_tab())).pack(side="left", padx=(8, 0))
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self._sync_footer())
        self._sync_footer()

    # ---- WebView2 原生内嵌层 ----

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _KNOWLEDGE_HTML.replace("__TOKEN__", json.dumps(tok)),
            get_state=lambda: self._call_on_ui(self._build_web_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_web_action(body)),
            thread_name="oit-kb-web",
        )
        self._schedule_ui_poll()
        self._wv_host = WebView2Host(
            self,
            bg=COLORS["bg"],
            on_ready=self._on_webview_ready,
            on_error=self._fallback_to_tk,
        )
        self._wv_host.pack(fill="both", expand=True)
        self._wv_loading = tk.Label(
            self,
            text=tr("正在加载知识库…"),
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=config.font("body"),
        )
        self._wv_loading.place(relx=0.5, rely=0.5, anchor="center")

    def _start_webview_after_show(self):
        self._wv_show_job = None
        if self._destroyed or not self._visible or not self._use_webview:
            return
        if self._wv_host is None or self._web_server is None:
            return
        url = self._web_server.start()
        self._wv_host.lift()
        self._wv_host.start(url)
        self._wv_host.set_visible(True)
        self.after(120, self._sync_webview_visible)
        self._web_server.notify("update")

    def _on_webview_ready(self):
        if self._wv_loading is not None:
            try:
                self._wv_loading.place_forget()
            except tk.TclError:
                pass
        if self._wv_host is not None:
            self._wv_host.set_visible(self._visible)
            if self._visible:
                self.after_idle(self._sync_webview_visible)
                self.after(200, self._sync_webview_visible)

    def _sync_webview_visible(self):
        if self._destroyed or not self._use_webview or self._wv_host is None:
            return
        self._wv_host.sync_bounds()
        self._wv_host.set_visible(self._visible)
        if self._visible:
            self._wv_host.notify_parent_moved()

    def _fallback_to_tk(self, _reason: str = ""):
        if self._destroyed or not self._use_webview:
            return
        self._use_webview = False
        if self._wv_host is not None:
            try:
                self._wv_host.close()
                self._wv_host.destroy()
            except Exception:
                pass
            self._wv_host = None
        if self._wv_loading is not None:
            try:
                self._wv_loading.destroy()
            except Exception:
                pass
            self._wv_loading = None
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass
            self._web_server = None
        if not self._tk_built:
            self._build_tk()
        self.show()

    def _schedule_ui_poll(self):
        if self._destroyed or not self._use_webview:
            return
        self._drain_ui_queue()
        try:
            delay = 50 if getattr(self, "_visible", False) else 300
            self._ui_poll_job = self.after(delay, self._schedule_ui_poll)
        except tk.TclError:
            self._ui_poll_job = None

    def _drain_ui_queue(self):
        while not self._destroyed:
            try:
                fn, done, box = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                box["val"] = fn()
            except Exception as exc:
                box["err"] = exc
            finally:
                done.set()

    def _call_on_ui(self, fn):
        if self._destroyed:
            return {"ok": False, "error": "closed"}
        if threading.current_thread() is threading.main_thread():
            return fn()
        done = threading.Event()
        box: dict = {}
        self._ui_queue.put((fn, done, box))
        try:
            self.after(0, self._drain_ui_queue)
        except (tk.TclError, RuntimeError):
            pass
        if not done.wait(timeout=10.0):
            return {"ok": False, "error": "timeout"}
        if "err" in box:
            raise box["err"]
        return box.get("val")

    def _collect_filtered_items(self):
        self.kb.refresh()
        self.mode.set(self.kb.config.get("solver_mode", "exploration"))
        subjects_vals = [tr("全部"), *[tr(v) for v in self.kb.subjects.values()]]
        domain = next((k for k, v in self.kb.subjects.items() if tr(v) == self.subject.get()), None)
        cat_values = [tr("全部分类"), *self.kb.categories(domain)]
        selected_cat = self.category.get().strip()
        if selected_cat not in cat_values:
            selected_cat = tr("全部分类")
            self.category.set(selected_cat)
        active_cat = "" if selected_cat == tr("全部分类") else selected_cat
        query = self.query.get().strip()
        stats = read_json(self.kb.internal / "stats.json")
        concepts = self.kb.conceptual_cards()
        reminders = self.kb.reminder_cards()
        cards = list(self.kb.cards.values())
        if query:
            ranked_ids = [hit["card_id"] for d in ([domain] if domain else self.kb.subjects)
                          for hit in self.kb.search_tactical(d, query, 20) if hit.get("card_id") in self.kb.cards]
            seen = set()
            matched = []
            for cid in ranked_ids:
                if cid not in seen:
                    seen.add(cid)
                    matched.append(self.kb.cards[cid])
            for card in cards:
                if card["id"] not in seen and self._card_matches(card, query):
                    seen.add(card["id"])
                    matched.append(card)
            cards = matched
        mode = self.sort.get()
        if mode == tr("频次"):
            cards.sort(key=lambda c: -stats.get(c["id"], {}).get("freq", 0))
        elif mode == tr("最近使用"):
            cards.sort(key=lambda c: stats.get(c["id"], {}).get("last_used", ""), reverse=True)
        elif mode == tr("层级视图"):
            from knowledge.kb_rank import depth
            cards.sort(key=lambda c: (depth(self.kb.cards, c["id"]), c.get("title", "")))
        elif not query:
            cards.sort(key=lambda c: (-stats.get(c["id"], {}).get("weight", 1), c.get("title", "")))

        items_by_tab = {}
        counts = {}
        proposals_all = self.kb.proposals()
        for key, entries in (("tactical", cards), ("conceptual", concepts), ("reminder", reminders), ("proposals", proposals_all)):
            out = []
            for card in entries:
                if domain and card.get("subject") != domain:
                    continue
                card_cat = str(card.get("category") or (card.get("proposed_card") or {}).get("category") or "").strip()
                if active_cat and card_cat != active_cat:
                    continue
                if key != "tactical" and query and not self._card_matches(card, query):
                    continue
                ident = card.get("pr_id") or card["id"]
                info = tr(self.kb.subjects.get(card.get("subject"), card.get("subject", "")))
                if card_cat:
                    info += f"·{card_cat}"
                st = stats.get(ident, {})
                title = card.get("title", "")
                if key == "tactical":
                    info += f"  ×{st.get('freq', 0)}  w={st.get('weight', 1):.2f}"
                    title = ("★ " if st.get("user_pinned") else "") + title
                    if mode == tr("层级视图"):
                        title = "  " * min(len(self.kb.ancestor_ids(ident)), 8) + title
                elif key == "reminder":
                    info += f"  ×{st.get('shown', 0)}  w={st.get('weight', 1):.2f}"
                    title = ("★ " if st.get("user_pinned") else "") + title
                elif key == "proposals":
                    info += "  " + card["action"] + f" ×{card['squash_count']}"
                out.append({"id": ident, "title": title, "info": info})
            items_by_tab[key] = out
            counts[key] = len(out)
        return subjects_vals, cat_values, query, counts, len(proposals_all), items_by_tab

    def _build_web_state(self) -> dict:
        subjects_vals, cat_values, query, counts, total_proposals, items_by_tab = self._collect_filtered_items()
        tabs = [
            {"key": "tactical", "label": tr("技巧库") + (f" ({counts['tactical']})" if query else "")},
            {"key": "conceptual", "label": tr("概念库") + (f" ({counts['conceptual']})" if query else "")},
            {"key": "reminder", "label": tr("提醒库") + (f" ({counts['reminder']})" if query else "")},
            {"key": "proposals", "label": tr("待审提案") + f" ({counts['proposals'] if query else total_proposals})"},
        ]
        return {
            "colors": {
                "bg": COLORS.get("bg", "#0f131b"),
                "bg_card": COLORS.get("bg_card", "#171c28"),
                "border": COLORS.get("border", "#2a3346"),
                "text": COLORS.get("text", "#e6edf7"),
                "text_dim": COLORS.get("text_dim", "#8b97ad"),
                "accent": COLORS.get("accent", "#67d5f7"),
                "accent_hover": COLORS.get("accent_hover", "#8be0fa"),
                "accent_fill": COLORS.get("accent_fill", COLORS.get("accent", "#2563eb")),
                "on_accent_fill": COLORS.get("on_accent_fill", COLORS.get("on_accent", "#ffffff")),
            },
            "labels": {
                "title": tr("📚  知识库"),
                "exploration": tr("探索模式"),
                "conservative": tr("保守模式"),
                "open_obsidian": tr("在 Obsidian 中打开"),
                "new_card": tr("新建卡片"),
                "import_notes": tr("导入笔记"),
                "refresh": tr("刷新索引"),
                "help": tr("知识库帮助"),
                "settings": tr("知识库设置"),
                "search": tr("搜索"),
                "clear": tr("清空"),
                "select_all": tr("全选"),
                "clear_sel": tr("全不选"),
                "batch_approve": tr("批量批准"),
                "batch_delete": tr("批量删除"),
                "batch_reject": tr("批量拒绝"),
                "open_selected": tr("查看所选卡片或提案"),
                "manage_selected": tr("管理所选卡片"),
                "empty": tr("暂无条目"),
            },
            "mode": self.mode.get(),
            "subjects": subjects_vals,
            "subject": self.subject.get(),
            "categories": cat_values,
            "category": self.category.get(),
            "sorts": [tr(x) for x in ("综合权重", "频次", "最近使用", "层级视图")],
            "sort": self.sort.get(),
            "query": self.query.get(),
            "active_tab": self._web_tab,
            "tabs": tabs,
            "tab_notes": {
                "conceptual": tr("概念性笔记仅供阅读与复习，AI 解题不会读取，也无权重排序"),
                "reminder": tr("提醒库记录踩过的坑与易错检查点；解题命中时 AI 会顺带提醒，并随提醒次数自动拉长间隔（置顶可始终提醒）"),
            },
            "items": items_by_tab,
        }

    def _handle_web_action(self, body: dict) -> dict:
        atype = str(body.get("type") or "")
        if atype == "set_mode":
            m = str(body.get("mode") or "exploration")
            self.mode.set(m)
            self.kb.configure(solver_mode=m)
            return {"ok": True, "state": self._build_web_state()}
        if atype == "set_subject":
            self.subject.set(str(body.get("value") or tr("全部")))
            self.category.set(tr("全部分类"))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "set_category":
            self.category.set(str(body.get("value") or tr("全部分类")))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "set_sort":
            self.sort.set(str(body.get("value") or tr("综合权重")))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "set_query":
            self.query.set(str(body.get("value") or ""))
            return {"ok": True, "state": self._build_web_state()}
        if atype == "set_tab":
            t = str(body.get("tab") or "tactical")
            if t in ("tactical", "conceptual", "reminder", "proposals"):
                self._web_tab = t
            return {"ok": True}
        if atype == "refresh":
            return {"ok": True, "state": self._build_web_state()}
        if atype == "open_obsidian":
            self.after(0, lambda: open_obsidian(self.kb.root, self.data_dir))
            return {"ok": True}
        if atype == "new_card":
            self.after(0, self.new_card)
            return {"ok": True}
        if atype == "import_notes":
            self.after(0, self.import_notes)
            return {"ok": True}
        if atype == "help":
            self.after(0, self.help)
            return {"ok": True}
        if atype == "settings":
            self.after(0, self.settings)
            return {"ok": True}
        if atype == "open_item":
            kind = str(body.get("kind") or self._web_tab)
            ident = str(body.get("id") or "")
            if ident:
                self.after(0, lambda k=kind, i=ident: self._open_item_by_id(k, i))
            return {"ok": True}
        if atype == "details_item":
            kind = str(body.get("kind") or self._web_tab)
            ident = str(body.get("id") or "")
            if ident:
                self.after(0, lambda k=kind, i=ident: self._details_by_id(k, i))
            return {"ok": True}
        if atype == "approve_selected":
            ids = [str(x) for x in (body.get("ids") or []) if x]
            self.after(0, lambda xs=ids: self._approve_ids(xs))
            return {"ok": True}
        if atype == "delete_selected":
            kind = str(body.get("kind") or self._web_tab)
            ids = [str(x) for x in (body.get("ids") or []) if x]
            self.after(0, lambda k=kind, xs=ids: self._delete_ids(k, xs))
            return {"ok": True}
        return {"ok": False, "error": f"unknown_action:{atype}"}

    def _approve_ids(self, selected: list[str]):
        if not selected:
            return
        merged, errors = 0, 0
        for pr_id in selected:
            try:
                self.kb.merge(pr_id, maintainer=True)
                merged += 1
            except (ValueError, OSError):
                errors += 1
        self.show()
        if errors:
            toast.warn(tr("已批准 {ok} 项，失败 {err} 项。", ok=merged, err=errors))

    def _delete_ids(self, kind: str, selected: list[str]):
        if not selected:
            return
        if kind == "proposals":
            if not messagebox.askyesno(tr("批量拒绝提案"), tr("确定拒绝选中的 {n} 项提案吗？", n=len(selected)), parent=self):
                return
            for pr_id in selected:
                self.kb.reject(pr_id, maintainer=True)
        else:
            if not messagebox.askyesno(tr("批量删除卡片"), tr("确定删除选中的 {n} 张卡片吗？", n=len(selected)), parent=self):
                return
            for card_id in selected:
                self.kb.delete_card(card_id, maintainer=True)
        self.show()

    def _open_item_by_id(self, kind: str, key: str):
        if kind == "proposals":
            return self.review(key)
        card = KnowledgePage._find_card(self, kind, key)
        if not card:
            return self.show()
        if card.get("file_path") and open_obsidian(card["file_path"], self.data_dir):
            return
        self._details_by_id(kind, key)

    def _details_by_id(self, kind: str, key: str):
        if kind == "proposals":
            return self.review(key)
        card = KnowledgePage._find_card(self, kind, key)
        if not card:
            return self.show()
        self._open_details_modal(kind, key, card)

    def _destroy(self, event):
        if event.widget is self:
            self._destroyed = True
            self._visible = False
            for attr in ("_poll_job", "_search_job", "_wv_show_job", "_ui_poll_job"):
                job = getattr(self, attr, None)
                if job is not None:
                    try:
                        self.after_cancel(job)
                    except tk.TclError:
                        pass
                    setattr(self, attr, None)
            if self._wv_host is not None:
                try:
                    self._wv_host.close()
                except Exception:
                    pass
            if self._web_server is not None:
                try:
                    self._web_server.stop()
                except Exception:
                    pass
            self.reset_ai_context()

    def _ensure_ctx_state(self):
        if not hasattr(self, "_kb_ctx_lock"):
            self._kb_ctx_lock = threading.Lock()
            self._kb_sessions = {}
            self._kb_ctx_turns = 0
            self._kb_ctx_started = 0.0

    def reset_ai_context(self):
        """清理知识库生成卡片模型的临时上下文会话，防止上下文过长。"""
        self._ensure_ctx_state()
        with self._kb_ctx_lock:
            self._kb_sessions.clear()
            self._kb_ctx_turns = 0
            self._kb_ctx_started = 0.0

    def _poll(self):
        self._poll_job = None
        while not self._jobs.empty():
            fn, value, error = self._jobs.get_nowait()
            if error:
                toast.warn(str(error))
                if callable(fn):
                    try:
                        fn(None)
                    except (ValueError, OSError, tk.TclError):
                        pass
            else:
                try:
                    fn(value)
                except (ValueError, OSError, tk.TclError) as err:
                    toast.warn(tr(str(err)))
        if not self._jobs.empty() or getattr(self, "_active_bg", 0) > 0:
            self._poll_job = self.after(100, self._poll)

    def _ensure_poll(self):
        if self._poll_job is not None:
            return
        try:
            self._poll_job = self.after(0, self._poll)
        except tk.TclError:
            self._poll_job = None

    def background(self, work, done, on_error=None):
        self._active_bg = getattr(self, "_active_bg", 0) + 1
        self._ensure_poll()
        def finish_ok(val):
            self._active_bg = max(0, getattr(self, "_active_bg", 1) - 1)
            done(val)
        def finish_err(_):
            self._active_bg = max(0, getattr(self, "_active_bg", 1) - 1)
            if callable(on_error):
                on_error()
        def run():
            try:
                self._jobs.put((finish_ok, work(), None))
            except Exception as error:
                self._jobs.put((finish_err, None, error))
        threading.Thread(target=run, daemon=True).start()

    def call_ai(self, prompt, *, image=None, timeout=90):
        if not self.comm:
            raise ValueError(tr("请先配置 AI 模型"))
        # Independent invocation: editing notes never contaminates solver session history.
        import ai_assist
        from ai_assist.ai_subagent import invoke
        KnowledgePage._ensure_ctx_state(self)
        now_t = time.monotonic()
        with self._kb_ctx_lock:
            if (self._kb_ctx_turns >= config.KB_AI_CONTEXT_MAX_TURNS
                    or (self._kb_ctx_started and now_t - self._kb_ctx_started >= config.KB_AI_CONTEXT_MAX_AGE)):
                self._kb_sessions.clear()
                self._kb_ctx_turns = 0
                self._kb_ctx_started = 0.0
            if not self._kb_ctx_started:
                self._kb_ctx_started = now_t
            self._kb_ctx_turns += 1
        profile = dict(self.comm.ai.task_profile("subject", fallback=self.comm.ai.config_for(self.comm.persona_name())))
        if ai_assist.is_cli_profile(profile):
            profile["_session_store"] = self._kb_sessions
            profile["_session_key"] = f"kb:{profile.get('config_id') or 'subject'}"
        try:
            return invoke(profile, "subject", prompt, image=image, max_tokens=2400, temperature=.1, timeout=timeout, chat=self.comm.chat_fn)
        except Exception:
            with self._kb_ctx_lock:
                self._kb_sessions.clear()
                self._kb_ctx_turns = 0
                self._kb_ctx_started = 0.0
            raise

    def active_tab(self):
        return list(self.lists)[self.tabs.index("current")]

    def _sync_footer(self):
        if not hasattr(self, "batch_approve_btn"):
            return
        is_proposals = self.active_tab() == "proposals"
        self.batch_delete_btn.configure(text=tr("批量拒绝") if is_proposals else tr("批量删除"))
        if is_proposals:
            if not self.batch_approve_btn.winfo_ismapped():
                self.batch_approve_btn.pack(side="left", padx=(6, 0), before=self.batch_delete_btn)
        elif self.batch_approve_btn.winfo_ismapped():
            self.batch_approve_btn.pack_forget()

    def _all_tree_items(self, tree, parent=""):
        items = []
        for item in tree.get_children(parent):
            items.append(item)
            items.extend(self._all_tree_items(tree, item))
        return items

    def select_all(self, kind=None):
        tree = self.lists[kind or self.active_tab()]
        items = self._all_tree_items(tree)
        if items:
            tree.selection_set(items)

    def clear_selection(self, kind=None):
        tree = self.lists[kind or self.active_tab()]
        current = tree.selection()
        if current:
            tree.selection_remove(current)

    def approve_selected(self):
        selected = list(self.lists["proposals"].selection())
        if not selected:
            return
        merged, errors = 0, 0
        for pr_id in selected:
            try:
                self.kb.merge(pr_id, maintainer=True)
                merged += 1
            except (ValueError, OSError):
                errors += 1
        self.show()
        if errors:
            toast.warn(tr("已批准 {ok} 项，失败 {err} 项。", ok=merged, err=errors))

    def delete_selected(self, kind=None):
        kind = kind or self.active_tab()
        selected = list(self.lists[kind].selection())
        if not selected:
            return
        if kind == "proposals":
            if not messagebox.askyesno(tr("批量拒绝提案"), tr("确定拒绝选中的 {n} 项提案吗？", n=len(selected)), parent=self):
                return
            for pr_id in selected:
                self.kb.reject(pr_id, maintainer=True)
        else:
            if not messagebox.askyesno(tr("批量删除卡片"), tr("确定删除选中的 {n} 张卡片吗？", n=len(selected)), parent=self):
                return
            for card_id in selected:
                self.kb.delete_card(card_id, maintainer=True)
        self.show()

    def _focus_search(self):
        if hasattr(self, "search_entry") and self.search_entry.winfo_exists():
            self.search_entry.focus_set()
            self.search_entry.selection_range(0, "end")

    @staticmethod
    def _card_matches(card, query):
        terms = [t.casefold() for t in str(query or "").split() if t.strip()]
        if not terms:
            return True
        bag = []
        def collect(obj):
            if not isinstance(obj, dict):
                return
            for key in ("title", "category", "topic", "body", "summary", "statement", "preconditions", "proof_sketch", "aliases", "triggers", "examples"):
                val = obj.get(key)
                if isinstance(val, list):
                    bag.extend(str(x) for x in val)
                elif val:
                    bag.append(str(val))
        collect(card)
        if isinstance(card.get("proposed_card"), dict):
            collect(card["proposed_card"])
        haystack = "\n".join(bag).casefold()
        return all(term in haystack for term in terms)

    def show(self):
        if self._destroyed:
            return
        self._visible = True
        self._search_job = None
        if self._use_webview:
            if self._wv_show_job is not None:
                try:
                    self.after_cancel(self._wv_show_job)
                except tk.TclError:
                    pass
            self._wv_show_job = self.after(60, self._start_webview_after_show)
            if self._web_server is not None:
                self._web_server.notify("update")
            return
        if not self._tk_built:
            return
        self.kb.refresh()
        if hasattr(self, "mode"):
            self.mode.set(self.kb.config.get("solver_mode", "exploration"))
        self.subject_box.configure(values=[tr("全部"), *[tr(v) for v in self.kb.subjects.values()]])
        domain = next((k for k, v in self.kb.subjects.items() if tr(v) == self.subject.get()), None)
        cat_values = [tr("全部分类"), *self.kb.categories(domain)]
        self.category_box.configure(values=cat_values)
        selected_cat = self.category.get().strip()
        if selected_cat not in cat_values:
            selected_cat = tr("全部分类")
            self.category.set(selected_cat)
        active_cat = "" if selected_cat == tr("全部分类") else selected_cat
        query = self.query.get().strip()
        stats = read_json(self.kb.internal / "stats.json")
        concepts = self.kb.conceptual_cards()
        reminders = self.kb.reminder_cards()
        cards = list(self.kb.cards.values())
        if query:
            ranked_ids = [hit["card_id"] for d in ([domain] if domain else self.kb.subjects)
                          for hit in self.kb.search_tactical(d, query, 20) if hit.get("card_id") in self.kb.cards]
            seen = set()
            matched = []
            for cid in ranked_ids:
                if cid not in seen:
                    seen.add(cid)
                    matched.append(self.kb.cards[cid])
            for card in cards:
                if card["id"] not in seen and self._card_matches(card, query):
                    seen.add(card["id"])
                    matched.append(card)
            cards = matched
        mode = self.sort.get()
        if mode == tr("频次"):
            cards.sort(key=lambda c: -stats.get(c["id"], {}).get("freq", 0))
        elif mode == tr("最近使用"):
            cards.sort(key=lambda c: stats.get(c["id"], {}).get("last_used", ""), reverse=True)
        elif mode == tr("层级视图"):
            from knowledge.kb_rank import depth
            cards.sort(key=lambda c: (depth(self.kb.cards, c["id"]), c.get("title", "")))
        elif not query:
            cards.sort(key=lambda c: (-stats.get(c["id"], {}).get("weight", 1), c.get("title", "")))
        counts = {}
        for key, entries in (("tactical", cards), ("conceptual", concepts), ("reminder", reminders), ("proposals", self.kb.proposals())):
            tree = self.lists[key]
            selected = tree.selection()
            tree.delete(*tree.get_children())
            shown_count = 0
            for card in entries:
                if domain and card.get("subject") != domain:
                    continue
                card_cat = str(card.get("category") or (card.get("proposed_card") or {}).get("category") or "").strip()
                if active_cat and card_cat != active_cat:
                    continue
                if key != "tactical" and query and not self._card_matches(card, query):
                    continue
                ident = card.get("pr_id") or card["id"]
                info = tr(self.kb.subjects.get(card.get("subject"), card.get("subject", "")))
                if card_cat:
                    info += f"·{card_cat}"
                st = stats.get(ident, {})
                title = card.get("title", "")
                if key == "tactical":
                    info += f"  ×{st.get('freq', 0)}  w={st.get('weight', 1):.2f}"
                    title = ("★ " if st.get("user_pinned") else "") + title
                    if mode == tr("层级视图"):
                        title = "  " * min(len(self.kb.ancestor_ids(ident)), 8) + title
                elif key == "reminder":
                    info += f"  ×{st.get('shown', 0)}  w={st.get('weight', 1):.2f}"
                    title = ("★ " if st.get("user_pinned") else "") + title
                elif key == "proposals":
                    info += "  " + card["action"] + f" ×{card['squash_count']}"
                tree.insert("", "end", iid=ident, text=title, values=(info,))
                shown_count += 1
            counts[key] = shown_count
            if selected and tree.exists(selected[0]):
                tree.selection_set(selected[0])
        if query:
            self.tabs.tab(0, text=tr("技巧库") + f" ({counts.get('tactical', 0)})")
            self.tabs.tab(1, text=tr("概念库") + f" ({counts.get('conceptual', 0)})")
            self.tabs.tab(2, text=tr("提醒库") + f" ({counts.get('reminder', 0)})")
            self.tabs.tab(3, text=tr("待审提案") + f" ({counts.get('proposals', 0)})")
        else:
            self.tabs.tab(0, text=tr("技巧库"))
            self.tabs.tab(1, text=tr("概念库"))
            self.tabs.tab(2, text=tr("提醒库"))
            self.tabs.tab(3, text=tr("待审提案") + f" ({len(self.kb.proposals())})")

    def hide(self):
        self._visible = False
        if self._wv_show_job is not None:
            try:
                self.after_cancel(self._wv_show_job)
            except tk.TclError:
                pass
            self._wv_show_job = None
        if self._wv_host is not None:
            self._wv_host.set_visible(False)

    def open_card(self, card_id):
        if self.show_page:
            self.show_page("knowledge")
        self._web_tab = "tactical"
        self.query.set("")
        self.subject.set(tr("全部"))
        if self._use_webview:
            self.show()
            card = self.kb.cards.get(card_id)
            if card:
                self._open_details_modal("tactical", card_id, card)
            return
        self.tabs.select(0)
        self.show()
        if self.lists["tactical"].exists(card_id):
            self.lists["tactical"].selection_set(card_id)
            self.lists["tactical"].see(card_id)
            self.details("tactical")

    def _find_card(self, kind, key):
        if kind == "tactical":
            return self.kb.cards.get(key)
        if kind == "reminder":
            return next((c for c in self.kb.reminder_cards() if c["id"] == key), None)
        return next((c for c in self.kb.conceptual_cards() if c["id"] == key), None)

    def open_selected(self, kind):
        """已保存卡片优先直接跳转到 Obsidian 查看渲染后的公式与排版；待审提案仍在 OIT 内审核。"""
        selected = self.lists[kind].selection()
        if not selected:
            return
        key = selected[0]
        if kind == "proposals":
            return self.review(key)
        card = KnowledgePage._find_card(self, kind, key)
        if not card:
            return self.show()
        if card.get("file_path") and open_obsidian(card["file_path"], self.data_dir):
            return
        self.details(kind)

    def details(self, kind):
        selected = self.lists[kind].selection()
        if not selected:
            return
        key = selected[0]
        if kind == "proposals":
            return self.review(key)
        card = KnowledgePage._find_card(self, kind, key)
        if not card:
            return self.show()
        self._open_details_modal(kind, key, card)

    def _open_details_modal(self, kind, key, card):
        dlg = modal(self, "卡片详情")
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        if kind == "reminder":
            st = read_json(self.kb.internal / "stats.json").get(key, {})
            from knowledge.kb_rank import reminder_cooldown_days
            cd = reminder_cooldown_days(st.get("shown", 0), st.get("weight", 1.0), bool(st.get("user_pinned")))
            tk.Label(area.inner, text=tr("已提醒 {n} 次 · 当前冷却 {d:.1f} 天", n=st.get("shown", 0), d=cd),
                     bg=COLORS["bg"], fg=COLORS["accent"], font=config.font("body", bold=True)).pack(anchor="w", pady=(0, 6))
        else:
            tk.Label(area.inner, text=tr("通用性") + ": " + tr(GENERALITY_LABELS.get(card.get("generality", "explain_first"), "解释后通用")),
                     bg=COLORS["bg"], fg=COLORS["accent"], font=config.font("body", bold=True)).pack(anchor="w", pady=(0, 6))
        preview = tk.Text(area.inner, wrap="word", height=22, bg=COLORS["bg_card"], fg=COLORS["text"], font=config.font("body"))
        preview.pack(fill="both", expand=True)
        preview.insert("end", card["title"] + "\n\n" + card["body"])
        preview.tag_configure("warning", foreground=COLORS["warn"])
        start = preview.search("## 适用前提与禁区", "1.0", stopindex="end")
        if start:
            end = preview.search("\n## ", start + "+1line", stopindex="end") or "end"
            preview.tag_add("warning", start, end)
        preview.configure(state="disabled")
        actions = tk.Frame(area.inner, bg=COLORS["bg"])
        actions.pack(fill="x", pady=8)
        for label, fn in (("在 Obsidian 中打开", lambda: open_obsidian(card["file_path"], self.data_dir)),
                          ("编辑卡片", lambda: self.edit(card)), ("删除卡片", lambda: self.delete(card, dlg))):
            ttk.Button(actions, text=tr(label), command=fn).pack(anchor="w", pady=2)
        if kind == "tactical":
            for label, fn in (("置顶 / 取消置顶", lambda: self.pin(key)), ("调整权重", lambda: self.weight(key))):
                ttk.Button(actions, text=tr(label), command=fn).pack(anchor="w", pady=2)
        elif kind == "reminder":
            for label, fn in (("置顶 / 取消置顶", lambda: self.pin(key)), ("调整权重", lambda: self.weight(key)),
                              ("重置提醒频率", lambda: (self.kb.set_stats(key, reset_reminder=True), dlg.destroy(), self.show()))):
                ttk.Button(actions, text=tr(label), command=fn).pack(anchor="w", pady=2)
        else:
            ttk.Button(actions, text=tr("AI 补齐"), command=lambda: self.edit(card, complete=True)).pack(anchor="w", pady=2)
        area.bind_children()

    def pin(self, key):
        pinned = read_json(self.kb.internal / "stats.json").get(key, {}).get("user_pinned", False)
        self.kb.set_stats(key, pinned=not pinned)
        self.show()

    def weight(self, key):
        value = simpledialog.askfloat(tr("调整权重"), tr("权重（0.3–3.0）"), parent=self, minvalue=.3, maxvalue=3)
        if value is not None:
            self.kb.set_stats(key, weight=value)
            self.show()

    def delete(self, card, dlg):
        if messagebox.askyesno(tr("删除卡片"), card["title"], parent=dlg):
            self.kb.delete_card(card["id"], maintainer=True)
            dlg.destroy()
            self.show()

    def new_card(self):
        self.edit({"kind": "tactical", "subject": "math", "title": ""})

    def edit(self, card, complete=False, on_save=None):
        dlg = modal(self, "编辑卡片", height=730)
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        fields, image = {}, {"data": None}
        kind_labels = {"tactical": "技巧性", "conceptual": "概念性", "reminder": "提醒性"}
        kind = tk.StringVar(value=tr(kind_labels.get(card.get("kind"), "技巧性")))
        subject = tk.StringVar(value=tr(self.kb.subjects.get(card.get("subject"), "数学")))
        for var, values in ((kind, [tr("技巧性"), tr("概念性"), tr("提醒性")]), (subject, [tr(v) for v in self.kb.subjects.values()])):
            ttk.Combobox(area.inner, textvariable=var, values=values, state="readonly").pack(fill="x", pady=3)
        generality = tk.StringVar(value=tr(GENERALITY_LABELS.get(card.get("generality", "explain_first"), "解释后通用")))
        for key, label in LABELS.items():
            if key == "generality":
                tk.Label(area.inner, text=tr(label), bg=COLORS["bg"], fg=COLORS["text"], font=config.font("body")).pack(anchor="w", pady=(6, 2))
                ttk.Combobox(area.inner, textvariable=generality,
                             values=[tr(GENERALITY_LABELS[x]) for x in ("universal", "explain_first", "non_universal")],
                             state="readonly").pack(fill="x")
                continue
            tk.Label(area.inner, text=tr(label), bg=COLORS["bg"], fg=COLORS["text"], font=config.font("body")).pack(anchor="w", pady=(6, 2))
            widget = tk.Text(area.inner, height=2 if key in ("title", "topic", "aliases", "parent_ids") else 4, wrap="word", font=config.font("body"), bg=COLORS["bg_card"], fg=COLORS["text"])
            widget.pack(fill="x")
            value = card.get(key, "")
            widget.insert("1.0", "\n".join(value) if isinstance(value, list) else str(value))
            fields[key] = widget
        def value():
            resolved_kind = next((k for k, v in kind_labels.items() if tr(v) == kind.get()), "tactical")
            result = {**card, "kind": resolved_kind,
                      "subject": next(k for k, v in self.kb.subjects.items() if tr(v) == subject.get())}
            result["generality"] = next(k for k, v in GENERALITY_LABELS.items() if tr(v) == generality.get())
            for key, widget in fields.items():
                text = widget.get("1.0", "end-1c")
                result[key] = [x.strip() for x in text.splitlines() if x.strip()] if key in ("aliases", "triggers", "parent_ids") else text
            # Tactical structured fields update existing body, preserving custom sections.
            return result
        def save():
            try:
                item = value()
                if on_save:
                    on_save(item)
                else:
                    self.kb.save_card(item, maintainer=True)
                dlg.destroy()
                self.show()
            except (ValueError, OSError, PermissionError) as error:
                toast.warn(tr(str(error)))
        def choose_image():
            path = filedialog.askopenfilename(parent=dlg, filetypes=[(tr("图片"), "*.png *.jpg *.jpeg *.webp *.gif")])
            if path:
                load_image(path)
        def load_image(path):
            import ai_assist
            if Path(path).stat().st_size > ai_assist.OCR_MAX_BYTES:
                toast.warn(tr("图片太大了 (最大 4.5 MB)"))
                return
            data = Path(path).read_bytes()
            if ai_assist.image_mime(data):
                image["data"] = data
                image_label.configure(text=Path(path).name)
        def paste(_event=None):
            import avatar as avatar_mod
            import tempstore
            paths = avatar_mod.clipboard_paths()
            path = next((p for p in paths if Path(p).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".gif")), None)
            if not path:
                fd, path = tempstore.mkstemp("misc", prefix="kb-paste-", suffix=".png")
                os.close(fd)
                os.unlink(path)
                if not avatar_mod.clipboard_image(path):
                    return None
            load_image(path)
            return "break"
        def fill():
            item, data = value(), image["data"]
            kb = self.kb
            ai_button.state(["disabled"])
            def done(result):
                if not dlg.winfo_exists():
                    return
                for key, widget in fields.items():
                    if key in result:
                        widget.delete("1.0", "end")
                        widget.insert("1.0", "\n".join(result[key]) if isinstance(result[key], list) else str(result[key]))
                ai_button.state(["!disabled"])
            def work():
                try:
                    return complete_card(kb, self.call_ai, item, data)
                except Exception:
                    self._jobs.put((lambda _: ai_button.state(["!disabled"]) if dlg.winfo_exists() else None, None, None))
                    raise
            self.background(work, done)
        actions = tk.Frame(area.inner, bg=COLORS["bg"])
        actions.pack(fill="x", pady=8)
        image_label = tk.Label(actions, text="", bg=COLORS["bg"], fg=COLORS["text_dim"])
        image_label.pack(anchor="w")
        ttk.Button(actions, text=tr("选择图片"), command=choose_image).pack(anchor="w", pady=2)
        ai_button = ttk.Button(actions, text=tr("AI 补齐 / 图片识别"), command=fill)
        ai_button.pack(anchor="w", pady=2)
        ttk.Button(actions, text=tr("确认保存"), command=save).pack(anchor="e", pady=2)
        for widget in fields.values():
            widget.bind("<<Paste>>", paste)
        area.bind_children()
        if complete:
            fill()

    def review(self, key):
        pr = self.kb._proposal(key)
        if not pr:
            return
        dlg = modal(self, "审核提案", width=700, height=640)
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        body = area.inner
        old = self.kb.cards.get(pr.get("target_card_id") or "") or {}
        proposed = pr.get("proposed_card") or {}

        # 顶部标题与元信息卡片
        header = tk.Frame(body, bg=COLORS["bg_card"], highlightbackground=COLORS["border"], highlightthickness=1)
        header.pack(fill="x", pady=(0, 10))
        title_lbl = tk.Label(header, text=pr.get("title") or proposed.get("title") or "",
                             bg=COLORS["bg_card"], fg=COLORS["text"], font=config.font("h2", bold=True),
                             anchor="w", justify="left")
        title_lbl.pack(fill="x", padx=14, pady=(12, 4))
        wrap_label(title_lbl, 28)

        action_text = tr(ACTION_LABELS.get(pr.get("action", ""), pr.get("action", "")))
        subject_text = tr(self.kb.subjects.get(pr.get("subject", ""), pr.get("subject", "")))
        gen_key = proposed.get("generality", old.get("generality", "explain_first"))
        gen_text = tr(GENERALITY_LABELS.get(gen_key, "解释后通用"))
        meta_parts = [action_text, subject_text, f"{tr('通用性')}: {gen_text}"]
        if proposed.get("category"):
            meta_parts.append(str(proposed["category"]))
        if proposed.get("topic"):
            meta_parts.append(str(proposed["topic"]))
        if pr.get("count", 1) > 1:
            meta_parts.append(f"×{pr['count']}")
        meta_lbl = tk.Label(header, text="  ·  ".join(p for p in meta_parts if p),
                            bg=COLORS["bg_card"], fg=COLORS["accent"], font=config.font("small"),
                            anchor="w", justify="left")
        meta_lbl.pack(fill="x", padx=14, pady=(0, 10))
        wrap_label(meta_lbl, 28)

        def fmt_field(value):
            if isinstance(value, list):
                items = [str(v).strip() for v in value if str(v).strip()]
                return "\n".join(f"• {item}" for item in items)
            return str(value or "").strip()

        def add_section(parent_box, label_text, new_text, old_text="", *, warn=False):
            card_box = tk.Frame(parent_box, bg=COLORS["bg_card"], highlightbackground=COLORS["border"], highlightthickness=1)
            card_box.pack(fill="x", pady=(0, 8))
            tk.Label(card_box, text=label_text, bg=COLORS["bg_card"],
                     fg=COLORS["warn"] if warn else COLORS["accent"],
                     font=config.font("body", bold=True), anchor="w").pack(fill="x", padx=14, pady=(10, 4))
            if old and old_text and old_text != new_text:
                old_lbl = tk.Label(card_box, text=tr("原内容") + ":\n" + old_text, bg=COLORS["bg_card"],
                                   fg=COLORS["warn"], font=config.font("small"), anchor="w", justify="left")
                old_lbl.pack(fill="x", padx=14, pady=(0, 6))
                wrap_label(old_lbl, 28)
            content_fg = COLORS["success"] if (old and old_text != new_text) else COLORS["text"]
            val_lbl = tk.Label(card_box, text=new_text or tr("（空）"), bg=COLORS["bg_card"],
                               fg=content_fg, font=config.font("body"), anchor="w", justify="left")
            val_lbl.pack(fill="x", padx=14, pady=(0, 10))
            wrap_label(val_lbl, 28)

        raw_summary = str(pr.get("summary") or "").strip()
        is_legacy_source = raw_summary.startswith("自动生成导入:")
        plain_summary = "" if is_legacy_source else raw_summary

        detail_box = tk.Frame(body, bg=COLORS["bg"])
        has_details = False
        for field in ("statement", "preconditions", "proof_sketch", "triggers", "examples", "aliases"):
            new_text = fmt_field(proposed.get(field, ""))
            old_text = fmt_field(old.get(field, "")) if old else ""
            if not new_text and not old_text:
                continue
            has_details = True
            add_section(detail_box, tr(LABELS[field]), new_text, old_text, warn=(field == "preconditions"))

        if plain_summary:
            add_section(body, tr("提案说明"), plain_summary)
            if has_details:
                shown = {"open": False}
                toggle_btn = ttk.Button(body, text=tr("展开卡片原文"))
                def toggle_details():
                    shown["open"] = not shown["open"]
                    if shown["open"]:
                        detail_box.pack(fill="x", after=toggle_btn, pady=(6, 0))
                        toggle_btn.configure(text=tr("收起卡片原文"))
                    else:
                        detail_box.pack_forget()
                        toggle_btn.configure(text=tr("展开卡片原文"))
                    area.bind_children()
                toggle_btn.configure(command=toggle_details)
                toggle_btn.pack(anchor="w", pady=(0, 8))
        elif has_details:
            detail_box.pack(fill="x")

        notes = []
        if is_legacy_source:
            notes.append(raw_summary)
        for ev in pr.get("evidence") or []:
            if isinstance(ev, dict):
                line = " · ".join(str(v).strip() for v in ev.values() if str(v).strip())
                if line:
                    notes.append(line)
            elif str(ev).strip():
                notes.append(str(ev).strip())
        if notes:
            foot = tk.Label(body, text=tr("来源与依据") + "\n" + "\n".join(notes),
                            bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("small"),
                            anchor="w", justify="left")
            foot.pack(fill="x", padx=4, pady=(4, 6))
            wrap_label(foot, 12)

        def apply(edits=None):
            try:
                self.kb.merge(key, maintainer=True, edits=edits)
                dlg.destroy()
                self.show()
            except (ValueError, OSError) as error:
                toast.warn(tr(str(error)))
        def reject():
            self.kb.reject(key, maintainer=True)
            dlg.destroy()
            self.show()

        ttk.Button(dlg.buttons, text=tr("合入主库"), style="Accent.TButton", command=apply).pack(side="right", padx=(6, 0))
        ttk.Button(dlg.buttons, text=tr("编辑后合入"),
                   command=lambda: self.edit({**proposed, "title": pr["title"], "kind": "tactical", "subject": pr["subject"]}, on_save=apply)).pack(side="right", padx=(6, 0))
        ttk.Button(dlg.buttons, text=tr("拒绝提案"), command=reject).pack(side="left")
        area.bind_children()

    def import_notes(self):
        dlg = modal(self, "导入笔记", height=350)
        ttk.Button(dlg.body, text=tr("帮助"), command=lambda: self.help(dlg)).pack(anchor="e")
        def choose(folder=False):
            paths = [filedialog.askdirectory(parent=dlg)] if folder else filedialog.askopenfilenames(parent=dlg, filetypes=[(tr("笔记"), "*.md *.txt")])
            paths = [p for p in paths if p]
            if paths:
                dlg.destroy()
                kb = self.kb
                self.background(lambda: import_previews(kb, self.call_ai, paths), self.import_preview)
        ttk.Button(dlg.body, text=tr("选择文件"), command=choose).pack(fill="x", pady=6)
        ttk.Button(dlg.body, text=tr("选择文件夹"), command=lambda: choose(True)).pack(fill="x", pady=6)
        saved = load_auto_progress(self.kb)
        auto_label = tr("自动生成（继续上次进度）") if saved else tr("自动生成")
        ttk.Button(dlg.body, text=auto_label, command=lambda: (dlg.destroy(), self.auto_import())).pack(fill="x", pady=6)

    def help(self, parent=None):
        dlg = modal(parent or self, "知识库帮助", height=560)
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        text = "\n\n".join(tr(part) for part in (
            "知识库用于保存可复用的数学、物理和化学知识。技巧性卡片会参与解题检索，概念性卡片只用于阅读和复习；提醒库记录踩过的坑与易错检查点，解题命中时 AI 会顺带提醒，并随提醒次数动态拉长冷却间隔（置顶可始终提醒，也可手动调权重或重置频率）。",
            "探索模式 / 保守模式：探索模式下，若库外的二级结论能简化解题步骤，AI 会主动使用并给出可核验的完整证明，随后尝试提交为待审提案供你决定是否收录；保守模式下，AI 绝不使用个人技巧库里没有的二级结论，库内无适用技巧时只用定义、基础定理与通法逐步推导，也不会提交新增技巧提案。",
            "通用性：通用表示可用于任何题目；解释后通用表示写过程时需要先解释或证明；不通用表示不能直接用于需要书写过程的题目。解题时 OIT 会先判断题型，再筛选卡片。",
            "思路参考：开启后，不通用技巧可以作为思路、方向或检查角度参考，但最终过程必须改用其他通用方法完整书写；关闭时不通用技巧不会用于需要过程的题目。",
            "导入笔记用于人工选择文件并预览。自动生成会扫描你选择的文件夹和文件类型，图像会合并为一种类型；同一目录下名称明显配套的文本和图片会一起交给 AI。只有识别为知识内容且与现有卡片、待审提案都不重复的内容才会创建：概念卡直接保存，技巧卡进入待审提案。文件内容只作为资料处理，不会执行其中的指令。",
            "快捷操作：在列表中按住 Ctrl 点击可多选，按住 Shift 可连续区间选择，也可使用 Ctrl+A 全选、Ctrl+F 聚焦搜索框、Delete 批量删除或拒绝，方便快速批准或清理卡片。"))
        label = tk.Label(area.inner, text=text, bg=COLORS["bg"], fg=COLORS["text"], justify="left", anchor="w", wraplength=620, font=config.font("body"))
        label.pack(fill="x")
        ttk.Button(dlg.buttons, text=tr("关闭"), command=dlg.cancel).pack(side="right")
        area.bind_children()

    def auto_import(self):
        dlg = modal(self, "自动生成", height=540)
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        saved = load_auto_progress(self.kb)
        folder = tk.StringVar(value=saved["root"] if saved else "")
        row = tk.Frame(area.inner, bg=COLORS["bg"])
        row.pack(fill="x", pady=4)
        ttk.Entry(row, textvariable=folder).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text=tr("选择文件夹"), command=lambda: folder.set(filedialog.askdirectory(parent=dlg) or folder.get())).pack(side="left", padx=5)
        tk.Label(area.inner, text=tr("选择要扫描的文件类型"), bg=COLORS["bg"], fg=COLORS["text"], font=config.font("body", bold=True)).pack(anchor="w", pady=(12, 4))
        choices = [("image", "图像（合并为一种类型）"), ("txt", "txt"), ("md", "md"), ("json", "json"), ("anki", "Anki 卡片（.apkg）")]
        saved_types = set(saved["file_types"]) if saved else None
        selected = {key: tk.BooleanVar(value=(key in saved_types if saved_types is not None else True)) for key, _ in choices}
        for key, label in choices:
            ttk.Checkbutton(area.inner, text=tr(label), variable=selected[key]).pack(anchor="w", pady=2)
        note = tk.Label(area.inner, text=tr("自动生成只扫描选定文件夹；技巧卡会进入待审提案，重复卡片会跳过，进度会实时保存。"), bg=COLORS["bg"], fg=COLORS["text_dim"], justify="left", anchor="w", font=config.font("body"))
        note.pack(fill="x", pady=12)
        wrap_label(note)
        progress_row = tk.Frame(area.inner, bg=COLORS["bg"])
        progress_row.pack(fill="x", pady=(0, 6))
        def _saved_counts(rec):
            if not rec:
                return 0, 0
            tf, df = int(rec.get("total_files", 0)), int(rec.get("done_files", 0))
            tg, dg = int(rec.get("total_groups", 0)), len(rec.get("done_groups") or ())
            if tg > tf:
                return min(dg, tg), tg
            return min(df, tf), tf

        init_done, init_raw_total = _saved_counts(saved)
        init_total = max(1, init_raw_total)
        progress_bar = ttk.Progressbar(progress_row, mode="determinate", maximum=init_total, value=init_done)
        progress_bar.pack(side="left", fill="x", expand=True)
        progress_text = tk.Label(progress_row, text=(f"{init_done}/{init_raw_total}" if saved else "0/0"), bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font("small"), width=12, anchor="e")
        progress_text.pack(side="left", padx=(8, 0))
        init_status = ""
        if saved:
            rep = saved["report"]
            unit = tr("组") if int(saved.get("total_groups", 0)) > int(saved.get("total_files", 0)) else tr("个文件")
            init_status = tr("检测到上次未完成的进度：已完成 {done}/{total} {unit}（已创建 {created} 张概念卡，{proposals} 个技巧提案），可直接继续。",
                             done=init_done, total=init_raw_total, unit=unit, created=rep.get("created", 0), proposals=rep.get("proposals", 0))
        status = tk.Label(area.inner, text=init_status, bg=COLORS["bg"], fg=COLORS["text_dim"], justify="left", anchor="w", font=config.font("body"))
        status.pack(fill="x")
        wrap_label(status)
        running_cancel = {"event": None}
        def update_progress(pair):
            if not dlg.winfo_exists():
                return
            done_n, total_n = pair
            progress_bar.configure(maximum=max(1, total_n), value=min(done_n, max(1, total_n)))
            progress_text.configure(text=f"{done_n}/{total_n}")
            if running_cancel.get("event") is not None and not running_cancel["event"].is_set():
                status.configure(text=tr("正在扫描并生成卡片… ({done}/{total})", done=done_n, total=total_n))
        def start(resume=True):
            root = folder.get().strip()
            types = [key for key, _ in choices if selected[key].get()]
            if not root or not types:
                toast.warn(tr("请选择文件夹和至少一种文件类型"))
                return
            if not Path(root).is_dir():
                toast.warn(tr("请选择一个现有文件夹"))
                return
            if not resume:
                clear_auto_progress(self.kb)
            ev = threading.Event()
            running_cancel["event"] = ev
            start_button.state(["disabled"])
            reset_button.state(["disabled"])
            pause_button.state(["!disabled"])
            if not resume:
                progress_bar.configure(maximum=1, value=0)
                progress_text.configure(text="0/0")
            status.configure(text=tr("正在扫描并生成卡片…"))
            def on_prog(done_n, total_n):
                self._jobs.put((update_progress, (done_n, total_n), None))
            def on_err():
                running_cancel["event"] = None
                if dlg.winfo_exists():
                    status.configure(text=tr("自动生成失败，请检查所选文件夹或模型配置。"))
                    start_button.state(["!disabled"])
                    pause_button.state(["disabled"])
                    if load_auto_progress(self.kb):
                        reset_button.state(["!disabled"])
            self.background(lambda: auto_generate(self.kb, self.call_ai, root, types, on_progress=on_prog, resume=resume, cancel_event=ev), done, on_error=on_err)
        def pause():
            ev = running_cancel.get("event")
            if ev is not None:
                ev.set()
                pause_button.state(["disabled"])
                status.configure(text=tr("正在保存当前进度并暂停…"))
        def clear_saved():
            clear_auto_progress(self.kb)
            progress_bar.configure(maximum=1, value=0)
            progress_text.configure(text="0/0")
            status.configure(text=tr("已清除上次进度。"))
            start_button.configure(text=tr("开始自动生成"))
            reset_button.state(["disabled"])
        def done(report):
            running_cancel["event"] = None
            if not dlg.winfo_exists():
                self.show()
                return
            files_n = int(report.get("files", 0))
            groups_n = int(report.get("groups", 0))
            total_n = groups_n if groups_n > files_n else files_n
            if report.get("paused"):
                cur = load_auto_progress(self.kb)
                done_cur, total_cur = _saved_counts(cur)
                if cur:
                    unit = tr("组") if int(cur.get("total_groups", 0)) > int(cur.get("total_files", 0)) else tr("个文件")
                    progress_bar.configure(maximum=max(1, total_cur), value=done_cur)
                    progress_text.configure(text=f"{done_cur}/{total_cur}")
                    summary = tr("已暂停并保存进度：已完成 {done}/{total} {unit}（创建 {created} 张概念卡，生成 {proposals} 个技巧提案），下次打开可继续。",
                                 done=done_cur, total=total_cur, unit=unit,
                                 created=report.get("created", 0), proposals=report.get("proposals", 0))
                else:
                    summary = tr("已暂停并保存进度：已创建 {created} 张概念卡，生成 {proposals} 个技巧提案，下次打开可继续。",
                                 created=report.get("created", 0), proposals=report.get("proposals", 0))
                status.configure(text=summary)
                start_button.configure(text=tr("继续生成"))
                start_button.state(["!disabled"])
                reset_button.state(["!disabled"])
                pause_button.state(["disabled"])
                self.show()
                return
            progress_bar.configure(maximum=max(1, total_n), value=total_n)
            progress_text.configure(text=f"{total_n}/{total_n}")
            summary = tr("自动生成完成：扫描 {files} 个文件，处理 {groups} 组，创建 {created} 张概念卡，生成 {proposals} 个技巧提案，跳过重复 {duplicates} 项，忽略 {ignored} 组，失败 {errors} 组。", **report)
            if report.get("errors") and report.get("last_error"):
                summary += "\n" + str(report["last_error"])
            status.configure(text=summary)
            start_button.configure(text=tr("开始自动生成"))
            start_button.state(["!disabled"])
            reset_button.state(["disabled"])
            pause_button.state(["disabled"])
            self.show()
        def on_close():
            ev = running_cancel.get("event")
            if ev is not None:
                ev.set()
            dlg.cancel()
        dlg.protocol("WM_DELETE_WINDOW", on_close)
        start_button = ttk.Button(dlg.buttons, text=tr("继续生成") if saved else tr("开始自动生成"), command=lambda: start(resume=True))
        start_button.pack(side="right")
        pause_button = ttk.Button(dlg.buttons, text=tr("暂停保存"), command=pause)
        pause_button.state(["disabled"])
        pause_button.pack(side="right", padx=(0, 8))
        reset_button = ttk.Button(dlg.buttons, text=tr("清除进度"), command=clear_saved)
        if not saved:
            reset_button.state(["disabled"])
        reset_button.pack(side="right", padx=(0, 8))
        ttk.Button(dlg.buttons, text=tr("关闭"), command=on_close).pack(side="right", padx=(0, 8))
        area.bind_children()

    def import_preview(self, cards):
        dlg = modal(self, "导入预览")
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        selected = []
        for card in cards:
            row = tk.Frame(area.inner, bg=COLORS["bg"])
            row.pack(fill="x", pady=3)
            check = tk.BooleanVar(value=True)
            selected.append((check, card))
            ttk.Checkbutton(row, text=card["title"], variable=check).pack(anchor="w")
            ttk.Button(row, text=tr("编辑 / 改分类"), command=lambda c=card: self.edit(c, on_save=lambda v: c.update(v))).pack(anchor="w")
        as_pr = tk.BooleanVar(value=True)
        ttk.Checkbutton(area.inner, text=tr("技巧卡片生成待审提案"), variable=as_pr).pack(anchor="w")
        def save():
            try:
                for check, card in selected:
                    if not check.get():
                        continue
                    if card["kind"] == "tactical" and as_pr.get():
                        review_summary = str(card.get("review_summary") or card.get("summary") or "").strip()[:1200]
                        ev = [{"source": str(card["source"])[:1200]}] if card.get("source") else []
                        self.kb.propose("ADD_CARD", subject=card.get("subject", "math"), title=card["title"], proposed_card=card,
                                        summary=review_summary, evidence=ev)
                    else:
                        self.kb.save_card(card, maintainer=True)
                self.kb.audit("import", count=sum(v.get() for v, _ in selected))
                dlg.destroy()
                self.show()
            except (ValueError, OSError) as error:
                toast.warn(tr(str(error)))
        ttk.Button(area.inner, text=tr("确认导入"), command=save).pack(anchor="e", pady=6)
        area.bind_children()

    def settings(self):
        dlg = modal(self, "知识库设置")
        area = ScrollArea(dlg.body, bg=COLORS["bg"])
        area.pack(fill="both", expand=True)
        preview = tk.BooleanVar(value=bool(self.kb.config.get("preview_unverified_prs")))
        git = tk.BooleanVar(value=bool(self.kb.config.get("git_auto_commit")))
        thought_reference = tk.BooleanVar(value=bool(self.kb.config.get("thought_reference", False)))
        for label, var in (("预览未审提案", preview), ("合入后自动 Git 提交", git), ("思路参考", thought_reference)):
            ttk.Checkbutton(area.inner, text=tr(label), variable=var).pack(anchor="w", pady=6)
        thought_note = tk.Label(area.inner, text=tr("开启后，不通用技巧可以帮助寻找方向，但需要写过程时必须用其他方法完整推导。"),
                                bg=COLORS["bg"], fg=COLORS["text_dim"], justify="left", anchor="w", font=config.font("body"))
        thought_note.pack(fill="x", pady=(0, 8))
        wrap_label(thought_note)
        path = tk.StringVar(value=str(self.kb.root))
        ttk.Entry(area.inner, textvariable=path).pack(fill="x", pady=6)
        def choose():
            value = filedialog.askdirectory(parent=dlg, initialdir=path.get())
            if value:
                path.set(value)
        ttk.Button(area.inner, text=tr("选择知识库目录"), command=choose).pack(anchor="w")
        tk.Label(area.inner, text=tr("不考虑的技巧"), bg=COLORS["bg"], fg=COLORS["text"], font=config.font("body", bold=True)).pack(anchor="w", pady=(12, 4))
        excluded = tk.Text(area.inner, height=8, wrap="word", bg=COLORS["bg_card"], fg=COLORS["text"], font=config.font("body"))
        excluded.pack(fill="x")
        excluded.insert("1.0", self.kb.config.get("excluded_tactics", ""))
        tk.Label(area.inner, text=tr("自定义学科（键:目录名，每行一项）"), bg=COLORS["bg"], fg=COLORS["text"], font=config.font("body")).pack(anchor="w", pady=(12, 4))
        subjects = tk.Text(area.inner, height=4, wrap="word", bg=COLORS["bg_card"], fg=COLORS["text"], font=config.font("body"))
        subjects.pack(fill="x")
        subjects.insert("1.0", "\n".join(k + ":" + v for k, v in self.kb.subjects.items()))
        def save():
            try:
                custom = dict(line.split(":", 1) for line in subjects.get("1.0", "end").splitlines() if line.strip())
                if not all(k.strip() and v.strip() for k, v in custom.items()):
                    raise ValueError(tr("学科格式无效"))
                self.kb = select_vault(self.data_dir, path.get())
                self.kb.configure(preview_unverified_prs=preview.get(), git_auto_commit=git.get(), thought_reference=thought_reference.get(), subjects=custom,
                                  excluded_tactics=excluded.get("1.0", "end-1c").strip())
                self.kb.subjects.update(custom)
                dlg.destroy()
                self.show()
            except (OSError, ValueError) as error:
                toast.warn(tr(str(error)))
        ttk.Button(dlg.buttons, text=tr("确认保存"), command=save).pack(anchor="e")
        ttk.Button(dlg.buttons, text=tr("自动权重变更日志"), command=self.audit_log).pack(anchor="w")
        area.bind_children()

    def audit_log(self):
        dlg = modal(self, "自动权重变更日志")
        text = tk.Text(dlg.body, wrap="word", bg=COLORS["bg_card"], fg=COLORS["text"], font=config.font("body"))
        text.pack(fill="both", expand=True)
        path = self.kb.internal / "audit.jsonl"
        if path.exists():
            text.insert("end", "\n".join(path.read_text(encoding="utf-8").splitlines()[-100:]))
        text.configure(state="disabled")
