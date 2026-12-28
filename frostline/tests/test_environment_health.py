from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from environment_health import build_health_report  # noqa: E402


class EnvironmentHealthTests(unittest.TestCase):
    def _by_id(self, report):
        return {item["id"]: item for item in report["items"]}

    def test_demo_mode_is_intentional_and_unconfigured_ai_is_not_called_ready(self):
        report = build_health_report(snapshot={"source_mode": "demo", "real_problem": "未找到运行目录"}, ai_snapshot={"connected": False, "maa_backend": {"available": False, "message": "未部署"}}, ai_config={"provider": "openai_compatible"}, ai_key_present=False)
        items = self._by_id(report)
        self.assertEqual(report["overall"], "partial")
        self.assertEqual(items["data"]["status"], "demo")
        self.assertIn("虚构演示", items["data"]["summary"])
        self.assertIn("不是真实游戏记录", items["data"]["summary"])
        self.assertEqual(items["ai"]["status"], "info")
        self.assertIn("不会发送任何聊天内容", items["ai"]["summary"])
        self.assertEqual(items["maa_runtime"]["status"], "warning")
        self.assertEqual(items["external_tools"]["status"], "unverified")
        self.assertFalse(report["probed_external"])
        self.assertTrue(report["offline"])

    def test_ready_still_never_claims_external_device_or_real_model_verification(self):
        snapshot = {"source_mode": "real", "overview": {"chapter": {"title": "测试篇章", "cleared_entries": 3, "entry_count": 5}}}
        config = {"provider": "openai_compatible", "base_url": "https://example.invalid/v1", "model": "tool-model", "credential_target": "abcdef1234567890"}
        ai = {"connected": True, "model": "tool-model", "test_status": "ok", "test_message": "ok", "maa_backend": {"available": True, "message": "已检测到 Maa-Agent 工作区"}}
        report = build_health_report(snapshot=snapshot, ai_snapshot=ai, ai_config=config, ai_key_present=True)
        items = self._by_id(report)
        self.assertEqual(report["overall"], "app_ready")
        self.assertEqual(items["data"]["status"], "ok")
        self.assertIn("3 / 5", items["data"]["summary"])
        self.assertEqual(items["ai"]["status"], "ok")
        self.assertIn("/models 测试成功", items["ai"]["summary"])
        self.assertNotIn("Real device verified", report["detail"])
        self.assertIn("外部 MAA/ADB/设备与真实模型效果仍未自动验证", report["detail"])
        self.assertEqual(items["credential"]["status"], "ok")
        self.assertIn("abcdef1234…", items["credential"]["summary"])
        self.assertNotIn("abcdef1234567890", str(report))
        self.assertEqual(items["external_tools"]["status"], "unverified")
        self.assertEqual(items["tool_policy"]["status"], "ok")

    def test_missing_remote_key_and_bad_connection_test_are_actionable(self):
        config = {"provider": "openai_compatible", "base_url": "https://example.invalid/v1", "model": "tool-model", "credential_target": "abcdef1234567890"}
        ai = {"connected": False, "model": "tool-model", "config_error": "远程 AI 服务需要 API Key", "maa_backend": {"available": True, "message": "已就绪"}}
        report = build_health_report(snapshot={"source_mode": "demo"}, ai_snapshot=ai, ai_config=config, ai_key_present=False)
        items = self._by_id(report)
        self.assertEqual(items["ai"]["status"], "error")
        self.assertIn("远程 AI 服务需要 API Key", items["ai"]["summary"])
        self.assertIn("AI 设置", items["ai"]["action"])
        self.assertEqual(items["credential"]["status"], "warning")
        self.assertIn("没有找到已保存的 Key", items["credential"]["summary"])
        report = build_health_report(snapshot=None, ai_snapshot={"connected": True, "model": "tool-model", "test_status": "error", "test_message": "认证失败", "maa_backend": {"available": True}}, ai_config=config, ai_key_present=True, worker_error="stage_table_not_configured")
        items = self._by_id(report)
        self.assertEqual(items["data"]["status"], "error")
        self.assertIn("stage_table_not_configured", items["data"]["summary"])
        self.assertEqual(items["ai"]["status"], "warning")
        self.assertIn("连接测试失败", items["ai"]["summary"])
        self.assertIn("认证失败", items["ai"]["summary"])

    def test_dsh_optional_backend_and_credential_store_error_do_not_expose_secrets(self):
        config = {"provider": "dsh", "base_url": "https://example.invalid/v1", "model": "kept-model", "credential_target": "fedcba9876543210"}
        report = build_health_report(snapshot={"source_mode": "demo"}, ai_snapshot={"connected": False, "maa_backend": {"available": True}}, ai_config=config, ai_key_present=False, credential_error="credential store unavailable")
        items = self._by_id(report)
        self.assertEqual(items["ai"]["status"], "info")
        self.assertIn("DSH 可选后端", items["ai"]["summary"])
        self.assertEqual(items["credential"]["status"], "warning")
        self.assertIn("credential store unavailable", items["credential"]["summary"])
        self.assertNotIn("fedcba9876543210", str(report))

    def test_dsh_ready_is_optional_and_unavailable_active_dsh_is_warned(self):
        base = {"provider": "openai_compatible", "model": "tool-model", "credential_target": "abcdef1234567890"}
        ready = {"state": "ready", "label": "已验证 DSH 本地桥与会话可用", "detail": "只读状态检查成功。"}
        report = build_health_report(snapshot={"source_mode": "demo"}, ai_snapshot={"connected": True, "model": "tool-model", "maa_backend": {"available": True}}, ai_config=base, ai_key_present=True, dsh_status=ready)
        items = self._by_id(report)
        self.assertEqual(items["dsh"]["status"], "ok")
        self.assertIn("不会自动切换", items["dsh"]["action"])
        self.assertEqual(items["ai"]["status"], "ok")
        self.assertEqual(report["overall"], "partial")  # demo keeps it partial, not because DSH
        missing = {"state": "installed_no_bridge", "label": "发现 DSH 安装痕迹，但未检测到插件桥", "detail": "不影响自选直连。"}
        report = build_health_report(snapshot={"source_mode": "demo"}, ai_snapshot={"connected": True, "model": "tool-model"}, ai_config=base, ai_key_present=True, dsh_status=missing)
        items = self._by_id(report)
        self.assertEqual(items["dsh"]["status"], "info")
        self.assertEqual(items["ai"]["status"], "ok")
        old_dsh = {**base, "provider": "dsh"}
        report = build_health_report(snapshot={"source_mode": "demo"}, ai_snapshot={"connected": False}, ai_config=old_dsh, ai_key_present=True, dsh_status={"state": "unreachable", "label": "DSH 本地桥当前无法连接", "detail": "没有启动 DSH。"})
        items = self._by_id(report)
        self.assertEqual(items["ai"]["status"], "warning")
        self.assertIn("但会话当前未验证可用", items["ai"]["summary"])
        self.assertIn("没有启动 DSH", items["ai"]["summary"])
        self.assertEqual(items["dsh"]["status"], "warning")
        self.assertIn("切回直连", items["dsh"]["action"])
        ready_active = build_health_report(snapshot={"source_mode": "demo"}, ai_snapshot={"connected": False}, ai_config=old_dsh, ai_key_present=True, dsh_status=ready)
        self.assertEqual(self._by_id(ready_active)["ai"]["status"], "ok")
        self.assertIn("已验证本地桥与会话可用", self._by_id(ready_active)["ai"]["summary"])

    def test_uninitialized_or_hostile_extra_fields_are_ignored(self):
        report = build_health_report(snapshot=None, ai_snapshot=None, ai_config={"provider": "openai_compatible", "api_key": "sk-must-not-appear", "messages": ["private"]}, ai_key_present=False, worker_error="temporary error")
        serialized = str(report)
        self.assertNotIn("sk-must-not-appear", serialized)
        self.assertNotIn("private", serialized)
        items = self._by_id(report)
        self.assertEqual(items["data"]["status"], "error")
        self.assertIn("temporary error", items["data"]["summary"])
        self.assertEqual(report["overall"], "needs_attention")


if __name__ == "__main__":
    unittest.main()
