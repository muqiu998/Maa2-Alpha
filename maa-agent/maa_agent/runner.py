"""Persistent jobs. Process completion and game completion are distinct."""
from contextlib import contextmanager
from collections import deque
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import shutil
from uuid import uuid4
from .config import RUNTIME, Settings, write_json
from .state import STAGE_MODES, classify_stage_mode


def run_folder(run_id):
    if not run_id or any(c not in '0123456789abcdef' for c in run_id):
        raise ValueError('Invalid run id')
    return RUNTIME / 'runs' / run_id


def verify_copilot_stage(observation, context, *, allow_unverified_hard=False):
    """Check title and declared normal/raid mode before allowing a start.

    Normal and raid modes are checked against bottom-bar OCR evidence. Hard
    (adverse) mode has no verified machine-readable signature in this harness;
    it may only be asserted explicitly for a guarded single attempt or an
    unguarded run, never for an automatic retry.
    """
    expected_stage = context.get('expected_stage', '')
    if observation.get('state') != 'stage_ready' or not expected_stage or expected_stage not in '\n'.join(observation.get('stage_text', [])):
        raise ValueError('precondition_failed: expected stage must be visible on stage-ready page')
    expected_mode = context.get('mode', 'normal')
    if expected_mode not in STAGE_MODES:
        raise ValueError(f'precondition_failed: invalid declared mode {expected_mode!r}')
    controls = classify_stage_mode(observation.get('words', []))
    check = {
        'expected': expected_mode,
        'observed': controls['mode'],
        'start_label': controls['start_label'],
        'switch_label': controls['switch_label'],
        'raid_available': controls['raid_available'],
        'machine_verified': False,
    }
    if expected_mode == 'hard':
        if not allow_unverified_hard:
            raise ValueError('precondition_failed: hard mode is not verified for automatic retry')
        if controls['mode'] == 'raid' or controls['switch_label'] == '突袭模式':
            raise ValueError(f'precondition_failed: declared hard mode conflicts with observed {controls["mode"]} controls '
                             f'(start={controls["start_label"]}, switch={controls["switch_label"]})')
        check['accepted_by_declaration'] = True
        return check
    if controls['mode'] != expected_mode:
        raise ValueError(f'precondition_failed: expected {expected_mode} mode but observed {controls["mode"]} '
                         f'(start={controls["start_label"]}, switch={controls["switch_label"]})')
    check['machine_verified'] = True
    return check


@contextmanager
def device_lock():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with (RUNTIME / 'device.lock').open('a+b') as file:
        file.seek(0)
        if os.name == 'nt':
            import msvcrt
            if file.read(1) == b'':
                file.write(b'0')
                file.flush()
            file.seek(0)
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise ValueError('device_busy: another harness operation owns the device') from error
        else:
            import fcntl
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError('device_busy: another harness operation owns the device') from error
        try:
            if os.name == 'nt':
                output = subprocess.check_output(['tasklist','/FI','IMAGENAME eq maa.exe','/FO','CSV','/NH'], encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
                if any(row and row[0].lower() == 'maa.exe' for row in csv.reader(output.splitlines())):
                    raise ValueError('device_busy: an external maa.exe is active')
            yield
        finally:
            if os.name == 'nt':
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def execute(settings, task, folder, timeout=180, extra_cancel=None):
    """Caller owns device_lock. No shell interpolation and bounded cancellation.

    ``extra_cancel`` is an optional callable used by the guarded runner so a
    live leak detection can stop the child without sharing the user's own
    ``cancel`` marker. Existing callers keep the original behavior.
    """
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / 'task.json', task)
    with (folder / 'cli.log').open('wb') as log:
        process = subprocess.Popen([str(settings.cli), 'run', str(folder / 'task.json'), '--batch', '-v', '-p', settings.profile, '-a', settings.device],
                                   stdout=log, stderr=log, env=settings.cli_environment(),
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline = time.monotonic() + timeout
        reason = None
        try:
            while process.poll() is None:
                user_cancelled = (folder / 'cancel').exists()
                guard_cancelled = bool(extra_cancel and extra_cancel())
                if user_cancelled or guard_cancelled or time.monotonic() > deadline:
                    reason = 'cancelled' if (user_cancelled or guard_cancelled) else 'timed_out'
                    process.terminate()
                    try:
                        process.wait(10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    break
                time.sleep(.25)
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait()
    return {'executor': reason or ('completed' if process.returncode == 0 else 'failed'),
            'exit_code': process.returncode,
            'game_result': 'unknown', 'game_stopped': False}


def start_job(task, context, timeout):
    run_id = uuid4().hex
    folder = run_folder(run_id)
    if context['kind'] == 'copilot':
        original = Path(task['tasks'][0]['params']['filename'])
        write_json(folder / 'copilot.json', json.loads(original.read_text(encoding='utf-8')))
        task['tasks'][0]['params']['filename'] = str(folder / 'copilot.json')
    write_json(folder / 'request.json', {'task':task, 'context':context, 'timeout':timeout})
    write_json(folder / 'result.json', {'run_id':run_id,'executor':'queued','game_result':'unknown'})
    with (folder / 'worker.log').open('wb') as output:
        process = subprocess.Popen([sys.executable,'-m','maa_agent','_worker',run_id], stdout=output, stderr=output,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0), start_new_session=os.name != 'nt',
                                   cwd=str(Path(__file__).resolve().parents[1]))
    return {'run_id':run_id, 'executor':'queued', 'worker_pid':process.pid, 'next':'poll'}


def _cleanup_evidence(folder, result, run_started):
    """After a real battle run, drop screenshots older than this run.

    Tests and callers using a temporary run folder are never allowed to prune
    the production evidence directory. All errors are recorded in the result
    rather than breaking an otherwise valid battle result.
    """
    if not (result.get('preflight_passed') or result.get('attempts')):
        return
    try:
        if folder.resolve().parent != (Path(RUNTIME) / 'runs').resolve():
            return
        from .housekeeping import prune_old_screenshots
        # Derive the evidence root from the resolved run folder itself. This
        # keeps patched/test runtimes isolated and avoids pruning production
        # evidence when another runtime is supplied.
        runtime_root = folder.resolve().parent.parent
        result['evidence_cleanup'] = prune_old_screenshots(run_started - 2.0, runtime_dir=runtime_root)
    except Exception as error:  # noqa: BLE001 - cleanup must never fail a battle result
        result['evidence_cleanup'] = {'error': str(error)}


def worker(run_id):
    from .vision import Vision
    from .state import verdict
    folder = run_folder(run_id)
    run_started = time.time()
    request = json.loads((folder / 'request.json').read_text(encoding='utf-8'))
    guard_cfg = request.get('context', {}).get('guard') if isinstance(request.get('context'), dict) else None
    if isinstance(guard_cfg, dict) and guard_cfg.get('abort_on_leak'):
        return guarded_worker(run_id)
    result = {'run_id':run_id,'executor':'starting','game_result':'unknown',
              'context':request.get('context', {})}
    try:
        settings = Settings.load()
        with device_lock():
            if (folder / 'cancel').exists():
                result.update(executor='cancelled', game_stopped=False)
                return
            vision = Vision(settings)
            before = vision.observe()
            context = request['context']
            result.update(before=before, context=context, preflight_passed=False)
            write_json(folder / 'result.json', result)
            if context['kind'] == 'copilot':
                mode_check = verify_copilot_stage(before, context, allow_unverified_hard=True)
                result.update(mode_check=mode_check, mode_verified=mode_check['machine_verified'])
            elif context['kind'] == 'resume':
                parent = json.loads((run_folder(context['parent']) / 'request.json').read_text(encoding='utf-8'))
                parent_result = poll(context['parent'])
                if not parent_result.get('preflight_passed') or parent_result['executor'] not in ('completed','failed','cancelled','timed_out'):
                    raise ValueError('precondition_failed: parent must have passed preflight and stopped its executor')
                if parent['context'].get('stage_id') != context['stage_id'] or before['state'] != 'in_battle':
                    raise ValueError('precondition_failed: resume requires active battle and matching parent stage')
            result.update(executor='running', preflight_passed=True)
            write_json(folder / 'result.json', result)
            if (folder / 'cancel').exists():
                result.update(executor='cancelled', game_stopped=False)
                return
            result.update(execute(settings, request['task'], folder, request['timeout']))
            after = vision.observe()
            result['after'] = after
            write_json(folder / 'result.json', {**result, 'executor': 'running'})
            # A successful CLI can exit during the black transition before settlement.
            for _ in range(3):
                if result['executor'] != 'completed' or after['state'] != 'unknown':
                    break
                time.sleep(2)
                after = vision.observe()
                result['after'] = after
                write_json(folder / 'result.json', {**result, 'executor': 'running'})
            result['after'] = after
            result['game_result'] = verdict(after, context.get('expected_kills',400))
            if after['state'] == 'in_battle':
                result['next'] = 'monitor_or_resume'
            elif result['game_result'] == 'unknown':
                result['next'] = 'observe_or_verify'
            else:
                result['next'] = 'review_result'
    except Exception as error:
        result.update(executor='error', error=str(error), next='inspect_evidence')
    finally:
        _cleanup_evidence(folder, result, run_started)
        write_json(folder / 'result.json', result)


def guarded_worker(run_id):
    """Copilot worker with an ADB-OCR leak guard and bounded clean retries.

    A leak confirmation cancels the MAA child (without consuming the user's
    cancel marker), invokes the same verified ``exit_battle`` flow as the CLI,
    reopens the expected stage in the declared normal/raid mode, and starts the
    same task again up to the configured total attempt count. Hard/adverse mode
    has no verified automatic switch and is limited to a single attempt. Only
    a final non-leak settlement sets the top-level ``after``/``game_result``
    consumed by progress readers.
    """
    from .vision import Vision
    from .state import verdict
    from .guard import LeakWatcher
    from .battle_exit import exit_battle

    folder = run_folder(run_id)
    run_started = time.time()
    request = json.loads((folder / 'request.json').read_text(encoding='utf-8'))
    context = request.get('context', {})
    guard_cfg = context.get('guard') if isinstance(context.get('guard'), dict) else {}
    max_attempts = max(1, min(5, int(guard_cfg.get('max_attempts', 3))))
    interval = max(0.2, min(2.0, float(guard_cfg.get('interval', 0.5))))
    expected_mode = context.get('mode', 'normal')
    result = {'run_id': run_id, 'executor': 'starting', 'game_result': 'unknown',
              'context': context, 'attempts': []}
    write_json(folder / 'result.json', result)
    try:
        if expected_mode not in STAGE_MODES:
            raise ValueError(f'precondition_failed: invalid declared mode {expected_mode!r}')
        if expected_mode == 'hard' and max_attempts > 1:
            raise ValueError('hard_auto_retry_unsupported: hard mode may only use --max-attempts 1; '
                             'do not reopen an adverse stage automatically')
        settings = Settings.load()
        with device_lock():
            if (folder / 'cancel').exists():
                result.update(executor='cancelled', game_stopped=False)
                return
            vision = Vision(settings)
            before = vision.observe()
            result.update(before=before, preflight_passed=False)
            write_json(folder / 'result.json', result)
            if context.get('kind') != 'copilot':
                raise ValueError('guarded_run_requires_copilot: only Copilot runs support the leak guard')
            expected_stage = context.get('expected_stage', '')
            mode_check = verify_copilot_stage(before, context, allow_unverified_hard=expected_mode == 'hard')
            result.update(mode_check=mode_check, mode_verified=mode_check['machine_verified'])
            result.update(executor='running', preflight_passed=True)
            write_json(folder / 'result.json', result)
            attempt_before = before

            for attempt_number in range(1, max_attempts + 1):
                if (folder / 'cancel').exists():
                    result.update(executor='cancelled', game_result='unknown', next='observe_after_stop')
                    break
                attempt = {'attempt': attempt_number, 'before': attempt_before}
                result['attempts'].append(attempt)
                result.update(executor='running', game_result='unknown', next='poll')
                write_json(folder / 'result.json', result)

                watcher = LeakWatcher(
                    vision,
                    interval=interval,
                    evidence_dir=folder / f'attempt-{attempt_number}',
                )
                watcher.start()
                try:
                    execution = execute(
                        settings,
                        request['task'],
                        folder,
                        request.get('timeout', 180),
                        extra_cancel=watcher.cancel_event.is_set,
                    )
                finally:
                    watcher.stop()
                attempt['execution'] = execution
                guard_summary = watcher.summary()
                attempt['guard'] = guard_summary
                result['guard'] = guard_summary
                if (guard_summary.get('health') in ('degraded', 'recovered_after_degraded', 'awaiting_baseline')
                        or guard_summary.get('degraded_events', 0) > 0):
                    result.setdefault('guard_degraded_attempts', []).append({
                        'attempt': attempt_number,
                        'health': guard_summary.get('health'),
                        'reads': guard_summary.get('reads'),
                        'error_count': guard_summary.get('error_count'),
                        'consecutive_errors': guard_summary.get('consecutive_errors'),
                        'degraded_events': guard_summary.get('degraded_events'),
                        'baseline_established': guard_summary.get('baseline_life') is not None,
                    })
                    result['guard_warning'] = (
                        'guard_degraded: HUD observation was unhealthy during a guarded attempt; '
                        'leak protection may have been blind. Review guard_degraded_attempts and evidence.'
                    )
                try:
                    shutil.copyfile(folder / 'cli.log', folder / f'attempt-{attempt_number}-cli.log')
                except OSError:
                    pass

                if watcher.leak:
                    attempt['leak'] = dict(watcher.leak)
                    result['leak'] = dict(watcher.leak)
                    result.update(executor='cancelled', game_result='unknown', next='retry_after_leak')
                    write_json(folder / 'result.json', result)
                    leave = exit_battle(vision)
                    attempt['exit'] = leave
                    exit_after = leave.get('after') if isinstance(leave, dict) else None
                    if isinstance(exit_after, dict):
                        result['after'] = exit_after
                    write_json(folder / 'result.json', result)
                    if not leave.get('exit_verified'):
                        result['next'] = 'exit_not_verified'
                        result['executor'] = 'cancelled'
                        break
                    if attempt_number >= max_attempts:
                        result['next'] = 'leak_retry_exhausted'
                        result['executor'] = 'cancelled'
                        break
                    if (folder / 'cancel').exists():
                        result['next'] = 'observe_after_stop'
                        result['executor'] = 'cancelled'
                        break
                    try:
                        opened = vision.open_stage(expected_stage, mode=expected_mode)
                    except Exception as error:  # noqa: BLE001 - report a verified navigation failure
                        attempt['retry_error'] = str(error)
                        result['next'] = 'retry_navigation_failed'
                        result['executor'] = 'cancelled'
                        break
                    try:
                        retry_check = verify_copilot_stage(opened, context)
                    except ValueError as error:
                        attempt['retry_error'] = f'retry_stage_not_verified: {error}'
                        result['next'] = 'retry_navigation_failed'
                        result['executor'] = 'cancelled'
                        break
                    attempt['retry_mode_check'] = retry_check
                    attempt_before = opened
                    result.update(executor='running', game_result='unknown', next='retrying_after_leak')
                    write_json(folder / 'result.json', result)
                    continue

                after = vision.observe()
                result['after'] = after
                write_json(folder / 'result.json', {**result, 'executor': 'running'})
                for _ in range(3):
                    if execution.get('executor') != 'completed' or after.get('state') != 'unknown':
                        break
                    time.sleep(2)
                    after = vision.observe()
                    result['after'] = after
                    write_json(folder / 'result.json', {**result, 'executor': 'running'})
                attempt['after'] = after
                attempt_result = verdict(after, context.get('expected_kills', 400))
                attempt['game_result'] = attempt_result
                result.update(after=after, game_result=attempt_result, executor=execution.get('executor', 'failed'))
                result.pop('leak', None)
                if after.get('state') == 'in_battle':
                    result['next'] = 'monitor_or_resume'
                elif attempt_result == 'unknown':
                    result['next'] = 'observe_or_verify'
                elif result.get('guard_degraded_attempts'):
                    result['next'] = 'review_result_with_guard_warning'
                else:
                    result['next'] = 'review_result'
                break
            else:
                result['next'] = 'leak_retry_exhausted'
                result['executor'] = 'cancelled'
    except Exception as error:
        result.update(executor='error', error=str(error), next='inspect_evidence')
    finally:
        _cleanup_evidence(folder, result, run_started)
        write_json(folder / 'result.json', result)


def poll(run_id):
    folder = run_folder(run_id)
    result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
    if (folder / 'cli.log').exists():
        with (folder / 'cli.log').open(encoding='utf-8', errors='replace') as log:
            result['recent_events'] = [line.rstrip('\r\n') for line in deque(log, maxlen=12)]
    result['evidence_dir'] = str(folder)
    if (folder / 'verification.json').exists():
        result['verification'] = json.loads((folder / 'verification.json').read_text(encoding='utf-8'))
    result['handoff'] = handoff_summary(folder, result)
    return result


def handoff_summary(folder, result):
    """Describe saved evidence for an agent without inferring current game state."""
    context = result.get('context')
    warnings = []
    if context is None:
        try:
            context = json.loads((folder / 'request.json').read_text(encoding='utf-8')).get('context', {})
        except (OSError, ValueError, AttributeError) as error:
            context = {}
            warnings.append(f'Request unavailable: {error}')
    last_observation = result.get('after') or result.get('before') or {}
    evidence = {name: str(folder / name) for name in (
        'request.json', 'result.json', 'copilot.json', 'task.json',
        'cli.log', 'worker.log', 'verification.json', 'exit.json'
    ) if (folder / name).is_file()}
    screenshot = last_observation.get('screenshot')
    if screenshot:
        evidence['screenshot'] = screenshot
    executor = result.get('executor')
    next_action = result.get('next')
    if not next_action:
        next_action = 'poll' if executor in ('queued', 'starting', 'running') else 'observe_or_verify'
    return {
        'context': context,
        'parent_run_id': context.get('parent'),
        'executor': executor,
        'game_result': result.get('game_result', 'unknown'),
        'last_observation': {
            'phase': 'after' if result.get('after') else 'before' if result.get('before') else None,
            'state': last_observation.get('state', 'unknown'),
            'observed_at': last_observation.get('observed_at'),
            'screenshot': screenshot,
        },
        'evidence': evidence,
        'next': next_action,
        'requires_fresh_observation': True,
        'warnings': warnings,
    }


def cancel_and_wait(run_id, timeout=30):
    """Wait for the worker's terminal result before another device operation."""
    folder = run_folder(run_id)
    if not (folder / 'request.json').exists():
        raise ValueError('Unknown run')
    (folder / 'cancel').touch()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = poll(run_id)
        if result['executor'] in ('completed', 'failed', 'cancelled', 'timed_out', 'error'):
            return result['executor']
        time.sleep(.25)
    raise TimeoutError('executor_stop_not_verified: no game inputs sent')
