from ocr.engine.paddle_engine import PaddleOCREngine


def test_paddle_ocr():
    image_path = "ocr/evaluation/test_documents/eway_bill_001.png"


    engine = PaddleOCREngine()
    result = engine.extract_text(image_path)


    assert "raw_text" in result
    assert "ocr_confidence" in result
    assert isinstance(result["raw_text"], str)
    assert 0.0 <= result["ocr_confidence"] <= 1.0

    print("\n========== OCR RESULT ==========")
    print(result["raw_text"])
    print("================================")
    print("OCR Confidence:", result["ocr_confidence"])

def test_paddle_engine_reuse():
    from ocr.main import ocr_engine

    from ocr.main import ocr_engine as same_ocr_engine

    assert ocr_engine is same_ocr_engine