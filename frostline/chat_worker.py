"""Background bridge from the Frostline window to the DSH game-control chat.

The DSH plugin writes a small local descriptor containing the web origin, a
random token and the dedicated Session identity. This module polls the
Host's message projection and posts user instructions without blocking the
ImGui render loop. It never reads DSH browser credentials.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


BRIDGE_FILENAME = "ds-chat-bridge.json"
STATE_PATH = "/api/arknights-progress/chat/state"
SEND_PATH = "/api/arknights-progress/chat/send"
STOP_PATH = "/api/arknights-progress/chat/stop"
NEW_SESSION_PATH = "/api/arknights-progress/chat/new-session"
PERMISSION_PATH = "/api/arknights-progress/chat/permission"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ChatBridgeError(Exception):
    """A local bridge failure that can be shown to the user."""


class FrostlineChatWorker(threading.Thread):
    """Polls the DSH game-control session and delivers user commands."""

    def __init__(self, project_dir: Path, interval: float = 0.75):
        super().__init__(name="frostline-chat", daemon=True)
        self.project_dir = project_dir
        self.interval = max(0.3, float(interval))
        self.descriptor_path = project_dir / BRIDGE_FILENAME
        self._lock = threading.Lock()
        self._active = False
        self._wake = threading.Event()
        self._stop_event = threading.Event()
        self._commands: list[dict[str, str]] = []
        self._snapshot: dict[str, Any] = self._empty_snapshot()
        self._error: str | None = None
        self._action_error: str | None = None
        self._action_error_at = 0.0
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @staticmethod
    def _empty_snapshot() -> dict[str, Any]:
        return {
            "connected": False,
            "ready": False,
            "permission": None,
            "can_grant_full_access": True,
            "running": False,
            "messages": [],
            "pending_input": [],
            "session_id": None,
            "session_title": "游戏指挥",
            "stream_error": None,
            "cost": None,
            "context": None,
            "updated_at": 0.0,
        }

    # -- UI-facing state ----------------------------------------------------
    def set_active(self, enabled: bool) -> None:
        with self._lock:
            changed = self._active != bool(enabled)
            self._active = bool(enabled)
        if changed and enabled:
            self._wake.set()

    def send(self, text: str) -> None:
        value = str(text or "").strip()
        if not value:
            return
        self._enqueue({"type": "send", "text": value})

    def grant_full_access(self) -> None:
        self._enqueue({"type": "permission"})

    def stop_agent(self) -> None:
        self._enqueue({"type": "stop"})

    def new_session(self) -> None:
        self._enqueue({"type": "new_session"})

    def _enqueue(self, command: dict[str, str]) -> None:
        with self._lock:
            self._commands.append(command)
            self._action_error = None
        self._wake.set()

    def get(self) -> tuple[dict[str, Any], str | None]:
        with self._lock:
            snapshot = dict(self._snapshot)
            snapshot["messages"] = list(snapshot.get("messages") or [])
            snapshot["pending_input"] = list(snapshot.get("pending_input") or [])
            error = self._error
            action_error = None
            if self._action_error and time.monotonic() - self._action_error_at < 12.0:
                action_error = self._action_error
        snapshot["action_error"] = action_error
        return snapshot, error

    def stop(self) -> None:
        self._stop_event.set()
        self._wake.set()

    # -- descriptor and HTTP ------------------------------------------------
    def _read_descriptor(self) -> tuple[str, str]:
        try:
            raw = self.descriptor_path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("descriptor is not an object")
            base_url = str(data.get("baseUrl") or "").rstrip("/")
            token = str(data.get("token") or "")
            parsed = urllib.parse.urlparse(base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError("invalid baseUrl")
            if parsed.hostname.lower() not in LOCAL_HOSTS:
                raise ValueError("chat bridge origin is not local")
            if not token:
                raise ValueError("missing token")
            return base_url, token
        except FileNotFoundError as error:
            raise ChatBridgeError(
                "尚未找到 DSH 聊天桥。请先启动 DSH，并加载「明日方舟进度」插件。"
            ) from error
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            raise ChatBridgeError("DSH 聊天桥描述文件不可读，正在等待插件重新加载。") from error

    def _request(
        self,
        base_url: str,
        token: str,
        path: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
        timeout: float = 25.0,
    ) -> dict[str, Any]:
        data = None
        headers = {
            "accept": "application/json",
            "x-frostline-token": token,
        }
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["content-type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(
            base_url + path,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with self._opener.open(request, timeout=timeout) as response:
                raw = response.read()
                result = json.loads(raw.decode("utf-8")) if raw else {}
                return result if isinstance(result, dict) else {}
        except urllib.error.HTTPError as error:
            message = f"HTTP {error.code}"
            code = None
            try:
                body = json.loads(error.read().decode("utf-8"))
                if isinstance(body, dict):
                    message = str(body.get("error") or message)
                    code = body.get("code")
            except Exception:
                pass
            raise ChatBridgeError(f"{message}（HTTP {error.code}）" if code is None else message) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ChatBridgeError(f"无法连接 DSH 聊天服务：{error}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ChatBridgeError("DSH 聊天服务返回了无法解析的响应。") from error

    # -- worker loop --------------------------------------------------------
    def _apply_state(self, result: dict[str, Any]) -> None:
        messages = result.get("messages")
        if not isinstance(messages, list):
            messages = []
        pending_input = result.get("pendingInput")
        if not isinstance(pending_input, list):
            pending_input = []
        with self._lock:
            self._snapshot = {
                "connected": True,
                "ready": bool(result.get("ready")),
                "permission": result.get("permission"),
                "can_grant_full_access": bool(result.get("canGrantFullAccess", True)),
                "running": bool(result.get("running")),
                "messages": messages,
                "pending_input": pending_input,
                "session_id": result.get("sessionId"),
                "session_title": result.get("sessionTitle") or "游戏指挥",
                "stream_error": result.get("streamError"),
                "cost": result.get("cost") if isinstance(result.get("cost"), dict) else None,
                "context": result.get("context") if isinstance(result.get("context"), dict) else None,
                "updated_at": time.time(),
            }
            self._error = None

    def _set_error(self, message: str) -> None:
        with self._lock:
            self._error = message

    def _set_action_error(self, message: str) -> None:
        with self._lock:
            self._action_error = message
            self._action_error_at = time.monotonic()

    def _process_commands(self, base_url: str, token: str) -> None:
        with self._lock:
            commands = self._commands
            self._commands = []
        for command in commands:
            kind = command.get("type")
            try:
                if kind == "send":
                    self._request(
                        base_url,
                        token,
                        SEND_PATH,
                        method="POST",
                        payload={"text": command.get("text", "")},
                    )
                elif kind == "stop":
                    self._request(
                        base_url,
                        token,
                        STOP_PATH,
                        method="POST",
                    )
                elif kind == "new_session":
                    self._request(
                        base_url,
                        token,
                        NEW_SESSION_PATH,
                        method="POST",
                        payload={},
                    )
                elif kind == "permission":
                    self._request(
                        base_url,
                        token,
                        PERMISSION_PATH,
                        method="POST",
                        payload={"confirm": "full-access"},
                    )
            except ChatBridgeError as error:
                self._set_action_error(str(error))

    def _poll(self, base_url: str, token: str) -> None:
        result = self._request(base_url, token, STATE_PATH)
        self._apply_state(result)

    def run(self) -> None:  # pragma: no cover - exercised through the desktop UI
        while not self._stop_event.is_set():
            with self._lock:
                active = self._active
            if not active:
                self._wake.wait(0.2)
                self._wake.clear()
                continue
            try:
                base_url, token = self._read_descriptor()
                self._process_commands(base_url, token)
                self._poll(base_url, token)
            except ChatBridgeError as error:
                self._set_error(str(error))
            except Exception as error:  # noqa: BLE001 - keep the UI alive
                self._set_error(f"聊天桥错误：{error}")
            self._wake.wait(self.interval)
            self._wake.clear()
