"""Model assisted extraction: prompts, verification and failure handling.

Every test here uses a stub provider. Nothing in the suite calls a live API.
"""

from __future__ import annotations

import json

import pytest

from extraction import DocumentType, ExtractionStatus, FieldReason
from extraction.extractor import (
    WARNING_MODEL_FAILED,
    WARNING_MODEL_UNAVAILABLE,
    WARNING_RULES_ONLY,
    DocumentExtractor,
)
from extraction.llm import (
    LLMRequestError,
    LLMResponseError,
    OpenAIConfig,
    OpenAIExtractionClient,
    build_client_from_env,
    sanitize_error,
)
from extraction.prompts import (
    MAX_OCR_CHARS,
    SYSTEM_PROMPT,
    build_response_schema,
    build_user_prompt,
    schema_name_for,
)
from extraction.schemas import field_names_for


def extract_with(client, payload, document_type=None):
    return DocumentExtractor(llm_client=client).extract(payload, document_type)


# --- prompts and response schema -------------------------------------------------


@pytest.mark.parametrize("document_type", list(DocumentType))
def test_response_schema_requires_every_field(document_type):
    schema = build_response_schema(document_type)

    assert schema["additionalProperties"] is False
    assert tuple(schema["required"]) == field_names_for(document_type)
    for field_schema in schema["properties"].values():
        assert field_schema["required"] == ["value", "confidence", "reason"]
        assert field_schema["properties"]["value"]["type"] == ["string", "null"]


@pytest.mark.parametrize("document_type", list(DocumentType))
def test_prompt_lists_the_requested_fields_and_the_document_text(document_type):
    prompt = build_user_prompt(document_type, "Invoice No: INV-1")

    for name in field_names_for(document_type):
        assert name in prompt
    assert "Invoice No: INV-1" in prompt


def test_system_prompt_forbids_invented_values():
    assert "null" in SYSTEM_PROMPT
    assert "Never invent" in SYSTEM_PROMPT
    assert "unreadable" in SYSTEM_PROMPT


def test_long_documents_are_truncated_before_being_sent():
    prompt = build_user_prompt(DocumentType.INVOICE, "x" * (MAX_OCR_CHARS + 500))

    assert "[text truncated]" in prompt
    assert "x" * MAX_OCR_CHARS in prompt
    assert "x" * (MAX_OCR_CHARS + 1) not in prompt


def test_schema_name_is_per_document_type():
    assert schema_name_for(DocumentType.EWAY_BILL) == "eway_bill_extraction"


# --- using the model's answers ----------------------------------------------------


def test_agreeing_model_raises_confidence(sample, stub_client, model_fields):
    payload = sample("invoice_normal")
    client = stub_client(
        model_fields(
            {
                "invoice_number": ("INV-2026-0417", 0.98),
                "invoice_date": ("10/09/2026", 0.97),
                "po_number": ("PO-88214", 0.95),
                "supplier_name": ("Meridian Steel Works Pvt Ltd", 0.96),
                "buyer_name": ("Harbour Logistics Pvt Ltd", 0.96),
                "item": ("Hot Rolled Steel Coils 3mm", 0.94),
                "quantity": ("120", 0.95),
                "invoice_amount": ("5,10,000.00", 0.96),
            }
        )
    )

    with_model = extract_with(client, payload)
    rules_only = DocumentExtractor(use_llm=False).extract(payload)

    assert client.calls, "the provider should have been called"
    assert with_model.extraction_status is ExtractionStatus.COMPLETE
    assert with_model.fields["invoice_number"].value == "INV-2026-0417"
    assert (
        with_model.fields["invoice_number"].confidence
        > rules_only.fields["invoice_number"].confidence
    )
    assert with_model.warnings == []


def test_model_reads_a_field_the_rules_cannot_locate(stub_client, model_fields):
    text = "TAX INVOICE\n\nInvoice No: INV-55\n\nGlobex Trading Company\n(Purchaser)\n"
    client = stub_client(model_fields({"buyer_name": ("Globex Trading Company", 0.8)}))

    result = extract_with(client, text)

    assert result.fields["buyer_name"].value == "Globex Trading Company"
    assert 0.0 < result.fields["buyer_name"].confidence <= 0.8


def test_model_value_absent_from_the_document_is_discarded(sample, stub_client, model_fields):
    payload = sample("invoice_missing_po")
    client = stub_client(model_fields({"po_number": ("PO-00001", 0.99)}))

    result = extract_with(client, payload)

    po_number = result.fields["po_number"]
    assert po_number.value is None
    assert po_number.reason is FieldReason.AMBIGUOUS
    assert po_number.confidence <= 0.2
    assert "PO-00001" not in json.dumps(result.to_dict())


def test_model_cannot_overrule_the_printed_value(sample, stub_client, model_fields):
    payload = sample("grn_normal")
    client = stub_client(model_fields({"received_quantity": ("120", 0.99)}))

    result = extract_with(client, payload)

    # 120 is the ordered quantity; the label anchored value wins and the
    # disagreement is recorded rather than hidden.
    assert result.fields["received_quantity"].value == 118
    assert result.fields["received_quantity"].reason is FieldReason.CONFLICTING_VALUES


def test_low_model_confidence_lowers_the_score(sample, stub_client, model_fields):
    payload = sample("invoice_normal")
    confident = stub_client(model_fields({"invoice_number": ("INV-2026-0417", 0.99)}))
    hesitant = stub_client(model_fields({"invoice_number": ("INV-2026-0417", 0.1)}))

    high = extract_with(confident, payload).fields["invoice_number"].confidence
    low = extract_with(hesitant, payload).fields["invoice_number"].confidence

    assert low < high
    assert 0.0 <= low <= 1.0


def test_model_reported_unreadable_field_is_respected(stub_client):
    text = "TAX INVOICE\n\nInvoice No: INV-55\nSupplier: Acme Ltd\n"
    client = stub_client(
        {"buyer_name": {"value": None, "confidence": 0.0, "reason": "unreadable"}}
    )

    result = extract_with(client, text)

    assert result.fields["buyer_name"].value is None
    assert result.fields["buyer_name"].reason is FieldReason.UNREADABLE


@pytest.mark.parametrize("value", ["", "  ", "null", "N/A", "not available", "-"])
def test_placeholder_answers_are_treated_as_missing(stub_client, value):
    text = "TAX INVOICE\n\nInvoice No: INV-55\nSupplier: Acme Ltd\n"
    client = stub_client({"buyer_name": {"value": value, "confidence": 0.9, "reason": None}})

    result = extract_with(client, text)

    assert result.fields["buyer_name"].value is None
    assert result.fields["buyer_name"].reason is FieldReason.FIELD_NOT_FOUND


def test_unexpected_response_content_is_ignored(sample, stub_client):
    payload = sample("invoice_normal")
    client = stub_client(
        {
            "invoice_number": "INV-2026-0417",  # not wrapped in an object
            "unexpected_field": {"value": "x", "confidence": 1.0},
            "quantity": {"value": {"nested": "object"}, "confidence": "high"},
        }
    )

    result = extract_with(client, payload)

    assert result.fields["invoice_number"].value == "INV-2026-0417"
    assert result.fields["quantity"].value == 120
    assert "unexpected_field" not in result.fields


# --- provider failures ------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        LLMRequestError("Timeout"),
        LLMRequestError("APIConnectionError"),
        LLMResponseError("malformed JSON response"),
        LLMResponseError("empty response"),
        RuntimeError("unexpected client failure"),
    ],
)
def test_extraction_survives_provider_failures(sample, stub_client, error):
    result = extract_with(stub_client(error=error), sample("invoice_normal"))

    assert WARNING_MODEL_FAILED in result.warnings
    assert WARNING_RULES_ONLY in result.warnings
    assert result.extraction_status is ExtractionStatus.COMPLETE
    assert result.fields["invoice_number"].value == "INV-2026-0417"


def test_missing_provider_is_reported_in_the_warnings(sample):
    result = DocumentExtractor(use_llm=False).extract(sample("invoice_normal"))

    assert WARNING_MODEL_UNAVAILABLE in result.warnings
    assert WARNING_RULES_ONLY in result.warnings
    assert result.extraction_status is ExtractionStatus.COMPLETE


def test_provider_is_not_called_for_unusable_input(stub_client):
    client = stub_client({})

    result = extract_with(client, {"text": ""})

    assert client.calls == []
    assert result.error == "empty_ocr_text"


# --- provider client --------------------------------------------------------------


class FakeCompletions:
    def __init__(self, content=None, error=None):
        self.content = content
        self.error = error
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        message = type("Message", (), {"content": self.content})
        choice = type("Choice", (), {"message": message})
        return type("Response", (), {"choices": [choice]})


class FakeOpenAI:
    def __init__(self, completions):
        self.chat = type("Chat", (), {"completions": completions})


def build_client(content=None, error=None):
    completions = FakeCompletions(content=content, error=error)
    config = OpenAIConfig(api_key="test-key", model="test-model")
    return OpenAIExtractionClient(config=config, client=FakeOpenAI(completions)), completions


def test_client_requests_structured_output():
    client, completions = build_client(content=json.dumps({"invoice_number": {"value": "INV-1"}}))

    payload = client.complete_json(
        [{"role": "user", "content": "hi"}],
        build_response_schema(DocumentType.INVOICE),
        "invoice_extraction",
    )

    assert payload == {"invoice_number": {"value": "INV-1"}}
    assert completions.kwargs["model"] == "test-model"
    assert completions.kwargs["temperature"] == 0.0
    response_format = completions.kwargs["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    assert response_format["json_schema"]["name"] == "invoice_extraction"


@pytest.mark.parametrize("content", ["", "   ", None])
def test_empty_provider_response_is_rejected(content):
    client, _ = build_client(content=content)

    with pytest.raises(LLMResponseError):
        client.complete_json([], {}, "invoice_extraction")


@pytest.mark.parametrize("content", ["not json at all", "[1, 2, 3]", '{"unclosed": '])
def test_malformed_provider_response_is_rejected(content):
    client, _ = build_client(content=content)

    with pytest.raises(LLMResponseError):
        client.complete_json([], {}, "invoice_extraction")


def test_transport_failures_are_wrapped():
    client, _ = build_client(error=TimeoutError("read timed out"))

    with pytest.raises(LLMRequestError):
        client.complete_json([], {}, "invoice_extraction")


def test_errors_do_not_leak_credentials_or_content():
    message = sanitize_error(ValueError("key sk-live-abcdef used on Invoice No: INV-1"))

    assert message == "ValueError"
    assert "sk-live" not in message
    assert "INV-1" not in message


def test_config_is_read_from_the_environment():
    config = OpenAIConfig.from_env(
        {
            "OPENAI_API_KEY": "test-key",
            "EXTRACTION_LLM_MODEL": "custom-model",
            "EXTRACTION_LLM_TIMEOUT": "12.5",
            "EXTRACTION_LLM_MAX_RETRIES": "5",
        }
    )

    assert config.model == "custom-model"
    assert config.timeout == 12.5
    assert config.max_retries == 5


def test_no_client_is_built_without_credentials():
    assert build_client_from_env({}) is None
    assert build_client_from_env({"EXTRACTION_LLM_ENABLED": "false"}) is None
