/* Phones (≤760px): home promotion line, keyboard focus in sideways rows, and on /courses/ the folding and extra questions. (owner redesign Dec 2026): course details and the compare table start folded. The text stays in the page (desktop and search engines see all of it);
   these buttons and the folding only have an effect inside the ≤760px rules of assets/css/mobile.css. */
(function () {
  document.documentElement.classList.add('cfold');
  var phone = matchMedia('(max-width: 760px)');
  /* home on phones has no demo: the USB stick in the headline is only a label there */
  var stick = document.getElementById('dm-stick');
  function plain() { if (stick && document.querySelector('.dm.mh')) stick.disabled = phone.matches; }
  plain();
  phone.addEventListener('change', plain);
  /* one promotion line: name + end date from the same public function the desktop pop-up uses; nothing running or a failed read = nothing shown */
  var box = document.querySelector('.mpromo'), asked = false;
  var MONTH = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.'];
  function el(t, x) { var e = document.createElement(t); e.textContent = x; return e; }
  function promo() {
    if (!box || asked || !phone.matches) return;
    asked = true;
    var key = box.dataset.key;
    fetch(box.dataset.rpc, { method: 'POST', headers: { apikey: key, Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' }, body: '{}' })
      .then(function (r) { if (!r.ok) throw 0; return r.json(); })
      .then(function (list) {
        var p = Array.isArray(list) && list[0], name = p && typeof p.name === 'string' ? p.name.trim() : '';
        if (!name || name.length > 140) return;
        var a = el('a', ''), d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(p.endDate || '');
        a.href = 'https://line.me/R/oaMessage/%40djlabsiam/?' + encodeURIComponent('สนใจโปร ' + name);
        a.rel = 'noopener';
        // a trailing "(… month …)" in the name repeats the end date shown below it; the LINE message keeps the full name so the shop knows which promotion
        var shown = d ? name.replace(/\s*\([^()]*(?:ม\.ค\.|ก\.พ\.|มี\.ค\.|เม\.ย\.|พ\.ค\.|มิ\.ย\.|ก\.ค\.|ส\.ค\.|ก\.ย\.|ต\.ค\.|พ\.ย\.|ธ\.ค\.)[^()]*\)\s*$/, '') : name;
        a.appendChild(el('b', shown || name));
        a.appendChild(el('span', (d ? 'ถึง ' + (+d[3]) + ' ' + MONTH[+d[2] - 1] + ' ' + (+d[1] + 543) + ' · ' : '') + 'ถามโปรทาง LINE ›'));
        box.appendChild(a);
      }).catch(function () { });
  }
  promo();
  phone.addEventListener('change', promo);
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
