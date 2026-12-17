/* Oversight radar. Sparklines are hand-written inline SVG (no chart library). */
(function () {
  'use strict';
  var SD = window.SD, el = SD.el, t = SD.t;
  var $ = function (id) { return document.getElementById(id); };
  var NS = 'http://www.w3.org/2000/svg', doorIndex = {};
  function svg(tag, attrs) { var e = document.createElementNS(NS, tag); Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); }); return e; }
  function name(id) { return doorIndex[id] ? SD.pick(doorIndex[id].name) : (id || t('desk.unmatched')); }

  function spark(vals, up) {
    var w = 200, h = 40, n = vals.length, max = Math.max.apply(null, vals.concat([1]));
    var pts = vals.map(function (v, i) { return [n > 1 ? (i * (w - 6)) / (n - 1) + 3 : w / 2, h - 4 - (v / max) * (h - 10)]; });
    var s = svg('svg', { viewBox: '0 0 ' + w + ' ' + h, preserveAspectRatio: 'none', role: 'img', 'aria-label': t('radar.spark_label', { vals: vals.join(', ') }) });
    var line = pts.map(function (p) { return p[0].toFixed(1) + ',' + p[1].toFixed(1); }).join(' ');
    s.appendChild(svg('polygon', { class: 'area', points: '3,' + (h - 2) + ' ' + line + ' ' + (w - 3) + ',' + (h - 2) }));
    s.appendChild(svg('polyline', { class: 'line', points: line }));
    var lp = pts[pts.length - 1];
    if (lp) s.appendChild(svg('circle', { class: 'last', cx: lp[0], cy: lp[1], r: 3 }));
    return s;
  }
  function table(heads, rows) {
    var tb = el('tbody');
    rows.forEach(function (r) { tb.appendChild(el('tr', null, r.map(function (c) { return el('td', null, c); }))); });
    return el('table', { class: 'plain' }, el('thead', null, el('tr', null, heads.map(function (h) { return el('th', { scope: 'col', text: h }); }))), tb);
  }
  function inr(n) { return '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN'); }
  function chips(list) { return el('span', { class: 'chiplist' }, (list || []).map(function (x) { return el('span', { class: 'tag', text: String(x) }); })); }

  async function load() {
    try {
      var d = await SD.api('/api/doors'); (d.doors || []).forEach(function (x) { doorIndex[x.id] = x; });
      var r = await SD.api('/api/radar?weeks=8');
    } catch (e) {
      $('radar-status').textContent = e.status === 401 ? t('radar.login') : e.message; return;
    }
    var rising = r.rising || [], risingIds = rising.map(function (x) { return x.door_id || x.door; });
    var ru = SD.clear($('rising'));
    if (!rising.length) ru.appendChild(el('p', { class: 'muted', text: t('radar.rising.none') }));
    else { var ul = el('ul', { class: 'rise' }); rising.forEach(function (x) { ul.appendChild(el('li', { text: t('radar.rising.line', { door: name(x.door_id || x.door), n: x.this_week, avg: x.prev_avg }) })); }); ru.appendChild(ul); }

    var wk = SD.clear($('weekly')), counts = r.counts || {};
    Object.keys(counts).sort(function (a, b) { return sum(counts[b]) - sum(counts[a]); }).forEach(function (id) {
      var v = counts[id] || [], up = risingIds.indexOf(id) >= 0;
      wk.appendChild(el('div', { class: 'spark' + (up ? ' up' : '') }, el('span', { class: 'name', text: name(id) }),
        el('span', { class: 'nums', text: t('radar.spark_nums', { total: sum(v), last: v[v.length - 1] || 0 }) }), spark(v, up)));
    });
    if (!wk.childNodes.length) wk.appendChild(el('p', { class: 'muted', text: t('radar.empty') }));
    if ((r.weeks || []).length) wk.appendChild(el('p', { class: 'small muted', text: t('radar.weeks', { from: r.weeks[0], to: r.weeks[r.weeks.length - 1] }) }));

    var camps = r.campaigns || [], cw = SD.clear($('campaigns'));
    if (!camps.length) cw.appendChild(el('p', { class: 'muted', text: t('radar.campaigns.none') }));
    else cw.appendChild(table([t('radar.col.id'), t('radar.col.victims'), t('radar.col.langs'), t('radar.col.states'), t('radar.col.total'), t('radar.col.evidence')],
      camps.map(function (c) { return [c.id, String(c.victims), chips(c.languages), chips(c.states), inr(c.total_inr), chips(c.evidence)]; })));

    var reps = r.top_repeats || [], rw = SD.clear($('repeats'));
    if (!reps.length) rw.appendChild(el('p', { class: 'muted', text: t('radar.repeats.none') }));
    else rw.appendChild(table([t('radar.col.complaint'), t('desk.col.door'), t('radar.col.count'), t('radar.col.first'), t('desk.col.status')],
      reps.map(function (x) { return [x.complaint_id || x.id || '', name(x.door_id || x.door), String(x.count || ''), String(x.first_seen || '').slice(0, 10), t('status.' + (x.status || 'new'))]; })));

    var unm = r.unmatched || [], uw = SD.clear($('unmatched'));
    if (!unm.length) uw.appendChild(el('p', { class: 'muted', text: t('radar.unmatched.none') }));
    unm.forEach(function (c) {
      var ul2 = el('ul', { class: 'reasons' });
      (c.examples || []).forEach(function (x) { ul2.appendChild(el('li', null, el('q', { dir: 'auto', text: x }))); });
      uw.appendChild(el('div', { class: 'card' }, el('strong', { text: t('radar.unmatched.line', { id: c.id, n: c.size }) }), ' ', chips(c.languages), ul2));
    });
    $('radar-status').textContent = r.mock ? t('radar.mock') : '';
  }
  function sum(a) { return (a || []).reduce(function (s, x) { return s + (Number(x) || 0); }, 0); }
  load();
})();
