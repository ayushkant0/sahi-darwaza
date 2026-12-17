/* Sahi Darwaza: static REPLAY demo.
 * The pages are the real app's pages. This file replaces SD.api() with a lookup into responses that the
 * real engine (Param 2 Embedding, open weights) produced for a fixed list of example complaints
 * (recorded by scripts/build_replay.py). Nothing here calls a model or a server. */
(function () {
  'use strict';
  var SD = window.SD;
  if (!SD) return;
  var DATA = null;
  var ready = fetch('/replay/data.json').then(function (r) { return r.json(); }).then(function (d) { DATA = d; return d; });

  // ?ui=hi / ?ui=en switches to the pre-rendered page in that language.
  var want = new URLSearchParams(location.search).get('ui');
  var path = location.pathname === '/' ? '/index.html' : location.pathname;
  var isHi = /\.hi\.html$/.test(path);
  if (want === 'hi' && !isHi) { location.replace(path.replace(/\.html$/, '.hi.html')); return; }
  if (want === 'en' && isHi) { location.replace(path.replace(/\.hi\.html$/, '.html')); return; }

  function err(status, msg) { var e = new Error(msg); e.status = status; e.data = { error: msg }; return e; }
  function key(text, ui, clarify) { return ui + '|' + (clarify ? (clarify.door || 'none') : '') + '|' + text.trim(); }

  SD.api = async function (path, opts) {
    opts = opts || {};
    await ready;
    var method = (opts.method || 'GET').toUpperCase();
    var p = path.split('?')[0];
    if (method === 'POST' && p === '/api/analyze') {
      var b = opts.body || {};
      var hit = DATA.analyze[key(b.text || '', b.ui_lang || SD.ui, b.clarify_answer)] ||
                DATA.analyze[key(b.text || '', 'en', b.clarify_answer)];
      if (hit) return JSON.parse(JSON.stringify(hit));
      throw err(404, SD.ui === 'hi'
        ? 'यह रीप्ले डेमो है: ऊपर दी गई सूची से कोई उदाहरण चुनें। अपना टेक्स्ट लिखने के लिए लाइव ऐप चलाएँ (README देखें)।'
        : 'This is the replay demo: pick an example from the list at the top. To type your own text, run the live app (see the README).');
    }
    if (method === 'POST' && p === '/api/desk/login') return { ok: true, open: true };
    if (method === 'POST') throw err(403, SD.ui === 'hi' ? 'रीप्ले डेमो में सहेजना बंद है।' : 'Saving is switched off in the replay demo.');
    if (p === '/api/inbox') {
      var q = new URLSearchParams(path.split('?')[1] || '');
      var st = q.get('status'), door = q.get('door');
      var items = DATA.get['/api/inbox'].items.filter(function (x) {
        var okDoor = !door || x.door_id === door || (x.doors || []).indexOf(door) >= 0;
        var okSt = !st || (st === 'open' ? x.status !== 'resolved' : x.status === st);
        return okDoor && okSt;
      });
      var out = JSON.parse(JSON.stringify(DATA.get['/api/inbox'])); out.items = items; out.count = items.length; return out;
    }
    var got = DATA.get[path] || DATA.get[p];
    if (got !== undefined) return JSON.parse(JSON.stringify(got));
    throw err(404, 'not in the replay recording: ' + p);
  };

  // A bar with the recorded examples: click one to fill the complaint box and run it.
  function bar() {
    var box = document.getElementById('text');
    var go = document.getElementById('go');
    var wrap = document.createElement('div');
    wrap.className = 'replay-bar';
    wrap.setAttribute('role', 'region');
    var h = document.createElement('p');
    var pickTxt = (box && go) ? (SD.ui === 'hi' ? ' एक उदाहरण चुनें:' : ' Pick an example:') : '';
    h.textContent = (SD.ui === 'hi'
      ? 'रीप्ले डेमो: असली इंजन (Param 2 Embedding) के रिकॉर्ड किए गए जवाब।'
      : 'Replay demo: recorded answers from the real engine (Param 2 Embedding).') + pickTxt;
    wrap.appendChild(h);
    if (box && go) {
      var sel = document.createElement('select');
      sel.setAttribute('aria-label', 'example complaint');
      var o0 = document.createElement('option'); o0.textContent = '…'; o0.value = ''; sel.appendChild(o0);
      ready.then(function (d) {
        d.examples.forEach(function (ex) {
          var o = document.createElement('option'); o.value = ex.text;
          o.textContent = '[' + ex.label + '] ' + (ex.text.length > 90 ? ex.text.slice(0, 88) + '…' : ex.text);
          sel.appendChild(o);
        });
      });
      sel.addEventListener('change', function () {
        if (!sel.value) return;
        box.value = sel.value;
        box.dispatchEvent(new Event('input', { bubbles: true }));
        go.click();
      });
      wrap.appendChild(sel);
    } else {
      var n = document.createElement('p'); n.className = 'small';
      n.textContent = SD.ui === 'hi' ? 'डेस्क, रडार और IVR सिंथेटिक डेमो डेटा दिखाते हैं।' : 'Desk, radar and IVR show the synthetic demo data, as recorded.';
      wrap.appendChild(n);
    }
    var main = document.querySelector('main') || document.body;
    main.insertBefore(wrap, main.firstChild);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bar); else bar();
})();
