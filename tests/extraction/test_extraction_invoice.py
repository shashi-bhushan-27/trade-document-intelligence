"""Invoice extraction behaviour."""

from __future__ import annotations

import json

from extraction import DocumentType, ExtractionStatus, FieldReason, extract_document

EXPECTED_INVOICE = {
    "invoice_number": "INV-2026-0417",
    "invoice_date": "2026-09-10",
    "po_number": "PO-88214",
    "supplier_name": "Meridian Steel Works Pvt Ltd",
    "supplier_gstin": "27AABCM1234K1ZM",
    "buyer_name": "Harbour Logistics Pvt Ltd",
    "item": "Hot Rolled Steel Coils 3mm",
    "quantity": 120,
    "invoice_amount": 510000,
}


def test_normal_invoice_extracts_every_field(sample):
    result = extract_document(sample("invoice_normal"))

    assert result.document_type is DocumentType.INVOICE
    assert result.extraction_status is ExtractionStatus.COMPLETE
    assert {name: field.value for name, field in result.fields.items()} == EXPECTED_INVOICE


def test_document_type_is_detected_when_not_supplied(sample):
    payload = sample("invoice_normal")
    assert "document_type" not in payload

    result = extract_document(payload)

    assert result.document_type is DocumentType.INVOICE
    assert result.document_type_confidence > 0.5


def test_every_invoice_field_carries_a_valid_confidence(sample):
    result = extract_document(sample("invoice_normal"))

    for name, field in result.fields.items():
        assert 0.0 <= field.confidence <= 1.0, name
        assert field.confidence > 0.6, name
        assert field.reason is None, name


def test_missing_po_number_is_reported_not_invented(sample):
    result = extract_document(sample("invoice_missing_po"))

    po_number = result.fields["po_number"]
    assert po_number.value is None
    assert po_number.confidence == 0.0
    assert po_number.reason is FieldReason.FIELD_NOT_FOUND

    # The rest of the document is still extracted.
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert result.fields["invoice_number"].value == "KP/2026/1184"
    assert result.fields["invoice_amount"].value == 89100


def test_upstream_document_type_is_honoured(sample):
    payload = sample("invoice_missing_po")
    assert payload["document_type"] == "invoice"

    result = extract_document(payload)

    assert result.document_type is DocumentType.INVOICE
    assert result.document_type_confidence == 1.0


def test_unreadable_invoice_number_is_not_guessed(sample):
    result = extract_document(sample("invoice_unreadable_number"))

    invoice_number = result.fields["invoice_number"]
    assert invoice_number.value is None
    assert invoice_number.reason is FieldReason.UNREADABLE
    assert 0.0 < invoice_number.confidence <= 0.3

    # The obvious "correction" of INV-12?4 must never appear in the output.
    assert "INV-1234" not in json.dumps(result.to_dict())


def test_poor_quality_ocr_lowers_confidence(sample):
    clean = extract_document(sample("invoice_normal"))
    noisy = extract_document(sample("invoice_unreadable_number"))

    assert noisy.fields["invoice_date"].value == "2026-08-18"
    assert noisy.fields["invoice_date"].confidence < clean.fields["invoice_date"].confidence


def test_absent_buyer_name_does_not_borrow_the_supplier(sample):
    result = extract_document(sample("invoice_unreadable_number"))

    assert result.fields["supplier_name"].value == "Nilgiri Textiles Pvt Ltd"
    assert result.fields["buyer_name"].value is None
    assert result.fields["buyer_name"].reason is FieldReason.FIELD_NOT_FOUND


def test_amount_and_quantity_are_returned_as_numbers(sample):
    result = extract_document(sample("invoice_normal"))

    assert isinstance(result.fields["quantity"].value, (int, float))
    assert isinstance(result.fields["invoice_amount"].value, (int, float))


def test_supplier_gstin_is_distinguished_from_the_buyers(sample):
    # invoice_normal prints a bare "GSTIN:" for both parties; the supplier's
    # must be the one attached to the field, not flagged as conflicting.
    result = extract_document(sample("invoice_normal"))

    gstin = result.fields["supplier_gstin"]
    assert gstin.value == "27AABCM1234K1ZM"
    assert gstin.reason is None


def test_gstin_with_a_bad_check_digit_is_flagged_not_rejected():
    # The rules only ground a value against the OCR text; format/checksum
    # validity is a separate, lower-confidence signal rather than a reason
    # to drop the value outright (OCR noise on one character is common).
    result = extract_document(
        "TAX INVOICE\n\nSupplier: Acme Exports\nGSTIN: 27AABCM1234K1Z9\n"
        "Invoice No: INV-99\nTotal Amount: 500.00\n"
    )

    gstin = result.fields["supplier_gstin"]
    assert gstin.value == "27AABCM1234K1Z9"
    assert gstin.reason is FieldReason.INVALID_FORMAT
    assert gstin.confidence < 0.6


def test_plain_text_input_is_accepted():
    result = extract_document(
        "TAX INVOICE\n\nInvoice No: INV-77\nInvoice Date: 01/02/2026\n"
        "Supplier: Acme Exports\nTotal Amount: 1,250.00\n"
    )

    assert result.document_type is DocumentType.INVOICE
    assert result.fields["invoice_number"].value == "INV-77"
    assert result.fields["invoice_date"].value == "2026-02-01"
    assert result.fields["invoice_amount"].value == 1250
