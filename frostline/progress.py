"""Read Arknights chapter/stage progress from local game data and MAA runs.

This is a Python port of the DSH plugin reader. It is read-only: the desktop
app never modifies game data, run results, or the manual state file.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

def _find_workspace_root(project_dir: Path | str, max_levels: int = 5) -> Path | None:
    """Find a nearby complete checkout layout, bounded to a few ancestor levels."""
    workspace = Path(project_dir).resolve().parent
    for _ in range(max_levels):
        if workspace == workspace.parent:
            break
        if (workspace / "data" / "stage_table.json").is_file() and (workspace / "maa-agent" / ".runtime").is_dir():
            return workspace
        workspace = workspace.parent
    return None


def default_data_paths(project_dir: Path | None = None) -> dict[str, str]:
    """Resolve per-user or source-checkout data paths without workstation constants."""
    configured_home = os.environ.get("MAA2_HOME", "").strip()
    if configured_home:
        root = Path(configured_home).expanduser().resolve()
        return {
            "stage_table_path": os.environ.get("ARK_STAGE_TABLE") or str(root / "stage_table.json"),
            "runtime_dir": os.environ.get("ARK_RUNTIME_DIR") or str(root / "runtime"),
            "manual_state_path": os.environ.get("ARK_MANUAL_STATE") or str(root / "ark-progress-state.json"),
            "chapter_titles_file": str(root / "chapter-titles.json"),
        }
    project = Path(project_dir).resolve() if project_dir else Path(__file__).resolve().parent
    # Installed portable copies can sit several levels below a local checkout.
    # Only a complete, explicit workspace layout is auto-detected; never scan
    # arbitrary files or unrelated ancestor folders.
    workspace = _find_workspace_root(project)
    if workspace is not None:
        return {
            "stage_table_path": os.environ.get("ARK_STAGE_TABLE") or str(workspace / "data" / "stage_table.json"),
            "runtime_dir": os.environ.get("ARK_RUNTIME_DIR") or str(workspace / "maa-agent" / ".runtime"),
            "manual_state_path": os.environ.get("ARK_MANUAL_STATE") or str(workspace / "ark-progress-state.json"),
            "chapter_titles_file": str(workspace / "arknights-progress" / "data" / "chapter-titles.json"),
        }
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(local) / "Maa2" if local else Path.home() / ".maa2"
    return {
        "stage_table_path": os.environ.get("ARK_STAGE_TABLE") or str(root / "stage_table.json"),
        "runtime_dir": os.environ.get("ARK_RUNTIME_DIR") or str(root / "runtime"),
        "manual_state_path": os.environ.get("ARK_MANUAL_STATE") or str(root / "ark-progress-state.json"),
        "chapter_titles_file": str(root / "chapter-titles.json"),
    }


# Optional user-supplied titles only. No wiki/game title table is bundled.
DEFAULT_CHAPTER_TITLES: dict[str, str] = {}
MAIN_TYPES = {"MAIN", "SUB", "SPECIAL_STORY"}
MAIN_ZONE_RE = re.compile(r"^(?:main_\d+|act\d+mainss_zone\d+)$")
MAIN_NUMBER_RE = re.compile(r"^main_(\d+)$")
ACTIVITY_SECTION_ORDER = ["main", "ex", "story", "tutorial", "extra", "other"]
MAINLINE_SECTION_ORDER = ["main", "extra", "interlude", "tutorial", "other"]
CATEGORY_ORDER = ["combat", "raid", "hard", "story", "tutorial", "interlude", "extra", "other"]
CATEGORY_FOR_SECTION = {
    "main": "combat",
    "ex": "combat",
    "story": "story",
    "tutorial": "tutorial",
    "extra": "extra",
    "interlude": "interlude",
    "other": "other",
}


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_title_map(path: Any) -> dict[str, str]:
    """Load the shared activity-prefix -> official activity name table."""
    try:
        data = json.loads(Path(str(path)).read_text(encoding="utf-8"))
        titles = data.get("titles") if isinstance(data, dict) else None
        if not isinstance(titles, dict):
            return {}
        return {
            str(key): str(value)
            for key, value in titles.items()
            if isinstance(key, str) and isinstance(value, str) and value.strip()
        }
    except (OSError, ValueError, TypeError):
        return {}


def _entry_name(stage: dict[str, Any], code: str) -> str:
    return str(stage.get("name") or code)


def activity_key(stage_id: str) -> str | None:
    if not stage_id:
        return None
    base = str(stage_id)
    if base.endswith("#f#"):
        base = base[:-3]
    underscore = base.find("_")
    return base[:underscore] if underscore > 0 else base


def chapter_of(stage: dict[str, Any]) -> tuple[str, str] | None:
    stage_type = stage.get("stageType") or ""
    if stage_type == "ACTIVITY":
        key = activity_key(stage.get("stageId"))
        return (key, "activity") if key else None
    if stage_type in MAIN_TYPES and MAIN_ZONE_RE.match(stage.get("zoneId") or ""):
        return str(stage["zoneId"]), "mainline"
    return None


def _section_of(stage: dict[str, Any], chapter_kind: str) -> str:
    code = str(stage.get("code") or stage.get("stageId") or "")
    if chapter_kind == "activity":
        base = str(stage.get("stageId") or "")
        if base.endswith("#f#"):
            base = base[:-3]
        if re.search(r"_ex\d+", base, re.I) or "-EX-" in code.upper():
            return "ex"
        if re.search(r"_st\d+", base, re.I) or "-ST-" in code.upper():
            return "story"
        if re.search(r"_tr\d+", base, re.I) or "-TR-" in code.upper():
            return "tutorial"
        if re.search(r"_sp\d+", base, re.I):
            return "other"
        if re.search(r"_\d+", base):
            return "main"
        return "other"
    if re.match(r"TR-", code, re.I):
        return "tutorial"
    if stage.get("stageType") == "SUB":
        return "extra"
    if stage.get("stageType") == "SPECIAL_STORY":
        return "interlude"
    if stage.get("stageType") == "MAIN":
        return "main"
    return "other"


def _variant_of(stage: dict[str, Any], chapter_kind: str) -> str:
    difficulty = stage.get("difficulty") or "NORMAL"
    if difficulty == "FOUR_STAR":
        return "raid" if chapter_kind == "activity" else "hard"
    if difficulty == "SIX_STAR":
        return "extra"
    return "normal"


def _code_prefix(code: str) -> str:
    dash = code.find("-")
    return code[:dash] if dash > 0 else code


def _category_of(entry: dict[str, Any]) -> str:
    if entry["variant"] == "raid":
        return "raid"
    if entry["variant"] == "hard":
        return "hard"
    if entry["variant"] == "extra":
        return "extra"
    return CATEGORY_FOR_SECTION.get(entry["section"], "other")


def _mainline_number(key: str, nodes: list[dict[str, Any]]) -> int | None:
    match = MAIN_NUMBER_RE.match(key)
    if match:
        return int(match.group(1))
    for node in nodes:
        match = re.match(r"^(\d+)-", node["code"])
        if match:
            return int(match.group(1))
    return None


@dataclass
class StageData:
    entries: list[dict[str, Any]]
    by_id: dict[str, dict[str, Any]]
    chapters: dict[str, dict[str, Any]]
    total_entries: int
    other_entry_count: int
    config: dict[str, Any]


def _title_for(chapter: dict[str, Any], config: dict[str, Any]) -> str:
    titles = config.get("chapter_titles") or {}
    if chapter["kind"] == "mainline":
        if chapter["key"] in titles:
            return str(titles[chapter["key"]])
        number = chapter.get("chapter_number")
        if number == 0:
            return "序章"
        if number is not None:
            return f"第{number}章"
        return "主线篇章"
    if chapter["key"] in titles:
        return str(titles[chapter["key"]])
    return f"活动 {chapter.get('prefix') or chapter['key']}"


def build_stage_data(table: dict[str, Any], config: dict[str, Any]) -> StageData:
    raw_stages = table.get("stages") if isinstance(table, dict) else None
    if not isinstance(raw_stages, dict):
        raw_stages = {}
    entries: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    chapters: dict[str, dict[str, Any]] = {}
    total_entries = 0
    other_entries = 0

    for table_key, raw in raw_stages.items():
        if not isinstance(raw, dict):
            continue
        total_entries += 1
        stage = dict(raw)
        stage_id = str(stage.get("stageId") or table_key)
        stage["stageId"] = stage_id
        chapter_info = chapter_of(stage)
        if chapter_info is None:
            other_entries += 1
            continue
        chapter_key, chapter_kind = chapter_info
        code = str(stage.get("code") or stage_id)
        section = _section_of(stage, chapter_kind)
        variant = _variant_of(stage, chapter_kind)
        entry = {
            "stage_id": stage_id,
            "code": code,
            "name": _entry_name(stage, code),
            "section": section,
            "variant": variant,
            "chapter_key": chapter_key,
            "chapter_kind": chapter_kind,
        }
        entry["category"] = _category_of(entry)
        entries.append(entry)
        by_id[stage_id] = entry
        chapter = chapters.setdefault(
            chapter_key,
            {
                "key": chapter_key,
                "kind": chapter_kind,
                "nodes": {},
                "entries": [],
                "entry_count": 0,
                "category_totals": {},
                "chapter_number": None,
            },
        )
        chapter["entries"].append(entry)
        chapter["entry_count"] += 1
        category = entry["category"]
        chapter["category_totals"][category] = chapter["category_totals"].get(category, 0) + 1

        node = chapter["nodes"].setdefault(
            code,
            {
                "code": code,
                "name": entry["name"],
                "section": entry["section"],
                "normal": None,
                "raid": None,
                "hard": None,
                "extras": [],
            },
        )
        if not node.get("name"):
            node["name"] = entry["name"]
        if variant == "normal":
            if node["normal"] is None:
                node["normal"] = entry
        elif variant == "raid":
            if node["raid"] is None:
                node["raid"] = entry
        elif variant == "hard":
            if node["hard"] is None:
                node["hard"] = entry
        else:
            node["extras"].append(entry)

    for chapter in chapters.values():
        nodes = sorted(chapter["nodes"].values(), key=lambda n: n["code"])
        chapter["nodes_array"] = nodes
        chapter["node_count"] = len(nodes)
        chapter["prefix"] = _code_prefix(nodes[0]["code"]) if nodes else ""
        if chapter["kind"] == "mainline":
            chapter["chapter_number"] = _mainline_number(chapter["key"], nodes)
        chapter["title"] = _title_for(chapter, config)
        del chapter["nodes"]

    return StageData(entries, by_id, chapters, total_entries, other_entries, config)


def _parse_time(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def _summarize_run(run_id: str, result: dict[str, Any], fallback_mtime: float) -> dict[str, Any]:
    context = result.get("context") if isinstance(result.get("context"), dict) else {}
    before = result.get("before") if isinstance(result.get("before"), dict) else {}
    after = result.get("after") if isinstance(result.get("after"), dict) else {}
    before_text = str(before.get("recognized_text") or "")
    after_text = str(after.get("recognized_text") or "")
    stage_id = context.get("stage_id")

    attempt_at = (
        _parse_time(after.get("observed_at"))
        or _parse_time(before.get("observed_at"))
        or fallback_mtime
    )
    declared_mode = context.get("mode")
    mode = (
        declared_mode
        if declared_mode in ("normal", "raid", "hard")
        else "raid" if "开始突袭" in before_text else "hard" if "磨难" in before_text else "normal"
    )
    failed = (
        result.get("game_result") == "failed"
        or after.get("state") == "failure"
        or bool(re.search(r"任务失败|MISSION\s*FAILED", after_text, re.I))
    )
    post_battle_story = (
        not failed
        and result.get("executor") == "completed"
        and after.get("state") not in ("settlement", "stage_ready")
        and bool(re.search(r"自动\s*OFF|跳过|SKIP", after_text, re.I))
    )
    cleared = (
        result.get("game_result") == "full_clear"
        or post_battle_story
        or (
            not failed
            and result.get("executor") == "completed"
            and after.get("state") == "settlement"
            and bool(re.search(r"行动结束|MISSION\s*RESULTS", after_text, re.I))
        )
    )
    status = "cleared" if cleared else "failed" if failed else "unknown"
    stars = after.get("stars") if isinstance(after.get("stars"), (int, float)) else None
    return {
        "run_id": run_id,
        "stage_id": stage_id,
        "mode": mode,
        "status": status,
        "stars": stars,
        "attempt_at": attempt_at,
        "at": _iso_from_ts(attempt_at),
        "executor": result.get("executor"),
        "game_result": result.get("game_result"),
        "after_state": after.get("state"),
    }


def _empty_status() -> dict[str, Any]:
    return {
        "cleared": False,
        "attempts": 0,
        "last_attempt_at": None,
        "last_attempt_status": None,
        "last_success_at": None,
        "stars": None,
        "source": None,
    }


class ProgressStore:
    """Caches expensive JSON reads and incrementally refreshes run summaries."""

    def __init__(self, config: dict[str, Any] | None = None):
        supplied = dict(config or {})
        supplied_titles = supplied.pop("chapter_titles", None)
        base = {
            **default_data_paths(),
            "fallback_chapter": "act47side",
        }
        base.update({key: value for key, value in supplied.items() if value not in (None, "")})
        titles = dict(DEFAULT_CHAPTER_TITLES)
        titles.update(load_title_map(base.get("chapter_titles_file")))
        if isinstance(supplied_titles, dict):
            titles.update({str(k): str(v) for k, v in supplied_titles.items() if isinstance(v, str)})
        base["chapter_titles"] = titles
        self.config = base
        self._stage_file: Path | None = None
        self._stage_stat: tuple[float, int] | None = None
        self._stage_data: StageData | None = None
        self._run_cache: dict[str, dict[str, Any]] = {}
        self._manual_file: Path | None = None
        self._manual_stat: tuple[float, int] | None = None
        self._manual_data: dict[str, Any] | None = None
        self._manual_warnings: list[str] = []

    def read_stage_data(self) -> StageData:
        file = Path(self.config["stage_table_path"])
        if not file.is_file():
            raise FileNotFoundError(
                f"stage_table_not_configured: 找不到关卡表 {file}；请在 config.json 的 stage_table_path、"
                "环境变量 ARK_STAGE_TABLE 或 MAA2_HOME 数据目录中提供关卡表"
            )
        stat = file.stat()
        signature = (stat.st_mtime, stat.st_size)
        if self._stage_data is not None and self._stage_stat == signature:
            return self._stage_data
        with file.open("r", encoding="utf-8") as handle:
            table = json.load(handle)
        self._stage_data = build_stage_data(table, self.config)
        self._stage_stat = signature
        self._stage_file = file
        return self._stage_data

    def read_manual_state(self) -> tuple[dict[str, Any] | None, list[str]]:
        file = Path(self.config["manual_state_path"])
        if not file.exists():
            self._manual_data = None
            self._manual_stat = None
            return None, []
        stat = file.stat()
        signature = (stat.st_mtime, stat.st_size)
        if self._manual_stat != signature:
            try:
                with file.open("r", encoding="utf-8") as handle:
                    data = json.load(handle)
                if not isinstance(data, dict):
                    raise ValueError("manual state is not a JSON object")
                self._manual_data = data
                self._manual_warnings = []
            except Exception as error:  # noqa: BLE001 - surface in the UI
                self._manual_data = None
                self._manual_warnings = [f"无法读取进度补录文件：{error}"]
            self._manual_stat = signature
        return self._manual_data, list(self._manual_warnings)

    def read_runs(self) -> tuple[list[dict[str, Any]], list[str]]:
        runs_dir = Path(self.config["runtime_dir"]) / "runs"
        warnings: list[str] = []
        if not runs_dir.is_dir():
            self._run_cache = {}
            return [], [f"找不到运行记录目录：{runs_dir}"]
        next_cache: dict[str, dict[str, Any]] = {}
        for directory in runs_dir.iterdir():
            if not directory.is_dir():
                continue
            result_file = directory / "result.json"
            try:
                stat = result_file.stat()
            except OSError:
                continue
            cached = self._run_cache.get(directory.name)
            if cached and cached["mtime"] == stat.st_mtime and cached["size"] == stat.st_size:
                next_cache[directory.name] = cached
                continue
            try:
                with result_file.open("r", encoding="utf-8") as handle:
                    result = json.load(handle)
                fact = _summarize_run(directory.name, result, stat.st_mtime)
                if not fact.get("stage_id"):
                    continue
                next_cache[directory.name] = {"mtime": stat.st_mtime, "size": stat.st_size, "fact": fact}
            except Exception:  # noqa: BLE001 - a run may be mid-write
                warnings.append(f"跳过无法解析的运行记录：{directory.name}")
        self._run_cache = next_cache
        facts = sorted(
            (item["fact"] for item in next_cache.values()),
            key=lambda f: (-f["attempt_at"], f["run_id"]),
        )
        return facts, warnings

    def build_status_map(
        self, stage_data: StageData, facts: list[dict[str, Any]], manual: dict[str, Any] | None
    ) -> dict[tuple[str, str, str], dict[str, Any]]:
        status_map: dict[tuple[str, str, str], dict[str, Any]] = {}

        def get_status(entry: dict[str, Any], mode: str) -> dict[str, Any]:
            key = (entry["chapter_key"], entry["code"], mode)
            return status_map.setdefault(key, _empty_status())

        for fact in reversed(facts):
            entry = stage_data.by_id.get(fact["stage_id"])
            if entry is None:
                continue
            status = get_status(entry, fact["mode"])
            status["attempts"] += 1
            status["last_attempt_at"] = fact["at"]
            status["last_attempt_status"] = fact["status"]
            if fact["status"] == "cleared":
                status["cleared"] = True
                status["last_success_at"] = fact["at"]
                if fact["stars"] is not None:
                    status["stars"] = fact["stars"]
                status["source"] = "runs"

        if manual and isinstance(manual.get("cleared"), dict):
            manual_time = self._manual_stat[0] if self._manual_stat else datetime.now().timestamp()
            manual_details = manual.get("details") if isinstance(manual.get("details"), dict) else {}
            for stage_id, modes in manual["cleared"].items():
                entry = stage_data.by_id.get(stage_id)
                if entry is None or not isinstance(modes, list):
                    continue
                detail = manual_details.get(stage_id)
                detail = detail if isinstance(detail, dict) else {}
                recorded_at = _parse_time(detail.get("cleared_at"))
                for mode in modes:
                    if mode != entry["variant"]:
                        continue
                    status = get_status(entry, mode)
                    status["cleared"] = True
                    status["source"] = "manual"
                    if recorded_at is not None:
                        success_iso = _iso_from_ts(recorded_at)
                        existing_at = _parse_time(status.get("last_success_at"))
                        if existing_at is None or recorded_at >= existing_at:
                            status["last_success_at"] = success_iso
                    elif not status["last_success_at"]:
                        status["last_success_at"] = _iso_from_ts(manual_time)
                    detail_stars = detail.get("stars")
                    if isinstance(detail_stars, (int, float)) and not isinstance(detail_stars, bool):
                        status["stars"] = int(detail_stars)
        return status_map

    def _manual_verified_events(
        self, stage_data: StageData, manual: dict[str, Any] | None
    ) -> list[dict[str, Any]]:
        """Return explicitly time-stamped, verified manual clears.

        The file mtime is intentionally not used for chapter selection: editing
        the file when backfilling an old activity must not make its older clears
        look like the newest activity. Only evidence-backed ``details.cleared_at``
        entries can become the current chapter.
        """
        events: list[dict[str, Any]] = []
        if not isinstance(manual, dict) or not isinstance(manual.get("cleared"), dict):
            return events
        details = manual.get("details") if isinstance(manual.get("details"), dict) else {}
        for stage_id, modes in manual["cleared"].items():
            entry = stage_data.by_id.get(stage_id)
            if entry is None or not isinstance(modes, list) or entry["variant"] not in modes:
                continue
            detail = details.get(stage_id)
            if not isinstance(detail, dict):
                continue
            at = _parse_time(detail.get("cleared_at"))
            if at is None:
                continue
            events.append(
                {
                    "stage_id": stage_id,
                    "entry": entry,
                    "mode": entry["variant"],
                    "at": at,
                    "at_iso": _iso_from_ts(at),
                }
            )
        return events

    def _summary(self, chapter: dict[str, Any], status_map: dict[tuple[str, str, str], dict[str, Any]]) -> dict[str, Any]:
        cleared_by_category: dict[str, int] = {}
        cleared_entries = 0
        has_records = False
        for entry in chapter["entries"]:
            status = status_map.get((chapter["key"], entry["code"], entry["variant"]))
            if status is None:
                continue
            if status["attempts"] > 0 or status["cleared"]:
                has_records = True
            if status["cleared"]:
                cleared_entries += 1
                cleared_by_category[entry["category"]] = cleared_by_category.get(entry["category"], 0) + 1
        categories = [
            {"key": key, "total": total, "cleared": cleared_by_category.get(key, 0)}
            for key, total in chapter["category_totals"].items()
        ]
        categories.sort(key=lambda item: CATEGORY_ORDER.index(item["key"]) if item["key"] in CATEGORY_ORDER else 99)
        return {
            "key": chapter["key"],
            "kind": chapter["kind"],
            "title": chapter["title"],
            "prefix": chapter["prefix"],
            "chapter_number": chapter.get("chapter_number"),
            "node_count": chapter["node_count"],
            "entry_count": chapter["entry_count"],
            "cleared_entries": cleared_entries,
            "has_records": has_records,
            "categories": categories,
        }

    def _variant_from_status(
        self, entry: dict[str, Any] | None, status_map: dict[tuple[str, str, str], dict[str, Any]]
    ) -> dict[str, Any] | None:
        if entry is None:
            return None
        status = status_map.get((entry["chapter_key"], entry["code"], entry["variant"]))
        return {
            "stage_id": entry["stage_id"],
            "cleared": bool(status and status["cleared"]),
            "stars": (status or {}).get("stars"),
            "attempts": (status or {}).get("attempts", 0),
            "last_attempt_at": (status or {}).get("last_attempt_at"),
            "last_attempt_status": (status or {}).get("last_attempt_status"),
            "last_success_at": (status or {}).get("last_success_at"),
            "source": (status or {}).get("source"),
        }

    def _sections(
        self,
        chapter: dict[str, Any],
        status_map: dict[tuple[str, str, str], dict[str, Any]],
        current: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        order = MAINLINE_SECTION_ORDER if chapter["kind"] == "mainline" else ACTIVITY_SECTION_ORDER
        sections: dict[str, list[dict[str, Any]]] = {}
        for node in chapter["nodes_array"]:
            row = {
                "code": node["code"],
                "name": node["name"],
                "section": node["section"],
                "normal": self._variant_from_status(node["normal"], status_map),
                "raid": self._variant_from_status(node["raid"], status_map),
                "hard": self._variant_from_status(node["hard"], status_map),
                "extras": [
                    {
                        "stage_id": entry["stage_id"],
                        "category": entry["category"],
                        **self._variant_from_status(entry, status_map),
                    }
                    for entry in node["extras"]
                ],
                "current": (
                    {
                        "mode": current["mode"],
                        "cleared": current["cleared"],
                        "attempts": current["attempts"],
                    }
                    if current and current["code"] == node["code"]
                    else None
                ),
            }
            sections.setdefault(node["section"], []).append(row)
        return [
            {"key": key, "stages": sections[key]}
            for key in order
            if key in sections
        ]

    def get_state(self, requested_chapter: str | None = None) -> dict[str, Any]:
        stage_data = self.read_stage_data()
        manual, manual_warnings = self.read_manual_state()
        facts, run_warnings = self.read_runs()
        status_map = self.build_status_map(stage_data, facts, manual)
        warnings = manual_warnings + run_warnings

        latest = facts[0] if facts else None
        latest_entry = stage_data.by_id.get(latest["stage_id"]) if latest else None
        current_chapter_key = (latest_entry or {}).get("chapter_key") or self.config["fallback_chapter"]
        latest_node = None
        if latest_entry is not None:
            chapter = stage_data.chapters.get(latest_entry["chapter_key"])
            if chapter:
                latest_node = next((n for n in chapter["nodes_array"] if n["code"] == latest_entry["code"]), None)
        latest_status = (
            status_map.get((latest_entry["chapter_key"], latest_entry["code"], latest["mode"])) if latest_entry else None
        )
        current = None
        if latest_entry is not None and latest is not None:
            current = {
                "chapter_key": latest_entry["chapter_key"],
                "code": latest_entry["code"],
                "name": (latest_node or {}).get("name") or latest_entry["name"],
                "mode": latest["mode"],
                "at": latest["at"],
                "run_id": latest["run_id"],
                "attempts": (latest_status or {}).get("attempts", 0),
                "cleared": bool((latest_status or {}).get("cleared")),
                "cleared_at": (latest_status or {}).get("last_success_at"),
                "cleared_source": (latest_status or {}).get("source"),
                "attempt_status": latest["status"],
                "stars": (latest_status or {}).get("stars"),
            }

        manual_events = self._manual_verified_events(stage_data, manual)
        latest_manual = (
            max(manual_events, key=lambda event: (event["at"], event["stage_id"])) if manual_events else None
        )
        if latest_manual is not None and (latest is None or latest_manual["at"] > latest["attempt_at"]):
            manual_entry = latest_manual["entry"]
            current_chapter_key = manual_entry["chapter_key"]
            manual_chapter = stage_data.chapters.get(current_chapter_key)
            manual_node = None
            if manual_chapter:
                manual_node = next(
                    (node for node in manual_chapter["nodes_array"] if node["code"] == manual_entry["code"]),
                    None,
                )
            manual_status = status_map.get(
                (manual_entry["chapter_key"], manual_entry["code"], latest_manual["mode"])
            ) or {}
            current = {
                "chapter_key": manual_entry["chapter_key"],
                "code": manual_entry["code"],
                "name": (manual_node or {}).get("name") or manual_entry["name"],
                "mode": latest_manual["mode"],
                "at": latest_manual["at_iso"],
                "run_id": None,
                "attempts": manual_status.get("attempts", 0),
                "cleared": True,
                "cleared_at": manual_status.get("last_success_at") or latest_manual["at_iso"],
                "cleared_source": "manual",
                "attempt_status": "cleared",
                "stars": manual_status.get("stars"),
            }

        def chapter_summaries(kind: str) -> list[dict[str, Any]]:
            result = []
            for chapter in stage_data.chapters.values():
                if chapter["kind"] != kind:
                    continue
                if kind == "activity" and chapter["key"] != current_chapter_key:
                    has_facts = False
                    has_manual = False
                    for entry in chapter["entries"]:
                        status = status_map.get((chapter["key"], entry["code"], entry["variant"]))
                        if status and status["attempts"] > 0:
                            has_facts = True
                        if status and status["source"] == "manual" and status["cleared"]:
                            has_manual = True
                        if has_facts or has_manual:
                            break
                    if not has_facts and not has_manual:
                        continue
                result.append(self._summary(chapter, status_map))
            if kind == "mainline":
                result.sort(key=lambda s: (s["chapter_number"] is None, s["chapter_number"] or 0, s["key"]))
            else:
                manual_latest_by_chapter: dict[str, float] = {}
                for event in manual_events:
                    chapter_key = event["entry"]["chapter_key"]
                    manual_latest_by_chapter[chapter_key] = max(
                        manual_latest_by_chapter.get(chapter_key, 0.0), event["at"]
                    )

                def latest_at(summary: dict[str, Any]) -> float:
                    times = [
                        fact["attempt_at"]
                        for fact in facts
                        if (stage_data.by_id.get(fact["stage_id"]) or {}).get("chapter_key") == summary["key"]
                    ]
                    if summary["key"] in manual_latest_by_chapter:
                        times.append(manual_latest_by_chapter[summary["key"]])
                    return max(times, default=0.0)

                result.sort(key=lambda s: (s["key"] != current_chapter_key, -latest_at(s), s["prefix"]))
            return result

        event_chapters = chapter_summaries("activity")
        mainline_chapters = chapter_summaries("mainline")

        requested = requested_chapter if isinstance(requested_chapter, str) and requested_chapter else None
        selected = (
            stage_data.chapters.get(requested)
            if requested and requested in stage_data.chapters
            else stage_data.chapters.get(current_chapter_key)
        )
        if selected is None and stage_data.chapters:
            selected = next(iter(stage_data.chapters.values()))
        if selected is None:
            raise ValueError("关卡表里没有可显示的篇章")

        selected_current = current if current and current["chapter_key"] == selected["key"] else None
        selected_summary = self._summary(selected, status_map)
        selected_summary["title"] = selected["title"]
        selected_detail = {
            **selected_summary,
            "current": selected_current,
            "sections": self._sections(selected, status_map, selected_current),
        }

        current_chapter = (
            {**self._summary(stage_data.chapters[current_chapter_key], status_map), "title": stage_data.chapters[current_chapter_key]["title"]}
            if current_chapter_key in stage_data.chapters
            else None
        )

        activity_count = sum(1 for c in stage_data.chapters.values() if c["kind"] == "activity")
        return {
            "generated_at": _iso_now(),
            "current_chapter_key": current_chapter_key,
            "selected_chapter_key": selected["key"],
            "overview": {
                "total_entries": stage_data.total_entries,
                "total_chapters": len(mainline_chapters) + activity_count,
                "mainline_chapters": len(mainline_chapters),
                "activity_chapters": activity_count,
                "other_entries": stage_data.other_entry_count,
                "run_count": len(facts),
            },
            "chapters": {"events": event_chapters, "mainline": mainline_chapters},
            "current_chapter": current_chapter,
            "chapter": selected_detail,
            "sources": {
                "stage_table": Path(self.config["stage_table_path"]).name,
                "runtime": "maa-agent/.runtime/runs",
                "manual_state": Path(self.config["manual_state_path"]).name,
                "manual_state_present": manual is not None,
            },
            "warnings": warnings,
        }


def load_config(project_dir: Path) -> dict[str, Any]:
    config: dict[str, Any] = {}
    config_file = project_dir / "config.json"
    if config_file.exists():
        try:
            with config_file.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                config.update(loaded)
        except Exception:
            pass
    for env_name, key in (
        ("ARK_STAGE_TABLE", "stage_table_path"),
        ("ARK_RUNTIME_DIR", "runtime_dir"),
        ("ARK_MANUAL_STATE", "manual_state_path"),
    ):
        if os.environ.get(env_name):
            config[key] = os.environ[env_name]
    return config
