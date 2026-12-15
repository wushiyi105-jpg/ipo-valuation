# IPO Valuation Memo

A primary-market IPO valuation and risk-memo tool for the `next40-20261210` portfolio. It is an independent task product, not a generic chat wrapper or a secondary-market trading console.

## Stage

Phase C complete: deterministic facts, runtime model tool-or-final planning, four AI capabilities, seven product pages, BYOK, confirmation gates and the 85-point self-check. The repository is an independent `next40-20261210` project; the 40-repository batch is still awaiting unified review.

## Core model task

> Generate a sourced valuation-risk memo from issuance materials and computed facts.

Formal artifact: `发行估值风险备忘录` (IPO valuation risk memo).

Code computes offer price, diluted EPS, offer P/E, industry P/E range, reference valuation range, post-issue market cap, net proceeds/net assets, use-of-proceeds shares, lock-up ratio, growth and cash conversion. The model can only select from candidate risks/evidence, assign severity, prioritize, identify verification items and propose next actions. It cannot rewrite amounts, ratios, thresholds or citations.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

ipo_valuation intake --input examples/ipo-valuation-case.json --out facts.json
# Configure an OpenAI-compatible runtime endpoint first:
ipo_valuation memo --input examples/ipo-valuation-case.json --out memo.json
# Or use the tool-or-final planner:
ipo_valuation agent --input examples/ipo-valuation-case.json --out memo.json
ipo_valuation confirm --memo memo.json
ipo_valuation show --memo-id <MEMO_ID>
ipo_valuation export --memo-id <MEMO_ID> --format md --out memo.md

uvicorn ipo_valuation.iface.web:app --reload
```

Environment variables: `LLM_BASE_URL`, `LLM_MODEL`, optional `LLM_API_KEY`, `LLM_TIMEOUT`, and `IPO_VALUATION_DB`. Never commit a real key.

## Entry points

- CLI `intake`: validate input and print hard facts, risk candidates, critical ids and evidence.
- CLI `memo`: call the runtime model and write an unconfirmed `memo_ready` bundle. Exit 3 when the model is not configured, exit 5 on model transport/output failure.
- CLI `agent`: run the model through the tool-or-final plan (up to five steps) and write a candidate with its trace.
- CLI `confirm`: recompute facts, verify model-output SHA and the plan trace, then persist idempotently; tampering exits 4.
- CLI `show` / `export`: read back a confirmed object and export JSON/Markdown.
- Web: seven pages plus `/api/intake`, `/api/agent`, `/api/memo`, `/api/confirm`, `/api/memos/{id}`, `/download/{id}.json|md`, `/healthz`.
- Web errors: 503 when the runtime model is absent, 502 on transport failure, 422 on invalid output or confirmation.

## Sample boundary

`examples/ipo-valuation-case.json` is synthetic: issuer, offering terms, financials, industry P/E and lock-up data are contract-test fixtures. It is not a live database or a real issuance. Production use requires authorized prospectus, issuance notice and industry valuation sources with jurisdiction, date, version and refresh limits.

This tool only organizes primary-market issuance materials and highlights risks. It is not investment advice, a valuation conclusion or a return promise. Break-risk and subscription posture require human review.

## Author

Ophelia Hartwell · GitHub @wushiyi105-jpg · CandiceUrbanova@outlook.com
