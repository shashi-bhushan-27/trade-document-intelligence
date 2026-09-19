from sqlalchemy.orm import Session

from backend import models
from backend.schemas import DocumentCreate, CorrectionCreate


def create_transaction(
    db: Session,
    transaction_id: str
):
    transaction = models.Transaction(
        transaction_id=transaction_id,
        status="processing"
    )

    db.add(transaction)
    db.commit()
    db.refresh(transaction)

    return transaction


def get_transaction(
    db: Session,
    transaction_id: str
):
    return (
        db.query(models.Transaction)
        .filter(
            models.Transaction.transaction_id == transaction_id
        )
        .first()
    )


def create_document(
    db: Session,
    document_data: DocumentCreate,
    transaction_db_id: int | None = None
):
    document = models.Document(
        document_id=document_data.document_id,
        transaction_id=transaction_db_id,
        document_type=document_data.document_type,
        filename=document_data.source.filename,
        file_type=document_data.source.file_type,
        raw_ocr_text=(
            document_data.ocr.raw_text
            if document_data.ocr
            else None
        ),
        ocr_confidence=(
            document_data.ocr.ocr_confidence
            if document_data.ocr
            else None
        ),
        status=document_data.status
    )

    db.add(document)
    db.commit()
    db.refresh(document)

    for field_name, field_data in document_data.fields.items():
        field = models.DocumentField(
            document_id=document.id,
            field_name=field_name,
            field_value=str(field_data.value),
            confidence=field_data.confidence,
            unit=field_data.unit,
            currency=field_data.currency
        )

        db.add(field)

    db.commit()
    db.refresh(document)

    return document


def get_document(
    db: Session,
    document_id: str
):
    return (
        db.query(models.Document)
        .filter(
            models.Document.document_id == document_id
        )
        .first()
    )


def get_documents_by_transaction(
    db: Session,
    transaction_db_id: int
):
    return (
        db.query(models.Document)
        .filter(
            models.Document.transaction_id == transaction_db_id
        )
        .all()
    )


def create_correction(
    db: Session,
    correction_data: CorrectionCreate,
    original_value: str | None,
    original_confidence: float | None
):
    document = get_document(
        db,
        correction_data.document_id
    )

    if document is None:
        return None

    correction = models.Correction(
        document_id=document.id,
        field_name=correction_data.field_name,
        original_value=original_value,
        corrected_value=correction_data.corrected_value,
        original_confidence=original_confidence,
        corrected_by=correction_data.corrected_by
    )

    db.add(correction)
    db.commit()
    db.refresh(correction)

    return correction