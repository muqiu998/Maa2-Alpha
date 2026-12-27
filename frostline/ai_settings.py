"""Provider-neutral AI settings and Windows-protected credential storage.

Only non-secret routing fields belong in ai_config.json. API keys are stored via
Windows Credential Manager (generic credentials, current user) and are never
returned by serialization or written to logs.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import ipaddress
import json
import os
from pathlib import Path
from typing import Any, Protocol
import urllib.parse

AI_CONFIG_FILENAME = "ai_config.json"
PROVIDER_OPENAI_COMPATIBLE = "openai_compatible"
PROVIDER_DSH = "dsh"
SUPPORTED_PROVIDERS = (PROVIDER_OPENAI_COMPATIBLE, PROVIDER_DSH)
MAX_API_KEY_CHARS = 4096


class AIConfigError(ValueError):
    """Invalid or incomplete AI configuration that is safe to display."""


class SecretStoreError(RuntimeError):
    """The OS-protected credential store could not be accessed."""


class SecretStore(Protocol):
    def set_secret(self, target: str, value: str) -> None: ...
    def get_secret(self, target: str) -> str | None: ...
    def delete_secret(self, target: str) -> bool: ...


class MemorySecretStore:
    """In-memory store for tests and non-persistent previews; never persisted."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def set_secret(self, target: str, value: str) -> None:
        self._values[target] = value

    def get_secret(self, target: str) -> str | None:
        return self._values.get(target)

    def delete_secret(self, target: str) -> bool:
        return self._values.pop(target, None) is not None


if os.name == "nt":
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _CRED_TYPE_GENERIC = 1
    _CRED_PERSIST_LOCAL_MACHINE = 2
    _ERROR_NOT_FOUND = 1168

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _advapi32.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
    _advapi32.CredWriteW.restype = wintypes.BOOL
    _advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
    _advapi32.CredReadW.restype = wintypes.BOOL
    _advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi32.CredDeleteW.restype = wintypes.BOOL
    _advapi32.CredFree.argtypes = [ctypes.c_void_p]
    _advapi32.CredFree.restype = None


class WindowsCredentialStore:
    """Store opaque blobs as generic Windows credentials for the current user."""

    USERNAME = "maa2-ai-key"

    def __init__(self, service: str = "Maa2Alpha.AI") -> None:
        if os.name != "nt":
            raise SecretStoreError("Windows 凭据管理器仅在 Windows 可用")
        self.service = service

    def set_secret(self, target: str, value: str) -> None:
        if not target or not value:
            raise SecretStoreError("凭据目标或内容为空")
        raw = value.encode("utf-16-le")
        if len(raw) > 2400:
            raise SecretStoreError("API Key 过长，无法保存到 Windows 凭据管理器")
        blob = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        credential = _CREDENTIALW()
        credential.Flags = 0
        credential.Type = _CRED_TYPE_GENERIC
        credential.TargetName = target
        credential.Comment = "Maa2 AI provider key; never shown in plain text"
        credential.CredentialBlobSize = len(raw)
        credential.CredentialBlob = blob
        credential.Persist = _CRED_PERSIST_LOCAL_MACHINE
        credential.AttributeCount = 0
        credential.Attributes = None
        credential.TargetAlias = None
        credential.UserName = self.USERNAME
        if not _advapi32.CredWriteW(ctypes.byref(credential), 0):
            error = ctypes.get_last_error()
            raise SecretStoreError(f"Windows 凭据写入失败（Win32 {error}）")

    def get_secret(self, target: str) -> str | None:
        if not target:
            return None
        pointer = ctypes.POINTER(_CREDENTIALW)()
        if not _advapi32.CredReadW(target, _CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
            error = ctypes.get_last_error()
            if error == _ERROR_NOT_FOUND:
                return None
            raise SecretStoreError(f"Windows 凭据读取失败（Win32 {error}）")
        try:
            item = pointer.contents
            if item.CredentialBlobSize == 0:
                return ""
            raw = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize)
            try:
                return raw.decode("utf-16-le")
            except UnicodeDecodeError as error:
                raise SecretStoreError("Windows 凭据内容无法解码") from error
        finally:
            _advapi32.CredFree(pointer)

    def delete_secret(self, target: str) -> bool:
        if not target:
            return False
        if _advapi32.CredDeleteW(target, _CRED_TYPE_GENERIC, 0):
            return True
        error = ctypes.get_last_error()
        if error == _ERROR_NOT_FOUND:
            return False
        raise SecretStoreError(f"Windows 凭据删除失败（Win32 {error}）")


def default_secret_store() -> SecretStore:
    if os.name == "nt":
        return WindowsCredentialStore()
    return MemorySecretStore()


def _loopback(host: str | None) -> bool:
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalize_base_url(value: str) -> str:
    raw = str(value or "").strip()
    if not raw or any(ord(ch) < 32 or ch.isspace() for ch in raw):
        raise AIConfigError("请输入有效的 Base URL，例如 https://api.deepseek.com/v1")
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError as error:
        raise AIConfigError("Base URL 格式无效") from error
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise AIConfigError("Base URL 必须是 http:// 或 https:// 地址")
    if parsed.username is not None or parsed.password is not None:
        raise AIConfigError("请不要把账号或 API Key 写在 URL 中")
    if parsed.query or parsed.fragment:
        raise AIConfigError("Base URL 不应包含查询参数或 # 片段")
    try:
        port = parsed.port
    except ValueError as error:
        raise AIConfigError("Base URL 端口无效") from error
    scheme = parsed.scheme.lower()
    if scheme == "http" and not _loopback(parsed.hostname):
        raise AIConfigError("为保护 API Key，非本机地址必须使用 HTTPS；http 仅允许 localhost/回环地址")
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    netloc = host + (f":{port}" if port else "")
    path = parsed.path.rstrip("/")
    return f"{scheme}://{netloc}{path}"


def clean_model(value: str) -> str:
    model = str(value or "").strip()
    if not model:
        raise AIConfigError("请输入模型名称")
    if len(model) > 200 or any(ord(ch) < 32 for ch in model):
        raise AIConfigError("模型名称无效")
    return model


def credential_target_for(base_url: str, service: str = "Maa2Alpha.AI") -> str:
    digest = hashlib.sha256(base_url.encode("utf-8")).hexdigest()[:20]
    return f"{service}/{digest}"


def _target(config: dict[str, Any]) -> str:
    return str(config.get("credential_target") or "")


def has_saved_ai_key(config: dict[str, Any], store: SecretStore) -> bool:
    """Return only credential presence; the plaintext value never leaves the store call."""
    target = _target(config)
    if not target:
        return False
    return store.get_secret(target) is not None


def clear_saved_ai_key(config: dict[str, Any], store: SecretStore) -> bool:
    """Explicitly delete the active config's stored key; routing config is untouched."""
    target = _target(config)
    if not target:
        return False
    return store.delete_secret(target)


def default_ai_config() -> dict[str, Any]:
    return {"provider": PROVIDER_OPENAI_COMPATIBLE, "base_url": "", "model": "", "credential_target": ""}


def load_ai_config(path: Path | str) -> tuple[dict[str, Any], str | None]:
    result = default_ai_config()
    target = Path(path)
    if not target.exists():
        return result, None
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("not an object")
        provider = loaded.get("provider", PROVIDER_OPENAI_COMPATIBLE)
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError("unsupported provider")
        result.update(
            provider=provider,
            base_url=str(loaded.get("base_url") or ""),
            model=str(loaded.get("model") or ""),
            credential_target=str(loaded.get("credential_target") or ""),
        )
        return result, None
    except (OSError, ValueError, TypeError) as error:
        return result, f"AI 配置无法读取，已显示未配置状态：{error}"


def validate_ai_config(config: dict[str, Any], store: SecretStore) -> dict[str, Any]:
    provider = str(config.get("provider") or "")
    if provider not in SUPPORTED_PROVIDERS:
        raise AIConfigError("未知的 AI 后端")
    if provider == PROVIDER_DSH:
        return {"provider": provider, "base_url": "", "model": "", "credential_target": ""}
    base_url = normalize_base_url(config.get("base_url", ""))
    model = clean_model(config.get("model", ""))
    target = credential_target_for(base_url)
    try:
        key = store.get_secret(target)
    except SecretStoreError as error:
        raise AIConfigError(str(error)) from error
    if not key and not _loopback(urllib.parse.urlsplit(base_url).hostname):
        raise AIConfigError("远程 AI 服务需要 API Key；请先在 AI 设置中安全保存")
    return {"provider": provider, "base_url": base_url, "model": model, "credential_target": target}


def save_ai_config(
    path: Path | str,
    *,
    provider: str,
    base_url: str,
    model: str,
    api_key: str,
    store: SecretStore,
) -> dict[str, Any]:
    if provider not in SUPPORTED_PROVIDERS:
        raise AIConfigError("未知的 AI 后端")
    if provider == PROVIDER_DSH:
        # Keep the last direct-provider routing fields so switching back after a
        # restart does not lose the chosen endpoint/model. The OS credential is
        # still referenced only by its hashed target, never by plaintext key.
        previous, _ = load_ai_config(path)
        normalized = {
            "provider": PROVIDER_DSH,
            "base_url": str(previous.get("base_url") or ""),
            "model": str(previous.get("model") or ""),
            "credential_target": str(previous.get("credential_target") or ""),
        }
    else:
        base = normalize_base_url(base_url)
        chosen_model = clean_model(model)
        key = str(api_key or "").strip()
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
            raise AIConfigError("API Key 含有无效控制字符")
        if len(key) > MAX_API_KEY_CHARS:
            raise AIConfigError("API Key 过长")
        target = credential_target_for(base)
        try:
            existing = store.get_secret(target) or ""
        except SecretStoreError as error:
            raise AIConfigError(str(error)) from error
        if key:
            try:
                store.set_secret(target, key)
            except SecretStoreError as error:
                raise AIConfigError(str(error)) from error
        elif not existing and not _loopback(urllib.parse.urlsplit(base).hostname):
            raise AIConfigError("远程 AI 服务需要 API Key")
        normalized = validate_ai_config({"provider": provider, "base_url": base, "model": chosen_model}, store)
    target_path = Path(path)
    temporary = target_path.with_name(f".{target_path.name}.{os.getpid()}.tmp")
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(normalized, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target_path)
    except OSError as error:
        raise AIConfigError(f"无法保存 AI 配置：{error}") from error
    finally:
        try:
            if temporary.exists():
                temporary.unlink()
        except OSError:
            pass
    return normalized
