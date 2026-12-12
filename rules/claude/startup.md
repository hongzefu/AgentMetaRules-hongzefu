# Claude Code · 启动、提交与交接

遇到环境或范围冲突，按[第 00 条](../00.md)停止受影响项。项目入口只显式导入一次 `@AGENTS.md`，导入不全先完整读该入口及命中的同版细则。接入项目按项目 `src=`，未接入查[全局适用索引](global.md)。

## 会话交接（`AGENTS.md` 第 27 条的 Claude Code 落地）

- **普通主检出开工第一条回复固定包含**：运行环境判定结论、`AGENTS.md` 第 29 条 `repo_guard.py start` 的三行判定行（`REPO_SYNC=…`、`PUSH_STATE=…`、`RULES_SYNC=…`，由 `SessionStart` hook 注入，原样照抄；hook 未注入时手动跑 `start`）及按第 29 条执行 `fix` 后的 `GUARD_FIX=…` 行。项目采用第 27 条时另报 `HANDOFF_READ=…` 判定行与接手摘要（自己任务的 `depends_on` 状态、`pending_decisions`、`next_steps` 第一条）。读到 `next_steps` 不等于开工令。
- **被其他会话的消息唤醒时不走开工流程（2026-10-20 新增）**：宿主以 `<cross-session-message>` 等形式送来的会话间消息不是新会话开工，不执行上一条的「接手摘要 → 开工」，只按 `AGENTS.md` 第 28 条「唤醒范围」答复并保持收信前状态（执行中继续、等待中保留全部句柄与 Monitor 继续等、停工与空闲答完即结束本轮）。
- **收尾最后一条回复固定包含**：`handoff:` commit sha、`HANDOFF_WRITE=…` 判定行、给下一会话转发的一句话「读 `docs/handoff/current.json`，从 `<sha>` 接续」。
- **句柄与 Monitor 绑定**：写进 `running_handles` / `long_tail` 的每份日志，在本会话里都必须已按 Monitor 节挂过监听；会话结束监听随之消失，下一会话按文件重新挂。
- **会话标识**：`owner.session` 填本会话的 `Claude-Session:` 链接（宿主在会话内可见，也是 commit trailer 的来源）。
- **auto-memory 只留指针**：不把任务状态写进 memory 文件，只写一行「状态看 `docs/handoff/current.json`」。
- **交接读写不挂 hook**：`SessionStart` 注入接手摘要、`SessionEnd` 记录退出状态的自动化未实测，暂不写进规则；交接读写都由会话按第 27 条手动完成。开工同步检查的 hook 是另一回事，见下节「hook 配置」。

## hook 配置（`AGENTS.md` 第 29 条的 Claude Code 落地，2026-10-19 新增）

- **挂法**：在每台机器的全局 `~/.claude/settings.json`（配置目录被 `CLAUDE_CONFIG_DIR` 改写的机器用该目录）**只合并 `hooks` 段，不动其他键**，写后用 `uv run --no-project python -c 'import json,sys;json.load(open(sys.argv[1]))' <settings.json>` 读回校验；新机器接入时一并配置（[`README.md`](../../README.md)「新机器接入」）。`<本机正本 clone>` 换成本机正本 clone 的绝对路径（仓库还没接入子模块时的兜底）：

  ```json
  "hooks": {
    "SessionStart": [{"hooks": [{"type": "command", "timeout": 60,
      "command": "s=\"$CLAUDE_PROJECT_DIR/.agentmetarules/scripts/repo_guard.py\"; [ -f \"$s\" ] || s=\"<本机正本 clone>/scripts/repo_guard.py\"; cd \"$CLAUDE_PROJECT_DIR\" && AMR_HOOK_JSON=1 uv run --no-project --quiet python \"$s\" start"}]}],
    "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "timeout": 30,
      "command": "s=\"$CLAUDE_PROJECT_DIR/.agentmetarules/scripts/repo_guard.py\"; [ -f \"$s\" ] || s=\"<本机正本 clone>/scripts/repo_guard.py\"; cd \"$CLAUDE_PROJECT_DIR\" && uv run --no-project --quiet python \"$s\" post-commit"}]}]
  }
  ```

- **SessionStart 未接入报警（2026-12-12 新增）**：`start` 命令前必须带 `AMR_HOOK_JSON=1 `（上面配置已含；旧配置只需在 `uv run` 前加这一段）。带上后脚本输出钩子 JSON：三行判定行原样放进 `hookSpecificOutput.additionalContext` 给模型；`RULES_SYNC` 为 `NO_SUBMODULE`／`NOT_ONBOARDED`（仓库根不是正本本身）时另带 `systemMessage`，宿主直接向用户显示「⚠ 本仓库 <仓库根> 未接入 AgentMetaRules……」及正本 `README.md` 接入入口，每次开会话都显示；JSON 模式设 45 秒总截止时间（钩子 timeout 60 秒），每次 git 调用用剩余预算作超时，预算不够时跳过剩余 fetch（记为 `FETCH_FAIL`／`fetch=fail`），本地检查超时输出 `GUARD_ERROR=`；异常与超时时仍输出合法 JSON，`GUARD_ERROR=` 行在 `additionalContext` 里。字段名依据官方 hooks 文档（https://code.claude.com/docs/en/hooks）。不带该变量时输出与原纯文本三行逐字节相同，手工调用和旧配置不受影响。Codex 侧没有该钩子，靠[第 29 条](../29.md)「未接入要提醒用户」由主代理在首条回复提醒。
- **SessionStart**：跑 `repo_guard.py start`，stdout 进入会话上下文；agent 第一条回复把 `REPO_SYNC`／`PUSH_STATE`／`RULES_SYNC` 三行原样照抄（见上节「会话交接」），仅普通主检出开工在读取同版第 29 条及判明授权后执行 `fix`，再按该条另核两个全局入口与技能。纯审计按第 19 条先锚定，钩子的既有产出不改变审计锚点。跨会话唤醒只按第 28 条答复。
- **PostToolUse**（匹配 Bash）：跑 `repo_guard.py post-commit`，从 stdin 读 hook 输入，只在命令匹配 `git … commit` 且有未推送 commit 时注入 `PUSH_STATE=AHEAD n=<n> branch=<b>` 提醒，agent 见到即按第 11 条裸 `git push`；子代理 worktree 分支（`worktree-agent-*`）与存在 `AGENTMETARULES_HOLD` 时不提醒。不匹配就立即退出，不做 fetch。
- **hook 不写仓库**：两个 hook 都只读（`start` 唯一的网络操作是 `git fetch`）；快进、补推、子模块更新、`self-apply`、提交推送全部放在 agent 可见、可停的 `fix` 步骤里做，避免会话一启动就在用户没看到的情况下改历史。脚本任何异常只输出一行 `GUARD_ERROR=`、退出码恒为 0，不阻断会话；不在 git 仓库里的目录只输出 `REPO_SYNC=NOT_GIT`。
- **Codex 无 hook**：Codex 按[第 29 条](../29.md)在普通主检出开工时手动跑 `start` 与 `fix`，每次 commit 后手动跑 `git status -sb`。
- **生效核实**：hook 只对之后新开的会话生效；`SessionStart` 以在一个**未接入**的 git 仓库里新开**交互**会话、界面出现 `SessionStart:startup says: ⚠ 本仓库 … 未接入 AgentMetaRules…` 为准（不用 `claude -p` 或纯文本 `REPO_SYNC=` 判定）。已接入仓库的钩子优先跑项目 `.agentmetarules` 里的副本，副本早于本改动时忽略 `AMR_HOOK_JSON`、照旧输出纯文本三行，属预期，子模块更新后自然改为 JSON；在 scratch 临时仓库造一个不推送的 commit，确认出现 `PUSH_STATE=AHEAD` 提醒即 `PostToolUse` 生效（判定行 `HOOK_LIVE=PASS host=<机器>`）。`SessionStart` 输出是否稳定注入、`CLAUDE_PROJECT_DIR` 是否总有值按官方文档设计，以此闸门实测为准。

## 机器级 settings（2026-12-11 新增）

- **开工检查与对齐**：普通开工时只读检查 `${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json`：`env.CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 与 `env.CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 均为 `"256"`、`worktree.baseRef` 为 `"head"`、`bashOutputMaxChars` 为 `2000`。任一不符即在保留其他内容的前提下对齐、读回，并在当轮汇报改了哪几项（用户 2026-12-11 授权，取代此前「先问用户」）。AWS 机器同样对齐这四个键（与型号无关）。检查命令（能看出字符串与数字的类型）：`jq -c '[.env.CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS, .env.CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS, .worktree.baseRef, .bashOutputMaxChars]' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json"`，预期输出 `["256","256","head",2000]`；对齐后用同一条命令读回，并确认仍是合法 JSON。生效时点按键区分：两项并发环境变量只对之后新开的会话生效；`worktree.baseRef` 设后当前会话即时生效；`bashOutputMaxChars` 以实际输出是否被截断为准（2026-12-11 Aspen 实测在已开的会话里也生效）。
- **Bash 输出上限**：Bash 单条输出上限为 2,000 字符（`bashOutputMaxChars`）。预计输出较长的普通命令用 `set -o pipefail; <命令> 2>&1 | tee <日志> | tail -c 1500`；需要理解全文时派只读探索代理读该日志。第 7 条管辖的运行命令仍用其日志写法与 `EXIT_CODE=`。规则要求当前责任人全文读取、逐项核对或原样交付的材料用 `Read` 或分段读全，不以摘要替代。

[迁移依据与历史记录](../../docs/decisions/legacy.md#claude-宿主专节)。
