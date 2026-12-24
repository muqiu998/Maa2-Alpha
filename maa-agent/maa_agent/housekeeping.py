"""Safe, bounded evidence cleanup for long-running Maa-Agent use.

Only old screenshot files are removed after a completed battle run. Job JSONs,
result.json files, OCR text and the current run's screenshots are never touched.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import RUNTIME

IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}


def prune_old_screenshots(keep_since: float, runtime_dir=None) -> dict[str, Any]:
    """Remove screenshot files older than ``keep_since`` under runtime_dir.

    Scope:
      * ``observations/*`` image files only (their JSON OCR sidecars stay);
      * old top-level image files in ``runtime_dir`` only;
      * never JSON, jobs, run records, caches, or files newer than the cutoff.

    Missing/unreadable files and Windows sharing violations are reported but
    never retried in a loop. The function is deliberately best-effort so a
    cleanup problem cannot turn a successful battle into a failed result.
    """
    root = Path(runtime_dir) if runtime_dir is not None else Path(RUNTIME)
    candidates: list[Path] = []
    observations = root / 'observations'
    if observations.is_dir():
        try:
            candidates.extend(
                entry for entry in observations.iterdir()
                if entry.is_file() and entry.suffix.lower() in IMAGE_SUFFIXES
            )
        except OSError:
            pass
    if root.is_dir():
        try:
            candidates.extend(
                entry for entry in root.iterdir()
                if entry.is_file() and entry.suffix.lower() in IMAGE_SUFFIXES
            )
        except OSError:
            pass

    deleted = 0
    deleted_bytes = 0
    failed = []
    for image in candidates:
        try:
            info = image.stat()
            if info.st_mtime >= keep_since:
                continue
            image.unlink()
            deleted += 1
            deleted_bytes += info.st_size
        except FileNotFoundError:
            continue
        except OSError as error:
            failed.append({'file': str(image), 'error': str(error)})
    return {
        'scope': 'old screenshots only; jobs, result.json and OCR JSON retained',
        'keep_since': keep_since,
        'deleted_images': deleted,
        'deleted_bytes': deleted_bytes,
        'failed': failed[:5],
        'failed_count': len(failed),
    }
