from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tool_activity import format_tool_activity, trace_entry  # noqa: E402


class ToolActivityTests(unittest.TestCase):
    def test_trace_entry_classifies_readonly_safety_control_and_rejected(self):
        self.assertEqual(trace_entry(1, "get_progress_overview", True), {"round": 1, "name": "get_progress_overview", "ok": True, "scope": "readonly", "approval": "not_required"})
        self.assertEqual(trace_entry(2, "maa_poll_run", True)["scope"], "readonly")
        self.assertEqual(trace_entry(3, "maa_cancel_run", True)["scope"], "safety_stop")
        self.assertEqual(trace_entry(4, "maa_start_copilot", False, "denied"), {"round": 4, "name": "maa_start_copilot", "ok": False, "scope": "control", "approval": "denied"})
        self.assertEqual(trace_entry(5, "get_filesystem", False)["scope"], "rejected")

    def test_readonly_and_control_outcomes_are_visually_and_textually_distinct(self):
        trace = [
            trace_entry(1, "get_progress_overview", True),
            trace_entry(1, "maa_start_copilot", False, "denied"),
            trace_entry(2, "maa_start_copilot", True, "approved"),
            trace_entry(3, "maa_cancel_run", True),
            trace_entry(4, "get_filesystem", False),
        ]
        text = format_tool_activity(trace)
        self.assertIn("本轮工具活动记录", text)
        self.assertIn("[只读进度查询 · 自动执行] 读取进度概览 — 成功", text)
        self.assertIn("[高风险控制 · 你未批准] 启动 Maa-Agent Copilot — 未执行", text)
        self.assertIn("[高风险控制 · 已获你本次批准] 启动 Maa-Agent Copilot — 调用成功", text)
        self.assertIn("[安全停止请求 · 自动执行] 请求取消 Maa-Agent 任务 — 请求已受理", text)
        self.assertIn("[未注册工具 · 已拒绝] 未注册工具 — 未执行", text)
        self.assertIn("不含参数与结果", text)
        self.assertIn("脱敏审计", text)

    def test_expired_and_cancelled_approval_never_look_like_execution(self):
        for outcome in ("denied", "expired", "cancelled"):
            text = format_tool_activity([trace_entry(1, "maa_start_copilot", False, outcome)])
            self.assertIn("你未批准", text)
            self.assertIn("未执行", text)
            self.assertNotIn("调用成功", text)
        failed = format_tool_activity([trace_entry(1, "maa_start_copilot", False, "approved")])
        self.assertIn("已获你本次批准", failed)
        self.assertIn("调用失败", failed)

    def test_formatter_ignores_secret_arguments_and_results_and_limits_rows(self):
        hostile = {"round": 1, "name": "maa_start_copilot", "ok": True, "scope": "control", "approval": "approved", "arguments": "sk-secret-never-render", "result": "private evidence", "api_key": "another-secret"}
        text = format_tool_activity([hostile] * 30)
        self.assertNotIn("sk-secret", text)
        self.assertNotIn("private evidence", text)
        self.assertNotIn("another-secret", text)
        self.assertIn("另有 6 条活动未在此展开", text)
        self.assertEqual(format_tool_activity([]), "")
        self.assertEqual(format_tool_activity(None), "")

    def test_malformed_rows_do_not_break_ui_formatting(self):
        text = format_tool_activity([None, "bad", {}, {"name": "get_progress_overview", "ok": True}])
        self.assertIn("读取进度概览 — 成功", text)
        self.assertEqual(text.count("本轮工具活动记录"), 1)


if __name__ == "__main__":
    unittest.main()
