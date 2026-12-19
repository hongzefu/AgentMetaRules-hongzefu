#!/usr/bin/env python3
"""按已同步的分工表检查 Claude Code 的 PreToolUse 调用。"""

from itertools import groupby
import json
from pathlib import Path
import re
import shlex
import sys

# 隔离模式不会把脚本目录加入模块搜索路径。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy_sync


def agent_denial(event, policy, cwd):
    request = event["tool_input"]
    model = request.get("model")
    effort = request.get("effort")
    if not model:
        return 'D1：派 Agent 须显式写 model，并按分工表选模型。'
    if model == "haiku" and effort != "high":
        return 'D2：派 Haiku 须写 effort:"high"。'
    if "agent_id" in event and model != "haiku":
        return 'D3：子代理只能派 model:"haiku"、effort:"high" 的帮手。'

    # 空字符串明确表示钩子 cwd 无项目覆盖，避免回退到钩子进程的目录。
    project = policy_sync.project_for(cwd) or ""
    roles = policy_sync._resolve_table(policy, machine_key=None, project=project)
    claude_roles = {role: row for role, row in roles.items() if row["host"] == "claude"}
    if model not in {row["family"] for row in claude_roles.values()}:
        return "D4：请从本项目分工表的 Claude 角色中选择 model。"
    tag = re.search(r"\[role=([^\]]*)\]", request.get("description", ""))
    if tag:
        role = tag[1]
        row = claude_roles.get(role)
        if row is None:
            return f"D4：请把 [role={role}] 改为分工表中的 Claude 角色。"
        if (model, effort) != (row["family"], row["effort"]):
            return f'D4：角色 {role} 须写 model:"{row["family"]}"、effort:"{row["effort"]}"。'
    return None


def launcher_invocations(command, cwd):
    if "codex_call.py" not in command:
        return

    # 只识别直接执行、Python 和仓库文档中的 uv run 启动方式。
    separators = ";&|\n"
    lexer = shlex.shlex(command, posix=True, punctuation_chars=separators)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return

    for is_separator, words in groupby(tokens, key=lambda word: bool(word) and set(word) <= set(separators)):
        if is_separator:
            continue
        args = list(words)
        if Path(args[0]).name == "uv" and args[1:2] == ["run"]:
            args = args[2:]
            while args and args[0].startswith("-"):
                args = args[1:]
        if args and re.fullmatch(r"python(?:3(?:\.\d+)?)?", Path(args[0]).name):
            args = args[1:]
            while args and args[0] in {"-B", "-E", "-I", "-s", "-S", "-u", "--"}:
                args = args[1:]
        if args and Path(args[0]).name == "codex_call.py":
            script = cwd / args[0]
            try:
                source = script.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            yield script, args[1:], "POLICY_TO_MECH" not in source


def startup_role(args):
    if not args or args[0] not in {"tui", "claude-tui"}:
        return None
    role = None
    options = iter(args[1:])
    for option in options:
        if option == "--as":
            role = next(options, None)
        elif option.startswith("--as="):
            role = option.partition("=")[2]
    return role


def subagent_launcher_denial(invocations, cwd):
    roles = [role for _, args, _ in invocations if (role := startup_role(args))]
    if not roles:
        return None
    project = policy_sync.project_for(cwd) or ""
    table = policy_sync._resolve_table(policy_sync.load_policy(), machine_key=None, project=project)
    for role in roles:
        row = table.get(role)
        if row is not None and row["family"] not in {"luna", "haiku"}:
            return f'D3：子代理只能调用探索角色（Luna 或 Haiku）。角色 {role} 解析为 {row["family"]}。'
    return None


def denial(event):
    tool = event.get("tool_name")
    if tool not in {"Agent", "Bash"}:
        return None
    cwd = Path(event.get("cwd") or Path.cwd())
    try:
        if tool == "Agent":
            return agent_denial(event, policy_sync.load_policy(), cwd)
        invocations = list(launcher_invocations(event["tool_input"]["command"], cwd))
        for script, _, legacy in invocations:
            if legacy:
                policy_sync.load_policy()
                return f"D5：{script} 不支持 --as。请升级规则子模块，并用支持 --as 的 codex_call.py。"
        if "agent_id" in event:
            return subagent_launcher_denial(invocations, cwd)
    except policy_sync.PolicyError:
        return None
    return None


def main():
    reason = denial(json.load(sys.stdin))
    if reason is not None:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}, ensure_ascii=False))


if __name__ == "__main__":
    main()
