# **Change Order Extraction**

A pipeline that turns a messy construction change order — a PDF or pasted text — into one validated JSON object. It extracts the project name, contract and change order numbers, date, requester, description, amount (increases positive, decreases negative), schedule impact in days, and approval status, each with a confidence score, plus a top-level `needs_review` flag. Missing fields come back as `null` rather than a guess, low-confidence or inconsistent results are flagged for a human instead of being silently trusted, and the same extractor runs from the command line or from a simple web page where the LLM settings can be typed in directly.

## Requirements

- Python 3.10+ (tested on 3.11.1)
- Core (`requirements.txt`): openai>=1.30, jsonschema>=4.20, pdfplumber>=0.11, python-dateutil>=2.9, python-dotenv>=1.0, pypdf>=4.0
- Tests (`requirements-dev.txt`): pytest>=8.0, reportlab>=4.0
- Web page (`backend/requirements.txt`): fastapi>=0.116, uvicorn[standard]>=0.35, python-multipart>=0.0.20
- pip
- Git
- `make` (optional — only for the shortcut commands; Windows instructions are given below)
- An OpenAI-compatible LLM API key (optional — without one, the tool falls back to a regex extractor and says so)

## Setup

Clone the repository:

```bash
git clone https://github.com/fayyazaahmed/change-order-extraction.git
cd change-order-extraction
```

Create and activate a virtual environment.

**Windows**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the dependencies:

```bash
python -m pip install -r requirements-dev.txt -r backend/requirements.txt
```

Configure the LLM (optional). Copy `.env.example` to `.env` and fill in your values:

```text
LLM_API_KEY=<your key>
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

Any OpenAI-compatible endpoint works, so these can point at OpenAI, Azure OpenAI, Gemini, Groq, or a self-hosted model. Claude models can be used through Anthropic's OpenAI-compatible endpoint (`https://api.anthropic.com/v1/`); this has not been tested here. If the LLM calls fail, the tool falls back to the regex extractor and flags the result. `.env` is git-ignored — never commit a real key. The web page does not read `.env`; type the three values into the page instead. They are used for that one request only and are never stored.

## Running the Application

**Command line**

```bash
make extract FILE=samples/CO-01.pdf     # JSON on stdout, diagnostics on stderr
cat pasted.txt | make extract FILE=-    # pasted text via stdin
make samples                            # run every file in samples/ -> outputs/*.json
make demo                               # offline regex baseline on the synthetic docs
make test                               # 39 tests, no API key needed (LLM is mocked)
make calibrate                          # confidence calibration against labels/
make check-secrets                      # scan the tree and git history for sk- style keys
```

Useful flags: `--runs N` (LLM samples per document, default 3 — agreement across samples feeds the confidence score), `--explain` (adds `review_reasons` to the JSON), and `--no-llm` (regex-only baseline, no API calls).

On Windows without `make`, run the module directly from the project root. Note that `$env:PYTHONPATH` must be set again in each new terminal:

```powershell
$env:PYTHONPATH = "src"
python -m co_extract samples\CO-01.pdf
python scripts\run_samples.py          # replaces make samples
python -m pytest -q                    # replaces make test
```

**Web page**

From the project root:

```bash
uvicorn backend.app.main:app --reload
```

Then open http://127.0.0.1:8000, upload a PDF or `.txt` file, optionally enter `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL`, and click **Extract**. The result is the same JSON the CLI prints, including `needs_review` and the reasons behind it. Interactive API docs are at http://127.0.0.1:8000/docs.

## Project Structure

```text
change-order-extraction/
├── src/co_extract/          # core extractor library (used by both CLI and web)
│   ├── ingest.py            # PDF/text reading, incl. form-field annotations
│   ├── extract.py           # orchestration and the LLM prompt
│   ├── llm.py               # OpenAI-compatible client
│   ├── heuristic.py         # regex extractor (fallback + cross-check)
│   ├── normalize.py         # dates, money, days, status
│   ├── confidence.py        # confidence scoring
│   ├── validate.py          # range and cross-field validation rules
│   └── cli.py               # command-line entry point
├── backend/
│   ├── app/main.py          # FastAPI app: POST /api/extract, serves the frontend
│   └── requirements.txt
├── frontend/
│   ├── index.html           # upload form + LLM settings fields
│   ├── style.css
│   └── app.js
├── schema/
│   └── change_order.schema.json
├── samples/                 # the 6 provided sample PDFs
├── samples_demo/            # synthetic demo documents
├── outputs/                 # extracted JSON for the 6 samples
├── outputs_demo/            # extracted JSON for the demo documents
├── labels/                  # place hand labels here for calibration (see scripts/calibrate.py)
├── labels_demo/
├── scripts/                 # run_samples, calibrate, debug and label helpers
├── tests/
├── Makefile
├── requirements.txt
├── requirements-dev.txt
├── .env.example
└── README.md
```

## Architecture

```text
PDF / pasted text            Web upload
        │                         │
        ▼                         ▼
   CLI (make extract)      FastAPI (backend/)
        │                         │
        └───────────┬─────────────┘
                    ▼
        Ingest (src/co_extract/ingest.py)
        text layer + form-field annotations
                    │
                    ▼
        Extract (extract.py)
        LLM samples  +  regex cross-check
                    │
                    ▼
        Normalize (normalize.py)
        dates, signed amounts, days, status
                    │
                    ▼
        Validate + confidence (validate.py, confidence.py)
        schema, ranges, cross-field rules
                    │
                    ▼
        JSON: {field: {value, confidence}}, needs_review
```

The core library in `src/co_extract/` is deliberately independent of how it is invoked: the CLI and the FastAPI backend are both thin entry points over the same `extract_text` function, so both share the same extraction logic. Ingestion reads more than the page text layer — filled-in values on these forms often live in PDF form-field annotations that a plain text extractor silently drops, so those are read and merged in. Extraction runs the LLM several times and cross-checks it against an independent regex extractor; confidence comes from evidence found in the document, agreement between samples, clean parsing and the model's self-estimate. Failed checks (including contract-sum arithmetic), disagreement on amount or schedule days, low confidence, or a missing core field set `needs_review`. Every output is validated against `schema/change_order.schema.json` before the CLI prints it. Numbers and dates are normalized by code, not by the model, and a field the document does not state stays `null` — the system would rather ask for review than present a confident guess.

## Future Scope

The current implementation is intentionally small: one document in, one JSON object out. With more time, the highest-value improvements would be:

- **Scanned-document OCR with Azure Document Intelligence.** Today ingestion relies on the PDF text layer, so a true scan with no text layer returns `needs_review` instead of values. Azure Document Intelligence, an Azure AI service in Microsoft Foundry (or a similar layout-aware OCR service), would read scanned and photographed change orders, return tables and key-value pairs with coordinates, and let evidence be pinned to a location on the page — which also makes human review faster, since the reviewer can be shown exactly where each value came from.
- **A labelled evaluation set and continuous calibration.** Confidence is currently scored from agreement, evidence, parsing and the model's self-estimate, and `scripts/calibrate.py` can measure it against hand labels. A larger, maintained label set — including adversarial cases like bundled PCO sheets, council agenda bills, and blank forms with typed annotations — would turn that into a measured reliability number (for example a Brier score per field) that is tracked on every change, so a prompt or model change cannot silently make the scores meaningless.
- **Human-in-the-loop review workflow.** `needs_review` is currently just a flag in the JSON. A review queue where a person sees the document beside the extracted fields, corrects values, and approves the result would close the loop — and every correction becomes a new label for calibration and, eventually, fine-tuning or prompt improvement.
- **Batch and integration ingestion.** Real change orders arrive by email, shared drive, and project-management systems, not one upload at a time. Connectors for mailboxes and document stores, duplicate detection, and matching an extracted change order to its project and contract records would move this from a tool to part of a workflow.
- **Enterprise deployment on Azure.** Containerize the FastAPI backend and deploy it as a managed service: Azure Container Apps or Azure Web Apps for a simple hosted version, or AKS with `kubectl` and Argo CD for GitOps-style delivery at scale. Azure API Management in front would provide authentication, rate limiting, quotas, and a published API contract; Azure Application Gateway would handle TLS termination and routing; Microsoft Entra ID would provide SSO and role-based access; and Azure Key Vault would hold LLM keys server-side so end users never handle them. With multi-tenancy, per-customer configuration, audit logging, and usage metering on top, this becomes an enterprise-grade SaaS product rather than a single-team utility.
- **Multiple change orders in one file.** The pipeline returns one result per file. Splitting a file that holds several change orders, and choosing the main form over its attachments, is not yet handled.
- **Observability and cost control.** Structured logging and tracing per extraction (which model, how many samples, token cost, latency, review outcome), dashboards for accuracy and review rate by document type, and model routing — a cheap model first, escalating to a stronger one only when confidence is low — would keep quality and spend visible as volume grows.
