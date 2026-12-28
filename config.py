

import sys
import os
import re
import math
import threading
from datetime import datetime, timedelta

if sys.platform == "win32":
    import ctypes

import tempstore
tempstore.install_default()          # 临时文件都装进 %TEMP%\OIT\misc, 不再散在系统临时目录 (tempstore.py)
tempstore.autosession()              # 直接 python xxx.py 跑自检 / 工具脚本时, 临时文件进会话目录, 退出即删


IDLE, RUNNING, READY_BREAK, ON_BREAK = range(4)


DAILY_LIMIT = 2 * 3600       
COOLDOWN = 5 * 60            
ENFORCE_EVERY = 60           
SYNC_RESTART_ENABLED = 1     # 断网复查间隔口令切换：是否允许设备相互拉起，保存并同步
TICK_CLAMP = 30              # 联网计时每一步最多计入的秒数(睡眠/卡顿后不会一次扣一大段)

QUICK_MULTIPLIER = 2.0       # 快速访问: 免冷静期, 每联网 1 秒消耗 2 秒今日额度
LOAN_RATE = 2.0              # 紧急借贷: 今日额度 +1 秒, 明天额度 -2 秒
BREAK_COOLDOWN_RATE = 0.4    # 休息中提交的普通申请(时长不超过剩余休息): 冷静期 ×0.4
BREAK_CARRY_RATE = 0.7       # 暂停休息(含关闭程序): 剩余休息时间 ×0.7 计入下一次休息
BREAK_TIME_SCALE = 1.0       # 休息时间倍率: 建议休息时长 F(t) 再乘以它
PAUSE_REWIND = 2.0           # 专注暂停时: 专注时间按这个倍率倒退 (下限 1)
BREAK_WARN_ENABLED = 1       # 休息只剩 1 分钟时: 柔和提示音 + 弹窗

# 紧急借贷借掉明天额度的这个比例以上时: 提醒增加休息时间, 并让下一次修改每日联网额度免等待
LOAN_WARN_SHARE = 0.5

# 休息结束后迟迟不开始下一轮: 结束后 IDLE_NUDGE_FIRST 秒弹出提醒,
# 之后仍是空闲就每隔 IDLE_NUDGE_EVERY 秒再试一次 (提醒窗还开着就不重复弹)
IDLE_NUDGE_FIRST = 5 * 60
IDLE_NUDGE_EVERY = 60 * 60

# 专注中每满 FOCUS_CHECK_EVERY 秒弹出一个"还在吗"的提醒窗; 提醒窗 FOCUS_CHECK_GRACE 秒内
# 没有被手动关掉, 就自动结束专注: 从最后一次确认 (关掉提醒窗) 到自动结束的这一段
# 只按 FOCUS_CHECK_PENALTY 计 (统计里只算这一段的前这一部分), 之前确认过的部分照常计
FOCUS_CHECK_EVERY = 60 * 60
FOCUS_CHECK_GRACE = 30 * 60
FOCUS_CHECK_PENALTY = 0.3

# 绑定的设备非关机离线累计超过这么多秒 (MECHANICS 15.4): 自动结束专注 (关机算在线, 不计)
OFFLINE_FOCUS_END = 5 * 60

# 专注状态每 FOCUS_SAVE_EVERY 秒写进 timer_state.json, 程序异常退出也不会丢 (最多丢这么久).
# 下次打开时: 距最后一次保存不超过 FOCUS_RESUME_GAP 秒就接着计时, 否则记到最后一次保存为止
FOCUS_SAVE_EVERY = 4 * 60
FOCUS_RESUME_GAP = 5 * 60
# 绑定了其他设备时 (MECHANICS 8.2): 专注中每 FOCUS_ALIVE_EVERY 秒就写一次, 以便知道 OIT 是什么时候被关掉的.
# OIT 关掉超过 CLOSED_GAP 秒 (例如被强行结束; 更新后重启这类很快重开的不算) 再打开时, 共享的专注被终止,
# 关掉的这一段记为空闲. 先等 CLOSED_DECIDE_WAIT 秒内的第一次同步, 看其他设备是不是已经结束了这段专注
FOCUS_ALIVE_EVERY = 30
CLOSED_GAP = 2 * 60
CLOSED_DECIDE_WAIT = 60

# Timer 页的小按钮: BONUS_BREAK_WINDOW 秒内连点 BONUS_BREAK_CLICKS 次,
# 获得 BONUS_BREAK_SECONDS 秒休息时间; 每周 (周一 0 点起) 最多 BONUS_BREAK_WEEKLY 秒
BONUS_BREAK_CLICKS = 10
BONUS_BREAK_WINDOW = 60
BONUS_BREAK_SECONDS = 30 * 60
BONUS_BREAK_WEEKLY = 4 * 3600
BONUS_TIRED_LEFT = 30 * 60     # 本周剩余额度降到只剩最后 30 分钟时: 弹窗劝调休息时间倍率, 它的下一次修改免等待

# 按星期调整每日联网额度: 当天额度 = DAILY_LIMIT × 当天的倍率 (周一 ~ 周日)
WEEKDAY_KEYS = ("QUOTA_MULT_MON", "QUOTA_MULT_TUE", "QUOTA_MULT_WED", "QUOTA_MULT_THU",
                "QUOTA_MULT_FRI", "QUOTA_MULT_SAT", "QUOTA_MULT_SUN")
QUOTA_MULT_MON = 1.0
QUOTA_MULT_TUE = 1.0
QUOTA_MULT_WED = 1.0
QUOTA_MULT_THU = 1.0
QUOTA_MULT_FRI = 1.0
QUOTA_MULT_SAT = 1.0
QUOTA_MULT_SUN = 1.0


def quota_multiplier(day) -> float:
    """某一天 (date / datetime) 的联网额度倍率."""
    try:
        return max(0.0, float(globals().get(WEEKDAY_KEYS[day.weekday()], 1.0)))
    except (TypeError, ValueError):
        return 1.0


def daily_quota(day) -> float:
    """某一天的联网额度 (秒) = 每日联网额度 × 当天倍率."""
    return float(globals().get("DAILY_LIMIT", 0)) * quota_multiplier(day)


# 睡觉时间 (设置 → 日常): 周一到周日各自可以改, 默认 23:00 (从 0:00 起的分钟数).
# 睡觉时间之后 SLEEP_WINDOW 秒之内第一次暂停休息: 弹一段提示, 那次休息的暂停结转比例 +SLEEP_BREAK_BONUS;
# 合约的结束时间晚于睡觉时间时, 当天第一次按"开始行动"先弹一段提示 (MECHANICS 19).
SLEEP_DEFAULT = 23 * 60
SLEEP_WINDOW = 3 * 3600
SLEEP_BREAK_BONUS = 0.05
SLEEP_KEYS = ("SLEEP_MON", "SLEEP_TUE", "SLEEP_WED", "SLEEP_THU",
              "SLEEP_FRI", "SLEEP_SAT", "SLEEP_SUN")
SLEEP_MON = SLEEP_DEFAULT
SLEEP_TUE = SLEEP_DEFAULT
SLEEP_WED = SLEEP_DEFAULT
SLEEP_THU = SLEEP_DEFAULT
SLEEP_FRI = SLEEP_DEFAULT
SLEEP_SAT = SLEEP_DEFAULT
SLEEP_SUN = SLEEP_DEFAULT


# 指令 (Prescript) 空闲词条的概率提升时段 (设置 → 日常, 都市之意主题, MECHANICS 22.7).
# 写法: "05:30-07:30,13:00-14:30" (逗号 / 分号 / 空格隔开; 结束写 24:00 表示到午夜; 结束比开始早表示跨零点); 空白 = 没有时段.
PRESCRIPT_WIN_KINDS = ("V", "VII", "VIII", "IX", "X", "XI")
PRESCRIPT_WIN_DEFAULTS = {
    "V": "",
    "VII": "05:30-07:30",
    "VIII": "13:00-14:30,19:00-20:00",
    "IX": "09:00-10:00,21:00-22:30",
    "X": "23:00-24:00",
    "XI": "11:00-12:00,20:00-21:00",
}
PRESCRIPT_WIN_V = PRESCRIPT_WIN_DEFAULTS["V"]
PRESCRIPT_WIN_VII = PRESCRIPT_WIN_DEFAULTS["VII"]
PRESCRIPT_WIN_VIII = PRESCRIPT_WIN_DEFAULTS["VIII"]
PRESCRIPT_WIN_IX = PRESCRIPT_WIN_DEFAULTS["IX"]
PRESCRIPT_WIN_X = PRESCRIPT_WIN_DEFAULTS["X"]
PRESCRIPT_WIN_XI = PRESCRIPT_WIN_DEFAULTS["XI"]

_WIN_PART = re.compile(r"^(\d{1,2})(?::?(\d{2}))?\s*[-~–—到至]\s*(\d{1,2})(?::?(\d{2}))?$")


def parse_windows(text):
    """时段文字 → [(起, 止)] (从 0:00 起的分钟数, 左闭右开, 止最大 1440; 跨零点的拆成两段). 写错了返回 None; 空白返回 []."""
    out = []
    for part in re.split(r"[,;，；、\s]+", str(text or "").strip()):
        if not part:
            continue
        m = _WIN_PART.match(part)
        if not m:
            return None
        h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
        if m1 > 59 or m2 > 59 or h1 > 23 or h2 > 24 or (h2 == 24 and m2):
            return None
        a, b = h1 * 60 + m1, h2 * 60 + m2
        if a == b:
            return None
        out.extend([(a, b)] if a < b else [(a, 1440), (0, b)] if b else [(a, 1440)])
    return out


def prescript_windows(kind: str) -> list:
    """某个空闲词条现在的提升时段 (设置里没填对就用默认)."""
    text = globals().get("PRESCRIPT_WIN_" + str(kind), PRESCRIPT_WIN_DEFAULTS.get(kind, ""))
    parsed = parse_windows(text)
    return parsed if parsed is not None else parse_windows(PRESCRIPT_WIN_DEFAULTS.get(kind, "")) or []


def sleep_minutes(day) -> int:
    """某一天 (date / datetime) 的睡觉时间: 从 0:00 起的分钟数."""
    try:
        v = int(round(float(globals().get(SLEEP_KEYS[day.weekday()], SLEEP_DEFAULT))))
    except (TypeError, ValueError, AttributeError):
        v = SLEEP_DEFAULT
    return max(0, min(24 * 60 - 1, v))


def sleep_time_on(day) -> datetime:
    """某一天的睡觉时刻 (按那一天的睡觉时间, 不看别的)."""
    d = day.date() if isinstance(day, datetime) else day
    return datetime(d.year, d.month, d.day) + timedelta(minutes=sleep_minutes(d))


def last_sleep(now: datetime) -> datetime:
    """现在之前最近的一次睡觉时刻. 凌晨还没睡时算的是昨天那次 (跨零点)."""
    t = sleep_time_on(now)
    return t if t <= now else sleep_time_on(now - timedelta(days=1))


def next_sleep(now: datetime) -> datetime:
    """现在之后最近的一次睡觉时刻."""
    t = sleep_time_on(now)
    return t if t > now else sleep_time_on(now + timedelta(days=1))


# 行为模式 (设置 → 日常, MECHANICS 21): 第一次打开软件时可以选, 之后修改要等 24 × 7 小时.
# 封闭式管理 / 工作: 专注页多一个"外出"按钮, 外出期间按下面的规则记录.
BEHAVIOR_CLOSED = "closed"
BEHAVIOR_WORK = "work"
BEHAVIOR_FREE = "free"
BEHAVIOR_MODES = (BEHAVIOR_CLOSED, BEHAVIOR_WORK, BEHAVIOR_FREE)
BEHAVIOR_MODE = BEHAVIOR_FREE
BEHAVIOR_DELAY_HOURS = 24 * 7
# 整点记录在外出期间的自动填充 (固定, 不能改; 只有 AUTO_TEXT 的 Distracted 可以在设置里改):
# 封闭式管理的外出 → 上学, 工作的外出 → 工作, 自由学习的外出 → 外出; 封闭式管理 / 工作里没有外出的时间 → 休息.
OUTING_TEXTS = {BEHAVIOR_CLOSED: "上学", BEHAVIOR_WORK: "工作", BEHAVIOR_FREE: "外出"}
REST_TEXT = "休息"
# 记录规则 (MECHANICS 21): 每天最多记 10 小时; 7:00 ~ 睡觉时间 (上面的 SLEEP_*) 之内的部分按 80% 专注 / 20% 休息填充.
OUTING_WINDOW_START = 7 * 60
OUTING_DAILY_CAP = 10 * 3600
OUTING_FOCUS_SHARE = 0.8
# 外出结束: 被记录的小时数 × 6 分钟, 最多 3 小时.
OUTING_REST_PER_HOUR = 6 * 60
OUTING_REST_MAX = 3 * 3600
# 外出期间: 当天的联网额度 ×0.2, 联网冷静期 ×0.3.
OUTING_QUOTA_FACTOR = 0.2
OUTING_COOLDOWN_FACTOR = 0.3
OUTING_MAX_HOURS = 24 * 7





APP_NAME = "Obliphur's Integrated Terminal"
APP_VERSION = "1.0.1321"                  # 和 GitHub 上发布的版本号比较 (见 updater.py)
COURSE_STAGE0_TRIAL_ONLY = True            # 三科素养课程试用期仅开放 Stage 0；结束试用时改为 False
AI_VOICE_GAP = 1.0                       # 两条语音之间的默认间隔（秒）
COMM_SPLIT_INTERVAL_SECONDS = 5          # 分条续发固定等待时间（秒）
COMM_REWARD_CARRY_PERCENT = 85          # 完成奖励填满循环后，剩余休息的结转百分比
COMM_TOOL_ROUNDS = 6                     # 单次沟通最多进行的查询 / 联合行动工具轮数
COMM_UPSTREAM_RETRY_SECONDS = 60         # 上游流式错误后，沟通回复的重试间隔
COMM_COREAD_QUOTE_SECONDS = 30 * 60      # 共读申请引用的用户原话有效期
COMM_COREAD_OFFER_SECONDS = 5 * 60       # 共读邀请展示后的有效期
COMM_COREAD_ACTIVITY_SECONDS = 10 * 60   # 每次共读与循环专注、重要活动、睡眠重叠的合计上限
COREAD_BOOK_MAX_BYTES = 16 * 1024 * 1024  # 自动获取书籍的下载上限
COMM_SHOW_TENSION = False                # 联网冷静期口令切换，仅本次运行显示张力，不保存或同步
COMM_SCENARIO_UNLOCK = 200               # 情景模拟解锁的有效消息数
COMM_TENSION_MAX = 100
COMM_TENSION_LOW = 50
COMM_TENSION_CAP = 90
COMM_TENSION_DAILY_RATE = 0.75
COMM_CONDITION_KEEP_DAYS = 70             # 人设条件可查询的最长天数
COMM_TENSION_GAIN_MAX = 40  # 人设可配置的单条件基础增量上限
COMM_TENSION_GAIN_COOLDOWN_SECONDS = 2 * 60 * 60
COMM_TENSION_GAIN_COOLDOWN_MAX_SECONDS = 4 * 60 * 60
COMM_TENSION_CHAIN_SECONDS = 60 * 60  # 条件成功加值后刷新一小时的其他条件倍率窗口
COMM_TENSION_CHAIN_RATE = 0.75
COMM_TENSION_DAY_DECAY = 25
COMM_TENSION_DECAY_SECONDS = 15 * 60
COMM_TENSION_HIGH_DAY_DECAY = COMM_TENSION_DAY_DECAY * 0.3  # 未爆发的90+按低档衰减速度的0.3倍
COMM_TENSION_RELEASE = 20
COMM_TENSION_BURST_GAIN_SECONDS = 24 * 60 * 60  # 爆发触发后的增长减半时长
COMM_TENSION_BURST_GAIN_RATE = 0.5
COMM_VALENCE_MAX = 100
COMM_VALENCE_DAY_DECAY = 50
COMM_VALENCE_COOLDOWN_SECONDS = COMM_TENSION_GAIN_COOLDOWN_SECONDS
COMM_VALENCE_MESSAGE_SHIFT_MAX = 40
COMM_OFFENSE_VALENCE_RATE_PENALTY = 0.2  # 每条未获原谅的冒犯降低正向效价增长倍率，下限为零
COMM_OFFENSE_VALENCE_BASELINE_PENALTY = 10
COMM_CLAUDIA_SLEEP_VALENCE_RISE_RATE = 0.5
COMM_CLAUDIA_SLEEP_VALENCE_FALL_RATE = 0.2
COMM_TENSION_MORNING_HOURS = (6, 12)  # 爆发次日必定主动谈话的早间范围，左闭右开
COMM_SPECIAL_LURE_DELAY_SECONDS = 7 * 60  # 高张力特殊空闲前七分钟无正向条件时主动挑起话题
COMM_SPECIAL_MINUTES = 30  # 特殊空闲固定时长，前一循环的休息波动不得挤占
COMM_SHAME_TURNS = 2
COMM_SHIFT_STEP_MINUTES = 15  # 日程起点平移量必须是该分钟数的整数倍
COMM_MESSAGE_MILESTONES = (200, 400, 500, 1000)  # 达到后永久记入当前聊天的系统记忆
AI_VOICE_AUTO_COUNT = 10                  # 打开沟通时自动播放的未播消息上限
AI_VOICE_CLAUDIA_ID = "claudia1999"       # Claudia 专用音色；voice_id 区分大小写
UPDATE_CHECK = 1                              # 打开程序时检查更新
REDUCE_MOTION = 0                           # 桌面端减少动态效果，不同步
FULLSCREEN_DEFAULT = 0                        # 打开程序时默认全屏 (设置 → 基本设置, 仅电脑, 不同步; F11 随时切换)
FLOATING_HOTKEY = "Ctrl+X+C"                  # 悬浮工具箱面板全局快捷键
FLOATING_WIDTH = 480                          # 网页悬浮窗默认宽度 (px)
FLOATING_HEIGHT = 680                         # 网页悬浮窗默认高度 (px)
FLOATING_TIMER_AUTOSTART = 0                  # 打开 OIT 时自动启动悬浮计时器
UPDATE_AUTO = 1                               # 发现新版本时自动下载安装
CLI_SUBSCRIPTION_ENABLED = 0                  # 是否允许 OIT 直接调用本机 CLI 消耗订阅额度

# 外部软件：Process Lasso 的保守内存整理与下载上限（只在电脑生效）。
EXTERNAL_DOWNLOAD_MAX = 64 * 1024 * 1024
EXTERNAL_TRIM_LOAD = 80
EXTERNAL_TRIM_MIN_MB = 512
EXTERNAL_TRIM_INTERVAL = 15
MUSIC_PROCESS_TIMEOUT = 1800
MUSIC_INSTALL_TIMEOUT = 3600
MUSIC_PROBE_TIMEOUT = 90
MUSIC_PIP_TIMEOUT = 30
MUSIC_PIP_RETRIES = 2
MUSIC_DOWNLOAD_CONNECTIONS = 8
MUSIC_DOWNLOAD_SEGMENT = 4 * 1024 * 1024
MUSIC_PARTITURA_VERSION = "1.9.0"
MUSIC_PARTITURA_FREE = 512 * 1024 * 1024
MUSIC_BASIC_PITCH_FREE = 1024 * 1024 * 1024
MUSIC_LOG_TAIL = 4096
MUSIC_CPU_THREADS = 2
MUSIC_RENDER_VERSION = 1                 # MP3 渲染缓存格式；改变渲染流程时递增
MUSIC_MIDI_INPUT_MAX_EVENTS = 250000       # 单次实时 MIDI 录制的内存上限
# 演奏用 MIDI 的轻微随机偏差；保留评判/格式转换的原始 MIDI，不改谱面速度。
MUSIC_HUMANIZE_VERSION = 1
MUSIC_HUMANIZE_DRIFT_MS = 12.0          # 每 8 个四分音符平滑变化，绝对偏移不累计
MUSIC_HUMANIZE_DRIFT_BEATS = 8.0
MUSIC_HUMANIZE_GROUP_MS = 3.0           # 同时起音的一组共享的标准差
MUSIC_HUMANIZE_FINGER_MS = 5.0          # 各音起音标准差（截断为 2 倍）
MUSIC_HUMANIZE_RELEASE_MS = 8.0         # 松键标准差（同时受原时值 15% 限制）
MUSIC_HUMANIZE_VELOCITY = 2.0           # 原力度上的随机标准差（截断为 2 倍）
MUSIC_HUMANIZE_SIGMA_LIMIT = 2.0
MUSIC_HUMANIZE_IOI_FRACTION = 0.2       # 起音偏移最多占相邻组间隔的比例
MUSIC_HUMANIZE_RELEASE_FRACTION = 0.15  # 松键偏移最多占原时值的比例
MUSIC_HUMANIZE_MAX_BYTES = 50 * 1024 * 1024
MUSIC_HUMANIZE_MAX_EVENTS = 500000
MUSIC_INSTALLER_MAX = 512 * 1024 * 1024
MUSIC_PYTHON_MAX = 32 * 1024 * 1024
MUSIC_PYTHON_SIZE = 11249023
MUSIC_INSTALL_FREE = 3 * 1024 * 1024 * 1024
MUSIC_PYTHON_VERSION = "3.11.9"
MUSIC_PIP_VERSION = "24.3.1"
MUSIC_BASIC_PITCH_VERSION = "0.4.0"
MUSIC_BASIC_PITCH_READY = "0.4.0;setuptools=75.8.0"
MUSIC_BASIC_PITCH_PACKAGES = ("basic-pitch==0.4.0", "onnxruntime==1.20.1", "numpy==1.26.4",
                              "librosa==0.10.2.post1", "mir-eval==0.8.2", "pretty-midi==0.2.11.post0",
                              "resampy==0.4.2", "scikit-learn==1.6.1", "scipy==1.15.2", "setuptools==75.8.0",
                              "soundfile==0.13.1")
OLD_APP_DIR = "mrsTimer"
FILL_WINDOW = timedelta(hours=1)              
FINE_FILL_WINDOW = timedelta(minutes=30)      # 细化规范的半小时格补填时限最多 30 min (MECHANICS 18.4)
AUTO_TEXT = "Distracted"                     # 非睡眠时间没填写的小时自动记成这个 (睡眠期间的小时记成 Sleeping / 睡眠)
HOUR_LOG_ENABLED = True                       
CHIME_WAV = ""
DAMAGE_SOUND = "__builtin__"
COMM_SOUND = "__builtin__"
BREAK_SOUND = "__builtin__"
OFFLINE_SOUND = "__builtin__"
WINDOW_SOUND = "__builtin__"
PRESCRIPT_RECEIVE_SOUND = "__builtin__"
PRESCRIPT_COMPLETE_SOUND = "__builtin__"
FLOATING_TIMER_SOUND = "__builtin__"
NET_MODE = "proxy"                            # "adapter" 禁用网卡 / "proxy" 本地代理过滤 / "proxy_all" 代理-全屏蔽 (Proxy block-all)
FILTER_MODE = "blacklist"                     # proxy 模式下生效的名单:"blacklist" / "whitelist"

# 任务栏窗口数上限: 每 WINDOW_CHECK_EVERY 秒数一次任务栏上的窗口 (同一程序的多个窗口算一个, 浏览器的各算一个), 超过 WINDOW_LIMIT 个
# 就提醒并响一次违约音效; 提醒之后 WINDOW_WARN_COOLDOWN 秒内不重复, 过了还没解决再响 (见 window_guard.py)
WINDOW_LIMIT_ENABLED = 1
WINDOW_LIMIT = 6
WINDOW_CHECK_EVERY = 30
WINDOW_WARN_COOLDOWN = 120                   # 窗口数超限的提醒冷却 (秒)
WINDOW_MIN_AGE = 120                         # 窗口开着超过这么多秒才计入窗口数 (窗口上限, 通道阻塞)
# 窗口使用时间统计: 每 WINDOW_FOCUS_EVERY 秒看一次前台窗口属于哪个程序, 把这几秒记给它
# (见 window_guard.foreground_program, DataManager.add_window_time). 桌面,文件资源管理器和命令行窗口记为空白.
WINDOW_FOCUS_ENABLED = 1
WINDOW_FOCUS_EVERY = 10





WINDOW_W = 1280
WINDOW_H = 860
MIN_WINDOW_W = 980
MIN_WINDOW_H = 680

FONT_FAMILY = "Microsoft YaHei UI"
FONT_FAMILY_FALLBACK = "Microsoft YaHei"
FONT_MONO = "Consolas"


FONT_SIZE = {
    "h1": 22,
    "h2": 15,
    "big": 44,
    "body": 12,
    "small": 11,
    "tiny": 10,
    "nav": 13,
    "btn": 12,
    "log": 12,
}


# ---- 像素字体主题用的字号 (像素, 不是磅) ----
# Unifont 的字形按 16px 设计, 所以正文字号取 16 的整数倍最清楚; 这里按界面字号整体缩放.
# 其余主题照旧用 FONT_SIZE (磅).
PIXEL_FONT_SIZE = {
    "h1": 32,
    "h2": 24,
    "big": 64,
    "body": 16,
    "small": 16,
    "tiny": 14,
    "nav": 16,
    "btn": 16,
    "log": 14,
}


def detect_ui_scale() -> float:
    if sys.platform != "win32":
        return 1.0
    if 'ctypes' not in globals():
        return 1.0
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
        ctypes.windll.user32.ReleaseDC(0, hdc)
        if dpi:
            return max(0.75, min(2.0, dpi / 96.0))
    except Exception:
        pass
    return 1.0


UI_SCALE = 1.0


def ui_scale() -> float:
    return UI_SCALE


def scaled(px: float) -> int:
    return int(round(px * ui_scale()))


THEME_PIXEL = False               # 当前主题是否使用像素字体 (字号按 PIXEL_FONT_SIZE 换算)


def font(size_key: str = "body", bold: bool = False, family: str = None):
    size = FONT_SIZE.get(size_key, FONT_SIZE["body"])
    if family is None:
        family = FONT_FAMILY
    if THEME_PIXEL and family in (FONT_FAMILY, FONT_MONO):
        # 像素字体: Tk 的负数字号 = 像素高度. 这样不会被 DPI / 磅值四舍五入弄糊.
        px = PIXEL_FONT_SIZE.get(size_key, PIXEL_FONT_SIZE["body"])
        px = max(8, int(round(px * ui_scale())))
        return (family, -px, "bold") if bold else (family, -px)
    return (family, max(8, scaled(size)), "bold") if bold else (family, max(8, scaled(size)))


def web_theme_payload(page: str | None = None) -> dict:
    """给 WebView2 页面注入的统一主题色板（含 name / dark / seamless / pixel）。"""
    info = page_theme_colors(page)
    c = info["colors"]
    return {
        "name": info["name"],
        "dark": info["dark"],
        "seamless": info["seamless"],
        "pixel": info["pixel"],
        "bg": c.get("bg", ""),
        "bg_card": c.get("bg_card", ""),
        "border": c.get("border", ""),
        "text": c.get("text", ""),
        "text_dim": c.get("text_dim", ""),
        "text_strong": c.get("text_strong", c.get("text", "")),
        "accent": c.get("accent", ""),
        "accent_hover": c.get("accent_hover", c.get("accent", "")),
        "accent_fill": c.get("accent_fill", c.get("accent", "")),
        "accent_fill_hover": c.get("accent_fill_hover", c.get("accent_hover", "")),
        "on_accent": c.get("on_accent", "#ffffff"),
        "on_accent_fill": c.get("on_accent_fill", c.get("on_accent", "#ffffff")),
        "danger": c.get("danger", ""),
        "warn": c.get("warn", ""),
        "success": c.get("success", ""),
        "danger_bg": c.get("danger_bg", ""),
    }


def _contract_pixel_family():
    """合约页主题是都市之意时的像素字体名 (字体文件加载不了 = None, 退回默认字体)."""
    if CONTRACT_THEME == "urban":
        spec = THEMES["urban_will"]["font"]
        if _register_private_font(asset_path(*spec["file"])):
            return spec["family"]
    return None


def contract_font(size_key: str = "body", bold: bool = False):
    """合约页自己的字体, 不跟随界面主题: 默认字体; 合约页主题是都市之意时用 Unifont 像素字体 (字号同像素字体主题)."""
    family = _contract_pixel_family()
    if family:
        px = max(8, int(round(PIXEL_FONT_SIZE.get(size_key, PIXEL_FONT_SIZE["body"]) * ui_scale())))
        return (family, -px, "bold") if bold else (family, -px)
    size = FONT_SIZE.get(size_key, FONT_SIZE["body"])
    size = max(8, scaled(size))
    return (FONT_FAMILY_DEFAULT, size, "bold") if bold else (FONT_FAMILY_DEFAULT, size)


def contract_mini(pt: int, bold: bool = False, px: int = 14):
    """合约页格子 / 等级标记用的小字: 默认字体 pt 磅; 都市之意用像素字体 px 像素 (Unifont 太小就糊)."""
    family = _contract_pixel_family()
    if family:
        px = max(8, int(round(px * ui_scale())))
        return (family, -px, "bold") if bold else (family, -px)
    size = max(6, scaled(pt))
    return (FONT_FAMILY_DEFAULT, size, "bold") if bold else (FONT_FAMILY_DEFAULT, size)



def dev_mode_defined() -> bool:
    if "config" not in sys.modules:
        return False
    return "DEV_MODE" in vars(sys.modules["config"])


_DEV_ALLOWED = None


def dev_allowed() -> bool:
    """这份程序能不能有开发者模式: 只有 git 仓库里的本地开发版本 (程序文件夹里有 .git); 公开发布版没有 (MECHANICS 3.5)."""
    global _DEV_ALLOWED
    if _DEV_ALLOWED is None:
        _DEV_ALLOWED = os.path.isdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".git"))
    return _DEV_ALLOWED


def dev_mode_enabled() -> bool:
    if "config" not in sys.modules or not dev_allowed():
        return False
    return bool(getattr(sys.modules["config"], "DEV_MODE", False))


def dev_auto() -> bool:
    """开发版本打开程序时自动开启开发者模式 (DEV_AUTO, 在 config_local.py 里改)."""
    import closedtest
    return dev_allowed() and (closedtest.active() or bool(getattr(sys.modules.get("config"), "DEV_AUTO", True)))


def toggle_dev_mode() -> bool:
    """开 / 关开发者模式, 返回新的状态. 公开发布版没有开发者模式: 什么都不做."""
    if not dev_allowed():
        return False
    mod = sys.modules["config"]
    mod.DEV_MODE = not dev_mode_enabled()
    return mod.DEV_MODE


# ---- 配置期: 第一次打开软件时开始, 期间所有设置与名单的修改立即生效 ----
SETUP_HOURS = 72
SETUP_UNTIL = None          # datetime; 由 SettingsManager 从 app_settings.json 读入


def setup_active() -> bool:
    until = globals().get("SETUP_UNTIL")
    return isinstance(until, datetime) and datetime.now() < until


def changes_instant() -> bool:
    """设置 / 名单的修改是否立即生效: 开发者模式或配置期内."""
    return dev_mode_enabled() or setup_active()


# 合约中盖过设置的项 (MECHANICS 18): {设置项: 值}, 由 SettingsManager.apply_to_config 套在生效值上面
CONTRACT_OVERRIDES = {}





BYPASS_GUARD = True    # 发现不走系统代理、直连外面的程序就封锁它 (bypassguard.py, MECHANICS 3.2.3); 只在 Proxy / 代理-全屏蔽 方式下
BYPASS_ALLOW = ()      # 不封锁的程序 (exe 名, 如 ("steam.exe",)); 只在开发版本的 config_local.py 里改得动 (公开发布版忽略 config_local)
DEV_MODE = False
DEV_AUTO = True        # 开发版本打开程序时自动开启开发者模式 (不然测试用的实例一启动就断网); 不想要就在 config_local.py 里写 DEV_AUTO = False

try:
    # 本地配置 config_local.py (任意覆盖上面的数值) 只在开发版本里生效; 公开发布版忽略它 (MECHANICS 9.4: 设置不能被绕开修改).
    # 必须在这些常量之后导入: 否则 config_local 里的 BYPASS_ALLOW / DEV_MODE / DEV_AUTO 会被默认值盖回去.
    if dev_allowed():
        from config_local import *  # noqa: F401,F403
except ImportError:
    pass

# 开发者模式: 只能在"每日联网额度"里填 325799 开 / 关 (settings_manager.DEV_TOGGLE_CODE), 只在内存里;
# 不管 config_local 里写了什么, 启动时都是关的 —— 除非是本地开发版本 (git 仓库里, dev_allowed) 且 DEV_AUTO 开着: 打开程序时自动开启.
# 公开发布版没有开发者模式 (dev_allowed 为假时 dev_mode_enabled 永远是假, 填 325799 也没用). 界面上不显示.


DEFAULT_SETTINGS = {
    "DAILY_LIMIT": DAILY_LIMIT,
    "COOLDOWN": COOLDOWN,
    "HOUR_LOG_ENABLED": HOUR_LOG_ENABLED,
    "AUTO_TEXT": AUTO_TEXT,
    "ENFORCE_EVERY": ENFORCE_EVERY,
    "SYNC_RESTART_ENABLED": SYNC_RESTART_ENABLED,
    "CHIME_WAV": CHIME_WAV,
    "DAMAGE_SOUND": DAMAGE_SOUND,
    "COMM_SOUND": COMM_SOUND,
    "BREAK_SOUND": BREAK_SOUND,
    "OFFLINE_SOUND": OFFLINE_SOUND,
    "WINDOW_SOUND": WINDOW_SOUND,
    "PRESCRIPT_RECEIVE_SOUND": PRESCRIPT_RECEIVE_SOUND,
    "PRESCRIPT_COMPLETE_SOUND": PRESCRIPT_COMPLETE_SOUND,
    "FLOATING_TIMER_SOUND": FLOATING_TIMER_SOUND,
    "NET_MODE": NET_MODE,
    "FILTER_MODE": FILTER_MODE,
    "WINDOW_LIMIT_ENABLED": WINDOW_LIMIT_ENABLED,
    "WINDOW_LIMIT": WINDOW_LIMIT,
    "WINDOW_FOCUS_ENABLED": WINDOW_FOCUS_ENABLED,
    "FONT_SCALE": 0.9,
    "REDUCE_MOTION": REDUCE_MOTION,
    "UPDATE_CHECK": UPDATE_CHECK,
    "FULLSCREEN_DEFAULT": FULLSCREEN_DEFAULT,
    "FLOATING_HOTKEY": FLOATING_HOTKEY,
    "FLOATING_WIDTH": FLOATING_WIDTH,
    "FLOATING_HEIGHT": FLOATING_HEIGHT,
    "FLOATING_TIMER_AUTOSTART": FLOATING_TIMER_AUTOSTART,
    "UPDATE_AUTO": UPDATE_AUTO,
    "CLI_SUBSCRIPTION_ENABLED": CLI_SUBSCRIPTION_ENABLED,
    "THEME": "serene",
    "CONTRACT_THEME": "ops",
    "PAGE_THEME_TIMER": "",
    "PAGE_THEME_NET": "",
    "PAGE_THEME_LOG": "",
    "PAGE_THEME_CAL": "",
    "PAGE_THEME_STATS": "",
    "PAGE_THEME_COURSE": "",
    "PAGE_THEME_SETTINGS": "",
    "PAGE_THEME_COMM": "",
    "PAGE_THEME_ROOM": "",
    "PAGE_THEME_RESET": "",
    "PAGE_THEME_PRESCRIPT": "",
    "THEME_AUTO_SWITCH": 0,
    "THEME_AUTO_DAY": "serene",
    "THEME_AUTO_NIGHT": "serene_dark",
    "THEME_AUTO_DAY_MIN": 7 * 60,
    "THEME_AUTO_NIGHT_MIN": 19 * 60,
    "REC_FOCUS_ONLY": 1,
    "REC_ASK": 1,
    "REC_CAMERA": "",
    "TICK_CLAMP": TICK_CLAMP,
    "FILL_WINDOW": int(FILL_WINDOW.total_seconds()),
    "QUICK_MULTIPLIER": QUICK_MULTIPLIER,
    "LOAN_RATE": LOAN_RATE,
    "BREAK_COOLDOWN_RATE": BREAK_COOLDOWN_RATE,
    "BREAK_CARRY_RATE": BREAK_CARRY_RATE,
    "BREAK_TIME_SCALE": BREAK_TIME_SCALE,
    "PAUSE_REWIND": PAUSE_REWIND,
    "BREAK_WARN_ENABLED": BREAK_WARN_ENABLED,
    "QUOTA_MULT_MON": QUOTA_MULT_MON,
    "QUOTA_MULT_TUE": QUOTA_MULT_TUE,
    "QUOTA_MULT_WED": QUOTA_MULT_WED,
    "QUOTA_MULT_THU": QUOTA_MULT_THU,
    "QUOTA_MULT_FRI": QUOTA_MULT_FRI,
    "QUOTA_MULT_SAT": QUOTA_MULT_SAT,
    "QUOTA_MULT_SUN": QUOTA_MULT_SUN,
    "SLEEP_MON": SLEEP_MON,
    "SLEEP_TUE": SLEEP_TUE,
    "SLEEP_WED": SLEEP_WED,
    "SLEEP_THU": SLEEP_THU,
    "SLEEP_FRI": SLEEP_FRI,
    "SLEEP_SAT": SLEEP_SAT,
    "SLEEP_SUN": SLEEP_SUN,
    **{"PRESCRIPT_WIN_" + k: PRESCRIPT_WIN_DEFAULTS[k] for k in PRESCRIPT_WIN_KINDS},
    "BEHAVIOR_MODE": BEHAVIOR_MODE,
}


# ---- 主题 ----
# 每个主题是一整套颜色. 程序各处只从 COLORS / CHART_PALETTE 取色,
# 切换主题时 apply_theme() 原地替换它们的内容, 再由界面重建生效.
#
# ttk 一项是 clam 主题的底色 (输入框/滚动条/普通按钮等系统控件用),
# 经典主题里填的就是 clam 的原始默认值, 所以经典主题外观和以前一样.

from themes import THEMES


THEME_NAMES = tuple(THEMES)
DEFAULT_THEME = "serene"
THEME = DEFAULT_THEME
THEME_AUTO_SWITCH = 0             # 定时自动切换主题开关（0/1，设置 → 主题）
THEME_AUTO_DAY = "serene"         # 白天时段主题
THEME_AUTO_NIGHT = "serene_dark"  # 夜间时段主题
THEME_AUTO_DAY_MIN = 7 * 60       # 白天开始时间（0:00 起分钟数，默认 07:00）
THEME_AUTO_NIGHT_MIN = 19 * 60    # 夜间开始时间（0:00 起分钟数，默认 19:00）
THEME_DATA = {}                   # 当前主题的完整数据 (含 focus_halo 等主题专属配置)


def scheduled_theme_at(now=None) -> str | None:
    """按定时切换设置返回此刻应生效的主题名；未开启或起止相同时返回 None（支持跨零点）。"""
    if not THEME_AUTO_SWITCH:
        return None
    day_m = int(THEME_AUTO_DAY_MIN) % 1440
    night_m = int(THEME_AUTO_NIGHT_MIN) % 1440
    if day_m == night_m:
        return None
    if now is None:
        from datetime import datetime
        now = datetime.now()
    cur = now.hour * 60 + now.minute
    if day_m < night_m:
        is_day = day_m <= cur < night_m
    else:
        is_day = (cur >= day_m) or (cur < night_m)
    target = str(THEME_AUTO_DAY if is_day else THEME_AUTO_NIGHT)
    return target if target in THEMES else None
THEME_DARK = False
FONT_FAMILY_DEFAULT = FONT_FAMILY
FONT_MONO_DEFAULT = FONT_MONO
_FONTS_LOADED = set()
_PIXEL_SAFE_CACHE = {}
CONTRACT_THEME = "ops"           # 合约页主题: ops 起源 / urban 都市之意 (设置 → 主题, 不同步; 开始合约时记进合约)
# 各页面独立主题覆盖（"" 表示跟随全局 THEME；键名对应 PAGE_THEME_KEYS）
PAGE_THEME_TIMER = ""
PAGE_THEME_NET = ""
PAGE_THEME_LOG = ""
PAGE_THEME_CAL = ""
PAGE_THEME_STATS = ""
PAGE_THEME_COURSE = ""
PAGE_THEME_SETTINGS = ""
PAGE_THEME_COMM = ""
PAGE_THEME_ROOM = ""
PAGE_THEME_RESET = ""
PAGE_THEME_PRESCRIPT = ""
PAGE_THEME_KEYS = {
    "timer": "PAGE_THEME_TIMER",
    "net": "PAGE_THEME_NET",
    "log": "PAGE_THEME_LOG",
    "cal": "PAGE_THEME_CAL",
    "stats": "PAGE_THEME_STATS",
    "course": "PAGE_THEME_COURSE",
    "settings": "PAGE_THEME_SETTINGS",
    "ach": "PAGE_THEME_SETTINGS",
    "comm": "PAGE_THEME_COMM",
    "room": "PAGE_THEME_ROOM",
    "reset": "PAGE_THEME_RESET",
    "prescript": "PAGE_THEME_PRESCRIPT",
}
PAGE_THEME_LIST = (
    ("timer", "PAGE_THEME_TIMER", "计时器"),
    ("net", "PAGE_THEME_NET", "联网"),
    ("log", "PAGE_THEME_LOG", "整点记录"),
    ("cal", "PAGE_THEME_CAL", "日历"),
    ("stats", "PAGE_THEME_STATS", "统计"),
    ("course", "PAGE_THEME_COURSE", "课程"),
    ("settings", "PAGE_THEME_SETTINGS", "设置 / 成就"),
    ("comm", "PAGE_THEME_COMM", "沟通"),
    ("room", "PAGE_THEME_ROOM", "情景房间"),
    ("reset", "PAGE_THEME_RESET", "重置"),
    ("prescript", "PAGE_THEME_PRESCRIPT", "指令"),
)


def page_theme_name(page: str | None = None) -> str:
    """返回指定页面的生效主题名；空值或未知值退回全局 THEME。"""
    base = str(globals().get("THEME") or DEFAULT_THEME)
    if base not in THEMES:
        base = DEFAULT_THEME
    if not page:
        return base
    cfg_key = PAGE_THEME_KEYS.get(str(page))
    if not cfg_key:
        return base
    val = str(globals().get(cfg_key) or "").strip()
    return val if val in THEMES else base


def page_theme_colors(page: str | None = None) -> dict:
    """返回指定页面的语义色板（含 name / dark / seamless / pixel / font_url 字段）。"""
    name = page_theme_name(page)
    t = THEMES[name]
    c = dict(t["colors"])
    c.setdefault("topbar", c["accent"])
    c.setdefault("accent_fill", c["accent"])
    c.setdefault("accent_fill_hover", c["accent_hover"])
    c.setdefault("on_accent_fill", c["on_accent"])
    c.setdefault("chip_fill", c["text"])
    c.setdefault("chip_fill_hover", c["border"])
    c.setdefault("chip_text", c["bg"])
    c.setdefault("focus", c["accent"])
    c.setdefault("input_focus", c["accent"])
    c.setdefault("danger_fill", c["danger"])
    c.setdefault("danger_fill_hover", c["danger_hover"])
    c.setdefault("on_danger_fill", c["on_accent"])
    is_pixel = bool((t.get("font") or {}).get("pixel")) or name == "urban_will"
    return {
        "name": name,
        "dark": bool(t.get("dark")),
        "seamless": bool(t.get("seamless")),
        "pixel": is_pixel,
        "colors": c,
    }


def unifont_path() -> str:
    """返回项目内置 GNU Unifont 字体文件绝对路径。"""
    spec = (THEMES.get("urban_will") or {}).get("font") or {}
    rel = spec.get("file") or ("themes", "urban_will", "fonts", "unifont-16.0.04-oit.ttf")
    return asset_path(*rel)


REC_FOCUS_ONLY = 1               # 目光 / 刻痕只在专注期间录像 (设置 → 录像, 随设备同步)
REC_ASK = 1                      # 录像前询问 (合约的目光 / 刻痕, 设置 → 录像)
REC_CAMERA = ""                  # 目光用哪台摄像头: "" 自动 / "pc|<id>" 本机 / "phone|<设备 id>" 手机 (不同步)

COLORS = dict(THEMES[DEFAULT_THEME]["colors"])
CHART_PALETTE = list(THEMES[DEFAULT_THEME]["chart"])
TTK_COLORS = dict(THEMES[DEFAULT_THEME]["ttk"])


def asset_path(*parts) -> str:
    """程序自带资源的绝对路径 (打包后也从解包目录找)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def _register_private_font(path: str) -> bool:
    """把字体文件只注册给本进程 (不改系统字体). GDI / 界面之后就能按字体名使用."""
    if sys.platform != "win32" or not path or path in _FONTS_LOADED:
        return bool(path in _FONTS_LOADED)
    if not os.path.isfile(path):
        return False
    try:
        gdi = ctypes.windll.gdi32
        gdi.AddFontResourceExW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
        gdi.AddFontResourceExW.restype = ctypes.c_int
        if gdi.AddFontResourceExW(path, 0x10, None):     # FR_PRIVATE
            _FONTS_LOADED.add(path)
            return True
    except Exception:
        pass
    return False


def _activate_theme_font(theme: dict) -> bool:
    """按主题切换 FONT_FAMILY / FONT_MONO / THEME_PIXEL. 加载失败时退回默认字体."""
    global FONT_FAMILY, FONT_MONO, THEME_PIXEL
    spec = theme.get("font")
    if not spec:
        FONT_FAMILY = FONT_FAMILY_DEFAULT
        FONT_MONO = FONT_MONO_DEFAULT
        THEME_PIXEL = False
        return True
    path = asset_path(*spec["file"]) if spec.get("file") else ""
    if _register_private_font(path):
        FONT_FAMILY = spec.get("family") or FONT_FAMILY_DEFAULT
        FONT_MONO = spec.get("mono") or FONT_FAMILY
        THEME_PIXEL = bool(spec.get("pixel"))
        return True
    FONT_FAMILY = FONT_FAMILY_DEFAULT
    FONT_MONO = FONT_MONO_DEFAULT
    THEME_PIXEL = False
    return False


def apply_titlebar(win) -> None:
    """Windows 10/11: 深色主题时让这个窗口的标题栏也变成深色 (浅色主题还原)."""
    if sys.platform != "win32":
        return
    try:
        raw = win if isinstance(win, int) else int(win.winfo_id())
        if not raw:
            return
        u32 = ctypes.windll.user32
        hwnd = u32.GetAncestor(raw, 2) or u32.GetParent(raw) or raw  # GA_ROOT = 2
        dark = ctypes.c_int(1 if THEME_DARK else 0)
        for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (新 / 旧版本号)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(dark), ctypes.sizeof(dark)) == 0:
                break
    except Exception:
        pass


def install_titlebar_hook() -> None:
    """兼容保留空函数：原生 Win32 窗口创建时直接调用 apply_titlebar(hwnd)。"""
    return None


def apply_theme(name: str = None) -> str:
    """把 COLORS / CHART_PALETTE / TTK_COLORS 换成指定主题的颜色 (原地修改,
    已经 import 了 COLORS 的模块也能看到), 并按主题切换字体. 未知名字退回默认主题.
    返回实际主题名."""
    global THEME, THEME_DARK, THEME_DATA
    if name not in THEMES:
        name = DEFAULT_THEME
    t = THEMES[name]
    THEME_DATA = t
    COLORS.clear()
    COLORS.update(t["colors"])
    COLORS.setdefault("topbar", COLORS["accent"])
    # 选中 / 强调块的填充色: 默认就是强调色本身 (经典 / Claude 保持原样);
    # 都市之意换成深青底 + 亮青字, 不在黑底上铺大块亮色.
    COLORS.setdefault("accent_fill", COLORS["accent"])
    COLORS.setdefault("accent_fill_hover", COLORS["accent_hover"])
    COLORS.setdefault("on_accent_fill", COLORS["on_accent"])
    COLORS.setdefault("chip_fill", COLORS["text"])
    COLORS.setdefault("chip_fill_hover", COLORS["border"])
    COLORS.setdefault("chip_text", COLORS["bg"])
    COLORS.setdefault("focus", COLORS["accent"])
    COLORS.setdefault("input_focus", COLORS["accent"])
    COLORS.setdefault("danger_fill", COLORS["danger"])
    COLORS.setdefault("danger_fill_hover", COLORS["danger_hover"])
    COLORS.setdefault("on_danger_fill", COLORS["on_accent"])
    CHART_PALETTE[:] = t["chart"]
    TTK_COLORS.clear()
    TTK_COLORS.update(t["ttk"])
    THEME = name
    THEME_DARK = bool(t.get("dark"))
    _activate_theme_font(t)
    return name


# 都市之意: 不画图标. 把 emoji / 符号图标从界面文字里去掉 (Unifont 没有这些字形,
# 留在界面上会变成方框); 普通箭头 / 几何符号仍保留.
_ICON_TEXT = re.compile(
    "[\U0001F000-\U0001FAFF"      # emoji
    "\u21A9-\u21AA\u21BB"         # ↩ ↪ ↻ (按钮图标, Unifont 缺字)
    "\u2300-\u23FF"               # ⏱ ⏩ ⏳ 等
    "\u2600-\u27BF"               # ⚔ ⚙ ⚡ ⚠ ☕ ✕ 等
    "\u2B00-\u2BFF"               # ⬆ ⬇ 等
    "\uFE0F\u200D\u20E3]"         # emoji 变体 / 连接符 / 键帽
)


def pixel_safe(text):
    """像素字体主题下把图标字符从文字里拿掉 (图标的空格一起去掉)."""
    if not THEME_PIXEL or not isinstance(text, str) or not text:
        return text
    cached = _PIXEL_SAFE_CACHE.get(text)
    if cached is not None:
        return cached
    out = _ICON_TEXT.sub("\x00", text)
    out = re.sub("\x00[ \t]*", "", out)
    out = re.sub("[ \t]*\x00", "", out)
    out = out.replace("\x00", "").rstrip()
    if len(_PIXEL_SAFE_CACHE) > 2000:
        _PIXEL_SAFE_CACHE.clear()
    _PIXEL_SAFE_CACHE[text] = out
    return out



REST_GAIN = 1.24                  # 建议休息时长整体乘它 (MECHANICS 6.2)


def compute_F(t: float) -> float:
    """建议休息时长 (分钟): 专注 t 分钟, 分段公式的结果再乘 REST_GAIN."""
    if t <= 15.0:
        base = t / 6.0
    elif t < 150.0:
        base = (7.0 / 14850.0) * t * t + (407.0 / 1485.0) * t - (170.0 / 99.0)
    else:
        base = 50.0 + (5.0 / math.log(1.2)) * math.log(t / 150.0)
    return base * REST_GAIN


def _topmost_win(title: str, message: str) -> bool:
    if 'ctypes' not in globals():
        return False
    try:
        flags = 0x00 | 0x40 | 0x10000 | 0x40000
        threading.Thread(
            target=lambda: ctypes.windll.user32.MessageBoxW(None, message, title, flags),
            daemon=True
        ).start()
        return True
    except Exception:
        return False


def show_topmost_info(title: str, message: str, parent=None):
    if sys.platform == "win32" and _topmost_win(title, message):
        return
    try:
        import win32_dialogs
        win32_dialogs.msg_info(message, title=title, parent=parent)
    except Exception:
        pass


def fmt_hm(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 3600}h {(sec % 3600) // 60:02d}m"


def fmt_ms(sec: float) -> str:
    m, s = divmod(max(0, int(math.ceil(sec))), 60)
    return f"{m:02d}:{s:02d}"


def is_admin() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate():
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    args = [os.path.abspath(sys.argv[0])] + sys.argv[1:]
    params = " ".join(f'"{a}"' for a in args)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)



def relaunch():
    """重置后重新打开程序. 当前进程已是管理员, 新进程直接继承权限."""
    import subprocess
    if getattr(sys, "frozen", False):
        args = [sys.executable] + sys.argv[1:]
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if sys.platform == "win32" and os.path.exists(pyw):
            exe = pyw
        args = [exe, os.path.abspath(sys.argv[0])] + sys.argv[1:]
    try:
        subprocess.Popen(args, cwd=os.getcwd(), close_fds=True)
        return True
    except OSError:
        return False


def app_data_dir() -> str:
    import closedtest
    if closedtest.active():            # 封闭测试 (MECHANICS 3.6): 数据放在项目根目录里, 不碰主设备的数据
        return os.path.join(closedtest.low_dir(), APP_NAME)
    root = os.path.join(
        os.environ.get('USERPROFILE', os.path.expanduser('~')),
        'AppData', 'LocalLow'
    )
    return os.path.join(root, APP_NAME)


def settings_file() -> str:
    return os.path.join(app_data_dir(), "app_settings.json")


def load_json_file(path: str, default):
    try:
        import json
        import securefile
        with securefile.open(path, 'r', encoding='utf-8') as f:      # 数据文件夹里的 .json 是加密的 (MECHANICS 9.4)
            return json.load(f)
    except Exception:
        return default


def save_raw_json_file(path: str, raw: str) -> bool:
    import securefile
    tmp = path + ".tmp"
    try:
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with securefile.open(tmp, 'w', encoding='utf-8') as f:
            f.write(raw)
        os.replace(tmp, path)
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def save_json_file(path: str, payload) -> bool:
    import json
    try:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        return False
    return save_raw_json_file(path, raw)




def ensure_builtin_chime(path: str) -> str:
    if os.path.exists(path) and os.path.getsize(path) > 44:
        return path
    try:
        import struct
        import wave
        rate = 44100
        frames = bytearray()
        for freq, ms in ((784, 200), (988, 200), (1319, 450)):
            n = int(rate * ms / 1000.0)
            for i in range(n):

                fade = min(1.0, i / (rate * 0.015), (n - 1 - i) / (rate * 0.015))
                amp = int(11000 * max(0.0, fade))
                frames += struct.pack('<h', int(amp * math.sin(2 * math.pi * freq * i / rate)))
            frames += b'\x00\x00' * int(rate * 0.04)
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with wave.open(path, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return path
    except Exception:
        return ""


def ensure_soft_chime(path: str) -> str:
    """沟通收到主动消息的提示音: 两个轻轻的钟声 (慢起音, 渐弱, 带一点泛音; 音量比整点提示音小得多).
    Android 版是 service/Platform.kt 的 Chime.softPcm(), 两边的音要一样."""
    if os.path.exists(path) and os.path.getsize(path) > 44:
        return path
    try:
        import struct
        import wave
        rate = 44100
        total = int(rate * 1.6)
        buf = [0.0] * total
        for t0, freq, dur in ((0.0, 659.25, 0.9), (0.30, 880.0, 1.25)):
            start = int(rate * t0)
            for i in range(int(rate * dur)):
                t = i / rate
                env = min(1.0, t / 0.03) * math.exp(-t * 4.2)
                v = math.sin(2 * math.pi * freq * t) + 0.18 * math.sin(4 * math.pi * freq * t) * math.exp(-t * 3.0)
                if start + i < total:
                    buf[start + i] += v * env
        peak = max(abs(x) for x in buf) or 1.0
        gain = 6500.0 / peak
        fade = int(rate * 0.04)
        frames = bytearray()
        for i, x in enumerate(buf):
            f = min(1.0, (total - 1 - i) / fade)
            frames += struct.pack('<h', int(x * gain * f))
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with wave.open(path, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return path
    except Exception:
        return ""


def ensure_break_chime(path: str) -> str:
    """休息只剩 1 分钟的提示音: 比沟通提示音更低, 更轻 (两声下行, 音头很软, 渐弱拖得长).
    只用在电脑上; Android 的同一个提醒走系统通知, 不共用这个文件."""
    if os.path.exists(path) and os.path.getsize(path) > 44:
        return path
    try:
        import struct
        import wave
        rate = 44100
        total = int(rate * 2.6)
        buf = [0.0] * total
        for t0, freq, dur, amp in ((0.0, 523.25, 1.2, 0.9), (0.42, 392.0, 1.8, 0.75)):
            start = int(rate * t0)
            for i in range(int(rate * dur)):
                t = i / rate
                env = min(1.0, t / 0.06) * math.exp(-t * 2.1)
                v = math.sin(2 * math.pi * freq * t) + 0.10 * math.sin(4 * math.pi * freq * t)
                if start + i < total:
                    buf[start + i] += amp * v * env
        peak = max(abs(x) for x in buf) or 1.0
        gain = 4200.0 / peak                    # 比沟通提示音 (6500) 再轻一些
        fade = int(rate * 0.08)
        frames = bytearray()
        for i, x in enumerate(buf):
            f = min(1.0, (total - 1 - i) / fade)
            frames += struct.pack('<h', int(x * gain * f))
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with wave.open(path, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return path
    except Exception:
        return ""
