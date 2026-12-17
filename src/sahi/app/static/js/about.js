/* About page: languages list and live model-call aggregates (counts only). */
(function () {
  'use strict';
  var SD = window.SD, el = SD.el, t = SD.t;
  var ul = document.getElementById('langs');
  (SD.boot.input_langs || []).forEach(function (l) { ul.appendChild(el('li', null, el('span', { lang: l.code, text: l.autonym }), l.autonym !== l.en ? ' · ' + l.en : '')); });
  var box = document.getElementById('calls-live');
  SD.api('/api/model-calls').then(function (d) {
    SD.clear(box);
    box.appendChild(el('p', { text: t('about.calls.live.total', { calls: d.total.calls, inputs: d.total.inputs, errors: d.total.errors, model: d.model || '?', backend: d.backend || '?' }) }));
    if (!d.groups.length) return;
    var tb = el('tbody');
    d.groups.forEach(function (g) { tb.appendChild(el('tr', null, el('td', { text: g.backend }), el('td', null, el('code', { text: g.endpoint })), el('td', { text: g.purpose }), el('td', { text: String(g.calls) }), el('td', { text: String(g.inputs) }), el('td', { text: g.avg_latency_ms == null ? '–' : String(g.avg_latency_ms) }))); });
    box.appendChild(el('table', { class: 'plain' }, el('thead', null, el('tr', null,
      ['backend', 'endpoint', 'purpose', t('about.calls.col.calls'), t('about.calls.col.inputs'), 'ms'].map(function (h) { return el('th', { scope: 'col', text: h }); }))), tb));
  }).catch(function (e) { SD.clear(box).appendChild(el('p', { class: 'error', text: e.message })); });
})();
