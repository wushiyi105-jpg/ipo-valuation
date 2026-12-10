# 构建状态

- 阶段：B 运行时模型核心路径与确认保存
- 建仓时间：2026-12-10T01:10:45+08:00
- 基础模型闭环：已实现；远端 Python 3.10/3.12 同 SHA CI 均 35/35 通过，wheel 外部安装、CLI `intake` 和 Web `/healthz` 已通过（正式 run 见交付报告）
- 最终自检：未开始（阶段 C）
- 当前可运行：CLI `intake`/`memo`/`confirm`/`show`/`export`，Web 工作台与 API，SQLite 幂等保存，JSON/Markdown 导出
- 模型门禁：候选/证据/来源子集、关键风险覆盖、关注点覆盖、优先级降序、文本数字回溯、确认前 SHA 校验
- 失败语义：无模型 CLI 3/Web 503；调用失败 CLI 5/Web 502；非法输出或确认失败 422；未配置不保存正式对象
- 合成样例：`examples/ipo-valuation-case.json`，8 个候选、3 个关键风险；默认合成模型选择 5 项
- 下一步：正式报告归档；之后阶段 C 四能力/多页 UI/可靠性/部署/85 分自检
