"""Turn any incoming item (text, photo, PDF, CSV/Excel, voice) into text rows.

Photos and voice notes are read by Gemini (multimodal). PDFs with a text layer
are read locally; scanned PDFs fall back to Gemini.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import config

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_HINGLISH = re.compile(
    r"\b(hai|hain|kab|kya|mera|meri|aayega|aaya|gaya|gayi|bhai|bhaiya|ji|wala|kal|aaj|maal|gaadi|nahi|kaam|ka|ki|ke|pe|tak|hua)\b",
    re.I,
)


@dataclass
class Perceived:
    fmt: str
    text: str
    rows: list[dict] = field(default_factory=list)  # for spreadsheets
    language: str = "en"
    reader: str = ""  # which component read it


def detect_language(text: str) -> str:
    if _DEVANAGARI.search(text or ""):
        return "hi"
    if len(_HINGLISH.findall(text or "")) >= 2:
        return "hi-Latn"
    return "en"


def _gemini_read(path: Path, mime: str, prompt: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client()
    last = None
    for model in config.GEMINI_MODELS:
        try:
            resp = client.models.generate_content(
                model=model,
                contents=[types.Part.from_bytes(data=path.read_bytes(), mime_type=mime), prompt],
            )
            return (resp.text or "").strip()
        except Exception as exc:  # noqa: BLE001 - try the next model name
            last = exc
    raise RuntimeError(f"Gemini could not read {path.name}: {last}")


OCR_PROMPT = (
    "Transcribe every piece of text in this document photo exactly as written, including handwritten notes. "
    "Write one line per printed line; for table rows put the cells on one line separated by ' | '. "
    "Do not summarise, translate or add anything."
)


def perceive(fmt: str, text: str = "", file: str | Path | None = None) -> Perceived:
    fmt = (fmt or "text").lower()
    path = Path(file) if file else None
    caption = (text or "").strip()

    if fmt == "text" or path is None:
        return Perceived("text", caption, language=detect_language(caption), reader="as typed")

    suffix = path.suffix.lower()
    if fmt == "image" or suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        mime = "image/png" if suffix == ".png" else ("image/webp" if suffix == ".webp" else "image/jpeg")
        body = _gemini_read(path, mime, OCR_PROMPT)
        full = (caption + "\n" + body).strip()
        return Perceived("image", full, language=detect_language(caption or body), reader="Gemini vision (OCR)")

    if fmt == "pdf" or suffix == ".pdf":
        from pypdf import PdfReader

        body = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages).strip()
        reader = "PDF text layer"
        if len(body) < 20:  # scanned PDF
            body = _gemini_read(path, "application/pdf", OCR_PROMPT)
            reader = "Gemini (scanned PDF)"
        return Perceived("pdf", (caption + "\n" + body).strip(), language=detect_language(caption or body), reader=reader)

    if fmt in {"csv", "excel"} or suffix in {".csv", ".xlsx", ".xls"}:
        df = pd.read_csv(path) if suffix == ".csv" else pd.read_excel(path)
        df = df.fillna("")
        rows = df.astype(str).to_dict(orient="records")
        body = "\n".join(" | ".join(f"{k}: {v}" for k, v in r.items()) for r in rows)
        return Perceived("csv", body, rows=rows, language="en", reader="spreadsheet parser")

    if fmt in {"audio", "voice"} or suffix in {".ogg", ".opus", ".mp3", ".wav", ".m4a", ".aac"}:
        mime = {".mp3": "audio/mp3", ".wav": "audio/wav", ".aac": "audio/aac", ".m4a": "audio/aac"}.get(suffix, "audio/ogg")
        body = _gemini_read(path, mime, "Transcribe this voice note exactly, in the language spoken. No translation.")
        return Perceived("voice", body, language=detect_language(body), reader="Gemini (transcription)")

    raise ValueError(f"Unsupported input: {fmt} {path}")
