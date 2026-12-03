<img src="oit.png" width="96" align="right" alt="OIT">

# Obliphur's Integrated Terminal (OIT)

Windows x64 可在「设置 → 额外功能」安装 Microsoft JDK 17，用于 Android Gradle 构建。

> (并非集成终端...)

[中文](README.md) | [English](README.en.md)

你是否曾认为在网上度过的时间显得太过空虚 却又在事后无法控制地继续随着互联网的浪潮漂流?  
你是否曾发现自己时不时就会因为各种网站分心 因为低效而感到自责与痛苦?  
你是否曾想要改变自己的生活方式 专注非线上活动提升自我?  

这个项目正是为上面的问题而生.你可以根据你的生活习惯 在第一次使用时配置相关设置.
该项目尽可能照顾到新用户对这种模式的不适应 添加了一些功能.

你愿意把你剩余的人生交给我吗?


对了,赞美Claudia...

***

## ⚠️ 警告

- 本项目**包含 AI 生成的代码**,本文亦由 AI 整理.
- 由于iOS的特殊性与封闭性 永远不会适配iOS
- 包含:开机自启、可关闭的跨设备拉起、非联网期间的代理防绕过等强制措施；联网会话期间允许更改代理。
不过 该项目除了AI相关的任何数据传输行为均基于本地局域网 不上传到任何服务器.

---

## 功能

| 页面 | 作用 |
| --- | --- |
| **Timer** | 专注计时,支持暂停并按可设倍率倒退,退到0自动结束并弹窗;暂停时段在统计/日历中记为空闲,其他模块仍视为专注;设备版本不同不影响专注计入;“还在专注吗”提醒只在焦点设备显示;结束后给出建议休息时长|
| **Network** | 申请制联网:冷静期后自动联网,到点断网;另有快速访问与紧急借贷; "📁 文件通道" 在绑定的手机和电脑之间传文件 / 图片 |
| **Rules** | Proxy 模式下的网站 / 应用黑白名单 (被禁用的程序窗口一到前台就关掉),可让 AI 给出建议;bilibili.com 条目可再点开,按 UP 主放行 / 拦截 |
| **Chat** | 和人设 AI 聊天，支持 API；直接在 OIT 使用 Claude Code / Codex / Antigravity CLI 订阅需要单独确认。也可由 Antigravity 桌面版原生 MCP 集成接管聊天并使用桌面账户订阅（接管时其程序和网络连接自动放行）。沟通页支持拍照；数理化子代理可按设置生成只显示最终图片的解答长图。遇到会被睡眠时间突兀打断的重要活动时，角色可自主延后睡眠，并在活动结束后说明需要休息。消息首尾可用 `irony` 表示反话，用户和角色均可使用，标记在聊天框隐藏。沟通支持独立的同意声明：用户勾选表示希望角色依据当前人设实施对应内容，而不只是允许，未勾选项不得使用，并可随时撤回。人设亲密分级明确区分对生理反应的非露骨讨论与身体接触边界。情景房间互动支持左右手独立操作，用户与所有人设是平等实体（可互相做手部 / 目光动作、牵手与束缚，双手状态按实体结算，多项互动可分别填写附加发言），角色会依据共同经历更新彼此的印象；多个角色同时需要回应时按随机顺序逐个行动；可将小屋设为程序启动时的默认页面；自动行动是否每次调用 API、是否对移动作出反应可在设置中选择，房间状态说明始终提供；房间之间靠门连通、只有里侧能反锁，断开的子房间自动清理，音量分正常 / 轻语 / 大声呼喊（仅有附加动作时不可选，喊声隔壁也听得见，会吵到正在看书弹琴的人），叫到名字时无论在哪都会应；服装和衣柜上下文仅在角色与用户同室相遇后注入手机沟通；系统尚未送出的赠衣会记入人设实时记忆，并在送出后自动更新或清除；协商建房和装修使用主模型，地图连接说明会同步进每个人设的实时记忆，装修可修改地形和设施并跳转现有模块；小屋日志按用户在场情况跨房间连续记录。小屋记录区可确认后清空聊天历史。 |
| **阅读（沟通页）** | 可选择自己阅读，或随消息附加 coread 请求，经当前人设同意后共同阅读、聊天和批注；共读按章节保存讨论记忆，之后提到相关书籍时可检索并修订；Windows 提供本地书库，配对的 Android 设备可通过局域网访问；共读选书支持聊天与获取经校验的 Project Gutenberg / Standard Ebooks 全文，古登堡不可用时可改用备用书源 |
| **演奏评判** | Windows 支持导入谱面图片/PDF 及 USB / 蓝牙 MIDI；安卓支持 USB / 蓝牙 MIDI，首次使用时可从额外功能下载演奏资源。独立评判子代理按曲目保留最近五次结果，AI 可自行搜索参考乐谱并比较演奏 |
| **知识库** | 桌面个人知识库的 AI 处理统一由解题子代理负责；两端可在模型设置中选择“解题模型”。技巧正文提案由用户审核 |
| **Hour Log** | 每个整点提示记录上一小时做了什么 |
| **Calendar** | 按日查看学习时长 |
| **Wardrobe** | 用户与人设卧室自带衣柜，支持分部位、分层换装、衣物携带 / 掉落、命名包裹、拆封与赠送；同位置角色可主动转交衣物，掉落物会出现在地点菜单；新人设按角色风格生成默认穿着与备用服装配件，确立亲密关系时也会由对应人设 AI 设计礼服赠予用户；点击小屋角色可查看穿着并用双手整理衣物，用户也可调整 `C/N` 遮盖性；长裤与长裙可配套遮盖脚部的延伸部分 |
| **Room Items** | 房间物品放置与拾取按物品类型共用底层接口；当前只有衣物接入 |
| **Statistics** | 活动, 联网理由, 各程序前台时间的分布, 最近顺利完成的合约与最近的违规记录 |
| **Contract** | 合约: 选词条加难度的限时挑战|
| **Knowledge** | 桌面端以 Obsidian Markdown Vault 管理技巧与概念笔记，支持通用性筛选、思路参考、自动生成导入、引用溯源、探索 / 保守解题模式和待审技巧提案；概念笔记与解题 AI 隔离 |
| **Settings** | 按模块分页的可调参数；额外功能页提供 AI 语音、Obsidian（桌面支持手选安装目录和默认路径识别）、Claude Code / Codex / Antigravity CLI（命令行工具，与普通桌面客户端不同）、Android 构建用 JDK 17、Process Lasso 和音乐工具部署与转换（含钢琴录音转 MIDI） |
| **Reset** | 恢复网络并清理数据 |

在设置 → 沟通 → 人设可以查看当前人设的简介，也可以用 AI 协助创建新人设。Claudia 默认头像在桌面和 Android 使用同一套资源；未修改的内置人设配套文件会随更新升级，缺失或损坏的默认简介在启动时自动补齐。

Claudia 的关系条件结合对话中的契合度与系统根据近期合约、睡眠、专注和闲置记录作出的判定。

更新人设提示词或内容级别规范时，原聊天记录保留，新内容在下一轮对话的上下文中生效。

内置 Claudia 是 20 岁的学生。Claudia、Charlotte 和 Gemina 的对话范例均包含角色的动机与想法。沟通的公共前置提示词在桌面与 Android 保持一致，要求面对极端话题时也保持人设，以符合角色的口吻提供帮助；原生工具调用须严格遵循本轮声明的参数结构。

角色长期生活线与已分享数据的跨周趋势仅在晚间按每日 30% 概率抽样，至多提供一次简短总结提示，避免人设在日常对话中反复汇报进展。

断网有两种方式:**Adapter** 直接禁用网卡;**Proxy** 通过系统代理过滤,不读取系统代理的程序不受其限制.

---

## 安装

在 GitHub 的 [Releases](https://github.com/Obliphur/Obliphur-s-Integrated-Terminal/releases) 里下载最新的 **`setup.exe`** 运行:
它会检查并安装依赖库 (电脑上没有 Python 3.10+ 时从 python.org 下载官方版本), 把 OIT 装到 `C:\Program Files\OIT` (可改),
并注册成系统里的软件 (设置 → 应用 → 已安装的应用), 可选桌面 / 开始菜单快捷方式. 静默安装: `setup.exe /S`. 细节见 `MECHANICS.md` 16.4.
手机版下载同一个发布里的 `OIT.apk`.

## 运行

- Windows 10 / 11,Python 3.10+,仅用标准库 (可选 pywin32)
- 启动时会申请管理员权限(断网需要)
- 不用 setup.exe 时, 下载源码后直接运行:

```bash
python main.py
```

## 更新

每次打开程序时从 GitHub 的最新发布检查更新, 可以在 设置 → 基本设置 里关闭自动检查 / 自动更新. 规则见 `MECHANICS.md` 第 16 节.

本机发布工具 `release.py` 的 Git 检查与发布请求使用独立联网路线, 兼容 OIT 的 Proxy 模式与用户原来的代理.

## Android 版

`Android version/` 是 Android 版 (Kotlin + Jetpack Compose, Android 10 及以上), 用本地 VPN 断网. 构建方法见其中的 `README.md`, 和桌面版的差别见 `MECHANICS.md` 第 14 节.

## 开发

各模块可单独自检,如 `python -m net_guard`, `python settings_manager.py`...

## 许可证

除另有说明外,本项目代码采用 [MIT License](LICENSE).第三方依赖和资源可能适用各自的许可证,请查看随附的许可文件.

共同阅读组件 coread 的上游作者为 meowmana，源码及 MIT 许可保留在 `third_party/coread/`，OIT 集成改动见其中的 `OIT-INTEGRATION.txt`。

### 项目结构

```text
obliphur_terminal/
├─ main.py               入口: 申请管理员权限, 启动界面
├─ app/                   主窗口: 各页面, 计时器, 联网页, 定时检查, 关闭 / 重置
│  ├─ app_base.py           共用的小工具 (提示音文件, 放音频, 疲劳文案)
│  ├─ app_comm.py           沟通 / 分享 / 联合行动 (BreakTimerApp 的 CommMixin)
│  ├─ app_sync.py           设备同步 / 更新 (BreakTimerApp 的 SyncMixin)
│  ├─ app_contract.py       合约的检查 / 开始 / 结束 (ContractMixin)
│  ├─ app_contract_media.py 合约的录像 / 合并发送 / 违规 / 禁网 (ContractMediaMixin)
│  ├─ app_timer.py          计时器状态机 / 专注存档恢复 / 结算 / 每秒 tick (TimerMixin)
│  ├─ app_break.py          休息与结转 / 奖励休息 / 休息后提醒 (BreakMixin)
│  ├─ app_daily.py          睡觉 / 外出与行为模式 / 提前启动 (DailyMixin)
│  ├─ app_net.py            联网页: 额度 / 申请 / 借贷 / 断网检查 (NetMixin)
│  ├─ app_achievements.py   成就的判定 / 同步 / 弹窗 (AchievementsMixin)
│  ├─ app_prescript.py      指令 (Prescript): 抽取 / 计时 / 刻痕 (PrescriptMixin)
│  ├─ app_update.py         开发者模式跟着母端 / 更新中继 (UpdateMixin)
│  ├─ app_settings.py       设置生效 / 冷静期 / 关闭程序 / 日志与徽章 (SettingsMixin)
│  ├─ app_window.py         窗口 / 主题 / 布局 / 重建界面 / 页面切换 (WindowMixin)
│  ├─ app_pages.py          日程跟随 / 闹钟 / 规则弹窗 / 侧边栏 / 计时页 UI (PagesMixin)
│  ├─ app_guard.py          窗口事件与心跳 / 窗口守护 / 自启 / 网卡与应用规则检查 (GuardMixin)
│  ├─ app_misc.py           配置期 / 快捷方式 / 重置页 (MiscMixin)
├─ config.py             默认数值, 主题与字号, 版本号 (APP_VERSION)
├─ tempstore.py          临时文件: 全部放进 %TEMP%\OIT 一个文件夹 (递归清掉一天前没动过的)
├─ themes/               界面主题 (classic / claude / urban_will; 都市之意的字体和预览都在里面)
├─ settings_manager.py   设置项定义, 48 小时冷静期, 配置期
├─ data_manager/         学习时长, 整点记录, 专注时间段, 窗口使用时间 (统计; mixin 在 data_manager/)
├─ daily.py              睡觉时间 (设置 → 日常)
├─ behavior.py           行为模式 / 外出 (可选, 统计与整点记录叠加)
├─ prescript/            指令: 都市之意主题独占的抽取 / 计时 / 存档 (mixin 在 prescript/)
├─ comm/                 沟通: 人设, 聊天记录, 主动消息, 对方的状态 (mixin 在 comm/)
│  ├─ comm_data.py          沟通: 📎 发送的数据 / 对方查询的参考模板
├─ alarm.py              闹钟: 本机闹钟, 铃声, 共时闹钟 (跟随对方的起床时间) 的响铃判断
├─ achievements.py       成就: 条件判定与存档
├─ contract/             合约: 词条, 违反与降级, 休息倍率, 整点记录锁定 (mixin 在 contract/)
├─ net_guard/            联网额度, 申请 / 快速访问 / 借贷, 断网方式切换 (mixin 在 net_guard/)
├─ netproxy/             本地过滤代理 (Proxy 断网方式)
│  ├─ server.py          HTTP / HTTPS 隧道代理, 本机 403 拦截页
│  ├─ browserblock.py    HTTPS 被拦页面转到本机 OIT 提示页
│  ├─ rules.py           黑白名单与判定, 名单改动的冷静期
│  ├─ controller.py      把代理, 名单, 系统代理拼在一起
│  ├─ sysproxy.py        Windows 系统代理的安装 / 还原
│  ├─ procinfo.py        连接 → 发起它的程序
│  ├─ upgate.py          按 UP 主放行 / 拦截: 页面 → UP 主 (哔哩哔哩公开接口)
│  ├─ browserurl.py      读浏览器地址栏 (UI Automation)
│  └─ selftest.py        端到端自检
├─ window_guard.py       任务栏窗口数上限 (专注中提醒), 按前台窗口关程序, 前台程序识别, 窗口藏 / 显示
├─ prestart.py           提前启动 (仅 PC): 藏窗口 / 静音, 休息中直接开始专注时接着上一段
├─ audiomute.py          按进程静音 / 取消静音 (音频会话, 提前启动用)
├─ recorder/            合约的录像 (摄像头 / 屏幕, Windows 自带的 H.264 编码器; 存档 / MF / 合并在 recorder/)
├─ devsync/              设备同步: 发现, 绑定, 加密, 同步, 安装包 / 文件直接传输 (mixin / 工具在 devsync/)
├─ sync_local.py         设备同步 ↔ 本机数据
├─ firewall.py           Windows 防火墙: 放行同步端口
├─ updater.py            从 GitHub 检查 / 安装更新
├─ ai_assist/            AI 名单建议: 服务商, 提示词, 解析 (配置 / 请求 / 搜索在 ai_assist/)
├─ context_collect.py    AI 建议用的本机信息 (已安装应用, 浏览记录里的域名)
├─ i18n/                 中英文界面文字
├─ toast.py              提示 / 确认 / 只能手动关闭的提醒窗
├─ shortcut.py           桌面快捷方式, 开始菜单
├─ uninstall.py / .bat   独立的卸载程序
├─ pages/                各页面的界面
│  ├─ settings_page/     设置 (按模块分页; 表单 / 卡片 / 沟通 / 录像在 settings_page/)
│  ├─ sync_panel.py      设备同步 (设置 → 基本设置)
│  ├─ rules_page.py      规则 (名单)
│  ├─ up_dialog.py       网站条目下的 UP 主名单
│  ├─ file_channel.py    文件通道: 发文件 / 图片给绑定的设备
│  ├─ ai_dialogs.py      AI 建议的对话框
│  ├─ stats_page.py      统计
│  ├─ calendar_page.py   日历
│  ├─ comm_page.py       沟通 (人设聊天)
│  ├─ hour_log_page.py   整点记录
│  ├─ outing_dialog.py   外出的时长窗口
│  ├─ achievements_page.py  成就页 (设置 → 基本设置 → 🏆 成就), 达成提示
│  ├─ contract_page.py   合约页
│  ├─ prescript_page.py  指令页 (都市之意主题独占)
│  ├─ prestart_dialog.py 提前启动的程序清单弹窗
│  └─ widgets.py         共用控件 (滚动区, 开关, 加载页 …)
├─ defaults/             空模板 (名单, AI 配置)
├─ sound_effects.py     事件音效与独立音效设置页（内置 / 自选 / 静音 / 试听）
├─ sounds/               合约警报与内置音效
├─ MECHANICS.md          机制说明的目录 (每节一个文件, 在 docs/mechanics/)
├─ docs/mechanics/       各机制的具体规则与数值 (一节一个文件)
├─ for_developer.md      开发约定
└─ Android version/      Android 版
   └─ app/src/main/java/com/obliphur/oit/
      ├─ OitApp.kt       应用入口, 平台相关的接口实现, 更新 / 发更新给其他设备
      ├─ core/           和平台无关的逻辑 (对应桌面版的同名模块)
      │  ├─ Core.kt      各部分拼在一起: 定时, VPN 计划, 锁定应用
      │  ├─ Settings.kt  设置项与冷静期
      │  ├─ NetGuard.kt  联网额度与申请
      │  ├─ Timer.kt     专注计时器
      │  ├─ Daily.kt     睡觉时间
      │  ├─ Behavior.kt  行为模式 / 外出
      │  ├─ Rules.kt     黑白名单
      │  ├─ DataStore.kt 统计数据
      │  ├─ Achievements.kt 成就
      │  ├─ Contract.kt  合约
      │  ├─ Config.kt    数值, 工具函数
      │  ├─ Store.kt     读写文件
      │  └─ I18n.kt / EnStrings.kt  英文界面
      ├─ service/        前台服务 (Platform.kt), VPN (OitVpnService.kt, Packets.kt),
      │                  锁定应用 (AppLock.kt), 更新 (Updater.kt)
      ├─ sync/           设备同步 (SyncService.kt, SyncCrypto.kt, AndroidLocal.kt)
      ├─ ai/Ai.kt        AI 名单建议
      └─ ui/             各页面 (Jetpack Compose)
```
