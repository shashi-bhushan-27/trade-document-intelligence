from pathlib import Path

from ocr.pdf.converter import pdf_to_images


def test_pdf_to_images():
    pdf_path = Path("ocr/evaluation/test_documents/invoice_test.pdf")
    output_dir = Path("ocr/evaluation/test_documents/pdf_pages")

    image_paths = pdf_to_images(
        str(pdf_path),
        str(output_dir),
    )

    assert len(image_paths) > 0

    for image_path in image_paths:
        assert Path(image_path).exists()
        assert Path(image_path).suffix.lower() == ".png"