（会话记录核出：gpt-6.2-sol ／ high ／ read-only ／ never）
**第四轮审查未通过。增量内有 2 项阻塞。** `verify --call` 能把已判失败的交互调用改判为 `PASS`。同步运行仍会在证据不足时更换型号并重跑正文。另有 1 项 JavaScript 识别回归，当前记录未证实它会漏掉真实派发。

审查锚定 `697525e..7a85e5fda6861bf3b042d29a07b0e268f0eac6c5`。`git diff --check` 退出码为 0。以下结论来自固定提交和指定日期的会话记录，未运行仓库脚本、测试或 Codex 进程。

## 上轮七条复核

| 上轮条目 | 结论与代码依据 |
|---|---|
| 1. 核验期间写回退出码 | **部分落实。** `scripts/codex_call.py::finalize_bound` 和 `cmd_verify` 都在 `update_call` 持锁期间调用 `apply_exit_override`，已写回的非零退出码会覆盖计算出的 `PASS`。`cmd_collect` 也会对已消失且缺退出码的交互会话报 `exited`。后续 `verify --call` 仍能覆盖这项失败，见发现 1。 |
| 2. 续派子轮尚未落盘 | **已落实。** `scripts/codex_call.py::_walk` 登记成功或尚无回执的 `followup_task`，按目标和 `parent_turn_id` 核对子轮数量。已知目标缺子轮时进入 `subagent_running`，缺目标记录时进入 `subagent_missing`，递归沿用同一逻辑。真实日志中，父轮先收到空字符串回执，目标子轮随后才记录 `task_started`。 [父轮回执](/Users/hongzefu/.codex/sessions/2026/12/05/rollout-2026-12-05T02-55-01-01a24533-052f-7843-bc30-6c152bb6a19e.jsonl:237) · [子轮启动](/Users/hongzefu/.codex/sessions/2026/12/05/rollout-2026-12-05T02-55-41-01a24533-a3d5-7ec0-b679-aa0263a98327.jsonl:106) |
| 3. 同步回退前提 | **部分落实。** `scripts/codex_call.py::attempt_started` 已用非空报告、`turn.started`、`item.*` 和会话活动阻止回退。证据缺失时仍返回 `False`，且会话只读一次，见发现 2。 |
| 4. 来源数组缺类型 | **已覆盖上轮的 `[{}]` 形态。** `scripts/codex_call.py::Rollout._parse` 把缺来源的消息记为 `None`，`first_real_user_text` 随后按注入前缀判断。新增用例 `TestRound4::test_provenance_array_without_type_falls_back_to_prefix` 覆盖该形态。 |
| 5. 失败派发后同名重试 | **已落实。** `scripts/codex_call.py::_spawn_status` 和 `_walk` 排除上轮样本中的明确拒绝，并按成功回执的完整 `task_name` 匹配。真实记录先返回参数错误，随后同名重试返回 `{"task_name":"/root/official"}`。 [同名重试记录](/Users/hongzefu/.codex/sessions/2026/12/05/rollout-2026-12-05T02-41-03-01a24526-3baf-73c3-a6f6-90891dc2542a.jsonl:25) |
| 6. 字符串和注释里的派发名 | **原误报已修复，同时引入漏检。** `scripts/codex_call.py::_strip_js` 和 `js_spawns` 会过滤普通字符串和注释，保留独立的点号及静态方括号写法。模板插值中的点号访问会被一起滤掉，见发现 3。 |
| 7. 同步报告发布时间 | **已落实。** `scripts/codex_call.py::cmd_run` 依次检查退出码和 `bind_in_thread`，两者通过后才调用 `finalize_bound(..., report_src=final_report)` 写标准 `report.md`。非零退出或绑定失败会提前返回。 |

## 增量发现

1. **阻塞｜`verify --call` 能把交互调用的 `exited` 改写成 `PASS`。** `scripts/codex_call.py::finalize_bound` 先执行 `report_path.write_text(text, encoding="utf-8")`，随后仍会在失败时写入绑定的 `thread_id` 和 `turn_id`。`apply_exit_override` 仅在 `mode == "tui"` 时检查会话已消失且退出码缺失，但 `cmd_verify` 调用的是 `apply_exit_override(c, idx, res, "verify")`。触发场景是交互轮已完成、`record-exit` 写回失败、tmux 已退出。`collect` 报 `exited` 后，直接对同一 `call.json` 执行 `verify --call`，现存报告和轮次足以使它打印 `PASS`，并覆盖已保存的失败。建议按 `call.json` 的实际运行模式执行同一退出检查，补一个 `collect → verify --call` 的回归用例。

2. **阻塞｜同步回退仍允许在无法确认首轮状态时重跑。** `scripts/codex_call.py::cmd_run` 用 `if not attempt_started(...): ... continue` 放行回退。`attempt_started` 最后返回 `bool(thread) and turn_has_activity(...)`，而 `turn_has_activity` 找不到记录就立即 `return False`。事件读取还会跳过坏行，事件判定也未包含 `turn.completed`。首个型号非零退出且 stderr 匹配型号错误时，只要开始事件漏读、报告尚未写出、会话记录暂不可见，就会回退。即使事件文件只保留了 `thread.started` 和 `turn.completed`，也有同一缺口。后一次尝试可以给出 `PASS`，而 `draw` 两次共用工作目录。建议把「尚未开始」与「证据不足」分开，识别终止事件并有限重读。只有能确认是启动阶段的型号拒绝才回退。本轮未在真实日志中观察到重复执行。

3. **非阻塞｜模板插值里的直接派发失去原有识别。** `scripts/codex_call.py::_strip_js` 用 `if ch in "'\"`":` 把整段反引号内容换成占位符。遇到 `` text(`${await tools.spawn_agent({})}`) `` 时，`${…}` 内的点号访问是可执行表达式，旧正则能看到，新实现会跳过。建议保留 `${…}` 表达式内的代码供扫描，并用一对用例区分纯模板文本和实际插值。当前只确认检测器的静态回归，未确认本次宿主的 `exec` 能通过该写法实际派发。

SOL_REVIEW=FAIL base=697525e tip=7a85e5f findings=3 blocking=2
