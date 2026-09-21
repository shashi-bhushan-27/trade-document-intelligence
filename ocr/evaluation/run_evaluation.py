from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import cv2

from ocr.engine.paddle_engine import PaddleOCREngine
from ocr.evaluation.evaluator import evaluate_text
from ocr.pdf.converter import pdf_to_images
from ocr.preprocessing.preprocess import preprocess_image
from ocr.validation.file_validator import validate_document


BASE_DIR = Path(__file__).resolve().parent

TEST_DOCUMENTS_DIR = (
    BASE_DIR / "test_documents"
)

GROUND_TRUTH_DIR = (
    BASE_DIR / "ground_truth"
)

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
}


def load_ground_truth(
    document_stem: str,
    page_number: int,
) -> str:
    """
    Load the ground-truth text for one document page.

    Example:
        invoice_002.pdf
        ->
        invoice_002_page_001.txt

        eway_bill_001.png
        ->
        eway_bill_001_page_001.txt
    """

    ground_truth_path = (
        GROUND_TRUTH_DIR
        / (
            f"{document_stem}"
            f"_page_{page_number:03d}.txt"
        )
    )

    if not ground_truth_path.exists():
        raise FileNotFoundError(
            "Ground-truth file not found: "
            f"{ground_truth_path}"
        )

    return ground_truth_path.read_text(
        encoding="utf-8"
    )


def get_document_type(
    document_path: Path,
) -> str:
    """
    Determine the document type from its filename.

    Current evaluation dataset:
        eway_bill_* -> E-Way Bill
        everything else -> Invoice

    This is only for evaluation reporting.
    It does not affect OCR processing.
    """
    name = document_path.stem.lower()

    if name.startswith("eway_bill"):
        return "E-Way Bill"

    if name.startswith("grn"):
        return "GRN"

    if name.startswith("invoice"):
        return "Invoice"

    return "Unknown"

    name = document_path.stem.lower()

    if name.startswith("eway_bill"):
        return "E-Way Bill"

    return "Invoice"


def evaluate_document(
    document_path: Path,
    ocr_engine: PaddleOCREngine,
) -> tuple[
    dict[str, float | int | str],
    list[dict[str, float | int]],
]:
    """
    Evaluate one PDF or image document.

    PDF:
        PDF
        -> page images
        -> preprocessing
        -> PaddleOCR
        -> evaluation

    Image:
        JPG/JPEG/PNG
        -> preprocessing
        -> PaddleOCR
        -> evaluation
    """

    print()
    print("=" * 65)
    print(
        f"DOCUMENT: {document_path.name}"
    )
    print("=" * 65)

    validate_document(
        str(document_path)
    )

    document_stem = document_path.stem

    page_results: list[
        dict[str, float | int]
    ] = []

    with TemporaryDirectory(
        prefix="ocr_evaluation_"
    ) as temp_dir:

        temp_dir_path = Path(temp_dir)

        # -------------------------------------------------
        # Prepare page images
        # -------------------------------------------------

        if document_path.suffix.lower() == ".pdf":

            pdf_pages_dir = (
                temp_dir_path / "pdf_pages"
            )

            image_paths = pdf_to_images(
                pdf_path=str(document_path),
                output_dir=str(pdf_pages_dir),
                dpi=200,
            )

        else:

            image_paths = [
                str(document_path)
            ]

        # -------------------------------------------------
        # Process every page
        # -------------------------------------------------

        for page_number, image_path in enumerate(
            image_paths,
            start=1,
        ):

            print(
                f"Processing page {page_number}..."
            )

            # ---------------------------------------------
            # Preprocessing
            # ---------------------------------------------

            processed_image = preprocess_image(
                image_path
            )

            processed_path = (
                temp_dir_path
                / (
                    f"processed_page_"
                    f"{page_number:03d}.png"
                )
            )

            success = cv2.imwrite(
                str(processed_path),
                processed_image,
            )

            if (
                not success
                or not processed_path.exists()
            ):
                raise RuntimeError(
                    "Failed to save processed "
                    f"image: {processed_path}"
                )

            # ---------------------------------------------
            # OCR
            # ---------------------------------------------

            ocr_result = (
                ocr_engine.extract_page_text(
                    image_path=str(
                        processed_path
                    ),
                    page_number=page_number,
                )
            )

            # ---------------------------------------------
            # Ground truth
            # ---------------------------------------------

            reference_text = load_ground_truth(
                document_stem=document_stem,
                page_number=page_number,
            )

            # ---------------------------------------------
            # Evaluation
            # ---------------------------------------------

            metrics = evaluate_text(
                reference=reference_text,
                prediction=ocr_result.raw_text,
            )

            page_results.append(
                {
                    "page": page_number,
                    "ocr_confidence": (
                        ocr_result.confidence
                    ),
                    "cer": metrics["cer"],
                    "wer": metrics["wer"],
                    "similarity": (
                        metrics["similarity"]
                    ),
                    "content_precision": (
                        metrics[
                            "content_precision"
                        ]
                    ),
                    "content_recall": (
                        metrics[
                            "content_recall"
                        ]
                    ),
                    "content_f1": (
                        metrics[
                            "content_f1"
                        ]
                    ),
                }
            )

    # -----------------------------------------------------
    # Document-level averages
    # -----------------------------------------------------

    page_count = len(page_results)

    if page_count == 0:
        raise RuntimeError(
            "No pages were evaluated in "
            f"{document_path.name}"
        )

    average_confidence = (
        sum(
            float(
                result["ocr_confidence"]
            )
            for result in page_results
        )
        / page_count
    )

    average_cer = (
        sum(
            float(result["cer"])
            for result in page_results
        )
        / page_count
    )

    average_wer = (
        sum(
            float(result["wer"])
            for result in page_results
        )
        / page_count
    )

    average_similarity = (
        sum(
            float(result["similarity"])
            for result in page_results
        )
        / page_count
    )

    average_precision = (
        sum(
            float(
                result["content_precision"]
            )
            for result in page_results
        )
        / page_count
    )

    average_recall = (
        sum(
            float(
                result["content_recall"]
            )
            for result in page_results
        )
        / page_count
    )

    average_f1 = (
        sum(
            float(
                result["content_f1"]
            )
            for result in page_results
        )
        / page_count
    )

    # -----------------------------------------------------
    # Print page-level results
    # -----------------------------------------------------

    print()
    print("-" * 65)
    print("PAGE RESULTS")
    print("-" * 65)

    for result in page_results:

        print()
        print(
            f"Page {result['page']}"
        )

        print(
            "  OCR Confidence : "
            f"{float(result['ocr_confidence']):.4f}"
        )

        print(
            "  CER            : "
            f"{float(result['cer']):.4f}"
        )

        print(
            "  WER            : "
            f"{float(result['wer']):.4f}"
        )

        print(
            "  Similarity     : "
            f"{float(result['similarity']):.4f}"
        )

        print(
            "  Content Precision: "
            f"{float(result['content_precision']):.4f}"
        )

        print(
            "  Content Recall   : "
            f"{float(result['content_recall']):.4f}"
        )

        print(
            "  Content F1       : "
            f"{float(result['content_f1']):.4f}"
        )

    # -----------------------------------------------------
    # Print document summary
    # -----------------------------------------------------

    print()
    print("-" * 65)
    print("DOCUMENT SUMMARY")
    print("-" * 65)

    print(
        f"Document type            : "
        f"{get_document_type(document_path)}"
    )

    print(
        f"Pages evaluated          : "
        f"{page_count}"
    )

    print(
        f"Average OCR confidence   : "
        f"{average_confidence:.4f}"
    )

    print(
        f"Average CER              : "
        f"{average_cer:.4f}"
    )

    print(
        f"Average WER              : "
        f"{average_wer:.4f}"
    )

    print(
        f"Average similarity       : "
        f"{average_similarity:.4f}"
    )

    print(
        f"Average content precision: "
        f"{average_precision:.4f}"
    )

    print(
        f"Average content recall   : "
        f"{average_recall:.4f}"
    )

    print(
        f"Average content F1       : "
        f"{average_f1:.4f}"
    )

    print("-" * 65)

    document_summary = {
        "document": document_path.name,
        "document_type": get_document_type(
            document_path
        ),
        "pages": page_count,
        "average_ocr_confidence": (
            average_confidence
        ),
        "average_cer": average_cer,
        "average_wer": average_wer,
        "average_similarity": (
            average_similarity
        ),
        "average_content_precision": (
            average_precision
        ),
        "average_content_recall": (
            average_recall
        ),
        "average_content_f1": (
            average_f1
        ),
    }

    return (
        document_summary,
        page_results,
    )


def calculate_average(
    results: list[dict[str, float | int]],
    key: str,
) -> float:
    """
    Calculate the average of one metric across pages.
    """

    if not results:
        return 0.0

    return sum(
        float(result[key])
        for result in results
    ) / len(results)


def print_document_type_summary(
    document_results: list[
        dict[str, float | int | str]
    ],
) -> None:
    """
    Print document-type-level summaries.

    Each document is weighted by its number of pages.
    """

    document_types = sorted(
        {
            str(
                result["document_type"]
            )
            for result in document_results
        }
    )

    print()
    print()
    print("=" * 65)
    print("DOCUMENT TYPE SUMMARY")
    print("=" * 65)

    for document_type in document_types:

        matching_documents = [
            result
            for result in document_results
            if result["document_type"]
            == document_type
        ]

        total_documents = len(
            matching_documents
        )

        total_pages = sum(
            int(result["pages"])
            for result in matching_documents
        )

        if total_documents == 0:
            continue

        # Weight every document according to its
        # number of evaluated pages.
        total_weight = total_pages

        confidence = sum(
            float(
                result[
                    "average_ocr_confidence"
                ]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        cer = sum(
            float(
                result["average_cer"]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        wer = sum(
            float(
                result["average_wer"]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        similarity = sum(
            float(
                result["average_similarity"]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        precision = sum(
            float(
                result[
                    "average_content_precision"
                ]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        recall = sum(
            float(
                result[
                    "average_content_recall"
                ]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        f1 = sum(
            float(
                result[
                    "average_content_f1"
                ]
            )
            * int(result["pages"])
            for result in matching_documents
        ) / total_weight

        print()
        print(
            f"{document_type}"
        )

        print(
            f"  Documents : "
            f"{total_documents}"
        )

        print(
            f"  Pages     : "
            f"{total_pages}"
        )

        print(
            f"  OCR Confidence: "
            f"{confidence:.4f}"
        )

        print(
            f"  CER          : "
            f"{cer:.4f}"
        )

        print(
            f"  WER          : "
            f"{wer:.4f}"
        )

        print(
            f"  Similarity   : "
            f"{similarity:.4f}"
        )

        print(
            f"  Content Precision: "
            f"{precision:.4f}"
        )

        print(
            f"  Content Recall   : "
            f"{recall:.4f}"
        )

        print(
            f"  Content F1       : "
            f"{f1:.4f}"
        )


def main() -> None:
    """
    Evaluate every supported document in the
    test-documents directory.
    """

    # -----------------------------------------------------
    # Check directories
    # -----------------------------------------------------

    if not TEST_DOCUMENTS_DIR.exists():
        raise FileNotFoundError(
            "Test documents directory not found: "
            f"{TEST_DOCUMENTS_DIR}"
        )

    if not GROUND_TRUTH_DIR.exists():
        raise FileNotFoundError(
            "Ground-truth directory not found: "
            f"{GROUND_TRUTH_DIR}"
        )

    # -----------------------------------------------------
    # Find supported documents
    # -----------------------------------------------------

    document_files = sorted(
        path
        for path in TEST_DOCUMENTS_DIR.iterdir()
        if (
            path.is_file()
            and path.suffix.lower()
            in SUPPORTED_EXTENSIONS
        )
    )

    if not document_files:
        raise FileNotFoundError(
            "No supported documents found in: "
            f"{TEST_DOCUMENTS_DIR}"
        )

    # -----------------------------------------------------
    # Dataset header
    # -----------------------------------------------------

    print()
    print("=" * 65)
    print("OCR DATASET EVALUATION")
    print("=" * 65)

    print(
        f"Documents found: "
        f"{len(document_files)}"
    )

    for document_file in document_files:

        print(
            f"  - {document_file.name}"
        )

    # -----------------------------------------------------
    # Create ONE OCR engine
    # -----------------------------------------------------

    ocr_engine = PaddleOCREngine()

    document_results: list[
        dict[str, float | int | str]
    ] = []

    all_page_results: list[
        dict[str, float | int]
    ] = []

    # -----------------------------------------------------
    # Evaluate every document
    # -----------------------------------------------------

    for document_file in document_files:

        document_result, page_results = (
            evaluate_document(
                document_path=document_file,
                ocr_engine=ocr_engine,
            )
        )

        document_results.append(
            document_result
        )

        # Add document-level identification to every
        # page result so the complete dataset can be
        # evaluated page-by-page.
        for page_result in page_results:

            page_result_with_document = {
                "document": document_file.name,
                "document_type": (
                    get_document_type(
                        document_file
                    )
                ),
                **page_result,
            }

            all_page_results.append(
                page_result_with_document
            )

    # -----------------------------------------------------
    # Document type summaries
    # -----------------------------------------------------

    print_document_type_summary(
        document_results
    )

    # -----------------------------------------------------
    # True page-weighted dataset averages
    # -----------------------------------------------------

    total_documents = len(
        document_results
    )

    total_pages = len(
        all_page_results
    )

    if total_pages == 0:
        raise RuntimeError(
            "No pages were evaluated."
        )

    dataset_average_confidence = (
        calculate_average(
            all_page_results,
            "ocr_confidence",
        )
    )

    dataset_average_cer = (
        calculate_average(
            all_page_results,
            "cer",
        )
    )

    dataset_average_wer = (
        calculate_average(
            all_page_results,
            "wer",
        )
    )

    dataset_average_similarity = (
        calculate_average(
            all_page_results,
            "similarity",
        )
    )

    dataset_average_precision = (
        calculate_average(
            all_page_results,
            "content_precision",
        )
    )

    dataset_average_recall = (
        calculate_average(
            all_page_results,
            "content_recall",
        )
    )

    dataset_average_f1 = (
        calculate_average(
            all_page_results,
            "content_f1",
        )
    )

    # -----------------------------------------------------
    # Final dataset summary
    # -----------------------------------------------------

    print()
    print()
    print("=" * 65)
    print("OVERALL DATASET SUMMARY")
    print("=" * 65)

    print(
        f"Documents evaluated       : "
        f"{total_documents}"
    )

    print(
        f"Pages evaluated           : "
        f"{total_pages}"
    )

    print(
        f"Average OCR confidence    : "
        f"{dataset_average_confidence:.4f}"
    )

    print(
        f"Average CER               : "
        f"{dataset_average_cer:.4f}"
    )

    print(
        f"Average WER               : "
        f"{dataset_average_wer:.4f}"
    )

    print(
        f"Average similarity        : "
        f"{dataset_average_similarity:.4f}"
    )

    print(
        f"Average content precision : "
        f"{dataset_average_precision:.4f}"
    )

    print(
        f"Average content recall    : "
        f"{dataset_average_recall:.4f}"
    )

    print(
        f"Average content F1        : "
        f"{dataset_average_f1:.4f}"
    )

    print("=" * 65)


if __name__ == "__main__":
    main()