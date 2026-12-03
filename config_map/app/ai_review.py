"""AI 配置矩阵复核：判断、解释、复核备忘录，以及读取工具结果的有限规划。

模型只读应用层整理过的键名规则、环境键名、问题清单和工具返回。模型 Key、
设置和原始表单不进模型；能否放行由领域规则按缺必填、重复、废弃、旧名和
未登记键判定，工具不接受任意键名、文件路径、SQL 或网络地址。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from config_map.ports.model_client import ModelClient, ModelError

MAX_STEPS = 5
MAX_TEXT = 6000
LIMITS = (
    "只核对本次矩阵内已登记的键名、环境差异和处理建议；"
    "不读取或保存环境示例值，也不替未登记的键补造登记记录。"
)
ALLOWED_TOOLS = {
    "matrix_context": "读取矩阵状态、摘要、指标、计数、环境与键清单；无参数。",
    "pending_issues": "读取待处理问题清单及级别、环境、键、类型和建议；无参数。",
    "issue_context": "读取一个键的问题记录与关联矩阵行；参数只能是本矩阵内的键名。",
    "reconcile_basis": "按领域规则汇总放行前置条件、问题分布和可放行条件；无参数。",
}

HIGH_TYPES = {"missing", "duplicate"}


class ReviewError(ValueError):
    """用户可读的复核失败；页面保留原记录并给重试/手工处理入口。"""


class Citation(BaseModel):
    source: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=160)
    value: str = Field(default="", max_length=240)


class Judgment(BaseModel):
    severity: Literal["none", "low", "medium", "high"]
    categories: list[str] = Field(default_factory=list, max_length=8)
    rationale: str = Field(min_length=1, max_length=2000)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainties: list[str] = Field(default_factory=list, max_length=8)


class Explanation(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    points: list[str] = Field(default_factory=list, max_length=8)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainty: str = Field(default="", max_length=600)


class Memo(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    citations: list[Citation] = Field(default_factory=list, max_length=12)


class PlanDecision(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=600)


def _text(value: Any, limit: int = 240) -> str:
    return str(value if value is not None else "")[:limit]


def _parse_issues(sections: list[dict[str, Any]]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for section in sections or []:
        if section.get("heading") != "待处理" or section.get("type") != "table":
            continue
        for row in section.get("rows", []):
            if len(row) < 6:
                continue
            issues.append(
                {
                    "severity": _text(row[0], 20),
                    "env": _text(row[1], 40),
                    "key": _text(row[2], 60),
                    "type": _text(row[3], 40),
                    "message": _text(row[4], 300),
                    "action": _text(row[5], 300),
                }
            )
    return issues


def _parse_manifest(result: dict[str, Any]) -> dict[str, Any]:
    artifacts = result.get("artifacts") or {}
    raw = artifacts.get("manifest.json")
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def build_context(record: dict[str, Any]) -> dict[str, Any]:
    """只发送复核所需的公开业务字段；模型 Key、设置和原始表单不进模型。"""
    result = record.get("result") or {}
    manifest = _parse_manifest(result)
    counts = manifest.get("counts") or {}
    issues = _parse_issues(result.get("sections") or [])
    metrics = result.get("metrics") or []
    return {
        "record": {
            "id": _text(record.get("id"), 24),
            "status": _text(result.get("status"), 20),
            "title": _text(result.get("title"), 120),
            "summary": _text(result.get("summary"), 300),
        },
        "metrics": metrics,
        "counts": {
            "environments": int(counts.get("environments", 0) or 0),
            "keys": int(counts.get("keys", 0) or 0),
            "required": int(counts.get("required", 0) or 0),
            "missing_required": int(counts.get("missing_required", 0) or 0),
            "missing_environments": int(counts.get("missing_environments", 0) or 0),
            "deprecated": int(counts.get("deprecated", 0) or 0),
            "duplicate": int(counts.get("duplicate", 0) or 0),
            "unknown": int(counts.get("unknown", 0) or 0),
            "alias": int(counts.get("alias", 0) or 0),
            "issues": int(counts.get("issues", len(issues)) or 0),
        },
        "environments": list(manifest.get("environments") or []),
        "keys": list(manifest.get("keys") or []),
        "issues": issues,
        "allowed_tools": ALLOWED_TOOLS,
        "limits": LIMITS,
    }


def _tool_matrix_context(context: dict[str, Any]) -> dict[str, Any]:
    record = context["record"]
    counts = context["counts"]
    return {
        "record": record,
        "counts": counts,
        "metrics": context["metrics"],
        "quick_summary": (
            f"矩阵状态 {record['status']}；{counts['environments']} 个环境、{counts['keys']} 个键，"
            f"缺必填 {counts['missing_required']}、废弃 {counts['deprecated']}、重复 {counts['duplicate']}、"
            f"未登记 {counts['unknown']}、旧名 {counts['alias']}，共 {counts['issues']} 项待处理。"
        ),
    }


def _tool_pending_issues(context: dict[str, Any]) -> dict[str, Any]:
    issues = context["issues"]
    return {
        "issues": issues,
        "count": len(issues),
        "summary": f"{len(issues)} 项待处理。" if issues else "全部环境键名齐套。",
    }


def _tool_issue_context(context: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    if set(args) - {"key"}:
        raise ReviewError("issue_context 只接受 key 参数")
    key = _text(args.get("key"), 60).strip()
    if not key:
        raise ReviewError("issue_context 需要本矩阵内的键名")
    if key not in context["keys"] and not any(item["key"] == key for item in context["issues"]):
        raise ReviewError("该键不在本次矩阵中，不能读取任意键")
    related = [item for item in context["issues"] if item["key"] == key]
    return {
        "key": key,
        "issues": related,
        "summary": f"键 {key} 关联 {len(related)} 条问题记录。" if related else f"键 {key} 未发现问题记录。",
    }


def _tool_reconcile_basis(context: dict[str, Any]) -> dict[str, Any]:
    counts = context["counts"]
    actions: list[str] = []
    if counts["missing_required"]:
        actions.append("存在环境缺必填键：先在对应环境补齐必填键，再考虑放行。")
    if counts["duplicate"]:
        actions.append("存在重复定义：只保留一个同名键，删除其余重复行。")
    if counts["deprecated"]:
        actions.append("存在废弃键：删除或按新键名替换后重新运行。")
    if counts["alias"]:
        actions.append("存在旧名：替换为规范键名并更新部署配置。")
    if counts["unknown"]:
        actions.append("存在未登记键：确认是否应登记到键名规则，不再使用则删除。")
    can_release = counts["missing_required"] == 0 and counts["duplicate"] == 0
    return {
        "can_release": can_release,
        "missing_required": counts["missing_required"],
        "duplicate": counts["duplicate"],
        "issues": counts["issues"],
        "actions": actions,
        "limits": LIMITS,
        "summary": (
            "存在缺必填或重复项，不能认为配置矩阵可放行。"
            if not can_release
            else "必填与重复项已清；仍需核对废弃、旧名和未登记键。"
        ),
        "note": "能否放行由领域规则按缺必填和重复项计算；模型只解释和起草建议。",
    }


def execute_tool(name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    if name not in ALLOWED_TOOLS:
        raise ReviewError(f"未登记的工具：{name}")
    if not isinstance(args, dict):
        raise ReviewError("工具参数必须是对象")
    if name != "issue_context" and args:
        raise ReviewError(f"{name} 不接受参数")
    if name == "matrix_context":
        return _tool_matrix_context(context)
    if name == "pending_issues":
        return _tool_pending_issues(context)
    if name == "issue_context":
        return _tool_issue_context(context, args)
    if name == "reconcile_basis":
        return _tool_reconcile_basis(context)
    raise ReviewError(f"未登记的工具：{name}")


def _resolve_source(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    source: str,
) -> tuple[str, str] | None:
    source = source.strip()
    if source == "summary":
        return "矩阵摘要", context["record"]["summary"]
    if source.startswith("metric:"):
        label = source.split(":", 1)[1]
        metric = next((item for item in context["metrics"] if item["label"] == label), None)
        if metric is None:
            return None
        return f"指标 · {label}", metric["value"]
    if source.startswith("key:"):
        rest = source.split(":", 1)[1]
        if "." not in rest:
            return None
        key, field = rest.split(".", 1)
        issue = next((item for item in context["issues"] if item["key"] == key), None)
        if issue is None or field not in issue:
            return None
        return f"键 {key} · {field}", str(issue[field])
    if source.startswith("tool:"):
        try:
            step_no = int(source.split(":", 1)[1])
        except ValueError:
            return None
        step = next((item for item in history if int(item.get("step", 0)) == step_no), None)
        if step is None or step.get("error"):
            return None
        return f"工具 {step['tool']} 第 {step_no} 步", str(step.get("summary") or "")[:200]
    return None


def _normalize_citations(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    raw: list[Citation],
) -> tuple[list[dict[str, str]], list[str]]:
    citations: list[dict[str, str]] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for citation in raw:
        source = citation.source.strip()
        if not source or source in seen:
            continue
        resolved = _resolve_source(context, history, source)
        if resolved is None:
            dropped.append(source)
            continue
        label, value = resolved
        citations.append({"source": source, "label": label, "value": value})
        seen.add(source)
    return citations, dropped


SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _floor_severity(counts: dict[str, Any]) -> str:
    if counts["missing_required"] or counts["duplicate"]:
        return "high"
    if counts["issues"]:
        return "medium"
    return "none"


def _parse_judgment(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        judgment = Judgment.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型判断字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, judgment.citations)
    counts = context["counts"]
    floor = _floor_severity(counts)
    severity: str = judgment.severity
    if counts["issues"]:
        if SEVERITY_RANK[severity] < SEVERITY_RANK[floor]:
            severity = floor
    uncertainties = [str(item)[:400] for item in judgment.uncertainties] + [f"来源未定位：{item}" for item in dropped]
    if counts["issues"] and not any("环境" in item or "键" in item for item in uncertainties):
        uncertainties.append("问题清单是否齐全需人工复核")
    if not any("示例值" in item or "补造" in item for item in uncertainties):
        uncertainties.append(LIMITS)
    return {
        "severity": severity,
        "categories": [str(item)[:60] for item in judgment.categories],
        "rationale": judgment.rationale,
        "citations": citations,
        "uncertainties": uncertainties,
    }


def _parse_explanation(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        explanation = Explanation.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型解释字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, explanation.citations)
    counts = context["counts"]
    fact = (
        f"领域层结果：{counts['environments']} 个环境、{counts['keys']} 个键，"
        f"缺必填 {counts['missing_required']}、废弃 {counts['deprecated']}、重复 {counts['duplicate']}、"
        f"未登记 {counts['unknown']}、旧名 {counts['alias']}，共 {counts['issues']} 项待处理。"
    )
    points = [fact] + [str(item)[:500] for item in explanation.points]
    uncertainty = explanation.uncertainty
    if dropped:
        uncertainty = (uncertainty + "；" if uncertainty else "") + f"来源未定位：{', '.join(dropped)}"
    if not uncertainty:
        uncertainty = LIMITS
    return {
        "summary": explanation.summary,
        "points": points,
        "citations": citations,
        "uncertainty": uncertainty,
    }


def _parse_memo(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        memo = Memo.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型生成字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, memo.citations)
    body = memo.body.strip()
    if not body:
        raise ReviewError("模型没有生成可保存的配置复核备忘录")
    counts = context["counts"]
    pending_notice = ""
    if counts["issues"]:
        pending_notice = (
            f"待核实：尚有 {counts['issues']} 项待处理（缺必填 {counts['missing_required']}、"
            f"废弃 {counts['deprecated']}、重复 {counts['duplicate']}、未登记 {counts['unknown']}、旧名 {counts['alias']}）；"
            "未清前不要认为配置矩阵可放行。"
        )
        if pending_notice not in body:
            body = (body[: MAX_TEXT - len(pending_notice) - 2].rstrip() + "\n\n" + pending_notice).strip()
    boundary = f"复核边界：{LIMITS}"
    if boundary not in body:
        body = (body[: MAX_TEXT - len(boundary) - 2].rstrip() + "\n\n" + boundary).strip()
    return {
        "title": memo.title,
        "body": body,
        "citations": citations,
        "dropped_sources": dropped,
        "pending_notice": pending_notice,
        "saved_at": "",
        "edited_at": "",
    }


def run_review(record: dict[str, Any], client: ModelClient, model_label: str = "") -> dict[str, Any]:
    context = build_context(record)
    first = execute_tool("matrix_context", {}, context)
    history: list[dict[str, Any]] = [
        {
            "step": 1,
            "tool": "matrix_context",
            "args": {},
            "summary": first["quick_summary"],
            "result": first,
        }
    ]
    stop_reason = "step_limit"
    for step_no in range(2, MAX_STEPS + 1):
        try:
            raw = client.plan_trace(context, history)
            decision = PlanDecision.model_validate(raw)
        except ModelError:
            raise
        except ValidationError:
            stop_reason = "invalid_action"
            break
        if decision.action == "finish":
            stop_reason = "finished"
            history.append(
                {
                    "step": step_no,
                    "tool": "finish",
                    "args": {},
                    "summary": decision.reason or "模型判断资料已足够，结束规划",
                    "result": {},
                }
            )
            break
        key = (decision.action, json.dumps(decision.args, ensure_ascii=False, sort_keys=True))
        if any(
            item["tool"] == decision.action
            and json.dumps(item.get("args", {}), ensure_ascii=False, sort_keys=True) == key[1]
            for item in history
        ):
            stop_reason = "duplicate_action"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": "重复调用同一工具和参数，已停止",
                    "summary": "重复动作，已停止",
                }
            )
            break
        try:
            tool_result = execute_tool(decision.action, decision.args, context)
        except ReviewError as exc:
            stop_reason = "tool_error"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": str(exc),
                    "summary": f"工具失败：{exc}",
                }
            )
            continue
        history.append(
            {
                "step": step_no,
                "tool": decision.action,
                "args": decision.args,
                "summary": str(tool_result.get("summary") or "工具返回结果"),
                "result": tool_result,
            }
        )
        stop_reason = "max_steps"
    if stop_reason == "step_limit":
        stop_reason = "max_steps"

    judgment = _parse_judgment(client.judge_trace(context, history), context, history)
    explanation = _parse_explanation(client.explain_trace(context, history, judgment), context, history)
    memo = _parse_memo(client.generate_memo(context, history, judgment, explanation), context, history)
    return compose_result(context, history, judgment, explanation, memo, stop_reason, model_label)


def compose_result(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    judgment: dict[str, Any],
    explanation: dict[str, Any],
    memo: dict[str, Any],
    stop_reason: str,
    model_label: str = "",
) -> dict[str, Any]:
    severity_label = {
        "none": "无风险",
        "low": "低风险",
        "medium": "中风险",
        "high": "高风险",
    }.get(judgment["severity"], judgment["severity"])
    counts = context["counts"]
    return {
        "mode": "config-review",
        "source_record_id": context["record"]["id"],
        "record": context["record"],
        "title": f"配置矩阵复核 · {context['record']['title']}",
        "status": "draft",
        "revision": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_label": model_label,
        "sent_scope": {
            "fields": "矩阵状态/摘要、键名规则、环境键名、指标计数、问题清单和工具返回",
            "excluded": "模型 Key、设置、原始表单和环境示例值",
        },
        "judgment": judgment,
        "explanation": explanation,
        "memo": memo,
        "tool_trace": history,
        "stop_reason": stop_reason,
        "severity_label": severity_label,
        "counts": counts,
        "summary": f"{severity_label} · {judgment['rationale'][:80]}",
    }


def review_markdown(review: dict[str, Any]) -> str:
    result = review.get("result") or {}
    memo = result.get("memo") or {}
    judgment = result.get("judgment") or {}
    explanation = result.get("explanation") or {}
    lines = [
        f"# {memo.get('title', '配置复核备忘录')}",
        "",
        f"- 源记录：{result.get('source_record_id', '')}",
        f"- 判断：{result.get('severity_label', '')}",
        "",
        "## 判断",
        "",
        str(judgment.get("rationale", "")),
        "",
    ]
    for item in judgment.get("uncertainties", []):
        lines.append(f"- 待核实：{item}")
    lines += ["", "### 判断引用", ""]
    for item in judgment.get("citations", []):
        lines.append(f"- `{item['source']}` · {item['label']}：{item['value']}")
    lines += ["", "## 解释", "", str(explanation.get("summary", "")), ""]
    for item in explanation.get("points", []):
        lines.append(f"- {item}")
    if explanation.get("uncertainty"):
        lines += ["", f"待核实：{explanation['uncertainty']}"]
    lines += ["", "## 工具轨迹", "", "| 步 | 工具 | 返回摘要 | 错误 |", "| --- | --- | --- | --- |"]
    for step in result.get("tool_trace", []):
        lines.append(
            f"| {step.get('step', '')} | `{step.get('tool', '')}` | "
            f"{str(step.get('summary', '')).replace('|', '/')} | {str(step.get('error', '') or '').replace('|', '/')} |"
        )
    lines += ["", "## 配置复核备忘录", "", str(memo.get("body", "")), ""]
    if memo.get("edited_at"):
        lines.append(f"最后编辑：{memo['edited_at']}")
    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "ALLOWED_TOOLS",
    "Citation",
    "Explanation",
    "Judgment",
    "Memo",
    "PlanDecision",
    "ReviewError",
    "build_context",
    "execute_tool",
    "review_markdown",
    "run_review",
]
