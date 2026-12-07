"""Settings for Pahunch. Override with environment variables."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "pahunch" / "data"
SAMPLES_DIR = ROOT / "samples"
RUN_DIR = Path(os.getenv("PAHUNCH_RUN_DIR", ROOT / "runs"))
RUN_DIR.mkdir(parents=True, exist_ok=True)

TODAY = os.getenv("PAHUNCH_TODAY", "2026-12-07")  # demo "today", so the demo is repeatable

# --- Superlinked SIE models (multilingual: Hindi, Hinglish, English) ---------
EMBED_MODEL = os.getenv("PAHUNCH_EMBED_MODEL", "BAAI/bge-m3")
RERANK_MODEL = os.getenv("PAHUNCH_RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
NER_MODEL = os.getenv("PAHUNCH_NER_MODEL", "urchade/gliner_multi-v2.1")
CLASSIFY_MODEL = os.getenv("PAHUNCH_CLASSIFY_MODEL", "knowledgator/gliclass-multilang-mini")

# What kind of message / document is this? (SIE classify)
INTENT_LABELS = [
    "delivery challan or dispatch note",
    "purchase order",
    "transporter or driver status update",
    "customer asking when the order will arrive",
    "complaint about shortage or damage",
    "payment or invoice question",
    "unrelated message",
]

# Entities pulled out of free text (SIE extract with GLiNER)
ENTITY_LABELS = [
    "company or customer name",
    "person name",
    "steel product",
    "quantity with unit",
    "city",
    "date or time",
    "vehicle number",
    "purchase order number",
]

# Outgoing-message guard (SIE classify). Anything other than the first label is held.
GUARD_LABELS = [
    "polite order status update",
    "promises a discount, refund, waiver or payment",
    "rude, threatening or blaming message",
]
GUARD_THRESHOLD = float(os.getenv("PAHUNCH_GUARD_THRESHOLD", "0.6"))

# Matching thresholds on reranker confidence (0..1)
MATCH_MIN = float(os.getenv("PAHUNCH_MATCH_MIN", "0.45"))
AMBIGUOUS_MARGIN = float(os.getenv("PAHUNCH_AMBIGUOUS_MARGIN", "0.10"))
NO_MATCH_MAX = float(os.getenv("PAHUNCH_NO_MATCH_MAX", "0.20"))

# Credit rules
OVERDUE_DAYS_HOLD = 45

# --- LLM: reading photos and drafting replies ----------------------------------
GEMINI_MODELS = [m for m in [os.getenv("GEMINI_MODEL")] if m] + [
    "gemini-3.5-flash-lite",  # gemini-2.5-flash is closed to new API keys
    "gemini-2.5-flash",
    "gemini-flash-latest",
    "gemini-3.5-flash",
]
