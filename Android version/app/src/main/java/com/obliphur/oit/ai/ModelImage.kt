package com.obliphur.oit.ai

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.graphics.Rect
import android.media.ExifInterface
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.util.Base64

/** 协议硬限：Anthropic 单张 base64 ≤ 5 MB，解码后字节上限取 3.6 MiB 留安全余量。 */
internal const val ANTHROPIC_MAX_DECODED_BYTES = 3_774_873
internal const val ANTHROPIC_MAX_BASE64_BYTES = 5 * 1024 * 1024

/** 原图达标时保留字节。需要转换时由 ImageDecoder 处理 EXIF 方向。 */
internal fun modelBytes(raw: ByteArray, maxBytes: Int, mode: String = "original"): ByteArray {
    val mime = Ai.imageMime(raw)
    val fits = raw.size <= maxBytes && mime.isNotEmpty()
    val limit = when (mode) {
        "economy" -> 1536
        "standard" -> 2560
        "high" -> 4096
        else -> if (fits) return raw else 4096
    }
    if (fits && mime == "image/gif") return raw
    if (fits) {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(raw, 0, raw.size, bounds)
        if (maxOf(bounds.outWidth, bounds.outHeight) <= limit) return raw
    }
    val bitmap = decodeSoftwareBitmap(raw, limit)
    try {
        val out = ByteArrayOutputStream()
        if (mime == "image/png" || bitmap.hasAlpha()) {
            if (bitmap.compress(Bitmap.CompressFormat.PNG, 100, out) && out.size() <= maxBytes) return out.toByteArray()
            if (bitmap.hasAlpha()) {
                val flat = flattenWhite(bitmap)
                try {
                    return jpeg(flat, out, maxBytes)
                } finally { flat.recycle() }
            }
        }
        return jpeg(bitmap, out, maxBytes)
    } finally { bitmap.recycle() }
}

/**
 * 为 `original` 模式兜底协议硬限（例如 Anthropic base64 ≤ 5MB 即解码 ≤ 3.6 MiB）。
 * 若原图满足字节数且 MIME 合法则原样返回；否则先退 JPEG 质量 95→92→88→82，
 * 仍超限再降最长边 4096→3072→2560→2048。
 */
internal fun enforceProtocolBytes(
    raw: ByteArray,
    maxBytes: Int,
    qualities: List<Int> = listOf(95, 92, 88, 82),
    edgeSteps: List<Int> = listOf(4096, 3072, 2560, 2048),
): ByteArray {
    val mime = Ai.imageMime(raw)
    if (mime.isNotEmpty() && raw.size <= maxBytes) return raw
    val out = ByteArrayOutputStream()
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(raw, 0, raw.size, bounds)
    val origMax = maxOf(bounds.outWidth, bounds.outHeight)
    val cappedOrig = if (origMax > 0) minOf(origMax, 4096) else 4096
    val candidates = buildList {
        add(cappedOrig)
        for (edge in edgeSteps) {
            if (edge < cappedOrig && edge !in this) add(edge)
        }
    }
    for (edge in candidates) {
        val decoded = decodeSoftwareBitmap(raw, edge)
        val bitmap = if (decoded.hasAlpha()) {
            val flat = flattenWhite(decoded)
            decoded.recycle()
            flat
        } else decoded
        try {
            for (q in qualities) {
                out.reset()
                if (bitmap.compress(Bitmap.CompressFormat.JPEG, q, out) && out.size() <= maxBytes) {
                    return out.toByteArray()
                }
            }
        } finally {
            bitmap.recycle()
        }
    }
    throw AiError("format", "图片过大，请裁剪后重试，以免文字模糊。")
}

/** 远程拍照等传输场景的轻量 JPEG 压缩（默认最长边 2560px，质量 88）。 */
internal fun compressJpeg(raw: ByteArray, maxEdge: Int = 2560, quality: Int = 88): ByteArray {
    val bitmap = decodeSoftwareBitmap(raw, maxEdge)
    val target = if (bitmap.hasAlpha()) {
        val flat = flattenWhite(bitmap)
        bitmap.recycle()
        flat
    } else bitmap
    try {
        val out = ByteArrayOutputStream()
        check(target.compress(Bitmap.CompressFormat.JPEG, quality.coerceIn(1, 100), out)) { "JPEG 压缩失败" }
        return out.toByteArray()
    } finally {
        target.recycle()
    }
}

/** 纯原生顺时针旋转 90°（可指定 quarters 倍数，默认 1 即 90°）。 */
internal fun rotate90(raw: ByteArray, quarters: Int = 1): ByteArray {
    val steps = ((quarters % 4) + 4) % 4
    if (steps == 0) return raw
    val decoded = decodeSoftwareBitmap(raw, 4096)
    val src = if (decoded.hasAlpha()) {
        flattenWhite(decoded).also { decoded.recycle() }
    } else decoded
    val matrix = Matrix().apply { postRotate((steps * 90).toFloat()) }
    var dst: Bitmap? = null
    try {
        dst = Bitmap.createBitmap(src, 0, 0, src.width, src.height, matrix, true)
        val out = ByteArrayOutputStream()
        check(dst.compress(Bitmap.CompressFormat.JPEG, 92, out)) { "旋转保存失败" }
        return clearJpegExifOrientation(out.toByteArray())
    } finally {
        if (dst != null && dst !== src) dst.recycle()
        src.recycle()
    }
}

/** 纯原生矩形裁剪（归一化或像素坐标均可，传入像素 Rect；自动钳制到图像边界）。 */
internal fun cropRect(raw: ByteArray, rect: Rect): ByteArray {
    val decoded = decodeSoftwareBitmap(raw, 4096)
    val src = if (decoded.hasAlpha()) {
        flattenWhite(decoded).also { decoded.recycle() }
    } else decoded
    try {
        val left = rect.left.coerceIn(0, (src.width - 1).coerceAtLeast(0))
        val top = rect.top.coerceIn(0, (src.height - 1).coerceAtLeast(0))
        val right = rect.right.coerceIn(left + 1, src.width)
        val bottom = rect.bottom.coerceIn(top + 1, src.height)
        val w = right - left
        val h = bottom - top
        val dst = Bitmap.createBitmap(src, left, top, w, h)
        try {
            val out = ByteArrayOutputStream()
            check(dst.compress(Bitmap.CompressFormat.JPEG, 92, out)) { "裁剪保存失败" }
            return clearJpegExifOrientation(out.toByteArray())
        } finally {
            if (dst !== src) dst.recycle()
        }
    } finally {
        src.recycle()
    }
}

/**
 * 纯原生文档增强，支持模式：
 * - `orig`：保持原图（不重编码）
 * - `deshadow`：局部背景归一化去阴影并轻度提亮对比
 * - `bw_high_contrast`：灰度自适应阈值/高对比度增强，突出黑字白底
 */
internal fun enhanceDocument(raw: ByteArray, mode: String): ByteArray {
    if (mode != "deshadow" && mode != "bw_high_contrast") return raw
    val src = decodeSoftwareBitmap(raw, 2048)
    val mut = if (src.config == Bitmap.Config.ARGB_8888 && src.isMutable) src
    else try { src.copy(Bitmap.Config.ARGB_8888, true) } finally { src.recycle() }
    try {
        val w = mut.width
        val h = mut.height
        val pixels = IntArray(w * h)
        mut.getPixels(pixels, 0, w, 0, 0, w, h)
        when (mode) {
            "deshadow" -> applyDeshadow(pixels, w, h)
            "bw_high_contrast" -> applyBwHighContrast(pixels, w, h)
        }
        mut.setPixels(pixels, 0, w, 0, 0, w, h)
        val out = ByteArrayOutputStream()
        check(mut.compress(Bitmap.CompressFormat.JPEG, 90, out)) { "增强保存失败" }
        return clearJpegExifOrientation(out.toByteArray())
    } finally {
        mut.recycle()
    }
}

private fun applyDeshadow(pixels: IntArray, w: Int, h: Int) {
    // 用降采样网格估算局部纸面亮度（大核均值近似背景光照），避免逐像素大窗口卡顿。
    val gw = (w / 16).coerceIn(4, 64)
    val gh = (h / 16).coerceIn(4, 64)
    val bgR = FloatArray(gw * gh)
    val bgG = FloatArray(gw * gh)
    val bgB = FloatArray(gw * gh)
    val cnt = IntArray(gw * gh)
    // 每格取亮分位近似纸张底色：先统计采样像素，用较大值向纸白靠拢。
    val step = maxOf(1, minOf(w, h) / 240)
    for (y in 0 until h step step) {
        val gy = (y * gh / h).coerceIn(0, gh - 1)
        val row = y * w
        for (x in 0 until w step step) {
            val gx = (x * gw / w).coerceIn(0, gw - 1)
            val p = pixels[row + x]
            val r = (p ushr 16) and 0xFF
            val g = (p ushr 8) and 0xFF
            val b = p and 0xFF
            val idx = gy * gw + gx
            val lum = r * 0.299f + g * 0.587f + b * 0.114f
            val curLum = bgR[idx] * 0.299f + bgG[idx] * 0.587f + bgB[idx] * 0.114f
            if (cnt[idx] == 0 || lum > curLum) {
                bgR[idx] = r.toFloat()
                bgG[idx] = g.toFloat()
                bgB[idx] = b.toFloat()
                cnt[idx] = 1
            }
        }
    }
    // 3x3 平滑局部背景，消除局部极暗/文字块干扰。
    val smR = FloatArray(gw * gh)
    val smG = FloatArray(gw * gh)
    val smB = FloatArray(gw * gh)
    for (gy in 0 until gh) {
        for (gx in 0 until gw) {
            var sr = 0f; var sg = 0f; var sb = 0f; var n = 0
            for (dy in -1..1) {
                val ny = gy + dy
                if (ny !in 0 until gh) continue
                for (dx in -1..1) {
                    val nx = gx + dx
                    if (nx !in 0 until gw) continue
                    val idx = ny * gw + nx
                    if (cnt[idx] == 0) continue
                    sr += bgR[idx]; sg += bgG[idx]; sb += bgB[idx]; n++
                }
            }
            val i = gy * gw + gx
            if (n > 0) {
                smR[i] = maxOf(64f, sr / n)
                smG[i] = maxOf(64f, sg / n)
                smB[i] = maxOf(64f, sb / n)
            } else {
                smR[i] = 245f; smG[i] = 245f; smB[i] = 245f
            }
        }
    }
    for (y in 0 until h) {
        val gy = (y * gh / h).coerceIn(0, gh - 1)
        val row = y * w
        for (x in 0 until w) {
            val gx = (x * gw / w).coerceIn(0, gw - 1)
            val bi = gy * gw + gx
            val p = pixels[row + x]
            val r = (p ushr 16) and 0xFF
            val g = (p ushr 8) and 0xFF
            val b = p and 0xFF
            val nr = ((r / smR[bi]) * 248f).toInt().coerceIn(0, 255)
            val ng = ((g / smG[bi]) * 248f).toInt().coerceIn(0, 255)
            val nb = ((b / smB[bi]) * 248f).toInt().coerceIn(0, 255)
            pixels[row + x] = (0xFF shl 24) or (nr shl 16) or (ng shl 8) or nb
        }
    }
}

private fun applyBwHighContrast(pixels: IntArray, w: Int, h: Int) {
    // 原地将亮度写入像素值，避免额外分配整张 IntArray(w * h)
    for (i in pixels.indices) {
        val p = pixels[i]
        val r = (p ushr 16) and 0xFF
        val g = (p ushr 8) and 0xFF
        val b = p and 0xFF
        pixels[i] = (r * 299 + g * 587 + b * 114) / 1000
    }
    // 积分图做自适应局部均值对比增强（类似软二值化，保留细笔画防断裂）。
    val integral = LongArray((w + 1) * (h + 1))
    val stride = w + 1
    for (y in 1..h) {
        var rowSum = 0L
        val srcOff = (y - 1) * w
        val dstOff = y * stride
        val prevOff = (y - 1) * stride
        for (x in 1..w) {
            rowSum += pixels[srcOff + x - 1]
            integral[dstOff + x] = integral[prevOff + x] + rowSum
        }
    }
    val radius = (minOf(w, h) / 36).coerceIn(8, 32)
    for (y in 0 until h) {
        val y0 = (y - radius).coerceAtLeast(0)
        val y1 = (y + radius + 1).coerceAtMost(h)
        val row = y * w
        for (x in 0 until w) {
            val x0 = (x - radius).coerceAtLeast(0)
            val x1 = (x + radius + 1).coerceAtMost(w)
            val area = (x1 - x0) * (y1 - y0)
            val sum = integral[y1 * stride + x1] - integral[y0 * stride + x1] -
                integral[y1 * stride + x0] + integral[y0 * stride + x0]
            val mean = (sum / area).toInt()
            val v = pixels[row + x]
            val diff = v - mean
            val outV = when {
                diff < -20 -> 15
                diff < -6 -> ((v * 200) / maxOf(1, mean)).coerceIn(20, 140)
                diff > 6 -> 255
                else -> (165 + diff * 12).coerceIn(110, 255)
            }
            pixels[row + x] = (0xFF shl 24) or (outV shl 16) or (outV shl 8) or outV
        }
    }
}

internal fun decodeSoftwareBitmap(raw: ByteArray, maxEdge: Int): Bitmap {
    return ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(raw))) { decoder, info, _ ->
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        val w = info.size.width
        val h = info.size.height
        val side = maxOf(w, h)
        if (maxEdge > 0 && side > maxEdge) {
            decoder.setTargetSize(maxOf(1, w * maxEdge / side), maxOf(1, h * maxEdge / side))
        }
    }
}

private fun flattenWhite(bitmap: Bitmap): Bitmap {
    val flat = Bitmap.createBitmap(bitmap.width, bitmap.height, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(flat)
    canvas.drawColor(Color.WHITE)
    canvas.drawBitmap(bitmap, 0f, 0f, null)
    return flat
}

/** 显式将 JPEG EXIF 方向重置为 NORMAL，避免旋转/裁剪结果被下游二次旋转。 */
private fun clearJpegExifOrientation(jpeg: ByteArray): ByteArray = runCatching {
    val hasOrientation = runCatching {
        ExifInterface(ByteArrayInputStream(jpeg)).getAttributeInt(
            ExifInterface.TAG_ORIENTATION,
            ExifInterface.ORIENTATION_UNDEFINED,
        )
    }.getOrDefault(ExifInterface.ORIENTATION_UNDEFINED)
    if (hasOrientation == ExifInterface.ORIENTATION_UNDEFINED || hasOrientation == ExifInterface.ORIENTATION_NORMAL) {
        return@runCatching jpeg
    }
    val tmp = File.createTempFile("oit-exif-", ".jpg")
    try {
        tmp.writeBytes(jpeg)
        val exif = ExifInterface(tmp.absolutePath)
        exif.setAttribute(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL.toString())
        exif.saveAttributes()
        tmp.readBytes()
    } finally {
        tmp.delete()
    }
}.getOrDefault(jpeg)

private fun jpeg(bitmap: Bitmap, out: ByteArrayOutputStream, limit: Int): ByteArray {
    for (q in listOf(96, 92, 88, 84, 80)) {
        out.reset()
        if (bitmap.compress(Bitmap.CompressFormat.JPEG, q, out) && out.size() <= limit) return out.toByteArray()
    }
    throw AiError("format", "图片过大，请裁剪后重试，以免文字模糊。")
}

internal fun Ai.ImagePart.prepared(mode: String, protocol: String = ""): Ai.ImagePart {
    if (b64.length < 1024 && additional.isEmpty()) return this
    fun size(bytes: ByteArray): String = runCatching {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        bounds.outWidth.toString() + "×" + bounds.outHeight
    }.getOrDefault("未知")
    val raw = Base64.getDecoder().decode(b64)
    val hardLimit = if (protocol == "anthropic") ANTHROPIC_MAX_DECODED_BYTES else Ai.OCR_MAX_BYTES
    val data = if (mode == "original") {
        // original 模式优先保留原字节，仅在超出协议硬限时做质量→边长兜底压缩。
        if (raw.size <= hardLimit && Ai.imageMime(raw).isNotEmpty()) raw
        else enforceProtocolBytes(raw, hardLimit)
    } else {
        val mBytes = modelBytes(raw, minOf(Ai.OCR_MAX_BYTES, hardLimit), mode)
        if (mBytes.size <= hardLimit) mBytes else enforceProtocolBytes(mBytes, hardLimit)
    }
    val before = size(raw)
    dimensions = before + "→" + if (data === raw) before else size(data)
    return Ai.ImagePart(Ai.imageMime(data), if (data === raw) b64 else Base64.getEncoder().encodeToString(data),
        additional.map { it.prepared(mode, protocol) })
}
