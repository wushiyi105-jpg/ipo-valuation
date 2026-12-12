# Changelog

## 0.4.0 - 2026-12-12

- 阶段 C：7 个只读工具（`case_profile`/`offering_terms`/`metric_lookup`/`risk_detail`/
  `evidence_lookup`/`source_lookup`/`valuation_band`）与观测 SHA。
- tool-or-final 规划协议：最多 5 步，final 前必须至少成功调用一次工具；非法动作、未知工具、
  缺参/多参、超额均拒绝。
- 四能力台账：判断、解释、生成、规划；`/api/agent` 与 CLI `agent` 走真实运行时模型。
- 确认门禁追加 `validate_plan`：轨迹非空、末步 final、成功工具、观测 SHA、summary 与 memo 哈希一致。
- 多页 UI：落地、工作台、备忘录库、详情、模型对照、BYOK 设置、帮助；静态资源与 640/900 断点。
- BYOK：SQLite 单行加密保存、掩码尾四位、探测与清除；探测后恢复原环境变量。
- 测试扩展：工具契约、规划上限、失败步骤恢复、确认篡改、HTTP 全流程与 BYOK。
- 文档：`docs/PAGES.md`、`docs/SELF_CHECK.md`，更新 AI 能力与构建状态。

## 0.3.0 - 2026-12-10

- 命名规范化：仓库 `daxin` 改为 `ipo-valuation`，Python 包改为 `ipo_valuation`，命令行入口、环境变量前缀与样例文件名同步更新。
- 仅重命名与版本号变更，业务规则、模型门禁与导出格式未改。

## 0.2.0 - 2026-12-10

- 阶段 B：发行硬事实复算、8 个风险候选与关键风险标记。
- 运行时 OpenAI 兼容模型调用、严格输出门禁、数字/来源/证据/关注点校验。
- 未确认 bundle 与确认前 SHA 校验，SQLite 幂等保存。
- JSON/Markdown 备忘录渲染，CLI 全流程，Web 工作台与 API。
- 合成 HTTP 证据、wheel 外部安装与 CLI/Web 启动 CI。

## 0.1.0 - 2026-12-10

- 阶段 A 原创骨架、输入样例、契约测试与基础 CI。

