import io
import json
import tempfile
import threading
import unittest
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from maa_agent import cli, runner
from maa_agent.state import classify_stage_mode
from maa_agent.vision import Vision


def ocr(text, x, y, width=112, height=33, score=1.0):
    return {'text': text, 'box': [x, y, width, height], 'score': score}


RAID_WORDS = [ocr('普通难度', 677, 643, 101, 29), ocr('演习', 968, 640, 57, 32),
              ocr('开始突袭', 1120, 640, 112, 33)]
RAID_CAPABLE_NORMAL_WORDS = [ocr('突袭模式', 676, 641, 106, 32), ocr('演习', 965, 639, 61, 36),
                             ocr('开始行动', 1121, 640, 112, 33)]
PLAIN_NORMAL_WORDS = [ocr('演习', 965, 639, 61, 36), ocr('开始行动', 1121, 640, 112, 33)]


def ready(code, words):
    return {'state': 'stage_ready', 'stage_text': [code], 'words': list(words), 'observed_at': 't-ready'}


class StageModeClassificationTests(unittest.TestCase):
    def test_captured_raid_layout_is_raid(self):
        info = classify_stage_mode(RAID_WORDS)
        self.assertEqual(info['mode'], 'raid')
        self.assertEqual(info['start_label'], '开始突袭')
        self.assertEqual(info['switch_label'], '普通难度')
        self.assertTrue(info['raid_available'])
        self.assertEqual(info['switch_box'], [677, 643, 101, 29])

    def test_raid_capable_stage_in_normal_mode_is_normal(self):
        info = classify_stage_mode(RAID_CAPABLE_NORMAL_WORDS)
        self.assertEqual(info['mode'], 'normal')
        self.assertEqual(info['start_label'], '开始行动')
        self.assertEqual(info['switch_label'], '突袭模式')
        self.assertTrue(info['raid_available'])

    def test_plain_normal_stage_has_no_raid_switch(self):
        info = classify_stage_mode(PLAIN_NORMAL_WORDS)
        self.assertEqual(info['mode'], 'normal')
        self.assertIsNone(info['switch_label'])
        self.assertFalse(info['raid_available'])

    def test_absent_weak_or_outside_evidence_stays_unknown(self):
        cases = {
            'empty': [],
            'outside start ROI': [ocr('开始行动', 900, 640)],
            'outside vertical ROI': [ocr('开始行动', 1121, 500)],
            'low confidence': [ocr('开始行动', 1121, 640, score=.79)],
            'missing stage box': [{'text': '开始行动', 'score': 1.0}],
            'non numeric box': [{'text': '开始行动', 'box': ['x', 640, 112, 33], 'score': 1.0}],
        }
        for name, words in cases.items():
            with self.subTest(name):
                self.assertEqual(classify_stage_mode(words)['mode'], 'unknown')

    def test_conflicting_or_contradictory_controls_are_unknown(self):
        cases = {
            'both start labels': [ocr('开始行动', 1121, 640), ocr('开始突袭', 1120, 590)],
            'both switch labels': [ocr('突袭模式', 676, 641), ocr('普通难度', 677, 690), ocr('开始行动', 1121, 640)],
            'normal switch with raid start': [ocr('突袭模式', 676, 641), ocr('开始突袭', 1121, 640)],
            'normal difficulty with normal start': [ocr('普通难度', 677, 643, 101, 29), ocr('开始行动', 1121, 640)],
        }
        for name, words in cases.items():
            with self.subTest(name):
                self.assertEqual(classify_stage_mode(words)['mode'], 'unknown')

    def test_mode_words_elsewhere_on_the_screen_are_not_controls(self):
        title_words = [ocr('突袭模式', 100, 200, 106, 32), ocr('磨难', 900, 100, 100, 30)]
        info = classify_stage_mode(PLAIN_NORMAL_WORDS + title_words)
        self.assertEqual(info['mode'], 'normal')
        self.assertIsNone(info['switch_label'])
        self.assertNotEqual(classify_stage_mode(title_words)['mode'], 'hard')


class ModePreflightTests(unittest.TestCase):
    def test_matching_declared_modes_are_machine_verified(self):
        cases = [('normal', ready('HE-8', PLAIN_NORMAL_WORDS)),
                 ('normal', ready('HE-EX-7', RAID_CAPABLE_NORMAL_WORDS)),
                 ('raid', ready('HE-EX-7', RAID_WORDS))]
        for mode, observation in cases:
            with self.subTest(mode=mode):
                result = runner.verify_copilot_stage(
                    observation, {'expected_stage': observation['stage_text'][0], 'mode': mode})
                self.assertTrue(result['machine_verified'])
                self.assertEqual(result['expected'], mode)
                self.assertEqual(result['observed'], mode)

    def test_mode_or_stage_mismatch_is_rejected(self):
        cases = [('raid', ready('HE-EX-7', RAID_CAPABLE_NORMAL_WORDS), 'expected raid mode but observed normal'),
                 ('raid', ready('HE-EX-7', PLAIN_NORMAL_WORDS), 'expected raid mode but observed normal'),
                 ('normal', ready('HE-EX-7', RAID_WORDS), 'expected normal mode but observed raid'),
                 ('hard', ready('HE-EX-7', RAID_WORDS), 'declared hard mode conflicts'),
                 ('hard', ready('HE-EX-7', RAID_CAPABLE_NORMAL_WORDS), 'declared hard mode conflicts')]
        for mode, observation, message in cases:
            with self.subTest(mode=mode, words=observation['words'][-1]['text']):
                with self.assertRaisesRegex(ValueError, message):
                    runner.verify_copilot_stage(observation, {'expected_stage': 'HE-EX-7', 'mode': mode},
                                                allow_unverified_hard=True)
        with self.assertRaisesRegex(ValueError, 'expected stage must be visible'):
            runner.verify_copilot_stage(ready('HE-EX-6', RAID_WORDS), {'expected_stage': 'HE-EX-7', 'mode': 'raid'})
        with self.assertRaisesRegex(ValueError, 'invalid declared mode'):
            runner.verify_copilot_stage(ready('HE-EX-7', RAID_WORDS), {'expected_stage': 'HE-EX-7', 'mode': 'nightmare'})

    def test_hard_is_only_accepted_as_an_explicit_single_run_declaration(self):
        context = {'expected_stage': '14-1', 'mode': 'hard'}
        observation = ready('14-1', PLAIN_NORMAL_WORDS)
        with self.assertRaisesRegex(ValueError, 'not verified for automatic retry'):
            runner.verify_copilot_stage(observation, context)
        result = runner.verify_copilot_stage(observation, context, allow_unverified_hard=True)
        self.assertFalse(result['machine_verified'])
        self.assertTrue(result['accepted_by_declaration'])
        self.assertEqual(result['expected'], 'hard')


class StageModeNavigationTests(unittest.TestCase):
    def make_vision(self, observations):
        vision = Vision.__new__(Vision)
        vision.observe = Mock(side_effect=observations)
        vision.controller = Mock()
        vision.controller.post_click.return_value = Mock(done=True, succeeded=True)
        return vision

    def test_normal_screen_switches_to_raid_then_verifies(self):
        vision = self.make_vision([ready('OPERATIONHE-EX-7', RAID_CAPABLE_NORMAL_WORDS), ready('OPERATIONHE-EX-7', RAID_WORDS)])
        with patch('maa_agent.vision.time.sleep'):
            result = vision.open_stage('HE-EX-7', mode='raid')
        self.assertTrue(result['stage_verified'])
        self.assertTrue(result['mode_verified'])
        self.assertEqual(result['mode_controls']['mode'], 'raid')
        self.assertEqual(result['mode_switch'], {'from': 'normal', 'to': 'raid', 'clicked': [729, 657]})
        vision.controller.post_click.assert_called_once_with(729, 657)

    def test_already_raid_does_not_click(self):
        vision = self.make_vision([ready('OPERATIONHE-EX-7', RAID_WORDS)])
        result = vision.open_stage('HE-EX-7', mode='raid')
        self.assertTrue(result['mode_verified'])
        vision.controller.post_click.assert_not_called()

    def test_raid_screen_switches_back_to_normal_only_through_visible_control(self):
        vision = self.make_vision([ready('OPERATIONHE-EX-7', RAID_WORDS), ready('OPERATIONHE-EX-7', RAID_CAPABLE_NORMAL_WORDS)])
        with patch('maa_agent.vision.time.sleep'):
            result = vision.open_stage('HE-EX-7', mode='normal')
        self.assertTrue(result['mode_verified'])
        self.assertEqual(result['mode_controls']['mode'], 'normal')
        self.assertEqual(result['mode_switch'], {'from': 'raid', 'to': 'normal', 'clicked': [727, 657]})
        vision.controller.post_click.assert_called_once_with(727, 657)

    def test_missing_raid_switch_refuses_without_clicking(self):
        vision = self.make_vision([ready('HE-EX-7', PLAIN_NORMAL_WORDS)])
        with self.assertRaisesRegex(ValueError, 'mode_not_verified'):
            vision.open_stage('HE-EX-7', mode='raid')
        vision.controller.post_click.assert_not_called()

    def test_unknown_controls_refuse_without_clicking(self):
        vision = self.make_vision([ready('HE-EX-7', [])])
        with self.assertRaisesRegex(ValueError, 'mode_not_verified'):
            vision.open_stage('HE-EX-7', mode='normal')
        vision.controller.post_click.assert_not_called()

    def test_switch_is_clicked_once_and_must_be_confirmed(self):
        vision = self.make_vision([ready('OPERATIONHE-EX-7', RAID_CAPABLE_NORMAL_WORDS)]
                                  + [ready('OPERATIONHE-EX-7', RAID_CAPABLE_NORMAL_WORDS)] * 4)
        with patch('maa_agent.vision.time.sleep'):
            with self.assertRaisesRegex(ValueError, 'mode_switch_not_verified'):
                vision.open_stage('HE-EX-7', mode='raid')
        vision.controller.post_click.assert_called_once_with(729, 657)

    def test_stage_must_still_match_after_switching(self):
        vision = self.make_vision([ready('OPERATIONHE-EX-7', RAID_CAPABLE_NORMAL_WORDS)]
                                  + [ready('OPERATIONHE-EX-8', RAID_WORDS)] * 4)
        with patch('maa_agent.vision.time.sleep'):
            with self.assertRaisesRegex(ValueError, 'mode_switch_not_verified'):
                vision.open_stage('HE-EX-7', mode='raid')
        vision.controller.post_click.assert_called_once_with(729, 657)

    def test_hard_mode_is_never_navigated_automatically(self):
        vision = self.make_vision([])
        with self.assertRaisesRegex(ValueError, 'hard_mode_navigation_unsupported'):
            vision.open_stage('14-1', mode='hard')
        vision.observe.assert_not_called()


class FakeWatcher:
    instances = []

    def __init__(self, vision, *args, **kwargs):
        self.leak = None
        self.cancel_event = threading.Event()
        FakeWatcher.instances.append(self)

    def start(self):
        pass

    def stop(self):
        pass

    def summary(self):
        return {'abort_on_leak': True, 'reads': 5, 'leak': self.leak}


class GuardedModeIntegrationTests(unittest.TestCase):
    def guarded_request(self, mode, max_attempts=3, expected_stage='HE-EX-7'):
        return {
            'context': {
                'kind': 'copilot', 'expected_stage': expected_stage, 'mode': mode,
                'stage_id': 'act26side_ex07', 'expected_kills': 26,
                'guard': {'abort_on_leak': True, 'max_attempts': max_attempts, 'interval': .2},
            },
            'task': {'tasks': []}, 'timeout': 30,
        }

    def test_raid_leak_reopens_in_raid_and_retries_to_full_clear(self):
        ready_raid = ready('HE-EX-7', RAID_WORDS)
        settlement = {'state': 'settlement', 'stars': 3, 'observed_at': 't-settlement'}
        FakeWatcher.instances = []
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'request.json').write_text(json.dumps(self.guarded_request('raid')), encoding='utf-8')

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
                 patch('maa_agent.battle_exit.exit_battle', return_value={'exit_verified': True, 'after': {'state': 'navigable_page'}}):
                vision.return_value.observe.side_effect = [ready_raid, settlement]
                vision.return_value.open_stage.return_value = {**ready_raid, 'stage_verified': True, 'mode_verified': True}
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(execute.call_count, 2)
        vision.return_value.open_stage.assert_called_once_with('HE-EX-7', mode='raid')
        self.assertEqual(result['context']['mode'], 'raid')
        self.assertTrue(result['mode_verified'])
        self.assertEqual(result['mode_check']['observed'], 'raid')
        self.assertEqual(result['attempts'][0]['retry_mode_check']['observed'], 'raid')
        self.assertEqual(result['game_result'], 'full_clear')
        self.assertEqual(result['next'], 'review_result')

    def test_retry_is_cancelled_if_verified_reopen_returns_normal_mode(self):
        ready_raid = ready('HE-EX-7', RAID_WORDS)
        wrong_mode = ready('HE-EX-7', RAID_CAPABLE_NORMAL_WORDS)
        FakeWatcher.instances = []
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'request.json').write_text(json.dumps(self.guarded_request('raid')), encoding='utf-8')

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
                vision.return_value.observe.return_value = ready_raid
                vision.return_value.open_stage.return_value = wrong_mode
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(execute.call_count, 1)
        vision.return_value.open_stage.assert_called_once_with('HE-EX-7', mode='raid')
        self.assertEqual(result['executor'], 'cancelled')
        self.assertEqual(result['game_result'], 'unknown')
        self.assertEqual(result['next'], 'retry_navigation_failed')
        self.assertIn('retry_stage_not_verified', result['attempts'][0]['retry_error'])
        self.assertIn('expected raid mode but observed normal', result['attempts'][0]['retry_error'])
        self.assertEqual(len(result['attempts']), 1)

    def test_preflight_mode_mismatch_never_starts_executor(self):
        cases = [('raid', ready('HE-EX-7', RAID_CAPABLE_NORMAL_WORDS), 'expected raid mode but observed normal'),
                 ('normal', ready('HE-EX-7', RAID_WORDS), 'expected normal mode but observed raid')]
        for declared, observation, message in cases:
            with self.subTest(declared=declared), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                FakeWatcher.instances = []
                (folder / 'request.json').write_text(json.dumps(self.guarded_request(declared)), encoding='utf-8')
                with patch.object(runner, 'run_folder', return_value=folder), \
                     patch.object(runner.Settings, 'load'), \
                     patch.object(runner, 'device_lock', return_value=nullcontext()), \
                     patch.object(runner, 'execute') as execute, \
                     patch('maa_agent.vision.Vision') as vision, \
                     patch('maa_agent.guard.LeakWatcher', FakeWatcher):
                    vision.return_value.observe.return_value = observation
                    runner.worker('abc')
                    result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
                execute.assert_not_called()
                self.assertEqual(FakeWatcher.instances, [])
                self.assertEqual(result['executor'], 'error')
                self.assertFalse(result['preflight_passed'])
                self.assertIn(message, result['error'])

    def test_hard_guard_refuses_multiple_attempts_before_device_init(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'request.json').write_text(json.dumps(self.guarded_request('hard', 3)), encoding='utf-8')
            with patch.object(runner, 'run_folder', return_value=folder), \
                 patch.object(runner.Settings, 'load') as settings, \
                 patch('maa_agent.vision.Vision') as vision, \
                 patch.object(runner, 'execute') as execute:
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        settings.assert_not_called()
        vision.assert_not_called()
        execute.assert_not_called()
        self.assertEqual(result['executor'], 'error')
        self.assertEqual(result['next'], 'inspect_evidence')
        self.assertIn('hard_auto_retry_unsupported', result['error'])

    def test_hard_single_attempt_aborts_on_leak_but_never_reopens(self):
        plain = ready('14-1', PLAIN_NORMAL_WORDS)
        FakeWatcher.instances = []
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'request.json').write_text(
                json.dumps(self.guarded_request('hard', 1, expected_stage='14-1')), encoding='utf-8')

            def execute_side_effect(*args, **kwargs):
                FakeWatcher.instances[-1].leak = {'baseline_life': 3, 'detected_life': 2}
                return {'executor': 'cancelled'}

            with patch.object(runner, 'run_folder', return_value=folder), \
                 patch.object(runner.Settings, 'load'), \
                 patch.object(runner, 'device_lock', return_value=nullcontext()), \
                 patch.object(runner, 'execute', side_effect=execute_side_effect) as execute, \
                 patch('maa_agent.vision.Vision') as vision, \
                 patch('maa_agent.guard.LeakWatcher', FakeWatcher), \
                 patch('maa_agent.battle_exit.exit_battle', return_value={'exit_verified': True, 'after': {'state': 'navigable_page'}}) as leave:
                vision.return_value.observe.return_value = plain
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(execute.call_count, 1)
        leave.assert_called_once()
        vision.return_value.open_stage.assert_not_called()
        self.assertFalse(result['mode_verified'])
        self.assertEqual(result['mode_check']['expected'], 'hard')
        self.assertTrue(result['mode_check']['accepted_by_declaration'])
        self.assertEqual(result['next'], 'leak_retry_exhausted')
        self.assertEqual(result['executor'], 'cancelled')

    def test_unguarded_run_also_checks_declared_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            request = {'context': {'kind': 'copilot', 'expected_stage': 'HE-EX-7', 'mode': 'raid'},
                       'task': {'tasks': []}, 'timeout': 30}
            (folder / 'request.json').write_text(json.dumps(request), encoding='utf-8')
            with patch.object(runner, 'run_folder', return_value=folder), \
                 patch.object(runner.Settings, 'load'), \
                 patch.object(runner, 'device_lock', return_value=nullcontext()), \
                 patch.object(runner, 'execute') as execute, \
                 patch('maa_agent.vision.Vision') as vision:
                vision.return_value.observe.return_value = ready('HE-EX-7', RAID_CAPABLE_NORMAL_WORDS)
                runner.worker('abc')
                result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
        execute.assert_not_called()
        self.assertEqual(result['executor'], 'error')
        self.assertIn('expected raid mode but observed normal', result['error'])


class RunCopilotModeCliTests(unittest.TestCase):
    def run_cli(self, extra):
        output = io.StringIO()
        code = 0
        with tempfile.TemporaryDirectory() as temp:
            job = Path(temp) / 'copilot.json'
            job.write_text(json.dumps({'stage_name': 'act26side_ex07', 'actions': [{'type': 'SkillDaemon'}]}), encoding='utf-8')
            argv = ['maa-agent', 'run-copilot', str(job), '--expected-stage', 'HE-EX-7'] + extra
            with patch('sys.argv', argv), patch('maa_agent.cli.start_job', return_value={'run_id': 'test', 'executor': 'queued'}) as start, \
                 redirect_stdout(output):
                try:
                    cli.main()
                except SystemExit as stopped:
                    code = stopped.code
                return code, json.loads(output.getvalue()), start

    def test_default_mode_is_normal_and_recorded(self):
        code, _, start = self.run_cli(['--abort-on-leak'])
        self.assertEqual(code, 0)
        context = start.call_args.args[1]
        self.assertEqual(context['mode'], 'normal')
        self.assertEqual(context['guard']['max_attempts'], 3)

    def test_raid_mode_is_recorded_with_guard(self):
        code, _, start = self.run_cli(['--mode', 'raid', '--abort-on-leak', '--max-attempts', '3', '--current-formation'])
        self.assertEqual(code, 0)
        context = start.call_args.args[1]
        self.assertEqual(context['mode'], 'raid')
        self.assertEqual(context['guard']['max_attempts'], 3)
        self.assertEqual(context['expected_stage'], 'HE-EX-7')

    def test_hard_guard_multiple_attempts_is_rejected_without_starting_job(self):
        code, result, start = self.run_cli(['--mode', 'hard', '--abort-on-leak', '--max-attempts', '3'])
        self.assertEqual(code, 1)
        self.assertIn('hard_auto_retry_unsupported', result['error'])
        start.assert_not_called()

    def test_hard_single_attempt_is_allowed_and_recorded(self):
        code, _, start = self.run_cli(['--mode', 'hard', '--abort-on-leak', '--max-attempts', '1'])
        self.assertEqual(code, 0)
        context = start.call_args.args[1]
        self.assertEqual(context['mode'], 'hard')
        self.assertEqual(context['guard']['max_attempts'], 1)

    def test_unguarded_hard_run_records_declared_mode_for_progress(self):
        code, _, start = self.run_cli(['--mode', 'hard'])
        self.assertEqual(code, 0)
        context = start.call_args.args[1]
        self.assertEqual(context['mode'], 'hard')
        self.assertNotIn('guard', context)


if __name__ == '__main__':
    unittest.main()
