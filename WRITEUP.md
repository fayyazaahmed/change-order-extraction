# Write-up

## Approach
1. **Ingest**: pdfplumber text for PDFs, raw text otherwise. Near-empty text (scans) -> all null + needs_review (no OCR).
2. **Extract**: the LLM is asked 3 times (1 at temperature 0, 2 at 0.4) for value + exact supporting quote + self-confidence per field, with "null if not stated, never infer". The document is wrapped as untrusted data.
3. **Normalise**: dates -> ISO (month-first assumed for 03/04/2025, flagged as ambiguous), money incl. `($7,200)` -> -7200, days, status enum. Unparseable model output becomes null + review, never a guess.
4. **Vote**: normalised values are voted across samples.
5. **Confidence** (see `confidence.py`): 0.40 grounding + 0.35 agreement + 0.15 model self-report + 0.10 format. Grounding = the value and the quote really occur in the source text (an amount the model computed itself is not in the text, so it is capped at 0.5). Null fields get high confidence only if samples agree AND an independent regex extractor sees no labelled candidate.
6. **Hard guardrail**: any non-null value that cannot be found in the document text (amount, date, ID, status, quote...) is dropped to null with an `ungrounded_value_dropped` review reason. The prompt asks the model not to guess; this enforces it in code. Limit: it cannot catch a wrong value that *does* appear in the text (e.g. the wrong one of several amounts).
7. **Validate**: date range, amount/day ranges, sign vs. deduct/credit wording, "no cost"/"no change in time" vs. values, approved-without-date, CO number == contract number, missing key fields (CO number, contract number, amount).
8. `needs_review` = any validation issue OR any field below 0.7 (value or suspected-absent).

## How I know confidence means something
The weights are a design choice, not fitted. `scripts/calibrate.py` compares outputs to hand labels and prints accuracy per confidence bucket, ECE, and how many documents with a wrong field were flagged. 
**Results on the 6 samples: <paste `make calibrate` output here>.** n=6 documents (54 fields) is small; I treat it as a sanity check (is the top bucket more accurate than the bottom one?), not proof, and would grow the labelled set before trusting thresholds.

## Failure modes
- Scanned PDFs: no OCR, flagged only.
- Date order (DD/MM vs MM/DD) is guessed month-first when ambiguous; flagged.
- Multiple amounts (line items, revised vs. original contract sum): the model may pick the wrong one; grounding passes because both are in the text. Sign/range checks only partly catch it.
- Description: matched by token overlap, so a partly wrong paraphrase can score well.
- Agreement across samples of the same model captures randomness, not systematic error.
- Status words in boilerplate ("when approved...") can mislead both the model and the regex hint.
- Cost/latency: 3 LLM calls per document (`--runs 1` trades confidence quality for cost).
- Documents longer than 40k characters are truncated (flagged).

## Future scope (deliberately out of the 4-5 hour budget)
- **OCR**: render image-only pages and OCR them (Tesseract), or send page images to a vision-capable model. Today a scan with no text layer returns all-null + `needs_review`; a PDF mixing text and image-only pages is not flagged per page.
- **Ingest redundancy**: a second, independent text extractor (e.g. poppler/pypdf layout) and agreement between ingest variants as a confidence signal; catches column misordering.
- **Arithmetic cross-check**: original contract sum + net change = new contract sum, when all three appear.
- **Multi-change-order bundles** (like CO-04, which also holds four PCO sheets): detect and extract the controlling change order explicitly.
- **Larger input limit / chunking** than 40k characters.
- **Calibration at scale**: fit/verify confidence weights on far more than 6 labelled documents.
