from pathlib import Path

import pytest

from ocr.validation.file_validator import validate_document


TEST_DOCUMENT = Path(
    "ocr/evaluation/test_documents/invoice_test.pdf"
)


def test_valid_document():
    result = validate_document(
        str(TEST_DOCUMENT)
    )

    assert result == TEST_DOCUMENT
    assert result.exists()
    assert result.is_file()


def test_missing_document():
    with pytest.raises(FileNotFoundError):
        validate_document(
            "ocr/evaluation/test_documents/missing.pdf"
        )


def test_unsupported_file_type(tmp_path):
    test_file = tmp_path / "document.txt"

    test_file.write_text("test")

    with pytest.raises(ValueError):
        validate_document(
            str(test_file)
        )


def test_empty_file(tmp_path):
    test_file = tmp_path / "empty.pdf"

    test_file.touch()

    with pytest.raises(ValueError):
        validate_document(
            str(test_file)
        )


def test_corrupted_pdf(tmp_path):
    test_file = tmp_path / "corrupted.pdf"

    test_file.write_bytes(
        b"This is not a valid PDF file."
    )

    with pytest.raises(ValueError):
        validate_document(
            str(test_file)
        )


def test_corrupted_image(tmp_path):
    test_file = tmp_path / "corrupted.jpg"

    test_file.write_bytes(
        b"This is not a valid image file."
    )

    with pytest.raises(ValueError):
        validate_document(
            str(test_file)
        )