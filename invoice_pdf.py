"""Builds the invoice PDF that Skydo stores and emails.

Skydo's website draws this PDF in the browser and uploads it when an invoice
is finalised, so a script that finalises has to supply it. The layout follows
Skydo's own template (sizes in points, same fonts and colours).

Needs fpdf2: python -m pip install fpdf2
"""
from __future__ import annotations

import io
import os
import tempfile

from fpdf import FPDF

FONT_URL = "https://dashboard.skydo.com/fonts/Inter-{}.ttf"
FONTS = {"regular": "Regular", "medium": "Medium", "bold": "Bold"}

DARK, LIGHT, BLACK, WHITE = (10, 37, 64), (136, 152, 170), (0, 0, 0), (255, 255, 255)
PANEL, RULE = (240, 243, 247), (207, 215, 223)

PAGE_W, PAGE_H = 595.28, 841.89
MARGIN = 36
BOTTOM = PAGE_H - 68  # content stops here; the footer sits below
WIDTH = PAGE_W - 2 * MARGIN
LINE = 1.21  # Inter's line height

CURRENCY_WORDS = {
    "USD": ("Dollars", "Cents"),
    "CAD": ("Dollars", "Cents"),
    "AUD": ("Dollars", "Cents"),
    "SGD": ("Dollars", "Cents"),
    "GBP": ("Pounds", "Pence"),
}
_ONES = (
    "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen "
    "Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen"
).split()
_TENS = "- - Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def number_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f" {_ONES[n % 10]}" if n % 10 else "")
    for size, name in ((10**9, "Billion"), (10**6, "Million"), (1000, "Thousand"), (100, "Hundred")):
        if n >= size:
            rest = n % size
            return f"{number_words(n // size)} {name}" + (f" {number_words(rest)}" if rest else "")
    raise ValueError(n)


def amount_words(total: float, currency: str) -> str | None:
    if currency not in CURRENCY_WORDS:
        return None
    major, minor = CURRENCY_WORDS[currency]
    units, cents = divmod(round(total * 100), 100)
    words = f"{number_words(units)} {major}"
    if cents:
        words += f" And {number_words(cents)} {minor}"
    return words + " Only"


def unsupported(details: dict) -> list[str]:
    """Parts of a draft this PDF does not draw. Finalise those in Skydo instead."""
    money = details.get("invoiceFinancial") or {}
    bank = details.get("invoiceBankAccount") or {}
    found = [
        label
        for key, label in (
            ("discountValue", "discount"),
            ("platformFees", "platform fee"),
            ("totalIgst", "IGST"),
            ("totalCgst", "CGST"),
            ("totalSgst", "SGST"),
            ("roundOff", "round-off"),
            ("isSacPresent", "SAC codes"),
        )
        if money.get(key)
    ]
    if money.get("currency") == "INR":
        found.append("INR invoices")
    if abs((money.get("total") or 0) - sum(i["total"] for i in details.get("invoiceItems") or [])) > 0.005:
        found.append("a total that differs from the sum of its items")
    if bank.get("bankType") != "SKYDO" or bank.get("skydoBankType") != "LOCAL_ACCOUNT":
        found.append("a bank account other than a Skydo local account")
    if bank.get("paymentLinkMethod"):
        found.append("a payment link")
    if (details.get("invoiceOtherDetail") or {}).get("others"):
        found.append("extra header fields")
    return found


def _money(value: float) -> str:
    return f"{value:,.2f}"


def _quantity(value) -> str:
    return f"{float(value):g}"


def render_invoice(
    details: dict,
    *,
    number: str,
    invoice_date: str,
    due_date: str,
    payment_terms: str,
    bank_fields: list[tuple[str, str]],
    fetch,
) -> bytes:
    """Return the PDF. ``fetch(url) -> bytes`` supplies fonts and images."""
    problems = unsupported(details)
    if problems:
        raise ValueError("this script cannot draw " + ", ".join(problems))

    images = {
        url: fetch(url)
        for url in (
            details["invoiceSeller"].get("companyLogoUrl"),
            details["invoiceBankAccount"]["skydoBankAccount"].get("bankLogoUrl"),
            details["invoiceOtherDetail"].get("signatureUrl"),
        )
        if url
    }

    with tempfile.TemporaryDirectory() as folder:  # fpdf2 loads fonts from files only
        fonts = {}
        for name, file in FONTS.items():
            fonts[name] = os.path.join(folder, f"{name}.ttf")
            with open(fonts[name], "wb") as f:
                f.write(fetch(FONT_URL.format(file)))

        def build(total_pages: int) -> FPDF:
            return _build(
                details, number, invoice_date, due_date, payment_terms, bank_fields, fonts, images, total_pages
            )

        # The footer shows "Page 1/2", so count the pages first
        pages = build(1).page
        return bytes(build(pages).output())


def _build(details, number, invoice_date, due_date, payment_terms, bank_fields, fonts, images, total_pages) -> FPDF:
    seller, buyer = details["invoiceSeller"], details["invoiceBuyer"]
    money, other = details["invoiceFinancial"], details["invoiceOtherDetail"]
    currency = money["currency"]

    pdf = FPDF(unit="pt", format="A4")
    pdf.set_auto_page_break(False)
    pdf.set_margin(0)
    pdf.c_margin = 0
    pdf.set_title(number)
    for name, path in fonts.items():
        pdf.add_font(name, fname=path)

    def text(x, y, w, value, *, size=10, font="regular", color=DARK, align="L", draw=True) -> float:
        """Draw wrapped text and return the y below it."""
        pdf.set_font(font, size=size)
        pdf.set_text_color(*color)
        pdf.set_xy(x, y)
        height = pdf.multi_cell(
            w, size * LINE, str(value), align=align, dry_run=not draw, output="HEIGHT", new_x="LEFT", new_y="NEXT"
        )
        return y + height

    def width(value, *, size=10, font="regular") -> float:
        pdf.set_font(font, size=size)
        return pdf.get_string_width(str(value))

    def rule(y, x=MARGIN, w=WIDTH):
        pdf.set_fill_color(*RULE)
        pdf.rect(x, y, w, 1, style="F")

    def panel(x, y, w, h, color, radius, corners=True):
        pdf.set_fill_color(*color)
        pdf.rect(x, y, w, h, style="F", round_corners=corners, corner_radius=radius)

    def image(url, x, y, w, h):
        pdf.image(io.BytesIO(images[url]), x=x, y=y, w=w, h=h, keep_aspect_ratio=True)

    def footer():
        contacts = [seller.get(k) for k in ("phoneNumber", "email", "website") if seller.get(k)]
        rows, used = [[]], 0
        for item in contacts:
            w = width(item) + 12
            if used + w > 300 and rows[-1]:
                rows.append([])
                used = 0
            rows[-1].append((used, item))
            used += w
        top = PAGE_H - 20 - 9 - 16.1 * len(rows)
        rule(top, 24, PAGE_W - 48)
        for i, row in enumerate(rows):
            for offset, item in row:
                text(24 + offset, top + 9 + 16.1 * i, width(item) + 1, item, color=LIGHT)
        middle = top + 9 + (16.1 * len(rows) - 12.1) / 2
        text(PAGE_W - 124, middle, 100, f"Page {pdf.page}/{total_pages}", color=LIGHT, align="R")

    def new_page() -> float:
        pdf.add_page()
        footer()
        return MARGIN

    # Header: seller on the left, invoice facts on the right
    top = new_page()
    half = WIDTH / 2
    y = top
    logo = seller.get("companyLogoUrl")
    if logo:
        from PIL import Image

        w, h = Image.open(io.BytesIO(images[logo])).size
        scale = min(52 / h, 250 / w)
        image(logo, MARGIN, y + (52 - h * scale) / 2, w * scale, h * scale)
        y += 52
    y = text(MARGIN, y + 8, half, seller["name"], font="bold")
    y = text(MARGIN, y + 4, half, seller["address"])
    if seller.get("gstin"):
        y = text(MARGIN, y + 4, half, f"GSTIN: {seller['gstin']}")
    if seller.get("businessPan"):
        y = text(MARGIN, y + 4, half, f"PAN: {seller['businessPan']}")
    r = text(MARGIN + half, top, half, "TAX INVOICE", size=24, font="bold", color=BLACK, align="R") + 4
    for line in (
        f"Invoice #:{number}",
        f"Invoice Date: {invoice_date}",
        f"Due Date: {due_date}",
        f"Payment terms: {payment_terms}",
    ):
        r = text(MARGIN + half, r + 4, half, line, font="bold", align="R")
    y = max(y, r) + 24
    rule(y)

    # Bill to
    y = text(MARGIN, y + 25, WIDTH, "Bill to:", color=LIGHT)
    y = text(MARGIN, y + 4, WIDTH, buyer["name"], font="bold")
    y = text(MARGIN, y + 4, WIDTH, buyer.get("address") or "")
    country = (buyer.get("countryMaster") or {}).get("name") or ""
    y = text(MARGIN, y + 4, WIDTH, country + (f" - {buyer['pincode']}" if buyer.get("pincode") else ""))
    y = text(MARGIN, y + 4, WIDTH, f"Place of supply : {buyer.get('placeOfSupply') or 'Other country(96)'}")
    y += 24

    # Items. Column widths are Skydo's 1:5:2:3:5 split with its gaps.
    unit = (WIDTH - 24 - 16) / 16
    x_no = MARGIN + 12
    x_item = x_no + unit
    x_qty = x_item + 5 * unit + 8
    x_rate = x_qty + 2 * unit + 4
    x_amount = x_rate + 3 * unit + 4

    def table_header(y) -> float:
        panel(MARGIN, y, WIDTH, 28, PANEL, 5, corners=("TOP_LEFT", "TOP_RIGHT"))
        ty = y + 8
        text(x_no, ty, unit, "#", font="bold")
        text(x_item, ty, 5 * unit, "Items", font="bold")
        text(x_qty, ty, 2 * unit, "Hour" if money.get("unit") == "HOUR" else "Qty", font="bold")
        suffix = f"({currency})"
        for x, w, label in ((x_rate, 3 * unit, "Rate"), (x_amount, 5 * unit, "Amount")):
            sw = width(suffix, font="bold")
            text(x, ty, w, suffix, font="bold", color=LIGHT, align="R")
            text(x, ty, w - sw, label, font="bold", align="R")
        return y + 28

    y = table_header(y)
    for index, item in enumerate(details["invoiceItems"], 1):
        def row(y, draw) -> float:
            bottom = text(x_item, y + 8, 5 * unit, item["name"], font="bold", draw=draw)
            if item.get("description"):
                bottom = text(x_no + 30, bottom + 4, WIDTH - 54, item["description"], color=LIGHT, draw=draw)
            return bottom + 8

        if row(y, False) + 1 > BOTTOM:
            y = table_header(new_page())
        text(x_no, y + 8, unit, f"{index}.")
        text(x_qty, y + 8, 2 * unit, _quantity(item["quantity"]))
        text(x_rate, y + 8, 3 * unit, _money(item["rate"]), align="R")
        text(x_amount, y + 8, 5 * unit, _money(item["total"]), align="R")
        y = row(y, True)
        rule(y)
        y += 1

    # Total
    if y + 75 > BOTTOM:
        y = new_page()
    y += 20
    end = y + 8 + 12 * LINE + 12
    panel(MARGIN + half, y + 8, half, 12 * LINE + 12, DARK, 5)
    cell = (half - 20) / 2
    text(MARGIN + half, y + 14, cell, "Total", size=12, font="medium", color=WHITE, align="R")
    text(MARGIN + half + cell + 8, y + 14, cell, f"{currency} {_money(money['total'])}", size=12, font="medium", color=WHITE, align="R")
    words = amount_words(money["total"], currency)
    if words:
        w = text(MARGIN, y, half * 0.9, "Total in words", color=LIGHT)
        end = max(end, text(MARGIN, w + 4, half * 0.9, words, size=12, font="medium", color=BLACK))
    y = end

    # Bank details, notes and LUT sit at the foot of the page, kept together
    signature = other.get("signatureUrl")
    box_w = 385 if signature else 400

    def closing(y, draw) -> float:
        y = text(
            MARGIN, y, WIDTH, f"Pay via bank transfer (Note: This account only accepts {currency} payments)",
            color=LIGHT, draw=draw,
        )
        y = text(MARGIN, y + 4, WIDTH, "Bank details:", color=LIGHT, draw=draw) + 4
        box = 24 + len(bank_fields) * 12.1 + (len(bank_fields) - 1) * 2
        if draw:
            panel(MARGIN, y, box_w, box, PANEL, 8)
            x = MARGIN + 12
            bank_logo = details["invoiceBankAccount"]["skydoBankAccount"].get("bankLogoUrl")
            if bank_logo:
                pdf.set_fill_color(*WHITE)
                pdf.ellipse(x, y + 12, 24, 24, style="F")
                image(bank_logo, x + 6, y + 18, 12, 12)
                x += 34
            for i, (label, value) in enumerate(bank_fields):
                ty = y + 12 + i * 14.1
                lw = width(f"{label}: ", font="bold")
                text(x, ty, lw + 1, f"{label}: ", font="bold")
                text(x + lw, ty, box_w - 46 - lw, value)
            if signature:
                image(signature, PAGE_W - MARGIN - 120, y + box - 116, 120, 100)
                text(PAGE_W - MARGIN - 120, y + box - 12, 120, "Authorized signature", align="R")
        y += box
        if other.get("notes"):
            y = text(MARGIN, y + 16, WIDTH, "Notes", color=LIGHT, draw=draw)
            y = text(MARGIN, y + 4, WIDTH, other["notes"], draw=draw)
        if other.get("lut"):
            y = text(MARGIN, y + 16, WIDTH, other["lut"], color=LIGHT, draw=draw) + 4
        return y

    height = closing(0, False)
    if y + 24 + height > BOTTOM:
        closing(new_page(), True)
    else:
        closing(BOTTOM - height, True)
    return pdf
