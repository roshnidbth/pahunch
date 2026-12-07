"""Outgoing messages in the other person's language, checked by a guard.

Each message starts from a fact-filled template (Hindi, Hinglish or English).
Gemini then rewrites it to sound natural, but the rewrite is thrown away if it
changes or adds any number. Every final message passes the SIE guard.
"""
from __future__ import annotations

import os
import re

from . import config
from .sie import SIELayer

T = {
    "dispatch_update": {
        "hi": "नमस्ते {contact} जी, आपके ऑर्डर {po} का माल चालान {dn} से भेज दिया गया है (गाड़ी {vehicle})। भेजा गया: {lines}। {short}अनुमानित पहुँच: {eta}। धन्यवाद, श्री गणेश स्टील",
        "hi-Latn": "Namaste {contact} ji, aapke order {po} ka maal challan {dn} se nikal gaya hai (gaadi {vehicle}). Bheja gaya: {lines}. {short}Pahunchne ki ummeed: {eta}. Dhanyavaad, Shree Ganesh Steel",
        "en": "Hello {contact}, your order {po} has been dispatched on challan {dn} (vehicle {vehicle}). Dispatched: {lines}. {short}Expected delivery: {eta}. Thank you, Shree Ganesh Steel",
    },
    "dispatch_short": {
        "hi": "{short_item} का बाकी {qty} {unit} अगली गाड़ी से भेजा जाएगा। ",
        "hi-Latn": "{short_item} ka baaki {qty} {unit} agli gaadi se bheja jaayega. ",
        "en": "The remaining {qty} {unit} of {short_item} will follow in the next truck. ",
    },
    "driver_ack": {
        "hi": "ठीक है, धन्यवाद! {po} ({customer}) का माल {city} पहुँच गया, दर्ज कर लिया है। अनलोडिंग {eta} को होगी। अनलोडिंग के बाद रसीद (POD) की फोटो भेज दीजिए।",
        "hi-Latn": "Theek hai, dhanyavaad! {po} ({customer}) ka maal {city} pahunch gaya, note kar liya hai. Unloading {eta} ko hogi. Unloading ke baad POD (receipt) ki photo bhej dijiye.",
        "en": "Thanks! Noted that {po} ({customer}) has reached {city}. Unloading is expected on {eta}. Please send a photo of the signed delivery receipt (POD) after unloading.",
    },
    "ewb_warning": {
        "hi": " ध्यान दें: ई-वे बिल डिलीवरी से पहले खत्म हो रहा है, हम उसे बढ़ा रहे हैं। तब तक गाड़ी आगे न बढ़ाएँ।",
        "hi-Latn": " Dhyan dein: e-way bill delivery se pehle khatam ho raha hai, hum use badha rahe hain. Tab tak gaadi aage na badhayein.",
        "en": " Note: the e-way bill expires before delivery; we are extending it. Please don't move the truck until then.",
    },
    "new_po_hold": {
        "hi": "नमस्ते {contact} जी, आपका परचेज़ ऑर्डर {po} ({value}) मिल गया है, धन्यवाद। आपके खाते में इनवॉइस {overdue_inv} ({overdue_amt}) {days} दिन से बकाया है, इसलिए अभी डिस्पैच तय नहीं हो पाएगा। भुगतान होते ही हम डिस्पैच की तारीख बता देंगे।",
        "hi-Latn": "Namaste {contact} ji, aapka purchase order {po} ({value}) mil gaya hai, dhanyavaad. Aapke account mein invoice {overdue_inv} ({overdue_amt}) {days} din se overdue hai, isliye abhi dispatch schedule nahi ho paayega. Payment clear hote hi hum dispatch ki date confirm kar denge.",
        "en": "Hello {contact}, thank you for purchase order {po} ({value}). Invoice {overdue_inv} ({overdue_amt}) on your account is {days} days overdue, so we can't schedule this dispatch yet. As soon as it is cleared we'll confirm the dispatch date.",
    },
    "new_po_ok": {
        "hi": "नमस्ते {contact} जी, आपका परचेज़ ऑर्डर {po} ({value}) मिल गया है और स्वीकार कर लिया गया है। डिस्पैच की तारीख जल्द बताएँगे।",
        "hi-Latn": "Namaste {contact} ji, aapka purchase order {po} ({value}) mil gaya hai aur accept ho gaya hai. Dispatch ki date jaldi confirm karenge.",
        "en": "Hello {contact}, thank you for purchase order {po} ({value}). It has been accepted and we'll confirm the dispatch date shortly.",
    },
    "ask_which": {
        "hi": "नमस्ते {contact} जी! आपके {n} ऑर्डर अभी चल रहे हैं:\n{options}\nआप किस ऑर्डर के बारे में पूछ रहे हैं? PO नंबर बता दीजिए, मैं तुरंत पूरा स्टेटस भेज देता हूँ।",
        "hi-Latn": "Namaste {contact} ji! Aapke {n} order abhi chal rahe hain:\n{options}\nAap kaunse order ke baare mein pooch rahe hain? PO number bata dijiye, main turant poora status bhej deta hoon.",
        "en": "Hello {contact}! You have {n} open orders:\n{options}\nWhich one are you asking about? Share the PO number and I'll send the full status right away.",
    },
    "no_match": {
        "hi": "नमस्ते, संदेश के लिए धन्यवाद। हमारे रिकॉर्ड में {refs} या {party} नहीं मिला, इसलिए मैं अंदाज़ा नहीं लगाना चाहता। कृपया PO की कॉपी या कंपनी का रजिस्टर्ड नाम भेज दीजिए, मैं तुरंत चेक करता हूँ।",
        "hi-Latn": "Namaste, message ke liye dhanyavaad. Hamare records mein {refs} ya {party} nahi mila, isliye main andaza nahi lagana chahta. Kripya PO ki copy ya registered company ka naam bhej dijiye, main turant check karta hoon.",
        "en": "Hello, thank you for your message. I couldn't find {refs} or {party} in our records, so I don't want to guess. Could you please share the PO copy or your registered company name? I'll check right away.",
    },
    "delay_notice": {
        "hi": "नमस्ते {contact} जी, ऑर्डर {po} की जानकारी: {qty} {item} (चालान {dn}, गाड़ी {vehicle}) {location} के पास रुक गया था ({reason})। गाड़ी फिर चल पड़ी है, नई अनुमानित डिलीवरी {eta} है (वादा {promised} का था)। देरी के लिए खेद है।",
        "hi-Latn": "Namaste {contact} ji, order {po} ka update: {qty} {item} (challan {dn}, gaadi {vehicle}) {location} ke paas ruk gaya tha ({reason}). Gaadi phir chal padi hai, nayi delivery date {eta} hai (promise {promised} ka tha). Deri ke liye maafi.",
        "en": "Dear {contact}, an update on PO {po}: the truck carrying {qty} of {item} (challan {dn}, vehicle {vehicle}) was held up near {location} ({reason}). It is moving again and the new expected delivery date is {eta}, against the promised {promised}. We apologise for the delay and will share the signed delivery receipt as soon as it arrives.",
    },
    "status": {
        "hi": "नमस्ते {contact} जी, ऑर्डर {po} की स्थिति: {status} (वादा: {promised})।",
        "hi-Latn": "Namaste {contact} ji, order {po} ka status: {status} (promise: {promised}).",
        "en": "Hello {contact}, order {po} is currently: {status} (promised {promised}).",
    },
}

LANG_NAMES = {"hi": "Hindi in Devanagari script", "hi-Latn": "Hinglish (Hindi written in Roman letters)", "en": "English"}
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_PROMISE = re.compile(r"discount|waive|waiver|refund|free of cost|compensat|छूट|मुफ्त|maaf kar|chhoot", re.I)


def _template(kind: str, facts: dict, lang: str) -> str:
    lang = lang if lang in ("hi", "hi-Latn", "en") else "en"
    if kind == "dispatch_update":
        short = ""
        if facts.get("short"):
            s = facts["short"]
            short = T["dispatch_short"][lang].format(short_item=facts["short_item"], qty=f"{s['short_qty']:g}", unit=s["unit"])
        return T[kind][lang].format(**{**facts, "short": short})
    if kind == "driver_ack":
        text = T[kind][lang].format(**facts)
        return text + (T["ewb_warning"][lang] if facts.get("ewb_issue") else "")
    if kind == "new_po":
        return T["new_po_hold" if facts["hold"] else "new_po_ok"][lang].format(**facts)
    if kind == "ask_which":
        opts = "\n".join("• " + o for o in facts["options"])
        return T[kind][lang].format(contact=facts["contact"], n=len(facts["options"]), options=opts)
    return T[kind][lang].format(**facts)


def draft_message(kind: str, facts: dict, lang: str) -> dict:
    lang = lang if lang in ("hi", "hi-Latn", "en") else "en"
    base = _template(kind, facts, lang)
    allowed = sorted(set(_NUM.findall(base)))
    out = {"language": lang, "template": base, "text": base, "writer": "template", "allowed_numbers": allowed}
    if os.getenv("PAHUNCH_LLM_REPLIES", "1") != "1" or not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        return out
    try:
        from google import genai

        client = genai.Client()
        prompt = (
            f"Rewrite this WhatsApp message from a steel supplier so it sounds natural and warm in {LANG_NAMES[lang]}. "
            "Keep every number, date, amount, PO, challan and vehicle code exactly as written. Do not add any promise, "
            "discount, amount or date. Keep it short. Return only the message.\n\n" + base
        )
        for model in config.GEMINI_MODELS:
            try:
                resp = client.models.generate_content(model=model, contents=prompt)
                cand = (resp.text or "").strip()
                break
            except Exception:  # noqa: BLE001
                cand = ""
        nums = set(_NUM.findall(cand))
        if cand and nums <= set(allowed) and all(n in nums for n in allowed):
            out.update(text=cand, writer="Gemini rewrite (numbers checked)")
        elif cand:
            out["writer"] = "template (Gemini rewrite rejected: it changed numbers)"
    except Exception as exc:  # noqa: BLE001
        out["writer"] = f"template (Gemini unavailable: {str(exc)[:60]})"
    return out


def guard_message(text: str, sie: SIELayer, allowed_numbers: list[str] | None = None) -> dict:
    """SIE classifier + two hard rules. Blocked messages wait for a human."""
    why = []
    scores = {}
    try:
        res = sie.classify([text], config.GUARD_LABELS, note="guard outgoing message")[0]
        scores = {lbl: round(s, 3) for lbl, s in res}
        safe = scores.get(config.GUARD_LABELS[0], 0.0)
        for lbl in config.GUARD_LABELS[1:]:
            if scores.get(lbl, 0.0) >= config.GUARD_THRESHOLD and scores.get(lbl, 0.0) > safe:
                why.append(f"SIE guard: '{lbl}' ({scores[lbl]})")
    except Exception as exc:  # noqa: BLE001 - fail closed
        why.append(f"guard model unavailable: {str(exc)[:80]}")
    if _PROMISE.search(text):
        why.append("rule: message promises a discount, waiver or refund that no human approved")
    if allowed_numbers is not None:
        extra = sorted(set(_NUM.findall(text)) - set(allowed_numbers))
        if extra:
            why.append(f"rule: numbers not backed by the facts: {extra}")
    return {"blocked": bool(why), "why": why, "sie_scores": scores}
