from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .extract import extract_text
from .ingest import load_text

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "change_order.schema.json"


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    p = argparse.ArgumentParser(prog="co_extract", description="Change-order -> validated JSON")
    p.add_argument("file", help="PDF or text file; '-' reads pasted text from stdin")
    p.add_argument("--runs", type=int, default=int(os.environ.get("CO_RUNS", "3")),
                   help="LLM samples per document (agreement feeds confidence)")
    p.add_argument("--threshold", type=float, default=float(os.environ.get("CO_REVIEW_THRESHOLD", "0.7")))
    p.add_argument("--no-llm", action="store_true", help="regex-only baseline, no API calls")
    p.add_argument("--explain", action="store_true", help="add review_reasons to the JSON")
    args = p.parse_args(argv)

    try:
        doc = load_text(args.file)
    except FileNotFoundError:
        print(f"error: file not found: {args.file}", file=sys.stderr)
        return 2

    client = None
    if not args.no_llm:
        if os.environ.get("LLM_API_KEY"):
            from .llm import OpenAICompatClient
            client = OpenAICompatClient()
        else:
            print("[warn] LLM_API_KEY not set -> using regex-only fallback (lower quality)", file=sys.stderr)

    result = extract_text(doc.text, client=client, runs=args.runs, threshold=args.threshold,
                          ingest_warnings=doc.warnings)
    obj = result.to_json_obj(explain=args.explain)

    import jsonschema
    jsonschema.Draft202012Validator(load_schema()).validate(obj)  # a failure here is a bug, not bad input

    for r in result.reasons:
        print(f"[review] {r}", file=sys.stderr)
    print(json.dumps(obj, indent=2, ensure_ascii=False))
    return 0
