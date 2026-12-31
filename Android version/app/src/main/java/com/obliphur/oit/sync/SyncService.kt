package com.obliphur.oit.sync

import com.obliphur.oit.core.numText
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.File
import java.io.InputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** 和本机数据打交道的部分 (Android 实现见 AndroidLocal.kt). 所有方法都在界面线程里调用. */
interface SyncLocal {
    fun netMode(): String
    fun autoText(): String
    /** 整点记录里这一格的自动填充内容 (行为模式会按小时变, MECHANICS 21). */
    fun autoTextFor(key: String): String = autoText()
    /** 别的设备写的默认自动内容 (Sleeping / 睡眠) 换成本机的语言. */
    fun autoNorm(text: String): String = text
    fun ledger(): JSONObject
    /** {文档: {项: 值}}, 值是 JSONObject / JSONArray / String / Number / null. */
    fun docs(): Map<String, Map<String, Any?>>
    fun apply(doc: String, changes: Map<String, Any?>)
    fun voiceFiles(): Map<String, File> = emptyMap()
    fun voicePlayed(keys: List<String>) {}
    fun voiceReceived(key: String, source: File) {}
    fun voiceTempFile(token: String): File? = null
    fun clearHistory()
    fun status(): JSONObject
    /** 本机刚从自由学习的外出回来, 还没同步上: (开始毫秒, 结束毫秒). 这段时间本机的记录在同步里有优先权 (MECHANICS 21.6). */
    fun awayWindow(): Pair<Long, Long>? = null
    /** 外出设备回来后的首次同步: 它在外出期间的聊天记录优先. */
    fun awayPriority(sender: String, startMs: Long, endMs: Long) {}
    fun pairRequest(req: PairRequest)
    fun changed()
    fun appVersion(): String = ""
    /** 开发者模式: 子端跟着母端. */
    fun devMode(): Boolean = false
    fun setDevMode(on: Boolean) {}
    /** 其他设备直接发来的安装包 (MECHANICS 16): "" = 要, 否则是不要的原因. */
    fun updateWanted(platform: String, version: String): String = "platform"
    fun updateDest(version: String): File? = null
    fun updateReceived(file: File, version: String, from: String) {}
    fun updateFailed(error: String) {}
    /** 绑定的设备请这台设备给它下载新版本并发过去 (它自己从 GitHub 下不动): "" = 好, 否则是原因. */
    fun updateRequested(peerId: String): String = "unsupported"
    /** 别的设备 (名字 name) 重置 / 卸载了, 请本机也清空数据 (MECHANICS 9). */
    fun wipeRequested(wipeId: String, sender: String, name: String, leave: Boolean = false) {}
    /** 别的设备发现本机离线了, 请本机重新启动 OIT (MECHANICS 15.3). */
    fun restartRequested(sender: String, name: String) {}
    fun restartEnabled(): Boolean = true
    /** 本机发现 name 离线了, 向它发了重新启动 OIT 的请求 (status: HTTP 状态). */
    fun restartSent(name: String, status: Int) {}
    /** 文件通道 (MECHANICS 15.6): 设备 who 要发文件过来 (o: name / size / sha256 / token / nonce).
     *  "" = 要 (之后调用 fetchFile 去取), 否则是不要的原因. */
    fun fileOffered(peerId: String, who: String, o: JSONObject): String = "unsupported"
    /** 文件通道: 对方收到了本机发的文件. */
    fun fileDelivered(who: String, name: String) {}
    /** 刻痕的录屏片段 (MECHANICS 18.8): 别的设备发来某个合约 (o.cid) 的片段, 合约主人自动收下合并, 不问用户.
     *  "" = 要 (之后 fetchFile 去取), 否则是不要的原因. */
    fun recOffered(peerId: String, who: String, o: JSONObject): String = "unsupported"
    /** 录像 (MECHANICS 18.8): 别的设备删了某个合约某一路的录像, 本机也删掉. */
    fun recDeleted(cid: String, kind: String) {}
    /** 录像 (MECHANICS 18.8): 别的设备终止了录制, 本机也停 (违反随合约同步). */
    fun recStop(cid: String) {}
    /** 电脑端请求调用手机系统相机拍一张照片并回传；返回 Pair(图片字节?, 错误消息)。 */
    fun takeRemotePhoto(who: String): Pair<ByteArray?, String> = null to "unsupported"
    /** 兼容新协议：携带 request_id 发起远程拍照，可返回 waiting_user_tap 状态。 */
    fun takeRemotePhotoEx(who: String, requestId: String): JSONObject {
        val (bytes, err) = takeRemotePhoto(who)
        val out = JSONObject()
        if (requestId.isNotEmpty()) out.put("request_id", requestId)
        if (bytes != null && bytes.isNotEmpty()) {
            out.put("image_b64", android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP))
        } else {
            out.put("error", err.ifEmpty { "拍照已取消或失败" })
        }
        return out
    }
    /** 课程媒体清单（orig/thumb sha256 列表）。 */
    fun courseMediaInventory(): JSONObject = JSONObject()
    /** 课程媒体静默接收回调，返回 "" 表示接受拉取，"already" 表示本地已有，其他为拒绝原因。 */
    fun courseMediaOffered(peerId: String, who: String, o: JSONObject): String = "unsupported"
    /** 读取待推送的课程媒体队列项（[{sha256, kind, mime}]）。 */
    fun courseMediaPendingPush(): List<JSONObject> = emptyList()
    /** 推送成功后确认移除待推送队列项。 */
    fun courseMediaAckPendingPush(sha256: String, kind: String) {}
    /** 按哈希和槽位读取课程媒体原始字节及 MIME（用于按需拉取和清单补推）。 */
    fun courseMediaRead(sha256: String, kind: String): Pair<ByteArray, String>? = null
    /** 收到远程拍照请求时的扩展入口，带 peerId 与 multi 参数。 */
    fun takeRemotePhotoFromPeer(peerId: String, who: String, requestId: String, multi: Boolean = false): JSONObject =
        takeRemotePhotoEx(who, requestId).apply { if (multi && !has("multi")) put("multi", true) }
    /** 收到对端取消远程拍照请求时的回调。 */
    fun cancelRemotePhoto(peerId: String, requestId: String) {}
}

/** 在界面线程里执行, 等它做完 (同 devsync.MainRunner). post=null 时直接在当前线程执行 (测试用). */
class MainRunner(private val post: ((Runnable) -> Unit)? = null, private val isMain: () -> Boolean = { false }) {
    fun <T> call(fn: () -> T): T {
        if (post == null || isMain()) return fn()
        val latch = java.util.concurrent.CountDownLatch(1)
        val cancelled = java.util.concurrent.atomic.AtomicBoolean(false)
        var ok: T? = null
        var err: Throwable? = null
        post.invoke(Runnable {
            if (cancelled.get()) return@Runnable
            try { ok = fn() } catch (e: Throwable) { err = e } finally { latch.countDown() }
        })
        if (!latch.await(15, TimeUnit.SECONDS)) {
            cancelled.set(true)
            throw IllegalStateException("main thread busy")
        }
        err?.let { throw it }
        @Suppress("UNCHECKED_CAST")
        return ok as T
    }
}

class PairRequest(
    val token: String, val id: String, val name: String, val platform: String,
    val addr: String, val port: Int, val key: ByteArray, val code: String, val mother: String,
) {
    @Volatile var state = "pending"
    val ts = System.currentTimeMillis()
}

class Outgoing(val addr: String, val port: Int) {
    @Volatile var state = "connecting"
    @Volatile var code = ""
    @Volatile var name = ""
    @Volatile var error = ""
}

class Found(val id: String, val name: String, val platform: String, val addr: String, val port: Int,
            val netMode: String, val ts: Long)

/**
 * 设备同步 (MECHANICS 15). 和桌面版 devsync.py 的协议完全一样, 可以互相绑定.
 */
/** 记住"哪台设备已经重置 / 卸载了"多久 (统计只保留本月和上月). */
private const val GONE_KEEP_MS = 62L * 86_400_000
/** 没有绑定、只是别的设备转交过来的设备, 这么久没有新消息就不再显示, 也不再算"离线" (它多半已经卸载了). 同 devsync.STALE_FWD_MS. */
private const val STALE_FWD_MS = 24L * 3_600_000

class SyncService(
    dir: File,
    private val local: SyncLocal,
    private val runner: MainRunner,
    private val platform: String = "android",
    defaultName: String = "Android",
    private val httpPort0: Int = HTTP_PORT,
    private val udpPort: Int = UDP_PORT,
) {
    companion object {
        /** 解除全部绑定要等这么久 (期间可以取消). */
        /** 解除绑定要等这么久 (冷静期, 期间可以取消). */
        const val UNBIND_WAIT_MS = 120 * 3600 * 1000L
        const val UNBIND_FREE = false           // 解除绑定需等待冷静期 120 小时
        /** 解除绑定后还没送到的清空请求, 每隔这么久 (毫秒) 再送一次. */
        const val EVICT_RETRY_MS = 30_000L
        /** 设备离线时请它重新启动 OIT, 连不上就每隔这么久再试一次; 本机连续被动重启时按阶梯退避, 避免 15 分钟节拍无限重启. 同 devsync. */
        const val RESTART_RETRY_MS = 30_000L
        const val RESTART_GAP_MS = 10 * 60_000L
        val RESTART_GAP_STEPS_MS = longArrayOf(RESTART_GAP_MS, 30 * 60_000L, 60 * 60_000L, 120 * 60_000L)
        const val RESTART_STREAK_RESET_MS = 30 * 60_000L
        const val RESTART_HEALTHY_RESET_MS = 10 * 60_000L
        val CMEDIA_BACKOFF_STEPS_MS = longArrayOf(60_000L, 180_000L, 600_000L, 900_000L)
        /** 本机刚打开这么久之内 / 刚和发请求的设备同步成功过这么久之内, 不理重启请求 (本机明明在线). 同 devsync.FRESH_MS / HEALTHY_MS (那边没有重名, 这里 FRESH_MS 已被占用). */
        const val RESTART_FRESH_MS = 90_000L
        const val RESTART_HEALTHY_MS = 30_000L
        /** 记住最近这么多个处理过的清空请求. */
        const val WIPES_KEEP = 50

        fun newWipeId(): String = "${System.currentTimeMillis()}-${SyncCrypto.hex(ByteArray(3).also { SecureRandom().nextBytes(it) })}"

        /** 重置后把留下的同步状态写回去 (数据目录刚被清空). */
        fun writeState(dir: File, state: JSONObject) {
            runCatching { dir.mkdirs(); File(dir, "sync_state.json").writeText(state.toString()) }
        }

        const val PROTO = 1
        const val HTTP_PORT = 17930
        const val UDP_PORT = 17931
        /** 母端每隔这么久向每台子端发一次同步请求. */
        const val SYNC_EVERY_MS = 20_000L
        /** 设备之间直接传的安装包最大多少; 发出的安装包多久之内可以来取. */
        const val UPDATE_MAX = 160L * 1024 * 1024
        const val OFFER_TTL_MS = 1_800_000L
        /** 文件通道 (MECHANICS 15.6) 一次最多传多大. */
        const val FILE_MAX = 1L shl 30
        /** 这么久之内同步过的设备才算"在线" (比较最后操作时间用). */
        const val FRESH_MS = 120_000L
        /** 同步时连不上 (对方不在这个地址) 就去重新找地址, 不必久等; 连上之后等回复: 对方被系统短暂冻结 / Wi-Fi 休眠时
         *  会 8 ~ 20 秒才回, 等得太短会白白算成失败. 同 devsync.SYNC_CONNECT / SYNC_READ. */
        const val SYNC_CONNECT_MS = 5_000
        const val SYNC_READ_MS = 30_000
        /** 设备离线 (Timer 页显示"离线", 这段时间记为空闲, MECHANICS 8.4): 这么久没有它的消息 (同步失败也要等这么久,
         *  只有 HARD_ERRORS 里这几种明确的失败立刻算). 留够三轮同步: 偶尔一次超时 / 对方卡几秒, 下一轮就恢复了, 不该闪一下"离线";
         *  离线的那段仍从最后一次有消息的时刻算起, 真的离线时专注记录不会少记; 只是转交过来的设备再多等一轮. 同 devsync.OFFLINE_MS. */
        const val OFFLINE_MS = 3 * SYNC_EVERY_MS
        const val OFFLINE_FWD_MS = OFFLINE_MS + SYNC_EVERY_MS + 5_000L
        /** 同步失败的原因是"对方拒绝连接" (它的主机开着, 只是 OIT 没在运行): 不必等满 OFFLINE_MS, 这么久没有消息就算离线. 同 devsync.REFUSED_OFFLINE_MS. */
        const val REFUSED_OFFLINE_MS = 25_000L
        /** 对方被卸载了 (MECHANICS 9.2, 同 devsync.GONE_*): 同步端口和联动程序的端口都连续这么久"拒绝连接" (主机在线, 没人听) = 它的 OIT 和联动程序都没了, 本机清空数据并解除绑定. */
        const val GONE_REFUSED_MS = 24L * 3600_000
        const val GONE_GAP_MS = 30L * 60_000
        const val GONE_LINK_PORT = 17940

        /** 同步失败时 (持有 lock): 记下"对方拒绝连接"的这一段 (开始, 最后一次); 别的错误 / 隔太久就重新算. */
        fun noteRefused(q: JSONObject, err: String, now: Long = System.currentTimeMillis()) {
            if (!refused(err)) { q.remove("refused_since"); q.remove("refused_last"); return }
            if (q.optLong("refused_since") == 0L || now - q.optLong("refused_last") > GONE_GAP_MS) q.put("refused_since", now)
            q.put("refused_last", now)
        }

        /** 对方联动程序的端口: "open" 有人听 / "refused" 主机在线但没人听 / "unknown" 超时等别的原因. */
        fun linkPortState(addr: String, port: Int = GONE_LINK_PORT, timeoutMs: Int = 3000): String = try {
            java.net.Socket().use { it.connect(java.net.InetSocketAddress(addr, port), timeoutMs) }
            "open"
        } catch (e: java.net.ConnectException) {
            if (refused(e.message ?: "")) "refused" else "unknown"
        } catch (e: Exception) {
            "unknown"
        }
        fun refused(err: String): Boolean = err.lowercase().let { "refused" in it || "econnrefused" in it }
        /** 同步失败的原因里, 这几种说明对方明确不接受 / 不在线 (不是偶然的网络问题): 不等 OFFLINE_MS, 马上算离线. */
        val HARD_ERRORS = setOf("unpaired", "wipe-pending", "away", "peer-not-proxy", "not-proxy")
        /** 关机 (MECHANICS 15.4): 一台设备最后发来的状态写着"收到关机指令" (off), 或者电量低于这么多 (%, 没在充电) 时突然离线,
         *  算作"关机": 效果和在线一样 (不算离线, 专注不记空闲, 合约不因它失败), 只是不同步. 同 devsync.LOW_BATTERY.
         *  前提是它开着开机自启动 (状态里 auto): 没开 / 开不了的照旧算"离线". */
        const val LOW_BATTERY = 2

        /** 这台设备最后发来的状态: 开着开机自启动 (auto), 并且收到了关机指令 / 电量低于 LOW_BATTERY%. 同 devsync.went_off. */
        fun wentOff(st: JSONObject?): Boolean {
            if (st == null || !st.optBoolean("auto")) return false
            if (st.optBoolean("off")) return true
            if (!st.has("battery") || st.isNull("battery")) return false
            val b = st.optDouble("battery", Double.NaN)
            return !b.isNaN() && b < LOW_BATTERY
        }
        const val PAIR_TIMEOUT_MS = 120_000L
        /** 设置里每台设备各自决定的项, 不同步. */
        val LOCAL_SETTINGS = setOf("NET_MODE", "FILTER_MODE", "FONT_SCALE", "CHIME_WAV",
            "WINDOW_FOCUS_ENABLED", "UPDATE_CHECK", "UPDATE_AUTO", "CONTRACT_THEME",
            "PAGE_THEME_TIMER", "PAGE_THEME_NET", "PAGE_THEME_LOG", "PAGE_THEME_CAL",
            "PAGE_THEME_STATS", "PAGE_THEME_COURSE", "PAGE_THEME_SETTINGS", "PAGE_THEME_COMM",
            "PAGE_THEME_RESET", "PAGE_THEME_PRESCRIPT") + com.obliphur.oit.core.SoundEffects.events.keys

        /** 值的规范文字: 数字一律按 numText, 对象按键排序 (用来判断改没改过). */
        fun canon(v: Any?): String = when (v) {
            null, JSONObject.NULL -> "null"
            is Boolean -> v.toString()
            is Number -> numText(v.toDouble())
            is String -> JSONObject.quote(v)
            is JSONArray -> (0 until v.length()).joinToString(",", "[", "]") { canon(v.opt(it)) }
            is JSONObject -> v.keys().asSequence().sorted().joinToString(",", "{", "}") { "${JSONObject.quote(it)}:${canon(v.opt(it))}" }
            is Map<*, *> -> v.keys.map { it.toString() }.sorted().joinToString(",", "{", "}") { "${JSONObject.quote(it)}:${canon(v[it])}" }
            is Collection<*> -> v.joinToString(",", "[", "]") { canon(it) }
            else -> JSONObject.quote(v.toString())
        }

        fun hash(v: Any?): String =
            SyncCrypto.hex(MessageDigest.getInstance("SHA-256").digest(canon(v).toByteArray())).take(16)

        val H_NONE = hash(null)

        /** 其他设备今天的联网额度用量之和 (只算日期是今天的). */
        fun peerNet(ledgers: List<JSONObject>, date: String): DoubleArray {
            val out = DoubleArray(5)   // used, bonus, tomorrow_used, debt, gift
            // 还停在昨天的设备 (还没跨日 / 跨日后还没同步过来): 按它跨日后的样子算 —— 昨天借的 (明天扣的) 变成今天的欠款,
            // 其余清零. 这样本机一跨日额度就是对的, 不用等那台设备同步. 同 devsync.py 的 peer_net
            val yesterday = runCatching { java.time.LocalDate.parse(date).minusDays(1).toString() }.getOrNull()
            for (l in ledgers) {
                val n = l.optJSONObject("net") ?: continue
                if (yesterday != null && n.optString("date") == yesterday) {
                    out[3] += maxOf(0.0, n.optDouble("tomorrow_used", 0.0))
                    continue
                }
                if (n.optString("date") != date) continue
                listOf("used", "bonus", "tomorrow_used", "debt", "gift").forEachIndexed { i, k -> out[i] += maxOf(0.0, n.optDouble(k, 0.0)) }
            }
            return out
        }
    }

    private val file = File(dir, "sync_state.json")
    private val lock = ReentrantLock()
    /** 写盘串行用 (save() 会从多个线程调用, .tmp 是共用的). 构造时 init 就会调 save(), 所以要在最前面. */
    private val saveLock = Any()
    @Volatile var dead = false
    var port: Int = 0
        private set
    private val incoming = HashMap<String, PairRequest>()
    @Volatile var outgoing: Outgoing? = null
        private set
    val found = java.util.concurrent.ConcurrentHashMap<String, Found>()
    private var server: ServerSocket? = null
    private var udp: DatagramSocket? = null
    private val pool = Executors.newCachedThreadPool()
    private val courseMediaPool = Executors.newFixedThreadPool(2) { r ->
        Thread(r, "oit-cmedia-tx").apply { isDaemon = true }
    }
    private val goneProbeResults = java.util.concurrent.ConcurrentHashMap<String, String>()
    private val goneProbing = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    private fun submitPool(task: () -> Unit) {
        if (dead || pool.isShutdown) return
        try {
            pool.execute(task)
        } catch (_: java.util.concurrent.RejectedExecutionException) {
        }
    }
    private val wake = Object()
    @Volatile private var woken = false
    /** 正在和哪些设备同步 (同一台设备不同时跑两轮). */
    private val busy = HashSet<String>()
    /** 对端相对本机的时钟偏移（peer_ts - local_now_ms，限 TS_SKEW_MS），仅驻留内存。 */
    private val clockOffsets = HashMap<String, Double>()
    private val courseMediaSending = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()
    private val courseMediaBackoff = java.util.concurrent.ConcurrentHashMap<String, Pair<Int, Long>>()
    private val courseMediaSem = java.util.concurrent.Semaphore(2)
    /** 每台设备离线的时间段 {id: [[开始毫秒, 结束毫秒 (-1 = 还在离线)], …]}, 只在内存里 (MECHANICS 8.4). */
    private val offline = HashMap<String, MutableList<LongArray>>()
    /** 这次打开程序 (开始同步) 的时刻. */
    val startedMs = System.currentTimeMillis()
    private val state: JSONObject = load()

    init {
        if (state.optJSONObject("device") == null) {
            state.put("device", JSONObject().put("id", SyncCrypto.hex(ByteArray(6).also { SecureRandom().nextBytes(it) }))
                .put("name", defaultName))
            save()
        }
    }

    // ---- 存档 ----

    private fun recordClockOffset(peerId: String, peerTs: Long) {
        if (peerId.isEmpty() || peerTs <= 0L) return
        val limit = SyncCrypto.TS_SKEW_MS.toDouble()
        val raw = (peerTs - System.currentTimeMillis()).toDouble().coerceIn(-limit, limit)
        lock.withLock {
            val prev = clockOffsets[peerId]
            clockOffsets[peerId] = if (prev == null) raw else prev * 0.7 + raw * 0.3
        }
    }

    private fun peerOffset(peerId: String): Double =
        if (peerId.isEmpty()) 0.0 else lock.withLock { clockOffsets[peerId] ?: 0.0 }

    private fun adjPeerTs(peerId: String, ts: Long): Long =
        if (ts <= 0L) ts else (ts - peerOffset(peerId)).toLong()

    private fun load(): JSONObject {
        val d = try { JSONObject(file.readText()) } catch (e: Exception) { JSONObject() }
        for (k in listOf("peers", "track", "ledgers", "status", "gone", "wipe_out", "unbinds", "evict_out")) if (d.optJSONObject(k) == null) d.put(k, JSONObject())
        if (d.optJSONArray("wipes_seen") == null) d.put("wipes_seen", JSONArray())
        d.remove("unbind_at")                   // 旧版本 Reset 页的"解除所有绑定"计划: 已经去掉了
        return d
    }

    private fun save() {
        if (dead) return
        synchronized(saveLock) {
            // 快照在状态锁里取 (保证一致和先后顺序), JSON 序列化之后的写文件 / fsync 都在锁外.
            // 以前整段都在 lock 里: 同步线程一写盘, 界面线程的 peers() / deviceStates() 就跟着卡住.
            val json = lock.withLock { state.toString() }
            try {
                val tmp = File(file.path + ".tmp")
                tmp.writeText(json)
                if (!tmp.renameTo(file)) { file.delete(); tmp.renameTo(file) }
            } catch (_: Exception) {
            }
        }
    }

    val myId: String get() = state.getJSONObject("device").getString("id")
    val myName: String get() = state.getJSONObject("device").optString("name", "Android")

    fun peers(): Map<String, JSONObject> = lock.withLock {
        val p = state.getJSONObject("peers")
        p.keys().asSequence().associateWith { JSONObject(p.getJSONObject(it).toString()) }
    }

    private fun proxyOk() = try { local.netMode() == "proxy" } catch (e: Exception) { false }

    fun deviceInfo(): JSONObject = JSONObject().put("id", myId).put("name", myName).put("platform", platform)
        .put("version", local.appVersion())
        .put("port", port).put("net_mode", local.netMode()).put("v", PROTO)

    private fun info(): JSONObject = runner.call { deviceInfo() }

    // ---- 启动 / 停止 ----

    fun start() {
        for (p in httpPort0 until httpPort0 + 10) {
            try {
                server = ServerSocket().apply { reuseAddress = true; bind(InetSocketAddress(p)) }
                port = p
                break
            } catch (_: Exception) {
            }
        }
        server?.let { s -> Thread({ acceptLoop(s) }, "oit-sync-http").apply { isDaemon = true }.start() }
        try {
            udp = DatagramSocket(null).apply {
                reuseAddress = true; broadcast = true; soTimeout = 1000; bind(InetSocketAddress(udpPort))
            }
            Thread({ udpLoop() }, "oit-sync-udp").apply { isDaemon = true }.start()
        } catch (_: Exception) {
            udp = null
        }
        Thread({ syncLoop() }, "oit-sync").apply { isDaemon = true }.start()
    }

    fun stop() {
        dead = true
        syncNow()
        runCatching { server?.close() }
        runCatching { udp?.close() }
        pool.shutdownNow()
        courseMediaPool.shutdownNow()
    }

    // ---- 发现 ----

    private fun udpLoop() {
        val buf = ByteArray(4096)
        while (!dead) {
            val pk = DatagramPacket(buf, buf.size)
            try {
                udp!!.receive(pk)
            } catch (e: java.net.SocketTimeoutException) {
                continue
            } catch (e: Exception) {
                if (dead) return
                Thread.sleep(1000); continue
            }
            val msg = try { JSONObject(String(pk.data, 0, pk.length, Charsets.UTF_8)) } catch (e: Exception) { continue }
            if (msg.optString("id") == myId) continue
            when (msg.optString("oit")) {
                "discover" -> try {
                    val reply = info().put("oit", "here").toString().toByteArray()
                    udp!!.send(DatagramPacket(reply, reply.size, pk.address, pk.port))
                } catch (_: Exception) {
                }
                "here" -> noteFound(msg, pk.address.hostAddress ?: "")
            }
        }
    }

    fun noteFound(msg: JSONObject, ip: String) {
        val f = Found(msg.optString("id"), msg.optString("name", "?"), msg.optString("platform", "?"), ip,
            msg.optInt("port", HTTP_PORT), msg.optString("net_mode"), System.currentTimeMillis())
        if (f.id.isEmpty()) return
        found[f.id] = f
        lock.withLock {
            for (o in listOf(state.getJSONObject("peers").optJSONObject(f.id), state.optJSONObject("evict_out")?.optJSONObject(f.id))) o?.let {
                if (it.optString("addr") != ip || it.optInt("port") != f.port) { it.put("addr", ip).put("port", f.port) }
            }
        }
    }

    private fun broadcastTargets(): Set<InetAddress> {
        val out = mutableSetOf(InetAddress.getByName("255.255.255.255"))
        try {
            for (ni in NetworkInterface.getNetworkInterfaces()) {
                if (!ni.isUp || ni.isLoopback) continue
                for (ia in ni.interfaceAddresses) ia.broadcast?.let { out.add(it) }
            }
        } catch (_: Exception) {
        }
        return out
    }

    /** 广播找一下同一局域网里的 OIT (阻塞 waitMs). */
    fun discover(waitMs: Long = 2500): List<Found> {
        val msg = JSONObject().put("oit", "discover").put("id", myId).put("v", PROTO).toString().toByteArray()
        DatagramSocket().use { s ->
            s.broadcast = true
            s.soTimeout = 300
            for (t in broadcastTargets()) runCatching { s.send(DatagramPacket(msg, msg.size, t, udpPort)) }
            val end = System.currentTimeMillis() + waitMs
            val buf = ByteArray(4096)
            while (System.currentTimeMillis() < end) {
                val pk = DatagramPacket(buf, buf.size)
                try { s.receive(pk) } catch (e: java.net.SocketTimeoutException) { continue } catch (e: Exception) { break }
                val m = try { JSONObject(String(pk.data, 0, pk.length, Charsets.UTF_8)) } catch (e: Exception) { continue }
                if (m.optString("oit") == "here" && m.optString("id") != myId) noteFound(m, pk.address.hostAddress ?: "")
            }
        }
        val now = System.currentTimeMillis()
        return found.values.filter { now - it.ts < 60_000 }
    }

    // ---- HTTP (只实现用得到的那一点) ----

    private fun readLine(i: InputStream, maxLength: Int = Int.MAX_VALUE): String {
        val sb = StringBuilder()
        while (true) {
            val c = i.read()
            if (c < 0 || c == '\n'.code) break
            check(sb.length < maxLength)
            if (c != '\r'.code) sb.append(c.toChar())
        }
        return sb.toString()
    }

    /** request=true: 读的是请求. 请求没有 Content-Length 时请求体长度是 0 —— 以前一律读到连接关闭,
     *  电脑发来的 GET (不带 Content-Length) 就卡到超时, 绑定时一直显示 timed out.
     *  响应没有 Content-Length 时才读到连接关闭. */
    private fun readMessage(i: InputStream, request: Boolean = false, bounded: Boolean = false): Triple<String, Map<String, String>, ByteArray> {
        val lineLimit = if (bounded) 8192 else Int.MAX_VALUE
        val first = readLine(i, lineLimit)
        // Orchestra 错误只看状态码，不依赖旧版 PC 是否携带 JSON 或 Content-Length。
        if (bounded && first.split(' ').getOrNull(1) != "200") return Triple(first, emptyMap(), ByteArray(0))
        val headers = HashMap<String, String>()
        var lines = 0
        while (true) {
            if (bounded) check(++lines <= 64)
            val l = readLine(i, lineLimit)
            if (l.isEmpty()) break
            val c = l.indexOf(':')
            if (c > 0) headers[l.substring(0, c).trim().lowercase()] = l.substring(c + 1).trim()
        }
        val n = headers["content-length"]?.toIntOrNull() ?: if (request) 0 else -1
        if (bounded) check(n in 0..8_000_000)
        val body = if (n >= 0) {
            if (n > 8_000_000) throw IllegalStateException("too large")
            val b = ByteArray(n)
            var off = 0
            while (off < n) {
                val r = i.read(b, off, n - off)
                if (r < 0) break
                off += r
            }
            if (bounded) check(off == n)
            b
        } else i.readBytes()
        return Triple(first, headers, body)
    }

    private fun http(addr: String, port: Int, method: String, path: String, body: JSONObject?, timeoutMs: Int = 6000,
                     readTimeoutMs: Int = timeoutMs, socket: Socket? = null): Pair<Int, JSONObject> {
        (socket ?: Socket()).use { s ->
            s.connect(InetSocketAddress(addr, port), timeoutMs)
            s.soTimeout = readTimeoutMs
            val data = body?.toString()?.toByteArray(Charsets.UTF_8) ?: ByteArray(0)
            val head = "$method $path HTTP/1.1\r\nHost: $addr:$port\r\nContent-Type: application/json\r\n" +
                "Content-Length: ${data.size}\r\nConnection: close\r\n\r\n"
            s.getOutputStream().apply { write(head.toByteArray()); write(data); flush() }
            val (status, _, raw) = readMessage(BufferedInputStream(s.getInputStream()), bounded = socket != null)
            val code = status.split(" ").getOrNull(1)?.toIntOrNull() ?: 0
            val obj = try { if (raw.isEmpty()) JSONObject() else JSONObject(String(raw, Charsets.UTF_8)) } catch (e: Exception) { JSONObject() }
            return code to obj
        }
    }

    /** 仅取已完成配对的 PC。断开、重置或重新绑定时不再接收旧连接上的回复。 */
    internal fun orchestraPeer(id: String): JSONObject? = lock.withLock {
        val peer = state.getJSONObject("peers").optJSONObject(id) ?: return null
        if (dead || id.isBlank() || peer.opt("platform") != "windows" || peer.optBoolean("init") ||
            state.optJSONObject("wipe_out")?.has(id) == true) return null
        val key = peer.opt("key") as? String ?: return null
        if (key.length != 64 || !key.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) return null
        if ((peer.opt("addr") as? String).isNullOrBlank() || peer.optInt("port") !in 1..65535) return null
        JSONObject(peer.toString())
    }

    internal fun orchestraPost(peer: JSONObject, envelope: JSONObject, socket: Socket) =
        http(peer.getString("addr"), peer.getInt("port"), "POST", "/oit/v1/orchestra", envelope, 3000, 6000, socket)

    private fun acceptLoop(s: ServerSocket) {
        while (!dead) {
            val c = try { s.accept() } catch (e: Exception) { if (dead) return else continue }
            try {
                pool.execute { serve(c) }
            } catch (e: Exception) {
                runCatching { c.close() }
            }
        }
    }

    private fun serve(c: Socket) {
        c.use {
            try {
                c.soTimeout = 10_000
                val (first, _, raw) = readMessage(BufferedInputStream(c.getInputStream()), request = true)
                val parts = first.split(" ")
                val method = parts.getOrNull(0) ?: ""
                val path = parts.getOrNull(1) ?: ""
                val body = try { if (raw.isEmpty()) JSONObject() else JSONObject(String(raw, Charsets.UTF_8)) } catch (e: Exception) { JSONObject() }
                val ip = c.inetAddress.hostAddress ?: ""
                if (method == "GET" && path.startsWith("/oit/v1/file/")) {
                    val token = path.substringAfterLast('/')
                    val fo = fileOffers[token]?.takeIf { it.expires > System.currentTimeMillis() }
                    if (fo != null) serveStream(c, fo) else serveFile(c, offerFile(token))
                    return@use
                }
                val (code, out) = when {
                    method == "GET" && path == "/oit/v1/hello" -> 200 to info()
                    method == "GET" && path.startsWith("/oit/v1/pair/") -> pairStatus(path.substringAfterLast('/'))
                    method == "POST" && path == "/oit/v1/pair" -> onPair(body, ip)
                    method == "POST" && path == "/oit/v1/sync" -> onSync(body)
                    method == "POST" && path == "/oit/v1/unpair" -> onUnpair(body)
                    method == "POST" && path == "/oit/v1/wipe" -> onWipe(body)
                    method == "POST" && path == "/oit/v1/restart" -> onRestart(body)
                    method == "POST" && path == "/oit/v1/offer" -> onOffer(body)
                    method == "POST" && path == "/oit/v1/want" -> onWant(body)
                    method == "POST" && path == "/oit/v1/send" -> onSend(body)
                    method == "POST" && path == "/oit/v1/got" -> onGot(body)
                    method == "POST" && path == "/oit/v1/recdel" -> onRecDel(body)
                    method == "POST" && path == "/oit/v1/recstop" -> onRecStop(body)
                    method == "POST" && path == "/oit/v1/photo" -> onPhoto(body)
                    method == "POST" && path == "/oit/v1/media_want" -> onMediaWant(body)
                    else -> 404 to JSONObject().put("error", "not found")
                }
                val data = out.toString().toByteArray(Charsets.UTF_8)
                val reason = if (code == 200) "OK" else "Error"
                c.getOutputStream().apply {
                    write(("HTTP/1.1 $code $reason\r\nContent-Type: application/json\r\nContent-Length: ${data.size}\r\n" +
                        "Connection: close\r\n\r\n").toByteArray())
                    write(data)
                    flush()
                }
            } catch (_: Exception) {
            }
        }
    }

    // ---- 安装包直接发给其他设备 (MECHANICS 16) ----

    private val offers = java.util.concurrent.ConcurrentHashMap<String, Pair<File, Long>>()

    private fun offerFile(token: String): File? =
        offers[token]?.takeIf { it.second > System.currentTimeMillis() && it.first.isFile }?.first

    private fun serveFile(c: Socket, f: File?) {
        val out = c.getOutputStream()
        if (f == null) {
            val d = "{\"error\":\"not found\"}".toByteArray()
            out.write(("HTTP/1.1 404 Error\r\nContent-Type: application/json\r\nContent-Length: ${d.size}\r\n" +
                "Connection: close\r\n\r\n").toByteArray())
            out.write(d)
            out.flush()
            return
        }
        c.soTimeout = 60_000
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: ${f.length()}\r\n" +
            "Connection: close\r\n\r\n").toByteArray())
        f.inputStream().use { it.copyTo(out, 65536) }
        out.flush()
    }

    // ---- 文件通道 (MECHANICS 15.6): 把文件 / 图片发给一台绑定的设备 ----

    private class FileOffer(val name: String, val size: Long, val open: () -> java.io.InputStream,
                            val fk: ByteArray, val nonce: ByteArray, val expires: Long,
                            val quiet: Boolean = false)

    private val fileOffers = java.util.concurrent.ConcurrentHashMap<String, FileOffer>()

    /** 文件通道: 内容加密后发. */
    private fun serveStream(c: Socket, fo: FileOffer) {
        c.soTimeout = 60_000
        val out = c.getOutputStream()
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: ${fo.size}\r\n" +
            "Connection: close\r\n\r\n").toByteArray())
        var off = 0L
        fo.open().use { inp ->
            val buf = ByteArray(65536)
            while (true) {
                val n = inp.read(buf)
                if (n < 0) break
                SyncCrypto.fileXor(fo.fk, fo.nonce, off, buf, n)
                out.write(buf, 0, n)
                off += n
            }
        }
        out.flush()
    }

    /** 先发签名的说明 (文件名, 大小, SHA-256, 取件码, nonce), 对方同意后来取 (内容加密传).
     *  open: 每次调用打开一次文件. 返回 "sent", 或对方不要的原因 ("old" = 对方的 OIT 太旧). 在后台线程里调用. */
    /** 合约录像 (MECHANICS 18.8): 发给别的设备. cid = 合约 id, kind = camera / screen, final = 是不是合并好的最终录像. */
    fun sendFile(peerId: String, file: File, cid: String = "", kind: String = "", final: Boolean = false,
                 voice: String = "", courseMedia: JSONObject? = null): String =
        sendFile(peerId, file.name, file.length(), cid, kind, final, voice, courseMedia) { file.inputStream() }

    fun sendFile(peerId: String, name: String, size: Long, cid: String = "", kind: String = "", final: Boolean = false,
                 voice: String = "", courseMedia: JSONObject? = null,
                 open: () -> java.io.InputStream): String {
        val p = peers()[peerId] ?: return "unpaired"
        // 真正的大小以读到的字节数为准 (内容提供者报的 size 常常缺失 / 不准, 不能据此判"文件过大")
        val md = MessageDigest.getInstance("SHA-256")
        var n = 0L
        try {
            open().use { inp ->
                val buf = ByteArray(65536)
                while (true) {
                    val r = inp.read(buf)
                    if (r < 0) break
                    md.update(buf, 0, r)
                    n += r
                }
            }
        } catch (e: Exception) {
            return "size"
        }
        if (n <= 0 || n > FILE_MAX) return "size"
        val k = SyncCrypto.unhex(p.getString("key"))
        val token = SyncCrypto.hex(ByteArray(16).also { SecureRandom().nextBytes(it) })
        val nonce = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val now = System.currentTimeMillis()
        val isCourseMedia = courseMedia != null && courseMedia.optString("sha256").isNotBlank()
        val isQuiet = voice.isNotEmpty() || cid.isNotEmpty() || isCourseMedia
        fileOffers.entries.removeAll { it.value.expires < now }
        fileOffers[token] = FileOffer(name, n, open, SyncCrypto.fileKey(k), nonce, now + OFFER_TTL_MS, isQuiet)
        val send = JSONObject().put("name", name).put("size", n)
            .put("sha256", SyncCrypto.hex(md.digest())).put("token", token).put("nonce", SyncCrypto.hex(nonce))
        if (cid.isNotEmpty()) {
            send.put("cid", cid).put("kind", if (kind == "camera") "camera" else "screen")
            if (final) send.put("final", true)
        }
        if (voice.isNotEmpty()) send.put("voice", voice)
        if (isCourseMedia && courseMedia != null) {
            val sha = courseMedia.optString("sha256").trim().lowercase()
            val slot = if (courseMedia.optString("kind").trim().lowercase() == "thumb") "thumb" else "orig"
            val mime = courseMedia.optString("mime").trim().lowercase().take(64)
            send.put("course_media", JSONObject().put("sha256", sha).put("kind", slot).put("mime", mime))
        }
        val env = SyncCrypto.seal(k, myId, JSONObject().put("send", send))
        val (st, reply) = try {
            http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/send", env, 10_000)
        } catch (e: Exception) {
            fileOffers.remove(token)
            throw e
        }
        if (st == 404) { fileOffers.remove(token); return "old" }
        if (st == 401) { fileOffers.remove(token); throw IllegalStateException("unpaired") }
        if (st != 200) { fileOffers.remove(token); throw IllegalStateException(reply.optString("error", "HTTP $st")) }
        if (!reply.optBoolean("ok")) {
            fileOffers.remove(token)
            return if (reply.optString("why") == "already") "sent" else reply.optString("why", "declined")
        }
        if (isQuiet && reply.optBoolean("ok")) {
            val waitSec = when {
                isCourseMedia -> 10L
                cid.isNotEmpty() -> 90L
                else -> 35L
            }
            val end = System.nanoTime() + TimeUnit.SECONDS.toNanos(waitSec)
            var got = false
            while (!dead && System.nanoTime() < end && peers().containsKey(peerId)) {
                if (!fileOffers.containsKey(token)) { got = true; break }
                Thread.sleep(100)
            }
            if (!got) fileOffers.remove(token)
            if ((cid.isNotEmpty() || isCourseMedia) && !got) return "timeout"
        }
        return "sent"
    }

    /** 删掉某个合约某一路合并好的录像时, 通知所有绑定设备也删 (MECHANICS 18.8). 后台线程里调用. */
    fun delRecording(cid: String, kind: String) {
        val c = cid.filter { it.isLetterOrDigit() }.take(24)
        val k = if (kind == "camera") "camera" else "screen"
        for ((_, p) in peers()) {
            val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId,
                JSONObject().put("recdel", JSONObject().put("cid", c).put("kind", k)))
            runCatching { http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/recdel", env, 5_000) }
        }
    }

    /** 终止整个录制过程 (MECHANICS 18.8): 通知所有绑定设备停止录像 (违反随合约同步). 后台线程里调用. */
    fun stopRecording(cid: String) {
        val c = cid.filter { it.isLetterOrDigit() }.take(24)
        for ((_, p) in peers()) {
            val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId,
                JSONObject().put("recstop", JSONObject().put("cid", c)))
            runCatching { http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/recstop", env, 5_000) }
        }
    }

    private fun onRecStop(env: JSONObject): Pair<Int, JSONObject> {
        val id = env.optString("from")
        val p = peers()[id] ?: return 401 to JSONObject().put("error", "unpaired")
        val raw = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env).getJSONObject("recstop") } catch (e: Exception) {
            return 400 to JSONObject().put("error", "bad-request")
        }
        val cid = raw.optString("cid").filter { it.isLetterOrDigit() }.take(24)
        runCatching { runner.call { local.recStop(cid) } }
        return 200 to JSONObject().put("ok", true)
    }

    private fun onPhoto(env: JSONObject): Pair<Int, JSONObject> {
        val id = env.optString("from")
        val p = peers()[id] ?: return 401 to JSONObject().put("error", "unpaired")
        val k = SyncCrypto.unhex(p.getString("key"))
        val req = try { SyncCrypto.unseal(k, env) } catch (_: Exception) {
            return 400 to JSONObject().put("error", "bad-request")
        }
        val who = p.optString("name", id)
        val reqId = req.optString("request_id").ifBlank { req.optString("session_id") }.trim().take(64)
        val multi = req.optBoolean("multi", false)
        if (req.optBoolean("cancel", false)) {
            runCatching { local.cancelRemotePhoto(id, reqId) }
            val cancelledPayload = JSONObject().put("ok", true).put("cancelled", true)
            if (reqId.isNotEmpty()) {
                cancelledPayload.put("request_id", reqId)
                if (req.has("session_id")) cancelledPayload.put("session_id", reqId)
            }
            return 200 to SyncCrypto.seal(k, myId, cancelledPayload)
        }
        val payload = try {
            local.takeRemotePhotoFromPeer(id, who, reqId, multi)
        } catch (e: Exception) {
            JSONObject().put("error", e.message ?: "拍照失败")
        }
        if (reqId.isNotEmpty() && !payload.has("request_id")) payload.put("request_id", reqId)
        if (req.has("session_id") && reqId.isNotEmpty() && !payload.has("session_id")) payload.put("session_id", reqId)
        if (multi && !payload.has("multi")) payload.put("multi", true)
        return 200 to SyncCrypto.seal(k, myId, payload)
    }

    /** 对端按需拉取课程媒体（带鉴权，单次上限 20 条，触发后台静默推送）。 */
    private fun onMediaWant(env: JSONObject): Pair<Int, JSONObject> {
        val pid = env.optString("from")
        val p = peers()[pid] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        } catch (_: Exception) {
            return 400 to JSONObject().put("error", "bad-request")
        }
        val wantArr = body.optJSONArray("want") ?: body.optJSONArray("media_want")
            ?: return 400 to JSONObject().put("error", "bad-request")
        val items = mutableListOf<Pair<String, String>>()
        val hex64 = Regex("^[0-9a-f]{64}$")
        val maxItems = minOf(wantArr.length(), 20)
        for (i in 0 until maxItems) {
            when (val raw = wantArr.opt(i)) {
                is String -> {
                    val sha = raw.trim().lowercase()
                    if (hex64.matches(sha)) items.add(sha to "orig")
                }
                is JSONObject -> {
                    val sha = raw.optString("sha256").ifBlank { raw.optString("hash") }.trim().lowercase()
                    val kind = if (raw.optString("kind").trim().lowercase() == "thumb") "thumb" else "orig"
                    if (hex64.matches(sha)) items.add(sha to kind)
                }
            }
        }
        val queued = pushCourseMediaTasks(pid, items, ackPending = false)
        return 200 to JSONObject().put("ok", true).put("queued", queued)
    }

    private fun onRecDel(env: JSONObject): Pair<Int, JSONObject> {
        val id = env.optString("from")
        val p = peers()[id] ?: return 401 to JSONObject().put("error", "unpaired")
        val raw = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env).getJSONObject("recdel") } catch (e: Exception) {
            return 400 to JSONObject().put("error", "bad-request")
        }
        val cid = raw.optString("cid").filter { it.isLetterOrDigit() }.take(24)
        val kind = if (raw.optString("kind") == "camera") "camera" else "screen"
        if (cid.isNotEmpty()) runCatching { runner.call { local.recDeleted(cid, kind) } }
        return 200 to JSONObject().put("ok", true)
    }

    private fun onSend(env: JSONObject): Pair<Int, JSONObject> {
        val bad = 400 to JSONObject().put("error", "bad-request")
        val id = env.optString("from")
        val p = peers()[id] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        val o = body.optJSONObject("send") ?: return bad
        val size = o.optLong("size")
        val hex32 = Regex("[0-9a-f]{32}")
        if (size <= 0 || size > FILE_MAX || !Regex("[0-9a-f]{64}").matches(o.optString("sha256")) ||
            !hex32.matches(o.optString("token")) || !hex32.matches(o.optString("nonce"))) return bad
        val clean = JSONObject().put("name", SyncCrypto.safeName(o.optString("name"))).put("size", size)
            .put("sha256", o.optString("sha256")).put("token", o.optString("token")).put("nonce", o.optString("nonce"))
        if (o.has("voice")) {
            val key = o.optString("voice")
            if (!Regex("[0-9a-f]{64}/[0-9a-f]{64}").matches(key)) return bad
            val why = receiveVoice(id, key, clean)
            return 200 to JSONObject().put("ok", why.isEmpty()).put("why", why)
        }
        // 课程答题图片静默通道：存入 CourseMediaStore，不弹“收到文件”提示
        val cmRaw = o.optJSONObject("course_media")
        if (cmRaw != null) {
            val sha = cmRaw.optString("sha256").trim().lowercase()
            if (!Regex("[0-9a-f]{64}").matches(sha)) return bad
            val kind = if (cmRaw.optString("kind").trim().lowercase() == "thumb") "thumb" else "orig"
            val mime = cmRaw.optString("mime").trim().lowercase().take(64)
            clean.put("course_media", JSONObject().put("sha256", sha).put("kind", kind).put("mime", mime))
            val why = try {
                runner.call { local.courseMediaOffered(id, p.optString("name", "?"), clean) }
            } catch (e: Exception) {
                return 503 to JSONObject().put("error", e.message)
            }
            return 200 to JSONObject().put("ok", why.isEmpty()).put("why", why)
        }
        // 合约录像 (18.8): 带 cid 的发给 recOffered (自动收下), 不走 fileOffered (不问用户存到哪里)
        val cid = o.optString("cid").filter { it.isLetterOrDigit() }.take(24)
        if (cid.isNotEmpty()) {
            clean.put("cid", cid).put("kind", if (o.optString("kind") == "camera") "camera" else "screen")
            if (o.optBoolean("final")) clean.put("final", true)
        }
        val why = try {
            runner.call { if (cid.isNotEmpty()) local.recOffered(id, p.optString("name", "?"), clean)
                          else local.fileOffered(id, p.optString("name", "?"), clean) }
        } catch (e: Exception) {
            return 503 to JSONObject().put("error", e.message)
        }
        return 200 to if (why.isEmpty()) JSONObject().put("ok", true) else JSONObject().put("ok", false).put("why", why)
    }

    /** 在后台线程里调用: 到发来说明的那台设备上取文件, 解密, 核对大小和 SHA-256, 写到 dest; 告诉对方收到了.
     *  出错时删掉 dest, 抛出异常. */
    fun fetchFile(peerId: String, o: JSONObject, dest: File) {
        val p = peers()[peerId] ?: throw IllegalStateException("unpaired")
        val k = SyncCrypto.unhex(p.getString("key"))
        val fk = SyncCrypto.fileKey(k)
        val nonce = SyncCrypto.unhex(o.getString("nonce"))
        val size = o.getLong("size")
        val md = MessageDigest.getInstance("SHA-256")
        var n = 0L
        // 先写临时文件, 校验通过再换上 (同名的旧文件 —— 例如对方重发的同一个片段 —— 传输失败时保留原样)
        val tmp = File(dest.path + ".part")
        try {
            Socket().use { s ->
                s.connect(InetSocketAddress(p.getString("addr"), p.getInt("port")), 6000)
                s.soTimeout = 30_000
                s.getOutputStream().apply {
                    write("GET /oit/v1/file/${o.getString("token")} HTTP/1.1\r\nHost: oit\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray())
                    flush()
                }
                val inp = BufferedInputStream(s.getInputStream())
                val status = readLine(inp)
                while (readLine(inp).isNotEmpty()) { /* 跳过响应头 */ }
                if (status.split(" ").getOrNull(1) != "200") throw IllegalStateException(status)
                tmp.outputStream().use { out ->
                    val buf = ByteArray(65536)
                    while (true) {
                        val r = inp.read(buf)
                        if (r < 0) break
                        if (n + r > size) throw IllegalStateException("size mismatch")
                        SyncCrypto.fileXor(fk, nonce, n, buf, r)
                        n += r
                        md.update(buf, 0, r)
                        out.write(buf, 0, r)
                    }
                }
            }
            if (n != size || SyncCrypto.hex(md.digest()) != o.getString("sha256")) throw IllegalStateException("checksum mismatch")
            if (dest.exists()) dest.delete()
            if (!tmp.renameTo(dest)) throw IllegalStateException("rename")
        } catch (e: Exception) {
            tmp.delete()
            throw e
        }
        runCatching {                    // 告诉对方收到了 (旧版本不认, 不要紧)
            val env = SyncCrypto.seal(k, myId, JSONObject().put("got", JSONObject().put("token", o.getString("token"))))
            http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/got", env, 5_000)
        }
    }

    private fun onGot(env: JSONObject): Pair<Int, JSONObject> {
        val p = peers()[env.optString("from")] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        val token = body.optJSONObject("got")?.optString("token") ?: return 400 to JSONObject().put("error", "bad-request")
        fileOffers.remove(token)?.let { fo ->
            if (!fo.quiet) runCatching { runner.call { local.fileDelivered(p.optString("name", "?"), fo.name) } }
        }
        return 200 to JSONObject().put("ok", true)
    }

    /** 把安装包发给一台设备: 先发签名的说明 (平台, 版本, 大小, SHA-256, 取件码), 对方再来取文件, 取到后核对.
     *  返回 "sent", 或对方不要的原因. 在后台线程里调用. */
    fun offerUpdate(peerId: String, file: File, platform: String, version: String): String {
        val p = peers()[peerId] ?: return "unpaired"
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { inp ->
            val buf = ByteArray(65536)
            while (true) {
                val n = inp.read(buf)
                if (n < 0) break
                md.update(buf, 0, n)
            }
        }
        val token = SyncCrypto.hex(ByteArray(16).also { SecureRandom().nextBytes(it) })
        val now = System.currentTimeMillis()
        offers.entries.removeAll { it.value.second < now }
        offers[token] = file to (now + OFFER_TTL_MS)
        val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId, JSONObject().put("offer", JSONObject()
            .put("platform", platform).put("version", version).put("sha256", SyncCrypto.hex(md.digest()))
            .put("size", file.length()).put("token", token).put("name", file.name)))
        val (st, reply) = http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/offer", env, 10_000)
        if (st == 401) throw IllegalStateException("unpaired")
        if (st != 200) throw IllegalStateException(reply.optString("error", "HTTP $st"))
        return if (reply.optBoolean("ok")) "sent" else reply.optString("why", "declined")
    }

    /** 请一台绑定的设备给这台下载新版本并发过来 (它那里也许能连上 GitHub, 例如电脑开着代理).
     *  对方下载好后用 offer 发过来. 返回 "asked", 或对方不肯的原因 ("old" = 对方的 OIT 太旧, 不认这个请求). 在后台线程里调用. */
    fun requestUpdate(peerId: String): String {
        val p = peers()[peerId] ?: return "unpaired"
        val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId, JSONObject().put("want", JSONObject()
            .put("platform", "android").put("version", local.appVersion())))
        val (st, reply) = http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/want", env, 10_000)
        if (st == 404) return "old"
        if (st == 401) throw IllegalStateException("unpaired")
        if (st != 200) throw IllegalStateException(reply.optString("error", "HTTP $st"))
        return if (reply.optBoolean("ok")) "asked" else reply.optString("why", "declined")
    }

    private fun onWant(env: JSONObject): Pair<Int, JSONObject> {
        val id = env.optString("from")
        val p = peers()[id] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        body.optJSONObject("want") ?: return 400 to JSONObject().put("error", "bad-request")
        val why = try { runner.call { local.updateRequested(id) } } catch (e: Exception) {
            return 503 to JSONObject().put("error", e.message)
        }
        return 200 to if (why.isEmpty()) JSONObject().put("ok", true) else JSONObject().put("ok", false).put("why", why)
    }

    private fun onOffer(env: JSONObject): Pair<Int, JSONObject> {
        val bad = 400 to JSONObject().put("error", "bad-request")
        val p = peers()[env.optString("from")] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        val o = body.optJSONObject("offer") ?: return bad
        val size = o.optLong("size")
        if (size <= 0 || size > UPDATE_MAX || !Regex("[0-9a-f]{64}").matches(o.optString("sha256")) ||
            !Regex("[0-9a-f]{32}").matches(o.optString("token"))) return bad
        val why = try { runner.call { local.updateWanted(o.optString("platform"), o.optString("version")) } } catch (e: Exception) {
            return 503 to JSONObject().put("error", e.message)
        }
        if (why.isNotEmpty()) return 200 to JSONObject().put("ok", false).put("why", why)
        pool.execute { fetchUpdate(p, o) }
        return 200 to JSONObject().put("ok", true)
    }

    /** 后台线程: 到发来说明的那台设备上取安装包, 核对大小和 SHA-256 后交给本机安装. */
    private fun fetchUpdate(p: JSONObject, o: JSONObject) {
        var dest: File? = null
        try {
            val d = runner.call { local.updateDest(o.optString("version")) } ?: throw IllegalStateException("no place to save")
            dest = d
            val size = o.optLong("size")
            val md = MessageDigest.getInstance("SHA-256")
            var n = 0L
            Socket().use { s ->
                s.connect(InetSocketAddress(p.getString("addr"), p.getInt("port")), 6000)
                s.soTimeout = 30_000
                s.getOutputStream().apply {
                    write("GET /oit/v1/file/${o.optString("token")} HTTP/1.1\r\nHost: oit\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray())
                    flush()
                }
                val inp = BufferedInputStream(s.getInputStream())
                val status = readLine(inp)
                while (readLine(inp).isNotEmpty()) { /* 跳过响应头 */ }
                if (status.split(" ").getOrNull(1) != "200") throw IllegalStateException(status)
                d.outputStream().use { out ->
                    val buf = ByteArray(65536)
                    while (true) {
                        val r = inp.read(buf)
                        if (r < 0) break
                        n += r
                        if (n > size) throw IllegalStateException("size mismatch")
                        md.update(buf, 0, r)
                        out.write(buf, 0, r)
                    }
                }
            }
            if (n != size || SyncCrypto.hex(md.digest()) != o.optString("sha256")) throw IllegalStateException("checksum mismatch")
        } catch (e: Exception) {
            dest?.delete()
            val err = e.message ?: e.javaClass.simpleName
            runCatching { runner.call { local.updateFailed(err) } }
            return
        }
        val got = dest ?: return
        runCatching { runner.call { local.updateReceived(got, o.optString("version"), p.optString("name", "?")) } }
    }

    fun hello(addr: String, port: Int = HTTP_PORT): JSONObject {
        val (st, d) = http(addr, port, "GET", "/oit/v1/hello", null, 3000)
        if (st != 200) throw IllegalStateException("HTTP $st")
        return d
    }

    // ---- 绑定: 发起方 ----

    fun startPairing(addr: String, port: Int, motherIsMe: Boolean) {
        val o = Outgoing(addr, port)
        outgoing = o
        submitPool { pairWorker(o, motherIsMe) }
    }

    fun cancelPairing() {
        outgoing?.state = "cancelled"
    }

    private fun pairWorker(o: Outgoing, motherIsMe: Boolean) {
        try {
            if (!runner.call { proxyOk() }) throw IllegalStateException("not-proxy")
            val (x, pub) = SyncCrypto.keypair()
            val req = info().put("pub", pub.toString(16)).put("mother", if (motherIsMe) "me" else "you")
            val (st, d) = http(o.addr, o.port, "POST", "/oit/v1/pair", req)
            if (st != 200) throw IllegalStateException(d.optString("error", "HTTP $st"))
            val k = SyncCrypto.shared(x, d.getString("pub"))
            val token = d.getString("token")
            o.code = SyncCrypto.pairCode(k)
            o.name = d.optString("name", "?")
            o.state = "waiting"
            val deadline = System.currentTimeMillis() + PAIR_TIMEOUT_MS
            var misses = 0
            while (System.currentTimeMillis() < deadline && o.state == "waiting" && !dead) {
                Thread.sleep(1500)
                // Wi-Fi 偶尔丢一两个包: 等对方确认的这两分钟里, 连续几次连不上才算失败
                val r = try {
                    http(o.addr, o.port, "GET", "/oit/v1/pair/$token", null, 4000).second.also { misses = 0 }
                } catch (e: java.io.IOException) {
                    if (++misses >= 5) throw e
                    continue
                }
                when (r.optString("state")) {
                    "rejected" -> { o.state = "rejected"; return }
                    "accepted" -> {
                        if (r.optString("proof") != SyncCrypto.acceptProof(k, token)) throw IllegalStateException("bad proof")
                        val peerId = d.getString("id")
                        val mother = if (motherIsMe) myId else peerId
                        runner.call { addPeer(peerId, d.optString("name", "?"), d.optString("platform", "?"), o.addr, o.port, k, mother) }
                        o.state = "accepted"
                        if (mother != myId) initAfterAccept(peerId)
                        return
                    }
                }
            }
            if (o.state == "waiting") o.state = "timeout"
        } catch (e: Exception) {
            o.error = e.message ?: e.javaClass.simpleName
            o.state = "error"
        }
    }

    private fun addPeer(id: String, name: String, platform: String, addr: String, port: Int, k: ByteArray, mother: String) {
        lock.withLock {
            state.getJSONObject("gone").remove(id)          // 解除过又重新绑定
            state.getJSONObject("peers").put(id, JSONObject().put("name", name).put("platform", platform)
                .put("addr", addr).put("port", port).put("key", SyncCrypto.hex(k)).put("mother", mother)
                .put("paired_at", System.currentTimeMillis()).put("last_ok", 0).put("last_err", "")
                // 本机是子端: 用母端的内容初始化之前不参加普通同步
                .put("init", mother != myId))
        }
        save()
        local.changed()
    }

    // ---- 绑定: 被请求方 ----

    private fun onPair(body: JSONObject, ip: String): Pair<Int, JSONObject> {
        if (!runner.call { proxyOk() }) return 409 to JSONObject().put("error", "not-proxy")
        if (body.optString("net_mode") != "proxy") return 409 to JSONObject().put("error", "peer-not-proxy")
        val peerId = body.optString("id")
        val (x, pub) = SyncCrypto.keypair()
        val k = try { SyncCrypto.shared(x, body.getString("pub")) } catch (e: Exception) {
            return 400 to JSONObject().put("error", "bad request")
        }
        if (peerId.isEmpty()) return 400 to JSONObject().put("error", "bad request")
        val token = SyncCrypto.hex(ByteArray(8).also { SecureRandom().nextBytes(it) })
        val mother = if (body.optString("mother") == "me") peerId else myId
        val req = PairRequest(token, peerId, body.optString("name", "?"), body.optString("platform", "?"), ip,
            body.optInt("port", HTTP_PORT), k, SyncCrypto.pairCode(k), mother)
        synchronized(incoming) {
            incoming.entries.removeAll { System.currentTimeMillis() - it.value.ts > PAIR_TIMEOUT_MS + 30_000 }
            incoming[token] = req
        }
        runCatching { runner.call { local.pairRequest(req) } }
        return 200 to JSONObject().put("id", myId).put("name", myName).put("platform", platform)
            .put("pub", pub.toString(16)).put("token", token)
    }

    private fun pairStatus(token: String): Pair<Int, JSONObject> {
        val r = synchronized(incoming) { incoming[token] } ?: return 404 to JSONObject().put("state", "unknown")
        val out = JSONObject().put("state", r.state)
        if (r.state == "accepted") out.put("proof", SyncCrypto.acceptProof(r.key, token))
        return 200 to out
    }

    /** 界面线程: 用户在提示窗里接受 / 拒绝了绑定请求. */
    fun answerPairing(token: String, accept: Boolean): Boolean {
        val r = synchronized(incoming) { incoming[token] } ?: return false
        if (r.state != "pending") return false
        if (!accept) { r.state = "rejected"; return true }
        addPeer(r.id, r.name, r.platform, r.addr, r.port, r.key, r.mother)
        r.state = "accepted"
        // 本机是子端: 主动向母端要初始化的内容. 本机是母端: 等子端来要 —— 这时发起方 (子端) 可能还没
        // 查到"已接受", 马上同步过去只会得到 401 (以前会显示"同步失败: unpaired")
        if (r.mother != myId) submitPool { initAfterAccept(r.id) }
        return true
    }

    /** 本机是子端, 刚接受了绑定: 向母端要初始化的内容.
     *  发起方要等下一次查询 (每 1.5 秒) 才知道已经接受, 在那之前它还不认识本机, 会回 401 ——
     *  以前只试一次, 失败后要等 20 秒的下一轮, 这期间一直显示"同步失败: unpaired". */
    private fun initAfterAccept(peerId: String) {
        repeat(12) {
            if (dead || peerId !in peers()) return
            if (trySync(peerId, init = true, quiet = true) == true) return
            Thread.sleep(1500)
        }
        trySync(peerId, init = true)             // 还不行就照常记下原因, 交给定时同步
    }

    // ---- 解除绑定 ----

    /** 解除绑定, 并删掉本机保留的对方的数据 (账, 状态). 一律记进 gone 并转告其他设备 (同 devsync.unpair):
     *  以前只有 forget (对方重置 / 卸载了) 时才记, 手动解除的设备 —— 例如没有先解除绑定就卸载了 OIT 的那台 ——
     *  它的状态会被其他设备 (或解除前已经发出的那一轮同步) 送回来, 之后一直显示"离线", 却不在绑定列表里, 再也解除不掉.
     *  forget 保留给旧的调用方, 现在和不带它一样. */
    @Suppress("UNUSED_PARAMETER")
    fun unpair(peerId: String, notify: Boolean = true, forget: Boolean = false) {
        val p = lock.withLock {
            state.getJSONObject("ledgers").remove(peerId)
            state.getJSONObject("status").remove(peerId)
            state.getJSONObject("gone").put(peerId, System.currentTimeMillis())
            state.getJSONObject("peers").remove(peerId) as? JSONObject
        }
        save()
        local.changed()
        if (p != null && notify) submitPool {
            runCatching {
                val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId, JSONObject().put("unpair", true))
                http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/unpair", env, 3000)
            }
        }
    }

    /** 告诉一台设备: 本机解除了和它的绑定 (它只删掉这条绑定, 数据不动). 返回 HTTP 状态, 连不上 0. */
    private fun unpairTo(p: JSONObject, timeoutMs: Int): Int = try {
        val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId, JSONObject().put("unpair", true))
        http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/unpair", env, timeoutMs).first
    } catch (e: Exception) { 0 }

    private fun onUnpair(env: JSONObject): Pair<Int, JSONObject> {
        val from = env.optString("from")
        val p = peers()[from] ?: return 200 to JSONObject()
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        runner.call { unpair(from, notify = false, forget = body.optBoolean("forget")) }
        return 200 to JSONObject()
    }

    // ---- 清空数据 (重置 / 卸载, MECHANICS 9, 15.1), 同 devsync ----

    /** 这个清空请求以前处理过吗; 没有就记下 (转告来转告去只处理一次). */
    fun sawWipe(wipeId: String): Boolean {
        lock.withLock {
            val seen = state.getJSONArray("wipes_seen")
            if ((0 until seen.length()).any { seen.optString(it) == wipeId }) return true
            seen.put(wipeId)
            while (seen.length() > WIPES_KEEP) seen.remove(0)
        }
        save()
        return false
    }

    /** 请一台设备清空数据 (unpair: 同时解除和本机的绑定). 返回 HTTP 状态 (连不上 0; 404 = 不认识清空请求的旧版本).
     *  leave: 本机解除了和它的绑定 (15.1): 只重置它自己 (清空数据), 不再转告其他设备. */
    private fun wipeTo(p: JSONObject, wipeId: String, unpair: Boolean, timeoutMs: Int, leave: Boolean = false): Int = try {
        val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId,
            JSONObject().put("wipe", wipeId).put("unpair", unpair).put("leave", leave))
        http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/wipe", env, timeoutMs).first
    } catch (e: Exception) { 0 }

    /** 重置 (unpair = false): 请每台绑定的设备 (exclude 除外) 清空数据, 绑定不动; 连不上 / 旧版本的记进 wipe_out,
     *  下次连上时先送到, 送到之前不合并它的数据. 卸载 (unpair = true): 同时解除和本机的绑定; 旧版本退回旧的做法
     *  (只解除绑定, 删掉本机的数据). 在后台线程里调用, 最多等 timeoutMs. */
    fun sendWipe(wipeId: String, exclude: String? = null, unpair: Boolean = false, timeoutMs: Int = 3000) {
        sawWipe(wipeId)
        val all = peers().filterKeys { it != exclude }
        val ok = java.util.concurrent.ConcurrentHashMap<String, Boolean>()
        val threads = all.map { (id, p) ->
            Thread {
                var st = wipeTo(p, wipeId, unpair, timeoutMs)
                if (st == 404 && unpair) st = runCatching {
                    val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId,
                        JSONObject().put("unpair", true).put("forget", true))
                    http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/unpair", env, timeoutMs).first
                }.getOrDefault(0)
                ok[id] = st == 200
            }.apply { isDaemon = true; start() }
        }
        val end = System.currentTimeMillis() + timeoutMs
        for (t in threads) t.join(maxOf(1L, end - System.currentTimeMillis()))
        if (!unpair) {
            lock.withLock { for (id in all.keys) if (ok[id] != true) state.getJSONObject("wipe_out").put(id, wipeId) }
            save()
        }
    }

    /** 重置后留下的同步状态: 本机的 id, 绑定 (密钥, 地址), 已删除的设备, 没送到的清空请求, 解除绑定的计划.
     *  账, 状态, 修改时间全部清掉. wipedBy: 是哪台设备请本机清空的 (重开后提示).
     *  leave: 是别的设备解除了和本机的绑定 (15.1): 只重置本机, 和其他设备的绑定照样留着 (只用来重开后提示). */
    fun keptState(wipedBy: String = "", leave: Boolean = false, unbound: String = ""): JSONObject = lock.withLock {
        val peers = JSONObject()
        val src = state.getJSONObject("peers")
        for (k in src.keys()) peers.put(k, JSONObject(src.getJSONObject(k).toString()).put("last_err", "").put("init", false)
            .also { it.remove("refused_since"); it.remove("refused_last") })
        val d = JSONObject().put("device", JSONObject(state.getJSONObject("device").toString())).put("peers", peers)
            .put("track", JSONObject()).put("ledgers", JSONObject()).put("status", JSONObject())
            .put("gone", JSONObject(state.getJSONObject("gone").toString()))
            .put("wipe_out", JSONObject(state.getJSONObject("wipe_out").toString()))
            .put("wipes_seen", JSONArray(state.getJSONArray("wipes_seen").toString()))
            .put("unbinds", JSONObject(state.getJSONObject("unbinds").toString()))
            .put("evict_out", JSONObject(state.getJSONObject("evict_out").toString()))
        if (wipedBy.isNotEmpty()) {
            d.put("wiped_by", wipedBy)
            if (leave) d.put("wiped_leave", true)
        }
        if (unbound.isNotEmpty()) d.put("unbound_from", unbound)      // 本机解除了和它们的绑定, 清空了本机的数据 (重开后提示)
        d
    }

    /** 重开后: 本机解除了和哪些设备的绑定 (名字, 逗号分隔; 只提示一次). */
    fun popUnboundFrom(): String {
        val who = lock.withLock { (state.remove("unbound_from") as? String) ?: "" }
        if (who.isNotEmpty()) save()
        return who
    }

    /** 重开后: (是哪台设备请本机清空了数据, 是不是它解除了和本机的绑定) (只提示一次). */
    fun popWipedBy(): Pair<String, Boolean> {
        val (who, leave) = lock.withLock {
            ((state.remove("wiped_by") as? String) ?: "") to (state.remove("wiped_leave") as? Boolean ?: false)
        }
        if (who.isNotEmpty()) save()
        return who to leave
    }

    /** 把没送到的清空请求送过去. true 送到了. */
    private fun deliverWipe(peerId: String, p: JSONObject): Boolean {
        val wid = lock.withLock { state.getJSONObject("wipe_out").optString(peerId) }
        if (wid.isEmpty()) return true
        if (wipeTo(p, wid, false, 4000) != 200) return false
        lock.withLock { state.getJSONObject("wipe_out").remove(peerId) }
        save()
        return true
    }

    private fun onWipe(env: JSONObject): Pair<Int, JSONObject> {
        val from = env.optString("from")
        val p = peers()[from] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        val wid = body.optString("wipe")
        if (wid.isEmpty()) return 400 to JSONObject().put("error", "bad-request")
        val name = p.optString("name").ifEmpty { "?" }
        val leave = body.optBoolean("leave")
        if (body.optBoolean("unpair")) runner.call { unpair(from, notify = false) }
        lock.withLock { state.getJSONObject("wipe_out").remove(from) }   // 它自己也清空了
        if (!sawWipe(wid)) runner.call { local.wipeRequested(wid, from, name, leave) }
        return 200 to JSONObject()
    }

    // ---- 设备离线时请它重新启动 OIT (MECHANICS 15.3, 同 devsync) ----

    private val restartTry = java.util.concurrent.ConcurrentHashMap<String, LongArray>()     // id → [上次发的时刻, 已有回应 (1)]
    private val restartOn = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    /** 测试里可以改的 RESTART_FRESH_MS / RESTART_HEALTHY_MS. */
    @Volatile internal var restartFreshMs = RESTART_FRESH_MS
    @Volatile internal var restartHealthyMs = RESTART_HEALTHY_MS

    internal fun restartTo(p: JSONObject, timeoutMs: Int): Int = try {
        val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId, JSONObject().put("restart", true))
        http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/restart", env, timeoutMs).first
    } catch (e: Exception) { 0 }

    private fun restartCooldownMs(streak: Int): Long =
        if (streak <= 0) RESTART_GAP_MS
        else RESTART_GAP_STEPS_MS[(streak - 1).coerceAtMost(RESTART_GAP_STEPS_MS.lastIndex)]

    internal fun restartStreak(): Int = lock.withLock { state.optInt("restart_streak", 0) }
    internal fun setRestartAtForTest(atMs: Long) = lock.withLock { state.put("restart_at", atMs) }

    /** 同步成功时: 若距上次被动重启已过稳定窗口，清零连续重启退避计数。 */
    internal fun noteRestartRecovered(now: Long): Boolean = lock.withLock {
        val streak = state.optInt("restart_streak", 0)
        val lastAt = state.optLong("restart_at", 0L)
        if (streak <= 0 || (lastAt > 0L && now - lastAt < RESTART_HEALTHY_RESET_MS)) return@withLock false
        state.put("restart_streak", 0)
        true
    }

    /** 子端平时不主动向母端同步; 发 restart 前先主动尝试同步一次，避免本机入站被系统拦截时误杀在线母端。 */
    internal var trySyncBeforeRestart: (String, JSONObject) -> Boolean = { peerId, p ->
        if (p.optString("mother") == myId || p.optBoolean("init")) false
        else runCatching { trySync(peerId, init = false, quiet = true) != false }.getOrDefault(false)
    }

    /** 每秒: 绑定的设备离线了 (15.3 的判定; 关机 / 断网 / 版本较低 / 对方明确不接受的不算), 马上向它发"重新启动 OIT"的请求;
     *  子端在发请求前会先尝试主动同步一次 (防止本机入站被挡导致的单向假离线误杀母端);
     *  连不上 (0) 就每 RESTART_RETRY_MS 再试, 有回应 (不管是什么) 就不再发, 直到它回来后再次离线.
     *  hold: 本机正在外出 (外出期间的设备不算离线). 刚打开 OIT 时还没同步过的设备要等一轮同步再说. */
    fun checkRestart(hold: Boolean) {
        if (!local.restartEnabled()) { restartTry.clear(); return }
        if (hold || dead) return
        val warm = System.currentTimeMillis() - startedMs >= OFFLINE_MS + SYNC_EVERY_MS
        val ps = peers()
        for (d in deviceStates()) {
            val p = ps[d.id] ?: continue
            if (d.online) { if (d.seen >= startedMs) restartOn.add(d.id); restartTry.remove(d.id); continue }     // 本机这次打开之后收到过它的消息才算
            if (d.outdated || d.err in setOf("unpaired", "wipe-pending", "away", "main thread busy") || !(warm || d.id in restartOn)) continue
            val t = restartTry.getOrPut(d.id) { longArrayOf(0L, 0L) }
            val now = System.currentTimeMillis()
            if (t[1] == 1L || now - t[0] < RESTART_RETRY_MS) continue
            t[0] = now
            pool.execute {
                if (!local.restartEnabled()) return@execute
                if (trySyncBeforeRestart(d.id, p)) {
                    return@execute
                }
                val st = restartTo(p, 4000)
                if (st != 0) {
                    t[1] = 1L
                    runCatching { runner.call { local.restartSent(p.optString("name").ifEmpty { "?" }, st) } }
                }
            }
        }
    }

    private fun onRestart(env: JSONObject): Pair<Int, JSONObject> {
        val from = env.optString("from")
        val p = peers()[from] ?: return 401 to JSONObject().put("error", "unpaired")
        val body = try { SyncCrypto.unseal(SyncCrypto.unhex(p.getString("key")), env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        if (!body.optBoolean("restart")) return 400 to JSONObject().put("error", "bad-request")
        if (!local.restartEnabled()) return 200 to JSONObject().put("ignored", "disabled")
        val now = System.currentTimeMillis()
        val (lastAt, prevStreak) = lock.withLock {
            state.optLong("restart_at") to state.optInt("restart_streak", 0)
        }
        val gap = restartCooldownMs(prevStreak)
        if (lastAt > 0L && now - lastAt < gap) return 200 to JSONObject().put("ignored", "recent")
        if (now - startedMs < restartFreshMs) return 200 to JSONObject().put("ignored", "fresh")
        if (p.optString("last_err").isEmpty() && now - p.optLong("last_ok") < restartHealthyMs) return 200 to JSONObject().put("ignored", "healthy")
        val streak = if (lastAt > 0L && now - lastAt >= maxOf(gap * 2L, RESTART_STREAK_RESET_MS)) 0 else prevStreak
        lock.withLock {
            state.put("restart_at", now)
            state.put("restart_streak", streak + 1)
        }
        save()
        try {
            runner.call { local.restartRequested(from, p.optString("name").ifEmpty { "?" }) }
        } catch (e: Exception) {
            return 503 to JSONObject().put("error", e.message ?: "busy")
        }
        return 200 to JSONObject()
    }

    // ---- 解除绑定 (MECHANICS 15.1): 冷静期 120 小时, 期间可以取消; 到时间后解除, 并清空本机的全部数据, 不影响对方的数据 (同 devsync) ----

    /** 计划解除和这台设备的绑定的时刻 (毫秒), 没有计划时 null. */
    fun unbindAt(peerId: String): Long? = lock.withLock { state.getJSONObject("unbinds").optLong(peerId).takeIf { it > 0 } }

    /** 开始解除绑定的冷静期. 对方已经解除了和本机的绑定 (或重置过, 同步失败: unpaired) 时直接解除, 不用等.
     *  返回是不是直接解除了. */
    fun requestUnbind(peerId: String): Boolean {
        val p = peers()[peerId] ?: return false
        if (p.optString("last_err") == "unpaired") {
            unpair(peerId, notify = false)
            return true
        }
        // 无代价解绑: 计划就是"现在", 下一次 checkUnbind (每 5 秒) 马上解除, 界面上也不会写 120 小时后的时刻
        lock.withLock { state.getJSONObject("unbinds").put(peerId, System.currentTimeMillis() + (if (UNBIND_FREE) 0 else UNBIND_WAIT_MS)) }
        save()
        return false
    }

    fun cancelUnbind(peerId: String) {
        lock.withLock { state.getJSONObject("unbinds").remove(peerId) }
        save()
    }

    /** 本机上次给每台设备送解除绑定后的清空请求的时刻 (只记在内存里). */
    private val evictTry = java.util.concurrent.ConcurrentHashMap<String, Long>()

    /** 每 5 秒: 冷静期到了的解除绑定 —— 解除, 并通知那台设备 (它只是少了一条绑定, 数据不动); 调用方要重置本机 (清空本机的数据).
     *  对方离线时通知留在 evict_out, 每 EVICT_RETRY_MS 再送, 直到送到 (或 GONE_KEEP_MS 之后放弃).
     *  返回这次解除了的设备的名字. */
    fun checkUnbind(): List<String> {
        val now = System.currentTimeMillis()
        val done = mutableListOf<String>()
        val plans = lock.withLock { JSONObject(state.getJSONObject("unbinds").toString()) }
        for (id in plans.keys()) {
            if (now < plans.optLong(id) && !UNBIND_FREE) continue
            val p = peers()[id]
            lock.withLock {
                state.getJSONObject("unbinds").remove(id)
                if (p != null) state.getJSONObject("evict_out").put(id, JSONObject().put("key", p.optString("key"))
                    .put("addr", p.optString("addr")).put("port", p.optInt("port")).put("name", p.optString("name", "?"))
                    .put("since", now))
            }
            if (p != null) {
                unpair(id, notify = false)
                done.add(p.optString("name").ifEmpty { "?" })
            }
            save()
        }
        deliverEvicts(now)
        return done
    }

    private val goneTry = HashMap<String, Long>()
    internal fun stateForTest(): JSONObject = state
    internal fun resetGoneTryForTest() = goneTry.clear()

    /** 每 5 秒: 绑定的设备连续 GONE_REFUSED_MS 都"拒绝连接" (同步端口和联动程序的端口都是) = 它被卸载了: 解除和它的绑定, 返回名字 (调用方清空本机, 和 checkUnbind 一样). */
    fun checkGone(hold: Boolean = false, linkState: ((String) -> String)? = null): List<String> {
        // 外出 (hold: 外出期间可以关掉 OIT, 联动程序也不启动它) / 对方关机 (收到关机指令 / 没电) 或断网 (换成了 Adapter) 的时候不算, 记录清掉, 回来后重新算 24 小时
        fun reset(id: String? = null) = lock.withLock {
            val ps = state.getJSONObject("peers")
            for (k in ps.keys()) if (id == null || k == id) ps.optJSONObject(k)?.also { it.remove("refused_since"); it.remove("refused_last") }
        }
        if (hold || dead) { reset(); return emptyList() }
        val now = System.currentTimeMillis()
        val done = mutableListOf<String>()
        val states = deviceStates().associateBy { it.id }
        val onMain = runCatching { android.os.Looper.myLooper() == android.os.Looper.getMainLooper() }.getOrDefault(false)
        for ((id, p) in peers()) {
            val dv = states[id]
            if (dv != null && (dv.off || dv.netOff)) { reset(id); continue }
            val since = p.optLong("refused_since"); val last = p.optLong("refused_last")
            if (since == 0L || now - last > GONE_GAP_MS || last - since < GONE_REFUSED_MS) continue
            val st = if (linkState != null) {
                if (now - (goneTry[id] ?: 0L) < 60_000) continue
                goneTry[id] = now
                linkState(p.optString("addr"))
            } else if (onMain) {
                val cached = goneProbeResults.remove(id)
                if (cached != null) {
                    cached
                } else {
                    if (now - (goneTry[id] ?: 0L) < 60_000 || !goneProbing.add(id)) continue
                    goneTry[id] = now
                    val addr = p.optString("addr")
                    submitPool {
                        try {
                            goneProbeResults[id] = linkPortState(addr)
                        } finally {
                            goneProbing.remove(id)
                        }
                    }
                    continue
                }
            } else {
                if (now - (goneTry[id] ?: 0L) < 60_000) continue
                goneTry[id] = now
                linkPortState(p.optString("addr"))
            }
            if (st == "open") { lock.withLock { state.getJSONObject("peers").optJSONObject(id)?.also { it.remove("refused_since"); it.remove("refused_last") } }; continue }
            if (st != "refused") continue
            unpair(id, notify = false)
            done.add(p.optString("name").ifEmpty { "?" })
            save()
        }
        return done
    }

    /** 把解除绑定后还没送到的通知 (只解除绑定, 不清空对方的数据) 送过去 (后台线程). */
    private fun deliverEvicts(now: Long) {
        val out = lock.withLock { JSONObject(state.getJSONObject("evict_out").toString()) }
        for (id in out.keys()) {
            val e = out.getJSONObject(id)
            if (now - e.optLong("since", now) > GONE_KEEP_MS) {
                lock.withLock { state.getJSONObject("evict_out").remove(id) }
                save()
                continue
            }
            if (now - (evictTry[id] ?: 0L) < EVICT_RETRY_MS) continue
            evictTry[id] = now
            submitPool {
                val st = unpairTo(e, 4000)
                if (st == 200 || st == 401) {        // 送到了 / 它已经不认识本机 (重置过, 或者自己解除了)
                    lock.withLock { state.getJSONObject("evict_out").remove(id) }
                    save()
                }
            }
        }
    }

    /** 其他设备从 Adapter 断网回来了: (设备 id, 开始毫秒, 结束毫秒), 取出后清空 (本机据此处理自己记录里的重叠, 15.5). */
    fun popAdapterBack() = popIntervals("adapter_back")

    /** 其他设备刚从自由学习的外出回来: (设备 id, 开始毫秒, 结束毫秒), 取出后清空 (本机据此处理自己记录里的重叠, MECHANICS 21.6). */
    fun popAwayPrio() = popIntervals("away_prio")

    // 取出与清空仍为同一次操作。save() 先拿写盘锁再取快照，不能持有状态锁调用它。
    private fun popIntervals(field: String): List<Triple<String, Long, Long>> {
        val intervals = lock.withLock {
            val o = state.optJSONObject(field) ?: return emptyList()
            val out = o.keys().asSequence().mapNotNull { k ->
                o.optJSONArray(k)?.let { Triple(k, it.optLong(0), it.optLong(1)) }
            }.toList()
            if (out.isNotEmpty()) state.put(field, JSONObject())
            out
        }
        if (intervals.isNotEmpty()) save()
        return intervals
    }

    /** 收到关机指令 (MECHANICS 15.4): 和每台绑定的设备同步一轮 (子端平时不主动发), 让它们知道本机关机了.
     *  在后台线程里调用 (同步要用界面线程拼内容), 最多等 timeoutMs. */
    fun pushFinal(timeoutMs: Long = 3000) {
        val ids = peers().filterValues { !it.optBoolean("init") }.keys.toList()
        val threads = ids.map { id -> Thread { runCatching { syncWith(id) } }.apply { isDaemon = true; start() } }
        val end = System.currentTimeMillis() + timeoutMs
        for (t in threads) t.join(maxOf(1L, end - System.currentTimeMillis()))
    }

    /** 重置 / 卸载前: 让每台绑定的设备解除绑定, 并删掉它们保留的本机的数据 (账, 状态);
     *  它们再转告各自绑定的设备 (见 gone). 在后台线程里调用, 最多等 timeoutMs. */
    fun forgetMe(timeoutMs: Int = 3000) {
        val all = peers().values.toList()
        val threads = all.map { p ->
            Thread {
                runCatching {
                    val env = SyncCrypto.seal(SyncCrypto.unhex(p.getString("key")), myId,
                        JSONObject().put("unpair", true).put("forget", true))
                    http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/unpair", env, timeoutMs)
                }
            }.apply { isDaemon = true; start() }
        }
        val end = System.currentTimeMillis() + timeoutMs
        for (t in threads) t.join(maxOf(1L, end - System.currentTimeMillis()))
    }

    // ---- 文档 ----

    private fun track(doc: String): JSONObject = state.getJSONObject("track").optJSONObject(doc)
        ?: JSONObject().also { state.getJSONObject("track").put(doc, it) }

    /** 本机文档 + 每一项的修改时间. 和上一次相比变了的项, 修改时间记为现在. */
    private fun stamp(localDocs: Map<String, Map<String, Any?>>): Map<String, Map<String, Pair<Long, Any?>>> {
        val now = System.currentTimeMillis()
        val out = HashMap<String, Map<String, Pair<Long, Any?>>>()
        for ((doc, kv) in localDocs) {
            val t = track(doc)
            for ((key, v) in kv) {
                val h = hash(v)
                val cur = t.optJSONArray(key)
                if (cur == null || cur.optString(0) != h) t.put(key, JSONArray().put(h).put(now))
            }
            for (key in t.keys().asSequence().toList()) {
                if (key !in kv && t.getJSONArray(key).optString(0) != H_NONE) t.put(key, JSONArray().put(H_NONE).put(now))
            }
            out[doc] = t.keys().asSequence().associateWith { t.getJSONArray(it).optLong(1) to kv[it] }
        }
        return out
    }

    /** 这一项算不算外出期间会改到的内容: 计时器此刻的状态, 和与外出重叠的那些小时的整点记录. */
    private fun inAway(doc: String, key: String, win: Pair<Long, Long>): Boolean {
        if (doc == "timer") return key == "live"
        if (doc != "hours") return false
        return runCatching {
            val p = key.split("/")
            val h0 = java.time.LocalDate.parse(p[0]).atStartOfDay().plusHours(p[1].toLong())
                .atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()
            h0 < win.second && h0 + 3_600_000L > win.first
        }.getOrDefault(false)
    }

    /** 状态里的 away: [开始毫秒, 结束毫秒]. */
    private fun awayWin(v: Any?): Pair<Long, Long>? {
        val a = v as? JSONArray ?: return null
        val x = a.optLong(0); val y = a.optLong(1)
        return if (y > x && x > 0) x to y else null
    }

    /** winR: 发来的这台设备刚从自由学习的外出回来 (MECHANICS 21.6), winL: 本机刚回来 —— 外出期间 (结束之前) 改过的
     *  计时器状态 / 整点记录, 回来的设备有优先权. */
    private fun wins(doc: String, key: String, mt: Long, v: Any?, cur: Pair<Long, Any?>,
                     winR: Pair<Long, Long>? = null, winL: Pair<Long, Long>? = null): Boolean {
        if (doc == "hours") {
            // 超时自动记录的内容永远让位给自己填写的内容 (行为模式按小时有不同的自动内容)
            val auto = local.autoTextFor(key)
            // 同步进来的睡眠 / 外出账会先进入 peer ledger, 使 autoTextFor(key)
            // 在合并这一格时发生变化. 本机原先由默认 AUTO_TEXT 自动填的内容
            // (例如「分心」) 也仍然是自动内容, 不能因此被误判成手工填写.
            val baseAuto = local.autoText()
            val autoNames = setOf(local.autoNorm(auto), local.autoNorm(baseAuto))
            val rAuto = local.autoNorm(v?.toString() ?: "") in autoNames
            val lAuto = local.autoNorm(cur.second?.toString() ?: "") in autoNames
            val lHas = cur.second != null && cur.second.toString().isNotEmpty()
            val rHas = v != null && v.toString().isNotEmpty()
            if (rAuto && lHas && !lAuto) return false
            if (lAuto && rHas && !rAuto) return true
        }
        if (doc == "prescript") {
            // 指令: 已经结束的记录 / 结算过的奖励永远盖过进行中的, 其他按修改时间
            fun done(x: Any?) = x is JSONObject && (x.optString("result").isNotEmpty() || x.optBoolean("settled", false))
            if (done(v) != done(cur.second)) return done(v)
        }
        if (winR != null && winL == null && inAway(doc, key, winR) && cur.first <= winR.second) return true    // 它刚回来
        if (winL != null && winR == null && inAway(doc, key, winL) && mt <= winL.second) return false         // 本机刚回来
        return mt > cur.first
    }

    private fun wire(v: Any?): Any = when (v) {
        null -> JSONObject.NULL
        is Map<*, *> -> JSONObject(v)
        is Collection<*> -> JSONArray(v)
        else -> v
    }

    private val voiceSending = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()
    private val voiceReceiving = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    private fun voiceInventory(): JSONObject = JSONObject().apply {
        for ((key, file) in local.voiceFiles()) {
            val played = File(file.path + ".played").isFile
            put(key, JSONObject().put("audio", file.isFile).put("played", played))
        }
    }

    /** 清单随快照走，缺失的 MP3 复用加密文件通道，传输失败下轮重试。 */
    private fun sendVoices(peerId: String, snap: JSONObject) {
        val remote = snap.optJSONObject("voices") ?: return
        if (!voiceSending.add(peerId)) return
        Thread {
            try {
                val files = runner.call { local.voiceFiles() }
                for ((key, file) in files) {
                    if (dead || !peers().containsKey(peerId)) break
                    if (remote.optJSONObject(key)?.optBoolean("audio") == false && file.isFile) {
                        runCatching { sendFile(peerId, file, voice = key) }
                    }
                }
            } finally { voiceSending.remove(peerId) }
        }.apply { isDaemon = true; name = "oit-voice-sync" }.start()
    }

    /** 复用加密文件通道异步推送课程媒体（并发上限 2），支持待推队列与按清单补推缩略图（失败阶梯退避）。 */
    private fun pushCourseMediaTasks(
        peerId: String,
        rawTasks: List<Pair<String, String>>,
        ackPending: Boolean,
    ): Int {
        val hex64 = Regex("^[0-9a-f]{64}$")
        val nowMs = System.currentTimeMillis()
        val queued = mutableListOf<Pair<String, String>>()
        val seen = linkedSetOf<Pair<String, String>>()
        for ((shaRaw, kindRaw) in rawTasks) {
            val sha = shaRaw.trim().lowercase()
            val kind = if (kindRaw.trim().lowercase() == "thumb") "thumb" else "orig"
            if (!hex64.matches(sha) || !seen.add(sha to kind)) continue
            val txKey = "$peerId:$sha:$kind"
            if (!ackPending) {
                val rec = courseMediaBackoff[txKey]
                if (rec != null && nowMs < rec.second) continue
            }
            if (!courseMediaSending.add(txKey)) continue
            queued.add(sha to kind)
        }
        if (queued.isEmpty()) return 0
        for ((sha, kind) in queued) {
            val txKey = "$peerId:$sha:$kind"
            if (dead || courseMediaPool.isShutdown) {
                courseMediaSending.remove(txKey)
                continue
            }
            try {
                courseMediaPool.execute {
                    try {
                        if (dead || !peers().containsKey(peerId)) return@execute
                        val dataPair = runCatching { local.courseMediaRead(sha, kind) }.getOrNull() ?: return@execute
                        val (bytes, mime) = dataPair
                        if (bytes.isEmpty()) return@execute
                        val ext = when {
                            "jpeg" in mime || "jpg" in mime -> ".jpg"
                            "png" in mime -> ".png"
                            "webp" in mime -> ".webp"
                            else -> ".bin"
                        }
                        val cm = JSONObject().put("sha256", sha).put("kind", kind).put("mime", mime)
                        val res = runCatching {
                            sendFile(peerId, "${sha}_$kind$ext", bytes.size.toLong(), courseMedia = cm) {
                                java.io.ByteArrayInputStream(bytes)
                            }
                        }.getOrNull()
                        if (res == "sent" || res == "already") {
                            courseMediaBackoff.remove(txKey)
                            if (ackPending && res == "sent") {
                                runCatching { local.courseMediaAckPendingPush(sha, kind) }
                            }
                        } else {
                            val fails = (courseMediaBackoff[txKey]?.first ?: 0) + 1
                            val waitMs = CMEDIA_BACKOFF_STEPS_MS[(fails - 1).coerceAtMost(CMEDIA_BACKOFF_STEPS_MS.lastIndex)]
                            courseMediaBackoff[txKey] = fails to (System.currentTimeMillis() + waitMs)
                        }
                    } finally {
                        courseMediaSending.remove(txKey)
                    }
                }
            } catch (_: java.util.concurrent.RejectedExecutionException) {
                courseMediaSending.remove(txKey)
            }
        }
        return queued.size
    }

    /** 同步完成后消费 pendingPush 队列并对照对端 course_media 清单补推缺失缩略图（并发限 2）。 */
    private fun sendCourseMedia(peerId: String, snap: JSONObject) {
        val hex64 = Regex("^[0-9a-f]{64}$")
        val pending = runCatching { local.courseMediaPendingPush() }.getOrDefault(emptyList())
        val pendingTasks = pending.mapNotNull { item ->
            val sha = item.optString("sha256").trim().lowercase()
            val kind = if (item.optString("kind").trim().lowercase() == "thumb") "thumb" else "orig"
            if (hex64.matches(sha)) sha to kind else null
        }
        if (pendingTasks.isNotEmpty()) {
            pushCourseMediaTasks(peerId, pendingTasks, ackPending = true)
        }
        val remote = snap.optJSONObject("course_media") ?: return
        // 兼容旧版本数组格式清单：仅在标准对象 schema {sha256: {thumb, orig}} 下做缩略图补推
        if (remote.has("orig") && remote.opt("orig") is JSONArray &&
            remote.has("thumb") && remote.opt("thumb") is JSONArray) return
        val localInv = runCatching { local.courseMediaInventory() }.getOrDefault(JSONObject())
        val thumbTasks = mutableListOf<Pair<String, String>>()
        localInv.keys().forEach { sha ->
            if (!hex64.matches(sha)) return@forEach
            val lMeta = localInv.optJSONObject(sha) ?: return@forEach
            if (!lMeta.optBoolean("thumb", false)) return@forEach
            val rMeta = remote.optJSONObject(sha)
            if (rMeta != null && rMeta.optBoolean("thumb", false)) return@forEach
            thumbTasks.add(sha to "thumb")
        }
        if (thumbTasks.isNotEmpty()) {
            pushCourseMediaTasks(peerId, thumbTasks, ackPending = false)
        }
    }

    private fun receiveVoice(peerId: String, key: String, offer: JSONObject): String {
        val file = runner.call { local.voiceFiles()[key] } ?: return "unneeded"
        if (file.isFile) return "unneeded"
        if (!voiceReceiving.add(key)) return "busy"
        Thread {
            var dest: File? = null
            try {
                val target = runner.call { local.voiceTempFile(offer.getString("token")) } ?: return@Thread
                dest = target
                fetchFile(peerId, offer, target)
                if (peers().containsKey(peerId)) runner.call { local.voiceReceived(key, target) }
            } catch (_: Exception) {
                // 下轮清单仍显示缺失，会再次传输。
            } finally {
                dest?.delete(); voiceReceiving.remove(key)
            }
        }.apply { isDaemon = true; name = "oit-voice-receive" }.start()
        return ""
    }

    /** 界面线程: 要发给别人的全部内容. */
    fun snapshot(): JSONObject {
        val own = local.ledger().put("rev", System.currentTimeMillis()).put("name", myName).put("platform", platform)
        val st = local.status().put("ts", System.currentTimeMillis())
        val docs = JSONObject()
        lock.withLock {
            for ((doc, kv) in stamp(local.docs())) {
                val o = JSONObject()
                for ((k, p) in kv) o.put(k, JSONArray().put(p.first).put(wire(p.second)))
                docs.put(doc, o)
            }
        }
        save()
        return lock.withLock {
            val ledgers = JSONObject(state.getJSONObject("ledgers").toString()).put(myId, own)
            val status = JSONObject(state.getJSONObject("status").toString()).put(myId, st)
            val gone = state.getJSONObject("gone")
            val cutoff = System.currentTimeMillis() - GONE_KEEP_MS
            for (k in gone.keys().asSequence().toList()) if (gone.optLong(k) < cutoff) gone.remove(k)
            JSONObject().put("v", PROTO).put("device", deviceInfo()).put("ledgers", ledgers).put("docs", docs).put("status", status)
                .put("gone", JSONObject(gone.toString())).put("dev", local.devMode()).put("voices", voiceInventory())
                .put("course_media", local.courseMediaInventory())
        }
    }

    private fun unwire(v: Any?): Any? = if (v == null || v == JSONObject.NULL) null else v

    /** 界面线程: 并入别人发来的内容. init=true: 本机是子端, 第一次用母端的内容整体初始化. */
    fun merge(snap: JSONObject?, init: Boolean = false) {
        if (snap == null) return
        if (init) local.clearHistory()
        // 开发者模式: 子端跟着母端
        val sender = snap.optJSONObject("device")?.optString("id") ?: ""
        if (snap.has("dev") && sender.isNotEmpty() && sender != myId && sender == motherId()) local.setDevMode(snap.optBoolean("dev"))
        lock.withLock {
            val led = state.getJSONObject("ledgers")
            val gone = state.getJSONObject("gone")
            val paired = state.getJSONObject("peers")
            // 已经重置 / 卸载的设备: 删掉它的账和状态 (重新绑定过的不算)
            snap.optJSONObject("gone")?.let { g ->
                for (did in g.keys()) {
                    if (did == myId || paired.has(did)) continue
                    val ts = g.optLong(did)
                    if (ts > gone.optLong(did, 0)) gone.put(did, ts)
                    led.remove(did)
                    state.getJSONObject("status").remove(did)
                }
            }
            snap.optJSONObject("ledgers")?.let { r ->
                for (did in r.keys()) {
                    if (did == myId) continue
                    val l = r.optJSONObject(did) ?: continue
                    // 重置 / 卸载之前的旧账不再收
                    val lRev = adjPeerTs(did, l.optLong("rev"))
                    val oldRawRev = led.optJSONObject(did)?.optLong("rev", -1L) ?: -1L
                    val oldRev = if (oldRawRev > 0L) adjPeerTs(did, oldRawRev) else -1L
                    if (gone.has(did) && !paired.has(did) && lRev <= gone.optLong(did)) continue
                    if (lRev > oldRev) led.put(did, l)
                }
            }
            val sts = state.getJSONObject("status")
            val goneNow = state.getJSONObject("gone")
            val peersNow = state.getJSONObject("peers")
            snap.optJSONObject("status")?.let { r ->
                for (did in r.keys()) {
                    if (did == myId) continue
                    val s = r.optJSONObject(did) ?: continue
                    // 已经解除 / 重置 / 卸载的设备留下的旧状态
                    val sTs = adjPeerTs(did, s.optLong("ts"))
                    if (goneNow.has(did) && !peersNow.has(did) && sTs <= goneNow.optLong(did)) continue
                    val old = sts.optJSONObject(did)
                    val oldRawTs = old?.optLong("ts", -1L) ?: -1L
                    val oldTs = if (oldRawTs > 0L) adjPeerTs(did, oldRawTs) else -1L
                    if (sTs > oldTs) {
                        // 它从 Adapter 断网回来了: 断网期间的记录要处理重叠 (MECHANICS 15.5)
                        val was = old?.optLong("adapter", 0L) ?: 0L
                        if (was > 0 && s.optLong("adapter", 0L) <= 0) {
                            if (state.optJSONObject("adapter_back") == null) state.put("adapter_back", JSONObject())
                            state.getJSONObject("adapter_back").put(did, JSONArray().put(was).put(System.currentTimeMillis()))
                        }
                        sts.put(did, s)
                    }
                }
            }
        }
        val localDocs = local.docs()
        val stamped = lock.withLock { stamp(localDocs) }
        val now = System.currentTimeMillis()
        // 自由学习的外出 (MECHANICS 21.6): 外出的设备回来以后第一次同步, 它的记录有优先权
        val winR = if (sender.isNotEmpty() && sender != myId) awayWin(snap.optJSONObject("status")?.optJSONObject(sender)?.opt("away")) else null
        val winL = local.awayWindow()
        if (winR != null) lock.withLock {
            if (state.optJSONObject("away_prio") == null) state.put("away_prio", JSONObject())
            state.getJSONObject("away_prio").put(sender, JSONArray().put(winR.first).put(winR.second))
        }
        winR?.let { runner.call { local.awayPriority(sender, it.first, it.second) } }
        val remote = snap.optJSONObject("docs") ?: JSONObject()
        for (doc in remote.keys()) {
            if (doc !in localDocs) continue
            val entries = remote.optJSONObject(doc) ?: continue
            val mine = stamped[doc] ?: emptyMap()
            val changes = LinkedHashMap<String, Any?>()
            lock.withLock {
                val t = track(doc)
                for (key in entries.keys()) {
                    val e = entries.optJSONArray(key) ?: continue
                    val mt = if (e.optLong(0) > 0L) adjPeerTs(sender, e.optLong(0)) else 0L
                    val v = unwire(e.opt(1))
                    val cur = mine[key]
                    val monotonicCourse = doc == "course" && (key.startsWith("prog:") || key.startsWith("gaokao:") || key.startsWith("comp:"))
                    if (init || cur == null || monotonicCourse || wins(doc, key, mt, v, cur, winR, winL)) {
                        if (cur == null || canon(cur.second) != canon(v)) changes[key] = v
                        val nextMt = if (monotonicCourse && cur != null) maxOf(mt, cur.first) else mt
                        t.put(key, JSONArray().put(hash(v)).put(nextMt))
                    }
                }
                if (init) for ((key, cur) in mine) {
                    if (!entries.has(key) && cur.second != null) {
                        changes[key] = null
                        t.put(key, JSONArray().put(H_NONE).put(now))
                    }
                }
            }
            if (changes.isNotEmpty()) runCatching { local.apply(doc, changes) }
        }
        save()
        local.changed()
        snap.optJSONObject("voices")?.let { voices ->
            local.voicePlayed(voices.keys().asSequence().filter { voices.optJSONObject(it)?.optBoolean("played") == true }.toList())
        }
    }

    // ---- 同步 ----

    fun syncWith(peerId: String, init: Boolean = false): Boolean = trySync(peerId, init) != false

    /** true 成功 / false 失败 / null 这次不用算 (正在同步, 或对方子端还在初始化).
     *  quiet: 失败了也不记原因 (绑定刚完成时的重试). */
    private fun trySync(peerId: String, init: Boolean = false, quiet: Boolean = false): Boolean? {
        val p = peers()[peerId] ?: return false
        val first = init || p.optBoolean("init")
        synchronized(busy) { if (!busy.add(peerId)) return null }
        try {
            return syncOnce(peerId, p, first, quiet)
        } finally {
            synchronized(busy) { busy.remove(peerId) }
        }
    }

    private fun syncOnce(peerId: String, p: JSONObject, init: Boolean, quiet: Boolean): Boolean? {
        val k = SyncCrypto.unhex(p.getString("key"))
        if (lock.withLock { state.getJSONObject("wipe_out").has(peerId) }) {
            // 本机重置过, 对方还没清空: 先送清空请求, 送到之前不合并它的数据
            if (deliverWipe(peerId, p)) return null
            if (!quiet) lock.withLock { state.getJSONObject("peers").optJSONObject(peerId)?.put("last_err", "wipe-pending") }
            return false
        }
        return try {
            val snap = runner.call {
                if (init) snapshot().put("docs", JSONObject()).put("ledgers", JSONObject()).put("voices", JSONObject()) else snapshot()
            }
            val env = SyncCrypto.seal(k, myId, JSONObject().put("snap", snap).put("init", init))
            val (st, reply) = http(p.getString("addr"), p.getInt("port"), "POST", "/oit/v1/sync", env, SYNC_CONNECT_MS, SYNC_READ_MS)
            if (st == 401) throw IllegalStateException("unpaired")
            // 对方是子端, 正在向本机要初始化的内容: 不是出错
            if (st == 409 && reply.optString("error") in setOf("initializing", "wipe-pending")) return null
            if (st != 200) throw IllegalStateException(reply.optString("error", "HTTP $st"))
            val body = SyncCrypto.unseal(k, reply)
            recordClockOffset(peerId, reply.optLong("ts", 0L))
            // 等回复的时候解除了绑定: 回复里的东西不要了 (否则对方的状态又被并回来, 成了解除不掉的"离线"设备)
            if (!peers().containsKey(peerId)) return false
            val remoteSnap = body.optJSONObject("snap") ?: JSONObject()
            runner.call { merge(remoteSnap, init) }
            sendVoices(peerId, remoteSnap)
            sendCourseMedia(peerId, remoteSnap)
            val nowMs = System.currentTimeMillis()
            lock.withLock {
                state.getJSONObject("peers").optJSONObject(peerId)?.let { q ->
                    q.put("last_ok", nowMs).put("last_err", "")
                    q.remove("refused_since"); q.remove("refused_last")
                    if (init) q.put("init", false)
                    body.optJSONObject("snap")?.optJSONObject("device")?.optString("name")?.takeIf { it.isNotEmpty() }
                        ?.let { q.put("name", it) }
                    // 对方的版本 (给它发更新用)
                    body.optJSONObject("snap")?.optJSONObject("device")?.optString("version")?.takeIf { it.isNotEmpty() }
                        ?.let { q.put("version", it) }
                }
            }
            noteRestartRecovered(nowMs)
            save()
            true
        } catch (e: Exception) {
            if (!quiet) lock.withLock {
                state.getJSONObject("peers").optJSONObject(peerId)?.let { q ->
                    val err = e.message ?: e.javaClass.simpleName
                    q.put("last_err", err)
                    noteRefused(q, err)
                }
            }
            false
        }
    }

    private fun onSync(env: JSONObject): Pair<Int, JSONObject> {
        // 界面线程 8 秒没空 (被系统放慢 / 刚解冻): 回 503 让对方下一轮再来, 不要让这个请求半路断掉
        val proxy = try { runner.call { proxyOk() } } catch (e: Exception) { return 503 to JSONObject().put("error", e.message ?: "busy") }
        if (!proxy) return 409 to JSONObject().put("error", "not-proxy")
        val from = env.optString("from")
        // 请求体读不出来 (例如超过大小上限): 以前当成"没绑定"回 401, 对方会显示 unpaired
        if (from.isEmpty()) return 400 to JSONObject().put("error", "bad-request")
        val p = peers()[from] ?: return 401 to JSONObject().put("error", "unpaired")
        if (p.optBoolean("init")) return 409 to JSONObject().put("error", "initializing")
        // 先等本机把清空请求送过去, 不收它的旧数据
        if (lock.withLock { state.getJSONObject("wipe_out").has(from) }) return 409 to JSONObject().put("error", "wipe-pending")
        val k = SyncCrypto.unhex(p.getString("key"))
        val body = try { SyncCrypto.unseal(k, env) } catch (e: SealError) {
            return 403 to JSONObject().put("error", e.message)
        }
        recordClockOffset(from, env.optLong("ts", 0L))
        val snap = body.optJSONObject("snap") ?: JSONObject()
        val dev = snap.optJSONObject("device")
        // 换成 Adapter 之前的最后一次 (MECHANICS 15.5): 对方自己的状态写着"断网", 照收
        val farewell = snap.optJSONObject("status")?.optJSONObject(dev?.optString("id") ?: "")?.optLong("adapter", 0L)?.let { it > 0 } == true
        if (dev?.optString("net_mode") != "proxy" && !farewell) return 409 to JSONObject().put("error", "peer-not-proxy")
        val mine = try {
            runner.call { merge(snap); snapshot() }
        } catch (e: Exception) {
            return 503 to JSONObject().put("error", e.message)
        }
        val nowMs = System.currentTimeMillis()
        lock.withLock {
            state.getJSONObject("peers").optJSONObject(from)?.put("last_ok", nowMs)?.put("last_err", "")
                ?.also { q -> q.remove("refused_since"); q.remove("refused_last") }
                ?.let { q -> snap.optJSONObject("device")?.optString("version")?.takeIf { it.isNotEmpty() }?.let { q.put("version", it) } }
        }
        if (noteRestartRecovered(nowMs)) save()
        sendVoices(from, snap)
        sendCourseMedia(from, snap)
        return 200 to SyncCrypto.seal(k, myId, JSONObject().put("snap", mine))
    }

    @Volatile private var manual = false

    /** 立即同步一轮; 子端也会主动向母端发一次. */
    fun syncNow() {
        manual = true
        synchronized(wake) { woken = true; wake.notifyAll() }
    }

    private fun syncLoop() {
        while (!dead) {
            synchronized(wake) {
                if (!woken) wake.wait(SYNC_EVERY_MS)
                woken = false
            }
            if (dead) return
            val wasManual = manual
            manual = false
            // 出了任何错都只跳过这一轮: 以前界面线程 8 秒没空 (OIT 在后台 / 熄屏时被系统放慢) 时
            // runner.call 抛出的 "main thread busy" 没人接, 同步线程就此退出, 直到重新打开 OIT 都不再同步
            try {
                if (!runner.call { proxyOk() }) continue
                // 母端向子端发请求; 子端只在还没初始化或按了"立即同步"时向母端发
                val wipeOut = lock.withLock { state.getJSONObject("wipe_out").keys().asSequence().toSet() }
                val targets = peers().filter { (id, p) -> p.optString("mother") == myId || p.optBoolean("init") || wasManual || id in wipeOut }.keys
                // 每台设备各用一个线程: 一台卡住 (最多等 SYNC_READ_MS) 不拖慢别的设备, 每轮的间隔也不会被拉长.
                // 上一轮还没完的设备这轮跳过 (trySync 返回 null)
                for (id in targets) Thread({ syncPeer(id) }, "oit-sync-$id").apply { isDaemon = true }.start()
            } catch (e: InterruptedException) {
                if (dead) return
            } catch (_: Exception) {
            }
        }
    }

    @Volatile private var lastDiscover = 0L

    /** 一台设备的一轮同步. 失败了马上原地再试一次 (偶尔一次连接被重置 / 刚好卡住, 不该让下一整轮才恢复);
     *  还不行, 地址可能变了: 广播找一下 (每分钟最多一次) 再试. */
    private fun syncPeer(id: String) {
        try {
            if (trySync(id) != false) return
            Thread.sleep(1000)
            if (trySync(id) != false) return
            val go = synchronized(wake) {
                (System.currentTimeMillis() - lastDiscover > 60_000).also { if (it) lastDiscover = System.currentTimeMillis() }
            }
            if (go) {
                runCatching { discover(1500) }
                trySync(id)
            }
        } catch (_: Exception) {
        }
    }

    // ---- 给本机其他部分用 ----

    fun peerLedgersById(): Map<String, JSONObject> = lock.withLock {
        val l = state.getJSONObject("ledgers")
        l.keys().asSequence().filter { it != myId }.mapNotNull { k -> l.optJSONObject(k)?.let { k to it } }.toMap()
    }

    /** 母端的设备 id: 本机是任何一次绑定的母端就是本机, 否则是绑定时选的那台. */
    fun motherId(): String? {
        val p = peers()
        if (p.values.any { it.optString("mother") == myId }) return myId
        return p.values.map { it.optString("mother") }.firstOrNull { it.isNotEmpty() }
    }

    fun peerLedgers(): List<JSONObject> = lock.withLock {
        val l = state.getJSONObject("ledgers")
        l.keys().asSequence().filter { it != myId }.mapNotNull { l.optJSONObject(it) }.toList()
    }

    /** 本机是不是最后有人操作的设备 (只比较最近 2 分钟内同步过的设备). 界面线程调用. */
    fun isLatestActive(): Boolean {
        val mine = try { local.status().optLong("last_op") } catch (e: Exception) { return true }
        val now = System.currentTimeMillis()
        return peerStatus().none { (id, _, st) ->
            val stTs = adjPeerTs(id, st.optLong("ts"))
            val lastOp = adjPeerTs(id, st.optLong("last_op"))
            now - stTs < FRESH_MS && lastOp > mine
        }
    }

    /** 这台设备最近 2 分钟内同步过吗. */
    fun isFresh(id: String): Boolean {
        val now = System.currentTimeMillis()
        return peerStatus().any { it.first == id && now - adjPeerTs(id, it.third.optLong("ts")) < FRESH_MS }
    }

    /** 其他设备此刻的状态: (设备 id, 名字, 状态). outdated: 标记版本比本机低, 不影响在线与专注计入. */
    /** off: 关机 (连不上了, 但它最后的状态是收到关机指令 / 电量很低); 这时 online 也是 true (效果和在线一样). */
    class DeviceState(val id: String, val name: String, val online: Boolean, val status: JSONObject, val seen: Long,
                      val version: String = "", val outdated: Boolean = false, val off: Boolean = false,
                      /** 断网: 它换成了 Adapter 断网方式, 走之前告诉了大家 (MECHANICS 15.5); 不同步, 效果和在线一样. */
                      val netOff: Boolean = false,
                      /** 最近一次同步失败的原因 (没有失败时 ""), 写进日志好查"为什么离线". */
                      val err: String = "")

    /** 绑定的设备里版本和本机不一样的 (知道版本的): (名字, 版本, 是否比本机新). */
    fun versionMismatch(): List<Triple<String, String, Boolean>> = lock.withLock {
        val mine = vparse(local.appVersion()) ?: return emptyList()
        val peers = state.getJSONObject("peers")
        peers.keys().asSequence().mapNotNull { k ->
            val p = peers.getJSONObject(k)
            val v = vparse(p.optString("version")) ?: return@mapNotNull null
            if (v == mine) null else Triple(p.optString("name", "?"), p.optString("version"), vnewer(v, mine))
        }.sortedBy { it.first }.toList()
    }

    /** "1.0.55" → [1, 0, 55]; 没有数字时 null (同 Updater.parseVersion). */
    private fun vparse(text: String?): List<Int>? {
        val nums = Regex("\\d+").findAll(text ?: "").map { it.value.toInt() }.take(3).toList()
        return if (nums.isEmpty()) null else nums + List(3 - nums.size) { 0 }
    }
    private fun vnewer(a: List<Int>, b: List<Int>): Boolean {
        for (i in 0 until 3) if (a[i] != b[i]) return a[i] > b[i]
        return false
    }

    /** 其他设备此刻的状态 (绑定的, 和转交过来的). online: 绑定的设备 OFFLINE_MS 之内有它的消息 (同步偶然失败一两次不算,
     *  除非是 HARD_ERRORS 里明确的失败);
     *  转交过来的设备 OFFLINE_FWD_MS 之内有消息. 不管它此刻在专注 / 休息 / 空闲, 一直没有消息就算离线. */
    fun deviceStates(): List<DeviceState> {
        val now = System.currentTimeMillis()
        if (pruneForwarded(now)) save()
        return readDeviceStates(now)
    }

    private fun readDeviceStates(now: Long): List<DeviceState> = lock.withLock {
        val peers = state.getJSONObject("peers")
        val status = state.getJSONObject("status")
        val gone = state.getJSONObject("gone")
        val ledgers = state.getJSONObject("ledgers")
        val ids = (peers.keys().asSequence() + status.keys().asSequence()).toSet()
            .filter { it != myId && (peers.has(it) || !gone.has(it)) }
        val mine = vparse(local.appVersion())
        ids.map { id ->
            val st = status.optJSONObject(id) ?: JSONObject()
            val p = peers.optJSONObject(id)
            val name = p?.optString("name")?.takeIf { it.isNotEmpty() }
                ?: ledgers.optJSONObject(id)?.optString("name")?.takeIf { it.isNotEmpty() } ?: "?"
            if (p != null) {
                val seen = maxOf(p.optLong("last_ok"), st.optLong("ts"))
                val ver = p.optString("version")
                val old = mine != null && vparse(ver)?.let { vnewer(mine, it) } == true
                val err = p.optString("last_err")
                val online = err !in HARD_ERRORS && now - seen < (if (refused(err)) REFUSED_OFFLINE_MS else OFFLINE_MS)
                val netOff = !online && st.optLong("adapter", 0L) > 0      // 换成了 Adapter 断网 (15.5)
                val off = !online && !netOff && wentOff(st)
                DeviceState(id, name, online || off || netOff, st, seen, ver, old, off, netOff, err)
            } else {
                val seen = st.optLong("ts")
                val online = now - seen < OFFLINE_FWD_MS
                val netOff = !online && st.optLong("adapter", 0L) > 0
                val off = !online && !netOff && wentOff(st)
                DeviceState(id, name, online || off || netOff, st, seen, off = off, netOff = netOff)
            }
        }.sortedBy { it.name }
    }

    /** 删掉没有绑定、也不可能再有人转交过来的设备的状态和账 (记进 gone, 免得又被送回来):
     *  本机一台绑定的设备都没有时全部删掉; 否则删掉 STALE_FWD_MS 之内没有新消息的. 返回删过没有. 同 devsync._prune_forwarded. */
    private fun pruneForwarded(now: Long): Boolean = lock.withLock {
        val peers = state.getJSONObject("peers")
        val status = state.getJSONObject("status")
        val ledgers = state.getJSONObject("ledgers")
        val gone = state.getJSONObject("gone")
        val drop = (status.keys().asSequence() + ledgers.keys().asSequence()).toSet().filter { did ->
            did != myId && !peers.has(did) &&
                (peers.length() == 0 || now - (status.optJSONObject(did)?.optLong("ts") ?: 0L) >= STALE_FWD_MS)
        }
        for (did in drop) {
            status.remove(did)
            ledgers.remove(did)
            gone.put(did, maxOf(gone.optLong(did), now))
        }
        drop.isNotEmpty()
    }

    /** 每隔几秒调用一次: 记下每台设备离线的时间段 (从最后一次有它的消息算起, 到重新有消息为止). */
    fun trackOffline() {
        val now = System.currentTimeMillis()
        val states = deviceStates()
        synchronized(offline) {
            for (d in states) {
                val iv = offline.getOrPut(d.id) { mutableListOf() }
                if (!d.online) {
                    if (iv.isEmpty() || iv.last()[1] >= 0) iv.add(longArrayOf(minOf(if (d.seen > 0) d.seen else startedMs, now), -1))
                } else if (iv.isNotEmpty() && iv.last()[1] < 0) {
                    iv.last()[1] = maxOf(iv.last()[0], d.seen)
                }
            }
            val floor = now - 26 * 3600_000L
            for (iv in offline.values) iv.removeAll { it[1] in 0..floor }
        }
    }

    /** [start, end] 里有任意一台设备离线的时间段 (合并过的). */
    /** 本机关机 (收到关机指令 / 没电) 的这段 [a, b] (MECHANICS 15.4): 本机之后记下的专注里这段记为空闲, 不计入统计. */
    fun addSelfOff(aMs: Long, bMs: Long) {
        if (bMs <= aMs) return
        val floor = System.currentTimeMillis() - 26 * 3600_000L
        lock.withLock {
            val old = state.optJSONArray("self_off") ?: JSONArray()
            val keep = JSONArray()
            for (i in 0 until old.length()) old.optJSONArray(i)?.let { if (it.optLong(1) > floor) keep.put(it) }
            keep.put(JSONArray().put(aMs).put(bMs))
            state.put("self_off", keep)
        }
        save()
    }

    private fun selfOff(): List<LongArray> = lock.withLock {
        val arr = state.optJSONArray("self_off") ?: return emptyList()
        (0 until arr.length()).mapNotNull { i -> arr.optJSONArray(i)?.let { longArrayOf(it.optLong(0), it.optLong(1)) } }
    }

    /** [start, end] 里本机关机的那几段 (15.4). */
    fun selfOffSpans(startMs: Long, endMs: Long): List<Pair<Long, Long>> = selfOff().mapNotNull {
        val a = maxOf(it[0], startMs)
        val b = minOf(it[1], endMs)
        if (b > a) a to b else null
    }.sortedBy { it.first }

    /** [start, end] 里有任意一台设备离线的时间段 (合并过的); own: 也包括本机关机的那几段 (15.4). */
    fun offlineSpans(startMs: Long, endMs: Long, own: Boolean = true): List<Pair<Long, Long>> {
        val now = System.currentTimeMillis()
        val spans = (synchronized(offline) { offline.values.flatten() } + (if (own) selfOff() else emptyList())).mapNotNull {
            val a = maxOf(it[0], startMs)
            val b = minOf(if (it[1] < 0) now else it[1], endMs)
            if (b > a) a to b else null
        }.sortedBy { it.first }
        val out = mutableListOf<Pair<Long, Long>>()
        for ((a, b) in spans) {
            if (out.isNotEmpty() && a <= out.last().second) out[out.size - 1] = out.last().first to maxOf(out.last().second, b)
            else out.add(a to b)
        }
        return out
    }

    /** 其他设备里有没有哪台最近一次的状态里 flag 是真的 (例如 "prescript": 停在指令页上); 太久没消息的不算. */
    fun peerFlag(flag: String, freshMs: Long = FRESH_MS): Boolean {
        val now = System.currentTimeMillis()
        return peerStatus().any { (id, _, st) ->
            val rawTs = st.optLong("ts")
            rawTs > 0L && now - adjPeerTs(id, rawTs) <= freshMs && st.optBoolean(flag, false)
        }
    }

    fun peerStatus(): List<Triple<String, String, JSONObject>> = lock.withLock {
        val s = state.getJSONObject("status")
        val l = state.getJSONObject("ledgers")
        s.keys().asSequence().filter { it != myId }.mapNotNull { id ->
            s.optJSONObject(id)?.let { Triple(id, l.optJSONObject(id)?.optString("name") ?: "?", it) }
        }.toList()
    }

    @Suppress("unused")
    private fun awaitPool() = pool.awaitTermination(1, TimeUnit.SECONDS)
}
