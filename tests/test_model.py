"""Model guard and confirmation tests for ipo_valuation."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import fresh_output, low_risk_case, low_risk_output, sample

from ipo_valuation.domain.analysis import sha256_value
from ipo_valuation.domain.engine import build_draft, confirm_bundle, make_memo_bundle
from ipo_valuation.domain.model import (
    ModelCallError,
    ModelConfigError,
    ModelOutputError,
    base_request_sha256,
    run_model,
    validate_model_output,
)
from ipo_valuation.domain.store import MemoStore


def draft_for_sample() -> dict:
    return build_draft(sample())


def memo_for_sample() -> dict:
    return validate_model_output(fresh_output(), draft_for_sample())


def run_for(memo: dict) -> dict:
    draft = draft_for_sample()
    return {
        "run_id": "run-synthetic-001",
        "provider": "openai-compatible",
        "model": "synthetic-model",
        "host": "127.0.0.1:1",
        "request_sha256": base_request_sha256(draft, "synthetic-model"),
        "output_sha256": sha256_value(memo),
        "status": "validated",
        "created_at": "2026-12-10T06:00:00+00:00",
    }


def test_valid_output_is_accepted() -> None:
    memo = validate_model_output(fresh_output(), draft_for_sample())
    assert memo["stance"] == "avoid"
    assert len(memo["items"]) == 5


def test_low_risk_case_accepts_all_available_candidates() -> None:
    draft = build_draft(low_risk_case())
    assert draft["risk_count"] == 2
    memo = validate_model_output(low_risk_output(), draft)
    assert [item["risk_id"] for item in memo["items"]] == [
        "REVIEW_ASSUMPTIONS",
        "REVIEW_DISCLOSURE",
    ]


def test_unknown_risk_rejected() -> None:
    output = fresh_output()
    output["items"][0]["risk_id"] = "UNKNOWN"
    with pytest.raises(ModelOutputError, match="unknown or untriggered"):
        validate_model_output(output, draft_for_sample())


def test_duplicate_risk_rejected() -> None:
    output = fresh_output()
    output["items"][1]["risk_id"] = output["items"][0]["risk_id"]
    with pytest.raises(ModelOutputError, match="duplicate risk_id"):
        validate_model_output(output, draft_for_sample())


def test_priority_bool_rejected() -> None:
    output = fresh_output()
    output["items"][0]["priority"] = True
    with pytest.raises(ModelOutputError, match="integer 1-5"):
        validate_model_output(output, draft_for_sample())


def test_priority_order_rejected() -> None:
    output = fresh_output()
    output["items"][0]["priority"] = 1
    with pytest.raises(ModelOutputError, match="priority descending"):
        validate_model_output(output, draft_for_sample())


def test_unknown_evidence_rejected() -> None:
    output = fresh_output()
    output["items"][0]["evidence_refs"].append("E:UNKNOWN")
    with pytest.raises(ModelOutputError, match="outside risk evidence_refs"):
        validate_model_output(output, draft_for_sample())


def test_evidence_source_must_be_cited() -> None:
    output = fresh_output()
    output["items"][0]["source_refs"] = ["S2"]
    with pytest.raises(ModelOutputError, match="not cited"):
        validate_model_output(output, draft_for_sample())


def test_critical_risk_must_be_selected() -> None:
    output = fresh_output()
    output["items"] = [item for item in output["items"] if item["risk_id"] != "VAL_PRICE_BAND"]
    output["items"].append(
        {
            "risk_id": "REVIEW_ASSUMPTIONS",
            "priority": 1,
            "severity": "low",
            "judgement": "参考区间口径需复核。",
            "verification_note": "核对可比样本。",
            "action": "补充可比公司清单。",
            "source_refs": ["S3"],
            "evidence_refs": ["E:INDUSTRY_PE_RANGE", "E:PEER_MEDIAN_PE"],
        }
    )
    with pytest.raises(ModelOutputError, match="critical risks omitted"):
        validate_model_output(output, draft_for_sample())


def test_user_focus_must_be_covered() -> None:
    output = fresh_output()
    output["items"] = [item for item in output["items"] if item["risk_id"] != "STRUCTURE_LOCKUP"]
    output["items"].append(
        {
            "risk_id": "PROCEEDS_USE_DEBT",
            "priority": 1,
            "severity": "low",
            "judgement": "偿债用途需要核对。",
            "verification_note": "核对贷款对象。",
            "action": "补充偿债明细。",
            "source_refs": ["S1", "S2"],
            "evidence_refs": ["E:USE_OF_PROCEEDS", "E:DEBT_REPAYMENT_SHARE", "E:NET_PROCEEDS"],
        }
    )
    with pytest.raises(ModelOutputError, match="user focus not covered"):
        validate_model_output(output, draft_for_sample())


def test_invalid_stance_rejected() -> None:
    output = fresh_output()
    output["stance"] = "buy"
    with pytest.raises(ModelOutputError, match="invalid stance"):
        validate_model_output(output, draft_for_sample())


def test_invented_number_rejected() -> None:
    output = fresh_output()
    output["items"][0]["action"] = "建议在 24.5 元以下观察。"
    with pytest.raises(ModelOutputError, match="not present in hard facts"):
        validate_model_output(output, draft_for_sample())


def test_too_few_items_rejected() -> None:
    output = fresh_output()
    output["items"] = output["items"][:2]
    with pytest.raises(ModelOutputError, match="3-5"):
        validate_model_output(output, draft_for_sample())


def test_runtime_model_call_with_synthetic_http(model_server: object) -> None:
    draft = build_draft(sample())
    memo, model_run = run_model(draft)
    assert memo["stance"] == "avoid"
    assert model_run["status"] == "validated"
    requests = model_server.requests  # type: ignore[attr-defined]
    assert len(requests) == 1
    assert requests[0]["model"] == "synthetic-model"
    assert "hard_facts" in requests[0]["messages"][1]["content"]


def test_http_failure_is_explicit(model_server: object) -> None:
    model_server.fail_status = 500  # type: ignore[attr-defined]
    with pytest.raises(ModelCallError, match="HTTP error"):
        run_model(build_draft(sample()))


def test_missing_config_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(ModelConfigError):
        run_model(build_draft(sample()))


def test_confirm_then_repeat_is_idempotent(tmp_path: Path) -> None:
    memo = memo_for_sample()
    bundle = make_memo_bundle(sample(), memo, run_for(memo))
    store = MemoStore(tmp_path / "memos.db")
    first = confirm_bundle(bundle, store)
    second = confirm_bundle(bundle, store)
    assert first["memo_id"] == second["memo_id"]
    assert first["status"] == "confirmed"
    assert len(first["selected_risk_ids"]) == 5
    with store._connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM memos").fetchone()[0]
    assert count == 1


def test_confirm_rejects_changed_hard_facts(tmp_path: Path) -> None:
    memo = memo_for_sample()
    bundle = make_memo_bundle(sample(), memo, run_for(memo))
    bundle["case"]["offering"]["offer_price"] = 25.0
    with pytest.raises(ValueError, match="input hash mismatch"):
        confirm_bundle(bundle, MemoStore(tmp_path / "memos.db"))


def test_confirm_rejects_changed_memo(tmp_path: Path) -> None:
    memo = memo_for_sample()
    bundle = make_memo_bundle(sample(), memo, run_for(memo))
    bundle["memo"]["summary"] = "篡改后的摘要"
    with pytest.raises(ValueError, match="model output hash mismatch"):
        confirm_bundle(bundle, MemoStore(tmp_path / "memos.db"))
