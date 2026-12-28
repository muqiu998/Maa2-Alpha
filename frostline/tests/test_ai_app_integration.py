from pathlib import Path
import importlib.util
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_settings  # noqa: E402

SECRET = "test-secret-1234567890"
HAS_IMGUI = importlib.util.find_spec("imgui_bundle") is not None


@unittest.skipUnless(HAS_IMGUI, "requires imgui-bundle installed from frostline/requirements.txt to import main")
class AIAppIntegrationTests(unittest.TestCase):
    def test_direct_mode_context_labels_demo_and_real_progress(self):
        import main
        from demo_data import build_demo_snapshot

        app = object.__new__(main.FrostlineApp)
        app.ai_config = {"provider": "openai_compatible"}
        self.assertTrue(app._is_direct_ai_active())
        app.ai_config = {"provider": "dsh"}
        self.assertFalse(app._is_direct_ai_active())
        app.ai_config = {"provider": "openai_compatible"}
        app.snapshot = build_demo_snapshot()
        demo_text = app._ai_context_text()
        self.assertIn("原创虚构演示", demo_text)
        self.assertIn("极光航线", demo_text)
        self.assertIn("15 / 17", demo_text)
        self.assertIn("不是用户真实进度", demo_text)
        real_state = {
            "generated_at": "2026-01-01T00:00:00Z",
            "overview": {"total_chapters": 2, "total_entries": 8, "run_count": 3},
            "chapter": {"key": "fixture", "title": "测试进度", "prefix": "T", "current_chapter_key": "fixture", "cleared_entries": 3, "entry_count": 5, "node_count": 4, "current": {"code": "T-04", "name": "测试关卡", "mode": "normal", "cleared": False, "attempt_status": "failed"}},
        }
        app.snapshot = {"source_mode": "real", "overview": real_state, "chapter": real_state}
        real_text = app._ai_context_text()
        self.assertIn("真实进度", real_text)
        self.assertIn("测试进度", real_text)
        self.assertIn("3 / 5", real_text)
        self.assertIn("失败", real_text)
        self.assertNotIn("原创虚构演示", real_text)
        self.assertNotIn("Authorization", real_text)

    def test_save_draft_updates_worker_without_persisting_plaintext_key(self):
        import main

        class _Worker:
            def __init__(self):
                self.configs = []

            def update_config(self, config):
                self.configs.append(dict(config))

        app = object.__new__(main.FrostlineApp)
        app.ai_secret_store = ai_settings.MemorySecretStore()
        app.ai_draft_provider = "openai_compatible"
        app.ai_draft_base_url = "http://127.0.0.1:1234/v1"
        app.ai_draft_model = "mock-model"
        app.ai_api_key_input = SECRET
        app.ai_worker = _Worker()
        app.ai_config = ai_settings.default_ai_config()
        app.ai_status = ""
        app.ai_status_kind = ""
        app.chat_snapshot = {"old": True}
        app.chat_error = "old"
        app.chat_input_active = True
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            with patch.object(main, "AI_CONFIG_PATH", path):
                app._save_ai_draft()
            raw = path.read_text(encoding="utf-8")
        self.assertEqual(app.ai_status_kind, "ok")
        self.assertIn("Windows 凭据管理器", app.ai_status)
        self.assertEqual(app.ai_api_key_input, "")
        self.assertEqual(app.ai_config["model"], "mock-model")
        self.assertNotIn(SECRET, raw)
        self.assertNotIn(SECRET, str(app.ai_worker.configs))
        self.assertEqual(len(app.ai_worker.configs), 1)
        self.assertTrue(app.ai_worker.configs[0]["credential_target"])
        self.assertEqual(app.ai_secret_store.get_secret(app.ai_worker.configs[0]["credential_target"]), SECRET)
        self.assertTrue(app.ai_key_present)
        self.assertIsNone(app.chat_snapshot)
        self.assertFalse(app.chat_input_active)

    def test_explicit_clear_deletes_only_credential_and_resets_worker_without_echoing_key(self):
        import main

        class _Worker:
            def __init__(self):
                self.configs = []

            def update_config(self, config):
                self.configs.append(dict(config))

        app = object.__new__(main.FrostlineApp)
        app.ai_secret_store = ai_settings.MemorySecretStore()
        app.ai_draft_provider = "openai_compatible"
        app.ai_draft_base_url = "https://example.invalid/v1"
        app.ai_draft_model = "mock-model"
        app.ai_api_key_input = SECRET
        app.ai_worker = _Worker()
        app.ai_config = ai_settings.default_ai_config()
        app.ai_status = ""
        app.ai_status_kind = ""
        app.chat_snapshot = {"old": True}
        app.chat_error = "old"
        app.chat_input_active = True
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            with patch.object(main, "AI_CONFIG_PATH", path):
                app._save_ai_draft()
            raw_before = path.read_text(encoding="utf-8")
            target = app.ai_config["credential_target"]
            self.assertTrue(app.ai_key_present)
            self.assertIsNotNone(app.ai_secret_store.get_secret(target))
            self.assertTrue(app._clear_ai_saved_key())
            raw_after = path.read_text(encoding="utf-8")
        self.assertEqual(raw_before, raw_after)
        self.assertIsNone(app.ai_secret_store.get_secret(target))
        self.assertFalse(app.ai_key_present)
        self.assertEqual(app.ai_api_key_input, "")
        self.assertEqual(app.ai_status_kind, "ok")
        self.assertIn("已清除当前地址保存的 API Key", app.ai_status)
        self.assertIn(target[:10], app.ai_status)
        self.assertIn("重新输入并保存 Key", app.ai_status)
        self.assertNotIn(SECRET, app.ai_status)
        self.assertNotIn(SECRET, raw_after)
        self.assertEqual(len(app.ai_worker.configs), 2)
        self.assertEqual(app.ai_worker.configs[-1]["credential_target"], target)
        self.assertEqual(app.ai_worker.configs[-1]["base_url"], "https://example.invalid/v1")
        self.assertNotIn(SECRET, str(app.ai_worker.configs))
        self.assertIsNone(app.chat_snapshot)
        self.assertFalse(app.chat_input_active)
        # Second explicit clear is a harmless no-op and does not touch worker again.
        self.assertFalse(app._clear_ai_saved_key())
        self.assertEqual(app.ai_status_kind, "info")
        self.assertIn("没有可清除", app.ai_status)
        self.assertEqual(len(app.ai_worker.configs), 2)

    def test_clear_key_failure_is_reported_without_deleting_or_echoing_secret(self):
        import main

        class _Worker:
            def __init__(self):
                self.calls = 0

            def update_config(self, config):
                self.calls += 1

        class _FailingStore(ai_settings.MemorySecretStore):
            def delete_secret(self, target):
                raise ai_settings.SecretStoreError("Windows credential delete denied")

        app = object.__new__(main.FrostlineApp)
        app.ai_secret_store = _FailingStore()
        target = ai_settings.credential_target_for("https://example.invalid/v1")
        app.ai_secret_store.set_secret(target, SECRET)
        app.ai_config = {"provider": "openai_compatible", "base_url": "https://example.invalid/v1", "model": "mock-model", "credential_target": target}
        app.ai_api_key_input = ""
        app.ai_worker = _Worker()
        app.ai_status = ""
        app.ai_status_kind = ""
        self.assertFalse(app._clear_ai_saved_key())
        self.assertEqual(app.ai_status_kind, "error")
        self.assertIn("清除已保存的 API Key 失败", app.ai_status)
        self.assertNotIn(SECRET, app.ai_status)
        self.assertEqual(app.ai_secret_store.get_secret(target), SECRET)
        self.assertEqual(app.ai_worker.calls, 0)

    def test_unverified_dsh_cannot_be_saved_as_active_backend(self):
        import main

        class _Worker:
            def __init__(self):
                self.calls = 0

            def update_config(self, config):
                self.calls += 1

        app = object.__new__(main.FrostlineApp)
        app.ai_secret_store = ai_settings.MemorySecretStore()
        app.ai_draft_provider = "dsh"
        app.ai_draft_base_url = ""
        app.ai_draft_model = ""
        app.ai_api_key_input = ""
        app.ai_worker = _Worker()
        app.ai_config = ai_settings.default_ai_config()
        app.ai_status = ""
        app.ai_status_kind = ""
        app.dsh_snapshot = {"state": "installed_no_bridge"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            with patch.object(main, "AI_CONFIG_PATH", path):
                app._save_ai_draft()
            self.assertFalse(path.exists())
        self.assertEqual(app.ai_status_kind, "error")
        self.assertIn("尚未通过只读本地桥验证", app.ai_status)
        self.assertEqual(app.ai_config["provider"], "openai_compatible")
        self.assertEqual(app.ai_worker.calls, 0)

    def test_poll_integrations_only_selects_dsh_after_user_requested_ready_verification(self):
        import main

        class _Dsh:
            def __init__(self, state, generation):
                self.state = state
                self.generation = generation

            def snapshot(self):
                return {"state": self.state, "label": "label", "detail": "detail", "generation": self.generation, "verifying": False}

        class _Local:
            def snapshot(self):
                return {"status": "idle", "results": [], "message": "", "generation": 0}

        app = object.__new__(main.FrostlineApp)
        app.ai_draft_provider = "openai_compatible"
        app.ai_status = "unchanged"
        app.ai_status_kind = "info"
        app._dsh_generation = 0
        app._dsh_verify_requested = False
        app.local_model_discovery = _Local()
        app._local_model_generation = 0
        # Background auto-check becomes ready: visible state updates, provider intent does not.
        app.dsh_integration = _Dsh("ready", 1)
        app._poll_integrations()
        self.assertEqual(app.ai_draft_provider, "openai_compatible")
        self.assertEqual(app.ai_status, "unchanged")
        self.assertEqual(app.dsh_snapshot["state"], "ready")
        # Explicit click requested reuse; verified readiness selects only a draft, never saves.
        app.ai_draft_provider = "openai_compatible"
        app._dsh_verify_requested = True
        app.dsh_integration = _Dsh("ready", 2)
        app._poll_integrations()
        self.assertEqual(app.ai_draft_provider, "dsh")
        self.assertEqual(app.ai_status_kind, "ok")
        self.assertIn("点击「保存 DSH 选择」", app.ai_status)
        self.assertFalse(app._dsh_verify_requested)
        # Failed explicit verification leaves direct draft unchanged and reports why.
        app.ai_draft_provider = "openai_compatible"
        app._dsh_verify_requested = True
        app.dsh_integration = _Dsh("unreachable", 3)
        app._poll_integrations()
        self.assertEqual(app.ai_draft_provider, "openai_compatible")
        self.assertEqual(app.ai_status_kind, "error")
        self.assertIn("DSH 验证未通过", app.ai_status)

    def test_discovered_local_model_fills_only_unsaved_draft_and_clears_draft_key(self):
        import main

        class _Dsh:
            def snapshot(self):
                return {"state": "not_installed", "generation": 0, "verifying": False}

        class _Local:
            def __init__(self, snapshot):
                self.value = snapshot

            def snapshot(self):
                return self.value

        app = object.__new__(main.FrostlineApp)
        app.ai_draft_provider = "openai_compatible"
        app.ai_draft_base_url = "https://old.invalid/v1"
        app.ai_draft_model = "old-model"
        app.ai_api_key_input = SECRET
        app.ai_status = ""
        app.ai_status_kind = ""
        app.dsh_integration = _Dsh()
        app._dsh_generation = 0
        app._dsh_verify_requested = False
        app._local_model_generation = 0
        app.local_model_discovery = _Local({"status": "found", "generation": 1, "message": "found", "results": [{"name": "Ollama", "base_url": "http://127.0.0.1:11434/v1", "models": ["local-alpha", "local-beta"]}]})
        app._poll_integrations()
        self.assertEqual(app.ai_draft_base_url, "http://127.0.0.1:11434/v1")
        self.assertEqual(app.ai_draft_model, "local-alpha")
        self.assertEqual(app.ai_api_key_input, "")
        self.assertEqual(app.ai_status_kind, "ok")
        self.assertIn("Ollama · local-alpha", app.ai_status)
        self.assertNotIn(SECRET, app.ai_status)
        # If the user switched to DSH while discovery was running, never overwrite that draft.
        app.ai_draft_provider = "dsh"
        app.ai_draft_base_url = "https://kept.invalid/v1"
        app.ai_draft_model = "kept-model"
        app.local_model_discovery = _Local({"status": "found", "generation": 2, "message": "found", "results": [{"name": "Ollama", "base_url": "http://127.0.0.1:11434/v1", "models": ["local-alpha"]}]})
        app._poll_integrations()
        self.assertEqual(app.ai_draft_base_url, "https://kept.invalid/v1")
        self.assertEqual(app.ai_draft_model, "kept-model")

    def test_failed_save_keeps_previous_backend_active(self):
        import main

        class _Worker:
            def __init__(self):
                self.calls = 0

            def update_config(self, config):
                self.calls += 1

        app = object.__new__(main.FrostlineApp)
        app.ai_secret_store = ai_settings.MemorySecretStore()
        app.ai_draft_provider = "openai_compatible"
        app.ai_draft_base_url = "http://remote.example.com/v1"
        app.ai_draft_model = "model"
        app.ai_api_key_input = SECRET
        app.ai_worker = _Worker()
        app.ai_config = {"provider": "dsh", "base_url": "", "model": "", "credential_target": ""}
        app.ai_status = ""
        app.ai_status_kind = ""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            with patch.object(main, "AI_CONFIG_PATH", path):
                app._save_ai_draft()
            self.assertFalse(path.exists())
        self.assertEqual(app.ai_status_kind, "error")
        self.assertIn("HTTPS", app.ai_status)
        self.assertNotIn(SECRET, app.ai_status)
        self.assertEqual(app.ai_config["provider"], "dsh")
        self.assertEqual(app.ai_worker.calls, 0)


if __name__ == "__main__":
    unittest.main()
