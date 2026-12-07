"""Pahunch web UI.  python app.py   (add --share in Colab for a public link)"""
from __future__ import annotations

import json
import sys

import gradio as gr
import pandas as pd

from pahunch import config
from pahunch.agent import Agent
from pahunch.reply import guard_message

CASES = json.loads((config.SAMPLES_DIR / "cases.json").read_text(encoding="utf-8"))
CASE_TITLES = [f"{c['case_id']}: {c['title']}" for c in CASES]
STATE: dict = {"agent": None}

BADGE = {
    "auto-updated": "🟢 AUTO-UPDATED",
    "needs approval": "🟠 NEEDS HUMAN APPROVAL",
    "on hold (rule)": "🔴 HELD BY A RULE",
    "asked a question": "🔵 ASKED A QUESTION (didn't guess)",
    "no match": "⚪ NO MATCH (said so, didn't guess)",
}


def agent() -> Agent:
    if STATE["agent"] is None:
        STATE["agent"] = Agent()
    return STATE["agent"]


def reset():
    STATE["agent"] = Agent()
    return tracker_df(), approvals_df(), "Demo data reloaded."


def preview(title):
    c = CASES[CASE_TITLES.index(title)]
    f = str(config.SAMPLES_DIR / c["file"]) if c.get("file") else None
    img = f if c["format"] == "image" else None
    doc = f if c["format"] in ("pdf", "csv") else None
    sender = agent().catalog.sender(c["sender"])
    info = f"**From:** {sender['name']} ({sender['kind']}) · **Format:** {c['format']}\n\n" + (f"> {c['text']}" if c.get("text") else "")
    return info, gr.update(value=img, visible=bool(img)), gr.update(value=doc, visible=bool(doc))


def run_case(title):
    c = CASES[CASE_TITLES.index(title)]
    f = str(config.SAMPLES_DIR / c["file"]) if c.get("file") else None
    return _render(agent().process(c, f))


def run_custom(text, upload, sender_label):
    phone = sender_label.split("|")[-1].strip() if sender_label else ""
    fmt = "text"
    if upload:
        low = upload.lower()
        fmt = "image" if low.endswith((".jpg", ".jpeg", ".png", ".webp")) else "pdf" if low.endswith(".pdf") else "csv" if low.endswith((".csv", ".xlsx", ".xls")) else "voice"
    case = {"case_id": "custom", "format": fmt, "sender": phone, "text": text or ""}
    return _render(agent().process(case, upload))


def _render(o):
    status = (
        f"## {BADGE.get(o.status, o.status)}\n**{o.summary}**\n\n"
        + ("**Why:**\n" + "\n".join(f"- {r}" for r in o.reasons) + "\n\n" if o.reasons else "")
        + ("**Rules checked:** " + " · ".join(o.rules) + "\n\n" if o.rules else "")
        + ("**Actions taken:**\n" + "\n".join(f"- {a}" for a in o.actions) + "\n\n" if o.actions else "")
        + ("**Waiting for approval:**\n" + "\n".join(f"- `{a['approval_id']}` {a['type']}: **{a['amount']}** ({a['reason']})" for a in o.approvals) if o.approvals else "")
    )
    m = o.message or {}
    g = m.get("guard", {})
    msg = (
        f"### 💬 Reply to {m.get('to', '')} · language: `{m.get('language', '')}`\n"
        f"**{('🛑 ' if g.get('blocked') else '✅ ') + m.get('status', '')}** · written by: {m.get('writer', '')}\n\n"
        + "\n".join("> " + ln for ln in (m.get("text") or "").splitlines())
        + f"\n\n**SIE guard scores:** `{g.get('sie_scores', {})}`"
        + (f"\n\n**Held because:** {'; '.join(g.get('why', []))}" if g.get("blocked") else "")
    )
    reading = (
        f"**Read by:** {o.reader} · **Language detected:** `{o.language}` · "
        f"**SIE intent:** {o.intent.get('label')} ({o.intent.get('confidence')})\n\n"
        f"```\n{o.text[:1200]}\n```"
    )
    sie = "| SIE op | Model | Items | ms | Purpose |\n|---|---|---|---|---|\n" + "\n".join(
        f"| {c['op']} | `{c['model']}` | {c['n_items']} | {c['ms']} | {c['note']} |" for c in o.sie_calls
    )
    rows = pd.DataFrame(o.rows) if o.rows else pd.DataFrame(columns=["lr", "vehicle", "party", "status", "eta", "result"])
    return status, msg, reading, {"typed_record": o.record, "matches": o.matches}, rows, sie, o.to_json(), tracker_df(), approvals_df(), pending_ids()


def tracker_df():
    return pd.DataFrame(agent().tracker())


def approvals_df():
    rows = agent().approvals
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=["approval_id", "type", "amount", "reason", "status"])


def pending_ids():
    ids = [a["approval_id"] + " · " + a["type"] + " · " + a["amount"] for a in agent().approvals if a["status"] == "waiting for human"]
    return gr.update(choices=ids, value=ids[0] if ids else None)


def decide(choice, approve):
    if not choice:
        return "Nothing selected.", approvals_df(), pending_ids()
    return agent().decide(choice.split(" · ")[0].strip(), approve), approvals_df(), pending_ids()


def test_guard(text):
    v = guard_message(text, agent().sie, allowed_numbers=None)
    head = "🛑 **Blocked, held for a human**" if v["blocked"] else "✅ **Allowed**"
    return f"{head}\n\n- " + "\n- ".join(v["why"] or ["no issues"]) + f"\n\nSIE scores: `{v['sie_scores']}`"


def action_log():
    return pd.DataFrame(agent().log[::-1]) if agent().log else pd.DataFrame(columns=["time", "kind"])


with gr.Blocks(title="Pahunch") as demo:
    gr.Markdown(
        "# 🚚 Pahunch: PO-to-delivery agent for Indian MSMEs\n"
        "Reads challan photos, PDF purchase orders, transporter sheets and Hindi / Hinglish / English WhatsApp messages; "
        "matches messy references with **Superlinked SIE**; applies credit, short-shipment, late-delivery and e-way bill rules; "
        "replies in the sender's language through an SIE guard. Anything involving money waits for a human."
    )
    with gr.Tab("Inbox"):
        with gr.Row():
            with gr.Column(scale=2):
                case = gr.Dropdown(CASE_TITLES, value=CASE_TITLES[0], label="Demo inbox (synthetic data)")
                info = gr.Markdown()
                img = gr.Image(label="Attachment", visible=False, height=320)
                doc = gr.File(label="Attachment", visible=False)
                go = gr.Button("▶ Process with Pahunch", variant="primary")
                with gr.Accordion("…or try your own message / file", open=False):
                    ctext = gr.Textbox(label="Message text")
                    cfile = gr.File(label="Photo / PDF / CSV / voice note", type="filepath")
                    senders = [f"{c['contact']} ({c['name']}) | {c['phone']}" for c in agent().catalog.customers] + [
                        f"{k['name']} | {k['phone']}" for k in agent().catalog.contacts
                    ]
                    csender = gr.Dropdown(senders, value=senders[0], label="Sender")
                    cgo = gr.Button("▶ Process my input")
            with gr.Column(scale=3):
                status_md = gr.Markdown()
                msg_md = gr.Markdown()
        with gr.Accordion("What was read (OCR / PDF / sheet) and SIE intent", open=False):
            reading_md = gr.Markdown()
        with gr.Row():
            rec_json = gr.JSON(label="Typed record + matches (SIE confidence)")
            rows_df = gr.Dataframe(label="Transporter sheet rows", wrap=True)
        sie_md = gr.Markdown()
        with gr.Accordion("Full structured JSON output", open=False):
            full_json = gr.JSON()
    with gr.Tab("Tracker & approvals"):
        track = gr.Dataframe(label="PO-to-delivery tracker", wrap=True)
        appr = gr.Dataframe(label="Approval queue (money never moves without a human)", wrap=True)
        with gr.Row():
            aid = gr.Dropdown(choices=[], label="Pending approval")
            ok = gr.Button("✅ Approve")
            no = gr.Button("❌ Reject")
        decision = gr.Markdown()
        reset_btn = gr.Button("Reset demo data")
    with gr.Tab("Guard test"):
        gr.Markdown("Paste a draft reply. The SIE guard model plus two hard rules decide if it can be sent.")
        gtext = gr.Textbox(value="Sir, deri ke liye maafi. Is order par hum 10% discount de denge aur LD bhi waive kar denge.", label="Draft message")
        gbtn = gr.Button("Check with guard")
        gout = gr.Markdown()
    with gr.Tab("Action log"):
        lbtn = gr.Button("Refresh")
        ldf = gr.Dataframe(wrap=True)

    outs = [status_md, msg_md, reading_md, rec_json, rows_df, sie_md, full_json, track, appr, aid]
    case.change(preview, case, [info, img, doc])
    demo.load(preview, case, [info, img, doc])
    demo.load(lambda: (tracker_df(), approvals_df()), None, [track, appr])
    go.click(run_case, case, outs)
    cgo.click(run_custom, [ctext, cfile, csender], outs)
    ok.click(lambda a: decide(a, True), aid, [decision, appr, aid])
    no.click(lambda a: decide(a, False), aid, [decision, appr, aid])
    reset_btn.click(reset, None, [track, appr, decision])
    gbtn.click(test_guard, gtext, gout)
    lbtn.click(action_log, None, ldf)


if __name__ == "__main__":
    demo.queue().launch(share="--share" in sys.argv, server_name="0.0.0.0")
