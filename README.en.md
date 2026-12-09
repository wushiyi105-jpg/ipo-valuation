# 打新估值

一级市场(打新)视角，区别于二级盯盘. This repository is an independent task tool for the "金融/投资" domain, not a generic chat wrapper.

## Stage

Stage A: original repository skeleton. The runtime model path is not implemented yet. The CLI and Web entry points currently validate input, summarize deterministic facts, and emit a `model_pending` draft only. Stage B will add the real model call, confirmation, persistence, and export.

## Core model task

> 依据发行材料与核算事实生成有来源的估值风险备忘录

Formal artifact: 发行估值风险备忘录

The model performs semantic judgement, evidence selection, attribution, routing, or generation. Amounts, ratios, thresholds, and eligibility are computed by code first and cannot be rewritten by the model. Missing model configuration, timeouts, invalid output, and unknown references keep an explicit failure state; they never fabricate success.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m daxin intake --input examples/daxin-case.json --out draft.json
uvicorn daxin.iface.web:app --reload
```

## Author

Dazhao · GitHub @wushiyi105-jpg · 17382987315
