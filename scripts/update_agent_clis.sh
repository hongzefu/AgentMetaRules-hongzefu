#!/usr/bin/env bash
# 每日更新 Claude Code CLI 与 Codex CLI（AGENTS.md 第 42 条，2026-12-11）。
# 调用方：sled-aspen、sled-vail 的用户 crontab（每天美东 04:37）；手动更新也用本脚本。
# Codex CLI 同时是 Codex app 连服务器时的后端（codex app-server proxy）。
# Claude 桌面 app 的服务器端后端（~/.claude/remote/）由 app 自己下载，本脚本不碰。
# 守卫（第 41 条清单，仅此四条）：
#   G1 一个工具更新失败仍继续更新另一个，末行判 FAIL 并写 fail(<码>)
#   G2 命令不存在记 missing，不算 FAIL
#   G3 不终止、不重启任何进程；旧会话继续用旧版
#   G4 不用 set -e，末行总会写出；cron 下 PATH 很少，开头补 PATH
# 日志：~/.local/state/agent-update/<YYYY-MM-DD>.log，末行
#   AGENT_UPDATE=PASS|FAIL host=<主机> claude=<旧>-><新>|missing|fail(<码>) codex=<同上>

export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

LOG_DIR="$HOME/.local/state/agent-update"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/$(date +%F).log"
HOST="$(hostname)"

log() { echo "$*" | tee -a "$LOG"; }

ver_of() { "$1" --version 2>&1 | head -n 1 | grep -oE '[0-9]+(\.[0-9]+)+' | head -n 1; }

overall=PASS
summary=""

log "==== agent-update host=$HOST start=$(date '+%F %T %Z') ===="
for tool in claude codex; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    log "[$tool] missing（PATH=$PATH）"
    summary="$summary $tool=missing"
    continue
  fi
  old="$(ver_of "$tool")"
  log "[$tool] path=$(command -v "$tool") before=${old:-unknown}"
  "$tool" update </dev/null 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
  new="$(ver_of "$tool")"
  log "[$tool] exit=$rc after=${new:-unknown}"
  if [ "$rc" -eq 0 ]; then
    summary="$summary $tool=${old:-unknown}->${new:-unknown}"
  else
    overall=FAIL
    summary="$summary $tool=fail($rc)"
  fi
done
log "==== end=$(date '+%F %T %Z') ===="
log "AGENT_UPDATE=$overall host=$HOST$summary"
