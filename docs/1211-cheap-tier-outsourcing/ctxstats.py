"""统计最近 N 天主会话（非子代理链）里各工具返回内容占了多少字符。只读。"""
import collections
import glob
import json
import os
import sys
import time

days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
cut = time.time() - days * 86400
root = os.path.expanduser("~/.claude/projects")
calls = collections.Counter()
chars = collections.Counter()
bash_calls = collections.Counter()
bash_chars = collections.Counter()
agent_models = collections.Counter()
big = collections.Counter()
nfiles = 0
for path in glob.glob(root + "/*/*.jsonl"):
    if os.path.getmtime(path) < cut:
        continue
    nfiles += 1
    idmap = {}
    try:
        fh = open(path, errors="replace")
    except OSError:
        continue
    with fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("isSidechain"):
                continue
            msg = d.get("message") or {}
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    name = b.get("name", "?")
                    if name.startswith("mcp__"):
                        name = "mcp:" + name.split("__")[1][:24]
                    inp = b.get("input") or {}
                    sub = None
                    if name == "Bash":
                        cmd = (inp.get("command") or "").strip()
                        import re as _re
                        c2 = _re.sub(r"^(cd\s+\S+\s*(&&|;)\s*)+", "", cmd)
                        c2 = _re.sub(r"^(\w+=\S+\s+)+", "", c2)
                        toks = c2.split()
                        sub = toks[0].split("/")[-1][:20] if toks else "?"
                        if sub in ("uv",) and len(toks) > 2:
                            sub = "uv " + " ".join(t for t in toks[1:6] if not t.startswith("-"))[:22]
                        if sub in ("git", "tmux", "gh", "python", "python3") and len(toks) > 1:
                            sub = sub + " " + toks[1][:14]
                        bash_calls[sub] += 1
                    if name in ("Agent", "Task"):
                        agent_models[(inp.get("model") or "default") + "/" + (inp.get("subagent_type") or "general")] += 1
                    calls[name] += 1
                    idmap[b.get("id")] = (name, sub)
                elif b.get("type") == "tool_result":
                    name, sub = idmap.get(b.get("tool_use_id"), ("?", None))
                    c = b.get("content")
                    n = len(c) if isinstance(c, str) else sum(len(x.get("text", "")) for x in c if isinstance(x, dict)) if isinstance(c, list) else 0
                    chars[name] += n
                    if n > 8000:
                        big[name] += 1
                    if sub:
                        bash_chars[sub] += n
tot = sum(chars.values()) or 1
print(f"files={nfiles} days={days} total_result_chars={tot}")
print("tool calls chars share big(>8k)")
for name, n in chars.most_common(18):
    print(f"{name:28s} {calls[name]:7d} {n:11d} {n / tot * 100:5.1f}% {big[name]:5d}")
print("-- Bash by first command")
for name, n in bash_chars.most_common(22):
    print(f"{name:22s} {bash_calls[name]:7d} {n:11d} {n / tot * 100:5.1f}%")
print("-- Agent dispatch by model/type")
for name, n in agent_models.most_common(15):
    print(f"{name:40s} {n}")
