"""隔离 Python 环境中的钢琴音频转录入口；不导入 OIT 或 tkinter。"""

import argparse
import json
import os
from pathlib import Path


def _probe_duration(audio_path: str) -> float:
    """读取整段音频时长（秒），依次回退 soundfile/librosa/audioread/wave。"""
    try:
        import soundfile as sf
        info = sf.info(audio_path)
        if info.duration and info.duration > 0:
            return float(info.duration)
    except Exception:
        pass
    try:
        import librosa
        try:
            dur = librosa.get_duration(path=audio_path)
        except TypeError:
            dur = librosa.get_duration(filename=audio_path)
        if dur and dur > 0:
            return float(dur)
    except Exception:
        pass
    try:
        import audioread
        with audioread.audio_open(audio_path) as handle:
            if handle.duration and handle.duration > 0:
                return float(handle.duration)
    except Exception:
        pass
    try:
        import wave
        with wave.open(audio_path, "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
            if rate > 0:
                return float(frames) / float(rate)
    except Exception:
        pass
    raise RuntimeError(f"无法读取音频时长: {audio_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--midi")
    parser.add_argument("--duration-output")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if not args.duration_output and not args.midi:
        parser.error("需要提供 --midi 或 --duration-output")
    if args.duration_output:
        dur = _probe_duration(args.audio)
        out_path = Path(args.duration_output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"duration_seconds": float(dur)}), encoding="utf-8")
        return
    os.environ["MPLBACKEND"] = "Agg"
    os.environ["OMP_NUM_THREADS"] = str(max(1, args.threads))
    import onnxruntime as ort
    create_session = ort.InferenceSession

    def cpu_session(model_path, **kwargs):
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, args.threads)
        options.inter_op_num_threads = 1
        return create_session(model_path, sess_options=options, **kwargs)

    ort.InferenceSession = cpu_session
    from basic_pitch.inference import predict
    _, midi, _ = predict(args.audio)
    midi.write(args.midi)


if __name__ == "__main__":
    main()
