from pathlib import Path

from ocr.engine.paddle_engine import PaddleOCREngine


DOCUMENT = Path(
    "ocr/evaluation/test_documents/grn_001.png"
)


def main() -> None:
    if not DOCUMENT.exists():
        raise FileNotFoundError(
            f"Test document not found: {DOCUMENT}"
        )

    print("=" * 70)
    print("PHASE A - INTERNAL OCR STRUCTURE CHECK")
    print("=" * 70)
    print(f"Document: {DOCUMENT}")
    print()

    print("Initializing OCR engine...")
    engine = PaddleOCREngine()
    print("Engine initialized.")
    print()

    print("Running OCR on ONE GRN document...")
    print("Please wait...")
    print()

    page_result = engine.extract_page_text(
        image_path=str(DOCUMENT),
        page_number=1,
    )

    print("=" * 70)
    print("PHASE A RESULT")
    print("=" * 70)

    print(f"\nPage number: {page_result.page_number}")
    print(f"Overall confidence: {page_result.confidence}")
    print(f"Text blocks: {len(page_result.text_blocks)}")

    print(f"Page width: {page_result.page_width}")
    print(f"Page height: {page_result.page_height}")
    print(f"Orientation angle: {page_result.orientation_angle}")

    print("\nMetadata:")
    print(page_result.metadata)

    print("\nFIRST 10 TEXT BLOCKS")
    print("-" * 70)

    for index, block in enumerate(
        page_result.text_blocks[:10],
        start=1,
    ):
        print(
            f"{index:02d}. "
            f"confidence={block.confidence:.4f} "
            f"bbox={block.bounding_box} "
            f"text={block.text!r}"
        )

    print("\nRAW TEXT PREVIEW")
    print("-" * 70)

    print(
        page_result.raw_text[:1000]
    )

    print("\n" + "=" * 70)
    print("PHASE A CHECK COMPLETED")
    print("=" * 70)


if __name__ == "__main__":
    main()