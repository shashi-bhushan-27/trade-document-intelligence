import re


# --------------------------------------------------
# COMMON HELPER
# --------------------------------------------------

def clean_text(value):
    if value is None:
        return None

    value = value.strip()
    value = re.sub(r"\s+", " ", value)

    return value


# --------------------------------------------------
# INVOICE EXTRACTION
# --------------------------------------------------

def extract_invoice_fields(ocr_text: str):

    fields = {}

    # Invoice number
    match = re.search(
        r"Invoice\s+(?:No|Number)\s*[:\-]?\s*([A-Za-z0-9\-\/]+)",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["invoice_number"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.90
        }

    # Invoice date
    match = re.search(
        r"Invoice\s+Date\s*[:\-]?\s*(\d{4}[-/]\d{2}[-/]\d{2})",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["invoice_date"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.90
        }

    # PO number
    match = re.search(
        r"PO\s+(?:No|Number)\s*[:\-]?\s*([A-Za-z0-9\-\/]+)",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["po_number"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.90
        }

    # Supplier name
    match = re.search(
        r"Supplier\s*/\s*Seller\s*\|?\s*"
        r"([A-Za-z][A-Za-z\s&.\-]+?)"
        r"(?=\s+\d{1,4}\s+[A-Za-z])",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["supplier_name"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.85
        }

    # Buyer name
    match = re.search(
        r"Buyer\s*/\s*Ship\s*To\s*"
        r"([A-Za-z][A-Za-z\s&.\-]+?)"
        r"(?=\s+\d{1,4}\s+[A-Za-z])",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["buyer_name"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.85
        }

    # Item + quantity
    match = re.search(
        r"\b\d+\s+"
        r"([A-Za-z][A-Za-z\s\-]+?)\s+"
        r"(\d+(?:\.\d+)?)\s*"
        r"(kg|g|ton|tons|pcs|units?)\b",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["item"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.85
        }

        fields["quantity"] = {
            "value": match.group(2),
            "confidence": 0.90,
            "unit": match.group(3).lower()
        }

    # Invoice amount
    match = re.search(
        r"Invoice\s+Amount\s+"
        r"[^0-9₹]*₹?\s*"
        r"([0-9,]+(?:\.[0-9]{2})?)",
        ocr_text,
        re.IGNORECASE
    )

    if match:

        amount = match.group(1).replace(",", "")

        fields["invoice_amount"] = {
            "value": amount,
            "confidence": 0.90,
            "currency": "INR"
        }

    return fields


# --------------------------------------------------
# E-WAY BILL EXTRACTION
# --------------------------------------------------

def extract_eway_bill_fields(ocr_text: str):

    fields = {}

    # E-Way Bill Number
    #
    # Real e-way bill numbers are commonly printed in
    # space-separated groups (e.g. "6615 2278 3444"),
    # so allow spaces within the digit run and strip
    # them from the captured value.
    match = re.search(
        r"(?:E[-\s]?Way\s+Bill|EWB)"
        r"\s*(?:No\.?|Number)?"
        r"\s*[:\-]?\s*"
        r"(\d[\d\s]{6,24}\d)",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["eway_bill_number"] = {
            "value": re.sub(r"\s+", "", match.group(1)),
            "confidence": 0.90
        }

    # Vehicle Number
    match = re.search(
        r"Vehicle\s+(?:No\.?|Number)"
        r"\s*[:\-]?\s*"
        r"(?:Transporter\s+Name\s*)?"
        r"([A-Z]{2}\d{2}[A-Z]{1,3}\d{4})",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["vehicle_number"] = {
            "value": clean_text(match.group(1)).upper(),
            "confidence": 0.90
        }

    # Invoice Number
    match = re.search(
        r"Invoice\s+(?:No\.?|Number)"
        r"\s*[:\-]?\s*"
        r"([A-Za-z0-9\-\/]+)",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["invoice_number"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.90
        }

    return fields


# --------------------------------------------------
# GRN EXTRACTION
# --------------------------------------------------

def extract_grn_fields(ocr_text: str):

    fields = {}

    # GRN Number
    match = re.search(
        r"GRN\s+(?:No\.?|Number)"
        r"\s*[:\-]?\s*"
        r"([A-Za-z0-9]+-\d{4}-\d+)",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["grn_number"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.90
        }

    # Vehicle Number
    match = re.search(
        r"Vehicle\s+(?:No\.?|Number)"
        r"\s*[:\-]?\s*"
        r"([A-Z]{2}\d{2}[A-Z]{1,3}\d{4})",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["vehicle_number"] = {
            "value": clean_text(match.group(1)).upper(),
            "confidence": 0.90
        }

    # Invoice Number
    #
    # OCR can rearrange table columns.
    # Therefore, instead of depending on the words
    # "Invoice No" being immediately before the value,
    # look for the invoice-number pattern directly.
    #
    # Example:
    # INV-2026-0451

    match = re.search(
        r"\b(INV-\d{4}-\d+)\b",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["invoice_number"] = {
            "value": clean_text(match.group(1)),
            "confidence": 0.90
        }

    # Quantity
    #
    # OCR from the GRN table looks approximately like:
    #
    # Quantity Unit Rate (INR) 460 kg
    #
    # So allow the table headers between
    # "Quantity" and the actual number.

    match = re.search(
        r"Quantity.*?"
        r"(\d+(?:\.\d+)?)\s*"
        r"(kg|g|ton|tons|pcs|units?)\b",
        ocr_text,
        re.IGNORECASE
    )

    if match:
        fields["quantity"] = {
            "value": match.group(1),
            "confidence": 0.90,
            "unit": match.group(2).lower()
        }

    return fields