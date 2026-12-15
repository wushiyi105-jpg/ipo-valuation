"""Shared synthetic OpenAI-compatible HTTP endpoint for ipo_valuation tests."""

from __future__ import annotations

import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "ipo-valuation-case.json"


def sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def low_risk_case() -> dict[str, Any]:
    """A valid case where only the two mandatory review candidates trigger."""
    case = sample()
    case["offering"].update(
        {
            "offer_price": 30.0,
            "new_shares": 20_000_000,
            "pre_issue_shares": 120_000_000,
            "post_issue_shares": 140_000_000,
            "lockup_shares": 10_000_000,
            "net_proceeds": 500_000_000,
            "use_of_proceeds": [
                {"category": "募投项目", "amount": 300_000_000, "share": 0.60},
                {"category": "补充流动资金", "amount": 200_000_000, "share": 0.40},
            ],
        }
    )
    case["financials"].update(
        {
            "net_profit_ttm": 100_000_000,
            "operating_cash_flow_ttm": 100_000_000,
            "pre_issue_net_assets": 4_000_000_000,
            "revenue_growth": 0.18,
            "net_profit_growth": 0.18,
        }
    )
    case["valuation"].update(
        {
            "industry_pe_low": 40.0,
            "industry_pe_mid": 50.0,
            "industry_pe_high": 60.0,
            "peer_median_pe": 50.0,
        }
    )
    case["user_focus"] = ["verification"]
    return case


def low_risk_output() -> dict[str, Any]:
    return {
        "summary": "本案例未触发估值、盈利质量、锁定或募资用途风险，仅保留来源与假设复核。",
        "stance": "insufficient_evidence",
        "items": [
            {
                "risk_id": "REVIEW_ASSUMPTIONS",
                "priority": 2,
                "severity": "low",
                "judgement": "参考区间依赖可比口径，需要核对样本和时点。",
                "verification_note": "核对可比公司样本、时点和 PE 口径。",
                "action": "补充可比公司清单并复算区间。",
                "source_refs": ["S3"],
                "evidence_refs": [
                    "E:INDUSTRY_PE_RANGE",
                    "E:PEER_MEDIAN_PE",
                    "E:VALUATION_ASSUMPTIONS",
                ],
            },
            {
                "risk_id": "REVIEW_DISCLOSURE",
                "priority": 1,
                "severity": "low",
                "judgement": "发行材料与来源版本仍需完整复核。",
                "verification_note": "核对公告、招股书和来源版本。",
                "action": "补充来源清单与版本日期。",
                "source_refs": ["S1", "S2"],
                "evidence_refs": ["E:SOURCE_REGISTER", "E:OFFER_PRICE"],
            },
        ],
    }


def valid_model_output() -> dict[str, Any]:
    return {
        "summary": (
            "发行价明显高于行业估值区间，盈利质量与现金转化偏弱，"
            "建议暂不参与申购，待补充完整发行材料后再评估。"
        ),
        "stance": "avoid",
        "items": [
            {
                "risk_id": "VAL_PE_PREMIUM",
                "priority": 5,
                "severity": "high",
                "judgement": "发行市盈率明显高于可比公司中位数，估值安全边际不足。",
                "verification_note": "核对可比公司样本、时点和 PE 口径，确认是否包含亏损或极端值。",
                "action": "补充可比公司清单并复算中位数。",
                "source_refs": ["S2", "S3"],
                "evidence_refs": ["E:OFFER_PE", "E:PEER_MEDIAN_PE", "E:PE_PREMIUM"],
            },
            {
                "risk_id": "VAL_PRICE_BAND",
                "priority": 5,
                "severity": "high",
                "judgement": "发行价高于行业市盈率区间上沿对应的参考估值，破发或回撤压力偏高。",
                "verification_note": "核对行业 PE 区间和摊薄 EPS 口径，确认参考区间是否适用。",
                "action": "复核参考估值区间并做敏感性分析。",
                "source_refs": ["S2", "S3"],
                "evidence_refs": ["E:OFFER_PRICE", "E:REFERENCE_BAND", "E:PRICE_VS_BAND_HIGH"],
            },
            {
                "risk_id": "QUALITY_PROFIT_CASH",
                "priority": 4,
                "severity": "high",
                "judgement": (
                    "净利润增速落后收入增速，经营现金流对利润的覆盖偏弱，盈利质量需要折价。"
                ),
                "verification_note": "核对报告期后利润、现金流季节性及营运资本变化。",
                "action": "补充最近期间现金流与应收项目核对。",
                "source_refs": ["S1"],
                "evidence_refs": [
                    "E:REVENUE_GROWTH",
                    "E:PROFIT_GROWTH",
                    "E:PROFIT_GROWTH_GAP",
                    "E:CASH_CONVERSION",
                ],
            },
            {
                "risk_id": "STRUCTURE_LOCKUP",
                "priority": 3,
                "severity": "medium",
                "judgement": "锁定股份占发行后股本较高，解禁节奏可能形成供给压力。",
                "verification_note": "核对各批次锁定期、解禁日期和股东类型。",
                "action": "补充锁定股份明细和解禁时间表。",
                "source_refs": ["S2"],
                "evidence_refs": ["E:LOCKUP_SHARES", "E:LOCKUP_RATIO", "E:NEW_SHARE_RATIO"],
            },
            {
                "risk_id": "PROCEEDS_SCALE",
                "priority": 2,
                "severity": "medium",
                "judgement": "募资净额相对发行前净资产规模较大，资本结构变化需纳入估值判断。",
                "verification_note": "核对募资净额、发行费用和净资产口径，确认摊薄影响。",
                "action": "补充募资净额与净资产勾稽表。",
                "source_refs": ["S1", "S2"],
                "evidence_refs": [
                    "E:NET_PROCEEDS",
                    "E:PRE_ISSUE_NET_ASSETS",
                    "E:NET_PROCEEDS_TO_ASSETS",
                ],
            },
        ],
    }


def fresh_output() -> dict[str, Any]:
    return copy.deepcopy(valid_model_output())


def valid_model_output_b() -> dict[str, Any]:
    base = valid_model_output()
    return {
        "summary": "发行价高于行业估值区间，盈利质量与现金转化偏弱，建议选择性参与并补充核验。",
        "stance": "selective",
        "items": copy.deepcopy(base["items"][:4]),
    }


def fresh_output_b() -> dict[str, Any]:
    return copy.deepcopy(valid_model_output_b())


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        if not self.path.endswith("/chat/completions"):
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        self.server.requests.append(body)  # type: ignore[attr-defined]
        self.server.auth_headers.append(self.headers.get("Authorization", ""))  # type: ignore[attr-defined]
        if self.server.fail_status:  # type: ignore[attr-defined]
            self.send_response(self.server.fail_status)  # type: ignore[attr-defined]
            self.end_headers()
            self.wfile.write(b'{"error":"synthetic failure"}')
            return
        if self.server.responses:  # type: ignore[attr-defined]
            output = self.server.responses.pop(0)  # type: ignore[attr-defined]
        else:
            output = self.server.output  # type: ignore[attr-defined]
        self.server.replies.append(copy.deepcopy(output))  # type: ignore[attr-defined]
        content = json.dumps(output, ensure_ascii=False)
        envelope = {"choices": [{"message": {"content": content}}]}
        payload = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    path = tmp_path / "memos.db"
    monkeypatch.setenv("IPO_VALUATION_DB", str(path))
    return str(path)


@pytest.fixture
def model_server(monkeypatch: pytest.MonkeyPatch) -> Any:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.requests = []  # type: ignore[attr-defined]
    server.auth_headers = []  # type: ignore[attr-defined]
    server.replies = []  # type: ignore[attr-defined]
    server.output = fresh_output()  # type: ignore[attr-defined]
    server.responses = []  # type: ignore[attr-defined]
    server.fail_status = 0  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setenv("LLM_BASE_URL", host)
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_TIMEOUT", "5")
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
