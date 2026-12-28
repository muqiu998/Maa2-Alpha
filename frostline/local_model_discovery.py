"""User-triggered discovery of common OpenAI-compatible local model servers.

Only fixed numeric loopback addresses are probed. No LAN scanning, proxy use,
redirect following, credentials or background periodic requests are allowed.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

LOCAL_MODEL_CANDIDATES = (
    ("Ollama", "http://127.0.0.1:11434/v1"),
    ("LM Studio", "http://127.0.0.1:1234/v1"),
    ("vLLM", "http://127.0.0.1:8000/v1"),
    ("llama.cpp", "http://127.0.0.1:8080/v1"),
)
MAX_MODELS_RESPONSE = 1_000_000
MAX_MODELS = 64


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _models_from_response(raw: bytes) -> list[str]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(value, dict) or not isinstance(value.get("data"), list):
        return []
    models: list[str] = []
    for item in value["data"]:
        if not isinstance(item, dict):
            continue
        identifier = item.get("id")
        if isinstance(identifier, str):
            cleaned = identifier.strip()
            if cleaned and len(cleaned) <= 200 and cleaned not in models:
                models.append(cleaned)
                if len(models) >= MAX_MODELS:
                    break
    return models


def probe_local_models(
    candidates: tuple[tuple[str, str], ...] | list[tuple[str, str]] = LOCAL_MODEL_CANDIDATES,
    *,
    timeout: float = 0.8,
    opener: Any = None,
    probe: Callable[[str, str], list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Probe supplied candidates sequentially; callers use only trusted constants."""
    results: list[dict[str, Any]] = []
    client = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    for name, base_url in candidates:
        url = str(base_url).rstrip("/")
        try:
            models = list(probe(name, url)[:MAX_MODELS]) if probe is not None else _probe_one(client, url, timeout)
        except Exception:
            models = []
        cleaned: list[str] = []
        for model in models:
            if isinstance(model, str):
                value = model.strip()[:200]
                if value and value not in cleaned:
                    cleaned.append(value)
                    if len(cleaned) >= MAX_MODELS:
                        break
        models = cleaned
        if models:
            results.append({"name": str(name), "base_url": url, "models": models})
    return results


def _probe_one(opener: Any, base_url: str, timeout: float) -> list[str]:
    request = urllib.request.Request(base_url + "/models", headers={"Accept": "application/json", "User-Agent": "Maa2-Alpha/local-model-discovery"}, method="GET")
    try:
        with opener.open(request, timeout=max(0.1, float(timeout))) as response:
            content_type = str(response.headers.get("Content-Type") or "").lower()
            raw = response.read(MAX_MODELS_RESPONSE + 1)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []
    if len(raw) > MAX_MODELS_RESPONSE or "json" not in content_type:
        return []
    return _models_from_response(raw)


class LocalModelDiscovery:
    """Non-blocking, on-demand discovery for the UI; never runs periodically."""

    def __init__(self, *, timeout: float = 0.8, probe: Callable[[], list[dict[str, Any]]] | None = None):
        self.timeout = timeout
        self._probe = probe or (lambda: probe_local_models(timeout=self.timeout))
        self._lock = threading.Lock()
        self._status = "idle"
        self._results: list[dict[str, Any]] = []
        self._message = ""
        self._generation = 0

    def start(self) -> bool:
        with self._lock:
            if self._status == "searching":
                return False
            self._status = "searching"
            self._message = "正在只读检查常见本机回环模型端口…"
            self._results = []

        def run() -> None:
            try:
                value = self._probe()
                results = list(value) if isinstance(value, list) else []
                status = "found" if results else "empty"
                message = f"发现 {len(results)} 个本机 OpenAI 兼容服务。" if results else "未在常见回环端口发现可用的本机模型服务；你仍可手动填写地址，或使用自己的云端 API。"
            except Exception:
                results = []
                status = "error"
                message = "本机模型发现过程出错；没有更改配置，可重试或手动填写。"
            with self._lock:
                self._results = results
                self._status = status
                self._message = message
                self._generation += 1

        threading.Thread(target=run, name="frostline-local-model-discovery", daemon=True).start()
        return True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"status": self._status, "results": [{"name": str(item.get("name") or ""), "base_url": str(item.get("base_url") or ""), "models": list(item.get("models") or [])} for item in self._results], "message": self._message, "generation": self._generation}


def choose_discovered_model(results: list[dict[str, Any]]) -> tuple[str, str, str] | None:
    """Return (service name, loopback base URL, first model) only for trusted loopback URLs."""
    for item in results:
        if not isinstance(item, dict):
            continue
        base = str(item.get("base_url") or "")
        models = item.get("models") if isinstance(item.get("models"), list) else []
        parsed = urllib.parse.urlsplit(base)
        try:
            port = parsed.port
        except ValueError:
            port = None
        if parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and port is not None and parsed.username is None and parsed.password is None and parsed.query == "" and parsed.fragment == "" and parsed.path.rstrip("/") == "/v1" and models and isinstance(models[0], str) and models[0].strip():
            return str(item.get("name") or "本机服务"), base.rstrip("/"), models[0].strip()
    return None
