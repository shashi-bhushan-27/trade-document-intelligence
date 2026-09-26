from sqlalchemy.orm import Session

from backend import crud
from backend.database import (
    CONFIDENCE_THRESHOLD,
    QUANTITY_TOLERANCE_PERCENT,
    WEIGHT_TOLERANCE_PERCENT
)

from validation.config import ValidationConfig
from validation.engine import validate_documents


# --------------------------------------------------
# DOCUMENT TYPE MAPPING
#
# The backend stores document_type as "invoice" / "eway_bill" / "grn",
# but the shared validation engine (validation/checker.py) expects the
# brief's own document names.
# --------------------------------------------------

_DOCUMENT_TYPE_KEYS = {
    "invoice": "supplier_invoice",
    "eway_bill": "e_way_bill",
    "e-way_bill": "e_way_bill",
    "e-way bill": "e_way_bill",
    "grn": "grn",
    "weighbridge": "weighbridge_receipt",
    "weighbridge_receipt": "weighbridge_receipt",
}

# Maps the shared engine's long, human-readable check_name onto the
# short check_type slugs already used by the stored ValidationResult
# rows and the frontend's check_type -> title lookup.
_CHECK_NAME_TO_TYPE = {
    "Supplier Invoice vs E-Way Bill - invoice_number match":
        "invoice_eway_bill_invoice_number",
    "E-Way Bill vs GRN - vehicle_number match":
        "eway_bill_grn_vehicle_number",
    "Supplier Invoice vs GRN - quantity match":
        "invoice_grn_quantity",
    "Weighbridge Receipt vs GRN / Supplier Invoice - weight match":
        "weighbridge_grn_invoice_weight",
}

_STATUS_TO_RESULT = {
    "PASSED": "MATCH",
    "MISMATCH_DETECTED": "MISMATCH",
    "NOT_APPLICABLE": "NOT_FOUND",
}

# Which two values inside a CheckResult's details dict to surface as
# this check's field_1/value_1 and field_2/value_2, per check_name.
_CHECK_DETAIL_KEYS = {
    "Supplier Invoice vs E-Way Bill - invoice_number match": (
        "invoice_number", "supplier_invoice_number",
        "invoice_number", "e_way_bill_invoice_number",
    ),
    "E-Way Bill vs GRN - vehicle_number match": (
        "vehicle_number", "eway_bill_vehicle_number",
        "vehicle_number", "grn_vehicle_number",
    ),
    "Supplier Invoice vs GRN - quantity match": (
        "quantity", "invoice_quantity",
        "received_quantity", "grn_received_quantity",
    ),
    "Weighbridge Receipt vs GRN / Supplier Invoice - weight match": (
        "weight", "weighbridge_weight",
        "weight", "counterpart_weight",
    ),
}


def _build_documents_payload(transaction) -> dict:
    """Build the {document_key: {"fields": {...}}} payload the shared
    validation engine expects, from the transaction's stored documents.

    validation/checker.py treats a field's presence in this dict as
    proof it was successfully extracted (that's how it tells "both
    sides genuinely agree" apart from "neither side found a value").
    Fields we could not extract are stored with value=None so the
    reviewer dashboard can show them as missing; they must be left
    out here, or two failed extractions would look like a match.
    """

    payload = {}

    for document in transaction.documents:

        key = _DOCUMENT_TYPE_KEYS.get(
            (document.document_type or "").strip().lower()
        )

        if key is None:
            continue

        payload[key] = {
            "fields": {
                field.field_name: {
                    "value": field.field_value,
                    "confidence": field.confidence,
                }
                for field in document.fields
                if field.field_value is not None and field.kind != "printed"
            }
        }

    return payload


def _extract_check_fields(check: dict):
    """Pull (field_1, value_1, field_2, value_2, difference, message)
    out of one CheckResult dict for storage in ValidationResult."""

    details = check.get("details", {})
    message = details.get("explanation")
    difference = details.get("difference")

    mapping = _CHECK_DETAIL_KEYS.get(check["check_name"])
    if mapping is None:
        return None, None, None, None, difference, message

    field_1, value_1_key, field_2, value_2_key = mapping
    return (
        field_1,
        details.get(value_1_key),
        field_2,
        details.get(value_2_key),
        difference,
        message,
    )


def validate_transaction(
    db: Session,
    transaction_id: str
):
    """
    Run cross-document validation for a transaction using the shared
    validation engine (validation/engine.py), which covers all 4
    cross-document checks from the brief with a configurable
    match tolerance, instead of a backend-only re-implementation.
    """

    transaction = crud.get_transaction(
        db,
        transaction_id
    )

    if transaction is None:
        return None

    crud.delete_validation_results(
        db,
        transaction.id
    )

    documents_payload = _build_documents_payload(transaction)

    config = ValidationConfig(
        confidence_threshold=CONFIDENCE_THRESHOLD,
        quantity_tolerance_percent=QUANTITY_TOLERANCE_PERCENT,
        weight_tolerance_percent=WEIGHT_TOLERANCE_PERCENT,
    )

    report = validate_documents(
        documents_payload,
        config=config
    )

    results = []

    for check in report.checks:

        field_1, value_1, field_2, value_2, difference, message = (
            _extract_check_fields(check)
        )

        validation = crud.create_validation_result(
            db=db,
            transaction_id=transaction.id,
            check_type=_CHECK_NAME_TO_TYPE.get(
                check["check_name"],
                check["check_name"]
            ),
            field_1=field_1,
            value_1=value_1,
            field_2=field_2,
            value_2=value_2,
            result=_STATUS_TO_RESULT.get(
                check["status"],
                check["status"]
            ),
            difference=difference,
            message=message
        )

        results.append(validation)

    return results
