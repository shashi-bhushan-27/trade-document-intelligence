from pathlib import Path

import cv2
import numpy as np


def _deskew_image(image: np.ndarray) -> np.ndarray:
    """
    Correct small rotations/skew in a document image.

    The function estimates the angle of the text using
    foreground pixels and rotates the image accordingly.
    """

    # Create a binary image where dark text becomes white.
    _, binary = cv2.threshold(
        image,
        0,
        255,
        cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU,
    )

    # Find coordinates of foreground pixels.
    coordinates = np.column_stack(
        np.where(binary > 0)
    )

    # Not enough text/pixels to estimate an angle.
    if len(coordinates) < 20:
        return image

    # Estimate the skew angle.
    angle = cv2.minAreaRect(
        coordinates.astype(np.float32)
    )[-1]

    # OpenCV returns angles in a range that needs adjustment.
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle

    # Ignore extremely large angles.
    # Such images are more likely to need orientation correction
    # rather than normal deskewing.
    if abs(angle) > 15:
        return image

    height, width = image.shape[:2]

    center = (width // 2, height // 2)

    rotation_matrix = cv2.getRotationMatrix2D(
        center,
        angle,
        1.0,
    )

    rotated = cv2.warpAffine(
        image,
        rotation_matrix,
        (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )

    return rotated


def preprocess_image(
    image_path: str,
) -> cv2.typing.MatLike:
    """
    Preprocess a document image before sending it to OCR.

    Steps:
    1. Read image
    2. Resize if necessary
    3. Convert to grayscale
    4. Denoise
    5. Improve contrast
    6. Deskew small rotations
    """

    image_path = Path(image_path)

    # ---------------------------------------------------------
    # 1. Read image
    # ---------------------------------------------------------

    image = cv2.imread(str(image_path))

    if image is None:
        raise ValueError(
            f"Unable to read image: {image_path}"
        )

    # ---------------------------------------------------------
    # 2. Resize large images
    # ---------------------------------------------------------

    height, width = image.shape[:2]

    max_width = 2000

    if width > max_width:
        scale = max_width / width

        new_width = int(width * scale)
        new_height = int(height * scale)

        image = cv2.resize(
            image,
            (new_width, new_height),
            interpolation=cv2.INTER_AREA,
        )

    # ---------------------------------------------------------
    # 3. Convert to grayscale
    # ---------------------------------------------------------

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY,
    )

    # ---------------------------------------------------------
    # 4. Remove small noise
    # ---------------------------------------------------------

    denoised = cv2.fastNlMeansDenoising(
        gray,
        None,
        h=10,
        templateWindowSize=7,
        searchWindowSize=21,
    )

    # ---------------------------------------------------------
    # 5. Improve local contrast
    # ---------------------------------------------------------

    clahe = cv2.createCLAHE(
        clipLimit=2.0,
        tileGridSize=(8, 8),
    )

    enhanced = clahe.apply(denoised)

    # ---------------------------------------------------------
    # 6. Correct small document skew
    # ---------------------------------------------------------

    deskewed = _deskew_image(enhanced)

    return deskewed