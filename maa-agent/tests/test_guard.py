import json
import tempfile
import threading
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from maa_agent.cli import copilot_request
from maa_agent.guard import LeakWatcher
from maa_agent.state import interpret, parse_battle_hud
from maa_agent import runner


def control(text, x, y, width, height=32, score=1.0):
    return {'text': text, 'box': [x, y, width, height], 'score': score}


def stage_ready(code='HE-8', mode='normal'):
    words = [control('演习', 965, 639, 61, 36), control('开始行动', 1121, 640, 112, 33)]
    if mode == 'raid':
        words = [control('普通难度', 677, 643, 101, 29), control('演习', 966, 639, 60, 36),
                 control('开始突袭', 1121, 640, 111, 33)]
    elif mode == 'raid-capable-normal':
        words = [control('突袭模式', 676, 641, 106), control('演习', 965, 639, 61, 36),
                 control('开始行动', 1121, 640, 112, 33)]
    return {'state': 'stage_ready', 'stage_text': [code], 'words': words, 'observed_at': '2026-12-20T15:16:03Z'}


def hud(life, kills=22, total=26, observed_at='2026-12-20T15:19:47+00:00'):
    return {
        'kills': kills,
        'total': total,
        'remaining_life': life,
        'life_confidence': .999,
        'observed_at': observed_at,
    }


class HudParsingTests(unittest.TestCase):
    def test_parses_actual_he8_words(self):
        words = [
            {'text': 'ENEM', 'box': [489, 33, 33, 18], 'score': .88},
            {'text': '22/26', 'box': [538, 13, 76, 30], 'score': .999},
            {'text': '2', 'box': [753, 21, 12, 16], 'score': .999881},
        ]
        parsed = parse_battle_hud(words)
        self.assertEqual(parsed['kills'], 22)
        self.assertEqual(parsed['total'], 26)
        self.assertEqual(parsed['remaining_life'], 2)
        self.assertGreater(parsed['life_confidence'], .99)

    def test_stage_or_low_confidence_life_is_not_leak_evidence(self):
        words = [
            {'text': '3', 'box': [753, 21, 12, 16], 'score': .99},
            {'text': '1-4', 'box': [135, 420, 50, 20], 'score': .99},
        ]
        parsed = parse_battle_hud(words)
        self.assertIsNone(parsed['kills'])
        self.assertEqual(parsed['remaining_life'], 3)
        low = parse_battle_hud([{'text': '2', 'box': [753, 21, 12, 16], 'score': .5}])
        self.assertIsNone(low['remaining_life'])

    def test_in_battle_interpret_exposes_life(self):
        words = [
            {'text': '22/26', 'box': [538, 13, 76, 30], 'score': .999},
            {'text': '2', 'box': [753, 21, 12, 16], 'score': .999},
        ]
        result = interpret(words, {'battle': True})
        self.assertEqual(result['state'], 'in_battle')
        self.assertEqual(result['remaining_life'], 2)
        self.assertEqual(result['total'], 26)


class FakeHudVision:
    def __init__(self, lives):
        self.lives = list(lives)
        self.calls = 0

    def battle_hud(self, save_to=None):
        index = min(self.calls, len(self.lives) - 1)
        self.calls += 1
        value = self.lives[index]
        if value is None:
            return {'kills': None, 'total': None, 'remaining_life': None, 'observed_at': 't'}
        return hud(value, observed_at=f't{self.calls}')


class WatcherTests(unittest.TestCase):
    def test_life_drop_needs_confirmation_and_touches_cancel_event(self):
        watcher = LeakWatcher(FakeHudVision([3, 3, 2, 2]), interval=.01)
        watcher.start()
        try:
            self.assertTrue(watcher.cancel_event.wait(2))
        finally:
            watcher.stop()
        self.assertIsNotNone(watcher.leak)
        self.assertEqual(watcher.leak['baseline_life'], 3)
        self.assertEqual(watcher.leak['detected_life'], 2)
        self.assertEqual(watcher.leak['confirmed_reads'], 2)

    def test_single_bad_life_read_after_confirmed_baseline_does_not_leak(self):
        # A single erroneous read must be confirmed twice and must not reach
        # the baseline until the same value has been seen twice.
        watcher = LeakWatcher(FakeHudVision([3, 3, 2, 3]))
        for _ in range(4):
            watcher._poll_once()
        self.assertIsNone(watcher.leak)
        self.assertEqual(watcher.baseline_life, 3)
        self.assertEqual(watcher.last_life, 3)

    def test_recovery_then_confirmed_drop_leaks_only_after_two_reads(self):
        watcher = LeakWatcher(FakeHudVision([3, 3, 2, 3, 2, 2]))
        for _ in range(5):
            watcher._poll_once()
        self.assertIsNone(watcher.leak)
        self.assertEqual(watcher.baseline_life, 3)
        watcher._poll_once()
        self.assertIsNotNone(watcher.leak)

    def test_baseline_needs_two_matching_valid_reads(self):
        watcher = LeakWatcher(FakeHudVision([3, 2, None, 3]))
        for _ in range(4):
            watcher._poll_once()
        self.assertIsNone(watcher.leak)
        self.assertIsNone(watcher.baseline_life)
        self.assertEqual(watcher.baseline_candidate, 3)
        self.assertEqual(watcher.baseline_candidate_count, 1)

    def test_broken_baseline_pair_can_lock_on_a_fresh_matching_pair(self):
        watcher = LeakWatcher(FakeHudVision([4, 3, 3, 2, 2]))
        for _ in range(4):
            watcher._poll_once()
        self.assertEqual(watcher.baseline_life, 3)
        self.assertIsNone(watcher.leak)
        watcher._poll_once()
        self.assertIsNotNone(watcher.leak)
        self.assertEqual(watcher.leak['baseline_life'], 3)
        self.assertEqual(watcher.leak['detected_life'], 2)

    def test_missing_hud_does_not_set_baseline(self):
        watcher = LeakWatcher(FakeHudVision([None, 3, 3, 2, 2]))
        for _ in range(5):
            watcher._poll_once()
        self.assertEqual(watcher.baseline_life, 3)
        self.assertIsNotNone(watcher.leak)

    def test_healthy_watcher_reports_protecting_and_leak_confirmation(self):
        watcher = LeakWatcher(FakeHudVision([3, 3]))
        self.assertEqual(watcher.summary()['health'], 'awaiting_baseline')
        watcher._poll_once()
        self.assertEqual(watcher.summary()['health'], 'awaiting_baseline')
        watcher._poll_once()
        summary = watcher.summary()
        self.assertEqual(summary['health'], 'protecting')
        self.assertEqual(summary['degraded_events'], 0)
        self.assertEqual(summary['consecutive_errors'], 0)
        watcher = LeakWatcher(FakeHudVision([3, 3, 2, 2]))
        for _ in range(4):
            watcher._poll_once()
        self.assertIsNotNone(watcher.leak)
        self.assertEqual(watcher.summary()['health'], 'leak_confirmed')

    def test_transient_errors_below_threshold_do_not_mark_guard_degraded(self):
        vision = SequenceVision([RuntimeError('capture 1'), RuntimeError('capture 2'), 3, 3, 2, 2])
        watcher = LeakWatcher(vision)
        for _ in range(2):
            watcher._poll_once()
        summary = watcher.summary()
        self.assertEqual(summary['health'], 'awaiting_baseline')
        self.assertEqual(summary['consecutive_errors'], 2)
        self.assertEqual(summary['max_consecutive_errors_seen'], 2)
        self.assertEqual(summary['degraded_events'], 0)
        for _ in range(4):
            watcher._poll_once()
        self.assertIsNotNone(watcher.leak)
        self.assertEqual(watcher.degraded_events, 0)
        self.assertEqual(watcher.max_consecutive_errors_seen, 2)

    def test_repeated_capture_errors_degrade_then_successful_capture_resets_streak(self):
        vision = SequenceVision([
            RuntimeError('capture 1'), RuntimeError('capture 2'), RuntimeError('capture 3'),
            3, 3, 2, 2,
        ])
        watcher = LeakWatcher(vision)
        for _ in range(3):
            watcher._poll_once()
        summary = watcher.summary()
        self.assertEqual(summary['health'], 'degraded')
        self.assertEqual(summary['consecutive_errors'], 3)
        self.assertEqual(summary['max_consecutive_errors_seen'], 3)
        self.assertEqual(summary['degraded_events'], 1)
        self.assertEqual(summary['error_count'], 3)
        self.assertEqual(summary['reads'], 0)
        self.assertIsNone(summary['baseline_life'])
        # One valid frame proves capture recovered but is not yet a baseline.
        watcher._poll_once()
        summary = watcher.summary()
        self.assertEqual(summary['health'], 'awaiting_baseline')
        self.assertEqual(summary['consecutive_errors'], 0)
        self.assertEqual(summary['degraded_events'], 1)
        self.assertEqual(summary['reads'], 1)
        watcher._poll_once()
        self.assertEqual(watcher.summary()['health'], 'recovered_after_degraded')
        self.assertEqual(watcher.baseline_life, 3)
        watcher._poll_once()
        watcher._poll_once()
        self.assertIsNotNone(watcher.leak)
        summary = watcher.summary()
        self.assertEqual(summary['health'], 'leak_confirmed')
        self.assertEqual(summary['degraded_events'], 1)
        self.assertEqual(summary['max_consecutive_errors_seen'], 3)
        self.assertEqual(summary['leak']['baseline_life'], 3)
        self.assertEqual(summary['leak']['detected_life'], 2)

    def test_successful_capture_without_hud_breaks_error_streak(self):
        vision = SequenceVision([RuntimeError('capture 1'), RuntimeError('capture 2'), None, RuntimeError('capture 3')])
        watcher = LeakWatcher(vision)
        for _ in range(4):
            watcher._poll_once()
        summary = watcher.summary()
        # Loading/menu frames are not capture failures, but the final error is a new streak.
        self.assertEqual(summary['error_count'], 3)
        self.assertEqual(summary['consecutive_errors'], 1)
        self.assertEqual(summary['max_consecutive_errors_seen'], 2)
        self.assertEqual(summary['degraded_events'], 0)
        self.assertEqual(summary['health'], 'awaiting_baseline')

    def test_second_degraded_streak_counts_as_a_new_event(self):
        vision = SequenceVision([
            RuntimeError('1'), RuntimeError('2'), RuntimeError('3'), 3, 3,
            RuntimeError('4'), RuntimeError('5'), RuntimeError('6'),
        ])
        watcher = LeakWatcher(vision)
        for _ in range(8):
            watcher._poll_once()
        summary = watcher.summary()
        self.assertEqual(summary['degraded_events'], 2)
        self.assertEqual(summary['error_count'], 6)
        self.assertEqual(summary['max_consecutive_errors_seen'], 3)
        self.assertEqual(summary['health'], 'degraded')
        self.assertEqual(summary['baseline_life'], 3)


class SequenceVision:
    def __init__(self, steps):
        self.steps = list(steps)

    def battle_hud(self, save_to=None):
        value = self.steps.pop(0)
        if isinstance(value, Exception):
            raise value
        if value is None:
            return {'kills': None, 'total': None, 'remaining_life': None, 'observed_at': 't'}
        return hud(value)


class FakeWatcher:
    instances = []

    def __init__(self, vision, *args, **kwargs):
        self.leak = None
        self.cancel_event = threading.Event()
        self.summary_value = {'abort_on_leak': True, 'reads': 5, 'health': 'protecting', 'degraded_events': 0}
        FakeWatcher.instances.append(self)

    def start(self):
        pass

    def stop(self):
        pass

    def summary(self):
        return {**self.summary_value, 'leak': self.leak}


class GuardedWorkerTests(unittest.TestCase):
    def test_leak_aborts_then_reopens_and_retries_to_full_clear(self):
        ready = stage_ready()
        settlement = {'state': 'settlement', 'stars': 3, 'observed_at': '2026-12-20T15:25:00Z'}
        FakeWatcher.instances = []
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            request = {
                'context': {
                    'kind': 'copilot', 'expected_stage': 'HE-8', 'mode': 'normal', 'stage_id': 'act26side_08',
                    'expected_kills': 26, 'guard': {'abort_on_leak': True, 'max_attempts': 3, 'interval': .2},
                },
                'task': {'tasks': []}, 'timeout': 30,
            }
            (folder / 'request.json').write_text(json.dumps(request), encoding='utf-8')

            def execute_side_effect(*args, **kwargs):
                if len(FakeWatcher.instances) == 1:
                    FakeWatcher.instances[-1].leak = {'baseline_life': 3, 'detected_life': 2}
                    return {'executor': 'cancelled'}
                return {'executor': 'completed'}

            with patch.object(runner, 'run_folder', return_value=folder), \
                 patch.object(runner.Settings, 'load'), \
                 patch.object(runner, 'device_lock', return_value=nullcontext()), \
                 patch.object(runner, 'execute', side_effect=execute_side_effect) as execute, \
                 patch('maa_agent.vision.Vision') as vision, \
                 patch('maa_agent.guard.LeakWatcher', FakeWatcher), \
                 patch('maa_agent.battle_exit.exit_battle', return_value={'exit_verified': True, 'after': {'state': 'navigable_page'}}) as leave:
                vision.return_value.observe.side_effect = [ready, settlement]
                vision.return_value.open_stage.return_value = {**ready, 'stage_verified': True, 'mode_verified': True}
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
                self.assertTrue(result['mode_verified'])
                self.assertEqual(execute.call_count, 2)
                leave.assert_called_once()
                vision.return_value.open_stage.assert_called_once_with('HE-8', mode='normal')
                self.assertEqual(result['game_result'], 'full_clear')
                self.assertEqual(result['executor'], 'completed')
                self.assertEqual(result['after']['state'], 'settlement')
                self.assertEqual(len(result['attempts']), 2)
                self.assertEqual(result['attempts'][0]['leak']['baseline_life'], 3)
                self.assertEqual(result['next'], 'review_result')

    def test_max_attempts_one_never_retries_after_leak(self):
        ready = stage_ready()
        FakeWatcher.instances = []
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            request = {
                'context': {'kind': 'copilot', 'expected_stage': 'HE-8', 'mode': 'normal', 'stage_id': 'act26side_08',
                            'guard': {'abort_on_leak': True, 'max_attempts': 1, 'interval': .2}},
                'task': {}, 'timeout': 30,
            }
            (folder / 'request.json').write_text(json.dumps(request), encoding='utf-8')

            def execute_side_effect(*args, **kwargs):
                FakeWatcher.instances[-1].leak = {'baseline_life': 3, 'detected_life': 2}
                return {'executor': 'cancelled'}

            with patch.object(runner, 'run_folder', return_value=folder), \
                 patch.object(runner.Settings, 'load'), \
                 patch.object(runner, 'device_lock', return_value=nullcontext()), \
                 patch.object(runner, 'execute', side_effect=execute_side_effect) as execute, \
                 patch('maa_agent.vision.Vision') as vision, \
                 patch('maa_agent.guard.LeakWatcher', FakeWatcher), \
                 patch('maa_agent.battle_exit.exit_battle', return_value={'exit_verified': True, 'after': {'state': 'navigable_page'}}):
                vision.return_value.observe.return_value = ready
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
                self.assertEqual(execute.call_count, 1)
                vision.return_value.open_stage.assert_not_called()
                self.assertEqual(result['next'], 'leak_retry_exhausted')
                self.assertEqual(result['executor'], 'cancelled')
                self.assertEqual(result['game_result'], 'unknown')
                self.assertEqual(result['after']['state'], 'navigable_page')

    def test_degraded_guard_keeps_actual_result_but_requires_warning_review(self):
        ready = stage_ready()
        settlement = {'state': 'settlement', 'stars': 3, 'observed_at': 't-settlement'}
        FakeWatcher.instances = []
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            request = {
                'context': {
                    'kind': 'copilot', 'expected_stage': 'HE-8', 'mode': 'normal', 'stage_id': 'act26side_08',
                    'expected_kills': 26, 'guard': {'abort_on_leak': True, 'max_attempts': 3, 'interval': .2},
                },
                'task': {'tasks': []}, 'timeout': 30,
            }
            (folder / 'request.json').write_text(json.dumps(request), encoding='utf-8')

            def execute_side_effect(*args, **kwargs):
                FakeWatcher.instances[-1].summary_value = {
                    'abort_on_leak': True, 'reads': 0, 'health': 'degraded', 'error_count': 3,
                    'consecutive_errors': 3, 'degraded_events': 1, 'baseline_life': None,
                }
                return {'executor': 'completed'}

            with patch.object(runner, 'run_folder', return_value=folder), \
                 patch.object(runner.Settings, 'load'), \
                 patch.object(runner, 'device_lock', return_value=nullcontext()), \
                 patch.object(runner, 'execute', side_effect=execute_side_effect) as execute, \
                 patch('maa_agent.vision.Vision') as vision, \
                 patch('maa_agent.guard.LeakWatcher', FakeWatcher):
                vision.return_value.observe.side_effect = [ready, settlement]
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(execute.call_count, 1)
        # The settlement is still reported truthfully, but it is not presented as leak-protected.
        self.assertEqual(result['game_result'], 'full_clear')
        self.assertEqual(result['executor'], 'completed')
        self.assertEqual(result['next'], 'review_result_with_guard_warning')
        self.assertIn('guard_degraded', result['guard_warning'])
        self.assertEqual(result['guard']['health'], 'degraded')
        self.assertEqual(result['guard_degraded_attempts'], [{
            'attempt': 1, 'health': 'degraded', 'reads': 0, 'error_count': 3,
            'consecutive_errors': 3, 'degraded_events': 1, 'baseline_established': False,
        }])

    def test_current_formation_flag_disables_only_auto_formation(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / 'copilot.json'
            file.write_text(json.dumps({'stage_name': 'HE-8', 'actions': [{'type': 'SkillDaemon'}]}), encoding='utf-8')
            auto, _ = copilot_request(file)
            current, _ = copilot_request(file, current_formation=True)
            self.assertTrue(auto['tasks'][0]['params']['formation'])
            self.assertEqual(auto['tasks'][0]['params']['formation_index'], 4)
            self.assertFalse(current['tasks'][0]['params']['formation'])
            self.assertNotIn('formation_index', current['tasks'][0]['params'])


if __name__ == '__main__':
    unittest.main()
