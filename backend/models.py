from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime

from backend.database import Base


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(String(50), unique=True, nullable=False, index=True)
    status = Column(String(30), default="processing")
    created_at = Column(DateTime, default=datetime.utcnow)

    documents = relationship(
        "Document",
        back_populates="transaction",
        cascade="all, delete-orphan"
    )

    validation_results = relationship(
        "ValidationResult",
        back_populates="transaction",
        cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(String(50), unique=True, nullable=False, index=True)

    transaction_id = Column(
        Integer,
        ForeignKey("transactions.id"),
        nullable=True
    )

    document_type = Column(String(50), nullable=False)
    filename = Column(String(255), nullable=False)
    file_type = Column(String(20))
    file_path = Column(String(500))

    raw_ocr_text = Column(Text)
    ocr_confidence = Column(Float)

    # JSON list aligned 1:1 with raw_ocr_text: each character's OCR
    # confidence, null for layout whitespace. Kept with the document so the
    # review UI can show exactly which characters were doubtful, and as
    # character-level training signal later.
    ocr_char_confidences = Column(Text)
    # Share of the text read from low-confidence lines - the router's
    # "is this handwritten?" signal (see backend/main.py:ocr_is_unreliable).
    ocr_low_confidence_ratio = Column(Float)

    # Which path and model produced this document's fields, e.g.
    # "ocr_text+openai/gpt-oss-20b" (OCR text read by an LLM),
    # "vision+gemini-3.8-flash" (handwritten / low-confidence fallback) or
    # "ocr_text_rules_only". Provenance for the review UI and a future
    # training-data export, not used in any extraction logic itself.
    source_engine = Column(String(100))

    status = Column(String(30), default="processing")
    created_at = Column(DateTime, default=datetime.utcnow)

    transaction = relationship(
        "Transaction",
        back_populates="documents"
    )

    fields = relationship(
        "DocumentField",
        back_populates="document",
        cascade="all, delete-orphan"
    )

    corrections = relationship(
        "Correction",
        back_populates="document",
        cascade="all, delete-orphan"
    )


class DocumentField(Base):
    __tablename__ = "document_fields"

    id = Column(Integer, primary_key=True, index=True)

    document_id = Column(
        Integer,
        ForeignKey("documents.id"),
        nullable=False
    )

    field_name = Column(String(100), nullable=False)
    field_value = Column(Text)
    confidence = Column(Float)

    unit = Column(String(30))
    currency = Column(String(10))

    # How well OCR read this value: mean and weakest character confidence
    # over the span of raw_ocr_text it was read from. Null when the value
    # isn't in the OCR text (e.g. read from the image by the vision path).
    ocr_confidence = Column(Float)
    ocr_min_char_confidence = Column(Float)
    ocr_span_start = Column(Integer)
    ocr_span_end = Column(Integer)

    document = relationship(
        "Document",
        back_populates="fields"
    )


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id = Column(Integer, primary_key=True, index=True)

    transaction_id = Column(
        Integer,
        ForeignKey("transactions.id"),
        nullable=False
    )

    check_type = Column(String(100), nullable=False)

    field_1 = Column(String(100))
    value_1 = Column(Text)

    field_2 = Column(String(100))
    value_2 = Column(Text)

    result = Column(String(20), nullable=False)
    difference = Column(Float)
    message = Column(Text)

    created_at = Column(DateTime, default=datetime.utcnow)

    transaction = relationship(
        "Transaction",
        back_populates="validation_results"
    )


class Correction(Base):
    __tablename__ = "corrections"

    id = Column(Integer, primary_key=True, index=True)

    document_id = Column(
        Integer,
        ForeignKey("documents.id"),
        nullable=False
    )

    field_name = Column(String(100), nullable=False)

    original_value = Column(Text)
    corrected_value = Column(Text)

    original_confidence = Column(Float)

    corrected_by = Column(String(100))
    corrected_at = Column(DateTime, default=datetime.utcnow)

    document = relationship(
        "Document",
        back_populates="corrections"
    )


class MasterValue(Base):
    """
    Known-good values per field, used to suggest a correction when a
    reviewer flags an extracted value as wrong (e.g. the extracted
    GSTIN has a typo, but a very similar one is already known).

    Seeded from reviewer corrections today (see crud.upsert_master_value,
    called from POST /corrections); could also be bulk-imported from an
    existing vendor/GSTIN master list later without changing this shape.
    """

    __tablename__ = "master_values"
    __table_args__ = (
        UniqueConstraint("field_name", "value", name="uq_master_value_field_value"),
    )

    id = Column(Integer, primary_key=True, index=True)

    field_name = Column(String(100), nullable=False, index=True)
    value = Column(String(255), nullable=False)
    entity_name = Column(String(255))

    source = Column(String(20), default="correction")
    created_at = Column(DateTime, default=datetime.utcnow)