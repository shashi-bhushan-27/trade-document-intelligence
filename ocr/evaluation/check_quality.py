from pathlib import Path

import cv2

from ocr.quality.analyzer import analyze_image_quality


DOCUMENT = Path(
    "ocr/evaluation/test_documents/grn_001.png"
)


def main() -> None:
    if not DOCUMENT.exists():
        raise FileNotFoundError(
            f"Test document not found: {DOCUMENT}"
        )

    image = cv2.imread(
        str(DOCUMENT)
    )

    if image is None:
        raise ValueError(
            f"Unable to read image: {DOCUMENT}"
        )

    quality = analyze_image_quality(
        image
    )

    print("=" * 70)
    print("PHASE B - IMAGE QUALITY ANALYSIS")
    print("=" * 70)

    print(f"Document: {DOCUMENT}")
    print()

    print(f"Width:             {quality.width}")
    print(f"Height:            {quality.height}")
    print(f"Megapixels:        {quality.megapixels}")

    print()
    print(f"Blur score:        {quality.blur_score}")
    print(f"Blur level:        {quality.blur_level}")

    print()
    print(f"Brightness:        {quality.brightness}")
    print(
        f"Brightness level:  "
        f"{quality.brightness_level}"
    )

    print()
    print(f"Contrast:          {quality.contrast}")
    print(
        f"Contrast level:    "
        f"{quality.contrast_level}"
    )

    print()
    print(
        f"Resolution level:  "
        f"{quality.resolution_level}"
    )

    print()
    print("=" * 70)
    print("QUALITY ANALYSIS COMPLETED")
    print("=" * 70)


if __name__ == "__main__":
    main()