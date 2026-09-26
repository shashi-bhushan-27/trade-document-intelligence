"""Document- and field-level OCR confidence (backend/ocr_confidence.py)."""

from __future__ import annotations

from backend.ocr_confidence import document_summary, field_ocr, locate_field

TEXT = (
    " Siddhi Trade Solutions            Invoice No.   Dated\n"
    " Phone 6497 2210                   STS/25-26/8   8-Apr-25\n"
    "        Total   298.000 Qtl    33,32,385.00\n"
)


def confidences(text, low=None):
    """1.0 for every read character, None for whitespace; `low` overrides."""
    values = [None if ch.isspace() else 1.0 for ch in text]
    for index, value in (low or {}).items():
        values[index] = value
    return values


def test_amount_is_found_as_printed_with_grouping():
    start, end = locate_field(TEXT, 3332385)
    assert TEXT[start:end] == "33,32,385.00"


def test_iso_date_is_found_in_its_printed_form():
    start, end = locate_field(TEXT, "2025-04-08")
    assert TEXT[start:end] == "8-Apr-25"


def test_multi_word_values_match_across_layout_spacing():
    start, end = locate_field(TEXT, "Siddhi Trade Solutions")
    assert TEXT[start:end] == "Siddhi Trade Solutions"


def test_identifiers_printed_with_inner_spacing_are_found():
    text = "From\n  GSTIN : 09AAK  CB238  4F1ZK\n  Vehicle No : TS03T 4192\n"

    start, end = locate_field(text, "09AAKCB2384F1ZK")
    assert text[start:end] == "09AAK  CB238  4F1ZK"
    start, end = locate_field(text, "TS03T4192")
    assert text[start:end] == "TS03T 4192"


def test_a_number_is_not_found_inside_a_longer_number():
    # "6497" contains "649", which is not a match.
    assert locate_field(TEXT, 649) is None


def test_very_short_values_are_only_located_within_rule_evidence():
    text = "1) Flush Tank   1 set\nQuantity: 1\n"

    assert locate_field(text, 1) is None
    start, end = locate_field(text, 1, source_text="Quantity: 1")
    assert (start, end) == (text.rindex("1"), text.rindex("1") + 1)


def test_the_rule_evidence_region_is_searched_first():
    text = "Ref: 118 units\nReceived Quantity: 118\n"
    start, _ = locate_field(text, 118, source_text="Received Quantity: 118")
    assert start == text.index("Received") + len("Received Quantity: ")


def test_field_confidence_reports_mean_and_weakest_character():
    index = TEXT.index("STS/25-26/8")
    values = confidences(TEXT, {index + 4: 0.41})

    ocr = field_ocr(TEXT, values, "STS/25-26/8")

    assert ocr["min_char_confidence"] == 0.41
    assert 0.41 < ocr["confidence"] < 1.0
    assert ocr["span"] == [index, index + len("STS/25-26/8")]


def test_values_not_in_the_ocr_text_have_no_ocr_confidence():
    assert field_ocr(TEXT, confidences(TEXT), "BVC Logistics Pvt Ltd") is None


def test_misaligned_confidences_are_ignored_rather_than_misread():
    assert field_ocr(TEXT, [1.0, 1.0], "STS/25-26/8") is None


def test_document_summary_is_character_weighted():
    summary = document_summary("AB CD", [1.0, 0.5, None, 1.0, 0.8])

    assert summary["characters_read"] == 4
    assert summary["char_confidence"] == 0.825
    assert summary["low_confidence_char_ratio"] == 0.5
    assert document_summary("  ", [None, None])["char_confidence"] is None


def test_doubtful_word_gaps_are_not_counted():
    # The recognizer scored the space between the words at 0.4.
    text = "BVC LOGISTICS"
    values = [1.0] * len(text)
    values[3] = 0.4

    assert field_ocr(text, values, "BVC LOGISTICS")["min_char_confidence"] == 1.0
    assert document_summary(text, values)["low_confidence_char_ratio"] == 0.0
