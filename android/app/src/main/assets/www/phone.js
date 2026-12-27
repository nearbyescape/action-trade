'use strict';
const ICON = {
  now: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3.500 2', chart: 'M4 4v16h16M8 15l3.500-4.500 3 3L20 7', signals: 'M6 9a6 6 0 0 1 12 0c0 6 2.500 7 2.500 7h-17S6 15 6 9M10 20a2.200 2.200 0 0 0 4 0',
  results: 'M5 20v-7M12 20V5M19 20v-10', settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 7a2 2 0 1 0 0 .01M9 17a2 2 0 1 0 0 .01'};
const NAMES = {now: 'Now', chart: 'Chart', signals: 'Signals', results: 'Results', settings: 'Settings'};
function show(tab) {
  document.body.dataset.tab = tab; scrollTo(0, 0); tip();
  document.querySelectorAll('nav button').forEach(b => b.setAttribute('aria-current', String(b.dataset.go === tab)));
  if (!state) return;
  if (tab === 'chart') requestAnimationFrame(() => drawChart(true));
  if (tab === 'results') drawPerf();
  if (tab === 'settings') health();
}
$('nav').append(...Object.keys(NAMES).map(k => { const b = el('button', {type: 'button', onclick: () => show(k)}, NS('svg', {viewBox: '0 0 24 24', 'aria-hidden': 'true'}, NS('path', {d: ICON[k]})), el('span', {}, NAMES[k])); b.dataset.go = k; return b; }));
window.back = () => { if (document.body.dataset.tab === 'now') return false; show('now'); return true; };
window.openSignal = (symbol, tf) => { if (!started) return setTimeout(openSignal, 500, symbol, tf); ui.symbol = symbol; ui.tf = tf; controls(); show('chart'); };

const standing = t => { const now = live?.prices[t.symbol]?.price; return t.result === 'open' && now != null ? (now - t.entry) / (t.entry - t.stop) : null; };
// Fresh prices also move the open trades in the Signals list. Only the numbers change, so scrolling and tapping are not disturbed.
const cards = drawMarkets;
drawMarkets = () => { cards(); document.querySelectorAll('.sig-top b:last-child').forEach(b => { const at = b.trade && standing(b.trade); if (at != null) b.textContent = `Now ${signed(at, 2)}R`; }); };
const PICK = {open: t => t.result === 'open' || t.result === 'pending', closed: t => t.result === 'win' || t.result === 'loss', skipped: t => t.result === 'skipped'};
drawSignals = () => {
  const rows = shown().filter(PICK[ui.list]).slice(0, 80);
  $('signals').replaceChildren(...(rows.length ? rows.map(t => {
    const [c, i, w] = OUT[t.result] || ['', '–', REASON[t.reason]], at = standing(t);
    return el('button', {type: 'button', className: 'sig', onclick: () => openSignal(t.symbol, t.tf)},
      el('span', {className: 'sig-top'}, el('b', {}, `${t.side === 'BUY' ? '▲ Buy' : '▼ Sell'} ${t.metal.toLowerCase()} · ${t.tf}${t.extra && t.result !== 'skipped' ? ' (second)' : ''}`), Object.assign(el('b', {}, t.R != null ? signed(t.R, 2) + 'R' : at != null ? `Now ${signed(at, 2)}R` : ''), {trade: t})),
      el('span', {className: 'sig-mid'}, el('span', {}, el('small', {}, 'Entry'), price(t.entry)), el('span', {}, el('small', {}, 'Stop'), price(t.stop)), el('span', {}, el('small', {}, 'Target'), price(t.target))),
      el('span', {className: 'sig-low'}, el('span', {}, `${when(t.time)} IST`), el('span', {className: 'mark ' + c}, el('i', {}, i), `${w} · ${{backtest: 'Backtest', live: 'Live paper', missed: 'Seen late'}[t.source]}`)));
  }) : [el('p', {className: 'empty'}, {open: 'No open trades.', closed: 'No closed trades yet.', skipped: 'No skipped signals.'}[ui.list])]));
};
download = () => {
  const cols = ['metal', 'tf', 'side', 'entry', 'stop', 'target', 'result', 'reason', 'exit', 'R', 'source'], q = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
  Phone.share('action-trade-signals.csv', [['time_IST', ...cols].join(','), ...shown().map(t => [when(t.time, {year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false}), ...cols.map(c => t[c])].map(q).join(','))].join('\n'));
};
drawAlerts = () => { $('alert-tests').checked = state.settings.tests; $('set-ready').checked = state.settings.ready; $('set-results').checked = state.settings.results; };
$('set-ready').onchange = e => save({ready: e.target.checked}); $('set-results').onchange = e => save({results: e.target.checked});
$('try-ready').onclick = () => Phone.post('api/test-alert', '{"kind":"ready"}');
document.querySelectorAll('[data-fix]').forEach(b => b.onclick = () => Phone.fix(b.dataset.fix));
$('setup').onclick = () => show('settings');

window.health = () => {
  const h = JSON.parse(Phone.health()), rows = [
    [h.notifications && h.trade && h.ready, 'Notifications allowed', 'Both alerts must be on, with sound.', 'notifications'],
    [h.battery, 'Battery use unrestricted', 'Without this, Android may stop the app while the phone sleeps.', 'battery'],
    [h.exact, 'Exact alarms allowed', 'Wakes the app the moment a candle closes.', 'exact'],
    [h.sound, 'Alerts can be heard', 'Do Not Disturb is on or the notification volume is zero. To let trades through at night, open "Trade sound" below and allow it to override Do Not Disturb.', 'sound']];
  const list = rows.map(([ok, name, why, fix]) => el('li', {className: ok ? 'ok' : 'todo'}, el('i', {}, ok ? '✓' : '!'), el('span', {}, el('b', {}, name), ok ? null : el('small', {}, why)), ok ? null : el('button', {type: 'button', className: 'btn', onclick: () => Phone.fix(fix)}, 'Fix')));
  if (h.picky) list.push(el('li', {className: 'ask'}, el('i', {}, '?'), el('span', {}, el('b', {}, `${h.maker}: allow auto-start`), el('small', {}, `${h.maker} phones can stop background apps. Turn on auto-start or background activity for Action Trade. The app cannot check this itself.`)), el('button', {type: 'button', className: 'btn', onclick: () => Phone.fix('autostart')}, 'Open')));
  $('checks').replaceChildren(...list);
  const t = x => when(x, {hour: '2-digit', minute: '2-digit', hour12: false}), left = rows.filter(r => !r[0]).length;
  $('run-state').textContent = !h.checked ? 'Loading prices for the first time.' : h.error ? `${h.error}. Trying again at ${t(h.next)}.` : `${h.service ? 'Running in the background.' : 'Starting.'} Last check ${t(h.checked)}, next ${t(h.next)} IST.`;
  $('setup').hidden = !left; $('setup-text').textContent = `${left} phone ${left === 1 ? 'setting' : 'settings'} could stop alerts from reaching you.`; $('version').textContent = h.version;
};
health(); setInterval(() => document.hidden || health(), 10000); show('now');
