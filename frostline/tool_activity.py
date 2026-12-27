"""Human-readable, privacy-safe labels for direct-AI tool activity.

Only tool names, round numbers, booleans and approval outcomes are formatted.
Arguments and tool results never enter this module, matching the audit policy.
"""
from __future__ import annotations

from typing import Any

TOOL_LABELS = {
    "get_progress_overview": "读取进度概览",
    "list_chapters": "读取篇章列表",
    "get_current_chapter_stages": "读取当前篇章关卡",
    "maa_agent_status": "检查 Maa-Agent 环境",
    "maa_poll_run": "查询 Maa-Agent 任务状态",
    "maa_cancel_run": "请求取消 Maa-Agent 任务",
    "maa_start_copilot": "启动 Maa-Agent Copilot",
}
NOT_APPROVED = {"denied", "expired", "cancelled"}


def trace_entry(round_number: int, name: str, ok: bool, approval: str = "not_required") -> dict[str, Any]:
    if name in {"get_progress_overview", "list_chapters", "get_current_chapter_stages", "maa_agent_status", "maa_poll_run"}:
        scope = "readonly"
    elif name == "maa_cancel_run":
        scope = "safety_stop"
    elif name == "maa_start_copilot":
        scope = "control"
    else:
        scope = "rejected"
    return {"round": int(round_number), "name": str(name)[:64], "ok": bool(ok), "scope": scope, "approval": str(approval or "not_required")[:24]}


def _line(item: dict[str, Any]) -> str:
    name = str(item.get("name") or "")
    ok = bool(item.get("ok"))
    approval = str(item.get("approval") or "not_required")
    label = TOOL_LABELS.get(name, "未注册工具")
    if name == "maa_start_copilot":
        if approval == "approved":
            kind = "高风险控制 · 已获你本次批准"
            status = "调用成功" if ok else "调用失败"
        elif approval in NOT_APPROVED:
            kind = "高风险控制 · 你未批准"
            status = "未执行"
        elif not ok:
            kind = "高风险控制 · 未执行或未获批准"
            status = "未执行"
        else:
            kind = "高风险控制"
            status = "调用成功"
    elif name == "maa_cancel_run":
        kind = "安全停止请求 · 自动执行"
        status = "请求已受理" if ok else "请求失败"
    elif name in {"maa_agent_status", "maa_poll_run"}:
        kind = "只读 Maa-Agent 查询 · 自动执行"
        status = "成功" if ok else "失败"
    elif name in TOOL_LABELS:
        kind = "只读进度查询 · 自动执行"
        status = "成功" if ok else "失败"
    else:
        kind = "未注册工具 · 已拒绝"
        status = "未执行"
    return f"· [{kind}] {label} — {status}"


def format_tool_activity(trace: list[dict[str, Any]] | None) -> str:
    """Compact trace for the UI; never contains tool arguments or output."""
    items = [item for item in (trace or []) if isinstance(item, dict)]
    if not items:
        return ""
    lines = ["本轮工具活动记录（仅本机会话内存，不含参数与结果）"]
    for item in items[:24]:
        lines.append(_line(item))
    if len(items) > 24:
        lines.append(f"· 另有 {len(items) - 24} 条活动未在此展开")
    lines.append("审批、工具调用与独立停止同时写入本机脱敏审计。")
    return "\n".join(lines)
