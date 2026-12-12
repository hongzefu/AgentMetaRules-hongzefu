"""常驻实时视图（rules/39.md「给用户看」的「常驻视图」）：整场会话只开这一个终端标签。

跟随两类文件，按时间往下滚动追加，不清屏：
  --codex <输出根>  其下各调用目录（<输出根>/<编号>/ 或 <输出根>/<子目录>/<编号>/）的 events*.jsonl，
                    经同目录的 codex_live_view.jq 整理后显示（Codex 的发言、命令、改动文件、任务清单、失败标红）；可给多个。
  --live  <目录>    其下 *.log 原样显示（保留颜色控制码与回车，如红绿灯实测脚本）；可给多个。
启动时已有的旧内容跳过，只看之后新增的；最近 --recent 秒内改过的那份最新事件文件（正在进行的一轮）从头显示。
之后新出现的文件（新起的调用、续改轮 events.r<n>.jsonl、新日志）自动跟上，不用重开标签。
同名日志被重建或截断（文件身份变了、变短了、开头内容变了）时从头读；仍建议每轮实测用新的日志名。

  python3 -I <规则根>/templates/codex_live_watch.py --codex <输出根> --live <日志目录>

只做显示，不参与核验与采信；关掉它不影响运行。缺 jq 时只显示 --live 日志并提示。
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FILTER = os.path.join(HERE, "codex_live_view.jq")
DIM, RESET = b"\033[2m", b"\033[0m"
HEAD = 64   # 记下文件开头这么多字节，用来识别「同名文件被截断后又写长了」


def ident(path):
    st = os.stat(path)
    with open(path, "rb") as fh:
        return (st.st_dev, st.st_ino), st.st_size, fh.read(HEAD)


def last_break(data):
    """返回最后一个换行（日志另认回车）之后的位置；没有就是 0。"""
    return max(data.rfind(b"\n"), data.rfind(b"\r")) + 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--codex", action="append", default=[], help="codex_call.py 的 --out 输出根，可重复")
    ap.add_argument("--live", action="append", default=[], help="实测日志目录（*.log），可重复")
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--recent", type=float, default=600, help="启动时，最新事件文件在这么多秒内改过才从头显示")
    args = ap.parse_args()
    if not args.codex and not args.live:
        ap.error("至少给一个 --codex 或 --live")

    out = sys.stdout.buffer
    have_jq = bool(shutil.which("jq"))
    events = [os.path.join(os.path.abspath(d), *lv, "events*.jsonl") for d in args.codex for lv in (["*"], ["*", "*"])]
    logs = [os.path.join(os.path.abspath(d), "*.log") for d in args.live]
    for d in args.codex + args.live:
        os.makedirs(d, exist_ok=True)
    if events and not have_jq:
        out.write("\033[31m缺 jq：Codex 事件无法整理显示，只显示实测日志。\033[0m\n".encode()); out.flush()

    def listing():
        return [f for p in (events if have_jq else []) + logs for f in glob.glob(p)]

    state = {}   # 路径 -> [身份, 已读到的偏移, 开头字节]

    def start_at(path, data):
        """启动时跳过已有内容：停在最后一个完整行之后，写到一半的行等写完再完整显示。"""
        return last_break(data) if path.endswith(".log") else data.rfind(b"\n") + 1

    now = time.time()
    files = listing()
    jsonl = [f for f in files if f.endswith(".jsonl")]
    newest = max(jsonl, key=os.path.getmtime, default=None)
    if newest and now - os.path.getmtime(newest) > args.recent:
        newest = None
    for f in files:
        try:
            key, _, head = ident(f)
            with open(f, "rb") as fh:
                data = fh.read()
        except OSError:
            continue
        state[f] = [key, 0 if f == newest else start_at(f, data), head]

    current, dangling_cr = None, False   # dangling_cr：上一段输出以裸回车结尾（光标在行首）
    out.write("常驻视图已开：Codex 进展和实测日志都显示在这里，往下滚动追加。\n".encode()); out.flush()
    while True:
        for f in sorted(listing(), key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0):
            try:
                key, size, head = ident(f)
            except OSError:
                continue
            old = state.get(f)
            pos = 0
            if old is not None:
                okey, pos, ohead = old
                n = min(len(ohead), len(head))
                if key != okey or size < pos or head[:n] != ohead[:n]:
                    pos = 0     # 文件被重建或截断：从头读
            if size == pos:
                state[f] = [key, pos, head]
                continue
            with open(f, "rb") as fh:
                fh.seek(pos)
                data = fh.read()
            cut = last_break(data) if f.endswith(".log") else data.rfind(b"\n") + 1
            chunk = data[:cut]
            state[f] = [key, pos + cut, head]
            if not chunk:
                continue        # 半行：等写完再读
            if f.endswith(".jsonl"):
                r = subprocess.run(["jq", "-R", "-r", "-f", FILTER], input=chunk, stdout=subprocess.PIPE)
                chunk = r.stdout
                if not chunk:
                    continue
            if f != current:
                if dangling_cr:
                    out.write(b"\n")      # 先换行，别让标题盖掉上一份日志的进度行
                current = f
                tag = "/".join(f.split(os.sep)[-2:]).encode()
                out.write(DIM + b"\xe2\x94\x80\xe2\x94\x80 " + tag + RESET + b"\n")
            out.write(chunk)
            out.flush()
            dangling_cr = chunk.endswith(b"\r")
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
