from dataclasses import dataclass, field
from typing import Any


@dataclass
class OCRTextBlock:
    """One recognized OCR text block with its position and confidence."""

    text: str
    confidence: float
    bounding_box: list[int] = field(default_factory=list)
    # One recognition probability per character of `text`, when the
    # recognizer exposes them (see paddle_engine); empty otherwise.
    char_confidences: list[float] = field(default_factory=list)


@dataclass
class OCRPageResult:
    """OCR result for a single document page."""

    page_number: int
    raw_text: str
    confidence: float
    text_blocks: list[OCRTextBlock] = field(
        default_factory=list
    )

    # Aligned 1:1 with raw_text: each character's recognition
    # confidence, or None for layout whitespace that was not read
    # from the page (column padding, line breaks).
    char_confidences: list[float | None] = field(
        default_factory=list
    )

    page_width: int | None = None
    page_height: int | None = None

    orientation_angle: int | None = None
    metadata: dict[str, Any] = field(
        default_factory=dict
    )