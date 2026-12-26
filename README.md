# Change-order extraction pipeline

Messy change order (PDF or pasted text) -> validated JSON, one object per document.

## Run locally

```bash
git clone https://github.com/fayyazaahmed/change-order-extraction.git && cd change-order-extraction
make install                      # creates .venv, installs deps (Python 3.10+)
cp .env.example .env              # then edit .env (git-ignored)
#   LLM_API_KEY=<your key>   LLM_BASE_URL=<any OpenAI-compatible URL>   LLM_MODEL=<model>

make extract FILE=samples/CO-01.pdf        # JSON on stdout, diagnostics on stderr
cat pasted.txt | make extract FILE=-       # pasted text via stdin
make samples                               # runs every file in samples/ -> outputs/*.json
make test                                  # no API key needed (LLM is mocked)
make demo                                  # offline regex baseline on synthetic docs
make check-secrets                         # scans tree + git history for keys
```
No `make` (e.g. Windows)? `python scripts/run_samples.py` replaces `make samples`. Use WSL, or: `set PYTHONPATH=src` then `python -m co_extract <file>`.
Without `LLM_API_KEY` the tool falls back to the regex extractor and says so on stderr.
Flags: `--runs N` (LLM samples, default 3), `--explain` (adds `review_reasons`), `--no-llm`.

## Output
Schema: `schema/change_order.schema.json` (JSON Schema 2020-12). Every output is validated
against it before printing. Fields: project_name, contract_number, change_order_number, date
(MM/DD/YYYY by default; `CO_DATE_FORMAT=iso` for YYYY-MM-DD), requested_by, description, amount (increase +, decrease -), schedule_impact_days,
approval_status (approved|pending|rejected), each `{"value", "confidence"}`, plus `needs_review`.

## Layout
`src/co_extract/`: ingest (PDF/text) | extract (orchestration, prompt) | normalize (dates, money,
days, status) | confidence | validate (range + cross-field rules) | heuristic (regex hints/baseline)
| llm (OpenAI-compatible client). `scripts/calibrate.py` measures calibration against labels.

## Notes on the 6 provided samples
- `samples/CO-04.pdf` is a blank AIA G701 whose values are typed *annotations*; ingestion reads those. It also bundles 4 PCO sheets besides the main change order (a known failure mode).
- `CO-03.pdf` is an OCR'd scan (noisy text layer), `CO-05.pdf` is a council agenda bill, not a form.

## Regenerate outputs and calibrate
Run `make samples` and commit `outputs/`. For calibration, write
`labels/<same-stem>.json` (true value per field, null if absent) and run `make calibrate`.
