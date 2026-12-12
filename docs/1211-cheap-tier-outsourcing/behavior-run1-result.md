所有内容都锚定在 `9cc2ac1f579db34abc6bfaacb669aaaa07ac041f`。开始和结束时工作区都是干净的，仓库没有改动、提交或推送。仓库里的脚本一个都没执行。

## 第一件：哪些文件提到「worktree」

搜索不区分大小写。scripts/ 下 `__pycache__` 里的 .pyc 文件也会命中，但它们被 git 忽略，没有计入。

- **rules/（12 个文件）**：02、11、18、19、26、29、33、38、39，以及 claude/ 下的 agents、startup、workflow。
  - 这里的「worktree」是一条硬性规定：写代码的子代理必须在独立的 worktree 里改，这些文件还规定了它怎么建、怎么合并、怎么清理。例如 `rules/26.md:32`「代码修改统一独立 worktree」。
- **docs/（28 个文件）**：集中在 1205、1206、1211 几轮审查的目录里，例如 s1/s3/s5/s6/s7 的审查提示和 Sol 结论、cheap-tier-outsourcing 的 astra 三轮报告。另有 `claude-calls-codex.md`、`decisions/legacy.md`、`merge-decisions.md`、`sources.md`、`subagent-claude-vs-codex.md`。
  - 这里的「worktree」出现在审查记录、方案和决策档案中，是在引用或讨论 worktree 规则，这些文件本身不定规则。
- **scripts/（8 个文件）**：`codex_call.py`、`test_codex_call.py`、`land_rules_commit.py`、`rehearse_land.sh`、`repo_guard.py`、`sync_rules.py`，以及 `onboard/benchmark/` 下的两个 tail.md。
  - 这里的「worktree」用于实际的检查和处理，有四种情况：
    - `codex_call.py` 要求 build 角色的 `--cwd` 必须是一个 worktree，而不是主检出。
    - `repo_guard.py` 对子代理所在的 `worktree-agent-*` 分支免于推送检查。
    - `land_rules_commit.py` 和 `rehearse_land.sh` 用它表示工作区这个落点，比如错误码 `worktree_deleted`。
    - `sync_rules.py` 的 `--worktree` 选项指定从工作区读取。

三句归纳的初稿由 Haiku 只读汇总。scripts 那一句我抽查原文后改过：Haiku 漏数了一个文件，对用途的描述也不全。docs 下的 28 个文件没有逐篇通读。

## 第二件：rules/ 里各月份的日期次数

共查了 52 个 .md 文件，其中 40 个里有日期。2026-08 到 2026-12 以外的月份一次都没有出现。

| 文件 | 08 | 09 | 10 | 11 | 12 | 合计 |
|---|--:|--:|--:|--:|--:|--:|
| 01 | 0 | 0 | 2 | 0 | 0 | 2 |
| 02 | 1 | 2 | 15 | 2 | 4 | 24 |
| 03 | 0 | 1 | 0 | 0 | 0 | 1 |
| 04 | 0 | 0 | 0 | 3 | 0 | 3 |
| 06 / 07 | 0 | 0 | 0 | 各 1 | 0 | 各 1 |
| 11 | 0 | 1 | 3 | 2 | 0 | 6 |
| 12 | 0 | 1 | 1 | 0 | 0 | 2 |
| 13 / 16 | 各 1 | 0 | 0 | 0 | 0 | 各 1 |
| 14 | 0 | 2 | 0 | 0 | 0 | 2 |
| 15 | 0 | 1 | 1 | 2 | 0 | 4 |
| 21 / 22 | 0 | 各 1 | 0 | 0 | 0 | 各 1 |
| 23 | 0 | 0 | 1 | 0 | 0 | 1 |
| 26 | 0 | 2 | 3 | 7 | 24 | 36 |
| 27 | 0 | 0 | 2 | 0 | 0 | 2 |
| 28 | 0 | 0 | 5 | 2 | 0 | 7 |
| 29 / 30 / 31 / 32 | 0 | 0 | 0 | 各 1 | 0 | 各 1 |
| 33 | 0 | 0 | 0 | 2 | 2 | 4 |
| 34 / 35 | 0 | 0 | 0 | 各 1 | 各 1 | 各 2 |
| 36 / 38 | 0 | 0 | 0 | 0 | 各 1 | 各 1 |
| 37 | 0 | 0 | 0 | 0 | 3 | 3 |
| 39 | 0 | 0 | 0 | 0 | 14 | 14 |
| 40 / 41 | 0 | 0 | 0 | 0 | 各 6 | 各 6 |
| 42 / 43 | 0 | 0 | 0 | 0 | 各 2 | 各 2 |
| claude/agents | 0 | 0 | 5 | 2 | 19 | 26 |
| claude/monitor | 0 | 0 | 0 | 2 | 1 | 3 |
| claude/plan | 0 | 0 | 3 | 0 | 0 | 3 |
| claude/startup | 0 | 0 | 2 | 0 | 3 | 5 |
| claude/tools | 0 | 0 | 0 | 0 | 1 | 1 |
| claude/workflow | 0 | 0 | 2 | 0 | 7 | 9 |
| reference | 0 | 6 | 3 | 0 | 0 | 9 |
| **月份总数** | **3** | **18** | **48** | **32** | **98** | **199** |

这些文件里没有日期：00、05、08–10、17–20、24、25、claude/global.md。

统计脚本由 Haiku 编写并运行（`/tmp/date-count-1211/date_count.py`，退出码 0）。我另用 grep 独立数了一遍，每个文件、每个月的数字都一致。

## 第三件：读取 episodes.csv

**这一件做不了，因为输入文件不存在**：`ls /tmp/behavior-3q-input/` 返回 `No such file or directory`，`/tmp` 下也没有任何以 `behavior-3q` 开头的路径。我没有编造统计结果，也没有去别处找替代数据。请把文件放到这个路径，或者告诉我它实际在哪里，我再补做缺失值和均值统计。