"""Comprehensive test suite for Validation + Human-in-the-Loop module.

Verifies:
1. Confidence threshold flagging
2. Invoice ↔ E-Way Bill invoice_number match
3. E-Way Bill ↔ GRN vehicle_number match
4. Invoice quantity ↔ GRN received_quantity match
5. Quantity mismatch and difference percentage calculation
6. Weight comparison when applicable
7. NOT_APPLICABLE behavior when weight counterpart is missing
8. Human correction execution
9. Preservation of original value
10. Correction audit record structure
11. Re-validation after correction
"""

import json
from pathlib import Path
import pytest

from validation.config import ValidationConfig
from validation.engine import apply_correction, validate_documents
from validation.models import ValidationStatus


@pytest.fixture
def sample_data():
    """Load the dummy trade documents dataset."""
    dataset_path = Path(__file__).parent.parent / "datasets" / "sample_trade_documents.json"
    with open(dataset_path, "r") as f:
        return json.load(f)


def test_1_confidence_threshold_flagging(sample_data):
    """Test 1: Confidence threshold flagging for fields below configured limit."""
    doc = sample_data["low_confidence_transaction"]
    config = ValidationConfig(confidence_threshold=0.80)
    
    report = validate_documents(doc, config)
    
    assert report.overall_status == ValidationStatus.FLAGGED_FOR_REVIEW.value
    assert len(report.low_confidence_fields) == 1
    flagged = report.low_confidence_fields[0]
    assert flagged["document_type"] == "supplier_invoice"
    assert flagged["field_name"] == "quantity"
    assert flagged["value"] == 500
    assert flagged["confidence"] == 0.62
    assert "below configured threshold" in flagged["reason"]


def test_2_invoice_vs_eway_number_match(sample_data):
    """Test 2: Invoice number match between Supplier Invoice and E-Way Bill."""
    doc = sample_data["valid_transaction"]
    report = validate_documents(doc)
    
    check_inv_ewb = next(
        c for c in report.checks if c["check_name"] == "Supplier Invoice vs E-Way Bill - invoice_number match"
    )
    assert check_inv_ewb["status"] == ValidationStatus.PASSED.value
    assert check_inv_ewb["details"]["supplier_invoice_number"] == "INV-2026-0451"


def test_3_eway_vs_grn_vehicle_match(sample_data):
    """Test 3: Vehicle number match between E-Way Bill and GRN."""
    doc = sample_data["valid_transaction"]
    report = validate_documents(doc)
    
    check_veh = next(
        c for c in report.checks if c["check_name"] == "E-Way Bill vs GRN - vehicle_number match"
    )
    assert check_veh["status"] == ValidationStatus.PASSED.value
    assert check_veh["details"]["eway_bill_vehicle_number"] == "KA-01-AB-1234"


def test_4_invoice_qty_vs_grn_qty_match(sample_data):
    """Test 4: Invoice quantity matches GRN received_quantity."""
    doc = sample_data["valid_transaction"]
    report = validate_documents(doc)
    
    check_qty = next(
        c for c in report.checks if c["check_name"] == "Supplier Invoice vs GRN - quantity match"
    )
    assert check_qty["status"] == ValidationStatus.PASSED.value
    assert check_qty["details"]["invoice_quantity"] == 500
    assert check_qty["details"]["grn_received_quantity"] == 500
    assert check_qty["details"]["difference"] == 0.0


def test_5_quantity_mismatch_and_difference_percentage(sample_data):
    """Test 5: Quantity mismatch calculation with difference and difference percentage."""
    doc = sample_data["mismatch_transaction"]
    report = validate_documents(doc)
    
    assert report.overall_status == ValidationStatus.MISMATCH_DETECTED.value
    check_qty = next(
        c for c in report.checks if c["check_name"] == "Supplier Invoice vs GRN - quantity match"
    )
    assert check_qty["status"] == ValidationStatus.MISMATCH_DETECTED.value
    assert check_qty["details"]["invoice_quantity"] == 500
    assert check_qty["details"]["grn_received_quantity"] == 460
    assert check_qty["details"]["difference"] == 40.0
    assert check_qty["details"]["difference_percentage"] == 8.0


def test_6_weight_comparison_applicable(sample_data):
    """Test 6: Weight comparison performed when compatible counterpart exists."""
    doc = sample_data["valid_transaction"]
    report = validate_documents(doc)
    
    check_weight = next(
        c for c in report.checks if c["check_name"] == "Weighbridge Receipt vs GRN / Supplier Invoice - weight match"
    )
    assert check_weight["status"] == ValidationStatus.PASSED.value
    assert check_weight["details"]["weighbridge_weight"] == 2500.0
    assert check_weight["details"]["counterpart_weight"] == 2500.0


def test_7_not_applicable_when_weight_counterpart_missing(sample_data):
    """Test 7: Weight check returns NOT_APPLICABLE when counterpart weight field is absent."""
    doc = sample_data["missing_weight_counterpart_transaction"]
    report = validate_documents(doc)
    
    check_weight = next(
        c for c in report.checks if c["check_name"] == "Weighbridge Receipt vs GRN / Supplier Invoice - weight match"
    )
    assert check_weight["status"] == ValidationStatus.NOT_APPLICABLE.value
    assert "NOT_APPLICABLE" in check_weight["details"]["explanation"]


def test_8_human_correction_updates_value(sample_data):
    """Test 8: Human correction updates the document field value."""
    doc = sample_data["mismatch_transaction"]
    
    # Correct invoice quantity to 460 to match GRN received quantity
    updated_docs, report = apply_correction(
        documents=doc,
        document_type="supplier_invoice",
        field_name="quantity",
        corrected_value=460,
        reviewer="checker-001",
        reason="Corrected invoice quantity after source document audit",
    )
    
    updated_field = updated_docs["documents"]["supplier_invoice"]["fields"]["quantity"]
    assert updated_field["value"] == 460
    assert updated_field["manually_corrected"] is True
    assert updated_field["corrected_by"] == "checker-001"


def test_9_preservation_of_original_value(sample_data):
    """Test 9: Human correction preserves the original field value."""
    doc = sample_data["mismatch_transaction"]
    
    updated_docs, report = apply_correction(
        documents=doc,
        document_type="supplier_invoice",
        field_name="quantity",
        corrected_value=460,
        reviewer="checker-002",
    )
    
    assert "corrections" in updated_docs
    audit_entry = updated_docs["corrections"][-1]
    assert audit_entry["original_value"] == 500
    assert audit_entry["corrected_value"] == 460


def test_10_correction_audit_record_structure(sample_data):
    """Test 10: Correction audit log contains all required metadata."""
    doc = sample_data["low_confidence_transaction"]
    
    updated_docs, report = apply_correction(
        documents=doc,
        document_type="supplier_invoice",
        field_name="quantity",
        corrected_value=500,
        reviewer="checker-999",
        reason="Confirmed with supplier",
    )
    
    assert len(report.corrections) == 1
    audit = report.corrections[0]
    assert audit["document_type"] == "supplier_invoice"
    assert audit["field_name"] == "quantity"
    assert audit["original_value"] == 500
    assert audit["corrected_value"] == 500
    assert audit["reviewer"] == "checker-999"
    assert audit["reason"] == "Confirmed with supplier"
    assert "timestamp" in audit


def test_11_revalidation_after_correction(sample_data):
    """Test 11: Re-validation reflects corrected data, clearing mismatch flags."""
    doc = sample_data["mismatch_transaction"]
    
    # Initial validation shows MISMATCH_DETECTED due to quantity 500 vs 460 & weight 2500 vs 2300
    report_initial = validate_documents(doc)
    assert report_initial.overall_status == ValidationStatus.MISMATCH_DETECTED.value
    
    # Step 1: Correct quantity mismatch (500 -> 460)
    updated_docs_1, report_1 = apply_correction(
        documents=doc,
        document_type="supplier_invoice",
        field_name="quantity",
        corrected_value=460,
        reviewer="checker-001",
    )
    check_qty_1 = next(
        c for c in report_1.checks if c["check_name"] == "Supplier Invoice vs GRN - quantity match"
    )
    assert check_qty_1["status"] == ValidationStatus.PASSED.value

    # Step 2: Correct weight mismatch in weighbridge (2500 -> 2300)
    updated_docs_2, report_2 = apply_correction(
        documents=updated_docs_1,
        document_type="weighbridge_receipt",
        field_name="net_weight",
        corrected_value=2300.0,
        reviewer="checker-001",
    )
    check_weight_2 = next(
        c for c in report_2.checks if c["check_name"] == "Weighbridge Receipt vs GRN / Supplier Invoice - weight match"
    )
    assert check_weight_2["status"] == ValidationStatus.PASSED.value
    
    # Overall status should now be PASSED
    assert report_2.overall_status == ValidationStatus.PASSED.value
    assert len(report_2.mismatches) == 0
