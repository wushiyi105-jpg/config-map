"""可恢复的 AI 复核任务。

一次 HTTP 请求只推进一步；每步结束把状态写回库，进程退出或超时都不会丢掉
已完成的工具调用。恢复时从检查点继续，不重跑已完成步骤。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from config_map.app.ai_review import (
    MAX_STEPS,
    PlanDecision,
    ReviewError,
    _parse_explanation,
    _parse_judgment,
    _parse_memo,
    build_context,
    compose_result,
    execute_tool,
)
from config_map.ports.model_client import ModelClient, ModelError

MAX_MODEL_CALLS = 8
TASK_TTL = timedelta(minutes=15)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def config_fingerprint(config: dict[str, str]) -> str:
    """只留目的地与模型的指纹；Key 只参与哈希，不落库。"""
    raw = "|".join(
        [
            config.get("base_url", "").strip(),
            config.get("model", "").strip(),
            hashlib.sha256(config.get("api_key", "").encode("utf-8")).hexdigest(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def destination_label(config: dict[str, str]) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(config.get("base_url", ""))
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    path = parts.path.rstrip("/")
    return f"{parts.scheme}://{host}{path}" if host else "未配置"


def new_task(
    record: dict[str, Any],
    config: dict[str, str],
    model_label: str,
    scope: dict[str, str],
    idempotency_key: str,
    source_version: str = "",
) -> dict[str, Any]:
    key = idempotency_key.strip() or uuid4().hex
    task_id = "T-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:10].upper()
    created = now()
    return {
        "task_id": task_id,
        "record_id": record["id"],
        "source_revision": source_version,
        "status": "running",
        "phase": "plan",
        "step_index": 0,
        "history": [],
        "judgment": None,
        "explanation": None,
        "memo": None,
        "stop_reason": "",
        "last_error": "",
        "model_calls": 0,
        "version": 0,
        "created_at": created,
        "updated_at": created,
        "deadline_at": (datetime.now(timezone.utc) + TASK_TTL).isoformat(),
        "config_fingerprint": config_fingerprint(config),
        "destination": destination_label(config),
        "model_label": model_label,
        "sent_scope": scope,
        "idempotency_key": key,
        "review_id": "",
    }


def _budget_left(state: dict[str, Any]) -> bool:
    if int(state["model_calls"]) >= MAX_MODEL_CALLS:
        state["status"] = "paused"
        state["last_error"] = f"模型调用已达上限 {MAX_MODEL_CALLS} 次；可恢复后继续"
        return False
    if datetime.fromisoformat(str(state["deadline_at"])) <= datetime.now(timezone.utc):
        state["status"] = "paused"
        state["last_error"] = "任务超过 15 分钟预算；可恢复后继续"
        return False
    return True


def advance(
    state: dict[str, Any],
    record: dict[str, Any],
    client: ModelClient,
    config: dict[str, str],
) -> dict[str, Any]:
    """推进一步。调用方负责持久化返回值；异常只记录在 state 里。"""
    if state["status"] != "running":
        return state
    if config_fingerprint(config) != state["config_fingerprint"]:
        state["status"] = "config_changed"
        state["last_error"] = "模型配置在任务开始后发生变化；请重新确认目的地后再继续"
        return state
    if not _budget_left(state):
        return state

    try:
        _step(state, record, client)
    except (ModelError, ReviewError) as exc:
        state["status"] = "paused"
        state["last_error"] = str(exc)
    except Exception as exc:  # 未预期异常也要留检查点，便于恢复
        state["status"] = "paused"
        state["last_error"] = f"未预期错误：{type(exc).__name__}: {exc}"
    state["version"] = int(state.get("version", 0)) + 1
    state["updated_at"] = now()
    return state


def _call(state: dict[str, Any], fn: Any, *args: Any) -> Any:
    if not state.get("_preclaimed"):
        state["model_calls"] = int(state["model_calls"]) + 1
    return fn(*args)


def _step(state: dict[str, Any], record: dict[str, Any], client: ModelClient) -> None:
    context = build_context(record)
    history: list[dict[str, Any]] = state["history"]
    phase = state["phase"]

    if phase == "plan":
        if not history:
            first = execute_tool("matrix_context", {}, context)
            history.append(
                {
                    "step": 1,
                    "tool": "matrix_context",
                    "args": {},
                    "summary": first["quick_summary"],
                    "result": first,
                }
            )
            state["step_index"] = 1
            return
        if len(history) >= MAX_STEPS:
            state["phase"] = "judge"
            state["stop_reason"] = state["stop_reason"] or "max_steps"
            return
        raw = _call(state, client.plan_trace, context, history)
        try:
            decision = PlanDecision.model_validate(raw)
        except Exception:
            state["phase"] = "judge"
            state["stop_reason"] = "invalid_action"
            return
        step_no = len(history) + 1
        if decision.action == "finish":
            history.append(
                {
                    "step": step_no,
                    "tool": "finish",
                    "args": {},
                    "summary": decision.reason or "模型判断资料已足够，结束规划",
                    "result": {},
                }
            )
            state["phase"] = "judge"
            state["stop_reason"] = "finished"
            return
        signature = json.dumps([decision.action, decision.args], ensure_ascii=False, sort_keys=True)
        if any(
            json.dumps([item.get("tool"), item.get("args", {})], ensure_ascii=False, sort_keys=True) == signature
            for item in history
        ):
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": "重复调用同一工具和参数，已停止",
                    "summary": "重复动作，已停止",
                }
            )
            state["phase"] = "judge"
            state["stop_reason"] = "duplicate_action"
            return
        try:
            tool_result = execute_tool(decision.action, decision.args, context)
        except ReviewError as exc:
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": str(exc),
                    "summary": f"工具失败：{exc}",
                }
            )
            state["stop_reason"] = "tool_error"
            return
        history.append(
            {
                "step": step_no,
                "tool": decision.action,
                "args": decision.args,
                "summary": str(tool_result.get("summary") or "工具返回结果"),
                "result": tool_result,
            }
        )
        state["step_index"] = step_no
        if step_no >= MAX_STEPS:
            state["phase"] = "judge"
            state["stop_reason"] = "max_steps"
        return

    if phase == "judge":
        state["judgment"] = _parse_judgment(_call(state, client.judge_trace, context, history), context, history)
        state["phase"] = "explain"
        return

    if phase == "explain":
        assert state["judgment"] is not None
        state["explanation"] = _parse_explanation(
            _call(state, client.explain_trace, context, history, state["judgment"]), context, history
        )
        state["phase"] = "generate"
        return

    if phase == "generate":
        assert state["judgment"] is not None and state["explanation"] is not None
        state["memo"] = _parse_memo(
            _call(state, client.generate_memo, context, history, state["judgment"], state["explanation"]),
            context,
            history,
        )
        state["phase"] = "done"
        state["status"] = "done"
        state["result"] = compose_result(
            context,
            history,
            state["judgment"],
            state["explanation"],
            state["memo"],
            state["stop_reason"] or "finished",
            state["model_label"],
        )
        return

    state["status"] = "done"


def run_to_pause(
    state: dict[str, Any],
    record: dict[str, Any],
    client: ModelClient,
    config: dict[str, str],
    save: Any,
    max_steps: int = 12,
) -> dict[str, Any]:
    """连续推进到完成/暂停；每步 save 一次，供 Web 与测试共用。"""
    for _ in range(max_steps):
        if state["status"] != "running":
            break
        state = advance(state, record, client, config)
        save(state)
    if state["status"] == "running":
        state["last_error"] = "单次请求步数已用完；可继续"
    return state


__all__ = [
    "MAX_MODEL_CALLS",
    "advance",
    "config_fingerprint",
    "destination_label",
    "new_task",
    "run_to_pause",
]
