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
from extraction.gemini import GeminiConfig, GeminiExtractionClient
from extraction.llm import (
    FallbackLLMClient,
    LLMRequestError,
    LLMResponseError,
    build_client_from_env,
    sanitize_error,
)
from extraction.openai_compatible import OpenAICompatibleConfig, OpenAICompatibleExtractionClient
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
    assert tuple(schema["required"]) == (*field_names_for(document_type), "printed_fields", "line_items")
    for name in field_names_for(document_type):
        field_schema = schema["properties"][name]
        assert field_schema["required"] == ["value", "confidence", "reason"]
        assert field_schema["properties"]["value"]["type"] == ["string", "null"]

    # Strict-mode decoders need every object closed and fully required.
    for name in ("printed_fields", "line_items"):
        item_schema = schema["properties"][name]["items"]
        assert item_schema["additionalProperties"] is False
        assert set(item_schema["required"]) == set(item_schema["properties"])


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


class FakeModels:
    def __init__(self, text=None, error=None):
        self.text = text
        self.error = error
        self.kwargs = None

    def generate_content(self, **kwargs):
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        return type("Response", (), {"text": self.text})


class FakeGenAIClient:
    def __init__(self, models):
        self.models = models


def build_client(content=None, error=None):
    models = FakeModels(text=content, error=error)
    config = GeminiConfig(api_key="test-key", model="test-model")
    return GeminiExtractionClient(config=config, client=FakeGenAIClient(models)), models


def test_client_requests_structured_output():
    client, models = build_client(content=json.dumps({"invoice_number": {"value": "INV-1"}}))

    payload = client.complete_json(
        [{"role": "system", "content": "be careful"}, {"role": "user", "content": "hi"}],
        build_response_schema(DocumentType.INVOICE),
        "invoice_extraction",
    )

    assert payload == {"invoice_number": {"value": "INV-1"}}
    assert models.kwargs["model"] == "test-model"
    assert models.kwargs["contents"] == "hi"
    config = models.kwargs["config"]
    assert config["system_instruction"] == "be careful"
    assert config["temperature"] == 0.0
    assert config["response_mime_type"] == "application/json"
    assert config["response_json_schema"] == build_response_schema(DocumentType.INVOICE)
    assert config["automatic_function_calling"] == {"disable": True}


class PerModelModels:
    """Fake genai models API whose outcome depends on the requested model."""

    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.called_models = []

    def generate_content(self, **kwargs):
        model = kwargs["model"]
        self.called_models.append(model)
        outcome = self.outcomes[model]
        if isinstance(outcome, Exception):
            raise outcome
        return type("Response", (), {"text": outcome})


def _overloaded():
    from google.genai import errors

    return errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})


def _bad_request():
    from google.genai import errors

    return errors.ClientError(400, {"error": {"code": 400, "message": "bad schema", "status": "INVALID_ARGUMENT"}})


def _per_model_client(outcomes, fallback_model="lite-model"):
    models = PerModelModels(outcomes)
    config = GeminiConfig(api_key="test-key", model="main-model", fallback_model=fallback_model)
    return GeminiExtractionClient(config=config, client=FakeGenAIClient(models)), models


def test_overloaded_primary_model_falls_back():
    client, models = _per_model_client(
        {"main-model": _overloaded(), "lite-model": json.dumps({"invoice_number": {"value": "INV-1"}})}
    )

    payload = client.complete_json([{"role": "user", "content": "hi"}], {}, "invoice_extraction")

    assert payload == {"invoice_number": {"value": "INV-1"}}
    assert models.called_models == ["main-model", "lite-model"]


def test_bad_request_does_not_fall_back():
    client, models = _per_model_client({"main-model": _bad_request(), "lite-model": "{}"})

    with pytest.raises(LLMRequestError):
        client.complete_json([], {}, "invoice_extraction")
    assert models.called_models == ["main-model"]


def test_fallback_can_be_disabled():
    client, models = _per_model_client({"main-model": _overloaded()}, fallback_model=None)

    with pytest.raises(LLMRequestError, match="ServerError 503"):
        client.complete_json([], {}, "invoice_extraction")
    assert models.called_models == ["main-model"]


def test_timeout_and_retries_reach_the_sdk(monkeypatch):
    import google.genai as genai

    captured = {}
    monkeypatch.setattr(genai, "Client", lambda **kwargs: captured.update(kwargs) or object())

    GeminiExtractionClient(GeminiConfig(api_key="test-key", timeout=12.5, max_retries=3))

    http_options = captured["http_options"]
    assert http_options.timeout == 12500
    assert http_options.retry_options.attempts == 4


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
    config = GeminiConfig.from_env(
        {
            "GEMINI_API_KEY": "test-key",
            "GEMINI_MODEL": "custom-model",
            "GEMINI_VISION_MODEL": "custom-vision-model",
            "EXTRACTION_LLM_TIMEOUT": "12.5",
            "EXTRACTION_LLM_MAX_RETRIES": "5",
        }
    )

    assert config.model == "custom-model"
    assert config.vision_model == "custom-vision-model"
    assert config.timeout == 12.5
    assert config.max_retries == 5
    assert config.fallback_model == "gemini-flash-lite-latest"

    disabled = GeminiConfig.from_env({"GEMINI_API_KEY": "k", "GEMINI_FALLBACK_MODEL": ""})
    assert disabled.fallback_model is None


def test_no_client_is_built_without_credentials():
    assert build_client_from_env({}) is None
    assert build_client_from_env({"EXTRACTION_LLM_ENABLED": "false"}) is None


# --- OpenAI-compatible (Groq) provider ---------------------------------------------


class FakeChatCompletions:
    """Fake OpenAI chat.completions whose outcome depends on the requested model."""

    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        outcome = self.outcomes[kwargs["model"]]
        if isinstance(outcome, list):  # one outcome per call, in order
            outcome = outcome.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        message = type("Message", (), {"content": outcome})
        choice = type("Choice", (), {"message": message})
        return type("Response", (), {"choices": [choice], "model": kwargs["model"]})


class FakeOpenAIClient:
    def __init__(self, completions):
        self.chat = type("Chat", (), {"completions": completions})


class StatusError(Exception):
    def __init__(self, status_code, code=None):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code
        self.body = {"error": {"code": code}} if code else None


def _schema_failure():
    # Groq's answer to output that doesn't match the requested schema.
    return StatusError(400, code="json_validate_failed")


def _groq_client(outcomes, **config):
    completions = FakeChatCompletions(outcomes)
    settings = {"api_key": "test-key", "model": "small-model", "fallback_model": "big-model", **config}
    return OpenAICompatibleExtractionClient(OpenAICompatibleConfig(**settings), FakeOpenAIClient(completions)), completions


def test_groq_client_requests_strict_schema_output():
    client, completions = _groq_client({"small-model": json.dumps({"invoice_number": {"value": "INV-1"}})})

    payload = client.complete_json(
        [{"role": "user", "content": "hi"}], build_response_schema(DocumentType.INVOICE), "invoice_extraction"
    )

    assert payload == {"invoice_number": {"value": "INV-1"}}
    request = completions.requests[0]
    assert request["model"] == "small-model"
    assert request["reasoning_effort"] == "low"
    assert request["response_format"]["json_schema"]["strict"] is True
    assert request["response_format"]["json_schema"]["name"] == "invoice_extraction"
    assert client.last_model == "small-model"


def test_groq_client_omits_reasoning_effort_when_disabled():
    client, completions = _groq_client({"small-model": "{}"}, reasoning_effort=None)

    client.complete_json([], {}, "invoice_extraction")

    assert "reasoning_effort" not in completions.requests[0]


def test_rate_limited_groq_model_falls_back_to_the_larger_one():
    client, completions = _groq_client({"small-model": StatusError(429), "big-model": "{}"})

    client.complete_json([], {}, "invoice_extraction")

    assert [request["model"] for request in completions.requests] == ["small-model", "big-model"]
    assert client.last_model == "big-model"


def test_groq_bad_request_does_not_fall_back():
    client, completions = _groq_client({"small-model": StatusError(400), "big-model": "{}"})

    with pytest.raises(LLMRequestError, match="StatusError 400"):
        client.complete_json([], {}, "invoice_extraction")
    assert len(completions.requests) == 1


def test_answer_failing_the_schema_check_is_asked_for_again():
    client, completions = _groq_client({"small-model": [_schema_failure(), '{"ok": 1}'], "big-model": "{}"})

    assert client.complete_json([], {}, "invoice_extraction") == {"ok": 1}
    assert [request["model"] for request in completions.requests] == ["small-model", "small-model"]


def test_repeated_schema_failures_fall_back_to_the_other_model():
    client, completions = _groq_client(
        {"small-model": [_schema_failure(), _schema_failure()], "big-model": '{"ok": 2}'}
    )

    assert client.complete_json([], {}, "invoice_extraction") == {"ok": 2}
    assert [request["model"] for request in completions.requests] == ["small-model", "small-model", "big-model"]


def test_schema_failures_on_the_last_model_are_raised():
    client, completions = _groq_client(
        {"small-model": [_schema_failure(), _schema_failure()]}, fallback_model=None
    )

    with pytest.raises(LLMRequestError):
        client.complete_json([], {}, "invoice_extraction")
    assert len(completions.requests) == 2


def test_groq_config_is_read_from_the_environment():
    config = OpenAICompatibleConfig.from_env(
        {"GROQ_API_KEY": "gsk-test", "TEXT_LLM_MODEL": "qwen/qwen3.8-27b", "TEXT_LLM_REASONING_EFFORT": ""}
    )

    assert config.api_key == "gsk-test"
    assert config.base_url == "https://api.groq.com/openai/v1"
    assert config.model == "qwen/qwen3.8-27b"
    assert config.fallback_model == "openai/gpt-oss-20b"
    assert config.reasoning_effort is None

    self_hosted = OpenAICompatibleConfig.from_env(
        {"TEXT_LLM_API_KEY": "local", "TEXT_LLM_BASE_URL": "http://localhost:11434/v1"}
    )
    assert self_hosted.base_url == "http://localhost:11434/v1"


# --- provider chain ---------------------------------------------------------------


def test_providers_are_chained_open_model_first():
    groq_only = build_client_from_env({"GROQ_API_KEY": "gsk-test"})
    both = build_client_from_env({"GROQ_API_KEY": "gsk-test", "GEMINI_API_KEY": "gem-test"})

    assert isinstance(groq_only, OpenAICompatibleExtractionClient)
    assert isinstance(both, FallbackLLMClient)
    assert [type(client) for client in both._clients] == [
        OpenAICompatibleExtractionClient,
        GeminiExtractionClient,
    ]


def test_fallback_client_moves_to_the_next_provider(stub_client):
    failing = stub_client(error=LLMRequestError("StatusError 503"))
    working = stub_client({"invoice_number": {"value": "INV-1"}})
    working.last_model = "gemini-3.8-flash"

    chain = FallbackLLMClient([failing, working])

    assert chain.complete_json([], {}, "invoice_extraction") == {"invoice_number": {"value": "INV-1"}}
    assert chain.last_model == "gemini-3.8-flash"


def test_result_records_the_model_that_answered(sample, stub_client, model_fields):
    client = stub_client(model_fields({"invoice_number": ("INV-2026-0417", 0.98)}))
    client.last_model = "openai/gpt-oss-20b"

    with_model = extract_with(client, sample("invoice_normal"))
    rules_only = DocumentExtractor(use_llm=False).extract(sample("invoice_normal"))

    assert with_model.model == "openai/gpt-oss-20b"
    assert rules_only.model is None
