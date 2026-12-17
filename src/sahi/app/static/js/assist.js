/* Assisted intake (CSC operator, paralegal, call-taker). Keyboard-first.
   The optional voice note is stored raw for a human officer. It is NEVER transcribed: no speech recognition anywhere. */
(function () {
  'use strict';
  var SD = window.SD, t = SD.t;
  var $ = function (id) { return document.getElementById(id); };
  var form = $('intake'), ta = $('text'), sel = $('lang'), stateIn = $('state'), distIn = $('district');
  var statusEl = $('status'), body = $('results-body'), slip = $('slip');
  var saveBtn = $('save'), printBtn = $('print'), voice = $('voice'), voiceStatus = $('voice-status');
  var places = {}, last = null, lastText = '', voiceId = null, complaintId = null, busy = false, lastEsc = 0;

  SD.fillLangSelect(sel, true);
  SD.api('/api/places').then(function (d) {
    places = d.states || {};
    var dl = $('states');
    Object.keys(places).sort().forEach(function (s) { dl.appendChild(SD.el('option', { value: s })); });
  }).catch(function () {});
  stateIn.addEventListener('change', function () {
    var dl = SD.clear($('districts'));
    (places[stateIn.value] || []).forEach(function (d) { dl.appendChild(SD.el('option', { value: d })); });
  });
  ta.addEventListener('input', function () { $('count').textContent = String(ta.value.length); if (last) { saveBtn.disabled = true; } });

  function setStatus(m, err) { statusEl.textContent = m || ''; statusEl.className = 'status' + (err ? ' err' : ''); }
  function location() { return [stateIn.value.trim(), distIn.value.trim()].filter(Boolean).join(', ') || null; }

  voice.addEventListener('change', async function () {
    voiceId = null; voiceStatus.textContent = '';
    var f = voice.files && voice.files[0];
    if (!f) return;
    if (f.size > 5 * 1024 * 1024) { voiceStatus.textContent = t('assist.voice.too_big'); voice.value = ''; return; }
    var type = (f.type || '').toLowerCase();
    if (type.indexOf('audio/') !== 0) { voiceStatus.textContent = t('assist.voice.bad_type'); voice.value = ''; return; }
    voiceStatus.textContent = t('common.working');
    try {
      var r = await SD.api('/api/voice-note', { method: 'POST', raw: true, body: f, contentType: type });
      voiceId = r.voice_note_id;
      voiceStatus.textContent = t('assist.voice.ok', { kb: Math.round(r.bytes / 1024) });
    } catch (e) { voiceStatus.textContent = e.message; voice.value = ''; }
  });

  async function analyze(clarify) {
    var text = ta.value.trim();
    if (!text) { setStatus(t('err.empty'), true); ta.focus(); return; }
    if (busy) return;
    busy = true; setStatus(t('common.working'));
    var payload = { text: text, lang_hint: sel.value === 'auto' ? null : sel.value, ui_lang: SD.ui, channel: 'assisted' };
    if (clarify) payload.clarify_answer = clarify;
    try {
      last = await SD.api('/api/analyze', { method: 'POST', body: payload });
      lastText = text; complaintId = null;
      SDDoors.render(last, body, { onClarify: function (a) { analyze(a); }, onChangeLang: function () { sel.focus(); } });
      saveBtn.disabled = false; printBtn.disabled = false;
      setStatus(t('assist.analyzed'));
    } catch (e) { setStatus(e.message, true); } finally { busy = false; }
  }

  async function save() {
    if (!last || saveBtn.disabled) return;
    saveBtn.disabled = true; setStatus(t('common.working'));
    try {
      var r = await SD.api('/api/complaints', { method: 'POST', body: {
        text: lastText, lang_hint: sel.value === 'auto' ? null : sel.value, ui_lang: SD.ui, channel: 'assisted',
        complainant_ref: $('ref').value.trim() || null, location: location(), result_id: last.id, voice_note_id: voiceId } });
      complaintId = r.complaint_id;
      var msg = t('assist.saved', { id: r.complaint_id });
      if (r.repeats) msg += ' ' + t('assist.saved_repeat', { n: r.repeats + 1 });
      if (r.duplicates) msg += ' ' + t('assist.saved_dup', { n: r.duplicates });
      setStatus(msg);
    } catch (e) { setStatus(e.message, true); saveBtn.disabled = false; }
  }
  function printSlip() {
    if (!last) return;
    SDDoors.buildSlip(last, slip, { bilingual: true, complaintId: complaintId });
    window.print();
  }
  function clearAll() {
    form.reset(); last = null; voiceId = null; complaintId = null; lastText = '';
    saveBtn.disabled = true; printBtn.disabled = true; voiceStatus.textContent = '';
    SD.clear(body).appendChild(SD.el('p', { class: 'muted', text: t('assist.results.empty') }));
    $('count').textContent = '0'; setStatus(t('assist.cleared')); $('ref').focus();
  }

  form.addEventListener('submit', function (e) { e.preventDefault(); analyze(null); });
  saveBtn.addEventListener('click', save);
  printBtn.addEventListener('click', printSlip);
  $('clear').addEventListener('click', clearAll);
  document.addEventListener('keydown', function (e) {
    var mod = e.ctrlKey || e.metaKey;
    if (mod && e.key === 'Enter') { e.preventDefault(); analyze(null); }
    else if (mod && (e.key === 's' || e.key === 'S')) { e.preventDefault(); save(); }
    else if (mod && (e.key === 'p' || e.key === 'P') && last) { e.preventDefault(); printSlip(); }
    else if (e.key === 'Escape') { var n = Date.now(); if (n - lastEsc < 600) clearAll(); lastEsc = n; }
  });
})();
