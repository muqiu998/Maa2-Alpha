"""Controlled Maa-Agent bridge for provider-neutral tools.

Only discovery/status is automatic. Starting a run is approval-gated by the
worker; cancelling an existing run is an allowed safety action. Real runners
are injected in tests (never start a game/emulator during unit tests).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time
from typing import Any, Callable

from progress import _find_workspace_root

RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,80}$")
STAGE_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{2,40}$")
MODE_MAX_ATTEMPTS = {"normal": 3, "raid": 3, "hard": 1}
ALLOWED_ACTION_TYPES = {"Deploy", "Retreat", "Skill", "SkillUsage", "SpeedUp", "SwitchSpeed", "BulletTime", "Output", "SkillDaemon", "Click", "Swipe"}
MAX_JOB_BYTES = 2_000_000
MAX_ACTIONS = 1000
CONTROL_TOOL_NAMES = ("maa_agent_status", "maa_poll_run", "maa_cancel_run", "maa_start_copilot")


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def _sanitize_backend_error(text: str) -> str:
    """Remove local absolute paths from CLI errors before model/audit exposure."""
    value = str(text or "")
    value = re.sub(r"[A-Za-z]:[\\/][^\r\n'\"<>|]*", "<local-path>", value)
    value = re.sub(r"\\\\[^\s\\/'\"]+\\[^\r\n'\"<>|]*", "<local-path>", value)
    value = re.sub(r"(?<![A-Za-z0-9:])/(?:[^\s/'\"<>]+/)+[^\s'\"<>]*", "<local-path>", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:240] or "Maa-Agent 返回了未分类错误"


class MaaAgentBackend:
    def __init__(self, root: Path | None, python: Path | None, runtime_dir: Path | None, *, runner: Callable[[list[str], float], dict[str, Any]] | None = None):
        # Normalize Windows short (RUNNER~1) and long temp paths consistently so
        # containment checks and the launched job path refer to the same file.
        self.root = root.resolve() if root is not None else None
        self.python = python.resolve() if python is not None else None
        self.runtime_dir = runtime_dir.resolve() if runtime_dir is not None else None
        self._runner = runner

    @property
    def available(self) -> bool:
        if self._runner is not None:
            return True
        return bool(self.root and self.python and self.root.is_dir() and self.python.is_file() and (self.root / "maa_agent" / "__main__.py").is_file())

    @classmethod
    def discover(cls, project_dir: Path) -> "MaaAgentBackend":
        candidates: list[Path] = []
        env_root = os.environ.get("MAA2_AGENT_ROOT", "").strip()
        if env_root:
            candidates.append(Path(env_root))
        candidates.extend((project_dir / "maa-agent", project_dir.parent / "maa-agent"))
        workspace = _find_workspace_root(project_dir)
        if workspace is not None:
            candidates.append(workspace / "maa-agent")
        for root in candidates:
            try:
                root = root.resolve()
            except OSError:
                continue
            for python in (root / ".venv" / "Scripts" / "python.exe", project_dir / "python.exe"):
                if python.is_file() and (root / "maa_agent" / "__main__.py").is_file():
                    runtime = Path(os.environ.get("MAA2_AGENT_RUNTIME_DIR") or str(root / ".runtime"))
                    return cls(root, python, runtime)
        return cls(None, None, None)

    def status(self) -> dict[str, Any]:
        if not self.available:
            return {"ok": True, "available": False, "message": "Maa-Agent 运行环境尚未部署；不会启动游戏或模拟器。"}
        return {"ok": True, "available": True, "message": "已检测到 Maa-Agent 工作区；只有经用户逐次批准的开始工具会执行操作。"}

    def _invoke(self, args: list[str], timeout: float = 60.0) -> dict[str, Any]:
        if not self.available:
            return _error("maa_agent_unavailable", "Maa-Agent 运行环境未部署")
        if self._runner is not None:
            try:
                value = self._runner(args, timeout)
                return value if isinstance(value, dict) else _error("invalid_backend_response", "Maa-Agent 返回非对象")
            except subprocess.TimeoutExpired:
                return _error("maa_timeout", "Maa-Agent 请求超时")
            except Exception:
                return _error("maa_request_failed", "Maa-Agent 请求失败")
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["MAA_AGENT_RUNTIME_DIR"] = str(self.runtime_dir)
        try:
            completed = subprocess.run([str(self.python), "-m", "maa_agent", *args], cwd=str(self.root), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            return _error("maa_timeout", "Maa-Agent 请求超时")
        except OSError:
            return _error("maa_launch_failed", "无法启动 Maa-Agent 运行环境")
        try:
            result = json.loads(completed.stdout.decode("utf-8", "replace"))
        except (ValueError, UnicodeDecodeError):
            return _error("invalid_backend_response", "Maa-Agent CLI 未返回有效 JSON")
        if not isinstance(result, dict):
            return _error("invalid_backend_response", "Maa-Agent CLI 返回非对象")
        if result.get("error"):
            raw_error = str(result["error"])
            if "result.json" in raw_error and "No such file or directory" in raw_error:
                return _error("maa_run_not_found", "未找到该 Maa-Agent run_id 的记录；请核对任务编号，不会自动创建任务")
            return _error("maa_cli_error", _sanitize_backend_error(raw_error))
        return result

    @staticmethod
    def _safe_poll(value: dict[str, Any]) -> dict[str, Any]:
        if value.get("ok") is False:
            return value
        allowed = ("run_id", "executor", "game_result", "next", "error", "attempts", "mode_verified", "abort_reason", "guard_warning", "guard_degraded_attempts")
        result: dict[str, Any] = {"ok": True}
        for key in allowed:
            if key in value and isinstance(value[key], (str, int, float, bool, type(None))):
                result[key] = str(value[key])[:300] if isinstance(value[key], str) else value[key]
        for key in ("warnings",):
            if isinstance(value.get(key), list):
                result[key] = [str(item)[:240] for item in value[key][:8] if isinstance(item, str)]
        context = value.get("context")
        if isinstance(context, dict):
            result["context"] = {k: context[k] for k in ("expected_stage", "mode", "expected_kills") if isinstance(context.get(k), (str, int))}
        return result

    def poll(self, run_id: str) -> dict[str, Any]:
        result = self._invoke(["poll", run_id], timeout=45.0)
        return self._safe_poll(result)

    def cancel(self, run_id: str) -> dict[str, Any]:
        result = self._invoke(["cancel", run_id], timeout=45.0)
        if result.get("ok") is False:
            return result
        return {"ok": True, "executor": str(result.get("executor") or "cancellation_requested")[:80], "game_stopped": False, "next": "poll_then_user_verifies_game"}

    def start_copilot(self, args: dict[str, Any]) -> dict[str, Any]:
        command = [str(self.runtime_dir / args["job_file"]), "--expected-stage", args["expected_stage"], "--mode", args["mode"], "--timeout", str(args["timeout"]), "--max-attempts", str(args["max_attempts"])]
        if args["current_formation"]:
            command.append("--current-formation")
        if args["abort_on_leak"]:
            command.append("--abort-on-leak")
        result = self._invoke(["run-copilot", *command], timeout=55.0)
        if result.get("ok") is False:
            return result
        safe = self._safe_poll(result)
        safe.setdefault("executor", str(result.get("executor") or "requested")[:80])
        safe["started_via"] = "maa_start_copilot_after_user_approval"
        return safe


class MaaControlTools:
    """Validation and approval descriptions for Maa-Agent control tools."""

    def __init__(self, backend: MaaAgentBackend):
        self.backend = backend

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {"type": "function", "function": {"name": "maa_agent_status", "description": "只读：检查 Maa-Agent 运行环境是否已部署；不会启动任何进程。", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
            {"type": "function", "function": {"name": "maa_poll_run", "description": "只读：查询指定 Maa-Agent run_id 的执行状态与结构化结算摘要，不观察屏幕、不修改任务。", "parameters": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"], "additionalProperties": False}}},
            {"type": "function", "function": {"name": "maa_cancel_run", "description": "安全停止：请求取消一个已存在且已知的 Maa-Agent run_id。无需批准但不会撤退或关闭游戏；停止后需由用户核实画面。", "parameters": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"], "additionalProperties": False}}},
            {"type": "function", "function": {"name": "maa_start_copilot", "description": "高风险，必须由用户在应用中明确批准后才执行：对一个已验证的本地作业 JSON 启动 Maa-Agent Copilot。可能启动/操作模拟器、开始关卡并消耗资源。模型不得自行批准。", "parameters": {"type": "object", "properties": {"job_file": {"type": "string"}, "expected_stage": {"type": "string"}, "mode": {"type": "string", "enum": ["normal", "raid", "hard"]}, "abort_on_leak": {"type": "boolean"}, "max_attempts": {"type": "integer"}, "current_formation": {"type": "boolean"}, "timeout": {"type": "integer"}}, "required": ["job_file", "expected_stage", "mode", "abort_on_leak", "max_attempts", "current_formation"], "additionalProperties": False}}},
        ]

    @staticmethod
    def validate_arguments(name: str, raw: str | dict[str, Any] | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        try:
            values = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
        except ValueError:
            return None, _error("invalid_arguments_json", "工具参数不是有效 JSON")
        if not isinstance(values, dict):
            return None, _error("invalid_arguments", "参数必须是 JSON 对象")
        if name in ("maa_agent_status", "maa_poll_run", "maa_cancel_run"):
            if name == "maa_agent_status":
                if values:
                    return None, _error("unknown_arguments", "maa_agent_status 不接受参数")
                return {}, None
            if set(values) != {"run_id"} or not isinstance(values.get("run_id"), str) or not RUN_ID_RE.match(values["run_id"]):
                return None, _error("invalid_run_id", "run_id 必须是 6–80 位字母、数字、下划线或连字符")
            return {"run_id": values["run_id"]}, None
        allowed = {"job_file", "expected_stage", "mode", "abort_on_leak", "max_attempts", "current_formation", "timeout"}
        if set(values) - allowed:
            return None, _error("unknown_arguments", "包含未定义参数")
        job = values.get("job_file")
        if not isinstance(job, str) or not job.endswith(".json") or Path(job).name != job or len(job) < 6 or len(job) > 160 or any(ch in job for ch in '/\\:*?"<>|'):
            return None, _error("invalid_job_file", "job_file 只允许运行目录顶层的 .json 文件名，不接受路径")
        stage = values.get("expected_stage")
        if not isinstance(stage, str) or not STAGE_CODE_RE.match(stage):
            return None, _error("invalid_stage", "expected_stage 格式无效")
        mode = values.get("mode")
        if mode not in MODE_MAX_ATTEMPTS:
            return None, _error("invalid_mode", "mode 只允许 normal、raid、hard")
        for key in ("abort_on_leak", "current_formation"):
            if not isinstance(values.get(key), bool):
                return None, _error("invalid_argument_type", f"{key} 必须是布尔值")
        attempts = values.get("max_attempts")
        if not isinstance(attempts, int) or isinstance(attempts, bool) or not 1 <= attempts <= MODE_MAX_ATTEMPTS[mode]:
            return None, _error("invalid_max_attempts", "max_attempts 超出模式允许范围")
        if mode == "hard" and values["abort_on_leak"] and attempts > 1:
            return None, _error("invalid_max_attempts", "hard 模式最多尝试 1 次")
        timeout = values.get("timeout", 2400)
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 60 <= timeout <= 5400:
            return None, _error("invalid_timeout", "timeout 必须在 60–5400 秒")
        return {"job_file": job, "expected_stage": stage, "mode": mode, "abort_on_leak": values["abort_on_leak"], "max_attempts": attempts, "current_formation": values["current_formation"], "timeout": timeout}, None

    def execute_safe(self, name: str, raw: str | dict[str, Any] | None) -> dict[str, Any]:
        args, error = self.validate_arguments(name, raw)
        if error:
            return error
        if name == "maa_agent_status":
            return self.backend.status()
        if not self.backend.available:
            return _error("maa_agent_unavailable", "Maa-Agent 运行环境未部署；不会启动游戏或模拟器")
        if name == "maa_poll_run":
            return self.backend.poll(args["run_id"])
        if name == "maa_cancel_run":
            return self.backend.cancel(args["run_id"])
        return _error("approval_required", "该工具不能绕过人工批准")

    def prepare_start(self, raw: str | dict[str, Any] | None) -> dict[str, Any]:
        args, error = self.validate_arguments("maa_start_copilot", raw)
        if error:
            return error
        assert args is not None
        if not self.backend.available or self.backend.runtime_dir is None:
            return _error("maa_agent_unavailable", "Maa-Agent 运行环境未部署；不会启动游戏或模拟器")
        runtime = self.backend.runtime_dir.resolve()
        candidate = runtime / args["job_file"]
        try:
            resolved = candidate.resolve()
        except OSError:
            return _error("invalid_job_file", "作业文件不可访问")
        if resolved.parent != runtime or not resolved.is_file() or candidate.is_symlink() or resolved.suffix.lower() != ".json":
            return _error("invalid_job_file", "作业文件必须位于 Maa-Agent 运行目录顶层且是普通 JSON 文件")
        try:
            if resolved.stat().st_size > MAX_JOB_BYTES:
                return _error("invalid_job_file", "作业文件超过 2 MB 上限")
            raw_bytes = resolved.read_bytes()
            digest = hashlib.sha256(raw_bytes).hexdigest()
            data = json.loads(raw_bytes.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            return _error("invalid_job_file", "作业文件不是有效 UTF-8 JSON 对象")
        if not isinstance(data, dict):
            return _error("invalid_job_file", "作业文件不是有效 JSON 对象")
        stage_name = data.get("stage_name")
        if not isinstance(stage_name, str) or not STAGE_CODE_RE.match(stage_name) or stage_name.upper() != args["expected_stage"].upper():
            return _error("job_stage_mismatch", "作业 stage_name 必须与 expected_stage 一致，避免批准关卡与实际作业不符")
        actions = data.get("actions")
        if not isinstance(actions, list) or not actions or len(actions) > MAX_ACTIONS or any(not isinstance(action, dict) for action in actions):
            return _error("invalid_job_actions", "作业必须含受限数量的动作对象列表")
        action_types: dict[str, int] = {}
        for action in actions:
            kind = action.get("type", "Deploy")
            if not isinstance(kind, str) or kind not in ALLOWED_ACTION_TYPES:
                return _error("invalid_job_actions", "作业包含未允许的动作类型")
            action_types[kind] = action_types.get(kind, 0) + 1
        args["job_file"] = resolved.name
        mode_label = {"normal": "普通", "raid": "突袭", "hard": "磨难"}[args["mode"]]
        action_summary = "、".join(f"{kind}×{count}" for kind, count in sorted(action_types.items()))
        screen_actions = action_types.get("Click", 0) + action_types.get("Swipe", 0)
        details = [
            f"作业文件：{resolved.name} · SHA-256 {digest[:12]}…",
            f"目标关卡：{args['expected_stage']} · {mode_label}模式",
            f"共 {len(actions)} 个动作：{action_summary}",
            *(["含 Click/Swipe 屏幕动作；批准前请确认你已审阅其坐标与来源。"] if screen_actions else []),
            f"最多尝试 {args['max_attempts']} 次 · {'漏怪自动中止' if args['abort_on_leak'] else '不启用漏怪中止'}",
            f"使用当前编队：{'是' if args['current_formation'] else '否'} · 超时 {args['timeout']} 秒",
            "可能启动或操作模拟器、开始关卡并消耗游戏资源；批准只对本次调用有效。",
        ]
        return {"ok": True, "approval_required": True, "arguments": args, "job_sha256": digest, "title": "批准 Maa-Agent 开始一次 Copilot 任务？", "summary": f"即将对 {args['expected_stage']}（{mode_label}）启动受控执行", "details": details}

    def execute_approved_start(self, args: dict[str, Any], *, approved: bool, expected_sha256: str | None = None) -> dict[str, Any]:
        # Defense in depth: this function refuses unless the caller passes the
        # UI-gate decision explicitly; argument strings never carry approval.
        if approved is not True:
            return _error("approval_denied", "用户未批准，未执行任何 Maa-Agent 操作")
        validated, error = self.validate_arguments("maa_start_copilot", args)
        if error or validated is None:
            return error or _error("invalid_arguments", "参数校验失败")
        if not self.backend.available:
            return _error("maa_agent_unavailable", "Maa-Agent 运行环境未部署")
        # Re-inspect the exact file after the human decision. A changed or
        # replaced job must be shown to the user again, never silently start.
        checked = self.prepare_start(validated)
        if not checked.get("ok"):
            return checked
        if not expected_sha256 or not isinstance(expected_sha256, str) or not secrets.compare_digest(checked["job_sha256"], expected_sha256):
            return _error("job_changed_after_approval", "作业文件在批准后发生变化，已拒绝启动；请重新核对并批准")
        return self.backend.start_copilot(validated)
