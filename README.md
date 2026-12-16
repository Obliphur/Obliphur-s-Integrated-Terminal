<img src="oit.png" width="96" align="right" alt="OIT">

# Obliphur's Integrated Terminal (OIT)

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
- 由于 iOS 的特殊性与封闭性,永远不会适配 iOS.
- 包含:开机自启、可关闭的跨设备拉起、非联网期间的代理防绕过等强制措施；联网会话期间允许更改代理.
不过,该项目除了 AI 相关的任何数据传输行为均基于本地局域网,不上传到任何服务器.

---

## 功能

| 模块 / 页面 | 作用 |
| --- | --- |
| **Timer** | 专注计时,支持暂停并按可设倍率倒退(退至 0 自动结束并弹窗);暂停时段在统计 / 日历中记为空闲,其他模块仍视为专注;设备版本不同不影响专注计入;“还在专注吗”提醒只在焦点设备显示;结束后按专注时长给出建议休息时长,支持休息结转、奖励休息与 PC 端提前启动 |
| **Network** | 申请制联网:冷静期后自动联网,到点自动断网;支持快速访问、紧急借贷与按星期调整每日额度倍率;内置「📁 文件通道」在绑定的手机和电脑之间局域网直传文件 / 图片 |
| **Rules** | Proxy 模式下的网站 / 应用黑白名单(禁用程序窗口一到前台即关闭,含浏览器防绕过),可让 AI 结合本机环境给出建议;`bilibili.com` 条目可展开按 UP 主放行 / 拦截 |
| **Chat** | 和人设 AI 聊天(内置 Claudia、Charlotte、Gemina 等,支持独立保存 / 重命名 / 删除多套模型配置并自动拉取模型列表;直连 Claude Code / Codex / Antigravity CLI 订阅需单独确认).支持拍照、数理化长图解答、离线内嵌可视化组件(`oit` 折线 / 柱状图、表格、函数图像、流程图、3D 线框与测验)及首尾 `irony` 反话标记(聊天框隐藏).角色拥有按持续时间与每日波动推演的拟真日程、主动消息与分条送达,遇会被睡眠打断的重要活动时可自主延后睡眠.支持独立同意声明(勾选表示希望角色依人设实施,可随时撤回)、亲密分级边界、双端一致的原生工具调用协议,以及 AI 语音音色克隆 / 设计与消息语音播放(仅空闲或休息时可播放) |
| **Room & Wardrobe** | 独立情景房间(小屋,可设为启动默认页):房间按门连通、仅里侧可反锁,断开的子房间自动清理;支持协商建房与装修(修改地形 / 设施并跳转现有模块)、正常 / 轻语 / 大声呼喊三级音量与跨房间连续日志.用户与所有人设为平等实体,支持左右手独立操作、目光 / 手部动作、牵手与束缚、多项附加发言及多角色随机顺序回应,并依共同经历更新彼此印象.卧室自带衣柜,支持分部位分层换装、`C/N` 遮盖性调整、衣物携带 / 掉落 / 拾取、命名包裹与赠衣(含新人设默认穿搭与亲密关系 AI 礼服设计);服装与衣柜上下文在同室相遇后注入手机沟通 |
| **Course** | 长期课程系统(桌面与 Android 同步适配):内置 **音乐素养**(乐理 / 练耳、演奏与视奏、MIDI 实时判卷与 Stage 0–4 渐进曲目)、**文学素养**(文本细读、原文证据锚点、四维 Rubric 评分与书单推进)、**英语素养**(定级、离线语音听写、词汇精练与去翻译腔写作);另提供按需开启的可选 **高考学科** 模块(数学、物理、语文文言文精读、化学、生物结构化图表大题、新高考英语六大题型),配备统一 AI 授课教师、双轴刷题与过程评估 |
| **阅读 (coread)** | 沟通页支持自主阅读,或附加 `coread` 请求与当前人设共读、聊天和批注;按章节保存讨论记忆并支持后续检索修订;Windows 提供本地书库(配对 Android 可局域网访问),支持校验获取 Project Gutenberg / Standard Ebooks 全文及备用书源 |
| **演奏评判与曲库** | Windows 支持导入谱面图片 / PDF 及 USB / 蓝牙 MIDI,Android 支持 USB / 蓝牙 MIDI(首次使用可从额外功能下载演奏资源);独立评判子代理按曲目保留近五次记录并可检索参考乐谱比对.提供本地乐谱曲库(MuseScore / MusicXML)、钢琴采样回放、拟人化 MIDI 导出与钢琴录音转 MIDI 等工具 |
| **Hour Log** | 每个整点提示记录上一小时做了什么,可选叠加行为模式与外出记录 |
| **Calendar** | 按日查看学习时长与专注分布 |
| **Statistics** | 活动、联网理由、各程序前台时间的分布,近期顺利完成的合约与违规记录 |
| **Contract & Prescript** | **合约**:自由选择词条加难度的限时自律挑战,支持 H.264 摄像头 / 屏幕录像与联合行动;**指令 (Prescript)**:`urban_will` 都市之意主题独占的抽取、计时与刻痕玩法 |
| **Settings** | 按模块分页的可调参数(含 48 小时冷静期、可拖拽重排的侧边栏顺序、多主题、独立事件音效、本地 / 共时闹钟、成就系统与网页悬浮窗工具箱);**额外功能**页提供 AI 语音、Obsidian 目录集成、Claude Code / Codex / Antigravity CLI、Android 构建用 Microsoft JDK 17、Process Lasso 及音乐工具一键部署 |
| **Reset** | 恢复网络设置并清理数据 |

### 补充说明

- **人设与关系**：在「设置 → 沟通 → 人设」可查看人设简介或使用 AI 协助创建新人设。未修改的内置人设配套文件会随更新升级，缺失或损坏的默认简介在启动时自动补齐；支持 `OIT-PERSONA-ENC:1` 加密人设格式。更新人设提示词或内容级别规范后保留原聊天记录，新规则在下一轮对话上下文生效。内置 Claudia 为 20 岁学生，其关系条件结合对话契合度与系统根据近期合约、睡眠、专注和闲置记录作出的判定。
- **提示词与生活线**：Claudia、Charlotte 和 Gemina 的对话范例均包含角色动机与想法。沟通的公共前置提示词在桌面与 Android 保持一致，面对极端话题也保持人设并以角色口吻提供帮助；原生工具调用须严格遵循当轮声明的参数结构。角色长期生活线与已分享数据的跨周趋势仅在晚间按每日 30% 概率抽样，至多提供一次简短总结提示，避免日常对话反复汇报进展。
- **断网方式**：**Adapter** 直接禁用网卡；**Proxy** 通过本地过滤代理控制访问。Proxy 模式在联网会话中交还 Windows 系统代理，在过滤期间按用户原有的 HTTP 代理、代理例外或 PAC 分流转发已放行网站。

---

## 安装

在 GitHub 的 [Releases](https://github.com/Obliphur/Obliphur-s-Integrated-Terminal/releases) 下载最新的 **`setup.exe`** 运行：
它会自动检查并安装依赖环境（未安装 Python 3.10+ 时从 python.org 下载官方版本），将 OIT 安装到 `C:\Program Files\OIT`（可修改），并注册为系统已安装应用（设置 → 应用 → 已安装的应用），可选创建桌面 / 开始菜单快捷方式。静默安装：`setup.exe /S`。

手机版请在同一发布页下载 **`OIT.apk`**。

## 运行

- Windows 10 / 11，Python 3.10+，仅使用标准库（可选 `pywin32`；现代页面采用内置 WebView2 本地离线渲染）
- 启动时会申请管理员权限（断网与防绕过需要）
- 不使用 `setup.exe` 时，下载源码后直接运行：

```bash
python main.py
```

## 更新

每次打开程序时会自动从 GitHub 最新 Release 检查更新，可在「设置 → 基本设置」中关闭自动检查 / 自动更新；已绑定设备之间也支持局域网更新中继。

本机发布工具 `release.py` 的 Git 检查与发布请求使用独立联网路线，兼容 OIT 的 Proxy 模式与用户原有代理。

## Android 版

`Android version/` 为 Android 版源码（Kotlin + Jetpack Compose，要求 Android 10 / API 29 及以上），使用本地 VPN 断网，并与桌面版通过局域网实现双端实时同步。

构建需准备 **JDK 17**（Windows x64 可在桌面版「设置 → 额外功能」直接安装 Microsoft JDK 17）：

```bash
cd "Android version"
./gradlew assembleDebug
./gradlew assembleRelease
./gradlew testDebugUnitTest
```

## 开发与自检

各核心模块支持单独自检（如 `python -m net_guard`、`python settings_manager.py`、`python setup.py --selftest`），`checks/` 目录下提供覆盖沟通、房间、课程、合约、音乐、悬浮窗、语音与 UI 的专项检查脚本：

```bash
python checks/_comm_tools_check.py
python checks/_course_check.py
python checks/_room_check.py
```

## 许可证

除另有说明外，本项目代码采用 [MIT License](LICENSE)。第三方依赖和资源适用各自的许可证，请查看随附的许可文件：

- 共同阅读组件 **coread**：上游作者 meowmana，源码与 MIT 许可保留在 `third_party/coread/`，OIT 集成改动见 `third_party/coread/OIT-INTEGRATION.txt`。
- 离线英语语音合成 **speech.h**：基于 Mattias Gustavsson 整理自 rsynth 的单头文件合成器，保留在 `third_party/speech/`（Public Domain / CC0）。

---

### 项目结构

```text
obliphur_terminal/
├─ main.py                  入口: 申请管理员权限, 启动界面
├─ config.py                常量中枢: 默认数值, 主题与字号, 版本号 (APP_VERSION)
├─ settings_manager.py      设置项定义, 48 小时冷静期, 配置期
├─ app/                     主窗口与状态机拆分 (Mixin)
│  ├─ app_window.py         窗口 / 主题 / 布局 / 页面切换
│  ├─ app_sidebar.py        可拖拽侧边栏排序与最小化停靠区
│  ├─ app_timer.py          计时器状态机 / 专注存档恢复 / 暂停倒退 / 结算
│  ├─ app_break.py          休息与结转 / 奖励休息 / 休息后提醒
│  ├─ app_net.py            联网页: 额度 / 申请 / 借贷 / 断网检查
│  ├─ app_comm.py           沟通 / 分享 / 联合行动
│  ├─ app_contract*.py      合约生命周期、录像合并与违规处理
│  ├─ app_daily.py          睡觉 / 外出与行为模式 / 提前启动
│  ├─ app_prescript.py      指令 (Prescript) 抽取 / 计时 / 刻痕
│  ├─ app_sync.py           设备同步 / 局域网文件与状态同步
│  ├─ app_update.py         更新检查与中继 / 开发者同步
│  ├─ app_guard.py          窗口守护 / 网卡与应用规则检查 / 自启
│  └─ app_pages.py / app_settings.py / app_achievements.py / app_misc.py / app_base.py
├─ comm/                    沟通系统: 人设、记忆、分条送达、房间、衣柜、包裹、共读、生活线、原生工具协议
├─ course/                  长期课程: 音乐 / 文学 / 英语及可选高考全科、评分器、图表渲染与安卓资源导出
├─ routine/                 人设日程引擎: 持续时间推演、每日波动、实时数据生成与日程奖励
├─ personas/                内置人设与情景模板 (Claudia / Charlotte / Gemina / Assistant)
├─ data_manager/            学习时长、整点记录、专注时段、前台窗口统计
├─ contract/                合约词条、违反与降级、休息倍率、整点记录锁定
├─ prescript/               指令系统 (urban_will 主题独占)
├─ net_guard/               联网额度、申请 / 快速访问 / 借贷、断网方式切换
├─ netproxy/                本地过滤代理 (server / rules / controller / sysproxy / procinfo / upgate / browserurl)
├─ recorder/                合约录像 (Windows H.264 摄像头 / 屏幕编码与合并)
├─ devsync/                 局域网设备同步 (发现、绑定、加密、文件与安装包传输)
├─ ai_assist/               AI 服务商配置、请求、搜索与名单建议
├─ visuals/                 沟通与课程共用的离线交互可视化组件 (guide.txt / widgets.css / widgets.js)
├─ visual_widgets.py        离线可视化资源加载入口
├─ ai_voice.py / ai_voice_design.py   AI 语音播放、缓存与音色克隆 / 设计
├─ music_*.py               本地乐谱曲库、MIDI 实时录制、拟人化导出、钢琴采样回放、录音转 MIDI 与演奏比对
├─ coread_service.py / coread_sources.py   共读书库服务与 Project Gutenberg / Standard Ebooks 书源
├─ floating_tools.py        全局快捷键网页悬浮窗工具箱
├─ external_software.py     外部软件集成 (Obsidian / CLI / JDK 17 / Process Lasso)
├─ daily.py / behavior.py / alarm.py / achievements.py / sound_effects.py
├─ window_guard.py / prestart.py / audiomute.py / browserfence.py / bypassguard.py / clockguard.py
├─ securefile.py / continuity.py / srcguard.py / tempstore.py
├─ i18n/                    界面文本格式化与主题图标过滤
├─ themes/                  界面主题 (classic / claude / urban_will)
├─ pages/                   桌面端各页面与本地 WebView2 前端
│  ├─ settings_page/        按模块分页的设置界面 (含额外功能、悬浮窗、沟通、录像)
│  ├─ course_page/ & course_web/   长期课程控制器与本地 Web 前端
│  ├─ comm_page.py / comm_web.py / comm_voice.py   沟通页与语音播放
│  ├─ room_page.py / room_web.py   独立情景房间 (小屋) 页
│  ├─ timer_web.py / hour_log_web.py / unified_shell.py / webview2_host.py
│  └─ rules_page.py / contract_page.py / stats_page.py / calendar_page.py / file_channel.py / ...
├─ third_party/             第三方组件 (coread 共同阅读, speech 离线英语合成)
├─ defaults/ & sounds/      默认模板、内置曲库与提示音效
├─ checks/                  各模块自动化检查脚本 (_*_check.py)
├─ setup.py / release.py / uninstall.py   安装器、发布工具与卸载程序
└─ Android version/         Android 版 (Kotlin + Jetpack Compose)
   └─ app/src/main/java/com/obliphur/oit/
      ├─ OitApp.kt          应用入口、平台实现与更新分发
      ├─ core/              核心逻辑 (Timer / NetGuard / Rules / Comm / Course / Routine / Contract / Voice / Music* / ...)
      ├─ service/           前台服务、本地 VPN (OitVpnService)、应用锁 (AppLock)、录像与更新器
      ├─ sync/              局域网加密设备同步 (SyncService / SyncCrypto / AndroidLocal)
      ├─ ai/                AI 请求与原生工具协议 (Ai.kt / ToolProtocol.kt)
      └─ ui/                Jetpack Compose 页面 (含课程工作区、五线谱 / 钢琴 MIDI 练习、可视化卡片等)
```
