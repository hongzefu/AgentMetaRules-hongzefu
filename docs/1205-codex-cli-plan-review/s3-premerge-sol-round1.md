**合并前审查未通过。** 发现 5 条阻塞问题、3 条次要问题。主要风险是合并后初审失败会直接交用户，以及第 40 条在仍有逻辑变动待裁决时允许合并或开工。

审查范围为 `e9fd5b1fc1c45d353eb9af0d26454af32b5f3cd0..7192c316225f2808913f4b45b21d72ff13b74488`。差异仅涉及四个授权文件，第 40 条位于通用规则标记块内，原编号和 AWS Codex 专属覆盖原文均未改动。六段用户原话逐字保留。`git diff --check e9fd5b1..7192c31` 退出码为 `0`。本轮为静态审查，未运行仓库脚本。

### 阻塞问题

1. **`CLAUDE.md`「计划执行模式 → 合并后审查（第二次）」仍在首次合并后审查失败时直接交用户。** 原文为「FAIL → 停止后续合并、不 push、证据交用户裁决」，且写明由用户裁决后删除 `AGENTMETARULES_HOLD`。这里的「第二次」是合并后阶段，正文只规定了该阶段审一遍。照做会跳过合并后审查自己的第二轮和第 40 条判定。建议保留失败期间的暂停推送，补齐合并后审查的第二轮、判定入口和通过后的解除冻结条件，同步核对 `AGENTS.md` 第 11、26、29 条及全局摘录。全局第 37 条摘录的「FAIL 先改方案再审」也应指明两轮后切换到第 40 条。 [CLAUDE.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.md) · [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

2. **`AGENTS.md` 第 40 条「三类的判据」「修、复审、再判定」缺少逻辑变动的优先级。** 原文同时要求「任一方判『必须修』就修」和「任一方判『逻辑变动』就按逻辑变动交用户」。同一条被分别判为这两类时，执行者既被要求动手，又被要求交用户。另有「没有『必须修』→ 该审查按通过处理，可以合并（或进入实施）」，会在只剩待裁决的逻辑变动时放行。建议明确同一条先处理逻辑变动，用户裁决前不实施该项变更，并将审查通过与实际合并、开工的授权条件写清。全局第 40 条摘录同步调整。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

3. **`AGENTS.md` 第 2 条「开工前计划审查 → 怎么处置」把冲突涉及的主题直接当成逻辑变动。** 原文为「涉及失败处理、接口、范围或验收的冲突仍交用户（即第 40 条的『逻辑变动』）」。例如用户已定失败时抛异常，计划一处误写成继续执行，把该处改回已定口径就能消除冲突。按现文，这类问题仍会交用户，绕过第 40 条分类。建议明确两轮后的剩余问题按第 40 条判定，只有修复会改变用户已定口径时才按逻辑变动交用户。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md)

4. **`AGENTS.md` 第 40 条「适用」把 AWS 上的 Claude 审查也排除在外。** 原文为「Codex 宿主不变；AWS 不涉及（第 39 条只适用于非 AWS）」。第 39 条在 AWS 拒绝启动 Codex CLI，影响的是 Astra 这一路。按已批准的单方不可用流程，Claude 仍可使用 Fable，双方均不可用时由主会话按文字判据判断。建议保留第 39 条的主机限制和 AWS Codex 专属覆盖，将「AWS 不涉及」改为说明 Astra 不可用时适用第 40 条的既有处理，并同步全局摘录。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) · [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

5. **`CLAUDE.global.md`「子代理派发政策 → 审查判定」给出了错误的额度不足指令。** 角色表写「额度不够即跳过」，同文件第 40 条摘录却写「一个起不来就用另一个单独判」。按角色表执行，一方限额就可能跳过仍可运行的独立判定。建议把表格改为「一方不可用则由另一方判定，双方均不可用时由主会话按判据自判」，并在技能的「审查两轮未过的判定」补齐目前省略的「Fable 不可用时用 Astra」。 [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md) · [SKILL.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/skills/codex-call/SKILL.md)

### 次要问题

6. **`CLAUDE.global.md`「子代理派发政策 → 画图」仍写「唯一 Fable 例外」。** 同一张表和下方白名单已经允许第 40 条判定使用 Fable。建议删除「唯一」，保留画图的原有要求。 [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md)

7. **`AGENTS.md` 第 40 条「判定行」未定义轮次和状态的记录口径。** 原文给出 `OVERTHINK_REVIEW=DONE|SKIPPED round=<n>`，并规定追加循环最多三次，但首次判定是否占用轮次、单方不可用时写哪个状态，以及上一轮未修妥的问题是否进入下一次判定，都要靠执行者推断。建议明确第二轮审查后的首次判定在三次追加循环之前，`round` 可写为 `0`，追加循环写 `1–3`。至少一位独立判定者完成时记 `DONE`，双方均未启动时记 `SKIPPED`，仍由主会话填写自判计数。复审时把未修妥的旧问题与本次增量引出的新问题一并纳入本轮判定。 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md)

8. **`sub/S3:` 提交正文的「验证命令与判定行」有一条无法原样复现。** 正文写「`uv run --no-project python scripts/sync_rules.py blocks/lint …` → 见交回报告」。`scripts/sync_rules.py` 的命令行解析分别注册了 `blocks` 与 `lint`，没有 `blocks/lint` 子命令。建议在验证记录中分别写出实际执行的命令、固定提交和各自的输出或退出码。提交前缀及正文三项结构符合规约。 [sync_rules.py](/Users/hongzefu/code/AgentMetaRules-hongzefu/scripts/sync_rules.py)

SOL_REVIEW=FAIL base=e9fd5b1 tip=7192c31 findings=8 blocking=5