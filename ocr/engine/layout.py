"""Rebuild a page's rows and columns from OCR line boxes.

PaddleOCR returns one text box per detected line, in detection order. On a
table-layout document (every Indian tax invoice) that interleaves columns:
"Invoice No." and its value "STS/25-26/8" come out several lines apart, so
neither label-anchored rules nor an LLM can pair them reliably. Placing
each box on a row by its vertical position and padding it to its column by
its horizontal position restores what a person sees:

    Siddhi Trade Solutions      Invoice No.     e-Way Bill No.     Dated
    A35/2 Bhagwati Villa        STS/25-26/8     721517232127       8-Apr-25

Blocks in one row are separated by at least two spaces, which the
extraction rules already treat as a column boundary.
"""

from __future__ import annotations

from statistics import median

from ocr.engine.result import OCRTextBlock

# Boxes whose vertical centers are within this fraction of a typical line
# height of each other are on the same row.
_SAME_ROW_TOLERANCE = 0.5
_COLUMN_GAP = 2


def _char_confidences(block: OCRTextBlock) -> list[float]:
    if len(block.char_confidences) == len(block.text):
        return list(block.char_confidences)
    return [block.confidence] * len(block.text)


def _center(block: OCRTextBlock) -> float:
    return (block.bounding_box[1] + block.bounding_box[3]) / 2


def reconstruct_layout(blocks: list[OCRTextBlock]) -> tuple[str, list[float | None]]:
    """Return (text, char_confidences) with rows and columns restored.

    char_confidences is aligned 1:1 with the text; padding and line breaks
    are None since they were not read from the page. Blocks without a
    usable box are appended afterwards, one per line.
    """
    placed = [block for block in blocks if block.text and len(block.bounding_box) == 4]
    unplaced = [block for block in blocks if block.text and len(block.bounding_box) != 4]

    rows: list[list[OCRTextBlock]] = []
    if placed:
        line_height = max(median(b.bounding_box[3] - b.bounding_box[1] for b in placed), 1)
        char_width = max(
            median((b.bounding_box[2] - b.bounding_box[0]) / len(b.text) for b in placed), 1
        )

        row_centers: list[float] = []
        for block in sorted(placed, key=_center):
            center = _center(block)
            if rows and abs(center - row_centers[-1]) <= line_height * _SAME_ROW_TOLERANCE:
                rows[-1].append(block)
                row_centers[-1] = sum(_center(b) for b in rows[-1]) / len(rows[-1])
            else:
                rows.append([block])
                row_centers.append(center)

    text_parts: list[str] = []
    confidences: list[float | None] = []

    def new_line() -> None:
        if text_parts:
            text_parts.append("\n")
            confidences.append(None)

    for row in rows:
        new_line()
        cursor = 0
        for position, block in enumerate(sorted(row, key=lambda b: b.bounding_box[0])):
            column = round(block.bounding_box[0] / char_width)
            padding = column - cursor if position == 0 else max(column - cursor, _COLUMN_GAP)
            padding = max(padding, 0)
            text_parts.append(" " * padding)
            confidences.extend([None] * padding)
            text_parts.append(block.text)
            confidences.extend(_char_confidences(block))
            cursor += padding + len(block.text)

    for block in unplaced:
        new_line()
        text_parts.append(block.text)
        confidences.extend(_char_confidences(block))

    return "".join(text_parts), confidences
