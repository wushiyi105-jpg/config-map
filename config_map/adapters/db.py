"""SQLite 适配器。业务层不导入这里。"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Integer, String, create_engine, func, select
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
            db.add(Record(id=record_id, kind=kind, status=status, fields=fields, result=result))
        return record_id

    def get(self, record_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, record_id)
            if row is None:
                return None
            return {"id": row.id, "kind": row.kind, "status": row.status, "fields": row.fields,
                    "result": row.result, "created_at": row.created_at.isoformat()}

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
            row.result = result
            row.updated_at = datetime.now(timezone.utc)
            return {"id": row.id, "result": result, "revision": result["revision"]}


store = SqlStore()
