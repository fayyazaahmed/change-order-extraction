"""Small web front end for the change-order extractor.

Run from the repo root:
    pip install -r requirements.txt -r backend/requirements.txt
    uvicorn backend.app.main:app --reload
Then open http://127.0.0.1:8000

The LLM settings typed into the page are used for that one request
only. They are never stored, logged, or written to disk.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from co_extract.extract import extract_text  # noqa: E402
from co_extract.ingest import load_text  # noqa: E402

app = FastAPI(title="Change Order Extraction", version="1.0.0")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/extract")
async def extract(
    document: UploadFile = File(...),
    llm_api_key: str = Form(""),
    llm_base_url: str = Form(""),
    llm_model: str = Form(""),
) -> dict:
    suffix = Path(document.filename or "document.txt").suffix or ".txt"
    if suffix.lower() not in {".pdf", ".txt"}:
        raise HTTPException(400, "Please upload a PDF or .txt file.")

    data = await document.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")

    # Windows cannot reopen a temp file that is still open, so write it,
    # close it, read it back, then delete it ourselves.
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    try:
        tmp.write(data)
        tmp.close()
        doc = load_text(tmp.name)
    finally:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)

    try:
        client = None
        if llm_api_key.strip():
            from co_extract.llm import OpenAICompatClient

            client = OpenAICompatClient(
                api_key=llm_api_key.strip(),
                base_url=llm_base_url.strip() or None,
                model=llm_model.strip() or None,
            )

        result = extract_text(
            doc.text,
            client=client,
            runs=3 if client else 1,
            ingest_warnings=doc.warnings,
        )
    except Exception as exc:  # return JSON the page can show, not a bare 500
        raise HTTPException(500, f"Extraction failed: {exc}") from exc
    return result.to_json_obj(explain=True)


FRONTEND_DIR = REPO_ROOT / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
