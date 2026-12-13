# 打新估值

一级市场（打新）视角的发行估值风险备忘录工具，区别于二级盯盘。本仓是 `next40-20261210` 批次的独立项目，不依赖宿主插件完成核心任务。

## 当前阶段

阶段 C 已完成：运行时模型先查 7 个只读工具再写备忘录，四能力（判断/解释/生成/规划）落位，7 页产品界面、BYOK、确认门禁与 85 分自检均已具备。40 项齐备前不单独送审，本仓不能写成 Codex 已通过。

## 核心模型任务

> 依据发行材料与核算事实生成有来源的估值风险备忘录

正式产物：`发行估值风险备忘录`（JSON + Markdown）。

规则先算发行价、摊薄 EPS、发行 PE、行业 PE 区间、参考估值区间、发行后市值、募资净额/净资产、用途占比、锁定比例、收入/利润增速和现金转化。模型只能在候选风险和证据范围内选择事项、判断严重度、排序、指出需核实内容并给出下一步动作；不能改写金额、比率、阈值或引用。

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

ipo_valuation intake --input examples/ipo-valuation-case.json --out facts.json
# 配置运行时 OpenAI 兼容端点后：
ipo_valuation agent --input examples/ipo-valuation-case.json --out memo.json
ipo_valuation confirm --memo memo.json
ipo_valuation show --memo-id <MEMO_ID>
ipo_valuation export --memo-id <MEMO_ID> --format md --out memo.md

uvicorn ipo_valuation.iface.web:app --reload
```

运行变量见 `.env.example`：

- `LLM_BASE_URL`：OpenAI 兼容 base URL；调用 `chat/completions`。
- `LLM_MODEL`：模型名。
- `LLM_API_KEY`：可为空的测试/私有端点 Key；不得提交真实 Key。
- `LLM_TIMEOUT`：秒，默认 60。
- `IPO_VALUATION_DB`：SQLite 路径，默认当前目录 `ipo_valuation.db`。

## 入口

- CLI `intake`：校验输入并输出硬事实、8 个风险候选、关键风险列表和证据。
- CLI `memo`：旧的一步式调用，输出未确认的 `memo_ready` bundle；无配置退出 3，调用/输出失败退出 5。
- CLI `agent`：运行时模型走 tool-or-final 规划（≤5 步），输出带轨迹与四能力台账的候选。
- CLI `confirm`：复算硬事实、校验模型输出 SHA 与规划轨迹后幂等保存；篡改退出 4。
- CLI `show` / `export`：回读正式对象，导出 JSON/Markdown。
- Web 页面：`/` 落地、`/app` 工作台、`/memos` 库、`/memos/{id}` 详情、`/assistant` 模型对照、`/settings/ai` BYOK、`/help` 帮助。
- Web API：`/api/intake`、`/api/agent`、`/api/memo`、`/api/confirm`、`/api/memos/{id}`、`/api/settings`、`/download/{id}.json|md`、`/healthz`。
- Web 错误语义：无模型 503，传输失败 502，非法规划/输出/确认失败 422。

## 样例与边界

`examples/ipo-valuation-case.json` 是合成数据：发行人、发行条款、财务、行业 PE 和锁定安排均为契约测试用途，不代表实时数据库或真实发行项目。正式使用须替换为已授权的招股说明书、发行公告和行业估值来源，并标注地区、日期、版本和更新限制。

本工具只做一级市场发行材料整理与风险提示，不构成投资建议、估值结论或收益承诺；破发风险和申购立场须由人工复核。

## 目录

```text
ipo_valuation/
  domain/       硬事实、模型调用与门禁、SQLite、Markdown
  iface/        Typer CLI / FastAPI Web
  templates/    单页工作台
examples/       合成输入
tests/          契约、模型门禁、CLI/Web 与合成 HTTP 证据
docs/           商用标准、AI 能力边界、构建状态
```

## 开发边界

- Python 3.10+，正式依赖见 `pyproject.toml` 与 `uv.lock`。
- 不在仓库提交真实 Key；合成 OpenAI 兼容端点和真实模型效果分开记录。
- 不把“规则草稿”或“help/health 空壳”当作核心模型完成。
- 商用标准见 `docs/PRODUCT_STANDARD.md`，能力边界见 `docs/AI_CAPABILITIES.md`。

## 作者

Vivienne Laurent · GitHub @wuVivienne Laurent105-jpg · CandiceUrbanova@outlook.com
