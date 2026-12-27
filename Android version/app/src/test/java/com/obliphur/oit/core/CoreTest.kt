package com.obliphur.oit.core

import com.obliphur.oit.ai.AiConfig
import com.obliphur.oit.ai.Profile
import com.obliphur.oit.service.Dns
import com.obliphur.oit.service.Packets
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.json.JSONObject
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.time.LocalDate
import java.time.LocalDateTime

class CoreTest {
    @Test fun staleOutingAfterSleepCannotStart() {
        val dir = tmp()
        try {
            val core = Core(dir, NoHost) { 1000.0 }
            assertEquals("", core.timer.startSleep())
            assertTrue(core.startOuting(2).isNotEmpty())
            assertNull(core.behavior.current())
            core.timer.wake()
            assertEquals("", core.startOuting(2))
            val id = core.behavior.current()!!.id
            assertTrue(core.startOuting(2).isNotEmpty())
            assertEquals(id, core.behavior.current()?.id)
            core.stopOuting()
            assertNull(core.behavior.current())
        } finally { dir.deleteRecursively() }
    }

    @Test fun sleepOverlayFollowsEntryWakeRestartAndSync() {
        val dir = tmp()
        try {
            val timer = Core(dir, NoHost) { 1000.0 }.timer
            val state = timer.sleepState
            assertNull(state.value)
            assertEquals("", timer.startSleep())
            val since = checkNotNull(state.value)
            val restored = Core(dir, NoHost) { 1001.0 }.timer
            assertEquals(since, restored.sleepState.value)
            restored.wake()
            assertNull(restored.sleepState.value)
            assertNull(Core(dir, NoHost) { 1002.0 }.timer.sleepState.value)
            timer.adopt(JSONObject().put("state", "idle").put("owner", "pc"))
            assertNull(state.value)
            timer.adopt(JSONObject().put("state", "sleep").put("owner", "pc").put("since", since.iso()))
            assertEquals(since, state.value)
            timer.wake()
            assertNull(state.value)
        } finally { dir.deleteRecursively() }
    }

    @Test
    fun focusCheckSkipsOuting() {
        val core = Core(tmp(), NoHost) { 1000.0 }
        val now = LocalDateTime.now()
        val start = now.minusSeconds((Cfg.FOCUS_CHECK_EVERY + Cfg.FOCUS_CHECK_GRACE + 60).toLong())
        core.timer.adopt(JSONObject().put("state", "running").put("owner", "")
            .put("start", start.iso()).put("checks", 0).put("ok", 0))
        assertEquals("", core.behavior.start(3, "", start.plusMinutes(10)))
        core.timer.check()
        assertEquals(TState.RUNNING, core.timer.state)
        assertTrue(core.notices.none { it.tag == "check" })
        core.behavior.stop({ false }, now)
        core.timer.check()
        assertEquals(TState.RUNNING, core.timer.state)
        assertTrue(core.timer.nextDeadline()!! > 0)
        assertTrue(core.notices.none { it.tag == "check" })
    }

    /** 提醒只在焦点显示, 焦点转移不确认, 手动确认同步后不重弹。 */
    @Test
    fun focusCheckFollowsFocus() {
        val pc = Core(tmp(), NoHost) { 1000.0 }
        val phone = Core(tmp(), NoHost) { 1000.0 }
        var pcFocused = true
        pc.isLatestActive = { pcFocused }
        phone.isLatestActive = { !pcFocused }
        val start = LocalDateTime.now().minusSeconds(Cfg.FOCUS_CHECK_EVERY.toLong() + 60)
        val live = JSONObject().put("state", "running").put("owner", "")
            .put("start", start.iso()).put("checks", 0).put("ok", 0)
        pc.timer.adopt(live)
        phone.timer.adopt(live)
        pc.timer.check()
        phone.timer.check()
        val originalMessage = pc.notices.single { it.tag == "check" }.message
        assertTrue(phone.notices.none { it.tag == "check" })
        pcFocused = false
        pc.timer.check()
        phone.timer.check()
        pc.timer.check()
        assertTrue(pc.notices.none { it.tag == "check" })
        assertEquals(0, pc.timer.liveState().getInt("checks"))
        assertEquals(0, phone.timer.liveState().getInt("checks"))
        val reminder = phone.notices.single { it.tag == "check" }
        assertEquals(originalMessage, reminder.message)
        phone.closeNotice(reminder.id, "ok")
        assertEquals(1, phone.timer.liveState().getInt("checks"))
        pc.timer.adopt(phone.timer.liveState())
        pcFocused = true
        pc.timer.check()
        phone.timer.check()
        assertTrue(pc.notices.none { it.tag == "check" })
        assertTrue(phone.notices.none { it.tag == "check" })
    }

    /** 非焦点的计时器主人仍按原期限自动结束未确认的专注。 */
    @Test
    fun focusCheckTimeoutWithoutFocus() {
        val core = Core(tmp(), NoHost) { 1000.0 }
        core.isLatestActive = { false }
        val seconds = Cfg.FOCUS_CHECK_EVERY + Cfg.FOCUS_CHECK_GRACE + 60
        core.timer.adopt(JSONObject().put("state", "running").put("owner", "")
            .put("start", LocalDateTime.now().minusSeconds(seconds.toLong()).iso())
            .put("checks", 0).put("ok", 0))
        core.timer.check()
        assertEquals(TState.IDLE, core.timer.state)
        assertTrue(core.notices.none { it.tag == "check" })
    }

    /** 请求处理端不是焦点时不弹, 提示同步给焦点设备且只显示一次。 */
    @Test
    fun commNoticesFollowFocus() {
        val phone = Core(tmp(), NoHost) { 0.0 }
        val pc = Core(tmp(), NoHost) { 0.0 }
        phone.isLatestActive = { false }
        pc.isLatestActive = { true }
        phone.comm.queueFocusNotice("test notice")
        assertTrue(phone.comm.takeFocusNotices().isEmpty())
        pc.comm.applyDoc(phone.comm.syncDoc())
        assertEquals(listOf("test notice"), pc.comm.takeFocusNotices())
        assertTrue(pc.comm.takeFocusNotices().isEmpty())
        phone.comm.applyDoc(pc.comm.syncDoc())
        phone.isLatestActive = { true }
        assertTrue(phone.comm.takeFocusNotices().isEmpty())
    }

    /** 暂停/继续要跨设备生效, 数据按墙上时间记录, 计时器才倒退。 */
    @Test
    fun focusPauseSyncAndData() {
        val dir = tmp()
        val a = Core(dir, NoHost) { 1000.0 }
        val b = Core(tmp(), NoHost) { 1000.0 }
        val now = LocalDateTime.now().withNano(0)
        val start = now.minusSeconds(600)
        val live = JSONObject().put("state", "running").put("owner", "a")
            .put("start", start.iso()).put("checks", 0).put("ok", 0)
        a.timer.adopt(live)
        b.timer.adopt(live)
        a.timer.adopt(JSONObject(live.toString()).put("pause", now.minusSeconds(90).iso()))
        assertTrue(a.timer.focusPaused)
        assertEquals(330.0, a.timer.elapsed, 3.0)
        b.timer.adopt(a.timer.liveState())
        assertTrue(b.timer.focusPaused)
        assertEquals(165.0, b.timer.focusPauseRemaining!!, 3.0)
        assertEquals(510.0, a.dm.focusHours(now.toLocalDate(), a.timer.calendarLive()).sumOf { it.first }, 3.0)
        a.timer.toggleFocusPause()
        b.timer.adopt(a.timer.liveState())
        assertFalse(b.timer.focusPaused)
        assertNull(b.timer.focusPauseRemaining)
        a.timer.onAction()
        assertEquals(10.0 / 60.0, a.dm.todayHours(), 0.001)
        assertEquals(510.0, a.dm.focusHours(now.toLocalDate(), null).sumOf { it.first }, 3.0)
        assertEquals(600.0, a.dm.focusHours(now.toLocalDate(), null, false).sumOf { it.first }, 3.0)
        assertTrue(DataStore(dir, { 3600.0 }, { "Idle" }).focus.any { it.pause })
    }

    /** 回退到零自动结束, 暂停记录保留; 按继续或结束也不应重新计时或进入休息. */
    @Test
    fun focusPauseZeroEnds() {
        for (action in listOf("tick", "check", "resume", "end")) {
            val dir = tmp()
            val core = Core(dir, NoHost) { 1000.0 }
            val now = LocalDateTime.now().withNano(0)
            val live = JSONObject().put("state", "running").put("owner", "")
                .put("start", now.minusSeconds(600).iso()).put("pause", now.minusSeconds(300).iso())
            core.timer.adopt(live)
            assertEquals(0.0, core.timer.elapsed, 0.0)
            assertEquals(0.0, core.timer.nextDeadline()!!, 0.0)
            when (action) {
                "tick" -> core.timer.tick()
                "check" -> core.timer.check()
                "resume" -> core.timer.toggleFocusPause()
                "end" -> core.timer.onAction()
            }
            assertEquals(action, TState.IDLE, core.timer.state)
            assertFalse(core.timer.focusPaused)
            assertEquals(0, core.timer.breakCarry)
            assertEquals(0, core.timer.autoRest)
            assertEquals(1, core.notices.size)
            assertTrue(core.notices.single().message.contains("0"))
            core.timer.tick()
            core.timer.check()
            assertEquals(1, core.notices.size)
            assertEquals(300.0, core.dm.focusHours(now.toLocalDate(), null).sumOf { it.first }, 3.0)
            assertEquals(600.0, core.dm.focusHours(now.toLocalDate(), null, false).sumOf { it.first }, 3.0)
            val saved = Store.readObj(File(dir, "timer_state.json"))!!
            assertNull(saved.optJSONObject("focus"))
        }
    }

    /** 界面倒计时与唤醒时刻一致; 暂停还没退到零不能结束, 不足一秒时仍显示一秒. */
    @Test
    fun focusPauseZeroDeadline() {
        var mono = 1000.0
        val core = Core(tmp(), NoHost) { mono }
        core.settings.effective["PAUSE_REWIND"] = 2.5
        core.timer.onAction()
        core.timer.tick()
        assertEquals(TState.RUNNING, core.timer.state)
        assertNull(core.timer.focusPauseRemaining)
        mono += 600.0
        core.timer.toggleFocusPause()
        assertEquals(240.0, core.timer.focusPauseRemaining!!, 0.001)
        assertEquals(240.0, core.timer.nextDeadline()!!, 0.001)
        mono += 239.75
        core.timer.tick()
        assertEquals(TState.RUNNING, core.timer.state)
        val left = core.timer.focusPauseRemaining!!
        assertEquals(0.25, left, 0.001)
        assertEquals("00:01", fmtMs(left))
        mono += 0.25
        core.timer.tick()
        assertEquals(TState.IDLE, core.timer.state)
        assertNull(core.timer.focusPauseRemaining)
        assertEquals(1, core.notices.size)
    }

    /** Gemini 模型经 OpenAI 中转时, 重开不能再改回原生协议。 */
    @Test
    fun geminiRelayProtocolPersists() {
        val file = File(tmp(), "ai_config.json")
        val cfg = AiConfig(file)
        cfg.putProfile("custom", Profile("custom", "https://relay.example/v1", "openai", "gemini-test", "k", "gemini", "custom"))
        assertTrue(cfg.save())
        assertEquals("openai", AiConfig(file).profile("custom").protocol)
    }

    /** 删除默认或其他预设后, 重启保留列表与分配; 满额自建项不能被预设挤掉。 */
    @Test
    fun deletedAiPresetsStayDeleted() {
        val file = File(tmp(), "ai_config.json")
        val cfg = AiConfig(file)
        val presets = cfg.order.toList()
        val id = cfg.addConfig("保留的中转")
        assertTrue(id.isNotEmpty())
        cfg.putProfile(id, Profile("custom", "https://relay.example/v1", "openai", "relay-model", "", "gemini", "custom"))
        assertTrue(cfg.setActive("claude"))
        cfg.assignConfig("保留.txt", id)
        cfg.assignConfig("删除.txt", "gemini")
        assertTrue(cfg.removeConfig("claude"))
        assertTrue(cfg.removeConfig("gemini"))
        assertTrue(cfg.renameConfig("deepseek", "保留的预设"))
        assertTrue(cfg.save())
        var reopened = AiConfig(file)
        assertEquals(cfg.order, reopened.order)
        assertEquals(cfg.profiles, reopened.profiles)
        assertEquals(cfg.names, reopened.names)
        assertEquals(cfg.provider, reopened.provider)
        assertEquals(cfg.assign, reopened.assign)
        assertEquals(reopened.provider, reopened.configFor("删除.txt"))

        for (preset in presets) if (preset in cfg.profiles) assertTrue(cfg.removeConfig(preset))
        while (cfg.addConfig("自建").isNotEmpty()) { }
        assertTrue(cfg.setActive(cfg.order.last()))
        assertTrue(cfg.save())
        repeat(2) {
            reopened = AiConfig(file)
            assertEquals(cfg.order, reopened.order)
            assertEquals(com.obliphur.oit.ai.Ai.MAX_CONFIGS, reopened.order.size)
            assertEquals(cfg.profiles, reopened.profiles)
            assertEquals(cfg.names, reopened.names)
            assertEquals(cfg.provider, reopened.provider)
            assertEquals(cfg.assign, reopened.assign)
            assertTrue(reopened.save())
        }
    }

    private fun tmp(): File = Files.createTempDirectory("oit").toFile()

    @Test
    fun breakFormula() {
        val table = mapOf(10.0 to 2.1, 15.0 to 3.1, 30.0 to 8.6, 45.0 to 14.3, 60.0 to 20.4, 90.0 to 33.2,
            120.0 to 47.1, 150.0 to 62.0, 180.0 to 68.2, 240.0 to 78.0)
        for ((t, f) in table) assertEquals("F($t)", f, Math.round(computeF(t) * 10) / 10.0, 1e-9)
        assertEquals("01:05", fmtMs(64.2))
        assertEquals("2h 05m", fmtHm(7500.0))
        assertEquals("0.4", numText(0.4))
        assertEquals("2", numText(2.0))
    }

    @Test
    fun apiHostsForDnsFilter() {
        val d = tmp()
        val core = Core(d, NoHost) { 0.0 }
        val cfg = AiConfig(File(d, "ai_config.json"))
        cfg.provider = "custom"
        cfg.profiles["custom"] = Profile("custom", "https://relay.example/v1", "openai", "m", "k")
        cfg.save()
        // 所有配置的地址都要放行 (聊天可能给不同 AI 用不同配置), 默认配置也在里面
        assertTrue(core.apiHosts().containsAll(listOf("relay.example", "api.anthropic.com")))
    }

    @Test
    fun achievements() {
        val d = tmp()
        File(d, "settings_changes.log").writeText("2026-01-02 03:04:05  SETUP period ended by user\n")
        val now = LocalDateTime.of(2026, 1, 20, 12, 0)
        val first = AchievementStore.guessFirstLaunch(d, null, listOf("2026-01-05"), now)
        assertEquals(LocalDateTime.of(2026, 1, 2, 3, 4, 5), first)
        val f = File(d, "achievements.json")
        val s = AchievementStore(f) { first }
        val hours = mapOf("2026-01-11" to (0 until 9).associate { "$it" to "sleeping" } + mapOf("9" to "Sleeping/学习", "10" to "SLEEPING/吃饭"))
        val got = s.check(AchFacts(now, first, false, mapOf("2026-01-03" to 4.2), hours))
        assertEquals(setOf("awake", "day1", "setup_done", "day7", "day14", "study1", "study4", "sleep10", "log_day1"), got.toSet())
        assertTrue(s.check(AchFacts(now, first, false, emptyMap(), emptyMap())).isEmpty())
        // 天数按日期在 00:00 达成
        val late = LocalDateTime.of(2026, 3, 1, 23, 59)
        assertTrue(AchievementStore.CHECKS["day1"]!!(AchFacts(LocalDateTime.of(2026, 3, 2, 0, 0, 1), late, true, emptyMap(), emptyMap())))
        assertFalse(AchievementStore.CHECKS["day1"]!!(AchFacts(LocalDateTime.of(2026, 3, 1, 23, 59, 59),
            LocalDateTime.of(2026, 3, 1, 0, 0), true, emptyMap(), emptyMap())))
        val s2 = AchievementStore(f) { now }
        assertEquals(first, s2.first)
        assertEquals(got, s2.unseen)
        assertEquals(listOf("study8"), s2.merge(mapOf("study8" to "2026-01-05T10:00:00", "awake" to "2025-12-31T00:00:00",
            "nope" to "2026-01-01T00:00:00", "day30" to null)))
        assertEquals(LocalDateTime.of(2025, 12, 31, 0, 0), s2.unlocked["awake"])
        s2.markSeen("awake")
        assertFalse("awake" in AchievementStore(f) { now }.unseen)
        assertTrue(AchievementStore.isEnglish("overload") && !AchievementStore.isEnglish("苏醒"))
        // 仓鼠 / 第一次对决 / 毋畏天灾 / 月度杰出主管
        val z = LocalDateTime.of(2026, 1, 1, 0, 0)
        val c = AchievementStore.CHECKS
        assertFalse(c["hamster"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), carry = 3 * 3600 - 1.0)))
        assertTrue(c["hamster"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), carry = 3 * 3600.0)))
        fun rec(result: String, end: String) = org.json.JSONObject().put("result", result).put("end", end)
        assertTrue(c["duel1"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), listOf(rec("completed", "2026-10-12T12:00:00")))))
        assertFalse(c["duel1"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), listOf(rec("failed", "2026-10-12T12:00:00")))))
        val six = listOf(12, 13, 14, 15, 16, 18).map { rec("completed", "2026-10-%02dT12:00:00".format(it)) }
        assertFalse(c["calamity7"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), six + rec("failed", "2026-10-17T12:00:00"))))
        assertFalse(c["calamity7"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), six + rec("completed", "2026-10-19T00:00:01"))))
        assertTrue(c["calamity7"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), six + rec("completed", "2026-10-18T23:59:00"))))
        val oct = (1..30).associate { "2026-10-%02d".format(it) to 8.0 }
        assertTrue(c["month240"]!!(AchFacts(z, z, false, oct, emptyMap())))
        assertFalse(c["month240"]!!(AchFacts(z, z, false, oct + ("2026-10-30" to 7.9), emptyMap())))
        // 新增成就覆盖检查
        assertEquals(AchievementStore.BY_ID.keys, c.keys)
        assertEquals(61, AchievementStore.ALL.size)
        assertTrue(c["streak30"]!!(AchFacts(z, z, false, oct, emptyMap())))
        assertTrue(c["active_days30"]!!(AchFacts(z, z, false, oct, emptyMap())))
        assertTrue(c["week50"]!!(AchFacts(z, z, false, oct, emptyMap())))
        assertTrue(c["month100"]!!(AchFacts(z, z, false, oct, emptyMap())))
        assertTrue(c["weekend_warrior"]!!(AchFacts(z, z, false, mapOf("2026-10-03" to 6.0), emptyMap())))
        assertFalse(c["weekend_warrior"]!!(AchFacts(z, z, false, mapOf("2026-10-05" to 8.0), emptyMap())))
        assertTrue(c["new_year_focus"]!!(AchFacts(z, z, false, mapOf("2026-01-01" to 1.0), emptyMap())))
        assertTrue(c["full_day24"]!!(AchFacts(z, z, false, emptyMap(), mapOf("2026-01-01" to (0 until 24).associate { "$it" to "学习" }))))
        assertTrue(c["multitask_hour"]!!(AchFacts(z, z, false, emptyMap(), mapOf("2026-01-01" to mapOf("9" to "学习/喝茶/听歌")))))
        assertTrue(c["variety10"]!!(AchFacts(z, z, false, emptyMap(), mapOf("2026-01-01" to (0 until 10).associate { "$it" to "act$it" }))))
        assertTrue(c["contract_streak3"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(),
            listOf(rec("completed", "2026-10-01T10:00:00"), rec("completed", "2026-10-02T10:00:00"), rec("completed", "2026-10-03T10:00:00")))))
        assertTrue(c["contract_comeback"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(),
            listOf(rec("failed", "2026-10-01T10:00:00"), rec("completed", "2026-10-02T10:00:00")))))
        assertTrue(c["contract_uncut"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(),
            listOf(org.json.JSONObject().put("result", "completed").put("level", 10).put("orig_level", 10).put("cut", org.json.JSONObject())))))
        assertFalse(c["contract_uncut"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(),
            listOf(org.json.JSONObject().put("result", "completed").put("level", 10).put("orig_level", 12).put("cut", org.json.JSONObject().put("t1", 2))))))
        assertTrue(c["night_owl"]!!(AchFacts(LocalDateTime.of(2026, 1, 1, 3, 30), z, false, emptyMap(), emptyMap())))
        assertTrue(c["early_bird"]!!(AchFacts(LocalDateTime.of(2026, 1, 1, 6, 0), z, false, emptyMap(), emptyMap())))
        assertTrue(c["hamster1"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), carry = 3600.0)))
        assertTrue(c["hamster5"]!!(AchFacts(z, z, false, emptyMap(), emptyMap(), carry = 5 * 3600.0)))
    }

    @Test
    fun settingsCooldown() {
        val f = File(tmp(), "s.json")
        val m = Settings(f)
        assertTrue(m.fresh)
        assertEquals(7200.0, m.num("DAILY_LIMIT"), 0.0)
        // 第一次改也要等
        assertEquals(StageResult.STAGED, m.stage("DAILY_LIMIT", 3600.0).first)
        assertEquals(7200.0, m.num("DAILY_LIMIT"), 0.0)
        assertTrue(m.pendingLeftSeconds("DAILY_LIMIT") in 47 * 3600..48 * 3600)
        // 改回当前值 = 取消
        assertEquals(StageResult.STAGED, m.stage("DAILY_LIMIT", 7200.0).first)
        assertTrue(m.pending.isEmpty())
        assertEquals(StageResult.NOCHANGE, m.stage("DAILY_LIMIT", 7200.0).first)
        // 即时项
        assertEquals(StageResult.INSTANT, m.stage("THEME", "claude").first)
        // 超出范围
        assertEquals(StageResult.INVALID, m.stage("COOLDOWN", 999999.0).first)
        assertEquals(StageResult.INVALID, m.stage("COOLDOWN", "abc").first)
        // 配置期: 立即生效, 排队中的也立即生效
        m.stage("COOLDOWN", 120.0)
        m.startSetup()
        assertTrue(m.inSetup())
        assertEquals(listOf("COOLDOWN"), m.promoteDue())
        assertEquals(120.0, m.num("COOLDOWN"), 0.0)
        val m2 = Settings(f)
        assertFalse(m2.fresh)
        assertTrue(m2.inSetup())
        m2.endSetup()
        assertEquals(StageResult.STAGED, m2.stage("FILTER_MODE", "whitelist").first)
        assertEquals("blacklist", m2.str("FILTER_MODE"))
        // 借贷过多后的一次免等待
        assertTrue(m2.grantFreeChange("DAILY_LIMIT"))
        assertFalse(m2.grantFreeChange("DAILY_LIMIT"))
        assertEquals(StageResult.INSTANT, m2.stage("DAILY_LIMIT", 3600.0).first)
        assertEquals(StageResult.STAGED, m2.stage("DAILY_LIMIT", 1800.0).first)
        // 选项 "1" / 1 / 1.0 是同一个值
        assertEquals("1", m2.coerce("HOUR_LOG_ENABLED", 1))
        assertEquals("1.0", m2.coerce("FONT_SCALE", 1))
        // 文件里被改坏的数值退回默认值
        m2.effective["TICK_CLAMP"] = 99999.0
        assertEquals(30.0, m2.num("TICK_CLAMP"), 0.0)
    }

    @Test
    fun ruleNormalize() {
        assertEquals("www.bilibili.com", normDomain("https://www.Bilibili.com:443/video?x=1"))
        assertEquals("example.com", normDomain("*.example.com"))
        assertEquals("github.com", normDomain("user:pw@github.com/a"))
        assertEquals("", normDomain("localnamenodot"))
        assertEquals("", normDomain("a b.com"))
        assertEquals("tv.danmaku.bili", normApp("https://play.google.com/store/apps/details?id=tv.danmaku.bili&hl=zh"))
        assertEquals("com.a.b", normApp("package:com.a.b"))
        assertEquals("", normApp("chrome"))
        assertTrue(domainMatch("a.b.com", "b.com"))
        assertFalse(domainMatch("ab.com", "b.com"))
    }

    @Test
    fun ruleStore() {
        var clock = LocalDateTime.of(2026, 1, 1, 12, 0)
        val path = File(tmp(), "r.json")
        val rs = RuleStore(path, now = { clock })
        var instant = true
        rs.instant = { instant }
        assertEquals(RuleResult.APPLIED, rs.add(RuleKeys.WHITE_DOMAINS, "school.edu.cn").first)
        assertEquals(RuleResult.EXISTS, rs.add(RuleKeys.WHITE_DOMAINS, "school.edu.cn").first)
        assertEquals(RuleResult.APPLIED, rs.add(RuleKeys.BLACK_DOMAINS, "bilibili.com").first)
        assertEquals(RuleResult.APPLIED, rs.add(RuleKeys.BLACK_APPS, "com.steam").first)
        assertEquals(RuleResult.APPLIED, rs.add(RuleKeys.WHITE_APPS, "com.code").first)
        assertEquals(RuleResult.INVALID, rs.add(RuleKeys.WHITE_DOMAINS, "???").first)
        instant = false
        val s = rs.snap
        val B = RuleKeys.BLACKLIST
        val W = RuleKeys.WHITELIST
        // 联网只看网站名单, 应用名单不参与 (MECHANICS 4.1 / 14.2)
        assertEquals(true to "whitelist-domain", s.decide("www.school.edu.cn", false, W))
        assertEquals(false to "offline", s.decide("zhihu.com", false, W))
        assertEquals(true to "online", s.decide("www.bilibili.com", true, W))
        assertEquals(true to "default-allow", s.decide("www.school.edu.cn", false, B))
        assertEquals(false to "blacklist-domain", s.decide("www.bilibili.com", false, B))
        assertEquals(true to "online", s.decide("www.bilibili.com", true, B))  // 联网中全部放行
        assertEquals(true to "local", s.decide("127.0.0.1", false, W))
        assertEquals(true to "default-allow", s.decide("notbilibili.com", false, B))
        // 应用名单只管锁定
        assertEquals(false to "blacklist-app", s.appAllowed("com.steam", false, B))
        assertEquals(true to "rest", s.appAllowed("com.steam", true, B))   // 休息中全部放行
        assertEquals(true to "default-allow", s.appAllowed("com.code", false, B))
        assertEquals(true to "whitelist-app", s.appAllowed("com.code", false, W))
        assertEquals(false to "not-whitelisted", s.appAllowed("com.steam", false, W))
        assertEquals(true to "rest", s.appAllowed("com.steam", true, W))
        // 删除一律要等; 等待中再加回 = 取消
        assertEquals(RuleResult.STAGED, rs.remove(RuleKeys.BLACK_DOMAINS, "bilibili.com").first)
        assertEquals(RuleResult.STAGED, rs.remove(RuleKeys.BLACK_DOMAINS, "bilibili.com").first)
        assertEquals(1, rs.pending.size)
        assertEquals(RuleResult.CANCELLED, rs.add(RuleKeys.BLACK_DOMAINS, "bilibili.com").first)
        assertEquals(RuleResult.STAGED, rs.add(RuleKeys.BLACK_APPS, "com.qq").first)
        assertFalse("com.qq" in rs.items(RuleKeys.BLACK_APPS))
        assertEquals(RuleResult.CANCELLED, rs.remove(RuleKeys.BLACK_APPS, "com.qq").first)
        assertTrue(rs.pending.isEmpty())
        // 过滤名单模式的切换在排队: 新模式的名单提前设置, 立即保存; 其他名单照常等
        rs.presetKeys = { setOf(RuleKeys.WHITE_DOMAINS, RuleKeys.WHITE_APPS) }
        assertEquals(RuleResult.APPLIED, rs.add(RuleKeys.WHITE_DOMAINS, "preset.example.com").first)
        assertTrue("preset.example.com" in rs.items(RuleKeys.WHITE_DOMAINS))
        assertEquals(RuleResult.STAGED, rs.add(RuleKeys.BLACK_DOMAINS, "later.example.com").first)
        assertEquals(RuleResult.APPLIED, rs.remove(RuleKeys.WHITE_DOMAINS, "preset.example.com").first)
        assertEquals(RuleResult.CANCELLED, rs.remove(RuleKeys.BLACK_DOMAINS, "later.example.com").first)
        rs.presetKeys = { emptySet() }
        assertTrue(rs.pending.isEmpty())
        // 排队写进文件, 重新读取后照样按时生效
        assertEquals(RuleResult.STAGED, rs.add(RuleKeys.WHITE_DOMAINS, "wikipedia.org").first)
        val rs2 = RuleStore(path, now = { clock })
        assertEquals(1, rs2.pending.size)
        clock = clock.plusHours(47)
        assertTrue(rs2.promoteDue().isEmpty())
        clock = clock.plusHours(2)
        assertEquals(1, rs2.promoteDue().size)
        assertTrue("wikipedia.org" in rs2.items(RuleKeys.WHITE_DOMAINS))
    }

    @Test
    fun netQuota() {
        val dir = tmp()
        val s = Settings(File(dir, "s.json"))
        var now = 1_000_000L
        val n = NetGuard(dir, s) { now }
        var calls = 0
        n.backend = { calls++ }
        val limit = s.dailyQuota(LocalDate.now())
        assertEquals(limit, n.remaining, 0.0)
        assertNotNull(n.request(0, "x"))
        assertNotNull(n.request(100000, "x"))
        assertNull(n.request(10, "查资料"))
        assertEquals("pending", n.mode)
        assertNotNull(n.request(10, "y"))
        now += 299_000
        assertNull(n.tick(1.0))
        now += 2_000
        assertEquals("started", n.tick(1.0))
        assertTrue(n.online)
        // 每一步最多计入 TICK_CLAMP 秒
        n.tick(1000.0)
        assertEquals(1.0 + 30.0, n.used, 1e-6)
        n.endEarly()
        assertFalse(n.online)
        // 快速访问 ×2
        assertNull(n.request(1, "q", quick = true))
        n.tick(0.0)
        assertTrue(n.grantQuick)
        assertNull(n.tick(30.0))
        assertEquals("ended", n.tick(30.0))
        assertEquals(31.0 + 120.0, n.used, 1e-6)
        // 借贷: 今天 +X, 明天 -2X; 最多借明天剩余的一半
        val tomorrow = s.dailyQuota(LocalDate.now().plusDays(1))
        assertEquals(tomorrow / 2, n.loanLeft, 1e-6)
        assertNull(n.borrow(10, "急用"))
        assertEquals(600.0, n.bonus, 0.0)
        assertEquals(1200.0, n.tomorrowUsed, 0.0)
        // 休息中冷静期打折
        assertNull(n.request(5, "r", cooldownRate = 0.4))
        assertEquals(now + 120_000, n.pending!!.at)
        n.cancel()
        // 欠款记到之后第一次打开的那一天
        val state = File(dir, "net_state.json")
        state.writeText(state.readText().replace(LocalDate.now().key(), LocalDate.now().minusDays(3).key()))
        val n2 = NetGuard(dir, s) { now }
        assertEquals(1200.0, n2.debt, 0.0)
        assertEquals(0.0, n2.used, 0.0)
        assertTrue(calls > 0)
    }

    @Test
    fun dataSplitAndTally() {
        assertEquals(listOf("学习", "吃饭"), splitItems("学习／吃饭/ "))
        val t = tallyItems(listOf("学习/吃饭" to 3600.0, "学习" to 3600.0, "Study" to 60.0, "study" to 60.0))
        assertEquals(5400.0, t["学习"]!!, 1e-9)
        assertEquals(120.0, t["Study"]!!, 1e-9)
        val dm = DataStore(tmp(), { 3600.0 }, { "Sleeping" })
        val st = LocalDateTime.of(2026, 3, 1, 23, 30)
        dm.addStudySession(st, st.plusHours(1), 60.0)
        assertEquals(0.5, dm.study["2026-03-01"]!!, 1e-9)
        assertEquals(0.5, dm.study["2026-03-02"]!!, 1e-9)
    }

    @Test
    fun studyAcrossMidnights() {
        val dm = DataStore(tmp(), { 3600.0 }, { "Sleeping" })
        val start = LocalDateTime.of(2026, 12, 30, 23, 0)
        dm.addStudySession(start, start.plusHours(26), 780.0)
        assertEquals(mapOf("2026-12-30" to 0.5, "2026-12-31" to 12.0, "2027-01-01" to 0.5), dm.study)
        dm.addStudySession(start, start.minusDays(1), 30.0)
        assertEquals(1.0, dm.study.getValue("2026-12-30"), 1e-9)

        dm.study.clear()
        val leap = LocalDateTime.of(2028, 2, 28, 23, 0)
        dm.addStudySession(leap, leap.plusHours(25), 1500.0)
        dm.addStudySession(leap, leap.plusDays(3), 0.0)
        assertEquals(mapOf("2028-02-28" to 1.0, "2028-02-29" to 24.0), dm.study)
    }

    /** 睡眠是单独的一种时间 (MECHANICS 23): 日历的四种时间, 睡眠期间的小时自动记成"睡眠", 默认内容跟随语言并合并. */
    @Test
    fun sleepKindAndAutoText() {
        val dm = DataStore(tmp(), { 3600.0 }, { "Distracted" })
        val day = LocalDate.now().minusDays(2)          // 专注记录只留最近 7 天: 用最近的日期, 别被时间淘汰
        fun at(h: Int, m: Int = 0) = day.atTime(h, m)
        dm.addFocusSession("sleep", at(0), at(7, 30))
        dm.addFocusSession("study", at(9), at(11))
        dm.addFocusSession("break", at(11), at(11, 30))
        val k = dm.dayKinds(day, null, at(12))
        assertEquals(7.5 * 3600, k["sleep"]!!, 1.0)
        assertEquals(2 * 3600.0, k["study"]!!, 1.0)
        assertEquals(1800.0, k["break"]!!, 1.0)
        assertEquals(2 * 3600.0, k["idle"]!!, 1.0)
        // 睡眠不算进专注计时条形图
        assertEquals(0.0, dm.focusHours(day, null)[3].let { it.first + it.second }, 1e-9)
        assertEquals("睡眠", dm.autoTextFor(at(3)))
        assertEquals("分心", dm.autoTextFor(at(8)))
        // 旧记录里的英文默认名统一规范为中文, 同一项合并
        dm.hourDays[day.toString()] = hashMapOf("1" to "Sleeping", "2" to "Sleeping/学习", "3" to "Distracted", "4" to "读书")
        assertTrue(dm.localizeAutoTexts())
        assertEquals(mapOf("1" to "睡眠", "2" to "睡眠/学习", "3" to "分心", "4" to "读书"), dm.hourDays[day.toString()])
        val t = tallyItems(listOf("睡眠" to 3600.0, "Sleeping" to 3600.0, "分心/Sleeping" to 3600.0))
        assertEquals(9000.0, t["睡眠"]!!, 1e-9)
        assertEquals(1800.0, t["分心"]!!, 1e-9)
    }

    @Test
    fun dnsPackets() {
        // 一个 IPv4 UDP DNS 查询: example.com A
        val q = byteArrayOf(0x12, 0x34, 0x01, 0x00, 0, 1, 0, 0, 0, 0, 0, 0,
            7, 'e'.code.toByte(), 'x'.code.toByte(), 'a'.code.toByte(), 'm'.code.toByte(), 'p'.code.toByte(),
            'l'.code.toByte(), 'e'.code.toByte(), 3, 'c'.code.toByte(), 'o'.code.toByte(), 'm'.code.toByte(), 0, 0, 1, 0, 1)
        assertEquals("example.com", Dns.qname(q))
        val pkt = UdpQuery.ipv4(byteArrayOf(10, 111, 222.toByte(), 1), byteArrayOf(10, 111, 222.toByte(), 2), 40000, 53, q)
        val p = Packets.parseUdp(pkt, pkt.size)!!
        assertEquals(53, p.dstPort)
        assertEquals("example.com", Dns.qname(p.payload))
        val nx = Dns.nxdomain(p.payload)!!
        assertEquals(0x81.toByte(), nx[2])
        assertEquals(0x83.toByte(), nx[3])
        val reply = Packets.buildReply(p, nx)
        val back = Packets.parseUdp(reply, reply.size)!!
        assertEquals(40000, back.dstPort)
        assertEquals(53, back.srcPort)
        assertTrue(back.payload.contentEquals(nx))
        // IPv4 首部校验和: 对整个首部求和应为 0xffff
        var sum = 0L
        for (i in 0 until 20 step 2) sum += ((reply[i].toInt() and 0xff) shl 8 or (reply[i + 1].toInt() and 0xff)).toLong()
        while (sum ushr 16 != 0L) sum = (sum and 0xffff) + (sum ushr 16)
        assertEquals(0xffff, sum.toInt())
    }

    private object NoHost : Host {
        var fg: String? = null
        val locks = mutableListOf<String>()
        var unlocks = 0
        var alarms = 0
        val toasts = mutableListOf<Toast>()
        override fun lockApp(pkg: String, why: String) { locks.add("$pkg:$why") }
        override fun unlockApp() { unlocks++ }
        override fun lockExempt(pkg: String, whitelist: Boolean) = pkg == "com.android.settings"
        override fun toast(t: Toast) { toasts.add(t) }
        override fun playAlarm() { alarms++ }
        override fun noticesChanged() {}
        override fun changed() {}
        override fun applyNet(force: Boolean) {}
        override fun playChime(done: () -> Unit) = done()
        override fun hourPrompt(slot: LocalDateTime, silent: Boolean) {}
        override fun foregroundApp(): String? = fg
        override fun openPage(page: String) {}
        override fun scheduleWake(seconds: Double) {}
    }

    /** VPN 只看网站名单; 不管名单怎么写, OIT 自己连其他设备的局域网通道都在 (MECHANICS 14.2, 15). */
    @Test
    fun vpnPlanUsesOnlySiteLists() {
        val core = Core(tmp(), NoHost) { 0.0 }       // 第一次打开: 配置期内, 改动立即生效
        fun lanOpen(p: VpnPlan) = when (p) {
            is VpnPlan.Dns -> true                               // 只接管 DNS: 局域网直连
            is VpnPlan.BlockAll -> p.keepLan
            VpnPlan.None -> true
        }
        core.rules.add(RuleKeys.BLACK_APPS, "tv.danmaku.bili")
        assertEquals(VpnPlan.Dns(false, 0), core.vpnPlan())         // 应用黑名单不进 VPN, 只锁定
        core.rules.add(RuleKeys.BLACK_DOMAINS, "bilibili.com")
        assertTrue(core.vpnPlan() is VpnPlan.Dns && (core.vpnPlan() as VpnPlan.Dns).filter)
        core.stageSetting("FILTER_MODE", RuleKeys.WHITELIST)
        core.rules.add(RuleKeys.WHITE_APPS, "com.code")
        assertEquals(VpnPlan.BlockAll(keepLan = true), core.vpnPlan())   // 网站白名单为空: 应用白名单也不放行
        core.rules.add(RuleKeys.WHITE_DOMAINS, "school.edu.cn")
        assertTrue(core.vpnPlan() is VpnPlan.Dns && lanOpen(core.vpnPlan()))
        // 代理-全屏蔽 (Proxy block-all): 接管 DNS, 全部拦截, 局域网照样能连
        core.stageSetting("NET_MODE", "adapter")
        assertEquals(VpnPlan.Dns(true, 0, blockAll = true), core.vpnPlan())
        assertTrue(lanOpen(core.vpnPlan()))
    }

    /** 合约的无言为真: VPN 计划里带上要屏蔽网络的社交应用; 词条失效或合约结束后去掉 (MECHANICS 18.6). */
    @Test
    fun vpnPlanBlocksSocialAppsForSilent() {
        val core = Core(tmp(), NoHost) { 0.0 }
        fun ban() = (core.vpnPlan() as VpnPlan.Dns).blockApps
        assertTrue(ban().isEmpty())
        core.contract.start(listOf("silent"), "dev")
        assertEquals(Contract.SOCIAL_APPS, ban())
        core.rules.add(RuleKeys.BLACK_DOMAINS, "bilibili.com")
        assertTrue((core.vpnPlan() as VpnPlan.Dns).filter)
        assertEquals(Contract.SOCIAL_APPS, ban())
        // 网站白名单为空: 本来就全部断网, 不另外处理
        core.stageSetting("FILTER_MODE", RuleKeys.WHITELIST)
        assertEquals(VpnPlan.BlockAll(keepLan = true), core.vpnPlan())
        core.stageSetting("FILTER_MODE", RuleKeys.BLACKLIST)
        core.stageSetting("NET_MODE", "adapter")
        assertEquals(Contract.SOCIAL_APPS, ban())
        // 违反一次降成 1 级: 照样屏蔽; 再违反失效: 不再屏蔽
        core.contract.violate("silent")
        assertEquals(Contract.SOCIAL_APPS, ban())
        core.contract.violate("silent")
        assertTrue(ban().isEmpty())
        core.endContract("abandoned")
        core.contract.start(listOf("silent", "music"), "dev")
        assertEquals(Contract.SOCIAL_APPS + Contract.MUSIC_APPS, ban())     // 乐理之灾也禁止联网
        // 点击解除网络禁令: 扣词条等级那么多目标生命值, 这一类的网络放开
        val life = core.contract.life
        core.liftNetBan("silent")
        assertEquals(life - 2, core.contract.life)
        assertEquals(Contract.MUSIC_APPS, ban())
        core.endContract("abandoned")
        assertTrue(ban().isEmpty())
        // 四个一起: 互联网娱乐的败退凑齐; 解除一个后组合失效, 开始时给的不收回
        core.contract.start(listOf("music", "silent", "game", "video"), "dev")
        assertEquals(Contract.MUSIC_APPS + Contract.SOCIAL_APPS + Contract.GAME_APPS + Contract.VIDEO_APPS, ban())
        // 这一类的网站也封锁 (联网中也一样)
        val sites = (core.vpnPlan() as VpnPlan.Dns).blockDomains
        assertTrue("bilibili.com" in sites && "zhihu.com" in sites && "steampowered.com" in sites && "music.163.com" in sites)
        assertEquals(1, core.contract.liftCost("game"))
        assertEquals(false to 1, core.contract.liftBan("game"))
        assertFalse("steampowered.com" in (core.vpnPlan() as VpnPlan.Dns).blockDomains)
        assertEquals("void", core.contract.combos().first { it.first.id == "nofun" }.second)
        assertFalse(core.contract.echo("game"))
        assertEquals(false to 0, core.contract.liftBan("game"))
        core.endContract("abandoned")
    }

    /** 外出的日子只能用总额度 (每日额度 + 借到的 + 合约奖励) 的 20% (MECHANICS 21.4). */
    @Test
    fun outingUsesTwentyPercentOfTotal() {
        val core = Core(tmp(), NoHost) { 0.0 }
        val n = core.net
        val base = n.limit
        n.bonus = 1800.0; n.gift = 600.0; n.used = 300.0; n.debt = 0.0
        n.quotaFactor = { 0.2 }
        assertEquals(base, n.limit, 1e-6)                          // 每日额度本身不打折
        assertEquals(base + 2400.0, n.fullTotal, 1e-6)
        assertEquals((base + 2400.0) * 0.2, n.todayTotal, 1e-6)
        assertEquals((base + 2400.0) * 0.2 - 300.0, n.remaining, 1e-6)
        n.used = 1e6
        assertEquals(0.0, n.remaining, 0.0)                        // 外出前已经用掉的照常算
        n.quotaFactor = { 1.0 }
        assertEquals(base + 2400.0, n.todayTotal, 1e-6)
    }

    /** 联网冷静期口令独立切换张力显示，原有设置、文件和开发者模式不变。 */
    @Test
    fun tensionDisplayToggle() {
        val dir = tmp()
        val core = Core(dir, NoHost) { 0.0 }
        core.endSetupPeriod()
        core.stageSetting("COOLDOWN", 120.0)
        val before = core.settings.effective.toMap() to core.settings.pending.toMap()
        val file = File(dir, "app_settings.json")
        val beforeFile = file.readText()
        val dev = core.settings.devMode
        assertFalse(core.settings.showTension)
        core.followsMother = { true }
        val code = DEV_TOGGLE_CODE * Schema.BY_KEY.getValue("COOLDOWN").scale
        assertEquals(StageResult.NOCHANGE to "", core.stageSetting("COOLDOWN", code))
        assertTrue(core.settings.showTension)
        assertEquals(dev, core.settings.devMode)
        assertEquals(before, core.settings.effective.toMap() to core.settings.pending.toMap())
        assertEquals(beforeFile, file.readText())
        assertFalse(Settings(file).showTension)
        val name = core.comm.importPersona("张力显示.txt", "你是张力显示.".byteInputStream())
        core.comm.set(persona = name, splitSend = false)
        val owner = Comm.pidOf(name)
        val ms = System.currentTimeMillis()
        core.comm.applyDoc(mapOf("interaction:$owner" to CommInteraction(tension = 95.126, decayAt = ms, ts = ms).json().put("clear", 0)))
        assertEquals("", core.comm.tensionDisplay(false))
        assertEquals("Tension: 95.13 | Valence: 0", core.comm.tensionDisplay(core.settings.showTension))
        val other = core.comm.importPersona("另一个.txt", "你是另一个.".byteInputStream())
        core.comm.set(persona = other)
        assertEquals("Tension: 0 | Valence: 0", core.comm.tensionDisplay(true))
        core.comm.set(persona = name)
        assertEquals("Tension: 95.13 | Valence: 0", core.comm.tensionDisplay(true))
        assertEquals(StageResult.NOCHANGE to "", core.stageSetting("COOLDOWN", code))
        assertFalse(core.settings.showTension)
        assertEquals("", core.comm.tensionDisplay(core.settings.showTension))
        assertEquals(StageResult.INVALID, core.stageSetting("COOLDOWN", code - 60).first)
        core.comm.flush()
    }

    /** 复查间隔口令保存相互拉起开关，不修改原间隔或已有排队项。 */
    @Test
    fun restartToggle() {
        val core = Core(tmp(), NoHost) { 0.0 }
        core.endSetupPeriod()
        core.stageSetting("ENFORCE_EVERY", 120.0)
        val before = core.settings.num("ENFORCE_EVERY") to core.settings.pending.toMap()
        assertTrue(core.settings.bool("SYNC_RESTART_ENABLED"))
        assertEquals(StageResult.NOCHANGE to "", core.stageSetting("ENFORCE_EVERY", core.settings.fromUiNumber("ENFORCE_EVERY", "325799")))
        assertFalse(core.settings.bool("SYNC_RESTART_ENABLED"))
        assertEquals(before, core.settings.num("ENFORCE_EVERY") to core.settings.pending.toMap())
        val restored = Settings(File(core.dir, "app_settings.json"))
        assertFalse(restored.bool("SYNC_RESTART_ENABLED"))
        assertEquals(StageResult.NOCHANGE to "", restored.stage("ENFORCE_EVERY", 325799.0))
        assertTrue(restored.bool("SYNC_RESTART_ENABLED"))
        assertEquals(StageResult.INVALID, restored.stage("ENFORCE_EVERY", 325798.0).first)
        assertTrue(Schema.pageSpecs("net").let { it.first + it.second }.none { it.key == "SYNC_RESTART_ENABLED" })
    }

    /** 每日联网额度口令独立切换开发者模式。 */
    @Test
    fun devToggle() {
        val core = Core(tmp(), NoHost) { 0.0 }
        core.endSetupPeriod()
        val code = DEV_TOGGLE_CODE * 60.0
        assertEquals(StageResult.NOCHANGE to "", core.stageSetting("DAILY_LIMIT", code))
        assertTrue(core.settings.devMode)
        assertTrue(core.settings.pending.isEmpty())
        assertEquals(VpnPlan.None, core.vpnPlan())                // 开发者模式: 不断网
        core.hasPeers = { true }
        assertEquals(VpnPlan.Dns(false, 0), core.vpnPlan())       // 绑定了设备: 留一个全部放行的 VPN, 免得被冻结
        core.hasPeers = { false }
        assertEquals("", core.settings.waitTag("DAILY_LIMIT"))
        assertEquals(StageResult.NOCHANGE, core.stageSetting("DAILY_LIMIT", code).first)
        assertFalse(core.settings.devMode)
        assertEquals(7200.0, core.settings.num("DAILY_LIMIT"), 0.0)
        assertEquals(StageResult.NOCHANGE, core.stageSetting("COOLDOWN", code).first)
        assertTrue(core.settings.showTension)
        core.stageSetting("COOLDOWN", code)
        assertFalse(core.settings.showTension)
        // 子端跟着母端, 自己不能开关
        core.followsMother = { true }
        core.stageSetting("DAILY_LIMIT", code)
        assertFalse(core.settings.devMode)
        // 母端断开 2 分钟后, 子端的开发者模式自动关掉
        core.followsMother = { false }
        core.stageSetting("DAILY_LIMIT", code)
        assertTrue(core.settings.devMode)
        core.followsMother = { true }
        core.motherFresh = { false }
        core.tick()
        assertFalse(core.settings.devMode)
    }

    /** 开发者模式照常消耗联网额度, 但只消耗不限制: 没有每天的上限, 额度用完了也不会结束, 也不会阻止开启. */
    @Test
    fun devModeOnlyConsumes() {
        val core = Core(tmp(), NoHost) { 0.0 }
        core.endSetupPeriod()
        val code = DEV_TOGGLE_CODE * 60.0
        val usedBefore = core.net.used
        core.stageSetting("DAILY_LIMIT", code)
        assertTrue(core.settings.devMode)
        repeat(10) { assertEquals(null, core.net.tick(10.0)) }
        assertEquals(usedBefore + 100.0, core.net.used, 1e-6)           // 照常扣额度
        assertTrue(core.net.usage.any { it.optString("reason") == "开发者模式" })
        repeat(400) { assertEquals(null, core.net.tick(10.0)) }         // 超过 1 小时也照样开着
        assertTrue(core.settings.devMode)
        core.net.used = core.net.todayTotal                              // 额度用完了
        repeat(5) { assertEquals(null, core.net.tick(10.0)) }
        assertEquals(0.0, core.net.remaining, 0.0)
        assertTrue(core.net.used > core.net.todayTotal)                  // 用光以后继续消耗
        assertTrue(core.settings.devMode)                                // 不会结束
        core.stageSetting("DAILY_LIMIT", code)
        assertFalse(core.settings.devMode)
        core.stageSetting("DAILY_LIMIT", code)                          // 额度没了照样能开
        assertTrue(core.settings.devMode)
    }

    /** 绑定了其他设备, 共享的专注中 OIT 被关掉: 重开时关掉的这段记为空闲, 专注终止, 总统计里空闲压过专注 (MECHANICS 8.2). */
    @Test
    fun closedDuringSharedFocus() {
        val dir = tmp()
        var clock = 1000.0
        val a = Core(dir, NoHost) { clock }
        a.myId = { "A" }
        a.timer.onAction()                                       // 开始专注
        val start = a.timer.liveState().getString("start")
        // 模拟: 20 分钟前最后一次写进文件, 之后 OIT 被关掉了
        val f = File(dir, "timer_state.json")
        val st = JSONObject(f.readText())
        val s0 = LocalDateTime.now().minusMinutes(30).withNano(0)
        val alive = s0.plusMinutes(10)
        st.getJSONObject("focus").put("start", s0.toString()).put("alive", alive.toString())
        f.writeText(st.toString())
        clock = 5000.0
        val b = Core(dir, NoHost) { clock }
        b.myId = { "A" }
        b.hasPeers = { true }
        b.syncedSince = { false }
        b.start()
        assertEquals(TState.RUNNING, b.timer.state)              // 先照常恢复, 等第一次同步
        assertTrue(b.dm.focus.any { it.kind == "idle" && it.focus == s0.format(Fmt.TS) })
        b.timer.check()
        assertEquals(TState.RUNNING, b.timer.state)              // 60 秒内还在等同步
        clock += 61.0
        b.timer.check()
        assertEquals(TState.IDLE, b.timer.state)                 // 没有设备结束它: 本机终止
        val study = b.dm.focus.filter { it.kind == "study" }
        assertEquals(1, study.size)
        assertEquals(alive, study[0].end)                        // 专注记到被关掉的时刻为止
        assertTrue(start.isNotEmpty())
        // 别的设备记了整段专注: 总统计里被关掉的那段算空闲
        b.dm.addFocusSession("study", s0, LocalDateTime.now())
        val total = listOf(LocalDate.now().minusDays(1), LocalDate.now())
            .sumOf { d -> b.dm.focusHours(d, null).sumOf { it.first } }
        // 本机那段 10 分钟 + 别的设备那段去掉空闲后剩下的 10 分钟 (不去掉的话是 40 分钟)
        assertEquals(20 * 60.0, total, 5.0)
    }

    /** 联网状态随设备同步, 同一次联网只由发起的设备扣额度; 关掉再打开时接着用 (MECHANICS 2.8). */
    @Test
    fun netStateSharedAndKept() {
        var now = 1_000_000L
        fun guard(dir: File, me: String) = NetGuard(dir, Settings(File(dir, "s.json"))) { now }.also {
            it.myId = { me }
            it.chargeOk = { owner -> owner == me }
        }
        val a = guard(tmp(), "A")
        val b = guard(tmp(), "B")
        assertNull(a.request(10, "查资料"))
        assertNull(b.adopt(a.live()))
        assertEquals("pending", b.mode)
        assertEquals(a.live().toString(), b.live().toString())
        now += 301_000
        assertEquals("started", a.tick(1.0)); assertEquals("started", b.tick(1.0))
        assertEquals(a.liveId, b.liveId)
        a.tick(20.0); b.tick(20.0)
        assertTrue(a.used > 19 && b.used == 0.0)                 // 只由发起的设备扣额度
        b.endEarly()
        assertEquals("ended", a.adopt(b.live()))
        assertFalse(a.online)
        // 关掉再打开: 文件里的联网状态
        val dir = tmp()
        val c = guard(dir, "C")
        assertNull(c.request(10, "x", quick = true))
        assertEquals("started", c.tick(0.0))
        c.save()
        now += 60_000
        val d = guard(dir, "C")
        assertTrue(d.online)
        assertEquals(540.0, d.grantLeft, 2.0)
    }

    /** 非手动结束的专注 (MECHANICS 6.8): 接着手动开始专注 → 它留下的休息时间先折算一次; 开始休息 → 不折算. */
    @Test
    fun autoEndedFocusRestSettlesOnNextFocus() {
        fun autoEnded(): Core {
            var clock = 1000.0
            val core = Core(tmp(), NoHost) { clock }
            core.endSetupPeriod()
            core.timer.onAction()                                // 开始专注
            clock += Cfg.FOCUS_CHECK_EVERY + Cfg.FOCUS_CHECK_GRACE + 5
            core.timer.check()                                   // 没回应"还在吗": 自动结束
            return core
        }
        val a = autoEnded()
        assertEquals(TState.IDLE, a.timer.state)
        val carry = a.timer.breakCarry
        assertTrue(carry > 0 && a.timer.autoRest == carry)
        a.timer.onAction()                                       // 立即开始专注: 先折算
        assertEquals(TState.RUNNING, a.timer.state)
        assertEquals(Math.round(carry * 0.7).toInt(), a.timer.breakCarry)
        assertEquals(0, a.timer.autoRest)

        val b = autoEnded()
        val carryB = b.timer.breakCarry
        b.timer.onBreakButton()                                  // 开始休息: 不立即折算, 整段用进这次休息
        assertEquals(TState.ON_BREAK, b.timer.state)
        assertEquals(0, b.timer.autoRest)
        assertEquals(carryB.toDouble(), b.timer.countdown, 1.0)
    }

    /** 有设备离线时: 专注照常, 休息照常算, 但离线的那段记为空闲, 不计入学习时长 (MECHANICS 8.4). */
    @Test
    fun offlineStretchIsIdle() {
        var clock = 1000.0
        val core = Core(tmp(), NoHost) { clock }
        core.endSetupPeriod()
        core.offlineSpans = { a, _ -> listOf(a to a + 20 * 60_000L) }   // 测试里墙上时间不走: 直接给 20 分钟离线
        core.timer.onAction()
        clock += 3600.0
        core.timer.onAction()                                    // 专注 60 分钟, 结束后进入休息
        assertEquals(TState.ON_BREAK, core.timer.state)
        assertEquals(40.0 / 60, core.dm.todayHours() + core.dm.yesterdayHours(), 0.02)   // 只计 40 分钟
        assertTrue(core.timer.countdown > 15 * 60)               // 休息照常按 60 分钟算 (约 16 分钟)
        assertTrue(core.dm.focus.any { it.kind == "idle" })
    }

    /** 下载安装包走 GitHub API 的附件地址 (不经过 github.com), 带着大小和 SHA-256 核对 (MECHANICS 16). */
    @Test
    fun updateSourceUsesApiAssetUrl() {
        val U = com.obliphur.oit.service.Updater
        val rel = JSONObject().put("zipball_url", "https://api.github.com/repos/x/y/zipball/1.0.9").put("assets", org.json.JSONArray()
            .put(JSONObject().put("name", "OIT.apk").put("url", "https://api.github.com/repos/x/y/releases/assets/7")
                .put("browser_download_url", "https://github.com/x/y/releases/download/1.0.9/OIT.apk")
                .put("size", 5).put("digest", "sha256:ABCD")))
        assertEquals(com.obliphur.oit.service.Updater.Companion.Source("https://api.github.com/repos/x/y/releases/assets/7", U.ACCEPT_FILE, 5, "abcd"), U.pickApk(rel))
        assertEquals(com.obliphur.oit.service.Updater.Companion.Source("https://api.github.com/repos/x/y/zipball/1.0.9", U.ACCEPT_JSON, -1, null), U.pickWindows(rel))
        assertNull(U.pickApk(JSONObject()))
    }

    /** 分段下载 (MECHANICS 16): 多条连接各取一段, 前几个请求中途断开也能下完; 服务器不回 206 就报错 (由调用方退回一条连接). */
    @Test
    fun updateRangedDownload() {
        val U = com.obliphur.oit.service.Updater
        assertEquals(listOf(0L..3L, 4L..7L, 8L..9L), U.planSegments(10, 4))
        assertEquals(listOf(0L..3L, 4L..7L), U.planSegments(8, 4))
        assertEquals(15669254L, U.rangeTotal("bytes 0-0/15669254"))
        assertNull(U.rangeTotal("bytes */5"))
        assertNull(U.rangeTotal(null))

        val blob = ByteArray(3 * U.SEGMENT.toInt() + 12345) { (it * 31 + it / 7).toByte() }
        val drops = java.util.concurrent.atomic.AtomicInteger(3)           // 前 3 个请求发一半就断开
        val clients = java.util.concurrent.ConcurrentHashMap.newKeySet<Int>()
        // 最小的 HTTP 服务器 (Android 的单元测试没有 com.sun.net.httpserver): /range 支持 Range, /plain 不支持
        val srv = java.net.ServerSocket(0, 50, java.net.InetAddress.getByName("127.0.0.1"))
        Thread {
            while (!srv.isClosed) {
                val sock = try { srv.accept() } catch (e: java.io.IOException) { break }
                Thread {
                    try {
                        sock.use {
                            clients.add(it.port)
                            val rd = it.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                            val path = rd.readLine().split(" ")[1]
                            var range = ""
                            while (true) {
                                val l = rd.readLine()
                                if (l.isNullOrEmpty()) break
                                if (l.startsWith("Range:", ignoreCase = true)) range = l.substring(6).trim()
                            }
                            val out = it.getOutputStream()
                            val m = Regex("bytes=(\\d+)-(\\d+)").matchEntire(range)
                            if (path == "/plain" || m == null) {
                                out.write("HTTP/1.1 200 OK\r\nContent-Length: ${blob.size}\r\nConnection: close\r\n\r\n".toByteArray())
                                out.write(blob)
                            } else {
                                val a = m.groupValues[1].toInt()
                                val b = m.groupValues[2].toInt()
                                out.write(("HTTP/1.1 206 Partial Content\r\nContent-Range: bytes $a-$b/${blob.size}\r\n" +
                                    "Content-Length: ${b - a + 1}\r\nConnection: close\r\n\r\n").toByteArray())
                                if (drops.getAndDecrement() > 0) out.write(blob, a, (b - a) / 2) else out.write(blob, a, b - a + 1)
                            }
                            out.flush()
                        }
                    } catch (e: java.io.IOException) {
                        // 客户端先断了
                    }
                }.apply { isDaemon = true; start() }
            }
        }.apply { isDaemon = true; start() }
        try {
            val port = srv.localPort
            val conn = { u: java.net.URL -> u.openConnection() as java.net.HttpURLConnection }
            var last = 0L
            val part = File(tmp(), "big.part")
            U.fetchRanges("http://127.0.0.1:$port/range", blob.size.toLong(), part, 4, U.SEGMENT, 5000, mapOf("Accept" to "x"), conn, { false }) { n, _ -> last = n }
            assertTrue("内容不对", blob.contentEquals(part.readBytes()))
            assertEquals(blob.size.toLong(), last)
            assertTrue("只用了一条连接", clients.size >= 2)
            val bad = File(tmp(), "plain.part")
            try {
                U.fetchRanges("http://127.0.0.1:$port/plain", blob.size.toLong(), bad, 2, U.SEGMENT, 5000, emptyMap(), conn, { false }) { _, _ -> }
                throw AssertionError("server without Range accepted")
            } catch (e: IllegalStateException) {
                assertTrue(e.message!!.startsWith("HTTP 200"))
            }
        } finally {
            srv.close()
        }
    }

    /** 应用名单: 前台应用不能用就锁定, 离开后撤掉 (MECHANICS 14.6). */
    @Test
    fun appLock() {
        NoHost.locks.clear(); NoHost.unlocks = 0; NoHost.fg = null
        val core = Core(tmp(), NoHost) { 0.0 }
        core.rules.add(RuleKeys.BLACK_APPS, "tv.danmaku.bili")
        core.stageSetting("NET_MODE", "proxy")
        NoHost.fg = "tv.danmaku.bili"
        core.tick()
        assertEquals(listOf("tv.danmaku.bili:blacklist-app"), NoHost.locks)
        assertEquals("tv.danmaku.bili", core.lockedApp)
        NoHost.fg = ""                                           // 回到桌面
        core.tick()
        assertEquals(null, core.lockedApp)
        assertEquals(1, NoHost.unlocks)
        // 白名单模式: 不在应用白名单里的锁定, 永远不锁的除外; 联网中不锁
        core.stageSetting("FILTER_MODE", RuleKeys.WHITELIST)
        core.rules.add(RuleKeys.WHITE_APPS, "com.code")
        NoHost.locks.clear()
        for (a in listOf("com.code", "com.android.settings", "OIT")) { NoHost.fg = a; core.tick() }
        assertTrue(NoHost.locks.isEmpty())
        NoHost.fg = "com.game"
        core.tick()
        assertEquals(listOf("com.game:not-whitelisted"), NoHost.locks)
        // 全屏蔽时应用名单照样起作用 (只剩应用名单)
        core.stageSetting("NET_MODE", "adapter")
        core.tick()
        assertEquals("com.game", core.lockedApp)
        NoHost.fg = "com.code"
        core.tick()
        assertEquals(null, core.lockedApp)
    }

    /** 计时器此刻的状态在设备之间切换: 照着切换, 只有操作的那台记录 (MECHANICS 15.2). */
    @Test
    fun sharedTimerState() {
        var clock = 1000.0
        val a = Core(tmp(), NoHost) { clock }
        val b = Core(tmp(), NoHost) { clock }
        a.myId = { "A" }; b.myId = { "B" }
        a.timer.onAction()                                       // A 开始专注
        val la = a.timer.liveState()
        assertEquals("running", la.getString("state"))
        assertEquals("A", la.getString("owner"))
        b.timer.adopt(la)
        assertEquals(TState.RUNNING, b.timer.state)
        assertEquals(canon(la), canon(b.timer.liveState()))         // 照着切换后两边一模一样, 不会来回覆盖
        clock += 1800.0
        b.timer.onAction()                                       // 在 B 上结束专注: B 记学习时长, 进入休息
        assertTrue(b.dm.todayHours() > 0.49)
        val lb = b.timer.liveState()
        assertEquals("break", lb.getString("state"))
        assertEquals("B", lb.getString("owner"))
        a.timer.adopt(lb)
        assertEquals(TState.ON_BREAK, a.timer.state)
        assertEquals(0.0, a.dm.todayHours(), 0.0)               // A 不重复记
        assertEquals(canon(lb), canon(a.timer.liveState()))
        assertEquals(b.timer.countdown, a.timer.countdown, 2.0)
        a.timer.onBreakButton()                                  // 在 A 上暂停休息
        b.timer.adopt(a.timer.liveState())
        assertEquals(TState.IDLE, b.timer.state)
        // "还在吗": 别的设备是主人且在线时, 本机不自动结束
        b.timer.onAction()
        a.timer.adopt(b.timer.liveState())
        a.peerFresh = { it == "B" }
        clock += Cfg.FOCUS_CHECK_EVERY + Cfg.FOCUS_CHECK_GRACE + 10
        a.timer.check()
        assertEquals(TState.RUNNING, a.timer.state)
        b.timer.check()
        assertEquals(TState.IDLE, b.timer.state)                // 主人自己自动结束
    }

    private fun canon(o: org.json.JSONObject) = com.obliphur.oit.sync.SyncService.canon(o)

    /** 应用时间线与多台设备合并 (和桌面版 data_manager 的例子一样). */
    @Test
    fun windowTimeline() {
        val dm = DataStore(tmp(), { 3600.0 }, { "Sleeping" })
        val t = LocalDateTime.of(2026, 10, 17, 9, 0, 5)
        for (i in 0 until 12) dm.noteRun("chrome", t.withMinute(i * 10 / 60).withSecond(5 + (i * 10) % 60))
        dm.noteRun("code", LocalDateTime.of(2026, 10, 17, 9, 1, 58))
        dm.noteRun("code", LocalDateTime.of(2026, 10, 17, 9, 2, 10))
        assertEquals(listOf(Triple(540, 541, "chrome"), Triple(541, 543, "code")),
            dm.windowRuns["2026-10-17"]!!.map { Triple(it.s, it.e, it.app) })
        val mother = WindowSource(emptyMap(), mapOf("2026-10-17" to listOf(WinRun(540, 600, "chrome"), WinRun(600, 610, ""))))
        val phone = WindowSource(mapOf("2026-09-30" to mapOf("x" to 5.0)), mapOf("2026-10-17" to listOf(WinRun(590, 620, "tv.danmaku.bili"))))
        assertEquals(mapOf("chrome" to 3600.0, "tv.danmaku.bili" to 1200.0), combineWindow(listOf(mother, phone), "2026-10"))
        assertEquals(mapOf("x" to 5.0), combineWindow(listOf(mother, phone), "2026-09"))
        assertEquals(1800.0, combineWindow(listOf(phone, mother), "2026-10")["tv.danmaku.bili"]!!, 0.0)
    }

    /** 违规记录: 只留最近 15 条, 新的在前; 换一个 Core 也能读回来 (MECHANICS 8.1). */
    @Test
    fun violationRecords() {
        val dir = tmp()
        val core = Core(dir, NoHost) { 0.0 }
        for (i in 0 until 20) core.addViolation("⚠ 违反合约: 第 $i 次")
        val rows = core.recentViolations()
        assertEquals(Cfg.VIOLATION_KEEP, rows.size)
        assertEquals(Cfg.VIOLATION_KEEP, 15)
        assertTrue(rows.first().second.contains("第 19 次"))
        assertTrue(rows.last().second.contains("第 5 次"))
        val again = Core(dir, NoHost) { 0.0 }
        assertEquals(rows, again.recentViolations())
        again.addViolation("   ")                                   // 空文字不算
        assertEquals(Cfg.VIOLATION_KEEP, again.recentViolations().size)
    }

    @Test
    fun updateVersionRules() {
        // 和桌面版 updater.py 的自检同样的例子
        val U = com.obliphur.oit.service.Updater
        assertEquals(listOf(1, 0, 0), U.parseVersion("1"))
        assertEquals(listOf(1, 2, 0), U.parseVersion("v1.2"))
        assertEquals(null, U.parseVersion("Python"))
        assertEquals(listOf(1, 0, 0), U.releaseVersion(org.json.JSONObject().put("tag_name", "1").put("name", "1.0.0")))
        assertEquals(listOf(2, 1, 0), U.releaseVersion(org.json.JSONObject().put("tag_name", "v2.1").put("name", "Spring update")))
        assertTrue(U.newer(listOf(1, 1, 0), listOf(1, 0, 9)))
        assertFalse(U.newer(listOf(1, 1, 0), listOf(1, 1, 0)))
        val rel = org.json.JSONObject().put("assets", org.json.JSONArray()
            .put(org.json.JSONObject().put("name", "OIT-windows.zip").put("browser_download_url", "w"))
            .put(org.json.JSONObject().put("name", "OIT-android-release.apk").put("browser_download_url", "a")))
        assertEquals("a", U.pickApk(rel)?.url)
        assertEquals(null, U.pickApk(org.json.JSONObject().put("assets", org.json.JSONArray())))
    }
}

/** 测试用: 拼一个 IPv4 UDP 包. */
object UdpQuery {
    fun ipv4(src: ByteArray, dst: ByteArray, sport: Int, dport: Int, payload: ByteArray): ByteArray {
        val out = ByteArray(28 + payload.size)
        out[0] = 0x45
        out[2] = (out.size ushr 8).toByte(); out[3] = out.size.toByte()
        out[8] = 64; out[9] = 17
        System.arraycopy(src, 0, out, 12, 4)
        System.arraycopy(dst, 0, out, 16, 4)
        out[20] = (sport ushr 8).toByte(); out[21] = sport.toByte()
        out[22] = (dport ushr 8).toByte(); out[23] = dport.toByte()
        val ul = 8 + payload.size
        out[24] = (ul ushr 8).toByte(); out[25] = ul.toByte()
        System.arraycopy(payload, 0, out, 28, payload.size)
        return out
    }
}
