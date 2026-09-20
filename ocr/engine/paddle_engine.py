import os
from typing import Any

os.environ["FLAGS_enable_pir_api"] = "0"

from paddleocr import PaddleOCR

from ocr.engine.result import (
    OCRPageResult,
    OCRTextBlock,
)


class PaddleOCREngine:
    """Reusable OCR engine wrapper around PaddleOCR."""

    def __init__(self) -> None:
        self.ocr = PaddleOCR(
            lang="en",
            device="cpu",
            enable_mkldnn=False,

            # Document-level processing
            use_doc_orientation_classify=True,
            use_doc_unwarping=True,

            # Text-line orientation
            use_textline_orientation=True,

            # Keep all recognized text, including
            # low-confidence results.
            text_rec_score_thresh=0.0,

            # Request word-level box information.
            return_word_box=True,
        )

    def extract_page_text(
        self,
        image_path: str,
        page_number: int,
    ) -> OCRPageResult:

        result = self.ocr.predict(
            image_path,

            # Explicitly enable the same capabilities
            # during prediction.
            use_doc_orientation_classify=True,
            use_doc_unwarping=True,
            use_textline_orientation=True,

            # Do not discard low-confidence text.
            text_rec_score_thresh=0.0,

            # Preserve word-level information.
            return_word_box=True,
        )

        text_blocks: list[OCRTextBlock] = []
        confidences: list[float] = []

        page_width: int | None = None
        page_height: int | None = None
        orientation_angle: int | None = None

        for page_result in result:

            data = page_result.json

            if callable(data):
                data = data()

            ocr_data = data.get("res", data)

            recognized_texts = ocr_data.get(
                "rec_texts",
                [],
            )

            recognized_scores = ocr_data.get(
                "rec_scores",
                [],
            )

            recognized_boxes = ocr_data.get(
                "rec_boxes",
                [],
            )

            # -------------------------------------------------
            # Page dimensions
            # -------------------------------------------------

            input_path = ocr_data.get(
                "input_path"
            )

            # PaddleOCR does not guarantee that dimensions
            # are exposed in the result, so we only store
            # them when available.
            page_width = ocr_data.get(
                "width",
                page_width,
            )

            page_height = ocr_data.get(
                "height",
                page_height,
            )

            # -------------------------------------------------
            # Document orientation
            # -------------------------------------------------

            orientation_result = ocr_data.get(
                "doc_preprocessor_res"
            )

            if isinstance(
                orientation_result,
                dict,
            ):
                angle = orientation_result.get(
                    "angle"
                )

                if angle is not None:
                    try:
                        orientation_angle = int(
                            angle
                        )
                    except (
                        TypeError,
                        ValueError,
                    ):
                        orientation_angle = None

            # -------------------------------------------------
            # OCR text + confidence + bounding boxes
            # -------------------------------------------------

            for index, (
                text,
                score,
            ) in enumerate(
                zip(
                    recognized_texts,
                    recognized_scores,
                )
            ):

                if not text:
                    continue

                cleaned_text = str(
                    text
                ).strip()

                if not cleaned_text:
                    continue

                confidence = float(score)

                confidences.append(
                    confidence
                )

                bounding_box: list[int] = []

                if index < len(
                    recognized_boxes
                ):
                    box = recognized_boxes[
                        index
                    ]

                    try:
                        bounding_box = [
                            int(value)
                            for value in box
                        ]
                    except (
                        TypeError,
                        ValueError,
                    ):
                        bounding_box = []

                text_blocks.append(
                    OCRTextBlock(
                        text=cleaned_text,
                        confidence=round(
                            confidence,
                            4,
                        ),
                        bounding_box=bounding_box,
                    )
                )

        # -----------------------------------------------------
        # Build raw text
        # -----------------------------------------------------

        raw_text = "\n".join(
            block.text
            for block in text_blocks
        )

        # -----------------------------------------------------
        # Page-level confidence
        # -----------------------------------------------------

        overall_confidence = (
            sum(confidences)
            / len(confidences)
            if confidences
            else 0.0
        )

        return OCRPageResult(
            page_number=page_number,
            raw_text=raw_text,
            confidence=round(
                overall_confidence,
                4,
            ),
            text_blocks=text_blocks,
            page_width=page_width,
            page_height=page_height,
            orientation_angle=orientation_angle,
            metadata={
                "source_path": input_path,
                "text_block_count": len(
                    text_blocks
                ),
            },
        )

    def extract_text(
        self,
        image_path: str,
    ) -> dict[str, Any]:

        page_result = self.extract_page_text(
            image_path=image_path,
            page_number=1,
        )

        return {
            "raw_text": page_result.raw_text,
            "ocr_confidence": page_result.confidence,
        }