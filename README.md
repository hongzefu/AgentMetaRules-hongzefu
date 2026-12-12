# AgentMetaRules-hongzefu

hongzefu 名下所有仓库通用 agent 工作规则的**单一真源**。与具体项目无关的条目——`AGENTS.md` 第 0–42 条（第 20 条仅 Codex；第 26 条统一两宿主子代理职责并保留 Harness 生命周期差异）、`CLAUDE.md`（Claude Code 的 Agent 子代理与 Workflow、Monitor、Skill、plan mode）与 `greatlakes.md`（占位 job 口径的集群规约）——在这里合成三份正本，外加各机器全局 `CLAUDE.md` 摘录块的正本 `CLAUDE.global.md`（2026-10-16 起，第 4 份）；项目专属内容一律不收，只留占位符与各仓库实际取值对照表。

各项目仓库自带三份正本通用块的**逐字副本**（用 `AGENTMETARULES` 标记圈出，标记外写项目专属内容），平时只在项目仓库内读写规则。2026-10-19 起副本的来源是各仓库自带的子模块 `.agentmetarules/`（指向本仓库 `main`）：每次开工由 `AGENTS.md` 第 29 条的 [`scripts/repo_guard.py`](scripts/repo_guard.py) 把子模块更新到最新、用 [`scripts/sync_rules.py`](scripts/sync_rules.py) `self-apply` 写回根目录规则文件，并与子模块指针同一个 commit 提交推送；本仓库只直接回流各机器的全局 `CLAUDE.md`（`--repo global-claude`）。用户 2026-09-26 原话：「每个仓库都要有一份agentsmd greatlake md等等 AgentMetaRules只负责每次同步的时候检查一下 平时只在仓库内交互 不要每次都读github太麻烦了」。

## 文件地图

| 路径 | 内容 |
|---|---|
| [`AGENTS.md`](AGENTS.md) | **正本 1**：通用规则第 0–42 条，末尾附录 A 占位符表、附录 B 四仓库实际取值、附录 C 规则来源。通用块 = 「强制规则（最高优先级）」到附录 A 表末，标记名 `common-agents`（第 0 条与附录 B/C 在块外） |
| [`CLAUDE.md`](CLAUDE.md) | **正本 2**：Claude Code 独有操作（`@AGENTS.md` 导入；Agent 一次性按批交回、独立 worktree 修改与起跑交接、Workflow 审批阈值（<50 免批）、Monitor、会话交接、hook 配置、Skill、plan mode）；模型、角色与授权统一引用 `AGENTS.md` 第 26 条。通用块 = `@AGENTS.md` 行之后到文末，标记名 `common-claude` |
| [`greatlakes.md`](greatlakes.md) | **正本 3**：GreatLakes Slurm 提交规约通用部分（认证 / 占位 job 与资源约束 / 路径 / venv / ControlMaster 流程 / Okta / 占位 job 与运行器骨架 / job array / PENDING 读法 / 放行制度 / 算力使用规则）。通用块 = H1 标题之后到文末，标记名 `common-greatlakes` |
| [`CLAUDE.global.md`](CLAUDE.global.md) | **正本 4**（2026-10-16）：各机器全局 `CLAUDE.md`（`$CLAUDE_CONFIG_DIR/CLAUDE.md`）里 `common-global` 块的正本——第 1、3、7、11、26、28、29、30、31、32、33、34、35、36、37、38、39、40、41、42 条与 `CLAUDE.md` Agent／Monitor／hook 节的自包含摘录（语言、子代理派发政策、跨会话沟通、uv、tmux、Monitor、git 纪律、开工与提交后的同步检查、对外发送确认、产出归档、调用 Codex CLI 等），给未接入正本的目录兜底；改被摘录的条目时同一 commit 同步改它。通用块 = 文件内唯一标记对，标记名 `common-global`；目标名 `global-claude` |
| [`sync-targets.json`](sync-targets.json) | 同步目标清单（2026-10-19 起各项目仓库改用子模块来源，迁移完一个删一个条目，最终只保留 `global-claude` 与 `machines` 段的正本 clone／全局配置路径；下面是迁移前的登记）：正本（canon）与三个项目仓库 benchmark（`robomme_benchmark_MotionJEPANewTask` @ `newtaskRelease-v5`）、policy（`robomme_policy_learning_MotionJEPA` @ `v2-motionmem`）、mjepa（NFS 上的 `MotionJEPA` @ `v6.1.2-awsNoSlurm`）、newtask-v3（sled-aspen 本机 `robomme_benchmark_newtask-v3-MotionJepa1006` @ `newtask-v3-MotionJepa1006`，只接 `AGENTS.md` / `CLAUDE.md` 两份，无集群访问不接 `greatlakes.md`；2026-10-06 接入）的路径与分支；2026-10-16 起另有 `global-claude`（本机全局 `CLAUDE.md`，路径 `$CLAUDE_CONFIG_DIR`，只接 `common-global`）与顶层 `machines` 段（按 `hostname` 最长前缀选用，按目标名覆盖 `canon` 与各目标 `path`／`branch`、登记机器专属目标、`path: null` 删除本机没有的目标；AWS p4de `ip-10-242-11-177` 已登记：policy / mjepa / mjepa-backup / newtask-v3 四个 `/scratch/hongze` 检出 + `~/.claude-personal`；mjepa-backup 为 2026-10-16 为 mixed8 VLA 计划新建的 MotionJEPA 第二份检出 `MotionJEPA-backup` @ `dev/mixed8-vla-plan`） |
| [`scripts/sync_rules.py`](scripts/sync_rules.py) | 标记块同步器：`check`（只读比对，末行 `SYNC_SUMMARY=PASS\|FAIL`）、`apply`（只替换标记块并写入 `src=` / `blob=`）、`transform`（对任意版本的文件内容做同一变换）、`blocks`（列出正本通用块）、`lint`（正本标记自检）；块名四个（含 `common-global`），路径支持 `~` 与 `$VAR`（`CLAUDE_CONFIG_DIR` 未设时取 `~/.claude`），`MACHINE=` 判定行报本机选用的 `machines` 键，`AGENTMETARULES_MACHINE=<键>` 可强制 |
| [`scripts/repo_guard.py`](scripts/repo_guard.py) | 开工与提交后的同步检查（`AGENTS.md` 第 29 条，2026-10-19）：`start`（只读，输出 `REPO_SYNC`／`PUSH_STATE`／`RULES_SYNC` 三行，由 `SessionStart` hook 调用）、`fix`（快进、补推、接入并更新子模块、`self-apply`、同一 commit 提交推送，末行 `GUARD_FIX=PASS\|STOP`）、`post-commit`（`PostToolUse` hook 调用，有未推送 commit 时注入提醒）；`sync_rules.py` 另有 `self-check`／`self-apply`（`--root <仓库根>`，正本取 `<根>/.agentmetarules`） |
| [`scripts/land_rules_commit.py`](scripts/land_rules_commit.py) | 把规则同步落到带在途工作的仓库：远端侧用 git plumbing 生成只含规则文件的提交，本地侧做合并提交，不暂存、不覆盖在途改动 |
| [`scripts/rehearse_land.sh`](scripts/rehearse_land.sh) | `land_rules_commit.py` 的落地演练脚本（先演练、再真落地） |
| [`scripts/onboard/`](scripts/onboard/) | 首次接入夹具：每个仓库一份 `<repo>.json` 与 head/tail 夹具，按稳定锚点切出标记块位置；写法见目录内 README |
| [`scripts/gl_submit.py`](scripts/gl_submit.py) | 通用提交器：两版合并，`GL_REPO` / `GL_SSH_ALIAS` / `GLUSER` / `GL_CONNECT_LOG` / `GL_PUSH_SENTINEL` 参数化，push 修法三条齐全，ControlPersist 口径 30d |
| [`scripts/update_agent_clis.sh`](scripts/update_agent_clis.sh) | 每日更新 Claude Code CLI 与 Codex CLI（`AGENTS.md` 第 42 条，2026-12-11）：aspen、vail 用户 crontab 每天美东 04:37 调用；日志 `~/.local/state/agent-update/<日期>.log`，末行 `AGENT_UPDATE=PASS\|FAIL …`；不杀、不重启任何会话 |
| [`skills/greatlakes-usage/`](skills/greatlakes-usage/) | 全局 skill `greatlakes-usage` 正本（`SKILL.md`、`check_usage.py`、`gl_master.py`、`gl_connect.py`），已修正 14d / 8h / paramiko 等过期口径，安装到 `~/.claude/skills/greatlakes-usage/` |
| [`templates/AGENTS.project.md`](templates/AGENTS.project.md) | 新项目 `AGENTS.md` 骨架：头部构成说明 + 第 0 条判据表 + `common-agents` 空标记块 + 项目专属规则 + 按条号覆盖项 + 占位符取值 + 项目 scope + 规则来源与未采用清单 |
| [`templates/CLAUDE.project.md`](templates/CLAUDE.project.md) | 新项目 `CLAUDE.md` 骨架：`@AGENTS.md` + `common-claude` 空标记块 + 项目专属补充 |
| [`templates/greatlakes.project.md`](templates/greatlakes.project.md) | 新项目 `greatlakes.md` 骨架：`common-greatlakes` 空标记块 + 项目专属（放行记录 / 现成脚本 / 实测表） |
| [`templates/hold_job.sbatch`](templates/hold_job.sbatch) | 48 h 占位 job 骨架：1 GPU、`--gpu_cmode=shared`、默认 1 CPU / 24G、正文 `sleep infinity`；头注写 ManiSkill 多 worker 变体、JobID 清单与按清单 `scancel` |
| [`templates/run_in_hold.sh`](templates/run_in_hold.sh) | 经 `srun --jobid --overlap --exact` 塞进占位 job 的运行器骨架：计算节点判定 fail-fast + 日志三件套 + `trap cleanup EXIT` + `EXIT_CODE=` |
| [`templates/run_long_task.sh`](templates/run_long_task.sh) | detached tmux + 日志三件套 + `EXIT_CODE=` |
| [`templates/monitor_filter.sh`](templates/monitor_filter.sh) | Monitor 行缓冲过滤管道 |
| [`templates/CLAUDE.global.md`](templates/CLAUDE.global.md) | 新机器全局 `CLAUDE.md` 骨架（2026-10-16）：「本机专属」占位清单 + `common-global` 空标记块；复制到 `$CLAUDE_CONFIG_DIR/CLAUDE.md`，填本机专属后 `apply --repo global-claude` |
| [`templates/CLAUDE.global.macbook.md`](templates/CLAUDE.global.macbook.md) | MacBook 全局 `~/.claude/CLAUDE.md` 骨架：macOS 单机、无集群、`brew install tmux` 等本机专属 + `common-global` 空标记块（2026-10-16 改为标记块接入；此前自包含抄录的 uv / tmux / Monitor 三块已并入 `CLAUDE.global.md`） |
| [`templates/review_scope.md`](templates/review_scope.md) | 审查范围声明（`AGENTS.md` 第 41 条，2026-12-06）：派任何审查者时原样附在提示词末尾 |
| [`templates/codex_call_header_build.md`](templates/codex_call_header_build.md) | `scripts/codex_call.py` build 角色的固定头（`AGENTS.md` 第 39 条，2026-12-11）：Sol 以 Auto Mode 在独立 worktree 里写代码、短测、`sub/` 提交，不 push 不合并；交付格式末行 `DEV_ACCEPT=PASS\|FAIL` |
| [`docs/sources.md`](docs/sources.md) | 溯源：每条规则来自哪个仓库的哪一节；日期沿革表 |
| [`docs/merge-decisions.md`](docs/merge-decisions.md) | 四仓库版本冲突与机制取舍（A–R）与口径统一清单 |
| [`docs/excluded.md`](docs/excluded.md) | 明确不收的项目专属内容（按仓库列） |
| [`docs/maniskill-multiprocess.md`](docs/maniskill-multiprocess.md) | ManiSkill / robomme 多进程与多 worker 生成的实测经验：`mplib` 墙钟预算导致的不可复现、跨架构不变量、夹爪元素与末段错位陷阱、官方比较器边界、吞吐、容差校验结论（2026-09-22） |
| [`docs/machine-aws-p4de.md`](docs/machine-aws-p4de.md) | AWS `p4de.24xlarge` 单机（各项目环境 B）的硬件、存储、网络连通性实测，以及 GitHub 必须用 `~/.ssh/id_ed25519_hongzefu`（默认 key 属他人）的落地方式（2026-10-13）；2026-10-22 新增 AWS Codex 全部 Astra + ultra、禁止回退的专属政策与配置核验 |
| [`docs/codex-app-ssh-multiagent.md`](docs/codex-app-ssh-multiagent.md) | Codex SSH App 新任务 16 个子代理实测及第 17 个容量拒绝记录；V2 多代理工具集与空闲代理自动卸载（2026-09-26） |
| [`docs/codex-aspen-gpt56-roles.md`](docs/codex-aspen-gpt56-roles.md) | 非 AWS Codex 的同角色模型优先级（GPT-6.2 → GPT-6.1 → GPT-6）及 Aspen 迁移记录；AWS 专属规则和历史验收见该文档 |
| [`docs/codex-ssh-update.md`](docs/codex-ssh-update.md) | Codex SSH App 更新、常驻后端切换及桌面模型菜单验证记录（2026-10-01） |
| [`docs/subagent-claude-vs-codex.md`](docs/subagent-claude-vs-codex.md) | Claude Code 与 Codex 统一角色政策、各自 Harness 生命周期及带日期官方依据／历史实测对照（2026-10-10 规则修订，非新实测） |
| [`docs/1206-guard-scope-experiment/`](docs/1206-guard-scope-experiment/) | `AGENTS.md` 第 41 条的对照试验归档（2026-12-06）：同一份审查材料加不加范围声明时 Sol 的 finding 数对照，提示词、报告与调用清单 |
| [`codex/aspen/agents/`](codex/aspen/agents/) | Aspen 六角色配置文件，五个 Sol 角色仍绑定 `gpt-6.1-sol`，探索角色绑定 `gpt-6-luna`；调用时按第 26 条显式选择并核验 |

## 来源锚定

「最新分支」= 各仓库最近一次提交所在分支，2026-09-18 查定。所有正文逐字取自这些 commit 的文件；冲突取舍与参数化见 `docs/`。

| 仓库 | 分支（现名） | 取文 sha | 提交时间 (UTC) | 取用文件 |
|---|---|---|---|---|
| [robomme_policy_learning_MotionJEPA](https://github.com/hongzefu/robomme_policy_learning_MotionJEPA) | `v2-eval-0917` | `5a746c6cc1cb16536d49b33466404fc0a1d19805` | 2026-09-18 16:45 | AGENTS.md、CLAUDE.md、greatlakes.md、scripts/training/gl_submit.py、external-assets-lock.md、env-b-aws-replication.md |
| [robomme_benchmark_MotionJEPA](https://github.com/hongzefu/robomme_benchmark_MotionJEPA) | `PolicyEvalThirdParty-v2-eval-0917` | `b4e97f22fe007078e297205898c07c1acbc69165` | 2026-09-18 06:42 | AGENTS.md（强制规则节、全局执行规则、日志模板、6 条通用日志教训）、CLAUDE.md |
| [robomme-eval-GL](https://github.com/hongzefu/robomme-eval-GL) | `v2-vail-eval-0917` | `d4aeff7b64d364c49552383ae1b36334e7f6b4d3` | 2026-09-18 03:27 | AGENTS.md、CLAUDE.md、README.md、scripts/gl_smoke.sbatch |
| [MotionJEPA](https://github.com/hongzefu/MotionJEPA) | `v6.1.2-awsNoSlurm` | `4098a98fb5b81de7207a292366c204c5aca642b5` | 2026-09-14 21:50 | AGENTS.md、CLAUDE.md、greatlakes.md、scripts/train-script-hongzefu/gl_submit.py |
| 本机 `~/.claude/` | — | — | 2026-09-18 快照 | CLAUDE.md（全局）、greatlakes.md 副本、skills/greatlakes-usage/ |

**2026-09-26 复查注记**（取文 sha 不变，只更新分支现状）：

- policy 分支 `v2-vail-eval-0917` 已改名 `v2-eval-0917`，benchmark 分支 `PolicyEvalThirdParty-v2-vail-eval-0917` 已改名 `PolicyEvalThirdParty-v2-eval-0917`；改名不改 sha（仍是 `5a746c6c` / `b4e97f22`），上表已写现名。
- robomme-eval-GL 的 `v2-vail-eval-0917` **未改名**（仍 `d4aeff7b`），但其工作副本 `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/robomme-eval-GL` 已于 2026-09-18 清空归档，清理记录在同级目录 `robomme-eval-GL-cleanup-20260918T032848Z/`；回查原文以 GitHub 上该 sha 为准。
- MotionJEPA `v6.1.2-awsNoSlurm` 分支现 HEAD `bc1523a3`；取文 sha `4098a98f` 仍是其祖先，上表取用文件在两者之间未变。
- policy 另有分支 `v2-eval-0918-motion`（`ba52d79a`）改过 `AGENTS.md`，其增量**尚未回收**进正本。

## 接入新项目（三步）

1. 复制三份 [`templates/AGENTS.project.md`](templates/AGENTS.project.md)、[`templates/CLAUDE.project.md`](templates/CLAUDE.project.md)、[`templates/greatlakes.project.md`](templates/greatlakes.project.md) 到项目根目录，改名为 `AGENTS.md` / `CLAUDE.md` / `greatlakes.md`（不上集群的项目可不要 `greatlakes.md`，并在「规则来源」段写明）。填第 0 条判据表与占位符取值（对照正本 `AGENTS.md` 附录 A/B）；需要偏离正本的条目写进标记外的「对正本的覆盖项（按条号）」，标记块内一字不改。
2. 在项目根目录接入规则子模块：`git submodule add -b main https://github.com/hongzefu/AgentMetaRules-hongzefu.git .agentmetarules`（`.gitmodules` 写 `branch = main`，内容见 `AGENTS.md` 第 25 条）。不再在 [`sync-targets.json`](sync-targets.json) 登记项目仓库，也不再写 `scripts/onboard/` 夹具。
3. 在项目根目录运行 `uv run --no-project python .agentmetarules/scripts/sync_rules.py self-apply --root .`，把通用块填进模板里已有的标记对（BEGIN 行写入 `src=<正本 sha> blob=<块 blob>`）；再跑 `uv run --no-project python .agentmetarules/scripts/sync_rules.py self-check --root .`，末行 `SYNC_SUMMARY=PASS` 后把 `.gitmodules`、`.agentmetarules` 与这几份规则文件逐个 `git add`、同一个 commit 提交并推送（第 11 条）。此后每次开工由第 29 条的 `repo_guard.py fix` 自动更新。已有标记块但还没有子模块的旧检出不必手做，开工时 `fix` 会自动接入。

## 接入新机器（五步，2026-10-16；2026-12-05 加第 4、5 步）

1. 把本仓库 clone 到本机工作盘；在 [`sync-targets.json`](sync-targets.json) 顶层 `machines` 段用 `hostname` 前缀登记本机：`canon.path`、各目标在本机的 `path`／`branch`（本机没有的目标写 `path: null`，机器专属检出按完整目标格式追加），`global-claude` 的 `path` 写本机 Claude Code 配置目录（2026-10-19 起项目仓库不再按机器登记路径）；commit + push。`uv run --no-project python scripts/sync_rules.py check` 的首行 `MACHINE=<键>` 应等于刚登记的键。
2. 复制 [`templates/CLAUDE.global.md`](templates/CLAUDE.global.md)（MacBook 用 [`templates/CLAUDE.global.macbook.md`](templates/CLAUDE.global.macbook.md)）到 `$CLAUDE_CONFIG_DIR/CLAUDE.md`，填「本机专属」；已有全局文件则把原内容整理进「本机专属」、追加空标记块。然后 `uv run --no-project python scripts/sync_rules.py apply --repo global-claude`，再 `check --repo global-claude` 看 `SYNC_SUMMARY=PASS`。
3. 全局 `settings.json` 按 [`CLAUDE.md`](CLAUDE.md)「Workflow」节写入两个并发变量与 `worktree.baseRef: "head"`，按「hook 配置」节只合并 `hooks` 段、挂 `SessionStart`／`PostToolUse` 两个 hook（命令里的 `<本机正本 clone>` 改成本机 clone 路径），写后读回校验 JSON；2026-10-19 起不再挂 15 分钟统计 hook；有集群访问的机器再装 `skills/greatlakes-usage/`。
4. 安装全局 skill `codex-call`（`AGENTS.md` 第 39 条；第 35 条允许把正本 `skills/` 装到全局 skills 目录）：`G="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/codex-call"; install -d "$G" && install -m 0644 skills/codex-call/SKILL.md "$G/SKILL.md" && cmp skills/codex-call/SKILL.md "$G/SKILL.md"`，`cmp` 无输出即一致；正本更新 skill 后重新安装。AWS 机器（`sync-targets.json` 本机条目带 `"_env": "aws"`）不装、不用。
5. 非 AWS 机器上跑一次 `uv run --no-project python scripts/codex_call.py models`，看 `CODEX_MODELS=PASS sol=<m> astra=<m> luna=<m> cli=<版本>`；再按 [`docs/claude-calls-codex.md`](docs/claude-calls-codex.md) 对 review、think、explore、draw、chat、operate、build 七个角色各跑一次最小任务冒烟（build 在临时仓库的独立 worktree 里跑，另须 `BUILD_SCOPE=PASS`），每个角色都要有 `CODEX_CALL=PASS`（交互界面角色经 `collect` 得 `CODEX_COLLECT=PASS`）后才在该机器启用第 39 条。

## 维护规则

- **改正本先改这里，再回流各项目仓库**，顺序固定：
  1. 先在本机正本 clone `git fetch origin` 并把 `main` 快进到 `origin/main`（不能快进即停下报用户），再在本仓库改正本，`git commit` + `git push`；
  2. 各项目仓库不再从这里逐个回流：下次在该仓库开工时由第 29 条的 `repo_guard.py fix` 把子模块更新到正本最新并 `self-apply`、同一 commit 提交推送；全局配置用 `uv run --no-project python scripts/sync_rules.py check --repo global-claude` 只读比对；
  3. 尚未迁移到子模块的登记目标仍可 `apply --repo <name>` 回流——只替换标记块、写入新的 `src=` / `blob=`，标记外的项目内容不动；目标仓库有在途工作时改用 [`scripts/land_rules_commit.py`](scripts/land_rules_commit.py)（远端侧 plumbing 提交 + 本地侧合并提交）。回流只提交这次改到的规则文件，其他文件都不动（用户 2026-09-26 原话：「是否可以只推这次修改的md 其他的都不动？精确按照文件来」）；
  4. 回流 commit 即更新项目「规则来源」段的 sha（BEGIN 行的 `src=`），不再另写「引用 commit」。
- 正本条目**只增不重编号**（第 25 条）；项目里长出的新通用条目（带日期标注与实测出处）回收进正本时，逐字搬运、只改专有名词，并在 [`docs/sources.md`](docs/sources.md) 补一行来源。
- `~/.claude/greatlakes.md` 与 `~/.claude/skills/greatlakes-usage/` 是本仓库对应文件的副本，正本更新后重新同步：`cp greatlakes.md ~/.claude/greatlakes.md`、`cp -r skills/greatlakes-usage ~/.claude/skills/`。
- 全局 `~/.claude/CLAUDE.md` **不再** `@` 导入本仓库（2026-09-27 撤掉；2026-09-26 曾改为两行 `@` 导入，2026-09-18 曾决定不提供全局替换版）。原因：正本与项目标记块是同一份内容，双份注入使每个会话启动即多占约 30k token（MotionJEPA 实测启动注入 139k 字 → 78k 字）。会话里生效的只有项目仓库内的标记块副本；未接入的目录先按第 25 条用 `sync_rules.py` 接入。全局文件 = 标记外的「本机专属」一节 + `common-global` 标记块（正本 `CLAUDE.global.md`，自包含摘录；2026-10-16 起，目标名 `global-claude`，每次开工在本机正本 clone 里 fetch 快进后 `check`／`apply --repo global-claude`，机制见 `AGENTS.md` 第 25 条「全局配置也是回流目标」）。**不得再把 `@` 导入加回全局文件。**旧版（2026-09-01）「greatlakes 集群」一节的过期提交器路径与权威源指向随之失效（见 [`docs/merge-decisions.md`](docs/merge-decisions.md) C、D 两项）。
- Codex 侧：`~/.codex/AGENTS.md` 指向本仓库 `AGENTS.md`；`~/.codex/config.toml` 设 `project_doc_max_bytes = 131072`——Codex 默认只读 `AGENTS.md` 前 32 KiB，正本与各项目副本都已超过，不调大会静默丢掉后半截规则（见 [`docs/merge-decisions.md`](docs/merge-decisions.md) P）。
- Aspen Codex 角色：本仓库 `codex/aspen/agents/*.toml` 是正本，安装时逐个复制为 `~/.codex/agents/*.toml` 普通文件；`~/.codex/config.toml` 的主模型与 `[agents]` 默认值按 [`docs/codex-aspen-gpt56-roles.md`](docs/codex-aspen-gpt56-roles.md) 固定。2026-10-06 实测仓库外符号链接不会注册为可用角色，因此正本更新后必须重新复制并运行逐文件哈希与运行时验收。

## MotionJEPA NFS 检出接续步骤

用户 2026-09-26 决定 MotionJEPA 本轮**只推远端**：规则同步提交只落到 GitHub 上的 `v6.1.2-awsNoSlurm`，NFS 检出 `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/MotionJEPA` 的工作区本轮不动。下次在该检出里工作时按以下顺序接续，**禁止 rebase**：

1. 先按其第 11 条 commit 在途改动（逐个 `git add` 本轮文件）；
2. `git fetch origin`；
3. `git merge origin/v6.1.2-awsNoSlurm`（`git merge` 本身不 rebase；`--no-rebase` 是 `git pull` 的参数，`git merge` 不认，写上会报 `unknown option`）；
4. 三份规则文件若冲突：逐个 `git checkout --ours -- AGENTS.md`（`CLAUDE.md`、`greatlakes.md` 同理）保留本地版，再在本仓库根目录跑 `uv run --no-project python scripts/sync_rules.py apply --repo mjepa --onboard scripts/onboard` 重新填入标记块；
5. `git add AGENTS.md CLAUDE.md greatlakes.md`，`git commit` 完成 merge；
6. `uv run --no-project python scripts/sync_rules.py check --repo mjepa` 末行 `SYNC_SUMMARY=PASS` 后 `git push`。

（2026-10-19 起该检出迁移到子模块来源后，上面第 4、6 步改为在检出根目录跑 `repo_guard.py fix` 与 `self-check --root .`，见 `AGENTS.md` 第 29 条。）

## 本仓库自身的纪律

本仓库只有文档与少量脚本，按正本第 4 条的纯文档口径验证，提交前逐项跑：

- `git diff --check`；
- 相对链接可解析、正本内不残留项目专属路径；
- `uv run --no-project python scripts/sync_rules.py lint`（正本标记自检）；
- `uv run --no-project python scripts/sync_rules.py check`（仍登记的目标与全局配置副本比对，末行看 `SYNC_SUMMARY=`）；
- `uv run --no-project python -m py_compile scripts/*.py`；
- `bash -n templates/*.sh templates/*.sbatch`。

commit subject 用 `docs:` / `fix:` 前缀，body 按第 11 条六项写。作者身份 `hongzefu <hongzefu@users.noreply.github.com>`（仅本仓库 `git config --local`）。
