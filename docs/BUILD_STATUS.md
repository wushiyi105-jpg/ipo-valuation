# 构建状态

- 阶段：C 已完成（四能力 + 多页 UI + BYOK + 可靠性 + 自检）
- 版本：0.4.2（L3 低风险候选与 agent 传输语义修正；同 SHA CI 与证据以
  `reviews/next40-l3-20261215/projects/ipo-valuation/DOUBAO_REPORT.md` 为准）
- 基础闭环：阶段 B 远端 3.10/3.12 各 35/35；阶段 C 当前同 SHA 各 64/64；合成 HTTP 实测 7 路由 200、4 步 3 工具、
  确认入库、JSON/Markdown 下载、BYOK 掩码与坏端点 502
- 当前可运行：CLI `intake`/`memo`/`agent`/`confirm`/`show`/`export`/`doctor`；Web 7 页 +
  `/api/agent`、`/api/settings`；SQLite 幂等保存与加密 BYOK
- 模型门禁：tool-or-final（≤5 步，final 前必须查过）、观测 SHA、候选/证据/来源子集、
  关键风险覆盖、关注点覆盖、优先级降序、文本数字回溯、确认前 SHA 与轨迹校验；
  低风险案例候选不足 3 项时允许覆盖全部候选
- 失败语义：无模型 CLI 3/Web 503；agent 传输失败 Web 502（只重试一次）；非法规划/输出/确认 422；
  未配置不保存正式对象
- 合成样例：8 个候选、3 个关键风险；默认合成规划 4 步 3 工具、选择 5 项、立场 avoid
- 页面：`/` 落地、`/app` 工作台、`/memos` 库、`/memos/{id}` 详情、`/assistant` 模型对照、
  `/settings/ai` BYOK、`/help` 帮助
- 下一步：批次 40/40 齐备后统一 Codex 审核
