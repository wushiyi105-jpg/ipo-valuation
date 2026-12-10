"""Deterministic IPO valuation facts, risk candidates and evidence for ipo_valuation."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

ARTIFACT_KIND = "发行估值风险备忘录"
MODEL_TASK = "依据发行材料与核算事实生成有来源的估值风险备忘录"
SCHEMA_VERSION = "ipo_valuation.hard_facts.v1"
FOCUS_KEYS = {"valuation", "break_risk", "quality", "lockup", "proceeds_use", "verification"}
CRITICAL_COVERAGE_MIN = 0.0


class CaseValidationError(ValueError):
    """Input or computed facts do not satisfy the product contract."""


def canonical_payload(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_value(value: Any) -> str:
    return hashlib.sha256(canonical_payload(value).encode("utf-8")).hexdigest()


def load_case(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CaseValidationError(f"JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise CaseValidationError("case root must be a JSON object")
    return data


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CaseValidationError(f"{field} must be a non-empty string")
    return value.strip()


def _number(value: Any, field: str, *, positive: bool = False, allow_zero: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CaseValidationError(f"{field} must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise CaseValidationError(f"{field} must be finite")
    if positive and result <= 0:
        raise CaseValidationError(f"{field} must be > 0")
    if not allow_zero and result == 0:
        raise CaseValidationError(f"{field} must be non-zero")
    return result


def _integer(value: Any, field: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CaseValidationError(f"{field} must be an integer")
    if positive and value <= 0:
        raise CaseValidationError(f"{field} must be > 0")
    return value


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CaseValidationError(f"{field} must be an object")
    return value


def _array(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list) or not value:
        raise CaseValidationError(f"{field} must be a non-empty array")
    return value


def validate_case(case: dict[str, Any]) -> None:
    required = (
        "case_id",
        "title",
        "context",
        "jurisdiction",
        "data_as_of",
        "issuer",
        "offering",
        "financials",
        "valuation",
        "sources",
        "user_focus",
    )
    for field in required:
        if field not in case:
            raise CaseValidationError(f"missing field: {field}")
    for field in ("case_id", "title", "context", "jurisdiction", "data_as_of"):
        _text(case[field], field)

    issuer = _object(case["issuer"], "issuer")
    for field in ("name", "board", "industry"):
        _text(issuer.get(field), f"issuer.{field}")

    offering = _object(case["offering"], "offering")
    if _text(offering.get("currency"), "offering.currency") != "CNY":
        raise CaseValidationError("offering.currency must be CNY")
    offer_price = _number(offering.get("offer_price"), "offering.offer_price", positive=True)
    new_shares = _integer(offering.get("new_shares"), "offering.new_shares", positive=True)
    pre_shares = _integer(
        offering.get("pre_issue_shares"), "offering.pre_issue_shares", positive=True
    )
    post_shares = _integer(
        offering.get("post_issue_shares"), "offering.post_issue_shares", positive=True
    )
    if post_shares != pre_shares + new_shares:
        raise CaseValidationError("post_issue_shares must equal pre_issue_shares + new_shares")
    lockup_shares = _integer(offering.get("lockup_shares"), "offering.lockup_shares")
    if lockup_shares < 0 or lockup_shares > post_shares:
        raise CaseValidationError("offering.lockup_shares must be within 0..post_issue_shares")
    _number(offering.get("net_proceeds"), "offering.net_proceeds", positive=True)
    uses = _array(offering.get("use_of_proceeds"), "offering.use_of_proceeds")
    total_share = 0.0
    for index, item in enumerate(uses):
        item = _object(item, f"offering.use_of_proceeds[{index}]")
        _text(item.get("category"), f"offering.use_of_proceeds[{index}].category")
        _number(item.get("amount"), f"offering.use_of_proceeds[{index}].amount", positive=True)
        share = _number(
            item.get("share"), f"offering.use_of_proceeds[{index}].share", positive=True
        )
        if share > 1:
            raise CaseValidationError(f"offering.use_of_proceeds[{index}].share must be <= 1")
        total_share += share
    if abs(total_share - 1.0) > 0.0001:
        raise CaseValidationError("offering.use_of_proceeds shares must sum to 1")

    financials = _object(case["financials"], "financials")
    _number(financials.get("revenue_ttm"), "financials.revenue_ttm", positive=True)
    _number(financials.get("net_profit_ttm"), "financials.net_profit_ttm", positive=True)
    _number(financials.get("operating_cash_flow_ttm"), "financials.operating_cash_flow_ttm")
    _number(
        financials.get("pre_issue_net_assets"), "financials.pre_issue_net_assets", positive=True
    )
    _number(financials.get("revenue_growth"), "financials.revenue_growth")
    _number(financials.get("net_profit_growth"), "financials.net_profit_growth")

    valuation = _object(case["valuation"], "valuation")
    pe_low = _number(valuation.get("industry_pe_low"), "valuation.industry_pe_low", positive=True)
    pe_mid = _number(valuation.get("industry_pe_mid"), "valuation.industry_pe_mid", positive=True)
    pe_high = _number(
        valuation.get("industry_pe_high"), "valuation.industry_pe_high", positive=True
    )
    if not (pe_low <= pe_mid <= pe_high):
        raise CaseValidationError("valuation industry PE must satisfy low <= mid <= high")
    _number(valuation.get("peer_median_pe"), "valuation.peer_median_pe", positive=True)
    peer_count = _integer(valuation.get("peer_count"), "valuation.peer_count", positive=True)
    if peer_count < 1:
        raise CaseValidationError("valuation.peer_count must be >= 1")
    _text(valuation.get("as_of"), "valuation.as_of")

    sources = _array(case["sources"], "sources")
    seen_ids: set[str] = set()
    for index, source in enumerate(sources):
        source = _object(source, f"sources[{index}]")
        source_id = _text(source.get("id"), f"sources[{index}].id")
        if source_id in seen_ids:
            raise CaseValidationError(f"duplicate source id: {source_id}")
        seen_ids.add(source_id)
        _text(source.get("name"), f"sources[{index}].name")
        _text(source.get("version"), f"sources[{index}].version")
        _text(source.get("kind"), f"sources[{index}].kind")

    focus = case["user_focus"]
    if not isinstance(focus, list) or not focus:
        raise CaseValidationError("user_focus must be a non-empty array")
    seen_focus: set[str] = set()
    for index, key in enumerate(focus):
        key = _text(key, f"user_focus[{index}]")
        if key not in FOCUS_KEYS:
            raise CaseValidationError(f"unknown user_focus: {key}")
        if key in seen_focus:
            raise CaseValidationError(f"duplicate user_focus: {key}")
        seen_focus.add(key)

    if case.get("synthetic") is not None and not isinstance(case["synthetic"], bool):
        raise CaseValidationError("synthetic must be a boolean when present")
    if offer_price <= 0 or new_shares <= 0:
        raise CaseValidationError("offering values must be positive")


def _fmt(value: float, unit: str, digits: int = 2) -> str:
    if unit == "ratio":
        return f"{value * 100:.2f}%"
    if unit == "CNY":
        return f"{value:,.2f} 元"
    if unit == "CNY_PER_SHARE":
        return f"{value:.2f} 元/股"
    if unit == "shares":
        return f"{value:,.0f} 股"
    if unit == "multiple":
        return f"{value:.2f} 倍"
    return f"{value:.{digits}f} {unit}".strip()


def _metric(
    *,
    label: str,
    value: float,
    unit: str,
    source_id: str,
    source_name: str,
    source_version: str,
    digits: int = 2,
) -> dict[str, Any]:
    display = _fmt(value, unit, digits)
    return {
        "label": label,
        "value": round(value, 8),
        "unit": unit,
        "display": display,
        "source_id": source_id,
        "source_name": source_name,
        "source_version": source_version,
    }


def build_hard_facts(case: dict[str, Any]) -> dict[str, Any]:
    validate_case(case)
    issuer = case["issuer"]
    offering = case["offering"]
    financials = case["financials"]
    valuation = case["valuation"]
    sources = case["sources"]
    source_map = {item["id"]: item for item in sources}

    def src(source_id: str) -> dict[str, str]:
        source = source_map.get(source_id)
        if not source:
            raise CaseValidationError(f"unknown source id referenced by evidence: {source_id}")
        return {
            "source_id": source_id,
            "source_name": source["name"],
            "source_version": source["version"],
        }

    offer_price = float(offering["offer_price"])
    new_shares = int(offering["new_shares"])
    post_shares = int(offering["post_issue_shares"])
    lockup_shares = int(offering["lockup_shares"])
    net_proceeds = float(offering["net_proceeds"])
    use_items = offering["use_of_proceeds"]
    revenue = float(financials["revenue_ttm"])
    net_profit = float(financials["net_profit_ttm"])
    operating_cash_flow = float(financials["operating_cash_flow_ttm"])
    pre_net_assets = float(financials["pre_issue_net_assets"])
    revenue_growth = float(financials["revenue_growth"])
    profit_growth = float(financials["net_profit_growth"])
    pe_low = float(valuation["industry_pe_low"])
    pe_mid = float(valuation["industry_pe_mid"])
    pe_high = float(valuation["industry_pe_high"])
    peer_median_pe = float(valuation["peer_median_pe"])
    peer_count = int(valuation["peer_count"])

    eps = net_profit / post_shares
    offer_pe = offer_price / eps
    pe_premium = offer_pe / peer_median_pe - 1
    band_low = eps * pe_low
    band_mid = eps * pe_mid
    band_high = eps * pe_high
    price_vs_high = offer_price / band_high - 1
    market_cap = offer_price * post_shares
    gross_proceeds = offer_price * new_shares
    net_proceeds_to_assets = net_proceeds / pre_net_assets
    lockup_ratio = lockup_shares / post_shares
    new_share_ratio = new_shares / post_shares
    profit_growth_gap = profit_growth - revenue_growth
    cash_conversion = operating_cash_flow / net_profit
    ps_ratio = market_cap / revenue
    debt_share = sum(
        float(item["share"])
        for item in use_items
        if any(word in item["category"] for word in ("债", "借款", "贷款"))
    )
    use_display = "；".join(
        f"{item['category']} {float(item['share']) * 100:.1f}%"
        f"（{float(item['amount']) / 1e4:,.2f} 万元）"
        for item in use_items
    )
    if offer_price > band_high:
        valuation_zone = "above_reference_band"
    elif offer_price < band_low:
        valuation_zone = "below_reference_band"
    else:
        valuation_zone = "within_reference_band"

    metrics: dict[str, dict[str, Any]] = {
        "offer_price": _metric(
            label="发行价", value=offer_price, unit="CNY_PER_SHARE", digits=2, **src("S2")
        ),
        "new_shares": _metric(
            label="发行新股", value=float(new_shares), unit="shares", digits=0, **src("S2")
        ),
        "post_issue_shares": _metric(
            label="发行后总股本", value=float(post_shares), unit="shares", digits=0, **src("S2")
        ),
        "gross_proceeds": _metric(
            label="发行募资总额", value=gross_proceeds, unit="CNY", digits=2, **src("S2")
        ),
        "net_proceeds": _metric(
            label="发行募资净额", value=net_proceeds, unit="CNY", digits=2, **src("S2")
        ),
        "eps_ttm": _metric(
            label="摊薄每股收益 TTM", value=eps, unit="CNY_PER_SHARE", digits=4, **src("S1")
        ),
        "offer_pe": _metric(
            label="发行市盈率", value=offer_pe, unit="multiple", digits=2, **src("S2")
        ),
        "peer_median_pe": _metric(
            label="可比公司市盈率中位数",
            value=peer_median_pe,
            unit="multiple",
            digits=2,
            **src("S3"),
        ),
        "pe_premium": _metric(
            label="相对可比中位数溢价", value=pe_premium, unit="ratio", digits=2, **src("S3")
        ),
        "industry_pe_range": {
            "label": "行业市盈率区间",
            "value": [round(pe_low, 8), round(pe_high, 8)],
            "unit": "multiple",
            "display": f"{pe_low:.2f}–{pe_high:.2f} 倍",
            **src("S3"),
        },
        "reference_band": {
            "label": "参考估值区间",
            "value": [round(band_low, 8), round(band_high, 8)],
            "unit": "CNY_PER_SHARE",
            "display": f"{band_low:.2f}–{band_high:.2f} 元/股",
            **src("S3"),
        },
        "price_vs_band_high": _metric(
            label="发行价相对参考区间上沿",
            value=price_vs_high,
            unit="ratio",
            digits=2,
            **src("S3"),
        ),
        "market_cap": _metric(
            label="发行后总市值", value=market_cap, unit="CNY", digits=2, **src("S2")
        ),
        "revenue_growth": _metric(
            label="营业收入同比", value=revenue_growth, unit="ratio", digits=2, **src("S1")
        ),
        "profit_growth": _metric(
            label="净利润同比", value=profit_growth, unit="ratio", digits=2, **src("S1")
        ),
        "profit_growth_gap": _metric(
            label="利润与收入增速差", value=profit_growth_gap, unit="ratio", digits=2, **src("S1")
        ),
        "cash_conversion": _metric(
            label="经营现金流/净利润", value=cash_conversion, unit="ratio", digits=2, **src("S1")
        ),
        "pre_issue_net_assets": _metric(
            label="发行前净资产", value=pre_net_assets, unit="CNY", digits=2, **src("S1")
        ),
        "net_proceeds_to_assets": _metric(
            label="募资净额/发行前净资产",
            value=net_proceeds_to_assets,
            unit="ratio",
            digits=2,
            **src("S1"),
        ),
        "use_of_proceeds": {
            "label": "募集资金用途",
            "value": use_display,
            "unit": "text",
            "display": use_display,
            **src("S1"),
        },
        "debt_repayment_share": _metric(
            label="偿债用途占比", value=debt_share, unit="ratio", digits=2, **src("S1")
        ),
        "lockup_shares": _metric(
            label="锁定股份", value=float(lockup_shares), unit="shares", digits=0, **src("S2")
        ),
        "lockup_ratio": _metric(
            label="锁定股份占比", value=lockup_ratio, unit="ratio", digits=2, **src("S2")
        ),
        "new_share_ratio": _metric(
            label="新股占发行后股本", value=new_share_ratio, unit="ratio", digits=2, **src("S2")
        ),
        "peer_count": {
            "label": "可比公司数量",
            "value": peer_count,
            "unit": "count",
            "display": f"{peer_count} 家",
            **src("S3"),
        },
        "source_register": {
            "label": "来源登记",
            "value": len(sources),
            "unit": "count",
            "display": "；".join(f"{item['id']}={item['version']}" for item in sources),
            **src("S1"),
        },
        "valuation_assumptions": {
            "label": "参考区间假设",
            "value": f"{pe_low:.2f}-{pe_high:.2f}",
            "unit": "text",
            "display": (
                f"行业 PE {pe_low:.2f}-{pe_high:.2f} 倍、中位 {pe_mid:.2f} 倍，"
                f"可比中位 {peer_median_pe:.2f} 倍，样本 {peer_count} 家"
            ),
            **src("S3"),
        },
    }

    facts = {
        "schema": SCHEMA_VERSION,
        "case_id": case["case_id"].strip(),
        "title": case["title"].strip(),
        "context": case["context"].strip(),
        "jurisdiction": case["jurisdiction"].strip(),
        "data_as_of": case["data_as_of"].strip(),
        "synthetic": bool(case.get("synthetic", False)),
        "issuer": {
            "name": issuer["name"].strip(),
            "board": issuer["board"].strip(),
            "industry": issuer["industry"].strip(),
        },
        "input_sha256": sha256_value(case),
        "metrics": metrics,
        "derived": {
            "eps_ttm": eps,
            "offer_pe": offer_pe,
            "pe_premium": pe_premium,
            "band_low": band_low,
            "band_mid": band_mid,
            "band_high": band_high,
            "price_vs_band_high": price_vs_high,
            "market_cap": market_cap,
            "gross_proceeds": gross_proceeds,
            "net_proceeds_to_assets": net_proceeds_to_assets,
            "lockup_ratio": lockup_ratio,
            "new_share_ratio": new_share_ratio,
            "profit_growth_gap": profit_growth_gap,
            "cash_conversion": cash_conversion,
            "ps_ratio": ps_ratio,
            "debt_share": debt_share,
            "valuation_zone": valuation_zone,
        },
        "user_focus": list(case["user_focus"]),
        "sources": [
            {
                "id": item["id"].strip(),
                "name": item["name"].strip(),
                "version": item["version"].strip(),
                "kind": item["kind"].strip(),
                "note": item.get("note", "").strip() if isinstance(item.get("note"), str) else "",
            }
            for item in sources
        ],
    }
    return facts


def build_evidence(facts: dict[str, Any]) -> list[dict[str, Any]]:
    metrics = facts["metrics"]
    evidence_refs = {
        "E:OFFER_PRICE": "offer_price",
        "E:NEW_SHARES": "new_shares",
        "E:POST_SHARES": "post_issue_shares",
        "E:GROSS_PROCEEDS": "gross_proceeds",
        "E:NET_PROCEEDS": "net_proceeds",
        "E:EPS_TTM": "eps_ttm",
        "E:OFFER_PE": "offer_pe",
        "E:PEER_MEDIAN_PE": "peer_median_pe",
        "E:PE_PREMIUM": "pe_premium",
        "E:INDUSTRY_PE_RANGE": "industry_pe_range",
        "E:REFERENCE_BAND": "reference_band",
        "E:PRICE_VS_BAND_HIGH": "price_vs_band_high",
        "E:MARKET_CAP": "market_cap",
        "E:REVENUE_GROWTH": "revenue_growth",
        "E:PROFIT_GROWTH": "profit_growth",
        "E:PROFIT_GROWTH_GAP": "profit_growth_gap",
        "E:CASH_CONVERSION": "cash_conversion",
        "E:PRE_ISSUE_NET_ASSETS": "pre_issue_net_assets",
        "E:NET_PROCEEDS_TO_ASSETS": "net_proceeds_to_assets",
        "E:USE_OF_PROCEEDS": "use_of_proceeds",
        "E:DEBT_REPAYMENT_SHARE": "debt_repayment_share",
        "E:LOCKUP_SHARES": "lockup_shares",
        "E:LOCKUP_RATIO": "lockup_ratio",
        "E:NEW_SHARE_RATIO": "new_share_ratio",
        "E:PEER_COUNT": "peer_count",
        "E:SOURCE_REGISTER": "source_register",
        "E:VALUATION_ASSUMPTIONS": "valuation_assumptions",
    }
    evidence: list[dict[str, Any]] = []
    for ref, metric_key in evidence_refs.items():
        metric = metrics[metric_key]
        evidence.append(
            {
                "ref": ref,
                "kind": "metric",
                "label": metric["label"],
                "display": metric["display"],
                "value": metric["value"],
                "unit": metric["unit"],
                "source_id": metric["source_id"],
                "source_name": metric["source_name"],
                "source_version": metric["source_version"],
            }
        )
    return evidence


def build_risks(facts: dict[str, Any]) -> list[dict[str, Any]]:
    derived = facts["derived"]
    candidates = [
        {
            "risk_id": "VAL_PE_PREMIUM",
            "title": "发行市盈率相对可比公司偏高",
            "kind": "valuation",
            "focus_keys": ["valuation"],
            "triggered": derived["pe_premium"] > 0.15,
            "critical": derived["pe_premium"] >= 0.30,
            "rule": (
                "发行市盈率高于可比公司市盈率中位数 15% 以上进入候选；达到 30% 以上标为关键风险。"
            ),
            "metric_label": "发行市盈率与可比中位数",
            "metric_display": (
                f"发行 {facts['metrics']['offer_pe']['display']}；"
                f"可比中位 {facts['metrics']['peer_median_pe']['display']}；"
                f"溢价 {facts['metrics']['pe_premium']['display']}"
            ),
            "source_ids": ["S2", "S3"],
            "evidence_refs": ["E:OFFER_PE", "E:PEER_MEDIAN_PE", "E:PE_PREMIUM"],
        },
        {
            "risk_id": "VAL_PRICE_BAND",
            "title": "发行价高于参考估值区间上沿",
            "kind": "valuation",
            "focus_keys": ["break_risk"],
            "triggered": derived["price_vs_band_high"] > 0,
            "critical": derived["price_vs_band_high"] > 0,
            "rule": "发行价高于行业 PE 区间上沿乘摊薄 EPS 的参考估值，标为关键破发/回撤风险。",
            "metric_label": "发行价与参考区间",
            "metric_display": (
                f"发行价 {facts['metrics']['offer_price']['display']}；"
                f"参考区间 {derived['band_low']:.2f}–{derived['band_high']:.2f} 元；"
                f"高于上沿 {facts['metrics']['price_vs_band_high']['display']}"
            ),
            "source_ids": ["S2", "S3"],
            "evidence_refs": ["E:OFFER_PRICE", "E:REFERENCE_BAND", "E:PRICE_VS_BAND_HIGH"],
        },
        {
            "risk_id": "QUALITY_PROFIT_CASH",
            "title": "利润增速与现金转化偏弱",
            "kind": "quality",
            "focus_keys": ["quality"],
            "triggered": derived["profit_growth_gap"] < -0.05 or derived["cash_conversion"] < 0.80,
            "critical": derived["profit_growth_gap"] < -0.05 and derived["cash_conversion"] < 0.70,
            "rule": (
                "利润增速落后收入增速 5 个百分点以上，或经营现金流/净利润低于 0.80，进入候选；"
                "两者同时恶化标为关键。"
            ),
            "metric_label": "盈利质量",
            "metric_display": (
                f"收入 {facts['metrics']['revenue_growth']['display']}；"
                f"净利润 {facts['metrics']['profit_growth']['display']}；"
                f"增速差 {facts['metrics']['profit_growth_gap']['display']}；"
                f"现金转化 {facts['metrics']['cash_conversion']['display']}"
            ),
            "source_ids": ["S1"],
            "evidence_refs": [
                "E:REVENUE_GROWTH",
                "E:PROFIT_GROWTH",
                "E:PROFIT_GROWTH_GAP",
                "E:CASH_CONVERSION",
            ],
        },
        {
            "risk_id": "STRUCTURE_LOCKUP",
            "title": "锁定股份与新股供给形成潜在抛压",
            "kind": "structure",
            "focus_keys": ["lockup"],
            "triggered": derived["lockup_ratio"] >= 0.30,
            "critical": False,
            "rule": "锁定股份占发行后股本 30% 以上进入候选；占比与锁定期限须结合发行公告复核。",
            "metric_label": "锁定与流通结构",
            "metric_display": (
                f"锁定股份 {facts['metrics']['lockup_shares']['display']}；"
                f"占比 {facts['metrics']['lockup_ratio']['display']}；"
                f"新股占比 {facts['metrics']['new_share_ratio']['display']}"
            ),
            "source_ids": ["S2"],
            "evidence_refs": ["E:LOCKUP_SHARES", "E:LOCKUP_RATIO", "E:NEW_SHARE_RATIO"],
        },
        {
            "risk_id": "PROCEEDS_SCALE",
            "title": "募资规模相对净资产较大",
            "kind": "proceeds",
            "focus_keys": ["valuation"],
            "triggered": derived["net_proceeds_to_assets"] >= 0.30,
            "critical": derived["net_proceeds_to_assets"] >= 0.50,
            "rule": (
                "募资净额达到发行前净资产 30% 以上进入候选；达到 50% 以上标为关键资本结构风险。"
            ),
            "metric_label": "募资规模",
            "metric_display": (
                f"募资净额 {facts['metrics']['net_proceeds']['display']}；"
                f"占发行前净资产 {facts['metrics']['net_proceeds_to_assets']['display']}"
            ),
            "source_ids": ["S1", "S2"],
            "evidence_refs": [
                "E:NET_PROCEEDS",
                "E:PRE_ISSUE_NET_ASSETS",
                "E:NET_PROCEEDS_TO_ASSETS",
            ],
        },
        {
            "risk_id": "PROCEEDS_USE_DEBT",
            "title": "募集资金用于偿债的比例偏高",
            "kind": "proceeds",
            "focus_keys": ["proceeds_use"],
            "triggered": derived["debt_share"] >= 0.15,
            "critical": False,
            "rule": "偿债用途占比达到 15% 以上进入候选；须核对偿债对象、利率和是否形成新增产能。",
            "metric_label": "募集资金用途",
            "metric_display": (
                f"{facts['metrics']['use_of_proceeds']['display']}；"
                f"偿债占比 {facts['metrics']['debt_repayment_share']['display']}"
            ),
            "source_ids": ["S1", "S2"],
            "evidence_refs": ["E:USE_OF_PROCEEDS", "E:DEBT_REPAYMENT_SHARE", "E:NET_PROCEEDS"],
        },
        {
            "risk_id": "REVIEW_ASSUMPTIONS",
            "title": "估值参考区间依赖可比口径",
            "kind": "review",
            "focus_keys": ["verification"],
            "triggered": True,
            "critical": False,
            "rule": "参考区间由行业 PE 区间乘摊薄 EPS 得到，须核实可比公司口径、时点和样本完整性。",
            "metric_label": "估值假设",
            "metric_display": facts["metrics"]["valuation_assumptions"]["display"],
            "source_ids": ["S3"],
            "evidence_refs": ["E:INDUSTRY_PE_RANGE", "E:PEER_MEDIAN_PE", "E:VALUATION_ASSUMPTIONS"],
        },
        {
            "risk_id": "REVIEW_DISCLOSURE",
            "title": "发行材料与来源版本需完整复核",
            "kind": "review",
            "focus_keys": ["verification"],
            "triggered": True,
            "critical": False,
            "rule": "正式使用须核对发行公告、招股说明书、行业估值与可比交易来源的版本和授权范围。",
            "metric_label": "来源登记",
            "metric_display": facts["metrics"]["source_register"]["display"],
            "source_ids": ["S1", "S2"],
            "evidence_refs": ["E:SOURCE_REGISTER", "E:OFFER_PRICE", "E:NET_PROCEEDS"],
        },
    ]
    return candidates


def build_draft(case: dict[str, Any]) -> dict[str, Any]:
    facts = build_hard_facts(case)
    evidence = build_evidence(facts)
    risks = build_risks(facts)
    triggered = [item for item in risks if item["triggered"]]
    critical = [item["risk_id"] for item in triggered if item["critical"]]
    return {
        "schema_version": "0.2",
        "status": "facts_ready",
        "stage": "phase_b",
        "artifact_kind": ARTIFACT_KIND,
        "model_task": MODEL_TASK,
        "case_id": facts["case_id"],
        "input_sha256": facts["input_sha256"],
        "hard_facts": facts,
        "hard_facts_sha256": sha256_value(facts),
        "evidence": evidence,
        "evidence_count": len(evidence),
        "risks": triggered,
        "risk_count": len(triggered),
        "critical_risk_ids": critical,
        "all_risk_ids": [item["risk_id"] for item in risks],
        "notice": (
            "规则已完成发行价、摊薄 EPS、发行 PE、行业 PE 区间、参考估值区间、募资规模、"
            "用途占比、锁定比例、盈利与现金转化核算；模型只能在给定候选和证据内选择、"
            "判断、排序并生成备忘录，不得改写硬事实或新增数字。"
        ),
    }
