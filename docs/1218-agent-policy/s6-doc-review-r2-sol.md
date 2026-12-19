**第二轮审查不通过。1 项阻塞，1 项次要。** 钩子模板的绝对路径占位可以按文档安装，但项目内的策略同步流程可能更新另一份副本，导致普通 Agent 和启动器在同一次派发中使用不同版本的分工表。

`AUDIT_BASE=2059527cafc20e7b55e5f26ebf2b9170673eeadc`，分支 `sub/S6`。审查范围 `8a1e7f4..2059527`，共 15 个文件。审查前后 HEAD 一致，porcelain 均为空，`git diff --check` 退出码为 0。

## Findings

1. **blocking｜A1／A4｜`rules/44.md`「派活前对齐」「派发钩子的安装与生效范围」、`skills/codex-call/SKILL.md`「定位启动器」「派活前：同步分工表」**  
   **问题与触发路径。** 按第 44 条把全局钩子装到本机正本，再在已接入子模块的 RoboMME 项目中按技能优先选择 `.agentmetarules` 里的启动器与同步脚本。页面改表后，`policy_sync.py write` 更新项目子模块里的副本。接着用普通 Agent 按新表派发带 `[role=…]` 的任务，钩子仍按正本里的旧表核对，可以拒绝已符合新表的派发。反过来，只更新正本也会让项目启动器继续解析子模块里的旧表。  
   **依据。** `templates/agent_gate.settings.json` 指向本机正本。`scripts/agent_gate.py` 从自身所在目录导入 `policy_sync`，而 `scripts/policy_sync.py` 的 `policy_path()` 默认按自身 `RULES_ROOT` 取副本，`cmd_write()` 也默认写入该路径。`scripts/codex_call.py` 的 `resolve_call_policy()` 则使用启动器所在检出的 `policy_sync`。  
   **建议。** 在安装和派发说明里明确钩子、同步命令、启动器及 Workflow 模板读取同一份策略的做法。用项目子模块路径复核一次页面修订后紧接着派普通 Agent 和启动器，两路都应读到新版本。

2. **minor｜B1｜`docs/claude-calls-codex.md`「三、脚本接口」**  
   **问题与触发路径。** 原因表已补 `claude-tui`，但同节的「参数检查」仍把提示词大小检查写成仅 `tui` 执行。按该节诊断 `claude-tui` 启动失败，会得到文档顺序未列出的 `prompt_too_large`。历史 `run --role` 示例也标错了拒绝原因，照抄该行会先得到 `policy_role_required`。  
   **依据。** `scripts/codex_call.py` 的 `cmd_claude_tui()` 在输入检查后检查完整提示词字节数。`check_args()` 先运行 `resolve_call_policy()` 检查 `--as`，之后才到 `require_interactive()`。  
   **建议。** 把提示词上限列入两种交互入口的检查顺序，并区分旧 `--role` 写法与带有效 `--as` 的非交互调用各自的拒绝原因。

## 逐项核对

| 项目 | 结论 |
|---|---|
| A1 | 已补齐普通 Agent、启动器和 Workflow 的同步时点，以及无页面访问时的局限。副本选择仍有阻塞，见 finding 1。 |
| A2 | 已按 `claude_turn_result()` 说明被派 Claude 会话的 Workflow 只接受 Haiku，含 Sonnet／Opus 汇总的 Workflow 放主会话运行。 |
| A3 | 已按 `cmd_close()` 将 PASS 解释为已记录并尝试关闭，实际退出以前后 `tmux ls` 为准。 |
| A4 | 模板、绝对路径替换说明及 `test_hook_settings_template` 静态一致。生效后的策略来源仍有阻塞，见 finding 1。 |
| B1 | 历史用法已标记，失败诊断已改看原始终端。两处参数说明仍需修正，见 finding 2。 |
| B2 | Codex 与 Claude 的落盘顺序均与 `publish_report()`、`verify_claude()` 一致，采信条件已写明。 |
| B3 | 已把排查指向模型、强度与 `fork_turns`，同时保留 `agent_type: "explorer"` 的派发要求。 |
| B4 | 已补录 `341a8a7` 的终端墙自愈、三组新旧对照及 S2c 修复后重收的 Claude 帮手正例，与 [probes.txt](/data/hongzefu/lab/1218-apl/evidence/probes.txt) 对应。 |
| B5 | 两处 `next=` 条件均与 `_next_onboarded_repo()` 的候选范围一致，无 `next=` 已写为未识别出唯一候选。 |
| B6 | 技能示例已要求展开为直接调用，函数和别名封装已列入已知局限，与 `launcher_invocations()` 的识别范围一致。 |
| B7 | 并发配置已改为 128，注明裁决 D3，并保留配置 32 时实测峰值 32 的口径。 |
| B8 | 本轮现行说明已区分钩子 D1–D5 与用户裁决编号。 |
| B9 | 已统一为按分工表单审，写入方与常规审查方同族时改用 `review_b`。 |

## 指定测试

在该 worktree 执行 `python3 -m pytest -q scripts/test_agent_gate.py scripts/test_repo_guard.py`，退出码 1，末行：

```text
/home/hongzefu/.local/share/uv/python/cpython-3.12.12-linux-x86_64-gnu/bin/python3: No module named pytest
```

为保持只读，两次运行均关闭了字节码写入和 pytest 缓存。改用系统 Python 重试亦退出 1，末行为 `FileNotFoundError: [Errno 2] No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/data/hongzefu/AgentMetaRules-hongzefu/.claude/worktrees/apl-S6']`。两次均未进入用例，钩子安装与生效范围的结论来自静态核对。

DOC_REVIEW=FAIL findings=2 blocking=1