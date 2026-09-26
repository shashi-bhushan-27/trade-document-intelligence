"""Typed schemas for document field extraction.

The extraction layer converts OCR output into a predictable, strongly typed
structure. Every extracted field carries a value, a confidence score and, where
relevant, a machine readable reason explaining why the value is missing or not
fully trusted.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

FieldValue = Union[str, int, float, None]


class DocumentType(str, Enum):
    """Trade document types supported by the extractor."""

    INVOICE = "invoice"
    EWAY_BILL = "eway_bill"
    GRN = "grn"
    WEIGHBRIDGE = "weighbridge"


class FieldReason(str, Enum):
    """Why a field is missing, incomplete or not fully trusted."""

    FIELD_NOT_FOUND = "field_not_found"
    UNREADABLE = "unreadable"
    AMBIGUOUS = "ambiguous"
    CONFLICTING_VALUES = "conflicting_values"
    INVALID_FORMAT = "invalid_format"
    LOW_CONFIDENCE = "low_confidence"


class ExtractionStatus(str, Enum):
    """Outcome of an extraction run."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


class OCRPage(BaseModel):
    """A single OCR page as produced by the OCR layer."""

    model_config = ConfigDict(extra="ignore")

    page: int = 1
    text: str = ""
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class OCRDocument(BaseModel):
    """Normalised OCR payload consumed by the extractor.

    This is an internal, vendor neutral representation. :mod:`extraction.ocr_adapter`
    maps the OCR layer's payload onto this model so the extractor never depends on
    one specific OCR engine's JSON shape.
    """

    model_config = ConfigDict(extra="ignore")

    document_id: str | None = None
    text: str = ""
    pages: list[OCRPage] = Field(default_factory=list)
    document_type: DocumentType | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def has_text(self) -> bool:
        return bool(self.text and self.text.strip())


class ExtractedField(BaseModel):
    """A single extracted field with its confidence and provenance."""

    model_config = ConfigDict(extra="forbid")

    value: FieldValue = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: FieldReason | None = None
    source_text: str | None = Field(
        default=None,
        description="Raw OCR snippet the value was derived from, when available.",
    )

    @field_validator("value")
    @classmethod
    def _blank_string_is_null(cls, value: FieldValue) -> FieldValue:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def is_present(self) -> bool:
        return self.value is not None

    @classmethod
    def missing(cls, reason: FieldReason = FieldReason.FIELD_NOT_FOUND) -> ExtractedField:
        """Build an explicitly empty field. Never invent a placeholder value."""
        return cls(value=None, confidence=0.0, reason=reason)


class InvoiceExtraction(BaseModel):
    """Fields extracted from a commercial/tax invoice."""

    model_config = ConfigDict(extra="forbid")

    invoice_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    invoice_date: ExtractedField = Field(default_factory=ExtractedField.missing)
    po_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    supplier_name: ExtractedField = Field(default_factory=ExtractedField.missing)
    supplier_gstin: ExtractedField = Field(default_factory=ExtractedField.missing)
    buyer_name: ExtractedField = Field(default_factory=ExtractedField.missing)
    item: ExtractedField = Field(default_factory=ExtractedField.missing)
    quantity: ExtractedField = Field(default_factory=ExtractedField.missing)
    invoice_amount: ExtractedField = Field(default_factory=ExtractedField.missing)


class EWayBillExtraction(BaseModel):
    """Fields extracted from a GST e-way bill."""

    model_config = ConfigDict(extra="forbid")

    eway_bill_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    invoice_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    vehicle_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    supplier: ExtractedField = Field(default_factory=ExtractedField.missing)
    supplier_gstin: ExtractedField = Field(default_factory=ExtractedField.missing)
    recipient: ExtractedField = Field(default_factory=ExtractedField.missing)
    goods_description: ExtractedField = Field(default_factory=ExtractedField.missing)


class GRNExtraction(BaseModel):
    """Fields extracted from a goods receipt note."""

    model_config = ConfigDict(extra="forbid")

    grn_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    po_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    item: ExtractedField = Field(default_factory=ExtractedField.missing)
    received_quantity: ExtractedField = Field(default_factory=ExtractedField.missing)
    # The weight received, when printed (often in the same column as the
    # item count). What the weighbridge check compares net weight against.
    received_weight: ExtractedField = Field(default_factory=ExtractedField.missing)
    vehicle_number: ExtractedField = Field(default_factory=ExtractedField.missing)


class WeighbridgeExtraction(BaseModel):
    """Fields extracted from a weighbridge receipt (weighment slip)."""

    model_config = ConfigDict(extra="forbid")

    slip_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    vehicle_number: ExtractedField = Field(default_factory=ExtractedField.missing)
    material: ExtractedField = Field(default_factory=ExtractedField.missing)
    gross_weight: ExtractedField = Field(default_factory=ExtractedField.missing)
    tare_weight: ExtractedField = Field(default_factory=ExtractedField.missing)
    net_weight: ExtractedField = Field(default_factory=ExtractedField.missing)
    weighment_date: ExtractedField = Field(default_factory=ExtractedField.missing)


DocumentExtractionModel = Union[
    InvoiceExtraction, EWayBillExtraction, GRNExtraction, WeighbridgeExtraction
]

DOCUMENT_MODELS: dict[DocumentType, type[BaseModel]] = {
    DocumentType.INVOICE: InvoiceExtraction,
    DocumentType.EWAY_BILL: EWayBillExtraction,
    DocumentType.GRN: GRNExtraction,
    DocumentType.WEIGHBRIDGE: WeighbridgeExtraction,
}


def model_for(document_type: DocumentType) -> type[BaseModel]:
    """Return the schema class used for a document type."""
    return DOCUMENT_MODELS[document_type]


def field_names_for(document_type: DocumentType) -> tuple[str, ...]:
    """Return the required field names for a document type, in schema order."""
    return tuple(model_for(document_type).model_fields)


class PrintedField(BaseModel):
    """One label/value pair exactly as printed on the document.

    Unlike the key fields (a fixed schema per document type), these follow
    the document's own layout: its own section headings and labels, in
    reading order - every field on the bill, not just the ones validation
    needs.
    """

    model_config = ConfigDict(extra="forbid")

    section: str | None = None
    label: str
    value: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class LineItem(BaseModel):
    """One row of the document's goods / items table, values as printed."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    hsn_code: str | None = None
    quantity: str | None = None
    unit: str | None = None
    rate: str | None = None
    amount: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def derive_status(fields: dict[str, ExtractedField]) -> ExtractionStatus:
    """Derive the overall status from the individual field outcomes."""
    if not fields:
        return ExtractionStatus.FAILED
    present = sum(1 for field in fields.values() if field.is_present)
    if present == 0:
        return ExtractionStatus.FAILED
    if present == len(fields):
        return ExtractionStatus.COMPLETE
    return ExtractionStatus.PARTIAL


def empty_fields(
    document_type: DocumentType, reason: FieldReason = FieldReason.FIELD_NOT_FOUND
) -> dict[str, ExtractedField]:
    """Build a full set of explicitly empty fields for a document type."""
    return {name: ExtractedField.missing(reason) for name in field_names_for(document_type)}


class ExtractionResult(BaseModel):
    """Top level extraction response returned to callers."""

    model_config = ConfigDict(extra="forbid")

    document_id: str | None = None
    document_type: DocumentType | None = None
    document_type_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    extraction_status: ExtractionStatus = ExtractionStatus.FAILED
    fields: dict[str, ExtractedField] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
    model: str | None = Field(
        default=None,
        description="The language model that contributed to this result, if any.",
    )
    printed_fields: list[PrintedField] = Field(
        default_factory=list,
        description="Every label/value on the document, in its own layout (needs a model).",
    )
    line_items: list[LineItem] = Field(
        default_factory=list,
        description="Every row of the items table (needs a model).",
    )

    @classmethod
    def from_document_model(
        cls,
        model: BaseModel,
        *,
        document_type: DocumentType,
        document_id: str | None = None,
        document_type_confidence: float = 1.0,
        warnings: list[str] | None = None,
        error: str | None = None,
        llm_model: str | None = None,
        printed_fields: list[PrintedField] | None = None,
        line_items: list[LineItem] | None = None,
    ) -> ExtractionResult:
        """Build a result from a validated per-document-type schema instance."""
        fields = {name: getattr(model, name) for name in type(model).model_fields}
        return cls(
            document_id=document_id,
            document_type=document_type,
            document_type_confidence=document_type_confidence,
            extraction_status=derive_status(fields),
            fields=fields,
            warnings=warnings or [],
            error=error,
            model=llm_model,
            printed_fields=printed_fields or [],
            line_items=line_items or [],
        )

    @classmethod
    def failed(
        cls,
        *,
        error: str,
        document_id: str | None = None,
        document_type: DocumentType | None = None,
        document_type_confidence: float = 0.0,
        reason: FieldReason = FieldReason.FIELD_NOT_FOUND,
        warnings: list[str] | None = None,
    ) -> ExtractionResult:
        """Build a failed result without fabricating any business data."""
        fields = empty_fields(document_type, reason) if document_type else {}
        return cls(
            document_id=document_id,
            document_type=document_type,
            document_type_confidence=document_type_confidence,
            extraction_status=ExtractionStatus.FAILED,
            fields=fields,
            warnings=warnings or [],
            error=error,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON serialisable representation of the result."""
        return self.model_dump(mode="json")
