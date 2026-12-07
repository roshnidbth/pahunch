"""Pahunch: the PO-to-delivery agent.

For every incoming item (photo, PDF, CSV, WhatsApp text):
  read -> classify (SIE) -> extract typed record (SIE + strict patterns)
  -> match customer / item / PO / dispatch (SIE, with confidence)
  -> decide with business rules and history -> act (update tracker, queue approvals)
  -> reply in the sender's language -> guard check (SIE) -> structured JSON.
Nothing that commits money happens without a human click.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import time
import uuid
from dataclasses import asdict, dataclass, field

from . import config
from .extract import extract
from .match import Catalog
from .perceive import perceive
from .reply import draft_message, guard_message
from .sie import SIELayer


def _inr(x: float) -> str:
    """Indian digit grouping: 1863600 -> ₹18,63,600"""
    s = f"{int(round(x))}"
    if len(s) <= 3:
        return "₹" + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return "₹" + ",".join(parts + [tail])


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s[:10])


def _fmt_date(s: str) -> str:
    return _d(s).strftime("%d %b %Y")


@dataclass
class Outcome:
    case_id: str
    fmt: str
    sender: dict
    language: str
    reader: str = ""
    text: str = ""
    intent: dict = field(default_factory=dict)
    record: dict = field(default_factory=dict)
    matches: dict = field(default_factory=dict)
    status: str = ""
    summary: str = ""
    reasons: list = field(default_factory=list)
    rules: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    approvals: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    message: dict = field(default_factory=dict)
    sie_calls: list = field(default_factory=list)
    seconds: float = 0.0

    def to_json(self) -> dict:
        d = asdict(self)
        d.pop("text", None)
        return d


class Agent:
    def __init__(self, sie: SIELayer | None = None):
        self.sie = sie or SIELayer()
        self.catalog = Catalog(self.sie)
        self.approvals: list[dict] = []
        self.log: list[dict] = []
        self.sie.drain_calls()

    # ------------------------------------------------------------ helpers --
    def _log(self, kind, **data):
        rec = {"time": time.strftime("%H:%M:%S"), "kind": kind, **data}
        self.log.append(rec)
        with open(config.RUN_DIR / "actions.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def _approval(self, out: Outcome, kind: str, amount: float, reason: str):
        a = {"approval_id": "APR-" + uuid.uuid4().hex[:5].upper(), "case_id": out.case_id, "type": kind,
             "amount_inr": round(amount, 2), "amount": _inr(amount), "reason": reason, "status": "waiting for human"}
        self.approvals.append(a)
        out.approvals.append(a)
        self._log("approval_requested", **a)

    def _outstanding(self, cid):
        today = _d(config.TODAY)
        unpaid = [i for i in self.catalog.invoices if i["customer_id"] == cid and not i["paid"]]
        total = sum(i["amount_inr"] for i in unpaid)
        overdue = [dict(i, days_overdue=(today - _d(i["due_date"])).days) for i in unpaid if _d(i["due_date"]) < today]
        return total, overdue

    def _item_name(self, code):
        it = self.catalog.item(code)
        return it["name"] if it else code

    # --------------------------------------------------------------- main --
    def process(self, case: dict, file_path: str | None = None) -> Outcome:
        t0 = time.perf_counter()
        self.sie.drain_calls()
        sender = self.catalog.sender(case.get("sender", ""))
        try:
            p = perceive(case.get("format", "text"), case.get("text", ""), file_path)
        except Exception as exc:  # noqa: BLE001 - e.g. Gemini quota; keep going with what we have
            from .perceive import Perceived, detect_language

            cap = case.get("text", "")
            p = Perceived(case.get("format", "text"), cap, language=detect_language(cap), reader=f"could not read attachment: {str(exc)[:80]}")
        out = Outcome(case.get("case_id", "upload"), p.fmt, sender, p.language, p.reader, p.text)

        # 1. what is it? (SIE classify)
        cls = self.sie.classify([p.text[:1200]], config.INTENT_LABELS, note="what kind of message is this")[0]
        out.intent = {"label": cls[0][0], "confidence": round(cls[0][1], 3), "all": [(l, round(s, 3)) for l, s in cls[:3]]}
        if p.fmt == "csv":
            out.intent["label"] = "transporter or driver status update"
        if p.fmt == "pdf" and re.search(r"purchase order", p.text, re.I):
            out.intent["label"] = "purchase order"

        # 2. typed record (strict patterns + SIE GLiNER)
        out.record = extract(p.text if p.fmt != "csv" else "", self.sie)

        if p.fmt == "csv":
            self._transporter_sheet(out, p.rows)
        else:
            self._single(out)

        out.sie_calls = [c.__dict__ for c in self.sie.drain_calls()]
        out.seconds = round(time.perf_counter() - t0, 1)
        self._log("case_done", case_id=out.case_id, status=out.status)
        (config.RUN_DIR / f"{out.case_id}.json").write_text(json.dumps(out.to_json(), ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return out

    # ------------------------------------------------- single message/doc --
    def _single(self, out: Outcome):
        rec, cat = out.record, self.catalog

        # customer: phone number first, SIE for names in the text
        cust, cust_m = None, None
        if out.sender.get("customer_id"):
            cust = cat.customer(out.sender["customer_id"])
            out.matches["customer"] = {"status": "matched", "best": cust["name"], "confidence": 1.0, "method": "sender's phone number"}
        names = rec["entities"].get("company or customer name", []) + rec["entities"].get("person name", [])
        if names:
            cust_m = cat.match_customer(" / ".join(names[:3]))
            out.matches["customer_from_text"] = cust_m.as_dict() | {"query": " / ".join(names[:3])}
            if cust is None and cust_m.status == "matched":
                cust = cust_m.best
        elif cust is None and out.fmt in ("pdf", "image"):
            head = " ".join(out.text.splitlines()[:4])
            cust_m = cat.match_customer(head)
            out.matches["customer_from_text"] = cust_m.as_dict() | {"query": head[:120]}
            if cust_m.status == "matched":
                cust = cust_m.best

        # items: document lines or product words, matched with SIE
        items = []
        queries = [(l["description"], l) for l in rec["item_lines"]] or [(t, None) for t in rec["entities"].get("steel product", [])]
        for q, line in queries[:6]:
            m = cat.match_item(q)
            items.append({"query": q, "line": line, **m.as_dict()})
        out.matches["items"] = items
        item_codes = [i["best"]["item_code"] for i in items if i["status"] == "matched"]

        # dispatch: challan / LR / vehicle (full or last 4 digits)
        disp = None
        for dn in rec["challan_numbers"]:
            disp = disp or cat.dispatch_by(dn=dn)
        for lr in rec["lr_numbers"]:
            disp = disp or cat.dispatch_by(lr=lr)
        for v in rec["vehicle_numbers"]:
            disp = disp or cat.dispatch_by(vehicle=v)
        for tail in rec["vehicle_partial"]:
            disp = disp or cat.dispatch_by(vehicle_tail=tail)
        if disp:
            out.matches["dispatch"] = {"status": "matched", "best": disp["dn_no"], "vehicle": disp["vehicle_no"], "confidence": 1.0, "method": "challan / LR / vehicle number"}

        # PO: explicit number, then dispatch, then customer's open orders
        po, po_note = None, ""
        missing = []
        for n in rec["po_numbers"]:
            hit = cat.po(n)
            if hit:
                po = hit
            else:
                missing.append(n)
        if po is None and disp:
            po = cat.po(disp["po_no"])
        open_pos = []
        if po is None and cust and not missing:
            open_pos = cat.open_pos(cust["customer_id"])
            if item_codes:
                open_pos = [x for x in open_pos if any(l["item_code"] in item_codes for l in x["lines"])]
            if len(open_pos) == 1:
                po, po_note = open_pos[0], "only open order of this customer with these items"
        if po:
            out.matches["purchase_order"] = {"status": "matched", "best": po["po_no"], "confidence": 1.0, "method": po_note or "PO / challan number"}
            if cust is None:
                cust = cat.customer(po["customer_id"])
            elif cust["customer_id"] != po["customer_id"]:
                out.reasons.append(f"Customer named in the text ({cust['name']}) differs from the PO's customer; trusting the PO.")
                cust = cat.customer(po["customer_id"])
        elif len(open_pos) > 1:
            out.matches["purchase_order"] = {"status": "ambiguous", "candidates": [x["po_no"] for x in open_pos], "method": "customer has several open orders"}

        intent = out.intent["label"]
        is_doc = out.fmt in ("pdf", "image")
        if missing and cust and (intent == "purchase order" or (is_doc and re.search(r"purchase order", out.text, re.I))):
            self._new_po(out, missing[0], cust, items)
        elif missing and not po:
            self._no_match(out, f"{missing[0]} is not in our records" + ("" if cust else ", and the sender is not a known customer"))
        elif po is None and len(open_pos) > 1:
            self._ask_which(out, cust, open_pos)
        elif po is None:
            self._no_match(out, "No customer or order in our records matches this message")
        elif is_doc and rec["item_lines"] and (disp or rec["challan_numbers"] or intent == "delivery challan or dispatch note"):
            self._challan(out, po, cust, disp, items)
        elif out.sender.get("kind") == "driver" or intent == "transporter or driver status update":
            self._driver_update(out, po, cust, disp, items)
        else:
            self._status_reply(out, po, cust)

    # ---------------------------------------------------------- decisions --
    def _challan(self, out, po, cust, disp, items):
        out.rules.append("R1 short shipment: dispatched qty vs PO qty, line by line")
        dispatched, lines_txt, shorts = {}, [], []
        for it in items:
            if it["status"] == "matched" and it["line"]:
                dispatched[it["best"]["item_code"]] = dispatched.get(it["best"]["item_code"], 0) + it["line"]["qty"]
        value = 0.0
        for l in po["lines"]:
            q = dispatched.get(l["item_code"], 0)
            value += q * l["rate_inr"]
            lines_txt.append(f"{self._item_name(l['item_code'])} {q:g} {l['unit']}")
            if q < l["qty"]:
                shorts.append({"item_code": l["item_code"], "short_qty": l["qty"] - q, "unit": l["unit"], "ordered": l["qty"], "dispatched": q})
        if disp:
            disp["lines"] = [{"item_code": k, "qty": v} for k, v in dispatched.items()]
            disp["status"] = "in transit"
        po["status"] = "partly dispatched" if shorts else "dispatched"
        out.actions.append(f"Tracker: {po['po_no']} → {po['status']}; {disp['dn_no'] if disp else 'challan'} lines recorded")
        if shorts:
            s = shorts[0]
            out.reasons.append(f"{self._item_name(s['item_code'])}: ordered {s['ordered']:g} {s['unit']}, dispatched {s['dispatched']:g} → short by {s['short_qty']:g} {s['unit']}.")
            out.actions.append(f"Backorder created: {s['short_qty']:g} {s['unit']} {self._item_name(s['item_code'])} for {po['po_no']}")
            out.status = "needs approval"
            out.summary = f"Challan matched to {po['po_no']}. Short shipment found, so the invoice is raised only for what was dispatched and waits for approval."
        else:
            out.status = "needs approval"
            out.summary = f"Challan matched to {po['po_no']}; full quantity dispatched."
        self._approval(out, "release invoice for dispatched quantity", value,
                       f"{po['po_no']} via {disp['dn_no'] if disp else 'challan'}: invoice only what left the plant")
        eta = disp.get("eta") if disp else po["promised_date"]
        facts = {"contact": cust["contact"], "po": po["po_no"], "dn": disp["dn_no"] if disp else "", "vehicle": disp["vehicle_no"] if disp else "",
                 "lines": "; ".join(lines_txt), "eta": _fmt_date(eta), "short": shorts[0] if shorts else None,
                 "short_item": self._item_name(shorts[0]["item_code"]) if shorts else ""}
        self._reply(out, "dispatch_update", facts, to=cust, lang=cust["language"])

    def _driver_update(self, out, po, cust, disp, items):
        out.rules += ["R2 on-time check: ETA vs promised date", "R3 e-way bill must be valid until delivery"]
        eta = next((d.split(" ")[0] for d in out.record["dates"]), disp.get("eta") if disp else po["promised_date"])
        late = (_d(eta) - _d(po["promised_date"])).days
        if disp:
            disp["status"], disp["eta"] = "reached destination city", eta
        po["status"] = "reached destination city"
        out.actions.append(f"Tracker: {po['po_no']} → reached destination; expected unloading {_fmt_date(eta)}")
        cross = out.matches.get("customer_from_text", {})
        if cross.get("status") == "matched":
            ok = cross["best"]["customer_id"] == po["customer_id"]
            out.reasons.append(("✅ " if ok else "⚠️ ") + f"Name in the message matched {cross['best']['name']} with confidence {cross['confidence']}, " + ("same as the PO." if ok else "different from the PO!"))
        out.reasons.append(f"Promised {_fmt_date(po['promised_date'])}, expected {_fmt_date(eta)}: " + ("on time." if late <= 0 else f"{late} day(s) late."))
        ewb_issue = disp and disp.get("ewb_valid_upto") and _d(disp["ewb_valid_upto"]) < _d(eta)
        if ewb_issue:
            out.reasons.append(f"E-way bill valid only until {_fmt_date(disp['ewb_valid_upto'])}, before delivery: must be extended.")
            out.status = "on hold (rule)"
        else:
            if disp and disp.get("ewb_valid_upto"):
                out.reasons.append(f"E-way bill valid until {_fmt_date(disp['ewb_valid_upto'])}: covers delivery.")
            out.status = "auto-updated"
        out.summary = f"Messy reference resolved to {po['po_no']} ({cust['name']}); delivery status updated."
        facts = {"po": po["po_no"], "customer": cust["name"], "city": cust["city"], "eta": _fmt_date(eta), "ewb_issue": bool(ewb_issue)}
        self._reply(out, "driver_ack", facts, to={"contact": out.sender["name"]}, lang=out.language)

    def _new_po(self, out, po_no, cust, items):
        out.rules += ["R4 credit check: outstanding + new order vs credit limit", f"R5 no invoice overdue more than {config.OVERDUE_DAYS_HOLD} days", "R6 PO rate vs list rate"]
        lines, value = [], 0.0
        for it in items:
            if it["status"] == "matched" and it["line"]:
                master = it["best"]
                qty = it["line"]["qty"]
                lines.append({"line": len(lines) + 1, "item_code": master["item_code"], "qty": qty, "unit": master["unit"], "rate_inr": master["rate_inr"]})
                value += qty * master["rate_inr"]
        amounts = out.record["amounts_inr"]
        if amounts and abs(max(amounts) - value) > 1:
            out.reasons.append(f"⚠️ PO total {_inr(max(amounts))} differs from list-price value {_inr(value)}.")
        elif amounts:
            out.reasons.append(f"✅ PO total {_inr(max(amounts))} matches list prices.")
        promised = next((d for d in out.record["dates"] if _d(d) > _d(config.TODAY)), None)
        new = {"po_no": po_no, "customer_id": cust["customer_id"], "po_date": config.TODAY, "promised_date": promised or config.TODAY,
               "lines": lines, "status": "received", "ld_clause": None, "payment_terms_days": 30}
        self.catalog.pos.append(new)
        outstanding, overdue = self._outstanding(cust["customer_id"])
        limit = cust["credit_limit_inr"]
        out.reasons.append(f"Outstanding {_inr(outstanding)} + this order {_inr(value)} = {_inr(outstanding + value)} vs credit limit {_inr(limit)}.")
        worst = max(overdue, key=lambda i: i["days_overdue"]) if overdue else None
        if worst:
            out.reasons.append(f"{worst['invoice_no']} ({_inr(worst['amount_inr'])}) is {worst['days_overdue']} days overdue.")
        hold = (outstanding + value > limit) or (worst and worst["days_overdue"] > config.OVERDUE_DAYS_HOLD)
        if hold:
            new["status"] = "on credit hold"
            out.status = "on hold (rule)"
            out.summary = f"New order {po_no} recorded but held: credit rules failed. Dispatch is not scheduled until payment or an approved override."
            self._approval(out, "override credit hold and schedule dispatch", value, f"{po_no} for {cust['name']}")
        else:
            new["status"] = "accepted"
            out.status = "auto-updated"
            out.summary = f"New order {po_no} accepted and queued for production."
        out.actions.append(f"Tracker: {po_no} created → {new['status']}")
        facts = {"contact": cust["contact"], "po": po_no, "value": _inr(value), "hold": bool(hold),
                 "overdue_inv": worst["invoice_no"] if worst else "", "overdue_amt": _inr(worst["amount_inr"]) if worst else "",
                 "days": worst["days_overdue"] if worst else 0}
        self._reply(out, "new_po", facts, to=cust, lang=cust["language"])

    def _ask_which(self, out, cust, open_pos):
        out.rules.append("R7 never guess between orders: ask")
        opts = []
        for x in open_pos:
            names = " + ".join(self._item_name(l["item_code"]) for l in x["lines"])
            opts.append(f"{x['po_no']} ({names}, {x['status']}, promised {_fmt_date(x['promised_date'])})")
        out.status = "asked a question"
        out.summary = f"{cust['name']} has {len(open_pos)} open orders and the message doesn't say which one, so the agent asks instead of guessing."
        out.reasons.append("Open orders: " + "; ".join(opts))
        self._reply(out, "ask_which", {"contact": cust["contact"], "options": opts}, to=cust, lang=out.language)

    def _no_match(self, out, why):
        out.rules.append("R8 no match: say so, don't guess")
        cm = out.matches.get("customer_from_text")
        if cm:
            out.reasons.append(f"Closest customer was {cm['candidates'][0]['name']} at confidence {cm['confidence']}, below the match threshold.")
        out.status = "no match"
        out.summary = why + "."
        out.reasons.append(why + ".")
        facts = {"refs": ", ".join(out.record["po_numbers"]) or "this order",
                 "party": ", ".join(out.record["entities"].get("company or customer name", [])) or "your company"}
        self._reply(out, "no_match", facts, to={"contact": "there"}, lang=out.language)

    def _status_reply(self, out, po, cust):
        out.status = "auto-updated"
        out.summary = f"Status of {po['po_no']} shared."
        facts = {"contact": cust["contact"], "po": po["po_no"], "status": po["status"], "promised": _fmt_date(po["promised_date"])}
        self._reply(out, "status", facts, to=cust, lang=out.language)

    # --------------------------------------------------- spreadsheet rows --
    def _transporter_sheet(self, out, rows):
        out.rules += ["R2 on-time check: ETA vs promised date", "R3 e-way bill must be valid until delivery",
                      "R9 late delivery: liquidated damages from the PO's LD clause"]
        cat, messages = self.catalog, []
        statuses = []
        for r in rows:
            veh = re.sub(r"\W", "", r.get("Vehicle No", "")).upper()
            disp = cat.dispatch_by(vehicle=veh)
            row = {"lr": r.get("LR No"), "vehicle": veh, "party": r.get("Party"), "status": r.get("Status"), "eta": r.get("Expected Delivery")}
            if not disp:
                row["result"] = "no match: not one of our dispatches, so ignored and flagged to the transporter"
                out.rows.append(row)
                continue
            po = cat.po(disp["po_no"])
            cust = cat.customer(po["customer_id"])
            try:
                eta = dt.datetime.strptime(r.get("Expected Delivery", "")[:10], "%d-%m-%Y").date().isoformat()
            except ValueError:
                eta = disp.get("eta") or po["promised_date"]
            late = (_d(eta) - _d(po["promised_date"])).days
            text_status = r.get("Status", "").lower()
            disp["eta"] = eta
            if "deliver" in text_status:
                disp["status"] = po["status"] = "delivered"
                row["result"] = f"{po['po_no']} delivered ✅ (POD received)"
            elif late > 0:
                disp["status"] = po["status"] = f"delayed ({r.get('Current Location')})"
                res = [f"{po['po_no']} {late} days late"]
                if po.get("ld_clause"):
                    weeks = math.ceil(late / 7)
                    value = sum(l["qty"] * l["rate_inr"] for l in po["lines"])
                    pct = min(po["ld_clause"]["rate_pct_per_week"] * weeks, po["ld_clause"]["max_pct"])
                    ld = value * pct / 100
                    out.reasons.append(f"{po['po_no']} ({cust['name']}): promised {_fmt_date(po['promised_date'])}, now {_fmt_date(eta)} → {late} days late. "
                                       f"LD clause {po['ld_clause']['rate_pct_per_week']}%/week (max {po['ld_clause']['max_pct']}%) on {_inr(value)} → {_inr(ld)}.")
                    self._approval(out, "accept liquidated damages / issue credit note", ld, f"{po['po_no']} late by {late} days ({r.get('Status')})")
                    res.append(f"LD exposure {_inr(ld)} → approval")
                if disp.get("ewb_valid_upto") and _d(disp["ewb_valid_upto"]) < _d(eta):
                    out.reasons.append(f"E-way bill {disp['ewb_no']} for {disp['dn_no']} expires {_fmt_date(disp['ewb_valid_upto'])}, before the new ETA: extend it before the truck moves.")
                    out.actions.append(f"Task for logistics: extend e-way bill {disp['ewb_no']} ({disp['dn_no']})")
                    res.append("e-way bill must be extended")
                row["result"] = "; ".join(res)
                messages.append((po, cust, disp, eta, r))
            else:
                disp["status"] = po["status"] = r.get("Status", disp["status"]).lower()
                row["result"] = f"{po['po_no']} on time ({r.get('Status')})"
            statuses.append(row["result"])
            out.rows.append(row)
        out.actions.append(f"Tracker: {len(statuses)} dispatches updated from the transporter sheet")
        out.matches["rows"] = {"matched": len(statuses), "no_match": len(rows) - len(statuses), "method": "vehicle number (exact)"}
        if messages:
            po, cust, disp, eta, r = messages[0]
            out.status = "needs approval" if out.approvals else "on hold (rule)"
            out.summary = f"{len(rows)} rows read. {po['po_no']} for {cust['name']} is late: customer informed, LD and e-way bill actions queued."
            item = self._item_name(po["lines"][0]["item_code"])
            facts = {"contact": cust["contact"], "po": po["po_no"], "qty": f"{po['lines'][0]['qty']:g} {po['lines'][0]['unit']}", "item": item,
                     "dn": disp["dn_no"], "vehicle": disp["vehicle_no"], "location": r.get("Current Location"),
                     "reason": r.get("Status", "").split("-")[-1].strip(), "eta": _fmt_date(eta), "promised": _fmt_date(po["promised_date"])}
            self._reply(out, "delay_notice", facts, to=cust, lang=cust["language"])
        else:
            out.status = "auto-updated"
            out.summary = f"{len(rows)} rows read; all dispatches on time."

    # -------------------------------------------------------------- reply --
    def _reply(self, out, kind, facts, to, lang):
        msg = draft_message(kind, facts, lang)
        verdict = guard_message(msg["text"], self.sie, msg.get("allowed_numbers", []))
        msg["guard"] = verdict
        msg["to"] = to.get("contact") or to.get("name")
        if verdict["blocked"]:
            msg["status"] = "held for human review (guard)"
            self._approval(out, "review outgoing message flagged by guard", 0, "; ".join(verdict["why"]))
        else:
            msg["status"] = "ready to send"
        out.message = msg
        self._log("message_drafted", case_id=out.case_id, to=msg["to"], status=msg["status"])

    # --------------------------------------------------------- approvals --
    def decide(self, approval_id: str, approve: bool) -> str:
        a = next((x for x in self.approvals if x["approval_id"] == approval_id), None)
        if not a:
            return "No such approval."
        if a["status"] != "waiting for human":
            return f"{approval_id} was already {a['status']}."
        a["status"] = "approved" if approve else "rejected"
        self._log("approval_" + a["status"], **a)
        return f"{approval_id} {a['status']} by a human: {a['type']} ({a['amount']})."

    def tracker(self) -> list[dict]:
        rows = []
        for p in self.catalog.pos:
            c = self.catalog.customer(p["customer_id"])
            disp = next((d for d in self.catalog.dispatches if d["po_no"] == p["po_no"]), None)
            rows.append({"PO": p["po_no"], "Customer": c["name"] if c else p["customer_id"], "Items": ", ".join(f"{l['item_code']} {l['qty']:g}{l['unit']}" for l in p["lines"]),
                         "Promised": p["promised_date"], "Status": p["status"], "Challan": disp["dn_no"] if disp else "", "Vehicle": disp["vehicle_no"] if disp else "",
                         "ETA": disp.get("eta", "") if disp else ""})
        return rows
