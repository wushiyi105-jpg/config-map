"""FastAPI + Jinja 页面装配。"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from config_map import __version__
from config_map.adapters.db import (
    ReviewConflict,
    RevisionConflict,
    TaskBudget,
    TaskCancelled,
    TaskConflict,
    init_db,
    store,
)
from config_map.adapters.model_api import OpenAICompatibleClient
from config_map.app import ai_review, review_task
from config_map.app.assistant import generate_draft
from config_map.app.service import DomainError, execute, sanitize_fields
from config_map.domain.engine import pack_artifacts
from config_map.iface.config import PRODUCT
from config_map.iface.settings_store import SettingsError, SettingsStore
from config_map.ports.model_client import ModelClient, ModelError

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = Path(os.getenv("CONFIG_MAP_SETTINGS") or ROOT / "data" / "settings.json")
SLUG = PRODUCT.get("slug") or PRODUCT.get("repo") or "config-map"
settings_store = SettingsStore(SETTINGS_PATH)
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
TEMPLATES.env.globals["p"] = PRODUCT
try:
    _dist_version = __import__("importlib.metadata", fromlist=["version"]).version
    PRODUCT["version"] = _dist_version(PRODUCT.get("slug") or PRODUCT["name"].lower())
except Exception:
    pass
TEMPLATES.env.globals["version"] = __version__
TEMPLATES.env.globals["config_fingerprint"] = lambda: review_task.config_fingerprint(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_destination"] = lambda: review_task.destination_label(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_model"] = lambda: (settings_store.ai_config() or {}).get("model", "")

app = FastAPI(title=PRODUCT["name"])
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
init_db()


def load_settings() -> dict[str, Any]:
    return settings_store.read()


def save_settings(display_name: str, unit: str) -> None:
    settings_store.save_profile(display_name, unit)


def build_model_client(config: dict[str, str]) -> ModelClient:
    return OpenAICompatibleClient(
        config["base_url"],
        config["model"],
        config["api_key"],
        ROOT / "prompts" / f"{SLUG}_extract.md",
    )


def _save_draft(text: str) -> dict[str, Any]:
    config = settings_store.ai_config()
    if config is None:
        raise SettingsError("尚未保存完整的 Base URL、模型名和 Key")
    draft = generate_draft(text, build_model_client(config), PRODUCT["fields"], config["model"])
    draft_id = uuid4().hex[:12]
    store.save("assistant-draft", "draft", draft["fields"], draft, draft_id)
    draft["draft_id"] = draft_id
    return draft


def _form_fields(form: Any) -> dict[str, str]:
    return {name: str(form.get(name, "") or "") for name in ("schema", "envs", "deprecated")}


def _safe_values(fields: dict[str, Any]) -> dict[str, Any]:
    """失败回显时不把环境值带回页面。"""
    shown = dict(fields)
    try:
        shown["envs"] = sanitize_fields({**fields, "schema": fields.get("schema", "")})["envs"]
    except DomainError:
        shown["envs"] = ""
    return shown


def _workspace() -> dict[str, Any] | None:
    return store.get_workspace()


def _index_context(
    request: Request, values: dict[str, Any] | None = None, error: str | None = None, saved: bool = False
) -> dict[str, Any]:
    draft = None
    draft_id = request.query_params.get("draft")
    if draft_id:
        rec = store.get(draft_id)
        if rec and rec["kind"] == "assistant-draft":
            draft = rec
            if values is None:
                values = rec["fields"]
    ws = _workspace()
    if values is None:
        values = ws["fields"] if ws else PRODUCT["sample"]
    return {
        "values": values,
        "records": store.list("config-map", 8),
        "error": error,
        "saved": saved,
        "revision": ws["revision"] if ws else 0,
        "has_draft": bool(ws),
        "draft": draft,
    }


def _render_index(
    request: Request,
    values: dict[str, Any] | None = None,
    error: str | None = None,
    saved: bool = False,
    status_code: int = 200,
):
    return TEMPLATES.TemplateResponse(
        request, "index.html", _index_context(request, values, error, saved), status_code=status_code
    )


async def _submit(request: Request, save_only: bool) -> Any:
    form = await request.form()
    fields = _form_fields(form)
    try:
        base_revision = int(str(form.get("base_revision", "0")))
    except ValueError:
        base_revision = 0
    if save_only:
        try:
            clean = sanitize_fields(fields)
            revision = store.save_workspace(clean, base_revision)
        except RevisionConflict as exc:
            return TEMPLATES.TemplateResponse(
                request,
                "conflict.html",
                {
                    "p": PRODUCT,
                    "current": exc.current,
                    "values": _safe_values(fields),
                },
                status_code=409,
            )
        except DomainError as exc:
            return _render_index(request, _safe_values(fields), str(exc), status_code=400)
        return RedirectResponse(f"/app?saved=1&revision={revision}", status_code=303)
    try:
        data = execute(fields)
        store.save("config-map", data["status"], data["fields"], data["result"], data["id"])
    except DomainError as exc:
        return _render_index(request, _safe_values(fields), str(exc), status_code=400)
    return RedirectResponse(f"/app/records/{data['id']}", status_code=303)


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    sample = execute(PRODUCT["sample"])["result"]
    return TEMPLATES.TemplateResponse(request, "landing.html", {"sample": sample})


@app.get("/app", response_class=HTMLResponse)
def workbench(request: Request, saved: int = 0):
    ws = _workspace()
    values = ws["fields"] if ws else PRODUCT["sample"]
    return _render_index(request, values, saved=bool(saved))


@app.post("/app/run")
async def run_product(request: Request):
    return await _submit(request, save_only=False)


@app.post("/app/draft")
async def save_draft_route(request: Request):
    return await _submit(request, save_only=True)


@app.get("/app/records", response_class=HTMLResponse)
def record_list(request: Request):
    return TEMPLATES.TemplateResponse(request, "list.html", {"records": store.list("config-map", 40)})


def _record_or_404(record_id: str):
    rec = store.get(record_id)
    return rec


def _markdown(rec: dict[str, Any]) -> str:
    lines = [f"# {rec['result']['title']}", "", rec["result"]["summary"], ""]
    for m in rec["result"].get("metrics", []):
        lines.append(f"- **{m['label']}**：{m['value']}")
    for section in rec["result"].get("sections", []):
        lines += ["", f"## {section['heading']}"]
        if section.get("type") == "table":
            lines.append("| " + " | ".join(section["columns"]) + " |")
            lines.append("| " + " | ".join("---" for _ in section["columns"]) + " |")
            for row in section["rows"]:
                lines.append("| " + " | ".join(str(v) for v in row) + " |")
        elif section.get("type") == "list":
            for item in section.get("items", []):
                lines.append(f"- {item}")
        else:
            lines.append(section.get("text", ""))
    return "\n".join(lines) + "\n"


@app.get("/app/records/{record_id}.md", response_class=PlainTextResponse)
def export_md(record_id: str):
    rec = _record_or_404(record_id)
    if rec is None:
        return PlainTextResponse("记录不存在", status_code=404)
    return PlainTextResponse(
        _markdown(rec),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{record_id}.md"'},
    )


@app.get("/app/records/{record_id}.csv", response_class=PlainTextResponse)
def export_csv(record_id: str):
    rec = _record_or_404(record_id)
    if rec is None:
        return PlainTextResponse("记录不存在", status_code=404)
    content = rec["result"].get("artifacts", {}).get("matrix.csv") or rec["result"].get("artifact", {}).get(
        "content", ""
    )
    return PlainTextResponse(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{record_id}.csv"'},
    )


@app.get("/app/records/{record_id}/download/{name}", response_class=Response)
def download_artifact(record_id: str, name: str):
    rec = _record_or_404(record_id)
    if rec is None:
        return PlainTextResponse("记录不存在", status_code=404)
    artifacts = rec["result"].get("artifacts", {})
    if name == "config-pack.zip":
        data = pack_artifacts(artifacts)
        return Response(
            data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{record_id}-config-pack.zip"'},
        )
    if name not in artifacts:
        return PlainTextResponse("产物不存在", status_code=404)
    media = (
        "text/markdown; charset=utf-8"
        if name.endswith(".md")
        else ("application/json; charset=utf-8" if name.endswith(".json") else "text/plain; charset=utf-8")
    )
    return Response(
        artifacts[name], media_type=media, headers={"Content-Disposition": f'attachment; filename="{record_id}-{name}"'}
    )


@app.get("/app/records/{record_id}", response_class=HTMLResponse)
def record_detail(request: Request, record_id: str):
    rec = _record_or_404(record_id)
    if rec is None:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    return TEMPLATES.TemplateResponse(request, "record.html", {"rec": rec})


SENT_SCOPE = {
    "fields": "矩阵状态/标题/摘要、环境与键清单、指标计数、问题类型与建议、整体统计和工具返回",
    "excluded": "模型 Key、设置、原始表单和环境示例值",
}


def _record_token(rec: dict[str, Any]) -> str:
    return str(rec.get("updated_at") or rec.get("created_at") or "")


def _review_entry_context(
    request: Request,
    source: dict[str, Any],
    error: str = "",
    saved: bool = False,
) -> dict[str, Any]:
    config = settings_store.ai_config()
    return {
        "p": PRODUCT,
        "ai": settings_store.ai_view(),
        "source": source,
        "review": None,
        "error": error,
        "saved": saved,
        "destination": review_task.destination_label(config) if config else "",
        "task": store.latest_task(source["id"]),
        "nonce": f"{source['id']}:{_record_token(source)}",
    }


def _persist(state: dict[str, Any], expected: int) -> None:
    store.update_task(state, expected)


def _finalize_existing_review(state: dict[str, Any]) -> dict[str, Any]:
    """结果已落库但任务引用未写时，补写引用，不重新调用模型。"""
    if state.get("status") != "done" or state.get("review_id"):
        return state
    review_id = f"review-{state['task_id']}"
    if store.get_review(review_id) is None:
        return state
    expected = int(state["version"])
    state = dict(state)
    state["review_id"] = review_id
    state["version"] = expected + 1
    state["updated_at"] = review_task.now()
    _persist(state, expected)
    return state


def _drive_task(state: dict[str, Any], source: dict[str, Any], config: dict[str, str]) -> dict[str, Any]:
    """一次请求最多推进 12 步；每步落检查点，失败可恢复。"""
    state = _finalize_existing_review(state)
    if state.get("status") == "done":
        return state
    execution_owner = uuid4().hex
    state["_execution_owner"] = execution_owner
    client = build_model_client(config)
    for _ in range(12):
        if state["status"] != "running":
            break
        if state["source_revision"] != _record_token(source):
            expected = int(state["version"])
            state["version"] = expected + 1
            state["status"] = "stale"
            state["last_error"] = "源记录在任务开始后被修改；请重新发起复核，不要沿用旧结论"
            state["updated_at"] = review_task.now()
            _persist(state, expected)
            break
        try:
            state = store.claim_task(state, owner=execution_owner)
        except TaskBudget:
            state = store.get_task(state["task_id"]) or state
            break
        except TaskCancelled:
            state = store.get_task(state["task_id"]) or state
            break
        state["_preclaimed"] = True
        try:
            expected = int(state["version"])
            state = review_task.advance(state, source, client, config)
        finally:
            state.pop("_preclaimed", None)
        if state["status"] == "done":
            review_id = f"review-{state['task_id']}"
            state["result"]["review_id"] = review_id
            state["review_id"] = store.save_review(state["result"])
            state["updated_at"] = review_task.now()
        _persist(state, expected)
        if state["status"] == "done":
            break
    return state


@app.get("/app/records/{record_id}/review", response_class=HTMLResponse)
def review_entry(request: Request, record_id: str):
    source = _record_or_404(record_id)
    if source is None or source["kind"] != "config-map":
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    return TEMPLATES.TemplateResponse(request, "ai_review.html", _review_entry_context(request, source))


@app.post("/app/records/{record_id}/review/run")
def review_run(request: Request, record_id: str, confirm: str = Form(""), config_fingerprint: str = Form("")):
    source = _record_or_404(record_id)
    if source is None or source["kind"] != "config-map":
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    if confirm != "yes":
        return TEMPLATES.TemplateResponse(
            request,
            "ai_review.html",
            _review_entry_context(request, source, "请先核对发送范围并勾选确认，再发送给模型。"),
            status_code=400,
        )
    config = settings_store.ai_config()
    if config is None or config_fingerprint != review_task.config_fingerprint(config):
        return TEMPLATES.TemplateResponse(
            request,
            "ai_review.html",
            _review_entry_context(request, source, "确认页已过期；请重新打开确认页后再发送。"),
            status_code=409,
        )
    if config is None:
        return TEMPLATES.TemplateResponse(
            request,
            "ai_review.html",
            _review_entry_context(request, source, "尚未保存完整的 Base URL、模型名和 Key，先到模型设置配置。"),
            status_code=400,
        )
    state = review_task.new_task(
        source, config, config["model"], SENT_SCOPE, f"{record_id}:{_record_token(source)}", _record_token(source)
    )
    state, _created = store.create_task(state)
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    if state["status"] == "cancelled":
        return RedirectResponse(f"/app/review-tasks/{state['task_id']}", status_code=303)
    try:
        state = _drive_task(state, source, config)
    except TaskConflict:
        state = store.get_task(state["task_id"]) or state
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    return RedirectResponse(f"/app/review-tasks/{state['task_id']}", status_code=303)


@app.get("/app/review-tasks/{task_id}", response_class=HTMLResponse)
def review_task_page(request: Request, task_id: str):
    state = store.get_task(task_id)
    if state is None:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    state = _finalize_existing_review(state)
    source = store.get(str(state.get("record_id", "")))
    return TEMPLATES.TemplateResponse(
        request,
        "review_task.html",
        {
            "p": PRODUCT,
            "ai": settings_store.ai_view(),
            "task": state,
            "source": source,
            "error": "",
            "destination": state.get("destination", ""),
        },
    )

@app.post("/app/review-tasks/{task_id}/advance")
def review_task_advance(request: Request, task_id: str):
    state = store.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/records", status_code=303)
    config = settings_store.ai_config()
    source = store.get(str(state.get("record_id", "")))
    if config is None or source is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("done", "cancelled", "stale"):
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] == "paused":
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "running"
        state["last_error"] = ""
        state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
        _persist(state, expected)
    try:
        state = _drive_task(state, source, config)
    except TaskConflict:
        pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/cancel")
def review_task_cancel(request: Request, task_id: str):
    state = store.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/records", status_code=303)
    try:
        store.cancel_task(state, int(state["version"]))
    except TaskConflict:
        pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/resume")
def review_task_resume(request: Request, task_id: str):
    state = store.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/records", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if review_task.config_fingerprint(config) != state["config_fingerprint"]:
        return TEMPLATES.TemplateResponse(
            request,
            "review_task.html",
            {
                "p": PRODUCT,
                "ai": settings_store.ai_view(),
                "task": state,
                "source": store.get(str(state.get("record_id", ""))),
                "error": "模型目的地或模型名已改变。请先核对新目的地，再点“确认新目的地并继续”。",
                "destination": state.get("destination", ""),
            },
            status_code=409,
        )
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    _persist(state, expected)
    source = store.get(str(state.get("record_id", "")))
    if source is not None:
        try:
            state = _drive_task(state, source, config)
        except TaskConflict:
            pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/reconfirm")
def review_task_reconfirm(request: Request, task_id: str, config_fingerprint: str = Form("")):
    state = store.get_task(task_id)
    if state is None:
        return RedirectResponse("/app/records", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    state["config_fingerprint"] = review_task.config_fingerprint(config)
    state["destination"] = review_task.destination_label(config)
    state["model_label"] = config["model"]
    if state["status"] != "config_changed":
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开任务页后再确认。", status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    _persist(state, expected)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.get("/app/reviews/{review_id}", response_class=HTMLResponse)
def review_page(
    request: Request, review_id: str, saved: int = 0, conflict: int = 0, memo_title: str = "", memo_body: str = ""
):
    review = store.get_review(review_id)
    if review is None:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    return TEMPLATES.TemplateResponse(
        request,
        "ai_review.html",
        {
            "p": PRODUCT,
            "ai": settings_store.ai_view(),
            "source": None,
            "review": review,
            "error": "",
            "saved": bool(saved),
            "conflict": bool(conflict),
            "current_revision": review["revision"],
            "memo_title": memo_title,
            "memo_body": memo_body,
        },
    )


@app.post("/app/reviews/{review_id}/review/save")
def review_save(
    request: Request,
    review_id: str,
    memo_title: str = Form(""),
    memo_body: str = Form(""),
    expected_revision: int = Form(0),
):
    review = store.get_review(review_id)
    if review is None:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    edited_at = datetime.now(timezone.utc).isoformat()
    try:
        store.update_review(review_id, expected_revision, memo_title, memo_body, edited_at)
    except ReviewConflict as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "ai_review.html",
            {
                "p": PRODUCT,
                "ai": settings_store.ai_view(),
                "source": None,
                "review": store.get_review(review_id),
                "error": "",
                "saved": False,
                "conflict": True,
                "current_revision": exc.current,
                "memo_title": memo_title,
                "memo_body": memo_body,
            },
            status_code=409,
        )
    return RedirectResponse(f"/app/reviews/{review_id}?saved=1", status_code=303)


@app.get("/app/reviews/{review_id}/review.md", response_class=PlainTextResponse)
def review_export(review_id: str):
    review = store.get_review(review_id)
    if review is None:
        return PlainTextResponse("复核记录不存在", status_code=404)
    return PlainTextResponse(
        ai_review.review_markdown(review),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{review_id}.md"'},
    )


@app.get("/app/assistant")
def assistant_page(request: Request):
    return TEMPLATES.TemplateResponse(
        request,
        "assistant.html",
        {"p": PRODUCT, "ai": settings_store.ai_view(), "text": "", "proposal": None, "draft_id": "", "error": ""},
    )


@app.post("/app/assistant")
def assistant_run(request: Request, text: str = Form("")):
    ai = settings_store.ai_view()
    try:
        draft = _save_draft(text)
    except SettingsError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "assistant.html",
            {"p": PRODUCT, "ai": ai, "text": text, "proposal": None, "draft_id": "", "error": str(exc)},
        )
    except ModelError as exc:
        return TEMPLATES.TemplateResponse(
            request,
            "assistant.html",
            {"p": PRODUCT, "ai": ai, "text": text, "proposal": None, "draft_id": "", "error": exc.message},
        )
    return TEMPLATES.TemplateResponse(
        request,
        "assistant.html",
        {"p": PRODUCT, "ai": ai, "text": text, "proposal": draft, "draft_id": draft["draft_id"], "error": ""},
    )


@app.get("/app/me", response_class=HTMLResponse)
def me(request: Request):
    return TEMPLATES.TemplateResponse(request, "me.html", {"settings": load_settings()})


@app.get("/app/settings")
def settings_page(request: Request, saved: int = 0):
    return TEMPLATES.TemplateResponse(
        request,
        "settings.html",
        {"p": PRODUCT, "settings": load_settings(), "ai": settings_store.ai_view(), "saved": bool(saved)},
    )


@app.post("/app/settings")
def save_profile(display_name: str = Form("本机用户"), unit: str = Form("件")):
    save_settings(display_name, unit)
    return RedirectResponse("/app/settings?saved=1", status_code=303)


@app.get("/app/settings/ai")
def ai_settings_page(request: Request, saved: int = 0):
    return TEMPLATES.TemplateResponse(
        request, "settings_ai.html", {"p": PRODUCT, "ai": settings_store.ai_view(), "error": "", "saved": bool(saved)}
    )


@app.post("/app/settings/ai")
def save_ai(base_url: str = Form(""), model: str = Form(""), api_key: str = Form("")):
    settings_store.save_ai(base_url, model, api_key)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/test")
def test_ai(request: Request):
    config = settings_store.ai_config()
    if config is None:
        return TEMPLATES.TemplateResponse(
            request,
            "settings_ai.html",
            {
                "p": PRODUCT,
                "ai": settings_store.ai_view(),
                "error": "先保存 Base URL、模型名和 Key，再测试",
                "saved": False,
            },
        )
    try:
        build_model_client(config).test_connection()
    except (ModelError, SettingsError) as exc:
        message = exc.message if isinstance(exc, ModelError) else str(exc)
        settings_store.mark_test(False, message)
        return TEMPLATES.TemplateResponse(
            request,
            "settings_ai.html",
            {"p": PRODUCT, "ai": settings_store.ai_view(), "error": message, "saved": False},
        )
    settings_store.mark_test(True)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/delete-key")
def delete_ai_key():
    settings_store.delete_key()
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return TEMPLATES.TemplateResponse(request, "help.html", {})


@app.get("/health")
def health():
    return JSONResponse({"status": "ok", "version": __version__, "records": store.count()})


@app.exception_handler(StarletteHTTPException)
async def http_exception(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return TEMPLATES.TemplateResponse(
            request, "not_found.html", {"p": PRODUCT, "path": request.url.path}, status_code=404
        )
    return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code)
