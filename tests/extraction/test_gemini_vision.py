"""Gemini vision fallback: extracting directly from a document image.

Every test here stubs the genai client. Nothing calls a live API.
"""

from __future__ import annotations

import json

import pytest

from extraction.gemini import GeminiConfig, extract_from_image
from extraction.schemas import DocumentType, ExtractionStatus, FieldReason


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


def build_vision_client(payload: dict) -> FakeGenAIClient:
    return FakeGenAIClient(FakeModels(text=json.dumps(payload)))


def _config():
    return GeminiConfig(api_key="test-key")


def test_full_document_extracted_from_the_image(tmp_path):
    image = tmp_path / "invoice.jpg"
    image.write_bytes(b"\xff\xd8\xff")  # minimal fake JPEG bytes

    payload = {
        "invoice_number": {"value": "INV-77", "confidence": 0.9, "reason": None},
        "invoice_date": {"value": "10/09/2026", "confidence": 0.85, "reason": None},
        "po_number": {"value": None, "confidence": 0.0, "reason": "field_not_found"},
        "supplier_name": {"value": "Acme Exports", "confidence": 0.8, "reason": None},
        "supplier_gstin": {"value": "27AABCM1234K1ZM", "confidence": 0.7, "reason": None},
        "buyer_name": {"value": "Beta Traders", "confidence": 0.75, "reason": None},
        "item": {"value": "Steel Coils", "confidence": 0.7, "reason": None},
        "quantity": {"value": "120", "confidence": 0.9, "reason": None},
        "invoice_amount": {"value": "5000", "confidence": 0.9, "reason": None},
    }

    result = extract_from_image(
        image, DocumentType.INVOICE, config=_config(), client=build_vision_client(payload)
    )

    assert result.document_type is DocumentType.INVOICE
    assert result.extraction_status is ExtractionStatus.PARTIAL  # po_number is absent
    assert result.fields["invoice_number"].value == "INV-77"
    assert result.fields["po_number"].value is None
    assert result.fields["po_number"].reason is FieldReason.FIELD_NOT_FOUND
    assert "vision_fallback_extraction" in result.warnings


def test_vision_confidence_is_capped_even_when_the_model_is_very_sure(tmp_path):
    image = tmp_path / "invoice.jpg"
    image.write_bytes(b"\xff\xd8\xff")

    payload = {"supplier_name": {"value": "Acme Exports", "confidence": 1.0, "reason": None}}
    result = extract_from_image(
        image, DocumentType.INVOICE, config=_config(), client=build_vision_client(payload)
    )

    # There is no OCR text to ground this against, so even a maximally
    # confident model answer is capped below what corroborated evidence
    # reaches on the normal (OCR text + rules) path.
    assert result.fields["supplier_name"].confidence < 1.0


def test_gstin_checksum_is_still_enforced_on_the_vision_path(tmp_path):
    image = tmp_path / "invoice.jpg"
    image.write_bytes(b"\xff\xd8\xff")

    payload = {"supplier_gstin": {"value": "27AABCM1234K1Z9", "confidence": 0.9, "reason": None}}
    result = extract_from_image(
        image, DocumentType.INVOICE, config=_config(), client=build_vision_client(payload)
    )

    gstin = result.fields["supplier_gstin"]
    assert gstin.value == "27AABCM1234K1Z9"
    assert gstin.reason is FieldReason.INVALID_FORMAT
    assert gstin.confidence <= 0.5


def test_unsupported_document_type_fails_without_calling_the_model(tmp_path):
    image = tmp_path / "doc.jpg"
    image.write_bytes(b"\xff\xd8\xff")

    result = extract_from_image(image, "weighbridge_receipt", config=_config(), client=object())

    assert result.error == "unsupported_document_type"


def test_provider_failure_is_wrapped(tmp_path):
    from extraction.llm import LLMRequestError

    image = tmp_path / "invoice.jpg"
    image.write_bytes(b"\xff\xd8\xff")

    failing_client = FakeGenAIClient(FakeModels(error=TimeoutError("read timed out")))

    with pytest.raises(LLMRequestError):
        extract_from_image(image, DocumentType.INVOICE, config=_config(), client=failing_client)
