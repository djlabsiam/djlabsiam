# -*- coding: utf-8 -*-
"""English, Japanese, Burmese, Chinese and Hindi pages (home · courses · shop) — owner 4 Dec 2026, spec: Marketing Analytic/Agent Team/Content Creator/projects/web-i18n-dec26/SPEC-i18n.md

Called from tools/build_pages.py (it passes its own globals, so the page shell, the shop script and the LINE helpers are the Thai site's own).
All words live in data/i18n/<code>.json (en · ja · my · zh · hi — ui.html_lang, when present, is the lang attribute: zh -> zh-Hans); data/i18n/shared.json holds the one number that is not in courses.json (the International price),
the status of each language and a fingerprint of the Thai course text each translation was written from.

 · adding a language = a new data/i18n/<code>.json + its code in LANGS (+ its font line in I18N_CSS) — no other code changes
 · prices are never typed here: Thai price = courses.json · International price = shared.json · shop prices are read live in the browser (as on the Thai /shop/)
 · status "draft" = noindex + draft banner + no hreflang + not in sitemap.xml · "live" = indexable + hreflang on all three languages (set by the owner's approval)
"""
import hashlib, io, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
DATA = os.path.join(SITE, "data", "i18n")
LANGS = ["en", "ja", "my", "zh", "hi"]
PAGES = {"home": "/", "courses": "/courses/", "shop": "/shop/"}   # the Thai page each translated page stands next to
ORIGIN = "https://djlabsiam.com"


def jload(name):
    with io.open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def src_hash(c):
    """fingerprint of the Thai text a course translation was written from (a change in courses.json must reach the translations)"""
    return hashlib.md5(json.dumps([c["audience"], c.get("prerequisite"), c["hours"], c["bullets"]], ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def hl(lang):
    """the HTML lang attribute of a language (folder code unless the language file says otherwise)"""
    return jload(lang + ".json")["ui"].get("html_lang", lang)


def path_of(lang, page):
    return "/" + lang + PAGES[page]


def alts_for_thai_pages():
    """hreflang for the Thai pages: only languages marked "live" in shared.json (none while everything is a draft)"""
    sh = jload("shared.json")
    live = [l for l in LANGS if sh["status"].get(l) == "live"]
    if not live:
        return {}
    return {PAGES[p]: alts_of(p, live) for p in PAGES}


def alts_of(page, live):
    return [("th", ORIGIN + PAGES[page]), ("x-default", ORIGIN + PAGES[page])] + [(hl(l), ORIGIN + path_of(l, page)) for l in live]


I18N_CSS = r"""
html[lang=ja]{--font-family-body:'Noto Sans Thai',Prompt,"Hiragino Kaku Gothic ProN","Yu Gothic UI","Noto Sans JP",Meiryo,sans-serif;--font-family-display:Prompt,"Hiragino Kaku Gothic ProN","Yu Gothic UI","Noto Sans JP",Meiryo,sans-serif}
.mbar a{white-space:nowrap}
html[lang=en] .mbar a{font-size:13px}
html[lang=ja] .mbar a{font-size:12px}
html[lang|=zh]{--font-family-body:"PingFang SC","Microsoft YaHei","Noto Sans SC","Hiragino Sans GB","Source Han Sans SC",'Noto Sans Thai',sans-serif;--font-family-display:Prompt,"PingFang SC","Microsoft YaHei","Noto Sans SC","Hiragino Sans GB",sans-serif}
html[lang|=zh] .mbar a{font-size:12px}
html[lang|=zh] body{line-break:strict;overflow-wrap:anywhere}
html[lang|=zh] h1,html[lang|=zh] h2,html[lang|=zh] h3{word-break:auto-phrase;overflow-wrap:break-word}
html[lang=hi]{--font-family-body:'Noto Sans Devanagari','Nirmala UI','Kohinoor Devanagari','Mangal','Lohit Devanagari',Prompt,'Noto Sans Thai',sans-serif;--font-family-display:'Noto Sans Devanagari','Nirmala UI','Kohinoor Devanagari','Mangal',Prompt,sans-serif}
html[lang=hi] body{line-height:1.75}
html[lang=hi] h1,html[lang=hi] h2,html[lang=hi] h3,html[lang=hi] .ic b{line-height:1.5}
html[lang=hi] h1{font-size:clamp(28px,5.4vw,50px)}
html[lang=hi] .topbar{line-height:1.7}
html[lang=hi] .btn,html[lang=hi] .schip,html[lang=hi] summary,html[lang=hi] .lng a,html[lang=hi] .mnav a,html[lang=hi] label{line-height:1.6}
html[lang=hi] .mbar a{font-size:12.5px}
html[lang=my]{--font-family-body:'Noto Sans Myanmar','Myanmar Text','Myanmar Sangam MN','Padauk',Prompt,'Noto Sans Thai',sans-serif;--font-family-display:'Noto Sans Myanmar','Myanmar Text','Myanmar Sangam MN','Padauk',Prompt,sans-serif}
html[lang=my] body{line-height:1.85;overflow-wrap:anywhere}
html[lang=my] h1,html[lang=my] h2,html[lang=my] h3,html[lang=my] .ic b{line-height:1.6;overflow-wrap:break-word}
html[lang=my] h1{font-size:clamp(28px,5.4vw,50px)}
html[lang=my] .topbar{line-height:1.8}
html[lang=my] .topbar>div{padding-top:5px;padding-bottom:5px}
html[lang=my] .btn,html[lang=my] .schip,html[lang=my] summary,html[lang=my] .lng a,html[lang=my] .mnav a,html[lang=my] label{line-height:1.7}
html[lang=my] .mbar a{font-size:12px;white-space:normal;line-height:1.5;text-align:center}
html[lang=ja] body{line-break:strict;overflow-wrap:anywhere}
html[lang=ja] h1,html[lang=ja] h2,html[lang=ja] h3{word-break:auto-phrase;overflow-wrap:break-word}
.pgm>.hero.ihero{padding-right:0}
.ihero h1{max-width:none}
.lng{display:inline-flex;align-items:center;gap:2px;margin-left:6px}
.lng a{display:inline-flex;align-items:center;min-height:44px;padding:0 8px;font-size:14px;text-decoration:none;color:var(--text-secondary)}
.lng a[aria-current]{color:var(--text-primary);font-weight:800;text-decoration:underline;text-underline-offset:4px}
.mnav .lng{margin:0;padding-top:6px}
.mnav .lng a{min-height:52px;font-size:16px;padding:0 14px 0 0}
.idraft{margin:0 0 18px;padding:10px 14px;border:1.5px dashed var(--brand-base);border-radius:12px;background:#FFF6F6;color:var(--text-primary);font-size:14px;line-height:1.55}
.idraft b{display:block}
.cnote{margin-top:10px;font-size:13.5px;line-height:1.55;color:var(--text-secondary);max-width:60ch}
.foot .cnote{color:#CFCCC3;margin-bottom:0}
.icards{display:grid;gap:14px;margin-top:28px}
.ic{position:relative;display:block;overflow:hidden;aspect-ratio:3/2;border-radius:16px;background:#0F0F0F;color:#fff;text-decoration:none}
.ic img{width:100%;height:100%;object-fit:cover;display:block}
.ic span{position:absolute;left:0;right:0;bottom:0;display:grid;gap:2px;padding:44px 18px 14px;background:linear-gradient(0deg,rgba(0,0,0,.88),rgba(0,0,0,.7) 55%,rgba(0,0,0,0))}
.ic b{font:700 22px/1.3 var(--font-family-display);text-shadow:0 1px 6px rgba(0,0,0,.8)}
.ic small{font-size:15px;line-height:1.45;text-shadow:0 1px 6px rgba(0,0,0,.8)}
.ipromo{margin-top:14px}.ipromo:empty{margin:0}
.ipromo a{display:flex;align-items:center;min-height:68px;padding:0 16px;border:1.5px solid var(--brand-base);border-radius:12px;background:#FDF0F0;color:var(--text-primary);font-weight:600;line-height:1.4;text-decoration:none}
.ivisit{display:grid;gap:22px}
.ivisit .ph img{width:100%;height:auto;display:block;border-radius:16px}
.ivisit dl{margin:14px 0 0;display:grid;grid-template-columns:auto 1fr;gap:6px 18px}
.ivisit dt{font-weight:700}
.ivisit dd{margin:0}
.spec .s3 small{font-size:14px;color:var(--text-muted);margin-bottom:6px}
.spec .s3 small:last-child{margin-bottom:0}
.thl{margin-top:12px;font-size:14px;color:#CFCCC3}
.thl a{min-height:44px;padding-right:12px}
.fl{display:flex;flex-wrap:wrap;gap:0 4px;margin-top:6px}
@media (min-width:760px){.icards{grid-template-columns:repeat(3,1fr);gap:18px}.ivisit{grid-template-columns:1.1fr 1fr;align-items:center;gap:40px}}
@media (min-width:960px){.mnav .lng{display:none}}
@media (min-width:960px){.ic b{font-size:26px}.ic small{font-size:16px}}
"""


def build(g):
    shell, E, line_url, ic, load = g["shell"], g["E"], g["line_url"], g["ic"], g["load"]
    COURSES, F, F0, A, die, write = g["COURSES"], g["F"], g["F0"], g["A"], g["die"], g["write"]
    LINE_ADD, RACK, PIXEL_ROW, book_backend, shop_js, asset_ver = g["LINE_ADD"], g["RACK"], g["PIXEL_ROW"], g["book_backend"], g["shop_js"], g["asset_ver"]
    sh = jload("shared.json")
    if not g["SHARED_ALL"]:
        die("i18n: the four courses no longer share one price/hours — the EN/JA course pages assume they do")
    thai_price = re.search(r"\d[\d,]*", F0["price"]).group(0)
    hours = F0["learn"]
    intl = sh["intl_price"]
    live = [l for l in LANGS if sh["status"].get(l) == "live"]
    made = []

    for L in LANGS:
        d = jload(L + ".json")
        u = d["ui"]
        draft = sh["status"].get(L) != "live"
        ci = d["courses"]["items"]
        for c in COURSES:
            if c["title"] not in ci:
                die(f"i18n/{L}.json has no translation of {c['title']}")
            if sh["source"].get(c["title"]) != src_hash(c):
                die(f"i18n: the Thai text of {c['title']} changed (courses.json) — update the {L} translation, then set source[{c['title']!r}] in data/i18n/shared.json to {src_hash(c)}")
        v = dict(intl=intl, thai=thai_price, hours=hours)
        note = u.get("contact_note", "")

        def cnote():
            return f'<p class="cnote" lang="{L}">{E(note)}</p>' if note else ""

        def line_btn(msg, label, cls="pri"):
            return f'<a class="btn {cls}" href="{line_url(msg)}" rel="noopener"><span class="dot"></span>{E(label)}</a>'

        def alts(page):
            return alts_of(page, live) if live and not draft else []   # a draft page names no alternates

        def langbar(page):
            cur = {"th": PAGES[page], **{l: path_of(l, page) for l in LANGS}}
            names = {"th": "ไทย", **{l: jload(l + ".json")["ui"]["name"] for l in LANGS}}
            links = "".join(f'<a href="{cur[k]}" hreflang="{hl(k) if k != 'th' else k}" lang="{hl(k) if k != 'th' else k}"{" aria-current=true" if k == L else ""}>{names[k]}</a>' for k in ("th", *LANGS))
            return f'<span class="lng" role="group" aria-label="{E(u["nav_lang"])}">{links}</span>'

        def foot(page):
            lk = (("/courses/#teachers", u["instructors"]), ("/game/", u["games"]), ("/content/", u["videos"]))
            thl = f'<p class="thl">{E(u["thai_links"])}: ' + " · ".join(f'<a href="{h}" lang="th">{E(t)} {E(u["thai"])}</a>' for h, t in lk) + "</p>"
            return ('<footer class="foot"><div class="foot-in">'
                    f'<div class="foot-cta"><b>{E(u["foot_cta"])}</b><a class="btn pri" href="{LINE_ADD}" rel="noopener"><span class="dot"></span>{E(u["foot_btn"])}</a></div>{cnote()}'
                    f'<div class="rackband">{g["siam_skyline"].svg(E(u["skyline"]))}</div>'
                    f'<div class="foot-cols"><div><b>DJ LAB SIAM</b><p>{E(u["foot_addr"])}</p></div>'
                    f'<div><p>{E(u["foot_open"])}<br><a href="tel:+6622525868">+66 2 252 5868</a> · <a href="tel:+66886560464">+66 88 656 0464</a><br>LINE @djlabsiam</p></div>'
                    f'<div><a href="{u["privacy_href"]}">{E(u["privacy"])}</a>{thl}</div></div>@@PIXEL@@'
                    f'<p class="credit">{E(u["credit"])}</p></div></footer>')

        def mbar(page):
            here = {"home": path_of(L, "home"), "shop": path_of(L, "shop"), "courses": path_of(L, "courses")}
            items = ((path_of(L, "home"), u["nav_home"], "home"), (path_of(L, "shop"), u["nav_shop"], "shop"), (path_of(L, "courses"), u["nav_courses"], "courses"), ("/book/?lang=en", u["bar_book"], "book"))
            links = "".join(f'<a href="{h}"{" aria-current=page" if k == page else ""}>{E(t)}</a>' for h, t, k in items)
            return f'<nav class="mbar" aria-label="{E(u["bar_label"])}">{links}<a class="ln" href="{line_url(u["line_general"])}" rel="noopener">{E(u["bar_line"])}</a></nav>\n'

        def page(pk, title, desc, body, active, script="", css_extra="", head_extra=""):
            ui = dict(lang=hl(L), locale=u["locale"], skip=u["skip"], logo_alt=u["logo_alt"], home=path_of(L, "home"), nav_label=u["nav_label"], mnav_label=u["mnav_label"],
                      menu=u["menu"], contact=u["contact"], member=u["member"], pixel=u["pixel"], alts=alts(pk), foot=foot(pk), mbar=mbar(pk), langbar=langbar(pk),
                      strip=f'<div class="topbar"><div><span><b>{E(u["strip_b"])}</b> {E(u["strip_rest"])}</span><span>{E(u["strip_place"])}</span></div></div>',
                      nav=[(u["nav_home"], path_of(L, "home"), "home"), (u["nav_shop"], path_of(L, "shop"), "shop"), (u["nav_courses"], path_of(L, "courses"), "courses"), (u["nav_book"], "/book/?lang=en", "book")])
            banner = ""
            if draft:
                banner = f'<div class="idraft" role="note"><b>{E(u["draft_banner"])}</b>{E(note)}</div>' if note else f'<div class="idraft" role="note"><b>{E(u["draft_banner"])}</b></div>'
            elif note:
                banner = f'<div class="idraft" role="note">{E(note)}</div>'
            return shell(path_of(L, pk), title, desc, banner + body, robots="noindex,follow" if draft else None, ui=ui, active=active, script=script,
                         css_extra=I18N_CSS + css_extra, head_extra=head_extra, line_msg=u["line_general"])

        # ───────── home ─────────
        h = d["home"]
        api, key = book_backend()
        rpc = api.split("/rest/v1/")[0] + "/rest/v1/rpc/bot_promotions"
        cards = "".join(f'<a class="ic" href="{href}"><img src="{src}" width="{w}" height="{ht}" alt="{E(alt)}" loading="lazy" decoding="async"><span><b>{E(t)}</b><small>{E(dd)}</small></span></a>'
                        for href, src, w, ht, alt, t, dd in (
                            (path_of(L, "shop"), "/assets/img/home-shop-800.webp", 800, 600, h["shop_alt"], h["shop_t"], h["shop_d"]),
                            (path_of(L, "courses"), "/assets/img/course-photo-basic-dj-800.webp", 800, 533, h["learn_alt"], h["learn_t"], h["learn_d"].format(**v)),
                            ("/book/?lang=en", g["PRACTICE_POSTER"], 1280, 720, h["room_alt"], h["room_t"], h["room_d"])))
        if h.get("date_fmt"):   # a language with its own numeric date pattern ({d} {m} {y}); en/ja keep their own wording below
            datejs = "'" + h["date_fmt"].replace("{d}", "'+(+m[3])+'").replace("{m}", "'+(+m[2])+'").replace("{y}", "'+m[1]+'") + "'"
        else:
            datejs = "L==='ja'?(+m[1])+'年'+(+m[2])+'月'+(+m[3])+'日':(+m[3])+' '+M[+m[2]-1]+' '+m[1]"
        promo_js = ("<script>(function(){var b=document.querySelector('.ipromo');if(!b)return;var k=b.dataset.key,L=" + json.dumps(L) + ",T=" + json.dumps(h["promo"], ensure_ascii=False) + ",T2=" + json.dumps(h["promo_nodate"], ensure_ascii=False) +
                    ",M=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];"
                    "fetch(b.dataset.rpc,{method:'POST',headers:{apikey:k,Authorization:'Bearer '+k,'Content-Type':'application/json'},body:'{}'}).then(function(r){if(!r.ok)throw 0;return r.json()})"
                    ".then(function(l){var p=Array.isArray(l)&&l[0];if(!p||typeof p.name!=='string'||!p.name.trim())return;var m=/^(\\d{4})-(\\d{2})-(\\d{2})$/.exec(p.endDate||''),a=document.createElement('a');"
                    "a.href='https://line.me/R/oaMessage/%40djlabsiam/?'+encodeURIComponent(" + json.dumps(u["line_promo"]) + ");a.rel='noopener';"   # the promotion's Thai name is never shown or sent
                    "a.textContent=m?T.replace('{date}'," + datejs + "):T2;b.appendChild(a)}).catch(function(){})})();</script>\n")
        body = (f'<section class="hero ihero"><h1>{E(h["h1"])}</h1>'
                f'<nav class="icards" aria-label="{E(h["h1"])}">{cards}</nav>'
                f'<div class="ipromo" data-rpc="{E(rpc)}" data-key="{E(key)}"></div></section>'
                f'<section class="ivisit"><div class="ph"><img src="/assets/img/location-wide.webp" width="1600" height="587" alt="{E(h["photo_alt"])}" loading="lazy" decoding="async"></div>'
                f'<div><h2>{E(h["visit_h2"])}</h2><dl><dt>{E(h["visit_addr"])}</dt><dd>{E(u["foot_addr"])}</dd><dt>{E(h["visit_open"])}</dt><dd>{E(u["foot_open"])}</dd>'
                f'<dt>{E(h["visit_tel"])}</dt><dd><a href="tel:+6622525868">+66 2 252 5868</a> · <a href="tel:+66886560464">+66 88 656 0464</a></dd></dl>'
                f'<div class="cta"><a class="btn pri" href="https://maps.google.com/?cid=14947686714332238791" target="_blank" rel="noopener">{E(h["visit_map"])} {ic("ext", 18)}</a>'
                f'{line_btn(u["line_general"], u["line_btn"], "sec")}</div>{cnote()}</div></section>'
                f'<section class="endcta"><h2>{E(u["foot_cta"])}</h2><div class="cta">{line_btn(u["line_general"], u["foot_btn"])}'
                f'<a class="btn sec" href="tel:+6622525868">{ic("phone", 18)} {E(h["visit_call"])} +66 2 252 5868</a></div>{cnote()}</section>')
        made.append(write(path_of(L, "home"), page("home", h["title"], h["description"], body, "", script=promo_js)))

        # ───────── courses ─────────
        cs = d["courses"]
        lab = cs["labels"]

        def course_row(c):
            it = ci[c["title"]]
            rows = [("prereq", it["prereq"])] if it["prereq"] else [("prereq", cs["none"])]
            li = "".join(f'<li><b>{E(lab[k])}:</b> {E(t)}</li>' for k, t in rows)
            if it["tracks"]:
                tr = "".join(f'<li>{("<b>" + E(n) + "</b> — ") if n else ""}{E(t)}</li>' for n, t in it["tracks"])
                li += f'<li><b>{E(lab["tracks"])}:</b><ul class="tracks">{tr}</ul></li>'
            for k in ("content", "equipment", "schedule"):
                if it[k]:
                    li += f'<li><b>{E(lab[k])}:</b> {E(it[k])}</li>'
            msg = u["line_course"].format(course=c["title"])
            return (f'<article class="course" id="{g["cid"](c["title"])}"><div class="c-a"><div class="c-t"><h2>{E(c["title"])}</h2></div><p class="fit">{E(it["for"])}</p>'
                    f'<div class="spec"><div class="s1"><span class="k">{E(lab["format"])}</span><b>{E(cs["format"])}</b></div>'
                    f'<div class="s2"><span class="k">{E(lab["hours"])}</span><b>{E(it["hours"])}</b></div>'
                    f'<div class="s3"><span class="k">{E(lab["price"])}</span><b class="price">{intl} THB</b><small>{E(cs["price_intl_short"])}</small>'
                    f'<b class="price">{thai_price} THB</b><small>{E(cs["price_th_short"])}</small></div></div>'
                    f'<div class="buy">{line_btn(msg, cs["btn_ask"].format(course=c["title"]))}</div></div>'
                    f'<div class="c-b"><h3>{E(lab["details"])}</h3><ul class="bl">{li}</ul></div></article>')

        faq = "".join(f'<details class="q"{" open" if i == 0 else ""}><summary>{E(x["q"])}</summary><p>{E(x["a"].format(**v))}</p></details>' for i, x in enumerate(cs["faq"]))
        body = (f'<section class="hero">{g["GEAR_HERO"]}<h1>{E(cs["h1"])}</h1><p class="lede">{E(cs["intro"])}</p>'
                f'<p class="shared"><b>{E(cs["facts"].format(**v))}</b><br>{E(cs["price_intl"].format(**v))}<br>{E(cs["price_th"].format(**v))}<br>{E(cs["instructor_note"])}</p>'
                f'<div class="cta">{line_btn(u["line_general"], cs["btn_top"])}<a class="btn sec" href="#faq">{E(cs["btn_faq"])}</a></div>{cnote()}</section>'
                f'<section class="courses" aria-label="{E(cs["h1"])}">{"".join(course_row(c) for c in COURSES)}</section>'
                f'<section class="faq" id="faq"><h2>{E(cs["faq_h2"])}</h2><div class="qs">{faq}</div></section>'
                f'<section class="endcta"><h2>{E(cs["end_h2"])}</h2><div class="cta">{line_btn(u["line_general"], u["line_btn"])}'
                f'<a class="btn sec" href="tel:+6622525868">{ic("phone", 18)} {E(u["call"])} +66 2 252 5868</a></div>{cnote()}</section>')
        made.append(write(path_of(L, "courses"), page("courses", cs["title"].format(**v), cs["description"].format(**v), body, "courses")))

        # ───────── shop ─────────
        sp = d["shop"]
        cats = "".join(f'<button class="schip" type="button" data-cat="{k}" aria-pressed="{"true" if k == "all" else "false"}">{E(t)}</button>' for k, t in sp["cats"].items())
        sorts = "".join(f'<option value="{k}">{E(t)}</option>' for k, t in sp["sorts"].items())
        body = (g["SHOP_SYMBOLS"] +
                f'<section class="hero shead"><h1>{E(sp["h1"])}</h1><p class="lede">{E(sp["lede"])}</p>'
                f'<div class="cta">{line_btn(u["line_general"], sp["btn_line"])}<a class="btn sec" href="{path_of(L, "courses")}">{E(sp["btn_courses"])}</a></div>{cnote()}</section>'
                f'<section id="catalog" aria-label="{E(sp["aria_catalog"])}"><div class="sbar"><div class="schips" role="group" aria-label="{E(sp["aria_cats"])}">{cats}</div>'
                f'<div class="stools"><label>{E(sp["search"])} <input type="search" id="sq" placeholder="{E(sp["placeholder"])}" autocomplete="off" maxlength="60" enterkeyhint="search"></label>'
                f'<label><input type="checkbox" id="sstock"> {E(sp["stock_only"])}</label>'
                f'<label>{E(sp["sort"])} <select id="ssort">{sorts}</select></label></div></div>'
                f'<p class="scount" id="scount" aria-live="polite"></p>'
                f'<div class="snone" id="snone" role="status" hidden><p></p><a class="btn pri sm" href="{LINE_ADD}" rel="noopener"><span class="dot"></span>{E(sp["ask"])}</a></div>'
                f'<div class="sgrid wait" id="sgrid"></div>'
                f'<div style="text-align:center;margin-top:24px"><button class="btn sec" id="smore" type="button" hidden>{E(sp["more"])}</button></div>'
                f'<p class="snote">{E(sp["note"])}</p>{cnote()}</section>')
        made.append(write(path_of(L, "shop"), page("shop", sp["title"], sp["description"], body, "shop", css_extra=g["SHOP_CSS"],
                                                   script=localize_shop_js(shop_js(), sp, u, g) + f'<script src="/assets/js/mobile.js?v={asset_ver("assets/js/mobile.js")}" defer></script>' + chr(10))))
    return made


def q(s):
    """a JavaScript single-quoted literal"""
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ") + "'"


def tpl(text, parts):
    """'Showing {a} of {b}' -> JS expression 'Showing '+list.length+' of '+rows.length (word order differs per language)"""
    out = []
    for piece in re.split(r"(\{\w+\})", text):
        m = re.fullmatch(r"\{(\w+)\}", piece)
        if m:
            out.append(parts[m.group(1)])
        elif piece:
            out.append(q(piece))
    return "+".join(out) or "''"


THNAME_JS = r"""var THN=@@T@@;
function thname(n){return String(n).replace(/\(([^()]*[\u0e01-\u0e5b][^()]*)\)/g,function(m,w){return THN[w.trim()]?'('+THN[w.trim()]+')':m})}   /* product names come from the shop database (Thai in a few): known Thai words in brackets are shown in this language, anything else stays as written */
"""


def localize_shop_js(js, sp, u, g):
    """the Thai shop script with every Thai sentence replaced by this language's text (a replacement that finds nothing stops the build: the script changed, update the table)"""
    j = sp["js"]
    cat = sp["cats"]
    pre, post = u["line_product"].split("{model}")
    pairs = [
        ("headphones:'หูฟัง',speaker:'ลำโพง',cable:'สาย',accessory:'อุปกรณ์เสริม'", f"headphones:{q(cat['headphones'])},speaker:{q(cat['speaker'])},cable:{q(cat['cable'])},accessory:{q(cat['accessory'])}"),
        ("v.setAttribute('alt','โลโก้ DJ LAB SIAM แบบ 3 มิติ')", f"v.setAttribute('alt',{q(j['logo_alt'])})"),
        ("b.textContent='วางในห้องของคุณ (AR)'", f"b.textContent={q(j['logo_ar'])}"),
        ("'สอบถามราคารวมของชุดทาง LINE'", q(j["set_unknown"])),
        ("'รวม '", q(j["total"])),
        ("'ราคาปกติรวม VAT 7% แล้ว ไม่ใช่ราคาโปรโมชันชุด ราคาชุดจริงและสต็อกสอบถามทีมงาน'", q(j["set_note"])),
        ("'ขอใบเสนอราคาทั้งชุดทาง LINE'", q(j["set_quote"])),
        ("encodeURIComponent('สนใจชุด '+q.title)", f"encodeURIComponent({q(j['line_set'])}+q.title)"),
        ("m3.setAttribute('aria-label','โมเดล 3 มิติ '+p.name)", f"m3.setAttribute('aria-label',{q(j['m3_title'])}+p.name)"),
        ("x.setAttribute('aria-label','ปิด')", f"x.setAttribute('aria-label',{q(j['close'])})"),
        ("""'ต้องการดูขนาดจริงในห้อง: เปิดหน้านี้บนมือถือหรือแท็บเล็ต แล้วกด "วางเครื่องในห้องของคุณ (AR)" ชี้กล้องไปที่พื้นหรือโต๊ะ'""", q(j["m3_arhint"])),
        ("'ลากเพื่อหมุน · บีบ/เลื่อนล้อเมาส์เพื่อซูม'", q(j["m3_hint"])),
        ("'โมเดล 3 มิติของชุด '", q(j["m3_alt_set"])),
        ("'โมเดล 3 มิติของ '", q(j["m3_alt"])),
        ("'วางเครื่องในห้องของคุณ (AR)'", q(j["ar"])),
        ("'วางทั้งชุดในห้อง (AR)'", q(j["ar_set"])),
        ("{t:'เดี่ยว',s:null}", "{t:" + q(j["single"]) + ",s:null}"),
        ("{t:'ชุด '+q.title,s:q}", "{t:" + q(j["set"]) + "+q.title,s:q}"),
        ("'แบรนด์อื่น'", q(j["other_brand"])),
        ("p.in_stock?'มีของ':'สั่งจอง/สอบถามสต็อก'", f"p.in_stock?{q(j['in_stock'])}:{q(j['out_stock'])}"),
        ("el('a','btn pri sm','ถามทาง LINE')", f"el('a','btn pri sm',{q(sp['ask'])})"),
        ("encodeURIComponent('สนใจ '+p.name)", f"encodeURIComponent({q(pre)}+(p.raw||p.name)+{q(post)})"),
        ("el('button','btn sec sm','ดู 3D')", f"el('button','btn sec sm',{q(j['view3d'])})"),
        ("'ดูโมเดล 3 มิติของ '", q(j["view3d_label"])),
        ("'แสดง '+list.length+' จาก '+rows.length+' รายการ'", tpl(j["showing"], {"a": "list.length", "b": "rows.length"})),
        ("""'ไม่พบรุ่น "'+q.trim()+'" '+(only?'ในรายการที่มีของ':'ในรายการ')+' ลองคำอื่น หรือถามทีมงานทาง LINE @djlabsiam'""", tpl(j["none"], {"q": "q.trim()", "where": f"(only?{q(j['where_stock'])}:{q(j['where_all'])})"})),
        ("encodeURIComponent('สนใจ '+q.trim())", f"encodeURIComponent({q(pre)}+q.trim()+{q(post)})"),
        ("'กำลังโหลดรายการสินค้า…'", q(j["loading"])),
        ("p.price=Number(p.price);p.g=group(p);return p", "p.price=Number(p.price);p.g=group(p);p.raw=p.name;p.name=thname(p.name);return p"),
        ("function brand(b){", THNAME_JS.replace("@@T@@", json.dumps(j["product_words"], ensure_ascii=False)) + "function brand(b){"),
        ("'โหลดรายการสินค้าไม่สำเร็จ ลองใหม่อีกครั้ง หรือถามทีมงานทาง LINE @djlabsiam'", q(j["error"])),
        ("el('button','btn sec sm','ลองใหม่')", f"el('button','btn sec sm',{q(j['retry'])})"),
    ]
    for old, new in pairs:
        if old not in js:
            g["die"](f"i18n: the shop script no longer contains {old[:50]!r} — update localize_shop_js() in tools/i18n_pages.py")
        js = js.replace(old, new)
    rest = [ln for ln in js.split("\n") if "var CATMAP=" not in ln and not ln.startswith("var THN=")]   # CATMAP keys are the shop database's own (Thai) category names, matched against data — never shown
    left = re.findall(r"[\u0e01-\u0e3a\u0e40-\u0e5b]+", "\n".join(rest))
    if left:
        g["die"](f"i18n: Thai text left in the shop script: {left[:6]} — add it to localize_shop_js()")
    return js
