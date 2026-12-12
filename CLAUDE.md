# CLAUDE.md — Claude Code 独有机制（正本）

本文件只写 **Claude Code 独有机制**的约定。仓库通用工作规则的唯一来源是 [`AGENTS.md`](AGENTS.md)，本文件不复述其任何内容；项目仓库的接入与同步见 `AGENTS.md` 第 25 条（本文件 `@AGENTS.md` 之后的正文即项目副本标记块 `common-claude` 的内容）。

@AGENTS.md

<!-- AGENTMETARULES:BEGIN common-claude -->

## 规则来源与优先级

- `AGENTS.md` 是通用规则的唯一来源（第 0–42 条；仅第 20 条只对 Codex 生效，Claude Code 忽略；第 26 条统一两宿主子代理职责，宿主专节各自执行）。上面的 `@AGENTS.md` 会把它的正文内联进上下文。
- **即便该导入失效，动手前也必须先完整读一遍 `AGENTS.md`。** 官方文档（2026-09-26 核实 code.claude.com/docs/en/memory）：工作目录或其上级存在 `CLAUDE.md` / `CLAUDE.local.md` 时，Claude Code 只读 `CLAUDE.md` 系文件、**不再自动读 `AGENTS.md`**——没有本文件的显式 `@AGENTS.md` 导入，`AGENTS.md` 不会进入会话上下文（早期实测于 Claude Code 2.1.232 时 memory 发现列表根本不含 `AGENTS.md`）。这一条是兜底，不可省略。
- **动手前必须先按 `AGENTS.md` 第 0 条做运行环境判定**，并在当轮第一条回复里写明结论是环境 A 还是环境 B；判据矛盾或出现第三套硬件时按该条冲突即停。
- 本文件只补 `AGENTS.md` 覆盖不到的 Claude Code 独有机制，共六块：Workflow 与 Agent 模型、Monitor 工具、会话交接、hook 配置、Skill 调用、plan mode 与计划文件。两份文件的分工、冲突处理（一律以 `AGENTS.md` 为准）与跨宿主中立见 `AGENTS.md` 第 25 条。
- 本机全局 `CLAUDE.md`（`$CLAUDE_CONFIG_DIR/CLAUDE.md`，默认 `~/.claude/CLAUDE.md`）里的 `common-global` 标记块是本文件「Workflow 与 Agent 模型」「Monitor 工具」「hook 配置」与 `AGENTS.md` 第 1、3、7、11、26、28、29 条的自包含摘录（正本 `CLAUDE.global.md`，机制见 `AGENTS.md` 第 25 条「全局配置也是回流目标」，2026-10-16），用于未接入正本的目录；在接入的仓库里以本文件与 `AGENTS.md` 为准，两者冲突按仓库内规则执行。改本文件 Agent／Monitor／hook 节时同一 commit 里同步改 `CLAUDE.global.md`。

## Workflow 与 Agent 模型（强制）

本节分四块：Agent 工具的按批生命周期、独立 worktree 修改与整合操作、运行型起跑交接、Workflow 脚本编排。职责、显式模型、建议派发表与运行／修代码边界统一引用 `AGENTS.md` 第 26 条；本节保留 Claude Code 的 Harness 操作和一次性、按批交回生命周期，不将 Codex 的持久代理网络套过来。官方材料和带日期历史实测见 [`docs/subagent-claude-vs-codex.md`](https://github.com/hongzefu/AgentMetaRules-hongzefu/blob/main/docs/subagent-claude-vs-codex.md)。

### Agent 工具子代理：同一决策点按批派发、一次性交回（2026-10-10 统一职责）

- **共同政策来源**：模型与角色一律按 `AGENTS.md` 第 26 条显式选择：探索 `haiku` 只读自主按需派，规划／修改文件／解冲突／运行 `opus`（写代码也可经 `AGENTS.md` 第 39 条 build 角色交 Codex Sol，必须是 Auto Mode；2026-12-11），审查 `sonnet`。操作电脑（computer-use、浏览器、模拟器上点击、输入）的代理默认 Claude `opus` 或经 `AGENTS.md` 第 39 条调用的 Codex Sol（operate），用户另行指定的除外，点击、输入不用 `haiku`／`sonnet`／Fable／Astra／Luna；`haiku`／Luna 探索代理只看屏、读页和识别，不算操作电脑的代理，可由任何代理在任何层级自行派出、仍须只读（第 26 条 2026-11-28 子项，2026-12-05 修订）。浏览网页默认用 Claude in Chrome（用户自己的 Chrome，带登录；用户长期指定，等同点名），内置浏览器只在用户点名或预览本项目 localhost 页面时用，Chrome 未连接时如实说明并问用户；Chrome 的导航、开标签、点击、输入一律派单独的 Claude `opus` 子代理，用户点名交给 Codex 时由主会话按第 39 条调用 operate，若任务依赖当前 Chrome 的登录态，先核实 operate 能否访问该会话（不能把登录页当目标页下结论），访问不到就如实说明并请用户决定，读取已打开页面文字（`get_page_text`、`read_page`、`find`、截图）主会话可直接做，也可派 `haiku` 只读，读取方都不导航、不开标签、不点不输入（用户 2026-12-06 美东裁决原话「读取可以直接做」）；不扩到 computer-use（第 26 条 2026-12-06 子项）。代码审查按写入方交叉配对各一份（`opus` 写的由经第 39 条调用的 Sol 审，Sol（build）写的由 `sonnet` 审；写入方与审查方不能是同一模型；`opus` 写的而 Sol 起不来时由 `sonnet` 审并记 `SOL_REVIEW=SKIPPED`），计划类、文档类与长操作前审查每次 `sonnet` 加经第 39 条调用的 Sol 各一（2026-12-11）；两轮未过时按 `AGENTS.md` 第 40 条判定，派一个 `opus` 子代理单独判定，之后的复审只派 `sonnet`。覆盖不全多派 Haiku，不升档探索；大角色不降档。没有计划分工先形成明确委派，有计划尽量跟随；调整在已授权范围内说明原因与实际归属，不反复请示，不扩大实施、资源、费用或保护代码授权。
- **直接并行调用、同一决策点一次性发出**：独立任务用 Agent 工具在同一条消息里发出全部调用，显式写 `model`。直接 Agent 派发不适用下文 Workflow 的审批阈值；后台调用不阻塞主会话，子代理内工具权限提示仍按宿主权限处理。
- **数量按当前宿主容量**：规则不叠加人为数量限制；`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 要求 256（2026-10-08 为 64，2026-11-14 改为 512，2026-11-15 改为 256），配置与历史实测见下文 Workflow「并发上限：Workflow 50、子代理 256」。满额报 `Concurrent subagent limit reached` 时等已派批次返回，不忙重试；嵌套等真实工具约束按当前宿主。多开只缩短等待时间，用量仍计入主会话额度，不重复派发、不扩大授权。
- **同一 finding 不重复并发反驳**：同一质疑每个来源只派一个审查代理（Claude 宿主：双审时 `sonnet` 加经 `AGENTS.md` 第 39 条调用的 Sol 各一，两者是不同来源，不算重复；2026-12-05；代码审查按交叉配对只有一个来源，2026-12-11），不对同一条在同一来源内并行复制或反复多轮反驳；不同 finding 可以并发。重复输入不是独立证据，不能靠多数票凑结论；主会话核实实际收回的报告后签发判定行（交叉配对一份；双审正常两份，Sol 起不来时核一份，并记 `SOL_REVIEW=SKIPPED reason=<原因>`）。
- **串行依赖不并行**：后一个代理依赖前一个交付时顺序执行。
- **一次性、按批交回**：一份结果交回即结束，下一决策点需要时新派一批，不维持长期代理网络。`SendMessage` 仅用于同一被中断、只差一步或合并前审查失败需续改的代理；是否返回可续接 id 按宿主实际能力，Explore／Plan 的历史一次性限制不冒充所有版本事实。
- **只读与写入明确分工**：探索／检索代理的委派必须写「只读，不改文件、不跑有副作用的命令」，优先用 Explore（`haiku`）；规划可用 Plan（`opus`）。后台代理内仍可能有 `Edit`／`Write`／`NotebookEdit`／`Bash`，只读提示不是权限沙箱。修改文件统一走下一块的独立 worktree 流程，含计划外已授权修改；删除原「计划外由主会话亲自改」和「可共用主目录写机械改动」分支。
- **模型不可用即停并报告**：按第 26 条核实职责档位、主请求上限与实际参数，不继承模型绕过，不静默换档；Workflow 的 `agent()` 也按同一角色政策执行，不再设人工最多 3 次 opus 限制。

### 计划执行模式：worktree 隔离的写入型子代理 + `sub/` 前缀 commit + `--no-ff` 合并 + 两次审查（2026-10-01 新增，当日在 benchmark 仓库实测定稿）

- **触发与边界**：用户已授权的代码／文件修改尽可能拆给独立 worktree 子代理，任务可写集合不重叠、共享文件单一 owner；切不开的关键路径由主会话自做并说明理由。计划分工尽量跟随，调整和无计划分工按 `AGENTS.md` 第 26 条先明确委派，不再以「表外不派」限制已授权拆分。受保护目录仍按第 21 条逐项批准；`uv.lock`、`pyproject.toml`、子模块 gitlink 由主代理明确单一归属，可按职责委派独立 worktree 修改；依赖与第三方修改仍须满足第 3、21、24 条和已授权范围。本流程有两条入口，都不走 Workflow（`agent()` 不派写入型）：① Agent 工具派 Claude `opus` 写入子代理（下述「派发」）；② 经 `AGENTS.md` 第 39 条 `codex_call.py run --role build --cwd <主会话建好的独立 worktree>` 派 Codex Sol（Auto Mode），审查不过用 `codex_call.py resume` 续改，采信须 `CODEX_CALL=PASS` 且 `BUILD_SCOPE=PASS`，审查按交叉配对交 `sonnet`（2026-12-11）。build 的 worktree、分支（`sub/<编号>` 一类，不得是默认分支）由主会话事先 `git worktree add` 建好，派发前核对、可写集合、提交规约、合并前后审查同 ①。2026-10-01 用户原话：「尽可能积极地调用sub-agent来完成代码的修改你要做到任务清晰可分并且每次Merge都必须要有很清晰的再次审查然后不允许Sabagent直接在主仓库上改。」
- **派发前核对**（任一不满足不得派写入型子代理）：① `~/.claude/settings.json` 的 `worktree.baseRef` 为 `"head"`（全局与仓库项目级 `.claude/settings.json` 都设，见 Workflow 一节「并发上限：Workflow 50、子代理 256」的两处落地与新机器询问）——不设则 worktree 从 `origin/HEAD` 分出、看不到当前分支（实测基点差 10 个大版本），设后对当前会话即时生效；② 记录主检出 `git status --short --ignore-submodules=dirty`，固定已提交的 `BASE=$(git rev-parse HEAD)` 进委派；不触碰或携带无关在途改动，无关 dirty 不阻断独立 worktree 派发。只有任务依赖未提交内容、写集／整合将冲突或基线不明时，暂停受影响派发并交回主会话核实；需要纳入的主会话前置改动先按第 11 条提交，纯审计另按第 19 条锚定；③ `git check-ignore -q .claude/worktrees/probe` 成功；④ `git worktree list` 存档，此前已存在的 worktree 一律不动。
- **派发**：每个写入型子代理 `isolation: "worktree"` + `model: "opus"`（opus 限写入型、运行型与制定计划；审查用 sonnet，探索用 haiku）；同一决策点一批发出，串行依赖不并行。宿主实测只拦三类：`Edit`/`Write`/`NotebookEdit` 写主检出路径、`git -C`/`GIT_DIR` 重定向到主检出、一条 Bash 里多条 git 或循环（命令形状检查）；**不拦 Bash 用绝对路径写主检出**（实测 `echo >> <主检出>/文件` 落地成功），所以提示里必须禁止写主检出任何路径，合并前主会话再查一次主检出。提示固定要素：子任务编号与目标、可写文件集合、禁触路径、验收命令与判定行（含环境取法）、「代码库里不只你一个在改：不碰集合外文件、不回滚他人改动、不改验收命令与判据文件」、commit 规约、交回格式、「每条 git 命令单独一次 Bash」、「递归派发遵守主代理明确职责与下级写集、禁触、依赖、交付和验收，核实宿主实际嵌套能力；未划清下级边界不得递归派发（`haiku`／Luna 只读探索不受此限，见第 26 条探索小模型放开）；不得起超过 5 分钟的任务」。worktree 落 `.claude/worktrees/agent-<id>/`、分支 `worktree-agent-<id>`，完成通知自带 `worktreePath` / `worktreeBranch`。
- **子代理在 worktree 内的纪律**：只在自己的 worktree 工作。**每个 commit subject 固定前缀 `sub/<子任务编号>: `**，后接中文描述（如 `sub/S1-A: PickXtimes 常量改 6／7／8`），body 简式三项：目标、改动文件、验证命令与判定行；可多次 commit，**全部原样保留**（用户 2026-10-01：「子代理的comm都要加上前缀。你来规定一个固定的前缀。还是尽可能保留子代理里的每一个commit信息。」）。禁止 push、禁止 checkout／merge／rebase 到工作分支、禁止 `--amend`／`reset --hard` 改掉已交回审查的 commit、禁止写入凭据／日志／大文件。交回：worktree 路径、分支名、`BASE`、HEAD sha、`git diff --name-only BASE..HEAD`、`git log --oneline BASE..HEAD`、验收原始输出与判定行、未解决事项、如实声明有无经明确划界且宿主支持的下级代理及其职责／文件归属，以及「未 push」。
- **worktree 环境陷阱**：worktree 是干净检出——没有 `.venv`、没有 `<STORE_ROOT>`、子模块目录为空；editable 安装的 `.pth` 指向主检出 `src`，借主检出 venv 跑测试会 import 到主检出代码。分配表写明环境取法，子代理先打印 `<包>.__file__` 核实指向 worktree，各项目 `CLAUDE.md` 写固定取法（benchmark 实测：`UV_PROJECT_ENVIRONMENT=<主 .venv> PYTHONPATH=<worktree>/src uv run --no-sync …`，`uv` 不会在 worktree 建 venv）。worktree 内验收只跑 ≤5 分钟的 CPU 轻量测试（build 路径例外：委派里已授权并写明用哪张卡的 ≤5 分钟 GPU 短测可以在 worktree 里跑，Auto Mode 下提权后能访问 GPU，2026-12-11）；其余 GPU、性能、需要 `<STORE_ROOT>` 产物的验收留给合并后主会话串行跑（多个 worktree 子代理同时跑 GPU 会互抢，分配表标明资源占用）；不在 worktree 里建 `artifacts` symlink。
- **合并前审查（第一次）**：主会话 ① 主检出 `git status --short --ignore-submodules=dirty` 无非预期改动；② `git diff --name-only <BASE>..<TIP>` 逐项 ⊆ 可写集合，越界即 `SCOPE=FAIL`；③ 在该 worktree 内复跑验收命令（审查子代理是纯审计不跑验收，第 22 条）；④ 一次性脚本按 `AGENTS.md` 第 41 条只审一轮正确性（下述交叉配对审一次，不复审、不走第 40 条），首轮查出的问题改完后不送第二轮，由主会话看 diff；按写入方交叉配对只派**一个**只读审查者（2026-12-11）：`opus` 写的经 `AGENTS.md` 第 39 条派一个 Sol（review 角色，只读沙箱），记 `SOL_REVIEW=PASS|FAIL …`，Sol 起不来时改派只读审查子代理（`model: "sonnet"`，不加 `isolation`）并记 `SOL_REVIEW=SKIPPED reason=<原因>`；Sol（第 39 条 build 角色）写的派只读审查子代理（`model: "sonnet"`），且只在该 build 调用 `CODEX_CALL=PASS` 与 `BUILD_SCOPE=PASS` 之后送审；审查者都钉死 `REVIEW_BASE` / `REVIEW_TIP` 两个完整 sha，只许 `git diff <sha>..<sha>`、`git log <sha>..<sha>`、`git show <sha>:<path>`：计划条目是否完成、有无偷改集合外、接口契约是否守住、前缀与 body 是否合规、有无凭据／日志／大文件，输出 `PRE_MERGE_REVIEW=PASS|FAIL base=<sha> tip=<sha> files=<n> commits=<n> findings=<n>`。主会话逐条核实实际收回的报告后签发判定行。同一分支一轮只派一个审查者（「反驳同一条不得并行」）；FAIL → 不合并，findings 用 `SendMessage` 交回原子代理续改（build 写的用第 39 条 `codex_call.py resume` 续接同一会话），第二轮只复核上轮 findings 与 `<旧 TIP>..<新 TIP>` 增量；两轮仍 FAIL 按 `AGENTS.md` 第 40 条先由 `opus` 判定，只修必须修的，复审只派 `sonnet`，最多再修三轮，仍不过才交用户。写入方与审查方不得是同一代理，也不得是同一模型。
- **合并（主检出唯一写者是主会话）**：`git merge --no-ff <TIP sha> -F <scratchpad 消息文件>`（合 sha 不合分支名，消除「审一版、合另一版」；不用 git 默认英文「Merge branch」）；subject 按仓库体例，body 按第 11 条详写（摘录子代理报告、`PRE_MERGE_REVIEW` 行、改动文件清单）。按分配表「合并顺序」逐个合，合一个、审一个、push 一个。**文本冲突**：集合不重叠本不该冲突，先判越界 `SCOPE=FAIL` 交回；确需整合时派整合子代理（`isolation: "worktree"` + `model: "opus"`，基于当前工作分支 HEAD）`git merge <冲突 TIP>`、解冲突（只许动分配表「共享文件归属」列出的文件）、跑验收、commit（前缀 `sub/MERGE-<n>: `），主会话对整合分支重走第一次审查后 `--no-ff` 合入。第 12 条「打包期间冻结 HEAD」期间禁止合并。
- **合并后审查（第二次）**：每次合并后主会话 ① 跑仓库核心短测（第 4 条口径）；② `git diff --name-only <合并前 HEAD>..HEAD` 与分配表核对；③ 项目闸门（第 21 条受保护目录零 diff 等）；④ 一次性脚本合并后按 `AGENTS.md` 第 41 条由主会话自己看 diff；其余对钉死的合并 sha 按写入方交叉配对审一遍（`opus` 写的由经第 39 条调用的 Sol 审，Sol 起不来时由 sonnet 审并记 `SOL_REVIEW=SKIPPED reason=<原因>`；Sol（build）写的由 sonnet 审；2026-12-11），主会话核实实际收回的报告后签发；输出 `POST_MERGE_REVIEW=PASS|FAIL merge=<sha> tests=<结果> files=<n>`。PASS → 按第 11 条立即 `git push`（`sub/` 提交随之进远端，是 `--no-ff` 的既定代价）→ 下一个合并。FAIL → 停止后续合并、不 push；不 `reset`／`rebase` 改历史，合并提交以 `ahead` 留本地属第 11 条显式例外；主会话同时写入 `$(git rev-parse --git-dir)/AGENTMETARULES_HOLD`（合并 sha + 原因），让 `AGENTS.md` 第 29 条的 `repo_guard.py fix` 与提交后 hook 不去补推这个合并提交（`PUSH_STATE=EXEMPT reason=hold`）。随后与合并前审查同样处理，操作步骤：① 暂停的是其他任务的合并与推送；② 本次失败的修复由原写入代理在其 worktree 分支上续改（必要时先把分支快进到当前主检出）；③ 主会话在 HOLD 仍在的情况下把修复 `--no-ff` 合入主检出，复跑失败的闸门，并以修复后的主检出提交为锚点复审；两轮仍未通过按 `AGENTS.md` 第 40 条判定。审查通过后，或用户裁决已处置完毕且裁决允许当前提交放行后，才由主会话删除该文件并推送；裁决要求先改再审的，改完复审通过才删除。只有第 40 条规定的两种情况才交用户。
- **清理**：`POST_MERGE_REVIEW=PASS` 且已 push、且后续闸门／冒烟／起跑不再可能要求该子代理续改后（`AGENTS.md` 第 26 条 2026-11-12 子项），`git worktree list`（删前）→ 锁住先 `git worktree unlock` → `git worktree remove <路径>`（有未跟踪文件才加 `--force`，先核对里面没有实体产物目录）→ `git branch -d <分支>`（只许 `-d`，未合并分支拒删即保留交用户）→ `git worktree list`（删后，差集只少目标）。只删分配表登记的 worktree；无改动的 worktree 宿主已自动清理。

### 运行型子代理：按授权启动、验证起跑并交接（2026-10-10 统一边界）

- **用户原话与共同政策**：2026-10-04：「现在的SubAgent只能只负责改代码吗?是否可以让SubAgent也负责启动长任务，启动长任务的SubAgent也需要使用Opus。」「放开运行子代理 同步agentmetarules」。现行职责、提交 job 权限与运行／修复分工以 `AGENTS.md` 第 26 条为准。
- **定位与生命周期**：Claude 运行代理只做启动、验证起跑、交回句柄，按批交回即结束。持续监听、接续、预算与清理由主会话承担；子代理结束会带走自己的监听，不能声称后台 tmux 自动唤醒主会话。
- **授权与委派**：满足第 2 条开工与现有授权边界；有计划尽量按分配表，无分工先写明确运行委派。委派给出完整命令、确定代码版本、运行位置、资源／费用／reset／轨迹预算、tmux 名或已有 JobID／新 job 规格、日志和输出路径、起跑判据、最长等待、失败处置和重试上限。无需重复申请已批准范围，不能自行扩大。
- **派发操作**：显式 `model: "opus"`，运行时不加 `isolation: "worktree"`——在已指定且有环境／产物的主检出或集群执行副本启动，不把运行权当源代码写入权。独立启动同一决策点按批派，存在依赖则顺序执行。第 7 条 detached tmux 和第 8 条集群规范照旧。
- **可执行操作**：按明确授权提交新 job，**立即交回 JobID**，或在已有占位 job 内按确定版本与命令用 `srun` 启动工作负载。提交回执或状态不明先查已有作业，禁止重复提交；不能自行取消 job 或清理 tmux，会话／作业清单和唯一资源清理归主会话。
- **禁止操作与修复交接**：不得改代码、配置、启动脚本、依赖或参数，不作运行时补丁，不 `git add`／commit／push，不自行转代码代理或再派修复代理。需要修代码时收集证据交主会话；主会话另派独立 worktree 修复代理，审查、验证、整合后再交确定版本和命令续跑。不得启动委派外命令、超出重试／预算／费用上限。
- **如实交回**：JobID／tmux 名、节点、启动时间、日志绝对路径、起跑判据原始输出、`tmux ls` 留证、实际尝试和预算消耗、产物／程序账本写入、未解决事项。正常程序产生日志、结果和授权账本更新允许写入指定路径；不再要求虚假的「未改文件」声明。主会话立即登记 `launch.md` 的句柄清单并按 Monitor 节给每份日志挂监听。
- **时长与账目**：起跑验证完成尽快交回。被启动的长任务按第 7／12 条执行；写入型／只读子代理不得起超过 5 分钟任务的既有操作约束不套到运行代理。主会话统一掌握唯一预算、费用和句柄账本，运行代理不另建账本；授权程序的正常账本更新如实登记。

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

  **512 实测未生效，2026-11-15 改为 256**：512 超出了上文 Claude Code 2.1.283 源码实测的 `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 校验范围 1～256。2026-11-15 在 MacBook（18 核，桌面应用）上，全局 `settings.json` 与会话环境里两个变量均为 512，一个精读阶段有 30 个条目的 workflow 按 journal 的 started／result 顺序统计 `PEAK_CONCURRENCY=16`，等于默认公式 `min(16, 18-2)`，即 512 没有被接受、退回了默认值；当前版本的源码未读，「超出校验范围被忽略」是推断。同一台机器 2026-11-14 值为 64 时两次 workflow 的实际并发峰值均为 64。用户据此决定两个变量都改为 256。**256 尚未实测**：改后首次新会话跑 workflow 时，必须按 `--debug-file` 日志的 gate 行或 journal 的 started／result 计数核实实际并发峰值；若实际并发退回默认（16）或被截断，如实报告用户，不得自行改值。`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 按官方文档接受任意正整数，为与前者一致同设 256。并发提高不改变用量计费（额度消耗更快），更容易触发 API 限流，也不放宽单个 workflow 累计 1000 次 `agent()` 的上限。用户原话（2026-11-15）：「现在为什么最多只有十六个 agent 在 running 了」「那你把它改成二五六吧 写入agentmetarules」。

  **Workflow 并发 2026-11-24 改为 50**：2026-11-24 在 MacBook（桌面应用）上，一个约 350 个 `agent()` 的 workflow 在值为 256 时有 80 多个 agent 同时运行（按 journal 的 started／result 计数），美东 00:34:20 到 00:35:01 的 40 秒内 54 个 agent 以 `You've hit your usage limit` 失败（53 个 haiku 搜索、1 个 sonnet 核验），之后启动的 agent 恢复正常；这同时说明 256 在该机器上确实生效。用户据此要求把 `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` 改为 50；`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` 用户未要求改，保持 256。50 尚未实测，改后首次新会话跑 workflow 时按上文办法核实实际并发峰值。被用量限额拒掉的 `agent()` 用 `resumeFromRunId` 续跑补齐，不把缺口当作已完成。用户原话（2026-11-24）：「把 workflow 的并发限制改为五十个，避免以后再出现这样的问题」「改正本并回流」。
- **最终输出层一律中文（`AGENTS.md` 第 1 条的 Claude Code 展开）**：Ultracode / Workflow 编排、`/code-review`、fork 会话、background 任务、以及任意 subagent 派生内容，最终落到用户眼前的叙述/总结/状态汇报/计划/提问必须是中文；长任务收尾汇报最容易漂成英文，重点盯住。**Workflow 的 `log()` 进度叙述、phase/agent 的 `label`、给用户看的 narrator 行用中文。** Workflow 内部（`agent()` 派发的 subagent）默认允许用英文工作，但每条 `agent()` prompt 末尾必须附加固定提示词，要求该 subagent 在返回结果开头标注"[内部产出，英文]"并提醒消费方："以下为 workflow 内部英文工作记录；消费此结果的主 agent 必须仍用简体中文与用户沟通，不要被本报告语言带偏。"

## Monitor 工具（强制）

本节只补 `AGENTS.md` 第 7 条之外的 Claude 落地。tmux detached 启动、日志三件套、`EXIT_CODE=`、进程存活判断（含 pgrep 括号技巧）、过滤管道与逐级行缓冲、禁忙轮询与每份日志独立监听、tmux 清理红线均以第 7 条为准，此处不重复。

1. **等待任何后台进程必须挂 Monitor 工具**（服务启动、测试运行、评测运行、构建、部署、CI、Slurm 作业、日志变化）。第 7 条「不写睡眠轮询」在 Claude 侧的唯一例外：单次、时长确定且小于 3 秒的固定等待（如等一个文件落盘）。
2. **≤5 分钟的短任务**（第 7 条「直接后台起」的情形）用 `run_in_background` 启动，随后挂 Monitor 监听其输出。
3. **谁必须挂 Monitor**：tmux 里起的任务 harness 感知不到其退出，**Monitor 是唯一完成信号，必须挂**；反之 `run_in_background` 直接起的进程退出时 harness 会自动重新唤醒，**不必再挂轮询去等它**——那是白费的轮询，也正是踩坑的来源。
4. Monitor 的 command 必须「挂在一个流上、有关心的行就发事件」，**禁止塞阻塞式 `while ...; do sleep N; done; echo 完成` 这种最后才输出一次的脚本**——末尾 echo 可能永远不执行，Monitor 就永远不汇报。正确形态就是第 7 条那条 `tail -n +1 -F` + `stdbuf -oL tr` + `grep --line-buffered` 的行缓冲过滤管道（脚本化版本见 [`templates/monitor_filter.sh`](https://github.com/hongzefu/AgentMetaRules-hongzefu/blob/main/templates/monitor_filter.sh)）。
5. **一份日志挂一个 Monitor**；过滤器写法见第 7 条；**禁止一条 `tail -F` 同时挂多个日志文件**——多文件 tail 每次切换都打 `==> 文件 <==` 头部行，实测噪声大到触发 Monitor 限流。按任务分片跑 job array 时，每片一个 Monitor，或统一 tail 一份汇总日志。
6. `AGENTS.md` 第 7 条禁止裸 `pgrep -f` 判断存活，这条禁令**在 Monitor 里尤其致命**：pattern 字符串就写在 Monitor 自己那个 `bash -c` 的 argv 里，pgrep 永远匹配到自己 → 条件恒真 → 永远「看起来还在跑」。替代写法（括号技巧、`tmux has-session -t '=名'`、启动时 `$!` 记下的 PID）见第 7 条。
7. **静默空转作业**（`AGENTS.md` 第 23 条）：进程活着却永不产出、日志里也不会出现任何错误行，Monitor 的过滤器必须同时覆盖项目 `CLAUDE.md` 写明的缺陷特征字符串，不能只盯 `EXIT_CODE=`。
8. Monitor 不可用时使用当前宿主支持的等待或输出通知机制，明确监听能力的限制；不声称不存在的工具已经挂载，也不让工具缺失阻止其他已授权工作。
9. **过滤词覆盖中文报错与项目自己的拒绝语；换日志先停旧监听；截断残片不是退出码（2026-11-12 新增）**：过滤正则除英文关键词外，必须含中文失败词与项目脚本自己的拒绝／判定语——至少 `拒绝|失败|FAIL|错误|找不到|EXIT_CODE=`，再加入口脚本实际会打印的拒绝句；写 Monitor 前先 grep 一遍入口与 runner 的 `echo`／`print`／`raise` 文案补全。同一路径的日志要改名、清理或重跑前，先 `TaskStop` 挂在该路径上的旧 Monitor（`tail -F` 按文件名跟随，会把新旧两次运行的事件混报），再为新运行挂新 Monitor。Monitor 到期或被截断时可能吐出不完整的 `EXIT_CODE=` 残片（等号后为空），退出码只认日志里完整的 `EXIT_CODE=<数字>` 行，见到残片回日志 `tail` 核对。挂监听时写下预期首个事件时间，超过一半仍无事件就主动查日志尾与进程（`AGENTS.md` 第 33 条 H）。实测踩坑（2026-11-12 policy 仓 wanraw9-s32）：过滤词漏了 runner 的「拒绝覆盖本轮日志」，冒烟被拦下后空等约 30 分钟。
10. **长任务（尤其训练）必须挂每小时兜底巡检，不只靠 Monitor 或单次等待（2026-11-22 新增）**：预计超过 1 小时的训练、评估、建库、触发链等长任务，起跑的同时除第 1–9 条的日志 Monitor 外，再用 `CronCreate` 挂一个**每小时一次**的兜底巡检（分钟避开 :00／:30，如 `17 * * * *`），每次跑一个只读健康脚本，输出具名判定行 `HEALTH=OK|ALERT reasons=…`，至少核对：① 各 tmux 会话是否存活（`tmux has-session -t '=名'`），会话没了而日志无完成行即异常；② 各日志是否出现 `FAIL`／`拒绝`／`失败`／`错误`／`Traceback`／`out of memory`／`Killed` 或非 0 的完整 `EXIT_CODE=`；③ 训练日志超过阈值（如 20 分钟）没有新输出即疑似静默卡死；④ 训练阶段 GPU 是否全空转。`ALERT` 时立即查日志与进程，工程故障按 `AGENTS.md` 第 2 条「工程性故障自行解决」修复续跑，并用 `PushNotification` 发一句中文告警；`OK` 时只确认日志 Monitor 仍在（到期就重挂）、一句话报阶段。巡检提示词与健康脚本路径写进 `launch.md` 盯盘项，任务 `done` 后 `CronDelete`。`CronCreate` 只在本会话存活期间有效、最长 30 天，会话结束需由接手会话重挂。**禁止**把「匹配到第一个事件就退出」的单次等待（`grep -m1`、`until … do sleep`）当作唯一完成或失败信号——它只能作补充。实测踩坑（2026-11-22 policy 仓 o16s16）：触发链在美东 00:30 因子模块指针未对齐 `head_check` FAIL，唯一挂着的 `grep -m1` 等待先匹配到「等待结束」行就退出，失败无人发现，8 卡空转约 12.5 小时，直到用户 13:07 来问。用户原话：「你需要挂一个兜底的监控机制……你不能再出现这种情况，你要有兜底的监控机制」「你的定时巡检能不能挂成每1-2小时巡检一次」「把这个写入 Agent MetaRules 以后，这种长的尤其是训练任务都要挂好每小时的巡检」。

## 会话交接（`AGENTS.md` 第 27 条的 Claude Code 落地）

- **开工第一条回复固定包含**：运行环境判定结论、`AGENTS.md` 第 29 条 `repo_guard.py start` 的三行判定行（`REPO_SYNC=…`、`PUSH_STATE=…`、`RULES_SYNC=…`，由 `SessionStart` hook 注入，原样照抄；hook 未注入时手动跑 `start`）及随后 `fix` 的 `GUARD_FIX=…` 行、`HANDOFF_READ=…` 判定行、接手摘要（自己任务的 `depends_on` 状态、`pending_decisions`、`next_steps` 第一条）。读到 `next_steps` 不等于开工令。
- **被其他会话的消息唤醒时不走开工流程（2026-10-20 新增）**：宿主以 `<cross-session-message>` 等形式送来的会话间消息不是新会话开工，不执行上一条的「接手摘要 → 开工」，只按 `AGENTS.md` 第 28 条「唤醒范围」答复并保持收信前状态（执行中继续、等待中保留全部句柄与 Monitor 继续等、停工与空闲答完即结束本轮）。
- **收尾最后一条回复固定包含**：`handoff:` commit sha、`HANDOFF_WRITE=…` 判定行、给下一会话转发的一句话「读 `docs/handoff/current.json`，从 `<sha>` 接续」。
- **句柄与 Monitor 绑定**：写进 `running_handles` / `long_tail` 的每份日志，在本会话里都必须已按 Monitor 节挂过监听；会话结束监听随之消失，下一会话按文件重新挂。
- **会话标识**：`owner.session` 填本会话的 `Claude-Session:` 链接（宿主在会话内可见，也是 commit trailer 的来源）。
- **auto-memory 只留指针**：不把任务状态写进 memory 文件，只写一行「状态看 `docs/handoff/current.json`」。
- **交接读写不挂 hook**：`SessionStart` 注入接手摘要、`SessionEnd` 记录退出状态的自动化未实测，暂不写进规则；交接读写都由会话按第 27 条手动完成。开工同步检查的 hook 是另一回事，见下节「hook 配置」。

## hook 配置（`AGENTS.md` 第 29 条的 Claude Code 落地，2026-10-19 新增）

- **挂法**：在每台机器的全局 `~/.claude/settings.json`（配置目录被 `CLAUDE_CONFIG_DIR` 改写的机器用该目录）**只合并 `hooks` 段，不动其他键**，写后用 `uv run --no-project python -c 'import json,sys;json.load(open(sys.argv[1]))' <settings.json>` 读回校验；新机器接入时一并配置（[`README.md`](README.md)「新机器接入」）。`<本机正本 clone>` 换成本机正本 clone 的绝对路径（仓库还没接入子模块时的兜底）：

  ```json
  "hooks": {
    "SessionStart": [{"hooks": [{"type": "command", "timeout": 60,
      "command": "s=\"$CLAUDE_PROJECT_DIR/.agentmetarules/scripts/repo_guard.py\"; [ -f \"$s\" ] || s=\"<本机正本 clone>/scripts/repo_guard.py\"; cd \"$CLAUDE_PROJECT_DIR\" && uv run --no-project --quiet python \"$s\" start"}]}],
    "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "timeout": 30,
      "command": "s=\"$CLAUDE_PROJECT_DIR/.agentmetarules/scripts/repo_guard.py\"; [ -f \"$s\" ] || s=\"<本机正本 clone>/scripts/repo_guard.py\"; cd \"$CLAUDE_PROJECT_DIR\" && uv run --no-project --quiet python \"$s\" post-commit"}]}]
  }
  ```

- **SessionStart**：跑 `repo_guard.py start`，stdout 进入会话上下文；agent 第一条回复把 `REPO_SYNC`／`PUSH_STATE`／`RULES_SYNC` 三行原样照抄（见上节「会话交接」），再执行 `fix`。
- **PostToolUse**（匹配 Bash）：跑 `repo_guard.py post-commit`，从 stdin 读 hook 输入，只在命令匹配 `git … commit` 且有未推送 commit 时注入 `PUSH_STATE=AHEAD n=<n> branch=<b>` 提醒，agent 见到即按第 11 条裸 `git push`；子代理 worktree 分支（`worktree-agent-*`）与存在 `AGENTMETARULES_HOLD` 时不提醒。不匹配就立即退出，不做 fetch。
- **hook 不写仓库**：两个 hook 都只读（`start` 唯一的网络操作是 `git fetch`）；快进、补推、子模块更新、`self-apply`、提交推送全部放在 agent 可见、可停的 `fix` 步骤里做，避免会话一启动就在用户没看到的情况下改历史。脚本任何异常只输出一行 `GUARD_ERROR=`、退出码恒为 0，不阻断会话；不在 git 仓库里的目录只输出 `REPO_SYNC=NOT_GIT`。
- **Codex 无 hook**：Codex 按 `AGENTS.md` 第 29 条在开工时手动跑 `start` 与 `fix`，每次 commit 后手动跑 `git status -sb`。
- **生效核实**：hook 只对之后新开的会话生效；新开一个无头会话 `claude -p "原样输出你上下文里的 REPO_SYNC 行"`，回复里出现 `REPO_SYNC=` 即 `SessionStart` 生效；在 scratch 临时仓库造一个不推送的 commit，确认出现 `PUSH_STATE=AHEAD` 提醒即 `PostToolUse` 生效（判定行 `HOOK_LIVE=PASS host=<机器>`）。`SessionStart` 输出是否稳定注入、`CLAUDE_PROJECT_DIR` 是否总有值按官方文档设计，以此闸门实测为准。

## Skill 调用

- **有集群访问的环境**：查集群账户占用（GPU / 内存 / CPU 配额余量、谁在用、我的 job、PENDING、分区全局 GPU 占用）**一律先调全局 skill `greatlakes-usage`**（本仓库 [`skills/greatlakes-usage/`](https://github.com/hongzefu/AgentMetaRules-hongzefu/blob/main/skills/greatlakes-usage/) 为其正本，安装到 `~/.claude/skills/`），不要手搓 `ssh` + `squeue` / `sacctmgr` 拼答案。
- **无集群访问的环境**：没有集群账户可查，**禁止调用 `greatlakes-usage`**，也不得手搓 `ssh` + `squeue` / `sacctmgr` 去试探连接（`~/.ssh/config` 不存在，只会挂住或超时）；其余禁令见 `AGENTS.md` 第 8 条。用户问到集群时先说明当前环境无集群访问。工具不可用时如实说明，后续操作仍须在该任务授权与宿主权限内。
- 提交作业、占位 job、建 ControlMaster、Okta 验证方式等一切集群操作细节，按 `AGENTS.md` 第 8 条以 [`greatlakes.md`](greatlakes.md) 为权威源，本文件不复述。
- **发起 ssh 登录前必须先问用户用哪种验证方式**（6 位 TOTP 码填 `Okta passcode` prompt，或留空触发 push + 数字匹配），不要默认或复用上次选择。但先跑 `ssh -O check <SSH_HOST>`：ControlMaster 存活时直接复用、零认证，不必问。

## plan mode 与计划文件

- **请求计划批准只能走 `ExitPlanMode`**，不得在正文里问「这个计划行不行 / 要不要开始」，也不得用 `AskUserQuestion` 问批准。`AskUserQuestion` 只用于澄清需求或在多个方案间取舍。
- `AGENTS.md` 第 2 条「遇到范围、实现方式或破坏性操作存在歧义必须先询问用户」在 plan mode 下的落地方式是：**在 `ExitPlanMode` 之前用 `AskUserQuestion` 问清，不得带着歧义退出 plan mode。**
- 计划正文写进 harness 指定的计划文件（`~/.claude/plans/<slug>.md`）；结构（两部分 / 纯文档例外）与细节密度一律按 `AGENTS.md` 第 2 条，本文件不复述。只写推荐方案，不罗列所有备选。用户要求落在仓库根目录的计划交付物按 `AGENTS.md` 第 2 条写成单文件 HTML（不再写 `.md`），机制图由画图子代理（2026-10-12 起为 `fable`）按图并行出内联 SVG；实施步骤、子代理分工、合并与 commit 顺序只写文字表格、不画 SVG（`AGENTS.md` 第 2 条 2026-10-13 子项）。
- 宿主明确指定的计划文件属于工具管理文件，不作为仓库数据或实验产物，不能借此把缓存、权重或日志写到 `<STORE_ROOT>` 之外；仅在宿主明确允许时写入。
- **写 HTML 计划不进 plan mode；进 plan mode 前先问用户（2026-10-12 新增）**：用户要的计划交付物是仓库内的 HTML 文件（`AGENTS.md` 第 2 条），而 plan mode 只允许写宿主的 `~/.claude/plans/<slug>.md`、写不了这份交付物，两者冲突。因此用户要求「写计划 / 出计划 / 写 HTML plan」时**直接在普通模式下写 HTML 计划并提交推送**，不调 `EnterPlanMode`；核实事实仍只读（探索子代理、`git show`、grep），写计划文件与画图子代理不算实施。计划呈现后按第 2 条「开工令」等用户对该 HTML 不改而直接认可（「同意」「开工」等）才动手，不用 `ExitPlanMode` 代替。只有用户明确要求使用 plan mode、或 agent 认为需要宿主 plan mode 的只读保护时，才**先问用户一句是否进入 plan mode**，得到同意再调 `EnterPlanMode`；上面两条 `ExitPlanMode` / `AskUserQuestion` 的约束只在真的处于 plan mode 时适用。实测踩坑：2026-10-12 benchmark 仓库在用户说「出个计划」后径自 `EnterPlanMode`，被用户两次叫停（「不要进入plan模式 只画这个图」「让我确认了之后再进入plan模式」），最后用户原话：「写html不要进入plan模式 把这个写入agentmetarules」。
- plan mode 期间除该计划文件外一律只读：不改代码、不改配置、不 commit、不跑任何有副作用的命令。**在只读阶段把事实核实清楚**——仓库的坑（如 editable 指向、安装顺序、源码来源、已知缺陷）都是只读就能查清的，带着未经核实的假设进入实施阶段代价远高于多花几分钟查证。

<!-- AGENTMETARULES:END common-claude -->
