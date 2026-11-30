from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
from datetime import datetime


class FieldOCR(BaseModel):
    """How well OCR read one field's value (see backend/ocr_confidence.py)."""
    confidence: float
    min_char_confidence: float
    # [start, end) offsets of the value in the document's raw OCR text.
    span: List[int]


class FieldData(BaseModel):
    value: Any
    confidence: float = Field(ge=0, le=1)
    unit: Optional[str] = None
    currency: Optional[str] = None
    needs_review: Optional[bool] = None
    ocr: Optional[FieldOCR] = None


class DocumentSource(BaseModel):
    filename: str
    file_type: str


class OCRData(BaseModel):
    raw_text: str
    # Page-level average of line confidences.
    ocr_confidence: Optional[float] = Field(default=None, ge=0, le=1)
    # Share of the text read from low-confidence lines.
    low_confidence_text_ratio: Optional[float] = None
    # Character-weighted average, and share of doubtful characters.
    char_confidence: Optional[float] = None
    low_confidence_char_ratio: Optional[float] = None
    characters_read: Optional[int] = None
    # Aligned 1:1 with raw_text; null for layout whitespace. Only on the
    # single-document response.
    char_confidences: Optional[List[Optional[float]]] = None


class DocumentCreate(BaseModel):
    document_id: str
    transaction_id: Optional[str] = None
    document_type: str
    source: DocumentSource
    file_path: Optional[str] = None
    ocr: Optional[OCRData] = None
    fields: Dict[str, FieldData] = {}
    status: str = "processing"
    source_engine: Optional[str] = None


class PrintedFieldData(BaseModel):
    """A label/value as printed on the document, in its own layout."""
    field_name: str
    section: Optional[str] = None
    label: Optional[str] = None
    value: Optional[str] = None
    confidence: Optional[float] = None
    ocr: Optional[FieldOCR] = None


class LineItemData(BaseModel):
    position: int
    description: Optional[str] = None
    hsn_code: Optional[str] = None
    quantity: Optional[str] = None
    unit: Optional[str] = None
    rate: Optional[str] = None
    amount: Optional[str] = None
    confidence: Optional[float] = None
    ocr: Optional[FieldOCR] = None


class LineItemUpdate(BaseModel):
    """Reviewer edits to one line item; only the columns sent are changed."""
    description: Optional[str] = None
    hsn_code: Optional[str] = None
    quantity: Optional[str] = None
    unit: Optional[str] = None
    rate: Optional[str] = None
    amount: Optional[str] = None
    corrected_by: Optional[str] = None


class DocumentResponse(BaseModel):
    document_id: str
    transaction_id: Optional[str]
    document_type: str
    source: DocumentSource
    ocr: Optional[OCRData]
    fields: Dict[str, FieldData]
    status: str
    source_engine: Optional[str] = None
    # Only on the single-document response.
    printed_fields: Optional[List[PrintedFieldData]] = None
    line_items: Optional[List[LineItemData]] = None


class CorrectionCreate(BaseModel):
    document_id: str
    field_name: str
    corrected_value: str
    corrected_by: Optional[str] = None


class CorrectionResponse(BaseModel):
    document_id: str
    field_name: str
    original_value: Optional[str]
    corrected_value: str
    original_confidence: Optional[float]
    corrected_by: Optional[str]
    corrected_at: datetime


class ValidationResultResponse(BaseModel):
    check_type: str
    field_1: Optional[str]
    value_1: Optional[str]
    field_2: Optional[str]
    value_2: Optional[str]
    result: str
    difference: Optional[float]
    message: Optional[str]


class TransactionResponse(BaseModel):
    transaction_id: str
    status: str
    documents: List[DocumentResponse]