package com.obliphur.oit.core

import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import org.json.JSONArray
import org.json.JSONObject

data class Toast(val text: String, val kind: String, val long: Boolean)
data class NoticeButton(val label: String, val action: String, val primary: Boolean)

/** 只能手动关闭的提示窗. 关掉 (按任何按钮, 或 ✕ / 划掉通知) 时调用 onClose(按钮的 action, ✕ 是 null). */
class Notice(
    val id: Int, val title: String, val message: String, val buttons: List<NoticeButton>,
    val page: String?, val onClose: (String?) -> Unit, val tag: String = "",
)

/** 平台相关的部分 (Android 实现见 OitApp.kt). */
interface Host {
    fun toast(t: Toast)
    fun noticesChanged()
    fun changed()
    /** 每秒一次的时间推进: 只让按秒显示的界面刷新, 不算状态变化. */
    fun ticked() {}
    /** 按当前状态让 VPN 就位; force=true 是定期复查 (VPN 被关掉了就重新打开). */
    fun applyNet(force: Boolean)
    /** 放出整点提示音, 放完 (最多等 10 秒) 后调用 done. */
    fun playChime(done: () -> Unit)
    /** silent: 本机不是最后有人操作的设备, 只标出待填写, 不出声. */
    fun hourPrompt(slot: LocalDateTime, silent: Boolean)
    /** 当前前台应用的包名; "" 是空白 (桌面 / 系统界面 / 锁屏); null 是不计入 (屏幕关闭或没有权限). */
    fun foregroundApp(): String?
    /** 锁定前台的这个应用 (盖一层"已锁定"并回到桌面); why: blacklist-app / not-whitelisted. 每秒都可能调用. */
    fun lockApp(pkg: String, why: String)
    /** 前台已经不是被锁定的应用了: 撤掉那一层. */
    fun unlockApp()
    /** 永远不锁的应用 (设置, 电话, 权限确认 …); whitelist: 白名单模式下系统自带的应用也不锁. */
    fun lockExempt(pkg: String, whitelist: Boolean): Boolean
    fun openPage(page: String)
    /** 沟通的人设文件夹 （可放 .txt / .md 人设及配套 _templates.json）; null = 放在数据目录里. */
    fun personasDir(): File? = null


    fun scheduleWake(seconds: Double)
    /** 新达成了成就 (界面上的提示由界面读 Core.ach.unseen 画出; 在后台时可以另外发通知). */
    fun achievementsUnlocked(ids: List<String>) {}
    /** 违反合约的警报 (res/raw/target_alarm.ogg). */
    fun playAlarm() {}
    /** 暂停后台正在播放的音频 / 视频 (指令 V 被领取时, MECHANICS 22.2). */
    fun pauseMedia() {}
    /** 完成一条指令的音效 (随机一个指令音效, res/raw/ticktock_type*.mp3). */
    fun playPrescriptSound() {}
    /** 沟通消息送达，宿主按前后台状态显示提醒并播放原有音效。 */
    fun commMessage() {}
    fun playOfflineSound() {}
    /** 休息只剩 1 分钟的提示音: 比沟通提示音更低更轻 (和电脑版 config.ensure_break_chime 同一个音). */
    fun playBreakSoon() {}
    /** 闹钟 (1.0.359): 开始循环响铃 (tone: classic / chime / soft / custom, custom = 系统铃声 Uri, volume 0-100); 停止. */
    fun startAlarmSound(tone: String, custom: String, volume: Int) {}
    fun stopAlarmSound() {}
    /** 在这个时刻 (epoch 毫秒) 安排一个系统闹钟叫醒本程序 (0 = 取消), 熄屏 / 后台也能按时响. */
    fun scheduleAlarm(atMs: Long) {}
}

/** VPN 应该处于的状态 (见 MECHANICS 14.2). */
sealed class VpnPlan {
    /** 不断网 (开发者模式 / 重置中). */
    object None : VpnPlan()
    /** 全部流量进 VPN 后丢弃. keepLan: 局域网地址不进 VPN (设备同步要用). */
    data class BlockAll(val keepLan: Boolean = false) : VpnPlan()
    /** 只接管 DNS: filter=true 时按网站名单拦截域名, 否则全部放行.
     *  blockApps 不为空时 (合约的无言为真, MECHANICS 18.6) 这些应用的网络全部屏蔽: 见 OitVpnService. */
    data class Dns(val filter: Boolean, val rulesVersion: Long, val blockAll: Boolean = false,
                   val blockApps: Set<String> = emptySet(), val blockDomains: Set<String> = emptySet()) : VpnPlan()
}

/** 本周"我累了"只剩最后 30 分钟时弹窗的文字 (MECHANICS 6.5). */
const val TIRED_TEXT = "主管{name}你好.我是Obliphur.\n你的休息时间不够吗?你可能暂时还无法做到长时间专注 导致休息效率低下.\n或者说,你处于低谷期,没有什么精力长时间专注.\n没关系.到设置调整休息时间倍率吧,请不要直接卸载,哪怕RESET也好..."

class Core(val dir: File, val host: Host, val mono: () -> Double) {
    val settings = Settings(File(dir, "app_settings.json"))
    val firstRun = settings.fresh
    /** 闹钟 (1.0.359, MECHANICS 25): 本机的闹钟配置; 共时闹钟的设置在 comm 里 (随设备同步). */
    val alarm = AlarmStore(File(dir, "alarm.json"))
    /** 睡觉时间的两个提示 (MECHANICS 19). */
    val daily = Daily(File(dir, "daily.json"), settings)
    /** 行为模式 / 外出 (MECHANICS 21). */
    val behavior = Behavior(File(dir, "behavior.json"), settings)
    val rules: RuleStore
    val dm: DataStore
    val net: NetGuard
    val timer: TimerEngine
    /** 成就 (MECHANICS 17). */
    val ach: AchievementStore
    /** 合约 (MECHANICS 18). */
    val contract: Contract
    /** 指令 (Prescript, 都市之意主题独占, MECHANICS 22). */
    val prescript: PrescriptEngine
    /** 沟通 (MECHANICS 24). */
    val comm: Comm
    /** 界面当前页 (指令的 V / VI 要看) 和界面是不是在前台 (退到后台相当于电脑版的最小化). */
    @Volatile var currentPage = "timer"
    @Volatile var uiForeground = true
    /** 上次看到的合约 (id): 同步来的开始 / 结束也要让断网方式等跟着变. */
    private var contractSeen: Long? = null
    /** 联合行动: 上一秒用户是不是在休息 (null = 还没看过): 开始 / 结束休息时通知对方. */
    private var jointBreakPrev: Boolean? = null

    /** 联合行动: 用户开始休息时告诉对方这次休息的时间 (和之前损失的生命值一起, 对方可以回应); 休息结束 (走完 / 提前结束) 时
     *  对方在合约结束后同步的休息也跟着结束. 每秒看一次状态, 不用在每个开始 / 结束休息的地方都接线. */
    private fun jointBreakWatch() {
        val on = timer.state == TState.ON_BREAK
        val prev = jointBreakPrev
        jointBreakPrev = on
        if (prev == null || prev == on) return
        // 合约开始前积攒的休息时间 (放在这次休息的最后用) 不算: 告诉对方的只有合约里得到的休息时间
        if (on) comm.jointBreakStarted(maxOf(0.0, timer.breakTotalS - timer.breakPre)) else comm.jointBreakEnded()
    }
    /** 支援短缺: 这次休息已经提醒过的 (还差 3 / 1 分钟). */
    val supplyWarned = mutableSetOf<String>()
    private var setupWasActive: Boolean

    // ---- 设备同步 (MECHANICS 15) ----
    /** 本机最后一次有人操作的时刻 (毫秒). */
    @Volatile var lastOp = System.currentTimeMillis()
    var myId: () -> String = { "" }
    /** 这台设备最近 2 分钟内同步过吗. */
    var peerFresh: (String) -> Boolean = { false }
    /** 本机是不是最后有人操作的设备 (整点 / 沟通 / 休息剩 1 分钟等提示音只在它上面响). */
    var isLatestActive: () -> Boolean = { true }
    /** 绑定了其他设备吗. */
    var hasPeers: () -> Boolean = { false }
    /** 存在真正连得上的在线 PC 端（用于优先将手机发出的沟通消息转交 PC 处理）. */
    var pcOnline: () -> Boolean = { false }
    /** 本机是子端 (开发者模式跟着母端, 自己不能开关). */
    var followsMother: () -> Boolean = { false }
    /** 母端最近 2 分钟内同步过吗. */
    var motherFresh: () -> Boolean = { true }
    /** 此刻离线的设备: (名字, 最后一次有它消息的时刻, 毫秒). */
    var offlineDevices: () -> List<Pair<String, Long>> = { emptyList() }
    /** 绑定的设备里版本和本机不一样的: (名字, 版本, 是否比本机新). */
    var versionMismatch: () -> List<Triple<String, String, Boolean>> = { emptyList() }
    /** 冷静期到了的解除绑定就解除, 并请那台设备清空全部数据 (返回这次解除了的设备的名字, MECHANICS 15.1). */
    var checkUnbind: () -> List<String> = { emptyList() }
    /** 绑定的设备被卸载了 (连续 24 小时拒绝连接, MECHANICS 9.2): 解除和它的绑定, 清掉本机保留的它的数据, 返回名字 (本机自己的数据不动); 参数: 外出中 (不算). */
    var checkGone: (Boolean) -> List<String> = { emptyList() }
    /** 解除绑定的冷静期到了: 清空本机的数据 (OitApp.resetAll). */
    var resetAfterUnbind: (String) -> Unit = {}
    /** 系统时间被改的检测 (ClockGuard, MECHANICS 9.6): OitApp 打开 (enableClockGuard) 之后才有; 单元测试里是 null. */
    var clock: ClockGuard? = null
    /** 警告之后 10 分钟没改回来 / 又改了一次: 清空本机的数据 (参数是用户名, 重置后弹出 "<用户名>,覆水难收."). */
    var clockWipe: (String) -> Unit = {}
    /** 此刻离线的绑定的设备: id → 名字. */
    var offlinePeers: () -> Map<String, String> = { emptyMap() }
    /** 上一次看到的离线设备 (null = 还没看过: 刚打开时已经离线的不响). */
    private var offlineSeen: Set<String>? = null
    /** 本机这次打开程序 (开始同步) 的时刻 (毫秒). */
    var syncStartedMs: () -> Long = { System.currentTimeMillis() }
    /** 合约因为哪台设备离线而失败. */
    private var offlineName = ""
    /** [开始, 结束] (毫秒) 里有绑定的设备离线的时间段. */
    var offlineSpans: (Long, Long) -> List<Pair<Long, Long>> = { _, _ -> emptyList() }
    /** 本机关机的那几段 (15.4): 本机这段的数据不计入专注计时. */
    var selfOffSpans: (Long, Long) -> List<Pair<Long, Long>> = { _, _ -> emptyList() }
    /** 每 5 秒: 记下设备离线的时间段. */
    var trackOffline: () -> Unit = {}
    /** 每秒: 绑定的设备离线了就请它重新启动 OIT (MECHANICS 15.3); 参数: 本机正在外出 (外出期间的设备不算离线). */
    var checkRestart: (Boolean) -> Unit = {}
    /** 母端的开发者模式变了: 马上同步给子端. */
    var devChangedHook: () -> Unit = {}
    /** 绑定的设备里有没有哪台在这个时刻 (毫秒) 之后同步成功过. */
    var syncedSince: (Long) -> Boolean = { false }
    /** 本机这次停下来算不算关机: 收到了关机指令, 或者电量很低 (MECHANICS 15.4). */
    var wentOff: () -> Boolean = { false }
    /** 其他设备从 Adapter 断网回来了: (设备 id, 开始毫秒, 结束毫秒) (MECHANICS 15.5). */
    var popAdapterBack: () -> List<Triple<String, Long, Long>> = { emptyList() }
    /** 其他设备刚从自由学习的外出回来: (设备 id, 开始毫秒, 结束毫秒), 它的记录有优先权 (MECHANICS 21.6). */
    var popAwayPrio: () -> List<Triple<String, Long, Long>> = { emptyList() }
    /** 马上和绑定的设备同步一次 (没有绑定的设备时什么都不做). */
    var syncNow: () -> Unit = {}
    /** 本机 + 绑定的设备 (id, 名字): 共时闹钟选响铃的设备用. */
    var deviceList: () -> List<Pair<String, String>> = { emptyList() }
    /** 设备 id 以这 4 位开头的绑定设备此刻在线吗 (沟通的主端判断). */
    var deviceOnline: (String) -> Boolean = { false }
    /** 本机关机的那段 (MECHANICS 15.4): 记下来, 之后记下的专注里这段记为空闲, 不计入统计. */
    var addSelfOff: (Long, Long) -> Unit = { _, _ -> }
    private var powerAt = -1e9
    private var conflictNotice = -1

    val notices = mutableListOf<Notice>()
    private var nextNoticeId = 1

    private var lastTick = mono()
    private var lastCheck = -1e9
    private var lastAppSample = mono()
    private var appSamples = 0
    private var nextHour = nextHalf(LocalDateTime.now())

    // 违规记录 (MECHANICS 8.1): 最近 15 条合约违规的提示文字 (新的在后); init 里要读, 所以先声明
    private val violationsFile = File(dir, "violations.json")
    private val violations = ArrayList<Pair<String, String>>()      // (时间, 提示文字)

    /** 下一个整点或半点 (半点只在合约的细化规范时响铃, MECHANICS 18.4). */
    private fun nextHalf(now: LocalDateTime): LocalDateTime =
        if (now.minute < 30) now.floorHour().plusMinutes(30) else now.floorHour().plusHours(1)

    init {
        if (firstRun) {
            settings.startSetup()
            // 第一次打开时可以设置行为模式 (这一次立即生效); 之后再改要等 7 天 (MECHANICS 21)
            settings.grantFreeChange("BEHAVIOR_MODE")
        }
        setupWasActive = settings.inSetup()
        rules = RuleStore(File(dir, "net_rules.json")).also {
            it.instant = { settings.changesInstant() }
            it.presetKeys = {
                val staged = settings.pending["FILTER_MODE"]?.value as? String
                val cur = RuleKeys.forMode(settings.str("FILTER_MODE"))
                if (staged == null || staged == settings.str("FILTER_MODE")) emptySet()
                else RuleKeys.forMode(staged).toList().toSet() - cur.toList().toSet()
            }
        }
        dm = DataStore(dir, { settings.num("FILL_WINDOW") }, { settings.str("AUTO_TEXT") })
        dm.extraStudy = { day -> behavior.studyHours(LocalDate.parse(day)) }
        dm.extraDays = { behavior.days() }
        dm.extraFocus = { day -> behavior.focusSegments(day) }
        dm.hourAutoText = { hour -> behavior.hourAutoText(hour) }
        dm.hourEnabled = settings.bool("HOUR_LOG_ENABLED")
        dm.finalizeHours()
        net = NetGuard(dir, settings)
        net.quotaFactor = { day -> behavior.quotaFactor(day) }
        net.cooldownFactor = { at -> behavior.cooldownFactor(at) }
        timer = TimerEngine(this, dir, mono)
        dm.sleepLive = { timer.sleepSince }          // 睡眠期间的小时自动记成"睡眠"
        // 没有存档时 (新安装 / 旧版本升级上来) 估计第一次启动的时刻
        ach = AchievementStore(File(dir, "achievements.json")) {
            AchievementStore.guessFirstLaunch(dir, settings.setupUntil, dm.study.keys + dm.hourDays.keys)
        }
        ach.blocked = { dm.resetting }
        contract = Contract(File(dir, "contract.json"))
        contract.blocked = { dm.resetting }
        prescript = PrescriptEngine(
            File(dir, "prescript.json"),
            stateFn = { when (timer.state) { TState.RUNNING -> "focus"; TState.ON_BREAK -> "break"; else -> "idle" } },
            todayHoursFn = { todayHoursLive() },
            contractsFn = { contract.history.toList() },
            pageFn = { currentPage },
            minimizedFn = { !uiForeground },
            grantRestFn = { seconds, code ->
                logNotice("PRESCRIPT +${seconds}s $code".trimEnd())
                timer.grantRest(seconds)
            },
            blockedFn = { dm.resetting },
            devFn = { settings.devMode },
            pauseMediaFn = { host.pauseMedia() },
            onComplete = { if (settings.str("THEME") == "urban_will") host.playPrescriptSound() },
            contractActiveFn = { contract.active },
            remainingRestFn = {
                if (timer.state == TState.ON_BREAK) timer.countdown else timer.breakCarry.toDouble()
            },
            onChange = { changed() },
            peersOnPageFn = { com.obliphur.oit.OitApp.instance.sync?.peerFlag("prescript") ?: false },
            pageEventFn = { on -> prescriptPageEvent(on) },
            windowsFn = { kind ->
                // 设置 → 日常 里填的提升时段; 写错了就用默认
                Cfg.parseWindows(settings.str("PRESCRIPT_WIN_$kind")) ?: Cfg.defaultWindows(kind)
            },
            hourLogFn = {
                // 今天的整点记录, 一行一小时; 没启用整点记录就是空白 (指令 X 的输入框第一段)
                if (!dm.hourEnabled) "" else {
                    val day = LocalDate.now().key()
                    (0..23).mapNotNull { h -> dm.hourText(day, h).takeIf { it.isNotEmpty() }?.let { "%02d:00  %s".format(h, it) } }
                        .joinToString("\n")
                }
            },
            focusLogFn = {
                // 今天每一段专注的时间段, 一行一段 (还在进行的一段写到此刻); 指令 X 的输入框第二段
                val now = LocalDateTime.now()
                val study = dm.dayIntervals(now.toLocalDate(), timer.calendarLive(), now).filter { it.first == "study" }
                CommData.intervalLines(study, now, liveWord = "").joinToString("\n")
            },
        )
        loadViolations()
        comm = Comm(dir, host.personasDir() ?: File(dir, "personas"))
        comm.snapshot = { commSnapshot() }
        comm.fog = { contract.fog() }
        comm.infoFn = { tag -> commInfo(tag) }
        comm.shareFn = { page -> commShare(page) }            // share data (MECHANICS 24.12): 某一页上用户和对方的数据
        comm.onShareOpen = { host.openPage("timer") }          // 用户接受了对方的 share data 邀请: 跳到计时器页
        comm.focusDevice = { isLatestActive() }
        comm.onShareNotice = { comm.queueFocusNotice(it) }          // 对方拒绝 / 没回复用户的 share data 请求
        comm.device = { myId() }
        comm.leader = { commLeader() }
        comm.pcOnline = { pcOnline() }
        comm.onSync = { syncNow() }
        comm.onChanged = { changed() }                   // 沟通的状态变化也要让根界面 (未读、角标) 刷新
        comm.devices = { deviceList() }
        // 沟通只能在休息 / 空闲时用 (专注 / 睡眠 / 外出中不能用); 合约的"无言为真" (社交软件和与 AI 聊天的软件禁止联网) 生效期间也不能用
        comm.blocked = { commBlocked() }
        comm.cutExempt = { settings.devMode }                 // 开发者模式: 不受对方 [cut off] 限制
        comm.aiBlocked = { commAiBlocked() }
        comm.stateFn = { commState() }
        comm.breakEndFn = { if (timer.state == TState.ON_BREAK) java.time.LocalDateTime.now().plusNanos((timer.countdown * 1e9).toLong()) else null }
        comm.userDayFn = { day ->                                   // 人设里的 [condition] 判定用: 某一天用户的 (专注秒, 空闲秒)
            val now = java.time.LocalDateTime.now()
            val k = dm.dayKinds(day, if (day == now.toLocalDate()) timer.calendarLive() else null, now, false)
            (k["study"] ?: 0.0) to (k["idle"] ?: 0.0)
        }
        comm.userObjectiveFn = { now -> objectiveConditionFacts(now) }
        comm.contractHistoryFn = { contract.history.toList() }
        comm.hardBlock = { contract.has("silent") && !settings.devMode }
        comm.inForeground = { uiForeground }
        comm.shouldPing = { !comm.isViewingNow() && isLatestActive() }
        comm.onProactive = { host.commMessage() }
        comm.onJointDue = { j -> jointDue(j) }
        comm.contractFn = { contract.active }                       // 日程跟随: 合约期间自动关闭
        comm.onSf = { kind, text -> sfAsk(kind, text) }
        comm.dataFn = { sel ->
            if (contract.fog()) "" else CommData.build(sel, this) { pkg ->
                runCatching { com.obliphur.oit.service.appLabel(com.obliphur.oit.OitApp.instance, pkg) }.getOrDefault(pkg)
            }
        }
    }

    private fun objectiveConditionFacts(now: LocalDateTime): Map<String, Double?> {
        val firstDay = now.toLocalDate().minusDays(29)
        val records = dm.focusRecords()
        val live = timer.calendarLive()
        val sleepSpans = records.filter { it.kind == "sleep" }.map { it.start to it.end }.toMutableList()
        if (live?.first == "sleep" && live.second.isBefore(now)) sleepSpans.add(live.second to now)
        val mergedSleep = mutableListOf<Pair<LocalDateTime, LocalDateTime>>()
        for ((start, end) in sleepSpans.sortedBy { it.first }) {
            val last = mergedSleep.lastOrNull()
            if (last != null && !start.isAfter(last.second)) mergedSleep[mergedSleep.lastIndex] = last.first to maxOf(last.second, end)
            else mergedSleep.add(start to end)
        }
        val dailySleep = (0 until 30).mapNotNull { offset ->
            val start = firstDay.plusDays(offset.toLong()).atStartOfDay()
            val end = minOf(start.plusDays(1), now)
            val spans = mergedSleep.mapNotNull { (a, b) ->
                val lo = maxOf(a, start)
                val hi = minOf(b, end)
                if (hi.isAfter(lo)) lo to hi else null
            }
            if (spans.isEmpty()) null else spans.sumOf { secondsBetween(it.first, it.second) } / 3600.0
        }
        val sleepRange = if (dailySleep.size == 30) (dailySleep.maxOrNull() ?: 0.0) - (dailySleep.minOrNull() ?: 0.0) else null
        if (sleepRange == null) return mapOf("sleep_range" to null, "short_focus" to null, "idle_days" to null)

        val idleByFocus = records.filter { it.kind == "idle" && !it.pause }.groupBy { it.focus }
        var shortFocus = 0
        val studies = records.filter { it.kind == "study" && !it.end.toLocalDate().isBefore(firstDay) && !it.end.isAfter(now) }
            .groupBy { it.start }.values.map { group -> group.maxBy { it.end } }
        for (session in studies) {
            val end = session.end
            if (!end.isAfter(session.start)) continue
            val holes = idleByFocus[session.start.withNano(0).format(Fmt.TS)].orEmpty()
                .mapNotNull { hole ->
                    val lo = maxOf(session.start, hole.start)
                    val hi = minOf(end, hole.end)
                    if (hi.isAfter(lo)) lo to hi else null
                }.sortedBy { it.first }
            var removed = 0.0
            var cursor: LocalDateTime? = null
            for ((a, b) in holes) {
                val lo = cursor?.let { maxOf(it, a) } ?: a
                if (b.isAfter(lo)) removed += secondsBetween(lo, b)
                if (cursor == null || b.isAfter(cursor)) cursor = b
            }
            val effective = secondsBetween(session.start, end) - removed
            if (effective > 0 && effective < 40 * 60) shortFocus++
        }

        var idleDays = 0
        val autoValue = I18n.autoNamesIn(dm.autoValue)
        for (offset in 0 until 30) {
            val day = firstDay.plusDays(offset.toLong())
            val dayStart = day.atStartOfDay()
            val dayEnd = minOf(dayStart.plusDays(1), now)
            if (!dayEnd.isAfter(dayStart)) continue
            val active = dm.dayIntervals(day, if (day == now.toLocalDate()) live else null, now)
                .map { it.second to it.third }.toMutableList()
            val dateKey = day.toString()
            val hours = dm.hourDays[dateKey].orEmpty()
            val halves = dm.hourHalves[dateKey].orEmpty()
            for (hour in 0..23) {
                val pair = halves[hour.toString()]
                if (pair != null && pair.size >= 2) {
                    for (index in 0..1) {
                        val text = pair[index]
                        if (text.isBlank() || I18n.autoNamesIn(text) == autoValue) continue
                        val start = dayStart.plusHours(hour.toLong()).plusMinutes(index * 30L)
                        val end = minOf(start.plusMinutes(30), dayEnd)
                        if (end.isAfter(start)) active.add(start to end)
                    }
                } else {
                    val text = hours[hour.toString()].orEmpty()
                    if (text.isBlank() || I18n.autoNamesIn(text) == autoValue) continue
                    val start = dayStart.plusHours(hour.toLong())
                    val end = minOf(start.plusHours(1), dayEnd)
                    if (end.isAfter(start)) active.add(start to end)
                }
            }
            val merged = mutableListOf<Pair<LocalDateTime, LocalDateTime>>()
            for ((start, end) in active.sortedBy { it.first }) {
                val lo = maxOf(start, dayStart)
                val hi = minOf(end, dayEnd)
                if (!hi.isAfter(lo)) continue
                val last = merged.lastOrNull()
                if (last != null && !lo.isAfter(last.second)) merged[merged.lastIndex] = last.first to maxOf(last.second, hi)
                else merged.add(lo to hi)
            }
            var cursor = dayStart
            var longGap = false
            for ((start, end) in merged) {
                if (secondsBetween(cursor, start) >= 4 * 3600) { longGap = true; break }
                if (end.isAfter(cursor)) cursor = end
            }
            if (!longGap && secondsBetween(cursor, dayEnd) >= 4 * 3600) longGap = true
            if (longGap) idleDays++
        }
        return mapOf("sleep_range" to sleepRange, "short_focus" to shortFocus.toDouble(), "idle_days" to idleDays.toDouble())
    }

    private val shareSel = mapOf(
        "timer" to CommSel(today = listOf("timer")), "log" to CommSel(today = listOf("log")),
        "cal" to CommSel(cal = listOf("study", "break", "idle", "sleep")),
        "stats" to CommSel(stats = listOf("log", "net", "window", "focus", "contracts")))
    private val shareTags = mapOf("timer" to "timer", "log" to "log", "cal" to "calendar", "stats" to "stats")

    /** share data: 这一页上 (页面名, 用户的数据, 对方的数据). 黑雾中用户的数据不给; 对方没有日程文件就没有自己的数据. */
    private fun commShare(page: String): Triple<String, String, String> {
        val name = Comm.SHARE_PAGE_NAMES[page] ?: page
        val sel = shareSel[page] ?: return Triple(name, "", "")
        val mine = comm.dataFn(sel).ifEmpty { if (contract.fog()) CommData.FOG_TEXT else "" }
        val ai = comm.routineInfo(shareTags.getValue(page))
        return Triple(name, mine, ai)
    }

    /** 计时器现在的状态: sleep / focus / break / out / idle. 沟通只在 break / idle 时能用:
     *  外出期间只要计时器在休息就是 break (能用), 外出而没在休息才是 out (不能用). */
    private fun commState(): String = when {
        timer.sleepSince != null -> "sleep"
        timer.state == TState.RUNNING -> "focus"
        timer.state == TState.ON_BREAK -> "break"
        behavior.active() != null -> "out"
        else -> "idle"
    }

    /** 现在不能用沟通的原因 ("" = 可以). */
    private fun commBlocked(): String {
        if (settings.devMode) return ""                  // 开发者模式: 沟通总是开放
        if (contract.has("silent")) return tr("无言为真生效中, 无法使用沟通")
        val st = commState()
        if (st == "focus" && comm.isBuiltinAssistantUnmodified()) return ""   // 特例: 没改过提示词的内置 Assistant
        return when (st) {
            "focus" -> tr("专注中不能使用沟通")
            "sleep" -> tr("睡眠中不能使用沟通")
            "out" -> tr("外出中不能使用沟通")
            "idle" -> if (comm.idleOver()) tr("今天空闲时间里能用沟通的 30 分钟已经用完了 (休息时不限)") else ""
            else -> ""
        }
    }

    /** 当前 AI 服务商 Base URL 的主机 (聊天 / 名单建议要用): VPN 的 DNS 过滤不拦它. 5 秒异步缓存，避免在 VPN 线程中同步读盘解密. */
    fun apiHosts(): Set<String> {
        val now = System.currentTimeMillis()
        if (now - apiHostsAt >= 5000 && apiHostsRefreshing.compareAndSet(false, true)) {
            val isMain = runCatching { android.os.Looper.myLooper() == android.os.Looper.getMainLooper() }.getOrDefault(false)
            val isVpn = Thread.currentThread().name == "oit-vpn"
            val refresh = {
                try {
                    val cfg = comm.aiConfig()
                    val profs = cfg.order.mapNotNull { cfg.profiles[it] }
                    val bases = profs.map { it.baseUrl } + if (comm.voice.enabled)
                        comm.voice.profiles().map { it.optString("url") } + Voice.MODEL_DOC else emptyList()
                    val hosts = bases.mapNotNull { runCatching { java.net.URI(it).host }.getOrNull()?.lowercase() }
                        .filter { it.isNotEmpty() }.toSet()
                    apiHostsCache = if (comm.netActive() && profs.any { com.obliphur.oit.ai.Ai.webLocal(it) })
                        hosts + com.obliphur.oit.ai.Ai.SEARCH_HOSTS else hosts
                    apiHostsAt = System.currentTimeMillis()
                } catch (_: Exception) {
                } finally {
                    apiHostsRefreshing.set(false)
                }
            }
            if ((isVpn || isMain) && apiHostsAt > 0L) {
                Thread(refresh, "oit-api-hosts").apply { isDaemon = true; start() }
            } else {
                refresh()
            }
        }
        return apiHostsCache
    }
    @Volatile private var apiHostsCache: Set<String> = emptySet()
    @Volatile private var apiHostsAt = 0L
    private val apiHostsRefreshing = java.util.concurrent.atomic.AtomicBoolean(false)

    /** 确认保留人设修改或还原文件。 */
    private fun showPersonaChange(change: PersonaChange) {
        var msg = tr("保留人设修改？新内容将在下一轮对话生效。")
        if (comm.personaTitle(change.name).substringBefore('_').equals("claudia", ignoreCase = true)) {
            msg = tr("主管{name},我希望你尊重对方的人格.", "name" to username) + "\n" + msg
        }
        notice(tr("人设文件被修改"), msg,
            listOf(NoticeButton(tr("还原文件"), "restore", true), NoticeButton(tr("确定"), "ok", false)),
            tag = "persona") { action ->
            if (action == "restore") comm.resolvePersonaChange(change.name, false)
            else comm.resolvePersonaChange(change.name, true)
        }
    }

    // ---- 日程跟随 (1.0.406, MECHANICS 24.17): 对方的状态变了 → 弹窗问用户要不要跟着变 ----
    private var sfNotice = -1

    /** 对方的状态变了 (Comm.sfTick 在主端调用): 问用户跟不跟随; 上一个还没回答的提示换成这个. */
    private fun sfAsk(kind: String, text: String) {
        if (sfNotice >= 0 && noticeOpen(sfNotice)) dismissNotice(sfNotice)
        sfNotice = notice(tr("📅  日程跟随"), text,
            listOf(NoticeButton(tr("不用"), "no", false), NoticeButton(tr("跟随"), "yes", true)), tag = "follow") { act ->
            sfNotice = -1
            if (act == "yes") sfFollow(kind)
        }
    }

    /** 用户点了"跟随": 把计时器带到和对方一样的状态 (等于按对应的按钮; 合约 / 外出中不能跟随). */
    private fun sfFollow(kind: String) {
        if (contract.active) { toast(tr("合约中不能跟随."), "warn"); return }
        if (behavior.active() != null) { toast(tr("外出中不能跟随."), "warn"); return }
        if (timer.sleepSince != null && kind != "sleep") timer.wake()
        when (kind) {
            "focus" -> if (timer.state != TState.RUNNING) timer.onAction()               // 空闲 → 开始专注; 休息中 → 暂停休息并马上开始专注
            "rest" -> when (timer.state) {
                TState.RUNNING -> timer.onAction()                                       // 结束专注, 直接进入休息
                TState.IDLE -> timer.onBreakButton()                                     // 用积攒的休息时间开始休息 (没有积攒的会提示)
                else -> {}
            }
            "sleep" -> if (timer.sleepSince == null) {
                if (timer.state == TState.RUNNING) timer.onAction()
                if (timer.state == TState.ON_BREAK) timer.endBreakEarly()
                val why = if (timer.state == TState.IDLE) timer.startSleep() else tr("请先结束专注 / 休息再睡眠.")
                if (why.isNotEmpty()) toast(why, "warn")
            }
            else -> {                                                                    // 空闲: 结束专注 / 休息
                if (timer.state == TState.RUNNING) timer.onAction()
                if (timer.state == TState.ON_BREAK) timer.endBreakEarly()
            }
        }
        changed()
    }

    /** 对方现在不能主动发消息的原因 ("" = 可以). 用户专注 / 睡眠时对方仍可以发 (消息先藏起来, 回到休息 / 空闲再通知);
     *  外出 / 无言为真 / 空闲额度用完时不会尝试发消息. */
    private fun commAiBlocked(): String {
        if (settings.devMode) return ""                  // 开发者模式: 沟通总是开放
        if (contract.has("silent")) return tr("无言为真生效中, 无法使用沟通")
        val st = commState()
        return when (st) {
            "out" -> tr("外出中不能使用沟通")
            "idle" -> if (comm.idleOver()) tr("今天空闲时间里能用沟通的 30 分钟已经用完了 (休息时不限)") else ""
            else -> ""                                              // focus / sleep: 仍可发, 只是不通知
        }
    }

    /** 发给对方的计时器状态; 黑雾中不给 (免得对方把看不到的数字说出来). */
    private fun commSnapshot(): CommSnap? {
        if (contract.fog()) return null
        val st = commState()
        val total = todayHoursLive() * 60.0
        if (timer.state == TState.RUNNING)
            return CommSnap(st, focusTotalMin = total, focusCurMin = contract.focusMinutes(timer.startWall, timer.wallElapsed))
        val bs = timer.breakStartWall
        if (timer.state == TState.ON_BREAK && bs != null) {
            val left = timer.countdown
            return CommSnap(st, restLeftMin = left / 60.0, focusTotalMin = total, breakStart = bs,
                breakTotalS = secondsBetween(bs, LocalDateTime.now()) + left)
        }
        return CommSnap(st, focusTotalMin = total)
    }

    /** 对方查询的模块 ([refuse to reply][模块名]): 数据内容和格式和 📎 附件差不多 (24.2.1). 黑雾中除了"重置"都不给. */
    /** 今天的整点记录, 一行一小时 (📎 整点记录(今天); 对方查询 [log] 得到的也是这个). */
    fun commLogText(): String {
        val day = LocalDate.now().key()
        return CommData.hourText((0..23).mapNotNull { h -> dm.hourText(day, h).takeIf { it.isNotEmpty() }?.let { "%02d:00 %s".format(h, it) } }, dm.hourEnabled)
    }

    /** 计时器: 目前状态, 剩余休息时间, 今日总专注时长, 目前这轮专注时长 (📎 专注计时(今天); 对方查询 [timer] 得到的也是这个). */
    // ---- 联合行动 (MECHANICS 24.9): 沟通页 🤝 → 合约页选词条 → 点"确定选择" → 回到沟通页输入开始时间 → 随下一条消息发给对方 ----
    /** 正在合约页选词条: 开始行动的按钮换成"确定选择" (去别的页面 = 取消). */
    @Volatile var jointPick = false
    /** 选好了词条, 等沟通页让用户输入开始时间. */
    @Volatile var jointAsk: List<String>? = null

    /** 沟通页的 🤝: 界面移到合约页, 让用户选词条. */
    fun jointPickStart() {
        var why = comm.jointBlock().ifEmpty { comm.problem(true) }
        if (why.isEmpty() && contract.active) why = "合约进行中, 不能发起联合行动"
        if (why.isEmpty() && contract.fog()) why = "黑雾中无法发送"
        if (why.isNotEmpty()) { toast(tr(why), "warn"); return }
        jointPick = true
        changed()
        host.openPage("contract")
        toast(tr("联合行动: 选好词条后, 点右下角的「确定选择」."))
    }

    fun jointPickCancel() { if (jointPick) { jointPick = false; changed() } }

    /** 合约页点了"确定选择": 回到沟通页, 让用户输入开始时间. */
    fun jointPickDone(terms: Collection<String>) {
        jointPick = false
        jointAsk = terms.toList()
        changed()
        host.openPage("comm")
    }

    // ---- 对方 (AI) 发起的联合行动 (MECHANICS 24.9.3): 邀请到了 → 界面跳到合约页, 词条换成对方选的, 右下角是 拒绝 / 接受 ----
    /** 已经跳到合约页的那个邀请的编号. */
    private var invId = ""
    /** 邀请把合约页的词条换成对方选的之前, 用户自己选的词条 (拒绝 / 错过后换回去). */
    private var invPrev: List<String> = emptyList()

    /** 合约页用: 等用户回复的邀请的说明 (右下角上方); null = 没有邀请. */
    fun jointInviteHint(): String? {
        val j = comm.jointInvite() ?: return null
        val a = parseIso(j.start)
        val b = parseIso(j.end)
        val span = if (a == null || b == null) "" else
            (if (a.toLocalDate() == LocalDate.now()) a.format(Fmt.HM) else a.format(Fmt.MDHM)) + " - " + b.format(Fmt.HM)
        return tr("🤝  {name} 邀请你一起行动 {span}", "name" to comm.jointPartner(), "span" to span).trim()
    }

    /** 每秒看一次: 对方发起了联合行动 → 跳到合约页, 词条换成对方选的 (用户原来选的先记着). 拒绝 / 错过 / 聊天被清空以后换回原来的,
     *  接受了就留着 (到约定的开始时间在这里点开始行动). 邀请到的时候应用不在前台 / 合约中 / 指令页 / 沟通不能用: 先不跳, 能跳了再跳. */
    private fun jointInviteWatch() {
        val inv = comm.jointInvite()
        if (inv != null && inv.id != invId) {
            if (!isLatestActive()) return
            if (!uiForeground || contract.active || currentPage == "prescript" || commBlocked().isNotEmpty()) return
            if (invId.isEmpty()) invPrev = if (contract.draft == inv.terms) emptyList() else contract.draft
            invId = inv.id
            jointPick = false                          // 正在为自己发起的联合行动选词条: 取消
            contract.setDraft(inv.terms)
            host.openPage("contract")
            toast(tr("{name} 邀请你一起行动: 词条已换成对方所选的, 在右下角选择「拒绝」或「接受」.", "name" to comm.jointPartner()), "info", true)
            changed()
        } else if (inv == null && invId.isNotEmpty()) {
            invId = ""
            val prev = invPrev
            invPrev = emptyList()
            if (comm.jointState() != "yes" && !contract.active) contract.setDraft(prev)      // 拒绝 / 错过 / 作废: 换回原来选的词条
            changed()
        }
    }

    /** 合约页右下角点了 拒绝 / 接受. */
    fun jointInviteRespond(accept: Boolean) {
        val why = comm.jointRespond(accept)
        if (why.isNotEmpty()) toast(tr(why), "warn")
        else toast(if (accept) tr("已接受联合行动: 到约定的开始时间, 在这里点「开始行动」.") else tr("已拒绝联合行动."))
        runCatching { jointInviteWatch() }
        changed()
    }

    /** 联合行动约定的开始时间到了 (对方已经接受): 把约定的词条放进合约页, 提示用户开始行动. */
    private fun jointDue(j: Joint) {
        if (!isLatestActive()) return
        if (!contract.active) { contract.setDraft(j.terms); changed() }
        notice(tr("🤝  联合行动"), tr("约定的开始时间到了: 在合约页点「开始行动」(词条已经选好), {name} 会和你同步专注 / 休息.", "name" to comm.aiName()),
            listOf(NoticeButton(tr("知道了"), "ok", true)), page = "contract")
    }

    fun commTimerText(): String {
        val now = LocalDateTime.now()
        val intervals = runCatching { dm.dayIntervals(now.toLocalDate(), timer.calendarLive(), now) }.getOrDefault(emptyList())
        return CommData.timerText(commSnapshot(), intervals, now)
    }

    /** 对方查询的模块 ([模块名]): 只给一个参考模板 (格式和占位符, 24.2.1), 具体内容由对方按人设自己填写; 没有用户的真实数据, 黑雾中也能给. */
    private fun commInfo(tag: String): String {
        val rows = ArrayList<Pair<String, String>>()
        if (tag == "settings") for ((page, title) in Schema.PAGES) {
            if (page == "comm") continue
            val (opts, nums) = Schema.pageSpecs(page, settings.str("THEME"))
            for (spec in opts + nums) rows.add(tr(title) to tr(spec.label))
        }
        return CommData.template(tag, rows)
    }

    /** 本机是不是聊天的主端: 用户发的消息能转由 PC 处理就由 PC 处理；无在线 PC 时看最后发消息/最后操作的设备. */
    private fun commLeader(): Boolean {
        val outing = behavior.away()
        if (outing != null && outing.owner != myId()) return false
        if (!hasPeers()) return true
        // 若存在真正连得上的在线 PC 且当前并非由本机持有自由学习外出，则由 PC 优先接管处理
        if (outing == null && pcOnline()) return false
        val mid = comm.lastAuthor()
        if (mid.isEmpty()) return isLatestActive()
        if (mid == myId().take(4)) return true
        if (deviceOnline(mid)) return false
        return isLatestActive()
    }

    /** 今天的专注小时数, 包括正在进行、还没记进统计的这一段. */
    private fun todayHoursLive(): Double {
        var hours = dm.todayHours()
        if (timer.state == TState.RUNNING) {
            val sinceMidnight = secondsBetween(LocalDate.now().atStartOfDay(), LocalDateTime.now())
            hours += minOf(timer.wallElapsed, sinceMidnight) / 3600.0
        }
        return hours
    }

    /** 界面和服务都就位后调用一次. */
    fun start() {
        net.backend = { force -> host.applyNet(force) }
        // 联网状态随设备同步 (MECHANICS 2.8): 同一次联网由发起的设备扣额度, 它不在线时由本机扣
        net.myId = { myId() }
        net.chargeOk = { ownerAway(it) }
        host.applyNet(true)               // 程序一启动先按存下的联网状态 (多半是离线) 设好
        notePowerBack()
        timer.recover()
        behaviorTick()
        // 还没有用户名时界面先请用户填写 (MECHANICS 1.1), 填好后再显示介绍窗口
        if (firstRun && username.isNotEmpty()) showWelcome()
        checkAchievements()
        changed()
    }

    // ---- 提示 ----

    // 黑雾: 遮住除违规记录 (error) 外的所有提示, 显示为 [???] (MECHANICS 18.3); clear: 词条自己的提示 (支援短缺, 未知变量) 不遮
    fun toast(text: String, kind: String = "info", long: Boolean = false, clear: Boolean = false) =
        host.toast(Toast(if (kind != "error" && !clear && contract.fog()) "[???]" else text, kind, long))

    fun changed() = host.changed()

    fun notice(title: String, message: String, buttons: List<NoticeButton>, page: String? = null,
               tag: String = "", onClose: (String?) -> Unit = {}): Int {
        // 黑雾: 只能手动关闭的提醒 (也是系统通知) 一样遮住内容, 例如专注记了多少分钟; 合约冲突要靠内容选, 不遮;
        // "还在吗"自己在黑雾时不写专注了多久, 不遮 (要看到最晚关闭的时刻)
        val shown = if (contract.fog() && tag != "conflict" && tag != "check" && tag != "alarm") "[???]" else message
        val n = Notice(nextNoticeId++, title, shown, buttons, page, onClose, tag)
        notices.add(n)
        host.noticesChanged()
        return n.id
    }

    // ---- 闹钟 (1.0.359, MECHANICS 25): 每秒看一次该不该响; 睡眠 / 合约 / 任何页面都照响 (提示窗也不被黑雾遮住) ----
    /** 正在响的闹钟的提示窗编号 (-1 = 没有在响). */
    private var alarmNotice = -1

    fun alarmRinging() = alarmNotice >= 0 && noticeOpen(alarmNotice)

    /** 每秒: 该响就响; 顺便把下一次响铃的时间交给系统闹钟 (熄屏 / 后台也能叫醒). */
    fun alarmTick() {
        if (dm.resetting) return
        val t = LocalDateTime.now()
        val co = comm.coAlarmFn()
        if (alarmNotice >= 0 && !noticeOpen(alarmNotice)) alarmNotice = -1
        if (alarmNotice < 0) alarm.check(t, co, if (co != null) comm.coAlarmPid() else "")?.let { alarmRing(it) }
        host.scheduleAlarm(alarm.nextRingMs(t, co))
    }

    private fun alarmRing(hit: AlarmHit) {
        val name = if (hit.co) comm.coAlarmName() else ""
        val hm = "%02d:%02d".format(hit.at.hour, hit.at.minute)
        logNotice("ALARM ring $hm" + if (hit.co) " co=$name" else "")
        host.startAlarmSound(alarm.tone, alarm.soundArg(), alarm.volume)
        alarmNotice = notice(tr("⏰  闹钟") + "  " + hm, if (name.isNotEmpty()) tr("{name} 起床了 · 共时闹钟", "name" to name) else tr("闹钟"),
            listOf(NoticeButton(tr("关闭闹钟"), "ok", true)), tag = "alarm", onClose = { host.stopAlarmSound(); alarmNotice = -1 })
    }

    fun noticeOpen(id: Int) = notices.any { it.id == id }

    // 关机的时间段 (MECHANICS 15.4): 每 30 秒写一次 power.json (此刻, 算不算关机); 重新打开时据此知道关了多久
    private val powerFile get() = File(dir, "power.json")

    fun beatPower(force: Boolean = false) {
        val m = mono()
        if (!force && m - powerAt < 30) return
        powerAt = m
        Store.write(powerFile, JSONObject().put("alive", System.currentTimeMillis())
            .put("off", runCatching { wentOff() }.getOrDefault(false)))
    }

    private fun notePowerBack() {
        val d = Store.readObj(powerFile)
        val alive = d?.optLong("alive", 0L) ?: 0L
        val now = System.currentTimeMillis()
        if (d != null && d.optBoolean("off") && alive > 0 && now - alive > Cfg.CLOSED_GAP * 1000) {
            addSelfOff(alive, now)
            logNotice("POWER    was off since ${java.time.Instant.ofEpochMilli(alive)}")
        }
        beatPower(force = true)
    }

    /** 别的设备断网回来: 断网期间重叠的记录按 休息 > 专注 > 空闲 处理 (只改本机的, MECHANICS 15.5). */
    private fun checkAdapterBack() {
        val z = java.time.ZoneId.systemDefault()
        var s = 0.0; var b = 0.0; var i = 0.0
        for ((did, a, e) in popAdapterBack()) {
            val led = dm.peersById()[did] ?: continue
            val recs = led.optJSONArray("focus")?.objects() ?: emptyList()
            val r = dm.resolveOverlap(recs, LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(a), z),
                LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(e), z), tieMine = false)
            s += r["study"] ?: 0.0; b += r["break"] ?: 0.0; i += r["idle"] ?: 0.0
        }
        if (s + b + i > 0) {
            toast(tr("断网期间和其他设备重叠的记录已按 休息 > 专注 > 空闲 处理: 去掉了专注 {s}, 休息 {b}, 空闲 {i}.",
                "s" to fmtHm(s), "b" to fmtHm(b), "i" to fmtHm(i)), "info", long = true)
            changed()
        }
    }

    /** 别的设备刚从自由学习的外出回来: 外出期间本机和它重叠的专注计时记录让位给它 (只改本机的, MECHANICS 21.6). */
    private fun checkAwayPriority() {
        val z = java.time.ZoneId.systemDefault()
        var s = 0.0; var b = 0.0; var i = 0.0
        for ((did, a, e) in popAwayPrio()) {
            val led = dm.peersById()[did] ?: continue
            val recs = led.optJSONArray("focus")?.objects() ?: emptyList()
            val r = dm.resolveOverlap(recs, LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(a), z),
                LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(e), z), tieMine = false, priority = true)
            s += r["study"] ?: 0.0; b += r["break"] ?: 0.0; i += r["idle"] ?: 0.0
        }
        if (s + b + i > 0) {
            toast(tr("刚从外出回来的设备的记录有优先权: 去掉了本机重叠的专注 {s}, 休息 {b}, 空闲 {i}.",
                "s" to fmtHm(s), "b" to fmtHm(b), "i" to fmtHm(i)), "info", long = true)
            changed()
            syncNow()
        }
    }

    /** 离线的时间段里去掉外出期间 (MECHANICS 8.4, 21.6): 外出的设备本来就不在家里的网络上. */
    fun withoutAway(spans: List<Pair<Long, Long>>, a: Long, b: Long): List<Pair<Long, Long>> {
        var cur = spans
        for ((x, y) in behavior.awaySpans(a, b, freeOnly = false)) {
            cur = cur.flatMap { (s, e) ->
                if (e <= x || s >= y) listOf(s to e)
                else listOfNotNull(if (s < x) s to x else null, if (e > y) y to e else null)
            }
        }
        return cur
    }

    /** 合并重叠的时间段. */
    fun mergeSpans(spans: List<Pair<Long, Long>>): List<Pair<Long, Long>> {
        val out = ArrayList<Pair<Long, Long>>()
        for ((a, b) in spans.sortedBy { it.first }) {
            if (out.isNotEmpty() && a <= out.last().second) out[out.size - 1] = out.last().first to maxOf(out.last().second, b)
            else out.add(a to b)
        }
        return out
    }

    /** 时间重叠的两个合约 (MECHANICS 15.5): 问用户留哪个; 在别的设备上选过了就撤掉提示. */
    private fun checkContractConflicts() {
        val c = contract
        if (c.conflicts.isEmpty()) {
            if (conflictNotice >= 0 && noticeOpen(conflictNotice)) dismissNotice(conflictNotice)
            conflictNotice = -1
            return
        }
        if (conflictNotice >= 0 && noticeOpen(conflictNotice)) return
        val (a, b) = c.conflicts.first()
        fun line(x: org.json.JSONObject): String {
            val s0 = parseIso(x.optString("start")); val s1 = parseIso(x.optString("end"))
            val whenText = if (c.fog()) "??:?? — ??:??"           // 黑雾: 不显示合约的开始 / 结束时刻
                else if (s0 != null && s1 != null) "${s0.format(Fmt.MDHM)} — ${s1.format(Fmt.HM)}" else "?"
            val state = if (x.optString("result").isEmpty()) tr("进行中") else tr(contractResult(x.optString("result")))
            return tr("{when} · 危机等级 {lv} · {state}", "when" to whenText, "lv" to x.optInt("level"), "state" to state)
        }
        val msg = tr("断网期间两台设备各自进行了合约, 时间有重叠. 只能保留一个, 另一个作废 (已经给出的休息时间不收回).") +
            "\n\nA  " + line(a) + "\n\nB  " + line(b)
        conflictNotice = notice(tr("⚔ 合约冲突"), msg, listOf(NoticeButton(tr("保留 A"), "a", true), NoticeButton(tr("保留 B"), "b", true)),
            page = "contract", tag = "conflict") { act ->
            conflictNotice = -1
            val keep = when (act) { "a" -> a.optString("id"); "b" -> b.optString("id"); else -> null } ?: return@notice
            if (c.resolveConflict(keep)) {
                logNotice("CONTRACT conflict: keep $keep")
                host.applyNet(false)
                syncHourLog()
                changed()
            }
        }
    }

    fun closeNotice(id: Int, action: String?) {
        val n = notices.firstOrNull { it.id == id } ?: return
        notices.remove(n)
        host.noticesChanged()
        n.onClose(action)
        changed()
    }

    fun dismissNotice(id: Int) {
        if (notices.removeAll { it.id == id }) host.noticesChanged()
    }

    private fun logNotice(text: String) = Store.append(File(dir, "settings_changes.log"), text)
    fun logSync(text: String) = logNotice(text)

    /** 联动程序 (MECHANICS 15.8): 外出的计划结束时刻 (毫秒); 没有在外出时 0. 外出期间别的设备不替本机启动 OIT. */
    fun linkHoldMs(): Long = behavior.current()?.end?.atZone(java.time.ZoneId.systemDefault())?.toInstant()?.toEpochMilli() ?: 0L

    /** 录像 (MECHANICS 18.8) 的日志: 开始 / 保存 / 出错 / 跨设备传输, 记到单独的 record.log. */
    fun logRecord(text: String) = Store.append(File(dir, "record.log"), "RECORD $text")

    // ---- 违规记录 (MECHANICS 8.1): 最近 15 条合约违规的提示文字 (新的在后) ----

    private fun loadViolations() {
        violations.clear()
        val arr = Store.readObj(violationsFile)?.optJSONArray("items") ?: return
        for (o in arr.objects()) {
            val text = o.optString("text").trim()
            if (text.isNotEmpty()) violations.add(o.optString("at") to text)
        }
        while (violations.size > Cfg.VIOLATION_KEEP) violations.removeAt(0)
    }

    /** 记一条违规 (text = 弹出的那段提示); 只留最近 15 条. */
    fun addViolation(text: String) {
        val t = text.trim()
        if (t.isEmpty() || dm.resetting) return
        violations.add(LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")) to t)
        while (violations.size > Cfg.VIOLATION_KEEP) violations.removeAt(0)
        val arr = JSONArray()
        for ((at, s) in violations) arr.put(JSONObject().put("at", at).put("text", s))
        Store.write(violationsFile, JSONObject().put("items", arr))
    }

    /** 最近的违规: 新的在前. */
    fun recentViolations(n: Int = Cfg.VIOLATION_KEEP): List<Pair<String, String>> =
        violations.takeLast(n.coerceAtLeast(0)).reversed()


    // ---- 定时 ----

    /** 别的设备上改动了联网状态 (申请 / 联网 / 结束): 照着切换 (MECHANICS 2.8). */
    fun adoptNet(live: JSONObject) {
        when (net.adopt(live)) {
            "started" -> toast(tr("网络已开启."), "success")
            "ended" -> toast(tr("联网已在其他设备上结束,网络已断开."), "warn")
        }
        changed()
    }

    /** 这个记录格被未知变量 / 记录封锁另外封锁了 (填不了). */
    private fun slotLocked(slot: LocalDateTime, len: Int) =
        contract.hourLocked(slot, slot.plusMinutes(len.toLong()), "", LocalDateTime.now(), dm.fillSeconds.toLong(), dm.autoValue)

    /** 记录封锁 (MECHANICS 18.4): 完成了一次填写, 另外随机封锁两个可以封锁的格子. */
    fun sealExtra() {
        val keys = contract.sealExtra(LocalDateTime.now(), Dice(), dm::unitText, dm.autoValue, dm.fillSeconds.toLong(),
            dm::autoTextForKey)
        if (keys.isEmpty()) return
        logNotice("CONTRACT seal locks ${keys.joinToString(", ")}")
        dm.awaitingSlot()?.let { if (slotLocked(it, dm.promptLen)) dm.promptSlot = null }   // 待填写的那格被封锁了: 不再等它
        toast(tr("记录封锁: 另外封锁了 {t} (不能再修改)", "t" to keys.joinToString(", ") { cellLabel(it) }), "warn", long = true)
        syncHourLog()
        changed()
    }

    /** 整点记录格的键 ("日期/小时", 细化规范的半小时 "日期/小时/1") → "10-18 09:00". */
    private fun cellLabel(key: String): String {
        val p = key.split("/")
        return "${p[0].drop(5)} %02d:%s".format(p[1].toInt(), if (p.getOrNull(2) == "2") "30" else "00")
    }

    /** 大约每秒调用一次 (服务里的循环, 以及从睡眠中被闹钟叫醒时). */
    fun tick() {
        if (dm.resetting) return
        val m = mono()
        val dt = m - lastTick
        lastTick = m
        val now = LocalDateTime.now()
        checkClock()
        if (now.toLocalDate().key() != dm.todayDate) onMidnight()

        when (net.tick(dt)) {
            "started" -> { toast(tr("网络已开启."), "success"); changed() }
            "ended" -> { toast(tr("时间到,网络已断开."), "warn"); changed() }
        }
        timer.tick()
        runCatching { prescript.tick() }
        runCatching { jointBreakWatch() }
        runCatching { comm.tick() }
        comm.takeFocusNotices().forEach { toast(tr(it)) }
        runCatching { alarmTick() }
        runCatching { jointInviteWatch() }
        if (sfNotice >= 0 && (!comm.sfLive() || !isLatestActive())) { dismissNotice(sfNotice); sfNotice = -1 }      // 合约开始了 / 开关关了: 还没回答的提示作废
        beatPower()
        runCatching { checkAdapterBack(); checkAwayPriority(); checkContractConflicts() }
        checkContract()
        behaviorTick()

        if (!now.isBefore(nextHour)) {
            val at = nextHour
            nextHour = nextHalf(now)
            onHour(at)
        }
        if (m - lastCheck >= 5) {
            lastCheck = m
            checkPendingSettings()
            timer.check()
            checkSetupPeriod()
            val unbound = runCatching { checkUnbind() }.getOrDefault(emptyList())
            for (name in unbound) logNotice("SYNC unbind done $name")
            if (unbound.isNotEmpty()) { if (!com.obliphur.oit.sync.SyncService.UNBIND_FREE) resetAfterUnbind(unbound.joinToString(", ")) }     // 只重置本机: 不转告其他设备, 也不清空对方 (UNBIND_FREE 时不重置)
            // 绑定的设备被卸载了 (连续 24 小时拒绝连接, MECHANICS 9.2): 只解除和它的绑定, 清掉本机保留的它的数据, 本机自己的数据不动
            else for (name in runCatching { checkGone(behavior.current() != null) }.getOrDefault(emptyList())) {
                logNotice("SYNC peer gone (refusing connections for 24 h, uninstalled?) $name")
                notice(tr("🔗  设备已解除绑定"), tr("{name} 连续 24 小时拒绝连接, 判定为已卸载: 已解除和它的绑定, 它的数据已从本机清除.", "name" to name),
                    listOf(NoticeButton(tr("知道了"), "ok", true)))
            }
            // 人设文件被手动改过 (每秒查太勤: 要 stat 每一份人设 / 配套文件; 5 秒一次已经够快)
            runCatching { comm.checkPersonaChanges() }.getOrNull()?.let { showPersonaChange(it) }
            checkOfflineChime()
            checkAchievements()
            // 子端: 母端 2 分钟没同步过了 (关掉了 / 断开了), 开发者模式就关掉
            if (settings.devMode && followsMother() && !motherFresh()) setDevMode(false)
        }
        checkAppLock()
        trackOffline()                       // 每秒: 同步失败的设备马上算离线 (MECHANICS 8.4)
        runCatching { checkRestart(behavior.current() != null) }     // 离线的设备: 马上请它重新启动 OIT (15.3)
        if (m - lastAppSample >= Cfg.APP_FOCUS_EVERY) {
            lastAppSample = m
            sampleApp()
        }
        host.ticked()
        host.scheduleWake(nextWake())
    }

    /** 开始检测系统时间被改 (up: 开机以来的秒数, 睡眠也算; OitApp 传 SystemClock.elapsedRealtime). */
    fun enableClockGuard(up: () -> Double?) {
        clock = ClockGuard.forFile(File(dir, "clock_guard.json"), up) { logNotice("CLOCK $it") }.also { it.start() }
    }

    /** 系统时间被改: 第一次发现弹窗警告, 10 分钟内改回来就解除; 没改回来 / 又改了一次就清数据. */
    private fun checkClock() {
        val g = clock ?: return
        when (runCatching { g.tick() }.getOrNull()) {
            "warn" -> notice(tr("⚠  系统时间"), tr("{name},这没有意义.你可以在10min内修改回来,否则你的数据会被清除.", "name" to username),
                listOf(NoticeButton(tr("知道了"), "ok", true)))
            "restored" -> toast(tr("系统时间已改回来."), "success")
            "wipe" -> { clock = null; logNotice("CLOCK wipe"); clockWipe(username) }
        }
    }

    /** 下一次一定要醒来处理的时刻 (秒). */
    fun nextWake(): Double {
        val c = mutableListOf(secondsBetween(LocalDateTime.now(), nextHour) + 0.2)
        net.pending?.let { c.add((it.at - System.currentTimeMillis()) / 1000.0) }
        if (net.grantLeft > 0) c.add(net.grantLeft)
        timer.nextDeadline()?.let { c.add(it) }
        behavior.active()?.let { c.add(secondsBetween(LocalDateTime.now(), it.end)) }
        contract.endAt?.let { c.add(secondsBetween(LocalDateTime.now(), it)) }
        if (settings.inSetup()) c.add(settings.setupLeftSeconds().toDouble())
        settings.pending.keys.forEach { c.add(settings.pendingLeftSeconds(it).toDouble()) }
        rules.pending.forEach { c.add(secondsBetween(LocalDateTime.now(), it.applyAt)) }
        return maxOf(1.0, c.min())
    }

    private fun onMidnight() {
        val old = dm.todayDate
        dm.todayDate = LocalDate.now().key()
        if (old.take(7) != dm.todayDate.take(7)) dm.pruneStudy()
        // 不清 promptSlot: 昨天 23:00 那格现在显示在今天最上方, 仍可填写
        dm.finalizeHours()
        dm.saveHours()
        changed()                       // 跨天: 日期相关的界面要立刻刷新
    }

    /** at: 刚到的整点 / 半点. */
    private fun onHour(at: LocalDateTime) {
        val slot: LocalDateTime
        val len: Int
        if (at.minute == 30) {
            val hour = at.minusMinutes(30)
            if (!dm.hourEnabled || !contract.fineHour(hour)) return
            slot = hour; len = 30                                    // 前半小时
        } else {
            val hour = at.minusHours(1)
            dm.finalizeHours()
            if (!dm.hourEnabled) return
            if (contract.fineHour(hour)) { slot = at.minusMinutes(30); len = 30 }   // 后半小时
            else { slot = hour; len = 60 }
        }
        if (slotLocked(slot, len)) { changed(); return }            // 记录封锁另外封锁了这一格: 填不了, 不提示
        // 绑定了其他设备时, 只有最后有人操作的那台响 (其他设备只标出待填写)
        if (!isLatestActive() || timer.sleepSince != null) {     // 睡眠中也不响, 免得吵醒
            dm.promptSlot = slot
            dm.promptLen = len
            host.hourPrompt(slot, silent = true)
            changed()
            return
        }
        host.playChime {
            if (!dm.hourEnabled) return@playChime
            dm.promptSlot = slot
            dm.promptLen = len
            host.hourPrompt(slot, silent = false)
            changed()
        }
    }

    fun previewChime() = host.playChime {}

    /** 有绑定的设备刚离线时, 在焦点设备 (最后有人操作的那台) 上响一次提示音 (MECHANICS 15.2). */
    private fun checkOfflineChime() {
        val off = runCatching { offlinePeers() }.getOrNull() ?: return
        val was = offlineSeen
        offlineSeen = off.keys
        val fresh = if (was == null) emptySet() else off.keys - was
        if (fresh.isEmpty() || !isLatestActive()) return
        if (behavior.current() != null) return               // 外出中: 其他设备离线是正常的
        val names = fresh.sorted().joinToString(", ") { off[it] ?: "?" }
        logNotice("SYNC offline $names")
        host.playOfflineSound()
        toast(tr("{name} 离线了.", "name" to names), "warn", clear = true)   // 离线消息黑雾也不遮 (18.3)
    }

    // ---- 应用名单: 锁定前台应用 (MECHANICS 14.6, 对应桌面版 4.7) ----

    /** 此刻被锁定的应用. */
    var lockedApp: String? = null
        private set

    private fun checkAppLock() {
        // 和网络限制一样: 开发者模式 / 重置中不锁. 两种断网方式都锁 (全屏蔽时只剩应用名单起作用)
        val active = !dm.resetting && !settings.devMode
        val app = if (active) host.foregroundApp() else ""
        if (app == null) return                                  // 屏幕关闭 / 没有权限: 维持原样
        // 合约 · 乐理之灾 / 无言为真 / 禁游令 / 低帧的诅咒: 打开它们不算违反, 只是禁止联网 (vpnPlan, MECHANICS 18.3)
        val mode = settings.str("FILTER_MODE")
        val why = if (app.isEmpty() || app == "OIT" || host.lockExempt(app, mode == RuleKeys.WHITELIST)) null
        else rules.snap.appAllowed(app, timer.state == TState.ON_BREAK, mode).takeIf { !it.first }?.second
        if (why == null) {
            if (lockedApp != null) { lockedApp = null; host.unlockApp() }
            return
        }
        if (lockedApp != app) {
            lockedApp = app
            Store.append(File(dir, "window_guard.log"), "LOCK     $why  $app")
            // 全频道阻塞干扰 (软): 打开被禁止的应用, 这个钟点里各设备合计满 20 次算一次违反
            val id = contract.jamBlock(LocalDateTime.now(), myId())
            if (id.isNotEmpty()) contractViolation(tr("全频道阻塞干扰中频繁打开被禁止的程序"), id)
        }
        host.lockApp(app, why)
    }

    private fun sampleApp() {
        if (!settings.bool("WINDOW_FOCUS_ENABLED")) return
        val app = host.foregroundApp() ?: return
        dm.addWindowTime(app, Cfg.APP_FOCUS_EVERY)
        appSamples += 1
        if (appSamples % 6 == 0) dm.saveWindows()     // 大约每分钟写一次文件
    }

    fun saveAll() {
        dm.saveWindows()
        timer.saveNow()
        net.save()
        prescript.save()
    }

    // ---- 设置 ----

    fun checkPendingSettings(): List<String> {
        val due = settings.promoteDue()
        val rdue = rules.promoteDue()
        if (rdue.isNotEmpty()) host.applyNet(false)
        if (due.isEmpty()) return due
        afterSettingsApplied(due)
        val labels = due.joinToString("\n") {
            "${tr(Schema.BY_KEY[it]!!.label)}: ${settings.display(it)}"
        }
        toast(tr("以下配置已生效:") + "\n" + labels, "success")
        logNotice("SETTINGS applied: ${due.joinToString(", ")}")
        return due
    }

    /** 设置项生效之后 (立即生效或冷静期到期). */
    fun afterSettingsApplied(keys: Collection<String>) {
        if ("HOUR_LOG_ENABLED" in keys) syncHourLog()
        if ("BEHAVIOR_MODE" in keys) {
            behavior.syncMode()
            if (!behavior.enabled() && behavior.active() != null) behavior.stop(::canRewardOuting)
        }
        if (keys.any { it == "NET_MODE" || it == "FILTER_MODE" }) {
            host.applyNet(false)
            if ("NET_MODE" in keys) net.log("MODE     switched to ${settings.str("NET_MODE")}")
        }
        changed()
    }

    fun stageSetting(key: String, value: Any?): Pair<StageResult, String> {
        // 开 / 关开发者模式: 不是真的修改, 不排队, 不写文件, 不记流水, 不提示
        if (isTensionToggle(key, value)) {
            settings.showTension = !settings.showTension
            changed()
            return StageResult.NOCHANGE to ""
        }
        if (isDevToggle(key, value)) {
            if (!followsMother()) {                  // 子端跟着母端, 自己不能开关
                setDevMode(!settings.devMode)
                devChangedHook()
            }
            return StageResult.NOCHANGE to ""
        }
        val r = settings.stage(key, value)
        if (r.first == StageResult.INSTANT) afterSettingsApplied(listOf(key))
        changed()
        return r
    }

    private fun syncHourLog() {
        // 整点记录关着, 合约选了整点记录的词条: 这次合约中照样开启, 结束后关闭 (MECHANICS 18.4)
        val want = settings.bool("HOUR_LOG_ENABLED") || contract.hourForced()
        if (want != dm.hourEnabled) dm.applyHourEnabled(want)
    }

    // ---- 用户名 (MECHANICS 1.1) ----

    private val profileFile get() = File(dir, "profile.json")
    @Volatile private var cachedUsername: String? = null

    /** 第一次打开时填写的用户名; 还没填过时是空的. */
    val username: String get() = cachedUsername ?: (Store.readObj(profileFile)?.optString("username")?.trim() ?: "").also { cachedUsername = it }

    fun setUsername(name: String) {
        val n = name.trim().take(Cfg.USERNAME_MAX)
        if (n.isEmpty() || dm.resetting) return
        cachedUsername = n
        Store.write(profileFile, JSONObject().put("username", n))
        logNotice("USERNAME set: $n")
        if (firstRun) showWelcome()
        changed()
    }

    /** 本周"我累了"只剩最后 30 分钟 (MECHANICS 6.5): 劝去调休息时间倍率, 它的下一次修改免等待
     *  (已经有排队中的修改时, 那一项立即生效). */
    fun tiredNotice() {
        if (settings.makeDueNow("BREAK_TIME_SCALE")) {
            logNotice("BREAK_TIME_SCALE pending change applied now — last 30m bonus break left this week")
            checkPendingSettings()
        } else if (settings.grantFreeChange("BREAK_TIME_SCALE")) {
            logNotice("BREAK_TIME_SCALE next change free — last 30m bonus break left this week")
        }
        notice(tr("☕  来自 Obliphur"), tr(TIRED_TEXT, "name" to username), listOf(
            NoticeButton(tr("去设置"), "settings", true), NoticeButton(tr("知道了"), "ok", false))) {
            if (it == "settings") host.openPage("settings:timer")
        }
        changed()
    }

    /** 睡觉时间之后 3 小时内第一次暂停休息: 提醒去睡觉 (MECHANICS 19). */
    fun sleepNotice() {
        notice(tr("🌙  该睡觉了"), daily.sleepText(username),
            listOf(NoticeButton(tr("晚安"), "ok", true)))
        changed()
    }

    // ---- 指令页的进入 / 退出随同步 (MECHANICS 22.8) ----

    /** 本机上一次记下的"在不在指令页". */
    @Volatile private var prescriptNoted = false

    /** 界面进入 / 退出了指令页: 记成事件并马上同步一次, 其他设备跟着进入 / 退出; 跟着别的设备做的 (prescriptPageEvent 先记好了) 不再发回去. */
    fun notePrescriptPage(on: Boolean) {
        if (on == prescriptNoted) return
        prescriptNoted = on
        runCatching { prescript.notePage(on, myId()) }
        syncNow()
    }

    /** 别的设备进入 / 退出了指令页 (同步来的事件): 本机跟着进入 / 退出 (只在都市之意主题下, 退出回到计时器页). */
    private fun prescriptPageEvent(on: Boolean) {
        if (settings.str("THEME") != "urban_will") return
        val app = com.obliphur.oit.OitApp.instance
        if (on) {
            if (currentPage != "prescript" && uiForeground && timer.sleepSince == null) {
                prescriptNoted = true
                app.navRequests.tryEmit("prescript")
            }
        } else if (currentPage == "prescript") {
            prescriptNoted = false
            app.navRequests.tryEmit("timer")
        }
    }

    // ---- 日志 (统计页, MECHANICS 8.7): 和反思指令一样的文字, 2 小时只能看一次 ----

    /** 这一次进统计页是不是已经在看日志了 (离开统计页 / 切到别的标签就清掉). */
    @Volatile var journalOpen = false

    /** 还要等多少秒才能再看日志; 0 = 现在可以看. */
    fun journalWait(at: LocalDateTime = LocalDateTime.now()): Double {
        val viewed = parseIso(prescript.journalView()) ?: return 0.0
        return maxOf(0.0, Cfg.JOURNAL_GAP - secondsBetween(viewed, at))
    }

    /** 记下这次看了日志. */
    fun journalMarkViewed(at: LocalDateTime = LocalDateTime.now()) {
        if (dm.resetting) return
        prescript.noteJournal(at)
        syncNow()                                  // 冷却随同步: 其他设备也要等 2 小时
    }

    // ---- 行为模式 / 外出 (MECHANICS 21) ----

    /** 现在正在外出吗 (封闭式管理 / 工作, 要按规则记录的那种). */
    val outing: Outing? get() = behavior.active()

    /** 现在在自由学习的外出吗 (什么都不限制, MECHANICS 21.6). */
    val away: Outing? get() = behavior.away()

    /** 休息时间只由开始这次外出的设备发 (和计时器的记录只记一次一样). */
    private fun canRewardOuting(o: Outing): Boolean {
        if (!hasPeers()) return true
        return o.owner.isEmpty() || o.owner == myId()
    }

    private fun applyBehaviorEnd(ev: BehaviorEnd) {
        if (ev.reward > 0) {
            timer.addCarry(ev.reward)
            toast(tr("外出结束: 记录了 {h} 小时, 获得 {t} 休息时间.",
                "h" to numText(ev.hours), "t" to fmtMs(ev.reward.toDouble())), "success", long = true)
        } else if (ev.ended.isNotEmpty()) {
            toast(tr("外出结束."))
            syncNow()                    // 外出的设备回来了: 马上同步 (它的记录有优先权, MECHANICS 21.6)
        }
    }

    /** 每秒: 到时间的外出自动结束, 发休息时间. */
    fun behaviorTick() {
        behavior.syncMode()
        if (!behavior.enabled() && behavior.active() != null) {
            applyBehaviorEnd(behavior.stop(::canRewardOuting))
        }
        if (contract.active && behavior.active() != null) {
            // 别的设备同步来的合约 / 外出撞上了: 外出在合约开始时结束 (MECHANICS 21.1)
            behavior.yieldToContract(contract.startAt)?.let { o ->
                logNotice("OUTING yield to contract, stopped ${o.stopped?.format(Fmt.YMDHM)}")
                toast(tr("合约进行中, 外出已结束."), "warn")
                changed()
            }
        }
        applyBehaviorEnd(behavior.tick(canReward = ::canRewardOuting))
    }

    /** 开始外出. 返回 "" = 好, 否则是原因 (界面直接显示). */
    fun startOuting(hours: Int): String {
        if (timer.sleepSince != null) return tr("请先起床再外出.")
        // 自由学习的外出不受限制: 专注 / 休息 / 合约中也可以 (MECHANICS 21.6)
        if (behavior.enabled()) {
            if (contract.active) return tr("合约中不能外出.")
            if (timer.state != TState.IDLE) return tr("请先结束专注 / 休息再外出.")
        }
        val err = behavior.start(hours, myId())
        if (err.isEmpty()) {
            val end = behavior.current()?.end
            logNotice("OUTING start ${hours}h" + (end?.let { " until ${it.format(Fmt.YMDHM)}" } ?: ""))
            toast(tr("外出 {h} 小时, 到 {at} 结束.", "h" to hours,
                "at" to (end?.format(Fmt.MDHM) ?: "")), "success")
            changed()
        }
        return err
    }

    fun stopOuting() {
        val free = behavior.away() != null
        applyBehaviorEnd(behavior.stop(::canRewardOuting))
        if (free) syncNow()
        changed()
    }

    private fun showWelcome() {
        val msg = tr("联网要先申请,等过冷静期才连上,每天有额度.") + "\n\n" +
            tr("接下来{h}小时是配置期:所有修改立即生效.", "h" to Cfg.SETUP_HOURS) + "\n" +
            tr("之后每次修改都要等 48 小时.") + "\n\n" +
            tr("第一次可以在 设置 → 日常 选择行为模式 (这一次立即生效).")
        notice(tr("👋  欢迎使用 OIT"), msg, listOf(
            NoticeButton(tr("去设置"), "settings", true), NoticeButton(tr("开始使用"), "ok", false)), tag = "welcome") {
            if (it == "settings") host.openPage("settings:basic")
        }
    }

    fun endSetupPeriod() {
        settings.endSetup()
        setupWasActive = false
        logNotice("SETUP period ended by user")
        toast(tr("配置期已结束."))
        checkAchievements()
        changed()
    }

    // ---- 成就 (MECHANICS 17) ----

    /** 每 5 秒 (以及启动时) 判定一遍. 新达成的显示在界面上方, 直到手动关掉 (界面读 ach.unseen). */
    fun checkAchievements() {
        if (dm.resetting) return
        val new = ach.check(AchFacts(LocalDateTime.now(), ach.first, settings.inSetup(), dm.studyByDay(), dm.hourDays,
            contract.history, timer.breakCarry.toDouble()))
        if (new.isNotEmpty()) achievementsUnlocked(new)
    }

    /** 别的设备达成的成就 (设备同步): 本机也算达成, 同样显示提示. */
    fun mergeAchievements(changes: Map<String, Any?>) {
        val new = ach.merge(changes)
        if (new.isNotEmpty()) achievementsUnlocked(new)
    }

    /** 黑雾 (MECHANICS 18.3) 时新达成的成就: 等合约结束后再提示. */
    private val heldAchievements = mutableListOf<String>()

    private fun achievementsUnlocked(ids: List<String>) {
        if (contract.fog()) heldAchievements.addAll(ids) else host.achievementsUnlocked(ids)
        changed()
    }

    fun closeAchievement(id: String) {
        ach.markSeen(id)
        changed()
    }

    private fun checkSetupPeriod() {
        val active = settings.inSetup()
        if (setupWasActive && !active) {
            setupWasActive = false
            logNotice("SETUP period ended (time is up)")
            notice(tr("⏳  配置期结束了"), tr("之后的修改都要等 48 小时."),
                listOf(NoticeButton(tr("知道了"), "ok", true)))
        }
    }

    fun setDevMode(enabled: Boolean) {
        settings.devMode = enabled
        net.devChanged()
        // 开发者模式: 关掉代理 (VPN), 应用也不再锁定, 可以自由使用
        host.applyNet(true)
        if (enabled && lockedApp != null) {
            lockedApp = null
            host.unlockApp()
        }
        checkPendingSettings()
        changed()
    }

    // ---- 联网 (Network 页的按钮) ----

    private fun readForm(minutesText: String, reason: String): Pair<Int, String>? {
        val m = minutesText.trim().toIntOrNull()
        if (m == null) {
            toast(tr("分钟数必须是整数."), "warn"); return null
        }
        if (reason.trim().isEmpty()) {
            toast(tr("请写一个申请理由."), "warn"); return null
        }
        return m to reason.trim()
    }

    /** 普通申请. 返回是否成功 (成功后界面清空理由). */
    fun netRequest(minutesText: String, reason: String): Boolean {
        val (m, r) = readForm(minutesText, reason) ?: return false
        var rate = 1.0
        // 休息中, 且申请时长不超过剩余休息时间 → 冷静期 ×BREAK_COOLDOWN_RATE
        if (timer.state == TState.ON_BREAK && m * 60 <= timer.countdown) rate = settings.num("BREAK_COOLDOWN_RATE")
        // 合约的侵蚀: 冷静期 ×2 / ×3
        val err = net.request(m, r, cooldownRate = rate, cooldownMult = contract.cooldownFactor())
        if (err != null) { toast(err, "warn"); return false }
        changed()
        return true
    }

    /** 快速访问 / 紧急借贷的提交前检查; 返回 null 表示可以弹确认框. */
    fun netPrecheck(minutesText: String, reason: String, loan: Boolean): Int? {
        val (m, _) = readForm(minutesText, reason) ?: return null
        val err = if (loan) net.canBorrow(m.toDouble()) else net.canQuick(m.toDouble())
        if (err != null) { toast(err, "warn"); return null }
        return m
    }

    fun netQuick(minutes: Int, reason: String): Boolean {
        val err = net.request(minutes, reason.trim(), quick = true)
        if (err != null) { toast(err, "warn"); return false }
        contractQuick()
        changed()
        return true
    }

    fun netLoan(minutes: Int, reason: String): Boolean {
        val before = net.tomorrowUsedAll
        val err = net.borrow(minutes, reason.trim())
        if (err != null) { toast(err, "warn"); return false }
        toast(tr("今天额度 +{add}.", "add" to fmtHm(minutes * 60.0)), "success")
        checkHeavyLoan(before)
        changed()
        return true
    }

    fun netUpgrade(): Boolean {
        val err = net.convertToQuick()
        if (err != null) { toast(err, "warn"); return false }
        contractQuick()
        changed()
        return true
    }

    fun netCtrl() {
        if (net.mode == "pending") net.cancel() else if (net.mode == "online") net.endEarly()
        changed()
    }

    /** 借贷借掉明天额度的一半以上: 提醒增加休息时间, 并让下一次修改「每日联网额度」立即生效. */
    private fun checkHeavyLoan(before: Double) {
        val limit = net.tomorrowLimit
        if (limit <= 0) return
        val line = limit * Cfg.LOAN_WARN_SHARE
        val after = net.tomorrowUsedAll
        if (!(before < line && line <= after)) return
        if (settings.grantFreeChange("DAILY_LIMIT"))
            logNotice("DAILY_LIMIT next change free — loan took ${Math.round(after / limit * 100)}% of tomorrow's quota")
        var msg = tr("明天的联网额度已经借掉了 {pct} ({used} / {limit}).",
            "pct" to "${Math.round(after / limit * 100)}%", "used" to fmtHm(after), "limit" to fmtHm(limit))
        msg += "\n\n" + tr("也许是休息不够,可以调高「休息时间倍率」.")
        msg += "\n\n" + tr("下一次修改「每日联网额度」免等待.")
        notice(tr("💳  借得有点多了"), msg, listOf(
            NoticeButton(tr("去设置"), "settings", true), NoticeButton(tr("知道了"), "ok", false))) {
            if (it == "settings") host.openPage("settings:timer")
        }
    }

    // ---- 合约 (MECHANICS 18) ----

    /** 生效的断网方式: 合约的"全频道阻塞干扰"期间是代理-全屏蔽 (设置值 adapter), 不改设置, 不计冷却. */
    fun netMode(): String = if (contract.has("jam")) "adapter" else settings.str("NET_MODE")

    /** 一段专注换来的休息时间 (秒): F(t) × 休息时间倍率, 再按合约调整. */
    fun focusRest(minutes: Double, start: LocalDateTime, end: LocalDateTime): Double {
        val sec = maxOf(0.0, computeF(minutes)) * settings.num("BREAK_TIME_SCALE") * 60.0
        return if (contract.active && contract.startAt?.isAfter(end) == false) contract.bookRest(sec)
        else contract.bookRestAfter(sec, start)
    }

    private fun Long.toLocalDateTime(): LocalDateTime =
        LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(this), java.time.ZoneId.systemDefault())

    private fun LocalDateTime.toMillis(): Long = atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()

    /** 自动的操作由状态的主人做; 主人不在线 (2 分钟没同步) 时本机来做. */
    private fun ownerAway(owner: String) = owner.isEmpty() || owner == myId() || !peerFresh(owner)

    /** 每秒: 到时间就完成, 空闲太久就失败, 联网用超了算违反 (由合约的主人做). */
    private fun checkContract() {
        val c = contract
        // 整点记录的词条 (记录封锁 / 细化规范) 可能随同步 / 未知变量中途出现: 每秒看一次要不要强制开启整点记录 (18.4),
        // 不然整点记录关着的设备上既不响提示音, 也不能填写, 超时也不判定
        if ((settings.bool("HOUR_LOG_ENABLED") || c.hourForced()) != dm.hourEnabled) { syncHourLog(); changed() }
        val seen = if (c.active) c.id else null
        if (seen != contractSeen) {
            val was = contractSeen
            contractSeen = seen
            host.applyNet(false)                 // 全频道阻塞干扰: 断网方式跟着变
            syncHourLog()
            // 合约结束, 细化规范的半小时格合回一格: 不再等那半小时
            dm.promptSlot?.let { if (dm.promptLen == 30 && !c.fineHour(it)) dm.promptSlot = null }
            if (!c.fog() && heldAchievements.isNotEmpty()) {
                host.achievementsUnlocked(heldAchievements.toList())
                heldAchievements.clear()
            }
            runCatching {                        // 联合行动: 别的设备开始 / 结束的合约 (本机开始 / 结束的在 startContract / endContract 里处理)
                if (seen != null) { if (comm.jointStarted(c.terms.toList(), seen.toString(), c.endAt)) c.tagJoint(comm.jointPartner()) }
                else if (was != null) c.last?.let { comm.jointEnded(it.optLong("id").toString(), it.optString("result"), it.optDouble("reward", 0.0)) }
            }
            if (was != null && seen == null) c.last?.let {
                toast(tr("合约已结束: {r}", "r" to tr(contractResult(it.optString("result")))))
            }
        }
        if (!c.active) return
        if (c.markFine(LocalDateTime.now())) changed()   // 细化规范生效过的小时一直分两格 (未知变量到时移除后也是, 18.4)
        contractHours()
        checkSupply()
        checkQuiet()
        // 绑定的设备离线累计超过 15 分钟 (和空闲共用, 不要求连续): 合约失败 (看到它离线的设备都可以判定)
        // (外出期间不算, 已经从离线的时间段里去掉了: MECHANICS 8.4, 21.6)
        val nowT = LocalDateTime.now()
        val spans = if (c.active && hasPeers() && c.startAt != null) {
            val a = c.startAt!!
            offlineSpans(a.toMillis(), nowT.toMillis()).map { (x, y) -> x.toLocalDateTime() to y.toLocalDateTime() }
        } else null
        if (c.active && spans != null) {
            val devices = offlineDevices().map { (n, ms) -> n to ms.toLocalDateTime() }
            c.offlineDue(devices, nowT, syncStartedMs().toLocalDateTime(), spans)?.let { (name, at) ->
                offlineName = name
                endContract("offline", at); return
            }
        }
        if (!c.active || !ownerAway(c.owner)) return
        c.due(LocalDateTime.now(), timer.state == TState.IDLE, spans?.map { (x, y) -> maxOf(x, syncStartedMs().toLocalDateTime()) to y })?.let { (why, at) ->
            endContract(why, at); return
        }
        c.netCheck(net.usedAll, net.bonusAll, net.remaining, net.date)?.let { (id, kind) ->
            contractViolation(if (kind == "loan") tr("使用了紧急借贷") else tr("联网超过了合约的额度"), id)
        }
        if (!c.active) return
        // 未知变量: 合约的每个小时开始时 (刚开始时也算) 随机抽一个词条, 3 分钟后生效, 那个小时结束时移除
        val now = LocalDateTime.now()
        val gone = c.expire(now)
        for (id in gone) {
            logNotice("CONTRACT unknown expired $id")
            toast(tr("未知变量: {name} 已移除", "name" to tr(Contract.BY_ID[id]!!.name)), clear = true)
        }
        val picked = c.roll(now, Dice(), dm::unitText, dm.autoValue, dm.fillSeconds.toLong(), dm::autoTextForKey)
        val woke = c.wake(now)
        for ((kind, v) in picked) {
            logNotice("CONTRACT unknown -> $kind $v")
            randomEffect(kind, v)
        }
        for (id in woke) {
            logNotice("CONTRACT unknown on $id")
            toast(tr("未知变量: 启用了 {name}", "name" to tr(Contract.BY_ID[id]!!.name)), "warn", long = true, clear = true)
        }
        if (picked.isNotEmpty() || woke.isNotEmpty() || gone.isNotEmpty()) {
            host.applyNet(false)                 // 选中全频道阻塞干扰: 断网方式跟着变
            syncHourLog()
        }
    }

    /** 未知变量的一次判定结果: 抽中的词条 (提示), 或者效果 (休息时间 ±10 分钟由本机改计时器). */
    private fun randomEffect(kind: String, v: String) {
        when (kind) {
            "term" -> contract.waiting[v]?.let {
                toast(tr("未知变量: 抽中了 {name}, {t} 生效", "name" to tr(Contract.BY_ID[v]!!.name),
                    "t" to it.first.format(Fmt.HM)), "warn", long = true, clear = true)
            }
            "rest_cut", "rest_add" -> {
                val d = if (kind == "rest_add") Contract.RANDOM_REST else -Contract.RANDOM_REST
                timer.adjustBreak(d)
                toast(tr(if (d > 0) "未知变量: 休息时间 +{n} 分钟" else "未知变量: 休息时间 -{n} 分钟", "n" to Contract.RANDOM_REST / 60),
                    "warn", long = true, clear = true)
            }
            "lock" -> if (v.isNotEmpty()) {
                val p = v.split("/")
                val t = "${p[0].substring(5)} %02d:%s".format(p[1].toInt(), if (p.size == 3 && p[2] == "2") "30" else "00")
                toast(tr("未知变量: 封锁了整点记录 {t} (不能再修改)", "t" to t), "warn", long = true, clear = true)
            } else toast(tr("未知变量: 没有可以封锁的整点记录, 无事发生"), clear = true)
            "double" -> toast(tr("未知变量: 这次判定作废, 改为判定两次"), clear = true)
            "slow" -> toast(tr("未知变量: 下一次专注启用阻滞 (只减慢合约内的时间, 按 {p}% 增长)", "p" to Math.round(Contract.RANDOM_SLOW * 100)),
                "warn", long = true, clear = true)
            else -> toast(tr("未知变量: 无事发生"), clear = true)
        }
    }

    /** 静默协议: 专注中这台设备处于联网状态 (各设备看自己的). */
    private fun checkQuiet() {
        val id = contract.quietCheck(timer.state == TState.RUNNING && net.mode == "online")
        if (id.isNotEmpty()) contractViolation(tr("专注中处于联网状态"), id)
    }

    /** 未知变量选中的词条: 点击关闭, 算一次违反. */
    /** 合约页上点击乐理之灾 / 无言为真 / 禁游令 / 低帧的诅咒: 解除这一类应用的网络禁令,
     *  扣掉词条等级那么多目标生命值 (MECHANICS 18.3). 界面先确认. */
    fun liftNetBan(id: String) {
        val c = contract
        if (!c.canLift(id)) return
        val name = tr(Contract.BY_ID[id]!!.name)
        val (over, n) = c.liftBan(id)
        logNotice("CONTRACT lift ban $id -$n: ${c.violations}/${c.violationLimit}")
        val text = tr("解除了「{name}」的网络禁令 · 目标生命值 -{n} ({life} / {m})", "name" to name, "n" to n,
            "life" to c.life, "m" to c.violationLimit) + "\n" + tr("危机等级 {lv}", "lv" to c.level)
        toast(text, "warn", long = true)
        addViolation(text)               // 违规记录页 (MECHANICS 8.1): 目标生命值的变化都记下来
        runCatching { comm.jointHpLost(text) }     // 联合行动: 对方在下一次开始休息 / 合约结束时知道
        host.applyNet(false)             // 这一类应用的网络放开
        if (over) endContract("failed")
        syncHourLog()
        changed()
    }

    fun closeRandomTerm(id: String) {
        if (!contract.active || id !in contract.rand) return
        contractViolation(tr("关闭了未知变量选中的 {name}", "name" to tr(Contract.BY_ID[id]!!.name)), id, drop = true)
        host.applyNet(false)
        syncHourLog()
    }

    /** 整点记录 (MECHANICS 18.4): 细化规范的半小时补记; 合约中过了填写时限还没填写算一次违反 (由合约的主人判定). */
    private fun contractHours() {
        val c = contract
        if (!dm.hourEnabled) return
        val now = LocalDateTime.now()
        dm.finalizeHalves(c.hourUnits(now), now)
        if (timer.state == TState.ON_BREAK && c.markRestCells(now, dm.fillSeconds.toLong(), dm::unitText, dm.autoValue, dm::autoTextForKey))
            changed()
        // 记录封锁: 合约里填写了的整小时格记下来, 合约结束后照样锁着 (18.4)
        if (c.sealFilled(now, dm::unitText, dm.autoValue, dm::autoTextForKey)) changed()
        if (!ownerAway(c.owner)) return
        for (key in c.hourMisses(now, dm.fillSeconds.toLong(), dm::unitText, dm.autoValue, dm::autoTextForKey)) {
            val p = key.split("/")
            val h = p[1].toInt()
            // 写这一格的起点 (同整点记录页)
            val label = "%02d:%s".format(h, if (p.size == 3 && p[2] == "2") "30" else "00")
            if (timer.state == TState.ON_BREAK) {
                // 休息期间到了填写时限还没填: 不扣目标生命值 (这一格照样算过, 不会之后再算)
                logNotice("CONTRACT hour miss $key during break: not counted")
                continue
            }
            contractViolation(tr("整点记录 {t} 超时未填写", "t" to label), "")
            if (!c.active) return
        }
    }

    /** 支援短缺: 休息用到合约开始前积攒的休息时间之前 3 / 1 分钟各提醒一次; 用超了算一次违反. */
    private fun checkSupply() {
        val c = contract
        if (timer.state != TState.ON_BREAK || c.supplyWatch().isEmpty() || c.id != timer.breakCid) return
        val left = timer.countdown
        val until = c.supplyUntil(left, timer.breakPre)
        for (sec in Contract.SUPPLY_WARN) {
            val key = "${c.id}/${Math.round(c.supplyLimit ?: 0.0)}/$sec"
            if (until != null && until > 0 && until <= sec && key !in supplyWarned) {
                supplyWarned.add(key)
                toast(tr("支援短缺: {n} 分钟后将超出可用的合约开始前休息时间", "n" to sec / 60), "warn", long = true, clear = true)
            }
        }
        if (ownerAway(c.owner)) {
            val id = c.supplyCheck(left, timer.breakPre)
            if (id.isNotEmpty()) contractViolation(tr("用超了合约开始前积攒的休息时间"), id)
        }
    }

    /** 休息 / 联网 / 外出中不能开始合约: 返回提示 (没有限制时 ""). */
    fun contractBlock(): String {
        if (timer.state == TState.ON_BREAK && !timer.clearExpiredBreakIfNeeded()) {
            return tr("请先结束休息再开始合约")
        }
        if (behavior.active() != null) return tr("请先结束外出再开始合约")
        if (net.mode == "online") return tr("请先结束联网再开始合约")
        return ""
    }

    fun startContract(terms: Collection<String>) {
        if (contract.active) return
        contractBlock().let { if (it.isNotEmpty()) { toast(it, "warn"); return } }
        val paused = timer.pauseFocusForContract()      // 正在专注: 这段专注先暂停并折算休息, 合约开始后接着开始新一轮 (1.0.407)
        // 联合行动 (1.0.404): 合约开始前积攒的休息时间收起来 —— 合约中看不到, 不能用, 也不会触发支援短缺, 合约结束后原样还回去
        val joint = runCatching { comm.jointPending(terms.toList()) }.getOrDefault(false)
        val stash = if (joint) timer.breakCarry.toDouble() else 0.0
        contract.start(terms, myId(), pre = if (joint) 0.0 else timer.breakCarry.toDouble(),
            theme = Contract.cleanTheme(settings.str("CONTRACT_THEME")), stash = stash)
        if (stash > 0) timer.clearCarry()
        // 凑齐的词条组合: 积攒的休息时间 +N 分钟 (在 pre 之后加: 算合约中得到的, 合约结束后不留下)
        val gift = Contract.restGift(contract.terms)
        timer.addCarry(gift)
        contractSeen = contract.id
        runCatching {
            if (comm.jointStarted(contract.terms.toList(), contract.id.toString(), contract.endAt)) contract.tagJoint(comm.jointPartner())      // 联合行动: 按约开始了
            else if (contract.stash > 0) timer.addCarry(contract.unstash().toInt())                                                          // 没能算作联合行动 (差了一瞬间): 收起来的休息时间还回去
        }
        host.applyNet(false)
        syncHourLog()
        logNotice("CONTRACT start level ${contract.level} terms ${contract.terms.joinToString(",").ifEmpty { "-" }} until ${contract.endAt?.format(Fmt.YMDHM)}" +
            (if (gift > 0) " gift ${gift}s" else "") + (if (paused) " (focus paused, new round)" else ""))
        if (paused) timer.startFocusForContract()
        toast(tr("合约开始.") + (if (gift > 0) "\n" + tr("积攒的休息时间 +{t}.", "t" to fmtMs(gift.toDouble())) else "") +
            (if (paused) "\n" + tr("原来的专注已暂停并折算休息, 新一轮专注已开始.") else ""), "success")
        changed()
    }

    fun abandonContract() = endContract("abandoned")

    fun endContract(result: String, at: LocalDateTime? = null) {
        val c = contract
        if (!c.active) return
        // 合约完成时正在休息: 不立即结束这次休息, 继续休息 (仍算合约内的休息);
        // 奖励照常计入积攒的休息时间 (算正常休息时间); 手动暂停清空合约内获得的时间, 自然走完变空闲 (MECHANICS 18.1)
        val restOver = result == "completed" && timer.state == TState.ON_BREAK &&
            timer.breakCid != 0L && timer.breakCid == c.id
        if (restOver) timer.contractRestOver = true else timer.stopBreakForContract()
        if (result != "completed") timer.stopFocusForContract()   // 失败 / 手动终止: 正在进行的专注也立即结束 (不给休息时间)
        jointBreakPrev = timer.state == TState.ON_BREAK           // 合约结束而停掉的休息不算"用户结束了休息": 对方照常休息到合约给的时间
        val pending = c.reward
        val rec = c.finish(result, at, myId()) ?: return
        contractSeen = null
        host.applyNet(false)
        syncHourLog()
        val reward = rec.optInt("reward", 0)
        // 合约中得到的休息时间不留下: 只留合约开始前积攒的那部分, 加上奖励
        timer.contractEnded(rec.optDouble("pre_left", 0.0), reward, rec.optDouble("stash", 0.0))
        checkAchievements()
        if (heldAchievements.isNotEmpty()) {
            host.achievementsUnlocked(heldAchievements.toList())
            heldAchievements.clear()
        }
        logNotice("CONTRACT $result level ${rec.optInt("level")} violations ${rec.optInt("violations")} reward ${reward}s")
        runCatching { comm.jointEnded(rec.optLong("id").toString(), result, reward.toDouble()) }               // 联合行动: 对方同步得到同样的休息
        val lv = rec.optInt("level")
        when (result) {
            "completed" -> {
                var msg = tr("危机等级 {lv}", "lv" to lv)
                if (reward > 0) msg += "\n" + tr("积攒的休息时间 +{t}.", "t" to fmtMs(reward.toDouble()))
                notice(tr("⚔  合约完成"), msg, listOf(NoticeButton(tr("知道了"), "ok", true)), page = "contract")
            }
            "abandoned" -> toast(tr("⚔ 行动终止") + if (reward > 0) "\n" + tr("积攒的休息时间 +{t}.", "t" to fmtMs(reward.toDouble())) else "")
            else -> {
                var msg = when (result) {
                    "failed" -> tr("目标生命值归零 (违反 {n} 次), 合约终止.", "n" to rec.optInt("violations"))
                    "offline" -> tr("{name} 离线超过 15 分钟, 合约终止.", "name" to offlineName.ifEmpty { "?" })
                    else -> tr("空闲超过 15 分钟, 合约终止.")
                }
                if (pending >= 1) msg += "\n" + tr("按进行的比例给出 {m} 分钟休息时间 (完成给 {n} 分钟).",
                    "m" to Math.round(reward / 60.0), "n" to Math.round(pending / 60))
                notice(tr("⚔ 行动失败"), msg, listOf(NoticeButton(tr("知道了"), "ok", true)), page = "contract")
            }
        }
        changed()
    }

    /** 违反了词条 id (软规则): 响警报, 记一次, 这个词条降一级 (drop: 直接去掉); 到上限就结束合约. */
    /** 黑雾 (MECHANICS 18.3): 要切到计时器以外的页面 (界面上调用). */
    fun fogSwitch() {
        val id = contract.fogSwitch(LocalDateTime.now(), myId())
        if (id.isNotEmpty()) contractViolation(tr("黑雾中频繁切换页面"), id)
    }

    fun contractViolation(why: String, id: String, drop: Boolean = false) {
        val c = contract
        if (c.active && !dm.resetting && c.echo(id)) {
            // 已经失效的词条再次触发: 照常响警报 (每个词条 2 分钟最多一次), 不扣目标生命值
            if (c.echoDue(id)) {
                host.playAlarm()
                logNotice("CONTRACT echo $id  $why")
                toast(tr("⚠ {why} · {name} 已失效, 不扣目标生命值", "why" to why, "name" to tr(Contract.BY_ID[id]!!.name)),
                    "warn", long = true)
            }
            return
        }
        if (!c.active || dm.resetting || (id.isNotEmpty() && !c.has(id))) return
        host.playAlarm()
        val old = Contract.BY_ID[id]?.let { tr(it.name) } ?: ""
        val (over, new) = c.violate(id, drop)
        val after = when {
            id.isEmpty() -> tr("违反一次")
            new.isEmpty() -> tr("{a} 失效", "a" to old)
            new == id -> tr("{a} 降一级", "a" to old)
            else -> tr("{a} 降为 {b}", "a" to old, "b" to tr(Contract.BY_ID[new]!!.name))
        }
        logNotice("CONTRACT violation ${c.violations}/${c.violationLimit}: ${id.ifEmpty { "-" }} -> ${new.ifEmpty { "-" }}  $why")
        val msg = tr("⚠ 违反合约: {why} · 目标生命值 {n} / {m}", "why" to why, "n" to c.life, "m" to c.violationLimit) +
            "\n" + after + "  ·  " + tr("危机等级 {lv}", "lv" to c.level)
        toast(msg, "error", long = true)   // 违规记录: 黑雾中也照常显示 (error 不遮)
        addViolation(msg)               // 违规记录页 (MECHANICS 8.1): 内容照搬这段提示
        runCatching { comm.jointHpLost(msg) }      // 联合行动: 对方在下一次开始休息 / 合约结束时知道
        if (over) endContract("failed")
        else if (id in Contract.BANS && new.isEmpty()) host.applyNet(false)   // 禁止联网的词条失效: 这一类应用的网络放开
        changed()
    }

    /** 抑制: 用了快速访问. */
    private fun contractQuick() {
        val id = contract.quickCheck()
        if (id.isNotEmpty()) contractViolation(tr("使用了快速访问"), id)
    }

    /** 同步来的合约. */
    fun mergeContract(changes: Map<String, Any?>) {
        contract.merge(changes)
        checkContract()
        host.applyNet(false)            // 别的设备上词条变了 (无言为真失效等): 计划变了才动 VPN
        changed()
    }

    // ---- 断网方式 ----

    /** 联网只看网站名单, 应用名单只管锁定应用 (checkAppLock). 局域网通道在每种计划里都保留 (MECHANICS 15). */
    fun vpnPlan(): VpnPlan {
        if (dm.resetting || net.dead) return VpnPlan.None
        // 开发者模式不断网. 但绑定了其他设备时仍保留一个全部放行的 VPN (只接管 DNS): 没有 VPN 时
        // vivo 等手机一离开 OIT 就把它整个冻结, 别的设备连过来等不到回复 (MECHANICS 15.3)
        if (settings.devMode) return if (hasPeers()) VpnPlan.Dns(false, 0) else VpnPlan.None
        val online = net.online
        val snap = rules.snap
        // 合约的网络禁令 (休息中也算): 乐理之灾 / 无言为真 / 禁游令 / 低帧的诅咒 的应用网络全部屏蔽 (MECHANICS 18.3, 18.6)
        val ban = contract.bannedApps()
        val sites = contract.bannedDomains()          // 这一类的网站也封锁 (联网中也一样)
        // 代理-全屏蔽 (Proxy block-all): 离线时接管 DNS, 所有域名一律拦截 (不看网站名单,
        // 局域网照常, 设备同步要用); 联网中全部放行. 应用名单照样按过滤名单模式锁定应用 (checkAppLock)
        if (netMode() == "adapter")
            return if (online) VpnPlan.Dns(false, 0, blockApps = ban, blockDomains = sites) else VpnPlan.Dns(true, 0, blockAll = true, blockApps = ban, blockDomains = sites)
        // 联网中两种名单模式都全部放行 (MECHANICS 4.1)
        if (online) return VpnPlan.Dns(false, 0, blockApps = ban, blockDomains = sites)
        if (settings.str("FILTER_MODE") == RuleKeys.WHITELIST) {
            // 网站白名单为空 = 什么网站都不能上: 全部流量进 VPN (比按 DNS 拦更彻底)
            if (snap.lists[RuleKeys.WHITE_DOMAINS]!!.isEmpty()) return VpnPlan.BlockAll(keepLan = true)
            return VpnPlan.Dns(true, snap.version, blockApps = ban, blockDomains = sites)
        }
        if (snap.lists[RuleKeys.BLACK_DOMAINS]!!.isEmpty()) return VpnPlan.Dns(false, 0, blockApps = ban, blockDomains = sites)
        return VpnPlan.Dns(true, snap.version, blockApps = ban, blockDomains = sites)
    }

    // ---- 重置 ----

    /** 删除全部数据. 之后由 Host 新建一个 Core, 就像第一次安装. */
    fun eraseEverything() {
        comm.stopWriter()
        comm.voice.close()
        timer.abandon()
        notices.clear()
        dm.resetting = true
        net.release()
        host.applyNet(false)          // 计划是 None: 关掉 VPN, 恢复网络
        behavior.erase()
        dm.eraseAll()
    }
}
