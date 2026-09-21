from pathlib import Path

import cv2
import pymupdf

from ocr.config import MAX_FILE_SIZE_BYTES


SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
}


def validate_document(file_path: str) -> Path:
    """
    Validate an input trade document.

    Checks:
        1. File exists
        2. Path points to a regular file
        3. File type is supported
        4. File is not empty
        5. File size is within the allowed limit
        6. PDF/image content is actually readable

    Supported formats:
        PDF, JPG, JPEG, PNG

    Returns:
        Path object for the validated document.

    Raises:
        FileNotFoundError:
            If the document does not exist.

        ValueError:
            If the document is invalid or unsupported.
    """

    path = Path(file_path)

    # ---------------------------------------------------------
    # 1. Check that the path exists
    # ---------------------------------------------------------

    if not path.exists():
        raise FileNotFoundError(
            f"Document not found: {path}"
        )

    # ---------------------------------------------------------
    # 2. Check that it is a file
    # ---------------------------------------------------------

    if not path.is_file():
        raise ValueError(
            f"Expected a file, but received: {path}"
        )

    # ---------------------------------------------------------
    # 3. Check file extension
    # ---------------------------------------------------------

    extension = path.suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type: {extension}. "
            f"Supported types: PDF, JPG, JPEG, PNG."
        )

    # ---------------------------------------------------------
    # 4. Check that the file is not empty
    # ---------------------------------------------------------

    file_size = path.stat().st_size

    if file_size == 0:
        raise ValueError(
            f"Document is empty: {path}"
        )

    # ---------------------------------------------------------
    # 5. Check maximum file size
    # ---------------------------------------------------------

    if file_size > MAX_FILE_SIZE_BYTES:
        raise ValueError(
            f"Document exceeds the maximum allowed size "
            f"of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB."
        )

    # ---------------------------------------------------------
    # 6. Validate actual file content
    # ---------------------------------------------------------

    if extension == ".pdf":

        try:
            document = pymupdf.open(path)

            try:
                if document.page_count == 0:
                    raise ValueError(
                        f"PDF contains no pages: {path}"
                    )
            finally:
                document.close()

        except ValueError:
            raise

        except Exception as exc:
            raise ValueError(
                f"Invalid or corrupted PDF: {path}"
            ) from exc

    else:
        image = cv2.imread(str(path))

        if image is None:
            raise ValueError(
                f"Invalid or corrupted image: {path}"
            )

    return path