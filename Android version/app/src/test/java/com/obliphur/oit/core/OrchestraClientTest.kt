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

    @Test fun contextMeterIsOptionalAndScopedToRoom() {
        val raw = snapshot()
        val source = raw.getJSONArray("rooms").getJSONObject(1)
        val usage = JSONObject("""{"used":72000,"window":1000000,"limit":150000,"estimated":false}""")
        source.put("context_usage", usage)
        fun rooms() = OrchestraProtocol.snapshot(raw).rooms
        assertNull(rooms().first().context)
        val measured = rooms().last().context!!
        assertEquals(0.072f, measured.fraction, 0.00001f)
        assertFalse(measured.atLimit || measured.estimated)
        usage.put("estimated", true).put("used", 150000)
        assertTrue(rooms().last().context!!.let { it.estimated && it.atLimit })
        usage.put("limit", 250000)
        assertFalse(rooms().last().context!!.atLimit)
        usage.put("used", 250000)
        assertTrue(rooms().last().context!!.atLimit)
        usage.put("limit", 0)
        assertFalse(rooms().last().context!!.atLimit)
        usage.put("used", 1100000)
        assertEquals(1f, rooms().last().context!!.fraction, 0f)
        usage.put("window", 0)
        assertNull(rooms().last().context)
        usage.put("window", 1000000).put("used", "无效")
        assertNull(rooms().last().context)
    }

    @Test fun v1SnapshotAndGuardedWrites() {
        val data = OrchestraProtocol.snapshot(snapshot())
        assertEquals(1700000000L, data.messages.single().time)
        val current = snapshot()
        current.getJSONArray("messages").getJSONObject(0).put("time", 1700000000900L)
        assertEquals(1700000000L, OrchestraProtocol.snapshot(current).messages.single().time)
        assertEquals("第一步", data.tasks.single().detail)
        assertEquals("one", data.floors.single().rooms.single().members.single())
        val text = "🎻".repeat(48_000)
        current.getJSONArray("messages").getJSONObject(0).put("text", text)
        assertEquals(text, OrchestraProtocol.snapshot(current).messages.single().text)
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

    private fun withForm(): JSONObject = snapshot().apply {
        getJSONArray("tasks").getJSONObject(0).put("status", "待确认").put("pending", true).put("rev", 19)
            .put("form", JSONObject("""{"id":"request-1","title":"配置","fields":[
                {"id":"mode","type":"select","label":"计划","options":["普通","进阶"],"default":"普通"},
                {"id":"size","type":"number","label":"数量","min":1,"max":8,"required":true,"when":{"field":"mode","value":"进阶"}},
                {"id":"days","type":"multi","label":"日期","options":["今天","明天"]},
                {"id":"save","type":"boolean","label":"保存","required":true,"when":{"field":"days","value":"明天"}},
                {"id":"site","type":"login","label":"官网","url":"https://example.org/path","required":true,"default":true}
            ]}"""))
    }

    @Test fun formProjectionAndGuardedAnswers() {
        val data = OrchestraProtocol.snapshot(withForm())
        val task = data.tasks.single()
        val form = requireNotNull(task.form)
        assertEquals("example.org", form.fields.last().link?.host)
        assertNotNull(form.answers(emptyMap()).error) // 登录字段不能由默认值代确认
        val draft = mapOf("site" to true, "size" to "9", "days" to listOf("明天"), "save" to false, "accept" to true)
        val payload = OrchestraProtocol.respond(data, task, draft, false)
        assertEquals("respond_form", payload.getString("op"))
        assertFalse(payload.has("message"))
        val values = payload.getJSONObject("values")
        assertFalse(values.has("accept"))
        assertFalse(values.has("size"))
        assertFalse(values.getBoolean("save"))
        assertEquals("普通", values.getString("mode"))
        assertNotNull(form.answers(draft + ("mode" to "进阶")).error)
        val active = form.answers(draft + mapOf("mode" to "进阶", "size" to "7"))
        assertNull(active.error)
        assertEquals(7, active.values.getInt("size"))
        assertEquals(0, OrchestraProtocol.respond(data, task, draft, true).getJSONObject("values").length())
        assertThrows(IllegalArgumentException::class.java) { OrchestraProtocol.respond(data, task.copy(rev = 18), draft, false) }
        val approval = withForm().apply { getJSONArray("tasks").getJSONObject(0).put("status", "等待授权") }
        assertNull(OrchestraProtocol.snapshot(approval).tasks.single().form)
        for (url in listOf("file:///not-a-site", "http://example.org", "https://name@example.org",
                           "https://example.org/?query=1", "https://example.org/#fragment", "https://127.0.0.1/",
                           "https://server.local", "https://example.org/reset/code", "https://example.org/../path",
                           "https://example.org:8443/", "https://example.org/%2f")) {
            val bad = withForm()
            bad.getJSONArray("tasks").getJSONObject(0).getJSONObject("form").getJSONArray("fields").getJSONObject(4).put("url", url)
            assertNull(OrchestraProtocol.snapshot(bad).tasks.single().form)
        }
    }

    @Test fun onlyTransmitPathsAndValidLocalDates() {
        val form = OrchestraForm.parse(JSONObject("""{"id":"request","title":"设置","fields":[
            {"id":"day","type":"date","label":"日期"}, {"id":"hour","type":"time","label":"时间"},
            {"id":"folder","type":"directory","label":"电脑目录"}, {"id":"file","type":"file","label":"电脑文件"},
            {"id":"notes","type":"textarea","label":"备注","required":false}
        ]}"""))
        val draft = mapOf("day" to "2028-02-29", "hour" to "00:15", "folder" to "D:/demo", "file" to "D:/demo/file")
        val answers = form.answers(draft)
        assertNull(answers.error)
        assertEquals("D:/demo/file", answers.values.getString("file"))
        assertFalse(answers.values.has("notes"))
        assertNotNull(form.answers(draft + ("day" to "2027-02-29")).error)
        assertNotNull(form.answers(draft + ("hour" to "24:00")).error)
        assertNotNull(form.answers(draft + ("notes" to "a".repeat(4001))).error)
        val invalid = form.answers(draft + ("notes" to "password=invalid"))
        assertNotNull(invalid.error)
        assertFalse(invalid.values.has("notes"))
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
                val pending = OrchestraProtocol.snapshot(withForm())
                val respond = desktop("respond_form") {
                    assertEquals("score", it.getString("canvas"))
                    assertEquals("job", it.getString("id"))
                    assertEquals(19, it.getInt("rev"))
                    assertEquals("request-1", it.getString("form_id"))
                    assertTrue(it.getJSONObject("values").getBoolean("site"))
                    assertFalse(it.getBoolean("declined"))
                    assertFalse(it.has("accept"))
                }
                client.respond(pending, pending.tasks.single(), mapOf("site" to true, "days" to listOf("今天")), false)
                respond.await()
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
