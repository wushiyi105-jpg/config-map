"""应用用例：执行一次配置矩阵并保存。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from config_map.domain.reconcile import DomainError, run


def execute(fields: dict[str, Any]) -> dict[str, Any]:
    """执行一次业务任务，返回可直接持久化的结果。"""
    result = run(fields)
    stored_fields = result.pop("fields_sanitized", dict(fields))
    return {
        "id": uuid4().hex[:12],
        "kind": "config-map",
        "status": result.get("status", "ok"),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "fields": stored_fields,
        "result": result,
        "summary": result.get("summary", ""),
    }


def sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """只留下键名；用于保存草稿，避免把环境值写进数据库。"""
    result = run(fields)
    return result["fields_sanitized"]


__all__ = ["execute", "sanitize_fields", "DomainError"]
