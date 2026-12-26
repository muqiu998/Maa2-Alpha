"""Small local audit trail for AI tool and approval events.

Only whitelisted scalar metadata is persisted. Chat messages, tool arguments,
tool results, API keys, authorization headers and filesystem paths never enter
this log. Failures to write an audit record never crash the worker.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any

ALLOWED_FIELDS = {
    "tool",
    "ok",
    "approval",
    "approval_id",
    "decision",
    "round",
    "error_code",
    "scope",
}
MAX_VALUE_CHARS = 100


def _safe_value(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value if not isinstance(value, float) or value == value else None
    if isinstance(value, str):
        return value[:MAX_VALUE_CHARS].replace("\r", " ").replace("\n", " ")
    return None


class AuditLog:
    def __init__(self, path: Path | str, *, max_bytes: int = 1_000_000):
        self.path = Path(path)
        self.max_bytes = max(4096, int(max_bytes))
        self._lock = threading.Lock()

    def record(self, event: str, **fields: Any) -> bool:
        if not isinstance(event, str) or not event.replace("_", "").isalnum():
            return False
        safe_event = event[:48]
        payload: dict[str, Any] = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "event": safe_event}
        for key, value in fields.items():
            if key in ALLOWED_FIELDS:
                clean = _safe_value(value)
                if clean is not None:
                    payload[key] = clean
        line = json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n"
        encoded = line.encode("utf-8")
        if len(encoded) > 2048:
            return False
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    if self.path.exists() and self.path.stat().st_size + len(encoded) > self.max_bytes:
                        backup = self.path.with_name(self.path.name + ".1")
                        try:
                            if backup.exists():
                                backup.unlink()
                            os.replace(self.path, backup)
                        except OSError:
                            pass
                except OSError:
                    pass
                with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(line)
                    handle.flush()
            return True
        except (OSError, ValueError, TypeError):
            return False

    def read(self, limit: int = 200) -> list[dict[str, Any]]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-max(1, int(limit)):]
        except OSError:
            return []
        result = []
        for line in lines:
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    result.append(item)
            except ValueError:
                continue
        return result
