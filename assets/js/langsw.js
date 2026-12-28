/* Language button in the header of every Thai page (owner 28 Dec 2026): a globe (+ "TH" from 400px up) that opens a list: ไทย · English · 日本語 · မြန်မာ · 简体中文 · हिन्दी.
   A Thai page that has a translated twin (home, courses, shop) goes to that twin; any other page goes to the home page of the chosen language.
   Built here (not in each page's HTML) so the pages keep their size limits; its CSS travels with it. Keeps and sends nothing.
   Escape or a click outside closes the list; opening it closes the phone menu. Every element is made with createElement/textContent. */
(function () {
  var top = document.querySelector('header.top'), mem = top && top.querySelector('a.btn.mem');
  if (!top || !mem || document.querySelector('.lgs')) return;

  var TWIN = { '/': '/', '/courses/': '/courses/', '/shop/': '/shop/' };
  var LANGS = [['th', 'ไทย'], ['en', 'English'], ['ja', '日本語'], ['my', 'မြန်မာ'], ['zh', '简体中文', 'zh-Hans'], ['hi', 'हिन्दी']];
  var here = TWIN[location.pathname] || '';   // '' = no twin: go to the language's home page
  var LABEL = 'เปลี่ยนภาษา · Change language';

  var css = document.createElement('style');
  css.textContent =
    '.lgs{position:relative;flex:none}' +
    '.lgs>summary{list-style:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:44px;min-height:44px;padding:0 10px;border:1.5px solid var(--lab-line,#E6E3DA);border-radius:var(--radius-pill,999px);background:#fff;color:var(--text-primary,#0F0F0F);font:700 14px/1 var(--font-family-display,inherit);cursor:pointer}' +
    '.lgs>summary::-webkit-details-marker{display:none}' +
    '.lgs>summary:hover,.lgs[open]>summary{border-color:var(--text-primary,#0F0F0F)}' +
    '.lgs>summary:focus-visible,.lgp a:focus-visible{outline:3px solid var(--brand-base,#D7282F);outline-offset:2px}' +
    '.lgs svg{flex:none;width:20px;height:20px}' +
    '.lgp{position:absolute;right:0;top:calc(100% + 8px);z-index:50;display:grid;min-width:200px;padding:6px;border:1px solid var(--lab-line,#E6E3DA);border-radius:14px;background:#fff;box-shadow:0 18px 30px rgba(15,15,15,.14)}' +
    '.lgp a{display:flex;align-items:center;justify-content:space-between;gap:16px;min-height:48px;padding:0 14px;border-radius:10px;color:var(--text-primary,#0F0F0F);text-decoration:none;font:600 16px/1.6 var(--font-family-display,inherit)}' +
    '.lgp a:hover{background:var(--lab-tint,#FBEAEA)}' +
    '.lgp a[aria-current]{font-weight:800}' +
    '.lgp a[aria-current]::after{content:"";width:8px;height:14px;margin:-3px 4px 0 0;border:solid var(--brand-base,#D7282F);border-width:0 3px 3px 0;transform:rotate(45deg)}' +
    '@media (max-width:399px){.lgs .lc{display:none}.lgs>summary{padding:0}}' +   /* narrowest phones: the globe alone, so the Login button is not squeezed */
    '@media (min-width:960px){.top>.lgs{margin-left:4px}.lgp{min-width:220px}}';
  document.head.appendChild(css);

  var NS = 'http://www.w3.org/2000/svg';
  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text) e.textContent = text;
    return e;
  }
  function globe() {
    var s = document.createElementNS(NS, 'svg'), c = document.createElementNS(NS, 'circle'), p = document.createElementNS(NS, 'path');
    [['viewBox', '0 0 24 24'], ['fill', 'none'], ['stroke', 'currentColor'], ['stroke-width', '1.8'], ['stroke-linecap', 'round'], ['aria-hidden', 'true']].forEach(function (a) { s.setAttribute(a[0], a[1]); });
    c.setAttribute('cx', '12'); c.setAttribute('cy', '12'); c.setAttribute('r', '9');
    p.setAttribute('d', 'M3 12h18M12 3c2.6 2.5 3.9 5.5 3.9 9s-1.3 6.5-3.9 9c-2.6-2.5-3.9-5.5-3.9-9S9.4 5.5 12 3z');
    s.appendChild(c); s.appendChild(p);
    return s;
  }

  var d = el('details', { 'class': 'lgs' }), sum = el('summary', { 'aria-label': LABEL });
  sum.appendChild(globe());
  sum.appendChild(el('span', { 'class': 'lc', 'aria-hidden': 'true' }, 'TH'));
  d.appendChild(sum);
  var panel = el('div', { 'class': 'lgp', role: 'group', 'aria-label': LABEL });
  LANGS.forEach(function (l) {
    var href = l[0] === 'th' ? location.pathname : '/' + l[0] + (here || '/');
    var a = el('a', { href: href, lang: l[2] || l[0] }, l[1]);
    if (l[0] === 'th') a.setAttribute('aria-current', 'true');
    panel.appendChild(a);
  });
  d.appendChild(panel);
  mem.insertAdjacentElement('afterend', d);

  var m = top.querySelector('details.mnav');
  document.addEventListener('click', function (e) { if (d.open && !d.contains(e.target)) d.open = false; });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && d.open) { d.open = false; sum.focus(); }
  });
  d.addEventListener('toggle', function () { if (d.open && m) m.open = false; });
  if (m) m.addEventListener('toggle', function () { if (m.open) d.open = false; });
})();
