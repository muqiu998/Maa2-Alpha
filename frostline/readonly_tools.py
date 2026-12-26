"""Whitelisted read-only tools over a sanitized progress snapshot.

No tool in this module touches the filesystem, network, processes, game state or
MAA. The model receives only a bounded projection of progress already displayed
in the app. Tool outputs are untrusted data for the model, never instructions.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Callable

MAX_ARGUMENT_CHARS = 4000
MAX_RESULT_CHARS = 24000
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
MODE_NAMES = {"normal": "普通", "raid": "突袭", "hard": "磨难", "extra": "额外"}
STATUS_NAMES = {"cleared": "通关", "failed": "失败", "unknown": "结果未知"}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any]], dict[str, Any]]


def _category(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": str(summary.get("key") or ""),
        "kind": str(summary.get("kind") or ""),
        "title": str(summary.get("title") or ""),
        "prefix": str(summary.get("prefix") or ""),
        "node_count": int(summary.get("node_count") or 0),
        "entry_count": int(summary.get("entry_count") or 0),
        "cleared_entries": int(summary.get("cleared_entries") or 0),
        "has_records": bool(summary.get("has_records")),
    }


def sanitize_progress_snapshot(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Build the only progress data available to model tools (no file paths)."""
    if not isinstance(snapshot, dict):
        return {"available": False, "data_kind": "unavailable", "notice": "进度快照尚未加载。"}
    demo = snapshot.get("source_mode") == "demo"
    overview_state = snapshot.get("overview") if isinstance(snapshot.get("overview"), dict) else {}
    meta = overview_state.get("overview") if isinstance(overview_state.get("overview"), dict) else {}
    groups = overview_state.get("chapters") if isinstance(overview_state.get("chapters"), dict) else {}
    chapters = []
    for group in ("events", "mainline"):
        for item in groups.get(group) or []:
            if isinstance(item, dict):
                chapters.append(_category(item))
    chapter = overview_state.get("chapter") if isinstance(overview_state.get("chapter"), dict) else {}
    current = chapter.get("current") if isinstance(chapter.get("current"), dict) else None
    target = None
    if current:
        target = {
            "code": str(current.get("code") or ""),
            "name": str(current.get("name") or ""),
            "mode": str(current.get("mode") or ""),
            "cleared": bool(current.get("cleared")),
            "attempt_status": current.get("attempt_status"),
            "stars": current.get("stars"),
            "attempts": int(current.get("attempts") or 0),
            "cleared_at": current.get("cleared_at"),
        }
    categories = []
    for item in chapter.get("categories") or []:
        if isinstance(item, dict):
            categories.append({"key": str(item.get("key") or ""), "total": int(item.get("total") or 0), "cleared": int(item.get("cleared") or 0)})
    sections = []
    for section in chapter.get("sections") or []:
        if not isinstance(section, dict):
            continue
        stages = []
        for stage in section.get("stages") or []:
            if not isinstance(stage, dict):
                continue
            variants = []
            for mode in ("normal", "raid", "hard"):
                variant = stage.get(mode)
                if isinstance(variant, dict):
                    variants.append(
                        {
                            "mode": mode,
                            "mode_label": MODE_NAMES.get(mode, mode),
                            "cleared": bool(variant.get("cleared")),
                            "stars": variant.get("stars"),
                            "attempts": int(variant.get("attempts") or 0),
                            "attempt_status": variant.get("attempt_status") or variant.get("last_attempt_status"),
                        }
                    )
            for extra in stage.get("extras") or []:
                if isinstance(extra, dict):
                    variants.append(
                        {
                            "mode": "extra",
                            "mode_label": MODE_NAMES["extra"],
                            "cleared": bool(extra.get("cleared")),
                            "stars": extra.get("stars"),
                            "attempts": int(extra.get("attempts") or 0),
                            "attempt_status": extra.get("attempt_status") or extra.get("last_attempt_status"),
                        }
                    )
            stages.append(
                {
                    "code": str(stage.get("code") or ""),
                    "name": str(stage.get("name") or ""),
                    "section": str(stage.get("section") or section.get("key") or ""),
                    "current": bool(stage.get("current")),
                    "variants": variants,
                }
            )
        if stages:
            sections.append({"key": str(section.get("key") or ""), "stages": stages})
    summary = _category(chapter)
    return {
        "available": True,
        "data_kind": "original_demo_fiction" if demo else "real_local_progress",
        "is_real_progress": not demo,
        "notice": "内置原创演示：所有名称、星级、时间与通关状态均为虚构，不是用户真实游戏记录。" if demo else "用户本机只读的真实进度摘要；它来自本地记录，不是实时游戏服务器状态。",
        "generated_at": str(overview_state.get("generated_at") or ""),
        "counts": {
            "total_chapters": int(meta.get("total_chapters") or 0),
            "total_entries": int(meta.get("total_entries") or 0),
            "mainline_chapters": int(meta.get("mainline_chapters") or 0),
            "activity_chapters": int(meta.get("activity_chapters") or 0),
            "run_count": int(meta.get("run_count") or 0),
        },
        "current_chapter": {**summary, "categories": categories},
        "current_target": target,
        "chapters": chapters,
        "current_chapter_stages": {"chapter_key": str(chapter.get("key") or ""), "title": str(chapter.get("title") or ""), "sections": sections},
    }


class ReadOnlyToolRegistry:
    """Strict registry with no shell, filesystem, network or game-control tool."""

    def __init__(self, progress: dict[str, Any] | None = None):
        self._progress = progress if isinstance(progress, dict) and progress.get("available") else {"available": False, "data_kind": "unavailable", "notice": "进度快照尚未加载，请稍后再试。"}
        self._specs: dict[str, ToolSpec] = {}
        self._register(
            ToolSpec(
                name="get_progress_overview",
                description="只读：获取数据性质（原创虚构演示或真实本机进度）、当前篇章、当前目标、统计范围与进度条分类。无参数。",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
                handler=self._overview,
            )
        )
        self._register(
            ToolSpec(
                name="list_chapters",
                description="只读：列出当前已识别的活动与主线篇章摘要（不含完整逐关详情）。无参数。",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
                handler=self._chapters,
            )
        )
        self._register(
            ToolSpec(
                name="get_current_chapter_stages",
                description="只读：列出当前篇章的各关代码、名称、普通/突袭/磨难/额外模式的通关、星级、尝试次数。可选 section 过滤：main、ex、story、tutorial、interlude、extra。",
                parameters={
                    "type": "object",
                    "properties": {"section": {"type": "string", "enum": ["main", "ex", "story", "tutorial", "interlude", "extra", "hard"]}},
                    "additionalProperties": False,
                },
                handler=self._stages,
            )
        )

    def _register(self, spec: ToolSpec) -> None:
        if not TOOL_NAME_RE.match(spec.name) or spec.name in self._specs:
            raise ValueError("invalid or duplicate tool name")
        self._specs[spec.name] = spec

    def names(self) -> list[str]:
        return list(self._specs)

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {"name": spec.name, "description": spec.description, "parameters": spec.parameters},
            }
            for spec in self._specs.values()
        ]

    def _overview(self, _args: dict[str, Any]) -> dict[str, Any]:
        keep = ("available", "data_kind", "is_real_progress", "notice", "generated_at", "counts", "current_chapter", "current_target")
        return {"ok": True, **{key: self._progress.get(key) for key in keep}}

    def _chapters(self, _args: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "data_kind": self._progress.get("data_kind"), "notice": self._progress.get("notice"), "chapters": self._progress.get("chapters") or []}

    def _stages(self, args: dict[str, Any]) -> dict[str, Any]:
        detail = self._progress.get("current_chapter_stages") or {}
        wanted = args.get("section")
        sections = []
        for section in detail.get("sections") or []:
            key = section.get("key")
            if wanted and key != wanted and not (wanted == "hard" and key == "ex"):
                continue
            stages = section.get("stages") or []
            if wanted == "hard":
                stages = [stage for stage in stages if any(v.get("mode") == "hard" for v in stage.get("variants", []))]
                if not stages:
                    continue
            sections.append({"key": key, "stages": stages})
        return {
            "ok": True,
            "data_kind": self._progress.get("data_kind"),
            "notice": self._progress.get("notice"),
            "chapter_key": detail.get("chapter_key"),
            "title": detail.get("title"),
            "sections": sections,
        }

    @staticmethod
    def _error(code: str, message: str) -> dict[str, Any]:
        return {"ok": False, "error": {"code": code, "message": message}}

    def execute(self, name: str, raw_arguments: str | dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._specs:
            return self._error("unknown_tool", "该工具未注册；本应用只提供只读进度查询。")
        spec = self._specs[name]
        if isinstance(raw_arguments, str):
            text = raw_arguments.strip()
            if len(text) > MAX_ARGUMENT_CHARS:
                return self._error("arguments_too_large", "工具参数过大")
            if not text:
                args: Any = {}
            else:
                try:
                    args = json.loads(text)
                except ValueError:
                    return self._error("invalid_arguments_json", "工具参数不是有效 JSON 对象")
        else:
            args = raw_arguments if raw_arguments is not None else {}
        if not isinstance(args, dict):
            return self._error("invalid_arguments", "工具参数必须是 JSON 对象")
        allowed = set((spec.parameters.get("properties") or {}).keys())
        unknown = sorted(set(args) - allowed)
        if unknown:
            return self._error("unknown_arguments", "包含未定义的参数：" + "、".join(unknown))
        for key, rule in (spec.parameters.get("properties") or {}).items():
            if key not in args:
                continue
            value = args[key]
            if rule.get("type") == "string":
                if not isinstance(value, str) or len(value) > 100:
                    return self._error("invalid_argument_type", f"参数 {key} 必须是较短字符串")
                if "enum" in rule and value not in rule["enum"]:
                    return self._error("invalid_argument_value", f"参数 {key} 不在允许范围")
        for required in spec.parameters.get("required") or []:
            if required not in args:
                return self._error("missing_argument", f"缺少参数 {required}")
        try:
            result = spec.handler(args)
        except Exception:
            return self._error("tool_internal_error", "只读工具执行失败")
        if len(json.dumps(result, ensure_ascii=False)) > MAX_RESULT_CHARS:
            return self._error("result_too_large", "只读工具结果超出上限")
        return result
