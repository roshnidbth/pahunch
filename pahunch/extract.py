"""Typed record extraction.

Hard identifiers (PO / challan / LR / vehicle / e-way bill numbers, dates,
quantities, rupee amounts) are parsed with strict patterns so they are exact.
Everything soft (customer names, people, product words, places) comes from the
Superlinked SIE GLiNER model, which reads Hindi, Hinglish and English.
"""
from __future__ import annotations

import datetime as dt
import re

from . import config
from .sie import SIELayer

PO_RE = re.compile(r"\bP\.?\s?O\.?\s*(?:no\.?|number|#|:|-)?\s*-?\s*(\d{3,5})\b", re.I)
DN_RE = re.compile(r"\b(?:DN|challan\s*no\.?)\s*[-:#]?\s*(?:DN-)?(\d{3,5})\b", re.I)
LR_RE = re.compile(r"\bLR\s*[-:#]?\s*(\d{4,6})\b", re.I)
VEH_RE = re.compile(r"\b([A-Z]{2})\s?-?(\d{1,2})\s?-?([A-Z]{1,3})\s?-?(\d{4})\b")
VEH_PARTIAL_RE = re.compile(r"(?:gaadi|gadi|गाड़ी|गाडी|vehicle|truck|ट्रक)\s*(?:no\.?|number|नंबर)?\s*[:\-]?\s*(\d{4})\b", re.I)
EWB_RE = re.compile(r"\b(\d{4}\s?\d{4}\s?\d{4})\b")
DATE_RE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b")
QTY_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*\|?\s*(MT|M\.T\.|tons?|tonnes?|pcs|nos|kg)\b", re.I)
AMT_RE = re.compile(r"(?:INR|Rs\.?|₹)\s*(\d[\d,]*(?:\.\d+)?)", re.I)
TOMORROW_RE = re.compile(r"(कल|\bkal\b|tomorrow)", re.I)
NOTE_RE = re.compile(r"\b(short|baad|pending|balance|remaining|baaki|बाकी)\b", re.I)
HEADER_WORDS = {"s.no", "item description", "description", "qty", "unit", "rate (inr)", "amount (inr)", "rate", "amount"}

UNIT_MAP = {"mt": "MT", "m.t.": "MT", "ton": "MT", "tons": "MT", "tonne": "MT", "tonnes": "MT", "pcs": "pcs", "nos": "pcs", "kg": "kg"}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _item_lines(text: str) -> list[dict]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    found = []
    for i, ln in enumerate(lines):
        if NOTE_RE.search(ln):  # "3 MT baad mein (short)" is a note, not a dispatched line
            continue
        for m in QTY_RE.finditer(ln):
            qty, unit = _num(m.group(1)), UNIT_MAP.get(m.group(2).lower(), m.group(2))
            desc = ""
            if "|" in ln:  # table row on one line
                cells = [c.strip() for c in ln.split("|")]
                desc = max(cells, key=lambda c: sum(ch.isalpha() for ch in c))
            else:
                before = ln[: m.start()].strip(" -:|")
                if sum(ch.isalpha() for ch in before) >= 4:
                    desc = before
                else:  # description is on an earlier line (PDF tables)
                    for j in range(i - 1, max(-1, i - 4), -1):
                        cand = lines[j]
                        if "|" in cand:
                            break
                        if sum(ch.isalpha() for ch in cand) >= 4 and cand.lower() not in HEADER_WORDS:
                            desc = cand
                            break
            desc = re.sub(r"^\s*\d{1,2}[.)]?\s+(?=[A-Za-z\u0900-\u097F])", "", desc)  # drop a leading serial number
            if desc and not re.search(r"total|valid|e-?way", desc, re.I):
                found.append({"description": desc, "qty": qty, "unit": unit})
    # de-duplicate
    seen, out = set(), []
    for f in found:
        key = (f["description"].lower(), f["qty"], f["unit"])
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def extract(text: str, sie: SIELayer | None, today: str = config.TODAY) -> dict:
    rec: dict = {
        "po_numbers": sorted({f"PO-{m}" for m in PO_RE.findall(text)}),
        "challan_numbers": sorted({f"DN-{m}" for m in DN_RE.findall(text)}),
        "lr_numbers": sorted({f"LR-{m}" for m in LR_RE.findall(text)}),
        "vehicle_numbers": sorted({"".join(g) for g in VEH_RE.findall(text.upper())}),
        "vehicle_partial": sorted(set(VEH_PARTIAL_RE.findall(text))),
        "eway_bill_numbers": sorted({m.replace(" ", "") for m in EWB_RE.findall(text) if re.search(r"e-?way|ewb", text, re.I)}),
        "dates": [],
        "item_lines": _item_lines(text),
        "amounts_inr": [_num(a) for a in AMT_RE.findall(text) if any(ch.isdigit() for ch in a)],
        "entities": {},
    }
    for d, m, y in DATE_RE.findall(text):
        try:
            rec["dates"].append(dt.date(int(y), int(m), int(d)).isoformat())
        except ValueError:
            pass
    if TOMORROW_RE.search(text):
        rec["dates"].append((dt.date.fromisoformat(today) + dt.timedelta(days=1)).isoformat() + " (said 'tomorrow')")

    if sie is not None and text.strip():
        try:
            ents = sie.entities([text[:1500]], config.ENTITY_LABELS, note="typed record: names, products, places")[0]
            for e in ents:
                if float(e.get("score", 0)) >= 0.35:
                    rec["entities"].setdefault(e["label"], [])
                    if e["text"] not in rec["entities"][e["label"]]:
                        rec["entities"][e["label"]].append(e["text"])
        except Exception as exc:  # noqa: BLE001
            rec["entities"] = {"error": str(exc)}
    return rec
