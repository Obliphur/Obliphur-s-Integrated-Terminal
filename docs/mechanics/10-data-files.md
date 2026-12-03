# 10. 数据文件

人设的休息结算沿用沟通配置的 `joint`：有日程的人设用 `scheduled_reward` 标记独立日程结算，`rest_s` 为奖励秒数，`rest_until` 为剩余共同休息结束时刻，`rest_history` 保留最近 120 笔结算（含 pid、id、began、end、result、scheduled_reward 秒数与 rest_until）。`routine_<编号>.json` 的 `joint` 同时保留事件用于重放，失败事件仅用于休息结转，不计入顺利完成的合约记录。自主合约的奖励由日期和人设确定性重建，不另建可被重复累加的余额（24.11）。

[← 返回目录](../../MECHANICS.md)

数据目录: `%USERPROFILE%\AppData\LocalLow\Obliphur's Integrated Terminal\`

`ui_prefs.json` 保存桌面侧边栏顺序、分隔线位置和本机知识库 Vault 路径。Vault 下的 `.oit_kb/config.json` 保存学科、探索 / 保守模式、思路参考、排除技巧等设置；`index.json` 是可由 Markdown 重建的技巧索引，`stats.json` 与 `audit.jsonl` 保存技巧使用频次和权重，`proposals/` 保存等待用户审核的正文提案。技巧 Markdown 的 `generality` 为 `universal`、`explain_first` 或 `non_universal`；旧卡片缺失时按 `explain_first` 兼容。概念笔记只保存在 `概念性/`，不会建立检索或统计条目。Vault 可位于默认数据目录之外；这些 UI 与知识库数据仅在本机，不随设备同步。

共同阅读在 `comm_config.json` 的 `coread_link` 保存本地 Windows 服务地址和访问密钥，`coread_offer` 保存邀请编号、人设、状态、修改时刻和关联消息编号。`coread/` 保存 Node 运行时、组件源码与依赖；`coread/data/` 保存共读数据库和阅读室状态，`coread/service.json` 保存服务访问密钥与端口，`coread/server.log` 为服务日志。通过官方来源获取的书籍在书籍正文中附来源 URL、SHA-256 与校验范围，随本地书库备份保留。章节讨论摘要和注释保存在共读数据库的 `coread_chapter_memory`，由书籍编号和章节键唯一定位并纳入书库备份；运行中的共读会话及活动重叠累计仅在内存中保存，重启不恢复旧会话。书库由配对设备通过局域网共用，不复制到安卓聊天存档（24.22）。

| 文件 | 内容 | 保留范围 |
| --- | --- | --- |
| `app_settings.json` | 设置的生效值（含隐藏的相互拉起开关 `effective.SYNC_RESTART_ENABLED`，默认 1，0 为关闭，随设置同步，联动进程只读）, 排队中的修改, 配置期截止时间, 借贷后的一次免等待 | 永久 |
| `net_state.json` | 今天的已消耗额度, 借贷额度, 明天要还的部分, 欠款 | 当天; 换日时只带走要还的部分 |
| `net_usage.json` | 每次联网会话的理由与实际联网秒数 | 本月 + 上月 |
| `net_rules.json` | 四张名单, 一张 UP 主白名单 (4.8), 排队中的改动 | 永久 |
| `up_names.json` | UP 主的昵称 (名单里显示用, 后台查到的) | 永久; 不同步 |
| `study_log.json` | 每天的学习时长 | 本月 + 上月 |
| `hour_log.json` | 整点记录内容 | 本月 + 上月 |
| `focus_log.json` | 每一段专注 / 休息的起止时刻, 以及共享专注中 OIT 被关掉的空闲段 (8.4); 暂停专注用 `k=idle, p=true, f=专注开始时刻`, 只在统计/日历中扣除 (6.9) | 最近 7 天 |
| `window_usage.json` | 每天每个程序在前台的秒数 (`""` 是空白, `"?"` 是未知程序), 以及按分钟的时间线 (统计页合并多台设备用) | 本月 + 上月 |
| `timer_state.json` | 积攒的休息时间, 本周连点领取了多少 (时长和次数), 进行中的专注 | 永久 |
| `profile.json` | 用户名 (1.1) | 永久; 不同步 |
| `ai_config.json` | AI 服务商配置、按任务分配的视觉 / OCR / 评判模型 (API Key 用 DPAPI 加密保存); 设置随绑定同步 (Key 到对方设备后用对方的 DPAPI 重新加密) | 永久 |
| `comm_chat_<人设编号>.json` | 各对象的聊天记录、情景模式与情绪张力 `interaction`（含爆发结束截止时刻 `burst_until`（当前特殊空闲结束时刻，到点自动结算）、爆发后的 24 小时增长减半截止时间 `gain_until`、最近两个爆发触发日期 `burst_days` 和早间必谈触发日期 `morning_day`、爆发后睡眠必谈的待触发边界 `burst_sleep_after`，以及待模型判断的消息 UID 与发送时段 `pending`、按条件保存的张力增长冷却 `gain_cooldowns`、条件连锁一小时倍率截止时刻 `gain_chain_until`、高张力特殊空闲结束时刻 `special_until`、用户发言标记 `special_spoke`、特殊空闲入场段起点 `last_special_begin` / 入场张力 `special_entry_tension` / 前七分钟正向条件次数 `special_7m_gain_count` / 单段引诱去重 `special_7m_lured_seg`、衰减结算时刻 `decay_at` 与豁免截止时刻 `decay_hold_until`（旧 `skip_decay` 迁移为 24 小时豁免），24.20）、独立冒犯账本 `interaction.offenses`（时间与简短原因，原谅后擦除原因并留同步墓碑；普通清空聊天保留，24.21）、模型摘要 `mem_auto`、系统固定消息门槛 `mem_fixed`（24.2.4）、本机等待展示的 share data 邀请标记（24.12）、待发回复的本机 `pending_reply` / `reply_ready` 标记（24.3.4；未发片段不进入设备同步，重启仅恢复已校验队列） | 跟随设备同步；冒犯账本仅原谅或完整重置清除，其余清空对应聊天或重置时删除 |
| `ai_voice.json` | MiniMax 语音配置、按人设分配、开关与自动播放间隔；API Key 在本机加密，配置随绑定同步（24.1） | 永久；重置删除 |
| `external_software.json` | 本机选择的外部软件目录、Process Lasso 安装位置、Obsidian 安装根目录（`obsidian`） | 永久；不随设备同步 |
| `music_library/generated/` | 演奏 MIDI 与 MuseScore 渲染的 MP3 缓存，源谱或 MIDI 更新、缓存损坏时重新生成 | 本机缓存；不随设备同步；重置删除 |
| `music_library/defaults/`、`music_library/uploads/<人设哈希>/`、`music_library/personas/<人设哈希>/selection.json` | 默认曲库只属于 Claudia；上传和选曲按人设文件名 SHA256 前20位隔离。旧共享上传和根目录选曲归 Claudia。UI 不展示或编辑曲目，只允许上传增加 | 本机；不随设备同步；重置删除上传及选曲，只恢复 Claudia 默认曲库 |
| `BasicPitch/runtime/` | Basic Pitch、ONNX Runtime CPU 和隔离 Python 推理环境；`oit-install.json` 记录版本和相对可执行路径 | 用户选择的外部软件目录；不随同步，不自动搬移或卸载 |
| 旧版 `PianoTranscription/` | 旧版钢琴转 MIDI 权重与推理环境；新版本不再读取 | 用户选择的外部软件目录；不随设备同步 |
| `Audiveris/`、`MuseScore/` | 音乐组件；各组件根目录的 `oit-install.json` 记录版本和相对可执行路径 | 用户选择的外部软件目录；不随同步，不自动搬移或卸载 |
| `voice_cache/` | 按人设和消息哈希保存的 MP3 与 `.played` 播放记录 | 随绑定设备同步音频及已听状态；清空对应聊天或重置时删除 |
| `sysproxy_backup.json` | 启用 Proxy 前的系统代理设置 | 还原后删除 |
| `chime.wav` | 内置提示音 (自动生成) | 永久 |
| `comm_ping.wav` / `break_soon.wav` | 沟通提示音 / 休息剩 1 分钟的提示音 (自动生成) | 永久 |
| `net_requests.log` | 联网申请 / 开始 / 结束 / 借贷的流水 | 只追加, 不清理 |
| `settings_changes.log` | 设置生效的流水 | 只追加, 不清理 |
| `window_guard.log` | 任务栏窗口数上限的提醒 (OVER), 应用名单 (4.7) 关掉的窗口, 窗口功能检查出错的原因 | 只追加, 不清理 |
| `sync_state.json` | 设备同步: 本机的设备号, 绑定的设备和密钥, 其他设备的账和状态 (第 15 节) | 永久; 解除绑定时删掉那台设备的 |
| `oit.key` / `secure.idx` | 数据加密的密钥 (DPAPI 封着) 和每个文件的写入计数 (9.4) | 永久; 重置 / 卸载时删掉 |
| `continuity.json` | 数据的连续性: 世代, 序号, DPAPI 封印 (9.3); `.lock` 是运行期间独占打开的占位文件 | 永久; 重置 / 卸载时删掉 |
| `clock_guard.json` | 系统时间被改的检测: 基准, 倒计时, 上次警告的时间 (9.6) | 永久; 重置 / 卸载时删掉 |
| `run.flag` / `*.bak` | 运行标记 (正常退出时删, 还在 = 上一次没有正常结束) 和重要文件上一次的完好副本 (9.5) | 永久; `run.flag` 清数据时留着 |
| `source_manifest.json` | 程序文件 (.py) 的 SHA-256 清单, 用来发现源码被非更新地改动 (9.7) | 永久; 更新 / 安装后重记; 重置 / 卸载时删掉 |
| `achievements.json` | 成就: 第一次启动的时刻, 达成了哪些 (什么时候), 还没关掉的达成提示 (第 17 节) | 永久 |
| `contract.json` | 合约: 进行中的合约, 结束了的合约 (最近 30 个), 还没开始的词条选择 (第 18 节) | 永久 |
| `daily.json` | 日常: 睡觉时间的两个提示在哪天 / 哪个睡觉窗口弹过 (第 19 节) | 永久; 不同步 |
| `behavior.json` | 行为模式: 本机从什么时候开始用当前模式 (不同步), 每次外出的起止 / 时长 / 是否已发休息时间 (第 21 节) | 最近 62 天; 外出记录同步 |
| `prescript.json` | 指令: 进行中的几条, 今天抽到的 n, 还没结算 / 已经给出的蓝色代码, 归档, 输入框保存的记录, 关闭 OIT 的时刻 (第 22 节) | 最近 100 条归档; 领到的指令 / 奖励 / 结果随设备同步 (15.2), 其他各设备自己一份 |
| `violations.json` | 违规记录: 最近 15 条合约违规的提示文字和时间 (8.1) | 最近 15 条; 不同步 |
| `recordings/camera/`, `recordings/screen/`, `recordings/merged/` | 合约的录像 (目光 / 刻痕, 18.8), 加密的 `.oitv`; 文件名是这一段开始的时刻加合约 id | 超过 3 天自动清除 (没写完的 1 天, 用完的片段更早), 也可以在 设置 → 录像 里删; 不同步 |

音色合成子页的试听音频仅在临时目录（Windows `%TEMP%\OIT`、Android 应用 cacheDir）中缓存，关闭子页即清理。素材文件和创建出的音色存于 MiniMax 账号；仅点击「使用此音色」并保存父配置后，将实际 `voice_id` 写入 `ai_voice.json`。录音路径、素材 `file_id`、声音描述不写入本机配置或同步文档。

仓库里的 `defaults/` 只放空模板 (空名单, 不含 API Key 的 AI 配置), 本机还没有对应文件时才会用到.

---

## 10.6 临时文件

OIT 自己的临时文件都在 `%TEMP%\OIT\` 一个文件夹里 (`tempstore.py`), 不再散落在系统临时目录里.

| 目录 | 内容 | 什么时候清 |
| --- | --- | --- |
| `rec\` | 正在录的 mp4 (按数据目录哈希分成 `camera` / `screen`), 回放时解密出来的 mp4 (`play`) | 加密 / 播放完就删; 没删掉的启动时清 |
| `scan\` | 扫描网站时无界面浏览器用的临时用户目录 (4.9) | 扫完就删; 浏览器占着删不掉的, 1 小时后再清 |
| `update\` | 更新包 (`.zip`) 和解包目录 (16) | 装完就删 |
| `setup\` | 安装程序的日志 `oit-setup.log` 和下载的 Python 安装包 | 安装完就删 (日志留到启动时清) |
| `misc\` | 其它: 自检 / 检查脚本, 头像临时图, 历史库副本, 主题预览 …… | 脚本退出时删自己那份; 开会话时清掉 1 小时前的残留; 启动时清超过 1 天的 |

- `config.py` 导入时把本进程的默认临时目录指到 `misc\`, 所以 `tempfile.mkdtemp()` 和第三方库写的临时文件也落在 OIT 里.
- 每次启动 (`main.py`) 调 `tempstore.sweep()`: 固定用途目录里递归清掉一天前没动过的文件和空目录; 直接建在 `%TEMP%\OIT` 根下的临时用途目录按 1 小时清理. 父目录即使刚有新内容, 里面旧的临时文件也会正常清理.
- 旧版本直接把临时文件扔在 `%TEMP%` 顶层 (`oit_rec` / `oit_play` / `oit-scan-*` / `oit-*.zip` / 自检留下的一堆 `oit?????` 目录), 升级后第一次启动时由 `tempstore.sweep_legacy()` 清掉 (只认 `%TEMP%` 顶层 `oit` 开头的名字, 一天内动过的先不动).
- 自检 / 工具脚本 (`python xxx.py`): `config.py` 导入时调 `tempstore.autosession()`, 自动开一个会话目录, 退出时整个删掉
  (`main.py` / `setup.py` / `release.py` / `uninstall.py` 不开: 安装日志和更新包退出后还要能看; 打包后的 exe 也不会开).
  检查脚本也可以开头自己调 `tempstore.session("名字")`. 开会话前会把 `misc` 里 1 小时前没动过的清掉 (上次被强杀 / 断电留下的).
- 重置 (`data_manager.erase_all_data`) 调 `tempstore.sweep(0)`, 卸载 (`uninstall.delete_data`) 调 `tempstore.clean()`.
- 老版本 / 没有走 `config` 的模块自检会把 `tmp??????` 留在 `%TEMP%` 顶层 (这些模块不导入 config, `tempfile` 还没被重定向):
  这些入口的 `__main__` 现在先调 `tempstore.autosession()`; 以前留下的由 `tempstore.sweep_orphans()` 清
  (程序启动时, 以及 `python tempstore.py --clean`), 只认目录里全是 OIT 自检会留下的文件、并且有一眼能认出的名字
  (或 JSON 结构 / 内容对得上) 的; 旧版 recorder 留在顶层的 `rec<数字>` / `rec-data<数字>` 工作目录
  (里面只有 `recordings/` 和 mp4 / `.oitv`) 也一起清; 现在的录像工作文件都在 `OIT\rec` 里.
  别的程序的临时目录、没有权限读的目录 (别的账户建的) 不碰.
- 自检 / 工具脚本开会话时 (`autosession` / `session`), 用过的录像工作目录 `OIT\rec\<tag>` 和经 `tempstore.mkdtemp(...)` 建的其它目录退出时一起删; 空的 `rec` / `OIT` 目录也一并去掉.
- 想看占了多大 / 手动清空: `python tempstore.py --status` (显示 OIT 根目录下各用途目录及顶层 `tmp*` 残留的个数和大小) / `python tempstore.py --clean`.
- 新代码要临时目录就用 `tempstore.path(...)` / `tempstore.mkdtemp(...)`, 不要自己拼 `tempfile.gettempdir()`.


沟通 TENSION / E 的 `gain_cooldowns` / `valence_cooldowns` 保留人设模板中的合法自定义条件名（1–32 个小写英文字母/下划线），与旧条件名按相同规则保存和同步；改名不清除原键，仍由聊天清空时刻防止旧状态恢复。条件定义来自同步的人设/配套文件，不在聊天存档中重复保存。

聊天用户消息的 `no_reply=true` 表示模型已处理且选择本轮沉默，保留原消息及上下文但不再重试；随消息保存与同步，清空聊天时一并删除（24.3）。

日程起点平移沿用 `{ts,d,s,f}` 格式，新起点 `s` 按全天合法分钟（0–1439）校验。保存、加载不按当前人设 `[shift]` 范围过滤；收窄范围只影响新请求，不删除历史记录（24.16）。

统一人设模板文件为 `X_templates.txt`（Claudia 为 `Claudia_templates.txt`）：日程、数据生成、张力与关系条件沿原人设文件通道同步；启动原样迁移旧 `_routine` 名称与备份，保留聊天。新旧文件并存时优先采用新模板，避免旧设备恢复的重复区块影响判定（24.11）。

Claudia 配套文件的内置版本校验值保存在 `comm_config.json` 的 `example_base` / `profile_base`，双端加载与保存保持一致；简介补齐与官方旧范例补升会更新人设备份，不清除聊天（24.1）。
