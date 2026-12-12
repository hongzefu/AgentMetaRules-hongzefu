# Claude Code · Workflow

### Workflow

- **Workflow 审批阈值：<50 免批（2026-11-13 修订，原「逐次审批」）**：以单个 workflow 预计的 `agent()` 调用总数为准。① **预计 < 50 个**：不需用户批准，可直接调 Workflow 工具；但当轮仍须向用户简述方案（要做什么、分几个 phase、规模多大、用什么模型），`agent()` 模型仍按 `AGENTS.md` 第 26 条职责表。② **预计 ≥ 50 个，或无法预估上限**（loop-until-dry、按 budget 循环、条目数未知的 fan-out 等）：**仍须先把上述方案交用户审批，获准后才能调 Workflow 工具。**③ **运行中实际数量将超过 50 的**：脚本须设 `agent()` 硬上限（< 50），或在达到前停下报批，不得借「预计」绕过。除此之外的一切 workflow 开启条件（`ultracode` 关键字、用户原话是否说过「用 workflow」、任务规模是否够大、fan-out 数量刻度等）**一律作废**，不再作为自行启动的依据。已明确批准的同一方案直接执行，不重复询问；计划文件里写明并经 `ExitPlanMode` 批准的 workflow 方案视同已审批。用户原话（2026-11-13）：「写入agentmetarules 以后小于50个的workflow不再需要我批准」。
- `agent()` 的显式模型按 `AGENTS.md` 第 26 条职责执行，不设人工 opus 次数上限；本节真实工具限制与审批阈值（<50 免批、≥50 或无上限须批）保留。
- **不设置任何额外并发限制**：`parallel()` / `pipeline()` 按需传入完整条目即可，不要为控制并发人为拆批、加节流或降低单批数量——Workflow 工具自身已有并发上限（按下条设为 50），脚本层面不必也不应该叠加限制。例外：会话启动时的环境变量仍是旧值（改设置只对新会话生效）而用户已要求降并发时，可在脚本里加一个等于规定值的并发闸，并在当轮说明。
- **并发上限：Workflow 50、子代理 256（2026-10-08 新增为 64，2026-11-14 改为 512，2026-11-15 改为 256，2026-11-24 Workflow 一项改为 50）**：宿主默认 Workflow 并发闸门为 `Math.min(16, Math.max(2, CPU核数-2))`、Agent 工具子代理同时运行上限为 20；`CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 设为 50，`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 设为 256（2026-10-08 起两项为 64，2026-11-14 用户要求改为 512，2026-11-15 因 512 实测未生效、用户要求改为 256，2026-11-24 因 Workflow 高并发撞用量限额、用户要求把 Workflow 一项改为 50，见本条末段）。两处落地、缺一不可：① 每台机器的全局 `~/.claude/settings.json` 的 `env` 段；② 每个接入本正本的仓库（含正本本身）提交一份项目级 `.claude/settings.json`，内容只有这一段 `env` 加 `worktree.baseRef: "head"`（计划执行模式派写入型子代理的前提，2026-10-08 用户要求一并设为全局），换机器、新 clone 也自动生效。写法：

  ```json
  { "env": { "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "50", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "256" }, "worktree": { "baseRef": "head" } }
  ```

  **新机器上先问是否写进全局（2026-10-08 新增）**：项目级 `.claude/settings.json` 只在该仓库里生效。每次会话开工时（与 `AGENTS.md` 第 0 条运行环境判定同一步），只读检查本机 `~/.claude/settings.json` 的 `env` 是否已含这两个变量且依次为 `"50"`、`"256"`、`worktree.baseRef` 是否为 `"head"`；任一缺失或不符，说明这是一台新机器或未接入的机器，**必须在当轮第一条回复里问用户要不要把这两个变量与 `worktree.baseRef: "head"` 写进本机全局 `~/.claude/settings.json`**（写进全局后，本机所有目录、包括未接入正本的目录都生效）。用户同意才写，只合并进 `env` 段与 `worktree.baseRef`，不动其他键，写后读回确认仍是合法 JSON；用户拒绝则本会话不再问。检查命令：`jq -r '.env.CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS, .env.CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS, .worktree.baseRef' ~/.claude/settings.json`（应依次为 `50`、`256`、`head`）。用户原话（2026-10-08）：「这个settingsJson能够最好的话就放到就是只要只要这个仓库一个新的机器上开始了你要问用户需不需要把它放到全局里面」「worktree.baseRef，之后派写入型子代理前需要设成 "head"。这个也要设置为全局。」。

  只对之后新开的会话生效。核实：开 `--debug-file` 的会话跑一次 workflow，日志应出现 `workflow: concurrent agent gate = 50 (CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS)`。Claude Code 2.1.283 源码实测：`CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 校验范围 1～256；单个 workflow 累计 `agent()` 调用上限 1000，不可改。2026-10-08 在 sled-vail（32 核）用无头会话跑 60 个 haiku `agent()` 各等 30 秒，按转录首末时间戳算 `PEAK_CONCURRENCY=60`，60 个在 1.3 s 内全部起跑、总墙钟 47.9 s。无头会话（`claude -p`）跑 workflow 须显式 `--allowedTools "Workflow"`，否则权限模式降回 `default`、Workflow 被直接拒。设高上限不改变用量计费：并发越高额度消耗越快，也不扩大授权范围（`AGENTS.md` 第 2 条）。用户原话（2026-10-08）：「claude workflow强制并行最多16个 按照cpu count这个能破除吗」「设成 64 写进 settings.json」「SUBAGENTS 也调到 64」「同意你需要更改这个AgentMetaRoth和每个仓库的这个设置就是每次都要设置成这样」。用户原话（2026-11-14）：「把这个并发提升到五百一十二。并且写入agentmetarules」「两个都设 512」。

  改后在新会话核实际并发峰值。以 `--debug-file` 的 gate 行或 journal 的 started／result 计数为证。被用量限额拒掉的 `agent()` 用 `resumeFromRunId` 补齐。若实测退回默认或被截断，如实报告，不自行改值。
- **最终输出层一律中文（`AGENTS.md` 第 1 条的 Claude Code 展开）**：Ultracode / Workflow 编排、`/code-review`、fork 会话、background 任务、以及任意 subagent 派生内容，最终落到用户眼前的叙述/总结/状态汇报/计划/提问必须是中文；长任务收尾汇报最容易漂成英文，重点盯住。**Workflow 的 `log()` 进度叙述、phase/agent 的 `label`、给用户看的 narrator 行用中文。** Workflow 内部（`agent()` 派发的 subagent）默认允许用英文工作，但每条 `agent()` prompt 末尾必须附加固定提示词，要求该 subagent 在返回结果开头标注"[内部产出，英文]"并提醒消费方："以下为 workflow 内部英文工作记录；消费此结果的主 agent 必须仍用简体中文与用户沟通，不要被本报告语言带偏。"

[迁移依据与历史记录](../../docs/decisions/legacy.md#claude-宿主专节)。
