"""How well are messy references matched?  python -m eval.run_eval

Compares Superlinked SIE (bge-m3 + bge-reranker-v2-m3, with confidence and
'no match') against plain fuzzy string matching (rapidfuzz), on references
written differently from the catalogue. Writes eval/results.md.
"""
from __future__ import annotations

import json
from pathlib import Path

from rapidfuzz import fuzz

from pahunch.match import Catalog, _card_customer, _card_item
from pahunch.sie import SIELayer

HERE = Path(__file__).parent
FUZZY_MIN = 60


def fuzzy(q, records, cards, key):
    scores = [fuzz.token_set_ratio(q.lower(), c.lower()) for c in cards]
    best = max(range(len(cards)), key=lambda i: scores[i])
    return records[best][key] if scores[best] >= FUZZY_MIN else "NONE"


def main():
    spec = json.loads((HERE / "references.json").read_text(encoding="utf-8"))
    cat = Catalog(SIELayer())
    rows, totals = [], {}
    for kind, records, cards, key, fn in [
        ("items", cat.items, [_card_item(i) for i in cat.items], "item_code", cat.match_item),
        ("customers", cat.customers, [_card_customer(c) for c in cat.customers], "customer_id", cat.match_customer),
    ]:
        for case in spec[kind]:
            m = fn(case["q"])
            sie_ans = m.best[key] if m.status == "matched" else "NONE"
            fz = fuzzy(case["q"], records, cards, key)
            rows.append({"kind": kind, "q": case["q"], "expected": case["expected"], "sie": sie_ans, "sie_conf": round(m.confidence, 2),
                         "sie_status": m.status, "fuzzy": fz})
            t = totals.setdefault(kind, {"n": 0, "sie": 0, "fuzzy": 0})
            t["n"] += 1
            t["sie"] += sie_ans == case["expected"]
            t["fuzzy"] += fz == case["expected"]
    n = sum(t["n"] for t in totals.values())
    lines = ["## Matching messy references (" + str(n) + " cases)", "", "| Set | Cases | Fuzzy string match | SIE (bge-m3 + reranker) |", "|---|---|---|---|"]
    for k, t in totals.items():
        lines.append(f"| {k} | {t['n']} | {t['fuzzy'] / t['n']:.0%} | {t['sie'] / t['n']:.0%} |")
    all_f = sum(t["fuzzy"] for t in totals.values()) / n
    all_s = sum(t["sie"] for t in totals.values()) / n
    lines.append(f"| **all** | {n} | **{all_f:.0%}** | **{all_s:.0%}** |")
    lines += ["", "| Reference | Expected | Fuzzy | SIE | SIE confidence / status |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['q']} | {r['expected']} | {r['fuzzy']} {'✅' if r['fuzzy'] == r['expected'] else '❌'} | "
                     f"{r['sie']} {'✅' if r['sie'] == r['expected'] else '❌'} | {r['sie_conf']} {r['sie_status']} |")
    md = "\n".join(lines) + "\n"
    (HERE / "results.md").write_text(md, encoding="utf-8")
    (HERE / "results.json").write_text(json.dumps({"totals": totals, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
