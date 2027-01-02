# -*- coding: utf-8 -*-
"""
沟通 (MECHANICS 24): 和一个 AI 人设聊天
──────────────────────────────────────
  · 模型接口沿用名单建议的那份 (ai_assist.AIConfig, 设置 → 沟通 里填); API 本身没有记忆,
    每次请求都把最近的聊天记录一起发过去.
  · 人设 prompt 来自人设文件夹 (OIT_personas, 和数据文件夹并排, 支持加密格式), 界面里只能选;
    选哪个不算作弊修改, 没有等待期. 文件夹里的 README.md 写着怎么写人设.
  · 发给模型的 system = 前置 prompt (工具接口 / 防提示词注入) + 人设.
  · 不再有"默认发送的信息": 整点记录 / 计时器状态 / 日历 / 合约词条只有用户手动选了 📎 附件才会发.
  · 模型返回 [refuse to reply] = 此刻不方便回复: 不显示, 用户的消息留着, 过一阵再把它们一次性交给模型.
  · 模型会主动发消息 (MECHANICS 24.4): I. 人设自己正处在空闲 / 休息段里, 而且这段还剩 10 分钟以上: 段开始后 1~3 分钟;
    II. 人设日程里每段"空闲"开始前 1~3 分钟
    (概率写在人设里: "空闲发起谈话概率:n%", 没写默认 80%); III. 人设日程里每段"休息"开始前 1~3 分钟 ("休息发起谈话概率:n%", 默认 60%);
    IV. 人设日程里每段"睡眠"开始后 5 分钟 ("睡眠发起谈话概率:n%", 默认 60%; 睡眠期间只发这一条, 用户回复按日程拒绝). 收到时如果用户不在沟通页面, 有柔和的提示音.
  · 任何新消息 (对方主动发的, 回复用户的, 追问……) 只要用户不在沟通页面, 都会响一声柔和的提示音 (在页面上看着就不响).
  · 用户专注 / 睡眠时对方仍会按日程发 / 重试 / 追问, 但消息先藏起来、不通知 (回到休息 / 空闲才显示 + 提示音);
    用户外出时对方不会尝试发.
  · 聊天页顶上显示对方现在的状态 (按人设日程里的专注 / 休息 / 空闲 / 睡眠段, 例如 "专注中"; 前面有一个颜色跟着状态变的小圆点).
  · 聊天记录在 comm_chat.json (数据文件夹, 加密, 重置会清掉), 设置在 comm_config.json.

    python comm.py     自检 (不联网, 只用临时文件夹)
"""

import json
import copy
import os
import random
import time
import re
import shutil
import threading
import zlib
from hashlib import sha256
from datetime import datetime, timedelta

import ai_assist
import config
import i18n
from i18n import tr
import routine
from . import comm_readme
from .comm_schedule import PROACTIVE_P, seg_kind, seg_detail, schedule_entries, schedule_loops, loop_entries, schedule_segments, pro_pct, persona_probs
from .comm_reply import CUT_DEFAULT_MIN, CUT_MAX_MIN, HALFWIDTH_SYMBOLS, NET_DEFAULT_MIN, NET_MAX_MIN, WAIT_MAX_MIN, _BRACKET_RE, _CUT_N_RE, _CUT_RE, _EMPTY_WRAP_RE, _NET_RE, _WAIT_RE, clean_reply, cut_minutes, net_minutes, to_halfwidth
from .persona_codec import read_file, write_file, migrate_folder, migrate_file, decode as decode_persona
from .comm_builtin import BUILTIN_PERSONAS, DEFAULT_PERSONA, DEFAULT_BACKGROUND, DEFAULT_ROUTINE, DEFAULT_EXAMPLE, ASSISTANT_PERSONA, ASSISTANT_DETAIL_LINE, BACKGROUND_LEGACIES, ASSISTANT_SLEEP_LINE, ASSISTANT_TITLE
from .comm_builtin import (
    DEFAULT_PROFILE, DEFAULT_PARTNER_PROFILE, EXAMPLE_LEGACY_HASHES,
    GEMINA_FILES, GEMINA_PERSONA, GEMINA_PROFILE, GEMINA_PARTNER_PROFILE,
    CHARLOTTE_FILES, CHARLOTTE_PERSONA, CHARLOTTE_PROFILE, CHARLOTTE_PARTNER_PROFILE,
    CLAUDIA_LEGACY_CRCS, EXTRA_BUILTIN_LEGACY_CRCS,
)
from .comm_persona import is_profile_name, profile_files, other_profiles_text
from .comm_prompt import REFUSE, SHIFT_TAG, MSGS_TAG, THINK_LONG, THINK_WORDS, THINK_TIME_RE, think_text_reason, MENTAL_WORDS, mental_text_reason, JOINT_RULE, rest_function_text, prefix_prompt, native_persona_text
from .comm_persona import is_persona_file, is_template_file
from .comm_templates import validate_template
from .comm_persona import SHIFT_LO, SHIFT_HI, SHIFT_KEEP, MAX_PERSONA, MEM_MAX, PERSONA_EXT, readme_text, pid_of, love_norm, love_line, relationship_result_norm, shift_norm, shift_pairs, hm_text, shift_line, mem_fields, seed_builtin, ensure_personas, list_personas, has_persona, dir_scope, invalidate_dir_scope, room_personas, persona_title, uses_prefix, system_head, PERSONA_HEAD, persona_system, persona_labels, read_persona, read_partner_profile, is_partner_profile_name, PARTNER_MODES, PARTNER_FREQS, normalize_partner_mode, normalize_partner_freq, COMPANION_SEP, companion_base, is_companion_name, companion_files, companions_of, routine_name_of, read_routine, read_persona_full, read_persona_rules, read_persona_prompt, import_persona, sleep_delay_norm, sleep_delay_pairs, tired_break_norm
from .comm_const import *
from .comm_rules import typing_delay_rules

from .comm_joint import JointMixin
from .comm_status import StatusMixin
from .comm_chat import ChatMixin
from . import comm_book
from .comm_flow import FlowMixin
from .comm_sched import SchedMixin
from .comm_share import ShareMixin
from .comm_coread import CoReadMixin
from .comm_rt import RtMixin
from .comm_misc import MiscMixin

def char_delay(text: str, per_char: float = None, per_cjk: float = None) -> float:
    """一条消息的打字延时 (秒): 默认中文每字 CHAR_DELAY_CJK, 其他每字 CHAR_DELAY."""
    s = str(text or "")
    n = len(_CJK_RE.findall(s))
    p_char = CHAR_DELAY if per_char is None else per_char
    p_cjk = CHAR_DELAY_CJK if per_cjk is None else per_cjk
    return n * p_cjk + (len(s) - n) * p_char


from .comm_util import (OIT_TAG, COND_TAG, WEEKDAY, MAX_MSG_CHARS, HISTORY_SENT, HISTORY_STEP, HISTORY_CHARS,
                       is_claudia, is_refusal, stamp, urlsplit_host, info_tags, joint_answer, native_answer, _joint_time, clip_message,
                       cache_layout, oit_text, first_turn, api_messages, sanitize_mem)

def follow_delay(profile: dict, override: float = None) -> float:
    """规则 VIII 第二次调用的固定间隔（秒），所有模型统一使用。"""
    return config.COMM_SPLIT_INTERVAL_SECONDS if override is None else override



# ══════════════ 管理器 ══════════════
from .comm_interaction import InteractionMixin, interaction_norm, tension_clean
from .comm_tools import ToolsMixin
from .comm_delivery import DeliveryMixin, ReplyBatch, reply_parts, reply_delivered_parts
from .comm_relationship import RelationshipMixin, TAG as RELATIONSHIP_TAG
from ai_assist.ai_tools import unpack, args_of, text_of, warnings_of


class Comm(comm_book.BookMixin, RelationshipMixin, DeliveryMixin, ToolsMixin, InteractionMixin, JointMixin, StatusMixin, ChatMixin, FlowMixin, SchedMixin, ShareMixin, CoReadMixin, RtMixin, MiscMixin):
    """聊天记录, 设置, 发请求 (线程), 主动发消息, 对方不方便时的重试, 设备同步. 界面线程每秒调一次 tick().

    设备同步 (MECHANICS 24.6): 聊天记录 / 清空 / "30 分钟内不重复"的记录 / 重试状态 / 主动消息的标记随设备同步 (文档 comm);
    API Key, 人设, 头像, 默认发送的信息等设置不同步. 只有"最后有人操作的设备" (leader) 去调用 AI / 主动发 / 重试, 回复同步给另一台."""

    def __init__(self, data_dir: str, personas: str, now=datetime.now, chat_fn=None):
        self.dir = data_dir
        from ai_voice import Voice
        self.voice = Voice(data_dir)
        self.personas = personas
        self.now = now
        self.chat_fn = chat_fn or ai_assist.chat_messages
        self.remote_chat = None       # 设备代理请求回调 (由桌面 app 接入)
        self._request_image = None
        self._request_image_path = ""
        self._active_image = None       # 当前聊天请求附带的图片，供教育子代理按需复用
        self._answer_image_pending = None
        self._active_reply_after = 0
        self.cfg_path = os.path.join(data_dir, "comm_config.json")
        self.legacy_chat_path = os.path.join(data_dir, "comm_chat.json")      # 以前所有对象共用的一份
        self.ai = ai_assist.shared_config(os.path.join(data_dir, "ai_config.json"),
                                          template=ai_assist.DEFAULT_TEMPLATE)
        self.cfg = copy.deepcopy(DEFAULTS)
        self.pid = ""                 # 现在聊的对象的编号
        self._others = {}             # 其他对象的聊天状态 (读过的)
        self.messages = []
        self.version = 0              # 聊天记录 / 状态变了就加一, 页面据此重画
        self.unread = 0
        self.viewing = False
        self.in_foreground = lambda: True
        self.room_viewing = False
        self.room_action_busy = False
        self.on_room_changed = None
        from .comm_room import ROOM_FILE, RoomStore
        from .room_migration import apply_furniture_request
        try:
            apply_furniture_request(os.path.join(data_dir, ROOM_FILE))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            import logging
            logging.exception("本次未完成小屋家具更新，保留原有读档流程")
        self.room_store = RoomStore(data_dir)
        from .comm_snapshot import SnapshotRefStore
        self.snapshot_refs = SnapshotRefStore(data_dir)
        from .comm_visuals import RoomVisualStore
        self.visual_store = RoomVisualStore(data_dir)
        self.room_store.on_map_changed = self._room_map_changed
        self.room_store.on_clothing_event = self._room_clothing_event
        self._room_sync_at = 0.0
        self._room_idle_at = 0.0
        self.reading_mode = False
        self.coread_session_id = ""
        self.user_day_fn = lambda day: None      # (日期) → (专注秒数, 空闲秒数) 或 None; app 接上 (dm.day_kinds), [condition] 判定用
        self.user_objective_fn = lambda now: {}  # 近30天睡眠、短专注与无序闲置的系统统计
        self.contract_history_fn = lambda: []    # 合约中断条件读取真实合约流水
        self._cond_next = 0.0
        self.break_end_fn = lambda: None     # 用户这次休息真正结束的时刻 (datetime; 没在休息 = None); app 接上, 联合行动结束后对方的休息跟着它
        self.state_fn = lambda: ""    # 计时器现在的状态 ("idle" / "break" / "focus" / "sleep" / "out"); app 接上, 用来记空闲时间里开着沟通界面多久
        self.voice.play_allowed = lambda: self.state_fn() in ("idle", "break")
        from music_playback import MusicPlayback
        self.music_player = MusicPlayback(lambda: self.viewing and self.state_fn() in ("idle", "break") and not self.hard_block())
        self._music_actions = {}
        self._music_discourtesy_uids = set()
        self.contract_fn = lambda: False     # 用户有没有合约在进行 (contract.active); app 接上: 日程跟随在合约期间自动关闭
        self.on_sf = None                    # 对方的状态变了, 要问用户跟不跟随 (kind, 已经带上名字的提示文字); app 接上
        self._sf_last = None                 # 上一秒对方的状态 (pid, kind); None = 没在看 (开关关着 / 合约中), 重新开始看时先记下现在的状态, 不提示
        self._idle_last = None
        self._idle_push = 0
        self.busy = False
        self.busy_since = 0.0
        self.error = ""
        self.snapshot = lambda: {}     # 计时器状态; app 接上
        self.data_fn = lambda sel: ""  # 今天 / 日历 / 统计的数据 (comm_data.build); app 接上
        self.fog = lambda: False       # 合约黑雾中: 不发数据
        self.cut_exempt = lambda: False    # 开发者模式下不受 [cut off] 限制 (app 接上)
        self.blocked = lambda: ""      # 现在不能用沟通的原因 ("" = 可以): 合约的"无言为真", 或者不在休息 / 空闲 (专注 / 睡眠 / 外出中)
        self.ai_blocked = lambda: self.blocked()   # 对方现在不能主动发消息的原因 ("" = 可以): app 接上; 睡眠中仍可发, 只是不通知
        self.hard_block = lambda: False   # 连等回复的这条也不要了的那种 (无言为真); 只是不在休息 / 空闲时, 已经发出去的请求回复到了照样收下
        self.info_fn = lambda tag: ""  # 对方要的资料: "contract" → 词条库; app 接上
        self.device = lambda: ""       # 本机的设备 id (sync.my_id); app 接上
        self.devices = lambda: []      # 本机 + 绑定的设备 [(id, 名字)]: 共时闹钟选响铃的设备用; app 接上
        self.leader = lambda: True     # 本机是不是最后有人操作的设备: 只有它调用 AI / 主动发 / 重试 (sync.is_latest_active); app 接上
        self.on_sync = None            # 聊天记录有改动, 马上同步一次; app 接上
        self.on_proactive = None       # 有新消息, 而用户不在沟通页面: 放柔和的提示音; app 接上 (后台线程里调用也行)
        self.share = self._share_fresh()    # share data (1.0.357): 本机界面的状态, 不存盘 / 不同步
        self.share_fn = lambda page: ("", "", "")     # 某一页的 (页面名, 用户的数据, 对方的数据); app 接上
        self.on_share_open = None      # 用户接受了对方的 share data 邀请 / 对方同意了用户的 share data 请求: app 接上, 跳到有数据的页面
        self.on_share_notice = None    # 对方拒绝 / 没回复用户的 share data 请求: app 接上, 弹一条提示 (参数是中文原文, 界面再翻译)
        self.focus_device = lambda: self.leader()
        self.focus_notices = {}
        self._focus_notice_seen = set()
        self.shift_ask = None          # 用户请求平移对方的日程起点, 等对方回 [Yes] / [No]: {"pid", "ts", "sent", "to"}; 本机界面状态, 不存盘 / 不同步 (结果记进聊天状态里的 shift, 同步)
        self.share_ask = None          # 用户点了 share data, 等对方回 [Yes] / [No]: {"pid", "ts", "sent"}; 本机界面状态, 不存盘 / 不同步
        self.request_draft = {"share": False, "coread": False, "scenario": False, "music": False, "course": False}  # 待随下一条用户消息发送的请求附件, 仅本机
        self.coread_ask = None       # 用户发起共读, 等人设明确同意; 仅本机
        self.scenario_ask = None     # 用户申请开启情景模拟, 等人设明确同意; 仅本机
        self._share_end = ""           # 排着的"总结这次 share data"请求 (对方正在回别的话时等一等)
        self.on_change = None          # 界面线程里调用
        self._lock = threading.RLock()      # 可重入: save_cfg 会在已持锁的路径 (如 execute_phone_room_action) 里被调到
        self._wlock = threading.Lock()
        self._pending = {}
        self._writing = False
        self._results = []
        self._relationship_clothing_lock = threading.Lock()
        self._relationship_clothing_pending = set()
        self._relationship_clothing_results = []
        self._relationship_results = []
        self._answer_image_results = []
        self._subagent_dirty = False
        self._reply_events = []
        self._reply_batch = None
        self._reply_rewrite = False
        self._format_warnings = []
        self._again = False
        self._req_ts = 0              # 最近一次请求发出时, 最后一条用户消息的时间 (ts): 回复到了之后看用户有没有又发了新的
        self._catchup = False         # 补问被拒绝了 (回复已经显示, 后发的消息还没人回): 重试时即使最后一条是对方的也要问
        self._epoch = 0               # clear() 加一: 清空之前发出的请求, 回复到了也丢掉
        self.follow_delay = 0 if FOLLOW_DELAY == 0 else None  # 正式运行读设置；自检可覆盖
        self._follow_at = 0           # 第二次调用安排在什么时候 (毫秒, 0 = 没有)
        self._follow_epoch = 0        # 安排的时候的 _epoch: 期间清空过就不发
        self._follow_msg = ""         # 第一条回复的消息 id: 等它显示出来 (打字延时走完 / 被藏起来也算) 才调用第二次
        self._next_id = 1
        self._last_ts = 0
        self._away_chat_prio = None  # (设备 id 前缀, 外出开始毫秒, 结束毫秒)
        self._seg_sig = None          # 人设文件的 (名字, 修改时间, 大小): 变了才重新读日程
        self._claudia_sig = None      # Claudia 文件的 (修改时间, 大小): 变了才重新检查有没有被手动改过
        self._persona_sig = {}        # 人设文件名 → (修改时间, 大小): 变了才检查有没有被手动改过
        self._persona_pending = None  # 正在等用户决定的人设修改 (文件名, 内容 crc)
        self._persona_backup_dir = os.path.join(self.dir, "persona_backup")
        self._seg_cache = []          # [(kind, 开始时刻)]: 主动发消息用
        self._entry_cache = []        # 完整日程条目 (开始 / 结束 / 名字 / 修饰): 显示对方的状态用
        self._loop_cache = []         # 人设里的循环段 [(开始, 结束, N)]: 联合行动之后重新计算用
        self._rt = None               # 现在聊的对象的日程文件解析出来的 routine.Routine (没有日程文件 = None): 有它就走 routine 的日程 / 数据
        self._rt_store = None         # 对方 (有日程文件的) 实际发生过的数据: routine.Store, 存在数据目录的 routine_<编号>.json
        self._rt_next = 0.0           # 下一次把数据补到现在的时刻 (time.monotonic)
        self._rt_lock = threading.RLock()
        self._bg_rt = {}              # 非正在聊天的对象: 人设文件名 -> (文件特征, routine.Routine 或 None)
        self.joint_draft = {}         # 联合行动: 选好了词条 / 开始时间, 还没发出去: {terms, start, end}
        self.on_joint_due = None      # 联合行动约定的开始时间到了 (还没开始合约): app 接上, 提示用户去开始
        self._joint_due_id = ""       # 已经提示过的联合行动编号
        self._joint_pending = None    # 联合行动: 要让对方回应一句, 但对方正在回别的话: (系统消息, 毫秒时间戳), 等对方空下来再调用
        self._pro_cache = {}          # 同一个人设文件里写的主动发起谈话的概率 (persona_probs)
        self._bg_seg = {}             # 非正在聊天的对象: 人设文件名 -> (文件特征, 日程段, 概率)
        self._bg_busy = None          # 正在为哪个非正在聊天的对象请求 (对象编号), 同时最多一个
        self._bg_last = 0             # 上一次为它们发请求的时刻 (毫秒)
        self._bg_results = []
        self._mem_busy = False        # 正在整理记忆卡
        self._mem_results = []
        self._mem_next = 0            # 下一次可以整理记忆卡的时刻 (毫秒)
        self._dream_busy = False      # 正在执行每日睡眠期 Dreaming 整理
        self._dream_results = []
        self._dream_next = 0          # 下一次可以尝试 Dreaming 的时刻 (毫秒)
        self.load()
        ensure_personas(self.personas)
        if not self.cfg.get("seeded"):                      # 第一次运行: 放进自带的人设, 还没选过人设就默认选 Claudia
            seed_builtin(self.personas)
            if not self.cfg.get("persona") and DEFAULT_PERSONA in list_personas(self.personas):
                self.set_persona(DEFAULT_PERSONA)
            self.cfg["seeded"] = True
            self.save_cfg()
        if not self.cfg.get("assistant_seeded"):            # 老版本升级上来: 补一次 Assistant (已有同名文件的不动)
            seed_builtin(self.personas, ASSISTANT_PERSONA)
            self.cfg["assistant_seeded"] = True
            self.save_cfg()
        if not self.cfg.get("gemina_seeded"):               # 老版本升级上来: 补一次 Gemina 默认人设 (已有同名文件的不动)
            for fname in GEMINA_FILES:
                seed_builtin(self.personas, fname)
            self.cfg["gemina_seeded"] = True
            self.save_cfg()
        if not self.cfg.get("charlotte_seeded"):            # 老版本升级上来: 补一次 Charlotte 默认人设 (已有同名文件的不动)
            for fname in CHARLOTTE_FILES:
                seed_builtin(self.personas, fname)
            self.cfg["charlotte_seeded"] = True
            self.save_cfg()
        if os.path.isfile(os.path.join(self.personas, ASSISTANT_PERSONA)):
            seed_builtin(self.personas, "Assistant_templates.json")
        self._upgrade_assistant_prompt()
        self._migrate_claudia()
        self._upgrade_claudia_prompt()
        self._upgrade_routine()
        self._upgrade_background()
        self._upgrade_example()
        self._upgrade_profile()
        self._upgrade_partner_profile()
        self._upgrade_extra_builtins()
        self._migrate_primary_persona()
        self._note_builtin_base()
        migrate_folder(self.personas)
        migrate_folder(self._persona_backup_dir)
        self._migrate_avatars()
        last = self.messages[-1] if self.messages else None
        rt = self.cfg.get("retry") or {}
        pending_upstream = rt.get("upstream") and any(m.get("role") == "me" and not m.get("no_reply") for m in self.messages)
        if (not rt.get("at") and (pending_upstream or
                (last and last["role"] == "me" and not last.get("no_reply") and self._age(last) < 6 * 3600))):
            # 上次关程序时还没收到回复: 1 分钟后让 (最后操作的) 设备再试一次
            gap = UPSTREAM_RETRY_GAP if rt.get("upstream") else RETRY_GAP
            self.cfg["retry"] = {"at": self._ms() - gap * 1000 + 60000, "n": int(rt.get("n") or 0),
                                 **({"upstream": True, **({"kind": rt["kind"]} if rt.get("kind") else {})} if rt.get("upstream") else {})}
        self.reload_schedule("启动")
        self._room_map_changed(self.room_store.map_description())

    # ---- 存取 ----
    # 每个聊天对象 (人设) 的聊天记录分开存: comm_chat_<人设文件名的 crc>.json = 消息 + 清空的时刻 + 重试状态 + 主动消息的标记.
    # 现在聊的那一个放在 self.messages / self.cfg["clear_ts" / "retry" / "pro_key"] 里 (工作用), 其余的在 self._others 里 (按需读盘).
    def _ms(self) -> int:
        return int(self.now().timestamp() * 1000)

    def _chat_path(self, pid: str) -> str:
        return os.path.join(self.dir, f"comm_chat_{pid or 'none'}.json")

    @staticmethod
    def _norm_state(d) -> dict:
        d = d if isinstance(d, dict) else {}
        msgs = d.get("messages") if isinstance(d.get("messages"), list) else []
        msgs = [m for m in msgs if isinstance(m, dict) and m.get("role") in ("me", "ai", "sys")
                and ("pending_reply" not in m or m.get("reply_ready"))]
        for m in msgs:                                       # 旧版本的记录没有 uid / ts
            if not m.get("uid"):
                m["uid"] = f"L{m.get('id') or 0}"
            if not m.get("ts"):
                try:
                    m["ts"] = int(datetime.fromisoformat(m["at"]).timestamp() * 1000)
                except (KeyError, ValueError, TypeError):
                    m["ts"] = 0
        msgs.sort(key=lambda m: (m["ts"], m["uid"]))
        return {"messages": msgs, "clear_ts": int(d.get("clear_ts") or 0),
                "retry": dict(d["retry"]) if isinstance(d.get("retry"), dict) else {},
                "pro_key": str(d.get("pro_key") or ""), **mem_fields(d)}

    def _read_chat(self, pid: str) -> dict:
        d = config.load_json_file(self._chat_path(pid), None)
        if d is None and pid and not self.cfg.get("legacy_done") and os.path.exists(self.legacy_chat_path):
            # 以前所有对象共用一份 comm_chat.json: 归给现在选着的这个人设 (一次)
            legacy = config.load_json_file(self.legacy_chat_path, {})
            d = dict(legacy if isinstance(legacy, dict) else {}, clear_ts=self.cfg.get("clear_ts") or 0,
                     retry=self.cfg.get("retry") or {}, pro_key=self.cfg.get("pro_key") or "")
            self.cfg["legacy_done"] = True
            self._write_async(self._chat_path(pid), d)
            try:
                import securefile
                securefile.remove(self.legacy_chat_path)
            except Exception:       # noqa: BLE001
                pass
        return self._norm_state(d)

    def _load_state(self, st: dict):
        """把某个对象的聊天记录换成现在聊的."""
        self.messages = st["messages"]
        self.cfg["clear_ts"], self.cfg["retry"], self.cfg["pro_key"] = st["clear_ts"], st["retry"], st["pro_key"]
        for k, v in mem_fields(st).items():
            self.cfg[k] = v
        self._next_id = max([int(m.get("id") or 0) for m in self.messages] + [0]) + 1
        for m in self.messages:
            if not m.get("id"):
                m["id"] = self._take_id()
        self._last_ts = max([int(m["ts"]) for m in self.messages] + [0])

    def _active_state(self) -> dict:
        return {"messages": self.messages, "clear_ts": int(self.cfg.get("clear_ts") or 0),
                "retry": dict(self.cfg.get("retry") or {}), "pro_key": str(self.cfg.get("pro_key") or ""),
                **mem_fields(dict(self.cfg, messages=self.messages))}

    @staticmethod
    def _state_payload(st: dict) -> dict:
        return {"messages": [dict(m) for m in st["messages"][-KEEP:]], "clear_ts": int(st["clear_ts"]),
                "retry": dict(st["retry"]), "pro_key": st["pro_key"], **mem_fields(st)}

    def _state_of(self, pid: str) -> dict:
        """某个对象的聊天状态: 现在聊的是活的 (改了要 _store), 其他的在缓存里 (没读过就读盘)."""
        if pid == self.pid:
            return self._active_state()
        st = self._others.get(pid)
        if st is None:
            st = self._others[pid] = self._read_chat(pid)
        return st

    def _store(self, pid: str, st: dict):
        comm_book.capture(st, self._ms())
        if pid == self.pid:
            self.messages = st["messages"]
            self.cfg["clear_ts"], self.cfg["retry"], self.cfg["pro_key"] = st["clear_ts"], st["retry"], st["pro_key"]
            for k, v in mem_fields(st).items():
                self.cfg[k] = v
            self.save_chat()        # 这些字段全部属于 CHAT_KEYS，只写聊天文件即可，不必连带重写 comm_config.json
        else:
            self._write_async(self._chat_path(pid), self._state_payload(st))

    def chat_pids(self) -> list:
        """有聊天记录的对象 (现在聊的 + 磁盘上有的)."""
        pids = {self.pid} if self.pid else set()
        try:
            for n in os.listdir(self.dir):
                m = re.fullmatch(r"comm_chat_([0-9a-f]{8})\.json", n)
                if m:
                    pids.add(m.group(1))
        except OSError:
            pass
        return sorted(pids)

    def load(self):
        d = config.load_json_file(self.cfg_path, {})
        if isinstance(d, dict):
            for k, default in DEFAULTS.items():
                v = d.get(k)
                if isinstance(v, type(default)):
                    self.cfg[k] = v
        self.room_store.react_to_move = bool(self.cfg.get("room_react_to_move", False))
        self.cfg.pop("split_send", None)
        self.cfg.pop("split_interval", None)
        self.pid = pid_of(self.cfg.get("persona") or "")
        self._load_state(self._read_chat(self.pid))

    def set_persona(self, name: str) -> bool:
        """换聊天对象: 现在这个的记录先存好, 换成那个对象自己的记录 (各聊各的). 换的时候还在等的回复不要了 (记录里还是没回的那条).
        返回是否真的换了对象 (换了 True, 本来就是它 False)."""
        name = str(name or "")
        new = pid_of(name)
        if new == self.pid:
            self.cfg["persona"] = name
            return False
        self.voice.stop()
        self.music_player.stop()
        self._music_actions.clear()
        self.coread_ask = None
        if self.busy:
            self._reply_discard(self._reply_batch)
        self._reply_rewrite = False
        self._format_warnings = []
        self._others[self.pid] = self._active_state()           # 现在的记下来 (内存里的 messages 是同一个列表)
        self.save_chat()
        self.cfg["persona"] = name
        self.pid = new
        st = self._others.pop(new, None) or self._read_chat(new)
        self._load_state(st)
        self._dream_next = self._mem_next = 0
        self._epoch += 1
        self.error = ""
        self.unread = 0
        self.reload_schedule("换人设")
        return True

    def _take_id(self) -> int:
        self._next_id += 1
        return self._next_id - 1

    # 写盘 (加密 + fsync) 放在后台线程: 发送 / 收到消息时界面线程不等磁盘, 不卡. 连续几次保存合并成一次 (同一个文件只留最新的).
    def _write_async(self, path: str, payload):
        with self._wlock:
            self._pending[path] = payload
            if self._writing:
                return
            self._writing = True
        threading.Thread(target=self._write_loop, daemon=True).start()

    def log(self, text: str):
        """请求日志 comm.log (数据文件夹, 明文): 什么时候发的, 多大, 花了多久, 出了什么错. 不记聊天内容和 Key; 超过 200 KB 只留后一半."""
        try:
            path = os.path.join(self.dir, "comm.log")
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")
            if os.path.getsize(path) > 200_000:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    data = f.read()
                with open(path, "w", encoding="utf-8") as f:
                    f.write(data[len(data) // 2:])
        except OSError:
            pass

    # ---- AI 配置 (每个 AI 各用一份; 规则页的 AI 建议用默认的那份) ----
    def profile(self, persona: str = None, *, isolated: bool = False) -> dict:
        """这个人设现在用的 API 配置的接口参数. isolated=True 时不绑定主聊天 CLI 会话，避免内部系统任务串台."""
        persona = persona or self.persona_name()
        cid = self.ai.config_for(persona)
        prof = dict(self.ai.profile(cid), _module='comm')
        if isolated:
            prof['_session_isolated'] = True
        if not isolated and ai_assist.is_cli_profile(prof):
            # 会话存档跟着聊天对象走；OIT 仍只显示自己的干净消息记录。
            target_pid = pid_of(persona) if persona else self.pid
            if target_pid and target_pid != self.pid:
                st = self._state_of(target_pid)
                sessions = st.setdefault("cli_sessions", {})
                source = st.get('messages') or []
            else:
                sessions = self.cfg.setdefault("cli_sessions", {})
                source = self.messages
            from ai_assist import session_guard
            from .comm_delivery import reply_parts
            # 只核对业务可见历史，时间、操作提示和召回内容不影响分支校验。
            visible = [m for m in source if m.get('role') in ('me', 'ai') and 'pending_reply' not in m]
            end = next((i + 1 for i in range(len(visible) - 1, -1, -1) if visible[i]['role'] == 'ai'), 0)
            rows = [('assistant', m.get('text')) if m['role'] == 'ai' else
                    ('user', [m.get('uid'), m.get('text'), m.get('img')]) for m in visible[max(0, end - 512):]]
            hashes = session_guard.history(rows)
            prof['_session_history'] = hashes[:min(512, end)]
            prof['_session_next_history'] = hashes

            def displayed(reply):
                text, _ = clean_reply(tension_clean(reply))
                return reply_parts(to_halfwidth(text) if is_claudia(persona) else text)

            prof['_session_visible'] = displayed
            prof["_session_store"] = sessions
            prof["_session_key"] = f"{persona}:{cid}"
        return prof

    def main_profile(self) -> dict:
        """Return the global main model selected in settings, without persona overrides."""
        cid = self.ai.config_for("")
        return self.ai.profile(cid)

    def config_options(self) -> list:
        """沟通页下拉框: [{"id", "name", "model"}]."""
        return self.ai.configs()

    def current_config(self) -> str:
        return self.ai.config_for(self.persona_name())

    def set_config(self, cid: str):
        if not cid or cid == self.current_config():
            return
        self.ai.assign_config(self.persona_name(), cid)
        self.ai.save()
        self._changed()

    def ocr_image(self, path: str) -> str:
        """识别字体 (沟通页 🖼): 让模型把这张图片上的文字读出来, 返回文字 (没有文字 = ""). 阻塞, 要放在后台线程里调; 失败抛 AIError.
        OCR 图片只用于单次独立识别, 不存下来, 也不会进聊天记录; 聊天图片通过单独的发送入口附在用户消息中. """
        try:
            if os.path.getsize(path) > ai_assist.OCR_MAX_BYTES:
                raise ai_assist.AIError("format", "图片太大了 (最大 4.5 MB)")
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            raise ai_assist.AIError("format", "打不开这张图片.")
        started = time.monotonic()
        self.log(f"OCR start bytes={len(data)}")
        try:
            profile = self.ai.task_profile("ocr", fallback=self.ai.config_for(self.persona_name()))
            text = ai_assist.ocr_image(profile, data, timeout=CHAT_TIMEOUT, chat=self.chat_fn)
        except ai_assist.AIError as e:
            self.log(f"OCR FAIL {time.monotonic() - started:.1f}s {e.kind}: {e.message}")
            raise
        self.log(f"OCR ok {time.monotonic() - started:.1f}s chars={len(text)}")
        return text

    def subagent_call(self, role: str, session: str, task: str, *, image=None,
                      max_tokens: int = 700, temperature: float = 0.2,
                      timeout: float = CHAT_TIMEOUT) -> str:
        """标准化短期子代理：每个人设/会话只保留最近五轮，不发送聊天历史。"""
        session = str(session or "default").strip()[:80] or "default"
        role = str(role or "").strip()
        with self._lock:
            agents = self.cfg.setdefault("subagents", {})
            sessions = agents.setdefault(role, {})
            history = list(sessions.get(session, [])) if isinstance(sessions, dict) else []
        profile_role = "review" if role == "music_review" else role
        profile = self.ai.task_profile(profile_role, fallback=self.ai.config_for(self.persona_name()))
        result = ai_assist.subagent_invoke(profile, role, task, history, image=image,
                                           max_tokens=max_tokens, temperature=temperature,
                                           timeout=timeout, cache=False, chat=self.chat_fn)
        updated = ai_assist.subagent_record(history, task, result)
        with self._lock:
            agents = self.cfg.setdefault("subagents", {})
            sessions = agents.setdefault(role, {})
            if isinstance(sessions, dict):
                sessions[session] = updated
            self._subagent_dirty = True
        if threading.current_thread() is threading.main_thread():
            with self._lock:
                self._subagent_dirty = False
            self.save_chat()
        return result

    def _write_loop(self):
        try:
            while True:
                with self._wlock:
                    pending, self._pending = self._pending, {}
                    if not pending:
                        self._writing = False
                        return
                for path, payload in pending.items():
                    try:
                        if isinstance(payload, str):
                            config.save_raw_json_file(path, payload)
                        else:
                            config.save_json_file(path, payload)
                    except Exception:
                        pass
        finally:
            with self._wlock:
                self._writing = False

    def flush(self, timeout: float = 5.0):
        """等后台的写盘做完 (关程序前, 以及自检)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._wlock:
                if not self._writing and not self._pending:
                    return
            time.sleep(0.01)

    def save_cfg(self):
        """设置存 comm_config.json; 现在聊的这个对象的清空时刻 / 重试 / 主动消息标记跟着它的聊天记录走, 不存在这里."""
        with self._lock:                                # 后台线程会往 cfg 里写子代理上下文, 遍历前先上锁
            out = {k: v for k, v in self.cfg.items() if k not in CHAT_KEYS and k not in ("split_send", "split_interval")}
            payload = json.dumps(out, ensure_ascii=False, separators=(",", ":"))   # 一次序列化兼作线程安全快照
        self._write_async(self.cfg_path, payload)

    def save_chat(self):
        comm_book.capture(self.cfg, self._ms())
        self.cfg["mem_fixed"] = self._active_state()["mem_fixed"]
        if len(self.messages) > KEEP:                  # 一次砍 HISTORY_STEP 的整数倍: 发给模型的历史的起点 (api_messages) 不会跟着滑
            cut = -(-(len(self.messages) - KEEP) // HISTORY_STEP) * HISTORY_STEP
            from comm.comm_memory import archive_append
            archived = archive_append(self.dir, self.pid, self.messages[:cut])
            # 归档失败时保留活动历史，避免磁盘/权限故障变成静默丢记忆。
            if archived < 0:
                self.log("CHAT archive failed; keeping history")
            else:
                self.cfg["msg_gone"] = int(self.cfg.get("msg_gone") or 0) + sum(
                    1 for m in self.messages[:cut] if m.get("role") in ("me", "ai") and not m.get("hold"))      # 砍掉的也算在信息总数里
                self.messages = self.messages[cut:]
        self._write_async(self._chat_path(self.pid), self._state_payload(self._active_state()))

    def set_cfg(self, **kw):
        if "persona" in kw:
            self.set_persona(kw.pop("persona"))
            self.save_chat()
        self.cfg.update(kw)
        if "room_react_to_move" in kw:
            self.room_store.react_to_move = bool(self.cfg.get("room_react_to_move", False))
        self.save_cfg()
        self._changed()
        if ("think_auto" in kw or "bg_pro" in kw or "mute_pro" in kw or "show_avatar" in kw
                or "sched_follow" in kw or "pro_lang" in kw or "answer_images" in kw
                or "room_auto_enter" in kw or "room_npc_always_api" in kw or "room_react_to_move" in kw
                or "coread_link" in kw):
            self._push()

    def _changed(self):
        self.version += 1
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def _push(self):
        """聊天记录有改动: 马上同步一次 (有绑定的设备时)."""
        if self.on_sync:
            try:
                self.on_sync()
            except Exception:
                pass

    def _age(self, m) -> float:
        try:
            return (self.now() - datetime.fromisoformat(m["at"])).total_seconds()
        except (KeyError, ValueError, TypeError):
            return 1e9

    def away_priority(self, sender: str, start_ms: int, end_ms: int):
        """外出设备回来后的首次同步: 外出期间它写的聊天记录优先.

        家中设备可能已经在这段时间里为旧上下文调用 API。删除这段时间内由其他设备
        写入的消息，避免它们按较晚的时间戳排在用户实际聊天后面；保留优先设备的消息。
        """
        prefix = str(sender or "")[:4]
        try:
            start_ms, end_ms = int(start_ms), int(end_ms)
        except (TypeError, ValueError):
            return
        if not prefix or end_ms <= start_ms:
            return
        self._away_chat_prio = (prefix, start_ms, end_ms)
        changed = False
        for pid in self.chat_pids():
            st = self._state_of(pid)
            kept = [m for m in st["messages"]
                    if not (start_ms <= int(m.get("ts") or 0) <= end_ms
                            and m.get("uid", "").rpartition("-")[2] != prefix)]
            if len(kept) != len(st["messages"]):
                st["messages"][:] = kept
                changed = True
                if pid == self.pid:
                    self._last_ts = max([int(m.get("ts") or 0) for m in kept] + [0])
                self._store(pid, st)
        if changed:
            self._changed()

    # ---- 设备同步 ----
    def voice_files(self):
        """只开放仍在聊天记录中的 AI 消息，清空后旧传输不能恢复缓存。"""
        files = {}
        for name in list_personas(self.personas):
            st = self._state_of(pid_of(name))
            for m in st["messages"]:
                if m["role"] == "ai" and "pending_reply" not in m and int(m["ts"]) > st["clear_ts"]:
                    path = self.voice.file(name, m)
                    files[os.path.basename(os.path.dirname(path)) + "/" + os.path.basename(path)[:-4]] = path
        return files

    def voice_played(self, keys):
        files = self.voice_files()
        for key in keys:
            if key in files:
                self.voice.mark_played(files[key])

    def voice_received(self, key, source):
        path = self.voice_files().get(key)
        if path:
            self.voice.receive(path, source)

    def sync_doc(self) -> dict:
        """随设备同步的内容: 每个对象各自最近 SYNC_N 条消息 (键里带对象的编号 pid), 再早的是各设备自己留着的; 掉出窗口不算删除."""
        doc = {f"notice:{key}": dict(val) for key, val in self.focus_notices.items()
               if 0 <= self._ms() - val["ts"] <= 90_000}
        doc["voice"] = self.voice.sync_doc()
        if isinstance(self.cfg.get("coread_link"), dict) and self.cfg["coread_link"].get("url"):
            doc["coread"] = dict(self.cfg["coread_link"])
        if isinstance(self.cfg.get("coread_offer"), dict) and self.cfg["coread_offer"].get("ts"):
            doc["coread_offer"] = dict(self.cfg["coread_offer"])
        if self.cfg.get("user_profile"):
            doc["profile"] = self.cfg["user_profile"]
        ua_ts = int(self.cfg.get("user_adult_ts") or 0)
        if ua_ts > 0:
            doc["user_adult"] = {"v": self.user_adult(), "t": ua_ts}
        elif self.user_adult():
            doc["user_adult"] = {"v": True, "t": 1}
        pp_ts = int(self.cfg.get("primary_persona_ts") or 0)
        if pp_ts > 0:
            doc["primary_persona"] = {"v": self.primary_persona(), "t": pp_ts}
        pcfg_map = self.cfg.get("partner_configs") if isinstance(self.cfg.get("partner_configs"), dict) else {}
        for p_pid, p_item in pcfg_map.items():
            if not isinstance(p_item, dict):
                continue
            p_ts = int(p_item.get("ts") or 0)
            if p_ts > 0:
                doc[f"partner_cfg:{p_pid}"] = {
                    "mode": normalize_partner_mode(p_item.get("mode")),
                    "freq": normalize_partner_freq(p_item.get("freq")),
                    "since": str(p_item.get("since") or "")[:10],
                    "t": p_ts,
                }
        doc["think"] = self.think_auto()                # 自动开思考的开关: 同上
        doc["bgpro"] = self.bg_on()
        doc["sfollow"] = self.sf_on()                   # 日程跟随的开关: 提示在主端弹, 两台设备要一致
        doc["prolang"] = self.pro_lang()                # 主动谈话语言: 调用 AI 的是主端, 两台设备要一致
        doc["avatar"] = bool(self.cfg.get("show_avatar"))      # 显示头像: 设置页的开关也同步
        doc["answer_images"] = self.answer_images_on()
        doc["room_auto_enter"] = bool(self.cfg.get("room_auto_enter", True))
        doc["room_npc_always_api"] = bool(self.cfg.get("room_npc_always_api", False))
        doc["room_react_to_move"] = bool(self.cfg.get("room_react_to_move", False))
        rec = self.cfg.get("idle_use") or {}
        if rec.get("d"):
            doc["idle"] = {"d": rec["d"], "s": float(rec.get("s") or 0)}      # 两台设备共用一份额度 (各自累计的取大的)
        if self.cfg.get("joint"):
            doc["joint"] = dict(self.cfg["joint"])           # 联合行动: 后改的为准
        if self.cfg.get("net"):
            doc["net"] = dict(self.cfg["net"])               # 限时网络: 后改的为准
        if (self.cfg.get("alarm_co") or {}).get("ts"):
            doc["alarm"] = dict(self.cfg["alarm_co"])        # 共时闹钟: 后改的为准
        for pid in set(self.chat_pids()) | set(self.cfg.get("mute_pro") or []):
            doc[f"mute:{pid}"] = self.is_muted(pid)
        for pid in self.chat_pids():
            st = self._state_of(pid)
            if st.get("life_progress_day"):
                doc[f"life_progress:{pid}"] = st["life_progress_day"]
            d = interaction_norm(st.get("interaction"))
            if d["ts"]:
                doc[f"interaction:{pid}"] = dict(d, clear=st["clear_ts"])
            agents = mem_fields(st).get("subagents") or {}
            if agents:
                doc[f"subagent:{pid}"] = agents
            for n in mem_fields(st)["mem_fixed"]:
                doc[f"milestone:{pid}:{n}"] = {"clear": st["clear_ts"]}
            for m in [x for x in st["messages"] if "pending_reply" not in x][-SYNC_N:]:
                e = {"role": m["role"], "text": m["text"], "at": m["at"], "ts": int(m["ts"])}
                if m.get("shown"):
                    e["shown"] = int(m["shown"])
                if m.get("api"):
                    e["api"] = m["api"]
                if m.get("img"):
                    e["img"] = os.path.basename(str(m["img"]))
                if m.get("answer_image"):
                    e["answer_image"] = True
                if m.get("wait"):
                    e["wait"] = m["wait"]
                if m.get("hold"):
                    e["hold"] = True                          # 还在藏着的 (打字延时 / 等空闲): 内容也要同步, 对方也先藏着 (1.0.438)
                if m.get("late"):
                    e["late"] = True
                if m.get("due"):
                    e["due"] = int(m["due"])
                if m.get("reply_after"):
                    e["reply_after"] = int(m["reply_after"])
                if m.get("pinged"):
                    e["pinged"] = True
                if m["role"] == "me" and m.get("no_reply"):
                    e["no_reply"] = True
                if m.get("chased"):
                    e["chased"] = True                         # 一条消息最多追问一次, 换主端不能重追
                doc[f"m:{pid}:{m['uid']}"] = e
            if st["pro_key"]:
                doc[f"pro:{pid}"] = st["pro_key"]
            if st["retry"]:
                doc[f"retry:{pid}"] = dict(st["retry"])
            if st["clear_ts"]:
                doc[f"clear:{pid}"] = int(st["clear_ts"])
            if int(st.get("cut_until") or 0) > self._ms():
                doc[f"cut:{pid}"] = int(st["cut_until"])
            if love_norm(st.get("love"))["ts"]:
                doc[f"love:{pid}"] = love_norm(st.get("love"))      # 亲密关系 / 告白: 后改的为准
            if st["relationship"]["ts"]:
                doc[f"relationship:{pid}"] = st["relationship"]
            if shift_norm(st.get("shift")):
                doc[f"shift:{pid}"] = shift_norm(st.get("shift"))   # 起点平移记录: 两边合起来 (按记下的时刻去重)
            if sleep_delay_norm(st.get("sleep_delay")):
                doc[f"sleep_delay:{pid}"] = sleep_delay_norm(st.get("sleep_delay"))
            if tired_break_norm(st.get("tired_break")):
                doc[f"tired_break:{pid}"] = tired_break_norm(st.get("tired_break"))
            mem_t = max(int(st.get("mem_ts") or 0), int(st.get("mem_auto_ts") or 0), int(st.get("mem_live_ts") or 0))
            comm_book.capture(st, self._ms())
            rows = st.get('memory_book', {}).get('rows', {})
            if rows:
                doc[f"book:{pid}"] = {"clear": st['clear_ts'], "rows": rows}
            if mem_t > 0:
                doc[f"mem:{pid}"] = {
                    "clear": st['clear_ts'], "book": bool(rows),
                    "a": str(st.get("mem_auto") or ""),
                    "e": str(st.get("mem_live") or ""),
                    "u": int(st.get("mem_upto") or 0),
                    "t": mem_t,
                    "at": int(st.get("mem_auto_ts") or 0) or (mem_t if st.get("mem_auto") else 0),
                    "et": int(st.get("mem_live_ts") or 0) or (mem_t if st.get("mem_live") else 0),
                }
        return doc

    def apply_doc(self, changes: dict):
        """别的设备发来的改动 (界面线程)."""
        touched = {}                                            # pid -> [状态, 消息有没有变]
        cleared_active = False
        fresh = []                                              # 这次新并进来的消息: (对象编号, 消息)

        def st_of(pid):
            if pid not in touched:
                touched[pid] = [self._state_of(pid), False, {m["uid"] for m in self._state_of(pid)["messages"]}]
            return touched[pid]

        retry_pids = {k[6:] for k in changes if isinstance(k, str) and k.startswith("retry:")}
        for key in sorted(changes, key=lambda k: not k.startswith("clear:")):      # 清空先处理: 之前的记录不会再并进来
            val = changes[key]
            kind, _, rest = key.partition(":")
            if key == "voice":
                self.voice.apply_doc(val)
                self._changed()
                continue
            if key == "coread" and isinstance(val, dict):
                url = str(val.get("url") or "")[:1000]
                access_key = str(val.get("access_key") or "")[:200]
                if url.startswith("http://") and access_key and self.cfg.get("coread_link") != {"url": url, "access_key": access_key}:
                    self.cfg["coread_link"] = {"url": url, "access_key": access_key}
                    self.save_cfg()
                continue
            if key == "coread_offer" and isinstance(val, dict):
                state = str(val.get("state") or "")
                pid = str(val.get("pid") or "")[:32]
                ts = int(val.get("ts") or 0)
                if state in ("queued", "invite", "") and pid and ts > int((self.cfg.get("coread_offer") or {}).get("ts") or 0):
                    self.cfg["coread_offer"] = {"id": str(val.get("id") or "")[:64], "pid": pid,
                                                 "state": state, "ts": ts,
                                                 "message": str(val.get("message") or "")[:128]}
                    self.save_cfg()
                    self._changed()
                continue
            if kind == "notice":
                if isinstance(val, dict) and isinstance(val.get("text"), str) and isinstance(val.get("ts"), (int, float)):
                    if 0 <= self._ms() - val["ts"] <= 90_000:
                        rec = self.focus_notices.setdefault(rest, dict(val))
                        rec["shown"] = bool(rec.get("shown") or val.get("shown"))
                continue
            if kind == "interaction" and isinstance(val, dict):
                st = st_of(rest)[0]
                incoming = interaction_norm(val)
                current = interaction_norm(st.get("interaction"))
                from .comm_offenses import offenses_norm
                same_chat = int(val.get("clear") or 0) == st["clear_ts"]
                merged = dict(incoming if same_chat and incoming["ts"] > current["ts"] else current)
                merged["offenses"] = offenses_norm(current["offenses"] + incoming["offenses"])
                if merged != current:
                    merged["ts"] = max(merged["ts"], st["clear_ts"] + 1)
                    st["interaction"] = merged
                    touched[rest][1] = True
                continue
            if kind == "life_progress" and isinstance(val, str):
                try:
                    day = datetime.strptime(val, "%Y-%m-%d").date().isoformat()
                except ValueError:
                    continue
                if day != val:
                    continue
                st = st_of(rest)[0]
                if day > str(st.get("life_progress_day") or ""):
                    st["life_progress_day"] = day
                    touched[rest][1] = True
                continue
            if kind == "subagent" and isinstance(val, dict):
                st = st_of(rest)[0]
                incoming = mem_fields({"subagents": val})["subagents"]
                if incoming != mem_fields(st)["subagents"]:
                    st["subagents"] = incoming
                    touched[rest][1] = True
                continue
            if kind == "milestone" and isinstance(val, dict):
                pid, _, threshold = rest.partition(":")
                if not threshold.isdigit() or int(threshold) not in config.COMM_MESSAGE_MILESTONES:
                    continue
                st = st_of(pid)[0]
                if val.get("clear") != st["clear_ts"]:
                    continue
                fixed = mem_fields(st)["mem_fixed"]
                if int(threshold) not in fixed:
                    st["mem_fixed"] = sorted(fixed + [int(threshold)])
                    touched[pid][1] = True
            elif kind == "clear":
                pid = rest
                try:
                    t = int(val)
                except (TypeError, ValueError):
                    continue
                st, _d, _k = st_of(pid)
                if t > st["clear_ts"]:
                    for name in list_personas(self.personas):
                        if pid_of(name) == pid:
                            self.voice.clear(name)
                    from .comm_memory import archive_clear
                    archive_clear(self.dir, pid, t)
                    from .comm_maintenance import cleared
                    st.update(clear_ts=t, memory_book={}, dream_notes={}, dream_day="", cli_sessions={},
                              dream_state=cleared(st), mem_batch={},
                              mem_auto="", mem_live="", mem_upto=0, mem_ts=t, mem_auto_ts=t, mem_live_ts=t)
                    st["relationship"] = relationship_result_norm({})
                    offenses = interaction_norm(st.get("interaction"))["offenses"]
                    st["interaction"] = interaction_norm({"offenses": offenses, "ts": t + 1 if offenses else 0})
                    st["mem_fixed"] = []
                    st["msg_gone"] = 0       # 清空旧对话的累计数量，不能重新补出已清除的门槛。
                    st["messages"][:] = [m for m in st["messages"] if int(m["ts"]) > t]
                    st["retry"] = {}
                    touched[pid][1] = True
                    touched[pid][2] = {m["uid"] for m in st["messages"]}
                    if pid == self.pid:
                        cleared_active = True
            elif kind == "m" and isinstance(val, dict):
                pid, _, uid = rest.partition(":")
                try:
                    ts = int(val.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                st, _d, known = st_of(pid)
                if ts <= st["clear_ts"] or val.get("role") not in ("me", "ai", "sys"):
                    continue
                if uid in known:
                    shown = int(val.get("shown") or 0)
                    existing = next((m for m in st["messages"] if m["uid"] == uid), None)
                    if existing is not None:
                        if shown > int(existing.get("shown") or 0):
                            existing["shown"] = shown
                            touched[pid][1] = True
                        if val.get("img") and not existing.get("img"):
                            existing["img"] = os.path.basename(str(val["img"]))
                            touched[pid][1] = True
                        if val.get("answer_image") and not existing.get("answer_image"):
                            existing["answer_image"] = True
                            touched[pid][1] = True
                        if existing.get("hold") and not val.get("hold") and not isinstance(val.get("due"), (int, float)) and not self.blocked():
                            existing.pop("hold", None)
                            existing.pop("due", None)
                            existing.pop("late", None)
                            if val.get("at") and str(val["at"]) != existing.get("at"):
                                existing["at"] = str(val["at"])
                            touched[pid][1] = True
                    if val.get("role") == "me" and val.get("no_reply") is True:
                        existing = next((m for m in st["messages"] if m["uid"] == uid and m["role"] == "me"), None)
                        if existing is not None and not existing.get("no_reply"):
                            existing["no_reply"] = True
                            touched[pid][1] = True
                    if val.get("pinged") is True:
                        existing = next((m for m in st["messages"] if m["uid"] == uid and not m.get("pinged")), None)
                        if existing is not None:
                            existing["pinged"] = True
                            touched[pid][1] = True
                    if val.get("chased") is True:
                        existing = next((m for m in st["messages"] if m["uid"] == uid and not m.get("chased")), None)
                        if existing is not None:
                            existing["chased"] = True
                            touched[pid][1] = True
                    continue
                m = {"id": self._take_id(), "uid": uid, "role": val["role"], "text": str(val.get("text") or ""),
                     "at": str(val.get("at") or ""), "ts": ts}
                if isinstance(val.get("shown"), (int, float)) and val["shown"] > 0:
                    m["shown"] = int(val["shown"])
                if m["role"] == "me" and val.get("no_reply") is True:
                    m["no_reply"] = True
                if val.get("api"):
                    m["api"] = str(val["api"])
                if val.get("img"):
                    m["img"] = os.path.basename(str(val["img"]))
                if val.get("answer_image"):
                    m["answer_image"] = True
                if isinstance(val.get("wait"), (int, float)) and 0 < val["wait"] <= WAIT_MAX_MIN:
                    m["wait"] = float(val["wait"])
                if m["role"] == "ai" and self.blocked() and not m.get("shown") and self._ms() - ts < 5 * 60_000:       # 不能用沟通的时候同步来的也先藏起来
                    m["hold"] = True
                if val.get("hold") or isinstance(val.get("due"), (int, float)):
                    m["hold"] = True                            # 对方那边还在藏着的: 这边也先藏着 (1.0.438)
                if val.get("late"):
                    m["late"] = True
                if isinstance(val.get("due"), (int, float)):
                    m["due"] = int(val["due"])
                if isinstance(val.get("reply_after"), (int, float)):
                    m["reply_after"] = int(val["reply_after"])
                if val.get("pinged") is True:
                    m["pinged"] = True
                if val.get("chased") is True:
                    m["chased"] = True
                st["messages"].append(m)
                fresh.append((pid, m))
                known.add(uid)
                touched[pid][1] = True
                if m["role"] == "ai":
                    if pid not in retry_pids:
                        st["retry"] = {}
                    if not (self._is_viewing() and pid == self.pid) and not m.get("hold"):
                        self.unread += 1
            elif key == "idle" and isinstance(val, dict):
                try:
                    d, s = str(val["d"]), float(val["s"])
                except (KeyError, TypeError, ValueError):
                    continue
                mine = self.cfg.get("idle_use") or {}
                if d == f"{self.now():%Y-%m-%d}" and (mine.get("d") != d or s > float(mine.get("s") or 0)):
                    self.cfg["idle_use"] = {"d": d, "s": s}
                    self.save_cfg()
                    self._changed()
            elif key == "joint" and isinstance(val, dict):
                try:
                    t = int(val.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if t > int((self.cfg.get("joint") or {}).get("ts") or 0):
                    self.cfg["joint"] = dict(val)
                    self.save_cfg()
                    self._changed()
            elif key == "net" and isinstance(val, dict):
                try:
                    t = int(val.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if t > int((self.cfg.get("net") or {}).get("ts") or 0):
                    self.cfg["net"] = dict(val)
                    self.save_cfg()
                    self._changed()
            elif key == "alarm" and isinstance(val, dict):
                try:
                    t = int(val.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if t > int((self.cfg.get("alarm_co") or {}).get("ts") or 0):
                    self.cfg["alarm_co"] = {"pid": str(val.get("pid") or ""), "devs": [str(x) for x in (val.get("devs") or [])], "ts": t}
                    self.save_cfg()
                    self._changed()
            elif key == "sfollow" and isinstance(val, bool):
                if val != self.sf_on():
                    self.cfg["sched_follow"] = val
                    self.save_cfg()
                    self._changed()
            elif key == "prolang" and isinstance(val, str):
                new = val.strip()[:MAX_PRO_LANG]
                if new != self.pro_lang():
                    self.cfg["pro_lang"] = new
                    self.save_cfg()
                    self._changed()
            elif key == "bgpro" and isinstance(val, bool):
                if val != self.bg_on():
                    self.cfg["bg_pro"] = val
                    self.save_cfg()
                    self._changed()
            elif kind == "mute" and isinstance(val, bool):
                if val != self.is_muted(rest):
                    cur = [p for p in (self.cfg.get("mute_pro") or []) if p != rest]
                    self.cfg["mute_pro"] = cur + [rest] if val else cur
                    self.save_cfg()
                    self._changed()
            elif key == "think" and isinstance(val, bool):
                if val != self.think_auto():
                    self.cfg["think_auto"] = val
                    self.save_cfg()
                    self._changed()
            elif key == "avatar" and isinstance(val, bool):
                if val != bool(self.cfg.get("show_avatar")):
                    self.cfg["show_avatar"] = val
                    self.save_cfg()
                    self._changed()
            elif key == "answer_images" and isinstance(val, bool):
                if val != self.answer_images_on():
                    self.cfg["answer_images"] = val
                    self.save_cfg()
                    self._changed()
            elif key == "room_auto_enter" and isinstance(val, bool):
                if val != bool(self.cfg.get("room_auto_enter", True)):
                    self.cfg["room_auto_enter"] = val
                    self.save_cfg()
                    self._changed()
            elif key == "room_npc_always_api" and isinstance(val, bool):
                if val != bool(self.cfg.get("room_npc_always_api", False)):
                    self.cfg["room_npc_always_api"] = val
                    self.save_cfg()
                    self._changed()
            elif key == "room_react_to_move" and isinstance(val, bool):
                if val != bool(self.cfg.get("room_react_to_move", False)):
                    self.cfg["room_react_to_move"] = val
                    self.room_store.react_to_move = val
                    self.save_cfg()
                    self._changed()
            elif key == "profile":
                new = str(val or "")[:MAX_PROFILE] if val is not None else ""
                if new != self.cfg.get("user_profile"):
                    self.cfg["user_profile"] = new
                    self.save_cfg()
                    self._changed()
            elif key == "user_adult":
                local_ts = int(self.cfg.get("user_adult_ts") or 0)
                if isinstance(val, dict):
                    try:
                        rem_t = int(val.get("t") or 0)
                    except (TypeError, ValueError):
                        continue
                    rem_v = bool(val.get("v"))
                    if rem_t > local_ts:
                        self.cfg["user_adult"] = rem_v
                        self.cfg["user_adult_ts"] = rem_t
                        self.save_cfg()
                        self._changed()
                elif val is True and local_ts == 0 and not self.user_adult():
                    self.cfg["user_adult"] = True
                    self.cfg["user_adult_ts"] = 1
                    self.save_cfg()
                    self._changed()
            elif key == "primary_persona" and isinstance(val, dict):
                local_ts = int(self.cfg.get("primary_persona_ts") or 0)
                try:
                    rem_t = int(val.get("t") or 0)
                except (TypeError, ValueError):
                    continue
                rem_v = str(val.get("v") or "").strip()
                if rem_t > local_ts:
                    self.cfg["primary_persona"] = rem_v
                    self.cfg["primary_persona_ts"] = rem_t
                    self.save_cfg()
                    self._changed()
            elif kind == "partner_cfg" and isinstance(val, dict) and rest:
                try:
                    rem_t = int(val.get("t") or 0)
                except (TypeError, ValueError):
                    continue
                pcfg = self.cfg.setdefault("partner_configs", {})
                if not isinstance(pcfg, dict):
                    pcfg = {}
                    self.cfg["partner_configs"] = pcfg
                cur = pcfg.get(rest) if isinstance(pcfg.get(rest), dict) else {}
                if rem_t > int(cur.get("ts") or 0):
                    pcfg[rest] = {
                        "mode": normalize_partner_mode(val.get("mode")),
                        "freq": normalize_partner_freq(val.get("freq")),
                        "since": str(val.get("since") or "")[:10],
                        "ts": rem_t,
                    }
                    self.save_cfg()
                    self._changed()
            elif kind == "pro" and isinstance(val, str):             # 已经处理过的主动消息时间点: 两边合起来
                st = st_of(rest)[0]
                have = [k for k in st["pro_key"].split("|") if k]
                add = [k for k in val.split("|") if k and k not in have]
                if add:
                    st["pro_key"] = "|".join((have + add)[-PROACTIVE_KEEP:])
                    touched[rest][1] = True
            elif kind == "cut" and isinstance(val, (int, float)) and not isinstance(val, bool):
                st = st_of(rest)[0]                                  # 对方切断了谈话: 取更晚的
                if int(val) > int(st.get("cut_until") or 0):
                    st["cut_until"] = int(val)
                    touched[rest][1] = True
            elif kind == "love" and isinstance(val, dict):
                st = st_of(rest)[0]
                nv = love_norm(val)
                if nv["ts"] > love_norm(st.get("love"))["ts"]:
                    st["love"] = nv
                    touched[rest][1] = True
            elif kind == "relationship" and isinstance(val, dict):
                st = st_of(rest)[0]
                incoming = relationship_result_norm(val)
                if incoming["ts"] > max(st["clear_ts"], st["relationship"]["ts"]):
                    st["relationship"] = incoming
                    touched[rest][1] = True
            elif kind == "shift" and isinstance(val, list):
                st = st_of(rest)[0]
                have = shift_norm(st.get("shift"))
                merged = shift_norm(have + shift_norm(val))
                if merged != have:
                    st["shift"] = merged
                    touched[rest][1] = True
            elif kind == "sleep_delay" and isinstance(val, list):
                st = st_of(rest)[0]
                have = sleep_delay_norm(st.get("sleep_delay"))
                merged = sleep_delay_norm(have + sleep_delay_norm(val))
                if merged != have:
                    st["sleep_delay"] = merged
                    touched[rest][1] = True
            elif kind == "tired_break" and isinstance(val, list):
                st = st_of(rest)[0]
                have = tired_break_norm(st.get("tired_break"))
                merged = tired_break_norm(have + tired_break_norm(val))
                if merged != have:
                    st["tired_break"] = merged
                    touched[rest][1] = True
            elif kind == "retry":
                st_of(rest)[0]["retry"] = dict(val) if isinstance(val, dict) else {}
                touched[rest][1] = True
            elif kind == "book" and isinstance(val, dict):
                st = st_of(rest)[0]
                if comm_book.merge(st, val, self._ms(), self.now().date().isoformat()):
                    stamp = max(r['ts'] for r in st['memory_book']['rows'].values())
                    for field in ('mem_ts', 'mem_live_ts', 'mem_auto_ts'):
                        st[field] = max(stamp, st.get(field, 0))
                    touched[rest][1] = True
            elif kind == "mem" and isinstance(val, dict):            # 记忆卡: 支持按 mem_auto_ts / mem_live_ts 独立合并，兼容旧端单时间戳
                st = st_of(rest)[0]
                try:
                    t = int(val.get("t") or 0)
                except (TypeError, ValueError):
                    continue
                clear_ts = int(st.get("clear_ts") or 0)
                if val.get('clear', clear_ts) != clear_ts:
                    continue
                if val.get('book') or f'book:{rest}' in changes:
                    upto = comm_book._int(val.get('u'))
                    if upto > max(clear_ts, st.get('mem_upto', 0)):
                        st['mem_upto'] = upto
                        touched[rest][1] = True
                    continue
                has_split = ("at" in val) or ("et" in val)
                if has_split:
                    try:
                        at_ts = int(val.get("at") or 0)
                        et_ts = int(val.get("et") or 0)
                    except (TypeError, ValueError):
                        continue
                    local_at = int(st.get("mem_auto_ts") or 0) or (int(st.get("mem_ts") or 0) if st.get("mem_auto") else 0)
                    local_et = int(st.get("mem_live_ts") or 0) or (int(st.get("mem_ts") or 0) if st.get("mem_live") else 0)
                    changed_mem = False
                    if at_ts > local_at:
                        if clear_ts > at_ts:
                            st["mem_auto"] = ""
                            st["mem_upto"] = 0
                        else:
                            st["mem_auto"] = str(val.get("a") or "")[:MEM_MAX]
                            st["mem_upto"] = max(int(st.get("mem_upto") or 0), int(val.get("u") or 0))
                        st["mem_auto_ts"] = at_ts
                        changed_mem = True
                    if et_ts > local_et:
                        if clear_ts > et_ts:
                            st["mem_live"] = ""
                        else:
                            st["mem_live"] = str(val.get("e") or "")[:MEM_MAX]
                        st["mem_live_ts"] = et_ts
                        changed_mem = True
                    if changed_mem:
                        st["mem_ts"] = max(int(st.get("mem_ts") or 0), int(st.get("mem_auto_ts") or 0), int(st.get("mem_live_ts") or 0), t)
                        touched[rest][1] = True
                else:
                    if t <= int(st.get("mem_ts") or 0):
                        continue
                    if clear_ts > t:                    # 自动摘要比清空还早: 不要 (旧对话的摘要)
                        st["mem_auto"] = ""
                        st["mem_live"] = ""
                        st["mem_upto"] = 0
                    else:
                        st["mem_auto"] = str(val.get("a") or "")[:MEM_MAX]
                        st["mem_live"] = str(val.get("e") or "")[:MEM_MAX]
                        st["mem_upto"] = int(val.get("u") or 0)
                    st["mem_ts"] = t
                    st["mem_auto_ts"] = t
                    st["mem_live_ts"] = t
                    touched[rest][1] = True
        for pid, (st, dirty, _known) in touched.items():
            if not dirty:
                continue
            st["messages"].sort(key=lambda m: (m["ts"], m["uid"]))
            if pid == self.pid:
                self._last_ts = max(self._last_ts, max([int(m["ts"]) for m in st["messages"]] + [0]))
            self._store(pid, st)
        if cleared_active:
            self._mem_next = self._dream_next = self._follow_at = 0
            self._follow_msg = ""
            self._again = self._catchup = False
            self._music_actions.clear()
            self.unread = 0
            self.error = ""
            self._epoch += 1
            self.reload_schedule("新对话")
        if touched:
            self._changed()
        # 同步消息的音频由原设备传输；缺失时手动播放仍可生成。
        self._synced_ping([m for pid, m in fresh if pid == self.pid])
        self._synced_handle_user(fresh)

    def _synced_handle_user(self, fresh: list):
        """手机等其他设备同步来新的用户消息时，若本机（PC）是主端且可处理，立即接管回复。"""
        if not fresh or not self.leader() or self.hard_block() or self._ai_problem():
            return
        now_ms = self._ms()
        recent_me = [
            (pid, m) for pid, m in fresh
            if m.get("role") == "me" and not m.get("no_reply")
            and 0 <= now_ms - int(m.get("ts") or 0) <= 5 * 60 * 1000
        ]
        if not recent_me:
            return
        active_me = [m for pid, m in recent_me if pid == self.pid]
        if active_me:
            if self.busy:
                self._again = True
            elif self.unanswered():
                self.log("HANDOVER 收到远端同步用户消息，由本机 PC 接管处理")
                self._ask_user()
            return
        # 若 PC 未在查看聊天且空闲，自动切到手机刚发言的对象并接管回复
        if not self.busy and not self.viewing and not any("pending_reply" in m for m in self.messages):
            target_pid = recent_me[-1][0]
            target_name = next((n for n in list_personas(self.personas) if pid_of(n) == target_pid), "")
            if target_name and self.set_persona(target_name) and self.unanswered():
                self.log(f"HANDOVER 切换至 {target_name} 接管远端同步用户消息")
                self._ask_user()

    def _synced_ping(self, fresh: list):
        """别的设备刚收到的新消息同步过来了: 还没在原设备响过且这台不在沟通页面的话提示一声."""
        now = self._ms()
        eligible = [
            m for m in fresh
            if m["role"] == "ai" and not m.get("hold") and not m.get("pinged") and now - int(m["ts"]) <= 90 * 1000
        ]
        if eligible and self._ping():
            for m in eligible:
                m["pinged"] = True
            self.save_chat()

    # ---- 状态 ----
    def persona_name(self) -> str:
        n = self.cfg.get("persona") or ""
        return n if has_persona(self.personas, n) else ""

    # ---- 人设文件被手动修改 ----
    def _persona_backup_path(self, name: str) -> str:
        return os.path.join(self._persona_backup_dir, name)

    def _read_persona_raw(self, name: str):
        if not name or name != os.path.basename(name):
            return None
        try:
            return read_file(os.path.join(self.personas, name))
        except (OSError, ValueError):
            return None

    def _write_persona_raw(self, name: str, text: str):
        try:
            write_file(os.path.join(self.personas, name), text)
            invalidate_dir_scope()
            return True
        except (OSError, ValueError):
            return False

    def _backup_persona_file(self, name: str):
        """把当前内容记成"上次看到的样子" (升级内置提示词后也调用, 免得被当成手动修改)."""
        text = self._read_persona_raw(name)
        if text is None:
            return
        try:
            os.makedirs(self._persona_backup_dir, exist_ok=True)
            write_file(self._persona_backup_path(name), text)
        except (OSError, ValueError):
            pass

    def check_persona_changes(self):
        """检查人设文件有没有被手动改过. 返回 {"name", "old", "new"} 或 None; 同一份内容只问一次."""
        if self._persona_pending is not None:
            return None
        try:
            os.makedirs(self._persona_backup_dir, exist_ok=True)
        except (OSError, ValueError):
            return None
        for name in list_personas(self.personas) + companion_files(self.personas):
            path = os.path.join(self.personas, name)
            try:
                st = os.stat(path)
            except (OSError, ValueError):
                continue
            sig = (st.st_mtime_ns, st.st_size)
            if self._persona_sig.get(name) == sig:
                continue
            self._persona_sig[name] = sig
            cur = self._read_persona_raw(name)
            if cur is None:
                continue
            bpath = self._persona_backup_path(name)
            if not os.path.isfile(bpath):
                self._backup_persona_file(name)                 # 第一次见到这个文件: 以现在为准
                continue
            try:
                old = read_file(bpath)
            except (OSError, ValueError):
                self._backup_persona_file(name)
                continue
            if cur != old:
                self._persona_pending = (name, f"{zlib.crc32(cur.encode('utf-8')):08x}")
                return {"name": name, "old": old, "new": cur}
        return None

    def resolve_persona_change(self, name: str, accept: bool):
        """确认更新或还原人设文件，保留聊天历史。"""
        old = None
        try:
            old = read_file(self._persona_backup_path(name))
        except (OSError, ValueError):
            pass
        if accept:
            cur = self._read_persona_raw(name)
            if cur is not None:
                migrate_file(os.path.join(self.personas, name))
                self._backup_persona_file(name)
        elif old is not None:
            self._write_persona_raw(name, old)
        if self.persona_name() in (name, base_persona_of(self.personas, name)):
            self.reload_schedule("更新人设" if accept else "还原人设")
        self._persona_pending = None
        self._persona_sig.pop(name, None)
        self._changed()
        if accept or old is not None:
            self._push()

    def _upgrade_assistant_prompt(self):
        """仅升级已知的旧内置 Assistant 文本；用户改过的内容保持不动。"""
        path = os.path.join(self.personas, ASSISTANT_PERSONA)
        if not os.path.isfile(path):
            return
        try:
            current = read_file(path)
        except (OSError, ValueError):
            return
        current_builtin = BUILTIN_PERSONAS[ASSISTANT_PERSONA]
        legacies = [current_builtin.replace(ASSISTANT_SLEEP_LINE, ""),
                    current_builtin.replace(ASSISTANT_SLEEP_LINE, "").replace(ASSISTANT_DETAIL_LINE, "")]
        new_head = "你是名为 Assistant 的 AI 助手. 请根据当前对话自然回应用户, 表达风格、语气、篇幅和话题由你结合上下文判断. 你可以提问、追问、提出建议, 也可以参与闲聊与讨论, 不必固定采用正式或克制的表达.\n"
        old_head = ("你是名为 Assistant 的助理, 用语正式, 克制, 不口语化.\n"
                    "你不使用感叹号, 表情符号, 网络用语, 不撒娇, 不寒暄.\n"
                    "你只处理学习 / 工作相关的话题. 用户提出其他话题 (娱乐, 情感, 闲聊, 生活琐事等) 时, 用一句正式的话拒绝, 说明你只处理学习 / 工作话题, 不展开, 不追问.\n"
                    "你不追问, 也不主动提出后续问题; 用户问什么, 就一次性把能回答的回答完, 然后停止.\n")
        old3 = "3. 只处理学习 / 工作话题; 其他话题用一句正式的话拒绝, 不要填写refuse=true, 不展开, 不追问."
        old4 = "4. 一次性把答案说完, 不追加问题, 不填写wait_minutes, 不说\"还有什么可以帮你\"之类的客套话."
        old_prompt = current_builtin.replace(new_head, old_head, 1).replace(
            "3. 根据用户当前的话题和意图自然回复.", old3, 1).replace(
            "4. 可以在适合时追问或提出后续建议.", old4, 1)
        legacies.extend((old_prompt, old_prompt.replace("\n\n【日程】", "\n" + ASSISTANT_DETAIL_LINE + "\n【日程】")))
        normalized = native_persona_text(current).strip()
        known = {native_persona_text(x).strip() for x in (current_builtin, *legacies)}
        if normalized not in known:
            return
        if current.strip() == current_builtin.strip():
            return
        try:
            write_file(path, current_builtin)
            invalidate_dir_scope()
            self._backup_persona_file(ASSISTANT_PERSONA)
        except (OSError, ValueError):
            pass

    # ---- Claudia: 第一次升级时覆盖没改过的文件; 之后手动改过就提醒 ----
    def _claudia_path(self) -> str:
        return os.path.join(self.personas, DEFAULT_PERSONA)

    def _write_claudia_builtin(self, force: bool = True):
        """force=False (自动升级): 日程文件只在缺 / 是更早的内置版本时才换, 用户改过的不动."""
        try:
            os.makedirs(self.personas, exist_ok=True)
            write_file(self._claudia_path(), BUILTIN_PERSONAS[DEFAULT_PERSONA])
            rpath = os.path.join(self.personas, DEFAULT_ROUTINE)
            cur = self._read_persona_raw(DEFAULT_ROUTINE)
            if force or cur is None or cur.strip() in {x.strip() for x in ROUTINE_LEGACIES} or not cur.strip():
                write_file(rpath, BUILTIN_PERSONAS[DEFAULT_ROUTINE])
            bpath = os.path.join(self.personas, DEFAULT_BACKGROUND)
            cur = self._read_persona_raw(DEFAULT_BACKGROUND)
            if force or cur is None or cur.strip() in {x.strip() for x in BACKGROUND_LEGACIES} or not cur.strip():
                write_file(bpath, BUILTIN_PERSONAS[DEFAULT_BACKGROUND])
            if force:
                write_file(os.path.join(self.personas, DEFAULT_EXAMPLE), BUILTIN_PERSONAS[DEFAULT_EXAMPLE])
                write_file(os.path.join(self.personas, DEFAULT_PROFILE), BUILTIN_PERSONAS[DEFAULT_PROFILE])
                write_file(os.path.join(self.personas, DEFAULT_PARTNER_PROFILE), BUILTIN_PERSONAS[DEFAULT_PARTNER_PROFILE])
            else:
                pcur = self._read_persona_raw(DEFAULT_PROFILE)
                if pcur is None or not pcur.strip():
                    write_file(os.path.join(self.personas, DEFAULT_PROFILE), BUILTIN_PERSONAS[DEFAULT_PROFILE])
                ppcur = self._read_persona_raw(DEFAULT_PARTNER_PROFILE)
                if ppcur is None or not ppcur.strip():
                    write_file(os.path.join(self.personas, DEFAULT_PARTNER_PROFILE), BUILTIN_PERSONAS[DEFAULT_PARTNER_PROFILE])
        except (OSError, ValueError):
            pass
        invalidate_dir_scope()

    def _write_backup_text(self, name: str, text: str):
        try:
            os.makedirs(self._persona_backup_dir, exist_ok=True)
            write_file(self._persona_backup_path(name), text)
        except (OSError, ValueError):
            pass

    def _migrate_claudia(self):
        """第一次带上这个检查的版本: 没改过的 Claudia 换成当前内置版本; 认不出来的 (用户改过) 留着,
        备份写成当前内置版本，之后 check_persona_changes 会弹出修改确认。"""
        if self.cfg.get("claudia_migrated"):
            return
        if os.path.isfile(self._claudia_path()) and not self.cfg.get("claudia_modified"):
            current = (self._read_persona_raw(DEFAULT_PERSONA) or "").strip()
            known = {BUILTIN_PERSONAS[DEFAULT_PERSONA].strip()} | {x.strip() for x in CLAUDIA_LEGACIES}
            if current and current not in known:                 # 用户改过的: 不能静默覆盖
                self._write_backup_text(DEFAULT_PERSONA, BUILTIN_PERSONAS[DEFAULT_PERSONA])
            else:
                self._write_claudia_builtin(force=False)
                self._backup_persona_file(DEFAULT_PERSONA)
                self._backup_persona_file(DEFAULT_ROUTINE)
                self._backup_persona_file(DEFAULT_BACKGROUND)
        self.cfg["claudia_migrated"] = True
        self._claudia_sig = None
        self.save_cfg()

    def _upgrade_claudia_prompt(self):
        """更早版本内置过的 Claudia 提示词 (用户没改过的) 自动换成当前内置版本.
        改过的不动, 交给 check_persona_changes 提醒."""
        path = self._claudia_path()
        if not os.path.isfile(path):
            return
        try:
            current = read_file(path)
        except (OSError, ValueError):
            return
        if current.replace("\r\n", "\n").strip() == BUILTIN_PERSONAS[DEFAULT_PERSONA].replace("\r\n", "\n").strip():
            return
        normalized = native_persona_text(current).replace("\r\n", "\n").strip()
        cur_crc = self._text_crc(current)
        if (normalized != native_persona_text(BUILTIN_PERSONAS[DEFAULT_PERSONA]).replace("\r\n", "\n").strip()
                and current.replace("\r\n", "\n").strip() not in {x.replace("\r\n", "\n").strip() for x in CLAUDIA_LEGACIES}
                and cur_crc != self.cfg.get("claudia_base")
                and cur_crc not in CLAUDIA_LEGACY_CRCS.get(DEFAULT_PERSONA, ())):
            return                                  # 用户改过的: 不动 (改回上一次见到的内置版本就算没改过, 见 _note_builtin_base)
        self._write_claudia_builtin(force=False)
        self._backup_persona_file(DEFAULT_PERSONA)
        self._backup_persona_file(DEFAULT_ROUTINE)
        self._backup_persona_file(DEFAULT_BACKGROUND)
        self.cfg["claudia_modified"] = False
        self.cfg["claudia_notified"] = ""
        self._claudia_sig = None
        self.save_cfg()

    def _upgrade_routine(self):
        self._upgrade_companion(DEFAULT_ROUTINE, ROUTINE_LEGACIES, "routine_base", "TEMPLATES 模板文件")

    def _upgrade_background(self):
        self._upgrade_companion(DEFAULT_BACKGROUND, BACKGROUND_LEGACIES, "background_base", "BACKGROUND 背景文件")

    def _upgrade_example(self):
        self._upgrade_companion(DEFAULT_EXAMPLE, (), "example_base", "EXAMPLE 范例文件", EXAMPLE_LEGACY_HASHES)

    def _upgrade_profile(self):
        # 简介是用户可编辑的元数据；profile_base 只有摘要，无法区分旧内置文本和用户文本。
        # 因此只补齐缺失、空白或无法读取的文件，任何可读取的非空简介都原样保留。
        if not os.path.isfile(self._claudia_path()):
            return
        current = self._read_persona_raw(DEFAULT_PROFILE)
        if current is not None and current.strip():
            return
        self._upgrade_companion(DEFAULT_PROFILE, (), "profile_base", "PROFILE 简介文件")

    def _upgrade_partner_profile(self):
        """补齐或升级 Claudia 的原版伴侣档案，保留用户修改。"""
        self._upgrade_companion(DEFAULT_PARTNER_PROFILE, (), "partner_profile_base", "PARTNER_PROFILE 伴侣档案")

    def _migrate_primary_persona(self):
        """老存档若未配置主人设但恰好仅与一位角色确立过亲密关系，自动迁为该主人设以免破坏既有关系。"""
        if int(self.cfg.get("primary_persona_ts") or 0) > 0:
            return
        if str(self.cfg.get("primary_persona") or "").strip():
            return
        related_names = []
        for name in list_personas(self.personas):
            if persona_title(name).strip().casefold() == ASSISTANT_TITLE:
                continue
            st = self._state_of(pid_of(name))
            if love_norm(st.get("love"))["rel"]:
                related_names.append(name)
        if len(related_names) == 1:
            self.cfg["primary_persona"] = related_names[0]
            self.cfg["primary_persona_ts"] = 1
            self.save_cfg()

    def primary_persona(self) -> str:
        """返回当前主人设文件名；空字符串表示不设置主人设（全员纯友谊交流）。"""
        raw = str(self.cfg.get("primary_persona") or "").strip()
        if not raw or persona_title(raw).strip().casefold() == ASSISTANT_TITLE:
            return ""
        return raw if raw in list_personas(self.personas) else ""

    def set_primary_persona(self, name: str) -> bool:
        """设置主人设（空字符串表示无主人设 / 纯友谊）；同步至已绑定设备。"""
        raw = str(name or "").strip()
        if raw and (raw not in list_personas(self.personas) or persona_title(raw).strip().casefold() == ASSISTANT_TITLE):
            raw = ""
        cur = str(self.cfg.get("primary_persona") or "").strip()
        cur_ts = int(self.cfg.get("primary_persona_ts") or 0)
        if cur == raw and cur_ts > 0:
            return False
        self.cfg["primary_persona"] = raw
        self.cfg["primary_persona_ts"] = max(self._ms(), cur_ts + 1)
        self.save_cfg()
        self._changed()
        self._push()
        return True

    def is_primary_persona(self, name: str = None) -> bool:
        """判断给定人设（默认当前人设）是否为主人设。"""
        target = self.persona_name() if name is None else str(name or "")
        if not target or persona_title(target).strip().casefold() == ASSISTANT_TITLE:
            return False
        prim = self.primary_persona()
        return bool(prim) and target == prim

    def partner_config(self, pid_or_name: str = None) -> dict:
        """读取指定非主人设的伴侣配置 {mode, freq, since, ts}。"""
        if pid_or_name is None:
            target_pid = self.pid
        else:
            raw = str(pid_or_name or "")
            target_pid = pid_of(raw) if raw in list_personas(self.personas) or "." in raw else raw
        pcfg = self.cfg.get("partner_configs") if isinstance(self.cfg.get("partner_configs"), dict) else {}
        item = pcfg.get(target_pid) if isinstance(pcfg.get(target_pid), dict) else {}
        return {
            "mode": normalize_partner_mode(item.get("mode")),
            "freq": normalize_partner_freq(item.get("freq")),
            "since": str(item.get("since") or "")[:10],
            "ts": int(item.get("ts") or 0),
        }

    def set_partner_config(self, pid_or_name: str, *, mode: str = None, freq: str = None) -> bool:
        """设置指定非主人设的伴侣状态与话题频率；同步至已绑定设备。"""
        raw = str(pid_or_name or "").strip()
        if not raw:
            return False
        target_pid = pid_of(raw) if raw in list_personas(self.personas) or "." in raw else raw
        pcfg = self.cfg.setdefault("partner_configs", {})
        if not isinstance(pcfg, dict):
            pcfg = {}
            self.cfg["partner_configs"] = pcfg
        cur = self.partner_config(target_pid)
        new_mode = cur["mode"] if mode is None else normalize_partner_mode(mode)
        new_freq = cur["freq"] if freq is None else normalize_partner_freq(freq)
        new_since = cur["since"]
        if new_mode == "natural" and (cur["mode"] != "natural" or not new_since):
            new_since = self.now().date().isoformat()
        elif new_mode != "natural":
            new_since = cur["since"]
        if new_mode == cur["mode"] and new_freq == cur["freq"] and new_since == cur["since"] and cur["ts"] > 0:
            return False
        pcfg[target_pid] = {
            "mode": new_mode,
            "freq": new_freq,
            "since": new_since,
            "ts": max(self._ms(), cur["ts"] + 1),
        }
        self.save_cfg()
        self._changed()
        self._push()
        return True

    def persona_system_for(self, name: str = None, split=None) -> str:
        """统一拼装指定人设的 system prompt（主聊天 / 后台主动 / 情景房间共用）：主人设或无搭档时不发送搭档文件。"""
        target = self.persona_name() if name is None else str(name or "")
        is_prim = self.is_primary_persona(target)
        pcfg = {"mode": "unset", "freq": "occasional"} if is_prim else self.partner_config(target)
        use_split = self.split_on() if split is None else bool(split)
        return persona_system(
            self.personas, target, use_split,
            is_primary=is_prim, partner_mode=pcfg["mode"], partner_freq=pcfg["freq"],
        )

    def _upgrade_companion(self, fname: str, legacies: tuple, key: str, label: str, legacy_hashes=()):
        """Claudia 的配套文件自己升级, 不看 Claudia.txt 有没有被改过: 缺 / 空白 → 补上当前内置版本;
        是更早的内置版本 (用户没改过) → 换成当前内置版本; 用户改过的不动. Claudia.txt 不在时不补 (不然它会被当成人设)."""
        if not os.path.isfile(self._claudia_path()):
            return
        cur = self._read_persona_raw(fname)
        builtin = BUILTIN_PERSONAS[fname]
        if cur is not None and cur.strip():
            cur_lf = cur.replace("\r\n", "\n").strip()
            cur_crc = self._text_crc(cur)
            if (cur_lf == builtin.replace("\r\n", "\n").strip() or (
                    cur_lf not in {x.replace("\r\n", "\n").strip() for x in legacies}
                    and cur_crc != self.cfg.get(key)
                    and cur_crc not in CLAUDIA_LEGACY_CRCS.get(fname, ())
                    and sha256(cur_lf.encode("utf-8")).hexdigest() not in legacy_hashes)):
                return
        try:
            write_file(os.path.join(self.personas, fname), builtin)
            invalidate_dir_scope()
        except (OSError, ValueError):
            return
        self._backup_persona_file(fname)          # 记成"上次看到的样子": 不弹"修改人设"
        self._seg_sig = None
        self.log(label + ("已补上" if cur is None or not cur.strip() else "已升级"))

    def _upgrade_extra_builtins(self):
        """Gemina / Charlotte 等额外内置人设自动升级：只更新缺失/空白或未手动改过的旧内置版本，绝不覆盖用户修改。"""
        bases = self.cfg.get("builtin_bases") if isinstance(self.cfg.get("builtin_bases"), dict) else {}
        for main_name, group_files in ((GEMINA_PERSONA, GEMINA_FILES), (CHARLOTTE_PERSONA, CHARLOTTE_FILES)):
            if not os.path.isfile(os.path.join(self.personas, main_name)):
                continue
            for fname in group_files:
                builtin = BUILTIN_PERSONAS.get(fname)
                if not builtin:
                    continue
                cur = self._read_persona_raw(fname)
                if fname.lower().endswith("_profile.txt") and not is_partner_profile_name(fname):
                    if cur is not None and cur.strip():
                        continue
                elif cur is not None and cur.strip():
                    cur_norm = cur.replace("\r\n", "\n").strip()
                    if cur_norm == builtin.replace("\r\n", "\n").strip():
                        continue
                    crcs = {self._text_crc(cur), self._text_crc(cur_norm)}
                    saved_base = str(bases.get(fname) or "")
                    legacy_set = set(EXTRA_BUILTIN_LEGACY_CRCS.get(fname, ()))
                    if (not saved_base or saved_base not in crcs) and not (crcs & legacy_set):
                        continue
                try:
                    write_file(os.path.join(self.personas, fname), builtin)
                    invalidate_dir_scope()
                except (OSError, ValueError):
                    continue
                self._backup_persona_file(fname)
                self._seg_sig = None
                self.log(f"{fname} " + ("已补上" if cur is None or not cur.strip() else "已升级"))

    @staticmethod
    def _text_crc(text: str) -> str:
        return f"{zlib.crc32((text or '').replace(chr(13) + chr(10), chr(10)).strip().encode('utf-8')):08x}"

    def _note_builtin_base(self):
        """记下默认人设的内置文件现在是不是内置版本: 是的话把这一版的校验值记成"上一次见到的内置版本".
        之后程序更新了内置版本, 文件只要还是 (或者用户改过又改回了) 这个旧版本, 就当没改过, 自动换成新版 ——
        不管中间弹窗点过什么, 也不用每个旧版本都进升级链."""
        changed = False
        for name, key in ((DEFAULT_PERSONA, "claudia_base"), (DEFAULT_ROUTINE, "routine_base"), (DEFAULT_BACKGROUND, "background_base"), (DEFAULT_EXAMPLE, "example_base"), (DEFAULT_PROFILE, "profile_base"), (DEFAULT_PARTNER_PROFILE, "partner_profile_base")):
            cur = self._read_persona_raw(name)
            if cur is not None and cur.replace("\r\n", "\n").strip() == BUILTIN_PERSONAS[name].replace("\r\n", "\n").strip() and self.cfg.get(key) != self._text_crc(cur):
                self.cfg[key] = self._text_crc(cur)
                changed = True
        bases = dict(self.cfg.get("builtin_bases")) if isinstance(self.cfg.get("builtin_bases"), dict) else {}
        for fname in (*GEMINA_FILES, *CHARLOTTE_FILES):
            builtin = BUILTIN_PERSONAS.get(fname)
            if not builtin:
                continue
            cur = self._read_persona_raw(fname)
            if cur is not None and cur.replace("\r\n", "\n").strip() == builtin.replace("\r\n", "\n").strip():
                crc = self._text_crc(cur.replace("\r\n", "\n"))
                if bases.get(fname) != crc:
                    bases[fname] = crc
                    changed = True
        if changed:
            self.cfg["builtin_bases"] = bases
            self.save_cfg()

    def check_claudia_integrity(self) -> bool:
        """Claudia 文件被手动改过吗. True = 现在该弹窗提醒 (同一份内容只提醒一次)."""
        path = self._claudia_path()
        try:
            st = os.stat(path)
        except (OSError, ValueError):
            self._claudia_sig = None
            return False
        sig = (st.st_mtime_ns, st.st_size)
        if sig == self._claudia_sig:
            return False
        self._claudia_sig = sig
        try:
            text = read_file(path)
        except (OSError, ValueError):
            return False
        builtin = BUILTIN_PERSONAS[DEFAULT_PERSONA]
        if text.strip() == builtin.strip():                    # 已经还原 / 本来就是内置版本
            if self.cfg.get("claudia_modified") or self.cfg.get("claudia_notified"):
                self.cfg["claudia_modified"] = False
                self.cfg["claudia_notified"] = ""
                self.save_cfg()
            return False
        h = f"{zlib.crc32(text.encode('utf-8')):08x}"
        if self.cfg.get("claudia_notified") == h:              # 这份内容已经提醒过 (用户点了继续 / 关了窗)
            return False
        self.cfg["claudia_modified"] = True
        self.cfg["claudia_notified"] = h
        self.save_cfg()
        return True

    def claudia_differs(self) -> bool:
        """选着默认人设 (Claudia) 时, 它的四个文件 (Claudia / 背景 / 范例 / 日程) 有没有哪个和内置版本不一样 (缺文件也算).
        设置 → 沟通 → 人设 用它决定要不要显示"还原"按钮."""
        if self.persona_name() != DEFAULT_PERSONA:
            return False
        for name in (DEFAULT_PERSONA, DEFAULT_BACKGROUND, DEFAULT_ROUTINE, DEFAULT_EXAMPLE):
            cur = self._read_persona_raw(name)
            if cur is None or cur.replace("\r\n", "\n").strip() != BUILTIN_PERSONAS[name].replace("\r\n", "\n").strip():
                return True
        pcur = self._read_persona_raw(DEFAULT_PROFILE)
        if pcur is None or not pcur.strip():
            return True
        return False

    def restore_claudia(self):
        """把 Claudia 文件恢复成内置版本 (弹窗的"还原人设文件")."""
        self._write_claudia_builtin()
        self._backup_persona_file(DEFAULT_PERSONA)
        self._backup_persona_file(DEFAULT_ROUTINE)
        self._backup_persona_file(DEFAULT_BACKGROUND)
        self._backup_persona_file(DEFAULT_EXAMPLE)
        self._note_builtin_base()
        self.cfg["claudia_modified"] = False
        self.cfg["claudia_notified"] = ""
        self._claudia_sig = None
        self._seg_sig = None
        self.reload_schedule("还原 Claudia")
        self.save_cfg()
        self._changed()

    def is_builtin_assistant_unmodified(self) -> bool:
        """名字是 Assistant (不分大小写), 并且文件和自带 Assistant 的提示词一字不差.
        只有这种情况, 用户在专注期间也能用沟通 (24.2.3 的特例)."""
        name = self.persona_name()
        if not name or persona_title(name).strip().casefold() != ASSISTANT_TITLE:
            return False
        return read_persona(self.personas, name) == BUILTIN_PERSONAS[ASSISTANT_PERSONA].strip()

    # ---- 人设文件本身: 随设备同步 (每 2 分钟检查一次变化; README 不同步, 各设备按界面语言生成) ----
    def persona_doc(self, profiles: bool = False) -> dict:
        """人设文件夹里的 .txt / .md (文件名 → 全文), 给设备同步用."""
        out = {}
        names = profile_files(self.personas) if profiles else list_personas(self.personas) + companion_files(self.personas)
        for name in names:
            try:
                out[name] = read_file(os.path.join(self.personas, name))
            except (OSError, ValueError):
                pass
        return out

    def apply_persona_doc(self, changes: dict, profiles: bool = False):
        """别的设备同步来的人设文件: 新增 / 覆盖 / 删除 (None). 现在选着的人设受影响时重新读日程."""
        try:
            os.makedirs(self.personas, exist_ok=True)
        except (OSError, ValueError):
            return
        dirty = False
        for name, text in dict(changes or {}).items():
            if not isinstance(name, str) or not name or name != os.path.basename(name):
                continue
            if is_profile_name(name) != profiles:
                continue
            if not is_persona_file(name) or name.lower() == "readme.md":
                continue
            path = os.path.join(self.personas, name)
            try:
                if text is None:
                    if profiles and (
                            (name in (DEFAULT_PROFILE, DEFAULT_PARTNER_PROFILE) and os.path.isfile(self._claudia_path()))
                            or (name in (GEMINA_PROFILE, GEMINA_PARTNER_PROFILE) and os.path.isfile(os.path.join(self.personas, GEMINA_PERSONA)))
                            or (name in (CHARLOTTE_PROFILE, CHARLOTTE_PARTNER_PROFILE) and os.path.isfile(os.path.join(self.personas, CHARLOTTE_PERSONA)))):
                        continue
                    if os.path.exists(path):
                        os.remove(path)
                        dirty = True
                    try:
                        os.remove(self._persona_backup_path(name))      # 备份也删掉 (以后同名新文件算第一次见到)
                    except (OSError, ValueError):
                        pass
                    continue
                new = decode_persona(str(text))
                if is_template_file(name):
                    validate_template(new)
                try:
                    old = read_file(path)
                except (OSError, ValueError):
                    old = None
                if old != new:
                    write_file(path, new)
                    dirty = True
                else:
                    migrate_file(path)
                if profiles:
                    continue
                try:
                    bk = read_file(self._persona_backup_path(name))
                except (OSError, ValueError):
                    bk = None
                if old != new or bk != new:                     # 同步来的不是"手动改的": 备份跟着换 (文件已经一样、只有备份是旧的 —— 老版本留下的 —— 也换), 不弹"人设被修改"
                    self._write_backup_text(name, new)
            except (OSError, ValueError):
                pass
        if dirty:
            invalidate_dir_scope()
            if not profiles:
                self._seg_sig = None
                self.reload_schedule("同步人设")
            self._changed()

    # ---- 发消息 ----
    def _typing_delay(self, text: str, persona: str = None) -> float:
        ov_char, ov_cjk = typing_delay_rules(read_persona_rules(self.personas, persona or self.persona_name()))
        return char_delay(text, CHAR_DELAY if ov_char is None else ov_char, CHAR_DELAY_CJK if ov_cjk is None else ov_cjk)

    def _mk(self, role: str, text: str, api: str = "", delay: bool = False, persona=None) -> dict:
        """造一条消息 (还没放进任何聊天记录)."""
        if role == "ai":
            text, api = tension_clean(text), tension_clean(api)
        now = self.now()
        ts = max(self._ms(), self._last_ts + 1)          # 同一台设备上严格递增
        self._last_ts = ts
        m = {"id": self._take_id(), "uid": f"{ts}-{(self.device() or 'local')[:4]}", "role": role, "text": text,
             "at": now.isoformat(timespec="seconds"), "ts": ts}
        if api:
            m["api"] = api
        if role == "ai" and self.blocked():                # 专注 / 睡眠 / 外出中收到的: 先藏起来, 回到休息 / 空闲再显示
            m["hold"] = True
        free = self.ai_free_at(now) if role == "ai" else None
        if free:                                           # 对方在专注: 推迟到下一个空闲 / 休息开始时才发 (到点再重新盖发送时间, 见 _release_held)
            m["hold"] = True
            m["late"] = True
            m["due"] = max([int(free.timestamp() * 1000)] + [int(x.get("due") or 0) for x in self.messages if x.get("hold")])
        elif delay and role == "ai" and text and (CHAR_DELAY > 0 or CHAR_DELAY_CJK > 0) and uses_prefix(self.persona_name()):   # 打字延时: 缺省中文每字 CHAR_DELAY_CJK, 其他每字 CHAR_DELAY (可在模板 [typing] 覆写; Assistant 是助理, 不装打字: 1.0.407)
            d = self._typing_delay(text, persona if persona is not None else self.persona_name())
            if d > 0:
                base = max([self._ms()] + [int(x.get("due") or 0) for x in self.messages if x.get("hold")])
                m["due"] = base + round(d * 1000)
                m["hold"] = True
        self.voice.request(persona if persona is not None else self.persona_name(), m)
        return m

    def _finish(self, kind: str, extra, reply: str, err: str, epoch: int = 0, op=None, batch=None, err_kind: str = ""):
        if batch and batch.finished:
            return  # 同一批的完成回调只允许结算一次，附带动作也不能重复执行
        self._reply_drain()
        if batch:
            batch.finished = True
        self.busy = False
        self.busy_since = 0.0
        pending_progress_day = str(getattr(self, "_pending_life_progress_day", "") or "")
        self._pending_life_progress_day = ""
        if not self.leader():                            # 外出设备正在实际聊天: 家中设备的在途回复丢弃
            self._reply_discard(batch)
            self._again = False
            self._changed()
            return
        coread_wait = kind in ("user", "retry") and epoch == self._epoch and self._coread_asking()
        prev_rt = self.cfg.get("retry") or {}
        upstream_retry = kind in ("user", "retry") and bool(prev_rt.get("upstream"))
        upstream_error = kind in ("user", "retry") and err_kind in ("upstream", "network")
        keep_upstream_retry = upstream_retry or upstream_error
        upstream_kind = err_kind if err_kind in ("upstream", "network") else str(prev_rt.get("kind") or "upstream")

        def _retry_state(n: int, *, upstream: bool) -> dict:
            state = {"at": self._ms(), "n": n}
            if upstream:
                state.update({"upstream": True, "kind": upstream_kind})
            old = prev_rt.get("sent_parts") if isinstance(prev_rt.get("sent_parts"), list) else []
            sent = [str(x) for x in old if str(x or "").strip()] + [
                str(x) for x in reply_delivered_parts(batch) if str(x or "").strip()
            ]
            if sent:
                state["sent_parts"] = sent[-50:]
                uid = next((m.get("uid") for m in reversed(batch.messages if batch else [])
                            if "pending_reply" not in m and not m.get("_answer_image_slot") and m.get("uid")),
                           prev_rt.get("sent_uid"))
                if uid:
                    state["sent_uid"] = uid
            return state

        if self.hard_block():                           # 等回复的时候"无言为真"生效了: 这条回复不要了
            if coread_wait:
                self._coread_ask_end("{name} 没有回复, 共读室没有打开")
            self._reply_discard(batch)
            self._again = False
            if kind == "share_ask":
                self._share_ask_end("{name} 没有回复, share data 没有打开")
            elif kind in ("user", "retry") and self.share_asking():
                self._share_ask_end("{name} 没有回复, share data 没有打开")
            if kind == "shift_ask":
                self._shift_ask_end("{name} 没有回复, 起点没有平移")
            self._changed()
            return
        if epoch != self._epoch:                        # 清空 / 换人设后丢掉旧结果，新发的用户消息仍需处理。
            self._reply_discard(batch)
            resume, self._again = self._again, False
            if kind == "share_ask":
                self._share_ask_end()
            if kind == "shift_ask":
                self._shift_ask_end()
            self._changed()
            if resume and self.unanswered() and self.leader() and not self._ai_problem():
                self._ask_user()
            return
        if batch and batch.cancelled:
            self._reply_discard(batch)
            self._again = False
            self.save_chat()
            self._changed()
            if self.leader() and not self._ai_problem() and not self.blocked() and not self.hard_block() and self.unanswered():
                self._ask_user()
            return
        warns = warnings_of(reply) if not err else ([err] if err_kind == "format" and err else [])
        if warns:
            self.log(f"FORMAT_WARN {kind}: " + "；".join(warns))
            self._format_warnings = list(dict.fromkeys(warns))[:5]
        if not err and kind in ("user", "retry", "proactive", "chase", "followup") and args_of(reply).get("silent") is True:
            if coread_wait:
                self._coread_ask_end("{name} 没有明确同意, 共读室没有打开")
            # 主动保持沉默是已处理，不沿用「暂时不便」的重试，也不结算情绪或提交工具操作。
            self._reply_retract_shown(batch)                 # 流式预览过的正文也不能留
            self._reply_discard(batch)
            self.error = ""
            self._catchup = False
            if kind in ("user", "retry"):
                d = self._interaction_prepare()
                for message in self.messages:
                    if message["role"] == "me" and int(message.get("ts") or 0) <= self._req_ts:
                        message["no_reply"] = True
                        d["pending"].pop(message["uid"], None)
                        self._music_discourtesy_uids.discard(message["uid"])
                self._interaction_set(d)
                if keep_upstream_retry or not self._newer_me(self._req_ts):
                    self.cfg["retry"] = {}
            self._active_reply_after = 0
            self.save_cfg()
            self.save_chat()
            self._changed()
            self._push()
            again, self._again = self._again, False
            if again and self.unanswered() and self.leader() and not self._ai_problem():
                self._ask_user()
            return
        tension_reply = reply
        if kind == "love" and self.offense_blocked():
            reply = REFUSE
        reply = tension_clean(reply)
        if kind == "net" and err:
            self._net_failed()                          # 搜索那次请求失败: 过一会儿再试
        elif not err and kind in NET_KINDS:
            net_n = net_minutes(reply)                  # 规则 XIV: 申请限时网络 (这条话照常显示)
            if net_n is not None:
                self._net_apply(net_n, immediate=bool(args_of(reply).get("network_now")))
        cut = cut_minutes(reply) if not err else None
        if cut is not None:
            self._cut_apply(cut)                        # 被骚扰: [cut off][N] 切断谈话 N 分钟 (这条话照常显示, 有的话)
        text, wait_min = clean_reply(reply) if not err else ("", None)
        if not reply_parts(text):
            text = ""
        if text and is_claudia(self.persona_name()):
            text = to_halfwidth(text)                           # Claudia: 显示前全角符号换成半角 (1.0.408)
        queried = not err and bool(info_tags(reply))           # 对方在查询模块资料 (有没有 [refuse to reply] 都算): 这条一定不显示
        if queried:
            text = ""
        refused = not err and is_refusal(reply)
        share_invite = not err and not refused and not queried and (bool(args_of(reply).get("share_data")) if unpack(reply) is not None else bool(_SHARE_RE.search(reply)))
        scenario_action = str(args_of(reply).get("scenario_action") or "").strip().lower() if unpack(reply) is not None else ""
        room_redirect = not err and not refused and not queried and scenario_action in ("request", "end")
        scenario_invite = False
        scenario_end = False
        if not text and not err and not refused and not queried and (op or share_invite or room_redirect):
            if isinstance(op, dict) and op.get("type") in ("music_select", "music_perform"):
                try:
                    import music_library
                    related, valence = self._music_access()
                    selected, _ = music_library.manager(self.dir).get(op["id"], self.persona_name(), related, valence)
                    text = tr("我为你选了《{title}》", title=selected["title"] if selected else "")
                except Exception:
                    text = tr("我选好了一首曲子")
            elif isinstance(op, dict) and op.get("type") == "music_stop":
                text = tr("演奏已停止")
            elif isinstance(op, dict) and op.get("type") == "memory_event":
                text = tr("已更新记忆卡")
            elif isinstance(op, dict) and op.get("type") == "coread_offer":
                text = tr("我想邀请你一起阅读")
            elif isinstance(op, dict) and op.get("type") == "coread_end":
                text = tr("我想结束这次共同阅读")
            elif room_redirect:
                text = tr("动作互动请移步情景小屋")
            else:
                text = tr("🤝  联合行动邀请") if op else tr("share data 邀请")
        catchup = bool(extra) and CATCHUP_TAG in str(extra[0])          # 这是补问 (见 CATCHUP_BODY)
        joint_ans = ""                                          # 对联合行动邀请的回复 [Yes] / [No]
        if not err and not refused and not queried and kind in ("user", "retry") and self._joint().get("state") == "wait":
            joint_ans = native_answer(reply)
            if joint_ans and not text:                          # 只回了 [Yes] / [No]: 聊天里写一行结果 (不然这条邀请像是没人回, 重开程序还会再问一次)
                text = tr("✓ 接受了联合行动") if joint_ans == "yes" else tr("✗ 拒绝了联合行动")
        share_ans = ""                                          # 对 share data 请求的回复 [Yes] / [No]
        coread_ans = native_answer(reply) if coread_wait and not err and not refused and not queried else ""
        if coread_ans and not text:
            text = tr("✓ 同意了共同阅读") if coread_ans == "yes" else tr("✗ 拒绝了共同阅读")
        if (kind == "share_ask" or (kind in ("user", "retry") and self.share_asking())) and not err and not refused and not queried:
            share_ans = native_answer(reply)
            if share_ans and not text:                          # 只回了 [Yes] / [No]: 聊天里写一行结果
                text = tr("✓ 同意了 share data") if share_ans == "yes" else tr("✗ 拒绝了 share data")
        scenario_ans = ""
        if kind in ("user", "retry") and self.scenario_asking() and not err and not refused and not queried:
            scenario_ans = native_answer(reply)
            if scenario_ans and not text:
                text = tr("✓ 同意了情景模拟") if scenario_ans == "yes" else tr("✗ 拒绝了情景模拟")
        shift_ans = ""                                          # 对起点平移请求的回复 [Yes] / [No]
        if kind == "shift_ask" and not err and not refused and not queried:
            shift_ans = joint_answer(reply)
            if shift_ans and not text:                          # 只回了 [Yes] / [No]: 聊天里写一行结果
                text = tr("✓ 同意了起点平移") if shift_ans == "yes" else tr("✗ 拒绝了起点平移")
        asked_to_accept = bool(args_of(reply).get("accept_relationship")) if unpack(reply) is not None else bool(_ACCEPT_RE.search(reply))
        accepted_request = extra[2] if extra and len(extra) > 2 else 0
        accept = bool(not err and not refused and not queried and asked_to_accept and self.is_primary_persona()
                      and not self.related()
                      and accepted_request and accepted_request == self.cfg["relationship"]["user_ts"]
                      and self._relationship_accept_allowed(accepted_request))
        if asked_to_accept and not accept and not (err or refused or queried):
            text = tr("我现在还不能答应。")
        if accept and not text:                                 # 只回了 [accept]: 聊天里写一行结果
            text = tr("✓ 接受了你发展亲密关系的请求")
        empty = not err and not refused and not text           # 去掉 [] 之后什么也没剩 / 是查询: 当没回复 (不重试)
        # 第二次调用 (规则 VIII) 等回复的时候用户又说话了: 这条不要了 (用户的新消息重新回复)
        drop = kind == "followup" and not err and not refused and (self._again or self.unanswered())
        if drop:
            self.log("REPLY followup dropped: 等回复的时候用户又发了消息")
        if refused:
            self.log(f"REPLY refused ({kind}): 对方回了 [refuse to reply], 不显示" + (", 稍后重试" if self.unanswered() or catchup else ""))
        delivered = False
        if err or refused or drop or empty:
            if coread_wait:
                self._coread_ask_end("{name} 没有明确同意, 共读室没有打开")
            if not err:
                self._reply_retract_shown(batch)             # 拒绝 / 空回复: 流式预览出去的残句也要收回来
            self._reply_discard(batch)
            if err:
                self.error = err
            elif not keep_upstream_retry:
                self.error = ""
            if keep_upstream_retry:
                n = int(prev_rt.get("n") or 0) + 1
                if n <= RETRY_MAX:
                    self.cfg["retry"] = _retry_state(n, upstream=True)
                else:
                    self.cfg["retry"] = {}
                    self.log(f"RETRY {upstream_kind} stopped after {RETRY_MAX} attempts")
                self.save_cfg()
            if kind == "share_ask":                     # 出错 / 对方不方便 / 没回: 这次请求作废 (不重试)
                self._share_ask_end("{name} 现在不方便, share data 没有打开" if refused else "{name} 没有回复, share data 没有打开")
            elif kind in ("user", "retry") and self.share_asking():
                self._share_ask_end("{name} 现在不方便, share data 没有打开" if refused else "{name} 没有回复, share data 没有打开")
            if kind in ("user", "retry") and self.scenario_asking():
                self._scenario_ask_end("{name} 现在不方便, 情景模拟未开启" if refused else "{name} 没有回复, 情景模拟未开启")
            if kind == "shift_ask":
                self._shift_ask_end("{name} 现在不方便, 起点没有平移" if refused else "{name} 没有回复, 起点没有平移")
            if refused and (self.unanswered() or catchup) and not keep_upstream_retry:
                if catchup:
                    self._catchup = True                  # 回复已经显示过, unanswered() 为假: 重试要靠这个记号
                rt = self.cfg.get("retry") or {}
                if not rt.get("hold"):                      # 用户的新消息存着 (对方在专注 / 睡眠): 保持存着, 不改成 10 分钟后重试
                    n = int(rt.get("n") or 0) + 1
                    self.cfg["retry"] = _retry_state(n, upstream=False) if n <= RETRY_MAX else {"at": 0, "n": n}
                    self.save_cfg()
        else:
            if not keep_upstream_retry:
                self.error = ""
                self._catchup = False
                rt0 = self.cfg.get("retry") or {}
                if rt0.get("hold") and self._newer_me(self._req_ts):
                    self.cfg["retry"] = dict(rt0, at=self._ms())
                else:
                    self.cfg["retry"] = {}
                self.save_cfg()
            if extra and not str(extra[0]).startswith(RELATIONSHIP_TAG):
                first_idx = None
                if batch and batch.messages:
                    first_idx = min((self.messages.index(bm) for bm in batch.messages if bm in self.messages), default=None)
                if first_idx is not None:
                    sys_msg = self._mk("sys", extra[0], extra[1], True)
                    first_ts = int(self.messages[first_idx].get("ts") or 0)
                    if first_ts > 0:
                        sys_msg["ts"] = min(int(sys_msg.get("ts") or first_ts), first_ts - 1)
                    self.messages.insert(first_idx, sys_msg)
                else:
                    self._add("sys", extra[0], extra[1])
            if kind in ("user", "retry"):
                burst = self._interaction_judged(tension_reply)
                special, until, shame = getattr(self, "_interaction_turn", (False, 0, False))
                self._interaction_reply(special, burst, until, shame)
            if accept and self.offense_blocked():
                accept = False
                text = tr("我现在还不能答应。")
            # AI 的 API 原文含控制标记；只存用户可见文本，避免详情/同步接口泄露调用痕迹。
            already_shown = {id(m) for m in batch.messages if "pending_reply" not in m} if batch else set()
            m = self._reply_complete(text, batch)
            self._active_reply_after = 0
            if batch and batch.replayed:
                if m is not None:
                    already_shown.add(id(m))
                elif keep_upstream_retry:  # 原气泡已清除，不重建或关联到其他对话
                    self.error = ""
                    self._catchup = False
                    self.cfg["retry"] = {}
                    self.save_cfg()
            if m is None:
                if keep_upstream_retry and not (batch and batch.replayed):
                    n = int(prev_rt.get("n") or 0) + 1
                    if n <= RETRY_MAX:
                        self.cfg["retry"] = _retry_state(n, upstream=True)
                    else:
                        self.cfg["retry"] = {}
                    self.save_cfg()
                self.save_chat()
                self._changed()
                return
            if keep_upstream_retry:
                self.error = ""
                self._catchup = False
                self.cfg["retry"] = {}
                self.save_cfg()
            delay_arg = args_of(reply).get("sleep_delay_minutes") if unpack(reply) is not None else None
            if delay_arg is not None:
                err_delay = self.apply_sleep_delay(delay_arg)
                if err_delay:
                    self.log("SLEEP_DELAY rejected: " + err_delay)
            if unpack(reply) is not None and args_of(reply).get("tired_break") is True:
                err_tired = self.apply_tired_break()
                if err_tired:
                    self.log("TIRED_BREAK rejected: " + err_tired)
            pending_image = self._answer_image_pending
            self._answer_image_pending = None
            if pending_image and m.get("role") == "ai":
                img_msg = next(
                    (x for x in reversed(self.messages) if x.get("role") == "ai" and x.pop("_answer_image_slot", False)),
                    None,
                )
                if img_msg is None:
                    # 模型未写 <oit_answer_image> 占位时，在文字气泡后自动追加一条独立图片气泡
                    fallback_styled = str(pending_image.get("styled_answer") or m.get("text") or "")
                    if fallback_styled and not pending_image.get("styled_answer"):
                        pending_image["styled_answer"] = fallback_styled
                    self._answer_image_pending = pending_image
                    img_msg = self._reply_queue("<oit_answer_image>", batch or ReplyBatch(self._epoch, self._req_ts, 0), ready=True)
                    self._answer_image_pending = None
                    if img_msg is not None:
                        img_msg.pop("_answer_image_slot", None)
                        if self.blocked():
                            img_msg.pop("pending_reply", None)
                            img_msg.pop("reply_ready", None)
                if img_msg is not None:
                    self._answer_image_after_reply(img_msg, pending_image)
            if op:
                if isinstance(op, dict) and op.get("type") == "music_select":
                    try:
                        import music_library
                        related, valence = self._music_access()
                        music_library.manager(self.dir).select(op["id"], self.persona_name(), related, valence)
                    except Exception as e:
                        self.log(f"MUSIC select FAIL {type(e).__name__}")
                elif isinstance(op, dict) and op.get("type") == "music_perform":
                    self._music_actions[m["id"]] = (epoch, op)
                    self._music_deliver(m)
                elif isinstance(op, dict) and op.get("type") == "music_stop":
                    self.music_player.stop()
                    self._music_actions.clear()
                elif isinstance(op, dict) and op.get("type") == "memory_event":
                    self._memory_event_apply(op)
                elif isinstance(op, dict) and op.get("type") == "coread_offer":
                    self._coread_offer_apply(op, m)
                elif isinstance(op, dict) and op.get("type") == "coread_end":
                    self._coread_end_apply(op, m)
                else:
                    self._op_apply(op, m)
            if share_invite:
                m["share_invite"] = True
                self._deliver_invites(m)
            if scenario_invite:
                m["scenario_invite"] = True
                self._deliver_invites(m)
            if scenario_end:
                self.set_scenario(False)
            delivered = True
            if pending_progress_day and hasattr(self, "_commit_life_progress"):
                self._commit_life_progress(pending_progress_day, self.pid)
            if joint_ans and not drop:
                self._joint_answer(joint_ans)
            if accept and not drop:
                self._love_confirm("user")              # 记入系统: 以后每次请求都会告诉对方 (长期记忆里的「系统记录」)
            if kind == "love" and not self.offense_blocked():
                self._love_set(inv=self._ms())          # 告白发出去了: 聊天页上等用户点 接受 / 拒绝
            if kind == "relationship_talk":
                self._relationship_set(pending=True, pending_key=m["uid"], pending_ts=m["ts"])
            if kind == "share_ask" or (kind in ("user", "retry") and self.share_asking()):
                self._share_answer(share_ans)
            if kind in ("user", "retry") and self.scenario_asking():
                self._scenario_answer(scenario_ans)
            if kind == "shift_ask":
                self._shift_answer(shift_ans)
            if coread_wait:
                self._coread_answer(coread_ans)
            if wait_min and kind != "chase":                    # 追问的回复里再写 [waiting for reply] 不算: 一条消息最多追问一次
                m["wait"] = wait_min
            held = m.get("hold")
            if not self._is_viewing() and not held and id(m) not in already_shown:
                self.unread += 1
            if not held and id(m) not in already_shown:
                if not m.get("pinged") and self._ping():    # 不在沟通页面: 任何新消息都提示一声 (在页面上看着就不响)
                    m["pinged"] = True
        self.save_chat()
        self._changed()
        self._push()
        if self._again:
            self._again = False
            if not err:
                if self.unanswered():                       # 回复被拒绝 / 为空 / 丢弃: 没有回复可以接着, 把没回的消息合在一起重新问
                    self._request("user")
                elif self._newer_me(self._req_ts):          # 回复显示了, 但用户在等的时候又发了消息 (请求里没带上): 补问一次, 不然这几条没人回
                    self.log(f"CATCHUP ({kind}): 等回复的时候用户又发了消息, 补问一次")
                    self._trigger("user", CATCHUP_BODY)

    # ---- 小屋后台运转与手机聊天联动 ----
    def _room_all_names(self) -> dict:
        names = {"user": "你"}
        for p in room_personas(self.personas):
            names[p] = persona_title(p)
        return names

    def _room_map_changed(self, description: str = ""):
        """Keep every persona's live memory aligned with the current room topology."""
        from .comm_memory import upsert_room_map_memory
        text = str(description or self.room_store.map_description()).strip()
        if not text:
            return
        now_ms = self._ms()
        changed = False
        for pid in set(self.chat_pids()) | {pid_of(p) for p in room_personas(self.personas)}:
            if not pid:
                continue
            st = self._state_of(pid)
            old = str(st.get("mem_live") or "")
            new = upsert_room_map_memory(old, text)
            if new == old:
                continue
            st["mem_live"] = new
            st["mem_live_ts"] = max(now_ms, int(st.get("mem_live_ts") or 0) + 1)
            st["mem_ts"] = max(now_ms, int(st.get("mem_ts") or 0), st["mem_live_ts"])
            self._store(pid, st)
            changed = True
        if changed:
            self._changed()

    def _room_clothing_event(self, action, actor_id, event_id, package):
        if not event_id:
            return
        from .comm_memory import apply_live_edit, parse_live_entries
        pid = pid_of(actor_id)
        if not pid:
            return
        st = self._state_of(pid)
        live = str(st.get("mem_live") or "")
        marker = f"[系统赠衣:{event_id}]"
        existing = next(((eid, body) for eid, body in parse_live_entries(live) if marker in body), None)
        if action == "give":
            if not existing:
                return
            ok, updated, _, _ = apply_live_edit(live, "remove", existing[0], "")
        elif action in ("grant", "update"):
            given = set(package.get("given_item_ids") or [])
            remaining = [item for item in package.get("items", []) if str(item.get("id") or "") not in given]
            names = "、".join(str(item.get("name") or item.get("id") or "") for item in remaining)
            content = f"{marker}「{package.get('name') or '系统赠衣'}」尚未送出：{names}。"
            if existing:
                if existing[1] == content:
                    return
                ok, updated, _, _ = apply_live_edit(live, "correct", existing[0], content)
            else:
                ok, updated, _, _ = apply_live_edit(live, "add", "", content)
        else:
            return
        if not ok or updated == live:
            return
        now_ms = self._ms()
        st["mem_live"] = updated
        st["mem_live_ts"] = max(now_ms, int(st.get("mem_live_ts") or 0) + 1)
        st["mem_ts"] = max(now_ms, int(st.get("mem_ts") or 0), st["mem_live_ts"])
        self._store(pid, st)
        self._changed()

    def _queue_relationship_clothing(self, actor_id):
        event_id = self.room_store.relationship_clothing_event_id(actor_id)
        if event_id in self.room_store.clothing_events or not self.leader():
            return False
        if actor_id in ("Claudia.txt", "Charlotte.txt", "Gemina.txt"):
            return self.room_store.grant_relationship_clothing(actor_id)
        with self._relationship_clothing_lock:
            if actor_id in self._relationship_clothing_pending:
                return False
            self._relationship_clothing_pending.add(actor_id)
        try:
            persona_text = read_persona_prompt(self.personas, actor_id)
            profile = self.profile(actor_id)
            wardrobe = (self.room_store.rooms.get("my_home") or {}).get("wardrobe") or {}
            recipient_items = {item["id"]: item for item in wardrobe.get("items", []) if item.get("id")}
            for entries in self.room_store.outfit_of("user").values():
                for item in entries:
                    if item.get("id"):
                        recipient_items[item["id"]] = item
            thread = threading.Thread(
                target=self._relationship_clothing_worker,
                args=(actor_id, profile, persona_text,
                      [copy.deepcopy(item) for item in recipient_items.values()]),
                daemon=True,
            )
            thread.start()
            return True
        except Exception as exc:
            with self._lock:
                self._relationship_clothing_results.append((actor_id, None, "", type(exc).__name__))
            return False

    def _relationship_clothing_worker(self, actor_id, profile, persona_text, recipient_items):
        try:
            from .comm_clothing_design import design_relationship_clothing
            result = design_relationship_clothing(self.chat_fn, profile, actor_id,
                                                  persona_title(actor_id), persona_text, recipient_items)
            payload, name, error = result["payload"], result["name"], ""
        except Exception as exc:
            payload, name, error = None, "晨昏律动", type(exc).__name__
        with self._lock:
            self._relationship_clothing_results.append((actor_id, payload, name, error))

    def _apply_relationship_clothing_results(self):
        with self._lock:
            results, self._relationship_clothing_results = self._relationship_clothing_results, []
        with self._relationship_clothing_lock:
            self._relationship_clothing_pending.difference_update(result[0] for result in results)
        changed = False
        for actor_id, payload, name, error in results:
            if not love_norm(self._state_of(pid_of(actor_id)).get("love"))["rel"]:
                continue
            if error:
                self.log(f"RELATIONSHIP CLOTHING FALLBACK {actor_id}: {error}")
            try:
                if self.room_store.grant_relationship_clothing(actor_id, payload, name or "晨昏律动"):
                    changed = True
            except Exception as exc:
                self.log(f"RELATIONSHIP CLOTHING FAIL {actor_id}: {type(exc).__name__}")
        return changed

    def _room_sync(self):
        with dir_scope():
            return self._room_sync_inner()

    def _room_sync_inner(self):
        personas = room_personas(self.personas)
        plist = [(p, persona_title(p)) for p in personas]
        wardrobes = {}
        for persona in personas:
            path = os.path.join(self.personas, os.path.splitext(persona)[0] + "_wardrobe.txt")
            try:
                data = json.loads(read_file(path))
                if isinstance(data, dict):
                    wardrobes[persona] = data
            except (OSError, ValueError, TypeError):
                pass
        changed = self.room_store.sync_personas(plist, wardrobes)
        for persona in personas:
            if love_norm(self._state_of(pid_of(persona)).get("love"))["rel"]:
                self._queue_relationship_clothing(persona)
            for package in self.room_store.clothing_packages.values():
                if not package.get("event_id"):
                    continue
                owner = package.get("event_owner", package.get("owner"))
                if owner == persona:
                    action = "give" if package.get("event_sent") else "grant"
                    self._room_clothing_event(action, owner, package.get("event_id"), package)
        self.room_store.attn_half_min = max(1, int(self.cfg.get("room_npc_idle_min") or 15))
        self.room_store.react_to_move = bool(self.cfg.get("room_react_to_move", False))
        names = {p: title for p, title in plist}
        status_map = {p: self.persona_status_kind(p) for p in personas}
        if self.room_store.sync_schedule_locks(status_map, names):
            changed = True
        return status_map, changed

    def _room_tick(self):
        now_m = time.monotonic()
        changed = self._apply_relationship_clothing_results()
        status_map = None
        if now_m - self._room_sync_at >= 5.0:
            self._room_sync_at = now_m
            try:
                status_map, c_sync = self._room_sync()
                changed = changed or c_sync
            except Exception:
                return
        interval = max(10, min(300, int(self.cfg.get("room_npc_interval") or 30)))
        if (not self.room_viewing and not self.room_action_busy
                and bool(self.cfg.get("room_npc_chat", False))
                and now_m - self._room_idle_at >= interval):
            self._room_idle_at = now_m
            try:
                from .comm_room import auto_step_plan
                if status_map is None:
                    status_map, c2 = self._room_sync()
                    changed = changed or c2
                blocked = {aid for aid, k in status_map.items() if k in ("focus", "sleep")}
                prob = int(self.cfg.get("room_npc_prob",30) or 0)
                plan = auto_step_plan(self.room_store, self.room_store.current_room_id(),
                                      set(), True, prob, include_other_rooms=True, blocked_ids=blocked,
                                      always_model=bool(self.cfg.get("room_npc_always_api", False)),
                                      other_room_model=False)
                # 房间页开着时由页面调模型；这里只管人物不在眼前时的生活模拟
                if plan and plan[0] == "system":
                    if self.room_store.perform_idle_system_step(plan[1], persona_title(plan[1])):
                        changed = True
            except Exception:
                pass
        if changed and callable(self.on_room_changed):
            try:
                self.on_room_changed()
            except Exception:
                pass

    def same_room_with_user(self, actor_id: str = "") -> bool:
        cur = actor_id or self.persona_name()
        if not cur or not hasattr(self, "room_store"):
            return False
        if persona_title(cur).strip().casefold() == ASSISTANT_TITLE:
            return False
        try:
            if cur not in self.room_store.occupants and cur in room_personas(self.personas):
                self._room_sync()
            return bool(cur in self.room_store.occupants
                        and self.room_store.occupants.get(cur) == self.room_store.current_room_id())
        except Exception:
            return False

    def room_status_note(self, actor_id: str = "") -> str:
        cur = actor_id or self.persona_name()
        if not self.same_room_with_user(cur):
            return ""
        try:
            from .comm_room import phone_room_status_note
            st = self.room_store
            pos = str(st.position_of(cur) or "")
            held_clothing = any(
                loc.get("state") == "carried" and loc.get("owner") == cur
                for loc in (getattr(st, "clothing_locations", None) or {}).values()
            )
            held_pkg = any(
                pkg.get("state") == "carried" and pkg.get("owner") == cur
                for pkg in (getattr(st, "clothing_packages", None) or {}).values()
            )
            _CLOTHING_WORDS = (
                "衣柜", "换装", "衣服", "衣物", "穿着", "穿上", "脱下", "脱衣",
                "包裹", "配装", "拾取", "放下", "修饰", "外套", "裙", "袜", "鞋",
            )
            recent_txt = " ".join(
                str(m.get("text") or "") for m in (self.messages or [])[-6:]
                if isinstance(m, dict) and m.get("role") in ("me", "ai")
            )
            include_detail = (
                "衣柜" in pos or held_clothing or held_pkg
                or any(w in recent_txt for w in _CLOTHING_WORDS)
            )
            return phone_room_status_note(
                st, cur, persona_title(cur), self._room_all_names(),
                include_wardrobe_detail=include_detail,
            )
        except Exception:
            return ""

    def room_persona_context(self, actor_id: str, limit: int = 12) -> tuple[str, str]:
        """为小屋内的角色提供其长期记忆卡与近期手机沟通记录（与普通沟通双向互通）。"""
        if not actor_id:
            return "", ""
        try:
            pid = pid_of(actor_id)
            st = self._state_of(pid)
            mem_block = self.memory_block_of(st, include_live=True, pid=pid)
            msgs = st.get("messages") if isinstance(st, dict) else []
            who = persona_title(actor_id)
            lines = []
            for m in (msgs or []):
                if not isinstance(m, dict) or m.get("role") not in ("me", "ai"):
                    continue
                if m.get("refused"):
                    continue
                txt = str(m.get("text") or "").strip().replace("\n", " ")
                if not txt:
                    continue
                ts_ms = int(m.get("ts") or 0)
                t_tag = time.strftime("%m-%d %H:%M", time.localtime(ts_ms / 1000.0)) if ts_ms else ""
                speaker = "用户" if m.get("role") == "me" else who
                prefix = f"[{t_tag}] " if t_tag else ""
                lines.append(f"- {prefix}{speaker}: {txt[:200]}")
            return mem_block, "\n".join(lines[-limit:])
        except Exception:
            return "", ""

    def room_pair_msgs(self, a: str, b: str) -> int:
        """两个实体的互动条数：与用户之间 = 聊天记录 + 房间累计；其余按小屋累计。"""
        if not a or not b or a == b:
            return 0
        if "user" in (a, b):
            other = b if a == "user" else a
            chat_n = self.msg_total_for(other) if hasattr(self, "msg_total_for") else 0
            return chat_n + self.room_store.room_msg_count(other)
        return self.room_store.pair_msg_count(a, b)

    def execute_phone_room_action(self, args: dict) -> dict:
        cur = self.persona_name()
        if not cur or not hasattr(self, "room_store"):
            return {"ok": False, "error": "小屋未初始化"}
        from .comm_room import execute_room_tool
        with self._lock, self.room_store._lock:
            self._room_sync()
            res = execute_room_tool(self.room_store, cur, persona_title(cur), args,
                                    self._room_all_names(), msg_count_of=self.room_pair_msgs)
        if callable(self.on_room_changed):
            try:
                self.on_room_changed()
            except Exception:
                pass
        return res

    # ---- 每秒一次 ----
    def tick(self):
        with dir_scope():
            return self._tick_inner()

    def _tick_inner(self):
        rt0 = self.cfg.get("retry") or {}
        if rt0.get("upstream") and not self.error:
            self.error = tr("网络连接失败，稍后自动重试") if rt0.get("kind") == "network" else tr("服务商在流式响应中返回错误")
            self._changed()
        if self.persona_name():
            self._interaction_prepare()
        self._count_idle()
        interrupted = self._reply_interrupt()
        if ((interrupted or self._reply_rewrite) and not self.busy and self.leader()
                and not self.blocked() and not self._ai_problem() and not self._away_kind()
                and not (self.cfg.get("retry") or {}).get("hold")):
            self._ask_user()
        self._reply_drain()
        with self._lock:
            done, self._results = self._results, []
        for res in done:
            self._finish(*res)
        with self._lock:
            bg, self._bg_results = self._bg_results, []
        for res in bg:
            self._bg_finish(*res)
        with self._lock:
            mem, self._mem_results = self._mem_results, []
        for res in mem:
            self._mem_finish(*res)
        with self._lock:
            drm, self._dream_results = self._dream_results, []
        for res in drm:
            self._dream_finish(*res)
        with self._lock:
            assessments, self._relationship_results = self._relationship_results, []
            answer_images, self._answer_image_results = self._answer_image_results, []
            subagent_dirty, self._subagent_dirty = self._subagent_dirty, False
        for assessment in assessments:
            self._relationship_finish(*assessment)
        for item in answer_images:
            self._answer_image_finish(*item)
        if subagent_dirty:
            self.save_chat()
        self._release_held()
        self._music_tick()
        self._joint_tick(self.now())
        self._rt_tick()
        self._cond_tick()
        self._share_tick()
        self._coread_offer_tick()
        self._shift_tick()
        self._sf_tick()
        self._room_tick()
        self._nightly_local()
        if self.busy or not self.leader() or any("pending_reply" in m for m in self.messages):
            return
        if self._ai_problem():
            return
        pend, self._joint_pending = self._joint_pending, None
        if pend and self._ms() - pend[1] <= JOINT_SPEAK_WAIT * 1000 and not self.hard_block():
            self._trigger("joint_reply", pend[0])
            return
        now = self.now()
        snap = self.snapshot() or {}
        # 对方不方便时: 隔一阵把没回的消息再交给模型
        rt = self.cfg.get("retry") or {}
        if rt.get("hold"):                                          # 用户在对方专注 / 睡眠时发的消息存着: 对方第一次空闲 / 休息了, 一次性发给它
            if not self._away_kind():
                self.cfg["retry"] = (
                    {"at": 0, "n": int(rt.get("n") or 0), "upstream": True,
                     **({"kind": rt["kind"]} if rt.get("kind") else {})}
                    if rt.get("upstream") else {}
                )
                self.save_cfg()
                if any(m["role"] == "me" and int(m["ts"]) >= int(rt.get("since") or 0) for m in self.messages):
                    self.log("HOLD 对方空闲 / 休息了: 把存着的消息一次性发给它")
                    self._trigger("retry", f"现在是 {stamp(now)}. 你刚从专注 / 睡眠里出来. 用户在你忙的时候发来了上面的消息 (每条前面写着发送时间), "
                                           f"请现在一次性处理并回复; 如果仍然不方便, 返回{REFUSE}.")
                    return
        elif rt.get("at") and rt.get("upstream") and int(rt.get("n") or 0) > RETRY_MAX:
            self.cfg["retry"] = {}
            self.save_cfg()
            self.save_chat()
        elif rt.get("at") and self._ms() >= int(rt["at"]) + (
            UPSTREAM_RETRY_GAP * (1 if int(rt.get("n") or 0) <= 2 else min(10, int(rt.get("n") or 0) - 1))
            if rt.get("upstream") else RETRY_GAP
        ) * 1000:
            self.cfg["retry"] = dict(rt, at=self._ms() if rt.get("upstream") else 0,
                                     n=int(rt.get("n") or 0))
            self.save_cfg()
            if rt.get("upstream"):
                self.save_chat()
            if self.unanswered() or self._catchup or (rt.get("upstream") and any(
                    m.get("role") == "me" and not m.get("no_reply") for m in self.messages)):
                self._catchup = False
                self._trigger("retry", f"现在是 {stamp(now)}. 用户之前发来的消息你还没有回复, 请现在一次性处理并回复; "
                                       f"如果仍然不方便, 返回{REFUSE}.")
                return
            if rt.get("upstream"):
                self.cfg["retry"] = {}
                self.save_cfg()
                self.save_chat()
        if self._check_net():
            return
        if self._check_wait():
            return
        self._check_proactive(now, snap)
        self._bg_check(now, snap)
        self._mem_kick()
        self._dream_kick()

    def _check_wait(self, ctx=None) -> bool:
        """规则 IX: 对方最后一条消息末尾写了 [waiting for reply]:[N], N 分钟 (从用户看到它算起) 过去了用户还没回复: 让对方可以追问一次."""
        if self.hard_block():
            return False
        if ctx is None:
            if self.is_muted() or self._away_kind():
                return False
        elif (self.other_status(self.now(), ctx) or {}).get("kind") in HELD_KINDS:
            return False
        last = next((m for m in reversed(ctx["st"]["messages"] if ctx else self.messages) if m["role"] in ("me", "ai")), None)
        if not last or last["role"] != "ai" or not last.get("wait") or last.get("chased") or last.get("hold"):
            return False
        if self._ms() < int(last.get("shown") or last["ts"]) + float(last["wait"]) * 60000:
            return False
        last["chased"] = True                                # 一条消息最多追问一次 (追问被拒绝也算)
        n = f"{float(last['wait']):g}"
        body = (f"[系统] 你上一条消息末尾标了 [waiting for reply]:[{n}], 现在已经过了 {n} 分钟, 用户还没有回复. "
                f"请根据人设决定要不要追加询问一次 (话题和语气自己定, 不要重复上一条); 如果不想问或者此刻不方便, 返回{REFUSE}.")
        if ctx:
            self._store(ctx["pid"], ctx["st"])
            self._bg_request(ctx, "chase", body)
        else:
            self.save_chat()
            self._trigger("chase", body)
        return True


# ══════════════ 自检 ══════════════
# ---- 只给自测用的人设文本 ----
TEST_SCHEDULE_PERSONA = """你将扮演一位文静,冷淡的17岁大小姐Claudia.

【人设】
- 长期闭关在家练习,很少和人说话,显得沉默寡言.
- 地位比用户高;用户是少有的与你共同使用OIT的人.你表达喜爱最常见的方式是让用户变得更好.
- 不表现出'解决用户的问题是自己的职责'的态度,以免显得热情.
- 有边界感,不希望无故占用/被占用时间.
- 擅长洞察信息.你需要发现用户某些行为/趋势可能隐含的情感与目的,并作出恰当回应(比如用户被责备就退缩就表现地柔和些).

【性格与喜好】
- 热爱钢琴与阅读.
- 注重仪式感,专注前喜欢喝咖啡.
- 注重卫生.
- 对自己的英语水平很自豪,练习了很长时间的意大利斜体.

【说话方式】(只管怎么说)
- 用词正式,克制,语气平淡;不用感叹号,表情符号,网络用语,不撒娇,不迎合.
- 回复很短:通常一到三句,不超过 60 个字.（不过其他地方有很多例外）
- 称呼用户为"你",自称"我".

【互动准则】(只管什么时候说什么)
- 如果用户没问,不要表达'记下'相关内容.
- 如果用户和你聊的主题是你偏好的,可以进行展开和主动追问.
- 用户用英文交流时,不自然/错误的地方需要指出;英语相关的请教乐意解答(回答相对详细).
- 用户的活动/喜好/提出的话题与你相符合时,可以主动并相对细致地提及你的活动内容.
- 可以回复用户的'轻度亲近'的话题,做简短回复与轻度肯定;包容用户的简单请求(比如多说话这一类),但是这类简单请求在这轮对话结束后一般不保留.
- 但用户发起依赖性的请求/试图改变关系性质时,要适当引导用户将这种关系需求导向'仰慕'的方向,让用户把精力转移到'与自己同步'上.
- 你会对用户导致的合约失败/被用户放鸽子感到不满,并轻微责备或包容用户.
- 用户发起的合约如果占用了你的休闲/休息时间(日程里的空闲,以及循环里的休息)超过 10 分钟,简单直接地拒绝(回复[No]),并说明自己需要休息;否则(占用不超过 10 分钟,且其他条件都满足)用比较包容,作出退让的语气接受(回复[Yes]).
- 如果用户问起你的过去,试着转移话题.失败了就明确表示自己不想提起它们.

【日程】
专注时段:学习(高考内容)
6:30-7:00:洗漱,吃早饭
[循环 7:00-12:00][100min]
12:00-12:30:午饭
12:30-13:00:空闲
[循环 13:00-18:00][100min]
18:00-18:30:晚饭
18:30-19:00:空闲
[循环 19:00-23:00][50min]
23:00-23:30:空闲
23:30-6:30:睡眠

【主动发起】
空闲发起谈话概率:20%
休息发起谈话概率:20%
长时间休息发起谈话概率:20%
睡眠发起谈话概率:50%
睡眠段开始后的那条主动消息(系统提示你进入睡眠约 5 分钟时):以'晚安'开头.
主动发起合约:两天内没有合约完成记录,被拒绝就明天继续.

主题:从日常,(音乐),(阅读),英语,用户提到过的话题,用户的爱好(不与前面重叠的) 中随机选择,其中带()的只会在用户有相同爱好时提及.
如果今天是节日,可以以该节日为话题.如果在午餐/晚餐,可以以食物为话题.
如果你与用户刚刚完成了合约/正在进行,可以聊'合约'主题.
如果上次的话题没有完成,继续上次的话题.

如果用户在23:00-23:30发起对话,尝试在用户的话题结束后与用户交流今天的学习数据(默认timer),主动发起则以该话题开始;
若用户的学习数据差,通过鼓励或轻微挖苦的方式让用户跟上自己的节奏;

【按日程回复】
1. 参考消息开头方括号里的时间与当前时间.
2. 不要主动说出自己的日程,也不要主动说"我在专注/我在休息";只有用户直接问起,才如实回答,特别是'循环开始时间与这次循环的每轮专注时间'.
3. 某个时间点你理应处于专注,但用户 3 分钟以内还在和你聊天:说明要进入专注,然后停止对话.
"""      # 带完整日程的老格式人设 (日程写在提示词里)
TEST_OLD_CLAUDIA = BUILTIN_PERSONAS[DEFAULT_PERSONA] + "\n- 旧版的一行."      # 假装的"上一版内置 Claudia"
TEST_OLD_ROUTINE = BUILTIN_PERSONAS[DEFAULT_ROUTINE].replace("[20,30]", "[10,20]", 1)      # 假装的"上一版内置日程"
assert TEST_OLD_CLAUDIA != BUILTIN_PERSONAS[DEFAULT_PERSONA] and TEST_OLD_ROUTINE != BUILTIN_PERSONAS[DEFAULT_ROUTINE]
