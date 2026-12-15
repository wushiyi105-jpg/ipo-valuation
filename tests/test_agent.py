"""Stage C tests: read-only tools, tool-or-final plan, confirm gates and pages."""

from __future__ import annotations

import copy
import threading
from http.server import ThreadingHTTPServer

import pytest
from conftest import _Handler, fresh_output, sample
from fastapi.testclient import TestClient

from ipo_valuation.domain.ai_settings import settings_view
from ipo_valuation.domain.analysis import sha256_value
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


def _bundle(case, steps):
    return run_agent_memo(case, lambda state, trace: steps.pop(0))


def test_confirm_rejects_tampered_tool_observation(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["plan"]["trace"][0]["observation"]["case_id"] = "tampered"
    with pytest.raises(ConfirmError, match="observation"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_random_observation_sha(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["plan"]["trace"][0]["observation_sha256"] = "x" * 64
    with pytest.raises(ConfirmError):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_recomputed_hash_for_wrong_observation(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    observation = bundle["plan"]["trace"][0]["observation"]
    observation["case_id"] = "tampered"
    bundle["plan"]["trace"][0]["observation_sha256"] = sha256_value(observation)
    with pytest.raises(ConfirmError, match="replay|observation"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_plan_summary_and_explanation_tamper(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["plan"]["summary"]["step_count"] = 99
    with pytest.raises(ConfirmError, match="summary"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["explanation"] = "伪造的取证轨迹"
    with pytest.raises(ConfirmError, match="explanation"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_actual_six_step_plan(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    tool_step = copy.deepcopy(bundle["plan"]["trace"][0])
    final_step = bundle["plan"]["trace"][1]
    trace = []
    for index in range(1, 6):
        item = copy.deepcopy(tool_step)
        item["step"] = index
        trace.append(item)
    final_step["step"] = 6
    trace.append(final_step)
    bundle["plan"]["trace"] = trace
    with pytest.raises(ConfirmError, match="exceeds"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_stage_downgrade(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["stage"] = "base"
    bundle["bundle_version"] = "0.2"
    with pytest.raises(ConfirmError, match="base bundle"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_final_attribution_change(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["plan"]["trace"][-1]["output"]["stance"] = "selective"
    with pytest.raises(ConfirmError, match="final output"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_confirm_rejects_base_bundle_with_plan(case, db):
    bundle = _bundle(
        case,
        [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "结论"},
        ],
    )
    bundle["stage"] = "base"
    bundle["bundle_version"] = "0.2"
    with pytest.raises(ConfirmError, match="base bundle"):
        confirm_bundle(copy.deepcopy(bundle), MemoStore())


def test_settings_reload_between_a_and_b_and_clear(model_server, db, monkeypatch):
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    second = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    second.requests = []
    second.auth_headers = []
    second.replies = []
    second.output = fresh_output()
    second.responses = []
    second.fail_status = 0
    thread = threading.Thread(target=second.serve_forever, daemon=True)
    thread.start()
    try:
        client = TestClient(app)
        assert client.get("/settings/ai").status_code == 200
        host_a = f"http://127.0.0.1:{model_server.server_port}/v1"
        host_b = f"http://127.0.0.1:{second.server_port}/v1"
        assert client.post(
            "/api/settings",
            json={"base_url": host_a, "model": "model-a", "api_key": "key-a"},
        ).status_code == 200
        model_server.responses = [  # type: ignore[attr-defined]
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "A 结论"},
        ]
        assert client.post("/api/agent", json=sample()).status_code == 200
        assert model_server.requests[-1]["model"] == "model-a"  # type: ignore[attr-defined]
        assert model_server.auth_headers[-1] == "Bearer key-a"  # type: ignore[attr-defined]

        assert client.post(
            "/api/settings",
            json={"base_url": host_b, "model": "model-b", "api_key": "key-b"},
        ).status_code == 200
        second.responses = [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "B 结论"},
        ]
        assert client.post("/api/agent", json=sample()).status_code == 200
        assert second.requests[-1]["model"] == "model-b"
        assert second.auth_headers[-1] == "Bearer key-b"
        assert all(request["model"] != "model-b" for request in model_server.requests)  # type: ignore[attr-defined]

        assert client.post("/api/settings/clear").status_code == 200
        second.responses = [
            {"action": "tool", "tool": "case_profile", "args": {}, "reason": "先看"},
            {"action": "final", "output": fresh_output(), "reason": "清 Key 后结论"},
        ]
        assert client.post("/api/agent", json=sample()).status_code == 200
        assert second.auth_headers[-1] == ""
    finally:
        second.shutdown()
        second.server_close()
        thread.join(timeout=2)


def test_settings_external_env_precedence_is_labeled(model_server, db):
    view = settings_view()
    assert view["effective_base_url"].startswith("http://127.0.0.1:")
    assert view["base_url_source"] == "env"
    assert "LLM_BASE_URL" in view["env_fields"]
    assert view["source"] in {"env", "mixed"}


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


def test_http_agent_transport_failure_returns_502(case, model_server, db):
    model_server.fail_status = 500  # type: ignore[attr-defined]
    response = TestClient(app).post("/api/agent", json=case)
    assert response.status_code == 502
    assert "HTTP error" in response.json()["detail"]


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
