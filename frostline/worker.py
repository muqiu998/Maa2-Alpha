"""Background data refresher for the Frostline desktop UI."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from demo_data import build_demo_snapshot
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
            discovered = default_data_paths(self.project_dir)
            store = ProgressStore({**discovered, **loaded_config})
            runtime_dir = self.runtime_dir or Path(store.config["runtime_dir"] or discovered["runtime_dir"])
            init_error = None
        except Exception as error:  # noqa: BLE001
            store = None
            runtime_dir = None
            init_error = f"无法初始化数据读取器：{error}"

        while not self._stop_event.is_set():
            with self._lock:
                selected = self._selected
                auto_refresh = self._auto_refresh
            snapshot = None
            problem = init_error
            if store is not None and runtime_dir is not None:
                try:
                    # A real-data snapshot replaces the demo automatically; demo
                    # chapter selections must not be sent to the real store.
                    real_selected = None if selected and selected.startswith("demo_") else selected
                    overview = store.get_state(None)
                    if real_selected and real_selected != overview.get("current_chapter_key"):
                        chapter_state = store.get_state(real_selected)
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
                        "source_mode": "real",
                    }
                except Exception as error:  # noqa: BLE001 - keep retrying, demo keeps the UI usable
                    problem = str(error)
            if snapshot is None:
                # Never present this as a failed/blank first run. It is clearly
                # labeled synthetic content, and the loop keeps looking for real
                # user-supplied data on every refresh.
                snapshot = build_demo_snapshot(selected, real_problem=problem, now=time.time())
            with self._lock:
                self._snapshot = snapshot
                self._error = None

            if auto_refresh:
                self._refresh.wait(self.interval)
            else:
                self._refresh.wait()
            self._refresh.clear()
