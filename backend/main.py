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
#
# extract_document() (extraction/extractor.py) is the shared
# LLM+rules extractor also used outside the backend. It always
# returns a full field set per document type, including fields
# it could not find, each with a confidence score and a reason.
# We keep every field (not just found ones) so the reviewer
# dashboard can show what is missing, not just what was found.
#
# route_extraction() decides, per document, whether the OCR text
# was trustworthy enough to extract from directly (the common,
# cheap path) or whether the document should instead go through
# Gemini's vision fallback: sent the original image directly, so
# a handwritten or badly scanned document is read the way a
# person would rather than inheriting the OCR engine's mistakes.
# --------------------------------------------------

def _fields_from_result(
    result: ExtractionResult,
    ocr_result: ocr.OCRResult
) -> dict:
    return {
        name: {
            "value": field.value,
            "confidence": field.confidence,
            # How well OCR read this value (None if it isn't in the OCR
            # text, e.g. read from the image by the vision path).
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
            # How clearly the item's name was read - the cell a reviewer
            # most often has to fix.
            "ocr": field_ocr(
                ocr_result.text,
                ocr_result.char_confidences,
                item.description
            )
        }
        for item in result.line_items
    ]


def ocr_is_unreliable(ocr_result: ocr.OCRResult) -> bool:
    """
    Whether the OCR text is too unreliable to extract from, so the
    original image should go to Gemini instead: either the whole page
    read poorly, or a large share of the text came from low-confidence
    lines (handwriting, which a printed letterhead hides in the average).
    """

    return (
        ocr_result.confidence < OCR_FALLBACK_CONFIDENCE_THRESHOLD
        or ocr_result.low_confidence_text_ratio > OCR_LOW_CONFIDENCE_TEXT_RATIO
    )


def route_extraction(
    ocr_result: ocr.OCRResult,
    document_type: str,
    file_path: str
) -> tuple[ExtractionResult, str]:
    """
    Extract one document, routing to the Gemini vision fallback when the
    OCR text can't be trusted.

    Returns (result, source_engine) - source_engine is stored on the
    document for provenance (and for a future training-data export).
    """

    resolved_type = coerce_document_type(document_type)
    vision_first = (
        resolved_type is not None
        and resolved_type.value in VISION_FIRST_DOCUMENT_TYPES
    )
    unreliable_ocr = vision_first or ocr_is_unreliable(ocr_result)

    logger.info(
        "OCR for %s: page confidence %.3f, low-confidence text %.0f%% -> %s",
        document_type,
        ocr_result.confidence,
        ocr_result.low_confidence_text_ratio * 100,
        (
            "vision (handwritten form type)" if vision_first
            else "vision fallback" if unreliable_ocr
            else "OCR-text extraction"
        )
    )

    # Extracting from untrustworthy OCR text would faithfully copy its
    # misreadings (the grounding check only accepts values present in
    # that text), so skip straight to the image when the OCR is poor.
    # Passing the page confidence lets the extractor lower field
    # confidence when the OCR itself was weak.
    ocr_payload = {"text": ocr_result.text, "confidence": ocr_result.confidence}

    text_result = None if unreliable_ocr else extract_document(
        ocr_payload,
        document_type
    )

    needs_fallback = (
        text_result is None
        or text_result.extraction_status is ExtractionStatus.FAILED
    )

    if needs_fallback:
        try:
            vision_result = gemini_extract_from_image(file_path, document_type)

            if vision_result.extraction_status is not ExtractionStatus.FAILED:
                return vision_result, f"vision+{vision_result.model or 'gemini'}"

        except LLMError as error:
            logger.warning(
                "vision fallback unavailable for %s (%s), using OCR-text result",
                document_type,
                sanitize_error(error)
            )

    # Vision didn't run or produced nothing - extracting from even poor
    # OCR text beats returning nothing; the reviewer sees low confidences.
    if text_result is None:
        text_result = extract_document(ocr_payload, document_type)

    # text_result.model is only set when a language model actually
    # contributed fields, so the label reflects what produced them rather
    # than what was attempted.
    text_engine = (
        f"ocr_text+{text_result.model}"
        if text_result.model
        else "ocr_text_rules_only"
    )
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

    # Prefix with document_id so two uploads that happen to share
    # an original filename don't overwrite each other on disk.
    file_path = (
        upload_directory
        / f"{document_id}_{file.filename}"
    )

    with open(file_path, "wb") as buffer:

        shutil.copyfileobj(
            file.file,
            buffer
        )

    # Trust the bytes, not the name: a JPEG saved as ".pdf" (phone apps
    # and scanners do this) would otherwise be sent to the PDF reader and
    # to Gemini as a PDF. Store it under its real type.
    actual_extension = ocr.sniff_extension(str(file_path))

    if actual_extension is None:
        file_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="The file is not a readable PDF, JPG or PNG"
        )

    claimed_extension = ".jpg" if file_extension == ".jpeg" else file_extension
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

        # Re-uploading a type that already exists for this
        # transaction replaces it, rather than adding another
        # document of the same type alongside it.
        crud.delete_documents_by_transaction_and_type(
            db,
            transaction_db_id,
            document_type
        )

    # --------------------------------------------------
    # DOCUMENT DATA
    #
    # Created immediately with status="processing" and no OCR/fields
    # yet - the slow work (OCR, then extraction/routing, each of
    # which may call an external model) happens in the background
    # task dispatched below, so the upload request returns quickly.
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
#
# Runs after the upload response has already been sent. Uses its own
# DB session, since the request-scoped one from Depends(get_db) is
# closed once the request finishes.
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
                "document %s vanished before background processing ran",
                document_id
            )
            return

        ocr_result = ocr.run_ocr(file_path)

        result, source_engine = route_extraction(
            ocr_result,
            document_type,
            file_path
        )

        extracted_fields = _fields_from_result(result, ocr_result)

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

        document.status = "needs_review" if low_confidence_fields else "processed"
        db.commit()

    except Exception as error:

        logger.exception(
            "background processing failed for document %s",
            document_id
        )

        db.rollback()

        document = crud.get_document(db, document_id)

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

def _serialize_ocr(document, include_char_confidences: bool):
    # A failed document holds its error message in raw_ocr_text and has no
    # OCR confidence: there is no OCR to report (its status says "failed").
    if document.raw_ocr_text is None or document.ocr_confidence is None:
        return None

    char_confidences = json.loads(document.ocr_char_confidences or "[]")

    ocr_data = {
        "raw_text": document.raw_ocr_text,
        "ocr_confidence": document.ocr_confidence,
        "low_confidence_text_ratio": document.ocr_low_confidence_ratio,
        **document_summary(document.raw_ocr_text, char_confidences),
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
        "span": [field.ocr_span_start, field.ocr_span_end],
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


def serialize_document(
    document,
    transaction_id: str | None = None,
    include_details: bool = False
):
    """
    include_details adds what only the single-document view needs:
    per-character OCR confidences, every printed field and the line items.
    """

    key_fields = [field for field in document.fields if field.kind != "printed"]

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

        "ocr": _serialize_ocr(document, include_details),

        "fields": {
            field.field_name: {
                "value": field.field_value,
                "confidence": field.confidence,
                "unit": field.unit,
                "currency": field.currency,
                # Decided here, from the one configured threshold, so the
                # UI and the document status can't disagree.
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
                (f for f in document.fields if f.kind == "printed"),
                key=lambda f: f.position
            )
        ]
        serialized["line_items"] = [
            _serialize_line_item(item) for item in document.line_items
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

    return serialize_document(document, include_details=True)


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

    # inline, not attachment: the review UI embeds this in an <iframe>
    # (PDF) / <img>, and "attachment" makes the browser download a PDF
    # instead of rendering it in the side-by-side preview.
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

    # A human-confirmed value is exactly the kind of "known good" value
    # worth suggesting the next time a similar one is extracted (e.g. a
    # GSTIN with one mistyped character).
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

    document = crud.get_document(db, document_id)

    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    item = crud.get_line_item(db, document, position)

    if item is None:
        raise HTTPException(status_code=404, detail="Line item not found")

    changes = update.model_dump(exclude_unset=True, exclude={"corrected_by"})

    item = crud.update_line_item(
        db,
        document,
        item,
        changes,
        corrected_by=update.corrected_by
    )

    # A reviewer-confirmed item name and its HSN code become a suggestion
    # for the next document that misreads that item.
    if item.description and item.hsn_code:
        crud.upsert_master_value(
            db,
            field_name="item",
            value=item.description,
            entity_name=item.hsn_code
        )

    return _serialize_line_item(item)


# --------------------------------------------------
# MASTER VALUE SUGGESTIONS
#
# Fuzzy-matches an extracted value (e.g. a GSTIN OCR may have gotten
# one character wrong) against previously human-confirmed values for
# that field, so a reviewer can pick the likely-correct one from a
# dropdown instead of retyping it. The candidate pool is expected to
# stay small (it only grows from corrections, or a future bulk import),
# so ranking in Python rather than in the database is simplest.
#
# Only reference data that recurs across documents is suggested.
# Per-document values (invoice/PO/GRN numbers, dates, amounts,
# quantities) are unique each time, so "similar past values" for them
# would just be wrong answers that look plausible.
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

    candidates = crud.get_master_values_for_field(db, field_name)

    if not candidates:
        return {"suggestions": []}

    matches = process.extract(
        query.strip(),
        {candidate.id: candidate.value for candidate in candidates},
        scorer=fuzz.WRatio,
        limit=limit
    )

    by_id = {candidate.id: candidate for candidate in candidates}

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
#
# For a line item's description as read ("main"), the likely items with
# their HSN codes ("Maize", 1005): this company's reviewer-confirmed items,
# the major agri commodities and the official GST HSN/SAC directory (see
# backend/hsn.py). hsn is the code printed on the same line, if any.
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

