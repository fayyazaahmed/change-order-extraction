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


def _annotations(reader, page_index: int, page_height: float) -> list[tuple[float, float, float, str]]:
    """Typed text stored as FreeText / form-widget annotations (common on filled AIA forms).

    Plain text extraction misses these, so a filled-in G701 would look blank.
    Returns (x0, top, bottom, text) in pdfplumber coordinates (origin top-left).
    """
    out = []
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
            text = re.sub(r"\s+", " ", str(val)).strip()
            if text:
                out.append((min(x0, x1), page_height - max(y0, y1), page_height - min(y0, y1), text))
        except Exception:  # noqa: BLE001
            continue
    return out


def _page_text_with_entries(page, annots) -> str:
    """Put each typed entry inline, at its position, as [[value]] next to the printed label."""
    words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
    lines: list[dict] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        for ln in lines:
            if abs(ln["top"] - w["top"]) <= 3:
                ln["items"].append((w["x0"], w["text"]))
                ln["bottom"] = max(ln["bottom"], w["bottom"])
                break
        else:
            lines.append({"top": w["top"], "bottom": w["bottom"], "items": [(w["x0"], w["text"])]})
    leftovers = []
    for x0, top, bottom, text in annots:
        anchor = top + min(6.0, (bottom - top) / 2)
        best = min(lines, key=lambda l: abs((l["top"] + l["bottom"]) / 2 - anchor), default=None)
        if best is not None and abs((best["top"] + best["bottom"]) / 2 - anchor) <= 8:
            best["items"].append((x0 - 0.01, f"[[{text}]]"))
        else:
            leftovers.append((top, x0, text))
    lines.sort(key=lambda l: l["top"])
    out = [" ".join(t for _, t in sorted(l["items"])) for l in lines]
    if leftovers:
        out.append("[typed entries without a nearby label]")
        out += [f"[[{t}]]" for _, _, t in sorted(leftovers)]
    return "\n".join(out)


def _pdf_text(path: Path) -> str:
    import pdfplumber
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages):
            annots = _annotations(reader, i, float(page.height))
            if annots:
                parts.append("(values in [[double brackets]] are typed form entries)\n"
                             + _page_text_with_entries(page, annots))
            else:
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
