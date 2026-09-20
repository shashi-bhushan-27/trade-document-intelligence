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
  processDocument,
  saveCorrection,
} from "./services/api";


/* =========================================================
   HELPERS
========================================================= */

function formatFieldLabel(
  key = ""
) {
  return key
    .replace(/_/g, " ")
    .replace(
      /\b\w/g,
      (char) =>
        char.toUpperCase()
    );
}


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

        status:
          confidence <
          0.75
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

    fields:
      normalizeDocumentFields(
        document
      ),
  };
}


/* =========================================================
   SESSION KPI CALCULATIONS
========================================================= */

function calculateSessionStats(
  sessionDocuments,
  sessionValidations
) {
  const documents =
    Object.values(
      sessionDocuments
    );


  const allFields = [];


  documents.forEach(
    (document) => {

      if (
        !document?.fields
      ) {
        return;
      }


      document.fields.forEach(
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
      (field) =>
        Number(
          field.confidence ||
            0
        ) < 0.75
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
    sessionValidations.filter(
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
     DOCUMENTS PROCESSED THIS SESSION
  ======================================================= */

  const [
    sessionDocuments,
    setSessionDocuments,
  ] = useState({});


  /* =======================================================
     VALIDATION
  ======================================================= */

  const [
    validations,
    setValidations,
  ] = useState([]);


  const [
    sessionValidations,
    setSessionValidations,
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
    fallback = null
  ) {
    try {

      const transaction =
        await getTransaction(
          transactionId
        );


      const current =
        transaction ||
        fallback;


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
      ----------------------------------------- */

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
            .document_id,
          false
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
    documentId,
    countForSession = false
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


      if (
        normalized &&
        countForSession
      ) {

        setSessionDocuments(
          (current) => ({
            ...current,

            [documentId]:
              normalized,
          })
        );
      }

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


        /*
          If this document belongs to
          current session, update KPI source.
        */

        if (
          current.document_id &&
          sessionDocuments[
            current.document_id
          ]
        ) {

          setSessionDocuments(
            (documents) => ({
              ...documents,

              [current.document_id]:
                updated,
            })
          );
        }


        return updated;
      }
    );
  }


  /* =========================================================
     LOW CONFIDENCE FIELD
  ========================================================= */

  const reviewField =
    selectedDocument
      ?.fields
      ?.find(
        (field) =>
          Number(
            field.confidence ||
              0
          ) < 0.75
      );


  /* =========================================================
     SAVE CORRECTION
  ========================================================= */

  async function handleSaveCorrection() {

    if (!reviewField) {
      return;
    }


    setSavingCorrection(
      true
    );


    try {

      await saveCorrection({

        transactionId:
          selectedTransaction?.id ||
          selectedDocument
            ?.transaction_id,

        documentId:
          selectedDocument
            ?.document_id,

        fieldKey:
          reviewField.key,

        originalValue:
          reviewField.originalValue,

        correctedValue:
          reviewField.value,
      });


      setSelectedDocument(
        (current) => {

          if (!current) {
            return current;
          }


          const updatedDocument =
            {
              ...current,

              fields:
                current.fields.map(
                  (field) =>
                    field.key ===
                    reviewField.key
                      ? {
                          ...field,

                          confidence:
                            1,

                          status:
                            "Accepted",

                          originalValue:
                            field.value,
                        }
                      : field
                ),
            };


          if (
            current.document_id &&
            sessionDocuments[
              current.document_id
            ]
          ) {

            setSessionDocuments(
              (documents) => ({
                ...documents,

                [current.document_id]:
                  updatedDocument,
              })
            );
          }


          return updatedDocument;
        }
      );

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

          selectedTransaction?.id ||
            selectedId,

          documentType
        );


      console.log(
        "Upload response:",
        uploadResult
      );


      const documentId =
        uploadResult?.document_id;


      if (!documentId) {
        throw new Error(
          "Backend did not return document_id."
        );
      }


      /* =========================================
         2. POST /documents/process
      ========================================= */

      await processDocument(
        documentId
      );


      /* =========================================
         3. GET /documents/{document_id}
      ========================================= */

      await loadDocument(
        documentId,
        true
      );


      /* =========================================
         4. UPDATE CURRENT TRANSACTION
      ========================================= */

      const transactionId =
        selectedTransaction?.id ||
        selectedId;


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
         5. GET /transactions/{id}/validation
      ========================================= */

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


      setSessionValidations(
        normalizedValidation
      );


      /* =========================================
         6. UPDATE SELECTED TRANSACTION
      ========================================= */

      setSelectedTransaction(
        (current) => {

          if (!current) {
            return current;
          }


          const documents =
            current.documents ||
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
            return current;
          }


          return {
            ...current,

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
     SESSION KPI
  ========================================================= */

  const sessionStats =
    calculateSessionStats(
      sessionDocuments,
      sessionValidations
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

        onUpload={() =>
          openFilePicker(
            "invoice"
          )
        }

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
                sessionStats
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


            {/* EXTRACTED FIELDS */}

            <ExtractedFields

              fields={
                extractedFields
              }

              onFieldChange={
                updateField
              }

            />


            {/* REVIEWER */}

            <ReviewerCorrection

              field={
                reviewField
              }

              onSave={
                handleSaveCorrection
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