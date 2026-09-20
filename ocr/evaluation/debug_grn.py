from pathlib import Path
from tempfile import TemporaryDirectory

import cv2

from ocr.engine.paddle_engine import PaddleOCREngine
from ocr.evaluation.evaluator import evaluate_text
from ocr.preprocessing.preprocess import preprocess_image


BASE_DIR = Path(__file__).resolve().parent

DOCUMENT_PATH = (
    BASE_DIR
    / "test_documents"
    / "grn_001.png"
)

GROUND_TRUTH_PATH = (
    BASE_DIR
    / "ground_truth"
    / "grn_001_page_001.txt"
)


def main() -> None:
    print()
    print("=" * 70)
    print("GRN 001 OCR DIAGNOSTIC")
    print("=" * 70)

    print()
    print("Document:")
    print(DOCUMENT_PATH)

    print()
    print("Loading OCR engine...")

    ocr_engine = PaddleOCREngine()

    with TemporaryDirectory(
        prefix="grn_debug_"
    ) as temp_dir:

        temp_dir_path = Path(temp_dir)

        print()
        print("Preprocessing image...")

        processed_image = preprocess_image(
            str(DOCUMENT_PATH)
        )

        processed_path = (
            temp_dir_path
            / "grn_001_processed.png"
        )

        success = cv2.imwrite(
            str(processed_path),
            processed_image,
        )

        if not success:
            raise RuntimeError(
                "Failed to save processed image."
            )

        print("Running PaddleOCR...")

        result = ocr_engine.extract_page_text(
            image_path=str(processed_path),
            page_number=1,
        )

        ground_truth = (
            GROUND_TRUTH_PATH.read_text(
                encoding="utf-8"
            )
        )

        metrics = evaluate_text(
            reference=ground_truth,
            prediction=result.raw_text,
        )

        print()
        print("=" * 70)
        print("OCR RESULT")
        print("=" * 70)

        print()
        print(
            "OCR Confidence:",
            result.confidence,
        )

        print()
        print("RAW OCR TEXT")
        print("-" * 70)
        print(result.raw_text)
        print("-" * 70)

        print()
        print("GROUND TRUTH")
        print("-" * 70)
        print(ground_truth)
        print("-" * 70)

        print()
        print("METRICS")
        print("-" * 70)

        print(
            "CER:",
            metrics["cer"],
        )

        print(
            "WER:",
            metrics["wer"],
        )

        print(
            "Similarity:",
            metrics["similarity"],
        )

        print(
            "Content Precision:",
            metrics["content_precision"],
        )

        print(
            "Content Recall:",
            metrics["content_recall"],
        )

        print(
            "Content F1:",
            metrics["content_f1"],
        )

        print()
        print("=" * 70)
        print("DIAGNOSTIC COMPLETE")
        print("=" * 70)


if __name__ == "__main__":
    main()