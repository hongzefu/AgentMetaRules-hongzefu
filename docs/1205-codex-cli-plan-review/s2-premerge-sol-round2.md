（会话记录核出：gpt-6.2-sol ／ high ／ read-only ／ never）
**暂缓合并 `9373c34`。** 上轮 11 条中，9 条已落实，2 条仍需修订，均为 `major`。未发现其他新增问题或越界文件。

### 仍需修订

1. **第 3 条｜`major`｜审查判定行的签发职责。** `AGENTS.md` 第 37 条「先写方案，再派审」写着「各子代理交回各自结论 `PRE_RUN_REVIEW=PASS|FAIL findings=<n>`」，随后又规定由主会话签发最终 `PRE_RUN_REVIEW`。第 2 条「任何调整先过一个对抗验证子代理」对 `ADJUST_REVIEW` 也用了同样的写法。计划 §1.6 将正式判定行交由主会话签发，全局第 37 条摘录已按此写清。建议正本沿用摘录的分工，子代理交回各自结论和逐条理由，主会话核实后签发正式判定行。正常核两份报告，Sol 起不来时核一份并记录 `SOL_REVIEW=SKIPPED`。[AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

2. **第 6 条｜`major`｜未能绑定会话或轮次时的判定行。** `AGENTS.md` 第 39 条「一次调用怎么走」和全局摘录「判定行」都把 `UNVERIFIED` 放在带 `thread=<id> turn=<id>` 的完整格式里。正本还把 `model_unavailable` 列为该完整格式的失败原因。绑定失败时可能拿不到这些标识，型号启动失败时可能还没有会话。计划 §1.1 对这两种情况分别给出 `CODEX_CALL=UNVERIFIED reason=…` 和 `CODEX_CALL=FAIL reason=model_unavailable`。建议单列这两种输出，把完整字段格式用于已绑定轮次的核验。启动前 `REFUSED`、五项检查顺序和 `reason=effort` 口径已经补齐。[AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md) · [计划](/Users/hongzefu/code/AgentMetaRules-hongzefu/1205-claude-codex-cli-plan.html)

### 已落实的 9 条

| 上轮编号与严重度 | 文件与稳定锚点 | 原文摘录与复核结论 |
|---|---|---|
| 1 · `blocking` | `AGENTS.md` 第 39 条「一次调用怎么走」、`CLAUDE.global.md`「判定行」 | 「采信须另见同一轮的 `CODEX_CALL=PASS`」。两处都保留 `sub_review=needed` 时的人工核验。 |
| 2 · `blocking` | `AGENTS.md` 第 39 条「对外发送两步」、`CLAUDE.global.md`「发送两步」 | 「用户点名由 Codex 发送、用户确认发送这一版终稿」。两处都要求由主会话向 `operate` 交付已确认的收件人和完整终稿，由其逐字发送。 |
| 4 · `major` | `AGENTS.md` 第 39 条「一次调用怎么走」「扇出与 Luna」 | 「调用过 `apply_patch` → `subagent_write`」「逐层传递」。自动失败、人工核验和逐层原样传递均已写明。 |
| 5 · `major` | `AGENTS.md` 第 39 条「续审」 | 「只限本脚本记录的非交互 review」「`CODEX_CALL_ID=<编号>.r<n>`」。沙箱或工作目录不符时，改起只读审查。 |
| 7 · `major` | `CLAUDE.global.md` 第 39 条摘录「角色」「型号与强度」 | 「只有未给 `--model` 且进程因型号不可用而启动失败时」才回退。MacBook 只读报版本、`explore` 仅非交互、`chat` 与 `operate` 沿用 `config.toml` 的口径均已补齐。 |
| 8 · `minor` | `AGENTS.md` 第 2 条两处审查小节及第 37 条、`CLAUDE.md`「同一 finding 不重复并发反驳」 | 标题或正文首句已写出「每个来源各派一个」，并明确 Claude 宿主由 `sonnet` 与 Sol 各审一次。 |
| 9 · `minor` | `AGENTS.md` 第 39 条「来源」D9 | 已补「用户另行指定的除外」和「画图用的 fable 子代理不操作电脑」。 |
| 10 · `minor` | `README.md` 首段及「文件地图」 | 两处均已统一为「第 0–39 条」。 |
| 11 · 引文一致性 | `AGENTS.md` 第 26 条「探索小模型放开」及第 39 条 K11、`CLAUDE.global.md` 角色表「探索」及第 39 条摘录「Luna」 | 各处的「但也是只做探索」均与计划 K11 逐字一致。 |

`git diff 648c6ed..9373c34` 和 `git diff 125c31d..9373c34` 均只涉及 `AGENTS.md`、`CLAUDE.md`、`CLAUDE.global.md`、`README.md`。两段差异的 `--check` 均以状态码 `0` 退出，没有空白诊断。本轮为静态复核，未运行仓库脚本。

SOL_REVIEW=FAIL base=125c31d tip=9373c34 findings=2 blocking=0
