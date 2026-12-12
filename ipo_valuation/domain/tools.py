"""Read-only tool registry over deterministic IPO draft facts and risks."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5


class ToolError(ValueError):
    """A tool name, argument or selection is invalid."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """The arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _require_str(args: dict[str, Any], key: str) -> str:
    if key not in args:
        raise ToolArgumentError(f"missing argument: {key}")
    value = args[key]
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _require_one(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Each tool returns a bounded observation plus its sha256 for the plan trace."""

    def __init__(self, draft: dict[str, Any], case: dict[str, Any]) -> None:
        self.draft = draft
        self.case = case
        self.facts = draft["hard_facts"]
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "case_profile": (
                "案件与发行人、板块、行业、数据截止日、用户关注点、来源数量",
                self._case_profile,
            ),
            "offering_terms": (
                "发行价、新老股本、锁定股份、募资净额与用途拆分",
                self._offering_terms,
            ),
            "metric_lookup": (
                "按指标键读取 hard_facts.metrics 或 derived 的显示值、原始值与来源",
                self._metric_lookup,
            ),
            "risk_detail": (
                "按 risk_id 读取已触发风险的规则、指标显示、来源与证据编号",
                self._risk_detail,
            ),
            "evidence_lookup": (
                "按 E: 编号读取证据的标签、显示值、单位与来源版本",
                self._evidence_lookup,
            ),
            "source_lookup": (
                "按来源编号读取名称、版本、类型与使用备注",
                self._source_lookup,
            ),
            "valuation_band": (
                "读取摊薄 EPS、行业 PE 区间、参考估值区间与发行价相对上沿的差额",
                self._valuation_band,
            ),
        }

    @property
    def names(self) -> list[str]:
        return sorted(self._tools)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc}
            for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _case_profile(self, args: dict[str, Any]) -> dict[str, Any]:
        _require_one(args, ())
        facts = self.facts
        return {
            "case_id": facts["case_id"],
            "title": facts["title"],
            "issuer": facts["issuer"],
            "board": facts["issuer"]["board"],
            "industry": facts["issuer"]["industry"],
            "jurisdiction": facts["jurisdiction"],
            "data_as_of": facts["data_as_of"],
            "synthetic": facts["synthetic"],
            "user_focus": facts["user_focus"],
            "risk_count": self.draft["risk_count"],
            "critical_risk_ids": self.draft["critical_risk_ids"],
            "source_count": len(facts["sources"]),
        }

    def _offering_terms(self, args: dict[str, Any]) -> dict[str, Any]:
        _require_one(args, ())
        offering = self.case["offering"]
        return {
            "offer_price": offering["offer_price"],
            "new_shares": offering["new_shares"],
            "pre_issue_shares": offering["pre_issue_shares"],
            "post_issue_shares": offering["post_issue_shares"],
            "lockup_shares": offering["lockup_shares"],
            "net_proceeds": offering["net_proceeds"],
            "use_of_proceeds": offering["use_of_proceeds"],
        }

    def _metric_lookup(self, args: dict[str, Any]) -> dict[str, Any]:
        key = _require_str(args, "key")
        _require_one(args, ("key",))
        metrics = self.facts["metrics"]
        derived = self.facts["derived"]
        if key in metrics:
            metric = metrics[key]
            return {
                "key": key,
                "label": metric["label"],
                "display": metric["display"],
                "value": metric["value"],
                "unit": metric["unit"],
                "source_id": metric.get("source_id"),
            }
        if key in derived:
            return {"key": key, "value": derived[key], "kind": "derived"}
        raise ToolArgumentError(f"unknown metric key: {key}")

    def _risk_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        risk_id = _require_str(args, "risk_id")
        _require_one(args, ("risk_id",))
        for risk in self.draft["risks"]:
            if risk["risk_id"] == risk_id:
                return {
                    "risk_id": risk["risk_id"],
                    "title": risk["title"],
                    "kind": risk["kind"],
                    "focus_keys": risk["focus_keys"],
                    "critical": risk["critical"],
                    "rule": risk["rule"],
                    "metric_label": risk["metric_label"],
                    "metric_display": risk["metric_display"],
                    "source_ids": risk["source_ids"],
                    "evidence_refs": risk["evidence_refs"],
                }
        raise ToolArgumentError(f"risk not triggered or unknown: {risk_id}")

    def _evidence_lookup(self, args: dict[str, Any]) -> dict[str, Any]:
        ref = _require_str(args, "ref")
        _require_one(args, ("ref",))
        for item in self.draft["evidence"]:
            if item["ref"] == ref:
                return {
                    "ref": item["ref"],
                    "label": item["label"],
                    "display": item["display"],
                    "unit": item["unit"],
                    "source_id": item["source_id"],
                    "source_name": item["source_name"],
                    "source_version": item["source_version"],
                }
        raise ToolArgumentError(f"unknown evidence ref: {ref}")

    def _source_lookup(self, args: dict[str, Any]) -> dict[str, Any]:
        source_id = _require_str(args, "source_id")
        _require_one(args, ("source_id",))
        for source in self.facts["sources"]:
            if source["id"] == source_id:
                return {
                    "id": source["id"],
                    "name": source["name"],
                    "version": source["version"],
                    "kind": source["kind"],
                    "note": source.get("note", ""),
                }
        raise ToolArgumentError(f"unknown source_id: {source_id}")

    def _valuation_band(self, args: dict[str, Any]) -> dict[str, Any]:
        _require_one(args, ())
        derived = self.facts["derived"]
        metrics = self.facts["metrics"]
        return {
            "diluted_eps": metrics["eps_ttm"]["display"],
            "industry_pe_range": metrics["industry_pe_range"]["display"],
            "band_low": derived["band_low"],
            "band_high": derived["band_high"],
            "offer_price": metrics["offer_price"]["display"],
            "price_vs_band_high": metrics["price_vs_band_high"]["display"],
            "offer_pe": metrics["offer_pe"]["display"],
            "peer_median_pe": metrics["peer_median_pe"]["display"],
            "pe_premium": metrics["pe_premium"]["display"],
        }
