/* Result renderer shared by the citizen page and assisted intake. Builds DOM with textContent only. */
(function () {
  'use strict';
  var SD = window.SD, el = SD.el, t = SD.t, pick = SD.pick;

  function callBtn(h, cls) {
    var href = SD.telHref(h.number);
    if (!href) return null;
    return el('a', { class: 'call ' + (cls || 'calm'), href: href },
      el('span', { class: 'num', text: h.number }), el('span', { class: 'lbl', text: pick(h.name) }));
  }
  function callRow(list, cls) {
    var row = el('div', { class: 'callrow' });
    (list || []).forEach(function (h) { var b = callBtn(h, cls); if (b) row.appendChild(b); });
    return row.childNodes.length ? row : null;
  }
  function doorName(res, id) {
    var m = (res.door_meta || {})[id];
    return (m && pick(m.name)) || id;
  }

  function crisisBanner(c) {
    return el('section', { class: 'banner crisis', role: 'alert' },
      el('h2', { text: t('crisis.title') }),
      el('p', { text: pick(c.banner) || t('crisis.default') }),
      callRow(c.helplines && c.helplines.length ? c.helplines : [{ number: '112', name: t('helpline.112') }], 'danger'));
  }
  function goldenBanner() {
    return el('section', { class: 'banner golden', role: 'alert' },
      el('h2', { text: t('golden.title') }),
      el('p', { text: t('golden.p') }),
      callRow([{ number: '1930', name: t('golden.call_label') }], 'gold'),
      el('ol', null, el('li', { text: t('golden.step1') }), el('li', { text: t('golden.step2') }),
        el('li', { text: t('golden.step3') }), el('li', { text: t('golden.step4') })),
      el('p', null, el('a', { href: 'https://cybercrime.gov.in', rel: 'noopener noreferrer', target: '_blank', text: t('golden.portal') })));
  }

  function reasonItem(r) {
    var li = el('li');
    if (r.kind === 'example') {
      li.appendChild(el('q', { dir: 'auto', lang: r.lang || null, text: r.text || '' }));
      li.appendChild(el('span', { class: 'meta', text: t('why.example_meta', { lang: SD.langName(r.lang), score: r.score != null ? Number(r.score).toFixed(2) : '–' }) }));
    } else {
      li.appendChild(el('span', { text: (r.kind === 'mandate' ? t('why.mandate') + ' ' : r.kind === 'clause' ? t('why.clause') + ' ' : '') + (r.text || '') }));
      if (r.score != null) li.appendChild(el('span', { class: 'meta', text: t('why.score', { score: Number(r.score).toFixed(2) }) }));
    }
    return li;
  }

  function doorCard(hit, res, rank, opts) {
    var meta = (res.door_meta || {})[hit.door_id] || {};
    var name = hit.name || pick(meta.name) || hit.door_id;
    var card = el('article', { class: 'card door rank-' + rank, 'aria-label': name });
    var conf = hit.confidence || 'low';
    card.appendChild(el('div', { class: 'door-head' }, SD.icon(meta.icon || 'door'),
      el('div', null,
        el('h3', { class: 'door-title', text: (rank === 1 ? t('door.best') + ' ' : '') + name }),
        el('p', { class: 'door-sub' },
          el('span', { class: 'badge ' + conf, text: t('conf.' + conf) }), ' ',
          el('span', { class: 'badge ' + (meta.police_side ? 'police' : 'civil'), text: meta.police_side ? t('door.police') : t('door.notpolice') })))));
    var row = callRow(hit.helplines);
    if (row) card.appendChild(row);
    var portals = (hit.portals || []).filter(function (p) { return SD.safeUrl(p.url); });
    if (portals.length) {
      var ul = el('ul', { class: 'portals' });
      portals.forEach(function (p) { ul.appendChild(el('li', null, el('a', { href: p.url, rel: 'noopener noreferrer', target: '_blank', text: pick(p.name) || p.url }))); });
      card.appendChild(ul);
    }
    if (hit.reasons && hit.reasons.length) {
      var why = el('details', { class: 'why' }, el('summary', { text: t('why.title') }));
      var list = el('ul', { class: 'reasons' });
      hit.reasons.slice(0, 5).forEach(function (r) { list.appendChild(reasonItem(r)); });
      why.appendChild(list);
      card.appendChild(why);
    }
    var rights = el('details', { class: 'rights' }, el('summary', { text: t('rights.title') }));
    var body = el('div', null, el('p', { class: 'muted small', text: t('common.loading') }));
    rights.appendChild(body);
    var loaded = false;
    rights.addEventListener('toggle', function () {
      if (!rights.open || loaded) return;
      loaded = true;
      SD.api('/api/card/' + encodeURIComponent(hit.door_id) + '/' + SD.ui).then(function (c) {
        SD.clear(body);
        if (!c.blocks || !c.blocks.length) { body.appendChild(el('p', { class: 'muted', text: t('rights.missing') })); return; }
        if (c.fallback) body.appendChild(el('p', { class: 'small muted', text: t('rights.fallback') }));
        body.appendChild(SD.renderBlocks(c.blocks));
      }).catch(function (e) { SD.clear(body).appendChild(el('p', { class: 'error', text: e.message })); loaded = false; });
    });
    card.appendChild(rights);
    return card;
  }

  /* opts: {onClarify(answer), onChangeLang(), pickedCat, catDoors:{cat:[ids]}} */
  function render(res, box, opts) {
    opts = opts || {};
    SD.clear(box);
    if (res.is_mock) box.appendChild(el('p', { class: 'banner sensitive small', text: t('mock.result') }));
    (res.crisis || []).forEach(function (c) { box.appendChild(crisisBanner(c)); });
    if (res.golden_hour) box.appendChild(goldenBanner());
    var ll = res.lang_label || {};
    var det = el('p', { class: 'detected' }, el('span', { text: t('detected', { lang: ll.autonym && ll.autonym !== ll.en ? ll.autonym + ' (' + ll.en + ')' : (ll.en || '?') }) }));
    if (opts.onChangeLang) det.appendChild(el('button', { type: 'button', class: 'linkbtn', text: t('detected.change'), onclick: opts.onChangeLang }));
    box.appendChild(det);
    if (res.escalate_above_station) box.appendChild(el('section', { class: 'banner escalate' }, el('h3', { text: t('escalate.title') }), el('p', { text: t('escalate.p') })));
    if (res.sensitive) box.appendChild(el('section', { class: 'banner sensitive' }, el('p', { text: t('sensitive.p') })));
    if (res.urgency && res.urgency.level >= 2 && !(res.crisis || []).length)
      box.appendChild(el('p', { class: 'status', text: t('urgency.label') + ': ' + t('urgency.' + res.urgency.level) }));

    if (res.clarify && opts.onClarify) {
      var cq = el('section', { class: 'card clarify', 'aria-labelledby': 'cq-h' },
        el('h2', { id: 'cq-h', text: t('clarify.title') }), el('p', { class: 'big-label', text: pick(res.clarify.question) }));
      var opts2 = el('div', { class: 'opts' });
      (res.clarify.options || []).forEach(function (o) {
        opts2.appendChild(el('button', { type: 'button', class: 'btn big', text: pick(o.label),
          onclick: function () { opts.onClarify({ pair: res.clarify.pair, door: o.door || null }); } }));
      });
      cq.appendChild(opts2);
      box.appendChild(cq);
    }
    if (res.abstain && !(res.doors || []).length) {
      box.appendChild(el('section', { class: 'card' },
        el('h2', { text: t(res.abstain_reason === 'not_a_complaint' ? 'abstain.nac.title' : 'abstain.title') }),
        el('p', { text: t('abstain.reason.' + (res.abstain_reason || 'low_confidence')) === 'abstain.reason.' + (res.abstain_reason || 'low_confidence') ? t('abstain.p') : t('abstain.reason.' + res.abstain_reason) }),
        el('p', { text: t('abstain.fallback') }),
        callRow([{ number: '15100', name: t('helpline.15100') }, { number: '112', name: t('helpline.112') }])));
    }
    if ((res.doors || []).length) {
      box.appendChild(el('h2', { text: res.abstain ? t('doors.maybe') : t('doors.title') }));
      res.doors.slice(0, 3).forEach(function (d, i) { box.appendChild(doorCard(d, res, i + 1, opts)); });
    }
    if ((res.multi_door || []).length > 0) {
      var md = el('section', { class: 'card' }, el('h2', { text: t('multi.title') }), el('p', { class: 'small muted', text: t('multi.p') }));
      var ul = el('ul', { class: 'multi' });
      res.multi_door.forEach(function (m) {
        ul.appendChild(el('li', null, el('q', { dir: 'auto', text: m.clause || '' }), ' → ',
          el('strong', { text: (m.doors || []).map(function (id) { return doorName(res, id); }).join(', ') })));
      });
      md.appendChild(ul);
      box.appendChild(md);
    }
    if (opts.pickedCat && opts.catDoors) {
      var catIds = opts.catDoors[opts.pickedCat] || [];
      var shown = (res.doors || []).map(function (d) { return d.door_id; });
      if (catIds.length && !catIds.some(function (id) { return shown.indexOf(id) >= 0; }) && opts.doorIndex) {
        var hint = el('section', { class: 'card notice' }, el('p', { text: t('cat.also', { cat: t('cat.' + opts.pickedCat) }) }));
        var l2 = el('ul');
        catIds.forEach(function (id) { var d = opts.doorIndex[id]; if (d) l2.appendChild(el('li', { text: pick(d.name) })); });
        hint.appendChild(l2);
        box.appendChild(hint);
      }
    }
  }

  function zeroFirNeeded(res) {
    return (res.doors || []).some(function (d) { var m = (res.door_meta || {})[d.door_id]; return m && m.police_side; });
  }

  /* Printable slip. bilingual=true prints English and Hindi side by side. */
  function buildSlip(res, slip, opts) {
    opts = opts || {};
    var alt = SD.boot.strings_alt || {};
    var langs = opts.bilingual ? ['en', 'hi'] : [SD.ui];
    function T(key, lang) { return lang === SD.ui ? t(key) : (alt[key] || t(key)); }
    SD.clear(slip);
    slip.appendChild(el('h2', { text: 'सही दरवाज़ा · Sahi Darwaza — ' + langs.map(function (l) { return T('slip.title', l); }).join(' / ') }));
    slip.appendChild(el('p', { text: new Date().toLocaleString() + (opts.complaintId ? ' · ' + T('slip.ref', SD.ui) + ' ' + opts.complaintId : '') }));
    if (res.text_masked) slip.appendChild(el('div', { class: 'box', dir: 'auto', text: res.text_masked }));
    var two = el('div', { class: langs.length > 1 ? 'two' : '' });
    langs.forEach(function (lang) {
      var col = el('div', { lang: lang });
      col.appendChild(el('h3', { text: T('slip.doors', lang) }));
      var ol = el('ol');
      (res.doors || []).slice(0, 3).forEach(function (d) {
        var m = (res.door_meta || {})[d.door_id] || {};
        var li = el('li', null, el('strong', { text: pick(m.name, lang) || d.name || d.door_id }));
        (d.helplines || []).forEach(function (h) { li.appendChild(document.createTextNode(' · ' + pick(h.name, lang) + ': ' + h.number)); });
        (d.portals || []).forEach(function (p) { if (SD.safeUrl(p.url)) li.appendChild(document.createTextNode(' · ' + p.url)); });
        ol.appendChild(li);
      });
      (res.crisis || []).forEach(function (c) { (c.helplines || []).forEach(function (h) { ol.appendChild(el('li', { text: pick(h.name, lang) + ': ' + h.number })); }); });
      if (res.golden_hour) ol.appendChild(el('li', { text: T('slip.golden', lang) }));
      col.appendChild(ol);
      if (zeroFirNeeded(res)) {
        col.appendChild(el('h3', { text: T('slip.zerofir.h', lang) }));
        col.appendChild(el('p', { text: T('slip.zerofir.p', lang) }));
        col.appendChild(el('p', null, el('strong', { text: T('slip.show', lang) })));
      }
      col.appendChild(el('p', { class: 'small', text: T('common.not_legal_advice', lang) }));
      two.appendChild(col);
    });
    slip.appendChild(two);
  }

  function shareText(res) {
    var lines = ['Sahi Darwaza / सही दरवाज़ा'];
    (res.crisis || []).forEach(function (c) { (c.helplines || []).forEach(function (h) { lines.push(pick(h.name) + ': ' + h.number); }); });
    if (res.golden_hour) lines.push(t('slip.golden'));
    (res.doors || []).slice(0, 3).forEach(function (d, i) {
      var parts = [(i + 1) + '. ' + (d.name || d.door_id)];
      (d.helplines || []).forEach(function (h) { parts.push(h.number); });
      (d.portals || []).slice(0, 1).forEach(function (p) { if (SD.safeUrl(p.url)) parts.push(p.url); });
      lines.push(parts.join(' · '));
    });
    if (zeroFirNeeded(res)) lines.push(t('slip.zerofir.short'));
    lines.push(t('common.not_legal_advice_short'));
    return lines.join('\n').slice(0, 1500);
  }

  window.SDDoors = { render: render, buildSlip: buildSlip, shareText: shareText, callRow: callRow };
})();
