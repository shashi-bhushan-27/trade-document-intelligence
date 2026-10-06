"""Printed fields and line items from the model's answer: grounding in the
OCR text, and clean-up. The OCR text is the real invoice's (trimmed)."""

from __future__ import annotations

from extraction.document_content import is_grounded, resolve_line_items, resolve_printed_fields

OCR_TEXT = """\
 Siddhi Trade Solutions                             Invoice No.  e-Way Bill No.  Dated
 A35/2 Bhagwati Villa                               STS/25-26/8  721517232127  8-Apr-25
 Vishwa Mitra Marg                                  Delivery Note
 Jaipur - 302019
 GSTIN/UIN: 08ACJFS4768A1ZY                         Reference No. & Date.  Other References
 Buyer's Order No.      Dated
 1  Guar Split-80Kg                                071390    64.000 Qtl  10,650.00  Qtl  6,81,600.00
                                        IGST @5%                             5  %    1,58,685.00
 eWay Bill No: 4915 5541 3522
"""


def test_values_are_grounded_however_formatted():
    assert is_grounded("STS/25-26/8", OCR_TEXT)
    assert is_grounded("681600", OCR_TEXT)  # printed "6,81,600.00"
    assert is_grounded("491555413522", OCR_TEXT)  # printed with spaces
    assert not is_grounded("RJ14AB1234", OCR_TEXT)


def test_multi_line_value_is_grounded_line_by_line():
    # The address lines are interleaved with the right-hand column's text.
    assert is_grounded("A35/2 Bhagwati Villa, Vishwa Mitra Marg, Jaipur - 302019", OCR_TEXT)
    assert is_grounded("A35/2 Bhagwati Villa\nVishwa Mitra Marg", OCR_TEXT)
    assert not is_grounded("A35/2 Bhagwati Villa, Invented Street Nagpur Maharashtra", OCR_TEXT)


def test_a_number_must_be_printed_as_that_number():
    # "999" and "654" are printed, "12,999,654" isn't.
    text = "Amount 999.00   Weight 654 kg   Total 12,34,567.00"
    assert not is_grounded("12,999,654", text)
    assert is_grounded("1234567", text)


def test_printed_fields_keep_supported_values_in_order():
    raw = [
        {"section": None, "label": "Name", "value": "Siddhi Trade Solutions", "confidence": 0.99},
        {"section": None, "label": "Invoice No.", "value": "STS/25-26/8", "confidence": 0.99},
        {"section": None, "label": "Motor Vehicle No.", "value": "RJ14AB1234", "confidence": 0.99},
        {"section": None, "label": "Buyer's Order No.", "value": None, "confidence": 0.0},
        {"section": None, "label": "Destination", "value": None, "confidence": 0.0},
    ]

    fields = resolve_printed_fields(raw, OCR_TEXT, cap=0.78)

    assert [(field.label, field.value) for field in fields] == [
        ("Name", "Siddhi Trade Solutions"),
        ("Invoice No.", "STS/25-26/8"),
        # The invented vehicle number is dropped; a blank field stays only
        # if its label is really printed ("Destination" isn't).
        ("Buyer's Order No.", None),
    ]
    assert fields[0].confidence == 0.78
    assert fields[2].confidence == 0.0


def test_headings_titles_and_captions_are_not_blank_fields():
    raw = [
        {"section": None, "label": label, "value": None, "confidence": 0.0}
        for label in ("Tax Invoice", "SI", "Description of Goods", "HSN/SAC", "Rate", "Authorised Signatory",
                      "Buyer's Order No.")
    ] + [{"section": None, "label": "Rate", "value": "10,650.00", "confidence": 0.9}]
    text = OCR_TEXT + " Tax Invoice  SI  Description of Goods  HSN/SAC  Rate  Authorised Signatory\n"

    fields = resolve_printed_fields(raw, text, cap=0.78)

    # A heading with a value next to it is still a field.
    assert [(field.label, field.value) for field in fields] == [("Buyer's Order No.", None), ("Rate", "10,650.00")]


def test_printed_fields_lose_layout_spacing():
    raw = [{"section": "  Tax   summary ", "label": "IGST  @5%", "value": "5  %    1,58,685.00", "confidence": 0.9}]

    [field] = resolve_printed_fields(raw, OCR_TEXT, cap=0.78)

    assert (field.section, field.label, field.value) == ("Tax summary", "IGST @5%", "5 % 1,58,685.00")


def test_vision_path_keeps_values_at_its_cap():
    raw = [{"section": None, "label": "Vehicle No.", "value": "TS03UA 8520", "confidence": 0.99}]

    [field] = resolve_printed_fields(raw, None, cap=0.85)

    assert (field.value, field.confidence) == ("TS03UA 8520", 0.85)


def test_line_item_cells_are_grounded_one_by_one():
    raw = [
        {
            "description": "Guar Split-80Kg", "hsn_code": "0713 90", "quantity": "64.000", "unit": "Qtl",
            "rate": "10,650.00", "amount": "9,99,999.00", "confidence": 0.99,
        },
        {"description": "Invented item", "hsn_code": None, "quantity": None, "unit": None,
         "rate": None, "amount": None, "confidence": 0.9},
    ]

    [item] = resolve_line_items(raw, OCR_TEXT, cap=0.78)

    assert item.description == "Guar Split-80Kg"
    assert item.hsn_code == "071390"  # spacing removed
    assert item.amount is None  # not what the document says
    assert item.confidence == 0.78


def test_line_item_cells_lose_layout_spacing():
    text = "1  INDIAN         DRY     GRAPES   08062010   19,763.000 KG   57,37,001.27\n"
    raw = [{"description": "INDIAN         DRY     GRAPES", "hsn_code": "08062010", "quantity": "19,763.000",
            "unit": "KG", "rate": None, "amount": "57,37,001.27", "confidence": 0.9}]

    [item] = resolve_line_items(raw, text, cap=0.78)

    assert item.description == "INDIAN DRY GRAPES"


def test_a_row_needs_its_name_hsn_or_amount_on_the_page():
    # Only the quantity "7" is supported (it's in "INV-7"); that's no evidence of a real row.
    raw = [{"description": "Basmati Rice", "hsn_code": None, "quantity": "7", "unit": None,
            "rate": None, "amount": None, "confidence": 0.9}]

    assert resolve_line_items(raw, "Invoice No. INV-7\n", cap=0.78) == []
