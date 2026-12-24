import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from maa_agent import runner
from maa_agent.housekeeping import prune_old_screenshots


class HousekeepingTests(unittest.TestCase):
    def test_prunes_only_old_images_and_keeps_jobs_results_and_json(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            observations = root / 'observations'
            observations.mkdir()
            old = time.time() - 7200
            new = time.time() + 60
            files = {
                'old_obs.png': (observations / 'old_obs.png', old),
                'old_obs.json': (observations / 'old_obs.json', old),
                'new_obs.png': (observations / 'new_obs.png', new),
                'old_top.png': (root / 'old_top.png', old),
                'new_top.jpg': (root / 'new_top.jpg', new),
                'job.json': (root / 'HE-EX7-108344-plus.json', old),
                'run_result.json': (root / 'runs' / 'abc' / 'result.json', old),
            }
            for path, stamp in files.values():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'x' * 10)
                os.utime(path, (stamp, stamp))
            summary = prune_old_screenshots(time.time(), root)
            self.assertEqual(summary['deleted_images'], 2)
            self.assertEqual(summary['deleted_bytes'], 20)
            self.assertFalse(files['old_obs.png'][0].exists())
            self.assertFalse(files['old_top.png'][0].exists())
            self.assertTrue(files['old_obs.json'][0].exists())
            self.assertTrue(files['new_obs.png'][0].exists())
            self.assertTrue(files['new_top.jpg'][0].exists())
            self.assertTrue(files['job.json'][0].exists())
            self.assertTrue(files['run_result.json'][0].exists())

    def test_worker_cleanup_hook_skips_temp_run_folders(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            result = {'preflight_passed': True}
            runner._cleanup_evidence(folder, result, time.time() - 1)
            self.assertNotIn('evidence_cleanup', result)

    def test_worker_cleanup_hook_runs_only_for_real_runtime_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / 'runs' / 'abc'
            folder.mkdir(parents=True)
            obs = root / 'observations'
            obs.mkdir()
            old = obs / 'old.png'
            old.write_bytes(b'1234')
            os.utime(old, (time.time() - 7200, time.time() - 7200))
            result = {'preflight_passed': True}
            with patch.object(runner, 'RUNTIME', root):
                runner._cleanup_evidence(folder, result, time.time())
            self.assertEqual(result['evidence_cleanup']['deleted_images'], 1)
            self.assertFalse(old.exists())
            self.assertTrue(result['evidence_cleanup']['scope'].endswith('OCR JSON retained'))


if __name__ == '__main__':
    unittest.main()
