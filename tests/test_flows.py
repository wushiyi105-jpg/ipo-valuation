"""End-to-end CLI and Web flows for ipo_valuation using a synthetic HTTP model."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest
from conftest import fresh_output, sample
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ipo_valuation.iface.cli import app as cli_app
from ipo_valuation.iface.web import app as web_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "ipo-valuation-case.json"


def test_cli_full_flow(
    model_server: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "memos.db"
    monkeypatch.setenv("IPO_VALUATION_DB", str(db))
    runner = CliRunner()
    facts = tmp_path / "facts.json"
    bundle = tmp_path / "memo.json"
    md = tmp_path / "memo.md"
    assert (
        runner.invoke(
            cli_app,
            ["intake", "--input", str(SAMPLE_PATH), "--out", str(facts)],
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            cli_app,
            ["memo", "--input", str(SAMPLE_PATH), "--out", str(bundle)],
        ).exit_code
        == 0
    )
    confirmed = runner.invoke(cli_app, ["confirm", "--memo", str(bundle)])
    assert confirmed.exit_code == 0, confirmed.output
    match = re.search(r"memo_id=([0-9a-f-]{36})", confirmed.output)
    assert match, confirmed.output
    memo_id = match.group(1)
    assert (
        runner.invoke(
            cli_app,
            ["export", "--memo-id", memo_id, "--format", "md", "--out", str(md)],
        ).exit_code
        == 0
    )
    text = md.read_text(encoding="utf-8")
    assert "发行估值风险备忘录" in text
    assert "模型结论" in text
    shown = runner.invoke(cli_app, ["show", "--memo-id", memo_id])
    assert shown.exit_code == 0
    assert json.loads(shown.output)["status"] == "confirmed"


def test_web_flow_and_evidence_bundle(
    model_server: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "memos.db"
    evidence_path = tmp_path / "synthetic-http-evidence.json"
    monkeypatch.setenv("IPO_VALUATION_DB", str(db))
    client = TestClient(web_app)
    home = client.get("/")
    assert home.status_code == 200
    assert "发行估值风险备忘录" in home.text
    assert "/api/memo" in home.text
    case = sample()
    intake = client.post("/api/intake", json=case)
    assert intake.status_code == 200
    draft = intake.json()
    memo_response = client.post("/api/memo", json=case)
    assert memo_response.status_code == 200
    bundle = memo_response.json()
    assert bundle["status"] == "memo_ready"
    confirmed = client.post("/api/confirm", json=bundle)
    assert confirmed.status_code == 200
    record = confirmed.json()
    assert record["status"] == "confirmed"
    assert client.get(f"/api/memos/{record['memo_id']}").status_code == 200
    json_response = client.get(f"/download/{record['memo_id']}.json")
    md_response = client.get(f"/download/{record['memo_id']}.md")
    assert json_response.status_code == 200
    assert md_response.status_code == 200
    assert "filename*=UTF-8''" in md_response.headers["content-disposition"]
    evidence = {
        "task_id": "next40-04-ipo-valuation-fix-c73cf6c-20261214",
        "artifact_kind": record["artifact_kind"],
        "case_id": record["case_id"],
        "request": model_server.requests[0],  # type: ignore[attr-defined]
        "request_sha256": record["model_run"]["request_sha256"],
        "hard_facts_sha256": record["hard_facts_sha256"],
        "model_output_sha256": record["model_output_sha256"],
        "selected_risk_ids": record["selected_risk_ids"],
        "unselected_risk_ids": record["unselected_risk_ids"],
        "formal_object_id": record["memo_id"],
        "formal_object_status": record["status"],
        "formal_object_sha256": hashlib.sha256(
            json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest(),
        "download_json_sha256": hashlib.sha256(json_response.content).hexdigest(),
        "download_markdown_sha256": hashlib.sha256(md_response.content).hexdigest(),
        "model_run": record["model_run"],
        "risk_count": draft["risk_count"],
        "critical_risk_ids": draft["critical_risk_ids"],
        "sources": record["sources"],
    }
    evidence_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    target = os.getenv("IPO_VALUATION_SYNTHETIC_EVIDENCE", "").strip()
    if target:
        Path(target).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def test_web_model_absent_returns_503(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IPO_VALUATION_DB", str(tmp_path / "memos.db"))
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    response = TestClient(web_app).post("/api/memo", json=sample())
    assert response.status_code == 503
    assert "未配置" in response.json()["detail"] or "required" in response.json()["detail"]


def test_web_invalid_model_output_returns_422(
    model_server: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IPO_VALUATION_DB", str(tmp_path / "memos.db"))
    bad = fresh_output()
    bad["items"][0]["priority"] = 99
    model_server.output = bad  # type: ignore[attr-defined]
    response = TestClient(web_app).post("/api/memo", json=sample())
    assert response.status_code == 422
    assert "priority" in response.json()["detail"]


def test_web_confirm_tampered_bundle_returns_422(
    model_server: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IPO_VALUATION_DB", str(tmp_path / "memos.db"))
    client = TestClient(web_app)
    bundle = client.post("/api/memo", json=sample()).json()
    bundle["memo"]["summary"] = "篡改摘要"
    response = client.post("/api/confirm", json=bundle)
    assert response.status_code == 422
    assert "hash" in response.json()["detail"]
