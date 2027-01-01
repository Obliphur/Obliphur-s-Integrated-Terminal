package com.obliphur.oit.sync

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.net.Socket
import java.util.UUID

internal data class OrchestraPc(val id: String, val name: String)
internal data class OrchestraContext(val used: Long, val window: Long, val limit: Long, val estimated: Boolean) {
    val fraction get() = (used.toFloat() / window).coerceAtMost(1f)
    val atLimit get() = used >= (if (limit > 0) limit else window)
}
internal data class OrchestraRoom(val id: String, val name: String, val status: String, val sendable: Boolean,
                                 val context: OrchestraContext? = null)
internal data class OrchestraMessage(val room: String, val from: String, val text: String, val time: Long)
internal data class OrchestraTask(
    val id: String, val title: String, val status: String, val progress: String, val detail: String,
    val pending: Boolean, val rev: Long?, val form: OrchestraForm?, val owner: String,
)
internal data class OfficeRoom(val id: String, val name: String, val members: List<String>)
internal data class OfficeFloor(val label: String, val rooms: List<OfficeRoom>)
internal data class OrchestraConfig(val timeout: Int, val retries: Int) {
    init { require(timeout in 10..1800 && retries in 0..10) }
    fun json(): JSONObject = JSONObject().put("timeout", timeout).put("retries", retries)
}

internal data class OrchestraSnapshot(
    val canvas: String, val name: String, val revision: Long, val paused: Boolean,
    val rooms: List<OrchestraRoom>, val messages: List<OrchestraMessage>, val tasks: List<OrchestraTask>,
    val config: OrchestraConfig, val floors: List<OfficeFloor>,
)

internal class OrchestraOffline(val reason: String) : Exception(reason)
internal class OrchestraRejected(val reason: String) : Exception(reason)

private fun JSONObject.string(key: String) = get(key) as String
private fun JSONObject.integer(key: String): Long = when (val value = get(key)) {
    is Int -> value.toLong()
    is Long -> value
    else -> error("整数格式有误")
}
private fun JSONObject.contextUsage(): OrchestraContext? = optJSONObject("context_usage")?.let {
    runCatching {
        val used = it.integer("used")
        val window = it.integer("window")
        val limit = it.integer("limit")
        require(used > 0 && window > 0 && limit in 0..window)
        OrchestraContext(used, window, limit, it.get("estimated") as Boolean)
    }.getOrNull()
}
private fun <T> JSONObject.objects(key: String, parse: (JSONObject) -> T): List<T> =
    getJSONArray(key).let { array -> List(array.length()) { parse(array.getJSONObject(it)) } }

internal object OrchestraProtocol {
    const val MAX_MESSAGE = 48_000

    fun send(snapshot: OrchestraSnapshot, target: String, message: String): JSONObject {
        require(target.isNotBlank() && snapshot.rooms.singleOrNull { it.id == target }?.sendable == true)
        require(message.isNotBlank() && message.codePointCount(0, message.length) <= MAX_MESSAGE)
        return JSONObject().put("op", "send").put("canvas", snapshot.canvas).put("revision", snapshot.revision)
            .put("target", target).put("message", message)
    }

    fun respond(snapshot: OrchestraSnapshot, task: OrchestraTask, draft: Map<String, Any>, declined: Boolean): JSONObject {
        val form = requireNotNull(task.form)
        require(task.rev != null && task.pending && task.status == "待确认" && snapshot.tasks.singleOrNull { it.id == task.id } == task)
        val values = if (declined) JSONObject() else form.answers(draft).also { require(it.error == null) }.values
        return JSONObject().put("op", "respond_form").put("canvas", snapshot.canvas).put("id", task.id).put("rev", task.rev)
            .put("form_id", form.id).put("values", values).put("declined", declined)
    }

    fun config(snapshot: OrchestraSnapshot, values: OrchestraConfig): JSONObject = JSONObject()
        .put("op", "config").put("canvas", snapshot.canvas).put("previous", snapshot.config.json()).put("values", values.json())

    fun result(key: ByteArray, peerId: String, rid: String, status: Int, reply: JSONObject): JSONObject {
        if (status != 200) throw OrchestraOffline(when (status) {
            401, 403 -> "配对验证失败，请检查设备同步。"
            404, 405 -> "请更新 PC 端 OIT。"
            503 -> "PC 端 Orchestra 未运行，请先打开。"
            else -> "PC 暂不可用，请稍后重连。"
        })
        if (reply.opt("from") != peerId) throw OrchestraOffline("PC 身份不匹配。")
        val result = try {
            SyncCrypto.unseal(key, reply).getJSONObject("result")
        } catch (_: Exception) {
            throw OrchestraOffline("验证失败，请检查配对和两端时间。")
        }
        if (result.opt("v") != 1 || result.opt("rid") != rid || result.opt("ok") !is Boolean)
            throw OrchestraOffline("PC 回复不匹配，请检查两端版本。")
        if (!result.getBoolean("ok")) throw OrchestraRejected(
            (result.opt("error") as? String)?.take(160)?.takeIf { it.isNotBlank() } ?: "PC 未接受请求。"
        )
        return result
    }

    fun snapshot(data: JSONObject): OrchestraSnapshot = with(data) {
        OrchestraSnapshot(
            string("canvas").also { require(it.isNotBlank()) }, string("name"), integer("revision"), get("paused") as Boolean,
            objects("rooms") {
                OrchestraRoom(it.string("id"), it.string("name"), it.string("status"), it.get("sendable") as Boolean, it.contextUsage())
            }.also { rooms ->
                require(rooms.all { it.id.isNotBlank() } && rooms.distinctBy { it.id }.size == rooms.size)
            },
            objects("messages") {
                // 当前回环返回毫秒，早期快照为秒；展示统一使用秒。
                val stamp = (it.get("time") as Number).toLong()
                OrchestraMessage(it.string("room"), it.string("from"), it.string("text"),
                    if (stamp >= 100_000_000_000L) stamp / 1000 else stamp)
            },
            objects("tasks") {
                val status = it.string("status")
                val pending = it.optBoolean("pending", status in setOf("待确认", "等待授权", "预算挂起"))
                // 不兼容的表单只展示待办，不阻断其余任务和聊天同步。
                val rev = if (it.has("rev")) it.integer("rev") else null
                val form = if (pending && status == "待确认" && rev != null) it.optJSONObject("form")?.let { source ->
                    runCatching { OrchestraForm.parse(source) }.getOrNull()
                } else null
                OrchestraTask(it.string("id"), it.string("title"), status, it.string("progress"), it.string("detail"),
                    pending, rev, form, it.optString("owner"))
            },
            getJSONObject("config").let {
                OrchestraConfig(Math.toIntExact(it.integer("timeout")), Math.toIntExact(it.integer("retries")))
            },
            getJSONObject("office").objects("floors") { floor ->
                OfficeFloor(floor.string("label"), floor.objects("rooms") { room ->
                    val members = room.getJSONArray("members")
                    OfficeRoom(room.string("id"), room.string("name"), List(members.length()) { members.get(it) as String })
                })
            },
        )
    }
}

/** 每次都从同步服务重新取地址和配对信息；不缓存凭据、不走普通同步的重试队列。 */
internal class OrchestraClient(private val sync: SyncService, private val pc: String) {
    companion object {
        suspend fun computers(sync: SyncService?): List<OrchestraPc> = withContext(Dispatchers.IO) {
            if (sync == null || sync.dead) return@withContext emptyList()
            sync.peers().mapNotNull { (id, peer) ->
                if (peer.optString("platform") == "windows") OrchestraPc(id, peer.optString("name").ifBlank { "PC" }) else null
            }.sortedBy { it.name }
        }
    }

    suspend fun snapshot() = request(JSONObject().put("op", "snapshot")) { result ->
        try {
            OrchestraProtocol.snapshot(result)
        } catch (_: Exception) {
            throw OrchestraOffline("PC 数据格式不匹配，请检查两端版本。")
        }
    }
    suspend fun send(snapshot: OrchestraSnapshot, target: String, message: String) =
        request(OrchestraProtocol.send(snapshot, target, message)) { Unit }
    suspend fun respond(snapshot: OrchestraSnapshot, task: OrchestraTask, draft: Map<String, Any>, declined: Boolean) =
        request(OrchestraProtocol.respond(snapshot, task, draft, declined)) { Unit }
    suspend fun configure(snapshot: OrchestraSnapshot, values: OrchestraConfig) =
        request(OrchestraProtocol.config(snapshot, values)) { Unit }

    // 连接和读超时之外再设整次上限；离页或退后台会关闭阻塞中的 socket。
    private suspend fun <T : Any> request(body: JSONObject, parse: (JSONObject) -> T): T = withTimeoutOrNull(9500L) {
        withContext(Dispatchers.IO) {
            suspendCancellableCoroutine<T> { continuation ->
                val socket = Socket()
                continuation.invokeOnCancellation { runCatching { socket.close() } }
                continuation.resumeWith(runCatching {
                    socket.use {
                        val peer = sync.orchestraPeer(pc) ?: throw OrchestraOffline("请先完成 PC 设备同步。")
                        val key = SyncCrypto.unhex(peer.getString("key"))
                        val rid = UUID.randomUUID().toString()
                        val payload = JSONObject().put("orchestra", body.put("v", 1).put("rid", rid))
                        val envelope = SyncCrypto.seal(key, sync.myId, payload)
                        val (code, reply) = sync.orchestraPost(peer, envelope, socket)
                        val result = runCatching { parse(OrchestraProtocol.result(key, pc, rid, code, reply)) }
                        if (sync.orchestraPeer(pc)?.optString("key") != peer.getString("key"))
                            throw OrchestraOffline("配对已变更，请重新连接。")
                        result.getOrThrow()
                    }
                })
            }
        }
    } ?: throw OrchestraOffline("连接超时，请检查 PC 网络。")
}
