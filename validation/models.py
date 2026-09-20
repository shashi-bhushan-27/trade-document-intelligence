"""Data models for validation results, low-confidence flags, and correction records.

All models provide .to_dict() methods for seamless JSON serialization.
"""

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional


class ValidationStatus(str, Enum):
    PASSED = "PASSED"
    FLAGGED_FOR_REVIEW = "FLAGGED_FOR_REVIEW"
    MISMATCH_DETECTED = "MISMATCH_DETECTED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass
class LowConfidenceField:
    """Record of a field falling below the confidence threshold."""
    document_type: str
    field_name: str
    value: Any
    confidence: float
    status: str = ValidationStatus.FLAGGED_FOR_REVIEW.value
    reason: str = "Confidence score below configured threshold"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CheckResult:
    """Result of a specific cross-document validation check."""
    check_name: str
    status: str
    details: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CorrectionRecord:
    """Audit record for a human reviewer correction."""
    document_type: str
    field_name: str
    original_value: Any
    corrected_value: Any
    reviewer: str
    timestamp: str
    reason: str = "Corrected after human review"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationReport:
    """Comprehensive validation report for a set of trade documents."""
    overall_status: str
    low_confidence_fields: List[Dict[str, Any]] = field(default_factory=list)
    mismatches: List[Dict[str, Any]] = field(default_factory=list)
    checks: List[Dict[str, Any]] = field(default_factory=list)
    corrections: List[Dict[str, Any]] = field(default_factory=list)
    validated_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
