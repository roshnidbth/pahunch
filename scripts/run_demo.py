"""Run the six demo cases from the command line and print what Pahunch decided.

  python -m scripts.run_demo
"""
from __future__ import annotations

import json

from pahunch import config
from pahunch.agent import Agent


def main():
    agent = Agent()
    cases = json.loads((config.SAMPLES_DIR / "cases.json").read_text(encoding="utf-8"))
    for c in cases:
        f = str(config.SAMPLES_DIR / c["file"]) if c.get("file") else None
        o = agent.process(c, f)
        print(f"\n=== {c['case_id']} [{o.fmt}, {o.language}] → {o.status.upper()}")
        print(o.summary)
        for r in o.reasons:
            print("  ·", r)
        for a in o.approvals:
            print(f"  ⏳ approval {a['approval_id']}: {a['type']} {a['amount']}")
        m = o.message
        print(f"  💬 to {m.get('to')} ({m.get('language')}, {m.get('status')}):\n     " + (m.get("text") or "").replace("\n", "\n     "))
        if m.get("guard", {}).get("why"):
            print("  guard:", m["guard"]["why"])


if __name__ == "__main__":
    main()
