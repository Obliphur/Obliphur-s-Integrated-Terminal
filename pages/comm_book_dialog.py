# -*- coding: utf-8 -*-
"""当前聊天对象的记忆簿。只通过 Comm 接口读写，不把原文交给网页端。"""

from copy import deepcopy
from datetime import date, datetime, timedelta
import tkinter as tk
from tkinter import messagebox, ttk

import config
from config import COLORS, scaled
from comm.comm_persona import persona_title
from .widgets import Modal


KINDS = {"fact": "事实", "preference": "偏好", "boundary": "边界", "episode": "共同经历",
         "experience": "互动经验", "commitment": "承诺", "followup": "回访", "live": "实时事件"}
SOURCES = {"user": "用户陈述", "ai": "角色陈述", "inferred": "推测", "manual": "手动记录", "legacy": "旧记忆"}
STATES = {"active": "生效中", "waiting": "等待中", "asked": "已询问", "deferred": "已延期",
          "done": "已完成", "cancelled": "已取消", "superseded": "已被替代", "expired": "已过期", "paused": "已暂停"}


def _stamp(row):
    try:
        ts = int(row.get("ts") or 0)
        if ts:
            return datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError, TypeError):
        pass
    return row.get("since") or "日期未知"


def _system_row(row):
    return row.get("text", "").startswith("【房间地图】")


def _summary(row):
    tags = [KINDS.get(row.get("kind"), "记忆"), STATES.get(row.get("status"), "未分类"),
            SOURCES.get(row.get("source"), "来源未知")]
    if _system_row(row):
        tags.append("系统只读")
    if row.get("pinned"):
        tags.append("已固定")
    if row.get("muted"):
        tags.append("禁止主动提及")
    return " · ".join(tags)


def _timeline(rows, rid):
    """按替代关系找到前后各版，包括分支和循环引用。"""
    links = {}
    for key, row in rows.items():
        prev = row.get("supersedes")
        if prev and prev in rows:
            links.setdefault(prev, set()).add(key)
            links.setdefault(key, set()).add(prev)
    seen, todo = {rid}, [rid]
    while todo:
        more = links.get(todo.pop(), set()) - seen
        seen.update(more)
        todo.extend(more)
    # 被替代时旧版的更新时间也会变化，优先按版本先后排列。
    def order(key):
        path = set()
        while key in seen and key not in path:
            path.add(key)
            key = rows[key].get("supersedes")
        return len(path)
    items = [rows[key] for key in sorted(seen, key=lambda key: (order(key), rows[key].get("ts", 0), key))]
    return "\n\n".join(("当前选择 · " if r["id"] == rid else "") + (r.get("since") or _stamp(r)) +
                       "   " + _summary(r) + "\n" + r["text"] for r in items)


def _text(parent, height):
    box = tk.Frame(parent, bg=COLORS["bg_card"])
    box.pack(fill="both", expand=True)
    bar = ttk.Scrollbar(box)
    bar.pack(side="right", fill="y")
    area = tk.Text(box, wrap="char", height=height, width=1, padx=10, pady=8, relief="flat", font=config.font(),
                   bg=COLORS["bg_card"], fg=COLORS["text"], insertbackground=COLORS["text"], yscrollcommand=bar.set)
    area.pack(fill="both", expand=True)
    bar.configure(command=area.yview)
    return area


class MemoryBookDialog(Modal):
    def __init__(self, parent, comm):
        self.comm = comm
        self.owner = persona_title(comm.persona_name())
        self.generation = self._generation()
        self.rows = {}
        self.visible = []
        super().__init__(parent, f"记忆簿 · {self.owner}", width=min(scaled(830), parent.winfo_screenwidth() - 48),
                         height=min(scaled(550), parent.winfo_screenheight() - 110), minimizable=False)
        self.resizable(True, True)
        top = tk.Frame(self.body, bg=COLORS["bg"])
        top.pack(fill="x", pady=(0, 10))
        tk.Label(top, text="搜索", fg=COLORS["text"], bg=COLORS["bg"], font=config.font()).pack(side="left")
        self.query = tk.StringVar(self)
        entry = ttk.Entry(top, textvariable=self.query, width=10)
        entry.pack(side="left", fill="x", expand=True, padx=8)
        self.bind("<Control-f>", lambda e: entry.focus_set())
        self.kind, self.state_filter, self.source = [tk.StringVar(self, value=label) for label in ("全部类型", "全部状态", "全部来源")]
        for var, options in ((self.kind, KINDS.values()), (self.state_filter, ["已固定", "禁止主动提及", *STATES.values()]),
                             (self.source, SOURCES.values())):
            ttk.Combobox(top, textvariable=var, values=[var.get(), *options], state="readonly", width=12).pack(side="left", padx=3)
        ttk.Button(top, text="刷新", width=5, command=self.reload).pack(side="right", padx=(6, 0))
        self.total = tk.Label(self.buttons, bg=COLORS["bg"], fg=COLORS["text_dim"], font=config.font())
        self.total.pack(side="left")
        ttk.Button(self.buttons, text="关闭", command=self.cancel).pack(side="right")
        ttk.Button(self.buttons, text="新增记忆", style="Accent.TButton", command=lambda: self.act("add")).pack(side="right", padx=8)

        left = tk.Frame(self.body, bg=COLORS["bg_card"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        bar = ttk.Scrollbar(left)
        bar.pack(side="right", fill="y")
        self.items = tk.Listbox(left, exportselection=False, activestyle="none", width=28, relief="flat", font=config.font(),
                                bg=COLORS["bg_card"], fg=COLORS["text"], selectbackground=COLORS["accent"],
                                selectforeground=COLORS["bg"], yscrollcommand=bar.set)
        self.items.pack(fill="both", expand=True)
        bar.configure(command=self.items.yview)
        self.items.bind("<<ListboxSelect>>", self.show_row)
        self.items.bind("<Double-Button-1>", lambda e: self.act("evidence"))
        right = tk.Frame(self.body, bg=COLORS["bg"])
        right.pack(side="left", fill="both", expand=True)
        buttons = tk.Frame(right, bg=COLORS["bg"])
        buttons.pack(side="bottom", fill="x")
        self.actions = {}
        for i, (key, label) in enumerate((("evidence", "查看来源"), ("timeline", "时间线"), ("correct", "纠正"), ("pin", "固定"),
                                          ("mute", "禁止主动提及"), ("defer", "设置跟进日期"), ("done", "标记完成"), ("delete", "删除"))):
            buttons.columnconfigure(i % 2, weight=1, uniform="action")
            btn = ttk.Button(buttons, text=label, width=14, command=lambda k=key: self.act(k))
            btn.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 4) if i % 2 == 0 else (4, 0), pady=(6, 0))
            self.actions[key] = btn
        self.detail = _text(right, 7)
        self.detail.tag_configure("title", foreground=COLORS["accent"], font=config.font(bold=True))
        for var in (self.query, self.kind, self.state_filter, self.source):
            var.trace_add("write", self.filter_rows)
        self.reload()
        entry.focus_set()
        self.after(500, self._check_owner)

    def _generation(self):
        return self.comm.pid, self.comm.cfg.get("clear_ts", 0)

    def _check_owner(self):
        if self.generation != self._generation():
            self.cancel()
        else:
            self.after(500, self._check_owner)

    def selected(self):
        index = self.items.curselection()
        return self.visible[index[0]] if index else ""

    def reload(self):
        if self.generation != self._generation():
            self.cancel()
            return
        self.rows = {r["id"]: deepcopy(r) for r in self.comm.memory_rows() if r.get("id") and r.get("status") != "deleted"}
        self.filter_rows()

    def filter_rows(self, *_):
        old = self.selected()
        self.visible = []
        self.items.delete(0, "end")
        words = self.query.get().casefold().split()
        for rid, r in self.rows.items():
            summary = _summary(r)
            if any(v not in summary for v in (self.kind.get(), self.state_filter.get(), self.source.get()) if not v.startswith("全部")):
                continue
            search = " ".join(str(r.get(k) or "") for k in ("text", "scope", "since", "until", "due"))
            if not all(word in (search + " " + summary + " " + _stamp(r)).casefold() for word in words):
                continue
            self.visible.append(rid)
            flag = ("★ " if r.get("pinned") else "") + ("静默 · " if r.get("muted") else "")
            self.items.insert("end", flag + KINDS.get(r.get("kind"), "记忆") + "   " + " ".join(r["text"].split())[:100])
        if self.visible:
            self.select_row(old if old in self.visible else self.visible[0])
        else:
            self.show_row()
        self.total.configure(text=f"{len(self.visible)} / {len(self.rows)} 条")

    def select_row(self, rid):
        idx = self.visible.index(rid)
        self.items.selection_clear(0, "end")
        self.items.selection_set(idx)
        self.items.activate(idx)
        self.items.see(idx)
        self.show_row()

    def show_row(self, *_):
        r = self.rows.get(self.selected())
        self.actions["pin"].configure(text="取消固定" if r and r.get("pinned") else "固定")
        self.actions["mute"].configure(text="允许主动提及" if r and r.get("muted") else "禁止主动提及")
        for key, button in self.actions.items():
            disabled = (not r or (_system_row(r) and key not in ("evidence", "timeline"))
                        or (r.get("status") in ("superseded", "cancelled", "done", "expired")
                            and key not in ("evidence", "timeline", "delete")))
            button.configure(state="disabled" if disabled else "normal")
        area = self.detail
        area.configure(state="normal")
        area.delete("1.0", "end")
        if r:
            area.insert("end", _summary(r) + "\n\n", "title")
            area.insert("end", r["text"] + "\n\n")
            for key, label in (("scope", "适用情境"), ("since", "开始"), ("until", "截止"), ("due", "下次跟进"),
                               ("asked", "已询问次数"), ("count", "记录次数")):
                if r.get(key):
                    area.insert("end", f"{label}  {r[key]}\n")
            if isinstance(r.get("confidence"), (float, int)):
                area.insert("end", f"置信度  {r['confidence']:.0%}\n")
            area.insert("end", "更新于  " + _stamp(r))
        else:
            area.insert("end", "没有匹配的记忆。" if self.rows else f"{self.owner} 的记忆簿还是空的。")
        area.configure(state="disabled")

    def _dialog(self, action, row, content):
        title = {"evidence": "查看来源", "timeline": "时间线", "add": "新增记忆", "correct": "纠正记忆", "defer": "设置跟进日期"}[action]
        view = action in ("evidence", "timeline")
        dlg = Modal(self, f"{title} · {self.owner}", width=min(scaled(560), self.winfo_width()),
                    height=min(scaled(410 if view else 280), self.winfo_height()), minimizable=False)
        area = _text(dlg.body, 5)
        area.insert("1.0", content)
        if view or action == "defer":
            area.configure(state="disabled")
        else:
            area.focus_set()
        if action in ("defer", "add"):
            label = "跟进日期（可选）" if action == "add" else "年-月-日"
            tk.Label(dlg.buttons, text=label, bg=COLORS["bg"], fg=COLORS["text"], font=config.font()).pack(side="left")
            due = ttk.Entry(dlg.buttons, width=14)
            if action == "defer":
                due.insert(0, row.get("due") or (self.comm.now().date() + timedelta(days=1)).isoformat())
            due.pack(side="left", padx=6)
            if action == "defer":
                due.focus_set()

        def save():
            day = due.get().strip() if action in ("add", "defer") else ""
            if day or action == "defer":
                try:
                    if date.fromisoformat(day).isoformat() != day:
                        raise ValueError
                except ValueError:
                    messagebox.showwarning(title, "请按 YYYY-MM-DD 输入有效日期。", parent=dlg)
                    return
            value = "" if action == "defer" else " ".join(area.get("1.0", "end-1c").split())
            if action != "defer" and not 1 <= len(value) <= 500:
                messagebox.showwarning(title, "请输入 1 至 500 字的记忆内容。", parent=dlg)
                return
            dlg.finish({"text": value, "due": day})

        if not view:
            ttk.Button(dlg.buttons, text="保存", command=save, style="Accent.TButton").pack(side="right")
        ttk.Button(dlg.buttons, text="关闭" if view else "取消", command=dlg.cancel).pack(side="right", padx=8)
        answer = dlg.wait()
        if self.winfo_exists():
            self.grab_set()
        return answer

    def act(self, action):
        if self.generation != self._generation():
            self.cancel()
            return
        rid = "" if action == "add" else self.selected()
        row = self.rows.get(rid, {})
        if (not row and action != "add") or (_system_row(row) and action not in ("timeline", "evidence")):
            return
        text = row.get("text", "")
        if action in ("timeline", "evidence"):
            content = _timeline(self.rows, rid) if action == "timeline" else self.comm.memory_evidence(rid)
            self._dialog(action, row, content or "本机没有可查看的原始消息。")
            return
        args = {}
        if action in ("add", "correct", "defer"):
            args = self._dialog(action, row, text)
            if not args or (action == "correct" and args["text"] == text):
                return
        elif action in ("delete", "done"):
            prompt = "删除这条记忆？原始聊天记录仍会保留。" if action == "delete" else "将这条记忆标记为已完成？"
            if not messagebox.askyesno(f"记忆簿 · {self.owner}", f"{prompt}\n\n{text[:160]}", parent=self, default="no"):
                return
        elif action == "pin" and row.get("pinned"):
            action = "unpin"
        elif action == "mute" and row.get("muted"):
            action = "unmute"
        # 编辑期间可能发生跨端更新、换人或清空；旧窗口不能复写新一代记录。
        if not self.winfo_exists() or self.generation != self._generation():
            return
        if rid and next((r for r in self.comm.memory_rows() if r["id"] == rid), None) != row:
            messagebox.showinfo("记忆簿", "记忆已在别处更新，请核对后重试。", parent=self)
        elif not self.comm.memory_update(rid, action, **args):
            messagebox.showwarning("记忆簿", "未能保存，请检查内容或条目状态。", parent=self)
        elif action in ("add", "correct"):
            old_ids = set(self.rows)
            self.reload()
            new_id = next((key for key, r in self.rows.items() if key not in old_ids and r["text"] == args["text"]), None)
            if new_id and new_id not in self.visible:
                self.query.set("")
                self.kind.set("全部类型")
                self.state_filter.set("全部状态")
                self.source.set("全部来源")
            if new_id in self.visible:
                self.select_row(new_id)
            return
        self.reload()
