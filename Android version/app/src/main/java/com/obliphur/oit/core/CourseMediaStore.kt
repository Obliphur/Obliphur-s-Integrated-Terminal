package com.obliphur.oit.core

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.media.ExifInterface
import com.obliphur.oit.ai.Ai
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.ByteArrayInputStream
import java.io.File
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/**
 * 课程答题图片的内容寻址存储（CAS），对齐桌面 `course/attempt_media.py`。
 *
 * 目录布局：
 *   `<filesDir>/course_media/orig/<hh>/<sha256>.<ext>`
 *   `<filesDir>/course_media/thumb/<hh>/<sha256>.jpg`
 *   `<filesDir>/course_media/index.json`
 *   `<filesDir>/course_media/pending_push.json`
 */
class CourseMediaStore(private val baseDir: File) {
    val root: File = File(baseDir, "course_media")
    val origDir: File = File(root, "orig")
    val thumbDir: File = File(root, "thumb")
    private val indexFile: File = File(root, "index.json")
    private val pendingPushFile: File = File(root, "pending_push.json")

    private val storeKey: String = root.absoluteFile.normalize().path
    private val lock: ReentrantLock get() = locks.computeIfAbsent(storeKey) { ReentrantLock() }
    private var cachedIndex: JSONObject?
        get() = cachedIndexes[storeKey]
        set(value) {
            if (value == null) cachedIndexes.remove(storeKey) else cachedIndexes[storeKey] = value
        }

    private fun ensureDirs() {
        origDir.mkdirs()
        thumbDir.mkdirs()
    }

    private fun loadIndex(): JSONObject {
        cachedIndex?.let { return it }
        ensureDirs()
        val parsed = runCatching {
            if (indexFile.isFile) JSONObject(indexFile.readText()) else null
        }.getOrNull()
        val idx = JSONObject()
            .put("version", parsed?.optInt("version", 1) ?: 1)
            .put("items", parsed?.optJSONObject("items") ?: JSONObject())
        cachedIndex = idx
        return idx
    }

    private fun saveIndex(idx: JSONObject) {
        ensureDirs()
        atomicWrite(indexFile, idx.toString().toByteArray(Charsets.UTF_8))
    }

    private fun atomicWrite(target: File, data: ByteArray) {
        target.parentFile?.mkdirs()
        val tmp = File(target.parentFile, "${target.name}.${Thread.currentThread().id}.tmp")
        try {
            tmp.writeBytes(data)
            if (target.exists() && !tmp.renameTo(target)) {
                target.delete()
                check(tmp.renameTo(target)) { "写入媒体文件失败: ${target.name}" }
            } else if (!target.exists()) {
                check(tmp.renameTo(target)) { "写入媒体文件失败: ${target.name}" }
            }
        } finally {
            if (tmp.exists()) tmp.delete()
        }
    }

    private fun extForMime(mime: String, data: ByteArray? = null): String {
        val resolved = (data?.let { Ai.imageMime(it) }.orEmpty())
            .ifBlank { mime.lowercase().substringBefore(';').trim() }
        return when (resolved) {
            "image/png" -> ".png"
            "image/webp" -> ".webp"
            "image/gif" -> ".gif"
            "image/jpeg", "image/jpg" -> ".jpg"
            else -> ".bin"
        }
    }

    private fun mimeForExt(ext: String): String = when (ext.lowercase()) {
        ".png" -> "image/png"
        ".webp" -> "image/webp"
        ".gif" -> "image/gif"
        ".jpg", ".jpeg" -> "image/jpeg"
        else -> "application/octet-stream"
    }

    private fun blobPath(kind: String, sha256: String, ext: String): File {
        val dir = if (kind == "thumb") thumbDir else origDir
        return File(File(dir, sha256.take(2)), "$sha256$ext")
    }

    private fun findExisting(kind: String, sha256: String): File? {
        val folder = File(if (kind == "thumb") thumbDir else origDir, sha256.take(2))
        if (!folder.isDirectory) return null
        return folder.listFiles()?.firstOrNull { file ->
            file.isFile && file.name.substringBeforeLast('.') == sha256
        }
    }

    private fun makeThumbnail(raw: ByteArray, maxSide: Int = 640): ByteArray? = runCatching {
        val bmp = runCatching {
            ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(raw))) { decoder, info, _ ->
                decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val w = info.size.width
                val h = info.size.height
                val side = maxOf(w, h)
                if (side > maxSide) {
                    decoder.setTargetSize(maxOf(1, w * maxSide / side), maxOf(1, h * maxSide / side))
                }
            }
        }.getOrElse {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(raw, 0, raw.size, bounds)
            var sample = 1
            while (maxOf(bounds.outWidth, bounds.outHeight) / sample > maxSide) sample *= 2
            BitmapFactory.decodeByteArray(raw, 0, raw.size, BitmapFactory.Options().apply { inSampleSize = sample })
                ?: return@runCatching null
        }
        try {
            val out = ByteArrayOutputStream()
            if (bmp.compress(Bitmap.CompressFormat.JPEG, 82, out)) out.toByteArray() else null
        } finally {
            bmp.recycle()
        }
    }.getOrNull()

    private fun imageSize(raw: ByteArray): Pair<Int, Int> {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        runCatching { BitmapFactory.decodeByteArray(raw, 0, raw.size, bounds) }
        val w = maxOf(0, bounds.outWidth)
        val h = maxOf(0, bounds.outHeight)
        val orientation = runCatching {
            ExifInterface(ByteArrayInputStream(raw)).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)
        return when (orientation) {
            ExifInterface.ORIENTATION_TRANSPOSE,
            ExifInterface.ORIENTATION_ROTATE_90,
            ExifInterface.ORIENTATION_TRANSVERSE,
            ExifInterface.ORIENTATION_ROTATE_270 -> h to w
            else -> w to h
        }
    }

    /** 写入原图字节并去重，同时可选生成缩略图；返回引用元数据 JSONObject。 */
    fun putBytes(
        data: ByteArray,
        mime: String = "",
        makeThumb: Boolean = true,
        thumbMaxSide: Int = 640,
        enqueuePush: Boolean = true,
        meta: JSONObject? = null,
    ): JSONObject {
        require(data.isNotEmpty()) { "图片数据不能为空" }
        val sha = sha256Hex(data)
        val resolvedMime = Ai.imageMime(data)
            .ifBlank { mime.lowercase().substringBefore(';').trim() }
            .ifBlank { "application/octet-stream" }
        val ext = extForMime(resolvedMime, data)
        val (w, h) = imageSize(data)
        val now = System.currentTimeMillis() / 1000L

        val record = lock.withLock {
            val idx = loadIndex()
            val items = idx.getJSONObject("items")
            val origFile = blobPath("orig", sha, ext)
            val existingOrig = if (origFile.isFile) runCatching { origFile.readBytes() }.getOrNull() else null
            val origOk = existingOrig != null && sha256Hex(existingOrig) == sha
            val replacedBadOrig = existingOrig != null && !origOk
            if (!origOk) atomicWrite(origFile, data)

            val existing = items.optJSONObject(sha) ?: JSONObject()
            var thumbRel = existing.optString("thumb_rel")
            var thumbMime = existing.optString("thumb_mime")
            val existingThumb = if (thumbRel.isNotBlank()) File(root, thumbRel) else null
            if (replacedBadOrig && existingThumb != null) {
                // 原图此前占着内容寻址槽位但字节不匹配（旧版本不会自愈），派生缩略图同样必须作废。
                runCatching { existingThumb.delete() }
                thumbRel = ""
                thumbMime = ""
            }
            if (makeThumb && (thumbRel.isBlank() || existingThumb == null || !existingThumb.isFile ||
                    replacedBadOrig)) {
                val tBytes = makeThumbnail(data, thumbMaxSide)
                if (tBytes != null && tBytes.isNotEmpty()) {
                    val tFile = blobPath("thumb", sha, ".jpg")
                    atomicWrite(tFile, tBytes)
                    thumbRel = "thumb/${sha.take(2)}/${tFile.name}"
                    thumbMime = "image/jpeg"
                }
            }

            val rec = JSONObject(existing.toString())
                .put("sha256", sha)
                .put("mime", resolvedMime)
                .put("ext", ext)
                .put("size", data.size)
                .put("width", w)
                .put("height", h)
                .put("orig_rel", "orig/${sha.take(2)}/${origFile.name}")
                .put("thumb_rel", thumbRel)
                .put("thumb_mime", thumbMime)
                .put("created_at", existing.optLong("created_at", now).takeIf { it > 0L } ?: now)
                .put("updated_at", now)
                .put("corrupt", false)
            if (meta != null) {
                val mergedMeta = rec.optJSONObject("meta") ?: JSONObject()
                meta.keys().forEach { k -> mergedMeta.put(k, meta.opt(k)) }
                rec.put("meta", mergedMeta)
            }
            items.put(sha, rec)
            saveIndex(idx)
            JSONObject(rec.toString())
        }
        if (enqueuePush) enqueuePendingPush(sha, kind = "orig", mime = resolvedMime)
        return record
    }

    /** 直接写入远端静默推送过来的缩略图（已校验传输 SHA-256）。 */
    fun putThumbBytes(sha256: String, data: ByteArray, mime: String = "image/jpeg"): Boolean {
        val sha = normalizeHash(sha256) ?: return false
        if (data.isEmpty()) return false
        val resolvedMime = Ai.imageMime(data)
            .ifBlank { mime.lowercase().substringBefore(';').trim() }
            .ifBlank { "image/jpeg" }
        val ext = extForMime(resolvedMime, data).takeIf { it != ".bin" } ?: ".jpg"
        return lock.withLock {
            runCatching {
                val tFile = blobPath("thumb", sha, ext)
                atomicWrite(tFile, data)
                val idx = loadIndex()
                val items = idx.getJSONObject("items")
                val rec = items.optJSONObject(sha) ?: JSONObject().put("sha256", sha)
                rec.put("thumb_rel", "thumb/${sha.take(2)}/${tFile.name}")
                    .put("thumb_mime", resolvedMime)
                    .put("updated_at", System.currentTimeMillis() / 1000L)
                items.put(sha, rec)
                saveIndex(idx)
            }.isSuccess
        }
    }

    /** 检查指定哈希和槽位（orig/thumb）的文件是否存在。 */
    fun hasBlob(sha256: String, kind: String = "orig"): Boolean {
        val sha = normalizeHash(sha256) ?: return false
        val slot = if (kind == "thumb") "thumb" else "orig"
        return lock.withLock {
            val rec = loadIndex().getJSONObject("items").optJSONObject(sha)
            val relKey = if (slot == "thumb") "thumb_rel" else "orig_rel"
            val rel = rec?.optString(relKey).orEmpty()
            if (rel.isNotBlank() && File(root, rel).isFile) return@withLock true
            findExisting(slot, sha) != null
        }
    }

    /** 读取指定槽位（orig/thumb）的原始字节；不存在返回 null，orig 校验失败标记 corrupt 并返回 null。 */
    fun readBytes(sha256: String, kind: String = "orig", verifyHash: Boolean = true): ByteArray? {
        val sha = normalizeHash(sha256) ?: return null
        val slot = if (kind == "thumb") "thumb" else "orig"
        val file = lock.withLock {
            val rec = loadIndex().getJSONObject("items").optJSONObject(sha)
            val relKey = if (slot == "thumb") "thumb_rel" else "orig_rel"
            val rel = rec?.optString(relKey).orEmpty()
            val candidate = if (rel.isNotBlank()) File(root, rel).takeIf { it.isFile } else null
            candidate ?: findExisting(slot, sha)
        } ?: return null
        val raw = runCatching { file.readBytes() }.getOrNull() ?: return null
        if (verifyHash && slot == "orig") {
            val actual = sha256Hex(raw)
            if (actual != sha) {
                markCorrupt(sha, "sha256 不匹配")
                return null
            }
        }
        return raw
    }

    /** 读取指定哈希的图片字节与 MIME。 */
    fun readWithMime(sha256: String, kind: String = "orig", verifyHash: Boolean = true): Pair<ByteArray, String>? {
        val sha = normalizeHash(sha256) ?: return null
        val slot = if (kind == "thumb") "thumb" else "orig"
        val bytes = readBytes(sha, slot, verifyHash = verifyHash) ?: return null
        val mime = lock.withLock {
            val rec = loadIndex().getJSONObject("items").optJSONObject(sha)
            val mKey = if (slot == "thumb") "thumb_mime" else "mime"
            rec?.optString(mKey).orEmpty()
        }.ifBlank { Ai.imageMime(bytes) }
            .ifBlank { findExisting(slot, sha)?.let { mimeForExt("." + it.extension) }.orEmpty() }
            .ifBlank { "application/octet-stream" }
        return bytes to mime
    }

    /** 获取缩略图字节；若缩略图缺失但原图存在，则懒生成并落盘。 */
    fun getThumb(sha256: String, maxSide: Int = 640): ByteArray? {
        val sha = normalizeHash(sha256) ?: return null
        readBytes(sha, "thumb", verifyHash = false)?.let { return it }
        val orig = readBytes(sha, "orig") ?: return null
        val tBytes = makeThumbnail(orig, maxSide) ?: return null
        putThumbBytes(sha, tBytes, "image/jpeg")
        return tBytes
    }

    /** 删除单个哈希对应的原图、缩略图、索引记录和待推送队列项。 */
    fun removeBlob(sha256: String): Boolean {
        val sha = normalizeHash(sha256) ?: return false
        return lock.withLock {
            var removed = false
            val idx = loadIndex()
            val items = idx.getJSONObject("items")
            val rec = items.optJSONObject(sha)
            for ((slot, relKey) in listOf("orig" to "orig_rel", "thumb" to "thumb_rel")) {
                val rel = rec?.optString(relKey).orEmpty()
                if (rel.isNotBlank()) {
                    val f = File(root, rel)
                    if (f.isFile && f.delete()) removed = true
                }
                findExisting(slot, sha)?.let { f ->
                    if (f.isFile && f.delete()) removed = true
                }
            }
            if (items.has(sha)) {
                items.remove(sha)
                runCatching { saveIndex(idx) }
                removed = true
            }
            val arr = readPendingArray()
            val nextPending = JSONArray()
            var pendingChanged = false
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                if (obj.optString("sha256") == sha) {
                    pendingChanged = true
                } else {
                    nextPending.put(obj)
                }
            }
            if (pendingChanged) {
                runCatching { atomicWrite(pendingPushFile, nextPending.toString().toByteArray(Charsets.UTF_8)) }
            }
            removed
        }
    }

    /** 清理未被引用且超过宽限期的孤立媒体文件，返回删除的哈希数量。 */
    fun gcOrphans(keepHashes: Set<String>, graceMs: Long = 24L * 3600_000L): Int {
        val keep = keepHashes.mapNotNull { normalizeHash(it) }.toSet()
        val nowMs = System.currentTimeMillis()
        val candidates = mutableSetOf<String>()
        lock.withLock {
            val items = loadIndex().getJSONObject("items")
            items.keys().forEach { raw ->
                val sha = normalizeHash(raw) ?: return@forEach
                if (sha in keep) return@forEach
                val rec = items.optJSONObject(sha)
                val updatedMs = (rec?.optLong("updated_at", 0L) ?: 0L) * 1000L
                val createdMs = (rec?.optLong("created_at", 0L) ?: 0L) * 1000L
                val lastMs = maxOf(updatedMs, createdMs)
                if (graceMs <= 0L || lastMs <= 0L || nowMs - lastMs >= graceMs) {
                    candidates.add(sha)
                }
            }
            for (dir in listOf(origDir, thumbDir)) {
                if (!dir.isDirectory) continue
                dir.listFiles()?.forEach { sub ->
                    if (!sub.isDirectory) return@forEach
                    sub.listFiles()?.forEach { file ->
                        if (!file.isFile) return@forEach
                        val sha = normalizeHash(file.name.substringBeforeLast('.')) ?: return@forEach
                        if (sha in keep) return@forEach
                        if (graceMs <= 0L || nowMs - file.lastModified() >= graceMs) {
                            candidates.add(sha)
                        }
                    }
                }
            }
        }
        var removed = 0
        for (sha in candidates) {
            if (removeBlob(sha)) removed++
        }
        return removed
    }

    /** 返回给定哈希列表中本地缺失、非法或已标记损坏的哈希。 */
    fun missingRefs(hashes: Iterable<String>, kind: String = "orig"): List<String> {
        val slot = if (kind == "thumb") "thumb" else "orig"
        val seen = linkedSetOf<String>()
        val missing = mutableListOf<String>()
        for (raw in hashes) {
            val h = raw.trim().lowercase()
            if (h.isEmpty() || !seen.add(h)) continue
            if (!SHA256_REGEX.matches(h) || !hasBlob(h, slot)) {
                missing.add(h)
                continue
            }
            if (slot == "orig") {
                val corrupt = lock.withLock {
                    loadIndex().getJSONObject("items").optJSONObject(h)?.optBoolean("corrupt") == true
                }
                if (corrupt) missing.add(h)
            }
        }
        return missing
    }

    /** 列出待推送队列（对齐多端异步补传场景）。 */
    fun pendingPush(): List<JSONObject> = lock.withLock {
        val arr = readPendingArray()
        buildList {
            for (i in 0 until arr.length()) {
                arr.optJSONObject(i)?.let { add(JSONObject(it.toString())) }
            }
        }
    }

    /** 将指定媒体加入待推送队列（按 sha256 + kind 去重）。 */
    fun enqueuePendingPush(sha256: String, kind: String = "orig", mime: String = ""): Boolean {
        val sha = normalizeHash(sha256) ?: return false
        val slot = if (kind == "thumb") "thumb" else "orig"
        return lock.withLock {
            val arr = readPendingArray()
            val out = JSONArray()
            var exists = false
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                if (obj.optString("sha256") == sha && obj.optString("kind") == slot) {
                    exists = true
                    if (mime.isNotBlank() && obj.optString("mime").isBlank()) obj.put("mime", mime)
                    obj.put("updated_at", System.currentTimeMillis())
                }
                out.put(obj)
            }
            if (!exists) {
                out.put(
                    JSONObject()
                        .put("sha256", sha)
                        .put("kind", slot)
                        .put("mime", mime)
                        .put("created_at", System.currentTimeMillis()),
                )
            }
            runCatching { atomicWrite(pendingPushFile, out.toString().toByteArray(Charsets.UTF_8)) }.isSuccess
        }
    }

    /** 推送成功后从队列移除。 */
    fun ackPendingPush(sha256: String, kind: String = "orig"): Boolean {
        val sha = normalizeHash(sha256) ?: return false
        val slot = if (kind == "thumb") "thumb" else "orig"
        return lock.withLock {
            val arr = readPendingArray()
            val out = JSONArray()
            var changed = false
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                if (obj.optString("sha256") == sha && obj.optString("kind") == slot) {
                    changed = true
                    continue
                }
                out.put(obj)
            }
            if (!changed) return@withLock true
            runCatching { atomicWrite(pendingPushFile, out.toString().toByteArray(Charsets.UTF_8)) }.isSuccess
        }
    }

    /** 输出轻量引用对象（供 wrong_book / CourseResume / Sync 使用，不含 base64）。 */
    fun makeLightRef(record: JSONObject, enhanceMode: String = "orig", rotation: Int = 0): JSONObject {
        val out = JSONObject()
            .put("sha256", record.optString("sha256"))
            .put("mime", record.optString("mime").ifBlank { "image/jpeg" })
            .put("size", record.optLong("size", 0L))
            .put("width", record.optInt("width", 0))
            .put("height", record.optInt("height", 0))
        if (enhanceMode.isNotBlank() && enhanceMode != "orig") out.put("enhance", enhanceMode)
        val rot = ((rotation % 4) + 4) % 4
        if (rot != 0) out.put("rotation", rot)
        return out
    }

    /** 返回本机清单：{sha256: {"thumb": bool, "orig": bool}}，对齐桌面 devsync 标准 schema。 */
    fun inventory(): JSONObject = lock.withLock {
        val out = JSONObject()
        val items = loadIndex().getJSONObject("items")
        items.keys().forEach { sha ->
            if (!SHA256_REGEX.matches(sha)) return@forEach
            val rec = items.optJSONObject(sha) ?: return@forEach
            if (rec.optBoolean("corrupt")) return@forEach
            val hasOrig = hasBlob(sha, "orig")
            val hasThumb = hasBlob(sha, "thumb")
            if (hasOrig || hasThumb) {
                out.put(sha, JSONObject().put("thumb", hasThumb).put("orig", hasOrig))
            }
        }
        out
    }

    private fun readPendingArray(): JSONArray = runCatching {
        if (pendingPushFile.isFile) JSONArray(pendingPushFile.readText()) else JSONArray()
    }.getOrDefault(JSONArray())

    private fun markCorrupt(sha: String, reason: String) {
        lock.withLock {
            val idx = loadIndex()
            val items = idx.getJSONObject("items")
            val rec = items.optJSONObject(sha) ?: JSONObject().put("sha256", sha)
            rec.put("corrupt", true)
                .put("corrupt_reason", reason.take(200))
                .put("corrupt_at", System.currentTimeMillis() / 1000L)
            items.put(sha, rec)
            runCatching { saveIndex(idx) }
        }
    }

    companion object {
        // 同一课程媒体目录会被 UI、同步与题库各自构造多个 Store 实例，锁与缓存必须跨实例共享。
        private val locks = ConcurrentHashMap<String, ReentrantLock>()
        private val cachedIndexes = ConcurrentHashMap<String, JSONObject>()
        private val SHA256_REGEX = Regex("^[0-9a-f]{64}$")

        fun normalizeHash(raw: String?): String? {
            val h = raw?.trim()?.lowercase().orEmpty()
            return h.takeIf { SHA256_REGEX.matches(it) }
        }

        fun sha256Hex(data: ByteArray): String {
            val md = MessageDigest.getInstance("SHA-256")
            return md.digest(data).joinToString("") { "%02x".format(it) }
        }
    }
}
