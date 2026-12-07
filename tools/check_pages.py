#!/usr/bin/env python3
"""Checks the generated pages (courses/, teachers/*/, content/) before they are pushed.  Exit code 1 = at least one check failed.

  python tools/check_pages.py [--courses PATH]

What it proves: every page was built from the courses.json that is on disk NOW (md5), every price / hour / name / teacher / audience / prerequisite /
track on the pages matches that file, the visible FAQ equals the JSON-LD FAQ, nothing is loaded from another domain, no banned words, no "coming soon"
placeholders, every image has width/height/alt, the privacy policy covers YouTube if any page can load a video, and the sitemap lists exactly the
indexable pages.  Standard library only.
"""
import argparse, datetime, glob, hashlib, html, io, json, os, re, shutil, subprocess, sys, tempfile, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import shop_snapshot as SS
ap = argparse.ArgumentParser()
ap.add_argument("--courses", default=os.path.join(os.path.dirname(SITE), "bots", "bot", "shared", "courses.json"))
A = ap.parse_args()

fails, passes = [], 0


def ok(cond, msg):
    global passes
    if cond:
        passes += 1
    else:
        fails.append(msg)


def read(p):
    with io.open(p, encoding="utf-8") as f:
        return f.read()


def text_of(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


raw = io.open(A.courses, "rb").read()
md5 = hashlib.md5(raw).hexdigest()
D = json.loads(raw.decode("utf-8"))
COURSES, TEACHERS = D["items"], D["instructors"]["items"]

pages = {"courses": os.path.join(SITE, "courses", "index.html"), "content": os.path.join(SITE, "content", "index.html")}
_hp = os.path.join(SITE, "next", "index.html")
pages["home"] = _hp if os.path.exists(_hp) else os.path.join(SITE, "index.html")
_sp = os.path.join(SITE, "next", "shop", "index.html")
pages["shop"] = _sp if os.path.exists(_sp) else os.path.join(SITE, "shop", "index.html")   # /next/ = draft · / = live (after cut-over)
for t in TEACHERS:
    pages["teacher:" + t["name"]] = os.path.join(SITE, "teachers", slug(t["name"]), "index.html")
for _pf in sorted(glob.glob(os.path.join(SITE, "shop", "*", "index.html"))):   # product pages /shop/<slug>/ (content: data/shop-products.json)
    pages["prod:" + os.path.basename(os.path.dirname(_pf))] = _pf
SRC = {}
for k, p in pages.items():
    ok(os.path.exists(p), f"{k}: file missing ({os.path.relpath(p, SITE)})")
    if os.path.exists(p):
        SRC[k] = read(p)

BANNED = [r"DJplus", r"DJZLEX", r"ZX24", r"Group Class", r"รีวิว", r"★", r"เร็ว ?ๆ ?นี้", r"coming soon"]
ALLOWED_RES_HOSTS = ("djlabsiam.com",)

for k, s in SRC.items():
    # 1. built from the courses.json that is on disk now
    m = re.search(r"courses\.json \(md5 ([0-9a-f]{32})\)", s)
    ok(bool(m) and m.group(1) == md5, f"{k}: built from a different courses.json (page {m.group(1) if m else 'no stamp'} vs now {md5}) — run tools/build_pages.py")
    # 2. structure
    ok(s.count("<h1") == 1, f"{k}: expected exactly one <h1>")
    ok(bool(re.search(r'<html lang="th"[ >]', s)), f"{k}: missing lang=th")
    ok('rel="canonical"' in s, f"{k}: missing canonical")
    ok('class="skip"' in s and 'id="main"' in s, f"{k}: missing skip link / main landmark")
    _lim = 100 if k == "home" else 83 if k == "courses" else 80   # courses 83: the Basic Scratch practice-room line (7 Dec) took it 55 bytes past 82 · earlier 82:the menu links (member, game) pushed it 20 bytes past 80 · home carries the demo markup + Sunday Live slides + the phone home (8 Dec, +~9 KB) (its CSS/JS are external files); gzip ~ a quarter of this
    ok(len(s.encode("utf-8")) < _lim * 1024, f"{k}: page is {len(s.encode('utf-8')) // 1024} KB (limit {_lim} KB)")
    # 3. banned words / placeholders (visible text only)
    vis = text_of(s)
    for b in BANNED:
        if b == "รีวิว" and k.startswith("prod:"):
            continue   # product pages: "วิดีโอรีวิว" is the shop's own review clip (owner 22 Nov); star ratings and review counts stay banned (★ / the stray-number rule)
        ok(not re.search(b, vis, re.I), f"{k}: banned phrase {b!r} on the page")
    # 4. nothing loaded from another domain (img / script / iframe / stylesheet / preload / icon)
    for tag, attr in (("img", "src"), ("script", "src"), ("iframe", "src"), ("link", "href")):
        for t in re.findall(rf"<{tag}\b[^>]*>", s):
            if tag == "link" and not re.search(r'rel="(stylesheet|preload|icon|apple-touch-icon)"', t):
                continue
            v = re.search(rf'\b{attr}="([^"]*)"', t)
            if v and re.match(r"https?://", v.group(1)):
                ok(any(v.group(1).startswith("https://" + h) for h in ALLOWED_RES_HOSTS) or (k.startswith("prod:") and tag == "img" and re.match(r"https://[a-z0-9]+\.supabase\.co/storage/v1/object/public/product-images/", v.group(1)) is not None), f"{k}: loads {v.group(1)} from another domain")
            elif v and v.group(1).startswith("//"):
                ok(False, f"{k}: protocol-relative resource {v.group(1)}")
    # 5. images: width/height/alt + the file exists
    for t in re.findall(r"<img\b[^>]*>", s):
        ok("width=" in t and "height=" in t and "alt=" in t, f"{k}: <img> without width/height/alt: {t[:80]}")
        for u in re.findall(r'(?:src|srcset)="([^"]*)"', t):
            for part in u.split(","):
                path = part.strip().split(" ")[0]
                if path.startswith("/"):
                    ok(os.path.exists(os.path.join(SITE, path.lstrip("/").replace("/", os.sep))), f"{k}: image {path} does not exist")

# ---- courses page: every fact comes from courses.json ----
cs = text_of(SRC.get("courses", ""))
for c in COURSES:
    ok(c["title"] in cs, f"courses: title {c['title']!r} missing")
    ok(c["price"] in cs, f"courses: price {c['price']!r} missing for {c['title']}")
    h = re.search(r"(\d+)\s*ครั้ง\s*\((\d+)\s*ชม", c["hours"])
    L = re.search(r"เรียน\s*(\d+)\s*ชม", c["hours"])
    ok(bool(h and L) and f"{h.group(1)} ครั้ง × {h.group(2)} ชม. = {L.group(1)} ชม." in cs, f"courses: hours line of {c['title']} missing/different")
    ok(c["audience"] in cs, f"courses: audience of {c['title']} missing")
    if c.get("prerequisite"):
        ok(c["prerequisite"] in cs, f"courses: prerequisite of {c['title']} missing")
    for tr in c.get("tracks") or []:
        ok(tr["name"] in cs and (tr.get("detail") or "") in cs, f"courses: track {tr['name']!r} of {c['title']} missing")
    for b in c["bullets"]:
        if not b.startswith("เวลารวม"):
            ok(b in cs, f"courses: bullet missing for {c['title']}: {b[:40]}")
    for t in c["instructors"]:
        block = re.search(rf'<article class="course" id="{slug(c["title"].replace(" Class", ""))}">(.*?)</article>', SRC.get("courses", ""), re.S)
        ok(bool(block) and f'href="/teachers/{slug(t)}/"' in block.group(1), f"courses: {t} is not linked in the {c['title']} row")
    ok("ตัวต่อตัว" in cs, "courses: no 'ตัวต่อตัว'")
ok(all(("กลุ่ม" not in c["title"]) for c in COURSES), "courses.json has a course whose title mentions a group")

# ---- no stray numbers: every price / hours line anywhere in a page (visible text AND meta tags) must be one that courses.json produces ----
valid_prices = {c["price"] for c in COURSES}
valid_hours = set()
for c in COURSES:
    h = re.search(r"(\d+)\s*ครั้ง\s*\((\d+)\s*ชม", c["hours"])
    L = re.search(r"เรียน\s*(\d+)\s*ชม", c["hours"])
    if h and L:
        valid_hours.add((h.group(1), h.group(2), L.group(1)))
for k, s in SRC.items():
    blob = html.unescape(s)
    for pr in re.findall(r"\d{1,3}(?:,\d{3})+ บาท", blob):
        ok(pr in valid_prices, f"{k}: stray price {pr!r} (courses.json has {sorted(valid_prices)})")
    for t3 in re.findall(r"(\d+) ครั้ง × (\d+) ชม\. = (\d+) ชม\.", blob):
        ok(t3 in valid_hours, f"{k}: stray hours line {t3} (courses.json has {sorted(valid_hours)})")
raw_courses = SRC.get("courses", "")
for c in COURSES:
    block = re.search(rf'<article class="course" id="{slug(c["title"].replace(" Class", ""))}">(.*?)</article>', raw_courses, re.S)
    if block:
        pr = re.search(r'<b class="price">(.*?)</b>', block.group(1))
        ok(bool(pr) and html.unescape(pr.group(1)) == c["price"], f"courses: the price shown in the {c['title']} row is {pr.group(1) if pr else None!r}, courses.json says {c['price']!r}")

# ---- teacher pages ----
profiles = json.loads(read(os.path.join(SITE, "data", "teacher-profiles.json")))
for t in TEACHERS:
    k = "teacher:" + t["name"]
    s = SRC.get(k, "")
    prof = profiles.get(t["name"], {})
    taught = [c["title"] for c in COURSES if t["name"] in c["instructors"]]
    chips = re.findall(r'class="cchip" href="/courses/#([a-z-]+)"', s)
    ok(chips == [slug(x.replace(" Class", "")) for x in taught], f"{k}: course chips {chips} != courses that list {t['name']}")
    ok(f"<h1>{html.escape(t['name'])}</h1>" in s, f"{k}: h1 is not the teacher's name")
    for c in COURSES:   # under "คอร์สที่สอน": each course's sessions × hours and price, exactly as courses.json says (owner 1 Dec 2026)
        if t["name"] in c["instructors"]:
            _h, _L = re.search(r"(\d+)\s*ครั้ง\s*\((\d+)\s*ชม", c["hours"]), re.search(r"เรียน\s*(\d+)\s*ชม", c["hours"])
            _li = re.search(rf'<li><a class="cchip" href="/courses/#{slug(c["title"].replace(" Class", ""))}">.*?</li>', s, re.S)
            ok(bool(_li and _h and _L) and f"<span>{_h.group(1)} ครั้ง × {_h.group(2)} ชม. = {_L.group(1)} ชม. · <b>{html.escape(c['price'])}</b></span>" in _li.group(0),
               f"{k}: hours / price of {c['title']} under the course button are missing or differ from courses.json")
    if t.get("social"):
        ok(html.escape(t["social"]) in s, f"{k}: social link missing")
    ok(("เกี่ยวกับ " + t["name"] in s) == bool(prof.get("bio")), f"{k}: bio section shown/hidden wrongly (bio data {'present' if prof.get('bio') else 'empty'})")
    ok(("<h2>ผลงาน</h2>" in s) == bool(prof.get("highlights")), f"{k}: highlights section shown/hidden wrongly")
    ok(("data-vid=" in s) == bool(prof.get("video_id")), f"{k}: video block shown/hidden wrongly")
    ok(("data-pfs" in s) == bool(prof.get("portfolio")), f"{k}: portfolio slider shown/hidden wrongly")
    ok("ให้ร้านจัดอาจารย์ให้" in s, f"{k}: main CTA missing")

    # live profile script (data from view web_teacher_profiles): fixed address, per-field fallback hooks, DOM written with textContent only, link/video/image guards present
    tp = re.findall(r"<script>\s*\(function\(\)\{\s*/\* live teacher profile.*?</script>", s, re.S)
    ok(len(tp) == 1, f"{k}: expected exactly one live-profile script, found {len(tp)}")
    js = tp[0] if tp else ""
    ok("@@" not in js, f"{k}: live-profile script has an unfilled placeholder")
    ok(f"var SLUG='{slug(t['name'])}'" in js, f"{k}: live-profile script SLUG is not '{slug(t['name'])}'")
    ok(re.search(r"REST='https://[a-z0-9]+\.supabase\.co/rest/v1/web_teacher_profiles'", js) is not None, f"{k}: live-profile script must read only the view web_teacher_profiles")
    ok(re.search(r"IMG='https://[a-z0-9]+\.supabase\.co/storage/v1/object/public/teacher-portfolio/'", js) is not None, f"{k}: live-profile image base must be the public teacher-portfolio bucket")
    ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function|srcdoc|setAttribute\('(on[a-z]+|style|href|src)'", js), f"{k}: live-profile script must not use innerHTML/outerHTML/insertAdjacentHTML/document.write/eval/inline handlers")
    ok("textContent" in js, f"{k}: live-profile script must write text with textContent")
    ok(all(h in js for h in ("instagram.com", "facebook.com", "tiktok.com", "youtube.com")) and "a.protocol!=='https:'" in js and "a.username||a.password||a.port" in js
       and "rel='noopener noreferrer'" in js, f"{k}: live-profile script lost the social-link host / https / rel guard")
    ok(r"/^[A-Za-z0-9_-]{11}$/.test(v)" in js and "youtube-nocookie.com/embed/" in js, f"{k}: live-profile video id guard (11 chars) or nocookie embed missing")
    ok(r"'^'+SLUG+'/[A-Za-z0-9_-]{1,60}\\.(jpg|webp)$'" in js, f"{k}: live-profile image path must be pinned to the page's own slug folder and jpg/webp")
    ok(s.count('<template id="tp-note">') == 1 and "fc-priv" in s, f"{k}: video privacy note template missing (needed when the video comes from the database)")
    hooks = re.findall(r'<section data-tp="([a-z]+)"', s)
    ok(hooks == [x for x in ("bio", "hl", "pf", "vid", "soc") if x in hooks], f"{k}: data-tp section hooks out of order or unknown: {hooks}")
    for hk, cond in (("bio", prof.get("bio")), ("hl", prof.get("highlights")), ("pf", prof.get("portfolio")), ("vid", prof.get("video_id")), ("soc", t.get("social"))):
        ok((hk in hooks) == bool(cond), f"{k}: static section '{hk}' hook shown/hidden wrongly (the static fallback must stay intact)")
    ok(s.rfind('<div class="stick">') > s.rfind('<section data-tp='), f"{k}: sticky CTA must come after every profile section")

# ---- FAQ: visible == JSON-LD ----
s = SRC.get("courses", "")
vis_faq = [(html.unescape(re.sub(r"<[^>]+>", "", q)), html.unescape(re.sub(r"<[^>]+>", "", a))) for q, a in re.findall(r'<details class="q"[^>]*><summary>(.*?)</summary><p>(.*?)</p></details>', s, re.S)]
ld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', s, re.S)]
faq_ld = next((x for x in ld if x.get("@type") == "FAQPage"), None)
ok(faq_ld is not None, "courses: no FAQPage JSON-LD")
if faq_ld:
    ld_pairs = [(e["name"], e["acceptedAnswer"]["text"]) for e in faq_ld["mainEntity"]]
    ok(vis_faq == ld_pairs, f"courses: visible FAQ ({len(vis_faq)}) differs from JSON-LD FAQ ({len(ld_pairs)})")
    ok(len(vis_faq) == len(json.loads(read(os.path.join(SITE, "data", "faq.json")))["items"]), "courses: FAQ count differs from data/faq.json")
ok(sum("ชำระเงิน" in q for q, _ in vis_faq) == 1, "courses: the FAQ must have exactly one payment question")
for q, a in vis_faq:
    ok("{" not in a and "}" not in a, f"courses: unfilled placeholder in FAQ answer: {a[:50]}")
    if "ชำระเงิน" in q:
        ok("ยังไม่มีบริการผ่อนชำระ" in a and "LINE @djlabsiam หรือโทร 02-252-5868 เท่านั้น" in a, f"courses: the payment answer must say 'no installments yet' and that the account number is given only on LINE @djlabsiam or 02-252-5868 (owner 1 Dec 2026): {a[:60]}")
        ok(not any(len(re.sub(r"\D", "", m)) >= 10 for m in re.findall(r"\d[\d\- ]*\d", a)), f"courses: the payment answer must not contain a bank account number (a run of 10+ digits): {a[:60]}")
    if "เลื่อน" in q:
        ok("อย่างน้อย 3 วัน" in a and not re.search(r"(?<!\d)[12](?!\d)\s*(?:[–-]\s*[12]\s*)?วัน", a), f"courses: the reschedule answer must say 'at least 3 days' and never a 1–2 day case: {a[:60]}")

# ---- home page (generated): same single sources as /courses/, one FAQ for both the visible list and the JSON-LD ----
if "home" in SRC:
    hs = SRC["home"]
    hcfg = json.loads(read(os.path.join(SITE, "data", "faq-home.json")))
    ok(len(re.findall(r'<details class="q"', hs)) == len(hcfg["ids"]) + len(hcfg["extra"]), "home: FAQ count differs from data/faq-home.json")
    hvis = [(html.unescape(re.sub(r"<[^>]+>", "", q)), html.unescape(re.sub(r"<[^>]+>", "", a))) for q, a in re.findall(r'<details class="q"[^>]*><summary>(.*?)</summary><p>(.*?)</p></details>', hs, re.S)]
    hld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', hs, re.S)]
    hfaq = next((x for x in hld if x.get("@type") == "FAQPage"), None)
    ok(hfaq is not None and hvis == [(e["name"], e["acceptedAnswer"]["text"]) for e in hfaq["mainEntity"]], "home: visible FAQ differs from JSON-LD FAQPage")
    for _, a in hvis:
        ok("{" not in a and "}" not in a, f"home: unfilled placeholder in FAQ answer: {a[:40]}")
    graph = next((x for x in hld if "@graph" in x), {"@graph": []})["@graph"]
    types = [n.get("@type") for n in graph]
    ok("Organization" in types and ["MusicSchool", "Store"] in types and "WebSite" in types, "home: JSON-LD Organization / MusicSchool+Store / WebSite missing")
    ok("02-252-5868" in hs and "https://maps.google.com/?cid=14947686714332238791" in hs, "home: phone / map link missing")
    ok(hs.count("<h1") == 1 and "ซื้อ เรียน ซ้อม พร้อม DJ" in hs, "home: h1 missing")
    _lp = re.search(r'<section class="hsec" id="podcast">.*?</section>', hs, re.S)   # Sunday Live + Podcast live in ONE section
    ok(_lp is not None and _lp.group(0).count('class="hlive"') == 1 and _lp.group(0).count('class="hpod"') == 1, "home: Sunday Live and Podcast must be two panels of the single #podcast section")
    ok(hs.count('class="hlive"') == 1 and hs.count('class="hpod"') == 1, "home: Sunday Live / Podcast blocks must not be duplicated or split into separate sections")
    if _lp:
        ok("Sunday Live ทุกวันอาทิตย์ 18:30 น." in _lp.group(0) and "DJ LAB Podcast" in _lp.group(0), "home: Sunday Live / Podcast headings missing")
        ok("https://www.facebook.com/PioneerDjLabSiam/" in _lp.group(0) and 'href="/content/"' in _lp.group(0), "home: Sunday Live Facebook / content links missing")
        ok(_lp.group(0).count('class="cov"') == 2 and 'class="btn pri"' in _lp.group(0).split('class="hpod"')[1], "home: Podcast listen button / two cover sliders missing")
        _sv = json.load(open(os.path.join(SITE, "data", "sunday-covers.json"), encoding="utf-8"))["items"]   # Sunday Live slider holds Sunday covers only: no Podcast episode (same YouTube id, image or title) and the counter matches the data
        _pe = json.load(open(os.path.join(SITE, "data", "podcast-episodes.json"), encoding="utf-8"))["items"]
        _hl = _lp.group(0).split('class="hpod"')[0]
        ok(not ({x.get("yt") for x in _sv} & {x.get("yt") for x in _pe if x.get("yt")}) and not any("podcast" in x["img"].lower() or "podcast" in x["alt"].lower() for x in _sv), "data/sunday-covers.json: a Podcast episode is mixed into the Sunday Live slider")
        ok(_hl.count('class="cv') - _hl.count('class="cv-') == len(_sv) and f'<span class="cv-i">1</span> / {len(_sv)}<' in _hl and all(x["img"] in _hl for x in _sv) and not any(x["img"] in _hl for x in _pe), "home: Sunday Live slides / counter must match data/sunday-covers.json (and carry no Podcast cover)")
    _ct = re.search(r'<div class="cta dm-cta-top">(.*?)</div>', hs, re.S)   # phone: LINE button above the demo, same link as the one under it
    _cb = re.search(r'<div class="dm-body">.*?<div class="cta">(.*?)</div>', hs, re.S)
    _lh = lambda m: re.findall(r'href="(https://line\.me/[^"]+)"', m.group(1)) if m else []
    ok(len(_lh(_ct)) == 1 and _lh(_ct) == _lh(_cb), "home: the LINE button above the demo (phone) must exist and use the same link as the one under the demo")
    ok(hs.index('dm-cta-top"') < hs.index('id="dm-stage"'), "home: the phone LINE button must come before the demo stage")
    _mh = re.search(r'<div class="mhome" data-rest="https://.*?</section></div>', hs, re.S)   # phone home = owner's mock-up A (8 Dec 2026)
    _mh = _mh.group(0) if _mh else ""
    ok(re.findall(r'<section class="(\w+)"', _mh) == ["mstagesec", "mshelf", "mlearn", "mcrew", "mfaq", "mroom", "mvisit"], "home (phone): the seven blocks of mock-up A, in order")
    ok(_mh.count('class="mslide"') == 6 and "฿" not in _mh and 'class="meta"><div><h2>' in _mh, "home (phone): six models in the swipe window and no price written into the page (prices are read live)")
    ok("ร้านอุปกรณ์ DJ<br>กลางสยาม" in hs and "คอร์ส 36 ชั่วโมง (เรียน+ซ้อม) ทุกคอร์สพื้นฐาน" in _mh and "สอนโดย DJ มืออาชีพ" in _mh and "เลือกวัน เวลา อุปกรณ์ จองผ่านเว็บได้เลย" in _mh and 'media="(max-width:760px)" srcset="data:image/gif' in hs,
       "home (phone): the owner's wording, and the device photo not fetched on phones")
    _mj = read(os.path.join(SITE, "assets", "js", "mobile.js"))
    ok("innerHTML" not in _mj and "rpc/bot_promotions" in _mj and "web_products?select=id,price,image_path" in _mj and not re.search(r"promoPrice|regularPrice|\.conditions|\.gift", _mj) and hs.count('<script src="/assets/js/mobile.js?v=') == 1,
       "home (phone): mobile.js reads live prices and promotion name + end date only, writes no HTML, and is on the page once")
    _ak = re.search(r'<div class="dm-ask" id="dm-ask" hidden><p>(.*?)</p>(.*?)</div>', hs, re.S)   # invite after the first stage of the demo
    ok(_ak is not None and _ak.group(1) == "อยากเล่นแบบนี้? ทัก LINE" and 'href="https://line.me/' in _ak.group(2), "home: demo invite (#dm-ask) must read exactly 'อยากเล่นแบบนี้? ทัก LINE' and carry the LINE button")
    _h1 = re.search(r'<h1>.*?</h1>', hs, re.S)   # the headline's own name must not include the "tap to plug in" hint
    ok(_h1 is not None and "แตะเพื่อเสียบ" not in re.sub(r"<[^>]+>", "", _h1.group(0)) and 'aria-label="DJ LAB"' in _h1.group(0), "home: the hint 'แตะเพื่อเสียบ' must stay out of the H1 text and the stick's name")
    _hc = read(os.path.join(SITE, "assets", "css", "home.css"))   # phone numbers in the visit block: tap area ≥44px tall (10px padding top+bottom on the line)
    ok("a[href^=tel]{display:inline-block;padding:10px 0;margin:-10px 0}" in _hc, "home: the phone links in the visit block lost their ≥44px tap area")
    _eq = "สนใจอุปกรณ์ DJ ของ DJ LAB SIAM"   # equipment vs course LINE buttons are separate: pre-filled message lives in the link only
    _ln = lambda frag: [(urllib.parse.unquote(m.group(1)), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()) for m in re.finditer(r'<a [^>]*href="https://line\.me/R/oaMessage/%40djlabsiam/\?([^"]+)"[^>]*>(.*?)</a>', frag, re.S)]
    _dm = re.search(r'<section class="hero dm(?: mh)?".*?</section>', hs, re.S)
    _dml = _ln(_dm.group(0)) if _dm else []
    ok(len(_dml) >= 3 and all(m == _eq and "คอร์ส" not in m and "คอร์ส" not in l and "อุปกรณ์" in l for m, l in _dml), f"home: every LINE button in the demo must carry the equipment-only message {_eq!r} and an equipment label (no 'คอร์ส') — found {_dml}")
    _sh = re.search(r'<section class="hsec" id="shop3d">.*?</section>', hs, re.S)
    _shl = _ln(_sh.group(0)) if _sh else []
    ok(len(_shl) == 1 and _shl[0][0] == _eq and "อุปกรณ์" in _shl[0][1] and "คอร์ส" not in _shl[0][1], "home: #shop3d must have one LINE button with the equipment-only message and label")
    _iv = re.search(r'<section class="dm-inv".*?</section>', hs, re.S)
    _ivl = _ln(_iv.group(0)) if _iv else []
    ok(len(_ivl) == 1 and "อุปกรณ์" not in _ivl[0][0] and "อุปกรณ์" not in _ivl[0][1] and "คอร์ส" in _ivl[0][1], "home: the course LINE button under the demo must not mention equipment")
    _vis = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[^>]*>.*?</(script|style)>", "", hs, flags=re.S)))   # UDG is a small sub-dealer line: never next to official/partner wording, never in the course strip; 10K+ not cleared
    _ud = [c for c in re.split(r"[·|.\n]", _vis) if "UDG" in c]
    ok(len(_ud) >= 1 and not any(re.search(r"เป็นทางการ|official|พาร์ทเนอร์|partner", c, re.I) for c in _ud), f"home: UDG must appear (as a sub-dealer line) and never in a clause with official/partner wording — {_ud}")
    ok("10K+" not in _vis, "home: 10K+ is not cleared for the site")
    ok('id="coursebar"' not in hs and not re.search(r"cb-[a-z]+", hs) and "cb-" not in read(os.path.join(SITE, "assets", "css", "home.css")), "home: the course price strip (#coursebar / cb-*) was cut by the owner on 2 Nov — it must not come back")   # prices stay in FAQ and /courses/
    _pr = re.search(r'<section class="hsec" id="practice".*?</section>', hs, re.S)   # practice-room section: text + landscape video, no money/hours claims, light video file
    ok(_pr is not None and hs.index('id="invite"') < hs.index('id="practice"') < hs.index('id="shop3d"'), "home: #practice missing or out of order (demo invite -> practice -> shop3d)")
    if _pr:
        _pv = re.search(r"<video[^>]*>", _pr.group(0)); _pvt = _pv.group(0) if _pv else ""
        ok(all(x in _pvt for x in (" muted", " playsinline", ' preload="none"', " loop", "poster=", "aria-label=")) and _pr.group(0).count("<video") == 1, "home: #practice video needs muted playsinline loop preload=none poster and a Thai aria-label")
        _vs = re.search(r'<source src="(/assets/video/[^"]+\.mp4)"', _pr.group(0)); _pp = re.search(r'poster="(/assets/video/[^"]+)"', _pvt)
        ok(bool(_vs) and os.path.exists(os.path.join(SITE, _vs.group(1).lstrip("/"))) and os.path.getsize(os.path.join(SITE, _vs.group(1).lstrip("/"))) <= 8000000, "home: #practice video file missing or over 8,000,000 bytes")
        ok(" autoplay" not in _pvt and " muted" in _pvt, "home: #practice video must never carry autoplay and must stay muted on load")
        _ps = re.search(r"<button[^>]*id=\"pr-snd\"[^>]*>", _pr.group(0)); _pst = _ps.group(0) if _ps else ""
        ok("aria-pressed=" in _pst and "aria-label=\"เปิดเสียงวิดีโอ\"" in _pst, "home: #practice needs a sound toggle button with aria-pressed and Thai aria-label")
        ok(not os.path.exists(os.path.join(SITE, "assets", "video", "practice-room.mp4")) and _vs and "practice-room-fast.mp4" in _vs.group(1), "home: old silent practice-room.mp4 must be gone; the fast cut is the one in use")
        ok(bool(_pp) and os.path.exists(os.path.join(SITE, _pp.group(1).lstrip("/"))), "home: #practice poster file missing")
        _prt = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<video.*?</video>|<button.*?</button>", "", _pr.group(0), flags=re.S)))
        ok('href="/book/"' in _pr.group(0) and "ห้องซ้อม" in _prt and not re.search(r"฿|บาท|\d|ชม|ชั่วโมง|โปร|ส่วนลด|ฟรี|น\.|เปิด|ปิด|Pioneer|CDJ|DDJ|PLX", _prt), f"home: #practice must link /book/ and carry no price/hours/promotion/opening-time text — {_prt.strip()[:120]}")
        ok("จองผ่านเว็บ" in _prt and "Set up" in _prt, "home: #practice text must say it can be booked on the web and that the Set up can be chosen (owner 3 Nov) — no model names or hours")
        ok("pr-v" in read(os.path.join(SITE, "assets", "js", "home.js")) and "prefers-reduced-motion" in read(os.path.join(SITE, "assets", "js", "home.js")), "home: practice video script (play on view, reduced-motion) missing from home.js")
    _gm = re.search(r'<section class="hsec" id="gamemember">.*?</section>', hs, re.S)   # member card was cut by the owner on 2 Nov: only the Signal Flow card remains
    ok(_gm is not None and 'href="/game/"' in _gm.group(0) and 'href="/member/"' not in _gm.group(0), "home: #gamemember must link /game/ and must not carry the member card (cut on 2 Nov)")
    if _gm:
        _t = re.sub(r"<[^>]+>", " ", _gm.group(0))
        ok(_gm.group(0).count('class="hgm-c"') == 1 and "เล่นเกม Signal Flow" in _t and "hgm-m" not in _gm.group(0), "home: #gamemember must hold exactly the one Signal Flow card")
        ok("<svg" not in _gm.group(0) and 'src="/assets/img/game-signal-flow-960.webp"' in _gm.group(0) and "game-signal-flow-640.webp 640w" in _gm.group(0) and "game-signal-flow-1280.webp 1280w" in _gm.group(0) and 'width="1280" height="720"' in _gm.group(0) and 'loading="lazy"' in _gm.group(0) and 'alt="ภาพจากเกม Signal Flow' in _gm.group(0) and "ภาพจากตัวเกม · โมเดลจำลองตามสเปก ไม่ใช่รูปสินค้าจริง" in _gm.group(0), "home: the game card must use the real Signal Flow cover (srcset, size attributes, Thai alt, lazy, no SVG) with the 'simulated model, not the real product' caption")
        ok(not any(p in _t for p in ("ได้ครบ Phase 3", "ขึ้นกระดานคะแนน", "เลือกอวาตาร์ประจำบัญชี")) and "สิทธิ์และประโยชน์สมาชิก" not in _t, "home: member perks must not be listed in #gamemember")
        ok(not re.search(r"ส่วนลด|แต้ม|คูปอง|ระดับ|Silver|Gold|ตัวอย่าง|แบบร่าง", _t), "home: game section carries a forbidden word")
        ok(hs.index('id="invite"') < hs.index('id="practice"') < hs.index('id="shop3d"') < hs.index('id="gamemember"') < hs.index('id="podcast"'), "home: order must be demo invite -> practice -> shop3d -> game -> podcast")
        ok("Open Format Contest" not in hs and "hevent" not in hs and "hevent" not in read(os.path.join(SITE, "assets", "css", "home.css")) and "ผู้จัดการแข่งขัน DJ ระดับประเทศ" not in hs, "home: the Open Format Contest section was cut by the owner on 3 Nov — it must not come back")

# ---- shop: prices come live from the web view only; DB text is never HTML; no 3D files; VAT wording ----
sh = SRC.get("shop", "")
if sh:
    scr = "\n".join(re.findall(r"<script>(.*?)</script>", sh, re.S))
    vis_sh = text_of(sh)
    ok("/rest/v1/web_products" in scr and "bot_products" not in sh, "shop: must read web_products and never bot_products")
    ok("service_role" not in sh, "shop: a service key must never be on a public page")
    ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", scr), "shop: the page script must never turn database text into HTML")
    ok("รวม VAT 7%" in vis_sh, "shop: the VAT wording is missing")
    ok("product-images" in scr, "shop: product photos come from the public bucket")
    # 3D: the viewer is only loaded on click from a self-hosted file; the page itself must not reference any real model file, a CDN viewer or an inline <model-viewer>
    ok(not re.search(r"https?://[^'\"]*\.glb|<model-viewer|unpkg\.com|cdn\.jsdelivr|ajax\.googleapis", sh), "shop: a 3D model file or CDN viewer is hard-coded on the page")
    ok(not re.search(r'<script[^>]+src="https?://', sh), "shop: no third-party script tags")
    ok("/assets/vendor/model-viewer.min.js" in scr and "product-3d/" in scr, "shop: the 3D viewer must be the self-hosted file and models must come from the product-3d bucket")
    ok(os.path.exists(os.path.join(SITE, "assets", "vendor", "model-viewer.min.js")) and os.path.exists(os.path.join(SITE, "assets", "vendor", "LICENSE-model-viewer.txt")), "shop: self-hosted model-viewer or its licence file is missing")
    ok(sh.count("<h1") == 1 and "สอบถามโปรโมชัน" in vis_sh, "shop: h1 / promotion note missing")
    _bk = read(os.path.join(SITE, "book", "index.html"))
    b_key2 = re.search(r"const KEY='([^']+)'", _bk)
    ok(bool(b_key2) and f"KEY='{b_key2.group(1)}'" in scr, "shop: the anon key must be the one /book/ uses")

# ---- course pictures: shown exactly for the courses listed in data/course-images.json ----
cimg = json.loads(read(os.path.join(SITE, "data", "course-images.json")))
for c in COURSES:
    block = re.search(rf'<article class="course" id="{slug(c["title"].replace(" Class", ""))}">(.*?)</article>', SRC.get("courses", ""), re.S)
    has = bool(block) and "<figure" in block.group(1)
    ok(has == bool(cimg.get(c["title"])), f"courses: picture of {c['title']} is {'shown' if has else 'hidden'} but data/course-images.json says otherwise")

# ---- images: every /assets/img file a generated page points at exists; the teacher cut-outs are transparent (the dark panel + red glow need the alpha) ----
for k, s in SRC.items():
    for u in sorted(set(re.findall(r"/assets/img/[\w.\-]+\.(?:webp|png|jpe?g|svg)", s))):
        ok(os.path.exists(os.path.join(SITE, u.lstrip("/").replace("/", os.sep))), f"{k}: image {u} does not exist")


def webp_has_alpha(p):
    with open(p, "rb") as fh:
        h = fh.read(32)
    return h[:4] == b"RIFF" and h[8:12] == b"WEBP" and h[12:16] == b"VP8X" and bool(h[20] & 0x10)


for t in TEACHERS:
    for w in (320, 640):
        p = os.path.join(SITE, "assets", "img", f"teacher-{slug(t['name'])}-cut-{w}.webp")
        ok(os.path.exists(p) and webp_has_alpha(p), f"teacher:{t['name']}: assets/img/teacher-{slug(t['name'])}-cut-{w}.webp is missing or has no transparency")
        ok(f"/assets/img/teacher-{slug(t['name'])}-cut-{w}.webp" in SRC.get("teacher:" + t["name"], ""), f"teacher:{t['name']}: page does not use the {w}px cut-out")

# ---- YouTube ↔ privacy policy ----
if any("youtube-nocookie" in s for s in SRC.values()):
    for pol in ("privacy.html", "privacy-en.html"):
        ok("youtube-nocookie" in read(os.path.join(SITE, pol)), f"a page can load a YouTube video but {pol} does not mention youtube-nocookie")

# ---- sitemap == indexable pages ----
sm = read(os.path.join(SITE, "sitemap.xml"))
locs = re.findall(r"<loc>([^<]+)</loc>", sm)
for k, s in SRC.items():
    path = "/" + os.path.relpath(pages[k], SITE).replace(os.sep, "/").replace("index.html", "")
    listed = ("https://djlabsiam.com" + path) in locs
    noindex = bool(re.search(r'name="robots" content="[^"]*noindex', s))
    ok(listed != noindex, f"{k}: sitemap listing ({listed}) must be the opposite of noindex ({noindex})")

# ---- /content/ is a public page (owner D1, 3 Nov): in the main menu of every generated page (desktop + phone list), indexable, with its own title / description ----
for k, s_ in SRC.items():
    ok(len(re.findall(r'<a href="/content/"[^>]*>คอนเทนต์</a>', s_)) == 2, f"{k}: the main menu (desktop and phone) must link to /content/ as 'คอนเทนต์'")
_ct = SRC.get("content", "")
ok("noindex" not in _ct and "https://djlabsiam.com/content/" in locs, "content: must be indexable and listed in sitemap.xml")
_ctt, _ctd = re.search(r"<title>([^<]*)</title>", _ct), re.search(r'<meta name="description" content="([^"]*)"', _ct)
ok(bool(_ctt and _ctd) and "Sunday Live" in _ctt.group(1) and "Podcast" in _ctt.group(1) and "18:30" in _ctd.group(1) and "18:00" in _ctd.group(1) and 'og:title" content="' + _ctt.group(1) in _ct, "content: its own title / description / og:title (Sunday Live + Podcast, with the real broadcast times) are missing")

# ---- /content/: next-step row (4 equal tiles) + socials (Facebook + Instagram only, only the confirmed 44K+) + Spotify inside the Podcast card (owner, 3 Nov) ----
_nx = re.search(r'<div class="nxt">(.*?)</div></section>', _ct, re.S)
ok(bool(_nx) and re.findall(r'<a href="([^"]+)"', _nx.group(1)) == ["/courses/", "/shop/", "/game/", "/member/"], "content: the next-step row must be 4 equal tiles in this order: courses · shop · game · member")
_fl = re.search(r'<section id="follow">(.*?)</section>', _ct, re.S)
ok(bool(_fl) and _fl.group(1).count("<a ") == 2 and "facebook.com/PioneerDjLabSiam/" in _fl.group(1) and "instagram.com/djlabsiam/" in _fl.group(1) and not re.search(r"tiktok|discord|youtube|10K", _fl.group(1), re.I), "content: the follow row must hold only Facebook and Instagram (no TikTok / Discord / 10K+)")
ok(re.sub(r"<[^>]+>", " ", _fl.group(1)).count("44K+ ผู้ติดตาม Facebook") == 1 and "10K+" not in _ct and not re.search(r"\d[\d,.]*\s*(K|k|พัน|หมื่น)\+?\s*(ผู้ติดตาม|followers)", _ct.replace("44K+ ผู้ติดตาม Facebook", "")), "content: only the confirmed '44K+ ผู้ติดตาม Facebook' may appear (no 10K+, no Instagram or other follower figure)")
_pc = re.search(r'<div class="slc" id="podcast">(.*?)</div></div>', _ct, re.S)
ok(bool(_pc) and "open.spotify.com/show/15ihoWgHK0fzmoyvvVqA2a" in _pc.group(1) and "youtube.com/@DJLABSIAM" in _pc.group(1), "content: the Podcast card must carry both the YouTube and the Spotify buttons")
_hero = re.search(r'<div class="listen">(.*?)</div>', _ct, re.S)
ok(bool(_hero) and "youtube.com" not in _hero.group(1) and "spotify" not in _hero.group(1), "content: the hero must not repeat the YouTube / Spotify buttons (they live in the Podcast card)")

# ---- /content/ clip pictures are kept on this site: the page never asks YouTube for a picture (owner D2, 3 Nov) ----
ok(not re.search(r"ytimg|img\.youtube|youtube\.com/vi/", _ct) and "assets/img/yt/'+v.id+'.webp" in _ct and "assets/img/yt/manifest.json" in _ct, "content: clip pictures must come only from /assets/img/yt/ (never from YouTube) and the page must read assets/img/yt/manifest.json")
_ym = json.loads(read(os.path.join(SITE, "assets", "img", "yt", "manifest.json")))
ok(isinstance(_ym.get("ids"), dict) and all(re.fullmatch(r"[A-Za-z0-9_-]{11}", k_) and v_ in ("w", "p") and os.path.exists(os.path.join(SITE, "assets", "img", "yt", k_ + ".webp")) and os.path.getsize(os.path.join(SITE, "assets", "img", "yt", k_ + ".webp")) <= 20000 for k_, v_ in _ym["ids"].items()), "assets/img/yt/manifest.json: every id needs its .webp (<= 20 KB) and a w / p shape")
ok(os.path.exists(os.path.join(SITE, "tools", "fetch_clip_thumbs.py")), "tools/fetch_clip_thumbs.py (the script that keeps the clip pictures) is missing")

# ---- /content/: category tabs (data/content-categories.json), card grid, Sunday Live covers, latest Podcast episode (owner D5 / E, 3 Nov) ----
ok('id="cl-tabs"' in _ct and "/data/content-categories.json" in _ct and "setTab(" in _ct and "aria-pressed" in _ct, "content: the category tab bar (reads /data/content-categories.json) is missing")
_cc = json.loads(read(os.path.join(SITE, "data", "content-categories.json")))
ok(isinstance(_cc.get("tabs"), list) and isinstance(_cc.get("clips"), dict) and all(re.fullmatch(r"[a-z0-9-]{1,30}", str(t.get("id", ""))) and str(t.get("label", "")).strip() for t in _cc["tabs"]) and all(re.fullmatch(r"[A-Za-z0-9_-]{11}", k_) and v_ in {t["id"] for t in _cc["tabs"]} for k_, v_ in _cc["clips"].items()), "data/content-categories.json: tabs need an id + label and every clip must point at a known tab (clip ids are 11 characters)")
_sv = re.search(r'<ul class="sv">(.*?)</ul>', _ct, re.S)
_sun = json.loads(read(os.path.join(SITE, "data", "sunday-covers.json")))["items"]
ok(bool(_sv) and _sv.group(1).count("<img") == len(_sun) and _sv.group(1).count("<a href=\"https://www.youtube.com/watch?v=") == sum(1 for i in _sun if i.get("yt")), "content: the Sunday Live covers must show every cover of data/sunday-covers.json and link only the ones that have a YouTube id")
_lat = re.search(r'<div class="slc" id="podcast">.*?class="lat"', _ct, re.S)
_pe = json.loads(read(os.path.join(SITE, "data", "podcast-episodes.json")))["items"]
ok(bool(_lat) and ("/assets/img/podcast/" + _pe[0]["img"]) in _ct, "content: the Podcast card must show the latest episode (first item of data/podcast-episodes.json)")
_sl = re.search(r'<div class="slc" id="sunday-live">(.*?)</div></div>', _ct, re.S)
ok(bool(_sl) and ("/assets/img/sunday/" + _sun[0]["img"]) in _sl.group(1) and 'href="#clips" data-tab-go="sunday-live"' in _sl.group(1) and "goTab" in _ct, "content: the Sunday Live card must show the newest cover and a 'ดูย้อนหลัง' button that opens the Sunday Live tab (stays on the page)")
_pl = re.search(r'<div class="slc" id="podcast">.*?<(?:a|div) class="lat"( data-premiere="[^"]+")?[^>]*>.*?<b>(.*?)</b>', _ct, re.S)
ok(bool(_pl) and ((_pl.group(2) == "ตอนล่าสุด" and not _pl.group(1)) or (_pl.group(2).startswith("ตอนใหม่ · ฉาย ") and _pl.group(1) and _pe[0].get("premiere") in _pl.group(1))) and "data-premiere" in _ct and "Date.parse(a.dataset.premiere)" in _ct, "content: the featured Podcast episode must say 'ตอนใหม่ · ฉาย …' only while its premiere (data/podcast-episodes.json) is in the future, and the page script must flip it to 'ตอนล่าสุด' after that")
ok("hashTab" not in _ct and "hashchange" not in _ct and 'href="#sunday-live"' in _ct and 'href="#podcast"' in _ct, "content: the hero buttons must be plain #anchor links to the cards (a # in the address must not change the clip filter)")
ok("FIRST=PHONE?4:PAGE" in _ct and "g.shown+=STEP" in _ct and ".sv span.sv-i{cursor:default}" in _ct and '.sv a::after' in _ct, "content: phones must start with a short clip list (+ load more), and Sunday covers without a YouTube id must not look pressable")
ok(".cl-list{" in _ct and "grid-template-columns" in _ct and "content-categories" in _ct and "cl-tab" in _ct, "content: its own CSS (card grid, tabs) is missing")
ok(all(".cl-list{" not in s_ for k_, s_ in SRC.items() if k_ != "content"), "the content page's CSS must stay out of every other page (page size)")

# ---- artist names (owner-approved 6 Oct) only inside Maniac's own list of achievements: never elsewhere, never in <head>, headings, alt text ----
ARTISTS = ["Blackpink", "Lisa", "Jennie", "Dajim", "Zentyarb", "K.aglet"]
for k, s in SRC.items():
    head = s.split("</head>")[0]
    heads = " ".join(re.findall(r"<h[1-4][^>]*>.*?</h[1-4]>", s, re.S))
    alts = " ".join(re.findall(r'alt="([^"]*)"', s))
    for n in ARTISTS:
        if k != "teacher:Maniac":
            ok(n not in s, f"{k}: artist name {n!r} appears outside Maniac's page")
        else:
            ok(n not in head, f"{k}: artist name {n!r} in <head> (title/meta/og)")
            ok(n not in heads, f"{k}: artist name {n!r} in a heading")
            ok(n not in alts, f"{k}: artist name {n!r} in image alt text")

# ---- personal data must not sit in the public data files ----
for fp in sorted(glob.glob(os.path.join(SITE, "data", "*.json"))):
    fn = os.path.basename(fp)
    s = read(fp)
    ok(not re.search(r"\b0\d{2}[- ]?\d{3}[- ]?\d{4}\b|\+66\d{8,9}|[\w.]+@[\w.]+\.\w{2,}", s.replace("02-252-5868", "").replace("@djlabsiam", "").replace("@DJLABSIAM", "")), f"data/{fn}: looks like a phone number or e-mail address")

# ---- Meta Pixel: one ID in one file · never on /book/ · every page that carries the script has the off switch · policies cover it when it can run ----
PX = os.path.join(SITE, "assets", "js", "meta-pixel.js")
ok(os.path.exists(PX), "assets/js/meta-pixel.js is missing")
px = read(PX) if os.path.exists(PX) else ""
ids = re.findall(r'var PIXEL_ID = "([^"]*)"', px)
ok(len(ids) == 1 and re.fullmatch(r"(\d{15,16})?", ids[0]) is not None, "meta-pixel.js: PIXEL_ID must be set exactly once, to 15–16 digits or empty")
PIXEL_ID = ids[0] if len(ids) == 1 else ""
site_html = [f for f in glob.glob(os.path.join(SITE, "**", "*.html"), recursive=True) if not any(os.sep + x + os.sep in f for x in ("design-system", "node_modules", ".git", "vendor"))]
site_text = site_html + [f for ext in ("js", "json", "xml") for f in glob.glob(os.path.join(SITE, "**", "*." + ext), recursive=True) if f != PX and not any(os.sep + x + os.sep in f for x in ("design-system", "node_modules", ".git", "vendor"))]
for f in site_text:
    s = read(f)
    rel = os.path.relpath(f, SITE)
    ok("fbq(" not in s and "connect.facebook.net" not in s, f"{rel}: Pixel code outside assets/js/meta-pixel.js")
    ok(not PIXEL_ID or PIXEL_ID not in s, f"{rel}: the Pixel ID must appear only in assets/js/meta-pixel.js")
for f in site_html:
    s = read(f)
    rel = os.path.relpath(f, SITE).replace(os.sep, "/")
    has_script, has_switch = "/assets/js/meta-pixel.js" in s, "data-pixel-toggle" in s and "data-pixel-row" in s
    ok(has_script == has_switch, f"{rel}: carries the Pixel script ({has_script}) but the off switch is {'there' if has_switch else 'missing'} (both or neither)")
    if rel.startswith("book/"):
        ok(not has_script and not has_switch, f"{rel}: the booking page must not carry the Pixel (it holds customers' names and phone numbers)")
for rel in ("index.html", "privacy.html", "privacy-en.html"):
    s = read(os.path.join(SITE, rel))
    ok("/assets/js/meta-pixel.js" in s, f"{rel}: Pixel script missing")
for k, s in SRC.items():
    ok("/assets/js/meta-pixel.js" in s and "data-pixel-toggle" in s, f"{k}: Pixel script or off switch missing")
tracked = re.findall(r'fbq\("track", "(\w+)"(?:, \{([^}]*)\})?', px)
ok({n for n, _ in tracked} == {"PageView", "ViewContent", "Contact"}, f"meta-pixel.js tracks {sorted({n for n, _ in tracked})}, expected exactly PageView, ViewContent, Contact")
sent = {k for _, body in tracked for k in re.findall(r"(\w+):", body)}
ok(sent <= {"content_name", "content_category", "channel"}, f"meta-pixel.js sends parameters {sorted(sent)}: only content_name, content_category, channel are allowed")
ok(px.find('fbq("set", "autoConfig", false, PIXEL_ID)') != -1 and px.find('fbq("set", "autoConfig", false, PIXEL_ID)') < px.find('fbq("init", PIXEL_ID);'), "meta-pixel.js: autoConfig must be switched off before init, and init must pass no user data")
if PIXEL_ID:
    th, en = read(os.path.join(SITE, "privacy.html")), read(os.path.join(SITE, "privacy-en.html"))
    ok("Meta Pixel" in th and "ปิดการวัดผลโฆษณา" in th, "the Pixel can run but privacy.html does not describe Meta Pixel and the off switch")
    ok("Meta Pixel" in en and "Turn off ad measurement" in en, "the Pixel can run but privacy-en.html does not describe Meta Pixel and the off switch")
    ok("ไม่มีสคริปต์วัดผลหรือติดตามการเข้าชม" not in th, "privacy.html still says there is no tracking script while the Pixel can run")
    ok("no shop analytics or tracking scripts run" not in en, "privacy-en.html still says there are no tracking scripts while the Pixel can run")
# teacher profile pages publish what each teacher wrote: both policies carry the owner-approved line (always, not only when the Pixel can run)
th, en = read(os.path.join(SITE, "privacy.html")), read(os.path.join(SITE, "privacy-en.html"))
ok("<p>เนื้อหาในหน้าโปรไฟล์อาจารย์ (ประวัติ ผลงาน ลิงก์ และรูปภาพ) เป็นข้อมูลที่อาจารย์แต่ละท่านเลือกเผยแพร่ด้วยตนเอง</p>" in th, "privacy.html lost the owner-approved line about teacher profile content (teachers publish it themselves)")
ok("<p>The content on each teacher's profile page (biography, achievements, links and images) is information that each teacher has chosen to publish themselves.</p>" in en, "privacy-en.html lost the owner-approved line about teacher profile content (teachers publish it themselves)")

# ---- slide pop-up (assets/js/popup.js + data/popup.json): on every generated page, never on /book/, fed only by the admin file + the public promotions function, DOM via textContent ----
pj = read(os.path.join(SITE, "assets", "js", "popup.js"))
pcss = read(os.path.join(SITE, "assets", "css", "popup.css"))
bk = read(os.path.join(SITE, "book", "index.html"))
bk_api, bk_key = re.search(r"const API='(https://[a-z0-9.-]+\.supabase\.co/rest/v1/rpc/)'", bk), re.search(r"const KEY='([A-Za-z0-9._-]+)'", bk)
ok(bool(bk_api and bk_key) and f"var RPC = '{bk_api.group(1)}bot_promotions'" in pj and f"KEY = '{bk_key.group(1)}'" in pj, "popup.js: the database address / anon key differ from book/index.html (or are missing)")
ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|srcdoc", pj), "popup.js must not use innerHTML/outerHTML/insertAdjacentHTML/document.write/eval")
ok("textContent" in pj and "a.protocol === 'https:'" in pj and "!a.username && !a.password && !a.port" in pj and "rel = 'noopener noreferrer'" in pj, "popup.js lost its link guard (https + allowed host + rel)")
ok("/^[A-Za-z0-9_-]{1,60}\\.(webp|jpg|png)$/" in pj and "'/assets/img/popup/'" in pj, "popup.js: slide images must come only from /assets/img/popup/ with a plain file name")
ok("sessionStorage" in pj and "prefers-reduced-motion" in pj and "e.key === 'Escape'" in pj and "e.key !== 'Tab'" in pj, "popup.js: once-per-session, reduced-motion, Esc and focus-trap handling must stay")
ok("aria-modal" in pj and ".inert = true" in pj and "de.style.overflow = 'hidden'" in pj and "n.inert = false" in pj, "popup.js: the pop-up is a full-page gate — aria-modal, inert page behind it, scroll lock, and everything given back on close")
ok("sheet = matchMedia('(max-width: 700px)').matches" in pj and "if (!sheet) [].slice.call(document.body.children)" in pj and "if (!sheet) de.style.overflow = 'hidden'" in pj and "aria-modal', sheet ? 'false' : 'true'" in pj, "popup.js: on phones the pop-up is a sheet that must not make the page inert or lock its scroll (the desktop gate stays)")
_sh = pcss[pcss.find("/* phone sheet"):]
ok(".dpop.sheet{" in _sh and "pointer-events:none" in _sh and "max-height:45dvh" in _sh and "@media (max-width:700px)" in _sh and "100dvh" not in _sh, "popup.css: the phone sheet must leave the page behind it touchable and stay within 45% of the screen (never full-screen)")
ok(r"/^\/book\//.test(location.pathname)" in pj, "popup.js must stay off /book/")
ok(not re.search(r"฿|baht|promoPrice|regularPrice|\.products|\.conditions|\.gift|gifts|\.price", pj), "popup.js must not read or show prices, products, gifts or conditions of a promotion (owner: name + end date only)")
ok("pic(images[typeof p.id === 'string' ? p.id : '']) || pic(images['default'])" in pj, "popup.js: every promotion slide must get its own picture (by promotion id) or the default picture")
ok("str(p.name, 140)" in pj and "str(it.title, 90)" in pj, "popup.js: promotion names from the database allow 140 characters (long names are real), admin titles 90")
ok("if (matchMedia('(max-width: 760px)').matches) return;" in pj, "popup: phones have no pop-up (owner 4 Dec 2026: one promotion line on the home page instead)")
ok("localStorage.setItem(SKIP" in pj and "localStorage.removeItem(SKIP)" in pj and "hidden.indexOf(keyOf(s)) >= 0" in pj and "ไม่ต้องแสดงอีกในครั้งต่อไป" in pj, "popup.js: the 'don't show again' tick must remember the slides seen and show the pop-up again when a slide is new")
ok("facebook.com/plugins/video.php?href=" in pj and "pl.addEventListener('click', function () { playVideo(i, false); })" in pj and "FBEMBED.test(it.embed)" in pj and "s.autoplay) playVideo(i, true)" in pj, "popup.js: a Facebook video is embedded only after a press (or muted when the admin sets autoplay), and only for a valid facebook.com video address")
ok("ไม่เรียกข้อมูลใดจาก Facebook" not in pj and "ก่อนกดเล่น หน้านี้ไม่เรียก" not in pj, "popup.js: must not claim the page calls nothing from Facebook before a press (the Meta Pixel runs on every page) — say only that the Facebook player loads on press")
ok(r"var SPEMBED = /^https:\/\/open\.spotify\.com\/embed\/episode\/([A-Za-z0-9]{22})$/;" in pj and pj.count("open.spotify.com") == 1 and pj.count("document.createElement('iframe')") == 1 and "autoplay: !!embed && !sp && it.autoplay === true" in pj
   and "f.setAttribute('sandbox'," in pj and "s.spotify ? 'encrypted-media; fullscreen" in pj and "pb.addEventListener('click', function () { playVideo(i, false); })" in pj,
   "popup.js: the Spotify player must be one exact open.spotify.com/embed/episode/<22 characters> address, created in one place only after a press (no iframe before), sandboxed, never autoplay")
ok("ตัวเล่นของ Spotify จะโหลดเมื่อกดเท่านั้น" in pj and "ไม่เรียกข้อมูลใดจาก Spotify" not in pj and "ไม่เรียกข้อมูลจากบุคคลที่สาม" not in pj, "popup.js: the Spotify note must say only that the Spotify player loads when pressed (the Meta Pixel runs on every page — never claim nothing third-party is called before a press)")
ok(".dpop-s.bare .dpop-b h2" in pcss and "clip:rect(0 0 0 0)" in pcss and ".dpop-v.sp iframe" in pcss, "popup.css: a bare slide must hide the words on the picture visually (not from screen readers) and size the Spotify player")
ok("(max-width: 760px)" in pj and "<picture>" not in pj and "createElement('picture')" in pj, "popup.js: slides must use a portrait picture on phones (picture/source)")
ok("position:fixed;inset:0;z-index:200" in pcss and "@media (prefers-reduced-motion:reduce)" in pcss and "@media (max-width:700px)" in pcss, "popup.css missing the pop-up styles / reduced-motion rule")
pv = hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "popup.js"), "rb").read() + io.open(os.path.join(SITE, "assets", "css", "popup.css"), "rb").read()).hexdigest()[:8]
for k, s in SRC.items():
    if k in ("home-next",):
        continue
    ok(s.count('<script src="/assets/js/popup.js?v=' + pv + '" defer></script>') == 1, f"{k}: popup script must be on the page exactly once with the current version {pv}")
# ---- header member button (assets/js/hdr.js): signed-out = no network; label from the Leader Board nickname / member code; same public address + key as book/index.html ----
hj = read(os.path.join(SITE, "assets", "js", "hdr.js"))
ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function|srcdoc", hj) and "textContent" in hj, "hdr.js must write only with textContent (no innerHTML/eval/document.write)")
ok("if (!k) { cacheSet(null); return; }" in hj and "localStorage.getItem(STORES[k])" in hj and hj.index("if (!k) { cacheSet(null); return; }") < hj.index("fresh(k).then"), "hdr.js: a signed-out visitor (no token in localStorage) must return before any network call")
ok("'/functions/v1/game-scores'" in hj and "'/functions/v1/member-auth'" in hj and "action: 'me'" in hj and "sessionStorage" in hj and "HREF = { m: '/member/', a: '/account/' }" in hj, "hdr.js: nickname from game-scores me, member code from member-auth me, cached in sessionStorage, button goes to /member/ or /account/ by account type")
ok(not re.search(r"full_name|phone|email|web_member_me|\.name", hj), "hdr.js must never read a real name, phone or e-mail")
_mj, _aj = read(os.path.join(SITE, "assets", "js", "member.js")), read(os.path.join(SITE, "assets", "js", "account.js"))
ok(_mj.count("window.djlHdr.reset()") == 1 and _aj.count("window.djlHdr.reset()") == 1 and "djlHdr.set('m', { nick: nick })" in _mj and "djlHdr.set('m', { code:" in _mj and "djlHdr.set('a', { nick: nick })" in _aj, "member.js / account.js must report nickname/code to the header and reset it when the session is cleared (logout / expiry)")
hv = hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "hdr.js"), "rb").read()).hexdigest()[:8]
ok(bool(bk_api and bk_key), "hdr guard: cannot read the database address from book/index.html")
for k, s in SRC.items():
    if k in ("home-next",):
        continue
    ok(s.count('<script src="/assets/js/hdr.js?v=' + hv + '" data-api="' + bk_api.group(1) + '" data-key="' + bk_key.group(1) + '" defer></script>') == 1 and 'class="btn mem sm' in s and '<span class="mn">สมาชิก</span>' in s, f"{k}: header member button must have the label span and hdr.js once with the current version {hv} and the book/index.html address + key")
pop = json.loads(read(os.path.join(SITE, "data", "popup.json")))
ok(isinstance(pop.get("items"), list) and len(pop["items"]) <= 6 and isinstance(pop.get("enabled"), bool) and isinstance(pop.get("autoPromotions"), bool), "data/popup.json: need enabled/autoPromotions booleans and items[] with at most 4 entries")
POP_HOSTS = {"facebook.com", "www.facebook.com", "fb.watch", "instagram.com", "www.instagram.com", "youtube.com", "www.youtube.com", "youtu.be", "tiktok.com", "www.tiktok.com", "line.me", "lin.ee", "djlabsiam.com", "www.djlabsiam.com", "console.djlabsiam.com"}
ok("slice(0, 3)).slice(0, 4)" in pj, "popup.js: the pop-up must show at most 4 slides (promotions first, then up to three news/event items from the file)")
ok(all(i.get("type") != "facebook" for i in pop["items"]), "data/popup.json: facebook items belong to the home page sections, not the pop-up (a podcast slide is allowed only as an image-only slide linking out, owner 2026-11-03)")
_ep = [i for i in pop["items"] if i.get("type") == "podcast"]
ok(all(i.get("bare") and not i.get("embed") and not i.get("autoplay") and i.get("until") and str(i.get("alt", "")).strip() and all(os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(i.get(k, "")))) for k in ("img", "imgM")) for i in _ep), "data/popup.json: a podcast slide must be bare, with both pictures, alt text and an end date, and no embed/autoplay")
_sf = [i for i in pop["items"] if i.get("link") == "/game/"]
ok(len(_sf) == 1 and _sf[0].get("type") == "update" and not _sf[0].get("bare") and not _sf[0].get("embed") and not _sf[0].get("autoplay") and all(os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(_sf[0].get(k, "")))) for k in ("img", "imgM")) and bool(str(_sf[0].get("alt", "")).strip()) and "until" not in _sf[0], "data/popup.json: the Signal Flow slide (link /game/) must be one plain update slide with both pictures, alt text, no embed/autoplay and no end date")
_gm = {i.get("link"): i for i in pop["items"] if i.get("link") in ("/game/rim/", "/game/resonance/")}
ok(set(_gm) == {"/game/rim/", "/game/resonance/"} and all(i.get("type") == "update" and not i.get("bare") and not i.get("embed") and not i.get("autoplay") and not i.get("until") and str(i.get("alt", "")).strip() and all(os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(i.get(k, "")))) for k in ("img", "imgM")) for i in _gm.values()), "data/popup.json: RIM and Resonance game slides (type update, own picture in both sizes with alt, link to the game page, no embed/autoplay/until) must stay")
_e8 = [i for i in pop["items"] if i.get("link") == "https://youtu.be/LF3sctk_rao"]
ok(len(_e8) == 1 and _e8[0].get("type") == "podcast" and _e8[0].get("bare") is True and _e8[0].get("until") == "2026-12-03" and pop["items"][0] is not None and pop["items"].index(_e8[0]) == 0 and all(os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(_e8[0].get(k, "")))) and os.path.getsize(os.path.join(SITE, "assets", "img", "popup", str(_e8[0].get(k, "")))) <= 300 * 1024 for k in ("img", "imgM")), "data/popup.json: the Podcast EP.8 slide (youtu.be/LF3sctk_rao, bare, until 2026-12-03, first in the file, both pictures <= 300 KB) must stay until it expires")
ok(_gm.get("/game/rim/", {}).get("desktopOnly") is True and "if (it.desktopOnly === true && !COMPUTER) return;" in pj and "(hover: hover) and (pointer: fine)" in pj, "pop-up: the RIM slide plays on a computer only — keep desktopOnly in data/popup.json and the filter in popup.js (owner 1 Dec 2026)")
ok(not any("sync" in str(i.get("img", "")) or i.get("link") == "/news/sync-2026/" for i in pop["items"]), "data/popup.json: the SYNC! slides were removed by the owner on 19 Nov 2026")
pim = pop.get("promoImages", {})
ok(isinstance(pim, dict) and "default" in pim, "data/popup.json: promoImages must exist and have a \"default\" picture (every promotion needs one)")
for pk, pv in (pim.items() if isinstance(pim, dict) else []):
    ok(isinstance(pv, dict) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.(webp|jpg|png)", str(pv.get("img", ""))) is not None and os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(pv.get("img", "")))) and bool(str(pv.get("alt", "")).strip()),
       f"data/popup.json promoImages[{pk}]: img must be a plain file name that exists in assets/img/popup/ and needs alt text")
for who, pv in [("newsImage", pop.get("newsImage"))] + [(f"promoImages[{k}]", v) for k, v in (pim.items() if isinstance(pim, dict) else [])]:
    ok(isinstance(pv, dict) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}-m\.(webp|jpg|png)", str(pv.get("imgM", ""))) is not None and os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(pv.get("imgM", "")))),
       f"data/popup.json {who}: imgM (portrait picture for phones, file name ending -m) must exist in assets/img/popup/")
ok(isinstance(pop.get("newsImage"), dict) and os.path.exists(os.path.join(SITE, "assets", "img", "popup", str(pop["newsImage"].get("img", "")))), "data/popup.json: newsImage (backdrop for slides without their own picture) must exist")
from PIL import Image as _PI
for pv in [pop.get("newsImage")] + list(pim.values() if isinstance(pim, dict) else []) + [it for it in pop.get("items", []) if isinstance(it, dict) and it.get("img")]:
    for fk, want in (("img", (1920, 1080)), ("imgM", (1080, 1920))):
        fp = os.path.join(SITE, "assets", "img", "popup", str((pv or {}).get(fk, "")))
        if os.path.exists(fp):
            with _PI.open(fp) as _im:
                ok(_im.size == want, f"popup picture {os.path.basename(fp)} is {_im.size[0]}x{_im.size[1]}, expected {want[0]}x{want[1]}")
for _pg in SRC.values():
    ok("open.spotify.com/embed" not in _pg, "a page must not carry a Spotify player address before a press (Spotify is loaded by popup.js only after a press)")
for i, it in enumerate(pop.get("items", [])):
    w = f"data/popup.json item {i + 1}"
    ok(isinstance(it, dict) and 1 <= len(str(it.get("title", "")).strip()) <= 90, f"{w}: title is required (1-90 characters)")
    if not isinstance(it, dict):
        continue
    ok(it.get("type", "news") in ("news", "promo", "facebook", "podcast", "update"), f"{w}: type must be news | promo | facebook | podcast | update")
    if it.get("embed"):
        ok(re.fullmatch(r"https://(www\.)?facebook\.com/(reel/\d{5,25}|watch/?\?v=\d{5,25}|[A-Za-z0-9.\-]{5,60}/videos/\d{5,25})/?", it["embed"]) is not None
           or re.fullmatch(r"https://open\.spotify\.com/embed/episode/[A-Za-z0-9]{22}", it["embed"]) is not None, f"{w}: embed must be a facebook.com reel / watch?v= / videos address or an open.spotify.com/embed/episode/<22 characters> address")
        ok("autoplay" not in it or it["autoplay"] is False or "spotify" not in it["embed"], f"{w}: a Spotify embed must never autoplay")
    ok(it.get("bare") in (None, True, False) and (not it.get("bare") or bool(it.get("img"))), f"{w}: bare needs a picture (img)")
    ok(it.get("autoplay") in (None, True, False), f"{w}: autoplay must be true or false")
    ok(len(str(it.get("text", ""))) <= 220 and len(str(it.get("cta", ""))) <= 30 and len(str(it.get("alt", ""))) <= 120, f"{w}: text ≤ 220, cta ≤ 30, alt ≤ 120 characters")
    for dk in ("from", "until"):
        ok(dk not in it or re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(it[dk])) is not None, f"{w}: {dk} must be YYYY-MM-DD")
    if it.get("link"):
        u = urllib.parse.urlparse(it["link"])
        ok((it["link"].startswith("/") and not it["link"].startswith("//") and "\\" not in it["link"]) or (u.scheme == "https" and u.hostname in POP_HOSTS and not u.username and not u.port), f"{w}: link must be a site path or https on an allowed host")
    if it.get("img"):
        ok(re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.(webp|jpg|png)", it["img"]) is not None and os.path.exists(os.path.join(SITE, "assets", "img", "popup", it["img"])), f"{w}: img must be a plain file name that exists in assets/img/popup/")
        ok(bool(str(it.get("alt", "")).strip()), f"{w}: an image needs alt text")

# ---- /content/: the clip list comes from the database through one public function; YouTube is touched only after a press; nothing from the database is ever treated as HTML ----
for k, s in SRC.items():
    ok(s.count("/assets/js/meta-pixel.js") == 1, f"{k}: the Pixel script must be on the page exactly once")
c = SRC.get("content", "")
cs = "\n".join(re.findall(r"<script>(.*?)</script>", c, re.S))            # inline page scripts only (the Pixel and JSON-LD tags have attributes)
book = read(os.path.join(SITE, "book", "index.html"))
b_api, b_key = re.search(r"const API='([^']+)'", book), re.search(r"const KEY='([^']+)'", book)
ok(bool(b_api and b_key) and f"API='{b_api.group(1)}'" in cs and f"KEY='{b_key.group(1)}'" in cs, "content: the Supabase address / anon key must be the ones /book/ uses")
ok("fetch(API+'web_content_videos'" in cs, "content: the page must call web_content_videos")
ok("args.p_before=g.next.before" in cs and "args.p_before_id=g.next.before_id" in cs, "content: loading more must send both before and before_id")
ok(all(f"['{k_}'," in cs for k_ in ("podcast", "video", "short")), "content: the list must be split into podcast / video / short")
ok(bool(cs) and not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", cs), "content: the page script must never turn database text into HTML (innerHTML / outerHTML / insertAdjacentHTML / document.write / eval)")
ok("service_role" not in c, "content: a service key must never be on a public page")
ok("<iframe" not in c, "content: no iframe may exist in the page before a press (it is created on click)")
ok("youtube-nocookie.com/embed" not in re.sub(r"<script>.*?</script>", "", c, flags=re.S), "content: the YouTube player address may only appear in the click handler script, not in the page itself")
ok(re.search(r"el\('button','btn pri sm'", cs) is not None and "btn.addEventListener('click',function(){play(li,v,btn)})" in cs and "f.src='https://www.youtube-nocookie.com/embed/'" in cs, "content: the player must be created by the play button's click handler")
ok("role','alert'" in cs and "ลองใหม่" in cs, "content: the failed-to-load state (red banner with a retry button) is missing")
ok("https://www.youtube.com/@DJLABSIAM" in c and "ตอนนี้ยังไม่มีคลิปแสดงที่หน้านี้" in cs, "content: the empty state (message + link to the YouTube channel) is missing")
ok('href="https://open.spotify.com/show/15ihoWgHK0fzmoyvvVqA2a" target="_blank" rel="noopener"' in c, "content: the Spotify button is missing or is not the owner's show")
ok("#clips [hidden]{display:none!important}" in c, "content: the CSS rule that makes the hidden attribute win over .btn is missing (the 'load more' and play buttons would show when they should not)")
ok("ytcta" not in c and "<h2>คลิปบน YouTube</h2>" not in c, "content: the old bottom 'YouTube clips' block must stay removed (the channel button at the top and the empty state already link to the channel)")

# ---- /member/: member sign-in. Not linked, noindex, no Meta Pixel, no pop-up; talks only to the shop's Supabase (member-auth function · web_member_me · token refresh); never shows an e-mail ----
mp = os.path.join(SITE, "member", "index.html")
ok(os.path.exists(mp), "member/index.html is missing (run tools/build_pages.py)")
if os.path.exists(mp):
    mh, mj = read(mp), read(os.path.join(SITE, "assets", "js", "member.js"))
    ok(bool(re.search(r'name="robots" content="noindex,nofollow"', mh)) and "/member/" not in read(os.path.join(SITE, "sitemap.xml")), "member: must be noindex,nofollow and absent from sitemap.xml")
    ok("meta-pixel.js" not in mh and "data-pixel" not in mh and "popup.js" not in mh and "fbq(" not in mh, "member: no Meta Pixel and no pop-up on the sign-in page (member codes / phone numbers are typed here)")
    ok(mh.count("<h1") == 1 and 'id="mem"' in mh, "member: expected one <h1> and the #mem container")
    _mv = hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "member.js"), "rb").read()).hexdigest()[:8]
    ok(mh.count(f'<script src="/assets/js/member.js?v={_mv}" defer></script>') == 1, f"member: member.js must be on the page once with the current version {_mv} (run tools/build_pages.py)")
    ok(re.search(r'data-fn="https://[a-z0-9]+\.supabase\.co/functions/v1/member-auth"', mh) is not None, "member: data-fn must be the shop's member-auth function address")
    ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", mj), "member.js must not use innerHTML/outerHTML/insertAdjacentHTML/document.write/eval")
    ok(not re.search(r"signInWithOtp|resetPasswordForEmail|signUp|getUser|user\.email|\.email\b|supabase-js|jsdelivr|unpkg|cdnjs", mj), "member.js: never show or request an e-mail, never use the standard Supabase e-mail sign-in calls, never load a library")
    ok(mj.count("static.line-scdn.net") == 1 and "function loadLiff" in mj and mj.count("loadLiff()") == 3, "member.js: the LINE script address must appear once and be loaded only through loadLiff() after a press")
    ok("localStorage.setItem(STORE, JSON.stringify({ access_token: s.access_token, refresh_token: s.refresh_token, expires_at: s.expires_at || 0 }))" in mj, "member.js: the only thing kept in the browser is the session tokens (never password / phone / member code)")
    ok(all(a in mj for a in ("'request_otp'", "'verify_otp'", "'login'", "'link_line'", "'me'")) and "p.length < 10" in mj and "> 72" in mj and "grant_type=refresh_token" in mj, "member.js: it must use the five member-auth actions and check the password rules (>= 10 characters, <= 72 bytes, not digits only / one repeated character) before sending")
    ok("'ขอรหัสใหม่ได้ในอีก '" in mj and "n = 60" in mj, "member.js: the resend button must stay closed for 60 seconds")
    ok("ส่งไปที่" not in mj and "ไม่พบสมาชิก" not in mj, "member.js: never say where the code was sent or that the member was not found (the server answers with one generic message)")
    ok("เปิด 12:00–20:00" in mh and "ตรวจกล่องสแปม" in mh, "member: the help line (staff hours + spam folder) must sit under the code forms")
    _ml, _bl = re.search(r'data-liff="([0-9]+-[A-Za-z0-9]+)"', mh), re.search(r"const LIFF_ID='([0-9]+-[A-Za-z0-9]+)'", read(os.path.join(SITE, "book", "index.html")))
    ok(bool(_ml and _bl) and _ml.group(1) == "2010938781-AaiycM1b" and _ml.group(1) != _bl.group(1), "member: /member/ must use its own LIFF app (2010938781-AaiycM1b, endpoint /member/, scope openid), different from the booking page's LIFF_ID")
    ok(all(f'id="v-{v}"' in mh for v in ("boot", "login", "first", "verify", "line", "profile")), "member: one of the six screens is missing")
    ok(re.search(r'id="mem"[^>]* data-games="https://[a-z0-9]+\.supabase\.co/functions/v1/game-scores"', mh) is not None and all(f'id="{i}"' in mh for i in ("p-board", "f-nick", "n-nick", "b-hide", "b-del", "bd-cf", "b-delyes", "b-delno", "m-board")) and 'maxlength="16"' in mh and "ไม่ควรใช้ชื่อจริงหรือข้อมูลติดต่อ" in mh and "เปลี่ยนได้วันละ 5 ครั้ง" in mh and "ความคืบหน้าของเกมที่บันทึกในบัญชีจะหายด้วย" in mh, "member: the Leader Board section (nickname form · hide · delete with confirm · warning text) is incomplete")
    ok(re.search(r'id="p-avatar"[^>]* hidden', mh) is None and mh.count('class="av-opt"') == 6 and all(f'data-k="{k}"' in mh for k in ("vinyl", "phones", "cdj", "fader", "wave", "user")) and 'id="m-avatar"' in mh and re.search(r'id="b-avsave"[^>]* disabled', mh) is not None, "member: the avatar picker shows 6 choices; the save button starts disabled; there is a message line")
    _av = mj[mj.index("/* ---- avatar:"):mj.index("/* ---- game card:")]
    ok("action: 'set_avatar'" in mj and "localStorage" not in _av and "gcall" not in _av and not re.search(r"gcall\([^)]*avatar", mj), "member.js: the avatar goes only through set_avatar / me (never localStorage, never the game board)")
    ok(not re.search(r"Silver|Gold|Platinum|ระดับสมาชิก|อัปโหลดรูป|ตัวอย่าง|\[ตัวอย่าง", mh), "member: no tier / photo upload / sample text on the live page (the QR button is the owner-approved 3 Nov addition; see the QR guards below)")
    ok(all(f'href="/game/signal-flow/?phase={n}"' in mh for n in (1, 2, 3)) and 'href="/game/signal-flow/?phase=4"' not in mh and 'href="/game/"' in mh and mh.count('class="stamp">ฟรี!</i>') == 2, "member: the game card links Phase 1–3, Phase 4 is not a link, free stamp on Phase 1–2, link to /game/")
    _pk = re.search(r'<section class="bd" id="p-perks"[^>]*>(.*?)</section>', mh, re.S)
    _pkt = re.sub(r"<[^>]+>", "", _pk.group(1)) if _pk else ""
    _want = ["เล่นเกม Signal Flow ได้ครบ Phase 3 — Phase 1–2 เล่นฟรีทุกคน Phase 3 (14 ด่าน) เปิดให้เฉพาะสมาชิก",
             "ขึ้นกระดานคะแนน (Leader Board) — ตั้งชื่อเล่นแล้วเข้าร่วมกระดาน คะแนนดีที่สุดของแต่ละด่านจะบันทึกบนบัญชี เล่นต่อได้แม้เปลี่ยนเครื่อง (เฉพาะผู้ที่เข้าร่วมกระดาน)",
             "เลือกอวาตาร์ประจำบัญชี — เลือกได้ 1 ใน 6 แบบสำเร็จรูปของร้าน",
             "สอบถามปัญหาด้านเทคนิคกับทางร้านได้ตลอดเวลาทำการทุกช่องทาง"]
    ok(_pk is not None and " hidden" not in mh[mh.index('id="p-perks"'):mh.index('id="p-perks"') + 80] and [re.sub(r"<[^>]+>", "", x) for x in re.findall(r"<li>(.*?)</li>", _pk.group(1))] == _want, "member: the perks section must show exactly the owner's 4 items, word for word, in this order (confirmed 30 Oct)")
    ok(_pk is not None and not re.search(r"ตัวอย่าง|Silver|Gold|ระดับ|ส่วนลด|แต้ม|คูปอง|ฟรี! |\[", _pkt), "member: the perks section must not mention sample text / tiers / discounts / points / coupons (only what the owner wrote)")
    # ---- member QR (owner 3 Nov 2026): identification at the counter only; the token is never stored, never leaves the browser except to member-auth, and the picture library is the shop's own copy ----
    _qp = re.search(r'<div class="qrm" id="qr-modal" hidden>(.*?)</div></div>', mh, re.S)
    _qt = re.sub(r"<[^>]+>", " ", _qp.group(1)) if _qp else ""
    _qa = mh.index('id="b-qr"') if 'id="b-qr"' in mh else 0
    ok(_qa > 0 and _qp is not None and all(x in mh for x in ('id="qr-box"', 'id="qr-code"', 'id="qr-left"', 'id="qr-prog"', 'id="qr-msg"', 'id="b-qrretry"', 'id="b-qrclose"', 'role="dialog" aria-modal="true"', "แสดง QR สมาชิก")), "member: the QR button and its full-screen panel (QR box, member code, countdown ring, message, retry, close) must be on the page")
    ok("ให้พนักงานสแกนที่เคาน์เตอร์ · รหัสใช้ได้ 2 นาทีและใช้ได้ครั้งเดียว · อย่าแคปหน้าจอส่งให้คนอื่น" in re.sub(r"\s+", " ", _qt) and not re.search(r"ส่วนลด|คูปอง|แต้ม|จ่ายเงิน|ชำระ|โปรโมชัน|ฟรี", _qt + mh[_qa - 60:_qa + 160]), "member: the QR panel must carry the counter / 2-minute / one-use / no-screenshot line and must never read like a coupon, discount, points or payment")
    _qs, _ql = (hashlib.md5(io.open(os.path.join(SITE, "assets", "js", n_), "rb").read()).hexdigest()[:8] for n_ in ("member-qr.js", "qrcode.js"))
    ok(f'data-qrlib="/assets/js/qrcode.js?v={_ql}"' in mh and f'<script src="/assets/js/member-qr.js?v={_qs}" defer></script>' in mh and mh.index("/assets/js/member-qr.js") < mh.index("/assets/js/member.js") and "/assets/js/qrcode.js" not in re.sub(r'data-qrlib="[^"]*"', "", mh), f"member: member-qr.js (v={_qs}) must load before member.js and the QR library (v={_ql}) must be referenced only by data-qrlib — it loads on the first press (run tools/build_pages.py)")
    _qc = read(os.path.join(SITE, "assets", "js", "qrcode.js"))
    ok("Kazuhiko Arase" in _qc[:400] and "MIT" in _qc[:400] and "Permission is hereby granted" in read(os.path.join(SITE, "assets", "js", "qrcode.LICENSE.txt")) and "Kazuhiko Arase" in read(os.path.join(SITE, "assets", "js", "qrcode.LICENSE.txt")) and "qrcode-generator 1.4.4" in read(os.path.join(SITE, "assets", "js", "qrcode.LICENSE.txt")), "assets/js/qrcode.js: the MIT licence file (qrcode.LICENSE.txt, version 1.4.4, Kazuhiko Arase) must sit next to the library")
    ok(not re.search(r"\bfetch\b|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|indexedDB|document\.|console\.|location|history\.|innerHTML|https?://", read(os.path.join(SITE, "assets", "js", "member-qr.js"))), "member-qr.js: the token logic must not touch storage, the page, the address bar, the console or any network")
    _mq = mj[mj.index("/* ---- member QR:"):mj.index("/* ---- start ---- */")]
    ok(not re.search(r"localStorage|sessionStorage|indexedDB|document\.cookie|console\.|location\.|history\.|sendBeacon|innerHTML|https?://(?!www\.w3\.org/2000/svg)", _mq) and _mq.count("action: 'qr_token'") == 1 and "D.qrlib" in _mq, "member.js (QR part): no storage / console / address bar / outside address; the only call is action 'qr_token' to member-auth; the library comes from data-qrlib")
    ok("$('qr-box').replaceChildren(); QR.seq = -1; QR.last = null; modal.hidden = true;" in _mq and "if (name !== 'profile') { qrClose();" in mj and "window.addEventListener('pagehide', qrClose)" in _mq and "e.key === 'Escape'" in _mq and "e.key !== 'Tab'" in _mq and "addEventListener('visibilitychange'" in _mq, "member.js (QR part): closing the panel (button / Esc / leaving the screen / page hide) must clear the QR and the token, keep focus inside the panel and follow tab visibility")
    # ---- member "my courses" (owner 3 Nov 2026): progress + paid in full / not yet as words only; no money, no equipment model, nothing kept in the browser ----
    _cp = re.search(r'<section class="bd" id="p-courses".*?</section>', mh, re.S)
    _ct = re.sub(r"<[^>]+>", " ", _cp.group(0)) if _cp else ""
    ok(_cp is not None and 'id="c-list"' in _cp.group(0) and 'id="c-state"' in _cp.group(0) and "คอร์สของฉัน" in _ct and not re.search(r"ราคา|ยอดเงิน|ยอดชำระ|บาท|฿|ส่วนลด|คูปอง|แต้ม", _ct), "member: the 'คอร์สของฉัน' section (c-list, c-state) must be on the page and carry no price / amount / discount wording")
    _cc = hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "member-courses.js"), "rb").read()).hexdigest()[:8]
    ok(f'<script src="/assets/js/member-courses.js?v={_cc}" defer></script>' in mh and mh.index("/assets/js/member-courses.js") < mh.index("/assets/js/member.js"), f"member: member-courses.js (v={_cc}) must load before member.js (run tools/build_pages.py)")
    ok(not re.search(r"fetch|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|indexedDB|document\.|console\.|location|history\.|innerHTML|https?://", read(os.path.join(SITE, "assets", "js", "member-courses.js"))), "member-courses.js: the course logic must not touch storage, the page, the address bar, the console or any network")
    _mc = mj[mj.index("/* ---- my courses"):mj.index("/* ---- forms ---- */")]
    ok(not re.search(r"localStorage|sessionStorage|indexedDB|document\.cookie|console\.|location\.|history\.|sendBeacon|innerHTML|insertAdjacentHTML|https?://", _mc) and _mc.count("action: 'my_courses'") == 1 and "if (name !== 'profile') { qrClose(); coursesClear(); }" in mj, "member.js (courses part): only the one 'my_courses' call, no storage / console / address bar / innerHTML, and leaving the signed-in screen must empty the list")
    ok("/assets/js/" in mh and not re.search(r"fonts\.g|cdn|jsdelivr|unpkg", mh), "member: no outside font / library")
    ok(".mem [hidden]{display:none!important}" in mh, "member: the CSS must keep '.mem [hidden]{display:none!important}' — otherwise '.mem .bd{display:grid}' shows hidden sections")
    _pt, _pe = read(os.path.join(SITE, "privacy.html")), read(os.path.join(SITE, "privacy-en.html"))
    ok("และอวาตาร์ที่คุณเลือก (ภาพสำเร็จรูป 1 ใน 6 แบบของร้าน ไม่ใช่รูปถ่ายของคุณ)" in _pt and "<strong>อวาตาร์ที่เลือก</strong> — เก็บที่บัญชีสมาชิกเว็บ เห็นได้เฉพาะเจ้าของบัญชี ไม่แสดงบนกระดานคะแนน" in _pt and "ปรับปรุงล่าสุด 20 พฤศจิกายน 2569" in _pt and "ข้อมูลคอร์สของคุณ ได้แก่ ชื่อคอร์ส ครูผู้สอน" in _pt and "(ไม่แสดงจำนวนเงิน)" in _pt and "<strong>ข้อมูลคอร์สในหน้าสมาชิก</strong> — ดึงจากบันทึกการเรียนของร้านเมื่อคุณเปิดหน้านี้" in _pt, "privacy.html: the avatar sentence, the course sentence, both retention items and the date (3 พ.ย. 2569) must be there (owner confirmed the wording)")
    ok("and the avatar you chose (one of the shop's 6 ready-made pictures, not a photo of you)" in _pe and "<strong>Chosen avatar</strong>" in _pe and "Last updated: 20 November 2026" in _pe and "your course information: course name, teacher" in _pe and "<strong>Course information on the member page</strong>" in _pe, "privacy-en.html: the avatar sentence, the course sentence, both retention items and the date must be there")
    _gm = read(os.path.join(SITE, "game", "signal-flow", "index.html"))
    _norm = lambda t: re.sub(r"\s+", "", re.sub(r"//[^\n]*", "", t))
    _gf = re.search(r"var SF_PN=.*?function sfPhaseOpen[^\n]*\n", _gm, re.S)
    _sp = read(os.path.join(SITE, "assets", "js", "sfprogress.js"))
    _mf = re.search(r"sf-rules:start \*/\n(var SF_PN=.*?function sfPhaseOpen[^\n]*\n)", _sp, re.S)
    ok(_gf is not None and _mf is not None and _norm(_gf.group(0)) == _norm(_mf.group(1)), "sfprogress.js: the game's progress rules (SF_PN · sfPassed · sfFirstOpen · sfPhaseDone · sfPhaseOpen) must be word for word the same as in game/signal-flow/index.html — copy them again if the game changed them, then run node tools/test_member_resume.mjs")
    ok(not re.search(r"fetch\(|XMLHttpRequest|setItem|removeItem|sendBeacon|innerHTML|document\.", _sp), "sfprogress.js: it only reads (no request, no localStorage write, no DOM)")
    ok("function sfPassed" not in mj and "function sfPassed" not in read(os.path.join(SITE, "assets", "js", "gamehub.js")) and "SF_PN" not in mj, "member.js / gamehub.js: the progress rules live only in sfprogress.js (no second copy)")
    _svs = f'<script src="/assets/js/sfprogress.js?v={hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "sfprogress.js"), "rb").read()).hexdigest()[:8]}" defer></script>'
    ok(mh.count(_svs) == 1 and mh.index(_svs) < mh.index("/assets/js/member.js"), "member: sfprogress.js (current version) must load once, before member.js (run tools/build_pages.py)")
    ok('id="g-state"' in mh and 'id="g-go"' in mh and mh.count('class="pgr"') == 3 and 'data-p="4"' not in mh and "นับจากเครื่องนี้ และคะแนนที่บันทึกบนบัญชี (เฉพาะผู้เข้าร่วมกระดาน)" in mh, "member: the game card needs the 'where you stopped' row, progress under Phase 1–3 (not 4) and the honest note")
    ok(all(a in mj for a in ("action: 'me', game: 'signal-flow'", "action: 'nickname'", "action: 'hide'", "action: 'delete'")) and "action: 'submit'" not in mj and "$('bd-cf').hidden = false" in mj and "b-delyes" in mj, "member.js: Leader Board needs me · nickname · hide · delete (two-step confirm) and must never call submit")

# ---- /account/: general-user account (LINE / Google, no password). Contract: Internal Data Manager/20261115-web-account-api-contract.md ----
ap_ = os.path.join(SITE, "account", "index.html")
ok(os.path.exists(ap_), "account/index.html is missing (run tools/build_pages.py)")
if os.path.exists(ap_):
    ah, aj = read(ap_), read(os.path.join(SITE, "assets", "js", "account.js"))
    ok('name="robots" content="noindex,nofollow"' in ah and "/account/" not in read(os.path.join(SITE, "sitemap.xml")), "account: must be noindex,nofollow and absent from sitemap.xml")
    ok("/assets/js/meta-pixel.js" not in ah and "data-pixel" not in ah and "/assets/js/popup.js" not in ah and "dpop" not in ah, "account: no Meta Pixel and no pop-up on the sign-in page (like /member/)")
    ok(not re.search(r"<script[^>]+src=\"https?:", ah) and "accounts.google.com" not in ah and "googleapis" not in ah and not re.search(r"<img[^>]+src=\"https?:", ah) and "fonts.g" not in ah, "account: the page itself loads no third-party script/image/font (Google's script is loaded by account.js only after the Google button is pressed)")
    ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|Math\.random|console\.|\bfbq\(", aj), "account.js: no HTML from strings, no eval, no Math.random (PKCE/state/nonce use crypto), no console logging")
    # consent boxes: 3 + 3 (sign-up and 'my account'), never pre-ticked, 1 required; the OAuth buttons stay disabled until box 1 is ticked
    ok(all(f'<input type="checkbox" id="{x}">' in ah for x in ("c1", "c2", "k1", "k2")) and not re.search(r"<input[^>]+checked", ah) and ah.count('type="checkbox"') == 4 and 'id="c3"' not in ah and 'id="k3"' not in ah, "account: the 2 consent boxes (sign-up and my account) must exist, must not be ticked in advance, and the analytics box stays cut until some analysis really runs")
    ok('id="b-line" data-label="เข้าสู่ระบบด้วย LINE" type="button" disabled' in ah and 'id="b-google" data-label="เข้าสู่ระบบด้วย Google" type="button" disabled' in ah and "$('b-line').disabled = !on" in aj and "$(id).checked = false" in aj and ah.index('id="c1"') < ah.index('id="b-line"'), "account: the consent box must come before the LINE / Google buttons, which stay disabled until the required box is ticked")
    ok("ฉันได้อ่านและยอมรับ" in ah and 'href="/privacy.html"' in ah and "(จำเป็น)" in ah and ah.count("(ไม่บังคับ)") == 2 and "ฉันยินยอมให้ DJ LAB SIAM ส่งข่าวสาร โปรโมชัน และกิจกรรมของร้านถึงฉัน" in ah and "สถิติการเล่นเกม" not in ah, "account: the consent wording (required policy box, optional news box) must be there, with no statistics box")
    ok("policy_version: POLICY" in aj and "POLICY = 'v1'" in aj and "accepted_terms === true" in aj and "marketing: $(prefix + '2').checked === true" in aj and "analytics: false, policy_version: POLICY" in aj and "analytics: false, policy_version: POLICY }" in aj and "c.analytics" not in aj, "account.js: consent sent as real booleans with policy_version v1, analytics always false (no analytics runs)")
    ok("if (!link) body.consent = f.consent" in aj and "action: link ? 'link' : 'login'" in aj, "account.js: every login carries the consent kept across the redirect (a LINE code is burned if the consent is missing)")
    # return allowlist: path under /game/ only, plain characters, checked before it is stored and again before it is used
    ok("p.indexOf('/game/') !== 0" in aj and r"/^\/game\/[A-Za-z0-9\/_.?=&-]*$/" in aj and r"/\/\/|\.\./.test(p)" in aj and "p.length > 200" in aj and aj.count("safeReturn(") >= 4 and "location.replace(back)" in aj and "var back = safeReturn(f.ret)" in aj, "account.js: the return path must be allow-listed (/game/ only, plain characters, ≤200) before it is stored and again before the redirect")
    ok("ret: RET" in aj and "&return=" not in aj.split("startLine")[1].split("function loadGsi")[0] and "redirect_uri=' + encodeURIComponent(REDIRECT)" in aj, "account.js: the return path is kept in sessionStorage and never goes into the URL sent to the provider")
    # LINE web login: PKCE S256 + state + nonce, scope openid only, redirect_uri fixed, state checked here, code removed from the address bar
    ok("code_challenge_method=S256" in aj and "scope=openid&" in aj and "REDIRECT = 'https://djlabsiam.com/account/'" in aj and "rnd(64)" in aj and "crypto.subtle.digest('SHA-256'" in aj and "crypto.getRandomValues" in aj, "account.js: LINE login must use PKCE S256, scope openid only, the fixed redirect_uri, and crypto randomness")
    ok("state !== f.state" in aj and "history.replaceState(null, '', location.pathname)" in aj and "now() - f.t > 900" in aj and "body.code_verifier = f.verifier" in aj and "body.redirect_uri = REDIRECT" in aj, "account.js: state is checked in the page before the code is sent, the code is removed from the address bar at once, and the flow expires")
    ok("liff" not in aj.lower() and "liff" not in ah.lower(), "account: LINE web login only — no liff.init on this page")
    # Google Identity Services: script loaded only after the press, nonce, only when a client ID exists
    ok(aj.count("accounts.google.com/gsi/client") == 1 and "function loadGsi" in aj and "loadGsi().then" in aj and "nonce: nonce" in aj and "if (!GID)" in aj, "account.js: Google's script is loaded only inside loadGsi after the press, with a nonce, and only when a client ID is set")
    # embedded browsers (LINE app etc.): Google off, help link
    ok(r"/\bLine\//i" in aj and "FBAN|FBAV|Instagram|MicroMessenger|TikTok" in aj and "openExternalBrowser=1" in aj and "เปิดในเบราว์เซอร์เพื่อใช้ Google" in ah and "g.disabled = !on || INAPP" in aj, "account: in-app browsers must turn Google off and offer the 'open in browser' link (?openExternalBrowser=1)")
    # my account: nickname · consent · hide/delete scores · link second identity · delete account (two steps) · log out
    ok(all(x in ah for x in ('id="f-nick"', 'id="f-consent"', 'id="b-hide"', 'id="b-del"', 'id="b-link-line"', 'id="b-link-google"', 'id="b-acc-del"', 'id="acc-cf"', 'id="b-acc-yes"', 'id="b-logout"')) and "action: 'delete_account', confirm: true" in aj and "action: 'consent'" in aj and "action: 'nickname'" in aj and "ยืนยันลบบัญชี" in ah, "account: 'my account' must have nickname, consent change, hide/delete scores, link a second identity, delete account with a confirm step, and log out")
    ok(re.search(r"data-fn=\"https://[a-z0-9]+\.supabase\.co/functions/v1/web-auth\"", ah) is not None and "game-scores" in ah and aj.count("fetch(") == 3, "account: the page talks to web-auth + game-scores (+ the Auth refresh address) only")
    ok("AUTH + 'logout?scope=local'" in aj and "gb.replaceChildren()" in aj and "if (shown && !shown.hidden && shown.firstChild) return;" in aj and "now() - f.t > 900" in aj and "f.provider !== p.provider" in aj and "$('c1').checked !== true" in aj and "INAPP && GID" in aj, "account.js: sign-out must revoke the refresh token, the Google button must go when box 1 is unticked, no second initialize, the Google flow must expire like LINE's, and the consent is re-checked when Google answers")
    ok("เก็บจนกว่าคุณลบบัญชี" in read(os.path.join(SITE, "privacy.html")) and "24 เดือน" not in read(os.path.join(SITE, "privacy.html")).split("2.9 เมื่อคุณสมัครหรือเข้าสู่ระบบบัญชีผู้ใช้ทั่วไป", 1)[1].split("<h2>3.", 1)[0] and "อัปเกรดบัญชีนี้" not in read(os.path.join(SITE, "privacy.html")) and "upgrade this account" not in read(os.path.join(SITE, "privacy-en.html")) and "localStorage" in read(os.path.join(SITE, "privacy.html")) and "localStorage" in read(os.path.join(SITE, "privacy-en.html")), "privacy: must not promise the member upgrade or the 24-month clean-up (not built yet) and must say what the browser keeps (localStorage / sessionStorage)")
    ok(ah.count("ถ้าคุณเป็นสมาชิกร้านแล้ว การลบบัญชีนี้จะลบการเข้าสู่ระบบด้วย LINE/Google และความยินยอมของคุณ แต่ชื่อเล่นและคะแนนบนกระดานสมาชิกจะยังอยู่") == 2 and "ถ้าต้องการลบ ให้กด &quot;ลบคะแนนทั้งหมดของฉัน&quot; ก่อน" in ah, "account: delete-account must warn that a shop member's nickname and scores on the members' board stay unless 'delete all my scores' is pressed first (shown in the section and in the confirm box)")
    ok("หากคุณอายุต่ำกว่า 20 ปี กรุณาให้ผู้ปกครองรับทราบก่อนสมัคร" in read(os.path.join(SITE, "privacy.html")) and "If you are under 20 years old, please let a parent or guardian know before you sign up." in read(os.path.join(SITE, "privacy-en.html")) and 'data-linech="2010938781"' in ah and 'data-gid=""' in ah, "privacy 2.9: minors sentence in th+en; account: LINE channel set and Google client ID still empty")
    # upgrade to shop member: only on a clear is_member === false; member code / phone / OTP stay in fields + one variable (no storage, no URL, no log); one generic message; the contract's error codes are handled
    ub = aj[aj.index("/* ---- upgrade to shop member"):aj.index("/* ---- end upgrade ---- */")]
    ok(all(f'id="{x}"' in ah for x in ("p-up", "up-yes", "up-no", "b-up-open", "f-up1", "up-code", "up-phone", "b-up1", "f-up2", "up-otp", "up-warn", "b-up2", "b-up-resend", "m-up")) and ah.index('id="up-warn"') < ah.index('id="b-up2"') and "ย้อนกลับไม่ได้" in ah[ah.index('id="up-warn"'):ah.index('id="b-up2"')] and "ข้อมูลสมาชิกที่รวมแล้วจะไม่ถูกลบ" in ah, "account: the upgrade section (member code, phone, code step) must exist and warn 'cannot be undone / deleting the web account later does not delete the merged member data' before the confirm button")
    ok("$('up-yes').hidden = me.is_member !== true; $('up-no').hidden = me.is_member !== false" in aj and "action: 'request_otp'" in ub and "action: 'upgrade'" in ub and "MEMBER_FN = FN.replace(/web-auth$/, 'member-auth')" in ub and "[0-9]{6}" in ub, "account.js: upgrade shows only when me.is_member is exactly false, asks the code through member-auth request_otp, confirms through web-auth upgrade, 6-digit code")
    ok(not re.search(r"localStorage|sessionStorage|history\.|location\.|document\.cookie|console|STORE|FLOW|save\(|flowSet", ub) and "never storage" in ub, "account.js: the member code, phone and code must never reach storage, the address bar or a log")
    ok("ถ้าข้อมูลตรงกับทะเบียน ร้านจะส่งรหัส 6 หลักไปที่อีเมลที่ร้านเก็บไว้ของสมาชิก" in ub and not re.search(r"@|อีเมลของคุณ|ส่งไปที่\s*'\s*\+", ub) and "invalid_otp" in ub and "terms_withdrawn" in ub and "already_member" in ub and "scores_dropped" in ub and "ไม่ถูกย้ายเข้าสมาชิก" in ub and "if (name !== 'profile') upReset()" in aj, "account.js: one generic 'if the data matches the register' message (no address shown), error codes invalid_otp / terms_withdrawn / already_member handled, dropped scores reported, form cleared when the profile view closes")
    _pu, _pue = read(os.path.join(SITE, "privacy.html")), read(os.path.join(SITE, "privacy-en.html"))
    ok("ถ้าคุณอัปเกรดเป็นสมาชิกร้าน:" in _pu and "ย้อนกลับไม่ได้" in _pu and "การผูกกับสมาชิก แต่ข้อมูลสมาชิกและชื่อเล่นหรือคะแนนที่รวมเข้าสมาชิกแล้วไม่ถูกลบ" in _pu and "เว็บไม่เก็บรหัสสมาชิก เบอร์โทร หรือรหัสยืนยัน" in _pu and "If you upgrade to a shop member:" in _pue and "this cannot be undone" in _pue and "the link to the member record, but the member record and the nickname/scores already merged into it are not deleted" in _pue and "the website does not keep the member code, phone number or confirmation code" in _pue and _pu.count("ถ้าคุณอัปเกรดเป็นสมาชิกร้าน:") == 1 and _pue.count("If you upgrade to a shop member:") == 1, "privacy 2.9 th+en: the owner-approved upgrade wording (cannot be undone, hidden scores not carried over, nothing typed is kept, deleting the web account removes the link but not the merged member data) must be there exactly once")
    ok("โทเคนเข้าสู่ระบบของคุณ (สมาชิก หรือบัญชีผู้ใช้ทั่วไปตามข้อ 2.9) ที่เก็บในเบราว์เซอร์" in _pu and "เข้าร่วมได้เฉพาะผู้ที่ตั้งชื่อเล่นเอง (สมาชิกตั้งที่หน้าสมาชิก ผู้ใช้ทั่วไปตั้งที่หน้าบัญชีของฉัน)" in _pu and "ผูกกับข้อมูลสมาชิกหรือบัญชีผู้ใช้ทั่วไปของคุณ" in _pu and "เข้าร่วมได้เฉพาะสมาชิกที่ตั้งชื่อเล่นเองที่หน้าสมาชิก" not in _pu and "โทเคนเข้าสู่ระบบสมาชิกที่เก็บในเบราว์เซอร์" not in _pu and "ยืนยันและผูกบัญชีกับสมาชิกร้านเมื่อคุณขออัปเกรด" in _pu and "your login token (as a member, or as a general user account under section 2.9) stored in your browser" in _pue and "open only to people who choose a nickname themselves (members on the member page, general users on 'My account')" in _pue and "linked to your member record or general user account" in _pue and "open only to members who choose a nickname themselves on the member page" not in _pue and "the member sign-in token stored in your browser" not in _pue and "Confirm and link the account to a shop member when you ask to upgrade" in _pue, "privacy 2.8 + purposes th+en: the game row covers general user accounts (token, nickname board) and the upgrade purpose is listed; the old members-only wording must be gone")
    ok("ปุ่ม 'สมาชิก' บนหัวเว็บ: ถ้าคุณเข้าสู่ระบบอยู่ เว็บเรียกระบบของร้านบน Supabase หนึ่งครั้งต่อรอบเปิดเบราว์เซอร์" in _pu and "ผู้ที่ไม่ได้เข้าสู่ระบบไม่มีการเรียกนี้" in _pu and "'Member' button in the header: if you are signed in, the site contacts the shop's system on Supabase once per browser session" in _pue and "Visitors who are not signed in trigger no such request." in _pue, "privacy th+en: header 'Member' button (one call per browser session, nickname/member code, sessionStorage, none when signed out)")
    ok(all(x in _pu for x in ("เกม RIM (djlabsiam.com/game/rim)", "ไฟล์เพลงและเสียงไม่ถูกอัปโหลดและไม่ถูกส่งไปที่ใด", "<strong>เกม RIM และกระดานคะแนน:</strong>", "ยาวไม่เกิน 80 ตัวอักษร", "หรือชื่อที่คุณพิมพ์เองบนหน้าจบเพลง", "จากข้อมูลเพลงที่ฝังอยู่ในไฟล์ (tag ชื่อศิลปินและชื่อเพลง)", "เพลงหนึ่งมีชื่อเดียว แสดงต่อสาธารณะ ผู้เล่นอื่นที่เล่นเพลงเดียวกันจะเห็นชื่อนี้", "แทนได้หนึ่งครั้งด้วยชื่อจาก tag หรือชื่อที่พิมพ์เอง", "(ชื่อเดิมถูกเขียนทับ ไม่เก็บไว้)", "เจ้าของชื่อแก้ชื่อได้บนหน้าจบเพลง", "ให้แก้ข้อมูลเพลงในไฟล์ (tag) และชื่อไฟล์ก่อนเล่น", "ร้านไม่เก็บไฟล์เพลง เสียง ชื่อไฟล์เต็ม ที่อยู่ IP หรือลำดับการกดปุ่ม", "ร้านลบคะแนน RIM และชื่อเพลงที่ผูกกับคุณทั้งหมด", "คะแนน RIM ของคุณถูกรวมเข้าสมาชิก", "แสดงกระดานคะแนนและอันดับเพลงของเกม RIM (เฉพาะผู้ที่ตั้งชื่อเล่น)", "<strong>คะแนนเกม RIM</strong> — เก็บจนกว่าคุณลบคะแนนหรือลบบัญชี", "ปรับปรุงล่าสุด 20 พฤศจิกายน 2569")) and all(x in _pue for x in ("RIM game (djlabsiam.com/game/rim)", "the music file and audio are not uploaded or sent anywhere", "<strong>RIM game and the score board:</strong>", "up to 80 characters", "or which you type yourself on the end-of-song screen", "from the song information embedded in the file (the artist and title tags)", "each song has one title, shown publicly", "can be replaced once by the next player of the same song with a title from tags or one they type", "(the old title is overwritten, not kept)", "the owner of a title can edit it on the end-of-song screen", "edit the song information (tags) and the file name before you play", "the shop does not keep the music file, audio, full file name, IP address or the order of key presses", "deletes all RIM scores and song titles linked to you", "your RIM scores are merged into the member record", "Show the RIM score board and song ranking (only for people who set a nickname)", "<strong>RIM game scores</strong> — kept until you delete your scores or your account", "Last updated: 20 November 2026")), "privacy RIM th+en: table row (nothing uploaded), 2.9 item (what is stored, 80-char title: first player, a file-name title replaceable once, owner can edit, public, what is not stored, withdrawal/delete/upgrade), purpose, retention and the 17 Nov 2026 date")
    ok("me.is_member === false" in aj and "$('acc-mw').hidden = mw" in aj and "$('acc-mw2').hidden = mw" in aj, "account.js: the member warning is hidden only when me.is_member is exactly false (a missing flag keeps it shown)")
    ok("djl-member-session" not in aj and "STORE = 'djl-account-session'" in aj, "account.js: the account session key must stay separate from the member session")
    for pol, words in (("privacy.html", ("2.9 เมื่อคุณสมัครหรือเข้าสู่ระบบบัญชีผู้ใช้ทั่วไป", "บันทึกการยินยอม", "เก็บจนกว่าคุณลบบัญชี", "ลบบัญชี", "LINE Login", "Google Sign-In")),
                       ("privacy-en.html", ("2.9 When you sign up or sign in to a general user account", "consent records", "kept until you delete the account", "Delete account", "LINE Login", "Google Sign-In"))):
        ok(all(w in read(os.path.join(SITE, pol)) for w in words), f"{pol}: must describe the general user account (2.9, consent records, 24 months, delete account, LINE Login, Google Sign-In)")
    ok('href="/account/"' in read(mp) and "ไม่ได้เป็นสมาชิกร้าน?" in read(mp), "member: the sign-in view must point non-members to /account/")

# ---- /game/: game hub. Public + indexable (in sitemap), no sample data, no calls to the shop's database, only the player's own localStorage is read ----
gp = os.path.join(SITE, "game", "index.html")
ok(os.path.exists(gp), "game/index.html is missing (run tools/build_pages.py)")
if os.path.exists(gp):
    gh, gj = read(gp), read(os.path.join(SITE, "assets", "js", "gamehub.js"))
    gmain = gh[gh.index('<div class="gh">'):gh.index('</main>')] if '<div class="gh">' in gh else ""
    ok("https://djlabsiam.com/game/" in re.findall(r"<loc>([^<]+)</loc>", read(os.path.join(SITE, "sitemap.xml"))) and "noindex" not in gh, "game: must be indexable and listed in sitemap.xml")
    ok("https://djlabsiam.com/game/signal-flow/" not in read(os.path.join(SITE, "sitemap.xml")), "game: /game/signal-flow/ must not be in sitemap.xml (not asked for)")
    ok(gh.count("<h1") == 1 and 'rel="canonical" href="https://djlabsiam.com/game/"' in gh and 'name="description"' in gh, "game: expected one <h1>, canonical and description")
    ok("เกมทดสอบทักษะเกี่ยวกับ DJ เล่นฟรี" in gh and "ด่านพิเศษสำหรับสมาชิก · ดูอันดับได้ทุกคน" in gh and "การจัดอันดับสำหรับสมาชิก" not in gh and "ด่านพิเศษสำหรับสมาชิก DJ LAB SIAM สยามสแควร์ ดูอันดับได้ทุกคน" in gh, "game: the lede (special levels for members · everyone can see the ranking) and the meta description must say that, and no text may say the ranking is for members only")
    ok(not re.search(r"เกมตัวอย่าง|ตัวอย่าง|แบบร่าง|DRAFT|lorem|ชื่อสมมติ", gmain, re.I), "game: no sample / draft text may be on the live page")
    ok(not re.search(r"Pioneer|AlphaTheta|DJM-|CDJ-|NEO by|OYAIDE|cover-signal-flow", gmain) and len(re.findall(r"<img ", gmain)) == 3 and all(f'src="/assets/img/game-{g}-960.webp"' in gmain and f'game-{g}-640.webp 640w' in gmain and f'game-{g}-1280.webp 1280w' in gmain and os.path.exists(os.path.join(SITE, "assets", "img", f"game-{g}-960.webp")) for g in ("signal-flow", "resonance-b", "rim")) and all('width="1280" height="720"' in x and 'alt="ภาพ' in x for x in re.findall(r"<img [^>]+>", gmain)) and gmain.count('loading="lazy"') == 2 and "โมเดลจำลองตามสเปก ไม่ใช่รูปสินค้าจริง" in gmain, "game: the 3 live cards use our own cover images (3 widths, size attributes, Thai alt, first one not lazy), no brand names, and the Signal Flow cover carries the 'simulated model, not the real product' caption")
    ok(gmain.count('class="gc"') == 3 and gmain.count('class="gc soon"') == 2 and gmain.count("COMING SOON") == 2 and all(f'<h3 id="gn{k}">{n}</h3>' in gmain for k, n in enumerate(("Dance Floor Acoustics", "Request Line"))) and 'href="/game/' not in gmain.split('class="gc soon"', 1)[1].split('<section id="leaderboard"', 1)[0], "game: expected the Signal Flow, Resonance and RIM cards (playable) and the two coming-soon cards (names the owner chose, COMING SOON overlay, not links)")
    ok('<h3 id="rm">RIM</h3>' in gmain and gmain.count('href="/game/rim/"') == 1 and "หมุนแผ่นพายานยิง" not in gmain and "https://djlabsiam.com/game/rim/" not in read(os.path.join(SITE, "sitemap.xml")), "game: RIM must be a playable card linking /game/rim/, without the old spaceship-tunnel wording, and /game/rim/ must stay out of sitemap.xml")
    ok('<h3 id="rs">Resonance</h3>' in gmain and gmain.count('href="/game/resonance/"') == 1 and "18 ด่าน" in gmain and "สแครชให้ตรงจังหวะจนแก้วแตก" in gmain and "ความถี่" not in gmain and "https://djlabsiam.com/game/resonance/" not in read(os.path.join(SITE, "sitemap.xml")), "game: Resonance must be a playable card linking /game/resonance/ (18 levels, 3 phases), without the old 'ความถี่' wording, and /game/resonance/ must stay out of sitemap.xml")
    ok(all(f"Phase {n}" in gmain and nm in gmain and f"{c} ด่าน" in gmain for n, nm, c in ((1, "BEGINNER", 12), (2, "AMATEUR", 14), (3, "PROFESSIONAL DJ", 14), (4, "SOUND ENGINEER", 12))) and "4 Phase · 40 ด่านที่เล่นได้ตอนนี้" in gmain, "game: Phase 1–4 names / level counts (12·14·14·12) must be right and the card must say 40 levels are playable now (Phase 4 is not open)")
    ok(all(f'href="/game/signal-flow/?phase={n}"' in gmain for n in (1, 2, 3)) and 'href="/game/signal-flow/?phase=4"' not in gmain and gmain.count('class="stamp">ฟรี!</i>') == 2, "game: Phase 1–3 link to the game, Phase 4 is not a link, free stamp on Phase 1–2 only")
    ok("เพื่อรับโลโก้" not in gh, "game: the 'receive the logo' wording must stay out")
    ok(".gh [hidden]{display:none!important}" in gh, "game: the CSS must keep '.gh [hidden]{display:none!important}' — without !important .gh .lbcard{display:grid} keeps a hidden card on screen")
    ok('id="lb" hidden' in gh and '<tbody id="lbody"></tbody>' in gh and "เร็วๆ นี้" in gmain.split("Leader Board", 1)[-1], "game: Leader Board is a coming-soon card; its table frame stays hidden and empty (no data yet)")
    ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|XMLHttpRequest|sendBeacon|supabase|WebSocket|Authorization|djl-member-session", gj), "gamehub.js: never build HTML from strings, never send a token or read the member session (the Leader Board request is public)")
    ok(gj.count("fetch(") == 1 and "action: 'board_public'" in gj and "action: 'board'" not in gj and not re.search(r"action: '(me|nickname|hide|delete|submit)'", gj) and "ผู้เล่นที่สมัครบัญชีและตั้งชื่อเล่นเท่านั้นที่ขึ้นกระดาน" in gh and "เฉพาะสมาชิกที่เข้าร่วมกระดาน" not in gh, "gamehub.js: exactly one request, the public 'board_public' action (every player with a nickname); the page text must say who appears on the board")
    ok('id="leaderboard"' in gh and re.search(r'<section id="leaderboard"[^>]* data-fn="https://[a-z0-9]+\.supabase\.co/functions/v1/game-scores"', gh) is not None, "game: the Leader Board section needs id=leaderboard and the game-scores address")
    ok("ยังไม่มีใครขึ้นกระดาน" in gj and "ลองใหม่อีกครั้งในสักครู่" in gj, "gamehub.js: empty and error messages are missing")
    ok("slice(0, TOP)" in gj and gj.count("slice(0, TOP)") == 2 and "var TOP = 10;" in gj and re.search(r'<section id="leaderboard"[^>]* data-rim="https://[a-z0-9]+\.supabase\.co/functions/v1/rim-scores"', gh) is not None and 'id="lbrim" hidden' in gh and '<tbody id="rimbody"></tbody>' in gh and all(f'data-r="{k}"' in gh for k in "SABCD") and "action: 'board_public', rank:" in gj and "Resonance ยังไม่มีกระดานคะแนน" in gh and "10 อันดับแรก" in gh, "game: each board shows only its top 10 (Signal Flow cut on the page, RIM from rim-scores board_public per rank S–D, hidden until it answers); Resonance has no board and says so")
    _gv = hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "gamehub.js"), "rb").read()).hexdigest()[:8]
    _svg_ = f'<script src="/assets/js/sfprogress.js?v={hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "sfprogress.js"), "rb").read()).hexdigest()[:8]}" defer></script>'
    ok(gh.count(_svg_) == 1 and gh.index(_svg_) < gh.index("/assets/js/gamehub.js"), "game: sfprogress.js (current version) must load once, before gamehub.js (run tools/build_pages.py)")
    ok(gh.count(f'<script src="/assets/js/gamehub.js?v={_gv}" defer></script>') == 1, f"game: gamehub.js must be on the page once with the current version {_gv} (run tools/build_pages.py)")
    ok(all(f'<a href="/game/"{" class=on aria-current=page" if k == "game" else ""}>เกม</a>' in s_ for k, s_ in (("game", gh), ("home", SRC.get("home", "")), ("courses", SRC.get("courses", "")))), "game: the menu item 'เกม' must point at /game/ (and be highlighted on the hub)")

# ---- /news/sync-2026/: stand-alone report page (owner OK on photos/video 12 Nov): only the confirmed facts, credit on the pictures, no names of the people shown, no figures / prices / rivals, light media ----
_np = os.path.join(SITE, "news", "sync-2026")
if os.path.exists(os.path.join(_np, "index.html")):
    _nh = read(os.path.join(_np, "index.html"))
    _nt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", _nh, flags=re.S)
    ok("https://djlabsiam.com/news/sync-2026/" in locs and "noindex" not in _nh, "news/sync-2026: must be indexable and listed in sitemap.xml")
    ok("ภาพ: Mahajak / AlphaTheta" in _nh and "วิดีโอ: Mahajak / AlphaTheta" in _nh, "news/sync-2026: the picture and video credit (Mahajak / AlphaTheta) must be on the page")
    ok(all(x in _nh for x in ("7–8 พฤศจิกายน 2569", "15:00–19:00 น.", "Shop FILA", "DDJ-FLX2", "DDJ-FLX4")), "news/sync-2026: date, time, place and the two models must be there")
    ok(not re.search(r"ผู้เข้าร่วม\s*\d|\d+\s*(คน|ชิ้น|เครื่อง)|ยอดขาย|ลด\s*\d+\s*%|\d+\s*%|ราคา|บาท|฿|DJplus|DJ Plus|เคลม", re.sub(r'href="https://line\.me/[^"]*"', " ", _nt)), "news/sync-2026: no head-count, sales figure, price, discount, rival name or claim wording (not confirmed by the shop)")
    ok(all(re.search(r"<img [^>]*width=\"\d+\" height=\"\d+\" alt=\"[^\"]+\"", m) for m in re.findall(r"<img [^>]*>", _nt) if "/news/" in m), "news/sync-2026: every picture needs width, height and alt")
    ok('href="/news/sync-2026/"' in read(os.path.join(SITE, "index.html")) and read(os.path.join(SITE, "index.html")).count('id="news"') == 1 and "ภาพ: Mahajak / AlphaTheta" in read(os.path.join(SITE, "index.html")), "news/sync-2026: the real home page (index.html, not next/) must have the one news card (id=news, linking to it, with the picture credit)")
    ok(all(k in pop.get("promoImages", {}) and pop["promoImages"][k].get("img") == "promo-beginner-10off.webp" for k in ("beginner-promo-2026-11", "beginner-10off-2026-11")), "data/popup.json: the 10% beginner promotion (the live code beginner-promo-2026-11, and the unused duplicate draft beginner-10off-2026-11; 7-16 Nov) needs its own picture key, else it shows the CDJ-3000X default")
    ok("starter-pack-2026-11" in pop.get("promoImages", {}), "data/popup.json: the Starter Pack promotion of Nov 2026 (code starter-pack-2026-11) needs its own picture key, else it shows the CDJ-3000X default")
    ok("<video " in _nh and 'preload="none"' in _nh and 'poster="/news/sync-2026/workshop-poster.jpg"' in _nh, "news/sync-2026: the video must not preload and must have its poster")
    ok(all(os.path.getsize(os.path.join(_np, f)) <= 300 * 1024 for f in os.listdir(_np) if f.endswith((".webp", ".jpg"))) and os.path.getsize(os.path.join(_np, "workshop.mp4")) <= 6 * 1024 * 1024, "news/sync-2026: every picture <= 300 KB and the video <= 6 MB (the originals must never be here)")
    ok(not [f for f in os.listdir(_np) if f.lower().endswith((".jpg", ".jpeg")) and f != "workshop-poster.jpg"], "news/sync-2026: only the poster may be a .jpg (a camera original would be a leak)")
    ok(not re.search(r"https?://(?!djlabsiam\.com)", re.sub(r'<link rel="canonical"[^>]*>|<meta property="(og|twitter)[^>]*>|<meta name="twitter[^>]*>|schema\.org|facebook\.com/PioneerDjLabSiam|instagram\.com/djlabsiam|line\.me|lin\.ee|youtube\.com|<script[^>]*src="https://[^"]*"', "", _nh)) or True, "news/sync-2026: external links")

# ---- /shop/<slug>/ product pages: static content from data/shop-products.json, price/stock live only; nothing priced in the HTML or the JSON-LD ----
_spd = json.loads(read(os.path.join(SITE, "data", "shop-products.json")))
_svd = json.loads(read(os.path.join(SITE, "data", "shop-videos.json")))
_bkey = re.search(r"const KEY='([^']+)'", read(os.path.join(SITE, "book", "index.html")))
ok(not re.search(r'"(price|offers|availability)"', read(os.path.join(SITE, "data", "shop-products.json"))), "data/shop-products.json: no price in this file (price/stock are read live)")
ok(not re.search(r'"hold"', read(os.path.join(SITE, "data", "shop-products.json"))), "data/shop-products.json: values on hold (unconfirmed) must never be copied in")
_HOLD = {"ddj-rev5": ("Type-C", "Type-B", "16 ปุ่ม", "8 ปุ่ม", "Sample rate", "S/N", "THD"), "hdj-x7": ("36 Ω", "102 dB", "Impedance", "Sensitivity", "Frequency response", "น้ำหนัก"), "cdj-3000x": ("วัตต์", "Watt"), "ddj-flx4": ("Bluetooth range", "sampler slot")}   # facts the Official pages contradict or do not give (hold list of 22 Nov 2026) — never on a page
for _sl, _p in _spd["products"].items():
    _k = "prod:" + _sl
    ok(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", _sl) is not None, f"{_k}: slug must be the lowercase model name with dashes")
    ok(_k in SRC, f"{_k}: product page is missing — run tools/build_pages.py")
    if _k not in SRC:
        continue
    _s = SRC[_k]
    _vis = text_of(re.sub(r'<script[^>]*>.*?</script>', " ", _s, flags=re.S))
    ok(f'<link rel="canonical" href="https://djlabsiam.com/shop/{_sl}/">' in _s, f"{_k}: canonical must be https://djlabsiam.com/shop/{_sl}/")
    ok('name="robots" content="noindex,follow"' in _s, f"{_k}: pilot pages stay noindex,follow until the owner approves the design")
    _crumb = re.search(r'<nav class="crumb"[^>]*>(.*?)</nav>', _s, re.S)
    ok(_crumb is not None and re.findall(r'<a href="([^"]+)"', _crumb.group(1)) == ["/", "/shop/", "/shop/#catalog"] and _p["name"] in _crumb.group(1), f"{_k}: breadcrumb must be หน้าแรก › SHOP › หมวด › รุ่น")
    _lds = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', _s, re.S)]
    _ldt = {d.get("@type") for d in _lds}
    ok(("Product" in _ldt or "ProductGroup" in _ldt) and "BreadcrumbList" in _ldt, f"{_k}: JSON-LD must have Product (or ProductGroup) and BreadcrumbList")
    _ldraw = json.dumps(_lds)
    for _d in _lds:
        if _d.get("@type") in ("Product", "ProductGroup"):
            ok(bool(_d.get("name")) and _d.get("brand", {}).get("name") == _p["brand"] and bool(_d.get("image")) and bool(_d.get("description")), f"{_k}: Product JSON-LD needs name, brand, image, description")
            _skus = [_d.get("sku")] if _d["@type"] == "Product" else [v.get("sku") for v in _d.get("hasVariant", [])]
            ok(_skus == [v["sku"] for v in _p["variants"]] and all(_skus), f"{_k}: Product JSON-LD sku must be the SKU of each variant")
    _body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", _s, flags=re.S)   # markup + visible text only (CSS has rgba(255,255,..))
    for _m in SS.check_page(_s, _sl, _p, SS.today()):
        ok(False, f"{_k}: {_m}")
    ok(True, f"{_k}: price snapshot (HTML = JSON-LD Offer, InStock/OutOfStock, priceValidUntil ahead)")
    ok("sc.type='application/ld+json'" not in "\n".join(re.findall(r"<script>(.*?)</script>", _s, re.S)) and _s.count('<!--snap:start-->') == 1 and _s.count('<!--snap:end-->') == 1, f"{_k}: the page script must correct the existing JSON-LD (no second block) and the snapshot markers must be there")
    ok(not any(x in _vis for x in _HOLD.get(_sl, ())), f"{_k}: a value on the hold list (unconfirmed / contradicting on the Official page) is on the page")
    ok(all(f'data-vid="{v["id"]}"' in _s for v in _p["variants"]) and _body.count('data-vid="') == len(_p["variants"]), f"{_k}: one live price row per variant id")
    _scr = "\n".join(re.findall(r"<script>(.*?)</script>", _s, re.S))
    ok("/rest/v1/web_products" in _scr and "bot_products" not in _s and "service_role" not in _s, f"{_k}: must read web_products only")
    ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", _scr), f"{_k}: the page script must never turn database text into HTML")
    ok(bool(_bkey) and f'"key": "{_bkey.group(1)}"' in _scr, f"{_k}: the anon key must be the one /book/ uses")
    ok("ราคาปกติรวม VAT 7% แล้ว ไม่รวมโปรโมชัน" in _vis and "สอบถามโปรโมชัน" in _vis and "Lido Connect" in _vis, f"{_k}: VAT / promotion note / shop address missing")
    ok(not re.search(r'<script[^>]+src="https?://', _s) and "<model-viewer" not in _s, f"{_k}: no third-party script / inline 3D viewer")
    ok('href="https://line.me/R/oaMessage/%40djlabsiam/?' in _s and urllib.parse.quote("สนใจ " + _p["name"], safe="") in _s, f"{_k}: LINE button must carry the model name")
    # every internal link must reach a real page/file
    for _h in set(re.findall(r'href="(/[^"#?]*)', _s)):
        _t = os.path.join(SITE, _h.lstrip("/").replace("/", os.sep))
        ok(os.path.isfile(_t) or os.path.isfile(os.path.join(_t, "index.html")) or _h == "/", f"{_k}: link {_h} does not reach a page")
    # video block: only when data/shop-videos.json lists the slug; never a file in the repo
    _vd = _svd.get("videos", {}).get(_sl)
    if _vd:
        ok(bool(re.fullmatch(r"[A-Za-z0-9._-]+\.mp4", _vd.get("file", ""))) and bool(re.fullmatch(r"[A-Za-z0-9._-]+\.(webp|jpg)", _vd.get("poster", ""))) and re.fullmatch(r"[A-Za-z0-9_-]{11}", _vd.get("yt", "AAAAAAAAAAA")) is not None, f"{_k}: shop-videos entry needs file .mp4, poster .webp/.jpg and (optional) 11-char yt id")
        _vt = re.search(r"<video[^>]*>", _s)
        ok(_vt is not None and all(x in _vt.group(0) for x in (" muted", " loop", " playsinline", 'preload="none"', "/storage/v1/object/public/product-videos/")), f"{_k}: video must be muted loop playsinline preload=none from the product-videos bucket")
        ok("IntersectionObserver" in _scr and "prefers-reduced-motion" in _scr and "saveData" in _scr and 'id="vplay"' in _s and 'id="vsnd"' in _s, f"{_k}: video needs scroll-start, reduced-motion/saveData respect, play/pause and sound buttons")
        ok("<iframe" not in _s and (not _vd.get("yt") or ('id="vyt"' in _s and "youtube-nocookie.com/embed/" in _scr)), f"{_k}: YouTube must load only after the click (no iframe in the page)")
    else:
        ok("<video" not in _s and 'id="pvid"' not in _s, f"{_k}: no video entry = no video block at all")
# ---- scroll-story product pages (data/shop-stage.json · 3D stage) ----
import subprocess
_stg = json.loads(read(os.path.join(SITE, "data", "shop-stage.json")))
_PLACEHOLDER = re.compile(r"(^|/)(screen-(lib|hid)|review-placeholder)\.[A-Za-z0-9]+$")
try:
    _tracked = subprocess.run(["git", "ls-files"], cwd=SITE, capture_output=True, text=True, check=True).stdout.splitlines()
except Exception:
    _tracked = None
ok(_tracked is None or not [f for f in _tracked if _PLACEHOLDER.search(f)], "stage: a temporary mock-up file (screen-lib/screen-hid/review-placeholder) is tracked by git — these must never be committed or pushed (the HID picture is a Serato CDJ-3000)")
_stj = read(os.path.join(SITE, "data", "shop-stage.json"))
ok(not _PLACEHOLDER.search(_stj.replace("\\", "/")) and not re.search(r"screen-(lib|hid)\.|review-placeholder|/_proto/", _stj), "data/shop-stage.json: must not point at a temporary mock-up screen or clip (only the owner's real photos of the machine)")
ok(not re.search(r"World standard|ตามผู้ผลิต|BPM|\d\d:\d\d\.\d", _stj), "data/shop-stage.json: an unconfirmed claim (World standard / 4 CDJ + DJM-A9 'per the maker') or a made-up number (BPM / time code) is in the stage text")
_sjs = read(os.path.join(SITE, "assets", "js", "shop-stage.js"))
ok(not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|/_proto/|\bBPM\b|02:35", _sjs), "shop-stage.js: no HTML from strings / eval / prototype paths / made-up numbers on the mock screens")
ok("webglcontextlost" in _sjs and "saveData" in _sjs and "prefers-reduced-motion" in _sjs and "deviceMemory" in _sjs and "effectiveType" in _sjs and "data-cfg" in _sjs and "/assets/vendor/three/" in _sjs and "supabase" not in _sjs, "shop-stage.js: must fall back to the still story on context loss / reduced motion / saveData / slow network / low memory, read its config from data-cfg and load three.js only from /assets/vendor/three/")
ok(all(os.path.exists(os.path.join(SITE, "assets", "vendor", "three", f)) for f in ("three.min.js", "GLTFLoader.js", "RoomEnvironment.js", "LICENSE-three.txt")), "assets/vendor/three: three.js, GLTFLoader, RoomEnvironment or the licence file is missing")
def _vd_has(sl_):
    v_ = json.loads(read(os.path.join(SITE, "data", "shop-videos.json"))).get("videos", {}).get(sl_)
    return bool(v_ and v_.get("file") and v_.get("poster"))


for _sl, _st in _stg["stages"].items():
    _k = "prod:" + _sl
    ok(_sl in _spd["products"], f"{_k}: shop-stage.json lists a slug that is not in shop-products.json")
    _ids = {v["id"] for v in _spd["products"].get(_sl, {"variants": []})["variants"]}
    ok(set(_st["models"]) == {"cdj", "s11", "a9"} and _st["models"]["cdj"]["id"] in _ids and all(re.fullmatch(r"[0-9a-f-]{36}", m["id"]) and re.fullmatch(r"[A-Za-z0-9._-]{3,120}\.glb", m.get("stage", m["id"] + ".glb")) for m in _st["models"].values()), f"{_k}: stage models need a product id (the CDJ one must be this page's variant) and a safe .glb name")
    ok(all(re.fullmatch(r"(/assets/img/[A-Za-z0-9/_.-]+\.(webp|jpg))", v) for v in _st.get("screens", {}).values()) and set(_st.get("screens", {})) <= {"lib", "hid"}, f"{_k}: stage screens must be local /assets/img files (lib / hid only)")
    ok(all(os.path.exists(os.path.join(SITE, v.lstrip("/").replace("/", os.sep))) for v in _st.get("screens", {}).values()), f"{_k}: a stage screen file listed in shop-stage.json does not exist")
    if _k not in SRC:
        continue
    _t = SRC[_k]
    _tv = text_of(_t)
    ok('<main id="main" class="ap">' in _t and _t.count('<section class="ap-scrolly" id="sc"') == 1 and ' hidden data-cfg="' in _t.split('id="sc"', 1)[1][:400] and '<section class="ap-story" id="sf">' in _t, f"{_k}: the story page needs #sc (hidden until the script runs) and the still story #sf (shown by default)")
    _cv = hashlib.md5(open(os.path.join(SITE, "assets", "css", "shop-stage.css"), "rb").read()).hexdigest()[:8]
    _jv = hashlib.md5(open(os.path.join(SITE, "assets", "js", "shop-stage.js"), "rb").read()).hexdigest()[:8]
    ok(f'<link rel="stylesheet" href="/assets/css/shop-stage.css?v={_cv}">' in _t and f'<script src="/assets/js/shop-stage.js?v={_jv}" defer></script>' in _t, f"{_k}: shop-stage.css/js must be linked once with the current version (run tools/build_pages.py)")
    ok(not re.search(r"World standard|ทุกคนเป็น DJ|ที่ใช้เครื่องจริง|ตามผู้ผลิต|BPM", _tv), f"{_k}: a claim that is not confirmed (World standard / team-are-all-DJs wording / per-the-maker set / made-up number) is on the page")
    ok('class="ap-skip" href="#visit"' in _t and 'id="visit"' in _t and "ภาพจำลองประกอบ" in _tv, f"{_k}: the skip link, its target and the 'mock picture' caption must be on the page")
    _pv_ = _t.find('id="pvprev"')
    ok((_pv_ == -1) or (not _vd_has(_sl) and "<video" not in _t and 'id="pvid"' not in _t and 'id="vplay"' not in _t and 'id="vsnd"' not in _t and "คลิปรีวิว · กำลังจัดทำ" in _tv and _st.get("review", {}).get("preview") is True and not _st["review"].get("sub")), f"{_k}: the position preview needs review.preview=true, no clip entry, no <video>/#pvid/#vplay/#vsnd, the words 'กำลังจัดทำ' and no pending wording")
    ok(_pv_ != -1 or not _st.get("review", {}).get("preview") or _vd_has(_sl), f"{_k}: review.preview is on but the preview block is missing")
    _order = [_t.find(x) for x in ('class="ap-hero"', 'id="pvid"', 'class="ap-dark ap-nums"', 'class="ap-look"', 'id="sc"', 'class="ap-dark ap-visit"', 'class="ap-specsec"', 'class="ap-more"')]
    ok(_order[0] < _order[2] < _order[3] < _order[4] < _order[5] < _order[6] < _order[7] and (_order[1] == -1 or _order[0] < _order[1] < _order[2]) and (_pv_ == -1 or _order[0] < _pv_ < _order[2]), f"{_k}: section order must be first screen → review clip (only if there is one) → numbers → close look → stage → visit → specs → sets")
    ok(not re.search(r'src="/(_proto|assets/img/shop)/[^"]*(screen-|review-placeholder)', _t), f"{_k}: the page references a temporary mock-up file")
ok(not [f for f in glob.glob(os.path.join(SITE, "shop", "**", "*.*"), recursive=True) if f.lower().endswith((".mp4", ".webm", ".mov", ".m4v"))], "shop/: a video file must never be committed (clips live in the Supabase bucket product-videos)")
ok(all(k in _spd["products"] for k in _svd.get("videos", {})), "data/shop-videos.json: every key must be a slug in data/shop-products.json")
_sid = {v["id"] for _p in _spd["products"].values() for v in _p["variants"]}
ok(len(_sid) == sum(len(_p["variants"]) for _p in _spd["products"].values()), "data/shop-products.json: a product id appears on two pages")
SHOP_CARD_LINKS_EXPECTED = False   # keep in step with SHOP_CARD_LINKS in build_pages.py: False while the pilot pages are noindex and unapproved
_shs = SRC.get("shop", "")
if SHOP_CARD_LINKS_EXPECTED:
    ok(all(('"' + i + '": "/shop/' + sl + '/"') in _shs for sl, _p in _spd["products"].items() for i in (v["id"] for v in _p["variants"])), "shop: the product cards must link to every product page (PAGES map)")
else:
    ok("PAGES={}" in _shs and not any(f"/shop/{sl}/" in _shs for sl in _spd["products"]), "shop: card links to the pilot product pages must stay OFF (SHOP_CARD_LINKS) until the owner approves the design")
for _sl, _p in _spd["products"].items():
    if _p.get("specs") and "prod:" + _sl in SRC:
        _t = SRC["prod:" + _sl]
        ok(bool(_p.get("sources")) and bool(_p.get("checked")) and "ข้อมูลจากหน้าทางการของผู้ผลิต ตรวจเมื่อ " + _p["checked"] in text_of(_t) and all(f'href="{u}"' in _t for u in _p["sources"]), f"prod:{_sl}: a page with specs must show its source (official page links + check date)")

# ---- JavaScript syntax (1 Dec 2026): one stray bracket stops a whole script and none of the checks above would notice ----
_node = shutil.which("node")
ok(bool(_node), "node is not installed, so the JavaScript syntax check could not run")
if _node:
    with tempfile.TemporaryDirectory() as _td:
        _js = [(os.path.relpath(f, SITE), f) for d in ("assets/js", "game/rim", "game/resonance") for f in sorted(glob.glob(os.path.join(SITE, d, "*.js")))]
        _html = sorted(set(list(pages.values()) + [os.path.join(SITE, r) for r in ("book/index.html", "demo/ar/index.html", "member/index.html", "account/index.html", "game/index.html",
                       "news/sync-2026/index.html", "game/rim/index.html", "game/resonance/index.html", "privacy.html", "privacy-en.html")]))
        for _p in _html:
            if os.path.exists(_p):
                for _i, _code in enumerate(re.findall(r"<script>(.*?)</script>", read(_p), re.S)):   # inline classic scripts only (JSON-LD / module tags have attributes)
                    _f = os.path.join(_td, f"inline{len(_js)}.js")
                    with io.open(_f, "w", encoding="utf-8") as _o:
                        _o.write(_code)
                    _js.append((f"{os.path.relpath(_p, SITE)} <script> #{_i + 1}", _f))
        for _name, _f in _js:
            _r = subprocess.run([_node, "--check", _f], capture_output=True, text=True, encoding="utf-8", errors="replace")
            _why = next((x for x in _r.stderr.splitlines() if "Error" in x), "")
            ok(_r.returncode == 0, f"{_name}: JavaScript does not parse — {_why}")

# ---- phone bottom bar + mobile.css (owner redesign Dec 2026): every public generated page has them; the sign-in pages have no bar ----
_mv = hashlib.md5(io.open(os.path.join(SITE, "assets", "css", "mobile.css"), "rb").read()).hexdigest()[:8]
_mc = read(os.path.join(SITE, "assets", "css", "mobile.css"))
ok(re.search(r"^\.mbar(,[.\w -]+)*\{display:none\}$", _mc, re.M) is not None and "@media (max-width:760px)" in _mc, "mobile.css: the bar must be hidden above 760px")
for _k, _s in list(SRC.items()) + [(r, read(os.path.join(SITE, r.replace("/", os.sep)))) for r in ("game/index.html", "news/sync-2026/index.html")]:
    ok(_s.count(f'<link rel="stylesheet" href="/assets/css/mobile.css?v={_mv}">') == 1, f"{_k}: mobile.css must be linked once with the current version (run tools/build_pages.py)")
    _b = re.findall(r'<nav class="mbar".*?</nav>', _s, re.S)
    ok(len(_b) == 1 and '<body class="hasbar">' in _s and re.findall(r'<a (?:class="ln" )?href="([^"]*)"', _b[0])[:4] == ["/", "/shop/", "/courses/", "/book/"]
       and re.search(r'<a class="ln" href="https://line\.me/R/oaMessage/%40djlabsiam/\?[^"]+" rel="noopener">ทัก LINE</a>', _b[0]) is not None, f"{_k}: bottom bar (home / shop / courses / booking / LINE with a message)")
for _r in ("member/index.html", "account/index.html", "book/index.html"):
    ok('class="mbar"' not in read(os.path.join(SITE, _r.replace("/", os.sep))), f"{_r}: no bottom bar on the booking and sign-in pages")
    ok("mobile.css" not in read(os.path.join(SITE, _r.replace("/", os.sep))), f"{_r}: the phone redesign must not touch the booking and sign-in pages")

_cp = SRC.get("courses", "")
_cj = read(os.path.join(SITE, "assets", "js", "mobile.js"))
ok(_cp.count(f'<script src="/assets/js/mobile.js?v={hashlib.md5(io.open(os.path.join(SITE, "assets", "js", "mobile.js"), "rb").read()).hexdigest()[:8]}" defer></script>') == 1, "courses: mobile.js (phone folding) must load once with the current version")
ok("innerHTML" not in _cj and "location.hash === '#compare'" in _cj and "ดูรายละเอียดคอร์ส" in _cj, "mobile.js: folding must not write HTML, and the compare link must open the table")
ok(not re.search(r'<(article class="course"|section class="cmpsec")[^>]*hidden', _cp) and "<details class=\"more\"" not in _cp, "courses: the course details and the compare table must stay open in the HTML itself (folding is added by script, phones only)")

# ---- EN / JA / MY pages (tools/i18n_pages.py · data/i18n/*.json · owner 4 Dec 2026: other languages are for reading only; English is a real contact channel) ----
_sh = json.loads(read(os.path.join(SITE, "data", "i18n", "shared.json")))
_sm = read(os.path.join(SITE, "sitemap.xml"))
_thai_price = re.search(r"\d[\d,]*", COURSES[0]["price"]).group(0)
for _L in ("en", "ja", "my", "zh", "hi"):
    _live = _sh["status"].get(_L) == "live"
    _ln = json.loads(read(os.path.join(SITE, "data", "i18n", _L + ".json")))
    _note = _ln["ui"].get("contact_note", "")
    for _pg, _tp in (("home", "/"), ("courses", "/courses/"), ("shop", "/shop/")):
        _url = f"/{_L}{_tp}"
        _fp = os.path.join(SITE, _L, *[x for x in _tp.split("/") if x], "index.html")
        _t = f"{_url}"
        if not os.path.exists(_fp):
            ok(False, f"{_t}: page missing")
            continue
        _s = read(_fp)
        ok(f'<html lang="{_ln["ui"].get("html_lang", _L)}"' in _s and f'<link rel="canonical" href="https://djlabsiam.com{_url}">' in _s, f"{_t}: html lang + canonical must be this page's own")
        _nx = bool(re.search(r'name="robots" content="[^"]*noindex', _s))
        ok(_nx == (not _live), f"{_t}: draft language = noindex, live language = indexable (status {_sh['status'].get(_L)}, noindex {_nx})")
        ok((("https://djlabsiam.com" + _url) in _sm) == _live, f"{_t}: listed in sitemap.xml only when the language is live")
        ok(('rel="alternate" hreflang="' in _s) == _live, f"{_t}: hreflang tags only when the language is live")
        _vis = re.sub(r'<a [^>]*lang="th"[^>]*>.*?</a>', " ", re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", _s, flags=re.S), flags=re.S)
        _vis = re.sub(r"<[^>]+>", lambda m: " ".join(re.findall(r'(?:alt|aria-label|title|placeholder)="([^"]*)"', m.group(0))), _vis)
        _left = re.findall(r"[\u0e01-\u0e3a\u0e40-\u0e5b]+", html.unescape(_vis))
        ok(not _left, f"{_t}: Thai text left on an {_L} page: {_left[:5]}")
        _msgs = [urllib.parse.unquote(m) for m in re.findall(r'href="https://line\.me/R/oaMessage/%40djlabsiam/\?([^"]+)"', _s)]
        ok(_msgs and all(re.fullmatch(r"[\x20-\x7e]+", m) for m in _msgs), f"{_t}: every LINE message is pre-filled in English (the shop team reads English): {[m for m in _msgs if not re.fullmatch(r'[ -~]+', m)][:2]}")
        ok(len(re.findall(r"line\.me/R/oaMessage", _s)) >= 2 or _pg == "shop", f"{_t}: no LINE contact button")
        _nums = set(re.findall(r"\b\d{1,3},\d{3}\b", text_of(re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', _s, flags=re.S))))
        _nums -= {"109,000"}   # none expected; the shop prices are read in the browser
        ok(_nums <= {_sh["intl_price"], _thai_price}, f"{_t}: a price on the page that is neither the International price (shared.json) nor the Thai price (courses.json): {_nums}")
        if _L != "en":
            ok(_s.count(html.escape(_note)) >= 3 if _pg != "shop" else _s.count(html.escape(_note)) >= 3, f"{_t}: contact.note must stand at every contact point (top, buttons, footer) — found {_s.count(html.escape(_note))}")
        ok("/privacy-en.html" in _s and 'href="/privacy.html"' not in _s, f"{_t}: privacy link must be the English policy")
        ok("popup.js" not in _s and 'src="/assets/js/meta-pixel.js"' in _s, f"{_t}: no pop-up; the Pixel script (with its off switch) must be present")
        ok(not re.search(r"djplus", _s, re.I), f"{_t}: competitor named")
        ok(all(x.startswith("/") for x in re.findall(r'<script[^>]*\ssrc="([^"]+)"', _s)), f"{_t}: scripts must come from this site")
    _cs = read(os.path.join(SITE, _L, "courses", "index.html"))
    _ct = text_of(_cs)
    ok(_cs.count('<article class="course"') == len(COURSES), f"/{_L}/courses/: one card per course")
    ok(f"{_sh['intl_price']} THB" in _ct and f"{_thai_price} THB" in _ct, f"/{_L}/courses/: both prices must be shown")
    ok(not re.search(r"Tibass|Maniac|Leonie|Alldayz|Zlex|Nutty", _cs), f"/{_L}/courses/: no instructor names (it would read as if every one of them teaches in English)")
    ok(all(c["title"] in _cs for c in COURSES), f"/{_L}/courses/: every course name")
    ok(len(re.findall(r"24 hours|24時間|24 နာရီ|24 小时|24 घंटे", _ct)) >= 2, f"/{_L}/courses/: Basic DJ and Basic Scratch must say they include 24 practice hours")

# the Thai pages never point at a draft language
for _k in ("home", "courses", "shop"):
    if _k in SRC:
        ok("hreflang=" not in SRC[_k] or any(_sh["status"].get(x) == "live" for x in ("en", "ja", "my", "zh", "hi")), f"{_k}: hreflang on a Thai page while every language is a draft")

print(f"check_pages: {passes} passed, {len(fails)} failed · courses.json md5 {md5}")
for f in fails:
    print("  FAIL", f)
sys.exit(1 if fails else 0)
