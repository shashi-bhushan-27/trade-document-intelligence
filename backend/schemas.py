from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
from datetime import datetime


class FieldData(BaseModel):
    value: Any
    confidence: float = Field(ge=0, le=1)
    unit: Optional[str] = None
    currency: Optional[str] = None


class DocumentSource(BaseModel):
    filename: str
    file_type: str


class OCRData(BaseModel):
    raw_text: str
    ocr_confidence: float = Field(ge=0, le=1)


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


class DocumentResponse(BaseModel):
    document_id: str
    transaction_id: Optional[str]
    document_type: str
    source: DocumentSource
    ocr: Optional[OCRData]
    fields: Dict[str, FieldData]
    status: str
    source_engine: Optional[str] = None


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