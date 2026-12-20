package com.obliphur.oit.ai

import android.graphics.Bitmap
import android.graphics.ImageDecoder
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.util.Base64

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
        val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
        android.graphics.BitmapFactory.decodeByteArray(raw, 0, raw.size, bounds)
        if (maxOf(bounds.outWidth, bounds.outHeight) <= limit) return raw
    }
    val bitmap = ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(raw))) { decoder, info, _ ->
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        val w = info.size.width
        val h = info.size.height
        val side = maxOf(w, h)
        if (side > limit) decoder.setTargetSize(maxOf(1, w * limit / side), maxOf(1, h * limit / side))
    }
    try {
        val out = ByteArrayOutputStream()
        if (mime == "image/png" || bitmap.hasAlpha()) {
            if (bitmap.compress(Bitmap.CompressFormat.PNG, 100, out) && out.size() <= maxBytes) return out.toByteArray()
            if (bitmap.hasAlpha()) {
                val flat = Bitmap.createBitmap(bitmap.width, bitmap.height, Bitmap.Config.ARGB_8888)
                try {
                    val canvas = android.graphics.Canvas(flat)
                    canvas.drawColor(android.graphics.Color.WHITE)
                    canvas.drawBitmap(bitmap, 0f, 0f, null)
                    return jpeg(flat, out, maxBytes)
                } finally { flat.recycle() }
            }
        }
        return jpeg(bitmap, out, maxBytes)
    } finally { bitmap.recycle() }
}

private fun jpeg(bitmap: Bitmap, out: ByteArrayOutputStream, limit: Int): ByteArray {
    for (q in listOf(96, 92, 88, 84, 80)) {
        out.reset()
        if (bitmap.compress(Bitmap.CompressFormat.JPEG, q, out) && out.size() <= limit) return out.toByteArray()
    }
    throw AiError("format", "图片过大，请裁剪后重试，以免文字模糊。")
}

internal fun Ai.ImagePart.prepared(mode: String): Ai.ImagePart {
    if (b64.length < 1024 && additional.isEmpty()) return this
    fun size(bytes: ByteArray): String = runCatching {
        val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
        android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        bounds.outWidth.toString() + "×" + bounds.outHeight
    }.getOrDefault("未知")
    val raw = Base64.getDecoder().decode(b64)
    val data = if (mode == "original") raw else modelBytes(raw, Ai.OCR_MAX_BYTES, mode)
    val before = size(raw)
    dimensions = before + "→" + if (data === raw) before else size(data)
    return Ai.ImagePart(Ai.imageMime(data), if (data === raw) b64 else Base64.getEncoder().encodeToString(data),
        additional.map { it.prepared(mode) })
}
