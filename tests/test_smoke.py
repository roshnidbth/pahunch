"""Run all six demo cases offline (fake SIE, no Gemini):  python -m pytest -q tests"""
from __future__ import annotations

import json
import os

os.environ["PAHUNCH_LLM_REPLIES"] = "0"

from pahunch import config, perceive  # noqa: E402
from pahunch.agent import Agent  # noqa: E402
from pahunch.sie import SIELayer  # noqa: E402
from tests.fakes import FakeSIEClient  # noqa: E402

OCR = """Sharma Traders ka maal nikal gaya, challan attached
SHREE GANESH STEEL INDUSTRIES, NAGPUR
DELIVERY CHALLAN (DEMO - synthetic document)
Challan No: DN-1123 Date: 05/12/2026
Buyer: Sharma Traders, Raipur PO Ref: PO-4471
Vehicle: MH40 AT 7788 Transporter: Shree Balaji Roadlines LR: LR-88412
E-way Bill: 3410 2298 7765 Valid upto: 08/12/2026
S.No | Description | Qty | Unit
1 | TMT BAR FE500D 10MM | 20.000 | MT
2 | TMT BAR FE500D 12MM | 12.000 | MT
12mm - 3 MT baad mein (short)"""


def run_all():
    perceive._gemini_read = lambda path, mime, prompt: OCR
    agent = Agent(SIELayer(client=FakeSIEClient()))
    cases = json.loads((config.SAMPLES_DIR / "cases.json").read_text(encoding="utf-8"))
    outs = {}
    for c in cases:
        f = str(config.SAMPLES_DIR / c["file"]) if c.get("file") else None
        outs[c["case_id"]] = agent.process(c, f)
    return agent, outs


def test_all_cases():
    agent, o = run_all()
    assert o["1-challan-photo"].matches["purchase_order"]["best"] == "PO-4471"
    assert any("short by 3" in r for r in o["1-challan-photo"].reasons)
    assert o["2-driver-hindi"].matches["purchase_order"]["best"] == "PO-4471"
    assert o["3-po-pdf"].status == "on hold (rule)"
    assert any(a["type"].startswith("accept liquidated") for a in o["4-transporter-sheet"].approvals)
    assert o["5-customer-hinglish"].status == "asked a question"
    assert o["6-unknown-english"].status == "no match"
    for out in o.values():
        assert out.message.get("text")
    a = agent.approvals[0]
    assert "approved" in agent.decide(a["approval_id"], True)
