import {
  transactions,
} from "../data/mockData";


/* =========================================================
   CONFIGURATION
========================================================= */

// Matches run.bat (uvicorn --host 127.0.0.1 --port 8000).
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  "http://127.0.0.1:8000";


/*
  Demo mode serves the fake transactions in data/mockData.js and never
  calls the backend (uploads go nowhere, no previews). Opt-in only:
  defaulting to it made a checkout without frontend/.env silently show
  fake documents instead of real ones.
*/
const USE_MOCK_API =
  String(
    import.meta.env.VITE_USE_MOCK_API ??
      "false"
  ) === "true";


/*
  Used only in mock mode.
  Every mock upload gets a unique document ID.
*/

let mockDocumentCounter = 1;


/* =========================================================
   MOCK DELAY
========================================================= */

function delay(ms) {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}


/* =========================================================
   COMMON HTTP REQUEST
========================================================= */

async function request(
  endpoint,
  options = {}
) {
  const response =
    await fetch(
      `${API_BASE_URL}${endpoint}`,
      {
        ...options,

        headers: {
          /*
            Do not manually set Content-Type for
            FormData. The browser sets the boundary.
          */

          ...(options.body instanceof
          FormData
            ? {}
            : {
                "Content-Type":
                  "application/json",
              }),

          ...(options.headers || {}),
        },
      }
    );


  if (!response.ok) {
    const errorText =
      await response.text();

    throw new Error(
      errorText ||
        `Request failed with status ${response.status}`
    );
  }


  if (
    response.status === 204
  ) {
    return null;
  }


  return response.json();
}


/* =========================================================
   DOCUMENT RESPONSE NORMALIZER
========================================================= */

function normalizeDocumentResponse(
  data
) {
  if (!data) {
    return null;
  }

  return {
    document_id:
      data.document_id ??
      data.id ??
      null,

    transaction_id:
      data.transaction_id ??
      null,

    document_type:
      data.document_type ??
      data.type ??
      null,

    source: {
      filename:
        data.source?.filename ??
        data.filename ??
        "",

      file_type:
        data.source?.file_type ??
        data.file_type ??
        "",
    },

    ocr: {
      raw_text:
        data.ocr?.raw_text ??
        "",

      ocr_confidence:
        Number(
          data.ocr?.ocr_confidence ??
            data.ocr_confidence ??
            0
        ),

      char_confidence:
        data.ocr?.char_confidence ??
        null,

      low_confidence_char_ratio:
        data.ocr?.low_confidence_char_ratio ??
        null,

      low_confidence_text_ratio:
        data.ocr?.low_confidence_text_ratio ??
        null,

      char_confidences:
        data.ocr?.char_confidences ??
        null,
    },

    fields:
      data.fields ?? {},

    // Every label/value printed on the document, and its item
    // table rows (only on the single-document response).
    printed_fields:
      data.printed_fields ?? [],

    line_items:
      data.line_items ?? [],

    status:
      data.status ??
      "processed",

    source_engine:
      data.source_engine ??
      null,
  };
}


/* =========================================================
   VALIDATION HELPERS
========================================================= */

function getValidationTitle(
  check = ""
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


function buildValidationDetail(
  item
) {
  const check =
    item.check || "";

  /*
    M5 quantity check
  */

  if (
    check ===
    "invoice_vs_grn_quantity"
  ) {
    const invoiceValue =
      item.invoice_value ??
      "-";

    const grnValue =
      item.grn_value ??
      "-";

    const difference =
      item.difference ??
      null;

    const differencePercentage =
      item.difference_percentage ??
      null;

    if (
      difference !== null &&
      differencePercentage !== null
    ) {
      return `Invoice ${invoiceValue} vs GRN ${grnValue} — ${difference} off (${differencePercentage}%)`;
    }

    return `Invoice ${invoiceValue} vs GRN ${grnValue}`;
  }


  /*
    M5 invoice-number check
  */

  if (
    check ===
    "invoice_vs_eway_invoice_number"
  ) {
    return `Invoice ${item.invoice_value ?? "-"} vs E-way bill ${item.eway_value ?? "-"}`;
  }


  /*
    M5 vehicle-number check
  */

  if (
    check ===
    "eway_vs_grn_vehicle_number"
  ) {
    return `E-way bill ${item.eway_value ?? "-"} vs GRN ${item.grn_value ?? "-"}`;
  }


  /*
    M5 / future weighbridge check
  */

  if (
    check ===
    "weighbridge_vs_grn_weight"
  ) {
    return `Weighbridge ${item.weighbridge_value ?? "-"} vs GRN ${item.grn_value ?? "-"}`;
  }


  /*
    Fallback for mock data or
    future backend checks.
  */

  return (
    item.detail ||
    item.message ||
    ""
  );
}


/* =========================================================
   VALIDATION RESPONSE NORMALIZER
========================================================= */

function normalizeValidationResponse(
  data
) {
  /*
    Backend DOCX format:

    {
      transaction_id: "...",
      validation_results: [...]
    }

    For compatibility we also accept
    a direct array.
  */

  const results =
    Array.isArray(data)
      ? data
      : data?.validation_results ||
        data?.validations ||
        [];


  return results.map(
    (item, index) => {

      /*
        Convert both backend/M5 format
        and older mock format.
      */

      const rawStatus =
        item.status ||
        "";


      const status =
        String(
          rawStatus
        ).toUpperCase();


      const check =
        item.check ||
        "";


      return {
        id:
          item.id ||
          `validation-${index + 1}`,

        check,

        title:
          item.title ||
          getValidationTitle(
            check
          ),

        status,

        detail:
          buildValidationDetail(
            item
          ),

        invoiceValue:
          item.invoice_value ??
          item.invoiceValue ??
          null,

        ewayValue:
          item.eway_value ??
          item.ewayValue ??
          null,

        grnValue:
          item.grn_value ??
          item.grnValue ??
          null,

        difference:
          item.difference ??
          null,

        differencePercentage:
          item.difference_percentage ??
          item.differencePercentage ??
          null,
      };
    }
  );
}


/* =========================================================
   TRANSACTION RESPONSE NORMALIZER
========================================================= */

function normalizeTransactionResponse(
  data
) {
  if (!data) {
    return null;
  }


  const normalizedDocuments =
    Array.isArray(
      data.documents
    )
      ? data.documents.map(
          (document) => ({
            document_id:
              document.document_id ??
              document.id ??
              null,

            type:
              document.type ??
              document.document_type ??
              "document",

            name:
              document.name ||
              document.document_type ||
              "Document",

            status:
              document.status ||
              "Uploaded",

            fileName:
              document.fileName ||
              document.source?.filename ||
              document.filename ||
              null,

            fileType:
              document.fileType ||
              document.source?.file_type ||
              document.file_type ||
              null,

            fields:
              document.fields ||
              {},
          })
        )
      : [];


  return {
    id:
      data.id ??
      data.transaction_id ??
      "",

    label:
      data.label ||
      `Transaction ${
        data.id ??
        data.transaction_id ??
        ""
      }`,

    mismatchCount:
      data.mismatchCount ??
      data.mismatch_count ??
      0,

    status:
      data.status ||
      "",

    documents:
      normalizedDocuments,

    validations:
      normalizeValidationResponse(
        data.validations ||
          data.validation_results ||
          []
      ),
  };
}


/* =========================================================
   CORRECTION PAYLOAD
========================================================= */

function buildCorrectionPayload(
  data
) {
  return {
    transaction_id:
      data.transactionId,

    document_id:
      data.documentId,

    field_name:
      data.fieldKey,

    original_value:
      data.originalValue,

    corrected_value:
      data.correctedValue,
  };
}


/* =========================================================
   GET DASHBOARD
========================================================= */

export async function getDashboard() {
  if (USE_MOCK_API) {
    await delay(300);

    return {
      stats: {
        documentsProcessed: 0,
        fieldsFlagged: 0,
        mismatchesCaught: 0,
        avgConfidence: 0,
      },

      transactions:
        transactions.map(
          (transaction) =>
            normalizeTransactionResponse(
              transaction
            )
        ),
    };
  }


  /*
    There is still no dashboard/stats endpoint, so KPI stats
    stay session-based (see calculateSessionStats). Transactions
    now come from GET /transactions so past transactions are
    browsable instead of only whichever one is currently loaded.
  */

  const transactionList =
    await request(
      "/transactions"
    );

  return {
    stats: {
      documentsProcessed: 0,
      fieldsFlagged: 0,
      mismatchesCaught: 0,
      avgConfidence: 0,
    },

    transactions: (
      Array.isArray(transactionList)
        ? transactionList
        : []
    ).map(
      (transaction) =>
        normalizeTransactionResponse(
          transaction
        )
    ),
  };
}


/* =========================================================
   1. POST /documents/upload
========================================================= */

export async function uploadDocument(
  file,
  transactionId,
  documentType,
  providedDocumentId,
  onProgress = null
) {
  if (USE_MOCK_API) {
    if (typeof onProgress === "function") {
      onProgress(0);
    }

    await delay(700);

    if (typeof onProgress === "function") {
      onProgress(100);
    }

    const documentId =
      providedDocumentId ||
      `DOC-MOCK-${String(
        mockDocumentCounter++
      ).padStart(3, "0")}`;

    return {
      document_id: documentId,
      transaction_id: transactionId,
      document_type: documentType,
      source: {
        filename: file.name,
        file_type: file.type || "unknown",
      },
      status: "uploaded",
    };
  }

  const formData = new FormData();

  formData.append("file", file);
  formData.append("document_id", providedDocumentId);
  formData.append("transaction_id", transactionId);
  formData.append("document_type", documentType);

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();

    xhr.open("POST", `${API_BASE_URL}/documents/upload`);

    if (typeof onProgress === "function") {
      onProgress(0);
    }

    xhr.upload.addEventListener("progress", (event) => {
      if (!event.lengthComputable) {
        return;
      }

      const percentage = Math.min(
        100,
        Math.max(0, Math.round((event.loaded / event.total) * 100))
      );

      if (typeof onProgress === "function") {
        onProgress(percentage);
      }
    });

    xhr.addEventListener("load", () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(
          new Error(
            xhr.responseText ||
              `Request failed with status ${xhr.status}`
          )
        );
        return;
      }

      if (xhr.status === 204) {
        resolve(null);
        return;
      }

      try {
        resolve(JSON.parse(xhr.responseText));
      } catch {
        reject(
          new Error("Server returned an invalid JSON response.")
        );
      }
    });

    xhr.addEventListener("error", () => {
      reject(
        new Error("Network error while uploading the document.")
      );
    });

    xhr.addEventListener("abort", () => {
      reject(
        new Error("Document upload was cancelled.")
      );
    });

    xhr.send(formData);
  });
}

/* =========================================================
   2. WAIT FOR BACKGROUND PROCESSING

   /documents/upload returns as soon as the file is saved;
   OCR, routing and extraction run in a background task
   (OCR, and the Gemini vision fallback for handwritten
   documents, can take a while). Poll GET /documents/{id}
   until its status leaves "processing".
========================================================= */

const PROCESSING_POLL_INTERVAL_MS = 2000;
const PROCESSING_TIMEOUT_MS = 5 * 60 * 1000;

export async function waitForDocumentProcessing(
  documentId
) {
  if (USE_MOCK_API) {
    await delay(900);

    return {
      document_id:
        documentId,

      status:
        "processed",
    };
  }


  const deadline =
    Date.now() + PROCESSING_TIMEOUT_MS;

  while (Date.now() < deadline) {

    const document =
      await request(
        `/documents/${documentId}`
      );

    if (document?.status !== "processing") {
      return document;
    }

    await delay(
      PROCESSING_POLL_INTERVAL_MS
    );
  }


  throw new Error(
    "Document is still processing. Check back in a moment."
  );
}


/* =========================================================
   3. GET /documents/{document_id}
========================================================= */

export async function getDocument(
  documentId
) {
  if (USE_MOCK_API) {
    await delay(300);


    /* -----------------------------------------
       TXN-1042
    ----------------------------------------- */

    if (
      documentId ===
      "DOC-002"
    ) {
      return normalizeDocumentResponse({
        document_id:
          "DOC-002",

        transaction_id:
          "TXN-1042",

        document_type:
          "invoice",

        source: {
          filename:
            "INV-2026-0451.pdf",

          file_type:
            "pdf",
        },

        ocr: {
          raw_text:
            "Invoice No: INV-2026-0451...",

          ocr_confidence:
            0.91,
        },

        fields: {
          invoice_number: {
            value:
              "INV-2026-0451",

            confidence:
              0.97,
          },

          invoice_date: {
            value:
              "2026-08-14",

            confidence:
              0.95,
          },

          po_number: {
            value:
              "PO-8821",

            confidence:
              0.91,
          },

          supplier_name: {
            value:
              "Greenfield Agro Traders",

            confidence:
              0.88,
          },

          buyer_name: {
            value:
              "ABC Industries",

            confidence:
              0.93,
          },

          item: {
            value:
              "Wheat",

            confidence:
              0.89,
          },

          quantity: {
            value:
              500,

            unit:
              "kg",

            confidence:
              0.62,
          },

          invoice_amount: {
            value:
              42500,

            currency:
              "INR",

            confidence:
              0.94,
          },
        },

        status:
          "needs_review",
      });
    }


    /* -----------------------------------------
       TXN-1043
    ----------------------------------------- */

    if (
      documentId ===
      "DOC-102"
    ) {
      return normalizeDocumentResponse({
        document_id:
          "DOC-102",

        transaction_id:
          "TXN-1043",

        document_type:
          "invoice",

        source: {
          filename:
            "INV-2026-0452.pdf",

          file_type:
            "pdf",
        },

        ocr: {
          raw_text:
            "Invoice No: INV-2026-0452...",

          ocr_confidence:
            0.96,
        },

        fields: {
          invoice_number: {
            value:
              "INV-2026-0452",

            confidence:
              0.98,
          },

          invoice_date: {
            value:
              "2026-08-16",

            confidence:
              0.96,
          },

          po_number: {
            value:
              "PO-8822",

            confidence:
              0.96,
          },

          supplier_name: {
            value:
              "Sunrise Agro Foods",

            confidence:
              0.95,
          },

          buyer_name: {
            value:
              "ABC Industries",

            confidence:
              0.96,
          },

          item: {
            value:
              "Rice",

            confidence:
              0.94,
          },

          quantity: {
            value:
              300,

            unit:
              "kg",

            confidence:
              0.93,
          },

          invoice_amount: {
            value:
              27000,

            currency:
              "INR",

            confidence:
              0.97,
          },
        },

        status:
          "processed",
      });
    }


    /* -----------------------------------------
       MOCK UPLOAD
    ----------------------------------------- */

    if (
      String(
        documentId
      ).startsWith(
        "DOC-MOCK-"
      )
    ) {
      return normalizeDocumentResponse({
        document_id:
          documentId,

        transaction_id:
          "TXN-1042",

        document_type:
          "invoice",

        source: {
          filename:
            "uploaded_invoice.pdf",

          file_type:
            "pdf",
        },

        ocr: {
          raw_text:
            "Invoice No: INV-MOCK-001...",

          ocr_confidence:
            0.90,
        },

        fields: {
          invoice_number: {
            value:
              "INV-MOCK-001",

            confidence:
              0.97,
          },

          invoice_date: {
            value:
              "2026-09-12",

            confidence:
              0.94,
          },

          po_number: {
            value:
              "PO-8821",

            confidence:
              0.91,
          },

          supplier_name: {
            value:
              "Greenfield Agro Traders",

            confidence:
              0.88,
          },

          buyer_name: {
            value:
              "ABC Industries",

            confidence:
              0.93,
          },

          item: {
            value:
              "Wheat",

            confidence:
              0.89,
          },

          quantity: {
            value:
              500,

            unit:
              "kg",

            confidence:
              0.62,
          },

          invoice_amount: {
            value:
              42500,

            currency:
              "INR",

            confidence:
              0.94,
          },
        },

        status:
          "needs_review",
      });
    }


    return null;
  }


  return normalizeDocumentResponse(
    await request(
      `/documents/${documentId}`
    )
  );
}


/* =========================================================
   4. GET /transactions/{transaction_id}
========================================================= */

export async function getTransaction(
  transactionId
) {
  if (USE_MOCK_API) {
    await delay(300);

    const transaction =
      transactions.find(
        (item) =>
          item.id ===
          transactionId
      );


    return normalizeTransactionResponse(
      transaction ||
        transactions[0]
    );
  }


  const response =
    await request(
      `/transactions/${transactionId}`
    );


  return normalizeTransactionResponse(
    response
  );
}


/* =========================================================
   5. GET /transactions/{transaction_id}/validation
========================================================= */

const BACKEND_CHECK_TYPE_MAP = {
  invoice_eway_bill_invoice_number:
    "invoice_vs_eway_invoice_number",

  eway_bill_grn_vehicle_number:
    "eway_vs_grn_vehicle_number",

  invoice_grn_quantity:
    "invoice_vs_grn_quantity",

  weighbridge_grn_invoice_weight:
    "weighbridge_vs_grn_weight",
};

/*
  The backend's /transactions/{id}/validate returns
  {check_type, field_1, value_1, field_2, value_2, result,
  difference, message} per check. Map that onto the
  {check, status, invoice_value, eway_value, grn_value,
  difference, message} shape normalizeValidationResponse
  expects.
*/

function adaptBackendValidationResult(
  item
) {
  const check =
    BACKEND_CHECK_TYPE_MAP[
      item.check_type
    ] || item.check_type;

  let invoiceValue = null;
  let ewayValue = null;
  let grnValue = null;
  let weighbridgeValue = null;

  if (
    check ===
    "invoice_vs_eway_invoice_number"
  ) {
    invoiceValue = item.value_1;
    ewayValue = item.value_2;
  } else if (
    check ===
    "eway_vs_grn_vehicle_number"
  ) {
    ewayValue = item.value_1;
    grnValue = item.value_2;
  } else if (
    check ===
    "invoice_vs_grn_quantity"
  ) {
    invoiceValue = item.value_1;
    grnValue = item.value_2;
  } else if (
    check ===
    "weighbridge_vs_grn_weight"
  ) {
    weighbridgeValue = item.value_1;
    grnValue = item.value_2;
  }

  return {
    check,
    status: item.result,
    invoice_value: invoiceValue,
    eway_value: ewayValue,
    grn_value: grnValue,
    weighbridge_value: weighbridgeValue,
    difference: item.difference,
    message: item.message,
  };
}

export async function getTransactionValidation(
  transactionId
) {
  if (USE_MOCK_API) {
    await delay(300);

    const transaction =
      transactions.find(
        (item) =>
          item.id ===
          transactionId
      );


    return normalizeValidationResponse(
      {
        transaction_id:
          transactionId,

        validation_results:
          transaction?.validations ||
          [],
      }
    );
  }


  const response =
    await request(
      `/transactions/${transactionId}/validate`,
      {
        method: "POST",
      }
    );


  return normalizeValidationResponse(
    Array.isArray(response)
      ? response.map(
          adaptBackendValidationResult
        )
      : response
  );
}


/* =========================================================
   6. POST /corrections
========================================================= */

export async function saveCorrection(
  data
) {
  const payload =
    buildCorrectionPayload(
      data
    );


  if (USE_MOCK_API) {
    await delay(500);

    return {
      success:
        true,

      correction_id:
        "CORR-MOCK-001",

      ...payload,
    };
  }


  return request(
    "/corrections",
    {
      method:
        "POST",

      body:
        JSON.stringify(
          payload
        ),
    }
  );
}


/* =========================================================
   6b. PATCH /documents/{id}/line-items/{position}

   Only the changed cells are sent; the backend records a
   correction per cell and learns the item name -> HSN pair.
========================================================= */

export async function saveLineItem(
  documentId,
  position,
  changes
) {
  if (USE_MOCK_API) {
    await delay(300);

    return {
      position,
      ...changes,
      confidence: 1,
    };
  }


  return request(
    `/documents/${documentId}/line-items/${position}`,
    {
      method: "PATCH",

      body: JSON.stringify(
        changes
      ),
    }
  );
}


/* =========================================================
   6c. GET /items/suggest

   Items similar to a line item's description, each with its
   HSN code: reviewer-confirmed items, the major commodities
   and the official GST HSN directory. `hsn` is the code
   printed on the same line, if any.
========================================================= */

export async function suggestItems(
  query,
  hsn
) {
  const text =
    String(query ?? "").trim();

  const code =
    String(hsn ?? "").trim();

  if (
    USE_MOCK_API ||
    (!text && !code)
  ) {
    return [];
  }


  const params =
    new URLSearchParams({
      query: text,
      limit: "8",
    });

  if (code) {
    params.set("hsn", code);
  }


  const response =
    await request(
      `/items/suggest?${params}`
    );


  return response?.suggestions || [];
}


/* =========================================================
   7. GET /master-values/suggest

   Known-good values (from past reviewer corrections) that
   fuzzy-match what was extracted, e.g. the right GSTIN when
   OCR misread one character.
========================================================= */

export async function suggestMasterValues(
  fieldName,
  query
) {
  if (
    USE_MOCK_API ||
    !query ||
    !String(query).trim()
  ) {
    return [];
  }


  const params =
    new URLSearchParams({
      field_name: fieldName,
      query: String(query),
      limit: "5",
    });


  const response =
    await request(
      `/master-values/suggest?${params}`
    );


  return response?.suggestions || [];
}


/* =========================================================
   DOCUMENT FILE PREVIEW URL
========================================================= */

export function getDocumentFileUrl(
  documentId
) {
  if (
    USE_MOCK_API ||
    !documentId
  ) {
    return null;
  }

  return `${API_BASE_URL}/documents/${documentId}/file`;
}


/* =========================================================
   OPTIONAL EXPORTS
========================================================= */

export {
  API_BASE_URL,
  USE_MOCK_API,
};