# CLAUDE.md — Claude Code 独有机制（正本）

本文件是 Claude Code 专属规则入口。通用规则从 [AGENTS.md](AGENTS.md) 导入，命中动作时读取同版本 [宿主细则](rules/claude/)。

@AGENTS.md

<!-- AGENTMETARULES:BEGIN common-claude -->

## Claude Code 专属入口

处理下列场景前，或回答有关这些场景的规则问题前，必须逐份取得并读完下列同版本全文，常规用 `Read` 从规则根读取，按共用入口也接受固定提交只读内容或主会话所附同版全文。摘要或只读其中一份都不满足要求。

- Claude in Chrome 导航、开页、点击或输入：`rules/claude/tools.md`、`rules/26.md`。
- 一次性脚本审查：`rules/26.md`、`rules/39.md`、`rules/41.md`，按第 41 条只审一轮正确性，不走第 40 条；边界内的一次性探索脚本默认交 Haiku、不审，主代理接手自写的也不审（2026-12-12 修订）。
- 常规审查（含两轮后判定与复审）：`rules/26.md`、`rules/39.md`、`rules/40.md`、`rules/41.md`。读取第 39 条是为了核实适用的调用规则，两轮后的判定仍只由独立 Opus 执行。

项目共用规则由顶部显式导入，导入不全先补读项目入口。项目覆盖优先。各动作先按下列条件从规则根读取同版本 rules/claude/ 中的文件，不能把用户级旧摘录当作项目版本。
启动和提交后读 startup.md。先核环境，再区分纯审计、跨会话唤醒和普通开工。纯审计先按 §19 锚定，跨会话唤醒先按 §28 保持原状态。普通主检出开工核 SessionStart 的三行，再按 §29 执行 fix，并按 startup.md 检查本机 settings 四键，不符直接对齐、读回并汇报；Bash 单条输出上限 2,000 字符，长输出按 startup.md 处理（2026-12-11）。提交后只查推送，PostToolUse 匹配 Bash 并提示未推送提交。钩子不代替确认，缺失时手动查。适用交接时按 §27 核上游与监听。
接入或回溯先读 rules/reference.md。派发前读 agents.md。独立任务同批发出，按批交回，只有中断或续改才续接。探索 Haiku 只读，满足 §26 条件须同批外包，按用途核实；边界内的一次性探索脚本默认委派 Haiku 写跑（2026-12-12 修订），明确委派时 Haiku 可启动只跑 CPU 的一次性任务（2026-12-11）。模型与强度按分工表（§44）：派活前 policy_sync.py check 对齐，Agent 写 model 与 effort，Haiku 固定 high，Workflow 用 templates/workflow_policy.js，钩子模板 templates/agent_gate.settings.json；另有明确指定从其指定。写入独立 worktree，运行不改代码。把禁区和权限写入委派，不能假定 Explore、Plan 收到了主会话规则。
使用 Workflow 前读 workflow.md。审查、调研等任务默认大量拆细给 Haiku 读全文，Sonnet 与 Opus 做汇总、判定和疑难复核，正式审查门不变。预计 Haiku 小于 500、Sonnet 与 Opus 合计小于 50、总数小于 500 时先述方案可直接用，任一项达到上限或上限未知须批准（2026-12-16）。配置目标为 Workflow 与子代理均 256、worktree.baseRef=head、bashOutputMaxChars=2000（2026-12-11），核对实际生效值。输出全中文。
后台操作前读 monitor.md。每份日志独立挂 Monitor，tmux 另核退出码，超过一小时加每小时巡检。工具不可用说明限制并使用可用通知。
计划前读 plan.md。仓库 HTML 用普通模式，先征同意才进入 plan mode。模式内只写指定计划，澄清用 AskUserQuestion，批准走 ExitPlanMode。
浏览、技能或跨工具前读 tools.md。连接器优先，网页默认 Claude in Chrome，导航、开页、点击和输入交独立 Opus。主会话可只读既有页。内置浏览器限点名、本地预览或检索 web agent（只读）。检索默认代码与 web agent 双路逐项复核，web agent 派 Haiku 只读开页、检索、翻页（2026-12-18）。需 Chrome 而扩展不可用先问。代发仍按 §30、39。联网取证不以搜索或抓取返回作结论，派 Haiku 读原文（2026-12-11）。无集群不探测，有集群先按 §8 选技能。
审查按上面的场景读齐细则。非 AWS 经 codex-call 起会话并核对模型与结果。审查人选按分工表：代码审查前两轮 review_a 单审、与写入方同族改 review_b，合并前最后一道 review_b；计划、文档与长操作前审查前两轮 review_a 与 review_plan_cx 独立，Sol 不可用记原因。两轮未过由独立 judge 判，后续只用 review_a 复审。AWS 禁调用 Codex CLI。

<!-- AGENTMETARULES:END common-claude -->
