"""合约网页的数据与动作。只引用已有的合约和回调，不创建原生页面。"""

from datetime import datetime

import contract as C
from config import fmt_hm, fmt_ms
from i18n import tr
from .contract_logic import (ContractLogicMixin, RESULTS, fmt_hms, marks, palette, term_desc,
                             term_name, term_short, theme)


_COLOR_KEYS = (
    "bg", "text", "dim", "line", "board", "band", "band_text", "band_dim",
    "tile", "tile_text", "tile_rim", "tile_on", "tile_on_text", "tile_on_rim",
    "tile_off", "tile_off_text", "tile_off_rim", "tile_rand", "tile_rand_text",
    "tile_rand_rim", "tile_ban", "tile_ban_text", "tile_ban_rim", "sel", "sel_text",
    "sel_dim", "bar", "start", "start_hover", "start_text", "start_off",
    "start_off_text", "clear", "clear_hover", "clear_text", "danger", "idle",
    "live", "live_rim", "hint", "nav", "nav_off", "badge_hi", "badge_hi_text",
    "badge_lo", "badge_lo_text", "tag", "tag_text",
)


class ContractModel:
    """与原生合约页共用词条、组合和联合行动规则，按请求生成网页快照。"""

    # 这些方法只操作合约数据和回调，不依赖原生控件。
    _split_pages = ContractLogicMixin._split_pages
    _page_count = ContractLogicMixin._page_count
    _on_combo_page = ContractLogicMixin._on_combo_page
    _selected = ContractLogicMixin._selected
    _rows = ContractLogicMixin._rows
    _combos = ContractLogicMixin._combos
    _bonus_theme = ContractLogicMixin._bonus_theme
    _combo_desc = ContractLogicMixin._combo_desc
    _combo_color = ContractLogicMixin._combo_color
    _combo_marks = ContractLogicMixin._combo_marks
    _rules_text = ContractLogicMixin._rules_text
    _inv_on = ContractLogicMixin._inv_on
    _terms_locked = ContractLogicMixin._terms_locked
    _clear = ContractLogicMixin._clear
    _start = ContractLogicMixin._start
    _respond = ContractLogicMixin._respond
    level = ContractLogicMixin.level

    def __init__(self, master, contract, on_start=None, on_abandon=None, net_used=None, on_change=None,
                 blocked=None, rec_text=None, on_stop_screen=None, on_close_rand=None, on_lift_ban=None,
                 on_pick=None, on_joint_pick=None, invite_fn=None, on_invite=None, locked_fn=None):
        self.master = master
        self.c = contract
        self.on_start = on_start
        self.on_abandon = on_abandon
        self.net_used = net_used or (lambda: 0.0)
        self.on_change = on_change or (lambda: None)
        self.blocked = blocked or (lambda: "")
        self.rec_text = rec_text or (lambda: "")
        self.on_stop_screen = on_stop_screen
        self.on_close_rand = on_close_rand
        self.on_lift_ban = on_lift_ban
        self.on_pick = on_pick or (lambda tid: True)
        self.on_joint_pick = on_joint_pick
        self.invite_fn = invite_fn or (lambda: {})
        self.on_invite = on_invite
        self.locked_fn = locked_fn or (lambda: False)
        self.notify_changed = getattr(master, "notify_changed", None)
        self._visible = False
        self._joint_pick = False
        self._cam_loading = False
        self._inv = {}
        self.P = palette()
        self.theme = theme()
        self.page = 0
        self.pages = list(C.PAGES)
        # 网页格子的最小宽度、间隔、左栏及内外边距（都市之意像素字体格子更宽）。
        is_px = self.theme == "urban"
        self.tw, self.gap, self.band = (108 if is_px else 96), 8, (108 + 32 + 40)

    def show(self):
        self._visible = True
        self.refresh()

    def hide(self):
        self._visible = False

    def refresh(self):
        # 定时刷新、邀请变动等来自应用的通知；取快照时不再发通知。
        if self._visible and self.notify_changed:
            self.notify_changed()

    def set_joint_pick(self, on: bool):
        self._joint_pick = bool(on)
        self.refresh()

    def _resize(self):
        width = self.master.winfo_width() if hasattr(self.master, "winfo_width") else 0
        if width <= 1:  # 尚未布局时保留原分页
            return
        pages = self._split_pages(width)
        if pages != self.pages:
            if self._on_combo_page():
                self.page = len(pages)
            else:
                first = self.pages[self.page][0]
                self.page = next(i for i, (a, b) in enumerate(pages) if a <= first < b)
            self.pages = pages

    def _board(self, state, sel):
        if self._on_combo_page():
            for combo, status in self._combos():
                state["combos"].append({
                    "id": combo["id"], "name": tr(combo["name"]), "state": status,
                    "need": " · ".join(tr(C.req_name(r)) for r in combo["reqs"]),
                    "desc": self._combo_desc(combo), "color": self._combo_color(combo),
                })
            return
        a, b = self.pages[self.page]
        p, c = self.P, self.c
        editable = not c.active and not self._terms_locked()
        rand, lost, rims = c.rand, c.lost, self._combo_marks()
        for tid, _, lv, *_ in C.TERMS:
            col, row = C.LAYOUT[tid]
            if not a <= col < b:
                continue
            desc = term_desc(tid)
            style = "tile"
            conflict = ""
            if tid in rand:
                style = "tile_rand"
                desc += "   " + tr("[未知变量选中 · 点击关闭, 算一次违反]")
            elif c.active and c.can_lift(tid):
                style = "tile_ban"
                desc += "   " + tr("[禁止联网中 · 点击解除, 目标生命值 -{n}]", n=c.lift_cost(tid))
            elif tid in sel:
                style = "tile_on"
            elif c.active:
                if tid not in lost:
                    style = "tile_off"
            elif other := C.blocked_by(tid, sel):
                style = "tile_off"
                conflict = tr("与 {name} 冲突", name=term_name(other))
                desc += "   [" + conflict + "]"
            preview = None
            if editable and not conflict:
                candidate = [t for t in sel if t != tid] if tid in sel else [*sel, tid]
                preview = C.level_of(C.clean_terms(candidate, prereq=True))
            state["cols"] = max(state["cols"], col - a + 1)
            state["rows"] = max(state["rows"], row + 1)
            state["tiles"].append({
                "id": tid, "level": lv, "mark": marks(lv), "name": term_short(tid),
                "requires": term_name(need) if editable and (need := C.needs_of(tid, sel)) else "",
                "preview": preview, "conflict": conflict if editable else "",
                "picked": tid in sel,
                "desc": desc, "col": col - a, "row": row,
                "fill": p[style], "fg": p[style + "_text"], "rim": rims.get(tid) or p[style + "_rim"],
            })

    def _info(self, level, sel):
        c = self.c
        orig, terms = (c.orig, c.mine) if c.active else (sel, sel)
        info = [tr("时长 {t}", t=fmt_hm(C.duration_of(orig))),
                tr("完成后休息 +{n} 分钟", n=C.rest_minutes_total(level, terms, self._bonus_theme()))]
        gift = C.rest_gift(orig)
        if gift:
            info.append(tr("开始时休息 +{n} 分钟", n=gift // 60))
        return "\n".join(info)

    def _can_stop(self, rec):
        return bool(rec and self.on_stop_screen and (self.c.has("gaze") or self.c.has("scar")))

    def _live(self, state):
        c, now = self.c, datetime.now()
        end = c.end_at
        fog = c.fog()
        state["state"] = tr("合约进行中")
        state["left"] = "???" if fog else fmt_hms((end - now).total_seconds())
        life, limit = c.life, c.violation_limit
        state["viol"] = tr("目标生命值") + "  " + "♥" * life + "♡" * (limit - life) + f"  {life} / {limit}"
        live = "??:?? — ??:??" if fog else f"{c.start_at:%H:%M} — {end:%m-%d %H:%M}"
        left = c.net_left(self.net_used())
        if left is not None:
            live += "   ·   " + tr("合约的联网额度还剩 {t}", t=fmt_hm(left))
        state["live"] = live
        idle = c.idle_left(now)
        if idle is not None:
            state["idle"] = tr("空闲中: {t} 后合约终止", t=fmt_ms(idle))
        state["rec_text"] = self.rec_text() or ""
        state["stop_rec"] = self._can_stop(state["rec_text"])

    def _last_text(self):
        last = self.c.last
        if not last:
            return ""
        try:
            a = datetime.fromisoformat(last["start"])
            b = datetime.fromisoformat(last["end"])
            when = f"{a:%m-%d %H:%M} — {b:%H:%M}"
        except (KeyError, TypeError, ValueError):
            when = ""
        text = tr("上次合约: {r} · 危机等级 {lv} · {when}", r=tr(RESULTS.get(last.get("result"), "")),
                  lv=last.get("level", 0), when=when)
        if last.get("reward"):
            text += "   ·   " + tr("休息 +{n} 分钟", n=round(last["reward"] / 60))
        return text

    def web_model(self) -> dict:
        self._resize()
        c, p = self.c, self.P
        active = bool(c.active)
        self._inv = {} if active else (self.invite_fn() or {})
        inv = self._inv_on()
        sel, level = self._selected(), self.level()
        why = ""
        if inv:
            why = self._inv.get("hint") or tr("🤝  对方邀请你一起行动")
        elif not active:
            why = tr("联合行动: 选好词条后点下面的「确定选择」(去别的页面 = 取消)") if self._joint_pick else self.blocked()
        state = {
            "theme": self.theme, "pixel": self.theme == "urban",
            "colors": {k: p[k] for k in _COLOR_KEYS},
            "title": tr("⚔  合约"), "brand": p["brand"], "tag": tr(p["tag_name"]),
            "page": self.page + 1, "page_count": self._page_count(), "combo_page": self._on_combo_page(),
            "tiles": [], "cols": 1, "rows": 1, "combos": [], "selected": [],
            "level": C.level_label(level, c.orig_level if active else level), "info": self._info(level, sel),
            "state": tr("🤝  联合行动邀请") if inv else "", "left": "", "viol": "", "live": "", "idle": "",
            "last": "" if active else self._last_text(), "block": why, "rules": list(self._rules_text()),
            "active": active, "button": tr("■  提前结束") if active else tr("确定选择" if self._joint_pick else "开始行动"),
            "button_disabled": bool(why) and not self._joint_pick and not inv,
            "invite": inv, "accept_label": tr("接受"), "reject_label": tr("拒绝"),
            "rec_text": "", "stop_rec": False, "stop_rec_label": tr("■ 终止录像"),
        }
        if active:
            self._live(state)
        self._board(state, sel)
        for lv, text, void, rand, tid in self._rows(sel):
            if tid and c.can_lift(tid):
                text += "   " + tr("[禁止联网 · 点击解除]")
            state["selected"].append({
                "level": lv, "mark": marks(lv) or "—", "text": text, "void": void,
                "rand": bool(rand), "tid": tid,
            })
        return state

    def _toggle(self, tid):
        if self._terms_locked():
            return
        sel = list(self.c.draft)
        if tid in sel:
            sel.remove(tid)
        elif C.blocked_by(tid, sel) or not self.on_pick(tid):
            return
        else:
            sel.append(tid)
        self.c.set_draft(sel)
        self.on_change()

    def web_action(self, body) -> bool:
        if not isinstance(body, dict):
            return False
        typ = body.get("type")
        c = self.c
        # 动作可能来自上一次快照；邀请、锁定、随机词条和解禁资格以当前数据为准。
        self._inv = {} if c.active else (self.invite_fn() or {})
        if typ in ("tile", "selected"):
            tid = body.get("id" if typ == "tile" else "tid")
            if not isinstance(tid, str) or tid not in C.BY_ID:
                return False
            if c.active:
                if tid in c.rand and self.on_close_rand:
                    self.on_close_rand(tid)
                elif c.can_lift(tid) and self.on_lift_ban:
                    self.on_lift_ban(tid)
            elif typ == "tile":
                self._toggle(tid)
        elif typ == "flip":
            step = body.get("step")
            if type(step) is not int:
                return False
            self.page = min(self._page_count() - 1, max(0, self.page + step))
        elif typ == "clear":
            self._clear()
        elif typ == "start" and not self._inv_on():
            self._start()
        elif typ == "end" and c.active and self.on_abandon:
            self.on_abandon()
        elif typ == "respond" and isinstance(body.get("accept"), bool):
            self._respond(body["accept"])
        elif typ == "stop_rec" and c.active and self._can_stop(self.rec_text()):
            self.on_stop_screen()
        else:
            return False
        return True
