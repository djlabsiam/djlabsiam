/* Phones (≤760px): home section order and keyboard focus (both below), and on /courses/ the folding. (owner redesign Dec 2026): course details and the compare table start folded. The text stays in the page (desktop and search engines see all of it);
   these buttons and the folding only have an effect inside the ≤760px rules of assets/css/mobile.css. */
(function () {
  document.documentElement.classList.add('cfold');
  var phone = matchMedia('(max-width: 760px)');
  /* home: assets/css/mobile.css shows the sections in another order on phones; move them the same way so Tab and screen readers follow what is seen */
  var main = document.querySelector('main'), original = main && document.getElementById('demo') ? [].slice.call(main.children) : null, moved = false;
  function reorder() {
    if (!original || (!phone.matches && !moved)) return;
    var list = original.slice();
    if (phone.matches) list.sort(function (a, b) { return getComputedStyle(a).order - getComputedStyle(b).order; });
    var f = document.activeElement, held = f && main.contains(f);   // moving a section drops its focus: give it back and keep it on screen
    list.forEach(function (n) { main.appendChild(n); });
    if (held) { f.focus({ preventScroll: true }); f.scrollIntoView({ block: 'center', behavior: 'instant' }); }
    moved = phone.matches;
  }
  reorder();
  phone.addEventListener('change', reorder);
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
  function open() { set(cb, cmp, true); }
  if (location.hash === '#compare') open();
  document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('a[href="#compare"]')) open(); });
  window.addEventListener('hashchange', function () { if (location.hash === '#compare') open(); });
})();
