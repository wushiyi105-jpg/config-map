"""Local OpenAI-compatible test double for Config Map v0.1.4 evidence only.

It is NOT a language model. It exercises the real HTTP adapter, tool planning,
judgment, explanation, memo save and revision-conflict paths without a key.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _review_response(system: str, payload: dict) -> dict | None:
    if "Config Map 复核规划" in system:
        history = payload.get("history") or []
        context = payload.get("context") or {}
        issues = context.get("issues") or []
        tools = [step.get("tool") for step in history]
        if "pending_issues" not in tools and issues:
            action = "pending_issues"
            args: dict[str, object] = {}
        elif "issue_context" not in tools and issues:
            action = "issue_context"
            args = {"key": issues[0]["key"]}
        elif "reconcile_basis" not in tools:
            action = "reconcile_basis"
            args = {}
        else:
            action = "finish"
            args = {}
        return {"action": action, "args": args, "reason": "根据上一步真实返回继续"}

    if "Config Map 复核判断" in system:
        context = payload.get("context") or {}
        counts = context.get("counts") or {}
        if counts.get("missing_required") or counts.get("duplicate"):
            severity = "high"
        elif counts.get("issues"):
            severity = "medium"
        else:
            severity = "none"
        return {
            "severity": severity,
            "categories": ["键名环境差异"],
            "rationale": (
                f"环境 {counts.get('environments', 0)} 个、键 {counts.get('keys', 0)} 个，"
                f"缺必填 {counts.get('missing_required', 0)}、废弃 {counts.get('deprecated', 0)}、"
                f"重复 {counts.get('duplicate', 0)}、未登记 {counts.get('unknown', 0)}、"
                f"旧名 {counts.get('alias', 0)}，共 {counts.get('issues', 0)} 项待处理。"
                + (
                    "存在缺必填或重复项，补齐或去重前不要认为配置矩阵可放行。"
                    if counts.get("missing_required") or counts.get("duplicate")
                    else "必填与重复项已清；仍需核对废弃、旧名和未登记键。"
                )
            ),
            "citations": [
                {"source": "summary", "label": "矩阵摘要", "value": context.get("record", {}).get("summary", "")},
                {"source": "metric:缺必填", "label": "缺必填", "value": str(counts.get("missing_required", 0))},
                {"source": "tool:2", "label": "问题清单工具"},
            ],
            "uncertainties": ["环境示例值真伪不在本次复核范围内"],
        }

    if "Config Map 复核解释" in system:
        context = payload.get("context") or {}
        counts = context.get("counts") or {}
        return {
            "summary": "键名与环境差异由领域层按必填、废弃、旧名、重复和未登记规则计算；待处理项先清完再考虑放行。",
            "points": [
                f"环境 {counts.get('environments', 0)} 个，键 {counts.get('keys', 0)} 个，"
                f"缺必填 {counts.get('missing_required', 0)}、废弃 {counts.get('deprecated', 0)}、"
                f"重复 {counts.get('duplicate', 0)}、未登记 {counts.get('unknown', 0)}、旧名 {counts.get('alias', 0)}。",
                "放行前先补齐缺必填环境、去除重复定义；废弃键删除或换新名，旧名替换为规范键名，未登记键确认后登记或删除。",
            ],
            "citations": [{"source": "summary", "label": "矩阵摘要", "value": context.get("record", {}).get("summary", "")}],
            "uncertainty": "",
        }

    if "Config Map 复核备忘录生成" in system:
        context = payload.get("context") or {}
        counts = context.get("counts") or {}
        return {
            "title": "配置复核备忘录（草稿）",
            "body": (
                f"一、当前矩阵状态：{context.get('record', {}).get('title', '')}，"
                f"环境 {counts.get('environments', 0)} 个、键 {counts.get('keys', 0)} 个。\n"
                "二、放行前必须先处理：补齐缺必填环境的键，去除重复定义；废弃键删除或换新名，旧名替换为规范键名，未登记键确认后登记或删除。\n"
                "三、交接给下一班：发布或部署前逐条核对键名规则、环境差异和导出产物。\n"
                "四、边界：只核对本次公开业务字段，不包含环境示例值核验和私有配置。"
            ),
            "citations": [{"source": "metric:缺必填", "label": "缺必填"}],
        }
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "ConfigMapLocalStub/0.0"
    log_path: Path | None = None

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            messages = payload.get("messages") or []
            system = next((m.get("content", "") for m in messages if m.get("role") == "system"), "")
            user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
        except (json.JSONDecodeError, AttributeError):
            self.send_error(400, "bad json")
            return
        if "只回复 ok" in user:
            content = "ok"
        else:
            try:
                review = _review_response(system, json.loads(user))
            except (json.JSONDecodeError, AttributeError):
                review = None
            content = json.dumps(
                review if review is not None else {"fields": {}, "missing": [], "notes": []},
                ensure_ascii=False,
            )
        body = json.dumps({"choices": [{"message": {"content": content}}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as out:
                out.write(json.dumps({"user": user, "returned": json.loads(content)}, ensure_ascii=False) + "\n")

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--log", default="")
    args = parser.parse_args()
    Handler.log_path = Path(args.log) if args.log else None
    if Handler.log_path:
        Handler.log_path.parent.mkdir(parents=True, exist_ok=True)
        Handler.log_path.write_text("", encoding="utf-8")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
