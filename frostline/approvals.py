"""Human approval gate for future write/game tools.

Only the UI calls resolve(). Tool results and model-provided arguments never
carry an approval token. Missing, late, mismatched or cancelled decisions deny.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import secrets
import threading
import time
from typing import Any


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    tool: str
    title: str
    summary: str
    details: tuple[str, ...] = field(default_factory=tuple)
    created_at: float = field(default_factory=time.time)
    expires_at: float = 0.0

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "tool": self.tool, "title": self.title, "summary": self.summary, "details": list(self.details)}


class ApprovalGate:
    """One pending high-risk action at a time; deny by default."""

    def __init__(self, timeout: float = 180.0, id_factory=None):
        self.timeout = max(1.0, float(timeout))
        self._id_factory = id_factory or (lambda: secrets.token_hex(8))
        self._lock = threading.RLock()
        self._pending: ApprovalRequest | None = None
        self._decision: str | None = None
        self._changed = threading.Event()

    def request(self, tool: str, title: str, summary: str, details: list[str] | tuple[str, ...] = ()) -> ApprovalRequest:
        with self._lock:
            if self._pending is not None:
                raise RuntimeError("another approval is already pending")
            now = time.time()
            item = ApprovalRequest(id=self._id_factory(), tool=tool, title=title, summary=summary, details=tuple(details), created_at=now, expires_at=now + self.timeout)
            self._pending = item
            self._decision = None
            self._changed.clear()
            return item

    def resolve(self, request_id: str, approved: bool) -> bool:
        with self._lock:
            item = self._pending
            if item is None or not secrets.compare_digest(str(request_id), item.id):
                return False
            if self._decision is not None:
                return False
            self._decision = "approved" if approved is True else "denied"
            self._changed.set()
            return True

    def wait(self, cancel: threading.Event | None = None) -> tuple[str, ApprovalRequest | None]:
        with self._lock:
            item = self._pending
        if item is None:
            return "denied", None
        deadline = item.expires_at
        while True:
            if self._changed.wait(0.05):
                with self._lock:
                    decision = self._decision or "denied"
                    self._pending = None
                    self._decision = None
                    return decision, item
            if cancel is not None and cancel.is_set():
                with self._lock:
                    self._pending = None
                    self._decision = None
                return "cancelled", item
            if time.time() >= deadline:
                with self._lock:
                    self._pending = None
                    self._decision = None
                return "expired", item

    def cancel(self) -> None:
        with self._lock:
            if self._pending is not None:
                self._decision = "cancelled"
                self._changed.set()

    def pending(self) -> dict[str, Any] | None:
        with self._lock:
            if self._pending is None:
                return None
            data = self._pending.public()
            data["remaining_seconds"] = max(0, int(self._pending.expires_at - time.time()))
            return data
