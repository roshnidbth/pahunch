"""Build the pitch deck PDF from the HTML slides in docs/deck.

    pip install playwright && playwright install --with-deps chromium
    python -m scripts.build_deck            # writes docs/Pahunch_deck.pdf
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "docs" / "deck"


def build(out: Path) -> Path:
    meta = json.loads((DECK / "deck.json").read_text(encoding="utf-8"))
    fonts = "".join(f'<link rel="stylesheet" href="{f["href"]}">' for f in meta.get("faces", {}).values())
    slides = "\n".join((DECK / "slides" / f"{s}.html").read_text(encoding="utf-8") for s in meta["order"])
    html = f"""<!doctype html><html><head><meta charset="utf-8">{fonts}<style>
@page {{ size: 1920px 1080px; margin: 0; }}
html, body {{ margin: 0; padding: 0; }}
section {{ width: 1920px; height: 1080px; box-sizing: border-box; position: relative; overflow: hidden; break-after: page; }}
{(DECK / "deck.css").read_text(encoding="utf-8")}
aside {{ display: none; }}
.fade-in {{ animation: none !important; }}
</style></head><body>{slides}</body></html>"""
    tmp = DECK / "_print.html"
    tmp.write_text(html, encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(tmp.as_uri(), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.pdf(path=str(out), width="1920px", height="1080px", print_background=True, prefer_css_page_size=True)
        browser.close()
    tmp.unlink()
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "Pahunch_deck.pdf"))
