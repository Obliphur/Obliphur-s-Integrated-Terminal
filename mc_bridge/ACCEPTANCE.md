# OIT-MCP v0.1 主管接管记录（部分完成，禁止据此发布）

## 工作树与结论

接管基线 main f3501f88，开发期间 main 从 8a751c7a 经 6019658a、aef77adb 推进至 c31fcd9c（本次构建复核时与本地跟踪引用一致）；不回滚他人提交。Windows 11 22631 x64，Python 3.13.14，pywin32 可用。默认标准小屋，自启动与自动下载均关闭。下列测试没有使用或读取私人账号、实例或启动器，也没有真实游戏画面。没有截图、全程录屏、真实 Java PID/存档证据或两小时性能数据。没有生成安装版。**0 PASS / 0 FAIL / 13 BLOCKED** 是对整条实机用例的判定，不表示代码没有缺陷。

- M1 `mc_host.py`、`pages/room_{page,web,mc}.py`：路径 A，按 PID 验证隐藏 HWND、DPI 和父窗，使用主客户区的子窗口和预留控制区；不是已验证的 WebView2 + GLFW 合成。已建立由 OIT 界面线程创建的独立原生裁剪容器，切页只隐藏，结束后在创建线程释放；DPI 上下文不兼容时拒绝挂接。游戏焦点下 Esc、鼠标捕获、菜单遮挡、输入法和滚动位置仍需实机核实。灯光入口操作原小屋预设，不操控游戏世界。
- M2 `mc_bridge/src`：Bootstrap、协议、五个 Mixin、OIT-Void-v1。只编译验证了独立 Java 子集，不含依赖游戏映射的 Managed/Mixin。就绪后非退出阶段传输断开，同 PID、同会话、序号继续递增，最多两次重新握手；不依赖窗口标题。
- M3 `main.py`、`app/app_{settings,misc}.py`、`mc_{process,session,runtime}.py`：主进程入口、退出/重置、互斥、挂起创建与 Job、受限 stdin 和回环、保存确认、异常标记与重启限流。合成通过不证明 GLFW 在退出时能正常刷盘。
- M4 `mc_identity.py`：MSAL、Xbox、XSTS、服务权益/档案、DPAPI 代码。CLIENT_ID 为空、GAME_API_APPROVED 为假，未发现本机 MSAL，故拒绝登录。OIT 维护主体须核对个人 Microsoft 账号公共客户端、localhost 桌面回调、应用用途/权限与 Java 游戏服务审批记录。应提供非敏感登记信息、应用 ID、回调及准入凭证状态，不提供用户令牌或密码。真实登录由测试用户亲自完成。
- M5 `mc_{catalog,resources,download}.py`、`updater.py`、`mc_bridge/lock.py`：制锁工具与校验安装链，不是正式资源锁。未提供审定游戏缓存、正式 remap 桥 JAR 或锁摘要，运行时拒绝执行。已加入 Fabric API 候选坐标及独立 mods 分区，校验嵌套归档条目，启动前复核桥及 API，二者通过同一个 fabric.addMods 参数传入；未纳入 YSM、优化模组或私人整包。
- M6 `pages/settings_page/web_{model,mc}.py`：沟通 → Minecraft → 自启动、场景环境、立即启动、前往额外功能；额外功能 → Minecraft → 登录、切换、注销、资源及折叠诊断。
- M7 `checks/run_all.py`、`AGENTS.md` 登记三项检查，`setup.py` 预览按固定集合补齐 10 个模块，正式打包依赖 Git 跟踪，`mc_bridge/` 开发工程排除。构建复核时已有主干跟踪文件；撤权、取消保护增量及说明仍在工作树，不应把自检预览包当正式构建。

## 可复核证据

本任务原始回执编号用于定位，工作树内检查脚本可独立复跑。命令均从仓库根目录执行，除非另述。

|命令或来源|实际结果|
|---|---|
|`python checks/_mc_native_check.py`|Rb7f650638a6ec1：保存退出条件收紧后复测 20 轮通过，96 DPI，合成子窗 PID 5732，句柄释放。R5df641b3279690：引入独立容器后，真实 Win32 屏外测试子窗 PID 38944，96 DPI，20 轮 360×240 / 800×540，验证两级父子关系、位置 (16,52)、样式、可见性、过期序号、隐藏及两级句柄释放。测试子进程不是游戏。|
|`python checks/_mc_runtime_check.py -v`|Rbe6f5131cd4d2e：13 项 OK（2.724 秒）；新增合成缓存撤权、交互失败与取消保护、启动复核期间取消后不刷新也不创建进程。此前 Rb93a23d735888e：11 项 OK（2.031 秒），包括测试宿主异常退出后 Job 子树回收、外部合成进程存活、可控时钟重启预算。此前 R74358f5bdbbd7e：9 项 OK，含非零退出保留恢复标记、授权替身、默认设置、策略、坐标、互斥与 Job、协议、合成客户端同 PID 重连和保存注销。新增策略恢复单项 R788dbb7c9326fc：临时 RuleStore 下拒绝、取消、等待代理就绪、仅续办一次，未触发登录，规则文件前后一致。|
|`pages/room_mc.py` 视口隔离及 Node 语法检查|R6e156fceaaa9ca：标准小屋不注入视口轮询，重建换代并拒绝旧序号，隐藏清理计时器，两个脚本语法通过；未用真实游戏。|
|`python checks/_mc_resources_check.py`|Raf0a45be11cee1：增量后 7 组 OK，新增合成 API 内嵌项缺失、来源/坐标/必需标志不符拒绝、损坏拒启及仅重取 API 文件。此前 Re333d9ff73285f：7 组 OK，合成制锁到启动参数（含篡改桥组件拒绝及额外模组拒绝）、合成数据、分片续传、取消、策略变化、损坏拒启、仅补坏库、保留标记、解压。|
|`python setup.py --selftest`|R9cfac6daf1c9cb：setup selftest OK；R27f82e1f5f2b2b：预览含 10 模块，开发工程未入包。未运行 setup.exe。|
|`python checks/_room_check.py`、`python checks/_room_pov_check.py`、`python checks/_external_software_check.py`、`python checks/_net_guard_check.py`、`python checks/_course_check.py`|接管期间分别返回 OK，课程 Rf0c330b86c1250。原二维 hide 缺字段回归已修。不是安装版综合回归。|
|`mc_bridge` 下 JDK 17.0.21.1 + 本地 Gson 2.10 编译 Bootstrap、Protocol、VoidSave、ProtocolCheck，运行 `oit.bridge.ProtocolCheck`|R4dc6ac59ec2eb1、R0f7b819db48ea0：编译 0，ProtocolCheck OK，含重连、拒绝无效帧、合成 NBT 检查。|

## JDK 21 增量复核（取代前述旧环境判断）

- Windows 11 x64，隔离 Zulu 21.54.201 / JDK 21.0.13.1，Gson 2.10.1。`javac.exe --release 21` 编译 Bootstrap、Protocol、VoidSave、ProtocolCheck 退出 0（Rb6d41e7c39dfc3），`java.exe` 运行 `oit.bridge.ProtocolCheck` 输出 `ProtocolCheck OK`（R0a036ab3af7757）。不含 Managed 和五个 Mixin。通信工具自检 `_comm_tools_check.py` 通过（R8c587f1c6ae4bc）。
- 原生 `java.exe -cp <Gradle 8.12.1/lib/gradle-launcher-8.12.1.jar> org.gradle.launcher.GradleMain -g <独立缓存绝对目录> -p mc_bridge --no-daemon --max-workers=3 --console=plain check build`。不要在 JDK 位于 build/tools 时执行 clean。Loom 在 MinecraftJarMerger.add 创建目录时由 ZipFS 抛出 ReadOnlyFileSystemException（R34d8863f7f405d，隔离缓存 daemon/8.12.1/daemon-16444.out.log），客户端单包处理也未成功。改用 OIT 临时目录的构建在 native-platform.dll 初始化阶段失败（R9e5d00dca7d344）。
- 最小探针 `mc_bridge/build/ZipCheck.java`（回执 Rd3d67f1a48ca8f）：构建目录及 Loom 缓存内新 ZIP 的 DOS 只读位为 false，但 JDK checkAccess(WRITE) 拒绝，ZipFS 只读；OIT 临时目录直接拒绝创建。未变更 ACL 或系统策略。恢复前置：正常用户态可写、JDK 文件访问检查与 ZIP 写入均可用且支持 Gradle 原生库的独立 Windows 构建目录。完成 check/build 并审核 remapJar 后再制锁，不得使用未映射的开发类启动。

## 08 逐项判定与补验动作

|ID|判定|实际边界；下一次应留证|
|---|---|---|
|A01|BLOCKED|临时空目录默认关闭通过；缺干净 Windows 无 Java/HMCL 的安装版首启、二维和准备入口记录。|
|A02|BLOCKED|仅合成权益、无档案、未登记拒绝与缓存生命周期；交互失败或加密期间取消保留原合成缓存，静默刷新返回 invalid_grant 后移除缓存；缺真实获批账号的取消、刷新、切换、注销和撤权记录。|
|A03|BLOCKED|仅合成传输和修复；缺审定锁并实测网络中断、取消、续传、单文件损坏前后摘要及存档不变。|
|A04|BLOCKED|`app/app_net.py` 接入策略恢复，受限时等待或取消。未新增系统/全局规则；未实现可单独授予并撤销的专注模式域名例外。临时规则判定与恢复测试不等同于真实用户授权及无关站点对照。|
|A05|BLOCKED|合成客户端单 PID；需首页冷启动到真实世界就绪时间、关闭开关后重启对照。|
|A06|BLOCKED|仅验证屏外测试子窗；缺首帧至退出桌面录像、本会话顶层窗口事件和任务栏/Alt+Tab 检查。|
|A07|BLOCKED|无真实游戏；需普通布局方块交互、聊天输入法、抽屉和菜单遮挡录像与截图。|
|A08|BLOCKED|96 DPI 合成几何 20 轮，不是跨屏游戏；需 100/125/150% 跨屏、20 次展开/收起、PID/镜头和展开截图。|
|A09|BLOCKED|无真实世界；需页面重建、托盘和最小化前后 PID 与帧率、CPU/GPU 记录。|
|A10|BLOCKED|关服有独立 14 秒宽限，须同时收到 save_complete 并正常返回 0；合成客户端发回执后以 7 退出时保留 session.pending，未报告已保存。仅合成回执与 NBT；需放置标记、真实刷盘应答、退出进程清单、重进截图。|
|A11|BLOCKED|测试宿主以 23 异常退出，验证两级 Python 子树回收、同级进程存活；模拟五分钟内最多重启两次。缺真实 OIT 异常退出、游戏崩溃及独立 Java 对照。|
|A12|BLOCKED|协议两端分别验证合成重连；阻塞启动校验后取消并释放，状态恢复 off，登录与 _play 均未调用；缺真实启动中关闭、并发、断链及授权过期联调。|
|A13|BLOCKED|离线回归及预览打包通过；缺安装版 2 小时句柄、窗口、内存、帧时间趋势，日志/配置脱敏和学习回归。|

## 协作与交接

仅使用 deepseek（oit:cfga5d628）和 6.3astra-wanchuan-0.08（oit:cfg639f02）。员工-2 交付 M2 工程；员工-1 的 M5 初交存在原生库安装测试失败，M6 未写文件且建议页签不符。主管修复、接入沟通与额外功能并复测。旧批次的文本/父目录报错不能凭现有回执定位到单一文件，未重放。Gradle 批处理不被宿主允许，未以其他解释器转跑。禁止以独立 Java 子集通过替代完整构建。

## 构建与部署条件（不是已执行结果）

1. 固定目标见 `build.gradle`：Minecraft 1.21.1、Java 21、Loader 0.16.10、Intermediary 1.21.1、Yarn 1.21.1+build.3:v2、Loom 1.9.2、Gradle 8.12.1、桥 1.0.0。隔离 JDK 21 与 Gradle 8.12.1 已可用，Loom 已进入合并阶段，传递依赖缓存未证实完整。宿主禁止批处理。先在具备上述 ZIP 写入条件的受支持构建环境中，按 JDK 21 增量复核所列原生入口运行 `check build`（仅完整缓存时加 `--offline`），不改系统 JAVA_HOME。先确认 `mc_bridge/build/libs/oit-bridge-1.0.0.jar` 的映射、refmap、启动钩子和首帧。
2. 维护者在空的独立审计目录提供 `version.json`、`runtime.json`、`fabric.json`、`fabric-sha256.json`（坐标 → 审定 SHA-256，含 `net.fabricmc.fabric-api:fabric-api:0.116.1+1.21.1`，对应 `cache/mods/fabric-api-0.116.1+1.21.1.jar`，不使用私人实例作为来源）、正式桥 jar 和按 `lock.py` 布局的 `cache/`。核对来源/许可及完整依赖后 `python mc_bridge/lock.py <审计目录>`。仅生成 `mc_manifest.candidate.json`，不可用测试数据激活。复核后由维护者将审定文件作为根目录 `mc_manifest.lock.json`，配套同名版本桥 jar，固定 `mc_catalog.LOCK_SHA256`，确保二进制/锁字节不被换行转换。游戏与 Java 不随 OIT 分发。
3. 在获批的测试环境提供 pywin32、MSAL、requests，审核登录组件与可选依赖部署；未实现这些依赖的全新环境一键交付。源代码、锁、桥纳入受控打包后运行 `python setup.py --selftest`，在隔离 Windows 测试环境审核安装包，运行安装版 OIT。开发入口 `python main.py`，不在本机代装、登录或提权。录像须屏蔽账号及通知，不收集启动参数、认证请求或响应。
4. 回退：关闭“自启动”“自动下载所需资源”，场景选“标准小屋”，取消准备；要清除缓存身份则退出登录，真正退出 OIT 并确认受管 PID 消失。备份数据目录 `oit-minecraft/profiles/<档案ID>/saves/OIT-Void-v1` 及偏好；不清理私人实例、原二维存档或既有网络规则。未确认保存时保留 `session.pending` 与原档排查，勿当成写盘成功。
