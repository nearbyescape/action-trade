'use strict';
const $ = id => document.getElementById(id), IST = 19800, TF = {'30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400};
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const el = (tag, props = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(props)) k in e ? e[k] = v : e.setAttribute(k, v); e.append(...kids.filter(k => k != null)); return e; };
const price = x => x == null ? '–' : x.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const signed = (x, d = 1) => { const v = Math.abs(x).toFixed(d); return (+v ? x > 0 ? '+' : '−' : '') + v; };
const when = (t, o = {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false}) => new Date(t * 1000).toLocaleString('en-GB', {timeZone: 'Asia/Kolkata', ...o});
const day = t => when(t, {day: 'numeric', month: 'short'}), REASON = {weekend: 'Weekend', holiday: 'Holiday', 'daily break': 'Daily break', news: 'News nearby', 'trade already open': 'Trade already open', 'stop too wide': 'Stop too far away'};
const ui = {symbol: 'XAUTUSD', tf: '4h', list: 'open', source: 'history', group: 'focused', swings: true};
const clock = () => Date.now() / 1000 - ahead; // the time in seconds, corrected if this device's clock is wrong
const post = (url, body = {}) => fetch(url, {method: 'POST', headers: {'x-app': 'action-trade', 'content-type': 'application/json'}, body: JSON.stringify(body)});
let state = null, started = false, ahead = 0, history3 = null, live = null, chart, series, markers, lines = [], loadedKey = '';

function segment(id, options, key, after) {
  $(id).replaceChildren(...options.map(([v, label]) => el('button', {type: 'button', ariaPressed: String(ui[key] === v), onclick: () => { ui[key] = v; segment(id, options, key, after); after(); }}, label)));
}

/* ---------- today ---------- */
const active = () => state.settings.mode === 'active';
// In focused mode a second trade is listed as skipped, because no alert was sent for it.
const shown = () => state.trades.map(t => t.extra && !active() ? {...t, result: 'skipped', reason: 'trade already open', R: null} : t);
const trigger = (s, tag = '') => `${tag}${tag ? (s.side === 'BUY' ? 'buy' : 'sell') : (s.side === 'BUY' ? 'Buy' : 'Sell')} if a ${s.tf} candle closes ${s.side === 'BUY' ? 'above' : 'below'} ${price(s.price)}`;
function levels(s, state) {
  const small = el('small', {}, `Stop about ${price(s.stop)}, target about ${price(3 * s.price - 2 * s.stop)}. `);
  small.append(...(state === 'blocked' ? [`The next candle does not count: ${REASON[s.blocked].toLowerCase()}.`] : ['Candle closes in ', el('span', {'data-close': s.next_close}, left(s.next_close)), '.']));
  return small;
}
function left(t) { const s = Math.max(0, Math.round(t - clock())), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? `${h}h ${m}m` : m ? `${m}m ${String(s % 60).padStart(2, '0')}s` : `${s}s`; }
function openTrade(t, now) {
  const at = now == null ? null : (now - t.entry) / (t.entry - t.stop), spot = at == null ? 1 / 3 : Math.min(1, Math.max(0, (at + 1) / 3));
  return el('div', {className: t.extra ? 'second' : ''}, `${t.extra ? 'Second ' : ''}${t.side === 'BUY' ? (t.extra ? 'buy' : 'Buy') : (t.extra ? 'sell' : 'Sell')} open since ${day(t.time)} at ${price(t.entry)}`,
    el('div', {className: 'track', role: 'img', ariaLabel: at == null ? 'Price between stop and target' : `Now at ${signed(at, 2)}R, between stop at −1R and target at +2R`}, Object.assign(el('i'), {style: `left:${spot * 100}%`})),
    el('div', {className: 'ends'}, el('span', {}, `Stop ${price(t.stop)}`), el('b', {}, at == null ? '' : `Now ${signed(at, 2)}R`), el('span', {}, `Target ${price(t.target)}`)));
}
function step(s, m) {
  const box = el('div'), now = live?.prices[m.symbol]?.price ?? m.price;
  if (s.state === 'trade open') {
    state.trades.filter(x => x.symbol === m.symbol && x.tf === s.tf && x.result === 'open' && (active() || !x.extra)).sort((a, b) => a.extra - b.extra).forEach(t => box.append(openTrade(t, now)));
    if (!active() || !s.second) box.append(el('small', {}, `No new ${s.tf} signal until it closes.`));
    else if (['ready', 'blocked'].includes(s.second)) box.append(el('div', {className: 'second'}, trigger(s, 'Second '), levels(s, s.second)));
    else box.append(el('small', {}, 'A second trade needs a new swing to form first.'));
  } else if (s.state === 'no trend') box.append('No signal possible yet', el('small', {}, 'The higher timeframes disagree on direction.'));
  else if (s.state === 'waiting for swing') box.append('Waiting for a new swing to form', el('small', {}, `Looking to ${s.side.toLowerCase()} with the trend.`));
  else box.append(trigger(s), levels(s, s.state));
  return box;
}
function winRate(tf) { const t = history3.trades.filter(x => x.core && !x.extra && x.tf === tf); return Math.round(t.filter(x => x.result === 'win').length / t.length * 100); }
function drawMarkets() {
  $('markets').replaceChildren(...state.markets.map(m => {
    const core = m.steps.filter(s => s.tf === '1h' || s.tf === '4h').reverse(), arrow = {up: '▲ up', down: '▼ down', none: 'not clear'}, q = live?.prices[m.symbol] ?? m;
    return el('article', {className: 'card'},
      el('div', {className: 'top'}, el('h2', {}, m.name), el('span', {className: 'price'}, price(q.price)), el('span', {className: 'sym'}, `${m.symbol}${q.change == null ? '' : ` · ${signed(q.change, 2)}% in 24h`}`)),
      ...(m.stale && state.healthy ? [el('p', {className: 'more'}, `New ${m.name.toLowerCase()} prices are missing, so its signals are on hold.`)] : []),
      el('div', {className: 'trends'}, el('span', {}, 'Daily trend ', el('b', {}, arrow[m.trend['1d']])), el('span', {}, '4h trend ', el('b', {}, arrow[m.trend['4h']]))),
      el('ul', {className: 'steps'}, ...core.map(s => el('li', {}, el('span', {className: 'tf'}, s.tf), step(s, m)))),
      el('p', {className: 'more'}, m.steps.some(s => s.core) ? `Over three years, 4h signals won ${winRate('4h')}% and 1h signals won ${winRate('1h')}%.` : 'Test signals only. Silver has not proved itself in backtests.'));
  }));
}
function stats(all) {
  let sum = 0, peak = 0, dip = 0, run = 0, worst = 0;
  const curve = all.map(t => { sum += t.R; peak = Math.max(peak, sum); dip = Math.max(dip, peak - sum); run = t.result === 'win' ? 0 : run + 1; worst = Math.max(worst, run); return sum; });
  return {curve, sum, dip, worst, n: all.length, wins: all.filter(t => t.result === 'win').length};
}
const span = (a, b) => Math.max((b - a) / 86400 / 30.44, .1), rupees = x => (x < 0 ? '−' : '') + '₹' + Math.abs(Math.round(x)).toLocaleString('en-IN');
function drawModes() {
  const end = history3.end, pick = {focused: t => t.core && !t.extra, active: t => t.core};
  $('modes').replaceChildren(...[['focused', 'Focused', 'one trade per timeframe'], ['active', 'Active', 'up to two per timeframe']].map(([k, name, note]) => {
    const s = stats(history3.trades.filter(pick[k])), f = (a, b) => el('div', {style: 'display:contents'}, el('dt', {}, a), el('dd', {}, b));
    return el('button', {type: 'button', className: 'mode', role: 'radio', ariaChecked: String(state.settings.mode === k), onclick: () => save({mode: k})}, el('b', {}, name), el('span', {}, note),
      el('dl', {}, f('Signals a month', (s.n / span(history3.start, end)).toFixed(1)), f('Win rate', Math.round(s.wins / s.n * 100) + '%'), f('Total', signed(s.sum) + 'R'), f('Worst dip', '−' + s.dip.toFixed(1) + 'R')));
  }));
}
async function save(change) {
  const r = await post('api/settings', change); if (!r.ok) return;
  state.settings = await r.json();
  if (change.mode) { ui.group = change.mode; drawModes(); drawMarkets(); lists(); drawSignals(); drawPerf(); drawChart(); }
}
function drawAlerts() {
  $('alert-state').textContent = state.alerts ? 'Telegram is connected. You get a message for each new signal, each result, and if prices stop.' : 'Telegram is not connected yet. The README shows how to add it.';
  $('alert-test').disabled = !state.alerts; $('alert-tests').checked = state.settings.tests;
}
function drawStatus() {
  const s = state.status, change = s.changes ? when(s.changes, {weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false}) : '';
  $('status').replaceChildren(el('span', {className: 'dot ' + (s.open ? 'on' : 'wait')}), s.open ? `Signals on until ${change}` : `Signals paused: ${(REASON[s.reason] || s.reason).toLowerCase()}. Back ${change}`);
  const old = Math.max(1, Math.round((clock() - state.data_until) / 60));
  $('notice').hidden = state.healthy && !state.expired;
  $('notice').textContent = state.expired ? 'The news calendar has ended, so there are no new signals. Update the app.' : state.healthy ? '' : `Prices are ${old} ${old === 1 ? 'minute' : 'minutes'} old, so new signals are on hold. ${state.error ? 'Delta could not be reached.' : 'Check the connection.'}`;
}
function drawEvents() { $('events').replaceChildren(...state.events.slice(0, 6).map(e => el('li', {}, el('span', {}, e.name), el('time', {}, e.kind === 'holiday' ? day(e.time + 43200) + ', closed' : when(e.time))))); }

/* ---------- chart ---------- */
function makeChart() {
  const L = LightweightCharts;
  chart = L.createChart($('chart'), {autoSize: true, layout: {background: {color: 'transparent'}, textColor: css('--soft'), fontFamily: 'system-ui, sans-serif'}, grid: {vertLines: {visible: false}, horzLines: {color: '#22252d'}}, rightPriceScale: {borderVisible: false}, timeScale: {borderColor: css('--line'), timeVisible: true, rightOffset: 4}, crosshair: {mode: 0}});
  series = chart.addSeries(L.CandlestickSeries, {upColor: css('--up'), downColor: css('--down'), wickUpColor: css('--up'), wickDownColor: css('--down'), borderVisible: false, priceLineVisible: false});
  markers = L.createSeriesMarkers(series, []);
}
async function drawChart(force) {
  const m = state.markets.find(x => x.symbol === ui.symbol) || state.markets[0], symbol = ui.symbol = m.symbol, {tf} = ui, key = `${symbol}|${tf}`;
  $('chart-title').textContent = `${m.name} · ${tf}`;
  const r = await fetch(`api/candles/${symbol}/${tf}`); if (!r.ok || key !== `${ui.symbol}|${ui.tf}`) return;
  const {bars, swings} = await r.json(); series.setData(bars.map(b => ({...b, time: b.time + IST})));
  if (force || key !== loadedKey) { chart.timeScale().setVisibleLogicalRange({from: bars.length - (innerWidth < 700 ? 60 : 130), to: bars.length + 4}); loadedKey = key; }
  const first = bars[0]?.time ?? 0, taken = shown().filter(t => t.symbol === symbol && t.tf === tf && t.result !== 'skipped' && t.signal - TF[tf] >= first);
  const dots = ui.swings ? swings.map(s => ({time: s.time + IST, position: s.side > 0 ? 'aboveBar' : 'belowBar', shape: 'circle', color: '#8b909c', size: .35})) : [];
  markers.setMarkers([...dots, ...taken.map(t => ({time: t.signal - TF[tf] + IST, position: t.side === 'BUY' ? 'belowBar' : 'aboveBar', shape: t.side === 'BUY' ? 'arrowUp' : 'arrowDown', color: css('--gold'), text: `${t.side === 'BUY' ? 'Buy' : 'Sell'} ${{win: '✓', loss: '✕'}[t.result] ?? ''}`.trim()}))].sort((a, b) => a.time - b.time));
  lines.forEach(l => series.removePriceLine(l)); lines = [];
  const add = (p, title, color) => lines.push(series.createPriceLine({price: p, title, color, lineWidth: 1, lineStyle: 2, axisLabelVisible: true}));
  const open = taken.find(t => !t.extra && (t.result === 'open' || t.result === 'pending')), step = m.steps.find(s => s.tf === tf), can = active() && step.second || step.state;
  if (open) { add(open.entry, 'Entry', css('--soft')); add(open.stop, 'Stop', css('--down')); add(open.target, 'Target', css('--up')); }
  if (step.price != null && ['ready', 'blocked'].includes(can)) add(step.price, `${step.side === 'BUY' ? 'Buy' : 'Sell'} level`, css('--gold'));
  $('chart-note').textContent = `Weekends, the daily break and holidays are removed. Times are IST. ✓ hit target, ✕ hit stop. Grey dots are swings.${tf === '30m' || tf === '1d' ? ` ${tf} is for testing only.` : ''}`;
}

/* ---------- signals ---------- */
const OUT = {win: ['g', '✓', 'Target hit'], loss: ['b', '✕', 'Stop hit'], open: ['w', '●', 'Open'], pending: ['w', '●', 'New']};
function drawSignals() {
  const pick = {open: t => t.result === 'open' || t.result === 'pending', closed: t => t.result === 'win' || t.result === 'loss', skipped: t => t.result === 'skipped'}[ui.list], rows = shown().filter(pick).slice(0, 150);
  const heads = ['Time (IST)', 'Market', 'Side', 'Entry', 'Stop', 'Target', 'Outcome', ui.list === 'closed' ? 'Result' : null, 'Record'].filter(Boolean);
  const go = t => { ui.symbol = t.symbol; ui.tf = t.tf; controls(); drawChart(true); $('s-symbol').value = t.symbol; $('s-entry').value = t.entry.toFixed(2); $('s-stop').value = t.stop.toFixed(2); size(); document.querySelector('.chart-panel').scrollIntoView({behavior: 'smooth', block: 'nearest'}); };
  $('signals').replaceChildren(el('thead', {}, el('tr', {}, ...heads.map(h => el('th', {className: ['Entry', 'Stop', 'Target', 'Result'].includes(h) ? 'n' : ''}, h)))),
    el('tbody', {}, ...(rows.length ? rows.map(t => { const [c, i, w] = OUT[t.result] || ['', '–', REASON[t.reason]];
      return el('tr', {tabIndex: 0, title: 'Show on chart', onclick: () => go(t), onkeydown: e => { if (e.key === 'Enter') go(t); }}, el('td', {}, when(t.time)), el('td', {}, `${t.metal} ${t.tf}${t.extra && t.result !== 'skipped' ? ' (second)' : ''}`), el('td', {}, t.side === 'BUY' ? '▲ Buy' : '▼ Sell'), el('td', {className: 'n'}, price(t.entry)), el('td', {className: 'n'}, price(t.stop)), el('td', {className: 'n'}, price(t.target)),
        el('td', {}, el('span', {className: 'mark ' + c}, el('i', {}, i), w)), ui.list === 'closed' ? el('td', {className: 'n'}, signed(t.R, 2) + 'R') : null, el('td', {}, {backtest: 'Backtest', live: 'Live paper', missed: 'Seen late'}[t.source]));
    }) : [el('tr', {}, el('td', {className: 'empty', colSpan: heads.length}, {open: 'No open trades.', closed: 'No closed trades yet.', skipped: 'No skipped signals.'}[ui.list]))])));
}

/* ---------- performance ---------- */
const NS = (t, a, ...k) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const [n, v] of Object.entries(a)) e.setAttribute(n, v); e.append(...k); return e; };
function tip(ev, text) { const t = $('tip'); t.hidden = !text; if (!text) return; t.textContent = text; const w = t.offsetWidth; t.style.left = Math.min(innerWidth - w - 8, Math.max(8, ev.clientX + 14)) + 'px'; t.style.top = Math.max(8, ev.clientY - t.offsetHeight - 12) + 'px'; }
function ticks(lo, hi) { const raw = (hi - lo) / 4 || 1, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 5, 10].find(k => k * p >= raw) * p, out = []; for (let v = Math.floor(lo / s) * s; v <= hi + s * .999; v += s) out.push(+v.toFixed(6)); return out; }
function frame(W, H, tk) { const y = v => 10 + (H - 34) * (1 - (v - tk[0]) / (tk[tk.length - 1] - tk[0])), svg = NS('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img'}); tk.forEach(v => { svg.append(NS('line', {x1: 40, x2: W, y1: y(v), y2: y(v), stroke: v === 0 ? '#4a4f5a' : '#262a32'}), NS('text', {x: 34, y: y(v) + 4, 'text-anchor': 'end'}, String(v).replace('-', '−'))); }); return [svg, y]; }
const GROUP = {focused: t => t.core && !t.extra, active: t => t.core, strong: t => t.core && !t.extra && t.tf === '4h', silver: t => t.metal === 'Silver' && (t.tf === '1h' || t.tf === '4h')};
const NOTE = {history: 'Gold is priced from PAXG, which trades all day like Delta. Silver is COMEX, from August 2024.', backtest: 'Delta gold starts in April 2026 and silver in February 2026, so this record is short.', live: 'Only signals the app saw as they happened.'};
function drawPerf() {
  const long = ui.source === 'history', all = (long ? history3.trades : state.trades.filter(t => t.R != null && t.source === ui.source)).filter(GROUP[ui.group]).sort((a, b) => a.time - b.time), box = $('perf');
  if (!all.length) return box.replaceChildren(el('p', {className: 'empty'}, ui.source === 'live' ? `No live paper trades have closed yet. Tracking began ${when(state.live_since)} IST.` : 'No trades in this group.'));
  const {curve, sum, dip, worst, wins} = stats(all), n = curve.length, from = long && ui.group !== 'silver' ? history3.start : ui.source === 'live' ? state.live_since : all[0].time, to = long ? history3.end : state.data_until;
  const tile = (n, v) => el('div', {}, el('span', {}, n), el('b', {}, v)), W = Math.max(300, Math.min(660, (box.clientWidth - 24) / (box.clientWidth > 870 ? 2 : 1))), H = 220, date = t => when(t, long ? {month: 'short', year: 'numeric'} : {day: 'numeric', month: 'short'});
  const [a, ya] = frame(W, H, ticks(Math.min(0, ...curve), Math.max(0, ...curve))), x = i => 48 + (W - 60) * (i / n), pts = [0, ...curve].map((v, i) => `${x(i).toFixed(1)},${ya(v).toFixed(1)}`);
  a.setAttribute('aria-label', `Running total in R after each trade, ending at ${signed(sum)}R`);
  const dot = NS('circle', {r: 4.5, fill: css('--gold'), stroke: css('--panel'), 'stroke-width': 2, cx: x(n), cy: ya(sum)}), hair = NS('line', {y1: 10, y2: H - 24, stroke: '#5a5f6b', visibility: 'hidden'});
  a.append(hair, NS('polyline', {points: pts.join(' '), fill: 'none', stroke: css('--gold'), 'stroke-width': 2, 'stroke-linejoin': 'round'}), dot, NS('text', {x: 48, y: H - 4}, date(all[0].time)), NS('text', {x: W, y: H - 4, 'text-anchor': 'end'}, date(all[n - 1].time)));
  a.onpointermove = ev => { const r = a.getBoundingClientRect(), i = Math.max(1, Math.min(n, Math.round(((ev.clientX - r.left) / r.width * W - 48) / (W - 60) * n))), t = all[i - 1]; hair.setAttribute('x1', x(i)); hair.setAttribute('x2', x(i)); hair.setAttribute('visibility', 'visible'); dot.setAttribute('cx', x(i)); dot.setAttribute('cy', ya(curve[i - 1])); tip(ev, `${when(t.time, {day: 'numeric', month: 'short', year: 'numeric'})}\n${t.metal} ${t.tf} ${t.side.toLowerCase()}: ${signed(t.R, 2)}R\nTotal ${signed(curve[i - 1])}R`); };
  a.onpointerleave = () => { hair.setAttribute('visibility', 'hidden'); dot.setAttribute('cx', x(n)); dot.setAttribute('cy', ya(sum)); tip(); };
  const add = (map, k, t) => { const m = map.get(k) || {R: 0, n: 0, w: 0}; m.R += t.R; m.n++; m.w += t.result === 'win'; map.set(k, m); }, periods = new Map(), quarters = to - from > 86400 * 430;
  all.forEach(t => { const [y, m] = when(t.time, {year: 'numeric', month: 'numeric'}).split('/').reverse(); add(periods, quarters ? `Q${Math.ceil(m / 3)} ${y}` : when(t.time, {month: 'short', year: 'numeric'}), t); });
  const list = [...periods], vals = list.map(m => m[1].R), [b, yb] = frame(W, H, ticks(Math.min(0, ...vals), Math.max(0, ...vals))), slot = (W - 48) / list.length, bw = Math.min(24, slot * .6), word = quarters ? 'quarter' : 'month';
  b.setAttribute('aria-label', `Result by ${word} in R`);
  list.forEach(([k, m], i) => { const cx = 48 + slot * (i + .5), y0 = yb(0), y1 = yb(m.R), h = Math.max(1, Math.abs(y1 - y0)), r = Math.min(4, h), up = m.R >= 0, s = up ? -1 : 1, l = cx - bw / 2, q = cx + bw / 2, [name, year] = k.split(' ');
    b.append(NS('path', {fill: css(up ? '--blue' : '--down'), d: `M${l},${y0}V${y0 + s * (h - r)}Q${l},${y0 + s * h} ${l + r},${y0 + s * h}H${q - r}Q${q},${y0 + s * h} ${q},${y0 + s * (h - r)}V${y0}Z`}));
    if (!quarters || name === 'Q1' || i === 0 && name !== 'Q4') b.append(NS('text', {x: cx, y: H - 4, 'text-anchor': 'middle'}, quarters ? year : name));
    const hit = NS('rect', {x: cx - slot / 2, y: 0, width: slot, height: H - 20, fill: 'transparent'}); hit.onpointermove = ev => tip(ev, `${k}\n${signed(m.R)}R from ${m.n} trades\n${m.w} hit target`); hit.onpointerleave = () => tip(); b.append(hit); });
  const cuts = new Map(); all.forEach(t => { add(cuts, t.tf + ' signals', t); add(cuts, t.side === 'BUY' ? 'Buys' : 'Sells', t); });
  const rows = (title, data) => el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, title), el('th', {className: 'n'}, 'Trades'), el('th', {className: 'n'}, 'Win rate'), el('th', {className: 'n'}, 'Result'))), el('tbody', {}, ...data.map(([k, m]) => el('tr', {}, el('td', {}, k), el('td', {className: 'n'}, String(m.n)), el('td', {className: 'n'}, Math.round(m.w / m.n * 100) + '%'), el('td', {className: 'n'}, signed(m.R) + 'R')))));
  const wasOpen = box.querySelector('details')?.open;
  box.replaceChildren(el('div', {className: 'tiles'}, tile('Total', signed(sum) + 'R'), tile(`At ${rupees(state.settings.risk)} a trade`, rupees(sum * state.settings.risk)), tile('Signals a month', (n / span(from, to)).toFixed(1)), tile('Win rate', Math.round(wins / n * 100) + '%'), tile('Worst dip', '−' + dip.toFixed(1) + 'R'), tile('Longest losing run', String(worst))),
    el('div', {className: 'plots'}, el('div', {}, el('h3', {}, 'Running total (R)'), a), el('div', {}, el('h3', {}, `Result by ${word} (R)`), b)),
    el('details', {open: !!wasOpen}, el('summary', {}, 'Show the numbers'), el('div', {className: 'plots'}, rows('Split by', [...cuts].sort((a, b) => a[0].localeCompare(b[0]))), rows(quarters ? 'Quarter' : 'Month', list))),
    el('p', {className: 'note'}, `R is the amount risked on one trade. Fees, estimated slippage and funding are included. ${NOTE[ui.source]}${long && ui.group !== 'silver' ? ' More than half of this profit came from trading with the trend, not from the exact entry.' : ''}`));
}

/* ---------- position size ---------- */
function size() {
  const m = state.markets.find(x => x.symbol === $('s-symbol').value), v = id => parseFloat($(id).value), gap = Math.abs(v('s-entry') - v('s-stop')), usd = v('s-risk') / v('s-rate'), n = Math.floor(usd / (gap * m.contract));
  const ok = gap > 0 && usd > 0 && isFinite(n), fact = (a, b, c = '') => [el('dt', {}, a), el('dd', {className: c}, b)], target = v('s-entry') + 2 * (v('s-entry') - v('s-stop')), inr = x => '₹' + Math.round(x * v('s-rate')).toLocaleString('en-IN');
  if (usd > 0 && v('s-rate') > 0 && (v('s-risk') !== state.settings.risk || v('s-rate') !== state.settings.rate)) { clearTimeout(size.wait); size.wait = setTimeout(() => save({risk: v('s-risk'), rate: v('s-rate')}).then(drawPerf), 600); }
  $('s-out').replaceChildren(...(ok ? [...fact('Contracts', n.toLocaleString('en-IN'), 'lead'), ...fact('Amount', `${(n * m.contract).toLocaleString('en-IN', {maximumFractionDigits: 3})} ${m.unit}`), ...fact('Position value', inr(n * m.contract * v('s-entry'))), ...fact('Loss at stop', inr(n * m.contract * gap)), ...fact('Gain at target', inr(n * m.contract * gap * 2)), ...fact('Target (1:2)', price(target))] : fact('Enter an entry and a stop', '')));
}

function suggest(symbol) { // the next possible signal, 4h first
  const s = state.markets.find(m => m.symbol === symbol).steps.filter(x => x.tf === '1h' || x.tf === '4h').reverse().find(x => ['ready', 'blocked'].includes(active() && x.second || x.state));
  $('s-symbol').value = symbol; $('s-entry').value = s ? s.price.toFixed(2) : ''; $('s-stop').value = s ? s.stop.toFixed(2) : ''; size();
}

/* ---------- start ---------- */
function controls() {
  segment('symbols', state.markets.map(m => [m.symbol, m.name]), 'symbol', () => drawChart(true));
  segment('timeframes', Object.keys(TF).map(t => [t, t]), 'tf', () => drawChart(true));
}
function lists() {
  const all = shown(), c = r => all.filter(t => r.includes(t.result)).length;
  segment('signal-tabs', [['open', `Open (${c(['open', 'pending'])})`], ['closed', `Closed (${c(['win', 'loss'])})`], ['skipped', `Skipped (${c(['skipped'])})`]], 'list', drawSignals);
  segment('perf-source', [['history', '3 years'], ['backtest', 'Delta 2026'], ['live', 'Live paper']], 'source', drawPerf);
  segment('perf-group', [['focused', 'Focused'], ['active', 'Active'], ['strong', '4h only'], ['silver', 'Silver']], 'group', drawPerf);
}
function download() {
  const cols = ['id', 'metal', 'tf', 'side', 'entry', 'stop', 'target', 'result', 'reason', 'exit', 'R', 'source'], quote = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const rows = shown().map(t => [when(t.time, {year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false}), ...cols.slice(1).map(c => t[c])].map(quote).join(','));
  const a = el('a', {href: URL.createObjectURL(new Blob([['time_IST', ...cols.slice(1)].join(',') + '\n' + rows.join('\n')], {type: 'text/csv'})), download: 'action-trade-signals.csv'}); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
let seen = '';
async function refresh() {
  try {
    const r = await fetch('api/state?rev=' + (state?.rev ?? '')), next = await r.json();
    if (next.loading) { $('notice').hidden = false; $('notice').textContent = next.error ? 'Delta could not be reached. Trying again.' : 'Loading price history from Delta. The first start takes about a minute.'; return setTimeout(refresh, 3000); }
    if (!history3) history3 = await (await fetch('api/history')).json();
    if (next.now) ahead = Math.abs(Date.now() / 1000 - next.now) > 5 ? Date.now() / 1000 - next.now : 0;
    if (!next.trades) next.trades = state.trades; const start = !started, more = state && next.markets.length !== state.markets.length; state = next;
    if (start) { ui.group = state.settings.mode; $('s-risk').value = state.settings.risk; $('s-rate').value = state.settings.rate; drawModes(); wire(); }
    if (start && !chart) makeChart();
    if (start || more) { controls(); $('s-symbol').replaceChildren(...state.markets.map(m => el('option', {value: m.symbol}, `${m.name} (${m.symbol})`))); $('sizer').oninput = size; $('s-symbol').onchange = () => suggest($('s-symbol').value); $('sizer').onsubmit = e => e.preventDefault(); suggest(ui.symbol); started = true; }
    drawStatus(); drawMarkets(); drawEvents(); drawAlerts();
    const key = state.rev + state.markets.map(m => JSON.stringify(m.steps)).join();
    if (key !== seen) { lists(); drawSignals(); drawPerf(); await drawChart(); seen = key; }
  } catch (e) { console.error(e); $('notice').hidden = false; $('notice').textContent = 'The app is not answering. Trying again.'; }
  setTimeout(refresh, 15000);
}
function wire() {
  $('export').onclick = download;
  $('swing-toggle').onclick = () => { ui.swings = !ui.swings; $('swing-toggle').ariaPressed = String(ui.swings); drawChart(); };
  $('alert-tests').onchange = e => save({tests: e.target.checked});
  $('alert-test').onclick = async () => { $('alert-test').disabled = true; const r = await post('api/test-alert'), ok = r.ok && (await r.json()).sent; $('alert-state').textContent = ok ? 'Sent. Check Telegram.' : 'It could not be sent. Check the token and chat id.'; $('alert-test').disabled = false; };
}
async function quotes() {
  if (started && !document.hidden) try { const r = await fetch('api/prices'); if (r.ok) { const q = await r.json(); if (q.time && clock() - q.time < 60) { live = q; drawMarkets(); } } } catch {}
  setTimeout(quotes, 5000);
}
const tickClock = () => $('clock').textContent = when(clock(), {weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false});
tickClock(); setInterval(tickClock, 10000);
let wait; addEventListener('resize', () => { clearTimeout(wait); wait = setTimeout(() => state && drawPerf(), 200); });
setInterval(() => document.querySelectorAll('[data-close]').forEach(e => e.textContent = left(+e.dataset.close)), 1000);
refresh(); quotes();
