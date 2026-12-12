"""Markdown rendering for confirmed ipo_valuation memos."""

from __future__ import annotations

from typing import Any

STANCE_LABELS = {
    "participate": "可以参与（仍需自行复核）",
    "selective": "谨慎选择",
    "avoid": "暂不参与",
    "insufficient_evidence": "证据不足，待补资料",
}
SEVERITY_LABELS = {"low": "低", "medium": "中", "high": "高"}


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(record: dict[str, Any]) -> str:
    facts = record["hard_facts"]
    metrics = facts["metrics"]
    derived = facts["derived"]
    memo = record["memo"]
    risks = {item["risk_id"]: item for item in record["risks"]}
    evidence = {item["ref"]: item for item in record["evidence"]}
    selected = set(record["selected_risk_ids"])

    lines = [
        f"# {record['title']} · 发行估值风险备忘录",
        "",
        f"- 正式对象 ID：`{record['memo_id']}`",
        f"- 状态：`{record['status']}`",
        f"- 发行人：{facts['issuer']['name']}",
        f"- 板块 / 行业：{facts['issuer']['board']} / {facts['issuer']['industry']}",
        f"- 适用地区 / 数据基准日：{record['jurisdiction']} / {record['data_as_of']}",
        f"- 合成数据：{'是' if record['synthetic'] else '否'}",
        f"- 输入 SHA-256：`{record['input_sha256']}`",
        f"- 硬事实 SHA-256：`{record['hard_facts_sha256']}`",
        f"- 模型输出 SHA-256：`{record['model_output_sha256']}`",
        "",
        "## 1. 硬事实",
        "",
        "| 指标 | 数值 | 来源 |",
        "| --- | --- | --- |",
    ]
    for key in (
        "offer_price",
        "new_shares",
        "post_issue_shares",
        "market_cap",
        "eps_ttm",
        "offer_pe",
        "peer_median_pe",
        "pe_premium",
        "reference_band",
        "price_vs_band_high",
        "net_proceeds",
        "net_proceeds_to_assets",
        "revenue_growth",
        "profit_growth",
        "cash_conversion",
        "lockup_ratio",
        "use_of_proceeds",
    ):
        metric = metrics[key]
        lines.append(
            f"| {_cell(metric['label'])} | {_cell(metric['display'])} | "
            f"{_cell(metric['source_id'])} / {_cell(metric['source_version'])} |"
        )
    lines.extend(
        [
            "",
            f"- 参考估值区间：{derived['band_low']:.2f}–{derived['band_high']:.2f} 元/股；"
            f"发行价 {metrics['offer_price']['display']}，区间判定 `{derived['valuation_zone']}`。",
            f"- 发行 PE 相对可比中位数 {metrics['pe_premium']['display']}；"
            f"发行后总市值 {metrics['market_cap']['display']}。",
            "",
            "## 2. 模型结论",
            "",
            f"- 申购立场：**{STANCE_LABELS.get(memo['stance'], memo['stance'])}**",
            f"- 摘要：{memo['summary']}",
            "",
            "## 3. 风险事项（按模型优先级）",
            "",
        ]
    )
    for item in memo["items"]:
        risk = risks[item["risk_id"]]
        lines.extend(
            [
                f"### {item['priority']} · {risk['title']}",
                "",
                f"- 风险 ID：`{item['risk_id']}`；"
                f"严重度：{SEVERITY_LABELS.get(item['severity'], item['severity'])}",
                f"- 规则事实：{risk['metric_display']}",
                f"- 模型判断：{item['judgement']}",
                f"- 需核实：{item['verification_note']}",
                f"- 建议动作：{item['action']}",
                f"- 来源：{', '.join(item['source_refs'])}",
                "- 证据：",
            ]
        )
        for ref in item["evidence_refs"]:
            evidence_item = evidence[ref]
            lines.append(f"  - `{ref}` {evidence_item['label']}：{evidence_item['display']}")
        lines.append("")

    deferred = [risk for risk in record["risks"] if risk["risk_id"] not in selected]
    lines.extend(["## 4. 未纳入候选", ""])
    if deferred:
        for risk in deferred:
            lines.append(
                f"- `{risk['risk_id']}` {risk['title']}："
                f"{risk['metric_display']}（可直接在原始候选表中复核）"
            )
    else:
        lines.append("- 无，全部候选均已纳入。")
    lines.extend(
        [
            "",
            "## 5. 来源登记",
            "",
            "| 来源 | 版本 | 类型 | 备注 |",
            "| --- | --- | --- | --- |",
        ]
    )
    for source in record["sources"]:
        lines.append(
            f"| {_cell(source['id'])} {_cell(source['name'])} | {_cell(source['version'])} | "
            f"{_cell(source['kind'])} | {_cell(source.get('note', ''))} |"
        )
    lines.extend(
        [
            "",
            "## 6. 模型运行与边界",
            "",
            f"- 运行 ID：`{record['model_run']['run_id']}`",
            f"- 模型：{record['model_run']['model']}；provider={record['model_run']['provider']}",
            f"- 请求 SHA-256：`{record['model_run']['request_sha256']}`",
            f"- 输出 SHA-256：`{record['model_run']['output_sha256']}`",
            "",
            record["boundary"],
            "",
            "> 本备忘录只记录豆包自检与运行时模型结果，不代表 Codex 审核通过。",
        ]
    )
    if record.get("plan"):
        summary = record["plan"]["summary"]
        lines.extend(
            [
                "",
                "## 7. 规划轨迹（先查后定）",
                "",
                f"- 工具版本：{summary['tool_version']}；步数 {summary['step_count']}；"
                f"成功工具调用 {summary['tool_calls']}",
                "",
            ]
        )
        for item in record["plan"]["trace"]:
            if item.get("action") == "tool":
                lines.append(
                    f"- 第 {item['step']} 步：`{item['tool']}` "
                    f"{'成功' if item.get('ok') else '失败'}；{item.get('reason', '')}"
                )
            else:
                lines.append(f"- 第 {item['step']} 步：final")
        lines.extend(["", "### 解释", "", record.get("explanation", "")])
    return "\n".join(lines) + "\n"
