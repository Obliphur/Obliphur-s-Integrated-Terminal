# -*- coding: utf-8 -*-
"""安卓端课程资源导出与漂移自检工具：保持 Android resources/course_*.json 与桌面课程模块严格同步。

用法：
    python -m course.export_android_resources --check   # 校验桌面与安卓课程资源是否一致
    python -m course.export_android_resources --write   # 从桌面模块重新生成 course_catalog.json / course_outlines.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .course_registry import get_course_registry
from .english_stages import ENG_STAGES, ENG_UNITS
from .gaokao_biology import GAOKAO_BIOLOGY_MODULES
from .gaokao_chemistry import GAOKAO_CHEMISTRY_MODULES
from .gaokao_chinese import GAOKAO_CHINESE_MODULES
from .gaokao_english import GAOKAO_ENGLISH_MODULES
from .gaokao_physics import GAOKAO_PHYSICS_MODULES
from .literature_stages import LIT_STAGES, LIT_UNITS
from .music_stages import ALL_UNITS, MUSIC_STAGES
from .stage0_content import STAGE0_CONTENT
from .oep_math import GAOKAO_MATH_MODULES

_GAOKAO_MODULES_BY_ID: dict[str, tuple[dict[str, Any], ...]] = {
    "oep": GAOKAO_MATH_MODULES,
    "physics": GAOKAO_PHYSICS_MODULES,
    "chinese": GAOKAO_CHINESE_MODULES,
    "chemistry": GAOKAO_CHEMISTRY_MODULES,
    "biology": GAOKAO_BIOLOGY_MODULES,
    "gaokao_english": GAOKAO_ENGLISH_MODULES,
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _android_res_dir(repo_root: str | Path | None = None) -> Path:
    base = Path(repo_root) if repo_root is not None else _repo_root()
    return base / "Android version" / "app" / "src" / "main" / "resources"


def build_course_catalog() -> dict[str, Any]:
    """根据桌面课程注册表与各学科定义构造 course_catalog.json。"""
    reg = get_course_registry()
    courses_out = [
        {
            "id": d.id,
            "name": d.name,
            "short_label": d.short_label,
            "description": d.description,
            "category": d.category,
            "optional": bool(d.optional),
            "default_enabled": bool(d.default_enabled),
            "supports_tracks": list(d.supports_tracks),
            "order": int(d.order),
        }
        for d in reg.list_all()
    ]

    def _stage_rows(stages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "stage": int(s["stage"]),
                "title": str(s.get("title") or ""),
                "summary": str(s.get("summary") or s.get("subtitle") or ""),
            }
            for s in stages
        ]

    curricula: dict[str, Any] = {
        "music": {
            "kind": "staged",
            "stages": _stage_rows(MUSIC_STAGES),
            "units": [
                {
                    "id": str(u["id"]),
                    "title": str(u.get("title") or ""),
                    "summary": str(u.get("summary") or ""),
                    "target_bpm": int(u.get("target_bpm") or 60),
                    "skills": list(u.get("skills") or []),
                    "stage": int(u.get("stage") if "stage" in u else str(u["id"]).split(".")[0]),
                }
                for u in ALL_UNITS
            ],
        },
        "literature": {
            "kind": "staged",
            "stages": _stage_rows(LIT_STAGES),
            "units": [
                {
                    "id": str(u["id"]),
                    "title": str(u.get("title") or ""),
                    "summary": str(u.get("objective") or u.get("summary") or ""),
                    "lens": str(u.get("lens") or ""),
                    "skills": list(u.get("skills") or []),
                    "stage": int(u.get("stage") if "stage" in u else str(u["id"]).split(".")[0]),
                }
                for u in LIT_UNITS
            ],
        },
        "english": {
            "kind": "staged",
            "stages": _stage_rows(ENG_STAGES),
            "units": [
                {
                    "id": str(u["id"]),
                    "title": str(u.get("title") or ""),
                    "summary": str(u.get("summary") or u.get("objective") or ""),
                    "skills": list(u.get("skills") or []),
                    "stage": int(u.get("stage") if "stage" in u else str(u["id"]).split(".")[0]),
                }
                for u in ENG_UNITS
            ],
        },
    }

    for cid, mods in _GAOKAO_MODULES_BY_ID.items():
        curricula[cid] = {
            "kind": "modular",
            "modules": [
                {
                    "id": str(m["id"]),
                    "title": str(m.get("name") or ""),
                    "outline": str(m.get("scope") or ""),
                    "prerequisites": list(m.get("prerequisites") or []),
                    "teaching_focus": str(m.get("teaching_focus") or ""),
                    "must_memorize": list(m.get("must_memorize") or []),
                }
                for m in mods
            ],
        }

    return {"courses": courses_out, "curricula": curricula}


def build_course_outlines() -> dict[str, Any]:
    """根据内置三科构造 course_outlines.json。"""
    cat = build_course_catalog()["curricula"]
    out: dict[str, Any] = {}
    for cid in ("music", "literature", "english"):
        out[cid] = {
            "stages": cat[cid]["stages"],
            "units": {u["id"]: {"title": u["title"], "summary": u["summary"]} for u in cat[cid]["units"]},
        }
    return out


def verify_android_resources(repo_root: str | Path | None = None) -> list[str]:
    """校验桌面课程定义与 Android resources/course_*.json 是否发生漂移，返回差异列表（空表示一致）。"""
    res_dir = _android_res_dir(repo_root)
    if not res_dir.is_dir():
        return []
    errors: list[str] = []
    expected_cat = build_course_catalog()

    stage0_path = res_dir / "course_stage0.json"
    if not stage0_path.is_file():
        errors.append("缺少 Android course_stage0.json")
    else:
        try:
            stage0 = json.loads(stage0_path.read_text(encoding="utf-8"))
            if stage0 != _build_stage0_export():
                errors.append("course_stage0.json 与桌面 Stage 0 试学内容漂移")
        except Exception as exc:
            errors.append(f"course_stage0.json 解析失败: {exc}")

    cat_path = res_dir / "course_catalog.json"
    if not cat_path.is_file():
        errors.append("缺少 Android course_catalog.json")
        return errors
    actual_cat = json.loads(cat_path.read_text(encoding="utf-8"))

    exp_courses = {c["id"]: c for c in expected_cat["courses"]}
    act_courses = {c["id"]: c for c in (actual_cat.get("courses") or []) if isinstance(c, dict)}
    if set(exp_courses) != set(act_courses):
        errors.append(f"course_catalog.json 学科集合不一致: desktop={sorted(exp_courses)} android={sorted(act_courses)}")
    else:
        for cid, ec in exp_courses.items():
            ac = act_courses[cid]
            for fld in ("name", "short_label", "supports_tracks", "default_enabled"):
                if ec.get(fld) != ac.get(fld):
                    errors.append(f"course_catalog.json 学科 {cid} 字段 {fld} 漂移: desktop={ec.get(fld)!r} android={ac.get(fld)!r}")

    act_cur = actual_cat.get("curricula") or {}
    for cid in ("music", "literature", "english"):
        exp_u = [u["id"] for u in expected_cat["curricula"][cid]["units"]]
        act_u = [u["id"] for u in (act_cur.get(cid) or {}).get("units") or []]
        if exp_u != act_u:
            errors.append(f"course_catalog.json {cid} 单元列表漂移: desktop={len(exp_u)} android={len(act_u)}")

    for cid, mods in _GAOKAO_MODULES_BY_ID.items():
        exp_m = [
            (
                str(m["id"]),
                str(m.get("name") or ""),
                str(m.get("scope") or ""),
                list(m.get("prerequisites") or []),
                str(m.get("teaching_focus") or ""),
                list(m.get("must_memorize") or []),
            )
            for m in mods
        ]
        act_m = [
            (
                str(m.get("id")),
                str(m.get("title") or ""),
                str(m.get("outline") or ""),
                list(m.get("prerequisites") or []),
                str(m.get("teaching_focus") or ""),
                list(m.get("must_memorize") or []),
            )
            for m in (act_cur.get(cid) or {}).get("modules") or []
        ]
        if exp_m != act_m:
            errors.append(f"course_catalog.json 高考学科 {cid} 模块内容漂移: desktop={len(exp_m)} android={len(act_m)}")

    # 核对乐理、演奏、语言三份静态题库是否覆盖全部 20 单元，以及 course_outlines.json 存在且有效
    outlines_path = res_dir / "course_outlines.json"
    if not outlines_path.is_file():
        errors.append("缺少 Android course_outlines.json")
    else:
        try:
            odata = json.loads(outlines_path.read_text(encoding="utf-8"))
            if not isinstance(odata, dict) or not odata:
                errors.append("course_outlines.json 内容为空或格式非法")
        except Exception as exc:
            errors.append(f"course_outlines.json 解析失败: {exc}")

    expected_music_ids = {u["id"] for u in ALL_UNITS}
    for fname in ("course_theory.json", "course_performance.json"):
        p = res_dir / fname
        if not p.is_file():
            errors.append(f"缺少 Android {fname}")
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        missing = sorted(expected_music_ids - set(data.keys()))
        if missing:
            errors.append(f"{fname} 缺少单元: {missing}")

    lang_path = res_dir / "course_language.json"
    if not lang_path.is_file():
        errors.append("缺少 Android course_language.json")
    else:
        ldata = json.loads(lang_path.read_text(encoding="utf-8"))
        for key in ("english", "writing", "reading"):
            if key not in ldata:
                errors.append(f"course_language.json 缺少键: {key}")

    return errors


def _build_stage0_export() -> dict[str, Any]:
    """构建 course_stage0.json，并附带 Stage 0 启蒙曲库乐谱供安卓端实时 MIDI 演奏。"""
    import copy
    from .music_repertoire import list_stage_repertoire, load_repertoire_exercise
    from .practice_spec import export_practice_specs

    payload = copy.deepcopy(STAGE0_CONTENT)
    exported = export_practice_specs()
    payload["practice_modes"] = exported["modes"]
    payload["practice_specs"] = exported["specs"]
    music = payload.get("music")
    if isinstance(music, dict):
        rep_out: list[dict[str, Any]] = []
        for meta in list_stage_repertoire():
            if int(meta.get("stage", 0)) != 0:
                continue
            pid = str(meta.get("id") or "")
            ex = load_repertoire_exercise(pid, start_measure=1, num_measures=16)
            if not ex:
                continue
            rep_out.append({
                "id": pid,
                "title": str(meta.get("title_zh") or ex.get("title") or pid),
                "composer": str(meta.get("composer") or ""),
                "clef": str(ex.get("clef") or "grand"),
                "time_sig": str(ex.get("time_sig") or "4/4"),
                "target_bpm": int(ex.get("target_bpm") or 64),
                "tips": str(ex.get("tips") or ""),
                "notes": [n for n in (ex.get("notes") or []) if isinstance(n, dict)],
            })
        music["repertoire"] = rep_out
    return payload


def write_android_resources(repo_root: str | Path | None = None) -> list[str]:
    """将桌面课程目录写入 Android resources/course_catalog.json 与 course_outlines.json。"""
    res_dir = _android_res_dir(repo_root)
    res_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for fname, payload in (
        ("course_catalog.json", build_course_catalog()),
        ("course_outlines.json", build_course_outlines()),
        ("course_stage0.json", _build_stage0_export()),
    ):
        target = res_dir / fname
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(str(target))
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导出或校验 Android 课程资源 JSON。")
    parser.add_argument("--write", action="store_true", help="重新生成 course_catalog.json 与 course_outlines.json")
    parser.add_argument("--check", action="store_true", help="仅校验漂移（默认行为）")
    args = parser.parse_args(argv)
    if args.write:
        for p in write_android_resources():
            print(f"wrote {p}")
    errs = verify_android_resources()
    if errs:
        for e in errs:
            print(f"[DRIFT] {e}", file=sys.stderr)
        return 1
    print("android course resources OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
