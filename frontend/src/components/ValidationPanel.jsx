import {
  CheckCircle2,
  AlertTriangle,
  Clock3,
} from "lucide-react";


function getValidationTitle(
  check
) {
  const titles = {
    invoice_vs_eway_invoice_number:
      "Invoice and E-way bill — invoice number",

    eway_vs_grn_vehicle_number:
      "E-way bill and GRN — vehicle number",

    invoice_vs_grn_quantity:
      "Invoice and GRN — quantity",

    weighbridge_vs_grn_weight:
      "Weighbridge receipt and GRN — weight",
  };


  return (
    titles[check] ||
    check ||
    "Validation check"
  );
}


function getValidationDetail(
  validation
) {
  const {
    check,
    invoiceValue,
    ewayValue,
    grnValue,
    difference,
    differencePercentage,
    detail,
  } = validation;


  /*
    Invoice vs E-way bill
  */

  if (
    check ===
    "invoice_vs_eway_invoice_number"
  ) {
    return `Invoice ${invoiceValue ?? "-"} vs E-way bill ${ewayValue ?? "-"}`;
  }


  /*
    E-way bill vs GRN vehicle
  */

  if (
    check ===
    "eway_vs_grn_vehicle_number"
  ) {
    return `E-way bill ${ewayValue ?? "-"} vs GRN ${grnValue ?? "-"}`;
  }


  /*
    Invoice vs GRN quantity
  */

  if (
    check ===
    "invoice_vs_grn_quantity"
  ) {
    if (
      difference !== null &&
      differencePercentage !== null
    ) {
      return `Invoice ${invoiceValue ?? "-"} vs GRN ${grnValue ?? "-"} — ${difference} off (${differencePercentage}%)`;
    }

    return `Invoice ${invoiceValue ?? "-"} vs GRN ${grnValue ?? "-"}`;
  }


  /*
    Future weighbridge validation
  */

  if (
    check ===
    "weighbridge_vs_grn_weight"
  ) {
    return `Weighbridge ${validation.weighbridgeValue ?? "-"} vs GRN ${grnValue ?? "-"}`;
  }


  /*
    Fallback for mock or future validations.
  */

  return (
    detail ||
    validation.message ||
    ""
  );
}


function getStatusClass(
  status
) {
  const normalized =
    String(
      status || ""
    ).toUpperCase();


  if (
    normalized ===
    "MATCH"
  ) {
    return "match";
  }


  if (
    normalized ===
    "MISMATCH"
  ) {
    return "mismatch";
  }


  if (
    normalized ===
    "PENDING"
  ) {
    return "pending";
  }


  return "pending";
}


export default function ValidationPanel({
  validations = [],
}) {
  return (
    <section className="panel">

      <div className="section-title">
        Cross-document validation
      </div>


      <div className="validation-list">

        {validations.length === 0 ? (

          <div className="no-review">
            No validation results available.
          </div>

        ) : (

          validations.map(
            (
              validation,
              index
            ) => {

              const status =
                String(
                  validation.status ||
                    ""
                ).toUpperCase();


              const statusClass =
                getStatusClass(
                  status
                );


              return (
                <div
                  key={
                    validation.id ||
                    `validation-${index}`
                  }

                  className="validation-row"
                >

                  <div className="validation-info">

                    <div className="validation-title">
                      {getValidationTitle(
                        validation.check
                      )}
                    </div>

                    <div className="validation-detail">
                      {getValidationDetail(
                        validation
                      )}
                    </div>

                  </div>


                  <div
                    className={
                      `validation-status ${statusClass}`
                    }
                  >

                    {status ===
                      "MATCH" && (
                      <CheckCircle2
                        size={16}
                      />
                    )}


                    {status ===
                      "MISMATCH" && (
                      <AlertTriangle
                        size={16}
                      />
                    )}


                    {status ===
                      "PENDING" && (
                      <Clock3
                        size={16}
                      />
                    )}


                    {status ||
                      "PENDING"}

                  </div>

                </div>
              );
            }
          )

        )}

      </div>


      <div className="tolerance-note">
        Mismatch tolerance: configurable per check.
      </div>

    </section>
  );
}