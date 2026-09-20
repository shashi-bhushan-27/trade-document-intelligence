"""Validation and Human-in-the-Loop module for Trade Document Intelligence.

Provides cross-document checks, low-confidence field flagging,
and audit-logged human correction workflows.
"""

from validation.config import ValidationConfig
from validation.engine import validate_documents, apply_correction

__all__ = ["validate_documents", "apply_correction", "ValidationConfig"]
