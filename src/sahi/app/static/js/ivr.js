/* IVR / DTMF simulator: a feature-phone user reaches a door by pressing digits. Driven by ivr.yaml. No AI. */
(function () {
  'use strict';
  var SD = window.SD, el = SD.el, t = SD.t, pick = SD.pick;
  var screen = document.getElementById('screen'), pathEl = document.getElementById('path'), doorBox = document.getElementById('ivr-door');
  var root = null, stack = [], doorIndex = {};

  function emergencyNode() {
    return { prompt: { en: t('ivr.emergency'), hi: t('ivr.emergency') }, options: [], emergency: true };
  }
  function show(node) {
    SD.clear(screen);
    screen.appendChild(el('p', { text: pick(node.prompt) }));
    if (node.emergency) screen.appendChild(SDcall(['112', '1930', '181', '1098', '14416']));
    var ol = el('ol');
    (node.options || []).forEach(function (o) { ol.appendChild(el('li', null, el('span', { class: 'k', text: o.key }), pick(o.label))); });
    if (node.options && node.options.length) screen.appendChild(ol);
    screen.appendChild(el('p', { class: 'small', text: t('ivr.nav') }));
  }
  function SDcall(nums) {
    var p = el('p');
    nums.forEach(function (n) { p.appendChild(el('a', { href: 'tel:' + n, text: n })); p.appendChild(document.createTextNode(' ')); });
    return p;
  }
  function renderPath() {
    SD.clear(pathEl);
    stack.forEach(function (s) { if (s.key) pathEl.appendChild(el('li', { text: s.key + ' · ' + pick(s.label) })); });
  }
  function showDoor(id) {
    var d = doorIndex[id];
    SD.clear(doorBox);
    if (!d) return;
    var card = el('article', { class: 'card door rank-1' }, el('h3', { class: 'door-title', text: t('ivr.reached') + ' ' + pick(d.name) }));
    if (d.mandate) card.appendChild(el('p', { text: pick(d.mandate) }));
    var row = SDDoorsRow(d.helplines);
    if (row) card.appendChild(row);
    card.appendChild(el('p', { class: 'small muted', text: t('ivr.sms') }));
    doorBox.appendChild(card);
    SD.clear(screen);
    screen.appendChild(el('p', null, el('strong', { text: pick(d.name) })));
    (d.helplines || []).forEach(function (h) { screen.appendChild(el('p', { text: pick(h.name) + ': ' + h.number })); });
    screen.appendChild(el('p', { class: 'small', text: t('ivr.nav') }));
  }
  function SDDoorsRow(list) {
    var row = el('div', { class: 'callrow' });
    (list || []).forEach(function (h) { var href = SD.telHref(h.number); if (href) row.appendChild(el('a', { class: 'call calm', href: href }, el('span', { class: 'num', text: h.number }), el('span', { class: 'lbl', text: pick(h.name) }))); });
    return row.childNodes.length ? row : null;
  }
  function current() { return stack.length ? stack[stack.length - 1].node : root; }
  function press(k) {
    if (!root) return;
    if (k === '*') { if (stack.length) stack.pop(); SD.clear(doorBox); renderPath(); show(current() || root); return; }
    if (k === '#') { stack = []; SD.clear(doorBox); renderPath(); show(root); return; }
    var node = current();
    if (!node || !node.options) return;
    var o = node.options.filter(function (x) { return x.key === k; })[0];
    if (!o) {
      if (k === '0') { stack.push({ key: '0', label: t('ivr.emergency_label'), node: emergencyNode() }); renderPath(); show(current()); }
      return;
    }
    if (o.door) { stack.push({ key: k, label: o.label, node: { options: [] } }); renderPath(); showDoor(o.door); }
    else if (o.next) { stack.push({ key: k, label: o.label, node: o.next }); renderPath(); show(o.next); }
  }
  document.getElementById('keypad').addEventListener('click', function (e) { var b = e.target.closest('[data-k]'); if (b) press(b.getAttribute('data-k')); });
  document.addEventListener('keydown', function (e) { if (/^[0-9*#]$/.test(e.key) && !e.ctrlKey && !e.metaKey && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) press(e.key); });

  Promise.all([SD.api('/api/ivr'), SD.api('/api/doors')]).then(function (r) {
    root = r[0].tree;
    (r[1].doors || []).forEach(function (d) { doorIndex[d.id] = d; });
    show(root);
  }).catch(function (e) { SD.clear(screen).appendChild(el('p', { class: 'error', text: e.message })); });
})();
