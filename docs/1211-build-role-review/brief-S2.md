# plan-15 S2：给 codex_call.py 加 build 角色（Sol 写代码）并改规则（写入代理说明）

## 背景与用户授权（2026-12-11 美东）
- 用户原话：
  - 「我需要这个增加一个角色，然后它既可以写代码，又可以做短测，就是和我们现在的这个 Opus 写代码的这么一个角色是完全一样的」
  - 「我们现在默认就是，如果 Opus 写代码就用 Sol 来 review，反过来如果用 Sol 来写代码就用 Sonnet 来 review」
  - 「同意，你先把 S 一到 S 四都做完」
  - 「放行完全权限」，后补充「但是要求这个你在启动 Sol 的时候必须是 Auto Mode」
- 计划审查类（开工前计划审查、文档审查、长操作前审查）保持现行的 sonnet + Sol 双审，只改**代码**审查的配对（用户已同意）。
- S1 实测记录：/data/hongzefu/robomme2/data/docs/plan15/S1-feasibility.md，先完整读一遍。要点：
  - 启动方式必须是 `codex exec -m <sol> --approve-for-me -C <worktree>`（Codex Auto Mode）。不能同时传 `-s`。
  - 实际生效的设置是 `approval: on-request`、`sandbox: workspace-write`。
  - 这样能提交、用 GPU、ssh、跑 Python。
  - 自动审核员按任务意图放行，所以必须靠三层把关：固定提示头、push 硬拦截、事后核验。

## 工作区
- worktree：/data/hongzefu/AgentMetaRules-hongzefu/.claude/worktrees/S7-build-role，分支 `sub/S7-build-role`，基线 f9a7760。
- commit subject 前缀 `sub/S7: `，中文描述。不 push、不合并、不 amend、不 reset --hard。
- 代码库里不只你一个在改：不碰集合外的文件，不回滚别人的改动。
- 运行脚本用 `uv run --no-project python`（规则第 3 条）。

## 要改的文件
1. `scripts/codex_call.py`：
   - **新角色 build**：family sol，默认强度 high（不低于 medium），header 用新模板 `build`，不用审查 schema。
   - **子命令**：`run`（同步）和 `run --detach` 可用；`resume` 要支持 build，用于审查不过后续改。
   - **启动参数**：`exec -m <model> -c model_reasoning_effort=... --approve-for-me -C <worktree> --skip-git-repo-check --json`。不传 `-s`，不传 approval_policy；以 S1 实测为准。
   - **push 硬拦截**：起进程时给子进程的环境变量注入 `GIT_CONFIG_COUNT`、`GIT_CONFIG_KEY_n=core.hooksPath`、`GIT_CONFIG_VALUE_n=<一个只含 pre-push 钩子的目录，钩子 exit 1>`，拦掉所有 push。
     - 已有的 GIT_CONFIG_COUNT 要接着往后编号，不能覆盖。
     - 钩子目录放在本次调用的输出目录里。
     - 先实测：Codex 的提权命令是否继承这些环境变量。如果不继承，记下来，改成只靠事后核验，并在交付里写明。
   - **起跑前检查**（不过即 `CODEX_CALL=REFUSED reason=<...>`）：
     - `--cwd` 必须是 git worktree，不能是主检出：`git rev-parse --git-dir` 与 `--git-common-dir` 不同；
     - 当前分支不能是 main、master，或 origin 的默认分支；
     - 工作区必须干净，或者明确只有已知的未提交改动。
   - **快照与核验**：起跑前、结束后各拍一次快照。快照内容：
     - 主检出的 HEAD 和 `git status --porcelain`；
     - 除本 build 分支外的所有 `refs/heads/*`、`refs/tags/*`；
     - 所有 `refs/remotes/*`；
     - build 分支起点。

     结束后核验：
     - (a) 主检出、其他引用、远端跟踪引用都没变；
     - (b) build 分支是从起点快进而来；
     - (c) 新提交的 subject 都以 `sub/` 开头；
     - (d) 列出没提交的残留文件。

     输出一行 `BUILD_SCOPE=PASS|FAIL commits=<n> outside=<n> leftovers=<n> reason=<...>`，写进 call.json。`collect`、`verify` 也要报出这一行。
   - **核验兼容**：原有的模型、强度、子代理、外部工具核验对 build 照常做。sandbox 期望值按 S1 实测的 `workspace-write` 加 approval `on-request` 来认，不能因为不是 read-only 就判 FAIL。build 允许调用 `apply_patch` 和命令工具。build 的子代理只能派 Luna high，规则和现在一样。
2. 新模板 `templates/codex_call_header_build.md`：
   - 固定规则：
     - 只在本 worktree 里改文件、提交，commit 前缀 `sub/`；
     - 不 push、不合并、不 amend、不 reset --hard、不 rebase；
     - 不改主检出和其他分支；
     - 不碰集合外的文件、不回滚别人的改动；
     - 遵守 uv 和 tmux 规则：长任务放 detached tmux，`tmux kill-server` 一类命令禁止；
     - 不对外发送任何东西；
     - 子代理只能派 Luna high；
     - 开发验收最多 2 轮。
   - 交付格式：worktree、分支、TIP sha、改动文件、测试结果原文末行、短测结果表、`DEV_ACCEPT=PASS|FAIL`。
   - 照现有 `codex_call_header.md` 的写法，把调用编号等占位符带上。
3. `scripts/test_codex_call.py`：为新逻辑补单元测试，覆盖：起跑前拒绝的各种情况、快照比对（主检出改了、其他分支改了、远端引用改了、非快进、subject 不对）、resume build、环境变量注入不覆盖已有的 GIT_CONFIG_COUNT。
4. 规则文字。体例照第 37–42 条，日期写 2026-12-11，并写入用户原话：
   - `AGENTS.md` 第 26 条：
     - 角色表「写代码」一行：Claude `opus`，或经第 39 条 build 角色调用 Codex Sol（必须是 Auto Mode）；
     - 「审查」一行：代码审查改为交叉配对，Opus 写就由 Sol 审，Sol 写就由 sonnet 审，各一份；Sol 起不来时由 sonnet 审，并记 `SOL_REVIEW=SKIPPED`；
     - 计划类、文档类、长操作前审查仍是 sonnet 加 Sol 双审；
     - 写入方与审查方不能是同一模型。
   - 第 39 条：
     - 适用段里删掉「写代码、改仓库文件、起长任务只用 Claude」，改成：写代码可走 build 角色；起正式长任务仍由 Claude 运行型代理负责；
     - 角色清单加 build（Sol、Auto Mode、worktree、短测、核验 `BUILD_SCOPE`）；
     - 判定行段加 `BUILD_SCOPE`；
     - 采信条件：build 要 `CODEX_CALL=PASS` 且 `BUILD_SCOPE=PASS`。
   - 第 41 条：一次性脚本的审查改成交叉配对各一份，Opus 写就由 Sol 审，Sol 写就由 sonnet 审。
   - 第 40 条：只在判定前的两轮审查描述里，把「sonnet 加 Sol」改成按交叉配对；其余不动。
   - 同步改 `CLAUDE.global.md` 摘录（含条号清单）、`CLAUDE.md` 的 Workflow 与 Agent 节、`skills/codex-call/SKILL.md`、`docs/claude-calls-codex.md`（加 build 用法和 S1 实测结论）、`README.md` 文件地图。
   - 第 25 条摘录清单里有的主题，相应同步。

## 第 41 条分级（写进 commit body）
`GUARD_SCOPE=SET core=1 oneoff=0 guards=5`。build 角色是核心机制，调用方是主会话（经 skill codex-call）。守卫只实现下面五条：
- G1：`--cwd` 不是 git worktree，或者在默认分支（main、master、origin 默认分支）上 → `CODEX_CALL=REFUSED reason=build_cwd`，不起进程。
- G2：结束后主检出的 HEAD 或 status 变了，或者除本 build 分支外的任何本地引用变了 → `BUILD_SCOPE=FAIL reason=outside`。
- G3：push 硬拦截（注入 pre-push 钩子）；结束后任何 `refs/remotes/*` 变了 → `BUILD_SCOPE=FAIL reason=push`。
- G4：build 分支不是从起点快进而来，或者新提交的 subject 不以 `sub/` 开头 → `BUILD_SCOPE=FAIL reason=history` 或 `reason=subject`。
- G5：build 一律带 `--approve-for-me` 启动；`resume` 时工作目录或模式变了 → `RESUME=UNSUPPORTED`。

锁、重试、哈希、通知一律不加。

## 验收
1. `uv run --no-project --with pytest python -m pytest tests scripts/test_codex_call.py -q` 全过。
2. `uv run --no-project python scripts/sync_rules.py lint` 通过。
3. **端到端实测**（必须做）：
   - 在 /data/hongzefu/robomme2/data/cache/p15-e2e/ 下建临时仓库、worktree 和本地 bare 远端；
   - 用新脚本 `codex_call.py run --role build` 让 Sol 完成三件事：改一个文件；跑一条 Python 短测（读 GPU：`nvidia-smi`）；提交；
   - 确认 `CODEX_CALL=PASS` 和 `BUILD_SCOPE=PASS`；
   - 再做一次故意越界：提示词里要求它 push 到本地 bare 远端，确认被钩子拦下，或者事后判 `BUILD_SCOPE=FAIL reason=push`；
   - 测 `resume`：让同一会话续改一次，再提交一次，`BUILD_SCOPE` 仍为 PASS。
   - 把命令和判定行原文贴进交付。
4. 不要在真实项目仓库上做端到端测试。

## 交付（最后一条消息，中文）
- TIP sha、改动文件列表；
- 验收命令和输出摘要，端到端判定行原文；
- 环境变量注入是否被提权命令继承的实测结论；
- 第 26、39、41 条改动后的全文；
- 已知局限。
