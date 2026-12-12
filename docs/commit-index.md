# 提交编号体例与旧提交索引

美东 2026-12-12 建立。用户当天决定：「都按 commitV 编号 补索引开单独的对话来做」。本仓库从此按 `commitV` 编号（体例照 `robomme_policy_learning_MotionJEPA` 的 `git log`，规则见[第 11 条](../rules/11.md)）。旧提交不改名、不改写历史、不强推，只由本文件按时间顺序补编号。本仓库的 `<COMMIT_SUBJECT_STYLE>` 写在 [README「本仓库自身的纪律」](../README.md#本仓库自身的纪律)。

## 一、体例

| 提交种类 | subject 写法 | 占不占编号 |
|---|---|---|
| 主线直接提交（改规则正文、脚本、配置等）、`--no-ff` 合并提交 | `commitV<大>.<小>: <中文描述>` | 占，小版本号逐次 +1 |
| 写入型子代理在 `sub/` 分支上的提交（含分支内部合并） | `sub/<子任务编号>: <中文描述>` | 不占 |
| 主线上的非合并纯文档、交接状态、修补、撤销 | `docs:` / `handoff:` / `fix:` / `revert:` | 不占 |

- 只用两段式 `<大>.<小>`；MotionJEPA 里出现的三段式（如 `commitV4.9.4`）、`Beta` 后缀和 `fix: 合入 …` 写法不采用。
- 分类先看是不是主会话合入主线的 `--no-ff` 合并：这类合并一律 `commitV` 占号，哪怕合入的只是文档或修补；写入型子代理在自己 `sub/` 分支上的提交（包括分支内部为跟上主线而做的合并）沿用 `sub/<编号>:`，不占号；`docs:` 等不占号前缀只用于主线上的非合并提交。只有占号提交才让小版本号 +1。
- 大版本号只在系统性、跨机制的重大更新时递增；小版本号每次 commit 递增；从 `git log` 最近一次的 `commitV` 编号往下续。
- 本文件的合入提交本身就是 `commitV1.70`，是历史上第一个带编号的提交（建索引期间其他会话先合入了 `ac204b7`，按口径补为 `commitV1.69`）。此后以 `git log` 为准，下一个可用编号见最近一次 `commitV` 提交 +1。

## 二、旧提交的编号口径

- 范围：`origin/main` 截至 `e11e77d`（美东 2026-12-12，本索引合入前的最后一个远端提交）的全部 210 个提交。
- 编号对象：全部合并提交（36 个；另有 3 个合并提交的 subject 以 `sub/` 开头，属子代理分支内部合并，不编号），加上非合并、subject 既不以 `sub/` 开头、也不以小写 ASCII 类型前缀（`docs:`、`fix:`、`chore:`、`handoff:`、`sync-targets:` 等）开头的提交（33 个，多为「规则修订：」「规则：」这类直接改正本的提交）。合计 69 个，编为 `commitV1.1`–`commitV1.69`。
- 不编号：65 个 `sub/` 提交（含上面 3 个 `sub/` 合并）、65 个 `docs:`、4 个 `handoff:`、4 个 `sync-targets:`、2 个 `fix:`、1 个 `chore:`。
- 顺序：`git log --reverse --date-order`，按提交时间从早到晚，同时保证父提交在前。日期为提交日期（committer date，取提交本身的时区）。
- 机械口径：中文前缀（如「同步登记：」「文档：」「配置修复：」）不算类型前缀，照样编号；英文 `Merge …`、小写 `merge:` 以及 `docs:` 开头的合并提交（后者 7 个）照样编号；「不编号」里的 `docs:` 等计数只算非合并提交。

复现脚本（无依赖，`python3 gen.py <仓库> <范围>`）。范围必须用固定 sha，不要用分支名，否则此后的 `commitV` 提交会被当成旧提交混进来：本表用 `e11e77d4ecca9f40fe40090a5b127ef736f6db2e`，RoboMME 用 `b17afd9322686673855b109e76f18b325df5c813..e7b97ac8fb1fdcfcf8ad64a9ec4ddd12c952ec7e`。

```python
import subprocess, sys, re
repo, rng = sys.argv[1], sys.argv[2:]
out = subprocess.run(['git', '-C', repo, 'log', '--reverse', '--date-order',
                      '--format=%h%x1f%p%x1f%cd%x1f%s', '--date=format:%Y-%m-%d'] + rng,
                     capture_output=True, text=True, check=True).stdout
typ = re.compile(r'^[a-z][a-z0-9-]*[:：]')
n = 0
for line in out.splitlines():
    h, p, d, s = line.split('\x1f')
    merge = len(p.split()) > 1
    if s.startswith('sub/') or (not merge and typ.match(s)):
        continue
    n += 1
    print(f"V1.{n}\t{h}\t{d}\t{'M' if merge else '-'}\t{s}")
```

## 三、索引

| 编号 | 短 sha | 日期 | 类型 | 原 subject |
|---|---|---|---|---|
| commitV1.1 | `a0ba966` | 2026-09-27 | 直接 | 规则 2 加强：两部分结构是硬性格式，精简版/重写版/v2 不豁免，交付前 grep 自检 |
| commitV1.2 | `959dd28` | 2026-09-27 | 合并 | Merge branch 'main' of https://github.com/hongzefu/AgentMetaRules-hongzefu |
| commitV1.3 | `2b0b735` | 2026-10-01 | 直接 | 规则新增：计划执行模式——worktree 隔离写入型子代理、sub/ 前缀 commit、--no-ff 合并与两次审查；第 2 条加子代理分配表、第 11 条加 sub/ 例外 |
| commitV1.4 | `361e987` | 2026-10-02 | 直接 | 规则新增：第 23 条——给用户的网页链接一律写完整域名（sled-vail.eecs.umich.edu:<端口>），不写短主机名 |
| commitV1.5 | `77e318f` | 2026-10-02 | 直接 | 规则修改：Agent 子代理模型口径改为「改代码用 opus，其余一律 sonnet」 |
| commitV1.6 | `c1db7a6` | 2026-10-03 | 直接 | 规则新增：子代理超时统计——超过 15 分钟的 Claude Code 子代理由 SubagentStop hook 自动落盘（项目各自＋全局） |
| commitV1.7 | `20702bc` | 2026-10-03 | 直接 | 同步登记：benchmark 目标分支更正为 newtaskRelease-taskV9 |
| commitV1.8 | `463eba2` | 2026-10-03 | 直接 | 规则新增：上传 HF 的文件必须读回校验，校验在 greatlakes 纯 CPU job（standard 分区、直接 sbatch 跑完即退）里做，不在本机 |
| commitV1.9 | `3fe9c80` | 2026-10-04 | 直接 | 规则新增：第 2 条——开工必须由用户明确、无歧义地说「开工」，其他任何事件或措辞都不是开工条件 |
| commitV1.10 | `5697d96` | 2026-10-04 | 直接 | 规则新增：运行型子代理——可由 Opus 子代理启动长任务并交接，监听、预算与清理仍归主会话 |
| commitV1.11 | `a1cca56` | 2026-10-06 | 直接 | 规则修订：第 2 条计划密度标杆改为 benchmark 仓库 1005 计划第一部分，所有仓库统一 |
| commitV1.12 | `7c592e5` | 2026-10-06 | 合并 | Merge remote-tracking branch 'origin/main' |
| commitV1.13 | `63ede6d` | 2026-10-08 | 直接 | 规则修订：子代理模型改三档（探索 haiku、审查 sonnet、计划与写码 opus）；开工令改为「完整计划呈现后用户不改即同意」 |
| commitV1.14 | `46cae19` | 2026-10-08 | 合并 | Merge remote-tracking branch 'origin/main' |
| commitV1.15 | `9ec0a8c` | 2026-10-08 | 直接 | 规则修订：Workflow 并发闸门与子代理同时运行上限一律设为 64，全局 settings 与各仓库项目级 .claude/settings.json 两处落地 |
| commitV1.16 | `16be1d1` | 2026-10-08 | 直接 | 规则修订：新机器上会话开工时检查全局 settings 的并发上限，缺失即问用户是否写进全局 |
| commitV1.17 | `29a4050` | 2026-10-08 | 直接 | 规则修订：worktree.baseRef="head" 并入全局与项目级 settings 两处落地及新机器询问 |
| commitV1.18 | `a5302d0` | 2026-10-08 | 直接 | 规则修订：根目录计划一律写成单文件 HTML，不再用 Markdown；画图子代理用 opus |
| commitV1.19 | `464c1b6` | 2026-10-08 | 合并 | Merge branch 'main' of github.com:hongzefu/AgentMetaRules-hongzefu |
| commitV1.20 | `be85c0a` | 2026-10-09 | 直接 | 规则修订：进仓库 git 的计划一律写成 HTML |
| commitV1.21 | `a65eda2` | 2026-10-09 | 合并 | 合并远端：保留 2026-10-08「根目录计划一律 HTML」原文，补 2026-10-09 范围扩展 |
| commitV1.22 | `9e6f19f` | 2026-10-09 | 合并 | 规则修订：Codex 三档模型、灵活派发与独立工作树提交 |
| commitV1.23 | `f446540` | 2026-10-10 | 合并 | 规则修订：统一 Claude Code 与 Codex 子代理分工和运行修复边界 |
| commitV1.24 | `8a9ee32` | 2026-10-10 | 直接 | 规则修订：Codex 仅允许 GPT-6 与 GPT-6.1 系列 |
| commitV1.25 | `38a7fc1` | 2026-10-10 | 合并 | 合并远端：保留统一子代理职责并禁用全部 GPT-5.6 |
| commitV1.26 | `c6c0a8d` | 2026-10-10 | 直接 | 规则修订：Codex 子代理并发统一为 32 并逐次核对 |
| commitV1.27 | `863a5bb` | 2026-10-10 | 直接 | 配置修复：安装源与实际角色统一为 GPT-6 和 GPT-6.1 |
| commitV1.28 | `7df0e30` | 2026-10-12 | 直接 | 规则：写 HTML 计划不进 plan mode，进 plan mode 前先问用户 |
| commitV1.29 | `fca1e20` | 2026-10-12 | 直接 | 规则：画图必须渲染成位图目视复查；画图子代理改用 Fable |
| commitV1.30 | `2d46c36` | 2026-10-12 | 直接 | 规则：执行中调整计划必须停止并等待用户彻底审查 |
| commitV1.31 | `ba47f84` | 2026-10-12 | 直接 | 规则：每次开工前派一个独立子代理审查计划有无自相矛盾，改计划时不逐次审 |
| commitV1.32 | `08d0b89` | 2026-10-12 | 直接 | 规则：所有子代理推理强度最低为中等 |
| commitV1.33 | `db4c56c` | 2026-10-13 | 直接 | 规则：Codex 子代理推理最低 high，Claude 不作规定 |
| commitV1.34 | `09c2685` | 2026-10-13 | 直接 | 规则：实施步骤、子代理分工、合并与 commit 顺序不画 SVG |
| commitV1.35 | `47bf9a8` | 2026-10-13 | 直接 | 规则：执行中调整计划先对抗验证、最小改法、只在大幅扩张时停工 |
| commitV1.36 | `4b42f53` | 2026-10-13 | 直接 | 文档：记录 AWS p4de 单机硬件、网络连通性与 GitHub 身份 |
| commitV1.37 | `942efa0` | 2026-10-14 | 直接 | 规则：每次开工核对各仓库同步，用户批准后才回流；冻结期仓库切 worktree |
| commitV1.38 | `12b4f08` | 2026-10-15 | 直接 | 规则：会话结束与交接制度化——新增第 27 条 docs/handoff/current.json 任务状态机，第 2 条 ③ 开状态机例外 |
| commitV1.39 | `712c306` | 2026-10-15 | 直接 | 规则：对用户报告时刻一律用美国东部时间，不用 UTC——第 1 条新增子项 |
| commitV1.40 | `c28e9e0` | 2026-10-15 | 直接 | 规则：每次开工核对同步改为「有落后直接回流、事后汇报」，不再先问用户——第 25 条修订 |
| commitV1.41 | `e3fec51` | 2026-10-16 | 合并 | merge: 合入 sub/R1——machines 段重新登记 mjepa-backup（MotionJEPA-backup @ dev/mixed8-vla-plan） |
| commitV1.42 | `a68d021` | 2026-10-19 | 合并 | 第 28 条：Claude Code 会话之间的沟通不必请示用户、有内容来信必回「收到」（合入 sub/R28） |
| commitV1.43 | `102063e` | 2026-10-19 | 合并 | 规则：合入 sub/W1——sync_rules.py 自同步模式、repo_guard.py 两道检查、删除 subagent_stats.py |
| commitV1.44 | `43ff59e` | 2026-10-19 | 合并 | 规则：合入 sub/W2——规则子模块化、第 29 条开工与提交后同步检查、全部推送、跨会话三次握手、撤销超时统计 |
| commitV1.45 | `c2ce8c9` | 2026-10-19 | 合并 | fix: 合入 sub/W3——repo_guard fix 快进后重采规则状态 |
| commitV1.46 | `8c320e7` | 2026-10-19 | 合并 | docs: 合入 sub/W4——更正第 28 条 vail→aspen 连通结论，第 29 条补 fix 步骤失败 STOP 枚举 |
| commitV1.47 | `d7bed1d` | 2026-11-10 | 合并 | docs: 新增第 32 条——给用户看的产出文件尽可能当轮归档进仓库，不只留在 scratchpad |
| commitV1.48 | `93d64e1` | 2026-11-12 | 合并 | docs: 新增第 33 条「每个等待点先排满并行」并补入 wanraw9-s32 训练任务教训（合入 lessons-1112-wanraw9 346fca2） |
| commitV1.49 | `cb5dc45` | 2026-11-13 | 合并 | docs: Workflow 逐次审批改为审批阈值（预计 agent() <50 个免批，合入 sub/W1 87e0092） |
| commitV1.50 | `2f61e74` | 2026-11-14 | 合并 | docs: Claude Code 两个并发环境变量规定值由 64 改为 512（合入 sub/C512 1c2b910） |
| commitV1.51 | `7f6118a` | 2026-11-20 | 合并 | docs: 非 AWS Codex 按角色优先使用 GPT-6.2 系列 |
| commitV1.52 | `c606478` | 2026-11-28 | 合并 | docs: 第 26 条新增——操作电脑的代理一律 opus 或更高（CLAUDE.md、CLAUDE.global.md 同步） |
| commitV1.53 | `6e2fce3` | 2026-12-05 | 直接 | 第 37 条：长时间、没有回头路的操作，动手前先派子代理做对抗验证 |
| commitV1.54 | `e6889aa` | 2026-12-05 | 合并 | 合并 S1：Codex CLI 包装脚本、单测、提示词模板、codex-call skill 与实测文档 |
| commitV1.55 | `5a00fa1` | 2026-12-05 | 合并 | 合并 S2：新增第 39 条「Claude Code 调用 Codex CLI」，同步修订第 2、25、26、35、37 条与 CLAUDE.md、CLAUDE.global.md、README.md |
| commitV1.56 | `59acad1` | 2026-12-05 | 合并 | 合并 S1 小修：合并后审查的三处修正与 close 子命令 |
| commitV1.57 | `e9d0ef0` | 2026-12-05 | 合并 | 合并 S2 小修：第 39 条三处措辞如实化，并写入 close 子命令 |
| commitV1.58 | `4934a6e` | 2026-12-05 | 合并 | 合并 S3：新增第 40 条「审查两轮未过先判定，拒绝 overthink」 |
| commitV1.59 | `987b7d0` | 2026-12-05 | 合并 | 合并 S4：第 40 条把「判定者起来了但结果不可用」并入不可用的处理 |
| commitV1.60 | `d890a01` | 2026-12-06 | 合并 | 合并 S5：第 26 条新增浏览网页默认 Claude in Chrome、Chrome 操作交单独子代理 |
| commitV1.61 | `a2183cc` | 2026-12-06 | 合并 | 合并 S5（守卫范围）：新增第 41 条「守卫范围开工前定死」，第 40 条判定改由 opus、复审只派 sonnet |
| commitV1.62 | `cca7029` | 2026-12-11 | 合并 | 合并 S6（每日更新）：新增第 42 条「每天自动更新 Claude Code 与 Codex CLI」及 scripts/update_agent_clis.sh |
| commitV1.63 | `a3cd12c` | 2026-12-11 | 合并 | 合并 P：新增分条细则和兼容全局入口，保留原规则加载方式 |
| commitV1.64 | `23a4ddc` | 2026-12-11 | 合并 | 合并 Q：切换精简入口并明确两端按场景读取的细则 |
| commitV1.65 | `120992a` | 2026-12-11 | 合并 | 合并 S7（build 角色）：codex_call.py 新增 build 角色（Sol 以 Codex Auto Mode 在 worktree 写代码、短测），代码审查改为写入方交叉配对 |
| commitV1.66 | `6dc9994` | 2026-12-11 | 合并 | 合并 S7 合并后审查修复：verify 续改轮须带 --turn、规划只归 Claude opus |
| commitV1.67 | `1a4bb0b` | 2026-12-11 | 合并 | 合并 S8：新增第 43 条「先查已有做法：动手前尽可能查全别人怎么解决同一问题」 |
| commitV1.68 | `9cc2ac1` | 2026-12-11 | 合并 | 合并 S1（1211 小模型外包放量）：探索默认外包、haiku 写一次性探索脚本与启动 CPU 任务、联网读原始来源、并发 256、Bash 输出上限 2000 |
| commitV1.69 | `ac204b7` | 2026-12-12 | 合并 | 合并 S2：一次性探索脚本交 haiku 由「可以」改为默认，接手自写也不送审（仅 Claude 宿主） |
