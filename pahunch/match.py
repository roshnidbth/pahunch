"""Match messy references to the customer list, item master, POs and dispatches.

Exact identifiers (PO / challan / LR / vehicle numbers, sender phone) are looked
up directly. Messy words ("शर्मा जी वाला 10 mm सरिया", "TMT Saria 12 mm Fe-500D")
are matched with Superlinked SIE: bge-m3 embeddings shortlist candidates, then
bge-reranker-v2-m3 scores them, giving a 0-1 confidence. Low confidence means
"no match"; two close candidates mean "ask, don't guess".
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import numpy as np

from . import config
from .sie import SIELayer


SIZE_RE = re.compile(r"(\d+)\s*(?:mm\b|millimet|inch|in\b|\"|nb\b|gauge|swg|no\b|x\s*\d)", re.I)


def load(name: str):
    return json.loads((config.DATA_DIR / name).read_text(encoding="utf-8"))


def _card_customer(c: dict) -> str:
    return f"{c['name']}, {c['city']}. Contact: {c['contact']}. Also called: {', '.join(c['aliases'])}"


def _card_item(i: dict) -> str:
    return f"{i['name']} ({i['item_code']}). Also called: {', '.join(i['aliases'])}"


@dataclass
class Match:
    status: str  # matched | ambiguous | no match
    best: dict | None
    confidence: float
    candidates: list[dict]
    method: str

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "best": self.best,
            "confidence": round(self.confidence, 3),
            "method": self.method,
            "candidates": self.candidates[:3],
        }


class Catalog:
    """Reference data + SIE embeddings, built once at start-up."""

    def __init__(self, sie: SIELayer):
        self.sie = sie
        self.customers = load("customers.json")
        self.items = load("items.json")
        self.contacts = load("contacts.json")
        self.pos = load("purchase_orders.json")
        self.dispatches = load("dispatches.json")
        self.invoices = load("invoices.json")
        self._cust_cards = [_card_customer(c) for c in self.customers]
        self._item_cards = [_card_item(i) for i in self.items]
        self._cust_vecs = sie.embed(self._cust_cards, note="index customer list")
        self._item_vecs = sie.embed(self._item_cards, note="index item master")

    # ---------------------------------------------------------- lookups --
    def customer(self, cid):
        return next((c for c in self.customers if c["customer_id"] == cid), None)

    def item(self, code):
        return next((i for i in self.items if i["item_code"] == code), None)

    def po(self, po_no):
        return next((p for p in self.pos if p["po_no"] == po_no), None)

    def sender(self, phone):
        c = next((c for c in self.customers if c["phone"] == phone), None)
        if c:
            return {"kind": "customer", "name": c["contact"], "customer_id": c["customer_id"], "language": c["language"]}
        k = next((k for k in self.contacts if k["phone"] == phone), None)
        if k:
            return {"kind": k["role"], "name": k["name"], "language": k["language"]}
        return {"kind": "unknown", "name": phone, "language": "en"}

    def dispatch_by(self, *, dn=None, lr=None, vehicle=None, vehicle_tail=None):
        for d in self.dispatches:
            if dn and d["dn_no"] == dn:
                return d
            if lr and d.get("lr_no") == lr:
                return d
            if vehicle and d["vehicle_no"] == vehicle:
                return d
        if vehicle_tail:
            hits = [d for d in self.dispatches if d["vehicle_no"].endswith(vehicle_tail) and d["status"] != "delivered"]
            if len(hits) == 1:
                return hits[0]
        return None

    def open_pos(self, cid):
        return [p for p in self.pos if p["customer_id"] == cid and p["status"] not in ("delivered", "closed")]

    # ------------------------------------------------------- SIE match --
    def _sie_match(self, query: str, cards: list[str], vecs: np.ndarray, records: list[dict], key: str, what: str) -> Match:
        qv = self.sie.embed([query], is_query=True, note=f"query: {what}")[0]
        order = list(np.argsort(-(vecs @ qv))[:6])
        conf = self.sie.rerank(query, [cards[i] for i in order], note=f"rerank {what}")
        if what == "item":  # spec check: a size in the query (10 mm, 2 inch, 50 NB) must appear in the item
            qn = set(SIZE_RE.findall(query))
            if qn:
                conf = [c if qn <= set(re.findall(r"\d+", cards[i])) else c * 0.25 for i, c in zip(order, conf)]
        ranked = sorted(zip(order, conf), key=lambda x: -x[1])
        cands = [{key: records[i][key], "name": records[i]["name"], "confidence": round(c, 3)} for i, c in ranked]
        top = ranked[0][1] if ranked else 0.0
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        if top < config.NO_MATCH_MAX:
            status = "no match"
        elif top >= config.MATCH_MIN and top - second >= config.AMBIGUOUS_MARGIN:
            status = "matched"
        else:
            status = "ambiguous"
        best = records[ranked[0][0]] if status == "matched" else None
        return Match(status, best, top, cands, f"SIE {config.EMBED_MODEL} + {config.RERANK_MODEL}")

    def match_customer(self, query: str) -> Match:
        return self._sie_match(query, self._cust_cards, self._cust_vecs, self.customers, "customer_id", "customer")

    def match_item(self, query: str) -> Match:
        return self._sie_match(query, self._item_cards, self._item_vecs, self.items, "item_code", "item")
