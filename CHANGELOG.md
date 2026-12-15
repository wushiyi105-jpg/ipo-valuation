# Changelog

## 0.4.2 - 2026-12-15

- 低风险案例：当只触发 2 个复核候选时，`items` 允许输出 2 项并覆盖全部候选；仍保留
  关键风险、关注点、优先级和来源/证据子集校验，避免合法输入被固定的 3–5 项门禁卡死。
- Web 传输语义：`agent` 规划中的 `ModelCallError` 不再被包装成 `PlanError`，`/api/agent`
  对端点非 2xx/不可达返回 502，而不是误报 422。
- 测试：新增低风险两候选与 agent 传输失败回归；L3 合成证据任务标记统一为
  `next40-04-ipo-valuation-l3-20261215`。
- 文档：修正英文 README 的阶段描述、幂等唯一键和“候选不足时覆盖全部”的门禁说明。

## 0.4.1 - 2026-12-14

- 确认门禁重放：IPO-R1 对每个成功工具按 registry 重放并核观测字节摘要，失败工具重放错误文本；
  轨迹步序、final 归属、summary/explanation/capabilities 从已核轨迹派生或严格比对；stage/base/agent
  与 bundle_version 绑定，base 不得携带 plan/capabilities，agent 不得缺；base/agent request SHA 与
  model_run decisions 复核。
- BYOK 即时生效：IPO-R2 `effective_config()` 每次调用读取外部非空 `LLM_*` 优先、否则应用数据库；
  保存/清除只改 SQLite，不再注入或覆盖 `os.environ`；业务、探测、页面共用同一有效配置。
- 实际证据：IPO-R3 新增同固定输入双合法 final 的实际确认 JSON/Markdown/plan/模型交换/manifest，
  以及工具失败改选恢复记录；CI 上传 `test-evidence/` 全目录。
- 存储：同一输入不同合法输出按 `(case_id,input_sha256,output_sha256)` 保存为不同记录，同输出幂等。
- 测试与文档：补充篡改观测、随机 SHA、重算 SHA 错误观测、summary/解释/阶段/final 归属、六步、
  设置 A→B→清 Key、外部环境优先与双输出证据；版本 0.4.1。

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

