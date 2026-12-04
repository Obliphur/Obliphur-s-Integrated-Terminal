# AGENTS.md

> 本文件由根目录 `CLAUDE.md` 和该项目的 Claude 记忆迁移而来，供 Codex 在本仓库中使用。项目约定更新时同步维护 `AGENTS.md` 与 `CLAUDE.md`。

## 项目记忆（Codex）

记忆索引在 `docs/codex-memory/MEMORY.md`，相关任务开始前读取对应条目。这些是由本文件显式引用的项目文档，不依赖工具自动扫描记忆目录。

- **默认任务范围**：用户未另行指定时，以仓库中未提交的内容为本次任务范围，直接完成必要同步与开发收尾，无需再询问要改什么。详见 `docs/codex-memory/feedback_uncommitted_scope.md`。
- **开发收尾**：完成开发并通过相关检查后，读取当前值，同步递增桌面 `APP_VERSION`、安卓 `versionName` 和 `versionCode`；仅暂存本次任务文件，提交信息为 `1`，不加署名尾巴，再推送 `origin main`。不要强推；推送失败时报告原因。详见 `docs/codex-memory/feedback_release_workflow.md`。
- **控制消耗**：先 `rg` 定位、再局部读；优先现成检查，不重复读取，不为了解全貌通读大文件。详见 `docs/codex-memory/feedback_token_efficiency.md`。
- **理解用户意图**：用户用“现在……”描述功能行为时，按修改要求处理，落实成描述的行为。详见 `docs/codex-memory/user-now-means-change.md`。

迁移记忆本身不意味着立即执行其中的开发收尾动作；以当前任务范围和用户最新指令为准。已有的业务改动只按本次任务范围处理。

OIT (Obliphur's Integrated Terminal)：Windows 10/11 + Python 3.10+ 专注计时/断网程序（tkinter，仅标准库，可选 pywin32），外加 `Android version/` 的 Kotlin/Compose 手机版。入口 `python main.py`，需管理员权限。

## 命令

```bash
python main.py                  # 运行（自动提权）
python -m <module>              # 模块自检，如 python -m net_guard / python -m settings_manager / python -m netproxy.selftest
python setup.py --selftest      # 改 setup.py / registration.py 后跑
python registration.py          # 注册表相关自检
python release.py               # 发布（PyInstaller）
```

- 无统一测试套件：各模块 `__main__.py` / `if __name__ == "__main__"` 里的断言即自检（包用 `python -m <包>`）。
- 别在本机试跑 `setup.exe`（会装 Program Files 并写注册表）。
- `config_local.py` 只在 git 开发版生效，用于本地覆盖 config 数值。
- 每次开发完成递增 `config.py` 的 `APP_VERSION`，同时把 `Android version/app/build.gradle.kts` 的 `versionName` 设为同一个版本号、`versionCode` 加一（手机版与桌面版版本号保持一致）。
- 别提交调试/预览截图，截图放系统临时目录。

## 检查脚本（`checks/_*_check.py`）

这些是带断言的独立脚本：`python checks/_xxx_check.py`，退出码 0 且最后打印 `… OK` 即通过。它们会开 tkinter 窗口，窗口开在屏幕外；不碰真实数据（用临时目录）。

| 脚本 | 覆盖 | 改这些之后跑 |
| --- | --- | --- |
| `_prestart_check.py` | 提前启动：挑选/搜索/去重逻辑，弹窗 | `prestart.py`、`pages/prestart_dialog.py` |
| `_hold_check.py` | 休息 / 外出 / 联网时不能开始合约（`contract_block`） | `app.contract_block`、合约开始入口 |
| `_ui_check.py` | 合约页底部按钮：变灰 + 上方提示 + 恢复 | `pages/contract_page.py` 的 `_build_bar` / `refresh` |
| `_sidebar_check.py` | 侧边栏顺序归一化、分隔线淡化、点击阈值、重排持久化 | `app/app_sidebar.py`、`app/app_window.py`、`app/app_pages.py` |
| `_knowledge_check.py` | 知识卡通用性字段 / 题型筛选 / 思路参考、图片与 Anki 自动导入配对、去重与卡片 / 提案生成 | `knowledge/`、`pages/knowledge_page.py`、沟通解题知识库调用 |
| `_contract_board_check.py` | 词条板分页 / 翻页 / 组合页排版 / 锁定描述 | `contract/contract_rules.py` 的 `TERMS`、`PAGES`、`LAYOUT`；`_draw_*` 在 `pages/contract_page.py` |
| `_stats_ui_check.py` | 统计页：合约记录、违规记录、黑雾、等级写法 | `pages/stats_page.py`、`contract.level_label` |
| `_behavior_check.py` | 行为模式 / 外出与数据叠加 | `behavior.py`、`data_manager/` |
| `_sound_check.py` | 音效独立设置、试听草稿、静音、默认回退与窄窗口标签换行 | `sound_effects.py`、音效设置 / 播放入口 |
| `_daily_ui_check.py` | 设置 → 日常（睡觉时间、行为模式） | `pages/settings_page/` |
| `_ai_dialog_check.py` | AI 模型设置弹窗：小屏 / 大字号下能滚到底、字段点得到 | `pages/ai_dialogs.py`、`pages/widgets.py` 的 `Modal` / `ScrollArea` |
| `_comm_mode_check.py` | 沟通模式：未解锁入口可见可点、200 条解锁与切换、窄窗口 / 大字号布局、中英文帮助滚动、联网冷静期口令切换张力显示 | `pages/comm_page.py` 的模式入口 / `_help` |
| `_comm_tools_check.py` | 原生工具协议：三种接口往返、参数校验、正文不执行标记、查询及提交、过期请求、冒犯账本 / 原谅 / 效价倍率 / 演奏与告白门禁、双端协议一致性 | `ai_assist/ai_tools.py`、`comm/comm_tools.py`、`defaults/comm_tools.json`、`defaults/comm_protocol.txt`、安卓 `ToolProtocol.kt` |
| `_comm_delivery_check.py` | 分隔符分条、完整气泡延时、插话撤销及改写、断流、重启与跨午夜队列 | `comm/comm_delivery.py`、`comm/comm_flow.py`、`comm/comm_chat.py`、安卓 `CommDelivery.kt` / `Comm.kt` |
| `_voice_check.py` | AI 语音协议、官方型号获取、音色设计 / 上传 / 克隆、生成去重、缓存复用、播放记录、跨设备音频与已听状态同步、未播队列、并发清空与配置窗口 | `ai_voice.py`、`ai_voice_design.py`、`pages/voice_dialogs.py`、`pages/voice_design.py`、`pages/comm_voice.py`、沟通语音入口 |
| `_external_software_check.py` | 外部目录、Process Lasso 下载与签名校验、静默安装参数、Python 保护规则、额外功能页面 | `external_software.py`、`pages/settings_page/settings_external.py`、`pages/settings_page/settings_extra.py` |
| `_knowledge_check.py` | 知识卡通用性字段 / 题型筛选 / 思路参考、图片与 Anki 自动导入配对、去重与卡片 / 提案生成 | `knowledge/`、`pages/knowledge_page.py`、沟通解题知识库调用 |
| `_music_tools_check.py` | 音乐工具统一接口、安装状态与重入、转换链路、Partitura MIDI 事件探测、MP3 演奏渲染、失败保留原文件、目录锁、官方资产和 MSI 解包 | `music_tools.py`、`music_install.py`、`music_worker.py` |
| `_music_library_check.py` | 32首常驻曲目、4首关系及Valence门槛曲目、上传去重、元数据、选曲、MIDI / MP3缓存、播放门禁与数据清除后恢复 | `music_library.py`、`music_playback.py`、`defaults/music_library/` |
| `_music_humanize_check.py` | 演奏 MIDI 起音/力度/松键微差、速度映射、重触保护、鼓与踏板保留、缓存签名及失败原子保护 | `music_humanize.py`、`music_tools.py` 的演奏导出、`config.py` 的 `MUSIC_HUMANIZE_*` |
| `_midi_input_check.py` | 实时 MIDI 首音启动、松键与踏板、录制窗口取消及重试、输入上限、评判首音对齐 | `music_midi_input.py`、`pages/midi_input_dialog.py`、`music_compare_worker.py` |
| `_joint_invite_check.py` | AI 发起联合行动的邀请模式 | `pages/contract_page.py` 邀请、`app_comm._joint_invite_watch` |
| `_routine_reward_check.py` | 有日程人设的合约奖励排入日程、共同休息接续、失败结转、重启与跨设备去重 | `routine/`、`comm/comm_rt.py`、`comm/comm_joint.py`、安卓 `Routine.kt` / `Comm.kt` |
| `_coread_check.py` | 共读桥接认证、人设与会话隔离、原话来源核验、跨天活动累计和结束恢复 | `coread_service.py`、`comm/comm_coread.py`、网页共读聊天、安卓 `Comm.kt` / `CommScreen.kt` |
| `_joint_valence_check.py` | 联合行动完成的效价奖励、模板数值、失败不奖励、对象归属、跨天、重启与同步去重 | `comm/comm_rules.py`、`comm/comm_interaction.py`、`comm/comm_joint.py`、安卓 `CommRules.kt` / `Comm.kt` |
| `_focus_check.py` | 焦点设备的全系统输入时间、只前进、取不到时不动；专注确认窗随焦点转移、确认同步及超时 | `app/app_sync.py` 的 `system_idle_ms` / `_note_input` / `adopt_timer`、`sync_local.py` 的 `status()`、`app/app_timer.py` 的 `_check_focus` |
| `_temp_check.py` | 临时文件都在 `%TEMP%\OIT` 里：启动清旧（含旧版本散落的 `oit*` 与顶层 `tmp*` 自检残留）、自检自动开会话退出即删、开会话清 1 小时前残留、重置 / 卸载删干净 | `tempstore.py`、`recorder/`、`updater.py`、`setup.py`、`netproxy/sitescan.py` |
| `_pause_check.py` | 专注暂停：专注时长按 `PAUSE_REWIND` 倒退（下限 1）、退到 0 自动结束并弹窗、暂停时段记成 `p=true` 的空闲却仍算专注（`day_intervals` / `pause_as_idle=False`）、暂停状态随同步恢复 | `app/app_timer.py` 的 `_focus_elapsed` / `_pause_focus` / `_close_focus_pause` / `_end_rewound_focus` / `_enter_focus`、`app/app_sync.py`、`data_manager/data_focus.py`、`settings_manager.py` 的 `PAUSE_REWIND` |
| `_mcp_bridge_check.py` | OIT 本地 MCP HTTP/SSE Bridge、Bearer 鉴权、主动触发 SSE 与原子消费、子代理双路由（外部 API vs 宿主原生）、工具协议双端同步、分条气泡送达与插话撤销、Hooks 注入、TypeScript MCP Server（stdio）与 `aux_pane` 单文件资源 | `mcp_bridge.py`、`antigravity_plugin/`、`comm/comm_rt.py`、`app/app_comm.py`、`defaults/comm_tools.json`、安卓 `comm_tools.json` |
| `_comm_realism_check.py` | 拟真增强模板解析与运行时注入：角色慢变量生活线（CRC32 确定性推进）、跨周趋势洞察（share data 门控）、延迟回调（`[回访:YYYY-MM-DD]`）、工程层防复读与双端同步 | `comm/comm_rules.py`、`comm/comm_realism.py`、`comm/comm_interaction.py`、`personas/Claudia_templates.txt`、安卓 `CommRules.kt` / `CommRealism.kt` |
| `_comm_memory_check.py` | 记忆系统升级：System Prompt 剥离纯机读模板块、`mem_live` 短 ID 分配与定位及 20 条上限、双端拆分 `mem_auto_ts`/`mem_live_ts` 独立合并、超出 `KEEP` 本地冷归档 JSONL 与 `oit_memory_search`、每日睡眠期 Dreaming 与说教硬保护 | `comm/comm_memory.py`、`comm/comm_persona.py`、`comm/comm_flow.py`、`comm/comm_tools.py`、`comm/__init__.py`、`mcp_bridge.py`、安卓 `Comm.kt` / `CommRealism.kt` |
| `_room_check.py` | 情景房间系统（PC）：内置/AI 生成字符画地图与热点解析、多角色加入/退出房间、平等实体的双手槽位与角色动作、角色间印象更新 / 按观察者隔离 / 持久化、严格定向听觉隔离、注意力与 NPC 自动对话调度、房间连接与门的内外侧、大声呼喊的隔墙传播与安静活动被打扰、个人跨房间连续日志 / 在场隔离、小屋聊天记录清空与状态保留、卧室衣柜与分层换装 / 遮盖校验、命名包裹 / 关系奖励 / 免手存放与拆封及未送赠衣实时记忆、`awareness_brief` 与 `room_awareness`、`RoomPage` 设施联动、WebView2 显隐 / 边界更新不触发同步整窗重绘、手机 `oit_room_action` | `comm/comm_room.py`、`comm/comm_wardrobe.py`、`comm/comm_packages.py`、`pages/room_page.py`、`pages/room_web.py`、`pages/webview2_host.py`、`pages/settings_page/settings_comm.py`、`defaults/comm_tools.json` |
| `_course_check.py` | 长期课程（音乐素养 Stage 0–4、文学素养 Stage 0–4、英语素养 Stage 0–4）：`CourseStore` 独立持久化/多阶段解锁/娱乐模式隔离/短板队列/日报与检验回复/自由书架/英语表达库、程序化无限视奏与动态乐理题库、内置 `.mscx` 真实名曲解析、文学书目推荐与四维硬锚点评定、英语摸底定级/听写逐词对齐/Chinglish 检出/双档范例修正及临时原文参考上下文、`CoursePage` 生命周期与侧边栏顺序 | `course/`、`pages/course_page.py`、`pages/course_web.py`、`music_midi_input.py`、`app/app_sidebar.py`、`app/app_window.py` |
| `_floating_check.py` | 网页悬浮窗工具箱：快捷键解析与边沿触发状态机、`SettingsManager` 悬浮窗设置项持久化、选择面板键盘交互、尺寸校准窗口关闭保存、`SettingsPage` 悬浮窗页 | `floating_tools.py`、`pages/settings_page/settings_floating.py`、`pages/settings_page/__init__.py`、`pages/webview2_host.py`、`config.py`、`settings_manager.py` |

**规矩**：

- 新增 `checks/*_check.py` 必须登记到上表，否则下一个会话找不到它。
- 纯文本修改（如人设、提示词、文案、文档）无需运行测试，只核对内容与双端同步；其他改动提交前跑与改动相关的检查；红了当场修，修不动就删掉——留一个红着的检查比没有更费时间。
- 检查脚本进仓库，不再被 `.gitignore` 忽略。

## 实现地图（`app/`，约 400 行）

`BreakTimerApp` 由 16 个 mixin 拼成；`app/` 只剩 import、类声明和 `__init__`（装配：读设置/合约/同步状态，建页面，起各种定时器）。找方法直接看下面这张表，不用再翻 6000 行的机身。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `app/app_base.py` | — | 无状态小工具：`ALARM_WAV` / `_play_audio_file` / `tired_text` / 颜色混合 |
| `app/app_window.py` | WindowMixin | 窗口与主题、布局、重建界面、页面切换（`show_page`） |
| `app/app_pages.py` | PagesMixin | 日程跟随、闹钟、规则弹窗、侧边栏、计时页 UI 与按钮状态 |
| `app/app_sidebar.py` | SidebarMixin | 侧边栏排序和分隔线持久化、鼠标拖拽和淡化样式 |
| `app/app_guard.py` | GuardMixin | 窗口事件与 5 秒心跳、窗口守护、自启、网卡重叠/应用规则/窗口使用时间 |
| `app/app_timer.py` | TimerMixin | 状态机入口、专注存档恢复、结算、每秒 tick、跨天/整点、提示音 |
| `app/app_break.py` | BreakMixin | 奖励休息、开始/暂停休息、结转、休息后提醒 |
| `app/app_daily.py` | DailyMixin | 睡觉、外出与行为模式、提前启动 |
| `app/app_contract.py` | ContractMixin | 合约检查 / 开始 / 结束 |
| `app/app_contract_media.py` | ContractMediaMixin | 合约录像、合并与发送、违规、禁网 |
| `app/app_comm.py` | CommMixin | 沟通页状态、分享、联合行动 |
| `app/app_sync.py` | SyncMixin | 设备同步、检查与安装更新 |
| `app/app_net.py` | NetMixin | 联网页、额度/申请/借贷、`_net_tick`、源码与时间篡改检查 |
| `app/app_settings.py` | SettingsMixin | 设置生效、48 小时冷静期、关闭程序、日志与徽章 |
| `app/app_achievements.py` | AchievementsMixin | 成就判定 / 同步 / 弹窗 |
| `app/app_prescript.py` | PrescriptMixin | 指令（都市之意）：抽取 / 计时 / 刻痕 |
| `app/app_update.py` | UpdateMixin | 开发者模式跟着母端、更新中继 |
| `app/app_misc.py` | MiscMixin | 配置期、第一次打开的快捷方式、重置页 |

### 沟通模块（`comm/`）

`comm/`（约 1360 行）只留装配：常量再导出、`char_delay` / `follow_delay`、`Comm` 的 `__init__` 与聊天存档 / 设备同步 / 人设文件与升级链、`_mk` / `_finish` / `tick` 等要读模块全局量的方法。`Comm` 由 11 个 mixin 拼成；自检（约 3000 行）在 `comm/comm_selftest.py`，`python -m comm` 时用 `exec(..., globals())` 在 comm 的命名空间里执行——所以它照旧能 `global FOLLOW_DELAY`，也能直接读常量。依赖方向：`comm/` 导入它们，它们从不导入 `comm/`。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `comm/comm_joint.py` | JointMixin | 联合行动：邀请 / 开始 / 结束 / 生命值 / 同步阶段（24.9） |
| `comm/comm_status.py` | StatusMixin | 对方状态 / 静音与共时闹钟 / 思考 / 主动谈话语言 / 日程跟随（24.1、24.17） |
| `comm/comm_chat.py` | ChatMixin | 头像 / 未读 / 空闲额度 / 消息组装与发送（24.2、24.3） |
| `comm/comm_flow.py` | FlowMixin | 切断 / 限时网络 / 记忆卡 / 请求发出（24.7、24.8、24.11） |
| `comm/comm_sched.py` | SchedMixin | 日程与段 / 续话 / 后台对象 / 主动消息判定（24.4、24.5） |
| `comm/comm_share.py` | ShareMixin | share data / 起点平移（24.13、24.14） |
| `comm/comm_rt.py` | RtMixin | 日程跟随 / 条件与告白 / 主动消息触发（24.15、24.16、24.18） |
| `comm/comm_misc.py` | MiscMixin | 清空聊天记录 |
| `comm/comm_interaction.py` | InteractionMixin | 情景模式 / 情绪张力 / 冷静期 / 动态状态（24.20） |
| `comm/comm_tools.py` | ToolsMixin | 原生工具逐轮调度：查询、联合行动候选与选择；主线程提交写操作 |
| `comm/comm_delivery.py` | DeliveryMixin | 完整片段分条 / 本机待发队列 / 插话撤销与重写（24.3） |

无状态的部分（mixin 和 `comm/` 都从这里取）：

| 文件 | 内容 |
| --- | --- |
| `comm/comm_const.py` | 标签 / 概率 / 超时 / 默认值 / 提示词片段等全部模块常量（`comm/` 用 `import *` 再导出） |
| `comm/comm_util.py` | 无状态小工具：消息包装（`oit_text`）、历史截取（`api_messages`）、记忆卡整理、拒绝语判断、缓存布局 |
| `comm/comm_persona.py` | 人设文件 / 伴侣文件 / 日程文件的读写、平移与告白设置、系统 prompt 拼装 |
| `comm/comm_prompt.py` | 公共工具前置 prompt / 休息函数的拼装，协议正文在 `defaults/comm_protocol.txt`；Assistant同样接收 |
| `comm/comm_rules.py` | `X_templates.txt` 的张力条件、事件绑定与关系条件模板解析（双端同格式，兼容旧 `_routine` 文件名） |
| `comm/comm_reply.py` | 回复解析：去掉标记、`[wait]` / `[cut]` / `[network]` 的分钟数、半角化 |
| `comm/comm_schedule.py` | 人设日程解析：段类型 / 段内容、循环段、主动发消息概率 |
| `comm/comm_builtin.py` | 内置人设、默认背景 / 日程 / 助理文本、旧版升级链 |
| `comm/comm_readme.py` | OIT_personas 文件夹里的 README 文本（中 / 英） |
| `comm/comm_data.py` | 今天 / 日历 / 统计 / 合约记录等数据的文字化（分享给对方、附件用） |

自检会改写的模块全局量（`CLAUDIA_LEGACIES`、`ROUTINE_LEGACIES`、`FOLLOW_DELAY`、`CHAR_DELAY`、`CHAR_DELAY_CJK`）默认值在 `comm/comm_const.py`，但 `comm/` 通过 `import *` 持有自己的绑定；用到它们的函数（`char_delay` / `follow_delay` / `_mk` / `_finish` / 升级链 / `__init__`）都还在 `comm/`，自检 `exec` 进 comm 的命名空间去改，所以改到的就是这些函数读的那一份。

### 录像模块（`recorder/`）

`recorder/` 只剩 `Recorder` 线程和自检（`python -m recorder`、`python -m recorder --cleanup-test`）；常量和无状态的部分拆到 `recorder/`。依赖方向：`recorder/` 导入它们，它们从不导入 `recorder/`；`recorder/` 用显式 import 重新导出旧名字，`recorder.work_dir` / `recorder.merge` 之类照旧。

| 文件 | 内容 |
| --- | --- |
| `recorder/recorder_common.py` | 常量：后缀 / 加密头 / 分段与画质 / 清理期限 |
| `recorder/recorder_store.py` | 文件夹布局、加密（`_Aes` / `rec_xor` / `.oitv`）、播放、清理、合并结果的存放 |
| `recorder/recorder_media.py` | Media Foundation / GDI / 摄像头的 ctypes 封装：`_Writer`、`_Screen`、摄像头枚举、读 mp4 的 Source Reader 工具 |
| `recorder/recorder_merge.py` | 合并：画面转正 / 缩放 / 画布、重编码拼接、`merge()` |

### AI 接口模块（`ai_assist/`）

`ai_assist/`（约 800 行）只剩名单建议的提示词、解析（`extract_known` / `parse_suggestions`）和自检；服务商配置、发请求、联网搜索拆到 `ai_assist/`。依赖方向：`ai_assist/` 导入它们，它们从不导入 `ai_assist/`；`ai_assist/` 用显式 import 重新导出所有旧名字（`ai_assist.PROVIDERS` / `AIConfig` / `chat_messages` 照旧）。自检改写 `SEARCH_URL` / `_dpapi` / `can_encrypt` / `_OPENER` / `_DIRECT` 时，直接改对应 parts 模块的属性。

| 文件 | 内容 |
| --- | --- |
| `ai_assist/ai_common.py` | 常量 / `AIError` / 提示词 / `DEFAULT_TEMPLATE`（`defaults/` 按仓库根定位） |
| `ai_assist/ai_key.py` | API Key 的 DPAPI 加解密、错误信息里抹掉 Key |
| `ai_assist/ai_config.py` | 服务商配置的加载 / 保存 / 加密 / 校验 / 选择 |
| `ai_assist/ai_http.py` | 三种协议的发请求、重试、用量、思考、图片、模型列表 |
| `ai_assist/ai_tools.py` | 原生工具报文、schema 校验、调用结果关联与搜索适配；定义在 `defaults/comm_tools.json`（同步安卓 resources） |
| `ai_assist/ai_web.py` | 联网搜索（OIT 自己抓 Bing，给没有搜索接口的模型用） |

### 设备同步模块（`devsync/`）

`devsync/`（约 1020 行，其中自检约 600 行）只剩装配：`MainRunner`、`SyncService` 的 `__init__` / 存档 / `_http` / 模块级发送函数 / 自检，并重新导出旧名字。`SyncService` 由 7 个 mixin 拼成；共享常量与纯工具在 `devsync/devsync_util.py`。依赖方向：`devsync/` 导入它们，它们从不导入 `devsync/`。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `devsync/devsync_discover.py` | DiscoverMixin | UDP 广播发现 / HTTP 端点 / 启动停止 / hello |
| `devsync/devsync_pair.py` | PairMixin | DH 配对 / 配对码确认 / 解绑 / 忘记本机 |
| `devsync/devsync_wipe.py` | WipeMixin | 换设备清除数据 / wipe 去重 / 保留本机数据 |
| `devsync/devsync_link.py` | LinkMixin | 离线检测 / 请求重启 / 解绑与强制下线 |
| `devsync/devsync_docs.py` | DocSyncMixin | 快照 / 合并 / 每 20 秒同步 / 关闭前推送 |
| `devsync/devsync_transfer.py` | TransferMixin | 文件通道：安装包 / 录像 / 照片 |
| `devsync/devsync_status.py` | StatusMixin | 设备状态 / 账本合计 / 适配器与离线时间段 |
| `devsync/devsync_util.py` | — | 常量 + 纯工具（`refused` / `_now_ms` / `_hash` / `http_call` / `_make_handler` / 发送函数…） |

`SyncService._http` 是 `http_call` 的薄包装；`_send_wipe_to` 之类的薄包装方法让自检改写 `devsync.send_restart_to` 仍然生效。

### 合约模块（`contract/`）

`contract/`（约 770 行，其中自检约 710 行）只剩 `Contract.__init__`、`cell_fill` 的再导出和自检；`Contract` 由 7 个 mixin 拼成，纯规则仍在 `contract/contract_rules.py`。依赖方向：`contract/` 导入它们，它们从不导入 `contract/`；`contract/` 用显式 import 重新导出 `contract_rules` 的名字，`C.TERMS` 之类的写法不变。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `contract/contract_store.py` | StoreMixin | 存档读写、`doc` / `merge`、时间重叠的两个合约（冲突 / 作废） |
| `contract/contract_live.py` | LiveMixin | 进行中的合约：状态 / 词条 / 危机等级 / 开始与结束 / 到期与空闲累计 |
| `contract/contract_net.py` | NetMixin | 网络禁令：乐理之灾 / 无言为真 / 禁游令 / 低帧的诅咒 |
| `contract/contract_random.py` | RandomMixin | 未知变量：每小时随机启用词条或施加效果、记录封锁的格子 |
| `contract/contract_watch.py` | WatchMixin | 软规则：黑雾 / 全频道阻塞 / 通道阻塞 / 录像 / 抑制 / 纵深 / 静默 |
| `contract/contract_effects.py` | EffectsMixin | 开始前积攒的休息时间、支援短缺、词条对设置 / 组合 / 休息结算的影响 |
| `contract/contract_hours.py` | HoursMixin | 整点记录：记录格 / 补填时限（`cell_fill`）/ 超时违反 / 休息中的格子 / 记录封锁 |

### 指令模块（`prescript/`）

`prescript/`（约 620 行，其中自检约 520 行）只剩 `PrescriptEngine.__init__` 与自检；常量 / 无状态小工具在 `prescript/prescript_common.py`，`PrescriptEngine` 由 7 个 mixin 拼成。依赖方向：`prescript/` 导入它们，它们从不导入 `prescript/`；`prescript/` 用显式 import 重新导出旧名字（`prescript.IDLE_ENTRIES` / `pad_code` / `type_code` 照旧）。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `prescript/prescript_common.py` | — | 常量（池子概率 / 时限 / 蓝色代码 / 日常目标）+ `_iso` / `_parse` / `fmt_t` / `pad_code` / `rest_minutes` / `fmt_clock` 等纯工具 |
| `prescript/prescript_store.py` | StoreMixin | 存档读写、换日、每天的随机次数 |
| `prescript/prescript_draw.py` | DrawMixin | 当前指令、池子 / 权重 / 空闲词条时段、领取 |
| `prescript/prescript_flow.py` | FlowMixin | 完成 / 作废、页面停留、合约匹配、每秒 tick |
| `prescript/prescript_daily.py` | DailyMixin | 奖励与当天合计、凌晨的休息时间 |
| `prescript/prescript_sync.py` | SyncMixin | 设备同步：`journal_view` / `sync_doc` / `sync_apply` |
| `prescript/prescript_log.py` | LogMixin | X 词条的记录输入框 |
| `prescript/prescript_settle.py` | SettleMixin | 把完成的指令结算成休息时间 |

### 设置页（`pages/settings_page/`）

`pages/settings_page/`（约 340 行）只剩 `SettingsPage.__init__`、标签页框架 / 重建 / `refresh` 与模块级小工具；各模块的表单和卡片拆到 `pages/settings_page/`，依赖方向同上（页面导入 mixin，mixin 不导入页面）。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `pages/settings_page/settings_form.py` | FormMixin | 选项 / 数值行、取值与暂存、保存 / 取消 / 试听 |
| `pages/settings_page/settings_cards.py` | CardsMixin | 首次设置、更新、成就、规则 |
| `pages/settings_page/settings_comm.py` | CommSettingsMixin | 沟通：API / 人设 / 头像 / 思考 / 主动发起 / 日程跟随 |
| `pages/settings_page/settings_record.py` | RecordSettingsMixin | 录像：摄像头权限 / 选择摄像头 / 录像文件列表（`_fmt_size`） |

### 联网守卫（`net_guard/`）

`net_guard/`（约 450 行，其中自检约 330 行）只剩 `NetGuard` 的类属性 / `__init__` 与自检；`NetGuard` 由 6 个 mixin 拼成。依赖方向：`net_guard/` 导入它们，它们从不导入 `net_guard/`；`net_guard/` 用显式 import 重新导出旧名字（`from net_guard import NetGuard` 照旧）。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `net_guard/net_quota.py` | QuotaMixin | 额度上限 / 倍率 / 冷静期、各设备合计与剩余 |
| `net_guard/net_store.py` | StoreMixin | `net_state.json` / `net_usage.json` 的读写、会话记录与日志 |
| `net_guard/net_backend.py` | BackendMixin | 禁用网卡 (Adapter) / 过滤代理 (Proxy) 的切换与系统代理 |
| `net_guard/net_session.py` | SessionMixin | 申请 / 快速访问 / 借贷 / 提前结束 / 取消、额度扣除与奖励 |
| `net_guard/net_live.py` | LiveMixin | 进行中的联网状态 `live` / `adopt`（随设备同步） |
| `net_guard/net_tick.py` | TickMixin | 防绕过：系统代理改回、浏览器围栏、直连程序封锁、每秒 tick |

### 数据层（`data_manager/`）

`data_manager/`（约 110 行）只剩 `DataManager.__init__`；`DataManager` 由 7 个 mixin 拼成，公共常量与纯工具（`month_prefixes` / `split_items` / `combine_window` / `tally_items` / `half_fill`）在 `data_common.py`。依赖方向同上；`data_manager/` 用显式 import 重新导出旧名字（`from data_manager import month_prefixes` / `USERNAME_MAX` 照旧）。

| 文件 | Mixin | 内容 |
| --- | --- | --- |
| `data_manager/data_auto.py` | AutoMixin | 小时 / 半小时格子的自动填充（分心 / 睡眠 / 行为模式）、睡眠的填写与取消 |
| `data_manager/data_study.py` | StudyMixin | 旧数据迁移、`study_log.json`、当天 / 昨天 / 本月合计 |
| `data_manager/data_focus.py` | FocusMixin | 专注 / 休息的起止时刻（`focus_log.json`）、按天的时间分布 |
| `data_manager/data_overlap.py` | OverlapMixin | 断网期间与其他设备重叠的记录只算一次（MECHANICS 15.5） |
| `data_manager/data_window.py` | WindowMixin | 窗口使用时间（`window_usage.json`） |
| `data_manager/data_hours.py` | HoursMixin | 整点记录、细化规范的半小时格、待填写格子 |
| `data_manager/data_misc.py` | MiscMixin | 用户名、日常标记、违规记录、重置时删数据 |

### 日程引擎（`routine/`）

`routine/`（约 270 行，其中自检约 185 行）只剩文档、再导出与自检；`Routine` / `Store` 和推算函数拆到 `routine/`，依赖方向 `routine_common.py` ← `routine_parse.py` ← `routine_plan.py` ← `routine_query.py` ← `routine_store.py`。`routine/` 用显式 import 重新导出所有旧名字（`routine.Routine` / `routine.Store` / `routine.plan_between` 照旧）。`seg_class` 用的「普通空闲 / 休息」判断在 `routine_common.plain_label`，`Store.plain` 也走它。

| 文件 | 内容 |
| --- | --- |
| `routine/routine_common.py` | 常量 / 正则、sha256 确定性随机（`u01` / `rint`）、列表解析、`_iso` / `_dt` / `plain_label` |
| `routine/routine_parse.py` | `Routine` 与日程文件解析 `parse` |
| `routine/routine_plan.py` | 起床 / 一天安排 / 循环与波动 / 联合行动平移 / 当前状态（`day_plan` / `plan_between` / `status_in` / `seg_class`…） |
| `routine/routine_store.py` | `Store`：时间线 / 整点记录 / 联合行动 / 按天统计的存档 |
| `routine/routine_query.py` | `contract_for_day` / `banned_ids` / `contracts_before` |

高频定位：断网判定在 `netproxy/rules.py` 的 `decide()`；数据读写看 `data_manager/` + MECHANICS 第 10 节；设置项在 `settings_manager.py` + `pages/settings_page/`；页面 UI 在 `pages/`，`app/` 只留状态与调度。

## 读文件规则（控制上下文）

- **禁止整文件读取大文件**：`app/app_timer.py`(45KB)、`app/app_contract_media.py`、`comm/`、`devsync/`、`i18n/i18n_en.py`、`comm/comm_selftest.py` 等（纯规则已拆到 `contract/`，`Contract` 的 7 个 mixin 也在那里，`contract/` 只剩约 770 行装配与自检；`devsync/` 的密码学 / 工具 / 7 个 mixin 已拆到 `devsync/`，只剩约 1020 行装配与自检；录像的存档 / MF / 合并已拆到 `recorder/`；沟通的常量 / 10 个 mixin / 自检已拆到 `comm/`，`comm/` 只剩约 1400 行装配；AI 接口的配置 / 请求 / 搜索已拆到 `ai_assist/`，`ai_assist/` 只剩约 800 行建议解析与自检；`prescript/` 的常量与 7 个 mixin 已拆到 `prescript/`，只剩约 620 行装配与自检；设置页的表单 / 卡片 / 沟通 / 录像已拆到 `pages/settings_page/`；`net_guard/` 的额度 / 会话 / 后端 / 状态 / 防绕过已拆到 `net_guard/`，只剩约 450 行装配与自检；`data_manager/` 的 7 个 mixin 已拆到 `data_manager/`，只剩约 110 行装配；`routine/` 的解析 / 推算 / 存档 / 查询已拆到 `routine/`，只剩约 270 行再导出与自检）。先用 `rg -n` 搜关键词定位行号，再用 PowerShell 的 `Get-Content -Encoding UTF8 | Select-Object -Skip <起始行减一> -First <行数>` 只读相关片段。
- **查机制先看 `MECHANICS.md` 的目录**，再只读 `docs/mechanics/` 里对应的那一节（多数 1–30KB；18 合约 56KB、24 沟通 119KB 仍然只读相关段落）。不要通读。
- 宽泛的跨文件搜索先用 `rg` 缩小范围；只有当前任务和运行环境允许委派时，才交给 Codex 子代理，并只带回结论。

## 硬性约定（见 for_developer.md）

1. 改机制前查 `docs/mechanics/` 里对应的那一节（目录在 `MECHANICS.md`）保兼容；改完同步 `i18n/i18n_en.py`（英文译文）、那一节、`README.md`（README 只记模块级要点，不展示张力增减速度、倍率、冷却等详细机制；模板正文和字段说明直接放在人设配套模板文件，维护细节进 MECHANICS）。
2. 注意**跨天问题**（额度、整点记录、睡觉时间等跨零点）。
3. 设置项按模块分页（顺序同左侧导航，基本设置永远第一页）；新功能：选项在上、数值在下。
4. UI 文案走 `i18n/` 的 `tr()`，不加小字解释。
5. 双端功能实时适配；设备同步每 20s 由母端检测，以"焦点设备"操作为最新。
6. 开发者模式只在 git 开发版存在。
7. 修改内置人设时，同步仓库 `personas/` 的实际文本与文件名、桌面 `comm/comm_builtin.py` 和安卓内置文本；不能只改内置字符串或启动迁移。
8. GitHub 文件下载统一走 `updater.download()`，不要另写下载循环；发布附件优先用 `asset_source()` 提供的 API 地址、大小和 SHA-256。其他官方来源复用 `updater.download_file()`，显式指定主机白名单和大小上限；不扩大 GitHub 入口的来源范围。安卓沿用 `service/Updater.kt` 的统一下载流程。
9. 沟通工具或协议变更除桌面 / 安卓双端外，还要检查 MCP Bridge 与宿主插件（`mcp_bridge.py`、`antigravity_plugin/server/src/index.ts`、Hooks 和配套规则），同步更新 `_mcp_bridge_check.py` 并运行检查。

## 架构

- **`config.py` 是数值中枢**：默认常量都在此，`settings_manager.py` 把用户设置 apply 回 config 的 globals（代码里常见 `config.X` / `globals().get(...)`）。别处不要复制数值。
- **`app/` 只剩装配**：`__init__` 里读状态、建页面、挂定时器；页面、计时器状态机（`IDLE / RUNNING / READY_BREAK / ON_BREAK`）、tick、关闭/重置都在 `app/` 里的 mixin 里（明细见「实现地图」）。页面 UI 在 `pages/`。再拆新子系统就照这个模式：一个 `app/xxx.py` + 一个 `XxxMixin`，状态仍全放 `self`，无状态工具放 `app/app_base.py`。
- **断网两条路**（`NET_MODE`）：Adapter 直接禁网卡；Proxy 走 `netproxy/` 过滤代理（`bypassguard.py` 补拦直连）。优先级链在 `rules.py` 的 `decide()`：localhost → 合约网络禁令 → 联网会话 → 提前启动豁免 → 全屏蔽 → 白/黑名单。
- **提前启动豁免**：`app/app_daily.py` 每秒把 `prestart.exe_names()`（含子进程）刷到 `rules.exempt`，绕过名单和全屏蔽，但绕不过合约网络禁令。
- **合约纯规则**在 `contract/contract_rules.py`（词条表、组合、公式，无存档状态）；`contract/` 用显式 import 重新导出，`C.TERMS` 之类的写法不变。**同步密码学**在 `devsync/devsync_crypto.py`，`devsync/` 同样重新导出 `seal` / `unseal` / `SealError`。**录像**的存档 / Media Foundation / 合并在 `recorder/`，`recorder/` 只留 `Recorder` 线程并重新导出旧名字。
- **合约 override 设置**：`config.CONTRACT_OVERRIDES` 由 settings_manager 套在生效值之上。
- **临时文件**：全部在 `%TEMP%\OIT\`（`tempstore.py`）。启动时 `sweep()` 清掉一天前没动过的；直接 `python xxx.py` 跑自检 / 工具脚本时 `config.py` 会 `autosession()` 自动开会话（退出即删，开会话前清掉 1 小时前的 `misc` 残留），检查脚本也可自己调 `session("名字")`。`python tempstore.py --status` / `--clean` 看占用 / 手动清空（`--clean` 连 `%TEMP%` 顶层老自检留下的 `tmp*` 和旧版 recorder 的 `rec<数字>` 工作目录一起清，按文件指纹，不碰别人的）。不导入 `config` 的模块自检要在 `__main__` 里自己调 `tempstore.autosession()`；会话里用过的 `OIT\rec\<tag>` 退出时一并删。要临时目录就用 `tempstore.path(...)` / `tempstore.mkdtemp(...)`，别再自己拼 `tempfile.gettempdir()`。
- 数据在 `%USERPROFILE%\AppData\LocalLow\Obliphur's Integrated Terminal\`，发布版经 `securefile.py` 加密；`continuity.py` 处理数据被搬走/回滚。改数据读写前读 `docs/mechanics/10-data-files.md`、`15-sync.md`。
- 手机版对应模块在 `Android version/app/src/main/java/com/obliphur/oit/core/`，与桌面版同名一一对应，改一边要查另一边。

## 风格

注释、docstring 用中文；文案走 `tr()`，不硬编码字符串。
