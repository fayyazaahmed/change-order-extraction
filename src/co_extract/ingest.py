"""Turn a PDF / text file / stdin into clean text."""
from __future__ import annotations

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

MIN_CHARS = 40


@dataclass
class Ingested:
    text: str
    warnings: list[str] = field(default_factory=list)


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.replace("\x00", ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _annotation_lines(reader, page_index: int) -> list[str]:
    """Typed text stored as FreeText / form-widget annotations (common on filled AIA forms).

    Plain text extraction misses these, so a filled-in G701 would look blank.
    Returned top-to-bottom, left-to-right.
    """
    items = []
    try:
        annots = reader.pages[page_index].get("/Annots") or []
    except Exception:  # noqa: BLE001
        return []
    for a in annots:
        try:
            a = a.get_object()
            val = a.get("/Contents") or a.get("/V")
            if not val or str(a.get("/Subtype")) not in ("/FreeText", "/Widget", "/Text"):
                continue
            x0, y0, x1, y1 = [float(v) for v in a.get("/Rect")]
            items.append((-max(y0, y1), min(x0, x1), str(val).replace("\r", " ").strip()))
        except Exception:  # noqa: BLE001
            continue
    return [t for _, _, t in sorted(items) if t]


def _pdf_text(path: Path) -> str:
    import pdfplumber
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages):
            block = page.extract_text() or ""
            notes = _annotation_lines(reader, i)
            if notes:
                block += "\n[typed/annotation text on this page, top to bottom]\n" + "\n".join(notes)
            parts.append(block)
    return "\n\n".join(parts)


def load_text(source: str) -> Ingested:
    """`source` is a file path, or '-' for stdin (pasted text)."""
    warnings: list[str] = []
    if source == "-":
        text = sys.stdin.read()
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(source)
        if path.suffix.lower() == ".pdf":
            text = _pdf_text(path)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
    text = _clean(text)
    if len(text) < MIN_CHARS:
        warnings.append(
            "no_text: document has (almost) no extractable text; it may be a scan. "
            "OCR is not implemented."
        )
    return Ingested(text=text, warnings=warnings)
