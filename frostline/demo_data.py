"""Original fictional demo progress for Frostline's install-and-open experience.

Every chapter, stage code, name, rating and timestamp below is invented for this
project. This module does not read game files, MAA runs or any external source.
The UI labels snapshots from here as a demo; they must never be presented as
real player progress.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

DEMO_NOTICE = "原创演示 · 虚构进度，不是你的游戏记录"
DEMO_SOURCE = "demo-original-fiction-v1"

SECOND = 1.0
MINUTE = 60.0
HOUR = 3600.0
DAY = 86400.0


def _utc(now: float, offset_seconds: float = 0.0) -> str:
    return datetime.fromtimestamp(now + offset_seconds, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _variant(now: float, code: str, mode: str, spec: tuple[str, int | None, int, float] | None) -> dict[str, Any] | None:
    if spec is None:
        return None
    state, stars, attempts, offset = spec
    stage_id = "demo_" + code.lower().replace("-", "_")
    if mode == "raid":
        stage_id += "_raid"
    elif mode == "hard":
        stage_id += "_hard"
    elif mode == "extra":
        stage_id += "_extra"
    result: dict[str, Any] = {
        "stage_id": stage_id,
        "cleared": False,
        "stars": None,
        "attempts": 0,
        "last_attempt_at": None,
        "last_attempt_status": None,
        "last_success_at": None,
        "source": None,
    }
    at = _utc(now, offset)
    if state == "cleared":
        result.update(
            cleared=True,
            stars=stars,
            attempts=attempts,
            last_success_at=at,
            last_attempt_at=at if attempts > 0 else None,
            last_attempt_status="cleared" if attempts > 0 else None,
            source=DEMO_SOURCE,
        )
    elif state in ("failed", "unknown"):
        result.update(
            attempts=max(1, attempts),
            last_attempt_at=at,
            last_attempt_status=state,
            source=DEMO_SOURCE,
        )
    elif state == "pending":
        result.update(attempts=attempts, last_attempt_status="unknown" if attempts else None, last_attempt_at=at if attempts else None, source=DEMO_SOURCE if attempts else None)
    else:
        raise ValueError(f"unknown demo state: {state}")
    return result


def _category_for(section: str, mode: str) -> str:
    if mode == "raid":
        return "raid"
    if mode == "hard":
        return "hard"
    if mode == "extra":
        return "extra"
    return {"main": "combat", "ex": "combat", "story": "story", "tutorial": "tutorial", "interlude": "interlude"}.get(section, "other")


def _chapter(now: float, spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (detail, summary). The detail adds current/sections to the summary."""
    key = str(spec["key"])
    kind = str(spec["kind"])
    stages_by_code: dict[str, dict[str, Any]] = {}
    section_order = ["main", "ex", "interlude", "story", "tutorial", "extra", "other"]
    sections: dict[str, list[dict[str, Any]]] = {name: [] for name in section_order}
    totals: dict[str, list[int]] = {}
    cleared_entries = 0
    run_count = 0
    has_records = False
    for stage_spec in spec["stages"]:
        code = str(stage_spec["code"])
        section = str(stage_spec["section"])
        stage: dict[str, Any] = {
            "code": code,
            "name": str(stage_spec["name"]),
            "section": section,
            "normal": None,
            "raid": None,
            "hard": None,
            "extras": [],
            "current": None,
        }
        for mode in ("normal", "raid", "hard"):
            variant = _variant(now, code, mode, stage_spec.get(mode))
            stage[mode] = variant
            if variant is None:
                continue
            category = _category_for(section, mode)
            bucket = totals.setdefault(category, [0, 0])
            bucket[0] += 1
            if variant["cleared"]:
                bucket[1] += 1
                cleared_entries += 1
            run_count += int(variant["attempts"])
            if variant["cleared"] or variant["attempts"]:
                has_records = True
        for extra_index, extra_spec in enumerate(stage_spec.get("extras", []), start=1):
            variant = _variant(now, f"{code}-X{extra_index}", "extra", extra_spec)
            if variant is None:
                continue
            stage["extras"].append(variant)
            bucket = totals.setdefault("extra", [0, 0])
            bucket[0] += 1
            if variant["cleared"]:
                bucket[1] += 1
                cleared_entries += 1
            run_count += int(variant["attempts"])
            if variant["cleared"] or variant["attempts"]:
                has_records = True
        sections[section].append(stage)
        stages_by_code[code] = stage

    current: dict[str, Any] | None = None
    current_spec = spec.get("current")
    if current_spec:
        stage = stages_by_code[current_spec["code"]]
        mode = str(current_spec["mode"])
        variant = stage[mode]
        assert variant is not None
        stage["current"] = {"mode": mode, "cleared": bool(variant["cleared"]), "attempts": int(variant["attempts"])}
        current = {
            "chapter_key": key,
            "code": stage["code"],
            "name": stage["name"],
            "mode": mode,
            "at": variant["last_attempt_at"] or variant["last_success_at"],
            "run_id": "demo-" + key + "-" + stage["code"].lower().replace("-", "_") + "-" + mode,
            "attempts": int(variant["attempts"]),
            "cleared": bool(variant["cleared"]),
            "cleared_at": variant["last_success_at"] if variant["cleared"] else None,
            "cleared_source": DEMO_SOURCE if variant["cleared"] else None,
            "attempt_status": variant["last_attempt_status"] or ("cleared" if variant["cleared"] else None),
            "stars": variant["stars"],
        }

    order = ["combat", "raid", "hard", "story", "tutorial", "interlude", "extra", "other"]
    categories = [{"key": name, "total": totals[name][0], "cleared": totals[name][1]} for name in order if name in totals]
    entry_count = sum(bucket[0] for bucket in totals.values())
    summary: dict[str, Any] = {
        "key": key,
        "kind": kind,
        "title": str(spec["title"]),
        "prefix": str(spec.get("prefix") or ""),
        "chapter_number": spec.get("chapter_number"),
        "node_count": len(spec["stages"]),
        "entry_count": entry_count,
        "cleared_entries": cleared_entries,
        "has_records": has_records,
        "categories": categories,
    }
    detail = {**summary, "current": current, "sections": [{"key": name, "stages": sections[name]} for name in section_order if sections[name]]}
    return detail, summary


def _chapter_specs() -> list[dict[str, Any]]:
    """Fictional original setting: an icy expedition fleet logs its training run."""
    return [
        {
            "key": "demo_aurora", "kind": "activity", "title": "极光航线", "prefix": "AUR",
            "stages": [
                {"code": "AUR-01", "name": "灯塔初醒", "section": "main", "normal": ("cleared", 3, 1, -9 * DAY)},
                {"code": "AUR-02", "name": "浮冰回声", "section": "main", "normal": ("cleared", 3, 1, -8 * DAY)},
                {"code": "AUR-03", "name": "烈风观测", "section": "main", "normal": ("cleared", 2, 2, -7 * DAY)},
                {"code": "AUR-04", "name": "雪线折返", "section": "main", "normal": ("cleared", 3, 1, -6 * DAY)},
                {"code": "AUR-05", "name": "蓝色潮汐", "section": "main", "normal": ("cleared", 3, 1, -5 * DAY)},
                {"code": "AUR-06", "name": "深夜泊位", "section": "main", "normal": ("failed", None, 1, -2 * HOUR)},
                {"code": "AUR-EX-01", "name": "逆光航标", "section": "ex", "normal": ("cleared", 3, 1, -4 * DAY), "raid": ("cleared", None, 1, -3 * DAY)},
                {"code": "AUR-EX-02", "name": "断层回廊", "section": "ex", "normal": ("cleared", 3, 1, -4 * DAY), "raid": ("cleared", None, 1, -2 * DAY)},
                {"code": "AUR-EX-03", "name": "镜面雪谷", "section": "ex", "normal": ("cleared", 3, 1, -3 * DAY), "raid": ("cleared", None, 1, -DAY)},
                {"code": "AUR-EX-04", "name": "极夜尽头", "section": "ex", "normal": ("cleared", 3, 1, -15 * MINUTE), "raid": ("failed", None, 2, -45 * MINUTE)},
                {"code": "AUR-ST-01", "name": "航行日志·启程", "section": "story", "normal": ("cleared", None, 0, -9 * DAY)},
                {"code": "AUR-ST-02", "name": "航行日志·极光", "section": "story", "normal": ("cleared", None, 0, -5 * DAY)},
                {"code": "AUR-TR-01", "name": "罗盘校准", "section": "tutorial", "normal": ("cleared", None, 0, -10 * DAY)},
            ],
            "current": {"code": "AUR-EX-04", "mode": "normal"},
        },
        {
            "key": "demo_tide", "kind": "activity", "title": "潮汐档案", "prefix": "TID",
            "stages": [
                {"code": "TID-01", "name": "退潮之后", "section": "main", "normal": ("cleared", 3, 1, -12 * DAY)},
                {"code": "TID-02", "name": "沉船坐标", "section": "main", "normal": ("cleared", 2, 2, -11 * DAY)},
                {"code": "TID-03", "name": "远海观测", "section": "main", "normal": ("failed", None, 1, -50 * MINUTE)},
                {"code": "TID-EX-01", "name": "暗礁边缘", "section": "ex", "normal": ("cleared", 3, 1, -10 * DAY), "raid": ("cleared", None, 1, -9 * DAY)},
            ],
            "current": {"code": "TID-03", "mode": "normal"},
        },
        {
            "key": "demo_frost", "kind": "activity", "title": "霜原来信", "prefix": "FRM",
            "stages": [
                {"code": "FRM-01", "name": "初雪邮戳", "section": "main", "normal": ("cleared", 3, 1, -20 * DAY)},
                {"code": "FRM-02", "name": "冰封驿站", "section": "main", "normal": ("cleared", 3, 1, -19 * DAY)},
                {"code": "FRM-03", "name": "白夜投递", "section": "main", "normal": ("cleared", 2, 1, -18 * DAY)},
                {"code": "FRM-EX-01", "name": "寒潮终点", "section": "ex", "normal": ("cleared", 3, 1, -17 * DAY), "raid": ("unknown", None, 1, -16 * DAY)},
            ],
            "current": {"code": "FRM-EX-01", "mode": "normal"},
        },
        {
            "key": "demo_main_01", "kind": "mainline", "title": "启程篇", "prefix": "M1", "chapter_number": 1,
            "stages": [
                {"code": "LUM-01", "name": "晨雾渡口", "section": "main", "normal": ("cleared", 3, 1, -28 * DAY)},
                {"code": "LUM-02", "name": "旧站信号", "section": "main", "normal": ("cleared", 3, 1, -27 * DAY)},
                {"code": "LUM-03", "name": "高架遗迹", "section": "main", "normal": ("cleared", 2, 2, -26 * DAY)},
                {"code": "LUM-04", "name": "未名岔路", "section": "main", "normal": ("cleared", 3, 1, -25 * DAY)},
            ],
            "current": {"code": "LUM-04", "mode": "normal"},
        },
        {
            "key": "demo_main_02", "kind": "mainline", "title": "远岸篇", "prefix": "M2", "chapter_number": 2,
            "stages": [
                {"code": "LUM-05", "name": "雾海站台", "section": "main", "normal": ("pending", None, 0, 0)},
                {"code": "LUM-06", "name": "断桥回望", "section": "main", "normal": ("pending", None, 0, 0)},
                {"code": "LUM-07", "name": "长夜灯塔", "section": "main", "normal": ("pending", None, 0, 0)},
                {"code": "LUM-08", "name": "彼岸晨光", "section": "main", "normal": ("pending", None, 0, 0)},
            ],
        },
    ]


def build_demo_state(selected_chapter: str | None = None, now: float | None = None) -> dict[str, Any]:
    """Build a ProgressStore-compatible state document using only fictional data."""
    stamp = float(datetime.now(timezone.utc).timestamp() if now is None else now)
    specs = _chapter_specs()
    details: dict[str, dict[str, Any]] = {}
    summaries: dict[str, dict[str, Any]] = {}
    for spec in specs:
        detail, summary = _chapter(stamp, spec)
        details[summary["key"]] = detail
        summaries[summary["key"]] = summary
    current_key = "demo_aurora"
    selected = selected_chapter if selected_chapter in details else current_key
    events = [summaries[spec["key"]] for spec in specs if spec["kind"] == "activity"]
    mainline = [summaries[spec["key"]] for spec in specs if spec["kind"] == "mainline"]
    total_entries = sum(summary["entry_count"] for summary in summaries.values())
    run_count = 0
    for detail in details.values():
        for section in detail["sections"]:
            for stage in section["stages"]:
                for mode in ("normal", "raid", "hard"):
                    variant = stage.get(mode)
                    if variant:
                        run_count += int(variant["attempts"])
                run_count += sum(int(extra["attempts"]) for extra in stage.get("extras", []))
    overview_meta = {
        "total_entries": total_entries,
        "total_chapters": len(events) + len(mainline),
        "mainline_chapters": len(mainline),
        "activity_chapters": len(events),
        "other_entries": 0,
        "run_count": run_count,
        "demo": True,
    }
    return {
        "generated_at": _utc(stamp),
        "source_mode": "demo",
        "demo_notice": DEMO_NOTICE,
        "current_chapter_key": current_key,
        "selected_chapter_key": selected,
        "overview": overview_meta,
        "chapters": {"events": events, "mainline": mainline},
        "current_chapter": summaries[current_key],
        "chapter": details[selected],
        "sources": {
            "stage_table": "内置原创演示数据集（虚构）",
            "runtime": "未读取本机运行记录",
            "manual_state": "不适用",
            "manual_state_present": False,
        },
        "warnings": [],
    }


def build_demo_snapshot(selected: str | None = None, real_problem: str | None = None, now: float | None = None) -> dict[str, Any]:
    """Build the worker snapshot shape consumed by the desktop UI."""
    stamp = float(datetime.now(timezone.utc).timestamp() if now is None else now)
    base = build_demo_state(None, stamp)
    selected_valid = selected if selected in {item["key"] for group in base["chapters"].values() for item in group} else None
    chosen = base if selected_valid is None else build_demo_state(selected_valid, stamp)
    return {
        "overview": base,
        "chapter": chosen,
        "selected_requested": selected,
        "selected_key": chosen["chapter"]["key"],
        "loaded_at": stamp,
        "generated_at": chosen["generated_at"],
        "guard_warnings": [],
        "source_mode": "demo",
        "demo_notice": DEMO_NOTICE,
        "real_problem": real_problem,
    }
