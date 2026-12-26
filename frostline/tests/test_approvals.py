from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from approvals import ApprovalGate  # noqa: E402


class ApprovalGateTests(unittest.TestCase):
    def _decide(self, gate, request, approved, delay=0.03):
        result = {}

        def run():
            time.sleep(delay)
            result["resolved"] = gate.resolve(request.id, approved)

        thread = threading.Thread(target=run)
        thread.start()
        decision, item = gate.wait()
        thread.join(timeout=2)
        return decision, item, result.get("resolved")

    def test_explicit_ui_approval_is_required_and_one_shot(self):
        gate = ApprovalGate(timeout=5.0)
        request = gate.request("maa_start_copilot", "Title", "Summary", ["detail"])
        self.assertEqual(gate.pending()["tool"], "maa_start_copilot")
        self.assertFalse(gate.resolve("wrong", True))
        decision, item, resolved = self._decide(gate, request, True)
        self.assertEqual(decision, "approved")
        self.assertEqual(item.id, request.id)
        self.assertTrue(resolved)
        self.assertIsNone(gate.pending())
        self.assertFalse(gate.resolve(request.id, True))

    def test_deny_and_non_boolean_truthy_are_not_approval(self):
        gate = ApprovalGate(timeout=5.0)
        request = gate.request("maa_start_copilot", "T", "S")
        decision, _, resolved = self._decide(gate, request, "yes")
        self.assertEqual(decision, "denied")
        self.assertTrue(resolved)
        second = gate.request("maa_start_copilot", "T", "S")
        decision, _, resolved = self._decide(gate, second, False)
        self.assertEqual(decision, "denied")
        self.assertTrue(resolved)

    def test_missing_decision_expires_to_deny(self):
        gate = ApprovalGate(timeout=1.0)
        gate.request("maa_start_copilot", "T", "S")
        started = time.monotonic()
        decision, _ = gate.wait()
        self.assertEqual(decision, "expired")
        self.assertGreaterEqual(time.monotonic() - started, 0.9)
        self.assertIsNone(gate.pending())

    def test_cancel_while_waiting_denies_and_never_approves(self):
        gate = ApprovalGate(timeout=30.0)
        gate.request("maa_start_copilot", "T", "S")
        cancel = threading.Event()

        def run():
            time.sleep(0.03)
            gate.cancel()
            cancel.set()

        thread = threading.Thread(target=run)
        thread.start()
        decision, _ = gate.wait(cancel)
        thread.join(timeout=2)
        self.assertEqual(decision, "cancelled")
        self.assertIsNone(gate.pending())

    def test_only_one_pending_request_and_no_public_auto_approval_flag(self):
        gate = ApprovalGate(timeout=5.0)
        request = gate.request("maa_start_copilot", "T", "S")
        self.assertNotIn("approved", request.public())
        self.assertNotIn("decision", request.public())
        with self.assertRaises(RuntimeError):
            gate.request("maa_start_copilot", "T2", "S2")
        gate.cancel()
        decision, _ = gate.wait()
        self.assertEqual(decision, "cancelled")


if __name__ == "__main__":
    unittest.main()
