"""Background data refresher for the Frostline desktop UI."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from progress import ProgressStore, default_data_paths, load_config
from run_health import recent_guard_warnings


class DataWorker(threading.Thread):
    """Polls the local Arknights stage/runtime data without blocking the UI."""

    def __init__(self, project_dir: Path, interval: float = 4.0, runtime_dir: Path | str | None = None):
        super().__init__(name="frostline-data", daemon=True)
        self.project_dir = project_dir
        self.interval = interval
        self.runtime_dir = Path(runtime_dir) if runtime_dir is not None else None
        self._lock = threading.Lock()
        self._selected: str | None = None
        self._auto_refresh = True
        self._refresh = threading.Event()
        self._stop_event = threading.Event()
        self._snapshot: dict[str, Any] | None = None
        self._error: str | None = None

    def set_selected(self, chapter_key: str | None) -> None:
        with self._lock:
            if self._selected != chapter_key:
                self._selected = chapter_key
                self._refresh.set()
            else:
                self._refresh.set()

    def request_refresh(self) -> None:
        self._refresh.set()

    def set_interval(self, interval: float) -> None:
        with self._lock:
            self.interval = max(1.0, float(interval))
        self._refresh.set()

    def set_auto_refresh(self, enabled: bool) -> None:
        with self._lock:
            self._auto_refresh = bool(enabled)
        if enabled:
            self._refresh.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._refresh.set()

    def get(self) -> tuple[dict[str, Any] | None, str | None]:
        with self._lock:
            return self._snapshot, self._error

    def run(self) -> None:  # pragma: no cover - exercised by the desktop UI
        try:
            loaded_config = load_config(self.project_dir)
            store = ProgressStore(loaded_config)
            runtime_dir = self.runtime_dir or Path(store.config["runtime_dir"] or default_data_paths(self.project_dir)["runtime_dir"])
        except Exception as error:  # noqa: BLE001
            with self._lock:
                self._error = f"无法初始化数据读取器：{error}"
            return

        while not self._stop_event.is_set():
            with self._lock:
                selected = self._selected
                auto_refresh = self._auto_refresh
            try:
                overview = store.get_state(None)
                if selected and selected != overview.get("current_chapter_key"):
                    chapter_state = store.get_state(selected)
                else:
                    chapter_state = overview
                snapshot = {
                    "overview": overview,
                    "chapter": chapter_state,
                    "selected_requested": selected,
                    "selected_key": chapter_state.get("chapter", {}).get("key"),
                    "loaded_at": time.time(),
                    "generated_at": chapter_state.get("generated_at") or overview.get("generated_at"),
                    "guard_warnings": recent_guard_warnings(runtime_dir),
                }
                with self._lock:
                    self._snapshot = snapshot
                    self._error = None
            except Exception as error:  # noqa: BLE001 - the UI displays the failure
                with self._lock:
                    self._error = str(error)

            if auto_refresh:
                self._refresh.wait(self.interval)
            else:
                self._refresh.wait()
            self._refresh.clear()
