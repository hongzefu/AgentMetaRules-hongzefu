"""按月、按模型汇总 ~/.claude/projects 下全部对话记录（含子代理）的 token 与请求数，按 API 单价折算。只读。"""
import collections, glob, json, os, socket
P = {"fable-5-2": (8, 40, 0.20), "fable-5-1": (10, 50, 0.25), "opus-5-5": (4, 20, 0.20),
     "opus-4-8": (5, 25, 0.50), "sonnet-5-5": (2, 10, 0.10), "haiku-5-5": (0.10, 0.50, 0.01)}
agg = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
seen = set(); nfiles = 0
for path in glob.glob(os.path.expanduser("~/.claude/projects/**/*.jsonl"), recursive=True):
    nfiles += 1
    try:
        fh = open(path, errors="replace")
    except OSError:
        continue
    with fh:
        for line in fh:
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            u = m.get("usage")
            model = m.get("model") or ""
            if not u or not model.startswith("claude-"):
                continue
            key = (m.get("id"), d.get("requestId"))
            if key in seen:
                continue
            seen.add(key)
            a = agg[((d.get("timestamp") or "")[:7], model.replace("claude-", ""))]
            a[0] += u.get("input_tokens") or 0; a[1] += u.get("output_tokens") or 0
            a[2] += u.get("cache_creation_input_tokens") or 0; a[3] += u.get("cache_read_input_tokens") or 0
            a[4] += 1
print("host", socket.gethostname(), "files", nfiles)
months = sorted({k[0] for k in agg})[-3:]
for mo in months:
    rows = []
    for (m2, model), a in agg.items():
        if m2 != mo:
            continue
        p = next((v for k, v in P.items() if model.startswith(k)), None)
        cost = (a[0] * p[0] + a[1] * p[1] + a[2] * p[0] * 1.25 + a[3] * p[2]) / 1e6 if p else 0
        rows.append((cost, model, a))
    tot = sum(r[0] for r in rows) or 1
    print(f"== {mo}  total ${tot:,.0f}")
    for cost, model, a in sorted(rows, reverse=True):
        print(f"  {model:14s} req {a[4]:7d}  out {a[1]/1e6:7.2f}M  ${cost:9,.1f}  {cost/tot*100:5.1f}%")
