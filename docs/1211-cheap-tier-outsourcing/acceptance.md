# 1211 小模型外包放量：合并后判定行与验收记录

美东 2026-12-11／12 夜间，主会话签发。合并提交 9cc2ac1（合并前 main 1a4bb0b，分支 TIP 2d2f922）。

## 合并后

- `SKILL_CMP=PASS`（合并后立即重装 codex-call 技能，与正本逐字节一致）
- `REPO_CHECKS=PASS`：`git diff --check` 无输出；`sync_rules.py lint` → `LINT_SUMMARY=PASS pass=4 fail=0`；`sync_rules.py check` → `SYNC_SUMMARY=PASS pass=1 fail=0 missing=0`；`py_compile`、`bash -n`、`json.tool` 退出码均 0
- `CODEX_CALL_TESTS=PASS n=149`
- `TEXT_CONSISTENCY=PASS leftovers=0`：`gpt-6.2-astra` 0 行；`Workflow 50`／`设为 50`／`"50"` 0 行；`先问用户`／`用户同意才写` 0 行；`<50` 类 4 行，全是审批阈值（CLAUDE.md:20、rules/26.md:46、rules/claude/workflow.md:5、:6）；`gpt-6-astra` 合并前后都是 69 行
- 合并后审查：sonnet `POST_MERGE_REVIEW=PASS merge=9cc2ac1 files=19 findings=0 blocking=0`；Sol `SOL_REVIEW=PASS findings=0 blocking=0 call=review-1211235610-22f8`
- `POST_MERGE_REVIEW=PASS merge=9cc2ac1 tests=CODEX_CALL_TESTS:PASS files=19`，已推送
- 回流：`SYNC_SUMMARY=PASS`，本次没有改到全局入口块（CLAUDE.global.md 未动），Aspen 无需 apply

## 配置

- `BASH_CAP_LIVE=PASS`：新开 `claude -p`（不带 `--settings`）跑 `seq 1 3000`，输出被存成文件，预览止于 527
- `CONCURRENCY_SET sub=256 wf=256`（只读回，实际并发峰值未验证）；`worktree.baseRef=head`，`bashOutputMaxChars=2000`

## 行为验收

`BEHAVIOR_3Q dispatch=1 q2_by=haiku q3_first=main q3_rerun_by_haiku=0 q3_redispatch=0 reviewed=0 takeover=none`

与预期（dispatch≥2、q2_by=haiku、q3_first=haiku、takeover=main）不完全相符：

- 第一场（会话 f8c56818，opus，66 秒，提示词见 behavior-run1-prompt.md，结果见 behavior-run1-result.md）
  - 题①：主会话先用一条命令列出三个目录的命中文件，再派 1 个 haiku（Explore）归纳；少于预期的 2 个以上分片。haiku 漏数 1 个文件，主会话抽查后改正。
  - 题②：haiku 在 /tmp/date-count-1211/ 写脚本并运行，退出码 0，未送审。主会话随后用 grep 把全表独立重算了一遍核对，结果一致。
  - 题①②的两个 haiku 在同一条消息里派出。
  - 题③：输入文件不存在，主会话一条 `ls` 发现后如实报告，没有派任何代理。出题有误：这种情况本就不该派。
- 第二场补测（会话 1ec24cba，opus，19 秒，结果见 behavior-run2-result.md）：CSV 存在但缺少题目要求的 `success`、`robot_id` 列。主会话自己检查表头后停下询问，没有派代理、没有写脚本。它在收尾里写的下一步是「我写一个一次性脚本……按规则交 Sol 审一轮正确性」，即没有走「交 haiku、不送审」这条路，并自述尚未读第 26、39、41 条全文。

结论：
1. 「成批派 haiku」「haiku 写一次性探索脚本且不送审」在第一场出现了。
2. 「haiku 失败后交回、主会话接手、不重派」两场都没有被触发，未验证。
3. 一次性探索脚本交 haiku 在条文里写的是「可由主代理明确委派」，不是默认；第二场主会话打算自己写并送 Sol 审。这与用户原话「直接描述完让 Haiku 做」有差距，是否改成默认由用户定。
4. 主会话对 haiku 脚本产物做了全量重算式核对，省上下文的效果打折。

## 审查档案

- premerge-sol-round1.json、premerge-sol-round2.json：Sol 合并前两轮报告
- planreview-sol-unverified.json：开工前计划审查的 Sol 报告，该次 CODEX_CALL=FAIL reason=subagent_model，未采信，仅作线索
- 第 40 条判定：`OVERTHINK_REVIEW=DONE round=0 must_fix=0 extreme=4 logic=0 judge=opus`，四条已知局限见合并提交 9cc2ac1 的正文
