"""Output contract, document type handling and invalid input handling."""

from __future__ import annotations

import json

import pytest

from extraction import (
    DocumentType,
    ExtractionResult,
    ExtractionStatus,
    FieldReason,
    extract_document,
    field_names_for,
)

DOCUMENT_SAMPLES = [
    ("invoice_normal", DocumentType.INVOICE),
    ("invoice_missing_po", DocumentType.INVOICE),
    ("invoice_unreadable_number", DocumentType.INVOICE),
    ("eway_bill_normal", DocumentType.EWAY_BILL),
    ("eway_bill_missing_vehicle", DocumentType.EWAY_BILL),
    ("eway_bill_ambiguous_recipient", DocumentType.EWAY_BILL),
    ("grn_normal", DocumentType.GRN),
    ("grn_missing_po", DocumentType.GRN),
    ("grn_unreadable_vehicle", DocumentType.GRN),
]


@pytest.mark.parametrize("name, expected_type", DOCUMENT_SAMPLES)
def test_every_sample_returns_the_full_field_set(sample, name, expected_type):
    result = extract_document(sample(name))

    assert result.document_type is expected_type
    assert tuple(result.fields) == field_names_for(expected_type)


@pytest.mark.parametrize("name, expected_type", DOCUMENT_SAMPLES)
def test_every_field_has_a_confidence_within_range(sample, name, expected_type):
    result = extract_document(sample(name))

    for field_name, field in result.fields.items():
        assert isinstance(field.confidence, float), field_name
        assert 0.0 <= field.confidence <= 1.0, field_name


@pytest.mark.parametrize("name, expected_type", DOCUMENT_SAMPLES)
def test_missing_values_always_carry_a_reason(sample, name, expected_type):
    result = extract_document(sample(name))

    for field_name, field in result.fields.items():
        if field.value is None:
            assert field.reason is not None, field_name
            assert isinstance(field.reason, FieldReason), field_name


@pytest.mark.parametrize("name, expected_type", DOCUMENT_SAMPLES)
def test_result_is_json_serialisable_and_round_trips(sample, name, expected_type):
    result = extract_document(sample(name))

    payload = json.loads(json.dumps(result.to_dict()))

    assert payload["document_type"] == expected_type.value
    assert payload["extraction_status"] in {status.value for status in ExtractionStatus}
    for field in payload["fields"].values():
        assert set(field) == {"value", "confidence", "reason", "source_text"}
    assert ExtractionResult.model_validate(payload) == result


def test_empty_ocr_text_fails_without_fabricating_fields(sample):
    result = extract_document(sample("empty_ocr"))

    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.error == "empty_ocr_text"
    assert result.fields == {}
    assert result.document_id == "DOC-J-010"


def test_unrecognisable_document_type_fails_safely():
    result = extract_document("Delivery challan for internal stock movement, no identifiers.")

    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.error == "document_type_undetermined"
    assert result.fields == {}


@pytest.mark.parametrize("payload", [None, 42, ["Invoice No: INV-1"], object()])
def test_unsupported_payload_types_are_rejected(payload):
    result = extract_document(payload)

    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.error == "invalid_ocr_payload"


@pytest.mark.parametrize("payload", ["", "   ", {"text": ""}, {}])
def test_blank_payloads_report_empty_ocr(payload):
    result = extract_document(payload)

    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.error == "empty_ocr_text"


def test_caller_supplied_document_type_overrides_detection(sample):
    payload = sample("grn_normal")

    result = extract_document(payload, document_type=DocumentType.INVOICE)

    assert result.document_type is DocumentType.INVOICE
    assert tuple(result.fields) == field_names_for(DocumentType.INVOICE)


def test_document_type_accepts_upstream_labels(sample):
    result = extract_document(sample("eway_bill_normal"), document_type="e-way bill")

    assert result.document_type is DocumentType.EWAY_BILL


def test_unsupported_document_type_is_rejected(sample):
    result = extract_document(sample("invoice_normal"), document_type="packing_list")

    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.error == "unsupported_document_type"
    assert result.fields == {}


def test_status_reflects_how_much_was_extracted(sample):
    complete = extract_document(sample("invoice_normal"))
    partial = extract_document(sample("invoice_missing_po"))

    assert complete.extraction_status is ExtractionStatus.COMPLETE
    assert partial.extraction_status is ExtractionStatus.PARTIAL


def test_source_text_is_limited_to_the_matched_snippet(sample):
    result = extract_document(sample("invoice_normal"))

    source_text = result.fields["invoice_number"].source_text
    assert source_text == "Invoice No: INV-2026-0417"
    assert "GSTIN" not in source_text
