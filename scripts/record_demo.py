"""Record a captioned walkthrough video of the running Pahunch app (no voice-over needed).

    python app.py &                                     # app on http://127.0.0.1:7860
    pip install playwright && playwright install --with-deps chromium
    python -m scripts.record_demo --out demo/pahunch_demo.mp4

It drives the real UI: resets the data, runs the six demo cases, approves a payment,
tests the guard and shows the action log. Long model waits are trimmed in the final cut.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "samples" / "cases.json").read_text(encoding="utf-8"))
TITLES = [f"{c['case_id']}: {c['title']}" for c in CASES]
BADGES = ["AUTO-UPDATED", "NEEDS HUMAN APPROVAL", "HELD BY A RULE", "ASKED A QUESTION", "NO MATCH"]

STORY = {
    "1-challan-photo": ("Case 1 · Dispatch challan photo (image)",
                        "Gemini reads the photo. SIE matches the party and item names to PO-4471. Only 12 of 15 MT of 12 mm bars left, "
                        "so the invoice covers what shipped and waits for a human to approve it."),
    "2-driver-hindi": ("Case 2 · Driver's WhatsApp in Hindi",
                       "“शर्मा जी वाला 10 mm सरिया, गाड़ी 7788” has no PO number. SIE embeddings + reranker still find "
                       "the right order. The tracker updates and the driver gets a reply in Hindi."),
    "3-po-pdf": ("Case 3 · New purchase order as a PDF",
                 "SIE maps item names like “TMT Saria 12 mm Fe-500D” to the catalogue. "
                 "The buyer is over the credit limit with a 60-day overdue invoice, so a rule holds the order."),
    "4-transporter-sheet": ("Case 4 · Transporter status sheet (CSV)",
                            "Every row is matched to a dispatch. A late truck triggers the contract penalty "
                            "(0.5% per week, capped at 5%), which waits for approval, plus a task to extend the e-way bill."),
    "5-customer-hinglish": ("Case 5 · Customer asks “kab aayega?” in Hinglish",
                            "This customer has two open orders, so Pahunch asks which one instead of guessing, "
                            "and replies in Hinglish."),
    "6-unknown-english": ("Case 6 · Unknown party, unknown PO",
                          "Nothing in the data matches and SIE confidence is low, so Pahunch says so plainly and asks for "
                          "the PO copy. It never invents an order."),
}

CSS_CAPTION = ("position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:99999;"
               "background:rgba(15,23,32,.94);color:#F4F2EC;padding:12px 20px;border-radius:12px;"
               "width:1120px;box-sizing:border-box;font:17px/1.45 Inter,'Noto Sans Devanagari',Arial,sans-serif;"
               "border-left:6px solid #F2A541;box-shadow:0 8px 28px rgba(0,0,0,.35)")
CSS_CARD = ("position:fixed;inset:0;z-index:100000;background:#0F1720;color:#F4F2EC;display:flex;"
            "flex-direction:column;justify-content:center;gap:18px;padding:0 96px;"
            "font:22px/1.45 Inter,'Noto Sans Devanagari',Arial,sans-serif")

INTRO = """<div style="font:600 15px monospace;letter-spacing:2px;color:#F2A541">INFER-A-THON · TRACK 1 · AGENTIC BUSINESSES IN INDIA</div>
<div style="font:700 76px/1 'Space Grotesk',Arial,sans-serif">Pahunch</div>
<div style="font-size:30px;line-height:1.3">A PO-to-delivery agent for Indian MSMEs.</div>
<div style="color:#B8C4CC">It reads challan photos, PDF orders, transporter sheets and Hindi / Hinglish WhatsApp messages,
matches messy references with <b style="color:#F2A541">Superlinked SIE</b>, applies business rules with reasons,
and replies in the sender's language. Anything involving money waits for a human.</div>
<div style="color:#B8C4CC;font-size:18px">Live run: open-source SIE server (bge-m3 · bge-reranker-v2-m3 · GLiNER · GLiClass) + Gemini, in Google Colab.
Synthetic demo data.</div>"""

OUTRO = """<div style="font:600 15px monospace;letter-spacing:2px;color:#F2A541">RESULTS</div>
<div style="font:700 56px/1.1 'Space Grotesk',Arial,sans-serif">92% vs 62%</div>
<div style="font-size:26px">SIE matched 22 of 24 messy references (Hindi, Hinglish, typos, partial vehicle numbers).
Fuzzy string matching got 62%. The two misses were flagged as ambiguous, so the agent asked.</div>
<div style="color:#B8C4CC">Every decision has a reason · replies are checked by an SIE guard · money needs a human click · full JSON output</div>
<div style="font:600 30px monospace;color:#F2A541;margin-top:12px">github.com/roshnidbth/pahunch</div>
<div style="color:#B8C4CC;font-size:18px">Roshni Debnath · KIIT</div>"""


class Recorder:
    def __init__(self, page, t0):
        self.page, self.t0, self.cuts = page, t0, []

    def now(self):
        return time.monotonic() - self.t0

    def caption(self, title="", text=""):
        self.page.evaluate(
            """([t, s, css]) => {
                let el = document.getElementById('pp-cap');
                if (!el) { el = document.createElement('div'); el.id = 'pp-cap'; el.style.cssText = css; document.body.appendChild(el); }
                el.innerHTML = (t ? '<div style="font-weight:700;color:#F2A541;margin-bottom:3px">' + t + '</div>' : '') + s;
                el.style.display = (t || s) ? 'block' : 'none';
            }""",
            [title, text, CSS_CAPTION],
        )

    def card(self, html, secs):
        self.page.evaluate(
            """([h, css]) => { const c = document.createElement('div'); c.id = 'pp-card'; c.style.cssText = css; c.innerHTML = h; document.body.appendChild(c); }""",
            [html, CSS_CARD],
        )
        time.sleep(secs)
        self.page.evaluate("document.getElementById('pp-card')?.remove()")

    def glide(self, finder: str, secs: float = 1.2, offset: int = 70):
        """Smoothly scroll so the element found by the JS expression `finder` sits near the top."""
        self.page.evaluate(
            """([f, ms, off]) => {
                const el = (new Function('return ' + f))();
                const target = el ? Math.max(0, el.getBoundingClientRect().top + window.scrollY - off) : 0;
                const start = window.scrollY, t0 = performance.now();
                const step = now => { const k = Math.min(1, (now - t0) / ms); const e = k < .5 ? 2*k*k : 1 - Math.pow(-2*k + 2, 2) / 2;
                    window.scrollTo(0, start + (target - start) * e); if (k < 1) requestAnimationFrame(step); };
                requestAnimationFrame(step);
            }""",
            [finder, int(secs * 1000), offset],
        )
        time.sleep(secs + 0.2)

    def status_text(self):
        return self.page.evaluate(
            """(b) => { const h = [...document.querySelectorAll('h2')].find(e => b.some(x => e.textContent.includes(x)));
                       return h ? h.parentElement.innerText : ''; }""",
            BADGES,
        )

    def busy(self):
        return self.page.locator(".progress-text, .eta-bar, .progress-level, .meta-text-center").count() > 0

    def wait_result(self, before: str, timeout: float = 240):
        start = self.now()
        while self.now() - start < timeout:
            txt = self.status_text()
            if txt and txt != before and not self.busy():
                break
            time.sleep(0.4)
        time.sleep(0.8)
        end = self.now()
        if end - start > 5:  # keep the first 2 s of "processing", drop the rest of the wait
            self.cuts.append((start + 2.0, end - 0.8))


def find_text(selector: str, text: str) -> str:
    return f"[...document.querySelectorAll({json.dumps(selector)})].find(e => e.textContent.includes({json.dumps(text)}))"


def pick_case(page, title):
    box = page.get_by_label("Demo inbox (synthetic data)")
    box.click()
    time.sleep(0.4)
    opt = page.get_by_role("option", name=title)
    if opt.count():
        opt.first.click()
    else:
        box.fill(title)
        page.keyboard.press("Enter")
    time.sleep(0.3)


def run(url: str, out: Path, keep_webm: bool = False):
    out.parent.mkdir(parents=True, exist_ok=True)
    raw_dir = out.parent / "_raw"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(raw_dir),
                                  record_video_size={"width": 1280, "height": 720})
        t0 = time.monotonic()
        page = ctx.new_page()
        r = Recorder(page, t0)
        page.goto(url, wait_until="networkidle")
        page.get_by_role("button", name="▶ Process with Pahunch").wait_for(timeout=60000)
        head = r.now()
        r.card(INTRO, 9)

        # clean state
        page.get_by_role("tab", name="Tracker & approvals").click()
        page.get_by_role("button", name="Reset demo data").click()
        time.sleep(1.0)
        page.get_by_role("tab", name="Inbox").click()
        time.sleep(0.5)
        r.caption("The inbox", "Six real-looking messages from buyers, drivers and transporters: a photo, a PDF, a CSV and WhatsApp text "
                               "in Hindi, Hinglish and English. Each one is processed live.")
        time.sleep(4.5)

        for c, title in zip(CASES, TITLES):
            head_t, story = STORY.get(c["case_id"], (c["title"], ""))
            r.glide("document.body", 0.6)
            pick_case(page, title)
            r.caption(head_t, story)
            time.sleep(4.5 if c["format"] in ("image", "pdf", "csv") else 3.5)
            before = r.status_text()
            page.get_by_role("button", name="▶ Process with Pahunch").click()
            r.caption(head_t, "Processing live: perception → SIE extract / encode / rerank / classify → rules → reply + SIE guard …")
            r.wait_result(before)
            r.caption(head_t, story)
            r.glide("[...document.querySelectorAll('h2')].find(e => " + json.dumps(BADGES) + ".some(x => e.textContent.includes(x)))", 1.0, 60)
            time.sleep(5.5)
            r.glide(find_text("h3", "Reply to"), 1.2, 60)
            r.caption(head_t, "The reply is drafted in the sender's language, numbers are locked, and the SIE guard checks it before it can go out.")
            time.sleep(5.0)
            if c["format"] == "csv":
                r.glide(find_text("span, label, div", "Transporter sheet rows") + "?.closest('.block')", 1.2, 60)
                r.caption(head_t, "Row by row: each truck matched to its dispatch, with status, ETA and the penalty worked out.")
                time.sleep(5.0)
            r.glide("[...document.querySelectorAll('th')].find(e => e.textContent.trim() === 'SIE op')", 1.2, 140)
            r.caption(head_t, "Every Superlinked SIE call is logged: operation, model, items and latency.")
            time.sleep(4.0)

        # approvals
        r.glide("document.body", 0.6)
        page.get_by_role("tab", name="Tracker & approvals").click()
        r.caption("Tracker & approvals", "The PO-to-delivery tracker is updated by the agent. Invoices, penalties and credit "
                                         "overrides sit in the approval queue: money never moves without a human click.")
        time.sleep(6.0)
        page.get_by_role("button", name="✅ Approve").click()
        time.sleep(1.5)
        r.glide(find_text("button", "Approve"), 1.0, 300)
        r.caption("Tracker & approvals", "A human approves the first item. The decision is recorded in the queue and the action log.")
        time.sleep(5.0)

        # guard
        r.glide("document.body", 0.6)
        page.get_by_role("tab", name="Guard test").click()
        r.caption("Guard test", "A draft that promises a 10% discount and an LD waiver, written in Hinglish.")
        time.sleep(3.5)
        page.get_by_role("button", name="Check with guard").click()
        page.get_by_text("SIE scores").last.wait_for(timeout=120000)
        time.sleep(0.5)
        r.caption("Guard test", "The SIE guard model and two hard rules block it and hold it for a human.")
        time.sleep(5.5)

        # log
        page.get_by_role("tab", name="Action log").click()
        page.get_by_role("button", name="Refresh").click()
        r.caption("Action log", "Every step the agent took, with time and reason. Each case is also saved as structured JSON.")
        time.sleep(5.0)
        r.caption()
        r.card(OUTRO, 9)
        video = page.video.path()
        ctx.close()
        browser.close()

    keep = []  # segments to keep: from the intro card to the end, minus long waits
    pos = max(0.0, head - 0.2)
    for a, b in sorted(r.cuts):
        if b > a:
            keep.append((pos, a))
            pos = b
    keep.append((pos, 1e9))
    expr = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in keep)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vf",
                    f"fps=25,select='{expr}',setpts=N/25/TB", "-an", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], check=True)
    if not keep_webm:
        Path(video).unlink(missing_ok=True)
    print(f"saved {out}  (cut {len(r.cuts)} waits)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:7860")
    ap.add_argument("--out", default=str(ROOT / "demo" / "pahunch_demo.mp4"))
    a = ap.parse_args()
    run(a.url, Path(a.out))
