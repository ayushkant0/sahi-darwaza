/* Desk console: sorted inbox, link badges, meaning bridge, override (learning loop), status workflow. */
(function () {
  'use strict';
  var SD = window.SD, el = SD.el, t = SD.t;
  var $ = function (id) { return document.getElementById(id); };
  var tbody = document.querySelector('#inbox tbody'), detail = $('detail');
  var doors = [], doorIndex = {}, selected = null;
  var STATUSES = ['new', 'acknowledged', 'in_progress', 'referred', 'resolved', 'closed'];

  function showDesk() { $('login').hidden = true; $('desk').hidden = false; init(); }
  if (SD.boot.desk_locked) { $('login').hidden = false; } else { showDesk(); }
  $('login').addEventListener('submit', async function (e) {
    e.preventDefault();
    try { await SD.api('/api/desk/login', { method: 'POST', body: { pin: $('pin').value } }); showDesk(); }
    catch (err) { $('login-msg').textContent = err.status === 401 ? t('desk.login.bad') : err.message; }
  });

  async function init() {
    try {
      var d = await SD.api('/api/doors');
      doors = d.doors || [];
      doors.forEach(function (x) { doorIndex[x.id] = x; });
      var f = $('f-door');
      doors.forEach(function (x) { f.appendChild(el('option', { value: x.id, text: SD.pick(x.name) })); });
      f.appendChild(el('option', { value: '_unmatched', text: t('desk.unmatched') }));
    } catch (e) { /* inbox still loads */ }
    ['f-door', 'f-urg', 'f-status'].forEach(function (id) { $(id).addEventListener('change', load); });
    $('f-olang').value = SD.ui;
    $('f-olang').addEventListener('change', function () { if (selected) open(selected); });
    $('refresh').addEventListener('click', load);
    load();
  }

  function flags(b, synthetic) {
    var out = [];
    if (b.repeat) out.push(el('span', { class: 'flag repeat', text: t('flag.repeat', { n: b.repeat }) }));
    if (b.duplicate) out.push(el('span', { class: 'flag dup', text: t('flag.dup', { n: b.duplicate }) }));
    if (b.campaign) out.push(el('span', { class: 'flag camp', text: t('flag.campaign', { id: b.campaign }) }));
    if (b.sensitive) out.push(el('span', { class: 'flag sens', text: t('flag.sensitive') }));
    if (b.escalate) out.push(el('span', { class: 'flag esc', text: t('flag.escalate') }));
    if (synthetic) out.push(el('span', { class: 'flag syn', text: t('flag.synthetic') }));
    return out;
  }

  async function load() {
    var q = new URLSearchParams();
    if ($('f-door').value) q.set('door', $('f-door').value);
    if ($('f-urg').value) q.set('urgency', $('f-urg').value);
    if ($('f-status').value) q.set('status', $('f-status').value);
    q.set('ui', SD.ui);
    try {
      var d = await SD.api('/api/inbox?' + q.toString());
      SD.clear(tbody);
      d.items.forEach(function (r) {
        var tr = el('tr', { tabindex: '0', 'data-id': r.id, 'aria-selected': String(r.id === selected) },
          el('td', null, el('span', { class: 'urg urg-' + r.urgency, title: t('urgency.' + r.urgency), text: r.urgency })),
          el('td', null, el('strong', { text: r.door_name || t('desk.unmatched') }), el('span', { class: 'snip', dir: 'auto', text: r.badges.sensitive ? t('desk.masked_sensitive') : r.snippet })),
          el('td', { text: r.lang_label ? r.lang_label.en : r.lang }),
          el('td', { text: SD.ageText(r.age_hours) }),
          el('td', null, flags(r.badges || {}, r.synthetic)),
          el('td', { text: t('status.' + r.status) }));
        tbody.appendChild(tr);
      });
      $('inbox-summary').textContent = t('desk.summary', { n: d.count, total: d.total });
    } catch (e) {
      if (e.status === 401) { $('desk').hidden = true; $('login').hidden = false; return; }
      $('inbox-summary').textContent = e.message;
    }
  }
  tbody.addEventListener('click', function (e) { var tr = e.target.closest('tr[data-id]'); if (tr) open(tr.getAttribute('data-id')); });
  tbody.addEventListener('keydown', function (e) {
    var tr = e.target.closest('tr[data-id]');
    if (!tr) return;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(tr.getAttribute('data-id')); }
    else if (e.key === 'ArrowDown' && tr.nextElementSibling) { e.preventDefault(); tr.nextElementSibling.focus(); }
    else if (e.key === 'ArrowUp' && tr.previousElementSibling) { e.preventDefault(); tr.previousElementSibling.focus(); }
  });

  function dl(pairs) {
    var d = el('dl');
    pairs.forEach(function (p) { if (p[1] == null || p[1] === '' || (Array.isArray(p[1]) && !p[1].length)) return; d.appendChild(el('dt', { text: p[0] })); d.appendChild(el('dd', { dir: 'auto', text: Array.isArray(p[1]) ? p[1].join(', ') : String(p[1]) })); });
    return d;
  }

  async function open(id) {
    selected = id;
    tbody.querySelectorAll('tr').forEach(function (tr) { tr.setAttribute('aria-selected', String(tr.getAttribute('data-id') === id)); });
    SD.clear(detail).appendChild(el('p', { class: 'muted', text: t('common.loading') }));
    var c;
    try { c = await SD.api('/api/complaint/' + encodeURIComponent(id) + '?officer_lang=' + $('f-olang').value + '&ui=' + SD.ui); }
    catch (e) { SD.clear(detail).appendChild(el('p', { class: 'error', text: e.message })); return; }
    SD.clear(detail);
    detail.appendChild(el('h2', { text: t('desk.detail.h', { id: c.id }) }));
    detail.appendChild(el('p', null, flags({ sensitive: c.sensitive, escalate: c.escalate }, c.synthetic)));
    detail.appendChild(el('div', { class: 'complaint-text', dir: 'auto', lang: c.lang || null, text: c.text_masked }));
    detail.appendChild(el('p', { class: 'small muted', text: t('desk.masked_note') }));
    detail.appendChild(dl([[t('desk.col.door'), c.door_name || t('desk.unmatched')], [t('desk.col.lang'), c.lang_label ? c.lang_label.autonym + ' · ' + c.lang_label.en : c.lang],
      [t('desk.col.urgency'), c.urgency + ' · ' + t('urgency.' + c.urgency)], [t('desk.urgency_reasons'), c.urgency_reasons],
      [t('desk.col.age'), SD.ageText(c.age_hours)], [t('desk.location'), c.location]]));

    // meaning bridge
    var b = c.bridge || {};
    var br = el('section', { class: 'bridge' }, el('h3', { text: t('bridge.h', { lang: b.officer_lang === 'hi' ? 'हिंदी' : 'English' }) }),
      el('p', { class: 'small muted', text: t('bridge.p') }));
    if (b.transliteration) {
      br.appendChild(el('h4', { text: t('bridge.translit') }));
      br.appendChild(el('div', { class: 'translit', lang: b.officer_lang, text: b.transliteration }));
    }
    if ((b.examples || []).length) {
      br.appendChild(el('h4', { text: b.source === 'typical' ? t('bridge.typical') : t('bridge.nearest') }));
      var ul = el('ul', { class: 'reasons' });
      b.examples.forEach(function (x) { ul.appendChild(el('li', null, el('q', { dir: 'auto', text: x.text || '' }), x.score != null ? el('span', { class: 'meta', text: t('why.score', { score: Number(x.score).toFixed(2) }) }) : null)); });
      br.appendChild(ul);
    }
    var ent = c.entities || {}, ek = Object.keys(ent);
    if (ek.length) { br.appendChild(el('h4', { text: t('bridge.entities') })); br.appendChild(dl(ek.map(function (k) { return [t('ent.' + k), ent[k].map(function (v) { return typeof v === 'object' ? JSON.stringify(v) : String(v); })]; }))); }
    detail.appendChild(br);

    if ((c.reasons || []).length) {
      var why = el('details', { class: 'why' }, el('summary', { text: t('why.title') }));
      var rl = el('ul', { class: 'reasons' });
      c.reasons.forEach(function (r) { rl.appendChild(el('li', null, el('span', { dir: 'auto', text: r.text || '' }), el('span', { class: 'meta', text: (r.kind || '') + (r.lang ? ' · ' + SD.langName(r.lang) : '') + (r.score != null ? ' · ' + Number(r.score).toFixed(2) : '') }))); });
      why.appendChild(rl); detail.appendChild(why);
    }
    if (c.voice_note_id) {
      detail.appendChild(el('h3', { text: t('desk.voice') }));
      detail.appendChild(el('audio', { controls: true, preload: 'none', src: '/api/voice-note/' + encodeURIComponent(c.voice_note_id) }));
      detail.appendChild(el('p', { class: 'small muted', text: t('desk.voice_note') }));
    }

    // linked
    var L = c.linked || {};
    detail.appendChild(el('h3', { text: t('desk.linked') }));
    var ll = el('ul');
    (L.repeats || []).forEach(function (r) { ll.appendChild(el('li', null, el('span', { class: 'flag repeat', text: t('flag.repeat_one') }), ' ', linkTo(r.complaint_id || r.id), ' ', r.ts ? String(r.ts).slice(0, 10) : '')); });
    (L.duplicates || []).forEach(function (r) { ll.appendChild(el('li', null, el('span', { class: 'flag dup', text: t('flag.dup_one') }), ' ', linkTo(r.complaint_id || r.id))); });
    if (L.campaign) ll.appendChild(el('li', null, el('span', { class: 'flag camp', text: t('flag.campaign', { id: L.campaign.id }) }), ' ',
      t('desk.campaign_line', { n: L.campaign.victims, langs: (L.campaign.languages || []).join(', '), states: (L.campaign.states || []).join(', ') }),
      ' ', el('span', { class: 'small muted', text: (L.campaign.evidence || []).join(' · ') })));
    if (!ll.childNodes.length) ll.appendChild(el('li', { class: 'muted', text: t('desk.linked.none') }));
    detail.appendChild(ll);

    // override + status
    var ov = el('select', { id: 'ov-door' });
    doors.forEach(function (x) { ov.appendChild(el('option', { value: x.id, text: SD.pick(x.name), selected: x.id === c.door_id })); });
    var msg = el('p', { class: 'small', role: 'status' });
    detail.appendChild(el('h3', { text: t('desk.actions') }));
    detail.appendChild(el('div', { class: 'inline-form' },
      el('div', { class: 'field' }, el('label', { for: 'ov-door', text: t('desk.override') }), ov),
      el('button', { type: 'button', class: 'btn', text: t('desk.override.go'), onclick: async function () {
        try { var r = await SD.api('/api/override', { method: 'POST', body: { complaint_id: c.id, door_id: ov.value } }); msg.textContent = r.unchanged ? t('desk.unchanged') : (r.learned ? t('desk.override.learned') : t('desk.override.done')); load(); open(c.id); }
        catch (e) { msg.textContent = e.message; } } })));
    var st = el('select', { id: 'st-sel' });
    STATUSES.forEach(function (s) { st.appendChild(el('option', { value: s, text: t('status.' + s), selected: s === c.status })); });
    detail.appendChild(el('div', { class: 'inline-form' },
      el('div', { class: 'field' }, el('label', { for: 'st-sel', text: t('desk.status') }), st),
      el('button', { type: 'button', class: 'btn', text: t('desk.status.go'), onclick: async function () {
        try { await SD.api('/api/status', { method: 'POST', body: { complaint_id: c.id, status: st.value } }); msg.textContent = t('desk.status.done'); load(); open(c.id); }
        catch (e) { msg.textContent = e.message; } } })));
    detail.appendChild(msg);
    if ((c.audit || []).length) {
      detail.appendChild(el('h3', { text: t('desk.audit') }));
      var al = el('ul', { class: 'audit' });
      c.audit.forEach(function (a) { al.appendChild(el('li', { text: String(a.ts).slice(0, 19).replace('T', ' ') + ' · ' + a.action + (a.door_to ? ' → ' + a.door_to : '') + (a.status_to ? ' → ' + a.status_to : '') })); });
      detail.appendChild(al);
    }
    detail.focus();
  }
  function linkTo(id) { return el('button', { type: 'button', class: 'linkbtn', text: id, onclick: function () { open(id); } }); }
})();
