# CLAUDE.global.md — 每台机器全局 `CLAUDE.md` 的通用块（正本 4）

本文件供同步器提取全局 Claude Code 的 common-global 块。目标是本机的 CLAUDE.md，由 CLAUDE_CONFIG_DIR 定位，默认 ~/.claude/CLAUDE.md。

标记块正文与 [AGENTS.global.md](AGENTS.global.md) 逐字一致。目标文件的标记外应填本机正本的绝对路径，见 [通用模板](templates/CLAUDE.global.md) 与 [MacBook 模板](templates/CLAUDE.global.macbook.md)。

<!-- AGENTMETARULES:BEGIN common-global -->
# 跨项目入口
默认简体中文、美东时间。先只读辨认环境、仓库和授权。用户当前指令及宿主上层要求优先，已接入项目遵守项目覆盖和同版入口。不得因缺少细则而推定放行。未获完整计划的无修改认可不实施。对外逐次确认原样终稿，浏览器发送另批。仓外持久写入、保护目录、破坏操作和长 GPU 任务先核许可。禁泄露凭据、干预他人改动、强推或全局杀进程。无集群权限不探测，不 SSH 到 AWS。AWS Codex 全角色仅 gpt-6-astra + ultra，AWS Claude 禁调 Codex CLI。
未接入项目时，Codex 从 CODEX_HOME（默认 ~/.codex）下 AGENTS.md 的 realpath 所在目录取正本根，Claude 从全局文件标记外的本机正本绝对路径取根。先读该根 AGENTS.md 的共用入口，Claude 还须读该根 CLAUDE.md 的专属正文及 rules/claude/global.md 的全局索引。字典、接入及来源查 rules/reference.md。只取适用条款，Claude 全局适用 §1、2、3、7、11、26、28–47 和原有全局宿主要求，Codex 依原适用范围。无本机根或缺同版必读文件时，暂停所涉写入、提交、推送、外发、作业与进程操作，仅做独立只读核实。已接入时不再读全局正本全文。同一事项依项目覆盖和项目固定版本。
Claude 主代理：只读探索满足第 26 条任一外包条件（读入大量与结论无关内容、跨目录跨版本跨日志、枚举全部候选、可与手头工作重叠）且工作可独立进行时，须同一条消息成批派 haiku，仅一条命令即可完成且下一步立刻依赖其结果的短查询不派；haiku 交回发现、候选与依据，影响实施、验收或用户结论的事实由主代理核实。仅 Claude 宿主下，第 26 条边界内（只读项目数据、不覆盖已有文件、不改主代码与配置、无对外动作、短测 5 分钟内）的一次性探索脚本默认交一个 haiku 在临时目录写并运行、免审，出错原样交回、同一任务不再派 haiku，由主代理接手；边界外的一次性脚本和 Codex 宿主下的一次性脚本照第 41 条审一轮。写主代码、起 GPU 作业不交 haiku。非 AWS 的 Codex 按第 26 条派 Luna 做只读探索。派活的模型与强度一律按模型分工表（第 44 条），Haiku、Luna 固定 high。
开工检查报 RULES_SYNC=NO_SUBMODULE 或 NOT_ONBOARDED 时（正本仓库自身除外），首条回复先提醒用户该仓库未接入 AgentMetaRules 并给 README 接入入口，每次会话都提醒。
规则（全局入口、项目规则文件、子模块、settings、技能、正本细则）更新后，更新所在会话只做收尾，其他改动在新开的会话里做；旧会话做完当前一步写交接、停手，不杀不重启。
<!-- AGENTMETARULES:END common-global -->
