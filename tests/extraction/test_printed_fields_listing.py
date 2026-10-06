"""The separate printed-fields listing call (Gemini by default).

Key fields and line items come from the main call; the printed fields from
the second client when it answers usefully, else from the main call.
"""

from __future__ import annotations

from extraction import prompts
from extraction.extractor import DocumentExtractor
from extraction.llm import LLMRequestError, build_printed_fields_client_from_env

TEXT = (
    "TAX INVOICE\n"
    "Invoice No. INV-7            Motor Vehicle No.\n"
    "Buyer: Samunnati Agri        RJ07GB5970\n"
    "1 Maize 1005 100 Qtl 2,000.00 2,00,000.00\n"
)

MAIN_ANSWER = {
    "invoice_number": {"value": "INV-7", "confidence": 0.95, "reason": None},
    prompts.PRINTED_FIELDS_KEY: [
        {"section": None, "label": "Invoice No.", "value": "INV-7", "confidence": 0.9},
    ],
    prompts.LINE_ITEMS_KEY: [
        {"description": "Maize", "hsn_code": "1005", "quantity": "100", "unit": "Qtl",
         "rate": "2,000.00", "amount": "2,00,000.00", "confidence": 0.9},
    ],
}

LISTING = {
    prompts.PRINTED_FIELDS_KEY: [
        {"section": None, "label": "Invoice No.", "value": "INV-7", "confidence": 0.95},
        {"section": None, "label": "Motor Vehicle No.", "value": "RJ07GB5970", "confidence": 0.95},
        {"section": None, "label": "Buyer", "value": "Samunnati Agri", "confidence": 0.95},
        {"section": None, "label": "Invented", "value": "NOT ON THE PAGE", "confidence": 0.95},
    ]
}


class NamedStub:
    def __init__(self, stub, last_model):
        self._stub = stub
        self.last_model = last_model
        self.calls = stub.calls

    def complete_json(self, messages, schema, schema_name):
        return self._stub.complete_json(messages, schema, schema_name)


def test_printed_fields_come_from_the_listing_call(stub_client):
    main = NamedStub(stub_client(MAIN_ANSWER), "openai/gpt-oss-120b")
    lister = stub_client(LISTING)

    result = DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    # Still grounded: the invented value is dropped.
    assert [(field.label, field.value) for field in result.printed_fields] == [
        ("Invoice No.", "INV-7"),
        ("Motor Vehicle No.", "RJ07GB5970"),
        ("Buyer", "Samunnati Agri"),
    ]
    # Key fields and items still come from the main call.
    assert result.fields["invoice_number"].value == "INV-7"
    assert [item.description for item in result.line_items] == ["Maize"]
    assert result.model == "openai/gpt-oss-120b"
    # The listing request asks for printed fields and item rows.
    [call] = lister.calls
    assert list(call["schema"]["properties"]) == [prompts.PRINTED_FIELDS_KEY, prompts.LINE_ITEMS_KEY]
    assert "already returned above" not in call["messages"][1]["content"]


def test_failed_listing_keeps_the_main_list(stub_client):
    main = NamedStub(stub_client(MAIN_ANSWER), "openai/gpt-oss-120b")
    lister = stub_client(error=LLMRequestError("ResourceExhausted 429"))

    result = DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    assert [(field.label, field.value) for field in result.printed_fields] == [("Invoice No.", "INV-7")]


def test_empty_listing_keeps_the_main_list(stub_client):
    main = NamedStub(stub_client(MAIN_ANSWER), "openai/gpt-oss-120b")
    lister = stub_client({prompts.PRINTED_FIELDS_KEY: []})

    result = DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    assert len(result.printed_fields) == 1


def test_no_second_call_when_the_main_answer_already_came_from_gemini(stub_client):
    main = NamedStub(stub_client(MAIN_ANSWER), "gemini-3.8-flash")
    lister = stub_client(LISTING)

    DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    assert lister.calls == []


def test_listing_client_is_configured_from_the_environment():
    assert build_printed_fields_client_from_env({}) is None  # no Gemini key
    assert build_printed_fields_client_from_env({"GEMINI_API_KEY": "k", "PRINTED_FIELDS_PROVIDER": "same"}) is None
    assert build_printed_fields_client_from_env({"GEMINI_API_KEY": "k", "EXTRACTION_LLM_ENABLED": "false"}) is None
    assert build_printed_fields_client_from_env({"GEMINI_API_KEY": "k"}) is not None


LISTED_ITEM = {"description": "Maize", "hsn_code": "1005", "quantity": "100", "unit": "Qtl",
               "rate": "2,000.00", "amount": "2,00,000.00", "confidence": 0.95}


def test_listing_fills_in_items_the_main_call_missed(stub_client):
    # The open model sometimes returns no rows although the bill has an item table.
    main = NamedStub(stub_client({**MAIN_ANSWER, prompts.LINE_ITEMS_KEY: []}), "openai/gpt-oss-120b")
    lister = stub_client({**LISTING, prompts.LINE_ITEMS_KEY: [LISTED_ITEM]})

    result = DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    assert [(item.description, item.hsn_code, item.amount) for item in result.line_items] == [
        ("Maize", "1005", "2,00,000.00")
    ]


def test_main_call_items_win_over_the_listing(stub_client):
    main = NamedStub(stub_client(MAIN_ANSWER), "openai/gpt-oss-120b")
    lister = stub_client({**LISTING, prompts.LINE_ITEMS_KEY: [{**LISTED_ITEM, "rate": "9,999.00"}]})

    result = DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    assert [item.rate for item in result.line_items] == ["2,000.00"]


def test_listed_items_are_grounded_too(stub_client):
    main = NamedStub(stub_client({**MAIN_ANSWER, prompts.LINE_ITEMS_KEY: []}), "openai/gpt-oss-120b")
    invented = {**LISTED_ITEM, "description": "Basmati Rice", "hsn_code": "10063020",
                "quantity": "7", "unit": None, "rate": "1.11", "amount": "9,87,654.00"}
    lister = stub_client({**LISTING, prompts.LINE_ITEMS_KEY: [invented]})

    result = DocumentExtractor(main, printed_fields_client=lister).extract(TEXT, "invoice")

    assert result.line_items == []
