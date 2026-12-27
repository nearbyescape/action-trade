'use strict';
const $ = id => document.getElementById(id), IST = 19800, TF = {'30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400};
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const el = (tag, props = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(props)) k in e ? e[k] = v : e.setAttribute(k, v); e.append(...kids.filter(k => k != null)); return e; };
const price = x => x == null ? '–' : x.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const signed = (x, d = 1) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(d);
const when = (t, o = {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false}) => new Date(t * 1000).toLocaleString('en-GB', {timeZone: 'Asia/Kolkata', ...o});
const day = t => when(t, {day: 'numeric', month: 'short'}), REASON = {weekend: 'Weekend', holiday: 'Holiday', 'daily break': 'Daily break', news: 'News nearby', 'trade already open': 'Trade already open', 'stop too wide': 'Stop too far away'};
const ui = {symbol: 'XAUTUSD', tf: '4h', list: 'open', source: 'backtest', group: 'core'};
let state = null, chart, series, markers, lines = [], loadedKey = '';

function segment(id, options, key, after) {
  $(id).replaceChildren(...options.map(([v, label]) => el('button', {type: 'button', ariaPressed: String(ui[key] === v), onclick: () => { ui[key] = v; segment(id, options, key, after); after(); }}, label)));
}

/* ---------- today ---------- */
function sentence(s, m) {
  const verb = s.side === 'BUY' ? 'Buy' : 'Sell', where = s.side === 'BUY' ? 'above' : 'below';
  if (s.state === 'no trend') return ['No signal possible yet', 'The higher timeframes disagree on direction.'];
  if (s.state === 'trade open') { const t = state.trades.find(x => x.symbol === m.symbol && x.tf === s.tf && x.result === 'open'); return [`${t.side === 'BUY' ? 'Buy' : 'Sell'} open since ${day(t.time)} at ${price(t.entry)}`, `Stop ${price(t.stop)}, target ${price(t.target)}. No new ${s.tf} signal until it closes.`]; }
  if (s.state === 'waiting for swing') return ['Waiting for a new swing to form', `Looking to ${verb.toLowerCase()} with the trend.`];
  const line = `${verb} if a ${s.tf} candle closes ${where} ${price(s.price)}`, plan = `Stop about ${price(s.stop)}, target about ${price(3 * s.price - 2 * s.stop)}. `;
  return s.state === 'blocked' ? [line, `${plan}The next candle does not count: ${REASON[s.blocked].toLowerCase()}.`] : [line, `${plan}Next close ${when(s.next_close, {hour: '2-digit', minute: '2-digit', hour12: false})}.`];
}
function drawMarkets() {
  $('markets').replaceChildren(...state.markets.map(m => {
    const core = m.steps.filter(s => s.tf === '1h' || s.tf === '4h').reverse(), arrow = {up: '▲ up', down: '▼ down', none: 'not clear'};
    return el('article', {className: 'card'},
      el('div', {className: 'top'}, el('h2', {}, m.name), el('span', {className: 'price'}, price(m.price)), el('span', {className: 'sym'}, `${m.symbol}${m.change == null ? '' : ` · ${signed(m.change, 2)}% in 24h`}`)),
      el('div', {className: 'trends'}, el('span', {}, 'Daily trend ', el('b', {}, arrow[m.trend['1d']])), el('span', {}, '4h trend ', el('b', {}, arrow[m.trend['4h']]))),
      el('ul', {className: 'steps'}, ...core.map(s => { const [a, b] = sentence(s, m); return el('li', {}, el('span', {className: 'tf'}, s.tf), el('div', {}, a, el('small', {}, b))); })),
      el('p', {className: 'more'}, m.steps.some(s => s.core) ? 'Main signals: 1h and 4h.' : 'Test signals only. Silver has not proved itself in backtests.'));
  }));
}
function drawStatus() {
  const s = state.status, change = s.changes ? when(s.changes, {weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false}) : '';
  $('status').replaceChildren(el('span', {className: 'dot ' + (s.open ? 'on' : 'wait')}), s.open ? `Signals on until ${change}` : `Signals paused: ${(REASON[s.reason] || s.reason).toLowerCase()}. Back ${change}`);
  const old = Math.round((Date.now() / 1000 - state.data_until) / 60);
  $('notice').hidden = state.healthy;
  $('notice').textContent = state.healthy ? '' : `Prices are ${old} minutes old, so new signals are on hold. ${state.error ? 'Delta could not be reached.' : 'Check the connection and the news calendar.'}`;
}
function drawEvents() { $('events').replaceChildren(...state.events.slice(0, 8).map(e => el('li', {}, el('span', {}, e.name), el('time', {}, e.kind === 'holiday' ? day(e.time + 43200) + ', closed' : when(e.time))))); }

/* ---------- chart ---------- */
function makeChart() {
  const L = LightweightCharts;
  chart = L.createChart($('chart'), {autoSize: true, layout: {background: {color: 'transparent'}, textColor: css('--soft'), fontFamily: 'system-ui, sans-serif'}, grid: {vertLines: {visible: false}, horzLines: {color: '#22252d'}}, rightPriceScale: {borderVisible: false}, timeScale: {borderColor: css('--line'), timeVisible: true, rightOffset: 4}, crosshair: {mode: 0}});
  series = chart.addSeries(L.CandlestickSeries, {upColor: css('--up'), downColor: css('--down'), wickUpColor: css('--up'), wickDownColor: css('--down'), borderVisible: false, priceLineVisible: false});
  markers = L.createSeriesMarkers(series, []);
}
async function drawChart(force) {
  const {symbol, tf} = ui, m = state.markets.find(x => x.symbol === symbol), key = `${symbol}|${tf}`;
  $('chart-title').textContent = `${m.name} · ${tf}`;
  const r = await fetch(`api/candles/${symbol}/${tf}`); if (!r.ok || key !== `${ui.symbol}|${ui.tf}`) return;
  const bars = await r.json(); series.setData(bars.map(b => ({...b, time: b.time + IST})));
  if (force || key !== loadedKey) { chart.timeScale().setVisibleLogicalRange({from: bars.length - (innerWidth < 700 ? 60 : 130), to: bars.length + 4}); loadedKey = key; }
  const first = bars[0]?.time ?? 0, taken = state.trades.filter(t => t.symbol === symbol && t.tf === tf && t.result !== 'skipped' && t.signal - TF[tf] >= first);
  markers.setMarkers(taken.map(t => ({time: t.signal - TF[tf] + IST, position: t.side === 'BUY' ? 'belowBar' : 'aboveBar', shape: t.side === 'BUY' ? 'arrowUp' : 'arrowDown', color: css('--gold'), text: `${t.side === 'BUY' ? 'Buy' : 'Sell'} ${{win: '✓', loss: '✕'}[t.result] ?? ''}`.trim()})).sort((a, b) => a.time - b.time));
  lines.forEach(l => series.removePriceLine(l)); lines = [];
  const add = (p, title, color) => lines.push(series.createPriceLine({price: p, title, color, lineWidth: 1, lineStyle: 2, axisLabelVisible: true}));
  const open = taken.find(t => t.result === 'open' || t.result === 'pending'), step = m.steps.find(s => s.tf === tf);
  if (open) { add(open.entry, 'Entry', css('--soft')); add(open.stop, 'Stop', css('--down')); add(open.target, 'Target', css('--up')); }
  else if (step.price != null && ['ready', 'blocked'].includes(step.state)) add(step.price, `${step.side === 'BUY' ? 'Buy' : 'Sell'} level`, css('--gold'));
  $('chart-note').textContent = `Weekends, the daily break and holidays are removed. Times are IST. ✓ hit target, ✕ hit stop.${tf === '30m' || tf === '1d' ? ` ${tf} is for testing only.` : ''}`;
}

/* ---------- signals ---------- */
const OUT = {win: ['g', '✓', 'Target hit'], loss: ['b', '✕', 'Stop hit'], open: ['w', '●', 'Open'], pending: ['w', '●', 'New']};
function drawSignals() {
  const pick = {open: t => t.result === 'open' || t.result === 'pending', closed: t => t.result === 'win' || t.result === 'loss', skipped: t => t.result === 'skipped'}[ui.list], rows = state.trades.filter(pick).slice(0, 150);
  const heads = ['Time (IST)', 'Market', 'Side', 'Entry', 'Stop', 'Target', 'Outcome', ui.list === 'closed' ? 'Result' : null, 'Record'].filter(Boolean);
  const go = t => { ui.symbol = t.symbol; ui.tf = t.tf; controls(); drawChart(true); $('s-symbol').value = t.symbol; $('s-entry').value = t.entry.toFixed(2); $('s-stop').value = t.stop.toFixed(2); size(); document.querySelector('.chart-panel').scrollIntoView({behavior: 'smooth', block: 'nearest'}); };
  $('signals').replaceChildren(el('thead', {}, el('tr', {}, ...heads.map(h => el('th', {className: ['Entry', 'Stop', 'Target', 'Result'].includes(h) ? 'n' : ''}, h)))),
    el('tbody', {}, ...(rows.length ? rows.map(t => { const [c, i, w] = OUT[t.result] || ['', '–', REASON[t.reason]];
      return el('tr', {tabIndex: 0, title: 'Show on chart', onclick: () => go(t), onkeydown: e => { if (e.key === 'Enter') go(t); }}, el('td', {}, when(t.time)), el('td', {}, `${t.metal} ${t.tf}`), el('td', {}, t.side === 'BUY' ? '▲ Buy' : '▼ Sell'), el('td', {className: 'n'}, price(t.entry)), el('td', {className: 'n'}, price(t.stop)), el('td', {className: 'n'}, price(t.target)),
        el('td', {}, el('span', {className: 'mark ' + c}, el('i', {}, i), w)), ui.list === 'closed' ? el('td', {className: 'n'}, signed(t.R, 2) + 'R') : null, el('td', {}, {backtest: 'Backtest', live: 'Live paper', missed: 'Seen late'}[t.source]));
    }) : [el('tr', {}, el('td', {className: 'empty', colSpan: heads.length}, {open: 'No open trades.', closed: 'No closed trades yet.', skipped: 'No skipped signals.'}[ui.list]))])));
}

/* ---------- performance ---------- */
const NS = (t, a, ...k) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const [n, v] of Object.entries(a)) e.setAttribute(n, v); e.append(...k); return e; };
function tip(ev, text) { const t = $('tip'); t.hidden = !text; if (!text) return; t.textContent = text; const w = t.offsetWidth; t.style.left = Math.min(innerWidth - w - 8, Math.max(8, ev.clientX + 14)) + 'px'; t.style.top = Math.max(8, ev.clientY - t.offsetHeight - 12) + 'px'; }
function ticks(lo, hi) { const raw = (hi - lo) / 4 || 1, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 5, 10].find(k => k * p >= raw) * p, out = []; for (let v = Math.floor(lo / s) * s; v <= hi + s * .999; v += s) out.push(+v.toFixed(6)); return out; }
function frame(W, H, tk) { const y = v => 10 + (H - 34) * (1 - (v - tk[0]) / (tk.at(-1) - tk[0])), svg = NS('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img'}); tk.forEach(v => { svg.append(NS('line', {x1: 40, x2: W, y1: y(v), y2: y(v), stroke: v === 0 ? '#4a4f5a' : '#262a32'}), NS('text', {x: 34, y: y(v) + 4, 'text-anchor': 'end'}, String(v).replace('-', '−'))); }); return [svg, y]; }
function drawPerf() {
  const all = state.trades.filter(t => t.R != null && t.source === ui.source && {core: t.core, gold: t.metal === 'Gold', silver: t.metal === 'Silver'}[ui.group]).sort((a, b) => a.time - b.time), box = $('perf');
  if (!all.length) return box.replaceChildren(el('p', {className: 'empty'}, ui.source === 'live' ? `No live paper trades have closed yet. Tracking began ${when(state.live_since)} IST.` : 'No trades in this group.'));
  let sum = 0, peak = 0, dip = 0; const curve = all.map(t => { sum += t.R; peak = Math.max(peak, sum); dip = Math.max(dip, peak - sum); return sum; }), wins = all.filter(t => t.result === 'win').length;
  const tile = (n, v) => el('div', {}, el('span', {}, n), el('b', {}, v)), W = Math.max(300, Math.min(660, (box.clientWidth - 24) / (box.clientWidth > 870 ? 2 : 1))), H = 220;
  const [a, ya] = frame(W, H, ticks(Math.min(0, ...curve), Math.max(0, ...curve))), n = curve.length, x = i => 48 + (W - 60) * (i / n), pts = [0, ...curve].map((v, i) => `${x(i).toFixed(1)},${ya(v).toFixed(1)}`);
  a.setAttribute('aria-label', `Running total in R after each trade, ending at ${signed(sum)}R`);
  const dot = NS('circle', {r: 4.5, fill: css('--gold'), stroke: css('--panel'), 'stroke-width': 2, cx: x(n), cy: ya(sum)}), hair = NS('line', {y1: 10, y2: H - 24, stroke: '#5a5f6b', visibility: 'hidden'});
  a.append(hair, NS('polyline', {points: pts.join(' '), fill: 'none', stroke: css('--gold'), 'stroke-width': 2, 'stroke-linejoin': 'round'}), dot, NS('text', {x: 48, y: H - 4}, day(all[0].time)), NS('text', {x: W, y: H - 4, 'text-anchor': 'end'}, day(all.at(-1).time)));
  a.onpointermove = ev => { const r = a.getBoundingClientRect(), i = Math.max(1, Math.min(n, Math.round(((ev.clientX - r.left) / r.width * W - 48) / (W - 60) * n))), t = all[i - 1]; hair.setAttribute('x1', x(i)); hair.setAttribute('x2', x(i)); hair.setAttribute('visibility', 'visible'); dot.setAttribute('cx', x(i)); dot.setAttribute('cy', ya(curve[i - 1])); tip(ev, `${when(t.time)}\n${t.metal} ${t.tf} ${t.side.toLowerCase()}: ${signed(t.R, 2)}R\nTotal ${signed(curve[i - 1])}R`); };
  a.onpointerleave = () => { hair.setAttribute('visibility', 'hidden'); dot.setAttribute('cx', x(n)); dot.setAttribute('cy', ya(sum)); tip(); };
  const months = new Map(); all.forEach(t => { const k = when(t.time, {month: 'short', year: '2-digit'}), m = months.get(k) || {R: 0, n: 0, w: 0}; m.R += t.R; m.n++; m.w += t.result === 'win'; months.set(k, m); });
  const list = [...months], vals = list.map(m => m[1].R), [b, yb] = frame(W, H, ticks(Math.min(0, ...vals), Math.max(0, ...vals))), slot = (W - 48) / list.length, bw = Math.min(24, slot * .6);
  b.setAttribute('aria-label', 'Result by month in R');
  list.forEach(([k, m], i) => { const cx = 48 + slot * (i + .5), y0 = yb(0), y1 = yb(m.R), h = Math.max(1, Math.abs(y1 - y0)), r = Math.min(4, h), up = m.R >= 0, s = up ? -1 : 1, l = cx - bw / 2, q = cx + bw / 2;
    b.append(NS('path', {fill: css(up ? '--blue' : '--down'), d: `M${l},${y0}V${y0 + s * (h - r)}Q${l},${y0 + s * h} ${l + r},${y0 + s * h}H${q - r}Q${q},${y0 + s * h} ${q},${y0 + s * (h - r)}V${y0}Z`}), NS('text', {x: cx, y: H - 4, 'text-anchor': 'middle'}, k.split(' ')[0]));
    const hit = NS('rect', {x: cx - slot / 2, y: 0, width: slot, height: H - 20, fill: 'transparent'}); hit.onpointermove = ev => tip(ev, `${k}\n${signed(m.R)}R from ${m.n} trades\n${m.w} hit target`); hit.onpointerleave = () => tip(); b.append(hit); });
  const wasOpen = box.querySelector('details')?.open;
  box.replaceChildren(el('div', {className: 'tiles'}, tile('Total', signed(sum) + 'R'), tile('Trades', String(n)), tile('Win rate', Math.round(wins / n * 100) + '%'), tile('Average per trade', signed(sum / n, 2) + 'R'), tile('Worst dip', dip.toFixed(1) + 'R')),
    el('div', {className: 'plots'}, el('div', {}, el('h3', {}, 'Running total (R)'), a), el('div', {}, el('h3', {}, 'Result by month (R)'), b)),
    el('details', {open: !!wasOpen}, el('summary', {}, 'Show months as a table'), el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Month'), el('th', {className: 'n'}, 'Trades'), el('th', {className: 'n'}, 'Wins'), el('th', {className: 'n'}, 'Result'))), el('tbody', {}, ...list.map(([k, m]) => el('tr', {}, el('td', {}, k), el('td', {className: 'n'}, String(m.n)), el('td', {className: 'n'}, String(m.w)), el('td', {className: 'n'}, signed(m.R) + 'R')))))),
    el('p', {className: 'note'}, 'R is the amount risked on one trade. Every trade aims for 2R and risks 1R. Fees, estimated slippage and funding are included.' + (ui.group === 'core' ? ' Delta gold only goes back to April 2026. Over three years of gold prices the same rule won 46% of 215 trades, with a worst dip of 10.2R.' : ui.group === 'silver' ? ' Do not rely on this: on 2.4 years of COMEX silver the 1h and 4h rule made only 7.3R, with a worst dip of 18.7R.' : '')));
}

/* ---------- position size ---------- */
function size() {
  const m = state.markets.find(x => x.symbol === $('s-symbol').value), v = id => parseFloat($(id).value), gap = Math.abs(v('s-entry') - v('s-stop')), usd = v('s-risk') / v('s-rate'), n = Math.floor(usd / (gap * m.contract));
  const ok = gap > 0 && usd > 0 && isFinite(n), fact = (a, b, c = '') => [el('dt', {}, a), el('dd', {className: c}, b)], target = v('s-entry') + 2 * (v('s-entry') - v('s-stop')), inr = x => '₹' + Math.round(x * v('s-rate')).toLocaleString('en-IN');
  $('s-out').replaceChildren(...(ok ? [...fact('Contracts', n.toLocaleString('en-IN'), 'lead'), ...fact('Amount', `${(n * m.contract).toLocaleString('en-IN', {maximumFractionDigits: 3})} ${m.unit}`), ...fact('Position value', inr(n * m.contract * v('s-entry'))), ...fact('Loss at stop', inr(n * m.contract * gap)), ...fact('Gain at target', inr(n * m.contract * gap * 2)), ...fact('Target (1:2)', price(target))] : fact('Enter an entry and a stop', '')));
}

function suggest(symbol) { // the next possible signal, 4h first
  const s = state.markets.find(m => m.symbol === symbol).steps.filter(x => x.tf === '1h' || x.tf === '4h').reverse().find(x => ['ready', 'blocked'].includes(x.state));
  $('s-symbol').value = symbol; $('s-entry').value = s ? s.price.toFixed(2) : ''; $('s-stop').value = s ? s.stop.toFixed(2) : ''; size();
}

/* ---------- start ---------- */
function controls() {
  segment('symbols', state.markets.map(m => [m.symbol, m.name]), 'symbol', () => drawChart(true));
  segment('timeframes', Object.keys(TF).map(t => [t, t]), 'tf', () => drawChart(true));
}
function lists() {
  const c = r => state.trades.filter(t => r.includes(t.result)).length;
  segment('signal-tabs', [['open', `Open (${c(['open', 'pending'])})`], ['closed', `Closed (${c(['win', 'loss'])})`], ['skipped', `Skipped (${c(['skipped'])})`]], 'list', drawSignals);
  segment('perf-source', [['backtest', 'Backtest on Delta'], ['live', 'Live paper']], 'source', drawPerf);
  segment('perf-group', [['core', 'Gold 1h + 4h'], ['gold', 'All gold'], ['silver', 'All silver']], 'group', drawPerf);
}
let seen = '';
async function refresh() {
  try {
    const r = await fetch('api/state'), next = await r.json();
    if (next.loading) { $('notice').hidden = false; $('notice').textContent = next.error ? 'Delta could not be reached. Trying again.' : 'Loading price history from Delta. The first start takes about a minute.'; return setTimeout(refresh, 3000); }
    const start = !state; state = next;
    if (start) { makeChart(); controls(); $('s-symbol').replaceChildren(...state.markets.map(m => el('option', {value: m.symbol}, `${m.name} (${m.symbol})`))); $('sizer').oninput = size; $('s-symbol').onchange = () => suggest($('s-symbol').value); $('sizer').onsubmit = e => e.preventDefault(); suggest(ui.symbol); }
    drawStatus(); drawMarkets(); drawEvents();
    const key = JSON.stringify(state.trades) + state.markets.map(m => JSON.stringify(m.steps)).join();
    if (key !== seen) { seen = key; lists(); drawSignals(); drawPerf(); await drawChart(); }
  } catch (e) { console.error(e); $('notice').hidden = false; $('notice').textContent = 'The app is not answering. Trying again.'; }
  setTimeout(refresh, 15000);
}
const tickClock = () => $('clock').textContent = when(Date.now() / 1000, {weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false});
tickClock(); setInterval(tickClock, 10000);
let wait; addEventListener('resize', () => { clearTimeout(wait); wait = setTimeout(() => state && drawPerf(), 200); });
refresh();
