"""Cross-document check engine and low-confidence field detector.

Implements all 4 cross-document checks from the project brief:
1. Supplier Invoice ↔ E-Way Bill (invoice_number)
2. E-Way Bill ↔ GRN (vehicle_number)
3. Supplier Invoice ↔ GRN (quantity vs received_quantity with tolerance calculation)
4. Weighbridge Receipt ↔ GRN / Supplier Invoice (weight comparison where applicable)
"""

from typing import Any, Dict, List, Optional, Tuple

from validation.config import ValidationConfig
from validation.models import (
    CheckResult,
    LowConfidenceField,
    ValidationStatus,
)


def normalize_identifier(value: Any) -> str:
    """Normalize identifier fields by converting to string, trimming, and upper-casing."""
    if value is None:
        return ""
    return str(value).strip().upper()


def extract_field_value_and_confidence(field_data: Any) -> Tuple[Any, float]:
    """Extract value and confidence score from a field structure."""
    if isinstance(field_data, dict):
        val = field_data.get("value")
        conf = float(field_data.get("confidence", 1.0))
        return val, conf
    return field_data, 1.0


def check_low_confidence_fields(
    documents: Dict[str, Any], config: ValidationConfig
) -> List[LowConfidenceField]:
    """Scan all document fields and flag any field where confidence < threshold."""
    flagged: List[LowConfidenceField] = []
    
    # Handle single document wrapper or dictionary of documents
    doc_items = documents.get("documents", documents) if isinstance(documents, dict) else documents
    if not isinstance(doc_items, dict):
        return flagged

    for doc_type, doc_content in doc_items.items():
        if not isinstance(doc_content, dict):
            continue
        fields = doc_content.get("fields", {})
        if not isinstance(fields, dict):
            continue
            
        for field_name, field_info in fields.items():
            val, conf = extract_field_value_and_confidence(field_info)
            if conf < config.confidence_threshold:
                flagged.append(
                    LowConfidenceField(
                        document_type=doc_type,
                        field_name=field_name,
                        value=val,
                        confidence=conf,
                        status=ValidationStatus.FLAGGED_FOR_REVIEW.value,
                        reason=f"Confidence score {conf:.2f} is below configured threshold {config.confidence_threshold:.2f}",
                    )
                )

    return flagged


def _get_document(documents: Dict[str, Any], doc_type: str) -> Optional[Dict[str, Any]]:
    """Safely extract a document dictionary from the transaction dictionary."""

    doc_items = documents.get("documents", documents) if isinstance(documents, dict) else documents
    if isinstance(doc_items, dict) and doc_type in doc_items:
        return doc_items[doc_type]
    return None


def _get_field_val(doc_dict: Dict[str, Any], field_name: str) -> Tuple[bool, Any]:
    """Get field value from document dictionary. Returns (exists, value)."""
    if not isinstance(doc_dict, dict):
        return False, None
    fields = doc_dict.get("fields", {})
    if isinstance(fields, dict) and field_name in fields:
        val, _ = extract_field_value_and_confidence(fields[field_name])
        return True, val
    return False, None


# Alias for readability
Optional_Dict = Optional[Dict[str, Any]]


def check_invoice_vs_eway_bill(documents: Dict[str, Any]) -> CheckResult:
    """CHECK 1: Supplier Invoice ↔ E-Way Bill (invoice_number match)."""
    check_name = "Supplier Invoice vs E-Way Bill - invoice_number match"
    
    inv_doc = _get_document(documents, "supplier_invoice")
    ewb_doc = _get_document(documents, "e_way_bill")

    if not inv_doc or not ewb_doc:
        missing = []
        if not inv_doc:
            missing.append("supplier_invoice")
        if not ewb_doc:
            missing.append("e_way_bill")
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": f"Missing required document(s) for check: {', '.join(missing)}"
            },
        )

    has_inv, inv_num = _get_field_val(inv_doc, "invoice_number")
    has_ewb, ewb_num = _get_field_val(ewb_doc, "invoice_number")

    if not has_inv or not has_ewb:
        missing_fields = []
        if not has_inv:
            missing_fields.append("supplier_invoice.invoice_number")
        if not has_ewb:
            missing_fields.append("e_way_bill.invoice_number")
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": f"Missing field(s) for check: {', '.join(missing_fields)}"
            },
        )

    norm_inv = normalize_identifier(inv_num)
    norm_ewb = normalize_identifier(ewb_num)

    if norm_inv == norm_ewb:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.PASSED.value,
            details={
                "supplier_invoice_number": inv_num,
                "e_way_bill_invoice_number": ewb_num,
                "explanation": f"Invoice numbers match perfectly ('{inv_num}')",
            },
        )
    else:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.MISMATCH_DETECTED.value,
            details={
                "supplier_invoice_number": inv_num,
                "e_way_bill_invoice_number": ewb_num,
                "explanation": f"Invoice number mismatch: Supplier Invoice has '{inv_num}' while E-Way Bill has '{ewb_num}'",
            },
        )


def check_eway_bill_vs_grn(documents: Dict[str, Any]) -> CheckResult:
    """CHECK 2: E-Way Bill ↔ GRN (vehicle_number match)."""
    check_name = "E-Way Bill vs GRN - vehicle_number match"

    ewb_doc = _get_document(documents, "e_way_bill")
    grn_doc = _get_document(documents, "grn")

    if not ewb_doc or not grn_doc:
        missing = []
        if not ewb_doc:
            missing.append("e_way_bill")
        if not grn_doc:
            missing.append("grn")
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": f"Missing required document(s) for check: {', '.join(missing)}"
            },
        )

    has_ewb_v, ewb_veh = _get_field_val(ewb_doc, "vehicle_number")
    has_grn_v, grn_veh = _get_field_val(grn_doc, "vehicle_number")

    if not has_ewb_v or not has_grn_v:
        missing_fields = []
        if not has_ewb_v:
            missing_fields.append("e_way_bill.vehicle_number")
        if not has_grn_v:
            missing_fields.append("grn.vehicle_number")
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": f"Missing field(s) for check: {', '.join(missing_fields)}"
            },
        )

    norm_ewb = normalize_identifier(ewb_veh)
    norm_grn = normalize_identifier(grn_veh)

    if norm_ewb == norm_grn:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.PASSED.value,
            details={
                "eway_bill_vehicle_number": ewb_veh,
                "grn_vehicle_number": grn_veh,
                "explanation": f"Vehicle numbers match perfectly ('{ewb_veh}')",
            },
        )
    else:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.MISMATCH_DETECTED.value,
            details={
                "eway_bill_vehicle_number": ewb_veh,
                "grn_vehicle_number": grn_veh,
                "explanation": f"Vehicle number mismatch: E-Way Bill has '{ewb_veh}' while GRN has '{grn_veh}'",
            },
        )


def check_invoice_vs_grn_quantity(
    documents: Dict[str, Any], config: ValidationConfig
) -> CheckResult:
    """CHECK 3: Supplier Invoice ↔ GRN (quantity vs received_quantity match)."""
    check_name = "Supplier Invoice vs GRN - quantity match"

    inv_doc = _get_document(documents, "supplier_invoice")
    grn_doc = _get_document(documents, "grn")

    if not inv_doc or not grn_doc:
        missing = []
        if not inv_doc:
            missing.append("supplier_invoice")
        if not grn_doc:
            missing.append("grn")
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": f"Missing required document(s) for check: {', '.join(missing)}"
            },
        )

    has_inv_q, inv_qty = _get_field_val(inv_doc, "quantity")
    has_grn_q, grn_qty = _get_field_val(grn_doc, "received_quantity")

    if not has_inv_q or not has_grn_q:
        missing_fields = []
        if not has_inv_q:
            missing_fields.append("supplier_invoice.quantity")
        if not has_grn_q:
            missing_fields.append("grn.received_quantity")
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": f"Missing field(s) for check: {', '.join(missing_fields)}"
            },
        )

    try:
        f_inv_qty = float(inv_qty)
        f_grn_qty = float(grn_qty)
    except (ValueError, TypeError):
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.MISMATCH_DETECTED.value,
            details={
                "invoice_quantity": inv_qty,
                "grn_received_quantity": grn_qty,
                "explanation": f"Non-numeric quantity values encountered: invoice.quantity={inv_qty}, grn.received_quantity={grn_qty}",
            },
        )

    diff = abs(f_inv_qty - f_grn_qty)
    diff_pct = (diff / f_inv_qty * 100.0) if f_inv_qty != 0 else (0.0 if diff == 0 else 100.0)
    diff_pct = round(diff_pct, 2)

    if diff_pct <= config.quantity_tolerance_percent:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.PASSED.value,
            details={
                "invoice_quantity": inv_qty,
                "grn_received_quantity": grn_qty,
                "difference": diff,
                "difference_percentage": diff_pct,
                "tolerance_percent": config.quantity_tolerance_percent,
                "explanation": f"Quantity match within tolerance ({diff_pct}% <= {config.quantity_tolerance_percent}%)",
            },
        )
    else:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.MISMATCH_DETECTED.value,
            details={
                "invoice_quantity": inv_qty,
                "grn_received_quantity": grn_qty,
                "difference": diff,
                "difference_percentage": diff_pct,
                "tolerance_percent": config.quantity_tolerance_percent,
                "explanation": f"Quantity mismatch: Supplier Invoice quantity is {inv_qty}, but GRN received_quantity is {grn_qty} (difference: {diff}, {diff_pct}%)",
            },
        )


def check_weighbridge_vs_grn_or_invoice(
    documents: Dict[str, Any], config: ValidationConfig
) -> CheckResult:
    """CHECK 4: Weighbridge Receipt ↔ GRN / Supplier Invoice (weight comparison).
    
    Compares net_weight (or gross/tare weight) ONLY if a compatible counterpart weight field exists.
    If no compatible counterpart weight field exists in GRN or Supplier Invoice, returns NOT_APPLICABLE.
    """
    check_name = "Weighbridge Receipt vs GRN / Supplier Invoice - weight match"

    wb_doc = _get_document(documents, "weighbridge_receipt")
    if not wb_doc:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": "Weighbridge Receipt document not provided in transaction payload"
            },
        )

    # Check for net_weight, gross_weight, or tare_weight in Weighbridge Receipt
    wb_weight_field = None
    wb_weight_val = None
    for w_name in ["net_weight", "gross_weight", "tare_weight"]:
        has_w, val = _get_field_val(wb_doc, w_name)
        if has_w:
            wb_weight_field = w_name
            wb_weight_val = val
            break

    if wb_weight_val is None:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "explanation": "Weighbridge Receipt contains no weight fields (net_weight, gross_weight, or tare_weight)"
            },
        )

    # Look for counterpart weight field in GRN or Supplier Invoice
    grn_doc = _get_document(documents, "grn")
    inv_doc = _get_document(documents, "supplier_invoice")

    counterpart_doc_name = None
    counterpart_field_name = None
    counterpart_val = None

    # Check GRN weight fields
    if grn_doc:
        for candidate_field in ["net_weight", "received_weight", "gross_weight", "weight"]:
            has_cp, val = _get_field_val(grn_doc, candidate_field)
            if has_cp:
                counterpart_doc_name = "grn"
                counterpart_field_name = candidate_field
                counterpart_val = val
                break

    # If not found in GRN, check Supplier Invoice weight fields
    if counterpart_val is None and inv_doc:
        for candidate_field in ["net_weight", "shipped_weight", "gross_weight", "weight"]:
            has_cp, val = _get_field_val(inv_doc, candidate_field)
            if has_cp:
                counterpart_doc_name = "supplier_invoice"
                counterpart_field_name = candidate_field
                counterpart_val = val
                break

    if counterpart_val is None:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.NOT_APPLICABLE.value,
            details={
                "weighbridge_field": wb_weight_field,
                "weighbridge_weight": wb_weight_val,
                "explanation": "Weight comparison NOT_APPLICABLE: No counterpart weight field found in GRN or Supplier Invoice",
            },
        )

    try:
        f_wb_weight = float(wb_weight_val)
        f_cp_weight = float(counterpart_val)
    except (ValueError, TypeError):
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.MISMATCH_DETECTED.value,
            details={
                "weighbridge_weight": wb_weight_val,
                "counterpart_document": counterpart_doc_name,
                "counterpart_field": counterpart_field_name,
                "counterpart_weight": counterpart_val,
                "explanation": f"Non-numeric weight values encountered: weighbridge={wb_weight_val}, {counterpart_doc_name}.{counterpart_field_name}={counterpart_val}",
            },
        )

    diff = abs(f_wb_weight - f_cp_weight)
    diff_pct = (diff / f_wb_weight * 100.0) if f_wb_weight != 0 else (0.0 if diff == 0 else 100.0)
    diff_pct = round(diff_pct, 2)

    if diff_pct <= config.weight_tolerance_percent:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.PASSED.value,
            details={
                "weighbridge_field": wb_weight_field,
                "weighbridge_weight": wb_weight_val,
                "counterpart_document": counterpart_doc_name,
                "counterpart_field": counterpart_field_name,
                "counterpart_weight": counterpart_val,
                "difference": diff,
                "difference_percentage": diff_pct,
                "explanation": f"Weight match within tolerance ({diff_pct}% <= {config.weight_tolerance_percent}%)",
            },
        )
    else:
        return CheckResult(
            check_name=check_name,
            status=ValidationStatus.MISMATCH_DETECTED.value,
            details={
                "weighbridge_field": wb_weight_field,
                "weighbridge_weight": wb_weight_val,
                "counterpart_document": counterpart_doc_name,
                "counterpart_field": counterpart_field_name,
                "counterpart_weight": counterpart_val,
                "difference": diff,
                "difference_percentage": diff_pct,
                "explanation": f"Weight mismatch: Weighbridge {wb_weight_field} is {wb_weight_val}, but {counterpart_doc_name}.{counterpart_field_name} is {counterpart_val} (difference: {diff}, {diff_pct}%)",
            },
        )
