# 第 41 条与第 40 条改动（S5，守卫范围）的审查记录（2026-12-06 美东）

被审改动：合并提交 `a2183cc`（分支提交 `64dc524`、`e227448`、`e719381`、`8714321`）。审查提示词都附了 `templates/review_scope.md`，即用新规则审新规则。

| 步骤 | 被审版本 | `sonnet` | Sol | 处置 |
|---|---|---|---|---|
| 合并前第一轮 | `e227448` | 不通过，1 条 | 不通过，6 条（`s5_premerge.sol.json`） | 采纳 5 处措辞修正（`e719381`）；不采纳 1 条（标记块外前言补条号，属正本自己的前言） |
| 合并前第二轮 | `e719381` | 通过 | 不通过，剩 2 条（`s5_premerge_r2.sol.json`） | 不再续改，送判定 |
| 判定 | 同上 | — | — | 一个 `opus` 子代理单独判：2 条均为极端 |
| 合并后 | `a2183cc` | 通过 | 通过，0 条（`s5_postmerge.sol.json`） | 推送 |

判定行：

```
PRE_MERGE_REVIEW=PASS REVIEW_BASE=987b7d0 REVIEW_TIP=e719381
SOL_REVIEW=FAIL findings=2 blocking=0 call=review-1206225644-a5ea
OVERTHINK_REVIEW=DONE round=0 must_fix=0 extreme=2 logic=0 judge=opus
POST_MERGE_REVIEW=PASS MERGE=a2183cc
SOL_REVIEW=PASS findings=0 blocking=0 call=review-1206231611-431b
```

合并前审查之后，分支并入了正本 `d890a01`（另一会话的 Chrome 浏览规则）并解了两处冲突（`8714321`），合并后审查专门核对了这一步。

## 第一轮各条与处置

- `sonnet`：全局摘录的合并流程会让一次性脚本合并后再被派审一遍。已改。
- Sol 1：范围声明第一节会把不可逆步骤的审查也限成只看产物。已改（声明加「本节不适用于因不可逆而单独送审的那一步」）。
- Sol 2：同 `sonnet` 那条。已改。
- Sol 3：skill 的「每次审查都加 Sol」与续审示例会在判定后再调第三轮 Sol。已改（限定为每道审查门的前两轮）。
- Sol 4：第 41 条写「`sonnet` 加 Sol」，Codex 宿主做不到。已改（按宿主写明）。
- Sol 5：指向句「审查范围以守卫清单为界」会被读成清单外的实际路径不用查。已改。
- Sol 6：标记块外的前言不该改。不采纳。

## 已知局限（判定为极端，未改）

- `AGENTS.md` 第 26 条失败分支仍写「以新提交重审」，一次性脚本的例外写在同一句后半与第 41 条（冲突时以第 41 条为准）。最坏情况是多派一轮审查。
- `CLAUDE.global.md` 第 39 条摘录「每次审查手写 `SOL_REVIEW`」、`CLAUDE.md`「审查每次 `sonnet` 加 Sol 各一」未限定到调了 Sol 的轮次。最坏情况是复审时多记一行。

## 文件

- `<名>.prompt.md`：送给两位审查者的提示词正文；`<名>.sol.json`：Sol 报告原文；`calls.txt`：三次 Codex 调用的核验行。
- `sonnet` 与 `opus` 子代理的报告只在会话记录里，本文件上面各条是其要点。
