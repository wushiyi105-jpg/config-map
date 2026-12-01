"""领域出口：保留 run 与本地助手规则。"""
from __future__ import annotations

from typing import Any

from ._base import DomainError
from .engine import run


def assistant_proposal(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        return {"fields": {}, "notes": ["没有收到说明；请粘贴原始文本或直接手填。"], "source": "本地规则"}
    return {"fields": {"schema": text}, "notes": ["只把原文放进「键名规则（CSV：key, required, aliases, owner）」；环境键名仍需人工确认。", "未配置模型时也能继续手填。"], "source": "本地规则"}


__all__ = ["DomainError", "run", "assistant_proposal"]
