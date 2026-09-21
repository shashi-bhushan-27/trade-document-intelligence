from pathlib import Path


SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
}


def validate_document(file_path: str) -> Path:
    """
    Validate an input trade document.

    Supported formats:
        PDF, JPG, JPEG, PNG

    Returns:
        Path object for the validated document.

    Raises:
        FileNotFoundError: If the document does not exist.
        ValueError: If the file type is unsupported.
        ValueError: If the file is empty.
    """

    path = Path(file_path)

    # 1. Check whether the file exists
    if not path.exists():
        raise FileNotFoundError(
            f"Document not found: {path}"
        )

    # 2. Make sure the path points to a file
    if not path.is_file():
        raise ValueError(
            f"Expected a file, but received: {path}"
        )

    # 3. Check file extension
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type: {path.suffix}. "
            f"Supported types: PDF, JPG, JPEG, PNG."
        )

    # 4. Check that the file is not empty
    if path.stat().st_size == 0:
        raise ValueError(
            f"Document is empty: {path}"
        )

    return path