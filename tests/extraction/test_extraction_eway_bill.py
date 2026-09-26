"""E-way bill extraction behaviour."""

from __future__ import annotations

from extraction import DocumentType, ExtractionStatus, FieldReason, extract_document

EXPECTED_EWAY_BILL = {
    "eway_bill_number": "351044728891",
    "invoice_number": "INV-2026-0417",
    "vehicle_number": "MH12AB1234",
    "supplier": "Meridian Steel Works Pvt Ltd",
    "supplier_gstin": "27AABCS9012E1ZL",
    "recipient": "Harbour Logistics Pvt Ltd",
    "goods_description": "Hot Rolled Steel Coils 3mm",
}


def test_normal_eway_bill_extracts_every_field(sample):
    result = extract_document(sample("eway_bill_normal"))

    assert result.document_type is DocumentType.EWAY_BILL
    assert result.extraction_status is ExtractionStatus.COMPLETE
    assert {name: field.value for name, field in result.fields.items()} == EXPECTED_EWAY_BILL
    assert all(field.confidence > 0.6 for field in result.fields.values())


def test_page_only_payload_is_read(sample):
    payload = sample("eway_bill_normal")
    assert "text" not in payload

    result = extract_document(payload)

    assert result.document_id == "DOC-D-004"
    assert result.fields["eway_bill_number"].value == "351044728891"


def test_eway_bill_number_is_separated_from_the_invoice_number(sample):
    result = extract_document(sample("eway_bill_normal"))

    assert result.fields["eway_bill_number"].value != result.fields["invoice_number"].value
    assert result.fields["invoice_number"].value == "INV-2026-0417"


def test_missing_vehicle_number_is_reported(sample):
    result = extract_document(sample("eway_bill_missing_vehicle"))

    vehicle = result.fields["vehicle_number"]
    assert vehicle.value is None
    assert vehicle.confidence == 0.0
    assert vehicle.reason is FieldReason.FIELD_NOT_FOUND
    assert result.extraction_status is ExtractionStatus.PARTIAL


def test_alternative_ocr_key_names_are_supported(sample):
    payload = sample("eway_bill_missing_vehicle")
    page = payload["pages"][0]
    assert set(page) == {"page_number", "content", "confidence"}

    result = extract_document(payload)

    assert result.fields["supplier"].value == "Kaveri Polymers Ltd"


def test_conflicting_recipients_lower_confidence_without_inventing_a_value(sample):
    result = extract_document(sample("eway_bill_ambiguous_recipient"))

    recipient = result.fields["recipient"]
    assert recipient.reason is FieldReason.CONFLICTING_VALUES
    assert recipient.confidence < 0.8
    # The reported value is one of the two printed on the document.
    assert recipient.value in {"Harbour Logistics Pvt Ltd", "Sundara Metals LLP"}


def test_unconflicted_fields_keep_full_confidence_on_an_ambiguous_document(sample):
    result = extract_document(sample("eway_bill_ambiguous_recipient"))

    assert result.fields["supplier"].value == "Nilgiri Textiles Pvt Ltd"
    assert result.fields["supplier"].reason is None
    assert result.fields["supplier"].confidence > result.fields["recipient"].confidence


def test_short_eway_bill_number_is_flagged_but_kept():
    result = extract_document(
        "GST E-WAY BILL\n\nE-Way Bill No: 3510 4472\nConsignor: Acme Ltd\n"
        "Consignee: Beta Traders\nVehicle No: MH12AB1234\n"
    )

    number = result.fields["eway_bill_number"]
    assert number.value == "35104472"
    assert number.reason is FieldReason.INVALID_FORMAT
    assert number.confidence < 0.6


def test_vehicle_number_is_normalised_but_not_reinvented():
    result = extract_document(
        "GST E-WAY BILL\n\nE-Way Bill No: 3510 4472 8891\nVehicle No: MH 12 AB 1234\n"
    )

    vehicle = result.fields["vehicle_number"]
    assert vehicle.value == "MH12AB1234"
    assert vehicle.reason is None
    assert vehicle.source_text is not None
