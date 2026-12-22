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


def _pdf_text(path: Path) -> str:
    import pdfplumber

    parts: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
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
