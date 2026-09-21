"""Structured field extraction for trade documents.

Converts OCR output into typed fields with per-field confidence scores for
invoices, e-way bills and goods receipt notes.

Typical use::

    from extraction import extract_document

    result = extract_document(ocr_json)
    payload = result.to_dict()
"""

from extraction.extractor import DocumentExtractor, extract_document
from extraction.llm import LLMClient, LLMError
from extraction.ocr_adapter import OCRInputError, detect_document_type, to_ocr_document
from extraction.schemas import (
    DocumentType,
    EWayBillExtraction,
    ExtractedField,
    ExtractionResult,
    ExtractionStatus,
    FieldReason,
    GRNExtraction,
    InvoiceExtraction,
    OCRDocument,
    OCRPage,
    field_names_for,
)

__all__ = [
    "DocumentExtractor",
    "DocumentType",
    "EWayBillExtraction",
    "ExtractedField",
    "ExtractionResult",
    "ExtractionStatus",
    "FieldReason",
    "GRNExtraction",
    "InvoiceExtraction",
    "LLMClient",
    "LLMError",
    "OCRDocument",
    "OCRInputError",
    "OCRPage",
    "detect_document_type",
    "extract_document",
    "field_names_for",
    "to_ocr_document",
]
