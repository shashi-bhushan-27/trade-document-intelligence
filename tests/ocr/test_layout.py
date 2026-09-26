"""Row/column reconstruction from OCR line boxes (ocr/engine/layout.py)."""

from __future__ import annotations

from ocr.engine.layout import reconstruct_layout
from ocr.engine.result import OCRTextBlock


def block(text, x, y, confidence=0.99, char_confidences=None, width_per_char=10, height=20):
    return OCRTextBlock(
        text=text,
        confidence=confidence,
        bounding_box=[x, y, x + len(text) * width_per_char, y + height],
        char_confidences=char_confidences or [],
    )


def test_interleaved_columns_are_put_back_on_their_rows():
    # PaddleOCR returns boxes in detection order, interleaving the columns.
    blocks = [
        block("Siddhi Trade Solutions", 0, 0),
        block("Invoice No.", 500, 2),
        block("A35/2 Bhagwati Villa", 0, 30),
        block("STS/25-26/8", 500, 31),
    ]

    text, _ = reconstruct_layout(blocks)
    rows = text.split("\n")

    assert len(rows) == 2
    assert rows[0].startswith("Siddhi Trade Solutions") and rows[0].endswith("Invoice No.")
    assert rows[1].startswith("A35/2 Bhagwati Villa") and rows[1].endswith("STS/25-26/8")
    # Values stay under their headings.
    assert rows[0].index("Invoice No.") == rows[1].index("STS/25-26/8")


def test_cells_on_a_row_are_separated_by_at_least_two_spaces():
    text, _ = reconstruct_layout([block("Invoice", 0, 0), block("No.", 71, 0)])

    assert text == "Invoice  No."


def test_char_confidences_stay_aligned_with_the_text():
    blocks = [
        block("AB", 0, 0, char_confidences=[0.9, 0.4]),
        block("CD", 300, 0, confidence=0.7),
        block("EF", 0, 30, char_confidences=[1.0, 0.5]),
    ]

    text, confidences = reconstruct_layout(blocks)

    assert len(text) == len(confidences)
    by_char = {ch: conf for ch, conf in zip(text, confidences) if not ch.isspace()}
    assert by_char == {"A": 0.9, "B": 0.4, "C": 0.7, "D": 0.7, "E": 1.0, "F": 0.5}
    # Padding and line breaks were not read from the page.
    assert all(conf is None for ch, conf in zip(text, confidences) if ch.isspace())


def test_blocks_without_boxes_are_kept_on_their_own_lines():
    text, confidences = reconstruct_layout(
        [block("Header", 0, 0), OCRTextBlock(text="no box", confidence=0.8)]
    )

    assert text.split("\n") == ["Header", "no box"]
    assert len(confidences) == len(text)
