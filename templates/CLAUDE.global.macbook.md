# 全局指令（本机器所有项目通用）

本机所有 Claude Code 会话使用此全局短入口。common-global 块由正本 [CLAUDE.global.md](https://github.com/hongzefu/AgentMetaRules-hongzefu/blob/main/CLAUDE.global.md) 经 scripts/sync_rules.py apply --repo global-claude 回流。将本机正本绝对路径填在标记外，未接入项目按这个路径读取必需细则。

## 运行环境（本机专属）

- 本机为 MacBook（macOS / zsh），本机无 GPU、无 Slurm；不要 ssh 试探集群（greatlakes）、不调用集群相关 skill（`greatlakes-usage`）。
- SLED 实验室服务器（`aspen`、`vail`、`whistler` 等，按本机 `~/.ssh/config` 别名填写）可以直接 `ssh`，不必等用户逐次提出或批准（`AGENTS.md` 第 28 条 2026-11-09 子项）；AWS 不支持 SSH、不在校园网内，不尝试连接。
- `tmux` 需 `brew install tmux`；未安装时先提示用户安装，不擅自改用 nohup。
- 持久化文件落点、缓存目录与 GitHub 凭据按本机实际填写。
- 正本根的绝对路径为 <本机正本绝对路径>。在正本 sync-targets.json 的 machines 段核对本机登记项。
- 全局 `~/.claude/settings.json` 挂 `SessionStart`／`PostToolUse` 两个 hook（正本 rules/claude/startup.md），兜底脚本路径填本机正本 clone 的 `scripts/repo_guard.py`。

<!-- AGENTMETARULES:BEGIN common-global -->
（由 sync_rules.py apply 填入，勿手改）
<!-- AGENTMETARULES:END common-global -->
