"""FastAPI entry point for ipo_valuation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from ipo_valuation import __version__
from ipo_valuation.domain.analysis import CaseValidationError
from ipo_valuation.domain.engine import (
    ConfirmError,
    build_draft,
    confirm_bundle,
    export_json,
    export_markdown,
    make_memo_bundle,
)
from ipo_valuation.domain.model import (
    ModelCallError,
    ModelConfigError,
    ModelOutputError,
    model_config,
    run_model,
)
from ipo_valuation.domain.store import MemoStore

app = FastAPI(title="打新估值", version=__version__)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "打新估值",
            "difference": "一级市场(打新)视角，区别于二级盯盘",
            "model_task": "依据发行材料与核算事实生成有来源的估值风险备忘录",
            "artifact": "发行估值风险备忘录",
            "stage": "B · 运行时模型核心路径与确认保存",
        },
    )


@app.get("/api/sample")
def sample_case() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[2] / "examples" / "ipo-valuation-case.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="sample not found")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/model-status")
def model_status() -> dict[str, str]:
    try:
        config = model_config()
    except ModelConfigError:
        return {"status": "absent"}
    return {"status": "configured", "host": config["base_url"], "model": config["model"]}


@app.post("/api/intake")
def intake(case: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/memo")
def create_memo(case: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    try:
        draft = build_draft(case)
        memo, model_run = run_model(draft)
        return make_memo_bundle(case, memo, model_run)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ModelOutputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/confirm")
def confirm(bundle: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    try:
        return confirm_bundle(bundle, MemoStore())
    except ConfirmError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (CaseValidationError, ModelOutputError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/memos/{memo_id}")
def get_memo(memo_id: str) -> dict[str, Any]:
    record = MemoStore().get(memo_id)
    if not record:
        raise HTTPException(status_code=404, detail="memo not found")
    return record


@app.get("/download/{memo_id}.json")
def download_json(memo_id: str) -> Response:
    record = MemoStore().get(memo_id)
    if not record:
        raise HTTPException(status_code=404, detail="memo not found")
    filename = f"ipo-valuation-{memo_id[:8]}-memo.json"
    return Response(
        content=export_json(record).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/download/{memo_id}.md")
def download_md(memo_id: str) -> Response:
    record = MemoStore().get(memo_id)
    if not record:
        raise HTTPException(status_code=404, detail="memo not found")
    filename = f"ipo-valuation-{memo_id[:8]}-memo.md"
    disposition = (
        f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote('发行估值风险备忘录.md')}"
    )
    return Response(
        content=export_markdown(record).encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": disposition},
    )


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
