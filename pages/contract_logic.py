# -*- coding: utf-8 -*-
"""合约页纯逻辑与配色定义（零 Tkinter 依赖，供 WebView2 模型与主进程共用）。"""

import config
import contract as C
import toast
from i18n import tr


def term_name(tid: str) -> str:
    return tr(C.BY_ID[tid][3])


def term_short(tid: str) -> str:
    """格子里的名字: 去掉"环境:" / "目标:", 名字和罗马数字分开。"""
    base, _sep, num = C.BY_ID[tid][3].split(":", 1)[-1].partition("-")
    return f"{tr(base)} {num}".strip()


def term_desc(tid: str) -> str:
    return tr(C.BY_ID[tid][4])


def term_line(tid: str) -> str:
    """名字 : 描述. 描述本身分了几行时, 从下一行开始写, 每一句一行."""
    desc = term_desc(tid)
    return f"{term_name(tid)} :" + ("\n" if "\n" in desc else " ") + desc


def fmt_hms(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def marks(level: int) -> str:
    return "▲" * int(level)


HARD_LEVEL = 20

RESULTS = {
    "completed": "完成",
    "failed": "行动失败: 目标生命值归零",
    "idle": "行动失败: 空闲超过 15 分钟",
    "offline": "行动失败: 设备离线超过 15 分钟",
    "abandoned": "行动终止",
}

OPS = {
    "bg": "#1f2023", "text": "#f2f2f2", "dim": "#9a9ca1", "line": "#c8202f",
    "board": "#d6d7da", "band": "#2c2d31", "band_text": "#ececec", "band_dim": "#9a9ca1",
    "tile": "#45474d", "tile_text": "#f4f4f4", "tile_rim": "#6b6d73", "tile_rim4": "#ff2b3a",
    "tile_on": "#1d6fc4", "tile_on_text": "#ffffff", "tile_on_rim": "#9cc8ff",
    "tile_off": "#bdbec1", "tile_off_text": "#8e9095", "tile_off_rim": "#a9aaad",
    "tile_rand": "#f2b33d", "tile_rand_text": "#141416", "tile_rand_rim": "#ffd27a",
    "tile_ban": "#7c3aed", "tile_ban_text": "#ffffff", "tile_ban_rim": "#c4a1ff",
    "hint": "#2c2d31", "nav": "#ececec", "nav_off": "#55575c",
    "sel": "#141416", "sel_text": "#f2f2f2", "sel_dim": "#77797e",
    "badge_hi": "#c8202f", "badge_hi_text": "#ffffff", "badge_lo": "#f2f2f2", "badge_lo_text": "#141416",
    "bar": "#26272b", "level": "#ffffff", "warn": "#ffffff",
    "start": "#9e1b28", "start_hover": "#bf2433", "start_text": "#ffffff",
    "start_off": "#4a4b51", "start_off_text": "#8e9095",
    "rules": "#18181b", "rules_rim": "#3a3b40",
    "clear": "#3a3b40", "clear_hover": "#4a4b51", "clear_text": "#ececec",
    "tag": "#c8202f", "tag_text": "#ffffff",
    "live": "#18181b", "live_rim": "#c8202f", "danger": "#ff4d5a", "idle": "#f2b33d",
    "side": "#18191c", "side_text": "#cfd0d3", "side_on": "#c8202f", "side_on_text": "#ffffff",
    "side_hover": "#2c2d31", "side_rim": "#2c2d31",
    "combo_yellow": C.COMBO_COLORS["yellow"], "combo_purple": C.COMBO_COLORS["purple"],
    "combo_blue": C.COMBO_COLORS["blue"], "combo_red": C.COMBO_COLORS["red"],
    "tag_name": "合约详情", "brand": "",
}

URBAN = {
    **OPS,
    "bg": "#000000", "text": "#e8f7f6", "dim": "#6f8f8c", "line": "#a5f3ff", "topbar": "#000000",
    "board": "#050a0a", "band": "#000000", "band_text": "#a5f3ff", "band_dim": "#6f8f8c",
    "tile": "#0a2a2d", "tile_text": "#e8f7f6", "tile_rim": "#2e4a4a", "tile_rim4": "#e7c082",
    "tile_on": "#a5f3ff", "tile_on_text": "#000000", "tile_on_rim": "#d6faff",
    "tile_off": "#050909", "tile_off_text": "#3f5b5a", "tile_off_rim": "#1a2b2b",
    "tile_rand": "#e7c082", "tile_rand_text": "#000000", "tile_rand_rim": "#f5d49a",
    "tile_ban": "#6b4fbf", "tile_ban_rim": "#d39cff",
    "hint": "#a5f3ff", "nav": "#e8f7f6", "nav_off": "#3f5b5a",
    "sel": "#062226", "sel_text": "#a5f3ff", "sel_dim": "#6f8f8c",
    "badge_hi": "#a5f3ff", "badge_hi_text": "#000000", "badge_lo": "#e8f7f6", "badge_lo_text": "#000000",
    "bar": "#050a0a", "level": "#ffffff", "warn": "#e7c082",
    "start": "#a5f3ff", "start_hover": "#d6faff", "start_text": "#000000",
    "start_off": "#1a2b2b", "start_off_text": "#5e7f7c",
    "rules": "#000000", "rules_rim": "#2e4a4a",
    "clear": "#12383c", "clear_hover": "#1a4e52", "clear_text": "#a5f3ff",
    "tag": "#a5f3ff", "tag_text": "#000000",
    "live": "#000000", "live_rim": "#a5f3ff", "danger": "#ff5c72", "idle": "#e7c082",
    "side": "#000000", "side_text": "#6f8f8c", "side_on": "#a5f3ff", "side_on_text": "#000000",
    "side_hover": "#0b1b1d", "side_rim": "#000000",
    "tag_name": "都市之意", "brand": "THE WILL OF THE CITY",
}

PALETTES = {"ops": OPS, "urban": URBAN}


def theme() -> str:
    """现在用的合约页主题: ops 起源 / urban 都市之意。"""
    t = str(getattr(config, "CONTRACT_THEME", "") or "")
    return t if t in PALETTES else C.DEFAULT_THEME


def palette() -> dict:
    """合约页主题配色，不跟随界面主题。"""
    return PALETTES[theme()]


class ContractLogicMixin:
    """不依赖任何 UI 控件的合约页规则与数据计算方法。"""

    def _split_pages(self, width: int) -> list:
        per = max(1, (width - self.band - self.gap) // (self.tw + self.gap))
        out = []
        for a, b in C.PAGES:
            size = -(-(b - a) // -(-(b - a) // per))
            out += [(i, min(b, i + size)) for i in range(a, b, size)]
        return out

    def _page_count(self) -> int:
        return len(self.pages) + 1

    def _on_combo_page(self) -> bool:
        return self.page >= len(self.pages)

    def _combos(self) -> list:
        c = self.c
        if c.active:
            return c.combos()
        return [(x, C.combo_state(x, c.draft)) for x in C.COMBOS]

    def _bonus_theme(self) -> str:
        return self.c.theme if self.c.active else self.theme

    def _combo_desc(self, combo) -> str:
        note = C.theme_note(combo, self._bonus_theme())
        return tr(combo["desc"]) + ("\n" + tr(note) if note else "")

    def _combo_color(self, combo, key="color") -> str:
        return self.P.get(f"combo_{combo[key]}", self.P["text"])

    def _selected(self):
        return self.c.terms if self.c.active else self.c.draft

    def _inv_on(self) -> bool:
        return bool(self._inv) and not self.c.active

    def _terms_locked(self) -> bool:
        return not self.c.active and (self._inv_on() or self.locked_fn())

    def _combo_marks(self) -> dict:
        c = self.c
        raw = c.combo_marks() if c.active else C.combo_marks(c.draft)
        if not raw:
            return {}
        by_hex = {C.COMBO_COLORS[x["color"]]: x["color"] for x in C.COMBOS}
        return {t: self.P.get(f"combo_{by_hex.get(v, 'blue')}", v) for t, v in raw.items()}

    def _rows(self, sel):
        c = self.c
        if not c.active:
            return [(C.BY_ID[t][2], term_line(t), False, "", t) for t in sel]
        out = []
        rand = c.rand
        mine = [x for x in c.terms if x not in rand]
        for t in c.orig:
            now = next((x for x in mine if x == t or C.BY_ID[x][1] == C.BY_ID[t][1]), "")
            if not now:
                out.append((C.BY_ID[t][2], f"{term_name(t)}   " + tr("[已失效]"), True, "", ""))
            elif now != t:
                out.append((c.term_level(now), f"{term_line(now)}   "
                            + tr("[原 {name}]", name=term_short(t)), False, "", now))
            else:
                text = term_line(t)
                if c.term_level(t) < C.BY_ID[t][2]:
                    text += "   " + tr("[降了 {n} 级]", n=C.BY_ID[t][2] - c.term_level(t))
                out.append((c.term_level(t), text, False, "", t))
        for t in rand:
            text = f"{term_line(t)}   " + tr("[未知变量选中 · 点击关闭]")
            until = c.rand_until(t)
            if until:
                text += "   " + tr("[{t} 移除]", t=f"{until:%H:%M}")
            out.append((c.term_level(t), text, False, t, t))
        for t, (at, _b) in c.waiting.items():
            out.append((C.BY_ID[t][2], f"{term_line(t)}   " + tr("[未知变量抽中 · {t} 生效]", t=f"{at:%H:%M}"),
                        True, "", ""))
        return out

    def level(self) -> int:
        return self.c.level if self.c.active else C.level_of(self.c.draft)

    def _clear(self):
        if self.c.active or self._terms_locked():
            return
        if not self.c.draft:
            return
        if not toast.ask(tr("确定清空当前已选的 {n} 个词条吗？", n=len(self.c.draft)),
                         title=tr("清空词条"), ok_text=tr("清空"), danger=True):
            return
        if self.c.active or self._terms_locked():
            return
        self.c.set_draft([])
        self.refresh()
        self.on_change()

    def _start(self):
        if self._joint_pick:
            if not self.c.active and self.on_joint_pick:
                self.on_joint_pick(list(self.c.draft))
            return
        if self.c.active or not self.on_start:
            return
        if self._cam_loading:
            toast.warn(tr("正在连接摄像头，请稍候。"))
            return
        why = self.blocked()
        if why:
            toast.warn(why)
            return
        self.on_start(list(self.c.draft))

    def _respond(self, accept: bool):
        if self._inv_on() and self.on_invite:
            self.on_invite(accept)

    def _rules_text(self):
        n = self.c.violation_limit if self.c.active else C.life_of(self.c.draft)
        joint = bool(self.c.active and self.c.live.get("joint"))
        return ("\n".join([tr("· 目标生命值 {n}: 违反一次 -1, 归零即失败", n=n),
                           tr("· 空闲 / 设备离线共 15 分钟: 失败"),
                           tr("· 整点记录超时未填写: 违反 1 次")]),
                "\n".join([tr("· \"我累了\"不可用"),
                           *([] if joint else [tr("· 暂停休息: 合约前积攒的时间不打折")]),
                           tr("· 合约中得到的休息时间结束后作废 (奖励照常)")]))
