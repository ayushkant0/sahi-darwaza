/* Citizen "Right Door" page. */
(function () {
  'use strict';
  var SD = window.SD, el = SD.el, t = SD.t;
  var form = document.getElementById('ask'), ta = document.getElementById('text'), sel = document.getElementById('lang');
  var statusEl = document.getElementById('status'), results = document.getElementById('results'), body = document.getElementById('results-body');
  var slip = document.getElementById('slip'), count = document.getElementById('count'), go = document.getElementById('go');
  var catHint = document.getElementById('cat-hint');
  var last = null, lastText = '', pickedCat = null, doorIndex = {}, catDoors = {}, busy = false;

  SD.fillLangSelect(sel, true);
  try { var saved = localStorage.getItem('sd_lang'); if (saved && sel.querySelector('option[value="' + CSS.escape(saved) + '"]')) sel.value = saved; } catch (e) { /* private mode */ }

  SD.api('/api/doors').then(function (d) {
    (d.doors || []).forEach(function (x) { doorIndex[x.id] = x; });
    (d.icon_categories || []).forEach(function (c) { catDoors[c.id] = c.doors; });
  }).catch(function () {});

  ta.addEventListener('input', function () { count.textContent = String(ta.value.length); });
  document.getElementById('examples').addEventListener('click', function (e) {
    var b = e.target.closest('[data-ex]');
    if (!b) return;
    ta.value = t('ex.' + b.getAttribute('data-ex') + '.text');
    count.textContent = String(ta.value.length);
    sel.value = 'auto';
    ta.focus();
  });
  document.getElementById('icon-grid').addEventListener('click', function (e) {
    var b = e.target.closest('[data-cat]');
    if (!b) return;
    var cat = b.getAttribute('data-cat');
    pickedCat = pickedCat === cat ? null : cat;
    document.querySelectorAll('.icon-btn').forEach(function (x) { x.setAttribute('aria-pressed', String(x.getAttribute('data-cat') === pickedCat)); });
    SD.clear(catHint);
    if (!pickedCat) { catHint.hidden = true; return; }
    catHint.hidden = false;
    catHint.appendChild(el('p', { text: t('cat.hint', { cat: t('cat.' + cat) }) }));
    var ul = el('ul');
    (catDoors[cat] || []).forEach(function (id) {
      var d = doorIndex[id];
      if (!d) return;
      var li = el('li', null, el('strong', { text: SD.pick(d.name) }));
      (d.helplines || []).slice(0, 2).forEach(function (h) { var href = SD.telHref(h.number); if (href) { li.appendChild(document.createTextNode(' · ')); li.appendChild(el('a', { href: href, text: h.number })); } });
      ul.appendChild(li);
    });
    catHint.appendChild(ul);
    catHint.scrollIntoView({ block: 'nearest' });
  });
  sel.addEventListener('change', function () {
    try { localStorage.setItem('sd_lang', sel.value); } catch (e) { /* ignore */ }
    if (last && lastText === ta.value.trim()) submit(null);
  });

  function setStatus(msg, err) { statusEl.textContent = msg || ''; statusEl.className = 'status no-print' + (err ? ' err' : ''); }

  async function submit(clarify) {
    var text = ta.value.trim();
    if (!text) { setStatus(t('err.empty'), true); ta.focus(); return; }
    if (busy) return;
    busy = true; go.disabled = true; setStatus(t('common.working'));
    var payload = { text: text, lang_hint: sel.value === 'auto' ? null : sel.value, ui_lang: SD.ui, channel: 'citizen' };
    if (clarify) payload.clarify_answer = clarify;
    try {
      var res = await SD.api('/api/analyze', { method: 'POST', body: payload });
      last = res; lastText = text;
      setStatus('');
      SDDoors.render(res, body, {
        onClarify: function (a) { submit(a); },
        onChangeLang: function () { sel.focus(); sel.scrollIntoView({ block: 'center' }); },
        pickedCat: pickedCat, catDoors: catDoors, doorIndex: doorIndex
      });
      body.appendChild(actions(res));
      results.hidden = false;
      results.focus();
    } catch (e) {
      setStatus(e.message, true);
    } finally { busy = false; go.disabled = false; }
  }

  function actions(res) {
    var wa = 'https://wa.me/?text=' + encodeURIComponent(SDDoors.shareText(res));
    var sent = el('p', { class: 'small', role: 'status' });
    var sendBtn = el('button', { type: 'button', class: 'btn ghost', text: t('citizen.send_desk') });
    sendBtn.addEventListener('click', async function () {
      sendBtn.disabled = true;
      try {
        var r = await SD.api('/api/complaints', { method: 'POST', body: { text: lastText, lang_hint: sel.value === 'auto' ? null : sel.value, ui_lang: SD.ui, channel: 'citizen', result_id: res.id } });
        sent.textContent = t('citizen.sent', { id: r.complaint_id });
      } catch (e) { sent.textContent = e.message; sendBtn.disabled = false; }
    });
    return el('div', null,
      el('div', { class: 'result-actions no-print' },
        el('button', { type: 'button', class: 'btn', onclick: function () { SDDoors.buildSlip(res, slip, { bilingual: false }); window.print(); } }, SD.icon('print'), t('slip.print')),
        el('a', { class: 'btn', href: wa, target: '_blank', rel: 'noopener noreferrer' }, SD.icon('share'), t('slip.whatsapp')),
        sendBtn),
      el('p', { class: 'small muted no-print', text: t('citizen.send_note') }), sent);
  }

  form.addEventListener('submit', function (e) { e.preventDefault(); submit(null); });
  ta.addEventListener('keydown', function (e) { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(null); } });
})();
