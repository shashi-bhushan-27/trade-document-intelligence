# Extraction

Converts OCR output into structured, typed fields for trade documents, with a
confidence score on every field.

## Purpose

The OCR module produces text; the validation and backend modules need fields.
This module sits between them. It identifies the document type, extracts the
required fields, scores how much each value can be trusted, and reports why a
value is missing instead of inventing one.

Two independent sources of evidence are combined:

1. **A language model** reads the OCR text and proposes values. It copes with
   layout variation that fixed rules cannot.
2. **Deterministic, label anchored rules** locate the same values directly in the
   text.

Every value the model proposes is checked against the OCR text before it is
returned. A value that cannot be traced back to the document is discarded, and
when the model is unavailable or fails, extraction continues on the rules alone
and says so in the result's `warnings`.

## Supported document types

| Type | Value | Detected from |
| --- | --- | --- |
| Invoice | `invoice` | `TAX INVOICE`, `Invoice No`, `Bill To`, … |
| E-way bill | `eway_bill` | `E-Way Bill`, `EWB No`, `Transporter ID`, … |
| Goods receipt note | `grn` | `Goods Receipt Note`, `GRN No`, `Received Quantity`, … |

The type is taken from the caller if supplied, then from the OCR payload
(`document_type`), and only then inferred from the text. An inferred type never
scores above `0.9`.

## Supported fields

| Invoice | E-way bill | GRN |
| --- | --- | --- |
| `invoice_number` | `eway_bill_number` | `grn_number` |
| `invoice_date` | `invoice_number` | `po_number` |
| `po_number` | `vehicle_number` | `item` |
| `supplier_name` | `supplier` | `received_quantity` |
| `buyer_name` | `recipient` | `vehicle_number` |
| `item` | `goods_description` | |
| `quantity` | | |
| `invoice_amount` | | |

Every field of a document type is always present in the output, with `null` when
no value was found.

## Input format

The extractor accepts the OCR module's JSON, plain text, or an `OCRDocument`.
`extraction/ocr_adapter.py` is the only place that knows the OCR payload's shape,
so the OCR contract can change without touching the extraction logic.

```json
{
  "document_id": "DOC-A-001",
  "document_type": "invoice",
  "text": "TAX INVOICE\nInvoice No: INV-2026-0417\n...",
  "confidence": 0.96,
  "pages": [{ "page": 1, "text": "...", "confidence": 0.96 }]
}
```

Recognised spellings:

- text: `text`, `full_text`, `raw_text`, `ocr_text`, `content`, or joined `pages`,
  `blocks`, `lines`, `words`, `segments`
- id: `document_id`, `doc_id`, `id`, `file_id`, `document_key`
- type: `document_type`, `doc_type`, `type`, `classification`, `category`
- confidence: `confidence`, `ocr_confidence`, `mean_confidence`, `score`, on
  either a 0–1 or a 0–100 scale

Only `text` (or something to build it from) is required.

## Output format

```json
{
  "document_id": "DOC-A-001",
  "document_type": "invoice",
  "document_type_confidence": 0.9,
  "extraction_status": "complete",
  "fields": {
    "invoice_number": {
      "value": "INV-2026-0417",
      "confidence": 0.87,
      "reason": null,
      "source_text": "Invoice No: INV-2026-0417"
    }
  },
  "warnings": [],
  "error": null
}
```

`extraction_status` is `complete` when every field has a value, `partial` when
some do, and `failed` when none do or the document could not be processed at all.
`source_text` is the OCR snippet a value came from, for review and audit.

Dates are normalised to `YYYY-MM-DD`, amounts and quantities to numbers, vehicle
numbers to upper case without separators. Everything else is returned exactly as
printed.

## Confidence scores

Every field carries a `confidence` between `0.0` and `1.0`. It is computed from
evidence the extractor can verify itself:

| Signal | Effect |
| --- | --- |
| Rules and model agree | highest base score (0.95) |
| Rules only | 0.88 |
| Model only, value found in the OCR text | 0.78 |
| Value fails its format check | × 0.55 |
| Field has no deterministic format to check | × 0.92 |
| Several different values found for one field | × 0.65 |
| Low OCR confidence for the page | scaled down toward 0.6 |
| Model's own confidence | used as a **ceiling** only |

The model's self reported confidence can lower a score but never raise one, so a
confidently worded but weakly evidenced answer is not reported as trusted. Scores
below `0.6` are flagged with the reason `low_confidence` for downstream review.

## Missing and unreadable fields

A field without a trustworthy value is returned as `null` with a reason:

| Reason | Meaning |
| --- | --- |
| `field_not_found` | the field is not present in the document |
| `unreadable` | the value is printed but OCR could not resolve it (`INV-12?4`) |
| `ambiguous` | a value was proposed that the OCR text does not support |
| `conflicting_values` | the document carries more than one value for the field |
| `invalid_format` | the value does not match the expected format |
| `low_confidence` | the value is reported but scored below the trust threshold |

`conflicting_values`, `invalid_format` and `low_confidence` keep the extracted
value and lower its confidence. `field_not_found`, `unreadable` and `ambiguous`
return `null`.

Nothing is ever guessed to fill a schema. Given `Invoice No: INV-12?4` the result
is `null` with reason `unreadable` — never `INV-1234`.

## Running extraction

```python
from extraction import extract_document

result = extract_document(ocr_json)          # type detected from the payload/text
result = extract_document(ocr_json, "grn")   # or stated by the caller
payload = result.to_dict()                   # JSON serialisable
```

For a long running service, keep one extractor so the provider client is reused:

```python
from extraction import DocumentExtractor

extractor = DocumentExtractor()
result = extractor.extract(ocr_json)

offline = DocumentExtractor(use_llm=False)   # deterministic rules only
```

## Running the tests

```bash
pytest tests/extraction
```

The tests run fully offline against the sample documents in
`tests/extraction/sample_documents/`; the provider is stubbed and no API key is
needed or used.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | — | Provider credentials. Without it, extraction runs on rules only. |
| `EXTRACTION_LLM_ENABLED` | `true` | Set to `false` to disable model assisted extraction. |
| `EXTRACTION_LLM_MODEL` | `gpt-4o-mini` | Model used for extraction. |
| `EXTRACTION_LLM_TIMEOUT` | `30` | Request timeout in seconds. |
| `EXTRACTION_LLM_MAX_RETRIES` | `2` | Provider retry attempts. |
| `EXTRACTION_LLM_TEMPERATURE` | `0.0` | Sampling temperature. |
| `OPENAI_BASE_URL` | — | Alternative provider endpoint. |

Credentials are read from the environment only. Never commit a `.env` file or
hard-code a key. Document text is not logged, and provider errors are reduced to
their error type before being reported.

To use a different provider, pass any object with a `complete_json` method to
`DocumentExtractor(llm_client=...)`; see `extraction/llm.py`.

## Examples

### Invoice

Input:

```json
{ "document_id": "DOC-A-001", "text": "TAX INVOICE\n\nSupplier: Meridian Steel Works Pvt Ltd\n\nBill To: Harbour Logistics Pvt Ltd\n\nInvoice No: INV-2026-0417\nInvoice Date: 10/09/2026\nPO Number: PO-88214\n\nItem: Hot Rolled Steel Coils 3mm\nQuantity: 120\n\nTotal Amount: 5,10,000.00\n" }
```

Output (abbreviated):

```json
{
  "document_type": "invoice",
  "extraction_status": "complete",
  "fields": {
    "invoice_number": { "value": "INV-2026-0417", "confidence": 0.87, "reason": null },
    "invoice_date": { "value": "2026-09-10", "confidence": 0.87, "reason": null },
    "po_number": { "value": "PO-88214", "confidence": 0.87, "reason": null },
    "supplier_name": { "value": "Meridian Steel Works Pvt Ltd", "confidence": 0.87, "reason": null },
    "buyer_name": { "value": "Harbour Logistics Pvt Ltd", "confidence": 0.87, "reason": null },
    "item": { "value": "Hot Rolled Steel Coils 3mm", "confidence": 0.87, "reason": null },
    "quantity": { "value": 120, "confidence": 0.87, "reason": null },
    "invoice_amount": { "value": 510000, "confidence": 0.87, "reason": null }
  }
}
```

With `Invoice No: INV-12?4` instead, that one field becomes:

```json
{ "value": null, "confidence": 0.25, "reason": "unreadable" }
```

### E-way bill

Input:

```json
{ "document_id": "DOC-D-004", "text": "GST E-WAY BILL\n\nE-Way Bill No: 3510 4472 8891\n\nInvoice No: INV-2026-0417\n\nConsignor: Meridian Steel Works Pvt Ltd\nConsignee: Harbour Logistics Pvt Ltd\n\nDescription of Goods: Hot Rolled Steel Coils 3mm\nVehicle No: MH12AB1234\n" }
```

Output (abbreviated):

```json
{
  "document_type": "eway_bill",
  "extraction_status": "complete",
  "fields": {
    "eway_bill_number": { "value": "351044728891", "confidence": 0.86, "reason": null },
    "invoice_number": { "value": "INV-2026-0417", "confidence": 0.86, "reason": null },
    "vehicle_number": { "value": "MH12AB1234", "confidence": 0.86, "reason": null },
    "supplier": { "value": "Meridian Steel Works Pvt Ltd", "confidence": 0.86, "reason": null },
    "recipient": { "value": "Harbour Logistics Pvt Ltd", "confidence": 0.86, "reason": null },
    "goods_description": { "value": "Hot Rolled Steel Coils 3mm", "confidence": 0.86, "reason": null }
  }
}
```

When two different consignees are printed, `recipient` keeps one of the printed
values and reports `"reason": "conflicting_values"` with a reduced confidence.

### GRN

Input:

```json
{ "document_id": "DOC-G-007", "text": "GOODS RECEIPT NOTE\n\nGRN No: GRN-2026-3391\n\nPO Number: PO-88214\n\nItem: Hot Rolled Steel Coils 3mm\nOrdered Quantity: 120\nReceived Quantity: 118\n\nVehicle No: MH12AB1234\n" }
```

Output (abbreviated):

```json
{
  "document_type": "grn",
  "extraction_status": "complete",
  "fields": {
    "grn_number": { "value": "GRN-2026-3391", "confidence": 0.86, "reason": null },
    "po_number": { "value": "PO-88214", "confidence": 0.86, "reason": null },
    "item": { "value": "Hot Rolled Steel Coils 3mm", "confidence": 0.86, "reason": null },
    "received_quantity": { "value": 118, "confidence": 0.86, "reason": null },
    "vehicle_number": { "value": "MH12AB1234", "confidence": 0.86, "reason": null }
  }
}
```

The ordered quantity of 120 is not mistaken for the received quantity of 118.

## Failure handling

| Situation | Result |
| --- | --- |
| Payload is not text or JSON | `failed`, `error: invalid_ocr_payload` |
| Empty OCR text | `failed`, `error: empty_ocr_text` |
| Document type cannot be determined | `failed`, `error: document_type_undetermined` |
| Unsupported document type requested | `failed`, `error: unsupported_document_type` |
| Provider unavailable | rules only, `warnings: [model_extraction_unavailable, rules_only_extraction]` |
| Provider timeout, API error, empty or malformed response | rules only, `warnings: [model_extraction_failed, rules_only_extraction]` |

No business data is ever fabricated on a failure path.

## Known limitations

- Rule based extraction needs a printed label (`Invoice No:`, `Bill To:`). For a
  stacked layout the label line must end with a separator. Documents without
  labels rely on the model, and score lower because the rules cannot confirm the
  value.
- Ambiguous numeric dates such as `05/06/2026` are read day-first, matching Indian
  trade document convention. There is no way to detect the exception from the
  document alone.
- Only the first line item is extracted. Multi-line item tables need a dedicated
  line-item model.
- The e-way bill check assumes the twelve digit GST portal format; other lengths
  are reported with `invalid_format` rather than rejected.
- Vehicle number validation covers standard state and Bharat series formats.
  Other registrations are kept and flagged, not discarded.
- OCR confidence is used per document, not per word, because the OCR payload does
  not yet carry word-level confidence.
