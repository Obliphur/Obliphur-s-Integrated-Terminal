# OIT 受管小屋桥（Windows，IPC v1）

独立 Gradle 工程，不接管个人启动器、`.minecraft`、已有玩家世界或登录流程。只由宿主在**专用、已经校验的实例**中启动；进程工作目录也应为该实例。不得使用 `runClient`、直接启动 KnotClient 或在私人实例装载本模组。

## 依赖与构建

| 项目 | 锁定值 |
| --- | --- |
| JDK / Java 运行时 | 21，Windows x64 |
| Gradle | 预期 8.12.1（未附 wrapper） |
| Fabric Loom | `fabric-loom:1.9.2` |
| Minecraft | `com.mojang:minecraft:1.21.1` |
| Yarn | `net.fabricmc:yarn:1.21.1+build.3:v2` |
| Fabric Loader | `net.fabricmc:fabric-loader:0.16.10` |
| 模组 | `oit_bridge` 1.0.0，仅客户端；桥源码不依赖 Fabric API，受管运行清单另要求 `net.fabricmc.fabric-api:fabric-api:0.116.1+1.21.1`（待审定） |

在上述依赖及其传递依赖已缓存的环境中，于本目录调用本地 `gradle --offline --no-daemon check build`（隔离 JDK 若在 build/tools 下，不要执行 clean）。`check` 包含 `checkProtocol`（合成数据、临时世界及 IPv4 回环，不运行客户端）。需要的是经 `remapJar` 生成的 `build/libs/oit-bridge-1.0.0.jar`，不是开发 jar。构建后应检查其中的 `fabric.mod.json`、`oit-bridge.mixins.json`、`oit-bridge-refmap.json`、入口及五个 Mixin 类。不要把 Loom、Yarn 或开发版映射 jar 装入生产实例。

首轮仅用 JDK 17 验证独立子集。接管后另用隔离 Zulu JDK 21、Gson 2.10.1 编译 Bootstrap、Protocol、VoidSave 和 ProtocolCheck，合成测试通过。Gradle 8.12.1 已进入 Loom，但受当前 Windows 执行环境的 ZipFS 写入限制阻塞，尚无生产 JAR。依赖版本是配置目标，不是兼容性结论。仍需验证映射与注入目标、原版世界解码、真实嵌入及关服保存，详见 ACCEPTANCE.md。

## 启动契约

宿主按 1.21.1 客户端与该 Loader 的生产配置提供原版客户端、版本库（含 Gson、LWJGL 与 Win32 本地库）、`net.fabricmc:intermediary:1.21.1`、Loader 及其启动库（含 ASM 和 Mixin）、受管桥 jar。不要仅提供 Loader jar。原版及第三方依赖均不随工程复制。运行前校验锁文件中的路径、版本、长度和摘要，拒绝其他模组或不受管目录。以下为参数模板，各值作为独立参数传入，不使用 shell：

```text
<javaw.exe> -Djava.library.path=<绝对原生库目录> -Dfabric.addMods=<桥jar绝对路径>;<受管版本目录下已校验的Fabric API jar绝对路径> -cp <完整Windows分号分隔类路径，含同一个桥jar> oit.bridge.Bootstrap --gameDir <绝对实例目录> --assetsDir <绝对assets目录> --assetIndex <索引文件名去掉.json> --version 1.21.1
```

`--version` 可省略；其余三项必填，目录须已存在。桥 jar 只存一份，不能再复制进 `mods`。主类从独占的 stdin 管道读一行 UTF-8 JSON（含 LF 至多 32768 字节）后关闭输入：

```json
{"port":12345,"session":"synthetic-session","secret":"one-time-example","profile":{"name":"Tester","id":"0123456789abcdef0123456789abcdef","accessToken":"dummy-only"}}
```

上例仅为假数据。宿主须先绑定 `127.0.0.1`，每次进程启动生成新的 session 和一次性 secret。不要在命令行、环境变量、配置文件或日志中放入 profile、令牌或 secret。桥不承担登录、刷新或授权验证。`Bootstrap` 在同一 JVM 中以 Java 数组调用 `net.fabricmc.loader.impl.launch.knot.KnotClient.main`，补齐 `--userType msa`、用户名、UUID、令牌、禁多人/聊天及 `--quickPlaySingleplayer OIT-Void-v1`。跨类加载器只传递 JDK 函数接口，IPC 不接收玩家凭据。

## IPC v1

TCP 仅连 `127.0.0.1:<port>`，UTF-8、每条一行、含 LF 最多 4096 字节。两方向分别使用严格递增的正整数 `id`；每条都带 `v:1`、`session`、`id`、`type`。宿主必须校验首条 hello 的 session、secret 和子进程 PID，再核对 HWND 所属 PID 才能操作窗口。协议没有额外的 hello_ack。非法帧、错会话、重复或倒退序号、未知命令均关闭连接，客户端走退出路径。

| 方向 | type | 附加字段及含义 |
| --- | --- | --- |
| 桥 → 宿主 | hello | `secret`、`pid`，仅首帧 |
| 桥 → 宿主 | heartbeat | 发送队列空闲约 2 秒发一次，代表连接，不代表世界已就绪 |
| 桥 → 宿主 | window_ready | `hwnd` 正整数，已设置首帧隐藏，不表示可交互 |
| 宿主 → 桥 | viewport | `visible` 布尔、`width` / `height` 整数 1–16384，隐藏时允许 0 |
| 桥 → 宿主 | viewport_applied | `request_id` 为已消费的下行 id，快速连续调整只处理最新值 |
| 桥 → 宿主 | world_ready | 集成服、玩家、世界已就绪，加载界面已消失 |
| 宿主 → 桥 | save_exit | 停止输入、隐藏、请求客户端正常关服；宿主继续读连接 |
| 桥 → 宿主 | save_complete | 同一受管服的关服阶段执行 flush 且 save 返回成功，shutdown 正常返回 |
| 桥 → 宿主 | error | `message` 为固定错误摘要；异常退出或 EOF 不代表保存成功 |

窗口定位、缩放、显隐由宿主在核对父窗、子窗及 DPI 后执行，桥不自行显示顶层窗口；`viewport_applied` 只确认输入/限帧状态消费，不证明 HWND 几何变更成功。隐藏或失焦时释放键鼠，加载期间后台约 30 FPS，世界就绪后约 10 FPS。禁用 F11 及切换全屏操作。宿主收到终态后仍需等待进程退出，不应以心跳、超时或断连替代保存确认。原版内部吞掉的磁盘错误不能仅靠返回值检出。

## 受管世界与验收边界

首次在 `saves/OIT-Void-v1/` 创建带 `.oit-world` 标记的压缩 NBT 存档（DataVersion 3955）：主世界为仅空气层的 `minecraft:the_void` 超平坦世界，和平、创造、固定正午。首次集成服加载后在出生点下方铺设 11×11 平台并刷盘，成功才写 `.oit-platform`。后续复用原版存档而非重建平台。遇到同名未知目录、标记缺失、空存档等情况拒绝覆盖；仅在不存在时创建专用 `options.txt`。

后续经许可的实机验收应覆盖：首次启动不闪窗、宿主挂接/隐藏/切换焦点、F11、背景帧率、修改平台后 `save_exit` 并重进、异常断链与损坏存档不误报成功。合成测试只验证桥自身行为，不能替代这些验收。
