/* Online shop on djlabsiam.com: buy buttons on /shop/, the cart + checkout on /cart/, the order page on /order/.
   Contract: Developer/20261216-web-shop-step3/README.md §1 (draft 2: regular_price + promos[]; unit_price is what the customer pays, decided by the server).
   Nothing here decides money: prices, shipping fees, totals and the bank account all come from the shop server (Edge Function "shop").
   If the server cannot be reached or says the shop is closed, /shop/ stays exactly as it was. No Meta Pixel on /cart/ and /order/.
   Server text is only ever written with textContent. */
(function () {
  "use strict";
  var me = document.currentScript, API = me.getAttribute("data-api"), PAGE = me.getAttribute("data-page");
  var LINE = "https://line.me/R/oaMessage/%40djlabsiam/?";
  var CART = "djl_cart", LAST = "djl_last_order";
  var WHY = {
    shop_closed: "ร้านออนไลน์ปิดรับคำสั่งซื้อชั่วคราว ถามทีมงานทาง LINE ได้เลย",
    pay_off: "ตอนนี้ยังรับชำระบนเว็บไม่ได้ ถามทีมงานทาง LINE ได้เลย",
    pay_not_ready: "ตอนนี้ยังรับชำระบนเว็บไม่ได้ ถามทีมงานทาง LINE ได้เลย",
    not_configured: "ตอนนี้ยังรับชำระบนเว็บไม่ได้ ถามทีมงานทาง LINE ได้เลย",
    not_for_sale: "ไม่ได้เปิดขายบนเว็บแล้ว ลบออกจากตะกร้าก่อนสั่งซื้อ",
    promo: "อยู่ในโปรชุดราคาเดียว ต้องซื้อเป็นชุดที่ร้าน ลบออกจากตะกร้าก่อนสั่งซื้อ",
    not_enough: "ของไม่พอตามจำนวนที่เลือก ลดจำนวนหรือลบออกก่อน",
    pickup_only: "จัดส่งไม่ได้ เลือกรับที่ร้าน หรือลบออกจากตะกร้า",
    ship_not_set: "จัดส่งไม่ได้ เลือกรับที่ร้าน หรือลบออกจากตะกร้า",
    bad_qty: "จำนวนเกินที่สั่งได้ต่อรุ่น ลดจำนวนลง",
    bad_items: "ตะกร้ามีรายการที่สั่งไม่ได้ ลบแล้วเลือกใหม่",
    bad_province: "เลือกจังหวัดที่จะจัดส่ง",
    bad_name: "กรอกชื่อ-นามสกุลผู้รับ",
    bad_phone: "กรอกเบอร์โทรเป็นตัวเลข 9–10 หลัก ขึ้นต้นด้วย 0",
    bad_address: "กรอกที่อยู่จัดส่งให้ครบ (อย่างน้อย 10 ตัวอักษร)",
    terms_required: "ติ๊กยอมรับเงื่อนไขก่อนสั่งซื้อ",
    too_many_pending: "มีคำสั่งซื้อที่รอชำระอยู่แล้ว ชำระหรือรอให้หมดเวลาก่อน แล้วสั่งใหม่",
    network: "ติดต่อระบบร้านไม่ได้ เช็กอินเทอร์เน็ตแล้วลองอีกครั้ง"
  };
  var STATUS = {
    pending: ["รอชำระเงิน", "โอนเงินตามยอดด้านล่าง แล้วส่งสลิปให้ทีมงานทาง LINE"],
    paid: ["ได้รับเงินแล้ว", "ทีมร้านกำลังเตรียมสินค้า"],
    review: ["ทีมงานกำลังตรวจสอบ", "ทีมร้านกำลังตรวจยอดเงินของคำสั่งซื้อนี้ สอบถามได้ทาง LINE"],
    shipped: ["จัดส่งแล้ว / พร้อมรับ", "ถ้าเลือกรับที่ร้าน แวะรับได้ในเวลาทำการ 12:00–20:00"],
    completed: ["เสร็จสิ้น", "ขอบคุณที่ซื้อกับ DJ LAB SIAM"],
    expired: ["หมดเวลาชำระเงิน", "คำสั่งซื้อนี้ถูกยกเลิกแล้ว ถ้าโอนเงินไปแล้ว ส่งสลิปให้ทีมงานทาง LINE"],
    cancelled: ["ยกเลิกแล้ว", "ถ้าโอนเงินไปแล้ว ติดต่อทีมงานทาง LINE"]
  };

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function baht(n) { return Number(n).toLocaleString("th-TH") + " บาท"; }
  function read(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function keep(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: the cart lasts for this page only */ } }
  var memory = null;
  function cart() {
    if (memory) return memory;
    var c = [];
    try { c = JSON.parse(read(CART) || "[]"); } catch (e) { c = []; }
    memory = (Array.isArray(c) ? c : []).filter(function (x) { return x && typeof x.id === "string" && typeof x.name === "string" && x.qty >= 1; }).slice(0, 20);
    return memory;
  }
  function save(c) { memory = c; keep(CART, JSON.stringify(c)); }
  function count() { return cart().reduce(function (a, x) { return a + x.qty; }, 0); }
  function call(body) {
    var stop = new AbortController(), t = setTimeout(function () { stop.abort(); }, 12000);
    return fetch(API, { method: "POST", signal: stop.signal, referrerPolicy: "origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (d) { return { status: r.status, d: d }; }); })
      .then(function (x) {
        clearTimeout(t);
        if (x.status !== 200 || !x.d || typeof x.d.ok !== "boolean") { var e = new Error("http " + x.status); e.status = x.status; e.th = x.d && x.d.error && x.d.error.message; throw e; }
        return x.d;
      });
  }
  function isOpen(c) { return c.ok === true && c.shop_open === true && c.qr_on === true; }
  function line(text, label, cls) { var a = el("a", "btn " + (cls || "sec"), label); a.href = LINE + encodeURIComponent(text); a.rel = "noopener"; return a; }
  function button(label, cls, fn) { var b = el("button", "btn " + cls, label); b.type = "button"; b.addEventListener("click", fn); return b; }
  function say(root, title, text, more) {
    root.textContent = "";
    var box = el("div", "ws-msg"); box.appendChild(el("h2", "", title)); if (text) box.appendChild(el("p", "", text));
    (more || []).forEach(function (n) { box.appendChild(n); });
    root.appendChild(box);
  }
  /* a price with the regular price struck through when the server says they differ */
  function price(now, regular, suffix) {
    var n = el("span", "ws-price");
    if (Number(regular) > Number(now)) { n.appendChild(el("s", "ws-old", baht(regular))); n.appendChild(document.createTextNode(" ")); }
    n.appendChild(el("span", "", baht(now) + (suffix || "")));
    return n;
  }
  /* promotion lines under an item: name, last day, free gift */
  function promoLines(promos) {
    var box = el("span", "ws-promo");
    (promos || []).forEach(function (p) {
      var end = p.ends_on ? " · ถึง " + new Date(p.ends_on + "T00:00:00Z").toLocaleDateString("th-TH", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }) : "";
      box.appendChild(el("span", "", String(p.name).replace(/\s*\([^()]*[\u0e00-\u0e7f][^()]*\)\s*$/, "") + end));
      if (p.gift) box.appendChild(el("b", "", "ของแถม: " + p.gift));
    });
    return box;
  }
  /* each promotion's conditions once, folded */
  function promoTerms(parent, items) {
    var seen = {};
    (items || []).forEach(function (i) {
      (i.promos || []).forEach(function (p) {
        if (seen[p.code] || !p.conditions || !p.conditions.length) return;
        seen[p.code] = true;
        var d = el("details", "ws-cond"), ul = el("ul");
        d.appendChild(el("summary", "", "เงื่อนไขโปรโมชัน " + String(p.name).replace(/\s*\([^()]*[\u0e00-\u0e7f][^()]*\)\s*$/, "")));
        p.conditions.forEach(function (c) { ul.appendChild(el("li", "", c)); });
        d.appendChild(ul); parent.appendChild(d);
      });
    });
  }
  /* one line of a quote or an order */
  function itemRow(i) {
    var r = el("div", "ws-row"), left = el("span", "", i.name + " × " + i.qty), right = el("span", "");
    left.appendChild(promoLines(i.promos));
    right.appendChild(price(i.line_total, Number(i.regular_price) * i.qty));
    r.appendChild(left); r.appendChild(right); return r;
  }
  function toShop() { var a = el("a", "btn pri", "เลือกดูสินค้า"); a.href = "/shop/"; return a; }

  /* ───── /shop/ ───── */
  function shop() {
    call({ action: "catalog" }).then(function (c) {
      if (!isOpen(c) || !Array.isArray(c.items)) return;
      var sell = {};
      c.items.forEach(function (i) { if (i.orderable === true && i.max_qty > 0) sell[i.product_id] = i; });
      var pill = el("a", "btn pri ws-pill"), live = el("p", "ws-live");
      pill.href = "/cart/"; live.setAttribute("aria-live", "polite");
      function paint() { pill.textContent = "ตะกร้า (" + count() + ")"; pill.hidden = !count(); }
      document.body.appendChild(pill); document.body.appendChild(live); paint();
      addEventListener("storage", function (e) { if (e.key === CART) { memory = null; paint(); } });
      window.djShop = {
        button: function (p) {
          var i = sell[p.id];
          if (!i) return null;
          var b = button("ใส่ตะกร้า", "pri sm ws-add", function () {
            var list = cart(), x = list.filter(function (y) { return y.id === p.id; })[0];
            var max = i.max_qty;
            if (x && x.qty >= max) { b.textContent = "ครบจำนวนที่สั่งได้"; return; }
            if (x) x.qty++; else list.push({ id: p.id, name: p.name, price: Number(i.price), qty: 1 });
            save(list); paint();
            b.textContent = "ใส่แล้ว ✓"; live.textContent = "ใส่ " + p.name + " ลงตะกร้าแล้ว";
            setTimeout(function () { b.textContent = "ใส่ตะกร้า"; }, 1500);
          });
          b.setAttribute("aria-label", "ใส่ตะกร้า " + p.name);
          return b;
        }
      };
      dispatchEvent(new Event("djshop"));
    }).catch(function () { /* the page stays as it was */ });
  }

  /* ───── /cart/ : cart + checkout on one page ───── */
  function checkout() {
    var root = document.getElementById("ws");
    var last = read(LAST);
    function lastLink() {
      if (!/^[0-9a-f]{64}$/.test(last || "")) return [];
      var a = el("a", "ws-last", "ดูคำสั่งซื้อล่าสุดของคุณ"); a.href = "/order/#" + last; return [a];
    }
    function closed() { say(root, "ร้านออนไลน์ยังไม่เปิดรับคำสั่งซื้อ", "สั่งซื้อหรือสอบถามราคาได้ทาง LINE @djlabsiam", [line("สนใจอุปกรณ์ DJ ขอรุ่นและราคา", "ถามทาง LINE", "pri")].concat(lastLink())); }
    say(root, "กำลังโหลด…");
    call({ action: "catalog" }).then(function (c) {
      if (!isOpen(c)) return closed();
      if (!cart().length) return say(root, "ตะกร้ายังว่าง", "", [toShop()].concat(lastLink()));
      return call({ action: "provinces" }).then(function (p) {
        if (!p.ok || !Array.isArray(p.provinces)) throw new Error("provinces");
        c.provinces = p.provinces; form(root, c);
      });
    }).catch(function (e) { say(root, "ติดต่อระบบร้านไม่ได้", e.th || "ลองใหม่อีกครั้ง หรือสั่งซื้อทาง LINE @djlabsiam", [button("ลองใหม่", "pri", checkout), line("สนใจอุปกรณ์ DJ ขอรุ่นและราคา", "ถามทาง LINE")].concat(lastLink())); });
  }

  function form(root, c) {
    var v = { delivery: "ship" }, quote = null, seq = 0, sending = false, most = {}, shelf = {}, priceMoved = false;
    (c.items || []).forEach(function (i) { most[i.product_id] = i.max_qty; shelf[i.product_id] = i; });
    root.textContent = "";
    var f = el("form", "ws-form"); f.noValidate = true;
    var left = el("div", "ws-col"), right = el("div", "ws-col ws-side");
    var items = el("section", "ws-box"), who = el("section", "ws-box"), how = el("section", "ws-box"), sum = el("section", "ws-box");
    left.appendChild(items); left.appendChild(who); left.appendChild(how); right.appendChild(sum); f.appendChild(left); f.appendChild(right); root.appendChild(f);

    function field(parent, key, label, tag, attrs) {
      var l = el("label", "ws-f", label), i = document.createElement(tag);
      i.name = key; i.id = "ws-" + key;
      Object.keys(attrs || {}).forEach(function (k) { i.setAttribute(k, attrs[k]); });
      i.addEventListener("input", function () { v[key] = i.value; i.removeAttribute("aria-invalid"); });
      l.appendChild(i); parent.appendChild(l); return i;
    }

    who.appendChild(el("h2", "", "ผู้สั่งซื้อ"));
    field(who, "name", "ชื่อ-นามสกุล", "input", { type: "text", autocomplete: "name", maxlength: "100" });
    field(who, "phone", "เบอร์โทร", "input", { type: "tel", autocomplete: "tel", inputmode: "tel", maxlength: "14" });

    how.appendChild(el("h2", "", "การรับสินค้า"));
    var addr = el("div", "ws-addr");
    [["ship", "จัดส่งถึงที่อยู่", "ค่าส่งคิดตามรุ่นสินค้า"], ["pickup", "รับที่ร้าน", "Lido Connect ชั้น 2 สยามสแควร์ · 12:00–20:00 · ไม่มีค่าส่ง"]].forEach(function (o) {
      var l = el("label", "ws-opt"), r = document.createElement("input"), t = el("span");
      r.type = "radio"; r.name = "delivery"; r.value = o[0]; r.checked = v.delivery === o[0];
      r.addEventListener("change", function () { v.delivery = o[0]; addr.hidden = o[0] !== "ship"; ask(); });
      t.appendChild(el("b", "", o[1])); t.appendChild(el("small", "", o[2]));
      l.appendChild(r); l.appendChild(t); how.appendChild(l);
    });
    var prov = field(addr, "province", "จังหวัด", "select", { autocomplete: "address-level1" });
    prov.appendChild(new Option("เลือกจังหวัด", ""));
    (c.provinces || []).forEach(function (p) { prov.appendChild(new Option(p.name, p.name)); });
    prov.addEventListener("change", function () { v.province = prov.value; ask(); });
    field(addr, "address", "ที่อยู่ (บ้านเลขที่ ซอย ถนน แขวง เขต รหัสไปรษณีย์)", "textarea", { rows: "3", autocomplete: "street-address", maxlength: "500" });
    how.appendChild(addr);

    var totals = el("div", "ws-totals"), err = el("p", "ws-err"), agree = el("label", "ws-chk"), box = document.createElement("input");
    err.setAttribute("role", "alert");
    box.type = "checkbox"; box.id = "ws-terms"; box.addEventListener("change", function () { v.terms = box.checked; if (box.checked) err.textContent = ""; });
    var txt = el("span"); txt.appendChild(document.createTextNode("ยอมรับ"));
    var a1 = el("a", "", "เงื่อนไขการสั่งซื้อ จัดส่ง และคืนเงิน"); a1.href = "/order-terms/"; a1.target = "_blank";
    var a2 = el("a", "", "นโยบายความเป็นส่วนตัว"); a2.href = "/privacy.html"; a2.target = "_blank";
    txt.appendChild(a1); txt.appendChild(document.createTextNode(" และ")); txt.appendChild(a2);
    agree.appendChild(box); agree.appendChild(txt);
    var go = el("button", "btn pri ws-go", "สั่งซื้อและดูบัญชีโอนเงิน"); go.type = "submit";
    sum.appendChild(el("h2", "", "สรุปคำสั่งซื้อ")); sum.appendChild(totals);
    sum.appendChild(el("p", "ws-note", "ชื่อ เบอร์โทร และที่อยู่ ใช้เพื่อจัดการคำสั่งซื้อและจัดส่งเท่านั้น"));
    sum.appendChild(agree); sum.appendChild(err); sum.appendChild(go);

    function row(label, value, cls) { var r = el("div", "ws-row" + (cls ? " " + cls : "")); r.appendChild(el("span", "", label)); r.appendChild(el("span", "", value)); return r; }
    function nameOf(id) { var x = cart().filter(function (y) { return y.id === id; })[0]; return x ? x.name : ""; }
    function reason(d) { var n = d.product_id ? nameOf(d.product_id) : ""; return (n ? n + ": " : "") + (WHY[d.reason] || "สั่งซื้อไม่สำเร็จ ลองใหม่ หรือติดต่อทาง LINE"); }

    function paintItems() {
      items.textContent = ""; items.appendChild(el("h2", "", "ตะกร้าของคุณ"));
      cart().forEach(function (x) {
        var r = el("div", "ws-item"), name = el("div", "ws-name"), q = el("div", "ws-qty");
        var now = shelf[x.id];   /* today's price from the server; the price saved with the cart is only a fallback for a model no longer listed */
        name.appendChild(el("b", "", x.name));
        name.appendChild(now ? price(now.price, now.regular_price, " ต่อชิ้น") : el("span", "", baht(x.price) + " ต่อชิ้น"));
        if (now) name.appendChild(promoLines(now.promos));
        function step(d) {
          var list = cart(), y = list.filter(function (z) { return z.id === x.id; })[0];
          y.qty = Math.max(1, Math.min(y.qty + d, most[x.id] || c.max_qty_per_item || 1)); save(list); paintItems(); ask();
          var again = items.querySelector('[data-k="' + x.id + d + '"]'); if (again) again.focus();
        }
        var minus = button("−", "sec ws-q", function () { step(-1); }), plus = button("+", "sec ws-q", function () { step(1); });
        minus.setAttribute("aria-label", "ลดจำนวน " + x.name); plus.setAttribute("aria-label", "เพิ่มจำนวน " + x.name);
        minus.setAttribute("data-k", x.id + -1); plus.setAttribute("data-k", x.id + 1);
        var del = el("button", "ws-del", "ลบ"); del.type = "button"; del.setAttribute("aria-label", "ลบ " + x.name);
        del.addEventListener("click", function () {
          save(cart().filter(function (z) { return z.id !== x.id; }));
          if (!cart().length) return say(root, "ตะกร้ายังว่าง", "", [toShop()]);
          paintItems(); ask();
        });
        q.appendChild(minus); q.appendChild(el("b", "", x.qty)); q.appendChild(plus); q.appendChild(del);
        r.appendChild(name); r.appendChild(q); items.appendChild(r);
      });
      var more = el("a", "ws-more", "เลือกสินค้าต่อ"); more.href = "/shop/"; items.appendChild(more);
    }

    function ask() {
      var mine = ++seq; quote = null; err.textContent = ""; totals.textContent = "";
      if (v.delivery === "ship" && !v.province) { totals.appendChild(el("p", "ws-note", "เลือกจังหวัดเพื่อคิดค่าส่งและยอดรวม")); return; }
      totals.appendChild(el("p", "ws-note", "กำลังคิดยอด…"));
      call({ action: "quote", items: cart().map(function (x) { return { product_id: x.id, qty: x.qty }; }), delivery: v.delivery, province: v.delivery === "ship" ? v.province : null })
        .then(function (d) {
          if (mine !== seq) return;
          totals.textContent = "";
          if (!d.ok) { err.textContent = reason(d); return; }
          if (priceMoved) { priceMoved = false; err.textContent = "ราคาเปลี่ยน ตรวจยอดใหม่แล้วกดสั่งซื้ออีกครั้ง"; }
          quote = d;
          (d.lines || []).forEach(function (l) { totals.appendChild(itemRow(l)); });
          totals.appendChild(row(v.delivery === "pickup" ? "รับที่ร้าน" : "ค่าจัดส่ง", baht(d.ship_fee)));
          totals.appendChild(row("ยอดรวม", baht(d.total), "tot"));
          totals.appendChild(el("p", "ws-note", "ราคาสินค้ารวม VAT 7% แล้ว"));
          promoTerms(totals, d.lines);
        }).catch(function (e) { if (mine !== seq) return; totals.textContent = ""; err.textContent = e.th || WHY.network; totals.appendChild(button("คิดยอดอีกครั้ง", "sec", ask)); });
    }

    function invalid(id, why) { err.textContent = WHY[why]; var n = document.getElementById("ws-" + id); if (n) { n.setAttribute("aria-invalid", "true"); n.focus(); } }

    f.addEventListener("submit", function (e) {
      e.preventDefault();
      if (sending) return;
      var phone = String(v.phone || "").replace(/\D/g, "");
      if (!String(v.name || "").trim()) return invalid("name", "bad_name");
      if (!/^0\d{8,9}$/.test(phone)) return invalid("phone", "bad_phone");
      if (v.delivery === "ship" && !v.province) return invalid("province", "bad_province");
      if (v.delivery === "ship" && String(v.address || "").trim().length < 10) return invalid("address", "bad_address");
      if (!v.terms) return invalid("terms", "terms_required");
      if (!quote) { if (!err.textContent) err.textContent = "รอคิดยอดให้เสร็จก่อน แล้วกดสั่งซื้ออีกครั้ง"; return; }
      sending = true; go.disabled = true; go.textContent = "กำลังส่งคำสั่งซื้อ…";
      /* a cart left open can cross a promotion's last day: ask for the price again, and stop if the total is no longer the one on screen */
      var shown = quote.total;
      call({ action: "quote", items: cart().map(function (x) { return { product_id: x.id, qty: x.qty }; }), delivery: v.delivery, province: v.delivery === "ship" ? v.province : null })
        .then(function (q) {
          if (!q.ok) { fail(null, q); return; }
          if (q.total !== shown) { sending = false; go.disabled = false; go.textContent = "สั่งซื้อและดูบัญชีโอนเงิน"; ask(); priceMoved = true; return; }
          create();
        }).catch(function (e) { sending = false; go.disabled = false; go.textContent = "สั่งซื้อและดูบัญชีโอนเงิน"; err.textContent = e.th || WHY.network; });
      function create() {
      call({ action: "create", items: cart().map(function (x) { return { product_id: x.id, qty: x.qty }; }), delivery: v.delivery, pay: "qr",
             name: v.name.trim(), phone: phone, address: v.delivery === "ship" ? v.address.trim() : null, province: v.delivery === "ship" ? v.province : null, terms: true })
        .then(function (d) {
          if (!d.ok || !/^[0-9a-f]{64}$/.test(d.token || "")) { fail(d.ok ? "network" : null, d); return; }
          keep(LAST, d.token); save([]);
          location.assign("/order/#" + d.token);
        }).catch(function (e) {
          fail("network");
          /* 4xx: certainly not created. 503 or no answer: the order may or may not exist — never resend by itself */
          err.textContent = e.status >= 400 && e.status < 500 && e.th ? e.th : (e.th ? e.th + " · " : "") + "ยังยืนยันไม่ได้ว่าสั่งสำเร็จหรือไม่ ถ้าจะกดสั่งอีกครั้งแล้วได้คำสั่งซื้อซ้ำ ทีมงานจะยกเลิกให้";
        });
      }
      function fail(why, d) { sending = false; go.disabled = false; go.textContent = "สั่งซื้อและดูบัญชีโอนเงิน"; err.textContent = why ? WHY[why] : reason(d); }
    });

    paintItems(); ask();
  }

  /* ───── /order/#token ───── */
  function order() {
    var root = document.getElementById("ws"), timer = 0, tick = 0;
    var token = location.hash.slice(1).replace(/^t=/, "");   /* /order/#<token> or /order/#t=<token> */
    addEventListener("hashchange", function () { location.reload(); });
    if (!/^[0-9a-f]{64}$/.test(token)) {
      var last = read(LAST), more = [toShop()];
      if (/^[0-9a-f]{64}$/.test(last || "")) { var a = el("a", "ws-last", "ดูคำสั่งซื้อล่าสุดของคุณ"); a.href = "/order/#" + last; more.push(a); }
      return say(root, "ไม่พบคำสั่งซื้อ", "เปิดหน้านี้จากลิงก์คำสั่งซื้อของคุณ", more);
    }
    function load(quiet) {
      clearTimeout(timer);
      if (!quiet) say(root, "กำลังโหลด…");
      call({ action: "status", token: token }).then(function (d) {
        if (!d.ok || !d.order) return say(root, "ไม่พบคำสั่งซื้อ", "ตรวจลิงก์อีกครั้ง หรือถามทีมงานทาง LINE", [line("สอบถามคำสั่งซื้อ", "ถามทาง LINE", "pri")]);
        show(d.order);
      }).catch(function (e) { if (quiet) timer = setTimeout(function () { load(true); }, 30000); else say(root, "ติดต่อระบบร้านไม่ได้", e.th || WHY.network, [button("ลองใหม่", "pri", function () { load(); })]); });
    }
    function show(o) {
      clearInterval(tick);
      var s = STATUS[o.status] || [o.status, ""];
      root.textContent = "";
      var head = el("section", "ws-box ws-head " + o.status);
      head.appendChild(el("p", "ws-no", "คำสั่งซื้อ " + o.order_no));
      head.appendChild(el("h2", "", s[0])); head.appendChild(el("p", "", s[1]));
      if (o.tracking_no) { var t = el("p", "", "เลขพัสดุ: "); t.appendChild(el("b", "", o.tracking_no)); head.appendChild(t); }
      root.appendChild(head);
      if (o.status === "pending" && o.pay) root.appendChild(pay(o));
      var sum = el("section", "ws-box");
      sum.appendChild(el("h2", "", "รายการ"));
      function row(label, value, cls) { var r = el("div", "ws-row" + (cls ? " " + cls : "")); r.appendChild(el("span", "", label)); r.appendChild(el("span", "", value)); sum.appendChild(r); }
      (o.items || []).forEach(function (i) { sum.appendChild(itemRow(i)); });
      row(o.delivery === "pickup" ? "รับที่ร้าน" : "ค่าจัดส่ง", baht(o.ship_fee));
      row("ยอดรวม", baht(o.total), "tot");
      promoTerms(sum, o.items);
      sum.appendChild(el("p", "ws-note", (o.buyer_name ? "ผู้สั่ง " + o.buyer_name + " " : "") + (o.buyer_phone || "")));
      if (o.ship_address) sum.appendChild(el("p", "ws-note", "จัดส่งที่ " + o.ship_address + (o.ship_province ? " " + o.ship_province : "")));
      root.appendChild(sum);
      var foot = el("section", "ws-box");
      foot.appendChild(el("p", "", "เก็บลิงก์หน้านี้ไว้ดูสถานะ อย่าส่งต่อให้คนอื่น"));
      var copy = button("คัดลอกลิงก์คำสั่งซื้อ", "sec", function () { put(location.href, copy); });
      foot.appendChild(copy);
      foot.appendChild(button("อัปเดตสถานะ", "sec", function () { load(); }));
      foot.appendChild(line("สอบถามคำสั่งซื้อ " + o.order_no, "ถามทีมงานทาง LINE"));
      root.appendChild(foot);
      if (o.status === "pending" || o.status === "paid" || o.status === "review") timer = setTimeout(function () { if (!document.hidden) load(true); else addEventListener("visibilitychange", function once() { removeEventListener("visibilitychange", once); load(true); }); }, 30000);
    }
    function put(text, btn) {
      var was = btn.textContent;
      (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).then(function () { btn.textContent = "คัดลอกแล้ว ✓"; })
        .catch(function () { btn.textContent = "คัดลอกไม่ได้ กดค้างที่ข้อความเพื่อคัดลอก"; }).then(function () { setTimeout(function () { btn.textContent = was; }, 2500); });
    }
    function pay(o) {
      var p = o.pay, box = el("section", "ws-box ws-pay");
      box.appendChild(el("h2", "", "โอนเงินเข้าบัญชีร้าน"));
      box.appendChild(el("p", "ws-amt", baht(p.amount)));
      var left = el("p", "ws-left"); box.appendChild(left);
      function time() {
        var s = Math.floor((new Date(o.expires_at) - Date.now()) / 1000);
        if (!(s > 0)) { clearInterval(tick); left.textContent = "หมดเวลาชำระแล้ว"; load(true); return; }
        var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
        left.textContent = "ชำระภายใน " + new Date(o.expires_at).toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) +
          " น. (เหลือ " + (h ? h + " ชม. " : "") + m + " นาที)";
      }
      if (o.expires_at) { tick = setInterval(time, 30000); setTimeout(time, 0); }
      if (p.promptpay_payload && window.qrcode) {
        var q = window.qrcode(0, "M"); q.addData(p.promptpay_payload); q.make();
        var im = new Image(); im.src = q.createDataURL(6, 12); im.alt = "QR พร้อมเพย์ ยอด " + baht(p.amount); im.className = "ws-qr"; box.appendChild(im);
      } else if (/^https:\/\//.test(p.qr_image_url || "")) {
        var img = new Image(); img.src = p.qr_image_url; img.alt = "QR รับเงินของร้าน"; img.className = "ws-qr"; box.appendChild(img);
        box.appendChild(el("p", "ws-type", "QR นี้ไม่ใส่ยอดให้ สแกนแล้วพิมพ์ยอด " + baht(p.amount) + " เอง"));
      }
      if (p.bank_account_no) {
        var dl = el("dl", "ws-bank");
        [["ธนาคาร", p.bank_name], ["เลขบัญชี", p.bank_account_no], ["ชื่อบัญชี", p.bank_account_name]].forEach(function (x) { if (x[1]) { dl.appendChild(el("dt", "", x[0])); dl.appendChild(el("dd", "", x[1])); } });
        box.appendChild(dl);
        var copy = button("คัดลอกเลขบัญชี", "sec", function () { put(String(p.bank_account_no).replace(/[^0-9]/g, ""), copy); });
        box.appendChild(copy);
      } else if (p.bank_account_name) box.appendChild(el("p", "", "ชื่อบัญชี: " + p.bank_account_name));
      box.appendChild(el("p", "ws-note", "ตรวจชื่อบัญชีให้ตรงก่อนโอน ร้านแสดง QR และเลขบัญชีบนหน้าคำสั่งซื้อนี้"));
      box.appendChild(line("ส่งสลิปคำสั่งซื้อ " + o.order_no + " ยอด " + baht(p.amount), "ส่งสลิปให้ทีมงานทาง LINE", "pri"));
      box.appendChild(el("p", "ws-note", "กดแล้วแนบรูปสลิปในแชต ร้านยืนยันเมื่อตรวจพบเงินเข้าบัญชี"));
      return box;
    }
    load();
  }

  ({ shop: shop, cart: checkout, order: order })[PAGE]();
})();
