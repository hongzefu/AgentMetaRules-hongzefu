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
| `event_msg` | `payload.type` 为 `task_started`／`task_complete`（带 `turn_id`；后者带 `last_agent_message`）／`thread_settings_applied` |
| `response_item` | `payload.type=message` 且 `role=user` 的用户消息（`content[].text`，`internal_chat_message_metadata_passthrough.turn_id`）；`payload.type=function_call`／`custom_tool_call` 的工具调用（`name`、`namespace`、`arguments`／`input`）。派子代理是 `name=spawn_agent`、`namespace=collaboration`，`arguments` 里有 `task_name`、`model`、`reasoning_effort`、`fork_turns`；子会话的 `agent_path` 末段等于 `task_name` |

`codex exec --json` 的事件流首行是 `{"type":"thread.started","thread_id":...}`，事件流里没有模型字段，所以模型与强度只能从会话记录核。

## 三、脚本接口

完整契约见计划第二部分 1.1。经 `uv run --no-project python scripts/codex_call.py <子命令>` 运行，只用标准库。

| 子命令 | 可用角色 | 要点 |
|---|---|---|
| `models` | — | `CODEX_MODELS=PASS sol=<m> astra=<m> luna=<m> cli=<版本>`；目录读不到或某族为空则 FAIL，不退回写死的型号 |
| `run --role R --prompt F --cwd D --out O [--effort E] [--model M] [--schema S] [--image I] [--detach]` | review、think、explore、draw | `codex exec -m M -c model_reasoning_effort="E" -c approval_policy="never" -s <沙箱> -C <工作目录> --skip-git-repo-check --json [--output-schema S] -o report.md - < prompt.full.md > events.jsonl 2> stderr.log`；draw 的工作目录是 `<out>/<编号>/`；review 默认带审查 schema；`--detach` 写 `run.sh` 放进 detached tmux，日志 `run.log` 末行 `EXIT_CODE=<n>`，退出码先写进 call.json |
| `tui --role R --prompt F --cwd D --out O [--effort E] [--model M] [--send-task]` | review、think、draw、chat、operate | 写 `tui.sh`，`tmux new-session -d -x 120 -y 40 -s cc-codex-<编号>`；chat、operate 不传审批与沙箱，用精简头 |
| `collect --call <call.json> [--timeout 秒]` | 交互界面与 `--detach` | 找修改时间不早于起始时间、没有 `parent_thread_id`、用户消息含 `CODEX_CALL_ID=<编号>` 的记录，恰好一条才绑定；默认等 1800 秒 |
| `resume --call <call.json> --prompt F [--effort E]` | 本脚本记录的非交互 review | 新一轮编号 `<编号>.r<n>`；`codex exec resume <thread> ... -c sandbox_mode="read-only" ... --output-schema S -o report.r<n>.md -` |
| `verify --call <call.json> [--turn n]`；`verify --rollout-dir DIR --thread ID --turn ID --expect-model M --expect-effort E [--expect-sandbox S] [--expect-approval A]` | — | 第二种形式用于历史样本与单测 |

参数检查（顺序固定，任一不过即 `CODEX_CALL=REFUSED reason=…`，不起进程、不读目录）：`aws_host` → `role_mode` → `effort_below_medium` → `luna_effort` → `model_not_in_family`。

核验判定：模型不等于本轮请求值 → `model`；强度低于请求值 → `effort`；沙箱、审批不等于请求值（chat、operate 不查）→ `sandbox`／`approval`；非交互退出码非 0 → `exit`；schema 校验不过 → `schema`；任一层后代不是 Luna 族／high，或派发参数里 `fork_turns` 不是 `none` → `subagent_model`；任一 Luna 后代调用过 `apply_patch` → `subagent_write`。绑定不到唯一会话、轮次或字段缺失 → `UNVERIFIED`。

可替换项（单测用）：`--sessions-root` 或 `CODEX_CALL_SESSIONS_ROOT`（默认 `$CODEX_HOME/sessions`，缺省 `~/.codex/sessions`）、`CODEX_CALL_CODEX_BIN`、`CODEX_CALL_TMUX_BIN`、`CODEX_CALL_TEMPLATES`、`CODEX_CALL_SYNC_TARGETS`、`CODEX_CALL_POLL`。

### 实现中的细化（计划未写明、由 S1 定的落地方式）

- 本机是否 AWS：按 `sync_rules.py` 同一规则选 `machines` 段的键（`AGENTMETARULES_MACHINE` 强制，否则 hostname 最长前缀），条目带 `"env": "aws"` 即拒绝。`sync-targets.json` 里 `ip-10-242-11-177` 已加此键。
- 调用编号的时间部分为美东 `MMDDHHMMSS`，与实测样本 `review-1205173121-aff0` 一致。
- 调用编号按整行精确匹配（`^CODEX_CALL_ID=<编号>$`），`<编号>` 不会误配续审轮次 `<编号>.r1`。
- `tui` 与 `--detach` 起跑后打印 `CODEX_CALL=STARTED call=… session=…`，只是起跑提示，不是判定。
- 实时目录读不到、或本族／Luna 族没有可见型号时，`run`／`tui` 输出 `CODEX_CALL=FAIL reason=model_unavailable detail=…`（与「同族全不可用」同一原因名）。
- 「型号不可用」的识别：非交互进程退出码非 0、事件流里没有 thread、且 stderr 匹配 `model … not found|does not exist|unavailable|not supported|unknown|invalid|no access`。只有未给 `--model` 时才换同族下一个；`--detach` 与 `tui` 不做回退（进程在 tmux 里，失败由 collect 报出）。
- 后代的归属：根层只算本轮 `spawn_agent` 派出的子会话（`task_name` 对 `agent_path` 末段；派发参数里没有 `task_name` 时按本轮时间窗），更深层算该子会话的全部后代。派发了但找不到子会话记录 → `UNVERIFIED reason=subagent_missing`；子会话没有任何 `turn_context` → `UNVERIFIED reason=subagent_fields`。
- 外部工具：工具名不在 Codex 自带工具集合里（`exec`、`exec_command`、`apply_patch`、`spawn_agent` 等）即记为外部工具；`exec` 工具的 JS 代码里 `tools.<名>(` 调用的名字也计入，`tools.apply_patch(` 同样算改文件。
- operate 的发送任务：`tui --role operate --send-task` 时精简头的 `{SEND_LINE}` 填「本任务即该发送任务……」，其余情况为空；`--send-task` 用在 operate 之外即 `role_mode`。

## 四、单测

```bash
uv run --no-project python scripts/test_codex_call.py
```

不起真实 codex 与 tmux：临时目录里放假 codex（按参数写出与真实格式相同的会话记录，支持 `debug models`、`--version`、`exec`、`exec resume` 与交互方式）和假 tmux（`new-session` 同步执行命令，`has-session` 按环境变量回答）。覆盖：样本绑定 thread 与 turn、按轮核验（two_turn_sol 两轮分别 medium／high）、两层 Luna 递归、非 Luna 子代理与 `fork_turns` → `subagent_model`、Luna 调 `apply_patch` → `subagent_write`、同目录同秒多份记录按调用编号唯一绑定、缺失与歧义 → `UNVERIFIED`、collect 的 `extra_turns`、schema 错误 → `reason=schema`、全部 REFUSED 原因、选型（gpt-6.2-astra 高于 gpt-6-astra、隐藏型号与 gpt-5.6 不选）、同族回退、`--detach` 的 `EXIT_CODE=`、续审按轮核验与 `RESUME=UNSUPPORTED`。末行 `CODEX_CALL_TESTS=PASS n=<n>`。

样本来自 2026-12-05 MacBook 实测会话记录，进仓库前由主会话删去 `base_instructions`、账号 id 与加密推理内容，只留核验用到的事件；路径里的用户名替换为 `USER`。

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
| 「型号不可用」靠 stderr 文字识别 | 新版 CLI 报错措辞变化时可能识别不到，表现为 `reason=exit` 而不回退；首次真实调用时核对 |

盲区：没有超过 5 分钟的调用样本；32 个 Luna 并发、Codex 用量触顶时的表现未测；连接器与电脑控制在被调用的进程里是否真能成功执行未测，只确认在工具清单里；「用户确实在应用里看到了界面」只能查到 tmux 有客户端接上；operate 的实际操作效果不在验收内。脚本的真实调用路径（阶段 D 的六角色实跑、同秒并发、追加一轮、续审、后台运行）在本文写成时尚未跑过，结果由主会话补记。
