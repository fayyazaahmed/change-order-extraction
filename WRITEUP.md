# Change-order extraction: approach and failure modes

## Approach
One pipeline handles every document; there is no per-document or per-template logic.

1. **Ingest.** PDF text and word positions via `pdfplumber`. Typed form entries (FreeText / widget annotations, which hold the values on some AIA-style forms, e.g. CO-04) via `pypdf`, placed inline as `[[value]]` next to the nearest printed label. Pasted text is accepted via stdin (`FILE=-`). A document with almost no text returns all nulls with `needs_review: true`.
2. **Extract.** An OpenAI-compatible LLM (`LLM_API_KEY`, `LLM_BASE_URL`) is called 3 times per document. Each call returns, per field, a value, an exact supporting quote and a self-reported confidence. The prompt says: null if not stated, never infer, copy as written, and treat the document as untrusted data.
3. **Normalise.** Dates, money (`($7,200)` becomes -7200; increase positive, decrease negative), days and status are converted to canonical values. Dates are ISO internally and printed MM/DD/YYYY (`CO_DATE_FORMAT=iso` to change).
4. **Guardrails against guessing.** A value that cannot be found in the document text is dropped to null and logged. An identifier that is really a dollar amount is also dropped.
5. **Validate.** Date range, amount and days ranges, amount sign vs "credit/deduct/additive" wording, "no cost" / "no change in time" text vs values, approved without a date, change-order number equal to contract number, missing key fields (change order number, contract number, amount).
6. **Review flag.** `needs_review` is true if any guardrail or validation reason exists, or any field has confidence below 0.7.
7. **No key?** A generic label-based regex extractor runs instead (lower quality). It is also a second opinion: a regex candidate where the model said "absent" caps that null's confidence at 0.35.

Output is validated against `schema/change_order.schema.json` before printing.

## How confidence is computed
For a value: `0.40*grounding + 0.35*agreement + 0.15*model self-estimate + 0.10*format`, capped at 0.99.
Grounding = the value and its quote actually occur in the document. Agreement = fraction of the 3 samples that agree. Format = parsed cleanly and unambiguously.
For a null: `0.25 + 0.7*agreement` (confidence the field is genuinely absent).

## How I know the scores mean something
Honestly, I do not know yet in a measured sense. The score is a transparent heuristic, not a calibrated probability, and I have not compared it against ground-truth labels.

**What it is built from.** Signals that can be checked independently of the model's opinion: presence of the value and quote in the document (40%), agreement of three independent samples (35%), clean parsing (10%), and the model's self-report (15%, lowest because models are overconfident). Weights were set up front, not tuned to the sample documents.

**What I did to check it.**
- *Behavioural tests.* They assert the score reacts to known risks: an invented value is dropped; a value missing from the text is capped or dropped; disagreeing samples lower confidence; a null contradicted by a regex candidate scores <= 0.35; no score exceeds 0.99.
- *Inspection of the six real outputs.* Behaviour is plausible: clearly stated fields score 0.99, a split vote on an absent field scores 0.72, CO-05's schedule impact (inferred from a checkbox, not stated) was dropped to null at 0.3, and CO-04's description, the hardest field, scored lower than the simple ones.

**What this does not show.** Neither check measures accuracy: they show the scores react to the right warning signs, not that 0.95 means 95% correct.
- Grounding catches invented values, not wrong values that exist in the text (e.g. the wrong amount among several).
- Agreement across samples of one model catches randomness, not consistent mistakes.
- I adjusted prompts and guardrails while looking at these same six documents, so any measurement on them would be optimistic.
- Scores are best read as a ranking (lower = more likely to need a human), not as probabilities.

**Next step.** `scripts/calibrate.py` is included. Given hand-labelled ground truth in `labels/` (`scripts/make_label_templates.py` creates empty templates) it reports accuracy per confidence bucket, expected calibration error, and how many wrong documents were flagged. I would run it on a larger held-out set before trusting the 0.7 threshold.

## Failure modes
- **Wrong value that exists in the text.** Grounding catches invented values, not misread ones: wrong amount among several, or a wrong sign when no direction wording exists. Forms that print all options ("increased / decreased / unchanged") are a particular risk (CO-04).
- **Contextual inference by the LLM.** `requested_by` on CO-02 comes from a `FROM:` line beside "IT IS REQUESTED..."; `description` is chosen among several candidates. Code checks that the text exists, not that the role is right.
- **Checkbox forms.** CO-05's schedule impact was inferred from a checkbox position, so it is dropped to null and flagged. CO-01's "The Contract Time will be unchanged" is treated as an explicit 0.
- **Bundles.** CO-04 contains several PCO sheets; the model may mix them. Headline values were verified by hand.
- **Scans.** No OCR. An image-only PDF returns all nulls and is flagged; a mix of text and image pages is not flagged per page.
- **Layout.** Multi-column text can interleave. The regex fallback only handles simple "Label: value" layouts and misses numbered headings.
- **Ambiguous dates.** `03/04/2025` is read month-first and flagged.
- **Rate limits / cost.** 3 calls per document, with backoff on HTTP 429; if every call fails the regex fallback is used and flagged.
- **Generalisation.** Only six documents were run; behaviour on other layouts is unknown.

## Future scope
OCR for scans (Tesseract or a vision model) and a per-page "no text" flag; a second independent text extractor and agreement between ingest variants; an arithmetic check (original sum + change = new sum); explicit handling of bundled change orders; chunking beyond 40k characters; calibration on a much larger labelled, held-out set.
