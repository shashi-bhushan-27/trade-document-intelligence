"""Human-in-the-Loop correction workflow engine.

Allows human reviewers to correct flagged fields or mismatched values,
recording an audit log entry containing original_value, corrected_value,
reviewer ID, timestamp, document_type, and field_name.
"""

from datetime import datetime, timezone
import copy
from typing import Any, Dict, List, Tuple
from validation.models import CorrectionRecord


def apply_field_correction(
    documents: Dict[str, Any],
    document_type: str,
    field_name: str,
    corrected_value: Any,
    reviewer: str,
    reason: str = "Corrected after human review",
) -> Tuple[Dict[str, Any], CorrectionRecord]:
    """Apply a human reviewer correction to a specific document field.

    Args:
        documents: Raw document payload or transaction dict.
        document_type: The document key (e.g. 'supplier_invoice', 'grn', 'e_way_bill').
        field_name: The field key (e.g. 'quantity', 'invoice_number').
        corrected_value: The new value supplied by the reviewer.
        reviewer: Identifier of the human reviewer (e.g. 'checker-001').
        reason: Human explanation for the correction.

    Returns:
        Tuple containing (updated_documents_dict, CorrectionRecord).
    """
    # Create deep copy to ensure immutability of input dataset
    updated_docs = copy.deepcopy(documents)

    doc_items = updated_docs.get("documents", updated_docs)
    if not isinstance(doc_items, dict) or document_type not in doc_items:
        raise KeyError(f"Document type '{document_type}' not found in payload.")

    doc_data = doc_items[document_type]
    fields = doc_data.get("fields", {})
    if not isinstance(fields, dict) or field_name not in fields:
        raise KeyError(
            f"Field '{field_name}' not found in document '{document_type}'."
        )

    field_obj = fields[field_name]
    if isinstance(field_obj, dict):
        original_val = field_obj.get("value")
        # Update value, mark as manually corrected, and boost confidence score
        field_obj["value"] = corrected_value
        field_obj["manually_corrected"] = True
        field_obj["corrected_by"] = reviewer
        field_obj["confidence"] = 1.0  # Human verified value has full confidence
    else:
        original_val = field_obj
        fields[field_name] = {
            "value": corrected_value,
            "confidence": 1.0,
            "manually_corrected": True,
            "corrected_by": reviewer,
        }

    timestamp = datetime.now(timezone.utc).isoformat()

    record = CorrectionRecord(
        document_type=document_type,
        field_name=field_name,
        original_value=original_val,
        corrected_value=corrected_value,
        reviewer=reviewer,
        timestamp=timestamp,
        reason=reason,
    )

    # Append to corrections history list in payload if present
    if "corrections" not in updated_docs:
        updated_docs["corrections"] = []
    updated_docs["corrections"].append(record.to_dict())

    return updated_docs, record
