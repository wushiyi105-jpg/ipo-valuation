"""FastAPI entry point for ipo_valuation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ipo_valuation import __version__
from ipo_valuation.domain.ai_settings import (
    apply_env,
    clear_key,
    probe_saved,
    save_settings,
    settings_view,
)
from ipo_valuation.domain.analysis import CaseValidationError
from ipo_valuation.domain.engine import (
    ConfirmError,
    build_draft,
    confirm_bundle,
    export_json,
    export_markdown,
    make_memo_bundle,
    run_agent_memo,
)
from ipo_valuation.domain.model import (
    ModelCallError,
    ModelConfigError,
    ModelOutputError,
    model_config,
    run_model,
)
from ipo_valuation.domain.plan import PlanError
from ipo_valuation.domain.render import STANCE_LABELS
from ipo_valuation.domain.store import MemoStore

app = FastAPI(title="打新估值", version=__version__)
PKG = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(PKG / "templates"))
app.mount("/static", StaticFiles(directory=str(PKG / "static")), name="static")

_state: dict[str, bool] = {"env": False}


@app.middleware("http")
async def lazy_settings(request: Request, call_next: Any) -> Any:
    if not _state["env"]:
        _state["env"] = True
        apply_env()
    return await call_next(request)


def page(request: Request, name: str, context: dict[str, Any] | None = None) -> HTMLResponse:
    base = {"request": request, "version": __version__}
    base.update(context or {})
    return templates.TemplateResponse(request=request, name=name, context=base)


@app.get("/", response_class=HTMLResponse)
def landing(request: Request) -> HTMLResponse:
    return page(request, "landing.html", {"title": "打新估值", "active": "home"})


@app.get("/app", response_class=HTMLResponse)
def workbench(request: Request) -> HTMLResponse:
    count = len(MemoStore().list())
    return page(
        request,
        "app_home.html",
        {"title": "工作台", "active": "app", "memo_count": count},
    )


@app.get("/memos", response_class=HTMLResponse)
def memo_list(request: Request) -> HTMLResponse:
    rows = []
    for record in MemoStore().list():
        rows.append(
            {
                "memo_id": record["memo_id"],
                "title": record["title"],
                "issuer": record["hard_facts"]["issuer"]["name"],
                "stance": STANCE_LABELS.get(record["memo"]["stance"], record["memo"]["stance"]),
                "data_as_of": record["data_as_of"],
            }
        )
    return page(request, "memos.html", {"title": "备忘录库", "active": "memos", "records": rows})


@app.get("/memos/{memo_id}", response_class=HTMLResponse)
def memo_detail(request: Request, memo_id: str) -> HTMLResponse:
    record = MemoStore().get(memo_id)
    if not record:
        raise HTTPException(status_code=404, detail="memo not found")
    keys = (
        "offer_price",
        "eps_ttm",
        "offer_pe",
        "peer_median_pe",
        "pe_premium",
        "reference_band",
        "price_vs_band_high",
        "net_proceeds",
        "net_proceeds_to_assets",
        "revenue_growth",
        "profit_growth",
        "cash_conversion",
        "lockup_ratio",
        "use_of_proceeds",
    )
    metrics = [record["hard_facts"]["metrics"][key] for key in keys]
    titles = {risk["risk_id"]: risk["title"] for risk in record["risks"]}
    return page(
        request,
        "memo_detail.html",
        {
            "title": record["title"],
            "active": "memos",
            "record": record,
            "metrics": metrics,
            "risk_titles": titles,
            "stance": STANCE_LABELS.get(record["memo"]["stance"], record["memo"]["stance"]),
        },
    )


@app.get("/assistant", response_class=HTMLResponse)
def assistant(request: Request) -> HTMLResponse:
    return page(request, "assistant.html", {"title": "模型对照", "active": "assistant"})


@app.get("/settings/ai", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    return page(
        request,
        "settings_ai.html",
        {"title": "AI 设置", "active": "settings", "view": settings_view()},
    )


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request) -> HTMLResponse:
    return page(request, "help.html", {"title": "帮助", "active": "help"})


@app.get("/api/sample")
def sample_case() -> dict[str, Any]:
    path = PKG.parent / "examples" / "ipo-valuation-case.json"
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


@app.get("/api/stats")
def stats() -> dict[str, int]:
    records = MemoStore().list()
    confirmed = sum(1 for record in records if record["status"] == "confirmed")
    return {"memos": len(records), "confirmed": confirmed}


@app.post("/api/intake")
def intake(case: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/agent")
def agent(case: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    try:
        return run_agent_memo(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (PlanError, ModelOutputError) as exc:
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
    except (CaseValidationError, ModelOutputError, PlanError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/memos/{memo_id}")
def get_memo(memo_id: str) -> dict[str, Any]:
    record = MemoStore().get(memo_id)
    if not record:
        raise HTTPException(status_code=404, detail="memo not found")
    return record


@app.get("/api/settings")
def read_settings() -> dict[str, Any]:
    return settings_view()


@app.post("/api/settings")
def write_settings(payload: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    try:
        return save_settings(
            str(payload.get("base_url", "")),
            str(payload.get("model", "")),
            payload.get("api_key") if isinstance(payload.get("api_key"), str) else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/settings/probe")
def probe_settings() -> dict[str, Any]:
    try:
        return probe_saved()
    except ModelConfigError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/settings/clear")
def clear_settings() -> dict[str, Any]:
    return clear_key()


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
