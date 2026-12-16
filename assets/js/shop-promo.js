/* Promotion prices on the shop page (all languages) and on the product pages.
   Read live from the shop database: bot_promotions() = the promotions running today (Thai time), bot_products = model code -> name.
   No price or percentage is written in any file; the promotion price is the database's own (same rounding as the console's sales screen).
   A deal is shown only when the card's regular price equals the deal's regular price. Anything fails to load = the page stays as it was. */
(function () {
  "use strict";
  var me = document.currentScript, REST = me.getAttribute("data-rest"), KEY = me.getAttribute("data-key");
  var lang = (document.documentElement.lang || "th").slice(0, 2);
  var T = {
    th: { loc: "th-TH", to: "ถึง {date}", gift: "ของแถม: {item}", set: "ราคาเซ็ต {price} ({items})", terms: "เงื่อนไขโปรโมชัน" },
    en: { loc: "en-GB", to: "until {date}", gift: "Free gift: {item}", set: "Set price {price} ({items})", terms: "" },
    ja: { loc: "ja-JP", to: "{date}まで", gift: "特典：{item}", set: "セット価格 {price}（{items}）", terms: "" },
    my: { loc: "my-MM", to: "{date} အထိ", gift: "လက်ဆောင်: {item}", set: "အစုံဈေး {price} ({items})", terms: "" },
    zh: { loc: "zh-CN", to: "截至{date}", gift: "赠品：{item}", set: "套装价 {price}（{items}）", terms: "" },
    hi: { loc: "hi-IN", to: "{date} तक", gift: "मुफ़्त उपहार: {item}", set: "सेट मूल्य {price} ({items})", terms: "" }
  }[lang];
  if (!T) return;
  var deals = {}, sets = {}, promos = [];

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function baht(n) { return "฿" + Number(n).toLocaleString("en-US"); }
  function date(s) { return new Date(s + "T00:00:00Z").toLocaleDateString(T.loc, { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }); }
  function short(name) { return String(name).replace(/\s*\([^()]*[฀-๿][^()]*\)\s*$/, ""); }   /* "(1 ธ.ค. … – …)" at the end: the end date is shown on its own */
  function api(path, body) {
    var o = { headers: { apikey: KEY, Authorization: "Bearer " + KEY } };
    if (body) { o.method = "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body); }
    return fetch(REST + path, o).then(function (r) { if (!r.ok) throw new Error("http " + r.status); return r.json(); })
      .then(function (d) { if (!Array.isArray(d)) throw new Error("bad"); return d; });
  }

  /* what applies to a product {name (as in the database), price (its regular price)}: null, or { price, cut, until, name, gift, sets } */
  function of(p) {
    var list = deals[p.name] || [], inSets = sets[p.name] || [], out = null;
    list.forEach(function (d) {
      if (Number(d.d.regularPrice) !== Number(p.price)) return;
      out = out || { price: Number(p.price), cut: false, gifts: [], sets: [] };
      if (d.d.gift && d.d.gift.item) out.gifts.push(d.d.gift.item);
      var x = Number(d.d.promoPrice);
      if (x > 0 && x < out.price) { out.price = x; out.cut = true; out.pr = d.pr; }
      out.pr = out.pr || d.pr;
    });
    inSets.forEach(function (d) {
      out = out || { price: Number(p.price), cut: false, gifts: [], sets: [], pr: d.pr };
      out.sets.push(T.set.replace("{price}", baht(d.d.promoPrice)).replace("{items}", d.d.model));
    });
    return out;
  }
  /* the lines under the price: promotion name + end date, gift, set */
  function note(d) {
    var box = el("span", "prm");
    box.appendChild(el("span", "prm-n", short(d.pr.name) + " · " + T.to.replace("{date}", date(d.pr.endDate))));
    d.gifts.forEach(function (g) { box.appendChild(el("span", "prm-g", T.gift.replace("{item}", g))); });
    d.sets.forEach(function (s) { box.appendChild(el("span", "prm-g", s)); });
    return box;
  }
  /* put the promotion into a price element: struck-through regular price, then the promotion price */
  function paint(node, d) {
    node.textContent = "";
    if (d.cut) { node.appendChild(el("s", "prm-old", baht(d.was))); node.appendChild(document.createTextNode(" ")); }
    node.appendChild(el(d.cut ? "ins" : "span", d.cut ? "prm-new" : "", baht(d.price)));
  }
  window.djPromo = {
    of: function (p) { var d = of(p); if (d) d.was = Number(p.price); return d; },
    note: note, paint: paint
  };

  /* ───── product pages /shop/<slug>/ ───── */
  function productPage() {
    var rows = document.querySelectorAll(".pv[data-vid]");
    if (!rows.length) return;
    var ids = Array.prototype.map.call(rows, function (r) { return r.getAttribute("data-vid"); });
    api("/web_products?select=id,name&id=in.(" + ids.join(",") + ")").then(function (names) {
      var byId = {};
      names.forEach(function (n) { byId[n.id] = n.name; });
      function ld(i, d) {
        var s = document.querySelector('script[type="application/ld+json"]');
        if (!s) return;
        try {
          var j = JSON.parse(s.textContent), t = j["@type"] === "ProductGroup" ? (j.hasVariant || [])[i] : j;
          if (!t || !t.offers) return;
          t.offers.price = String(d.price); t.offers.priceValidUntil = d.pr.endDate;
          if (t.offers.priceSpecification) t.offers.priceSpecification.price = String(d.price);
          s.textContent = JSON.stringify(j);
        } catch (e) { /* the page keeps what it had */ }
      }
      function apply(row, i) {
        var price = Number(row.getAttribute("data-price")), name = byId[row.getAttribute("data-vid")];
        var old = row.querySelector(".prm");
        if (old) old.remove();
        if (!(price > 0) || !name) return;
        var d = window.djPromo.of({ name: name, price: price });
        if (!d) return;
        paint(row.querySelector(".pr"), d);
        row.appendChild(note(d));
        if (d.cut) ld(i, d);
      }
      Array.prototype.forEach.call(rows, function (row, i) {
        apply(row, i);
        /* the page's own live-price script may rewrite the row later: apply again on top of it */
        new MutationObserver(function () { apply(row, i); }).observe(row, { attributes: true, attributeFilter: ["data-price", "data-stock"] });
      });
      var rel = document.querySelector("#prel .rel");
      function others() {
        Array.prototype.forEach.call(rel.querySelectorAll("a:not([data-prm])"), function (a) {
          var b = a.querySelector("b"), s = a.querySelector("span"), price = s && Number(s.textContent.replace(/[^0-9.]/g, ""));
          a.setAttribute("data-prm", "1");
          var d = b && price > 0 && window.djPromo.of({ name: b.textContent, price: price });
          if (d) { paint(s, d); a.appendChild(note(d)); }
        });
      }
      if (rel) { others(); new MutationObserver(others).observe(rel, { childList: true }); }
    }).catch(function () { /* regular prices stay */ });
  }

  /* shop page: the promotion's conditions, above the product list (Thai page; the database keeps them in Thai) */
  function terms() {
    var grid = document.getElementById("sgrid");
    if (!grid || !T.terms) return;
    promos.forEach(function (pr) {
      if (!Array.isArray(pr.conditions) || !pr.conditions.length) return;
      var d = el("details", "prm-terms"), ul = el("ul");
      d.appendChild(el("summary", "", T.terms + " " + short(pr.name)));
      pr.conditions.forEach(function (c) { ul.appendChild(el("li", "", c)); });
      d.appendChild(ul); grid.parentNode.insertBefore(d, grid);
    });
  }

  api("/rpc/bot_promotions", {}).then(function (list) {
    var models = [];
    list.forEach(function (pr) {
      (pr.products || []).forEach(function (d) { models = models.concat(d.components || [d.model]); });
    });
    if (!models.length) return;
    return api("/bot_products?select=model,name&model=in.(" + models.map(function (m) { return encodeURIComponent('"' + String(m).replace(/"/g, "") + '"'); }).join(",") + ")").then(function (rows) {
      var name = {};
      rows.forEach(function (r) { name[r.model] = r.name; });
      list.forEach(function (pr) {
        var used = false;
        (pr.products || []).forEach(function (d) {
          (d.components || [d.model]).forEach(function (m) {
            var n = name[m];
            if (!n) return;
            var box = d.components ? sets : deals;
            (box[n] = box[n] || []).push({ d: d, pr: pr });
            used = true;
          });
        });
        if (used) promos.push(pr);
      });
      terms();
      productPage();
      dispatchEvent(new Event("djpromo"));
    });
  }).catch(function () { /* regular prices stay */ });
})();
