# Trade Document Intelligence

Upload a trade document — an invoice, an e-way bill, a goods receipt note, a
weighbridge slip — and get back its fields, typed and checked, sitting next
to the original scan so a reviewer can confirm or fix them in seconds. Built
for Indian agri-trade paperwork, including the handwritten kind.

> **Status:** active development. Core extraction, review UI and
> cross-document checks are built and tested; see
> [`docs/SESSION_HANDOFF.md`](docs/SESSION_HANDOFF.md) for exactly what's
> done and what's next.

---

## Table of contents

- [Why this exists](#why-this-exists)
- [What it does for the business](#what-it-does-for-the-business)
- [What it does, technically](#what-it-does-technically)
- [A tour of the review screen](#a-tour-of-the-review-screen)
- [How a document flows through the system](#how-a-document-flows-through-the-system)
- [Why two different AI engines](#why-two-different-ai-engines)
- [The data flywheel](#the-data-flywheel)
- [Document types and their fields](#document-types-and-their-fields)
- [Cross-document validation](#cross-document-validation)
- [Tech stack](#tech-stack)
- [Project layout](#project-layout)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Testing](#testing)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)

---

## Why this exists

A single trade shipment — say, a farmer cooperative selling guar split to a
buyer — produces a paper trail: a tax invoice, a GST e-way bill, a goods
receipt note (GRN) filled in by hand at the warehouse gate, and sometimes a
weighbridge slip. Someone has to read all four, type the numbers into a
system, and check that they agree with each other (same invoice number on
the invoice and the e-way bill, same vehicle on the e-way bill and the GRN,
quantities that match within a sane tolerance).

Doing that by hand is slow, and it's exactly the kind of work where a tired
person on document #40 of the day miscopies a digit. This project automates
the reading and the cross-checking, while keeping a human in the loop for
anything the system isn't confident about — it never silently guesses.

## What it does for the business

- **Turns a stack of PDFs and photos into structured data in minutes, not
  hours.** A clerk who used to retype nine fields per invoice now reviews a
  pre-filled form and fixes what's actually wrong.
- **Reads handwriting, not just print.** Indian GRNs and weighbridge slips
  are usually filled in by hand at the gate. The system recognizes when a
  document is likely handwritten or poorly scanned and routes it to a
  vision model that reads the image directly, instead of feeding a
  garbled transcript to a language model and hoping for the best.
- **Catches mismatches automatically.** If the invoice number on the e-way
  bill doesn't match the invoice, or the GRN's received quantity is
  suspiciously different from what was invoiced, the system flags it —
  before it becomes a finance or compliance problem.
- **Never invents a number.** Every extracted value is checked against the
  text actually printed on the document. If the system can't find
  something, it says so rather than guessing, so reviewers know exactly
  what to check by eye.
- **Shows its work.** Every field comes with a confidence score and, where
  possible, the exact snippet of the original scan it was read from, so a
  reviewer doesn't have to hunt through the document to double-check a
  number — it's highlighted for them.
- **Learns the business's own vocabulary.** When a reviewer corrects a
  supplier name, a GSTIN, or a misread item ("main" → "Maize"), that
  correction is remembered and offered as a suggestion the next time
  something similar comes up — the system gets better at *this* company's
  paperwork the more it's used.
- **Keeps a paper trail for the future.** Every document, every extracted
  value, and every human correction is kept together. That's the raw
  material for training the business's own, purpose-built model down the
  road, instead of paying per-document for a general-purpose API forever.
- **Runs on your infrastructure, with your choice of AI provider.** The
  language model reading the documents is swappable — a hosted
  open-weight model today, a self-hosted one tomorrow — so there's no
  hard lock-in to a single AI vendor.

## What it does, technically

- **Smart OCR routing.** Digitally generated PDFs are read directly from
  their embedded text layer (perfect accuracy, no OCR needed). Scans and
  photos go through PaddleOCR with layout reconstruction, so a two-column
  invoice doesn't come out with its columns interleaved.
- **Confidence at three levels.** Character-level (from the OCR engine),
  field-level (how clearly *this specific value* was recognized, located
  precisely within the page text), and document-level (the overall
  page average plus the share of text that came from low-confidence
  lines — the signal that catches handwriting hiding under a crisp
  printed letterhead).
- **A router, not a single pipeline.** Each document is sent down one of
  two paths based on measured OCR quality and document type:
  - **OCR-text path:** an open-weight language model (gpt-oss via Groq by
    default) reads the recognized text and returns structured fields,
    grounded against deterministic, label-anchored rules.
  - **Vision path:** for low-confidence OCR, heavily handwritten
    documents, or document types that are normally filled in by hand
    (GRNs), the original image is sent straight to Gemini, which reads it
    the way a person would.
- **Full-document extraction, not just a fixed field list.** Beyond the
  handful of "key fields" used for cross-checks, the system extracts
  *every* label and value printed on the document, preserving its own
  section headings and wording, plus every row of its items table (name,
  HSN/SAC code, quantity, unit, rate, amount).
- **An HSN-aware item dropdown.** Line-item names are matched against the
  official GST HSN/SAC directory (22,000+ codes) plus a curated list of
  major agri commodities with their Indian trade names, so a misread
  "main" resolves to "Maize, HSN 1005" — and picking it fills in the HSN
  code automatically.
- **Nothing is ever locked.** Every extracted value, on every document, is
  editable regardless of its confidence score — the confidence score
  decides what gets *flagged* for review, not what can be *changed*.

## A tour of the review screen

When a document finishes processing, the reviewer sees, side by side:

- **The original scan or PDF**, pinned in view as they scroll through the
  extracted data next to it.
- **Key fields** — the handful of values that cross-document validation
  relies on (invoice number, GSTIN, quantities, and so on) — each editable,
  each showing its confidence and, where it exists, the exact text OCR
  read for it.
- **"Everything on this document"** — every other printed label and value,
  grouped under the document's own headings, in its own order.
- **Items** — every row of the goods table, with an autocomplete on the
  item description that suggests known items (backed by the GST HSN
  directory, the business's own confirmed items, and common commodity
  names) and fills in the HSN code when one is chosen.
- **Cross-document validation results** — which checks passed, which
  failed, and by how much.

Any uploaded document type can be opened for review by clicking its card; a
card shows a spinner and locks while its document is uploading and being
read, so nobody clicks it twice.

## How a document flows through the system

```
 Upload (POST /documents/upload)
     │  saved to disk, database row created with status "processing",
     │  response returns immediately — OCR and extraction happen in the
     │  background so the UI never blocks on a slow scan
     ▼
 OCR  (backend/ocr.py)
     │  digital PDF  → read its embedded text layer directly (confidence 1.0)
     │  scan / photo → PaddleOCR, with layout reconstructed from the
     │                 recognized boxes, and per-character confidence
     ▼
 Router (backend/main.py: route_extraction)
     │  picks the vision path when: the document type is normally
     │  handwritten (GRN), OR page OCR confidence is low, OR a large
     │  share of the text came from low-confidence lines
     ▼
 Extraction
     │  OCR-text path → extraction/extractor.py: an LLM reads the text,
     │                  every value grounded against deterministic rules
     │                  and checked against what's actually on the page
     │  vision path   → extraction/gemini.py: Gemini reads the image
     ▼
 Field-level OCR confidence (backend/ocr_confidence.py)
     │  locates each extracted value inside the raw OCR text and reports
     │  its recognition confidence, so the UI can highlight doubtful
     │  characters right on the value
     ▼
 Storage (SQLite via SQLAlchemy)
     │  document, key fields, printed fields, line items, OCR text and
     │  per-character confidences, all kept together
     ▼
 Review UI (React)
        reviewer confirms or corrects; corrections feed cross-document
        validation and become future suggestions
```

## Why two different AI engines

A single approach doesn't handle both a crisp, computer-generated tax
invoice and a warehouse clerk's handwritten GRN well:

- **Printed and digital documents** are read cheaply and quickly by an
  open-weight language model reading OCR text (Groq's `gpt-oss`, with a
  smaller fallback model and Gemini as a last resort). Measured on real
  documents, this gets every field right at a fraction of the cost and
  latency of a vision model.
- **Handwritten and low-confidence documents** go straight to Gemini as an
  image. Extracting from garbled OCR text would faithfully reproduce the
  OCR engine's own misreadings — a real handwritten GRN measured 98% page
  confidence yet had merged "31180 kg @ 27.15/kg" into a single unreadable
  number. Reading the image directly sidesteps that entirely.

Both paths, and the fallback chain within each, are driven by environment
variables — the language model is not hard-wired to one vendor, and a
self-hosted OpenAI-compatible endpoint (Ollama, vLLM) is a drop-in
replacement for the Groq call.

## The data flywheel

Every document, every value the system extracted (with its confidence and,
for OCR-text documents, exactly where in the page text it came from), and
every correction a reviewer makes are kept together in the database. That
combination — original document + machine reading + human-verified ground
truth — is exactly the training data needed to build a smaller, cheaper,
purpose-built extraction model for this business's own documents later,
rather than depending indefinitely on a general-purpose third-party API.

## Document types and their fields

| Document type | Key fields |
|---|---|
| **Invoice** | invoice number, invoice date, PO number, supplier name, supplier GSTIN, buyer name, item, quantity, invoice amount |
| **E-way bill** | e-way bill number, invoice number, vehicle number, supplier, supplier GSTIN, recipient, goods description |
| **GRN** (goods receipt note) | GRN number, PO number, item, received quantity, received weight, vehicle number |
| **Weighbridge receipt** | slip number, vehicle number, material, gross weight, tare weight, net weight, weighment date |

Every document type also gets **every other printed field** (not just the
ones above) and **every line-item row**, described in
[What it does, technically](#what-it-does-technically).

## Cross-document validation

Once a transaction has more than one document uploaded, the system checks
them against each other:

1. **Invoice ↔ E-way bill** — invoice number matches.
2. **E-way bill ↔ GRN** — vehicle number matches.
3. **Invoice ↔ GRN** — quantity matches, within a configurable tolerance
   (default 2%, to allow for normal handling/measurement noise).
4. **Weighbridge receipt ↔ GRN / Invoice** — weight matches, same
   tolerance.

Each result is `MATCH`, `MISMATCH`, or `NOT_FOUND` (when one side of the
comparison is missing), with the actual difference shown.

## Tech stack

| Layer | Technology |
|---|---|
| Backend API | Python, FastAPI, SQLAlchemy, SQLite |
| OCR | PaddleOCR (CPU), pypdf (for digital PDFs), OpenCV for preprocessing |
| Text extraction LLM | Groq (`openai/gpt-oss-120b`, open-weight) — or any OpenAI-compatible endpoint |
| Vision / handwriting LLM | Google Gemini (`gemini-flash-latest`) |
| Fuzzy matching | RapidFuzz (GSTIN/supplier suggestions, HSN item search) |
| Reference data | Official GST HSN/SAC directory (22,000+ codes) |
| Frontend | React 19, Vite, plain CSS |
| Testing | pytest (backend + extraction logic, offline with stubbed models) |

## Project layout

```
backend/        FastAPI app: routes, database models, OCR-confidence
                 localization, correction/validation endpoints
extraction/      The extraction pipeline: prompts, the LLM-reading
                 extractor, deterministic field rules, Gemini vision path,
                 the HSN directory + item-suggestion ranking
ocr/             PaddleOCR engine, PDF-to-image conversion, image
                 preprocessing, layout reconstruction, an evaluation
                 harness against ground-truth transcripts
validation/      The cross-document check engine
datasets/        The GST HSN/SAC directory and the curated major-items list
frontend/        React review UI (upload, side-by-side review, validation
                 panel, review queue, settings)
tests/           pytest suite (backend + extraction), all offline
docs/            Architecture notes, API notes, and the running session
                 handoff doc used to hand this project off between
                 work sessions without losing context
```

## Getting started

### Prerequisites

- Python 3.12+
- Node.js (for the frontend)
- API keys (both free to obtain, see [Configuration](#configuration)):
  - a **Groq** key, for reading printed/digital documents cheaply
  - a **Gemini** key, for handwritten documents and the full printed-field
    listing

### Windows (the supported path today)

```bash
setup.bat
```

This creates `.env` from `.env.example`, installs Python and frontend
dependencies, and initializes the database (including loading the HSN
directory). Edit `.env` to add your API keys, then:

```bash
run.bat
```

This re-applies any new database columns (safe to run repeatedly — it never
loses data), starts the backend on `http://127.0.0.1:8000`, starts the
frontend on `http://localhost:5173`, and opens it in a browser.

### Manually, on any platform

```bash
cp .env.example .env        # then edit it: add GROQ_API_KEY and GEMINI_API_KEY
pip install -r requirements.txt
python -m backend.init_db
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# in a second terminal
cd frontend
npm install
npm run dev
```

Without either API key, extraction still runs — on deterministic rules
alone, with no language model — but accuracy on varied layouts and all
handwriting support is lost. At least one key is strongly recommended.

## Configuration

Every setting lives in `.env` (see `.env.example` for the full,
commented list). The main ones:

| Variable | What it controls |
|---|---|
| `DATABASE_URL` | Where documents and extracted data are stored (SQLite by default) |
| `CONFIDENCE_THRESHOLD` | Below this, a field is flagged "needs review" (default `0.90`) |
| `QUANTITY_TOLERANCE_PERCENT`, `WEIGHT_TOLERANCE_PERCENT` | How much cross-document values are allowed to differ before it's a mismatch (default `2.0`%) |
| `GROQ_API_KEY`, `TEXT_LLM_*` | The open-weight model reading printed/digital documents; swap in any OpenAI-compatible endpoint here |
| `GEMINI_API_KEY`, `GEMINI_*` | The vision model reading handwritten/low-confidence documents |
| `OCR_FALLBACK_CONFIDENCE_THRESHOLD`, `OCR_LOW_CONFIDENCE_TEXT_RATIO` | The thresholds that decide whether a document is trusted enough to extract from its OCR text, or needs to go to the vision path |
| `VISION_FIRST_DOCUMENT_TYPES` | Document types that always go straight to the vision path (default: `grn`, since neat handwriting can still garble a table even at high OCR confidence) |
| `HSN_PRIORITY_CHAPTERS` | GST chapters this business actually trades in, which rank above unrelated look-alikes in item suggestions |
| `PRINTED_FIELDS_PROVIDER` | Whether the full printed-field listing gets its own Gemini call (`gemini`, the default, most complete) or reuses the main model's answer (`same`, cheaper/faster) |

API keys are read from the environment only, are never logged, and `.env`
is git-ignored.

## API reference

All endpoints are served by the FastAPI backend (`backend/main.py`):

| Method & path | Purpose |
|---|---|
| `POST /documents/upload` | Upload a document (PDF, JPG, JPEG, PNG) under a type and transaction; processing runs in the background |
| `GET /documents/{id}` | Full detail for one document: key fields, every printed field, every line item, OCR text and confidences |
| `GET /documents/{id}/file` | The original uploaded file, for the preview pane |
| `GET /transactions` | All transactions with their documents |
| `GET /transactions/{id}` | One transaction and its documents |
| `POST /transactions/{id}/validate` | Run the cross-document checks and return the results |
| `POST /corrections` | Record a reviewer's correction to a key or printed field |
| `PATCH /documents/{id}/line-items/{position}` | Correct one or more cells of a line item; learns the item name → HSN pairing |
| `GET /master-values/suggest` | Fuzzy-matched known-good values for a field (GSTINs, supplier names, …) from past corrections |
| `GET /items/suggest` | HSN-backed item-name suggestions for a line item, ranked by relevance |

A file uploaded under the wrong extension (a photo saved as `.pdf`, which
phone scanner apps sometimes do) is detected by its actual content and
stored under its real type rather than crashing the OCR step.

There's also a lower-level `POST /documents` that creates a document from
an already-extracted JSON payload rather than a file — used internally and
by tests, not part of the normal upload flow above.

## Testing

```bash
pytest tests/ -q
```

297 tests, all offline — every model call is stubbed, so the suite runs in
seconds and never needs an API key or network access.

A separate, slower PaddleOCR evaluation harness lives in `ocr/evaluation/`,
checking real OCR output against hand-verified ground-truth transcripts.

## Known limitations

- **PaddleOCR on CPU is slow** — roughly 90 seconds per scanned page. A GPU,
  or trimming the document-unwarping step, would help; not done yet.
- **Printed-field completeness on the OCR-text path varies run to run** —
  the open-weight model sometimes skips a field or two on long, dense
  documents. `PRINTED_FIELDS_PROVIDER=gemini` (the default) fixes this at
  the cost of one extra model call per document; key fields and line items
  are unaffected either way.
- **Free-tier API quotas** are easy to hit during heavy testing; a paid key
  is recommended for production use.
- **No document splitting or auto-classification** — by design. Each
  upload is one document, under the type the user chooses; the system
  never guesses what kind of document it's looking at from a batch.

## Contributing

See [`docs/TEAM_WORKFLOW.md`](docs/TEAM_WORKFLOW.md) for branch naming and
PR conventions, and [`docs/SESSION_HANDOFF.md`](docs/SESSION_HANDOFF.md) for
the current state of in-progress work, key design decisions and why they
were made, and real test documents used for verification.
