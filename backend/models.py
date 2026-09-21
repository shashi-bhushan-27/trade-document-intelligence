from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey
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