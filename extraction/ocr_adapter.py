"""Adapter between the OCR layer and the extraction layer.

The OCR payload shape is owned by the OCR module and may still change, so the
extractor never reads it directly. This adapter maps the common field spellings
onto :class:`~extraction.schemas.OCRDocument` and is the only place that needs
updating when the OCR contract is finalised.

Plain text is accepted as well, which keeps the extractor usable from scripts
and from other services that already hold the document text.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from extraction.schemas import DocumentType, OCRDocument, OCRPage

DETECTED_TYPE_MAX_CONFIDENCE = 0.9

_TEXT_KEYS = ("text", "full_text", "raw_text", "ocr_text", "content")
_PAGE_TEXT_KEYS = ("text", "full_text", "content")
_PAGE_NUMBER_KEYS = ("page", "page_number", "index", "number")
_DOCUMENT_ID_KEYS = ("document_id", "doc_id", "id", "file_id", "document_key")
_DOCUMENT_TYPE_KEYS = ("document_type", "doc_type", "type", "classification", "category")
_CONFIDENCE_KEYS = ("confidence", "ocr_confidence", "mean_confidence", "score")
_SEGMENT_KEYS = ("blocks", "lines", "words", "segments")

_TYPE_ALIASES = {
    "invoice": DocumentType.INVOICE,
    "tax invoice": DocumentType.INVOICE,
    "commercial invoice": DocumentType.INVOICE,
    "sales invoice": DocumentType.INVOICE,
    "eway bill": DocumentType.EWAY_BILL,
    "e way bill": DocumentType.EWAY_BILL,
    "eway": DocumentType.EWAY_BILL,
    "ewb": DocumentType.EWAY_BILL,
    "grn": DocumentType.GRN,
    "goods receipt note": DocumentType.GRN,
    "goods receipt": DocumentType.GRN,
    "weighbridge": DocumentType.WEIGHBRIDGE,
    "weighbridge receipt": DocumentType.WEIGHBRIDGE,
    "weigh bridge": DocumentType.WEIGHBRIDGE,
    "weighment slip": DocumentType.WEIGHBRIDGE,
    "weight slip": DocumentType.WEIGHBRIDGE,
}

_TYPE_MARKERS: dict[DocumentType, tuple[tuple[str, int], ...]] = {
    DocumentType.EWAY_BILL: (
        (r"e[\s-]?way\s*bill", 4),
        (r"\bewb\b", 3),
        (r"transporter\s*id", 2),
        (r"transport\s*document", 1),
        (r"\bpart\s*[ab]\b", 1),
    ),
    DocumentType.GRN: (
        (r"goods\s*receipt\s*note", 4),
        (r"\bgrn\b", 3),
        (r"(?:received|accepted)\s*(?:qty|quantity)", 2),
        (r"(?:qty|quantity)\s*received", 2),
        (r"goods\s*received", 2),
    ),
    DocumentType.WEIGHBRIDGE: (
        (r"weigh\s*bridge", 4),
        (r"weighment", 3),
        (r"tare\s*(?:wt|weight)", 2),
        (r"gross\s*(?:wt|weight)", 1),
    ),
    DocumentType.INVOICE: (
        (r"tax\s*invoice", 4),
        (r"\binvoice\b", 2),
        (r"bill\s*to", 1),
        (r"amount\s*payable", 1),
        (r"grand\s*total", 1),
    ),
}

_COMPILED_MARKERS = {
    document_type: tuple((re.compile(pattern, re.IGNORECASE), weight) for pattern, weight in markers)
    for document_type, markers in _TYPE_MARKERS.items()
}


class OCRInputError(ValueError):
    """Raised when an OCR payload cannot be interpreted."""


def _first_value(payload: Mapping[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        value = payload.get(key)
        if value not in (None, ""):
            return value
    return None


def _join_segment_text(payload: Mapping[str, Any]) -> str:
    """Join text carried by block/line/word style OCR output."""
    for key in _SEGMENT_KEYS:
        segments = payload.get(key)
        if not isinstance(segments, list):
            continue
        parts = [
            str(segment.get("text", "")).strip()
            for segment in segments
            if isinstance(segment, Mapping) and str(segment.get("text", "")).strip()
        ]
        if parts:
            return "\n".join(parts)
    return ""


def _build_pages(payload: Mapping[str, Any]) -> list[OCRPage]:
    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list):
        return []
    pages: list[OCRPage] = []
    for position, raw_page in enumerate(raw_pages, start=1):
        if isinstance(raw_page, str):
            pages.append(OCRPage(page=position, text=raw_page))
            continue
        if not isinstance(raw_page, Mapping):
            continue
        text = _first_value(raw_page, _PAGE_TEXT_KEYS) or _join_segment_text(raw_page)
        number = _first_value(raw_page, _PAGE_NUMBER_KEYS)
        pages.append(
            OCRPage(
                page=int(number) if isinstance(number, (int, float, str)) and str(number).isdigit() else position,
                text=str(text or ""),
                confidence=_as_confidence(_first_value(raw_page, _CONFIDENCE_KEYS)),
            )
        )
    return pages


def _as_confidence(value: Any) -> float | None:
    """Normalise a confidence that may be reported on a 0-1 or 0-100 scale."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 1.0:
        number = number / 100.0
    return min(max(number, 0.0), 1.0)


def coerce_document_type(value: Any) -> DocumentType | None:
    """Map an upstream document type label onto a supported type."""
    if isinstance(value, DocumentType):
        return value
    if not isinstance(value, str):
        return None
    key = re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    return _TYPE_ALIASES.get(key)


def detect_document_type(text: str) -> tuple[DocumentType | None, float]:
    """Infer the document type from the text when it is not supplied upstream.

    Returns the best match and a confidence derived from how strongly it beat
    the runner-up. Keyword evidence alone never reaches full confidence.
    """
    if not text or not text.strip():
        return None, 0.0

    scores: dict[DocumentType, int] = {}
    for document_type, markers in _COMPILED_MARKERS.items():
        scores[document_type] = sum(weight for pattern, weight in markers if pattern.search(text))

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_type, best_score = ranked[0]
    if best_score == 0:
        return None, 0.0

    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    separation = best_score / (best_score + runner_up)
    strength = min(1.0, best_score / 5.0)
    confidence = round(DETECTED_TYPE_MAX_CONFIDENCE * separation * strength, 2)
    return best_type, confidence


def to_ocr_document(payload: Any) -> OCRDocument:
    """Normalise an OCR payload, plain text or ``OCRDocument`` into a document.

    Raises:
        OCRInputError: when the payload is neither text nor a mapping.
    """
    if isinstance(payload, OCRDocument):
        return payload
    if isinstance(payload, str):
        return OCRDocument(text=payload, pages=[OCRPage(page=1, text=payload)])
    if not isinstance(payload, Mapping):
        raise OCRInputError(f"unsupported OCR payload type: {type(payload).__name__}")

    pages = _build_pages(payload)
    text = _first_value(payload, _TEXT_KEYS)
    if text is None:
        text = _join_segment_text(payload)
    if not str(text).strip() and pages:
        text = "\n".join(page.text for page in pages if page.text)

    confidence = _as_confidence(_first_value(payload, _CONFIDENCE_KEYS))
    if confidence is None:
        page_confidences = [page.confidence for page in pages if page.confidence is not None]
        if page_confidences:
            confidence = sum(page_confidences) / len(page_confidences)

    document_id = _first_value(payload, _DOCUMENT_ID_KEYS)
    metadata = payload.get("metadata")

    return OCRDocument(
        document_id=str(document_id) if document_id is not None else None,
        text=str(text or ""),
        pages=pages,
        document_type=coerce_document_type(_first_value(payload, _DOCUMENT_TYPE_KEYS)),
        confidence=confidence,
        metadata=dict(metadata) if isinstance(metadata, Mapping) else {},
    )
