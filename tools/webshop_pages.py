# -*- coding: utf-8 -*-
"""/cart/ /order/ /order-terms/ — the pages of the online shop (assets/js/webshop.js). No Meta Pixel, no pop-up, not for search engines.
build(G) gets the globals of build_pages.py."""

# DRAFT wording: the owner has not approved it. Keep the banner until the owner has; [รอยืนยัน] marks a choice that is the owner's to make.
TERMS = [
    ("การสั่งซื้อและชำระเงิน", [
        "สั่งซื้อได้โดยไม่ต้องสมัครสมาชิก ราคาสินค้ารวม VAT 7% แล้ว",
        "ชำระเต็มจำนวนด้วยการโอนเข้าบัญชีร้าน (หรือสแกน QR) ตามที่แสดงบนหน้าคำสั่งซื้อ แล้วส่งสลิปพร้อมเลขคำสั่งซื้อทาง LINE @djlabsiam",
        "ร้านกันสินค้าไว้ให้จนถึงเวลาที่แสดงบนหน้าคำสั่งซื้อ หากพ้นเวลาคำสั่งซื้อจะถูกยกเลิกอัตโนมัติ",
        "คำสั่งซื้อสมบูรณ์เมื่อร้านตรวจพบเงินเข้าบัญชีแล้ว สลิปอย่างเดียวยังไม่ถือว่าชำระ",
        "หากโอนหลังหมดเวลาหรือยอดไม่ตรง ร้านจะติดต่อเพื่อส่งของหรือคืนเงิน [รอยืนยัน]",
    ]),
    ("การรับสินค้าและจัดส่ง", [
        "รับที่ร้าน Lido Connect ชั้น 2 สยามสแควร์ เปิด 12:00–20:00 น. ไม่มีค่าส่ง ภายใน 7 วันหลังร้านยืนยันเงิน [รอยืนยัน]",
        "จัดส่งภายในประเทศไทย ค่าส่งคิดตามรุ่นสินค้าและแสดงก่อนกดสั่งซื้อ",
        "ร้านจัดส่งภายใน 2 วันทำการหลังยืนยันเงิน และแสดงเลขพัสดุบนหน้าคำสั่งซื้อ [รอยืนยัน]",
        "กรุณาถ่ายวิดีโอขณะเปิดกล่อง หากสินค้าเสียหายจากการขนส่งให้แจ้งภายใน 24 ชั่วโมงหลังได้รับ [รอยืนยัน]",
    ]),
    ("การยกเลิก เปลี่ยน และคืนเงิน", [
        "ยกเลิกได้ก่อนร้านจัดส่งหรือก่อนมารับ ร้านคืนเงินเต็มจำนวนเข้าบัญชีผู้สั่งซื้อภายใน 7 วันทำการ [รอยืนยัน]",
        "สินค้าชำรุดจากโรงงานหรือส่งผิดรุ่น แจ้งภายใน 7 วันหลังได้รับ ร้านเปลี่ยนสินค้าหรือคืนเงิน และออกค่าส่งกลับ [รอยืนยัน]",
        "ไม่รับคืนกรณีเปลี่ยนใจหลังเปิดใช้สินค้าแล้ว ทั้งนี้ไม่ตัดสิทธิ์ของผู้ซื้อตามกฎหมาย [รอยืนยัน]",
        "การรับประกันสินค้าเป็นไปตามเงื่อนไขของผู้ผลิตและตัวแทนจำหน่าย",
    ]),
    ("ข้อมูลส่วนตัวในการสั่งซื้อ", [
        "ร้านเก็บชื่อ เบอร์โทร และที่อยู่จัดส่ง เพื่อจัดการคำสั่งซื้อ จัดส่ง และติดต่อเรื่องคำสั่งซื้อเท่านั้น และส่งให้บริษัทขนส่งเท่าที่จำเป็น",
        "คำสั่งซื้อที่ไม่ได้ชำระ ระบบจะลบข้อมูลส่วนตัวเมื่อครบ 90 วัน ส่วนคำสั่งซื้อที่ชำระแล้วเก็บตามระยะเวลาที่กฎหมายบัญชีและภาษีกำหนด [รอยืนยัน]",
        "ตะกร้าและลิงก์คำสั่งซื้อล่าสุดถูกเก็บไว้ในเบราว์เซอร์ของคุณเอง หน้าตะกร้าและหน้าคำสั่งซื้อไม่มีการวัดผลโฆษณา",
        "ขอดู แก้ไข หรือลบข้อมูลได้ทาง LINE @djlabsiam หรือโทร 02-252-5868",
    ]),
]


def build(G):
    E, ver = G["E"], G["asset_ver"]
    api, key = G["book_backend"]()
    origin = api.split("/rest/")[0]
    css = f'<link rel="stylesheet" href="/assets/css/webshop.css?v={ver("assets/css/webshop.css")}">'
    # the order link's secret sits after "#"; no-referrer keeps even the path away from other sites
    head = '<meta name="referrer" content="no-referrer">\n' + css
    qr = f'<script src="/assets/js/qrcode.js?v={ver("assets/js/qrcode.js")}" defer></script>\n'

    def js(page):
        return (f'<script src="/assets/js/webshop.js?v={ver("assets/js/webshop.js")}" data-api="{origin}/functions/v1/shop" data-key="{key}" '
                f'data-page="{page}" defer></script>\n')

    def page(path, title, body, script):
        return G["write"](path, G["shell"](path, title + " — DJ LAB SIAM", title + " ของร้านออนไลน์ DJ LAB SIAM", body,
                                           robots="noindex,nofollow", active="shop", script=script, head_extra=head, bare=True))

    noscript = '<noscript><p>หน้านี้ต้องเปิดใช้ JavaScript หรือสั่งซื้อทาง LINE @djlabsiam</p></noscript>'
    out = [page("/cart/", "ตะกร้าและชำระเงิน", f'<div class="ws-wrap"><h1>ตะกร้าและชำระเงิน</h1><div id="ws"></div>{noscript}</div>', js("cart")),
           page("/order/", "คำสั่งซื้อของคุณ", f'<div class="ws-wrap"><h1>คำสั่งซื้อของคุณ</h1><div id="ws" class="ws-narrow"></div>{noscript}</div>', qr + js("order"))]
    terms = "".join(f'<h2>{E(h)}</h2><ul>' + "".join(f"<li>{E(t)}</li>" for t in items) + "</ul>" for h, items in TERMS)
    out.append(page("/order-terms/", "เงื่อนไขการสั่งซื้อ จัดส่ง และคืนเงิน",
                    f'<div class="ws-wrap ws-terms"><h1>เงื่อนไขการสั่งซื้อ จัดส่ง และคืนเงิน</h1>'
                    f'<p class="ws-draft">ฉบับร่าง รอเจ้าของร้านอนุมัติ ยังไม่มีผลใช้บังคับ</p>{terms}'
                    f'<p style="margin-top:24px"><a href="/privacy.html">นโยบายความเป็นส่วนตัวของเว็บไซต์</a></p></div>', ""))
    return out


def shop_script(G):
    """added to the Thai /shop/ page only: buy buttons appear when the server says the shop is open"""
    ver = G["asset_ver"]
    api, key = G["book_backend"]()
    return (f'<link rel="stylesheet" href="/assets/css/webshop.css?v={ver("assets/css/webshop.css")}">\n'
            f'<script src="/assets/js/webshop.js?v={ver("assets/js/webshop.js")}" data-api="{api.split("/rest/")[0]}/functions/v1/shop" data-key="{key}" data-page="shop" defer></script>\n')
