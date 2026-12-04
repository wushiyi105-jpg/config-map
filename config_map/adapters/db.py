"""SQLite 适配器。业务层不导入这里。"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Integer, String, create_engine, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CONFIG_MAP_DB", str(ROOT / "data" / "config-map.db")))


class Base(DeclarativeBase):
    pass


class Record(Base):
    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RevisionConflict(Exception):
    def __init__(self, current: int):
        super().__init__(f"revision {current}")
        self.current = current


class ReviewConflict(Exception):
    """复核备忘录保存时乐观锁冲突；current 为库内当前 revision。"""

    def __init__(self, current: int):
        super().__init__("这份复核记录已被更新；请核对后再保存。")
        self.current = current


class TaskBudget(Exception):
    """模型调用次数或绝对截止时间已用尽。"""


class TaskCancelled(Exception):
    """任务在数据库里已被取消或不再运行。"""


class TaskConflict(Exception):
    """同一任务被并发推进；调用方应重新读取后再继续。"""

    def __init__(self, task_id: str):
        super().__init__(f"任务 {task_id} 已被其他请求推进")
        self.task_id = task_id


DB_PATH.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH}", future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def init_db() -> None:
    """建表并把本地库标到当前 Alembic head。

    v0.1.1 的本地库是 create_all 建出来的，没有 alembic_version；
    直接跑 upgrade 会撞 records already exists。先补齐表，再 stamp head。
    """
    Base.metadata.create_all(engine)
    try:
        from alembic import command
        from alembic.config import Config
    except ImportError:
        return
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{DB_PATH}")
    command.stamp(cfg, "head")


class SqlStore:
    def save(self, kind: str, status: str, fields: dict[str, Any], result: dict[str, Any], record_id: str) -> str:
        with SessionLocal.begin() as db:
            if db.get(Record, record_id) is not None:
                return record_id
            db.add(Record(id=record_id, kind=kind, status=status, fields=fields, result=result))
        return record_id

    def get(self, record_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, record_id)
            if row is None:
                return None
            return {"id": row.id, "kind": row.kind, "status": row.status, "fields": row.fields,
                    "result": row.result, "created_at": row.created_at.isoformat(),
                    "updated_at": row.updated_at.isoformat()}

    def list(self, kind: str, limit: int = 20) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(select(Record).where(Record.kind == kind).order_by(Record.created_at.desc()).limit(limit)).all()
            return [{"id": r.id, "status": r.status, "summary": r.result.get("summary", ""),
                     "created_at": r.created_at.isoformat()} for r in rows]

    def count(self, kind: str = "config-map") -> int:
        with SessionLocal() as db:
            return int(db.scalar(select(func.count()).select_from(Record).where(Record.kind == kind)) or 0)

    def get_workspace(self) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Workspace, "config-map")
            if row is None:
                return None
            return {"revision": row.revision, "fields": row.fields, "updated_at": row.updated_at.isoformat()}

    def save_workspace(self, fields: dict[str, Any], base_revision: int) -> int:
        with SessionLocal.begin() as db:
            row = db.get(Workspace, "config-map")
            if row is None:
                row = Workspace(id="config-map", revision=1, fields=fields, updated_at=datetime.now(timezone.utc))
                db.add(row)
                return 1
            if base_revision != row.revision:
                raise RevisionConflict(row.revision)
            row.fields = fields
            row.revision += 1
            row.updated_at = datetime.now(timezone.utc)
            return row.revision

    # AI 复核台：复核记录持久化（kind=config-review）。
    def save_review(self, result: dict[str, Any]) -> str:
        review_id = result.get("review_id") or f"RV-{uuid4().hex[:8].upper()}"
        result["review_id"] = review_id
        result["revision"] = 1
        fields = {"source_record_id": result.get("source_record_id", "")}
        with SessionLocal.begin() as db:
            if db.get(Record, review_id) is not None:
                return review_id
            db.add(Record(id=review_id, kind="config-review", status="ok", fields=fields, result=result))
        return review_id

    def get_review(self, review_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, review_id)
            if row is None or row.kind != "config-review":
                return None
            result = dict(row.result or {})
            result["revision"] = int(result.get("revision", 1))
            return {
                "id": row.id,
                "fields": row.fields,
                "result": result,
                "revision": result["revision"],
                "created_at": row.created_at.isoformat(),
                "updated_at": row.updated_at.isoformat(),
            }

    def update_review(
        self,
        review_id: str,
        expected_revision: int,
        memo_title: str,
        memo_body: str,
        edited_at: str,
    ) -> dict[str, Any]:
        with SessionLocal.begin() as db:
            row = db.get(Record, review_id)
            if row is None or row.kind != "config-review":
                raise KeyError(f"复核记录 {review_id} 不存在")
            result = dict(row.result or {})
            current = int(result.get("revision", 1))
            if int(expected_revision) != current:
                raise ReviewConflict(current)
            memo = dict(result.get("memo") or {})
            memo["title"] = memo_title[:160]
            memo["body"] = memo_body
            memo["edited_at"] = edited_at
            result["memo"] = memo
            result["revision"] = current + 1
            changed = cast(CursorResult[Any], db.execute(
                update(Record)
                .where(
                    Record.id == review_id,
                    Record.kind == "config-review",
                    Record.result["revision"].as_integer() == current,
                )
                .values(result=result, updated_at=datetime.now(timezone.utc))
            ))
            if changed.rowcount != 1:
                fresh = db.get(Record, review_id)
                latest = int(dict(fresh.result or {}).get("revision", 1)) if fresh is not None else current
                raise ReviewConflict(latest)
            return {"id": review_id, "result": result, "revision": current + 1}

    # AI 复核任务：检查点持久化。任务复用 records 表，kind=config-task。
    def create_task(self, state: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        with SessionLocal.begin() as db:
            row = db.get(Record, state["task_id"])
            if row is not None and row.kind == "config-task":
                return dict(row.result or {}), False
            db.add(
                Record(
                    id=state["task_id"],
                    kind="config-task",
                    status=state["status"],
                    fields={"record_id": state["record_id"], "idempotency_key": state["idempotency_key"]},
                    result=state,
                )
            )
        return state, True

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, task_id)
            if row is None or row.kind != "config-task":
                return None
            return dict(row.result or {})

    def update_task(self, state: dict[str, Any], expected_version: int) -> None:
        execution_owner = str(state.get("_execution_owner") or state.get("lease_owner") or "")
        with SessionLocal.begin() as db:
            row = db.get(Record, state["task_id"])
            latest = dict(row.result or {}) if row is not None else {}
            lease_until = str(latest.get("lease_until") or "")
            lease_owner = str(latest.get("lease_owner") or "")
            if (
                state.get("status") == "running"
                and lease_until > datetime.now(timezone.utc).isoformat()
                and lease_owner
                and lease_owner != execution_owner
            ):
                raise TaskConflict(state["task_id"])
            if state.get("status") != "running":
                state.pop("lease_owner", None)
                state.pop("lease_until", None)
            payload = {key: value for key, value in state.items() if key != "_execution_owner"}
            changed = cast(CursorResult[Any], db.execute(
                update(Record)
                .where(
                    Record.id == state["task_id"],
                    Record.kind == "config-task",
                    Record.result["version"].as_integer() == expected_version,
                )
                .values(result=payload, status=state["status"], updated_at=datetime.now(timezone.utc))
            ))
            if changed.rowcount != 1:
                raise TaskConflict(state["task_id"])

    def claim_task(self, state: dict[str, Any], owner: str = "") -> dict[str, Any]:
        """调用模型前在数据库里抢占一次执行权；失败时不发起模型调用。

        owner 是本次请求独立的执行者令牌，不从数据库快照里的 lease_owner 继承。
        """
        with SessionLocal.begin() as db:
            row = db.get(Record, state["task_id"])
            if row is None or row.kind != "config-task":
                raise TaskCancelled(state["task_id"])
            latest = dict(row.result or {})
            if latest.get("status") != "running":
                raise TaskCancelled(state["task_id"])
            if int(latest.get("version", 0)) != int(state.get("version", 0)):
                raise TaskConflict(state["task_id"])
            if int(latest.get("model_calls", 0)) >= 8:
                latest["status"] = "paused"
                latest["last_error"] = "模型调用已达上限 8 次；可恢复后继续"
                latest["version"] = int(latest["version"]) + 1
                latest["updated_at"] = datetime.now(timezone.utc).isoformat()
                db.execute(update(Record).where(Record.id == state["task_id"]).values(
                    result=latest, status="paused", updated_at=datetime.now(timezone.utc)))
                raise TaskBudget(state["task_id"])
            try:
                deadline = datetime.fromisoformat(str(latest.get("deadline_at", "")))
            except ValueError:
                deadline = datetime.now(timezone.utc)
            if deadline <= datetime.now(timezone.utc):
                latest["status"] = "paused"
                latest["last_error"] = "任务超过 15 分钟预算；可恢复后继续"
                latest["version"] = int(latest["version"]) + 1
                latest["updated_at"] = datetime.now(timezone.utc).isoformat()
                db.execute(update(Record).where(Record.id == state["task_id"]).values(
                    result=latest, status="paused", updated_at=datetime.now(timezone.utc)))
                raise TaskBudget(state["task_id"])
            now_iso = datetime.now(timezone.utc).isoformat()
            active = str(latest.get("lease_until") or "") > now_iso
            current_owner = str(latest.get("lease_owner") or "")
            execution_owner = owner or str(state.get("lease_owner") or "")
            if active and current_owner and current_owner != execution_owner:
                raise TaskConflict(state["task_id"])
            lease_owner = current_owner if active else (execution_owner or uuid4().hex)
            latest["version"] = int(latest["version"]) + 1
            latest["model_calls"] = int(latest.get("model_calls", 0)) + 1
            latest["lease_owner"] = lease_owner
            latest["lease_until"] = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()
            latest["updated_at"] = datetime.now(timezone.utc).isoformat()
            payload = {key: value for key, value in latest.items() if key != "_execution_owner"}
            changed = cast(CursorResult[Any], db.execute(
                update(Record)
                .where(Record.id == state["task_id"], Record.kind == "config-task",
                       Record.result["version"].as_integer() == int(state.get("version", 0)))
                .values(result=payload, status="running", updated_at=datetime.now(timezone.utc))
            ))
            if changed.rowcount != 1:
                raise TaskConflict(state["task_id"])
            latest["_execution_owner"] = lease_owner
            return latest

    def cancel_task(self, state: dict[str, Any], expected_version: int) -> dict[str, Any]:
        state = dict(state)
        state["status"] = "cancelled"
        state["last_error"] = "已取消；不会再有模型调用"
        state["version"] = expected_version + 1
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.update_task(state, expected_version)
        return state

    def latest_task(self, record_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            rows = db.scalars(
                select(Record)
                .where(Record.kind == "config-task")
                .order_by(Record.created_at.desc())
                .limit(50)
            ).all()
            for row in rows:
                state = dict(row.result or {})
                if state.get("record_id") == record_id:
                    return state
            return None


store = SqlStore()
