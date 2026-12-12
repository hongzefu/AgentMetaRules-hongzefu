# CLAUDE.md

本文件是 Claude Code 的入口。下面的导入加载本仓库的 AGENTS.md。模板的全零 src 表示尚未填入正本，blob 是占位文字的哈希。标记块由 .agentmetarules/ 内的同步器从正本填入，项目专属补充在块外。各动作先从 .agentmetarules/rules/claude/ 读取同版本细则，冲突时以项目 AGENTS.md 的明示覆盖为准。

@AGENTS.md

<!-- AGENTMETARULES:BEGIN common-claude src=0000000000000000000000000000000000000000 blob=065158022a84f8bbc9ca94bbd7d6b40d511a59e9 -->
（由 sync_rules.py self-apply 填入，勿手改）
<!-- AGENTMETARULES:END common-claude src=0000000000000000000000000000000000000000 blob=065158022a84f8bbc9ca94bbd7d6b40d511a59e9 -->

## 项目专属补充

- **Monitor 过滤词表补充**：本仓库作业的缺陷特征行 / 完成行：`<字符串>`（「静默空转」类缺陷必须把特征行加进过滤器，不能只盯 `EXIT_CODE=`）。
- **Skill 调用**：本仓库当前环境 <有 / 无> 集群访问；<有集群访问时> 查 `<GL_ACCOUNT>` 占用先调 `greatlakes-usage`。
- **plan mode 只读核实清单**：本仓库的坑（<如 editable 指向、安装顺序、已知缺陷>）都是只读就能查清的，进入实施前先核实。
