(() => {
  const $ = (s) => document.querySelector(s);
  const h = (tag, attrs, ...kids) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === 'class') el.className = v; else if (v !== null && v !== undefined && v !== false) el.setAttribute(k, v);
    }
    for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) el.append(k.nodeType ? k : document.createTextNode(String(k)));
    return el;
  };
  const fmt = (n) => (n === null || n === undefined ? '–' : Number(n).toLocaleString('en-US', { maximumFractionDigits: 2 }));
  const ago = (t) => {
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 90) return 'just now';
    if (s < 5400) return Math.round(s / 60) + ' min ago';
    if (s < 129600) return Math.round(s / 3600) + ' h ago';
    return Math.round(s / 86400) + ' days ago';
  };
  const until = (t) => {
    const s = t - Date.now() / 1000;
    if (s <= 0) return 'expired';
    return s < 5400 ? Math.round(s / 60) + ' min' : Math.round(s / 3600) + ' h';
  };
  const STATUS = { pending: 'Waiting for entry', open: 'Active', won: 'Target hit', lost: 'Stopped out', expired: 'Expired', cancelled: 'Cancelled', timeout: 'Closed' };
  const TFN = { M: 'Monthly', W: 'Weekly', D: 'Daily', H4: '4-hour', H1: '1-hour' };

  const DEFAULT_BASE = 'https://raw.githubusercontent.com/eurohacker7/Edge-signals/data/';
  let base = '', engine = { signals: [] }, stats = null, back = null, manual = [], tab = 'scalp', ok = false;

  async function getJSON(url) {
    const r = await fetch(url, { cache: 'no-store' });
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  async function load() {
    base = DEFAULT_BASE;
    try { manual = (await getJSON(base + 'manual.json?t=' + Math.floor(Date.now() / 60000))).signals || []; } catch (e) { manual = []; }
    if (base) {
      const q = '?t=' + Math.floor(Date.now() / 60000);
      [engine, stats, back] = await Promise.all([
        getJSON(base + 'signals.json' + q).catch(() => null), getJSON(base + 'stats.json' + q).catch(() => null), getJSON(base + 'backtest.json' + q).catch(() => null),
      ]);
      ok = !!engine; engine = engine || { signals: [] };
    }
    render();
  }

  function liveBadge() {
    const el = $('#live');
    if (!base) { el.textContent = 'engine not connected'; el.className = 'live off'; return; }
    if (!ok) { el.textContent = 'engine unreachable'; el.className = 'live off'; return; }
    const age = Date.now() / 1000 - engine.updated;
    const stale = age > 20 * 60;
    el.textContent = (stale ? 'engine paused · ' : 'live · ') + 'updated ' + ago(engine.updated);
    el.className = 'live ' + (stale ? 'off' : 'on');
  }

  function market() {
    const box = $('#market'); box.textContent = '';
    for (const [sym, m] of Object.entries(engine.market || {})) {
      const dirs = Object.entries(m.bias_parts || {});
      const word = m.bias >= 2 ? 'Bullish' : m.bias <= -2 ? 'Bearish' : 'Mixed';
      box.append(h('div', { class: 'mk' },
        h('div', { class: 'mk-top' }, h('b', {}, sym), h('span', { class: 'px' }, fmt(m.price))),
        h('div', { class: 'dots' }, dirs.map(([tf, t]) => h('span', { class: 'dot ' + (t > 0 ? 'up' : t < 0 ? 'dn' : 'fl'), title: TFN[tf] + (t > 0 ? ' bullish' : t < 0 ? ' bearish' : ' unclear') }, tf === 'H4' ? '4H' : tf === 'H1' ? '1H' : tf))),
        h('small', {}, word + ' bias (' + Math.abs(m.bias).toFixed(1) + ' of 6)')));
    }
    const up = engine.upcoming_news || [];
    if (up.length) box.append(h('div', { class: 'mk news' }, h('b', {}, 'Upcoming news'), up.slice(0, 3).map((n) => h('small', {}, new Date(n.time * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' }) + ' · ' + n.title))));
  }

  function card(s) {
    const buy = s.dir === 'BUY', active = s.status === 'open' || s.status === 'pending';
    const cell = (k, v, cls) => h('div', { class: 'cell ' + (cls || '') }, h('small', {}, k), h('b', {}, v));
    return h('article', { class: 'sig ' + (buy ? 'buy' : 'sell') + (active ? '' : ' done') },
      h('div', { class: 'sig-top' },
        h('div', {}, h('span', { class: 'sym' }, s.symbol), h('span', { class: 'dir' }, s.dir)),
        h('div', { class: 'badges' }, s.grade ? h('span', { class: 'b grade' }, 'Grade ' + s.grade) : null, s.source === 'manual' ? h('span', { class: 'b' }, 'My analysis') : null,
          h('span', { class: 'b st ' + s.status }, STATUS[s.status] || s.status))),
      h('div', { class: 'grid4' },
        cell('Entry' + (s.order === 'limit' ? ' (limit)' : ' (now)'), fmt(s.entry)),
        cell('Stop loss', fmt(s.sl) + (s.sl_pips ? '  ·  ' + s.sl_pips + ' pips' : ''), 'sl'),
        cell('Take profit', fmt(s.tp) + (s.tp_pips ? '  ·  ' + fmt(s.tp_pips) + ' pips' : ''), 'tp'),
        cell('Reward : risk', '1 : ' + Number(s.rr).toFixed(1))),
      h('div', { class: 'chips' }, (s.strategies || []).map((x) => h('span', { class: 'chip' }, x)), s.tf ? h('span', { class: 'chip ghost' }, s.tf + ' entry') : null,
        s.tp_pips >= 300 ? h('span', { class: 'chip gold' }, '300+ pip target') : null),
      h('details', {}, h('summary', {}, 'Why this trade'), h('ol', { class: 'why' }, (s.reasons || []).map((r) => h('li', {}, r)))),
      h('p', { class: 'meta' }, 'Posted ' + ago(s.created) + (active ? ' · valid for ' + until(s.expires) : '')));
  }

  function tbl(rows, head) {
    return h('table', {}, h('thead', {}, h('tr', {}, head.map((x) => h('th', {}, x)))), h('tbody', {}, rows.map((r) => h('tr', {}, r.map((c) => h('td', {}, c))))));
  }

  function statRows(obj) {
    return Object.entries(obj || {}).map(([k, v]) => [k, v.trades, v.win_rate === null ? '–' : v.win_rate + '%', v.avg_r === null ? '–' : v.avg_r + ' R', v.total_r + ' R']);
  }

  function results() {
    const box = h('div', { class: 'results' });
    const live = stats && stats.all;
    box.append(h('h3', {}, 'Live results (every published signal is tracked)'));
    if (live && live.trades) {
      box.append(h('div', { class: 'big' }, h('div', {}, h('small', {}, 'Win rate'), h('b', {}, live.win_rate + '%')), h('div', {}, h('small', {}, 'Closed trades'), h('b', {}, live.trades)), h('div', {}, h('small', {}, 'Average per trade'), h('b', {}, live.avg_r + ' R')), h('div', {}, h('small', {}, 'Total'), h('b', {}, live.total_r + ' R'))));
      box.append(h('p', { class: 'note' }, 'R = amount risked. A loss is -1 R, a win at 1:3 is +3 R. Signals that never reached their entry are not counted as wins or losses (' + (stats.unfilled || 0) + ' so far). If one candle touches both stop and target, it is counted as a loss.'));
      box.append(tbl(statRows(stats.by_strategy), ['Strategy', 'Trades', 'Win rate', 'Avg', 'Total']));
    } else box.append(h('p', { class: 'note' }, 'No closed signals yet. Results appear here automatically as signals hit their target or stop. Nothing is hidden or edited.'));
    box.append(h('h3', {}, 'Backtest (rules replayed on past prices)'));
    const syms = back ? Object.keys(back) : [];
    if (syms.length) for (const s of syms) {
      const b = back[s];
      box.append(h('p', { class: 'note' }, s + ': ' + b.all.trades + ' trades from ' + new Date(b.from * 1000).toLocaleDateString() + ' to ' + new Date(b.to * 1000).toLocaleDateString() + ' · win rate ' + (b.all.win_rate === null ? '–' : b.all.win_rate + '%') + ' · average ' + (b.all.avg_r === null ? '–' : b.all.avg_r + ' R')));
      box.append(tbl(statRows(b.by_strategy), ['Strategy', 'Trades', 'Win rate', 'Avg', 'Total']));
    } else box.append(h('p', { class: 'note' }, 'Backtest not published yet.'));
    box.append(h('p', { class: 'note' }, 'Backtests use past prices and cannot predict the future. Live results are the honest measure.'));
    const mine = manual.filter((s) => s.status === 'won' || s.status === 'lost');
    if (mine.length) {
      const w = mine.filter((s) => s.status === 'won').length;
      box.append(h('h3', {}, 'My own signals'), h('p', { class: 'note' }, mine.length + ' closed · ' + Math.round(100 * w / mine.length) + '% won'));
    }
    return box;
  }

  function render() {
    liveBadge(); market();
    const list = $('#list'); list.textContent = '';
    if (tab === 'results') { list.append(results()); return; }
    const all = [...(engine.signals || []), ...manual].sort((a, b) => b.created - a.created);
    const pick = all.filter((s) => (tab === 'news' ? s.news : !s.news && (tab === 'scalp' ? s.horizon === 'scalp' : s.horizon !== 'scalp')));
    const act = pick.filter((s) => s.status === 'open' || s.status === 'pending');
    const week = Date.now() / 1000 - 7 * 86400;
    const done = pick.filter((s) => !(s.status === 'open' || s.status === 'pending') && s.created > week && s.status !== 'cancelled' && s.status !== 'expired').slice(0, 20);
    if (!base && !manual.length) list.append(h('p', { class: 'empty' }, 'The signal engine is not connected yet. Add its address in the admin page, Settings.'));
    else if (!act.length) list.append(h('p', { class: 'empty' }, 'No active ' + (tab === 'news' ? 'news ' : tab === 'scalp' ? 'scalp ' : 'long-term ') + 'setup right now. The engine publishes only when the rules line up, so quiet periods are normal.'));
    act.forEach((s) => list.append(card(s)));
    if (done.length) { list.append(h('h3', { class: 'sub' }, 'Recent results')); done.forEach((s) => list.append(card(s))); }
  }

  $('#tabs').addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    tab = b.dataset.tab;
    document.querySelectorAll('#tabs button').forEach((x) => x.classList.toggle('on', x === b));
    render();
  });
  load(); setInterval(load, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
