import {
  useEffect,
  useRef,
  useState,
} from "react";

import "./App.css";

import Header from "./components/Header";
import StatsBar from "./components/StatsBar";
import TransactionSelector from "./components/TransactionSelector";
import DocumentsPanel from "./components/DocumentsPanel";
import ExtractedFields from "./components/ExtractedFields";
import DocumentPreview from "./components/DocumentPreview";
import OcrTextView from "./components/OcrTextView";
import ReviewerCorrection from "./components/ReviewerCorrection";
import ValidationPanel from "./components/ValidationPanel";
import ReviewQueue from "./components/ReviewQueue";
import SettingsPanel from "./components/SettingsPanel";

import {
  getDashboard,
  getTransaction,
  getDocument,
  getTransactionValidation,
  uploadDocument,
  waitForDocumentProcessing,
  saveCorrection,
} from "./services/api";

import {
  fieldNeedsReview,
  formatFieldLabel,
} from "./utils/review";


/* =========================================================
   HELPERS
========================================================= */


function formatFieldValue(
  field
) {
  if (!field) {
    return "";
  }


  if (
    field.value === null ||
    field.value ===
      undefined
  ) {
    return "";
  }


  if (field.unit) {
    return `${field.value} ${field.unit}`;
  }


  if (field.currency) {

    if (
      field.currency ===
      "INR"
    ) {
      return `₹${Number(
        field.value
      ).toLocaleString(
        "en-IN"
      )}`;
    }


    return `${field.currency} ${Number(
      field.value
    ).toLocaleString()}`;
  }


  return String(
    field.value
  );
}


/* =========================================================
   EXPECTED DOCUMENT TYPES

   DocumentsPanel renders one card per entry already in
   transaction.documents. The real backend only returns
   documents that have actually been uploaded, so without
   this there is never a card to click for a type that has
   not been uploaded yet, leaving no way to pick it. This
   fills in "Not uploaded" placeholders for the expected
   types so every type always has a clickable card.
========================================================= */

const EXPECTED_DOCUMENT_TYPES = [
  "invoice",
  "eway_bill",
  "grn",
  "weighbridge",
];

function withPlaceholderDocuments(
  transaction
) {
  if (!transaction) {
    return transaction;
  }

  const documents =
    transaction.documents ||
    [];

  const existingTypes =
    new Set(
      documents.map(
        (document) =>
          document.type ||
          document.document_type
      )
    );

  const placeholders =
    EXPECTED_DOCUMENT_TYPES.filter(
      (type) =>
        !existingTypes.has(
          type
        )
    ).map((type) => ({
      document_id: null,
      type,
      status: "Not uploaded",
    }));

  return {
    ...transaction,

    documents: [
      ...documents,
      ...placeholders,
    ],
  };
}


/* =========================================================
   DOCUMENT NORMALIZATION
========================================================= */

function normalizeDocumentFields(
  document
) {
  if (
    !document ||
    !document.fields
  ) {
    return [];
  }


  const ocrText =
    document.ocr?.raw_text || "";

  const charConfidences =
    document.ocr?.char_confidences || null;


  return Object.entries(
    document.fields
  ).map(
    ([key, field]) => {

      const confidence =
        Number(
          field.confidence ??
            0
        );


      const value =
        formatFieldValue(
          field
        );


      const needsReview =
        fieldNeedsReview(field);


      /*
        What OCR actually read for this value, sliced from the
        document's OCR text by the span the backend located -
        e.g. "33,32,385.00" for an amount stored as 3332385.
      */
      const span =
        field.ocr?.span;

      const ocrRead =
        field.ocr && span
          ? {
              text: ocrText.slice(span[0], span[1]),
              charConfidences: charConfidences
                ? charConfidences.slice(span[0], span[1])
                : null,
              confidence: field.ocr.confidence,
              minCharConfidence: field.ocr.min_char_confidence,
            }
          : null;


      return {
        key,

        label:
          formatFieldLabel(
            key
          ),

        value,

        originalValue:
          value,

        confidence,

        needsReview,

        ocrRead,

        status:
          needsReview
            ? "Needs review"
            : "Accepted",

        rawValue:
          field.value,

        unit:
          field.unit ||
          null,

        currency:
          field.currency ||
          null,
      };
    }
  );
}


function normalizeDocument(
  document
) {
  if (!document) {
    return null;
  }


  return {
    document_id:
      document.document_id,

    transaction_id:
      document.transaction_id,

    type:
      document.document_type,

    name:
      formatFieldLabel(
        document.document_type ||
          "Document"
      ),

    status:
      document.status,

    fileName:
      document.source?.filename ||
      "Unknown file",

    fileType:
      document.source?.file_type ||
      "",

    ocrConfidence:
      document.ocr
        ?.ocr_confidence ??
      null,

    /*
      Document-level OCR quality plus the text and its
      per-character confidences, for the OCR text view.
    */
    ocr:
      document.ocr
        ? {
            text: document.ocr.raw_text || "",
            charConfidences: document.ocr.char_confidences || null,
            pageConfidence: document.ocr.ocr_confidence ?? null,
            charConfidence: document.ocr.char_confidence ?? null,
            lowConfidenceCharRatio: document.ocr.low_confidence_char_ratio ?? null,
            lowConfidenceTextRatio: document.ocr.low_confidence_text_ratio ?? null,
          }
        : null,

    sourceEngine:
      document.source_engine ||
      null,

    fields:
      normalizeDocumentFields(
        document
      ),
  };
}


/* =========================================================
   SESSION KPI CALCULATIONS
========================================================= */

function calculateTransactionStats(
  transaction,
  validations
) {
  /*
    Real, uploaded documents only - the transaction's
    documents list also carries "Not uploaded"
    placeholder cards (see withPlaceholderDocuments)
    so every expected type has a clickable card.
  */

  const documents =
    (
      transaction?.documents ||
      []
    ).filter(
      (document) =>
        document.document_id
    );


  const allFields = [];


  documents.forEach(
    (document) => {

      Object.values(
        document.fields ||
          {}
      ).forEach(
        (field) => {
          allFields.push(
            field
          );
        }
      );
    }
  );


  const fieldsFlagged =
    allFields.filter(
      fieldNeedsReview
    ).length;


  let avgConfidence =
    0;


  if (
    allFields.length >
    0
  ) {

    const total =
      allFields.reduce(
        (
          sum,
          field
        ) =>
          sum +
          Number(
            field.confidence ||
              0
          ),
        0
      );


    avgConfidence =
      Math.round(
        (
          total /
          allFields.length
        ) * 100
      );
  }


  const mismatchesCaught =
    (
      validations ||
      []
    ).filter(
      (validation) =>
        String(
          validation.status ||
            ""
        ).toUpperCase() ===
        "MISMATCH"
    ).length;


  return {
    documentsProcessed:
      documents.length,

    fieldsFlagged,

    mismatchesCaught,

    avgConfidence,
  };
}


/* =========================================================
   APP
========================================================= */

function App() {

  /* =======================================================
     NAVIGATION
  ======================================================= */

  const [
    activeTab,
    setActiveTab,
  ] = useState(
    "dashboard"
  );


  /* =======================================================
     DASHBOARD
  ======================================================= */

  const [
    dashboard,
    setDashboard,
  ] = useState(null);


  /* =======================================================
     TRANSACTION
  ======================================================= */

  const [
    selectedId,
    setSelectedId,
  ] = useState("");


  const [
    selectedTransaction,
    setSelectedTransaction,
  ] = useState(null);


  /* =======================================================
     DOCUMENT
  ======================================================= */

  const [
    selectedDocument,
    setSelectedDocument,
  ] = useState(null);


  /* =======================================================
     VALIDATION
  ======================================================= */

  const [
    validations,
    setValidations,
  ] = useState([]);


  /* =======================================================
     CORRECTION
  ======================================================= */

  const [
    savingCorrection,
    setSavingCorrection,
  ] = useState(false);


  /* =======================================================
     UPLOAD
  ======================================================= */

  const [
    uploading,
    setUploading,
  ] = useState(false);


  const fileInputRef =
    useRef(null);


  const [
    pendingDocumentType,
    setPendingDocumentType,
  ] = useState(
    "invoice"
  );


  /* =========================================================
     INITIAL LOAD
  ========================================================== */

  useEffect(() => {
    loadDashboard();
  }, []);


  async function loadDashboard() {
    try {

      const data =
        await getDashboard();


      setDashboard(
        data
      );


      if (
        data?.transactions
          ?.length > 0
      ) {

        const first =
          data.transactions[0];


        setSelectedId(
          first.id
        );


        await loadTransaction(
          first.id,
          first
        );
      }

    } catch (error) {

      console.error(
        "Dashboard loading failed:",
        error
      );
    }
  }


  /* =========================================================
     LOAD TRANSACTION
  ========================================================= */

  async function loadTransaction(
    transactionId,
    fallback = null,
    preserveSelectedDocument = false
  ) {
    try {

      const transaction =
        await getTransaction(
          transactionId
        );


      const current =
        withPlaceholderDocuments(
          transaction ||
            fallback
        );


      if (!current) {
        return;
      }


      setSelectedTransaction(
        current
      );


      /* -----------------------------------------
         VALIDATION
      ----------------------------------------- */

      try {

        const validation =
          await getTransactionValidation(
            transactionId
          );


        const normalizedValidation =
          Array.isArray(
            validation
          )
            ? validation
            : [];


        setValidations(
          normalizedValidation
        );

      } catch (error) {

        console.warn(
          "Validation loading failed:",
          error
        );


        setValidations(
          current.validations ||
            []
        );
      }


      /* -----------------------------------------
         DOCUMENT

         Skipped when the caller already knows
         which document should stay on screen (for
         example, right after uploading one) - this
         picks a default (the invoice, or the first
         document) which would otherwise override
         that choice.
      ----------------------------------------- */

      if (
        preserveSelectedDocument
      ) {
        return;
      }


      const invoiceDocument =
        current.documents?.find(
          (document) =>
            document.type ===
              "invoice" ||
            document.type ===
              "supplier_invoice"
        );


      const documentToLoad =
        invoiceDocument ||
        current.documents?.find(
          (document) =>
            document.document_id
        );


      if (
        documentToLoad?.document_id
      ) {

        /*
          Existing mock/backend document
          is displayed, but does not count
          toward current-session KPI.
        */

        await loadDocument(
          documentToLoad
            .document_id
        );

      } else {

        setSelectedDocument(
          null
        );
      }

    } catch (error) {

      console.error(
        "Transaction loading failed:",
        error
      );


      if (fallback) {

        setSelectedTransaction(
          fallback
        );

        setValidations(
          fallback.validations ||
            []
        );
      }
    }
  }


  /* =========================================================
     LOAD DOCUMENT
  ========================================================= */

  async function loadDocument(
    documentId
  ) {
    try {

      const document =
        await getDocument(
          documentId
        );


      const normalized =
        normalizeDocument(
          document
        );


      setSelectedDocument(
        normalized
      );

    } catch (error) {

      console.error(
        "Document loading failed:",
        error
      );


      setSelectedDocument(
        null
      );
    }
  }


  /* =========================================================
     CHANGE TRANSACTION
  ========================================================= */

  async function handleTransactionChange(
    transactionId
  ) {

    setSelectedId(
      transactionId
    );


    const fallback =
      dashboard?.transactions?.find(
        (transaction) =>
          transaction.id ===
          transactionId
      );


    await loadTransaction(
      transactionId,
      fallback
    );
  }


  /* =========================================================
     NEW TRANSACTION

     Starts a fresh transaction locally, with placeholder
     document cards for each expected type. The backend
     creates the transaction lazily on the first upload to
     it, so nothing is sent to the server here.
  ========================================================= */

  function handleNewTransaction() {

    const transactionId =
      window.prompt(
        "Enter a new transaction ID (e.g. TXN-1002):"
      );

    if (!transactionId) {
      return;
    }

    const alreadyExists =
      dashboard?.transactions?.some(
        (transaction) =>
          transaction.id ===
          transactionId
      );

    if (alreadyExists) {
      handleTransactionChange(
        transactionId
      );
      return;
    }

    const freshTransaction =
      withPlaceholderDocuments({
        id: transactionId,
        label: `Transaction ${transactionId}`,
        mismatchCount: 0,
        status: "processing",
        documents: [],
      });

    setSelectedId(
      transactionId
    );

    setSelectedTransaction(
      freshTransaction
    );

    setSelectedDocument(
      null
    );

    setValidations(
      []
    );

    setDashboard(
      (current) => {

        if (!current) {
          return current;
        }

        return {
          ...current,

          transactions: [
            ...current.transactions,
            freshTransaction,
          ],
        };
      }
    );
  }


  /* =========================================================
     FIELD CHANGE
  ========================================================= */

  function updateField(
    key,
    value
  ) {

    setSelectedDocument(
      (current) => {

        if (!current) {
          return current;
        }


        const updated =
          {
            ...current,

            fields:
              current.fields.map(
                (field) =>
                  field.key ===
                  key
                    ? {
                        ...field,
                        value,
                      }
                    : field
              ),
          };


        return updated;
      }
    );
  }


  /* =========================================================
     LOW CONFIDENCE FIELD
  ========================================================= */

  /*
    Every flagged field the reviewer has changed gets saved, not
    just the first one - a handwritten invoice can flag all of
    them at once. With no edits, saving confirms the first flagged
    field as correct (its value is kept, confidence goes to 100%).
  */

  const editedFields =
    selectedDocument
      ?.fields
      ?.filter(
        (field) =>
          field.value !==
          field.originalValue
      ) || [];


  const reviewField =
    editedFields[0] ||
    selectedDocument
      ?.fields
      ?.find(
        fieldNeedsReview
      );


  /* =========================================================
     SAVE CORRECTION
  ========================================================= */

  async function handleSaveCorrection() {

    if (!reviewField) {
      return;
    }

    const fieldsToSave =
      editedFields.length > 0
        ? editedFields
        : [reviewField];

    const savedKeys =
      new Set(
        fieldsToSave.map(
          (field) => field.key
        )
      );


    setSavingCorrection(
      true
    );


    const transactionId =
      selectedTransaction?.id ||
      selectedDocument
        ?.transaction_id;

    try {

      for (const field of fieldsToSave) {

        await saveCorrection({

          transactionId,

          documentId:
            selectedDocument
              ?.document_id,

          fieldKey:
            field.key,

          originalValue:
            field.originalValue,

          correctedValue:
            field.value,
        });
      }


      setSelectedDocument(
        (current) => {

          if (!current) {
            return current;
          }

          return {
            ...current,

            fields:
              current.fields.map(
                (field) =>
                  savedKeys.has(
                    field.key
                  )
                    ? {
                        ...field,

                        confidence:
                          1,

                        needsReview:
                          false,

                        status:
                          "Accepted",

                        originalValue:
                          field.value,
                      }
                    : field
              ),
          };
        }
      );


      /*
        Refresh the transaction and its validations
        so the KPI stats reflect the saved correction.
        This intentionally does not touch
        selectedDocument (unlike loadTransaction),
        so the view stays on the document just
        corrected instead of jumping elsewhere.
      */

      if (transactionId) {

        const refreshedTransaction =
          await getTransaction(
            transactionId
          );

        if (refreshedTransaction) {

          setSelectedTransaction(
            refreshedTransaction
          );
        }

        const refreshedValidation =
          await getTransactionValidation(
            transactionId
          );

        setValidations(
          Array.isArray(
            refreshedValidation
          )
            ? refreshedValidation
            : []
        );
      }

    } catch (error) {

      console.error(
        "Correction failed:",
        error
      );


      alert(
        error.message ||
          "Unable to save correction."
      );

    } finally {

      setSavingCorrection(
        false
      );
    }
  }


  /* =========================================================
     DOCUMENT TYPE PROMPT

     The header's generic Upload button has no document-type
     picker in the UI, so ask which type is being uploaded.
     Per-document re-upload (clicking an existing document
     card) already passes its own type and does not need this.
  ========================================================= */

  function promptDocumentType() {

    const input = window.prompt(
      `What type of document is this?\nEnter one of: ${EXPECTED_DOCUMENT_TYPES.join(", ")}`,
      "invoice"
    );

    if (!input) {
      return null;
    }

    const normalized = input
      .trim()
      .toLowerCase()
      .replace(/[\s-]+/g, "_");

    if (
      EXPECTED_DOCUMENT_TYPES.includes(normalized)
    ) {
      return normalized;
    }

    if (normalized.includes("eway")) {
      return "eway_bill";
    }

    if (normalized.includes("weigh")) {
      return "weighbridge";
    }

    window.alert(
      `Unrecognized document type "${input}". Enter one of: ${EXPECTED_DOCUMENT_TYPES.join(", ")}.`
    );

    return null;
  }


  /* =========================================================
     FILE PICKER
  ========================================================= */

  function openFilePicker(
    documentType =
      "invoice"
  ) {

    setPendingDocumentType(
      documentType
    );


    if (
      fileInputRef.current
    ) {

      fileInputRef.current.value =
        "";

      fileInputRef.current.click();
    }
  }


  /* =========================================================
     FILE SELECTED
  ========================================================= */

  async function handleFileSelected(
    event
  ) {

    const file =
      event.target.files?.[0];


    if (!file) {
      return;
    }


    await handleUpload(
      pendingDocumentType,
      file
    );
  }


  /* =========================================================
     UPLOAD FLOW
  ========================================================= */

  async function handleUpload(
    documentType,
    file
  ) {

    if (!file) {
      return;
    }


    let transactionId =
      selectedTransaction?.id ||
      selectedId;

    if (!transactionId) {

      transactionId = window.prompt(
        "Enter a transaction ID for this document (e.g. TXN-1001):"
      );

      if (!transactionId) {
        return;
      }

      setSelectedId(
        transactionId
      );
    }


    const documentId =
      `DOC-${Date.now()}`;


    setUploading(
      true
    );


    try {

      /* =========================================
         1. POST /documents/upload
      ========================================= */

      const uploadResult =
        await uploadDocument(
          file,

          transactionId,

          documentType,

          documentId
        );


      console.log(
        "Upload response:",
        uploadResult
      );


      if (!uploadResult?.document_id) {
        throw new Error(
          "Backend did not return document_id."
        );
      }


      /* =========================================
         2. WAIT FOR BACKGROUND OCR + EXTRACTION
      ========================================= */

      const processed =
        await waitForDocumentProcessing(
          documentId
        );

      if (processed?.status === "failed") {
        alert(
          "OCR/extraction failed for this document. " +
            "Check the backend log, then re-upload it."
        );
      }


      /* =========================================
         3. GET /documents/{document_id}
      ========================================= */

      await loadDocument(
        documentId
      );


      /* =========================================
         4. UPDATE CURRENT TRANSACTION
      ========================================= */

      setDashboard(
        (current) => {

          if (!current) {
            return current;
          }


          const updatedTransactions =
            current.transactions.map(
              (transaction) => {

                if (
                  transaction.id !==
                  transactionId
                ) {
                  return transaction;
                }


                const documents =
                  transaction.documents ||
                  [];


                const exists =
                  documents.some(
                    (document) =>
                      document.document_id ===
                      documentId
                  );


                if (
                  exists
                ) {
                  return transaction;
                }


                return {
                  ...transaction,

                  documents: [
                    ...documents,

                    {
                      document_id:
                        documentId,

                      type:
                        documentType,

                      name:
                        formatFieldLabel(
                          documentType
                        ),

                      status:
                        "Uploaded",

                      fileName:
                        file.name,

                      fileType:
                        file.type ||
                        "unknown",
                    },
                  ],
                };
              }
            );


          return {
            ...current,

            transactions:
              updatedTransactions,
          };
        }
      );


      /* =========================================
         5. UPDATE SELECTED TRANSACTION

         loadTransaction() below also refreshes
         validations from the backend, so there is
         no separate validation fetch here.

         Re-fetches the transaction from the
         backend so its document list (and the
         transaction picker) reflect the document
         just uploaded, including on the very
         first upload when no transaction was
         loaded yet.
      ========================================= */

      await loadTransaction(
        transactionId,
        null,
        true
      );


      console.log(
        "Upload and backend processing completed successfully."
      );

    } catch (error) {

      console.error(
        "Document upload failed:",
        error
      );


      alert(
        error.message ||
          "Document upload failed."
      );

    } finally {

      setUploading(
        false
      );
    }
  }


  /* =========================================================
     TRANSACTION KPI
  ========================================================= */

  const transactionStats =
    calculateTransactionStats(
      selectedTransaction,
      validations
    );


  /* =========================================================
     LOADING
  ========================================================= */

  if (!dashboard) {

    return (
      <div className="loading-screen">
        Loading Trade Doc Intelligence...
      </div>
    );
  }


  const extractedFields =
    selectedDocument?.fields ||
    [];


  /* =========================================================
     UI
  ========================================================= */

  return (
    <div className="app">

      {/* Direct file picker */}

      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.png,.jpg,.jpeg,.webp"
        className="hidden-file-input"
        onChange={
          handleFileSelected
        }
      />


      {/* Header */}

      <Header
        activeTab={
          activeTab
        }

        setActiveTab={
          setActiveTab
        }

        onUpload={() => {
          const type =
            promptDocumentType();

          if (!type) {
            return;
          }

          openFilePicker(
            type
          );
        }}

        uploading={
          uploading
        }
      />


      <main className="container">

        {/* =========================================
            HOME
        ========================================= */}

        {activeTab ===
          "dashboard" && (
          <>

            {/* KPI */}

            <StatsBar
              stats={
                transactionStats
              }
            />


            {/* TRANSACTION */}

            <section className="transaction-section">

              <div>

                <p className="eyebrow">
                  CURRENT TRANSACTION
                </p>


                <h1>
                  Trade document review
                </h1>

              </div>


              <div className="transaction-controls">

                <TransactionSelector

                  transactions={
                    dashboard.transactions
                  }

                  selectedId={
                    selectedId
                  }

                  setSelectedId={
                    handleTransactionChange
                  }

                  mismatchCount={
                    selectedTransaction
                      ?.mismatchCount ||
                    0
                  }

                />

                <button
                  type="button"
                  className="secondary-btn"
                  onClick={
                    handleNewTransaction
                  }
                >
                  + New transaction
                </button>

              </div>

            </section>


            {/* DOCUMENTS */}

            <DocumentsPanel

              documents={
                selectedTransaction
                  ?.documents ||
                []
              }

              onUpload={
                openFilePicker
              }

            />


            {/* EXTRACTED FIELDS + ORIGINAL DOCUMENT */}

            <div className="review-columns">

              <ExtractedFields

                fields={
                  extractedFields
                }

                onFieldChange={
                  updateField
                }

                sourceEngine={
                  selectedDocument
                    ?.sourceEngine
                }

              />

              <div>

                <DocumentPreview

                  document={
                    selectedDocument
                  }

                />

                <OcrTextView
                  ocr={
                    selectedDocument?.ocr
                  }
                />

              </div>

            </div>


            {/* REVIEWER */}

            <ReviewerCorrection

              field={
                reviewField
              }

              onSave={
                handleSaveCorrection
              }

              pendingCount={
                editedFields.length
              }

              saving={
                savingCorrection
              }

            />


            {/* VALIDATION */}

            <ValidationPanel

              validations={
                validations
              }

            />

          </>
        )}


        {/* =========================================
            REVIEW QUEUE
        ========================================= */}

        {activeTab ===
          "review" && (

          <ReviewQueue

            transactions={
              dashboard.transactions
            }

            onOpenTransaction={
              async (
                transactionId
              ) => {

                await handleTransactionChange(
                  transactionId
                );


                setActiveTab(
                  "dashboard"
                );
              }
            }

          />

        )}


        {/* =========================================
            SETTINGS
        ========================================= */}

        {activeTab ===
          "settings" && (

          <SettingsPanel />

        )}

      </main>

    </div>
  );
}


export default App;