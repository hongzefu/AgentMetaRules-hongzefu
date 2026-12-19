#!/usr/bin/env python3
"""终端墙：把 tmux 会话的当前屏幕只读地拼成一个网页。只读 capture-pane，不向会话发任何按键。
用法：python3 -I wall.py <端口> <口令文件>   →  http://<主机>:<端口>/<口令>/"""
import html, json, re, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = int(sys.argv[1])
TOKEN = open(sys.argv[2]).read().strip()  # 口令从文件读，不出现在进程参数里

def tmux(*a):
    r = subprocess.run(["tmux", *a], capture_output=True, text=True, timeout=10)
    return r.stdout if r.returncode == 0 else ""

def sessions(pat, hours):
    out = []
    now = time.time()
    for line in tmux("list-sessions", "-F", "#{session_created}\t#{session_activity}\t#{session_name}").splitlines():
        ts, act, name = line.split("\t", 2)
        if re.search(pat, name) and now - int(act or 0) <= hours * 3600:
            out.append((int(ts or 0), name))
    return [n for _, n in sorted(out, reverse=True)]

PAGE = r"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>终端墙</title><style>
body{margin:0;background:#f3f4f6;color:#1b1f24;font:14px system-ui,sans-serif}
header{display:flex;gap:10px;align-items:center;padding:8px 12px;border-bottom:1px solid #d5d9df;flex-wrap:wrap;background:#fff}
input{background:#fff;color:inherit;border:1px solid #c9ced6;border-radius:6px;padding:4px 8px;font:inherit}
#g{display:grid;grid-template-columns:repeat(auto-fit,minmax(620px,1fr));gap:10px;padding:10px}
.t{border:1px solid #d5d9df;border-radius:8px;overflow:hidden;background:#fff}
.t h2{margin:0;padding:6px 10px;font-size:13px;font-weight:600;background:#eef0f3;border-bottom:1px solid #d5d9df}
pre{margin:0;padding:8px 10px;font:12.5px/1.4 ui-monospace,"SF Mono",Menlo,Consolas,monospace;white-space:pre;overflow:auto;height:70vh;background:#fff;color:#1b1f24}
.many pre{height:44vh}
small{color:#6a7280}
</style></head><body><header><b>终端墙</b><label>只看名字含 <input id="f" value="__PAT__" size="18"></label>
<label>最近 <input id="h" value="__HRS__" size="3"> 小时内有动静的</label><small id="s"></small><small>只读，每 2 秒刷新；这里不能输入</small></header>
<div id="g"></div><script>
const g=document.getElementById('g'),f=document.getElementById('f'),hh=document.getElementById('h'),s=document.getElementById('s');
const P=['#1b1f24','#c0271d','#1a7f37','#8a6100','#0b5cc5','#8250df','#0f7b86','#57606a','#4b535d','#d1392e','#2da44e','#b07800','#218bff','#a475f9','#1a9aa6','#24292f'];
const FG='#1b1f24',BG='#ffffff';
function c256(n){if(n<16)return P[n];if(n>231){const v=8+(n-232)*10;return rgb(v,v,v)}n-=16;const q=x=>x?55+x*40:0;return rgb(q(Math.floor(n/36)),q(Math.floor(n/6)%6),q(n%6))}
function rgb(r,g,b){return 'rgb('+r+','+g+','+b+')'}
function dark(c){const m=/rgb\((\d+),(\d+),(\d+)\)/.exec(c);if(!m)return c;const [r,g,b]=[+m[1],+m[2],+m[3]];const l=(0.2126*r+0.7152*g+0.0722*b)/255;if(l<0.6)return c;const k=0.6/l*0.75;return rgb(Math.round(r*k),Math.round(g*k),Math.round(b*k))}
function sgr(st,codes){for(let i=0;i<codes.length;i++){const c=codes[i];
 if(c===0){for(const k in st)delete st[k]}else if(c===1)st.b=1;else if(c===2)st.d=1;else if(c===3)st.i=1;else if(c===4)st.u=1;else if(c===7)st.r=1;
 else if(c===22){delete st.b;delete st.d}else if(c===23)delete st.i;else if(c===24)delete st.u;else if(c===27)delete st.r;
 else if(c>=30&&c<=37)st.fg=P[c-30];else if(c>=90&&c<=97)st.fg=P[c-82];else if(c===39)delete st.fg;
 else if(c>=40&&c<=47)st.bg=c256(c-40===7?255:c-40);else if(c>=100&&c<=107)st.bg=c256(c-92);else if(c===49)delete st.bg;
 else if(c===38||c===48){let col;if(codes[i+1]===5){col=c256(codes[i+2]||0);i+=2}else if(codes[i+1]===2){col=rgb(codes[i+2]||0,codes[i+3]||0,codes[i+4]||0);i+=4}
  if(col){if(c===38)st.fg=dark(col);else st.bg=col}}}}
function paint(pre,raw){pre.textContent='';const st={};const re=/\x1b\[([0-9;]*)m|\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[()][A-Z0-9]/g;let last=0,m;
 const put=t=>{if(!t)return;let fg=st.fg||FG,bg=st.bg||'';if(st.r){const x=fg;fg=bg||BG;bg=x}
  if(!st.fg&&!st.bg&&!st.b&&!st.d&&!st.i&&!st.u&&!st.r){pre.appendChild(document.createTextNode(t));return}
  const sp=document.createElement('span');sp.textContent=t;sp.style.color=fg;if(bg)sp.style.background=bg;if(st.b)sp.style.fontWeight='600';if(st.d)sp.style.opacity='.6';if(st.i)sp.style.fontStyle='italic';if(st.u)sp.style.textDecoration='underline';pre.appendChild(sp)};
 while((m=re.exec(raw))){put(raw.slice(last,m.index));last=re.lastIndex;if(m[1]!==undefined)sgr(st,(m[1]||'0').split(';').map(x=>+x||0))}
 put(raw.slice(last))}
async function tick(){try{const r=await fetch('api?pat='+encodeURIComponent(f.value)+'&hours='+encodeURIComponent(hh.value));const d=await r.json();
 const seen=new Set();for(const x of d){seen.add(x.name);let t=document.getElementById('t-'+x.name);
  if(!t){t=document.createElement('div');t.className='t';t.id='t-'+x.name;const h=document.createElement('h2');h.textContent=x.name;const p=document.createElement('pre');t.append(h,p);g.appendChild(t)}
  const p=t.lastChild,bottom=p.scrollTop+p.clientHeight>=p.scrollHeight-20;if(p.dataset.raw!==x.text){p.dataset.raw=x.text;paint(p,x.text);if(bottom)p.scrollTop=p.scrollHeight}}
 for(const t of [...g.children])if(!seen.has(t.id.slice(2)))t.remove();
 g.className=d.length>2?'many':'';
 s.textContent=d.length+' 个会话 · '+new Date().toLocaleTimeString()}catch(e){s.textContent='连不上：'+e}}
tick();setInterval(tick,2000);f.onchange=hh.onchange=tick;
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = urlparse(self.path); parts = u.path.strip("/").split("/")
        if not parts or parts[0] != TOKEN:
            self.send_response(404); self.end_headers(); return
        if parts[1:] == ["api"]:
            q = parse_qs(u.query); pat = q.get("pat", ["cc-"])[0]
            try: hours = max(0.1, min(720.0, float(q.get("hours", ["6"])[0])))
            except ValueError: hours = 6.0
            try: names = sessions(pat, hours)[:24]
            except re.error: names = []
            body = json.dumps([{"name": x, "text": tmux("capture-pane", "-p", "-e", "-J", "-t", x + ":").rstrip("\n")} for x in names]).encode()
            ctype = "application/json"
        else:
            if not u.path.endswith("/"):
                self.send_response(302); self.send_header("Location", u.path + "/"); self.end_headers(); return
            body = PAGE.replace("__PAT__", html.escape(parse_qs(u.query).get("pat", ["cc-"])[0])).replace("__HRS__", "6").encode(); ctype = "text/html; charset=utf-8"
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
