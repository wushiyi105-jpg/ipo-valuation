"""Stage C tests: read-only tools, tool-or-final plan, confirm gates and pages."""

from __future__ import annotations

import copy

import pytest
from conftest import fresh_output, sample
from fastapi.testclient import TestClient

from ipo_valuation.domain.engine import ConfirmError, confirm_bundle, run_agent_memo
from ipo_valuation.domain.model import ModelOutputError, probe_model
from ipo_valuation.domain.plan import PlanError, PlanStepLimitError, run_plan
from ipo_valuation.domain.store import MemoStore
from ipo_valuation.domain.tools import ToolArgumentError, ToolNotFoundError, ToolRegistry
from ipo_valuation.iface.web import app


@pytest.fixture
def case() -> dict:
    return sample()


@pytest.fixture
def draft(case: dict) -> dict:
    from ipo_valuation.domain.engine import build_draft

    return build_draft(case)


@pytest.fixture
def db(tmp_path, monkeypatch) -> str:
    path = tmp_path / "memos.db"
    monkeypatch.setenv("IPO_VALUATION_DB", str(path))
    return str(path)


def test_tool_registry_lists_seven_read_only_tools(draft, case):
    registry = ToolRegistry(draft, case)
    assert len(registry.names) == 7
    profile = registry.call("case_profile", {})
    assert profile["observation"]["case_id"] == draft["case_id"]
    assert profile["observation_sha256"]
    band = registry.call("valuation_band", {})
    assert band["observation"]["band_high"] > band["observation"]["band_low"]


def test_tool_registry_rejects_unknown_and_bad_args(draft, case):
    registry = ToolRegistry(draft, case)
    with pytest.raises(ToolNotFoundError):
        registry.call("drop_table", {})
    with pytest.raises(ToolArgumentError):
        registry.call("metric_lookup", {})
    with pytest.raises(ToolArgumentError):
        registry.call("metric_lookup", {"key": "offer_price", "extra": "x"})
    with pytest.raises(ToolArgumentError):
        registry.call("metric_lookup", {"key": 42})
    with pytest.raises(ToolArgumentError):
        registry.call("risk_detail", {"risk_id": "NOT_TRIGGERED"})
    with pytest.raises(ToolArgumentError):
        registry.call("evidence_lookup", {"ref": "E:NOPE"})
    with pytest.raises(ToolArgumentError):
        registry.call("source_lookup", {"source_id": "S9"})


def test_plan_requires_tool_before_final(draft, case):
    steps = [{"action": "final", "output": fresh_output(), "reason": "直接下结论"}]
    with pytest.raises(PlanError):
        run_plan(draft, case, lambda state, trace: steps.pop(0))


def test_plan_enforces_step_limit(draft, case):
    calls = {"n": 0}

    def decide(state, trace):
        calls["n"] += 1
        return {"action": "tool", "tool": "case_profile", "args": {}, "reason": "再查一次"}

    with pytest.raises(PlanStepLimitError):
        run_plan(draft, case, decide)
    assert calls["n"] == 5


def test_plan_records_failed_tool_then_recovers(draft, case):
    steps = [
        {"action": "tool", "tool": "metric_lookup", "args": {"key": "nope"}, "reason": "查错键"},
        {"action": "tool", "tool": "valuation_band", "args": {}, "reason": "查区间"},
        {"action": "final", "output": fresh_output(), "reason": "依据区间与溢价"},
    ]
    memo, trace = run_plan(draft, case, lambda state, trace: steps.pop(0))
    assert memo["stance"] == "avoid"
    assert [item["ok"] for item in trace] == [False, True, True]
    assert trace[0]["error"].startswith("ToolArgumentError")
    assert trace[1]["observation_sha256"]


def test_plan_rejects_unknown_risk_in_final(draft, case):
    bad = fresh_output()
    bad["items"][0]["risk_id"] = "MADE_UP"
    steps = [
        {
            "action": "tool",
            "tool": "risk_detail",
            "args": {"risk_id": "VAL_PE_PREMIUM"},
            "reason": "查风险",
        },
        {"action": "final", "output": bad, "reason": "结论"},
    ]
    with pytest.raises(PlanError):
        run_plan(draft, case, lambda state, trace: steps.pop(0))


def test_run_agent_memo_bundle_carries_plan_and_capabilities(case, model_server, db):
    steps = [
        {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看发行人与关注点"},
        {"action": "tool", "tool": "valuation_band", "args": {}, "reason": "查发行价与参考区间"},
        {
            "action": "tool",
            "tool": "risk_detail",
            "args": {"risk_id": "QUALITY_PROFIT_CASH"},
            "reason": "查盈利质量规则",
        },
        {"action": "final", "output": fresh_output(), "reason": "依据三步观测写备忘录"},
    ]
    bundle = run_agent_memo(case, lambda state, trace: steps.pop(0))
    assert bundle["stage"] == "agent"
    assert bundle["bundle_version"] == "0.3"
    assert bundle["plan"]["summary"]["step_count"] == 4
    assert bundle["plan"]["summary"]["tool_calls"] == 3
    assert set(bundle["capabilities"]) == {"judgement", "explanation", "generation", "planning"}
    assert bundle["explanation"].startswith("step 1: case_profile ok")
    record = confirm_bundle(copy.deepcopy(bundle), MemoStore())
    assert record["stage"] == "agent"
    assert record["plan"]["summary"]["output_sha256"] == record["model_output_sha256"]
    assert record["capabilities"]["planning"]["step_limit"] == 5


def test_confirm_rejects_tampered_agent_memo(case, model_server, db):
    steps = [
        {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
        {"action": "final", "output": fresh_output(), "reason": "结论"},
    ]
    bundle = run_agent_memo(case, lambda state, trace: steps.pop(0))
    bundle["memo"]["summary"] = bundle["memo"]["summary"] + " 变更"
    with pytest.raises(ConfirmError):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_plan_without_observation(case, model_server, db):
    steps = [
        {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
        {"action": "final", "output": fresh_output(), "reason": "结论"},
    ]
    bundle = run_agent_memo(case, lambda state, trace: steps.pop(0))
    bundle["plan"]["trace"][0]["observation_sha256"] = ""
    with pytest.raises(ConfirmError):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_http_agent_confirm_and_pages(case, model_server, db):
    model_server.responses = [  # type: ignore[attr-defined]
        {"action": "tool", "tool": "offering_terms", "args": {}, "reason": "看发行条款"},
        {"action": "tool", "tool": "valuation_band", "args": {}, "reason": "看参考区间"},
        {"action": "final", "output": fresh_output(), "reason": "依据条款与区间"},
    ]
    client = TestClient(app)
    assert client.get("/healthz").json()["status"] == "ok"
    for path in ("/", "/app", "/memos", "/assistant", "/settings/ai", "/help"):
        assert client.get(path).status_code == 200, path
    assert client.get("/static/app.css").status_code == 200
    response = client.post("/api/agent", json=case)
    assert response.status_code == 200
    bundle = response.json()
    assert bundle["plan"]["summary"]["tool_calls"] == 2
    record = client.post("/api/confirm", json=bundle).json()
    assert record["status"] == "confirmed"
    detail = client.get(f"/memos/{record['memo_id']}")
    assert detail.status_code == 200
    assert "规划轨迹" in detail.text
    assert client.get(f"/download/{record['memo_id']}.json").status_code == 200
    assert client.get(f"/download/{record['memo_id']}.md").status_code == 200


def test_http_agent_rejects_bad_plan(case, model_server, db):
    model_server.responses = [  # type: ignore[attr-defined]
        {"action": "final", "output": fresh_output(), "reason": "不查直接写"},
    ]
    client = TestClient(app)
    response = client.post("/api/agent", json=case)
    assert response.status_code == 422


def test_settings_roundtrip_masks_key(db):
    client = TestClient(app)
    saved = client.post(
        "/api/settings",
        json={"base_url": "http://127.0.0.1:9/v1", "model": "synthetic", "api_key": "sk-test-1234"},
    )
    assert saved.status_code == 200
    assert saved.json()["key_masked"] == "••••1234"
    assert client.post("/api/settings/probe").status_code == 502
    cleared = client.post("/api/settings/clear").json()
    assert cleared["has_key"] is False
    assert cleared["key_masked"] == ""


def test_probe_model_ok(case, model_server):
    model_server.responses = [  # type: ignore[attr-defined]
        {"ok": True},
    ]
    result = probe_model()
    assert result["status"] == "ok"
    assert result["model"] == "synthetic-model"


def test_model_output_error_on_missing_critical(draft, case):
    output = fresh_output()
    output["items"] = [item for item in output["items"] if item["risk_id"] != "VAL_PRICE_BAND"]
    steps = [
        {
            "action": "tool",
            "tool": "risk_detail",
            "args": {"risk_id": "VAL_PRICE_BAND"},
            "reason": "查关键风险",
        },
        {"action": "final", "output": output, "reason": "漏关键"},
    ]
    with pytest.raises(PlanError) as error:
        run_plan(draft, case, lambda state, trace: steps.pop(0))
    assert isinstance(error.value.__cause__, ModelOutputError)
