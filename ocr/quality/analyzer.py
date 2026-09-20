from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class ImageQuality:
    """Basic quality measurements for a document image."""

    width: int
    height: int

    blur_score: float
    brightness: float
    contrast: float

    megapixels: float

    blur_level: str
    brightness_level: str
    contrast_level: str
    resolution_level: str


def _classify_blur(
    blur_score: float,
) -> str:
    """
    Classify image sharpness using the variance
    of the Laplacian.

    Higher values generally indicate stronger
    edge detail and therefore a sharper image.
    """

    if blur_score < 80:
        return "severe"

    if blur_score < 150:
        return "moderate"

    return "acceptable"


def _classify_brightness(
    brightness: float,
) -> str:

    if brightness < 70:
        return "dark"

    if brightness > 200:
        return "bright"

    return "normal"


def _classify_contrast(
    contrast: float,
) -> str:

    if contrast < 30:
        return "low"

    if contrast < 55:
        return "moderate"

    return "good"


def _classify_resolution(
    width: int,
    height: int,
) -> str:

    megapixels = (
        width * height
    ) / 1_000_000

    if megapixels < 1.0:
        return "low"

    if megapixels < 2.0:
        return "moderate"

    return "good"


def analyze_image_quality(
    image: np.ndarray,
) -> ImageQuality:
    """
    Analyze basic visual quality characteristics
    of a document image.

    The function does not modify the image.
    """

    if image is None:
        raise ValueError(
            "Image cannot be None."
        )

    if image.size == 0:
        raise ValueError(
            "Image cannot be empty."
        )

    height, width = image.shape[:2]

    if len(image.shape) == 3:
        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY,
        )
    else:
        gray = image

    # --------------------------------------------------
    # Blur / sharpness
    # --------------------------------------------------

    blur_score = float(
        cv2.Laplacian(
            gray,
            cv2.CV_64F,
        ).var()
    )

    # --------------------------------------------------
    # Brightness
    # --------------------------------------------------

    brightness = float(
        np.mean(gray)
    )

    # --------------------------------------------------
    # Contrast
    # --------------------------------------------------

    contrast = float(
        np.std(gray)
    )

    # --------------------------------------------------
    # Resolution
    # --------------------------------------------------

    megapixels = (
        width * height
    ) / 1_000_000

    return ImageQuality(
        width=width,
        height=height,
        blur_score=round(
            blur_score,
            2,
        ),
        brightness=round(
            brightness,
            2,
        ),
        contrast=round(
            contrast,
            2,
        ),
        megapixels=round(
            megapixels,
            3,
        ),
        blur_level=_classify_blur(
            blur_score
        ),
        brightness_level=_classify_brightness(
            brightness
        ),
        contrast_level=_classify_contrast(
            contrast
        ),
        resolution_level=_classify_resolution(
            width,
            height,
        ),
    )