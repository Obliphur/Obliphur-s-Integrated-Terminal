package com.obliphur.oit.ui

import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import com.obliphur.oit.core.CourseMastery
import com.obliphur.oit.core.CourseProfile
import com.obliphur.oit.core.CourseProgressStore
import com.obliphur.oit.core.CourseTopic
import com.obliphur.oit.core.GaokaoTrack
import java.time.LocalDate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
internal fun SubjectProfile(store: CourseProgressStore, courseId: String, topics: List<CourseTopic>,
                            refresh: Int, today: String, onOpen: (CourseTopic) -> Unit) {
    var expanded by rememberSaveable(courseId) { mutableStateOf(false) }
    PlainButton(if (expanded) "收起跨章画像" else "查看跨章画像") { expanded = !expanded }
    if (!expanded) return
    val chapters by produceState<List<Pair<CourseTopic, CourseProfile.Chapter>>?>(null, courseId, refresh, today) {
        value = withContext(Dispatchers.IO) { store.courseProfiles(courseId, topics, LocalDate.parse(today)) }
    }
    val data = chapters
    OitCard {
        Heading("全科知识画像")
        if (data == null) {
            Dim("正在汇总…")
        } else {
            val measured = data.filter { (_, ch) -> ch.measured > 0 || ch.next?.action == CourseProfile.Action.RESUME }
            Dim("已有检验记录 " + data.sumOf { it.second.measured } + " 节 · 稳定掌握 " + data.sumOf { it.second.stable } + " 节")
            if (measured.isEmpty()) Dim("完成课时检验后，这里会按章节汇总。")
            measured.sortedBy { it.second.next?.action?.ordinal ?: Int.MAX_VALUE }.forEach { (topic, ch) ->
                PlainButton(topic.title) { onOpen(topic) }
                Dim("独立通过 " + ch.passed + "/" + ch.independent + " · 待复验 " + ch.due + " 节")
                ch.next?.let { Dim(it.action.label + " · " + it.lesson.title, color = LocalOit.current.accent) }
            }
        }
    }
}

@Composable
internal fun ChapterProfile(track: GaokaoTrack, current: String, busy: Boolean, day: String, onSelect: (String) -> Unit) {
    var expanded by rememberSaveable(track.moduleId) { mutableStateOf(false) }
    val ch = remember(track, day) { CourseProfile.chapter(track, LocalDate.parse(day)) }
    OitCard {
        Heading("本章知识画像 · 已检验 " + ch.measured + "/" + track.total + " 节")
        Dim("独立通过 " + ch.passed + "/" + ch.independent + " 项 · 稳定掌握 " + ch.stable + " 节 · 待复验 " + ch.due + " 节")
        ch.next?.let { next ->
            Dim("建议" + next.action.label + " · " + next.reason, color = LocalOit.current.accent)
            if (next.lesson.id != current) {
                AccentButton("定位第 " + next.lesson.index + " 节 · " + next.lesson.title, !busy) { onSelect(next.lesson.id) }
            }
        }
        PlainButton(if (expanded) "收起课时画像" else "查看各课时证据") { expanded = !expanded }
        if (expanded) ch.points.forEach { point ->
            val lesson = point.lesson
            PlainButton("第 " + lesson.index + " 节 · " + lesson.title, !busy && lesson.id != current) { onSelect(lesson.id) }
            Dim(CourseMastery.label(lesson.mastery) + " · " + point.action.label + " · " + point.reason)
            if (point.total > 0) {
                Dim("累计 " + point.total + " 项 · 独立通过 " + point.passed + "/" + point.independent +
                    " · 用提示 " + point.assisted + " 次 · 复验通过 " + point.reviews + " 次")
                val evidence = point.evidence
                if (evidence.optInt("sessions") > 0) {
                    Dim("已计时 " + evidence.optInt("sessions") + " 场 · 作答 " + evidence.optLong("answer_ms") / 1000 +
                        " 秒 · 等待 " + evidence.optLong("wait_ms") / 1000 + " 秒")
                }
                val points = evidence.optJSONObject("points")
                if (points != null) for (name in points.keys()) {
                    val counts = points.optJSONArray(name) ?: continue
                    Dim(name + " · " + counts.optInt(1) + "/" + counts.optInt(0))
                }
                if (point.lastDay.isNotBlank()) Dim("最近检验 " + point.lastDay +
                    if (point.lastIndependent.isNotBlank()) " · 最近独立通过 " + point.lastIndependent else "")
                if (point.trend.isNotBlank()) Dim("近期独立作答 · " + point.trend)
                if (point.recurring.isNotBlank()) Dim("重复错因 · " + point.recurring)
            }
        }
    }
}
