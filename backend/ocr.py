import logging
import re

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdf

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OCRResult:
    text: str

    # None means the OCR provider does not expose
    # a comparable recognition confidence.
    confidence: float | None

    low_confidence_text_ratio: float | None

    char_confidences: list[float | None]

    # Identifies which OCR engine generated the text.
    provider: str = "paddle"


# --------------------------------------------------
# INDIAN SCRIPT DETECTION
# --------------------------------------------------

INDIC_RANGES = (
    (0x0900, 0x0DFF),  # Major Indic scripts
    (0x1C50, 0x1C7F),  # Ol Chiki
    (0xA880, 0xA8DF),  # Saurashtra
    (0xABC0, 0xABFF),  # Meitei Mayek
    (0x0600, 0x06FF),  # Arabic, including Urdu
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
)


def contains_indic_script(text: str) -> bool:
    """Return True when text contains supported Indic/Urdu script characters."""

    for char in text:
        code = ord(char)

        if any(start <= code <= end for start, end in INDIC_RANGES):
            return True

    return False


def is_grn(document_type: str | None) -> bool:
    normalized = re.sub(
        r"[^a-z0-9]+",
        "_",
        (document_type or "").lower()
    ).strip("_")

    return normalized in {
        "grn",
        "goods_receipt",
        "goods_receipt_note"
    }


# --------------------------------------------------
# EXISTING PADDLE OCR
# --------------------------------------------------

def _run_paddle_ocr(file_path: str) -> OCRResult:

    from ocr.main import process_document

    result = process_document(
        file_path=file_path,
        document_id="",
        transaction_id=""
    )

    ocr_data = result.get("ocr", {})

    text = ocr_data.get("raw_text", "")

    char_confidences = (
        ocr_data.get("char_confidences") or []
    )

    return OCRResult(
        text=text,
        confidence=float(
            ocr_data.get("ocr_confidence", 0.0)
        ),
        low_confidence_text_ratio=float(
            ocr_data.get(
                "low_confidence_text_ratio",
                1.0
            )
        ),
        char_confidences=(
            char_confidences
            if len(char_confidences) == len(text)
            else [None] * len(text)
        ),
        provider="paddle"
    )


# --------------------------------------------------
# INDICOCR
# --------------------------------------------------

def _run_indic_ocr(file_path: str) -> OCRResult:

    from ocr.engine.indic_engine import extract_image_text

    extension = sniff_extension(file_path)

    if extension is None:
        raise ValueError("Unsupported document format")

    # IndicOCR accepts image pages.
    # Convert multipage PDFs to PNG first.

    if extension == ".pdf":

        from ocr.pdf.converter import pdf_to_images

        with TemporaryDirectory(
            prefix="indic_ocr_"
        ) as temp_dir:

            image_paths = pdf_to_images(
                pdf_path=file_path,
                output_dir=temp_dir,
                dpi=200
            )

            page_texts = [
                extract_image_text(image_path)
                for image_path in image_paths
            ]

    else:

        page_texts = [
            extract_image_text(file_path)
        ]

    text = "\n\n".join(
        page.strip()
        for page in page_texts
        if page and page.strip()
    )

    if not text:
        raise RuntimeError(
            "IndicOCR returned no extracted text"
        )

    logger.info(
        "Document processed using IndicOCR"
    )

    return OCRResult(
        text=text,
        confidence=None,
        low_confidence_text_ratio=None,
        char_confidences=[None] * len(text),
        provider="indic_ocr"
    )


# --------------------------------------------------
# FILE TYPE DETECTION
# --------------------------------------------------

_SIGNATURES = (
    (b"%PDF", ".pdf"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
)


def sniff_extension(file_path: str) -> str | None:

    with open(file_path, "rb") as handle:
        head = handle.read(1024)

    for signature, extension in _SIGNATURES:

        if (
            head.startswith(signature)
            or (
                extension == ".pdf"
                and signature in head
            )
        ):
            return extension

    return None


# --------------------------------------------------
# EMBEDDED PDF TEXT
# --------------------------------------------------

def _embedded_pdf_text(file_path: str) -> str:

    reader = pypdf.PdfReader(file_path)

    return "\n".join(
        text
        for text in (
            page.extract_text(
                extraction_mode="layout"
            )
            for page in reader.pages
        )
        if text and text.strip()
    ).strip()


def _embedded_result(text: str) -> OCRResult:

    return OCRResult(
        text=text,
        confidence=1.0,
        low_confidence_text_ratio=0.0,
        char_confidences=[
            None if char.isspace() else 1.0
            for char in text
        ],
        provider="embedded_pdf"
    )


# --------------------------------------------------
# MAIN AUTOMATIC OCR ROUTER
# --------------------------------------------------

def run_ocr(
    file_path: str,
    document_type: str | None = None,
    confidence_threshold: float = 0.55,
    low_confidence_text_ratio_threshold: float = 0.20
) -> OCRResult:

    """
    Automatic OCR routing.

    1. English PDFs with embedded text:
       Existing direct text extraction.

    2. Handwritten GRNs:
       IndicOCR directly.

    3. Indian-language scanned documents:
       IndicOCR when Indian script is detected.

    4. Handwritten/poor-quality scans:
       IndicOCR when PaddleOCR reports unreliable text.

    5. Normal English printed scans:
       Existing PaddleOCR.
    """

    extension = sniff_extension(file_path)

    if extension is None:
        raise ValueError(
            "Unsupported or invalid document"
        )

    # --------------------------------------------------
    # 1. Digitally generated PDF
    # --------------------------------------------------

    if (
        extension == ".pdf"
        and Path(file_path).suffix.lower() == ".pdf"
    ):

        direct_text = _embedded_pdf_text(file_path)

        if direct_text:

            # GRN is treated as a handwriting-prone form.
            if not is_grn(document_type):

                if not contains_indic_script(direct_text):
                    return _embedded_result(direct_text)

            # Indian-language PDF or GRN:
            # send to IndicOCR.
            try:
                return _run_indic_ocr(file_path)

            except Exception as error:

                logger.warning(
                    "IndicOCR PDF processing failed (%s). "
                    "Using embedded PDF text.",
                    type(error).__name__
                )

                return _embedded_result(direct_text)

    # --------------------------------------------------
    # 2. Handwritten GRN -> IndicOCR
    # --------------------------------------------------

    if is_grn(document_type):

        try:
            return _run_indic_ocr(file_path)

        except Exception as error:

            logger.warning(
                "IndicOCR GRN processing failed (%s). "
                "Falling back to PaddleOCR.",
                type(error).__name__
            )

            return _run_paddle_ocr(file_path)

    # --------------------------------------------------
    # 3. IndicOCR language/handwriting preflight
    # --------------------------------------------------

    indic_result = None

    try:

        indic_result = _run_indic_ocr(file_path)

        # Indian script detected:
        # keep the IndicOCR output.

        if contains_indic_script(indic_result.text):

            return indic_result

    except Exception as error:

        logger.warning(
            "IndicOCR preflight unavailable (%s). "
            "Using PaddleOCR.",
            type(error).__name__
        )

    # --------------------------------------------------
    # 4. Existing PaddleOCR
    # --------------------------------------------------

    paddle_result = _run_paddle_ocr(file_path)

    # If IndicOCR was unavailable, preserve the old path.
    if indic_result is None:
        return paddle_result

    paddle_unreliable = (
        paddle_result.confidence < confidence_threshold
        or (
            paddle_result.low_confidence_text_ratio
            > low_confidence_text_ratio_threshold
        )
    )

    # Handwriting or poor OCR:
    # use the already obtained IndicOCR result.

    if paddle_unreliable:
        return indic_result

    # Normal English printed document.
    return paddle_result