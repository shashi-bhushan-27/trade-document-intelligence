from ocr.main import ocr_engine


def test_ocr_engine_is_single_instance():
    from ocr.main import ocr_engine as same_ocr_engine

    assert ocr_engine is same_ocr_engine