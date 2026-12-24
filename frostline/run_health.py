"""Read-only summaries of guarded Maa-Agent runs for Frostline warnings."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


def _label(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit] or "未知"


def recent_guard_warnings(runtime_dir: Path | str, *, scan_limit: int = 32, report_limit: int = 3) -> list[dict[str, Any]]:
    """Return structured warning rows for recent guarded runs that need review.

    Only fields written by the runner are read; OCR/message text is never shown.
    Files are best-effort and malformed/in-progress results are skipped.
    """
    runs = Path(runtime_dir) / "runs"
    if not runs.is_dir():
        return []
    try:
        folders = sorted((p for p in runs.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)[:scan_limit]
    except OSError:
        return []
    warnings: list[dict[str, Any]] = []
    for folder in folders:
        try:
            result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(result, dict):
            continue
        context = result.get("context") if isinstance(result.get("context"), dict) else {}
        code = _label(context.get("expected_stage") or context.get("stage_id") or "未知关卡", 32)
        run_id = _label(result.get("run_id") or folder.name, 64)
        rows = result.get("guard_degraded_attempts")
        if not isinstance(rows, list):
            rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            health = str(row.get("health") or "unknown")
            if health not in {"degraded", "recovered_after_degraded", "awaiting_baseline"}:
                continue
            attempt = row.get("attempt")
            try:
                attempt_number = int(attempt)
            except (TypeError, ValueError):
                attempt_number = None
            if health == "degraded":
                reason = "连续读图失败"
            elif health == "recovered_after_degraded":
                reason = "读图曾降级后恢复"
            else:
                reason = "结束前未建立有效生命基线"
            warnings.append({
                "run_id": run_id,
                "code": code,
                "attempt": attempt_number,
                "health": health,
                "reason": reason,
                "error_count": row.get("error_count"),
                "reads": row.get("reads"),
                "message": f"守护告警：{code} 第{attempt_number if attempt_number is not None else '?'}次尝试{reason}，漏怪保护可能失效，请人工复核结果（运行 {run_id[:8]}）",
            })
        if rows:
            continue
        # Older/alternate shape: top-level warning plus one guard summary.
        if result.get("guard_warning"):
            guard = result.get("guard") if isinstance(result.get("guard"), dict) else {}
            health = _label(guard.get("health") or "degraded", 32)
            warnings.append({
                "run_id": run_id,
                "code": code,
                "attempt": None,
                "health": health,
                "reason": "结果标记守护曾降级",
                "error_count": guard.get("error_count"),
                "reads": guard.get("reads"),
                "message": f"守护告警：{code} 的结果含守护降级标记，漏怪保护可能失效，请人工复核（运行 {run_id[:8]}）",
            })
        if len(warnings) >= report_limit:
            break
    return warnings[:report_limit]


def latest_guard_health(runtime_dir: Path | str) -> dict[str, Any] | None:
    """Return the newest guarded attempt summary for read-only diagnostics."""
    runs = Path(runtime_dir) / "runs"
    if not runs.is_dir():
        return None
    try:
        newest = max((p for p in runs.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, default=None)
    except OSError:
        return None
    if newest is None:
        return None
    try:
        result = json.loads((newest / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    attempts = result.get("attempts") if isinstance(result, dict) else None
    if not isinstance(attempts, list) or not attempts:
        return None
    guard = attempts[-1].get("guard") if isinstance(attempts[-1], dict) else None
    if not isinstance(guard, dict) or "health" not in guard:
        return None
    context = result.get("context") if isinstance(result.get("context"), dict) else {}
    return {
        "run_id": str(result.get("run_id") or newest.name),
        "code": str(context.get("expected_stage") or "未知关卡"),
        "health": str(guard.get("health")),
        "degraded_events": guard.get("degraded_events"),
        "error_count": guard.get("error_count"),
        "reads": guard.get("reads"),
    }
