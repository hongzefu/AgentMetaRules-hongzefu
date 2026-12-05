`AUDIT_BASE=27e45ec785fb70ff7e8b7a923d7aee38efa09874`

**审查失败。共 22 项，其中 11 项阻塞。** 最容易在实跑中出错的是交互会话串单、把一轮回答结束当成整个会话结束，以及用另一轮的模型强度给本轮验收。规则层面，发送授权、双审查和实施顺序也需要先统一。建议修订完整计划后再开工。

我只读核对了 [计划文件](/Users/hongzefu/code/AgentMetaRules-hongzefu/1205-claude-codex-cli-plan.html)、锚定提交的规则与同步脚本、本机同版本 CLI 帮助，以及计划所引冒烟记录的元数据。`scripts/codex_call.py` 在该提交尚不存在，以下是设计审查。`HEAD` 前后相同，`git status --porcelain` 为空，未启动新 Codex 会话。此前进度中关于 `thread_settings` 缺失的判断已纠正，该字段存在于 `event_msg.payload.thread_settings`。

## 阻塞

1. **blocking｜交互结果会串到另一场会话。** `1205-claude-codex-cli-plan.html` §1.1 `collect` 写「按 `cwd` 与起始时间定位会话记录」，§3.5 写「每个进程一个分片、一份输出、一行判定」。计划所引 `~/.codex/sessions/2026/12/05/rollout-*.jsonl` 样本中，有 9 个父会话的 `session_meta.payload.cwd` 和启动秒相同。两个条件无法唯一定位。**改法**：启动与取回之间必须落盘确切 `thread_id`，先验证交互入口如何取得该 ID，再实现并发。无法唯一绑定时返回 `UNVERIFIED`，避免猜取最新记录。

2. **blocking｜`task_complete` 只结束一轮，自动清理会截断后续交互。** 计划 §3.3 写「监听会话记录里的 `task_complete`」和「取完后按确切会话名关 tmux」，阶段 A 又要求验证「交互界面在用户插话后的结果读取」。同版本已有一个会话出现两个不同 `turn_id` 的 `task_complete`。第一条完成事件可能早于用户追加的一轮。**改法**：一次性交互按本次请求对应的 `turn_id` 收取结果。允许用户继续输入的会话显式保留，待用户结束后再清理。把普通完成、用户追加、进程提前退出各列一条验收。

3. **blocking｜按会话核模型和强度，会拿另一轮的设置给本轮判定。** 计划 §1.1 `verify` 写「读父记录……的 `thread_settings.model`／`reasoning_effort`」，§3.4 又写「审查 FAIL、修完后用 `codex exec resume`」。冒烟记录有一场 Sol 会话先以 `medium` 完成一轮，再以 `high` 完成另一轮。`thread_settings_applied` 携带 `thread_id`，`turn_context` 则同时携带 `turn_id`、`model` 和 `effort`。**改法**：以本次报告的 `turn_id` 对应 `turn_context` 核验，读取 `thread_settings_applied` 作补充证据。用同一会话的两轮记录验收，确认两轮分别得到 `medium` 和 `high`。

4. **blocking｜`verify --thread` 缺少签发判定所需的输入。** 计划 §1.1 把 `verify` 接口写为「`--thread <id>`」，紧接着又要求判断「父模型不等于请求模型」「父强度低于请求值」「退出码非 0」。S1 还要拿已有会话 ID 直接验证。会话 ID 无法提供包装器原始请求和子进程退出状态，仍在运行的 TUI 也没有进程退出码。**改法**：`run`／`tui` 落盘调用记录，保存角色、请求参数、输出位置和确切会话 ID，`exec` 退出后追加退出码。`verify` 读取该记录，历史冒烟另用带预期值的样本。给进程退出和交互轮次完成定义各自的判定条件。

5. **blocking｜非交互命令没有把已拼好的任务交给 CLI。** 计划 §1.1 `run` 写「拼 `header + prompt` 写入 `<out>/prompt.full.md`」，列出的启动命令却以「`--json -o <out>/report.md`」结束。本机 `codex exec --help` 的 `Arguments › [PROMPT]` 说明，省略提示词时从标准输入读取。接口没有指定标准输入来源，可能读空、等输入或收到外层输入。**改法**：显式以 `-` 读取 `prompt.full.md`，并分别接收 JSONL 标准输出、标准错误及 `-o` 末条消息。审查角色默认传入 schema，解析并通过校验后才交回结构化报告。

6. **blocking｜子代理约束互相冲突，核验也会漏掉孙代理。** 计划 §3.1 写子代理沙箱「继承父进程」、数量「不限」，§1.2 固定头要求「`fork_turns="none"`，只做只读检索」。因此 `draw` 下的 Luna 可继承可写权限，而 §1.1 `verify` 仅读 `parent_thread_id` 等于根 ID 的直属记录，且只验模型与强度。**改法**：明确可写父角色下是否允许派 Luna。若允许，先证明子代理能实际只读，再沿父子关系递归核验，与派发记录对照 `fork_turns`、强度和实际权限，缺失证据返回 `UNVERIFIED`。并发写成遵循当前宿主容量和已授权分工，贴合 [AGENTS.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/AGENTS.md) 第 26 条。

7. **blocking｜用户点名 Sol 做电脑操作时，没有对应启动路径。** 计划 §3.2 写「用户点名交给 Codex 时用 Sol」，§1.1 的角色参数只有「`{review,draw,think,explore}`」，§1.1 另定 `chat` 为仅交互的 Astra。按现有接口只能把实操塞进 `review` 或用模型覆盖改变其他角色，两者都没有明文契约。**改法**：在角色表、包装器、提示词、skill 和验收中统一写出显式授权的 Sol 实操入口，规定其启动方式和参数。若本轮只保留工具能力，将该承诺写成当前实现范围外。

8. **blocking｜任务正文的一句话可以被读成发送授权。** 计划 §1.2 固定头第 4 项写「任务正文明确写了『由你操作电脑』或『由你发送』的除外」，而 `AGENTS.md` 第 30 条「逐次确认终稿」要求「等用户明确说『发』才发」。正文可由 Claude 组装，描述任务的人和确认终稿的人可能不同。§1.5 的「第 30 条照旧」未落实到实际调用。**改法**：首轮只起草。收到用户对该版终稿的明确确认后，才转交带收件人、正文、链接、附件与授权范围的发送任务。电脑点按发送另核用户是否点名该方式。用无副作用样本验收「点名用 Sol」与「批准发出终稿」是两个条件。

9. **blocking｜自动双审直接触及第 2、37 条的单审规定。** 计划 §3.2 给开工一致性和长操作前审查规定「`sonnet` 与 Sol 各审一遍」，`AGENTS.md` 第 37 条写「同一方案只派一个审查者」，第 2 条也规定开工前派「一个独立子代理」审全文。§1.5 将其解释为第 26 条的「不同来源」，没有处理这两条的明确限制。**改法**：正式关口各保留一个审查者，写明由谁签发 `PLAN_CONSISTENCY_REVIEW`、`PRE_RUN_REVIEW`。如要对同一方案自动双审，把第 2、37 条及 [CLAUDE.global.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.global.md) 对应摘录列入修订并交用户裁决。

10. **blocking｜阶段 A 的闸门摆在所需脚本之前。** 计划「闸门总表」要求 A 在「B 之前」给出 `CODEX_CALL=PASS role=draw` 等判定，而「步骤」规定 B 才「写脚本、模板、skill、实测文档」。分配表又给负责 A 的主会话填写「S1、S2 合入后」作为依赖。**改法**：将 A 定为独立 CLI 预研，列出原生命令、日志、各自判定，以及预计触及第 37 条时的临执行审查。包装器专属判定移到 S1 合入后。同步更正主会话依赖和「没有长任务」的表述。

11. **blocking｜逐次合并验收与推送顺序无法同时执行。** 计划「子代理分工与合并」写「每次合并前……合并后主会话跑第五节的验收再推送」，但步骤 D 是「正本提交并推送；`apply --repo global-claude`；安装 skill」，第五节又要求已回流和已安装。先合 S1 时 S2 规则尚未存在。 [CLAUDE.md](/Users/hongzefu/code/AgentMetaRules-hongzefu/CLAUDE.md)「计划执行模式」要求「合一个、审一个、push 一个」。**改法**：给 S1、S2 各自列出可在推送前完成的合并后闸门，通过即推送。把全局回流、skill 激活和稿件仓库核验留到正本推送后的上线验收。

## 主要问题

12. **major｜续接缺少参数、基线与会话归属约束。** 计划 §3.4 写「用 `codex exec resume <会话 id>`……只复核上轮 finding 与增量」，§1.1 的新调用则承诺显式 `-s`、`-C` 和审批配置。同版本 `codex exec resume --help` 未在子命令选项列出 `-s`、`-C`，一次复述冒烟也无法证明这些参数继承。**改法**：只续接本机制记录的审查会话，显式传本次提示词、旧新 SHA，并验证实际目录、沙箱和模型设置。无法复现原权限就启动固定新基线的只读审查。按 `AGENTS.md` 第 28 条区分原委派续审与向另一独立会话发消息。

13. **major｜模型回退、强度覆盖和 Astra 代际未定成一个契约。** 计划 §3.1 允许 Sol「按第 26 条顺序查」旧代，R3 又写「不换模型」，§1.1 同时开放 `--model` 和 `--effort`。K1 的原话是「最新的astra」，角色表却只指定冒烟用的 `gpt-6-astra`。**改法**：明确仅 Sol 可按同族顺序处理不可用，固定 Luna 为 `high`，拒绝角色表外的覆盖值。确定 Astra 是固定已测型号还是启动前选当时最新可用型号，将选择与失败条件同步到验收表。

14. **major｜全局适用范围缺少 AWS 分流。** 计划 §1.5 写「Claude Code 主会话经本机 Codex CLI 调用 GPT 系列模型」，并列「AWS Codex 的专属覆盖不变」。`AGENTS.md` 第 26 条 AWS 专属项写「主代理、所有角色子代理及任意层级的递归子代理，统一且仅允许」Astra + `ultra`。Claude 从 AWS 主机启动 CLI 时，两项入口条件会同时命中。**改法**：在第 38 条、全局摘录和启动入口明确当前方案适用的主机范围。AWS 未有兼容方案时排除这条入口，或者单独定义符合全部层级要求的 AWS 路径。

15. **major｜画图的写入边界尚无证据，第 35 条和工作树归属也缺落点。** 计划 §3.1 写「`workspace-write`，工作目录设为输出目录」，「盲区」承认「限定输出目录是否真的挡住别处写入，未测」。§3.2 还说「改仓库文件……只用 Claude」。**改法**：明确 Codex 写本次临时输出目录、Claude 核对后归档，或明确经授权的仓库写集与工作树归属。用同一有效权限分别验证目录内出图、目录外写入被拒，并读取实际可写根。把产物存在与边界通过分别报告。

16. **major｜全局 skill 安装被误列为已有例外。** 计划「子代理分配表」称「skill 安装属规则写明的例外」。`AGENTS.md` 第 35 条「不算违反的写入」列出的全局回流是「全局 `CLAUDE.md` 的标记块、`settings.json` 里规则写明的键」。已有 `greatlakes-usage` 的安装做法不能直接覆盖新路径及同名文件覆盖。**改法**：将实际配置根下 `skills/codex-call/SKILL.md` 的安装及覆盖范围写入待批准项，去掉已有例外的判断，安装后按第 35 条报告目标路径。

17. **major｜全局规则能回流，执行文件却没有全局定位和更新约定。** 计划 §1.4 写「复制到 `~/.claude/skills/codex-call/`」，runbook 两个实例都用相对路径 `scripts/codex_call.py`。`sync-targets.json` 的 `targets[name=global-claude]` 只把 `CLAUDE.md` 映射到 `common-global`，AWS 还有单独的配置路径。从任意目录加载 skill 后，无法由现有命令推得脚本、提示词头和 schema 的同版路径。**改法**：用已登记的正本检出定位脚本，脚本相对自身定位模板。把配置根、版本绑定、升级和依赖缺失时的行为写进 skill 与新机器流程。以未接入正本的目录验证实际调用。

18. **major｜验收没有覆盖用户真正看到的终端，以及 skill 的实际调用。** K5 要「在claude app里面正常显示」，第五节的 `CODEX_TUI` 只要求「跑一次，读 `task_complete`」。同节的 `SKILL_LIVE` 只要求「新开无头会话问 skill 列表」。后台 tmux 能产生日志，Claude App 仍可能没有打开或接对终端标签。**改法**：单列客户端显示验收，在目标 App 中确认所附会话、可见输出，以及可交互角色确实能输入。另从新会话实际触发一次 skill，核对加载来源和真实包装命令，列表自报只作线索。

19. **major｜并发命名与长任务收尾缺了可执行约定。** R5 规定会话名「`cc-codex-<角色>-<MMDDHHMM>`」，§3.5 要「同一条消息里起多个进程」。同角色同分钟必然同名。§3.3 要求 `EXIT_CODE=`，但 §1.1 没定义长 `exec` 的启动、日志及提前退出路径。**改法**：会话和输出目录使用同一调用唯一标识。按 `AGENTS.md` 第 7 条及 `CLAUDE.md`「Monitor 工具」补全 detached 启动、逐调用流式日志、退出码写入、监听和精确清理。`LONG_REVIEW` 至少覆盖自然完成和异常退出。

20. **major｜自动归档全文超出了现有留档口径。** 计划 §3.4 写「提示词、报告、判定行存进所在仓库并提交」，`AGENTS.md` 第 32 条写「给用户看的产出文件尽可能当轮归档」。对未公开稿件、邮件或连接器任务，`prompt.full.md` 可含内部上下文；第 11 条又会让提交立即推送，第 30 条对公开发布另有确认要求。**改法**：默认归档可留存的报告和判定摘要。把完整提示词、原始事件与临时报告的保留位置、归档内容和允许的目标仓库写明，公开发布照第 30 条处理。

21. **major｜稿件仓库的覆盖规则和推送验收仍未落实。** 计划阶段 E 写「`rules.py fix` 拉新规则；红线 14 加例外」，以 `GUARD_FIX=PASS` 验收。稿件仓库 [AGENTS.md 的红线 14](/Users/hongzefu/Desktop/motionjepa-paper-CoRLWorkshop/AGENTS.md) 写「一律派 `opus` 子代理去做」及「opus 不可用时停下报告」，项目文件开头又明确「块外的项目覆盖项优先于通用规则」。仅回流不会改变红线 14，`scripts/repo_guard.py` 的 `_fix` 也可输出 `GUARD_FIX=PASS … push=pending_user`。**改法**：明列红线 14 的精确替换句和用户确认范围。将标记块同步、标记外修改提交、目标分支远端 SHA 三项分别核验，明确 auto-memory 是本机步骤。

## 次要问题

22. **minor｜规则文件清单、插入位置与引用清单有漏项。** 计划第四节写「两份文件里『操作电脑』一项同步改」，「子代理分工与合并」却说 S2「只管 `AGENTS.md` 与 `CLAUDE.global.md`」，分配表才列回 `CLAUDE.md`。现有 `CLAUDE.md` 导言仍写「第 0–33 条」，`CLAUDE.global.md` 的文件首段与 `common-global` 块内各有一处条号说明。**改法**：三个位置列同样的 S2 写集，把第 38 条明确插在 `common-agents` 内第 37 条之后、附录 A 之前。同步更新导言及两处摘录清单，并在 `sync_rules.py` 的块输出里核对第 38 条实际进入回流内容。

SOL_PLAN_REVIEW=FAIL findings=22 blocking=11