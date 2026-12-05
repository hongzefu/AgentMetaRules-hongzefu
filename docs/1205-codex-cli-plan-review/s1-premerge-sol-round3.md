（会话记录核出：gpt-6.2-sol ／ high ／ read-only ／ never）
**S1 第三轮合并前审查未通过。共 7 项，3 项阻塞。** 交互调用可能在非零退出码已经写回后仍打印通过，续派可能漏验尚未写入日志的子轮，同步回退可能重复执行已经开始的任务正文。

审查锚定 `125c31d` → `697525e63432829a304f645dd0db4b69c8d80f70`，增量从 `1ea7b33` 起。两个范围的 `git diff --check` 均退出 0。结论来自固定提交的代码、测试源码和真实会话记录的只读核对，测试与 Codex CLI 均未运行。

## 阻塞项

1. **交互调用在核验期间写回非零退出码，仍可能打印通过。** `scripts/codex_call.py::cmd_collect` 在 `finalize_bound(...)` 前最后一次执行 `ec = _persisted_exit(cpath)`，并为交互模式传入 `0 if detach else None`。父轮已完成、`collect` 正在等后代时，TUI 可以退出并由 `cmd_record_exit` 写入非零码。后代随后完成，现有路径仍会写入并打印 `CODEX_COLLECT=PASS` 和 `CODEX_CALL=PASS`。`cmd_verify` 同样把进入等待前的 `rec.get("exit_code")` 传给核验，再用旧结果覆盖判定字段。建议在写回判定的同一把锁内重读退出码，确认非零就落 `FAIL reason=exit`，再据此输出。TUI 已消失且退出码仍缺失时，也应按文档的 `exited` 处理，包括 `tui.exit.log` 已记录写回失败的情况。

2. **续派成功后，子轮尚未写入时可能漏验。** `scripts/codex_call.py::_walk` 只把 `spawn_agent` 加入 `scope_spawn_ids`，然后按已经落盘的子轮归属筛选，`if not attributed: continue`。父轮 B 续派 A 创建的子代理，若 B 完成时子记录仍只有 A 的轮次，B 可直接得到 `subagents=0` 和 `CODEX_CALL=PASS`。同一父轮内续派时，也可能只验已经完成的旧子轮。真实记录中，`followup_task` 的成功返回早于新子轮的 `task_started`，两份日志可以独立推进。建议把成功续派登记为待核验项，按目标线程、父轮和续派顺序匹配新的 `task_started`，尚未落盘时进入现有等待分支，并在孙层沿用同一判据。 [父会话的续派记录](/Users/hongzefu/.codex/sessions/2026/12/05/rollout-2026-12-05T02-55-01-01a24533-052f-7843-bc30-6c152bb6a19e.jsonl:234) · [子会话的新轮次](/Users/hongzefu/.codex/sessions/2026/12/05/rollout-2026-12-05T02-55-41-01a24533-a3d5-7ec0-b679-aa0263a98327.jsonl:106)

3. **同步回退把没读到活动证据当成正文未执行。** `scripts/codex_call.py::cmd_run` 用 `if not (thread and turn_has_activity(root, thread, call_id))` 决定回退。`turn_has_activity` 在会话记录尚未找到时直接返回 `False`，也没有把本次非空报告当作已执行的证据。若首个型号已经执行工具或写出产物，随后非零退出、标准错误匹配型号错误，且会话记录尚未齐全，脚本会重跑正文。第二次可以输出 `PASS`，而 `draw` 的两次尝试共用工作目录，第一次的修改仍可能混在交付物里。建议仅在有证据确认是启动阶段的型号错误时回退，用事件流和本次非空报告识别已执行的尝试。会话证据尚未落盘时，有限重读后仍无法确认就保留原失败。

## 轻微项

4. **来源数组存在但内容项缺少来源时，兼容路径未覆盖。** `scripts/codex_call.py::Rollout._parse` 在 `if isinstance(cim, list) and cim` 分支把没有取到 `user` 文本的消息记成 `("", False)`。例如 `content_item_metadata=[{}]` 会直接跳过该消息。当天真实文本样本的来源字段齐备，这个形态未实测。建议区分明确的宿主注入与来源未知，避免跳过未知首条后继续绑定。

5. **失败派发与同名重试会被误判为关联歧义。** `scripts/codex_call.py::_walk` 在完整路径匹配之外，用 `or (... == name)` 把同名失败调用也纳入候选。真实记录中，第一次 `official` 派发因非法参数被拒，第二次同名派发成功，当前代码会把两次都算入候选并报 `subagent_unparsed`。建议排除有明确拒绝回执的调用，优先使用成功回执里的完整路径。 [同名重试记录](/Users/hongzefu/.codex/sessions/2026/12/05/rollout-2026-12-05T02-41-03-01a24526-3baf-73c3-a6f6-90891dc2542a.jsonl:25)

6. **脚本文本中仅引用派发名称也会触发误报。** `scripts/codex_call.py::JS_SPAWN_RE`、`_walk` 会把 `text("tools.spawn_agent")` 判成 `subagent_unparsed`。审查任务引用工具名即可触发。建议识别代码中的属性引用，排除字符串和注释，同时保留对实际点号及方括号引用的检查。

7. **同步报告在绑定成功前就被发布。** `scripts/codex_call.py::cmd_run` 在检查退出码和调用 `bind_in_thread` 前执行 `os.replace(..., report)`。末次尝试非零退出或没有匹配轮次时，也可能留下标准文件名 `report.md`，虽然命令最终返回失败。建议等零退出且唯一绑定成功后再发布。

## 上轮八条复核

| 上轮条目 | 本轮确认 |
|---|---|
| 1 首条真实用户消息 | `Rollout._parse`、`first_real_user_text` 已按 `provenance.type` 识别，能处理真实用户消息以 `# AGENTS.md instructions` 开头的反例。来源不完整的兼容问题见第 4 项。 |
| 2 主机检查 | `host_check` 先按实际主机名拒绝已登记 AWS，再读强制键。配置非对象、缺 `machines`、`machines` 非对象均明确拒绝。 |
| 3 收集退出码优先 | `cmd_collect` 已在绑定和歧义判断前拦截已写回的非零码，后台型号错误统一为 `reason=exit`，型号诊断进 `detail`。核验期间写回的情况见第 1 项。 |
| 4 显式派发参数 | `_walk` 要求三项键齐全，`_verify_once` 核对 Luna／`high`／`none`。方括号静态写法已覆盖，误报见第 5、6 项。 |
| 5 逐轮归属 | `_walk` 已按 `parent_turn_id` 逐轮归属，递归传入 `set(attributed)`，首行子记录会标 `subagent_running`。续派待落盘的缺口见第 2 项。 |
| 6 重新核验与回写 | `cmd_verify` 已检查报告非空并写回当前核验细节，`_verify_once` 已检查父日志末行。退出码仍使用旧快照，见第 1 项。 |
| 9 启动脚本退出码 | `cmd_run`、`cmd_tui` 生成的脚本在写回成功后执行 `exit "$rc"`，写回失败时记录失败并返回非零。 |
| 10 同步回退和独立报告 | `cmd_run` 已限制为非零退出、未显式指定型号、标准错误匹配，并按尝试隔离报告。活动缺失的判断和报告发布时间仍需修正，见第 3、7 项。 |

SOL_REVIEW=FAIL base=125c31d tip=697525e findings=7 blocking=3
