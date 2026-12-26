

import json
import urllib.parse
from datetime import datetime, timedelta

import config
import i18n
from config import COLORS
from i18n import tr
from .hour_log_web import _HOUR_LOG_HTML
from .webview2_host import LocalWebServer, WebHostBase, call_on_ui


# 黑雾 (MECHANICS 18.3) 时盖住的格子里的假内容: 动词 + 量词 + 名词 拼起来 (中文每个词两个字).
# 词取自 Minecraft Wiki 的"村民"条目 (每个词池 60 个), PRTS 的"水月"条目 (动词 40, 量词 20, 名词 40)
# 和脑叶公司 Wiki 的"T-01-31 沉默乐团"条目 (动词 50, 名词 50).
# 界面是英文时用英文的.
_ZH_VERBS = (
    "生成", "治愈", "掉落", "繁殖", "交易", "聚集", "认领", "拾取", "分享", "耕作", "注视", "收割", "躲避", "寻找", "攀爬", "打开", "放弃", "绑定",
    "破坏", "传送", "检测", "传播", "合并", "攻击", "装备", "催熟", "播种", "收获", "制作", "检查", "购买", "出售", "庆祝", "发射", "敲响", "观察",
    "追逐", "感染", "转换", "命名", "叫醒", "种植", "投掷", "消耗", "储存", "升级", "伏击", "隐匿", "部署", "阻挡", "回复", "触发", "充能", "束缚",
    "拖拽", "击杀", "歼灭", "进驻", "生产", "编入", "通关", "阻止", "劫掠", "坐视", "探索", "察觉", "索要", "审视", "见证", "怀疑", "延长", "割下",
    "询问", "摒弃", "预见", "滋润", "盘踞", "汲取", "改造", "孕育", "招募", "演奏", "指挥", "突破", "收容", "减少", "免疫", "镇压", "指派", "选定",
    "遮蔽", "覆盖", "遮挡", "锁定", "暂停", "拉开", "推进", "屏蔽", "警告", "清零", "登上", "杀死", "合上", "抵挡", "派遣", "调离", "施加", "呼叫",
    "丢失", "离开", "研发", "挥舞", "淹没", "献上", "构筑", "吸收", "穿戴", "评判", "领导", "协调", "传达", "丧失", "唤醒", "加快", "点燃",
)
_ZH_QUANTS = (
    "一个", "两个", "三个", "五个", "八个", "十个", "几个", "每个", "一块", "三块", "六块", "半块", "一组", "两组", "半组", "每组", "一格", "八格",
    "十格", "一张", "两张", "几张", "每张", "一次", "两次", "几次", "一枚", "十枚", "几枚", "一种", "五种", "七种", "几种", "一条", "两条", "几条",
    "一名", "三名", "五名", "一颗", "九颗", "几颗", "一件", "两件", "几件", "一片", "几片", "一层", "两层", "一级", "五级", "一只", "两只", "几只",
    "一些", "许多", "少量", "多个", "四块", "四组", "一棵", "两棵", "每棵", "一粒", "几粒", "一口", "半口", "三口", "一株", "每株", "两名", "每名",
    "一套", "整套", "一群", "那群", "一帮", "那帮", "三秒", "两阶",
)
_ZH_NOUNS = (
    "村民", "村庄", "职业", "面包", "小麦", "骨粉", "农民", "渔夫", "牧师", "屠夫", "石匠", "皮匠", "傻子", "盔甲", "物品", "方块", "僵尸", "女巫",
    "粒子", "言论", "声望", "折扣", "礼物", "火箭", "房屋", "梯子", "屋顶", "教堂", "码头", "书架", "讲台", "木桶", "高炉", "砂轮", "作物", "耕地",
    "雪屋", "苹果", "南瓜", "徽章", "服装", "袍子", "帽子", "围裙", "眼镜", "手套", "头巾", "羽毛", "箭袋", "矿车", "蝙蝠", "骆驼", "熊猫", "狐狸",
    "兔子", "绵羊", "海龟", "山羊", "青蛙", "羊驼", "干员", "技能", "天赋", "模组", "证章", "使者", "孩子", "舌尖", "恐鱼", "匪徒", "学者", "血肉",
    "纽带", "知识", "工具", "种子", "新芽", "野兽", "大树", "树苗", "族群", "洪流", "土壤", "幼子", "养分", "物种", "土地", "海洋", "星球", "环境",
    "食物", "锚点", "信物", "角色", "表情", "敌人", "弹道", "地块", "合同", "档案", "乐团", "模特", "支柱", "底盘", "乐队", "实体", "废墟", "帷幕",
    "乐章", "员工", "主管", "幕布", "镜头", "屏幕", "视野", "指令", "音符", "弱点", "灵魂", "职员", "噪音", "能量", "舞台", "掌声", "武器", "护甲",
    "镰刀", "总谱", "音乐", "末日", "交响", "饰品", "艺术", "公司", "乐谱", "神态", "举止", "风度", "听众", "内涵", "记忆", "心灵", "活物", "部门",
    "节奏", "萨满", "礼赞", "护盾", "子弹", "设施",
)
def fog_noise(words, at: datetime) -> str:
    """黑雾时一个格子的假内容: words 是开始合约时抽好的编号 (contract.fog_words), 按这一格是一天里的第几个半小时取."""
    v, q, n = words[(at.hour * 2 + at.minute // 30) % len(words)]
    return _ZH_VERBS[v % len(_ZH_VERBS)] + _ZH_QUANTS[q % len(_ZH_QUANTS)] + _ZH_NOUNS[n % len(_ZH_NOUNS)]


class HourLogPage(WebHostBase):

    def __init__(self, master, data_manager, on_text_changed=None, on_toggle=None,
                 on_open_settings=None, locked=None, split=None, fog=None, sealed=None, rest=None,
                 split_all=None, on_filled=None):
        super().__init__(master)
        self.dm = data_manager
        self.locked = locked or (lambda start, end, text, now: False)
        self.split = split or (lambda start: False)
        self.fog = fog or (lambda: None)
        self.rest = rest or (lambda a, b, text: False)
        self.split_all = split_all or (lambda: False)
        self.on_filled = on_filled or (lambda: None)
        self.sealed = sealed or (lambda start, end: False)
        self._drafts = {}
        self.on_text_changed = on_text_changed
        self.on_toggle = on_toggle
        self.on_open_settings = on_open_settings
        self.view_date = data_manager.today_date
        self.rows = {}
        self.halves = {}
        self._split = {}
        self._scroll_seq = 0
        self._scroll_row = 0
        self._focus_cell = ""
        self._build_webview()

    def _build_webview(self):
        self._web_server = LocalWebServer(
            html_provider=lambda tok: _HOUR_LOG_HTML.replace("__TOKEN__", json.dumps(tok)).replace("__TOKEN_RAW__", urllib.parse.quote(tok)),
            get_state=lambda: self._call_on_ui(self._build_web_state),
            handle_action=lambda body: self._call_on_ui(lambda: self._handle_web_action(body)),
            thread_name="oit-hourlog-web",
        )

    def destroy(self):
        if self._destroyed:
            return
        self._destroyed = True
        self._visible = False
        if self._web_server is not None:
            try:
                self._web_server.stop()
            except Exception:
                pass
        super().destroy()

    def _on_page_destroy(self, _event=None):
        self.destroy()

    def _call_on_ui(self, fn):
        return call_on_ui(self, self, fn, timeout=15.0)

    def _build_web_state(self) -> dict:
        now = datetime.now()
        self.view_date = self.dm.today_date
        enabled = bool(self.dm.hour_enabled)
        awaiting = self.dm.awaiting_slot()
        try:
            seed = self.fog()
        except Exception:
            seed = None
        pending = []
        raw_rows = []
        for h in range(24):
            start = self._slot_start(h)
            end = start + timedelta(hours=1)
            split = self.split(start)
            if not split and seed is not None and self.split_all() and not (
                start <= now < end or (awaiting is not None and start <= awaiting < end)
            ):
                split = True
            self._split[h] = split
            if split:
                mid = start + timedelta(minutes=30)
                raw_cells = [(0, start, mid, self._get(h, 0)), (1, mid, end, self._get(h, 1))]
            else:
                raw_cells = [(0, start, end, self._get(h))]
            locked = False
            shown = False
            all_fixed = not split
            auto_text = ""
            cells_out = []
            for i, a, b, text in raw_cells:
                wait = awaiting is not None and a <= awaiting < b
                hidden = seed is not None and not (a <= now < b or wait or self.rest(a, b, text))
                shown = shown or not hidden
                if hidden:
                    all_fixed = False
                    cells_out.append({
                        "i": i,
                        "text": fog_noise(seed, a),
                        "disabled": True,
                        "wait": False,
                    })
                    continue
                draft = self._drafts.get((h, i))
                if draft is not None and (text or not draft.strip()):
                    self._drafts.pop((h, i), None)
                    draft = None
                shown_text = draft if draft is not None else text
                if draft is not None and not self.sealed(a, b):
                    pending.append((h, i, draft))
                done = b <= now
                lock = self.locked(a, b, text, now)
                fixed = self.dm.is_fixed_auto(text, f"{start.strftime('%Y-%m-%d')}/{start.hour}")
                lock = lock or fixed
                locked = locked or lock
                if not (fixed and text and draft is None and not wait and not (enabled and start <= now < end)):
                    all_fixed = False
                else:
                    auto_text = text
                cells_out.append({
                    "i": i,
                    "text": shown_text,
                    "disabled": not (enabled and done and not lock),
                    "wait": wait,
                })
            ended = end <= now or (split and start + timedelta(minutes=30) <= now)
            is_wait = awaiting is not None and start <= awaiting < end
            is_now = enabled and start <= now < end
            if seed is None or shown:
                label = tr("昨日 23:00") if h == 0 else f"{start.hour:02d}:00"
            else:
                label = "???"
            if seed is not None and not shown:
                pass
            elif is_now:
                label += tr("   ◂ 现在")
            elif is_wait:
                label += tr("   ◂ 待填写")
            elif locked:
                label += "   🔒"
            tone = "accent" if (is_wait or is_now) else ("active" if (enabled and ended and not locked) else "")
            raw_rows.append({
                "h": h, "start": start, "end": end,
                "label": label, "label_tone": tone, "cells": cells_out,
                "auto_merge": bool(all_fixed and auto_text and (seed is None or shown)),
                "auto_text": auto_text,
            })

        # 仅在展示层合并连续相同的固定自动记录（睡眠/上学/工作/外出/休息），底层仍按小时存储。
        rows_out = []
        idx = 0
        while idx < len(raw_rows):
            cur = raw_rows[idx]
            if cur["auto_merge"]:
                end_idx = idx + 1
                while (end_idx < len(raw_rows)
                       and raw_rows[end_idx]["auto_merge"]
                       and raw_rows[end_idx]["auto_text"] == cur["auto_text"]):
                    end_idx += 1
                span = end_idx - idx
                s_h = cur["start"]
                e_h = raw_rows[end_idx - 1]["end"]
                start_lbl = tr("昨日 23:00") if cur["h"] == 0 else f"{s_h.hour:02d}:00"
                end_lbl = f"{e_h.hour:02d}:00" if e_h.hour != 0 else "24:00"
                if span >= 2:
                    rows_out.append({
                        "h": cur["h"],
                        "hours": [r["h"] for r in raw_rows[idx:end_idx]],
                        "merged": True,
                        "label": f"{start_lbl} – {end_lbl}",
                        "label_tone": "auto",
                        "auto_text": cur["auto_text"],
                        "span": span,
                        "cells": [],
                    })
                    idx = end_idx
                    continue
            rows_out.append({
                "h": cur["h"],
                "hours": [cur["h"]],
                "merged": False,
                "auto_single": cur["auto_merge"],
                "auto_text": cur["auto_text"],
                "label": cur["label"],
                "label_tone": "auto" if cur["auto_merge"] else cur["label_tone"],
                "cells": cur["cells"],
            })
            idx += 1

        for h, i, draft in pending:
            self.after_idle(self._commit_text, h, i, draft, False)

        return {
            "colors": config.web_theme_payload("log"),
            "title": tr("📝  整点记录"),
            "settings_label": tr("⚙  设置"),
            "enabled": enabled,
            "state_text": tr("当前: {state}").format(state=tr("开启") if enabled else tr("关闭_状态")),
            "date_text": tr("{date}(今天)").format(date=self.view_date) + ("" if enabled else tr("   ·  记录已关闭")),
            "rows": rows_out,
            "scroll_seq": self._scroll_seq,
            "scroll_row": self._scroll_row,
            "focus_cell": self._focus_cell,
        }

    def _cell(self, h: int, i: int):
        s = self._slot_start(h)
        if self._split.get(h):
            a = s + timedelta(minutes=30 * i)
            return a, a + timedelta(minutes=30)
        return s, s + timedelta(hours=1)

    def _commit_text(self, h: int, i: int, raw_text: str, enter: bool = False):
        if h < 0 or h >= 24:
            return None
        now = datetime.now()
        split = bool(self._split.get(h))
        a, b = self._cell(h, i)
        start = self._slot_start(h)
        cur = self._get(h, i if split else None)
        if not self.dm.hour_enabled or b > now:
            return None
        if self.locked(a, b, cur, now) or self.dm.is_fixed_auto(cur, f"{start.strftime('%Y-%m-%d')}/{start.hour}"):
            return None
        text = str(raw_text or "").strip()
        if text != cur:
            if text and self.sealed(a, b):
                if not enter:
                    self._drafts[(h, i)] = raw_text
                    return None
                import toast
                if not toast.ask(tr("确认修改这个格子吗?") + "\n" + tr("记录封锁: 填写后就不能再修改了.") + "\n\n" + text,
                                 title=tr("确认修改"), ok_text=tr("确认修改")):
                    self._drafts[(h, i)] = raw_text
                    return False
            self._drafts.pop((h, i), None)
            was = cur
            s = self._slot_start(h)
            if split:
                self.dm.set_half_text(s.strftime('%Y-%m-%d'), s.hour, i, text)
            else:
                self.dm.set_hour_text(s.strftime('%Y-%m-%d'), s.hour, text)
            if self.on_text_changed:
                self.on_text_changed()
            if text and not str(was or "").strip():
                self.on_filled()
            self.refresh()
        return True

    def _handle_web_action(self, body: dict) -> dict:
        atype = str(body.get("type") or "")
        if atype == "open_settings":
            self.after(0, self._open_settings)
            return {"ok": True}
        if atype == "commit":
            try:
                h = int(body.get("h", -1))
                i = int(body.get("i", 0))
                raw_text = str(body.get("text") or "")
                enter = bool(body.get("enter", False))
                res = self._commit_text(h, i, raw_text, enter=enter)
                return {
                    "ok": res is not False,
                    "cancelled": res is False,
                    "state": self._build_web_state(),
                }
            except Exception as e:
                return {"ok": False, "error": str(e) or type(e).__name__}
        return {"ok": False, "error": f"unknown_action:{atype}"}

    def _open_settings(self):
        if self.on_open_settings:
            self.on_open_settings()

    def _slot_start(self, row: int) -> datetime:
        """第 row 行对应那一小时的开始时刻(数据按开始时刻存)."""
        d0 = datetime.strptime(self.view_date, '%Y-%m-%d')
        return d0 + timedelta(hours=row - 1)

    def _row_of(self, slot: datetime) -> int:
        d0 = datetime.strptime(self.view_date, '%Y-%m-%d')
        return int((slot - d0).total_seconds() // 3600) + 1

    def _get(self, row: int, half=None) -> str:
        s = self._slot_start(row)
        if half is not None:
            return self.dm.get_half_text(s.strftime('%Y-%m-%d'), s.hour, half)
        return self.dm.get_hour_text(s.strftime('%Y-%m-%d'), s.hour)

    def refresh(self):
        if self._destroyed:
            return
        self.view_date = self.dm.today_date
        if self._web_server is not None:
            self._web_server.notify("update")

    def show(self):
        self._visible = True
        aw = self.dm.awaiting_slot()
        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        self.view_date = self.dm.today_date
        row = min(max(self._row_of(aw if aw else now), 0), 23)
        self._scroll_seq += 1
        self._scroll_row = row
        if aw:
            split = self.split(self._slot_start(row))
            self._focus_cell = f"{row}:{1 if (split and aw.minute >= 30) else 0}"
        else:
            self._focus_cell = ""
        if self._web_server is not None:
            self._web_server.start()
        self.refresh()

    def hide(self):
        self._visible = False
