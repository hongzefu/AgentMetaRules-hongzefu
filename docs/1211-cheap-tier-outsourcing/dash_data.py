"""生成用量看板的数据块：按日（近 30 天）、周（周一起）、月汇总各模型 [输入, 输出, cache写, cache读, 请求数]，美东时间，按消息去重。只读。"""
import collections
import datetime
import glob
import json
import os
import sys
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
now = datetime.datetime.now(ET)
day = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0, 0, 0, 0]))
seen = set()
for path in glob.glob(os.path.expanduser("~/.claude/projects/**/*.jsonl"), recursive=True):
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
            ts = d.get("timestamp")
            if not u or not ts or not model.startswith("claude-"):
                continue
            key = (m.get("id"), d.get("requestId"))
            if key in seen:
                continue
            seen.add(key)
            try:
                t = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ET)
            except ValueError:
                continue
            a = day[t.date()][model]
            a[0] += u.get("input_tokens") or 0
            a[1] += u.get("output_tokens") or 0
            a[2] += u.get("cache_creation_input_tokens") or 0
            a[3] += u.get("cache_read_input_tokens") or 0
            a[4] += 1


def roll(keyfn, days):
    out = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0, 0, 0, 0]))
    for dt in days:
        for model, v in day[dt].items():
            o = out[keyfn(dt)][model]
            for i in range(5):
                o[i] += v[i]
    return [{"k": k, "m": {m: v for m, v in out[k].items()}} for k in sorted(out)]


alld = sorted(day)
cut = now.date() - datetime.timedelta(days=29)
models = collections.Counter()
for dt in alld:
    for model, v in day[dt].items():
        models[model] += v[4]
res = {
    "generated": now.strftime("%Y-%m-%d %H:%M 美东"),
    "first": alld[0].isoformat() if alld else None,
    "models": [m for m, _ in models.most_common()],
    "days": roll(lambda x: x.isoformat(), [x for x in alld if x >= cut]),
    "weeks": roll(lambda x: (x - datetime.timedelta(days=x.weekday())).isoformat(), alld),
    "months": roll(lambda x: x.strftime("%Y-%m"), alld),
}
json.dump(res, sys.stdout, ensure_ascii=False, separators=(",", ":"))
