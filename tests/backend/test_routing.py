"""Routing between OCR-text extraction and the Gemini vision fallback.

Both extraction paths are replaced with fakes; nothing calls a model.
The OCR numbers below are the ones measured on the real sample invoices.
"""

from __future__ import annotations

import pytest

from backend import main
from backend.ocr import OCRResult
from extraction.llm import LLMNotConfiguredError
from extraction.schemas import DocumentType, ExtractedField, ExtractionResult, ExtractionStatus

PRINTED = OCRResult(text="TAX INVOICE ...", confidence=0.998, low_confidence_text_ratio=0.0, char_confidences=[])
HANDWRITTEN = OCRResult(
    text="Ms. Bvc. Lounistics ...", confidence=0.883, low_confidence_text_ratio=0.32, char_confidences=[]
)
BLURRY = OCRResult(text="...", confidence=0.40, low_confidence_text_ratio=0.10, char_confidences=[])


def _result(value: str, model: str | None) -> ExtractionResult:
    return ExtractionResult(
        document_type=DocumentType.INVOICE,
        extraction_status=ExtractionStatus.PARTIAL,
        fields={"invoice_number": ExtractedField(value=value, confidence=0.9)},
        model=model,
    )


FAILED = ExtractionResult(extraction_status=ExtractionStatus.FAILED)


@pytest.fixture
def paths(monkeypatch):
    """Fake both extraction paths; returns (call counts, configurable outcomes)."""
    calls = {"text": 0, "vision": 0}
    outcomes = {
        "text": _result("FROM_TEXT", model="openai/gpt-oss-20b"),
        "vision": _result("FROM_IMAGE", model="gemini-3.8-flash"),
    }

    def fake_text(text, document_type):
        calls["text"] += 1
        return outcomes["text"]

    def fake_vision(file_path, document_type):
        calls["vision"] += 1
        if isinstance(outcomes["vision"], Exception):
            raise outcomes["vision"]
        return outcomes["vision"]

    monkeypatch.setattr(main, "extract_document", fake_text)
    monkeypatch.setattr(main, "gemini_extract_from_image", fake_vision)
    monkeypatch.setattr(main, "OCR_FALLBACK_CONFIDENCE_THRESHOLD", 0.55)
    monkeypatch.setattr(main, "OCR_LOW_CONFIDENCE_TEXT_RATIO", 0.20)
    monkeypatch.setattr(main, "VISION_FIRST_DOCUMENT_TYPES", frozenset({"grn"}))
    return calls, outcomes


def test_handwritten_form_types_go_to_vision_even_with_confident_ocr(paths):
    # A real handwritten GRN OCR'd at 0.98 with only 3% low-confidence
    # text, yet the table came out garbled.
    calls, _ = paths
    confident_grn = OCRResult(
        text="GOODS RECEIVED NOTE ...", confidence=0.976, low_confidence_text_ratio=0.03, char_confidences=[]
    )

    _, engine = main.route_extraction(confident_grn, "goods receipt note", "grn.png")

    assert engine == "vision+gemini-3.8-flash"
    assert calls == {"text": 0, "vision": 1}


def test_clean_printed_ocr_uses_the_text_path(paths):
    calls, _ = paths

    result, engine = main.route_extraction(PRINTED, "invoice", "invoice.png")

    assert result.fields["invoice_number"].value == "FROM_TEXT"
    assert engine == "ocr_text+openai/gpt-oss-20b"
    assert calls == {"text": 1, "vision": 0}


def test_handwriting_under_a_printed_letterhead_goes_to_vision(paths):
    # Page average 0.883 looks fine; the 32% low-confidence text is the tell.
    calls, _ = paths

    result, engine = main.route_extraction(HANDWRITTEN, "invoice", "invoice.png")

    assert result.fields["invoice_number"].value == "FROM_IMAGE"
    assert engine == "vision+gemini-3.8-flash"
    # Extracting from the garbled text would just copy its misreadings.
    assert calls == {"text": 0, "vision": 1}


def test_uniformly_poor_scan_goes_to_vision(paths):
    calls, _ = paths

    _, engine = main.route_extraction(BLURRY, "invoice", "invoice.png")

    assert engine == "vision+gemini-3.8-flash"
    assert calls["vision"] == 1


def test_nothing_extracted_from_good_ocr_falls_back_to_vision(paths):
    calls, outcomes = paths
    outcomes["text"] = FAILED

    result, engine = main.route_extraction(PRINTED, "invoice", "invoice.png")

    assert result.fields["invoice_number"].value == "FROM_IMAGE"
    assert engine == "vision+gemini-3.8-flash"
    assert calls == {"text": 1, "vision": 1}


def test_vision_unavailable_falls_back_to_ocr_text(paths):
    calls, outcomes = paths
    outcomes["vision"] = LLMNotConfiguredError("GEMINI_API_KEY is not set")
    outcomes["text"] = _result("FROM_TEXT", model=None)

    result, engine = main.route_extraction(HANDWRITTEN, "invoice", "invoice.png")

    assert result.fields["invoice_number"].value == "FROM_TEXT"
    assert engine == "ocr_text_rules_only"
    assert calls == {"text": 1, "vision": 1}


def test_empty_vision_result_falls_back_to_ocr_text(paths):
    calls, outcomes = paths
    outcomes["vision"] = FAILED

    result, engine = main.route_extraction(HANDWRITTEN, "invoice", "invoice.png")

    assert result.fields["invoice_number"].value == "FROM_TEXT"
    assert engine == "ocr_text+openai/gpt-oss-20b"
    assert calls == {"text": 1, "vision": 1}
