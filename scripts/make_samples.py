"""Generate the synthetic demo inputs in samples/ (already committed; rerun to rebuild).

  python scripts/make_samples.py
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "samples"
OUT.mkdir(exist_ok=True)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_I = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"


def challan_photo(path: Path) -> None:
    W, H = 1500, 1050
    img = Image.new("RGB", (W, H), (250, 248, 240))
    d = ImageDraw.Draw(img)
    f = lambda s, b=False: ImageFont.truetype(FONT_B if b else FONT, s)  # noqa: E731
    d.text((60, 40), "SHREE GANESH STEEL INDUSTRIES, NAGPUR", font=f(40, True), fill=(20, 20, 20))
    d.text((60, 95), "DELIVERY CHALLAN   (DEMO - synthetic document)", font=f(28), fill=(90, 90, 90))
    d.line((60, 140, W - 60, 140), fill=(30, 30, 30), width=3)
    rows = [
        "Challan No: DN-1123            Date: 05/12/2026",
        "Buyer: Sharma Traders, Raipur   PO Ref: PO-4471",
        "Vehicle: MH40 AT 7788   Transporter: Shree Balaji Roadlines   LR: LR-88412",
        "E-way Bill: 3410 2298 7765      Valid upto: 08/12/2026",
    ]
    for i, r in enumerate(rows):
        d.text((60, 165 + i * 48), r, font=f(30), fill=(25, 25, 25))
    y = 380
    d.rectangle((60, y, W - 60, y + 60), outline=(30, 30, 30), width=2)
    for x, t in [(80, "S.No"), (220, "Description"), (900, "Qty"), (1120, "Unit")]:
        d.text((x, y + 14), t, font=f(30, True), fill=(20, 20, 20))
    items = [("1", "TMT BAR FE500D 10MM", "20.000", "MT"), ("2", "TMT BAR FE500D 12MM", "12.000", "MT")]
    for i, (a, b, c, u) in enumerate(items):
        yy = y + 60 + i * 70
        d.rectangle((60, yy, W - 60, yy + 70), outline=(30, 30, 30), width=2)
        for x, t in [(90, a), (220, b), (900, c), (1120, u)]:
            d.text((x, yy + 18), t, font=f(32), fill=(20, 20, 20))
    hand = ImageFont.truetype(FONT_I, 38)
    d.text((220, 640), "12mm - 3 MT baad mein (short)", font=hand, fill=(25, 60, 160))
    d.text((60, 760), "Received in good condition: ____________", font=f(28), fill=(40, 40, 40))
    d.text((W - 520, 760), "For Shree Ganesh Steel", font=f(28), fill=(40, 40, 40))
    # make it look like a phone photo: tilt, uneven light, noise, slight blur
    img = img.rotate(-2.2, expand=True, fillcolor=(120, 110, 95))
    px = img.load()
    rnd = random.Random(7)
    for _ in range(25000):
        x, y = rnd.randrange(img.width), rnd.randrange(img.height)
        r, g, b = px[x, y]
        n = rnd.randint(-25, 25)
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    shade = Image.linear_gradient("L").resize(img.size).point(lambda v: 255 - v // 6)
    img = Image.composite(img, Image.new("RGB", img.size, (60, 55, 45)), shade)
    img = img.filter(ImageFilter.GaussianBlur(0.8))
    img.save(path, quality=88)


def po_pdf(path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawString(20 * mm, h - 25 * mm, "PATEL HARDWARE & SANITARY, INDORE")
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, h - 31 * mm, "DEMO - synthetic document for the Infer-a-Thon")
    c.setFont("Helvetica-Bold", 14)
    c.drawString(20 * mm, h - 45 * mm, "PURCHASE ORDER")
    c.setFont("Helvetica", 11)
    lines = [
        "PO No: PO-4502                     PO Date: 06/12/2026",
        "To: Shree Ganesh Steel Industries, Nagpur",
        "Delivery to: Patel Hardware & Sanitary, MG Road, Indore",
        "Delivery required by: 15/12/2026",
        "Payment terms: 30 days from invoice",
    ]
    for i, t in enumerate(lines):
        c.drawString(20 * mm, h - (55 + i * 7) * mm, t)
    y = h - 100 * mm
    c.setFont("Helvetica-Bold", 11)
    for x, t in [(20, "S.No"), (35, "Item description"), (110, "Qty"), (130, "Rate (INR)"), (160, "Amount (INR)")]:
        c.drawString(x * mm, y, t)
    c.line(20 * mm, y - 2 * mm, 190 * mm, y - 2 * mm)
    c.setFont("Helvetica", 11)
    y -= 9 * mm
    for x, t in [(20, "1"), (35, "TMT Saria 12 mm Fe-500D"), (110, "10 MT"), (130, "57,800"), (160, "5,78,000")]:
        c.drawString(x * mm, y, t)
    y -= 12 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(130 * mm, y, "Total (excl. GST): INR 5,78,000")
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, y - 15 * mm, "Authorised signatory: Nilesh Patel")
    c.save()


def transporter_csv(path: Path) -> None:
    rows = [
        ["LR No", "Vehicle No", "From", "To", "Party", "Current Location", "Status", "Expected Delivery", "Remarks"],
        ["LR-88412", "MH40AT7788", "Nagpur", "Raipur", "Sharma Traders", "Raipur", "Reached destination", "08-12-2026", "Unloading tomorrow 10 am"],
        ["LR-88397", "TS08UB4521", "Nagpur", "Hyderabad", "Deccan Infra", "Adilabad", "Delayed - vehicle breakdown", "09-12-2026", "Clutch plate replaced, moving tonight"],
        ["LR-88420", "MP04GA3312", "Nagpur", "Bhopal", "Gupta Builders", "Bhopal", "Delivered", "06-12-2026", "POD received"],
        ["LR-88431", "MH31CQ9090", "Nagpur", "Akola", "Kumar Steels", "Akola", "In transit", "08-12-2026", ""],
    ]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)


CASES = [
    {"case_id": "1-challan-photo", "title": "Dispatch challan photo (English, image)", "format": "image",
     "sender": "+91-90000-33301", "file": "challan_DN-1123.jpg", "text": "Sharma Traders ka maal nikal gaya, challan attached"},
    {"case_id": "2-driver-hindi", "title": "Driver update (Hindi text, messy reference)", "format": "text",
     "sender": "+91-90000-22201", "text": "भैया, शर्मा जी वाला 10 mm सरिया रायपुर पहुँच गया है। गाड़ी 7788, कल सुबह 10 बजे अनलोडिंग होगी।"},
    {"case_id": "3-po-pdf", "title": "New purchase order (PDF) from Patel Hardware", "format": "pdf",
     "sender": "+91-90000-11102", "file": "PO-4502_Patel_Hardware.pdf", "text": ""},
    {"case_id": "4-transporter-sheet", "title": "Transporter status sheet (CSV export)", "format": "csv",
     "sender": "+91-90000-22201", "file": "balaji_roadlines_status_07Dec.csv", "text": ""},
    {"case_id": "5-customer-hinglish", "title": "Customer asks 'kab aayega?' (Hinglish, unclear)", "format": "text",
     "sender": "+91-90000-11101", "text": "Namaste, mera order kab tak aayega? Site pe kaam ruka hua hai."},
    {"case_id": "6-unknown-english", "title": "Unknown party asks about a PO (English, no match)", "format": "text",
     "sender": "+91-90000-44401", "text": "Hi, this is Kumar Steels, Akola. Please share the delivery status of PO 7781."},
]


if __name__ == "__main__":
    challan_photo(OUT / "challan_DN-1123.jpg")
    po_pdf(OUT / "PO-4502_Patel_Hardware.pdf")
    transporter_csv(OUT / "balaji_roadlines_status_07Dec.csv")
    (OUT / "cases.json").write_text(json.dumps(CASES, ensure_ascii=False, indent=2), encoding="utf-8")
    print("samples written to", OUT)
