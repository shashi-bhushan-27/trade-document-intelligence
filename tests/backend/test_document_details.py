"""Printed fields and line items: stored after processing, returned by the
API, and edited by reviewers.

OCR and extraction are replaced with fakes; the database is in memory.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect, text

from backend import crud, init_db, main, models
from backend.ocr import OCRResult
from backend.schemas import DocumentCreate, DocumentSource
from extraction.schemas import (
    DocumentType,
    ExtractedField,
    ExtractionResult,
    ExtractionStatus,
    LineItem,
    PrintedField,
)

OCR_TEXT = (
    "TAX INVOICE\n"
    "Invoice No.  INV-42          Dispatched through  Truck\n"
    "Maize  1005  100 Qtl  2,000.00  2,00,000.00\n"
)

EXTRACTED = ExtractionResult(
    document_type=DocumentType.INVOICE,
    extraction_status=ExtractionStatus.PARTIAL,
    fields={"invoice_number": ExtractedField(value="INV-42", confidence=0.95)},
    model="openai/gpt-oss-120b",
    printed_fields=[
        PrintedField(section="Invoice details", label="Invoice No.", value="INV-42", confidence=0.78),
        PrintedField(section="Invoice details", label="Dispatched through", value="Truck", confidence=0.78),
    ],
    line_items=[
        LineItem(
            description="Maize", hsn_code="1005", quantity="100", unit="Qtl",
            rate="2,000.00", amount="2,00,000.00", confidence=0.78,
        ),
    ],
)


@pytest.fixture
def processed_document(db_session, monkeypatch):
    """An invoice run through background processing with the fakes above."""
    ocr_result = OCRResult(
        text=OCR_TEXT,
        confidence=0.99,
        low_confidence_text_ratio=0.0,
        char_confidences=[None if char.isspace() else 0.97 for char in OCR_TEXT],
    )
    monkeypatch.setattr(main.ocr, "run_ocr", lambda file_path: ocr_result)
    monkeypatch.setattr(
        main, "route_extraction", lambda ocr, document_type, file_path: (EXTRACTED, "ocr_text+openai/gpt-oss-120b")
    )

    transaction = crud.create_transaction(db_session, "TXN-1")
    crud.create_document(
        db_session,
        DocumentCreate(
            document_id="DOC-1",
            transaction_id="TXN-1",
            document_type="invoice",
            source=DocumentSource(filename="invoice.pdf", file_type="application/pdf"),
            file_path="uploads/DOC-1_invoice.pdf",
        ),
        transaction.id,
    )

    main.process_document_background("DOC-1", "uploads/DOC-1_invoice.pdf", "invoice")
    return "DOC-1"


def test_document_returns_printed_fields_in_document_order(client, processed_document):
    body = client.get(f"/documents/{processed_document}").json()

    assert body["status"] == "processed"
    # Printed fields are extra: the key fields stay what validation relies on.
    assert list(body["fields"]) == ["invoice_number"]
    assert [(p["field_name"], p["section"], p["label"], p["value"]) for p in body["printed_fields"]] == [
        ("printed.0", "Invoice details", "Invoice No.", "INV-42"),
        ("printed.1", "Invoice details", "Dispatched through", "Truck"),
    ]
    truck = body["printed_fields"][1]
    assert truck["confidence"] == 0.78
    # Located in the OCR text, so it carries how well OCR read it.
    assert truck["ocr"]["confidence"] == pytest.approx(0.97)
    assert OCR_TEXT[slice(*truck["ocr"]["span"])] == "Truck"


def test_document_returns_line_items(client, processed_document):
    body = client.get(f"/documents/{processed_document}").json()

    [item] = body["line_items"]
    assert {key: item[key] for key in ("position", "description", "hsn_code", "quantity", "unit", "rate", "amount")} == {
        "position": 0,
        "description": "Maize",
        "hsn_code": "1005",
        "quantity": "100",
        "unit": "Qtl",
        "rate": "2,000.00",
        "amount": "2,00,000.00",
    }
    assert OCR_TEXT[slice(*item["ocr"]["span"])] == "Maize"


def test_transaction_listing_leaves_out_the_details(client, processed_document):
    [transaction] = client.get("/transactions").json()
    [document] = transaction["documents"]

    assert list(document["fields"]) == ["invoice_number"]
    assert document["printed_fields"] is None
    assert document["line_items"] is None


def test_printed_field_is_corrected_like_a_key_field(client, db_session, processed_document):
    response = client.post(
        "/corrections",
        json={"document_id": processed_document, "field_name": "printed.1", "corrected_value": "Truck No. 7"},
    )

    assert response.status_code == 200
    assert response.json()["original_value"] == "Truck"
    printed = client.get(f"/documents/{processed_document}").json()["printed_fields"][1]
    assert (printed["value"], printed["confidence"]) == ("Truck No. 7", 1.0)


def test_line_item_edit_records_one_correction_per_changed_cell(client, db_session, processed_document):
    response = client.patch(
        f"/documents/{processed_document}/line-items/0",
        json={"description": "Maize (yellow)", "hsn_code": "10059011", "unit": "Qtl", "corrected_by": "asha"},
    )

    assert response.status_code == 200
    item = response.json()
    assert (item["description"], item["hsn_code"], item["confidence"]) == ("Maize (yellow)", "10059011", 1.0)

    corrections = {
        correction.field_name: (correction.original_value, correction.corrected_value, correction.corrected_by)
        for correction in db_session.query(models.Correction).all()
    }
    # The unit was sent unchanged, so it isn't a correction.
    assert corrections == {
        "line_item.0.description": ("Maize", "Maize (yellow)", "asha"),
        "line_item.0.hsn_code": ("1005", "10059011", "asha"),
    }


def test_confirmed_item_is_learned_with_its_hsn(client, db_session, processed_document):
    client.patch(f"/documents/{processed_document}/line-items/0", json={"hsn_code": "10059011"})

    [learned] = crud.get_master_values_for_field(db_session, "item")
    assert (learned.value, learned.entity_name) == ("Maize", "10059011")


def test_line_item_edit_of_unknown_item_is_404(client, processed_document):
    assert client.patch(f"/documents/{processed_document}/line-items/5", json={"unit": "Kg"}).status_code == 404
    assert client.patch("/documents/NOPE/line-items/0", json={"unit": "Kg"}).status_code == 404


def test_validation_sees_only_key_fields(db_session, processed_document):
    from backend import validation

    payload = validation._build_documents_payload(crud.get_transaction(db_session, "TXN-1"))

    assert set(payload["supplier_invoice"]["fields"]) == {"invoice_number"}


def test_failed_document_can_still_be_opened(client, db_session):
    document = crud.create_document(
        db_session,
        DocumentCreate(
            document_id="DOC-F", document_type="invoice",
            source=DocumentSource(filename="bill.pdf", file_type="application/pdf"),
        ),
    )
    crud.mark_document_failed(db_session, document, message="processing failed: PdfStreamError")

    response = client.get("/documents/DOC-F")

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["ocr"]) == ("failed", None)


JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64


def test_jpeg_named_pdf_is_stored_as_a_jpeg(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "process_document_background", lambda *args: None)

    response = client.post(
        "/documents/upload",
        files={"file": ("bill.pdf", JPEG_BYTES, "application/pdf")},
        data={"document_id": "DOC-J", "document_type": "invoice"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["file_path"].endswith(".jpg")
    assert body["file_type"] == "image/jpeg"
    assert (tmp_path / body["file_path"]).read_bytes() == JPEG_BYTES


def test_unreadable_upload_is_rejected(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    response = client.post(
        "/documents/upload",
        files={"file": ("bill.pdf", b"hello, not a document", "application/pdf")},
        data={"document_id": "DOC-X", "document_type": "invoice"},
    )

    assert response.status_code == 400
    assert not any((tmp_path / "uploads").iterdir())


def test_migration_adds_the_new_columns_to_an_existing_database(tmp_path):
    # A document_fields table as it was before printed fields existed.
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE document_fields (id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, "
            "field_name VARCHAR(100) NOT NULL, field_value TEXT, confidence FLOAT)"
        ))
        connection.execute(text(
            "INSERT INTO document_fields (document_id, field_name, field_value, confidence) "
            "VALUES (1, 'invoice_number', 'INV-1', 0.9)"
        ))

    init_db.add_missing_columns(engine)
    init_db.add_missing_columns(engine)  # idempotent

    columns = {column["name"] for column in inspect(engine).get_columns("document_fields")}
    assert {"kind", "section", "label", "position", "ocr_confidence", "ocr_span_start"} <= columns
    with engine.connect() as connection:
        assert connection.execute(text("SELECT field_value, kind FROM document_fields")).one() == ("INV-1", None)
    engine.dispose()
