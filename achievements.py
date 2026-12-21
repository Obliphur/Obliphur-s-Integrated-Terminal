"""
成就 (MECHANICS.md 第 17 节): 条件判定和存档. 界面在 pages/achievements_page.py.

存档 achievements.json: 第一次启动的时刻, 达成了哪些 (什么时候), 还没被关掉的达成提示.
不显示进度; 触发条件只写在这里, 不显示在界面上.
"""

import os
import json
from datetime import datetime, timedelta

import config
from data_manager import split_items
import securefile


# (id, 名字, 达成后显示的文字, 是否隐藏, 作者留下的文字)
# 名字是英文的不翻译 (中文界面和英文界面都一样).
ACHIEVEMENTS = [
    ("awake", "苏醒", "Hello World", False, ""),
    ("day1", "新晋主管", "你已经度过了与OIT相伴的第一天", False, ""),
    ("setup_done", "正式主管", "你完成了试用期", False, ""),
    ("day7", "第七天", "你已经在专注条件下完成了一周的工作.", False, ""),
    ("day14", "半月同行", "两周过去,节奏已经刻进了日常.", False, ""),
    ("day30", "优秀主管", "你在OIT的陪伴下完成了一个月的工作", False, ""),
    ("day50", "半百之约", "五十天了,你依然坐在这张控制台前.", False, ""),
    ("day100", "百日的思索与决策", "一百天以来,您不断战斗着", False, ""),
    ("day180", "半载守望", "半年光阴流转,而你的专注未曾停歇.", False, ""),
    ("day365", "一年的鏖战与守望", "一年以来,您的战斗不曾终止,也将继续.", False, ""),
    ("day500", "五百日纪元", "五百个日夜,足以把习惯锻造成本能.", True, ""),
    ("day1000", "千日传奇", "一千天.你已经是这台终端真正的传奇.", True, ""),
    # ---- 单日与累计专注 ----
    ("study1", "初次启航", "你第一次在一天内学习了1h,千里之行始于足下.", False, ""),
    ("study4", "专注", "你第一次在一天内学习了4h.", False, ""),
    ("study6", "渐入佳境", "你在一天内学习了6h,专注力已经稳稳在线.", False, ""),
    ("study8", "高效专注", "你在一天内学习了8h,是一个相对比较长的时间.", False, ""),
    ("study10", "十小时战线", "单日专注突破10h,今天的你火力全开.", False, ""),
    ("study12", "overload", "你在一天内学习了12h.这真的是人类可以做到的吗?", True, ""),
    ("study14", "Limit Break", "你在一天内学习了14h.请立刻去休息,这是主管的命令!", True, ""),
    ("total10", "小试牛刀", "累计专注满10h,引擎预热完毕.", False, ""),
    ("total50", "五十小时碑", "累计专注满50h,量变正在悄然发生.", False, ""),
    ("total100", "百时殿堂", "累计专注突破100h!你已经迈过了第一道大关.", False, ""),
    ("total500", "五百小时大师", "累计专注500h,时间的复利已经站在你这边.", False, ""),
    ("total1000", "千时宗师", "累计专注1000h.向你致敬,真正的时间主宰.", True, ""),
    # ---- 连胜、周月与勤勉 ----
    ("streak3", "三日连胜", "连续3天每天专注至少2h,好状态要保持住.", False, ""),
    ("streak7", "七日不熄", "连续7天每天专注至少2h,一整周都没掉链子!", False, ""),
    ("streak14", "双周连贯", "连续14天每天专注至少2h,自律成了你的呼吸.", False, ""),
    ("streak30", "满月连击", "连续30天每天专注至少2h,无懈可击的坚持.", True, ""),
    ("week30", "充实一周", "同一周内累计专注30h,这周过得相当扎实.", False, ""),
    ("week50", "高压周报", "同一周内累计专注50h,你的周报一定闪闪发光.", True, ""),
    ("month100", "百时月度", "单月累计专注100h,稳扎稳打的一个月.", False, ""),
    ("month240", "月度杰出主管", "你在一个月内每天的平均专注时长超过8h,congratulations!", True, ""),
    ("active_days30", "三十日耕耘", "累计有30天留下专注足迹,日积月累的力量.", False, ""),
    # ---- 危机合约 ----
    ("duel1", "第一次对决", "你完成了第一次危机合约", False, ""),
    ("contract5", "合约常客", "累计完成5次危机合约,你已经摸清了门道.", False, ""),
    ("contract15", "百战老兵", "累计完成15次危机合约,风浪于你已是常态.", False, ""),
    ("contract50", "天灾克星", "累计完成50次危机合约,没有危机能拦住你.", True, ""),
    ("calamity7", "毋畏天灾", "你在一周内总共完成了7次危机合约", False, ""),
    ("contract_lv10", "十级试炼", "完成了危机等级10及以上的合约,真正的挑战才刚开始.", False, ""),
    ("contract_lv18", "旧约镀层", "完成了危机等级18及以上的合约!这枚镀层实至名归.", False, ""),
    ("contract_lv25", "深渊行者", "完成了危机等级25及以上的合约,常人望尘莫及的高度.", True, ""),
    ("summit", "登顶", "我们是冠军!", True, ""),
    ("contract_flawless", "完美行动", "零违规完成一次危机合约,干净利落!", False, ""),
    ("contract_uncut", "寸步不让", "未削减任何词条,以原始等级完成危机等级10及以上合约.", False, ""),
    ("contract_streak3", "三连凯旋", "连续完成3次危机合约且中途没有失败.", False, ""),
    ("contract_comeback", "绝境翻盘", "在一次合约失败后,下一次立刻成功拿下!", True, ""),
    # ---- 整点记录与作息 ----
    ("log_day1", "时光书记官", "第一次在整点记录下自己的一小时.", False, ""),
    ("log_day7", "周记达成", "累计7天留下过整点活动记录.", False, ""),
    ("log_day30", "月度档案员", "累计30天留下过整点活动记录,你把日子过成了档案.", False, ""),
    ("full_day24", "全天候档案", "某一天24个小时全部都有整点记录,滴水不漏!", False, ""),
    ("multitask_hour", "多线程人类", "在同一个小时里同时记录了3项以上活动.", False, ""),
    ("variety10", "多彩人生", "累计记录过10种不同的整点活动.", False, ""),
    ("sleep10", "冬眠", "睡了10h以上...", False, ""),
    ("sleep12", "深度冬眠", "一天内睡了12h以上,看来是真的累坏了...", True, ""),
    # ---- 休息囤积与特殊时刻 ----
    ("hamster1", "小松鼠", "积攒了1小时的休息时间,留着慢慢享用吧.", False, ""),
    ("hamster", "仓鼠", "你奇迹般地攒够了三个小时的休息.", True, ""),
    ("hamster5", "时间银行家", "积攒了5小时的休息时间!你到底攒了多久?", True, ""),
    ("night_owl", "守夜人", "在凌晨2点到5点之间依然点亮着终端.", True, ""),
    ("early_bird", "晨光序曲", "在清晨5点到7点之间开启了新的一天.", False, ""),
    ("weekend_warrior", "周末不打烊", "在周六或周日单日专注达到6h,假期也在悄悄变强.", False, ""),
    ("new_year_focus", "岁首明灯", "在1月1日留下了专注记录,新年第一天就元气满满!", True, ""),
]
BY_ID = {a[0]: a for a in ACHIEVEMENTS}
SLEEP_WORD = "sleeping"
SLEEP_WORDS = (SLEEP_WORD, "睡眠")
SUMMIT_LEVEL = 38          # "登顶": 完成危机等级 (结束时) 不低于这个的合约
HAMSTER_SECONDS = 3 * 3600  # "仓鼠": 积攒的休息时间达到 3 小时
WEEK_CONTRACTS = 7         # "毋畏天灾": 同一周 (周一 0 点起) 完成的合约数
MONTH_HOURS = 240          # "月度杰出主管": 某一个月的学习时长合计
LOG_FILES = ("settings_changes.log", "net_requests.log", "window_guard.log")


def is_english_name(name: str) -> bool:
    return all(ord(ch) < 128 for ch in name)


class Facts:
    """判定用的数据. study: {日期: 小时} (所有设备合计); hours: {日期: {小时: 内容}};
    contracts: 结束了的合约 (contract/ 的 history); carry: 积攒的休息时间 (秒)."""

    def __init__(self, now: datetime, first: datetime, in_setup: bool, study: dict, hours: dict,
                 contracts=None, carry: float = 0):
        self.now, self.first, self.in_setup = now, first, in_setup
        self.study, self.hours = study, hours
        self.contracts = contracts or []
        self.carry = float(carry or 0)


def sleep_hours(day: dict) -> float:
    """一天的整点记录里 Sleeping 一共占了几小时 (一小时多项活动时均分, 不分大小写)."""
    total = 0.0
    for text in (day or {}).values():
        items = split_items(text)
        if items:
            total += sum(1 for it in items if it.casefold() in SLEEP_WORDS) / len(items)
    return total


def _since(days: int):
    """按日期算, 在 00:00 达成: 第一次启动那天之后的第 days 个 00:00."""
    return lambda f: (f.now.date() - f.first.date()).days >= days


def _study(hours: float):
    return lambda f: any(float(v or 0) >= hours - 1e-6 for v in f.study.values())


def _sleep(hours: float):
    return lambda f: any(sleep_hours(day) >= hours - 1e-6 for day in f.hours.values())


def _completed(f):
    return [h for h in f.contracts if h.get("result") == "completed"]


def _week_contracts(f) -> bool:
    """同一周 (周一 0 点到周日 24 点, 按结束时刻) 完成了 WEEK_CONTRACTS 个合约."""
    weeks = {}
    for h in _completed(f):
        t = _parse(h.get("end"))
        if t:
            w = t.isocalendar()[:2]
            weeks[w] = weeks.get(w, 0) + 1
    return any(n >= WEEK_CONTRACTS for n in weeks.values())


def _parse_day(ds):
    try:
        return datetime.strptime(str(ds)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _total_study(hours: float):
    return lambda f: sum(float(v or 0) for v in f.study.values()) >= hours - 1e-6


def _study_streak(days: int, min_hours: float = 2.0):
    """连续 days 个自然日每天专注至少 min_hours 小时."""
    def check(f):
        valid = sorted({d for ds, v in f.study.items()
                        if float(v or 0) >= min_hours - 1e-6 and (d := _parse_day(ds)) is not None})
        run = 0
        prev = None
        for d in valid:
            run = run + 1 if prev is not None and (d - prev).days == 1 else 1
            if run >= days:
                return True
            prev = d
        return False
    return check


def _week_study(hours: float):
    """同一周 (ISO 周) 学习时长合计达到 hours."""
    def check(f):
        weeks = {}
        for ds, v in f.study.items():
            d = _parse_day(ds)
            if d is not None:
                w = d.isocalendar()[:2]
                weeks[w] = weeks.get(w, 0.0) + float(v or 0)
        return any(val >= hours - 1e-6 for val in weeks.values())
    return check


def _month_study(hours: float):
    """某一个月的学习时长合计达到 hours (所有设备合计)."""
    def check(f):
        months = {}
        for ds, v in f.study.items():
            months[str(ds)[:7]] = months.get(str(ds)[:7], 0.0) + float(v or 0)
        return any(v >= hours - 1e-6 for v in months.values())
    return check


def _contract_level(lv: int):
    return lambda f: any(h.get("result") == "completed" and int(h.get("level") or 0) >= lv for h in f.contracts)


def _contract_count(n: int):
    return lambda f: len(_completed(f)) >= n


def _sorted_contracts(f):
    return sorted(f.contracts, key=lambda h: str(h.get("end") or ""))


def _contract_streak(n: int):
    """按结束时刻排序的合约历史中, 连续完成 n 次且中途无失败."""
    def check(f):
        run = 0
        for h in _sorted_contracts(f):
            if h.get("result") == "completed":
                run += 1
                if run >= n:
                    return True
            else:
                run = 0
        return False
    return check


def _contract_comeback(f) -> bool:
    """在一次合约失败后, 下一次立刻完成."""
    prev_failed = False
    for h in _sorted_contracts(f):
        res = h.get("result")
        if prev_failed and res == "completed":
            return True
        prev_failed = (res == "failed")
    return False


def _contract_uncut(f) -> bool:
    """未削减任何词条, 以原始等级完成危机等级 10 及以上合约."""
    for h in _completed(f):
        lv = int(h.get("level") or 0)
        orig = int(h.get("orig_level") if h.get("orig_level") is not None else lv)
        if lv >= 10 and orig >= 10 and lv >= orig and not h.get("cut"):
            return True
    return False


def _logged_days(f) -> int:
    return sum(1 for day in f.hours.values()
               if any(split_items(t) for t in (day or {}).values()))


def _full_day24(f) -> bool:
    return any(all(split_items((day or {}).get(str(h), "")) for h in range(24))
               for day in f.hours.values())


def _multitask_hour(f) -> bool:
    return any(len(split_items(t)) >= 3 for day in f.hours.values() for t in (day or {}).values())


def _activity_variety(f) -> int:
    seen = set()
    for day in f.hours.values():
        for t in (day or {}).values():
            for it in split_items(t):
                seen.add(it.casefold())
    return len(seen)


def _weekend_study(hours: float):
    def check(f):
        for ds, v in f.study.items():
            if float(v or 0) >= hours - 1e-6:
                d = _parse_day(ds)
                if d is not None and d.weekday() >= 5:
                    return True
        return False
    return check


def _new_year_focus(f) -> bool:
    return any(str(ds)[5:10] == "01-01" and float(v or 0) >= 1.0 - 1e-6 for ds, v in f.study.items())


CHECKS = {
    "awake": lambda f: True,
    "day1": _since(1),
    "setup_done": lambda f: not f.in_setup,
    "day7": _since(7),
    "day14": _since(14),
    "day30": _since(30),
    "day50": _since(50),
    "day100": _since(100),
    "day180": _since(180),
    "day365": _since(365),
    "day500": _since(500),
    "day1000": _since(1000),
    "study1": _study(1),
    "study4": _study(4),
    "study6": _study(6),
    "study8": _study(8),
    "study10": _study(10),
    "study12": _study(12),
    "study14": _study(14),
    "total10": _total_study(10),
    "total50": _total_study(50),
    "total100": _total_study(100),
    "total500": _total_study(500),
    "total1000": _total_study(1000),
    "streak3": _study_streak(3, 2.0),
    "streak7": _study_streak(7, 2.0),
    "streak14": _study_streak(14, 2.0),
    "streak30": _study_streak(30, 2.0),
    "week30": _week_study(30),
    "week50": _week_study(50),
    "month100": _month_study(100),
    "month240": _month_study(MONTH_HOURS),
    "active_days30": lambda f: sum(1 for v in f.study.values() if float(v or 0) > 1e-6) >= 30,
    "duel1": _contract_count(1),
    "contract5": _contract_count(5),
    "contract15": _contract_count(15),
    "contract50": _contract_count(50),
    "calamity7": _week_contracts,
    "contract_lv10": _contract_level(10),
    "contract_lv18": _contract_level(18),
    "contract_lv25": _contract_level(25),
    # 完成了危机等级 38 及以上的合约 (按结算时的等级, MECHANICS 18)
    "summit": _contract_level(SUMMIT_LEVEL),
    "contract_flawless": lambda f: any(h.get("result") == "completed" and int(h.get("violations") or 0) == 0 for h in f.contracts),
    "contract_uncut": _contract_uncut,
    "contract_streak3": _contract_streak(3),
    "contract_comeback": _contract_comeback,
    "log_day1": lambda f: _logged_days(f) >= 1,
    "log_day7": lambda f: _logged_days(f) >= 7,
    "log_day30": lambda f: _logged_days(f) >= 30,
    "full_day24": _full_day24,
    "multitask_hour": _multitask_hour,
    "variety10": lambda f: _activity_variety(f) >= 10,
    "sleep10": _sleep(10),
    "sleep12": _sleep(12),
    "hamster1": lambda f: f.carry >= 3600,
    "hamster": lambda f: f.carry >= HAMSTER_SECONDS,
    "hamster5": lambda f: f.carry >= 5 * 3600,
    "night_owl": lambda f: 2 <= f.now.hour < 5,
    "early_bird": lambda f: 5 <= f.now.hour < 7,
    "weekend_warrior": _weekend_study(6.0),
    "new_year_focus": _new_year_focus,
}


def _parse(text):
    try:
        return datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None


def guess_first_launch(data_dir: str, setup_until, day_keys, now: datetime = None) -> datetime:
    """第一次有成就存档时 (新安装, 或者从没有成就的旧版本升级上来) 估计第一次启动的时刻:
    配置期的开始, 只追加的流水里最早的一行, 最早一天的记录, 取最早的."""
    now = now or datetime.now()
    out = [now]
    if setup_until:
        out.append(setup_until - timedelta(hours=float(getattr(config, "SETUP_HOURS", 72))))
    for name in LOG_FILES:
        try:
            with securefile.open(os.path.join(data_dir, name), "r", encoding="utf-8") as f:
                line = f.readline()
            out.append(datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
        except (OSError, ValueError):
            pass
    for ds in day_keys or ():
        try:
            out.append(datetime.strptime(str(ds)[:10], "%Y-%m-%d"))
        except ValueError:
            pass
    return min(out)


class AchievementStore:
    def __init__(self, data_dir: str, guess_first=None):
        self.path = os.path.join(data_dir, "achievements.json")
        self.first: datetime = None
        self.unlocked = {}            # id -> 达成时刻 (iso)
        self.unseen = []              # 达成提示还没被关掉的 (按达成顺序)
        self.blocked = lambda: False  # 重置中: 不再写文件
        fresh = not os.path.exists(self.path)
        self._load()
        if fresh or self.first is None:
            self.first = guess_first() if guess_first else datetime.now()
            self.save()

    def _load(self):
        try:
            with securefile.open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict):
            return
        self.first = _parse(d.get("first_launch"))
        self.unlocked = {k: str(v) for k, v in (d.get("unlocked") or {}).items()
                         if k in BY_ID and _parse(v)}
        self.unseen = [k for k in (d.get("unseen") or []) if k in self.unlocked]

    def save(self):
        if self.blocked():
            return
        try:
            tmp = self.path + ".tmp"
            with securefile.open(tmp, "w", encoding="utf-8") as f:
                json.dump({"first_launch": self.first.isoformat(timespec="seconds"),
                           "unlocked": self.unlocked, "unseen": self.unseen},
                          f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def at(self, aid: str):
        return _parse(self.unlocked.get(aid))

    def check(self, facts: Facts) -> list:
        """按现在的数据判定一遍, 返回这次新达成的 id."""
        new = []
        for aid, *_ in ACHIEVEMENTS:
            if aid in self.unlocked:
                continue
            try:
                ok = CHECKS[aid](facts)
            except Exception:
                ok = False
            if ok:
                self.unlocked[aid] = facts.now.isoformat(timespec="seconds")
                self.unseen.append(aid)
                new.append(aid)
        if new:
            self.save()
        return new

    def merge(self, changes: dict) -> list:
        """设备同步: 别的设备达成的也算本机达成 (达成时刻取最早的). 返回本机新达成的 id.
        同步来的"删除"不理会: 达成了就不会再取消."""
        new = []
        changed = False
        for aid, val in (changes or {}).items():
            t = _parse(val)
            if aid not in BY_ID or t is None:
                continue
            cur = self.at(aid)
            if cur is None:
                self.unlocked[aid] = t.isoformat(timespec="seconds")
                self.unseen.append(aid)
                new.append(aid)
                changed = True
            elif t < cur:
                self.unlocked[aid] = t.isoformat(timespec="seconds")
                changed = True
        if changed:
            self.save()
        return new

    def mark_seen(self, aid: str):
        if aid in self.unseen:
            self.unseen.remove(aid)
            self.save()

    def doc(self) -> dict:
        """同步用的文档: {id: 达成时刻}."""
        return dict(self.unlocked)


def _selftest():
    import tempfile
    d = tempfile.mkdtemp()
    with securefile.open(os.path.join(d, "settings_changes.log"), "w", encoding="utf-8") as f:
        f.write("2026-01-02 03:04:05  SETUP period ended by user\n")
    now = datetime(2026, 1, 20, 12, 0, 0)
    first = guess_first_launch(d, None, ["2026-01-05"], now)
    assert first == datetime(2026, 1, 2, 3, 4, 5), first
    s = AchievementStore(d, lambda: first)
    hours = {"2026-01-10": {str(h): "Sleeping" for h in range(9)},
             "2026-01-11": {**{str(h): "sleeping" for h in range(9)}, "9": "Sleeping/学习", "10": "SLEEPING/吃饭"}}
    got = s.check(Facts(now, first, False, {"2026-01-03": 4.2}, hours))
    assert set(got) == {"awake", "day1", "setup_done", "day7", "day14", "study1", "study4", "sleep10", "log_day1"}, got
    assert s.check(Facts(now, first, False, {}, {})) == []
    assert sleep_hours(hours["2026-01-10"]) == 9
    s2 = AchievementStore(d)
    assert s2.first == first and set(s2.unlocked) == set(got) and s2.unseen == got
    assert s2.merge({"study8": "2026-01-05T10:00:00", "awake": "2025-12-31T00:00:00",
                     "nope": "2026-01-01T00:00:00", "day30": None}) == ["study8"]
    assert s2.at("awake") == datetime(2025, 12, 31)
    late = datetime(2026, 3, 1, 23, 59)
    f = Facts(datetime(2026, 3, 2, 0, 0, 1), late, True, {}, {})
    assert CHECKS["day1"](f) and not CHECKS["day7"](f)
    assert not CHECKS["day1"](Facts(datetime(2026, 3, 1, 23, 59, 59), datetime(2026, 3, 1, 0, 0), True, {}, {}))
    s2.mark_seen("awake")
    assert "awake" not in AchievementStore(d).unseen
    assert is_english_name("overload") and not is_english_name("苏醒")
    # 登顶: 完成危机等级 38 及以上的合约
    f24 = Facts(datetime(2026, 1, 1), datetime(2026, 1, 1), False, {}, {},
                [{"result": "completed", "level": 37}, {"result": "failed", "level": 39}])
    assert not CHECKS["summit"](f24)
    f25 = Facts(datetime(2026, 1, 1), datetime(2026, 1, 1), False, {}, {}, [{"result": "completed", "level": 38}])
    assert CHECKS["summit"](f25)
    # 仓鼠 / 第一次对决 / 毋畏天灾 / 月度杰出主管
    z = datetime(2026, 1, 1)
    assert not CHECKS["hamster"](Facts(z, z, False, {}, {}, carry=3 * 3600 - 1))
    assert CHECKS["hamster"](Facts(z, z, False, {}, {}, carry=3 * 3600))
    assert CHECKS["duel1"](f25) and not CHECKS["duel1"](Facts(z, z, False, {}, {}, [{"result": "failed"}]))
    six = [{"result": "completed", "end": f"2026-10-{d:02d}T12:00:00"} for d in (12, 13, 14, 15, 16, 18)]
    assert not CHECKS["calamity7"](Facts(z, z, False, {}, {}, six + [{"result": "failed", "end": "2026-10-17T12:00:00"}]))
    assert not CHECKS["calamity7"](Facts(z, z, False, {}, {}, six + [{"result": "completed", "end": "2026-10-19T00:00:01"}]))
    assert CHECKS["calamity7"](Facts(z, z, False, {}, {}, six + [{"result": "completed", "end": "2026-10-18T23:59:00"}]))
    oct_ = {f"2026-10-{d:02d}": 8.0 for d in range(1, 31)}
    assert CHECKS["month240"](Facts(z, z, False, oct_, {}))
    assert not CHECKS["month240"](Facts(z, z, False, {**oct_, "2026-10-30": 7.9}, {}))
    # 新增成就覆盖检查: 每个定义都有对应判定函数
    assert set(BY_ID) == set(CHECKS) and len(ACHIEVEMENTS) == 61, len(ACHIEVEMENTS)
    assert CHECKS["streak30"](Facts(z, z, False, oct_, {}))
    assert CHECKS["active_days30"](Facts(z, z, False, oct_, {}))
    assert CHECKS["week50"](Facts(z, z, False, oct_, {}))
    assert CHECKS["month100"](Facts(z, z, False, oct_, {}))
    assert CHECKS["weekend_warrior"](Facts(z, z, False, {"2026-10-03": 6.0}, {}))
    assert not CHECKS["weekend_warrior"](Facts(z, z, False, {"2026-10-05": 8.0}, {}))
    assert CHECKS["new_year_focus"](Facts(z, z, False, {"2026-01-01": 1.0}, {}))
    assert CHECKS["full_day24"](Facts(z, z, False, {}, {"2026-01-01": {str(h): "学习" for h in range(24)}}))
    assert CHECKS["multitask_hour"](Facts(z, z, False, {}, {"2026-01-01": {"9": "学习/喝茶/听歌"}}))
    assert CHECKS["variety10"](Facts(z, z, False, {}, {"2026-01-01": {str(h): f"act{h}" for h in range(10)}}))
    assert CHECKS["contract_streak3"](Facts(z, z, False, {}, {}, [
        {"result": "completed", "end": "2026-10-01T10:00:00"},
        {"result": "completed", "end": "2026-10-02T10:00:00"},
        {"result": "completed", "end": "2026-10-03T10:00:00"},
    ]))
    assert CHECKS["contract_comeback"](Facts(z, z, False, {}, {}, [
        {"result": "failed", "end": "2026-10-01T10:00:00"},
        {"result": "completed", "end": "2026-10-02T10:00:00"},
    ]))
    assert CHECKS["contract_uncut"](Facts(z, z, False, {}, {}, [
        {"result": "completed", "level": 10, "orig_level": 10, "cut": {}},
    ]))
    assert not CHECKS["contract_uncut"](Facts(z, z, False, {}, {}, [
        {"result": "completed", "level": 10, "orig_level": 12, "cut": {"t1": 2}},
    ]))
    assert CHECKS["night_owl"](Facts(datetime(2026, 1, 1, 3, 30), z, False, {}, {}))
    assert CHECKS["early_bird"](Facts(datetime(2026, 1, 1, 6, 0), z, False, {}, {}))
    assert CHECKS["hamster1"](Facts(z, z, False, {}, {}, carry=3600))
    assert CHECKS["hamster5"](Facts(z, z, False, {}, {}, carry=5 * 3600))
    print("achievements selftest ok")


if __name__ == "__main__":
    _selftest()
