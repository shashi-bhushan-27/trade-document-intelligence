"""Weighbridge receipt extraction.

The text mirrors the layout-preserving OCR of a real weighment slip.
"""

from __future__ import annotations

from extraction import DocumentType, extract_document
from extraction.extractor import DocumentExtractor
from validation.engine import validate_documents

WEIGHBRIDGE_SLIP = (
    "                    JAI HANUMAN WEIGH BRIDGE\n"
    "            IDA RAMPUR [M] DHARMASAGAR [D] WARANGAL\n"
    " RST NO      :   1604\n"
    " CUSTOMER    :                            VEHICLE NO  :   TS03T 4192\n"
    " BAGS        :                            MATERIAL    :\n"
    " GROSS Wt    :   49650 Kg                 Date : 15-09-2026    Time : 01:00\n"
    " TARE  Wt    :   17200 Kg                 Date : 15-09-2026    Time : 01:30\n"
    " NET   Wt    :   32450 Kg      THREE TWO FOUR FIVE ZERO kg\n"
    " Charges(1)  :  Rs: 100\n"
)


def test_weighbridge_slip_is_read_by_the_rules():
    result = DocumentExtractor(use_llm=False).extract(WEIGHBRIDGE_SLIP, "weighbridge")
    values = {name: field.value for name, field in result.fields.items()}

    assert values["slip_number"] == "1604"
    assert values["vehicle_number"] == "TS03T4192"
    assert values["gross_weight"] == 49650
    assert values["tare_weight"] == 17200
    assert values["net_weight"] == 32450
    assert values["weighment_date"] == "2026-09-15"
    # "MATERIAL :" is printed but left blank on this slip.
    assert values["material"] is None


def test_weighbridge_slips_are_recognized_without_a_declared_type():
    result = extract_document(WEIGHBRIDGE_SLIP)

    assert result.document_type is DocumentType.WEIGHBRIDGE


def test_net_weight_is_checked_against_the_grn_weight():
    grn = DocumentExtractor(use_llm=False).extract(
        "GOODS RECEIVED NOTE\nNo: 828\nVehicle No: TS03T4192\nActual weight received: 32450 kgs\n",
        "grn",
    )
    slip = DocumentExtractor(use_llm=False).extract(WEIGHBRIDGE_SLIP, "weighbridge")

    def payload(result):
        return {"fields": {n: {"value": f.value, "confidence": f.confidence} for n, f in result.fields.items() if f.value is not None}}

    report = validate_documents({"grn": payload(grn), "weighbridge_receipt": payload(slip)})
    weight_check = next(check for check in report.checks if "Weighbridge" in check["check_name"])

    assert grn.fields["received_weight"].value == 32450
    assert weight_check["status"] == "PASSED"
