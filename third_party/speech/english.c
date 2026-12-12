/* 英语听写备用引擎。上游 https://github.com/mattiasgustavsson/libs/blob/main/speech.h
   构建：gcc -std=c11 -O2 -s -static -Wl,--no-insert-timestamp english.c -o english.exe
   从标准输入读取英文短句，输出 11025 Hz 单声道有符号 16 位 PCM。 */
#include <fcntl.h>
#include <io.h>
#define SPEECH_IMPLEMENTATION
#include "speech.h"

int main(int argc, char **argv) {
    int speed = argc == 2 ? atoi(argv[1]) : 100;
    if (speed < 60 || speed > 160) return 1;
    _setmode(_fileno(stdout), _O_BINARY);
    char text[512];
    while (fgets(text, sizeof text, stdin)) {
        struct tts_darray_t phone, elements;
        struct tts_klatt_t voice;
        tts_darray_init(&phone, NULL);
        tts_darray_init(&elements, NULL);
        tts_xlate_string(text, &phone, NULL);
        int frames = tts_phone_to_elm(tts_darray_getData(&phone), tts_darray_getSize(&phone), &elements);
        tts_darray_term(&phone);
        if (frames <= 0 || frames > 30000) return 2;
        tts_klatt_init(&voice);
        /* 调整每帧时长，保持音高和采样率。 */
        voice.mNspFr = 11025 / speed;
        tts_klatt_initsynth(&voice, tts_darray_getSize(&elements), (unsigned char *)tts_darray_getData(&elements));
        short samples[256 * 184];
        int n;
        while ((n = tts_klatt_synth(&voice, 0, samples)) >= 0) {
            if (fwrite(samples, sizeof(short), n, stdout) != (size_t)n) return 3;
        }
        tts_darray_term(&elements);
    }
    return fflush(stdout) != 0;
}
