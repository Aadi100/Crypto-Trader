"""Tiny web dashboard (standard library only): positions, trades with reasons, kill switch.

Binds to 127.0.0.1 by default. If DASHBOARD_PASSWORD is set, the page asks for it
(HTTP Basic auth, any user name). Never expose it to the internet without a password.
"""
import base64
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .journal import Journal

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>Trading agent</title>
<style>
:root{
 --bg:#f6f7f9;--surface:#ffffff;--surface-2:#f1f3f6;--border:#e3e6eb;--text:#0f1419;--text-2:#5b6573;--text-3:#8a93a0;
 --accent:#2f5bea;--pos:#0f8a5f;--neg:#d23f3f;--warn:#b7791f;--pos-bg:#e7f6ef;--neg-bg:#fdecec;--warn-bg:#fdf4e3;--accent-bg:#eaf0fe;
 --radius:12px;--radius-sm:8px;--shadow:0 1px 2px rgba(16,24,40,.04),0 1px 3px rgba(16,24,40,.06);
 --font:ui-sans-serif,-apple-system,"Segoe UI",Inter,Roboto,"Helvetica Neue",Arial,sans-serif;
 --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){:root{
 --bg:#0c0f14;--surface:#141922;--surface-2:#1b212c;--border:#262e3b;--text:#e8ecf2;--text-2:#9aa5b5;--text-3:#6b7686;
 --accent:#7096ff;--pos:#3ccf8e;--neg:#ff6b6b;--warn:#e7b04b;--pos-bg:#11291f;--neg-bg:#2e1517;--warn-bg:#2c2312;--accent-bg:#18223d;
 --shadow:none}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 var(--font);font-feature-settings:"tnum" 1}
.wrap{max-width:1180px;margin:0 auto;padding:20px 16px calc(96px + env(safe-area-inset-bottom))}
header{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:20px}
.brand{font-weight:650;font-size:17px;letter-spacing:-.01em;margin-right:auto}
.brand small{display:block;font-weight:400;font-size:12px;color:var(--text-3)}
.pill{display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 10px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--border);background:var(--surface);color:var(--text-2)}
.pill i{width:7px;height:7px;border-radius:50%;background:currentColor}
.pill.pos{color:var(--pos);background:var(--pos-bg);border-color:transparent}.pill.neg{color:var(--neg);background:var(--neg-bg);border-color:transparent}
.pill.warn{color:var(--warn);background:var(--warn-bg);border-color:transparent}
.grid{display:grid;gap:12px}.kpis{grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-bottom:12px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow)}
.kpi{padding:14px 16px}.kpi .l{font-size:12px;color:var(--text-2)}.kpi .v{font-size:22px;font-weight:650;letter-spacing:-.02em;margin-top:2px}
.kpi .s{font-size:12px;color:var(--text-3);margin-top:2px}
.pos{color:var(--pos)}.neg{color:var(--neg)}
.two{grid-template-columns:minmax(0,2fr) minmax(0,1fr);margin-bottom:12px}
@media (max-width:860px){.two{grid-template-columns:1fr}}
.panel{padding:16px}.panel h2{font-size:13px;font-weight:600;margin:0 0 12px;color:var(--text-2);text-transform:none;display:flex;align-items:center;gap:8px}
.panel h2 .count{font-weight:500;color:var(--text-3)}
.chart{position:relative;height:220px}.chart svg{width:100%;height:100%;display:block;overflow:visible}
.tip{position:absolute;pointer-events:none;background:var(--text);color:var(--bg);font-size:12px;padding:6px 8px;border-radius:6px;white-space:nowrap;transform:translate(-50%,-120%);opacity:0;transition:opacity .1s}
.empty{color:var(--text-3);font-size:13px;padding:18px 0;text-align:center}
.decision .act{font-weight:650;text-transform:capitalize}.decision p{margin:6px 0 0;color:var(--text-2);font-size:13px}
.news{margin-top:14px;padding-top:14px;border-top:1px solid var(--border)}
.tbl{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 -16px;padding:0 16px}
table{width:100%;border-collapse:collapse;font-size:13px}th{font-weight:500;color:var(--text-3);text-align:left;font-size:12px;padding:8px 10px;border-bottom:1px solid var(--border);white-space:nowrap}
td{padding:10px;border-bottom:1px solid var(--border);vertical-align:top;white-space:nowrap}tr:last-child td{border-bottom:0}
td.num,th.num{text-align:right;font-family:var(--mono);font-size:12.5px}td.reason{white-space:normal;min-width:260px;color:var(--text-2)}
.side{display:inline-block;font-size:11px;font-weight:650;padding:2px 7px;border-radius:5px;text-transform:uppercase;letter-spacing:.03em}
.side.buy{background:var(--accent-bg);color:var(--accent)}.side.sell{background:var(--surface-2);color:var(--text-2)}
.tabs{display:flex;gap:4px;background:var(--surface-2);padding:3px;border-radius:9px;margin-left:auto}
.tabs button{border:0;background:transparent;color:var(--text-2);font:inherit;font-size:12px;font-weight:600;padding:5px 10px;border-radius:7px;cursor:pointer}
.tabs button[aria-selected=true]{background:var(--surface);color:var(--text);box-shadow:var(--shadow)}
input.search{font:inherit;font-size:13px;height:30px;padding:0 10px;border-radius:8px;border:1px solid var(--border);background:var(--surface);color:var(--text);width:150px}
.bar{position:fixed;left:0;right:0;bottom:0;background:color-mix(in srgb,var(--surface) 92%,transparent);backdrop-filter:blur(10px);border-top:1px solid var(--border);padding:12px 16px calc(12px + env(safe-area-inset-bottom))}
.bar .in{max-width:1180px;margin:0 auto;display:flex;gap:10px;align-items:center}
.bar .note{font-size:12px;color:var(--text-3);margin-right:auto}
.btn{font:inherit;font-weight:600;font-size:14px;height:40px;padding:0 16px;border-radius:10px;border:1px solid var(--border);background:var(--surface);color:var(--text);cursor:pointer}
.btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.btn.danger{background:var(--neg);border-color:var(--neg);color:#fff}.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
@media (max-width:560px){.bar .note{display:none}.bar .btn{flex:1;padding:0 8px;font-size:13px}.kpi .v{font-size:19px}}
dialog{border:1px solid var(--border);border-radius:14px;padding:0;background:var(--surface);color:var(--text);max-width:380px;width:calc(100% - 32px);box-shadow:0 20px 50px rgba(0,0,0,.25)}
dialog::backdrop{background:rgba(10,14,20,.45)}dialog .b{padding:20px}dialog h3{margin:0 0 6px;font-size:16px}dialog p{margin:0;color:var(--text-2);font-size:13px}
dialog .f{display:flex;gap:8px;justify-content:flex-end;padding:12px 20px 16px}
.err{margin-top:10px;font-size:12px;color:var(--neg)}
</style></head><body>
<div class="wrap">
<header>
 <div class="brand">Trading agent<small id="updated">Connecting…</small></div>
 <span class="pill" id="mode"><i></i>Paper</span>
 <span class="pill" id="status"><i></i>Waiting</span>
</header>

<section class="grid kpis" id="kpis" aria-label="Summary"></section>

<section class="grid two">
 <div class="card panel"><h2>Account value</h2><div class="chart" id="chart"><div class="tip" id="tip"></div></div></div>
 <div class="card panel decision" id="decision"><h2>Latest decision</h2><div class="empty">No decision yet</div></div>
</section>

<section class="card panel" style="margin-bottom:12px" id="wlPanel" hidden><h2>Today's watchlist <span class="count" id="wlCount"></span></h2><div class="tbl" id="watchlist"></div></section>

<section class="card panel" style="margin-bottom:12px"><h2>Open positions <span class="count" id="posCount"></span></h2><div class="tbl" id="positions"></div></section>

<section class="card panel" style="margin-bottom:12px">
 <h2>Activity <span class="count" id="actCount"></span>
  <input class="search" id="q" type="search" placeholder="Filter by coin" aria-label="Filter by coin" style="margin-left:auto">
  <div class="tabs" role="tablist"><button role="tab" aria-selected="true" data-t="trades">Trades</button><button role="tab" aria-selected="false" data-t="blocked">Blocked</button></div>
 </h2>
 <div class="tbl" id="activity"></div>
</section>
</div>

<div class="bar"><div class="in">
 <span class="note">Controls act on the next check, within a minute.</span>
 <button class="btn" data-a="resume">Resume</button>
 <button class="btn" data-a="close_all">Close all</button>
 <button class="btn danger" data-a="kill">Kill switch</button>
</div></div>

<dialog id="dlg"><form method="dialog"><div class="b"><h3 id="dlgT"></h3><p id="dlgP"></p></div>
<div class="f"><button class="btn" value="cancel">Cancel</button><button class="btn" id="dlgOk" value="ok"></button></div></form></dialog>

<script>
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const money=(x,d=2)=>x==null||isNaN(x)?'–':Number(x).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
const px=x=>x==null||isNaN(x)?'–':Number(x).toPrecision(6).replace(/\.?0+$/,'');
const signed=(x,d=2)=>(x>0?'+':'')+money(x,d);
const cls=x=>x>0?'pos':x<0?'neg':'';
const when=t=>{if(!t)return'–';const d=new Date(String(t).replace(' ','T'));return isNaN(d)?esc(t).slice(0,16):d.toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})};
let tab='trades',cache={trades:[],blocked:[]};
const ACTIONS={kill:['Stop all trading?','No new trades will open until you press Resume. Open positions keep their stop-losses.','Stop trading','danger'],
 close_all:['Sell every open position?','Each position is sold at the current market price.','Sell all','danger'],
 resume:['Resume trading?','The agent starts looking for new trades again, inside all risk limits.','Resume','primary']};
async function j(u,o){const r=await fetch(u,Object.assign({cache:'no-store'},o));if(!r.ok)throw new Error(r.status);return r.json()}
document.querySelectorAll('.bar .btn').forEach(b=>b.onclick=()=>{const a=ACTIONS[b.dataset.a],d=$('#dlg');
 $('#dlgT').textContent=a[0];$('#dlgP').textContent=a[1];const ok=$('#dlgOk');ok.textContent=a[2];ok.className='btn '+a[3];
 d.returnValue='';d.showModal();d.onclose=async()=>{if(d.returnValue==='ok'){await j('/api/'+b.dataset.a,{method:'POST'});load()}}});
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{tab=b.dataset.t;document.querySelectorAll('.tabs button').forEach(x=>x.setAttribute('aria-selected',x===b));renderActivity()});
$('#q').oninput=renderActivity;
function kpi(l,v,s='',c=''){return `<div class="card kpi"><div class="l">${l}</div><div class="v ${c}">${v}</div><div class="s">${s}</div></div>`}
function pill(el,text,kind){el.className='pill '+kind;el.innerHTML='<i></i>'+esc(text)}
function renderActivity(){const q=$('#q').value.trim().toLowerCase();const rows=cache[tab].filter(r=>!q||String(r.symbol||'').toLowerCase().includes(q));
 $('#actCount').textContent=rows.length?`· ${rows.length}`:'';
 if(!rows.length){$('#activity').innerHTML=`<div class="empty">${tab==='trades'?'No trades yet':'Nothing blocked'}</div>`;return}
 $('#activity').innerHTML=tab==='trades'?
 `<table><thead><tr><th>Time</th><th>Coin</th><th>Side</th><th class="num">Amount</th><th class="num">Price</th><th class="num">Fee</th><th class="num">Profit/loss</th><th>Strategy</th><th>Why</th></tr></thead><tbody>`+
 rows.map(r=>`<tr><td>${when(r.ts)}</td><td>${esc(r.symbol)}</td><td><span class="side ${r.side}">${esc(r.side)}</span></td><td class="num">${px(r.qty)}</td><td class="num">${px(r.price)}</td><td class="num">${money(r.fee)}</td><td class="num ${r.side==='sell'?cls(r.pnl):''}">${r.side==='sell'?signed(r.pnl):''}</td><td>${esc(r.strategy)}</td><td class="reason">${esc(r.reason)}</td></tr>`).join('')+'</tbody></table>'
 :`<table><thead><tr><th>Time</th><th>Coin</th><th>Why the risk guard refused</th></tr></thead><tbody>`+rows.map(r=>`<tr><td>${when(r.ts)}</td><td>${esc(r.symbol)}</td><td class="reason">${esc(r.reason)}</td></tr>`).join('')+'</tbody></table>'}
function chart(points){const el=$('#chart'),tip=$('#tip');el.querySelector('svg')?.remove();
 if(points.length<2){if(!el.querySelector('.empty'))el.insertAdjacentHTML('beforeend','<div class="empty">The chart fills in as the agent runs</div>');return}
 el.querySelector('.empty')?.remove();
 const W=el.clientWidth,H=el.clientHeight,pl=8,pr=58,pt=8,pb=22,v=points.map(p=>p.equity),mn=Math.min(...v),mx=Math.max(...v),sp=(mx-mn)||1;
 const X=i=>pl+i/(v.length-1)*(W-pl-pr),Y=y=>pt+(1-(y-mn)/sp)*(H-pt-pb);
 const ticks=[mn,mn+sp/2,mx];const up=v[v.length-1]>=v[0];const col=getComputedStyle(document.documentElement).getPropertyValue(up?'--pos':'--neg');
 let d='';v.forEach((y,i)=>d+=(i?'L':'M')+X(i).toFixed(1)+' '+Y(y).toFixed(1));
 const s=new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Account value over time">
 ${ticks.map(t=>`<line x1="${pl}" x2="${W-pr}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--border)"/><text x="${W-pr+8}" y="${Y(t)+4}" font-size="11" fill="var(--text-3)">${money(t,0)}</text>`).join('')}
 <text x="${pl}" y="${H-4}" font-size="11" fill="var(--text-3)">${when(points[0].ts)}</text><text x="${W-pr}" y="${H-4}" font-size="11" fill="var(--text-3)" text-anchor="end">${when(points[points.length-1].ts)}</text>
 <path d="${d}" fill="none" stroke="${col}" stroke-width="1.75" stroke-linejoin="round"/><circle id="dot" r="3.5" fill="${col}" opacity="0"/></svg>`,'image/svg+xml').documentElement;
 el.prepend(document.importNode(s,true));const svg=el.querySelector('svg'),dot=svg.querySelector('#dot');
 svg.onpointermove=e=>{const r=svg.getBoundingClientRect(),i=Math.max(0,Math.min(v.length-1,Math.round((e.clientX-r.left-pl)/(W-pl-pr)*(v.length-1))));
  dot.setAttribute('cx',X(i));dot.setAttribute('cy',Y(v[i]));dot.setAttribute('opacity',1);tip.style.left=X(i)+'px';tip.style.top=Y(v[i])+'px';tip.style.opacity=1;tip.textContent=`${money(v[i])} · ${when(points[i].ts)}`};
 svg.onpointerleave=()=>{dot.setAttribute('opacity',0);tip.style.opacity=0}}
async function load(){try{
 const s=await j('/api/state'),st=s.state||{},ctl=s.control||{},ccy=st.account_currency||'USDT';
 const live=st.mode==='live';pill($('#mode'),live?'Live money':'Paper money',live?'neg':'pos');
 const status=ctl.kill?'Stop requested':st.status||'Waiting for first candle';
 pill($('#status'),status.charAt(0).toUpperCase()+status.slice(1),/stop|kill/.test(status)?'neg':/paus/.test(status)?'warn':st.status?'pos':'');
 $('#updated').textContent=st.ts?`Last candle ${when(st.ts)}`:'Waiting for the agent';
 const pnl=(st.equity||0)-(st.start_equity||0),day=(st.equity||0)-(st.day_start_equity||0),dd=st.peak?100*(1-st.equity/st.peak):0;
 const pos=st.positions||(st.position?[Object.assign({symbol:st.symbol,price:st.price,quote:'',value:st.position.qty*st.price},st.position)]:[]);
 const exp=st.exposure_pct??(st.equity?100*(st.equity-st.cash)/st.equity:0);
 $('#kpis').innerHTML=kpi('Account value',money(st.equity),ccy)+kpi('Total profit/loss',signed(pnl),st.start_equity?signed(100*pnl/st.start_equity,1)+'% since start':'',cls(pnl))+
  kpi('Today',signed(day),'since 00:00 UTC',cls(day))+kpi('Drop from peak',money(dd,1)+'%','stops at 15%',dd>10?'neg':'')+
  kpi('In coins',money(exp,0)+'%',`${pos.length} position${pos.length===1?'':'s'}`)+
  Object.entries(st.display||{}).map(([c,v])=>kpi('Value in '+esc(c),money(v,0),'your rate')).join('');
 $('#posCount').textContent=pos.length?`· ${pos.length}`:'';
 $('#positions').innerHTML=pos.length?`<table><thead><tr><th>Coin</th><th class="num">Amount</th><th class="num">Bought at</th><th class="num">Now</th><th class="num">Stop-loss</th><th class="num">Value (${ccy})</th><th class="num">Change</th><th>Strategy</th></tr></thead><tbody>`+
  pos.map(p=>{const ch=p.entry?100*(p.price/p.entry-1):0;return `<tr><td>${esc(p.symbol)}</td><td class="num">${px(p.qty)}</td><td class="num">${px(p.entry)}</td><td class="num">${px(p.price)}</td><td class="num">${px(p.stop)}</td><td class="num">${money(p.value)}</td><td class="num ${cls(ch)}">${signed(ch,1)}%</td><td>${esc(p.strategy)}</td></tr>`}).join('')+'</tbody></table>'
  :'<div class="empty">No open positions. The agent is holding cash.</div>';
 const wl=st.watchlist||[];$('#wlPanel').hidden=!wl.length;
 $('#wlCount').textContent=wl.length?`· ${wl.filter(x=>x.picked).length} picked of ${wl.length}`:'';
 $('#watchlist').innerHTML=wl.length?`<table><thead><tr><th>Coin</th><th class="num">Recent result</th><th class="num">Trend score</th><th>Today</th></tr></thead><tbody>`+
  wl.map(x=>`<tr><td>${esc(x.coin)}</td><td class="num ${cls(x.edge_pct)}">${signed(x.edge_pct,1)}%</td><td class="num ${cls(x.trend)}">${money(x.trend,2)}</td><td>${x.picked?'<span class="side buy">May buy</span>':'<span class="side sell">Skip</span>'}</td></tr>`).join('')+'</tbody></table>':'';
 let d=st.last_decision;if(st.decisions){const e=Object.entries(st.decisions);const a=e.find(([,v])=>v.action!=='hold')||e[0];if(a)d={action:a[1].action,coin:a[0],reason:a[1].reason}}
 const n=st.news||{};
 $('#decision').innerHTML='<h2>Latest decision</h2>'+(d?`<div class="act">${esc(d.action)}${d.coin?' · '+esc(d.coin):''}</div><p>${esc(d.reason)}</p>`:'<div class="empty">No decision yet</div>')+
  `<div class="news"><h2>News reading</h2><span class="pill ${n.risk==='high'?'neg':n.risk==='medium'?'warn':''}"><i></i>${esc(n.mood||'neutral')} · ${esc(n.risk||'low')} risk</span><p>${esc(n.summary||'No headlines read yet')}</p></div>`+
  (s.last_error?`<div class="err">Last error: ${esc(s.last_error)}</div>`:'');
 [cache.trades,cache.blocked]=await Promise.all([j('/api/trades'),j('/api/blocked')]);renderActivity();
 chart(await j('/api/equity'));
}catch(e){$('#updated').textContent='Cannot reach the agent ('+e.message+')'}}
load();setInterval(load,5000);addEventListener('resize',()=>j('/api/equity').then(chart));
</script></body></html>
"""


def make_handler(journal: Journal, password: str = ""):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _auth(self):
            if not password:
                return True
            hdr = self.headers.get("Authorization", "")
            if hdr.startswith("Basic "):
                try:
                    _, pw = base64.b64decode(hdr[6:]).decode().split(":", 1)
                    if pw == password:
                        return True
                except Exception:
                    pass
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="crypto-agent"')
            self.end_headers()
            return False

        def _send(self, code, body, ctype="application/json"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self._auth():
                return
            p = self.path.split("?")[0]
            if p == "/":
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if p == "/api/state":
                return self._send(200, json.dumps({"state": journal.get("state", {}),
                                                   "control": journal.get("control", {}),
                                                   "last_error": journal.get("last_error")}))
            if p == "/api/trades":
                return self._send(200, json.dumps(journal.trades()))
            if p == "/api/blocked":
                return self._send(200, json.dumps(journal.blocked()))
            if p == "/api/equity":
                return self._send(200, json.dumps(journal.equity_curve()))
            self._send(404, '{"error":"not found"}')

        def do_POST(self):
            if not self._auth():
                return
            p = self.path.split("?")[0]
            ctl = journal.get("control", {}) or {}
            if p == "/api/kill":
                ctl["kill"] = True
            elif p == "/api/close_all":
                ctl["close_all"] = True
            elif p == "/api/resume":
                ctl["resume"] = True
                ctl["kill"] = False
            else:
                return self._send(404, '{"error":"not found"}')
            journal.set("control", ctl)
            self._send(200, json.dumps({"ok": True, "control": ctl}))
    return H


def serve(config, journal=None):
    journal = journal or Journal(config["db_path"])
    d = config["dashboard"]
    pw = os.environ.get(d.get("password_env", "DASHBOARD_PASSWORD"), "")
    srv = ThreadingHTTPServer((d["host"], d["port"]), make_handler(journal, pw))
    print(f"[dashboard] http://{d['host']}:{d['port']}  password {'on' if pw else 'OFF'}")
    srv.serve_forever()
