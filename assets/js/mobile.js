/* /courses/ on phones (owner redesign Dec 2026): course details and the compare table start folded. The text stays in the page (desktop and search engines see all of it);
   these buttons and the folding only have an effect inside the ≤760px rules of assets/css/mobile.css. */
(function () {
  document.documentElement.classList.add('cfold');
  function fold(box, label, after) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'cmore'; b.textContent = label; b.setAttribute('aria-expanded', 'false');
    b.addEventListener('click', function () { b.setAttribute('aria-expanded', box.classList.toggle('open') ? 'true' : 'false'); });
    after.parentNode.insertBefore(b, after.nextSibling);
    return b;
  }
  [].forEach.call(document.querySelectorAll('article.course'), function (a) {
    var body = a.querySelector('.c-b'), pre = body.querySelector('.pre'), b = fold(a, 'ดูรายละเอียดคอร์ส', pre || body.firstChild);
    if (!pre) body.insertBefore(b, body.firstChild);
  });
  var cmp = document.getElementById('compare');
  if (!cmp) return;
  var cb = fold(cmp, 'ดูตารางเทียบคอร์ส', cmp.querySelector('h2'));
  function open() { cmp.classList.add('open'); cb.setAttribute('aria-expanded', 'true'); }
  if (location.hash === '#compare') open();
  document.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('a[href="#compare"]')) open(); });
  window.addEventListener('hashchange', function () { if (location.hash === '#compare') open(); });
})();
