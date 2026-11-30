from fastapi import (
    FastAPI,
    BackgroundTasks,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form
)

from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from sqlalchemy.orm import Session

from rapidfuzz import fuzz, process

import inspect
import json
import logging
import shutil
from pathlib import Path

from backend.database import (
    get_db,
    SessionLocal,
    CORS_ALLOWED_ORIGINS,
    CONFIDENCE_THRESHOLD,
    OCR_FALLBACK_CONFIDENCE_THRESHOLD,
    OCR_LOW_CONFIDENCE_TEXT_RATIO,
    VISION_FIRST_DOCUMENT_TYPES
)
from backend import crud
from backend import hsn as hsn_directory
from backend import validation
from backend import ocr
from backend.ocr_confidence import document_summary, field_ocr

from extraction.extractor import extract_document
from extraction.gemini import extract_from_image as gemini_extract_from_image
from extraction.llm import LLMError, sanitize_error
from extraction.ocr_adapter import coerce_document_type
from extraction.schemas import ExtractionResult, ExtractionStatus

from backend.schemas import (
    DocumentCreate,
    DocumentResponse,
    TransactionResponse,
    ValidationResultResponse,
    CorrectionCreate,
    CorrectionResponse,
    LineItemData,
    LineItemUpdate,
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

logger = logging.getLogger(__name__)

# Origins allowed to call this API from a browser. Defaults to the Vite
# dev server; set CORS_ALLOWED_ORIGINS for a deployed frontend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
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

    if document_data.fields:

        crud.create_document_fields(
            db,
            document,
            {
                field_name: field_data.model_dump()
                for field_name, field_data in document_data.fields.items()
            }
        )

        db.refresh(document)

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
# FIELD EXTRACTION + SMART ROUTING
# --------------------------------------------------

def _fields_from_result(
    result: ExtractionResult,
    ocr_result: ocr.OCRResult
) -> dict:

    return {
        name: {
            "value": field.value,
            "confidence": field.confidence,
            "ocr": field_ocr(
                ocr_result.text,
                ocr_result.char_confidences,
                field.value,
                field.source_text
            )
        }
        for name, field in result.fields.items()
    }


def _printed_from_result(
    result: ExtractionResult,
    ocr_result: ocr.OCRResult
) -> list:

    return [
        {
            "section": printed.section,
            "label": printed.label,
            "value": printed.value,
            "confidence": printed.confidence,
            "ocr": field_ocr(
                ocr_result.text,
                ocr_result.char_confidences,
                printed.value
            )
        }
        for printed in result.printed_fields
    ]


def _items_from_result(
    result: ExtractionResult,
    ocr_result: ocr.OCRResult
) -> list:

    return [
        {
            **item.model_dump(exclude={"confidence"}),
            "confidence": item.confidence,
            "ocr": field_ocr(
                ocr_result.text,
                ocr_result.char_confidences,
                item.description
            )
        }
        for item in result.line_items
    ]


# --------------------------------------------------
# OCR RELIABILITY CHECK
# --------------------------------------------------

def ocr_is_unreliable(ocr_result: ocr.OCRResult) -> bool:
    """
    Determine whether OCR text should use Gemini Vision fallback.

    IndicOCR does not provide comparable character-recognition
    confidence. Its extracted text is therefore passed directly
    to the normal extraction pipeline.
    """

    provider = getattr(ocr_result, "provider", "paddle")

    # IndicOCR has no comparable OCR confidence score.
    # Do not classify its output as unreliable merely because
    # confidence is None.
    if provider == "indic_ocr":
        return False

    # Missing confidence from other providers remains a reason
    # to use the conservative fallback.
    if (
        ocr_result.confidence is None
        or ocr_result.low_confidence_text_ratio is None
    ):
        return True

    return (
        ocr_result.confidence < OCR_FALLBACK_CONFIDENCE_THRESHOLD
        or
        ocr_result.low_confidence_text_ratio
        > OCR_LOW_CONFIDENCE_TEXT_RATIO
    )


# --------------------------------------------------
# EXTRACTION ROUTING
# --------------------------------------------------

def route_extraction(
    ocr_result: ocr.OCRResult,
    document_type: str,
    file_path: str
) -> tuple[ExtractionResult, str]:
    """
    Extract document fields using OCR text or Gemini Vision.

    Successful IndicOCR output goes directly to text extraction,
    including handwritten GRNs and Indian-language documents.

    Existing PaddleOCR behaviour and Gemini fallbacks are retained.
    """

    resolved_type = coerce_document_type(document_type)

    provider = getattr(ocr_result, "provider", "paddle")
    is_indic_ocr = provider == "indic_ocr"

    # Preserve existing vision-first behaviour for other OCR providers.
    # Do not override a successful IndicOCR result just because the
    # document type is normally treated as handwriting-prone.
    vision_first = (
        not is_indic_ocr
        and resolved_type is not None
        and resolved_type.value in VISION_FIRST_DOCUMENT_TYPES
    )

    unreliable_ocr = (
        vision_first or ocr_is_unreliable(ocr_result)
    )

    confidence_label = (
        f"{ocr_result.confidence:.3f}"
        if ocr_result.confidence is not None
        else "not reported"
    )

    low_confidence_label = (
        f"{ocr_result.low_confidence_text_ratio * 100:.0f}%"
        if ocr_result.low_confidence_text_ratio is not None
        else "not reported"
    )

    selected_path = (
        "IndicOCR text extraction"
        if is_indic_ocr
        else "vision (handwritten form type)"
        if vision_first
        else "vision fallback"
        if unreliable_ocr
        else "OCR-text extraction"
    )

    logger.info(
        "OCR for %s | provider=%s | confidence=%s | "
        "low-confidence text=%s | route=%s",
        document_type,
        provider,
        confidence_label,
        low_confidence_label,
        selected_path
    )

    # OCR confidence is None when it is not supplied by the provider.
    ocr_payload = {
        "text": ocr_result.text,
        "confidence": ocr_result.confidence
    }

    # Extract directly from OCR text when it is reliable or comes
    # from IndicOCR.
    text_result = None if unreliable_ocr else extract_document(
        ocr_payload,
        document_type
    )

    needs_fallback = (
        text_result is None
        or text_result.extraction_status is ExtractionStatus.FAILED
    )

    # Gemini remains available if text extraction genuinely fails.
    if needs_fallback:

        try:
            vision_result = gemini_extract_from_image(
                file_path,
                document_type
            )

            if (
                vision_result.extraction_status
                is not ExtractionStatus.FAILED
            ):
                return (
                    vision_result,
                    f"vision+{vision_result.model or 'gemini'}"
                )

        except LLMError as error:

            logger.warning(
                "Vision fallback unavailable for %s (%s), "
                "using OCR-text result",
                document_type,
                sanitize_error(error)
            )

    # If vision was unavailable or returned no usable result,
    # preserve the OCR-text extraction path.
    if text_result is None:
        text_result = extract_document(
            ocr_payload,
            document_type
        )

    text_engine = (
        f"ocr_text+{text_result.model}"
        if text_result.model
        else "ocr_text_rules_only"
    )

    # Record IndicOCR as the OCR provider in the source label.
    if is_indic_ocr:
        text_engine = f"indic_ocr+{text_engine}"

    return text_result, text_engine


# --------------------------------------------------
# UPLOAD DOCUMENT
# --------------------------------------------------

REAL_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".png": "image/png",
}


@app.post("/documents/upload")
def upload_document(
    background_tasks: BackgroundTasks,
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

    file_path = (
        upload_directory
        / f"{document_id}_{file.filename}"
    )

    with open(file_path, "wb") as buffer:

        shutil.copyfileobj(
            file.file,
            buffer
        )

    # Trust the actual file bytes rather than only its extension.
    actual_extension = ocr.sniff_extension(str(file_path))

    if actual_extension is None:
        file_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=400,
            detail="The file is not a readable PDF, JPG or PNG"
        )

    claimed_extension = (
        ".jpg" if file_extension == ".jpeg" else file_extension
    )

    content_type = file.content_type

    if actual_extension != claimed_extension:

        corrected_path = file_path.with_suffix(actual_extension)

        file_path.replace(corrected_path)

        file_path = corrected_path
        file_extension = actual_extension
        content_type = REAL_CONTENT_TYPES[actual_extension]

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

        # Re-uploading the same document type in a transaction
        # replaces the previous document of that type.
        crud.delete_documents_by_transaction_and_type(
            db,
            transaction_db_id,
            document_type
        )

    # --------------------------------------------------
    # DOCUMENT DATA
    # --------------------------------------------------

    document_data = DocumentCreate(
        document_id=document_id,
        transaction_id=transaction_id,
        document_type=document_type,

        source=DocumentSource(
            filename=file.filename,
            file_type=content_type or file_extension
        ),

        file_path=str(file_path),

        fields={},

        status="processing"
    )

    document = crud.create_document(
        db,
        document_data,
        transaction_db_id
    )

    # --------------------------------------------------
    # BACKGROUND PROCESSING
    # --------------------------------------------------

    background_tasks.add_task(
        process_document_background,
        document_id,
        str(file_path),
        document_type
    )

    # --------------------------------------------------
    # RESPONSE
    # --------------------------------------------------

    return {
        "message": "Document uploaded, processing started",
        "document_id": document.document_id,
        "transaction_id": transaction_id,
        "document_type": document.document_type,
        "filename": document.filename,
        "file_type": document.file_type,
        "file_path": document.file_path,
        "status": document.status
    }


# --------------------------------------------------
# BACKGROUND PROCESSING: OCR -> ROUTE -> EXTRACT -> SAVE
# --------------------------------------------------

def process_document_background(
    document_id: str,
    file_path: str,
    document_type: str
) -> None:

    db = SessionLocal()

    try:
        document = crud.get_document(db, document_id)

        if document is None:
            logger.warning(
                "Document %s vanished before background processing ran",
                document_id
            )
            return

        # Pass document_type to the updated OCR router.
        # Keep compatibility with existing one-argument test doubles.
        run_ocr_parameters = inspect.signature(
            ocr.run_ocr
        ).parameters

        supports_document_type = (
            "document_type" in run_ocr_parameters
            or any(
                parameter.kind is inspect.Parameter.VAR_KEYWORD
                for parameter in run_ocr_parameters.values()
            )
        )

        if supports_document_type:

            ocr_result = ocr.run_ocr(
                file_path,
                document_type=document_type
            )

        else:

            ocr_result = ocr.run_ocr(file_path)

        logger.info(
            "Document %s OCR provider: %s",
            document_id,
            getattr(ocr_result, "provider", "paddle")
        )

        result, source_engine = route_extraction(
            ocr_result,
            document_type,
            file_path
        )

        extracted_fields = _fields_from_result(
            result,
            ocr_result
        )

        crud.update_document_after_processing(
            db,
            document,
            raw_ocr_text=ocr_result.text,
            ocr_confidence=ocr_result.confidence,
            ocr_char_confidences=ocr_result.char_confidences,
            ocr_low_confidence_ratio=ocr_result.low_confidence_text_ratio,
            source_engine=source_engine,
            status="processing"
        )

        if extracted_fields:

            crud.create_document_fields(
                db,
                document,
                extracted_fields
            )

        crud.create_printed_fields(
            db,
            document,
            _printed_from_result(result, ocr_result)
        )

        crud.create_line_items(
            db,
            document,
            _items_from_result(result, ocr_result)
        )

        low_confidence_fields = [
            field_name
            for field_name, field_data in extracted_fields.items()
            if (
                field_data.get("confidence") is not None
                and field_data["confidence"] < CONFIDENCE_THRESHOLD
            )
        ]

        document.status = (
            "needs_review"
            if low_confidence_fields
            else "processed"
        )

        db.commit()

        logger.info(
            "Document %s processing completed. Status=%s, source_engine=%s",
            document_id,
            document.status,
            source_engine
        )

    except Exception as error:

        logger.exception(
            "Background processing failed for document %s",
            document_id
        )

        db.rollback()

        document = crud.get_document(
            db,
            document_id
        )

        if document is not None:

            crud.mark_document_failed(
                db,
                document,
                message=f"processing failed: {type(error).__name__}"
            )

    finally:
        db.close()


# --------------------------------------------------
# SERIALIZATION HELPERS
# --------------------------------------------------

def _serialize_ocr(
    document,
    include_char_confidences: bool
):
    """
    Return OCR text even when the OCR provider does not report confidence.

    Failed documents are excluded using their status, not their
    confidence value. This distinction is essential for IndicOCR.
    """

    if (
        document.raw_ocr_text is None
        or document.status == "failed"
    ):
        return None

    char_confidences = json.loads(
        document.ocr_char_confidences or "[]"
    )

    ocr_data = {
        "raw_text": document.raw_ocr_text,
        "ocr_confidence": document.ocr_confidence,
        "low_confidence_text_ratio": document.ocr_low_confidence_ratio,
        **document_summary(
            document.raw_ocr_text,
            char_confidences
        ),
    }

    if include_char_confidences:
        ocr_data["char_confidences"] = char_confidences

    return ocr_data


def _serialize_field_ocr(field):

    if field.ocr_confidence is None:
        return None

    return {
        "confidence": field.ocr_confidence,
        "min_char_confidence": field.ocr_min_char_confidence,
        "span": [
            field.ocr_span_start,
            field.ocr_span_end
        ],
    }


def _serialize_line_item(item):

    return {
        "position": item.position,
        "description": item.description,
        "hsn_code": item.hsn_code,
        "quantity": item.quantity,
        "unit": item.unit,
        "rate": item.rate,
        "amount": item.amount,
        "confidence": item.confidence,
        "ocr": _serialize_field_ocr(item),
    }


# --------------------------------------------------
# DOCUMENT SERIALIZATION
# --------------------------------------------------

def serialize_document(
    document,
    transaction_id: str | None = None,
    include_details: bool = False
):
    """
    include_details adds what only the single-document view needs:
    per-character OCR confidences, every printed field and line items.
    """

    key_fields = [
        field
        for field in document.fields
        if field.kind != "printed"
    ]

    serialized = {
        "document_id": document.document_id,

        "transaction_id": (
            transaction_id
            if transaction_id is not None
            else (
                document.transaction.transaction_id
                if document.transaction
                else None
            )
        ),

        "document_type": document.document_type,

        "source": {
            "filename": document.filename,
            "file_type": document.file_type
        },

        "ocr": _serialize_ocr(
            document,
            include_details
        ),

        "fields": {
            field.field_name: {
                "value": field.field_value,
                "confidence": field.confidence,
                "unit": field.unit,
                "currency": field.currency,
                "needs_review": (
                    field.confidence is None
                    or field.confidence < CONFIDENCE_THRESHOLD
                ),
                "ocr": _serialize_field_ocr(field)
            }
            for field in key_fields
        },

        "status": document.status,
        "source_engine": document.source_engine
    }

    if include_details:

        serialized["printed_fields"] = [
            {
                "field_name": field.field_name,
                "section": field.section,
                "label": field.label,
                "value": field.field_value,
                "confidence": field.confidence,
                "ocr": _serialize_field_ocr(field),
            }
            for field in sorted(
                (
                    field
                    for field in document.fields
                    if field.kind == "printed"
                ),
                key=lambda field: field.position
            )
        ]

        serialized["line_items"] = [
            _serialize_line_item(item)
            for item in document.line_items
        ]

    return serialized


def serialize_transaction(transaction):

    return {
        "transaction_id": transaction.transaction_id,
        "status": transaction.status,

        "documents": [
            serialize_document(
                document,
                transaction_id=transaction.transaction_id
            )
            for document in transaction.documents
        ]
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

    return serialize_document(
        document,
        include_details=True
    )


# --------------------------------------------------
# GET DOCUMENT FILE
# --------------------------------------------------

@app.get("/documents/{document_id}/file")
def get_document_file(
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

    if (
        not document.file_path
        or not Path(document.file_path).exists()
    ):

        raise HTTPException(
            status_code=404,
            detail="Source file not found"
        )

    # Keep inline content disposition so the review UI can display
    # PDFs and images beside the extracted document fields.
    return FileResponse(
        document.file_path,
        media_type=document.file_type or None,
        filename=document.filename,
        content_disposition_type="inline"
    )


# --------------------------------------------------
# LIST TRANSACTIONS
# --------------------------------------------------

@app.get(
    "/transactions",
    response_model=list[TransactionResponse]
)
def list_transactions(
    db: Session = Depends(get_db)
):

    transactions = crud.get_all_transactions(db)

    return [
        serialize_transaction(transaction)
        for transaction in transactions
    ]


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

    return serialize_transaction(transaction)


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

    # Save reviewer-confirmed reference values for future suggestions.
    if correction_data.field_name in MASTER_DATA_FIELDS:

        crud.upsert_master_value(
            db,
            field_name=correction_data.field_name,
            value=correction_data.corrected_value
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


# --------------------------------------------------
# EDIT A LINE ITEM
# --------------------------------------------------

@app.patch(
    "/documents/{document_id}/line-items/{position}",
    response_model=LineItemData
)
def update_line_item(
    document_id: str,
    position: int,
    update: LineItemUpdate,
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

    item = crud.get_line_item(
        db,
        document,
        position
    )

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Line item not found"
        )

    changes = update.model_dump(
        exclude_unset=True,
        exclude={"corrected_by"}
    )

    item = crud.update_line_item(
        db,
        document,
        item,
        changes,
        corrected_by=update.corrected_by
    )

    # Learn reviewer-confirmed item descriptions and HSN codes.
    if item.description and item.hsn_code:

        crud.upsert_master_value(
            db,
            field_name="item",
            value=item.description,
            entity_name=item.hsn_code
        )

    return _serialize_line_item(item)


# --------------------------------------------------
# MASTER DATA FIELDS
# --------------------------------------------------

MASTER_DATA_FIELDS = frozenset({
    "supplier_gstin",
    "supplier_name",
    "supplier",
    "buyer_name",
    "recipient",
    "item",
    "goods_description",
    "vehicle_number",
})


# --------------------------------------------------
# MASTER VALUE SUGGESTIONS
# --------------------------------------------------

@app.get("/master-values/suggest")
def suggest_master_values(
    field_name: str,
    query: str,
    limit: int = 5,
    db: Session = Depends(get_db)
):

    if (
        field_name not in MASTER_DATA_FIELDS
        or not query
        or not query.strip()
    ):
        return {"suggestions": []}

    candidates = crud.get_master_values_for_field(
        db,
        field_name
    )

    if not candidates:
        return {"suggestions": []}

    matches = process.extract(
        query.strip(),
        {
            candidate.id: candidate.value
            for candidate in candidates
        },
        scorer=fuzz.WRatio,
        limit=limit
    )

    by_id = {
        candidate.id: candidate
        for candidate in candidates
    }

    return {
        "suggestions": [
            {
                "value": by_id[candidate_id].value,
                "entity_name": by_id[candidate_id].entity_name,
                "score": round(score, 1)
            }
            for _matched_value, score, candidate_id in matches
        ]
    }


# --------------------------------------------------
# ITEM SUGGESTIONS (item name -> HSN code)
# --------------------------------------------------

@app.get("/items/suggest")
def suggest_items(
    query: str = "",
    hsn: str = None,
    limit: int = 8,
    db: Session = Depends(get_db)
):

    if not query.strip() and not (hsn or "").strip():
        return {"suggestions": []}

    return {
        "suggestions": hsn_directory.suggest_items(
            db,
            query,
            hsn=hsn,
            limit=max(1, min(limit, 20))
        )
    }