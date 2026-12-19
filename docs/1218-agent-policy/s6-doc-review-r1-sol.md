**审查不通过。共 8 项 finding，其中 3 项阻塞。** 主要问题是普通 Agent 派发的策略刷新范围被缩窄，独立 Claude 会话会拒收规则允许的 Workflow，以及关闭会话的判定可能误报成功。

`AUDIT_BASE=8a1e7f456c28b7aed65cb4527c471b1267c297f6`。审查范围为 `sub/S6` 的 `ad59878..8a1e7f4`，共两个提交、25 个文件。审查前后 HEAD 一致，porcelain 为空，`git diff --check` 退出码为 0。

## Findings

1. **blocking｜`rules/44.md`「派活前对齐（D8）」**  
   第 44 条把读取页面修订号的要求写成「每次经启动器派活前」，遗漏同会话的普通 `Agent` 派发。用户改表后，Claude 主会话按 `CLAUDE.md`「Claude Code 专属入口」直接派 `Agent`，若依第 44 条把同步理解为启动器专用，`agent_gate.py` 的 `denial()` 仍会用 `load_policy()` 读旧副本，导致下一次派发沿用旧模型或旧强度。D8 原文是「每次派活前读取对齐」「下一次派活即生效」。建议明确把普通 `Agent`、启动器和 Workflow 都列入有页面访问能力的 Claude 主会话的同步范围，并保留无页面访问能力时只能使用同步副本的局限。

2. **blocking｜`rules/39.md`「一次调用怎么走／Claude 侧」、`rules/claude/workflow.md`「`agent()` 的模型与强度按分工表」**  
   经 `claude-tui` 起独立 Claude 会话后，按 Workflow 专节用 `A("research_sum", …)` 做汇总，模板 `R()` 会从分工表取出 `sonnet`。但 `scripts/codex_call.py` 的 `claude_turn_result()` 对本轮每条 `workflow_agent` 都要求匹配 `"haiku"`，因此 `collect` 会报 `CLAUDE_CALL=FAIL reason=subagent_model`，合规汇总只留在 `report.unverified.md`。建议在 Workflow 使用说明和调用技能中明确当前限制，将含 Sonnet／Opus 汇总的 Workflow 放在主会话运行。

3. **blocking｜`docs/claude-calls-codex.md`「脚本接口／`close`」、`rules/39.md`「判定行」**  
   文档把 `CODEX_CLOSE=PASS` 定义为会话已正常关闭。按技能取完报告再执行 `close --call` 时，`scripts/codex_call.py` 的 `cmd_close()` 先保存 `closed_by_caller=True`，随后调用 `run_tmux(["kill-session", …])`，未检查返回码便打印 `CODEX_CLOSE=PASS`。调用者可能据此结束清理，实际会话仍存活。建议让文档将该行描述为已记录关闭请求并已尝试关闭。若要保留「已关闭」的判定含义，应由实现确认关闭结果。

4. **minor｜`docs/claude-calls-codex.md`「脚本接口」「判定行与原因名总表」「实现中的细化」**  
   现行接口仍展示 `run --role …`，`exit` 条目还指导改用同步 `run` 诊断。照做时，`scripts/codex_call.py` 的 `resolve_call_policy()` 会因缺 `--as` 报 `policy_role_required`。补上 `--as` 后，`check_args()` 的 `require_interactive()` 又会拒绝非交互命令。同一接口还把 `prompt_too_large` 写成仅 `tui` 触发，而 `cmd_claude_tui()` 也明确抛出该原因。建议将旧配方标为历史记录，现行诊断指向原始终端，并在原因表补上 `claude-tui` 的长度检查。

5. **minor｜`rules/39.md`「一次调用怎么走／发布在核验之后」、`docs/claude-calls-codex.md`「第二波：新入口验收」**  
   `ASYNC_PUBLISH` 摘要把「先写判定，再把正文改名为 `report.md`」写成通用顺序。沿 `claude-tui` → `collect`，`scripts/codex_call.py` 的 `verify_claude()` 在内存中算出 PASS 后，直接执行 `publish.write_text(...)`，之后才将判定写入 `call.json`。按正文文件出现和判定落盘的顺序消费产物，会得到与文档不同的结果。建议分别写明 Codex 的改名顺序与 Claude 的落盘顺序，两侧继续以收集后的核验判定为采信条件。

6. **minor｜`skills/codex-call/SKILL.md`「取结果、核验、关会话」**  
   技能把漏填 `agent_type: "explorer"` 列为排查 `subagent_model` 的常见原因。沿 Codex 派 Luna 后执行 `collect`，`scripts/codex_call.py` 的 `_walk()` 核对显式 `model`、`reasoning_effort`、`fork_turns` 及子会话实际记录。漏 `agent_type` 本身没有对应的判定分支。建议保留 `agent_type` 作为派发要求，并把故障排查指向实际模型、强度和 `fork_turns`。

7. **minor｜`rules/46.md`「实测与已知局限」、`docs/claude-calls-codex.md`「第二波：新入口验收」**  
   主会话沿验收摘要判断实测覆盖时，会把终端墙自愈和新旧对照都记为未测，并沿用 Claude 帮手正例尚未收回的描述。`/data/hongzefu/lab/1218-apl/evidence/probes.txt` 已有 `TERM_WALL=PASS … restarted=1 … color=1 … token_in_argv=0`、`COMPARE=PASS time_ratio=1.06 token_ratio=0.87 n=3`，以及对同一真实会话重新收取的 `CLAUDE_CALL=PASS subagents=1`。建议补录三项证据，注明终端墙实测使用 `341a8a7`，Claude 帮手正例来自 S2c 修复后的重收。

8. **minor｜`rules/29.md`「会话开在仓库外一层时当场切进去」、`rules/47.md`「开错了当场切进去」**  
   条文将 `next=` 的触发条件写成下一层恰有一个已接入规则的仓库。沿上层目录开工检查，`scripts/repo_guard.py` 的 `_next_onboarded_repo()` 只统计有 `.git` 条目的非隐藏实体子目录，先排除了以 `.` 开头的目录和目录软链。因此 `NOT_GIT` 不带 `next=` 也可能表示候选目录没有进入扫描。建议按实际候选范围描述触发条件，并将无 `next=` 表述为「未识别出唯一候选」。

## 其余核验

- `AGENTS.global.md` 全文与 `CLAUDE.global.md` 的 `common-global` 正文逐字一致，均为 2,826 字节。AWS 的 `gpt-6-astra` + `ultra` 固定覆盖和 AWS Claude 禁调 Codex CLI 均保留。D12 的自动确认、按键目标和 `TRUST_AUTO` 三态有源码及实测记录支持。
- 用户点名的七项已知局限在第 39 条、第 44 条及参考文档中均有记录。Claude 侧缺 `extra_turns` 也已在第 39 条和实测记录中明确。钩子的 D1–D5 分支与矩阵相符。`--as`、精确强度与策略版本钉住均有对应源码和验收证据。
- 指定测试未进入用例。默认 `python3` 尝试执行 `python3 -m pytest -q scripts/test_repo_guard.py`，退出码 1，末行为 `No module named pytest`。改用系统 Python 并关闭 pytest 缓存后仍退出 1，末行为 `FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/data/hongzefu/AgentMetaRules-hongzefu/.claude/worktrees/apl-S6']`。`NOT_GIT next=` 的结论来自固定提交的静态核对。

DOC_REVIEW=FAIL findings=8 blocking=3