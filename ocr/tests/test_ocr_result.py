from ocr.engine.result import OCRPageResult


def test_ocr_page_result():
    result = OCRPageResult(
        page_number=1,
        raw_text="Invoice No: INV-001",
        confidence=0.95,
    )

    assert result.page_number == 1
    assert result.raw_text == "Invoice No: INV-001"
    assert result.confidence == 0.95


def test_ocr_page_result_multiple_pages():
    results = [
        OCRPageResult(
            page_number=1,
            raw_text="Invoice No: INV-001",
            confidence=0.95,
        ),
        OCRPageResult(
            page_number=2,
            raw_text="Total: 5000",
            confidence=0.98,
        ),
    ]

    assert len(results) == 2
    assert results[0].page_number == 1
    assert results[1].page_number == 2
    assert results[0].confidence == 0.95
    assert results[1].confidence == 0.98