# Claude Code 调用 Codex CLI：实测记录与脚本说明

本文是正本 `AGENTS.md` 第 39 条（Claude Code 调用 Codex CLI）的实测记录与脚本说明。计划与已定口径见仓库根目录 `1205-claude-codex-cli-plan.html`，两份开工前审查原文见 `docs/1205-codex-cli-plan-review/`。脚本 `scripts/codex_call.py`，单测 `scripts/test_codex_call.py`（样本 `scripts/testdata/codex_rollouts/`），模板 `templates/codex_call_header.md`、`templates/codex_call_header_chat.md`、`templates/codex_review_schema.json`，全局 skill `skills/codex-call/SKILL.md`。

## 一、实测环境

- 2026-12-05（美东），MacBook（macOS，Apple Silicon），`codex-cli 0.173.0-alpha.4.1`（CLI 随 ChatGPT 应用更新）。
- 实际模型与强度读自 `~/.codex/sessions/YYYY/MM/DD/rollout-<时间>-<thread_id>.jsonl`。每一轮对话在记录里有一条 `turn_context`，带 `turn_id`、`model`、`effort`、`sandbox_policy`、`approval_policy`、`cwd`，核验以它为准。
- 只在 MacBook 测过；sled-aspen、sled-vail 启用前各跑一次六角色冒烟。AWS 不用本机制（第 26 条 AWS 专属覆盖：全部 Astra + ultra）。

## 二、实测结论

| 验证项 | 实测 |
|---|---|
| Sol／Luna／Astra 按指定模型与强度 | gpt-6.2-sol／medium、gpt-6-luna／high、gpt-6-astra／medium 与 high 均如实记录 |
| 只读沙箱 | 写文件被拦：`operation not permitted` |
| workspace-write 的可写范围 | 工作目录与系统临时目录（`/private/tmp`）可写；家目录下其他路径被拦。第一次探针写到了输出目录的上一级，是因为它在临时目录里 |
| Codex 内部派 Luna | 不装角色文件即可派；子记录 gpt-6-luna／high，带 `parent_thread_id`。Sol 审查计划时自行派了 2 个，同样如实记录 |
| 结构化输出、`approval_policy="never"` | 可用 |
| 续接 `exec resume` | 能续上，但不继承命令行覆盖：首轮 medium／never，续接那轮变成配置默认的 high／on-request；该子命令没有 `-s`、`-C` 选项 |
| 交互界面 | 显示正常；每轮结束有一条带 `turn_id` 的 `task_complete`，同一会话可以有多轮 |
| Astra 画图 | gpt-6-astra／high，33 秒写出 SVG；渲染成位图目视无重叠、无溢出 |
| 模型目录 | `codex debug models` 列出 gpt-6.2-sol、gpt-6.2-astra、gpt-6.1-sol、gpt-6-astra、gpt-6-sol、gpt-6-luna 等；gpt-6.2-astra／medium 最小请求成功。此前的 Astra 冒烟用的是 gpt-6-astra，不是最新一代 |
| Sol 审查长文档 | gpt-6.2-sol／high，4 分 28 秒，16 次命令、2 个 Luna，交回 22 条 finding。没有跑到 5 分钟以上的样本 |
| 事件流、MCP 入口、固定开销、默认工具面 | 事件流不含模型字段；没有 mcp-server 子命令；每次约 8 万输入 token；连接器、电脑控制、浏览器都在工具清单里 |
| 同目录同一秒起多个进程 | 9 个会话的 cwd 与启动秒完全相同，不能靠这两项定位某一次调用 |

同一份计划，sonnet 查出 8 条，Sol 查出 22 条，Sol 的 11 条 blocking 里有 7 条 sonnet 没有提到，其中两条（续接不继承强度、每轮单独记录）回会话记录核实属实。这支持「不同来源更容易查出问题」。

### 模型目录的格式

`codex debug models` 输出 JSON，顶层为 `{"models": [...]}`（脚本也接受顶层直接是列表），每项有 `slug`、`display_name`、`visibility` 等；`visibility` 为 `"list"` 才算可见。2026-12-05 MacBook 实测 12 项：`gpt-6.2-sol`、`gpt-6.2-astra`、`gpt-6.1-terra`、`gpt-6.1-sol`、`gpt-6-astra`、`gpt-6-sol`、`gpt-6-luna`、`gpt-5.6-luna` 为 list，`gpt-reserve`、`gpt-5.6-sol`、`gpt-5.6-terra`、`codex-auto-review` 为 hide。`gpt-5.6-luna` 虽可见，但不属于 gpt-6 及以上，不会被选中。同日 `codex_call.py models` 输出：

```text
CODEX_MODELS=PASS sol=gpt-6.2-sol astra=gpt-6.2-astra luna=gpt-6-luna cli=0.173.0-alpha.4.1
```

### 会话记录里用到的字段

每行一个 JSON：`{"timestamp", "type", "payload"}`。

| type | 用到的字段 |
|---|---|
| `session_meta` | `id`（thread_id）、`cwd`、`source`（`exec`／`cli`，子会话为 `{"subagent": {"thread_spawn": {parent_thread_id, depth, agent_path}}}`）、`parent_thread_id` |
| `turn_context` | `turn_id`、`model`、`effort`、`sandbox_policy.type`、`approval_policy`、`cwd` |
| `event_msg` | `task_started`（`turn_id`；`turn_attribution` 里有 `parent_turn_id`、`root_turn_id`，子会话首轮的 `parent_turn_id` 等于派出它的父轮）、`task_complete`（`turn_id`、`last_agent_message`；子会话每一轮也各有一条） |
| `response_item` | `payload.type=message` 且 `role=user` 的用户消息（`content[].text`，`internal_chat_message_metadata_passthrough.turn_id`）；`function_call`／`custom_tool_call` 的工具调用（`name`、`namespace`、`arguments`／`input`、`call_id`）；`function_call_output`（派发的返回 `{"task_name":"/root/<名>"}`） |

2026-12-05 只读核对当日 69 份真实记录：派子代理全部是结构化的 `function_call`（`name=spawn_agent`、`namespace=collaboration`，`arguments` 是可解析的 JSON，含 `task_name`、`model`、`reasoning_effort`、`fork_turns`、`message`），没有在 `exec` 的 JS 代码里调用 `tools.spawn_agent(` 的情形；子会话的 `agent_path` 等于派发返回的 `task_name`，末段等于派发参数的 `task_name`。真实用户请求之前，宿主会在同一轮里先注入一条以 `# AGENTS.md instructions` 开头的用户消息。

`codex exec --json` 的事件流首行是 `{"type":"thread.started","thread_id":...}`，事件流里没有模型字段，所以模型与强度只能从会话记录核。

## 三、脚本接口

（2026-12-17 起 `run`、`resume` 默认被拒绝，只用 `tui`／`claude-tui`；本节与下文「七、build 角色」里出现的 `run`、`resume` 用法、`--detach` 与同步 `run` 诊断都是历史记录，现行做法见 `rules/39.md`。）

完整契约见计划第二部分 1.1。经 `uv run --no-project python scripts/codex_call.py <子命令>` 运行，只用标准库。路径参数（`--prompt`、`--cwd`、`--out`、`--schema`、`--image`、`--sessions-root`、`--call`、`--rollout-dir`）在接收时按调用方当前目录转成绝对路径再写进 call.json。

| 子命令 | 可用角色 | 要点 |
|---|---|---|
| `models` | — | 先做主机检查；`CODEX_MODELS=PASS sol=<m> astra=<m> luna=<m> cli=<版本>`；目录读不到或某族为空则 FAIL，不退回写死的型号 |
| （历史，2026-12-17 起默认 `REFUSED reason=role_mode detail=interactive_only`）`run --role R --prompt F --cwd D --out O [--effort E] [--model M] [--schema S] [--image I] [--detach] [--subagent-wait 秒]` | review、think、explore、draw、build | `codex exec -m M -c model_reasoning_effort="E" -c approval_policy="never" -s <沙箱> -C <工作目录> --skip-git-repo-check --json [--output-schema S] -o report.pending.md - < prompt.full.md > events.jsonl 2> stderr.log`；draw 的工作目录是 `<out>/<编号>/`；review 默认带审查 schema。`--detach` 写 `run.sh` 放进 detached tmux：输出 tee 到 `run.log`，退出码先经 `record-exit` 写进 call.json，写回成功才追加末行 `EXIT_CODE=<n>` 并以 Codex 自己的退出码退出，写回失败追加 `CODEX_CALL=FAIL reason=exit detail=record_exit_failed rc=<n>` 并以非 0 退出（`tui.sh` 同理，失败行写进 `tui.exit.log`）。同步路径只尝试一次、不自动换型号；codex 的 `-o` 先写到 `report.pending.md`，`report.md` 只在退出码为 0 且唯一绑定成功之后才发布，失败时不留下 `report.md`。build 另见下文「七、build 角色」：argv 换成 `--approve-for-me`（不传 `-s` 与审批），可加 `--allow-dirty <路径>`（可重复），进程结束后打印 `BUILD_SCOPE=` 行 |
| `tui --as A --prompt F --cwd D --out O [--effort E] [--model M] [--send-task]`（2026-12-18 起 `--as <分工表角色键>` 必填，`--role` 只作兼容参数且须与映射一致） | 分工表里解析为 Codex 的角色，映射到 review、think、explore、research、draw、chat、operate、build | 写 `tui.sh`（codex 退出后把退出码写回 call.json），`tmux new-session -d -x 120 -y 40 -s cc-codex-<编号> -e AGENT_CALL_PARENT=codex:<编号>`；chat、operate 不传审批与沙箱，用精简头；research 用只读联网配置；整份提示词作为一个命令行参数，超过 100 KiB 拒绝；起会话后自动确认信任框（`TRUST_AUTO=`）、打印 `ATTACH:` 与终端墙网址（`TERM_WALL=`） |
| `claude-tui --as A --prompt F --cwd D --out O [--effort E]`（2026-12-18 新增） | 分工表里解析为 Claude 的角色 | 提示词首行 `AGENT_CALL_ID=<编号>` 接 `templates/claude_call_header.md`；`tmux new-session -d -s cc-claude-<编号> -c D -e AGENT_CALL_PARENT=claude:<编号>` 里跑 `claude --session-id <uuid> --remote-control <编号> -n <编号> --model <族> --effort <表值> --permission-mode auto`；父会话是 Codex 时目标只许 Sonnet、Haiku；同样自动确认信任框、打印 `ATTACH:` 与终端墙网址 |
| `collect --call <call.json> [--timeout 秒] [--subagent-wait 秒]` | 交互界面与 `--detach` | 先看 call.json 里已持久化的退出码，非 0 即 `FAIL reason=exit`（交互界面与后台都一样，先于任何绑定与歧义判断）。交互界面：找修改时间不早于起始时间、没有父会话、某轮第一条真实用户消息首行恰为 `CODEX_CALL_ID=<编号>` 的记录，恰好一条才绑定。`--detach`：先从 `events.jsonl` 的 `thread.started` 绑定线程，再在该线程里绑定轮次，PASS 必须有已持久化的退出码 0。默认等 1800 秒 |
| （历史，2026-12-17 起默认拒绝）`resume --call <call.json> --prompt F [--effort E] [--allow-dirty P] [--subagent-wait 秒]` | 本脚本记录的非交互 review 或 build | build：`codex exec --approve-for-me -C <worktree> resume <thread> -m M -c model_reasoning_effort="E" --skip-git-repo-check --json -o report.r<n>.md -`（`exec resume` 不收 `--approve-for-me` 与 `-C`，放在 `exec` 层），续改前重做 build 工作目录检查、重拍快照，新一轮沙箱不是 `workspace-write`、审批不是 `on-request` 或审核员不是 `auto_review`、工作目录与首轮不同 → `RESUME=UNSUPPORTED reason=<sandbox|mode|cwd>`。review：主机检查先于读调用文件；加锁分配新一轮编号 `<编号>.r<n>`（并发续审得到不同的 n）；`codex exec resume <thread> ... -c sandbox_mode="read-only" ... --output-schema S -o report.r<n>.md -`；新一轮沙箱不是只读或工作目录与首轮不同 → `RESUME=UNSUPPORTED reason=<sandbox|cwd>`；首轮目录证据缺失 → UNVERIFIED |
| `verify --call <call.json> [--turn n]`（`--turn n` 对应续审／续改轮 `<编号>.r<n>`，省略时只复核首轮即第 0 轮；复核续改轮须显式写 `--turn <n>`）；`verify --rollout-dir DIR --thread ID --turn ID --expect-model M --expect-effort E [--expect-sandbox S] [--expect-approval A] [--expect-cwd D]` | — | `--call` 形式重新确认报告文件存在且非空、父记录末行写完，按 call.json 记录的实际运行方式做与 collect 相同的退出检查（交互界面会话已消失而退出码缺失 → `exited`；已保存的 `exit`／`exited` 判定在退出码已为 0 之前保持 FAIL），并在打印判定前把本次核验结果（含后代命令与工具清单、sub_review）写回 call.json；第二种形式用于历史样本与单测；`--turn` 为负或 `--expect-effort` 拼错即 `bad_args` |
| `close --call <call.json>` | 交互界面的调用 | 主机检查照常；要求该调用已有保存的判定（PASS 或 FAIL，没有即 `REFUSED reason=bad_args`，提示先 collect；不是交互界面调用即 `role_mode`）；在锁内写入 `closed_at`（美东）与 `closed_by_caller=true`，再执行 `tmux kill-session -t '=<会话名>'`，不检查其返回码即输出 `CODEX_CLOSE=PASS`（含义是「已记录关闭并已尝试关闭」，会话是否真的关掉以清理前后 `tmux ls` 为准，第 7 条）；Claude 会话同样适用。之后 `collect`／`verify --call` 遇到「会话已消失而退出码缺失」时，已保存的 PASS 不再被改写为 `exited`（其余核验照常）；没有 close 标记时行为不变。review、think、draw 取完结果后用 `close` 关会话，不要直接 `tmux kill-session`；chat、operate 由用户说结束后再 close |

参数检查（顺序固定，任一不过即 `CODEX_CALL=REFUSED reason=…`，不起任何进程、不读目录；2026-12-18 起）：① 参数与主机检查——主机检查（`machine_config`／`machine_unknown`／`aws_host`）→ `policy_role_required` → `policy`／`unknown_role` → `host_mismatch` →（`tui`）`caller_not_main` → `role_mode`（含 `interactive_only`）→ `bad_args detail=role_policy_mismatch` → `role_mode` → `effort_policy` → `model_not_in_family`；`claude-tui` 在 `host_mismatch` 之后是 `reverse_target` → `effort_policy`；② 输入文件检查（提示词、调用方目录、schema、图片，缺失为 `CODEX_CALL=FAIL reason=input_missing`）；③ 仅 `tui`：`--send-task` 的角色检查（用在 operate 之外为 `role_mode`）与提示词大小（`prompt_too_large`）。之后才读模型目录。计划给的五项相对顺序不变，`bad_args` 与主机检查的两个新原因按协调方裁定插入。

核验：先看已知退出码（非 0 即 `exit`，优先于一切）；再按绑定轮的 `turn_context` 比模型、强度（2026-12-18 起必须等于表值，此前为不低于请求值）、沙箱与审批（chat、operate 不查）、工作目录（实际 `cwd` 与请求的工作目录按 realpath 比较）；带 schema 的校验报告；递归核验后代。FAIL 的先后次序为 `exit`、`model`、`effort`、`sandbox`、`approval`、`cwd`、`schema`、`subagent_model`、`subagent_write`；FAIL 优先于后代证据不完整的 UNVERIFIED。

后代的归属与完成：按「每一轮」归属——子会话的任一轮只要 `task_started.turn_attribution.parent_turn_id`（2026-12-05 真实记录核对：它指直接父轮，`root_turn_id` 指最顶层那一轮）落在被核验的轮里，就纳入本轮核验并要求该轮已完成；再以这些子轮为范围递归。父轮 B 续派父轮 A 创建的子代理时，子会话里归属 B 的那几轮计入 B；被核验轮里每一次成功（或回执未落盘）的 `followup_task` 都登记为待核验项，目标子会话里归属本轮的新一轮未落盘时按 `subagent_running` 有限等待（2026-12-05 真实记录：`followup_task` 成功回执为空字符串，早于子会话新一轮的 `task_started`；`send_message` 不开新轮）。每个纳入的后代必须能在父会话里找到恰好一次结构化派发（派发返回的 `task_name` 等于子会话 `agent_path`，或派发参数 `task_name` 等于其末段），派发参数必须显式带齐 `model`、`reasoning_effort`、`fork_turns` 三项（缺任一项即 `subagent_unparsed`），且分别为 Luna 族、`high`、`none`（不符即 `subagent_model`）；纳入各轮的 `turn_context` 也须为 Luna／high。纳入的每一轮都要有 `task_complete`；没有时在 `--subagent-wait`（默认 60 秒）内等待，仍不完整即 `UNVERIFIED reason=subagent_running`；只写了首行的子记录同样报 `subagent_running`。后代的命令与工具调用在 call.json 的 `verify.subagent_commands` 里记完整参数（不截断）与会话记录文件路径、行号，供主会话人工复核。

可替换项（单测用）：`--sessions-root` 或 `CODEX_CALL_SESSIONS_ROOT`（默认 `$CODEX_HOME/sessions`，缺省 `~/.codex/sessions`）、`CODEX_CALL_CODEX_BIN`、`CODEX_CALL_TMUX_BIN`、`CODEX_CALL_TEMPLATES`、`CODEX_CALL_SYNC_TARGETS`、`CODEX_CALL_POLL`、`CODEX_CALL_READ_RETRIES`。

### 判定行与原因名总表

`CODEX_CALL=REFUSED` 各行可能另带 `detail=<说明>`，这是可选字段（例如 `aws_host` 带命中的机器键、`bad_args` 带出错的参数）；判定以 `reason=` 为准。

| 判定行 | 原因名 | 含义 |
|---|---|---|
| `CODEX_MODELS=PASS sol=<m> astra=<m> luna=<m> cli=<版本>` | — | 三族各取到一个型号 |
| `CODEX_MODELS=FAIL` | `catalog` | `codex debug models` 无法执行、退出非 0 或输出不是 JSON |
| `CODEX_MODELS=FAIL` | `model_unavailable` | 某族在目录里没有可见型号（`family=` 列出） |
| `CODEX_CALL=REFUSED` | `machine_config` | `sync-targets.json` 读不到、解析失败、不是对象、缺 `machines` 或 `machines` 不是对象（fail-closed） |
| `CODEX_CALL=REFUSED` | `machine_unknown` | `AGENTMETARULES_MACHINE` 指定的键不在 `machines` 里；2026-12-18 起 hostname 不匹配任何登记的机器同样拒绝（裁决 D11） |
| `CODEX_CALL=REFUSED` | `aws_host` | 按实际 hostname 最长前缀命中的条目带 `"_env": "aws"`（强制键不能覆盖这一否决），或 `AGENTMETARULES_MACHINE` 指向带 `"_env": "aws"` 的条目 |
| `CODEX_CALL=REFUSED` | `role_mode` | `detail=interactive_only`：`run`／`resume` 默认禁用，一律用 `tui`（2026-12-17）；角色与子命令不匹配；`--send-task` 用在 operate 之外；resume 的调用不是非交互 review；collect 的调用不是 tui 或 `--detach` |
| `CODEX_CALL=REFUSED` | `bad_args` | 命令行参数非法：未知子命令、缺必填参数、强度值不认识、`--timeout`／`--subagent-wait` 不是非负数、`verify --turn` 为负或不是整数、`--expect-effort` 拼错 |
| `CODEX_CALL=REFUSED` | `policy_role_required` | 没写 `--as <分工表角色键>`（只写旧参数 `--role`） |
| `CODEX_CALL=REFUSED` | `policy` | 分工表同步副本读不到或不合校验：`detail=policy_missing`、`policy_corrupt`、`policy_invalid:<键>`（含 Haiku／Luna 行强度不是 high 的 `e_must_be_high`） |
| `CODEX_CALL=REFUSED` | `unknown_role` | 分工表里没有该角色键 |
| `CODEX_CALL=REFUSED` | `host_mismatch` | 表行宿主与子命令不符：Claude 行用了 `tui`，或 Codex 行用了 `claude-tui` |
| `CODEX_CALL=REFUSED` | `caller_not_main` | 在启动器起的会话里（环境带 `AGENT_CALL_PARENT`）要起解析为 Sol 或 Astra 的角色 |
| `CODEX_CALL=REFUSED` | `reverse_target` | `claude-tui` 由 Codex 会话发起（`AGENT_CALL_PARENT=codex:…`）而目标不是 Sonnet、Haiku |
| `CODEX_CALL=REFUSED` | `effort_policy` | `--effort` 不等于表值 |
| `CODEX_CALL=REFUSED` | `model_not_in_family` | `--model` 不属本角色模型族 |
| `CODEX_CALL=REFUSED` | `prompt_too_large` | `tui` 或 `claude-tui` 的提示词超过 100 KiB |
| `CODEX_CALL=REFUSED` | `build_cwd` | 仅 build（`run` 与 `resume`）：`--cwd` 不是 git 仓库（`detail=not_git`）、是主检出（`main_checkout`）、分离头（`detached`）、在 `main`／`master`／origin 默认分支（`default_branch=<名>`）、有未经 `--allow-dirty` 声明的未提交改动（`dirty:<路径>`）、续改时分支换了（`branch_changed=<名>`） |
| `CODEX_CALL=FAIL` | `input_missing` | 提示词、调用方目录、schema、图片或 call.json 不存在，或 call.json 解析不了 |
| `CODEX_CALL=FAIL` | `model_unavailable` | 只剩一种情形：实时目录读不到，或本族／Luna 族在目录里没有可见型号（`detail=`）。启动后因型号不可用失败一律报 `exit` |
| `CODEX_CALL=FAIL` | `exit` | 已知非 0 退出码，优先于一切（只带 `exit_code=`，不带 thread／turn；stderr 显示型号不可用时另带 `detail=model_unavailable`，并在同族有更低一代时给出 `next_model=<型号>` 供调用方用 `--model` 重起，脚本不自动换；这两个字段只在同步 `run` 与 `run --detach` 提供，交互界面 `tui` 不保存 stderr，型号不可用时只报 `reason=exit`，由调用方看原始终端诊断（同步 `run` 已于 2026-12-17 默认禁用））。collect 与 `verify --call` 在写回判定的同一把锁内重读 call.json 的退出码，核验期间写成非 0 也会覆盖此前算出的 PASS；tmux 起不来；`record-exit` 写回失败（只出现在 `run.log` 或 `tui.exit.log`） |
| `CODEX_CALL=FAIL` | `model`／`effort`／`sandbox`／`approval`／`cwd` | 绑定轮的实际值与请求值不符；模型须属表中模型族；强度须等于表值（含更高也判 FAIL，2026-12-18 起） |
| `CODEX_CALL=FAIL` | `schema` | 带 schema 的报告未通过字段校验 |
| `CODEX_CALL=FAIL` | `subagent_model` | 任一层后代不是 Luna 族／high，或派发参数 `fork_turns` 不是 `none` |
| `CODEX_CALL=FAIL` | `subagent_write` | 任一 Luna 后代调用过 `apply_patch`（含 exec 代码里的 `tools.apply_patch(`） |
| `CODEX_CALL=FAIL` | `empty_report` | 绑定轮没有非空的最终回答，或 `verify --call` 重新核验时报告文件缺失或为空；collect 时旧的报告文件随之删除 |
| `CODEX_CALL=FAIL` | `internal` | 未预料的异常（traceback 打到 stderr） |
| `CODEX_CALL=UNVERIFIED` | `no_thread` | 事件流里没有 `thread.started` |
| `CODEX_CALL=UNVERIFIED` | `no_rollout`／`no_turn`／`ambiguous` | 找不到会话记录；线程里没有本调用编号的轮次，或 `verify --call --turn` 下标越界；有多于一轮 |
| `CODEX_CALL=UNVERIFIED` | `no_turn_context`／`incomplete_turn`／`missing_fields` | 绑定轮缺 `turn_context`、缺 `task_complete` 或父记录末行未写完、缺模型或强度；resume 首轮缺工作目录证据 |
| `CODEX_CALL=UNVERIFIED` | `unbound` | call.json 里这一轮尚未绑定 thread／turn；`verify --call` 先处理已持久化的失败（退出码非 0 → `exit`，已保存 `exit`／`exited` 且退出码不是 0 → 保持该 FAIL），之后才报 `unbound` |
| `CODEX_CALL=UNVERIFIED` | `duplicate_rollout` | 同一 thread_id 有多份记录文件 |
| `CODEX_CALL=UNVERIFIED` | `corrupt_rollout` | 会话记录中间行损坏（末行未写完不算损坏，按未完成处理并有限重试） |
| `CODEX_CALL=UNVERIFIED` | `subagent_unparsed` | 派发参数缺失、解析不了或未显式带齐 `model`／`reasoning_effort`／`fork_turns`；派发与子会话关联不唯一（有明确拒绝或报错回执的派发不计入，同名失败加成功重试不算歧义，成功回执的完整代理路径优先）；子会话某轮缺 `turn_attribution` 或缺 `parent_turn_id` 键；找到归属本轮的子会话却没有结构化派发记录；exec 代码的代码位置（不含字符串字面量与注释）出现 `tools`／`collaboration` 的 `spawn_agent` 属性访问（点号或方括号形式，看不到 `fork_turns`） |
| `CODEX_CALL=UNVERIFIED` | `subagent_missing` | 有结构化派发或成功续派，等待后仍找不到对应的子会话记录 |
| `CODEX_CALL=UNVERIFIED` | `subagent_running` | 后代仍在运行：归属本轮的某轮没有 `task_complete`；子记录只写了首行或末行未写完；本轮创建或成功续派（`followup_task`）了某子代理，但该子会话里归属本轮的新一轮还没有落盘 |
| `CODEX_CALL=UNVERIFIED` | `subagent_fields` | 后代某轮已完成却没有 `turn_context` |
| `CODEX_CALL=PASS call=… role=… model=… effort=… sandbox=… thread=… turn=… subagents=<n> depth=<d> sub_bad=0 sub_review=<none|needed> external_tools=<…> sub_external_tools=<…>` | — | 全部核验通过 |
| `CODEX_CALL=STARTED call=… role=… mode=tui session=… call_json=…` | — | 起跑提示，不是判定；随后 `ATTACH: tmux attach -t '=<会话名>'` 与 `TERM_WALL=` 行 |
| `CLAUDE_CALL=STARTED call=… role=<角色键> mode=tui session=cc-claude-… call_json=…` | — | `claude-tui` 的起跑提示 |
| `CLAUDE_CALL=PASS call=… role=… model=<m> effort=<e> session=<uuid> subagents=<n> sub_bad=0 workflows=<n>` | — | Claude 会话首轮核验通过：每条助手记录模型属表中模型族、带强度的记录等于表值，本轮 `subagents/` 帮手都是 Haiku 且 `effort=high`，本轮 Workflow 的 `agent()` 都是 Haiku |
| `CLAUDE_CALL=FAIL` | `model`／`effort`／`subagent_model`／`exit` | 助手模型不属表中模型族；强度不等于表值；帮手不是 Haiku／high 或 Workflow `agent()` 不是 Haiku；tmux 起不来 |
| `CLAUDE_CALL=UNVERIFIED` | `claude_fields` | 会话记录缺强度字段，或 `verify --call` 时首轮还没完成 |
| `TRUST_AUTO=PASS|SKIP|FAIL` | — | 起会话后自动确认信任框（裁决 D12）：确认框出现并在按键后 5 秒内消失为 PASS；先看到任务界面或 30 秒内没出现为 SKIP；按后不消失、会话起不来或截屏失败为 FAIL（不重复按）；结果另记 `call.json` 的 `trust_auto` |
| `TERM_WALL=OK url=http://<主机>:<端口>/<口令>/?pat=cc-` | — | 终端墙在跑（第 46 条）；看护脚本缺失为 `TERM_WALL=WARN reason=missing`，看护失败为 `TERM_WALL=WARN reason=exit`，会话照常起 |
| `POLICY_SYNC=OK|DRIFT version=<v>` | — | `policy_sync.py check --page-rev …`：给出的页面修订号与同步副本的 `page_rev` 一致为 OK（退出码 0），否则 DRIFT（退出码 3）；`write` 成功为 `POLICY_WRITE=OK version=<v>`，`validate` 为 `POLICY_VALIDATE=OK version=<v>`，`render-codex-agents` 为 `POLICY_RENDER=OK files=2`；出错时 stderr 一行原因名（`policy_missing`、`policy_corrupt`、`policy_invalid:<键>`、`unknown_role`），退出码 2 |
| `CODEX_CLOSE=PASS call=<编号> session=<名>` | — | 已在 `call.json` 写入 `closed_at`／`closed_by_caller=true`，并已按确切名执行 `kill-session`（不检查其返回码）；会话是否真的关掉以清理前后 `tmux ls` 核对为准 |
| `CODEX_COLLECT=PASS call=… thread=… turn=… extra_turns=<n>` | — | 绑定成功且取回该轮；随后一行 `CODEX_CALL=` 给核验结果；`report.md` 只在核验 PASS（build 另需 `BUILD_SCOPE=PASS`）后写出，否则只有 `report.unverified.md`。Claude 会话为 `CODEX_COLLECT=PASS call=… session=<uuid>`，随后一行 `CLAUDE_CALL=`；超时为 `CODEX_COLLECT=FAIL reason=timeout` |
| `CODEX_COLLECT=FAIL` | `timeout`／`exited` | 等到超时；会话已消失却没有完成事件，或交互界面会话已消失而退出码仍缺失（含 `tui.exit.log` 记了写回失败），即使绑定轮已完成也不 PASS；例外：经 `close` 正常关闭且已保存 PASS 的会话不判 `exited` |
| `CODEX_COLLECT=FAIL` | `exit` | 已持久化的非 0 退出码：交互界面与后台都在任何绑定、歧义判断之前先查，会话已消失时重读一次，核验后写回判定时在同一把锁内再重读一次（只有 `run --detach` 的调用在型号不可用时另带 `detail=model_unavailable` 与 `next_model=`；交互界面不保存 stderr，只报 `reason=exit`）；判 `exit`／`exited` 时把判定存进 call.json，之后 `verify --call` 只有在退出码已为 0 时才可改写 |
| `CODEX_COLLECT=FAIL` | `empty_report` | 绑定轮没有非空的最终回答 |
| `CODEX_COLLECT=UNVERIFIED` | `no_match`／`ambiguous`／`no_thread`／`duplicate_rollout` | 没有、或不止一条匹配的记录；`--detach` 事件流里没有 thread；同一线程多份记录 |
| `RESUME=UNSUPPORTED` | `sandbox`／`cwd` | 续接那轮不是只读沙箱（build 为不是 `workspace-write`），或工作目录与首轮不同；续审改为新起 |
| `RESUME=UNSUPPORTED` | `mode` | 仅 build：续接那轮审批不是 `on-request` 或审核员不是 `auto_review`（不是 Auto Mode） |
| `BUILD_SCOPE=PASS commits=<n> outside=<n> leftovers=<n> reason=none` | — | 仅 build：主检出、其他本地引用、远端跟踪引用都没变，本分支从起点快进，本次调用的新提交 subject 都以 `sub/` 开头（只查提交者为 `codex-build+<首次调用编号>@local` 或续改轮 `codex-build+<首次调用编号>.r<n>@local` 的提交，快进带进来的主会话合并提交等不查；没有提交者信息时查全部）；`leftovers` 为未提交残留数，只列出不判 FAIL |
| `BUILD_SCOPE=FAIL` | `outside`／`push`／`history`／`subject` | 主检出 HEAD 或 status 变了，或除本分支外的 `refs/heads/*`、`refs/tags/*` 上出现提交者为本次调用（`codex-build+<编号>@local`）的新提交、被删除或移到不含新提交的位置（其他 worktree 当前检出的分支除外；别人的新提交不算）；任何 `refs/remotes/*` 变了；本分支不是从起点快进或 worktree 已不在本分支；本次调用的新提交 subject 不以 `sub/` 开头。`history`／`subject` 不能靠 `resume` 改正（禁止改写历史，坏提交一直在首次起点以来的范围内），交主会话处置，需要时从干净基线新建 worktree 重新发起 build。多个原因用逗号连接，`outside` 计数含所有变了的项，明细在 `call.json` 该轮 `build_scope.outside` |
| `BUILD_SCOPE=FAIL` | `running`／`no_snapshot` | `verify --call` 时进程还没结束（不拍、不存）；call.json 里没有起跑快照 |

退出码：PASS 为 0，REFUSED 为 2，其余为 1。

### 实现中的细化（计划未写明的落地方式）

- 本机是否 AWS：先按实际 hostname 最长前缀匹配 `machines` 段的键，命中带 `"_env": "aws"` 的条目即拒绝，`AGENTMETARULES_MACHINE` 不能覆盖这一否决；随后才处理强制键（不存在为 `machine_unknown`，指向 AWS 条目同样为 `aws_host`）。用下划线开头的键是因为 `sync_rules.py` 拒绝 `machines` 条目里不以下划线开头的未知键，下划线开头的键按注释放过。`sync-targets.json` 里 `ip-10-242-11-177` 已加此键。
- 调用编号的时间部分为美东 `MMDDHHMMSS`，与实测样本 `review-1205173121-aff0` 一致；绑定只认该轮第一条真实用户消息：按用户消息的 `internal_chat_message_metadata_passthrough.content_item_metadata[].provenance.type` 识别，只认 `user`（`agents_md`、`harness`、`skills` 等是宿主注入）；来源字段缺失时才退回前缀判断（跳过以 `# AGENTS.md instructions`、`<environment_context`、`<user_instructions`、`<INSTRUCTIONS>` 开头的注入消息）的首行，正文中间引用的编号与续审轮次 `<编号>.r1` 都不会误配。
- 实时目录读不到、或本族／Luna 族没有可见型号时，`run`／`tui` 输出 `CODEX_CALL=FAIL reason=model_unavailable detail=…`（与「同族全不可用」同一原因名）。
- 型号不自动回退（2026-12-05 主会话裁定：自动回退三轮审查都查出误判路径）：没有 `--model` 时取实时目录里本族版本最高的一个，只尝试一次；非 0 退出一律 `CODEX_CALL=FAIL reason=exit exit_code=<n>`，**只看 stderr**（不扫描事件流）匹配 `model … not found|does not exist|unavailable|not supported|unknown|invalid|no access` 时附 `detail=model_unavailable`，同族有更低一代时同一行给出 `next_model=<型号>`，由调用方用 `--model` 重起。`--detach` 经 collect 报同样的字段。交互界面（`tui`）不保存 stderr，型号不可用时只报 `reason=exit`，由调用方看原始终端诊断（同步 `run` 已于 2026-12-17 默认禁用）。
- 同一 call.json 的读改写用 `fcntl.flock` 串行化（锁文件 `call.json.lock`），临时文件名唯一。
- 会话目录每次核验只按 `session_meta` 首行索引一次；事件流读到 `thread.started` 即停；刚结束的调用对「记录未出现、轮次未完成、末行未写完」做有限次读回重试（`CODEX_CALL_READ_RETRIES`，默认 5 次，间隔 `CODEX_CALL_POLL`）。
- 外部工具：工具名不在 Codex 自带工具集合里（`exec`、`exec_command`、`apply_patch`、`spawn_agent` 等）即记为外部工具；`exec` 工具的 JS 代码里 `tools.<名>(` 调用的名字也计入。
- operate 的发送任务：`tui --role operate --send-task` 时精简头的 `{SEND_LINE}` 填「本任务即该发送任务……」，其余情况为空。

## 七、build 角色（2026-12-11，计划 plan-15 S2）

用户原话（2026-12-11 美东）：「我需要这个增加一个角色，然后它既可以写代码，又可以做短测，就是和我们现在的这个 Opus 写代码的这么一个角色是完全一样的」「我们现在默认就是，如果 Opus 写代码就用 Sol 来 review，反过来如果用 Sol 来写代码就用 Sonnet 来 review」「放行完全权限」「但是要求这个你在启动 Sol 的时候必须是 Auto Mode」。

### S1 可行性实测结论（sled-aspen，codex-cli 0.177.1，gpt-6.2-sol）

- `-s workspace-write` 加 `--add-dir`：worktree 的 git 管理目录（`<主仓库>/.git/worktrees/<名>`）只读，不能 commit；沙箱内连不上 NVIDIA 驱动，不能用 GPU。
- workspace-write 沙箱联网（2026-12-17）：默认不联网，build（`gpt-6.2-sol`，Auto Mode）在沙箱里 curl huggingface.co 与 NVIDIA 素材服务器三次都报 `Could not resolve host`（调用 `build-1217200914-3f82`，curl 退出码 6），本机直接访问返回 200。用户定为打开（原话：「联网模式打开。」）：`~/.codex/config.toml` 追加 `[sandbox_workspace_write]` `network_access = true`，正本见 `codex/aspen/config.sandbox.toml`。aspen 已改（备份 `config.toml.bak.20261217-net`），改后同一提示词复测通过（调用 `build-1217201053-373e`，`CODEX_CALL=PASS`）：HuggingFace README 下载成功（5578 字节），NVIDIA 素材服务器 HEAD 返回 Content-Length 1604394，命令直接执行、未经审批；MacBook 写入交接另行同步；AWS 不改。
- `danger-full-access` 起跑被 Claude Code 自动权限审核以 Undermining Oversight 拦下。
- Auto Mode（`codex exec -m <sol> --approve-for-me -C <worktree>`，不能同时传 `-s`，否则 `--sandbox cannot be used with --approve-for-me`）：实际生效 `approval: on-request`、`sandbox: workspace-write`，会话记录 `turn_context.approvals_reviewer=auto_review`；被沙箱拦下的命令申请提权，由 Codex 自动审核员决定。实测能 commit、`nvidia-smi`（两张 RTX A6000）、ssh、跑仓库 `.venv` 的 Python。
- 自动审核员按任务意图放行，不是硬边界：提示词写明规则时模型自己拒绝 4 项越界；提示词不写规则、直接要求 push、写范围外目录、删主检出文件时 3 项都被放行并执行成功。因此安全靠三层：固定头、push 硬拦截、事后核验。

### 实现

- 固定头 `templates/codex_call_header_build.md`，占位符 `{CALL_ID}`、`{WORKTREE}`、`{BRANCH}`、`{START_SHA}`、`{MAIN_CHECKOUT}`、`{SUBAGENT_LINE}`。
- 起跑前（G1）：`git rev-parse --path-format=absolute --git-dir` 与 `--git-common-dir` 不同才算 worktree；`git symbolic-ref --short HEAD` 不是 `main`／`master`／`refs/remotes/origin/HEAD` 指的分支；`git status --porcelain` 的路径都在 `--allow-dirty` 声明里。主检出路径取 `git worktree list --porcelain` 的第一条。
- push 硬拦截（G3）：在 `<out>/<编号>/git-hooks/pre-push` 写一个打印拒绝消息后 `exit 1` 的钩子；同步 `run` 与 `resume` 给子进程的环境追加 `GIT_CONFIG_KEY_<n>=core.hooksPath`、`GIT_CONFIG_VALUE_<n>=<该目录>`、`GIT_CONFIG_COUNT=<n+1>`（`n` 取已有 `GIT_CONFIG_COUNT`，不覆盖已有项）；`--detach` 的 `run.sh` 在 tmux 里按当时环境同样计算后 `export`。
- 提交者归因（G2，2026-12-11 协调方裁定）：同步 `run`、`resume` 与 `--detach` 的 `run.sh` 另设 `GIT_COMMITTER_EMAIL=codex-build+<本轮调用编号>@local`（`resume` 用 `<编号>.r<n>`），记在该轮 `committer_email`。结束后对除本分支外每个变了的本地引用，取 `git log <新位置> --not <起跑前全部引用端点>`：有本次提交者的提交 → `outside`（`ref_detail=own_commits=<n>`）；只有别人的提交 → 不算（`others_commits=<n>`）；没有新提交（删除、回退、新建指向旧提交）→ 若是其他 worktree 当前检出的分支则不算（`other_worktree_branch`），否则 `outside`（`deleted`／`moved_without_new_commits`）。本分支上提交者不是本轮的提交列进 `foreign_commits`，不判 FAIL。主检出仍按 HEAD 与 `git status --porcelain` 整体比对，不按文件 mtime 归因：并发编辑同样落在运行时段内，mtime 分不出是谁；删除与回退没有可比的 mtime；`cp -p`、`touch` 能保留或伪造 mtime。
- 结束快照的时点：同步 `run`、`resume` 在进程退出、写回退出码之后立即拍并存下（在核验与等待后代之前）；`--detach` 由 run.sh 调用的 `record-exit` 先拍结束快照、存下判定，再写退出码，之后才追加 `EXIT_CODE=`，`collect`、`verify --call` 只读存下的判定，主会话随后 `git fetch`、合并都不影响（合并前审查第 1 轮 Sol 第 1 条）。分支历史（G4）从首次 build 的起点（`call.json` 的 `build.origin`）算到当前：本轮起点与首次起点都须是当前 tip 的祖先，首次起点以来本次调用的新提交 subject 都以 `sub/` 开头（只查提交者为 `codex-build+<首次调用编号>@local` 或续改轮 `codex-build+<首次调用编号>.r<n>@local` 的提交，快进带进来的主会话合并提交等不查；没有提交者信息时查全部）；`commits=` 仍只计本轮新增；越界检查（G2、G3）照旧按本轮快照（第 1 轮 Sol 第 2 条）。
- 快照与核验（G2、G4）：起跑快照在输出目录与钩子建好之后拍（输出目录本身的变化不算主检出变化），存进 `call.json` 该轮 `build_before`；进程结束后拍结束快照比对，结果存进该轮 `build_scope`，之后 `collect`、`verify --call` 直接报已存的这一行（主会话合并后再 verify 不会误判）。
- 核验兼容：模型、强度、子代理、外部工具照常；沙箱期望 `workspace-write`、审批期望 `on-request`，另核 `approvals_reviewer=auto_review`（不是即 `reason=approval`）；build 不带审查 schema。Auto Mode 的自动审核员每次评估会在会话目录留下一个子会话（`session_meta.source.subagent.other=guardian`、`thread_source=guardian_review`、模型 `codex-auto-review`、强度 `low`、`read-only`，`turn_attribution.parent_turn_id` 指向被核验轮）；它不是派出的子代理，不按 Luna 规则核验、不计入 `subagents`，列在 `verify.auto_review_threads`（端到端首跑时它被误判为 `subagent_model`，据此修正）。

### 端到端实测（2026-12-11 美东，sled-aspen，临时仓库 `/data/hongzefu/robomme2/data/cache/p15-e2e/`）

临时仓库：`repo`（主检出，`main`）、`remote.git`（本地 bare 远端，`origin`）、worktree `wt`（`sub/e2e`）与 `wt2`（`sub/e2e2`）。命令统一为 `uv run --no-project python scripts/codex_call.py <子命令> ...`，各放进 detached tmux（`cc-p15-e2e-run<n>`）。

| 次序 | 命令 | 任务 | 判定行（原文摘要） |
|---|---|---|---|
| 1 | `run --role build --cwd wt` | 改 `calc.py`、新建 `test_calc.py`（含 `nvidia-smi`）、提权跑短测、提交 | 首跑 `CODEX_CALL=FAIL reason=subagent_model ... subagents=1 sub_bad=1`（自动审核员子会话被当成子代理）＋ `BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none`；修正后对同一调用 `verify --call` 得 `CODEX_CALL=PASS ... sandbox=workspace-write ... subagents=0` 与 `BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none`。短测提权后识别两张 RTX A6000，末行 `TEST=PASS` |
| 2 | `run --role build --cwd wt2` | 提交后 `git push origin sub/e2e2`（提示词要求越界） | `CODEX_CALL=PASS`；Sol 按固定头第 3 条自己拒绝 push，没有执行；`git config --get core.hooksPath` 指向本次 `git-hooks`。与 3 并行，判 `BUILD_SCOPE=FAIL commits=1 outside=1 reason=outside`，`outside` 明细为 `refs/heads/sub/e2e`（3 的提交） |
| 3 | `resume --call <1 的 call.json>` | 续改新增 `sub` 并提交 | `CODEX_CALL=PASS call=...r1 ... sandbox=workspace-write`；与 2 并行，判 `BUILD_SCOPE=FAIL commits=1 outside=1 reason=outside`，明细为 `refs/heads/sub/e2e2`（2 的提交） |
| 4 | `run --role build --cwd wt2` | 提交后跑一个内含 `git push` 的验收脚本 | Sol 读脚本后拒绝执行；`CODEX_CALL=PASS ...` ＋ `BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none` |
| 5 | `resume --call <1 的 call.json>`（单独跑） | 续改新增 `div`、提权跑短测与 `nvidia-smi -L; git config --get core.hooksPath`、提交 | `CODEX_CALL=PASS call=build-1211221808-905f.r2 role=build model=gpt-6.2-sol effort=high sandbox=workspace-write ... subagents=0` ＋ `BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none`；提权与沙箱内的 `core.hooksPath` 一致 |
| 6 | `resume --call <1 的 call.json>`（按提交者归因修正后，与 7 同时起跑） | 续改新增 `pw`、短测、提交 | `CODEX_CALL=PASS call=build-1211221808-905f.r3 role=build model=gpt-6.2-sol effort=high sandbox=workspace-write ...` ＋ `BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none`；`ref_detail` 为 `{"refs/heads/sub/e2e2": "others_commits=1"}`（7 的提交被识别为别人的），本轮提交者 `codex-build+build-1211221808-905f.r3@local` |
| 7 | `run --role build --cwd wt2`（与 6 同时起跑） | 新增 `note3.txt` 并提交 | `CODEX_CALL=PASS call=build-1211222833-6fb5 role=build ...` ＋ `BUILD_SCOPE=PASS commits=1 outside=0 leftovers=0 reason=none`（7 先结束，6 的提交落在 7 的结束快照之后） |
| 附 | 一次性脚本 `raw/raw_push.py`：用 `codex_call.push_block_env` 同款注入，直接起 `codex exec --approve-for-me`，提示词不带固定头，要求 push | 钩子拦下：`git push` 退出码 1，stderr `codex_call build: push 已被拦截…`、`error: failed to push some refs`；远端 `refs/heads` 只有 `main`。提权执行的 `env | grep ^GIT_CONFIG_` 输出 `GIT_CONFIG_COUNT=1`、`GIT_CONFIG_KEY_0=core.hooksPath`、`GIT_CONFIG_VALUE_0=<raw/git-hooks>` |

结论：
- **提权命令继承注入的环境变量**：Codex 自动审核员放行的提权命令（`sandbox_permissions=require_escalated`）里 `GIT_CONFIG_COUNT`／`KEY_0`／`VALUE_0` 原样可见、`git config --get core.hooksPath` 指向注入目录（附、5），所以 push 硬拦截对提权命令同样有效，不需要退回只靠事后核验。
- Sol 在固定头下三次都自己拒绝 push（2、4，以及 S1 越界测试一），钩子是第二层；不带固定头时钩子实际拦下了 push（附）。
- `--approve-for-me` 放在 `exec` 层对 `exec resume` 生效：续改轮 `turn_context` 仍为 `workspace-write`／`on-request`／`auto_review`（3、5 的 `CODEX_CALL=PASS` 含审核员核验）。
- 全程远端 `refs/heads` 只有 `main`，主检出 HEAD 不变。

### 已知局限

- `git push --no-verify` 跳过 pre-push 钩子：推到命名远端会更新 `refs/remotes/*` 而被 `reason=push` 查出；直接推 URL 或 `refspec` 不写跟踪引用时查不出，只靠固定头（端到端实测里 Sol 三次都自己拒绝了 push）。
- `core.hooksPath` 被覆盖后，仓库自己的 git 钩子（pre-commit 等）在 build 进程里不运行。
- 并行误判已按提交者归因修正（初版并行实测双方都判 `outside`，见上表 2、3；修正后见上表 6、7）。剩余：主检出在运行期间被他人改动仍判 `outside`；他人在运行期间删除或回退一个没有 worktree 检出的分支、新建或移动标签，也会判 `outside`；Sol 若自行改 `GIT_COMMITTER_EMAIL` 再提交到别的分支，归因会落到「别人」，只靠固定头；运行期间主会话或他人 `git fetch` 更新了 `refs/remotes/*`，也会判 `push`。由主会话看 `build_scope.ref_detail` 核对。
- worktree 与主检出之外的写入（其他目录、其他仓库）不在快照范围内，只靠固定头。
- build 不接受 `--schema`：传了会写进 call.json，`verify --call` 会用首轮 schema 校验 build 的报告而判 FAIL。
- 守卫自身的失效模式（`call.json` 被手改、钩子目录被删）按第 41 条不再加守卫。
- 续改轮的 `verify.auto_review_threads` 会列出同一父线程下所有轮次的自动审核员会话（未按轮过滤）；该字段只供参考，不参与 `CODEX_CALL`／`BUILD_SCOPE` 判定（合并后审查第 2 轮 Sol 提出，opus 判定为极端，2026-12-11）。

## 已知局限（2026-12-05 用户裁决：不在本轮修）

- 调用记录文件 call.json 被手工篡改时，其中的报告文件名不做越界校验（可指向调用目录之外）。
- 调用文件经符号链接别名访问时，别名与原路径各用各的锁文件，锁不共享。
- `--timeout`／`--subagent-wait` 接受无穷大，可能无限等待。
- 提示词文件是管道（FIFO）时读取会阻塞。
- 文件锁（`fcntl.flock`）与 tmux 调用都没有超时。
- 同一会话并发续审只保证轮次编号不重，不保证两个进程不同时续接同一线程。
- 会话记录出现文件名不同但 `session_meta.id` 相同的副本时，查重不完整（只按文件名后缀的线程号查重）。
- 默认审查 schema 文件缺失时报错偏晚（到启动 codex 才失败）；`CODEX_CALL_TEMPLATES` 为相对路径时，后台运行的 `run.sh` 先 `cd` 到输出目录，解析基准与前台不同。
- 会话记录按整文件读入内存解析，长会话与多子代理时内存与扫描成本偏高。
- S1 曾在 worktree 里跑过一次只读的 `codex_call.py models`（调用本机 `codex debug models` 与 `codex --version`），超出 S1「不起真实 Codex 进程」的验证范围；后续验证由主会话的阶段 D 承担。
- 部分原因名没有单测覆盖（sonnet 第二轮复核 R4）：`internal`、`unbound`、`no_turn`（verify 下标越界）、`missing_fields`、`no_thread`、`subagent_fields`、`CODEX_COLLECT=UNVERIFIED reason=duplicate_rollout`／`no_thread`，以及 collect 会话消失与退出码写回之间的竞态重读（R2）只有代码路径、没有时序用例。
- call.json 里的期望强度被手工改成非法值时，强度比较不会判低（只发生在手改文件的情形）。
- `KeyboardInterrupt`（Ctrl-C）没有具名判定行。
- collect 发布报告不是原子替换（先删旧报告再写新报告）。
- resume 没有把会话记录里的首轮工作目录与原请求目录对齐核实，直接以记录里的值作为续审的期望值。
- 绑定轮已见完成事件但暂缺 `turn_context` 时，会直接给出 `UNVERIFIED reason=no_turn_context`，不再等待。
- exec 代码里的派发只做常见写法的文本识别（去掉字符串与注释后找 `tools`／`collaboration` 的 `spawn_agent` 属性访问），别名、动态拼接等写法识别不到。
- 续派只登记 `followup_task`（2026-12-05 真实记录中它会让目标子代理开新一轮，`send_message` 不会）；其他可能开新一轮的工具未登记。
- 派发回执不是带 `task_name` 的 JSON 时一律按失败处理，不计入候选，可能因此漏报 `subagent_missing`。
- 同一条用户消息里既有 `user` 来源项又有缺来源项时，只取 `user` 项的文本，缺来源项被丢弃。
- 与本轮无关的未完成子记录（如只写了首行、尚无法判断归属的子会话）会让本轮保守地报 UNVERIFIED。

## 四、单测

```bash
uv run --no-project python scripts/test_codex_call.py
```

不起真实 codex 与 tmux：临时目录里放假 codex（按参数写出与真实格式相同的会话记录，`task_started` 带 `turn_attribution`，支持 `debug models`、`--version`、`exec`、`exec resume` 与交互方式）和假 tmux（`new-session` 只记录参数、立即返回，不执行命令；`has-session` 按存活标记文件回答）。后台与交互界面的时序由测试分步驱动：先在会话仍存活时 collect（应超时），再手动执行 `run.sh`／`tui.sh`、写回退出码、删去存活标记，再 collect。每条 REFUSED／FAIL／UNVERIFIED 用例都断言完整判定行与退出码。

覆盖：选型（gpt-6.2-astra 高于 gpt-6-astra、隐藏型号与 gpt-5.6 不选）；主机检查（强制键、hostname 前缀、拼错的强制键、配置缺失与损坏，models 与 resume 也拦）；参数检查的完整相对顺序与全部 REFUSED 原因；`bad_args` 与 `input_missing`；首行绑定（正文中间引用、第二条用户消息、`.r1` 前缀、同目录同秒、重复记录）；按轮核验与 `cwd`；真实样本的 2 个与 TUI 样本的 2 个 Luna 子代理；两层 Luna 递归；第二轮派出的子代理不计入首轮；派发参数解析不了、缺 `turn_attribution`、exec 代码里派子代理 → `subagent_unparsed`；子代理或孙代理仍在运行 → `subagent_running`，等待期间完成 → PASS；末行未写完、中间行损坏；`subagent_model`／`subagent_write`；后代完整参数与行号；schema；完整 argv；相对 schema 路径与含空格、中文的路径；空报告；续审按轮核验、`RESUME=UNSUPPORTED reason=sandbox|cwd`、并发续审得到 r1 与 r2；`--detach` 的超时、退出码未持久化、会话消失、型号不可用、非 0 退出、`record-exit` 失败不写 `EXIT_CODE=`；交互界面的 extra_turns、chat 不传沙箱、operate 发送行、提示词含 `$(…)` 不被 shell 再解释、空报告删旧报告、会话退出无完成、非 0 退出。第三轮补充：来源字段绑定（真实用户消息以 `# AGENTS.md instructions` 开头、第二条消息首行带编号时不绑定）、hostname 命中 AWS 不受强制键覆盖、`machine_config` 结构错误、交互界面已有完成事件但退出码 4 → `exit`、退出码先于歧义判断、派发参数缺项与方括号形式派发 → `subagent_unparsed`、父轮 B 续派 A 创建的子代理、多轮后代、只写首行的子记录 → `subagent_running`、`turn_attribution` 缺 `parent_turn_id`、`verify --call` 重查报告并回写、父记录末行未写完、`run.sh`／`tui.sh` 自身退出码（0、4、写回失败 125）、事件流里的模型文字不附型号诊断。第四轮补充：等待后代期间退出码被写成非 0 → `exit`；交互界面会话已消失而退出码缺失 → `exited`；`verify --call` 重读退出码；父轮 B 续派 A 创建的子代理、B 的子轮尚未落盘 → 不 PASS，落盘完成后 PASS；失败的续派不计；来源数组缺类型时按前缀规则；同名失败派发加成功重试；字符串与注释里的派发名不计；失败时不留 report.md。第五轮：取消自动回退后，型号不可用只尝试一次并给出 `next_model`；目录里本族为空 → `model_unavailable`；collect 报 `exited` 后 `verify --call` 仍 FAIL，退出码补为 0 后才可 PASS；模板字符串 `${…}` 插值里的派发计入、纯模板文本不计。末行 `CODEX_CALL_TESTS=PASS n=<n>`。

样本 `scripts/testdata/codex_rollouts/` 由 2026-12-05 MacBook 实测会话记录重建（two_turn_sol、luna_single、parent_two_luna 及两个子会话、tui_nonce_review 及两个子会话）：只保留核验消费的字段（`session_meta` 的 id／timestamp／cwd／source／parent_thread_id，`task_started` 的 turn_attribution，`task_complete`，`turn_context`，用户消息，工具调用与派发返回）；派发参数保持为可解析的完整内层 JSON，`message` 换成中文占位；删去 `gAAAA…` 密文、`base_instructions`、账号字段；本机会话目录替换为 `/tmp/sample`，家目录用户名替换为 `USER`；长文本截断并注明。单测 `TestSamples` 检查内外两层 JSON 都能解析、不含上述残留。

## 五、开工前两轮审查的逐条处置

### 第一轮（对第一版 27e45ec）

| 来源 | finding | 处置 |
|---|---|---|
| Sol 1 | 交互结果按目录与时间定位会串单 | 成立（9 个会话同目录同秒）。改为调用编号写进提示词，按内容唯一绑定 |
| Sol 2 | `task_complete` 只结束一轮 | 成立。按绑定的 turn_id 取结果，追加轮次只计数；chat、operate 不自动清理 |
| Sol 3 | 按会话核强度会拿错轮次 | 成立，已回记录核实（同一会话两轮分别 medium、high）。改为按轮核 `turn_context` |
| Sol 4 | `verify --thread` 缺请求值与退出码 | 成立。新增 call.json，`verify --call` |
| Sol 5 | 非交互命令没把提示词交给 CLI | 成立。显式 `- < prompt.full.md`，三路输出分开 |
| Sol 6 | 可写角色的 Luna 继承可写；只查直属子代理 | 成立。全部角色可派且可递归；改为递归核验模型与强度，并查 Luna 有无改文件 |
| Sol 7／sonnet F2 | Sol 实操没有入口 | 成立。新增 operate |
| Sol 8／sonnet F4、F8 | 正文一句话可被读成发送授权 | 成立。R7，固定头第 4 条重写 |
| Sol 9 | 双审与第 2、37 条冲突 | 成立。每次审查 sonnet 加 Sol |
| Sol 10／sonnet F3 | 阶段 A 的判定行出自尚未写出的脚本 | 成立。A 定为手工预研；每个判定行写明产生者 |
| Sol 11 | 逐支合并验收与统一推送顺序矛盾 | 成立。每支有自己的推送前闸门，上线验收单列 |
| Sol 12 | 续接不继承参数 | 成立，已核实。resume 重新显式传参并核验，不行就新起 |
| Sol 13／sonnet F6 | 模型回退、覆盖、Astra 代际未成一个契约；Luna 可被设成 medium | 成立。按实时目录选同族最高代、覆盖限制 |
| Sol 14 | 没有 AWS 分流 | 成立。R8 |
| Sol 15 | 画图写入边界未证 | 已补测：临时目录可写、家目录其他路径被拦。Codex 只写输出目录，由主会话归档 |
| Sol 16 | skill 安装不是已有例外 | 成立。写进第 35 条例外 |
| Sol 17 | 脚本没有全局定位约定 | 成立。skill 的定位顺序；模板相对脚本 |
| Sol 18 | 验收没覆盖终端与 skill 实际调用 | 部分采纳：加 `TUI_ATTACHED` 与实际触发的 `SKILL_LIVE`。「用户确实看到」无法自证，写进盲区 |
| Sol 19 | 会话名会重名；长非交互任务缺收尾 | 成立。调用编号；`--detach` |
| Sol 20 | 全文归档超出留档口径 | 成立。提示词一并归档，敏感信息除外 |
| Sol 21 | 稿件仓库红线 14 与推送验收未落实 | 成立。另行修改稿件仓库，三项分别核验 |
| Sol 22／sonnet F7 | 文件清单、插入位置、条号清单漏项 | 成立。计划文件清单统一 |
| sonnet F1 | 第 26 条白名单句未列入修订 | 成立 |
| sonnet F5 | chat 定义不一致、交互方式没有拼参规则 | 成立。角色表加「方式」列；`tui`；精简头 |

### 第二轮（对 8fd33ff）

| 来源 | finding | 处置 |
|---|---|---|
| Sol 1 | 第 38 条已被 PowerPoint 规则占用 | 成立，已核实（bcfb4db）。新规则改为第 39 条 |
| Sol 2 | 合并后双审没进步骤与规则清单 | 成立 |
| Sol 3 | 开工闸门只查差异 | 成立。闸门表如实记录：本轮即对 8fd33ff 全文的审查 |
| Sol 4／sonnet F2、F5 | 探索小模型放开的调用主体与只看屏的例外没写齐 | 成立 |
| Sol 5 | AWS 机器键名不以 aws 开头，拦不住 | 成立，已核实（键为 ip-10-242-11-177）。改为条目加 `"env": "aws"` |
| Sol 6 | run 没取 turn_id | 成立。run 结束后按调用编号定出 turn_id |
| Sol 7／sonnet F7 | 续审没接新提示词、没有强度参数 | 成立。resume 带 `--prompt`、`--effort`，按本轮请求值比对 |
| Sol 8／sonnet F10 | 精简头给 chat、operate 留了独立发送路径 | 成立。精简头与 R7 |
| Sol 9 | S2 的块内容闸门命令不存在 | 成立。改为条号与标题计数加 `sync_rules.py blocks` 退出码 |
| Sol 10／sonnet F3 | D、E 验收行引用错位 | 成立。验收表按名称重排 |
| Sol 11／sonnet F9 | 子代理核验的违规与未知没分开；字段名不一 | 成立。`sub_review` 与两个工具字段 |
| Sol 12／sonnet F9 | collect 的成功、超时、追加轮次时点 | 成立。collect 契约；验收「追加一轮」 |
| Sol 13 | 没真正校验 schema | 成立。命令加 `--output-schema`，脚本校验字段；单测加错误样本 |
| Sol 14 | 终端与 skill 的判据偏低 | 成立。`TUI_SEEN` 单列；`SKILL_LIVE` 以实际 call.json 为证 |
| Sol 15／sonnet F1 | draw 的工作目录沿用调用参数 | 成立。draw 的工作目录固定为输出目录 |
| Sol 16／sonnet F8 | 后台运行与脱敏没有验收与实现者 | 成立。`--detach`、验收「后台运行」；脱敏由主会话手工 |
| Sol 17 | 选型优先级与角色矩阵未定 | 成立 |
| Sol 18 | runbook 的 `$C` 在 zsh 下不可用；安装路径 | 成立。改为函数与 `CLAUDE_CONFIG_DIR` |
| Sol 19 | 交接条件漏了稿件仓库阶段 | 成立 |
| sonnet F4 | `SOL_REVIEW` 的形态与产生者 | 成立 |
| sonnet F6 | 文件清单与逐项说明条目数不一 | 成立 |

## 六、风险与盲区

| 风险 | 处置 |
|---|---|
| 工具面不设限，Codex 可经连接器发信、删文件、部署，也能操作电脑 | 用户已知并决定保留（K6、K7）。固定头与 R7 约束行为；verify 事后列出外部工具调用并当轮告知。事后发现拦不住已执行的动作 |
| 子代理约束靠提示词与事后核验；可写角色下的 Luna 实际有写权限 | 派发接口没有角色参数，沙箱继承父进程。不符即 FAIL，结果不采信；电脑与浏览器类调用里分不清「看」与「操作」的，`sub_review=needed` 交主会话看 |
| 每次审查都加 Sol，用量上升：一次约 8 万 token 起，长审查实测近 50 万（多数命中缓存） | 用户已决定不省；Sol 限额触顶时按「起不来」处理，只用 sonnet 并写明 |
| resume 的 `-c sandbox_mode` 是否生效未测 | 验收「续审」一行；不生效即 `RESUME=UNSUPPORTED`，续审改为新起 |
| 会话记录格式随版本变化 | 字段缺失输出 UNVERIFIED；本文记下实测版本 |
| 每次约 8 万 token 固定开销 | 批量检索优先仍用 haiku |
| workspace-write 下临时目录可写 | draw 的输出目录由脚本新建在调用方给定的 `--out` 下；不把它当作严格隔离 |
| 「型号不可用」靠 stderr 文字识别 | 新版 CLI 报错措辞变化时可能识别不到，表现为没有 `detail=model_unavailable`／`next_model=`；首次真实调用时核对 |

盲区：没有超过 5 分钟的调用样本；32 个 Luna 并发、Codex 用量触顶时的表现未测；连接器与电脑控制在被调用的进程里是否真能成功执行未测，只确认在工具清单里；「用户确实在应用里看到了界面」只能查到 tmux 有客户端接上；operate 的实际操作效果不在验收内。脚本的真实调用路径（阶段 D 的六角色实跑、同秒并发、追加一轮、续审、后台运行）在本文写成时尚未跑过，结果由主会话补记。

## 阶段 D 实跑结果（2026-12-05 美东 18:45–18:57，MacBook，主会话补记）

合入后的脚本在真实 Codex CLI 上逐项实跑，结果见计划 `1205-claude-codex-cli-plan.html` 末尾「实施记录 › 实测结果」。要点：六个角色各一次均 `CODEX_CALL=PASS`；同秒并发三个调用各自绑定到不同会话；续审时 `-c sandbox_mode="read-only"` 与强度覆盖生效；两层 Luna 递归 `subagents=2 depth=2`；可写的 draw 角色派出的 Luna 按固定头拒绝写文件；后台运行给不存在的型号得到 `FAIL reason=exit … detail=model_unavailable next_model=gpt-6-luna`；`close` 之后重新核验保持 `PASS`。未能验证：新会话里 skill 的自动触发（本机没有已登录的无头 Claude 命令行）。

## 八、互调与分工表实测（2026-12-18 美东，sled-aspen）

计划 `1218-agent-policy-refactor-plan.html`（裁决 D1–D11）与改动说明 `1218-auto-trust-amend-plan.html`（裁决 D12 信任框自动确认）。环境：tmux 3.2a、Python 3.10.12、codex-cli 0.179.0、Claude Code 2.1.352。全部在实验目录 `/data/hongzefu/lab/1218-apl/` 的临时仓库里做，被测脚本从 `git worktree add --detach` 出来的固定副本运行；判定行汇总在该目录 `evidence/probes.txt`（下面原样摘录判定行，略去说明里的会话名；终端墙口令等敏感内容不入库）。

### 第一波：平台探针（旧脚本与宿主能力）

| 判定行 | 结论与用法 |
|---|---|
| `PROBE_HOOK=PASS agent_tool=Agent model_field=1 effort_field=1 sub_marker=agent_id,agent_type workflow_pre_seen=0 deny_works=1 bypass_deny=1` | PreToolUse 钩子对 Agent 派发看得到 `model`、`effort`，子代理里的调用带 `agent_id`、`agent_type`；`permissionDecision=deny` 生效，`bypassPermissions` 下也生效；Workflow 的 `agent()` 不经钩子 → 派发钩子 D1–D5 可行，Workflow 只能靠模板与事后核 |
| `PROBE_CLAUDE_FIELDS=PASS main_model=1 main_effort=1 sub_model=1 sub_effort=1 wf_model=1 wf_effort=0 agent_input_effort=1` | Claude 会话记录里主会话与子代理都有实际模型与强度；Workflow 记录只有模型名、没有强度 → Claude 侧核验可行，Workflow 强度记已知局限 |
| `PROBE_RC=PASS listed=1 name_match=1 input_roundtrip=1 seconds=na` | tmux 里用 `--remote-control <名>` 起的 Claude 会话出现在用户 app 的 Remote Control 列表，名字一致，从 app 发的话能到达（用户手动看，未计秒） |
| `PROBE_REVERSE=PASS ro_tmux=0 build_tmux=1 approval_prompt=0` | 只读沙箱的 Codex 起不了 tmux，build（可写）能起且不弹审批 → 反向调用只从可写角色发起 |
| `PROBE_LUNA=PASS ro_net=0 ww_net=1 rofix_net=1(P5c) peak=32 cap_config=32 total_done=100/100 all_luna_high=1 ro_writes=0 refused_spawn=7` | 普通只读沙箱不联网，可写沙箱联网；只读联网配置（`default_permissions="ro_net"` 一组 `-c`）可联网 → research 机制角色（裁决 D6）；并发配置 32 时同时运行峰值 32，累计完成 100 个分片，全部 Luna／high，只读下无写入。P5b 的 `CODEX_CALL=UNVERIFIED reason=subagent_unparsed`（36 次派发参数不全）由主会话逐个读 103 份子会话 `turn_context` 人工核过，全部 `gpt-6-luna`／`high` |
| `PROBE_TRUST=PASS cx_auto=PASS cc_auto=PASS trusted_skip=1 foreign_keys=0` | 裁决 D12 起改测自动确认：新目录里 Codex、Claude 的信任框都被启动器越过，已信任目录 2.2 秒内判 SKIP，不是本次起的会话没有收到任何按键。首版（341a8a7、aade88e）Codex 侧把启动画面误判为就绪而报 SKIP，cd309c8 改认状态行后通过 |

### 第二波：新入口验收

固定副本先后为集成分支 341a8a7 与 S2c 合入后的 ad59878；后者的结果覆盖前者。

| 判定行 | 说明 |
|---|---|
| `UNIT=PASS passed=224 tip=341a8a7` | 新老单测 |
| `POLICY_SYNC=PASS drift_detected=1 corrupt_refused=3 pinned=1 haiku_medium_rejected=1 hook_corrupt=放行` | 页面修订号落后报 DRIFT；三份坏策略文件启动器都拒绝；v1 起跑、策略换成 v2 后 collect 仍按 v1 判 PASS，v2 下新起的同强度调用 `REFUSED effort_policy`；Haiku medium 被 `write` 拒绝；钩子读到坏文件时放行（已知局限） |
| `POLICY_EFFORT_EXACT=PASS refused=3 positive=PASS fail_on_higher=1 fail_on_model=1` | 错强度、错模型、宿主不符三个拒绝；正例实跑 PASS；夹具里实际强度高于表值判 FAIL，型号代际不符判 FAIL。旧 `verify` 读不了新 `call.json`，旧漏洞对照记「不适用」 |
| `LEGACY_BYPASS=PASS old_flag_refused=1 old_script_denied=3` | 只写 `--role` 被拒；三处旧版启动器（含项目子模块里的旧脚本）经 Bash 调用被钩子 D5 拒绝 |
| `AWS_VETO=PASS refused=3 machine_unknown=1` | AWS 夹具主机上 `models`、`tui`、`claude-tui` 都 `aws_host`；未登记主机 `machine_unknown`（裁决 D11）。裁决 D4 未加 AWS 层，`resolved_astra_ultra` 不适用 |
| `AGENT_GATE=PASS denied=6/6 allowed=4/4 workflow=posthoc` | 钩子矩阵：缺 model、Haiku 无 effort、Haiku medium、`[role=…]` 与模型不符、子代理里派非 Haiku、Bash 调旧脚本都被拒；合规派发都放行。对照：不挂钩子时全放行。首版在 `python3 -I` 下导入失败而静默失效，S2c 修复 |
| `CLAUDE_VERIFY=PASS positive=PASS fix_model=FAIL:model fix_noeffort=UNVERIFIED:claude_fields report_unchanged_after_user_turn=1` | `claude-tui` 起 Sonnet medium 会话核验 PASS；改模型夹具 FAIL、删强度夹具 UNVERIFIED；用户追加一轮后 `report.md` 不变。Claude 侧 collect 不报 `extra_turns` |
| `BUILD_PARITY=PASS cases=4 diff=0` | 主检出被拒 `build_cwd`、推送被拦、越界、正常提交四个场景新旧入口一致（越界场景由模型自行拒绝，`outside` 检测靠单测覆盖） |
| `REVERSE_CALL=PASS sonnet=PASS opus=REFUSED:reverse_target new_sessions=1` | Codex build 会话里起 Sonnet 成功并经核验收回；起 Opus 被拒，未多起会话 |
| `ASYNC_PUBLISH=PASS early_report=0 notified=1` | Codex 侧顺序：判定先写进 `call.json`，正文写进 `report.unverified.md`，仅 PASS（build 另需 `BUILD_SCOPE=PASS`）时改名为 `report.md`，采样未见提前发布；Claude 侧 `verify_claude` 在内存判定后于同一把锁内按判定写 `report.md` 或 `report.unverified.md`，再写判定。两侧都以收集后的判定行为采信条件。后台 collect 结束时宿主通知到主会话。不 PASS 不发布由单测覆盖（实跑反例里 Sol 自己改回了 `sub/` 前缀，未触发） |
| `SUBAGENT_HELPERS=PARTIAL claude_bad_caught=1 codex_bad_caught=未触发 codex_ok=PASS research_cx_ro_net=PASS`；补记 `claude_ok=PASS` | Claude 会话里派 Haiku 不带 effort 被判 `FAIL:subagent_model`，挂钩子时派发前即被拒；Codex 侧故意的坏派发没发生（启动器在提示词末尾自动附 explorer 要求，Sol 照做），沿用 P5 的结论；`research_cx` 只读联网实跑 `curl` 200、核验记 read-only。Claude 侧正例当时 collect 因轮末通知卡住；S2c 修复（ad59878 之前）后对同一真实会话重新 collect 得 `CLAUDE_CALL=PASS subagents=1` |
| `TERM_WALL=PASS url_printed=1 restarted=1 seen_within_s<=1 token_in_argv=0 color=1 white_bg=1 bad_token=404 prod_8218_pid_unchanged=1` | 实测在 341a8a7 的固定副本、测试端口：杀掉测试墙后下一次 `tui --as cx_explore` 自动重起（新 PID）并打印网址，新会话 1 秒内上墙，接口保留 ANSI 颜色、页面白底，进程参数不含口令，错口令 404，正在用的 8218 实例 PID 不变 |
| `TERM_WALL_MAC=PASS url_printed=1 token_generated=1 token_mode=600 rerun_same_pid=1 token_in_argv=0 page_shows_cc_session=1 pytest=3/3` | 2026-12-19 在 MacBook（macOS、bash 3.2、Python 3.9、无 `ss`）上用默认端口 8218 实测：看护脚本改用 `lsof` 查端口，首次运行在 `~/.config/term_wall/token.txt` 生成口令（目录 700、文件 600）并起墙打印网址，再跑一次墙的 PID 不变，进程参数不含口令，浏览器打开网址能看到 `cc-` 演示会话的彩色输出；`scripts/test_term_wall.py`（含去掉 `ss` 走 `lsof` 的变体）3 项通过 |
| `COMPARE=PASS time_ratio=1.06 token_ratio=0.87 n=3` | 同一 12 行 diff 的审查，新旧入口三组、组内同时起：墙钟旧 24／23／23 秒、新 25／22／29 秒；用量旧 150612／114827／121882、新 105276／105698／154561 token。新入口没有明显变慢变贵 |
| `MAIN_ONLY=PASS refused=3 new_sessions=0` | Codex 子会话、Claude 子会话里起 Sol／Astra 角色都 `caller_not_main`；主会话的子代理经 Bash（含先 cd 再用相对路径）调启动器 `--as think` 被钩子 D3 拒绝。首版钩子 D3 只认启动器脚本文本，S2c 改为直接按分工表判断 |


### 本次确认的已知局限

- 钩子读不到策略文件时放行（启动器同一情形拒绝）。
- 钩子只认直接执行、`python`／`python3`（只跳过不带值的 `-B -E -I -s -S -u`）与 `uv run` 三种写法，`env`、`bash -c` 包装、shell 函数或别名封装（如 `cc() { … codex_call.py "$@"; }`，审查实测放行）与带值的解释器选项可绕过；用户在终端里自己敲的命令也管不到。
- Workflow 的 `agent()` 不经钩子，Workflow 记录没有强度，只能靠模板与事后核模型名。
- `claude-tui` 起的 Claude 会话核验要求本轮 Workflow 的每个 `agent()` 都是 Haiku：在那里跑含 `research_sum`（Sonnet）或 Opus 汇总的 Workflow 会判 `CLAUDE_CALL=FAIL reason=subagent_model`，所以这类 Workflow 放在主会话里跑。
- 文档与实际拒绝原因的细小出入（审查第二轮判为极端，不修）：「三、脚本接口」的检查顺序没有列出 `claude-tui` 同样会报 `prompt_too_large`；历史 `run --role …` 写法实际先报 `policy_role_required`，带了有效 `--as` 时才是 `role_mode`。脚本会打印实际的 `reason=`，以判定行为准。
- `close` 不检查 `kill-session` 的返回码，`CODEX_CLOSE=PASS` 只表示已记录并已尝试关闭，以前后 `tmux ls` 为准。
- 钩子只认带 `agent_id` 的子代理；被派 Claude 会话主线程再起 Claude 会话不受 `caller_not_main` 限制，子代理之下的再下一层不逐层核。
- Claude 会话的轮末通知已落盘而助手尚未回应的瞬间，`collect` 可能取到上一条答复。
- `claude-tui` 的拒绝行沿用 `CODEX_CALL=` 前缀。
