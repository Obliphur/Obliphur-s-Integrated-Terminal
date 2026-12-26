"""指令 (MECHANICS 22, 都市之意主题独占): 抽取 / 计时 / 刻痕 / 奖励休息.

从 app.py 的 BreakTimerApp 拆出来的 mixin: 状态都在 self 上, 这里只放方法.
界面在 pages/prescript_page.py, 规则在 prescript.py.
"""

import random
import sys
import time
from datetime import datetime, timedelta

from comm import comm_data
import config
from config import COLORS, IDLE, ON_BREAK, RUNNING


class PrescriptMixin:
    # ---- 指令 (Prescript, 都市之意主题独占) ----

    def _prescript_enabled(self) -> bool:
        return getattr(config, "THEME", "") == "urban_will"

    def _today_hours_live(self) -> float:
        """今天的专注小时数, 包括正在进行、还没记进 study_log 的这一段.
        暂停的时段当作专注 (MECHANICS 6.9): 按完整的墙上时间算, 不扣倒退的部分."""
        hours = float(self.dm.get_today_hours())
        if self.state == RUNNING and self.start_wall is not None:
            now = datetime.now()
            start = max(self.start_wall,
                        now.replace(hour=0, minute=0, second=0, microsecond=0))
            if now > start:
                hours += (now - start).total_seconds() / 3600.0
        return hours

    def _prescript_tick(self):
        self.prescript_job = None
        try:
            if not self.dm.resetting:
                self.prescripts.tick()
            self._sync_prescript_marks()
        except Exception as e:
            self._log_window(f"ERROR    prescript tick {type(e).__name__}: {e}")
        if not self.shutting_down:
            self.prescript_job = self.root.after(1000, self._prescript_tick)

    def _prescript_page_event(self, on: bool):
        """别的设备进入 / 退出了指令页 (同步来的事件): 本机跟着进入 / 退出 (只在都市之意主题下, MECHANICS 22.8)."""
        if self.shutting_down or not self._prescript_enabled() or "prescript" not in self.pages:
            return
        cur = getattr(self, "current_page", "")
        self._page_from_sync = True
        try:
            if on and cur != "prescript" and self.sleep_since is None:
                self.show_page("prescript")
            elif not on and cur == "prescript":
                self._exit_prescript()
        finally:
            self._page_from_sync = False

    def _exit_prescript(self):
        back = getattr(self, "_prescript_back", "timer")
        self.show_page(back if back in self.pages and back != "prescript" else "timer")

    def _prescript_remaining_rest(self) -> float:
        """用户剩余的休息时间 (秒): 正在休息是这次休息的倒计时, 否则是积攒的休息时间 (指令 III 按它的 50% 算)."""
        if self.state == ON_BREAK:
            return max(0, int(self.countdown_seconds))
        return max(0, int(self.break_carry))

    def _prescript_hour_log(self) -> str:
        """今天的整点记录, 一行一小时 ("09:00  内容"); 没有启用整点记录就是空白 (X 词条输入框的第一段)."""
        if not self.dm.hour_enabled:
            return ""
        today = datetime.now().strftime("%Y-%m-%d")
        lines = []
        for hour in range(24):
            text = self.dm.get_hour_text(today, hour)
            if text:
                lines.append(f"{hour:02d}:00  {text}")
        return "\n".join(lines)

    def _prescript_focus_log(self) -> str:
        """今天每一段专注的时间段, 一行一段 ("09:05-09:55 专注 (50 分钟)"; 还在进行的一段写到此刻); 没有就是空白 (X 词条输入框的第二段)."""
        now = datetime.now()
        intervals = [x for x in self.dm.day_intervals(now, self._calendar_live(), now) if x[0] == "study"]
        return "\n".join(comm_data.interval_lines(intervals, now, live_word=""))

    def _prescript_changed(self):
        self._sync_prescript_marks()
        page = getattr(self, "pages", {}).get("prescript")
        if page is None:
            return
        try:
            page.refresh()
        except Exception:
            pass

    def _prescript_completed(self):
        """完成了一条指令: 随机放一个指令音效 (和领取时的"滴答"是同一批)."""
        if not self._prescript_enabled() or sys.platform != "win32":
            return
        now = time.monotonic()
        if now - self._last_complete_sound < 0.5:        # 同一秒完成好几条只响一次
            return
        self._last_complete_sound = now
        import sound_effects
        sound_effects.play("PRESCRIPT_COMPLETE_SOUND", self.dm.data_dir)

    def _prescript_mark_image(self):
        return None

    def _prescript_mark_wanted(self) -> frozenset:
        if not self._prescript_enabled():
            return frozenset()
        marks = self.prescripts.marks()
        want = set()
        if "focus" in marks and self.state in (IDLE, ON_BREAK) and self.behavior.active() is None:
            want.add("btn_action")
        if "break" in marks and self.state != ON_BREAK:
            want.add("btn_break")
        if "contract" in marks:
            want.add("nav:contract")
        if "stats" in marks:
            want.add("nav:stats")
        return frozenset(want)

    def _sync_prescript_marks(self):
        self._marks_shown = self._prescript_mark_wanted()

    def _grant_prescript_rest(self, seconds: int, code: str = ""):
        """指令给的休息时间: 正在休息就加进这次休息, 否则存进积攒的休息时间."""
        seconds = max(0, int(seconds))
        if seconds <= 0 or self.dm.resetting:
            return
        self._log_notice(f"PRESCRIPT +{seconds}s {code}".rstrip())
        if self.state == ON_BREAK:
            self.countdown_seconds += seconds
            if self.break_end_wall is not None:
                self.break_end_wall += timedelta(seconds=seconds)
            self._save_timer_state()
        else:
            self._set_break_carry(self.break_carry + seconds)
            if self.state == IDLE and hasattr(self, "lbl_sub"):
                try:
                    self.lbl_sub.config(text=self._idle_sub_text())
                except Exception:
                    pass
