from dataclasses import dataclass
from pathlib import Path

import pypdf


@dataclass(frozen=True)
class OCRResult:
    text: str
    # Page-level average confidence (0-1).
    confidence: float
    # Share of the recognized text that came from low-confidence lines
    # (see ocr/main.py:LOW_CONFIDENCE_LINE_CUTOFF). The better signal for
    # handwriting, which a crisp printed letterhead can hide in the average.
    low_confidence_text_ratio: float
    # Aligned 1:1 with text: each character's recognition confidence, or
    # None for layout whitespace that wasn't read from the page.
    char_confidences: list[float | None]


def _run_paddle_ocr(file_path: str) -> OCRResult:
    """Run the shared OCR pipeline (ocr/main.py: preprocessing +
    PaddleOCR). document_id/transaction_id only label that pipeline's own
    output dict, so they are not needed here.

    Imported here rather than at module level: ocr.main builds the
    PaddleOCR engine (loading its models) on import, which should happen
    on first use, not whenever something imports the backend.
    """

    from ocr.main import process_document as _paddle_process_document

    result = _paddle_process_document(
        file_path=file_path,
        document_id="",
        transaction_id="",
    )

    ocr_data = result.get("ocr", {})
    text = ocr_data.get("raw_text", "")
    char_confidences = ocr_data.get("char_confidences") or []

    return OCRResult(
        text=text,
        confidence=float(ocr_data.get("ocr_confidence", 0.0)),
        low_confidence_text_ratio=float(ocr_data.get("low_confidence_text_ratio", 1.0)),
        char_confidences=(
            char_confidences if len(char_confidences) == len(text) else [None] * len(text)
        ),
    )


_SIGNATURES = (
    (b"%PDF", ".pdf"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
)


def sniff_extension(file_path: str) -> str | None:
    """The file's real type from its first bytes (".pdf", ".jpg", ".png"),
    or None if unrecognised. Phone apps and scanners sometimes save a JPEG
    under a .pdf name."""
    with open(file_path, "rb") as handle:
        head = handle.read(1024)
    for signature, extension in _SIGNATURES:
        # PDFs may carry a few junk bytes before the header.
        if head.startswith(signature) or (extension == ".pdf" and signature in head):
            return extension
    return None


def _embedded_pdf_text(file_path: str) -> str:
    reader = pypdf.PdfReader(file_path)

    # Layout mode keeps rows and columns (like ocr/engine/layout.py does for
    # scans); plain mode runs columns together, e.g. "RoadMP09HJ2126" for a
    # "Mode" column value followed by a "Vehicle" column value.
    return "\n".join(
        text
        for text in (
            page.extract_text(extraction_mode="layout")
            for page in reader.pages
        )
        if text and text.strip()
    ).strip()


def run_ocr(file_path: str) -> OCRResult:
    """
    OCR a PDF or image.

    A PDF with an embedded text layer (a digitally generated invoice) is
    read directly - that text is exact, so it is always preferred over
    OCR. Scanned PDFs and images go through preprocessing + PaddleOCR.
    """

    if Path(file_path).suffix.lower() == ".pdf" and sniff_extension(file_path) == ".pdf":
        direct_text = _embedded_pdf_text(file_path)

        if direct_text:
            # Embedded text is exact, not recognized - full confidence.
            return OCRResult(
                text=direct_text,
                confidence=1.0,
                low_confidence_text_ratio=0.0,
                char_confidences=[None if ch.isspace() else 1.0 for ch in direct_text],
            )

    return _run_paddle_ocr(file_path)
