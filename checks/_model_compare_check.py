"""默认离线校验同题对照的请求。--live 用当前模型发送两次合成试题，消耗实际额度。"""
import json
import os
import sys
import time
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ai_assist
from ai_assist.quality import practice_profile
from ai_assist import ai_http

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


def main():
    if sys.argv[1:] == ["--live"]:
        import config
        cfg = ai_assist.AIConfig(os.path.join(config.app_data_dir(), "ai_config.json"))
        compare(cfg.profile(), True)
    else:
        sent = []

        def stub(profile, body, *args):
            sent.append((body["reasoning_effort"], body["max_completion_tokens"], body["messages"][-1]["content"]))
            return {"choices": [{"message": {"content": json.dumps(EXPECTED)}}], "usage": {"total_tokens": 123}}

        with patch.object(ai_http, "_send", stub):
            compare(dict(model="gpt-5.2", provider="chatgpt", protocol="openai", base_url="https://example.invalid",
                         api_key="dummy"), False)
        assert sent == [("low", 16384, QUESTIONS), ("high", 16384, QUESTIONS)]
        print("仅验证请求和统计，不计为真实答题成绩")
    print("_model_compare_check OK")


if __name__ == "__main__":
    main()
