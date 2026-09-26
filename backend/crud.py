import json

from sqlalchemy.orm import Session

from backend import models
from backend.schemas import (
    DocumentCreate,
    CorrectionCreate
)


# --------------------------------------------------
# TRANSACTIONS
# --------------------------------------------------

def create_transaction(db: Session, transaction_id: str):
    transaction = models.Transaction(
        transaction_id=transaction_id,
        status="processing"
    )

    db.add(transaction)
    db.commit()
    db.refresh(transaction)

    return transaction


def get_transaction(db: Session, transaction_id: str):
    return (
        db.query(models.Transaction)
        .filter(
            models.Transaction.transaction_id == transaction_id
        )
        .first()
    )


def get_all_transactions(db: Session):
    return (
        db.query(models.Transaction)
        .order_by(models.Transaction.created_at.desc())
        .all()
    )


# --------------------------------------------------
# DOCUMENTS
# --------------------------------------------------

def create_document(
    db: Session,
    document_data: DocumentCreate,
    transaction_db_id: int = None
):
    document = models.Document(
        document_id=document_data.document_id,
        transaction_id=transaction_db_id,
        document_type=document_data.document_type,
        filename=document_data.source.filename,
        file_type=document_data.source.file_type,
        file_path=document_data.file_path,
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
        status=document_data.status,
        source_engine=document_data.source_engine
    )

    db.add(document)
    db.commit()
    db.refresh(document)

    return document


def update_document_after_processing(
    db: Session,
    document,
    raw_ocr_text: str,
    ocr_confidence: float,
    ocr_char_confidences: list,
    ocr_low_confidence_ratio: float,
    source_engine: str,
    status: str
):
    """
    Fill in a document's OCR/processing results once the background
    OCR + extraction job (dispatched from the upload endpoint) has
    finished. The row itself already exists, created synchronously
    at upload time with status="processing".
    """

    document.raw_ocr_text = raw_ocr_text
    document.ocr_confidence = ocr_confidence
    document.ocr_char_confidences = json.dumps(ocr_char_confidences)
    document.ocr_low_confidence_ratio = ocr_low_confidence_ratio
    document.source_engine = source_engine
    document.status = status

    db.commit()
    db.refresh(document)

    return document


def mark_document_failed(db: Session, document, message: str):
    """
    Record that background processing failed, so the reviewer sees
    a clear status instead of a document stuck at "processing".
    """

    document.status = "failed"
    document.raw_ocr_text = message

    db.commit()
    db.refresh(document)

    return document


def get_document(db: Session, document_id: str):
    return (
        db.query(models.Document)
        .filter(
            models.Document.document_id == document_id
        )
        .first()
    )


def delete_documents_by_transaction_and_type(
    db: Session,
    transaction_db_id: int,
    document_type: str
):
    """
    Remove any existing document(s) of this type already stored
    for the transaction, so re-uploading a type replaces the
    previous one instead of accumulating duplicates. Cascades to
    that document's fields and corrections.
    """

    existing_documents = (
        db.query(models.Document)
        .filter(
            models.Document.transaction_id == transaction_db_id,
            models.Document.document_type == document_type
        )
        .all()
    )

    for document in existing_documents:
        db.delete(document)

    if existing_documents:
        db.commit()


# --------------------------------------------------
# DOCUMENT FIELDS
# --------------------------------------------------

def create_document_fields(
    db: Session,
    document,
    fields: dict
):
    """
    Save extracted fields into document_fields.
    """

    created_fields = []

    for field_name, field_data in fields.items():

        ocr = field_data.get("ocr") or {}
        span = ocr.get("span") or [None, None]

        field = models.DocumentField(
            document_id=document.id,
            field_name=field_name,
            field_value=(
                str(field_data.get("value"))
                if field_data.get("value") is not None
                else None
            ),
            confidence=field_data.get("confidence"),
            unit=field_data.get("unit"),
            currency=field_data.get("currency"),
            ocr_confidence=ocr.get("confidence"),
            ocr_min_char_confidence=ocr.get("min_char_confidence"),
            ocr_span_start=span[0],
            ocr_span_end=span[1]
        )

        db.add(field)
        created_fields.append(field)

    db.commit()

    for field in created_fields:
        db.refresh(field)

    return created_fields


def create_printed_fields(
    db: Session,
    document,
    printed_fields: list
):
    """
    Save every label/value printed on the document (beyond the fixed key
    fields), keeping its section, printed label and reading order.
    """

    for position, printed in enumerate(printed_fields):

        ocr = printed.get("ocr") or {}
        span = ocr.get("span") or [None, None]

        db.add(
            models.DocumentField(
                document_id=document.id,
                field_name=f"printed.{position}",
                field_value=printed.get("value"),
                confidence=printed.get("confidence"),
                kind="printed",
                section=printed.get("section"),
                label=printed.get("label"),
                position=position,
                ocr_confidence=ocr.get("confidence"),
                ocr_min_char_confidence=ocr.get("min_char_confidence"),
                ocr_span_start=span[0],
                ocr_span_end=span[1]
            )
        )

    db.commit()


LINE_ITEM_COLUMNS = ("description", "hsn_code", "quantity", "unit", "rate", "amount")


def create_line_items(
    db: Session,
    document,
    line_items: list
):
    for position, item in enumerate(line_items):

        ocr = item.get("ocr") or {}
        span = ocr.get("span") or [None, None]

        db.add(
            models.LineItem(
                document_id=document.id,
                position=position,
                **{column: item.get(column) for column in LINE_ITEM_COLUMNS},
                confidence=item.get("confidence"),
                ocr_confidence=ocr.get("confidence"),
                ocr_min_char_confidence=ocr.get("min_char_confidence"),
                ocr_span_start=span[0],
                ocr_span_end=span[1]
            )
        )

    db.commit()


def get_line_item(db: Session, document, position: int):
    return (
        db.query(models.LineItem)
        .filter(
            models.LineItem.document_id == document.id,
            models.LineItem.position == position
        )
        .first()
    )


def update_line_item(
    db: Session,
    document,
    item,
    changes: dict,
    corrected_by: str = None
):
    """
    Apply a reviewer's edits to one line item. Each changed cell is recorded
    as its own Correction (field_name "line_item.{position}.{column}") - the
    audit trail and the original/corrected pairs a future model trains on.
    """

    original_confidence = item.confidence
    changed = False

    for column, value in changes.items():

        original = getattr(item, column)

        if value == original:
            continue

        db.add(
            models.Correction(
                document_id=document.id,
                field_name=f"line_item.{item.position}.{column}",
                original_value=original,
                corrected_value=value,
                original_confidence=original_confidence,
                corrected_by=corrected_by
            )
        )

        setattr(item, column, value)
        changed = True

    if changed:
        item.confidence = 1.0

    db.commit()
    db.refresh(item)

    return item


def get_document_field(
    db: Session,
    document_id: str,
    field_name: str
):
    document = get_document(db, document_id)

    if document is None:
        return None

    for field in document.fields:
        if field.field_name == field_name:
            return field

    return None


# --------------------------------------------------
# VALIDATION RESULTS
# --------------------------------------------------

def create_validation_result(
    db: Session,
    transaction_id: int,
    check_type: str,
    field_1: str = None,
    value_1: str = None,
    field_2: str = None,
    value_2: str = None,
    result: str = None,
    difference: float = None,
    message: str = None
):
    validation = models.ValidationResult(
        transaction_id=transaction_id,
        check_type=check_type,
        field_1=field_1,
        value_1=str(value_1) if value_1 is not None else None,
        field_2=field_2,
        value_2=str(value_2) if value_2 is not None else None,
        result=result,
        difference=difference,
        message=message
    )

    db.add(validation)
    db.commit()
    db.refresh(validation)

    return validation


def delete_validation_results(
    db: Session,
    transaction_id: int
):
    """
    Remove previously stored validation results for a
    transaction before recomputing them, so re-validating
    does not accumulate duplicate rows.
    """

    db.query(models.ValidationResult).filter(
        models.ValidationResult.transaction_id == transaction_id
    ).delete()

    db.commit()


# --------------------------------------------------
# CORRECTIONS
# --------------------------------------------------

def create_correction(
    db: Session,
    correction_data: CorrectionCreate,
    original_value: str,
    original_confidence: float
):
    correction = models.Correction(
        document_id=(
            get_document(
                db,
                correction_data.document_id
            ).id
        ),
        field_name=correction_data.field_name,
        original_value=original_value,
        corrected_value=correction_data.corrected_value,
        original_confidence=original_confidence,
        corrected_by=correction_data.corrected_by
    )

    db.add(correction)
    db.commit()
    db.refresh(correction)

    # Update the actual document field
    field = get_document_field(
        db,
        correction_data.document_id,
        correction_data.field_name
    )

    if field:
        field.field_value = correction_data.corrected_value
        field.confidence = 1.0

        db.commit()
        db.refresh(field)

    return correction


# --------------------------------------------------
# MASTER VALUES (correction-derived suggestions)
# --------------------------------------------------

def upsert_master_value(
    db: Session,
    field_name: str,
    value: str,
    entity_name: str = None
):
    """
    Record a known-good value for a field, so it can be offered as a
    suggestion the next time a similar (possibly mistyped) value is
    extracted. Safe to call repeatedly with the same value - it is
    a no-op once the value is already known for that field.
    """

    if not value or not value.strip():
        return None

    value = value.strip()

    existing = (
        db.query(models.MasterValue)
        .filter(
            models.MasterValue.field_name == field_name,
            models.MasterValue.value == value
        )
        .first()
    )

    if existing:
        # The latest confirmation wins, e.g. a reviewer fixing an item's HSN.
        if entity_name and existing.entity_name != entity_name:
            existing.entity_name = entity_name
            db.commit()
        return existing

    master_value = models.MasterValue(
        field_name=field_name,
        value=value,
        entity_name=entity_name,
        source="correction"
    )

    db.add(master_value)
    db.commit()
    db.refresh(master_value)

    return master_value


def get_master_values_for_field(db: Session, field_name: str):
    return (
        db.query(models.MasterValue)
        .filter(models.MasterValue.field_name == field_name)
        .all()
    )