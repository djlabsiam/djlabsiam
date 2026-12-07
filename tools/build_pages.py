#!/usr/bin/env python3
"""Builds the static pages  /courses/  ·  /teachers/<name>/ (x6)  ·  /content/  from the shop's single source of truth.

  courses.json   bots/bot/shared/courses.json   (courses, prices, hours, audience, prerequisite, tracks, teachers)   <- NEVER retyped here
  data/teacher-profiles.json   per-teacher bio / video (empty = that section is not shown at all)
  data/faq.json                FAQ (numbers are {placeholders} filled from courses.json) - the visible FAQ and the JSON-LD both come from it
  data/programs.json           regular programmes of /content/

Each generated file carries the md5 of the courses.json it was built from; tools/check_pages.py compares that with the current file before every push.
Standard library only.  Usage (from anywhere):  python tools/build_pages.py [--courses PATH] [--profiles PATH] [--out DIR]
"""
import argparse, datetime, hashlib, html, io, json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdj_demo, siam_skyline
import shop_snapshot as SS

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
ORIGIN = "https://djlabsiam.com"
LINE_ADD = "https://line.me/ti/p/@djlabsiam"
LINE_MSG = "https://line.me/R/oaMessage/%40djlabsiam/?"   # the message goes straight after "?" (not "?text=")
E = html.escape


def die(msg):
    sys.exit("build_pages: " + msg)


ap = argparse.ArgumentParser()
ap.add_argument("--courses", default=os.path.join(os.path.dirname(SITE), "bots", "bot", "shared", "courses.json"))
ap.add_argument("--profiles", default=os.path.join(SITE, "data", "teacher-profiles.json"))
ap.add_argument("--faq", default=os.path.join(SITE, "data", "faq.json"))
ap.add_argument("--programs", default=os.path.join(SITE, "data", "programs.json"))
ap.add_argument("--course-images", default=os.path.join(SITE, "data", "course-images.json"))
ap.add_argument("--out", default=SITE)
ap.add_argument("--home", default="/next/", help="where the home page is written: /next/ = draft (noindex) · / = live home")
ap.add_argument("--home-faq", default=os.path.join(SITE, "data", "faq-home.json"))
ap.add_argument("--shop-products", default=os.path.join(SITE, "data", "shop-products.json"), help="content of the /shop/<slug>/ product pages")
ap.add_argument("--shop-videos", default=os.path.join(SITE, "data", "shop-videos.json"))
ap.add_argument("--shop-stage", default=os.path.join(SITE, "data", "shop-stage.json"), help="products shown as the scroll-story page (3D stage) — tests may pass a fixture with temporary screens")
ap.add_argument("--shop", default="/next/shop/", help="where the shop page is written: /next/shop/ = draft (noindex) · /shop/ = live")
ap.add_argument("--only-shop", action="store_true", help="daily mode: refresh ONLY the price snapshot (HTML price rows + JSON-LD Offer) of the existing /shop/<slug>/ pages; needs no courses.json / design files")
ap.add_argument("--snapshot", default=None, help="read the prices from this JSON file (a web_products answer) instead of the database — for tests")
ap.add_argument("--today", default=None, help="YYYY-MM-DD used for priceValidUntil (tests)")
A = ap.parse_args()
if A.only_shop:
    SS.refresh(A.shop, A.out, A.snapshot, A.today)
    sys.exit(0)


def load(p):
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


RAW = io.open(A.courses, "rb").read()
MD5 = hashlib.md5(RAW).hexdigest()
D = json.loads(RAW.decode("utf-8"))
COURSES = D["items"]
TEACHERS = D["instructors"]["items"]
PROFILES = load(A.profiles)
FAQ = load(A.faq)["items"]
_PROG = load(A.programs)
PROGRAMS = _PROG["items"]
LISTEN = _PROG["listen"]
CIMG = load(A.course_images) if os.path.exists(A.course_images) else {}   # per-course picture: {file, w, h, alt} or null = no picture, no empty space


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def short(title):
    return title.replace(" Class", "")


def cid(title):
    return slug(short(title))


# ───────── consistency of the inputs (stop instead of publishing something half-true) ─────────
names = [t["name"] for t in TEACHERS]
pk = [k for k in PROFILES if not k.startswith("_")]
if sorted(pk) != sorted(names):
    die(f"teacher-profiles.json keys {sorted(pk)} != teachers in courses.json {sorted(names)}")
for c in COURSES:
    for t in c["instructors"]:
        if t not in names:
            die(f"{c['title']} lists instructor {t!r} who is not in instructors.items")
    for k in ("title", "price", "hours", "audience", "bullets", "instructors"):
        if k not in c:
            die(f"{c['title']} has no {k!r}")
for t, im in CIMG.items():
    if t.startswith("_") or not im:
        continue
    if t not in [c["title"] for c in COURSES]:
        die(f"course-images.json: {t!r} is not a course in courses.json")
    if not all(im.get(k) for k in ("base", "widths", "w", "h", "alt")):
        die(f"course-images.json: {t!r} needs base, widths, w, h and alt")
    for w in im["widths"]:
        if not os.path.exists(os.path.join(SITE, "assets", "img", f"{im['base']}-{w}.webp")):
            die(f"course-images.json: assets/img/{im['base']}-{w}.webp does not exist")
for n, p in PROFILES.items():
    if n.startswith("_"):
        continue
    if bool(p.get("video_id")) != bool(p.get("poster")):
        die(f"{n}: video_id and poster must be given together")
    if p.get("video_id") and not re.fullmatch(r"[A-Za-z0-9_-]{11}", p["video_id"]):
        die(f"{n}: video_id is not an 11-character YouTube id")
    if p.get("poster") and not os.path.exists(os.path.join(SITE, "assets", "img", p["poster"])):
        die(f"{n}: poster assets/img/{p['poster']} does not exist")


# ───────── facts derived from the JSON text ─────────
def facts(c):
    h = c["hours"]
    m = re.search(r"เรียน\s*(\d+)\s*ชม", h)
    s = re.search(r"(\d+)\s*ครั้ง\s*\((\d+)\s*ชม", h)
    if not (m and s):
        die(f"cannot read hours of {c['title']}: {h!r}")
    pr = re.search(r"ห้องซ้อมและอุปกรณ์\s*(\d+)\s*ชม", h)
    equip_b = next((b for b in c["bullets"] if b.startswith("เลือกอุปกรณ์ได้:") or b.startswith("เลือกเรียนได้") or b.startswith("Turntable only")), "")
    if equip_b.startswith("Turntable only"):
        equip = equip_b.split("—", 1)[0].strip().replace(" only", " เท่านั้น")
    else:
        equip = equip_b.split(":", 1)[1].strip() if ":" in equip_b else ""
    content = next((b for b in c["bullets"] if b.startswith("เนื้อหา:")), "")
    if not content and equip_b.startswith("Turntable only") and "—" in equip_b:
        content = equip_b.split("—", 1)[1].strip()
    life = next((b for b in c["bullets"] if "อายุคอร์ส" in b), "")
    return dict(learn=int(m.group(1)), sessions=int(s.group(1)), per=int(s.group(2)), practice=int(pr.group(1)) if pr else 0,
                price=c["price"], equip=equip, content=content.replace("เนื้อหา:", "").strip(), life=life,
                weekly=any("เรียนอย่างน้อยสัปดาห์ละครั้ง" in b for b in c["bullets"]))


F = {c["title"]: facts(c) for c in COURSES}
teaches = {t["name"]: [c["title"] for c in COURSES if t["name"] in c["instructors"]] for t in TEACHERS}
SHARED_ALL = all(len({str(F[t][k]) for t in F}) == 1 for k in ("learn", "sessions", "per", "price"))
F0 = F[COURSES[0]["title"]]
PRACTICE_COURSES = [c["title"] for c in COURSES if F[c["title"]]["practice"]]
if len({(F[t]["learn"], F[t]["practice"]) for t in PRACTICE_COURSES}) > 1:
    die("the price FAQ states one practice-room figure, but the courses with practice time differ in courses.json")
FP = F[PRACTICE_COURSES[0]] if PRACTICE_COURSES else None
needle = ""
for c in COURSES:
    m = re.search(r"\(([^)]*ปลายเข็ม[^)]*)\)", F[c["title"]]["equip"])
    if m:
        needle = m.group(1)
        break


def faq_text(a):
    life_m = re.search(r"\d+\s*เดือน", F0["life"])
    if not life_m or len({f["life"] for f in F.values()}) != 1:
        die("the payment FAQ states one course life (e.g. '3 เดือน') for all courses, but courses.json has none or differing ones")
    vals = dict(
        course_names=", ".join(short(c["title"]) for c in COURSES), price=F0["price"], learn=F0["learn"], sessions=F0["sessions"], per=F0["per"],
        practice_course=" และ ".join(PRACTICE_COURSES), practice=FP["practice"] if FP else 0, total=(FP["learn"] + FP["practice"]) if FP else 0,
        needle_note=needle, life=F0["life"], life_months=life_m.group(0), teacher_count=len(TEACHERS),
        weekly_courses=" และ ".join(short(c["title"]) for c in COURSES if F[c["title"]]["weekly"]),
        equip_sentence=" · ".join(f"{short(c['title'])}: {F[c['title']]['equip']}" for c in COURSES if F[c["title"]]["equip"]))
    try:
        return a.format_map(vals)
    except KeyError as e:
        die(f"faq.json uses an unknown placeholder {e}")


FAQ_RENDERED = [(it["q"], faq_text(it["a"])) for it in FAQ]


# ───────── small helpers ─────────
def line_url(text):
    return LINE_MSG + urllib.parse.quote(text, safe="")


def line_btn(text, label, cls="pri"):
    return f'<a class="btn {cls}" href="{line_url(text)}" rel="noopener"><span class="dot"></span>{E(label)}</a>'


ICON = {
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "play": '<path d="M8 5.5v13l11-6.5z" fill="currentColor" stroke="none"/>',
    "vol": '<path d="M4 9.5v5h3.5L13 19V5L7.5 9.5z" fill="currentColor"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
    "mute": '<path d="M4 9.5v5h3.5L13 19V5L7.5 9.5z" fill="currentColor"/><path d="M17 9.5l4 5M21 9.5l-4 5"/>',
    "ext": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "phone": '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a1 1 0 0 1-1 1A16 16 0 0 1 4 5a1 1 0 0 1 1-1z"/>',
    "alert": '<circle cx="12" cy="12" r="8.5"/><path d="M12 8v5M12 16.2v.1"/>',
}


def ic(n, s=20):
    return (f'<svg class="ico" width="{s}" height="{s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON[n]}</svg>')


def photo(name, w, size_attr, cls=""):
    s = slug(name)
    return (f'<img{(" class=" + chr(34) + cls + chr(34)) if cls else ""} src="/assets/img/teacher-{s}-cut-640.webp" '
            f'srcset="/assets/img/teacher-{s}-cut-320.webp 320w, /assets/img/teacher-{s}-cut-640.webp 640w" sizes="{size_attr}" '
            f'width="640" height="800" alt="" loading="lazy" decoding="async">')


# ───────── page shell ─────────
def fonts_css():
    book = io.open(os.path.join(SITE, "book", "index.html"), encoding="utf-8").read()
    faces = re.findall(r"@font-face\{[^}]*\}", book)
    if len(faces) != 10:
        die(f"expected 10 @font-face rules in book/index.html, found {len(faces)}")
    return "\n".join(f.replace("url(fonts/", "url(/book/fonts/") for f in faces)


TOKENS = io.open(os.path.join(SITE, "design-system", "build", "tokens.inline.css"), encoding="utf-8").read()
FONTS = fonts_css()

CSS = r"""
:root{color-scheme:light;scrollbar-color:#bbb #fff;--lab-tint:#FBE9EA;--lab-paper:#F5F4F0;--lab-line:#E2DFD6}
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;scroll-padding-top:90px}
body{margin:0;background-color:#fff;color:var(--text-primary);font:400 16px/1.7 var(--font-family-body);-webkit-font-smoothing:antialiased;overflow-x:clip;
  background-image:linear-gradient(rgba(15,15,15,.085) 1px,transparent 1px),linear-gradient(90deg,rgba(15,15,15,.085) 1px,transparent 1px),linear-gradient(rgba(15,15,15,.04) 1px,transparent 1px),linear-gradient(90deg,rgba(15,15,15,.04) 1px,transparent 1px);
  background-size:140px 140px,140px 140px,28px 28px,28px 28px;background-position:-1px -1px}
h1,h2,h3,h4{font-family:var(--font-family-display);font-weight:800;margin:0;letter-spacing:0;text-wrap:balance}
h1{font-size:34px;line-height:1.3}
h2{font-size:26px;line-height:1.3}
h3{font-size:18px;line-height:1.4;font-weight:700}
p{margin:0}
a{color:inherit}
img{display:block;max-width:100%;height:auto}
::selection{background:var(--brand-base);color:#fff}
:focus-visible{outline:3px solid var(--brand-base);outline-offset:3px;border-radius:4px}
.skip{position:absolute;left:12px;top:-80px;z-index:60;background:#0F0F0F;color:#fff;padding:12px 16px;font:700 16px/1.25 var(--font-family-display);border-radius:var(--radius-sm)}
.skip:focus{top:12px}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.ico{flex:0 0 auto}
.dot{width:10px;height:10px;border-radius:50%;background:#06C755;flex:0 0 auto;box-shadow:0 0 0 2px rgba(255,255,255,.9)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:10px;min-height:48px;padding:6px 24px;font:700 16px/1.3 var(--font-family-display);text-align:center;text-decoration:none;border:1px solid transparent;border-radius:var(--radius-pill);cursor:pointer;background:none;color:inherit;transition:transform .25s cubic-bezier(.16,1,.3,1),background .2s,box-shadow .25s}
.btn:hover{transform:translateY(-2px)}
.btn:active{transform:translateY(1px)}
.btn.pri{background:var(--brand-base);color:var(--brand-on);box-shadow:0 2px 0 var(--brand-press),0 10px 18px rgba(15,15,15,.14)}
.btn.pri:hover{background:var(--brand-hover)}
.btn.sec{border-color:var(--text-primary);color:var(--text-primary);background:#fff}
.btn.sec:hover{background:var(--text-primary);color:#fff}
.btn.sm{min-height:44px;padding:4px 18px;font-size:15px}
.chip{display:inline-flex;align-items:center;min-height:28px;padding:0 12px;font:700 14px/1.25 var(--font-family-display);border:1px solid var(--lab-line);border-radius:var(--radius-pill);background:#fff}
.chip.rec{background:var(--lab-tint);color:#981C21;border-color:var(--lab-tint)}
/* black strip + header */
.topbar{background:#0F0F0F;color:#E8E6DF;font-size:13.5px;line-height:1.5}
.topbar>div{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 24px;padding:7px 24px}
.topbar b{color:#fff;font-weight:600}
.topbar span+span{color:#BDBAB1}
.top{position:sticky;top:0;z-index:40;display:flex;align-items:center;gap:12px;padding:10px 24px;min-height:68px;background:rgba(255,255,255,.94);backdrop-filter:blur(10px);border-bottom:1px solid var(--lab-line)}
.logo{display:inline-flex;align-items:center;min-height:44px}
.logo img{width:126px;height:42px}
.tnav{display:none}
.top>.btn{margin-left:auto;white-space:nowrap}.top>.btn.sm{padding:4px 16px}
.top>.btn+.btn{margin-left:0}
.btn.mem{background:#0F0F0F;border-color:#0F0F0F;color:#fff;gap:6px}
.btn.mem:hover{background:#333;border-color:#333}
.btn.mem.on{background:#fff;color:#0F0F0F}
.btn.mem svg{width:18px;height:18px;flex:none}
.btn.mem .mn{display:block;max-width:11em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media (max-width:959px){.top{gap:8px;padding:10px 12px}.logo img{width:96px;height:32px}.top>.btn.sm{padding:4px 12px;font-size:14px}.top .lw{display:none}.mnav>summary{padding:0 14px}.btn.mem .mn{max-width:5.6em}}
.xf{position:absolute;left:0;right:0;bottom:-1px;height:3px;background:transparent;pointer-events:none}
.xf i{position:absolute;top:-6px;left:0;width:22px;height:15px;margin-left:-11px;border-radius:3px;background:var(--brand-base);box-shadow:0 2px 0 var(--brand-press),0 4px 8px rgba(0,0,0,.2)}
.xf i::after{content:"";position:absolute;left:50%;top:3px;bottom:3px;width:2px;margin-left:-1px;background:#fff;opacity:.85}
.mnav>summary{list-style:none;display:inline-flex;align-items:center;min-height:44px;padding:0 18px;border:1.5px solid var(--lab-line);border-radius:var(--radius-pill);background:#fff;font:700 15px/1 var(--font-family-display);cursor:pointer}
.mnav>summary::-webkit-details-marker{display:none}
.mnav nav{position:absolute;left:0;right:0;top:100%;z-index:10;display:grid;padding:4px 24px 14px;background:#fff;border-bottom:1px solid var(--lab-line);box-shadow:0 18px 30px rgba(15,15,15,.12)}
.mnav nav a{display:flex;align-items:center;min-height:52px;text-decoration:none;font:700 18px/1.3 var(--font-family-display);border-bottom:1px solid var(--lab-line)}
.mnav nav a:last-child{border-bottom:0}
/* footer: black */
.foot{margin-top:24px;background:#0F0F0F;color:#CFCCC3;font-size:15px}
.foot-in{padding:36px 24px 40px;max-width:1360px;margin:0 auto}
.foot-cta{display:flex;flex-wrap:wrap;gap:14px 24px;align-items:center;justify-content:space-between;color:#fff;padding-bottom:6px}
.foot-cta b{font:800 24px/1.4 var(--font-family-display)}
.rackband{padding-top:28px;overflow:hidden}
.rack{display:block;width:100%;height:auto;max-height:200px}
.rack *{stroke:#F4F2EC;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round;fill:#0F0F0F}
.rack path{fill:none}
.rack .rk-g{fill:none}
.rack .rk-r{stroke:#DD464C}
.rack .rk-rf{fill:#DD464C;stroke:#DD464C}
.rack text{stroke:none;fill:#F4F2EC;font:700 15px Arial,Helvetica,sans-serif;letter-spacing:.06em}
.rack text.rk-s{font-size:10px;letter-spacing:.14em}
.rack text.rk-m{font-size:17px;letter-spacing:.1em}
.rack text.rk-t{fill:#fff;font-size:12px}
.foot-cols{display:grid;gap:20px;padding-top:24px}
.foot b{font:800 18px/1.4 var(--font-family-display);color:#fff}
.foot a{display:inline-flex;align-items:center;min-height:44px;color:#fff}
.credit{margin-top:20px;font-size:13px;line-height:1.6;color:#9A978E;max-width:90ch}
/* rhythm */
.pgm{padding:0 24px;position:relative}
.pgm>section{padding:56px 0 0}
.pgm>section:last-child{padding-bottom:64px}
.hero{padding-top:44px!important;position:relative}
.hero>*:not(.gear){position:relative;z-index:2}
.hero h1{max-width:18ch}
.hero h1 .lab{display:inline-block;background:var(--brand-base);color:#fff;padding:0 .14em;border-radius:.16em;transform:rotate(-2.5deg);margin:0 .04em;white-space:nowrap}
.lede{margin-top:16px;max-width:56ch;color:var(--text-secondary);font-size:17px}
.cta{display:flex;flex-wrap:wrap;gap:12px;margin-top:28px}
.cta .btn{width:100%}
.shared{margin-top:28px;padding-top:18px;border-top:1px solid var(--lab-line);color:var(--text-secondary);max-width:70ch}
.shared b{color:var(--text-primary)}
/* gear decor + motion */
.gear{position:absolute;z-index:1;pointer-events:none;will-change:transform;transform:translate3d(var(--mx,0px),calc(var(--sy,0px) + var(--my,0px)),0) rotate(var(--sr,0deg))}
.gear img{width:100%;height:auto;display:block;filter:drop-shadow(0 26px 22px rgba(15,15,15,.26)) drop-shadow(0 2px 0 rgba(15,15,15,.14));animation:gfloat 6s ease-in-out infinite;animation-delay:var(--fd,0s)}
@keyframes gfloat{0%,100%{translate:0 0;rotate:var(--r0,0deg)}50%{translate:0 -12px;rotate:calc(var(--r0,0deg) + 1.2deg)}}
.gear[data-drop] img{opacity:0;scale:.9;translate:0 -40px;animation:none}
.gear[data-drop].in img{opacity:1;scale:1;translate:0 0;transition:opacity .5s ease,scale .9s cubic-bezier(.34,1.56,.64,1),translate .9s cubic-bezier(.34,1.56,.64,1);animation:gfloat 6s ease-in-out 1s infinite}
.g-hero{display:none}
/* chooser */
.choose h2{font-size:22px}
.choose ul{list-style:none;margin:16px 0 0;padding:0;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);overflow:hidden}
.choose li{display:grid;padding:12px 18px 6px;border-bottom:1px solid var(--lab-line)}
.choose li:last-child{border-bottom:0}
.choose li span{color:var(--text-secondary)}
.choose li a{display:inline-flex;align-items:center;gap:8px;min-height:44px;font:700 17px/1.25 var(--font-family-display);text-decoration:none}
.choose li a:hover{color:var(--brand-base)}
/* course rows = cards */
.courses{padding-top:24px!important;display:grid;gap:24px}
.course{display:grid;gap:22px;padding:24px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-lg);box-shadow:0 18px 36px rgba(15,15,15,.06)}
.course h2{font-size:30px;line-height:1.25;display:inline}
.course .chip{margin-left:12px;vertical-align:middle}
.fit{margin-top:12px;color:var(--text-primary);font-size:17px}
.c-t{margin:0 0 14px}
.cimg{margin:0 0 20px}
.cimg img{width:100%;height:auto;border-radius:var(--radius-md)}
.spec{display:grid;grid-template-columns:1fr 1fr;margin-top:20px;border:1px solid var(--lab-line);border-radius:var(--radius-md);background:var(--lab-paper);overflow:hidden}
.spec>div{padding:12px 16px;display:flex;flex-direction:column;gap:2px}
.spec .s1{order:1;border-right:1px solid var(--lab-line)}
.spec .s3{order:2}
.spec .s2{order:3;grid-column:1/-1;border-top:1px solid var(--lab-line)}
.spec .k{font-size:14px;color:var(--text-muted)}
.spec b{font:700 18px/1.4 var(--font-family-display)}
.spec .price{font-size:24px;line-height:1.3;font-weight:800;white-space:nowrap}
.plus{margin-top:12px;font-size:15px;color:var(--text-secondary)}
.plus b{color:var(--text-primary)}
.pre{margin:0 0 20px;padding:14px 16px;border:1px solid var(--lab-line);border-radius:var(--radius-md);background:var(--lab-tint)}
.pre b{display:block;font:700 15px/1.4 var(--font-family-display);margin-bottom:4px}
.bl,.tracks{margin:12px 0 0;padding:0;list-style:none;display:grid;gap:10px}
.bl li,.tracks li{padding-left:20px;position:relative;color:var(--text-secondary)}
.bl li::before,.tracks li::before{content:"";position:absolute;left:0;top:.7em;width:8px;height:8px;border-radius:50%;background:var(--brand-base)}
.tracks{margin-bottom:18px}
.tracks b{color:var(--text-primary);font-family:var(--font-family-display);font-weight:700}
.tpick{margin:6px 0 14px;color:var(--text-secondary)}
.own{margin:22px 0 0;font:700 15px/1.4 var(--font-family-display);color:var(--text-secondary)}
.faces{display:grid;grid-template-columns:repeat(2,1fr);gap:10px 12px;margin:14px 0 0}
.face{display:flex;align-items:center;gap:10px;min-height:52px;text-decoration:none;font:600 15px/1.25 var(--font-family-display)}
.face:hover span:last-child{text-decoration:underline;text-underline-offset:3px}
.av{display:block;width:52px;height:52px;overflow:hidden;background:var(--lab-tint);border-radius:50%;flex:0 0 auto}
.av img{width:52px;height:52px;object-fit:cover;object-position:50% 8%}
.c-c .btn{width:100%}
.c-c .btn+.btn{margin-top:10px}.stick .tpick{margin:18px 0 10px}
.buy{margin-top:16px}.buy .btn{text-wrap:balance}
/* compare */
.cmpsec h2,.team h2,.faq h2,.endcta h2{font-size:26px}
.same{margin-top:14px;color:var(--text-secondary);max-width:70ch}
.same b{color:var(--text-primary)}
.tbl-wrap{margin-top:20px}
.cmp{width:100%;border-collapse:collapse;font-size:15px;line-height:1.6;display:block}
.cmp tbody,.cmp tr{display:block}
.cmp thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.cmp tr{padding:20px 0;border-top:1px solid var(--lab-line)}
.cmp th,.cmp td{padding:0;text-align:left;vertical-align:top}
.cmp tbody th{display:block;padding-bottom:10px;font:700 18px/1.6 var(--font-family-display);color:var(--text-primary)}
.cmp td{display:grid;grid-template-columns:112px 1fr;gap:12px;padding:6px 0;color:var(--text-secondary)}
.cmp td::before{content:attr(data-label);font:700 14px/1.7 var(--font-family-display);color:var(--text-muted)}
/* team */
.lede2{margin-top:10px;color:var(--text-secondary);max-width:70ch}
.tiles{display:grid;grid-template-columns:repeat(2,1fr);gap:16px 12px;margin-top:24px}
.tile{display:flex;flex-direction:column;gap:8px;text-decoration:none;padding:8px 8px 10px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);transition:transform .35s cubic-bezier(.16,1,.3,1),box-shadow .3s}
.tile:hover{transform:translateY(-4px) rotate(-1deg);box-shadow:0 16px 28px rgba(15,15,15,.12)}
.tile .tp{display:block;aspect-ratio:4/5;overflow:hidden;background:var(--lab-tint);border-radius:var(--radius-sm)}
.tile .tp img{width:100%;height:100%;object-fit:cover}
.tp img,.pph img{filter:drop-shadow(0 10px 10px rgba(15,15,15,.22))}
.tile b{font:700 18px/1.3 var(--font-family-display);padding:0 4px}
.tile .tc{font-size:14px;line-height:1.5;color:var(--text-secondary);padding:0 4px}
.team .tiles{margin-top:64px}
.tile:not(.sm){overflow:visible}
.tile:not(.sm) .tp{position:relative;overflow:visible}
.tile:not(.sm) .tp img{transform:scale(1.16);transform-origin:50% 100%;transition:transform .35s cubic-bezier(.16,1,.3,1)}
.tile:not(.sm):hover .tp img{transform:scale(1.2)}
.tile.sm .tp{aspect-ratio:1/1}
.tile.sm .tp img{object-position:50% 10%}
/* faq */
.qs{margin-top:20px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);padding:0 20px}
.q{border-bottom:1px solid var(--lab-line)}
.q:last-child{border-bottom:0}
.q summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:16px;min-height:56px;padding:10px 0;font:700 17px/1.45 var(--font-family-display)}
.q summary::-webkit-details-marker{display:none}
.q summary::after{content:"";flex:0 0 auto;width:10px;height:10px;border-right:2px solid var(--brand-base);border-bottom:2px solid var(--brand-base);transform:rotate(45deg);margin-right:6px;transition:transform var(--motion-duration-fast) var(--motion-easing-base)}
.q[open] summary::after{transform:rotate(-135deg)}
.q p{padding:0 0 18px;color:var(--text-secondary);max-width:72ch}
.endcta{margin:0 -24px;padding:48px 24px!important;background:var(--lab-tint)}
.endcta .cta{margin-top:20px}
/* profile */
.crumb{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;padding-top:20px!important;font-size:15px;color:var(--text-muted)}
.crumb a{display:inline-flex;align-items:center;justify-content:center;min-height:44px;min-width:44px;color:var(--text-secondary)}
.pg2{display:grid;gap:28px;padding-top:8px}
.pph{margin:0;background:var(--lab-tint);aspect-ratio:4/5;overflow:hidden;align-self:start;border-radius:var(--radius-lg)}
.pph img{width:100%;height:100%;object-fit:cover}
.pbody{display:grid;gap:36px;align-content:start}
.pname{display:grid;gap:4px}
.pbody h1{font-size:40px}
.role{color:var(--text-secondary);font-size:17px}
.pbody section{display:grid;gap:12px}
.pbody h2{font-size:22px}
.cchips{display:grid;gap:14px;margin:0;padding:0;list-style:none}.cchips li{display:grid;gap:4px;justify-items:start}.cchips span{color:var(--text-secondary);font-size:15px}.cchips b{color:var(--text-primary)}
.cchip{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0 18px;border:1.5px solid var(--text-primary);border-radius:var(--radius-pill);background:#fff;text-decoration:none;font:700 16px/1.25 var(--font-family-display)}
.cchip:hover{background:var(--text-primary);color:#fff}
.one{color:var(--text-secondary)}
.bio{color:var(--text-secondary);max-width:62ch}
.stick{display:grid;gap:0;justify-items:start}
.stick .btn,.buy .btn{width:100%}
.others h2{font-size:26px}
/* video: click-to-load (stays dark) */
.fc{display:grid;gap:8px}
.fc-box{position:relative;aspect-ratio:16/9;background:var(--surface-sunken);overflow:hidden;border:1px solid var(--lab-line);border-radius:var(--radius-md)}
.fc-box>img,.fc-box>iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
.fc-box>img{object-fit:cover}
.fc-btn{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;width:100%;border:0;background:linear-gradient(0deg,rgba(0,0,0,.55),rgba(0,0,0,.05) 60%);color:#fff;cursor:pointer}
.fc-btn svg{width:56px;height:56px;padding:14px;background:var(--brand-base);color:#fff;border-radius:50%}
.fc-btn:hover svg{background:var(--brand-hover)}
.fc-msg{position:absolute;inset:0;display:none;place-content:center;justify-items:center;gap:12px;padding:16px;text-align:center;background:rgba(0,0,0,.82);color:#E8E6DF;font-size:15px}
.fc-msg .btn.sec{background:transparent;border-color:#fff;color:#fff}
.fc-box.loading .fc-msg.l,.fc-box.failed .fc-msg.e{display:grid}
.fc-box.loading .fc-btn,.fc-box.failed .fc-btn{display:none}
.fc-priv{font-size:14px}
.fc-priv summary{display:inline-flex;align-items:center;min-height:44px;cursor:pointer;list-style:none;font:600 14px/1.4 var(--font-family-display);color:var(--text-secondary);text-decoration:underline;text-underline-offset:4px}
.fc-priv summary::-webkit-details-marker{display:none}
.fc-priv p{margin:0 0 8px;max-width:64ch;color:var(--text-secondary)}
@media (min-width:960px){
  h1{font-size:44px}
  .topbar>div{padding:7px 80px}
  .top{padding:10px 80px}
  .top>.btn{margin-left:0}
  .tnav{display:flex;gap:4px;margin-left:12px}
  .tnav a{display:inline-flex;align-items:center;min-height:44px;padding:0 14px;border-radius:var(--radius-pill);text-decoration:none;font:600 16px/1 var(--font-family-display);color:var(--text-secondary)}
  .tnav a:hover{color:var(--brand-base)}
  .tnav a.on{color:var(--brand-base);background:var(--lab-tint)}
  .tnav+.btn{margin-left:auto}
  .mnav{display:none}
  .foot-in{padding:44px 80px 48px}
  .foot-cols{grid-template-columns:2fr 2fr 1fr}
  .pgm{padding:0 80px}
  .pgm>section{padding:88px 0 0}
  .pgm>section:last-child{padding-bottom:96px}
  .hero{padding-top:72px!important}
  .pgm>.hero{padding-right:min(34vw,460px)}
  .hero h1{font-size:56px;line-height:1.3;max-width:20ch}
  .g-hero{display:block;top:56px;right:0;width:min(33vw,440px)}
  .lede{font-size:19px}
  .cta .btn{width:auto}
  .choose{max-width:760px}
  .choose li{grid-template-columns:1fr auto;align-items:center;gap:24px;padding:4px 20px}
  .course{grid-template-columns:5fr 4fr 3fr;gap:44px;padding:40px}
  .course h2{font-size:42px}
  .cmpsec h2,.team h2,.faq h2,.endcta h2{font-size:34px}
  .tbl-wrap{margin-top:24px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);padding:8px 20px}
  .cmp{display:table}
  .cmp tbody{display:table-row-group}
  .cmp tr{display:table-row;padding:0;border:0}
  .cmp thead{position:static;width:auto;height:auto;overflow:visible;clip:auto;display:table-header-group}
  .cmp th,.cmp td{display:table-cell;padding:14px 16px 14px 0;border-bottom:1px solid var(--lab-line)}
  .cmp thead th{font:800 17px/1.3 var(--font-family-display);border-bottom:1px solid var(--text-primary)}
  .cmp tbody th{width:150px;padding-bottom:14px;font-size:15px;color:var(--text-secondary)}
  .cmp td::before{content:none}
  .tiles{grid-template-columns:repeat(6,1fr);gap:16px}
  .tiles.s{grid-template-columns:repeat(5,1fr)}
  .qs{max-width:860px}
  .endcta{margin:0 -80px;padding:64px 80px!important}
  .pg2{grid-template-columns:5fr 7fr;gap:72px;padding-top:24px}
  .pph{position:sticky;top:96px}
  .pbody h1{font-size:64px;line-height:1.3}
  .stick .btn,.pbody .buy .btn{width:auto;min-width:340px}
}
@media (max-width:700px){.topbar>div span+span{display:none}}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .q summary::after,.btn,.tile{transition:none}
  .gear img{animation:none!important}
  .gear[data-drop] img{opacity:1;scale:1;translate:0 0}
}
"""


# Meta Pixel (assets/js/meta-pixel.js holds the only Pixel ID; empty = nothing loads and this row stays hidden). Never on /book/.
PIXEL_ROW = '<div data-pixel-row hidden><button type="button" data-pixel-toggle>ปิดการวัดผลโฆษณา</button><span data-pixel-state aria-live="polite"></span></div>'
PIXEL_SCRIPT = '<script src="/assets/js/meta-pixel.js" defer></script>\n'


def hdr_tag():
    """header member button (assets/js/hdr.js): version = hash of the file; the public database address + anon key come from book/index.html like the sign-in pages"""
    with io.open(os.path.join(SITE, "assets", "js", "hdr.js"), "rb") as fh:
        v = hashlib.md5(fh.read()).hexdigest()[:8]
    api, key = book_backend()
    return f'<script src="/assets/js/hdr.js?v={v}" data-api="{E(api)}" data-key="{E(key)}" defer></script>\n'


def popup_tag():
    """slide pop-up (assets/js/popup.js): version = hash of its js+css (the promotions address + public anon key sit inside popup.js; check_pages compares them with book/index.html)"""
    h = hashlib.md5()
    for rel in ("assets/js/popup.js", "assets/css/popup.css"):
        with io.open(os.path.join(SITE, rel), "rb") as fh:
            h.update(fh.read())
    return f'<script src="/assets/js/popup.js?v={h.hexdigest()[:8]}" defer></script>\n'




def minify_css(c):
    """strip comments and line breaks (inline tokens are big; every generated page must stay under the 80 KB check)"""
    c = re.sub(r"/\*.*?\*/", "", c, flags=re.S)
    c = re.sub(r"\s*\n\s*", "", c)
    return re.sub(r"\s*([{};])\s*", r"\1", c)


RACK = siam_skyline.svg()   # footer band: Siam Square line art (MBK · Lido Connect · BTS Siam)
CREDIT = ('ภาพเครื่อง DJ ตกแต่งเรนเดอร์จากโมเดล 3D: คอนโทรลเลอร์ "3D_DJ_Mixer0011" โดย Pravin 9271 (CC BY 4.0, ดัดแปลง) '
          'และโมเดลรูปทรงตามสเปก ไม่ใช่รูปสินค้าจริง')
NAV = [("คอร์สเรียน", "/courses/", "courses"), ("ทีมครู", "/courses/#teachers", "teachers"), ("จองห้องซ้อม", "/book/", "book"), ("เกม", "/game/", "game"), ("คอนเทนต์", "/content/", "content")]  # Shop is appended below when --shop /shop/ · Member is NOT in this list: it is its own button next to the LINE button (desktop and phone)
if A.shop == "/shop/":
    NAV.insert(1, ("SHOP🛒", "/shop/", "shop"))
PERSON = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="12" cy="8" r="4.2"/><path d="M3.5 21a8.5 8.5 0 0117 0z"/></svg>'
GEAR_HERO = ('<div class="gear g-hero" data-gear data-drop data-speed=".06" data-depth="14">'
             '<img src="/assets/img/gear-controller.webp" width="647" height="359" alt="" decoding="async"></div>')


PHONE_LINKS = '<a class="pm" href="/demo/cdj-3000x/">ลองเล่น CDJ-3000X</a><a class="pm" href="/news/sync-2026/">ข่าว SYNC!</a>'   # shown ≤760px only


def mbar(path, msg):
    """phone bottom bar (≤760px, assets/css/mobile.css). THE one place that decides where its contact button goes (owner: LINE, message by page)."""
    here = {A.home: "หน้าแรก", A.shop: "ร้าน", "/courses/": "คอร์ส"}
    key = A.shop if path.startswith(A.shop) else "/courses/" if path.startswith(("/courses/", "/teachers/")) else path
    links = "".join(f'<a href="{h}"{" aria-current=page" if h == key and h in here else ""}>{t}</a>' for h, t in ((A.home, "หน้าแรก"), (A.shop, "ร้าน"), ("/courses/", "คอร์ส"), ("/book/", "จองห้อง")))
    return f'<nav class="mbar" aria-label="ทางลัด">{links}<a class="ln" href="{line_url(msg)}" rel="noopener">ทัก LINE</a></nav>\n'


I18N_ALTS = {}   # {thai page path: [(hreflang, absolute url), ...]} — only languages the owner approved (status "live" in data/i18n/shared.json) appear here; filled by tools/i18n_pages.py


def shell(path, title, desc, body, robots=None, ld=None, script="", active="", css_extra="", head_extra="", bare=False, main_cls="pgm", line_msg="ขอคำแนะนำจาก DJ LAB SIAM", ui=None):   # bare = no Meta Pixel and no pop-up (member sign-in page) · ui = the text of an EN/JA page (tools/i18n_pages.py); None = the Thai page, byte for byte as before
    U = ui or {}
    li = "".join(f'<a href="{h}"{" class=on aria-current=page" if k == active else ""}>{t}</a>' for t, h, k in (U.get("nav") or NAV)) + U.get("langbar", "")
    strip = U.get("strip") or ('<div class="topbar"><div><span><b>ตัวแทนจำหน่ายอย่างเป็นทางการ</b> Pioneer DJ · AlphaTheta · NEO by OYAIDE</span>'
             '<span>Lido Connect ชั้น 2 สยามสแควร์ · เปิดทุกวัน 12:00–20:00</span></div></div>')
    top = (f'<a class="skip" href="#main">{U.get("skip", "ข้ามไปเนื้อหาหลัก")}</a>{strip}'
           f'<header class="top"><a class="logo" href="{U.get("home", "/")}"><img src="/assets/img/logo-ink-252.png" srcset="/assets/img/logo-ink-252.png 1x, /assets/img/logo-ink-504.png 2x" '
           f'width="126" height="42" alt="{U.get("logo_alt", "DJ LAB SIAM — หน้าแรก")}"></a>'
           f'<nav class="tnav" aria-label="{U.get("nav_label", "เมนูหลัก")}">{li}</nav>'
           f'<a class="btn pri sm" href="{LINE_ADD}" rel="noopener"><span class="dot"></span><span class="lw">{U.get("contact", "ติดต่อ ")}</span>LINE</a>'
           f'<a class="btn mem sm{" on" if active == "member" else ""}" href="/member/"{" aria-current=page" if active == "member" else ""}>{PERSON}<span class="mn">{U.get("member", "สมาชิก")}</span></a>'
           f'<details class="mnav"><summary>{U.get("menu", "เมนู")}</summary><nav aria-label="{U.get("mnav_label", "เมนูหลักบนมือถือ")}">{li}{"" if bare or U else PHONE_LINKS}</nav></details>'
           f'<span class="xf" aria-hidden="true"><i></i></span></header>')
    foot = (U.get("foot") or ('<footer class="foot"><div class="foot-in">'
            '<div class="foot-cta"><b>อยากได้เครื่อง หรืออยากเริ่มเรียน ทักมาคุยได้เลย</b>'
            f'<a class="btn pri" href="{LINE_ADD}" rel="noopener"><span class="dot"></span>ทักหาเราทาง LINE</a></div>'
            f'<div class="rackband">{RACK}</div>'
            '<div class="foot-cols"><div><b>DJ LAB SIAM</b><p>Lido Connect ชั้น 2, Siam Square Soi 3<br>ปทุมวัน กรุงเทพฯ 10330</p></div>'
            '<div><p>เปิด 12:00–20:00 น. ทุกวัน<br>02-252-5868 · 088-656-0464<br>LINE @djlabsiam</p></div>'
            '<div><a href="/privacy.html">นโยบายความเป็นส่วนตัว</a></div></div>' + ('' if bare else PIXEL_ROW) +
            f'<p class="credit">{CREDIT}</p></div></footer>')).replace("@@PIXEL@@", PIXEL_ROW.replace("ปิดการวัดผลโฆษณา", U.get("pixel", "ปิดการวัดผลโฆษณา")) if not bare else "")
    alts = U.get("alts") if U else I18N_ALTS.get(path)
    hreflang = "".join(f'<link rel="alternate" hreflang="{h}" href="{u}">\n' for h, u in (alts or []))
    ldj = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False).replace("</", "<" + chr(92) + "/")}</script>' for x in (ld or []))
    mob_css = f'<link rel="stylesheet" href="/assets/css/mobile.css?v={asset_ver("assets/css/mobile.css")}">'   # not on the sign-in pages (spec: they stay exactly as before)
    og = (f'<meta property="og:type" content="website"><meta property="og:url" content="{ORIGIN}{path}"><meta property="og:title" content="{E(title)}">'
          f'<meta property="og:description" content="{E(desc)}"><meta property="og:image" content="{ORIGIN}/og_image.png"><meta property="og:locale" content="{U.get("locale", "th_TH")}">'
          f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{E(title)}"><meta name="twitter:description" content="{E(desc)}">'
          f'<meta name="twitter:image" content="{ORIGIN}/og_image.png">')
    fader = ("<script>(function(){var k=document.querySelector('.xf i');if(!k)return;function u(){var m=document.documentElement.scrollHeight-innerHeight;"
             "k.style.left=(m>0?Math.min(1,Math.max(0,scrollY/m))*100:0)+'%'}addEventListener('scroll',u,{passive:true});addEventListener('resize',u);u()})();</script>\n")
    return (f'<!DOCTYPE html>\n<!-- generated by tools/build_pages.py from bots/bot/shared/courses.json (md5 {MD5}) — do not edit by hand -->\n'
            f'<html lang="{U.get("lang", "th")}" data-surface="light">\n<head>\n<meta charset="UTF-8">\n<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            f'<title>{E(title)}</title>\n<meta name="description" content="{E(desc)}">\n'
            + (f'<meta name="robots" content="{robots}">\n' if robots else '')
            + f'<link rel="canonical" href="{ORIGIN}{path}">\n{hreflang}{og}\n<meta name="theme-color" content="#FFFFFF">\n'
            f'<link rel="icon" href="/favicon.ico" sizes="any">\n<link rel="icon" href="/favicon-512.png" type="image/png" sizes="512x512">\n<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
            f'<link rel="preload" href="/book/fonts/noto-sans-thai-latin.woff2" as="font" type="font/woff2" crossorigin>\n'
            f'<link rel="preload" href="/book/fonts/noto-sans-thai-thai.woff2" as="font" type="font/woff2" crossorigin>\n'
            f'<style>\n{minify_css(FONTS + TOKENS + CSS + css_extra)}\n</style>\n{head_extra}{"" if bare else mob_css}{ldj}\n</head>\n'
            + ('<body>' if bare else '<body class="hasbar">') + f'\n{top}\n<main id="main" class="{main_cls}">{body}</main>\n{foot}\n{"" if bare else U.get("mbar") or mbar(path, line_msg)}{"" if bare else PIXEL_SCRIPT}'
            f'{fader}<script src="/assets/js/decor.js" defer></script>\n{hdr_tag()}{"" if bare or U else popup_tag()}{script}</body>\n</html>\n')


# ───────── /courses/ ─────────
def cimg(c):
    im = CIMG.get(c["title"])
    if not im:
        return ""
    ws = sorted(int(w) for w in im["widths"])
    srcset = ", ".join(f"/assets/img/{im['base']}-{w}.webp {w}w" for w in ws)
    return (f'<figure class="cimg"><img src="/assets/img/{im["base"]}-{int(im["w"])}.webp" srcset="{srcset}" sizes="(min-width:960px) 424px, 92vw" '
            f'width="{int(im["w"])}" height="{int(im["h"])}" alt="{E(im["alt"])}" loading="lazy" decoding="async"></figure>')


def course_row(c, i):
    f = F[c["title"]]
    extra = ""
    if f["practice"]:
        extra = (f'<p class="plus"><b>รวมห้องซ้อมและอุปกรณ์ {f["practice"]} ชม.</b> · เวลารวม {f["learn"] + f["practice"]} ชม. '
                 f'(เรียน {f["learn"]} + ซ้อม {f["practice"]})</p>')
    bullets = "".join(f"<li>{E(b)}</li>" for b in c["bullets"] if not b.startswith("เวลารวม"))
    rec = '<span class="chip rec">สำหรับผู้เริ่มต้น</span>' if "ผู้เริ่มต้น" in c["audience"] else ""
    faces = "".join(f'<a class="face" href="/teachers/{slug(t)}/" aria-label="โปรไฟล์ {E(t)}"><span class="av">{photo(t, 52, "52px")}</span><span>{E(t)}</span></a>' for t in c["instructors"])
    pre = f'<div class="pre"><b>ก่อนเรียน</b><p>{E(c["prerequisite"])}</p></div>' if c.get("prerequisite") else ""
    tracks = ""
    if c.get("tracks"):
        items = "".join(f'<li><b>{E(t["name"])}</b>{(" — " + E(t["detail"])) if t.get("detail") else ""}</li>' for t in c["tracks"])
        tracks = f'<h3>สายที่เลือกเรียนได้</h3><ul class="tracks">{items}</ul>'
    return (f'<article class="course" id="{cid(c["title"])}">'
            f'<div class="c-a"><div class="c-t"><h2>{E(c["title"])}</h2>{rec}</div>{cimg(c)}<p class="fit">{E(c["audience"])}</p>'
            f'<div class="spec"><div class="s1"><span class="k">เรียน</span><b>ตัวต่อตัว</b></div>'
            f'<div class="s2"><span class="k">เวลาเรียน</span><b>{f["sessions"]} ครั้ง × {f["per"]} ชม. = {f["learn"]} ชม.</b></div>'
            f'<div class="s3"><span class="k">ราคา</span><b class="price">{E(f["price"])}</b></div></div>{extra}'
            f'<div class="buy">{line_btn("สนใจคอร์ส " + c["title"], "สอบถาม " + c["title"] + " ทาง LINE")}</div></div>'
            f'<div class="c-b">{pre}{tracks}<h3>รายละเอียดคอร์ส</h3><ul class="bl">{bullets}</ul></div>'
            f'<div class="c-c"><h3>อาจารย์ผู้สอน</h3><p class="tpick">ไม่ต้องเลือกก็ได้ ร้านจัดอาจารย์ที่เหมาะกับคอร์สและเวลาว่างให้</p>'
            f'{line_btn("สนใจคอร์ส " + c["title"] + " ให้ร้านจัดอาจารย์ให้", "ทัก LINE · ให้ร้านจัดอาจารย์ให้", "sec")}'
            f'<h4 class="own">อยากเลือกอาจารย์เอง ดูโปรไฟล์ได้</h4><div class="faces">{faces}</div></div></article>')


def compare_table():
    heads = [short(c["title"]) for c in COURSES]
    ft = [F[c["title"]] for c in COURSES]
    rows_all = [
        ("ราคา", [E(f["price"]) for f in ft]),
        ("เวลาเรียน", [f'{f["sessions"]} ครั้ง × {f["per"]} ชม. = {f["learn"]} ชม.' for f in ft]),
        ("อายุคอร์ส", [E(f["life"].replace("อายุคอร์ส", "").strip()) for f in ft]),
        ("ก่อนเรียน", [E(c["prerequisite"]) if c.get("prerequisite") else "ไม่มี" for c in COURSES]),
        ("ห้องซ้อมและอุปกรณ์", [(f'รวม {f["practice"]} ชม.' if f["practice"] else "ไม่รวม") for f in ft]),
        ("เรียนบนอุปกรณ์", [E(f["equip"]) for f in ft]),
        ("สายที่เลือกเรียนได้", [(" · ".join((t.get("detail", "") if t["name"].startswith("เลือก") else t["name"]) for t in c.get("tracks") or []) or "—") for c in COURSES]),
        ("เนื้อหา", [E(f["content"]) if f["content"] else "ดูสายที่เลือกเรียนได้" for f in ft]),
        ("อาจารย์", [" · ".join(E(t) for t in c["instructors"]) for c in COURSES]),
    ]
    same, rows = [], []
    for label, cells in rows_all:
        if len(set(cells)) == 1:
            same.append((label, cells[0]))
        else:
            tds = "".join(f'<td data-label="{E(h)}"><span>{x}</span></td>' for h, x in zip(heads, cells))
            rows.append(f'<tr><th scope="row">{label}</th>{tds}</tr>')
    same_txt = " · ".join(["ตัวต่อตัว"] + [f"{l} {v}" for l, v in same])
    th = "".join(f'<th scope="col">{E(h)}</th>' for h in heads)
    return (f'<p class="same"><b>เหมือนกันทุกคอร์ส:</b> {same_txt}</p>'
            f'<div class="tbl-wrap"><table class="cmp"><caption class="vh">ข้อที่ต่างกันระหว่างคอร์ส</caption>'
            f'<thead><tr><th scope="col"><span class="vh">หัวข้อ</span></th>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def tiles(cls="", small=False, exclude=None):
    out = ""
    for t in TEACHERS:
        n = t["name"]
        if n == exclude:
            continue
        tc = "" if small else f'<span class="tc">สอน: {E(" · ".join(short(x) for x in teaches[n]))}</span>'
        out += (f'<a class="tile{" sm" if small else ""}" href="/teachers/{slug(n)}/"><span class="tp">{photo(n, 320, "(min-width:960px) 16vw, 45vw")}</span>'
                f'<b>{E(n)}</b>{tc}</a>')
    return f'<div class="tiles{cls}">{out}</div>'


COURSE_VIDEOS = [i for i in (load(os.path.join(SITE, "data", "course-videos.json")).get("items") or [])
                  if str(i.get("src", "")).startswith("/assets/video/") and str(i["src"]).endswith(".mp4")] if os.path.exists(os.path.join(SITE, "data", "course-videos.json")) else []
CVID_CSS = """
.cvid{margin-top:22px;aspect-ratio:16/9;border-radius:var(--radius-lg);overflow:hidden;background:#0F0F0F;box-shadow:0 24px 48px rgba(15,15,15,.22)}
.cvid video{display:block;width:100%;height:100%;object-fit:cover}
@media (min-width:960px){.pgm>.hero.hasvid{padding-right:calc(min(46vw,840px) + min(7vw,140px) + 40px);min-height:calc(min(46vw,840px) * .5625 + 190px);display:flex;flex-direction:column;justify-content:center;align-items:flex-start}.hero.hasvid .shared{max-width:36em}.hero .cvid{position:absolute;top:104px;right:min(7vw,140px);margin:0;width:min(46vw,840px)}}
"""
CVID_JS = """<script>
(function(){var v=document.querySelector('.cvid video');if(!v)return;
var L=JSON.parse(v.getAttribute('data-list')||'[]'),i=0,rm=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
function go(n){i=(n+L.length)%L.length;v.src=L[i];if(!rm){var p=v.play();if(p&&p.catch)p.catch(function(){})}}
v.muted=true;v.addEventListener('ended',function(){go(i+1)});go(0);
if('IntersectionObserver' in window&&!rm)new IntersectionObserver(function(e){if(e[0].isIntersecting){var p=v.play();if(p&&p.catch)p.catch(function(){})}else v.pause()}).observe(v)})();
</script>"""


def courses_page():
    chooser = "".join(f'<li><span>{E(GOAL.get(c["title"], c["audience"]))}</span><a href="#{cid(c["title"])}">{E(c["title"])} {ic("arrow", 18)}</a></li>' for c in COURSES)
    shared = ""
    if SHARED_ALL:
        shared = (f'<p class="shared"><b>ทุกคอร์สเรียนตัวต่อตัว</b> · {F0["sessions"]} ครั้ง × {F0["per"]} ชม. = {F0["learn"]} ชม. · {E(F0["price"])} '
                  f'· เลือกวัน/เวลาเรียนได้ตามสะดวก</p>')
    faq = "".join(f'<details class="q"{" open" if i == 0 else ""}><summary>{E(q)}</summary><p>{E(a)}</p></details>' for i, (q, a) in enumerate(FAQ_RENDERED))
    cvid = ""
    if COURSE_VIDEOS:
        cvid = ('<div class="cvid"><video muted playsinline preload="metadata"' + (" loop" if len(COURSE_VIDEOS) == 1 else "") + ' aria-label="วิดีโอแนะนำคอร์สเรียนของ DJ LAB SIAM" '
                f'data-list=\'{json.dumps([i["src"] for i in COURSE_VIDEOS])}\'' + (f' poster="{E(COURSE_VIDEOS[0]["poster"])}"' if COURSE_VIDEOS[0].get("poster") else "") + '></video></div>')
    body = (f'<section class="hero{" hasvid" if cvid else ""}">{"" if cvid else GEAR_HERO}<h1>คอร์สเรียน DJ ตัวต่อตัว</h1>'
            f'<p class="lede">เรียน DJ จากมืออาชีพตัวจริง เลือกวัน เลือกเวลา เลือกอุปกรณ์ได้ตามสะดวก</p>'
            f'<div class="cta">{line_btn("ขอคำแนะนำเลือกคอร์ส", "ทักหา LINE ให้ทีมช่วยเลือกคอร์ส")}<a class="btn sec" href="#compare">ดูตารางเทียบคอร์ส</a></div>{shared}{cvid}</section>'
            f'<section class="choose" aria-labelledby="ch"><h2 id="ch">ไม่แน่ใจว่าเริ่มที่คอร์สไหน</h2><ul>{chooser}</ul></section>'
            f'<section class="courses" aria-label="คอร์สทั้งหมด">{"".join(course_row(c, i) for i, c in enumerate(COURSES))}</section>'
            f'<section class="cmpsec" id="compare"><h2>เทียบคอร์สทีละข้อ</h2>{compare_table()}</section>'
            f'<section class="team" id="teachers"><h2>ทีมครูผู้สอน</h2><p class="lede2">{E(D["instructors"]["intro"])} ไม่ต้องเลือกก็ได้ ร้านจัดอาจารย์ที่เหมาะกับคอร์สและเวลาว่างให้ · อยากเรียนกับท่านใด ดูโปรไฟล์แล้วเลือกได้</p>{tiles()}</section>'
            f'<section class="faq" id="faq"><h2>คำถามที่พบบ่อยเรื่องคอร์ส</h2><div class="qs">{faq}</div></section>'
            f'<section class="endcta"><h2>ยังไม่แน่ใจ? ทักมาคุยก่อนได้</h2><div class="cta">{line_btn("ขอคำแนะนำเลือกคอร์ส", "ทักหา LINE @djlabsiam")}'
            f'<a class="btn sec" href="tel:022525868">{ic("phone", 18)} โทร 02-252-5868</a></div></section>')
    names_ = ", ".join(short(c["title"]) for c in COURSES)
    desc = (f'คอร์สเรียน DJ ตัวต่อตัว {len(COURSES)} คอร์ส ({names_}) ราคา {F0["price"]} เรียน {F0["learn"]} ชั่วโมง เลือกวันและเวลาเรียนได้ '
            f'ที่ DJ LAB SIAM สยามสแควร์') if SHARED_ALL else "คอร์สเรียน DJ ตัวต่อตัว ที่ DJ LAB SIAM สยามสแควร์"
    ld = [{"@context": "https://schema.org", "@type": "FAQPage",
           "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQ_RENDERED]}]
    return shell("/courses/", "คอร์สเรียน DJ ตัวต่อตัว — DJ LAB SIAM สยามสแควร์", desc, body, ld=ld, active="courses", line_msg="ขอคำแนะนำเลือกคอร์ส",
                 script=(CVID_JS if cvid else "") + f'<script src="/assets/js/mobile.js?v={asset_ver("assets/js/mobile.js")}" defer></script>\n', css_extra=CVID_CSS if cvid else "", head_extra="<script>document.documentElement.classList.add('cfold');if(location.hash=='#compare')document.documentElement.classList.add('copen')</script><script>addEventListener('load',function(){if(!document.querySelector('.cmore'))document.documentElement.classList.remove('cfold','copen')})</script>" + chr(10))


# the chooser's short labels: my own abbreviation of each audience text (the owner sees them in the wording list); falls back to the full audience text
GOAL = {"Basic DJ Class": "เริ่มจาก 0 ก็เรียนได้", "Advance DJ Class": "DJ ที่ต้องการพัฒนาทักษะของตัวเอง",
        "Basic Scratch Class": "สนใจการสแครช", "Advance Scratch Class": "มีพื้นฐานการสแครชแล้ว"}


# ───────── /teachers/<name>/ ─────────
VIDEO_JS = """<script>
(function(){document.querySelectorAll('.fc-box[data-vid]').forEach(function(box){var b=box.querySelector('.fc-btn');if(!b)return;
b.addEventListener('click',function(){var id=box.getAttribute('data-vid');if(!/^[A-Za-z0-9_-]{11}$/.test(id))return;
box.classList.add('loading');var f=document.createElement('iframe');
f.src='https://www.youtube-nocookie.com/embed/'+id+'?autoplay=1&rel=0';f.title=box.getAttribute('data-title');
f.allow='autoplay; encrypted-media; picture-in-picture';f.referrerPolicy='strict-origin-when-cross-origin';f.setAttribute('allowfullscreen','');
var t=setTimeout(function(){box.classList.remove('loading');box.classList.add('failed')},10000);
f.addEventListener('load',function(){clearTimeout(t);box.classList.remove('loading')});box.appendChild(f)})})})();
</script>
"""

PRIVACY_NOTE = ('<details class="fc-priv"><summary>ข้อมูลความเป็นส่วนตัวของวิดีโอ</summary>'
                '<p>ก่อนกดเล่น หน้านี้ไม่เรียกข้อมูลใดจาก YouTube เมื่อกดเล่น เบราว์เซอร์ของคุณจะเชื่อมต่อกับ YouTube (Google) เพื่อแสดงวิดีโอ โดยใช้โหมดความเป็นส่วนตัวขั้นสูง (youtube-nocookie.com) '
                'Google อาจเก็บข้อมูลการใช้งานตามนโยบายของ Google ร้านไม่ได้รับข้อมูลนั้น · <a href="/privacy.html">นโยบายความเป็นส่วนตัวของร้าน</a></p></details>')


PFS_JS = """<script>
(function(){document.querySelectorAll('[data-pfs]').forEach(function(w){var t=w.querySelector('.pfs-t'),p=w.querySelector('.pfs-b.p'),n=w.querySelector('.pfs-b.n');if(!p)return;
function step(d){t.scrollBy({left:d*t.clientWidth*.9,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'})}
p.addEventListener('click',function(){step(-1)});n.addEventListener('click',function(){step(1)});
t.addEventListener('keydown',function(e){if(e.key==='ArrowRight'){e.preventDefault();step(1)}else if(e.key==='ArrowLeft'){e.preventDefault();step(-1)}})})})();
</script>
"""
PFS_CSS = """
.pfs{position:relative;margin-top:12px}
.pfs-t{display:flex;gap:12px;margin:0;padding:0 0 6px;list-style:none;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:thin;border-radius:var(--radius-md)}
.pfs-t:focus-visible{outline:3px solid var(--text-primary);outline-offset:3px}
.pfs-t li{flex:0 0 auto;max-width:100%;scroll-snap-align:start}
.pfs-t figure{margin:0}
.pfs-t img{display:block;width:min(calc(var(--r) * min(58vh,440px)),calc(100vw - 48px));height:auto;aspect-ratio:var(--r);object-fit:contain;border-radius:var(--radius-md);background:var(--lab-tint)}
.pfs-t figcaption{margin-top:6px;font-size:14px;color:var(--text-secondary)}
.pfs-b{position:absolute;top:calc(50% - 22px);width:44px;height:44px;border-radius:50%;border:1.5px solid var(--text-primary);background:#fff;font:700 24px/1 var(--font-family-display);cursor:pointer;box-shadow:0 6px 14px rgba(15,15,15,.18)}
.pfs-b.p{left:8px}.pfs-b.n{right:8px}
"""


TP_JS = r"""<script>
(function(){
/* live teacher profile: view web_teacher_profiles (anon, read-only). Field by field: empty in the database = the static text stays. Offline/failed = whole static page. DOM only via textContent / setAttribute. */
var SLUG='@@SLUG@@',REST='@@REST@@',KEY='@@KEY@@',IMG='@@IMG@@',ORDER=['bio','hl','pf','vid','soc'];
var main=document.querySelector('.pbody');if(!main||!/^[a-z][a-z0-9-]{1,29}$/.test(SLUG))return;
var NAME=(main.querySelector('.pname h1')||{}).textContent||'';
var HOSTS={instagram:['instagram.com','www.instagram.com'],facebook:['facebook.com','www.facebook.com'],tiktok:['tiktok.com','www.tiktok.com'],youtube:['youtube.com','www.youtube.com']};
var LABEL={instagram:'Instagram',facebook:'Facebook',youtube:'YouTube',tiktok:'TikTok'};
var PATH=new RegExp('^'+SLUG+'/[A-Za-z0-9_-]{1,60}\\.(jpg|webp)$');
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function sec(kind,title){var s=el('section');s.setAttribute('data-tp',kind);s.appendChild(el('h2','',title));return s}
function put(kind,s){var old=main.querySelector('section[data-tp="'+kind+'"]');if(old){old.replaceWith(s);return}
  var ref=null;for(var j=ORDER.indexOf(kind)+1;j<ORDER.length&&!ref;j++)ref=main.querySelector('section[data-tp="'+ORDER[j]+'"]');
  main.insertBefore(s,ref||main.querySelector('.stick'))}
function safeSocial(k,u){if(!HOSTS[k]||typeof u!=='string'||u.length>200)return null;var a;try{a=new URL(u)}catch(e){return null}
  if(a.protocol!=='https:'||a.username||a.password||a.port||HOSTS[k].indexOf(a.hostname)<0)return null;return a.href}
function bio(v){if(typeof v!=='string'||!v.trim()||v.length>1200)return;var s=sec('bio','เกี่ยวกับ '+NAME),p=el('p','bio',v);p.style.whiteSpace='pre-line';s.appendChild(p);put('bio',s)}
function hl(v){if(!Array.isArray(v))return;var a=v.filter(function(x){return typeof x==='string'&&x.trim()&&x.length<=200}).slice(0,6);if(!a.length)return;
  var s=sec('hl','ผลงาน'),ul=el('ul','bl');a.forEach(function(x){ul.appendChild(el('li','',x))});s.appendChild(ul);put('hl',s)}
function soc(v){if(!v||typeof v!=='object'||Array.isArray(v))return;var s=sec('soc','ติดตาม'),d=el('div'),n=0;
  Object.keys(HOSTS).forEach(function(k){var h=safeSocial(k,v[k]);if(!h)return;var a=el('a','btn sec sm',LABEL[k]);a.href=h;a.target='_blank';a.rel='noopener noreferrer';d.appendChild(a);d.appendChild(document.createTextNode(' '));n++});
  if(n){s.appendChild(d);put('soc',s)}}
function vid(v){if(typeof v!=='string'||!/^[A-Za-z0-9_-]{11}$/.test(v))return;var cur=main.querySelector('.fc-box[data-vid]');if(cur&&cur.getAttribute('data-vid')===v)return;
  var s=sec('vid','วิดีโอแนะนำ'),fc=el('div','fc'),box=el('div','fc-box'),b=el('button','fc-btn'),NS='http://www.w3.org/2000/svg',sv=document.createElementNS(NS,'svg'),tri=document.createElementNS(NS,'path');
  b.type='button';b.setAttribute('aria-label','เล่นวิดีโอแนะนำของ '+NAME);sv.setAttribute('viewBox','0 0 24 24');sv.setAttribute('aria-hidden','true');tri.setAttribute('d','M8 5v14l11-7z');tri.setAttribute('fill','currentColor');sv.appendChild(tri);b.appendChild(sv);
  var l=el('div','fc-msg l','กำลังเชื่อมต่อ YouTube…');l.setAttribute('role','status');var e=el('div','fc-msg e','เปิดวิดีโอในหน้านี้ไม่ได้ '),a=el('a','btn sec sm','ดูบน YouTube');a.href='https://www.youtube.com/watch?v='+v;a.rel='noopener';e.appendChild(a);
  box.appendChild(b);box.appendChild(l);box.appendChild(e);fc.appendChild(box);
  var note=document.getElementById('tp-note');if(note)fc.appendChild(note.content.cloneNode(true));s.appendChild(fc);
  b.addEventListener('click',function(){box.classList.add('loading');var f=document.createElement('iframe');f.src='https://www.youtube-nocookie.com/embed/'+v+'?autoplay=1&rel=0';f.title='วิดีโอแนะนำ '+NAME;
    f.allow='autoplay; encrypted-media; picture-in-picture';f.referrerPolicy='strict-origin-when-cross-origin';f.setAttribute('allowfullscreen','');
    var t=setTimeout(function(){box.classList.remove('loading');box.classList.add('failed')},10000);f.addEventListener('load',function(){clearTimeout(t);box.classList.remove('loading')});box.appendChild(f)});
  put('vid',s)}
function pf(v){if(!Array.isArray(v))return;var a=v.filter(function(x){return x&&typeof x.path==='string'&&PATH.test(x.path)&&typeof x.alt==='string'&&x.alt.trim()}).slice(0,8);if(!a.length)return;
  var s=sec('pf','Portfolio'),w=el('div','pfs'),ul=el('ul','pfs-t');ul.tabIndex=0;ul.setAttribute('aria-label','สไลด์ผลงานของ '+NAME);
  a.forEach(function(x){var li=el('li'),fg=el('figure'),im=document.createElement('img');im.src=IMG+x.path;im.setAttribute('alt',x.alt);im.loading='lazy';im.decoding='async';im.style.setProperty('--r','1.5');
    im.addEventListener('load',function(){if(im.naturalWidth&&im.naturalHeight)im.style.setProperty('--r',String(im.naturalWidth/im.naturalHeight))});fg.appendChild(im);li.appendChild(fg);ul.appendChild(li)});
  w.appendChild(ul);
  if(a.length>1){var p=el('button','pfs-b p','‹'),n=el('button','pfs-b n','›');p.type='button';n.type='button';p.setAttribute('aria-label','ภาพก่อนหน้า');n.setAttribute('aria-label','ภาพถัดไป');
    var step=function(d){ul.scrollBy({left:d*ul.clientWidth*.9,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'})};
    p.addEventListener('click',function(){step(-1)});n.addEventListener('click',function(){step(1)});
    ul.addEventListener('keydown',function(e){if(e.key==='ArrowRight'){e.preventDefault();step(1)}else if(e.key==='ArrowLeft'){e.preventDefault();step(-1)}});w.appendChild(p);w.appendChild(n)}
  s.appendChild(w);put('pf',s)}
function apply(r){if(!r||r.slug!==SLUG)return;[[bio,r.bio],[hl,r.highlights],[pf,r.portfolio],[vid,r.video_id],[soc,r.socials]].forEach(function(x){try{x[0](x[1])}catch(e){}})}
var ctl=new AbortController(),to=setTimeout(function(){ctl.abort()},8000);
fetch(REST+'?select=slug,bio,highlights,socials,video_id,portfolio&slug=eq.'+SLUG,{headers:{apikey:KEY,Authorization:'Bearer '+KEY},signal:ctl.signal})
  .then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(j){clearTimeout(to);if(Array.isArray(j)&&j.length===1)apply(j[0])}).catch(function(){});
})();
</script>
"""

def teacher_page(t):
    name = t["name"]
    s = slug(name)
    prof = PROFILES[name]
    chips = "".join(f'<li><a class="cchip" href="/courses/#{cid(x)}">{E(x)} {ic("arrow", 16)}</a>'   # sessions × hours and price come from courses.json
                    f'<span>{F[x]["sessions"]} ครั้ง × {F[x]["per"]} ชม. = {F[x]["learn"]} ชม. · <b>{E(F[x]["price"])}</b></span></li>' for x in teaches[name])
    ask = ("สนใจเรียนกับอาจารย์ " + name, "ขอเรียนกับอาจารย์ " + name)   # primary button: here (before the biography) and again at the end of the page
    sections = (f'<section><h2>คอร์สที่สอน</h2><ul class="cchips">{chips}</ul><p class="one">ทุกคอร์สเรียนตัวต่อตัว</p>'
                f'<div class="buy">{line_btn(*ask)}</div></section>')
    if prof.get("bio"):
        sections += f'<section data-tp="bio"><h2>เกี่ยวกับ {E(name)}</h2><p class="bio">{E(prof["bio"])}</p></section>'
    if prof.get("highlights"):
        sections += f'<section data-tp="hl"><h2>ผลงาน</h2><ul class="bl">{"".join("<li>" + E(h) + "</li>" for h in prof["highlights"])}</ul></section>'
    script = ""
    pf = prof.get("portfolio") or []
    from PIL import Image as _Im
    for it in pf:
        fp = os.path.join(SITE, "assets", "img", "portfolio", it["img"])
        if not os.path.exists(fp):
            die(f"{name}: portfolio image missing: assets/img/portfolio/{it['img']}")
        with _Im.open(fp) as _im:
            it["_w"], it["_h"] = _im.size
    if pf:
        slides = "".join(f'<li><figure><img src="/assets/img/portfolio/{E(it["img"])}" width="{it["_w"]}" height="{it["_h"]}" style="--r:{it["_w"] / it["_h"]:.4f}" alt="{E(it.get("alt") or "ผลงานของ " + name)}" loading="lazy" decoding="async">'
                         + (f'<figcaption>{E(it["caption"])}</figcaption>' if it.get("caption") else "") + '</figure></li>' for it in pf)
        sections += (f'<section data-tp="pf"><h2>Portfolio</h2><div class="pfs" data-pfs><ul class="pfs-t" tabindex="0" aria-label="สไลด์ผลงานของ {E(name)}">{slides}</ul>'
                     + ('<button type="button" class="pfs-b p" aria-label="ภาพก่อนหน้า">‹</button><button type="button" class="pfs-b n" aria-label="ภาพถัดไป">›</button>' if len(pf) > 1 else "")
                     + '</div></section>')
        script += PFS_JS
    if prof.get("video_id"):
        sections += (f'<section data-tp="vid"><h2>วิดีโอแนะนำ</h2><div class="fc"><div class="fc-box" data-vid="{E(prof["video_id"])}" data-title="วิดีโอแนะนำ {E(name)}">'
                     f'<img src="/assets/img/{E(prof["poster"])}" width="1280" height="720" alt="" loading="lazy">'
                     f'<button class="fc-btn" type="button" aria-label="เล่นวิดีโอแนะนำของ {E(name)}">{ic("play", 28)}</button>'
                     f'<div class="fc-msg l" role="status">กำลังเชื่อมต่อ YouTube…</div>'
                     f'<div class="fc-msg e">{ic("alert")} เปิดวิดีโอในหน้านี้ไม่ได้<a class="btn sec sm" href="https://www.youtube.com/watch?v={E(prof["video_id"])}" rel="noopener">ดูบน YouTube {ic("ext", 16)}</a></div></div>'
                     f'{PRIVACY_NOTE}</div></section>')
        script += VIDEO_JS
    soc = t.get("social")
    if soc:
        host = urllib.parse.urlparse(soc).netloc.lower()
        label = "Instagram" if "instagram" in host else ("Linktree" if "linktr.ee" in host else "ลิงก์ของ " + name)
        sections += f'<section data-tp="soc"><h2>ติดตาม</h2><div><a class="btn sec sm" href="{E(soc)}" target="_blank" rel="noopener">{label} {ic("ext", 16)}</a></div></section>'
    api, key = book_backend()
    origin = re.match(r"https://[a-z0-9.-]+\.supabase\.co", api).group(0)
    script += (TP_JS.replace("@@SLUG@@", s).replace("@@REST@@", origin + "/rest/v1/web_teacher_profiles").replace("@@KEY@@", key)
               .replace("@@IMG@@", origin + "/storage/v1/object/public/teacher-portfolio/"))
    sections += f'<template id="tp-note">{PRIVACY_NOTE}</template>'
    sections += (f'<div class="stick">{line_btn(*ask)}'
                 f'<p class="tpick">ไม่ต้องเลือกอาจารย์ก็ได้ ร้านจัดอาจารย์ที่เหมาะกับคอร์สและเวลาว่างให้</p>'
                 f'{line_btn("สนใจเรียน ให้ร้านจัดอาจารย์ให้", "ทัก LINE · ให้ร้านจัดอาจารย์ให้", "sec")}</div>')
    body = (f'<nav class="crumb" aria-label="เส้นทาง"><a href="/courses/">คอร์สเรียน</a><span aria-hidden="true">/</span><a href="/courses/#teachers">ทีมครู</a>'
            f'<span aria-hidden="true">/</span><span aria-current="page">{E(name)}</span></nav>'
            f'<div class="pg2"><figure class="pph"><img src="/assets/img/teacher-{s}-cut-640.webp" srcset="/assets/img/teacher-{s}-cut-320.webp 320w, /assets/img/teacher-{s}-cut-640.webp 640w" '
            f'sizes="(min-width:960px) 40vw, 92vw" width="640" height="800" alt="{E(name)} อาจารย์ DJ LAB SIAM" fetchpriority="high" decoding="async"></figure>'
            f'<div class="pbody"><div class="pname"><h1>{E(name)}</h1><p class="role">{E(t["role"].replace(",", " ·"))}</p></div>{sections}</div></div>'
            f'<section class="others"><h2>อาจารย์ท่านอื่น</h2>{tiles(" s", True, exclude=name)}</section>')
    taught = ", ".join(teaches[name])
    return shell(f"/teachers/{s}/", f"{name} — อาจารย์ DJ LAB SIAM",
                 f"{name} สอน {taught} แบบตัวต่อตัว ที่ DJ LAB SIAM สยามสแควร์", body, script=script, active="teachers", line_msg="สนใจเรียนกับอาจารย์ " + name,
                 css_extra=PFS_CSS)


# ───────── /content/ ─────────
CONTENT_CSS = r"""
#clips [hidden]{display:none!important}
.slc,#clips,#next,#sunday-covers{scroll-margin-top:96px}
.cl-group{margin-top:32px}
.cl-group h3{font-size:22px;line-height:1.3}
.cl-list{list-style:none;margin:16px 0 0;padding:0;display:grid;grid-template-columns:1fr;gap:16px}
.cl-list.sh{grid-template-columns:1fr 1fr;gap:12px}
.cl-i{display:grid;gap:8px;align-content:start;padding:12px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md)}
.cl-i.playing{grid-column:1/-1}
.cl-i.playing .cl-th{display:none}
.cl-list.sh .cl-th.p{max-width:none}
.cl-list.sh .cl-title{font-size:16px}
.cl-tabs{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.cl-tab{min-height:44px;padding:6px 20px;font:700 16px/1.3 var(--font-family-display);color:var(--text-primary);background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-pill);cursor:pointer}
.cl-tab[aria-pressed=true]{background:#0F0F0F;border-color:#0F0F0F;color:#fff}
.slc .lat{display:grid;gap:6px;width:100%;color:inherit;text-decoration:none}
.slc .lat img{display:block;width:100%;height:auto;border-radius:var(--radius-sm)}
.slc .lat b{font:700 14px/1.4 var(--font-family-body);letter-spacing:.02em;color:var(--brand-base)}
.sv{list-style:none;margin:16px 0 0;padding:0;display:grid;grid-template-columns:1fr 1fr;gap:12px}
.sv a,.sv span.sv-i{display:block;color:inherit}
.sv span.sv-i{cursor:default}
.sv a{position:relative}
.sv a::after{content:"ดูบน YouTube";position:absolute;left:8px;bottom:8px;padding:4px 10px;font:600 14px/1.4 var(--font-family-body);color:#fff;background:rgba(15,15,15,.82);border-radius:var(--radius-pill)}
.sv a:hover img,.sv a:focus-visible img{border-color:var(--brand-base)}
.sv img{display:block;width:100%;height:auto;border-radius:var(--radius-sm);border:1px solid var(--lab-line)}
.cl-th{position:relative;aspect-ratio:16/9;background:var(--lab-tint);border-radius:var(--radius-sm);overflow:hidden}
.cl-th.p{aspect-ratio:9/16}
.cl-th img{display:block;width:100%;height:100%;object-fit:cover}
.cl-th.ph{background:var(--lab-tint) url(/assets/img/logo-ink-252.png) center/40% no-repeat}
.cl-title{margin:0;font:700 18px/1.5 var(--font-family-display);overflow-wrap:anywhere}
.cl-meta{margin:0;font-size:15px;color:var(--text-secondary)}
.cl-actions{display:flex;flex-wrap:wrap;gap:10px}
.cl-frame{position:relative;aspect-ratio:16/9;background:var(--surface-sunken);border:1px solid var(--lab-line);border-radius:var(--radius-sm);overflow:hidden}
.cl-frame.short{aspect-ratio:9/16;max-width:300px}
.cl-frame>iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
.cl-fail{position:absolute;left:0;right:0;bottom:0;margin:0;padding:10px 14px;background:rgba(0,0,0,.84);color:#fff;font-size:15px}
.cl-note{margin:8px 0 0;font-size:15px;color:var(--text-secondary)}
.cl-group .btn.sec:not(.sm){margin-top:12px}
.cl-err,.cl-empty{display:flex;flex-wrap:wrap;align-items:center;gap:12px 16px;padding:16px 18px;max-width:760px;border-radius:var(--radius-md)}
.cl-err p,.cl-empty p{margin:0;flex:1 1 260px}
.cl-err{border:1px solid var(--brand-base);background:var(--lab-tint)}
.cl-empty{border:1px solid var(--lab-line);background:#fff}
/* content page */
.listen{display:flex;flex-wrap:wrap;gap:12px;margin-top:24px}
.slgrid{display:grid;gap:16px;margin-top:20px}
.slc{display:grid;gap:12px;justify-items:start;align-content:start;padding:28px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-lg);box-shadow:0 18px 36px rgba(15,15,15,.06)}
.slc:first-child{background:#0F0F0F;border-color:#0F0F0F;color:#fff}
.slc:first-child p{color:#D8D6CF}
.slc:first-child .when{color:#fff}.slc:first-child .lat b{color:#FF7A80}
.slc h3{font-size:30px;line-height:1.25}
.slc p{color:var(--text-secondary);max-width:52ch}
.slc .when{color:var(--text-primary)}
.slc .acts2{display:flex;flex-wrap:wrap;gap:10px}
.nxt{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:20px}
.nxt a{display:grid;gap:4px;align-content:start;min-height:96px;padding:16px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);text-decoration:none;color:inherit;transition:border-color .2s,transform .25s cubic-bezier(.16,1,.3,1)}
.nxt a:hover{border-color:var(--brand-base);transform:translateY(-2px)}
.nxt b{font:700 18px/1.35 var(--font-family-display)}
.nxt span{font-size:14px;line-height:1.5;color:var(--text-secondary)}
.soc{display:flex;flex-wrap:wrap;gap:16px 28px;margin-top:20px;align-items:center}
.soc>div{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}
.soc small{font:600 15px/1.4 var(--font-family-body);color:var(--text-secondary)}
@media (min-width:700px){.cl-list{grid-template-columns:repeat(2,1fr)}.cl-list.sh{grid-template-columns:repeat(3,1fr)}.sv{grid-template-columns:repeat(3,1fr)}}
@media (min-width:960px){.nxt{grid-template-columns:repeat(4,1fr);gap:16px}.nxt a{padding:20px}}
@media (min-width:1100px){.cl-list{grid-template-columns:repeat(3,1fr)}.cl-list.sh{grid-template-columns:repeat(5,1fr)}.sv{grid-template-columns:repeat(5,1fr)}}
@media (min-width:960px){.slgrid{grid-template-columns:1fr 1fr;gap:24px}.slc{padding:40px}}
"""   # only /content/ uses these (kept out of the shared CSS so every other page stays small)


def book_backend():
    b = io.open(os.path.join(SITE, "book", "index.html"), encoding="utf-8").read()
    api, key = re.search(r"const API='(https://[a-z0-9.-]+\.supabase\.co/rest/v1/rpc/)'", b), re.search(r"const KEY='([A-Za-z0-9._-]+)'", b)
    if not (api and key):
        die("cannot read the Supabase address / anon key from book/index.html")
    return api.group(1), key.group(1)


CONTENT_JS = r"""<script>
(function(){
var API='@@API@@',KEY='@@KEY@@',PAGE=12,PHONE=matchMedia('(max-width:699px)').matches,FIRST=PHONE?4:PAGE,STEP=PHONE?6:PAGE,KINDS=[['podcast','Podcast'],['video','วิดีโอ'],['short','Shorts']];
var MONTH=['ม.ค.','ก.พ.','มี.ค.','เม.ย.','พ.ค.','มิ.ย.','ก.ค.','ส.ค.','ก.ย.','ต.ค.','พ.ย.','ธ.ค.'];
var status=document.getElementById('cl-status'),lists=document.getElementById('cl-lists'),tabsBox=document.getElementById('cl-tabs'),TH={},CAT={tabs:[],clips:{},desc:{}},cur='all',descBox=document.getElementById('cl-desc');   // TH = clips that have a picture kept on this site (assets/img/yt/manifest.json): w = wide, p = portrait
if(!status||!lists)return;
[].forEach.call(document.querySelectorAll('.lat[data-premiere]'),function(a){var t=Date.parse(a.dataset.premiere),b=a.querySelector('b');if(t&&b&&Date.now()>=t)b.textContent='ตอนล่าสุด'});   // premiere time passed: back to the normal label
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function thDate(iso){var d=new Date(iso);if(isNaN(d))return '';var t=new Date(d.getTime()+7*3600000);return t.getUTCDate()+' '+MONTH[t.getUTCMonth()]+' '+(t.getUTCFullYear()+543)}
function dur(s){if(typeof s!=='number'||!(s>0))return '';if(s<60)return s+' วินาที';var m=Math.round(s/60),h=Math.floor(m/60);return h?h+' ชม.'+(m%60?' '+(m%60)+' นาที':''):m+' นาที'}
async function rpc(args){var ctl=new AbortController(),to=setTimeout(function(){ctl.abort()},15000);
  try{var r=await fetch(API+'web_content_videos',{method:'POST',headers:{apikey:KEY,Authorization:'Bearer '+KEY,'Content-Type':'application/json'},body:JSON.stringify(args),signal:ctl.signal});
    if(!r.ok)throw new Error('http '+r.status);var j=await r.json();if(!j||j.ok!==true||!Array.isArray(j.items))throw new Error('bad answer');return j}
  finally{clearTimeout(to)}}
function play(li,v,btn){
  var short=v.kind==='short',box=el('div','cl-frame'+(short?' short':'')),f=document.createElement('iframe'),msg=el('p','cl-fail','เปิดวิดีโอในหน้านี้ไม่ได้ ');
  var a=el('a','','ดูบน YouTube');a.href='https://www.youtube.com/watch?v='+v.id;a.target='_blank';a.rel='noopener';msg.appendChild(a);msg.hidden=true;
  f.src='https://www.youtube-nocookie.com/embed/'+v.id+'?autoplay=1&rel=0';f.title=v.title;
  f.allow='autoplay; encrypted-media; picture-in-picture';f.referrerPolicy='strict-origin-when-cross-origin';f.setAttribute('allowfullscreen','');
  var t=setTimeout(function(){msg.hidden=false},10000);f.addEventListener('load',function(){clearTimeout(t)});
  box.appendChild(f);box.appendChild(msg);btn.hidden=true;li.classList.add('playing');li.appendChild(box)}
function thumb(v){
  var p=v.kind==='short',box=el('div','cl-th'+(p?' p':''));
  if(TH[v.id]){var im=document.createElement('img');im.src='/assets/img/yt/'+v.id+'.webp';im.width=p?270:480;im.height=p?480:270;im.alt='';im.loading='lazy';im.decoding='async';
    im.addEventListener('error',function(){im.remove();box.classList.add('ph')});box.appendChild(im)}else box.classList.add('ph');
  return box}
function item(v){
  var li=el('li','cl-i');li.appendChild(thumb(v));li.appendChild(el('p','cl-title',v.title));
  var meta=[thDate(v.published_at),dur(v.duration_s)].filter(Boolean).join(' · ');if(meta)li.appendChild(el('p','cl-meta',meta));
  var row=el('div','cl-actions'),btn=null;
  if(v.embeddable!==false){btn=el('button','btn pri sm','เล่นที่นี่');btn.type='button';btn.setAttribute('aria-label','เล่น: '+v.title);btn.addEventListener('click',function(){play(li,v,btn)});row.appendChild(btn)}
  var a=el('a','btn sec sm','ดูบน YouTube');a.href='https://www.youtube.com/watch?v='+v.id;a.target='_blank';a.rel='noopener';row.appendChild(a);li.appendChild(row);return li}
function validItems(j){return j.items.filter(function(v){return v&&typeof v.id==='string'&&/^[A-Za-z0-9_-]{11}$/.test(v.id)&&typeof v.title==='string'&&v.title})}
function catOf(v){return v.kind==='podcast'?'podcast':(CAT.clips[v.id]||'')}   // every Podcast episode is in the Podcast tab; other clips only where content-categories.json puts them
function makeGroup(kind,label){
  var box=el('section','cl-group'),ul=el('ul','cl-list'+(kind==='short'?' sh':'')),more=el('button','btn sec','โหลดเพิ่ม'),note=el('p','cl-note');more.type='button';more.hidden=true;note.hidden=true;
  box.hidden=true;box.appendChild(el('h3','',label));box.appendChild(ul);box.appendChild(more);box.appendChild(note);lists.appendChild(box);
  var g={items:[],cache:{},next:null,done:false,failed:false,shown:FIRST};
  async function page(lim){
    var args={p_limit:lim,p_kind:kind};if(g.next){args.p_before=g.next.before;args.p_before_id=g.next.before_id}
    var j=await rpc(args);validItems(j).forEach(function(v){g.items.push(v)});
    g.next=j.next&&j.next.before&&j.next.before_id?j.next:null;g.done=!g.next}
  g.fill=async function(all){note.hidden=true;
    try{if(!g.items.length&&!g.done)await page(PAGE);while(all&&!g.done)await page(50);g.failed=false}
    catch(e){if(g.items.length){note.textContent='โหลดเพิ่มไม่สำเร็จ ลองกดอีกครั้ง';note.hidden=false}else g.failed=true}}
  g.view=function(){return cur==='all'?g.items:g.items.filter(function(v){return catOf(v)===cur})};
  g.render=function(){var v=g.view(),n=Math.min(g.shown,v.length);ul.textContent='';
    v.slice(0,n).forEach(function(x){ul.appendChild(g.cache[x.id]||(g.cache[x.id]=item(x)))});
    box.hidden=v.length===0;more.hidden=!(n<v.length||(cur==='all'&&!g.done))};
  more.addEventListener('click',async function(){more.disabled=true;g.shown+=STEP;
    if(cur==='all'&&g.shown>g.items.length&&!g.done)await page(PAGE).catch(function(){g.shown-=STEP;note.textContent='โหลดเพิ่มไม่สำเร็จ ลองกดอีกครั้ง';note.hidden=false});
    g.render();more.disabled=false});
  return g}
var groups=KINDS.map(function(k){return makeGroup(k[0],k[1])});
function banner(){status.textContent='';status.removeAttribute('role');
  var failed=groups.some(function(g){return g.failed}),total=groups.reduce(function(n,g){return n+g.view().length},0);
  if(failed){status.setAttribute('role','alert');var b=el('div','cl-err');b.appendChild(el('p','','โหลดรายการคลิปไม่สำเร็จ ตรวจสอบอินเทอร์เน็ตแล้วลองใหม่'));
    var r=el('button','btn sec sm','ลองใหม่');r.type='button';r.addEventListener('click',start);b.appendChild(r);status.appendChild(b);return}
  if(!total&&cur!=='all'){status.appendChild(el('p','cl-note','ยังไม่มีคลิปในหมวดนี้'));return}
  if(!total){var e=el('div','cl-empty');e.appendChild(el('p','','ตอนนี้ยังไม่มีคลิปแสดงที่หน้านี้ ดูคลิปทั้งหมดได้ที่ช่อง YouTube ของ DJ LAB SIAM'));
    var a=el('a','btn pri','ดูคลิปทั้งหมดบน YouTube');a.href='https://www.youtube.com/@DJLABSIAM';a.target='_blank';a.rel='noopener';e.appendChild(a);status.appendChild(e)}}
async function setTab(id){cur=id;var t=typeof CAT.desc[id]==='string'?CAT.desc[id]:'';descBox.textContent=t;descBox.hidden=!t;[].forEach.call(tabsBox.children,function(b){b.setAttribute('aria-pressed',b.dataset.tab===id?'true':'false')});
  if(id!=='all'){status.textContent='กำลังโหลดรายการคลิป…';await Promise.all(groups.map(function(g){return g.fill(true)}))}
  if(cur!==id)return;groups.forEach(function(g){g.render()});banner()}
function buildTabs(){
  if(tabsBox.children.length)return;
  var ids={podcast:1};Object.keys(CAT.clips).forEach(function(k){ids[CAT.clips[k]]=1});
  var list=[{id:'all',label:'ทั้งหมด'}].concat((Array.isArray(CAT.tabs)?CAT.tabs:[]).filter(function(t){return t&&typeof t.id==='string'&&/^[a-z0-9-]{1,30}$/.test(t.id)&&typeof t.label==='string'&&ids[t.id]}));
  if(list.length<2){tabsBox.hidden=true;return}
  list.forEach(function(t){var b=el('button','cl-tab',t.label);b.type='button';b.dataset.tab=t.id;b.setAttribute('aria-pressed',t.id==='all'?'true':'false');b.addEventListener('click',function(){setTab(t.id)});tabsBox.appendChild(b)})}
function goTab(e){var a=e.target.closest&&e.target.closest('[data-tab-go]');if(!a)return;var b=[].filter.call(tabsBox.children,function(x){return x.dataset.tab===a.dataset.tabGo})[0];if(!b)return;
  e.preventDefault();setTab(a.dataset.tabGo);document.getElementById('clips').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});b.focus({preventScroll:true})}
async function pics(){try{var r=await fetch('/assets/img/yt/manifest.json');if(r.ok){var j=await r.json();if(j&&j.ids&&typeof j.ids==='object')TH=j.ids}}catch(e){}}
async function cats(){try{var r=await fetch('/data/content-categories.json');if(r.ok){var j=await r.json();if(j&&typeof j.clips==='object'&&j.clips)CAT={tabs:j.tabs,clips:j.clips,desc:(j.descriptions&&typeof j.descriptions==='object')?j.descriptions:{}}}}catch(e){}}
async function start(){status.removeAttribute('role');status.textContent='กำลังโหลดรายการคลิป…';await Promise.all([pics(),cats()]);buildTabs();
  await Promise.all(groups.filter(function(g){return !g.items.length}).map(function(g){return g.fill(false)}));
  groups.forEach(function(g){g.render()});banner()}
document.addEventListener('click',goTab);
start();
})();
</script>
"""


CONTENT_NOTE = ('<details class="fc-priv"><summary>ข้อมูลความเป็นส่วนตัวของหน้านี้</summary>'
                '<p>รายการคลิปดึงจากฐานข้อมูลของร้านบน Supabase เมื่อเปิดหน้านี้ Supabase จะได้รับข้อมูลทางเทคนิคของคุณ เช่น หมายเลข IP และชนิดเบราว์เซอร์ '
                'ก่อนกดเล่น หน้านี้ไม่เรียกข้อมูลใดจาก YouTube เมื่อกด "เล่นที่นี่" เบราว์เซอร์ของคุณจะเชื่อมต่อกับ YouTube (Google) เพื่อแสดงวิดีโอ โดยใช้โหมดความเป็นส่วนตัวขั้นสูง (youtube-nocookie.com) '
                'Google อาจเก็บข้อมูลการใช้งานตามนโยบายของ Google ร้านไม่ได้รับข้อมูลนั้น · <a href="/privacy.html">นโยบายความเป็นส่วนตัวของร้าน</a></p></details>')


NEXT_TILES = [("คอร์สเรียน", "/courses/", "คอร์ส DJ ตัวต่อตัวกับทีมครู DJ LAB SIAM"),
              ("SHOP", "/shop/", "อุปกรณ์ DJ จากแบรนด์ที่เราเป็นตัวแทนจำหน่าย"),
              ("เกม", "/game/", "ฝึกต่อสายเครื่องเสียง DJ ผ่านเกม Signal Flow"),
              ("สมาชิก", "/member/", "เข้าสู่ระบบสมาชิก DJ LAB SIAM")]   # equal weight, no prices or figures typed here


def content_page():
    cards = ""
    for p in PROGRAMS:
        inner = f'<h3>{E(p["name"])}</h3>'
        if p.get("when"):
            inner += f'<p class="when"><b>{E(p["when"])}</b></p>'
        pod = p["name"] == "DJ LAB Podcast"
        desc = p.get("desc") or (CONTENT_CATS.get("podcast_desc", "") if pod else "")   # Podcast text comes from the content team's file, never typed here
        if desc:
            inner += f'<p>{E(desc)}</p>'
        if pod and PODCAST_EPS:   # latest episode, big: the first cover of data/podcast-episodes.json (newest first)
            ep = PODCAST_EPS[0]
            lab, prem = "ตอนล่าสุด", ""   # an episode with a future "premiere" (ISO time with +07:00) is "ตอนใหม่ · ฉาย …" until then; the page script flips it back at that moment
            try:
                pt = datetime.datetime.fromisoformat(ep["premiere"]) if ep.get("premiere") else None
            except ValueError:
                pt = None
            if pt and pt.tzinfo and pt > datetime.datetime.now(datetime.timezone.utc):
                lab, prem = f'ตอนใหม่ · ฉาย {pt.day} {["ม.ค.","ก.พ.","มี.ค.","เม.ย.","พ.ค.","มิ.ย.","ก.ค.","ส.ค.","ก.ย.","ต.ค.","พ.ย.","ธ.ค."][pt.month - 1]} {pt:%H:%M} น.', f' data-premiere="{E(ep["premiere"])}"'
            im = f'<img src="/assets/img/podcast/{E(ep["img"])}" width="960" height="540" alt="{E(ep["alt"])}" loading="lazy" decoding="async">'
            inner += (f'<a class="lat"{prem} href="https://www.youtube.com/watch?v={E(ep["yt"])}" target="_blank" rel="noopener">{im}<b>{lab}</b></a>'
                      if re.fullmatch(r"[A-Za-z0-9_-]{11}", ep.get("yt") or "") else f'<div class="lat"{prem}>{im}<b>{lab}</b></div>')
        if not pod and SUNDAY:   # newest Sunday Live cover (first of data/sunday-covers.json): fills the card like the Podcast's latest cover
            sc = SUNDAY[0]
            inner += (f'<div class="lat"><img src="/assets/img/sunday/{E(sc["img"])}" width="960" height="540" alt="{E(sc["alt"])}" loading="lazy" decoding="async"><b>ตอนล่าสุด</b></div>')
        if p.get("link"):
            btns = f'<a class="btn pri" href="{E(p["link"])}" target="_blank" rel="noopener">{E(p.get("link_label", "ดูรายการ"))} {ic("ext", 18)}</a>'
            if not pod:   # stays on this page: opens the Sunday Live tab of the clip list below (plain #clips link when JavaScript is off)
                btns += '<a class="btn sec" href="#clips" data-tab-go="sunday-live">ดูย้อนหลัง</a>'
            if p["name"] == "DJ LAB Podcast":   # Spotify belongs to the Podcast, not to the page hero
                btns += "".join(f'<a class="btn sec" href="{E(x["url"])}" target="_blank" rel="noopener">{E(x["label"])} {ic("ext", 18)}</a>' for x in LISTEN if "spotify" in x["url"])
            inner += f'<div class="acts2">{btns}</div>'
        cards += f'<div class="slc" id="{"podcast" if pod else "sunday-live"}">{inner}</div>'
    listen = '<a class="btn pri" href="#sunday-live">Sunday Live</a><a class="btn sec" href="#podcast">DJ LAB Podcast</a><a class="btn sec" href="#clips">คลิปล่าสุด</a>'
    sv = ""
    for it in SUNDAY:   # past Sunday Live covers (the home page's 15); only the ones that have a YouTube id are links
        im = f'<img src="/assets/img/sunday/{E(it["img"])}" width="960" height="540" alt="{E(it["alt"])}" loading="lazy" decoding="async">'
        sv += (f'<li><a href="https://www.youtube.com/watch?v={E(it["yt"])}" target="_blank" rel="noopener">{im}</a></li>'
               if re.fullmatch(r"[A-Za-z0-9_-]{11}", it.get("yt") or "") else f'<li><span class="sv-i">{im}</span></li>')
    sv = f'<section id="sunday-covers"><h2>Sunday Live ที่ผ่านมา</h2><ul class="sv">{sv}</ul></section>' if sv else ""
    api, key = book_backend()
    nxt = "".join(f'<a href="{h}"><b>{t}</b><span>{d}</span></a>' for t, h, d in NEXT_TILES)
    soc = (f'<div class="soc"><div><a class="btn sec" href="https://www.facebook.com/PioneerDjLabSiam/" target="_blank" rel="noopener">Facebook {ic("ext", 18)}</a><small>44K+ ผู้ติดตาม Facebook</small></div>'
           f'<div><a class="btn sec" href="https://www.instagram.com/djlabsiam/" target="_blank" rel="noopener">Instagram {ic("ext", 18)}</a></div></div>')
    body = (f'<section class="hero">{GEAR_HERO}<h1>วิดีโอและรายการจาก DJ LAB SIAM</h1>'
            f'<p class="lede">เทคนิค อุปกรณ์ และเรื่องราววงการ DJ จากทีมงานที่เป็น DJ จริง</p><div class="listen">{listen}</div></section>'
            f'<section><h2>รายการประจำ</h2><div class="slgrid">{cards}</div></section>{sv}'
            f'<section id="clips"><h2>คลิปล่าสุด</h2><div id="cl-tabs" class="cl-tabs" role="group" aria-label="หมวดคลิป"></div><p id="cl-desc" class="cl-note" hidden></p><div id="cl-status" aria-live="polite"></div><div id="cl-lists"></div>'
            f'<noscript><p class="lede2">ต้องเปิด JavaScript เพื่อดูรายการคลิปในหน้านี้ หรือ <a href="https://www.youtube.com/@DJLABSIAM" target="_blank" rel="noopener">ดูคลิปทั้งหมดที่ช่อง YouTube</a></p></noscript>{CONTENT_NOTE}</section>'
            f'<section id="next"><h2>ดูต่อที่ DJ LAB SIAM</h2><div class="nxt">{nxt}</div></section>'
            f'<section id="follow"><h2>ติดตามเรา</h2>{soc}</section>')
    return shell("/content/", "คอนเทนต์ — Sunday Live, Podcast และคลิปจาก DJ LAB SIAM", "รวมรายการประจำและคลิปจากทีม DJ LAB SIAM: Sunday Live ทุกวันอาทิตย์ 18:30 น. ทาง Facebook Page, DJ LAB Podcast ทุกวันพฤหัส 18:00 น. ทางช่อง YouTube พร้อมคลิปเทคนิค อุปกรณ์ และเรื่องราววงการ DJ", body, active="content",
                 script=CONTENT_JS.replace("@@API@@", api).replace("@@KEY@@", key), css_extra=CONTENT_CSS)


# ───────── /news/sync-2026/ (one stand-alone report page · photos and video are in news/sync-2026/, credited to Mahajak / AlphaTheta) ─────────
NEWS_CSS = r"""
.nw-ended{display:flex;flex-wrap:wrap;align-items:center;gap:12px 20px;margin-bottom:20px;padding:14px 18px;background:#FFF3C4;border:1px solid #E0B93A;border-radius:var(--radius-md)}
.nw-meta{margin:20px 0 0;padding:0;list-style:none;display:grid;gap:8px;max-width:560px}
.nw-meta li{display:grid;grid-template-columns:96px 1fr;gap:12px;padding:12px 16px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md)}
.nw-meta b{font:700 15px/1.5 var(--font-family-display);color:var(--brand-base)}
.nw-body{max-width:68ch}
.nw-body p{margin:16px 0 0}
.nw-quote{margin:24px 0 0;padding:16px 20px;border-left:4px solid var(--brand-base);background:var(--lab-tint);border-radius:var(--radius-sm);font:700 20px/1.5 var(--font-family-display)}
.nw-media{display:grid;gap:20px;margin-top:20px}
.nw-media figure{margin:0}
.nw-media img,.nw-media video{display:block;width:100%;height:auto;border-radius:var(--radius-md);border:1px solid var(--lab-line);background:var(--lab-tint)}
.nw-media figcaption{margin-top:8px;font-size:15px;color:var(--text-secondary)}
.nw-vid{max-width:340px}
.nw-gal{display:grid;grid-template-columns:1fr;gap:16px}
.nw-cta{display:flex;flex-wrap:wrap;gap:12px;margin-top:20px}
@media (min-width:720px){.nw-gal{grid-template-columns:1fr 1fr}.nw-gal .wide{grid-column:1/-1}.nw-media.two{grid-template-columns:340px 1fr;align-items:start}}
"""
NEWS_PHOTOS = [   # file in news/sync-2026/, width, height, alt, caption (no names of the people in the pictures)
    ("booth.webp", 1600, 1067, "โต๊ะ AlphaTheta ในงาน มีมอนิเตอร์สปีกเกอร์ แท็บเล็ต และ DJ Controller วางบนโต๊ะ", "บูธ Workshop ที่ Siam Square One ใช้อุปกรณ์มาตรฐาน AlphaTheta / Pioneer DJ ของจริง"),
    ("controller-flx2.webp", 1200, 800, "DJ Controller ขนาดกะทัดรัดวางข้างหูฟัง มองจากด้านบน", "DJ Controller ที่ให้ลองมิกซ์ในงาน"),
    ("controller-flx4.webp", 1200, 800, "DJ Controller สองดาดฟ้า มีแพดและมิกเซอร์ วางข้างหูฟังและสปีกเกอร์", "อีกรุ่นที่เปิดให้ลองเล่นในงาน"),
    ("instructor.webp", 1200, 800, "ผู้ร่วมงานและทีมงานหน้าโต๊ะ Workshop ที่มี DJ Controller และแล็ปท็อป", "บรรยากาศหน้าโต๊ะ Workshop"),
    ("staff.webp", 1200, 800, "คนยืนข้างโต๊ะที่มี DJ Controller และแล็ปท็อป ในงาน", "บรรยากาศในงานวันที่ 8 พ.ย."),
    ("tote.webp", 1200, 800, "สองคนยืนถือกระดาษพิมพ์ลายโครง DJ Controller ที่งาน", "บรรยากาศในงานวันที่ 8 พ.ย."),
]


def news_page():
    ph = "".join(f'<figure{" class=wide" if i == 0 else ""}><img src="/news/sync-2026/{f}" width="{w}" height="{h}" alt="{E(alt)}" loading="{"eager" if i == 0 else "lazy"}" decoding="async"><figcaption>{E(cap)}</figcaption></figure>'
                 for i, (f, w, h, alt, cap) in enumerate(NEWS_PHOTOS))
    body = ('<section class="hero"><div class="nw-ended" role="note"><p><b>กิจกรรมจบแล้ว</b> เมื่อ 8 พฤศจิกายน 2569</p>'
            + line_btn("สนใจคอร์สเรียน DJ", "ถามเรื่องคอร์สเรียนทาง LINE") +
            '</div><h1>เปิด SYNC! ลองมิกซ์เพลงครั้งแรกในชีวิตด้วย DJ Controller</h1>'
            '<p class="lede">วันที่ 7–8 พฤศจิกายน 2569 DJ LAB SIAM ร่วมกับ AlphaTheta และมหาจักร จัดกิจกรรม "เปิด SYNC!" ให้ทุกคนมาทดลองมิกซ์เพลงด้วย DJ Controller เป็นครั้งแรก ที่ Siam Square One ทางลาดหน้า Shop FILA</p>'
            '<ul class="nw-meta"><li><b>วันที่</b><span>7–8 พฤศจิกายน 2569</span></li><li><b>เวลา</b><span>15:00–19:00 น.</span></li>'
            '<li><b>สถานที่</b><span>Siam Square One ทางลาดหน้า Shop FILA</span></li><li><b>ค่าเข้าร่วม</b><span>ฟรี ไม่มีค่าใช้จ่าย</span></li></ul></section>'
            '<section class="nw-body"><h2>กิจกรรมนี้คืออะไร</h2>'
            '<p>Workshop ทดลองเล่น DJ Controller รุ่น DDJ-FLX2 และ DDJ-FLX4 ใช้อุปกรณ์มาตรฐาน AlphaTheta / Pioneer DJ ของจริง มี Staff และ DJ Instructor คอยแนะนำทีละสเต็ป ร่วมได้ทุกคน ไม่ต้องมีพื้นฐานมาก่อน</p>'
            '<p class="nw-quote">"ไม่เคยจับ DJ Controller มาก่อนก็เล่นได้ใน 10 นาที!"</p>'
            '<p>กิจกรรมออกแบบมาสำหรับผู้เริ่มต้นและคนรุ่นใหม่ที่สนใจลองสิ่งใหม่ๆ ใครที่สนใจการมิกซ์เพลงแต่ยังไม่เคยแตะเครื่อง สอบถามคอร์สเรียนได้ทาง LINE</p></section>'
            '<section><h2>ภาพและคลิปจากงาน</h2><div class="nw-media two"><figure class="nw-vid">'
            '<video controls preload="none" playsinline poster="/news/sync-2026/workshop-poster.jpg" width="540" height="960"><source src="/news/sync-2026/workshop.mp4" type="video/mp4"></video>'
            '<figcaption>คลิป AlphaTheta X DJ Lab Workshop (35 วินาที) · วิดีโอ: Mahajak / AlphaTheta</figcaption></figure>'
            f'<div class="nw-gal">{ph}</div></div>'
            '<p class="cl-note">ภาพ: Mahajak / AlphaTheta · ภาพถ่ายวันที่ 8 พฤศจิกายน 2569</p></section>'
            '<section><h2>อยากเริ่มเล่น DJ ต่อ</h2><p class="lede">DJ LAB SIAM เป็นตัวแทนจำหน่ายอุปกรณ์ DJ อย่างเป็นทางการ โรงเรียนสอน DJ และห้องซ้อม ที่ Lido Connect ชั้น 2 สยามสแควร์ ซอย 3 เปิดทุกวัน 12:00–20:00 น.</p>'
            '<div class="nw-cta"><a class="btn pri" href="/courses/">ดูคอร์สเรียน</a><a class="btn sec" href="/book/">จองห้องซ้อม</a></div></section>')
    ld = [{"@context": "https://schema.org", "@type": "NewsArticle", "headline": "เปิด SYNC! ลองมิกซ์เพลงครั้งแรกในชีวิตด้วย DJ Controller",
           "datePublished": "2026-11-12", "inLanguage": "th", "image": [f"{ORIGIN}/news/sync-2026/booth.webp"],
           "author": {"@type": "Organization", "name": "DJ LAB SIAM"}, "publisher": {"@type": "Organization", "name": "DJ LAB SIAM"},
           "mainEntityOfPage": f"{ORIGIN}/news/sync-2026/"}]
    return shell("/news/sync-2026/", "เปิด SYNC! ลองมิกซ์เพลงครั้งแรกด้วย DJ Controller — DJ LAB SIAM x AlphaTheta",
                 "กิจกรรมฟรี 7–8 พ.ย. 2569 ที่ Siam Square One ทดลองมิกซ์เพลงด้วย DJ Controller DDJ-FLX2 และ DDJ-FLX4 มี DJ Instructor แนะนำทีละสเต็ป ไม่ต้องมีพื้นฐาน",
                 body, ld=ld, css_extra=NEWS_CSS, line_msg="สนใจคอร์สเรียน DJ")


# ───────── / (home) ─────────
HOME_CSS = r"""
.hhero{display:grid;gap:36px;align-items:center}
.hhero h1{font-size:40px;line-height:1.3;max-width:15ch}
.hbadge{display:inline-flex;gap:8px;align-items:center;background:var(--lab-tint);color:#981C21;padding:8px 14px;border-radius:var(--radius-pill);font:600 14px/1.4 var(--font-family-body);margin-bottom:18px}
.hbadge i{width:8px;height:8px;border-radius:50%;background:var(--brand-base);display:block}
.hphoto{position:relative}
.hphoto .ph{border-radius:var(--radius-lg);overflow:hidden;aspect-ratio:4/3;background:#222;box-shadow:0 30px 60px rgba(15,15,15,.18);transform:rotate(1.2deg)}
.hphoto .ph img{width:100%;height:100%;object-fit:cover}
.htag{position:absolute;z-index:3;background:#fff;border-radius:var(--radius-md);padding:10px 16px 10px 34px;box-shadow:0 12px 24px rgba(15,15,15,.18);font:600 15px/1.4 var(--font-family-display)}
.htag::before{content:"";position:absolute;left:12px;top:50%;width:12px;height:12px;margin-top:-6px;border-radius:50%;border:3px solid var(--brand-base);background:#fff}
.htag small{display:block;font:400 13px/1.4 var(--font-family-body);color:var(--text-muted)}
.htag.a{left:-2%;bottom:10%;transform:rotate(-3deg)}
.htag.b{right:-2%;top:-6%;transform:rotate(2.5deg)}
.pgm>section.dm-inv{padding:0}
@media (min-width:960px){
  .pgm>.hero.dm{padding-right:0}
}
.rackband.lt{padding:32px 0 0}
.rackband.lt .rack *{stroke:#0F0F0F;fill:#fff}
.rackband.lt .rack path{fill:none}
.rackband.lt .rack .rk-g{fill:none}
.rackband.lt .rack .rk-r{stroke:var(--brand-base)}
.rackband.lt .rack .rk-rf{fill:var(--brand-base);stroke:var(--brand-base)}
.hsec h2{font-size:30px}
.hsec .lede{margin-top:10px}
.eqgrid{display:grid;gap:14px;grid-template-columns:repeat(2,1fr);margin-top:28px}
.eq{background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);padding:18px 14px 16px;text-align:center;position:relative}
.eq::before{content:"";position:absolute;left:50%;top:9px;width:12px;height:12px;margin-left:-6px;border-radius:50%;border:2px solid var(--lab-line);background:var(--lab-paper)}
.eq svg{width:100%;max-width:118px;height:auto;margin:10px auto 6px;stroke:var(--text-primary);fill:none;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
.eq svg .r{stroke:var(--brand-base)}
.eq b{display:block;font:700 18px/1.4 var(--font-family-display)}
.hpr{display:grid;gap:22px;align-items:center}
.hpr-t{display:grid;gap:14px;align-content:center}
.hpr-t p{color:var(--text-secondary);max-width:56ch}
.hpr-t .acts{display:flex;flex-wrap:wrap;gap:12px}
.hpr-v{position:relative;aspect-ratio:16/9;border-radius:var(--radius-lg);overflow:hidden;background:#0F0F0F;box-shadow:0 2px 4px rgba(15,15,15,.14),0 10px 20px rgba(15,15,15,.20),0 22px 44px rgba(15,15,15,.30)}
.hpr-v video{display:block;width:100%;height:100%;object-fit:cover}
.hpr-go{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:72px;height:72px;display:grid;place-items:center;border:0;border-radius:50%;background:var(--brand-base);color:#fff;cursor:pointer;box-shadow:0 10px 24px rgba(15,15,15,.3)}
.hpr-go[hidden]{display:none}
.hpr-snd{position:absolute;right:12px;bottom:12px;width:48px;height:48px;display:grid;place-items:center;border:0;border-radius:50%;background:rgba(15,15,15,.72);color:#fff;cursor:pointer}
.hpr-snd:hover{background:rgba(15,15,15,.9)}
.hpr-snd .s-on,.hpr-snd.on .s-off{display:none}
.hpr-snd.on .s-on{display:inline-grid}
.h3d{display:grid;gap:22px;align-items:center}
.h3d-t{display:grid;gap:14px;align-content:center}
.h3d-t p{color:var(--text-secondary);max-width:56ch}
.h3d-t ul{list-style:none;margin:0;padding:0;display:grid;gap:6px;font-weight:600}
.h3d-t li::before{content:"✓ ";color:var(--brand-base)}
.h3d-t .acts{display:flex;flex-wrap:wrap;gap:12px}
.hgm{display:grid;gap:18px}
.hgm-c{display:grid;align-content:start;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-lg);overflow:hidden}
.hgm-c .hgm-v{aspect-ratio:16/9;background:#0F0F0F}
.hgm-v{position:relative}
.hgm-v .cap{position:absolute;left:8px;bottom:8px;max-width:calc(100% - 16px);width:fit-content;font:600 12px/1.4 var(--font-family-body);color:#fff;background:rgba(15,15,15,.72);padding:3px 10px;border-radius:8px}
.hgm-c .in{display:grid;gap:12px;padding:24px;align-content:start}
.hgm-c h2{font-size:26px}
.hgm-c p{color:var(--text-secondary)}
.hgm-c ul{list-style:none;margin:0;padding:0;display:grid;gap:6px;font-weight:600}
.hgm-c li::before{content:"✓ ";color:var(--brand-base)}
.hgm-c .acts{display:flex;flex-wrap:wrap;gap:12px}
.hgm-v>img{display:block;width:100%;height:100%;object-fit:cover}
.h3d-s{position:relative;aspect-ratio:5/3;border-radius:var(--radius-lg);overflow:hidden;border:1px solid var(--lab-line);background-color:#FAF9F6;
  background-image:linear-gradient(rgba(15,15,15,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(15,15,15,.05) 1px,transparent 1px);background-size:20px 20px}
.h3d-s img{width:100%;height:100%;object-fit:contain;padding:3%;mix-blend-mode:multiply}
.h3d-s .btn{position:absolute;left:50%;bottom:16px;transform:translateX(-50%)}
.h3d-s model-viewer{position:absolute;inset:0;width:100%;height:100%;background:linear-gradient(#F4F2EC,#fff)}
.h3d-ar{position:absolute;right:14px;bottom:14px;min-height:48px;padding:0 18px;border:0;border-radius:999px;background:var(--brand-base);color:#fff;font:700 15px/1 var(--font-family-display);cursor:pointer;box-shadow:0 10px 20px rgba(15,15,15,.3)}
.hp-t{display:grid;gap:12px;align-content:center}
.hpod{display:grid;gap:22px;padding:28px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-lg)}
.hpod h2{font-size:30px}
.hpod .tag{font:700 13px/1 var(--font-family-display);letter-spacing:.12em;color:var(--brand-base)}
.hpod p{color:var(--text-secondary);max-width:58ch}
.hpod .acts{display:flex;flex-wrap:wrap;gap:12px}
.hlive{display:grid;gap:18px;padding:28px;background:#0F0F0F;color:#fff;border-radius:var(--radius-lg)}
.hlive h2{font-size:30px}
.hlive p{color:#D8D6CF;max-width:58ch}
.hlive .acts{display:flex;flex-wrap:wrap;gap:12px}
.hlive .btn.sec{background:transparent;border-color:#fff;color:#fff}
.hlive .btn.sec:hover{background:#fff;color:#0F0F0F}
.hlp{display:grid;gap:18px}
.hlp .hlive,.hlp .hpod{grid-template-columns:1fr;align-content:start;align-items:start;padding:28px}
.hl-t{display:grid;gap:18px;align-content:center}
.cov{position:relative;aspect-ratio:16/9;border-radius:var(--radius-md);overflow:hidden;background:#000;box-shadow:0 18px 36px rgba(0,0,0,.45)}
.cov ul{margin:0;padding:0;list-style:none}
.cv{position:absolute;inset:0;opacity:0;transition:opacity .7s ease;pointer-events:none}
.cv.on{opacity:1;pointer-events:auto}
.cv a,.cv img{display:block;width:100%;height:100%}
.cv img{object-fit:cover}
.cv-b{position:absolute;top:calc(50% - 20px);width:40px;height:40px;border-radius:50%;border:0;background:rgba(15,15,15,.62);color:#fff;font:700 24px/1 var(--font-family-display);cursor:pointer}
.cv-b.p{left:8px}.cv-b.n{right:8px}
.cv-n{position:absolute;right:10px;bottom:8px;background:rgba(15,15,15,.7);color:#fff;font:600 12px/1.4 var(--font-family-body);padding:2px 10px;border-radius:999px;font-variant-numeric:tabular-nums}
@media (prefers-reduced-motion:reduce){.cv{transition:none}}
.hvisit{display:grid;gap:20px}
.hvisit .ph{border-radius:var(--radius-lg);overflow:hidden;background:#222;aspect-ratio:16/9}
.hvisit .ph img{width:100%;height:100%;object-fit:cover}
.hvisit dl{display:grid;grid-template-columns:auto 1fr;gap:8px 18px;margin:16px 0 22px}
.hvisit dt{font-weight:700}
.hvisit dd{margin:0}
.hvisit dd a[href^=tel]{display:inline-block;padding:10px 0;margin:-10px 0}   /* phone numbers: tap area ≥44px tall, layout unchanged */
.hbot{display:grid;gap:12px;padding:18px 20px;background:var(--lab-paper);border-radius:var(--radius-md);color:var(--text-secondary);font-size:15px}
.hbot a{font-weight:700;color:var(--text-primary)}
@media (min-width:960px){
  .hhero{grid-template-columns:1.05fr 1fr;gap:64px}
  .hhero h1{font-size:58px;line-height:1.28;max-width:17ch}
  .pgm>.hero.hhero{padding-right:0}
  .eqgrid{grid-template-columns:repeat(6,1fr)}
  .hsec h2{font-size:38px}
  .hlive{grid-template-columns:1.4fr 1fr;align-items:center;padding:44px}
  .hlp{grid-template-columns:1fr 1fr;gap:24px}
  .hlp .hlive{align-content:space-between}
  .hlp .hlive h2,.hlp .hpod h2{font-size:clamp(19px,2vw,30px)}
  .hlp .hl-t{gap:14px}
  .hpr{grid-template-columns:1fr 1.25fr;gap:48px}
  .hpr-v{box-shadow:0 2px 4px rgba(15,15,15,.14),0 14px 28px rgba(15,15,15,.22),0 40px 72px rgba(15,15,15,.34)}
  .h3d{grid-template-columns:1fr 1.25fr;gap:48px}
  .hgm-c{grid-template-columns:1.2fr 1fr}
  .hgm-c .hgm-v{aspect-ratio:auto;min-height:100%}
  .hgm-c .in{align-content:center}
  .hgm-c h2{font-size:30px}
  .hpod{grid-template-columns:1fr 1.2fr;align-items:center;gap:40px;padding:36px}
  .hvisit{grid-template-columns:1.1fr 1fr;gap:56px;align-items:center}
  .hbot{grid-template-columns:repeat(3,auto);justify-content:space-between}
}
"""

HOME_CSS += cdj_demo.CSS

SITE_ORG = {
    "@type": "Organization", "@id": ORIGIN + "/#org", "name": "DJ LAB SIAM", "legalName": "DJ LAB SIAM CO., LTD.", "url": ORIGIN + "/",
    "logo": ORIGIN + "/logo_full.png", "email": "djlabsiam@gmail.com", "telephone": "+66-2-252-5868",
    "sameAs": ["https://www.facebook.com/PioneerDjLabSiam/", "https://www.instagram.com/djlabsiam/", "https://www.youtube.com/@DJLABSIAM",
               "https://www.tiktok.com/@djlabsiam4", "https://discord.gg/VPnxXGuK8z", "https://maps.google.com/?cid=14947686714332238791"],
}
SITE_LOCAL = {
    "@type": ["MusicSchool", "Store"], "@id": ORIGIN + "/#local", "name": "DJ LAB SIAM",
    "description": "โรงเรียนสอน DJ ตัวต่อตัว และตัวแทนจำหน่ายอุปกรณ์ Pioneer DJ / AlphaTheta อย่างเป็นทางการ รวมถึงสายสัญญาณ NEO by OYAIDE",
    "url": ORIGIN + "/", "image": ORIGIN + "/logo_full.png", "telephone": "+66-2-252-5868", "email": "djlabsiam@gmail.com",
    "parentOrganization": {"@id": ORIGIN + "/#org"}, "hasMap": "https://maps.google.com/?cid=14947686714332238791",
    "address": {"@type": "PostalAddress", "streetAddress": "Lido Connect ชั้น 2, Siam Square Soi 3", "addressLocality": "ปทุมวัน",
                "addressRegion": "กรุงเทพมหานคร", "postalCode": "10330", "addressCountry": "TH"},
    "openingHoursSpecification": {"@type": "OpeningHoursSpecification",
                                  "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], "opens": "12:00", "closes": "20:00"},
    "priceRange": "฿฿",
    "brand": [{"@type": "Brand", "name": "Pioneer DJ"}, {"@type": "Brand", "name": "AlphaTheta"}, {"@type": "Brand", "name": "NEO by OYAIDE"}],
}
SITE_WEB = {"@type": "WebSite", "@id": ORIGIN + "/#website", "url": ORIGIN + "/", "name": "DJ LAB SIAM", "inLanguage": "th",
            "publisher": {"@id": ORIGIN + "/#org"}}
COURSE_LD_ID = {"Basic DJ Class": "course-beginner", "Advance DJ Class": "course-intermediate",
                "Basic Scratch Class": "course-turntablism", "Advance Scratch Class": "course-professional"}   # ids kept from the old page so nothing that links to them breaks

EQ_ITEMS = [("player", "CDJ / Player"), ("mixer", "Mixer"), ("controller", "Controller"), ("turntable", "Turntable"),
            ("headphones", "หูฟัง"), ("cable", "สายและอุปกรณ์เสริม")]
EQ_SYMBOLS = (
    '<svg width="0" height="0" style="position:absolute" aria-hidden="true">'
    '<symbol id="e-player" viewBox="0 0 120 90"><rect x="6" y="8" width="108" height="74" rx="10"/><circle cx="60" cy="52" r="22"/><circle class="r" cx="60" cy="52" r="5"/><rect x="30" y="14" width="60" height="12" rx="3"/></symbol>'
    '<symbol id="e-mixer" viewBox="0 0 120 90"><rect x="8" y="6" width="104" height="78" rx="10"/><path d="M30 22v46M52 22v46M74 22v46M96 22v46"/><rect class="r" x="25" y="50" width="10" height="8" rx="2"/><rect x="47" y="34" width="10" height="8" rx="2"/><rect x="69" y="46" width="10" height="8" rx="2"/><rect x="91" y="30" width="10" height="8" rx="2"/></symbol>'
    '<symbol id="e-controller" viewBox="0 0 120 90"><rect x="4" y="14" width="112" height="62" rx="10"/><circle cx="32" cy="46" r="17"/><circle cx="88" cy="46" r="17"/><path d="M52 30h16M52 40h16M52 50h16"/><circle class="r" cx="32" cy="46" r="3"/><circle class="r" cx="88" cy="46" r="3"/></symbol>'
    '<symbol id="e-turntable" viewBox="0 0 120 90"><rect x="8" y="6" width="104" height="78" rx="10"/><circle cx="52" cy="45" r="28"/><circle class="r" cx="52" cy="45" r="5"/><path d="M96 16l-6 36"/><circle cx="96" cy="16" r="4"/></symbol>'
    '<symbol id="e-headphones" viewBox="0 0 120 90"><path d="M22 54V44a38 38 0 0 1 76 0v10"/><rect x="14" y="50" width="20" height="30" rx="8"/><rect class="r" x="86" y="50" width="20" height="30" rx="8"/></symbol>'
    '<symbol id="e-cable" viewBox="0 0 120 90"><path d="M10 28h18v-8h14v16H28v-8M110 62H92v8H78V54h14v8"/><path class="r" d="M42 28c26 0 10 34 36 34"/></symbol>'
    '</svg>')


def home_faq_pairs():
    cfg = load(A.home_faq)
    by_id = {it["id"]: faq_text(it["a"]) for it in FAQ}
    qs = {it["id"]: it["q"] for it in FAQ}
    pairs = [(qs[i], by_id[i]) for i in cfg["ids"]]
    pairs += [(x["q"], x["a"]) for x in cfg["extra"]]
    return pairs


SUNDAY = (load(os.path.join(SITE, "data", "sunday-covers.json")).get("items") or []) if os.path.exists(os.path.join(SITE, "data", "sunday-covers.json")) else []


CONTENT_CATS = load(os.path.join(SITE, "data", "content-categories.json")) if os.path.exists(os.path.join(SITE, "data", "content-categories.json")) else {}
PODCAST_EPS = (load(os.path.join(SITE, "data", "podcast-episodes.json")).get("items") or []) if os.path.exists(os.path.join(SITE, "data", "podcast-episodes.json")) else []


def cover_slider(items=None, folder="sunday", label="ปกรายการและวิดีโอจาก DJ LAB SIAM"):
    items = SUNDAY if items is None else items
    if not items:
        return ""
    sl = ""
    for k, it in enumerate(items):
        img = (f'<img src="/assets/img/{folder}/{E(it["img"])}" width="960" height="540" alt="{E(it["alt"])}"'
               + (' fetchpriority="low" loading="lazy"' if k else ' loading="lazy"') + ' decoding="async">')
        if it.get("yt") and re.fullmatch(r"[A-Za-z0-9_-]{11}", it["yt"]):
            img = f'<a href="https://www.youtube.com/watch?v={it["yt"]}" target="_blank" rel="noopener" tabindex="-1">{img}</a>'
        sl += f'<li class="cv{" on" if k == 0 else ""}">{img}</li>'
    return (f'<div class="cov" role="group" aria-roledescription="carousel" aria-label="{E(label)}"><ul>{sl}</ul>'
            f'<button type="button" class="cv-b p" aria-label="ปกก่อนหน้า">‹</button><button type="button" class="cv-b n" aria-label="ปกถัดไป">›</button>'
            f'<div class="cv-n" aria-live="off"><span class="cv-i">1</span> / {len(items)}</div></div>')


COV_JS = """<script>
[].forEach.call(document.querySelectorAll('.cov'),function(c){var L=[].slice.call(c.querySelectorAll('.cv')),i=0,n=c.querySelector('.cv-i'),t=null,
rm=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
function go(k){L[i].classList.remove('on');i=(k+L.length)%L.length;L[i].classList.add('on');n.textContent=i+1;
  var a=L[i].querySelector('a');L.forEach(function(x){var q=x.querySelector('a');if(q)q.tabIndex=x===L[i]?0:-1})}
function auto(){stop();if(!rm)t=setInterval(function(){go(i+1)},4200)}function stop(){if(t){clearInterval(t);t=null}}
c.querySelector('.cv-b.p').addEventListener('click',function(){go(i-1);auto()});c.querySelector('.cv-b.n').addEventListener('click',function(){go(i+1);auto()});
c.addEventListener('mouseenter',stop);c.addEventListener('mouseleave',auto);c.addEventListener('focusin',stop);c.addEventListener('focusout',auto);
var sx=null;c.addEventListener('touchstart',function(e){sx=e.touches[0].clientX;stop()},{passive:true});
c.addEventListener('touchend',function(e){if(sx===null)return;var d=e.changedTouches[0].clientX-sx;if(Math.abs(d)>40)go(i+(d<0?1:-1));sx=null;auto()});
if('IntersectionObserver' in window)new IntersectionObserver(function(e){e[0].isIntersecting?auto():stop()}).observe(c);else auto()});
</script>"""


H3D_JS = """<script>
(function(){var b=document.getElementById('h3d-go');if(!b)return;
b.addEventListener('click',function(){var s=document.getElementById('h3d-s'),sc=document.createElement('script');sc.type='module';sc.src='/assets/vendor/model-viewer.min.js';document.head.appendChild(sc);
var v=document.createElement('model-viewer');v.setAttribute('src','@@M3@@b919dcc5-187e-4d4c-b3d8-b4b9d3b084d1.glb');v.setAttribute('alt','โมเดล 3 มิติของ DDJ-FLX4');
['camera-controls','auto-rotate','ar'].forEach(function(a){v.setAttribute(a,'')});v.setAttribute('shadow-intensity','1');v.setAttribute('camera-orbit','-30deg 70deg 85%');
v.setAttribute('ar-modes','webxr scene-viewer quick-look');v.setAttribute('ar-scale','fixed');v.setAttribute('ar-placement','floor');
var a=document.createElement('button');a.type='button';a.slot='ar-button';a.className='h3d-ar';a.textContent='วางเครื่องในห้องของคุณ (AR)';v.appendChild(a);
v.addEventListener('error',function(){v.remove();b.hidden=false;b.textContent='เปิดดู 3D ที่ SHOP';b.onclick=function(){location.href='/shop/'}});
b.hidden=true;s.appendChild(v)})})();
</script>"""


EQUIP_MSG = "สนใจอุปกรณ์ DJ ของ DJ LAB SIAM"   # equipment-only pre-filled LINE message (courses use their own per-course message)


PRACTICE_VIDEO = "/assets/video/practice-room-fast.mp4"
PRACTICE_POSTER = "/assets/video/practice-room.webp"
PRACTICE_JS = """<script>
(function(){var v=document.getElementById('pr-v'),b=document.getElementById('pr-go'),m=document.getElementById('pr-snd');if(!v||!b)return;
var rm=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
function snd(){if(!m)return;var on=!v.muted;m.setAttribute('aria-pressed',on?'true':'false');m.setAttribute('aria-label',on?'ปิดเสียงวิดีโอ':'เปิดเสียงวิดีโอ');m.classList.toggle('on',on)}
function play(){var p=v.play();if(p&&p.catch)p.catch(function(){b.hidden=false})}
v.muted=true;snd();
if(m)m.addEventListener('click',function(){v.muted=!v.muted;snd()});
b.addEventListener('click',play);
v.addEventListener('play',function(){b.hidden=true});v.addEventListener('pause',function(){if(!v.ended)b.hidden=false});
if(rm){v.loop=false;b.hidden=false}
else if('IntersectionObserver' in window)new IntersectionObserver(function(e){if(e[0].isIntersecting){v.muted=true;snd();play()}else v.pause()}).observe(v);
else b.hidden=false})();
</script>"""


def practice_html():
    """Practice-room section: text + landscape video on one row. No prices/hours/opening times here - those live in the booking system and FAQ."""
    return (f'<section class="hsec" id="practice" aria-labelledby="pr-h"><div class="hpr"><div class="hpr-t"><h2 id="pr-h">ห้องซ้อม DJ</h2>'
            f'<p>ห้องซ้อมของ DJ LAB SIAM ที่ Lido Connect สยามสแควร์ จองผ่านเว็บได้เลย เลือกวัน เวลา และ Set up ที่ต้องการได้ที่หน้าจองห้อง</p>'
            f'<div class="acts"><a class="btn pri" href="/book/">จองห้องซ้อม</a></div></div>'
            f'<div class="hpr-v"><video id="pr-v" muted loop playsinline preload="none" poster="{PRACTICE_POSTER}" width="1280" height="720" aria-label="วิดีโอแนะนำห้องซ้อม DJ ของ DJ LAB SIAM">'
            f'<source src="{PRACTICE_VIDEO}" type="video/mp4"></video>'
            f'<button type="button" class="hpr-go" id="pr-go" hidden aria-label="เล่นวิดีโอห้องซ้อม">{ic("play", 30)}</button>'
            f'<button type="button" class="hpr-snd" id="pr-snd" aria-pressed="false" aria-label="เปิดเสียงวิดีโอ"><span class="s-off">{ic("mute", 22)}</span><span class="s-on">{ic("vol", 22)}</span></button></div></div></section>')


def news_card_html():
    """Home page news card: the latest report (/news/sync-2026/), picture only - the clip is on the report page (nothing is preloaded here)."""
    return ('<section class="hsec" id="news" aria-labelledby="nw-h"><div class="hgm"><article class="hgm-c"><div class="hgm-v">'
            '<img src="/news/sync-2026/booth-800.webp" width="800" height="534" alt="โต๊ะ AlphaTheta ในงาน มีมอนิเตอร์สปีกเกอร์ แท็บเล็ต และ DJ Controller วางบนโต๊ะ" loading="lazy" decoding="async"></div>'
            '<div class="in"><span class="tag">กิจกรรมจบแล้ว</span><h2 id="nw-h">เปิด SYNC! ลองมิกซ์เพลงครั้งแรกในชีวิตด้วย DJ Controller</h2>'
            '<p>กิจกรรมฟรีวันที่ 7–8 พฤศจิกายน 2569 ที่ Siam Square One ทางลาดหน้า Shop FILA ไม่ต้องมีพื้นฐาน มี Staff และ DJ Instructor แนะนำทีละสเต็ป</p>'
            '<div class="acts"><a class="btn pri" href="/news/sync-2026/">ดูภาพและคลิปจากงาน</a></div>'
            '<small>ภาพ: Mahajak / AlphaTheta</small></div></article></div></section>')


# phone home: the models in the swipe window (id in web_products · name · kind). Price, picture and "still sold" are read live in the browser (assets/js/mobile.js)
PHONE_STAGE = [("b919dcc5-187e-4d4c-b3d8-b4b9d3b084d1", "DDJ-FLX4", "คอนโทรลเลอร์"), ("04c99524-8959-4da3-af6d-103bbeb3e0bb", "XDJ-RX3", "ออลอินวัน"),
               ("0f12f126-ee2f-453a-bf27-b7dcc5fa4621", "CDJ-3000X", "เครื่องเล่น CDJ"), ("4f5868b2-a84b-4f40-99d1-0eb33c5ed82a", "DJM-S11", "มิกเซอร์"),
               ("1d019775-4c8c-4b0b-9ecc-d95bc3f042bb", "DDJ-REV7", "คอนโทรลเลอร์"), ("2919303e-11da-4495-a94e-fb3944963161", "HDJ-X7K", "หูฟัง")]
PHONE_CATS = (("controller", "คอนโทรลเลอร์"), ("all-in-one", "ออลอินวัน"), ("player", "CDJ"), ("mixer", "มิกเซอร์"),
              ("turntable", "เทิร์นเทเบิล"), ("headphones", "หูฟัง"), ("speaker", "ลำโพง"), ("accessory", "อุปกรณ์เสริม"))
PHONE_COURSE_LINE = {"Basic DJ Class": "เริ่มจากศูนย์ แม้ไม่เคยจับเครื่อง", "Advance DJ Class": "เล่นเป็นแล้ว อยากไปต่อ",
                     "Basic Scratch Class": "เริ่มสแครช Controller / CDJ / Turntable", "Advance Scratch Class": "สแครชขั้นต่อไป บนเทิร์นเทเบิล"}
# teacher cut-outs on one eye line: (scale, eye x, eye y, left and right edge of the body) measured on the 320x400 picture
PHONE_FACE = {"Zlex": (1.15, 160, 90, 56, 265), "Leonie": (1.12, 180, 108, 7, 313), "Nutty": (1.08, 172, 82, 7, 313),
              "Tibass": (1.08, 168, 90, 7, 313), "Maniac": (1.10, 170, 104, 7, 313), "Alldayz": (1.32, 126, 125, 22, 297)}


def phone_teacher(name):
    s, ex, ey, x0, x1 = PHONE_FACE.get(name, (1.1, 160, 100, 56, 265))
    left = 160 - ex * s
    if x1 - x0 > 250:   # body touches the sides of the cut-out: keep those straight edges outside the card
        left = min(-x0 * s, max(320 - x1 * s, left))
    return (f'<li><img src="/assets/img/teacher-{slug(name)}-cut-640.webp" width="640" height="800" alt="ครู {E(name)}" loading="lazy" decoding="async" '
            f'style="width:{s * 100:.1f}%;left:{left / 3.2:.1f}%;top:{(132 - ey * s) / 4:.1f}%"><span>{E(name)}</span></li>')


def home_phone_html():
    """Phone home (≤760px, owner's mock-up A, 8 Dec 2026): shop first (swipe window, categories, promotions), then courses, teachers, questions, practice room, visit. Hidden on wider screens by mobile.css."""
    basics = [c["title"] for c in COURSES if c["title"].startswith("Basic")]
    if not (SHARED_ALL and FP and basics == PRACTICE_COURSES):
        die("phone home says every basic course has the same total hours and all courses one price, but courses.json no longer does")
    api, key = book_backend()
    origin = re.match(r"https://[a-z0-9.-]+\.supabase\.co", api).group(0)
    slides = "".join(
        f'<article class="mslide" data-id="{i}"><div class="shot"><img width="600" height="441" alt="{E(n)}" decoding="async"></div>'
        f'<div class="meta"><div><h2>{E(n)}</h2><span>{E(k)}</span></div><b></b></div>'
        f'<a class="mbtn line" href="{line_url("สนใจ " + n)}" rel="noopener">ถามรุ่นนี้ทาง LINE</a></article>' for i, n, k in PHONE_STAGE)
    cats = "".join(f'<a href="{A.shop}#c-{k}">{E(t)}</a>' for k, t in PHONE_CATS)
    ep = PODCAST_EPS[0]
    podcast = (f'<a class="mnews" data-pod href="https://youtu.be/{E(ep["yt"])}" target="_blank" rel="noopener"><span class="pic"><img src="/assets/img/podcast/{E(ep["img"])}" width="960" height="540" alt="" loading="lazy" decoding="async"></span>'
               f'<span class="txt"><em>Podcast</em><b>{E(ep["alt"].replace("DJ LAB Podcast ", ""))}</b><small>ออนไลน์แล้วบน YouTube</small><u>ดูตอนนี้ {ic("arrow", 18)}</u></span></a>')
    courses = "".join(
        f'<li><a href="/courses/#{cid(c["title"])}"><img src="/assets/img/course-photo-{cid(c["title"]).replace("-class", "")}-480.webp" width="480" height="320" alt="" loading="lazy" decoding="async">'
        f'<span><b>{E(c["title"])}</b><small>{E(PHONE_COURSE_LINE[c["title"]])}</small></span>{ic("arrow", 18)}</a></li>' for c in COURSES)
    faq = "".join(f'<details><summary>{E(q)}</summary><p>{E(a)}</p></details>' for q, a in FAQ_RENDERED[1:4])
    price = re.search(r"\d[\d,]*", F0["price"]).group(0)
    course_msg = "อยากเริ่มเรียน DJ ที่ DJ LAB SIAM"
    ask = lambda msg, label: f' data-line="{line_url(msg)}" data-label="{label}"'
    shop_bar, course_bar = ask(EQUIP_MSG, "ถามราคา"), ask(course_msg, "ถามคอร์ส")
    return (f'<div class="mhome" data-rest="{origin}/rest/v1/" data-img="{origin}/storage/v1/object/public/product-images/" data-key="{key}">'
            f'<section class="mstagesec" aria-label="สินค้าแนะนำ"{shop_bar}><div class="mstage">{slides}</div><div class="mticks" aria-hidden="true"></div></section>'
            f'<section class="mshelf"{shop_bar}><nav class="mcats" aria-label="หมวดสินค้า">{cats}</nav>'
            f'<a class="mbtn ink" href="{A.shop}">ดูสินค้าและราคาทั้งหมด</a><p class="mnote">ราคาปกติรวม VAT 7% ไม่ใช่ราคาโปรโมชัน</p>'
            f'<h2 class="mnh">โปรโมชั่นและอัปเดต</h2><div class="mfeed" tabindex="0" aria-label="โปรโมชั่นและอัปเดตจากร้าน ปัดเพื่อดูต่อ">{podcast}</div><div class="mticks ft" aria-hidden="true"></div></section>'
            f'<section class="mlearn"{course_bar}><img class="wide" src="/assets/img/course-photo-basic-dj-800.webp" width="800" height="533" alt="มือกำลังหมุนปุ่มบนเครื่อง DJ" loading="lazy" decoding="async">'
            f'<h2>ไม่เคยจับเครื่อง<br>ก็เริ่มได้</h2><p>สอนตัวต่อตัวโดย DJ มืออาชีพ บนอุปกรณ์มาตรฐาน Pioneer DJ/AlphaTheta ยังไม่ต้องมีเครื่องก็เรียนได้</p>'
            f'<p class="fee"><b>{price}</b> บาท ต่อคอร์ส<br><span>คอร์ส {FP["learn"] + FP["practice"]} ชั่วโมง (เรียน+ซ้อม) ทุกคอร์สพื้นฐาน</span></p>'
            f'<ul class="mcourses">{courses}</ul><a class="mbtn red" href="{line_url(course_msg)}" rel="noopener">ถามคอร์สทาง LINE</a></section>'
            f'<section class="mcrew"{course_bar}><h2>สอนโดย DJ มืออาชีพ</h2><ul>{"".join(phone_teacher(t["name"]) for t in TEACHERS)}</ul></section>'
            f'<section class="mfaq"{course_bar}><h2>ก่อนตัดสินใจ</h2>{faq}</section>'
            f'<section class="mroom"><img src="{PRACTICE_POSTER}" width="1280" height="720" alt="ห้องซ้อม DJ ของร้าน" loading="lazy" decoding="async"><div><h2>ห้องซ้อม</h2><p>เลือกวัน เวลา อุปกรณ์ จองผ่านเว็บได้เลย</p><a class="mbtn white" href="/book/">จองห้องซ้อม</a></div></section>'
            f'<section class="mvisit"><h2>มาลองเครื่องจริง<br>ที่สยามสแควร์</h2><img class="wide" src="/assets/img/location-wide.webp" width="1600" height="587" alt="หน้าร้าน DJ LAB SIAM ที่ Lido Connect ชั้น 2" loading="lazy" decoding="async">'
            f'<p>Lido Connect ชั้น 2 สยามสแควร์ ซอย 3<br>เปิดทุกวัน 12:00–20:00</p>'
            f'<div class="two"><a class="mbtn ink" href="https://maps.google.com/?cid=14947686714332238791" target="_blank" rel="noopener">เปิดแผนที่</a><a class="mbtn line" href="tel:0886560464">โทรหาร้าน</a></div></section></div>')


DEMO_SHORT_JS = ("<script>document.getElementById('dm-stick').addEventListener('click',function(){if(matchMedia('(max-height:500px)').matches)"
                 "setTimeout(function(){document.getElementById('dm-deck').scrollIntoView({block:'start',behavior:'instant'})},2600)})</script>" + chr(10))


def demo_page():
    """The CDJ demo on its own page (phones reach it from the home card and the menu)."""
    body = ('<a class="dback" href="/">‹ กลับหน้าแรก</a>' +
            cdj_demo.section_html(line_btn(EQUIP_MSG, "ทัก LINE ถามราคาอุปกรณ์")) +
            cdj_demo.invite_html(line_btn("อยากเริ่มเรียน DJ ที่ DJ LAB SIAM", "ทัก LINE ถามคอร์ส"), len(TEACHERS)))
    return shell("/demo/cdj-3000x/", "ลองเล่น CDJ-3000X — DJ LAB SIAM", "ลองเล่นเครื่อง CDJ-3000X ในหน้าเว็บ เสียบ USB เลือกแนวเพลง แล้วทำตามคำแนะนำ",
                 body, robots="noindex,follow",
                 script=f'<script src="/assets/js/home.js?v={asset_ver("assets/js/home.js")}" defer></script>' + chr(10) + DEMO_SHORT_JS,
                 head_extra=f'<link rel="stylesheet" href="/assets/css/home.css?v={asset_ver("assets/css/home.css")}">' + chr(10))


def home_page():
    live = A.home == "/"
    pairs = home_faq_pairs()
    faq = "".join(f'<details class="q"{" open" if i == 0 else ""}><summary>{E(q)}</summary><p>{E(a)}</p></details>' for i, (q, a) in enumerate(pairs))
    pod = next(x for x in PROGRAMS if x["name"] == "DJ LAB Podcast")
    pod_btns = "".join(f'<a class="btn {"pri" if i == 0 else "sec"}" href="{E(x["url"])}" target="_blank" rel="noopener">{E(x["label"])} {ic("ext", 18)}</a>' for i, x in enumerate(LISTEN))
    body = (
        cdj_demo.section_html(line_btn(EQUIP_MSG, "ทัก LINE ถามราคาอุปกรณ์"), phone=True) + home_phone_html() +
        news_card_html() +
        cdj_demo.invite_html(line_btn("อยากเริ่มเรียน DJ ที่ DJ LAB SIAM", "ทัก LINE ถามคอร์ส"), len(TEACHERS)) +
        practice_html() +
        f'<section class="hsec" id="shop3d"><div class="h3d"><div class="h3d-t"><h2>ดูเครื่องแบบ 3 มิติ แล้ววางในห้องคุณด้วย AR</h2>'
        f'<p>ตัวแทนจำหน่ายอย่างเป็นทางการของ Pioneer DJ, AlphaTheta และ NEO by OYAIDE · จำหน่ายอุปกรณ์ UDG ด้วย · เลือกอุปกรณ์ที่ SHOP แล้วกด "ดู 3D" เพื่อหมุนดูทุกมุม บนมือถือหรือแท็บเล็ตกด AR เพื่อวางเครื่องบนโต๊ะหรือพื้นที่จริงของคุณ เห็นขนาดจริงก่อนตัดสินใจ</p>'
        f'<ul><li>หมุนและซูมดูรายละเอียดเครื่อง</li><li>วางด้วย AR ในห้องหรือสตูดิโอของคุณ</li><li>ดูราคาและสถานะสินค้าในหน้าเดียว</li></ul>'
        f'<div class="acts"><a class="btn pri" href="/shop/">ไปที่ SHOP</a>{line_btn(EQUIP_MSG, "ทัก LINE ถามเรื่องอุปกรณ์", "sec")}</div></div>'
        f'<div class="h3d-s" id="h3d-s"><img src="/assets/img/pc-ddj-flx4.webp" width="640" height="384" alt="Pioneer DJ DDJ-FLX4" loading="lazy" decoding="async">'
        f'<button type="button" class="btn sec" id="h3d-go">ลองหมุน 3D</button></div></div></section>'
        f'<section class="hsec" id="gamemember"><div class="hgm">'
        f'<article class="hgm-c" aria-labelledby="hgm-g"><div class="hgm-v">{game_cover_img("signal-flow", "ภาพจากเกม Signal Flow: โต๊ะดีเจที่ต่อสายสัญญาณครบ มีเครื่องเล่นดีเจ มิกเซอร์ เครื่องเล่นแผ่นเสียง และลำโพง", sizes="(min-width:1200px) 640px, (min-width:960px) 54vw, 100vw")}<span class="cap">ภาพจากตัวเกม · โมเดลจำลองตามสเปก ไม่ใช่รูปสินค้าจริง</span></div><div class="in"><span class="tag">เกม</span><h2 id="hgm-g">เล่นเกม Signal Flow</h2>'
        f'<p>ต่อสายสัญญาณให้ถูกเส้นทางจากต้นทางไปยังเครื่องผสมเสียง เปิดให้เล่นแล้ว</p>'
        f'<ul><li>Phase 1–2 เล่นฟรีทุกคน</li><li>Phase 3 (14 ด่าน) เฉพาะสมาชิก</li><li>Phase 4 ยังไม่เปิดให้เล่น</li></ul>'
        f'<div class="acts"><a class="btn pri" href="/game/">ไปที่หน้าเกม</a></div></div></article>'
        f'</div></section>'
        f'<section class="hsec" id="podcast"><div class="hlp"><div class="hlive"><div class="hl-t"><h2>Sunday Live ทุกวันอาทิตย์ 18:30 น.</h2>'
        f'<p>ไลฟ์สดคุยเรื่อง DJ ทุกมิติ เทคนิค อุปกรณ์ วงการ และตอบคำถามกับทีม DJ LAB SIAM ทาง Facebook Page</p>'
        f'<div class="acts"><a class="btn pri" href="https://www.facebook.com/PioneerDjLabSiam/" target="_blank" rel="noopener">ติดตามบน Facebook {ic("ext", 18)}</a>'
        f'<a class="btn sec" href="/content/">ดูรายการทั้งหมด</a></div></div>{cover_slider()}</div>'
        f'<div class="hpod"><div class="hp-t"><span class="tag">PODCAST</span><h2>{E(pod["name"])}</h2>'
        f'<p>{E(pod["when"])}</p><div class="acts">{pod_btns}</div></div>{cover_slider(PODCAST_EPS, "podcast", "ปกตอนของ DJ LAB Podcast เรียงจากตอนล่าสุด")}</div></div></section>'
        f'<section class="hsec hsec-visit"><div class="hvisit"><div class="ph"><img src="/assets/img/location-wide.webp" width="1600" height="587" alt="หน้าร้าน DJ LAB SIAM ที่ Lido Connect ชั้น 2" loading="lazy" decoding="async"></div>'
        f'<div><h2>แวะมาที่ร้านได้เลย</h2><dl><dt>ที่อยู่</dt><dd>Lido Connect ชั้น 2, Siam Square Soi 3 ปทุมวัน กรุงเทพฯ 10330</dd>'
        f'<dt>เปิด</dt><dd>ทุกวัน 12:00–20:00 น.</dd><dt>โทร</dt><dd><a href="tel:022525868">02-252-5868</a> · <a href="tel:0886560464">088-656-0464</a></dd></dl>'
        f'<div class="cta"><a class="btn pri" href="https://maps.google.com/?cid=14947686714332238791" target="_blank" rel="noopener">เปิดแผนที่ {ic("ext", 18)}</a>'
        f'<a class="btn sec" href="/book/">จองห้องซ้อม</a></div></div></div></section>'
        f'<section class="hsec faq" id="faq"><h2>คำถามที่พบบ่อย</h2><div class="qs">{faq}</div></section>'
        f'<section class="endcta"><h2>อยากได้เครื่อง หรืออยากเริ่มเรียน ทักมาคุยได้เลย</h2><div class="cta">{line_btn("ขอคำแนะนำจาก DJ LAB SIAM", "ทักหา LINE @djlabsiam")}'
        f'<a class="btn sec" href="tel:022525868">{ic("phone", 18)} โทร 02-252-5868</a></div></section>')
    graph = [SITE_ORG, SITE_LOCAL, SITE_WEB]
    ld = [{"@context": "https://schema.org", "@graph": graph},
          {"@context": "https://schema.org", "@type": "FAQPage", "@id": ORIGIN + "/#faqpage",
           "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs]}]
    title = "DJ LAB SIAM — โรงเรียนสอน DJ & Authorized Pioneer DJ Dealer"
    desc = "เรียน DJ จากมืออาชีพตัวจริง ตัวแทนจำหน่ายอุปกรณ์ Pioneer DJ และ AlphaTheta อย่างเป็นทางการ Lido Connect Siam Square"
    # the interactive demo's CSS/JS are large: serve them as cached static files (page HTML stays small), cache-busted by content hash
    js_src = re.sub(r"</?script>", "", cdj_demo.js_html() + COV_JS + PRACTICE_JS + H3D_JS.replace("@@M3@@", re.match(r"https://[a-z0-9.-]+\.supabase\.co", book_backend()[0]).group(0) + "/storage/v1/object/public/product-3d/"))
    css_src = minify_css(HOME_CSS)
    ver = {}
    for rel, txt in (("assets/js/home.js", js_src), ("assets/css/home.css", css_src)):
        fp = os.path.join(A.out, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with io.open(fp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        ver[rel] = hashlib.md5(txt.encode("utf-8")).hexdigest()[:8]
    return shell(A.home, title, desc, body, robots=None if live else "noindex,follow", ld=ld, active="",
                 script="<script>(function(){var m=matchMedia('(max-width:760px)'),done=0;function go(){if(done||m.matches)return;done=1;var s=document.createElement('script');s.src='/assets/js/home.js?v=" + ver["assets/js/home.js"] + "';document.body.appendChild(s)}go();m.addEventListener('change',go)})();</script>" + chr(10) + f'<script src="/assets/js/mobile.js?v={asset_ver("assets/js/mobile.js")}" defer></script>' + chr(10),
                 head_extra='<link rel="stylesheet" href="/assets/css/home.css?v=' + ver["assets/css/home.css"] + '">\n')



# ───────── /shop/ ─────────
SHOP_CSS = r"""
.shead h1{max-width:16ch}
.sbar{display:grid;gap:14px;margin-top:28px}
.schips{display:flex;flex-wrap:wrap;gap:8px}
.schip{min-height:44px;padding:0 16px;border:1.5px solid var(--lab-line);border-radius:var(--radius-pill);background:#fff;font:600 15px/1 var(--font-family-display);cursor:pointer;color:var(--text-primary)}
.schip:hover{border-color:var(--text-primary)}
.schip[aria-pressed="true"]{background:var(--text-primary);color:#fff;border-color:var(--text-primary)}
.stools{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;font-size:15px;color:var(--text-secondary)}
.stools label{display:inline-flex;align-items:center;gap:8px;min-height:44px}
.stools select{min-height:44px;padding:0 12px;border:1.5px solid var(--lab-line);border-radius:var(--radius-sm);background:#fff;font:500 15px var(--font-family-body)}
.stools input[type=checkbox]{width:20px;height:20px;accent-color:var(--brand-base)}
.stools input[type=search]{min-height:44px;width:min(240px,58vw);padding:0 12px;border:1.5px solid var(--lab-line);border-radius:var(--radius-sm);background:#fff;font:500 16px var(--font-family-body)}
.snone{display:grid;gap:12px;justify-items:start;margin-top:14px;padding:16px 18px;border:1px solid var(--lab-line);border-radius:var(--radius-md);background:#fff}
.snone[hidden],#smore[hidden]{display:none}
.scount{margin-top:14px;color:var(--text-secondary);font-size:15px}
.sgrid{display:grid;gap:14px;grid-template-columns:repeat(2,1fr);margin-top:14px}
.pc{background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);overflow:hidden;display:flex;flex-direction:column;transition:transform .35s cubic-bezier(.16,1,.3,1),box-shadow .3s,border-color .2s}
.pc:hover{transform:translateY(-4px);border-color:var(--text-primary);box-shadow:0 16px 28px rgba(15,15,15,.1)}
.pc .art{position:relative;aspect-ratio:4/3;display:grid;place-items:center;overflow:hidden;background-color:#FAF9F6;
  background-image:linear-gradient(rgba(15,15,15,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(15,15,15,.05) 1px,transparent 1px);background-size:20px 20px}
.pc .art img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;padding:12px;mix-blend-mode:multiply}
.pc .art svg{width:56%;height:auto;stroke:var(--text-primary);fill:none;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
.pc .art svg .r{stroke:var(--brand-base)}
.stk{position:absolute;left:10px;top:10px;z-index:2;font:600 13px/1.4 var(--font-family-body);padding:3px 10px;border-radius:var(--radius-pill);background:#fff;box-shadow:0 2px 6px rgba(15,15,15,.14)}
.stk.in{color:var(--status-active-text)}
.stk.out{color:var(--text-muted)}
.pc .b{padding:14px 16px 16px;display:flex;flex-direction:column;gap:2px;flex:1}
.pc .br{font:600 13px/1.4 var(--font-family-body);color:var(--text-muted)}
.pc h3{font-size:18px;line-height:1.35}
.pc h3 a{color:inherit;text-decoration:none}.pc h3 a:hover{text-decoration:underline}
.pc .pr{font:800 22px/1.4 var(--font-family-display);margin-top:2px}
.pc .btn{margin-top:auto;align-self:flex-start}
.pc .bwrap{margin-top:auto;padding-top:10px}
.pc .acts3{display:flex;flex-wrap:wrap;gap:8px;margin-top:auto;padding-top:10px}
.pc .acts3 .btn{margin:0}
.m3{position:fixed;inset:0;z-index:80;display:none;align-items:center;justify-content:center;padding:16px;background:rgba(15,15,15,.72)}
.m3.on{display:flex}
.m3-box{position:relative;width:min(100%,860px);background:#fff;border-radius:var(--radius-lg);overflow:hidden;box-shadow:0 30px 70px rgba(0,0,0,.5)}
.m3-h{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 16px;border-bottom:1px solid var(--lab-line)}
.m3-h b{font:700 18px/1.3 var(--font-family-display)}
.m3-x{min-width:44px;min-height:44px;border:1.5px solid var(--text-primary);border-radius:50%;background:#fff;font:700 20px/1 var(--font-family-display);cursor:pointer}
.m3 model-viewer{display:block;width:100%;height:min(66vh,520px);background:linear-gradient(#F4F2EC,#fff)}
.m3-f{padding:10px 16px 14px;font-size:13px;color:var(--text-secondary)}
.m3-ar{position:absolute;right:14px;bottom:14px;display:inline-flex;align-items:center;gap:8px;min-height:48px;padding:0 18px;border:0;border-radius:999px;background:var(--brand-base);color:#fff;font:700 15px/1 var(--font-family-display);cursor:pointer;box-shadow:0 10px 20px rgba(15,15,15,.3)}
.m3-ar:focus-visible{outline:3px solid #fff;box-shadow:0 0 0 6px var(--text-primary)}
.m3-arh{display:none}
.m3-arh.on{display:block;margin-top:4px}
.m3-st{display:grid;place-items:center;height:min(66vh,520px);color:var(--text-secondary)}
.demo3d{margin-top:28px}
.d3-go{position:relative;display:block;width:100%;padding:0;border:0;background:none;cursor:pointer}
.d3-go img{display:block;width:100%;height:auto;filter:drop-shadow(0 22px 22px rgba(15,15,15,.28));transition:transform .4s cubic-bezier(.16,1,.3,1)}
.d3-go:hover img{transform:translateY(-6px) rotate(-1deg)}
.d3-go:focus-visible{outline:3px solid var(--text-primary);outline-offset:6px;border-radius:12px}
.d3-t{position:absolute;left:50%;bottom:6%;transform:translateX(-50%);white-space:nowrap;background:var(--brand-base);color:#fff;font:700 15px/1 var(--font-family-display);padding:12px 20px;border-radius:999px;box-shadow:0 10px 20px rgba(15,15,15,.3)}
.d3-live{position:relative;aspect-ratio:969/500;border-radius:var(--radius-lg);overflow:hidden;background:linear-gradient(#F4F2EC,#fff);border:1px solid var(--lab-line)}
.d3-live model-viewer{width:100%;height:100%;display:block}
.d3-ar{position:absolute;right:12px;bottom:12px;min-height:44px;padding:0 16px;border:0;border-radius:999px;background:var(--brand-base);color:#fff;font:700 14px/1 var(--font-family-display);cursor:pointer;box-shadow:0 8px 16px rgba(15,15,15,.28)}
.d3-n{margin:8px 0 0;font-size:13px;color:var(--text-muted)}
.m3-box{max-height:calc(100vh - 32px);overflow:auto}
.m3-box.hs model-viewer{height:min(50vh,440px)}
.m3-sw{display:flex;flex-wrap:wrap;gap:8px;padding:10px 16px;border-bottom:1px solid var(--lab-line)}
.m3-si{display:grid;gap:6px;padding:12px 16px;border-top:1px solid var(--lab-line)}
.m3-si[hidden]{display:none}
.m3-sl{font-size:14px;color:var(--text-secondary)}
.m3-st2{font:800 22px/1.3 var(--font-family-display)}
.m3-si .btn{justify-self:start}
.s3d .demo3d{max-width:860px;margin:0 auto}
.snote{margin-top:24px;color:var(--text-secondary);font-size:15px;max-width:70ch}
.serr{padding:16px 18px;border:1px solid var(--brand-base);background:var(--lab-tint);border-radius:var(--radius-md);margin-top:14px}
@media (min-width:960px){.sgrid{grid-template-columns:repeat(4,1fr);gap:18px}.stools{justify-content:flex-start}}
@media (max-width:420px){.sgrid{grid-template-columns:1fr}}
"""

SHOP_JS = r"""<script>
(function(){
var REST='@@REST@@',KEY='@@KEY@@',IMG='@@IMG@@',LINE='https://line.me/R/oaMessage/%40djlabsiam/?',PAGE=24;
var LABEL={player:'CDJ / Player',mixer:'Mixer','all-in-one':'All-in-one',controller:'Controller',turntable:'Turntable',headphones:'หูฟัง',speaker:'ลำโพง',cable:'สาย',accessory:'อุปกรณ์เสริม'};
var CATMAP={'cdj':'player','เครื่องเล่น':'player','มิกซ์เซอร์':'mixer','mixer':'mixer','all in one':'all-in-one','คอนโทลเลอร์':'controller','คอนโทรลเลอร์':'controller','midi':'controller','หูฟัง':'headphones','ลำโพง':'speaker','cable':'cable','deck cover':'accessory','flash drive':'accessory'};
var PAGES=@@PAGES@@,LOCAL3D=@@LOCAL3D@@,SETS=@@SETS@@,SETBASE='/assets/models/sets/';
var ROWS=[],cat='all',sort='stock',q='',only=false,shown=PAGE,M3={},M3BASE='@@M3@@',MV_LOADED=false;
function mvLoad(){if(MV_LOADED)return;MV_LOADED=true;var s=document.createElement('script');s.type='module';s.src='/assets/vendor/model-viewer.min.js';document.head.appendChild(s)}
var m3=null;
(function(){var go=document.getElementById('d3-go');if(!go)return;
  go.addEventListener('click',function(){var box=document.getElementById('demo3d'),live=el('div','d3-live');mvLoad();
    var v=document.createElement('model-viewer');v.setAttribute('src','/assets/models/djlabsiam-logo.glb');v.setAttribute('alt','โลโก้ DJ LAB SIAM แบบ 3 มิติ');
    v.setAttribute('camera-controls','');v.setAttribute('auto-rotate','');v.setAttribute('shadow-intensity','1');v.setAttribute('camera-orbit','-24deg 78deg auto');
    v.setAttribute('ar','');v.setAttribute('ar-modes','webxr scene-viewer quick-look');v.setAttribute('ar-scale','auto');v.setAttribute('ar-placement','floor');
    var b=document.createElement('button');b.type='button';b.slot='ar-button';b.className='d3-ar';b.textContent='วางในห้องของคุณ (AR)';v.appendChild(b);
    live.appendChild(v);box.replaceChild(live,go)})})();
function setInfo(inf,q){inf.textContent='';inf.hidden=!q;if(!q)return;var sum=0,miss=false,parts=[];
  q.items.forEach(function(it){var r=ROWS.filter(function(x){return x.name.toUpperCase()===it.name.toUpperCase()})[0];
    if(r){sum+=r.price*it.qty;parts.push((it.qty>1?it.qty+' × ':'')+it.name+' '+baht(r.price*it.qty))}else{miss=true;parts.push((it.qty>1?it.qty+' × ':'')+it.name)}});
  inf.appendChild(el('span','m3-sl',parts.join(' + ')));inf.appendChild(el('b','m3-st2',miss?'สอบถามราคารวมของชุดทาง LINE':'รวม '+baht(sum)));
  inf.appendChild(el('span','m3-sl','ราคาปกติรวม VAT 7% แล้ว ไม่ใช่ราคาโปรโมชันชุด ราคาชุดจริงและสต็อกสอบถามทีมงาน'));
  var a=el('a','btn sec sm','ขอใบเสนอราคาทั้งชุดทาง LINE');a.href=LINE+encodeURIComponent('สนใจชุด '+q.title);a.rel='noopener';inf.appendChild(a)}
function open3d(p,m){
  if(!m3){m3=el('div','m3');m3.setAttribute('role','dialog');m3.setAttribute('aria-modal','true');
    m3.addEventListener('click',function(e){if(e.target===m3)close3d()});
    document.addEventListener('keydown',function(e){if(e.key==='Escape'&&m3.classList.contains('on'))close3d()});document.body.appendChild(m3)}
  m3.textContent='';m3.setAttribute('aria-label','โมเดล 3 มิติ '+p.name);
  var box=el('div','m3-box'),h=el('div','m3-h'),t=el('b','',p.name),x=el('button','m3-x','×');x.type='button';x.setAttribute('aria-label','ปิด');x.addEventListener('click',close3d);
  h.appendChild(t);h.appendChild(x);box.appendChild(h);
  mvLoad();var v=document.createElement('model-viewer');v.setAttribute('src',m3src(m));v.setAttribute('alt','โมเดล 3 มิติของ '+p.name);
  v.setAttribute('camera-controls','');v.setAttribute('auto-rotate','');v.setAttribute('shadow-intensity','1');v.setAttribute('ar','');v.setAttribute('ar-modes','webxr scene-viewer quick-look');v.setAttribute('ar-scale','fixed');v.setAttribute('ar-placement','floor');
  var arb=document.createElement('button');arb.type='button';arb.slot='ar-button';arb.className='m3-ar';arb.textContent='วางเครื่องในห้องของคุณ (AR)';v.appendChild(arb);
  if(m.poster)v.setAttribute('poster',M3BASE+m.poster);
  var f=el('p','m3-f','ลากเพื่อหมุน · บีบ/เลื่อนล้อเมาส์เพื่อซูม'+(m.credit?' · '+m.credit:'')),h=el('span','m3-arh','ต้องการดูขนาดจริงในห้อง: เปิดหน้านี้บนมือถือหรือแท็บเล็ต แล้วกด "วางเครื่องในห้องของคุณ (AR)" ชี้กล้องไปที่พื้นหรือโต๊ะ');
  v.addEventListener('load',function(){if(!v.canActivateAR)h.classList.add('on')});
  box.appendChild(v);box.appendChild(f);f.appendChild(h);
  var sets=SETS.filter(function(q){return q.items.some(function(it){return it.name.toUpperCase()===p.name.toUpperCase()})});
  if(sets.length){box.classList.add('hs');
    var bar=el('div','m3-sw'),inf=el('div','m3-si');inf.hidden=true;
    [{t:'เดี่ยว',s:null}].concat(sets.map(function(q){return {t:'ชุด '+q.title,s:q}})).forEach(function(o,i){
      var b=el('button','schip',o.t);b.type='button';b.setAttribute('aria-pressed',i?'false':'true');
      b.addEventListener('click',function(){Array.prototype.forEach.call(bar.children,function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});
        v.removeAttribute('poster');v.setAttribute('src',o.s?SETBASE+o.s.file:m3src(m));v.setAttribute('alt',o.s?'โมเดล 3 มิติของชุด '+o.s.title:'โมเดล 3 มิติของ '+p.name);
        arb.textContent=o.s?'วางทั้งชุดในห้อง (AR)':'วางเครื่องในห้องของคุณ (AR)';setInfo(inf,o.s)});bar.appendChild(b)});
    box.insertBefore(bar,v);box.insertBefore(inf,f)}
  m3.appendChild(box);m3.classList.add('on');x.focus();document.body.style.overflow='hidden'}
function close3d(){if(!m3)return;m3.classList.remove('on');m3.textContent='';document.body.style.overflow=''}
function load3d(){   /* optional manifest in the public bucket: {"<product id>": {"file":"x.glb","poster":"x.webp","credit":"..."}} — absent/invalid = no 3D buttons */
  /* the bucket only accepts model/octet-stream types, so the list is a JSON text file named manifest.bin (manifest.json is tried too if the bucket is ever opened to it) */
  return fetch(M3BASE+'manifest.bin',{cache:'no-cache'}).then(function(r){return r.ok?r.text():fetch(M3BASE+'manifest.json',{cache:'no-cache'}).then(function(q){return q.ok?q.text():'{}'})}).then(function(t){try{return JSON.parse(t)}catch(e){return {}}}).then(function(j){
    var o={};Object.keys(j||{}).forEach(function(k){var m=j[k];
      if(/^[0-9a-f-]{36}$/i.test(k)&&m&&typeof m.file==='string'&&/^[A-Za-z0-9._-]{3,120}\.glb$/.test(m.file)&&m.file.indexOf('..')<0)
        o[k]={file:m.file,poster:(typeof m.poster==='string'&&/^[A-Za-z0-9._-]{3,120}\.(webp|jpg|png)$/.test(m.poster))?m.poster:'',credit:(typeof m.credit==='string')?m.credit.slice(0,140):''}});
    return o}).catch(function(){return {}}).then(function(o){   /* models served from this site (data/shop-3d.json); the bucket wins when it lists the same product */
    Object.keys(LOCAL3D).forEach(function(k){var l=LOCAL3D[k];if((!o[k]||l.o)&&/^[0-9a-f-]{36}$/i.test(k))o[k]={file:l.f,poster:'',credit:'',local:true}});return o})}
function m3src(m){return m.local?m.file:M3BASE+m.file}
var grid=document.getElementById('sgrid'),count=document.getElementById('scount'),more=document.getElementById('smore'),none=document.getElementById('snone'),NS='http://www.w3.org/2000/svg';
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function baht(n){return '฿'+Number(n).toLocaleString('en-US')}
function group(p){if(p.bot_category&&LABEL[p.bot_category])return p.bot_category;return CATMAP[String(p.category||'').toLowerCase().trim()]||'accessory'}
function brand(b){return (!b||b==='Other')?'แบรนด์อื่น':String(b)}
function icon(g){var s=document.createElementNS(NS,'svg');s.setAttribute('viewBox','0 0 120 90');s.setAttribute('aria-hidden','true');
  var u=document.createElementNS(NS,'use');u.setAttribute('href','#p-'+g);s.appendChild(u);return s}
function fit(im){
  try{var W=im.naturalWidth,H=im.naturalHeight;if(!W||!H)return;
    var k=Math.min(1,160/Math.max(W,H)),w=Math.max(2,Math.round(W*k)),h=Math.max(2,Math.round(H*k)),c=document.createElement('canvas');c.width=w;c.height=h;
    var x=c.getContext('2d');x.drawImage(im,0,0,w,h);var D=x.getImageData(0,0,w,h).data,bg=[0,0,0],cs=[0,w-1,(h-1)*w,h*w-1],i,j,t;
    for(i=0;i<4;i++)for(j=0;j<3;j++)bg[j]+=D[cs[i]*4+j]/4;
    var x0=w,x1=-1,y0=h,y1=-1;
    for(var yy=0;yy<h;yy++)for(var xx=0;xx<w;xx++){t=(yy*w+xx)*4;
      if(Math.max(Math.abs(D[t]-bg[0]),Math.abs(D[t+1]-bg[1]),Math.abs(D[t+2]-bg[2]))>90){if(xx<x0)x0=xx;if(xx>x1)x1=xx;if(yy<y0)y0=yy;if(yy>y1)y1=yy}}
    if(x1<0)return;var bu=(x1-x0+1)/w,bv=(y1-y0+1)/h;if(bu*bv<.04)return;
    var r=W/H,wd0=Math.min(1,.75*r),wd=Math.min(.88/bu,.66*r/bv,wd0*3);if(wd<wd0*1.06)return;
    var cu=(x0+x1+1)/2/w,cv=(y0+y1+1)/2/h,s=im.style;   /* height stays auto: the picture keeps its own proportions in a 4:3 or a square frame */
    s.inset='auto';s.padding='0';s.maxWidth='none';
    s.width=(wd*100)+'%';s.height='auto';s.left=s.top='50%';s.transform='translate('+(-cu*100)+'%,'+(-cv*100)+'%)'}
  catch(e){}}
function card(p){
  var a=el('article','pc'),art=el('div','art'),ok=typeof p.image_path==='string'&&/^[A-Za-z0-9._\/-]{5,200}$/.test(p.image_path)&&p.image_path.indexOf('..')<0;
  if(ok){var im=document.createElement('img');im.crossOrigin='anonymous';im.src=IMG+p.image_path;im.alt=p.name;im.loading='lazy';im.decoding='async';
    im.addEventListener('load',function(){fit(im)});
    im.addEventListener('error',function(){im.remove();art.appendChild(icon(p.g))});art.appendChild(im)}
  else art.appendChild(icon(p.g));
  var st=el('span','stk '+(p.in_stock?'in':'out'),p.in_stock?'มีของ':'สั่งจอง/สอบถามสต็อก');art.appendChild(st);a.appendChild(art);
  var b=el('div','b'),h3=el('h3','');b.appendChild(el('span','br',brand(p.brand)));if(PAGES[p.id]){var ha=el('a','',p.name);ha.href=PAGES[p.id];h3.appendChild(ha)}else h3.textContent=p.name;b.appendChild(h3);b.appendChild(el('span','pr',baht(p.price)));
  var w=el('div','bwrap'),l=el('a','btn pri sm','ถามทาง LINE');l.href=LINE+encodeURIComponent('สนใจ '+p.name);l.rel='noopener';
  if(M3[p.id]){var d=el('div','acts3'),b3=el('button','btn sec sm','ดู 3D');b3.type='button';b3.setAttribute('aria-label','ดูโมเดล 3 มิติของ '+p.name);
    (function(pp,mm){b3.addEventListener('click',function(){open3d(pp,mm)})})(p,M3[p.id]);d.appendChild(b3);d.appendChild(l);w.appendChild(d)}
  else w.appendChild(l);
  b.appendChild(w);a.appendChild(b);return a}
function chips(){Array.prototype.forEach.call(document.querySelectorAll('.schip[data-cat]'),function(c){var g=c.getAttribute('data-cat');
  c.hidden=g!=='all'&&!ROWS.some(function(p){return p.g===g})})}   /* a category with nothing to show has no button */
function plain(s){return String(s).toLowerCase().replace(/[\s-]+/g,'')}   /* "ddj flx4" finds DDJ-FLX4 */
function back(){if(!matchMedia('(max-width:760px)').matches)return;var d=count.getBoundingClientRect().top-(matchMedia('(max-height:500px)').matches?76:184);if(d<0)scrollBy({top:d,behavior:'instant'})}   /* phone: after a filter change show the start of the new list */
function render(){
  var k=plain(q),rows=ROWS.filter(function(p){return (cat==='all'||p.g===cat)&&(!only||p.in_stock)&&(!k||plain(p.name+' '+brand(p.brand)).indexOf(k)>=0)});
  rows.sort(function(a,b){return sort==='stock'?((b.in_stock?1:0)-(a.in_stock?1:0))||b.price-a.price:sort==='p-desc'?b.price-a.price:sort==='p-asc'?a.price-b.price:a.name.localeCompare(b.name)});
  var list=rows.slice(0,shown);grid.classList.remove('wait');grid.textContent='';list.forEach(function(p){grid.appendChild(card(p))});
  count.textContent='แสดง '+list.length+' จาก '+rows.length+' รายการ';more.hidden=rows.length<=list.length;
  none.hidden=!(k&&ROWS.length&&!rows.length);if(!none.hidden){count.textContent='';
    none.firstChild.textContent='ไม่พบรุ่น "'+q.trim()+'" '+(only?'ในรายการที่มีของ':'ในรายการ')+' ลองคำอื่น หรือถามทีมงานทาง LINE @djlabsiam';
    none.lastChild.href=LINE+encodeURIComponent('สนใจ '+q.trim())}}
Array.prototype.forEach.call(document.querySelectorAll('.schip'),function(c){c.addEventListener('click',function(){
  cat=c.getAttribute('data-cat');shown=PAGE;Array.prototype.forEach.call(document.querySelectorAll('.schip'),function(x){x.setAttribute('aria-pressed',x===c?'true':'false')});render();back()})});
document.getElementById('ssort').addEventListener('change',function(e){sort=e.target.value;shown=PAGE;render();back()});
document.getElementById('sstock').addEventListener('change',function(e){only=e.target.checked;shown=PAGE;render();back()});
more.addEventListener('click',function(){shown+=PAGE;render()});
document.getElementById('sq').addEventListener('input',function(e){q=e.target.value;shown=PAGE;
  if(plain(q)&&cat!=='all')document.querySelector('.schip[data-cat="all"]').click();else if(ROWS.length){render();back()}});   /* typing a model searches every category */
function fetchAll(off,acc){   /* the API returns at most 100 rows per request: read pages until a short page */
  return fetch(REST+'?select=id,name,brand,category,bot_category,price,in_stock,image_path&price=gt.0&order=price.desc,id.asc&limit=100&offset='+off,{headers:{apikey:KEY,Authorization:'Bearer '+KEY}})
  .then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json()})
  .then(function(d){if(!Array.isArray(d))throw new Error('bad');acc=acc.concat(d);return d.length<100||off>=900?acc:fetchAll(off+100,acc)})}
function load(){grid.classList.add('wait');count.textContent='กำลังโหลดรายการสินค้า…';
  load3d().then(function(o){M3=o;return fetchAll(0,[])
  .then(function(d){if(!Array.isArray(d))throw new Error('bad');ROWS=d.filter(function(p){return p&&typeof p.name==='string'&&p.name&&Number(p.price)>0}).map(function(p){p.price=Number(p.price);p.g=group(p);return p});chips();render()})
  })  .catch(function(){grid.classList.remove('wait');count.textContent='';var e=el('div','serr');e.setAttribute('role','alert');e.appendChild(el('p','','โหลดรายการสินค้าไม่สำเร็จ ลองใหม่อีกครั้ง หรือถามทีมงานทาง LINE @djlabsiam'));
    var r=el('button','btn sec sm','ลองใหม่');r.type='button';r.addEventListener('click',function(){e.remove();load()});e.appendChild(r);count.parentNode.insertBefore(e,grid)})}
load();
var h=/^#c-([a-z-]+)$/.exec(location.hash),hc=h&&document.querySelector('.schip[data-cat="'+h[1]+'"]');if(hc)hc.click();   /* the phone home's category links */
})();
</script>
"""

SHOP_SYMBOLS = (
    '<svg width="0" height="0" style="position:absolute" aria-hidden="true">'
    '<symbol id="p-player" viewBox="0 0 120 90"><rect x="6" y="8" width="108" height="74" rx="10"/><circle cx="60" cy="52" r="22"/><circle class="r" cx="60" cy="52" r="5"/><rect x="30" y="14" width="60" height="12" rx="3"/></symbol>'
    '<symbol id="p-mixer" viewBox="0 0 120 90"><rect x="8" y="6" width="104" height="78" rx="10"/><path d="M30 22v46M52 22v46M74 22v46M96 22v46"/><rect class="r" x="25" y="50" width="10" height="8" rx="2"/><rect x="47" y="34" width="10" height="8" rx="2"/><rect x="69" y="46" width="10" height="8" rx="2"/><rect x="91" y="30" width="10" height="8" rx="2"/></symbol>'
    '<symbol id="p-controller" viewBox="0 0 120 90"><rect x="4" y="14" width="112" height="62" rx="10"/><circle cx="32" cy="46" r="17"/><circle cx="88" cy="46" r="17"/><path d="M52 30h16M52 40h16M52 50h16"/><circle class="r" cx="32" cy="46" r="3"/><circle class="r" cx="88" cy="46" r="3"/></symbol>'
    '<symbol id="p-all-in-one" viewBox="0 0 120 90"><rect x="4" y="10" width="112" height="70" rx="10"/><circle cx="26" cy="52" r="15"/><circle cx="94" cy="52" r="15"/><rect x="40" y="18" width="40" height="16" rx="3"/><path d="M42 48v22M52 48v22M62 48v22M72 48v22M80 48v22"/><circle class="r" cx="26" cy="52" r="3"/></symbol>'
    '<symbol id="p-turntable" viewBox="0 0 120 90"><rect x="8" y="6" width="104" height="78" rx="10"/><circle cx="52" cy="45" r="28"/><circle class="r" cx="52" cy="45" r="5"/><path d="M96 16l-6 36"/><circle cx="96" cy="16" r="4"/></symbol>'
    '<symbol id="p-headphones" viewBox="0 0 120 90"><path d="M22 54V44a38 38 0 0 1 76 0v10"/><rect x="14" y="50" width="20" height="30" rx="8"/><rect class="r" x="86" y="50" width="20" height="30" rx="8"/></symbol>'
    '<symbol id="p-speaker" viewBox="0 0 120 90"><rect x="28" y="4" width="64" height="82" rx="10"/><circle cx="60" cy="30" r="9"/><circle class="r" cx="60" cy="60" r="16"/></symbol>'
    '<symbol id="p-cable" viewBox="0 0 120 90"><path d="M10 28h18v-8h14v16H28v-8M110 62H92v8H78V54h14v8"/><path class="r" d="M42 28c26 0 10 34 36 34"/></symbol>'
    '<symbol id="p-accessory" viewBox="0 0 120 90"><rect x="14" y="24" width="92" height="46" rx="8"/><path d="M30 24v-8h60v8M34 40h20M34 52h32"/><circle class="r" cx="88" cy="46" r="9"/></symbol>'
    '</svg>')


def shop_js():
    """the shop script with the public addresses and the 3D/set lists filled in (the Thai /shop/ page and the EN/JA shop pages share it)"""
    api, key = book_backend()
    origin = re.match(r"https://[a-z0-9.-]+\.supabase\.co", api).group(0)
    rest = origin + "/rest/v1/web_products"
    img = origin + "/storage/v1/object/public/product-images/"
    sets = load(os.path.join(SITE, "data", "shop-sets.json"))["sets"]
    return SHOP_JS.replace("@@LOCAL3D@@", json.dumps({k: {"f": v["file"], "o": bool(v.get("override"))} for k, v in load(os.path.join(SITE, "data", "shop-3d.json"))["models"].items()})).replace("@@SETS@@", json.dumps([{k: x[k] for k in ("title", "mixer", "file", "items")} for x in sets], ensure_ascii=False)).replace("@@PAGES@@", json.dumps(PRODUCT_PATH if SHOP_CARD_LINKS else {})).replace("@@REST@@", rest).replace("@@KEY@@", key).replace("@@IMG@@", img).replace("@@M3@@", origin + "/storage/v1/object/public/product-3d/")


def shop_page():
    live = A.shop == "/shop/"
    api, key = book_backend()
    origin = re.match(r"https://[a-z0-9.-]+\.supabase\.co", api).group(0)
    rest = origin + "/rest/v1/web_products"
    img = origin + "/storage/v1/object/public/product-images/"
    cats = [("all", "ทั้งหมด"), ("player", "CDJ / Player"), ("mixer", "Mixer"), ("all-in-one", "All-in-one"), ("controller", "Controller"),
            ("turntable", "Turntable"), ("headphones", "หูฟัง"), ("speaker", "ลำโพง"), ("cable", "สาย"), ("accessory", "อุปกรณ์เสริม")]
    sets = load(os.path.join(SITE, "data", "shop-sets.json"))["sets"]
    chips = "".join(f'<button class="schip" type="button" data-cat="{k}" aria-pressed="{"true" if k == "all" else "false"}">{E(t)}</button>' for k, t in cats)
    body = (SHOP_SYMBOLS +
            f'<section class="hero shead"><h1>Showroom อุปกรณ์ DJ</h1>'
            f'<p class="lede">ราคาอ่านสดจากระบบร้าน รวม VAT 7% แล้ว เลือกดูตามประเภท แล้วแวะมาลองเครื่องจริงที่ร้านได้เลย</p>'
            f'<div class="cta">{line_btn("สนใจอุปกรณ์ DJ ขอรุ่นและราคา", "ถามรุ่นและราคาทาง LINE")}<a class="btn sec" href="/courses/">ดูคอร์สเรียน</a></div>'
            f'</section>'
            f'<section id="catalog" aria-label="รายการสินค้า"><div class="sbar"><div class="schips" role="group" aria-label="ประเภทสินค้า">{chips}</div>'
            f'<div class="stools"><label>ค้นหารุ่น <input type="search" id="sq" placeholder="เช่น DDJ-FLX4" autocomplete="off" maxlength="60" enterkeyhint="search"></label>'
            f'<label><input type="checkbox" id="sstock"> เฉพาะที่มีของ</label>'
            f'<label>เรียงตาม <select id="ssort"><option value="stock">พร้อมขายก่อน</option><option value="p-desc">ราคาสูง → ต่ำ</option><option value="p-asc">ราคาต่ำ → สูง</option><option value="m">ชื่อรุ่น</option></select></label></div></div>'
            f'<p class="scount" id="scount" aria-live="polite"></p>'
            f'<div class="snone" id="snone" role="status" hidden><p></p><a class="btn pri sm" href="{LINE_ADD}" rel="noopener"><span class="dot"></span>ถามทาง LINE</a></div>'
            f'<div class="sgrid wait" id="sgrid"></div>'
            f'<div style="text-align:center;margin-top:24px"><button class="btn sec" id="smore" type="button" hidden>แสดงเพิ่ม</button></div>'
            f'<p class="snote">ราคารวม VAT 7% แล้ว เป็นราคาปกติที่ร้านใช้ ไม่รวมโปรโมชัน · สอบถามโปรโมชันและสต็อกล่าสุดทาง LINE @djlabsiam · '
            f'ภาพสินค้าบางรุ่นยังไม่มี จึงแสดงเป็นไอคอนประเภทเครื่อง</p></section>'
            f'<section class="s3d" aria-label="ตัวอย่างฟังก์ชัน 3D">'   # the logo demo sits after the products (owner 1 Dec 2026)
            f'<div class="demo3d" id="demo3d"><button type="button" class="d3-go" id="d3-go" aria-label="ลองหมุนโลโก้ DJ LAB SIAM แบบ 3 มิติ และวางในห้องด้วย AR">'
            f'<img src="/assets/img/demo3d-poster.webp" width="969" height="456" alt="โลโก้ DJ LAB SIAM แบบ 3 มิติ" decoding="async">'
            f'<span class="d3-t">ลองหมุน 3D · วางในห้องด้วย AR</span></button>'
            f'<p class="d3-n">ตัวอย่างฟังก์ชัน 3D: โลโก้ DJ LAB SIAM แบบ 3 มิติ ลองหมุน ซูม หรือวางในห้องของคุณด้วย AR (สินค้าจริงจะมีโมเดลทยอยเพิ่ม)</p></div>'
            f'</section>')
    js = shop_js()
    desc = "Showroom อุปกรณ์ DJ ที่ DJ LAB SIAM พร้อมราคาจากระบบร้าน รวม VAT ตัวแทนจำหน่าย Pioneer DJ และ AlphaTheta อย่างเป็นทางการ"
    return shell(A.shop, "Showroom อุปกรณ์ DJ พร้อมราคา — DJ LAB SIAM", desc, body, robots=None if live else "noindex,follow",
                 active="shop", script=js + f'<script src="/assets/js/mobile.js?v={asset_ver("assets/js/mobile.js")}" defer></script>' + chr(10), css_extra=SHOP_CSS, line_msg="สนใจอุปกรณ์ DJ ขอรุ่นและราคา")


# ───────── /shop/<slug>/ product pages (owner 22 Nov 2026) ─────────
# Content (name / specs / source) is static and comes from data/shop-products.json; price, stock and "no longer sold" are read live in the browser from web_products (same as /shop/) —
# no price is ever written into the HTML or the JSON-LD.  Review video: own short clip from the public Supabase bucket product-videos (muted, loop, starts when scrolled to).
SHOP_PRODUCTS = load(A.shop_products)["products"]
SHOP_VIDEOS = load(A.shop_videos).get("videos", {})
SHOP_STAGE = load(A.shop_stage).get("stages", {})
SNAPSHOT = SS.fetch([v["id"] for _p in SHOP_PRODUCTS.values() for v in _p["variants"]], A.snapshot)   # dies BEFORE anything is written when the prices cannot be read
SNAP_VALID = SS.today(A.today) + datetime.timedelta(days=SS.VALID_DAYS)
GROUP_LABEL = SS.GROUP_LABEL
SHOP_CARD_LINKS = False   # False = the /shop/ cards do NOT link to the product pages yet (pilot pages are noindex, reachable only by direct link). Turn on together with removing noindex + adding the pages to sitemap.xml, after the owner approves the design.
PRODUCT_PATH = {v["id"]: f"{A.shop}{s}/" for s, p in SHOP_PRODUCTS.items() for v in p["variants"]}   # product id -> its page (the /shop/ cards link here)

PROD_CSS_BASE = "".join(l + "\n" for l in SHOP_CSS.split("\n") if l.startswith((".m3", ".schip", ".serr", ".stk")))   # 3D dialog + stock chip: shared by every product page
PROD_CSS = PROD_CSS_BASE + r"""
.top3{display:grid;gap:14px 40px;padding-top:4px;grid-template-areas:"head" "media" "buy" "video"}
.top3 .phead{grid-area:head}.top3 .pmedia{grid-area:media}.top3 .pbuy{grid-area:buy}.top3 .pvid{grid-area:video}
.top3 .pmedia{display:grid;gap:10px;align-content:start;justify-items:start}
.top3 .art{position:relative;display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));width:100%;max-width:380px;background-color:#FAF9F6;border:1px solid var(--lab-line);border-radius:var(--radius-lg);padding:10px;
  background-image:linear-gradient(rgba(15,15,15,.05) 1px,transparent 1px),linear-gradient(90deg,rgba(15,15,15,.05) 1px,transparent 1px);background-size:20px 20px}
.top3 .art figure{margin:0;position:relative;aspect-ratio:4/3;display:grid;place-items:center;max-height:220px;margin-inline:auto;width:100%}
.top3 .art img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;mix-blend-mode:multiply}
.top3 .art figcaption{position:absolute;left:0;top:0;font:600 12px/1.4 var(--font-family-body);padding:2px 8px;border-radius:var(--radius-pill);background:#fff;box-shadow:0 2px 6px rgba(15,15,15,.14)}
.top3 .d3row{display:flex;flex-wrap:wrap;gap:10px}
.top3 .pbuy{display:grid;gap:14px;align-content:start}
.top3 .br{font:600 14px/1.4 var(--font-family-body);color:var(--text-muted)}
.top3 h1{font-size:40px;max-width:none}
.psec .sum,.sum{color:var(--text-secondary);max-width:62ch}
.top3 .vars{display:grid;gap:10px}
.top3 .pv{display:flex;flex-wrap:wrap;align-items:center;gap:6px 18px;padding:12px 16px;border:1px solid var(--lab-line);border-radius:var(--radius-md);background:#fff}
.top3 .pv b{font:700 18px/1.3 var(--font-family-display)}
.top3 .pv .pr{font:800 26px/1.3 var(--font-family-display);margin-left:auto}
.top3 .pv .stk{position:static;box-shadow:none;border:1px solid var(--lab-line)}
.top3 [hidden]{display:none!important}
.top3 .note{margin:0;color:var(--text-secondary);font-size:15px;max-width:62ch}
.top3 .cta{display:flex;flex-wrap:wrap;gap:12px}
.top3 .gone{padding:16px 18px;border:1px solid var(--brand-base);background:var(--lab-tint);border-radius:var(--radius-md)}
.top3 .gone p{margin:0 0 10px}
.pgm .psec{display:grid;gap:12px;padding-top:40px}
.psec h2{font-size:24px}
.psec ul{margin:0;padding-left:20px;display:grid;gap:8px}
.psec[hidden]{display:none}
.specs{border-collapse:collapse;width:100%;max-width:720px}
.specs th,.specs td{padding:10px 12px;border-bottom:1px solid var(--lab-line);text-align:left;vertical-align:top}
.specs th{width:38%;color:var(--text-secondary);font-weight:600}
.psec .src,.psec .note{font-size:14px;color:var(--text-muted)}
.rel{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(220px,1fr))}
.rel a{display:grid;gap:2px;padding:14px 16px;background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-md);text-decoration:none;color:inherit}
.rel a:hover{border-color:var(--text-primary)}
.rel b{font:700 17px/1.35 var(--font-family-display)}.rel span{color:var(--text-secondary)}
.top3 .pvid{display:grid;gap:8px;justify-items:start;align-content:start;padding-top:0}
.pvid h2{font-size:16px}
.pvid .vbox{position:relative;height:min(62vh,520px);aspect-ratio:9/16;max-width:100%;background:#0F0F0F;border-radius:var(--radius-lg);overflow:hidden}
.pvid video,.pvid iframe{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border:0}
.pvid .vctl{position:absolute;left:10px;right:10px;bottom:10px;display:flex;gap:8px;z-index:2}
.pvid .vctl .btn{min-height:44px;padding:4px 16px;font-size:15px;background:#fff;color:var(--text-primary);border:1.5px solid var(--text-primary)}
.pvid .vhint{font-size:14px;color:var(--text-secondary);max-width:46ch;margin:0}
.pgm .lower{display:grid;gap:0}
@media (min-width:960px){.top3{grid-template-columns:380px minmax(0,1fr);grid-template-rows:auto 1fr;grid-template-areas:"media head" "media buy"}.top3.hasv{grid-template-columns:380px minmax(0,1fr) auto;grid-template-areas:"media head video" "media buy video"}.top3 .phead{align-self:start}.top3 .pbuy{align-self:start;max-width:640px}}
@media (max-width:959px){.pvid .vbox{height:auto;width:100%;max-width:405px;aspect-ratio:9/16}}
@media (max-width:640px){.top3{gap:10px}.top3 h1{font-size:30px}.top3 .art{max-width:none;padding:8px}.top3 .art figure{max-height:170px}.top3 .pv{gap:4px 10px;padding:10px 12px}.top3 .pv b{font-size:15px}.top3 .pv .pr{font-size:22px}.top3 .note{font-size:13px}.top3 .pbuy{gap:10px}.top3 .d3row .btn{min-height:40px;padding:2px 16px;font-size:14px}.top3 .cta .btn.sec{display:none}}
@media (prefers-reduced-motion:reduce){.top3 *{transition:none!important}}
"""

PROD_JS = r"""<script>
(function(){
var C=@@CFG@@;
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function baht(n){return '฿'+Number(n).toLocaleString('en-US')}
function q(s){return document.querySelector(s)}
function rest(qs){return fetch(C.rest+'?'+qs,{headers:{apikey:C.key,Authorization:'Bearer '+C.key}}).then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json()}).then(function(d){if(!Array.isArray(d))throw new Error('bad');return d})}
/* ---- live price: the page already carries a build-time snapshot (HTML + JSON-LD); this only corrects both when the database says something newer ---- */
function num(n){n=Number(n);return n%1?n.toFixed(2):String(n)}
function ldSet(i,r){var s=document.querySelector('script[type="application/ld+json"]');if(!s)return;
  try{var d=JSON.parse(s.textContent),t=d['@type']==='ProductGroup'?(d.hasVariant||[])[i]:d;if(!t)return;
    if(!r){delete t.offers}else{var v=new Date(Date.now()+2*864e5).toISOString().slice(0,10);
      t.offers={'@type':'Offer',url:location.origin+location.pathname,priceCurrency:'THB',price:num(r.price),priceValidUntil:v,availability:'https://schema.org/'+(r.in_stock?'InStock':'OutOfStock'),
        priceSpecification:{'@type':'PriceSpecification',price:num(r.price),priceCurrency:'THB',valueAddedTaxIncluded:true}}}
    s.textContent=JSON.stringify(d)}catch(e){}}
function paint(rows){
  var seen=0;
  C.ids.forEach(function(id,i){var box=q('[data-vid="'+id+'"]');if(!box)return;var r=rows.filter(function(x){return x.id===id&&Number(x.price)>0})[0],pr=box.querySelector('.pr'),st=box.querySelector('.stk');
    if(!r){if(box.getAttribute('data-price')){pr.textContent='ไม่มีจำหน่ายแล้ว';st.hidden=true;box.setAttribute('data-price','');box.setAttribute('data-stock','');ldSet(i,null)}return}
    seen++;var sp=num(r.price),ss=r.in_stock?'1':'0';
    if(box.getAttribute('data-price')!==sp||box.getAttribute('data-stock')!==ss){box.setAttribute('data-price',sp);box.setAttribute('data-stock',ss);pr.textContent=baht(r.price);
      st.hidden=false;st.className='stk '+(r.in_stock?'in':'out');st.textContent=r.in_stock?'มีของ':'สั่งจอง/สอบถามสต็อก';ldSet(i,r)}});
  var gone=!seen;q('#pgone').hidden=!gone;['#pvars','#pnote','#pcta','#pvid','#pvprev'].forEach(function(s){var e=q(s);if(e)e.hidden=gone})}
rest('select=id,name,price,in_stock,image_path&id=in.('+C.ids.join(',')+')').then(paint).catch(function(){})   /* database not reachable: the snapshot on the page stays as it is */
/* ---- other products of the same category, same brand first (live) ---- */
var rel=q('#prel');
if(rel&&C.group){rest('select=id,name,brand,price&bot_category=eq.'+encodeURIComponent(C.group)+'&price=gt.0&id=not.in.('+C.ids.join(',')+')&order=price.desc,id.asc&limit=40').then(function(d){
  var ok=d.filter(function(p){return p&&typeof p.name==='string'&&Number(p.price)>0}),list=ok.filter(function(p){return p.brand===C.brand}).concat(ok.filter(function(p){return p.brand!==C.brand})).slice(0,4);if(!list.length)return;
  var box=rel.querySelector('.rel');list.forEach(function(p){var a=el('a');a.href=C.pages[p.id]||C.shop;a.appendChild(el('b','',p.name));a.appendChild(el('span','',baht(p.price)));box.appendChild(a)});rel.hidden=false}).catch(function(){})}
/* ---- 3D / AR (self-hosted viewer, loaded on click; models from data/shop-3d.json or the product-3d bucket) ---- */
var M3={},m3=null;
function m3src(m){return m.local?m.file:C.m3base+m.file}
function load3d(){return fetch(C.m3base+'manifest.bin',{cache:'no-cache'}).then(function(r){return r.ok?r.text():'{}'}).then(function(t){try{return JSON.parse(t)}catch(e){return {}}}).then(function(j){
  var o={};Object.keys(j||{}).forEach(function(k){var m=j[k];if(C.ids.indexOf(k)>=0&&m&&typeof m.file==='string'&&/^[A-Za-z0-9._-]{3,120}\.glb$/.test(m.file)&&m.file.indexOf('..')<0)o[k]={file:m.file,poster:(typeof m.poster==='string'&&/^[A-Za-z0-9._-]{3,120}\.(webp|jpg|png)$/.test(m.poster))?m.poster:''}});
  return o}).catch(function(){return {}}).then(function(o){Object.keys(C.local3d).forEach(function(k){var l=C.local3d[k];if(!o[k]||l.o)o[k]={file:l.f,poster:'',local:true}});return o})}
function close3d(){if(!m3)return;m3.classList.remove('on');m3.textContent='';document.body.style.overflow=''}
function open3d(name,m){
  if(!m3){m3=el('div','m3');m3.setAttribute('role','dialog');m3.setAttribute('aria-modal','true');m3.addEventListener('click',function(e){if(e.target===m3)close3d()});
    document.addEventListener('keydown',function(e){if(e.key==='Escape'&&m3.classList.contains('on'))close3d()});document.body.appendChild(m3)}
  m3.textContent='';m3.setAttribute('aria-label','โมเดล 3 มิติ '+name);
  var box=el('div','m3-box'),h=el('div','m3-h'),x=el('button','m3-x','×');x.type='button';x.setAttribute('aria-label','ปิด');x.addEventListener('click',close3d);h.appendChild(el('b','',name));h.appendChild(x);box.appendChild(h);
  if(!window.customElements||!customElements.get('model-viewer')){var s=document.createElement('script');s.type='module';s.src='/assets/vendor/model-viewer.min.js';document.head.appendChild(s)}
  var v=document.createElement('model-viewer');v.setAttribute('src',m3src(m));v.setAttribute('alt','โมเดล 3 มิติของ '+name);v.setAttribute('camera-controls','');v.setAttribute('auto-rotate','');v.setAttribute('shadow-intensity','1');
  v.setAttribute('ar','');v.setAttribute('ar-modes','webxr scene-viewer quick-look');v.setAttribute('ar-scale','fixed');v.setAttribute('ar-placement','floor');
  var b=document.createElement('button');b.type='button';b.slot='ar-button';b.className='m3-ar';b.textContent='วางเครื่องในห้องของคุณ (AR)';v.appendChild(b);if(m.poster)v.setAttribute('poster',C.m3base+m.poster);
  box.appendChild(v);box.appendChild(el('p','m3-f','ลากเพื่อหมุน · บีบ/เลื่อนล้อเมาส์เพื่อซูม'));m3.appendChild(box);m3.classList.add('on');x.focus();document.body.style.overflow='hidden'}
load3d().then(function(o){M3=o;var row=q('#d3row');if(!row)return;C.names.forEach(function(n){var m=M3[n.id];if(!m)return;
  var b=el('button','btn sec sm','ดู 3D / AR'+(C.names.length>1?' · '+n.name:''));b.type='button';b.addEventListener('click',function(){open3d(n.name,m)});row.appendChild(b)});row.hidden=!row.children.length});
/* ---- review video: starts when scrolled to, stops when scrolled past; muted until the visitor turns the sound on ---- */
var vb=q('#pvid .vbox'),vd=vb&&vb.querySelector('video');
if(vd){
  var calm=(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches)||(navigator.connection&&navigator.connection.saveData),held=!!calm,play=q('#vplay'),snd=q('#vsnd');
  function sync(){play.textContent=vd.paused?'เล่น':'หยุด';play.setAttribute('aria-label',vd.paused?'เล่นวิดีโอ':'หยุดวิดีโอ');snd.textContent=vd.muted?'เปิดเสียง':'ปิดเสียง';snd.setAttribute('aria-label',vd.muted?'เปิดเสียงวิดีโอ':'ปิดเสียงวิดีโอ')}
  play.addEventListener('click',function(){if(vd.paused){held=false;vd.play().catch(function(){})}else{held=true;vd.pause()}});
  snd.addEventListener('click',function(){vd.muted=!vd.muted;if(!vd.muted&&vd.paused){held=false;vd.play().catch(function(){})}sync()});
  ['play','pause','volumechange'].forEach(function(e){vd.addEventListener(e,sync)});sync();
  if('IntersectionObserver' in window)new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){if(!held)vd.play().catch(function(){})}else if(!vd.paused)vd.pause()})},{threshold:.5}).observe(vb)}
var yb=q('#vyt');
if(yb)yb.addEventListener('click',function(){var box=q('#pvid .vbox'),v=box.querySelector('video');if(v)v.pause();var f=document.createElement('iframe');
  f.src='https://www.youtube-nocookie.com/embed/'+yb.getAttribute('data-yt')+'?autoplay=1&rel=0';f.title='รีวิวเต็ม '+C.name;f.allow='autoplay; encrypted-media; picture-in-picture';f.allowFullscreen=true;
  box.textContent='';box.appendChild(f);yb.hidden=true});
})();
</script>
"""


def asset_ver(rel):
    with io.open(os.path.join(SITE, rel.replace("/", os.sep)), "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()[:8]


def story_main(sl, p, st, vid, base_vid, crumb, rows_p, img_base, setsec, specs_tbl):
    """the scroll-story layout (data/shop-stage.json): hero -> review clip (only when there is one) -> big numbers -> close look -> 3D stage (or static story) -> visit -> specs -> sets"""
    name, brand = p["name"], p["brand"]
    gl = GROUP_LABEL[p["group"]]
    v0 = p["variants"][0]
    msg = f"สนใจ {name}"
    im = st.get("image", {"width": 694, "height": 800})
    hero = ('<section class="ap-hero">'
            f'<p class="ap-eyebrow">{E(brand)} &nbsp;/&nbsp; {E(gl)}</p><h1 class="ap-h1">{E(name)}</h1><p class="ap-lede">{E(st["lede"])}</p>'
            f'<div class="ap-buy">{SS.region(p, rows_p, A.shop)}<div class="d3row" id="d3row" hidden></div></div>'
            f'<div class="ap-heroimg"><img src="{img_base}{E(v0["image_path"])}" width="{int(im["width"])}" height="{int(im["height"])}" alt="{E(name)}" decoding="async" fetchpriority="high"></div></section>')
    review = ""
    if vid and vid.get("file") and vid.get("poster"):
        rv = st["review"]
        yt = ""
        if vid.get("yt"):
            yt = (f'<button class="btn sec vyt" type="button" id="vyt" data-yt="{E(vid["yt"])}">ดูรีวิวเต็มบน YouTube</button>'
                  '<p class="vhint">ก่อนกดปุ่มนี้ หน้านี้ไม่เรียกข้อมูลใดจาก YouTube เมื่อกด เบราว์เซอร์ของคุณจะเชื่อมต่อ YouTube (youtube-nocookie.com)</p>')
        review = ('<section class="ap-review pvid" id="pvid" aria-labelledby="rv-h"><div class="ap-rv-in"><div class="ap-rv-text rv">'
                  f'<p class="ap-kick">{E(rv["kick"])}</p><h2 class="ap-big" id="rv-h">{"<br>".join(E(x) for x in rv["title"])}</h2>'
                  + (f'<p class="ap-sub">{E(rv["sub"])}</p>' if rv.get("sub") else "")
                  + '<ol class="ap-rv-list">' + "".join(f"<li><span>{i + 1:02d}</span>{E(x)}</li>" for i, x in enumerate(rv["outline"])) + "</ol>"
                  f'<p class="vhint">{E(rv["hint"])}</p></div><div class="ap-rv-media rv"><div class="vbox">'
                  f'<video muted loop playsinline preload="none" poster="{base_vid}{E(vid["poster"])}" src="{base_vid}{E(vid["file"])}" aria-label="วิดีโอรีวิว {E(name)} (มีเสียงพากย์ กดเปิดเสียงได้)"></video>'
                  '<div class="vctl"><button class="btn" type="button" id="vplay">เล่น</button><button class="btn" type="button" id="vsnd">เปิดเสียง</button></div></div>'
                  + yt + "</div></div></section>")
    elif st["review"].get("preview"):
        rv = st["review"]
        review = ('<section class="ap-review" id="pvprev" aria-labelledby="rv-h"><div class="ap-rv-in"><div class="ap-rv-text rv">'
                  f'<p class="ap-kick">{E(rv["kick"])}</p><h2 class="ap-big" id="rv-h">{"<br>".join(E(x) for x in rv["title"])}</h2>'
                  + '<ol class="ap-rv-list">' + "".join(f"<li><span>{i + 1:02d}</span>{E(x)}</li>" for i, x in enumerate(rv["outline"])) + "</ol></div>"
                  f'<div class="ap-rv-media rv"><div class="vbox ph" role="img" aria-label="ตำแหน่งคลิปรีวิว {E(name)} — กำลังจัดทำ"><b>{E(name)}</b><span>คลิปรีวิว · กำลังจัดทำ</span></div></div></div></section>')
    nums = ('<section class="ap-dark ap-nums" aria-label="ตัวเลขสำคัญ"><p class="ap-kick rv">ภาพรวมแบบเร็ว</p><h2 class="ap-h2 rv">เห็นครบ ในไม่กี่ตัวเลข</h2><ul class="ap-numgrid">'
            + "".join(f'<li class="rv"><b>{E(n["v"])}{"<i>" + E(n["u"]) + "</i>" if n.get("u") else ""}</b><span>{"<br>".join(E(x) for x in n["t"])}</span></li>' for n in st["numbers"])
            + "</ul></section>")
    lk = st["look"]
    tabs = "".join(f'<button role="tab" aria-selected="{"true" if i == 0 else "false"}" aria-controls="lp{i}" id="lt{i}"{" class=on" if i == 0 else ""}>{E(t["tab"])}</button>' for i, t in enumerate(lk["tabs"]))
    panels = "".join(f'<div role="tabpanel" id="lp{i}" aria-labelledby="lt{i}"{"" if i == 0 else " hidden"}><h3>{E(t["title"])}</h3><p>{E(t["text"])}</p></div>' for i, t in enumerate(lk["tabs"]))
    look = (f'<section class="ap-look" aria-labelledby="look-h"><p class="ap-kick rv">{E(lk["kick"])}</p><h2 class="ap-h2 rv" id="look-h">{E(lk["title"])}</h2><div class="ap-lookgrid">'
            f'<div class="ap-tabs" role="tablist" aria-label="จุดเด่นของ {E(name)}">{tabs}</div><div class="ap-lookpanels">{panels}</div>'
            f'<div class="ap-lookimg" aria-hidden="true"><div class="zoom" id="zoom" data-ring="{E(json.dumps(lk["ring"]))}"><img src="{img_base}{E(v0["image_path"])}" width="{int(im["width"])}" height="{int(im["height"])}" alt="" loading="lazy" decoding="async"><span class="ring" id="ring"></span></div></div></div></section>')

    def chips(c):
        return '<ul class="ap-chips l">' + "".join(f"<li>{E(a)} <small>{E(b)}</small></li>" for a, b in c) + "</ul>"
    ico = {"usb": '<rect x="13" y="12" width="14" height="22" rx="3"/><path d="M16 12V6M24 12V6"/>',
           "stream": '<circle cx="9" cy="31" r="2.6"/><path d="M9 21a10 10 0 0 1 10 10M9 12a19 19 0 0 1 19 19M9 3a28 28 0 0 1 28 28"/>',
           "cloud": '<path d="M11 30a7 7 0 0 1 0-14 9 9 0 0 1 17-3 7.5 7.5 0 0 1 1 17z"/>'}
    beats3d = "".join('<div class="ap-b">' + f'<p class="ap-kick l">{E(b["kick"])}</p><h2 class="ap-big">' + "".join(f'<span class="l">{E(x)}</span>' for x in b["lines"]) + "</h2>"
                      + (f'<p class="ap-sub l">{E(b["sub"])}</p>' if b.get("sub") else "") + (chips(b["chips"]) if b.get("chips") else "") + "</div>" for b in st["beats"])
    src = "".join(f'<div class="ap-chip"><svg viewBox="0 0 40 40">{ico[c["k"]]}</svg><span><b>{E(c["t"])}</b><small>{E(c["s"])}</small></span></div>' for c in st["sources"])
    cfg = {"m3": origin_of(img_base) + "/storage/v1/object/public/product-3d/", "models": st["models"], "labels": st["labels"], "screens": st.get("screens", {}),
           "lib": [{"k": c["k"], "t": c["screen"], "s": c["s"]} for c in st["sources"]]}
    stage = ('<section class="ap-scrolly" id="sc" aria-label="เรื่องเด่นของ ' + E(name) + '" hidden data-cfg="' + E(json.dumps(cfg, ensure_ascii=False)) + '"><div class="ap-pin">'
             '<a class="ap-skip" href="#visit">ข้ามส่วนเล่าเรื่อง</a><canvas id="gl" aria-hidden="true"></canvas>'
             '<svg class="ap-lines" id="lines" aria-hidden="true"><path/><path/><path/><circle/><circle/><circle/></svg>'
             f'<div class="ap-bt">{beats3d}</div><div class="ap-src" aria-hidden="true">{src}</div>'
             f'<div class="ap-hid" aria-hidden="true"><b>{E(st["hid"]["t"])}</b><small>{E(st["hid"]["s"])}</small></div>'
             + '<span class="ap-tag" aria-hidden="true"></span>' * 6 + f'<div class="ap-prog" aria-hidden="true"><i></i></div><p class="ap-cap">{E(st["caption"])}</p></div></section>')
    still = ('<section class="ap-story" id="sf">' + "".join(
        f'<div class="ap-beat rv"><p class="ap-kick">{E(b["kick"])}</p><h2 class="ap-big">{"<br>".join(E(x) for x in b["lines"])}</h2>'
        + (f'<p class="ap-sub">{E(b["sub"])}</p>' if b.get("sub") else "") + (chips(b["chips"]).replace(' class="ap-chips l"', ' class="ap-chips"') if b.get("chips") else "") + "</div>" for b in st["static"]) + "</section>")
    visit = ('<section class="ap-dark ap-visit" id="visit"><p class="ap-kick rv">ลองเครื่องจริง</p><h2 class="ap-h2 rv">แวะที่ร้านได้</h2>'
             '<p class="ap-sub rv">Lido Connect ชั้น 2, Siam Square Soi 3 ปทุมวัน กรุงเทพฯ 10330<br>เปิดทุกวัน 12:00–20:00 น.</p>'
             f'<p class="ap-visit-cta rv">{line_btn(msg, "ถามรุ่นนี้ทาง LINE")}'
             '<a class="btn sec" href="https://maps.google.com/?cid=14947686714332238791" target="_blank" rel="noopener">เปิดแผนที่</a></p></section>')
    specs = f'<section class="ap-specsec"><h2 class="ap-h2 rv">สเปกทั้งหมด</h2>{specs_tbl}</section>' if specs_tbl else ""
    more = f'<section class="ap-more">{setsec}<div class="rv" id="prel" hidden><h2 class="ap-h3">รุ่นอื่นในหมวดเดียวกัน</h2><div class="rel"></div></div></section>'
    return crumb + hero + review + nums + look + stage + still + visit + specs + more


def origin_of(img_base):
    return re.match(r"https://[a-z0-9.-]+\.supabase\.co", img_base).group(0)


def product_page(sl, p):
    api, key = book_backend()
    origin = re.match(r"https://[a-z0-9.-]+\.supabase\.co", api).group(0)
    path = f"{A.shop}{sl}/"
    name, brand, g = p["name"], p["brand"], p["group"]
    gl = GROUP_LABEL[g]
    ids = [v["id"] for v in p["variants"]]
    img_base = origin + "/storage/v1/object/public/product-images/"
    multi = len(p["variants"]) > 1
    shop_models = load(os.path.join(SITE, "data", "shop-3d.json"))["models"]
    local3d = {i: {"f": shop_models[i]["file"], "o": bool(shop_models[i].get("override"))} for i in ids if i in shop_models}
    figs = ""
    for i, v in enumerate(p["variants"]):
        lab = v.get("label") or v["name"]
        cap = f'<figcaption>{E(lab)}</figcaption>' if multi else ""
        figs += f'<figure><img src="{img_base}{E(v["image_path"])}" width="640" height="480" alt="{E(lab)}" decoding="async"{"" if i else " fetchpriority=high"}>{cap}</figure>'
    specs = ""
    if p.get("highlights"):
        specs += '<section class="psec"><h2>จุดเด่น</h2><ul>' + "".join(f"<li>{E(x)}</li>" for x in p["highlights"]) + "</ul></section>"
    if p.get("specs"):
        specs += ('<section class="psec"><h2>สเปกสำคัญ</h2><table class="specs"><tbody>' + "".join(f'<tr><th scope="row">{E(a)}</th><td>{E(b)}</td></tr>' for a, b in p["specs"]) + "</tbody></table>"
                  + (f'<p class="src">ข้อมูลจากหน้าทางการของผู้ผลิต ตรวจเมื่อ {E(p["checked"])} · ' + " · ".join(f'<a href="{E(u)}" rel="noopener">{E((p.get("source_labels") or [])[i:i + 1] and p["source_labels"][i] or re.sub("^www[.]", "", urllib.parse.urlparse(u).netloc))}</a>' for i, u in enumerate(p["sources"])) + "</p>" if p.get("sources") and p.get("checked") else "") + "</section>")
    if p.get("works_with"):
        specs += '<section class="psec"><h2>ใช้งานร่วมกับ</h2><ul>' + "".join(f"<li>{E(x)}</li>" for x in p["works_with"]) + "</ul></section>"
    names_up = {v["name"].upper() for v in p["variants"]}
    sets = [s for s in load(os.path.join(SITE, "data", "shop-sets.json"))["sets"] if any(it["name"].upper() in names_up for it in s["items"])]
    setsec = ""
    if sets:
        setsec = ('<section class="psec"><h2>ชุดอุปกรณ์ที่มีรุ่นนี้</h2><ul>' + "".join(f'<li>{E(s["title"])}</li>' for s in sets)
                  + f'</ul><p class="note">ดูโมเดล 3 มิติของชุดและราคาแยกชิ้นได้ที่หน้า <a href="{A.shop}">SHOP</a></p></section>')
    rel = '<section class="psec" id="prel" hidden><h2>รุ่นอื่นในหมวดเดียวกัน</h2><div class="rel"></div></section>'
    vid = SHOP_VIDEOS.get(sl)
    vsec, vcls = "", ""
    if vid and vid.get("file") and vid.get("poster"):
        base = origin + "/storage/v1/object/public/product-videos/"
        vcls = " hasv"
        yt = ""
        if vid.get("yt"):
            yt = (f'<button class="btn sec" type="button" id="vyt" data-yt="{E(vid["yt"])}">ดูรีวิวเต็มบน YouTube</button>'
                  '<p class="vhint">ก่อนกดปุ่มนี้ หน้านี้ไม่เรียกข้อมูลใดจาก YouTube เมื่อกด เบราว์เซอร์ของคุณจะเชื่อมต่อ YouTube (youtube-nocookie.com)</p>')
        vsec = (f'<section class="pvid psec" id="pvid" aria-label="วิดีโอรีวิว {E(name)}"><h2>วิดีโอรีวิว {E(name)}</h2><div class="vbox">'
                f'<video muted loop playsinline preload="none" poster="{base}{E(vid["poster"])}" src="{base}{E(vid["file"])}" aria-label="วิดีโอรีวิว {E(name)} (มีเสียงพากย์ กดเปิดเสียงได้)"></video>'
                '<div class="vctl"><button class="btn" type="button" id="vplay">เล่น</button><button class="btn" type="button" id="vsnd">เปิดเสียง</button></div></div>'
                '<p class="vhint">คลิปนี้มีเสียงพากย์และซับไทยในภาพ กด "เปิดเสียง" เพื่อฟังเสียงพากย์</p>' + yt + "</section>")
    cfg = {"rest": origin + "/rest/v1/web_products", "key": key, "ids": ids, "names": [{"id": v["id"], "name": v.get("label") or v["name"]} for v in p["variants"]], "name": name, "brand": brand, "group": g,
           "pages": PRODUCT_PATH, "shop": A.shop, "m3base": origin + "/storage/v1/object/public/product-3d/", "local3d": local3d}
    js = PROD_JS.replace("@@CFG@@", json.dumps(cfg, ensure_ascii=False))
    crumb = (f'<nav class="crumb" aria-label="เส้นทาง"><a href="{A.home}">หน้าแรก</a><span aria-hidden="true">/</span><a href="{A.shop}">SHOP</a><span aria-hidden="true">/</span>'
             f'<a href="{A.shop}#catalog">{E(gl)}</a><span aria-hidden="true">/</span><span aria-current="page">{E(name)}</span></nav>')
    summ = f'<section class="psec"><p class="sum">{E(p["summary"])}</p></section>' if p.get("summary") else ""
    rows_p = {v["id"]: SNAPSHOT[v["id"]] for v in p["variants"] if v["id"] in SNAPSHOT}
    st = SHOP_STAGE.get(sl)
    if st:
        # scroll-story layout: same price snapshot / live script / JSON-LD as the standard page, different <main>
        crumb_s = crumb
        tbl = ""
        if p.get("specs"):
            tbl = ('<table class="ap-specs"><tbody>' + "".join(f'<tr><th scope="row">{E(a)}</th><td>{E(b)}</td></tr>' for a, b in p["specs"]) + "</tbody></table>"
                   + (f'<p class="src">ข้อมูลจากหน้าทางการของผู้ผลิต ตรวจเมื่อ {E(p["checked"])} · ' + " · ".join(f'<a href="{E(u)}" rel="noopener">{E((p.get("source_labels") or [])[i:i + 1] and p["source_labels"][i] or re.sub("^www[.]", "", urllib.parse.urlparse(u).netloc))}</a>' for i, u in enumerate(p["sources"])) + "</p>" if p.get("sources") and p.get("checked") else ""))
        sets_ap = setsec.replace('<section class="psec"><h2>', '<div class="rv"><h2 class="ap-h3">').replace("</h2><ul>", "</h2><ul>").replace('<p class="note">', '<p class="ap-note">').replace("</p></section>", "</p></div>") if setsec else ""
        body = story_main(sl, p, st, vid, origin + "/storage/v1/object/public/product-videos/", crumb_s, rows_p, img_base, sets_ap, tbl)
        desc = SS.desc_of(p)
        prod = SS.ld_product(sl, p, {v["id"]: SNAPSHOT[v["id"]] for v in p["variants"] if v["id"] in SNAPSHOT}, path, SNAP_VALID)
        crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "หน้าแรก", "item": ORIGIN + "/"}, {"@type": "ListItem", "position": 2, "name": "SHOP", "item": ORIGIN + "/shop/"},
            {"@type": "ListItem", "position": 3, "name": gl, "item": ORIGIN + "/shop/#catalog"}, {"@type": "ListItem", "position": 4, "name": name, "item": ORIGIN + path}]}
        he = (f'<link rel="stylesheet" href="/assets/css/shop-stage.css?v={asset_ver("assets/css/shop-stage.css")}">\n')
        sc_ = f'<script src="/assets/js/shop-stage.js?v={asset_ver("assets/js/shop-stage.js")}" defer></script>\n'
        return shell(path, f"{name} {gl} {brand} ราคาและรายละเอียด — DJ LAB SIAM", desc, body, robots="noindex,follow", ld=[prod, crumbs], active="shop", script=js + sc_, css_extra=PROD_CSS_BASE, head_extra=he, main_cls="ap", line_msg=f"สนใจ {name}")
    top = (f'<div class="top3{vcls}"><div class="phead"><span class="br">{E(brand)} · {E(gl)}</span><h1>{E(name)}</h1></div>'
           f'<div class="pmedia"><div class="art">{figs}</div><div class="d3row" id="d3row" hidden></div></div>'
           f'<div class="pbuy">{SS.region(p, rows_p, A.shop)}</div>{vsec}</div>')
    body = (crumb + top + f'<div class="lower">{summ}{specs}{setsec}{rel}</div>'
            '<section class="psec"><h2>แวะลองเครื่องจริงที่ร้าน</h2><p>Lido Connect ชั้น 2, Siam Square Soi 3 ปทุมวัน กรุงเทพฯ 10330 · เปิดทุกวัน 12:00–20:00 น.</p>'
            '<p><a class="btn sec" href="https://maps.google.com/?cid=14947686714332238791" target="_blank" rel="noopener">เปิดแผนที่ ' + ic("ext", 18) + '</a></p></section>')
    desc = SS.desc_of(p)
    prod = SS.ld_product(sl, p, {v["id"]: SNAPSHOT[v["id"]] for v in p["variants"] if v["id"] in SNAPSHOT}, path, SNAP_VALID)
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "หน้าแรก", "item": ORIGIN + "/"}, {"@type": "ListItem", "position": 2, "name": "SHOP", "item": ORIGIN + "/shop/"},
        {"@type": "ListItem", "position": 3, "name": gl, "item": ORIGIN + "/shop/#catalog"}, {"@type": "ListItem", "position": 4, "name": name, "item": ORIGIN + path}]}
    return shell(path, f"{name} {gl} {brand} ราคาและรายละเอียด — DJ LAB SIAM", desc, body, robots="noindex,follow", ld=[prod, crumbs], active="shop", script=js, css_extra=PROD_CSS, line_msg=f"สนใจ {name}")


# ───────── /member/ (member sign-in · linked from the menu, noindex, no Meta Pixel, no pop-up) ─────────
MEMBER_CSS = """
div.mem{max-width:560px;margin:0 auto;display:grid;gap:18px}
.mem .card{background:#fff;border:1px solid var(--lab-line);border-radius:var(--radius-lg,24px);padding:28px;display:grid;gap:16px}
.mem h2{font-size:24px}
.mem label{display:grid;gap:6px;font-weight:600;font-size:15px}
.mem input{font:400 17px var(--font-family-body);min-height:52px;padding:12px 16px;border:1.5px solid var(--lab-line);border-radius:14px;background:#faf9f6;width:100%}
.mem input:focus{outline:3px solid var(--text-primary);outline-offset:2px}
.mem .hint{font-weight:400;font-size:13px;color:var(--text-muted)}
.mem .btn{justify-content:center;width:100%;min-height:52px}
.mem .btn[disabled]{opacity:.6;cursor:not-allowed}
.mem .mm{margin:0;padding:12px 14px;border-radius:12px;background:var(--lab-tint);color:var(--brand-press,#8f0f16);font-size:15px}
.mem .mm.ok{background:#EEF6EF;color:#1F5130}
.mem [hidden]{display:none!important}
.mem .lk{background:none;border:0;padding:8px 0;font:600 15px var(--font-family-body);text-decoration:underline;cursor:pointer;color:inherit;min-height:44px}
.mem .help{font-size:14px;color:var(--text-muted)}
.mem dl{display:grid;grid-template-columns:auto 1fr;gap:8px 16px;margin:0}
.mem dt{color:var(--text-muted)}.mem dd{margin:0;font-weight:600}
.mem .bd{display:grid;gap:12px;border-top:1px solid var(--lab-line);padding-top:18px}.mem .bd h3{font-size:19px;margin:0}
.mem .bd .cf{display:grid;gap:10px;padding:14px;border:1.5px solid var(--brand-base);border-radius:14px;background:var(--lab-tint)}
.mem .bd a.lk2{font-weight:600;min-height:44px;display:inline-flex;align-items:center}
"""


# LIFF app "DJ LAB Member" (own app: Endpoint https://djlabsiam.com/member/ · scope openid · same LINE Login channel as the booking LIFF). /book/ keeps its own LIFF_ID.
MEMBER_LIFF_ID = "2010938781-AaiycM1b"


def sf_script_tag():
    # shared Signal Flow progress rules (member.js and gamehub.js both use them) — must load before them
    with io.open(os.path.join(SITE, "assets", "js", "sfprogress.js"), "rb") as fh:
        v = hashlib.md5(fh.read()).hexdigest()[:8]
    return f'<script src="/assets/js/sfprogress.js?v={v}" defer></script>\n'


# Member page phase 1 (owner approved 30 Oct): card with avatar · game card · perks skeleton.
# The avatar picker stores ONE value per account (member-auth: `me` returns member.avatar · action `set_avatar`; migration 074). AVATAR_PICKER_LIVE=False hides it again.
AVATAR_PICKER_LIVE = True
AVATARS = [("vinyl", "แผ่นเสียง"), ("phones", "หูฟัง"), ("cdj", "เครื่องเล่น CDJ"), ("fader", "เฟเดอร์"), ("wave", "คลื่นเสียง"), ("user", "ไม่เลือกรูป")]


def avatar_svg(kind, c="#fff"):
    shapes = {
        "vinyl": '<circle cx="32" cy="32" r="28" fill="#111"/><circle cx="32" cy="32" r="20" fill="none" stroke="#444" stroke-width="1.5"/><circle cx="32" cy="32" r="11" fill="#BE2329"/><circle cx="32" cy="32" r="2.5" fill="#fff"/>',
        "phones": f'<path d="M14 38v-6a18 18 0 0136 0v6" fill="none" stroke="{c}" stroke-width="5" stroke-linecap="round"/><rect x="9" y="36" width="10" height="16" rx="4" fill="{c}"/><rect x="45" y="36" width="10" height="16" rx="4" fill="{c}"/>',
        "cdj": f'<rect x="10" y="12" width="44" height="40" rx="6" fill="none" stroke="{c}" stroke-width="3.5"/><circle cx="32" cy="32" r="12" fill="none" stroke="{c}" stroke-width="3.5"/><circle cx="32" cy="32" r="3" fill="{c}"/>',
        "fader": f'<rect x="28" y="8" width="8" height="48" rx="4" fill="#555"/><rect x="18" y="26" width="28" height="12" rx="3" fill="{c}"/>',
        "wave": f'<path d="M6 32h6l4-14 6 28 6-22 6 16 4-8h18" fill="none" stroke="#FFD76A" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>',
        "user": '<circle cx="32" cy="24" r="10" fill="#777"/><path d="M12 54a20 20 0 0140 0z" fill="#777"/>',
    }
    return f'<svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden="true">{shapes[kind]}</svg>'


def member_card_html():
    return ('<div class="idrow"><div class="av" id="p-av" data-k="user">' + avatar_svg("user") + '</div>'
            '<dl><dt>ชื่อ</dt><dd id="p-name"></dd><dt>รหัสสมาชิก</dt><dd id="p-code"></dd><dt>LINE</dt><dd id="p-line"></dd></dl></div>')


def member_qr_html():
    # "Show member QR": a full-screen panel with the QR (drawn by member.js from a short-lived token), the member code in big type and a 2-minute ring.
    # It only identifies the member to staff at the counter — nothing here may read like a coupon / discount / payment.
    return ('<button class="btn pri" id="b-qr" type="button" aria-haspopup="dialog">แสดง QR สมาชิก</button>',
            '<div class="qrm" id="qr-modal" hidden><div class="qp" role="dialog" aria-modal="true" aria-labelledby="qr-h">'
            '<h2 id="qr-h">QR สมาชิก</h2>'
            '<div class="qbox" id="qr-box"></div>'
            '<p class="qcode" id="qr-code" aria-label="รหัสสมาชิก"></p>'
            '<div class="qtime"><svg viewBox="0 0 56 56" width="56" height="56" aria-hidden="true"><circle class="qr-tr" cx="28" cy="28" r="24"/><circle class="qr-pg" id="qr-prog" cx="28" cy="28" r="24" transform="rotate(-90 28 28)"/></svg><span id="qr-left"></span></div>'
            '<p class="mm" id="qr-msg" role="status" hidden></p>'
            '<p class="help">ให้พนักงานสแกนที่เคาน์เตอร์ · รหัสใช้ได้ 2 นาทีและใช้ได้ครั้งเดียว · อย่าแคปหน้าจอส่งให้คนอื่น</p>'
            '<button class="btn sec" id="b-qrretry" type="button" hidden>ขอ QR ใหม่</button>'
            '<button class="btn pri" id="b-qrclose" type="button">ปิด</button></div></div>')


def member_avatar_html():
    opts = "".join(f'<button type="button" class="av-opt" data-k="{k}" aria-pressed="{"true" if k == "user" else "false"}" aria-label="{E(n)}">{avatar_svg(k)}</button>' for k, n in AVATARS)
    return (f'<section class="bd" id="p-avatar" aria-labelledby="h-avatar"{"" if AVATAR_PICKER_LIVE else " hidden"}>'
            '<h3 id="h-avatar">เลือกอวาตาร์ของคุณ</h3>'
            f'<div class="av-pick" id="av-pick" role="group" aria-label="เลือกอวาตาร์">{opts}</div>'
            '<p class="mm" id="m-avatar" role="alert" hidden></p>'
            '<button class="btn pri" id="b-avsave" data-label="บันทึกอวาตาร์" type="button" disabled>บันทึกอวาตาร์</button></section>')


def member_game_html():
    btns = "".join(game_phase_btn(n, f"{nm} · {c} ด่าน", k).replace("</a>", f'<span class="pgr" data-p="{n}"></span></a>') for n, nm, c, k in GAME_PHASES)
    return ('<section class="bd" id="p-game" aria-labelledby="h-game"><h3 id="h-game">เกม Signal Flow</h3>'
            '<div class="resume"><b id="g-state" role="status"></b><a class="btn pri" id="g-go" href="/game/signal-flow/?phase=1&amp;level=1">เริ่มเล่น Phase 1 ด่าน 1</a></div>'
            '<p class="help">นับจากเครื่องนี้ และคะแนนที่บันทึกบนบัญชี (เฉพาะผู้เข้าร่วมกระดาน)</p>'
            '<p class="help">Phase 1–2 เล่นฟรี · Phase 3 เฉพาะสมาชิก</p>'
            f'<div class="pgrid" role="group" aria-label="เลือก Phase">{btns}</div>'
            '<a class="lk2" href="/game/">ดูเกมทั้งหมด</a></section>')


def member_courses_html():
    # "My courses": filled by member.js from member-auth `my_courses` (progress + paid in full / not yet — never an amount, price or equipment model)
    return ('<section class="bd" id="p-courses" aria-labelledby="h-courses"><h3 id="h-courses">คอร์สของฉัน</h3>'
            '<p class="help" id="c-state" role="status" hidden></p><div class="cl" id="c-list"></div></section>')


PERKS = [   # member perks: the owner's own text (confirmed 30 Oct) — word for word, nothing added or left out
    ("เล่นเกม Signal Flow ได้ครบ Phase 3", " — Phase 1–2 เล่นฟรีทุกคน Phase 3 (14 ด่าน) เปิดให้เฉพาะสมาชิก"),
    ("ขึ้นกระดานคะแนน (Leader Board)", " — ตั้งชื่อเล่นแล้วเข้าร่วมกระดาน คะแนนดีที่สุดของแต่ละด่านจะบันทึกบนบัญชี เล่นต่อได้แม้เปลี่ยนเครื่อง (เฉพาะผู้ที่เข้าร่วมกระดาน)"),
    ("เลือกอวาตาร์ประจำบัญชี", " — เลือกได้ 1 ใน 6 แบบสำเร็จรูปของร้าน"),
    ("สอบถามปัญหาด้านเทคนิคกับทางร้านได้ตลอดเวลาทำการทุกช่องทาง", ""),
]


def member_perks_html():
    items = "".join(f"<li><b>{E(t)}</b>{E(d)}</li>" for t, d in PERKS)
    return ('<section class="bd" id="p-perks" aria-labelledby="h-perks"><h3 id="h-perks">สิทธิ์และประโยชน์สมาชิก</h3>'
            f'<div id="perks-body"><ol class="perks">{items}</ol></div></section>')


def member_extra_css():
    # the game card reuses the hub's phase buttons: same rules, scoped to the member page
    lines = [l.replace(".gh ", ".mem ") for l in GAME_CSS.splitlines() if (".pb" in l or ".pgrid" in l or ".stamp" in l)]
    return ("\n".join(lines) + "\n"
            ".mem .idrow{display:flex;gap:16px;align-items:center}.mem .idrow dl{flex:1;min-width:0}\n"
            ".mem .av{width:76px;height:76px;border-radius:50%;background:#d8d4c8;overflow:hidden;flex:none;border:3px solid #111}\n"
            ".mem .av[data-k=vinyl]{background:#faf9f6}.mem .av[data-k=phones],.mem .av[data-k=cdj]{background:#2a2a2a}.mem .av[data-k=fader]{background:#BD2026}.mem .av[data-k=wave]{background:#111}\n"
            ".mem .av-pick{display:flex;flex-wrap:wrap;gap:10px}\n"
            ".mem .av-opt{width:64px;height:64px;border-radius:50%;border:2px solid var(--lab-line);background:#d8d4c8;padding:0;cursor:pointer;display:grid;place-items:center;overflow:hidden}\n"
            ".mem .av-opt[data-k=vinyl]{background:#faf9f6}.mem .av-opt[data-k=phones],.mem .av-opt[data-k=cdj]{background:#2a2a2a}.mem .av-opt[data-k=fader]{background:#BD2026}.mem .av-opt[data-k=wave]{background:#111}\n"
            ".mem .av-opt[aria-pressed=true]{border-color:#111;box-shadow:0 0 0 3px #FFD76A}\n"
            ".mem .pgrid{margin-top:4px}\n"
            ".mem .cl{display:grid;gap:14px}.mem .cc{display:grid;gap:10px;padding:16px;border:1.5px solid #111;border-radius:14px;background:#fff;min-width:0}.mem .cc p{margin:0}\n"
            ".mem .cct{display:flex;flex-wrap:wrap;gap:8px 10px;align-items:flex-start;justify-content:space-between}.mem .cct h4{margin:0;font:800 18px/1.3 var(--font-family-display);overflow-wrap:anywhere;flex:1 1 180px}\n"
            ".mem .bdg{display:inline-flex;align-items:center;justify-self:start;min-height:28px;padding:0 12px;border-radius:999px;border:1.5px solid #111;background:var(--lab-paper);font:700 14px var(--font-family-display)}\n"
            ".mem .bdg.live{background:#111;color:#fff}.mem .bdg.wait{background:#FFF4D1;border-color:#8a6d00;color:#5c4900}.mem .bdg.done,.mem .bdg.paid{background:#EEF6EF;border-color:#1F5130;color:#1F5130}.mem .bdg.off{background:#efede7;border-color:#aaa;color:#666}.mem .bdg.due{background:var(--lab-tint);border-color:var(--brand-base);color:var(--brand-press,#8f0f16)}\n"
            ".mem .cp{height:12px;border-radius:999px;background:#efede7;border:1px solid var(--lab-line);overflow:hidden}.mem .cp span{display:block;height:100%;background:var(--brand-base);border-radius:999px}\n"
            ".mem .cn{font:700 16px var(--font-family-display);overflow-wrap:anywhere}.mem .cc dl{font-size:15px}.mem .cc dd{overflow-wrap:anywhere}\n"
            ".mem .perks{margin:0;padding-left:22px;display:grid;gap:10px}\n"
            ".mem .resume{display:grid;gap:10px;padding:14px;border:1.5px solid #111;border-radius:14px;background:var(--lab-paper)}.mem .resume b{font:800 18px var(--font-family-display)}\n"
            ".qrm{position:fixed;inset:0;z-index:2000;background:rgba(15,15,15,.6);display:grid;place-items:center;overflow-y:auto;overscroll-behavior:contain}\n"
            ".qrm .qp{width:100%;max-width:460px;min-height:100%;box-sizing:border-box;padding:24px 16px;background:#fff;display:grid;gap:14px;justify-items:center;align-content:center;text-align:center}\n"
            ".qrm .qp .btn{max-width:340px}\n"
            ".qrm .qbox{width:min(88vw,52vh,380px);aspect-ratio:1;background:#fff;border:1px solid var(--lab-line);border-radius:12px;overflow:hidden;display:grid;place-items:center}\n"
            ".qrm .qbox svg{display:block;width:100%;height:100%}\n"
            ".qrm .qcode{margin:0;font:800 40px/1.15 var(--font-family-display);letter-spacing:.1em;overflow-wrap:anywhere}\n"
            ".qrm .qtime{display:flex;align-items:center;gap:12px;font:700 20px var(--font-family-display)}\n"
            ".qrm .qtime svg circle{fill:none;stroke-width:5}.qrm .qr-tr{stroke:var(--lab-line)}.qrm .qr-pg{stroke:var(--brand-base);stroke-dasharray:150.8;stroke-dashoffset:0;stroke-linecap:round}\n"
            "@media (prefers-reduced-motion:no-preference){.qrm .qr-pg{transition:stroke-dashoffset 1s linear}}\n"
            "@media (min-width:700px){.qrm .qp{min-height:0;border-radius:24px;padding:28px 24px}}\n"
            ".mem .pb .pgr{font:700 12.5px var(--font-family-body);color:#333}.mem .pb .pgr:empty{display:none}.mem .pb.mem .pgr{color:#fff}\n")



def member_page():
    api, key = book_backend()
    fn = api.replace("/rest/v1/rpc/", "/functions/v1/member-auth")
    with io.open(os.path.join(SITE, "assets", "js", "member.js"), "rb") as fh:
        ver = hashlib.md5(fh.read()).hexdigest()[:8]

    def view(i, title, inner):
        return f'<section class="card" id="v-{i}" hidden aria-labelledby="h-{i}"><h2 id="h-{i}">{title}</h2>{inner}</section>'
    help_ = ('<p class="help">ไม่ได้รับรหัส หรือยังไม่เคยให้อีเมลกับร้าน ติดต่อพนักงานที่ร้าน (เปิด 12:00–20:00) หรือทัก LINE @djlabsiam · '
             'ถ้ารอสักครู่ยังไม่เห็นอีเมล ลองตรวจกล่องสแปมด้วย</p>')
    views = (
        view("boot", "กำลังโหลด…", '<p class="help" role="status">กำลังตรวจสอบการเข้าสู่ระบบ</p>')
        + view("login", "เข้าสู่ระบบสมาชิก",
               '<form id="f-login" novalidate style="display:grid;gap:16px">'
               '<label>รหัสสมาชิก<input id="l-code" inputmode="numeric" autocomplete="username" required><span class="hint">เลขรหัสสมาชิกที่ร้านให้ไว้</span></label>'
               '<label>รหัสผ่าน<input id="l-pw" type="password" autocomplete="current-password" required></label>'
               '<button class="btn pri" id="b-login" data-label="เข้าสู่ระบบ" type="submit">เข้าสู่ระบบ</button>'
               '<p class="mm" id="m-login" role="alert" hidden></p></form>'
               '<button class="lk" id="go-first" type="button">เข้าใช้ครั้งแรก / ลืมรหัสผ่าน</button>'
               '<p class="help">ไม่ได้เป็นสมาชิกร้าน? <a href="/account/">สมัครหรือเข้าสู่ระบบเพื่อเล่นเกม</a> และส่งคะแนนขึ้นกระดาน</p>')
        + view("first", "เข้าใช้ครั้งแรก / ลืมรหัสผ่าน",
               '<p class="help">กรอกรหัสสมาชิกและเบอร์โทรที่ลงทะเบียนกับร้าน ระบบจะส่งรหัสยืนยัน 6 หลักไปที่อีเมลที่ร้านมีไว้ (ถ้ามี) เพื่อให้คุณตั้งรหัสผ่านของตัวเอง</p>'
               '<form id="f-first" novalidate style="display:grid;gap:16px">'
               '<label>รหัสสมาชิก<input id="f-code" inputmode="numeric" autocomplete="off" required></label>'
               '<label>เบอร์โทรที่ลงทะเบียนกับร้าน<input id="f-phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="0xx-xxx-xxxx" required></label>'
               '<button class="btn pri" id="b-first" data-label="ส่งรหัสยืนยัน" type="submit">ส่งรหัสยืนยัน</button>'
               '<p class="mm" id="m-first" role="alert" hidden></p></form>' + help_
               + '<button class="lk" id="go-login" type="button">กลับไปเข้าสู่ระบบ</button>')
        + view("verify", "ใส่รหัสยืนยันและตั้งรหัสผ่าน",
               '<p class="mm ok" id="m-verify" role="status" hidden></p>'
               '<form id="f-verify" novalidate style="display:grid;gap:16px">'
               '<label>รหัสยืนยัน 6 หลักจากอีเมล<input id="v-otp" inputmode="numeric" maxlength="6" autocomplete="one-time-code" required></label>'
               '<label>รหัสผ่านใหม่<input id="v-pw" type="password" autocomplete="new-password" required>'
               '<span class="hint">ยาวอย่างน้อย 10 ตัวอักษร ไม่ใช่ตัวเลขล้วน ไม่ใช่ตัวอักษรตัวเดียวซ้ำกัน</span></label>'
               '<label>ยืนยันรหัสผ่านใหม่<input id="v-pw2" type="password" autocomplete="new-password" required></label>'
               '<button class="btn pri" id="b-verify" data-label="ตั้งรหัสผ่านและเข้าสู่ระบบ" type="submit">ตั้งรหัสผ่านและเข้าสู่ระบบ</button></form>'
               '<button class="btn sec" id="b-resend" data-label="ขอรหัสใหม่" type="button" disabled>ขอรหัสใหม่</button>' + help_
               + '<button class="lk" id="back-first" type="button">กลับไปแก้รหัสสมาชิก/เบอร์โทร</button>')
        + view("line", "ผูก LINE กับบัญชีสมาชิก",
               '<p class="help">ตั้งรหัสผ่านสำเร็จแล้ว คุณผูก LINE กับบัญชีสมาชิกได้ (ไม่บังคับ ข้ามไปก่อนแล้วกลับมาผูกทีหลังจากหน้าสมาชิกได้) เมื่อกดผูก ระบบจะเปิดหน้าเข้าสู่ระบบของ LINE</p>'
               '<button class="btn pri" id="b-line" data-label="ผูก LINE" type="button">ผูก LINE</button>'
               '<button class="btn sec" id="b-skip" data-label="ข้ามไปก่อน" type="button">ข้ามไปก่อน</button>'
               '<p class="mm" id="m-line" role="alert" hidden></p>')
        + view("profile", "สมาชิก DJ LAB SIAM",
               member_card_html() + member_qr_html()[0] +
               '<button class="btn pri" id="b-linkline" data-label="ผูก LINE" type="button" hidden>ผูก LINE</button>'
               '<p class="mm" id="m-profile" role="alert" hidden></p>'
               + member_courses_html() + member_avatar_html() + member_game_html() +
               '<section class="bd" id="p-board" aria-labelledby="h-board" hidden>'
               '<h3 id="h-board">กระดานคะแนนเกม Leader Board</h3>'
               '<p class="help" id="bd-state" role="status"></p>'
               '<form id="f-nick" novalidate style="display:grid;gap:12px">'
               '<label>ชื่อเล่นบนกระดาน<input id="n-nick" maxlength="16" autocomplete="off" autocapitalize="off" spellcheck="false">'
               '<span class="hint">ยาว 3–16 ตัว ใช้ไทย อังกฤษ ตัวเลข ช่องว่าง . _ - ได้ · ไม่ควรใช้ชื่อจริงหรือข้อมูลติดต่อ · เปลี่ยนได้วันละ 5 ครั้ง</span></label>'
               '<button class="btn pri" id="b-nick" data-label="เข้าร่วมกระดาน" type="submit">เข้าร่วมกระดาน</button></form>'
               '<p class="mm" id="m-board" role="alert" hidden></p>'
               '<button class="btn sec" id="b-hide" data-label="ซ่อนจากกระดาน" type="button" hidden>ซ่อนจากกระดาน</button>'
               '<button class="btn sec" id="b-del" data-label="ลบคะแนนทั้งหมดของฉัน" type="button" hidden>ลบคะแนนทั้งหมดของฉัน</button>'
               '<div class="cf" id="bd-cf" role="alertdialog" aria-labelledby="bd-cft" hidden>'
               '<b id="bd-cft">ลบคะแนนและชื่อเล่นทั้งหมดของคุณ?</b><span>ลบแล้วย้อนกลับไม่ได้ ต้องเล่นใหม่เพื่อกลับขึ้นกระดาน</span>'
               '<span>ความคืบหน้าของเกมที่บันทึกในบัญชีจะหายด้วย ถ้าเปิดเกมจากเครื่องอื่น จะต้องเล่นใหม่ตั้งแต่ Phase 1</span>'
               '<button class="btn pri" id="b-delyes" data-label="ยืนยันลบทั้งหมด" type="button">ยืนยันลบทั้งหมด</button>'
               '<button class="btn sec" id="b-delno" type="button">ยกเลิก</button></div>'
               '<a class="lk2" href="/game/#leaderboard">ดู Leader Board</a></section>'
               + member_perks_html() +
               '<button class="btn sec" id="b-logout" data-label="ออกจากระบบ" type="button">ออกจากระบบ</button>'))
    with io.open(os.path.join(SITE, "assets", "js", "qrcode.js"), "rb") as fh:
        qv = hashlib.md5(fh.read()).hexdigest()[:8]
    with io.open(os.path.join(SITE, "assets", "js", "member-qr.js"), "rb") as fh:
        qj = hashlib.md5(fh.read()).hexdigest()[:8]
    with io.open(os.path.join(SITE, "assets", "js", "member-courses.js"), "rb") as fh:
        cj = hashlib.md5(fh.read()).hexdigest()[:8]
    body = ('<section class="hero"><h1>สมาชิก DJ LAB SIAM</h1><p class="lede">เข้าสู่ระบบด้วยรหัสสมาชิกและรหัสผ่านของคุณ</p></section>'
            f'<div class="mem" id="mem" data-qrlib="/assets/js/qrcode.js?v={qv}" data-fn="{E(fn)}" data-rest="{E(api)}" data-key="{E(key)}" data-liff="{MEMBER_LIFF_ID}" data-line="1" data-games="{E(fn.replace("member-auth", "game-scores"))}">{views}'
            + member_qr_html()[1] +
            '<noscript><p class="mm">ต้องเปิด JavaScript เพื่อเข้าสู่ระบบสมาชิก</p></noscript></div>')
    return shell("/member/", "เข้าสู่ระบบสมาชิก — DJ LAB SIAM", "เข้าสู่ระบบสมาชิก DJ LAB SIAM", body, robots="noindex,nofollow", css_extra=MEMBER_CSS + member_extra_css(), bare=True, active="member",
                 script=sf_script_tag() + f'<script src="/assets/js/member-qr.js?v={qj}" defer></script>\n<script src="/assets/js/member-courses.js?v={cj}" defer></script>\n<script src="/assets/js/member.js?v={ver}" defer></script>\n')


# ───────── /account/ (general-user account: LINE or Google, no password · noindex, no Meta Pixel, no pop-up — same as /member/) ─────────
ACCOUNT_LINE_CHANNEL = "2010938781"   # LINE Login channel (web login, no LIFF). redirect_uri is fixed to https://djlabsiam.com/account/ in account.js
ACCOUNT_GOOGLE_CLIENT_ID = ""         # Google OAuth Web client ID (public). Empty = the Google button is hidden until the owner creates it
ACCOUNT_POLICY_VERSION = "v1"
ACCOUNT_CSS = """
.mem .ck{display:flex;gap:12px;align-items:flex-start;font-weight:400;font-size:15px;line-height:1.5}
.mem .ck input{width:26px;min-width:26px;height:26px;min-height:26px;margin:1px 0 0;padding:0;accent-color:var(--brand-base)}
.mem .consent{display:grid;gap:12px;padding:16px;border:1.5px solid var(--lab-line);border-radius:14px;background:#faf9f6}
.mem .consent legend{font-weight:700;font-size:16px;padding:0 6px}
.mem .opt{color:var(--text-muted);font-size:13px}
.mem .gbtn{display:grid;justify-items:center;min-height:44px}
.mem .btn.dn{border-color:#8f0f16;color:#8f0f16}
"""


def account_consent(prefix):
    """the two consent boxes (never pre-ticked). 1 = required, 2 = optional and independent of using the service. Box 3 (analytics) is cut until some analysis really runs (Internal Data Manager, 15 Nov) — account.js always sends analytics:false. Wording = draft v1 (20261115-privacy-web-account-draft.md §1), not yet approved by the owner"""
    return ('<fieldset class="consent"><legend>ความยินยอม</legend>'
            f'<label class="ck"><input type="checkbox" id="{prefix}1"><span>ฉันได้อ่านและยอมรับ <a href="/privacy.html" target="_blank" rel="noopener">นโยบายความเป็นส่วนตัว</a> '
            'และเข้าใจว่าชื่อเล่นกับคะแนนที่ฉันส่งจะแสดงบนกระดานคะแนนสาธารณะ <span class="opt">(จำเป็น)</span></span></label>'
            f'<label class="ck"><input type="checkbox" id="{prefix}2"><span>ฉันยินยอมให้ DJ LAB SIAM ส่งข่าวสาร โปรโมชัน และกิจกรรมของร้านถึงฉัน ผ่านช่องทางที่ฉันให้ไว้ '
            '(อีเมลที่บัญชีให้มา / LINE ถ้าฉันเป็นเพื่อนกับ LINE@djlabsiam) ถอนได้ทุกเมื่อในหน้า "บัญชีของฉัน" <span class="opt">(ไม่บังคับ)</span></span></label>'
            '</fieldset>')


def account_page():
    via = "LINE หรือ Google" if ACCOUNT_GOOGLE_CLIENT_ID else "LINE"   # say only what is switched on (Google stays hidden until its client ID is set)
    api, key = book_backend()
    fn = api.replace("/rest/v1/rpc/", "/functions/v1/web-auth")
    with io.open(os.path.join(SITE, "assets", "js", "account.js"), "rb") as fh:
        ver = hashlib.md5(fh.read()).hexdigest()[:8]

    def view(i, title, inner):
        return f'<section class="card" id="v-{i}" hidden aria-labelledby="h-{i}"><h2 id="h-{i}">{title}</h2>{inner}</section>'
    login = ('<p class="help">เล่นเกมได้โดยไม่ต้องมีบัญชี ต้องเข้าสู่ระบบเฉพาะตอนจะส่งคะแนนขึ้นกระดาน สมัครและเข้าสู่ระบบด้วย ' + via + ' ได้ในขั้นตอนเดียว ไม่ต้องตั้งรหัสผ่านกับเรา</p>'
             + account_consent("c") +
             '<div class="mm" id="inapp" role="note" hidden>เบราว์เซอร์ในแอปนี้มักใช้ Google ไม่ได้ · เข้าด้วย LINE ได้เลย หรือ '
             '<a id="inapp-a" href="/account/?openExternalBrowser=1">เปิดในเบราว์เซอร์เพื่อใช้ Google</a></div>'
             '<button class="btn pri" id="b-line" data-label="เข้าสู่ระบบด้วย LINE" type="button" disabled>เข้าสู่ระบบด้วย LINE</button>'
             '<button class="btn sec" id="b-google" data-label="เข้าสู่ระบบด้วย Google" type="button" disabled>เข้าสู่ระบบด้วย Google</button>'
             '<div class="gbtn" id="g-btn" hidden></div>'
             '<p class="mm" id="m-login" role="alert" hidden></p>'
             '<p class="help">ติ๊กยอมรับนโยบายก่อน ปุ่มเข้าสู่ระบบจึงจะกดได้ · เป็นสมาชิกร้านอยู่แล้ว? <a href="/member/">เข้าสู่ระบบสมาชิก</a></p>')
    profile = ('<dl><dt>เข้าสู่ระบบด้วย</dt><dd id="p-prov"></dd></dl>'
               '<p class="mm" id="m-profile" role="alert" hidden></p>'
               '<a class="btn pri" id="b-back" href="/game/" hidden>กลับไปเล่นเกม</a>'
               '<section class="bd" aria-labelledby="h-board"><h3 id="h-board">ชื่อเล่นบนกระดานคะแนน</h3>'
               '<p class="help" id="bd-state" role="status"></p>'
               '<form id="f-nick" novalidate style="display:grid;gap:12px">'
               '<label>ชื่อเล่น<input id="n-nick" maxlength="16" autocomplete="off" autocapitalize="off" spellcheck="false">'
               '<span class="hint">ยาว 3–16 ตัว ใช้ไทย อังกฤษ ตัวเลข ช่องว่าง . _ - ได้ · แสดงให้ทุกคนเห็น ไม่ควรใช้ชื่อจริงหรือข้อมูลติดต่อ</span></label>'
               '<button class="btn pri" id="b-nick" data-label="ตั้งชื่อเล่น" type="submit">ตั้งชื่อเล่น</button></form>'
               '<p class="mm" id="m-board" role="alert" hidden></p>'
               '<button class="btn sec" id="b-hide" data-label="ซ่อนจากกระดาน" type="button" hidden>ซ่อนจากกระดาน</button>'
               '<button class="btn sec" id="b-del" data-label="ลบคะแนนทั้งหมดของฉัน" type="button" hidden>ลบคะแนนทั้งหมดของฉัน</button>'
               '<div class="cf" id="bd-cf" role="alertdialog" aria-labelledby="bd-cft" hidden>'
               '<b id="bd-cft">ลบคะแนนและชื่อเล่นทั้งหมดของคุณ?</b><span>ลบแล้วย้อนกลับไม่ได้ ต้องเล่นใหม่เพื่อกลับขึ้นกระดาน</span>'
               '<button class="btn pri" id="b-delyes" data-label="ยืนยันลบทั้งหมด" type="button">ยืนยันลบทั้งหมด</button>'
               '<button class="btn sec" id="b-delno" type="button">ยกเลิก</button></div>'
               '<a class="lk2" href="/game/#leaderboard">ดู Leader Board</a></section>'
               '<section class="bd" aria-labelledby="h-cons"><h3 id="h-cons">ความยินยอม</h3>'
               '<p class="help" id="k-old" hidden>นโยบายความเป็นส่วนตัวมีการปรับปรุง กรุณาตรวจและบันทึกความยินยอมอีกครั้ง</p>'
               '<form id="f-consent" novalidate style="display:grid;gap:12px">' + account_consent("k") +
               '<p class="help">ถอนการยอมรับนโยบาย (ช่องแรก) = ชื่อเล่นของคุณหายจากกระดานทันทีและส่งคะแนนใหม่ไม่ได้ · เปลี่ยนใจเรื่องข่าวสารได้ทุกเมื่อ</p>'
               '<button class="btn pri" id="b-consent" data-label="บันทึกความยินยอม" type="submit">บันทึกความยินยอม</button>'
               '<p class="mm" id="m-consent" role="status" hidden></p></form></section>'
               '<section class="bd" id="p-link" aria-labelledby="h-link"><h3 id="h-link">ผูกบัญชีเพิ่ม</h3>'
               '<p class="help">ผูกอีกช่องทางหนึ่งเพื่อเข้าสู่ระบบได้ทั้งสองทาง</p>'
               '<button class="btn sec" id="b-link-line" data-label="ผูก LINE" type="button" hidden>ผูก LINE</button>'
               '<button class="btn sec" id="b-link-google" data-label="ผูก Google" type="button" hidden>ผูก Google</button>'
               '<div class="gbtn" id="g-btn-link" hidden></div>'
               '<p class="mm" id="m-link" role="alert" hidden></p></section>'
               '<section class="bd" id="p-up" aria-labelledby="h-up"><h3 id="h-up">สมาชิกร้าน</h3>'
               '<p class="help" id="up-yes" hidden>คุณเป็นสมาชิกร้านแล้ว บัญชีนี้ผูกกับสมาชิกของคุณ</p>'
               '<div id="up-no" hidden><p class="help">เป็นสมาชิก DJ LAB SIAM อยู่แล้ว? ผูกบัญชีนี้กับสมาชิกของคุณเพื่อใช้สิทธิ์สมาชิกบนกระดานคะแนน</p>'
               '<button class="btn sec" id="b-up-open" data-label="ฉันเป็นสมาชิกร้าน" type="button">ฉันเป็นสมาชิกร้าน</button>'
               '<div id="up-form" hidden>'
               '<form id="f-up1" novalidate style="display:grid;gap:12px">'
               '<label>รหัสสมาชิก<input id="up-code" maxlength="12" autocomplete="off" autocapitalize="characters" spellcheck="false"></label>'
               '<label>เบอร์โทรที่ลงทะเบียนกับร้าน<input id="up-phone" type="tel" inputmode="tel" maxlength="40" autocomplete="off"></label>'
               '<p class="help">ร้านจะส่งรหัสยืนยัน 6 หลักไปที่อีเมลที่ร้านเก็บไว้ของสมาชิก</p>'
               '<button class="btn pri" id="b-up1" data-label="ขอรหัสยืนยัน" type="submit">ขอรหัสยืนยัน</button>'
               '<button class="btn sec" id="b-up-cancel" type="button">ยกเลิก</button></form>'
               '<form id="f-up2" novalidate hidden style="display:grid;gap:12px">'
               '<label>รหัสยืนยัน 6 หลัก<input id="up-otp" inputmode="numeric" maxlength="6" autocomplete="one-time-code" spellcheck="false"></label>'
               '<p class="help" id="up-warn">ก่อนยืนยัน: ชื่อเล่นและคะแนนที่คุณเล่นไว้ในบัญชีนี้จะรวมเข้าสมาชิกของคุณ ย้อนกลับไม่ได้ · คะแนนที่คุณกดซ่อนจากกระดานไว้จะไม่ถูกย้าย · '
               'ถ้าลบบัญชีเว็บทีหลัง ข้อมูลสมาชิกที่รวมแล้วจะไม่ถูกลบ (ถ้าต้องการลบ ให้กด &quot;ลบคะแนนทั้งหมดของฉัน&quot; ก่อน)</p>'
               '<button class="btn pri" id="b-up2" data-label="ยืนยันเป็นสมาชิก" type="submit">ยืนยันเป็นสมาชิก</button>'
               '<button class="btn sec" id="b-up-resend" data-label="ขอรหัสใหม่" type="button">ขอรหัสใหม่</button>'
               '<button class="btn sec" id="b-up-cancel2" type="button">ยกเลิก</button></form>'
               '<p class="mm" id="m-up" role="alert" hidden></p></div></div></section>'
               '<section class="bd" aria-labelledby="h-del"><h3 id="h-del">ลบบัญชี</h3>'
               '<p class="help">ลบบัญชี ตัวตนที่ผูกไว้ ชื่อเล่น คะแนน และบันทึกความยินยอมของคุณทั้งหมดทันที ย้อนกลับไม่ได้</p>'
               '<p class="help" id="acc-mw">ถ้าคุณเป็นสมาชิกร้านแล้ว การลบบัญชีนี้จะลบการเข้าสู่ระบบด้วย LINE/Google และความยินยอมของคุณ แต่ชื่อเล่นและคะแนนบนกระดานสมาชิกจะยังอยู่ — ถ้าต้องการลบ ให้กด &quot;ลบคะแนนทั้งหมดของฉัน&quot; ก่อน</p>'
               '<button class="btn sec dn" id="b-acc-del" data-label="ลบบัญชีของฉัน" type="button">ลบบัญชีของฉัน</button>'
               '<div class="cf" id="acc-cf" role="alertdialog" aria-labelledby="acc-cft" hidden>'
               '<b id="acc-cft">ลบบัญชีและข้อมูลทั้งหมดของคุณ?</b><span>ชื่อเล่น คะแนน และการยินยอมจะหายทั้งหมด และเข้าสู่ระบบด้วยบัญชีนี้ต่อไม่ได้</span>'
               '<span id="acc-mw2">ถ้าคุณเป็นสมาชิกร้านแล้ว การลบบัญชีนี้จะลบการเข้าสู่ระบบด้วย LINE/Google และความยินยอมของคุณ แต่ชื่อเล่นและคะแนนบนกระดานสมาชิกจะยังอยู่ — ถ้าต้องการลบ ให้กด &quot;ลบคะแนนทั้งหมดของฉัน&quot; ก่อน</span>'
               '<button class="btn pri" id="b-acc-yes" data-label="ยืนยันลบบัญชี" type="button">ยืนยันลบบัญชี</button>'
               '<button class="btn sec" id="b-acc-no" type="button">ยกเลิก</button></div>'
               '<p class="mm" id="m-acc" role="alert" hidden></p></section>'
               '<p class="help">เป็นสมาชิกร้าน? <a href="/member/">ไปหน้าสมาชิก</a></p>'
               '<button class="btn sec" id="b-logout" data-label="ออกจากระบบ" type="button">ออกจากระบบ</button>')
    views = (view("boot", "กำลังโหลด…", '<p class="help" role="status">กำลังตรวจสอบการเข้าสู่ระบบ</p>')
             + view("login", "สมัครหรือเข้าสู่ระบบเพื่อเล่นเกม", login)
             + view("profile", "บัญชีของฉัน", profile))
    body = ('<section class="hero"><h1>บัญชีของฉัน</h1><p class="lede">สมัครหรือเข้าสู่ระบบด้วย ' + via + ' เพื่อส่งคะแนนเกมขึ้นกระดาน</p></section>'
            f'<div class="mem" id="acc" data-fn="{E(fn)}" data-games="{E(fn.replace("web-auth", "game-scores"))}" data-key="{E(key)}" data-linech="{ACCOUNT_LINE_CHANNEL}" data-gid="{E(ACCOUNT_GOOGLE_CLIENT_ID)}">{views}'
            '<noscript><p class="mm">ต้องเปิด JavaScript เพื่อเข้าสู่ระบบ</p></noscript></div>')
    return shell("/account/", "บัญชีของฉัน — DJ LAB SIAM", "สมัครหรือเข้าสู่ระบบด้วย " + via + " เพื่อเล่นเกมและส่งคะแนน", body, robots="noindex,nofollow",
                 css_extra=MEMBER_CSS + ACCOUNT_CSS, bare=True, active="",
                 script=f'<script src="/assets/js/account.js?v={ver}" defer></script>\n')


# ───────── /game/ (game hub: list of games · Leader Board placeholder) ─────────
GAME_CSS = """
.gh{max-width:1120px;margin:0 auto;display:grid;gap:34px}
.gh [hidden]{display:none!important}   /* same specificity as .lbcard{display:grid}: only !important wins whatever the order */
.gh h2{font-size:26px;margin:0}
.gh p{margin:0}
.gh .games{display:grid;gap:18px}
.gh .gc{display:grid;grid-template-columns:1fr;background:#fff;border:1.5px solid #111;border-radius:var(--radius-lg,24px);overflow:hidden}
.gh .cv{aspect-ratio:16/9;background:#0F0F0F;position:relative;overflow:hidden}
.gh .cv svg,.gh .cv img{width:100%;height:100%;display:block}
.gh .cv img{object-fit:cover}
.gh .cv .cap{position:absolute;left:8px;bottom:8px;right:8px;font:600 12px/1.4 var(--font-family-body);color:#fff;background:rgba(15,15,15,.72);padding:3px 10px;border-radius:8px;width:fit-content;max-width:calc(100% - 16px)}
.gh .in{padding:20px;display:grid;gap:12px;align-content:center}
.gh .gc h3{font-size:26px;margin:0}
.gh .meta{display:flex;flex-wrap:wrap;gap:8px}
.gh .chip2{display:inline-flex;align-items:center;min-height:30px;padding:0 12px;border-radius:999px;border:1px solid var(--lab-line);background:var(--lab-paper);font:700 14px var(--font-family-display)}
.gh .chip2.live{background:var(--brand-base);color:#fff;border-color:var(--brand-base)}
.gh .pgrid{display:grid;gap:10px;grid-template-columns:1fr 1fr}
.gh .pb{position:relative;display:grid;gap:2px;min-height:64px;padding:12px;border:1.5px solid #111;border-radius:14px;background:#fff;color:#111;text-decoration:none}
.gh .pb b{font:800 16px var(--font-family-display)}
.gh .pb span{font:600 12.5px var(--font-family-body);letter-spacing:.02em;color:#555}
a.pb:hover{background:var(--lab-paper);box-shadow:0 6px 14px rgba(15,15,15,.12)}
.gh .pb.mem{background:#111;color:#fff}.gh .pb.mem span{color:#ddd}a.pb.mem:hover{background:#2a2a2a}
.gh .pb.off{background:#efede7;border-color:#bbb;color:#777}.gh .pb.off span{color:#888}
.gh .stamp{position:absolute;top:-10px;right:-6px;transform:rotate(7deg);background:#fff;color:var(--brand-base);border:2px solid var(--brand-base);border-radius:8px;padding:0 8px;font:800 14px/22px var(--font-family-display);font-style:normal;box-shadow:0 2px 0 rgba(190,35,41,.25)}
.gh .stamp.dk{color:#fff;background:#111;border-color:#111;box-shadow:none;font-size:12.5px}
.gh .stamp.gr{color:#777;background:#efede7;border-color:#aaa;box-shadow:none;font-size:12.5px}
.gh .go{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center}
.gh .go .btn{min-height:48px;font-size:17px}
.gh .sub{font-size:14px;color:var(--text-muted)}
.gh .gc.soon{border-color:#777}
.gh .gc.soon .cv svg{filter:saturate(.75) brightness(.9)}
.gh .gc.soon .ov{position:absolute;inset:0;display:grid;place-items:center;background:rgba(0,0,0,.28)}
.gh .gc.soon .ov b{font:800 clamp(22px,4vw,34px)/1 var(--font-family-display);color:#fff;letter-spacing:.1em;border:3px solid #fff;border-radius:10px;padding:8px 16px;transform:rotate(-4deg);background:rgba(0,0,0,.35)}
.gh .gc.soon .in{color:#444}
.gh .lbcard{background:#fff;border:1.5px dashed #777;border-radius:var(--radius-lg,24px);padding:22px;display:grid;gap:12px}
.gh .lbcard .chip2{justify-self:start}
.gh .tabs2{display:flex;flex-wrap:wrap;gap:8px}
.gh .tabs2 button{min-height:44px;padding:0 16px;border-radius:999px;border:1.5px solid #111;background:#fff;font:700 15px var(--font-family-display);color:#111}
.gh .tabs2 button[aria-selected=true]{background:#111;color:#fff}
.gh .lb{width:100%;border-collapse:collapse;font-size:16px}
.gh .lb th,.gh .lb td{text-align:left;padding:12px 10px;border-bottom:1px solid var(--lab-line)}
.gh .lb th{font-size:13px;color:var(--text-muted);font-weight:700}
.gh #lb h3,.gh #lbrim h3{font:700 18px var(--font-family-display);margin:18px 0 10px}
@media(max-width:600px){.gh .lb th,.gh .lb td{padding:10px 6px}.gh .lb td{font-size:14px}.gh #rimbody td small{font-weight:400;font-size:12px;color:var(--text-muted)}}
@media(min-width:760px){.gh .gc{grid-template-columns:minmax(260px,42%) 1fr}.gh .cv{aspect-ratio:auto;min-height:250px}.gh .in{padding:26px 30px}}
"""

GAME_RED = "#BD2026"


def _svg(label, inner):
    return (f'<svg viewBox="0 0 640 360" preserveAspectRatio="xMidYMid meet" role="img" aria-label="{label}"><rect width="640" height="360" fill="#0F0F0F"/>' + inner + '</svg>')


def game_cover_floor():
    # Dance Floor Acoustics: a dance floor seen from above, two speakers and a sub, sound arcs spreading evenly
    return _svg("ภาพปกเกม Dance Floor Acoustics: ผังฟลอร์เต้นรำ ตู้ลำโพง และวงคลื่นเสียง",
                '<g fill="none" stroke="#262626" stroke-width="1"><path d="M60 60h520M60 120h520M60 180h520M60 240h520M60 300h520M60 60v240M140 60v240M220 60v240M300 60v240M380 60v240M460 60v240M540 60v240"/></g>'
                '<rect x="60" y="60" width="520" height="240" rx="12" fill="none" stroke="#fff" stroke-width="3"/>'
                '<g fill="#0F0F0F" stroke="#fff" stroke-width="3"><rect x="30" y="100" width="34" height="56" rx="6"/><rect x="30" y="204" width="34" height="56" rx="6"/><rect x="288" y="26" width="64" height="30" rx="6"/></g>'
                f'<g fill="none" stroke="{GAME_RED}" stroke-width="5" stroke-linecap="round"><path d="M100 140Q130 180 100 220"/><path d="M140 110Q190 180 140 250"/><path d="M180 84Q250 180 180 276"/><path d="M270 84Q320 140 370 84"/><path d="M250 100Q320 190 390 100"/></g>'
                '<g fill="#fff"><circle cx="470" cy="150" r="7"/><circle cx="520" cy="210" r="7"/><circle cx="430" cy="230" r="7"/><circle cx="500" cy="110" r="7"/></g>')


def game_cover_request():
    # Request Line: a booth (deck line + mixer) with request slips arriving from the crowd side
    return _svg("ภาพปกเกม Request Line: บูธดีเจกับใบคำขอเพลงที่ส่งมาจากฝูงชน",
                '<g fill="none" stroke="#fff" stroke-width="3"><rect x="150" y="190" width="340" height="100" rx="10"/><circle cx="220" cy="240" r="34"/><circle cx="420" cy="240" r="34"/><rect x="282" y="205" width="76" height="70" rx="6"/></g>'
                f'<g fill="{GAME_RED}"><circle cx="220" cy="240" r="9"/><circle cx="420" cy="240" r="9"/></g>'
                '<g fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round"><rect x="70" y="50" width="120" height="64" rx="8" transform="rotate(-6 130 82)"/><rect x="260" y="36" width="120" height="64" rx="8"/><rect x="450" y="52" width="120" height="64" rx="8" transform="rotate(6 510 84)"/></g>'
                f'<g stroke="{GAME_RED}" stroke-width="5" stroke-linecap="round"><path d="M92 72l58-6M92 92l40-4"/><path d="M282 58h76M282 78h50"/><path d="M472 72l58 6M472 92l40 4"/></g>'
                '<g fill="none" stroke="#555" stroke-width="2" stroke-dasharray="3 9" stroke-linecap="round"><path d="M130 120L200 190M320 106V190M510 124L440 190"/></g>')


def game_cover_img(slug, alt, first=False, sizes="(min-width:1200px) 480px, (min-width:760px) 42vw, 100vw"):
    # real cover from the game itself (Content Creator, 16 Nov 69; brand logos on the equipment already blurred): 3 widths, 16:9, scene only (the card carries the name and text as HTML)
    w = (640, 960, 1280)
    return (f'<img src="/assets/img/game-{slug}-960.webp" srcset="' + ", ".join(f"/assets/img/game-{slug}-{x}.webp {x}w" for x in w) + '" '
            f'sizes="{sizes}" width="1280" height="720" alt="{alt}"'
            + (' fetchpriority="high"' if first else ' loading="lazy" decoding="async"') + '>')


def game_phase_btn(n, name, kind):
    if kind == "off":
        return f'<span class="pb off" aria-disabled="true" aria-label="Phase {n} {name} เร็วๆ นี้"><b>Phase {n}</b><span>{name}</span><i class="stamp gr">เร็วๆ นี้</i></span>'
    stamp = '<i class="stamp">ฟรี!</i>' if kind == "free" else '<i class="stamp dk">สมาชิก</i>'
    who = "ฟรี" if kind == "free" else "เฉพาะสมาชิก"
    return (f'<a class="pb{" mem" if kind == "mem" else ""}" href="/game/signal-flow/?phase={n}" aria-label="เล่น Phase {n} {name} {who}">'
            f'<b>Phase {n}</b><span>{name}</span>{stamp}</a>')


GAME_PHASES = [(1, "BEGINNER", 12, "free"), (2, "AMATEUR", 14, "free"), (3, "PROFESSIONAL DJ", 14, "mem"), (4, "SOUND ENGINEER", 12, "off")]


GAME_NEXT = [   # games announced by the owner (28 Oct): names are plan names and may change when built · cover, name, one sentence, tags
    ("Dance Floor Acoustics", "วางตู้ลำโพงและซับให้เสียงดังเท่ากันทั่วฟลอร์", ["เล่นบนมือถือ"], game_cover_floor),
    ("Request Line", "คุมบูธตามคำขอเพลงของฝูงชน และแก้เหตุขัดข้องให้ทัน", ["เล่นบนมือถือ"], game_cover_request),
]


def game_resonance_card():
    # Resonance is open (game/resonance/, opened 12 Nov 69): 18 levels in 3 phases, all free, no account, no leader board
    return ('<article class="gc" aria-labelledby="rs"><div class="cv">' + game_cover_img("resonance-b", "ภาพจากเกม Resonance: แก้วไวน์ร้าวกลางฉากสีแดง") + '</div><div class="in">'
            '<h3 id="rs">Resonance</h3>'
            '<p>สแครชให้ตรงจังหวะจนแก้วแตก 3 Phase: จับจังหวะ · เปลี่ยนจังหวะ · จังหวะเลื่อน</p>'
            '<div class="meta"><span class="chip2 live">เปิดให้เล่นแล้ว</span><span class="chip2">3 Phase · 18 ด่าน เล่นฟรีทั้งหมด</span>'
            '<span class="chip2">เล่นบนมือถือ</span><span class="chip2">ใช้เครื่อง DJ</span></div>'
            '<div class="go"><a class="btn pri" href="/game/resonance/">เริ่มเล่น</a><span class="sub">ไม่ต้องสมัครสมาชิก</span></div>'
            '</div></article>')


def game_rim_card():
    # RIM is open (game/rim/, 15 Nov 69): plays the visitor's own song file, analysed in their browser (nothing uploaded) · keyboard + mouse or a DJ controller, no touch · leader board waits for the web account system
    return ('<article class="gc" aria-labelledby="rm"><div class="cv">' + game_cover_img("rim", "ภาพจากเกม RIM: โน้ตวิ่งลงทางโค้งบนขอบแผ่น พร้อมคะแนนและคำว่า PERFECT") + '</div><div class="in">'
            '<h3 id="rm">RIM</h3>'
            '<p>เลือกเพลงของคุณเอง เกมสร้างโน้ตจากเพลงให้ แล้วรับโน้ตบนขอบแผ่นให้ลงจังหวะ</p>'
            '<div class="meta"><span class="chip2 live">เปิดให้เล่นแล้ว</span><span class="chip2">เล่นบนคอม</span><span class="chip2">ใช้เครื่อง DJ</span></div>'
            '<div class="go"><a class="btn pri" href="/game/rim/">เริ่มเล่น</a><span class="sub">ไม่ต้องสมัครสมาชิก</span></div>'
            '</div></article>')


def game_soon_card(k, name, desc, tags, cover):
    chips = '<span class="chip2">เร็วๆ นี้</span>' + "".join(f'<span class="chip2">{E(t)}</span>' for t in tags)
    return (f'<article class="gc soon" aria-labelledby="gn{k}" aria-disabled="true"><div class="cv">{cover()}<div class="ov"><b>COMING SOON</b></div></div>'
            f'<div class="in"><h3 id="gn{k}">{E(name)}</h3><p>{E(desc)}</p><div class="meta">{chips}</div></div></article>')


def game_page():
    total = sum(p[2] for p in GAME_PHASES if p[3] != "off")   # levels playable now (Phase 4 is not open yet)
    api, key = book_backend()
    games_fn = api.replace("/rest/v1/rpc/", "/functions/v1/game-scores")
    btns = "".join(game_phase_btn(n, f"{nm} · {c} ด่าน", k) for n, nm, c, k in GAME_PHASES)
    # Leader Board table frame, kept hidden until the data function exists (no rows, no sample data): game tab → total score → Phase 1–4
    lb_tabs = ('<button type="button" role="tab" aria-selected="true" data-p="0">คะแนนรวมทั้งเกม</button>'
               + "".join(f'<button type="button" role="tab" aria-selected="false" data-p="{n}"{" disabled" if k == "off" else ""}>Phase {n}{" (เร็วๆ นี้)" if k == "off" else ""}</button>' for n, _, _, k in GAME_PHASES))
    body = ('<section class="hero"><h1>เกม</h1><p class="lede">เกมทดสอบทักษะเกี่ยวกับ DJ เล่นฟรี · ด่านพิเศษสำหรับสมาชิก · ดูอันดับได้ทุกคน</p></section>'
            '<div class="gh">'
            '<section aria-labelledby="gl"><h2 id="gl" class="vh">รายชื่อเกม</h2><div class="games">'
            f'<article class="gc" aria-labelledby="sf"><div class="cv">{game_cover_img("signal-flow", "ภาพจากเกม Signal Flow: โต๊ะดีเจที่ต่อสายสัญญาณครบ มีเครื่องเล่นดีเจ มิกเซอร์ เครื่องเล่นแผ่นเสียง และลำโพง", first=True)}<span class="cap">ภาพจากตัวเกม · โมเดลจำลองตามสเปก ไม่ใช่รูปสินค้าจริง</span></div><div class="in">'
            '<h3 id="sf">Signal Flow</h3>'
            '<p>ต่อสายสัญญาณให้ถูกเส้นทางจากต้นทางไปยังเครื่องผสมเสียง ยิ่งเฟสสูงยิ่งซับซ้อน</p>'
            f'<div class="meta"><span class="chip2 live">เปิดให้เล่นแล้ว</span><span class="chip2">{len(GAME_PHASES)} Phase · {total} ด่านที่เล่นได้ตอนนี้</span></div>'
            f'<div class="pgrid" role="group" aria-label="เลือก Phase">{btns}</div>'
            '<div class="go"><a class="btn pri" id="gh-go" href="/game/signal-flow/">เริ่มเล่น</a><span class="sub" id="gh-sub"></span></div>'
            '</div></article>'
            + game_resonance_card()
            + game_rim_card()
            + "".join(game_soon_card(k, *g) for k, g in enumerate(GAME_NEXT)) +
            '</div></section>'
            f'<section id="leaderboard" aria-labelledby="lbh" data-fn="{E(games_fn)}" data-rim="{E(games_fn.replace("game-scores", "rim-scores"))}" data-key="{E(key)}"><h2 id="lbh">Leader Board</h2>'
            '<div class="lbcard" id="lbsoon"><span class="chip2">เร็วๆ นี้</span>'
            '<p>กระดานอันดับกำลังจะมา ทุกคนเปิดดูอันดับได้ ผู้เล่นที่สมัครบัญชีและตั้งชื่อเล่นเท่านั้นที่ขึ้นกระดาน · อันดับรวมทั้งเกม และแยกตาม Phase</p></div>'
            f'<div id="lb" hidden><h3>Signal Flow · 10 อันดับแรก</h3><div class="tabs2" role="tablist" aria-label="เลือกอันดับ">{lb_tabs}</div>'
            '<div style="overflow-x:auto"><table class="lb" aria-live="polite"><caption class="sub" id="lbcap"></caption>'
            '<thead><tr><th>อันดับ</th><th>ชื่อเล่น</th><th>ด่านที่ผ่าน</th><th>คะแนนรวม</th><th>เวลารวม</th></tr></thead><tbody id="lbody"></tbody></table></div>'
            '<p class="sub">ทุกคนดูอันดับได้ · ผู้เล่นที่สมัครบัญชีและตั้งชื่อเล่นเท่านั้นที่ขึ้นกระดาน (ตั้งชื่อเล่นที่หน้าบัญชีของฉันหรือหน้าสมาชิก) · กระดานนี้เพื่อความสนุก</p></div>'
            '<div id="lbrim" hidden><h3>RIM · 10 อันดับแรก ตามระดับความยากของเพลง</h3><div class="tabs2" role="tablist" aria-label="เลือกระดับเพลง RIM">'
            + "".join(f'<button type="button" role="tab" aria-selected="false" data-r="{k}">Rank {k}</button>' for k in "SABCD") +
            '</div><div style="overflow-x:auto"><table class="lb" aria-live="polite"><caption class="sub" id="rimcap"></caption>'
            '<thead><tr><th>อันดับ</th><th>ผู้เล่น · เพลง</th><th>ระดับ</th><th>MISS</th><th>คะแนน</th></tr></thead><tbody id="rimbody"></tbody></table></div>'
            '<p class="sub">แสดงเฉพาะชื่อเล่นกับผลเล่น ดูกระดานเต็มได้ในหน้าเกม RIM · Resonance ยังไม่มีกระดานคะแนน</p></div>'
            '</section></div>')
    with io.open(os.path.join(SITE, "assets", "js", "gamehub.js"), "rb") as fh:
        ver = hashlib.md5(fh.read()).hexdigest()[:8]
    return shell("/game/", "เกม DJ ทดสอบทักษะ เล่นฟรี — DJ LAB SIAM",
                 "เกมทดสอบทักษะเกี่ยวกับ DJ เล่นฟรี ด่านพิเศษสำหรับสมาชิก DJ LAB SIAM สยามสแควร์ ดูอันดับได้ทุกคน", body, active="game", css_extra=GAME_CSS,
                 script=sf_script_tag() + f'<script src="/assets/js/gamehub.js?v={ver}" defer></script>\n')



def write(path, text):
    full = os.path.join(A.out, path.strip("/").replace("/", os.sep), "index.html")
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with io.open(full, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return full, len(text.encode("utf-8"))


import i18n_pages   # EN/JA pages: the languages the owner approved get hreflang on the Thai pages (none while they are drafts)
I18N_ALTS.update(i18n_pages.alts_for_thai_pages())
made = [write("/courses/", courses_page())]
for t in TEACHERS:
    made.append(write(f"/teachers/{slug(t['name'])}/", teacher_page(t)))
made.append(write("/content/", content_page()))
made.append(write("/news/sync-2026/", news_page()))
made.append(write("/member/", member_page()))
made.append(write("/account/", account_page()))
made.append(write("/game/", game_page()))
made.append(write(A.home, home_page()))
made.append(write("/demo/cdj-3000x/", demo_page()))   # after the home page: it links the home.js / home.css written there
made.append(write(A.shop, shop_page()))
for _sl, _p in SHOP_PRODUCTS.items():
    made.append(write(f"{A.shop}{_sl}/", product_page(_sl, _p)))
made += i18n_pages.build(globals())   # EN/JA pages (data/i18n/*.json), after everything else: they reuse the helpers above
for p, n in made:
    print(f"{n / 1024:6.1f} KB  {os.path.relpath(p, A.out)}")
print(f"courses.json md5 {MD5} · {len(COURSES)} courses · {len(TEACHERS)} teachers")
