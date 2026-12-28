"""Read-only, offline environment health projection for the UI.

This module never spawns processes, touches ADB, loads credentials or opens a
network connection. Callers pass already-sanitized application snapshots.
"""
from __future__ import annotations

from typing import Any

STATUS_LABELS = {
    "ok": "已就绪",
    "demo": "虚构演示",
    "info": "按需配置",
    "warning": "需注意",
    "error": "需要处理",
    "unverified": "未自动检查",
}


def _item(identifier: str, title: str, status: str, summary: str, action: str) -> dict[str, str]:
    return {"id": identifier, "title": title, "status": status, "badge": STATUS_LABELS.get(status, status), "summary": summary.strip(), "action": action.strip()}


def build_health_report(
    *,
    snapshot: dict[str, Any] | None,
    ai_snapshot: dict[str, Any] | None,
    ai_config: dict[str, Any] | None,
    ai_key_present: bool,
    worker_error: str | None = None,
    credential_error: str | None = None,
    dsh_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    items: list[dict[str, str]] = []
    snapshot = snapshot if isinstance(snapshot, dict) else None
    ai_snapshot = ai_snapshot if isinstance(ai_snapshot, dict) else {}
    ai_config = ai_config if isinstance(ai_config, dict) else {}

    # 1. Progress data: demo is intentional, not an error.
    if snapshot is None:
        detail = str(worker_error or "正在首次加载本地进度数据。").strip()
        items.append(_item("data", "进度数据", "error" if worker_error else "info", detail, "等待刷新；若持续失败，打开「数据」页查看诊断并选择本机数据。"))
    elif snapshot.get("source_mode") == "demo":
        problem = str(snapshot.get("real_problem") or "尚未同时发现真实关卡表与 MAA 运行目录。").strip()
        items.append(_item("data", "进度数据", "demo", "当前显示内置原创虚构演示，不是真实游戏记录。" + problem, "可直接体验只读 AI；要查看自己的进度，请在「数据」页接入真实本地数据。"))
    else:
        overview = snapshot.get("overview") if isinstance(snapshot.get("overview"), dict) else {}
        chapter = overview.get("chapter") if isinstance(overview.get("chapter"), dict) else {}
        title = str(chapter.get("title") or "当前篇章").strip()
        cleared = int(chapter.get("cleared_entries") or 0)
        total = int(chapter.get("entry_count") or 0)
        items.append(_item("data", "进度数据", "ok", f"已识别真实本机只读进度。当前篇章：{title}，进度 {cleared} / {total}。", "无需操作；数据刷新与手动补录请在「数据」页查看。"))

    # 2. AI backend and tool support. Never claim an untested model supports tools.
    provider = str(ai_config.get("provider") or "openai_compatible")
    dsh_info = dsh_status if isinstance(dsh_status, dict) else {}
    dsh_state = str(dsh_info.get("state") or "not_checked")
    dsh_label = str(dsh_info.get("label") or "尚未检查 DSH 状态").strip()
    dsh_detail = str(dsh_info.get("detail") or "").strip()
    if provider == "dsh":
        if dsh_state == "ready":
            items.append(_item("ai", "AI 后端", "ok", "当前选择 DSH 可选后端，已验证本地桥与会话可用；直接 OpenAI 兼容路由仍被保留。", "需要游戏控制时仍须遵守 DSH 自己的权限流程；也可切换到自选直连与 Frostline 逐次批准。"))
        elif dsh_status is None:
            items.append(_item("ai", "AI 后端", "info", "当前选择 DSH 可选后端；直接 OpenAI 兼容配置保留但不生效。", "确保本机 DSH 运行并加载进度插件；旧的授权流程保持不变。"))
        else:
            items.append(_item("ai", "AI 后端", "warning", f"当前配置选择 DSH，但会话当前未验证可用：{dsh_label}。{dsh_detail}", "可切换到自选 OpenAI 兼容/本机模型；DSH 验证成功并由你重新保存前，不要把该后端视为可用。"))
    elif not ai_snapshot.get("connected", False):
        error = str(ai_snapshot.get("config_error") or ai_config.get("model") or "尚未保存有效的直接 AI 配置。").strip()
        if ai_config.get("model"):
            summary = f"模型 {ai_config.get('model')} 的直接调用尚未就绪：{error}"
        else:
            summary = "尚未完成直接 AI 配置；提示规则和配置格式不会发送任何聊天内容。"
        items.append(_item("ai", "AI 后端", "error" if ai_config.get("model") else "info", summary, "打开「AI 设置」，选择 OpenAI 兼容服务，保存地址、模型与所需 Key，再点击测试连接。"))
    else:
        model = str(ai_snapshot.get("model") or ai_config.get("model") or "未命名模型").strip()
        test_status = str(ai_snapshot.get("test_status") or "idle")
        if test_status == "error":
            status, note = "warning", f"模型 {model} 的最近一次连接测试失败：{str(ai_snapshot.get('test_message') or '')[:160]}"
        elif test_status == "ok":
            status, note = "ok", f"OpenAI 兼容后端已配置，最近一次 /models 测试成功；模型：{model}。"
        elif test_status == "testing":
            status, note = "info", f"正在测试模型服务；模型：{model}。"
        else:
            status, note = "ok", f"OpenAI 兼容后端已配置；模型：{model}。本页不发起连接测试，也不保证该模型支持工具调用。"
        items.append(_item("ai", "AI 后端", status, note, "若模型不支持 tools，纯聊天仍可用或自动降级；需要进度工具/受控启动时请选择支持 function calling 的模型。"))

    # 3. Credential presence only: never touch or display the secret value.
    target = str(ai_config.get("credential_target") or "")
    fingerprint = target[:10] + "…" if target else ""
    if credential_error:
        items.append(_item("credential", "API Key 凭据", "warning", f"无法确认当前凭据状态：{str(credential_error)[:160]}", "检查 Windows 凭据管理器是否可用；需要时可重新保存 Key，应用不会显示已存明文。"))
    elif provider == "dsh" or not target:
        items.append(_item("credential", "API Key 凭据", "info", "当前没有直接 AI 使用的已保存凭据目标；本地回环模型通常可以免 Key。", "需要远程模型时，在「AI 设置」输入 Key 并保存；Key 只存 Windows 凭据管理器。"))
    elif ai_key_present:
        items.append(_item("credential", "API Key 凭据", "ok", f"当前地址的 Key 已保存；凭据目标指纹 {fingerprint}。明文不会出现在配置、界面或审计中。", "可在「AI 设置」两次点击显式清除当前地址的 Key；清除不会自动删除路由配置。"))
    else:
        items.append(_item("credential", "API Key 凭据", "warning", f"当前凭据目标 {fingerprint} 没有找到已保存的 Key。", "远程服务需要重新输入并保存 Key；本地免 Key 服务可忽略。"))

    # 3b. Optional DSH reuse is advice only; never auto-select it as provider.
    if dsh_state == "ready":
        dsh_item = _item("dsh", "DSH 可选会话", "ok", dsh_label + "。" + dsh_detail, "仅在你点击 DSH 卡片并保存后启用；不会自动切换，也不会自动授予完全权限。")
    elif dsh_state in {"bridge_unverified", "bridge_not_ready"}:
        dsh_item = _item("dsh", "DSH 可选会话", "info", dsh_label + "。" + dsh_detail, "在「AI 设置」点击 DSH 进行一次本地验证；当前默认直连和只读模式不变。")
    elif dsh_state in {"unreachable", "invalid_bridge"}:
        dsh_item = _item("dsh", "DSH 可选会话", "warning" if provider == "dsh" else "info", dsh_label + "。" + dsh_detail, "DSH 不可用不影响自选直连；确认 DSH 运行并可重试，必要时切回直连。")
    elif dsh_state == "installed_no_bridge":
        dsh_item = _item("dsh", "DSH 可选会话", "info", dsh_label + "。" + dsh_detail, "仅为可选旧后端；Frostline 不自动注册插件、不修改 profile，继续使用自选模型即可。")
    else:
        dsh_item = _item("dsh", "DSH 可选会话", "info", dsh_label + ("。" + dsh_detail if dsh_detail else "。"), "DSH 不是必需组件；不需要为了使用 Frostline 安装它。")
    items.append(dsh_item)

    # 4. Bundled Maa-Agent application backend: only the application's static detection.
    backend = ai_snapshot.get("maa_backend") if isinstance(ai_snapshot.get("maa_backend"), dict) else {}
    if backend.get("available"):
        items.append(_item("maa_runtime", "内置 Maa-Agent 运行时", "ok", str(backend.get("message") or "已检测到 Maa-Agent 工作区。").strip(), "受控启动仍必须由你在「指挥」页逐次批准；离线检测不代表设备或任务已经通过验收。"))
    else:
        items.append(_item("maa_runtime", "内置 Maa-Agent 运行时", "warning", str(backend.get("message") or "尚未检测到 Maa-Agent 工作区。").strip(), "标准安装器应包含便携运行时；若缺失请重新安装，受控启动在缺失时不会执行。"))

    # 5. External prerequisites are deliberately not probed by the UI.
    items.append(_item("external_tools", "外部 MAA / ADB / 模拟器", "unverified", "本页不运行 doctor、不连接 ADB、不观察屏幕，也不启动模拟器；无法确认官方 MAA/maa-cli、Core 资源与设备当前状态。", "在明确授权后由用户或真机验收流程运行诊断并确认模拟器、游戏登录、ADB 与设备连接。"))
    items.append(_item("tool_policy", "工具权限与审计边界", "ok", "只读进度查询自动执行；Maa-Agent 启动逐次人工批准，拒绝/超时/停止不执行；取消只请求停止，不保证撤退或关闭游戏。", "脱敏审计记录工具/批准/停止元数据；不会发送聊天正文、Key、工具参数或结果。"))

    statuses = {item["status"] for item in items}
    if "error" in statuses:
        overall, overall_label = "needs_attention", "有基础配置需要处理"
    elif statuses & {"warning", "demo"}:
        overall, overall_label = "partial", "应用可用 · 部分能力待配置或仅演示"
    else:
        overall, overall_label = "app_ready", "应用内检查通过"
    if overall == "app_ready":
        detail = "应用内能静态确认的项目已就绪；外部 MAA/ADB/设备与真实模型效果仍未自动验证。"
    elif overall == "partial":
        detail = "基础界面可用；请根据下方提示区分虚构演示、可选后端和真实使用所需配置。"
    else:
        detail = "有项目需要处理；这不影响打开原创演示或查看本机已有数据，但对应 AI/受控能力尚未就绪。"
    return {"overall": overall, "label": overall_label, "detail": detail, "items": items, "offline": True, "probed_external": False}
