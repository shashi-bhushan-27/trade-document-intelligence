# Codebase Guide

For anyone new to the repo — a new collaborator, a reviewer, a future you. The
[README](../README.md) explains *what* the product is and *why*. This guide
explains *how the code is organised* and how to get productive in it quickly.

Read it in order the first time; afterwards use the table of contents.

- [1. Your first hour](#1-your-first-hour)
- [2. The one-minute mental model](#2-the-one-minute-mental-model)
- [3. Repository map](#3-repository-map)
- [4. Following one upload through the code](#4-following-one-upload-through-the-code)
- [5. Module-by-module](#5-module-by-module)
- [6. Data model](#6-data-model)
- [7. Configuration: which setting does what](#7-configuration-which-setting-does-what)
- [8. Common tasks (recipes)](#8-common-tasks-recipes)
- [9. Testing](#9-testing)
- [10. Things that will surprise you](#10-things-that-will-surprise-you)
- [11. Working in the repo](#11-working-in-the-repo)
- [12. Glossary](#12-glossary)

---

## 1. Your first hour

1. **Accept the GitHub invitation** and clone the repo.
2. **Get API keys.** You need your own free ones — never ask for, share or
   commit someone else's:
   - Groq: <https://console.groq.com/keys> (reads printed/digital documents)
   - Gemini: <https://aistudio.google.com/apikey> (reads handwriting)
3. **Set up** (prerequisites: Python 3.12+, Node.js):

   ```bash
   setup.bat            # Windows: creates .env, installs deps, initialises the DB
   ```

   Then open `.env` and fill in `GROQ_API_KEY` and `GEMINI_API_KEY`.
   On macOS/Linux, follow the manual steps in the README's
   [Getting started](../README.md#getting-started).
4. **Run the offline tests** — they need no keys and no network:

   ```bash
   pytest tests/ -q     # 302 passing at the time of writing, ~20 s
   ```

5. **Start the app** (`run.bat`, or the manual commands in the README), open
   <http://localhost:5173> and upload a sample document. Ready-made samples are
   in `ocr/evaluation/test_documents/` (`invoice_test.pdf`, `eway_bill_001.png`,
   `grn_001.png`).
   - The first scanned image takes a while: PaddleOCR loads its models on first
     use, then needs roughly 90 s per page on CPU. Digital PDFs are instant.
   - Want to poke at the UI without a backend or keys? Set
     `VITE_USE_MOCK_API=true` in `frontend/.env` (see `frontend/.env.example`);
     the UI then runs on `frontend/src/data/mockData.js`.
6. **Skim the code in this order:** `backend/main.py` →
   `route_extraction()` and `process_document_background()` →
   `extraction/extractor.py` → `frontend/src/App.jsx`. Section 4 walks through
   exactly that.

## 2. The one-minute mental model

A user uploads a trade document (invoice, e-way bill, GRN or weighbridge slip)
under a **type they choose**. The system reads it, extracts structured fields
with a confidence score each, and shows them beside the original scan so a
human can confirm or fix them. Corrections are stored — they improve future
suggestions and become training data. Once a **transaction** has several
documents, cross-document checks compare them (same invoice number on invoice
and e-way bill, same vehicle on e-way bill and GRN, quantities within a
tolerance).

Three ideas explain most of the design:

- **Never invent a value.** Every extracted value must be grounded in text that
  is actually on the page; if not, it is dropped or flagged — not guessed.
  (`extraction/document_content.py`, `extraction/field_rules.py:is_supported_by_text`.)
- **Two readers, one router.** Printed/digital documents → OCR text → open-weight
  LLM (cheap, fast). Handwritten or badly-scanned documents → the *image* goes
  straight to Gemini. `route_extraction()` in `backend/main.py` decides which.
- **Confidence flags, it never locks.** Confidence decides what is highlighted
  for review. Every value remains editable.

Two non-goals, on purpose: **no document splitting and no auto-classification**.
One uploaded file = one document of the type the user picked.

## 3. Repository map

```
backend/            FastAPI app + database (the "glue" layer)
  main.py             All HTTP endpoints, the extraction router, the background task
  crud.py             All database reads/writes
  models.py           SQLAlchemy tables
  schemas.py          Pydantic request/response models
  database.py         Engine/session + the env-driven thresholds (see §7)
  init_db.py          Creates tables, adds new columns, loads the HSN directory
  ocr.py              Thin wrapper: digital-PDF text, or hand off to ocr/
  ocr_confidence.py   Finds each extracted value inside the OCR text and reports
                        its recognition confidence (powers the "doubtful chars" UI)
  hsn.py              GST HSN/SAC directory import + item-name suggestion ranking
  validation.py       Adapter: DB rows -> validation/ engine -> ValidationResult rows

extraction/         Turns OCR text (or an image) into typed, scored fields
  extractor.py        DocumentExtractor: LLM + rules + grounding (the text path)
  field_rules.py      Deterministic, label-anchored regex rules per field
  prompts.py          LLM prompts and the JSON response schema
  schemas.py          Per-document-type field models; PrintedField, LineItem, ExtractionResult
  validation.py       Format checks for a single value (dates, GSTIN, vehicle, ...)
  confidence.py       How a field's confidence score is computed
  document_content.py Grounds the "every printed field" and "line items" lists
  llm.py              Provider protocol, fallback chain, env-based client builders
  openai_compatible.py  Groq / Ollama / vLLM client
  gemini.py           Gemini client + extract_from_image() (the vision path)
  ocr_adapter.py      The ONLY place that knows the OCR payload's shape

ocr/                PaddleOCR pipeline (also usable standalone)
  main.py             process_document(): validate -> PDF->images -> preprocess -> OCR
  engine/             PaddleOCR wrapper; layout.py rebuilds rows/columns from boxes
  preprocessing/      OpenCV clean-up   pdf/  PDF->image   quality/  image quality checks
  validation/         File validation (is this really a readable PDF/JPG/PNG?)
  evaluation/         Ground-truth harness + sample documents (slow, manual)
  tests/              OCR unit tests (slow: they run real PaddleOCR, ~4 min)

validation/         Cross-document check engine (pure Python, no DB)
  engine.py, checker.py, config.py, correction.py, models.py

frontend/           React 19 + Vite review UI
  src/App.jsx         The state hub: loading, normalising, editing, saving (large)
  src/services/api.js Every backend call + response-shape adapters + mock mode
  src/components/     Presentational pieces (see §5)
  src/utils/          review.js (needs-review rule), theme.js
  src/data/mockData.js  Demo data for mock mode

datasets/           datasets/hsn/HSN_SAC.xlsx (official GST directory),
                    major_items.csv (curated agri commodities), sample JSON
tests/              Offline pytest suite: backend/, extraction/, ocr/, test_validation.py
docs/               This guide, TEAM_WORKFLOW.md, OCR_REPORT.md
```

> Four things are named "validation" and they are unrelated — see
> [§10](#10-things-that-will-surprise-you).

## 4. Following one upload through the code

```mermaid
flowchart TD
    A["POST /documents/upload<br/>backend/main.py:upload_document"] -->|"saves file, creates row<br/>status=processing, returns at once"| B["BackgroundTask<br/>process_document_background"]
    B --> C["backend/ocr.py:run_ocr"]
    C -->|"digital PDF"| C1["pypdf layout-mode text<br/>confidence 1.0"]
    C -->|"scan / photo"| C2["ocr/main.py -> PaddleOCR<br/>+ layout.py row/column rebuild"]
    C1 --> D
    C2 --> D["route_extraction()"]
    D -->|"GRN, or OCR confidence low,<br/>or much low-confidence text,<br/>or text path failed"| E["Vision path<br/>extraction/gemini.py:extract_from_image"]
    D -->|"otherwise"| F["Text path<br/>extraction/extractor.py"]
    F --> F1["LLM chain: Groq 120b -> Groq 20b -> Gemini<br/>+ deterministic rules + grounding"]
    E --> G["backend/ocr_confidence.py<br/>locate each value in OCR text"]
    F1 --> G
    G --> H["crud.py -> SQLite<br/>fields, printed fields, line items"]
    H --> I["status = processed | needs_review"]
    I --> J["React UI polls GET /documents/id"]
```

Step by step, with where to look:

1. **Upload** — `upload_document` (`backend/main.py`). Checks the extension,
   rejects duplicate `document_id`s, saves the file under `uploads/`, and
   *sniffs the real file type from its bytes* (a JPEG saved as `.pdf` is
   stored as a JPEG). If a `transaction_id` is given, any existing document of
   the same type in that transaction is **replaced**. Returns immediately.
2. **Background task** — `process_document_background` opens its **own** DB
   session (the request's is already closed), runs OCR, routes extraction,
   writes the results, and sets the status. Any exception marks the document
   `failed` rather than crashing.
3. **OCR** — `ocr.run_ocr`. A PDF with an embedded text layer is read directly
   (exact, confidence 1.0). Everything else goes through `ocr/main.py`.
   `layout.py` rebuilds rows and columns from the bounding boxes; plain
   PaddleOCR output interleaves table columns and makes extraction much worse.
4. **Routing** — `route_extraction` + `ocr_is_unreliable` (`backend/main.py`).
   Vision path if the type is in `VISION_FIRST_DOCUMENT_TYPES` (default `grn`),
   or page confidence `< OCR_FALLBACK_CONFIDENCE_THRESHOLD`, or more than
   `OCR_LOW_CONFIDENCE_TEXT_RATIO` of the text is low-confidence. The `source_engine` string
   stored on the document (`ocr_text+<model>`, `ocr_text_rules_only`,
   `vision+<model>`) records which path produced it.
5. **Text path** — `DocumentExtractor.extract` (`extraction/extractor.py`).
   Combines LLM output with rule matches (`field_rules.py`), checks each
   candidate against the OCR text, validates its format
   (`extraction/validation.py`), and scores it (`confidence.py`). Rule
   precedence: an explicit `Label: value` match beats a disagreeing model; a
   value merely *next to* its label does not. If no LLM is configured it falls
   back to rules only and says so in `warnings`.
6. **Vision path** — `gemini.extract_from_image` sends the original file to
   Gemini. Confidence is capped lower because there is no OCR text to ground
   against.
7. **Printed fields & line items** — beyond the fixed key fields, every printed
   label/value and every items-table row is extracted
   (`extraction/document_content.py`). By default the printed-fields list comes
   from a *second* Gemini call (`PRINTED_FIELDS_PROVIDER`).
8. **Field-level OCR confidence** — `backend/ocr_confidence.py` finds each
   value's position in the OCR text and stores `ocr_span_start/end` plus the
   min character confidence, so the UI can highlight doubtful characters.
9. **Review** — the frontend polls `GET /documents/{id}`
   (`waitForDocumentProcessing` in `api.js`), then the reviewer edits.
   `POST /corrections` and `PATCH /documents/{id}/line-items/{position}` store
   `Correction` rows and teach `MasterValue` (suggestions for next time).
10. **Validation** — `POST /transactions/{id}/validate` →
    `backend/validation.py` builds a payload from the DB, calls
    `validation/engine.py`, and stores `ValidationResult` rows as
    `MATCH` / `MISMATCH` / `NOT_FOUND`.

## 5. Module-by-module

### Backend (`backend/`)

| Endpoint | Handler | Notes |
|---|---|---|
| `POST /documents/upload` | `upload_document` | Multipart: `file`, `document_id`, `document_type`, optional `transaction_id`. `document_id` is **client-generated** |
| `GET /documents/{id}` | `get_document` | Only the detail view returns printed fields and line items; listings don't |
| `GET /documents/{id}/file` | `get_document_file` | Original file for the preview pane |
| `GET /transactions`, `/transactions/{id}` | — | Transactions with their documents |
| `POST /transactions/{id}/validate` | `validate_transaction` | Re-runs and replaces stored results |
| `POST /corrections` | `create_correction` | Works on key fields and printed fields (`printed.{n}`) |
| `PATCH /documents/{id}/line-items/{position}` | `update_line_item` | One `Correction` per changed cell; learns item → HSN |
| `GET /master-values/suggest` | `suggest_master_values` | Fuzzy suggestions (GSTIN, supplier, …) from past corrections |
| `GET /items/suggest` | `suggest_items` | HSN-backed item suggestions (`hsn.py`) |
| `POST /documents` | `create_document` | Creates from already-extracted JSON; used by tests, not the normal flow |

Interactive API docs are served at <http://127.0.0.1:8000/docs> while the
backend runs.

`backend/hsn.py` has a long docstring explaining the item-ranking design: text
similarity alone cannot rank "main" → Maize above "marine"/"manioc", so a
printed HSN, reviewer-confirmed items, the curated major-items list and the
priority chapters (`HSN_PRIORITY_CHAPTERS`) act as multiplicative priors.
Read it before changing suggestion behaviour.

### Extraction (`extraction/`)

The public surface is `from extraction import extract_document, DocumentExtractor`.
`extraction/llm.py` defines a tiny `LLMClient` protocol (`complete_json`), so
any provider — or a test stub — plugs in. `FallbackLLMClient` tries providers
in order. `ocr_adapter.py` is the single place that understands the OCR payload
shape; keep it that way.

`DocumentType` (`extraction/schemas.py`) is `invoice`, `eway_bill`, `grn`,
`weighbridge`. Each has a Pydantic model of its key fields, a tuple of
`FieldSpec` rules in `field_rules.py`, and a prompt entry in `prompts.py`.

### OCR (`ocr/`)

Self-contained; the backend calls only `ocr.main.process_document`. It is
imported lazily (`backend/ocr.py`) because building the PaddleOCR engine loads
models. `ocr/evaluation/` compares output with hand-checked transcripts in
`ground_truth/` — see `docs/OCR_REPORT.md` for results.

### Validation (`validation/`)

Pure functions over a plain dict of documents — no database, no HTTP. Four
checks: invoice↔e-way bill (invoice number), e-way bill↔GRN (vehicle),
invoice↔GRN (quantity, with tolerance), weighbridge↔GRN/invoice (weight, with
tolerance), plus low-confidence flagging. `backend/validation.py` maps backend
document-type names (`invoice`, `eway_bill`) to the engine's
(`supplier_invoice`, `e_way_bill`) and the engine's statuses to
`MATCH`/`MISMATCH`/`NOT_FOUND`.

### Frontend (`frontend/src/`)

- `services/api.js` — every network call, plus adapters that reshape backend
  responses for the UI. `VITE_USE_MOCK_API=true` swaps in demo data.
- `App.jsx` — owns nearly all state: selected transaction/document, pending
  edits, save/discard. A single Save posts corrections for key and printed
  fields and PATCHes changed item cells.
- Components: `DocumentsPanel` (cards per document type), `DocumentPreview`
  (original scan), `ExtractedFields` (editable key fields), `PrintedFields`
  ("Everything on this document"), `LineItems` + `ItemSuggestionInput` (items
  table with the HSN dropdown), `FieldSuggestionInput` (master-value
  suggestions), `ReviewerCorrection` (pending changes + Save/Discard),
  `ValidationPanel`, `ReviewQueue`, `OcrTextView` / `OcrRead` /
  `ConfidenceText` (OCR text and doubtful-character highlighting),
  `StatsBar`, `TransactionSelector`, `Header`, `SettingsPanel`.
- `utils/review.js` — `fieldNeedsReview` trusts the backend's `needs_review`
  flag so the UI and the document status never disagree.

## 6. Data model

SQLAlchemy models in `backend/models.py` (SQLite by default):

```
Transaction 1───* Document 1───* DocumentField   (kind = "key" | "printed")
     │                 ├───* LineItem
     │                 └───* Correction
     └───* ValidationResult

HsnCode        the GST directory (loaded once by init_db)
MasterValue    learned values: field_name + value (+ entity_name; for items,
               the HSN lives in entity_name)
```

- A **Transaction** is one shipment; it groups up to one document per type.
- `Document.status`: `processing` → `processed` | `needs_review` | `failed`.
- `DocumentField` holds both key fields (`kind="key"`, `field_name` like
  `invoice_number`) and printed fields (`kind="printed"`,
  `field_name="printed.{n}"` plus `section`, `label`, `position`). Per-field OCR
  provenance lives in the `ocr_*` columns.
- `Document.ocr_char_confidences` is a JSON array aligned 1:1 with
  `raw_ocr_text`.
- Everything — original file, OCR, extraction, corrections — is kept together on
  purpose: it is the future training set.

## 7. Configuration: which setting does what

Settings live in `.env` (template: `.env.example`, which is the authoritative,
commented list). A few have names that look alike but do different jobs:

| Setting | Decides | When it applies |
|---|---|---|
| `OCR_FALLBACK_CONFIDENCE_THRESHOLD`, `OCR_LOW_CONFIDENCE_TEXT_RATIO`, `VISION_FIRST_DOCUMENT_TYPES` | **Which extraction path runs** | Before any field exists |
| `CONFIDENCE_THRESHOLD` (0.90) | Whether an extracted field is flagged **needs review** and the document status | After extraction |
| `QUANTITY_TOLERANCE_PERCENT`, `WEIGHT_TOLERANCE_PERCENT` (2.0) | How far cross-document values may differ before `MISMATCH` | During validation |
| `GROQ_API_KEY`, `TEXT_LLM_*` | The text-path model (any OpenAI-compatible endpoint works) | Text path |
| `GEMINI_*` | Vision model, text fallback, printed-fields call | Vision path / fallback |
| `PRINTED_FIELDS_PROVIDER` | `gemini` (default, complete) or `same` (no second call) | Text path |
| `EXTRACTION_LLM_ENABLED=false` | Turns every model off → deterministic rules only | Everywhere |
| `HSN_PRIORITY_CHAPTERS` | Item-suggestion ranking prior | `/items/suggest` |

`DATABASE_URL` is **required** — `backend/database.py` raises on import without it.
Secrets are read from the environment only, never logged, and `.env` is
git-ignored.

## 8. Common tasks (recipes)

**Add a key field to an existing document type**
1. Add it to the type's model in `extraction/schemas.py`.
2. Add a `FieldSpec` (label patterns + value kind) to that type's tuple in
   `extraction/field_rules.py`; add a `ValueKind` in `extraction/validation.py`
   only if no existing kind fits.
3. Mention it in that type's prompt entry in `extraction/prompts.py`.
4. Add it to the sample JSON and assertions in `tests/extraction/`.
5. If the UI needs a friendlier label, check `formatFieldLabel` in
   `frontend/src/utils/review.js` (the default title-cases the key).

**Add a new document type** — extend `DocumentType` and add its model, specs,
prompt entries and type aliases (`ocr_adapter.py`); then add it to
`_DOCUMENT_TYPE_KEYS` in `backend/validation.py` if it takes part in checks, and
to the frontend's document panel. Use the weighbridge type
(`WeighbridgeExtraction`, `_WEIGHBRIDGE_SPECS`) as the most recent template.

**Add a cross-document check** — add a `check_*` function in
`validation/checker.py`, call it from `validate_documents` in
`validation/engine.py`, then add its `check_name` to `_CHECK_NAME_TO_TYPE` and
`_CHECK_DETAIL_KEYS` in `backend/validation.py` and a title in the frontend's
validation lookup (`getValidationTitle` in `api.js`). Tests: `tests/test_validation.py`.

**Change or add an LLM provider** — implement `complete_json(messages, schema,
schema_name)` per the `LLMClient` protocol in `extraction/llm.py`, register it in
`build_client_from_env`. For a self-hosted model you usually need no code: point
`TEXT_LLM_BASE_URL` / `TEXT_LLM_API_KEY` / `TEXT_LLM_MODEL` at it.

**Add a database column** — there is **no migration tool**. Add the column to the
model, **and** append `(table, column, sql_type)` to `ADDITIVE_COLUMNS` in
`backend/init_db.py` (new tables are created automatically by `create_all`; new
columns on existing tables are not). That path is only safe for additive,
nullable columns; anything bigger should move to Alembic. `run.bat` runs
`init_db` every start.

**Add an endpoint** — handler in `backend/main.py`, DB access in `crud.py`,
request/response models in `schemas.py`, a test in `tests/backend/`, a client
function in `frontend/src/services/api.js`.

**Tune routing** — change the env thresholds in §7; the logic is
`ocr_is_unreliable` / `route_extraction`.

## 9. Testing

```bash
pytest tests/ -q                    # fast, offline, ~20 s, no keys needed
pytest tests/extraction -q          # one area
pytest ocr/tests -q                 # SLOW (~4 min): real PaddleOCR
cd frontend && npx eslint src/ && npm run build
```

- `tests/` never touches a live model: fixtures set `EXTRACTION_LLM_ENABLED=false`,
  clear the API keys, and stub providers. Keep it that way — a test that needs
  network access or a key is a bug.
- Backend tests use an in-memory SQLite DB (`tests/backend/conftest.py` sets
  `DATABASE_URL=sqlite://`) and FastAPI's `TestClient`.
- Extraction tests run against JSON fixtures in
  `tests/extraction/sample_documents/`.
- `ocr/tests` regenerates PNGs under `ocr/evaluation/test_documents/pdf_pages/`;
  restore them with `git checkout ocr/evaluation/test_documents` before
  committing.
- The frontend has no unit tests; lint + build is the check.
  One `react-hooks` lint warning is currently known and expected.

**Never test against your real database.** Copy `trade_documents.db` somewhere,
set `DATABASE_URL` to the copy in the process environment, and run from that
directory so uploads land there.

## 10. Things that will surprise you

- **Four things called "validation".** `validation/` = cross-document checks.
  `backend/validation.py` = adapter between the DB and that engine.
  `extraction/validation.py` = format checks on one value (date, GSTIN, vehicle).
  `ocr/validation/` = "is this file a readable PDF/JPG/PNG?".
- **Two confidence thresholds.** The router thresholds pick the extraction path;
  `CONFIDENCE_THRESHOLD` flags fields for review. Don't conflate them. Also,
  `validation/config.py` has its own defaults (0.80 threshold, 0% tolerance), but
  the backend always passes its env-driven values, so those defaults only apply
  when the engine is used standalone.
- **`extraction/README.md` is partly out of date.** Its env-var table
  (`OPENAI_API_KEY`, `gpt-4o-mini`, `EXTRACTION_LLM_*`) predates the Groq/Gemini
  setup, and its "only the first line item is extracted" limitation is no longer
  true. Trust `.env.example`, `extraction/llm.py` and the code. Its description
  of fields, confidence and failure handling is still accurate.
- **The server doesn't auto-reload.** `run.bat` starts uvicorn without
  `--reload`; restart the backend after backend edits (or run it yourself with
  `--reload` while developing).
- **CORS defaults to the Vite dev server** (`localhost:5173` /
  `127.0.0.1:5173`). Run the frontend on another port or host and the browser
  will block every call until you add the origin to `CORS_ALLOWED_ORIGINS`
  in `.env` (comma-separated) and restart the backend.
- **Digital vs scanned PDFs behave very differently** — instant and exact vs.
  slow and approximate. Check which one you're testing with.
- **Free-tier API limits.** Groq and Gemini both rate-limit (HTTP 429) after a
  few back-to-back documents. The fallback chain absorbs it, but a heavy session
  can degrade results; a quiet retry usually fixes it.
- **Groq `json_validate_failed` (400)** can occur on long printed-field lists.
  The client retries, then falls to the smaller model, then Gemini.
  Keep `TEXT_LLM_REASONING_EFFORT=low` — `medium` failed this check consistently.
- **Dates are read day-first** (`05/06/2026` = 5 June), matching Indian
  convention.
- **Windows-first tooling.** `setup.bat` / `run.bat` are the tested path; other
  platforms use the manual commands.
- **Local-only files you may see in the owner's checkout** (`uploads/`,
  `*.db`, `.claude/`, `docs/SESSION_HANDOFF.md`, scratch folders) are git-ignored
  or untracked. They won't be in your clone; don't add them.

## 11. Working in the repo

The rules are in [`TEAM_WORKFLOW.md`](TEAM_WORKFLOW.md). In short:

- Never push to `main`; branch (`feature/ocr`, `feature/extraction`,
  `feature/backend`, `feature/validation`, `feature/frontend`, or a
  descriptive name), open a PR, get at least one review.
- Keep commits focused; pull the latest `main` before starting.
- **Never commit API keys or `.env`.** If a key ever lands in a commit or a
  chat, rotate it — deleting the commit is not enough.
- Run `pytest tests/ -q` (and frontend lint/build if you touched the UI) before
  opening a PR.

Where to look for the *why* behind a decision: module docstrings are unusually
detailed (`backend/hsn.py`, `backend/database.py`, `extraction/gemini.py`,
`extraction/llm.py`, `.env.example` comments), and `git log` messages explain
trade-offs.

## 12. Glossary

| Term | Meaning |
|---|---|
| **Transaction** | One shipment; groups its documents (≤ 1 per type) |
| **GRN** | Goods Receipt Note — filled in, often by hand, when goods arrive |
| **E-way bill** | GST document required to move goods; carries invoice number and vehicle |
| **Weighbridge receipt** | Weighment slip — gross, tare and net weight of the vehicle |
| **GSTIN** | 15-character GST registration number (check digit validated) |
| **HSN / SAC** | Tariff codes for goods / services; HSN 1005 = maize |
| **Key fields** | The fixed per-type fields cross-document validation relies on |
| **Printed fields** | *Every* label/value on the document, in its own layout |
| **Text path / vision path** | Extract from OCR text via LLM / extract from the image via Gemini |
| **Grounding** | Checking an extracted value actually appears in the document text |
| **Master value** | A reviewer-confirmed value remembered for future suggestions |
| **Needs review** | A field below `CONFIDENCE_THRESHOLD`, flagged for a human |
