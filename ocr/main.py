from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cv2

from ocr.engine.paddle_engine import PaddleOCREngine
from ocr.pdf.converter import pdf_to_images
from ocr.preprocessing.preprocess import preprocess_image
from ocr.validation.file_validator import validate_document


# Create the OCR engine once and reuse it.
ocr_engine = PaddleOCREngine()

# A recognized line below this confidence counts toward
# low_confidence_text_ratio. On a printed invoice every line
# scored >= 0.95; on a handwritten one, 32% of the text fell
# below 0.85 while the page average was still 0.88 - the
# printed letterhead lifts the average and hides the
# handwriting, so the ratio is the better "is this readable"
# signal for callers deciding whether to trust the text.
LOW_CONFIDENCE_LINE_CUTOFF = 0.85


def process_document(
    file_path: str,
    document_id: str,
    transaction_id: str,
) -> dict[str, Any]:
    """
    Process a PDF or image document through the OCR pipeline.

    Pipeline:
        PDF/Image
        -> PDF conversion (if needed)
        -> Image preprocessing
        -> PaddleOCR
        -> Standardized OCR output

    Temporary processing files are automatically removed
    after processing is complete.
    """

    # ---------------------------------------------------------
    # 1. Validate input document
    # ---------------------------------------------------------

    input_path = validate_document(file_path)

    # ---------------------------------------------------------
    # 2. Create temporary working directory
    # ---------------------------------------------------------

    with TemporaryDirectory(
        prefix="trade_ocr_"
    ) as temp_dir:

        temp_dir_path = Path(temp_dir)

        # -----------------------------------------------------
        # 3. Convert PDF to images OR use image directly
        # -----------------------------------------------------

        if input_path.suffix.lower() == ".pdf":

            pdf_pages_dir = (
                temp_dir_path / "pdf_pages"
            )

            image_paths = pdf_to_images(
                pdf_path=str(input_path),
                output_dir=str(pdf_pages_dir),
                dpi=200,
            )

        else:
            image_paths = [str(input_path)]

        # -----------------------------------------------------
        # 4. Process every page/image
        # -----------------------------------------------------

        all_text: list[str] = []
        all_confidences: list[float] = []
        all_char_confidences: list[float | None] = []
        total_chars = 0
        low_confidence_chars = 0

        for page_number, image_path in enumerate(
            image_paths,
            start=1,
        ):

            # -------------------------------------------------
            # 4.1 Preprocess image
            # -------------------------------------------------

            processed_image = preprocess_image(
                image_path
            )

            # -------------------------------------------------
            # 4.2 Save processed image
            # -------------------------------------------------

            processed_path = (
                temp_dir_path
                / f"processed_page_{page_number:03d}.png"
            )

            success = cv2.imwrite(
                str(processed_path),
                processed_image,
            )

            if not success or not processed_path.exists():
                raise RuntimeError(
                    f"Failed to save processed image: "
                    f"{processed_path}"
                )

            # -------------------------------------------------
            # 4.3 Run PaddleOCR
            # -------------------------------------------------

            page_result = ocr_engine.extract_page_text(
                image_path=str(processed_path),
                page_number=page_number,
            )

            # -------------------------------------------------
            # 4.4 Collect OCR text
            # -------------------------------------------------

            if page_result.raw_text:
                if all_text:
                    # the "\n" joining this page to the previous one
                    all_char_confidences.append(None)
                all_text.append(
                    page_result.raw_text
                )
                all_char_confidences.extend(
                    page_result.char_confidences
                )

            # -------------------------------------------------
            # 4.5 Collect page confidence
            # -------------------------------------------------

            all_confidences.append(
                page_result.confidence
            )

            for block in page_result.text_blocks:
                block_chars = len(block.text.strip())
                total_chars += block_chars
                if block.confidence < LOW_CONFIDENCE_LINE_CUTOFF:
                    low_confidence_chars += block_chars

        # -----------------------------------------------------
        # 5. Combine results from all pages
        # -----------------------------------------------------

        raw_text = "\n".join(all_text)

        if all_confidences:
            overall_confidence = (
                sum(all_confidences)
                / len(all_confidences)
            )
        else:
            overall_confidence = 0.0

        # -----------------------------------------------------
        # 6. Create standardized team output
        # -----------------------------------------------------

        result = {
            "document_id": document_id,
            "transaction_id": transaction_id,
            "source": {
                "filename": input_path.name,
                "file_type": (
                    input_path.suffix
                    .lower()
                    .replace(".", "")
                ),
            },
            "ocr": {
                "raw_text": raw_text,
                "ocr_confidence": round(
                    overall_confidence,
                    4,
                ),
                "low_confidence_text_ratio": round(
                    low_confidence_chars / total_chars
                    if total_chars
                    else 1.0,
                    4,
                ),
                # Aligned 1:1 with raw_text; None marks layout
                # whitespace that was not read from the page.
                "char_confidences": all_char_confidences,
            },
        }

        return result


if __name__ == "__main__":

    result = process_document(
        file_path=(
            "ocr/evaluation/test_documents/"
            "invoice_test.pdf"
        ),
        document_id="DOC-001",
        transaction_id="TXN-001",
    )

    print(
        "\n========== OCR PIPELINE RESULT =========="
    )

    print("\nDocument ID:")
    print(result["document_id"])

    print("\nTransaction ID:")
    print(result["transaction_id"])

    print("\nSource:")
    print(result["source"])

    print("\nOCR Confidence:")
    print(result["ocr"]["ocr_confidence"])

    print("\nRaw OCR Text:")
    print(result["ocr"]["raw_text"])

    print("\n==========================================")