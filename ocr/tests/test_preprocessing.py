from pathlib import Path

import cv2
import numpy as np

from ocr.preprocessing.preprocess import (
    _deskew_image,
    preprocess_image,
)


TEST_IMAGE = Path(
    "ocr/evaluation/test_documents/eway_bill_001.png"
)


def test_preprocess_image():
    processed_image = preprocess_image(
        str(TEST_IMAGE)
    )

    assert processed_image is not None
    assert len(processed_image.shape) == 2


def test_deskew_image():
    # Create a simple synthetic document-like image.
    image = np.ones(
        (500, 800),
        dtype=np.uint8,
    ) * 255

    cv2.putText(
        image,
        "INVOICE TEST",
        (100, 250),
        cv2.FONT_HERSHEY_SIMPLEX,
        2,
        0,
        3,
        cv2.LINE_AA,
    )

    # Rotate the image slightly.
    height, width = image.shape

    center = (
        width // 2,
        height // 2,
    )

    rotation_matrix = cv2.getRotationMatrix2D(
        center,
        5,
        1.0,
    )

    rotated = cv2.warpAffine(
        image,
        rotation_matrix,
        (width, height),
        borderValue=255,
    )

    # Run deskewing.
    corrected = _deskew_image(rotated)

    assert corrected is not None
    assert corrected.shape == rotated.shape
    assert corrected.dtype == rotated.dtype