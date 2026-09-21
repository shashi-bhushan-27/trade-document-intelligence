from pathlib import Path

import pymupdf


def pdf_to_images(
    pdf_path: str,
    output_dir: str,
    dpi: int = 200,
) -> list[str]:
    """
    Convert every page of a PDF into a PNG image.

    Args:
        pdf_path: Path to the input PDF.
        output_dir: Directory where page images will be saved.
        dpi: Rendering resolution.

    Returns:
        List of generated image paths.
    """

    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir)

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a PDF file: {pdf_path}")

    output_dir.mkdir(parents=True, exist_ok=True)

    image_paths = []

    document = pymupdf.open(pdf_path)

    try:
        zoom = dpi / 72
        matrix = pymupdf.Matrix(zoom, zoom)

        for page_number, page in enumerate(document, start=1):
            pixmap = page.get_pixmap(
                matrix=matrix,
                alpha=False,
            )

            output_path = output_dir / f"page_{page_number:03d}.png"

            pixmap.save(output_path)

            image_paths.append(str(output_path))

    finally:
        document.close()

    return image_paths