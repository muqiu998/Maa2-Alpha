"""Real-time in-battle leak guard for guarded Copilot runs.

The guard is deliberately independent of the language-model Agent: it polls
the fixed top HUD through the read-only MAA controller, records the initial
remaining-life value, and touches the runner's cancel marker as soon as a
confirmed life drop is seen. The worker then handles the verified battle exit
and optional retry.
"""
from __future__ import annotations

from pathlib import Path
import threading
import time


class LeakWatcher:
    """Read the battle life value at a short interval and cancel on a leak."""

    def __init__(
        self,
        vision,
        cancel_file=None,
        *,
        interval: float = 0.5,
        confirm_reads: int = 2,
        evidence_dir=None,
        max_consecutive_errors: int = 3,
    ):
        self.vision = vision
        self.cancel_file = Path(cancel_file) if cancel_file else None
        self.cancel_event = threading.Event()
        self.interval = max(0.15, float(interval))
        self.confirm_reads = max(1, int(confirm_reads))
        self.evidence_dir = Path(evidence_dir) if evidence_dir else None
        self._stop_event = threading.Event()
        self._thread = None
        self.baseline_life = None
        self.baseline_at = None
        self.baseline_hud = None
        self.baseline_candidate = None
        self.baseline_candidate_count = 0
        self.last_life = None
        self.last_hud = None
        self.pending_life = None
        self.pending_count = 0
        self.first_lower_at = None
        self.leak = None
        self.reads = 0
        self.errors = []
        self._error_count = 0
        self.max_consecutive_errors = max(1, int(max_consecutive_errors))
        self.consecutive_errors = 0
        self.max_consecutive_errors_seen = 0
        self.degraded_events = 0
        self._streak_degraded = False
        self._lock = threading.Lock()

    def start(self):
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name='maa-leak-guard', daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 6.0):
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

    def _health(self):
        if self.leak:
            return 'leak_confirmed'
        if self.consecutive_errors >= self.max_consecutive_errors:
            return 'degraded'
        if self.baseline_life is None:
            return 'awaiting_baseline'
        if self.degraded_events > 0:
            return 'recovered_after_degraded'
        return 'protecting'

    def summary(self):
        with self._lock:
            return {
                'abort_on_leak': True,
                'interval_seconds': self.interval,
                'confirm_reads': self.confirm_reads,
                'reads': self.reads,
                'baseline_life': self.baseline_life,
                'baseline_candidate': self.baseline_candidate,
                'baseline_candidate_count': self.baseline_candidate_count,
                'baseline_at': self.baseline_at,
                'last_life': self.last_life,
                'health': self._health(),
                'error_count': self._error_count,
                'consecutive_errors': self.consecutive_errors,
                'max_consecutive_errors': self.max_consecutive_errors,
                'max_consecutive_errors_seen': self.max_consecutive_errors_seen,
                'degraded_events': self.degraded_events,
                'errors': list(self.errors[-3:]),
                'leak': dict(self.leak) if self.leak else None,
            }

    def _record_error(self, error):
        with self._lock:
            self._error_count += 1
            self.consecutive_errors += 1
            self.max_consecutive_errors_seen = max(self.max_consecutive_errors_seen, self.consecutive_errors)
            if self.consecutive_errors >= self.max_consecutive_errors and not self._streak_degraded:
                self._streak_degraded = True
                self.degraded_events += 1
            message = f'{type(error).__name__}: {error}'
            if len(self.errors) < 8:
                self.errors.append(message)
            elif self.errors[-1] != message:
                self.errors[-1] = message

    def _evidence_path(self):
        if self.evidence_dir is None or self.pending_life is None:
            return None
        return self.evidence_dir / f'leak-life-{self.pending_life}.png'

    def _poll_once(self):
        try:
            hud = self.vision.battle_hud(save_to=self._evidence_path())
        except Exception as error:  # noqa: BLE001 - read-only guard must not kill the battle runner
            self._record_error(error)
            return
        with self._lock:
            # A successful capture/OCR round means the observation path works,
            # even if this frame is a loading/menu screen without a battle HUD.
            self.consecutive_errors = 0
            self._streak_degraded = False
        life = hud.get('remaining_life')
        if not isinstance(life, int) or not isinstance(hud.get('kills'), int):
            # Stage ready, loading, transition and settlement screens do not
            # expose an in-battle HUD reading. Keep the previous baseline.
            return
        with self._lock:
            self.reads += 1
            self.last_life = life
            self.last_hud = dict(hud)
            if self.baseline_life is None:
                # A single frame can misread the tiny red life digit (e.g.
                # raid-mode 1 as 4).  Only accept a baseline after the same
                # value has been observed on consecutive valid HUD reads;
                # otherwise the next correct read looks like a life drop.
                if life == self.baseline_candidate:
                    self.baseline_candidate_count += 1
                else:
                    self.baseline_candidate = life
                    self.baseline_candidate_count = 1
                if self.baseline_candidate_count < self.confirm_reads:
                    return
                self.baseline_life = life
                self.baseline_at = hud.get('observed_at')
                self.baseline_hud = dict(hud)
                self.pending_life = None
                self.pending_count = 0
                return
            if life >= self.baseline_life:
                self.pending_life = None
                self.pending_count = 0
                self.first_lower_at = None
                return
            if life == self.pending_life:
                self.pending_count += 1
            else:
                self.pending_life = life
                self.pending_count = 1
                self.first_lower_at = hud.get('observed_at')
            if self.pending_count < self.confirm_reads:
                return
            self.leak = {
                'baseline_life': self.baseline_life,
                'detected_life': life,
                'kills': hud.get('kills'),
                'total': hud.get('total'),
                'baseline_at': self.baseline_at,
                'first_lower_at': self.first_lower_at,
                'detected_at': hud.get('observed_at'),
                'confirmed_reads': self.pending_count,
                'screenshot': hud.get('screenshot'),
            }

    def _run(self):
        try:
            while not self._stop_event.is_set():
                started = time.monotonic()
                self._poll_once()
                if self.leak:
                    self.cancel_event.set()
                    if self.cancel_file is not None:
                        try:
                            self.cancel_file.touch()
                        except OSError as error:
                            self._record_error(error)
                            self.leak['cancel_file_error'] = str(error)
                    break
                self._stop_event.wait(max(0.0, self.interval - (time.monotonic() - started)))
        except Exception as error:  # noqa: BLE001 - report instead of silently dying
            self._record_error(error)
