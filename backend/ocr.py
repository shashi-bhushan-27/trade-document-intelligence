import os

import pytesseract

from PIL import Image

from pypdf import PdfReader

import fitz


# Tesseract installation path. Defaults to the standard
# Windows install location; override with the TESSERACT_CMD
# env var when Tesseract is installed elsewhere.
pytesseract.pytesseract.tesseract_cmd = os.getenv(
    "TESSERACT_CMD",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)


def extract_text_and_confidence_from_image(file_path: str):
    """
    Extract text from an image using Tesseract OCR
    and calculate the average OCR confidence.
    """

    image = Image.open(file_path)

    data = pytesseract.image_to_data(
        image,
        output_type=pytesseract.Output.DICT
    )

    text_parts = []
    confidence_values = []

    for i in range(len(data["text"])):

        text = data["text"][i].strip()
        confidence = data["conf"][i]

        if text:
            text_parts.append(text)

            try:
                confidence = float(confidence)

                if confidence >= 0:
                    confidence_values.append(confidence)

            except ValueError:
                pass

    extracted_text = " ".join(text_parts).strip()

    if confidence_values:
        average_confidence = sum(confidence_values) / len(confidence_values)
        average_confidence = average_confidence / 100
    else:
        average_confidence = 0.0

    return extracted_text, average_confidence


def extract_text_from_image(file_path: str) -> str:
    """
    Extract only text from an image.
    """

    text, confidence = extract_text_and_confidence_from_image(file_path)

    return text


def extract_text_and_confidence_from_pdf(file_path: str):
    """
    Extract text and OCR confidence from a PDF.

    First tries normal PDF text extraction.

    If no text is found, uses Tesseract OCR on PDF pages.
    """

    reader = PdfReader(file_path)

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

    # Otherwise, use OCR for scanned PDF.
    ocr_text = []
    confidence_values = []

    pdf_document = fitz.open(file_path)

    for page in pdf_document:

        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(2, 2)
        )

        image = Image.frombytes(
            "RGB",
            [pixmap.width, pixmap.height],
            pixmap.samples
        )

        data = pytesseract.image_to_data(
            image,
            output_type=pytesseract.Output.DICT
        )

        page_text = []

        for i in range(len(data["text"])):

            text = data["text"][i].strip()
            confidence = data["conf"][i]

            if text:
                page_text.append(text)

                try:
                    confidence = float(confidence)

                    if confidence >= 0:
                        confidence_values.append(confidence)

                except ValueError:
                    pass

        if page_text:
            ocr_text.append(" ".join(page_text))

    pdf_document.close()

    final_text = "\n\n".join(ocr_text).strip()

    if confidence_values:
        average_confidence = sum(confidence_values) / len(confidence_values)
        average_confidence = average_confidence / 100
    else:
        average_confidence = 0.0

    return final_text, average_confidence


def extract_text_from_pdf(file_path: str) -> str:
    """
    Extract only text from a PDF.
    """

    text, confidence = extract_text_and_confidence_from_pdf(file_path)

    return text