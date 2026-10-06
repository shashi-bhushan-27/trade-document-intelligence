"""Prompts and response schemas for model driven extraction.

Prompt text is kept out of the extraction logic so it can be reviewed and tuned
without touching the pipeline. The instructions are deliberately strict: the
model is a reader of the supplied OCR text, not a source of knowledge about the
document.
"""

from __future__ import annotations

from typing import Any

from extraction.schemas import DocumentType, field_names_for

MAX_OCR_CHARS = 20_000

SYSTEM_PROMPT = """You extract structured fields from OCR text of trade documents.

Rules:
1. Extract only what is present in the OCR text supplied in the user message.
2. Never invent, infer or complete a value. You have no knowledge of this document beyond the supplied text.
3. If a value is absent, return null for that field. An absent value is a correct answer.
4. Copy values exactly as printed, including prefixes, separators and leading zeros.
5. Do not silently correct uncertain text. If characters are unresolved (for example "INV-12?4"), return null and report the reason "unreadable".
6. Keep similar fields apart. An invoice number, a purchase order number, an e-way bill number and a GRN number are different fields, and a supplier is not a buyer.
7. Report a confidence between 0.0 and 1.0 for every field, reflecting how clearly the document states the value.
8. When a value is missing or untrusted, set "reason" to one of: field_not_found, unreadable, ambiguous, conflicting_values, invalid_format, low_confidence. Otherwise set it to null.
9. Return only JSON matching the requested schema exactly, with every field present.

The OCR text preserves the page layout: runs of spaces separate columns. In a table-style header row, each value sits directly beneath its own column heading on the following line, so match values to headings by column position, not by order."""

_FIELD_GUIDANCE: dict[DocumentType, tuple[tuple[str, str], ...]] = {
    DocumentType.INVOICE: (
        (
            "invoice_number",
            "the invoice's own number (under 'Invoice No.'); never the purchase order number, the "
            "e-way bill number (which is always exactly 12 digits) or the IRN / acknowledgement number",
        ),
        ("invoice_date", "the date the invoice was issued, as printed"),
        (
            "po_number",
            "the buyer's purchase order number ('Buyer's Order No.' / 'PO No.'), only if printed; "
            "not a 'Reference No.'",
        ),
        (
            "supplier_name",
            "the legal name of the party issuing the invoice (seller/consignor). On many Indian "
            "invoices this is the unlabelled company block at the top of the page, printed before "
            "the consignee and buyer blocks",
        ),
        (
            "supplier_gstin",
            "the 15-character GSTIN printed inside the supplier's own block (usually the first "
            "GSTIN on the page), not the consignee's or buyer's GSTIN",
        ),
        (
            "buyer_name",
            "the legal name of the party billed ('Buyer' / 'Bill to'); if a separate consignee "
            "('Ship to') is also printed, that is a different party - do not use it here",
        ),
        ("item", "the description of the goods invoiced; the first line item if several"),
        ("quantity", "the quantity invoiced, as a number without units"),
        (
            "invoice_amount",
            "the total payable amount including tax (the final grand total), as a number without "
            "currency symbols; not a total quantity",
        ),
    ),
    DocumentType.EWAY_BILL: (
        ("eway_bill_number", "the e-way bill number issued by the portal, usually twelve digits"),
        (
            "invoice_number",
            "the invoice or document number the e-way bill refers to - the number only, without "
            "a document-type prefix such as 'Tax Invoice -'",
        ),
        ("vehicle_number", "the vehicle registration number carrying the consignment"),
        ("supplier", "the consignor / party the goods are dispatched from"),
        ("supplier_gstin", "the supplier's 15-character GST identification number (GSTIN), as printed"),
        ("recipient", "the consignee / party the goods are delivered to"),
        ("goods_description", "the description of the goods being moved"),
    ),
    DocumentType.GRN: (
        ("grn_number", "the goods receipt note number, not the purchase order number"),
        ("po_number", "the purchase order the goods were received against"),
        ("item", "the description of the goods received"),
        (
            "received_quantity",
            "the number of items / units actually received, as a number without units; null if "
            "the note only records a weight. Never a rate, price or amount (in '31180 kgs @ 27.15', "
            "27.15 is a rate per kg)",
        ),
        (
            "received_weight",
            "the weight actually received in kilograms, as a number without units, only if a "
            "weight is printed (e.g. 'Actual weight received')",
        ),
        ("vehicle_number", "the vehicle registration number that delivered the goods"),
    ),
    DocumentType.WEIGHBRIDGE: (
        ("slip_number", "the weighment slip / RST / ticket number"),
        ("vehicle_number", "the registration number of the vehicle weighed"),
        ("material", "the material or commodity weighed, only if printed"),
        ("gross_weight", "the gross (loaded) weight in kilograms, as a number without units"),
        ("tare_weight", "the tare (empty vehicle) weight in kilograms, as a number without units"),
        ("net_weight", "the net weight (gross minus tare) in kilograms, as a number without units"),
        ("weighment_date", "the date of weighment, as printed"),
    ),
}

_DOCUMENT_LABELS = {
    DocumentType.INVOICE: "invoice",
    DocumentType.EWAY_BILL: "GST e-way bill",
    DocumentType.GRN: "goods receipt note (GRN)",
    DocumentType.WEIGHBRIDGE: "weighbridge receipt (weighment slip)",
}


def field_guidance(document_type: DocumentType) -> tuple[tuple[str, str], ...]:
    """Return the per-field instructions for a document type."""
    return _FIELD_GUIDANCE[document_type]


def schema_name_for(document_type: DocumentType) -> str:
    """Return the JSON schema name sent to the provider."""
    return f"{document_type.value}_extraction"


PRINTED_FIELDS_KEY = "printed_fields"
LINE_ITEMS_KEY = "line_items"
LINE_ITEM_COLUMNS = ("description", "hsn_code", "quantity", "unit", "rate", "amount")

_NULLABLE_STRING = {"type": ["string", "null"]}
_CONFIDENCE = {"type": "number", "minimum": 0.0, "maximum": 1.0}

PRINTED_FIELDS_INSTRUCTION = """- printed_fields: go through the whole document top to bottom and list every label and value printed on it, in reading order. Cover every part: the issuer's name and address, each party's block (name, address, GSTIN, PAN, state), every box of a details grid, totals, tax lines, bank details. Set "section" to the document's own heading the field sits under (e.g. "Consignee (Ship to)", "1. E-WAY BILL Details"), or null if none. Copy each label and value exactly as printed; for an unlabelled block such as the issuer's name and address at the top, use a short plain label ("Name", "Address"). In a grid of boxes (common on the right-hand side of invoices) each box prints its label at the top and its value, if any, underneath - often a line or two lower, with other boxes' text in between on the same lines. Pair each value with its own box's label (e.g. a box labelled "Dispatched through" with "By Road" under it) and list every box, with a null value when it is empty. Include fields you already returned above. Leave out the document's title, the items table (its column headings and its rows - rows go in line_items) and text that is neither a label nor a value (footers, declarations, signatures)."""

LINE_ITEMS_INSTRUCTION = """- line_items: one entry per row of the goods / items table, in order, values exactly as printed: description, HSN / SAC code, quantity, unit, rate and amount. Use null for a column the row doesn't have. Leave out total and tax rows. Return an empty list if the document has no items table."""

DOCUMENT_CONTENT_INSTRUCTIONS = (
    "Also return the whole document, in its own layout:\n\n"
    + PRINTED_FIELDS_INSTRUCTION
    + "\n"
    + LINE_ITEMS_INSTRUCTION
)

_PRINTED_FIELDS_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["section", "label", "value", "confidence"],
        "properties": {
            "section": _NULLABLE_STRING,
            "label": {"type": "string"},
            "value": _NULLABLE_STRING,
            "confidence": _CONFIDENCE,
        },
    },
}


_LINE_ITEMS_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "additionalProperties": False,
        "required": [*LINE_ITEM_COLUMNS, "confidence"],
        "properties": {
            **{column: _NULLABLE_STRING for column in LINE_ITEM_COLUMNS},
            "confidence": _CONFIDENCE,
        },
    },
}


def build_printed_fields_schema() -> dict[str, Any]:
    """Schema for the separate listing request: the printed fields, and the
    item rows as a second opinion (the main call's open model sometimes
    returns none - about 1 run in 5 on a real invoice)."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [PRINTED_FIELDS_KEY, LINE_ITEMS_KEY],
        "properties": {PRINTED_FIELDS_KEY: _PRINTED_FIELDS_SCHEMA, LINE_ITEMS_KEY: _LINE_ITEMS_SCHEMA},
    }


def build_printed_fields_messages(document_type: DocumentType, ocr_text: str) -> list[dict[str, str]]:
    """Ask for every printed label/value and every item row - the separate,
    thorough listing done by a second model (see
    extractor.DocumentExtractor._document_listing)."""
    text = ocr_text[:MAX_OCR_CHARS]
    truncated = "\n[text truncated]" if len(ocr_text) > MAX_OCR_CHARS else ""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Document type: {_DOCUMENT_LABELS[document_type]}.\n\n"
                "Return the whole document, in its own layout:\n\n"
                f"{PRINTED_FIELDS_INSTRUCTION.replace(' Include fields you already returned above.', '')}\n"
                f"{LINE_ITEMS_INSTRUCTION}\n\n"
                f"OCR text:\n\"\"\"\n{text}{truncated}\n\"\"\""
            ),
        },
    ]


def build_response_schema(document_type: DocumentType) -> dict[str, Any]:
    """Build a strict JSON schema for the model response.

    Values are requested as strings so the document's own formatting survives the
    round trip. Typing and normalisation happen in :mod:`extraction.validation`.
    Besides the per-type key fields, the response carries every printed field
    and every line item (see DOCUMENT_CONTENT_INSTRUCTIONS) - one call per
    document, in a shape strict-mode decoders accept.
    """
    properties: dict[str, Any] = {
        name: {
            "type": "object",
            "additionalProperties": False,
            "required": ["value", "confidence", "reason"],
            "properties": {
                "value": {
                    "type": ["string", "null"],
                    "description": "Value exactly as printed, or null when absent.",
                },
                "confidence": _CONFIDENCE,
                "reason": {"type": ["string", "null"]},
            },
        }
        for name in field_names_for(document_type)
    }
    properties[PRINTED_FIELDS_KEY] = _PRINTED_FIELDS_SCHEMA
    properties[LINE_ITEMS_KEY] = _LINE_ITEMS_SCHEMA
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def build_user_prompt(document_type: DocumentType, ocr_text: str) -> str:
    """Build the user message containing the field list and the OCR text."""
    fields = "\n".join(
        f"- {name}: {guidance}" for name, guidance in field_guidance(document_type)
    )
    text = ocr_text[:MAX_OCR_CHARS]
    truncated = "\n[text truncated]" if len(ocr_text) > MAX_OCR_CHARS else ""
    return (
        f"Document type: {_DOCUMENT_LABELS[document_type]}.\n\n"
        f"Extract these fields:\n{fields}\n\n"
        "Return null for any field not present in the OCR text below.\n\n"
        f"{DOCUMENT_CONTENT_INSTRUCTIONS}\n\n"
        f"OCR text:\n\"\"\"\n{text}{truncated}\n\"\"\""
    )


def build_messages(document_type: DocumentType, ocr_text: str) -> list[dict[str, str]]:
    """Build the provider agnostic chat messages for an extraction request."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(document_type, ocr_text)},
    ]
