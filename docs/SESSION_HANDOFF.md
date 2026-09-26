# Session handoff — trade document intelligence

Read this first when continuing the work in a new session. It records what
exists, why it's built this way, how to run and verify it, and what is left.
Last updated: 2026-09-26.

## Where the work lives

- **Branch / worktree:** `claude/analyze-current-directory-e97bdf`, checked out
  at `D:\trade-document-intelligence\.claude\worktrees\analyze-current-directory-e97bdf`.
  Work there, not in the main checkout (`D:\trade-document-intelligence`, branch
  `main`, kept clean).
- **GitHub:** `shashi-bhushan-27/trade-document-intelligence`. PR #11 and PR #12
  are **merged**. The full-document extraction + HSN item suggestions work is
  **PR #13** (open): https://github.com/shashi-bhushan-27/trade-document-intelligence/pull/13
  — push further commits on this branch to update it; if #13 is merged, open a new PR.
- **Do not modify** `D:\trade-document-intelligence\Samunnati-Document-Intelligence Final\`
  (a separate reference build the user asked us to only analyse; it's untracked in
  the main checkout). Its `.env` holds secrets — don't read it.
- **Commits/PRs:** never add Claude/Anthropic attribution (user's global
  `~/.claude/CLAUDE.md`). Confirm before force-pushing anything.
- **Secrets:** `GROQ_API_KEY` and `GEMINI_API_KEY` are in the worktree's `.env`
  (git-ignored). Never print or commit them. The user was advised to rotate both
  (they were pasted in chat).

## What the product does (user's goal)

Upload trade documents (invoice, e-way bill, GRN, weighbridge receipt) — **each file
is one document, uploaded under its chosen type; never split or auto-classify
files**. Extract fields, show them side by side with the original scan, let a
reviewer correct them, keep everything (original + extraction + corrections) as
future training data. Priority: extraction quality on real, often handwritten,
Indian bills.

## Architecture (current)

```
upload (POST /documents/upload, returns immediately)
  → background task (backend/main.py:process_document_background)
    → OCR: backend/ocr.py:run_ocr
        digital PDF  → pypdf layout-mode text (confidence 1.0)
        scan / image → ocr/main.py (PaddleOCR, lang=en, CPU ~90s/page)
                       + ocr/engine/layout.py rebuilds rows/columns from boxes
                       + per-character confidences (hook in ocr/engine/paddle_engine.py)
    → router: backend/main.py:route_extraction
        vision path if doc type in VISION_FIRST_DOCUMENT_TYPES (default grn),
        or page OCR conf < 0.55, or >20% of text from low-confidence lines,
        or text-path extraction FAILED
        text path   → extraction/extractor.py (rules + LLM, grounded in OCR text)
                      LLM chain: Groq gpt-oss-120b → gpt-oss-20b → Gemini text
        vision path → extraction/gemini.py:extract_from_image (Gemini reads the image)
    → field-level OCR confidence: backend/ocr_confidence.py (locate each value in the OCR text)
    → store: SQLite via SQLAlchemy (backend/models.py), additive migrations in backend/init_db.py
review UI: frontend (React/Vite) — side-by-side fields | scan + OCR text panel
```

Key design decisions (measured, keep unless new evidence):
- **Layout-preserving OCR text** is essential: plain PaddleOCR output interleaves
  table columns ("Invoice No." ends up 4 lines from "STS/25-26/8").
- **Rules vs model:** an explicit `Label: value` rule match beats a disagreeing
  model; a value merely adjacent to its label (column neighbour) does not. Model
  saying "absent" drops weak rule matches. Structural rules: value under its column
  heading (`_BelowHeading`), grand total from amount in words (`_AmountInWords`).
- **Model choice:** gpt-oss-120b 48/48, gpt-oss-20b 46/48 on a real invoice +
  e-way bill (3 runs each), similar latency on Groq.
- **GRNs go to vision** even with confident OCR: OCR read a handwritten GRN at 98%
  but merged "31180 @ 27.15" into one number.
- **Review threshold** is server-side (`CONFIDENCE_THRESHOLD`, default 0.90) and
  returned per field as `needs_review`; model-only values score 0.78.
- **GSTIN** fields have real check-digit validation (verified on 6 real GSTINs).

## Current task: extract everything + line items + HSN item dropdown

User request (verbatim intent): extract **all** fields on each bill with their
values, preserving each document's own layout/sections; extract **every line item**
(name, HSN, amount, …); if an item name is misread ("main" vs "maize") show a
dropdown of similar known items that **fills the HSN code automatically**, backed
by an external database (approved: the official GST HSN directory); make **every
value editable** regardless of confidence. Approved plan:
`C:\Users\HP\.claude\plans\iridescent-munching-otter.md`.

### Done (committed)
- `extraction/schemas.py`: `PrintedField`, `LineItem`; `ExtractionResult.printed_fields`, `.line_items`.
- `extraction/prompts.py`: response schema carries `printed_fields` + `line_items`
  arrays (strict-mode compatible) — still one LLM call; `DOCUMENT_CONTENT_INSTRUCTIONS`.
- `extraction/document_content.py`: `resolve_printed_fields` / `resolve_line_items`
  (grounded in OCR text on the text path; capped confidence on the vision path).
- `extraction/extractor.py` + `extraction/gemini.py` populate both lists.
- `datasets/hsn/HSN_SAC.xlsx` — official GST directory (sha256 051108e3…), sheets
  `HSN_MSTR` (HSN_CD, HSN_Description; 21,935 rows; 2/4/6/8-digit codes; 4-digit
  headings have real names, 8-digit lines are often just "OTHER"/"SEED") and
  `SAC_MSTR` (681 service codes, numeric).

### Also done (this task is complete — see "Progress" for details and the PR)
1. **Storage + API** — `DocumentField.kind/section/label/position` (printed fields
   are `field_name="printed.{n}"`, so `POST /corrections` works on them);
   `LineItem` + `HsnCode` tables; `GET /documents/{id}` returns `printed_fields` +
   `line_items` (listings don't); `PATCH /documents/{id}/line-items/{position}` →
   one `Correction` per changed cell (`line_item.{pos}.{column}`) + learns
   description→HSN (`master_values` field "item", HSN in `entity_name`).
2. **HSN directory + `GET /items/suggest?query=&hsn=&limit=`** — `backend/hsn.py`
   (see its docstring for the ranking design); `init_db` loads the workbook once.
3. **Frontend** — all values editable; Items; "Everything on this document";
   `ItemSuggestionInput`; one Save/Discard; any uploaded document opens for review.

### Printed fields come from a second, Gemini call (user's choice, 2026-09-26)
On the text path, key fields + line items come from the Groq call; printed fields
from `DocumentExtractor._listed_printed_fields` → `llm.build_printed_fields_client_from_env`
(Gemini text, printed-fields-only schema/prompt, same grounding). Kept the Groq list
if Gemini is missing/fails/returns nothing; skipped when the main chain already
fell back to Gemini; vision path unchanged (one Gemini call). `PRINTED_FIELDS_PROVIDER=same`
turns it off. Live on the Tally invoice: 31 and 37 fields, full grid both times;
text extraction 28–46 s (was ~10–15 s).

### Possible next steps (not started; ask the user)
- Use line items in cross-document validation (e.g. sum of invoice item quantities
  vs GRN), and cross-check item HSN against the directory (flag unknown codes).
- GRN schema lacks date / supplier / bill number as key fields (printed fields
  capture them now).

## Real test documents (ground truth checked by eye)

- Invoice `STS/25-26/8` (page 1 of `C:\Users\HP\Downloads\IF26_202_eway_bill.pdf`):
  Siddhi Trade Solutions (GSTIN 08ACJFS4768A1ZY) → buyer Samunnati (33AAUCS6880M2ZD),
  consignee Neelkanth Polymers; 8-Apr-25; vehicle RJ07GB5970; items:
  Guar Split-80Kg 071390 64 Qtl @10,650 = 6,81,600.00; Guar Split-50 Kg 071390
  234 Qtl = 24,92,100.00; total ₹33,32,385.00 (amount in words). No PO.
- E-way bill 721517232127 (page 2 of the same PDF; the file has both pages).
- `C:\Users\HP\Downloads\IF26_462_eway_bill.pdf` — digital PDF: e-way 491555413522,
  invoice "3", MP09HJ2126, Bhadohi Oil Industries (09AAKCB2384F1ZK) → Samunnati
  (27AAUCS6880M1Z7), Soyabeen oil crude HSN 15071000, 38,970 KGS, ₹47,58,237.
- GRN 829 (handwritten, the session's `images/3.png` — ask the user for the file
  again in a new session): Tirumala Hatcheries, maize, 31180 kgs @ 27.15, bill
  INSATS 2789, TS03UA8520, 15/09/26.
- Handwritten invoice (Samsuddin Siddiqui, bill 287) is in the worktree's
  `uploads/` (`DOC-1789985126013_Screenshot 2026-09-21 153510.png`).

## How to run and verify

```bash
# tests (fast, offline; LLM calls are stubbed)
py -3 -m pytest tests/ -q          # 294 passing at last count
py -3 -m pytest ocr/tests -q        # slow (~4 min, real PaddleOCR); regenerates
                                    # ocr/evaluation/test_documents/pdf_pages/*.png — restore with git checkout
cd frontend && npx eslint src/ && npm run build   # one pre-existing hooks warning is expected
```

- App: `setup.bat` then `run.bat` (runs `python -m backend.init_db` first — adds new
  columns to an existing DB without losing data). Backend :8000, frontend :5173
  (`frontend/.env` sets `VITE_USE_MOCK_API=false`).
- **Test against a copy of the user's DB, never the real one**: copy
  `trade_documents.db` to a scratch dir, set `DATABASE_URL=sqlite:///<copy>` in the
  process environment (load_dotenv won't override it), `chdir` to the scratch dir
  so uploads land there, then use FastAPI's `TestClient` to POST `/documents/upload`
  and GET `/documents/{id}` (background tasks run inside the TestClient call).
- Browser checks: the preview tool reads launch configs from
  `D:\trade-document-intelligence\.claude\launch.json` (main checkout, git-ignored) —
  create a temporary one with a backend entry that runs a launcher script pointing at
  the DB copy, and a frontend entry `npm --prefix .claude/worktrees/analyze-current-directory-e97bdf/frontend run dev`.
  Delete it afterwards. The in-app browser fails cross-origin `fetch()` of
  `/documents/{id}/file` after the `<img>` loaded it (cache/CORS quirk, not an app bug).

## Known issues / notes for the user

- Gemini main model returned HTTP 429 (quota) during testing; the automatic fallback
  to gemini-flash-lite handled it. Production handwriting should use a paid key.
- PaddleOCR on CPU is slow (~90 s per scanned page). GPU or trimming doc-unwarping
  would help; not changed yet.
- GRN schema lacks date / supplier / bill number (printed on the GRN) — offered to
  add; user hasn't answered. The new printed-fields extraction captures them anyway.
- Pre-existing: frontend `SettingsPanel` settings are local-only (not persisted).
- Groq (gpt-oss) validates JSON against the schema *after* generating: long
  printed-field lists sometimes fail with 400 `json_validate_failed`. The client
  retries the same model once, then gpt-oss-20b, then the chain moves to Gemini.
  `TEXT_LLM_REASONING_EFFORT=medium` failed this check every time — keep `low`.
- Groq free tier rate-limits gpt-oss-120b (429) after a few back-to-back documents;
  the chain falls back automatically.
- The user's own `run.bat` servers must be restarted to pick up backend changes
  (uvicorn runs without reload); `run.bat` runs `init_db`, which adds the new
  columns and loads the HSN directory on their real DB (additive, verified on a copy).
- In-app browser screenshots time out when the Claude window is behind others, and
  a hidden pane reports a 0-px viewport (layout collapses, scrolling is a no-op) —
  verify via `get_page_text` / `javascript_tool`, and `resize_window` 1440×900.

## Progress

- 2026-09-26: plan steps 0 (checkpoint commits) and "extraction" done — commit
  `725b173`. Continuing with step 1 (storage + API).
- 2026-09-26: steps 1 (storage + API) and 2 (HSN import + `GET /items/suggest`)
  done — commit `9761ad0`, 278 tests passing. Notes:
  - HSN data quirks handled in `backend/hsn.py`: codes that lost a leading zero
    ("30559"), a code with a space ("2307 00"), one description cell typed as an
    ArrayFormula ("=--- LUNGI"), 8-digit lines that repeat their heading text.
  - Pure string similarity can't rank "main" → maize above "marine"/"manioc", so a
    curated `datasets/hsn/major_items.csv` (42 agri commodities, Indian trade names
    as aliases, codes verified against the directory by a test) plus
    `HSN_PRIORITY_CHAPTERS` (env, default agri chapters) act as multiplicative priors.
    Ranking order: printed HSN (+50) > reviewer-confirmed (×1.4) > major (×1.3) >
    priority chapters (×1.15). Response `score` is the raw text match (0-100).
  - `init_db` now loads the directory when `hsn_codes` is empty (non-fatal if
    openpyxl is missing); `openpyxl>=3.1` added to requirements.txt.
  - Verified on a copy of the real DB: 4 columns added, 16 docs / 110 fields intact,
    22,609 codes loaded; suggest ≈ 40 ms warm (first call builds the index ≈ 0.8 s).
  - Next: step 3 (frontend).
- 2026-09-26: step 3 (frontend) — commits `6920468`, `62a0e27`:
  - `ExtractedFields.jsx`: every key field is an input (raw value; ₹/unit shown as
    adornments so saved corrections stay machine-readable); title follows the doc type.
  - New `PrintedFields.jsx` ("Everything on this document": consecutive fields grouped
    under the document's own headings, in order), `LineItems.jsx` (editable table),
    `ItemSuggestionInput.jsx` (dropdown from `/items/suggest`; choosing sets description
    **and** HSN; out of focus a "Did you mean …?" hint when a trusted match scores < 90,
    or "HSN for …" when the HSN cell is empty), `OcrRead.jsx` (shared).
  - `ReviewerCorrection.jsx` lists every pending change (key/printed/item cells) with
    Save N changes + Discard; with no edits it still offers "Confirm value".
  - `App.jsx`: normalizes `printed_fields`/`line_items`; one save posts corrections for
    key + printed fields and PATCHes changed item cells; right column (original
    document + OCR text) is sticky ≥1101px so the side-by-side view holds while scrolling.
  - `backend/hsn.py`: index build guarded by a lock (UI asks for every row at once).
  - The user had their own `run.bat` servers running (8000 on the real DB, 5173) —
    browser checks use a separate backend :8010 on a DB copy + frontend :5180
    (scratch launchers `run_check_backend.py` / `run_check_frontend.cmd`; the check
    backend adds CORS for :5180). Temporary `D:\trade-document-intelligence\.claude\launch.json`
    (deleted after the check).
  - Browser check found and fixed: document cards only ever opened the file picker
    (an uploaded e-way bill / GRN / weighbridge couldn't be reviewed) — an uploaded
    card now opens it, "Replace file" re-uploads; a transaction without an invoice
    showed nothing (placeholder won the default pick); items moved above printed
    fields and the save panel into the left column so the sticky original stays
    beside the items. Verified: "main" → dropdown "Maize · HSN 1005 · Common item",
    choosing sets description + HSN; save → 2 cell corrections + learned item; next
    time "Maize · Confirmed before" ranks first and an out-of-focus "Did you mean
    Maize (HSN 1005)?" hint appears; key + printed field corrections saved; Discard.
- 2026-09-26: live e2e (real keys, DB copy) — e-way IF26_462: 32 printed fields in
  its 5 sections + 1 item (suggest → Crude soybean oil 15071000); invoice
  STS/25-26/8: both item rows exact; GRN 829 (vision): maize 31180 kgs @ 27.15,
  suggest → Maize 1005. Printed-field completeness on the Tally invoice was weak
  (20–26 fields, grid missed) → commit `4599a72`: prompt covers grid boxes /
  unlabelled blocks and drops titles/table headings; multi-line values grounded
  line by line; numbers grounded as numbers; blank non-fields filtered; retry on
  Groq `json_validate_failed`. Now 30–44 fields incl. the grid. 289 tests passing.
