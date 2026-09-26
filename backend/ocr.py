import pypdf

from ocr.main import process_document as _paddle_process_document


def _run_paddle_ocr(file_path: str):
    """Run the shared OCR pipeline (ocr/main.py: preprocessing +
    PaddleOCR, with per-page confidence) and reduce its richer
    per-document payload to the (text, confidence) tuple callers here
    expect. document_id/transaction_id are only used by that pipeline
    to label its own output dict, not for OCR logic, so they are not
    needed by this thin caller.
    """

    result = _paddle_process_document(
        file_path=file_path,
        document_id="",
        transaction_id="",
    )

    ocr_data = result.get("ocr", {})

    return (
        ocr_data.get("raw_text", ""),
        float(ocr_data.get("ocr_confidence", 0.0)),
    )


def extract_text_and_confidence_from_image(file_path: str):
    """
    Extract text from an image using the shared OCR pipeline
    (preprocessing + PaddleOCR), which reports a real per-page
    confidence score instead of Tesseract's per-word average.
    """

    return _run_paddle_ocr(file_path)


def extract_text_from_image(file_path: str) -> str:
    """
    Extract only text from an image.
    """

    text, confidence = extract_text_and_confidence_from_image(file_path)

    return text


def extract_text_and_confidence_from_pdf(file_path: str):
    """
    Extract text and OCR confidence from a PDF.

    First tries normal PDF text extraction: a PDF with an embedded
    text layer is exact, so it's always preferred over OCR.

    If no embedded text is found (a scanned PDF), the pages are OCR'd
    through the shared preprocessing + PaddleOCR pipeline.
    """

    reader = pypdf.PdfReader(file_path)

    extracted_text = []

    for page in reader.pages:
        text = page.extract_text()

        if text:
            extracted_text.append(text)

    direct_text = "\n".join(extracted_text).strip()

    # If PDF already contains selectable text,
    # return the extracted text with full confidence.
    if direct_text:
        return direct_text, 1.0

    # Otherwise, it's a scanned PDF - OCR it.
    return _run_paddle_ocr(file_path)


def extract_text_from_pdf(file_path: str) -> str:
    """
    Extract only text from a PDF.
    """

    text, confidence = extract_text_and_confidence_from_pdf(file_path)

    return text
