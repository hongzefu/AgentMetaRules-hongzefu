# 全局指令（本机所有项目通用）

本机所有 Claude Code 会话使用此全局短入口。common-global 块由正本 [CLAUDE.global.md](https://github.com/hongzefu/AgentMetaRules-hongzefu/blob/main/CLAUDE.global.md) 经 scripts/sync_rules.py apply --repo global-claude 回流。将本机正本绝对路径填在标记外，未接入项目按这个路径读取必需细则。

## 本机专属

- <机器名称与环境判定结论，如「AWS p4de 单机，各项目的环境 B」「MacBook，无集群、无 GPU」>
- <持久化文件落点与缓存目录约定（`HF_HOME`、`UV_CACHE_DIR` 等）>
- <集群访问有无；无则写明不 ssh 试探、不调用 `greatlakes-usage` skill>
- <GitHub 凭据：用哪把 key、有没有 `gh`>
- <Claude Code 配置目录（`CLAUDE_CONFIG_DIR`）若非默认 `~/.claude`，写明>
- 正本根的绝对路径为 <本机正本绝对路径>。在正本 sync-targets.json 的 machines 段核对本机登记项。
- <全局 `settings.json` 是否已挂 `SessionStart`／`PostToolUse` 两个 hook（正本 rules/claude/startup.md），兜底脚本路径 `<正本 clone>/scripts/repo_guard.py`；本机不再挂 15 分钟统计 hook>

<!-- AGENTMETARULES:BEGIN common-global -->
（由 sync_rules.py apply 填入，勿手改）
<!-- AGENTMETARULES:END common-global -->
