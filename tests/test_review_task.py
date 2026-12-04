"""任务生命周期：检查点恢复、取消、幂等、并发推进与备忘录原子写。"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from test_ai_review import FakeReviewModel, _record

from config_map.adapters.db import Record, ReviewConflict, SessionLocal, TaskConflict, store
from config_map.app import ai_review, review_task
from config_map.ports.model_client import ModelError

CONFIG = {"base_url": "https://api.example.com/v1", "model": "fake-model", "api_key": "sk-test"}


class FlakyModel(FakeReviewModel):
    """前 N 次规划失败，之后正常完成；记录真实调用次数。"""

    def __init__(self, fail_times: int = 1) -> None:
        super().__init__()
        self.fail_times = fail_times
        self.plan_calls = 0

    def plan_trace(self, context, history):
        self.plan_calls += 1
        if self.plan_calls <= self.fail_times:
            raise ModelError("timeout", "模型请求超时")
        return super().plan_trace(context, history)


class CountingModel(FakeReviewModel):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def plan_trace(self, context, history):
        self.calls += 1
        return super().plan_trace(context, history)

    def judge_trace(self, context, history):
        self.calls += 1
        return super().judge_trace(context, history)

    def explain_trace(self, context, history, judgment):
        self.calls += 1
        return super().explain_trace(context, history, judgment)

    def generate_memo(self, context, history, judgment, explanation):
        self.calls += 1
        return super().generate_memo(context, history, judgment, explanation)


def _source(rid: str) -> dict:
    rec = _record()
    rec["id"] = rid
    store.save("config-map", "ok", {}, rec["result"], rid)
    stored = store.get(rid)
    assert stored is not None
    return stored


def _save(state: dict) -> None:
    store.update_task(state, int(state["version"]) - 1)


def _bump_record(rid: str) -> None:
    with SessionLocal.begin() as db:
        row = db.get(Record, rid)
        assert row is not None
        row.result = {"status": "ok", "title": "已更新", "summary": "记录被改过", "metrics": [], "sections": []}
        row.updated_at = datetime.now(timezone.utc)


def test_failure_midway_resumes_without_replaying_context(monkeypatch):
    record = _source("CM-RESUME")
    executed: list[str] = []
    real_execute = ai_review.execute_tool

    def spy(name, args, context):
        executed.append(name)
        return real_execute(name, args, context)

    monkeypatch.setattr(review_task, "execute_tool", spy)
    model = FlakyModel(fail_times=1)
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "resume-key", review_task.now()
    )
    store.create_task(state)

    state = review_task.run_to_pause(state, record, model, CONFIG, _save)
    assert state["status"] == "paused"
    assert "超时" in state["last_error"]
    assert [h["tool"] for h in state["history"]] == ["matrix_context"]
    assert executed == ["matrix_context"]

    state["status"] = "running"
    state["last_error"] = ""
    state = review_task.run_to_pause(state, record, model, CONFIG, _save)
    assert state["status"] == "done"
    # 恢复后没有重跑首步上下文，只补了 finish。
    assert executed == ["matrix_context"]
    assert [h["tool"] for h in state["history"]] == ["matrix_context", "finish"]
    assert model.plan_calls == 2


def test_cancel_blocks_further_model_calls():
    record = _source("CM-CANCEL")
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "cancel-key", review_task.now()
    )
    store.create_task(state)
    state = review_task.advance(state, record, CountingModel(), CONFIG)
    _save(state)
    assert state["history"]

    cancelled = store.cancel_task(state, int(state["version"]))
    model = CountingModel()
    after = review_task.advance(cancelled, record, model, CONFIG)
    assert after["status"] == "cancelled"
    assert model.calls == 0


def test_idempotency_key_reuses_same_task():
    record = _source("CM-IDEMP")
    first = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "same-key", review_task.now()
    )
    second = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "same-key", review_task.now()
    )
    created, is_new = store.create_task(first)
    assert is_new is True
    again, is_new2 = store.create_task(second)
    assert is_new2 is False
    assert again["task_id"] == created["task_id"]


def test_concurrent_advance_loses_one_writer():
    record = _source("CM-CONC")
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "conc-key", review_task.now()
    )
    store.create_task(state)
    state = review_task.advance(state, record, CountingModel(), CONFIG)
    _save(state)
    expected = int(state["version"])

    def write(mark: str):
        copy = json.loads(json.dumps(state))
        copy["last_error"] = mark
        copy["version"] = expected + 1
        try:
            store.update_task(copy, expected)
            return "ok"
        except TaskConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ["a", "b"]))
    assert sorted(results) == ["conflict", "ok"]


def test_concurrent_memo_save_keeps_single_update():
    record = _source("CM-MEMO")
    review_id = store.save_review({"source_record_id": record["id"], "memo": {"title": "t", "body": "b"}})

    def save(body: str):
        try:
            store.update_review(review_id, 1, "t", body, review_task.now())
            return "ok"
        except ReviewConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ["first", "second"]))
    assert sorted(results) == ["conflict", "ok"]
    latest = store.get_review(review_id)
    assert latest is not None
    assert latest["revision"] == 2
    assert latest["result"]["memo"]["body"] in ("first", "second")


def test_budget_stops_before_extra_calls():
    record = _source("CM-BUDGET")
    model = CountingModel()
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "budget-key", review_task.now()
    )
    store.create_task(state)
    state["model_calls"] = review_task.MAX_MODEL_CALLS
    state = review_task.advance(state, record, model, CONFIG)
    assert state["status"] == "paused"
    assert "上限" in state["last_error"]
    assert model.calls == 0


def test_task_page_shows_destination_and_checkpoint(monkeypatch):
    from fastapi.testclient import TestClient

    from config_map.iface import web

    settings = SimpleNamespace(
        ai_config=lambda: CONFIG,
        ai_view=lambda: {
            "configured": True,
            "base_url": CONFIG["base_url"],
            "model": CONFIG["model"],
            "has_key": True,
            "key_mask": "••••",
            "verified": True,
            "last_test_at": "",
            "last_test_error": "",
        },
    )
    monkeypatch.setattr(web, "settings_store", settings)
    record = _source("CM-PAGE")
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "page-key", review_task.now()
    )
    store.create_task(state)
    state = review_task.advance(state, record, FakeReviewModel(), CONFIG)
    _save(state)
    page = TestClient(web.app).get(f"/app/review-tasks/{state['task_id']}")
    assert page.status_code == 200
    assert "api.example.com" in page.text
    assert "fake-model" in page.text
    assert "matrix_context" in page.text


def test_stale_record_version_stops_web_task(monkeypatch):
    from fastapi.testclient import TestClient

    from config_map.iface import web

    settings = SimpleNamespace(
        ai_config=lambda: CONFIG,
        ai_view=lambda: {
            "configured": True,
            "base_url": CONFIG["base_url"],
            "model": CONFIG["model"],
            "has_key": True,
            "key_mask": "••••",
            "verified": True,
            "last_test_at": "",
            "last_test_error": "",
        },
    )
    monkeypatch.setattr(web, "settings_store", settings)
    monkeypatch.setattr(web, "build_model_client", lambda config: FakeReviewModel())
    client = TestClient(web.app)
    record = _source("CM-STALE")
    state = review_task.new_task(
        record,
        CONFIG,
        "fake-model",
        {"fields": "x", "excluded": "y"},
        f"stale:{record['id']}:{record.get('updated_at', '')}",
        str(record.get("updated_at") or ""),
    )
    store.create_task(state)
    time.sleep(0.01)
    _bump_record(record["id"])
    resp = client.post(f"/app/review-tasks/{state['task_id']}/advance", follow_redirects=False)
    assert resp.status_code == 303
    saved = store.get_task(state["task_id"])
    assert saved is not None
    assert saved["status"] == "stale"


def test_completed_task_without_reference_finalizes_without_model(monkeypatch):
    from config_map.iface import web

    writes: list[tuple[str, int]] = []
    state = {
        "task_id": "T-CRASH",
        "status": "done",
        "version": 3,
        "review_id": "",
        "result": {"review_id": "review-T-CRASH"},
    }
    monkeypatch.setattr(web.store, "get_review", lambda review_id: {"id": review_id})
    monkeypatch.setattr(web, "_persist", lambda st, expected: writes.append((st["task_id"], expected)))
    fixed = web._finalize_existing_review(state)
    assert fixed["review_id"] == "review-T-CRASH"
    assert writes == [("T-CRASH", 3)]
    assert state["review_id"] == ""


def test_active_lease_blocks_second_worker_and_expired_lease_can_be_taken_over():
    record = _source("CM-LEASE")
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "lease-key", review_task.now()
    )
    store.create_task(state)
    first = store.claim_task(dict(state), owner="worker-a")
    assert first["lease_owner"] == "worker-a"
    assert first["model_calls"] == 1

    fresh = store.get_task(state["task_id"])
    assert fresh is not None
    model = CountingModel()
    with pytest.raises(TaskConflict):
        store.claim_task(fresh, owner="worker-b")
    assert model.calls == 0
    # 不传 owner 时也不能从数据库快照继承 A 的 lease_owner。
    with pytest.raises(TaskConflict):
        store.claim_task(dict(fresh))

    with SessionLocal.begin() as db:
        row = db.get(Record, state["task_id"])
        assert row is not None
        stale = dict(row.result or {})
        stale["lease_until"] = "2000-01-01T00:00:00+00:00"
        row.result = stale

    taken = store.claim_task(store.get_task(state["task_id"]), owner="worker-b")
    assert taken["lease_owner"] == "worker-b"
    assert taken["model_calls"] == 2

    writeback = dict(taken)
    writeback["lease_owner"] = "worker-a"
    writeback["_execution_owner"] = "worker-a"
    with pytest.raises(TaskConflict):
        store.update_task(writeback, int(taken["version"]))


def test_failed_model_releases_lease_and_cancel_blocks_claim():
    record = _source("CM-LEASE-FAIL")
    state = review_task.new_task(
        record, CONFIG, "fake-model", {"fields": "x", "excluded": "y"}, "lease-fail-key", review_task.now()
    )
    store.create_task(state)
    claimed = store.claim_task(dict(state), owner="worker-a")
    paused = dict(claimed)
    paused["status"] = "paused"
    paused["last_error"] = "模型请求超时"
    paused["version"] = int(claimed["version"]) + 1
    store.update_task(paused, int(claimed["version"]))
    latest = store.get_task(state["task_id"])
    assert latest is not None and latest["status"] == "paused"
    assert not latest.get("lease_owner")
    assert not latest.get("lease_until")
    with pytest.raises(Exception) as exc:
        store.claim_task(dict(latest), owner="worker-b")
    assert exc.type.__name__ == "TaskCancelled"

    cancelled = store.cancel_task(dict(latest), int(latest["version"]))
    assert cancelled["status"] == "cancelled"
    with pytest.raises(Exception) as exc:
        store.claim_task(dict(cancelled), owner="worker-b")
    assert exc.type.__name__ == "TaskCancelled"
