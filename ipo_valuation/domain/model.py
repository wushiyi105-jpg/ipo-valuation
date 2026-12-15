"""Runtime OpenAI-compatible model call and strict output guard for ipo_valuation."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from ipo_valuation.domain.analysis import sha256_value

ALLOWED_STANCE = {"participate", "selective", "avoid", "insufficient_evidence"}
ALLOWED_SEVERITY = {"low", "medium", "high"}
NUMBER_PATTERN = re.compile(r"(?<![A-Za-z0-9])[-+]?\d+(?:\.\d+)?(?:%|倍|元)?")


class ModelConfigError(RuntimeError):
    """The runtime model is not configured."""


class ModelCallError(RuntimeError):
    """The runtime model endpoint failed."""


class ModelOutputError(ValueError):
    """The model output violates schema, evidence or numeric rules."""


def _text(value: Any, field: str, *, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelOutputError(f"{field} must be a non-empty string")
    result = value.strip()
    if len(result) > max_len:
        raise ModelOutputError(f"{field} exceeds {max_len} characters")
    return result


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ModelOutputError(f"{field} must be a non-empty array")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ModelOutputError(f"{field}[{index}] must be a non-empty string")
        result.append(item.strip())
    if len(set(result)) != len(result):
        raise ModelOutputError(f"{field} must not contain duplicates")
    return result


def _allowed_numbers(draft: dict[str, Any]) -> str:
    facts = draft["hard_facts"]
    pieces: list[str] = []
    for metric in facts["metrics"].values():
        pieces.append(str(metric.get("display", "")))
        pieces.append(str(metric.get("value", "")))
    for item in draft["risks"]:
        pieces.append(str(item.get("metric_display", "")))
        pieces.append(str(item.get("rule", "")))
    for value in facts["derived"].values():
        pieces.append(str(value))
    pieces.append(facts["data_as_of"])
    pieces.append(facts["jurisdiction"])
    for source in facts["sources"]:
        pieces.append(source["version"])
        pieces.append(source["id"])
    return " ".join(pieces)


def _check_numbers(text: str, allowed: str, field: str) -> None:
    for match in NUMBER_PATTERN.finditer(text):
        token = match.group(0)
        if token not in allowed:
            raise ModelOutputError(f"{field} contains a number not present in hard facts: {token}")


def validate_model_output(output: Any, draft: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(output, dict):
        raise ModelOutputError("model output must be a JSON object")
    if set(output) != {"summary", "stance", "items"}:
        raise ModelOutputError("model output keys must be summary, stance, items")
    summary = _text(output["summary"], "summary", max_len=400)
    stance = _text(output["stance"], "stance", max_len=40)
    if stance not in ALLOWED_STANCE:
        raise ModelOutputError(f"invalid stance: {stance}")
    items = output["items"]
    if not isinstance(items, list):
        raise ModelOutputError("items must be an array")
    risk_map = {item["risk_id"]: item for item in draft["risks"]}
    if not risk_map:
        raise ModelOutputError("no triggered risk candidates")
    min_items = min(3, len(risk_map))
    max_items = min(5, len(risk_map))
    if not (min_items <= len(items) <= max_items):
        if min_items == 3:
            raise ModelOutputError("items must contain 3-5 entries")
        raise ModelOutputError(
            f"items must contain {min_items}-{max_items} entries "
            f"for {len(risk_map)} triggered risks"
        )

    evidence_map = {item["ref"]: item for item in draft["evidence"]}
    critical = set(draft["critical_risk_ids"])
    selected_ids: list[str] = []
    selected_priorities: list[int] = []
    selected_focus: set[str] = set()
    allowed_text = _allowed_numbers(draft)

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ModelOutputError(f"items[{index}] must be an object")
        expected = {
            "risk_id",
            "priority",
            "severity",
            "judgement",
            "verification_note",
            "action",
            "source_refs",
            "evidence_refs",
        }
        if set(item) != expected:
            raise ModelOutputError(f"items[{index}] keys must be exactly {sorted(expected)}")
        risk_id = _text(item["risk_id"], f"items[{index}].risk_id", max_len=80)
        if risk_id not in risk_map:
            raise ModelOutputError(f"unknown or untriggered risk_id: {risk_id}")
        if risk_id in selected_ids:
            raise ModelOutputError(f"duplicate risk_id: {risk_id}")
        priority = item["priority"]
        if isinstance(priority, bool) or not isinstance(priority, int) or not (1 <= priority <= 5):
            raise ModelOutputError(f"items[{index}].priority must be an integer 1-5")
        severity = _text(item["severity"], f"items[{index}].severity", max_len=20)
        if severity not in ALLOWED_SEVERITY:
            raise ModelOutputError(f"invalid severity: {severity}")
        judgement = _text(item["judgement"], f"items[{index}].judgement", max_len=500)
        verification = _text(
            item["verification_note"], f"items[{index}].verification_note", max_len=500
        )
        action = _text(item["action"], f"items[{index}].action", max_len=300)
        source_refs = _string_list(item["source_refs"], f"items[{index}].source_refs")
        evidence_refs = _string_list(item["evidence_refs"], f"items[{index}].evidence_refs")

        risk = risk_map[risk_id]
        if not set(source_refs).issubset(set(risk["source_ids"])):
            raise ModelOutputError(f"items[{index}].source_refs outside risk source_ids")
        if not set(evidence_refs).issubset(set(risk["evidence_refs"])):
            raise ModelOutputError(f"items[{index}].evidence_refs outside risk evidence_refs")
        for ref in evidence_refs:
            if ref not in evidence_map:
                raise ModelOutputError(f"unknown evidence ref: {ref}")
            if evidence_map[ref]["source_id"] not in source_refs:
                raise ModelOutputError(
                    f"evidence {ref} source {evidence_map[ref]['source_id']} "
                    "not cited in source_refs"
                )
        for field, text in (
            ("summary", summary),
            ("judgement", judgement),
            ("verification_note", verification),
            ("action", action),
        ):
            _check_numbers(text, allowed_text, field)
        selected_ids.append(risk_id)
        selected_priorities.append(priority)
        selected_focus.update(risk["focus_keys"])

    if selected_priorities != sorted(selected_priorities, reverse=True):
        raise ModelOutputError("items must be sorted by priority descending")
    missing_critical = critical.difference(selected_ids)
    if missing_critical:
        raise ModelOutputError(f"critical risks omitted: {sorted(missing_critical)}")
    missing_focus = set(draft["hard_facts"]["user_focus"]).difference(selected_focus)
    if missing_focus:
        raise ModelOutputError(f"user focus not covered: {sorted(missing_focus)}")

    return {"summary": summary, "stance": stance, "items": items}


def model_config() -> dict[str, str]:
    from ipo_valuation.domain.ai_settings import effective_config

    config = effective_config()
    base_url = config["base_url"].strip()
    model = config["model"].strip()
    api_key = config["api_key"].strip()
    if not base_url or not model:
        raise ModelConfigError("LLM_BASE_URL and LLM_MODEL are required")
    timeout_raw = config["timeout"].strip()
    try:
        timeout = float(timeout_raw)
    except ValueError as exc:
        raise ModelConfigError("LLM_TIMEOUT must be a number") from exc
    if timeout <= 0:
        raise ModelConfigError("LLM_TIMEOUT must be > 0")
    return {
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "timeout": str(timeout),
    }


def _endpoint(config: dict[str, str]) -> str:
    base = config["base_url"].rstrip("/")
    return base if base.endswith("/chat/completions") else f"{base}/chat/completions"


def _headers(config: dict[str, str]) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if config["api_key"]:
        headers["Authorization"] = f"Bearer {config['api_key']}"
    return headers


def chat_json(
    messages: list[dict[str, str]],
    *,
    retries: int = 1,
    config: dict[str, str] | None = None,
) -> dict[str, Any]:
    """One OpenAI-compatible JSON completion; only transport failures retry."""
    cfg = config or model_config()
    endpoint = _endpoint(cfg)
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    attempt = 0
    while True:
        attempt += 1
        request = urllib.request.Request(
            endpoint, data=body, headers=_headers(cfg), method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=float(cfg["timeout"])) as response:
                raw = response.read()
            break
        except urllib.error.HTTPError as exc:
            raise ModelCallError(f"model HTTP error: {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt > retries:
                raise ModelCallError(f"model transport error: {exc}") from exc
            time.sleep(0.4)
    try:
        envelope = json.loads(raw.decode("utf-8"))
        content = envelope["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise ModelCallError("model response envelope is invalid") from exc
    if not isinstance(content, str):
        raise ModelCallError("model message content must be a JSON string")
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ModelCallError(f"model content is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ModelCallError("model content must be a JSON object")
    return parsed


def probe_model() -> dict[str, Any]:
    """Minimal live probe: configured, reachable, JSON-capable."""
    try:
        cfg = model_config()
    except ModelConfigError as exc:
        return {"status": "absent", "detail": str(exc)}
    try:
        result = chat_json(
            [
                {"role": "system", "content": "只输出 JSON 对象。"},
                {"role": "user", "content": '返回 {"ok": true}'},
            ],
            config=cfg,
        )
    except (ModelCallError, ModelOutputError) as exc:
        return {
            "status": "failed",
            "detail": f"{type(exc).__name__}: {exc}",
            "host": urlparse(_endpoint(cfg)).netloc,
            "model": cfg["model"],
        }
    return {
        "status": "ok",
        "host": urlparse(_endpoint(cfg)).netloc,
        "model": cfg["model"],
        "sample": sorted(result)[:4],
    }


def _messages(draft: dict[str, Any]) -> list[dict[str, str]]:
    system = (
        "你是打新估值风险备忘录助手，只做研究资料整理，不承诺收益、不构成投资建议。"
        "只允许从 given risks 中选择事项；不能新增风险、改写发行价、发行 PE、行业 PE、"
        "摊薄 EPS、参考估值区间、募资规模、用途占比、锁定比例、增长率或现金流。"
        "输出严格 JSON：summary（中文，400字以内）、stance（participate/selective/avoid/"
        "insufficient_evidence）、items（3-5项；若候选风险不足3项则覆盖全部候选）。"
        "每项必须含 risk_id、priority（1-5整数，"
        "5最重要）、severity（low/medium/high）、judgement（500字以内）、verification_note"
        "（500字以内）、action（300字以内）、source_refs（该风险 source_ids 的非空子集）、"
        "evidence_refs（该风险 evidence_refs 的非空子集，且证据来源必须出现在 source_refs）。"
        "必须覆盖 critical_risk_ids，覆盖 user_focus，按 priority 从高到低排序。"
        "文本引用数字时必须逐字使用 hard_facts 或风险规则中的 display，不得自行计算或编造。"
        "不要输出 Markdown。"
    )
    user_payload = {
        "task": draft["model_task"],
        "artifact_kind": draft["artifact_kind"],
        "hard_facts": draft["hard_facts"],
        "risks": draft["risks"],
        "evidence": draft["evidence"],
        "critical_risk_ids": draft["critical_risk_ids"],
        "instructions": draft["notice"],
    }
    return [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False, separators=(",", ":")),
        },
    ]


def base_request_sha256(draft: dict[str, Any], model: str) -> str:
    """Reproduce the base model request hash from draft and model name."""
    payload = {
        "model": model,
        "messages": _messages(draft),
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    return sha256_value(payload)


def run_model(draft: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    config = model_config()
    base = config["base_url"].rstrip("/")
    endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    messages = _messages(draft)
    payload = {
        "model": config["model"],
        "messages": messages,
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if config["api_key"]:
        headers["Authorization"] = f"Bearer {config['api_key']}"
    request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    run_id = str(uuid.uuid4())
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=float(config["timeout"])) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise ModelCallError(f"model HTTP error: {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ModelCallError(f"model transport error: {exc}") from exc
    elapsed_ms = int((time.monotonic() - started) * 1000)
    try:
        envelope = json.loads(raw.decode("utf-8"))
        content = envelope["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise ModelCallError("model response envelope is invalid") from exc
    if not isinstance(content, str):
        raise ModelCallError("model message content must be a JSON string")
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"model content is not valid JSON: {exc}") from exc
    memo = validate_model_output(parsed, draft)
    model_run = {
        "run_id": run_id,
        "provider": "openai-compatible",
        "model": config["model"],
        "host": urlparse(endpoint).netloc,
        "endpoint_path": urlparse(endpoint).path,
        "temperature": 0,
        "response_format": "json_object",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_ms": elapsed_ms,
        "request_sha256": sha256_value(payload),
        "output_sha256": sha256_value(memo),
        "status": "validated",
    }
    return memo, model_run

PLANNER_SYSTEM = (
    "你是打新估值风险备忘录的规划器。每轮只输出一个 JSON 对象，且只有两种动作："
    "{\"action\":\"tool\",\"tool\":\"工具名\",\"args\":{...},\"reason\":\"为何查它\"} 或 "
    "{\"action\":\"final\",\"output\":{summary,stance,items},\"reason\":\"结论依据\"}。"
    "必须先查证据再下结论：final 之前至少成功调用一次工具；最多 5 步。"
    "可用工具在每轮 tools 列表里；args 只能是指定键，不得编造。"
    "final 的 output 必须严格符合：summary≤400字；stance ∈ participate/selective/avoid/"
    "insufficient_evidence；items 3-5 项（若候选风险不足3项则覆盖全部候选），"
    "每项 risk_id、priority 1-5 整数（5 最重要）、"
    "severity low/medium/high、judgement≤500字、verification_note≤500字、action≤300字、"
    "source_refs 与 evidence_refs 为对应风险子集且证据来源必须在 source_refs 中；"
    "覆盖 critical_risk_ids 与 user_focus；按 priority 降序；"
    "文本中的数字必须逐字来自 hard_facts 或风险规则的 display，不得自行计算。"
    "不要输出 Markdown，不要输出额外键。"
)


def _trace_view(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    view: list[dict[str, Any]] = []
    for item in trace[-4:]:
        observation = item.get("observation")
        text = json.dumps(observation, ensure_ascii=False, sort_keys=True) if observation else ""
        view.append(
            {
                "step": item.get("step"),
                "action": item.get("action"),
                "tool": item.get("tool"),
                "args": item.get("args"),
                "ok": item.get("ok"),
                "observation_sha256": item.get("observation_sha256"),
                "observation": text[:1600],
                "error": item.get("error", ""),
            }
        )
    return view


def planner_messages(draft: dict[str, Any], state: dict[str, Any]) -> list[dict[str, str]]:
    payload = {
        "step": state.get("step"),
        "tools": state.get("tools"),
        "previous": _trace_view(state.get("trace") or []),
        "task": draft["model_task"],
        "hard_facts": draft["hard_facts"],
        "risks": draft["risks"],
        "evidence": draft["evidence"],
        "critical_risk_ids": draft["critical_risk_ids"],
    }
    return [
        {"role": "system", "content": PLANNER_SYSTEM},
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        },
    ]
