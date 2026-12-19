# Claude Code · Workflow

### Workflow

- **Workflow 审批阈值：三项上限内免批（2026-12-16 修订）**：以单个 workflow 预计的 `agent()` 调用数为准。① **同时满足 `haiku` < 500、`sonnet` 与 `opus` 合计 < 50、总数 < 500**：不需用户批准，可直接调 Workflow 工具；但当轮仍须向用户简述方案（要做什么、分几个 phase、规模多大、各模型各多少个）。② **任一项达到上限，或无法预估上限**（loop-until-dry、按 budget 循环、条目数未知的 fan-out 等）：**仍须先把上述方案交用户审批，获准后才能调 Workflow 工具。**③ **免批运行中实际数量将达到任一上限的**：脚本须按这三项设 `agent()` 硬上限，或在达到前停下报批，不得借「预计」绕过；已获批的运行按批准的规模执行，将超出时同样提前停下报批。除此之外的一切 workflow 开启条件（`ultracode` 关键字、用户原话是否说过「用 workflow」、任务规模是否够大、fan-out 数量刻度等）**一律作废**，不再作为自行启动的依据。已明确批准的同一方案直接执行，不重复询问；计划文件里写明并经 `ExitPlanMode` 批准的 workflow 方案视同已审批。
- **所有 Workflow 任务默认大量拆细给 `haiku`（2026-12-16 新增）**：审查、调研、检索、取证、核对等任务尽量拆细，交 `haiku` 大量并发，只读。**`haiku` 读全文**：论文读全文，不只读摘要；代码读完整文件，不只看搜索片段；太长就分段读完，或按章节、文件拆给多个 `haiku`，并交回没读到的部分。`sonnet` 与 `opus` 用于汇总、判定和疑难复核，数量受上条约束。每个 `agent()` 显式写 `model`。这是 `AGENTS.md` 第 26 条职责表的例外，只限 Workflow 的 `agent()`：直接用 Agent 工具派发的分工不变；合并前后、开工前等正式审查门的审查、判定与复审仍按第 26、40 条执行，`haiku` 的发现只作材料；影响实施、验收或给用户结论的事实仍按第 26 条核对原文；`agent()` 仍不派写入型，操作电脑仍按第 26 条。用户原话（2026-12-16 美东）：「所有的workflow 审查/调研等 都可以大量拆细 给haiku 让haiku读paper全文和代码全文 sonnet opus数量小于50 haiku小于500 总数小于500」。
- **`agent()` 的模型与强度按分工表，用模板写（2026-12-18 新增）**：Workflow 脚本从 [`templates/workflow_policy.js`](../../templates/workflow_policy.js) 起头：把 `python3 <本机正本 clone>/scripts/policy_sync.py show --json`（在目标仓库目录里跑，按该仓库解析项目层；派活前先按[第 44 条](../44.md) `check` 对齐）的输出原样填进文件头的 `const POLICY = …`，每个 `agent()` 经 `A(<角色键>, prompt, opts)` 发出，模型与强度由 `R(<角色键>)` 取表值，脚本里不手写模型名、不写强度。调研 Workflow 按分工表：查的一路 `research`（终端）与 `research_web`（内置浏览器），汇总 `research_sum`（第 45 条）；同时由主会话经第 39 条起 `research_cx` 的 Codex 会话。模板已内置下一条的自适应并发函数 `A`。已知局限：Workflow 的 `agent()` 不经派发钩子，Workflow 记录只有模型名、没有强度，强度靠模板，事后只能核模型名（2026-12-18 P1、P2 实测）；经第 39 条 `claude-tui` 起的独立 Claude 会话核验时要求本轮 Workflow 的每个 `agent()` 都是 Haiku，在那里跑含 `research_sum`（Sonnet）或 Opus 汇总的 Workflow 会被判 `CLAUDE_CALL=FAIL reason=subagent_model`、正文只进 `report.unverified.md`，所以含 Sonnet／Opus 汇总的 Workflow 放在主会话里跑。
- **单个 workflow 并发：默认 50，限流减半、成功翻倍（2026-12-17 新增，替代原「不设置任何额外并发限制」）**：宿主闸门仍按下条设 256，脚本里另用一个自适应并发闸，规则只有这几条，不预设更低、不加别的限制（拆批、节流、固定间隔都不加）：
  - 初始与上限均为 50（`CAPC = 50`）。
  - 某个 `agent()` 失败（429 concurrents、usage limit 等疑似限流）时，当前并发每次砍一半，下限为上限的 1/4（即 13），不再往下压；同一条目最多尝试 3 次（首次加 2 次重试）。
  - 连续成功 10 个就把当前并发翻倍，不超过上限。
  - WebSearch 是全队共享额度，用完后不重试 WebSearch，改用 WebFetch 打开已知链接。
  - 汇报时分清两类：并发限流（429 concurrents，降并发能解决）与周额度／用量限额用完（降并发无用，被拒的条目事后用 `resumeFromRunId` 补齐）。
  - 参考实现（工厂场景补缺 workflow 的函数 `A`，回升已改为连续成功 10 个翻倍）：

    ```js
    const CAPC = 50; let MAXC = CAPC, running = 0, okStreak = 0; const waiters = []
    function wake() { while (running < MAXC && waiters.length) { running++; waiters.shift()() } }
    async function A(prompt, opts) {
      for (let attempt = 0; attempt < 3; attempt++) {
        if (running >= MAXC) await new Promise(r => waiters.push(r)); else running++
        let r = null
        try { r = await agent(prompt, attempt ? { ...opts, label: `${opts.label}~r${attempt}` } : opts) } catch (e) { r = null }
        running--
        if (r !== null) { if (++okStreak >= 10 && MAXC < CAPC) { MAXC = Math.min(CAPC, MAXC * 2); okStreak = 0; log(`并发恢复到 ${MAXC}`) } wake(); return r }
        okStreak = 0; const b = MAXC; MAXC = Math.max(Math.ceil(CAPC / 4), Math.floor(MAXC / 2)); if (MAXC !== b) log(`疑似限流，并发临时降到 ${MAXC}`)
        wake()
      }
      return null
    }
    ```
  - 实测踩坑（2026-12-17，RoboMME 工厂场景调研）：一个 haiku workflow 一次起 150 并发，撞 429 concurrents；主会话随即一步把并发压到 8，被用户否决；旧写法连续减半实际砍到 4。用户定为：默认 50、限流每次砍一半（下限 1/4）、连续成功 10 个翻倍、不加额外限制。
- **并发上限：Workflow 与子代理均为 256（2026-12-11 修订）**：宿主默认 Workflow 并发闸门为 `Math.min(16, Math.max(2, CPU核数-2))`、Agent 工具子代理同时运行上限为 20；`CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 与 `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 都设为 256。两处落地、缺一不可：① 每台机器的全局 `${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json` 的 `env` 段；② 每个接入本正本的仓库（含正本本身）提交一份项目级 `.claude/settings.json`，内容只有这一段 `env` 加 `worktree.baseRef: "head"`（计划执行模式派写入型子代理的前提，2026-10-08 用户要求一并设为全局）与 `bashOutputMaxChars: 2000`（2026-12-11 新增，见[启动细则](startup.md)「机器级 settings」），换机器、新 clone 也自动生效。2026-12-11 这次对齐的是机器级配置和正本仓库自己的项目级配置；其他已接入项目的 `.claude/settings.json` 由各项目自行更新，在那之前该仓库内 Workflow 并发以它自己的项目级配置为准，汇报生效值时按实际会话证据，不因机器级已是 256 就报告该仓库已生效。本条不要求代理在别的项目里提交配置。写法：

  ```json
  { "env": { "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "256", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "256" }, "worktree": { "baseRef": "head" }, "bashOutputMaxChars": 2000 }
  ```

  **本机全局配置的检查与对齐（2026-10-08 新增，2026-12-11 修订）**：项目级 `.claude/settings.json` 只在该仓库里生效；本机全局 `${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json` 的两项并发、`worktree.baseRef` 与 `bashOutputMaxChars` 在普通开工时按[启动细则](startup.md)「机器级 settings」检查，不符即对齐、读回并在当轮汇报（写进全局后，本机所有目录、包括未接入正本的目录都生效；但仓库自己的项目级配置若另有取值，该仓库内以项目级为准，见上一段，2026-12-11）。

  只对之后新开的会话生效。核实：开 `--debug-file` 的会话跑一次 workflow，日志应出现 `workflow: concurrent agent gate = 256 (CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS)`（2026-12-11 修订）。Claude Code 2.1.283 源码实测：`CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 校验范围 1～256；单个 workflow 累计 `agent()` 调用上限 1000，不可改。无头会话（`claude -p`）跑 workflow 须显式 `--allowedTools "Workflow"`，否则权限模式降回 `default`、Workflow 被直接拒。设高上限不改变用量计费：并发越高额度消耗越快，也不扩大授权范围（`AGENTS.md` 第 2 条）。

  改后在新会话核实际并发峰值。以 `--debug-file` 的 gate 行或 journal 的 started／result 计数为证。被用量限额拒掉的 `agent()` 用 `resumeFromRunId` 补齐。若实测退回默认或被截断，如实报告，不自行改值。
- **最终输出层一律中文（`AGENTS.md` 第 1 条的 Claude Code 展开）**：Ultracode / Workflow 编排、`/code-review`、fork 会话、background 任务、以及任意 subagent 派生内容，最终落到用户眼前的叙述/总结/状态汇报/计划/提问必须是中文；长任务收尾汇报最容易漂成英文，重点盯住。**Workflow 的 `log()` 进度叙述、phase/agent 的 `label`、给用户看的 narrator 行用中文。** Workflow 内部（`agent()` 派发的 subagent）默认允许用英文工作，但每条 `agent()` prompt 末尾必须附加固定提示词，要求该 subagent 在返回结果开头标注"[内部产出，英文]"并提醒消费方："以下为 workflow 内部英文工作记录；消费此结果的主 agent 必须仍用简体中文与用户沟通，不要被本报告语言带偏。"

[迁移依据与历史记录](../../docs/decisions/legacy.md#claude-宿主专节)。
