"""Read-only optional DSH availability detection.

This module never starts DSH, edits profiles, installs plugins, reads DSH account
credentials or copies bridge tokens. It may validate the existing plugin bridge
with one loopback GET /state when explicitly requested. Tokens stay in memory
and are never included in snapshots, errors, logs or audits.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from chat_worker import BRIDGE_FILENAME, LOCAL_HOSTS, STATE_PATH

MAX_DESCRIPTOR_BYTES = 65536
MAX_STATE_BYTES = 1_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _result(state: str, label: str, detail: str, action: str, *, installed_hint: bool = False, bridge_present: bool = False) -> dict[str, Any]:
    return {"state": state, "label": label, "detail": detail, "action": action, "can_select": state == "ready", "installed_hint": bool(installed_hint), "bridge_present": bool(bridge_present), "verified": state in {"ready", "bridge_not_ready"}}


def _read_bridge(path: Path) -> tuple[str, str] | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_DESCRIPTOR_BYTES:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        base_url = str(data.get("baseUrl") or "").rstrip("/")
        token = str(data.get("token") or "")
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.hostname.lower() not in LOCAL_HOSTS or parsed.username or parsed.password or parsed.query or parsed.fragment or not token:
            return None
        return base_url, token
    except (OSError, ValueError, TypeError, UnicodeDecodeError):
        return None


def _has_install_hint(env: dict[str, str], home: Path) -> bool:
    candidates: list[Path] = []
    raw = str(env.get("DSH_HOME") or "").strip()
    if raw:
        candidates.append(Path(raw))
    candidates.append(home / ".dsh")
    for folder in candidates:
        try:
            if (folder / "profiles" / "desktop").is_dir():
                return True
        except OSError:
            continue
    try:
        return shutil.which("dsh", path=str(env.get("PATH") or "")) is not None
    except OSError:
        return False


class DSHIntegration:
    """Filesystem-only detection plus optional background local bridge check."""

    def __init__(self, project_dir: Path, *, env: dict[str, str] | None = None, home: Path | None = None, opener: Any = None, timeout: float = 2.0, probe: Callable[..., dict[str, Any]] | None = None):
        self.project_dir = Path(project_dir)
        self.env = dict(os.environ if env is None else env)
        self.home = Path(home) if home is not None else Path.home()
        self.opener = opener
        self.timeout = max(0.2, float(timeout))
        self._probe = probe
        self._lock = threading.Lock()
        self._verifying = False
        self._generation = 0
        self._snapshot = self._detect(verify=False)

    def _detect(self, *, verify: bool) -> dict[str, Any]:
        if self._probe is not None:
            try:
                value = self._probe(verify=verify)
                return value if isinstance(value, dict) else _result("unreachable", "DSH 验证失败", "探测返回无效结果。", "继续使用自选直连模型；稍后可重试。")
            except Exception:
                return _result("unreachable", "DSH 验证失败", "只读探测发生错误，未修改任何配置。", "继续使用自选直连模型；稍后可重试。")
        path = self.project_dir / BRIDGE_FILENAME
        installed = _has_install_hint(self.env, self.home)
        try:
            present = path.exists()
        except OSError:
            present = False
        if not present:
            if installed:
                return _result("installed_no_bridge", "发现 DSH 安装痕迹，但未检测到插件桥", "不会扫描内部 node_modules 或自动修改 profile；这不影响自选直连模型。", "如需使用旧 DSH 后端，请由你手动安装并加载「明日方舟进度」插件，然后重新检测。", installed_hint=True)
            return _result("not_installed", "未检测到 DSH 安装或插件桥", "Frostline 独立运行，不要求安装 DSH；本页没有启动任何 DSH 进程。", "继续使用自有 OpenAI 兼容 API 或本地模型；无需为使用应用而安装 DSH。")
        bridge = _read_bridge(path)
        if bridge is None:
            return _result("invalid_bridge", "检测到 DSH 桥描述符，但内容无效", "描述符缺失令牌、无法解析，或地址不是本机回环；不会使用或显示其中内容。", "确认插件为本仓库版本且 DSH 正在运行；继续使用自选直连不受影响。", installed_hint=installed, bridge_present=True)
        if not verify:
            return _result("bridge_unverified", "检测到 DSH 本地桥，尚未验证", "只确认了插件描述符格式与回环地址；尚未证明当前会话或模型登录可用。", "点击 DSH 卡片或验证按钮进行一次本地只读检查；确认前不会切换默认后端。", installed_hint=installed, bridge_present=True)
        base_url, token = bridge
        opener = self.opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        request = urllib.request.Request(base_url + STATE_PATH, headers={"accept": "application/json", "x-frostline-token": token}, method="GET")
        try:
            with opener.open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_STATE_BYTES + 1)
        except urllib.error.HTTPError as error:
            return _result("unreachable", "DSH 本地桥拒绝或未响应验证", f"本地桥返回 HTTP {int(error.code)}；没有更改 AI 后端。", "确认 DSH 已运行并加载插件后重试；也可以继续使用自选直连模型。", installed_hint=installed, bridge_present=True)
        except Exception:
            return _result("unreachable", "DSH 本地桥当前无法连接", "只读状态请求失败或超时；没有启动 DSH，也没有更改 AI 后端。", "确认 DSH 和插件正在运行后重试；继续使用自选直连模型不受影响。", installed_hint=installed, bridge_present=True)
        if len(raw) > MAX_STATE_BYTES:
            return _result("invalid_bridge", "DSH 本地桥状态响应过大", "为避免界面卡顿，未继续解析该响应；没有更改 AI 后端。", "检查 DSH 插件状态或继续使用自选直连。", installed_hint=installed, bridge_present=True)
        try:
            state = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            state = None
        if not isinstance(state, dict):
            return _result("invalid_bridge", "DSH 本地桥返回了无法解析的状态", "状态不是有效 JSON 对象；没有读取或显示桥令牌。", "重启或重新加载 DSH 插件后再试；不影响自选直连。", installed_hint=installed, bridge_present=True)
        if bool(state.get("ready")):
            return _result("ready", "已验证 DSH 本地桥与会话可用", "只读状态检查成功。复用 DSH 属于可选旧后端，仍需遵守它自己的权限流程；不会自动授予完全权限。", "点击 DSH 卡片后再点击保存，才会把该可选后端写入你的配置；也可继续使用自选直连。", installed_hint=installed, bridge_present=True)
        return _result("bridge_not_ready", "DSH 本地桥可达，但专用会话尚未就绪", "桥验证成功，但 DSH 报告 ready=false；可能仍在初始化或等待用户配置。", "在 DSH 中确认插件已加载、会话初始化完成后重新验证；不影响自选直连。", installed_hint=installed, bridge_present=True)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            result = dict(self._snapshot)
            result["verifying"] = self._verifying
            result["generation"] = self._generation
            return result

    def start_verify(self) -> bool:
        with self._lock:
            if self._verifying:
                return False
            self._verifying = True
            if self._snapshot.get("state") in {"not_installed", "installed_no_bridge"}:
                # Nothing to contact; report filesystem-only result immediately.
                self._verifying = False
                self._generation += 1
                return False

        def run() -> None:
            value = self._detect(verify=True)
            with self._lock:
                self._snapshot = value
                self._verifying = False
                self._generation += 1

        threading.Thread(target=run, name="frostline-dsh-probe", daemon=True).start()
        return True


def probe_dsh(project_dir: Path, *, env: dict[str, str] | None = None, home: Path | None = None, opener: Any = None, timeout: float = 2.0, verify: bool = False, probe: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """One-shot read-only detection; verify=True performs at most one loopback GET."""
    manager = DSHIntegration(project_dir, env=env, home=home, opener=opener, timeout=timeout, probe=probe)
    return manager._detect(verify=True) if verify else manager.snapshot()


def public_dsh_snapshot(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Whitelist fields for environment health so future additions cannot leak tokens."""
    value = snapshot if isinstance(snapshot, dict) else {}
    return {"state": str(value.get("state") or "not_checked"), "label": str(value.get("label") or "DSH 状态尚未检查"), "detail": str(value.get("detail") or ""), "verified": bool(value.get("verified")), "verifying": bool(value.get("verifying"))}
