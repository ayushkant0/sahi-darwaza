/* Shared helpers. All user/server text goes into the DOM via textContent (never as HTML markup). */
(function () {
  'use strict';
  var boot = {};
  try { boot = JSON.parse(document.getElementById('boot').textContent); } catch (e) { boot = {}; }
  var S = boot.strings || {};
  var UI = boot.ui || 'en';
  var ICONS = ['money', 'threat', 'online', 'missing', 'home', 'work', 'shop', 'govt', 'civic', 'family', 'shield', 'info', 'phone', 'door'];

  function t(key, vars) {
    var s = Object.prototype.hasOwnProperty.call(S, key) ? S[key] : key;
    if (vars) Object.keys(vars).forEach(function (k) { s = s.split('{' + k + '}').join(String(vars[k])); });
    return s;
  }
  function pick(x, lang) {
    if (x == null) return '';
    if (typeof x === 'object') return String(x[lang || UI] || x.en || x.hi || Object.values(x)[0] || '');
    return String(x);
  }
  function el(tag, attrs) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.slice(0, 2) === 'on' && typeof v === 'function') e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? '' : String(v));
    });
    for (var i = 2; i < arguments.length; i++) add(e, arguments[i]);
    return e;
  }
  function add(parent, c) {
    if (c == null || c === false) return;
    if (Array.isArray(c)) { c.forEach(function (x) { add(parent, x); }); return; }
    parent.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c);
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }
  function icon(name, cls) {
    var ns = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'ico' + (cls ? ' ' + cls : ''));
    svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
    var use = document.createElementNS(ns, 'use');
    use.setAttribute('href', '/static/img/icons.svg#' + (ICONS.indexOf(name) >= 0 ? name : 'door'));
    svg.appendChild(use);
    return svg;
  }
  function safeUrl(u) { return (typeof u === 'string' && /^https?:\/\/[^\s"'<>]+$/i.test(u)) ? u : null; }
  function telHref(n) { var d = String(n || '').replace(/[^0-9+]/g, ''); return d ? 'tel:' + d : null; }

  async function api(path, opts) {
    opts = opts || {};
    var init = { method: opts.method || 'GET', credentials: 'same-origin', headers: {} };
    if (opts.body !== undefined) {
      if (opts.raw) { init.body = opts.body; init.headers['Content-Type'] = opts.contentType; }
      else { init.body = JSON.stringify(opts.body); init.headers['Content-Type'] = 'application/json'; }
    }
    var r;
    try { r = await fetch(path, init); } catch (e) { var ne = new Error(t('err.network')); ne.status = 0; throw ne; }
    var data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) {
      var msg = (data && data.error) || ('HTTP ' + r.status);
      if (r.status === 429) msg = t('err.rate');
      if (r.status === 422) msg = t('err.invalid');
      var err = new Error(msg); err.status = r.status; err.data = data; throw err;
    }
    return data;
  }

  function langName(code) {
    var l = (boot.input_langs || []).filter(function (x) { return x.code === code; })[0];
    if (!l) return code || '?';
    return l.autonym === l.en ? l.en : l.autonym + ' (' + l.en + ')';
  }
  function fillLangSelect(sel, withAuto) {
    if (withAuto) sel.appendChild(el('option', { value: 'auto', text: t('lang.auto') }));
    (boot.input_langs || []).forEach(function (l) {
      sel.appendChild(el('option', { value: l.code, lang: l.code === 'hi-Latn' ? 'hi-Latn' : l.code, text: l.autonym === l.en ? l.en : l.autonym + ' · ' + l.en }));
    });
  }
  function segs(parent, list) {
    (list || []).forEach(function (s) {
      var href = s.href && (safeUrl(s.href) || (/^tel:/.test(s.href) ? s.href : null));
      if (href) parent.appendChild(el('a', { href: href, rel: 'noopener noreferrer', target: /^https?:/.test(href) ? '_blank' : null, text: s.t }));
      else if (s.b) parent.appendChild(el('strong', { text: s.t }));
      else parent.appendChild(document.createTextNode(s.t));
    });
    return parent;
  }
  function renderBlocks(blocks) {
    var box = el('div', { class: 'cardbody' });
    (blocks || []).forEach(function (b) {
      if (b.type === 'h') box.appendChild(segs(el(b.level <= 2 ? 'h3' : 'h4'), b.segs));
      else if (b.type === 'ul' || b.type === 'ol') {
        var l = el(b.type);
        b.items.forEach(function (it) { l.appendChild(segs(el('li'), it)); });
        box.appendChild(l);
      } else box.appendChild(segs(el('p'), b.segs));
    });
    return box;
  }
  function ageText(h) {
    if (h == null) return '?';
    if (h < 1) return t('age.min', { n: Math.max(1, Math.round(h * 60)) });
    if (h < 48) return t('age.h', { n: Math.round(h) });
    return t('age.d', { n: Math.round(h / 24) });
  }

  window.SD = { boot: boot, ui: UI, t: t, pick: pick, el: el, add: add, clear: clear, icon: icon, api: api, safeUrl: safeUrl,
    telHref: telHref, langName: langName, fillLangSelect: fillLangSelect, renderBlocks: renderBlocks, ageText: ageText };
})();
