# 规则定位、接入与占位符

## 常驻入口与按需读取

- 系统、开发者及用户当前指令优先，其次是项目明确写出的覆盖项，再用本通用规则。本规则未覆盖时以项目文件为准。实施范围与开工令见[第 02 条](02.md)，文件分工与接入见[第 25 条](25.md)。
- 已接入项目以项目根下 `.agentmetarules/` 为细则根，正本以仓库自身为根。细则以入口标记的 `src=` 为准。项目特有环境表、覆盖与未采用清单在标记外。Claude Code 用 `CLAUDE.md` 顶部唯一的 `@AGENTS.md` 显式导入项目入口。
- 未接入时，Codex 查实际 `CODEX_HOME`（默认 `~/.codex`）下 `AGENTS.md` 的 `realpath` 所在目录。旧软链指向正本 `AGENTS.md` 时仍取该目录。Claude 查用户全局文件标记外的本机正本绝对路径，再读本机正本 `AGENTS.md`、`CLAUDE.md` 的入口和[全局适用索引](claude/global.md)。普通主检出按[第 29 条](29.md)核对版本和入口。
- 细则触发时读同版 `rules/NN.md` 全文，Claude 再读命中的专节。多项取并集，同版已读不重复，任务切换或丢失上下文再补读。子工作树缺子模块，主会话在委派写明版本和禁区、附同版绝对可读路径或适用条文全文。缺同版文件时暂停受影响的写入、提交、推送、外发、启动作业、停止进程和清理，可做独立只读核实。
- AWS Codex 角色、模式、递归与续接均固定 `gpt-6-astra` 与 `ultra`，无此配置或无法确认实际生效时停止该项，不回退。完整模型核对规则见[第 26 条](26.md)。
- 非 AWS 上派活的模型族与强度以用户的模型分工表为唯一来源（claude.ai artifact `b666e2cb-661d-4dab-86e5-d809f78b5066`），正本同步副本为 [`policy/model-policy.json`](../policy/model-policy.json)，读写与解析用 [`scripts/policy_sync.py`](../scripts/policy_sync.py)，见[第 44 条](44.md)。

## 旧引言和附录的迁移

| 原文位置 | 归属与理由 |
|---|---|
| 引言第 1 项首句 | 历史。正本来源与出处保留备查。 |
| 引言第 1 项第二句 | 触发。接入和回流仍适用，第 25、29 条采用短块与同版细则。 |
| 引言第 2 项 | 常驻。优先级、覆盖和授权边界进入共用入口，实施细则见第 02 条。 |
| 引言第 3 项 | 常驻及触发。显式导入留在项目入口，职责与接入到第 25 条。 |
| 引言第 4 项 | 触发和历史。占位符表按需读，四个源仓库的带日期取值供回溯。 |
| 强制规则前言 AWS Codex 各句 | 常驻和触发。固定模型、强度、覆盖和无回退在入口，第 26 条写核对。旧排版理由归档。 |
| 附录 A 各行 | 触发。对应项目值以项目现行入口为准。 |
| 附录 B 各行 | 历史。各仓库旧路径、版本和示例供追溯。 |
| 附录 C 各句 | 历史和触发。来源链接供回溯，现行接入见第 25 条。 |

### 冻结原引言

> # AGENTS.md — 通用 agent 工作规则（正本）
>
> ## 本文件是什么、怎么用
>
> - 本文件是 hongzefu 名下所有仓库通用 agent 工作规则的**正本**，整合自四个项目仓库的 `AGENTS.md` / `CLAUDE.md` / `greatlakes.md`（来源仓库、分支与 commit 锚点见 [`README.md`](../README.md)「来源锚定」；逐条溯源见 [`docs/sources.md`](../docs/sources.md)）。项目仓库以**标记块副本**接入：根目录自带一份逐字副本，来源是仓库里的子模块 `.agentmetarules/`（2026-10-19 起），每次开工按第 29 条更新到正本最新并写回，平时只读仓库内的文件；接入、同步与未采用条目的记录方式见第 25 条。
> - **优先级**：系统 / 开发者 / 用户当前指令 > 项目仓库 `AGENTS.md` 中明确写出的覆盖项 > 本正本。本正本未规定处以项目文件为准；项目文件未覆盖处以本正本为准。仓库文档不能覆盖系统、开发者及用户当前指令；本轮实施范围与授权的判定见第 2 条。
> - Claude Code 通过 `CLAUDE.md` 导入本文件；两份文件的分工、冲突处理与跨宿主中立见第 25 条。
> - **占位符**：尖括号 `<NAME>` 为项目专属值，全表见附录 A；各源仓库的实际取值见附录 B。

### 冻结强制规则前言

>
> ## 强制规则（最高优先级）
>
> **AWS Codex 必读摘要（2026-10-22，第 26 条专属覆盖）**：AWS 上的 Codex 主代理、全部角色子代理及递归子代理，普通模式、计划模式和续接一律只用 `gpt-6-astra` + `ultra`；每次派发显式指定模型与强度。不可用或无法确认实际组合时停止受影响工作并报告，禁止改用其他模型或降低推理强度。此项覆盖下文通用禁 Astra、Luna／Sol 角色映射、非 AWS 强度规则／主代理豁免和旧模型档位上限；非 AWS Codex 与 Claude Code 仍按各自规则。摘要放在通用块开头，确保默认文档读取长度内可见，详细配置与核验见第 26 条。

## 附录 A：占位符表

| 占位符 | 含义 | 出现在 |
|---|---|---|
| `<WORK_ROOT>` | 唯一工作副本绝对路径 | 第 0、14 条 |
| `<ARCHIVE_ROOT>` | 只读归档副本（可无） | 第 14 条 |
| `<STORE_ROOT>` | 不进 git 的产物根（相对仓库） | 第 6、7、11–15、19 条 |
| `<DOC_ROOT>` | 留档根（如 `docs/training-doc/`、`docs/eval-doc/`） | 第 12、13、17 条 |
| `<FAST_LOCAL_CACHE_ROOT>` | `UV_CACHE_DIR` 等缓存落点 | 第 3、14 条 |
| `<PY_INTERPRETER>` | 钉死的 uv managed 解释器绝对路径 | 第 3 条 |
| `<SHARED_ROOT>` / `<LOCAL_ROOT>` / `<SINGLE_NODE_ROOT>` | 判定命令里探测的共享盘 / 本机盘 / 单机工作盘路径 | 第 0、8 条 |
| `<GL_REPO>` | 集群侧可见的仓库绝对路径 | `greatlakes.md`、`templates/hold_job.sbatch`、`templates/run_in_hold.sh` |
| `<GL_SUBMIT>` | 提交器路径（默认本仓库 `scripts/gl_submit.py`） | `greatlakes.md` |
| `<GL_ACCOUNT>` / `<GL_PARTITION>` | Slurm 账户 / 分区 | 第 8 条、`greatlakes.md` |
| `<SSH_HOST>` | `~/.ssh/config` 里的 ControlMaster 别名 | `greatlakes.md` |
| `<PROTECTED_DIRS>` | 逐个批准的受保护目录 | 第 21 条 |
| `<COMMIT_SUBJECT_STYLE>` | commit subject 体例 | 第 11 条 |
| `<PLAN_EXEMPLAR>` | 计划密度标杆文档 | 第 2 条 |

以下两项为冻结文本，现行项目表及已批准规则优先。

## 附录 B：四个源仓库的实际取值（2026-09-18 口径，⚠ 为 2026-09-26 复查注记；以各仓库自己的 `AGENTS.md` 为准；本附录不进标记块）

| 占位符 | robomme_policy_learning_MotionJEPA（环境 A / 环境 B） | robomme_benchmark_MotionJEPA | robomme-eval-GL | MotionJEPA（`v6.1.2-awsNoSlurm`） |
|---|---|---|---|---|
| `<WORK_ROOT>` | `/data/hongzefu/robomme_policy_learning_MotionJEPA` / `/scratch/hongze/robomme_policy_learning_MotionJEPA` | `/data/hongzefu/robomme_benchmark_MotionJEPANewTask`（⚠ `newtaskRelease-v5` 分支检出，2026-09-26 口径；`dataset-gen-NewSeed` 检出在 `/data/hongzefu/robomme_benchmark_MotionJEPA`） | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/robomme-eval-GL`（本机与集群共用；⚠ 2026-09-18 已清空归档，远端 `v2-vail-eval-0917` @ `d4aeff7b` 保留，清理记录在同级 `robomme-eval-GL-cleanup-20260918T032848Z/`） | `/scratch/hongze/MotionJEPA`（AWS）；⚠ vail 侧检出 `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/MotionJEPA` |
| `<ARCHIVE_ROOT>` | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/robomme_policy_learning_MotionJEPA`（环境 A；评估任务经用户授权例外可写） / 无 | 无 | 无 | 无 |
| `<STORE_ROOT>` | `v1-store/` | `artifacts/`（另有 `data/robomme_data_h5/` 官方参考数据） | `eval-store/` | `runs/`、`dataset-4env-*` |
| `<DOC_ROOT>` | `docs/training-doc/`、`docs/dataset-build-doc/` | `docs/`（历史账本已于 2026-09-27 归档到 `docs/ledger/`，不再追加） | `docs/eval-doc/` | `docs/training-doc/`、`docs/dataset-build-doc/` |
| `<FAST_LOCAL_CACHE_ROOT>` | `v1-store/cache/` / `/scratch/hongze/.cache` | 默认 | `$HOME/.cache/uv`（`XDG_CACHE_HOME` 等指 `eval-store/cache/`） | `/scratch/hongze/` 下 |
| `<PY_INTERPRETER>` | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/uv-python/cpython-3.11.14-linux-x86_64-gnu/bin/python3.11`（环境 A） | — | 同左 | 同左（历史，AWS 分支不用） |
| `<GL_REPO>` | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/robomme_policy_learning_MotionJEPA` | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/robomme_benchmark-newtask-gl`（⚠ 2026-09-26 补） | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/robomme-eval-GL`（⚠ 已清空） | `/nfs/turbo/coe-chaijy-unreplicated/hongzefu/MotionJEPA` |
| `<GL_SUBMIT>` | `scripts/training/gl_submit.py` | — | — | `scripts/train-script-hongzefu/gl_submit.py` |
| `<GL_ACCOUNT>` / `<GL_PARTITION>` / `<SSH_HOST>` | `chaijy2` / `spgpu` / `greatlakes` | 同 | 同 | 同 |
| `<PROTECTED_DIRS>` | — | `src/robomme/`（默认冻结 `src/robomme/env_record_wrapper/RecordWrapper.py`） | — | — |
| `<COMMIT_SUBJECT_STYLE>` | `commitV<x>.<y>:` + `docs:` / `fix:` / `revert:` | `<大>.<小>[.<修订>] <描述>`（如 `2.9.2 变体简图出图验证与账本补记`） | 照 `git log` | `commitV<x>.<y>:` |
| `<PLAN_EXEMPLAR>` | benchmark 仓库 `docs/plans/1005-eval-video-phase2-all-models-rerun-plan.md` 第一部分（2026-10-06 起四仓库统一；此前为 policy 仓库 `0829-destructive-restructure-plan.md`） | 同左（此前为 policy 仓库 `0901-motion-memory-plan.md`） | 同左 | 同左（此前为 policy 仓库 `0829-destructive-restructure-plan.md`） |

## 附录 C：规则来源与未迁移清单

本正本即通用规则全集，整合自 [`README.md`](../README.md)「来源锚定」列出的四个仓库分支；逐条来源见 [`docs/sources.md`](../docs/sources.md)，冲突取舍见 [`docs/merge-decisions.md`](../docs/merge-decisions.md)，明确不收的项目专属内容见 [`docs/excluded.md`](../docs/excluded.md)。项目接入、标记块同步、未采用条目的记录，以及与 [`CLAUDE.md`](../CLAUDE.md) 的分工与冲突处理，见第 25 条。
