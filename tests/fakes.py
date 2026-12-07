"""Offline stand-ins used ONLY by the smoke test, so CI can run without a GPU
or API keys. The real app always talks to Superlinked SIE and Gemini."""
from __future__ import annotations

import hashlib
import re

import numpy as np

_W = re.compile(r"[a-z]+")


def _vec(text: str, dim: int = 256) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    for w in _W.findall(text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dim] += 1
    return v


class FakeSIEClient:
    def encode(self, model, items, **kw):
        return [{"dense": _vec(i["text"])} for i in items]

    def score(self, model, query, items, **kw):
        q = set(_W.findall(query["text"].lower()))
        scored = []
        for it in items:
            t = set(_W.findall(it["text"].lower()))
            scored.append({"item_id": it["id"], "score": 4 * len(q & t) / (len(q) or 1) - 2, "rank": 0})
        scored.sort(key=lambda s: -s["score"])
        return {"scores": scored}

    def extract(self, model, items, labels=None, **kw):
        out = []
        for it in items:
            text = it["text"]
            if "gliner" in model:
                ents = [
                    {"text": m.group(), "label": "ip address", "score": 0.9, "start": m.start(), "end": m.end()}
                    for m in re.finditer(r"(\d{1,3}\.){3}\d{1,3}", text)
                ]
                out.append({"entities": ents})
            else:
                low = text.lower()
                cls = []
                for i, lbl in enumerate(labels):
                    s = 0.1 + 0.8 * any(w in low for w in lbl.split() if len(w) > 3)
                    cls.append({"label": lbl, "score": s - i * 0.001})
                out.append({"classifications": cls})
        return out
