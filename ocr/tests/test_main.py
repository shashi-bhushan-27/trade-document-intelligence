from ocr.main import process_document


def test_process_document_pdf():
    result = process_document(
        file_path="ocr/evaluation/test_documents/invoice_test.pdf",
        document_id="DOC-TEST-001",
        transaction_id="TXN-TEST-001",
    )

    assert result["document_id"] == "DOC-TEST-001"
    assert result["transaction_id"] == "TXN-TEST-001"

    assert result["source"]["filename"] == "invoice_test.pdf"
    assert result["source"]["file_type"] == "pdf"

    assert "ocr" in result
    assert isinstance(result["ocr"]["raw_text"], str)
    assert len(result["ocr"]["raw_text"]) > 0

    assert isinstance(result["ocr"]["ocr_confidence"], float)
    assert 0.0 <= result["ocr"]["ocr_confidence"] <= 1.0

    print("\n========== INTEGRATED PIPELINE TEST ==========")
    print("Document ID:", result["document_id"])
    print("Transaction ID:", result["transaction_id"])
    print("OCR Confidence:", result["ocr"]["ocr_confidence"])
    print("Text characters:", len(result["ocr"]["raw_text"]))
    print("==============================================")