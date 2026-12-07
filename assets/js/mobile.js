/* Phones (≤760px): the home page's live parts, keyboard focus in sideways rows, and on /courses/ the folding and extra questions. (owner redesign Dec 2026): course details and the compare table start folded. The text stays in the page (desktop and search engines see all of it);
   these buttons and the folding only have an effect inside the ≤760px rules of assets/css/mobile.css. */
(function () {
  document.documentElement.classList.add('cfold');
  var phone = matchMedia('(max-width: 760px)');
  /* home: live prices and pictures of the featured models (phones: swipe; computers: one large + a row of buttons), the promotions-and-updates cards, and on phones the bottom bar's button following the section on screen.
     Prices and pictures come from web_products, promotions from bot_promotions (name + end date only), updates from /data/popup.json. A failed read hides what it would have filled. */
  var home = document.querySelector('.mhome'), started = false;
  var MONTH = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.'];
  var still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  function el(t, c, x) { var e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; }
  function dots(row, box) {   /* one mark per card; returns the function that lights the card in view */
    box.textContent = '';
    [].forEach.call(row.children, function () { box.appendChild(el('i')); });
    var mark = function () {
      var first = row.children[0]; if (!first || !phone.matches) return 0;
      var i = Math.round(row.scrollLeft / (first.offsetWidth + 12));
      if (row.scrollLeft + row.clientWidth >= row.scrollWidth - 4 && row.scrollLeft > 0) i = row.children.length - 1;
      [].forEach.call(row.children, function (n, k) { n.classList.toggle('on', k === i); });
      [].forEach.call(box.children, function (n, k) { n.classList.toggle('on', k === i); });
      return i;
    };
    mark();
    return mark;
  }
  function card(tag, title, line, cta, href, img, zoom) {
    var a = el('a', 'mnews'), pic = el('span', 'pic' + (zoom ? ' z' : '')), im = el('img'), t = el('span', 'txt');
    a.href = href; if (href.charAt(0) !== '/') a.rel = 'noopener';
    im.src = img; im.alt = ''; im.loading = 'lazy'; pic.appendChild(im);
    t.appendChild(el('em', '', tag)); t.appendChild(el('b', '', title)); t.appendChild(el('small', '', line)); t.appendChild(el('u', '', cta + ' ›'));
    a.appendChild(pic); a.appendChild(t); return a;
  }
  function picture(o) {
    var name = /^[A-Za-z0-9_-]{1,60}\.(webp|jpg|png)$/;
    if (!o || typeof o.img !== 'string' || !name.test(o.img)) return '';
    return '/assets/img/popup/' + (!still && typeof o.imgAnim === 'string' && name.test(o.imgAnim) ? o.imgAnim : o.img);
  }
  function start() {
    if (!home || started) return;
    started = true;
    var rest = home.dataset.rest, auth = { apikey: home.dataset.key, Authorization: 'Bearer ' + home.dataset.key };
    function json(url, opt) { return fetch(url, opt).then(function (r) { if (!r.ok) throw 0; return r.json(); }); }
    var stage = home.querySelector('.mstage'), sec = stage.parentNode, rail = home.querySelector('.mrail');
    var ids = [].map.call(stage.children, function (s) { return s.dataset.id; });
    var sm = dots(stage, sec.querySelector('.mticks'));
    stage.addEventListener('scroll', sm, { passive: true });
    json(rest + 'web_products?select=id,price,image_path&price=gt.0&id=in.(' + ids.join(',') + ')', { headers: auth }).then(function (rows) {
      [].slice.call(stage.children).forEach(function (s) {
        var p = rows.filter(function (r) { return r.id === s.dataset.id; })[0];
        var ok = p && Number(p.price) > 0 && typeof p.image_path === 'string' && /^[A-Za-z0-9._\/-]{5,200}$/.test(p.image_path) && p.image_path.indexOf('..') < 0;
        if (!ok) { s.remove(); return; }   /* no longer sold */
        s.querySelector('img').src = home.dataset.img + p.image_path;
        s.querySelector('.meta b').textContent = '฿' + Number(p.price).toLocaleString('en-US');
      });
      if (!stage.children.length) { sec.classList.add('noprice'); return; }
      sm = dots(stage, sec.querySelector('.mticks'));
      pickers();
    }).catch(function () { sec.classList.add('noprice'); });
    function pickers() {   /* computers: one button per model; the chosen one is shown large */
      var cards = [].slice.call(stage.children);
      function choose(i) {
        cards.forEach(function (s, k) { s.classList.toggle('pick', k === i); });
        [].forEach.call(rail.children, function (b, k) { b.setAttribute('aria-pressed', k === i ? 'true' : 'false'); });
      }
      cards.forEach(function (s, i) {
        var b = el('button'), im = el('img');
        b.type = 'button'; im.src = s.querySelector('img').src; im.alt = ''; b.appendChild(im);
        b.appendChild(el('b', '', s.querySelector('h2').textContent)); b.appendChild(el('span', '', s.querySelector('.meta b').textContent));
        b.addEventListener('click', function () { choose(i); });
        rail.appendChild(b);
      });
      choose(0);
    }

    var feed = home.querySelector('.mfeed'), marks = feed.nextElementSibling, pod = feed.querySelector('[data-pod]'), at = 0;
    var fm = dots(feed, marks);
    function redraw() { fm = dots(feed, marks); }
    var today = new Date(Date.now() + 7 * 3600000).toISOString().slice(0, 10);
    json('/data/popup.json', { cache: 'no-cache' }).catch(function () { return {}; }).then(function (cfg) {
      var images = cfg.promoImages || {};
      (Array.isArray(cfg.items) ? cfg.items : []).forEach(function (it) {   /* updates, after the podcast card */
        var title = it && typeof it.title === 'string' ? it.title.trim() : '', link = it && typeof it.link === 'string' ? it.link : '';
        if (!title || it.type === 'podcast' || it.desktopOnly === true || !picture(it)) return;
        if ((it.from && it.from > today) || (it.until && it.until < today)) return;
        if (link.charAt(0) !== '/' || link.charAt(1) === '/') return;
        var parts = title.split(' — ');
        feed.appendChild(card('อัปเดต', parts[0], parts.slice(1).join(' — '), String(it.cta || 'ดูเพิ่มเติม'), link, picture(it), true));
      });
      redraw();
      if (cfg.autoPromotions === false) return;
      auth['Content-Type'] = 'application/json';
      return json(rest + 'rpc/bot_promotions', { method: 'POST', headers: auth, body: '{}' }).then(function (list) {   /* promotions, before the podcast card */
        (Array.isArray(list) ? list : []).slice(0, 3).forEach(function (p) {
          var name = p && typeof p.name === 'string' ? p.name.trim() : '';
          if (!name || name.length > 140) return;
          var d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(p.endDate || '');
          // a trailing "(… month …)" in the name repeats the end date shown below it; the LINE message keeps the full name so the shop knows which promotion
          var shown = d ? name.replace(/\s*\([^()]*(?:ม\.ค\.|ก\.พ\.|มี\.ค\.|เม\.ย\.|พ\.ค\.|มิ\.ย\.|ก\.ค\.|ส\.ค\.|ก\.ย\.|ต\.ค\.|พ\.ย\.|ธ\.ค\.)[^()]*\)\s*$/, '') : name;
          feed.insertBefore(card('โปรโมชั่น', shown || name, d ? 'ถึง ' + (+d[3]) + ' ' + MONTH[+d[2] - 1] + ' ' + (+d[1] + 543) : '', 'ถามโปรนี้',
            'https://line.me/R/oaMessage/%40djlabsiam/?' + encodeURIComponent('สนใจโปร ' + name), picture(images[p.id]) || picture(images['default']), true), pod);
        });
        feed.scrollLeft = 0; redraw();
      });
    }).catch(function () { });
    feed.addEventListener('scroll', function () { at = fm(); }, { passive: true });
    var auto = still ? 0 : setInterval(function () {   /* moves on by itself only while on screen; the first touch stops it for good */
      var r = feed.getBoundingClientRect(), n = feed.children.length;
      if (!phone.matches || n < 2 || r.bottom < 0 || r.top > innerHeight || document.hidden) return;
      at = (at + 1) % n;
      feed.scrollTo({ left: at * (feed.children[0].offsetWidth + 12), behavior: 'smooth' });
    }, 5000);
    ['pointerdown', 'touchstart', 'focusin', 'wheel'].forEach(function (ev) { feed.addEventListener(ev, function () { clearInterval(auto); }, { passive: true }); });

    var bar = document.querySelector('.mbar a.ln');
    if (!bar) return;
    var home0 = bar.href, sections = home.querySelectorAll('section');
    function follow() {
      if (!phone.matches) return;
      var on = null;
      [].forEach.call(sections, function (s) { if (s.offsetParent && s.getBoundingClientRect().top < innerHeight * 0.55) on = s; });
      var href = on && on.dataset.line || home0, label = on && on.dataset.label || 'ทัก LINE';
      if (bar.getAttribute('href') !== href) { bar.href = href; bar.textContent = label; }
    }
    addEventListener('scroll', follow, { passive: true });
    follow();
  }
  start();
  /* /courses/: home-page questions that this page does not already answer (read from the home page, so the words live in one place) */
  var qs = document.querySelector('article.course') && document.querySelector('#faq .qs');
  if (qs && phone.matches) {
    fetch('/').then(function (r) { if (!r.ok) throw 0; return r.text(); }).then(function (t) {
      var have = [].map.call(qs.querySelectorAll('summary'), function (n) { return n.textContent; });
      [].forEach.call(new DOMParser().parseFromString(t, 'text/html').querySelectorAll('#faq details'), function (q) {
        if (have.indexOf(q.querySelector('summary').textContent) >= 0) return;
        var c = document.importNode(q, true); c.open = false; qs.appendChild(c);
      });
    }).catch(function () { });
  }
  /* sideways rows (shop categories, teachers): a focused item half off the screen is scrolled fully into view */
  document.addEventListener('focusin', function (e) {
    if (phone.matches && e.target.closest('.schips,#teachers .tiles')) e.target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  });
  var n = 0;
  function set(b, box, on) { box.classList.toggle('open', on); b.setAttribute('aria-expanded', on ? 'true' : 'false'); b.textContent = on ? b.dataset.hide : b.dataset.show; }
  function fold(box, label, hide, after) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'cmore'; b.textContent = label; b.dataset.show = label; b.dataset.hide = hide; b.setAttribute('aria-expanded', 'false');
    if (!box.id) box.id = 'course-fold-' + (++n);
    b.setAttribute('aria-controls', box.id);
    b.addEventListener('click', function () { set(b, box, !box.classList.contains('open')); });
    after.parentNode.insertBefore(b, after.nextSibling);
    return b;
  }
  [].forEach.call(document.querySelectorAll('article.course'), function (a) {
    var body = a.querySelector('.c-b'), pre = body.querySelector('.pre'), b = fold(a, 'ดูรายละเอียดคอร์ส', 'ซ่อนรายละเอียด', pre || body.firstChild);
    if (!pre) body.insertBefore(b, body.firstChild);
  });
  var cmp = document.getElementById('compare');
  if (!cmp) return;
  var cb = fold(cmp, 'ดูตารางเทียบคอร์ส', 'ซ่อนตารางเทียบ', cmp.querySelector('h2'));
  function open() { set(cb, cmp, true); document.documentElement.classList.remove('copen'); }
  if (location.hash === '#compare') open();
  document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('a[href="#compare"]')) open(); });
  window.addEventListener('hashchange', function () { if (location.hash === '#compare') open(); });
})();
