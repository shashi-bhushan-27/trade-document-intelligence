"""GRN extraction behaviour."""

from __future__ import annotations

import json

from extraction import DocumentType, ExtractionStatus, FieldReason, extract_document

EXPECTED_GRN = {
    "grn_number": "GRN-2026-3391",
    "po_number": "PO-88214",
    "item": "Hot Rolled Steel Coils 3mm",
    "received_quantity": 118,
    "received_weight": 5900,
    "vehicle_number": "MH12AB1234",
}


def test_normal_grn_extracts_every_field(sample):
    result = extract_document(sample("grn_normal"))

    assert result.document_type is DocumentType.GRN
    assert result.extraction_status is ExtractionStatus.COMPLETE
    assert {name: field.value for name, field in result.fields.items()} == EXPECTED_GRN


def test_received_quantity_is_not_the_ordered_quantity(sample):
    payload = sample("grn_normal")
    assert "Ordered Quantity: 120" in payload["text"]

    result = extract_document(payload)

    assert result.fields["received_quantity"].value == 118


def test_grn_number_is_separated_from_the_po_number(sample):
    result = extract_document(sample("grn_normal"))

    assert result.fields["grn_number"].value == "GRN-2026-3391"
    assert result.fields["po_number"].value == "PO-88214"


def test_missing_po_number_is_reported(sample):
    result = extract_document(sample("grn_missing_po"))

    po_number = result.fields["po_number"]
    assert po_number.value is None
    assert po_number.confidence == 0.0
    assert po_number.reason is FieldReason.FIELD_NOT_FOUND
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert result.fields["grn_number"].value == "GRN-2026-3404"


def test_unreadable_vehicle_number_is_not_completed(sample):
    result = extract_document(sample("grn_unreadable_vehicle"))

    vehicle = result.fields["vehicle_number"]
    assert vehicle.value is None
    assert vehicle.reason is FieldReason.UNREADABLE
    assert 0.0 < vehicle.confidence <= 0.3
    # A plausible registration must not be substituted for the unreadable one.
    assert "MH12AB1234" not in json.dumps(result.to_dict())


def test_readable_fields_survive_an_unreadable_neighbour(sample):
    result = extract_document(sample("grn_unreadable_vehicle"))

    assert result.fields["grn_number"].value == "GRN-2026-3418"
    assert result.fields["received_quantity"].value == 300
    assert result.extraction_status is ExtractionStatus.PARTIAL
