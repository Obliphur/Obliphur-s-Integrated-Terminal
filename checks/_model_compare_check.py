"""默认离线校验同题对照与多模态请求。--live 用当前模型发送合成试题；--live --dataset <dir> 跑真实图片评测集。"""
import base64
import json
import os
import struct
import sys
import time
import zlib
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ai_assist
from ai_assist.quality import practice_profile
from ai_assist import ai_http
from course.vision_benchmark import run_benchmark
from course.vision_pipeline import grade_multimodal

QUESTIONS = """只输出含六个字符串的 JSON 数组。前四题只填数字或最简分数，最后两题填选项字母。
1. 1 到 1000 的正整数中能被 6 或 10 整除但不能被 15 整除的有几个？
2. 随机排列 1,2,3,4,5，恰好有两个数留在原位置的排列有几个？
3. 物体从静止开始在水平面受 10 牛的恒定水平拉力 4 秒，质量 2 千克，滑动摩擦力 2 牛。拉力做功多少焦？
4. 理想电源 12 伏，6 欧和 3 欧电阻并联后与 4 欧串联。3 欧电阻消耗的功率是多少瓦？
5. Had I known, I ___ earlier. A: would come B: would have come C: will come
6. Neither the teachers nor the principal ___ available yesterday. A: were B: are C: was"""
EXPECTED = ["200", "20", "320", "16/3", "B", "C"]


def compare(profile, live):
    for level in ("low", "auto"):
        metrics = {}
        selected = practice_profile(dict(profile, effort=level, _metrics=metrics, strict_course="on"), 50, 40)
        begin = time.monotonic()
        result = ai_assist.chat_messages(selected, "仅回答测验题，不调用工具或访问文件。",
                                        [{"role": "user", "content": QUESTIONS}], max_tokens=4096, timeout=120)
        answers = json.loads(result[result.index("["):result.rindex("]") + 1])
        assert len(answers) == len(EXPECTED)
        if live:
            score = [sum(str(answers[j]).strip() == EXPECTED[j] for j in (i, i+1)) for i in (0, 2, 4)]
            print(level, "数学、物理、英语（各两题）", score, "耗时", round(time.monotonic()-begin, 2),
                  "秒，服务端报告总 Token", metrics.get("tokens", "未知"))
        else:
            assert metrics["tokens"] == 123


def _make_tiny_png_data_url() -> str:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xf5\xf5\xf5" * 4 for _ in range(4))
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _offline_multimodal_check():
    img = _make_tiny_png_data_url()
    captured = []

    def _stub_call(prof, system, prompt, images, metas, **kw):
        captured.append((prof.get("model"), len(images), metas, "UNREADABLE" in system))
        return json.dumps({
            "verdict": "PASS",
            "passed": True,
            "recognized_answer": "4",
            "transcription": "2+2=4",
            "confidence": 0.93,
            "feedback": "推导清晰正确",
        }, ensure_ascii=False)

    prof = dict(model="gpt-5.2", provider="chatgpt", protocol="openai", base_url="https://example.invalid", api_key="dummy")
    res = grade_multimodal(
        subject_id="oep",
        question_text="计算 2+2",
        expected_answer="4",
        images=[img],
        image_metas=[{"role": "answer", "page": 1}],
        primary_profile=prof,
        call_fn=_stub_call,
    )
    assert res["verdict"] == "PASS" and res["passed"] is True
    assert captured and captured[0][0] == "gpt-5.2" and captured[0][1] == 1 and captured[0][3] is True

    # 离线回放 run_benchmark，确保指标字段完整
    bench = run_benchmark(
        [{
            "id": "mm_1",
            "subject": "oep",
            "question_text": "计算 2+2",
            "expected_answer": "4",
            "expected_verdict": "PASS",
            "expected_key_steps": ["2+2=4"],
            "image_data_urls": [img],
        }],
        prof,
        call_fn=_stub_call,
    )
    assert bench["total"] == 1 and bench["verdict_accuracy"] == 1.0 and bench["key_step_f1"] == 1.0


def main():
    args = sys.argv[1:]
    if "--live" in args:
        import config
        cfg = ai_assist.AIConfig(os.path.join(config.app_data_dir(), "ai_config.json"))
        profile = cfg.profile()
        if "--dataset" in args:
            ds_idx = args.index("--dataset")
            if ds_idx + 1 >= len(args) or not args[ds_idx + 1].strip():
                raise ValueError("--dataset 需要提供数据集目录路径")
            ds_dir = args[ds_idx + 1].strip()
            summary = run_benchmark(ds_dir, profile)
            print(json.dumps({k: v for k, v in summary.items() if k != "records"}, ensure_ascii=False, indent=2))
        else:
            compare(profile, True)
    else:
        sent = []

        def stub(profile, body, *args):
            sent.append((body["reasoning_effort"], body["max_completion_tokens"], body["messages"][-1]["content"]))
            return {"choices": [{"message": {"content": json.dumps(EXPECTED)}}], "usage": {"total_tokens": 123}}

        with patch.object(ai_http, "_send", stub):
            compare(dict(model="gpt-5.2", provider="chatgpt", protocol="openai", base_url="https://example.invalid",
                         api_key="dummy"), False)
        assert sent == [("low", 16384, QUESTIONS), ("high", 16384, QUESTIONS)]
        _offline_multimodal_check()
        print("仅验证请求和统计，不计为真实答题成绩")
    print("_model_compare_check OK")


if __name__ == "__main__":
    main()
