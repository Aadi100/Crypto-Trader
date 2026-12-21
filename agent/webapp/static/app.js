'use strict';
/* Crypto Trader web app. No framework: small helpers, one render function per page,
   live data from Server-Sent Events. All text from the server is escaped before display. */

const CSRF = document.querySelector('meta[name=csrf]').content;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = (v, d = 2) => (v == null || isNaN(v)) ? '–' : Number(v).toLocaleString(undefined, {minimumFractionDigits: d, maximumFractionDigits: d});
const signed = (v, d = 2) => (v == null || isNaN(v)) ? '–' : (v > 0 ? '+' : '') + num(v, d);
const cls = v => v > 0 ? 'pos' : v < 0 ? 'neg' : '';
const price = v => v == null ? '–' : num(v, v >= 100 ? 2 : v >= 1 ? 4 : 8);
const safeUrl = u => /^https?:\/\//i.test(u || '') ? u : null;
const ago = ts => {
  if (!ts) return '';
  const t = Date.parse(String(ts).replace(' ', 'T') + (String(ts).includes('Z') || String(ts).includes('+') ? '' : 'Z'));
  if (isNaN(t)) return esc(ts);
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + 'm ago';
  if (s < 86400) return Math.floor(s / 3600) + 'h ago'; return Math.floor(s / 86400) + 'd ago';
};

const ICONS = {
  overview: '<path d="M3 13h8V3H3zM13 21h8V11h-8zM3 21h8v-6H3zM13 3v6h8V3z"/>',
  markets: '<path d="M3 17l6-6 4 4 8-8"/><path d="M14 7h7v7"/>',
  trades: '<path d="M7 7h13l-3-3M17 17H4l3 3"/>',
  backtest: '<path d="M4 19V5M4 19h16"/><path d="M8 15l3-4 3 2 5-6"/>',
  exchanges: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  accounts: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M7 15h3"/>',
  news: '<path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  play: '<path d="M7 5l12 7-12 7z"/>', stop: '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>', plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
};
const icon = (n, extra = '') => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true" ${extra}>${ICONS[n] || ''}</svg>`;

const PAGES = [
  ['overview', 'Overview'], ['markets', 'Markets'], ['trades', 'Trades'], ['backtest', 'Backtest lab'],
  ['news', 'News & signals'], ['exchanges', 'Exchanges'], ['accounts', 'Accounts'], ['settings', 'Settings'],
];

/* ---------- API ---------- */
async function api(path, opts = {}) {
  const init = {method: opts.method || 'GET', headers: {}};
  if (init.method !== 'GET') {
    init.headers['X-CSRF-Token'] = CSRF;
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(opts.body || {});
  }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch (_) { data = null; }
  if (!r.ok) throw new Error((data && data.error) || `HTTP ${r.status}`);
  return data;
}
const post = (p, body) => api(p, {method: 'POST', body});
const del = p => api(p, {method: 'DELETE'});

async function waitJob(job, onProgress) {
  while (true) {
    const j = await api('/api/jobs/' + job.id);
    if (onProgress) onProgress(j);
    if (j.status !== 'running') return j;
    await new Promise(r => setTimeout(r, 900));
  }
}

function toast(msg, err = false) {
  const t = document.createElement('div');
  t.className = 'toast' + (err ? ' err' : '');
  t.textContent = msg;
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), err ? 6000 : 3500);
}

function confirmBox({title, text, ok = 'Confirm', danger = false}) {
  return new Promise(res => {
    const d = $('#dlg');
    $('#dlgForm').innerHTML = `<div class="b"><h3>${esc(title)}</h3><p>${esc(text)}</p></div>
      <div class="f"><button class="btn" value="no">Cancel</button>
      <button class="btn ${danger ? 'danger' : 'primary'}" value="yes">${esc(ok)}</button></div>`;
    d.onclose = () => res(d.returnValue === 'yes');
    d.returnValue = '';
    d.showModal();
  });
}

function coinBadge(sym) {
  const base = String(sym || '').split(':').pop().split('/')[0];
  let h = 0; for (const c of base) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `<span class="coin"><span class="dot" style="background:hsl(${h} 55% 48%)">${esc(base.slice(0, 4))}</span>${esc(String(sym).split(':').pop())}</span>`;
}

/* ---------- chart ---------- */
function lineChart(el, series, {money: cur = ''} = {}) {
  const pts = series.filter(s => s.data.length > 1);
  if (!pts.length) { el.innerHTML = '<div class="empty"><b>No history yet</b>The chart fills in as the agent runs.</div>'; return; }
  const W = el.clientWidth || 600, H = el.clientHeight || 250, P = {l: 8, r: 64, t: 10, b: 22};
  const all = pts.flatMap(s => s.data.map(d => d[1]));
  let lo = Math.min(...all), hi = Math.max(...all); if (hi === lo) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * .08; lo -= pad; hi += pad;
  const n = Math.max(...pts.map(s => s.data.length));
  const x = i => P.l + (W - P.l - P.r) * (i / Math.max(1, n - 1));
  const y = v => P.t + (H - P.t - P.b) * (1 - (v - lo) / (hi - lo));
  const grid = [0, .25, .5, .75, 1].map(f => {
    const v = lo + (hi - lo) * f, yy = y(v);
    return `<line x1="${P.l}" x2="${W - P.r}" y1="${yy}" y2="${yy}" stroke="var(--border)" stroke-dasharray="${f ? '3 4' : ''}"/>
      <text x="${W - P.r + 8}" y="${yy + 4}" font-size="11" fill="var(--text-3)">${num(v, v > 1000 ? 0 : 2)}</text>`;
  }).join('');
  const paths = pts.map((s, si) => {
    const d = s.data.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join('');
    const area = si === 0 ? `<path d="${d}L${x(s.data.length - 1)},${H - P.b}L${x(0)},${H - P.b}Z" fill="url(#gfill)" opacity=".9"/>` : '';
    return area + `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${si ? 1.5 : 2}" ${si ? 'stroke-dasharray="4 4"' : ''} stroke-linejoin="round"/>`;
  }).join('');
  const first = pts[0].data;
  const labels = [0, Math.floor((first.length - 1) / 2), first.length - 1].map(i =>
    `<text x="${x(i)}" y="${H - 4}" font-size="11" fill="var(--text-3)" text-anchor="${i === 0 ? 'start' : i === first.length - 1 ? 'end' : 'middle'}">${esc(String(first[i][0]).slice(0, 10))}</text>`).join('');
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="gfill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${pts[0].color}" stop-opacity=".18"/><stop offset="1" stop-color="${pts[0].color}" stop-opacity="0"/></linearGradient></defs>
    ${grid}${paths}${labels}<line class="cross" y1="${P.t}" y2="${H - P.b}" stroke="var(--text-3)" opacity="0"/>
    <circle class="hdot" r="4" fill="${pts[0].color}" stroke="var(--surface)" stroke-width="2" opacity="0"/></svg><div class="tip"></div>`;
  const svg = $('svg', el), tip = $('.tip', el), cross = $('.cross', el), dot = $('.hdot', el);
  svg.addEventListener('mousemove', e => {
    const r = svg.getBoundingClientRect();
    const i = Math.max(0, Math.min(first.length - 1, Math.round((e.clientX - r.left - P.l) / (r.width - P.l - P.r) * (first.length - 1))));
    const xx = x(i);
    cross.setAttribute('x1', xx); cross.setAttribute('x2', xx); cross.setAttribute('opacity', '.4');
    dot.setAttribute('cx', xx); dot.setAttribute('cy', y(first[i][1])); dot.setAttribute('opacity', '1');
    tip.innerHTML = `<b>${esc(String(first[i][0]).slice(0, 16))}</b><br>` + pts.map(s => s.data[i] ? `${esc(s.name)}: ${num(s.data[i][1])} ${esc(cur)}` : '').filter(Boolean).join('<br>');
    tip.style.left = (xx / W * r.width) + 'px'; tip.style.top = (y(first[i][1]) / H * r.height) + 'px'; tip.style.opacity = 1;
  });
  svg.addEventListener('mouseleave', () => { tip.style.opacity = 0; cross.setAttribute('opacity', 0); dot.setAttribute('opacity', 0); });
}
const accent = () => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#2f5bea';
const muted = () => getComputedStyle(document.documentElement).getPropertyValue('--text-3').trim() || '#888';

/* ---------- live data ---------- */
const S = {ov: null, page: null, lastTrades: -1};

function connect() {
  let es;
  const start = () => {
    es = new EventSource('/api/stream');
    es.addEventListener('overview', e => { S.ov = JSON.parse(e.data); onOverview(); });
    es.onopen = () => setConn(true);
    es.onerror = () => { setConn(false); es.close(); setTimeout(start, 3000); };
  };
  start();
}
function setConn(ok) {
  const p = $('#conn'); p.className = 'pill ' + (ok ? 'pos live' : 'neg');
  p.innerHTML = `<i></i>${ok ? 'Live' : 'Reconnecting'}`;
}
function agentLabel(a) {
  if (!a) return ['Agent', ''];
  if (a.running) return ['Paper trading', 'pos live'];
  if (a.elsewhere) return ['Running in another window', 'acc live'];
  return ['Agent stopped', ''];
}
function onOverview() {
  const ov = S.ov;
  const [lbl, c] = agentLabel(ov.agent);
  const ap = $('#agentPill'); ap.className = 'pill ' + c; ap.innerHTML = `<i></i>${esc(lbl)}`;
  $('#lock').innerHTML = `<b>${icon('lock')}Real money ${ov.live.on ? 'ON' : 'locked'}</b>${ov.live.on ? 'All three live switches are on.' : 'Paper trading only. ' + esc(ov.live.reason) + '.'}`;
  if (S.page && S.page.live) S.page.live(ov);
}

/* ---------- pages ---------- */
const Pages = {};

Pages.overview = {
  render(v) {
    v.innerHTML = `
    <div class="card card-b" id="agentCard"></div>
    <section class="card mt"><div class="card-h"><h2 id="waitTitle">What the agent is waiting for</h2><span class="sub" id="waitSub"></span></div><div class="card-b" id="waiting"></div></section>
    <div class="grid kpis mt" id="kpis"></div>
    <div class="grid cols-2 mt">
      <section class="card"><div class="card-h"><h2>Equity</h2><span class="sub" id="eqSub"></span>
        <div class="r legend"><span><i style="background:var(--accent)"></i>Paper account</span></div></div>
        <div class="card-b"><div class="chart" id="eqChart"></div></div></section>
      <section class="card"><div class="card-h"><h2>Market mood</h2><span class="sub" id="moodSub"></span></div>
        <div class="card-b" id="mood"></div></section>
    </div>
    <div class="grid cols-2 mt">
      <section class="card"><div class="card-h"><h2>Open positions</h2><span class="sub" id="posCount"></span></div>
        <div class="card-b tbl" id="positions"></div></section>
      <section class="card"><div class="card-h"><h2>Today's watchlist</h2><span class="sub" id="wlCount"></span>
        <div class="r"><a href="#markets" class="ghost">All coins</a></div></div><div class="card-b tbl" id="watch"></div></section>
    </div>
    <section class="card mt"><div class="card-h"><h2>Recent activity</h2><div class="r"><a href="#trades" class="ghost">All trades</a></div></div>
      <div class="card-b tbl" id="recent"></div></section>`;
    this.loadSlow();
    if (S.ov) this.live(S.ov);
  },
  async loadSlow() {
    try {
      const [eq, tr] = await Promise.all([api('/api/equity'), api('/api/trades')]);
      if (S.page !== this) return;
      const cur = (S.ov && S.ov.currency) || '';
      lineChart($('#eqChart'), [{name: 'Equity', color: accent(), data: eq.map(r => [r.ts, r.equity])}], {money: cur});
      $('#eqSub').textContent = eq.length ? `${eq.length} points` : '';
      $('#recent').innerHTML = tradesTable(tr.slice(0, 8), true);
      S.lastTrades = S.ov ? S.ov.trade_count : -1;
    } catch (e) { toast(e.message, true); }
  },
  live(ov) {
    const st = ov.state || {}, a = ov.agent || {}, cur = st.account_currency || ov.currency;
    const ctl = ov.control || {};
    const statusTxt = {ok: 'Normal', daily_stop: 'Stopped for today (daily loss limit)', drawdown_stop: 'Stopped (drawdown limit): needs Resume', killed: 'Kill switch on'}[st.status] || (st.status || 'Waiting for first candle');
    $('#agentCard').innerHTML = `<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap">
      <div style="flex:1;min-width:240px">
        <div style="font-weight:650;font-size:15px">${a.running ? 'Paper trading is running' : a.elsewhere ? 'Paper trading is running in another window' : 'Paper trading is stopped'}</div>
        <div class="t2" style="font-size:13px;margin-top:2px">${a.running ? 'Started ' + esc(a.started_at) + ' · ' : ''}Exchanges: ${esc((ov.exchanges || []).join(', '))} · Risk guard: ${esc(statusTxt)}${a.heartbeat ? ' · Last check ' + ago(a.heartbeat.replace(' ', 'T') + 'Z') : ''}</div>
        ${ov.last_error ? `<div class="notice neg mt" style="margin-top:10px">Last error: ${esc(ov.last_error)}</div>` : ''}
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        ${a.running ? `<button class="btn" data-act="stop">${icon('stop')}Stop</button>` : a.elsewhere ? '' : `<button class="btn primary" data-act="start">${icon('play')}Start paper trading</button>`}
        ${(String(st.status || '').startsWith('stopped') || st.status === 'killed' || ctl.kill) ? `<button class="btn" data-act="resume">Resume</button>` : ''}
        <button class="btn" data-act="close_all">Close all</button>
        <button class="btn danger" data-act="kill">Kill switch</button>
      </div></div>`;
    $$('#agentCard [data-act]').forEach(b => b.onclick = () => agentAction(b.dataset.act));
    const eq = st.equity, start = st.start_equity, peak = st.peak;
    const pl = eq != null && start ? eq - start : null, plp = pl != null ? 100 * pl / start : null;
    const dd = peak ? 100 * (eq / peak - 1) : null, day = st.day_start_equity ? eq - st.day_start_equity : null;
    const disp = Object.entries(st.display || {}).map(([k, v]) => `${num(v, 0)} ${esc(k)}`).join(' · ');
    $('#kpis').innerHTML = [
      ['Equity', eq != null ? `${num(eq)} <small class="muted" style="font-size:13px">${esc(cur)}</small>` : '–', disp || 'Simulated money'],
      ['Profit / loss', `<span class="${cls(pl)}">${signed(pl)}</span>`, plp != null ? `${signed(plp)}% since start` : ''],
      ['Today', `<span class="${cls(day)}">${signed(day)}</span>`, 'since the day began (UTC)'],
      ['From peak', `<span class="${cls(dd)}">${dd != null ? signed(dd) + '%' : '–'}</span>`, 'stops at the drawdown limit'],
      ['In coins', st.exposure_pct != null ? num(st.exposure_pct, 1) + '%' : '–', `${(st.positions || []).length} open · cash ${num(st.cash)}`],
    ].map(([l, v, s]) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join('');
    const pos = st.positions || [];
    $('#posCount').textContent = pos.length ? pos.length + ' open' : '';
    $('#positions').innerHTML = pos.length ? `<table><thead><tr><th>Coin</th><th class="num">Entry</th><th class="num">Now</th><th class="num">Result</th><th class="num">Stop</th><th class="num">Value</th></tr></thead><tbody>` +
      pos.map(p => { const r = 100 * (p.price / p.entry - 1); return `<tr><td>${coinBadge(p.symbol)}<div class="muted" style="font-size:11.5px">${esc(p.strategy)}</div></td><td class="num">${price(p.entry)}</td><td class="num">${price(p.price)}</td><td class="num ${cls(r)}">${signed(r)}%</td><td class="num">${price(p.stop)}</td><td class="num">${num(p.value)}</td></tr>`; }).join('') + '</tbody></table>'
      : '<div class="empty"><b>No open positions</b>The agent holds cash until a coin passes every check.</div>';
    const wl = st.watchlist || [];
    $('#wlCount').textContent = wl.length ? `${wl.filter(x => x.picked).length} picked of ${wl.length}` : '';
    $('#watch').innerHTML = wl.length ? watchTable(wl.slice(0, 8)) : '<div class="empty"><b>No scan yet</b>The daily scan runs on the first candle of each day.</div>';
    $('#mood').innerHTML = moodBlock(st.news, ov.fear_greed, ov.coin_news);
    $('#waiting').innerHTML = waitingBlock(st, ov);
    $('#waitSub').textContent = st.timeframe ? `acts when each ${st.timeframe} candle closes` : '';
    $('#moodSub').textContent = st.news && st.news.source && st.news.source !== 'none' ? 'by ' + st.news.source : '';
    if (S.lastTrades !== -1 && ov.trade_count !== S.lastTrades) this.loadSlow();
  },
};

function moodBlock(news, fg, coins) {
  const n = news || {};
  const fgTxt = fg == null ? null : fg <= 24 ? 'Extreme fear' : fg <= 44 ? 'Fear' : fg <= 55 ? 'Neutral' : fg <= 75 ? 'Greed' : 'Extreme greed';
  const risky = (coins || []).filter(c => c.risk === 'high');
  return `<div class="gauge"><div class="num">${fg == null ? '–' : esc(fg)}</div><div style="flex:1">
      <div style="font-weight:600">${fgTxt ? esc(fgTxt) : 'Fear & Greed not read yet'}</div>
      <div class="meter" style="margin-top:6px"><span style="width:${fg || 0}%;background:${fg == null ? 'var(--surface-3)' : fg < 45 ? 'var(--neg)' : fg > 55 ? 'var(--pos)' : 'var(--warn)'}"></span></div></div></div>
    <div class="row" style="margin-top:8px"><div><div class="t">News: ${esc(n.mood || 'neutral')} mood, ${esc(n.risk || 'low')} risk</div><div class="m">${esc(n.summary || 'No news reading yet')}</div></div></div>
    ${risky.length ? `<div class="notice warn" style="margin-top:6px"><div><b>Not buying ${esc(risky.map(c => c.coin).join(', '))}</b><br>High-risk headline: ${esc((risky[0].risk_headline || '').slice(0, 140))}</div></div>` : ''}
    <div style="margin-top:10px"><a href="#news" class="ghost">Open news</a></div>`;
}

function nextCandle(tf) {
  const m = /^(\d+)([mhd])$/.exec(tf || ''); if (!m) return null;
  const ms = +m[1] * {m: 60e3, h: 3600e3, d: 86400e3}[m[2]];
  return new Date(Math.ceil(Date.now() / ms) * ms);
}
function waitingBlock(st, ov) {
  if (!st.ts) return '<div class="empty"><b>Waiting for the first candle</b>Press Start; the first check runs within a minute.</div>';
  const rows = [];
  const add = (ok, title, text) => rows.push(`<div class="row"><span class="badge ${ok === true ? 'pos' : ok === false ? 'neg' : 'warn'}" style="min-width:64px;justify-content:center">${ok === true ? 'OK' : ok === false ? 'Blocking' : 'Waiting'}</span><div><div class="t">${title}</div><div class="m">${text}</div></div></div>`);
  const mk = st.market || {};
  if (mk.filter_on) {
    const gap = mk.close && mk.ema ? 100 * (mk.close / mk.ema - 1) : null;
    add(mk.ok, mk.ok ? 'Market filter: BTC is above its long average' : 'Market filter: BTC is below its long average',
      `BTC ${price(mk.close)} vs its ${esc(mk.ema_len)}-candle average ${price(mk.ema)}${gap != null ? ` (${signed(gap, 1)}%)` : ''}. ` +
      (mk.ok ? 'New buys are allowed.' : 'No new buys until BTC climbs back above it. This is what kept the agent in cash during the falling years.'));
  }
  const n = st.news || {};
  add(n.risk !== 'high', n.risk === 'high' ? 'Market news: buys paused' : 'Market news: no pause', esc(n.summary || 'no reading yet'));
  const risky = (ov.coin_news || []).filter(c => c.risk === 'high').map(c => c.coin);
  if (risky.length) add(null, `Skipping coins with risk headlines: ${esc(risky.join(', '))}`, 'Only these coins; the rest can still be bought.');
  const g = {ok: true, running: true}[st.status] ?? false;
  add(g, g ? 'Risk guard: normal' : 'Risk guard: stopped', g ? 'Daily loss, drawdown and trade limits are fine.' : esc(st.status));
  const picks = (st.watchlist || []).filter(x => x.picked);
  const dec = st.decisions || {};
  if (!picks.length) add(false, 'Daily scan: no coin qualifies today', 'No coin has both a rising trend and a good recent record. The scan runs again tomorrow.');
  else picks.forEach(p => {
    const d = dec[p.coin];
    const sym = esc(String(p.coin).split(':').pop());
    if (!d) add(null, `${sym}: picked today`, 'Waiting for its next candle.');
    else if (d.action === 'buy') add(true, `${sym}: buy signal`, esc(d.reason));
    else add(null, `${sym}: picked, no buy signal yet`, 'The trend strategy buys only on a fresh crossover of its fast and slow averages. ' + esc(String(d.reason).replace(/\s*\[.*\]\s*$/, '')));
  });
  const nc = nextCandle(st.timeframe);
  if (nc) add(null, 'Next check', `${nc.toLocaleString(undefined, {weekday: 'short', hour: 'numeric', minute: '2-digit'})} (your time), when the next ${esc(st.timeframe)} candle closes.`);
  return '<div class="list">' + rows.join('') + '</div>';
}

function watchTable(wl) {
  return `<table><thead><tr><th>Coin</th><th class="num">Recent record</th><th class="num">Trend</th><th>Today</th></tr></thead><tbody>` +
    wl.map(x => `<tr><td>${coinBadge(x.coin)}</td><td class="num ${cls(x.edge_pct)}">${signed(x.edge_pct, 1)}%</td><td class="num ${cls(x.trend)}">${num(x.trend, 2)}</td>
      <td>${x.picked ? '<span class="badge pos">May buy</span>' : x.ok ? '<span class="badge">Not top</span>' : '<span class="badge">Skip</span>'}</td></tr>`).join('') + '</tbody></table>';
}

function tradesTable(rows, compact = false) {
  if (!rows.length) return '<div class="empty"><b>No trades yet</b>Each buy and sell appears here with its reason.</div>';
  return `<table><thead><tr><th>Time</th><th>Coin</th><th>Side</th><th class="num">Qty</th><th class="num">Price</th><th class="num">Result</th>${compact ? '' : '<th>Strategy</th>'}<th>Why</th></tr></thead><tbody>` +
    rows.map(t => `<tr><td class="t2">${esc(String(t.ts).slice(0, 16))}</td><td>${coinBadge(t.symbol)}</td>
      <td><span class="badge ${t.side === 'buy' ? 'acc' : ''}">${esc(t.side)}</span></td><td class="num">${num(t.qty, 6)}</td><td class="num">${price(t.price)}</td>
      <td class="num ${cls(t.pnl)}">${t.side === 'sell' ? signed(t.pnl) : ''}</td>${compact ? '' : `<td>${esc(t.strategy || '')}</td>`}<td class="wrap">${esc(t.reason || '')}</td></tr>`).join('') + '</tbody></table>';
}

async function agentAction(act) {
  const map = {
    start: ['/api/agent/start', null], stop: ['/api/agent/stop', {title: 'Stop paper trading?', text: 'Open paper positions stay open and are kept for next time.', ok: 'Stop'}],
    kill: ['/api/kill', {title: 'Turn on the kill switch?', text: 'The agent stops buying and selling until you press Resume.', ok: 'Kill switch', danger: true}],
    close_all: ['/api/close_all', {title: 'Close all positions?', text: 'Every open paper position is sold at the next price check.', ok: 'Close all', danger: true}],
    resume: ['/api/resume', {title: 'Resume trading?', text: 'Clears the kill switch or drawdown stop so the agent can buy again.', ok: 'Resume'}],
  };
  const [path, ask] = map[act];
  if (ask && !(await confirmBox(ask))) return;
  try { await post(path); toast({start: 'Paper trading started', stop: 'Paper trading stopped', kill: 'Kill switch on', close_all: 'Closing all positions', resume: 'Resumed'}[act]); }
  catch (e) { toast(e.message, true); }
}

Pages.markets = {
  render(v) {
    v.innerHTML = `<div class="notice acc"><div>Each day the scan ranks every coin by its trend and by how the trend rule did on it recently (averaged over several record lengths). Only the top picks may be bought that day.</div></div>
    <section class="card mt"><div class="card-h"><h2>Daily scan</h2><span class="sub" id="mkSub"></span></div><div class="card-b tbl" id="mkScan"></div></section>
    <section class="card mt"><div class="card-h"><h2>Latest decision per coin</h2></div><div class="card-b tbl" id="mkDec"></div></section>`;
    if (S.ov) this.live(S.ov);
  },
  live(ov) {
    const st = ov.state || {}, wl = st.watchlist || [];
    $('#mkSub').textContent = wl.length ? `${wl.filter(x => x.picked).length} may be bought today · ${(st.universe || []).length} coins followed` : '';
    $('#mkScan').innerHTML = wl.length ? watchTable(wl) : '<div class="empty"><b>No scan yet</b>Start paper trading; the scan runs on the first candle of each day.</div>';
    const dec = Object.entries(st.decisions || {});
    $('#mkDec').innerHTML = dec.length ? `<table><thead><tr><th>Coin</th><th>Action</th><th>Strategy</th><th>Reason</th></tr></thead><tbody>` +
      dec.map(([k, d]) => `<tr><td>${coinBadge(k)}</td><td><span class="badge ${d.action === 'buy' ? 'pos' : d.action === 'sell' ? 'neg' : ''}">${esc(d.action)}</span></td><td>${esc(d.strategy)}</td><td class="wrap">${esc(d.reason)}</td></tr>`).join('') + '</tbody></table>'
      : '<div class="empty"><b>No decisions yet</b></div>';
  },
};

Pages.trades = {
  tab: 'trades', q: '',
  render(v) {
    v.innerHTML = `<div class="toolbar"><div class="seg" id="trTabs"><button data-t="trades">Trades</button><button data-t="blocked">Refused orders</button></div>
      <div class="search grow">${icon('search')}<input class="in" id="trQ" placeholder="Filter by coin or reason" value="${esc(this.q)}"></div>
      <span class="muted" id="trCount"></span></div><section class="card"><div class="card-b tbl" id="trBody"><div class="skeleton"></div></div></section>`;
    $$('#trTabs button').forEach(b => { b.setAttribute('aria-pressed', b.dataset.t === this.tab); b.onclick = () => { this.tab = b.dataset.t; this.render(v); }; });
    $('#trQ').oninput = e => { this.q = e.target.value; this.draw(); };
    this.load();
  },
  async load() {
    try { this.rows = await api(this.tab === 'trades' ? '/api/trades' : '/api/blocked'); this.draw(); S.lastTrades = S.ov ? S.ov.trade_count : -1; }
    catch (e) { toast(e.message, true); }
  },
  draw() {
    const q = this.q.toLowerCase();
    const rows = (this.rows || []).filter(r => !q || JSON.stringify(r).toLowerCase().includes(q));
    $('#trCount').textContent = `${rows.length} shown`;
    $('#trBody').innerHTML = this.tab === 'trades' ? tradesTable(rows) : (rows.length ? `<table><thead><tr><th>Time</th><th>Coin</th><th>Why it was refused</th></tr></thead><tbody>` +
      rows.map(b => `<tr><td class="t2">${esc(String(b.ts).slice(0, 16))}</td><td>${coinBadge(b.symbol)}</td><td class="wrap">${esc(b.reason)}</td></tr>`).join('') + '</tbody></table>'
      : '<div class="empty"><b>Nothing refused</b>Orders the risk checks stop are listed here.</div>');
  },
  live(ov) { if (S.lastTrades !== -1 && ov.trade_count !== S.lastTrades) this.load(); },
};

Pages.backtest = {
  last: null,
  render(v) {
    const sel = (S.ov && S.ov.exchanges) || ['binance'];
    v.innerHTML = `<div class="grid cols-2">
      <section class="card"><div class="card-h"><h2>Test the strategy on past prices</h2></div><div class="card-b">
        <div class="form-grid">
          <div class="field"><label>Data</label><div class="seg" id="btSrc"><button data-v="real" aria-pressed="true">Real prices</button><button data-v="demo" aria-pressed="false">Demo coins</button></div>
            <span class="help">Real prices download from the exchange on this PC.</span></div>
          <div class="field"><label for="btDays">Days of history</label><select class="in" id="btDays">${[180, 365, 730, 1095, 1825].map(d => `<option ${d === 730 ? 'selected' : ''} value="${d}">${d} days (${(d / 365).toFixed(1)} years)</option>`).join('')}</select></div>
          <div class="field"><label for="btTop">Coins to test</label><input class="in" id="btTop" type="number" min="1" max="40" value="10"></div>
          <div class="field"><label for="btK">Coins per day</label><input class="in" id="btK" type="number" min="1" max="20" value="3"></div>
          <div class="field"><label for="btRisk">Risk per trade (%)</label><input class="in" id="btRisk" type="number" step="0.1" min="0.1" max="5" value="1.5"></div>
          <div class="field"><label>Exchange</label><input class="in" id="btEx" value="${esc(sel.join(', '))}"><span class="help">Comma separated, from the Exchanges page.</span></div>
          <label class="switch"><input type="checkbox" id="btScan" checked>Daily coin scan</label>
        </div>
        <div style="display:flex;gap:10px;align-items:center;margin-top:18px"><button class="btn primary" id="btRun">${icon('play')}Run backtest</button><span class="muted" id="btProg"></span></div>
        <div class="progress mt" id="btBar" hidden><span></span></div>
      </div></section>
      <section class="card"><div class="card-h"><h2>Results</h2></div><div class="card-b" id="btKpis"><div class="empty"><b>No test run yet</b>Results show here with a buy-and-hold comparison.</div></div></section>
    </div>
    <section class="card mt"><div class="card-h"><h2>Equity vs holding the coins</h2><div class="r legend"><span><i style="background:var(--accent)"></i>Agent</span><span><i style="background:var(--text-3)"></i>Hold all coins</span></div></div><div class="card-b"><div class="chart" id="btChart"></div></div></section>
    <section class="card mt"><div class="card-h"><h2>Last trades in the test</h2></div><div class="card-b tbl" id="btTrades"></div></section>`;
    $$('#btSrc button').forEach(b => b.onclick = () => $$('#btSrc button').forEach(x => x.setAttribute('aria-pressed', x === b)));
    $('#btRun').onclick = () => this.run();
    if (this.last) this.show(this.last); else lineChart($('#btChart'), []);
  },
  async run() {
    const src = $('#btSrc [aria-pressed=true]').dataset.v;
    const body = {source: src, days: +$('#btDays').value, top_n: +$('#btTop').value, top_k: +$('#btK').value,
      risk_per_trade: +$('#btRisk').value / 100, scan: $('#btScan').checked,
      exchanges: $('#btEx').value.split(/[,\s]+/).filter(Boolean)};
    $('#btRun').disabled = true; $('#btBar').hidden = false;
    try {
      const job = await post('/api/backtest', body);
      const j = await waitJob(job, j => { const p = $('#btProg'); if (p) p.textContent = j.progress; });
      if (j.status === 'failed') throw new Error(j.error);
      this.last = j.result; if (S.page === this) this.show(j.result);
      toast('Backtest finished');
    } catch (e) { toast(e.message, true); }
    finally { const b = $('#btRun'); if (b) { b.disabled = false; $('#btBar').hidden = true; $('#btProg').textContent = ''; } }
  },
  show(r) {
    const m = r.metrics;
    $('#btKpis').innerHTML = `<div class="grid" style="grid-template-columns:1fr 1fr">${[
      ['Agent return', `<span class="${cls(m.total_return_pct)}">${signed(m.total_return_pct)}%</span>`],
      ['Holding all coins', `<span class="${cls(m.equal_weight_buy_hold_pct)}">${signed(m.equal_weight_buy_hold_pct)}%</span>`],
      ['Largest drop', `${num(m.max_drawdown_pct)}%`], ['Round trips', num(m.round_trips, 0)],
      ['Win rate', `${num(m.win_rate_pct, 1)}%`], ['Sharpe', num(m.sharpe)],
    ].map(([l, v]) => `<div class="kpi" style="padding:6px 0"><div class="l">${l}</div><div class="v" style="font-size:20px">${v}</div></div>`).join('')}</div>
      ${r.note ? `<div class="notice warn" style="margin-top:10px">${esc(r.note)}</div>` : ''}<div class="muted" style="font-size:12px;margin-top:8px">${esc(r.source === 'demo' ? 'Demo coins' : 'Real prices')} · ${esc(r.days)} days · ${esc(r.timeframe)} candles · ${r.coins.length} coins. Past results don't predict future results.</div>`;
    lineChart($('#btChart'), [{name: 'Agent', color: accent(), data: r.curve}, {name: 'Hold', color: muted(), data: r.hold}]);
    $('#btTrades').innerHTML = tradesTable(r.trades.map(t => ({...t, qty: null})), true);
  },
};

Pages.news = {
  coin: '', render(v) {
    v.innerHTML = `<div class="grid cols-2">
      <section class="card"><div class="card-h"><h2>Headlines</h2><span class="sub" id="nwSub"></span>
        <div class="r"><button class="btn sm" id="nwRefresh">${icon('refresh')}Collect now</button></div></div>
        <div class="card-b"><div class="toolbar"><div class="search grow">${icon('search')}<input class="in" id="nwQ" placeholder="Search headlines"></div>
        <select class="in" id="nwCoin" style="width:auto"><option value="">All coins</option></select>
        <select class="in" id="nwHours" style="width:auto"><option value="6">6 hours</option><option value="24">24 hours</option><option value="48" selected>2 days</option><option value="168">7 days</option></select></div>
        <div class="list" id="nwList"><div class="skeleton"></div></div></div></section>
      <div class="grid" style="align-content:start">
        <section class="card"><div class="card-h"><h2>Coins in the news</h2><span class="sub">last day</span></div><div class="card-b tbl" id="nwCoins"></div></section>
        <section class="card"><div class="card-h"><h2>Sources</h2><div class="r"><a class="ghost" href="#settings">Edit</a></div></div><div class="card-b" id="nwSrc"></div></section>
      </div></div>`;
    $('#nwRefresh').onclick = () => this.collect();
    $('#nwQ').oninput = () => this.draw();
    $('#nwCoin').onchange = e => { this.coin = e.target.value; this.load(); };
    $('#nwHours').onchange = () => this.load();
    this.load();
  },
  async load() {
    try {
      const qs = new URLSearchParams({hours: $('#nwHours').value}); if (this.coin) qs.set('coin', this.coin);
      this.data = await api('/api/news?' + qs); if (S.page === this) this.draw();
    } catch (e) { toast(e.message, true); }
  },
  draw() {
    const d = this.data || {items: [], sources: {}, coins: []};
    const q = ($('#nwQ').value || '').toLowerCase();
    const items = d.items.filter(i => !q || i.title.toLowerCase().includes(q));
    $('#nwSub').textContent = `${items.length} headlines`;
    $('#nwList').innerHTML = items.length ? items.slice(0, 150).map(i => {
      const u = safeUrl(i.url);
      return `<div class="row"><div style="flex:1;min-width:0"><div class="t">${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer nofollow">${esc(i.title)}</a>` : esc(i.title)}</div>
        <div class="m">${esc(i.source)} · ${ago(i.ts.replace(' ', 'T') + 'Z')}${i.coins.length ? ' · ' + i.coins.map(esc).join(', ') : ''}</div></div>
        <div style="display:flex;gap:4px;flex-direction:column;align-items:flex-end">${i.risk === 'high' ? `<span class="badge neg">risk: ${esc(i.flags[0] || 'high')}</span>` : ''}${i.mood !== 'neutral' ? `<span class="badge ${i.mood === 'bullish' ? 'pos' : 'warn'}">${esc(i.mood)}</span>` : ''}</div></div>`;
    }).join('') : `<div class="empty"><b>No headlines yet</b>Press Collect now, or start paper trading: it collects every ${30} minutes.</div>`;
    const coins = d.coins || [];
    const sel = $('#nwCoin'), keep = this.coin;
    sel.innerHTML = '<option value="">All coins</option>' + coins.map(c => `<option ${c.coin === keep ? 'selected' : ''} value="${esc(c.coin)}">${esc(c.coin)}</option>`).join('');
    $('#nwCoins').innerHTML = coins.length ? `<table><thead><tr><th>Coin</th><th class="num">Mentions</th><th>Mood</th><th>Risk</th></tr></thead><tbody>` +
      coins.slice(0, 20).map(c => `<tr><td><b>${esc(c.coin)}</b></td><td class="num">${c.mentions}</td><td><span class="badge ${c.mood === 'bullish' ? 'pos' : c.mood === 'bearish' ? 'warn' : ''}">${esc(c.mood)}</span></td>
        <td>${c.risk === 'high' ? `<span class="badge neg" title="${esc(c.risk_headline)}">high · no buys</span>` : '<span class="badge">low</span>'}</td></tr>`).join('') + '</tbody></table>'
      : '<div class="empty">No coin mentions yet.</div>';
    const src = Object.entries(d.sources || {});
    $('#nwSrc').innerHTML = src.length ? src.map(([n, s]) => `<div class="row"><div style="flex:1"><div class="t">${esc(n)}</div><div class="m">${s.ok ? `${s.items} items at ${esc(s.at)}` : esc(s.error || 'failed')}</div></div>
      <span class="badge ${s.ok ? 'pos' : 'neg'}">${s.ok ? 'ok' : 'failed'}</span></div>`).join('') : '<div class="empty">Sources show here after the first collection.</div>';
  },
  async collect() {
    const b = $('#nwRefresh'); b.disabled = true; b.innerHTML = `${icon('refresh')}Collecting…`;
    try {
      const j = await waitJob(await post('/api/news/refresh'));
      if (j.status === 'failed') throw new Error(j.error);
      toast(`Collected ${j.result.items} headlines`); await this.load();
    } catch (e) { toast(e.message, true); }
    finally { if ($('#nwRefresh')) { b.disabled = false; b.innerHTML = `${icon('refresh')}Collect now`; } }
  },
};

Pages.exchanges = {
  f: 'all', q: '',
  render(v) {
    v.innerHTML = `<div class="grid kpis" id="exK"></div>
      <div class="toolbar mt"><div class="search grow">${icon('search')}<input class="in" id="exQ" placeholder="Search 100+ exchanges or a country code" value="${esc(this.q)}"></div>
      <div class="seg" id="exF">${[['all', 'All'], ['candles', 'Can trade'], ['connect', 'Can connect'], ['dex', 'On-chain'], ['selected', 'In use']].map(([k, l]) => `<button data-f="${k}" aria-pressed="${k === this.f}">${l}</button>`).join('')}</div></div>
      <div class="ex-grid" id="exGrid"><div class="skeleton"></div></div>`;
    $('#exQ').oninput = e => { this.q = e.target.value; this.draw(); };
    $$('#exF button').forEach(b => b.onclick = () => { this.f = b.dataset.f; $$('#exF button').forEach(x => x.setAttribute('aria-pressed', x === b)); this.draw(); });
    this.load();
  },
  async load() { try { this.data = await api('/api/exchanges'); if (S.page === this) this.draw(); } catch (e) { toast(e.message, true); } },
  draw() {
    const d = this.data; if (!d) return;
    const s = d.summary;
    $('#exK').innerHTML = [['Exchanges', s.total, 'every one the ccxt library supports'], ['Can supply prices', s.candles, 'spot markets with candles'], ['Can be connected', s.connectable, 'read your balances'], ['In use now', d.selected.length, d.selected.join(', ')]]
      .map(([l, v, x]) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${esc(v)}</div><div class="s">${esc(x)}</div></div>`).join('');
    const q = this.q.toLowerCase();
    const items = d.items.filter(e => (!q || e.name.toLowerCase().includes(q) || e.id.includes(q) || e.countries.join(' ').toLowerCase().includes(q)) &&
      (this.f === 'all' || (this.f === 'candles' && e.candles) || (this.f === 'connect' && e.connectable) || (this.f === 'dex' && e.dex) || (this.f === 'selected' && d.selected.includes(e.id))));
    $('#exGrid').innerHTML = items.length ? items.map(e => {
      const on = d.selected.includes(e.id), w = safeUrl(e.website);
      return `<div class="card ex ${on ? 'sel' : ''}"><div class="h"><div style="flex:1;min-width:0"><div class="n">${esc(e.name)}</div><div class="c">${esc(e.id)}${e.countries.length ? ' · ' + esc(e.countries.slice(0, 4).join(', ')) : ''}</div></div>
        ${w ? `<a class="icon-btn" style="width:30px;height:30px" href="${esc(w)}" target="_blank" rel="noopener noreferrer" aria-label="Website">${icon('ext')}</a>` : ''}</div>
        <div class="tags">${e.candles ? '<span class="badge pos">prices</span>' : ''}${e.futures ? '<span class="badge">futures</span>' : ''}${e.dex ? '<span class="badge acc">on-chain</span>' : ''}${e.connectable ? '<span class="badge">connect</span>' : `<span class="badge warn" title="${esc(e.not_connectable_reason || '')}">no connect</span>`}</div>
        <div style="display:flex;gap:6px;margin-top:2px">${e.candles ? `<button class="btn sm ${on ? '' : 'primary'}" data-use="${esc(e.id)}">${on ? 'Stop using' : 'Use for trading'}</button>` : ''}
        ${e.connectable ? `<a class="btn sm" href="#accounts/${encodeURIComponent(e.id)}">Connect account</a>` : ''}</div></div>`;
    }).join('') : '<div class="empty"><b>No exchange matches</b></div>';
    $$('#exGrid [data-use]').forEach(b => b.onclick = () => this.toggle(b.dataset.use));
  },
  async toggle(id) {
    const cur = new Set(this.data.selected);
    cur.has(id) ? cur.delete(id) : cur.add(id);
    if (!cur.size) return toast('Keep at least one exchange', true);
    try {
      const r = await post('/api/exchanges/select', {exchanges: [...cur]});
      this.data.selected = r.selected; this.draw();
      toast(`Using ${r.selected.join(', ')}${r.restarted ? '; paper trading restarted' : ''}`);
    } catch (e) { toast(e.message, true); }
  },
};

Pages.accounts = {
  render(v, arg) {
    v.innerHTML = `<div class="notice warn"><div><b>Read-only keys only.</b> When you make an API key on the exchange, switch trading and withdrawals off. The app only reads balances; it never places real orders from here. Logins are encrypted on this PC and never shown again.</div></div>
      <div class="grid kpis mt" id="acK"></div>
      <section class="card mt"><div class="card-h"><h2>Connected accounts</h2><div class="r"><button class="btn sm" id="acRefresh">${icon('refresh')}Refresh balances</button><button class="btn sm primary" id="acAdd">${icon('plus')}Connect account</button></div></div>
        <div class="card-b tbl" id="acList"><div class="skeleton"></div></div></section>
      <section class="card mt" id="acHold" hidden><div class="card-h"><h2>Holdings</h2><span class="sub" id="acHoldSub"></span></div><div class="card-b tbl" id="acHoldings"></div></section>`;
    $('#acAdd').onclick = () => this.add();
    $('#acRefresh').onclick = () => this.refresh();
    this.load().then(() => { if (arg) this.add(decodeURIComponent(arg)); });
  },
  async load() {
    try { this.data = await api('/api/accounts'); if (S.page === this) this.draw(); } catch (e) { toast(e.message, true); }
  },
  draw() {
    const a = this.data.accounts;
    const ok = a.filter(x => x.last_test && x.last_test.ok), total = ok.reduce((s, x) => s + (x.last_test.value || 0), 0);
    const cur = (S.ov && S.ov.currency) || '';
    $('#acK').innerHTML = [['Accounts', a.length, `${new Set(a.map(x => x.exchange)).size} exchanges`], ['Total value', ok.length ? `${num(total)} <small class="muted" style="font-size:13px">${esc(cur)}</small>` : '–', ok.length ? 'from the last balance check' : 'refresh to read balances'],
      ['Vault', this.data.vault_mode === 'password' ? 'Password' : 'Key file', this.data.vault_mode === 'password' ? 'unlocked with VAULT_PASSWORD' : 'set VAULT_PASSWORD for extra safety']]
      .map(([l, v, s]) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${esc(s)}</div></div>`).join('');
    $('#acList').innerHTML = a.length ? `<table><thead><tr><th>Account</th><th>Exchange</th><th>Login</th><th>Last check</th><th></th></tr></thead><tbody>` +
      a.map(x => `<tr><td><b>${esc(x.label)}</b>${x.testnet ? ' <span class="badge acc">testnet</span>' : ''}<div class="muted" style="font-size:11.5px">added ${esc(x.added_at)}</div></td><td>${esc(x.exchange)}</td>
        <td class="mono">${Object.entries(x.fields).map(([k, v]) => `${esc(k)} ${esc(v)}`).join('<br>')}</td>
        <td>${x.last_test ? `<span class="badge ${x.last_test.ok ? 'pos' : 'neg'}">${x.last_test.ok ? 'ok' : 'failed'}</span> <span class="t2" style="white-space:normal">${esc(x.last_test.summary)}</span>` : '<span class="muted">not checked</span>'}</td>
        <td style="text-align:right"><button class="btn sm" data-test="${esc(x.id)}">Check</button> <button class="icon-btn" style="width:30px;height:30px" data-del="${esc(x.id)}" aria-label="Remove">${icon('trash')}</button></td></tr>`).join('') + '</tbody></table>'
      : '<div class="empty"><b>No accounts connected</b>Connect an exchange account to see your real balances next to the paper account.</div>';
    $$('#acList [data-test]').forEach(b => b.onclick = () => this.test(b.dataset.test, b));
    $$('#acList [data-del]').forEach(b => b.onclick = () => this.remove(b.dataset.del));
  },
  async test(id, b) {
    b.disabled = true; b.textContent = 'Checking…';
    try { const r = await post(`/api/accounts/${id}/test`); r.ok ? this.showHoldings([{...r, label: ''}]) : toast(r.error, true); await this.load(); }
    catch (e) { toast(e.message, true); b.disabled = false; b.textContent = 'Check'; }
  },
  async refresh() {
    const b = $('#acRefresh'); b.disabled = true;
    try { const j = await waitJob(await post('/api/accounts/balances')); if (j.status === 'failed') throw new Error(j.error); this.showHoldings(j.result.accounts); await this.load(); }
    catch (e) { toast(e.message, true); } finally { if ($('#acRefresh')) b.disabled = false; }
  },
  showHoldings(accts) {
    const rows = []; accts.filter(a => a.ok).forEach(a => a.holdings.forEach(h => rows.push({...h, label: a.label})));
    $('#acHold').hidden = false;
    $('#acHoldSub').textContent = `${rows.length} coins`;
    $('#acHoldings').innerHTML = rows.length ? `<table><thead><tr><th>Coin</th><th>Account</th><th class="num">Amount</th><th class="num">Price</th><th class="num">Value</th></tr></thead><tbody>` +
      rows.sort((a, b) => (b.value || 0) - (a.value || 0)).map(h => `<tr><td>${coinBadge(h.coin)}</td><td>${esc(h.label)}</td><td class="num">${num(h.amount, 6)}</td><td class="num">${price(h.price)}</td><td class="num">${h.value == null ? '–' : num(h.value)}</td></tr>`).join('') + '</tbody></table>'
      : '<div class="empty">No coins in these accounts.</div>';
  },
  async remove(id) {
    if (!(await confirmBox({title: 'Remove this account?', text: 'Its login is deleted from this PC. You can connect it again later.', ok: 'Remove', danger: true}))) return;
    try { await del('/api/accounts/' + id); toast('Account removed'); this.load(); } catch (e) { toast(e.message, true); }
  },
  async add(pre) {
    let cat;
    try { cat = (await api('/api/exchanges')).items.filter(e => e.connectable); } catch (e) { return toast(e.message, true); }
    const LABELS = {apiKey: 'API key', secret: 'API secret', password: 'Passphrase', uid: 'User ID', accountId: 'Account ID', login: 'Login', token: 'Token', walletAddress: 'Wallet address (public)'};
    const SECRET = new Set(['secret', 'password', 'token']);
    const d = $('#dlg');
    $('#dlgForm').innerHTML = `<div class="b"><h3>Connect an exchange account</h3><p>Use a read-only API key. Never enter a wallet's private key or seed phrase anywhere.</p>
      <div class="stack"><div class="field"><label for="acEx">Exchange</label><select class="in" id="acEx">${cat.map(e => `<option value="${esc(e.id)}" ${e.id === pre ? 'selected' : ''}>${esc(e.name)}</option>`).join('')}</select></div>
      <div class="field"><label for="acLabel">Name</label><input class="in" id="acLabel" placeholder="e.g. Main Binance" maxlength="60"></div>
      <div class="stack" id="acFields"></div>
      <label class="switch"><input type="checkbox" id="acTest">Testnet / sandbox key</label>
      <div class="err-text" id="acErr"></div></div></div>
      <div class="f"><button class="btn" value="no" formnovalidate>Cancel</button><button class="btn primary" id="acSave" type="button">Save and check</button></div>`;
    const fill = () => {
      const e = cat.find(x => x.id === $('#acEx').value);
      $('#acFields').innerHTML = (e.fields.length ? e.fields : ['apiKey', 'secret']).map(f => `<div class="field"><label for="f_${f}">${esc(LABELS[f] || f)}</label>
        <input class="in" id="f_${f}" data-f="${esc(f)}" type="${SECRET.has(f) ? 'password' : 'text'}" autocomplete="off" spellcheck="false" required></div>`).join('');
    };
    $('#acEx').onchange = fill; fill();
    $('#acSave').onclick = async () => {
      const creds = {}; $$('#acFields [data-f]').forEach(i => creds[i.dataset.f] = i.value.trim());
      $('#acSave').disabled = true; $('#acErr').textContent = '';
      try {
        const r = await post('/api/accounts', {exchange: $('#acEx').value, label: $('#acLabel').value, credentials: creds, testnet: $('#acTest').checked});
        d.close(); toast('Account saved; checking it…');
        $$('#acFields input').forEach(i => i.value = '');
        await this.load(); const b = $(`#acList [data-test="${r.id}"]`); if (b) this.test(r.id, b);
      } catch (e) { $('#acErr').textContent = e.message; $('#acSave').disabled = false; }
    };
    d.onclose = () => { $$('#acFields input').forEach(i => i.value = ''); };
    d.showModal();
  },
};

Pages.settings = {
  render(v) {
    v.innerHTML = '<div class="skeleton"></div>';
    this.load(v);
  },
  async load(v) {
    try { const [s, ex] = await Promise.all([api('/api/settings'), api('/api/exchanges')]); this.fields = s.fields; this.ex = ex.items.filter(e => e.candles); }
    catch (e) { return toast(e.message, true); }
    if (S.page !== this) return;
    const groups = [...new Set(this.fields.map(f => f.group))];
    v.innerHTML = `<div class="notice acc"><div>Changes are saved to config.json on this PC. If paper trading is running it restarts with the new settings. Real money can't be switched on from here.</div></div>` +
      groups.map(g => `<section class="card mt"><div class="card-b"><h3 class="group-title">${esc(g)}</h3><div class="form-grid">${this.fields.filter(f => f.group === g).map(f => this.input(f)).join('')}</div></div></section>`).join('') +
      `<div style="position:sticky;bottom:0;padding:14px 0;display:flex;gap:10px;align-items:center;background:linear-gradient(transparent,var(--bg) 40%)"><button class="btn primary" id="stSave">Save settings</button><span class="muted" id="stMsg"></span></div>`;
    $('#stSave').onclick = () => this.save();
    this.bindSources();
  },
  input(f) {
    const id = 'st_' + f.path.replace(/\./g, '_'), v = f.value;
    const lab = `<label for="${id}">${esc(f.label)}</label>`, help = f.help ? `<span class="help">${esc(f.help)}</span>` : '';
    if (f.type === 'bool') return `<div class="field"><label class="switch"><input type="checkbox" id="${id}" data-p="${esc(f.path)}" data-t="bool" ${v ? 'checked' : ''}>${esc(f.label)}</label>${help}</div>`;
    if (f.type === 'select') return `<div class="field">${lab}<select class="in" id="${id}" data-p="${esc(f.path)}" data-t="select">${f.options.map(o => `<option ${o === v ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select>${help}</div>`;
    if (f.type === 'percent') return `<div class="field">${lab}<input class="in" id="${id}" data-p="${esc(f.path)}" data-t="percent" type="number" step="0.01" value="${+(v * 100).toFixed(4)}"><span class="help">In percent. ${esc(f.help)}</span></div>`;
    if (f.type === 'exchanges') return `<div class="field" style="grid-column:1/-1">${lab}<input class="in" id="${id}" data-p="${esc(f.path)}" data-t="list" value="${esc((v || []).join(', '))}" list="exList"><datalist id="exList">${this.ex.map(e => `<option value="${esc(e.id)}">${esc(e.name)}</option>`).join('')}</datalist><span class="help">${esc(f.help)} Comma separated; browse them on the Exchanges page.</span></div>`;
    if (f.type === 'tags' || f.type === 'intlist') return `<div class="field">${lab}<input class="in" id="${id}" data-p="${esc(f.path)}" data-t="${f.type === 'intlist' ? 'intlist' : 'list'}" value="${esc([].concat(v ?? []).join(', '))}">${help}</div>`;
    if (f.type === 'sources') return `<div class="field" style="grid-column:1/-1"><label>${esc(f.label)}</label><div id="srcList" data-p="${esc(f.path)}"></div>
      <div><button class="btn sm" type="button" id="srcAdd">${icon('plus')}Add source</button></div><span class="help">RSS feeds, subreddits, or any page with a CSS selector for its headlines. Pages that block bots in robots.txt are skipped.</span></div>`;
    const t = f.type === 'number' ? 'number' : f.type === 'int' || f.type === 'intornull' ? 'number' : 'text';
    return `<div class="field">${lab}<input class="in" id="${id}" data-p="${esc(f.path)}" data-t="${esc(f.type)}" type="${t}" value="${v == null ? '' : esc(v)}" ${f.min != null ? `min="${f.min}"` : ''} ${f.max != null ? `max="${f.max}"` : ''}>${help}</div>`;
  },
  bindSources() {
    const f = this.fields.find(x => x.type === 'sources'); if (!f) return;
    this.sources = (f.value || []).map(s => ({enabled: true, ...s}));
    const draw = () => {
      $('#srcList').innerHTML = `<div class="tbl"><table><thead><tr><th>On</th><th>Type</th><th>Name</th><th>Address / subreddit / selector</th><th></th></tr></thead><tbody>` +
        this.sources.map((s, i) => `<tr><td><label class="switch"><input type="checkbox" data-i="${i}" data-k="enabled" ${s.enabled !== false ? 'checked' : ''}></label></td>
          <td><select class="in" data-i="${i}" data-k="type" style="width:130px">${['rss', 'reddit', 'google_news', 'trending', 'html'].map(t => `<option ${t === s.type ? 'selected' : ''}>${t}</option>`).join('')}</select></td>
          <td><input class="in" data-i="${i}" data-k="name" value="${esc(s.name || '')}" style="min-width:140px"></td>
          <td style="min-width:300px">${s.type === 'rss' || s.type === 'html' ? `<input class="in" data-i="${i}" data-k="url" placeholder="https://..." value="${esc(s.url || '')}">` : ''}
            ${s.type === 'reddit' ? `<input class="in" data-i="${i}" data-k="subreddit" placeholder="CryptoCurrency" value="${esc(s.subreddit || '')}">` : ''}
            ${s.type === 'html' ? `<input class="in" style="margin-top:6px" data-i="${i}" data-k="selector" placeholder="CSS selector, e.g. h3 a" value="${esc(s.selector || '')}">` : ''}
            ${s.type === 'google_news' ? '<span class="muted">searches each watchlist coin</span>' : ''}${s.type === 'trending' ? '<span class="muted">CoinGecko trending coins</span>' : ''}</td>
          <td><button class="icon-btn" style="width:30px;height:30px" type="button" data-rm="${i}" aria-label="Remove">${icon('trash')}</button></td></tr>`).join('') + '</tbody></table></div>';
      $$('#srcList [data-k]').forEach(el => el.onchange = el.oninput = () => {
        const s = this.sources[+el.dataset.i];
        s[el.dataset.k] = el.type === 'checkbox' ? el.checked : el.value;
        if (el.dataset.k === 'type') draw();
      });
      $$('#srcList [data-rm]').forEach(b => b.onclick = () => { this.sources.splice(+b.dataset.rm, 1); draw(); });
    };
    $('#srcAdd').onclick = () => { this.sources.push({type: 'rss', name: 'New feed', url: '', enabled: true}); draw(); };
    draw();
  },
  async save() {
    const changes = {};
    $$('[data-p][data-t]').forEach(el => {
      const p = el.dataset.p, t = el.dataset.t;
      if (t === 'bool') changes[p] = el.checked;
      else if (t === 'percent') changes[p] = +el.value / 100;
      else if (t === 'list') changes[p] = el.value.split(/[,\s]+/).filter(Boolean);
      else if (t === 'intlist') changes[p] = el.value.split(/[,\s]+/).filter(Boolean).map(Number);
      else if (t === 'int' || t === 'number') changes[p] = el.value === '' ? null : +el.value;
      else if (t === 'intornull') changes[p] = el.value === '' ? null : +el.value;
      else changes[p] = el.value;
    });
    if (this.sources) changes['news.scraper.sources'] = this.sources;
    const b = $('#stSave'); b.disabled = true; $('#stMsg').textContent = '';
    try { const r = await post('/api/settings', {changes}); toast(r.restarted ? 'Saved; paper trading restarted' : 'Settings saved'); $('#stMsg').textContent = 'Saved ' + new Date().toLocaleTimeString(); }
    catch (e) { toast(e.message, true); $('#stMsg').textContent = e.message; }
    finally { b.disabled = false; }
  },
};

/* ---------- shell ---------- */
function route() {
  const [name, arg] = (location.hash.slice(1) || 'overview').split('/');
  const key = Pages[name] ? name : 'overview';
  S.page = Pages[key];
  $('#title').textContent = PAGES.find(p => p[0] === key)[1];
  document.title = $('#title').textContent + ' · Crypto Trader';
  $$('#nav a').forEach(a => a.toggleAttribute('aria-current', false) || (a.dataset.p === key && a.setAttribute('aria-current', 'page')));
  $('#side').classList.remove('open'); $('#scrim').classList.remove('open');
  const v = $('#view'); S.page.render(v, arg); v.focus({preventScroll: true}); window.scrollTo(0, 0);
}

function theme() {
  const modes = ['auto', 'light', 'dark'];
  let m = localStorage.getItem('theme') || 'auto';
  const apply = () => { m === 'auto' ? document.documentElement.removeAttribute('data-theme') : document.documentElement.setAttribute('data-theme', m); $('#theme').textContent = 'Theme: ' + m; };
  $('#theme').onclick = () => { m = modes[(modes.indexOf(m) + 1) % 3]; localStorage.setItem('theme', m); apply(); if (S.page) route(); };
  apply();
}

function init() {
  $('#nav').innerHTML = PAGES.map(([k, l]) => `<a href="#${k}" data-p="${k}">${icon(k)}${l}</a>`).join('');
  $('#menu').innerHTML = icon('menu');
  $('#menu').onclick = () => { $('#side').classList.add('open'); $('#scrim').classList.add('open'); };
  $('#scrim').onclick = () => { $('#side').classList.remove('open'); $('#scrim').classList.remove('open'); };
  theme();
  addEventListener('hashchange', route);
  let rz; addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if (S.page === Pages.overview) Pages.overview.loadSlow(); if (S.page === Pages.backtest && Pages.backtest.last) Pages.backtest.show(Pages.backtest.last); }, 200); });
  route();
  connect();
  api('/api/overview').then(o => { S.ov = o; onOverview(); }).catch(() => setConn(false));
}
init();
