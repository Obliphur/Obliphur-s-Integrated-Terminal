package com.obliphur.oit.ui

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.isActive
import kotlin.math.PI
import kotlin.math.pow
import kotlin.math.sin

/** 触屏试音与示范共用一个低延迟输出，避免每个音符都新建播放器。 */
internal class CoursePiano {
    private val voices = mutableMapOf<Int, Int>()
    @Synchronized fun key(pitch: Int, down: Boolean) {
        if (pitch !in 0..127) return
        if (down) voices[pitch] = 0 else voices.remove(pitch)
    }
    @Synchronized fun silence() = voices.clear()
    private val wave = DoubleArray(2048) { sin(it * 2 * PI / 2048) }
    private val steps = DoubleArray(128) { 440 * 2.0.pow((it - 69) / 12.0) * wave.size / 24000 }

    @Synchronized private fun mix(samples: ShortArray) {
        samples.fill(0)
        for ((pitch, start) in voices) {
            val step = steps[pitch]
            for (i in samples.indices) {
                val frame = start + i
                val phase = (frame * step).toInt()
                val value = wave[phase and 2047] + .22 * wave[(2 * phase) and 2047]
                val gain = minOf(1.0, frame / 90.0) * 4200 / (1 + frame / 18000.0)
                samples[i] = (samples[i] + value * gain).toInt().coerceIn(-32768, 32767).toShort()
            }
            voices[pitch] = start + samples.size
        }
    }
    suspend fun play() = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        val track = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(24000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setBufferSizeInBytes(maxOf(1440, AudioTrack.getMinBufferSize(24000, AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT))).build()
        try {
            val samples = ShortArray(240)
            track.play()
            while (currentCoroutineContext().isActive) {
                mix(samples)
                if (track.write(samples, 0, samples.size) <= 0) break
            }
        } finally { track.release() }
    }
}
