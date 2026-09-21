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
    print("UPGRADED PADDLEOCR SINGLE-DOCUMENT TEST")
    print("=" * 70)
    print(f"Document: {DOCUMENT}")
    print()

    print("Initializing OCR engine...")
    engine = PaddleOCREngine()
    print("Engine initialized.")
    print()

    print("Running OCR on ONE document...")
    print("Please wait...")
    print()

    result = engine.ocr.predict(
        str(DOCUMENT),
        use_doc_orientation_classify=True,
        use_doc_unwarping=True,
        use_textline_orientation=True,
        text_rec_score_thresh=0.0,
        return_word_box=True,
    )

    print("=" * 70)
    print("RESULT STRUCTURE")
    print("=" * 70)

    for page_number, page_result in enumerate(
        result,
        start=1,
    ):
        print(f"\nPAGE {page_number}")
        print("-" * 70)

        data = page_result.json

        if callable(data):
            data = data()

        print("Top-level keys:")
        print(list(data.keys()))

        ocr_data = data.get("res", data)

        print("\nOCR result keys:")
        print(list(ocr_data.keys()))

        recognized_texts = ocr_data.get(
            "rec_texts",
            [],
        )

        recognized_scores = ocr_data.get(
            "rec_scores",
            [],
        )

        print(
            f"\nRecognized text segments: "
            f"{len(recognized_texts)}"
        )

        print(
            f"Recognition scores: "
            f"{len(recognized_scores)}"
        )

        print("\nFIRST 20 OCR SEGMENTS")
        print("-" * 70)

        for index, (text, score) in enumerate(
            zip(
                recognized_texts,
                recognized_scores,
            ),
            start=1,
        ):
            print(
                f"{index:02d}. "
                f"confidence={float(score):.4f} "
                f"text={text!r}"
            )

            if index >= 20:
                break

        print("\nRAW OCR TEXT")
        print("-" * 70)

        raw_text = "\n".join(
            str(text).strip()
            for text in recognized_texts
            if text and str(text).strip()
        )

        print(raw_text)

    print("\n" + "=" * 70)
    print("TEST COMPLETED")
    print("=" * 70)


if __name__ == "__main__":
    main()