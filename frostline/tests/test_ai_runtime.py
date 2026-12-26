from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_settings  # noqa: E402
from ai_worker import DirectAIWorker, MAA_TERMINAL_EXECUTORS, MAX_TOOL_ROUNDS  # noqa: E402
from demo_data import build_demo_snapshot  # noqa: E402
from maa_control import MaaAgentBackend  # noqa: E402

SECRET = "test-secret-1234567890"


def _wait(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.02)
    raise AssertionError(f"condition not met; last={last!r}")


class _MockHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _json(self, code, payload):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.requests.append({"method": "GET", "path": self.path, "headers": dict(self.headers)})
        if self.path == "/v1/models":
            if self.headers.get("Authorization") != "Bearer " + SECRET:
                self._json(401, {"error": {"message": "bad key " + SECRET}})
                return
            self._json(200, {"object": "list", "data": [{"id": "mock-fast"}, {"id": "mock-think"}]})
        elif self.path == "/redirect/v1/models":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/elsewhere")
            self.end_headers()
        else:
            self._json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        payload = json.loads(raw.decode("utf-8"))
        self.server.requests.append({"method": "POST", "path": self.path, "headers": dict(self.headers), "payload": payload})
        if self.path != "/v1/chat/completions":
            self._json(404, {"error": {"message": "not found"}})
            return
        model = payload.get("model")
        if model == "bad-auth":
            self._json(401, {"error": {"message": "Invalid API key: " + SECRET}})
            return
        if model == "bad-json":
            self._json(200, {"choices": [{"message": {"role": "assistant", "content": "non-stream fallback reply"}}], "usage": {"total_tokens": 12}})
            return
        if model == "plain-only":
            if "tools" in payload or "tool_choice" in payload:
                self._json(400, {"error": {"message": "tools parameter is not supported by this model"}})
            else:
                self._json(200, {"choices": [{"message": {"role": "assistant", "content": "纯聊天已降级成功"}}], "usage": {"total_tokens": 7}})
            return
        if model == "bad-other":
            self._json(400, {"error": {"message": "invalid temperature value"}})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        try:
            if isinstance(model, str) and model.startswith("tool-"):
                self._serve_tool_scenario(model, payload["messages"])
                return
            if model == "slow":
                self.wfile.write("data: {\"choices\":[{\"delta\":{\"content\":\"第一段\"}}]}\n\n".encode("utf-8"))
                self.wfile.flush()
                for _ in range(150):
                    if self.server.stop_slow.is_set():
                        break
                    time.sleep(0.02)
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                return
            chunks = ["你好，", "我是", "测试助手。"]
            for piece in chunks:
                event = {"choices": [{"delta": {"content": piece}}]}
                self.wfile.write(("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()
                time.sleep(0.015)
            self.wfile.write(b": keepalive\n\n")
            self.wfile.write(("data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 8, "completion_tokens": 4, "total_tokens": 12}}) + "\n\n").encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass


    def _serve_tool_scenario(self, model, messages):
        """Scripted OpenAI-compatible fragmented tool-call streams for local tests."""
        def emit(delta, finish=None):
            event = {"choices": [{"delta": delta, "finish_reason": finish}]}
            self.wfile.write(("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()

        has_tool_result = any(isinstance(m, dict) and m.get("role") == "tool" for m in messages)
        if model == "tool-loop" or not has_tool_result:
            if model == "tool-loop":
                name, arguments = "get_progress_overview", "{}"
            elif model == "tool-unknown":
                name, arguments = "get_filesystem", "{}"
            elif model == "tool-bad-json":
                name, arguments = "get_current_chapter_stages", "{not-json"
            elif model == "tool-stages":
                name, arguments = "get_current_chapter_stages", '{"section":"ex"}'
            elif model == "tool-chapters":
                name, arguments = "list_chapters", "{}"
            elif model in ("tool-maa-start", "tool-maa-start-slow", "tool-maa-start-fail"):
                name, arguments = "maa_start_copilot", json.dumps({"job_file": "demo-job.json", "expected_stage": "AUR-EX-01", "mode": "normal", "abort_on_leak": True, "max_attempts": 2, "current_formation": True, "timeout": 600})
            elif model == "tool-maa-cancel":
                name, arguments = "maa_cancel_run", json.dumps({"run_id": "run12345"})
            else:
                name, arguments = "get_progress_overview", "{}"
            # Split both name and arguments across deltas to verify accumulation.
            emit({"tool_calls": [{"index": 0, "id": "call_test_1", "type": "function", "function": {"name": name[:6], "arguments": arguments[:3]}}]})
            emit({"tool_calls": [{"index": 0, "function": {"name": name[6:], "arguments": arguments[3:]}}]})
            emit({}, "tool_calls")
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        if model == "tool-bad-json" and sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "tool") == 1:
            emit({"content": "参数格式有误，我会改为无参数查询。"})
            emit({"tool_calls": [{"index": 0, "id": "call_test_2", "type": "function", "function": {"name": "list_chapters", "arguments": "{}"}}]})
            emit({}, "tool_calls")
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        if model == "tool-maa-start-slow":
            emit({"content": "已发起任务，正在整理…"})
            for _ in range(150):
                if self.server.stop_slow.is_set():
                    break
                time.sleep(0.02)
                self.wfile.write(b": keep-alive\n\n")
                self.wfile.flush()
            return
        if model == "tool-maa-start-fail":
            self.wfile.write(b"data: {\"error\":{\"message\":\"simulated provider stream failure\"}}\n\n")
            self.wfile.flush()
            return
        emit({"content": "工具结果已收到，这是最终只读回答。"})
        emit({}, "stop")
        self.wfile.write(("data: " + json.dumps({"choices": [], "usage": {"total_tokens": 21}}) + "\n\n").encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class _Server:
    def __enter__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
        self.httpd.requests = []
        self.httpd.stop_slow = threading.Event()
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        return self

    def __exit__(self, *exc):
        self.httpd.stop_slow.set()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)


class AISettingsTests(unittest.TestCase):
    def test_url_normalization_and_transport_safety(self):
        self.assertEqual(ai_settings.normalize_base_url(" HTTPS://API.Example.com:443/v1/ "), "https://api.example.com:443/v1")
        self.assertEqual(ai_settings.normalize_base_url("http://127.0.0.1:11434/v1/"), "http://127.0.0.1:11434/v1")
        self.assertEqual(ai_settings.normalize_base_url("http://localhost:8080"), "http://localhost:8080")
        self.assertEqual(ai_settings.normalize_base_url("http://[::1]:8080/v1"), "http://[::1]:8080/v1")
        for value in ("", "ftp://example.com", "http://api.example.com/v1", "https://user:pass@example.com/v1", "https://example.com/v1?key=x", "https://example.com/v1#x", "not a url"):
            with self.subTest(value=value), self.assertRaises(ai_settings.AIConfigError):
                ai_settings.normalize_base_url(value)

    def test_secret_is_never_written_to_config_file_or_loaded_as_plaintext(self):
        store = ai_settings.MemorySecretStore()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            saved = ai_settings.save_ai_config(path, provider="openai_compatible", base_url="http://127.0.0.1:1234/v1/", model=" local-model ", api_key=SECRET, store=store)
            self.assertEqual(saved["base_url"], "http://127.0.0.1:1234/v1")
            self.assertEqual(saved["model"], "local-model")
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn(SECRET, raw)
            self.assertNotIn("api_key", json.loads(raw))
            loaded, error = ai_settings.load_ai_config(path)
            self.assertIsNone(error)
            self.assertEqual(loaded, saved)
            self.assertEqual(store.get_secret(saved["credential_target"]), SECRET)
            self.assertEqual(list(Path(temp).glob("*.tmp")), [])
            # Blank key keeps the OS-stored secret for the same endpoint.
            again = ai_settings.save_ai_config(path, provider="openai_compatible", base_url=saved["base_url"], model="second-model", api_key="", store=store)
            self.assertEqual(again["credential_target"], saved["credential_target"])
            self.assertEqual(store.get_secret(again["credential_target"]), SECRET)

    def test_remote_requires_key_and_invalid_input_does_not_write(self):
        store = ai_settings.MemorySecretStore()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            with self.assertRaisesRegex(ai_settings.AIConfigError, "API Key"):
                ai_settings.save_ai_config(path, provider="openai_compatible", base_url="https://api.example.com/v1", model="m", api_key="", store=store)
            self.assertFalse(path.exists())
            with self.assertRaisesRegex(ai_settings.AIConfigError, "模型"):
                ai_settings.save_ai_config(path, provider="openai_compatible", base_url="https://api.example.com/v1", model="", api_key=SECRET, store=store)
            self.assertFalse(path.exists())
            with self.assertRaisesRegex(ai_settings.AIConfigError, "控制字符"):
                ai_settings.save_ai_config(path, provider="openai_compatible", base_url="https://api.example.com/v1", model="m", api_key="bad\nheader", store=store)
            self.assertFalse(path.exists())
            # Local compatibility servers may intentionally run without auth.
            local = ai_settings.save_ai_config(path, provider="openai_compatible", base_url="http://127.0.0.1:11434/v1", model="llama", api_key="", store=store)
            self.assertEqual(local["provider"], "openai_compatible")
            # DSH stays selectable and requires no direct-provider key.
            dsh = ai_settings.save_ai_config(path, provider="dsh", base_url="", model="", api_key="", store=store)
            self.assertEqual(dsh["provider"], "dsh")
            self.assertEqual(ai_settings.load_ai_config(path)[0]["provider"], "dsh")

    def test_corrupt_config_is_reported_and_defaults_to_unconfigured(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ai_config.json"
            path.write_text("{not-json", encoding="utf-8")
            config, error = ai_settings.load_ai_config(path)
            self.assertIsNotNone(error)
            self.assertEqual(config["provider"], "openai_compatible")
            self.assertEqual(config["base_url"], "")
            default, error = ai_settings.load_ai_config(Path(temp) / "missing.json")
            self.assertIsNone(error)
            self.assertEqual(default["model"], "")

    @unittest.skipUnless(os.name == "nt", "Windows Credential Manager integration")
    def test_windows_credential_store_round_trip_for_temporary_target(self):
        store = ai_settings.WindowsCredentialStore()
        target = "Maa2Alpha.AI.test-" + uuid.uuid4().hex
        try:
            self.assertIsNone(store.get_secret(target))
            store.set_secret(target, "secret-round-trip-中文")
            self.assertEqual(store.get_secret(target), "secret-round-trip-中文")
            self.assertTrue(store.delete_secret(target))
            self.assertIsNone(store.get_secret(target))
            self.assertFalse(store.delete_secret(target))
        finally:
            try:
                store.delete_secret(target)
            except Exception:
                pass


class AIWorkerTests(unittest.TestCase):
    def _config(self, base, model="mock-fast", key=SECRET):
        store = ai_settings.MemorySecretStore()
        with tempfile.TemporaryDirectory() as temp:
            saved = ai_settings.save_ai_config(Path(temp) / "ai_config.json", provider="openai_compatible", base_url=base, model=model, api_key=key, store=store)
        return saved, store

    def test_streaming_chat_uses_configured_endpoint_and_keeps_secret_out_of_messages(self):
        with _Server() as server:
            config, store = self._config(server.base)
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.set_context("原创演示：虚构极光航线 15/17。")
            worker.start()
            try:
                state = worker.get()[0]
                self.assertTrue(state["connected"])
                self.assertEqual(state["provider_label"], "OpenAI 兼容")
                self.assertTrue(state["capabilities"]["tools"])
                self.assertEqual(state["capabilities"]["tool_scope"], "read_only_and_approved_control")
                self.assertFalse(state["capabilities"]["game_control"])
                self.assertTrue(state["capabilities"]["approval_required_for_start"])
                worker.send("请总结当前进度")
                done = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                error = worker.get()[1]
                self.assertIsNone(error)
                self.assertEqual(done["messages"][0], {"role": "user", "text": "请总结当前进度", "pending": False})
                self.assertEqual(done["messages"][1]["text"], "你好，我是测试助手。")
                self.assertIsNone(done["stream_error"])
                self.assertEqual(done["usage"]["total_tokens"], 12)
                self.assertEqual(done["context"], {"usedTokens": 12})
                request = next(item for item in server.httpd.requests if item["method"] == "POST")
                self.assertEqual(request["path"], "/v1/chat/completions")
                self.assertEqual(request["headers"]["Authorization"], "Bearer " + SECRET)
                self.assertTrue(request["payload"]["stream"])
                self.assertEqual(request["payload"]["model"], "mock-fast")
                self.assertEqual(request["payload"]["messages"][0]["role"], "system")
                self.assertIn("只读", request["payload"]["messages"][0]["content"])
                self.assertIn("原创演示", request["payload"]["messages"][0]["content"])
                self.assertEqual(request["payload"]["messages"][-1], {"role": "user", "content": "请总结当前进度"})
                self.assertNotIn(SECRET, json.dumps(done, ensure_ascii=False))
                self.assertNotIn("Authorization", json.dumps(done))
                # Second turn includes prior assistant/user history.
                worker.send("继续")
                _wait(lambda: (lambda s: s if len(s["messages"]) == 4 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                self.assertEqual(len(posts[-1]["payload"]["messages"]), 4)
                worker.new_session()
                cleared = _wait(lambda: (lambda s: s if not s["messages"] and not s["running"] else None)(worker.get()[0]))
                self.assertEqual(cleared["messages"], [])
            finally:
                worker.stop()
                worker.join(timeout=4.0)
                self.assertFalse(worker.is_alive())

    def test_connection_test_uses_models_endpoint(self):
        with _Server() as server:
            config, store = self._config(server.base)
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.start()
            try:
                worker.test_connection()
                state = _wait(lambda: (lambda s: s if s["test_status"] == "ok" else None)(worker.get()[0]))
                self.assertIn("2 个模型", state["test_message"])
                request = next(item for item in server.httpd.requests if item["method"] == "GET")
                self.assertEqual(request["path"], "/v1/models")
                self.assertEqual(request["headers"]["Authorization"], "Bearer " + SECRET)
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_auth_error_is_actionable_and_redacts_key(self):
        with _Server() as server:
            config, store = self._config(server.base, model="bad-auth")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.start()
            try:
                worker.send("hello")
                state = _wait(lambda: (lambda s: s if s["stream_error"] and not s["running"] else None)(worker.get()[0]))
                self.assertIn("认证失败", state["stream_error"])
                self.assertIn("HTTP 401", state["stream_error"])
                self.assertNotIn(SECRET, state["stream_error"])
                self.assertEqual(len(state["messages"]), 1)
                self.assertEqual(state["messages"][0]["role"], "user")
                self.assertNotIn(SECRET, json.dumps(state, ensure_ascii=False))
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_non_stream_json_fallback_is_supported(self):
        with _Server() as server:
            config, store = self._config(server.base, model="bad-json")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.start()
            try:
                worker.send("reply without sse")
                state = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertEqual(state["messages"][-1]["text"], "non-stream fallback reply")
                self.assertIsNone(state["stream_error"])
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_stop_keeps_partial_reply_and_clears_running(self):
        with _Server() as server:
            config, store = self._config(server.base, model="slow")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.start()
            try:
                worker.send("长回答测试")
                partial = _wait(lambda: (lambda s: s if s["running"] and s["messages"] and "第一段" in s["messages"][-1].get("text", "") else None)(worker.get()[0]))
                self.assertTrue(partial["messages"][-1]["pending"])
                worker.stop_agent()
                stopped = _wait(lambda: (lambda s: s if not s["running"] else None)(worker.get()[0]))
                self.assertIn("第一段", stopped["messages"][-1]["text"])
                self.assertIn("已停止生成", stopped["messages"][-1]["text"])
                self.assertFalse(stopped["messages"][-1]["pending"])
                self.assertEqual(stopped["stream_error"], "已停止生成。")
            finally:
                server.httpd.stop_slow.set()
                worker.stop()
                worker.join(timeout=4.0)

    def test_unconfigured_worker_rejects_send_without_network(self):
        worker = DirectAIWorker(ai_settings.default_ai_config(), ai_settings.MemorySecretStore(), interval=0.02)
        worker.start()
        try:
            worker.send("hello")
            state = _wait(lambda: (lambda s: s if s["action_error"] else None)(worker.get()[0]))
            self.assertFalse(state["connected"])
            self.assertIn("AI 设置", state["action_error"])
            self.assertEqual(state["messages"], [])
        finally:
            worker.stop()
            worker.join(timeout=4.0)

    def test_tool_call_roundtrip_is_readonly_and_fragmented_deltas_accumulate(self):
        with _Server() as server:
            config, store = self._config(server.base, model="tool-once")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("请核对我的当前进度")
                state = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertEqual(state["messages"][-1]["text"], "工具结果已收到，这是最终只读回答。")
                self.assertEqual(state["tool_trace"], [{"round": 1, "name": "get_progress_overview", "ok": True}])
                self.assertEqual(state["activity"], "")
                self.assertEqual(state["usage"]["total_tokens"], 21)
                self.assertIsNone(state["stream_error"])
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                self.assertEqual(len(posts), 2)
                tools = posts[0]["payload"]["tools"]
                names = [tool["function"]["name"] for tool in tools]
                self.assertEqual(names[:3], ["get_progress_overview", "list_chapters", "get_current_chapter_stages"])
                self.assertEqual(names[3:], ["maa_agent_status", "maa_poll_run", "maa_cancel_run", "maa_start_copilot"])
                self.assertEqual(posts[0]["payload"]["tool_choice"], "auto")
                self.assertTrue(all("只读" in tool["function"]["description"] for tool in tools[:3]))
                self.assertTrue(all("只读" in tool["function"]["description"] for tool in tools[3:5]))
                self.assertIn("必须由用户", tools[-1]["function"]["description"])
                self.assertIn("不得自行批准", tools[-1]["function"]["description"])
                followup = posts[1]["payload"]["messages"]
                self.assertEqual([m["role"] for m in followup[:4]], ["system", "user", "assistant", "tool"])
                assistant_call = followup[2]
                self.assertIsNone(assistant_call["content"])
                self.assertEqual(assistant_call["tool_calls"][0]["id"], "call_test_1")
                self.assertEqual(assistant_call["tool_calls"][0]["function"]["name"], "get_progress_overview")
                self.assertEqual(assistant_call["tool_calls"][0]["function"]["arguments"], "{}")
                tool_result = json.loads(followup[3]["content"])
                self.assertEqual(followup[3]["tool_call_id"], "call_test_1")
                self.assertTrue(tool_result["ok"])
                self.assertEqual(tool_result["data_kind"], "original_demo_fiction")
                self.assertEqual(tool_result["current_target"]["code"], "AUR-EX-04")
                self.assertNotIn(SECRET, json.dumps(state, ensure_ascii=False))
                for request in posts:
                    self.assertEqual(request["headers"]["Authorization"], "Bearer " + SECRET)
                    self.assertNotIn(SECRET, json.dumps(request["payload"], ensure_ascii=False))
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_stage_tool_arguments_reach_registry_and_filter_results(self):
        with _Server() as server:
            config, store = self._config(server.base, model="tool-stages")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("列出当前篇章的 EX 关")
                state = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertIsNone(state["stream_error"])
                self.assertEqual(state["tool_trace"], [{"round": 1, "name": "get_current_chapter_stages", "ok": True}])
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                arguments = json.loads(posts[1]["payload"]["messages"][2]["tool_calls"][0]["function"]["arguments"])
                self.assertEqual(arguments, {"section": "ex"})
                result = json.loads(posts[1]["payload"]["messages"][3]["content"])
                self.assertEqual([section["key"] for section in result["sections"]], ["ex"])
                self.assertEqual([stage["code"] for stage in result["sections"][0]["stages"]], ["AUR-EX-01", "AUR-EX-02", "AUR-EX-03", "AUR-EX-04"])
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_unknown_tool_is_rejected_and_error_is_returned_to_model(self):
        with _Server() as server:
            config, store = self._config(server.base, model="tool-unknown")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("尝试不存在的工具")
                state = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertEqual(state["tool_trace"], [{"round": 1, "name": "get_filesystem", "ok": False}])
                self.assertIsNone(state["stream_error"])
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                result = json.loads(posts[1]["payload"]["messages"][3]["content"])
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "unknown_tool")
                self.assertIn("只读", result["error"]["message"])
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_malformed_tool_json_returns_error_and_model_can_retry_with_valid_call(self):
        with _Server() as server:
            config, store = self._config(server.base, model="tool-bad-json")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("用错误参数查询")
                state = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertIsNone(state["stream_error"])
                self.assertEqual(state["tool_trace"], [{"round": 1, "name": "get_current_chapter_stages", "ok": False}, {"round": 2, "name": "list_chapters", "ok": True}])
                self.assertIn("参数格式有误", state["messages"][-1]["text"])
                self.assertIn("工具结果已收到", state["messages"][-1]["text"])
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                self.assertEqual(len(posts), 3)
                self.assertEqual([m["role"] for m in posts[1]["payload"]["messages"][-2:]], ["assistant", "tool"])
                first_error = json.loads(posts[1]["payload"]["messages"][-1]["content"])
                self.assertEqual(first_error["error"]["code"], "invalid_arguments_json")
                second_ok = json.loads(posts[2]["payload"]["messages"][-1]["content"])
                self.assertTrue(second_ok["ok"])
                self.assertEqual(len(second_ok["chapters"]), 5)
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_runaway_tool_loop_is_bounded(self):
        with _Server() as server:
            config, store = self._config(server.base, model="tool-loop")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("无限调用工具")
                state = _wait(lambda: (lambda s: s if s["stream_error"] and not s["running"] else None)(worker.get()[0]))
                self.assertIn("超过轮数上限", state["stream_error"])
                self.assertEqual(len(state["tool_trace"]), MAX_TOOL_ROUNDS)
                self.assertEqual(len(state["messages"]), 1)
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                self.assertEqual(len(posts), MAX_TOOL_ROUNDS + 1)
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def _maa_backend(self, runtime_dir, calls):
        from maa_control import MaaAgentBackend

        def runner(args, timeout):
            calls.append((list(args), timeout))
            if args[0] == "run-copilot":
                return {"run_id": "run12345", "executor": "queued", "next": "poll_same_run", "evidence_dir": "C:/private/evidence"}
            if args[0] == "cancel":
                return {"executor": "cancellation_requested", "game_stopped": False}
            if args[0] == "poll":
                return {"run_id": args[1], "executor": "completed", "game_result": "full_clear", "evidence_dir": "C:/private/evidence", "next": "review"}
            return {"ok": True}

        return MaaAgentBackend(Path(runtime_dir), None, Path(runtime_dir), runner=runner)

    def test_approved_maa_start_executes_once_with_structured_arguments(self):
        with _Server() as server, tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "demo-job.json").write_text(json.dumps({"stage_name": "AUR-EX-01", "actions": [{"type": "SkillDaemon"}]}), encoding="utf-8")
            calls = []
            backend = self._maa_backend(temp, calls)
            from audit_log import AuditLog

            audit = AuditLog(Path(temp) / "ai_audit.jsonl")
            config, store = self._config(server.base, model="tool-maa-start")
            worker = DirectAIWorker(config, store, interval=0.02, backend=backend, approval_timeout=10.0, audit_log=audit)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("请开始演示关卡")
                pending = _wait(lambda: (lambda s: s if s.get("approval") else None)(worker.get()[0]))
                approval = pending["approval"]
                self.assertEqual(approval["tool"], "maa_start_copilot")
                self.assertIn("AUR-EX-01", approval["summary"])
                self.assertEqual(calls, [])
                self.assertTrue(pending["running"])
                self.assertEqual(pending["messages"][-1]["text"], "…")
                self.assertTrue(worker.resolve_approval(approval["id"], True))
                done = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertIsNone(done["approval"])
                self.assertEqual(len(calls), 1)
                args, timeout = calls[0]
                self.assertEqual(args[:3], ["run-copilot", str((Path(temp) / "demo-job.json").resolve()), "--expected-stage"])
                self.assertEqual(args[3:5], ["AUR-EX-01", "--mode"])
                self.assertIn("normal", args)
                self.assertIn("--current-formation", args)
                self.assertIn("--abort-on-leak", args)
                self.assertEqual(args[args.index("--max-attempts") + 1], "2")
                self.assertEqual(done["tool_trace"][-1], {"round": 1, "name": "maa_start_copilot", "ok": True})
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                tool_result = json.loads(posts[1]["payload"]["messages"][-1]["content"])
                self.assertTrue(tool_result["ok"])
                self.assertEqual(tool_result["started_via"], "maa_start_copilot_after_user_approval")
                self.assertNotIn("C:/private", json.dumps(tool_result))
                events = audit.read()
                self.assertEqual([item["event"] for item in events], ["approval_requested", "approval_resolved", "tool_call"])
                self.assertEqual(events[1]["decision"], "approved")
                self.assertEqual(events[2]["tool"], "maa_start_copilot")
                self.assertEqual(events[2]["approval"], "approved")
                self.assertEqual(events[2]["scope"], "control")
                audit_raw = (Path(temp) / "ai_audit.jsonl").read_text(encoding="utf-8")
                self.assertNotIn(SECRET, audit_raw)
                self.assertNotIn("AUR-EX-01", audit_raw)
                self.assertNotIn("请开始演示关卡", audit_raw)
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def _assert_independent_cancel_cases(self, server, mode):
        with tempfile.TemporaryDirectory() as temp:
            job = json.dumps({"stage_name": "AUR-EX-01", "actions": [{"type": "SkillDaemon"}]})
            (Path(temp) / "demo-job.json").write_text(job, encoding="utf-8")
            calls = []
            from audit_log import AuditLog

            audit = AuditLog(Path(temp) / "ai_audit.jsonl")
            backend = self._maa_backend(temp, calls)
            config, store = self._config(server.base, model=mode)
            worker = DirectAIWorker(config, store, interval=0.02, backend=backend, approval_timeout=10.0, audit_log=audit)
            worker.start()
            try:
                worker.send("启动后测试独立停止")
                approval = _wait(lambda: (lambda s: s.get("approval"))(worker.get()[0]))
                self.assertTrue(worker.resolve_approval(approval["id"], True))
                if mode == "tool-maa-start-slow":
                    state = _wait(lambda: (lambda s: s if len(calls) == 1 and s.get("started_run_id") == "run12345" and s["running"] else None)(worker.get()[0]))
                    worker.stop_agent()
                    self.assertEqual(state["started_run_id"], "run12345")
                state = _wait(lambda: (lambda s: s if len(calls) == 2 and not s["running"] and s.get("stop_notice") else None)(worker.get()[0]))
                self.assertEqual(calls[1][0][:2], ["cancel", "run12345"])
                self.assertIn("已向 Maa-Agent 请求取消任务 run12345", state["stop_notice"])
                self.assertIn("不保证", state["stop_notice"].replace("不等于", "不保证"))
                self.assertEqual(state["started_run_id"], "run12345")
                event = audit.read()[-1]
                self.assertEqual(event["event"], "independent_stop")
                self.assertEqual(event["tool"], "maa_cancel_run")
                self.assertEqual(event["approval"], "safety_auto")
                self.assertEqual(event["ok"], True)
                self.assertEqual(event["scope"], "ui_stop" if mode == "tool-maa-start-slow" else "ai_request_failed")
                if mode == "tool-maa-start-fail":
                    self.assertIn("simulated provider stream failure", state["stream_error"])
                else:
                    self.assertIn("已停止生成", state["stream_error"])
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_stop_button_cancels_job_started_by_this_ai_while_reply_streaming(self):
        with _Server() as server:
            self._assert_independent_cancel_cases(server, "tool-maa-start-slow")

    def test_ai_stream_failure_after_start_automatically_requests_job_cancel(self):
        with _Server() as server:
            self._assert_independent_cancel_cases(server, "tool-maa-start-fail")

    def test_idle_cancel_command_cancels_tracked_ai_run_and_blocks_duplicate_start(self):
        with _Server() as server:
            with tempfile.TemporaryDirectory() as temp:
                job = json.dumps({"stage_name": "AUR-EX-01", "actions": [{"type": "SkillDaemon"}]})
                (Path(temp) / "demo-job.json").write_text(job, encoding="utf-8")
                calls = []
                from audit_log import AuditLog

                audit = AuditLog(Path(temp) / "ai_audit.jsonl")
                backend = self._maa_backend(temp, calls)
                config, store = self._config(server.base, model="tool-maa-start")
                worker = DirectAIWorker(config, store, interval=0.02, backend=backend, approval_timeout=10.0, audit_log=audit)
                worker.start()
                try:
                    worker.send("启动任务")
                    approval = _wait(lambda: (lambda s: s.get("approval"))(worker.get()[0]))
                    self.assertTrue(worker.resolve_approval(approval["id"], True))
                    done = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and s.get("started_run_id") else None)(worker.get()[0]))
                    self.assertEqual(done["started_run_id"], "run12345")
                    self.assertEqual(len(calls), 1)
                    # Asking again while the tracked run is not confirmed terminal must not pop another approval or start.
                    worker.send("再启动一个任务")
                    second = _wait(lambda: (lambda s: s if len(s["messages"]) == 4 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                    self.assertIsNone(second["approval"])
                    self.assertEqual(len(calls), 1)
                    self.assertEqual(second["tool_trace"][-1], {"round": 1, "name": "maa_start_copilot", "ok": False})
                    # Idle UI stop queues a safety cancel without needing the model.
                    worker.stop_agent()
                    canceled = _wait(lambda: (lambda s: s if len(calls) == 2 and s.get("stop_notice") else None)(worker.get()[0]))
                    self.assertEqual(calls[1][0][:2], ["cancel", "run12345"])
                    self.assertEqual(canceled["started_run_id"], "run12345")
                    self.assertEqual(audit.read()[-1]["scope"], "ui_stop")
                finally:
                    worker.stop()
                    worker.join(timeout=4.0)

    def test_denied_maa_start_never_executes_and_returns_denial_to_model(self):
        with _Server() as server, tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "demo-job.json").write_text(json.dumps({"stage_name": "AUR-EX-01", "actions": [{"type": "SkillDaemon"}]}), encoding="utf-8")
            calls = []
            backend = self._maa_backend(temp, calls)
            config, store = self._config(server.base, model="tool-maa-start")
            worker = DirectAIWorker(config, store, interval=0.02, backend=backend, approval_timeout=10.0)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("请开始演示关卡")
                approval = _wait(lambda: (lambda s: s.get("approval"))(worker.get()[0]))
                self.assertFalse(worker.resolve_approval("wrong-id", True))
                self.assertTrue(worker.resolve_approval(approval["id"], False))
                done = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertEqual(calls, [])
                self.assertEqual(done["tool_trace"], [{"round": 1, "name": "maa_start_copilot", "ok": False}])
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                result = json.loads(posts[1]["payload"]["messages"][-1]["content"])
                self.assertEqual(result["error"]["code"], "approval_denied")
                self.assertIn("未启动任何任务", result["error"]["message"])
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_stop_while_waiting_approval_cancels_without_executing(self):
        with _Server() as server, tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "demo-job.json").write_text(json.dumps({"stage_name": "AUR-EX-01", "actions": [{"type": "SkillDaemon"}]}), encoding="utf-8")
            calls = []
            backend = self._maa_backend(temp, calls)
            config, store = self._config(server.base, model="tool-maa-start")
            worker = DirectAIWorker(config, store, interval=0.02, backend=backend, approval_timeout=30.0)
            worker.start()
            try:
                worker.send("请开始")
                _wait(lambda: worker.get()[0]["approval"])
                worker.stop_agent()
                stopped = _wait(lambda: (lambda s: s if not s["running"] and s.get("stream_error") else None)(worker.get()[0]))
                self.assertEqual(stopped["stream_error"], "已停止生成。")
                self.assertIsNone(stopped["approval"])
                self.assertEqual(calls, [])
                self.assertEqual(len(stopped["messages"]), 1)
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_tracked_run_release_vocabulary_matches_real_maa_agent_executor_states(self):
        # Values taken from maa_agent.runner: terminal states stop the executor.
        for state in ("completed", "failed", "cancelled", "timed_out", "error"):
            self.assertIn(state, MAA_TERMINAL_EXECUTORS)
        # Active states must never release the duplicate-start guard.
        for state in ("queued", "starting", "running", "retrying_after_leak", "unknown", ""):
            self.assertNotIn(state, MAA_TERMINAL_EXECUTORS)
        # Timed out is terminal for executor tracking, but game result can still
        # be unknown; cancellation notice therefore never equates stop with retreat.

    def test_safe_status_poll_cancel_tools_work_without_approval(self):
        from maa_control import MaaControlTools

        with tempfile.TemporaryDirectory() as temp:
            calls = []
            backend = self._maa_backend(temp, calls)
            tools = MaaControlTools(backend)
            status = tools.execute_safe("maa_agent_status", "{}")
            self.assertTrue(status["available"])
            polled = tools.execute_safe("maa_poll_run", '{"run_id":"run12345"}')
            self.assertEqual(polled["game_result"], "full_clear")
            self.assertNotIn("private", json.dumps(polled))
            cancelled = tools.execute_safe("maa_cancel_run", '{"run_id":"run12345"}')
            self.assertEqual(cancelled["next"], "poll_then_user_verifies_game")
            self.assertEqual([item[0][0] for item in calls], ["poll", "cancel"])
            for args in ('{"run_id":"../escape"}', '{"run_id":"short"}', '{"run_id":"ok_run123","extra":1}'):
                self.assertFalse(tools.execute_safe("maa_cancel_run", args)["ok"])
            # Direct approved-start entrypoint rejects callers that do not pass the gate decision.
            denied = tools.execute_approved_start({"job_file": "demo-job.json"}, approved=False)
            self.assertEqual(denied["error"]["code"], "approval_denied")

    def test_explicit_tools_rejection_retries_once_as_plain_readonly_chat(self):
        with _Server() as server, tempfile.TemporaryDirectory() as temp:
            from audit_log import AuditLog

            audit = AuditLog(Path(temp) / "ai_audit.jsonl")
            config, store = self._config(server.base, model="plain-only")
            worker = DirectAIWorker(config, store, interval=0.02, backend=MaaAgentBackend(None, None, None), approval_timeout=5.0, audit_log=audit)
            worker.set_progress_snapshot(build_demo_snapshot())
            worker.start()
            try:
                worker.send("只聊天，不调用工具")
                state = _wait(lambda: (lambda s: s if len(s["messages"]) == 2 and not s["running"] and not s["messages"][-1]["pending"] else None)(worker.get()[0]))
                self.assertEqual(state["messages"][-1]["text"], "纯聊天已降级成功")
                self.assertIn("纯只读聊天", state["tool_fallback"])
                self.assertEqual(state["tool_trace"], [])
                self.assertIsNone(state["stream_error"])
                self.assertEqual(state["usage"]["total_tokens"], 7)
                posts = [item for item in server.httpd.requests if item["method"] == "POST"]
                self.assertEqual(len(posts), 2)
                self.assertIn("tools", posts[0]["payload"])
                self.assertIn("tool_choice", posts[0]["payload"])
                self.assertNotIn("tools", posts[1]["payload"])
                self.assertNotIn("tool_choice", posts[1]["payload"])
                self.assertEqual(posts[1]["payload"]["messages"], posts[0]["payload"]["messages"])
                self.assertNotIn(SECRET, json.dumps(state, ensure_ascii=False))
                events = audit.read()
                self.assertEqual(events[-1]["event"], "tools_fallback")
                self.assertEqual(events[-1]["scope"], "readonly_plain_chat")
                self.assertEqual(events[-1]["tool"], "chat_completions")
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_unrelated_bad_request_is_not_silently_downgraded(self):
        with _Server() as server:
            config, store = self._config(server.base, model="bad-other")
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.start()
            try:
                worker.send("触发普通400")
                state = _wait(lambda: (lambda s: s if not s["running"] and s.get("stream_error") else None)(worker.get()[0]))
                self.assertIn("请求参数被服务拒绝", state["stream_error"])
                self.assertEqual(state["tool_fallback"], "")
                self.assertEqual(state["tool_trace"], [])
                self.assertEqual(len([item for item in server.httpd.requests if item["method"] == "POST"]), 1)
                self.assertEqual(len(state["messages"]), 1)
            finally:
                worker.stop()
                worker.join(timeout=4.0)

    def test_redirect_is_not_followed_and_reason_is_sanitized(self):
        with _Server() as server:
            config, store = self._config(server.base.replace("/v1", "/redirect/v1"))
            worker = DirectAIWorker(config, store, interval=0.02)
            worker.start()
            try:
                worker.test_connection()
                state = _wait(lambda: (lambda s: s if s["test_status"] in ("ok", "error") else None)(worker.get()[0]))
                self.assertEqual(state["test_status"], "error")
                self.assertIn("HTTP 302", state["test_message"])
                self.assertIn("凭据", state["test_message"])
                self.assertNotIn(SECRET, state["test_message"])
            finally:
                worker.stop()
                worker.join(timeout=4.0)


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
        self.assertIsNone(app.chat_snapshot)
        self.assertFalse(app.chat_input_active)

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
