"""Deterministic validation, normalisation and document type detection."""

from __future__ import annotations

import pytest

from extraction.confidence import EvidenceSource, score_field
from extraction.field_rules import is_supported_by_text
from extraction.ocr_adapter import coerce_document_type, detect_document_type, to_ocr_document
from extraction.schemas import DocumentType
from extraction.validation import (
    ValueKind,
    is_valid_eway_number,
    is_valid_vehicle_number,
    looks_unreadable,
    normalize_vehicle_number,
    parse_date,
    parse_number,
    validate,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("10/09/2026", "2026-09-10"),
        ("02-09-2026", "2026-09-02"),
        ("2026-09-10", "2026-09-10"),
        ("18 Aug 2026", "2026-08-18"),
        ("5-Jan-26", "2026-01-05"),
    ],
)
def test_dates_are_normalised_to_iso(raw, expected):
    assert parse_date(raw) == expected


@pytest.mark.parametrize("raw", ["not a date", "", "13/13/2026"])
def test_unparseable_dates_are_rejected(raw):
    assert parse_date(raw) is None


def test_invalid_date_keeps_its_printed_value_and_is_flagged():
    result = validate(ValueKind.DATE, "31/02/2026")

    assert result.value == "31/02/2026"
    assert result.format_valid is False


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("5,10,000.00", 510000),
        ("1,980.50", 1980.5),
        ("120", 120),
        ("120 PCS", 120),
        ("INR 89,100.00", 89100),
        ("Rs. 2,500", 2500),
    ],
)
def test_numbers_and_amounts_are_parsed(raw, expected):
    assert parse_number(raw) == expected


@pytest.mark.parametrize("raw", ["twelve", "", "-"])
def test_unparseable_numbers_are_rejected(raw):
    assert parse_number(raw) is None


def test_unparseable_amount_is_kept_and_flagged():
    result = validate(ValueKind.AMOUNT, "approximately ten lakh")

    assert result.value == "approximately ten lakh"
    assert result.format_valid is False


@pytest.mark.parametrize(
    "raw, expected",
    [("MH 12 AB 1234", "MH12AB1234"), ("mh-12-ab-1234", "MH12AB1234"), ("KA05MN7788", "KA05MN7788")],
)
def test_vehicle_numbers_are_normalised(raw, expected):
    assert normalize_vehicle_number(raw) == expected


@pytest.mark.parametrize(
    "raw", ["MH12AB1234", "MH 12 AB 1234", "DL1CAB1234", "KA05M1234", "22BH1234AA", "TN09CD4521"]
)
def test_valid_indian_registrations_are_accepted(raw):
    assert is_valid_vehicle_number(raw) is True


@pytest.mark.parametrize("raw", ["NOT-A-PLATE", "1234"])
def test_unusual_registrations_are_flagged_but_preserved(raw):
    result = validate(ValueKind.VEHICLE, raw)

    assert result.format_valid is False
    assert result.value == normalize_vehicle_number(raw)


@pytest.mark.parametrize("raw, expected", [("351044728891", True), ("3510 4472 8891", True), ("35104472", False), ("35104472889X", False)])
def test_eway_bill_numbers_are_checked_for_twelve_digits(raw, expected):
    assert is_valid_eway_number(raw) is expected


@pytest.mark.parametrize("raw, expected", [("INV-12?4", True), ("MH12A?1234", True), ("INV-1234", False)])
def test_unresolved_glyphs_are_detected(raw, expected):
    assert looks_unreadable(raw) is expected


@pytest.mark.parametrize(
    "kind, value, text, expected",
    [
        (ValueKind.IDENTIFIER, "INV-2026-0417", "Invoice No: INV-2026-0417", True),
        (ValueKind.IDENTIFIER, "INV-9999", "Invoice No: INV-2026-0417", False),
        (ValueKind.DATE, "2026-09-10", "Invoice Date: 10/09/2026", True),
        (ValueKind.DATE, "2026-01-01", "Invoice Date: 10/09/2026", False),
        (ValueKind.AMOUNT, "510000", "Total Amount: 5,10,000.00", True),
        (ValueKind.AMOUNT, "999", "Total Amount: 5,10,000.00", False),
        (ValueKind.VEHICLE, "MH12AB1234", "Vehicle No: MH 12 AB 1234", True),
        (ValueKind.TEXT, "Meridian Steel Works", "Supplier: Meridian Steel Works Pvt Ltd", True),
        (ValueKind.TEXT, "Globex Trading Company", "Supplier: Meridian Steel Works Pvt Ltd", False),
    ],
)
def test_values_are_checked_against_the_ocr_text(kind, value, text, expected):
    assert is_supported_by_text(kind, value, text) is expected


@pytest.mark.parametrize(
    "name, expected",
    [
        ("invoice_normal", DocumentType.INVOICE),
        ("eway_bill_normal", DocumentType.EWAY_BILL),
        ("grn_normal", DocumentType.GRN),
    ],
)
def test_document_type_detection(sample, name, expected):
    payload = sample(name)
    document = to_ocr_document(payload)

    detected, confidence = detect_document_type(document.text)

    assert detected is expected
    assert 0.0 < confidence <= 0.9


def test_document_type_detection_gives_up_on_unrelated_text():
    assert detect_document_type("Weekly stock movement summary") == (None, 0.0)
    assert detect_document_type("") == (None, 0.0)


@pytest.mark.parametrize(
    "label, expected",
    [
        ("invoice", DocumentType.INVOICE),
        ("Tax Invoice", DocumentType.INVOICE),
        ("e-way bill", DocumentType.EWAY_BILL),
        ("EWB", DocumentType.EWAY_BILL),
        ("goods_receipt_note", DocumentType.GRN),
        ("packing list", None),
        (None, None),
    ],
)
def test_upstream_type_labels_are_mapped(label, expected):
    assert coerce_document_type(label) is expected


def test_ocr_confidence_on_a_percentage_scale_is_normalised():
    document = to_ocr_document({"text": "Invoice No: INV-1", "confidence": 92})

    assert document.confidence == pytest.approx(0.92)


def test_page_text_is_joined_when_no_document_text_is_supplied():
    document = to_ocr_document(
        {"pages": [{"page": 1, "text": "Invoice No: INV-1"}, {"page": 2, "text": "Total: 100"}]}
    )

    assert "INV-1" in document.text
    assert "Total: 100" in document.text


def test_block_level_ocr_output_is_joined():
    document = to_ocr_document(
        {"blocks": [{"text": "Invoice No: INV-1"}, {"text": "Total Amount: 100"}]}
    )

    assert "INV-1" in document.text


def test_model_confidence_can_only_lower_a_score():
    baseline = score_field(source=EvidenceSource.RULE_AND_MODEL, format_valid=True)
    confident = score_field(
        source=EvidenceSource.RULE_AND_MODEL, format_valid=True, model_confidence=1.0
    )
    hesitant = score_field(
        source=EvidenceSource.RULE_AND_MODEL, format_valid=True, model_confidence=0.2
    )

    assert confident == baseline
    assert hesitant < baseline


def test_conflicting_and_invalid_values_reduce_the_score():
    clean = score_field(source=EvidenceSource.RULE, format_valid=True)

    assert score_field(source=EvidenceSource.RULE, format_valid=True, conflicting=True) < clean
    assert score_field(source=EvidenceSource.RULE, format_valid=False) < clean
    assert score_field(source=EvidenceSource.RULE, format_valid=True, ocr_confidence=0.4) < clean
    assert score_field(source=EvidenceSource.NONE, format_valid=None) == 0.0
