from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form
)

from sqlalchemy.orm import Session

import shutil
from pathlib import Path

from backend.database import get_db
from backend import crud
from backend import validation
from backend import ocr
from backend import extraction

from backend.schemas import (
    DocumentCreate,
    DocumentResponse,
    TransactionResponse,
    ValidationResultResponse,
    CorrectionCreate,
    CorrectionResponse,
    DocumentSource,
    OCRData
)


# --------------------------------------------------
# FASTAPI APP
# --------------------------------------------------

app = FastAPI(
    title="Trade Document Intelligence API",
    description="Backend API for OCR and trade document processing",
    version="1.0.0"
)


# --------------------------------------------------
# ROOT
# --------------------------------------------------

@app.get("/")
def root():
    return {
        "message": "Trade Document Intelligence API is running"
    }


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


# --------------------------------------------------
# CREATE DOCUMENT
# --------------------------------------------------

@app.post(
    "/documents",
    response_model=DocumentResponse
)
def create_document(
    document_data: DocumentCreate,
    db: Session = Depends(get_db)
):

    existing_document = crud.get_document(
        db,
        document_data.document_id
    )

    if existing_document:
        raise HTTPException(
            status_code=400,
            detail="Document already exists"
        )

    transaction_db_id = None

    if document_data.transaction_id:

        transaction = crud.get_transaction(
            db,
            document_data.transaction_id
        )

        if transaction is None:

            transaction = crud.create_transaction(
                db,
                document_data.transaction_id
            )

        transaction_db_id = transaction.id

    document = crud.create_document(
        db,
        document_data,
        transaction_db_id
    )

    return {
        "document_id": document.document_id,
        "transaction_id": document_data.transaction_id,
        "document_type": document.document_type,
        "source": {
            "filename": document.filename,
            "file_type": document.file_type
        },
        "ocr": (
            {
                "raw_text": document.raw_ocr_text,
                "ocr_confidence": document.ocr_confidence
            }
            if document.raw_ocr_text is not None
            else None
        ),
        "fields": {
            field.field_name: {
                "value": field.field_value,
                "confidence": field.confidence,
                "unit": field.unit,
                "currency": field.currency
            }
            for field in document.fields
        },
        "status": document.status
    }


# --------------------------------------------------
# UPLOAD DOCUMENT
# --------------------------------------------------

@app.post("/documents/upload")
def upload_document(
    file: UploadFile = File(...),
    document_id: str = Form(...),
    transaction_id: str = Form(None),
    document_type: str = Form(...),
    db: Session = Depends(get_db)
):

    # --------------------------------------------------
    # ALLOWED FILE TYPES
    # --------------------------------------------------

    allowed_extensions = {
        ".pdf",
        ".jpg",
        ".jpeg",
        ".png"
    }

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is missing"
        )

    file_extension = Path(
        file.filename
    ).suffix.lower()

    if file_extension not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, JPG, JPEG and PNG files are allowed"
        )

    # --------------------------------------------------
    # CHECK DUPLICATE DOCUMENT
    # --------------------------------------------------

    existing_document = crud.get_document(
        db,
        document_id
    )

    if existing_document:
        raise HTTPException(
            status_code=400,
            detail="Document already exists"
        )

    # --------------------------------------------------
    # SAVE UPLOADED FILE
    # --------------------------------------------------

    upload_directory = Path("uploads")

    upload_directory.mkdir(
        parents=True,
        exist_ok=True
    )

    file_path = upload_directory / file.filename

    with open(file_path, "wb") as buffer:

        shutil.copyfileobj(
            file.file,
            buffer
        )

    # --------------------------------------------------
    # OCR
    # --------------------------------------------------

    if file_extension == ".pdf":

        raw_ocr_text, ocr_confidence = (
            ocr.extract_text_and_confidence_from_pdf(
                str(file_path)
            )
        )

    else:

        raw_ocr_text, ocr_confidence = (
            ocr.extract_text_and_confidence_from_image(
                str(file_path)
            )
        )

    # --------------------------------------------------
    # TRANSACTION
    # --------------------------------------------------

    transaction_db_id = None

    if transaction_id:

        transaction = crud.get_transaction(
            db,
            transaction_id
        )

        if transaction is None:

            transaction = crud.create_transaction(
                db,
                transaction_id
            )

        transaction_db_id = transaction.id

    # --------------------------------------------------
    # DOCUMENT DATA
    # --------------------------------------------------

    document_data = DocumentCreate(
        document_id=document_id,
        transaction_id=transaction_id,
        document_type=document_type,

        source=DocumentSource(
            filename=file.filename,
            file_type=file.content_type or file_extension
        ),

        file_path=str(file_path),

        ocr=OCRData(
            raw_text=raw_ocr_text,
            ocr_confidence=ocr_confidence
        ),

        fields={},

        status="processing"
    )

    # --------------------------------------------------
    # SAVE DOCUMENT + OCR
    # --------------------------------------------------

    document = crud.create_document(
        db,
        document_data,
        transaction_db_id
    )

    # --------------------------------------------------
    # FIELD EXTRACTION
    # --------------------------------------------------

    extracted_fields = {}

    if document_type.lower() == "invoice":

        extracted_fields = (
            extraction.extract_invoice_fields(
                raw_ocr_text
            )
        )

    elif document_type.lower() in [
        "eway_bill",
        "e-way_bill",
        "e-way bill"
    ]:

        extracted_fields = (
            extraction.extract_eway_bill_fields(
                raw_ocr_text
            )
        )

    elif document_type.lower() == "grn":

        extracted_fields = (
            extraction.extract_grn_fields(
                raw_ocr_text
            )
        )

    # --------------------------------------------------
    # SAVE EXTRACTED FIELDS
    # --------------------------------------------------

    if extracted_fields:

        crud.create_document_fields(
            db,
            document,
            extracted_fields
        )

    # --------------------------------------------------
    # CONFIDENCE-BASED REVIEW STATUS
    # --------------------------------------------------

    from backend.database import CONFIDENCE_THRESHOLD

    low_confidence_fields = []

    for field_name, field_data in extracted_fields.items():

        confidence = field_data.get("confidence")

        if (
            confidence is not None
            and confidence < CONFIDENCE_THRESHOLD
        ):

            low_confidence_fields.append(
                field_name
            )

    if low_confidence_fields:

        document.status = "needs_review"

    else:

        document.status = "processed"

    db.commit()
    db.refresh(document)

    # --------------------------------------------------
    # RESPONSE
    # --------------------------------------------------

    return {
        "message": (
            "Document uploaded, OCR completed "
            "and fields extracted successfully"
        ),
        "document_id": document.document_id,
        "transaction_id": transaction_id,
        "document_type": document.document_type,
        "filename": document.filename,
        "file_type": document.file_type,
        "file_path": document.file_path,
        "ocr_confidence": document.ocr_confidence,
        "ocr_text": document.raw_ocr_text,
        "extracted_fields": extracted_fields,
        "status": document.status
    }


# --------------------------------------------------
# GET DOCUMENT
# --------------------------------------------------

@app.get(
    "/documents/{document_id}",
    response_model=DocumentResponse
)
def get_document(
    document_id: str,
    db: Session = Depends(get_db)
):

    document = crud.get_document(
        db,
        document_id
    )

    if document is None:

        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    return {
        "document_id": document.document_id,

        "transaction_id": (
            document.transaction.transaction_id
            if document.transaction
            else None
        ),

        "document_type": document.document_type,

        "source": {
            "filename": document.filename,
            "file_type": document.file_type
        },

        "ocr": (
            {
                "raw_text": document.raw_ocr_text,
                "ocr_confidence": document.ocr_confidence
            }
            if document.raw_ocr_text is not None
            else None
        ),

        "fields": {
            field.field_name: {
                "value": field.field_value,
                "confidence": field.confidence,
                "unit": field.unit,
                "currency": field.currency
            }
            for field in document.fields
        },

        "status": document.status
    }


# --------------------------------------------------
# GET TRANSACTION
# --------------------------------------------------

@app.get(
    "/transactions/{transaction_id}",
    response_model=TransactionResponse
)
def get_transaction(
    transaction_id: str,
    db: Session = Depends(get_db)
):

    transaction = crud.get_transaction(
        db,
        transaction_id
    )

    if transaction is None:

        raise HTTPException(
            status_code=404,
            detail="Transaction not found"
        )

    return {
        "transaction_id": transaction.transaction_id,
        "status": transaction.status,

        "documents": [

            {
                "document_id": document.document_id,

                "transaction_id": transaction.transaction_id,

                "document_type": document.document_type,

                "source": {
                    "filename": document.filename,
                    "file_type": document.file_type
                },

                "ocr": (
                    {
                        "raw_text": document.raw_ocr_text,
                        "ocr_confidence": document.ocr_confidence
                    }
                    if document.raw_ocr_text is not None
                    else None
                ),

                "fields": {
                    field.field_name: {
                        "value": field.field_value,
                        "confidence": field.confidence,
                        "unit": field.unit,
                        "currency": field.currency
                    }
                    for field in document.fields
                },

                "status": document.status
            }

            for document in transaction.documents
        ]
    }


# --------------------------------------------------
# VALIDATE TRANSACTION
# --------------------------------------------------

@app.post(
    "/transactions/{transaction_id}/validate",
    response_model=list[ValidationResultResponse]
)
def validate_transaction(
    transaction_id: str,
    db: Session = Depends(get_db)
):

    transaction = crud.get_transaction(
        db,
        transaction_id
    )

    if transaction is None:

        raise HTTPException(
            status_code=404,
            detail="Transaction not found"
        )

    results = validation.validate_transaction(
        db,
        transaction_id
    )

    return [

        {
            "check_type": result.check_type,
            "field_1": result.field_1,
            "value_1": result.value_1,
            "field_2": result.field_2,
            "value_2": result.value_2,
            "result": result.result,
            "difference": result.difference,
            "message": result.message
        }

        for result in results
    ]


# --------------------------------------------------
# CREATE CORRECTION
# --------------------------------------------------

@app.post(
    "/corrections",
    response_model=CorrectionResponse
)
def create_correction(
    correction_data: CorrectionCreate,
    db: Session = Depends(get_db)
):

    document = crud.get_document(
        db,
        correction_data.document_id
    )

    if document is None:

        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    field = crud.get_document_field(
        db,
        correction_data.document_id,
        correction_data.field_name
    )

    if field is None:

        raise HTTPException(
            status_code=404,
            detail="Field not found"
        )

    correction = crud.create_correction(
        db=db,
        correction_data=correction_data,
        original_value=field.field_value,
        original_confidence=field.confidence
    )

    return {
        "document_id": document.document_id,
        "field_name": correction.field_name,
        "original_value": correction.original_value,
        "corrected_value": correction.corrected_value,
        "original_confidence": correction.original_confidence,
        "corrected_by": correction.corrected_by,
        "corrected_at": correction.corrected_at
    }

