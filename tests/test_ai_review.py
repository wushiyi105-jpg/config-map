"""AI 配置矩阵复核：上下文隔离、风险下限、工具轨迹与 Web 存取/冲突/导出。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from config_map.adapters.db import store
from config_map.app import ai_review
from config_map.iface import web
from config_map.iface.config import PRODUCT
from config_map.iface.settings_store import SettingsStore


def _fp() -> str:
    from config_map.iface import web
    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})


class FakeReviewModel:
    def __init__(self, severity: str = "low", drop_source: str = "key:ghost.message") -> None:
        self.severity = severity
        self.drop_source = drop_source

    def plan_trace(self, context, history):
        return {"action": "finish", "args": {}, "reason": "摘要已足够"}

    def judge_trace(self, context, history):
        return {
            "severity": self.severity,
            "categories": ["键名环境差异"],
            "rationale": "存在缺必填与重复定义，需要先清理。",
            "citations": [
                {"source": "summary", "label": "矩阵摘要", "value": context["record"]["summary"]},
                {"source": "metric:缺必填", "label": "缺必填", "value": str(context["counts"]["missing_required"])},
                {"source": self.drop_source, "label": "定位不到", "value": "不应保留"},
            ],
            "uncertainties": ["问题清单是否齐全需人工核对"],
        }

    def explain_trace(self, context, history, judgment):
        return {
            "summary": "当前矩阵键名与环境差异情况如下。",
            "points": ["领域层计数已在首条给出。"],
            "citations": [{"source": "tool:1", "label": "工具 1", "value": "上下文摘要"}],
            "uncertainty": "",
        }

    def generate_memo(self, context, history, judgment, explanation):
        return {
            "title": "配置复核备忘录",
            "body": "放行前先补齐缺必填环境的键，并去除重复定义。",
            "citations": [{"source": "summary", "label": "矩阵摘要", "value": context["record"]["summary"]}],
        }

    def test_connection(self) -> None:
        return None


def _record() -> dict:
    manifest = json.dumps(
        {
            "counts": {
                "environments": 3,
                "keys": 6,
                "required": 4,
                "missing_required": 1,
                "missing_environments": 1,
                "deprecated": 1,
                "duplicate": 1,
                "unknown": 1,
                "alias": 1,
                "issues": 4,
            },
            "environments": ["dev", "staging", "prod"],
            "keys": ["DATABASE_URL", "SECRET_KEY", "SMTP_HOST", "SMTP_PORT", "REGION", "FEATURE_X"],
        }
    )
    return {
        "id": "CM-TEST",
        "kind": "config-map",
        "result": {
            "status": "blocked",
            "title": "生产环境矩阵",
            "summary": "1 个环境缺必填，4 项待处理。",
            "metrics": [
                {"label": "环境", "value": "3"},
                {"label": "键", "value": "6"},
                {"label": "缺必填", "value": "1"},
                {"label": "问题", "value": "4"},
            ],
            "sections": [
                {
                    "heading": "待处理",
                    "type": "table",
                    "columns": ["级别", "环境", "键", "类型", "问题", "处理建议"],
                    "rows": [["high", "prod", "REGION", "missing", "prod 缺必填键 REGION", "在 prod 补充 REGION"]],
                }
            ],
            "artifacts": {"manifest.json": manifest},
        },
    }


def test_build_context_separates_public_fields_and_counts():
    context = ai_review.build_context(_record())
    assert context["counts"]["environments"] == 3
    assert context["counts"]["keys"] == 6
    assert context["counts"]["missing_required"] == 1
    assert context["counts"]["duplicate"] == 1
    assert context["limits"]
    assert "api_key" not in str(context).lower()


def test_run_review_floor_severity_and_drops_unresolved_citation():
    result = ai_review.run_review(_record(), FakeReviewModel(severity="low"), "fake-model")
    # 存在缺必填与重复，领域下限至少 high，模型给 low 被抬升。
    assert result["judgment"]["severity"] == "high"
    assert result["severity_label"] == "高风险"
    sources = [c["source"] for c in result["judgment"]["citations"]]
    assert "key:ghost.message" not in sources
    assert any("来源未定位" in item for item in result["judgment"]["uncertainties"])
    assert result["tool_trace"][0]["tool"] == "matrix_context"
    assert result["counts"]["missing_required"] == 1


def _clean_record() -> dict:
    rec = _record()
    rec["id"] = "CM-CLEAN"
    manifest = json.loads(rec["result"]["artifacts"]["manifest.json"])
    manifest["counts"] = {
        "environments": 3,
        "keys": 6,
        "required": 4,
        "missing_required": 0,
        "missing_environments": 0,
        "deprecated": 0,
        "duplicate": 0,
        "unknown": 0,
        "alias": 0,
        "issues": 0,
    }
    rec["result"]["artifacts"]["manifest.json"] = json.dumps(manifest)
    rec["result"]["sections"] = []
    return rec


class FeedbackPlanner(FakeReviewModel):
    """同一份决策逻辑，只依据上一步 observation 选动作。"""

    def __init__(self) -> None:
        super().__init__()
        self.actions: list[str] = []

    def plan_trace(self, context, history):
        last = history[-1]
        issues = int((last.get("result") or {}).get("counts", {}).get("issues", -1))
        if last["tool"] == "matrix_context":
            action = "pending_issues" if issues > 0 else "finish"
        elif last["tool"] == "pending_issues":
            action = "reconcile_basis"
        else:
            action = "finish"
        self.actions.append(action)
        return {"action": action, "args": {}, "reason": "依据上一步结果"}


def test_planner_changes_action_when_observation_changes():
    dirty = FeedbackPlanner()
    ai_review.run_review(_record(), dirty, "fake-model")
    assert dirty.actions[:2] == ["pending_issues", "reconcile_basis"]

    clean = FeedbackPlanner()
    ai_review.run_review(_clean_record(), clean, "fake-model")
    assert clean.actions == ["finish"]


class KeyWalker(FakeReviewModel):
    def plan_trace(self, context, history):
        used = {h.get("args", {}).get("key") for h in history if h["tool"] == "issue_context"}
        for key in context["keys"]:
            if key not in used:
                return {"action": "issue_context", "args": {"key": key}, "reason": "逐个键核对"}
        return {"action": "reconcile_basis", "args": {}, "reason": "收尾"}


def test_tool_trace_never_exceeds_max_steps():
    result = ai_review.run_review(_record(), KeyWalker(), "fake-model")
    assert len(result["tool_trace"]) <= ai_review.MAX_STEPS
    assert [step["step"] for step in result["tool_trace"]] == [1, 2, 3, 4, 5]
    assert result["stop_reason"] == "max_steps"


def test_web_review_save_conflict_recovery_and_md(tmp_path, monkeypatch):
    store_settings = SettingsStore(tmp_path / "settings.json")
    store_settings.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store_settings)
    monkeypatch.setattr(web, "build_model_client", lambda config: FakeReviewModel())
    client = TestClient(web.app)

    created = client.post("/app/run", data=PRODUCT["sample"], follow_redirects=False)
    assert created.status_code == 303
    source_id = store.list("config-map", 40)[0]["id"]

    consent = client.get(f"/app/records/{source_id}/review")
    assert consent.status_code == 200
    assert "复核前确认" in consent.text
    assert "example.com" in consent.text
    assert "fake-model" in consent.text

    started = client.post(
        f"/app/records/{source_id}/review/run",
        data={"confirm": "yes", "config_fingerprint": _fp()},
        follow_redirects=False,
    )
    assert started.status_code == 303
    review_id = started.headers["location"].rsplit("/", 1)[-1]

    page = client.get(f"/app/reviews/{review_id}")
    assert page.status_code == 200
    assert "判断" in page.text
    assert "工具轨迹" in page.text

    saved = client.post(
        f"/app/reviews/{review_id}/review/save",
        data={"memo_title": "配置复核备忘录", "memo_body": "人工复核：先补齐缺必填环境。", "expected_revision": "1"},
        follow_redirects=False,
    )
    assert saved.status_code == 303

    conflict = client.post(
        f"/app/reviews/{review_id}/review/save",
        data={"memo_title": "配置复核备忘录", "memo_body": "旧页面这次编辑不能丢。", "expected_revision": "1"},
    )
    assert conflict.status_code == 409
    assert "旧页面这次编辑不能丢" in conflict.text
    assert "当前内容为准" in conflict.text

    recovered = client.post(
        f"/app/reviews/{review_id}/review/save",
        data={"memo_title": "配置复核备忘录", "memo_body": "旧页面这次编辑不能丢。", "expected_revision": "2"},
        follow_redirects=False,
    )
    assert recovered.status_code == 303

    md = client.get(f"/app/reviews/{review_id}/review.md")
    assert md.status_code == 200
    assert "旧页面这次编辑不能丢" in md.text


class ControlledFeedbackPlanner(FeedbackPlanner):
    """同一份矩阵里按工具计数或错误改选动作，不换记录。"""


def test_same_planner_branches_on_controlled_tool_result(monkeypatch):
    record = _record()
    real = ai_review.execute_tool
    mode = {"value": "dirty"}

    def controlled(name, args, context):
        if name == "matrix_context":
            result = real(name, args, context)
            if mode["value"] == "clean":
                result["counts"] = {**result.get("counts", {}), "issues": 0}
            return result
        if name == "pending_issues":
            if mode["value"] == "error":
                raise ai_review.ReviewError("待处理问题暂时不可读")
            if mode["value"] == "clean":
                return {"issues": [], "count": 0, "summary": "全部环境键名齐套。"}
        return real(name, args, context)

    monkeypatch.setattr(ai_review, "execute_tool", controlled)
    model = ControlledFeedbackPlanner()

    dirty = ai_review.run_review(record, model, "fake-model")
    assert dirty["tool_trace"][0]["result"]["counts"]["issues"] > 0
    assert dirty["tool_trace"][1]["tool"] == "pending_issues"
    assert dirty["tool_trace"][2]["tool"] == "reconcile_basis"

    mode["value"] = "clean"
    model.actions.clear()
    clean = ai_review.run_review(record, model, "fake-model")
    assert clean["tool_trace"][0]["result"]["counts"]["issues"] == 0
    assert clean["tool_trace"][1]["tool"] == "finish"

    mode["value"] = "error"
    model.actions.clear()
    failed = ai_review.run_review(record, model, "fake-model")
    assert failed["tool_trace"][1]["tool"] == "pending_issues"
    assert "不可读" in failed["tool_trace"][1]["error"]
    assert failed["tool_trace"][2]["tool"] == "reconcile_basis"
