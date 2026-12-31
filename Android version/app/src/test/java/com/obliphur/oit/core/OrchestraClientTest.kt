package com.obliphur.oit.core

import com.obliphur.oit.sync.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import java.nio.file.Files
import java.util.UUID

class OrchestraClientTest {
    private val key = ByteArray(32) { it.toByte() }
    private fun snapshot() = JSONObject("""{
        "canvas":"score","name":"排练","revision":12345678901,"paused":false,
        "rooms":[{"id":"main","name":"主管","status":"空闲","sendable":true},
                 {"id":"one","name":"员工","status":"忙碌","sendable":false}],
        "messages":[{"room":"one","from":"员工","text":"已完成","time":1700000000.4}],
        "tasks":[{"id":"job","title":"检查","status":"运行中","progress":"1/2","detail":"第一步"}],
        "config":{"timeout":300,"retries":2},
        "office":{"floors":[{"label":"一楼","rooms":[{"id":"r","name":"办公室","members":["one"]}]}]}
    }""")

    @Test fun v1SnapshotAndGuardedWrites() {
        val data = OrchestraProtocol.snapshot(snapshot())
        assertEquals(1700000000L, data.messages.single().time)
        val current = snapshot()
        current.getJSONArray("messages").getJSONObject(0).put("time", 1700000000900L)
        assertEquals(1700000000L, OrchestraProtocol.snapshot(current).messages.single().time)
        assertEquals("第一步", data.tasks.single().detail)
        assertEquals("one", data.floors.single().rooms.single().members.single())
        val text = "🎻".repeat(48_000)
        val send = OrchestraProtocol.send(data, "main", text)
        assertEquals("score", send.getString("canvas"))
        assertEquals(12345678901L, send.getLong("revision"))
        assertEquals("main", send.getString("target"))
        assertEquals(text, send.getString("message"))
        assertThrows(IllegalArgumentException::class.java) { OrchestraProtocol.send(data, "main", text + "a") }
        assertThrows(IllegalArgumentException::class.java) { OrchestraProtocol.send(data, "one", "你好") }
        assertThrows(IllegalArgumentException::class.java) { OrchestraProtocol.send(data, "main", " ") }
        val edit = OrchestraProtocol.config(data, OrchestraConfig(1800, 0))
        assertEquals(300, edit.getJSONObject("previous").getInt("timeout"))
        assertEquals(0, edit.getJSONObject("values").getInt("retries"))
        assertFalse(edit.has("revision"))
        assertThrows(IllegalArgumentException::class.java) { OrchestraConfig(9, 0) }
        assertThrows(IllegalArgumentException::class.java) { OrchestraConfig(10, 11) }
    }

    @Test fun rejectAmbiguousRoomsOrWrongSnapshotTypes() {
        val duplicate = snapshot()
        duplicate.getJSONArray("rooms").getJSONObject(1).put("id", "main")
        assertThrows(IllegalArgumentException::class.java) { OrchestraProtocol.snapshot(duplicate) }
        val invalid = snapshot()
        invalid.getJSONArray("rooms").getJSONObject(0).put("id", " ")
        assertThrows(IllegalArgumentException::class.java) { OrchestraProtocol.snapshot(invalid) }
        assertThrows(IllegalStateException::class.java) { OrchestraProtocol.snapshot(snapshot().put("revision", "1")) }
        assertThrows(ClassCastException::class.java) { OrchestraProtocol.snapshot(snapshot().put("paused", "false")) }
    }

    @Test fun onlyAcceptAuthenticatedMatchingResults() {
        fun reply(from: String = "pc", rid: String = "id", v: Int = 1, ok: Any = true) = SyncCrypto.seal(key, from,
            JSONObject().put("result", JSONObject().put("v", v).put("rid", rid).put("ok", ok).put("error", "画布已切换")))
        fun checkResult(env: JSONObject, code: Int = 200) = OrchestraProtocol.result(key, "pc", "id", code, env)
        val valid = reply()
        assertTrue(checkResult(valid).getBoolean("ok"))
        listOf(valid, reply("other"), reply(rid = "wrong"), reply(v = 2), reply(ok = "true"), JSONObject()).forEach {
            assertThrows(OrchestraOffline::class.java) { checkResult(it) }
        }
        assertThrows(OrchestraOffline::class.java) { checkResult(reply().put("mac", "invalid")) }
        mapOf(401 to "配对", 403 to "配对", 404 to "更新", 405 to "更新", 503 to "未运行").forEach { (code, hint) ->
            val error = assertThrows(OrchestraOffline::class.java) { checkResult(JSONObject(), code) }
            assertTrue(error.reason.contains(hint))
        }
        assertEquals("画布已切换", assertThrows(OrchestraRejected::class.java) { checkResult(reply(ok = false)) }.reason)
    }

    private class Local : SyncLocal {
        override fun netMode() = "proxy"
        override fun autoText() = ""
        override fun ledger() = JSONObject()
        override fun docs() = emptyMap<String, Map<String, Any?>>()
        override fun apply(doc: String, changes: Map<String, Any?>) {}
        override fun clearHistory() {}
        override fun status() = JSONObject()
        override fun pairRequest(req: PairRequest) {}
        override fun changed() {}
    }

    @Test fun pairedPcRoundTrip() = runBlocking {
        val dir = Files.createTempDirectory("oit-orchestra").toFile()
        val sync = SyncService(dir, Local(), MainRunner())
        try {
            ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { server ->
                server.soTimeout = 5000
                val pc = JSONObject().put("name", "电脑").put("platform", "windows").put("addr", "127.0.0.1")
                    .put("port", server.localPort).put("key", SyncCrypto.hex(key))
                sync.stateForTest().getJSONObject("peers").put("pc", pc).put("phone", JSONObject().put("platform", "android"))
                assertEquals("pc", OrchestraClient.computers(sync).single().id)
                assertNull(sync.orchestraPeer("phone"))
                pc.put("init", true)
                assertNull(sync.orchestraPeer("pc"))
                pc.put("init", false)
                sync.stateForTest().getJSONObject("wipe_out").put("pc", "pending")
                assertNull(sync.orchestraPeer("pc"))
                sync.stateForTest().getJSONObject("wipe_out").remove("pc")
                pc.put("key", "invalid")
                assertNull(sync.orchestraPeer("pc"))
                pc.put("key", SyncCrypto.hex(key))
                val ids = mutableSetOf<String>()
                fun desktop(op: String, check: (JSONObject) -> Unit = {}) = async(Dispatchers.IO) {
                    server.accept().use { connection ->
                        connection.soTimeout = 5000
                        val reader = connection.getInputStream().bufferedReader(Charsets.US_ASCII)
                        assertEquals("POST /oit/v1/orchestra HTTP/1.1", reader.readLine())
                        val headers = generateSequence { reader.readLine() }.takeWhile { it.isNotEmpty() }.toList()
                        val length = headers.single { it.startsWith("Content-Length:") }.substringAfter(':').trim().toInt()
                        val env = JSONObject(buildString { repeat(length) { append(reader.read().toChar()) } })
                        assertEquals(sync.myId, env.getString("from"))
                        val body = SyncCrypto.unseal(key, env).getJSONObject("orchestra")
                        assertEquals(if (op == "offline") "snapshot" else op, body.getString("op"))
                        assertEquals(1, body.get("v"))
                        val rid = UUID.fromString(body.getString("rid")).toString()
                        assertTrue(ids.add(rid))
                        check(body)
                        val out = connection.getOutputStream()
                        if (op == "offline") {
                            out.write("HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n".toByteArray())
                            return@use
                        }
                        val data = if (op == "snapshot") snapshot() else JSONObject()
                        data.put("v", 1).put("rid", rid).put("ok", true)
                        val response = SyncCrypto.seal(key, "pc", JSONObject().put("result", data)).toString().toByteArray()
                        out.write("HTTP/1.1 200 OK\r\nContent-Length: ${response.size}\r\n\r\n".toByteArray())
                        out.write(response)
                    }
                }
                val client = OrchestraClient(sync, "pc")
                val read = desktop("snapshot") { assertEquals(3, it.length()) }
                val data = client.snapshot()
                read.await()
                assertEquals("排练", data.name)
                val send = desktop("send") {
                    assertEquals(7, it.length())
                    assertEquals("score", it.getString("canvas"))
                    assertEquals(12345678901L, it.get("revision"))
                    assertEquals("main", it.getString("target"))
                    assertEquals("请检查🎻", it.getString("message"))
                }
                client.send(data, "main", "请检查🎻")
                send.await()
                val save = desktop("config") {
                    assertEquals(6, it.length())
                    assertEquals("score", it.getString("canvas"))
                    assertFalse(it.has("revision"))
                    assertEquals(300, it.getJSONObject("previous").get("timeout"))
                    assertEquals(10, it.getJSONObject("values").get("retries"))
                }
                client.configure(data, OrchestraConfig(10, 10))
                save.await()
                val offline = desktop("offline")
                val failure = runCatching { client.snapshot() }.exceptionOrNull()
                offline.await()
                assertTrue(failure is OrchestraOffline && failure.reason.contains("未运行"))
            }
        } finally {
            sync.stop()
            dir.deleteRecursively()
        }
    }
}
