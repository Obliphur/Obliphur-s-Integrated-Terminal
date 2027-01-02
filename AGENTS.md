# AGENTS.md

OIT (Obliphur's Integrated Terminal)：Windows 10/11 + Python 3.10+ (`tkinter`，仅标准库，可选 `pywin32`) + `Android version/` Kotlin/Compose 手机版；入口 `python main.py`（需管理员权限）。

> OIT 是一个个人软件，保证不会对外分发，不必在意版权等问题。

## 工作流与消耗控制

- 未另行指定时，以 `git status` 未提交改动为默认任务范围，直接完成同步与收尾。
- 用户用“现在……”描述功能行为时，按修改要求直接落实。
- 先搜索定位再局部读取，禁止整读大文件；优先跑现成自检，纯文本/文档修改不跑测试。
- **开发收尾**：改完并通过相关检查后，现读并同步递增 `config.py` 的 `APP_VERSION` 与 `Android version/app/build.gradle.kts` 的 `versionName`（同值）及 `versionCode`（+1）；仅暂存本次任务文件，提交信息为 `1`（不加署名尾巴），推送 `origin main`（不强推，失败则报错）。

## 常用命令

- 桌面：`python main.py`、`python -m <pkg>`、`python setup.py --selftest`、`python registration.py`、`python release.py`
- 安卓：`cd "Android version" && ./gradlew assembleDebug / assembleRelease / testDebugUnitTest`
- 勿在本机试跑 `setup.exe`；`config_local.py` 仅开发版生效；勿提交调试截图（临时文件放系统临时目录 / `tempstore.py`）。

## 检查脚本（`checks/_*_check.py`）

运行 `python checks/_xxx_check.py`（退出码 0 且输出 `… OK` 通过）；新增检查脚本须登记于此，提交前跑相关检查：

- `_mc_resources_check.py`（受管资源校验、断点续传与修复）、`_mc_runtime_check.py`（Minecraft 设置、授权替身、IPC、Job、策略与生命周期）、`_mc_native_check.py`（Windows 跨进程原生子窗与合成回环，不代替安装版实测）

- `_orchestra_browser_check.py`（隔离网页自检、逐次审批、首帧和交互断言、依赖失效，需 Node、Playwright、Edge 或 Chromium）
- `_orchestra_image_tool_check.py`（原生生图、参考图外发审批、离线请求体与图片历史回退）
- `_orchestra_approvals_check.py`（主管先审方案、宿主分项授权、受限复用与撤销、失败纠偏）、`_orchestra_staff_check.py`（直属增员与归档、临时员工续办、工作区白名单和派工模型备注）

- `_orchestra_forms_check.py`（信息表、登录入口、权限与原任务续办；界面由 `_orchestra_task_ui_check.py` 联跑 `_orchestra_form_ui_check.js`）、`_orchestra_delivery_check.py`（提醒身份、持续待办、回执和跨画布跳转，需 Node）
- `_orchestra_reading_check.py`（阅读范围、版本与 353 轮压缩回放）、`_orchestra_budget_check.py`（发送前预算、并行预留与高消耗纠偏）、`_orchestra_redispatch_check.py`（持续分工与交付纠偏）、`_orchestra_convergence_check.py`（混合批次、复测、派工人数与阶段收敛）
- `_orchestra_p54_check.py`（原生声明复用、协议预算、动态召回、读取分配和命令偏好）
- `_orchestra_p56_check.py`（单任务暂停、在途回执、恢复和取消）、`_orchestra_p57_check.py`（解释器参数、测试目标、验收来源与证据折叠）
- `_orchestra_p58_check.py`（并行派工、同文件写入错峰与分支回执）、`_orchestra_p59_check.py`（500 条模拟计量、配置切换、压缩与归档）
- `_orchestra_p60_check.py`（任务计时、离线间隔、在途暂停与详情页独立走时）
- `_orchestra_p53_check.py`（缓存请求、回退、缺失计量、逐轮归档与旧库升级）、`_orchestra_p55_check.py`（节点分时、重叠运行、暂停和冻结）
- `_orchestra_p52_check.py`（直属回报、并行隔离、重启续办、系统回执、通知去重和长任务书回环）
- `_orchestra_p51_check.py`（前缀缓存稳定顺序与 system 迁移、并行假完成拦截、辅助与自填时限、分支超时待核实、并行状态中文名投影、画布校验报错与 /favicon.ico 204）、`_orchestra_p50_check.py`（上下文诊断补全、每轮分层摘要、办公室讨论真实回放与 200 步压力验收）、`_orchestra_p49_check.py`（多次超限恢复、首尾与报错折叠、统一 Token 折叠门槛与跨模型接替）、`_orchestra_p48_check.py`（L0–L5 六层上下文组装、动态 Token 预算、估算自校正、分段 notes 与统一最终预算）、`_orchestra_p47_check.py`（统一空转检测、动态耗时去噪、新旧工具等价轮询、L0–L4 分级恢复与换模型续办）、`_orchestra_p46_check.py`（协作成果独立管理、`read_subtask_result` 分页读取、完成状态常驻与重复计数保留）
- `_orchestra_p45_check.py`（P45 第一轮 30 项整改与 1 项环境风险回归，含前端跨画布与草稿检查）、`_orchestra_simple_check.py`（精简展示、群发与拖放、策略继承、跨画布草稿 `_orchestra_draft_check.js`），`_orchestra_live_check.py`（真实调度、插话与批量取消），需 Node、Playwright、Edge 或 Chromium
- `_orchestra_registry_check.py`（工具注册、协议及结构化回执）、`_orchestra_queue_check.py`（批次依赖与资源并发）、`_orchestra_tool_recovery_check.py`（错误隔离、替代与操作核实）、`_orchestra_capabilities_check.py`（动态发现和风险审批）
- `_orchestra_team_flow_check.py`（通信去重和完成通知）、`_orchestra_task_ui_check.py`（原任务续办、异常与诊断展示，需 Node、Playwright、Edge 或 Chromium）、`_orchestra_round2_check.py`（P41～44 真实调度、重启续办、授权与幂等）
- `_orchestra_source_tools_check.py`（文件搜索、分段与超大文件读取）、`_orchestra_edit_tools_check.py`（局部编辑、补丁补偿和恢复）、`_orchestra_project_tools_check.py`（命令、项目测试和本地 Git，需 Git）、`_orchestra_program_changes_check.py`（外部变化观察）
- `_orchestra_loop_guard_check.py`（跨轮重复与正常进展）、`_orchestra_telemetry_check.py`（上下文和通信诊断）、`_orchestra_round1_check.py`（P37～40 窗口、证据、缓存与七步回放）
- `_orchestra_recovery_ui_check.py`（混合工具批次、失败续办、暂停和写入审批，需 Git、Node、Playwright、Edge 或 Chromium）
- `_orchestra_p36_check.py`（分级验收、客观证据与局部返工）、`_orchestra_feedback_check.py`（独立复核、授权与验收反馈闭环）
- `_orchestra_p35_check.py`（经验沉淀、技能复用、纠错与权限隔离）、`_orchestra_experience_ui_check.py`（共享记忆内经验管理，需 Node、Playwright、Edge 或 Chromium）
- `_orchestra_p34_check.py`（委派能力匹配、历史降级、主管决策与端到端授权检查）
- `_orchestra_p33_check.py`（文件三方合并、整组回退与失败补偿、真实历史页面，需 Node、Playwright、Edge 或 Chromium）、`_orchestra_handover_check.py`（冲突协调、依赖交接与合并写防重）
- `_orchestra_p32_check.py`（Windows 单实例与托盘、无前端调度、连续工作、暂停与重连保护）
- `_orchestra_p31_check.py`（长期任务阶段计划、清空与重启、跨模型交接和验收）
- `_orchestra_idle_check.py`（P28–30 安全恢复、服务商故障期间上下文保护、空闲压缩、继承与待接收保护）、`_orchestra_p28_check.py`（故障分流、无进展检测和重复执行保护）
- `_orchestra_p27_check.py`（Antigravity 输出、并行受阻重试、依赖隔离与全员上下文清理）
- `_orchestra_p26_check.py`（主管业务审议、逐级上报、统一答复、权限隔离与并行续办）
- `_orchestra_p25_check.py`（P21–25 客户端授权、工具方案、协议回退、MCP 调用、任务归档与增量轮询）
- `_orchestra_p16_check.py`（工作区等级继承、L5 授权、文件预览、旧版本写入冲突、历史回退与交接）、`_orchestra_p17_check.py`（群发、插话、通信生命周期与熔断）、`_orchestra_p18_check.py`（分层记忆、召回、去重与过期）、`_orchestra_p19_check.py`（用量、预算、并发与冷却）、`_orchestra_p20_check.py`（组织诊断、提案审批、版本和分支对照）
- `_orchestra_office_check.py`（排练楼横版建筑剖面、三级缩放、手动建房入驻、分件外观、实时状态与 AI 装修预览应用，需 Node、Playwright、Edge 或 Chromium）, `_orchestra_p14_check.py` (AI工具动态裁剪、Schema增强、DAG依赖编排、参数自愈、幂等防重与主管巡检), `_orchestra_p13_check.py` (任务要求提取、台账核对、自动补办、虚假完成拦截与部分完成状态), `_orchestra_p12_check.py` (前端交互与持续运行，需 Node、Playwright、Edge 或 Chromium，可选 --cycles 3000 --seconds 90), `_orchestra_memory_check.py` (员工双轨记忆、定时更新、自动清空与属性弹窗), `_orchestra_planner_check.py` (AI 自动布线、硬校验、排版与有向连线解析), `_orchestra_canvas_portal_check.py` (画布主题、设置与跨画布外交官拼接), `_orchestra_p5_check.py` (独立成果、并行汇总、重启不重算与时间线), `_orchestra_p6_check.py` (临时会议、工作流分支、跨分支对比与表现评价), `_orchestra_p7_check.py` (动态组织调整与阶段体检), `_orchestra_stability_check.py` (无黑窗、工具自纠、排队等待、批量只读、自动压缩、冷却重置与AI建房), `_orchestra_workflow_check.py` (任务续办、委派、审核、监督、备用配置), `_orchestra_relations_check.py` (布局与连线授权), `_orchestra_agent_check.py` (原生 CLI 审批与隔离目录)
- `_orchestra_check.py` (Orchestra 会话、权限、聊天定时任务与 MCP), `_ai_dialog_check.py` (AI弹窗), `_ai_assist_check.py` (AI 调用/流式预览), `_behavior_check.py` (行为模式/外出), `_comm_delivery_check.py` (分条送达/插话), `_comm_memory_check.py` (记忆系统/归档), `_comm_mode_check.py` (沟通模式/帮助), `_comm_partner_check.py` (主人设/伴侣状态/伴侣弧线), `_comm_realism_check.py` (拟真生活线/回访), `_comm_tools_check.py` (原生工具协议/双端), `_competency_report_check.py` (能力评估/学习报告), `_contract_board_check.py` (合约词条板), `_stage0_trial_check.py` (三科 Stage 0 试学门禁)
- `_english_player_check.py` (英语分句/播放/偏好，需 Bun), `_english_tts_backend_check.py` (英语音色/合成缓存与并发，模拟合成)
- `_coread_check.py` (共读桥接), `_course_check.py` (长期课程), `_devsync_check.py` (设备同步加密与工具), `_devsync_orchestra_check.py`（Orchestra 手机端 /oit/v1/orchestra 加密路由与回环 IPC 联调）, `_knowledge_graph_check.py` (跨章节知识依赖图), `_model_compare_check.py` (模型对照，默认离线，--live 使用当前配置), `_daily_ui_check.py` (日常设置页), `_external_software_check.py` (外部软件/Process Lasso), `_floating_check.py` (悬浮窗工具箱), `_focus_check.py` (焦点设备/确认窗), `_hold_check.py` (合约前置拦截), `_joint_invite_check.py` (联合行动邀请)
- `_joint_valence_check.py` (联合行动效价), `_midi_input_check.py` (实时MIDI录制/评判), `_music_humanize_check.py` (演奏MIDI拟人化), `_music_library_check.py` (内置曲库/门禁), `_music_tools_check.py` (音乐工具/渲染), `_net_guard_check.py` (联网守护与双端规则向量), `_pause_check.py` (专注暂停/倒退)
- `_clothing_design_check.py`（Orchestra 与小屋共享裁片、旧衣柜/礼物兼容与可见衣层投影）
- `_prestart_check.py` (提前启动), `_question_image_check.py` (课程生图模型/配图透传), `_room_check.py` (情景房间/衣柜/包裹), `_room_pov_check.py`（小屋三维简模、环顾与回退，需 Node、Playwright、Edge 或 Chromium）， `_routine_reward_check.py` (日程奖励), `_sound_check.py` (音效设置), `_stats_ui_check.py` (统计页), `_temp_check.py` (临时目录清理), `_ui_check.py` (合约底栏), `_vision_routing_check.py` (视觉阅卷路由/离线评测), `_voice_check.py` (AI语音/音色)

## 架构与硬性约定

- `config.py` 为常量中枢，`settings_manager.py` 将用户设置写回其 globals；`CONTRACT_OVERRIDES` 叠在生效值之上。
- 主要包均已按 mixin/子模块拆分：`app/`（窗口/状态机/调度）、`pages/`（UI，设置页在 `pages/settings_page/`）、`comm/`、`contract/`、`devsync/`、`recorder/`、`ai_assist/`、`net_guard/`、`netproxy/`（`rules.py` `decide()` 判定断网）、`data_manager/`、`prescript/`、`routine/`、`course/`；手机版对应在 `Android version/app/src/main/java/com/obliphur/oit/core/`。按目录和关键词搜索定位，不维护逐文件地图。
- 注意跨天问题（额度、整点记录、睡觉时间等跨零点）。
- 不再提供 i18n / 多语言支持（仅中文，后续无需维护英文文案）；UI 文案不加小字解释，注释与 docstring 用中文（既有 `tr()` 仅保留格式化与主题图标过滤）。
- 设置项按模块分页（顺序同侧边栏，基本设置第一页；选项在上、数值在下）。
- 双端功能实时适配；设备同步每 20s 由母端以焦点设备为准同步。
- 开发者模式仅在 git 开发版存在；发布走 `release.py`。
- 改内置人设须同步 `personas/`、`comm/comm_builtin.py` 和安卓内置文本。
- 下载统一走 `updater.download()` / `updater.download_file()`（安卓走 `service/Updater.kt`）。
- 沟通工具或协议变更须同步桌面、安卓并跑 `_comm_tools_check.py`。
- 临时文件统一走 `tempstore.py`（`%TEMP%\OIT\`）；数据在 `%USERPROFILE%\AppData\LocalLow\Obliphur's Integrated Terminal\`（发布版 `securefile.py` 加密，`continuity.py` 防回滚）。
