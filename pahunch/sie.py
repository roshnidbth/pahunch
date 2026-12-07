"""Thin wrapper around the Superlinked SIE client.

Every call is timed and recorded so the UI and README can show exactly which
SIE model did which job. Connection settings come from the environment:
  SIE_BASE_URL  e.g. http://localhost:8080 (self-hosted open-source SIE)
  SIE_API_KEY   for SIE Serverless (console.superlinked.com)
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass, field

import numpy as np

from . import config


@dataclass
class SIECall:
    op: str
    model: str
    n_items: int
    ms: float
    note: str = ""


@dataclass
class SIELayer:
    client: object = None
    calls: list[SIECall] = field(default_factory=list)

    def __post_init__(self):
        if self.client is None:
            from sie_sdk import SIEClient

            base = os.getenv("SIE_BASE_URL")
            key = os.getenv("SIE_API_KEY")
            kwargs = {}
            if base:
                kwargs["base_url"] = base
            if key:
                kwargs["api_key"] = key
            self.client = SIEClient(**kwargs)

    # -- helpers ---------------------------------------------------------------
    def _item(self, text: str, item_id: str | None = None):
        from sie_sdk.types import Item

        return Item(id=item_id, text=text) if item_id is not None else Item(text=text)

    def _log(self, op, model, n, t0, note=""):
        self.calls.append(SIECall(op, model, n, round((time.perf_counter() - t0) * 1000, 1), note))

    def drain_calls(self) -> list[SIECall]:
        out, self.calls = self.calls, []
        return out

    # -- encode ----------------------------------------------------------------
    def embed(self, texts: list[str], is_query: bool = False, note: str = "") -> np.ndarray:
        """Dense vectors from bge-m3, L2-normalised."""
        t0 = time.perf_counter()
        vecs = []
        for start in range(0, len(texts), 64):
            batch = [self._item(t) for t in texts[start : start + 64]]
            res = self.client.encode(config.EMBED_MODEL, batch, is_query=is_query)
            vecs.extend(np.asarray(r["dense"], dtype=np.float32) for r in res)
        self._log("encode", config.EMBED_MODEL, len(texts), t0, note)
        mat = np.vstack(vecs) if vecs else np.zeros((0, 1), dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        return mat / np.clip(norms, 1e-9, None)

    # -- score -----------------------------------------------------------------
    def rerank(self, query: str, docs: list[str], note: str = "") -> list[float]:
        """Cross-encoder relevance for each doc, mapped to a 0..1 confidence."""
        if not docs:
            return []
        t0 = time.perf_counter()
        res = self.client.score(
            config.RERANK_MODEL,
            query=self._item(query),
            items=[self._item(d, str(i)) for i, d in enumerate(docs)],
        )
        raw = [0.0] * len(docs)
        for entry in res["scores"]:
            raw[int(entry["item_id"])] = float(entry["score"])
        self._log("score", config.RERANK_MODEL, len(docs), t0, note)
        if any(s < 0 or s > 1 for s in raw):  # logits -> probability
            return [1 / (1 + math.exp(-s)) for s in raw]
        return raw

    # -- extract: entities -----------------------------------------------------
    def entities(self, texts: list[str], labels: list[str], note: str = "") -> list[list[dict]]:
        t0 = time.perf_counter()
        out: list[list[dict]] = []
        for start in range(0, len(texts), 32):
            batch = [self._item(t) for t in texts[start : start + 32]]
            res = self.client.extract(config.NER_MODEL, batch, labels=labels)
            for r in res:
                out.append([dict(e) for e in (r.get("entities") or [])])
        self._log("extract", config.NER_MODEL, len(texts), t0, note)
        return out

    # -- extract: classification -------------------------------------------------
    def classify(self, texts: list[str], labels: list[str], note: str = "") -> list[list[tuple[str, float]]]:
        """Zero-shot labels with scores, best first, for each text."""
        t0 = time.perf_counter()
        out: list[list[tuple[str, float]]] = []
        for start in range(0, len(texts), 32):
            batch = [self._item(t) for t in texts[start : start + 32]]
            res = self.client.extract(config.CLASSIFY_MODEL, batch, labels=labels)
            for r in res:
                cls = sorted(
                    ((c["label"], float(c["score"])) for c in (r.get("classifications") or [])),
                    key=lambda x: -x[1],
                )
                out.append(cls)
        self._log("extract", config.CLASSIFY_MODEL, len(texts), t0, note)
        return out
