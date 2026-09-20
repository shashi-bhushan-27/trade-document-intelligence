"""Unified Validation Engine for Trade Document Intelligence.

Exposes public interface functions:
- validate_documents(documents, config=None) -> ValidationReport
- apply_correction(documents, document_type, field_name, corrected_value, reviewer, reason=..., config=None)
"""

from typing import Any, Dict, Optional, Tuple
from validation.checker import (
    check_eway_bill_vs_grn,
    check_invoice_vs_grn_quantity,
    check_invoice_vs_eway_bill,
    check_low_confidence_fields,
    check_weighbridge_vs_grn_or_invoice,
)
from validation.config import ValidationConfig
from validation.correction import apply_field_correction
from validation.models import ValidationReport, ValidationStatus


def validate_documents(
    documents: Dict[str, Any],
    config: Optional[ValidationConfig] = None,
) -> ValidationReport:
    """Validate extracted trade documents against cross-document rules and confidence thresholds.

    Args:
        documents: JSON-compatible document payload dictionary.
        config: Optional ValidationConfig instance (defaults to threshold=0.80, tolerances=0.0%).

    Returns:
        ValidationReport object with overall_status, low_confidence_fields, mismatches,
        checks, corrections audit trail, and validated_data.
    """
    if config is None:
        config = ValidationConfig()

    # 1. Low Confidence Flagging
    low_conf_objs = check_low_confidence_fields(documents, config)
    low_confidence_list = [item.to_dict() for item in low_conf_objs]

    # 2. Run All 4 Cross-Document Checks
    check_results = [
        check_invoice_vs_eway_bill(documents),
        check_eway_bill_vs_grn(documents),
        check_invoice_vs_grn_quantity(documents, config),
        check_weighbridge_vs_grn_or_invoice(documents, config),
    ]

    checks_list = [res.to_dict() for res in check_results]

    # Collect mismatches
    mismatches = [
        res.to_dict()
        for res in check_results
        if res.status == ValidationStatus.MISMATCH_DETECTED.value
    ]

    # 3. Determine Overall Status
    if mismatches:
        overall_status = ValidationStatus.MISMATCH_DETECTED.value
    elif low_confidence_list:
        overall_status = ValidationStatus.FLAGGED_FOR_REVIEW.value
    else:
        overall_status = ValidationStatus.PASSED.value

    # Extract existing corrections history if present
    existing_corrections = documents.get("corrections", []) if isinstance(documents, dict) else []

    return ValidationReport(
        overall_status=overall_status,
        low_confidence_fields=low_confidence_list,
        mismatches=mismatches,
        checks=checks_list,
        corrections=existing_corrections,
        validated_data=documents,
    )


def apply_correction(
    documents: Dict[str, Any],
    document_type: str,
    field_name: str,
    corrected_value: Any,
    reviewer: str,
    reason: str = "Corrected after human review",
    config: Optional[ValidationConfig] = None,
) -> Tuple[Dict[str, Any], ValidationReport]:
    """Apply a human correction to a document field and re-run validation on the updated data.

    Args:
        documents: Input document payload dictionary.
        document_type: The document key ('supplier_invoice', 'grn', etc.).
        field_name: The field key ('quantity', 'invoice_number', etc.).
        corrected_value: New value supplied by reviewer.
        reviewer: Identifier of the reviewer.
        reason: Human explanation for the correction.
        config: Optional ValidationConfig instance.

    Returns:
        Tuple of (updated_documents_payload, updated_ValidationReport).
    """
    if config is None:
        config = ValidationConfig()

    updated_docs, _ = apply_field_correction(
        documents=documents,
        document_type=document_type,
        field_name=field_name,
        corrected_value=corrected_value,
        reviewer=reviewer,
        reason=reason,
    )

    report = validate_documents(updated_docs, config=config)
    return updated_docs, report
