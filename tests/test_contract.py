"""Contract tests for ipo_valuation hard facts and risk candidates."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from conftest import sample
from typer.testing import CliRunner

from ipo_valuation.domain.analysis import (
    CaseValidationError,
    build_draft,
    canonical_payload,
    sha256_value,
)
from ipo_valuation.iface.cli import app as cli_app

ROOT = Path(__file__).resolve().parents[1]


def test_sample_is_synthetic_and_complete() -> None:
    case = sample()
    assert case["case_id"] == "ipo-valuation-synthetic-001"
    assert case["synthetic"] is True
    assert len(case["sources"]) == 4


def test_hard_facts_are_recomputed() -> None:
    draft = build_draft(sample())
    assert draft["status"] == "facts_ready"
    assert draft["risk_count"] == 8
    assert draft["critical_risk_ids"] == [
        "VAL_PE_PREMIUM",
        "VAL_PRICE_BAND",
        "QUALITY_PROFIT_CASH",
    ]
    assert draft["hard_facts"]["metrics"]["offer_pe"]["display"] == "40.00 倍"
    assert draft["hard_facts"]["metrics"]["pe_premium"]["display"] == "42.86%"
    assert draft["hard_facts"]["metrics"]["reference_band"]["display"] == "13.20–21.00 元/股"
    assert draft["hard_facts"]["derived"]["valuation_zone"] == "above_reference_band"


def test_every_risk_evidence_belongs_to_candidate_and_source() -> None:
    draft = build_draft(sample())
    evidence = {item["ref"]: item for item in draft["evidence"]}
    source_ids = {item["id"] for item in draft["hard_facts"]["sources"]}
    assert len(evidence) == draft["evidence_count"]
    for risk in draft["risks"]:
        assert set(risk["source_ids"]).issubset(source_ids)
        assert set(risk["evidence_refs"]).issubset(set(evidence))
        for ref in risk["evidence_refs"]:
            assert evidence[ref]["source_id"] in risk["source_ids"]


def test_duplicate_source_id_rejected() -> None:
    case = sample()
    case["sources"].append(copy.deepcopy(case["sources"][0]))
    with pytest.raises(CaseValidationError, match="duplicate source id"):
        build_draft(case)


def test_post_issue_share_mismatch_rejected() -> None:
    case = sample()
    case["offering"]["post_issue_shares"] += 1
    with pytest.raises(CaseValidationError, match="post_issue_shares"):
        build_draft(case)


def test_use_of_proceeds_share_sum_rejected() -> None:
    case = sample()
    case["offering"]["use_of_proceeds"][0]["share"] = 0.50
    with pytest.raises(CaseValidationError, match="sum to 1"):
        build_draft(case)


def test_industry_pe_order_rejected() -> None:
    case = sample()
    case["valuation"]["industry_pe_low"] = 36.0
    with pytest.raises(CaseValidationError, match="low <= mid <= high"):
        build_draft(case)


def test_unknown_user_focus_rejected() -> None:
    case = sample()
    case["user_focus"] = ["valuation", "magic"]
    with pytest.raises(CaseValidationError, match="unknown user_focus"):
        build_draft(case)


def test_currency_must_be_cny() -> None:
    case = sample()
    case["offering"]["currency"] = "USD"
    with pytest.raises(CaseValidationError, match="currency"):
        build_draft(case)


def test_digest_is_stable() -> None:
    case = sample()
    assert sha256_value(case) == sha256_value(sample())
    assert canonical_payload(case) == canonical_payload(sample())


def test_input_sha_matches_case() -> None:
    draft = build_draft(sample())
    assert draft["input_sha256"] == sha256_value(sample())


def test_cli_intake_writes_facts(tmp_path: Path) -> None:
    out = tmp_path / "facts.json"
    sample_path = ROOT / "examples" / "ipo-valuation-case.json"
    result = CliRunner().invoke(
        cli_app,
        ["intake", "--input", str(sample_path), "--out", str(out)],
    )
    assert result.exit_code == 0, result.output
    assert '"status": "facts_ready"' in out.read_text(encoding="utf-8")
