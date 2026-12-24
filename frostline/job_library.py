"""Manage downloaded/modified Maa-Agent Copilot jobs from Frostline.

Only top-level Copilot JSON files in the Maa-Agent runtime are managed. Run
records, result.json files and historical run copies are deliberately outside
the scope of this library.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

ACTIVE_EXECUTORS = {'queued', 'starting', 'running'}
JOB_DELETE_CONFIRM_SECONDS = 6.0


class DeleteConfirmation:
    """Two-click, time-bounded confirmation for irreversible job deletion."""

    def __init__(self, timeout: float = JOB_DELETE_CONFIRM_SECONDS):
        self.timeout = max(1.0, float(timeout))
        self.pending: dict[str, Any] | None = None

    def request(self, action: str, target: str, now: float) -> bool:
        pending = self.pending
        if (
            pending is not None
            and pending['action'] == action
            and pending['target'] == target
            and float(now) <= float(pending['expires'])
        ):
            self.pending = None
            return True
        self.pending = {'action': action, 'target': target, 'expires': float(now) + self.timeout}
        return False

    def is_pending(self, action: str, target: str, now: float) -> bool:
        pending = self.pending
        return bool(
            pending is not None
            and pending['action'] == action
            and pending['target'] == target
            and float(now) <= float(pending['expires'])
        )

    def cancel(self) -> None:
        self.pending = None


def _is_job(data: Any) -> bool:
    return (
        isinstance(data, dict)
        and isinstance(data.get('stage_name'), str)
        and bool(data.get('stage_name'))
        and isinstance(data.get('actions'), list)
        and bool(data.get('actions'))
    )


class JobLibrary:
    def __init__(self, runtime_dir: Path | str):
        self.runtime_dir = Path(runtime_dir)
        self._cache: list[dict[str, Any]] = []
        self._cache_at = -1e9
        self._cache_error = ''
        self._active_cache: str | None = None
        self._active_cache_at = -1e9

    def invalidate(self) -> None:
        self._cache_at = -1e9
        self._active_cache_at = -1e9

    def list_jobs(self, force: bool = False) -> list[dict[str, Any]]:
        if not force and time.monotonic() - self._cache_at < 1.5:
            return list(self._cache)
        jobs: list[dict[str, Any]] = []
        error = ''
        try:
            entries = list(self.runtime_dir.glob('*.json')) if self.runtime_dir.is_dir() else []
        except OSError as exc:
            entries = []
            error = str(exc)
        for path in entries:
            try:
                info = path.stat()
                data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if not _is_job(data):
                continue
            jobs.append({
                'path': str(path),
                'name': path.name,
                'stage_name': data.get('stage_name', ''),
                'action_count': len(data.get('actions', [])),
                'mtime': info.st_mtime,
                'size': info.st_size,
            })
        jobs.sort(key=lambda item: (-float(item['mtime']), item['name'].casefold()))
        self._cache = jobs
        self._cache_at = time.monotonic()
        self._cache_error = error
        return list(jobs)

    def active_run(self) -> str | None:
        """Return an active run id when Maa-Agent is presently executing."""
        if time.monotonic() - self._active_cache_at < 1.0:
            return self._active_cache
        self._active_cache_at = time.monotonic()
        self._active_cache = self._find_active_run()
        return self._active_cache

    def _find_active_run(self) -> str | None:
        runs = self.runtime_dir / 'runs'
        if not runs.is_dir():
            return None
        try:
            folders = sorted(runs.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True)[:16]
        except OSError:
            return None
        now = time.time()
        for folder in folders:
            result_path = folder / 'result.json'
            try:
                if now - result_path.stat().st_mtime > 3600:
                    continue
                data = json.loads(result_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if data.get('executor') in ACTIVE_EXECUTORS:
                return folder.name
        return None

    def delete_job(self, path: str, *, check_active: bool = True) -> tuple[bool, str]:
        """Permanently remove one top-level Copilot job JSON (no Recycle Bin)."""
        if check_active and self.active_run():
            return False, 'Maa-Agent 正在运行，暂不可删除'
        candidate = Path(path)
        try:
            if candidate.is_symlink() or candidate.is_junction():
                return False, '拒绝删除符号链接或目录联接'
            root = self.runtime_dir.resolve()
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError, AttributeError):
            return False, '文件已不存在'
        if resolved.suffix.lower() != '.json' or resolved.parent != root or not resolved.is_file():
            return False, '只允许删除作业目录内的顶层 JSON 文件'
        try:
            if not _is_job(json.loads(resolved.read_text(encoding='utf-8'))):
                return False, '这不是 Copilot 作业文件'
        except (OSError, ValueError):
            return False, '作业文件无法读取'
        try:
            resolved.unlink()
        except OSError as error:
            return False, f'永久删除失败：{error}'
        self.invalidate()
        return True, '已永久删除'

    def delete_all_jobs(self) -> tuple[int, list[str]]:
        """Permanently delete every valid top-level Copilot job in one action."""
        if self.active_run():
            return 0, ['Maa-Agent 正在运行，暂不可删除']
        jobs = self.list_jobs(force=True)
        deleted = 0
        failures: list[str] = []
        for job in jobs:
            ok, message = self.delete_job(job['path'], check_active=False)
            if ok:
                deleted += 1
            else:
                failures.append(f'{job["name"]}：{message}')
        self.invalidate()
        return deleted, failures
