"""Rules for table-layout documents (Tally-style Indian invoices).

The text below mirrors the layout-preserving OCR of a real tax invoice:
headings on one row, their values directly beneath, in the same column.
"""

from __future__ import annotations

import pytest

from extraction import FieldReason, extract_document
from extraction.extractor import DocumentExtractor
from extraction.field_rules import words_to_number

TALLY_INVOICE = (
    "                                Tax Invoice\n"
    " Siddhi Trade Solutions                             Invoice No.  e-Way Bill No.  Dated\n"
    " A35/2 Bhagwati Villa                               STS/25-26/8  721517232127  8-Apr-25\n"
    " GSTIN/UIN: 08ACJFS4768A1ZY                         Reference No. & Date.  Other References\n"
    " State Name : Rajasthan, Code : 08                  STS/25-26/8 dt. 8-Apr-25\n"
    " Consignee (Ship to)                                Buyer's Order No.      Dated\n"
    " Neelkanth Polymers (K C India Ltd)                Dispatch Doc No.        Delivery Note Date\n"
    " Buyer (Bill to)\n"
    " SAMUNNATI AGRI VALUE CHAIN SOLUTIONS PVT LTD\n"
    " GSTIN/UIN        :33AAUCS6880M2ZD\n"
    "                                              Total         298.000 Qtl            33,32,385.00\n"
    " Amount Chargeable (in words)                                                           E. & O.E\n"
    " INR Thirty Three Lakh Thirty Two Thousand Three Hundred Eighty Five Only\n"
    " Tax Amount (in words) :  INR One Lakh Fifty Eight Thousand Six Hundred Eighty Five Only\n"
)


@pytest.mark.parametrize(
    ("words", "number"),
    [
        ("Thirty Three Lakh Thirty Two Thousand Three Hundred Eighty Five", 3332385),
        ("One Lakh Fifty Eight Thousand Six Hundred Eighty Five", 158685),
        ("Two Crore Five Lakh", 20500000),
        ("One Hundred and Five", 105),
        ("One Thousand Two Hundred Fifty Rupees and Fifty Paise", 1250.5),
        ("Fifty Paise", 0.5),
        ("Thirty Three Lakh Rupees Blue", None),
    ],
)
def test_amounts_in_words_are_parsed(words, number):
    assert words_to_number(words) == number


def test_invoice_number_is_read_from_under_its_column_heading():
    result = DocumentExtractor(use_llm=False).extract(TALLY_INVOICE, "invoice")

    # Not "e-Way" (the next heading on the row), not the e-way bill number.
    assert result.fields["invoice_number"].value == "STS/25-26/8"


def test_grand_total_comes_from_the_amount_in_words():
    result = DocumentExtractor(use_llm=False).extract(TALLY_INVOICE, "invoice")

    # Not the total quantity (298) or the tax amount written in words.
    assert result.fields["invoice_amount"].value == 3332385


def test_the_next_heading_is_never_taken_as_a_value():
    # Below "Buyer's Order No." sits the "Dispatch Doc No." heading, not a PO.
    result = DocumentExtractor(use_llm=False).extract(TALLY_INVOICE, "invoice")

    assert result.fields["po_number"].value != "Dispatch"


def test_explicit_label_beats_a_disagreeing_model(stub_client):
    text = "GOODS RECEIPT NOTE\nGRN No: GRN-1\nOrdered Quantity: 120\nReceived Quantity: 118\n"
    client = stub_client({"received_quantity": {"value": "120", "confidence": 0.99, "reason": None}})

    result = extract_document(text, "grn", llm_client=client)

    assert result.fields["received_quantity"].value == 118
    assert result.fields["received_quantity"].reason is FieldReason.CONFLICTING_VALUES


def test_grounded_model_beats_a_column_adjacent_header(stub_client):
    # "Consignee (Ship to)" puts a heading fragment next to the buyer label.
    client = stub_client(
        {
            "buyer_name": {
                "value": "SAMUNNATI AGRI VALUE CHAIN SOLUTIONS PVT LTD",
                "confidence": 0.9,
                "reason": None,
            }
        }
    )

    result = extract_document(TALLY_INVOICE, "invoice", llm_client=client)

    assert result.fields["buyer_name"].value == "SAMUNNATI AGRI VALUE CHAIN SOLUTIONS PVT LTD"


def test_model_saying_absent_drops_column_adjacent_matches(stub_client):
    client = stub_client({"po_number": {"value": None, "confidence": 0.0, "reason": "field_not_found"}})

    result = extract_document(TALLY_INVOICE, "invoice", llm_client=client)

    # The only rule match is "Dated", the heading beside "Buyer's Order No.".
    assert result.fields["po_number"].value is None


def test_differently_formatted_agreeing_values_count_as_agreement(stub_client):
    client = stub_client({"invoice_amount": {"value": "3332385", "confidence": 0.9, "reason": None}})

    result = extract_document(TALLY_INVOICE, "invoice", llm_client=client)

    amount = result.fields["invoice_amount"]
    assert amount.value == 3332385
    assert amount.reason is None
    assert amount.confidence >= 0.9
