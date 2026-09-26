import logging
import os
import threading
from collections import defaultdict, deque
from typing import Any

import numpy as np

os.environ["FLAGS_enable_pir_api"] = "0"

from paddleocr import PaddleOCR

from ocr.engine.layout import reconstruct_layout
from ocr.engine.result import (
    OCRPageResult,
    OCRTextBlock,
)

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Character-level confidence
#
# The recognizer computes one probability per decoded character, then
# PaddleX's BaseRecLabelDecode.decode averages them into the single
# per-line score the pipeline returns. This wraps decode to also record
# the per-character list. It relies on PaddleX internals (verified on
# paddlex 3.7.2), so every step is guarded: if the hook can't install or
# a captured list doesn't line up with its text, that line just falls
# back to its line score for every character - never an OCR failure.
# --------------------------------------------------------------------------

_capture_lock = threading.Lock()
_captured: list[tuple[str, list[float]]] | None = None


def _install_char_confidence_hook() -> bool:
    try:
        from paddlex.inference.models.text_recognition import processors
    except ImportError:
        logger.warning("character-level OCR confidence unavailable: PaddleX decoder not found")
        return False

    decoder = processors.BaseRecLabelDecode
    original = decoder.decode
    if getattr(original, "_records_char_confidences", False):
        return True

    def decode(self, text_index, text_prob=None, is_remove_duplicate=False, return_word_box=False):
        results = original(self, text_index, text_prob, is_remove_duplicate, return_word_box)
        sink = _captured
        if sink is None or text_prob is None or getattr(self, "reverse", False):
            return results
        try:
            ignored = self.get_ignored_tokens()
            for batch_index, result in enumerate(results):
                indices = np.asarray(text_index[batch_index])
                selection = np.ones(len(indices), dtype=bool)
                if is_remove_duplicate:
                    selection[1:] = indices[1:] != indices[:-1]
                for token in ignored:
                    selection &= indices != token
                probabilities = [float(p) for p in np.asarray(text_prob[batch_index])[selection]]
                if len(probabilities) == len(result[0]):
                    sink.append((result[0], probabilities))
        except Exception:
            logger.debug("could not record character confidences", exc_info=True)
        return results

    decode._records_char_confidences = True
    decoder.decode = decode
    return True


def _match_char_confidences(
    texts: list[str], captured: list[tuple[str, list[float]]]
) -> list[list[float]]:
    """Pair each recognized line with its captured character list.

    The recognizer may batch (and so decode) lines in a different order
    from the one the pipeline returns them in, so lines are matched by
    their text; identical lines are consumed in order.
    """
    by_text: dict[str, deque[list[float]]] = defaultdict(deque)
    for text, probabilities in captured:
        by_text[text].append(probabilities)
    return [by_text[text].popleft() if by_text[text] else [] for text in texts]


class PaddleOCREngine:
    """Reusable OCR engine wrapper around PaddleOCR."""

    def __init__(self) -> None:
        self.char_confidence_available = _install_char_confidence_hook()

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

        global _captured

        # One page at a time: the capture sink is shared module state,
        # and the engine instance is shared across callers anyway.
        with _capture_lock:
            _captured = []
            try:
                result = list(
                    self.ocr.predict(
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
                )
            finally:
                captured = _captured
                _captured = None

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

            line_char_confidences = _match_char_confidences(
                [str(text) for text in recognized_texts],
                captured,
            )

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

                # Trim the per-character list the same way the
                # text was trimmed, so the two stay aligned.
                char_confidences = line_char_confidences[index]
                if len(char_confidences) == len(str(text)):
                    leading = len(str(text)) - len(str(text).lstrip())
                    char_confidences = [
                        round(value, 4)
                        for value in char_confidences[
                            leading:leading + len(cleaned_text)
                        ]
                    ]
                else:
                    char_confidences = []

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
                        char_confidences=char_confidences,
                    )
                )

        # -----------------------------------------------------
        # Build raw text, with rows and columns restored from
        # the line boxes (see ocr/engine/layout.py)
        # -----------------------------------------------------

        raw_text, char_confidences = reconstruct_layout(
            text_blocks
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
            char_confidences=char_confidences,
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