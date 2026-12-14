"""Actual confirmation and fixed-input dual-output evidence for ipo_valuation."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from conftest import fresh_output, fresh_output_b, sample
from fastapi.testclient import TestClient

from ipo_valuation.domain.engine import confirm_bundle, export_json, export_markdown, run_agent_memo
from ipo_valuation.domain.store import MemoStore
from ipo_valuation.iface.web import app


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, content: str) -> dict[str, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    encoded = content.encode("utf-8")
    return {"path": str(path), "sha256": _sha_bytes(encoded), "bytes": str(len(encoded))}


@pytest.fixture
def evidence_dir() -> Path:
    path = Path(os.getenv("IPO_VALUATION_EVIDENCE_DIR", "test-evidence"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _run_with(model_server, output):
    start_request = len(model_server.requests)  # type: ignore[attr-defined]
    start_reply = len(model_server.replies)  # type: ignore[attr-defined]
    model_server.responses = [  # type: ignore[attr-defined]
        {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看发行人与关注点"},
        {"action": "final", "output": output, "reason": "依据可核事实写备忘录"},
    ]
    bundle = run_agent_memo(sample())
    record = confirm_bundle(bundle, MemoStore())
    return bundle, record, {
        "requests": model_server.requests[start_request:],  # type: ignore[attr-defined]
        "replies": model_server.replies[start_reply:],  # type: ignore[attr-defined]
        "auth_headers": model_server.auth_headers[start_request:],  # type: ignore[attr-defined]
    }


def test_same_input_dual_final_artifacts(model_server, db, evidence_dir):
    bundle_a, record_a, exchange_a = _run_with(model_server, fresh_output())
    bundle_b, record_b, exchange_b = _run_with(model_server, fresh_output_b())
    assert record_a["input_sha256"] == record_b["input_sha256"]
    assert record_a["model_output_sha256"] != record_b["model_output_sha256"]
    assert record_a["memo_id"] != record_b["memo_id"]
    assert len(record_a["selected_risk_ids"]) == 5
    assert len(record_b["selected_risk_ids"]) == 4
    assert record_a["model_run"]["decisions"] == 2
    assert record_b["model_run"]["decisions"] == 2

    records = {}
    for label, record, bundle, exchange in (
        ("a", record_a, bundle_a, exchange_a),
        ("b", record_b, bundle_b, exchange_b),
    ):
        records[f"record-{label}.json"] = _write(
            evidence_dir / f"ipo-valuation-record-{label}.json", export_json(record)
        )
        records[f"memo-{label}.md"] = _write(
            evidence_dir / f"ipo-valuation-memo-{label}.md", export_markdown(record)
        )
        records[f"plan-{label}.json"] = _write(
            evidence_dir / f"ipo-valuation-plan-{label}.json",
            json.dumps(bundle["plan"], ensure_ascii=False, indent=2) + "\n",
        )
        records[f"exchange-{label}.json"] = _write(
            evidence_dir / f"ipo-valuation-exchange-{label}.json",
            json.dumps(exchange, ensure_ascii=False, indent=2) + "\n",
        )
    manifest = {
        "task_id": "next40-04-ipo-valuation-fix-c73cf6c-20261214",
        "case_id": record_a["case_id"],
        "input_sha256": record_a["input_sha256"],
        "hard_facts_sha256": record_a["hard_facts_sha256"],
        "record_a": {
            "memo_id": record_a["memo_id"],
            "output_sha256": record_a["model_output_sha256"],
            "selected_count": len(record_a["selected_risk_ids"]),
        },
        "record_b": {
            "memo_id": record_b["memo_id"],
            "output_sha256": record_b["model_output_sha256"],
            "selected_count": len(record_b["selected_risk_ids"]),
        },
        "same_input": record_a["input_sha256"] == record_b["input_sha256"],
        "different_outputs": record_a["model_output_sha256"] != record_b["model_output_sha256"],
        "files": records,
    }
    _write(
        evidence_dir / "ipo-valuation-manifest.json",
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    )


def test_tool_error_recovery_is_archived(evidence_dir, db):
    steps = [
        {"action": "tool", "tool": "metric_lookup", "args": {"key": "nope"}, "reason": "查错指标"},
        {"action": "tool", "tool": "case_profile", "args": {}, "reason": "改查案件概览"},
        {"action": "final", "output": fresh_output(), "reason": "依据可核事实恢复"},
    ]
    bundle = run_agent_memo(sample(), lambda state, trace: steps.pop(0))
    record = confirm_bundle(bundle, MemoStore())
    assert record["status"] == "confirmed"
    assert record["plan"]["trace"][0]["ok"] is False
    assert record["plan"]["trace"][0]["error"].startswith("ToolArgumentError")
    assert record["plan"]["trace"][1]["ok"] is True
    files = {
        "record": _write(evidence_dir / "ipo-valuation-recovery-record.json", export_json(record)),
        "plan": _write(
            evidence_dir / "ipo-valuation-recovery-plan.json",
            json.dumps(bundle["plan"], ensure_ascii=False, indent=2) + "\n",
        ),
        "memo": _write(evidence_dir / "ipo-valuation-recovery-memo.md", export_markdown(record)),
    }
    _write(
        evidence_dir / "ipo-valuation-recovery.json",
        json.dumps(
            {
                "task_id": "next40-04-ipo-valuation-fix-c73cf6c-20261214",
                "case_id": record["case_id"],
                "memo_id": record["memo_id"],
                "input_sha256": record["input_sha256"],
                "error_step": record["plan"]["trace"][0],
                "recovery_step": record["plan"]["trace"][1],
                "files": files,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
    )


def test_settings_page_and_actual_agent_use_same_effective_config(model_server, db):
    client = TestClient(app)
    first = client.get("/settings/ai")
    assert first.status_code == 200
    saved = client.post(
        "/api/settings",
        json={
            "base_url": f"http://127.0.0.1:{model_server.server_port}/v1",  # type: ignore[attr-defined]
            "model": "synthetic-model",
            "api_key": "test-key",
        },
    ).json()
    assert saved["effective_model"] == "synthetic-model"
    model_server.responses = [  # type: ignore[attr-defined]
        {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
        {"action": "final", "output": fresh_output(), "reason": "结论"},
    ]
    response = client.post("/api/agent", json=sample())
    assert response.status_code == 200
    assert model_server.auth_headers[-1] == "Bearer test-key"  # type: ignore[attr-defined]
