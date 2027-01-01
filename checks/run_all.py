# -*- coding: utf-8 -*-
"""统一运行 checks/_*_check.py 检查脚本，支持 --changed（按 git 改动映射）与并发调度。"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKS_DIR = Path(__file__).resolve().parent

# 文件前缀/目录到专项检查脚本的映射表
PATH_CHECK_MAP: list[tuple[tuple[str, ...], list[str]]] = [
    (("mc_", "main.py", "app/app_settings.py", "app/app_misc.py", "pages/room_", "pages/settings_page/web_mc.py", "pages/settings_page/web_model.py", "updater.py"), ["_mc_resources_check.py", "_mc_runtime_check.py", "_mc_native_check.py"]),
    (("ai_assist/",), ["_ai_assist_check.py", "_ai_dialog_check.py", "_model_compare_check.py"]),
    (("pages/ai_dialogs.py", "pages/voice_dialogs.py"), ["_ai_dialog_check.py", "_voice_check.py"]),
    (("course/course_ai.py", "course/question_images.py", "course/vision_pipeline.py"), ["_ai_assist_check.py", "_question_image_check.py", "_vision_routing_check.py", "_course_check.py"]),
    (("course/competency_", "course/learning_report.py", "course/learning_analytics.py"), ["_competency_report_check.py"]),
    (("course/knowledge_graph.py",), ["_knowledge_graph_check.py"]),
    (("course/stage0/", "course/trial_access.py"), ["_stage0_trial_check.py", "_course_check.py", "_knowledge_graph_check.py"]),
    (("course/english_",), ["_english_player_check.py", "_english_tts_backend_check.py", "_course_check.py"]),
    (("course/", "pages/course_page/", "pages/course_web/"), ["_course_check.py", "_question_image_check.py"]),
    (("devsync/",), ["_devsync_check.py"]),
    (("net_guard/", "netproxy/", "defaults/net_rule_vectors.json"), ["_net_guard_check.py"]),
    (("comm/comm_memory", "comm/comm_semantic"), ["_comm_memory_check.py"]),
    (("comm/comm_room", "comm/comm_wardrobe", "pages/room_"), ["_room_check.py"]),
    (("comm/comm_joint",), ["_joint_invite_check.py", "_joint_valence_check.py"]),
    (("comm/comm_realism",), ["_comm_realism_check.py"]),
    (("comm/comm_tools",), ["_comm_tools_check.py"]),
    (("comm/",), ["_comm_mode_check.py", "_comm_delivery_check.py", "_comm_partner_check.py", "_comm_tools_check.py"]),
    (("contract/",), ["_contract_board_check.py", "_hold_check.py", "_ui_check.py"]),
    (("routine/",), ["_routine_reward_check.py"]),
    (("behavior.py",), ["_behavior_check.py"]),
    (("coread_service.py",), ["_coread_check.py"]),
    (("external_software.py",), ["_external_software_check.py"]),
    (("floating_",), ["_floating_check.py"]),
    (("music_midi_input.py",), ["_midi_input_check.py"]),
    (("music_humanize.py",), ["_music_humanize_check.py"]),
    (("music_library.py",), ["_music_library_check.py"]),
    (("music_tools.py", "music_score_analyze.py"), ["_music_tools_check.py"]),
    (("prestart.py",), ["_prestart_check.py"]),
    (("tempstore.py",), ["_temp_check.py"]),
    (("ai_voice.py",), ["_voice_check.py"]),
]

# 可能依赖 Tk 窗口焦点或音频/全局状态的检查，默认串行执行避免相互干扰
SERIAL_CHECKS = frozenset({
    "_ai_dialog_check.py",
    "_course_check.py",
    "_daily_ui_check.py",
    "_floating_check.py",
    "_focus_check.py",
    "_room_check.py",
    "_sound_check.py",
    "_stats_ui_check.py",
    "_ui_check.py",
})


def list_all_checks() -> list[str]:
    return sorted(
        p.name for p in CHECKS_DIR.glob("_*_check.py")
        if p.is_file()
    )


def changed_files() -> list[str]:
    files: set[str] = set()
    try:
        out = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=str(ROOT),
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        for line in out.splitlines():
            if len(line) >= 4:
                path = line[3:].strip().replace("\\", "/")
                if " -> " in path:
                    path = path.split(" -> ", 1)[1].strip()
                files.add(path)
    except Exception:
        pass
    return sorted(files)


def map_changed_checks(paths: list[str], available: set[str]) -> list[str]:
    picked: set[str] = set()
    for rel in paths:
        norm = rel.replace("\\", "/")
        if norm.startswith("checks/_") and norm.endswith("_check.py"):
            name = os.path.basename(norm)
            if name in available:
                picked.add(name)
            continue
        for prefixes, checks in PATH_CHECK_MAP:
            if any(norm == pf or norm.startswith(pf) for pf in prefixes):
                for name in checks:
                    if name in available:
                        picked.add(name)
    return sorted(picked)


def run_one(name: str, timeout: int) -> tuple[str, bool, float, str]:
    script = CHECKS_DIR / name
    t0 = time.monotonic()
    env = dict(os.environ)
    env["OIT_USAGE_LOG_DISABLED"] = "1"
    try:
        proc = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return name, False, time.monotonic() - t0, f"TIMEOUT ({timeout}s)"
    elapsed = time.monotonic() - t0
    ok = proc.returncode == 0
    tail = (proc.stdout + "\n" + proc.stderr).strip().splitlines()
    summary_line = tail[-1][:200] if tail else f"exit={proc.returncode}"
    if not ok:
        detail = "\n".join(tail[-12:])
        return name, False, elapsed, detail or summary_line
    return name, True, elapsed, summary_line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="统一运行 OIT 检查脚本")
    parser.add_argument("checks", nargs="*", help="指定脚本名（可省略 _check.py 后缀），为空则全量")
    parser.add_argument("--changed", action="store_true", help="仅运行与当前 git 未提交改动相关的检查")
    parser.add_argument("--jobs", type=int, default=2, help="无头脚本并发度（默认 2）")
    parser.add_argument("--timeout", type=int, default=180, help="单个脚本超时秒数（默认 180）")
    args = parser.parse_args(argv)

    all_checks = list_all_checks()
    avail = set(all_checks)

    if args.checks:
        selected = []
        for item in args.checks:
            cand = item if item.endswith(".py") else (item if item.endswith("_check") else f"{item}_check.py")
            if not cand.startswith("_"):
                cand = "_" + cand
            if cand not in avail:
                print(f"[ERROR] 未找到检查脚本: {item}")
                return 2
            if cand not in selected:
                selected.append(cand)
    elif args.changed:
        files = changed_files()
        selected = map_changed_checks(files, avail)
        if not selected:
            print("未匹配到与当前改动相关的检查脚本。")
            return 0
        print(f"按改动匹配到 {len(selected)} 个检查：{', '.join(selected)}")
    else:
        selected = all_checks

    parallel = [n for n in selected if n not in SERIAL_CHECKS]
    serial = [n for n in selected if n in SERIAL_CHECKS]

    results: list[tuple[str, bool, float, str]] = []
    if parallel:
        workers = max(1, min(args.jobs, len(parallel)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(run_one, name, args.timeout): name for name in parallel}
            for fut in as_completed(futs):
                res = fut.result()
                results.append(res)
                tag = "PASS" if res[1] else "FAIL"
                print(f"[{tag}] {res[0]} ({res[2]:.1f}s) - {res[3].splitlines()[0]}")
    for name in serial:
        res = run_one(name, args.timeout)
        results.append(res)
        tag = "PASS" if res[1] else "FAIL"
        print(f"[{tag}] {name} ({res[2]:.1f}s) - {res[3].splitlines()[0]}")

    failed = [r for r in results if not r[1]]
    print(f"\n汇总：通过 {len(results) - len(failed)} / {len(results)}，失败 {len(failed)}")
    if failed:
        print("\n=== 失败详情 ===")
        for name, _ok, _elapsed, detail in failed:
            print(f"\n--- {name} ---\n{detail}")
        return 1
    print("run_all OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
