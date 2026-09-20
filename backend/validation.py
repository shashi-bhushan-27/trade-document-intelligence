from sqlalchemy.orm import Session

from backend import crud


def get_field_value(document, field_name):
    """
    Get a field value from a document.
    Returns None if the field does not exist.
    """
    for field in document.fields:
        if field.field_name == field_name:
            return field.field_value

    return None


def compare_values(value_1, value_2):
    """
    Compare two field values.
    """
    if value_1 is None or value_2 is None:
        return "NOT_FOUND"

    if str(value_1).strip().lower() == str(value_2).strip().lower():
        return "MATCH"

    return "MISMATCH"


def validate_transaction(
    db: Session,
    transaction_id: str
):
    """
    Run cross-document validation for a transaction.
    """

    transaction = crud.get_transaction(
        db,
        transaction_id
    )

    if transaction is None:
        return None

    documents = transaction.documents

    invoice = None
    eway_bill = None
    grn = None

    for document in documents:
        document_type = document.document_type.lower()

        if document_type == "invoice":
            invoice = document

        elif document_type in ["eway_bill", "e-way_bill", "e-way bill"]:
            eway_bill = document

        elif document_type == "grn":
            grn = document

    results = []

    # -------------------------------------------------
    # 1. Invoice ↔ E-Way Bill
    # Invoice Number Check
    # -------------------------------------------------

    if invoice and eway_bill:

        invoice_number = get_field_value(
            invoice,
            "invoice_number"
        )

        eway_invoice_number = get_field_value(
            eway_bill,
            "invoice_number"
        )

        result = compare_values(
            invoice_number,
            eway_invoice_number
        )

        if result == "MATCH":
            message = "Invoice number matches between Invoice and E-Way Bill."

        elif result == "MISMATCH":
            message = "Invoice number does not match between Invoice and E-Way Bill."

        else:
            message = "Invoice number is missing from one or both documents."

        validation = crud.create_validation_result(
            db=db,
            transaction_id=transaction.id,
            check_type="invoice_eway_bill_invoice_number",
            field_1="invoice_number",
            value_1=invoice_number,
            field_2="invoice_number",
            value_2=eway_invoice_number,
            result=result,
            message=message
        )

        results.append(validation)

    # -------------------------------------------------
    # 2. E-Way Bill ↔ GRN
    # Vehicle Number Check
    # -------------------------------------------------

    if eway_bill and grn:

        eway_vehicle_number = get_field_value(
            eway_bill,
            "vehicle_number"
        )

        grn_vehicle_number = get_field_value(
            grn,
            "vehicle_number"
        )

        result = compare_values(
            eway_vehicle_number,
            grn_vehicle_number
        )

        if result == "MATCH":
            message = "Vehicle number matches between E-Way Bill and GRN."

        elif result == "MISMATCH":
            message = "Vehicle number does not match between E-Way Bill and GRN."

        else:
            message = "Vehicle number is missing from one or both documents."

        validation = crud.create_validation_result(
            db=db,
            transaction_id=transaction.id,
            check_type="eway_bill_grn_vehicle_number",
            field_1="vehicle_number",
            value_1=eway_vehicle_number,
            field_2="vehicle_number",
            value_2=grn_vehicle_number,
            result=result,
            message=message
        )

        results.append(validation)

    # -------------------------------------------------
    # 3. Invoice ↔ GRN
    # Quantity Check
    # -------------------------------------------------

    if invoice and grn:

        invoice_quantity = get_field_value(
            invoice,
            "quantity"
        )

        grn_quantity = get_field_value(
            grn,
            "quantity"
        )

        if invoice_quantity is not None and grn_quantity is not None:

            try:
                invoice_qty = float(invoice_quantity)
                grn_qty = float(grn_quantity)

                difference = invoice_qty - grn_qty

                if difference == 0:
                    result = "MATCH"
                    message = "Invoice quantity matches GRN quantity."

                else:
                    result = "MISMATCH"
                    message = (
                        f"Invoice and GRN quantities differ by "
                        f"{abs(difference)}."
                    )

            except ValueError:
                difference = None
                result = "INVALID"
                message = "Quantity values could not be converted to numbers."

        else:
            difference = None
            result = "NOT_FOUND"
            message = "Quantity is missing from one or both documents."

        validation = crud.create_validation_result(
            db=db,
            transaction_id=transaction.id,
            check_type="invoice_grn_quantity",
            field_1="quantity",
            value_1=invoice_quantity,
            field_2="quantity",
            value_2=grn_quantity,
            result=result,
            difference=difference,
            message=message
        )

        results.append(validation)

    return results